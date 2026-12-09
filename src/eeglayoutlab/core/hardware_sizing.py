"""Multi-size S/M/L hardware tolerance & OpenSCAD 3D jig mirror (``webapp/lib/hardware-sizing.ts`` & ``hardware-cad-exports.ts``).

Pure Python floats, ``schemas.jsjson`` and ``core.jsmath`` only (no ``json``, no ``numpy``, no ``pydantic``),
preserving all 21 editable hardware parameters, honest provenance tracking, and byte-identical CSV, JSON,
and parametric OpenSCAD (``.scad``) exports.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any, Mapping, Optional, Sequence

from ..schemas import jsjson
from .head_personalization import (
    dimensions_from_circumference_and_ci,
    ernie_cranial_frame,
    morph_layout_to_subject,
)
from .jsmath import js_number, to_fixed

__all__ = [
    'HARDWARE_SIZING_SCHEMA',
    'DEFAULT_HARDWARE_PARAMETERS',
    'HARDWARE_PARAMETER_SOURCE_LABEL',
    'HARDWARE_PARAMETER_FIELDS',
    'HARDWARE_PARAMETER_GROUPS',
    'HARDWARE_GEOMETRY_PARAMETER_IDS',
    'HARDWARE_TIER_FACTOR_MESSAGE',
    'coerce_hardware_parameters',
    'hardware_parameter_value',
    'with_hardware_parameter',
    'is_example_hardware_parameter',
    'hardware_parameter_source',
    'hardware_parameter_sources',
    'changed_hardware_parameter_keys',
    'validate_hardware_parameters',
    'format_percentile_tag',
    'format_circumference_cm',
    'format_mount_limit_mm',
    'hardware_archetypes',
    'size_outline_scale',
    'classify_pod_mount',
    'pod_mount_label',
    'analyze_hardware_sizing',
    'hardware_parameter_record',
    'export_hardware_cad_csv',
    'export_hardware_cad_json',
    'hardware_cad_filename',
    'electrode_local_frame',
    'export_hardware_openscad',
]

HARDWARE_SIZING_SCHEMA = 'eeg-hardware-sizing-reference/1'
HARDWARE_TIER_FACTOR_MESSAGE = '三尺码覆盖系数须大于0且不超过1'

_BUILT_IN_DESIGN_NAMES_EN: dict[str, str] = {
    '当前电极布局': 'Current electrode layout',
    '12导前额+双耳周头戴参考示例': '12-ch Frontal + Bilateral Ear Headset Reference',
    '研究草稿布局': 'Study Draft Layout',
}

DEFAULT_HARDWARE_PARAMETERS: dict[str, Any] = {
    'rigid_pod': {'stroke_mm': 3.5, 'drift_mm': 2.5},
    'spring_plunger': {'stroke_mm': 9.0, 'drift_mm': 6.5},
    'sizes': {
        'S': {'percentile': 10, 'circumference_mm': 540, 'cephalic_index': 78.5, 'vertex_height_mm': 123.5},
        'M': {'percentile': 50, 'circumference_mm': 572, 'cephalic_index': 77.8, 'vertex_height_mm': 130.5},
        'L': {'percentile': 90, 'circumference_mm': 605, 'cephalic_index': 77.2, 'vertex_height_mm': 137.5},
    },
    'shapes': {
        'dolicho': {'cephalic_index': 72.8, 'vertex_height_mm': 131.5},
        'brachy': {'cephalic_index': 84.0, 'vertex_height_mm': 129.5},
    },
    'three_size_tier_factor': 0.34,
}

HARDWARE_PARAMETER_SOURCE_LABEL: dict[str, str] = {
    'example_values_no_published_source': '示例值，无公开来源',
    'partly_example_values_no_published_source': '部分为示例值，无公开来源',
    'user_values': '用户输入值',
}

_SIZE_RANGES: dict[str, dict[str, Any]] = {
    'percentile': {'unit': '', 'min': 1, 'max': 99, 'step': 1},
    'circumference_mm': {'unit': 'mm', 'min': 460, 'max': 680, 'step': 1},
    'cephalic_index': {'unit': '', 'min': 65, 'max': 95, 'step': 0.1},
    'vertex_height_mm': {'unit': 'mm', 'min': 100, 'max': 170, 'step': 0.5},
}
_SIZE_NAMES = {'S': 'S 码', 'M': 'M 码', 'L': 'L 码'}
_SHAPE_NAMES = {'dolicho': '长头型极值', 'brachy': '圆阔头型极值'}
_QUANTITY_NAMES = {
    'percentile': '百分位标签',
    'circumference_mm': '头围',
    'cephalic_index': ' CI',
    'vertex_height_mm': '颅顶高度',
}
_QUANTITY_KEYS = {
    'percentile': 'percentile_tag',
    'circumference_mm': 'circumference_mm',
    'cephalic_index': 'cephalic_index',
    'vertex_height_mm': 'vertex_height_mm',
}

HARDWARE_PARAMETER_FIELDS: tuple[dict[str, Any], ...] = (
    {'id': 'rigid_pod.stroke_mm', 'ts_id': 'rigidPod.strokeMm', 'name': '刚性壳体直装的法向行程上限',
     'key': 'rigid_pod_max_radial_stroke_mm', 'unit': 'mm', 'min': 0, 'max': 30, 'step': 0.1},
    {'id': 'rigid_pod.drift_mm', 'ts_id': 'rigidPod.driftMm', 'name': '刚性壳体直装的切向漂移上限',
     'key': 'rigid_pod_max_tangential_drift_mm', 'unit': 'mm', 'min': 0, 'max': 30, 'step': 0.1},
    {'id': 'spring_plunger.stroke_mm', 'ts_id': 'springPlunger.strokeMm', 'name': '弹性顶针的法向行程上限',
     'key': 'spring_plunger_max_radial_stroke_mm', 'unit': 'mm', 'min': 0, 'max': 30, 'step': 0.1},
    {'id': 'spring_plunger.drift_mm', 'ts_id': 'springPlunger.driftMm', 'name': '弹性顶针的切向漂移上限',
     'key': 'spring_plunger_max_tangential_drift_mm', 'unit': 'mm', 'min': 0, 'max': 30, 'step': 0.1},
    *(
        {
            'id': f'sizes.{sz}.{q}',
            'ts_id': f"sizes.{sz}.{({'percentile': 'percentile', 'circumference_mm': 'circumferenceMm', 'cephalic_index': 'cephalicIndex', 'vertex_height_mm': 'vertexHeightMm'})[q]}",
            'name': _SIZE_NAMES[sz] + _QUANTITY_NAMES[q],
            'key': f'{sz}_{_QUANTITY_KEYS[q]}',
            **_SIZE_RANGES[q],
        }
        for sz in ('S', 'M', 'L')
        for q in ('percentile', 'circumference_mm', 'cephalic_index', 'vertex_height_mm')
    ),
    *(
        {
            'id': f'shapes.{sh}.{q}',
            'ts_id': f"shapes.{sh}.{({'cephalic_index': 'cephalicIndex', 'vertex_height_mm': 'vertexHeightMm'})[q]}",
            'name': _SHAPE_NAMES[sh] + _QUANTITY_NAMES[q],
            'key': f'{sh}M_{_QUANTITY_KEYS[q]}',
            **_SIZE_RANGES[q],
        }
        for sh in ('dolicho', 'brachy')
        for q in ('cephalic_index', 'vertex_height_mm')
    ),
    {'id': 'three_size_tier_factor', 'ts_id': 'threeSizeTierFactor', 'name': '三尺码覆盖系数',
     'key': 'three_size_tier_factor', 'unit': '', 'min': 0, 'max': 1, 'step': 0.01},
)

_ALL_PARAMETER_IDS: tuple[str, ...] = tuple(f['id'] for f in HARDWARE_PARAMETER_FIELDS)
_TS_TO_SNAKE_ID: dict[str, str] = {f['ts_id']: f['id'] for f in HARDWARE_PARAMETER_FIELDS}
for _fid in _ALL_PARAMETER_IDS:
    _TS_TO_SNAKE_ID[_fid] = _fid

HARDWARE_PARAMETER_GROUPS: dict[str, tuple[str, ...]] = {
    'mount_limits': tuple(fid for fid in _ALL_PARAMETER_IDS if fid.startswith(('rigid_pod.', 'spring_plunger.'))),
    'sizes': tuple(fid for fid in _ALL_PARAMETER_IDS if fid.startswith(('sizes.', 'shapes.'))),
    'three_size_tier_factor': ('three_size_tier_factor',),
}

HARDWARE_GEOMETRY_PARAMETER_IDS: tuple[str, ...] = tuple(
    fid for fid in _ALL_PARAMETER_IDS
    if fid.startswith('shapes.') or fid == 'three_size_tier_factor'
    or (fid.startswith('sizes.') and not fid.endswith('.percentile'))
)

Point3 = list[float]


def _js_to_string(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is True:
        return 'true'
    if value is False:
        return 'false'
    if value is None:
        return 'null'
    if type(value).__name__ == '_Undefined' and repr(value) == 'undefined':
        return 'undefined'
    if jsjson.is_number(value):
        num = float(value)
        if math.isnan(num):
            return 'NaN'
        if math.isinf(num):
            return 'Infinity' if num > 0 else '-Infinity'
        return jsjson.number_to_string(num)
    return str(value)


def _same_value_zero_key(value: Any) -> tuple[Any, ...]:
    """ECMA-262 ``SameValueZero`` key for ``new Set(regionIndices).size``."""
    if isinstance(value, bool):
        return ('bool', value)
    if jsjson.is_number(value):
        fval = float(value)
        if math.isnan(fval):
            return ('nan',)
        return ('num', 0.0 if fval == 0.0 else fval)
    if isinstance(value, str):
        return ('str', value)
    if value is None:
        return ('null',)
    if type(value).__name__ == '_Undefined' and repr(value) == 'undefined':
        return ('undefined',)
    return ('obj', id(value))


def _canon_param_id(param_id: str) -> str:
    mapped = _TS_TO_SNAKE_ID.get(param_id)
    if mapped is None:
        raise KeyError(f'未知硬件参数编号: {param_id}')
    return mapped


def _pick(obj: Mapping[str, Any], snake: str, camel: str) -> Any:
    if snake in obj:
        return obj[snake]
    return obj.get(camel)


def _num_or_nan(val: Any) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return math.nan
    return float(val)


def coerce_hardware_parameters(raw: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """Normalizes a ``snake_case`` or TypeScript ``camelCase`` hardware parameter dict into canonical ``snake_case``."""
    if raw is None:
        return copy.deepcopy(DEFAULT_HARDWARE_PARAMETERS)
    if not isinstance(raw, Mapping):
        raise ValueError('硬件参数须为字典')

    rigid = _pick(raw, 'rigid_pod', 'rigidPod') or {}
    spring = _pick(raw, 'spring_plunger', 'springPlunger') or {}
    sizes = raw.get('sizes') or {}
    shapes = raw.get('shapes') or {}

    def _tier(group: str) -> dict[str, float]:
        t = sizes.get(group) or {}
        return {
            'percentile': _num_or_nan(t.get('percentile')),
            'circumference_mm': _num_or_nan(_pick(t, 'circumference_mm', 'circumferenceMm')),
            'cephalic_index': _num_or_nan(_pick(t, 'cephalic_index', 'cephalicIndex')),
            'vertex_height_mm': _num_or_nan(_pick(t, 'vertex_height_mm', 'vertexHeightMm')),
        }

    def _shape(name: str) -> dict[str, float]:
        s = shapes.get(name) or {}
        return {
            'cephalic_index': _num_or_nan(_pick(s, 'cephalic_index', 'cephalicIndex')),
            'vertex_height_mm': _num_or_nan(_pick(s, 'vertex_height_mm', 'vertexHeightMm')),
        }

    return {
        'rigid_pod': {
            'stroke_mm': _num_or_nan(_pick(rigid, 'stroke_mm', 'strokeMm')),
            'drift_mm': _num_or_nan(_pick(rigid, 'drift_mm', 'driftMm')),
        },
        'spring_plunger': {
            'stroke_mm': _num_or_nan(_pick(spring, 'stroke_mm', 'strokeMm')),
            'drift_mm': _num_or_nan(_pick(spring, 'drift_mm', 'driftMm')),
        },
        'sizes': {'S': _tier('S'), 'M': _tier('M'), 'L': _tier('L')},
        'shapes': {'dolicho': _shape('dolicho'), 'brachy': _shape('brachy')},
        'three_size_tier_factor': _num_or_nan(_pick(raw, 'three_size_tier_factor', 'threeSizeTierFactor')),
    }


def hardware_parameter_value(parameters: Mapping[str, Any], param_id: str) -> float:
    canon = _canon_param_id(param_id)
    cur: Any = coerce_hardware_parameters(parameters)
    for part in canon.split('.'):
        cur = cur[part]
    return float(cur)


def with_hardware_parameter(parameters: Mapping[str, Any], param_id: str, value: float) -> dict[str, Any]:
    canon = _canon_param_id(param_id)
    nxt = coerce_hardware_parameters(parameters)
    parts = canon.split('.')
    target: Any = nxt
    for part in parts[:-1]:
        target = target[part]
    target[parts[-1]] = _num_or_nan(value)
    return nxt


def is_example_hardware_parameter(parameters: Mapping[str, Any], param_id: str) -> bool:
    canon = _canon_param_id(param_id)
    return hardware_parameter_value(parameters, canon) == hardware_parameter_value(DEFAULT_HARDWARE_PARAMETERS, canon)


def hardware_parameter_source(
    parameters: Mapping[str, Any],
    ids: Sequence[str] = _ALL_PARAMETER_IDS,
) -> str:
    canon_ids = [_canon_param_id(i) for i in ids]
    norm_params = coerce_hardware_parameters(parameters)
    examples = sum(1 for cid in canon_ids if is_example_hardware_parameter(norm_params, cid))
    if examples == len(canon_ids):
        return 'example_values_no_published_source'
    return 'partly_example_values_no_published_source' if examples else 'user_values'


def hardware_parameter_sources(parameters: Mapping[str, Any]) -> dict[str, str]:
    norm_params = coerce_hardware_parameters(parameters)
    return {
        group: hardware_parameter_source(norm_params, group_ids)
        for group, group_ids in HARDWARE_PARAMETER_GROUPS.items()
    }


def changed_hardware_parameter_keys(parameters: Mapping[str, Any]) -> list[str]:
    norm_params = coerce_hardware_parameters(parameters)
    return [
        field['key']
        for field in HARDWARE_PARAMETER_FIELDS
        if not is_example_hardware_parameter(norm_params, field['id'])
    ]


def validate_hardware_parameters(parameters: Mapping[str, Any]) -> list[dict[str, Any]]:
    """``validateHardwareParameters`` returning ``[{fields, message}]`` in field order."""
    norm_params = coerce_hardware_parameters(parameters)
    problems: list[dict[str, Any]] = []
    finite: set[str] = set()

    for field in HARDWARE_PARAMETER_FIELDS:
        fid = field['id']
        val = hardware_parameter_value(norm_params, fid)
        if not math.isfinite(val):
            problems.append({'fields': [fid], 'message': f"{field['name']}须为有限数值"})
            continue
        finite.add(fid)
        if fid == 'three_size_tier_factor':
            if not (0.0 < val <= 1.0):
                problems.append({'fields': [fid], 'message': HARDWARE_TIER_FACTOR_MESSAGE})
        elif not (float(field['min']) <= val <= float(field['max'])):
            unit_suffix = f" {field['unit']}" if field['unit'] else ''
            problems.append({
                'fields': [fid],
                'message': f"{field['name']}须在{jsjson.number_to_string(field['min'])}–{jsjson.number_to_string(field['max'])}{unit_suffix}之间",
            })
        elif fid.endswith('.percentile') and not jsjson.is_integer(val):
            problems.append({'fields': [fid], 'message': f"{field['name']}须为整数"})

    def _order(message: str, *ids: str) -> None:
        if not all(i in finite for i in ids):
            return
        vals = [hardware_parameter_value(norm_params, i) for i in ids]
        if not all(idx == 0 or vals[idx - 1] < v for idx, v in enumerate(vals)):
            problems.append({'fields': list(ids), 'message': message})

    def _not_above(message: str, rigid_id: str, spring_id: str) -> None:
        if rigid_id in finite and spring_id in finite:
            if hardware_parameter_value(norm_params, rigid_id) > hardware_parameter_value(norm_params, spring_id):
                problems.append({'fields': [rigid_id, spring_id], 'message': message})

    _not_above('刚性壳体直装的法向行程上限不能高于弹性顶针的法向行程上限', 'rigid_pod.stroke_mm', 'spring_plunger.stroke_mm')
    _not_above('刚性壳体直装的切向漂移上限不能高于弹性顶针的切向漂移上限', 'rigid_pod.drift_mm', 'spring_plunger.drift_mm')
    _order('头围须满足 S 码 < M 码 < L 码', 'sizes.S.circumference_mm', 'sizes.M.circumference_mm', 'sizes.L.circumference_mm')
    _order('百分位标签须满足 S 码 < M 码 < L 码', 'sizes.S.percentile', 'sizes.M.percentile', 'sizes.L.percentile')
    _order('长头型极值 CI 须小于 M 码 CI', 'shapes.dolicho.cephalic_index', 'sizes.M.cephalic_index')
    _order('圆阔头型极值 CI 须大于 M 码 CI', 'sizes.M.cephalic_index', 'shapes.brachy.cephalic_index')
    return problems


def format_percentile_tag(value: float) -> str:
    return jsjson.number_to_string(value) if math.isfinite(float(value)) else '—'


def format_circumference_cm(mm: float) -> str:
    return to_fixed(float(mm) / 10.0, 1) if math.isfinite(float(mm)) else '—'


def _format_ci(value: float) -> str:
    return to_fixed(float(value), 1) if math.isfinite(float(value)) else '—'


def format_mount_limit_mm(mm: float) -> str:
    return jsjson.number_to_string(mm) if math.isfinite(float(mm)) else '—'


def hardware_archetypes(parameters: Optional[Mapping[str, Any]] = None) -> list[dict[str, Any]]:
    """Five cranial archetypes (S, M, L plus Dolicho and Brachy extremes at M circumference)."""
    norm_params = coerce_hardware_parameters(parameters)
    sizes = norm_params['sizes']
    shapes = norm_params['shapes']
    m_circ = sizes['M']['circumference_mm']

    def _size_arch(group: str, zh_name: str, tier: Mapping[str, float]) -> dict[str, Any]:
        ptag = format_percentile_tag(tier['percentile'])
        return {
            'id': f'size_{group}_p{ptag}',
            'size_group': group,
            'label': f"{group} {zh_name}（P{ptag} · 头围 {format_circumference_cm(tier['circumference_mm'])} cm）",
            'circumference_mm': tier['circumference_mm'],
            'cephalic_index': tier['cephalic_index'],
            'vertex_height_mm': tier['vertex_height_mm'],
        }

    def _shape_arch(arch_id: str, zh_name: str, extreme: Mapping[str, float]) -> dict[str, Any]:
        return {
            'id': arch_id,
            'size_group': 'M',
            'label': f"{zh_name}（头围 {format_circumference_cm(m_circ)} cm · CI {_format_ci(extreme['cephalic_index'])}）",
            'circumference_mm': m_circ,
            'cephalic_index': extreme['cephalic_index'],
            'vertex_height_mm': extreme['vertex_height_mm'],
        }

    return [
        _size_arch('S', '小码', sizes['S']),
        _size_arch('M', '中码', sizes['M']),
        _size_arch('L', '大码', sizes['L']),
        _shape_arch('shape_M_dolicho', '长头型极值', shapes['dolicho']),
        _shape_arch('shape_M_brachy', '圆阔头型极值', shapes['brachy']),
    ]


def size_outline_scale(parameters: Mapping[str, Any], group: str) -> dict[str, float]:
    norm_params = coerce_hardware_parameters(parameters)
    tier = norm_params['sizes'][group]
    base = DEFAULT_HARDWARE_PARAMETERS['sizes'][group]
    now = dimensions_from_circumference_and_ci(tier['circumference_mm'], tier['cephalic_index'])
    was = dimensions_from_circumference_and_ci(base['circumference_mm'], base['cephalic_index'])
    return {'x': now['breadth_mm'] / was['breadth_mm'], 'y': now['length_mm'] / was['length_mm']}


def classify_pod_mount(
    radial_stroke_mm: float,
    tangential_drift_mm: float,
    parameters: Optional[Mapping[str, Any]] = None,
) -> str:
    norm_params = coerce_hardware_parameters(parameters)
    rigid = norm_params['rigid_pod']
    spring = norm_params['spring_plunger']
    if radial_stroke_mm <= rigid['stroke_mm'] and tangential_drift_mm <= rigid['drift_mm']:
        return 'rigid_pod'
    if radial_stroke_mm <= spring['stroke_mm'] and tangential_drift_mm <= spring['drift_mm']:
        return 'spring_plunger'
    return 'slotted_rail'


def pod_mount_label(kind: str, parameters: Optional[Mapping[str, Any]] = None) -> str:
    norm_params = coerce_hardware_parameters(parameters)
    rigid = norm_params['rigid_pod']
    spring = norm_params['spring_plunger']
    if kind == 'rigid_pod':
        return f"刚性壳体直装（行程≤{format_mount_limit_mm(rigid['stroke_mm'])} mm且漂移≤{format_mount_limit_mm(rigid['drift_mm'])} mm）"
    if kind == 'spring_plunger':
        return f"弹性顶针/硅胶悬臂（行程≤{format_mount_limit_mm(spring['stroke_mm'])} mm且漂移≤{format_mount_limit_mm(spring['drift_mm'])} mm）"
    if kind == 'slotted_rail':
        return f"分档滑槽/可调悬臂（行程>{format_mount_limit_mm(spring['stroke_mm'])} mm或漂移>{format_mount_limit_mm(spring['drift_mm'])} mm）"
    raise ValueError(f'未知安装结构类型: {kind}')


def _sub(a: Sequence[float], b: Sequence[float]) -> Point3:
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm_sqrt(a: Sequence[float]) -> float:
    return math.sqrt(_dot(a, a))


def _cross(a: Sequence[float], b: Sequence[float]) -> Point3:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _outward_normal(p: Sequence[float], frame: Mapping[str, Any]) -> Point3:
    rel = _sub(p, frame['origin'])
    ex = frame['ex']
    ey = frame['ey']
    ez = frame['ez']
    lx = _dot(rel, ex)
    ly = _dot(rel, ey)
    lz = _dot(rel, ez)
    gx = lx / ((frame['breadth_mm'] / 2.0) ** 2 or 1.0)
    gy = ly / ((frame['length_mm'] / 2.0) ** 2 or 1.0)
    gz = lz / ((frame['vertex_height_mm'] ** 2) or 1.0)
    wx = ex[0] * gx + ey[0] * gy + ez[0] * gz
    wy = ex[1] * gx + ey[1] * gy + ez[1] * gz
    wz = ex[2] * gx + ey[2] * gy + ez[2] * gz
    length = jsjson.hypot(wx, wy, wz) or 1.0
    return [
        js_number(to_fixed(wx / length, 4)),
        js_number(to_fixed(wy / length, 4)),
        js_number(to_fixed(wz / length, 4)),
    ]


def analyze_hardware_sizing(
    template_xyz_mm: Sequence[Sequence[float]],
    region_indices: Sequence[Any],
    *,
    design_name: Optional[str] = '当前电极布局',
    sizing_mode: Optional[str] = 'three_size_sml',
    electrode_names: Optional[Sequence[Any]] = None,
    parameters: Optional[Mapping[str, Any]] = None,
    min_spacing_mm: Optional[float] = 4.0,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``analyzeHardwareSizing`` computing S/M/L coordinates, plunger strokes, tangential drifts, and mount recommendations."""
    if len(template_xyz_mm) < 2:
        raise ValueError('硬件尺码与公差分析至少需要2个电极坐标')

    norm_params = coerce_hardware_parameters(parameters)
    problems = validate_hardware_parameters(norm_params)
    if problems:
        raise ValueError(problems[0]['message'])

    resolved_design = '当前电极布局' if design_name is None else _js_to_string(design_name)
    resolved_mode: Any = 'three_size_sml' if sizing_mode is None else sizing_mode
    tier_factor = norm_params['three_size_tier_factor']
    req_spacing = 4.0 if min_spacing_mm is None else float(js_number(min_spacing_mm))
    archetypes = hardware_archetypes(norm_params)
    morphed = [
        morph_layout_to_subject(template_xyz_mm, region_indices, arch, electrode_names, req_spacing, root=root)
        for arch in archetypes
    ]
    res_s, res_m, res_l, res_dol, res_bra = morphed
    frame = ernie_cranial_frame(root)

    mount_counts: dict[str, int] = {'rigid_pod': 0, 'spring_plunger': 0, 'slotted_rail': 0}
    electrodes: list[dict[str, Any]] = []
    max_radial = 0.0
    sum_radial = 0.0
    max_tangential = 0.0
    max_cephalic = 0.0

    for i in range(len(template_xyz_mm)):
        p_s = res_s['rows'][i]['subject_mm']
        p_m = res_m['rows'][i]['subject_mm']
        p_l = res_l['rows'][i]['subject_mm']
        p_dol = res_dol['rows'][i]['subject_mm']
        p_bra = res_bra['rows'][i]['subject_mm']
        n_vec = _outward_normal(p_m, frame)

        if resolved_mode == 'one_size_universal':
            candidates = [p_s, p_m, p_l, p_dol, p_bra]
        else:
            candidates = [
                p_m,
                p_dol,
                p_bra,
                [
                    p_m[0] + (p_s[0] - p_m[0]) * tier_factor,
                    p_m[1] + (p_s[1] - p_m[1]) * tier_factor,
                    p_m[2] + (p_s[2] - p_m[2]) * tier_factor,
                ],
                [
                    p_m[0] + (p_l[0] - p_m[0]) * tier_factor,
                    p_m[1] + (p_l[1] - p_m[1]) * tier_factor,
                    p_m[2] + (p_l[2] - p_m[2]) * tier_factor,
                ],
            ]

        min_normal_proj = math.inf
        max_normal_proj = -math.inf
        peak_tangential = 0.0

        for c in candidates:
            diff = _sub(c, p_m)
            radial_proj = _dot(diff, n_vec)
            if radial_proj < min_normal_proj:
                min_normal_proj = radial_proj
            if radial_proj > max_normal_proj:
                max_normal_proj = radial_proj
            tang_vec = [
                diff[0] - radial_proj * n_vec[0],
                diff[1] - radial_proj * n_vec[1],
                diff[2] - radial_proj * n_vec[2],
            ]
            tang = _norm_sqrt(tang_vec)
            if tang > peak_tangential:
                peak_tangential = tang

        radial_stroke_mm = max_normal_proj - min_normal_proj
        tangential_drift_mm = peak_tangential
        s_to_l_span_mm = _norm_sqrt(_sub(p_l, p_s))
        cephalic_drift_mm = _norm_sqrt(_sub(p_bra, p_dol))
        mount_type = classify_pod_mount(radial_stroke_mm, tangential_drift_mm, norm_params)
        mount_counts[mount_type] += 1

        sum_radial += radial_stroke_mm
        if radial_stroke_mm > max_radial:
            max_radial = radial_stroke_mm
        if tangential_drift_mm > max_tangential:
            max_tangential = tangential_drift_mm
        if cephalic_drift_mm > max_cephalic:
            max_cephalic = cephalic_drift_mm

        electrodes.append({
            'index': i,
            'name': res_m['rows'][i]['name'],
            'region': res_m['rows'][i]['region'],
            'normal': n_vec,
            'coords_by_size_mm': {
                'S': p_s,
                'M': p_m,
                'L': p_l,
                'dolichoM': p_dol,
                'brachyM': p_bra,
            },
            'radial_stroke_mm': radial_stroke_mm,
            'tangential_drift_mm': tangential_drift_mm,
            's_to_l_span_mm': s_to_l_span_mm,
            'cephalic_drift_mm': cephalic_drift_mm,
            'mount_type': mount_type,
        })

    worst_min_spacing_mm = min(m['subject_min_spacing_mm'] for m in morphed)
    summary: dict[str, Any] = {
        'max_radial_stroke_mm': max_radial,
        'mean_radial_stroke_mm': sum_radial / len(electrodes),
        'max_tangential_drift_mm': max_tangential,
        'max_cephalic_drift_mm': max_cephalic,
        'worst_min_spacing_mm': worst_min_spacing_mm,
    }
    if req_spacing != 4.0:
        summary['required_min_spacing_mm'] = req_spacing
        summary['spacing_safe'] = worst_min_spacing_mm >= req_spacing - 1e-6
    summary['mount_counts'] = mount_counts

    return {
        'design_name': resolved_design,
        'sizing_mode': resolved_mode,
        'electrode_count': len(template_xyz_mm),
        'region_count': len({_same_value_zero_key(r) for r in region_indices}),
        'parameters': norm_params,
        'parameter_source': hardware_parameter_source(norm_params),
        'parameter_sources': hardware_parameter_sources(norm_params),
        'archetypes': archetypes,
        'electrodes': electrodes,
        'summary': summary,
    }


