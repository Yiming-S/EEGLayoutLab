"""Optional scientific model choices (webapp/contracts/scientific-options.mjs).

Defaults normalize to ``None`` and are left out of canonical requests, so a
default request keeps its original cache key.
"""
from __future__ import annotations

import math
from typing import Annotated, Any, Literal, Union

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from . import jsjson
from .types import JsNumber, empty_as_absent, js_integer, js_integer_or_none, known_tag, number

_EXACT = ConfigDict(extra='forbid')

# Node's lists in scientific-options.mjs; tests/test_schema_parity.py compares them.
CONDUCTIVITY_SCENARIOS = ('skull_x0.5', 'skull_x2')
SPATIAL_NOISE_LENGTHS_MM = (10, 20, 40)
DATA_PRIOR_LENGTHS_MM = (5, 10, 15, 20, 30, 40)


def _half(value: float) -> float:
    if value != 0.5:
        raise ValueError('must be 0.5')
    return value


Half = Annotated[JsNumber, AfterValidator(_half), Field(json_schema_extra={'const': 0.5})]


class IidNoise(BaseModel):
    """Accepted for the production model and dropped from canonical output."""
    model_config = _EXACT
    kind: Literal['iid']


class SpatialNoise(BaseModel):
    model_config = _EXACT
    kind: Literal['spatial']
    rho: Half
    length_mm: Annotated[Literal[SPATIAL_NOISE_LENGTHS_MM], BeforeValidator(js_integer)]  # type: ignore[valid-type]

    def canonical(self) -> dict[str, Any]:
        return {'kind': 'spatial', 'rho': 0.5, 'length_mm': self.length_mm}


class BrainBackgroundNoise(BaseModel):
    """Design evaluation only; the radius search rejects it."""
    model_config = _EXACT
    kind: Literal['brain_background']
    fraction: Half

    def canonical(self) -> dict[str, Any]:
        return {'kind': 'brain_background', 'fraction': 0.5}


# A noise model a plugin computes (plan 0006, slice 7; design 0006, section 4): its entry point's name, and its options
# as plain JSON values. The shape is checked here, so its OpenAPI type stays static
# (``{kind: "plugin"; id: string; options: {[name: string]: number | string | boolean}}``); the options are checked
# against the declaration of the plugin's current identity when the service selects it
# (``jobs.extensions.select``), which also writes the defaults in. It is used by ``evaluate`` on Ernie alone, without
# a conductivity scenario, another head, robustness or a data prior (``PLUGIN_BOUNDS``); the studies and the radius
# search refuse it by name.
PLUGIN_NAME_PATTERN = r'^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$'
PLUGIN_NAME_LIMIT = 64
PLUGIN_OPTIONS_LIMIT = 16
PLUGIN_BOUNDS = '插件只用于Ernie头模上的坐标评价，不与网格偏移、电导率情景、其他头模、稳健性评价或数据先验同时使用'
PLUGIN_NOISE_STUDY = '插件噪声模型只用于单次坐标评价，稳健性研究不支持'
PLUGIN_NOISE_SEARCH = '插件噪声模型只用于坐标评价，布局搜索不支持'
PluginName = Annotated[str, StringConstraints(strict=True, max_length=PLUGIN_NAME_LIMIT, pattern=PLUGIN_NAME_PATTERN)]


def _option_value(value: Any) -> Any:
    """A plain option value as submitted (its declaration checks it later): a boolean, a string or a finite number."""
    if isinstance(value, (bool, str)) or (jsjson.is_number(value) and math.isfinite(jsjson.to_number(value))):
        return value
    raise ValueError('an option is a number, a string or a boolean')


PluginOptionValue = Annotated[Union[float, str, bool], BeforeValidator(_option_value)]


class PluginNoise(BaseModel):
    """A noise model a plugin computes: ``{"kind": "plugin", "id": <name>, "options": {...}}``."""
    model_config = _EXACT
    kind: Literal['plugin']
    id: PluginName
    options: Annotated[dict[str, PluginOptionValue], Field(max_length=PLUGIN_OPTIONS_LIMIT)]

    def canonical(self) -> dict[str, Any]:
        """The model's shape, ``options`` in their order (the selection writes the canonical form: every declared option,
        by name)."""
        return {'kind': 'plugin', 'id': self.id, 'options': dict(self.options)}


NoiseModel = Annotated[Union[IidNoise, SpatialNoise, BrainBackgroundNoise, PluginNoise], Field(discriminator='kind'),
                       known_tag('kind', ('iid', 'spatial', 'brain_background', 'plugin'))]

