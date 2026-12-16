"""Record labels (plan 0005, slice 2): the scenario preset a saved record was computed with and a name the user
gives it. They are presentation metadata of one workspace and never enter a key.

A label is ``W/annotations/record-labels/<record_id>.json``, where ``record_id`` is the record's key (64 lowercase
hex digits)::

    {"schema": "eeglayoutlab-record-label/2", "record_id": <key>, "preset_id"?: <id>, "name"?: <text>,
     "updated_at": <ISO ms Z>}

A label names its record by key, so 0.4.0 writes ``/2`` (phase 4, slice 14) and reads 0.3's
``eeglayoutlab-record-label/1`` too (``SCHEMAS``); a label of 0.3 that is updated is written as ``/2``.

- ``preset_id`` names a scenario preset of the interface (``SCENARIO_PRIOR_PRESETS`` in webapp/lib/fmri-prior.ts):
  a lowercase letter, then up to 63 lowercase letters, digits or underscores. The service does not know the
  presets; the interface shows the label of a known id and ignores an unknown one.
- ``name`` is trimmed, 1 to ``NAME_UNITS`` UTF-16 units, without control characters.

Unlike electrode-name annotations (``jobs.annotations``), a label changes: ``update(record_id, patch)`` merges the
members the patch names (``null`` clears one) and replaces the file atomically (``records.atomic_json``); a label
left with neither member is removed. The record need not exist yet: the design page labels a search when it is
submitted. The directories are created with mode 0700 and checked as the annotation directories are (a real
directory, not a link, below the resolved workspace). ``list()`` reads every label; a file that fails its checks
is skipped and logged, so one damaged label never hides the library.
"""
from __future__ import annotations

import errno
import logging
import os
import re
import stat as stat_module
import threading
from typing import Any, Optional

from ..schemas import jsjson
from . import nodefs, nodepath, records
from .records import scandir

__all__ = ['SCHEMA', 'SCHEMAS', 'DIRECTORY', 'NAME_UNITS', 'RecordLabelError', 'normalize_patch', 'RecordLabels']

SCHEMA = 'eeglayoutlab-record-label/2'
SCHEMAS = ('eeglayoutlab-record-label/1', SCHEMA)  # the versions read, 0.x's first
DIRECTORY = ('annotations', 'record-labels')
NAME_UNITS = 120
FILE_BYTES = 4096
MAX_FILES = 5000
_KEY = re.compile('[a-f0-9]{64}')
_FILE = re.compile('([a-f0-9]{64})\\.json')
_TEMPORARY = re.compile('[a-f0-9]{64}\\.json\\.[a-f0-9-]{36}\\.tmp')
PRESET_ID = re.compile('[a-z][a-z0-9_]{0,63}')
_MEMBERS = ('preset_id', 'name')
_LOG = logging.getLogger(__name__)

INVALID_RECORD = 'Invalid record identifier.'
INVALID_LABEL = 'Invalid record label.'
UNAVAILABLE = 'Record label storage is unavailable.'
LIMIT = 'Record label storage limit reached.'


class RecordLabelError(Exception):
    """A refusal shown to the browser with its status (``annotation_safe``, as the library routes answer)."""

    annotation_safe = True

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _utf16_length(text: str) -> int:
    return len(text.encode('utf-16-le', errors='surrogatepass')) // 2


def _name(value: Any) -> Optional[str]:
    """A name as stored: trimmed, or ``None`` for an empty one. Raises ``RecordLabelError`` (400)."""
    if not isinstance(value, str):
        raise RecordLabelError(INVALID_LABEL)
    name = jsjson.js_trim(value)
    if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in name) or _utf16_length(name) > NAME_UNITS:
        raise RecordLabelError(INVALID_LABEL)
    return name or None


def normalize_patch(value: Any) -> dict[str, Optional[str]]:
    """The members a patch sets: ``preset_id`` and ``name``, each a value or ``None`` to clear it. A patch is an
    object with at least one of them and nothing else. Raises ``RecordLabelError`` (400)."""
    if not isinstance(value, dict) or not value or any(key not in _MEMBERS for key in value):
        raise RecordLabelError(INVALID_LABEL)
    out: dict[str, Optional[str]] = {}
    if 'preset_id' in value:
        preset = value['preset_id']
        if preset is not None and not (isinstance(preset, str) and PRESET_ID.fullmatch(preset)):
            raise RecordLabelError(INVALID_LABEL)
        out['preset_id'] = preset
    if 'name' in value:
        out['name'] = None if value['name'] is None else _name(value['name'])
    return out


def _public(value: dict) -> dict:
    """The label without its schema: ``{record_id, preset_id?, name?, updated_at}``."""
    return {'record_id': value['record_id'], **{key: value[key] for key in _MEMBERS if key in value},
            'updated_at': value['updated_at']}


def _valid(value: Any, record_id: str) -> bool:
    if (not isinstance(value, dict) or not (isinstance(value.get('schema'), str) and value['schema'] in SCHEMAS)
            or value.get('record_id') != record_id):
        return False
    if any(key not in ('schema', 'record_id', *_MEMBERS, 'updated_at') for key in value):
        return False
    if not any(key in value for key in _MEMBERS) or not isinstance(value.get('updated_at'), str):
        return False
    try:
        normalized = normalize_patch({key: value[key] for key in _MEMBERS if key in value})
    except RecordLabelError:
        return False
    return all(normalized[key] is not None and normalized[key] == value[key] for key in normalized)


