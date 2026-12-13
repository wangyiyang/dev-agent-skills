import os
import pathlib
import subprocess
import tempfile
import unittest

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
            binary = p / 'ntn'
            binary.write_text('#!/bin/sh\nif [ "$1" = "--version" ]; then exit 1; else echo called >> "$CALLS"; fi\n')
            binary.chmod(0o755)
            env = dict(os.environ, PATH=f'{tmp}:/usr/bin:/bin', HOME=tmp, CALLS=str(p / 'calls'))
            result = self.run_cli('--tool', 'ntn', '--apply', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((p / 'calls').exists())

    def test_ntn_claimed_new_version_but_binary_unchanged_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            binary = p / 'ntn'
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
