"""The stamps of the catalog of plugins (plan 0006, slice 5; ``jobs.extensions``, "The catalog"): what the files an
answer was read from are, hashed so that a later reading can tell whether any of them changed. Only the probe
(``eeglayoutlab.workers.extension_probe``) computes them, in the interpreter of the environment and with a time
limit: the stamp kept with an answer is the one the probe took of what it read, and the service asks a probe for
the stamps of now (``identify`` and ``stamp``) and compares; it never computes one itself (it imports no module a
worker runs).

- ``witness(witness)``: the stamp of a resolver's witness (``files``, ``directories``, ``metadata``, ``missing``):
  each file by its link, when it is one, and its bytes, read again in full (no size or time shortcut); each
  directory by its names; each metadata directory by its real path, its names and the bytes of its files
  (``conda-meta`` by its real path and its names: a conda environment's records of what it installed, a file per
  package, which the resolver reads to tell the runtime's packages; retargeting it through a link is a change);
  the missing modules by their names.
- ``site(path)``: the stamp of an import path: each directory by its names, and the bytes of its path files
  (``.pth``, ``.egg-link``, ``__editable__*``) and of each distribution's ``METADATA``, ``PKG-INFO``,
  ``entry_points.txt`` and ``direct_url.json``, each metadata directory by its real path too (a ``.dist-info``
  retargeted through a link is another), and the bytes of the startup modules ``site`` imports from the path at
  every start of the interpreter (``STARTUP_MODULES``, ``sitecustomize`` and ``usercustomize``: a module, a
  package's files, an extension, and their bytecode in ``__pycache__``). Python 3.11 to 3.13 run no other file at
  start (``PYTHONSTARTUP`` is read by the interactive interpreter alone); what a startup file imported is the
  probe's to stamp (``identify``).

Only a regular file is read: a path is examined with ``lstat`` (a link is followed by ``stat`` and named), and a file
is opened without blocking and read only when the descriptor is a regular file's, so a FIFO, a socket or a device
in a directory of the path never blocks a reading; it is stamped by its kind.

A worker imports this module (the probe), so it stands on the standard library alone. A stamp is the SHA-256 of
its parts in a length-prefixed encoding (``digest``), with no JSON.
"""
from __future__ import annotations

import hashlib
import os
import stat
from typing import Any, Mapping, Optional, Sequence

__all__ = ['METADATA_FILES', 'STARTUP_MODULES', 'digest', 'names', 'file', 'witness', 'site']

# The files of a distribution's metadata directory that the site stamp holds by their bytes.
METADATA_FILES = ('METADATA', 'PKG-INFO', 'entry_points.txt', 'direct_url.json')
# The modules ``site`` imports from the import path at every start of the interpreter (``usercustomize`` where the
# user's site directory is on).
STARTUP_MODULES = ('sitecustomize', 'usercustomize')
_CHUNK = 1 << 20


def _feed(found: Any, value: Any) -> None:
    if value is None:
        found.update(b'n')
    elif isinstance(value, str):
        data = value.encode('utf-8', 'surrogatepass')
        found.update(b's%d:' % len(data))
        found.update(data)
    elif isinstance(value, (list, tuple)):
        found.update(b'l%d:' % len(value))
        for item in value:
            _feed(found, item)
    else:
        raise TypeError(f'a stamp holds strings, lists and None, not {type(value).__name__}')


def digest(value: Any) -> str:
    """The SHA-256 of ``value`` (strings, lists and ``None``, nested), each part prefixed by its kind and length."""
    found = hashlib.sha256()
    _feed(found, value)
    return found.hexdigest()


def names(directory: str) -> Optional[list[str]]:
    """The sorted names of ``directory``, ``None`` when it cannot be listed."""
    try:
        return sorted(os.listdir(directory))
    except OSError:
        return None


def _kind(mode: int) -> str:
    for test, name in ((stat.S_ISFIFO, 'fifo'), (stat.S_ISSOCK, 'socket'), (stat.S_ISCHR, 'character device'),
                       (stat.S_ISBLK, 'block device')):
        if test(mode):
            return name
    return 'special'


def _bytes(path: str) -> str:
    """The SHA-256 of a regular file's bytes; what else ``path`` is, when it is not one."""
    flags = os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOCTTY', 0)
    try:
        handle = os.open(path, flags)
    except OSError as error:
        return f'unreadable {error.errno}'
    try:
        mode = os.fstat(handle).st_mode
        if not stat.S_ISREG(mode):
            return _kind(mode)
        found = hashlib.sha256()
        while True:
            chunk = os.read(handle, _CHUNK)
            if not chunk:
                break
            found.update(chunk)
        return found.hexdigest()
    except OSError as error:
        return f'unreadable {error.errno}'
    finally:
        os.close(handle)


def file(path: str) -> list:
    """A path by its link, when it is one, and what it is: a regular file by its bytes, a directory by its names,
    anything else by its kind; ``missing`` when there is nothing."""
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return [path, 'missing']
    link: Optional[str] = None
    if stat.S_ISLNK(mode):
        try:
            link = os.readlink(path)
            mode = os.stat(path).st_mode
        except OSError:
            return [path, link, 'dangling']
    if stat.S_ISDIR(mode):
        return [path, link, names(path)]
    if stat.S_ISREG(mode):
        return [path, link, _bytes(path)]
    return [path, link, _kind(mode)]


def _is(path: str, test: Any) -> bool:
    try:
        return bool(test(os.stat(path).st_mode))
    except OSError:
        return False


def witness(found: Mapping[str, Sequence[str]]) -> str:
    """The stamp of a resolver's witness (above)."""
    metadata: list = []
    for path in found['metadata']:
        if os.path.basename(path) == 'conda-meta':
            metadata.append([path, os.path.realpath(path), names(path)])
        elif _is(path, stat.S_ISDIR):
            listed = names(path)
            metadata.append([path, os.path.realpath(path), listed,
                             [file(os.path.join(path, name)) for name in listed or ()
                              if _is(os.path.join(path, name), stat.S_ISREG)]])
        else:
            metadata.append(file(path))
    return digest([[file(path) for path in found['files']],
                   [[path, names(path)] for path in found['directories']], metadata, list(found['missing'])])


def _startup(name: str) -> bool:
    return name.split('.', 1)[0].lower() in STARTUP_MODULES


def _files(directory: str) -> list:
    """Each regular file of ``directory`` by its bytes."""
    return [file(os.path.join(directory, name)) for name in names(directory) or ()
            if _is(os.path.join(directory, name), stat.S_ISREG)]


def site(path: Sequence[str]) -> str:
    """The stamp of the import path ``path`` (above)."""
    parts: list = []
    for directory in path:
        listed = names(directory)
        parts.append([directory, listed])
        for name in listed or ():
            lowered, full = name.lower(), os.path.join(directory, name)
            if lowered.endswith(('.pth', '.egg-link')) or name.startswith('__editable__'):
                parts.append(file(full))
            elif _startup(name):
                parts.append(file(full))
                if _is(full, stat.S_ISDIR):
                    parts += _files(full) + _files(os.path.join(full, '__pycache__'))
            elif name == '__pycache__':
                parts += [file(os.path.join(full, item)) for item in names(full) or () if _startup(item)]
            elif lowered.endswith(('.dist-info', '.egg-info')):
                if _is(full, stat.S_ISDIR):
                    parts.append([full, os.path.realpath(full)])
                    parts += [file(os.path.join(full, item)) for item in METADATA_FILES]
                else:
                    parts.append(file(full))
    return digest(parts)
