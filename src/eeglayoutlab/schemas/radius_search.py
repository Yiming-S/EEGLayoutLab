"""Radius-search request (``normalizeRequest`` in webapp/server/local-compute-server.mjs).

The body of ``POST /api/local-compute/jobs`` and ``/lookup``, and the ``request`` of every radius cache record.
``normalize_request`` is a line-by-line port: it checks in Node's order and raises ``ValueError`` with Node's
message, which the Node host returns to the interface and writes into failed tasks. ``RadiusSearchRequest``
describes the canonical form for the OpenAPI document and accepts exactly what ``normalize_request`` accepts.

The canonical form keeps Node's key order: ``region_count``, ``radius_mm``, ``mode``, ``mask_codes`` (preset mode
only), ``noise_model`` and ``data_prior`` (only when not the default). A free mode drops an empty ``mask_codes``, and
the independent noise model is dropped, so default requests keep their original cache keys.

``min_spacing_mm`` is the minimum chord distance between electrode centres, 0.01–12 mm in hundredths. Omission,
``null`` and 4 share the same canonical form. A custom value is kept after ``electrode_count``.

Plan 0005 slice 12 (decision K7) adds ``seed_index``, the index of the search seed and of the localization noise
stream, which Node refuses as an unknown field (K2): an integer 0 to 9 (``1.0`` is 1). Absent, ``null`` and 0 are
accepted and dropped. An index from 1 to 9 is kept after ``min_spacing_mm``.

Plan 0005 slice 15 adds ``head_id``, the head the search scores its candidates on (an R head or a personal head of the
workspace), which Node refuses as an unknown field (K2): a string of at most 40 characters of the head-id pattern
(``[a-z0-9]+(?:[_-][a-z0-9]+)*``), else ``HEAD_ID_VALUE``. Absent and ``null`` are dropped, so every request of before
keeps its canonical form and key. A head is kept after ``seed_index``. A ``data_prior`` with a head is refused.
``design_head_ids`` is a set of at least two packaged or personal heads that constrain and score a common layout.
The IDs are sorted and stored after all other options. Joint searches take neither a ``head_id`` nor a ``data_prior``.
A legacy sweep takes neither head option (``radius_sweep``).

``submitted_request`` is what the service keys and computes (plan 0005, decision K6): the canonical request with its
preset ``mask_codes`` in catalog order (``MASK_CODES``), repeats kept, so PR+PL and PL+PR are one request. This is
the one place where the service departs from Node, which keeps the order as given. ``normalize_request`` keeps the
order: stored records are read with it, since the region indices of their layouts follow their own order, and a
request already in catalog order keeps its key.

Batch 3 adds the run's time limit, ``time_limit_seconds``: a wall-clock safety net of 30 to 900 whole seconds (default
135) beside the search's fixed work budget. It is a run option, never a request field: ``FIELDS`` does not list it,
so ``normalize_request`` refuses it as Node does (``UNKNOWN_FIELD``), and it enters no key, no stored request and no
identity. A submission (``POST /api/local-compute/jobs`` and ``/lookup``) may carry it beside the request members:
``split_submission`` takes it off (``time_limit_or_none``: absent, ``null`` and 135 are the default and dropped;
anything else that is not an integer from 30 to 900 is refused with ``TIME_LIMIT``), and
``RadiusSearchSubmission`` describes that body (the Python-only ``radius-submission`` format).
"""
from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from . import jsjson
from . import options as _options  # SPACING_DESCRIPTION, SEED_INDEX_DESCRIPTION: not messages of this module
from .options import (DATA_PRIOR_LENGTHS_MM, DEFAULT_SPACING_MM, NONDEFAULT_SEED_INDICES, NONDEFAULT_SPACINGS_MM,
                      SEED_INDEX_VALUE, SPACING_VALUE, SPACINGS_MM, SPATIAL_NOISE_LENGTHS_MM, DataPrior, ExactSpacing,
                      SpatialNoise, seed_index_or_none, spacing_or_none)
