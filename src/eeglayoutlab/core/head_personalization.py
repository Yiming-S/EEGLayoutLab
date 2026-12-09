"""Anthropometric & dual-view photo head personalization mirror (``webapp/lib/head-personalization.ts``).

Pure Python floats, ``schemas.jsjson`` and ``core.jsmath`` only (no ``json``, no ``numpy``, no ``pydantic``),
producing byte-identical ``eeg-personalized-montage/1`` CSV and JSON exports to the TypeScript implementation.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Optional, Sequence

from ..schemas import jsjson
from .ernie_mni import load_mapping
from .jsmath import js_number, to_fixed

__all__ = [
    'PERSONALIZED_MONTAGE_SCHEMA',
    'STANDARD64_EQUATOR',
    'PHOTO_FRONT_CROWN_BELOW_TRAGI',
    'PHOTO_SIDE_CROWN_BELOW_TRAGUS',
    'equator_measurements',
    'ernie_head_measurements',
    'ellipse_circumference_mm',
    'dimensions_from_circumference_and_ci',
    'ernie_cranial_frame',
    'ernie_fit_reference',
    'photo_nasion_inion_per_fit_length',
    'classify_cephalic_index',
    'cephalic_class_label',
    'subject_head_presets',
    'calibrate_from_photo_landmarks',
    'morph_layout_to_subject',
    'export_personalized_montage_csv',
    'export_personalized_montage_json',
]

PERSONALIZED_MONTAGE_SCHEMA = 'eeg-personalized-montage/1'

STANDARD64_EQUATOR: tuple[str, ...] = (
    'Fpz', 'Fp2', 'AF8', 'F8', 'FT8', 'T8', 'TP8', 'P8', 'PO8', 'O2',
    'Oz', 'O1', 'PO7', 'P7', 'TP7', 'T7', 'FT7', 'F7', 'AF7', 'Fp1',
)

PHOTO_FRONT_CROWN_BELOW_TRAGI = '正视图中颅顶最高点须位于双耳屏连线上方，请检查正视图标志点'
PHOTO_SIDE_CROWN_BELOW_TRAGUS = '侧视图中颅顶最高点须位于耳屏上方，请检查侧视图标志点'

Point3 = list[float]

_FRAME_MEMO: dict[int, dict[str, Any]] = {}


def _is_finite_num(value: Any) -> bool:
    return jsjson.is_number(value) and math.isfinite(float(value))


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


def _point3(raw: Any, message: str = '坐标必须是有限的三维数值') -> Point3:
    if not isinstance(raw, (list, tuple)) or len(raw) != 3 or not all(_is_finite_num(v) for v in raw):
        raise ValueError(message)
    return [float(raw[0]), float(raw[1]), float(raw[2])]


def _point2(raw: Any, message: str = '照片标志点须为二维归一化坐标') -> tuple[float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2 or not all(_is_finite_num(v) for v in raw):
        raise ValueError(message)
    return (float(raw[0]), float(raw[1]))


def _sub(a: Sequence[float], b: Sequence[float]) -> Point3:
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _add(a: Sequence[float], b: Sequence[float]) -> Point3:
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a: Sequence[float]) -> float:
    return math.sqrt(_dot(a, a))


def _scale_vec(a: Sequence[float], s: float) -> Point3:
    return [a[0] * s, a[1] * s, a[2] * s]


def _cross(a: Sequence[float], b: Sequence[float]) -> Point3:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _pick_field(mapping_obj: Mapping[str, Any], snake: str, camel: str) -> Any:
    if snake in mapping_obj:
        return mapping_obj[snake]
    return mapping_obj.get(camel)


def equator_measurements(
    names: Sequence[str],
    xyz: Sequence[Sequence[float]],
) -> Optional[dict[str, float]]:
    """``equatorMeasurements`` from ``webapp/lib/head-measurements.ts`` (definition ``standard64-equator/1``)."""
    name_list = list(names)
    ring: list[Point3] = []
    for eq_name in STANDARD64_EQUATOR:
        try:
            idx = name_list.index(eq_name)
        except ValueError:
            return None
        if idx < 0 or idx >= len(xyz):
            return None
        pt = xyz[idx]
        if not isinstance(pt, (list, tuple)) or len(pt) != 3 or not all(_is_finite_num(v) for v in pt):
            return None
        ring.append([float(pt[0]), float(pt[1]), float(pt[2])])

    circumference_mm = 0.0
    n = len(ring)
    for i in range(n):
        a = ring[i]
        b = ring[(i + 1) % n]
        circumference_mm += jsjson.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])

    fpz = ring[STANDARD64_EQUATOR.index('Fpz')]
    oz = ring[STANDARD64_EQUATOR.index('Oz')]
    t7 = ring[STANDARD64_EQUATOR.index('T7')]
    t8 = ring[STANDARD64_EQUATOR.index('T8')]
    length_mm = jsjson.hypot(fpz[0] - oz[0], fpz[1] - oz[1], fpz[2] - oz[2])
    breadth_mm = jsjson.hypot(t7[0] - t8[0], t7[1] - t8[1], t7[2] - t8[2])
    if not (length_mm > 0.0 and breadth_mm > 0.0):
        return None
    return {
        'circumference_mm': circumference_mm,
        'cephalic_index': (100.0 * breadth_mm) / length_mm,
        'length_mm': length_mm,
        'breadth_mm': breadth_mm,
    }


def ellipse_circumference_mm(length_mm: float, breadth_mm: float) -> float:
    """Ramanujan's second approximation to ellipse perimeter for semi-axes ``a = L/2``, ``b = W/2``."""
    a = float(length_mm) / 2.0
    b = float(breadth_mm) / 2.0
    denom = (a + b) ** 2 or 1.0
    h = ((a - b) ** 2) / denom
    return math.pi * (a + b) * (1.0 + (3.0 * h) / (10.0 + math.sqrt(max(0.0, 4.0 - 3.0 * h))))


