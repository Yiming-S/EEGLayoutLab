"""The verified candidate bank of a scientific root and its memory-mapped sidecar.

``load_bank`` reads the bank that the root's pointer names (``results/v2/current_multiregion_bank.json``), checks its
SHA-256 and its candidates', and adds the screened surface and the admission mask (``surface_admissibility``).
Candidate bank rows are exact cached FEM rows: ``candidate_rows`` gives the rows a caller needs from the loaded
member, from the digest-checked sidecar (``bank_mmap_directory``) or from the bank file, which then publishes the
sidecar (``publish_bank_mmap``, best effort).

Until phase 4, slice 7 these were statements of the coordinate evaluation (``workflows/design_evaluation.py``), which
imports ``load_bank`` and ``candidate_rows`` from here; each is as it was there. This module imports no use case and
nothing of the task system, and importing it sets nothing.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import uuid

import numpy as np

from ..adapters import data_files
from ..adapters.artifacts import sha256_file
from .surface_admissibility import load_admissibility


CANDIDATE_FIELDS = 'candidate_leadfield_v_per_am'
# Batch 3 (C4): the candidate lead fields as a plain array that workers map instead of inflating the bank member,
# <bank-mmap cache>/<the pointer's bank sha256>/: ``data_files.cache_directory(root, 'bank-mmap')``, which is in the
# caches' directory the service gives (phase 4, slice 11) and ``results/v2/bank_mmap`` of the root for a worker
# started by hand. Every row read from it is checked against the per-row SHA-256 written from the verified bank's
# own member; it is never part of an identity, a record or a package.
BANK_MMAP_RELATIVE_ROOT = Path(data_files.CACHE_KINDS['bank-mmap'])
BANK_MMAP_SCHEMA = 'bank-member-mmap/1'
BANK_MMAP_STALE_SECONDS = 3600
BANK_MMAP_FREE_MARGIN_BYTES = 256 << 20


def load_bank(root, *, candidate_fields=True):
    """The verified bank. ``candidate_fields=False`` leaves out its candidate lead fields (188 MB, 0.65 s to
    inflate); ``candidate_rows`` then reads the rows a caller needs."""
    pp = root / 'results/v2/current_multiregion_bank.json'
    p = json.loads(pp.read_text())
    report = json.loads((root / p['report']).read_text())
    if sha256_file(root / p['path']) != p['sha256'] or sha256_file(root / p['candidates']) != report['candidate_sha256']:
        raise ValueError('Forward bank integrity mismatch')
    with np.load(root / p['path'], allow_pickle=False) as bank:
        data = {k: bank[k] for k in bank.files if candidate_fields or k != CANDIDATE_FIELDS}
    # The mapped copy of the candidate fields is written in the caches' directory, never in a data package.
    data['_root'], data['_bank_path'], data['_bank_sha256'] = root, root / p['path'], p['sha256']
    eligible, admission = load_admissibility(data_files.directory(root, data_files.BASE), report['candidate_sha256'])
    with np.load(root / p['candidates'], allow_pickle=False) as g:
        if len(eligible) != len(g['surface_vertices_m']):
            raise ValueError('Exposure mask vertex indexing mismatch')
        data['_surface_vertices_mm'] = g['surface_vertices_m'] * 1000
        data['_surface_faces'] = g['surface_triangles']
        data['_allowed_bank'] = eligible[g['candidate_vertex_indices']]
        data['_candidate_vertex_indices'] = g['candidate_vertex_indices']
    data['_eligible_surface'] = eligible
    data['_admission'] = admission
    data['_candidate_sha256'] = report['candidate_sha256']
    return data, p, report


def candidate_rows(data, rows):
    """Rows ``rows`` (integer indices) of the candidate lead fields, a new C-ordered array of the bank's own bytes:
    from ``data`` when it holds the member, else from the digest-checked sidecar (``bank_mmap_directory``), else from
    the bank file that ``load_bank`` verified, inflated once (which then publishes the sidecar, best effort)."""
    if CANDIDATE_FIELDS not in data:
        if '_bank_mmap' not in data:
            data['_bank_mmap'] = _open_bank_mmap(bank_mmap_directory(data), data['_bank_sha256'])
            if data['_bank_mmap'] is False:  # present but failing a check: replaced below
                _discard_bank_mmap(bank_mmap_directory(data))
                data['_bank_mmap'] = None
        if data['_bank_mmap'] is not None:
            checked = _mapped_rows(data['_bank_mmap'], rows)
            if checked is not None:
                return checked
            data['_bank_mmap'] = None
            _discard_bank_mmap(bank_mmap_directory(data))
        with np.load(data['_bank_path'], allow_pickle=False) as bank:
            data[CANDIDATE_FIELDS] = bank[CANDIDATE_FIELDS]
        publish_bank_mmap(data)
    return data[CANDIDATE_FIELDS][rows]


def bank_mmap_directory(data):
    """The sidecar of the bank ``load_bank`` verified: ``<bank-mmap cache>/<bank sha256>``."""
    return data_files.cache_directory(data['_root'], 'bank-mmap') / data['_bank_sha256']


def _open_bank_mmap(directory, bank_sha256):
    """``(rows mapped read-only, per-row SHA-256)`` of a complete sidecar; ``None`` when there is none, ``False`` when
    one is there but its manifest, digest file or array header fails a check."""
    if not directory.exists():
        return None
    try:
        manifest = json.loads((directory / 'manifest.json').read_text())
        if (not isinstance(manifest, dict) or manifest.get('schema') != BANK_MMAP_SCHEMA
                or manifest.get('bank_sha256') != bank_sha256 or manifest.get('member') != CANDIDATE_FIELDS
                or manifest.get('dtype') != '<f8'
                or sha256_file(directory / 'row_sha256.npy') != manifest.get('row_sha256_sha256')):
            return False
        digests = np.load(directory / 'row_sha256.npy', allow_pickle=False)
        rows = np.load(directory / 'rows.npy', mmap_mode='r', allow_pickle=False)
    except (OSError, ValueError, TypeError):
        return False
    if (rows.dtype != np.dtype('<f8') or rows.ndim != 2 or list(rows.shape) != manifest.get('shape')
            or not rows.flags.c_contiguous or digests.dtype != np.uint8 or digests.shape != (rows.shape[0], 32)):
        return False
    return rows, digests


def _mapped_rows(mapped, rows):
    """The rows read from the sidecar, each checked against its SHA-256; ``None`` if any differs."""
    fields, digests = mapped
    index = np.asarray(rows)
    if index.dtype.kind not in 'iu':
        return None
    try:
        out = np.array(fields[index])
    except (OSError, ValueError):
        return None
    for row, position in zip(out.reshape(-1, fields.shape[1]), index.reshape(-1)):
        if hashlib.sha256(row.tobytes()).digest() != digests[position].tobytes():
            return None
    return out


def _discard_bank_mmap(directory):
    """Move a failing sidecar out of the way (a reader that still maps it keeps its pages) and remove it."""
    trash = directory.with_name(f'.{directory.name}.{uuid.uuid4().hex}.discard')
    try:
        os.rename(directory, trash)
    except OSError:
        return
    shutil.rmtree(trash, ignore_errors=True)


@contextmanager
def _bank_mmap_lock(base):
    """True while this process holds the publish lock, False when another worker is publishing."""
    try:
        import fcntl
    except ImportError:  # no flock (Windows): the atomic rename alone keeps the sidecar whole
        yield True
        return
    with (base / '.lock').open('a+b') as stream:
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = True
        except BlockingIOError:
            held = False
        try:
            yield held
        finally:
            if held:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def publish_bank_mmap(data):
    """Best effort: write the sidecar from the inflated member under the publish lock, through a temporary directory
    renamed into place, then remove temporary and discarded sidecars older than an hour; the sidecars of other banks
    stay, since roots with other banks can share the caches' directory (phase 4, slice 11). Only the
    holder of the lock makes a temporary directory, so one found while holding it was left by a publisher that died:
    it is removed first, whatever its age. False (and no sidecar) when another worker holds the lock, one is there
    already, the disk is short or anything fails."""
    fields = data.get(CANDIDATE_FIELDS)
    if not isinstance(fields, np.ndarray) or fields.dtype != np.dtype('<f8') or fields.ndim != 2:
        return False
    directory = bank_mmap_directory(data)
    base = directory.parent
    try:
        base.mkdir(parents=True, exist_ok=True)
        with _bank_mmap_lock(base) as held:
            if not held:
                return False
            _remove_dead_temporaries(base)
            if directory.exists():
                return False
            if shutil.disk_usage(base).free < 2 * fields.nbytes + BANK_MMAP_FREE_MARGIN_BYTES:
                return False
            temporary = base / f'.{directory.name}.{uuid.uuid4().hex}.tmp'
            try:
                temporary.mkdir()
                np.save(temporary / 'rows.npy', np.ascontiguousarray(fields), allow_pickle=False)
                digests = np.frombuffer(b''.join(hashlib.sha256(row.tobytes()).digest() for row in fields),
                                        dtype=np.uint8).reshape(-1, 32)
                np.save(temporary / 'row_sha256.npy', digests, allow_pickle=False)
                manifest = {'schema': BANK_MMAP_SCHEMA, 'bank_sha256': data['_bank_sha256'], 'member': CANDIDATE_FIELDS,
                            'shape': list(fields.shape), 'dtype': '<f8',
                            'row_sha256_sha256': sha256_file(temporary / 'row_sha256.npy'),
                            'rows_sha256': sha256_file(temporary / 'rows.npy')}
                (temporary / 'manifest.json').write_text(json.dumps(manifest, sort_keys=True))
                for name in ('rows.npy', 'row_sha256.npy', 'manifest.json'):
                    with open(temporary / name, 'rb') as stream:
                        os.fsync(stream.fileno())
                os.rename(temporary, directory)
            finally:
                shutil.rmtree(temporary, ignore_errors=True)
            _remove_stale_bank_mmaps(base, directory.name)
        return True
    except OSError:
        return False


def _remove_dead_temporaries(base):
    """Under the publish lock: the temporary directories of publishers that died (only a holder of the exclusive lock
    makes one). Without flock (Windows) a lock is not exclusive, so ``_remove_stale_bank_mmaps``'s age rule applies."""
    try:
        import fcntl  # noqa: F401 - the lock is exclusive only with flock
    except ImportError:
        return
    for entry in base.iterdir():
        try:
            if entry.name.startswith('.') and entry.name.endswith('.tmp') and entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            continue


def _remove_stale_bank_mmaps(base, keep):
    """Temporary or discarded directories older than BANK_MMAP_STALE_SECONDS. Until phase 4, slice 11 the sidecars of
    other bank versions went too; a caches' directory that several roots share holds the sidecar of each one's bank."""
    now = time.time()
    for entry in base.iterdir():
        name = entry.name
        try:
            if entry.is_symlink() or not entry.is_dir() or name == keep:
                continue
            if not (name.startswith('.') and name.endswith(('.tmp', '.discard'))):
                continue
            if now - entry.stat().st_mtime < BANK_MMAP_STALE_SECONDS:
                continue
            shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            continue
