"""An electrode design as CSV and as JSON (``designCSV`` and ``parseDesign`` of ``webapp/lib/design-decision.ts``,
U12). The CSV parser takes 8 to 64 rows (plan 0005 slice 4); 64 rows keep their message.

Text in, a design out, and back; the rule a design must meet is ``core.geometry.electrode_design.validate_design``,
which this module calls and does not repeat.
"""
from __future__ import annotations

import re
from typing import Any

from ...core import jsmath
from ...core.geometry.electrode_design import _design_count, validate_design
from ...schemas import jsjson

__all__ = ['design_csv', 'parse_design']

_CSV_QUOTE_RE = re.compile(r'[",\r\n]')


def _js_str(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return jsjson.number_to_string(value)
    return str(value)


def design_csv(design: dict[str, Any]) -> str:
    """``designCSV`` from ``webapp/lib/design-decision.ts``."""
    names = design.get('electrode_names')
    lines = [
        '# coordinate_system=ernie_native_mm; unit=mm; region=zero_based',
        'electrode,region,x_mm,y_mm,z_mm',
    ]
    for i, p in enumerate(design['xyz_mm']):
        el_name = names[i] if names else f'E{i + 1}'
        cells = []
        for val in (el_name, design['region_indices'][i], p[0], p[1], p[2]):
            cell = _js_str(val)
            if _CSV_QUOTE_RE.search(cell) or jsjson.js_trim(cell) != cell:
                cell = '"' + cell.replace('"', '""') + '"'
            cells.append(cell)
        lines.append(','.join(cells))
    return '\n'.join(lines)


def _trim_start(text: str) -> str:
    i = 0
    while i < len(text) and text[i] in jsjson.JS_TRIM:
        i += 1
    return text[i:]


def parse_design(text: str, name: str = '导入布局') -> dict[str, Any]:
    """``parseDesign(text, name)`` from ``webapp/lib/design-decision.ts``."""
    if _trim_start(text).startswith('{'):
        return validate_design(jsjson.parse(text))
    normalized = text.replace('\r\n', '\n').rstrip('\n')
    rows = normalized.split('\n') if normalized or text == '' else ['']
    first = rows.pop(0) if rows else None
    second = rows.pop(0) if rows else None
    if (
        first is None
        or jsjson.js_trim(first) != '# coordinate_system=ernie_native_mm; unit=mm; region=zero_based'
        or second is None
        or jsjson.js_trim(second) != 'electrode,region,x_mm,y_mm,z_mm'
    ):
        raise ValueError('CSV须包含模板的坐标系声明和表头。')
    parsed_cells: list[list[str]] = []
    for row in rows:
        cells: list[str] = []
        value = ''
        quoted = False
        closed = False
        i = 0
        while i < len(row):
            c = row[i]
            if quoted:
                if c == '"' and i + 1 < len(row) and row[i + 1] == '"':
                    value += '"'
                    i += 1
                elif c == '"':
                    quoted = False
                    closed = True
                else:
                    value += c
            elif c == ',':
                cells.append(value)
                value = ''
                closed = False
            elif c == '"' and not value and not closed:
                quoted = True
            else:
                if closed or c == '"':
                    raise ValueError('CSV引号格式无效。')
                value += c
            i += 1
        if quoted:
            raise ValueError('CSV引号格式无效。')
        cells.append(value)
        parsed_cells.append(cells)
    # 64 rows keep the template's check and message; 8 to 63 rows are a K-point design (plan 0005, decision K4).
    count = _design_count(parsed_cells)
    if (
        len(parsed_cells) != count
        or any(len(p) != 5 or any(not jsjson.js_trim(x) for x in p) for p in parsed_cells)
        or len({p[0] for p in parsed_cells}) != count
    ):
        raise ValueError(
            f'CSV需要{count}行不重复的电极名称和完整数值。' if len(parsed_cells) == count
            else 'CSV需要8–64行不重复的电极名称和完整数值。'
        )
    return validate_design({
        'schema': 'eeg-electrode-design/1',
        'coordinate_system': 'ernie_native_mm',
        'unit': 'mm',
        'name': name,
        'xyz_mm': [[jsmath.js_number(x) for x in p[2:]] for p in parsed_cells],
        'region_indices': [jsmath.js_number(p[1]) for p in parsed_cells],
        'electrode_names': [p[0] for p in parsed_cells],
    })