def hardware_parameter_record(report: Mapping[str, Any]) -> dict[str, Any]:
    """``hardwareParameterRecord`` structured provenance block for CSV/JSON/OpenSCAD exports."""
    p = coerce_hardware_parameters(report['parameters'])
    source = _js_to_string(_pick(report, 'parameter_source', 'parameterSource') or hardware_parameter_source(p))
    sources_raw = _pick(report, 'parameter_sources', 'parameterSources') or hardware_parameter_sources(p)

    def _tier(t: Mapping[str, float]) -> dict[str, Any]:
        return {
            'percentile_tag': int(t['percentile']) if jsjson.is_integer(t['percentile']) else t['percentile'],
            'circumference_mm': t['circumference_mm'],
            'cephalic_index': t['cephalic_index'],
            'vertex_height_mm': t['vertex_height_mm'],
        }

    def _shape(s: Mapping[str, float]) -> dict[str, Any]:
        return {
            'circumference_mm': p['sizes']['M']['circumference_mm'],
            'cephalic_index': s['cephalic_index'],
            'vertex_height_mm': s['vertex_height_mm'],
        }

    return {
        'source': source,
        'sources': {
            'mount_limits': _js_to_string(sources_raw['mount_limits']),
            'sizes': _js_to_string(sources_raw['sizes']),
            'three_size_tier_factor': _js_to_string(sources_raw['three_size_tier_factor']),
        },
        'changed_values': changed_hardware_parameter_keys(p),
        'mount_limits': {
            'rigid_pod': {
                'max_radial_stroke_mm': p['rigid_pod']['stroke_mm'],
                'max_tangential_drift_mm': p['rigid_pod']['drift_mm'],
            },
            'spring_plunger': {
                'max_radial_stroke_mm': p['spring_plunger']['stroke_mm'],
                'max_tangential_drift_mm': p['spring_plunger']['drift_mm'],
            },
        },
        'three_size_tier_factor': p['three_size_tier_factor'],
        'sizes': {
            'S': _tier(p['sizes']['S']),
            'M': _tier(p['sizes']['M']),
            'L': _tier(p['sizes']['L']),
            'dolichoM': _shape(p['shapes']['dolicho']),
            'brachyM': _shape(p['shapes']['brachy']),
        },
    }


