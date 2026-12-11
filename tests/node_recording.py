"""What the Node host answered, recorded where a test starts it (phase 4 plan, slice 1).

The service tests compare the Python service with the frozen Node host by running a driver under ``node``: a
specification file in, a JSON file out, sometimes records written into the roots the specification names. The host
leaves the repository in slice 2. Until then every such run can be recorded, and afterwards answered from the
recording, at the one place they all pass through: ``subprocess.run(['node', ...])``.

A recording is addressed by what the driver could see: its command, its input and environment, and the paths under
pytest's temporary directory that the command, its input, its environment or the files it is given name, each with
all that is under it (files with their modes, links, directories), with the places made neutral. The rest of a test's temporary directory is no
part of the address: the service under test writes there too, with the time and the ids of its session. The
temporary directories become ``<tmp0>``, ``<tmp1>``, ... in the order they are first named, the checkout ``<repo>``
and the interpreter ``<python>``, so that the same test finds its recording in another session, another order,
another shard or another checkout. What the run wrote and removed under those paths, and the files it wrote
directly beside them, its output and its exit status are kept with the same tokens.

    EEG_NODE_RECORDINGS=record   run the host and keep what it answered (the first answer stays; a second answer
                                 that differs marks the recording as not repeatable);
    EEG_NODE_RECORDINGS=verify   run the host and require the recorded answer: exit status, output and what was
                                 removed of every recording, what was written of every repeatable one;
    EEG_NODE_RECORDINGS=replay   answer from the recordings and run no host driver;
    unset                        run the host, as before.

The recordings were made on one platform and under one Node (``tests/service/recorded/PLATFORM`` and ``NODE``). The
host's answers hold messages of the operating system and identity members that differ between platforms, so on
another platform ``verify`` checks nothing, ``record`` refuses, and a test that needs a recording on ``replay`` is
skipped, until the recordings are also made there (phase 4 plan, decision F6). Messages and the sort differ between
Node versions too: ``verify`` checks nothing under another Node, and on a replay the tests that ask which Node runs
(``node_generation``) are told the one that recorded.

A recording holds the digests of what the run could see, not the contents: a run that is not found is told which
of the recorded names differ in the nearest recording of the same command, and no more.

A run that does not load the host (the reference corpora of V8, ``fs``, the static server of the interface) is never
recorded and always runs. The command line of the host has its own recorder (``tests/cli/cli_support.py``).

Keys. A cache key or an identity digest of 0.x holds the absolute paths of the session that made it, and the
interpreter's, so a run whose input holds such a key (a fixture with records under their keys) is literally another
run in every environment. A recording therefore has a second address, its shape: the same request with every
64-digit hexadecimal value written as ``<hex0>``, ``<hex1>``, ... in the order of first appearance (the command, the
files it is given, then the named paths in an order that does not depend on the values). A run that has no recording
at its literal address is answered from the one recording of its shape, with the recorded values of the request
replaced by the values of now wherever the answer holds them. Two recordings of one shape answer nothing: which is
meant cannot be told.

What a recording cannot give: a key the host computed itself is the key of the session that recorded it. A test
that compares such a value with the service's own, computed for the paths of now, cannot pass on a recording. Those
tests are listed in ``tests/conftest.py`` (``HOST_SESSION_TESTS``), skipped on ``replay``, and leave in slice 2 with
what each guarded.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ROOT / 'tests/service/recorded'
PLATFORM = f'{platform.system()} {platform.machine()}'
MODE = os.environ.get('EEG_NODE_RECORDINGS', '')
LOG = os.environ.get('EEG_NODE_RECORDINGS_LOG')  # a file that gets one line per host run: for sorting the tests
# The host by its path, or loaded from the checkout a specification names (``${spec.webapp}/server/x.mjs``).
HOST = re.compile(r'webapp/server/|webapp/scripts/|schema_parity/formats/|server/[\w./-]+\.mjs')
NEVER = ('tests/schema_parity/generate.mjs', 'webapp/scripts/eeglayoutlab.mjs')  # recorded by their own means
HEX = re.compile(r'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])')
_run = subprocess.run
_base: Optional[str] = None
_current_test = ''


def _driver_text(argv: list[str]) -> Optional[str]:
    """The text of the script ``node`` is given: the argument after ``-e``, or the first file argument."""
    for index, arg in enumerate(argv[1:], 1):
        if arg == '-e' and index + 1 < len(argv):
            return argv[index + 1]
        if not arg.startswith('-'):
            try:
                return Path(arg).read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                return None
    return None


def is_host_run(argv: Any) -> bool:
    if not isinstance(argv, (list, tuple)) or not argv or os.path.basename(str(argv[0])) != 'node':
        return False
    argv = [str(arg) for arg in argv]
    if any(arg.endswith(name) for arg in argv[1:3] for name in NEVER):
        return False
    text = _driver_text(argv)
    return text is not None and HOST.search(text) is not None


class _Places:
    """The places of one run and their neutral names."""

    def __init__(self, argv: list[str], cwd: Optional[str], data: tuple[str, ...] = ()) -> None:
        """``data``: what else the run is given as text, its standard input and the environment set for it."""
        assert _base is not None
        self.bases = sorted({_base, os.path.realpath(_base)}, key=len, reverse=True)
        self.fixed = sorted({('<repo>', os.path.realpath(ROOT)), ('<repo>', str(ROOT)), ('<python>', sys.executable)},
                            key=lambda pair: -len(pair[1]))
        self.inputs = [Path(arg) for arg in argv[1:] if self._inside(arg) and os.path.isfile(arg)]
        given = list(argv) + ([cwd] if cwd else [])  # each a path, or a script
        texts = given + list(data)
        for path in self.inputs:
            try:
                texts.append(path.read_text(encoding='utf-8'))
            except UnicodeDecodeError:
                pass
        pattern = re.compile('(' + '|'.join(re.escape(base) for base in self.bases) + r')/([A-Za-z0-9_.\-]+)')
        self.tops: list[str] = []
        for text in texts:
            for match in pattern.finditer(text):
                if match.group(2) not in self.tops:
                    self.tops.append(match.group(2))
        # What the run can see and change: the paths it is given by name, each with all that is under it. A path
        # inside another named path is part of that one. The rest of a test's temporary directory is not the
        # run's: the service under test writes there too, with the time and the ids of this session.
        named: list[str] = []
        bases = '(?:' + '|'.join(re.escape(base) for base in self.bases) + ')'
        whole = re.compile(bases + r'/[^"\\\n\r]*')  # in JSON, also JSON inside a string: to the end of the string
        quoted = re.compile(bases + r'/[^"\'`\s]*')  # in an inline script: to the end of the literal
        for index, text in enumerate(texts):
            found = ([text] if index < len(given) and self._inside(text) else quoted.findall(text) if index < len(given)
                     else whole.findall(text))
            for path in found:
                path = os.path.normpath(self.bases[-1] + path[len(next(base for base in self.bases if path.startswith(base))):])
                if path not in named:
                    named.append(path)
        self.scopes = [path for path in named
                       if not any(path != other and path.startswith(other + os.sep) for other in named)]

    def _inside(self, path: str) -> bool:
        return any(path.startswith(base + '/') for base in self.bases)

    def neutral(self, text: str) -> str:
        for index, top in enumerate(self.tops):
            for base in self.bases:
                text = re.sub(re.escape(f'{base}/{top}') + r'(?![A-Za-z0-9_.\-])', f'<tmp{index}>', text)
        for base in self.bases:  # a place under pytest's directory that the request did not name
            text = text.replace(base, '<base>')
        for token, place in self.fixed:
            text = text.replace(place, token)
        return text

    def local(self, text: str) -> str:
        for index in reversed(range(len(self.tops))):  # <tmp10> before <tmp1>
            text = text.replace(f'<tmp{index}>', f'{_base}/{self.tops[index]}')
        return text.replace('<base>', str(_base)).replace('<repo>', str(ROOT)).replace('<python>', sys.executable)

    def tree(self) -> dict[str, dict[str, Any]]:
        """What is at and under the paths this run names, by neutral name: each file with its mode and its content,
        each symbolic link with its target, each directory with its mode. What cannot be read or listed (a test
        makes such files and directories) is kept as that fact."""
        out: dict[str, dict[str, Any]] = {}

        def entry(path: str, name: str) -> bool:
            """Record ``path``; ``True`` for a directory to descend into."""
            try:
                status = os.lstat(path)
            except OSError as error:
                out[name] = {'kind': 'unknown', 'errno': error.errno}
                return False
            mode = status.st_mode & 0o7777
            if os.path.islink(path):
                out[name] = {'kind': 'link', 'target': self.neutral(os.readlink(path))}
            elif os.path.isdir(path):
                out[name] = {'kind': 'dir', 'mode': mode}
                return True
            elif os.path.isfile(path):
                try:
                    with open(path, 'rb') as handle:
                        out[name] = {'kind': 'file', 'mode': mode, **self.content(handle.read())}
                except OSError as error:
                    out[name] = {'kind': 'file', 'mode': mode, 'unreadable': error.errno}
            else:
                out[name] = {'kind': 'other', 'mode': mode}
            return False

        def walk(path: str, name: str) -> None:
            try:
                names = sorted(os.listdir(path))
            except OSError as error:
                out[name]['unlistable'] = error.errno
                return
            for child in names:
                if entry(os.path.join(path, child), f'{name}/{child}'):
                    walk(os.path.join(path, child), f'{name}/{child}')

        starts = list(self.scopes)
        for start in starts:
            name = self.neutral(start)
            if os.path.lexists(start) and entry(start, name):
                walk(start, name)
            elif os.path.islink(start):
                # A named path that is a link: the run works in what it points to.
                target = os.path.realpath(start)
                target = next((self.bases[-1] + target[len(base):] for base in self.bases if target.startswith(base + '/')),
                              None)
                if target and not any(target == other or target.startswith(other + os.sep) for other in starts):
                    starts.append(target)
        return out

    def beside(self) -> dict[str, dict[str, Any]]:
        """The files directly beside each named path (not the directories, and nothing under them): a run that is
        given ``root`` may write ``root/../x``. They are compared before and after the run and are no part of its
        address, since the service under test writes beside the named paths too."""
        out: dict[str, dict[str, Any]] = {}
        for start in self.scopes:
            parent = os.path.dirname(start)
            if not any(parent.startswith(base + '/') for base in self.bases):
                continue
            try:
                names = sorted(os.listdir(parent))
            except OSError:
                continue
            for child in names:
                path = os.path.join(parent, child)
                if path in self.scopes or os.path.isdir(path) and not os.path.islink(path):
                    continue
                try:
                    status = os.lstat(path)
                    if os.path.islink(path):
                        out[self.neutral(path)] = {'kind': 'link', 'target': self.neutral(os.readlink(path))}
                    elif os.path.isfile(path):
                        with open(path, 'rb') as handle:
                            out[self.neutral(path)] = {'kind': 'file', 'mode': status.st_mode & 0o7777,
                                                       **self.content(handle.read())}
                except OSError:
                    pass
        return out

    def content(self, data: bytes) -> dict[str, str]:
        try:
            return {'text': self.neutral(data.decode('utf-8'))}
        except UnicodeDecodeError:
            return {'base64': base64.b64encode(data).decode('ascii')}

    def restore(self, written: dict[str, dict[str, Any]], removed: list[str]) -> None:
        """Bring the named paths to what the host left: remove what it removed, deepest first; then make its
        directories, files and links, and give them their modes, a directory after what is in it. A directory
        that had to be opened for writing gets back the mode it had, unless the host gave it another."""
        opened: dict[str, int] = {}

        def open_for_writing(directory: str) -> None:
            if os.path.isdir(directory) and not os.access(directory, os.W_OK | os.X_OK):
                opened.setdefault(directory, os.stat(directory).st_mode & 0o7777)
                os.chmod(directory, 0o700)

        for name in sorted(removed, key=len, reverse=True):
            path = self.local(name)
            open_for_writing(os.path.dirname(path))
            if os.path.islink(path) or os.path.isfile(path):
                os.unlink(path)
            elif os.path.isdir(path):
                opened.setdefault(path, os.stat(path).st_mode & 0o7777)
                os.chmod(path, 0o700)
                try:
                    os.rmdir(path)
                    del opened[path]
                except OSError:
                    pass  # what is still in it was there before the host ran; its mode comes back below
        for name in sorted(written):  # a parent sorts before its children
            item, path = written[name], self.local(name)
            parent = os.path.dirname(path)
            open_for_writing(parent)
            # What is there now may be of another kind: the host replaced a link by a file, a file by a directory.
            if os.path.islink(path) or (os.path.isfile(path) and item['kind'] != 'file'):
                os.unlink(path)
            elif os.path.isdir(path) and item['kind'] != 'dir':
                shutil.rmtree(path)
            if item['kind'] == 'dir':
                os.makedirs(path, exist_ok=True)
            elif item['kind'] == 'link':
                os.makedirs(parent, exist_ok=True)
                os.symlink(self.local(item['target']), path)
            elif item['kind'] == 'file' and 'unreadable' not in item:
                os.makedirs(parent, exist_ok=True)
                if os.path.lexists(path) and not os.access(path, os.W_OK):
                    os.chmod(path, 0o600)
                data = (self.local(item['text']).encode('utf-8', 'surrogatepass') if 'text' in item
                        else base64.b64decode(item['base64']))
                with open(path, 'wb') as handle:
                    handle.write(data)
        for name in sorted(written, key=len, reverse=True):
            item = written[name]
            if item['kind'] in ('dir', 'file') and 'mode' in item and not os.path.islink(self.local(name)):
                os.chmod(self.local(name), item['mode'])
                opened.pop(self.local(name), None)
        for directory in sorted(opened, key=len, reverse=True):
            if os.path.isdir(directory) and not os.path.islink(directory):
                os.chmod(directory, opened[directory])


def _shape(request: dict[str, Any], tree: dict[str, dict[str, Any]], first: list[str]) -> Optional[tuple[str, list[str]]]:
    """The address of a request whatever its 64-digit hexadecimal values are, and those values in the order they
    are numbered: the command, directory, input and environment; the files the command is given (``first``); then
    every entry of the named paths, a directory before what is in it, and the entries of one directory in the order
    of what they are without their values (theirs and those of all that is under them). Entries that are alike
    without their values are told apart by the values numbered so far; where those do not tell them apart either,
    there is no order that another session would find again: ``None``."""
    order: list[str] = []

    def numbered(text: str, grow: bool = True) -> str:
        def token(match: 're.Match[str]') -> str:
            value = match.group(0)
            if value not in order:
                if not grow:
                    return '<hex>'
                order.append(value)
            return f'<hex{order.index(value)}>'
        return HEX.sub(token, text)

    texts = {name: json.dumps(item, sort_keys=True, ensure_ascii=False) for name, item in tree.items()}
    children: dict[str, list[str]] = {}
    tops: list[str] = []
    for name in sorted(tree):
        parent = name.rsplit('/', 1)[0]
        if parent != name and parent in tree:
            children.setdefault(parent, []).append(name)
        else:
            tops.append(name)
    blank: dict[str, str] = {}

    def alike(name: str) -> str:
        """What an entry is without its values: its name in its directory, its content, and what is under it."""
        if name not in blank:
            base = name if name in tops else name.rsplit('/', 1)[1]
            blank[name] = _digest([HEX.sub('<hex>', base), HEX.sub('<hex>', texts[name]),
                                   sorted(alike(child) for child in children.get(name, []))])
        return blank[name]

    def whole(name: str) -> str:
        return json.dumps([name, texts[name], [whole(child) for child in sorted(children.get(name, []), key=alike)]])

    out: dict[str, Any] = {
        'argv': [numbered(arg) for arg in request['argv']],
        'cwd': None if request['cwd'] is None else numbered(request['cwd']),
        'input': None if request['input'] is None else numbered(request['input']),
        'env': None if request['env'] is None else {key: numbered(value) for key, value in sorted(request['env'].items())},
    }
    for name in first:
        if name in tree:
            numbered(name), numbered(texts[name])
    files: list[list[str]] = []

    def emit(names: list[str]) -> bool:
        names = sorted(names, key=alike)
        start = 0
        while start < len(names):
            end = start
            while end < len(names) and alike(names[end]) == alike(names[start]):
                end += 1
            forms = {name: numbered(whole(name), False) for name in names[start:end]} if end - start > 1 else {}
            if len(set(forms.values())) < len(forms):
                return False
            for name in sorted(names[start:end], key=lambda name: forms.get(name, '')):
                files.append([numbered(name), numbered(texts[name])])
                if not emit(children.get(name, [])):
                    return False
            start = end
        return True

    return (_digest({**out, 'files': files}), order) if emit(tops) else None


_shapes: Optional[dict[str, list[Path]]] = None


def _of_shape(shape: str) -> list[Path]:
    """The recordings of a shape (read once a session)."""
    global _shapes
    if _shapes is None or _shapes.get('') != [RECORDED]:
        _shapes = {'': [RECORDED]}
        for path in sorted(RECORDED.rglob('*.json.gz')):
            document = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass'))
            if document.get('shape'):
                _shapes.setdefault(document['shape'], []).append(path)
    return _shapes.get(shape, [])


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8', 'surrogatepass')).hexdigest()


def _log(event: str, address: str, argv: list[str]) -> None:
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps({'event': event, 'recording': address, 'test': _current_test,
                                     'driver': next((os.path.basename(a) for a in argv[1:] if a.endswith('.mjs')), '-e')})
                         + '\n')


def run(argv: Any, *args: Any, **kwargs: Any) -> Any:
    """``subprocess.run`` for the test session: a run of the host under ``node`` is recorded or answered from its
    recording, as ``EEG_NODE_RECORDINGS`` says; anything else runs as it is."""
    if MODE not in ('record', 'replay', 'verify') or args or _base is None or not is_host_run(argv):
        if LOG and isinstance(argv, (list, tuple)) and argv and os.path.basename(str(argv[0])) == 'node':
            _log('live', '', [str(arg) for arg in argv])
        return _run(argv, *args, **kwargs)
    argv = [str(arg) for arg in argv]
    cwd = None if kwargs.get('cwd') is None else str(kwargs['cwd'])
    asked = kwargs.get('input')
    asked = None if asked is None else asked if isinstance(asked, str) else asked.decode('utf-8')
    environment = kwargs.get('env')
    environment = None if environment is None else {key: str(value) for key, value in sorted(environment.items())
                                                    if os.environ.get(key) != value}
    places = _Places(argv, cwd, tuple(([] if asked is None else [asked]) + list((environment or {}).values())))
    before = places.tree()
    beside = places.beside() if MODE in ('record', 'verify') else {}
    request = {
        'argv': [places.neutral(arg) for arg in argv[1:]],
        'cwd': None if cwd is None else places.neutral(cwd),
        'input': None if asked is None else places.neutral(asked),
        'env': None if environment is None else {key: places.neutral(value) for key, value in environment.items()},
        'files': {name: _digest(item) for name, item in before.items()},
    }
    address = _digest(request)
    path = RECORDED / address[:2] / f'{address}.json.gz'
    given = [places.neutral(str(item)) for item in places.inputs]

    def shape() -> Optional[tuple[str, list[str]]]:
        return _shape(request, before, given)

    if MODE == 'replay':
        if recorded_platform() != PLATFORM:
            import pytest
            pytest.skip(f'the Node host was recorded on {recorded_platform()}, not on {PLATFORM}')
        values: dict[str, str] = {}
        if not path.exists():
            now = shape()
            found = [] if now is None else _of_shape(now[0])
            if len(found) != 1:
                _log('missing' if not found else 'ambiguous', address, argv)
                if LOG:  # what this run was seen to be, to compare with the recordings of the same command
                    Path(f'{LOG}.{address[:12]}.request.json').write_text(json.dumps(request, indent=1, sort_keys=True))
                raise AssertionError(
                    f'no recording of this run of the Node host ({" ".join(request["argv"][:2])}): it was not recorded, '
                    'or it sees something that changes from one session to the next'
                    + (f'; {len(found)} recordings have its shape' if found else f'; {_nearest(request)}'))
            path = found[0]
        recorded = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass'))
        if path.name != f'{address}.json.gz':
            assert now is not None and len(recorded['hex']) == len(now[1])
            values = {then: here for then, here in zip(recorded['hex'], now[1]) if then != here}

        def here(text: str) -> str:  # the request's values of the recording as the values of now
            return HEX.sub(lambda match: values.get(match.group(0), match.group(0)), text) if values else text

        written = {here(name): {key: here(value) if key in ('text', 'target') else value for key, value in item.items()}
                   for name, item in recorded['written'].items()}
        places.restore(written, [here(name) for name in recorded['removed']])
        _log('replayed' if not values and path.name == f'{address}.json.gz' else 'replayed by shape', path.name[:64], argv)
        out, err = places.local(here(recorded['stdout'])), places.local(here(recorded['stderr']))
        if kwargs.get('check') and recorded['returncode'] != 0:
            raise subprocess.CalledProcessError(recorded['returncode'], argv, out, err)
        binary = not (kwargs.get('text') or kwargs.get('universal_newlines') or kwargs.get('encoding'))
        captured = kwargs.get('capture_output') or kwargs.get('stdout') is not None
        return subprocess.CompletedProcess(argv, recorded['returncode'],
                                           (out.encode('utf-8') if binary else out) if captured else None,
                                           (err.encode('utf-8') if binary else err) if captured else None)
    if MODE == 'verify' and (recorded_platform() != PLATFORM or not path.exists() or not _same_node()):
        _log('unchecked', address, argv)
        return _run(argv, **kwargs)
    if MODE == 'record' and recorded_platform() not in (None, PLATFORM):
        raise RuntimeError(f'the recordings were made on {recorded_platform()}, not on {PLATFORM}: recording here would '
                           'mix the answers of two platforms')
    try:
        done = _run(argv, **kwargs)
    except subprocess.CalledProcessError as error:  # a failing run is an answer too
        done = subprocess.CompletedProcess(argv, error.returncode, error.stdout, error.stderr)
        raised: Optional[BaseException] = error
    else:
        raised = None

    def text(value: Any) -> str:
        return '' if value is None else places.neutral(value if isinstance(value, str) else value.decode('utf-8', 'replace'))

    after, after_beside = places.tree(), places.beside()
    shaped = shape()
    answer = {'request': request, 'shape': None if shaped is None else shaped[0], 'hex': [] if shaped is None else shaped[1],
              'returncode': done.returncode, 'stdout': text(done.stdout), 'stderr': text(done.stderr),
              'written': {**{name: item for name, item in after.items() if before.get(name) != item},
                          **{name: item for name, item in after_beside.items() if beside.get(name) != item}},
              'removed': sorted([name for name in before if name not in after]
                                + [name for name in beside if name not in after_beside]), 'repeatable': True}
    if path.exists():
        recorded = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass'))
        same = all(recorded[key] == answer[key] for key in ('returncode', 'stdout', 'stderr', 'written', 'removed'))
        if MODE == 'verify':
            # What the host writes may hold the time and the ids of its session; the rest never varied.
            held = ('returncode', 'stdout', 'stderr', 'removed') + (('written',) if recorded['repeatable'] else ())
            other = [key for key in held if recorded[key] != answer[key]]
            _log('same' if same else 'differs' if other else 'varies', address, argv)
            assert not other, (f'the Node host no longer answers as recorded ({" ".join(request["argv"][:2])}): '
                               + ', '.join(other))
            if raised is not None:
                raise raised
            return done
        if not same and recorded['repeatable']:
            recorded['repeatable'] = False
            _write(path, recorded)
        _log('same' if same else 'differs', address, argv)
    else:
        _write(path, answer)
        (RECORDED / 'PLATFORM').write_text(PLATFORM + '\n', encoding='utf-8')
        _log('recorded', address, argv)
    if raised is not None:
        raise raised
    return done


def keyless(value: Any) -> Any:
    """What a test compares between the host and the service, for a replay: ``value`` with every 64-digit
    hexadecimal value written as ``<hex>``, and a mapping as its pairs in the order of what is left, since its keys
    may be such values. A key the host computed is the key of the session that recorded it, and a digest of a text
    that holds such a key differs with it; everything else is compared as it is. While the host itself runs, the
    value comes back unchanged and is compared whole."""
    if MODE != 'replay':
        return value
    if isinstance(value, str):
        return HEX.sub('<hex>', value)
    if isinstance(value, (bytes, bytearray)):
        return _HEX_BYTES.sub(b'<hex>', bytes(value))
    if isinstance(value, dict):
        return sorted(([keyless(key), keyless(item)] for key, item in value.items()), key=repr)
    if isinstance(value, (set, frozenset)):
        return sorted((keyless(item) for item in value), key=repr)
    if isinstance(value, (list, tuple)):
        return [keyless(item) for item in value]
    return value


_HEX_BYTES = re.compile(rb'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])')


def recorded_platform() -> Optional[str]:
    marker = RECORDED / 'PLATFORM'
    return marker.read_text(encoding='utf-8').strip() if marker.exists() else None


def recorded_node() -> Optional[dict[str, Any]]:
    """What the Node that made the recordings answered to the tests' probe of it (its version among it)."""
    marker = RECORDED / 'NODE'
    return json.loads(marker.read_text(encoding='utf-8')) if marker.exists() else None