def dimensions_from_circumference_and_ci(
    circumference_mm: float,
    cephalic_index: float,
) -> dict[str, float]:
    """Solves exact cranial length ``L`` and breadth ``W`` (mm) from tape circumference ``C`` and ``CI = 100*W/L``."""
    if not (_is_finite_num(circumference_mm) and 460.0 <= float(circumference_mm) <= 680.0):
        raise ValueError('头围须在 460–680 mm（46–68 cm）合理生理范围内')
    if not (_is_finite_num(cephalic_index) and 65.0 <= float(cephalic_index) <= 95.0):
        raise ValueError('头长宽指数（CI）须在 65–95 合理解剖范围内')
    c_val = float(circumference_mm)
    ci_val = float(cephalic_index)
    ratio = ci_val / 100.0
    unit_perim = ellipse_circumference_mm(1.0, ratio)
    length_mm = c_val / unit_perim
    breadth_mm = length_mm * ratio
    return {'length_mm': length_mm, 'breadth_mm': breadth_mm}


def _ernie_bundle(root: Optional[str] = None) -> dict[str, Any]:
    mapping = load_mapping(root)
    key = id(mapping)
    cached = _FRAME_MEMO.get(key)
    if cached is not None:
        return cached

    std64 = mapping['golden']['standard64']
    measured = equator_measurements(std64['names'], std64['xyz_mm'])
    if measured is None:
        raise ValueError('Ernie标准64坐标缺少赤道电极')

    native_marks = mapping['landmarks']['native_mm']
    nz = _point3(native_marks['Nz'])
    lpa = _point3(native_marks['LPA'])
    rpa = _point3(native_marks['RPA'])
    iz = _point3(native_marks['Iz'])

    cz: Point3 = [4.62, -2.29, 99.87]
    for row in mapping['labels']['positions_mm']:
        if row[0] == 'Cz':
            cz = [float(row[1]), float(row[2]), float(row[3])]
            break

    across = _sub(rpa, lpa)
    breadth_mm = _norm(across)
    ex = _scale_vec(across, 1.0 / breadth_mm)
    t = _dot(_sub(nz, lpa), ex)
    origin = _add(lpa, _scale_vec(ex, t))
    ap_vec = _sub(nz, iz)
    forward_raw = _sub(ap_vec, _scale_vec(ex, _dot(ap_vec, ex)))
    length_mm = _norm(forward_raw)
    ey = _scale_vec(forward_raw, 1.0 / length_mm)
    ez_raw = _cross(ex, ey)
    ez = _scale_vec(ez_raw, 1.0 / _norm(ez_raw))
    vertex_height_mm = abs(_dot(_sub(cz, origin), ez))
    circumference_mm = ellipse_circumference_mm(length_mm, breadth_mm)
    cephalic_index = (100.0 * breadth_mm) / length_mm

    frame = {
        'origin': origin,
        'ex': ex,
        'ey': ey,
        'ez': ez,
        'breadth_mm': breadth_mm,
        'length_mm': length_mm,
        'vertex_height_mm': vertex_height_mm,
        'circumference_mm': circumference_mm,
        'cephalic_index': cephalic_index,
    }
    fit_ref = dimensions_from_circumference_and_ci(
        measured['circumference_mm'],
        measured['cephalic_index'],
    )
    bundle = {
        'measurements': measured,
        'frame': frame,
        'fit_reference': fit_ref,
        'photo_nasion_inion_per_fit_length': frame['length_mm'] / fit_ref['length_mm'],
    }
    _FRAME_MEMO[key] = bundle
    return bundle


