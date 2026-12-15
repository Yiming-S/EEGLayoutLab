"""Design-evaluation request (``normalizeDesignRequest`` in webapp/server/design-evaluation-server.mjs).

``DesignEvaluationRequest`` validates what Node accepts; ``canonical()`` builds
the object Node returns, in Node's key order, and ``canonical_json()`` its
``JSON.stringify`` text, from which Node derives the cache key.

Plan 0005 slice 3 (decisions K2, K4) also accepts designs of 8 to 63 distinct points, which Node refuses: their
region labels number 1, 2, 3, 4 or 6 regions from zero, with at least 2 electrodes in each and any allocation. Since
slice 5 they also take grid displacements (action ``perturb``), and since slice 6 session robustness under protocol
``standard/2`` (decision K5), with the conditions of ``standard/1``; a K-point design with ``standard/1`` is refused
(``K_ROBUSTNESS_PROTOCOL``), and a 64-point design keeps Node's ``standard/1`` only. A 64-point design keeps Node's
rules, balanced regions included, and its canonical form; the canonical form of a K-point design is built the same
way.

The request's ``min_spacing_mm`` gives the layout's minimum electrode spacing from 0.01 to 12 mm in hundredths.
The fixed coordinates themselves keep that spacing. Omission, null and the 4 mm default share the same key.
"""
from __future__ import annotations

from itertools import combinations
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from . import jsjson
from .options import (DEFAULT_SPACING_MM, PLUGIN_BOUNDS, SPACING_VALUE, ConductivityScenario, DataPrior, HeadId, IidNoise,
                      MinSpacing, NoiseModel, PluginMetrics, PluginNoise, Robustness, canonical_metrics,
                      spacing_or_none)
from .types import JsInteger, integer, js_integer, number

DEFAULT_DESIGN_NAME = '导入布局'
ELECTRODES = 64
# Plan 0005 decision K4: 8 to 64 electrodes; below 64, at least 2 electrodes in each region, any allocation.
MIN_ELECTRODES = 8
MIN_REGION_ELECTRODES = 2
# Session-robustness protocols (plan 0005 decision K5): Node's for 64 points, standard/2 for 8 to 63.
ROBUSTNESS_64 = 'standard/1'
ROBUSTNESS_K = 'standard/2'

# Node's messages for a 64-point design (normalizeDesignRequest), and the K-point messages of plan 0005 slices 3 and 6.
COORDINATES = '需要64个互异的有限坐标'
K_COORDINATES = '需要8–64个互异的有限坐标'
REGION_NUMBERING = '区域编号错误'
BALANCED = '区域分配须均衡，总数64'
K_REGION_SIZE = '每个区域至少需要2个电极'
SPACING = '最小直线点距需达到4 mm'
UNSUPPORTED_ROBUSTNESS = '不支持的稳健性协议'
K_ROBUSTNESS_PROTOCOL = '少于64点的布局使用稳健性协议standard/2'


def spacing_message(spacing_mm: int | float) -> str:
    """The geometry refusal at the request's spacing."""
    return f'最小直线点距需达到{spacing_mm:g} mm'


def region_labels_message(count: int) -> str:
    """``需要64个区域标签`` for a design of ``count`` points (Node's text at 64)."""
    return f'需要{count}个区域标签'


def _design_name(value: Any) -> str:
    # Any non-string name means the default; strings keep their first 100 UTF-16 units.
    return jsjson.slice_utf16(value, 100) if isinstance(value, str) else DEFAULT_DESIGN_NAME


Coordinate = number(ge=-500, le=500)
Point = tuple[Coordinate, Coordinate, Coordinate]


