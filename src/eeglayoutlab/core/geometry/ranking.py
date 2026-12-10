"""Geometric coverage of a layout and the two rankings of one pool (``webapp/lib/layout-geometry-ranking.ts``).

The coverage distance of a layout is the mean, over the 64 standard64 reference positions, of the distance to the
nearest electrode of the layout, in Ernie native millimetres. It is a coverage baseline, not a reconstruction
estimate: it uses no head model, source prior or noise.

``coverage_distance_mm`` and ``rank_layouts`` mirror ``meanNearestDistance`` and the ranking half of
``rankLayoutGeometry``: the same distance to the last bit (``jsjson.hypot`` is ``Math.hypot``), the same exclusion
of unusable candidates, the same choice among identical coordinates and the same tie rule. Which saved records
form one comparable pool (protocol, head, evaluation settings, design constraints) stays with the caller, as it
needs the library's records.

Pure Python floats (no ``numpy``), so the command line and scripts can rank layouts without the interface.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Optional, Sequence

from ...schemas import jsjson

__all__ = ['reference_targets', 'coverage_distance_mm', 'coordinate_key', 'rank_layouts']

MIN_ELECTRODES, MAX_ELECTRODES = 8, 64


def reference_targets(mapping: Mapping[str, Any]) -> list[list[float]]:
    """The 64 standard64 positions in Ernie native millimetres (``golden.standard64.xyz_mm`` of the mapping file)."""
    return [[float(v) for v in point] for point in mapping['golden']['standard64']['xyz_mm']]


def _points(value: Any) -> Optional[list[list[float]]]:
    """``value`` as 8 to 64 finite ``[x, y, z]`` rows, else ``None``."""
    if not isinstance(value, (list, tuple)) or not MIN_ELECTRODES <= len(value) <= MAX_ELECTRODES:
        return None
    rows = []
    for point in value:
        if (not isinstance(point, (list, tuple)) or len(point) != 3
                or not all(jsjson.is_number(v) and math.isfinite(float(v)) for v in point)):
            return None
        rows.append([float(v) for v in point])
    return rows


def coverage_distance_mm(points: Sequence[Sequence[float]], targets: Sequence[Sequence[float]]) -> float:
    """The mean over ``targets`` of the distance to the nearest of ``points``."""
    if not points or not targets:
        raise ValueError('coverage distance needs at least one point and one target')
    total = 0.0
    for target in targets:
        nearest = math.inf
        for point in points:
            distance = jsjson.hypot(target[0] - point[0], target[1] - point[1], target[2] - point[2])
            if distance < nearest:
                nearest = distance
        total += nearest
    return total / len(targets)


def coordinate_key(points: Sequence[Sequence[float]]) -> str:
    """A key that is equal for the same set of positions in any order (JavaScript number formatting)."""
    return ';'.join(sorted(','.join(jsjson.number_to_string(float(v)) for v in point) for point in points))


def rank_layouts(items: Sequence[dict[str, Any]], targets: Optional[Sequence[Sequence[float]]] = None, *,
                 mapping: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """Field and geometry rankings of one pool of layouts.

    Each item is ``{'id': str, 'xyz_mm': [[x, y, z], ...], 'field_relative': number}``. Both rankings use the same
    complete, coordinate-distinct pool: ``rows`` by field retention, highest first; ``geometry_rows`` by coverage
    distance, shortest first. Exact ties are ordered by id. Among items with identical positions the smallest id
    is kept. An empty or non-string id is left out as ``invalid_record_id`` and listed under the id ``''``.
    ``excluded`` lists every item left out with its reason, sorted by id, and ``exclusion_counts`` counts the
    reasons. The items are not changed.
    """
    if targets is None and mapping is None:
        raise TypeError("rank_layouts() needs 'targets' or 'mapping'")
    reference = [list(point) for point in (targets if targets is not None else reference_targets(mapping))]
    if not reference:
        raise ValueError('coverage distance needs at least one target')
    reference_key = coordinate_key(reference)
    seen_ids: dict[str, int] = {}
    for item in items:
        raw_id = item.get('id')
        key_id = raw_id if isinstance(raw_id, str) else ''
        seen_ids[key_id] = seen_ids.get(key_id, 0) + 1
    excluded: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for item in items:
        raw_id = item.get('id')
        identifier = raw_id if isinstance(raw_id, str) else ''

        def exclude(reason: str, identifier: str = identifier) -> None:
            excluded.append({'id': identifier, 'reason': reason})

        if not identifier or seen_ids[identifier] > 1:
            exclude('duplicate_record_id' if identifier else 'invalid_record_id')
            continue
        if item.get('xyz_mm') is None:
            exclude('missing_coordinates')
            continue
        points = _points(item['xyz_mm'])
        if points is None:
            exclude('invalid_coordinates')
            continue
        field = item.get('field_relative')
        if field is None:
            exclude('missing_field_score')
            continue
        if not jsjson.is_number(field) or not math.isfinite(float(field)) or float(field) < 0:
            exclude('invalid_field_score')
            continue
        key = coordinate_key(points)
        if key == reference_key:
            exclude('standard64_reference')
            continue
        candidates.append({'id': identifier, 'field_relative': float(field),
                           'geometry_distance_mm': coverage_distance_mm(points, reference), 'key': key})
    candidates.sort(key=lambda row: row['id'])
    kept: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        key = candidate.pop('key')
        if key in kept:
            excluded.append({'id': candidate['id'], 'reason': 'duplicate_coordinates', 'kept_id': kept[key]})
        else:
            kept[key] = candidate['id']
            rows.append(candidate)
    rows.sort(key=lambda row: (-row['field_relative'], row['id']))
    for rank, row in enumerate(rows, start=1):
        row['field_rank'] = rank
    geometry_rows = sorted(rows, key=lambda row: (row['geometry_distance_mm'], row['id']))
    for rank, row in enumerate(geometry_rows, start=1):
        row['geometry_rank'] = rank
    excluded.sort(key=lambda row: (row['id'], row['reason']))
    counts: dict[str, int] = {}
    for row in excluded:
        counts[row['reason']] = counts.get(row['reason'], 0) + 1
    return {'rows': rows, 'geometry_rows': geometry_rows, 'excluded': excluded, 'exclusion_counts': counts}
