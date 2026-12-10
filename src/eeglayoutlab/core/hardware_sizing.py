"""Multi-size S/M/L hardware tolerance & OpenSCAD 3D jig mirror (``webapp/lib/hardware-sizing.ts`` &
``hardware-cad-exports.ts``): the public names of before, from the parts the module became.

- The computation, on a parsed mapping: ``eeglayoutlab.core.geometry.sizing``.
- The exports: ``eeglayoutlab.adapters.formats.hardware_cad``.
- The functions that take a root, on the mapping of that root: ``eeglayoutlab.workflows.head_fit``.

New code imports from the parts; this module only keeps the public names it had.
"""
from __future__ import annotations

from ..adapters.formats.hardware_cad import export_hardware_cad_csv, export_hardware_cad_json, hardware_cad_filename
from ..workflows.head_fit import analyze_hardware_sizing, electrode_local_frame, export_hardware_openscad
from .geometry.sizing import (
    DEFAULT_HARDWARE_PARAMETERS, HARDWARE_GEOMETRY_PARAMETER_IDS, HARDWARE_PARAMETER_FIELDS,
    HARDWARE_PARAMETER_GROUPS, HARDWARE_PARAMETER_SOURCE_LABEL, HARDWARE_SIZING_SCHEMA,
    HARDWARE_TIER_FACTOR_MESSAGE, Point3, changed_hardware_parameter_keys, classify_pod_mount,
    coerce_hardware_parameters, format_circumference_cm, format_mount_limit_mm, format_percentile_tag,
    hardware_archetypes, hardware_parameter_record, hardware_parameter_source, hardware_parameter_sources,
    hardware_parameter_value, is_example_hardware_parameter, pod_mount_label, size_outline_scale,
    validate_hardware_parameters, with_hardware_parameter,
)

__all__ = [
    'HARDWARE_SIZING_SCHEMA', 'DEFAULT_HARDWARE_PARAMETERS', 'HARDWARE_PARAMETER_SOURCE_LABEL',
    'HARDWARE_PARAMETER_FIELDS', 'HARDWARE_PARAMETER_GROUPS', 'HARDWARE_GEOMETRY_PARAMETER_IDS',
    'HARDWARE_TIER_FACTOR_MESSAGE', 'coerce_hardware_parameters', 'hardware_parameter_value',
    'with_hardware_parameter', 'is_example_hardware_parameter', 'hardware_parameter_source',
    'hardware_parameter_sources', 'changed_hardware_parameter_keys', 'validate_hardware_parameters',
    'format_percentile_tag', 'format_circumference_cm', 'format_mount_limit_mm', 'hardware_archetypes',
    'size_outline_scale', 'classify_pod_mount', 'pod_mount_label', 'analyze_hardware_sizing',
    'hardware_parameter_record', 'export_hardware_cad_csv', 'export_hardware_cad_json', 'hardware_cad_filename',
    'electrode_local_frame', 'export_hardware_openscad',
]
