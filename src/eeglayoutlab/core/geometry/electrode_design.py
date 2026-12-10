"""The rule of an electrode design and the names of its electrodes (the design part of
``webapp/lib/design-decision.ts``, U12).

``validate_design``, like ``validateDesign``, accepts designs of 8 to 64 points (plan 0005, decision K4): one region
label per point, 1/2/3/4/6 regions numbered from zero with at least 2 electrodes each in any allocation, and, when
given, one electrode name per point. A 64-point design keeps every rule and message, balanced regions included.
``default_electrode_names`` is ``defaultElectrodeNames``: E1 … E64 for 64 points, the nearest unused 10-05 cap labels
for 8 to 63, by the cap of the parsed Ernie-MNI ``mapping`` it is given.

Values in, values out: the CSV and JSON of a design are ``eeglayoutlab.adapters.formats.design_file``, and the
mapping of a root is read by ``eeglayoutlab.adapters.model_data``.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Optional

from ...schemas import jsjson
from ..coordinate_source import validate_coordinate_source

__all__ = ['ELECTRODES', 'MIN_ELECTRODES', 'MIN_REGION_ELECTRODES', 'validate_design', 'scientific_design',
           'nearest_cap_labels', 'default_electrode_names']


def _finite(n: Any) -> bool:
    return jsjson.is_number(n) and math.isfinite(float(n))


def _utf16_codes(value: str) -> list[int]:
    data = value.encode('utf-16-le', errors='surrogatepass')
    return [data[i] | (data[i + 1] << 8) for i in range(0, len(data), 2)]


def _has_name_control(value: str) -> bool:
    return any(code < 32 or code == 127 for code in _utf16_codes(value))


def _point_key(p: list[float]) -> str:
    return ','.join(jsjson.number_to_string(float(v)) for v in p)


ELECTRODES = 64
MIN_ELECTRODES = 8
MIN_REGION_ELECTRODES = 2


def _design_count(points: Any) -> int:
    """``designCount``: the count of 8 to 63 points, otherwise 64."""
    return len(points) if isinstance(points, list) and MIN_ELECTRODES <= len(points) < ELECTRODES else ELECTRODES


def _names_message(count: int) -> str:
    return f'需要{count}个不重复的电极名称，每个名称最多128个字符且不含控制字符。'


def validate_design(inp: Any) -> dict[str, Any]:
    """``validateDesign(input)`` from ``webapp/lib/design-decision.ts``."""
    if (
        not isinstance(inp, dict)
        or inp.get('schema') != 'eeg-electrode-design/1'
        or inp.get('coordinate_system') != 'ernie_native_mm'
        or inp.get('unit') != 'mm'
    ):
        raise ValueError('坐标须为本App的Ernie原生毫米坐标；请使用导出模板。其他头模或坐标系需先完成配准。')
    xyz = inp.get('xyz_mm')
    # 64 points keep validateDesign's checks; an array of 8 to 63 points is a K-point design.
    count = _design_count(xyz)
    if (
        not isinstance(xyz, list)
        or len(xyz) != count
        or any(not isinstance(p, list) or len(p) != 3 or not all(_finite(v) for v in p) for p in xyz)
    ):
        if isinstance(xyz, list) and len(xyz) != count:
            raise ValueError('需要8–64行有限数值坐标，每行包含x、y、z。')
        raise ValueError(f'需要{count}行有限数值坐标，每行包含x、y、z。')
    if len({_point_key(p) for p in xyz}) != count:
        raise ValueError(f'{count}个电极坐标必须互不重复。')
    if any(abs(float(v)) > 500.0 for p in xyz for v in p):
        raise ValueError('坐标超出Ernie毫米坐标输入范围，请检查单位和配准。')
    regions = inp.get('region_indices')
    if not isinstance(regions, list):
        raise ValueError('需要区域标签数组。')
    if count < ELECTRODES and len(regions) != count:
        raise ValueError(f'需要{count}个区域标签，每个电极一个。')
    distinct = {int(float(v)) if jsjson.is_integer(v) else repr(v) for v in regions}
    r = len(distinct)
    if (
        r not in (1, 2, 3, 4, 6)
        or len(regions) != count
        or any(not jsjson.is_integer(v) or float(v) < 0 or float(v) >= r for v in regions)
    ):
        raise ValueError('区域标签须从0连续编号，区域数量为1、2、3、4或6。')
    int_regions = [int(float(v)) for v in regions]
    counts = sorted((sum(1 for n in int_regions if n == i) for i in range(r)), reverse=True)
    if count == ELECTRODES:
        if any(counts[i] != (64 // r + (1 if i < 64 % r else 0)) for i in range(r)):
            raise ValueError('每区电极数须均衡分配，总数64。')
    elif counts[-1] < MIN_REGION_ELECTRODES:
        raise ValueError('每个区域至少需要2个电极。')
    has_names = 'electrode_names' in inp and inp['electrode_names'] is not None
    if 'electrode_names' in inp and inp['electrode_names'] is None:
        # JSON null is not undefined: Array.isArray(null) is false in JS!
        raise ValueError(_names_message(count))
    if has_names:
        names = inp['electrode_names']
        if (
            not isinstance(names, list)
            or len(names) != count
            or len({n for n in names if isinstance(n, str)}) != count
            or any(
                not isinstance(n, str)
                or not jsjson.js_trim(n)
                or len(_utf16_codes(n)) > 128
                or _has_name_control(n)
                for n in names
            )
        ):
            raise ValueError(_names_message(count))
    raw_name = inp.get('name')
    name = jsjson.slice_utf16(raw_name, 100) if isinstance(raw_name, str) else '导入布局'
    out: dict[str, Any] = {
        'schema': 'eeg-electrode-design/1',
        'coordinate_system': 'ernie_native_mm',
        'unit': 'mm',
        'name': name,
        'xyz_mm': [[float(v) for v in p] for p in xyz],
        'region_indices': int_regions,
    }
    if has_names:
        out['electrode_names'] = list(inp['electrode_names'])
    if 'source_metadata' in inp:
        out['source_metadata'] = validate_coordinate_source(inp['source_metadata'])
    return out


def _cap_labels(mapping: Mapping[str, Any]) -> list[tuple[str, float, float, float]]:
    """``CAP_LABELS``: the 10-05 cap on Ernie's skin without T3/T4/T5/T6, the aliases of T7/T8/P7/P8."""
    labels = mapping['labels']
    aliases = labels['aliases']
    return [(str(label), float(x), float(y), float(z)) for label, x, y, z in labels['positions_mm']
            if str(label).upper() not in aliases]