from .types import integer, js_integer

__all__ = [
    'RadiusSearchRequest', 'normalize_request', 'submitted_request', 'in_catalog_order', 'canonical', 'MASK_CODES',
    'REGION_COUNTS', 'RADII_MM', 'MODES', 'ELECTRODE_COUNTS', 'SPACINGS_MM', 'NONDEFAULT_SPACINGS_MM',
    'DEFAULT_SPACING_MM', 'SPACING_VALUE', 'request_spacing_mm', 'NONDEFAULT_SEED_INDICES', 'SEED_INDEX_VALUE',
    'HEAD_ID_VALUE', 'HEAD_DATA_PRIOR', 'head_id_or_none', 'design_head_ids_or_none', 'TIME_LIMIT_SECONDS', 'TIME_LIMIT_RANGE_SECONDS',
    'TIME_LIMIT', 'time_limit_or_none', 'split_submission', 'RadiusSearchSubmission', 'canonical_submission',
]

# Node's MASK_CODES (local-compute-server.mjs), compared by tests/test_schema_parity.py.
MASK_CODES = ('PL', 'PR', 'AL', 'AR', 'FL', 'FM', 'FR', 'OL', 'OR')
REGION_COUNTS = (1, 2, 3, 4, 6)
ELECTRODE_COUNTS = (8, 12, 16, 24, 32, 48, 64)
NONDEFAULT_ELECTRODE_COUNTS = (8, 12, 16, 24, 32, 48)
MIN_ADAPTIVE_REGION_ELECTRODES = 4
# 15-80 mm in steps of 5.
RADII_MM = tuple(range(15, 81, 5))
MODES = ('whole_surface', 'low_hair', 'preset')
FIELDS = ('region_count', 'radius_mm', 'mode', 'mask_codes', 'noise_model', 'data_prior', 'allocation_mode',
          'objective_mode', 'electrode_count', 'min_spacing_mm', 'seed_index', 'head_id', 'design_head_ids')

# Node's messages, verbatim.
NOT_OBJECT = '配置必须是JSON对象'
UNKNOWN_FIELD = '配置含未支持字段'
NOISE_FORMAT = '噪声模型格式无效'
NOISE_BRAIN_BACKGROUND = '脑背景噪声只用于定位评价，布局搜索不支持'
NOISE_UNSUPPORTED = '不支持的噪声模型'
PRIOR_FORMAT = '数据先验格式无效'
PRIOR_GAINS = '数据先验的区域增益须为7个保留4位有效数字的正数'
PRIOR_RHO = '数据先验的噪声相关比例无效'
PRIOR_LENGTH = '数据先验的噪声相关长度无效'
PRIOR_WITH_NOISE = '数据先验已包含噪声结构，不能同时选择噪声模型'
REGION_COUNT = '区域数只支持1、2、3、4、6'
ALLOCATION_MODE = '区域通道配额模式无效'
ALLOCATION_SINGLE = '单区域不支持跨区自适应配额'
OBJECTIVE_MODE = '搜索优化目标模式无效'
ELECTRODE_COUNT = '电极总数只支持8、12、16、24、32、48、64'
ELECTRODE_COUNT_ADAPTIVE = '跨区自适应配额要求电极总数至少为每区4导'
ELECTRODE_COUNT_BALANCED = '电极总数不足以分配到所选区域数（每区至少2导）'
RADIUS = '半径须为15–80 mm，步长5 mm'
MODE = '不支持的区域模式'
PRESET_MASKS = '该组合的细分解剖掩膜尚未建立；请选择已支持的耳后、耳周、前额或眶周代理区域'
FREE_MASKS = '自由中心模式不接受指定掩膜'
# Plan 0005 slice 15 (Python only): the head of a search on another head.
HEAD_ID_VALUE = '头模编号无效'
HEAD_DATA_PRIOR = '数据先验只用于Ernie模板头；在其他头模上搜索只用面积先验'
DESIGN_HEAD_IDS_VALUE = '共用布局至少需要两个不同的设计头模'
DESIGN_HEAD_IDS_CONFLICT = '共用布局不能同时指定单个头模或数据先验'
DESIGN_HEAD_IDS_OBJECTIVE = '共用布局使用重建保留率作为搜索目标'
HEAD_ID_PATTERN = r'^[a-z0-9]+(?:[_-][a-z0-9]+)*$'
_HEAD_ID = re.compile(HEAD_ID_PATTERN)
SearchHeadId = Annotated[str, StringConstraints(strict=True, max_length=40, pattern=HEAD_ID_PATTERN)]
# Batch 3 (Python only): the run's time limit in whole seconds, a run option beside the request (never a field of it).
# eeglayoutlab.workflows.local_radius_compute.TIME_LIMIT_SECONDS and TIME_LIMIT_RANGE_SECONDS, which the worker checks; a test
# keeps the two copies equal.
TIME_LIMIT_SECONDS = 135
TIME_LIMIT_RANGE_SECONDS = (30, 900)
TIME_LIMIT_MEMBER = 'time_limit_seconds'
TIME_LIMIT = '时间上限须为30–900秒的整数'