# The metric plugins a design evaluation selects (plan 0006, slice 8): ``extension_metrics``, a list of ``{id,
# options}`` (the shape checked here, so its OpenAPI type stays static; the options are made canonical by the
# selection, as a noise plugin's), at most ``PLUGIN_METRICS_LIMIT``, each metric once. The canonical request holds it
# sorted by id, as its last member, and leaves it out when it is empty or null. Its bounds are a noise plugin's
# (``PLUGIN_BOUNDS``). ``jobs/design_result.py`` (the service, which reads the same request without pydantic) and
# ``workflows/design_evaluation.py`` (the worker) hold copies of the limit and the messages; a test holds them equal.
PLUGIN_METRICS_LIMIT = 8
PLUGIN_METRICS_TWICE = '同一个插件指标只能选择一次'
PLUGIN_METRICS_COUNT = f'一次评价最多选择{PLUGIN_METRICS_LIMIT}个插件指标'


class PluginMetric(BaseModel):
    """A metric a plugin computes: ``{"id": <name>, "options": {...}}``."""
    model_config = _EXACT
    id: PluginName
    options: Annotated[dict[str, PluginOptionValue], Field(max_length=PLUGIN_OPTIONS_LIMIT)]

    def canonical(self) -> dict[str, Any]:
        """The metric's shape, ``options`` in their order (the selection writes their canonical form)."""
        return {'id': self.id, 'options': dict(self.options)}


def _metrics_absent(value: Any) -> Any:
    """``null`` and ``[]`` select no metric, as the member left out does."""
    return None if value is None or (isinstance(value, list) and not value) else value


# ``maxItems`` is stated for the OpenAPI type and checked by ``canonical_metrics``, with the service's message.
PluginMetrics = Annotated[Union[Annotated[list[PluginMetric], Field(json_schema_extra={'maxItems': PLUGIN_METRICS_LIMIT})],
                                None],
                          BeforeValidator(_metrics_absent)]


def canonical_metrics(metrics: Any) -> list[dict[str, Any]]:
    """The selected metrics in their canonical order, by id (names are ASCII: code-unit order is Python's); a metric
    selected twice, or more than ``PLUGIN_METRICS_LIMIT``, raises ``ValueError``."""
    chosen = sorted((item.canonical() for item in metrics), key=lambda item: item['id'])
    if any(first['id'] == second['id'] for first, second in zip(chosen, chosen[1:])):
        raise ValueError(PLUGIN_METRICS_TWICE)
    if len(chosen) > PLUGIN_METRICS_LIMIT:
        raise ValueError(PLUGIN_METRICS_COUNT)
    return chosen


ConductivityScenario = Annotated[Literal[CONDUCTIVITY_SCENARIOS] | None, BeforeValidator(empty_as_absent)]  # type: ignore[valid-type]

HeadId = Annotated[
    Annotated[str, StringConstraints(strict=True, max_length=40, pattern=r'^[a-z0-9]+(?:[_-][a-z0-9]+)*$')] | None,
    BeforeValidator(empty_as_absent),
]


def _robustness_absent(value: Any) -> Any:
    # `false` means off, but `0` does not: Python's 0 == False must not leak in.
    return None if value is None or value is False or (isinstance(value, str) and value == '') else value


# Session-robustness protocols: Node's standard/1 for 64-point designs; standard/2 for designs of 8 to 63 points (plan
# 0005 slice 6, decision K5), which the design-evaluation request checks against the design's point count.
ROBUSTNESS_PROTOCOLS = ('standard/1', 'standard/2')
Robustness = Annotated[Literal[ROBUSTNESS_PROTOCOLS] | None, BeforeValidator(_robustness_absent)]  # type: ignore[valid-type]

# Minimum chord spacing between electrode centres in millimetres. Omission, null and the 4 mm default share a key.
DEFAULT_SPACING_MM = 4
SPACINGS_MM = (4, 6, 8, 10, 12)
NONDEFAULT_SPACINGS_MM = (6, 8, 10, 12)
MIN_SPACING_MM = 0.01
MAX_SPACING_MM = 12
SPACING_VALUE = '最小电极间距须为0.01–12 mm，最多保留两位小数'
SPACING_DESCRIPTION = ('Minimum chord distance between electrode centres, 0.01–12 mm in 0.01 mm increments. '
                       'Omit for the 4 mm default.')


def spacing_or_none(value: Any) -> int | float | None:
    """An exact non-default spacing, or ``None`` for the default (absent, null or 4)."""
    if value is None:
        return None
    if not jsjson.is_number(value):
        raise ValueError(SPACING_VALUE)
    spacing = jsjson.to_number(value)
    if not MIN_SPACING_MM <= spacing <= MAX_SPACING_MM or jsjson.round_half_up(spacing * 100) / 100 != spacing:
        raise ValueError(SPACING_VALUE)
    if spacing == DEFAULT_SPACING_MM:
        return None
    return int(spacing) if spacing.is_integer() else spacing


ExactSpacing = number(ge=MIN_SPACING_MM, le=MAX_SPACING_MM, multiple_of=0.01)
MinSpacing = Annotated[ExactSpacing | None, BeforeValidator(spacing_or_none), Field(description=SPACING_DESCRIPTION)]

