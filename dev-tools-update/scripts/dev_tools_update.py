#!/usr/bin/env python3
"""Plan or update selected developer tools; no agent or scheduler required."""
import argparse
import fcntl
import json
import os
import platform
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys

TOOLS = {
    'grok': ('grok', 'update'),
    'agy': ('agy', 'update'),
    'pi': ('pi', 'update'),
    'pi-extensions': ('pi', 'update', '--extensions'),
    'ntn': ('ntn', 'update'),
    'skills': ('npx', 'skills', 'update', '-g', '-y'),
    'agent-browser': ('agent-browser', 'upgrade'),
    'codex': ('brew', 'upgrade', '--cask', 'codex'),
    'claude': ('claude', 'update'),
    'gh': ('brew', 'upgrade', 'gh'),
}
CONFIG = Path.home() / '.config' / 'dev-tools-update' / 'config.json'


def read_config(path, required):
    if not path.exists():
        if required:
            raise ValueError(f'config not found: {path}; --all requires an explicit enabled list')
        return {'enabled': [], 'paths': {}}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError(f'cannot read config {path}: {exc}') from exc
    if not isinstance(data, dict) or set(data) - {'enabled', 'paths'}:
        raise ValueError('config must contain only enabled and paths')
    enabled, paths = data.get('enabled', []), data.get('paths', {})
    if not isinstance(enabled, list) or any(not isinstance(x, str) or x not in TOOLS for x in enabled):
        raise ValueError('config enabled must be a list of known tool names')
    if len(set(enabled)) != len(enabled):
        raise ValueError('config enabled must not contain duplicates')
    allowed = {item[0] for item in TOOLS.values()}
    if not isinstance(paths, dict) or any(k not in allowed or not isinstance(v, str) or not os.path.isabs(os.path.expanduser(v)) for k, v in paths.items()):
        raise ValueError('config paths must map known executables to absolute paths')
    if required and not enabled:
        raise ValueError('config enabled list is empty; refusing --all')
    return {'enabled': enabled, 'paths': paths}


def resolve_command(tool, config):
    name, *args = TOOLS[tool]
    override = config['paths'].get(name)
    if override:
        binary = os.path.expanduser(override)
        if not os.path.isfile(binary) or not os.access(binary, os.X_OK):
            raise ValueError(f'{tool}: configured executable is unavailable: {binary}')
    else:
        preferred = Path.home() / '.local' / 'bin' / name
        binary = str(preferred) if name == 'ntn' and preferred.is_file() and os.access(preferred, os.X_OK) else shutil.which(name)
        if not binary:
            raise ValueError(f'{tool}: executable not found: {name}')
    return [binary, *args]


def execute(command, timeout):
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors='replace', start_new_session=True)
    try:
        output, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        output, _ = proc.communicate()
        return 124, output + f'\nTimed out after {timeout:g}s\n'
    return proc.returncode, output


def ntn_version(binary):
    try:
        rc, text = execute([binary, '--version'], 15)
    except OSError:
        return None
    match = re.search(r'\b\d+\.\d+\.\d+\b', text)
    return match.group(0) if rc == 0 and match else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select = parser.add_mutually_exclusive_group(required=True)
    select.add_argument('--tool', choices=sorted(TOOLS), help='select one tool')
    select.add_argument('--all', action='store_true', help='select tools enabled in config')
    parser.add_argument('--config', type=Path, default=CONFIG, help='trusted local JSON configuration')
    parser.add_argument('--apply', action='store_true', help='actually execute updates; default is plan only')
    parser.add_argument('--timeout', type=float, default=300, help='per-command timeout in seconds (default: 300)')
    args = parser.parse_args()
    if not 0 < args.timeout <= 3600:
        parser.error('--timeout must be between 0 and 3600 seconds')
    try:
        config = read_config(args.config.expanduser(), args.all)
    except ValueError as exc:
        parser.error(str(exc))
    selected = config['enabled'] if args.all else [args.tool]
    print(f'HOST {platform.node()}', flush=True)
    commands, failures = {}, 0
    for tool in selected:
        try:
            commands[tool] = resolve_command(tool, config)
            print(f'PLAN {tool}: {shlex.join(commands[tool])}', flush=True)
        except ValueError as exc:
            print(f'ERROR {exc}', file=sys.stderr, flush=True)
            failures += 1
    if failures or not args.apply:
        if not args.apply and not failures:
            print('Plan only; add --apply to execute.')
        return 1 if failures else 0

    lock_dir = Path.home() / '.cache' / 'dev-tools-update'
    lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (lock_dir / 'update.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('ERROR another update is running', file=sys.stderr)
            return 1
        for tool, command in commands.items():
            before = ntn_version(command[0]) if tool == 'ntn' else None
            if tool == 'ntn' and not before:
                failures += 1
                print('FAILED ntn: cannot verify executable version before updating', flush=True)
                continue
            print(f'RUN {tool}', flush=True)
            try:
                rc, output = execute(command, args.timeout)
            except OSError as exc:
                rc, output = 1, str(exc)
            if output:
                print(output, end='' if output.endswith('\n') else '\n', flush=True)
            if tool == 'ntn':
                after = ntn_version(command[0])
                print(f'VERSION ntn {before or "unknown"} -> {after or "unknown"}')
                versions = re.findall(r'\b\d+\.\d+\.\d+\b', output)
                if not before or not after or (len(versions) >= 2 and after != versions[1]):
                    print('ERROR ntn result not verified against the executable version')
                    rc = 1
            if rc:
                failures += 1
                print(f'FAILED {tool} (exit {rc})', flush=True)
            else:
                print(f'COMPLETED {tool} (command exit 0; check output for version)', flush=True)
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