def _csv_parameter_pairs(report: Mapping[str, Any]) -> str:
    record = hardware_parameter_record(report)
    pairs = [f"parameter_source={record['source']}"]
    for group, src in record['sources'].items():
        pairs.append(f'{group}_source={src}')
    changed = '|'.join(record['changed_values']) if record['changed_values'] else 'none'
    pairs.append(f'changed_values={changed}')
    for mount, limits in record['mount_limits'].items():
        for key, val in limits.items():
            pairs.append(f'{mount}_{key}={jsjson.number_to_string(val)}')
    pairs.append(f"three_size_tier_factor={jsjson.number_to_string(record['three_size_tier_factor'])}")
    for sz, values in record['sizes'].items():
        for key, val in values.items():
            pairs.append(f'{sz}_{key}={jsjson.number_to_string(val)}')
    return '; '.join(pairs)


def _csv_cell(value: Any) -> str:
    cell = _js_to_string(value)
    if any(ch in cell for ch in '",\r\n') or jsjson.js_trim(cell) != cell:
        return '"' + cell.replace('"', '""') + '"'
    return cell


def _sanitize_design(name: str) -> str:
    return ''.join(' ' if ch in '\r\n;' else ch for ch in name)


def export_hardware_cad_csv(report: Mapping[str, Any]) -> str:
    """``exportHardwareCadCsv`` byte-identical CSV writer."""
    design_name = _js_to_string(_pick(report, 'design_name', 'designName'))
    sizing_mode = _js_to_string(_pick(report, 'sizing_mode', 'sizingMode'))
    comment = (
        f"# schema={HARDWARE_SIZING_SCHEMA}; design={_sanitize_design(design_name)}; "
        f"sizing_mode={sizing_mode}; unit=mm; {_csv_parameter_pairs(report)}"
    )
    header = (
        'electrode,region,S_x_mm,S_y_mm,S_z_mm,M_x_mm,M_y_mm,M_z_mm,'
        'L_x_mm,L_y_mm,L_z_mm,normal_x,normal_y,normal_z,'
        'radial_stroke_mm,tangential_drift_mm,cephalic_drift_mm,mount_type'
    )
    lines = [comment, header]
    for e in report['electrodes']:
        coords = _pick(e, 'coords_by_size_mm', 'coordsBySizeMm')
        s_pt, m_pt, l_pt = coords['S'], coords['M'], coords['L']
        normal = e['normal']
        r_stroke = float(_pick(e, 'radial_stroke_mm', 'radialStrokeMm'))
        t_drift = float(_pick(e, 'tangential_drift_mm', 'tangentialDriftMm'))
        c_drift = float(_pick(e, 'cephalic_drift_mm', 'cephalicDriftMm'))
        m_type = _js_to_string(_pick(e, 'mount_type', 'mountType'))
        cells = [
            _csv_cell(e['name']),
            _csv_cell(e['region']),
            _csv_cell(to_fixed(float(s_pt[0]), 2)),
            _csv_cell(to_fixed(float(s_pt[1]), 2)),
            _csv_cell(to_fixed(float(s_pt[2]), 2)),
            _csv_cell(to_fixed(float(m_pt[0]), 2)),
            _csv_cell(to_fixed(float(m_pt[1]), 2)),
            _csv_cell(to_fixed(float(m_pt[2]), 2)),
            _csv_cell(to_fixed(float(l_pt[0]), 2)),
            _csv_cell(to_fixed(float(l_pt[1]), 2)),
            _csv_cell(to_fixed(float(l_pt[2]), 2)),
            _csv_cell(to_fixed(float(normal[0]), 4)),
            _csv_cell(to_fixed(float(normal[1]), 4)),
            _csv_cell(to_fixed(float(normal[2]), 4)),
            _csv_cell(to_fixed(r_stroke, 2)),
            _csv_cell(to_fixed(t_drift, 2)),
            _csv_cell(to_fixed(c_drift, 2)),
            _csv_cell(m_type),
        ]
        lines.append(','.join(cells))
    return '\n'.join(lines)


