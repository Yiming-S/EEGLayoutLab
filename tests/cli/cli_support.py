"""Shared helpers for the CLI parity tests: against the interface's own code, run under Node, and against what the
Node host's command line (``webapp/scripts/eeglayoutlab.mjs``, gone with the host) answered, read from recordings."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from typing import Any, Mapping, Optional, Sequence

import pytest

from eeglayoutlab.cli import main as py_cli
from eeglayoutlab.schemas import jsjson

ROOT = Path(__file__).resolve().parents[2]
NODE_CLI = ROOT / 'webapp/scripts/eeglayoutlab.mjs'  # the host's command line: gone with the host, named in the recordings
REQUIRED = os.environ.get('EEG_REQUIRE_SCHEMA_PARITY') == '1'


def node_executable() -> Optional[str]:
    found = shutil.which('node')
    if found:
        return found
    if REQUIRED:
        raise RuntimeError('EEG_REQUIRE_SCHEMA_PARITY=1 but Node is not available')
    return None


NODE = node_executable()
needs_node = pytest.mark.skipif(NODE is None, reason='Node is required for the comparisons with the interface\'s own '
                                'code; the ones with the recorded host are skipped with them')


def node_version() -> tuple[int, ...]:
    """The version of the Node that runs the parity drivers, such as ``(24, 22, 3)``."""
    assert NODE is not None
    out = subprocess.run([NODE, '-p', 'process.versions.node'], check=True, capture_output=True, text=True).stdout
    return tuple(int(part) for part in out.strip().split('.'))


def run_node_driver(driver: Path, spec: dict[str, Any], scratch: Path) -> dict[str, Any]:
    assert NODE is not None
    spec_path = scratch / f'{driver.stem}-spec.json'
    out_path = scratch / f'{driver.stem}-out.json'
    spec_path.write_text(jsjson.stringify(spec), encoding='utf-8')
    subprocess.run(
        [NODE, str(driver), str(spec_path), str(out_path)],
        check=True,
        cwd=ROOT,
        env={**os.environ, 'UV_THREADPOOL_SIZE': '1'},
    )
    return json.loads(out_path.read_text(encoding='utf-8'))


# --- What the host's command line answered, replayed (phase 4 plan, slices 1 and 2) ---------------------------------
#
# ``webapp/scripts/eeglayoutlab.mjs`` was the Node host's command line and left with the host. Each call a test makes
# through ``run_node_cli`` is answered from ``tests/cli/recorded/<module>/<test>.json``, recorded in slice 1: its
# arguments, its exit status and output, and every file it wrote under the test's temporary directory. The temporary
# directory, the checkout and the interpreter are written as ``<tmp>``, ``<repo>`` and ``<python>``, so a recording
# does not depend on where or when it was made. A call is found by its test, its place in the order of the test's
# calls, its arguments and its environment; the contents of its inputs are no part of that, so an input that was
# changed since shows as a failed comparison, not as a missing recording.
#
# A recording names its platform. The host's answers hold numbers and identity members that differ between platforms
# (a worker's linear algebra, the runtime member that macOS leaves out), so on another platform a test that needs a
# recording is skipped: the recordings are macOS arm64's (decision F6).
RECORDED = Path(__file__).resolve().parent / 'recorded'
PLATFORM = f'{platform.system()} {platform.machine()}'
# Members whose values depend on where a test runs: a cache key or an identity digest holds the absolute paths of
# the test's root and interpreter, and a fake worker's digest of a recording holds its path. A recording keeps
# ``<varies>`` in their place, and the comparison masks both sides the same way (``tree_bytes``). Cache keys are
# compared nowhere since the host left: the keys of 1.0 get their own tests (phase 4 plan, slice 14).
VOLATILE = {
    'test_evaluate_byte_parity_across_options_envelopes_priors_and_failures': ('key',),
    'test_study_byte_parity_across_noise_seeds_displacements_heads_and_partial_failure': ('key', 'identity_sha256'),
    'test_eeg_summary_and_prior_commands_match_node_on_fake_worker_and_real_edf': ('sha256', 'recording_sha256'),
}
# In the recorded output the line that names the interpreter the host resolved is ``python <interpreter>``, and in a
# test with volatile members every digest and every short key a message names is ``<varies>``.
_RECORDER: Optional['NodeCliRecorder'] = None


class NodeCliRecorder:
    """The calls of one test, in order (``tests/cli/conftest.py`` makes one for each test)."""

    def __init__(self, nodeid: str, tmp: Path) -> None:
        module, _, name = nodeid.partition('::')
        safe = ''.join(char if char.isalnum() or char in '-_.' else '_' for char in name)
        self.path = RECORDED / Path(module).stem / f'{safe}.json'
        self.tmp = tmp
        members = VOLATILE.get(name.partition('[')[0], ())
        self.volatile = re.compile('"(' + '|'.join(members) + ')": "[0-9a-f]{64}"') if members else None
        self.calls: list[dict[str, Any]] = []
        document = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else None
        self.recorded: Optional[list[dict[str, Any]]] = None if document is None else document['calls']
        self.same_platform = document is None or document.get('platform') == PLATFORM
        places = [('<tmp>', os.path.realpath(tmp)), ('<tmp>', str(tmp)), ('<repo>', os.path.realpath(ROOT)),
                  ('<repo>', str(ROOT)), ('<python>', sys.executable)]
        self.places = sorted(set(places), key=lambda pair: -len(pair[1]))  # the longest path first

    def neutral(self, text: str) -> str:
        for token, place in self.places:
            text = text.replace(place, token)
        return text

    def local(self, text: str) -> str:
        for token, place in (('<tmp>', str(self.tmp)), ('<repo>', str(ROOT)), ('<python>', sys.executable)):
            text = text.replace(token, place)
        return text

    def masked(self, text: str) -> str:
        """``text`` with the values of this test's volatile members replaced."""
        return text if self.volatile is None else self.volatile.sub(r'"\1": "<varies>"', text)

    def run(self, args: Sequence[str], cwd: Optional[Path], env: Optional[Mapping[str, str]]
            ) -> subprocess.CompletedProcess[str]:
        index = len(self.calls)
        request = {'args': [self.neutral(str(arg)) for arg in args], 'cwd': None if cwd is None else self.neutral(str(cwd)),
                   'env': {key: self.neutral(str(value)) for key, value in sorted((env or {}).items())}}
        if not self.same_platform:
            pytest.skip(f'{self.path.name} was recorded on another platform than {PLATFORM}')
        if self.recorded is None or index >= len(self.recorded):
            pytest.fail(f'{self.path} has no recording of call {index}: the host that answered it left the repository '
                        '(tag node-host-freeze)', pytrace=False)
        call = self.recorded[index]
        assert {key: call[key] for key in request} == request, f'{self.path}: call {index} is another call'
        for name, content in call['files'].items():
            target = self.tmp / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if 'text' in content:
                target.write_bytes(self.local(content['text']).encode('utf-8'))
            else:
                import base64
                target.write_bytes(base64.b64decode(content['base64']))
        self.calls.append(call)
        return subprocess.CompletedProcess([str(NODE_CLI), *args], call['returncode'], self.local(call['stdout']),
                                           self.local(call['stderr']))

    def finish(self) -> None:
        """After a test that passed: it made every call its recording holds."""
        if self.recorded is not None and self.same_platform:
            assert len(self.calls) == len(self.recorded), (
                f'{self.path} records {len(self.recorded)} calls, the test made {len(self.calls)}')


