"""The installed distributions of an import path, read from their metadata files without importing anything, and the
value each enters a plugin's entry with (plan 0006, slice 3; design 0006, section 5). ``resolver`` reads with it
which distribution owns a module's file, what a distribution requires, and what stands for its build.

**Reading.** A distribution is a metadata directory (``*.dist-info``, ``*.egg-info``) or an ``.egg-info`` file in a
directory of the import path, in its order; the first of a (normalized) name is the one the import system and
``importlib.metadata`` take. Its files are read here, bounded in size, by rules of their own formats: the header of
``METADATA`` or ``PKG-INFO``; ``RECORD`` (each row ``path,hash,size``), an egg's ``installed-files.txt`` or
``SOURCES.txt``; ``entry_points.txt``; ``requires.txt``; ``direct_url.json`` (JSON read here, ``json_value``, with
its nesting bounded: neither Python's ``json`` nor the service's ``schemas.jsjson`` is imported, since a worker will
resolve with this module); ``INSTALLER``, ``WHEEL``, ``top_level.txt``; an editable install's path file and
setuptools' finder. What cannot be read (a blank or short row of ``RECORD``, a field too long, bytes that are not
UTF-8, JSON nested too deeply, a URL that names no local directory or the file system's root, a line of entry points
that is not ``name = value``, a path no file can have, such as one with a NUL byte) raises ``Unreadable``, which makes
that distribution unreadable: the resolver refuses it by its name when the plugin needs it, and never otherwise.
Nothing raises past that. A header's field names have no case (``requires-dist`` is ``Requires-Dist``).

**Owners** (``Environment.owners``). A file's owners are the distributions whose file list holds it, by whatever path
(the file a listed path names, its device and inode: a path through a link, a hard link, a path in another case on a
volume that ignores case); else those editable or ``.egg-info`` distributions one of whose source roots holds it (real
paths, without case on such a volume), the innermost root, and the first installation of a name. The **source roots**
of a distribution (``Installed.labelled_roots``) are the files and directories its top-level modules are, each with
the name it is imported under: for an editable install, those its path file names (a static ``.pth``: the modules
``top_level.txt`` names in each directory it adds, or every module there) or its finder maps (setuptools'
``MAPPING``, by its keys, and ``NAMESPACES``), never the whole project around them; for an egg, the modules
``top_level.txt`` names beside it; else the top-level files and directories of its file list.

**Values** (``Environment.value``), design 0003, section 3, settled for a plugin's dependencies:

- installed by conda (``INSTALLER`` is ``conda``) and not editable, with a conda record of that name (normalized:
  ``-`` and ``_`` are one) and version in the prefix: ``"<version> <build>"`` of the record, read from its file name
  ``<name>-<version>-<build>.json`` (conda's own packages are often pip-installed from the directory conda built
  them in, so this comes before the next rule);
- installed from a directory (``direct_url.json`` with ``dir_info``, editable or not) or an ``.egg-info``
  distribution (an egg or ``setup.py develop``): ``"<version> files:<sha256>"`` over every file below its source
  roots, data and compiled files included, bytecode caches (``__pycache__``) not, each as ``<sha256> <path>`` with
  the path the root's name (the module it is imported as) and the path below it, so that no path of the machine is
  in it and a finder that maps a module to another root changes it (``files_digest``: a link is followed inside the
  roots and refused out of them); a path file or a finder, which says where the files are, is not hashed itself;
- installed from an archive (``archive_info``, a local wheel among them): ``"<version> sha256:<hash>"`` of the
  archive as ``direct_url.json`` records it, else by its files as above;
- from a repository: ``"<version> vcs:<commit>"``; else the wheel's tag, or ``pip``.
"""
from __future__ import annotations

import ast
import csv
import dataclasses
import hashlib
import io
import os
import re
import stat
import sys
from typing import Any, Callable, Iterable, Optional, Sequence
import urllib.parse
import urllib.request

from packaging.utils import canonicalize_name

from .. import runtime_identity

__all__ = ['Unreadable', 'Vanished', 'TooLarge', 'Installed', 'Environment', 'json_value', 'read_bounded',
           'hash_file', 'files_digest', 'physical', 'contained', 'SOURCE_LIMIT']

# The most bytes read of a file of each kind; a larger one is unreadable (a module's source: ``too_large``).
HEADER_LIMIT = 1 << 20          # the header of METADATA, PKG-INFO or WHEEL
LIST_LIMIT = 64 << 20           # RECORD, installed-files.txt, SOURCES.txt
SMALL_LIMIT = 1 << 20           # entry_points.txt, requires.txt, top_level.txt, a path file, a finder
DIRECT_LIMIT = 1 << 16          # direct_url.json, INSTALLER
SOURCE_LIMIT = 16 << 20         # a module of a plugin, which is hashed and parsed
JSON_DEPTH = 32
_CHUNK = 1 << 20
_IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
_SHA256 = re.compile(r'[0-9a-f]{64}')
_FINDER = re.compile(r'\b(__editable___[A-Za-z0-9_]+_finder)\b')
# The suffixes of a module's file that ``top_level.txt`` or a file list names (sources and extension modules).
_MODULE_SUFFIXES = ('.py', '.so', '.pyd')


