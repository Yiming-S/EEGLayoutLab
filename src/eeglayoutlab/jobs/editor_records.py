"""Saved electrode-editor evaluations and the layouts the editor can start from: ``ElectrodeEditorService.records``
and ``parents`` of Node's ``webapp/server/electrode-editor-server.mjs`` (lines 64-87) with ``validateEditorResult``
(line 22), statement by statement.

- ``records(store)`` lists every ``<records>/electrode-editor/<key>/cache.json`` that holds an ``evaluate``
  result whose checksum, stored key and request key (``sha256(JSON.stringify({request, identity}))``) agree and
  that ``validate_editor_result`` accepts; anything else is skipped silently, as Node never exposes incomplete
  evaluations as scores. The rows are sorted newest first by ``finished_at``.
- ``parents(library)`` lists the library summaries of completed strict-area and radius layouts searched under
  independent noise whose full record has saved region patches. Node first narrows the rows to one browser's
  view (``visible``); locally every row is visible, so there is no such filter.

Plan 0005 slice 7 (decision K2): a parent may have 8 to 63 electrodes. ``parents`` also lists the radius layouts
searched with an ``electrode_count`` (8 to 48) under independent noise and without a data prior whose full record
has that many points and saved region patches, in the library's order among the 64-electrode ones, which Node leaves
out; and a preparation result whose parent echo (the parent's library record, as the worker returns it) has a layout
of 8 to 63 points must have one original index per point, where Node takes 64 whatever the parent. Evaluation
results already follow their request's slots, and ``records`` lists those of every parent. For 64-electrode parents
every check, message and row is Node's.

Plan 0005 slice 9: an edited layout keeps the parent's minimum spacing (``parent_spacing_mm``: a radius parent's
``request.min_spacing_mm``, else 4 mm). ``validate_editor_result`` takes it as ``spacing_mm`` (Node's 4 by default): the
run path passes the parent's (``jobs.editor.EditorJobs.check_result``); ``records`` reads no parent and keeps Node's 4 mm
check, which every parent's spacing meets.

Optimization batch 3 (decision 3): ``parent_layout`` is what an editor parent digest covers, the members of a parent's
library record that define the layout the editor evaluates (an allow-list: a schema tag, ``id``, ``dataset_id``,
``region_count``, the effective minimum spacing, ``layout.{xyzMm, regionIndices, regionPatchVertexIndices,
referenceXyzMm}`` and ``provenance.{sha256, geometry_sha256, surface_admissibility_sha256}``), and
``parent_layout_digest`` its ``sha256(JSON.stringify(...))``. A record's status and display members (``compatible``,
``label``, ``status``, ``finished_at``, ``metrics``, ``geometry``, ``request``, the other layout and provenance
members) and its own member order never move the digest. The frozen Node host digests the whole record.

Phase 4, slice 14: the editor worker writes ``electrode-editor/2``; ``validate_editor_result`` reads 0.x's
``electrode-editor/1`` too (``EDITOR_RESULT_SCHEMAS``, read when a result is checked: the frozen Node rules put the
host's one version back). The parent digest's projection keeps ``electrode-editor-parent/1``.

Known differences from Node, none of which reaches a key: ``records`` sorts with V8's algorithm as Node 26 runs it
(``jssort``), so with a row whose ``finished_at`` is not a string the sort fails (Node's ``TypeError``) exactly when
Node 26's does, but 3 to 7 rows can fail on one side only under Node 22 or 24; and it compares ``finished_at``
texts by UTF-16 code units where Node uses ``localeCompare`` (ICU), which orders Node's own ``toISOString`` stamps
the same way (stamps that ICU orders otherwise can change which rows are compared, and so whether the sort fails).
"""
from __future__ import annotations

import math
import re
from typing import Any

from ..schemas import jsjson
from ..compat import jssort
from .design_result import same
from .identity import UNDEFINED, JSTypeError, _js_string, _member, _same, js_truthy, request_key
from .records import RecordStore

__all__ = ['EDITOR_RESULT_SCHEMA', 'EDITOR_RESULT_SCHEMAS', 'RESTORED_AS', 'EditorResultError', 'validate_editor_result', 'records',
           'parents', 'parent_spacing_mm', 'PARENT_LAYOUT_SCHEMA', 'PARENT_LAYOUT_MEMBERS', 'PARENT_PROVENANCE_MEMBERS',
           'parent_layout', 'parent_layout_digest']

