#!/usr/bin/env python3
"""Run Fast checks on this machine before a push to main.

Git runs this from .git/hooks/pre-push (``python3 .githooks/push_gate.py --install`` sets that up); it acts only on a
push that updates main. It checks the pushed commit, not the working tree: uncommitted files and files nobody added
cannot make it pass. The commit is checked out in its own worktree, .push-gate/tree beside .git (outside git through
.gitignore's ``/*``), with the dependencies Fast checks installs: a Python virtual environment of pyproject's dev and
service extras, without the native runtime's packages (nibabel, for one), and webapp's locked npm packages. Both are
reused until pyproject.toml or package-lock.json changes.

The checks are those of Fast checks (.github/workflows/checks.yml) on one platform: the interface job (types, lint,
test:fast, build) and the whole Python suite. The suite is split by file into parallel pytest processes, balanced by
the times of the last run (.push-gate/durations.json); about 2 minutes on an M3 Ultra, where one process takes 23.
When they pass, the Python job's last step follows, as there: the web bundle built with and without the example
plugins and compared (scripts/plugin_examples.py bundle, plan 0006, slice 12), with a data directory and temporary
directory of its own under .push-gate/tmp; about 45 s more.

A commit that passed is not checked again: ``python3 .githooks/push_gate.py --commit HEAD`` checks before the push,
which then returns at once. ``EEG_SKIP_PUSH_GATE=1 git push ...`` skips the check for one push. Logs go to
.push-gate/logs.

Standard library only; runs on the Python 3.9 of macOS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

GATED_REFS = ('refs/heads/main',)
PYTEST_MARKERS = 'not data_bundle and not native_runtime'
# Parallel pytest processes. The tests mostly wait on Node and worker subprocesses (one process uses about a third of
# a core), so half the cores are enough; the slowest file (about 110 s) bounds the time beyond that.
SHARDS = max(2, min(14, (os.cpu_count() or 4) // 2))
PASSED_KEPT = 20
HOOK_MARKER = '# push gate (.githooks/push_gate.py)'
LOG_TAIL = 40


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('remote', nargs='?', default='origin', help='remote name (git passes it)')
    parser.add_argument('url', nargs='?', default='', help='remote URL (git passes it)')
    parser.add_argument('--commit', help='check this commit now, as a push to main would (no push)')
    parser.add_argument('--install', action='store_true', help='make .git/hooks/pre-push run this check')
    args = parser.parse_args(argv)
    _extend_path()
    if args.install:
        return install_hook()
    if os.environ.get('EEG_SKIP_PUSH_GATE') == '1':
        print('push gate: skipped (EEG_SKIP_PUSH_GATE=1)')
        return 0
    if args.commit:
        sha = git('rev-parse', '--verify', args.commit + '^{commit}')
    else:
        pushed = [local for local, remote in pushed_updates(sys.stdin.read().splitlines()) if local != remote]
        if not pushed:
            return 0
        sha = pushed[-1]
    return Gate(sha).run()


def pushed_updates(lines: list[str]):
    """Yield (local sha, remote sha) for each pushed ref the gate covers; deleting main is not checked."""
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        _local_ref, local_sha, remote_ref, remote_sha = parts
        if remote_ref in GATED_REFS and set(local_sha) != {'0'}:
            yield local_sha, remote_sha


class Gate:
    def __init__(self, sha: str):
        self.sha = sha
        self.main_root = Path(git('rev-parse', '--path-format=absolute', '--git-common-dir')).parent
        self.home = self.main_root / '.push-gate'
        self.tree = self.home / 'tree'
        self.logs = self.home / 'logs'
        self.stamps = self.home / 'stamps'
        self.failures: list[tuple[str, Path]] = []
        self.started = time.monotonic()

    def run(self) -> int:
        for folder in (self.home, self.logs, self.stamps, self.home / 'tmp'):
            folder.mkdir(exist_ok=True)
        with _Lock(self.home / 'lock'):
            if self.sha in self.passed():
                print(f'push gate: {self.sha[:7]} already passed')
                return 0
            print(f'push gate: checking {self.sha[:7]} in {self.tree} (about 2 minutes; logs in {self.logs})',
                  flush=True)
            for old in self.logs.iterdir():
                old.unlink()
            try:
                self.prepare_tree()
                python = self.prepare_python()
                self.prepare_node()
            except _StepFailed:
                return self.report()
            self.build_interface()
            self.run_checks(python)
            if not self.failures:
                self.compare_bundle(python)
            if not self.failures:
                self.set_stamp('passed', '\n'.join(([self.sha] + self.passed())[:PASSED_KEPT]))
        return self.report()

    def passed(self) -> list[str]:
        return self.stamp('passed').split()

    # Setup: each step is skipped while its stamp matches.

    def prepare_tree(self) -> None:
        if (self.tree / '.git').exists():
            self.step('checkout', ['git', '-C', str(self.tree), 'checkout', '--quiet', '--detach', '--force', self.sha])
            # -x also removes ignored files, except the reused environments and the build.
            self.step('clean', ['git', '-C', str(self.tree), 'clean', '-ffdxq',
                                '-e', '/.venv-gate', '-e', '/webapp/node_modules', '-e', '/webapp/dist'])
        else:
            if self.tree.exists():
                shutil.rmtree(self.tree)
            git('worktree', 'prune')
            self.step('worktree', ['git', 'worktree', 'add', '--quiet', '--detach', '--force', str(self.tree), self.sha])

    def prepare_python(self) -> Path:
        base = base_python(self.main_root)
        venv = self.tree / '.venv-gate'
        python = venv / 'bin' / 'python'
        # 'pip': environments that uv made without pip, before the bundle's comparison needed it, are made again.
        stamp = _digest((self.tree / 'pyproject.toml').read_bytes(), str(base).encode(), b'pip')
        if not python.exists() or self.stamp('venv') != stamp:
            uv = shutil.which('uv')
            if uv:
                self.step('venv', [uv, 'venv', '--quiet', '--clear', '--python', str(base), str(venv)])
                # Compiled now, as pip does: otherwise the parallel shards write the bytecode of the packages they share
                # while the plugin tests' scratch environments, which see these packages, are being probed for changes.
                self.step('pip install', [uv, 'pip', 'install', '--quiet', '--compile-bytecode', '--python', str(python),
                                          '-e', '.[dev,service]'], cwd=self.tree)
                # scripts/plugin_examples.py bundle builds and installs with its interpreter's pip, as setup-python's
                # in Fast checks: the base interpreter's own (no index; the dev extra's setuptools stays).
                self.step('ensurepip', [str(python), '-m', 'ensurepip'])
            else:
                self.step('venv', [str(base), '-m', 'venv', '--clear', str(venv)])
                self.step('pip install', [str(python), '-m', 'pip', 'install', '--quiet', '-e', '.[dev,service]'],
                          cwd=self.tree)
            self.set_stamp('venv', stamp)
        return python

    def prepare_node(self) -> None:
        webapp = self.tree / 'webapp'
        node = shutil.which('node')
        npm = shutil.which('npm')
        if not node or not npm:
            raise self.fail_setup('node', 'node and npm are not on PATH')
        version = subprocess.run([node, '--version'], capture_output=True, text=True).stdout.strip()
        stamp = _digest((webapp / 'package-lock.json').read_bytes(), version.encode())
        if not (webapp / 'node_modules').is_dir() or self.stamp('node_modules') != stamp:
            self.step('npm ci', [npm, 'ci', '--prefer-offline', '--no-audit', '--no-fund'], cwd=webapp)
            self.set_stamp('node_modules', stamp)
            self.set_stamp('build', '')

    def build_interface(self) -> None:
        # The Python job builds before pytest (test_static.py and the release check read webapp/dist); the interface
        # job builds last. Here the build is reused while webapp's tree is unchanged.
        stamp = git('rev-parse', f'{self.sha}:webapp')
        if (self.tree / 'webapp/dist/client/index.html').exists() and self.stamp('build') == stamp:
            return
        if self.check('build', ['npm', 'run', '--silent', 'build'], cwd=self.tree / 'webapp'):
            self.set_stamp('build', stamp)

    def run_checks(self, python: Path) -> None:
        webapp = self.tree / 'webapp'
        files = sorted(path.relative_to(self.tree).as_posix() for path in self.tree.glob('tests/**/test_*.py'))
        shards = plan_shards(files, load_durations(self.home), SHARDS)
        env = {**os.environ, 'EEG_REQUIRE_SCHEMA_PARITY': '1', 'PYTHONDONTWRITEBYTECODE': '1', 'OMP_NUM_THREADS': '1',
               'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1'}
        env.pop('VIRTUAL_ENV', None)
        env.pop('PYTHONPATH', None)

        def interface() -> None:
            for script in ('typecheck', 'lint', 'test:fast'):
                self.check(script, ['npm', 'run', '--silent', script], cwd=webapp)

        def pytest_shard(index: int, shard: list[str]) -> None:
            # Each shard has its own temporary root: pytest removes old numbered folders of a shared one, including
            # those another running process still uses.
            self.check(f'pytest {index + 1}/{len(shards)} ({len(shard)} files)',
                       [str(python), '-m', 'pytest', '-m', PYTEST_MARKERS, '-q', '-p', 'no:cacheprovider',
                        f'--basetemp={self.home / "tmp" / f"shard-{index}"}',
                        f'--junitxml={self.logs / f"shard-{index}.xml"}', '-o', 'junit_family=xunit1', *shard],
                       cwd=self.tree, env=env)

        # The interface and Python jobs share no files: everything runs side by side.
        threads = [threading.Thread(target=interface)]
        threads += [threading.Thread(target=pytest_shard, args=(i, shard)) for i, shard in enumerate(shards)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        save_durations(self.home, self.logs.glob('shard-*.xml'))

    def compare_bundle(self, python: Path) -> None:
        """Fast checks' last step of the Python job: the web bundle is the same bytes with and without the example
        plugins, which go into a scratch environment made from the gate's interpreter, never into it. After the
        tests, which read webapp/dist; the script leaves a plain build, as the build step's."""
        with tempfile.TemporaryDirectory(prefix='bundle-', dir=str(self.home / 'tmp')) as scratch:
            data = Path(scratch) / 'data'
            data.mkdir()
            env = {**os.environ, 'EEGLAYOUTLAB_DATA_DIR': str(data), 'TMPDIR': scratch, 'PYTHONDONTWRITEBYTECODE': '1'}
            env.pop('VIRTUAL_ENV', None)
            env.pop('PYTHONPATH', None)
            self.check('bundle', [str(python), 'scripts/plugin_examples.py', 'bundle', '--python', str(python)],
                       cwd=self.tree, env=env)

    # Steps, checks and the report.

    def step(self, name: str, command: list[str], cwd: Path | None = None) -> None:
        if not self.check(name, command, cwd=cwd):
            raise _StepFailed(name)

    def fail_setup(self, name: str, message: str) -> _StepFailed:
        log = self.logs / f'{_slug(name)}.log'
        log.write_text(message + '\n')
        self.failures.append((name, log))
        return _StepFailed(name)

    def check(self, name: str, command: list[str], cwd: Path | None = None, env: dict | None = None) -> bool:
        log = self.logs / f'{_slug(name)}.log'
        started = time.monotonic()
        with log.open('w') as out:
            out.write('$ ' + ' '.join(command) + '\n')
            out.flush()
            done = subprocess.run(command, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL)
        print(f'  {"ok  " if done.returncode == 0 else "FAIL"} {name} ({time.monotonic() - started:.0f} s)', flush=True)
        if done.returncode != 0:
            self.failures.append((name, log))
        return done.returncode == 0

    def stamp(self, name: str) -> str:
        path = self.stamps / name
        return path.read_text() if path.exists() else ''

    def set_stamp(self, name: str, value: str) -> None:
        (self.stamps / name).write_text(value)

    def report(self) -> int:
        took = time.monotonic() - self.started
        if not self.failures:
            print(f'push gate: {self.sha[:7]} passed in {took:.0f} s')
            return 0
        for name, log in self.failures:
            lines = log.read_text(errors='replace').splitlines()
            # pytest's summary names each failed test; the end of any other log holds its error.
            failed = [line for line in lines if line.startswith(('FAILED ', 'ERROR '))]
            shown = failed[:LOG_TAIL] if failed else lines[-LOG_TAIL:]
            print(f'\n--- {name} ({log}):', file=sys.stderr)
            print('\n'.join(shown), file=sys.stderr)
        names = ', '.join(name for name, _ in self.failures)
        print(f'\npush gate: refused {self.sha[:7]} after {took:.0f} s: {names} failed.', file=sys.stderr)
        print('Fix and push again. To push anyway: EEG_SKIP_PUSH_GATE=1 git push ...', file=sys.stderr)
        return 1


