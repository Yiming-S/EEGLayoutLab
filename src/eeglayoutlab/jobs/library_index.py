"""The library's persistent index (no Node counterpart): what ``jobs.library.Library`` keeps of each record, written to
``W/.eeglayoutlab/library-index.json`` so that the first listing of a process does not read and check every record.

A record's row is kept by its ``cache.json``'s full stamp (``reception_records._read_stamp``: device, inode, mode,
owner, size, modification and change times), the stamp the library's own memos use, so a write, a replacement, a
``chmod`` or a copy that keeps the modification time all move it; the change time is set by the kernel. The whole file
counts only for the same index schema, root, code (every file of the ``eeglayoutlab`` package, by content), Python and
pydantic versions: anything else, a file that
does not parse or does not have the expected shape, and the index is read as empty. A coordinate evaluation whose row
read the strict-area reference report is kept with the report's SHA-256, and counts only while the report the pointer
names has it. What is not kept is computed on each refresh as before: a radius record's ``compatible`` (the code,
runtime and head identities and the forward-input check), the offline datasets and the warnings. A record that failed
is never kept.

Unlike every other file of the service, the index is written with the standard library's ``json``: it holds Python
values to be read back as they were (``normalize_request`` writes integers, where ``jsjson.parse`` reads every number
as a float), is never hashed and never meets Node. It is written atomically (``records.atomic_bytes``); a write that
fails is ignored, since the index only saves time.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Optional

from . import nodefs, nodepath
from .records import atomic_bytes

__all__ = ['INDEX_FILE', 'INDEX_SCHEMA', 'DATASETS', 'context', 'load', 'save', 'plain']

INDEX_FILE = 'library-index.json'
# /2: no previous-search member (phase 4, slice 5); /3: the records of 0.3 (slice 12); /4: the keys and record formats
# of 0.4.0 (slice 14). An index of another version is read as empty.
INDEX_SCHEMA = 'eeglayoutlab-library-index/4'
DATASETS = ('cache', 'design_evaluation', 'legacy_radius', 'legacy_design_evaluation')
_STAMP_FIELDS = 8
_code: Optional[str] = None


def _code_digest() -> str:
    """SHA-256 of every file of the ``eeglayoutlab`` package (relative path and bytes, in path order), once per
    process: about 100 files, 5 ms."""
    global _code
    if _code is None:
        base = Path(__file__).resolve().parents[1]
        digest = hashlib.sha256()
        for path in sorted(base.rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                name = path.relative_to(base).as_posix().encode('utf-8')
                data = path.read_bytes()
                digest.update(len(name).to_bytes(4, 'big') + name + len(data).to_bytes(8, 'big') + data)
        _code = digest.hexdigest()
    return _code


def context(root: str) -> dict:
    """What the whole index is kept by."""
    import pydantic
    import pydantic_core

    return {'schema': INDEX_SCHEMA, 'root': root, 'code': _code_digest(), 'python': sys.version,
            'pydantic': [pydantic.VERSION, pydantic_core.__version__]}


def plain(value: Any) -> bool:
    """Whether ``json`` writes ``value`` so that it reads back equal and of the same types: dicts with string keys,
    lists, strings, integers, floats, booleans and ``None`` only (no tuple, which would come back a list, and no
    ``UNDEFINED``)."""
    stack = [value]
    while stack:
        item = stack.pop()
        if item is None or isinstance(item, (str, bool, int, float)):
            continue
        if isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            if not all(isinstance(key, str) for key in item):
                return False
            stack.extend(item.values())
        else:
            return False
    return True


def _stamp(value: Any) -> Optional[tuple]:
    if (isinstance(value, list) and len(value) == _STAMP_FIELDS
            and all(isinstance(field, int) and not isinstance(field, bool) for field in value)):
        return tuple(value)
    return None


def _radius_entry(entry: Any) -> Optional[dict]:
    if not isinstance(entry, dict) or _stamp(entry.get('stamp')) is None or not isinstance(entry.get('row'), dict):
        return None
    if 'inputs' in entry and not isinstance(entry['inputs'], dict):
        return None
    layout = entry.get('layout')
    if 'layout' in entry and not (isinstance(layout, list) and len(layout) == 2 and isinstance(layout[0], bool)):
        return None
    return {**entry, 'stamp': _stamp(entry['stamp'])}


def _coordinate_entry(entry: Any) -> Optional[dict]:
    if (not isinstance(entry, dict) or _stamp(entry.get('stamp')) is None
            or not (entry.get('row') is None or isinstance(entry.get('row'), dict))
            or not (entry.get('reference') is None or isinstance(entry.get('reference'), str))):
        return None
    return {**entry, 'stamp': _stamp(entry['stamp'])}


def load(path: str, expected: dict) -> dict[str, dict[str, dict]]:
    """The entries of each dataset (``DATASETS``; one of 0.x is kept as a coordinate evaluation is, a row or none and
    the reference report's digest) by key, or none: a missing file, one that
    does not parse, has another shape or another ``context``. Leftover temporaries of an interrupted write are
    removed."""
    empty: dict[str, dict[str, dict]] = {dataset: {} for dataset in DATASETS}
    directory, name = nodepath.dirname(path), path[len(nodepath.dirname(path)):].lstrip('/')
    try:
        for entry in os.scandir(nodefs.encode(directory)):
            leftover = os.fsdecode(entry.name)
            if leftover.startswith(name + '.') and leftover.endswith('.tmp') and len(leftover) == len(name) + 41:
                os.unlink(entry.path)
    except OSError:
        pass
    try:
        with open(nodefs.encode(path), 'rb') as stream:
            value = json.loads(stream.read())
    except (OSError, ValueError, RecursionError):
        return empty
    if not isinstance(value, dict) or value.get('context') != expected:
        return empty
    loaded = {}
    for dataset, check in (('cache', _radius_entry), ('design_evaluation', _coordinate_entry),
                           ('legacy_radius', _coordinate_entry), ('legacy_design_evaluation', _coordinate_entry)):
        entries = value.get(dataset)
        if not isinstance(entries, dict):
            return empty
        loaded[dataset] = {key: checked for key, entry in entries.items() if (checked := check(entry)) is not None}
    return loaded


def save(path: str, expected: dict, entries: dict[str, dict[str, dict]]) -> bool:
    """Writes the index atomically; whether it was written (a failure is ignored)."""
    try:
        data = json.dumps({'context': expected, **{dataset: {key: {**entry, 'stamp': list(entry['stamp'])}
                                                             for key, entry in entries[dataset].items()}
                                                   for dataset in DATASETS}},
                          separators=(',', ':'), allow_nan=True).encode('ascii')
        atomic_bytes(path, data)
        return True
    except (OSError, TypeError, ValueError, RecursionError):
        return False
