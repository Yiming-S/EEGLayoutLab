"""Shared helpers for CLI parity tests against Node (``webapp/scripts/eeglayoutlab.mjs``)."""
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
NODE_CLI = ROOT / 'webapp/scripts/eeglayoutlab.mjs'
REQUIRED = os.environ.get('EEG_REQUIRE_SCHEMA_PARITY') == '1'


def node_executable() -> Optional[str]:
    found = shutil.which('node')
    if found:
        return found
    if REQUIRED:
        raise RuntimeError('EEG_REQUIRE_SCHEMA_PARITY=1 but Node is not available')
    return None


NODE = node_executable()
needs_node = pytest.mark.skipif(NODE is None, reason='Node is required to run the Node CLI parity reference')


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


def _node_cli_live(args: Sequence[str], cwd: Optional[Path], env: Optional[Mapping[str, str]]
                   ) -> subprocess.CompletedProcess[str]:
    assert NODE is not None
    return subprocess.run(
        [NODE, str(NODE_CLI), *args],
        cwd=cwd or ROOT,
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
    )


# --- What the host's command line answered, recorded (phase 4 plan, slice 1) ----------------------------------------
#
# ``webapp/scripts/eeglayoutlab.mjs`` is the Node host's command line and leaves with the host. Each call a test makes
# through ``run_node_cli`` is recorded in ``tests/cli/recorded/<module>/<test>.json``: its arguments, its exit status
# and output, and every file it wrote under the test's temporary directory. The temporary directory, the checkout and
# the interpreter are written as ``<tmp>``, ``<repo>`` and ``<python>``, so a recording does not depend on where or
# when it was made.
#
#   EEG_NODE_RECORDINGS=record   run the host and write the recordings (needs Node and the host);
#   EEG_NODE_RECORDINGS=replay   answer from the recordings, running nothing;
#   unset                 with Node and the host: run the host and, on the platform the recording was made on,
#                         require that it answers as recorded, so that a recording cannot drift while the host is in
#                         the repository; without them: replay.
#
# A recording names its platform. The host's answers hold numbers and identity members that differ between platforms
# (a worker's linear algebra, the runtime member that macOS leaves out), so on another platform the host is run and
# not held to the recording, and a replay there is skipped: the recordings pin macOS arm64 until they are also made
# on Linux (decision F6).
RECORDED = Path(__file__).resolve().parent / 'recorded'
PLATFORM = f'{platform.system()} {platform.machine()}'
NODE_CLI_MODE = os.environ.get('EEG_NODE_RECORDINGS', '')  # one switch for every recording of the host
# Members whose values depend on where a test runs: a cache key or an identity digest holds the absolute paths of
# the test's root and interpreter, and a fake worker's digest of a recording holds its path. A recording keeps
# ``<varies>`` in their place, and a replayed comparison masks both sides the same way (``tree_bytes``); while the
# host runs, the two sides are still compared whole. Cache keys are compared nowhere after the host leaves: the keys
# of 1.0 get their own tests (phase 4 plan, slice 14).
VOLATILE = {
    'test_evaluate_byte_parity_across_options_envelopes_priors_and_failures': ('key',),
    'test_study_byte_parity_across_noise_seeds_displacements_heads_and_partial_failure': ('key', 'identity_sha256'),
    'test_eeg_summary_and_prior_commands_match_node_on_fake_worker_and_real_edf': ('sha256', 'recording_sha256'),
}
_INTERPRETER_LINE = re.compile('(?m)^python .*$')
_HEX64 = re.compile('[0-9a-f]{64}|(?<=\\(key )[0-9a-f]{12}(?=\\))')  # a digest, or the short key a message names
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
        self.replaying = False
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

    def _message(self, text: str) -> str:
        """Standard output or error as it is recorded: places made neutral; the line that names the interpreter the
        host resolved, which depends on how this environment was made; and, in a test with volatile members, the
        digests and the short keys the messages name."""
        text = _INTERPRETER_LINE.sub('python <interpreter>', self.neutral(text))
        return text if self.volatile is None else _HEX64.sub('<varies>', text)

    def _tree(self) -> dict[str, bytes]:
        return {str(path.relative_to(self.tmp)): path.read_bytes()
                for path in sorted(self.tmp.rglob('*')) if path.is_file() and not path.is_symlink()}

    def _file(self, data: bytes) -> dict[str, str]:
        try:
            return {'text': self.masked(self.neutral(data.decode('utf-8')))}
        except UnicodeDecodeError:
            import base64
            return {'base64': base64.b64encode(data).decode('ascii')}

    def run(self, args: Sequence[str], cwd: Optional[Path], env: Optional[Mapping[str, str]]
            ) -> subprocess.CompletedProcess[str]:
        index = len(self.calls)
        request = {'args': [self.neutral(str(arg)) for arg in args], 'cwd': None if cwd is None else self.neutral(str(cwd)),
                   'env': {key: self.neutral(str(value)) for key, value in sorted((env or {}).items())}}
        live = NODE is not None and NODE_CLI.exists() and NODE_CLI_MODE != 'replay'
        if not live:
            if not self.same_platform:
                pytest.skip(f'{self.path.name} was recorded on another platform than {PLATFORM}')
            self.replaying = True
            call = self._expected(index, request)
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
        before = self._tree()
        done = _node_cli_live(args, cwd, env)
        after = self._tree()
        call = {**request, 'returncode': done.returncode, 'stdout': self._message(done.stdout),
                'stderr': self._message(done.stderr),
                'files': {name: self._file(data) for name, data in after.items() if before.get(name) != data},
                'removed': sorted(name for name in before if name not in after)}
        if NODE_CLI_MODE != 'record' and self.same_platform:
            expected = self._expected(index, request)
            assert call == expected, (f'the host\'s command line no longer answers as {self.path} records, call '
                                      f'{index}: ' + ', '.join(key for key in call if call[key] != expected.get(key)))
        self.calls.append(call)
        return done

    def _expected(self, index: int, request: dict[str, Any]) -> dict[str, Any]:
        if self.recorded is None or index >= len(self.recorded):
            pytest.fail(f'{self.path} has no recording of call {index}; record with EEG_NODE_RECORDINGS=record at a commit '
                        'that has the Node host', pytrace=False)
        call = self.recorded[index]
        assert {key: call[key] for key in request} == request, f'{self.path}: call {index} is another call'
        return call

    def finish(self) -> None:
        if NODE_CLI_MODE == 'record':
            if self.calls:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps({'schema': 'eeglayoutlab-node-cli-recording/1', 'platform': PLATFORM,
                                                 'calls': self.calls},
                                                indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
        elif self.recorded is not None and self.same_platform:
            assert len(self.calls) == len(self.recorded), (
                f'{self.path} records {len(self.recorded)} calls, the test made {len(self.calls)}')


def run_node_cli(args: Sequence[str], *, cwd: Optional[Path] = None,
                 env: Optional[Mapping[str, str]] = None) -> subprocess.CompletedProcess[str]:
    """What the host's command line answers ``args``: run now, and held to its recording, while the host is in the
    repository; read from the recording otherwise."""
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
    """The files under ``directory``. In a test whose recording masks volatile members (``VOLATILE``), and only
    when the host's side is replayed, the same members are masked here, on both sides of the comparison."""
    if not directory.exists():
        return {}
    files = {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob('*'))
        if path.is_file()
    }
    recorder = _RECORDER
    if recorder is None or recorder.volatile is None or not recorder.replaying:
        return files
    out = {}
    for name, data in files.items():
        try:
            out[name] = recorder.masked(data.decode('utf-8')).encode('utf-8')
        except UnicodeDecodeError:
            out[name] = data
    return out
