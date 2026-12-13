"""What the Node host answered, replayed where a test asks it (phase 4 plan, slices 1 and 2).

The service tests compare the Python service with the frozen Node host by running a driver under ``node``: a
specification file in, a JSON file out, sometimes records written into the roots the specification names. The host
left the repository in slice 2 (the tag ``node-host-freeze`` keeps it). What it answered was recorded in slice 1,
run by run, and is answered from the recordings at the one place those runs pass through:
``subprocess.run(['node', ...])``. Nothing here runs the host, and nothing can record: the last commit that holds
the host and the recorder is the one titled "Correct what the review of slice 1 found in the recordings of the Node
host".

A recording is addressed by what the driver could see: its command, its input and environment, and the paths under
pytest's temporary directory that the command, its input, its environment or the files it is given name, each with
all that is under it (files with their modes, links, directories), with the places made neutral. The rest of a
test's temporary directory is no part of the address: the service under test writes there too, with the time and
the ids of its session. The temporary directories are ``<tmp0>``, ``<tmp1>``, ... in the order they are first named,
the checkout ``<repo>`` and the interpreter ``<python>``, so that the same test finds its recording in another
session, another order, another shard or another checkout. What the run wrote and removed under those paths, and the
files it wrote directly beside them, its output and its exit status are kept with the same tokens and put back.

A recording holds the digests of what the run could see, not the contents: a run that is not found is told which
of the recorded names differ in the nearest recording of the same command, and no more.

The recordings were made on one platform and under one Node (``tests/service/recorded/PLATFORM`` and ``NODE``). The
host's answers hold messages of the operating system and identity members that differ between platforms, so on
another platform a test that needs a recording is skipped (phase 4 plan, decision F6). Messages and the sort differ
between Node versions too: the tests that ask what Node does (``node_generation``) are told what the recording Node
did, whichever Node is installed now.

Which runs are the host's: a driver of the repository that a recording names (they were in
``tests/service/parity``), and a driver a test writes into its temporary directory or an inline script whose text
loads the host. Anything else under ``node`` runs as it is: the reference corpora of V8, ``fs``, the interface's own
code. Without Node on the path such a test is skipped; a replayed one needs no Node.

Keys. A cache key or an identity digest of 0.x holds the absolute paths of the session that made it, and the
interpreter's, so a run whose input holds such a key (a fixture with records under their keys) is literally another
run in every environment. A recording therefore has a second address, its shape: the same request with every
64-digit hexadecimal value written as ``<hex0>``, ``<hex1>``, ... in the order of first appearance (the command, the
files it is given, then the named paths in an order that does not depend on the values). A run that has no recording
at its literal address is answered from the one recording of its shape, with the recorded values of the request
replaced by the values of now wherever the answer holds them. Two recordings of one shape answer nothing: which is
meant cannot be told.

What a recording cannot give: a key the host computed itself is the key of the session that recorded it. A test
that compares answers which hold one compares ``keyless(...)`` of both sides.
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
# Variables the host never reads, so a run is the same run whatever they hold: the data directory, which every
# test moves to a directory of its own (tests/conftest.py) and which a copy of ``os.environ`` taken earlier still names.
UNREAD = frozenset({'EEGLAYOUTLAB_DATA_DIR'})
LOG = os.environ.get('EEG_NODE_RECORDINGS_LOG')  # a file that gets one line per run of node: which recordings are used
# How a script loads the host: by its path in the checkout (``.../webapp/server/x.mjs``), from the checkout a
# specification names (``${spec.webapp}/server/x.mjs``), or through a loader of its own (``load('server/x.mjs')``).
# Nothing else is the host: not the interface's scripts and helpers under ``webapp/scripts``, and not a checkout
# whose own path happens to hold ``server``.
HOST = re.compile(r'''webapp/server/|\}/server/[\w./-]+\.mjs|['"`]server/[\w./-]+\.mjs''')
HEX = re.compile(r'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])')
_run = subprocess.run
_base: Optional[str] = None
_current_test = ''
_recordings: Optional[dict[str, Any]] = None


def _all() -> dict[str, Any]:
    """Every recording by its file's path (read once a session), for what the address alone does not find."""
    global _recordings
    if _recordings is None or _recordings.get('') != RECORDED:
        _recordings = {'': RECORDED}
        for path in sorted(RECORDED.rglob('*.json.gz')):
            _recordings[str(path)] = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8', 'surrogatepass'))
    return _recordings


def _script(argv: list[str]) -> tuple[Optional[str], Optional[str]]:
    """What ``node`` is given to run: (the file argument, None), or (None, the text after ``-e``)."""
    for index, arg in enumerate(argv[1:], 1):
        if arg == '-e' and index + 1 < len(argv):
            return None, argv[index + 1]
        if not arg.startswith('-'):
            return arg, None
    return None, None


def is_host_run(argv: Any) -> bool:
    """Whether this is a run the host answered: a driver of the repository that a recording names, or a driver in
    pytest's directory or an inline script whose text loads the host."""
    if not isinstance(argv, (list, tuple)) or not argv or os.path.basename(str(argv[0])) != 'node':
        return False
    path, text = _script([str(arg) for arg in argv])
    if path is not None:
        real = os.path.realpath(path)
        if _base is None or not real.startswith(os.path.realpath(_base) + os.sep):
            name = '<repo>/' + os.path.relpath(real, os.path.realpath(ROOT))
            return any(name in document['request']['argv'] for key, document in _all().items() if key)
        try:
            text = Path(path).read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            return False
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


