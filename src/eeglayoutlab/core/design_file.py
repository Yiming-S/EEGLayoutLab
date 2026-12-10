"""Electrode design validation and CSV/JSON parsing (``webapp/lib/design-decision.ts``, U12): the public names of
before, from the three parts the module became.

- The rule of a design and the names of its electrodes by a parsed mapping: ``eeglayoutlab.core.geometry.electrode_design``.
- The CSV and JSON of a design: ``eeglayoutlab.adapters.formats.design_file``.
- The default names on the mapping of a root: ``eeglayoutlab.workflows.coordinates``.

New code imports from the three parts; this module only keeps the public names it had.
"""
from __future__ import annotations

from ..adapters.formats.design_file import design_csv, parse_design
from ..workflows.coordinates import default_electrode_names, nearest_cap_labels
from .geometry.electrode_design import (ELECTRODES, MIN_ELECTRODES, MIN_REGION_ELECTRODES, scientific_design,
                                        validate_design)

__all__ = ['validate_design', 'scientific_design', 'design_csv', 'parse_design', 'nearest_cap_labels',
           'default_electrode_names']
