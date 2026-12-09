"""Cognitive scenario presets & fMRI MNI/NIfTI cortical prior projection mirror (``webapp/lib/fmri-prior.ts``).

Pure Python stdlib (``math``, ``re``, ``struct``, ``zlib``, ``pathlib``), ``schemas.jsjson`` and ``core.jsmath`` only
(no ``json``, no ``numpy``, no ``pydantic``, no ``nibabel``), producing byte-identical ``eeg-data-prior/1`` files
to the TypeScript implementation.
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import struct
from typing import Any, Mapping, Optional, Sequence
import zlib

from ..jobs import nodepath
from ..jobs.identity import UNDEFINED, js_truthy
from ..jobs.runtime import repository_root
from ..schemas import jsjson
from .ernie_mni import load_mapping
from .jsmath import JS_WHITESPACE_RE, exp as js_exp, js_number, to_precision

__all__ = [
    'DATA_PRIOR_SCHEMA',
    'DATA_PRIOR_REGIONS',
    'DATA_PRIOR_LENGTHS_MM',
    'NIFTI_DECOMPRESSED_MAX_BYTES',
    'NIFTI_DECOMPRESSED_TOO_LARGE',
    'NIFTI_GZIP_CORRUPTED',
    'SCENARIO_PRIOR_PRESETS',
    'normalize_data_prior',
    'data_prior_from_file',
    'scenario_preset_for',
    'exact_scenario_preset',
    'load_roi_atlas',
    'dictionary_roi_shares',
    'scores_to_region_gains',
    'ernie_cortical_to_mni',
    'parse_fmri_peak_table',
    'project_mni_peaks_to_data_prior',
    'decompress_gzip_if_needed',
    'parse_nifti_header',
    'nifti_volume_to_data_prior',
    'build_synthetic_fmri_nifti',
    'export_scenario_data_prior_json',
]

DATA_PRIOR_SCHEMA = 'eeg-data-prior/1'
DATA_PRIOR_REGIONS: tuple[str, ...] = (
    'frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other',
)
DATA_PRIOR_LENGTHS_MM: tuple[int, ...] = (5, 10, 15, 20, 30, 40)

NIFTI_DECOMPRESSED_MAX_BYTES = 128 * 1024 * 1024
NIFTI_DECOMPRESSED_TOO_LARGE = '解压后的fMRI统计图超过128 MB上限，请提供单帧3D统计图'
NIFTI_GZIP_CORRUPTED = 'fMRI压缩文件损坏或不是有效的gzip格式'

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
_DEFAULT_FWHM_MM = 20.0
_SAFE_INTEGER = 2**53 - 1
_NIFTI_DATATYPE_BYTES: dict[int, int] = {
    2: 1,
    256: 1,
    4: 2,
    512: 2,
    8: 4,
    16: 4,
    64: 8,
}

_ATLAS_MEMO: dict[str, dict[str, Any]] = {}
_CALIB_MEMO: dict[tuple[int, int], dict[str, Any]] = {}


def _is_finite_num(value: Any) -> bool:
    return jsjson.is_number(value) and math.isfinite(float(value))


def _nullish(value: Any) -> bool:
    return value is None or value is UNDEFINED


def _coalesce(obj: Mapping[str, Any], k1: str, k2: str) -> Any:
    v1 = obj.get(k1, UNDEFINED)
    return obj.get(k2, UNDEFINED) if _nullish(v1) else v1


def _round_sig4(value: float) -> float:
    clamped = min(_GAIN_MAX, max(_GAIN_MIN, float(value)))
    return js_number(to_precision(clamped, 4))


def normalize_data_prior(
    value: Any,
    *,
    noise_model: Any = None,
    head: Any = None,
) -> Optional[dict[str, Any]]:
    """Pure-Python port of ``normalizeDataPrior`` (``webapp/contracts/scientific-options.mjs``)."""
    if value is None or value is UNDEFINED:
        return None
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
    if js_truthy(noise_model):
        raise ValueError('数据先验已包含噪声结构，不能同时选择噪声模型')
    if js_truthy(head):
        raise ValueError('数据先验只定义在Ernie头模上')
    return {
        'region_gain': [float(g) for g in gains],
        'rho': rho_num,
        'length_mm': length_out,
    }


def data_prior_from_file(document: Any) -> Optional[dict[str, Any]]:
    """Pure-Python port of ``dataPriorFromFile`` (``webapp/contracts/scientific-options.mjs``)."""
    if (
        not isinstance(document, Mapping)
        or document.get('schema') != DATA_PRIOR_SCHEMA
        or not isinstance(document.get('regions'), list)
        or jsjson.stringify(document['regions']) != jsjson.stringify(list(DATA_PRIOR_REGIONS))
        or not js_truthy(document.get('fit', UNDEFINED))
        or not isinstance(document.get('channels'), list)
    ):
        raise ValueError('不是eeg-data-prior/1数据先验文件')
    return normalize_data_prior(document.get('request', UNDEFINED))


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


def load_roi_atlas(root: Optional[str] = None) -> dict[str, Any]:
    """Loads and caches ``R/webapp/public/models/ernie/source-roi.json``."""
    resolved = repository_root(nodepath.resolve(root) if root else None)
    path = nodepath.join(resolved, 'webapp/public/models/ernie/source-roi.json')
    cached = _ATLAS_MEMO.get(path)
    if cached is not None:
        return cached
    data = jsjson.parse(Path(path).read_text(encoding='utf-8'))
    _ATLAS_MEMO[path] = data
    return data


def _calibration_bundle(root: Optional[str] = None) -> dict[str, Any]:
    mapping = load_mapping(root)
    atlas = load_roi_atlas(root)
    key = (id(mapping), id(atlas))
    cached = _CALIB_MEMO.get(key)
    if cached is not None:
        return cached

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

    bundle = {'shares': shares, 'affine': affine, 'anchors': tuple(anchors)}
    _CALIB_MEMO[key] = bundle
    return bundle


def dictionary_roi_shares(root: Optional[str] = None) -> tuple[float, ...]:
    """``DICTIONARY_ROI_SHARES`` 7-region dictionary area weights."""
    return _calibration_bundle(root)['shares']


def scores_to_region_gains(
    raw_scores: Sequence[float],
    baseline_floor: Optional[float] = 0.22,
    *,
    root: Optional[str] = None,
) -> list[float]:
    """``scoresToRegionGains`` normalizing 7 nonnegative regional scores into 4-sig-fig ``region_gain``."""
    if len(raw_scores) != len(DATA_PRIOR_REGIONS):
        raise ValueError('脑区激活得分数组长度须为7')
    shares = dictionary_roi_shares(root)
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


def ernie_cortical_to_mni(native_mm: Sequence[float], *, root: Optional[str] = None) -> list[float]:
    """``ernieCorticalToMni`` closed-form 3D affine transform from Ernie native mm to MNI152 mm."""
    if len(native_mm) != 3 or not all(_is_finite_num(v) for v in native_mm):
        raise ValueError('坐标必须是有限的三维数值')
    nx, ny, nz = float(native_mm[0]), float(native_mm[1]), float(native_mm[2])
    affine = _calibration_bundle(root)['affine']
    return [
        affine[axis][0] * nx + affine[axis][1] * ny + affine[axis][2] * nz + affine[axis][3]
        for axis in range(3)
    ]


def parse_fmri_peak_table(text: str) -> list[dict[str, Any]]:
    """``parseFmriPeakTable`` parsing CSV, TSV, JSON, or whitespace-delimited MNI activation peaks."""
    trimmed = jsjson.js_trim(str(text))
    if not trimmed:
        raise ValueError('请输入或导入至少一个MNI激活峰值坐标')
    if trimmed.startswith('{') or trimmed.startswith('['):
        try:
            parsed = jsjson.parse(trimmed)
        except ValueError:
            raise ValueError('fMRI激活峰值JSON格式无效') from None
        peak_list = (
            parsed
            if isinstance(parsed, list)
            else parsed.get('peaks')
            if isinstance(parsed, dict) and isinstance(parsed.get('peaks'), list)
            else None
        )
        if not peak_list:
            raise ValueError('JSON中未找到peaks激活峰值列表')
        out_json: list[dict[str, Any]] = []
        for idx, item in enumerate(peak_list):
            if item is None or not isinstance(item, (dict, list)):
                raise ValueError(f'第{idx + 1}个峰值格式无效')
            rec: Mapping[str, Any] = item if isinstance(item, dict) else {}
            coords = (
                rec['mni_mm']
                if isinstance(rec.get('mni_mm'), list)
                else [
                    _coalesce(rec, 'x', 'x_mm'),
                    _coalesce(rec, 'y', 'y_mm'),
                    _coalesce(rec, 'z', 'z_mm'),
                ]
            )
            if len(coords) < 3:
                raise ValueError(f'第{idx + 1}个峰值的MNI坐标或平滑核无效')
            x, y, z = js_number(coords[0]), js_number(coords[1]), js_number(coords[2])
            stat_val = rec.get('stat', UNDEFINED)
            t_val = rec.get('t', UNDEFINED)
            stat_raw: Any = stat_val if stat_val is not UNDEFINED else (t_val if t_val is not UNDEFINED else 5.0)
            fwhm_val = rec.get('fwhm_mm', UNDEFINED)
            fwhm_raw: Any = fwhm_val if fwhm_val is not UNDEFINED else _DEFAULT_FWHM_MM
            stat = js_number(stat_raw)
            fwhm = js_number(fwhm_raw)
            if not all(math.isfinite(v) for v in (x, y, z, stat, fwhm)) or fwhm <= 1.0 or fwhm > 120.0:
                raise ValueError(f'第{idx + 1}个峰值的MNI坐标或平滑核无效')
            lbl = rec['label'] if isinstance(rec.get('label'), str) else f'Peak {idx + 1}'
            out_json.append({
                'label': lbl,
                'mni_mm': [x, y, z],
                'stat': abs(stat),
                'fwhm_mm': fwhm,
            })
        return out_json

    raw_lines = [jsjson.js_trim(line) for line in re.split(r'\r?\n', trimmed)]
    lines = [line for line in raw_lines if line and not line.startswith('#') and not line.startswith('//')]
    peaks: list[dict[str, Any]] = []
    for i, line in enumerate(lines):
        if re.search(r'[,\t;]', line):
            parts = [jsjson.js_trim(p) for p in re.split(r'[,\t;]+', line)]
        else:
            parts = JS_WHITESPACE_RE.split(line)
        parts = [p for p in parts if p]
        numeric_count = sum(1 for p in parts if p != '' and math.isfinite(js_number(p)))
        if i == 0 and numeric_count < 3:
            continue
        if len(parts) < 3:
            raise ValueError(f'第{i + 1}行至少需要x、y、z三个MNI毫米坐标')
        nums = [js_number(p) for p in parts]
        label: Optional[str] = None
        offset = 0
        if math.isnan(nums[0]) and len(parts) >= 4:
            label = parts[0]
            offset = 1
        x = js_number(parts[offset])
        y = js_number(parts[offset + 1])
        z = js_number(parts[offset + 2])
        stat = abs(js_number(parts[offset + 3])) if offset + 3 < len(parts) else 5.0
        fwhm = js_number(parts[offset + 4]) if offset + 4 < len(parts) else _DEFAULT_FWHM_MM
        if not all(math.isfinite(v) for v in (x, y, z, stat, fwhm)) or fwhm <= 1.0 or fwhm > 120.0:
            raise ValueError(f'第{i + 1}行包含无效数值（请检查MNI坐标、统计量t/Z与FWHM平滑核）')
        peaks.append({
            'label': label if label is not None else f'Peak {len(peaks) + 1}',
            'mni_mm': [x, y, z],
            'stat': stat,
            'fwhm_mm': fwhm,
        })
    if not peaks:
        raise ValueError('未解析到有效的MNI激活峰值行')
    return peaks


def project_mni_peaks_to_data_prior(
    peaks: Sequence[Mapping[str, Any]],
    *,
    rho: Optional[float] = 0.25,
    length_mm: Any = 20,
    baseline_floor: Optional[float] = 0.2,
    title: Optional[str] = None,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``projectMniPeaksToDataPrior`` projecting MNI activation peaks onto the 7 DK40 cortical regions."""
    if not peaks:
        raise ValueError('至少需要一个MNI激活峰值')
    norm_peaks = []
    for p in peaks:
        mni = p.get('mni_mm')
        if not isinstance(mni, (list, tuple)) or len(mni) != 3:
            raise ValueError('峰值须包含三维mni_mm坐标')
        raw_stat = p.get('stat', UNDEFINED)
        raw_fwhm = p.get('fwhm_mm', UNDEFINED)
        norm_peaks.append({
            'mni_mm': (js_number(mni[0]), js_number(mni[1]), js_number(mni[2])),
            'stat': abs(5.0 if _nullish(raw_stat) else js_number(raw_stat)),
            'fwhm_mm': _DEFAULT_FWHM_MM if _nullish(raw_fwhm) else js_number(raw_fwhm),
        })

    anchors = _calibration_bundle(root)['anchors']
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
        if val >= 0.25:
            active_sources += 1
        g = anchor['group_index']
        sums[g] += val
        counts[g] += 1

    raw_scores = [sums[i] / counts[i] if counts[i] > 0 else 0.0 for i in range(len(DATA_PRIOR_REGIONS))]
    rho_raw: Any = 0.25 if rho is None else rho
    floor_val = 0.2 if baseline_floor is None else baseline_floor
    len_val = None if (jsjson.is_number(rho_raw) and float(rho_raw) == 0.0) else (20 if length_mm is None else length_mm)
    prior = normalize_data_prior({
        'region_gain': scores_to_region_gains(raw_scores, floor_val, root=root),
        'rho': rho_raw,
        'length_mm': len_val,
    })
    assert prior is not None
    return {
        'prior': prior,
        'summary': {
            'source_kind': 'mni_peaks',
            'title': title if title is not None else f'fMRI 峰值激活映射（{len(norm_peaks)} 个峰值簇）',
            'active_sources': active_sources,
            'total_sources': len(anchors),
            'threshold': 0.25,
            'peak_count': len(norm_peaks),
            'raw_region_scores': raw_scores,
        },
    }


