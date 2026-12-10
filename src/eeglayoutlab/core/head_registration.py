"""Head-frame registration and balanced spatial region assignment (``webapp/lib/head-registration.ts`` &
``head-frame-import.ts``, U12): the public names of before, from the two parts the module became.

- The similarity, the registration and the balanced regions, on a parsed mapping:
  ``eeglayoutlab.core.geometry.registration``.
- ``ernie_landmarks``, ``landmark_similarity`` and ``place_on_ernie`` on the mapping of a root:
  ``eeglayoutlab.workflows.coordinates``.

New code imports from the two parts; this module only keeps the public names it had.
"""
from __future__ import annotations

from ..workflows.coordinates import ernie_landmarks, landmark_similarity, place_on_ernie
from .geometry.registration import (BALANCED_REGION_DESCRIPTION, LANDMARK_WEIGHT, MAX_ITERATIONS,
                                    REGION_ASSIGNMENT_METHOD, TOLERANCE_MM, UNIT_MM, assign_balanced_regions,
                                    imported_regions, region_sizes, register_head_points, similarity_fit)

__all__ = [
    'LANDMARK_WEIGHT', 'REGION_ASSIGNMENT_METHOD', 'UNIT_MM', 'BALANCED_REGION_DESCRIPTION',
    'ernie_landmarks', 'region_sizes', 'assign_balanced_regions',
    'similarity_fit', 'landmark_similarity', 'register_head_points',
    'place_on_ernie', 'imported_regions',
]