def _of_shape(shape: str) -> list[Path]:
    """The recordings of a shape."""
    return [Path(key) for key, document in _all().items() if key and document.get('shape') == shape]


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8', 'surrogatepass')).hexdigest()


def _log(event: str, address: str, argv: list[str]) -> None:
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps({'event': event, 'recording': address, 'test': _current_test,
                                     'driver': next((os.path.basename(a) for a in argv[1:] if a.endswith('.mjs')), '-e')})
                         + '\n')


def _request(argv: list[str], kwargs: dict[str, Any]) -> tuple['_Places', dict[str, dict[str, Any]], dict[str, Any]]:
    """The places of a run, what is at its named paths, and the run as a recording describes it."""
    cwd = None if kwargs.get('cwd') is None else str(kwargs['cwd'])
    asked = kwargs.get('input')
    asked = None if asked is None else asked if isinstance(asked, str) else asked.decode('utf-8')
    environment = kwargs.get('env')
    environment = None if environment is None else {key: str(value) for key, value in sorted(environment.items())
                                                    if os.environ.get(key) != value and key not in UNREAD}
    places = _Places(argv, cwd, tuple(([] if asked is None else [asked]) + list((environment or {}).values())))
    before = places.tree()
    return places, before, {
        'argv': [places.neutral(arg) for arg in argv[1:]],
        'cwd': None if cwd is None else places.neutral(cwd),
        'input': None if asked is None else places.neutral(asked),
        'env': None if environment is None else {key: places.neutral(value) for key, value in environment.items()},
        'files': {name: _digest(item) for name, item in before.items()},
    }


def run(argv: Any, *args: Any, **kwargs: Any) -> Any:
    """``subprocess.run`` for the test session: a run of the host under ``node`` is answered from its recording;
    anything else runs as it is."""
    node = isinstance(argv, (list, tuple)) and bool(argv) and os.path.basename(str(argv[0])) == 'node'
    if args or _base is None or not is_host_run(argv):
        if node:
            _log('live', '', [str(arg) for arg in argv])
            if shutil.which(str(argv[0])) is None:
                import pytest
                pytest.skip('Node is required for this comparison with the Node runtime or the interface')
        return _run(argv, *args, **kwargs)
    if recorded_platform() != PLATFORM:
        import pytest
        pytest.skip(f'the Node host was recorded on {recorded_platform()}, not on {PLATFORM}')
    argv = [str(arg) for arg in argv]
    places, before, request = _request(argv, kwargs)
    address = _digest(request)
    path = RECORDED / address[:2] / f'{address}.json.gz'
    values: dict[str, str] = {}
    now = None
    if not path.exists():
        now = _shape(request, before, [places.neutral(str(item)) for item in places.inputs])
        found = [] if now is None else _of_shape(now[0])
        if len(found) != 1:
            _log('missing' if not found else 'ambiguous', address, argv)
            raise AssertionError(
                f'no recording of this run of the Node host ({" ".join(request["argv"][:2])}): it sees something '
                'that changes from one session to the next, or the test or its fixture was changed since the host '
                'was recorded' + (f'; {len(found)} recordings have its shape' if found else f'; {_nearest(request)}'))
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
    _log('replayed' if path.name == f'{address}.json.gz' else 'replayed by shape', path.name[:64], argv)
    out, err = places.local(here(recorded['stdout'])), places.local(here(recorded['stderr']))
    if kwargs.get('check') and recorded['returncode'] != 0:
        raise subprocess.CalledProcessError(recorded['returncode'], argv, out, err)
    binary = not (kwargs.get('text') or kwargs.get('universal_newlines') or kwargs.get('encoding'))
    captured = kwargs.get('capture_output') or kwargs.get('stdout') is not None
    return subprocess.CompletedProcess(argv, recorded['returncode'],
                                       (out.encode('utf-8') if binary else out) if captured else None,
                                       (err.encode('utf-8') if binary else err) if captured else None)


def keyless(value: Any) -> Any:
    """What a test compares between the host's recorded answer and the service's: ``value`` with every 64-digit
    hexadecimal value written as ``<hex>``, and a mapping as its pairs in the order of what is left, since its keys
    may be such values. A key the host computed is the key of the session that recorded it, and a digest of a text
    that holds such a key differs with it; everything else is compared as it is."""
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


def node_generation() -> dict[str, Any]:
    """What the Node that made the recordings answered when the tests asked what it does (the longest array its V8
    sorts by insertion alone, the wording of one error). The recorded messages and orders are that Node's."""
    known = recorded_node()
    assert known is not None, 'tests/service/recorded/NODE is missing'
    return known


def _nearest(request: dict[str, Any]) -> str:
    """For a run that has no recording: the recording of the same command that differs in the fewest names, and
    those names. The recordings hold digests only, so this is all that can be said."""
    best: Optional[tuple[int, str, list[str]]] = None
    for key, document in _all().items():
        if not key or document['request']['argv'] != request['argv']:
            continue
        other, path = document['request'], Path(key)
        names = sorted(name for name in set(other['files']) | set(request['files'])
                       if other['files'].get(name) != request['files'].get(name))
        names += [member for member in ('cwd', 'input', 'env') if other[member] != request[member]]
        if best is None or len(names) < best[0]:
            best = (len(names), path.name[:12], names)
    if best is None:
        return 'no recording has its command'
    return f'the nearest recording ({best[1]}) differs in {best[0]}: ' + ', '.join(best[2][:6]) + (', ...' if best[0] > 6 else '')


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