def node_generation(probe: Any) -> dict[str, Any]:
    """The answer of ``probe()``, which asks the running Node what it is. On a replay it is the answer the
    recording Node gave: the recorded messages and orders are that Node's, whichever Node is installed now. While
    recording, the answer is kept beside the recordings; another Node may not add to them."""
    if MODE == 'replay' and recorded_node() is not None:
        return recorded_node()  # type: ignore[return-value]
    answer = probe()
    if MODE == 'record':
        known = recorded_node()
        if known is not None and known != answer and any(RECORDED.rglob('*.json.gz')):
            raise RuntimeError(f'the recordings were made under Node {known.get("node")}, not {answer.get("node")}: '
                               'record under that Node, or remove tests/service/recorded and record everything again')
        RECORDED.mkdir(parents=True, exist_ok=True)
        (RECORDED / 'NODE').write_text(json.dumps(answer, sort_keys=True) + '\n', encoding='utf-8')
    return answer


_live_node: Optional[str] = None


def _same_node() -> bool:
    """Whether the installed Node is the version that made the recordings (unknown counts as the same)."""
    global _live_node
    known = recorded_node()
    if known is None or 'node' not in known:
        return True
    if _live_node is None:
        _live_node = _run(['node', '--version'], capture_output=True, text=True).stdout.strip().lstrip('v')
    return _live_node == known['node']


