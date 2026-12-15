"""Saved coordinate evaluations as library records: ``designReceptionRecord`` and ``receptionLayouts`` of Node's
``reception-v2-support.mjs`` (lines 20-126), and ``robustnessSummary`` of ``webapp/contracts/scientific-options.mjs``.

The record's bytes enter keys built on it (the editor's parent digest, reception v2's ``record_provenance``), so
it is built member by member in Node's order. ``provenance.design_result`` names the record
``{kind: 'design-evaluation', key, sha256}`` with the SHA-256 of its ``cache.json``'s exact bytes (phase 4,
slice 11; under the frozen Node rules the literal path ``results/v2/design_evaluation_jobs/<id>/cache.json``,
plan B20).

Known differences from Node, none of which reaches a key: ``reception_layouts`` reads the pointer and the reference
report once per call, not once per evaluation (each evaluation that reads them still fails with its own warning when
they do not check), and keeps each evaluation's row by its file's full stamp (``_read_stamp``) and the report's
SHA-256, so an unchanged evaluation is not read again (Node rebuilds every one, :120); a failure is never kept.

Plan 0006, slice 6: an evaluation whose request selects a plugin (``design-evaluation/3``) is read with no plugin
installed. Its request is read with ``plugins=True``, its identity holds the result's stored plugin entries
(``plugin_identity_matches``), a noise plugin is a condition of its own as a built-in model is, and the record ends
its metrics with ``extensions`` (each plugin's label, ``identity_sha256``, and a noise model's calibration or a
metric's outputs, from the stored declarations) and the metric plugins' ``extension_metrics``. Records of ``/1`` and
``/2`` are built as before.
"""
from __future__ import annotations

import errno
import hashlib
import math
from typing import Any, Callable, Optional

from ..schemas import jsjson
from ..schemas.layout_key import layout_key
from . import nodefs, nodepath
from .design_result import normalize_design_request, plugin_identity_matches, plugin_summary, validate_design_result
from .identity import UNDEFINED, _js_string, _member, _same, js_truthy, request_key
from . import records as records_module
from .records import KEY, RecordStore, node_message, read_file, stat

__all__ = ['DESIGN_RECORD_LIMIT', 'DesignRecordError', 'HashArgumentError', 'design_reception_record',
           'received', 'robustness_summary', 'reception_layouts', 'summary']

DESIGN_RECORD_LIMIT = 8 * 1024 * 1024
K_MIN = 8  # the fewest electrodes of a layout signal simulation takes (plan 0005 slice 8)
STRICT_AREA_POINTER = 'results/v2/current_strict_area_budget_study.json'


class DesignRecordError(ValueError):
    """A stored design evaluation the library refuses; the message is Node's, verbatim."""


class HashArgumentError(TypeError):
    """``createHash().update(undefined)``: Node's ``ERR_INVALID_ARG_TYPE``."""

    code = 'ERR_INVALID_ARG_TYPE'


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_stamp(info: Any) -> tuple:
    """The full stamp a memo of a file's reading is kept by: a write, ``chmod``, ``chown``, ACL change or replacement
    moves it where the modification time and size stay (the fields of ``runtime_digest._stamp``)."""
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns)


def _hash_json(value: Any) -> str:
    """``digest(JSON.stringify(value))``: ``JSON.stringify(undefined)`` is ``undefined``, which cannot be hashed."""
    if value is UNDEFINED:
        raise HashArgumentError('The "data" argument must be of type string or an instance of Buffer, TypedArray, '
                                'or DataView. Received undefined')
    return jsjson.sha256_hex(value)


def summary(record: dict) -> dict:
    """``({layout, provenance, ...record}) => record``."""
    return {key: value for key, value in record.items() if key not in ('layout', 'provenance')}