def ernie_head_measurements(root: Optional[str] = None) -> dict[str, float]:
    """``ERNIE_HEAD_MEASUREMENTS`` (``C = 600.69 mm``, ``CI = 74.72``)."""
    return dict(_ernie_bundle(root)['measurements'])


def ernie_cranial_frame(root: Optional[str] = None) -> dict[str, Any]:
    """``ERNIE_CRANIAL_FRAME`` fiducial coordinate frame and dimensions."""
    frame = _ernie_bundle(root)['frame']
    return {
        'origin': list(frame['origin']),
        'ex': list(frame['ex']),
        'ey': list(frame['ey']),
        'ez': list(frame['ez']),
        'breadth_mm': frame['breadth_mm'],
        'length_mm': frame['length_mm'],
        'vertex_height_mm': frame['vertex_height_mm'],
        'circumference_mm': frame['circumference_mm'],
        'cephalic_index': frame['cephalic_index'],
    }


def ernie_fit_reference(root: Optional[str] = None) -> dict[str, float]:
    """``ERNIE_FIT_REFERENCE`` (``L = 217.73 mm``, ``W = 162.69 mm``)."""
    return dict(_ernie_bundle(root)['fit_reference'])


def photo_nasion_inion_per_fit_length(root: Optional[str] = None) -> float:
    """``PHOTO_NASION_INION_PER_FIT_LENGTH`` (~0.927)."""
    return float(_ernie_bundle(root)['photo_nasion_inion_per_fit_length'])


def classify_cephalic_index(ci: float) -> str:
    val = float(ci)
    if val < 75.0:
        return 'dolichocephalic'
    if val <= 80.0:
        return 'mesocephalic'
    return 'brachycephalic'


def cephalic_class_label(kind: str) -> str:
    if kind == 'dolichocephalic':
        return '长头型（CI < 75）'
    if kind == 'mesocephalic':
        return '中头型（75 ≤ CI ≤ 80）'
    if kind == 'brachycephalic':
        return '圆阔头型（CI > 80）'
    raise ValueError(f'未知头型分类: {kind}')