# 0.4.0's version of a result, which the worker writes (``workflows.electrode_editor.SCHEMA``), and the versions read.
EDITOR_RESULT_SCHEMA = 'electrode-editor/2'
EDITOR_RESULT_SCHEMAS = ('electrode-editor/1', EDITOR_RESULT_SCHEMA)
RESTORED_AS = 'draft_requires_current_evaluation'
_KEY = re.compile('[a-f0-9]{64}')
_PARENT_DATASETS = ('strict_area', 'cache')
_METRICS = ('sensitivity_tail', 'localization_relative', 'median_mm', 'p90_mm')
_SCORES = ('field_relative', 'sensitivity_tail', 'localization_relative')
_MIN_PARENT = 8  # plan 0005 slice 7: the fewest electrodes of a parent (jobs.editor.MIN_PARENT_ELECTRODES)
# Batch 3 (decision 3): the members of a parent library record that define the layout the editor evaluates, in the
# order the projection writes them (``parent_layout``).
PARENT_LAYOUT_SCHEMA = 'electrode-editor-parent/1'
PARENT_LAYOUT_MEMBERS = ('xyzMm', 'regionIndices', 'regionPatchVertexIndices', 'referenceXyzMm')
PARENT_PROVENANCE_MEMBERS = ('sha256', 'geometry_sha256', 'surface_admissibility_sha256')


class EditorResultError(ValueError):
    """An editor result Node refuses; the message is Node's, verbatim."""


# --- JavaScript values ------------------------------------------------------------------------------------------

def _nullish(value: Any) -> bool:
    return value is None or value is UNDEFINED


def _opt(value: Any, key: str) -> Any:
    """``value?.key``."""
    return UNDEFINED if _nullish(value) else _member(value, key)


def _length(value: Any) -> Any:
    """``value?.length`` of a parsed JSON value: an object's ``length`` member, ``undefined`` for a number."""
    if isinstance(value, list):
        return len(value)
    if isinstance(value, str):
        return len(value.encode('utf-16-le', errors='surrogatepass')) // 2
    if isinstance(value, dict):
        return value.get('length', UNDEFINED)
    return UNDEFINED


def _required_length(value: Any) -> Any:
    """``value.length``: V8's ``TypeError`` for ``null`` and ``undefined``."""
    _member(value, 'length')
    return _length(value)


def _method(value: Any, expression: str, method: str) -> list:
    """The array whose ``method`` Node calls; V8's ``TypeError`` for anything else."""
    if _nullish(value):
        raise JSTypeError(f"Cannot read properties of {'null' if value is None else 'undefined'} (reading '{method}')")
    if not isinstance(value, list):
        raise JSTypeError(f'{expression}.{method} is not a function')
    return value


def _finite(value: Any) -> bool:
    """``Number.isFinite(value)``."""
    return jsjson.is_number(value) and math.isfinite(jsjson.to_number(value))


def _defined(members: list[tuple[str, Any]]) -> dict:
    """An object literal as ``JSON.stringify`` writes it: ``undefined`` members are left out."""
    return {key: value for key, value in members if value is not UNDEFINED}


# --- validateEditorResult ---------------------------------------------------------------------------------------

def parent_spacing_mm(parent: Any) -> int | float:
    """The minimum electrode spacing of a parent library record (plan 0005 slice 9): a radius layout's
    ``request.min_spacing_mm``, else 4 (a strict-area layout, a radius layout without it, or no parent)."""
    if not isinstance(parent, dict) or not _same(parent.get('dataset_id', UNDEFINED), 'cache'):
        return 4
    value = _opt(parent.get('request', UNDEFINED), 'min_spacing_mm')
    if not jsjson.is_number(value):
        return 4
    spacing = jsjson.to_number(value)
    return int(spacing) if spacing.is_integer() else spacing


def parent_layout(parent: Any) -> dict:
    """What an editor parent digest covers (batch 3, decision 3): the schema tag ``PARENT_LAYOUT_SCHEMA``, the
    parent's ``id``, ``dataset_id`` and ``region_count``, its minimum spacing (``parent_spacing_mm``), its layout's
    points, region labels, region patches and reference (``PARENT_LAYOUT_MEMBERS``) and the provenance members that
    pin a strict-area report, the region geometry and the surface admission (``PARENT_PROVENANCE_MEMBERS``), in this
    order. These are what the worker reads of the parent (``eeglayoutlab.workflows.electrode_editor``) besides its
    label and the report's location; a member the worker comes to read must be added here. Members a record lacks
    are left out, so any JSON value (a partial echo, ``null``) has a projection."""
    layout, provenance = _opt(parent, 'layout'), _opt(parent, 'provenance')
    return _defined([
        ('schema', PARENT_LAYOUT_SCHEMA),
        ('id', _opt(parent, 'id')),
        ('dataset_id', _opt(parent, 'dataset_id')),
        ('region_count', _opt(parent, 'region_count')),
        ('spacing_mm', parent_spacing_mm(parent)),
        ('layout', _defined([(name, _opt(layout, name)) for name in PARENT_LAYOUT_MEMBERS])),
        ('provenance', _defined([(name, _opt(provenance, name)) for name in PARENT_PROVENANCE_MEMBERS])),
    ])


