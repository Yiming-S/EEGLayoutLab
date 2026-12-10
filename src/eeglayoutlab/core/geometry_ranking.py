"""Geometric coverage of a layout and the two rankings of one pool (``webapp/lib/layout-geometry-ranking.ts``): the
public names of before, from the parts the module became.

- The computation, on a parsed mapping: ``eeglayoutlab.core.geometry.ranking``.
- The functions that take a root, on the mapping of that root: ``eeglayoutlab.workflows.head_fit``.

New code imports from the parts; this module only keeps the public names it had.
"""
from __future__ import annotations

from ..workflows.head_fit import rank_layouts, reference_targets
from .geometry.ranking import MAX_ELECTRODES, MIN_ELECTRODES, coordinate_key, coverage_distance_mm

__all__ = [
    'reference_targets', 'coverage_distance_mm', 'coordinate_key', 'rank_layouts',
]
