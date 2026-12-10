"""Cortical source priors over the seven DK40 regions: scenario presets and the projection of fMRI evidence.

Numbers in, numbers out. A prior is ``{region_gain, rho, length_mm}``: seven regional gains of four significant
digits whose dictionary-weighted mean is one, and the noise correlation of the sensors. This module holds

- the regions, the scenario presets and the rule a prior must meet (``checked_data_prior``);
- the calibration that the projections need, from a parsed Ernie-MNI mapping and ROI atlas (``calibration``: the
  regions' dictionary shares, the affine from Ernie native to MNI millimetres, the cortical anchors in MNI space);
- regional scores to gains (``region_gains``), a native point to MNI (``native_to_mni``), activation peaks to
  regional scores (``project_peaks``) and a statistical volume to regional scores (``project_volume``).

It reads no file and no path, knows no file format and no request object: the formats are
``eeglayoutlab.adapters.formats`` and the use cases that load the model data of a root are
``eeglayoutlab.workflows.fmri_prior``. A change of the projection is a change here and in its tests
(``tests/cli/test_fmri_prior_layers.py``; ``tests/cli/test_personalization_and_sizing_parity.py`` compares the whole
with ``webapp/lib/fmri-prior.ts`` byte for byte).

Pure Python floats, ``schemas.jsjson`` and ``core.jsmath`` only, in the interface's order of operations.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Optional, Sequence

from ...schemas import jsjson
from ..jsmath import exp as js_exp, js_number, to_precision

__all__ = [
    'DATA_PRIOR_REGIONS', 'DATA_PRIOR_LENGTHS_MM', 'SCENARIO_PRIOR_PRESETS', 'PEAK_ACTIVATION_THRESHOLD',
    'checked_data_prior', 'scenario_preset_for', 'exact_scenario_preset', 'calibration', 'check_region_scores',
    'region_gains', 'check_point', 'native_to_mni', 'noise_condition', 'project_peaks', 'project_volume',
]

DATA_PRIOR_REGIONS: tuple[str, ...] = (
    'frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other',
)
DATA_PRIOR_LENGTHS_MM: tuple[int, ...] = (5, 10, 15, 20, 30, 40)

SCENARIO_PRIOR_PRESETS: tuple[dict[str, Any], ...] = (
    {
        'id': 'ssvep_occipital',
        'label': '稳态视觉诱发 SSVEP（枕区主导）',
        'description': '强化初级与外侧枕叶视觉皮层权重，适用于枕部头带或AR/VR视觉脑机接口布局寻优。',
        'scores': (0.08, 0.1, 0.35, 1.0, 0.08, 0.08, 0.05),
        'floor': 0.18,
        'prior': {'region_gain': [0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804], 'rho': 0.25, 'length_mm': 20},
    },
    {
        'id': 'motor_imagery_smr',
        'label': '运动想象与感觉运动节律 SMR',
        'description': '聚焦中央前/后回与旁中央小叶感觉运动皮层，适用于运动康复与肢体意图解码头环。',
        'scores': (0.28, 1.0, 0.38, 0.08, 0.1, 0.1, 0.06),
        'floor': 0.18,
        'prior': {'region_gain': [0.9251, 2.259, 1.11, 0.5547, 0.5918, 0.5918, 0.5177], 'rho': 0.25, 'length_mm': 20},
    },
    {
        'id': 'frontal_cognitive',
        'label': '前额工作记忆、注意与情绪评估',
        'description': '聚焦背外侧与眶额前额叶皮层，适用于无发区前额贴片、专注度与情绪监测穿戴设备。',
        'scores': (1.0, 0.2, 0.18, 0.08, 0.25, 0.25, 0.15),
        'floor': 0.18,
        'prior': {'region_gain': [1.893, 0.6513, 0.6203, 0.465, 0.729, 0.729, 0.5737], 'rho': 0.3, 'length_mm': 20},
    },
    {
        'id': 'auditory_sleep_ear',
        'label': '双侧听觉诱发与耳周睡眠监测',
        'description': '强化左右颞上回与颞叶听觉皮层权重，适用于双侧耳周/耳后紧凑贴片布局设计。',
        'scores': (0.15, 0.22, 0.15, 0.1, 1.0, 1.0, 0.12),
        'floor': 0.18,
        'prior': {'region_gain': [0.699, 0.8314, 0.699, 0.6044, 2.307, 2.307, 0.6423], 'rho': 0.2, 'length_mm': 15},
    },
)

_GAIN_MIN = 0.1
_GAIN_MAX = 10.0
# A cortical anchor counts as active when the summed peak activation there reaches this value.
PEAK_ACTIVATION_THRESHOLD = 0.25


def _is_finite_num(value: Any) -> bool:
    return jsjson.is_number(value) and math.isfinite(float(value))


def _round_sig4(value: float) -> float:
    clamped = min(_GAIN_MAX, max(_GAIN_MIN, float(value)))
    return js_number(to_precision(clamped, 4))


def checked_data_prior(value: Any) -> dict[str, Any]:
    """The prior ``value`` in canonical form, or ``ValueError``: exactly ``region_gain``, ``rho`` and ``length_mm``;
    seven gains of four significant digits between 0.001 and 1000; ``rho`` in steps of 0.01 up to 0.95; a length of
    ``DATA_PRIOR_LENGTHS_MM``, and none without correlation. What a request may name beside a prior is the request's
    rule (``adapters.formats.data_prior_file.normalize_data_prior``)."""
    if not isinstance(value, Mapping):
        raise ValueError('数据先验格式无效')
    keys = ','.join(sorted(str(k) for k in value.keys()))
    if keys != 'length_mm,region_gain,rho':
        raise ValueError('数据先验格式无效')
    gains = value.get('region_gain')
    rho = value.get('rho')
    length = value.get('length_mm')
    if (
        not isinstance(gains, (list, tuple))
        or len(gains) != len(DATA_PRIOR_REGIONS)
        or not all(
            _is_finite_num(g)
            and 1e-3 <= float(g) <= 1e3
            and jsjson.equals_to_precision(float(g), 4)
            for g in gains
        )
    ):
        raise ValueError('数据先验的区域增益须为7个保留4位有效数字的正数')
    if not _is_finite_num(rho):
        raise ValueError('数据先验的噪声相关比例无效')
    rho_num = float(rho)
    if not (0.0 <= rho_num <= 0.95) or jsjson.round_half_up(rho_num * 100.0) / 100.0 != rho_num:
        raise ValueError('数据先验的噪声相关比例无效')
    if rho_num == 0.0:
        if length is not None:
            raise ValueError('数据先验的噪声相关长度无效')
        length_out: Optional[int] = None
    else:
        if not jsjson.is_integer(length) or int(jsjson.to_number(length)) not in DATA_PRIOR_LENGTHS_MM:
            raise ValueError('数据先验的噪声相关长度无效')
        length_out = int(jsjson.to_number(length))
    return {
        'region_gain': [float(g) for g in gains],
        'rho': rho_num,
        'length_mm': length_out,
    }


def _same_prior(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    gains_a = a.get('region_gain') or ()
    gains_b = b.get('region_gain') or ()
    return (
        a.get('rho') == b.get('rho')
        and (a.get('length_mm') if a.get('length_mm') is not None else None)
        == (b.get('length_mm') if b.get('length_mm') is not None else None)
        and len(gains_a) == len(gains_b)
        and all(float(ga) == float(gb) for ga, gb in zip(gains_a, gains_b))
    )


def scenario_preset_for(
    prior: Optional[Mapping[str, Any]],
    preset_id: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    if not prior:
        return None
    if preset_id:
        for preset in SCENARIO_PRIOR_PRESETS:
            if preset['id'] == preset_id:
                return dict(preset)
    for preset in SCENARIO_PRIOR_PRESETS:
        if _same_prior(preset['prior'], prior):
            return dict(preset)
    return None


def exact_scenario_preset(
    prior: Optional[Mapping[str, Any]],
    preset_id: str,
) -> Optional[dict[str, Any]]:
    if not prior:
        return None
    for preset in SCENARIO_PRIOR_PRESETS:
        if preset['id'] == preset_id and _same_prior(preset['prior'], prior):
            return dict(preset)
    return None


def calibration(mapping: Mapping[str, Any], atlas: Mapping[str, Any]) -> dict[str, Any]:
    """``{shares, affine, anchors}`` of a parsed Ernie-MNI mapping and ROI atlas: the seven regions' shares of the
    source dictionary, the closed-form affine from Ernie native to MNI152 millimetres, and each cortical generation
    source with its region, native and MNI position. Computed anew at each call; who loads the two keeps the result
    (``workflows.fmri_prior``)."""
    # 1. Dictionary ROI shares across the 7 DK40 groups
    counts = [0] * len(DATA_PRIOR_REGIONS)
    for raw in atlas['dictionary_roi_indices']:
        idx = int(raw)
        group = 6 if idx == 0 else idx - 1
        counts[group] += 1
    total = sum(counts) or 1
    shares = tuple(c / total for c in counts)

    # 2. Closed-form 3D affine calibration between Ernie native mm and MNI152 mm
    native_lm = mapping['landmarks']['native_mm']
    mni_lm = mapping['landmarks']['mni_mm']
    surf_map = mapping['golden']['surface_mapping']
    src = [
        native_lm['Nz'],
        native_lm['LPA'],
        native_lm['RPA'],
        native_lm['Iz'],
        *surf_map['mni_cap_to_ernie_mm'],
    ]
    dst = [
        mni_lm['Nz'],
        mni_lm['LPA'],
        mni_lm['RPA'],
        mni_lm['Iz'],
        *surf_map['mni_cap_mm'],
    ]
    xtx = [[0.0, 0.0, 0.0, 0.0] for _ in range(4)]
    xty = [[0.0, 0.0, 0.0] for _ in range(4)]
    for i in range(len(src)):
        row = [float(src[i][0]), float(src[i][1]), float(src[i][2]), 1.0]
        for r in range(4):
            for c in range(4):
                xtx[r][c] += row[r] * row[c]
            for k in range(3):
                xty[r][k] += row[r] * float(dst[i][k])
    aug = [[*xtx[i], *xty[i]] for i in range(4)]
    for col in range(4):
        pivot = col
        for r in range(col + 1, 4):
            if abs(aug[r][col]) > abs(aug[pivot][col]):
                pivot = r
        aug[col], aug[pivot] = aug[pivot], aug[col]
        div = aug[col][col] or 1e-12
        for j in range(col, 7):
            aug[col][j] /= div
        for r in range(4):
            if r == col:
                continue
            factor = aug[r][col]
            for j in range(col, 7):
                aug[r][j] -= factor * aug[col][j]
    affine = (
        (aug[0][4], aug[1][4], aug[2][4], aug[3][4]),
        (aug[0][5], aug[1][5], aug[2][5], aug[3][5]),
        (aug[0][6], aug[1][6], aug[2][6], aug[3][6]),
    )

    # 3. Pre-projected cortical generation anchors
    anchors = []
    for gen_src in atlas['generation_sources']:
        roi_id = gen_src['roi_id']
        group_index = 6 if roi_id is None else DATA_PRIOR_REGIONS.index(str(roi_id))
        nx, ny, nz = float(gen_src['xyz_mm'][0]), float(gen_src['xyz_mm'][1]), float(gen_src['xyz_mm'][2])
        mni_pt = (
            affine[0][0] * nx + affine[0][1] * ny + affine[0][2] * nz + affine[0][3],
            affine[1][0] * nx + affine[1][1] * ny + affine[1][2] * nz + affine[1][3],
            affine[2][0] * nx + affine[2][1] * ny + affine[2][2] * nz + affine[2][3],
        )
        anchors.append({'group_index': group_index, 'native_mm': (nx, ny, nz), 'mni_mm': mni_pt})

    return {'shares': shares, 'affine': affine, 'anchors': tuple(anchors)}


def check_region_scores(raw_scores: Sequence[float]) -> None:
    """``ValueError`` unless there is one score per region."""
    if len(raw_scores) != len(DATA_PRIOR_REGIONS):
        raise ValueError('脑区激活得分数组长度须为7')


def region_gains(raw_scores: Sequence[float], baseline_floor: Optional[float], shares: Sequence[float]) -> list[float]:
    """``scoresToRegionGains``: seven nonnegative regional scores as 4-significant-digit ``region_gain`` whose mean
    weighted by the dictionary ``shares`` is one. ``baseline_floor`` (0.22 for ``None``) is the gain share every
    region keeps."""
    check_region_scores(raw_scores)
    clean = [float(v) if (_is_finite_num(v) and float(v) > 0.0) else 0.0 for v in raw_scores]
    max_val = max(clean)
    if max_val <= 1e-12:
        return [1.0] * len(DATA_PRIOR_REGIONS)
    floor = 0.22 if baseline_floor is None else float(js_number(baseline_floor))
    floored = [floor + (1.0 - floor) * (v / max_val) for v in clean]
    weighted_mean = 0.0
    for i, val in enumerate(floored):
        weighted_mean += val * shares[i]
    if not weighted_mean:
        weighted_mean = 1.0
    return [_round_sig4(v / weighted_mean) for v in floored]


def check_point(native_mm: Sequence[float]) -> None:
    """``ValueError`` unless ``native_mm`` is three finite numbers."""
    if len(native_mm) != 3 or not all(_is_finite_num(v) for v in native_mm):
        raise ValueError('坐标必须是有限的三维数值')


def native_to_mni(native_mm: Sequence[float], affine: Sequence[Sequence[float]]) -> list[float]:
    """``ernieCorticalToMni``: an Ernie native point in MNI152 millimetres, by the calibration's ``affine``."""
    check_point(native_mm)
    nx, ny, nz = float(native_mm[0]), float(native_mm[1]), float(native_mm[2])
    return [
        affine[axis][0] * nx + affine[axis][1] * ny + affine[axis][2] * nz + affine[axis][3]
        for axis in range(3)
    ]