def _invert_4x4(m: Sequence[Sequence[float]]) -> list[list[float]]:
    aug = [
        [
            float(row[0]), float(row[1]), float(row[2]), float(row[3]),
            1.0 if i == 0 else 0.0,
            1.0 if i == 1 else 0.0,
            1.0 if i == 2 else 0.0,
            1.0 if i == 3 else 0.0,
        ]
        for i, row in enumerate(m)
    ]
    for col in range(4):
        pivot = col
        for r in range(col + 1, 4):
            if abs(aug[r][col]) > abs(aug[pivot][col]):
                pivot = r
        if abs(aug[pivot][col]) < 1e-12:
            raise ValueError('NIfTI空间仿射矩阵奇异，无法映射到MNI坐标')
        aug[col], aug[pivot] = aug[pivot], aug[col]
        div = aug[col][col]
        for j in range(col, 8):
            aug[col][j] /= div
        for r in range(4):
            if r == col:
                continue
            factor = aug[r][col]
            for j in range(col, 8):
                aug[r][j] -= factor * aug[col][j]
    return [row[4:8] for row in aug]


_GZIP_IN_CHUNK = 256 * 1024
_GZIP_OUT_CHUNK = 1024 * 1024


def decompress_gzip_if_needed(
    data: bytes | bytearray | memoryview,
    max_bytes: int = NIFTI_DECOMPRESSED_MAX_BYTES,
) -> bytes | bytearray:
    """Single-member streaming gzip decompression capped strictly at ``max_bytes`` (matching ``DecompressionStream('gzip')``).

    Streams compressed input in 256 KiB slices and decompressed output in 1 MiB steps into a single ``bytearray``,
    avoiding upfront ``max_bytes`` buffer allocation in ``zlib`` and the ``chunks`` + ``b''.join`` double-buffer peak.
    """
    mv = memoryview(data)
    if mv.format != 'B' or mv.ndim != 1:
        mv = mv.cast('B')
    if mv.nbytes < 2 or mv[0] != 0x1F or mv[1] != 0x8B:
        return data if isinstance(data, bytes) else bytes(mv)
    cap = int(max_bytes)
    if cap < 0:
        raise ValueError(NIFTI_DECOMPRESSED_TOO_LARGE)
    out = bytearray()
    total = 0
    try:
        decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
        offset = 0
        nbytes = mv.nbytes
        while offset < nbytes:
            end = min(offset + _GZIP_IN_CHUNK, nbytes)
            buf: bytes | memoryview = mv[offset:end]
            offset = end
            while len(buf) > 0:
                limit = min(_GZIP_OUT_CHUNK, cap + 1 - total)
                piece = decomp.decompress(buf, limit)
                total += len(piece)
                if total > cap:
                    out.clear()
                    raise ValueError(NIFTI_DECOMPRESSED_TOO_LARGE)
                if piece:
                    out.extend(piece)
                del piece
                if decomp.eof:
                    if len(decomp.unused_data) > 0 or offset < nbytes:
                        out.clear()
                        raise ValueError(NIFTI_GZIP_CORRUPTED)
                    break
                buf = decomp.unconsumed_tail
        tail = decomp.flush()
        if tail:
            total += len(tail)
            if total > cap:
                out.clear()
                raise ValueError(NIFTI_DECOMPRESSED_TOO_LARGE)
            out.extend(tail)
        del tail
        if not decomp.eof or len(decomp.unused_data) > 0:
            out.clear()
            raise ValueError(NIFTI_GZIP_CORRUPTED)
    except ValueError:
        out.clear()
        raise
    except zlib.error:
        out.clear()
        raise ValueError(NIFTI_GZIP_CORRUPTED) from None
    return out


