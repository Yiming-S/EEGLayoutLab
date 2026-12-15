"""The local data library (``local-data-library/1``): Node's ``webapp/server/local-data-library.mjs``, statement by
statement.

The library reads, never writes: the frozen offline experiments (``webapp/public/data/single_head_optimization.json``
and the two strict-area reports the pointers under ``results/v2`` name), the radius cache records under
``<data dir>/results/radius-search`` and the saved coordinate evaluations under
``<data dir>/results/design-evaluation`` (phase 4, slice 11), and the radius searches and coordinate evaluations of
0.x under ``results/v2/*_jobs`` of R (of ``P/share/eeglayoutlab/root`` in the installed form: ``runtime.legacy_root``,
slice 13), listed read-only as ``legacy_radius`` and ``legacy_design_evaluation`` (slice 12;
``records.legacy_store``, off under the frozen Node rules). Its
one file of its own is the service's persistent index of the rows it built (``jobs.library_index``), in the
workspace, never under the root.

Record bytes enter keys built on them (the editor's parent digest, the reception identities: plan B13), so every
record is built member by member in Node's order, with Node's labels (numbers written by
``jsjson.number_to_string``, the Chinese text verbatim) and the record named by ``provenance.record``
``{kind: 'radius-search', key}`` (phase 4, slice 11; under the frozen Node rules ``provenance.file``, the literal
``results/v2/local_app_jobs/<key>/cache.json``, B20). A radius record is ``compatible`` when the current radius
identity (code, threads, runtime) gives its key again and its forward inputs still have the recorded digests.

Known differences from Node, none of which reaches a key:

- ``list()`` sorts with V8's algorithm as Node 26 runs it (``jssort``) and Node's comparator, but the comparator
  compares texts in UTF-16 code-unit order where Node's ``localeCompare`` uses ICU collation, which depends on the
  locale. Records without ``finished_at`` (the offline experiments) can therefore come out in another order, and,
  since each answer decides which records V8 compares next, a record whose ``finished_at`` is truthy but not a
  string fails the listing exactly when Node's sort throws only where ICU orders the compared texts as code units
  do (for the author's installation, without ``LANG`` or under ``en_US``, not under ``zh_CN``, which puts Han
  before Latin), and only on Node 26: Node 22 and 24 sort 3 to 7 records differently (``jssort``).
- Memo stamps are ``st_mtime_ns`` and size where Node uses ``mtimeMs``; they never leave the process. A compatible
  radius record is not read again for the forward-input check (Node's refresh reads it each time, :171) while its
  file keeps its full stamp (``_read_stamp``, which a write, ``chmod``, ``chown`` or replacement moves, so a file
  made unreadable still drops its row with Node's warning): the check still runs on every refresh, on the
  provenance kept from the last read (``verify_inputs`` gets ``{provenance}``, all it reads). A coordinate
  evaluation that lists no row (a perturbation trial, another action) is not rebuilt while its file keeps its full
  stamp either (Node rebuilds it each time, :186).
- ``get(id)`` refreshes only what that record depends on, where Node's refreshes every record (:219): the offline
  datasets, both record listings, the code identity and the removals, as ``refresh`` does them, then the steps of
  that id and of every listed record without a row (``_refresh_for``), so each row is added where and when a full
  refresh adds it (``list()``'s stable sort keeps that order among the rows its comparator ties on, such as
  evaluations without ``finished_at`` under one label). The first ``get`` of a process, with no row yet, is thus a
  full refresh. Each other step reads and writes its own id's row and memos only, so ``get`` answers as after a
  full refresh and a later ``list()``, which refreshes every record, is unchanged, short of what a long-lived
  library alone can show: a file rewritten under its old modification time and size, whose kept row may then be
  another of its versions (as with Node's memo), and a resident record that fails and is read again between two
  full refreshes, whose row keeps its place where Node's ``get`` drops it and adds it again last (tied rows alone
  show it). An id in two datasets (never by digest, but a directory can take any name) runs the full refresh.
  ``editor_records.parents`` reads a radius record's layout from what was kept when its row was built
  (``layout_shape``) while its file keeps that full stamp.
- Warning texts carry Node's messages for Node's own errors, V8's for member reads of ``null`` and ``undefined``,
  and libuv's for system errors (``node_message``); a ``SyntaxError`` from a file that is not JSON carries Python's
  message.
- A coordinate evaluation of 8 to 63 points (plan 0005 slices 3 and 4), which Node does not load, is listed with
  ``electrode_count``, its number of points, before ``layout_key`` (``_design_listing``): its summary has no request
  and no layout to count. A 64-point evaluation is listed as Node lists it.
- A radius search at a minimum spacing other than 4 mm (``request.min_spacing_mm``, plan 0005 slice 9), which Node's
  normalizer refuses (its cache does not load there), has that ``spacing_mm`` and ``最小间距<s> mm`` at the end of its
  label; a coordinate evaluation with one has that ``spacing_mm`` (``design_reception_record``). Every other record
  keeps ``spacing_mm`` 4 (the historical ones their stored value).
- A radius search with a seed index 1 to 9 (``request.seed_index``, plan 0005 slice 12), which Node's normalizer
  refuses too, has `` · 搜索种子<n>`` at the end of its label, after the spacing part; the index lives only in its
  ``request`` (no record field), so no parent digest of before changes.
- A radius search on another head (``request.head_id``, plan 0005 slice 15), which Node's normalizer refuses too, has
  `` · 头模：<id>`` at the end of its label, after the seed part (a personal head by its id, never its name); the
  head lives only in its ``request``.
"""
from __future__ import annotations

import hashlib
import math
import re
import threading
from itertools import combinations
from typing import Any, Callable, Optional

from ..schemas import jsjson
from ..schemas.layout_key import layout_key as _key_of
from ..compat import jssort
from . import library_index, nodefs, nodepath
from . import records as records_module
from .annotations import ElectrodeAnnotations
from .design_result import _distinct
from .head_search import is_head_search, is_shared_search, uses_head_models
from .identity import UNDEFINED, IdentityError, JSTypeError, _js_string, _member, _same, js_truthy
from .radius import RadiusCache
from .reception_records import (
    _design_record, _read_stamp, _reference, _spread, design_reception_record, received, reference_digest, summary,
)
from .records import KEY, RecordStore, error_code, node_message, read_file, realpath, stat

__all__ = ['LIBRARY_SCHEMA', 'DATASETS', 'LEGACY_DATASETS', 'RETENTION', 'INPUT_WARNING', 'LibraryError', 'PathArgumentError',
           'domain_label', 'noise_model_label', 'data_prior_label', 'allocation_mode_label', 'objective_mode_label',
           'electrode_count_label', 'spacing_label', 'seed_label', 'head_label', 'validate_saved_record', 'radius_records', 'area_records', 'summary', 'Library']

LIBRARY_SCHEMA = 'local-data-library/1'
DATASETS = (
    {'id': 'design_evaluation', 'label': '已评价坐标布局', 'note': '已保存的固定64点坐标评价；保留原坐标与评价协议。'},
    {'id': 'cache', 'label': '按需计算缓存', 'note': '严格半径上限快速搜索；完整配置和科学代码身份一致时自动复用。'},
    {'id': 'strict_area', 'label': '外部曝光筛选 · 30面积布局',
     'note': '4096字典／256源、20 dB；固定 min(field,sensitivity) 分支。所有中心、电极和区域面片使用同一外部曝光筛选。'},
    {'id': 'historical_area', 'label': '历史面积实验 · 原坐标范围',
     'note': '未使用外部曝光筛选；原坐标和分数保留，不属于当前候选表面协议。'},
    {'id': 'offline_radius', 'label': '早期半径实验 · 原始记录',
     'note': '区域允许相交，不保证R个分离区域；不同搜索预算。只能按原实验口径查看，不能替代当前设计结果。'},
)
# The records of 0.x (phase 4, slice 12; design 0003, section 5), listed beside these under the service's own rules:
# opened, compared, exported and cited, never compatible and never reused.
LEGACY_DATASETS = (
    {'id': 'legacy_radius', 'label': '0.3 及更早版本的半径搜索 · 仅供查阅',
     'note': '0.3 及更早版本保存的半径搜索；按原记录查看、比较、导出与引用，不作为当前版本的计算结果复用。'},
    {'id': 'legacy_design_evaluation', 'label': '0.3 及更早版本的坐标评价 · 仅供查阅',
     'note': '0.3 及更早版本保存的坐标评价；按原记录查看、比较、导出与引用，不作为当前版本的计算结果复用。'},
)
# Each dataset of 0.x and the record kind it lists.
_LEGACY_KINDS = {'legacy_radius': 'radius', 'legacy_design_evaluation': 'design'}
RETENTION = ('Files on this computer; original experiments are read-only. No browser storage, automatic expiry or '
             'background batch computation.')