class Unreadable(Exception):
    """Metadata that cannot be read, and why (the message names the file)."""


class Vanished(Unreadable):
    """A file that is gone, or cannot be opened or read, while it is read."""


class TooLarge(Unreadable):
    """A file larger than what is read of its kind."""


# --- Files -----------------------------------------------------------------------------------------------------------

def read_bounded(path: str, limit: int) -> Optional[bytes]:
    """The bytes of ``path``; ``None`` when there is no such file, ``TooLarge`` past ``limit`` bytes, ``Vanished``
    when it cannot be read."""
    try:
        with open(path, 'rb') as stream:
            data = stream.read(limit + 1)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        raise Vanished(f'{path} cannot be read: {error}') from None
    if len(data) > limit:
        raise TooLarge(f'{path} is larger than {limit} bytes')
    return data


def _text(path: str, limit: int) -> Optional[str]:
    data = read_bounded(path, limit)
    if data is None:
        return None
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError as error:
        raise Unreadable(f'{path} is not UTF-8: {error}') from None


def hash_file(path: str) -> str:
    """The SHA-256 of a regular file, read in pieces; ``Vanished`` when it cannot be read to its end."""
    digest = hashlib.sha256()
    try:
        with open(path, 'rb') as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise Vanished(f'{path} is not a regular file')
            for piece in iter(lambda: stream.read(_CHUNK), b''):
                digest.update(piece)
    except OSError as error:
        raise Vanished(f'{path} cannot be read: {error}') from None
    return digest.hexdigest()


_CASE: dict[int, bool] = {}


def _ignores_case(directory: str) -> bool:
    """Whether the volume of ``directory`` ignores case: a name above it, in the other case, is the same file."""
    try:
        device = os.stat(directory).st_dev
    except OSError:
        return False
    if device not in _CASE:
        probe, found = directory, False
        while True:
            name = os.path.basename(probe)
            if name.swapcase() != name:
                try:
                    found = os.path.samestat(os.stat(probe), os.stat(os.path.join(os.path.dirname(probe),
                                                                                  name.swapcase())))
                except OSError:
                    found = False
                break
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        _CASE[device] = found
    return _CASE[device]


def physical(path: str) -> str:
    """The key a file is matched by: its real path, case-folded on a volume that ignores case."""
    real = os.path.realpath(path)
    return real.casefold() if _ignores_case(os.path.dirname(real) or real) else real


def _within(key: str, root: str) -> bool:
    return key == root or key.startswith(root.rstrip(os.sep) + os.sep)


def contained(path: str, directory: str) -> bool:
    """Whether ``path`` is really below ``directory`` (real paths: a link out of it is not)."""
    return _within(physical(path), physical(directory)) and physical(path) != physical(directory)


def files_digest(roots: Sequence[Any]) -> tuple[str, list[str], list[str]]:
    """``(sha256, files, directories)``: the digest of the lines ``<sha256> <path>`` of every file below ``roots``,
    sorted, and the files hashed and the directories read. A root is a file or a directory, given as ``(label,
    path)`` or as a path (labelled by its name); each line's path is its root's label and the path below it, so that
    no path of the machine, and which module name a root is imported under, are in it. Bytecode caches
    (``__pycache__``) are left out; a file that is neither regular nor a directory (a socket, a pipe) is the line
    ``special <path>``. A link is followed when it leads inside the roots, and its target's files are hashed under the
    link's path; a link out of the roots, or one that loops, is ``Unreadable``, and one that leads nowhere, a file or
    a directory that cannot be read, ``Vanished``."""
    pairs = [(os.path.basename(root), root) if isinstance(root, str) else tuple(root) for root in roots]
    try:
        inside = [os.path.realpath(path) for _, path in pairs]
    except (OSError, ValueError) as error:
        raise Unreadable(f'a source root cannot be read: {error}') from None
    lines: list[str] = []
    files: list[str] = []
    directories: list[str] = []

    def within(real: str) -> bool:
        return any(real == root or real.startswith(root.rstrip(os.sep) + os.sep) for root in inside)

    def visit(path: str, relative: str, above: frozenset) -> None:
        try:
            info = os.lstat(path)
            if stat.S_ISLNK(info.st_mode):
                try:
                    real = os.path.realpath(path, strict=True)
                except OSError as error:
                    raise Vanished(f'{path} is a link that leads nowhere: {error}') from None
                if not within(real):
                    raise Unreadable(f'{path} is a link out of the source roots, to {real}')
                info = os.stat(path)
        except FileNotFoundError:
            raise Vanished(f'{path} is gone') from None
        except (OSError, ValueError) as error:
            raise Vanished(f'{path} cannot be read: {error}') from None
        if stat.S_ISDIR(info.st_mode):
            real = os.path.realpath(path)
            if real in above:
                raise Unreadable(f'{path} is a link that loops, to {real}')
            directories.append(real)
            try:
                names = sorted(os.listdir(path))
            except (OSError, ValueError) as error:
                raise Vanished(f'{path} cannot be listed: {error}') from None
            for name in names:
                if name != '__pycache__':
                    visit(os.path.join(path, name), f'{relative}/{name}', above | {real})
        elif stat.S_ISREG(info.st_mode):
            lines.append(f'{hash_file(path)} {relative}\n')
            files.append(os.path.realpath(path))
        else:
            lines.append(f'special {relative}\n')

    try:
        for label, path in pairs:
            visit(path, label, frozenset())
    except RecursionError:
        raise Unreadable('a source root is nested too deeply to be read') from None
    text = ''.join(sorted(lines)).encode('utf-8', 'surrogateescape')
    return hashlib.sha256(text).hexdigest(), files, directories