# --- Node's rules ----------------------------------------------------------------

def _is_object(value: Any) -> bool:
    """``value && typeof value === 'object' && !Array.isArray(value)``."""
    return isinstance(value, dict)


def _is_array(value: Any) -> bool:
    return isinstance(value, (list, tuple))


def _sorted_keys(value: dict) -> str:
    """``Object.keys(value).sort().join(',')``: UTF-16 code-unit order."""
    return ','.join(sorted((str(key) for key in value),
                           key=lambda key: key.encode('utf-16-be', errors='surrogatepass')))


def _number_in(value: Any, allowed: tuple[int, ...]) -> bool:
    """``allowed.includes(value)`` for a list of numbers (SameValueZero; ``true`` is not 1)."""
    return jsjson.is_number(value) and jsjson.to_number(value) in allowed


def _four_digits(value: Any) -> bool:
    """``fourDigits`` (scientific-options.mjs): a finite number in [1e-3, 1e3] with at most 4 significant digits."""
    if not jsjson.is_number(value):
        return False
    number = jsjson.to_number(value)
    return 1e-3 <= number <= 1e3 and jsjson.equals_to_precision(number, 4)


def _noise_model(value: Any) -> dict[str, Any] | None:
    """``normalizeNoiseModel(value, {allowBrainBackground: false})``: the spatial preset, or ``None`` for
    independent noise."""
    if value is None:
        return None
    if not _is_object(value):
        raise ValueError(NOISE_FORMAT)
    keys, kind = _sorted_keys(value), value.get('kind')
    if kind == 'iid' and keys == 'kind':
        return None
    if isinstance(kind, str) and kind == 'plugin':  # plan 0006, slice 7: refused by name (P1)
        raise ValueError(_options.PLUGIN_NOISE_SEARCH)
    if (kind == 'spatial' and keys == 'kind,length_mm,rho' and _number_in(value.get('rho'), (0.5,))
            and _number_in(value.get('length_mm'), SPATIAL_NOISE_LENGTHS_MM)):
        return {'kind': 'spatial', 'rho': 0.5, 'length_mm': int(jsjson.to_number(value['length_mm']))}
    if kind == 'brain_background' and keys == 'fraction,kind' and _number_in(value.get('fraction'), (0.5,)):
        raise ValueError(NOISE_BRAIN_BACKGROUND)
    raise ValueError(NOISE_UNSUPPORTED)