class _StepFailed(Exception):
    pass


class _Lock:
    """One gate at a time per clone: two agents pushing at once would share .push-gate/tree."""

    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def __enter__(self):
        try:
            import fcntl
        except ImportError:  # Windows: no lock
            return self
        self.handle = self.path.open('w')
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('push gate: waiting for another push check to finish', flush=True)
            fcntl.flock(self.handle, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        if self.handle:
            self.handle.close()


# --- shards ---------------------------------------------------------------------------------------------------------

def plan_shards(files: list[str], durations: dict[str, float], count: int) -> list[list[str]]:
    """Split test files into at most `count` shards of about equal time: longest first, each to the lightest shard.

    A file not timed yet counts as the median of those timed (10 s if none). Files stay whole, so module and session
    fixtures behave as in one process."""
    known = sorted(durations[f] for f in files if f in durations)
    default = known[len(known) // 2] if known else 10.0
    cost = {f: durations.get(f, default) for f in files}
    shards: list[list[str]] = [[] for _ in range(max(1, min(count, len(files))))]
    totals = [0.0] * len(shards)
    for name in sorted(files, key=lambda f: (-cost[f], f)):
        lightest = totals.index(min(totals))
        shards[lightest].append(name)
        totals[lightest] += cost[name]
    return [sorted(shard) for shard in shards if shard]


def load_durations(home: Path) -> dict[str, float]:
    try:
        return {str(k): float(v) for k, v in json.loads((home / 'durations.json').read_text()).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_durations(home: Path, reports) -> None:
    """Record each test file's time from the shards' JUnit reports in .push-gate/durations.json."""
    import xml.etree.ElementTree as ElementTree
    measured: dict[str, float] = {}
    for report in reports:
        try:
            root = ElementTree.parse(report).getroot()
        except (OSError, ElementTree.ParseError):
            continue
        for case in root.iter('testcase'):
            name = case.get('file')
            if name:
                measured[name] = measured.get(name, 0.0) + float(case.get('time') or 0)
    if measured:
        durations = load_durations(home)
        durations.update({name: round(took, 2) for name, took in measured.items()})
        (home / 'durations.json').write_text(json.dumps(durations, indent=0, sort_keys=True) + '\n')


# --- the environment ------------------------------------------------------------------------------------------------

def base_python(main_root: Path) -> Path:
    """The interpreter of the gate's virtual environment: the oldest Python that Fast checks runs (3.11)."""
    override = os.environ.get('EEG_GATE_PYTHON')
    if override:
        return Path(override)
    # The native runtime's interpreter is a plain CPython 3.11; the virtual environment does not see its packages.
    for runtime in ('simnibs-4.6.0', 'compute-linux-64'):
        candidate = main_root / '.runtime' / runtime / 'bin' / 'python'
        if candidate.exists():
            return candidate
    for version in ('3.11', '3.12', '3.13'):
        found = shutil.which('python' + version)
        if found:
            return Path(found)
    raise SystemExit('push gate: no Python 3.11-3.13 found; set EEG_GATE_PYTHON')


def _extend_path() -> None:
    """GUI clients (GitHub Desktop) may run hooks with a short PATH: add the usual places of node, npm and uv last."""
    parts = os.environ.get('PATH', '').split(os.pathsep)
    extra = ['/opt/homebrew/bin', '/usr/local/bin', str(Path.home() / '.local' / 'bin'), str(Path.home() / '.cargo' / 'bin')]
    os.environ['PATH'] = os.pathsep.join(parts + [p for p in extra if p not in parts and Path(p).is_dir()])


def install_hook() -> int:
    """Make .git/hooks/pre-push run this file of the pushing worktree. An existing hook is not changed."""
    hook = Path(git('rev-parse', '--path-format=absolute', '--git-common-dir')) / 'hooks' / 'pre-push'
    if hook.exists():
        if HOOK_MARKER in hook.read_text(errors='replace'):
            print(f'push gate: {hook} already runs the gate')
            return 0
        print(f'push gate: {hook} exists. Make it read stdin into $input before anything else reads it, and end it '
              f'with:\n\n{HOOK_TAIL}', file=sys.stderr)
        return 1
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text('#!/bin/sh\n# Git gives the pushed refs on stdin once.\ninput=$(cat)\n' + HOOK_TAIL)
    hook.chmod(0o755)
    print(f'push gate: wrote {hook}')
    return 0


HOOK_TAIL = f"""{HOOK_MARKER}: the pushing worktree's copy, if its commit has one.
gate="$(git rev-parse --show-toplevel)/.githooks/push_gate.py"
if [ -f "$gate" ]; then
  printf '%s\\n' "$input" | python3 "$gate" "$@" || exit 1
fi
exit 0
"""


# --- helpers --------------------------------------------------------------------------------------------------------

def git(*args: str, check: bool = True) -> str | None:
    done = subprocess.run(['git', *args], capture_output=True, text=True)
    if done.returncode != 0:
        if check:
            raise SystemExit(f'push gate: git {" ".join(args)} failed: {done.stderr.strip()}')
        return None
    return done.stdout.strip()


def _digest(*parts: bytes) -> str:
    sha = hashlib.sha256()
    for part in parts:
        sha.update(len(part).to_bytes(8, 'big'))
        sha.update(part)
    return sha.hexdigest()


def _slug(name: str) -> str:
    return re.sub(r'[^\w.-]+', '-', name).strip('-')


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
