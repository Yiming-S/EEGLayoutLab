"""MNE-Python ``.elc`` and EEGLAB ``.sfp`` montage exporters and readers (``webapp/lib/montage-files.ts`` &
``head-frame-import.ts``, U12): the public names of before, from the two parts the module became.

- Reading and writing the two formats, on a parsed mapping: ``eeglayoutlab.adapters.formats.montage_files``.
- The exporters and ``parse_montage_file`` on the mapping of a root: ``eeglayoutlab.workflows.coordinates``.

New code imports from the two parts; this module only keeps the public names it had.
"""
from __future__ import annotations

from ..adapters.formats.montage_files import read_eeglab_sfp, read_mne_elc, read_montage_file
from ..workflows.coordinates import export_eeglab_sfp, export_mne_elc, parse_montage_file

__all__ = [
    'export_mne_elc', 'export_eeglab_sfp',
    'read_mne_elc', 'read_eeglab_sfp', 'read_montage_file', 'parse_montage_file',
]
