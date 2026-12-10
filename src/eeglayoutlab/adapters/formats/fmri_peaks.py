"""fMRI activation peaks as text and as records: MNI coordinates, a statistic and a smoothing kernel
(``parseFmriPeakTable`` and the peak reading of ``webapp/lib/fmri-prior.ts``).

``parse_fmri_peak_table`` reads CSV, TSV, JSON or whitespace-delimited text into peak records;
``normalized_peaks`` turns peak records, as a caller or a file gives them, into the plain numbers a projection takes
(``eeglayoutlab.core.models.cortical_prior.project_peaks``): there a missing or null statistic is 5 and a missing or
null kernel 20 mm, and numbers are coerced as ``Number`` does. The table has its own defaults and limits, written at
``parse_fmri_peak_table``.
"""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, Optional, Sequence

from ...core.jsmath import JS_WHITESPACE_RE, js_number
from ...compat.jsvalues import UNDEFINED
from ...schemas import jsjson

__all__ = ['DEFAULT_FWHM_MM', 'parse_fmri_peak_table', 'normalized_peaks']

DEFAULT_FWHM_MM = 20.0
_DEFAULT_FWHM_MM = DEFAULT_FWHM_MM


def _nullish(value: Any) -> bool:
    return value is None or value is UNDEFINED


def _coalesce(obj: Mapping[str, Any], k1: str, k2: str) -> Any:
    v1 = obj.get(k1, UNDEFINED)
    return obj.get(k2, UNDEFINED) if _nullish(v1) else v1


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


def normalized_peaks(peaks: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Peak records as ``{mni_mm: (x, y, z), stat, fwhm_mm}`` of plain numbers: at least one peak, each with three
    coordinates; the statistic's magnitude, 5 when missing or null; the kernel, 20 mm when missing or null."""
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
    return norm_peaks
