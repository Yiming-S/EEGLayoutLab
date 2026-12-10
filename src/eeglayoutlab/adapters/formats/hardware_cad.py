"""A hardware sizing report as CAD files, byte for byte the interface's: the CSV and JSON of
``webapp/lib/hardware-sizing.ts`` (``exportHardwareCadCsv``, ``exportHardwareCadJson``) and the parametric OpenSCAD
jig script and file names of ``webapp/lib/hardware-cad-exports.ts`` (``exportHardwareOpenScad``,
``hardwareCadFilename``).

The report of ``core.geometry.sizing.analyze_hardware_sizing`` in, text out. The OpenSCAD writer places each
electrode in its local frame (``core.geometry.sizing.electrode_local_frame``), takes Ernie's cranial frame from the
parsed Ernie-MNI ``mapping`` and derives the half-axes of the S/M/L outlines from the report's archetypes; the
sizes, strokes, drifts and mounts are the report's.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from ...core.geometry.personalization import dimensions_from_circumference_and_ci, ernie_cranial_frame
from ...core.geometry.sizing import (HARDWARE_SIZING_SCHEMA, _js_to_string, _pick, coerce_hardware_parameters,
                                     electrode_local_frame, hardware_parameter_record)
from ...core.jsmath import js_number, to_fixed
from ...schemas import jsjson

__all__ = [
    'export_hardware_cad_csv', 'export_hardware_cad_json', 'hardware_cad_filename', 'export_hardware_openscad',
]

_BUILT_IN_DESIGN_NAMES_EN: dict[str, str] = {
    '当前电极布局': 'Current electrode layout',
    '12导前额+双耳周头戴参考示例': '12-ch Frontal + Bilateral Ear Headset Reference',
    '研究草稿布局': 'Study Draft Layout',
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
    mapping: Mapping[str, Any],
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

    frame = ernie_cranial_frame(mapping)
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
        loc = electrode_local_frame(e, report, mapping=mapping)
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