def _wire_archetype(arch: Mapping[str, Any]) -> dict[str, Any]:
    """Serializes an archetype with TypeScript's ``camelCase`` JSON keys for byte-for-byte ``eeg-hardware-sizing-reference/1`` parity."""
    return {
        'id': _js_to_string(arch['id']),
        'sizeGroup': _js_to_string(_pick(arch, 'size_group', 'sizeGroup')),
        'label': _js_to_string(arch['label']),
        'circumferenceMm': float(_pick(arch, 'circumference_mm', 'circumferenceMm')),
        'cephalicIndex': float(_pick(arch, 'cephalic_index', 'cephalicIndex')),
        'vertexHeightMm': float(_pick(arch, 'vertex_height_mm', 'vertexHeightMm')),
    }


def export_hardware_cad_json(report: Mapping[str, Any]) -> str:
    """``exportHardwareCadJson`` byte-identical JSON writer."""
    design_name = _pick(report, 'design_name', 'designName')
    sizing_mode = _pick(report, 'sizing_mode', 'sizingMode')
    elec_count = int(_pick(report, 'electrode_count', 'electrodeCount'))
    reg_count = int(_pick(report, 'region_count', 'regionCount'))
    raw_sum = report['summary']

    max_rad = float(_pick(raw_sum, 'max_radial_stroke_mm', 'maxRadialStrokeMm'))
    mean_rad = float(_pick(raw_sum, 'mean_radial_stroke_mm', 'meanRadialStrokeMm'))
    max_tang = float(_pick(raw_sum, 'max_tangential_drift_mm', 'maxTangentialDriftMm'))
    max_ceph = float(_pick(raw_sum, 'max_cephalic_drift_mm', 'maxCephalicDriftMm'))
    worst_sp = float(_pick(raw_sum, 'worst_min_spacing_mm', 'worstMinSpacingMm'))
    req_sp = _pick(raw_sum, 'required_min_spacing_mm', 'requiredMinSpacingMm')
    sp_safe = _pick(raw_sum, 'spacing_safe', 'spacingSafe')
    m_counts = _pick(raw_sum, 'mount_counts', 'mountCounts')

    summary_out: dict[str, Any] = {
        'max_radial_stroke_mm': js_number(to_fixed(max_rad, 3)),
        'mean_radial_stroke_mm': js_number(to_fixed(mean_rad, 3)),
        'max_tangential_drift_mm': js_number(to_fixed(max_tang, 3)),
        'max_cephalic_drift_mm': js_number(to_fixed(max_ceph, 3)),
        'worst_min_spacing_mm': js_number(to_fixed(worst_sp, 3)),
    }
    if req_sp is not None:
        summary_out['required_min_spacing_mm'] = js_number(to_fixed(float(req_sp), 3))
        summary_out['spacing_safe'] = bool(sp_safe)
    summary_out['mount_counts'] = {
        'rigid_pod': int(m_counts['rigid_pod']),
        'spring_plunger': int(m_counts['spring_plunger']),
        'slotted_rail': int(m_counts['slotted_rail']),
    }

    electrodes_out = []
    for e in report['electrodes']:
        coords = _pick(e, 'coords_by_size_mm', 'coordsBySizeMm')
        electrodes_out.append({
            'electrode': e['name'],
            'region': e['region'],
            'normal_unit': [float(v) for v in e['normal']],
            'coordinates_mm': {
                'S': [float(v) for v in coords['S']],
                'M': [float(v) for v in coords['M']],
                'L': [float(v) for v in coords['L']],
                'dolichoM': [float(v) for v in coords['dolichoM']],
                'brachyM': [float(v) for v in coords['brachyM']],
            },
            'radial_stroke_mm': js_number(to_fixed(float(_pick(e, 'radial_stroke_mm', 'radialStrokeMm')), 3)),
            'tangential_drift_mm': js_number(to_fixed(float(_pick(e, 'tangential_drift_mm', 'tangentialDriftMm')), 3)),
            's_to_l_span_mm': js_number(to_fixed(float(_pick(e, 's_to_l_span_mm', 'sToLSpanMm')), 3)),
            'cephalic_drift_mm': js_number(to_fixed(float(_pick(e, 'cephalic_drift_mm', 'cephalicDriftMm')), 3)),
            'recommended_mount': _pick(e, 'mount_type', 'mountType'),
        })

    doc = {
        'schema': HARDWARE_SIZING_SCHEMA,
        'design_name': design_name,
        'sizing_mode': sizing_mode,
        'electrode_count': elec_count,
        'region_count': reg_count,
        'parameters': hardware_parameter_record(report),
        'archetypes': [_wire_archetype(a) for a in report['archetypes']],
        'summary': summary_out,
        'electrodes': electrodes_out,
    }
    return jsjson.stringify(doc, indent=2)