def _data_prior(value: Any, noise_model: dict[str, Any] | None) -> dict[str, Any] | None:
    """``normalizeDataPrior(value, {noiseModel})`` (scientific-options.mjs), rejected, never rounded."""
    if value is None:
        return None
    if not _is_object(value) or _sorted_keys(value) != 'length_mm,region_gain,rho':
        raise ValueError(PRIOR_FORMAT)
    # The joined names also match {"length_mm,region_gain": ..., "rho": ...}, which has no region_gain.
    gains, rho, length = value.get('region_gain'), value.get('rho'), value.get('length_mm')
    if not _is_array(gains) or len(gains) != 7 or not all(_four_digits(gain) for gain in gains):
        raise ValueError(PRIOR_GAINS)
    if not jsjson.is_number(rho):
        raise ValueError(PRIOR_RHO)
    rho = jsjson.to_number(rho)
    if not 0 <= rho <= 0.95 or jsjson.round_half_up(rho * 100) / 100 != rho:
        raise ValueError(PRIOR_RHO)
    if (length is not None) if rho == 0 else not _number_in(length, DATA_PRIOR_LENGTHS_MM):
        raise ValueError(PRIOR_LENGTH)
    if noise_model:
        raise ValueError(PRIOR_WITH_NOISE)
    return {'region_gain': [jsjson.to_number(gain) for gain in gains], 'rho': rho,
            'length_mm': None if length is None else int(jsjson.to_number(length))}


def _allocation_mode(value: Any, region_count: int) -> Literal['adaptive'] | None:
    """``normalizeAllocationMode(value, regionCount)``: ``'adaptive'`` or ``None`` for balanced default."""
    if value is None or value == 'balanced':
        return None
    if value != 'adaptive':
        raise ValueError(ALLOCATION_MODE)
    if region_count == 1:
        raise ValueError(ALLOCATION_SINGLE)
    return 'adaptive'


SearchObjective = Literal['composite', 'field']


def _objective_mode(value: Any) -> SearchObjective | None:
    """``normalizeObjectiveMode(value)``: the explicit objective, or ``None`` for the min default."""
    if value is None or value == 'min':
        return None
    if value not in ('composite', 'field'):
        raise ValueError(OBJECTIVE_MODE)
    return value


def _electrode_count(value: Any, region_count: int, allocation_mode: str | None) -> int | None:
    """``normalizeElectrodeCount(value, regionCount, allocationMode)``: non-default count or ``None`` for 64."""
    if value is None:
        return None
    if not jsjson.is_integer(value) or jsjson.to_number(value) not in ELECTRODE_COUNTS:
        raise ValueError(ELECTRODE_COUNT)
    total = int(jsjson.to_number(value))
    if allocation_mode == 'adaptive':
        if total < region_count * MIN_ADAPTIVE_REGION_ELECTRODES:
            raise ValueError(ELECTRODE_COUNT_ADAPTIVE)
    elif total < region_count * 2:
        raise ValueError(ELECTRODE_COUNT_BALANCED)
    return None if total == 64 else total


def head_id_or_none(value: Any) -> str | None:
    """A head id (a string of at most 40 characters of the head-id pattern), or ``None`` when absent or ``null``;
    anything else raises ``ValueError(HEAD_ID_VALUE)``."""
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 40 or not _HEAD_ID.fullmatch(value):
        raise ValueError(HEAD_ID_VALUE)
    return value


def design_head_ids_or_none(value: Any) -> list[str] | None:
    """A canonical set of design heads, sorted by ID for request identity."""
    if value is None:
        return None
    if not _is_array(value) or len(value) < 2:
        raise ValueError(DESIGN_HEAD_IDS_VALUE)
    heads = [head_id_or_none(head) for head in value]
    if any(head is None for head in heads):
        raise ValueError(HEAD_ID_VALUE)
    if len(set(heads)) != len(heads):
        raise ValueError(DESIGN_HEAD_IDS_VALUE)
    return sorted(heads)