def nearest_cap_labels(points: list[list[float]], *, mapping: Mapping[str, Any]) -> list[str]:
    """``nearestCapLabels(points)``: the nearest unused 10-05 cap label of each point, greedy by distance with ties to
    the earlier point, then the earlier label."""
    cap = _cap_labels(mapping)
    if len(points) > len(cap) or any(
        not isinstance(p, (list, tuple)) or len(p) != 3 or not all(_finite(v) for v in p) for p in points
    ):
        raise ValueError(f'需要最多{len(cap)}个有限三维坐标。')
    pairs = []
    for i, p in enumerate(points):
        px, py, pz = float(p[0]), float(p[1]), float(p[2])
        for j, (_, x, y, z) in enumerate(cap):
            dx, dy, dz = px - x, py - y, pz - z
            pairs.append((dx * dx + dy * dy + dz * dz, i, j))
    pairs.sort()
    names: list[Optional[str]] = [None] * len(points)
    used = [False] * len(cap)
    left = len(points)
    for _, i, j in pairs:
        if not left:
            break
        if names[i] is not None or used[j]:
            continue
        names[i] = cap[j][0]
        used[j] = True
        left -= 1
    return [name for name in names if name is not None]


def default_electrode_names(points: list[list[float]], *, mapping: Mapping[str, Any]) -> list[str]:
    """``defaultElectrodeNames(points)``: E1 … E64 for 64 points, the nearest unused 10-05 cap labels otherwise."""
    if len(points) == ELECTRODES:
        return [f'E{i + 1}' for i in range(ELECTRODES)]
    return nearest_cap_labels(points, mapping=mapping)


def scientific_design(design: dict[str, Any]) -> dict[str, Any]:
    validated = validate_design(design)
    validated.pop('electrode_names', None)
    validated.pop('source_metadata', None)
    return validated
