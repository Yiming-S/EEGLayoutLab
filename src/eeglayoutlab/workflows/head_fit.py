"""A layout fitted to a head, sized for hardware and ranked by coverage, on the model data of a scientific root.

Each function is the one of ``eeglayoutlab.core.geometry`` (``personalization``, ``sizing``, ``ranking``) or of
``eeglayoutlab.adapters.formats.hardware_cad`` of the same name, given the Ernie-MNI mapping of ``root`` (for
``None`` the root in force, ``adapters.model_data``). The mapping is read when the function first needs it
(``mapping_of``), so what the caller gave is checked before a root that is not there is met, as it was when these
functions loaded the mapping themselves.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

from ..adapters.formats import hardware_cad
from ..adapters.model_data import mapping_of
from ..core.geometry import personalization, ranking, sizing
from ..core.geometry.sizing import Point3

__all__ = [
    'ernie_head_measurements', 'ernie_cranial_frame', 'ernie_fit_reference', 'photo_nasion_inion_per_fit_length',
    'subject_head_presets', 'calibrate_from_photo_landmarks', 'morph_layout_to_subject', 'analyze_hardware_sizing',
    'electrode_local_frame', 'export_hardware_openscad', 'reference_targets', 'rank_layouts',
]


def ernie_head_measurements(root: Optional[str] = None) -> dict[str, float]:
    """``ERNIE_HEAD_MEASUREMENTS`` (``C = 600.69 mm``, ``CI = 74.72``)."""
    return personalization.ernie_head_measurements(mapping_of(root))


def ernie_cranial_frame(root: Optional[str] = None) -> dict[str, Any]:
    """``ERNIE_CRANIAL_FRAME`` fiducial coordinate frame and dimensions."""
    return personalization.ernie_cranial_frame(mapping_of(root))


def ernie_fit_reference(root: Optional[str] = None) -> dict[str, float]:
    """``ERNIE_FIT_REFERENCE`` (``L = 217.73 mm``, ``W = 162.69 mm``)."""
    return personalization.ernie_fit_reference(mapping_of(root))


def photo_nasion_inion_per_fit_length(root: Optional[str] = None) -> float:
    """``PHOTO_NASION_INION_PER_FIT_LENGTH`` (~0.927)."""
    return personalization.photo_nasion_inion_per_fit_length(mapping_of(root))


def subject_head_presets(root: Optional[str] = None) -> list[dict[str, Any]]:
    """``SUBJECT_HEAD_PRESETS`` from ``webapp/lib/head-personalization.ts``."""
    return personalization.subject_head_presets(mapping_of(root))


def calibrate_from_photo_landmarks(
    front: Mapping[str, Any],
    side: Mapping[str, Any],
    circumference_mm: float,
    label: Optional[str] = '头型照片标定个体',
    *,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``calibrateFromPhotoLandmarks`` camera-distance-invariant dual-photo anthropometric calibration."""
    return personalization.calibrate_from_photo_landmarks(
        front, side, circumference_mm, label, mapping=mapping_of(root)
    )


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
    return personalization.morph_layout_to_subject(
        template_xyz_mm, region_indices, profile, electrode_names, min_spacing_mm, mapping=mapping_of(root)
    )


def analyze_hardware_sizing(
    template_xyz_mm: Sequence[Sequence[float]],
    region_indices: Sequence[Any],
    *,
    design_name: Optional[str] = '当前电极布局',
    sizing_mode: Optional[str] = 'three_size_sml',
    electrode_names: Optional[Sequence[Any]] = None,
    parameters: Optional[Mapping[str, Any]] = None,
    min_spacing_mm: Optional[float] = 4.0,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``analyzeHardwareSizing`` computing S/M/L coordinates, plunger strokes, tangential drifts, and mount recommendations."""
    return sizing.analyze_hardware_sizing(
        template_xyz_mm, region_indices, design_name=design_name, sizing_mode=sizing_mode,
        electrode_names=electrode_names, parameters=parameters, min_spacing_mm=min_spacing_mm,
        mapping=mapping_of(root)
    )


def electrode_local_frame(
    electrode: Mapping[str, Any],
    report: Mapping[str, Any],
    *,
    root: Optional[str] = None,
) -> dict[str, Point3]:
    """``electrodeLocalFrame`` deterministic right-handed orthonormal basis ``[tangent, binormal, normal]`` (``det = +1``)."""
    return sizing.electrode_local_frame(electrode, report, mapping=mapping_of(root))


def export_hardware_openscad(report: Mapping[str, Any], locale: str='zh-CN', *, root: Optional[str] = None) -> str:
    """``exportHardwareOpenScad`` byte-identical parametric OpenSCAD 3D jig script writer."""
    return hardware_cad.export_hardware_openscad(report, locale, mapping=mapping_of(root))


def reference_targets(root: Optional[str] = None) -> list[list[float]]:
    """The 64 standard64 positions in Ernie native millimetres (``golden.standard64.xyz_mm`` of the mapping file)."""
    return ranking.reference_targets(mapping_of(root))


def rank_layouts(
    items: Sequence[dict[str, Any]],
    targets: Optional[Sequence[Sequence[float]]] = None,
    *,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """Field and geometry rankings of one pool of layouts.

    Each item is ``{'id': str, 'xyz_mm': [[x, y, z], ...], 'field_relative': number}``. Both rankings use the same
    complete, coordinate-distinct pool: ``rows`` by field retention, highest first; ``geometry_rows`` by coverage
    distance, shortest first. Exact ties are ordered by id. Among items with identical positions the smallest id
    is kept. An empty or non-string id is left out as ``invalid_record_id`` and listed under the id ``''``.
    ``excluded`` lists every item left out with its reason, sorted by id, and ``exclusion_counts`` counts the
    reasons. The items are not changed.
    """
    return ranking.rank_layouts(items, targets, mapping=mapping_of(root))