def request_spacing_mm(request: Any) -> int | float:
    """The minimum spacing of a canonical radius request: its ``min_spacing_mm``, else 4."""
    value = request.get('min_spacing_mm') if isinstance(request, dict) else None
    spacing = spacing_or_none(value)
    return DEFAULT_SPACING_MM if spacing is None else spacing


def normalize_request(value: Any) -> dict[str, Any]:
    """``normalizeRequest(value)``: the canonical request; raises ``ValueError`` with Node's message where Node
    throws, checking in Node's order. ``value`` is a ``jsjson.parse`` value or plain Python data (tuples count as
    arrays, ``bool`` is not a number); it is not changed."""
    if not _is_object(value):
        raise ValueError(NOT_OBJECT)
    if any(key not in FIELDS for key in value):
        raise ValueError(UNKNOWN_FIELD)
    noise_model = _noise_model(value.get('noise_model'))
    prior = _data_prior(value.get('data_prior'), noise_model)
    region_count, radius_mm, mode = value.get('region_count'), value.get('radius_mm'), value.get('mode')
    if not _number_in(region_count, REGION_COUNTS):
        raise ValueError(REGION_COUNT)
    region_count = int(jsjson.to_number(region_count))
    allocation_mode = _allocation_mode(value.get('allocation_mode'), region_count)
    objective_mode = _objective_mode(value.get('objective_mode'))
    electrode_count = _electrode_count(value.get('electrode_count'), region_count, allocation_mode)
    # Plan 0005 slice 9: checked after the electrode count, as that count is; the default is dropped as 64 is.
    spacing = spacing_or_none(value.get('min_spacing_mm'))
    # Preserve the optional fields' established key order.
    seed = seed_index_or_none(value.get('seed_index'))
    head = head_id_or_none(value.get('head_id'))
    if head is not None and prior:
        raise ValueError(HEAD_DATA_PRIOR)
    design_heads = design_head_ids_or_none(value.get('design_head_ids'))
    if design_heads is not None and (head is not None or prior):
        raise ValueError(DESIGN_HEAD_IDS_CONFLICT)
    if design_heads is not None and objective_mode == 'composite':
        raise ValueError(DESIGN_HEAD_IDS_OBJECTIVE)
    options = {**({'noise_model': noise_model} if noise_model else {}), **({'data_prior': prior} if prior else {}),
               **({'allocation_mode': allocation_mode} if allocation_mode else {}),
               **({'objective_mode': objective_mode} if objective_mode else {}),
               **({'electrode_count': electrode_count} if electrode_count else {}),
               **({'min_spacing_mm': spacing} if spacing else {}),
               **({'seed_index': seed} if seed else {}),
               **({'head_id': head} if head is not None else {}),
               **({'design_head_ids': design_heads} if design_heads is not None else {})}
    if not jsjson.is_integer(radius_mm) or jsjson.to_number(radius_mm) not in RADII_MM:
        raise ValueError(RADIUS)
    if not (isinstance(mode, str) and mode in MODES):
        raise ValueError(MODE)
    radius_mm = int(jsjson.to_number(radius_mm))
    masks = value.get('mask_codes')
    if mode == 'preset':
        if (not _is_array(masks) or len(masks) != region_count
                or any(not (isinstance(code, str) and code in MASK_CODES) for code in masks)):
            raise ValueError(PRESET_MASKS)
        return {'region_count': region_count, 'radius_mm': radius_mm, 'mode': mode, 'mask_codes': list(masks), **options}
    # Absent and [] are accepted; null is not.
    if 'mask_codes' in value and (not _is_array(masks) or len(masks)):
        raise ValueError(FREE_MASKS)
    return {'region_count': region_count, 'radius_mm': radius_mm, 'mode': mode, **options}


def in_catalog_order(request: dict[str, Any]) -> dict[str, Any]:
    """A canonical request with its ``mask_codes`` sorted into catalog order (``MASK_CODES``), repeats kept; the
    request itself when it has none or they are already in that order. The key order is kept."""
    masks = request.get('mask_codes')
    if not masks:
        return request
    ordered = sorted(masks, key=MASK_CODES.index)
    return request if ordered == list(masks) else {**request, 'mask_codes': ordered}