def subject_head_presets(root: Optional[str] = None) -> list[dict[str, Any]]:
    """``SUBJECT_HEAD_PRESETS`` from ``webapp/lib/head-personalization.ts``."""
    bundle = _ernie_bundle(root)
    meas = bundle['measurements']
    frame = bundle['frame']
    return [
        {
            'id': 'compact_brachy',
            'label': '紧凑圆阔头型（头围 53.8 cm · CI 82.5）',
            'circumference_mm': 538.0,
            'cephalic_index': 82.5,
            'vertex_height_mm': 123.5,
        },
        {
            'id': 'ernie_reference',
            'label': 'Ernie模板头（头围 60.1 cm · CI 74.7）',
            'circumference_mm': js_number(to_fixed(meas['circumference_mm'], 1)),
            'cephalic_index': js_number(to_fixed(meas['cephalic_index'], 1)),
            'vertex_height_mm': js_number(to_fixed(frame['vertex_height_mm'], 1)),
        },
        {
            'id': 'large_dolicho',
            'label': '大头围长头型（头围 60.6 cm · CI 73.2）',
            'circumference_mm': 606.0,
            'cephalic_index': 73.2,
            'vertex_height_mm': 136.5,
        },
        {
            'id': 'broad_high_crown',
            'label': '宽颅高顶头型（头围 59.0 cm · CI 84.0）',
            'circumference_mm': 590.0,
            'cephalic_index': 84.0,
            'vertex_height_mm': 138.0,
        },
    ]


def _dist_2d(a: tuple[float, float], b: tuple[float, float]) -> float:
    return jsjson.hypot(a[0] - b[0], a[1] - b[1])