def _spread(value: Any) -> dict:
    """``{...value}`` of a parsed JSON value: an object's members, an array's or a string's indices."""
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, list):
        return {str(index): item for index, item in enumerate(value)}
    if isinstance(value, str):
        units = value.encode('utf-16-le', errors='surrogatepass')
        return {str(index): units[2 * index:2 * index + 2].decode('utf-16-le', errors='surrogatepass')
                for index in range(len(units) // 2)}
    return {}


def _nullish_median(value: Any) -> Any:
    """``value?.median ?? null``."""
    median = UNDEFINED if value is None or value is UNDEFINED else _member(value, 'median')
    return None if median is None or median is UNDEFINED else median


def _median(level: Any, side: str) -> Any:
    """``level[side]?.median ?? null``."""
    return _nullish_median(_member(level, side))


def _array(value: Any) -> Any:
    """An array's items for ``.map``; JSON.stringify writes ``null`` for an ``undefined`` item."""
    return [None if item is UNDEFINED else item for item in value]


def robustness_summary(block: Any) -> dict:
    """``robustnessSummary(block)``: per level, the median retention of the layout and of standard64; replacement is
    ``None`` unless it completed. Called on a block ``validRobustness`` accepted."""
    replacement_block = _member(block, 'replacement')
    status = (UNDEFINED if replacement_block is None or replacement_block is UNDEFINED
              else _member(replacement_block, 'status'))
    replacement: Any = None
    if _same(status, 'completed'):
        levels = _member(replacement_block, 'levels')
        replacement = {
            'rms_mm': _array([_member(level, 'rms_mm') for level in levels]),
            'fixed': {
                'candidate': [_nullish_median(_member(_member(level, 'candidate'), 'fixed_estimator')) for level in levels],
                'reference': [_nullish_median(_member(_member(level, 'reference'), 'fixed_estimator')) for level in levels],
            },
            'redigitized': {
                'candidate': [_nullish_median(_member(_member(level, 'candidate'), 'redigitized')) for level in levels],
                'reference': [_nullish_median(_member(_member(level, 'reference'), 'redigitized')) for level in levels],
            },
        }
    dropout = _member(_member(block, 'dropout'), 'random')
    impedance = _member(block, 'impedance')
    out: dict[str, Any] = {}
    protocol = _member(block, 'protocol')
    if protocol is not UNDEFINED:
        out['protocol'] = protocol
    out['dropout'] = {'removed': _array([_member(level, 'removed') for level in dropout]),
                      'candidate': [_median(level, 'candidate') for level in dropout],
                      'reference': [_median(level, 'reference') for level in dropout]}
    out['impedance'] = {'log_sd': _array([_member(level, 'log_sd') for level in impedance]),
                        'candidate': [_median(level, 'candidate') for level in impedance],
                        'reference': [_median(level, 'reference') for level in impedance]}
    out['replacement'] = replacement
    return out


def _read_pointer(root: str, relative: str) -> Any:
    from . import data_packages  # the pointers are files of the base package

    return jsjson.parse(nodefs.decode(read_file(data_packages.path(root, relative))))


# The last strict-area report's ``baseline.reference_xyz_mm`` by the SHA-256 of its bytes: every record still reads
# and checks the report, but its 4.8 MB are parsed once per report, not once per record. Swapped whole (one tuple),
# so threads share it without a lock.
_reference_memo: Optional[tuple[str, Any]] = None
# The rows of ``reception_layouts`` by (root, store root), then by key: (the record file's ``_read_stamp``, the
# reference report's SHA-256, or ``None`` for a record that returns before reading it, the row or ``None``). Each
# root's table is swapped whole at the end of a call, so threads share it without a lock.
_layout_rows: dict[tuple, dict[str, tuple]] = {}


def _copy(value: Any) -> Any:
    """A parsed JSON value's own copy: new arrays and objects, the same immutable scalars. Iterative, as
    ``jsjson.parse`` takes any nesting depth."""
    if not isinstance(value, (list, dict)):
        return value
    top: Any = [] if isinstance(value, list) else {}
    stack = [(value, top)]
    while stack:
        source, target = stack.pop()
        for key, item in (enumerate(source) if isinstance(source, list) else source.items()):
            if isinstance(item, (list, dict)):
                child: Any = [] if isinstance(item, list) else {}
                stack.append((item, child))
            else:
                child = item
            if isinstance(target, list):
                target.append(child)
            else:
                target[key] = child
    return top


def _reference_xyz(report: bytes, digest: str) -> Any:
    """``JSON.parse(report).baseline.reference_xyz_mm`` of the report whose bytes hash to ``digest``, parsed once
    per digest (a failed parse or member read raises as before and is not kept); each caller gets its own copy."""
    global _reference_memo
    memo = _reference_memo
    if memo is None or memo[0] != digest:
        memo = (digest, _member(_member(jsjson.parse(nodefs.decode(report)), 'baseline'), 'reference_xyz_mm'))
        _reference_memo = memo
    return _copy(memo[1])


def _js_min(*values: Any) -> float:
    """``Math.min(...values)`` of numbers: ``-0`` is smaller than ``+0``, ``NaN`` wins (Python's ``min`` keeps the
    first of two zeros)."""
    result = math.inf
    for value in values:
        number = jsjson.to_number(value)
        if math.isnan(number):
            return math.nan
        if number < result or (number == 0 and result == 0 and math.copysign(1, number) < 0):
            result = number
    return result


def received(value: Any) -> str:
    """The ``Received ...`` part of Node's ``ERR_INVALID_ARG_TYPE`` message (``determineSpecificType``) for a
    parsed JSON value that is not a string. An object is named by ``value.constructor?.name`` when that is a
    non-empty string, and is otherwise written as ``util.inspect`` writes it at depth -1 (``[Object]``).

    This is Node's hardened text (nodejs/node#65607, in Node 24.22 and later releases). Earlier releases (Node
    26.5, 24.21) name the object by any ``name`` member (``String(name)``) and, for a truthy primitive
    ``constructor``, throw V8's ``TypeError`` from their ``'name' in`` check instead."""
    if value is UNDEFINED:
        return 'undefined'
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return f"type boolean ({'true' if value else 'false'})"
    if jsjson.is_number(value):
        number = jsjson.to_number(value)
        return f"type number ({'-0' if number == 0 and math.copysign(1, number) < 0 else _js_string(number)})"
    if not isinstance(value, dict):
        return 'an instance of Array'
    constructor = value.get('constructor', UNDEFINED)
    if constructor is UNDEFINED:
        return 'an instance of Object'
    # A parsed primitive or array has no own ``name``, and none on its prototype.
    name = constructor.get('name') if isinstance(constructor, dict) else None
    return f'an instance of {name}' if isinstance(name, str) and name else '[Object]'


def design_reception_record(root: str, id: Any, store: Optional[RecordStore] = None, *,
                            conditions: bool = False, with_layout_key: bool = False) -> Optional[dict]:
    """``await designReceptionRecord(root, id, store, {conditions})``: a saved coordinate evaluation as a library
    record, or ``None`` (no such record, a perturbation trial, another action, or, without ``conditions``, an
    evaluation under another noise model, conductivity scenario, head or data prior).

    Raises ``DesignRecordError`` (Node's messages) for a record that fails its checks, and Node's system errors
    (``node_message`` writes their text) for an unreadable record or reference report.
    """
    return _design_record(root, id, store, conditions, with_layout_key, lambda: _reference(root))


def _reference(root: str) -> tuple[str, Any]:
    """The checked strict-area report of the pointer: ``(its SHA-256, baseline.reference_xyz_mm)``. Raises Node's
    errors for a pointer or report that cannot be read or does not check."""
    pointer = _read_pointer(root, STRICT_AREA_POINTER)
    report_path = _member(pointer, 'report')
    if not isinstance(report_path, str):  # path.join's check
        raise nodepath.InvalidArgTypeError(
            f'The "path" argument must be of type string. Received {received(report_path)}')
    from . import data_packages  # the report is a file of the base package
    report = read_file(data_packages.path(root, report_path))
    digest = _sha256(report)
    if not _same(digest, _member(pointer, 'sha256')):
        raise DesignRecordError('参照坐标报告校验失败')
    return digest, _reference_xyz(report, digest)


def reference_digest(root: str) -> Optional[str]:
    """The SHA-256 of the strict-area report the pointer names when it checks as ``_reference`` checks it (without
    parsing it), else ``None``. A report of that digest parsed once parses again: ``jobs.library_index`` keeps a row
    that read the report by this digest."""
    try:
        pointer = _read_pointer(root, STRICT_AREA_POINTER)
        report_path = _member(pointer, 'report')
        if not isinstance(report_path, str):
            return None
        from . import data_packages
        digest = _sha256(read_file(data_packages.path(root, report_path)))
        return digest if _same(digest, _member(pointer, 'sha256')) else None
    except Exception:  # noqa: BLE001 - any failure: no row is kept by the report
        return None


def _design_record(root: str, id: Any, store: Optional[RecordStore], conditions: bool, with_layout_key: bool,
                   reference: Callable[[], tuple[str, Any]]) -> Optional[dict]:
    """``design_reception_record`` whose reference report, once the record needs it, is ``reference()``
    (``_reference``'s value)."""
    if not (isinstance(id, str) and KEY.fullmatch(id)):
        return None
    store = store or RecordStore(root)
    try:
        stored_path = store.contained(store.path('design', id, 'cache.json'))
        if stat(stored_path).st_size > DESIGN_RECORD_LIMIT:
            raise DesignRecordError('设计记录过大')
        # Provenance hashes the exact persisted bytes, including JSON whitespace.
        data = read_file(stored_path)
    except OSError as error:
        if error.errno == errno.ENOENT:
            return None
        raise
    cache = jsjson.parse(nodefs.decode(data))
    r = _member(cache, 'result')
    if not _same(_member(cache, 'key'), id) or not _same(_member(cache, 'result_sha256'), _hash_json(r)):
        raise DesignRecordError('设计记录校验失败')
    # A stored request may select a plugin (plan 0006, slice 6): read from the record, with no plugin installed.
    request = normalize_design_request(_member(r, 'request'), plugins=True)
    identity = _member(cache, 'identity')
    if js_truthy(identity) and request_key(request, identity) != id:
        raise DesignRecordError('设计记录身份校验失败')
    # Perturbation trials are not nominal coordinate designs for this workflow.
    raw_request = _member(r, 'request')
    action = UNDEFINED if raw_request is None or raw_request is UNDEFINED else _member(raw_request, 'action')
    if _same(action, 'perturb'):
        return None
    validate_design_result(r, request)
    if not plugin_identity_matches(identity, r):
        raise DesignRecordError('设计记录身份校验失败')
    if not _same(action, 'evaluate'):
        return None
    condition: dict[str, Any] = {}
    for name in ('noise_model', 'conductivity_scenario', 'head_id', 'data_prior'):
        if js_truthy(request.get(name)):
            condition[name] = request[name]
    variant = len(condition) > 0
    if variant and not conditions:
        return None
    baseline = reference()[1]
    design = raw_request['design']
    nominal = r['nominal']
    scores = [_member(nominal, key) for key in ('field_relative', 'sensitivity_tail', 'localization_relative')]
    record: dict[str, Any] = {
        'id': id,
        'dataset_id': 'design_evaluation',
        'label': design['name'],
        'status': 'completed',
        'region_count': len({jsjson.to_number(v) for v in design['region_indices']}),
        'mode': 'imported_coordinates',
        # Plan 0005 slice 9: the evaluation's minimum spacing (4 mm unless its request names another).
        'spacing_mm': request.get('min_spacing_mm', 4),
        'compatible': False,
        'request': None,
        'geometry': None,
    }
    finished_at = _member(cache, 'finished_at')
    if finished_at is not UNDEFINED:
        record['finished_at'] = finished_at
    if variant:
        record['evaluation_condition'] = condition
    # Robustness leaves the nominal protocol unchanged; it adds a summary, not a condition.
    robustness = _member(r, 'robustness')
    if js_truthy(robustness):
        record['robustness'] = robustness_summary(robustness)
    record['metrics'] = {**_spread(nominal), 'conditional_global': (
        None if any(v is None or v is UNDEFINED for v in scores) else _js_min(*scores))}
    # A /3 record (plan 0006, slice 6) labels its plugins from their stored declarations and keeps the metric
    # plugins' values, in its listing row too.
    plugins = plugin_summary(r)
    if plugins is not None:
        record['extensions'] = plugins
        extension_metrics = _member(r, 'extension_metrics')
        if extension_metrics is not UNDEFINED:
            record['extension_metrics'] = extension_metrics
    layout: dict[str, Any] = {'id': id, 'xyzMm': r['evaluated_xyz_mm']}
    if baseline is not UNDEFINED:
        layout['referenceXyzMm'] = baseline
    layout['regionIndices'] = design['region_indices']
    record['layout'] = layout
    provenance = _spread(_member(r, 'provenance'))
    forward_mode = _member(r, 'forward_mode')
    if forward_mode is not UNDEFINED:
        provenance['forward_mode'] = forward_mode
    elif 'forward_mode' in provenance:
        del provenance['forward_mode']
    # The record the layout was taken from, by kind, key and the digest of its bytes (phase 4, slice 11); the Node
    # host named it by its path under the root, and a record of 0.x keeps that name (its store's layout, slice 12).
    # The layout in force is read now: the comparisons with the Node host replace it.
    layout = store.layout if getattr(store.layout, 'read_only', False) else records_module.LAYOUT
    provenance['design_result'] = layout.design_reference(id, _sha256(data))
    record['provenance'] = provenance
    if with_layout_key:
        # Listing only: the key of the submitted design, not of the projected points.
        record['layout_key'] = layout_key(design['xyz_mm'], design['region_indices'])
    return record


def reception_layouts(library: Any) -> dict:
    """``await receptionLayouts(queue)``: the library's completed radius and strict-area layouts under independent
    noise, then every saved coordinate evaluation under the default protocol, with their warnings (not
    deduplicated). ``library`` is a ``jobs.library.Library``.

    Node lists 64-point layouts only. Since plan 0005 slice 8 (K2) signal simulation also takes layouts of 8 to 63
    electrodes, and the listing has them where the library has them: the radius layouts searched with an
    ``electrode_count`` of 8 to 63 (the library holds such a record with that many points) among the radius and
    strict-area rows, in the library's order, and the coordinate evaluations of 8 to 63 points among the
    evaluations, whose rows end with their ``electrode_count`` as in the library's listing (a radius row has it in its
    request). The 64-point rows, their order and their warnings are Node's. A search on another head (slice 15) is
    never listed."""
    listed = library.list()
    records = [record for record in listed['records']
               if record.get('dataset_id') in ('cache', 'strict_area') and _same(record.get('status'), 'completed')
               and not js_truthy(_option(record.get('request'), 'noise_model'))
               and not js_truthy(_option(record.get('request'), 'data_prior'))
               # Plan 0005 slice 15: a search on another head was scored there; signal simulation runs on Ernie.
               and not js_truthy(_option(record.get('request'), 'head_id'))
               and not js_truthy(_option(record.get('request'), 'design_head_ids'))
               and (not js_truthy(_option(record.get('request'), 'electrode_count'))
                    or _k_search(record))]
    warnings = list(listed['warnings'])
    root, store = library.root, library.store
    table = (root, getattr(store, 'root', root))
    kept, rows = _layout_rows.get(table, {}), {}
    outcome: list = []

    def reference() -> tuple[str, Any]:
        """``_reference(root)``, read once per call: a failure fails each record that reads it, as before."""
        if not outcome:
            try:
                outcome.append((True, _reference(root)))
            except Exception as error:  # noqa: BLE001 - raised again for each record
                outcome.append((False, error))
        ok, value = outcome[0]
        if not ok:
            raise value
        return value

    for key in store.keys('design'):
        try:
            row = _layout_row(root, key, store, kept, rows, reference)
            if row is not None:
                records.append(row)
        except Exception as error:  # noqa: BLE001 - every failure is a warning in Node
            warnings.append(f'一条坐标评价记录未载入：{node_message(error)}')
    _layout_rows[table] = rows
    return {**listed, 'records': records, 'warnings': warnings}


def _layout_row(root: str, key: str, store: Any, kept: dict, rows: dict,
                reference: Callable[[], tuple[str, Any]]) -> Optional[dict]:
    """The row ``reception_layouts`` lists for the saved evaluation ``key``, or ``None``: ``design_reception_record``
    under the default protocol, kept (in ``rows``) by the full stamp of its file, taken before it is read, and the
    SHA-256 of the report it read, if any. A kept row is given again, as a copy, while the file keeps that stamp
    and the report that digest (the report is still checked); a failure is not kept."""
    try:
        info = stat(store.contained(store.path('design', key, 'cache.json')))
    except Exception:  # noqa: BLE001 - the build reads the file again and answers or raises as before
        info = None
    stamp = None if info is None else _read_stamp(info)
    entry = kept.get(key)
    if stamp is not None and entry is not None and entry[0] == stamp and (
            entry[1] is None or reference()[0] == entry[1]):
        rows[key] = entry
        return _copy(entry[2])
    digests = []

    def read() -> tuple[str, Any]:
        value = reference()
        digests.append(value[0])
        return value

    record = _design_record(root, key, store, False, False, read)
    count = len(record['layout']['xyzMm']) if record else 0
    row = None
    if record and K_MIN <= count <= 64:
        row = summary(record)
        if count < 64:  # as the library's row of such an evaluation (jobs.library._design_listing)
            row['electrode_count'] = count
    if stamp is not None:
        rows[key] = (stamp, digests[0] if digests else None, _copy(row))
    return row


def _k_search(record: dict) -> bool:
    """A radius search of 8 to 63 electrodes: its request's ``electrode_count`` is an integer of 8 to 63."""
    count = _option(record.get('request'), 'electrode_count')
    return _same(record.get('dataset_id'), 'cache') and jsjson.is_integer(count) and K_MIN <= jsjson.to_number(count) < 64


def _option(value: Any, key: str) -> Any:
    """``value?.key``."""
    if value is None or value is UNDEFINED:
        return UNDEFINED
    return _member(value, key)