def submitted_request(value: Any) -> dict[str, Any]:
    """The request the service keys and computes: ``normalize_request(value)`` (Node's checks and messages) with
    its masks in catalog order (``in_catalog_order``)."""
    return in_catalog_order(normalize_request(value))


def time_limit_or_none(value: Any) -> int | None:
    """Batch 3: a run's non-default time limit in seconds, or ``None`` for the default (absent, ``null`` or 135); any
    other value that is not an integer from 30 to 900 (``135.0`` is 135, as in JavaScript; a string or a boolean is
    refused) raises ``ValueError(TIME_LIMIT)``."""
    if value is None:
        return None
    low, high = TIME_LIMIT_RANGE_SECONDS
    if not jsjson.is_integer(value) or not low <= jsjson.to_number(value) <= high:
        raise ValueError(TIME_LIMIT)
    limit = int(jsjson.to_number(value))
    return None if limit == TIME_LIMIT_SECONDS else limit


def split_submission(value: Any) -> tuple[Any, dict[str, int]]:
    """Batch 3: a submission's request and its run options, ``(value without time_limit_seconds, run)``; ``run`` is
    ``{}`` or ``{'time_limit_seconds': L}`` for a non-default limit (``time_limit_or_none``, whose ``TIME_LIMIT`` it
    raises). A value that is not an object, or has no such member, is returned itself, so ``normalize_request`` still
    gives its own refusal; ``value`` is not changed."""
    if not isinstance(value, dict) or TIME_LIMIT_MEMBER not in value:
        return value, {}
    limit = time_limit_or_none(value[TIME_LIMIT_MEMBER])
    rest = {key: item for key, item in value.items() if key != TIME_LIMIT_MEMBER}
    return rest, ({} if limit is None else {TIME_LIMIT_MEMBER: limit})


# --- Schema --------------------------------------------------------------------

def _absent_default(schema: dict[str, Any]) -> None:
    # Optional but not nullable: the canonical form leaves the field out instead of writing null.
    schema.pop('default', None)