def parse_nifti_header(data: bytes | bytearray | memoryview) -> dict[str, Any]:
    """``parseNiftiHeader`` decoding little-endian or big-endian NIfTI-1 348-byte headers."""
    buf = memoryview(data)
    if buf.nbytes < 352:
        raise ValueError('文件过小，不是有效的NIfTI-1三维统计图')
    hdr_le = struct.unpack_from('<i', buf, 0)[0]
    hdr_be = struct.unpack_from('>i', buf, 0)[0]
    if hdr_le != 348 and hdr_be != 348:
        raise ValueError('未检测到标准NIfTI-1文件头（sizeof_hdr != 348）')
    le = hdr_le == 348
    e = '<' if le else '>'

    ndim, nx, ny, nz, raw_d4, raw_d5 = struct.unpack_from(f'{e}6h', buf, 40)
    dim4 = max(1, raw_d4) if ndim >= 4 else 1
    dim5 = max(1, raw_d5) if ndim >= 5 else 1
    nt = dim4 * dim5
    if nx <= 0 or ny <= 0 or nz <= 0:
        raise ValueError('NIfTI体素维度无效')

    datatype, bitpix = struct.unpack_from(f'{e}2h', buf, 70)
    pixdim0, pix_dx, pix_dy, pix_dz = struct.unpack_from(f'{e}4f', buf, 76)
    qfac = -1.0 if pixdim0 < 0.0 else 1.0
    dx = abs(pix_dx) if js_truthy(abs(pix_dx)) else 1.0
    dy = abs(pix_dy) if js_truthy(abs(pix_dy)) else 1.0
    dz = abs(pix_dz) if js_truthy(abs(pix_dz)) else 1.0

    raw_vox_offset, raw_slope, raw_inter = struct.unpack_from(f'{e}3f', buf, 108)
    if math.isnan(raw_vox_offset):
        vox_offset: float | int = math.nan
    elif raw_vox_offset == math.inf:
        vox_offset = math.inf
    elif raw_vox_offset == -math.inf:
        vox_offset = 352
    else:
        vox_offset = max(352, math.floor(raw_vox_offset))
    scl_slope = 1.0 if (raw_slope == 0.0 or not math.isfinite(raw_slope)) else raw_slope
    scl_inter = raw_inter if math.isfinite(raw_inter) else 0.0
    qform_code, sform_code = struct.unpack_from(f'{e}2h', buf, 252)

    if sform_code > 0:
        r0 = list(struct.unpack_from(f'{e}4f', buf, 280))
        r1 = list(struct.unpack_from(f'{e}4f', buf, 296))
        r2 = list(struct.unpack_from(f'{e}4f', buf, 312))
        vox_to_mni = [r0, r1, r2, [0.0, 0.0, 0.0, 1.0]]
    elif qform_code > 0:
        b, c, d, qx, qy, qz = struct.unpack_from(f'{e}6f', buf, 256)
        a2 = max(0.0, 1.0 - (b * b + c * c + d * d))
        a = math.sqrt(a2)
        vox_to_mni = [
            [(a * a + b * b - c * c - d * d) * dx, 2.0 * (b * c - a * d) * dy, 2.0 * (b * d + a * c) * qfac * dz, qx],
            [2.0 * (b * c + a * d) * dx, (a * a + c * c - b * b - d * d) * dy, 2.0 * (c * d - a * b) * qfac * dz, qy],
            [2.0 * (b * d - a * c) * dx, 2.0 * (c * d + a * b) * dy, (a * a + d * d - c * c - b * b) * qfac * dz, qz],
            [0.0, 0.0, 0.0, 1.0],
        ]
    else:
        vox_to_mni = [
            [dx, 0.0, 0.0, -(nx * dx) / 2.0],
            [0.0, dy, 0.0, -(ny * dy) / 2.0],
            [0.0, 0.0, dz, -(nz * dz) / 2.0],
            [0.0, 0.0, 0.0, 1.0],
        ]

    return {
        'little_endian': le,
        'dims': [nx, ny, nz, nt],
        'datatype': datatype,
        'bitpix': bitpix,
        'vox_offset': vox_offset,
        'scl_slope': scl_slope,
        'scl_inter': scl_inter,
        'vox_to_mni': vox_to_mni,
        'mni_to_vox': _invert_4x4(vox_to_mni),
    }