def noise_condition(rho: Any, length_mm: Any) -> tuple[Any, Any]:
    """The ``rho`` and ``length_mm`` a projected prior takes: 0.25 and 20 mm for ``None``, and no length without
    correlation."""
    rho_raw: Any = 0.25 if rho is None else rho
    len_val = None if (jsjson.is_number(rho_raw) and float(rho_raw) == 0.0) else (20 if length_mm is None else length_mm)
    return rho_raw, len_val


def project_peaks(norm_peaks: Sequence[Mapping[str, Any]], anchors: Sequence[Mapping[str, Any]]) -> tuple[list[float], int]:
    """Activation peaks ``{mni_mm: (x, y, z), stat, fwhm_mm}`` (numbers) as the seven regions' mean activation at
    their cortical anchors, each peak a Gaussian of its FWHM, and the number of anchors that reach
    ``PEAK_ACTIVATION_THRESHOLD``."""
    sums = [0.0] * len(DATA_PRIOR_REGIONS)
    counts = [0] * len(DATA_PRIOR_REGIONS)
    active_sources = 0

    for anchor in anchors:
        ax, ay, az = anchor['mni_mm']
        val = 0.0
        for pk in norm_peaks:
            sigma = pk['fwhm_mm'] / 2.354820045
            dx = ax - pk['mni_mm'][0]
            dy = ay - pk['mni_mm'][1]
            dz = az - pk['mni_mm'][2]
            d2 = dx * dx + dy * dy + dz * dz
            val += pk['stat'] * js_exp(-d2 / (2.0 * sigma * sigma))
        if val >= PEAK_ACTIVATION_THRESHOLD:
            active_sources += 1
        g = anchor['group_index']
        sums[g] += val
        counts[g] += 1

    raw_scores = [sums[i] / counts[i] if counts[i] > 0 else 0.0 for i in range(len(DATA_PRIOR_REGIONS))]
    return raw_scores, active_sources


