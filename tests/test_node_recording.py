"""The recorder of the Node host's runs (``tests/node_recording.py``), tested without Node: a function stands in for
the host. And the recordings in the repository: each is whole and names no place of the machine that made it."""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
import re
import subprocess

import pytest

import node_recording

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = 'const host = await import(`${spec.webapp}/server/records.mjs`)'  # read as a run of the host
MACHINE = re.compile(r'/Users/|/home/|/var/folders/|pytest-of-|/private/tmp/')
PLATFORM = node_recording.PLATFORM  # this machine's, before any test names another


def forbidden(argv, **kwargs):
    raise AssertionError(f'the host was run: {argv}')


def session(monkeypatch, base: Path, mode: str, recorded: Path, host=forbidden, platform=None) -> None:
    monkeypatch.setattr(node_recording, 'MODE', mode)
    monkeypatch.setattr(node_recording, '_base', str(base))
    monkeypatch.setattr(node_recording, 'RECORDED', recorded)
    monkeypatch.setattr(node_recording, 'LOG', None)
    monkeypatch.setattr(node_recording, '_run', host)
    monkeypatch.setattr(node_recording, '_live_node', '26.5.0')  # the installed Node is not asked
    if platform is not None:
        monkeypatch.setattr(node_recording, 'PLATFORM', platform)


def prepare(base: Path, top: str) -> tuple[list[str], Path]:
    """A test's temporary directory: a specification that names a root, the root, and what else the test keeps."""
    root = base / top / 'root'
    (root / 'results').mkdir(parents=True)
    (root / 'old.json').write_text('{}')
    (root / 'results/kept.json').write_text('1')
    (root / 'was-a-link').symlink_to(root / 'old.json')
    (root / 'was-a-file').write_text('file')
    (root / 'locked').mkdir()
    (root / 'locked/inner.json').write_text('2')
    os.chmod(root / 'locked', 0o500)
    spec = base / top / 'node' / 'spec.json'
    spec.parent.mkdir()
    spec.write_text(json.dumps({'root': str(root), 'webapp': str(ROOT / 'webapp')}))
    return ['node', '--input-type=module', '-e', SCRIPT, str(spec)], root


def a_host(status: int = 0, said: str = 'done'):
    """What a driver does: reads the specification, writes records into the root it names, answers on stdout."""
    def run(argv, **kwargs):
        spec = json.loads(Path(argv[-1]).read_text())
        root = Path(spec['root'])
        (root / 'made').mkdir()
        (root / 'made/record.json').write_text(json.dumps({'at': str(root), 'said': said}))
        os.chmod(root / 'made/record.json', 0o640)
        (root / 'made/bytes.bin').write_bytes(b'\xff\x00\xfe')
        (root / 'made/link').symlink_to(root / 'results/kept.json')
        (root / 'old.json').unlink()
        (root / 'was-a-link').unlink(); (root / 'was-a-link').write_text('now a file')
        (root / 'was-a-file').unlink(); (root / 'was-a-file').mkdir(); (root / 'was-a-file/in').write_text('3')
        os.chmod(root / 'locked', 0o700); (root / 'locked/inner.json').write_text('4'); os.chmod(root / 'locked', 0o500)
        (root.parent / 'beside.json').write_text(f'beside {root}')
        out, err = f'{said} in {root}\n', f'python is {node_recording.sys.executable} for {spec["webapp"]}\n'
        text = kwargs.get('text')
        done = subprocess.CompletedProcess(argv, status, out if text else out.encode(), err if text else err.encode())
        if kwargs.get('check') and status:
            raise subprocess.CalledProcessError(status, argv, done.stdout, done.stderr)
        return done
    return run


def tree(top: Path) -> dict[str, object]:
    """Every entry under ``top``: kind, mode and content, with ``top`` written as ``<top>``."""
    out: dict[str, object] = {}
    for path in sorted(top.rglob('*')):
        name = path.relative_to(top).as_posix()
        if path.is_symlink():
            out[name] = ('link', os.readlink(path).replace(str(top), '<top>'))
        elif path.is_dir():
            out[name] = ('dir', oct(path.stat().st_mode & 0o7777))
        else:
            out[name] = ('file', oct(path.stat().st_mode & 0o7777), path.read_bytes().replace(str(top).encode(), b'<top>'))
    return out