def _dataview_offset(byte_offset: float, elem_bytes: int, nbytes: int) -> int:
    """ECMA-262 ``DataView`` ``ToIndex(byteOffset)`` and buffer bounds check."""
    if math.isnan(byte_offset) or byte_offset == 0.0:
        idx = 0
    elif not math.isfinite(byte_offset):
        raise ValueError('Invalid DataView offset')
    else:
        trunc = math.trunc(byte_offset)
        if trunc < 0 or trunc > _SAFE_INTEGER:
            raise ValueError('Invalid DataView offset')
        idx = int(trunc)
    if idx + elem_bytes > nbytes:
        raise ValueError('Offset is outside the bounds of the DataView')
    return idx


def _read_voxel(buf: memoryview, hdr: Mapping[str, Any], index: int | float) -> float:
    e = '<' if hdr['little_endian'] else '>'
    dt = int(hdr['datatype'])
    base_off = float(hdr['vox_offset'])
    idx_f = float(index)
    if dt == 2:
        raw = float(struct.unpack_from('B', buf, _dataview_offset(base_off + idx_f, 1, buf.nbytes))[0])
    elif dt == 256:
        raw = float(struct.unpack_from('b', buf, _dataview_offset(base_off + idx_f, 1, buf.nbytes))[0])
    elif dt == 4:
        raw = float(struct.unpack_from(f'{e}h', buf, _dataview_offset(base_off + idx_f * 2.0, 2, buf.nbytes))[0])
    elif dt == 512:
        raw = float(struct.unpack_from(f'{e}H', buf, _dataview_offset(base_off + idx_f * 2.0, 2, buf.nbytes))[0])
    elif dt == 8:
        raw = float(struct.unpack_from(f'{e}i', buf, _dataview_offset(base_off + idx_f * 4.0, 4, buf.nbytes))[0])
    elif dt == 16:
        raw = float(struct.unpack_from(f'{e}f', buf, _dataview_offset(base_off + idx_f * 4.0, 4, buf.nbytes))[0])
    elif dt == 64:
        raw = float(struct.unpack_from(f'{e}d', buf, _dataview_offset(base_off + idx_f * 8.0, 8, buf.nbytes))[0])
    else:
        raise ValueError(f'暂不支持该NIfTI体素数据类型（datatype={dt}），请导出为FLOAT32或INT16统计图')
    return raw * float(hdr['scl_slope']) + float(hdr['scl_inter']) if math.isfinite(raw) else 0.0