# Plan 0005 slice 12 (decision K7): the index of the radius search's seed and localization noise stream, which Node does
# not know (K2). Absent, null and 0 are left out of every canonical request, so the requests of before keep their keys.
SEED_INDICES = tuple(range(10))
NONDEFAULT_SEED_INDICES = tuple(range(1, 10))
SEED_INDEX_VALUE = '搜索种子编号只支持0–9的整数'
SEED_INDEX_DESCRIPTION = ('Index of the search seed and of the localization noise stream, 0 to 9 (plan 0005 slice '
                          '12); 0, the default, and null are left out of the canonical request.')


def seed_index_or_none(value: Any) -> int | None:
    """A non-default seed index (1 to 9), or ``None`` for the default (absent, ``null`` or 0); any other value, a
    string or a boolean among them, raises ``ValueError(SEED_INDEX_VALUE)``. ``1.0`` is 1, as in JavaScript."""
    if value is None:
        return None
    if not jsjson.is_integer(value) or jsjson.to_number(value) not in SEED_INDICES:
        raise ValueError(SEED_INDEX_VALUE)
    seed = int(jsjson.to_number(value))
    return seed or None


def _four_significant_digits(value: float) -> float:
    if not jsjson.equals_to_precision(value, 4):
        raise ValueError('must have at most 4 significant digits')
    return value


def _two_decimals(value: float) -> float:
    if jsjson.round_half_up(value * 100) / 100 != value:
        raise ValueError('must have at most 2 decimals')
    return value


RegionGain = Annotated[number(ge=1e-3, le=1e3), AfterValidator(_four_significant_digits)]


class DataPrior(BaseModel):
    """The ``request`` value of an ``eeg-data-prior/1`` file; rejected, never rounded."""
    model_config = _EXACT
    # frontal, central, parietal, occipital, temporal_left, temporal_right, other (dk40-six-roi-v1)
    region_gain: Annotated[list[RegionGain], Field(min_length=7, max_length=7)]
    rho: Annotated[number(ge=0, le=0.95), AfterValidator(_two_decimals)]
    # Required but nullable: null exactly when rho is 0.
    length_mm: Annotated[Literal[DATA_PRIOR_LENGTHS_MM] | None, BeforeValidator(js_integer_or_none)]  # type: ignore[valid-type]

    @model_validator(mode='after')
    def _length_matches_rho(self) -> DataPrior:
        if (self.rho == 0) != (self.length_mm is None):
            raise ValueError('length_mm must be null exactly when rho is 0')
        return self

    def canonical(self) -> dict[str, Any]:
        return {'region_gain': list(self.region_gain), 'rho': self.rho, 'length_mm': self.length_mm}


DATA_PRIOR_SCHEMA = 'eeg-data-prior/1'
DATA_PRIOR_REGIONS = ('frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other')


def _js_truthy(value: Any) -> bool:
    if value is None or value is False or value == '':
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0 and value == value
    return True


def normalize_data_prior_value(value: Any) -> dict[str, Any] | None:
    """``normalizeDataPrior(value)`` with Node's verbatim Chinese messages."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError('数据先验格式无效')
    keys = ','.join(sorted(value, key=lambda key: key.encode('utf-16-be', errors='surrogatepass')))
    if keys != 'length_mm,region_gain,rho':
        raise ValueError('数据先验格式无效')
    gains = value.get('region_gain')
    rho = value.get('rho')
    length = value.get('length_mm')
    if (
        not isinstance(gains, list)
        or len(gains) != len(DATA_PRIOR_REGIONS)
        or not all(
            jsjson.is_number(g) and 1e-3 <= jsjson.to_number(g) <= 1e3 and jsjson.equals_to_precision(jsjson.to_number(g), 4)
            for g in gains
        )
    ):
        raise ValueError('数据先验的区域增益须为7个保留4位有效数字的正数')
    if not jsjson.is_number(rho):
        raise ValueError('数据先验的噪声相关比例无效')
    rho_num = jsjson.to_number(rho)
    if not (0.0 <= rho_num <= 0.95) or jsjson.round_half_up(rho_num * 100.0) / 100.0 != rho_num:
        raise ValueError('数据先验的噪声相关比例无效')
    if (length is not None) if rho_num == 0.0 else not (jsjson.is_number(length) and jsjson.to_number(length) in DATA_PRIOR_LENGTHS_MM):
        raise ValueError('数据先验的噪声相关长度无效')
    return {
        'region_gain': [jsjson.to_number(g) for g in gains],
        'rho': rho_num,
        'length_mm': None if length is None else int(jsjson.to_number(length)),
    }


def data_prior_from_file(document: Any) -> dict[str, Any] | None:
    """``dataPriorFromFile(document)`` from ``webapp/contracts/scientific-options.mjs``."""
    if (
        not isinstance(document, dict)
        or document.get('schema') != DATA_PRIOR_SCHEMA
        or not isinstance(document.get('regions'), list)
        or jsjson.stringify(document['regions']) != jsjson.stringify(list(DATA_PRIOR_REGIONS))
        or not _js_truthy(document.get('fit'))
        or not isinstance(document.get('channels'), list)
    ):
        raise ValueError('不是eeg-data-prior/1数据先验文件')
    return normalize_data_prior_value(document.get('request'))