class RecordLabels:
    """The record labels of one workspace W (``W/annotations/record-labels``). Calls run one at a time."""

    def __init__(self, workspace: str, now: Any = None):
        from ..server.workspace import iso_now

        self.workspace = nodepath.resolve(workspace)
        self.now = now or iso_now
        self._lock = threading.Lock()

    def directory(self, create: bool = False) -> Optional[str]:
        """The checked directory, or ``None`` while it does not exist; with ``create`` its missing components are
        made with mode 0700. Raises ``RecordLabelError`` (409) for a component that is a link or not a directory."""
        current = nodefs.realpath_sync(self.workspace)
        for part in DIRECTORY:
            current = nodepath.join(current, part)
            if not os.path.lexists(nodefs.encode(current)):
                if not create:
                    return None
                os.mkdir(nodefs.encode(current), 0o700)
            info = nodefs.lstat(current)
            if (not stat_module.S_ISDIR(info.st_mode) or stat_module.S_ISLNK(info.st_mode)
                    or nodefs.realpath_sync(current) != current):
                raise RecordLabelError(UNAVAILABLE, 409)
        return current

    def _read(self, path: str, record_id: str) -> Optional[dict]:
        """The stored label of a file, or ``None`` when it fails its checks (a link, a large or linked file, a
        value that is not a label of this record)."""
        try:
            fd = os.open(nodefs.encode(path), os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0))
        except OSError as error:
            if error.errno == errno.ENOENT:
                return None
            if error.errno == errno.ELOOP:
                _LOG.warning('record label %s is a link; ignored', path)
                return None
            raise
        try:
            info = os.fstat(fd)
            if not stat_module.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > FILE_BYTES:
                _LOG.warning('record label %s failed its file checks; ignored', path)
                return None
            data = os.read(fd, FILE_BYTES + 1)
        finally:
            os.close(fd)
        try:
            value = jsjson.parse(nodefs.decode(data))
        except ValueError:
            value = None
        if not _valid(value, record_id):
            _LOG.warning('record label %s is not a label of its record; ignored', path)
            return None
        return value

    def list(self) -> dict[str, dict]:
        """Every valid label by record id, in name order. Raises ``RecordLabelError`` (409) when the directory
        cannot be used."""
        with self._lock:
            try:
                directory = self.directory()
                if directory is None:
                    return {}
                out: dict[str, dict] = {}
                for name, _ in sorted(scandir(directory)):
                    match = _FILE.fullmatch(name)
                    if match is None:
                        if not _TEMPORARY.fullmatch(name):
                            _LOG.warning('unexpected file %s among the record labels; ignored', name)
                        continue
                    value = self._read(nodepath.join(directory, name), match.group(1))
                    if value is not None:
                        out[match.group(1)] = _public(value)
                return out
            except RecordLabelError:
                raise
            except Exception:  # noqa: BLE001 - presentation storage: any failure is the same refusal
                _LOG.exception('record labels could not be listed')
                raise RecordLabelError(UNAVAILABLE, 409) from None

    def get(self, record_id: Any) -> Optional[dict]:
        """The label of ``record_id``, or ``None``. Raises ``RecordLabelError`` (400 for an invalid id, 409)."""
        if not (isinstance(record_id, str) and _KEY.fullmatch(record_id)):
            raise RecordLabelError(INVALID_RECORD)
        with self._lock:
            directory = self.directory()
            value = directory and self._read(nodepath.join(directory, f'{record_id}.json'), record_id)
            return _public(value) if value else None

    def update(self, record_id: Any, patch: Any) -> Optional[dict]:
        """Merges ``patch`` (``normalize_patch``) into the label of ``record_id`` and returns the new label, or
        ``None`` when it was removed. Raises ``RecordLabelError``: 400 for an invalid id or patch, 507 beyond
        ``MAX_FILES`` labels, 409 when the directory cannot be used, 503 when the file cannot be written."""
        if not (isinstance(record_id, str) and _KEY.fullmatch(record_id)):
            raise RecordLabelError(INVALID_RECORD)
        changes = normalize_patch(patch)
        with self._lock:
            try:
                directory = self.directory(create=True)
                path = nodepath.join(directory, f'{record_id}.json')
                stored = self._read(path, record_id) or {}
                members = {key: stored[key] for key in _MEMBERS if key in stored}
                for key, value in changes.items():
                    if value is None:
                        members.pop(key, None)
                    else:
                        members[key] = value
                if not members:
                    try:
                        os.unlink(nodefs.encode(path))
                        records._sync_directory(directory)
                    except FileNotFoundError:
                        pass
                    return None
                if not stored and sum(1 for name, _ in scandir(directory) if _FILE.fullmatch(name)) >= MAX_FILES:
                    raise RecordLabelError(LIMIT, 507)
                value = {'schema': SCHEMA, 'record_id': record_id,
                         **{key: members[key] for key in _MEMBERS if key in members}, 'updated_at': self.now()}
                records.atomic_json(path, value)
                return _public(value)
            except RecordLabelError:
                raise
            except Exception:  # noqa: BLE001
                _LOG.exception('record label %s could not be written', record_id)
                raise RecordLabelError(UNAVAILABLE, 503) from None
