"""Sizes and tolerances of the hardware that carries a layout (``webapp/lib/hardware-sizing.ts``, and
``electrodeLocalFrame`` of ``hardware-cad-exports.ts``): the 21 editable hardware parameters with their sources
and checks, the five head archetypes, the S/M/L coordinates of each electrode with its radial stroke, tangential
drift and mount, and the local frame of an electrode.

Numbers, a layout and the parsed Ernie-MNI ``mapping`` in, a report out, in the interface's order of operations.
No file and no root: the CAD CSV, JSON and OpenSCAD of a report are ``eeglayoutlab.adapters.formats.hardware_cad``.
"""
from __future__ import annotations

import copy
import math
from typing import Any, Mapping, Optional, Sequence

from ...schemas import jsjson
from ..jsmath import js_number, to_fixed
from .personalization import dimensions_from_circumference_and_ci, ernie_cranial_frame, morph_layout_to_subject

__all__ = [
    'HARDWARE_SIZING_SCHEMA', 'DEFAULT_HARDWARE_PARAMETERS', 'HARDWARE_PARAMETER_SOURCE_LABEL',
    'HARDWARE_PARAMETER_FIELDS', 'HARDWARE_PARAMETER_GROUPS', 'HARDWARE_GEOMETRY_PARAMETER_IDS',
    'HARDWARE_TIER_FACTOR_MESSAGE', 'coerce_hardware_parameters', 'hardware_parameter_value',
    'with_hardware_parameter', 'is_example_hardware_parameter', 'hardware_parameter_source',
    'hardware_parameter_sources', 'changed_hardware_parameter_keys', 'validate_hardware_parameters',
    'format_percentile_tag', 'format_circumference_cm', 'format_mount_limit_mm', 'hardware_archetypes',
    'size_outline_scale', 'classify_pod_mount', 'pod_mount_label', 'analyze_hardware_sizing',
    'hardware_parameter_record', 'electrode_local_frame',
]

HARDWARE_SIZING_SCHEMA = 'eeg-hardware-sizing-reference/1'
HARDWARE_TIER_FACTOR_MESSAGE = '三尺码覆盖系数须大于0且不超过1'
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
    mapping: Mapping[str, Any],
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
        morph_layout_to_subject(template_xyz_mm, region_indices, arch, electrode_names, req_spacing, mapping=mapping)
        for arch in archetypes
    ]
    res_s, res_m, res_l, res_dol, res_bra = morphed
    frame = ernie_cranial_frame(mapping)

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


def _normalize_vec(v: Sequence[float], fallback: Sequence[float]) -> Point3:
    length = jsjson.hypot(v[0], v[1], v[2])
    if length > 1e-9:
        return [v[0] / length, v[1] / length, v[2] / length]
    return [float(fallback[0]), float(fallback[1]), float(fallback[2])]


def electrode_local_frame(
    electrode: Mapping[str, Any],
    report: Mapping[str, Any],
    *,
    mapping: Mapping[str, Any],
) -> dict[str, Point3]:
    """``electrodeLocalFrame`` deterministic right-handed orthonormal basis ``[tangent, binormal, normal]`` (``det = +1``)."""
    frame = ernie_cranial_frame(mapping)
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