FAMILY_NAMES = {
    'bilateral_near_ear': '双侧耳后代理', 'left_ear_forehead': '左耳后＋前额', 'right_ear_forehead': '右耳后＋前额',
    'bilateral_expanded_ear': '双侧扩展耳周', 'bilateral_ear_forehead': '双耳后＋前额',
    'bilateral_ear_split_forehead': '双耳后＋双侧前额', 'bilateral_ear_forehead_orbital': '双耳后＋双侧前额＋眶周',
}
OFFLINE_RADIUS = 'webapp/public/data/single_head_optimization.json'
STRICT_AREA_POINTER = 'results/v2/current_strict_area_budget_study.json'
HISTORICAL_AREA_POINTER = 'results/v2/historical_strict_area_budget_study.json'
AREA_V3 = 'compact-eeg-area-budget-study/3-strict-merge-limited'
AREA_V4 = 'compact-eeg-area-budget-study/4-external-exposure'
INPUT_WARNING = '前向输入文件与部分缓存的原模型不符；这些历史记录仍可查看，但不能作为当前配置命中。'
PATCH_VERTICES = 52410
MIN_ADAPTIVE_REGION_ELECTRODES = 4
# What ``familyNames[key]`` finds on Object.prototype for an identifier that is not a family: its members, as a
# template literal writes them (``Function.prototype.toString`` of a built-in, ``String(Object.prototype)``).
_OBJECT_PROTOTYPE = {
    '__proto__': '[object Object]',
    **{name: f'function {name}() {{ [native code] }}' for name in (
        'constructor', '__defineGetter__', '__defineSetter__', 'hasOwnProperty', '__lookupGetter__',
        '__lookupSetter__', 'isPrototypeOf', 'propertyIsEnumerable', 'toString', 'valueOf', 'toLocaleString')},
}
_OBJECT_PROTOTYPE['constructor'] = 'function Object() { [native code] }'
_SCORES = ('field_relative', 'sensitivity_tail', 'localization_relative')
_SHA256 = re.compile('[a-f0-9]{64}')



def _layout_key(layout: Any) -> Optional[str]:
    """``layoutKey(layout)``: the key of a search layout, or ``None`` without coordinates and region indices."""
    if not isinstance(layout, dict) or not js_truthy(layout.get('xyzMm')) or not js_truthy(layout.get('regionIndices')):
        return None
    return _key_of(layout['xyzMm'], layout['regionIndices'])

class LibraryError(ValueError):
    """A library record or report Node refuses; the message is Node's, verbatim."""


# --- JavaScript values ------------------------------------------------------------------------------------------

def _design_listing(record: dict) -> dict:
    """The listing row of a coordinate evaluation (``design_reception_record`` with its layout key): its summary, with
    ``electrode_count`` before ``layout_key`` for 8 to 63 points, so the interface's library, filters and searches
    count its electrodes (plan 0005 slice 4; Python only, as Node refuses such a record). 64 points keep Node's row."""
    listed = summary(record)
    count = len(record['layout']['xyzMm'])
    if count >= 64:
        return listed
    key = listed.pop('layout_key', UNDEFINED)
    listed['electrode_count'] = count
    if key is not UNDEFINED:
        listed['layout_key'] = key
    return listed


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _inputs_of(cache: dict) -> dict:
    """What ``verify_inputs`` reads of a radius record (``read_cache``'s value): ``{provenance}``."""
    provenance = _member(cache['result'], 'provenance')
    return {} if provenance is UNDEFINED else {'provenance': provenance}


def _layout_shape(layout: Any) -> tuple:
    """What ``editor_records.parents`` reads of a record's layout: whether ``layout?.regionPatchVertexIndices`` is
    truthy, and ``layout?.xyzMm?.length``."""
    return js_truthy(_opt(layout, 'regionPatchVertexIndices')), _length(_opt(layout, 'xyzMm'))


def _id_for(dataset: str, id: str) -> str:
    """``idFor(dataset, id)``: SHA-256 of the plain string ``<dataset>:<id>``, encoded as ``hash.update`` encodes
    a string (UTF-8, a lone surrogate as U+FFFD)."""
    text = f'{dataset}:{id}'.encode('utf-16-le', errors='surrogatepass').decode('utf-16-le', errors='replace')
    return _sha256(text.encode('utf-8'))


def _opt(value: Any, key: str) -> Any:
    """``value?.key``."""
    return UNDEFINED if value is None or value is UNDEFINED else _member(value, key)


def _nullish(value: Any) -> bool:
    return value is None or value is UNDEFINED


def _finite(value: Any) -> bool:
    return jsjson.is_number(value) and math.isfinite(jsjson.to_number(value))


def _units(text: str) -> bytes:
    """A sort key in UTF-16 code-unit order."""
    return text.encode('utf-16-be', errors='surrogatepass')


def _slice_units(text: str, start: int) -> str:
    """``text.slice(start)`` in UTF-16 code units."""
    data = text.encode('utf-16-le', errors='surrogatepass')[2 * start:]
    return data.decode('utf-16-le', errors='surrogatepass')


def _length(value: Any) -> Any:
    """``value.length`` of a parsed JSON value (an object's ``length`` member)."""
    if isinstance(value, list):
        return len(value)
    if isinstance(value, str):
        return len(_units(value)) // 2
    return _opt(value, 'length') if isinstance(value, dict) else UNDEFINED


def _method(value: Any, expression: str, method: str) -> list:
    """The array whose ``method`` Node calls; V8's ``TypeError`` for anything else."""
    if _nullish(value):
        raise JSTypeError(f"Cannot read properties of {'null' if value is None else 'undefined'} (reading '{method}')")
    if not isinstance(value, list):
        raise JSTypeError(f'{expression}.{method} is not a function')
    return value


def _find(items: Any, expression: str, test: Callable[[Any], bool]) -> Any:
    """``items.find(test)``."""
    for item in _method(items, expression, 'find'):
        if test(item):
            return item
    return UNDEFINED


def _defined(record: dict) -> dict:
    """The members ``JSON.stringify`` writes: ``undefined`` ones are left out."""
    return {key: value for key, value in record.items() if value is not UNDEFINED}


def _number_in(value: Any, allowed: tuple) -> bool:
    """``allowed.includes(value)`` for numbers (``true`` is not 1)."""
    return jsjson.is_number(value) and jsjson.to_number(value) in allowed


def _joined(point: list) -> str:
    return ','.join(jsjson.number_to_string(jsjson.to_number(v)) for v in point)


class PathArgumentError(TypeError):
    """``path.resolve`` of a value that is not a string: Node's ``ERR_INVALID_ARG_TYPE``."""

    code = 'ERR_INVALID_ARG_TYPE'


def _path_argument(value: Any, index: int) -> str:
    """``path.resolve``'s check of its argument ``paths[index]``."""
    if not isinstance(value, str):
        raise PathArgumentError(f'The "paths[{index}]" argument must be of type string. Received {received(value)}')
    return value


def _index(value: Any, index: int) -> Any:
    """``value[index]`` of a parsed JSON value: a string gives its code unit there."""
    if isinstance(value, list):
        return value[index] if index < len(value) else UNDEFINED
    if isinstance(value, str):
        data = value.encode('utf-16-le', errors='surrogatepass')[2 * index:2 * index + 2]
        return data.decode('utf-16-le', errors='surrogatepass') if data else UNDEFINED
    return _member(value, str(index))


def _family_name(family_id: Any) -> Any:
    """``familyNames[familyId]``: the object literal's own names, then what Object.prototype holds."""
    key = _js_string(family_id)
    name = FAMILY_NAMES.get(key)
    return name if name is not None else _OBJECT_PROTOTYPE.get(key)


def _compare_units(x: str, y: str) -> int:
    """``x.localeCompare(y)`` by UTF-16 code units."""
    x_units, y_units = _units(x), _units(y)
    return (x_units > y_units) - (x_units < y_units)