def project_volume(
    dims: Sequence[int],
    mni_to_vox: Sequence[Sequence[float]],
    read_voxel: Callable[[Any], float],
    anchors: Sequence[Mapping[str, Any]],
    thresh: float,
) -> tuple[list[float], int]:
    """A statistical volume as the seven regions' mean supra-threshold magnitude at their cortical anchors, and the
    number of anchors above ``thresh``. ``dims`` is the volume's ``(nx, ny, nz)``, ``mni_to_vox`` its affine from
    MNI millimetres to voxel indices and ``read_voxel(index)`` the scaled value of one voxel; an anchor takes the
    largest magnitude of its 3 x 3 x 3 voxel neighbourhood. ``ValueError`` when no anchor is above the threshold."""
    nx, ny, nz = dims
    m2v = mni_to_vox
    sums = [0.0] * len(DATA_PRIOR_REGIONS)
    counts = [0] * len(DATA_PRIOR_REGIONS)
    active_sources = 0

    for anchor in anchors:
        mx, my, mz = anchor['mni_mm']
        rx = m2v[0][0] * mx + m2v[0][1] * my + m2v[0][2] * mz + m2v[0][3]
        ry = m2v[1][0] * mx + m2v[1][1] * my + m2v[1][2] * mz + m2v[1][3]
        rz = m2v[2][0] * mx + m2v[2][1] * my + m2v[2][2] * mz + m2v[2][3]
        vx: int | float = int(jsjson.round_half_up(rx)) if math.isfinite(rx) else rx
        vy: int | float = int(jsjson.round_half_up(ry)) if math.isfinite(ry) else ry
        vz: int | float = int(jsjson.round_half_up(rz)) if math.isfinite(rz) else rz
        local_peak = 0.0
        for dz in (-1, 0, 1):
            iz = vz + dz
            if iz < 0 or iz >= nz:
                continue
            for dy in (-1, 0, 1):
                iy = vy + dy
                if iy < 0 or iy >= ny:
                    continue
                for dx in (-1, 0, 1):
                    ix = vx + dx
                    if ix < 0 or ix >= nx:
                        continue
                    idx = ix + nx * (iy + ny * iz)
                    mag = abs(read_voxel(idx))
                    if mag > local_peak:
                        local_peak = mag
        above = local_peak if local_peak >= thresh else 0.0
        if above > 0.0:
            active_sources += 1
        g = anchor['group_index']
        sums[g] += above
        counts[g] += 1

    if active_sources == 0:
        raise ValueError(
            f'在阈值 |t| ≥ {jsjson.number_to_string(thresh)} 下未检测到覆盖皮层源的激活体素，请调低统计阈值或检查MNI空间配准'
        )

    raw_scores = [sums[i] / counts[i] if counts[i] > 0 else 0.0 for i in range(len(DATA_PRIOR_REGIONS))]
    return raw_scores, active_sources