def nifti_volume_to_data_prior(
    data: bytes | bytearray | memoryview,
    *,
    stat_threshold: Optional[float] = 1.5,
    rho: Optional[float] = 0.25,
    length_mm: Any = 20,
    title: Optional[str] = None,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``niftiVolumeToDataPrior`` projecting a single-frame 3D NIfTI statistical map onto cortical ROIs."""
    buf = memoryview(data)
    hdr = parse_nifti_header(buf)
    nx, ny, nz, nt = hdr['dims']
    if nt > 1:
        raise ValueError(f'检测到4D多帧NIfTI图像（共{nt}帧），请导入单帧3D统计检验图（t/Z图）')
    bytes_per_vox = _NIFTI_DATATYPE_BYTES.get(hdr['datatype'])
    if not bytes_per_vox:
        raise ValueError(f"暂不支持该NIfTI体素数据类型（datatype={hdr['datatype']}），请导出为FLOAT32或INT16统计图")
    needed_bytes = hdr['vox_offset'] + nx * ny * nz * bytes_per_vox
    if buf.nbytes < needed_bytes:
        raise ValueError('NIfTI体素数据不完整或文件已截断')

    thresh = 1.5 if stat_threshold is None else float(js_number(stat_threshold))
    m2v = hdr['mni_to_vox']
    anchors = _calibration_bundle(root)['anchors']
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
                    mag = abs(_read_voxel(buf, hdr, idx))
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
    rho_raw: Any = 0.25 if rho is None else rho
    len_val = None if (jsjson.is_number(rho_raw) and float(rho_raw) == 0.0) else (20 if length_mm is None else length_mm)
    prior = normalize_data_prior({
        'region_gain': scores_to_region_gains(raw_scores, 0.2, root=root),
        'rho': rho_raw,
        'length_mm': len_val,
    })
    assert prior is not None
    return {
        'prior': prior,
        'summary': {
            'source_kind': 'nifti_volume',
            'title': title if title is not None else f'NIfTI 三维激活图 ({nx}×{ny}×{nz})',
            'active_sources': active_sources,
            'total_sources': len(anchors),
            'threshold': thresh,
            'dimensions': [nx, ny, nz],
            'raw_region_scores': raw_scores,
        },
    }


def build_synthetic_fmri_nifti(peaks: Sequence[Mapping[str, Any]]) -> bytes:
    """``buildSyntheticFmriNifti`` building a byte-identical 46x55x46 4 mm MNI152 FLOAT32 NIfTI-1 volume."""
    nx, ny, nz = 46, 55, 46
    step = 4.0
    origin = (-90.0, -126.0, -72.0)
    vox_offset = 352
    total_voxels = nx * ny * nz
    buf = bytearray(vox_offset + total_voxels * 4)

    struct.pack_into('<i', buf, 0, 348)
    struct.pack_into('<5h', buf, 40, 3, nx, ny, nz, 1)
    struct.pack_into('<2h', buf, 70, 16, 32)
    struct.pack_into('<4f', buf, 76, 1.0, step, step, step)
    struct.pack_into('<3f', buf, 108, float(vox_offset), 1.0, 0.0)
    struct.pack_into('<h', buf, 254, 4)
    struct.pack_into('<f', buf, 280, step)
    struct.pack_into('<f', buf, 292, origin[0])
    struct.pack_into('<f', buf, 300, step)
    struct.pack_into('<f', buf, 308, origin[1])
    struct.pack_into('<f', buf, 320, step)
    struct.pack_into('<f', buf, 324, origin[2])
    buf[344:348] = b'n+1\x00'

    norm_peaks = [
        (
            (js_number(p['mni_mm'][0]), js_number(p['mni_mm'][1]), js_number(p['mni_mm'][2])),
            5.0 if _nullish(p.get('stat', UNDEFINED)) else js_number(p['stat']),
            _DEFAULT_FWHM_MM if _nullish(p.get('fwhm_mm', UNDEFINED)) else js_number(p['fwhm_mm']),
        )
        for p in peaks
    ]

    for iz in range(nz):
        mz = origin[2] + iz * step
        for iy in range(ny):
            my = origin[1] + iy * step
            for ix in range(nx):
                mx = origin[0] + ix * step
                val = 0.0
                for (px, py, pz), stat, fwhm in norm_peaks:
                    sigma = fwhm / 2.354820045
                    d2 = (mx - px) ** 2 + (my - py) ** 2 + (mz - pz) ** 2
                    val += stat * js_exp(-d2 / (2.0 * sigma * sigma))
                idx = ix + nx * (iy + ny * iz)
                struct.pack_into('<f', buf, vox_offset + idx * 4, val)
    return bytes(buf)


def export_scenario_data_prior_json(
    prior: Mapping[str, Any],
    label: Optional[str] = 'fMRI / Scenario Prior',
) -> str:
    """``exportScenarioDataPriorJson`` byte-identical ``eeg-data-prior/1`` JSON writer."""
    checked = normalize_data_prior(prior)
    assert checked is not None
    lbl = 'fMRI / Scenario Prior' if label is None else str(label)
    gains_part = '_'.join(jsjson.number_to_string(g) for g in checked['region_gain'])
    rho_part = jsjson.number_to_string(checked['rho'])
    len_part = jsjson.number_to_string(0 if checked['length_mm'] is None else checked['length_mm'])
    doc = {
        'schema': DATA_PRIOR_SCHEMA,
        'id': f'scenario-{gains_part}-r{rho_part}-l{len_part}',
        'origin': 'scenario_or_fmri',
        'label': lbl,
        'request': checked,
        'regions': list(DATA_PRIOR_REGIONS),
        'atlas': 'dk40-six-roi-v1',
        'channels': [],
        'fit': {
            'kind': 'scenario_or_fmri',
            'fitted_region_gain': list(checked['region_gain']),
        },
    }
    return jsjson.stringify(doc, indent=2)