def _newest_first(a: dict, b: dict) -> int:
    """``(a, b) => (b.finished_at || '').localeCompare(a.finished_at || '') || a.label.localeCompare(b.label)``:
    V8's ``TypeError`` when ``b.finished_at`` is truthy but not a string, or ``a.label`` is not a string."""
    mine, theirs = _member(b, 'finished_at'), _member(a, 'finished_at')
    mine = mine if js_truthy(mine) else ''
    if not isinstance(mine, str):
        raise JSTypeError('(b.finished_at || "").localeCompare is not a function')
    order = _compare_units(mine, _js_string(theirs) if js_truthy(theirs) else '')
    if order:
        return order
    label = _member(a, 'label')
    if _nullish(label):
        raise JSTypeError(f"Cannot read properties of {'null' if label is None else 'undefined'} "
                          "(reading 'localeCompare')")
    if not isinstance(label, str):
        raise JSTypeError('a.label.localeCompare is not a function')
    return _compare_units(label, _js_string(_member(b, 'label')))


def domain_label(mode: Any) -> str:
    """``domainLabel(mode)``: whole head, the low-hair proxy, or a named anatomical combination."""
    if isinstance(mode, (str, list)):
        return '全头' if 'whole' in mode else '低毛发代理' if 'low_hair' in mode else '指定解剖组合'
    if _nullish(mode):
        raise JSTypeError(f"Cannot read properties of {'null' if mode is None else 'undefined'} (reading 'includes')")
    raise JSTypeError('mode.includes is not a function')


def noise_model_label(value: dict) -> str:
    """``noiseModelLabel(value)`` (scientific-options.mjs) of a canonical noise model; a plugin's (plan 0006, slice 6)
    by its name and its options, localization-only, never as independent noise (a record labels it from its stored
    declaration instead, ``webapp/lib/extension-records.ts``)."""
    kind = value.get('kind')
    if kind == 'spatial':
        return f"空间相关噪声 ρ=0.5，L={_js_string(value['length_mm'])} mm"
    if kind == 'brain_background':
        return '脑背景活动噪声（仅定位，50%）'
    if kind == 'plugin':
        options = value.get('options') if isinstance(value.get('options'), dict) else {}
        given = ', '.join(f'{name}={_js_string(item)}' for name, item in options.items())
        return f"{_js_string(value.get('id'))}（插件；{given + '；' if given else ''}仅定位）"
    return '独立噪声（默认）'


def data_prior_label(value: dict) -> str:
    """``dataPriorLabel(value)`` (scientific-options.mjs) of a canonical data prior."""
    rho = value['rho']
    noise = f"ρ={_js_string(rho)}，L={_js_string(value['length_mm'])} mm" if js_truthy(rho) else '独立'
    return f'数据先验（噪声{noise}）'


def allocation_mode_label(value: Any) -> str:
    """``allocationModeLabel(value)`` (scientific-options.mjs)."""
    return '跨区自适应配额' if _same(value, 'adaptive') else ''


def objective_mode_label(value: Any) -> str:
    """``objectiveModeLabel(value)`` (scientific-options.mjs)."""
    if _same(value, 'field'):
        return '重建保留率优先'
    return '子空间信息复合目标' if _same(value, 'composite') else ''


def electrode_count_label(value: Any) -> str:
    """``electrodeCountLabel(value)`` (scientific-options.mjs)."""
    return f'{_js_string(value)}导' if jsjson.is_number(value) and not _same(value, 64) else ''


def spacing_label(value: Any) -> str:
    """Plan 0005 slice 9: ``最小间距10 mm`` for a non-default minimum spacing, ``''`` for none or the 4 mm default."""
    return f'最小间距{_js_string(value)} mm' if jsjson.is_number(value) and not _same(value, 4) else ''


def seed_label(value: Any) -> str:
    """Plan 0005 slice 12: ``搜索种子2`` for a seed index 1 to 9, ``''`` for none or index 0."""
    return f'搜索种子{_js_string(value)}' if jsjson.is_integer(value) and 1 <= jsjson.to_number(value) <= 9 else ''


def head_label(value: Any) -> str:
    """Plan 0005 slice 15: ``头模：ixi002`` for a radius search on another head (the interface's title part, as
    evaluations on a head are labelled), ``''`` for none (the Ernie template head)."""
    return f'头模：{value}' if isinstance(value, str) and value else ''


# --- Records ----------------------------------------------------------------------------------------------------

def _xyz(value: Any, expected_len: int = 64) -> bool:
    return (isinstance(value, list) and len(value) == expected_len
            and all(isinstance(p, list) and len(p) == 3 and all(_finite(v) for v in p) for p in value))


def validate_saved_record(record: Any) -> Any:
    """``validateSavedRecord(record)``: distinct points, valid regional counts, a consistent minimum retention,
    and valid region patches. Returns the record; raises ``LibraryError`` with Node's message."""
    if not js_truthy(record) or _member(record, 'status') not in ('completed', 'no_layout'):
        raise LibraryError('无效记录状态')
    if record['status'] == 'no_layout':
        if not _nullish(_member(record, 'layout')) or not _nullish(_member(record, 'metrics')):
            raise LibraryError('缺失布局带有分数')
        return record
    layout, r, m = _member(record, 'layout'), _member(record, 'region_count'), _member(record, 'metrics')
    req = _member(record, 'request')
    adaptive = _same(_opt(req, 'allocation_mode'), 'adaptive')
    raw_ec = _opt(req, 'electrode_count')
    expected_count = 64 if raw_ec in (None, UNDEFINED) else int(jsjson.to_number(raw_ec))
    if (not _number_in(r, (1, 2, 3, 4, 6)) or not _xyz(_opt(layout, 'xyzMm'), expected_count)
            or not _xyz(_opt(layout, 'referenceXyzMm'), 64)
            or len({_joined(p) for p in layout['xyzMm']}) != expected_count
            or not isinstance(_member(layout, 'regionIndices'), list) or len(layout['regionIndices']) != expected_count
            or any(not jsjson.is_integer(n) or n < 0 or n >= r for n in layout['regionIndices'])
            or (any(sum(1 for i in layout['regionIndices'] if i == n) < MIN_ADAPTIVE_REGION_ELECTRODES
                    for n in range(int(r)))
                if adaptive
                else any(sum(1 for i in layout['regionIndices'] if i == n)
                         != expected_count // int(r) + int(n < expected_count % int(r))
                         for n in range(int(r))))):
        raise LibraryError('记录坐标与区域标签无效')
    scores = [_opt(m, key) for key in _SCORES]
    if not js_truthy(m) or any(v is not None and not _finite(v) for v in scores):
        raise LibraryError('无效保留率')
    g = None if any(v is None for v in scores) else min(scores)
    conditional = _member(m, 'conditional_global')
    if (conditional is not None if g is None
            else not (_finite(conditional) and not abs(g - conditional) > 1e-9)):
        raise LibraryError('保留率最小值不一致')
    if (_same(_member(record, 'dataset_id'), 'strict_area')
            and not _same(_opt(_member(record, 'geometry'), 'union_connected_component_count'), r)):
        raise LibraryError('面积实验连通数不符')
    patches = _member(layout, 'regionPatchVertexIndices')
    if js_truthy(patches):
        areas = _member(layout, 'regionAreasCm2')
        if (not _same(_length(patches), r) or not _same(_length(areas), r)
                or any(not _finite(a) or a <= 0 for a in _method(areas, 'layout.regionAreasCm2', 'some'))
                or any(not isinstance(ids, list) or not ids or not _distinct(ids)
                       or any(not jsjson.is_integer(i) or i < 0 or i >= PATCH_VERTICES for i in ids)
                       for ids in _method(patches, 'layout.regionPatchVertexIndices', 'some'))):
            raise LibraryError('保存的区域面片或面积无效')
    if (_same(_opt(_member(record, 'provenance'), 'surface_status'), 'external_exposure_screened')
            and not js_truthy(_member(layout, 'regionPatchVertexIndices'))):
        raise LibraryError('新版面积记录缺少原生区域面片')
    return record