class RadiusSearchRequest(BaseModel):
    """Body of ``POST /api/local-compute/jobs`` and ``/lookup`` in its canonical form: a free mode has no
    ``mask_codes``, and the independent noise model is left out. In preset mode ``mask_codes`` lists exactly
    ``region_count`` sites, repeats allowed, in order."""
    model_config = ConfigDict(extra='forbid')
    region_count: Annotated[Literal[REGION_COUNTS], BeforeValidator(js_integer)]  # type: ignore[valid-type]
    radius_mm: Annotated[Literal[RADII_MM], BeforeValidator(js_integer)]  # type: ignore[valid-type]
    mode: Literal[MODES]  # type: ignore[valid-type]
    mask_codes: Annotated[list[Literal[MASK_CODES]], Field(min_length=1, max_length=max(REGION_COUNTS))] = Field(  # type: ignore[valid-type]
        default=None, json_schema_extra=_absent_default)
    noise_model: SpatialNoise = Field(default=None, json_schema_extra=_absent_default)
    data_prior: DataPrior = Field(default=None, json_schema_extra=_absent_default)
    allocation_mode: Literal['adaptive'] = Field(default=None, json_schema_extra=_absent_default)
    objective_mode: SearchObjective = Field(default=None, json_schema_extra=_absent_default)
    electrode_count: Annotated[Literal[NONDEFAULT_ELECTRODE_COUNTS], BeforeValidator(js_integer)] = Field(  # type: ignore[valid-type]
        default=None, json_schema_extra=_absent_default)
    min_spacing_mm: ExactSpacing = Field(
        default=None, json_schema_extra=_absent_default, description=_options.SPACING_DESCRIPTION)
    seed_index: Annotated[Literal[NONDEFAULT_SEED_INDICES], BeforeValidator(js_integer)] = Field(  # type: ignore[valid-type]
        default=None, json_schema_extra=_absent_default, description=_options.SEED_INDEX_DESCRIPTION)
    head_id: SearchHeadId = Field(
        default=None, json_schema_extra=_absent_default, description=(
            'Head the candidates are scored on (plan 0005 slice 15): a head package of the root or a personal head of '
            'the workspace; left out (or null) for the Ernie template head. Not with a data_prior.'))
    design_head_ids: list[SearchHeadId] = Field(
        default=None, min_length=2, json_schema_extra={'uniqueItems': True}, description=(
            'Distinct packaged or personal heads that jointly constrain and score a common layout. Canonicalized in '
            'ascending ID order. Mutually exclusive with head_id and data_prior.'))

    @model_validator(mode='before')
    @classmethod
    def _node_rules(cls, data: Any) -> Any:
        # Node's rules decide; the fields then check the canonical value, which the schema describes.
        return data if isinstance(data, cls) else normalize_request(data)

    def canonical(self) -> dict[str, Any]:
        out: dict[str, Any] = {'region_count': self.region_count, 'radius_mm': self.radius_mm, 'mode': self.mode}
        if self.mask_codes is not None:
            out['mask_codes'] = list(self.mask_codes)
        if self.noise_model is not None:
            out['noise_model'] = self.noise_model.canonical()
        if self.data_prior is not None:
            out['data_prior'] = self.data_prior.canonical()
        if self.allocation_mode is not None:
            out['allocation_mode'] = self.allocation_mode
        if self.objective_mode is not None:
            out['objective_mode'] = self.objective_mode
        if self.electrode_count is not None:
            out['electrode_count'] = self.electrode_count
        if self.min_spacing_mm is not None:
            out['min_spacing_mm'] = spacing_or_none(self.min_spacing_mm)
        if self.seed_index is not None:
            out['seed_index'] = self.seed_index
        if self.head_id is not None:
            out['head_id'] = self.head_id
        if self.design_head_ids is not None:
            out['design_head_ids'] = list(self.design_head_ids)
        return out


def canonical(value: RadiusSearchRequest) -> dict[str, Any]:
    """The registry's canonical value of a validated request."""
    return value.canonical()


class RadiusSearchSubmission(RadiusSearchRequest):
    """Batch 3 (Python only): the body of ``POST /api/local-compute/jobs`` and ``/lookup`` as the Python service takes
    it: a radius-search request, its masks in catalog order (``submitted_request``), and the run's optional time limit
    (``time_limit_seconds``, the last member when it is not the default). The limit is a run option: it enters neither
    the request nor its key, and a lookup ignores it. The Node host refuses it as an unknown field."""
    time_limit_seconds: integer(ge=TIME_LIMIT_RANGE_SECONDS[0], le=TIME_LIMIT_RANGE_SECONDS[1]) = Field(  # type: ignore[valid-type]
        default=None, json_schema_extra=_absent_default, description=(
            'Wall-clock limit of the run in whole seconds, 30 to 900; left out (or null, or 135) for the default 135 s. '
            'The search stops at a fixed work budget; a run this limit cuts first is flagged deadline_reached and its '
            'result is not saved to the result library. Not part of the request or its key.'))

    @model_validator(mode='before')
    @classmethod
    def _node_rules(cls, data: Any) -> Any:
        if isinstance(data, cls):
            return data
        rest, run = split_submission(data)
        return {**submitted_request(rest), **run}

    def canonical(self) -> dict[str, Any]:
        out = super().canonical()
        if self.time_limit_seconds is not None:
            out[TIME_LIMIT_MEMBER] = self.time_limit_seconds
        return out


def canonical_submission(value: RadiusSearchSubmission) -> dict[str, Any]:
    """The registry's canonical value of a validated submission: ``submitted_request`` and the non-default limit."""
    return value.canonical()
