"""Circumference and cephalic index of Ernie and of each head package (plan 0005, slice 13).

The nearest-heads panel of the personalizer compares a person's tape circumference and cephalic index (CI) with
these measurements and evaluates the layout on the closest heads. This module has no Node counterpart: it serves
``GET /api/design-evaluation/head-measurements`` of the Python service only, and ``/api/design-evaluation/heads``
keeps Node's bytes. It reads packages and never writes; it hashes into no key.

Definition ``standard64-equator/1``, on a head's mapped standard64 (``mapping.npz`` ``reference_xyz_mm``; for Ernie,
the forward bank's ``reference_xyz_mm``, equal to the interface's golden standard64):

- C is the perimeter of the closed 3D polygon through the 20 equator electrodes in ring order (``EQUATOR``, the
  10-10 equator where a tape circumference is taken), with no projection: Fpz, T8, Oz and T7 lie several mm off a
  common plane. The polygon is about 0.5-0.6 % (3 mm) shorter than a smooth curve through the same points.
- L = |Oz - Fpz|, W = |T8 - T7| and CI = 100 W / L.

The arithmetic is plain Python floats, as the interface's mirror (``webapp/lib/head-measurements.ts``) computes it.
Values are unrounded. A head's measurements are computed only when its ``mapping.npz`` still has the digest its
``package.json`` records (``InputIntegrity.digest``), and are cached by that digest; any failure for one head gives
``measurements: null`` and leaves it listed. numpy is imported only to read an array.
"""
from __future__ import annotations

import logging
import math
import numbers
import re
import threading
from typing import Any, Optional

from ..schemas import jsjson
from . import design_heads, nodefs, nodepath
from . import data_packages
from .integrity import BANK_POINTER, InputIntegrity
from .runtime import installed_environment

__all__ = ['SCHEMA', 'DEFINITION', 'STANDARD64', 'EQUATOR', 'EQUATOR_ROWS', 'SCALES', 'equator_measurements',
           'head_listing', 'ernie_measurements', 'listing']

LOG = logging.getLogger('eeglayoutlab.server')

SCHEMA = 'eeglayoutlab-head-measurements/1'
DEFINITION = 'standard64-equator/1'
# BioSemi64 order: golden.standard64.names of webapp/public/data/ernie-mni-mapping.json.
STANDARD64 = (
    'Fp1', 'AF7', 'AF3', 'F1', 'F3', 'F5', 'F7', 'FT7', 'FC5', 'FC3', 'FC1', 'C1', 'C3', 'C5', 'T7', 'TP7',
    'CP5', 'CP3', 'CP1', 'P1', 'P3', 'P5', 'P7', 'P9', 'PO7', 'PO3', 'O1', 'Iz', 'Oz', 'POz', 'Pz', 'CPz',
    'Fpz', 'Fp2', 'AF8', 'AF4', 'AFz', 'Fz', 'F2', 'F4', 'F6', 'F8', 'FT8', 'FC6', 'FC4', 'FC2', 'FCz', 'Cz',
    'C2', 'C4', 'C6', 'T8', 'TP8', 'CP6', 'CP4', 'CP2', 'P2', 'P4', 'P6', 'P8', 'P10', 'PO8', 'PO4', 'O2',
)
# The 10-10 equator in ring order, from Fpz over the right ear and Oz back to Fp1.
EQUATOR = ('Fpz', 'Fp2', 'AF8', 'F8', 'FT8', 'T8', 'TP8', 'P8', 'PO8', 'O2',
           'Oz', 'O1', 'PO7', 'P7', 'TP7', 'T7', 'FT7', 'F7', 'AF7', 'Fp1')
EQUATOR_ROWS = tuple(STANDARD64.index(name) for name in EQUATOR)
_FPZ, _OZ, _T7, _T8 = (STANDARD64.index(name) for name in ('Fpz', 'Oz', 'T7', 'T8'))
# The distance scales of the nearest-heads panel (decision N2): the sample SDs of the 10 IXI heads, rounded
# (16.7 mm and 3.47); there is no published source.
SCALES = {'circumference_mm': 17, 'cephalic_index': 3.5}

_SHA256 = re.compile('[a-f0-9]{64}')
_CACHE_LIMIT = 256
# Measurements by the SHA-256 of the file they were read from (content-addressed, so never stale). The routes run
# in worker threads.
_BY_DIGEST: dict[str, Optional[dict]] = {}
_LOCK = threading.Lock()


def _points(xyz: Any) -> Optional[list[tuple[float, float, float]]]:
    """The 64 rows as tuples of Python floats, or ``None`` unless ``xyz`` is 64 x 3 finite real numbers."""
    shape = getattr(xyz, 'shape', None)
    if shape is not None:
        # A numpy array: numeric with exactly this shape (tolist gives Python numbers).
        if tuple(shape) != (64, 3) or getattr(getattr(xyz, 'dtype', None), 'kind', '') not in ('f', 'i', 'u'):
            return None
        xyz = xyz.tolist()
    if isinstance(xyz, (str, bytes)):
        return None
    try:
        if len(xyz) != 64:
            return None
        points = []
        for row in xyz:
            if isinstance(row, (str, bytes)) or len(row) != 3:
                return None
            point = []
            for value in row:
                if isinstance(value, bool) or not isinstance(value, numbers.Real):
                    return None
                value = float(value)
                if not math.isfinite(value):
                    return None
                point.append(value)
            points.append((point[0], point[1], point[2]))
    except (TypeError, ValueError, OverflowError):
        return None
    return points