def radius_records(data: Any, provenance: dict) -> list[dict]:
    """``radiusRecords(data, provenance)``: the early radius experiments, one record per condition and objective, at
    20 dB, read-only (``compatible`` is false)."""
    if (not _same(_member(data, 'schema'), 'single-head-app/1')
            or not _same(_opt(_member(data, 'scope'), 'head_count'), 1)
            or not _same(_opt(_member(data, 'scope'), 'physical_electrode_count'), 64)):
        raise LibraryError('半径实验格式错误')
    baseline = _find(_member(_member(data, 'baseline'), 'conditions'), 'data.baseline.conditions',
                     lambda row: _same(_member(row, 'snr_db'), 20))
    rows = []
    for c in _method(_member(data, 'conditions'), 'data.conditions', 'flatMap'):
        for v in _method(_member(c, 'variants'), 'c.variants', 'map'):
            m = _find(_member(v, 'conditions'), 'v.conditions', lambda row: _same(_member(row, 'snr_db'), 20))
            id = _id_for('offline_radius', f"{_js_string(_member(c, 'id'))}:{_js_string(_member(v, 'id'))}")
            region_count = _js_string(_member(c, 'R'))
            family = _family_name(_member(c, 'family_id'))
            family = family if family is not None else domain_label(_member(c, 'mode'))
            radius = _js_string(_member(c, 'radius_mm'))
            spacing = _js_string(_member(c, 'spacing_mm'))
            objective = '场重建优化' if _same(_member(v, 'objective'), 'field_20db') else '场与敏感度优化'
            label = f'{region_count}区 · {family} · 半径≤{radius} mm · 点距{spacing} mm · {objective}'
            record = {'id': id, 'dataset_id': 'offline_radius', 'label': label, 'region_count': _member(c, 'R'),
                      'mode': _member(c, 'mode'), 'radius_cap_mm': _member(c, 'radius_mm'),
                      'spacing_mm': _member(c, 'spacing_mm'), 'status': 'completed', 'compatible': False,
                      'request': None, 'geometry': None}
            record['layout'] = _defined({'id': _member(v, 'id'), 'xyzMm': _member(v, 'xyz_mm'),
                                         'regionIndices': _member(v, 'region_indices'),
                                         'referenceXyzMm': _member(_member(data, 'baseline'), 'xyz_mm')})
            metrics = _spread(m)
            metrics['reference_field_absolute'] = _member(baseline, 'field_absolute')
            metrics['reference_median_mm'] = _member(baseline, 'median_mm')
            record['metrics'] = _defined(metrics)
            record['provenance'] = _defined({**provenance, 'original': _member(data, 'provenance'),
                                             'condition_id': _member(c, 'id'), 'objective': _member(v, 'objective'),
                                             'snr_db': 20, 'overlapping_regions_allowed': True,
                                             'formal_population_ar': False})
            rows.append(validate_saved_record(_defined(record)))
    return rows


def _source_model(localization: Any) -> bool:
    """The frozen source model of a strict-area score: 4096 dictionary and 256 generating sources."""
    return (_same(_member(localization, 'dictionary_source_count'), 4096)
            and _same(_member(localization, 'generation_source_count'), 256))


def area_records(data: Any, provenance: dict, historical: bool = False) -> list[dict]:
    """``areaRecords(data, provenance, {historical})``: the 30 strict-area layouts of an area-budget report (the
    frozen ``min_field_sensitivity20`` finalist of each condition, or a ``no_layout`` record), read-only.

    ``final.xyz_mm`` is in region order and ``evaluation.xyz_mm`` in bank-index order; the record never mixes them.
    """
    schema_version = _member(data, 'schema_version')
    exterior = _same(schema_version, AREA_V4)
    config = _member(data, 'config')
    if ((not exterior and not _same(schema_version, AREA_V3))
            or not _same(_opt(config, 'physical_electrode_count'), 64) or not _same(_opt(config, 'spacing_mm'), 4)
            or not _same(_opt(_opt(config, 'evaluation'), 'snr_db'), 20)
            or not _same(_opt(config, 'require_disconnected_regions'), True)
            or not _same(_member(data, 'formal_population_ar'), False)
            or not _same(_length(_opt(data, 'conditions')), 30)):
        raise LibraryError('严格面积报告协议与本导入器不符')
    baseline = _member(data, 'baseline')
    identity = _member(data, 'identity')
    if exterior and not _SHA256.fullmatch(_js_string(_opt(identity, 'surface_admissibility_sha256'))):
        raise LibraryError('缺少外部表面筛选身份')
    rows = []
    for entry in _method(_member(data, 'conditions'), 'data.conditions', 'map'):
        c = _member(entry, 'condition')
        f = _find(_member(entry, 'finalists'), 'entry.finalists',
                  lambda v: _same(_member(v, 'objective'), 'min_field_sensitivity20'))
        condition_id = (f"{_js_string(_member(data, 'run_id'))}:{_js_string(_member(provenance, 'sha256'))}:"
                        f"{_js_string(_member(c, 'id'))}" if exterior else _js_string(_member(c, 'id')))
        id = _id_for('strict_area', condition_id)
        label = (f"{_js_string(_member(c, 'region_count'))}区 · {domain_label(_member(c, 'domain'))} · "
                 f"总面积≤{_js_string(_member(c, 'area_cap_cm2'))} cm²")
        sha = _opt(identity, 'surface_admissibility_sha256')
        version = _opt(identity, 'surface_admissibility_version')
        base = {
            'id': id, 'dataset_id': 'historical_area' if historical else 'strict_area', 'label': label,
            'region_count': _member(c, 'region_count'), 'mode': _member(c, 'domain'),
            'area_cap_cm2': _member(c, 'area_cap_cm2'), 'spacing_mm': 4, 'compatible': False, 'request': None,
            'provenance': _defined({
                **provenance, 'run_id': _member(data, 'run_id'), 'batch_id': _member(data, 'batch_id'),
                'condition_id': _member(c, 'id'),
                'surface_admissibility_sha256': None if _nullish(sha) else sha,
                'surface_admissibility_version': 'legacy_coordinate_roi' if _nullish(version) else version,
                'surface_status': 'external_exposure_screened' if exterior else 'historical_unqualified',
                'objective': _opt(f, 'objective'), 'snr_db': 20, 'dictionary_sources': 4096,
                'generation_sources': 256, 'formal_population_ar': False, 'reevaluation_512_sources': False,
            }),
        }
        if _nullish(f):
            if _same(_member(entry, 'status'), 'completed_best_found'):
                raise LibraryError('缺少冻结主分支')
            rows.append(validate_saved_record(_defined({**base, 'status': 'no_layout', 'layout': None,
                                                        'metrics': None, 'geometry': None})))
            continue
        e = _member(f, 'evaluation')
        field = _find(_member(_member(e, 'field_metrics'), 'conditions'), 'e.field_metrics.conditions',
                      lambda row: _same(_member(row, 'nominal_reference_snr_db'), 20))
        if (not js_truthy(field) or not _source_model(_member(e, 'localization'))
                or not _source_model(_member(baseline, 'localization'))):
            raise LibraryError('严格面积原始评分的源模型不符')
        final = _member(f, 'final')
        record = {**base, 'status': 'completed', 'compatible': False, 'request': None,
                  'geometry': _member(final, 'geometry')}
        layout = {'id': _member(e, 'id'), 'xyzMm': _member(final, 'xyz_mm'),
                  'regionIndices': _member(final, 'region_indices'),
                  'referenceXyzMm': _member(baseline, 'reference_xyz_mm')}
        if exterior:
            layout['regionPatchVertexIndices'] = _member(final, 'surface_patch_vertex_indices')
            layout['regionAreasCm2'] = _member(_member(final, 'geometry'), 'region_areas_cm2')
        record['layout'] = _defined(layout)
        first = _index(_member(_member(baseline, 'field_metrics'), 'conditions'), 0)
        record['metrics'] = _defined({
            'field_relative': _member(e, 'field20'),
            'field_absolute': _member(field, 'candidate_field_explained_energy'),
            'reference_field_absolute': _member(first, 'candidate_field_explained_energy'),
            'sensitivity_tail': _member(e, 'sensitivity_tail'),
            'localization_relative': _member(e, 'localization_relative20'),
            'conditional_global': _member(e, 'conditional_global20'),
            'median_mm': _member(_member(e, 'localization'), 'median_error_mm'),
            'p90_mm': _member(_member(e, 'localization'), 'p90_error_mm'),
            'reference_median_mm': _member(_member(baseline, 'localization'), 'median_error_mm'),
        })
        rows.append(validate_saved_record(_defined(record)))
    return rows