class ElectrodeDesign(BaseModel):
    """``eeg-electrode-design/1`` in Ernie native millimetres: 8 to 64 distinct points, one region label each.
    Other design fields are dropped."""
    model_config = ConfigDict(extra='ignore')
    schema_: Literal['eeg-electrode-design/1'] = Field(alias='schema')
    coordinate_system: Literal['ernie_native_mm']
    unit: Literal['mm']
    name: Annotated[str, BeforeValidator(_design_name)] = DEFAULT_DESIGN_NAME
    xyz_mm: Annotated[list[Point], Field(min_length=MIN_ELECTRODES, max_length=ELECTRODES)]
    region_indices: Annotated[list[JsInteger], Field(min_length=MIN_ELECTRODES, max_length=ELECTRODES)]

    @property
    def electrode_count(self) -> int:
        return len(self.xyz_mm)

    @model_validator(mode='after')
    def _geometry(self) -> ElectrodeDesign:
        count = self.electrode_count
        # Tuple equality treats -0 and 0 as equal, like Node's p.join(',').
        if len(set(self.xyz_mm)) != count:
            raise ValueError(COORDINATES if count == ELECTRODES else K_COORDINATES)
        if len(self.region_indices) != count:
            raise ValueError(region_labels_message(count))
        regions = len(set(self.region_indices))
        if regions not in (1, 2, 3, 4, 6) or any(not 0 <= v < regions for v in self.region_indices):
            raise ValueError(REGION_NUMBERING)
        counts = sorted((self.region_indices.count(i) for i in range(regions)), reverse=True)
        if count == ELECTRODES:
            if counts != [ELECTRODES // regions + int(i < ELECTRODES % regions) for i in range(regions)]:
                raise ValueError(BALANCED)
        elif counts[-1] < MIN_REGION_ELECTRODES:
            raise ValueError(K_REGION_SIZE)
        return self

    def check_spacing(self, spacing_mm: int | float) -> None:
        for p, q in combinations(self.xyz_mm, 2):
            if jsjson.hypot(*(a - b for a, b in zip(p, q))) < spacing_mm - 1e-7:
                raise ValueError(spacing_message(spacing_mm))

    def canonical(self) -> dict[str, Any]:
        return {
            'schema': self.schema_,
            'coordinate_system': self.coordinate_system,
            'unit': self.unit,
            'name': self.name,
            'xyz_mm': [list(p) for p in self.xyz_mm],
            'region_indices': list(self.region_indices),
        }


class DesignEvaluationRequest(BaseModel):
    """Body of ``POST /api/design-evaluation/jobs``. Unknown top-level fields are rejected."""
    model_config = ConfigDict(extra='forbid')
    action: Literal['evaluate', 'perturb']
    design: ElectrodeDesign
    radius_mm: Annotated[Literal[3, 6, 10], BeforeValidator(js_integer)]
    seed: integer(ge=0, le=9999)
    noise_model: NoiseModel | None = None
    conductivity_scenario: ConductivityScenario = None
    head_id: HeadId = None
    robustness: Robustness = None
    data_prior: DataPrior | None = None
    min_spacing_mm: MinSpacing = None
    # Plan 0006, slice 8: the metric plugins, sorted by id in the canonical form (``options.canonical_metrics``).
    extension_metrics: PluginMetrics = None

    @property
    def effective_noise_model(self):
        return None if isinstance(self.noise_model, IidNoise) else self.noise_model

    @model_validator(mode='after')
    def _combinations(self) -> DesignEvaluationRequest:
        if self.min_spacing_mm is None:
            self.design.check_spacing(DEFAULT_SPACING_MM)
        evaluate = self.action == 'evaluate'
        # Plan 0006, slices 7 and 8 (P1): a noise-model or metric plugin on Ernie's evaluation alone. As the service
        # reads it (``jobs.design_result._plugin_request``), a member of these given at all, even null or empty, is
        # out of a plugin's bounds.
        if (isinstance(self.noise_model, PluginNoise) or self.extension_metrics) and (not evaluate or any(
                name in self.model_fields_set for name in ('conductivity_scenario', 'head_id', 'robustness',
                                                           'data_prior'))):
            raise ValueError(PLUGIN_BOUNDS)
        if self.extension_metrics:
            canonical_metrics(self.extension_metrics)  # each metric once, at most PLUGIN_METRICS_LIMIT
        if self.conductivity_scenario and not evaluate:
            raise ValueError('电导率情景只用于坐标评价，不用于网格偏移')
        if self.head_id and (not evaluate or self.conductivity_scenario):
            raise ValueError('其他头模只用于坐标评价，且不与电导率情景同时使用')
        if self.robustness and (not evaluate or self.conductivity_scenario or self.head_id):
            raise ValueError('稳健性评价只用于Ernie名义头模上的坐标评价')
        if self.data_prior and (self.effective_noise_model or self.head_id):
            raise ValueError('数据先验已包含噪声结构，且只定义在Ernie头模上')
        # Plan 0005 slice 6: a K-point design takes standard/2 (standard/1 is refused), a 64-point one standard/1.
        if self.robustness and self.design.electrode_count < ELECTRODES and self.robustness != ROBUSTNESS_K:
            raise ValueError(K_ROBUSTNESS_PROTOCOL)
        if self.robustness and self.design.electrode_count == ELECTRODES and self.robustness != ROBUSTNESS_64:
            raise ValueError(UNSUPPORTED_ROBUSTNESS)
        if self.min_spacing_mm is not None:
            self.design.check_spacing(self.min_spacing_mm)
        return self

    @property
    def spacing_mm(self) -> int | float:
        """The layout's minimum electrode spacing: ``min_spacing_mm``, else 4."""
        return DEFAULT_SPACING_MM if self.min_spacing_mm is None else self.min_spacing_mm

    def canonical(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            'action': self.action,
            'design': self.design.canonical(),
            'radius_mm': self.radius_mm,
            'seed': self.seed,
        }
        if self.effective_noise_model:
            out['noise_model'] = self.effective_noise_model.canonical()
        if self.conductivity_scenario:
            out['conductivity_scenario'] = self.conductivity_scenario
        if self.head_id:
            out['head_id'] = self.head_id
        if self.robustness:
            out['robustness'] = self.robustness
        if self.data_prior:
            out['data_prior'] = self.data_prior.canonical()
        if self.min_spacing_mm is not None:
            out['min_spacing_mm'] = spacing_or_none(self.min_spacing_mm)
        if self.extension_metrics:
            out['extension_metrics'] = canonical_metrics(self.extension_metrics)
        return out


def normalize_design_request(raw: Any) -> dict[str, Any]:
    """Python counterpart of ``normalizeDesignRequest``; raises ``pydantic.ValidationError`` (a ValueError)."""
    return DesignEvaluationRequest.model_validate(raw).canonical()


def canonical_json(raw: Any) -> str:
    """``JSON.stringify(normalizeDesignRequest(raw))``."""
    return jsjson.stringify(normalize_design_request(raw))


def canonical_json_from_text(text: str) -> str:
    """``JSON.stringify(normalizeDesignRequest(JSON.parse(text)))``."""
    return canonical_json(jsjson.parse(text))