def hardware_cad_filename(sizing_mode: str, kind: str) -> str:
    """``hardwareCadFilename`` from ``webapp/lib/hardware-cad-exports.ts``."""
    mode_text = _js_to_string(sizing_mode)
    kind_text = _js_to_string(kind)
    if kind_text == 'scad':
        return f'eeg-hardware-jig-{mode_text}.scad'
    return f'eeg-hardware-envelope-{mode_text}.{kind_text}'


def _normalize_vec(v: Sequence[float], fallback: Sequence[float]) -> Point3:
    length = jsjson.hypot(v[0], v[1], v[2])
    if length > 1e-9:
        return [v[0] / length, v[1] / length, v[2] / length]
    return [float(fallback[0]), float(fallback[1]), float(fallback[2])]


def electrode_local_frame(
    electrode: Mapping[str, Any],
    report: Mapping[str, Any],
    *,
    root: Optional[str] = None,
) -> dict[str, Point3]:
    """``electrodeLocalFrame`` deterministic right-handed orthonormal basis ``[tangent, binormal, normal]`` (``det = +1``)."""
    frame = ernie_cranial_frame(root)
    n_unit = _normalize_vec(electrode['normal'], frame['ez'])
    coords = _pick(electrode, 'coords_by_size_mm', 'coordsBySizeMm')
    p_s, p_m, p_l, p_dol, p_bra = coords['S'], coords['M'], coords['L'], coords['dolichoM'], coords['brachyM']

    norm_params = coerce_hardware_parameters(report['parameters'])
    tier_factor = norm_params['three_size_tier_factor']
    sizing_mode = _pick(report, 'sizing_mode', 'sizingMode')

    if sizing_mode == 'one_size_universal':
        candidates = [p_s, p_m, p_l, p_dol, p_bra]
    else:
        candidates = [
            p_m,
            p_dol,
            p_bra,
            [
                p_m[0] + (p_s[0] - p_m[0]) * tier_factor,
                p_m[1] + (p_s[1] - p_m[1]) * tier_factor,
                p_m[2] + (p_s[2] - p_m[2]) * tier_factor,
            ],
            [
                p_m[0] + (p_l[0] - p_m[0]) * tier_factor,
                p_m[1] + (p_l[1] - p_m[1]) * tier_factor,
                p_m[2] + (p_l[2] - p_m[2]) * tier_factor,
            ],
        ]

    best_tang_vec: Point3 = [0.0, 0.0, 0.0]
    best_tang_len = 0.0
    for c in candidates:
        diff = _sub(c, p_m)
        radial_proj = _dot(diff, n_unit)
        tang_vec = [
            diff[0] - radial_proj * n_unit[0],
            diff[1] - radial_proj * n_unit[1],
            diff[2] - radial_proj * n_unit[2],
        ]
        length = jsjson.hypot(tang_vec[0], tang_vec[1], tang_vec[2])
        if length > best_tang_len:
            best_tang_len = length
            best_tang_vec = tang_vec

    if best_tang_len > 1e-6:
        t_unit = [
            best_tang_vec[0] / best_tang_len,
            best_tang_vec[1] / best_tang_len,
            best_tang_vec[2] / best_tang_len,
        ]
    else:
        ref_axis = frame['ey'] if abs(_dot(frame['ey'], n_unit)) < 0.9 else frame['ex']
        proj = _dot(ref_axis, n_unit)
        ortho = [
            ref_axis[0] - proj * n_unit[0],
            ref_axis[1] - proj * n_unit[1],
            ref_axis[2] - proj * n_unit[2],
        ]
        t_unit = _normalize_vec(ortho, [1.0, 0.0, 0.0])

    t_clean_raw = [
        t_unit[0] - _dot(t_unit, n_unit) * n_unit[0],
        t_unit[1] - _dot(t_unit, n_unit) * n_unit[1],
        t_unit[2] - _dot(t_unit, n_unit) * n_unit[2],
    ]
    tangent = _normalize_vec(t_clean_raw, t_unit)
    binormal = _normalize_vec(_cross(n_unit, tangent), [0.0, 1.0, 0.0])
    return {'tangent': tangent, 'binormal': binormal, 'normal': n_unit}


