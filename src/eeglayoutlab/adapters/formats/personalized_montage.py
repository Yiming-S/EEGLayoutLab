"""A personalized montage as CSV and as JSON (``exportPersonalizedMontageCsv`` and ``exportPersonalizedMontageJson``
of ``webapp/lib/head-personalization.ts``), byte for byte the interface's.

The result of ``core.geometry.personalization.morph_layout_to_subject`` in, text out; nothing is computed here.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

from ...core.geometry.personalization import (PERSONALIZED_MONTAGE_SCHEMA, _js_to_string, _normalize_profile,
                                              _pick_field)
from ...core.jsmath import js_number, to_fixed
from ...schemas import jsjson

__all__ = ['export_personalized_montage_csv', 'export_personalized_montage_json']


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