def _nearest(request: dict[str, Any]) -> str:
    """For a run that has no recording: the recording of the same command that differs in the fewest names, and
    those names. The recordings hold digests only, so this is all that can be said."""
    best: Optional[tuple[int, str, list[str]]] = None
    for path in sorted(RECORDED.rglob('*.json.gz')):
        other = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass'))['request']
        if other['argv'] != request['argv']:
            continue
        names = sorted(name for name in set(other['files']) | set(request['files'])
                       if other['files'].get(name) != request['files'].get(name))
        names += [member for member in ('cwd', 'input', 'env') if other[member] != request[member]]
        if best is None or len(names) < best[0]:
            best = (len(names), path.name[:12], names)
    if best is None:
        return 'no recording has its command'
    return f'the nearest recording ({best[1]}) differs in {best[0]}: ' + ', '.join(best[2][:6]) + (', ...' if best[0] > 6 else '')


def _write(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(document, ensure_ascii=False, sort_keys=True).encode('utf-8', 'surrogatepass')
    with path.open('wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=9) as out:
        out.write(data)


def install(base: str) -> None:
    """Route ``subprocess.run`` through ``run`` for this session; ``base`` is pytest's base temporary directory."""
    global _base
    _base = base
    subprocess.run = run  # type: ignore[assignment]


def uninstall() -> None:
    global _base
    _base = None
    subprocess.run = _run  # type: ignore[assignment]


def set_current_test(nodeid: str) -> None:
    global _current_test
    _current_test = nodeid
