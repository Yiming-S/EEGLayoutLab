"""Anthropometric & dual-view photo head personalization mirror (``webapp/lib/head-personalization.ts``): the public
names of before, from the parts the module became.

- The computation, on a parsed mapping: ``eeglayoutlab.core.geometry.personalization``.
- The exports: ``eeglayoutlab.adapters.formats.personalized_montage``.
- The functions that take a root, on the mapping of that root: ``eeglayoutlab.workflows.head_fit``.

New code imports from the parts; this module only keeps the public names it had.
"""
from __future__ import annotations

from ..adapters.formats.personalized_montage import (
    export_personalized_montage_csv, export_personalized_montage_json,
)
from ..workflows.head_fit import (
    calibrate_from_photo_landmarks, ernie_cranial_frame, ernie_fit_reference, ernie_head_measurements,
    morph_layout_to_subject, photo_nasion_inion_per_fit_length, subject_head_presets,
)
from .geometry.personalization import (
    PERSONALIZED_MONTAGE_SCHEMA, PHOTO_FRONT_CROWN_BELOW_TRAGI, PHOTO_SIDE_CROWN_BELOW_TRAGUS, Point3,
    STANDARD64_EQUATOR, cephalic_class_label, classify_cephalic_index, dimensions_from_circumference_and_ci,
    ellipse_circumference_mm, equator_measurements,
)

__all__ = [
    'PERSONALIZED_MONTAGE_SCHEMA', 'STANDARD64_EQUATOR', 'PHOTO_FRONT_CROWN_BELOW_TRAGI',
    'PHOTO_SIDE_CROWN_BELOW_TRAGUS', 'equator_measurements', 'ernie_head_measurements', 'ellipse_circumference_mm',
    'dimensions_from_circumference_and_ci', 'ernie_cranial_frame', 'ernie_fit_reference',
    'photo_nasion_inion_per_fit_length', 'classify_cephalic_index', 'cephalic_class_label', 'subject_head_presets',
    'calibrate_from_photo_landmarks', 'morph_layout_to_subject', 'export_personalized_montage_csv',
    'export_personalized_montage_json',
]