def calibrate_from_photo_landmarks(
    front: Mapping[str, Any],
    side: Mapping[str, Any],
    circumference_mm: float,
    label: Optional[str] = '头型照片标定个体',
    *,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``calibrateFromPhotoLandmarks`` camera-distance-invariant dual-photo anthropometric calibration."""
    if not isinstance(front, Mapping) or not isinstance(side, Mapping):
        raise ValueError('请提供正视图与侧视图标志点字典')
    left_tragus = _point2(_pick_field(front, 'left_tragus', 'leftTragus'))
    right_tragus = _point2(_pick_field(front, 'right_tragus', 'rightTragus'))
    front_vertex = _point2(_pick_field(front, 'vertex_top', 'vertexTop'))

    nasion = _point2(side.get('nasion'))
    inion = _point2(side.get('inion'))
    tragus = _point2(side.get('tragus'))
    side_vertex = _point2(_pick_field(side, 'vertex_top', 'vertexTop'))

    front_width_px = _dist_2d(left_tragus, right_tragus)
    tragus_mid_front = (
        (left_tragus[0] + right_tragus[0]) / 2.0,
        (left_tragus[1] + right_tragus[1]) / 2.0,
    )
    front_height_px = _dist_2d(tragus_mid_front, front_vertex)

    side_length_px = _dist_2d(nasion, inion)
    side_height_px = abs(tragus[1] - side_vertex[1]) or _dist_2d(tragus, side_vertex)

    if front_width_px < 0.05 or front_height_px < 0.04 or side_length_px < 0.05 or side_height_px < 0.04:
        raise ValueError('照片标志点间距过小，请分别点选左右耳屏、鼻根、枕外隆凸与颅顶最高点')
    if not (front_vertex[1] < tragus_mid_front[1]):
        raise ValueError(PHOTO_FRONT_CROWN_BELOW_TRAGI)
    if not (side_vertex[1] < tragus[1]):
        raise ValueError(PHOTO_SIDE_CROWN_BELOW_TRAGUS)

    width_to_height = front_width_px / front_height_px
    length_to_height = side_length_px / side_height_px
    raw_ci = (100.0 * width_to_height) / length_to_height
    if not (67.0 <= raw_ci <= 92.0):
        raise ValueError(f'解算头长宽指数 {to_fixed(raw_ci, 1)} 超出成人范围 67–92，请检查标志点位置')

    dims = dimensions_from_circumference_and_ci(circumference_mm, raw_ci)
    ratio_ni = photo_nasion_inion_per_fit_length(root)
    raw_height_mm = (dims['length_mm'] * ratio_ni) / length_to_height
    if not (104.0 <= raw_height_mm <= 152.0):
        raise ValueError(f'解算颅顶高度 {to_fixed(raw_height_mm, 0)} mm 超出成人范围 104–152 mm，请检查标志点位置')

    lbl = '头型照片标定个体' if label is None else _js_to_string(label)
    return {
        'id': 'photo_calibrated',
        'label': lbl,
        'circumference_mm': js_number(to_fixed(float(circumference_mm), 1)),
        'cephalic_index': js_number(to_fixed(raw_ci, 1)),
        'vertex_height_mm': js_number(to_fixed(raw_height_mm, 1)),
    }


def _min_pairwise_distance(points: Sequence[Sequence[float]]) -> float:
    if len(points) < 2:
        return math.inf
    min_d2 = math.inf
    n = len(points)
    for i in range(n):
        pi = points[i]
        for j in range(i + 1, n):
            pj = points[j]
            d2 = (pi[0] - pj[0]) ** 2 + (pi[1] - pj[1]) ** 2 + (pi[2] - pj[2]) ** 2
            if d2 < min_d2:
                min_d2 = d2
    return math.sqrt(min_d2)


def _normalize_profile(profile: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(profile, Mapping):
        raise ValueError('个体头型参数须为字典')
    circ = _pick_field(profile, 'circumference_mm', 'circumferenceMm')
    ci = _pick_field(profile, 'cephalic_index', 'cephalicIndex')
    vh = _pick_field(profile, 'vertex_height_mm', 'vertexHeightMm')
    if not (_is_finite_num(circ) and _is_finite_num(ci) and _is_finite_num(vh)):
        raise ValueError('个体头围、CI与颅顶高度须为有限数值')
    raw_id = profile.get('id')
    raw_label = profile.get('label')
    return {
        'id': 'subject' if raw_id is None else _js_to_string(raw_id),
        'label': '个体头型' if raw_label is None else _js_to_string(raw_label),
        'circumference_mm': float(circ),
        'cephalic_index': float(ci),
        'vertex_height_mm': float(vh),
    }


def morph_layout_to_subject(
    template_xyz_mm: Sequence[Sequence[float]],
    region_indices: Sequence[Any],
    profile: Mapping[str, Any],
    electrode_names: Optional[Sequence[Any]] = None,
    min_spacing_mm: Optional[float] = 4.0,
    *,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``morphLayoutToSubject`` three-axis dome-preserving geometric scaling in Ernie's fiducial frame."""
    if not template_xyz_mm:
        raise ValueError('请先选择或导入至少一套电极布局')
    pts = [_point3(p) for p in template_xyz_mm]
    prof = _normalize_profile(profile)
    dims = dimensions_from_circumference_and_ci(prof['circumference_mm'], prof['cephalic_index'])
    breadth_mm = dims['breadth_mm']
    length_mm = dims['length_mm']

    bundle = _ernie_bundle(root)
    fit_ref = bundle['fit_reference']
    frame = bundle['frame']

    sx = breadth_mm / fit_ref['breadth_mm']
    sy = length_mm / fit_ref['length_mm']
    sz = prof['vertex_height_mm'] / frame['vertex_height_mm']

    origin = frame['origin']
    ex = frame['ex']
    ey = frame['ey']
    ez = frame['ez']

    rows: list[dict[str, Any]] = []
    subject_points: list[Point3] = []
    sum_shift = 0.0
    max_shift = 0.0

    for i, p in enumerate(pts):
        rel = _sub(p, origin)
        lx = _dot(rel, ex)
        ly = _dot(rel, ey)
        lz = _dot(rel, ez)

        scaled_x = lx * sx
        scaled_y = ly * sy
        scaled_z = lz * sz if lz >= 0.0 else lz * math.sqrt(sy * sz)

        # Match TypeScript's exact floating-point addition tree: add(origin, add(add(ex*x, ey*y), ez*z))
        raw_pt = _add(origin, _add(_add(_scale_vec(ex, scaled_x), _scale_vec(ey, scaled_y)), _scale_vec(ez, scaled_z)))
        subject_mm: Point3 = [js_number(to_fixed(v, 4)) for v in raw_pt]
        delta_mm: Point3 = [
            js_number(to_fixed(subject_mm[0] - p[0], 4)),
            js_number(to_fixed(subject_mm[1] - p[1], 4)),
            js_number(to_fixed(subject_mm[2] - p[2], 4)),
        ]
        shift_mm = _norm(_sub(subject_mm, p))
        sum_shift += shift_mm
        if shift_mm > max_shift:
            max_shift = shift_mm
        subject_points.append(subject_mm)

        name: Any = (
            electrode_names[i]
            if electrode_names is not None and i < len(electrode_names) and electrode_names[i] is not None
            else f'E{i + 1}'
        )
        region: Any = region_indices[i] if i < len(region_indices) and region_indices[i] is not None else 0
        rows.append({
            'index': i,
            'name': name,
            'region': region,
            'template_mm': p,
            'subject_mm': subject_mm,
            'delta_mm': delta_mm,
            'shift_mm': shift_mm,
        })

    template_min_spacing_mm = _min_pairwise_distance(pts)
    subject_min_spacing_mm = _min_pairwise_distance(subject_points)
    req_spacing = 4.0 if min_spacing_mm is None else float(js_number(min_spacing_mm))

    return {
        'profile': prof,
        'cephalic_class': classify_cephalic_index(prof['cephalic_index']),
        'dimensions_mm': {
            'breadth_mm': breadth_mm,
            'length_mm': length_mm,
            'vertex_height_mm': prof['vertex_height_mm'],
            'circumference_mm': prof['circumference_mm'],
        },
        'scale_factors': {'sx': sx, 'sy': sy, 'sz': sz},
        'rows': rows,
        'mean_shift_mm': sum_shift / len(rows),
        'max_shift_mm': max_shift,
        'subject_min_spacing_mm': subject_min_spacing_mm,
        'template_min_spacing_mm': template_min_spacing_mm,
        'required_min_spacing_mm': req_spacing,
        'spacing_safe': subject_min_spacing_mm >= req_spacing - 1e-6,
    }


def _csv_cell(value: Any) -> str:
    cell = _js_to_string(value)
    if any(ch in cell for ch in '",\r\n') or jsjson.js_trim(cell) != cell:
        return '"' + cell.replace('"', '""') + '"'
    return cell


def _sanitize_comment(text: str) -> str:
    return ''.join(' ' if ch in '\r\n;' else ch for ch in text)


def export_personalized_montage_csv(result: Mapping[str, Any]) -> str:
    """``exportPersonalizedMontageCsv`` byte-identical CSV writer."""
    prof = _normalize_profile(result['profile'])
    subject_id = _sanitize_comment(prof['id'])
    header = (
        f"# schema={PERSONALIZED_MONTAGE_SCHEMA}; subject={subject_id}; "
        f"circumference_mm={to_fixed(prof['circumference_mm'], 1)}; "
        f"cephalic_index={to_fixed(prof['cephalic_index'], 1)}; "
        f"vertex_height_mm={to_fixed(prof['vertex_height_mm'], 1)}; unit=mm"
    )
    cols = 'electrode,region,x_mm,y_mm,z_mm,template_x_mm,template_y_mm,template_z_mm,shift_mm'
    lines = [header, cols]
    for r in result['rows']:
        sub_mm = _pick_field(r, 'subject_mm', 'subjectMm')
        tpl_mm = _pick_field(r, 'template_mm', 'templateMm')
        shift = _pick_field(r, 'shift_mm', 'shiftMm')
        cells = [
            _csv_cell(r['name']),
            _csv_cell(r['region']),
            _csv_cell(to_fixed(float(sub_mm[0]), 3)),
            _csv_cell(to_fixed(float(sub_mm[1]), 3)),
            _csv_cell(to_fixed(float(sub_mm[2]), 3)),
            _csv_cell(to_fixed(float(tpl_mm[0]), 3)),
            _csv_cell(to_fixed(float(tpl_mm[1]), 3)),
            _csv_cell(to_fixed(float(tpl_mm[2]), 3)),
            _csv_cell(to_fixed(float(shift), 3)),
        ]
        lines.append(','.join(cells))
    return '\n'.join(lines)


def export_personalized_montage_json(
    result: Mapping[str, Any],
    base_name: Optional[str] = 'personalized-layout',
) -> str:
    """``exportPersonalizedMontageJson`` byte-identical JSON writer."""
    prof = _normalize_profile(result['profile'])
    dims = _pick_field(result, 'dimensions_mm', 'dimensionsMm')
    scales = _pick_field(result, 'scale_factors', 'scaleFactors')
    rows = result['rows']
    subj_min = float(_pick_field(result, 'subject_min_spacing_mm', 'subjectMinSpacingMm'))
    req_min = float(_pick_field(result, 'required_min_spacing_mm', 'requiredMinSpacingMm'))
    mean_shift = float(_pick_field(result, 'mean_shift_mm', 'meanShiftMm'))
    max_shift = float(_pick_field(result, 'max_shift_mm', 'maxShiftMm'))
    spacing_safe = bool(_pick_field(result, 'spacing_safe', 'spacingSafe'))
    ceph_class = _js_to_string(_pick_field(result, 'cephalic_class', 'cephalicClass'))
    resolved_base = 'personalized-layout' if base_name is None else _js_to_string(base_name)

    doc = {
        'schema': PERSONALIZED_MONTAGE_SCHEMA,
        'name': f"{resolved_base} ({prof['label']})",
        'coordinate_system': 'subject_anatomical_mm',
        'unit': 'mm',
        'subject_profile': {
            'id': prof['id'],
            'label': prof['label'],
            'cephalic_class': ceph_class,
            'circumference_mm': js_number(to_fixed(float(_pick_field(dims, 'circumference_mm', 'circumferenceMm')), 2)),
            'cephalic_index': js_number(to_fixed(prof['cephalic_index'], 2)),
            'breadth_mm': js_number(to_fixed(float(_pick_field(dims, 'breadth_mm', 'breadthMm')), 2)),
            'length_mm': js_number(to_fixed(float(_pick_field(dims, 'length_mm', 'lengthMm')), 2)),
            'vertex_height_mm': js_number(to_fixed(float(_pick_field(dims, 'vertex_height_mm', 'vertexHeightMm')), 2)),
            'scale_factors': {
                'sx': js_number(to_fixed(float(scales['sx']), 4)),
                'sy': js_number(to_fixed(float(scales['sy']), 4)),
                'sz': js_number(to_fixed(float(scales['sz']), 4)),
            },
        },
        'summary': {
            'electrode_count': len(rows),
            'mean_shift_mm': js_number(to_fixed(mean_shift, 3)),
            'max_shift_mm': js_number(to_fixed(max_shift, 3)),
            'subject_min_spacing_mm': js_number(to_fixed(subj_min, 3)),
            'required_min_spacing_mm': js_number(to_fixed(req_min, 3)),
            'spacing_safe': spacing_safe,
            'spacing_safe_4mm': subj_min >= 4.0 - 1e-6,
        },
        'electrode_names': [r['name'] for r in rows],
        'region_indices': [r['region'] for r in rows],
        'xyz_mm': [list(_pick_field(r, 'subject_mm', 'subjectMm')) for r in rows],
        'template_ernie_xyz_mm': [list(_pick_field(r, 'template_mm', 'templateMm')) for r in rows],
    }
    return jsjson.stringify(doc, indent=2)