def parent_layout_digest(parent: Any) -> str:
    """An editor parent's digest (batch 3, decision 3): ``sha256(JSON.stringify(parent_layout(parent)))``. It stays
    the same while the record's status and display members change (``compatible`` above all, which the radius code
    identity moves); Node's is ``sha256(JSON.stringify(parent))``."""
    return jsjson.sha256_hex(parent_layout(parent))


def validate_editor_result(r: Any, request: Any, spacing_mm: int | float = 4) -> None:
    """``validateEditorResult(r, request)``: raises ``EditorResultError`` with Node's message, or ``JSTypeError``
    where V8 throws one; returns ``None`` for a result Node accepts. ``spacing_mm`` is the parent's minimum spacing
    (plan 0005 slice 9; Node's 4 mm by default)."""
    schema = _opt(r, 'schema')
    if (not (isinstance(schema, str) and schema in EDITOR_RESULT_SCHEMAS) or not _same(_member(r, 'status'), 'completed')
            or not same(_member(r, 'request'), request)):
        raise EditorResultError('Editor result identity mismatch')
    if _same(_member(request, 'action'), 'prepare'):
        parent = _member(r, 'parent')
        regions = _member(r, 'regions')
        if (not _same(_opt(parent, 'id'), _member(request, 'parent_id'))
                or not _same(_length(_member(r, 'original_indices')), _prepared_count(parent))
                or not _same(_length(regions), _member(parent, 'region_count'))
                or any(_region_invalid(a) for a in _method(regions, 'r.regions', 'some'))):
            raise EditorResultError('Invalid editor region data')
        return
    slots = _method(_member(request, 'slots'), 'request.slots', 'filter')
    enabled = [js_truthy(_member(s, 'enabled')) for s in slots]
    n = sum(enabled)
    if (not _same(_member(r, 'electrode_count'), n) or not _same(_length(_member(r, 'evaluated_xyz_mm')), n)
            or not _same(_length(_member(r, 'active_slots')), n)
            or not _same(_length(_member(r, 'region_indices')), n)):
        raise EditorResultError('Invalid edited electrode count')
    if not same([i for i, on in enumerate(enabled) if on], _member(r, 'active_slots')):
        raise EditorResultError('Stable electrode identities changed')
    distance = _member(r, 'minimum_distance_mm')
    if (not _finite(distance) or jsjson.to_number(distance) < spacing_mm - 1e-7
            or any(_point_invalid(p) for p in _method(_member(r, 'evaluated_xyz_mm'), 'r.evaluated_xyz_mm', 'some'))):
        raise EditorResultError('Invalid edited geometry')
    for m in (_member(r, 'baseline'), _member(r, 'parent_metrics'), _member(r, 'edited_metrics')):
        if not js_truthy(m) or not _finite(_member(m, 'field_relative')) or not _finite(_member(m, 'field_absolute')):
            raise EditorResultError('Missing field metric')
        for k in _METRICS:
            if _member(m, k) is not None and not _finite(_member(m, k)):
                raise EditorResultError('Invalid editor metric')
    for m in (_member(r, 'parent_metrics'), _member(r, 'edited_metrics')):
        values = [_member(m, k) for k in _SCORES]
        expected = None if any(v is None for v in values) else min(jsjson.to_number(v) for v in values)
        score = _member(m, 'conditional_global')
        if (score is not None if expected is None
                else not _finite(score) or abs(expected - jsjson.to_number(score)) > 1e-10):
            raise EditorResultError('Invalid editor decision score')


def _prepared_count(parent: Any) -> int:
    """The number of original indices a preparation has: Node's 64, or the point count of a parent echo whose layout
    has 8 to 63 points (plan 0005 slice 7). It reads ``parent?.layout?.xyzMm``, so a missing parent fails where
    Node's check does (``r.parent.region_count``)."""
    xyz = _opt(_opt(parent, 'layout'), 'xyzMm')
    return len(xyz) if isinstance(xyz, list) and _MIN_PARENT <= len(xyz) < 64 else 64


def _region_invalid(a: Any) -> bool:
    """``!a.bank_indices?.length || a.bank_indices.length !== a.xyz_mm?.length``."""
    indices = _member(a, 'bank_indices')
    if not js_truthy(_length(indices)):
        return True
    return not _same(_required_length(indices), _length(_member(a, 'xyz_mm')))


def _point_invalid(p: Any) -> bool:
    """``p.length !== 3 || !p.every(Number.isFinite)``."""
    if not _same(_required_length(p), 3):
        return True
    return not all(_finite(v) for v in _method(p, 'p', 'every'))


# --- records() --------------------------------------------------------------------------------------------------