def _scad_comment_text(text: Any) -> str:
    return jsjson.js_trim(re.sub(r'[\r\n]+', ' ', _js_to_string(text)))


def _scad_string(text: Any) -> str:
    safe = _js_to_string(text).replace('\\', '\\\\').replace('"', '\\"')
    safe = re.sub(r'[\r\n\t]+', ' ', safe)
    return f'"{safe}"'


def _fmt_coord(p: Sequence[float], digits: int = 3) -> str:
    return f'[{to_fixed(float(p[0]), digits)}, {to_fixed(float(p[1]), digits)}, {to_fixed(float(p[2]), digits)}]'


def _localize_builtin_design_name(design_name: str, locale: str) -> str:
    if locale == 'en' and design_name in _BUILT_IN_DESIGN_NAMES_EN:
        return _BUILT_IN_DESIGN_NAMES_EN[design_name]
    return design_name


def export_hardware_openscad(
    report: Mapping[str, Any],
    locale: str = 'zh-CN',
    *,
    root: Optional[str] = None,
) -> str:
    """``exportHardwareOpenScad`` byte-identical parametric OpenSCAD 3D jig script writer."""
    record = hardware_parameter_record(report)
    changed_text = '|'.join(record['changed_values']) if record['changed_values'] else 'none'
    norm_params = coerce_hardware_parameters(report['parameters'])

    tier_radii = []
    for sz in ('S', 'M', 'L'):
        tier = norm_params['sizes'][sz]
        dims = dimensions_from_circumference_and_ci(tier['circumference_mm'], tier['cephalic_index'])
        tier_radii.append({
            'size': sz,
            'rx': jsjson.number_to_string(js_number(to_fixed(dims['breadth_mm'] / 2.0, 3))),
            'ry': jsjson.number_to_string(js_number(to_fixed(dims['length_mm'] / 2.0, 3))),
            'rz': jsjson.number_to_string(js_number(to_fixed(tier['vertex_height_mm'], 3))),
        })

    provenance_notice = (
        '// Parameter provenance: all 21 mount-threshold, S/M/L size, and tier-factor parameters are user-supplied values.'
        if record['source'] == 'user_values'
        else '// IMPORTANT: Some or all hardware parameters below use built-in example values with NO published device or population source. Replace with measured hardware tolerances before production tooling.'
    )

    param_pairs: list[str] = []
    for mount, limits in record['mount_limits'].items():
        for k, v in limits.items():
            param_pairs.append(f'{mount}_{k}={jsjson.number_to_string(v)}')
    param_pairs.append(f"three_size_tier_factor={jsjson.number_to_string(record['three_size_tier_factor'])}")
    for sz, values in record['sizes'].items():
        for k, v in values.items():
            param_pairs.append(f'{sz}_{k}={jsjson.number_to_string(v)}')

    frame = ernie_cranial_frame(root)
    raw_design_name = _js_to_string(_pick(report, 'design_name', 'designName'))
    design_name = _localize_builtin_design_name(raw_design_name, locale)
    sizing_mode = _js_to_string(_pick(report, 'sizing_mode', 'sizingMode'))
    elec_count = int(_pick(report, 'electrode_count', 'electrodeCount'))
    reg_count = int(_pick(report, 'region_count', 'regionCount'))
    raw_sum = report['summary']
    max_rad = float(_pick(raw_sum, 'max_radial_stroke_mm', 'maxRadialStrokeMm'))
    max_tang = float(_pick(raw_sum, 'max_tangential_drift_mm', 'maxTangentialDriftMm'))
    worst_sp = float(_pick(raw_sum, 'worst_min_spacing_mm', 'worstMinSpacingMm'))
    m_counts = _pick(raw_sum, 'mount_counts', 'mountCounts')

    electrode_rows: list[str] = []
    for e in report['electrodes']:
        loc = electrode_local_frame(e, report, root=root)
        coords = _pick(e, 'coords_by_size_mm', 'coordsBySizeMm')
        r_stroke = float(_pick(e, 'radial_stroke_mm', 'radialStrokeMm'))
        t_drift = float(_pick(e, 'tangential_drift_mm', 'tangentialDriftMm'))
        m_type = _pick(e, 'mount_type', 'mountType')
        reg_text = _js_to_string(e['region'])
        electrode_rows.append(
            f"  [{int(e['index'])}, {_scad_string(e['name'])}, {reg_text}, {_scad_string(m_type)}, "
            f"{_fmt_coord(coords['S'], 3)}, {_fmt_coord(coords['M'], 3)}, {_fmt_coord(coords['L'], 3)}, "
            f"{_fmt_coord(loc['tangent'], 6)}, {_fmt_coord(loc['binormal'], 6)}, {_fmt_coord(loc['normal'], 6)}, "
            f"{to_fixed(r_stroke, 3)}, {to_fixed(t_drift, 3)}]"
        )

    lines = [
        '// EEG Layout Lab - Parametric Wearable Sensor Mounting Jig (.scad)',
        f'// schema={HARDWARE_SIZING_SCHEMA}',
        f'// design={_scad_comment_text(design_name)}; sizing_mode={sizing_mode}; electrode_count={elec_count}; region_count={reg_count}; unit=mm',
        f"// parameter_source={record['source']}; mount_limits_source={record['sources']['mount_limits']}; sizes_source={record['sources']['sizes']}; three_size_tier_factor_source={record['sources']['three_size_tier_factor']}",
        f'// changed_values={changed_text}',
        provenance_notice,
        f"// parameters: {'; '.join(param_pairs)}",
        f"// summary: max_radial_stroke_mm={to_fixed(max_rad, 3)}; max_tangential_drift_mm={to_fixed(max_tang, 3)}; worst_min_spacing_mm={to_fixed(worst_sp, 3)}; rigid_pod={int(m_counts['rigid_pod'])}; spring_plunger={int(m_counts['spring_plunger'])}; slotted_rail={int(m_counts['slotted_rail'])}",
        '',
        '/* [Jig Configuration] */',
        '// Active shell size coordinates ("S", "M", or "L")',
        'shell_size = "M"; // ["S", "M", "L"]',
        '// Sensor plunger / lead guide bore diameter (mm)',
        'plunger_bore_d = 4.2; // [2.0:0.1:12.0]',
        '// Minimum structural wall thickness around bores and slots (mm)',
        'boss_wall_mm = 2.0; // [1.0:0.1:6.0]',
        '// Extra spring preload clearance added to required radial stroke (mm)',
        'extra_preload_mm = 1.5; // [0.0:0.1:8.0]',
        '// Raised 3D channel label extrusion thickness (mm)',
        'label_height_mm = 0.8; // [0.4:0.1:2.0]',
        '// Circular facet resolution',
        '$fn = 36; // [16:4:96]',
        '',
        '/* [Reference Overlays (F5 preview only; excluded from F6 STL)] */',
        'show_reference_head = true;',
        'show_travel_spans = true;',
        'show_labels = true;',
        '',
        '/* [Embedded Cranial Frame & Electrode Geometry] */',
        f"CRANIAL_ORIGIN = {_fmt_coord(frame['origin'], 4)};",
        f"CRANIAL_EX = {_fmt_coord(frame['ex'], 6)};",
        f"CRANIAL_EY = {_fmt_coord(frame['ey'], 6)};",
        f"CRANIAL_EZ = {_fmt_coord(frame['ez'], 6)};",
        f"SHELL_RADII_S = [{tier_radii[0]['rx']}, {tier_radii[0]['ry']}, {tier_radii[0]['rz']}];",
        f"SHELL_RADII_M = [{tier_radii[1]['rx']}, {tier_radii[1]['ry']}, {tier_radii[1]['rz']}];",
        f"SHELL_RADII_L = [{tier_radii[2]['rx']}, {tier_radii[2]['ry']}, {tier_radii[2]['rz']}];",
        '',
        '// Each row: [index, name, region, mount_type, pS, pM, pL, tangent_x, binormal_y, normal_z, radial_stroke_mm, tangential_drift_mm]',
        'ELECTRODES = [',
        ',\n'.join(electrode_rows),
        '];',
        '',
        'function select_shell_point(e, size) =',
        '  size == "S" ? e[4] : (size == "L" ? e[6] : e[5]);',
        '',
        'function select_shell_radii(size) =',
        '  size == "S" ? SHELL_RADII_S : (size == "L" ? SHELL_RADII_L : SHELL_RADII_M);',
        '',
        'function frame_matrix(t, b, n, p) = [',
        '  [t[0], b[0], n[0], p[0]],',
        '  [t[1], b[1], n[1], p[1]],',
        '  [t[2], b[2], n[2], p[2]],',
        '  [0,    0,    0,    1   ]',
        '];',
        '',
        'module boss_label_tag(label_text, outer_r, z_pos) {',
        '  if (show_labels && len(label_text) > 0) {',
        '    tag_w = max(4.4, len(label_text) * 2.2 + 1.2);',
        '    translate([0, 0, z_pos]) {',
        '      hull() {',
        '        cylinder(h = 1.0, r = outer_r + 0.4);',
        '        translate([-tag_w / 2, outer_r + 0.4, 0])',
        '          cube([tag_w, 3.6, 1.0]);',
        '      }',
        '      translate([0, outer_r + 0.6, 0.95])',
        '        linear_extrude(height = label_height_mm + 0.05)',
        '          text(label_text, size = 2.6, halign = "center", valign = "bottom", font = "Liberation Sans:style=Bold");',
        '    }',
        '  }',
        '}',
        '',
        'module rigid_pod_boss(stroke_mm, label_text) {',
        '  outer_d = plunger_bore_d + 2 * boss_wall_mm;',
        '  height_mm = max(6.0, stroke_mm + extra_preload_mm + 3.0);',
        '  difference() {',
        '    union() {',
        '      cylinder(h = height_mm, d = outer_d);',
        '      cylinder(h = 1.6, d = outer_d + 1.6);',
        '      boss_label_tag(label_text, outer_d / 2, 0);',
        '    }',
        '    translate([0, 0, -0.05])',
        '      cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
        '  }',
        '}',
        '',
        'module spring_plunger_boss(stroke_mm, label_text) {',
        '  outer_d = plunger_bore_d + 2 * boss_wall_mm + 1.2;',
        '  spring_pocket_d = plunger_bore_d + 1.2;',
        '  height_mm = max(10.0, stroke_mm + extra_preload_mm + 5.0);',
        '  guide_floor_mm = 2.6;',
        '  difference() {',
        '    union() {',
        '      cylinder(h = height_mm, d = outer_d);',
        '      cylinder(h = 2.0, d = outer_d + 2.0);',
        '      translate([0, 0, height_mm - 1.8])',
        '        cylinder(h = 1.8, d = outer_d + 1.0);',
        '      boss_label_tag(label_text, outer_d / 2, 0);',
        '    }',
        '    translate([0, 0, -0.05])',
        '      cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
        '    translate([0, 0, guide_floor_mm])',
        '      cylinder(h = height_mm - guide_floor_mm + 0.05, d = spring_pocket_d);',
        '  }',
        '}',
        '',
        'module slotted_rail_boss(stroke_mm, drift_mm, label_text) {',
        '  slot_half = max(2.0, drift_mm);',
        '  outer_d = plunger_bore_d + 2 * boss_wall_mm + 1.2;',
        '  height_mm = max(10.0, stroke_mm + extra_preload_mm + 5.0);',
        '  difference() {',
        '    union() {',
        '      hull() {',
        '        translate([-slot_half, 0, 0]) cylinder(h = height_mm, d = outer_d);',
        '        translate([ slot_half, 0, 0]) cylinder(h = height_mm, d = outer_d);',
        '      }',
        '      hull() {',
        '        translate([-slot_half, 0, 0]) cylinder(h = 2.0, d = outer_d + 2.0);',
        '        translate([ slot_half, 0, 0]) cylinder(h = 2.0, d = outer_d + 2.0);',
        '      }',
        '      boss_label_tag(label_text, outer_d / 2, 0);',
        '    }',
        '    hull() {',
        '      translate([-slot_half, 0, -0.05]) cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
        '      translate([ slot_half, 0, -0.05]) cylinder(h = height_mm + 0.1, d = plunger_bore_d);',
        '    }',
        '  }',
        '}',
        '',
        'module reference_cranial_ellipsoid(size) {',
        '  radii = select_shell_radii(size);',
        '  %color([0.35, 0.58, 0.92, 0.18])',
        '    multmatrix(frame_matrix(CRANIAL_EX, CRANIAL_EY, CRANIAL_EZ, CRANIAL_ORIGIN))',
        '      scale([radii[0] / 50, radii[1] / 50, radii[2] / 50])',
        '        sphere(r = 50);',
        '}',
        '',
        'module reference_travel_span(p_s, p_l) {',
        '  %color([0.96, 0.62, 0.04, 0.55])',
        '    hull() {',
        '      translate(p_s) sphere(d = 1.6);',
        '      translate(p_l) sphere(d = 1.6);',
        '    }',
        '}',
        '',
        'module wearable_sensor_jig() {',
        '  if (show_reference_head) {',
        '    reference_cranial_ellipsoid(shell_size);',
        '  }',
        '  for (e = ELECTRODES) {',
        '    mount_kind = e[3];',
        '    pos = select_shell_point(e, shell_size);',
        '    if (show_travel_spans) {',
        '      reference_travel_span(e[4], e[6]);',
        '    }',
        '    multmatrix(frame_matrix(e[7], e[8], e[9], pos)) {',
        '      if (mount_kind == "rigid_pod") {',
        '        color([0.09, 0.50, 0.24]) rigid_pod_boss(e[10], e[1]);',
        '      } else if (mount_kind == "spring_plunger") {',
        '        color([0.15, 0.39, 0.92]) spring_plunger_boss(e[10], e[1]);',
        '      } else {',
        '        color([0.85, 0.47, 0.02]) slotted_rail_boss(e[10], e[11], e[1]);',
        '      }',
        '    }',
        '  }',
        '}',
        '',
        'wearable_sensor_jig();',
    ]
    return '\n'.join(lines) + '\n'