def equator_measurements(xyz: Any) -> Optional[dict]:
    """``{circumference_mm, cephalic_index, length_mm, breadth_mm}`` of a standard64 in BioSemi64 order (a numpy
    array or nested sequence), or ``None`` unless it is 64 x 3, all finite, with L > 0 and W > 0."""
    points = _points(xyz)
    if points is None:
        return None
    ring = [points[row] for row in EQUATOR_ROWS]
    circumference = 0.0
    for i in range(len(ring)):
        circumference += math.dist(ring[i], ring[(i + 1) % len(ring)])
    length = math.dist(points[_FPZ], points[_OZ])
    breadth = math.dist(points[_T7], points[_T8])
    if not (length > 0 and breadth > 0):
        return None
    return {'circumference_mm': circumference, 'cephalic_index': 100 * breadth / length, 'length_mm': length,
            'breadth_mm': breadth}


def _reference_xyz(path: str) -> Any:
    """``reference_xyz_mm`` of an ``.npz`` as float64; only that member is read."""
    import numpy

    with numpy.load(path, allow_pickle=False) as archive:
        return numpy.asarray(archive['reference_xyz_mm'], dtype=numpy.float64)


def _read_json(path: str) -> Any:
    """``JSON.parse(await readFile(path, 'utf8'))``, as ``design_heads`` reads package files."""
    return jsjson.parse(nodefs.decode(nodefs.read_file(path)))


def _get(value: Any, key: str) -> Any:
    """``value?.[key]`` of parsed JSON, ``None`` when absent or when ``value`` is not an object."""
    return value.get(key) if isinstance(value, dict) else None


def _measured(inputs: InputIntegrity, relative: str, expected: Any) -> Optional[dict]:
    """The measurements of the ``reference_xyz_mm`` of ``relative`` (inside the project) when the file has the
    digest ``expected``; ``None`` otherwise or when the array is not a usable standard64. A file that changes while
    it is read is not measured."""
    if not isinstance(expected, str) or not _SHA256.fullmatch(expected) or inputs.digest(relative) != expected:
        return None
    with _LOCK:
        if expected in _BY_DIGEST:
            cached = _BY_DIGEST[expected]
            return dict(cached) if cached is not None else None
    # The file is read where it was hashed: under the root, or in its package's installed directory.
    value = equator_measurements(_reference_xyz(data_packages.path(inputs.root, relative)))
    if inputs.digest(relative) != expected:
        return None
    with _LOCK:
        if len(_BY_DIGEST) >= _CACHE_LIMIT:
            _BY_DIGEST.clear()
        _BY_DIGEST[expected] = value
    return dict(value) if value is not None else None


def head_listing(root: str, inputs: InputIntegrity) -> list[dict]:
    """``[{head_id, dataset, subject, same_subject_as_ernie, measurements}]``: the heads of ``design_heads.heads``
    in its order, its three members as it gives them. ``same_subject_as_ernie`` is the package's
    ``mapping.same_subject_as_ernie`` when that is a boolean, else ``None``; ``measurements`` is ``None`` when
    ``mapping.npz`` no longer has the digest ``files['mapping.npz']`` records or cannot be measured."""
    listed = []
    for row in design_heads.heads(root, inputs):
        head_id = row['head_id']
        head = f'{design_heads.HEADS_DIRECTORY}/{head_id}'
        same, measurements = None, None
        try:
            manifest = _read_json(data_packages.path(root, f'{head}/package.json'))
        except Exception:  # noqa: BLE001 - the head stays listed without its measurements
            LOG.debug('head %s: package.json unreadable', head_id, exc_info=True)
            manifest = None
        else:
            flag = _get(_get(manifest, 'mapping'), 'same_subject_as_ernie')
            same = flag if isinstance(flag, bool) else None
            try:
                measurements = _measured(inputs, f'{head}/mapping.npz', _get(_get(manifest, 'files'), 'mapping.npz'))
            except Exception:  # noqa: BLE001 - as above
                LOG.debug('head %s: mapping.npz not measured', head_id, exc_info=True)
        listed.append({'head_id': head_id, 'dataset': row['dataset'], 'subject': row['subject'],
                       'same_subject_as_ernie': same, 'measurements': measurements})
    return listed


def ernie_measurements(root: str, inputs: InputIntegrity) -> Optional[dict]:
    """The measurements of the production Ernie: the ``reference_xyz_mm`` of the forward bank that
    ``results/v2/current_multiregion_bank.json`` names, when the bank still has the pointer's ``sha256``; ``None``
    on any failure (no pointer, a digest mismatch, no such member)."""
    try:
        pointer = _read_json(data_packages.path(root, BANK_POINTER))
        path = _get(pointer, 'path')
        if not isinstance(path, str) or not path:
            return None
        return _measured(inputs, path, _get(pointer, 'sha256'))
    except Exception:  # noqa: BLE001 - Ernie is then shown without measurements
        LOG.debug('Ernie bank not measured', exc_info=True)
        return None


def listing(root: str, inputs: Optional[InputIntegrity] = None) -> dict:
    """The body of ``GET /api/design-evaluation/head-measurements``. ``root`` and ``inputs`` are those of
    ``design_heads.heads`` (``inputs`` is built here when ``None``); its errors propagate."""
    if inputs is None:
        inputs = InputIntegrity(root, installed_environment(root))
    return {'schema': SCHEMA, 'definition': DEFINITION, 'scales': dict(SCALES),
            'ernie': ernie_measurements(root, inputs), 'heads': head_listing(root, inputs)}
