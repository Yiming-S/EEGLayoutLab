"""BIDS electrode pairs and 10-05 label lists (``webapp/lib/bids-electrodes.ts``, U12, U13), with 8 to 64 electrodes
(plan 0005 slice 4): the public names of before, from the two parts the module became.

- Reading and writing the files, on a parsed mapping: ``eeglayoutlab.adapters.formats.bids_electrodes``.
- ``parse_bids_electrodes``, ``export_bids_electrodes`` and ``parse_electrode_labels`` on the mapping of a root:
  ``eeglayoutlab.workflows.coordinates``.

New code imports from the two parts; this module only keeps the public names it had.
"""
from __future__ import annotations

from ..adapters.formats.bids_electrodes import (COORDINATE_DESCRIPTION, HEAD_COLUMNS, MNI_DESCRIPTION, PAIR_ERROR,
                                                POSITION_PROVENANCE, REGION_DESCRIPTION, SPARSE_REGION_DESCRIPTION,
                                                bids_needs_mni_surface, export_mni_bids_electrodes)
from ..workflows.coordinates import export_bids_electrodes, parse_bids_electrodes, parse_electrode_labels

__all__ = [
    'POSITION_PROVENANCE', 'REGION_DESCRIPTION', 'SPARSE_REGION_DESCRIPTION', 'bids_needs_mni_surface', 'parse_bids_electrodes',
    'export_bids_electrodes', 'export_mni_bids_electrodes', 'parse_electrode_labels',
]