def records(store: RecordStore) -> list[dict]:
    """``await records()``: the saved ``evaluate`` results as editor drafts, newest first.

    Errors listing the record tree propagate (Node rejects); a record that cannot be read or fails a check is
    skipped. The sort (``jssort``, Node's comparator) raises ``JSTypeError`` where Node's does (a row compared as
    ``b`` without a string ``finished_at``).
    """
    rows = []
    for key in store.keys('editor'):
        if not (isinstance(key, str) and _KEY.fullmatch(key)):
            continue
        try:
            c = store.read(store.path('editor', key, 'cache.json'))
            r = _member(c, 'result')
            request = _opt(r, 'request')
            if (not _same(_opt(request, 'action'), 'evaluate')
                    or not _same(jsjson.sha256_hex(r), _member(c, 'result_sha256'))
                    or not _same(_member(c, 'key'), key) or _request_key(request, _member(c, 'identity')) != key):
                continue
            validate_editor_result(r, request)
            rows.append(_defined([
                ('key', key), ('finished_at', _member(c, 'finished_at')),
                ('parent_id', _member(request, 'parent_id')), ('parent_label', _member(r, 'parent_label')),
                ('electrode_count', _member(r, 'electrode_count')), ('active_regions', _member(r, 'active_regions')),
                ('metrics', _member(r, 'edited_metrics')), ('request', request), ('protocol', _member(r, 'schema')),
                ('restored_as', RESTORED_AS),
            ]))
        except Exception:  # noqa: BLE001 - Never expose incomplete evaluations as scores.
            continue
    return jssort.array_sort(rows, _newest_first)


def _request_key(request: Any, identity: Any) -> str:
    """``hash({request, identity})``: an absent identity is left out of the text."""
    return jsjson.sha256_hex({'request': request}) if identity is UNDEFINED else request_key(request, identity)


def _newest_first(a: dict, b: dict) -> int:
    """``(a, b) => b.finished_at.localeCompare(a.finished_at)``, by UTF-16 code units."""
    mine = b.get('finished_at', UNDEFINED)
    if _nullish(mine):
        raise JSTypeError(f"Cannot read properties of {'null' if mine is None else 'undefined'} "
                          "(reading 'localeCompare')")
    if not isinstance(mine, str):
        raise JSTypeError('b.finished_at.localeCompare is not a function')
    x = mine.encode('utf-16-be', errors='surrogatepass')
    y = _js_string(a.get('finished_at', UNDEFINED)).encode('utf-16-be', errors='surrogatepass')
    return (x > y) - (x < y)


# --- parents() --------------------------------------------------------------------------------------------------

def parents(library: Any) -> list[dict]:
    """``await parents()``: the library summaries (``Library.list()`` order) of completed strict-area and radius
    layouts without a noise model whose full record (``Library.get``) has ``layout.regionPatchVertexIndices``:
    Node's 64-electrode layouts and, since plan 0005 slice 7, radius layouts searched with an ``electrode_count`` and
    no data prior whose record has that many points (8 to 63); since slice 15 never a search on another head.
    ``library`` is a ``jobs.library.Library``; its errors propagate, as Node's do. The listing refreshes the library
    once and each record is then read without another refresh (Node refreshes on every ``get``; the rows are the same
    unless the store changes during the call), and a radius record whose file keeps the full stamp its row was built
    at is not read again: ``Library.layout_shape`` keeps what this reads of its layout."""
    rows = []
    for summary in library.list()['records']:
        count = _opt(summary.get('request', UNDEFINED), 'electrode_count')
        if (not _same(summary.get('status', UNDEFINED), 'completed')
                or summary.get('dataset_id', UNDEFINED) not in _PARENT_DATASETS
                or js_truthy(_opt(summary.get('request', UNDEFINED), 'noise_model'))
                # Plan 0005 slice 15: a search on another head was scored there; the editor scores on Ernie.
                or js_truthy(_opt(summary.get('request', UNDEFINED), 'head_id'))
                or js_truthy(_opt(summary.get('request', UNDEFINED), 'design_head_ids'))
                or (js_truthy(count) and (not _k_count(count)
                                          or js_truthy(_opt(summary.get('request', UNDEFINED), 'data_prior'))))):
            continue
        shape = getattr(library, 'layout_shape', None)
        if shape is not None:
            patches, points = shape(summary['id'])
        else:
            layout = _opt(library.get(summary['id'], refresh=False), 'layout')
            patches, points = js_truthy(_opt(layout, 'regionPatchVertexIndices')), _length(_opt(layout, 'xyzMm'))
        if patches and _same(points, count if js_truthy(count) else 64):
            rows.append(summary)
    return rows


def _k_count(value: Any) -> bool:
    """A radius request's ``electrode_count`` of a K parent: an integer of 8 to 63."""
    return jsjson.is_integer(value) and _MIN_PARENT <= jsjson.to_number(value) < 64