# --- JSON, for direct_url.json ---------------------------------------------------------------------------------------

_SPACE = re.compile(r'[ \t\n\r]*')
_STRING = re.compile(r'"((?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*)"')
_NUMBER = re.compile(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?')
_ESCAPE = re.compile(r'\\(?:u([0-9a-fA-F]{4})|(.))')
_SIMPLE = {'"': '"', '\\': '\\', '/': '/', 'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t'}
_LITERALS = {'true': True, 'false': False, 'null': None}


def _string(body: str) -> str:
    text = _ESCAPE.sub(lambda match: chr(int(match[1], 16)) if match[1] else _SIMPLE[match[2]], body)
    # A pair of escaped surrogates is one character, as JSON.parse reads it; a lone one stays.
    return text.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')


def _value_at(text: str, index: int, depth: int) -> tuple[Any, int]:
    if depth < 0:
        raise ValueError(f'JSON nested deeper than {JSON_DEPTH} levels')
    index = _SPACE.match(text, index).end()
    opening = text[index:index + 1]
    if opening in ('{', '['):
        closing = '}' if opening == '{' else ']'
        out: Any = {} if opening == '{' else []
        index = _SPACE.match(text, index + 1).end()
        if text.startswith(closing, index):
            return out, index + 1
        while True:
            if opening == '{':
                match = _STRING.match(text, index)
                if not match:
                    raise ValueError(f'a name expected at {index}')
                index = _SPACE.match(text, match.end()).end()
                if not text.startswith(':', index):
                    raise ValueError(f'":" expected at {index}')
                value, index = _value_at(text, index + 1, depth - 1)
                out[_string(match[1])] = value
            else:
                value, index = _value_at(text, index, depth - 1)
                out.append(value)
            index = _SPACE.match(text, index).end()
            if text.startswith(',', index):
                index = _SPACE.match(text, index + 1).end()
            elif text.startswith(closing, index):
                return out, index + 1
            else:
                raise ValueError(f'"," or "{closing}" expected at {index}')
    match = _STRING.match(text, index)
    if match:
        return _string(match[1]), match.end()
    match = _NUMBER.match(text, index)
    if match and match.end() > index:
        return float(match[0]), match.end()
    for literal, value in _LITERALS.items():
        if text.startswith(literal, index):
            return value, index + len(literal)
    raise ValueError(f'a value expected at {index}')


def json_value(text: str, depth: int = JSON_DEPTH) -> Any:
    """The value of the JSON ``text`` as ``JSON.parse`` reads it (numbers are floats), nested at most ``depth``
    levels; ``ValueError`` for what is not JSON or is nested deeper."""
    value, index = _value_at(text, 0, depth)
    if _SPACE.match(text, index).end() != len(text):
        raise ValueError(f'text after the value at {index}')
    return value


# --- One distribution ------------------------------------------------------------------------------------------------

def _header(path: str) -> Optional[dict[str, list[str]]]:
    """The header fields of a metadata file (``METADATA``, ``PKG-INFO``, ``WHEEL``), up to its first empty line, by
    their names in lower case (a field's name has no case); ``None`` when there is no such file. A field folded onto
    the next lines is one value."""
    try:
        size = os.path.getsize(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        raise Vanished(f'{path} cannot be read: {error}') from None
    data = read_bounded(path, HEADER_LIMIT) if size <= HEADER_LIMIT else _head(path)
    if data is None:
        return None
    fields: dict[str, list[str]] = {}
    last: Optional[str] = None
    for raw in data.split(b'\n'):
        line = raw.rstrip(b'\r').decode('utf-8', 'surrogateescape')
        if not line:
            break
        if line[:1] in (' ', '\t') and last is not None:
            fields[last][-1] += '\n' + line.strip()
            continue
        key, separator, value = line.partition(':')
        if separator and key and not key[0].isspace():
            last = key.strip().lower()
            fields.setdefault(last, []).append(value.strip())
    # A value does not end with the lines of white space that continued it: a name or a version stays one line.
    return {key: [value.rstrip('\n') for value in values] for key, values in fields.items()}


def _head(path: str) -> bytes:
    """The header of a large metadata file (its description follows it): up to its first empty line, which must come
    within ``HEADER_LIMIT`` bytes."""
    try:
        with open(path, 'rb') as stream:
            data = stream.read(HEADER_LIMIT)
    except OSError as error:
        raise Vanished(f'{path} cannot be read: {error}') from None
    end = re.search(rb'\r?\n\r?\n', data)
    if end is None:
        raise TooLarge(f'the header of {path} is longer than {HEADER_LIMIT} bytes')
    return data[:end.start() + 1]


def _rows(path: str) -> list[str]:
    """The paths of a ``RECORD``: each row ``path,hash,size`` with a path."""
    text = _text(path, LIST_LIMIT)
    if text is None:
        raise Unreadable(f'{path} is gone')
    try:
        rows = list(csv.reader(io.StringIO(text, newline='')))
    except csv.Error as error:
        raise Unreadable(f'{path} is not a file list: {error}') from None
    for number, row in enumerate(rows, 1):
        if len(row) != 3 or not row[0]:
            raise Unreadable(f'{path}, row {number}, is not "path,hash,size"')
    return [row[0] for row in rows]


def _lines(path: str, limit: int = SMALL_LIMIT) -> Optional[list[str]]:
    text = _text(path, limit)
    return None if text is None else [line.strip() for line in text.splitlines() if line.strip()]


def _requires_txt(lines: list[str]) -> list[str]:
    """An egg's ``requires.txt`` as requirements: ``[extra]``, ``[extra:marker]`` and ``[:marker]`` sections become
    markers."""
    out, section = [], ''
    for line in lines:
        if line.startswith('['):
            if not line.endswith(']'):
                raise Unreadable(f'a section of requires.txt that does not end: {line[:80]!r}')
            section = line[1:-1].strip()
            continue
        extra, _, marker = section.partition(':')
        conditions = [f'({marker.strip()})'] if marker.strip() else []
        if extra.strip():
            conditions.append(f'extra == "{extra.strip()}"')
        requirement, _, own = line.partition(';')
        if own.strip():
            conditions.insert(0, f'({own.strip()})')
        out.append(requirement.strip() + (f'; {" and ".join(conditions)}' if conditions else ''))
    return out


def _entry_points(text: str, path: str) -> list[tuple[str, str, str]]:
    """``(group, name, value)`` of each line of ``entry_points.txt``."""
    found, group = [], None
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped[0] in '#;':
            continue
        if stripped.startswith('['):
            if not stripped.endswith(']'):
                raise Unreadable(f'{path}:{number}: a section that does not end')
            group = stripped[1:-1].strip()
            continue
        name, separator, value = stripped.partition('=')
        if not separator or group is None or not name.strip():
            raise Unreadable(f'{path}:{number}: not "name = value" in a [group]')
        found.append((group, name.strip(), value.strip()))
    return found


def _module_names(directory: str, names: Optional[Iterable[str]]) -> list[str]:
    """The files and directories of the top-level modules ``names`` in ``directory`` (all of its modules when
    ``names`` is ``None``): a package or namespace directory, or a module's source or extension file."""
    try:
        entries = sorted(os.listdir(directory))
    except OSError:
        return []
    wanted = None if names is None else set(names)
    found = []
    for entry in entries:
        full = os.path.join(directory, entry)
        if os.path.isdir(full):
            name = entry
        elif entry.endswith(_MODULE_SUFFIXES):
            name = entry.split('.')[0]
        else:
            continue
        if _IDENTIFIER.fullmatch(name) and name != '__pycache__' and (wanted is None or name in wanted):
            found.append(full)
    return found


def _finder_roots(path: str) -> list[tuple[str, str]]:
    """The directories and files setuptools' editable finder maps, each labelled by the module it is imported as: the
    values of its ``MAPPING`` (a module's file by its name and suffix) and ``NAMESPACES`` (a portion of several, by
    its name and place, ``ns#1``)."""
    text = _text(path, SMALL_LIMIT)
    if text is None:
        raise Unreadable(f'{path}, the finder a path file imports, is gone')
    try:
        tree = ast.parse(text, path)
    except (SyntaxError, ValueError) as error:
        raise Unreadable(f'{path} is not Python: {error}') from None
    values: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id in ('MAPPING', 'NAMESPACES'):
                    try:
                        values[target.id] = ast.literal_eval(node.value)
                    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                        raise Unreadable(f'{path}: {target.id} is not a literal') from None
    mapping, namespaces = values.get('MAPPING'), values.get('NAMESPACES', {})
    if not isinstance(mapping, dict) or not all(isinstance(key, str) and isinstance(value, str)
                                                for key, value in mapping.items()):
        raise Unreadable(f'{path} maps no module to a path (MAPPING)')
    if not isinstance(namespaces, dict) or not all(isinstance(value, list) and all(isinstance(item, str)
                                                                                   for item in value)
                                                   for value in namespaces.values()):
        raise Unreadable(f'{path}: NAMESPACES is not lists of paths')
    found = [(name if os.path.isdir(root) else name + os.path.basename(root)[len(os.path.basename(value)):], root)
             for name, value in mapping.items() for root in _mapped(value)]
    for name, portions in namespaces.items():
        found += [(name if len(portions) == 1 else f'{name}#{index}', item) for index, item in enumerate(portions)]
    return found


def _mapped(path: str) -> list[str]:
    """What the finder imports for a module it maps to ``path``: the package directory, or else the file
    ``<path><suffix>`` (setuptools tries the module suffixes in turn; each that exists is kept here, for whichever is
    found first). ``[path]`` where there is neither, which ``files_digest`` says is gone."""
    if os.path.isdir(path):
        return [path]
    directory, name = os.path.split(path)
    try:
        entries = sorted(os.listdir(directory or '.'))
    except OSError:
        return [path]
    found = [os.path.join(directory, entry) for entry in entries
             if entry.startswith(name + '.') and entry.endswith((*_MODULE_SUFFIXES, '.pyc'))
             and os.path.isfile(os.path.join(directory, entry))]
    return found or [path]


_UNREAD = object()


@dataclasses.dataclass(eq=False)
class Installed:
    """A distribution on the import path: its normalized ``name`` and ``version`` (``None`` when its header cannot be
    read: ``broken`` says why, and its name is that of its metadata directory), its metadata directory or file, the
    directory of the import path that holds it, whether it is the first of its name, whether it is an egg's."""
    name: str
    version: Optional[str]
    metadata: str
    site: str
    first: bool
    egg: bool
    broken: Optional[str] = None
    _read: dict = dataclasses.field(default_factory=dict, repr=False)

    def _once(self, key: str, read: Callable[[], Any]) -> Any:
        """``read()`` once; what it raised, raised again."""
        if key not in self._read:
            try:
                self._read[key] = (read(), None)
            except Unreadable as error:
                self._read[key] = (None, error)
            except (OSError, ValueError, RecursionError) as error:  # a path of the metadata a file cannot have
                self._read[key] = (None, Unreadable(f'{self.metadata}: {error!r}'))
        value, error = self._read[key]
        if error is not None:
            raise error
        return value

    def _file(self, name: str) -> str:
        return os.path.join(self.metadata, name)

    def paths(self) -> Optional[tuple[str, ...]]:
        """The files its file list holds, as absolute paths (``None`` when it has no list)."""
        def read() -> Optional[tuple[str, ...]]:
            if self.broken:
                raise Unreadable(self.broken)
            if not os.path.isdir(self.metadata):
                return None
            if not self.egg:
                record = self._file('RECORD')
                if not os.path.exists(record):
                    return None
                relative, base = _rows(record), self.site
            else:
                relative, base = _lines(self._file('installed-files.txt'), LIST_LIMIT), self.metadata
                if relative is None:
                    relative, base = _lines(self._file('SOURCES.txt'), LIST_LIMIT), self.site
                if relative is None:
                    return None
            return tuple(os.path.normpath(os.path.join(base, *path.split('/'))) for path in relative)
        return self._once('paths', read)

    def requires(self) -> list[str]:
        """Its requirements as written, as ``importlib.metadata`` reads them: ``Requires-Dist`` of its header
        (``METADATA``, an egg's ``PKG-INFO``), else an egg's ``requires.txt``."""
        def read() -> list[str]:
            if self.broken:
                raise Unreadable(self.broken)
            directory = os.path.isdir(self.metadata)
            header = _header(self._file('PKG-INFO' if self.egg else 'METADATA') if directory else self.metadata)
            written = list((header or {}).get('requires-dist', []))
            if written or not self.egg:
                return written
            return _requires_txt((_lines(self._file('requires.txt')) if directory else None) or [])
        return self._once('requires', read)

    def entry_points(self) -> list[tuple[str, str, str]]:
        def read() -> list[tuple[str, str, str]]:
            if not os.path.isdir(self.metadata):
                return []
            path = self._file('entry_points.txt')
            text = _text(path, SMALL_LIMIT)
            return [] if text is None else _entry_points(text, path)
        return self._once('entry_points', read)

    def direct(self) -> Optional[dict]:
        """``direct_url.json``: how it was installed (PEP 610), or ``None``."""
        def read() -> Optional[dict]:
            if self.egg or not os.path.isdir(self.metadata):
                return None
            path = self._file('direct_url.json')
            text = _text(path, DIRECT_LIMIT)
            if text is None:
                return None
            try:
                value = json_value(text)
            except ValueError as error:
                raise Unreadable(f'{path} is not JSON: {error}') from None
            if not isinstance(value, dict) or not isinstance(value.get('url'), str):
                raise Unreadable(f'{path} names no URL')
            if isinstance(value.get('dir_info'), dict):
                _local_directory(value['url'], path)
            return value
        return self._once('direct', read)

    def editable(self) -> bool:
        direct = self.direct()
        return bool(direct and isinstance(direct.get('dir_info'), dict) and direct['dir_info'].get('editable') is True)

    def installer(self) -> str:
        def read() -> str:
            if not os.path.isdir(self.metadata):
                return ''
            text = _text(self._file('INSTALLER'), DIRECT_LIMIT)
            return (text or '').strip()
        return self._once('installer', read)

    def top_level(self) -> Optional[list[str]]:
        """The names ``top_level.txt`` gives, or ``None``."""
        def read() -> Optional[list[str]]:
            if not os.path.isdir(self.metadata):
                return None
            return _lines(self._file('top_level.txt'))
        return self._once('top_level', read)

    def roots(self) -> list[str]:
        """Its source roots (above), as real paths."""
        found: list[str] = []
        for _, path in self.labelled_roots():
            if path not in found:
                found.append(path)
        return found

    def labelled_roots(self) -> list[tuple[str, str]]:
        """``(label, real path)`` of each source root: the label is the module name it is imported under (the key of
        a finder's mapping; else its file's or directory's name)."""
        def read() -> list[tuple[str, str]]:
            if self.broken:
                raise Unreadable(self.broken)
            if self.egg:
                names = self.top_level()
                found = [(os.path.basename(path), path) for path in _module_names(self.site, names)] \
                    if names is not None else []
            elif self.editable():
                found = self._editable_roots()
            else:
                tops: set[str] = set()
                for path in self.paths() or ():
                    relative = os.path.relpath(path, self.site)
                    top = relative.split(os.sep)[0]
                    if top in (os.pardir, os.curdir, '__pycache__', os.path.basename(self.metadata)) \
                            or (top == relative and top.endswith('.pth')) or top.endswith(('.dist-info', '.data')):
                        continue
                    tops.add(top)
                found = [(top, os.path.join(self.site, top)) for top in sorted(tops)]
            real: list[tuple[str, str]] = []
            for label, root in found:
                path = os.path.realpath(root)
                if os.path.dirname(path) == path:
                    raise Unreadable(f'a source root of {self.name} is the file system\'s root')
                if (label, path) not in real:
                    real.append((label, path))
            return real
        return self._once('roots', read)

    def _editable_roots(self) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        for path in self.paths() or ():
            if not path.endswith('.pth') or os.path.dirname(path) != self.site:
                continue
            text = _text(path, SMALL_LIMIT)
            for line in (text or '').splitlines():
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if '\x00' in line:
                    raise Unreadable(f'{path} has a line with a NUL byte, which no path holds')
                if line.startswith(('import ', 'import\t')):
                    finders = _FINDER.findall(line)
                    if not finders:
                        raise Unreadable(f'{path} runs code the resolver cannot map: {line[:80]!r}')
                    for finder in finders:
                        found += _finder_roots(os.path.join(self.site, f'{finder}.py'))
                    continue
                directory = os.path.join(self.site, line)
                if os.path.realpath(directory) == os.path.dirname(os.path.realpath(directory)):
                    raise Unreadable(f'{path} adds the file system\'s root to the import path')
                if os.path.isdir(directory):
                    found += [(os.path.basename(path), path) for path in _module_names(directory, self.top_level())]
        return found

    def top_names(self) -> set[str]:
        """The top-level module names it gives (of its file list, ``top_level.txt`` or its source roots)."""
        names = set(self.top_level() or ())
        for label, _ in (self.labelled_roots() if self.egg or self.editable() else ()):
            names.add(label.split('.')[0].split('#')[0])
        for path in self.paths() or ():
            relative = os.path.relpath(path, self.site)
            top = relative.split(os.sep)[0]
            name = top if top != relative else top.split('.')[0] if top.endswith(_MODULE_SUFFIXES) else ''
            if _IDENTIFIER.fullmatch(name) and name != '__pycache__':
                names.add(name)
        return names


def _file_key(path: str) -> Optional[tuple[int, int]]:
    """The file ``path`` names, as its device and inode; ``None`` when there is none."""
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return None
    return (info.st_dev, info.st_ino) if stat.S_ISREG(info.st_mode) else None


def _local_directory(url: str, where: str) -> str:
    """The directory a ``file:`` URL names; ``Unreadable`` for another URL, or the file system's root."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError as error:
        raise Unreadable(f'{where}: {url[:80]!r} is not a URL: {error}') from None
    if parts.scheme != 'file' or parts.netloc not in ('', 'localhost') or not parts.path:
        raise Unreadable(f'{where}: {url[:80]!r} is not a file: URL of this machine')
    path = urllib.request.url2pathname(urllib.parse.unquote(parts.path))
    if not os.path.isabs(path) or os.path.dirname(os.path.normpath(path)) == os.path.normpath(path):
        raise Unreadable(f'{where}: {url[:80]!r} names the file system\'s root or no absolute path')
    return path


def _archive_sha256(info: dict) -> Optional[str]:
    hashes = info.get('hashes')
    if isinstance(hashes, dict) and isinstance(hashes.get('sha256'), str) and _SHA256.fullmatch(hashes['sha256']):
        return hashes['sha256']
    written = info.get('hash')
    if isinstance(written, str) and written.startswith('sha256=') and _SHA256.fullmatch(written[7:]):
        return written[7:]
    return None


# --- The import path -------------------------------------------------------------------------------------------------

class Environment:
    """The distributions on an import path (``sys.path`` by default), in its order, and who owns which file. One
    environment serves several resolutions of one process; it reads the import path when it is made."""

    def __init__(self, path: Optional[Sequence[str]] = None):
        self.path = list(sys.path if path is None else path)
        self.installed: list[Installed] = []
        self.first: dict[str, Installed] = {}
        self.directories: list[str] = []
        self._listed: Optional[dict[str, list[Installed]]] = None
        self._rooted: list[tuple[Installed, str]] = []
        self._unreadable: dict[int, str] = {}
        self._reserved: Optional[dict[str, set[str]]] = None
        self._conda: Optional[dict[str, list[tuple[str, str]]]] = None
        seen: set[str] = set()
        for entry in self.path:
            try:
                directory = os.path.realpath(entry or os.curdir)
                key = physical(directory)
                if key in seen or not os.path.isdir(directory):
                    continue
            except (OSError, ValueError, TypeError):
                continue
            seen.add(key)
            self.directories.append(directory)
            try:
                items = sorted(os.listdir(directory))
            except OSError:
                continue
            for item in items:
                lowered = item.lower()
                if lowered.endswith(('.dist-info', '.egg-info')):
                    self._add(directory, item, lowered.endswith('.egg-info'))

    def _add(self, directory: str, item: str, egg: bool) -> None:
        where = os.path.join(directory, item)
        header = os.path.join(where, 'PKG-INFO' if egg else 'METADATA') if os.path.isdir(where) else where
        broken, name, version = None, None, None
        try:
            fields = _header(header)
            if fields is None:
                raise Unreadable(f'{header} is missing')
            name, version = (fields.get('name') or [None])[0], (fields.get('version') or [None])[0]
            if not name or not version:
                raise Unreadable(f'{header} names no Name or no Version')
        except (Unreadable, OSError) as error:
            broken = f'the metadata of {item} cannot be read: {error}'
            name, version = item.split('-')[0].rsplit('.', 1)[0], None
        normalized = canonicalize_name(name)
        installed = Installed(normalized, version, where, directory, normalized not in self.first, egg, broken)
        self.installed.append(installed)
        self.first.setdefault(normalized, installed)

    # Owners.

    def _index(self) -> dict[tuple[int, int], list[Installed]]:
        """The files of every file list, by the file each path is (its device and inode: a path through a link, a
        hard link and a path in another case are the file they name)."""
        if self._listed is None:
            self._listed = {}
            for installed in self.installed:
                if installed.broken:
                    continue
                try:
                    paths = installed.paths()
                    rooted = installed.editable() or installed.egg
                    roots = installed.roots() if rooted else []
                    rooted_keys = [(installed, physical(root)) for root in roots]
                except (Unreadable, OSError, ValueError) as error:
                    self._unreadable[id(installed)] = str(error)
                    continue
                for path in paths or ():
                    key = _file_key(path)
                    if key is None:
                        continue
                    entries = self._listed.setdefault(key, [])
                    if installed not in entries:
                        entries.append(installed)
                self._rooted += rooted_keys
        return self._listed

    def owners(self, path: str) -> list[Installed]:
        """The distributions that own the file ``path`` (above)."""
        key = _file_key(path)
        listed = list(self._index().get(key, ())) if key is not None else []
        if listed:
            return listed
        try:
            key = physical(path)
        except (OSError, ValueError):
            return []
        holding = [(installed, root) for installed, root in self._rooted if _within(key, root)]
        if not holding:
            return []
        innermost = max(len(root) for _, root in holding)
        holding = [installed for installed, root in holding if len(root) == innermost]
        found: list[Installed] = []
        for installed in holding:
            if installed not in found and (installed.first or not any(
                    other.first and other.name == installed.name for other in holding)):
                found.append(installed)
        return found

    def portion_owners(self, locations: Iterable[str]) -> list[Installed]:
        """The owners of the files in the directories of a namespace package (bytecode caches left out)."""
        found: list[Installed] = []
        for location in locations:
            for base, directories, names in os.walk(location):
                directories[:] = sorted(name for name in directories if name != '__pycache__')
                for name in sorted(names):
                    found += [owner for owner in self.owners(os.path.join(base, name)) if owner not in found]
        return found

    def unreadable(self, installed: Installed) -> Optional[str]:
        """Why the file list or the source roots of ``installed`` cannot be read, if they cannot."""
        self._index()
        return installed.broken or self._unreadable.get(id(installed))

    def near(self, directories: Iterable[Optional[str]]) -> tuple[list[tuple[Installed, str]], list[Installed]]:
        """Of the distributions in ``directories`` of the import path: those whose metadata cannot be read (with
        why), and those that have no file list and no source roots, which may own a file no list holds."""
        wanted = {physical(directory) for directory in directories if directory}
        unreadable, unlisted = [], []
        for installed in self.installed:
            if physical(installed.site) not in wanted:
                continue
            why = self.unreadable(installed)
            if why:
                unreadable.append((installed, why))
            elif installed.paths() is None and not (installed.egg and installed.roots()):
                unlisted.append(installed)
        return unreadable, unlisted

    def host(self, directory: str) -> frozenset[str]:
        """The names of the host's distribution: ``eeglayoutlab``, and that of whichever distribution owns the
        ``eeglayoutlab`` package in ``directory`` (an older name of an editable install, say)."""
        return frozenset({'eeglayoutlab', *(owner.name for owner in self.owners(os.path.join(directory,
                                                                                               '__init__.py')))})

    def reserved(self, top: str, names: Iterable[str]) -> set[str]:
        """Of the distributions ``names`` (the runtime's and the host's), those that give the top-level module
        ``top``."""
        if self._reserved is None:
            self._reserved = {}
            for name in names:
                installed = self.first.get(name)
                if installed is None or self.unreadable(installed):
                    continue
                try:
                    given = installed.top_names()
                except (Unreadable, OSError, ValueError):
                    continue
                for module in given:
                    self._reserved.setdefault(module, set()).add(name)
        return self._reserved.get(top, set())

    # Values.

    def conda_records(self) -> dict[str, list[tuple[str, str]]]:
        """``{normalized name: [(version, build)]}`` of the conda records of the prefixes, by their file names
        ``<name>-<version>-<build>.json``; an earlier prefix's first."""
        if self._conda is None:
            self._conda = {}
            for prefix in runtime_identity._prefixes():
                try:
                    names = sorted(os.listdir(os.path.join(prefix, 'conda-meta')))
                except OSError:
                    continue
                for filename in names:
                    parts = filename[:-len('.json')].rsplit('-', 2) if filename.endswith('.json') else []
                    if len(parts) == 3 and all(parts):
                        self._conda.setdefault(canonicalize_name(parts[0]), []).append((parts[1], parts[2]))
        return self._conda

    def conda_directories(self) -> list[str]:
        return [os.path.join(prefix, 'conda-meta') for prefix in runtime_identity._prefixes()]

    def value(self, installed: Installed) -> tuple[str, list[str], list[str]]:
        """``(value, files, directories)``: the value ``installed`` enters ``distributions`` with (above), the files
        it hashed and the directories it read for it. ``Unreadable`` (``Vanished`` among them) when it cannot be
        formed."""
        why = self.unreadable(installed)
        if why:
            raise Unreadable(why)
        try:
            return self._value(installed)
        except (OSError, ValueError) as error:  # a path of the metadata a file cannot have
            raise Unreadable(f'{installed.metadata}: {error!r}') from None

    def _value(self, installed: Installed) -> tuple[str, list[str], list[str]]:
        version = installed.version
        direct = installed.direct()
        # conda installs a package by pip from the directory it built it in, so a conda record comes first, unless
        # the distribution is editable.
        if installed.installer() == 'conda' and not installed.egg and not installed.editable():
            records = self.conda_records()
            for conda in runtime_identity.CONDA_NAMES.get(installed.name, (installed.name,)):
                for recorded, build in records.get(canonicalize_name(conda), ()):
                    if recorded == version:
                        return f'{version} {build}', [], []
        if installed.egg or (direct is not None and isinstance(direct.get('dir_info'), dict)):
            return self._by_files(installed)
        if direct is not None and isinstance(direct.get('archive_info'), dict):
            digest = _archive_sha256(direct['archive_info'])
            return (f'{version} sha256:{digest}', [], []) if digest else self._by_files(installed)
        if direct is not None and isinstance(direct.get('vcs_info'), dict):
            commit = direct['vcs_info'].get('commit_id')
            if isinstance(commit, str) and commit:
                return f'{version} vcs:{commit}', [], []
        wheel = _header(os.path.join(installed.metadata, 'WHEEL')) if os.path.isdir(installed.metadata) else None
        tags = (wheel or {}).get('tag')
        return f'{version} {".".join(tags) if tags else "pip"}', [], []

    @staticmethod
    def _by_files(installed: Installed) -> tuple[str, list[str], list[str]]:
        roots = installed.labelled_roots()
        if not roots:
            raise Unreadable(f'{installed.name} is entered by its files, and no source root of it is found'
                             + (' (an .egg-info without top_level.txt)' if installed.egg else ''))
        try:
            digest, files, directories = files_digest(roots)
        except (OSError, ValueError) as error:
            raise Vanished(f'a file of {installed.name} cannot be read: {error!r}') from None
        return f'{installed.version} files:{digest}', files, directories