def run_node_cli(args: Sequence[str], *, cwd: Optional[Path] = None,
                 env: Optional[Mapping[str, str]] = None) -> subprocess.CompletedProcess[str]:
    """What the host's command line answered ``args``, from the recording of the test that asks."""
    assert _RECORDER is not None, 'run_node_cli needs the recorder of tests/cli/conftest.py'
    return _RECORDER.run(args, cwd, env)


def run_python_cli_subprocess(args: Sequence[str], *, cwd: Optional[Path] = None,
                              env: Optional[Mapping[str, str]] = None) -> subprocess.CompletedProcess[str]:
    merged = {**os.environ, **(env or {})}
    src = str(ROOT / 'src')
    existing = merged.get('PYTHONPATH', '')
    merged['PYTHONPATH'] = f'{src}:{existing}' if existing else src
    return subprocess.run(
        [sys.executable, '-m', 'eeglayoutlab.cli.main', *args],
        cwd=cwd or ROOT,
        env=merged,
        capture_output=True,
        text=True,
    )


def run_python_cli_inproc(args: Sequence[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    code = py_cli.main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def tree_bytes(directory: Path) -> dict[str, bytes]:
    """The files under ``directory``. In a test whose recording masks volatile members (``VOLATILE``) the same
    members are masked here, on both sides of the comparison."""
    if not directory.exists():
        return {}
    files = {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob('*'))
        if path.is_file()
    }
    recorder = _RECORDER
    if recorder is None or recorder.volatile is None:
        return files
    out = {}
    for name, data in files.items():
        try:
            out[name] = recorder.masked(data.decode('utf-8')).encode('utf-8')
        except UnicodeDecodeError:
            out[name] = data
    return out


def node_in_english(stderr: str) -> str:
    """The frozen Node command line's standard error as the Python one prints it: the message of each ``error:`` and
    ``failed:`` line as the app shows it in English (``cli.english``, plan 0007, slice 4); the rest as it is."""
    from eeglayoutlab.cli.english import english

    def line(text: str) -> str:
        for head in ('error: ', '  failed: '):
            if text.startswith(head):
                return head + english(text[len(head):])
        return text
    return '\n'.join(line(text) for text in stderr.split('\n'))