@pytest.fixture(autouse=True)
def _writable_again(tmp_path):
    yield
    for path in tmp_path.rglob('locked'):
        os.chmod(path, 0o700)


def recordings(recorded: Path) -> list[dict]:
    return [json.loads(gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass'))
            for path in sorted(recorded.rglob('*.json.gz'))]


def test_a_recorded_run_is_replayed_in_another_session_as_the_host_left_it(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    first, second = tmp_path / 'session-1', tmp_path / 'elsewhere/session-2'
    argv, root = prepare(first, 'test_a0')
    session(monkeypatch, first, 'record', recorded, a_host(status=3))
    made = node_recording.run(argv, capture_output=True, text=True)
    assert (made.returncode, made.stdout) == (3, f'done in {root}\n')
    left = tree(first / 'test_a0')

    # Another base directory, another name for the test's directory, and something of the service's own beside it.
    argv, root = prepare(second, 'test_b7')
    (second / 'test_b7/service-state.json').write_text('written by the service under test, with the time of now')
    session(monkeypatch, second, 'replay', recorded)
    again = node_recording.run(argv, capture_output=True, text=True)
    assert (again.returncode, again.stdout) == (3, f'done in {root}\n')
    assert again.stderr == f'python is {node_recording.sys.executable} for {ROOT}/webapp\n'
    now = tree(second / 'test_b7')
    assert now.pop('service-state.json')[0] == 'file'
    assert now == left
    assert {name: kind[0] for name, kind in now.items() if name.startswith('root/was')} == {
        'root/was-a-file': 'dir', 'root/was-a-file/in': 'file', 'root/was-a-link': 'file'}
    assert now['root/locked'] == ('dir', '0o500') and now['root/locked/inner.json'][2] == b'4'
    assert now['root/made/record.json'][1] == '0o640' and now['root/made/bytes.bin'][2] == b'\xff\x00\xfe'
    assert now['root/made/link'] == ('link', '<top>/root/results/kept.json') and 'root/old.json' not in now
    assert now['beside.json'][2] == b'beside <top>/root'


def test_a_recording_names_no_place_of_its_session(tmp_path, monkeypatch):
    recorded, base = tmp_path / 'recorded', tmp_path / 'session'
    argv, _ = prepare(base, 'test_a0')
    session(monkeypatch, base, 'record', recorded, a_host())
    node_recording.run(argv, capture_output=True, text=True)
    (only,) = sorted(recorded.rglob('*.json.gz'))
    text = gzip.decompress(only.read_bytes()).decode()
    assert str(tmp_path) not in text and str(ROOT) not in text and node_recording.sys.executable not in text
    assert '<tmp0>/root' in text and 'python is <python> for <repo>/webapp' in text
    document = json.loads(text)
    assert only.name == node_recording._digest(document['request']) + '.json.gz'
    assert (recorded / 'PLATFORM').read_text() == node_recording.PLATFORM + '\n'
    assert only.read_bytes()[4:8] == b'\x00\x00\x00\x00'  # no time in the file: the same bytes each time


@pytest.mark.parametrize('change', ['specification', 'a file under the root', 'a mode under the root', 'the command'])
def test_a_run_that_sees_something_else_has_no_recording(tmp_path, monkeypatch, change):
    recorded, base = tmp_path / 'recorded', tmp_path / 'session'
    argv, _ = prepare(base, 'test_a0')
    session(monkeypatch, base, 'record', recorded, a_host())
    node_recording.run(argv, capture_output=True, text=True)

    argv, root = prepare(tmp_path / 'again', 'test_a0')
    if change == 'specification':
        spec = Path(argv[-1]); spec.write_text(spec.read_text().replace('"webapp"', '"more": 1, "webapp"'))
    elif change == 'a file under the root':
        (root / 'results/kept.json').write_text('another')
    elif change == 'a mode under the root':
        os.chmod(root / 'results/kept.json', 0o600)
    else:
        argv.insert(1, '--stack-size=4000')
    session(monkeypatch, tmp_path / 'again', 'replay', recorded)
    with pytest.raises(AssertionError, match='no recording of this run of the Node host'):
        node_recording.run(argv, capture_output=True, text=True)
    assert not (root / 'made').exists()


def test_a_second_answer_that_differs_marks_the_recording_and_the_first_answer_stays(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'

    def once(name, mode, host):
        argv, _ = prepare(tmp_path / name, 'test_a0')
        session(monkeypatch, tmp_path / name, mode, recorded, host)
        return node_recording.run(argv, capture_output=True, text=True)

    once('one', 'record', a_host(said='first'))
    once('two', 'record', a_host(said='first'))
    assert [document['repeatable'] for document in recordings(recorded)] == [True]
    assert once('three', 'verify', a_host(said='first')).stdout.startswith('first in ')
    with pytest.raises(AssertionError, match='no longer answers as recorded .*: stdout, written'):
        once('four', 'verify', a_host(said='other'))

    once('five', 'record', a_host(said='second'))
    (document,) = recordings(recorded)
    assert document['repeatable'] is False and document['stdout'] == 'first in <tmp0>/root\n'  # the first answer stays


def test_a_failing_run_is_an_answer_too(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    argv, _ = prepare(tmp_path / 'one', 'test_a0')
    session(monkeypatch, tmp_path / 'one', 'record', recorded, a_host(status=1))
    with pytest.raises(subprocess.CalledProcessError) as live:
        node_recording.run(argv, capture_output=True, text=True, check=True)
    argv, root = prepare(tmp_path / 'two', 'test_a0')
    session(monkeypatch, tmp_path / 'two', 'replay', recorded)
    with pytest.raises(subprocess.CalledProcessError) as replayed:
        node_recording.run(argv, capture_output=True, text=True, check=True)
    assert (replayed.value.returncode, replayed.value.stdout) == (1, f'done in {root}\n') and live.value.returncode == 1
    assert (root / 'made/record.json').exists()


def test_output_comes_back_as_bytes_where_the_caller_asked_for_bytes(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    argv, _ = prepare(tmp_path / 'one', 'test_a0')
    session(monkeypatch, tmp_path / 'one', 'record', recorded, a_host())
    assert isinstance(node_recording.run(argv, capture_output=True).stdout, bytes)
    argv, root = prepare(tmp_path / 'two', 'test_a0')
    session(monkeypatch, tmp_path / 'two', 'replay', recorded)
    assert node_recording.run(argv, capture_output=True).stdout == f'done in {root}\n'.encode()
    argv, root = prepare(tmp_path / 'three', 'test_a0')
    session(monkeypatch, tmp_path / 'three', 'replay', recorded)
    assert node_recording.run(argv).stdout is None


def test_on_another_platform_a_replay_is_skipped_and_verify_checks_nothing(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    argv, _ = prepare(tmp_path / 'one', 'test_a0')
    session(monkeypatch, tmp_path / 'one', 'record', recorded, a_host(said='first'))
    node_recording.run(argv, capture_output=True, text=True)

    argv, root = prepare(tmp_path / 'two', 'test_a0')
    session(monkeypatch, tmp_path / 'two', 'replay', recorded, platform='Plan9 mips')
    with pytest.raises(pytest.skip.Exception, match='recorded on'):
        node_recording.run(argv, capture_output=True, text=True)
    assert not (root / 'made').exists()
    session(monkeypatch, tmp_path / 'two', 'verify', recorded, a_host(said='other'), platform='Plan9 mips')
    assert node_recording.run(argv, capture_output=True, text=True).stdout.startswith('other in ')


def test_places_named_on_standard_input_or_in_the_environment_are_the_runs_too(tmp_path, monkeypatch):
    """A driver that is given its root on standard input, inside a string of JSON, and a second one in its
    environment; it also prints a place of pytest's directory that nothing named."""
    def stdin_host(argv, **kwargs):
        asked = json.loads(json.loads(kwargs['input'])['queue_json'])
        root, other = Path(asked['root']), Path(kwargs['env']['EEG_OTHER_ROOT'])
        (root / 'state.json').write_text(json.dumps({'root': str(root)}))
        (other / 'seen').write_text('1')
        return subprocess.CompletedProcess(argv, 0, f'{root} and {other}; also {root.parents[1]}/unnamed/x\n', '')

    def call(base: Path, queue: str = '{}'):
        root, other = base / 'test_a0/science', base / 'test_a0/other'
        root.mkdir(parents=True); other.mkdir()
        (root / 'queue.json').write_text(queue)
        asked = json.dumps({'queue_json': json.dumps({'root': str(root)})})
        return root, other, node_recording.run(
            ['node', '--input-type=module', '-e', SCRIPT], input=asked, capture_output=True, text=True,
            env={**os.environ, 'EEG_OTHER_ROOT': str(other)})

    recorded = tmp_path / 'recorded'
    session(monkeypatch, tmp_path / 'one', 'record', recorded, stdin_host)
    call(tmp_path / 'one')
    (only,) = sorted(recorded.rglob('*.json.gz'))
    text = gzip.decompress(only.read_bytes()).decode()
    assert str(tmp_path) not in text and not MACHINE.search(text)
    document = json.loads(text)
    assert '<tmp0>/science' in document['request']['input'] and document['request']['env'] == {'EEG_OTHER_ROOT': '<tmp0>/other'}
    assert sorted(document['written']) == ['<tmp0>/other/seen', '<tmp0>/science/state.json']
    assert document['stdout'] == '<tmp0>/science and <tmp0>/other; also <base>/unnamed/x\n'

    session(monkeypatch, tmp_path / 'two', 'replay', recorded)
    root, other, again = call(tmp_path / 'two')
    assert again.stdout == f'{root} and {other}; also {tmp_path}/two/unnamed/x\n'
    assert json.loads((root / 'state.json').read_text()) == {'root': str(root)} and (other / 'seen').read_text() == '1'
    # The same call in a third session is answered; with another file under the root named on standard input, not.
    session(monkeypatch, tmp_path / 'three', 'replay', recorded)
    assert call(tmp_path / 'three')[2].returncode == 0
    session(monkeypatch, tmp_path / 'four', 'replay', recorded)
    with pytest.raises(AssertionError, match='no recording of this run of the Node host') as missed:
        call(tmp_path / 'four', queue='{"changed": 1}')
    assert 'differs in 1: <tmp0>/science/queue.json' in str(missed.value)
    assert not (tmp_path / 'four/test_a0/science/state.json').exists()


def test_verify_holds_the_host_to_what_it_answered_with_files_beside_the_named_paths(tmp_path, monkeypatch):
    """A file beside a named path that the run does not touch is no part of its answer, when recording and when
    verifying; one the run changes is."""
    def beside_host(extra: str = ''):
        def run(argv, **kwargs):
            root = Path(json.loads(Path(argv[-1]).read_text())['root'])
            (root / 'made.json').write_text('1')
            if extra:
                (root.parent / 'untouched.py').write_text(extra)
            return subprocess.CompletedProcess(argv, 0, 'ok', '')
        return run

    def once(name: str, mode: str, host):
        argv, root = prepare(tmp_path / name, 'test_a0')
        (root.parent / 'untouched.py').write_text('print(1)\n')
        session(monkeypatch, tmp_path / name, mode, recorded, host)
        return node_recording.run(argv, capture_output=True, text=True)

    recorded = tmp_path / 'recorded'
    once('one', 'record', beside_host())
    (document,) = recordings(recorded)
    assert sorted(document['written']) == ['<tmp0>/root/made.json']
    assert once('two', 'verify', beside_host()).stdout == 'ok'
    with pytest.raises(AssertionError, match='no longer answers as recorded .*: written'):
        once('three', 'verify', beside_host(extra='changed'))


def test_verify_holds_a_recording_that_is_not_repeatable_to_its_status_and_output(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'

    def timed(stamp: str, said: str = 'done', status: int = 0):
        def run(argv, **kwargs):
            root = Path(json.loads(Path(argv[-1]).read_text())['root'])
            (root / 'job.json').write_text(json.dumps({'at': stamp}))
            return subprocess.CompletedProcess(argv, status, said, '')
        return run

    def once(name: str, mode: str, host):
        argv, _ = prepare(tmp_path / name, 'test_a0')
        session(monkeypatch, tmp_path / name, mode, recorded, host)
        return node_recording.run(argv, capture_output=True, text=True)

    once('one', 'record', timed('10:00'))
    once('two', 'record', timed('10:01'))
    assert recordings(recorded)[0]['repeatable'] is False
    assert once('three', 'verify', timed('10:02')).stdout == 'done'
    with pytest.raises(AssertionError, match='no longer answers as recorded .*: stdout'):
        once('four', 'verify', timed('10:03', said='other'))
    with pytest.raises(AssertionError, match='no longer answers as recorded .*: returncode'):
        once('five', 'verify', timed('10:04', status=2))


def test_the_recordings_are_one_platforms_and_one_nodes(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    argv, _ = prepare(tmp_path / 'one', 'test_a0')
    session(monkeypatch, tmp_path / 'one', 'record', recorded, a_host())
    here = {'node': '26.5.0', 'insertionLimit': 7}
    assert node_recording.node_generation(lambda: here) == here and node_recording.recorded_node() == here
    node_recording.run(argv, capture_output=True, text=True)

    # Another Node, or another platform, may not add to them.
    with pytest.raises(RuntimeError, match='made under Node 26.5.0, not 24.22.3'):
        node_recording.node_generation(lambda: {'node': '24.22.3', 'insertionLimit': 2})
    argv, root = prepare(tmp_path / 'two', 'test_a0')
    session(monkeypatch, tmp_path / 'two', 'record', recorded, a_host(), platform='Plan9 mips')
    with pytest.raises(RuntimeError, match='made on .*, not on Plan9 mips'):
        node_recording.run(argv, capture_output=True, text=True)
    assert not (root / 'made').exists() and len(recordings(recorded)) == 1

    # A replay tells the tests the Node that recorded, and asks no Node. On the platform of the recordings, verify
    # holds the host to them under the Node that recorded and checks nothing under another.
    session(monkeypatch, tmp_path / 'two', 'replay', recorded, platform=PLATFORM)
    assert node_recording.node_generation(forbidden) == here
    session(monkeypatch, tmp_path / 'two', 'verify', recorded, a_host(said='other'), platform=PLATFORM)
    with pytest.raises(AssertionError, match='no longer answers as recorded'):
        node_recording.run(argv, capture_output=True, text=True)
    argv, _ = prepare(tmp_path / 'three', 'test_a0')
    session(monkeypatch, tmp_path / 'three', 'verify', recorded, a_host(said='other'), platform=PLATFORM)
    monkeypatch.setattr(node_recording, '_live_node', '24.22.3')
    assert node_recording.run(argv, capture_output=True, text=True).stdout.startswith('other in ')
    for mode in ('', 'verify'):
        monkeypatch.setattr(node_recording, 'MODE', mode)
        assert node_recording.node_generation(lambda: {'node': '24.22.3'}) == {'node': '24.22.3'}
    assert node_recording.recorded_node() == here


def test_the_directory_a_run_works_in_is_part_of_what_it_sees(tmp_path, monkeypatch):
    """A run given no path but its working directory: the directory is neutral in the recording, what the run
    writes there is kept, and another content there is another run."""
    def cwd_host(argv, **kwargs):
        here = Path(kwargs['cwd'])
        (here / 'out.json').write_text((here / 'in.json').read_text().upper())
        return subprocess.CompletedProcess(argv, 0, f'in {here}', '')

    def call(base: Path, content: str = 'abc'):
        work = base / 'test_a0' / 'work'
        work.mkdir(parents=True)
        (work / 'in.json').write_text(content)
        return work, node_recording.run(['node', '--input-type=module', '-e', SCRIPT], cwd=work, capture_output=True,
                                        text=True)

    recorded = tmp_path / 'recorded'
    session(monkeypatch, tmp_path / 'one', 'record', recorded, cwd_host)
    call(tmp_path / 'one')
    (document,) = recordings(recorded)
    assert document['request']['cwd'] == '<tmp0>/work' and sorted(document['written']) == ['<tmp0>/work/out.json']
    session(monkeypatch, tmp_path / 'two', 'replay', recorded)
    work, again = call(tmp_path / 'two')
    assert again.stdout == f'in {work}' and (work / 'out.json').read_text() == 'ABC'
    session(monkeypatch, tmp_path / 'three', 'replay', recorded)
    with pytest.raises(AssertionError, match='differs in 1: <tmp0>/work/in.json'):
        call(tmp_path / 'three', content='abd')


def key(n: int) -> str:
    return f'{n:064x}'


def keyed(base: Path, top: str, named: list[str], unnamed: list[str] = (), same: bool = False) -> tuple[list[str], Path]:
    """A root with a record under each key: the specification names the keys of ``named`` in its steps, the keys of
    ``unnamed`` are only in the root (their records differ by ``n`` unless ``same``)."""
    root = base / top / 'root'
    for n, value in enumerate([*named, *unnamed]):
        (root / 'jobs' / value).mkdir(parents=True)
        (root / 'jobs' / value / 'cache.json').write_text(json.dumps({'key': value, 'n': 0 if same else n}))
    spec = base / top / 'node' / 'spec.json'
    spec.parent.mkdir()
    spec.write_text(json.dumps({'root': str(root), 'webapp': str(ROOT / 'webapp'),
                                'steps': [f'/api/jobs/{value}' for value in named]}))
    return ['node', '--input-type=module', '-e', SCRIPT, str(spec)], root


def keyed_host(computed: str):
    """Answers each step with its key, writes a receipt beside each record, and a key of its own making."""
    def run(argv, **kwargs):
        spec = json.loads(Path(argv[-1]).read_text())
        root = Path(spec['root'])
        named = [step.rsplit('/', 1)[1] for step in spec['steps']]
        for value in named:
            (root / 'jobs' / value / 'receipt.json').write_text(json.dumps({'of': value, 'made': computed}))
        (root / 'jobs' / computed).mkdir()
        return subprocess.CompletedProcess(argv, 0, json.dumps({'answered': named, 'made': computed}), '')
    return run


def test_a_run_whose_keys_are_those_of_another_session_is_answered_by_its_shape(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    argv, _ = keyed(tmp_path / 'one', 'test_a0', [key(1), key(2)], [key(3)])
    session(monkeypatch, tmp_path / 'one', 'record', recorded, keyed_host(key(9)))
    node_recording.run(argv, capture_output=True, text=True)
    (document,) = recordings(recorded)
    assert document['hex'] == [key(1), key(2), key(3)] and document['shape']

    # The same fixture where every key is another, and sorts another way.
    argv, root = keyed(tmp_path / 'two', 'test_a0', [key(0xf2), key(0xf1)], [key(0xa0)])
    session(monkeypatch, tmp_path / 'two', 'replay', recorded)
    again = node_recording.run(argv, capture_output=True, text=True)
    assert json.loads(again.stdout) == {'answered': [key(0xf2), key(0xf1)], 'made': key(9)}
    assert json.loads((root / 'jobs' / key(0xf2) / 'receipt.json').read_text()) == {'of': key(0xf2), 'made': key(9)}
    assert json.loads((root / 'jobs' / key(0xf1) / 'receipt.json').read_text()) == {'of': key(0xf1), 'made': key(9)}
    assert sorted(path.name for path in (root / 'jobs').iterdir()) == sorted([key(9), key(0xa0), key(0xf1), key(0xf2)])
    assert not (root / 'jobs' / key(0xa0) / 'receipt.json').exists()


def test_records_that_are_alike_are_told_apart_by_the_order_the_specification_names_them_in():
    """The files the command is given are numbered before the named paths are walked, whatever the walk's order
    (which follows digests: among these variants the walk reaches the records before the specification, and after)."""
    def shape(variant: int, first: str, second: str, given: bool = True):
        item = lambda text: {'kind': 'file', 'mode': 0o644, 'text': text}  # noqa: E731
        tree = {'<tmp0>/root': {'kind': 'dir', 'mode': 0o755},
                **{f'<tmp0>/root/{value}': item('{"same": true}') for value in (first, second)},
                '<tmp0>/node/spec.json': item(json.dumps({'steps': [first, second], 'variant': variant}))}
        request = {'argv': ['-e', SCRIPT, '<tmp0>/node/spec.json'], 'cwd': None, 'input': None, 'env': None}
        return node_recording._shape(request, tree, ['<tmp0>/node/spec.json'] if given else [])

    for variant in range(12):
        one, other = shape(variant, key(1), key(2)), shape(variant, key(0xf2), key(0xf1))
        assert one is not None and other is not None, variant
        assert one[0] == other[0] and one[1] == [key(1), key(2)] and other[1] == [key(0xf2), key(0xf1)], variant
    # Not given to the command, the specification is walked like the rest: before the records, or after them.
    assert {shape(variant, key(1), key(2), given=False) is None for variant in range(12)} == {True, False}


@pytest.mark.parametrize('change', ['one key where there were two', 'another record', 'a key used twice'])
def test_a_run_of_another_shape_has_no_recording(tmp_path, monkeypatch, change):
    recorded = tmp_path / 'recorded'
    argv, _ = keyed(tmp_path / 'one', 'test_a0', [key(1), key(2)], [key(3)])
    session(monkeypatch, tmp_path / 'one', 'record', recorded, keyed_host(key(9)))
    node_recording.run(argv, capture_output=True, text=True)
    named, unnamed = {'one key where there were two': ([key(5)], [key(6), key(7)]),
                      'another record': ([key(5), key(6)], [key(7), key(8)]),
                      'a key used twice': ([key(5), key(5)], [key(7)])}[change]
    if change == 'a key used twice':
        argv, root = keyed(tmp_path / 'two', 'test_a0', [key(5), key(6)], [key(7)])
        spec = Path(argv[-1]); spec.write_text(spec.read_text().replace(key(6), key(5), 1))
    else:
        argv, root = keyed(tmp_path / 'two', 'test_a0', named, unnamed)
    session(monkeypatch, tmp_path / 'two', 'replay', recorded)
    with pytest.raises(AssertionError, match='no recording of this run of the Node host'):
        node_recording.run(argv, capture_output=True, text=True)


def test_two_recordings_of_one_shape_answer_nothing(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    for name, first in (('one', 1), ('two', 4)):
        argv, _ = keyed(tmp_path / name, 'test_a0', [key(first), key(first + 1)])
        session(monkeypatch, tmp_path / name, 'record', recorded, keyed_host(key(9)))
        node_recording.run(argv, capture_output=True, text=True)
    one, two = recordings(recorded)
    assert one['shape'] == two['shape'] and one['request'] != two['request']
    argv, root = keyed(tmp_path / 'three', 'test_a0', [key(0x31), key(0x32)])
    session(monkeypatch, tmp_path / 'three', 'replay', recorded)
    with pytest.raises(AssertionError, match='2 recordings have its shape'):
        node_recording.run(argv, capture_output=True, text=True)
    # Each still answers the run it was made from.
    argv, root = keyed(tmp_path / 'four', 'test_a0', [key(4), key(5)])
    session(monkeypatch, tmp_path / 'four', 'replay', recorded)
    assert json.loads(node_recording.run(argv, capture_output=True, text=True).stdout)['answered'] == [key(4), key(5)]


def test_records_that_only_their_keys_tell_apart_give_no_shape(tmp_path, monkeypatch):
    recorded = tmp_path / 'recorded'
    argv, _ = keyed(tmp_path / 'one', 'test_a0', [key(1)], [key(2), key(3)], same=False)
    session(monkeypatch, tmp_path / 'one', 'record', recorded, keyed_host(key(9)))
    node_recording.run(argv, capture_output=True, text=True)
    assert recordings(recorded)[0]['shape']
    # Two records with the same content under keys the specification does not name: no order another session finds.
    recorded = tmp_path / 'recorded-2'
    argv, _ = keyed(tmp_path / 'two', 'test_a0', [key(1)], [key(2), key(3)], same=True)
    session(monkeypatch, tmp_path / 'two', 'record', recorded, keyed_host(key(9)))
    node_recording.run(argv, capture_output=True, text=True)
    (document,) = recordings(recorded)
    assert document['shape'] is None and document['hex'] == []
    argv, _ = keyed(tmp_path / 'three', 'test_a0', [key(1)], [key(2), key(3)], same=True)
    session(monkeypatch, tmp_path / 'three', 'replay', recorded)
    assert json.loads(node_recording.run(argv, capture_output=True, text=True).stdout)['answered'] == [key(1)]
    argv, _ = keyed(tmp_path / 'four', 'test_a0', [key(5)], [key(6), key(7)], same=True)
    session(monkeypatch, tmp_path / 'four', 'replay', recorded)
    with pytest.raises(AssertionError, match='no recording of this run of the Node host'):
        node_recording.run(argv, capture_output=True, text=True)


def test_on_a_replay_values_are_compared_without_their_keys_and_whole_otherwise(monkeypatch):
    one, two = key(1), key(2)
    ours = {'answers': [f'{{"key":"{one}","n":1}}', ('GET', f'/jobs/{one}')], f'jobs/{one}/job.json': f'of {one}'.encode(),
            'seen': {one, 'plain'}, 'count': 3, 'short': 'a' * 63, 'long': 'b' * 65}
    theirs = {'answers': [f'{{"key":"{two}","n":1}}', ('GET', f'/jobs/{two}')], f'jobs/{two}/job.json': f'of {two}'.encode(),
              'seen': {two, 'plain'}, 'count': 3, 'short': 'a' * 63, 'long': 'b' * 65}
    monkeypatch.setattr(node_recording, 'MODE', 'replay')
    assert node_recording.keyless(ours) == node_recording.keyless(theirs)
    assert ['jobs/<hex>/job.json', b'of <hex>'] in node_recording.keyless(ours)
    assert ['short', 'a' * 63] in node_recording.keyless(ours) and ['long', 'b' * 65] in node_recording.keyless(ours)
    for change in ({'count': 4}, {'answers': [theirs['answers'][0].replace('"n":1', '"n":2'), theirs['answers'][1]]},
                   {'seen': {two}}, {f'jobs/{two}/job.json': b'of another'}):
        assert node_recording.keyless(ours) != node_recording.keyless({**theirs, **change})
    # Two records under two keys stay two records.
    assert len(node_recording.keyless({f'jobs/{one}': 'x', f'jobs/{two}': 'x'})) == 2
    for mode in ('', 'record', 'verify'):
        monkeypatch.setattr(node_recording, 'MODE', mode)
        assert node_recording.keyless(ours) is ours and node_recording.keyless(ours) != node_recording.keyless(theirs)


def test_only_a_run_of_the_host_is_recorded(tmp_path, monkeypatch):
    driver = tmp_path / 'driver.mjs'
    driver.write_text("import { x } from '../../webapp/server/x.mjs'\n")
    plain = tmp_path / 'plain.mjs'
    plain.write_text("import fs from 'node:fs'\n")
    assert node_recording.is_host_run(['node', str(driver), 'spec.json'])
    assert node_recording.is_host_run(['/usr/local/bin/node', '--input-type=module', '-e', SCRIPT])
    assert not node_recording.is_host_run(['node', str(plain)])
    assert not node_recording.is_host_run(['node', '-e', 'console.log(1)'])
    assert not node_recording.is_host_run(['python3', str(driver)])
    assert not node_recording.is_host_run(f'node {driver}')
    assert not node_recording.is_host_run(['node', str(tmp_path / 'absent.mjs')])
    for name in node_recording.NEVER:
        assert not node_recording.is_host_run(['node', str(ROOT / name), '--formats'])

    seen = []
    session(monkeypatch, tmp_path, 'replay', tmp_path / 'recorded', lambda argv, **kwargs: seen.append(argv) or 'ran')
    assert node_recording.run(['node', str(plain)], capture_output=True) == 'ran'
    assert node_recording.run(['git', 'status']) == 'ran' and len(seen) == 2




def test_the_recordings_of_the_repository_are_whole_and_name_no_machine():
    paths = sorted(node_recording.RECORDED.rglob('*.json.gz'))
    assert paths, 'no recording of the Node host'
    assert node_recording.recorded_platform() == 'Darwin arm64'
    assert sorted(node_recording.recorded_node()) == ['insertionLimit', 'node', 'receivedHardened']
    for path in paths:
        text = gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass')
        document = json.loads(text)
        assert sorted(document) == ['hex', 'removed', 'repeatable', 'request', 'returncode', 'shape', 'stderr', 'stdout',
                                    'written']
        assert path.name == node_recording._digest(document['request']) + '.json.gz' and path.parent.name == path.name[:2]
        assert not MACHINE.search(text), path.name


def test_no_recording_of_the_host_names_a_machine_or_this_one():
    """The three sets of recordings: the service's, the command line's and the request normalizers'. None holds a
    home or temporary directory of any machine, nor the home directory, user name or host name of this one."""
    import getpass
    import socket

    own = {str(Path.home()), getpass.getuser(), socket.gethostname(), socket.gethostname().partition('.')[0]}
    own = {name for name in own if len(name) >= 5}  # a short name would be found in any text
    texts = {path: gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass')
             for path in sorted(node_recording.RECORDED.rglob('*.json.gz'))}
    texts.update({path: path.read_text(encoding='utf-8') for path in sorted((ROOT / 'tests/cli/recorded').rglob('*.json'))})
    formats = ROOT / 'tests/schema_parity/formats.json.gz'
    texts[formats] = gzip.decompress(formats.read_bytes()).decode('utf-8', 'surrogatepass')
    assert len(texts) > 70
    for path, text in texts.items():
        assert not MACHINE.search(text), path.name
        for name in own:
            assert name not in text, (path.name, name)


def test_the_tests_that_cannot_be_replayed_are_tests_that_exist():
    import conftest

    for name, tests in conftest.HOST_SESSION_TESTS.items():
        text = (ROOT / 'tests' / name).read_text(encoding='utf-8')
        for test in tests or ():
            assert f'def {test.split("[")[0]}(' in text, (name, test)
