import os
import pathlib
import subprocess
import tempfile
import unittest
import importlib.util
import hashlib
import io
import tarfile

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'dev_tools_update.py'


class UpdateCLITests(unittest.TestCase):
    def run_cli(self, *args, env=None):
        return subprocess.run(['python3', str(SCRIPT), *args], text=True, capture_output=True, env=env, timeout=15)

    def test_no_selection_does_not_run_updates(self):
        result = self.run_cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--tool', result.stderr)

    def test_explicit_tool_defaults_to_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            fake = p / 'grok'
            fake.write_text('#!/bin/sh\necho called >> "$CALLS"\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', CALLS=str(p / 'calls'))
            result = self.run_cli('--tool', 'grok', env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('grok', result.stdout)
            self.assertFalse((p / 'calls').exists())

    def test_apply_selected_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            for name in ('grok', 'agy'):
                binary = p / name
                binary.write_text(f'#!/bin/sh\nprintf "{name}:%s\\n" "$*" >> "$CALLS"\n')
                binary.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp, CALLS=str(p / 'calls'))
            result = self.run_cli('--tool', 'grok', '--apply', env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((p / 'calls').read_text().splitlines(), ['grok:update'])

    def test_apply_failure_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            fake = p / 'grok'
            fake.write_text('#!/bin/sh\nexit 7\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp)
            result = self.run_cli('--tool', 'grok', '--apply', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('grok', result.stdout + result.stderr)

    def test_all_requires_explicit_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_cli('--all', env=dict(os.environ, HOME=tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('config', (result.stdout + result.stderr).lower())

    def test_all_runs_only_enabled_and_continues_after_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            for name in ('grok', 'agy', 'pi'):
                binary = p / name
                binary.write_text(f'#!/bin/sh\nprintf "{name}:%s\\n" "$*" >> "$CALLS"\nexit {1 if name == "grok" else 0}\n')
                binary.chmod(0o755)
            config = p / 'config.json'
            config.write_text('{"enabled": ["grok", "agy"]}')
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp, CALLS=str(p / 'calls'))
            result = self.run_cli('--all', '--config', str(config), '--apply', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((p / 'calls').read_text().splitlines(), ['grok:update', 'agy:update'])
            self.assertIn('FAILED grok', result.stdout)
            self.assertIn('COMPLETED agy', result.stdout)

    def test_ntn_not_updated_when_preflight_version_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            binary = p / '.local/bin/ntn'
            binary.parent.mkdir(parents=True)
            binary.write_text('#!/bin/sh\nif [ "$1" = "--version" ]; then exit 1; else echo called >> "$CALLS"; fi\n')
            binary.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp, CALLS=str(p / 'calls'))
            result = self.run_cli('--tool', 'ntn', '--apply', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((p / 'calls').exists())

    def test_ntn_claimed_new_version_but_binary_unchanged_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            binary = p / '.local/bin/ntn'
            binary.parent.mkdir(parents=True)
            binary.write_text('#!/bin/sh\nif [ "$1" = "--version" ]; then echo "ntn 0.23.17"; else printf "0.23.17\\t0.23.38\\ttrue\\n"; fi\n')
            binary.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp)
            result = self.run_cli('--tool', 'ntn', '--apply', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('not verified', result.stdout)

    def test_codex_and_claude_are_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            for name in ('brew', 'claude'):
                binary = p / name
                binary.write_text(f'#!/bin/sh\nprintf "{name}:%s\\n" "$*" >> "$CALLS"\n')
                binary.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp, CALLS=str(p / 'calls'))
            result = self.run_cli('--tool', 'codex', '--apply', env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((p / 'calls').read_text().splitlines(), ['brew:upgrade --cask codex'])

    def test_ntn_official_release_verification_and_atomic_install(self):
        spec = importlib.util.spec_from_file_location('updater', SCRIPT)
        assert spec is not None and spec.loader is not None
        updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updater)
        with tempfile.TemporaryDirectory() as tmp:
            binary = pathlib.Path(tmp) / 'ntn'
            binary.write_bytes(b'old')
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode='w:gz') as tar:
                payload = b'#!/bin/sh\necho ntn 0.23.38\n'
                member = tarfile.TarInfo('ntn-aarch64-apple-darwin/ntn')
                member.size = len(payload)
                tar.addfile(member, io.BytesIO(payload))
            archive = data.getvalue()
            checksum = (hashlib.sha256(archive).hexdigest() + '  ntn-aarch64-apple-darwin.tar.gz\n').encode()
            def fetch(url, limit):
                return checksum if url.endswith('.sha256') else archive
            updater.install_ntn_release(binary, '0.23.38', 'aarch64-apple-darwin', fetch)
            self.assertEqual(updater.ntn_version(str(binary)), '0.23.38')

    def test_ntn_bad_checksum_preserves_old_binary(self):
        spec = importlib.util.spec_from_file_location('updater_checksum', SCRIPT)
        assert spec is not None and spec.loader is not None
        updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updater)
        with tempfile.TemporaryDirectory() as tmp:
            binary = pathlib.Path(tmp) / 'ntn'
            binary.write_bytes(b'old')
            def fetch(url, limit):
                return (b'0' * 64 + b'  ntn-aarch64-apple-darwin.tar.gz\n') if url.endswith('.sha256') else b'bad archive'
            with self.assertRaises(ValueError):
                updater.install_ntn_release(binary, '0.23.38', 'aarch64-apple-darwin', fetch)
            self.assertEqual(binary.read_bytes(), b'old')

    def test_timeout_returns_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            binary = p / 'grok'
            binary.write_text('#!/bin/sh\nsleep 5\n')
            binary.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp)
            result = self.run_cli('--tool', 'grok', '--apply', '--timeout', '0.1', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Timed out', result.stdout)


if __name__ == '__main__':
    unittest.main()
