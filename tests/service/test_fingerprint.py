"""Interpreter identity (plan B9): port of webapp/scripts/check-abuse-limits.mjs 'cache keys carry the interpreter
identity off macOS only', plus the probe text and the real subprocess path: execFileSync's non-zero exit, 30 s
timeout, 1 MiB maxBuffer (the child is killed when it passes), ignored stderr and, off macOS, execvp's /bin/sh for a
file without a ``#!`` line, checked against Node's own module with fake interpreters.

Since optimization batch 3 Python's ``runtime_identity`` gives the fingerprint on every platform; Node's rule (none on
macOS) is ``key_parity_support.node_runtime_identity``, which the comparisons with Node use."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
import platform
import subprocess
import sys
import time

import pytest

from eeglayoutlab.jobs import fingerprint
from eeglayoutlab.jobs.fingerprint import PROBE, python_fingerprint, runtime_identity
from eeglayoutlab.schemas import jsjson

from .key_parity_support import needs_node, node_runtime_identity

NODE_SOURCE = Path(__file__).resolve().parents[2] / 'webapp/server/runtime/python-fingerprint.mjs'
FAKE = ('/opt/fake/python-a', '/opt/fake/python-b')


@pytest.fixture
def fresh_memo():
    # The memo lives for the process, as Node's; forget the fake interpreters around each test.
    for name in FAKE:
        fingerprint._memo.pop(name, None)
    yield
    for name in FAKE:
        fingerprint._memo.pop(name, None)


def test_probe_is_nodes():
    # The lines of ``PROBE`` in the Node host's runtime/python-fingerprint.mjs, as they were when the host left
    # (node-host-freeze).
    assert PROBE == '\n'.join([
        'import json, platform, sys',
        'versions = {}',
        'for name in ("numpy", "scipy"):',
        '    try:',
        '        versions[name] = __import__(name).__version__',
        '    except Exception:',
        '        versions[name] = None',
        'print(json.dumps({"python": sys.version.split()[0], "system": platform.system(), "machine": platform.machine(), **versions}, sort_keys=True))',
    ])


def test_cache_keys_carry_the_interpreter_identity_on_every_platform(fresh_memo, monkeypatch):
    calls = []

    def run(python, args):
        calls.append((python, args))
        return 'noise\n{"machine": "x86_64", "numpy": "2.1.0", "python": "3.11.9", "scipy": "1.14.1", "system": "Linux"}\n'

    value = python_fingerprint('/opt/fake/python-a', run)
    assert value == {'machine': 'x86_64', 'numpy': '2.1.0', 'python': '3.11.9', 'scipy': '1.14.1', 'system': 'Linux'}
    assert list(value) == ['machine', 'numpy', 'python', 'scipy', 'system']
    python_fingerprint('/opt/fake/python-a', run)
    assert len(calls) == 1 and calls[0] == ('/opt/fake/python-a', ['-I', '-c', PROBE])

    def fail(python, args):
        raise OSError('missing')

    assert python_fingerprint('/opt/fake/python-b', fail) == {'python': None}
    # Phase 4, slice 10: the fingerprint is the Node host's rule alone (``node_runtime_identity`` below); the
    # ``runtime`` of a key is ``runtime_identity``, read by the root's own file (the tests after this one).
    # Node's rule, restored for the comparisons with Node: none on macOS.
    monkeypatch.setattr(sys, 'platform', 'darwin')
    assert node_runtime_identity('/opt/fake/python-a') is None
    monkeypatch.setattr(sys, 'platform', 'linux')
    assert node_runtime_identity('/opt/fake/python-a') == value


@pytest.mark.parametrize('output', ['', 'noise', '{"python": "3.11.9"}\nnoise\n', '{"python": NaN}'])
def test_unparseable_probe_output_gives_a_null_python(output, fresh_memo):
    assert python_fingerprint('/opt/fake/python-a', lambda python, args: output) == {'python': None}


def test_last_line_after_javascript_trim(fresh_memo):
    # trim() removes U+FEFF and U+2028 but not U+0085; Python's strip() would differ on both.
    output = 'noise\r\n{"python": "3.11.9"}\r\n\u2028\ufeff'
    assert python_fingerprint('/opt/fake/python-a', lambda python, args: output) == {'python': '3.11.9'}


def test_real_interpreters(tmp_path):
    value = python_fingerprint(sys.executable)
    assert list(value) == ['machine', 'numpy', 'python', 'scipy', 'system']
    assert value['python'] == platform.python_version() and value['system'] == platform.system()
    fake = tmp_path / 'python'
    fake.write_text('not an interpreter', encoding='utf-8')  # not executable
    assert python_fingerprint(str(fake)) == {'python': None}
    assert python_fingerprint(str(tmp_path / 'missing')) == {'python': None}


# --- execFileSync's contract, with real processes ----------------------------------------------------------------

LINE = '{"machine": "x86_64", "numpy": "2.1.0", "python": "3.11.9", "scipy": "1.14.1", "system": "Linux"}'
PARSED = {'machine': 'x86_64', 'numpy': '2.1.0', 'python': '3.11.9', 'scipy': '1.14.1', 'system': 'Linux'}


def _fake(directory: Path, name: str, body: str, shebang: bool = True) -> str:
    path = directory / name
    path.write_text(('#!/bin/sh\n' if shebang else '') + body, encoding='utf-8')
    path.chmod(0o755)
    return str(path)


def _flood(total: int) -> str:
    """A probe whose output, ending in the JSON line, is ``total`` bytes long."""
    return f'head -c {total - len(LINE) - 2} /dev/zero | tr "\\000" x\nprintf "\\n%s\\n" \'{LINE}\'\n'


def _fakes(directory: Path) -> dict[str, tuple[str, object]]:
    """Fake interpreters and the fingerprint Node gives each (python-fingerprint.mjs with execFileSync)."""
    return {
        'ok': (_fake(directory, 'ok', f"echo noise >&2\nprintf '%s\\n' '{LINE}'\n"), PARSED),
        # execFileSync throws on a non-zero exit, even after a valid line.
        'exit-1': (_fake(directory, 'exit-1', f"printf '%s\\n' '{LINE}'\nexit 1\n"), {'python': None}),
        'signal': (_fake(directory, 'signal', f"printf '%s\\n' '{LINE}'\nkill -9 $$\n"), {'python': None}),
        # maxBuffer is 1 MiB: output of exactly 1 MiB is read, one byte more fails the call.
        'one-mib': (_fake(directory, 'one-mib', _flood(1024 * 1024)), PARSED),
        'over-one-mib': (_fake(directory, 'over-one-mib', _flood(1024 * 1024 + 1)), {'python': None}),
        # More than 1 MiB and then no end: the child is killed as soon as the limit is passed.
        'flood': (_fake(directory, 'flood', 'head -c 8388608 /dev/zero\nexec sleep 30\n'), {'python': None}),
        # stderr is ignored: a message after the probe line does not become the last line.
        'late-stderr': (_fake(directory, 'late-stderr', f"printf '%s\\n' '{LINE}'\necho late >&2\n"), PARSED),
        # No #! line: glibc's execvp (libuv off macOS) runs the file with /bin/sh; macOS's posix_spawn fails.
        'no-shebang': (_fake(directory, 'no-shebang', f"printf '%s\\n' '{LINE}'\n", shebang=False),
                       {'python': None} if sys.platform == 'darwin' else PARSED),
    }


def test_fake_interpreters_follow_exec_file_sync(tmp_path):
    for name, (python, expected) in _fakes(tmp_path).items():
        assert python_fingerprint(python) == expected, name


def test_a_hung_interpreter_times_out(tmp_path, monkeypatch):
    # Node kills the probe after 30 s and records {python: null}; the line printed after the sleep is never read.
    monkeypatch.setattr(fingerprint, '_TIMEOUT_SECONDS', 0.5)
    python = _fake(tmp_path, 'slow', f"sleep 5\nprintf '%s\\n' '{LINE}'\n")
    started = time.monotonic()
    assert python_fingerprint(python) == {'python': None}
    assert time.monotonic() - started < 4


def test_a_flooding_interpreter_is_killed_at_the_limit(tmp_path, monkeypatch):
    # execFileSync kills the probe as soon as its output passes 1 MiB, so an interpreter that floods its output
    # never fills the memory. The fake writes 64 MiB and then waits: reading on to the end would take until the
    # timeout (and hold all 64 MiB).
    monkeypatch.setattr(fingerprint, '_TIMEOUT_SECONDS', 4)
    python = _fake(tmp_path, 'flooding', 'head -c 67108864 /dev/zero\nexec sleep 30\n')
    started = time.monotonic()
    assert python_fingerprint(python) == {'python': None}
    assert time.monotonic() - started < 2


def test_a_file_without_a_shebang_runs_with_sh_off_macos(tmp_path):
    python = _fake(tmp_path, 'plain', f"printf '%s\\n' '{LINE}'\n", shebang=False)
    assert fingerprint._run(python, [], platform='linux').strip() == LINE
    with pytest.raises(OSError):
        fingerprint._run(python, [], platform='darwin')


def _path_fakes(base: Path) -> dict[str, Path]:
    """Four directories with an entry named ``fakepy``: no ``#!`` line (a), a ``#!`` line (b), a file without the
    x bit (c), a directory (d). Each executable prints the probe line with its own label."""
    dirs = {}
    for label in 'abcd':
        dirs[label] = base / label
        dirs[label].mkdir()
    for label, shebang in (('a', False), ('b', True)):
        _fake(dirs[label], 'fakepy', f"printf '%s\\n' '{{\"python\": \"{label}\"}}'\n", shebang=shebang)
    (dirs['c'] / 'fakepy').write_text('#!/bin/sh\necho c\n', encoding='utf-8')
    (dirs['d'] / 'fakepy').mkdir()
    return dirs


# PATH entries (from _path_fakes, '' for an empty entry) and what glibc's execvp runs for the bare name fakepy.
PATH_CASES = {
    'a:b': {'python': 'a'},  # the first file it can execute, through /bin/sh
    'b:a': {'python': 'b'},
    'c:a': {'python': 'a'},  # EACCES (no x bit) is skipped
    'd:a': {'python': 'a'},  # EACCES (a directory) is skipped
    'c:d': {'python': None},
    ':b': {'python': 'a'},  # an empty entry is the working directory (a)
}


def _path_value(dirs: dict[str, Path], spec: str) -> str:
    return ':'.join(str(dirs[label]) if label else '' for label in spec.split(':'))


def test_bare_names_are_searched_as_execvp_does_off_macos(tmp_path, monkeypatch):
    dirs = _path_fakes(tmp_path)
    monkeypatch.chdir(dirs['a'])
    for spec, expected in PATH_CASES.items():
        monkeypatch.setenv('PATH', _path_value(dirs, spec))
        try:
            output = fingerprint._run('fakepy', [], platform='linux')
            value = jsjson.parse(jsjson.js_trim(output).split('\n')[-1])
        except OSError:
            value = {'python': None}
        assert value == expected, spec


@needs_node
def test_fake_interpreters_match_node(tmp_path):
    fakes = _fakes(tmp_path)
    script = ("import { pythonFingerprint } from " + json.dumps(NODE_SOURCE.as_uri()) + ";\n"
              "console.log(JSON.stringify(process.argv.slice(1).map((python) => pythonFingerprint(python))));")
    output = subprocess.run(['node', '--input-type=module', '-e', script, *(python for python, _ in fakes.values())],
                            check=True, capture_output=True, text=True).stdout
    node = dict(zip(fakes, json.loads(output)))
    assert node == {name: expected for name, (_, expected) in fakes.items()}
    assert {name: python_fingerprint(python) for name, (python, _) in fakes.items()} == node


# --- The runtime of a key (phase 4, slice 10) ---------------------------------------------------------------------

def test_the_runtime_of_a_key_is_read_by_the_roots_file_and_remembered_while_its_directories_stand(tmp_path):
    from eeglayoutlab.jobs import fingerprint

    root = tmp_path / 'root'
    script = root / fingerprint.RUNTIME_SCRIPT
    script.parent.mkdir(parents=True)
    script.write_text('# the file', encoding='utf-8')
    (root / 'src/eeglayoutlab/__init__.py').write_text('', encoding='utf-8')  # the root holds the package (slice 13)
    conda, site = tmp_path / 'P/conda-meta', tmp_path / 'P/lib/site-packages'
    conda.mkdir(parents=True)
    site.mkdir(parents=True)
    answers = [{'platform': 'linux-64', 'distributions': {'numpy': '2.3.0 py311_0', 'python': '3.11.14 h_0'}}]
    calls = []

    def run(python, args):
        calls.append((python, args))
        return 'noise\n' + json.dumps({'runtime': answers[-1], 'watch': [str(conda), str(site)]}) + '\n'

    python = '/opt/fake/bin/python'
    first = fingerprint.runtime_identity(python, str(root), False, run)
    assert first == answers[0] and calls == [(python, ['-P', str(script)])]
    # Remembered: the same interpreter, root and kind, while the file and the directories keep their stamps.
    assert fingerprint.runtime_identity(python, str(root), False, run) == first and len(calls) == 1
    # The distributions of FEM are another reading, and so is another root's file.
    answers.append({'platform': 'linux-64', 'distributions': {**answers[0]['distributions'], 'simnibs': '4.6.0 cp311'}})
    assert fingerprint.runtime_identity(python, str(root), True, run) == answers[1]
    assert calls[-1] == (python, ['-P', str(script), '--fem']) and len(calls) == 2
    assert fingerprint.runtime_identity(python, str(root), False, run) == first and len(calls) == 2
    # A distribution added or removed (the directory's stamp moves), or another file of the root: read again.
    answers.append({'platform': 'linux-64', 'distributions': {'numpy': '2.4.0 py311_0', 'python': '3.11.14 h_0'}})
    (conda / 'numpy-2.4.0-py311_0.json').write_text('{}', encoding='utf-8')
    assert fingerprint.runtime_identity(python, str(root), False, run) == answers[2] and len(calls) == 3
    assert fingerprint.runtime_identity(python, str(root), False, run) == answers[2] and len(calls) == 3
    script.write_text('# the file, changed', encoding='utf-8')
    assert fingerprint.runtime_identity(python, str(root), False, run) == answers[2] and len(calls) == 4
    # No path of the answer is in what a key gets.
    assert str(tmp_path) not in json.dumps(fingerprint.runtime_identity(python, str(root), False, run))
    # A distribution named by the digest of its files (installed from a directory): no stamp tells that one of
    # its files changed, so the answer is not remembered and the interpreter is asked every time.
    answers.append({'platform': 'linux-64', 'distributions': {'nibabel': '5.3.3 files:' + 'a' * 64}})
    script.write_text('# the file, changed again', encoding='utf-8')
    before = len(calls)
    assert fingerprint.runtime_identity(python, str(root), False, run) == answers[3]
    answers.append({'platform': 'linux-64', 'distributions': {'nibabel': '5.3.3 files:' + 'b' * 64}})
    assert fingerprint.runtime_identity(python, str(root), False, run) == answers[4] and len(calls) == before + 2


def test_an_interpreter_that_cannot_give_its_runtime_has_none(tmp_path, monkeypatch):
    from eeglayoutlab.jobs import fingerprint

    root = tmp_path / 'root'
    (root / fingerprint.RUNTIME_SCRIPT).parent.mkdir(parents=True)
    (root / fingerprint.RUNTIME_SCRIPT).write_text('', encoding='utf-8')

    def fail(python, args):
        raise OSError('missing')

    for index, run in enumerate((fail, lambda python, args: '', lambda python, args: 'not json\n',
                                 lambda python, args: '{"runtime": {"platform": "x"}, "watch": []}\n',
                                 lambda python, args: '{"runtime": {"distributions": {}}, "watch": []}\n',
                                 lambda python, args: '{"runtime": 3, "watch": []}\n')):
        assert fingerprint.runtime_identity(f'/opt/fake/python-{index}', str(root), False, run) == {'python': None}
    # A failure is remembered for a minute, not for the life of the process: then the interpreter is asked again.
    calls = []

    def flaky(python, args):
        calls.append(python)
        if len(calls) == 1:
            raise OSError('busy')
        return '{"runtime": {"platform": "linux-64", "distributions": {"python": "3.11.14 h_0"}}, "watch": []}\n'

    python = '/opt/fake/python-flaky'
    assert fingerprint.runtime_identity(python, str(root), False, flaky) == {'python': None}
    assert fingerprint.runtime_identity(python, str(root), False, flaky) == {'python': None} and len(calls) == 1
    monkeypatch.setattr(fingerprint, '_FAILURE_SECONDS', 0.0)
    fingerprint._runtime_memo.clear()
    calls.clear()
    assert fingerprint.runtime_identity(python, str(root), False, flaky) == {'python': None}
    assert fingerprint.runtime_identity(python, str(root), False, flaky)['platform'] == 'linux-64' and len(calls) == 2


def test_the_real_interpreter_names_its_platform_and_distributions_without_a_path():
    from eeglayoutlab.jobs import fingerprint

    root = str(Path(__file__).resolve().parents[2])
    plain = fingerprint.runtime_identity(sys.executable, root)
    fem = fingerprint.runtime_identity(sys.executable, root, True)
    assert list(plain) == ['distributions', 'platform'] and re.fullmatch(r'[a-z]+-[a-z0-9]+', plain['platform'])
    assert list(plain['distributions']) == sorted(plain['distributions'])
    assert {'python', 'numpy', 'scipy'} <= set(plain['distributions'])
    assert all(re.fullmatch(r'\S+ \S+', value) for value in fem['distributions'].values())
    assert {name: fem['distributions'][name] for name in plain['distributions']} == plain['distributions']
    assert set(fem['distributions']) - set(plain['distributions']) <= {'simnibs', 'mumps-seq', 'mumps-mpi',
                                                                        'python-mumps', 'libscotch'}
    text = json.dumps(fem)
    assert '/' not in text and os.path.expanduser('~') not in text