# --- The library ------------------------------------------------------------------------------------------------

class Library:
    """``LocalDataLibrary`` of one root: ``list()`` and ``get(id)`` return values whose ``jsjson.stringify`` is
    Node's text, and ``annotations`` reads the electrode-name annotations (``ElectrodeAnnotations.local``).

    ``config`` is the ``RuntimeConfig``: its ``python`` (Node's ``computePython``) identifies the radius runtime.
    ``radius`` replaces the radius cache reader (Node's queue), for tests that fix its identity. ``index`` is the
    path of the persistent index (``jobs.library_index``, the service's ``W/.eeglayoutlab/library-index.json``): the
    first refresh of the process takes the row of each radius record and coordinate evaluation whose file keeps the
    stamp it was kept at instead of reading and checking the file, and every refresh that built or dropped a row
    writes it again. The library is safe to call from several threads; calls run one at a time, as Node's single
    thread runs them.
    """

    def __init__(self, root: str, config: Any, workspace_annotations_dir: Optional[str] = None, *,
                 radius: Optional[RadiusCache] = None, index: Optional[str] = None):
        self.root = nodepath.resolve(root)
        # Plan 0005 slice 15: the native interpreter identifies a search on another head; without a personal-head
        # directory, a search on a personal head is not compatible here.
        self.radius = radius if radius is not None else RadiusCache(
            self.root, config.python, native_python=getattr(config, 'native_python', None))
        self.store: RecordStore = self.radius.store
        self.records: dict[str, dict] = {}
        self.loaded: dict[str, Any] = {}
        self.warnings: list[str] = []
        self.annotations = ElectrodeAnnotations.local(workspace_annotations_dir, self.root)
        self._lock = threading.RLock()
        # Layout keys of resident full records, by id: (the layout they were computed from, the key).
        self._layout_keys: dict[str, tuple] = {}
        # What ``verify_inputs`` reads of each resident radius record, by id: (its file's ``_read_stamp``,
        # ``{provenance}``).
        self._inputs: dict[str, tuple] = {}
        # Coordinate evaluations listed without a row (perturbation trials, other actions), by id: their file's
        # ``_read_stamp``.
        self._no_rows: dict[str, tuple] = {}
        # What ``editor_records.parents`` reads of each resident radius record's layout, by id: (the ``_read_stamp``
        # of the file its row was built from, ``_layout_shape``).
        self._layouts: dict[str, tuple] = {}
        # The ids of each loaded offline dataset (``_refresh_for`` looks for an id in two datasets).
        self._offline_ids: dict[str, frozenset] = {}
        # Each record of 0.x read or taken from the index, by (dataset, key): (its file's ``_read_stamp``, whether it
        # has a row, the SHA-256 of the reference report its row read or None).
        self._legacy: dict[tuple[str, str], tuple] = {}
        # The persistent index: its path, what it is kept by (``library_index.context``, once it was read), its
        # entries not yet taken (until the first full refresh), and whether a row was built or dropped since it was
        # written.
        self.index = index
        self._index_context: Optional[dict] = None
        self._persisted: Optional[dict[str, dict[str, dict]]] = None
        self._index_dirty = False
        # The ``_read_stamp`` each resident row (or coordinate evaluation listed without one) was built or taken at, by
        # key (``coordinates:<key>`` for an evaluation, with the reference report's SHA-256 its row read, or None):
        # the index keeps the row at that stamp, which a file that moved since no longer has.
        self._built: dict[str, Any] = {}
        # ``reception_records.reference_digest`` of this refresh, once an index entry needs it.
        self._reference_now: Any = UNDEFINED

    # Node: offline(datasetId, file, convert, digest)
    def _offline(self, dataset_id: str, file: str, convert: Callable[[Any, dict], list], digest: Any = None,
                 base: Optional[str] = None) -> None:
        """``base`` is the directory ``file`` is under when that is not the root (the base package's installed
        directory, the package's resources): the record's ``provenance.file`` is the path below it, the same wherever
        the package is."""
        info = stat(file)
        fingerprint = (info.st_mtime_ns, info.st_size, digest or '')
        if self.loaded.get(dataset_id) == fingerprint:
            return
        data = read_file(file)
        sha256 = _sha256(data)
        if digest and sha256 != digest:
            raise LibraryError('报告SHA256校验失败')
        rows = convert(jsjson.parse(nodefs.decode(data)),
                       {'file': _slice_units(file, len(_units(base if base is not None else self.root)) // 2 + 1),
                        'sha256': sha256})
        for id, row in list(self.records.items()):
            if row.get('dataset_id') == dataset_id:
                del self.records[id]
        for row in rows:
            self.records[row['id']] = row
        self.loaded[dataset_id] = fingerprint
        self._offline_ids[dataset_id] = frozenset(row['id'] for row in rows)

    def refresh(self) -> None:
        """``await refresh()``: reloads what changed and recomputes every radius record's ``compatible``."""
        self.warnings = []
        self._open_index()
        self._refresh_offline()
        directory = self.store.directory('radius')
        keys = self.store.keys('radius')
        # Only summary metadata remains resident for the cache; full arrays load on demand.
        self._forget('cache', set(keys))
        code = self.radius.get_identity()
        fixed = self.radius.get_inputs()  # here: a root without them fails the listing, not each record
        for key in keys:
            self._refresh_radius(directory, key, code, fixed)
        coordinate_directory = self.store.directory('design')
        coordinate_keys = self.store.keys('design')
        self._forget('design_evaluation', set(coordinate_keys))
        for key in coordinate_keys:
            self._refresh_coordinates(coordinate_directory, key)
        self._refresh_legacy(set(keys) | set(coordinate_keys))
        self._close_index(full=True)

    def _refresh_for(self, id: str) -> None:
        """``refresh()`` as far as ``get(id)`` reads it and as far as the order of ``records`` goes: the offline
        datasets, both listings, the code identity and the removals as ``refresh`` does them, raising what it raises
        (the coordinate listing comes before the radius steps, which never raise), then, in listing order, the steps
        of ``id`` and of every listed key without a row (a new record, one that failed, one listed without a row).
        Those are the steps that add rows, so rows are added at the refresh and in the order a full refresh adds
        them (a row added at a later one would come after rows added with it); a step that keeps a row leaves it in
        its place. ``warnings`` then holds this refresh's only; ``list()`` refreshes in full before it reads them.

        A step reads and writes only its own id's row and memos, so the other steps can wait for the next refresh.
        That holds while no id is in two datasets: an offline dataset that reloads replaces the row of each of its
        ids, a radius step reads whatever row its key has and a coordinate step keeps any row of its key. Ids are
        SHA-256 digests of different texts, but a record directory can take any name, so with an id in two
        datasets every step runs, as in ``refresh``."""
        self.warnings = []
        self._open_index()
        self._refresh_offline()
        directory = self.store.directory('radius')
        keys = self.store.keys('radius')
        known = set(keys)
        self._forget('cache', known)
        code = self.radius.get_identity()
        fixed = self.radius.get_inputs()
        coordinate_directory = self.store.directory('design')
        coordinate_keys = self.store.keys('design')
        coordinates = set(coordinate_keys)
        shared = not known.isdisjoint(coordinates) or any(
            not ids.isdisjoint(known) or not ids.isdisjoint(coordinates) for ids in self._offline_ids.values())
        for key in keys if shared else [key for key in keys if key == id or key not in self.records]:
            self._refresh_radius(directory, key, code, fixed)
        self._forget('design_evaluation', coordinates)
        for key in coordinate_keys if shared else [key for key in coordinate_keys
                                                   if key == id or key not in self.records]:
            self._refresh_coordinates(coordinate_directory, key)
        self._refresh_legacy(known | coordinates, id)
        self._close_index(full=False)

    def _refresh_offline(self) -> None:
        """The offline datasets, each reloaded when its file or digest changed; a failure drops the dataset's rows
        with Node's warning."""
        for dataset in ('offline_radius', 'historical_area', 'strict_area'):
            try:
                if dataset == 'offline_radius':
                    # A resource of the package (phase 4, slice 13); its rows still name it by the checkout's path,
                    # the path below the resources' base (step 4: not below the root, which in a checkout gave
                    # ``src/eeglayoutlab/resources/...``).
                    from . import data_packages
                    where = data_packages.locations(self.root)
                    self._offline(dataset, where.path(OFFLINE_RADIUS), radius_records,
                                  base=where.base_of(OFFLINE_RADIUS))
                else:
                    pointer_path = HISTORICAL_AREA_POINTER if dataset == 'historical_area' else STRICT_AREA_POINTER
                    # The pointer and the report it names are files of the base package: under the root, or in
                    # the package's installed directory.
                    from . import data_packages
                    where = data_packages.locations(self.root)
                    pointer = jsjson.parse(nodefs.decode(read_file(where.path(pointer_path))))
                    report = _path_argument(_member(pointer, 'report'), 1)
                    file = realpath(nodepath.resolve(where.base_of(report), report))
                    if (not file.startswith(nodepath.join(where.base_of(report), 'results/v2/campaigns') + '/')
                            or not _SHA256.fullmatch(_js_string(_member(pointer, 'sha256')))):
                        raise LibraryError('报告路径或身份无效')
                    historical = dataset == 'historical_area'
                    self._offline(dataset, file, lambda data, source: area_records(data, source, historical),
                                  pointer['sha256'], base=realpath(where.base_of(report)))
            except Exception as error:  # noqa: BLE001 - every failure is a warning in Node
                for id, row in list(self.records.items()):
                    if row.get('dataset_id') == dataset:
                        del self.records[id]
                self.loaded.pop(dataset, None)
                self._offline_ids.pop(dataset, None)
                label = next(d['label'] for d in DATASETS if d['id'] == dataset)
                self.warnings.append(f"{label}：{'数据未提供' if error_code(error) == 'ENOENT' else node_message(error)}")

    @staticmethod
    def _datasets() -> tuple:
        """The datasets a listing counts: those of 0.x too, unless the layout in force keeps its records in the
        trees of 0.x itself (the frozen Node rules), whose answers have none."""
        return DATASETS if records_module.LAYOUT.in_root else DATASETS + LEGACY_DATASETS

    def _refresh_legacy(self, current: set, target: Optional[str] = None) -> None:
        """The records of 0.x (phase 4, slice 12; ``records.legacy_store``): a row of ``legacy_radius`` for each
        radius search and of ``legacy_design_evaluation`` for each coordinate evaluation that today's readers accept,
        built again when its file's stamp moved, never ``compatible`` and never a cache hit. A key that is also a
        record of the data directory (``current``) is listed as that record alone; a record that fails is left out
        with a warning. With ``target`` (``get``'s refresh) the trees are listed and their removals made, and only
        ``target`` and the keys not read yet (new, or failed) are read: the others wait for the next full refresh, as
        the data directory's do."""
        legacy = records_module.legacy_store(self.root)
        for dataset, kind in _LEGACY_KINDS.items():
            try:
                keys = [] if legacy is None else [key for key in legacy.keys(kind) if key not in current]
            except Exception as error:  # noqa: BLE001 - an unreadable tree is a warning, as an offline dataset's
                keys = []
                label = next(d['label'] for d in LEGACY_DATASETS if d['id'] == dataset)
                self.warnings.append(f'{label}：{node_message(error)}')
            listed = set(keys)
            for id, row in list(self.records.items()):
                if row.get('dataset_id') == dataset and id not in listed:
                    del self.records[id]
            for name in [name for name in self._legacy if name[0] == dataset and name[1] not in listed]:
                del self._legacy[name]
                self._index_dirty = True
            for key in keys:
                if target is None or key == target or (dataset, key) not in self._legacy:
                    self._refresh_legacy_record(legacy, dataset, kind, key)

    def _refresh_legacy_record(self, legacy: RecordStore, dataset: str, kind: str, key: str) -> None:
        """One record of 0.x: its row, built again when its file's full stamp moved."""
        try:
            stamp = _read_stamp(stat(legacy.contained(legacy.path(kind, key, 'cache.json'))))
            kept = self._legacy.get((dataset, key))
            if kept is not None and kept[0] == stamp and kept[1] == (self.records.get(key, {}).get('dataset_id')
                                                                     == dataset):
                return
            if self._take_legacy(dataset, key, stamp):
                return
            listed: Optional[dict] = None
            read: list[str] = []

            def reference() -> tuple[str, Any]:
                value = _reference(self.root)
                read.append(value[0])
                return value
            if kind == 'radius':
                cache = self.radius.read_cache(key, store=legacy)
                if not cache:
                    raise LibraryError('缓存完整性校验未通过')
                row = self.cache_record(cache, False, legacy)
                listed = summary(row)
                key_of_layout = _layout_key(row.get('layout'))
                if key_of_layout:
                    listed['layout_key'] = key_of_layout
            else:
                record = _design_record(self.root, key, legacy, True, True, reference)
                if record:
                    record['dataset_id'] = dataset
                    listed = _design_listing(record)
            if listed is None:
                if self.records.get(key, {}).get('dataset_id') == dataset:
                    del self.records[key]
            else:
                self.records[key] = listed
            self._legacy[(dataset, key)] = (stamp, listed is not None, read[-1] if read else None)
            self._index_dirty = True
        except Exception as error:  # noqa: BLE001
            if self.records.get(key, {}).get('dataset_id') == dataset:
                del self.records[key]
            if self._legacy.pop((dataset, key), None) is not None:
                self._index_dirty = True
            if error_code(error) != 'ENOENT':
                self.warnings.append(f'一条 0.3 及更早版本的记录未载入：{node_message(error)}')

    def _forget(self, dataset_id: str, known: set) -> None:
        """Drops the rows of ``dataset_id`` (``cache`` or ``design_evaluation``) whose key is no longer listed, and
        their memos."""
        for id, row in list(self.records.items()):
            if row.get('dataset_id') == dataset_id and id not in known:
                del self.records[id]
        for memo in (self._inputs, self._layouts) if dataset_id == 'cache' else (self._no_rows,):
            for id in [id for id in memo if id not in known]:
                del memo[id]
        prefix = '' if dataset_id == 'cache' else 'coordinates:'
        for name in [name for name in self._built if (name.startswith('coordinates:') == bool(prefix))
                     and name[len(prefix):] not in known]:
            del self._built[name]
            self._index_dirty = True

    def _refresh_radius(self, directory: str, key: str, code: dict, fixed: dict) -> None:
        """One radius record: its row, rebuilt when its file changed, and its ``compatible``."""
        path = nodepath.join(directory, key, 'cache.json')
        try:
            info = stat(path)
            stamp = (info.st_mtime_ns, info.st_size)
            row = self.records.get(key)
            if (self.loaded.get(key) != stamp or row is None) and not self._take_radius(key, info):
                cache = self.radius.read_cache(key)
                if not cache:
                    raise LibraryError('缓存完整性校验未通过')
                row = self.cache_record(cache, False)
                keyed = summary(row)
                key_of_layout = _layout_key(row.get('layout'))
                if key_of_layout:
                    keyed['layout_key'] = key_of_layout
                self.records[key] = keyed
                self.loaded[key] = stamp
                self._inputs[key] = (_read_stamp(info), _inputs_of(cache))
                self._layouts[key] = (_read_stamp(info), _layout_shape(row.get('layout')))
                self._built[key] = _read_stamp(info)
                self._index_dirty = True
            row = self.records[key]
            # The radius cache owns the key formula (code identity, threads and the runtime, on macOS too since batch 3).
            request = _member(row, 'request')
            try:
                row['compatible'] = _same(self.radius.identity_for(request, code, fixed)[1], key)
            except IdentityError:
                # Plan 0005 slice 15: a search on a head this service cannot identify (a personal head of
                # another workspace, a deleted head or table) stays listed, not compatible, without a warning.
                if not uses_head_models(request):
                    raise
                row['compatible'] = False
            if row['compatible']:
                # Node reads the record again for the input check (:171); only a file whose full stamp moved is.
                inputs = self._inputs.get(key)
                if inputs is None or inputs[0] != _read_stamp(info):
                    cache = self.radius.read_cache(key)
                    inputs = (_read_stamp(info), _inputs_of(cache)) if cache else None
                    if inputs is None:
                        self._inputs.pop(key, None)
                    else:
                        self._inputs[key] = inputs
                    self._index_dirty = True
                try:
                    self.radius.verify_inputs(_member(cache, 'result') if inputs is None else inputs[1])
                except Exception:  # noqa: BLE001
                    row['compatible'] = False
                    self.warnings.append(INPUT_WARNING)
        except Exception as error:  # noqa: BLE001
            self.records.pop(key, None)
            self.loaded.pop(key, None)
            self._inputs.pop(key, None)
            self._layouts.pop(key, None)
            if self._built.pop(key, None) is not None:
                self._index_dirty = True
            if error_code(error) != 'ENOENT':
                self.warnings.append(f'一条计算缓存未载入：{node_message(error)}')

    def _refresh_coordinates(self, directory: str, key: str) -> None:
        """One saved coordinate evaluation: its row, rebuilt when its file changed."""
        try:
            info = stat(nodepath.join(directory, key, 'cache.json'))
            stamp = (info.st_mtime_ns, info.st_size)
            # A record without a row returns before the reference report is read: its file alone decides it.
            if self.loaded.get('coordinates:' + key) == stamp and (
                    key in self.records or self._no_rows.get(key) == _read_stamp(info)):
                return
            if self._take_coordinates(key, info):
                return
            # ``design_reception_record`` with conditions and the layout key, noting the report its row read.
            read: list[str] = []

            def reference() -> tuple[str, Any]:
                value = _reference(self.root)
                read.append(value[0])
                return value
            record = _design_record(self.root, key, self.store, True, True, reference)
            if record:
                self.records[key] = _design_listing(record)
                self._no_rows.pop(key, None)
            else:
                self.records.pop(key, None)
                self._no_rows[key] = _read_stamp(info)
            self.loaded['coordinates:' + key] = stamp
            self._built['coordinates:' + key] = (_read_stamp(info), read[-1] if read else None)
            self._index_dirty = True
        except Exception as error:  # noqa: BLE001
            self.records.pop(key, None)
            self.loaded.pop('coordinates:' + key, None)
            self._no_rows.pop(key, None)
            if self._built.pop('coordinates:' + key, None) is not None:
                self._index_dirty = True
            if error_code(error) != 'ENOENT':
                self.warnings.append(f'一条坐标评价记录未载入：{node_message(error)}')

    # --- The persistent index (``jobs.library_index``) ---------------------------------------------------------

    def _open_index(self) -> None:
        """At a refresh: the index read once per library (its entries are taken until the first full refresh), and
        the reference report's digest forgotten (it is read again when an entry needs it)."""
        self._reference_now = UNDEFINED
        if self.index is None or self._index_context is not None:
            return
        self._index_context = library_index.context(self.root)
        self._persisted = library_index.load(self.index, self._index_context)

    def _close_index(self, full: bool) -> None:
        """At the end of a refresh: after the first full one, the entries not taken are dropped; then, once no
        entry waits to be taken, the index is written again if a row was built or dropped since (a write that fails
        is not tried again before the next change)."""
        if self._index_context is None:
            return
        if full and self._persisted is not None:
            if any(self._persisted[dataset] for dataset in library_index.DATASETS):
                self._index_dirty = True
            self._persisted = None
        if self._index_dirty and self._persisted is None:
            library_index.save(self.index, self._index_context, self._index_entries())
            self._index_dirty = False

    def _entry(self, dataset: str, key: str) -> Optional[dict]:
        """The index entry not yet taken of ``key`` in ``dataset``, removed from those waiting."""
        return self._persisted[dataset].pop(key, None) if self._persisted is not None else None

    def _contained(self, kind: str, key: str) -> bool:
        """Whether a record's file is inside the root (``RecordStore.contained``), as reading it requires: a record
        directory moved out and linked back keeps its file's stamp."""
        try:
            self.store.contained(self.store.path(kind, key, 'cache.json'))
            return True
        except Exception:  # noqa: BLE001 - the record is read, and answers or fails, as without the index
            return False

    def _take_radius(self, key: str, info: Any) -> bool:
        """A radius record's row and memos from the index, when its entry was kept at the file's full stamp."""
        entry = self._entry('cache', key)
        stamp = _read_stamp(info)
        if entry is None or entry['stamp'] != stamp or not self._contained('radius', key):
            return False
        for memo in (self._inputs, self._layouts):
            memo.pop(key, None)
        self.records[key] = entry['row']
        self.loaded[key] = (info.st_mtime_ns, info.st_size)
        if 'inputs' in entry:
            self._inputs[key] = (stamp, entry['inputs'])
        if 'layout' in entry:
            self._layouts[key] = (stamp, tuple(entry['layout']))
        self._built[key] = stamp
        return True

    def _take_coordinates(self, key: str, info: Any) -> bool:
        """A coordinate evaluation's row (or its absence) from the index, when its entry was kept at the file's full
        stamp and the reference report its row read, if any, still has that digest."""
        entry = self._entry('design_evaluation', key)
        stamp = _read_stamp(info)
        if entry is None or entry['stamp'] != stamp or not self._contained('design', key):
            return False
        if entry['reference'] is not None:
            if self._reference_now is UNDEFINED:
                self._reference_now = reference_digest(self.root)
            if entry['reference'] != self._reference_now:
                return False
        if entry['row'] is None:
            self.records.pop(key, None)
            self._no_rows[key] = stamp
        else:
            self.records[key] = entry['row']
            self._no_rows.pop(key, None)
        self.loaded['coordinates:' + key] = (info.st_mtime_ns, info.st_size)
        self._built['coordinates:' + key] = (stamp, entry['reference'])
        return True

    def _take_legacy(self, dataset: str, key: str, stamp: tuple) -> bool:
        """A record of 0.x's row (or its absence) from the index, kept at the file's full stamp and, for a row that
        read the reference report, while the report still has that digest. The caller found the file inside its
        tree."""
        entry = self._entry(dataset, key)
        if entry is None or entry['stamp'] != stamp:
            return False
        if entry['reference'] is not None:
            if self._reference_now is UNDEFINED:
                self._reference_now = reference_digest(self.root)
            if entry['reference'] != self._reference_now:
                return False
        if entry['row'] is None:
            if self.records.get(key, {}).get('dataset_id') == dataset:
                del self.records[key]
        else:
            self.records[key] = entry['row']
        self._legacy[(dataset, key)] = (stamp, entry['row'] is not None, entry['reference'])
        return True

    def _index_entries(self) -> dict[str, dict[str, dict]]:
        """The entries to write: each resident row (or coordinate evaluation without one) at the stamp it was built
        or taken at, with the memos kept at that stamp; a value ``json`` would not give back as it is
        (``library_index.plain``) is left out."""
        radius: dict[str, dict] = {}
        coordinates: dict[str, dict] = {}
        for key, row in self.records.items():
            dataset = row.get('dataset_id')
            if dataset == 'cache':
                stamp = self._built.get(key)
                if stamp is None or not library_index.plain(row):
                    continue
                entry: dict[str, Any] = {'stamp': stamp, 'row': row}
                for name, memo in (('inputs', self._inputs), ('layout', self._layouts)):
                    kept = memo.get(key)
                    value = list(kept[1]) if kept is not None and name == 'layout' else kept and kept[1]
                    if kept is not None and kept[0] == stamp and library_index.plain(value):
                        entry[name] = value
                radius[key] = entry
            elif dataset == 'design_evaluation':
                built = self._built.get('coordinates:' + key)
                if built is not None and library_index.plain(row):
                    coordinates[key] = {'stamp': built[0], 'row': row, 'reference': built[1]}
        for key, stamp in self._no_rows.items():
            built = self._built.get('coordinates:' + key)
            if key not in self.records and built is not None and built[0] == stamp:
                coordinates[key] = {'stamp': stamp, 'row': None, 'reference': built[1]}
        legacy: dict[str, dict[str, dict]] = {dataset: {} for dataset in _LEGACY_KINDS}
        for (dataset, key), (stamp, has_row, reference) in self._legacy.items():
            row = self.records.get(key) if has_row else None
            if has_row and (row is None or row.get('dataset_id') != dataset or not library_index.plain(row)):
                continue
            legacy[dataset][key] = {'stamp': stamp, 'row': row, 'reference': reference}
        return {'cache': radius, 'design_evaluation': coordinates, **legacy}

    def cache_record(self, cache: dict, compatible: bool, store: Optional[RecordStore] = None) -> dict:
        """``cacheRecord(cache, compatible)``: a radius cache record (``read_cache``'s value) as a library record.
        ``store`` is the store it was read from when that is the records of 0.x (phase 4, slice 12): the row is then
        of dataset ``legacy_radius`` and names its record as 0.x did."""
        store = self.radius.store if store is None else store
        legacy = getattr(store.layout, 'read_only', False)
        r, request = cache['result'], cache['request']
        mode = request['mode']
        sites = ' + '.join(request['mask_codes']) if mode == 'preset' else domain_label(mode)
        label = f"{_js_string(request['region_count'])}区 · {sites} · 半径≤{_js_string(request['radius_mm'])} mm"
        if js_truthy(request.get('noise_model')):
            label += ' · ' + noise_model_label(request['noise_model'])
        if js_truthy(request.get('data_prior')):
            label += ' · ' + data_prior_label(request['data_prior'])
        if js_truthy(request.get('allocation_mode')):
            label += ' · ' + allocation_mode_label(request['allocation_mode'])
        if js_truthy(request.get('objective_mode')):
            label += ' · ' + objective_mode_label(request['objective_mode'])
        if js_truthy(request.get('electrode_count')):
            label += ' · ' + electrode_count_label(request['electrode_count'])
        # Plan 0005 slice 9: a search at a wider minimum spacing says so, and its record carries it.
        spacing = request.get('min_spacing_mm', 4)
        if js_truthy(request.get('min_spacing_mm')):
            label += ' · ' + spacing_label(spacing)
        # Plan 0005 slice 12: a search at another seed index says so; the index stays in the request alone.
        if js_truthy(request.get('seed_index')):
            label += ' · ' + seed_label(request['seed_index'])
        # Plan 0005 slice 15: a search on another head says so; the head stays in the request alone.
        if is_head_search(request):
            label += ' · ' + head_label(request['head_id'])
        if is_shared_search(request):
            label += ' · 多头模共用布局'
        record: dict[str, Any] = {
            'id': cache['key'], 'dataset_id': 'legacy_radius' if legacy else 'cache', 'status': r['status'],
            'label': label,
            'region_count': request['region_count'], 'radius_cap_mm': request['radius_mm'], 'mode': mode,
            'spacing_mm': spacing, 'compatible': compatible, 'request': request,
        }
        if cache.get('finished_at', UNDEFINED) is not UNDEFINED:
            record['finished_at'] = cache['finished_at']
        for name in ('metrics', 'geometry', 'layout'):
            value = r.get(name)
            record[name] = None if value is None else value
        # The row names its record by kind and key (phase 4, slice 11; the Node host by its path under the root).
        record['provenance'] = {**_spread(r.get('provenance')), 'result_sha256': cache['result_sha256'],
                                **(store.layout.radius_reference(cache['key']))}
        return validate_saved_record(record)

    def _listed(self, row: dict) -> dict:
        """``listed(row)``: the summary with the layout key last; a resident full record is keyed once."""
        layout = row.get('layout')
        if 'layout_key' in row or layout is None:
            return summary(row)
        cached = self._layout_keys.get(row['id'])
        if cached is None or cached[0] is not layout:
            cached = (layout, _layout_key(layout))
            self._layout_keys[row['id']] = cached
        listed = summary(row)
        if cached[1]:
            listed['layout_key'] = cached[1]
        return listed

    def list(self) -> dict:
        """``await list()``: ``{schema, local_only, records, warnings, datasets, retention}``, records without
        their layout and provenance, newest first (``finished_at``, then the label in code-unit order), sorted by
        V8's algorithm (``jssort``) with Node's comparator (``_newest_first``), whose ``TypeError`` fails the
        listing."""
        with self._lock:
            self.refresh()
            records = jssort.array_sort([self._listed(row) for row in self.records.values()], _newest_first)
            return {
                'schema': LIBRARY_SCHEMA, 'local_only': True, 'records': records,
                'warnings': list(dict.fromkeys(self.warnings)),
                'datasets': [{**dataset, 'count': sum(1 for row in records if row.get('dataset_id') == dataset['id'])}
                             for dataset in self._datasets()],
                'retention': RETENTION,
            }

    def _evaluation_geometry(self, record: dict, submitted_key: Optional[str], legacy: bool = False) -> dict:
        """Display measurements from the scored points and, when unambiguous, their original search footprint
        (for a coordinate evaluation of 0.x, among the radius searches of 0.x)."""
        searches = 'legacy_radius' if legacy else 'cache'
        store = records_module.legacy_store(self.root) if legacy else self.store
        layout = record['layout']
        geometry = {
            'minimum_chord_distance_mm': min(math.dist(a, b) for a, b in combinations(layout['xyzMm'], 2)),
        }
        provenance = record['provenance']
        signatures = ('bank_sha256', 'surface_admissibility_sha256')
        if (not submitted_key or _layout_key(layout) != submitted_key
                or any(not _SHA256.fullmatch(str(provenance.get(key, ''))) for key in signatures)):
            return geometry

        head = record.get('evaluation_condition', {}).get('head_id')
        areas: set[float] = set()
        for row in self.records.values():
            if row.get('dataset_id') != searches or row.get('layout_key') != submitted_key or store is None:
                continue
            try:
                cache = (self.radius.read_cache(row['id'], store=store) if legacy
                         else self.radius.read_cache(row['id']))
            except OSError:
                return geometry
            if not cache or cache['request'].get('head_id') != head:
                continue
            search = cache['result']
            if search.get('status') != 'completed' or _layout_key(search.get('layout')) != submitted_key:
                continue
            source = search.get('provenance') or {}
            region = search.get('geometry') or {}
            area = region.get('union_area_cm2')
            if (all(source.get(key) == provenance[key] for key in signatures)
                    and region.get('valid') is True and _finite(area) and area > 0):
                areas.add(area)
        if len(areas) == 1:
            geometry['union_area_cm2'] = areas.pop()
        return geometry

    def get(self, id: Any, *, refresh: bool = True, include_geometry: bool = False) -> Optional[dict]:
        """``await get(id)``: the full record (with layout and provenance), or ``None``; only 64 lowercase hex
        digits are looked up, never a path. The refresh before the lookup is ``_refresh_for(id)``, what a full
        refresh does for that record and for the records without a row (on the QA root, with its 300 records of 0.x,
        after a listing 4 ms where a full refresh takes 39 ms; as the first call of a process it is a full refresh).
        ``refresh=False`` skips it for a caller that has just listed the library. ``include_geometry`` adds display
        measurements to coordinate evaluations without changing the original record or any scientific identity."""
        if not (isinstance(id, str) and KEY.fullmatch(id)):
            return None
        with self._lock:
            if refresh:
                self._refresh_for(id)
            row = self.records.get(id)
            dataset = None if row is None else row.get('dataset_id')
            store = records_module.legacy_store(self.root) if dataset in _LEGACY_KINDS else self.store
            if dataset in ('design_evaluation', 'legacy_design_evaluation'):
                record = None if store is None else design_reception_record(self.root, id, store, conditions=True)
                if record is not None and dataset != 'design_evaluation':
                    record['dataset_id'] = dataset
                if record is not None and include_geometry:
                    record['geometry'] = self._evaluation_geometry(record, row.get('layout_key'),
                                                                   dataset != 'design_evaluation')
                return record
            if row is None or dataset not in ('cache', 'legacy_radius'):
                return dict(row) if row is not None else None
            if store is None:
                return None
            cache = self.radius.read_cache(id) if dataset == 'cache' else self.radius.read_cache(id, store=store)
            return self.cache_record(cache, row['compatible'], store) if cache else None

    def layout_shape(self, id: Any) -> tuple:
        """``_layout_shape`` of ``get(id, refresh=False)``'s layout, what ``editor_records.parents`` reads of it. A
        resident radius record whose file (``read_cache``'s, links resolved) keeps the full stamp its row was built
        at is not read again (12 ms of a QA root's records each): its shape was kept then."""
        with self._lock:
            row = self.records.get(id) if isinstance(id, str) and KEY.fullmatch(id) else None
            kept = self._layouts.get(id) if row is not None and row.get('dataset_id') == 'cache' else None
            if kept is not None:
                try:
                    info = stat(self.store.contained(self.store.path('radius', id, 'cache.json')))
                except Exception:  # noqa: BLE001 - get reads the file again and answers or raises as before
                    info = None
                if info is not None and _read_stamp(info) == kept[0]:
                    return kept[1]
            return _layout_shape(_opt(self.get(id, refresh=False), 'layout'))
