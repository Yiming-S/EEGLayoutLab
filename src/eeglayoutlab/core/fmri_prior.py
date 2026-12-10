"""Cognitive scenario presets & fMRI MNI/NIfTI cortical prior projection mirror (``webapp/lib/fmri-prior.ts``): the
names of before, from the three parts the module became.

- Reading and writing: ``eeglayoutlab.adapters.formats`` (``nifti``: gzip, header, voxels, the synthetic volume;
  ``fmri_peaks``: peak tables; ``data_prior_file``: the ``eeg-data-prior/1`` file and the prior of a request).
- Computing: ``eeglayoutlab.core.models.cortical_prior`` (the presets, the rule of a prior, the calibration, scores
  to gains, peaks and volumes to regional scores), which reads no file.
- The use cases on the model data of a root: ``eeglayoutlab.workflows.fmri_prior``; the ROI atlas of a root is read
  by ``eeglayoutlab.adapters.model_data``.

Pure Python stdlib, ``schemas.jsjson`` and ``core.jsmath`` only (no ``json``, no ``numpy``, no ``pydantic``, no
``nibabel``), producing byte-identical ``eeg-data-prior/1`` files to the TypeScript implementation. New code imports
from the three parts; this module only keeps the 22 public names it had.
"""
from __future__ import annotations

from ..adapters.formats.data_prior_file import (DATA_PRIOR_SCHEMA, data_prior_from_file,
                                                export_scenario_data_prior_json, normalize_data_prior)
from ..adapters.formats.fmri_peaks import parse_fmri_peak_table
from ..adapters.formats.nifti import (NIFTI_DECOMPRESSED_MAX_BYTES, NIFTI_DECOMPRESSED_TOO_LARGE, NIFTI_GZIP_CORRUPTED,
                                      build_synthetic_fmri_nifti, decompress_gzip_if_needed, parse_nifti_header)
from ..adapters.model_data import load_roi_atlas
from ..workflows.fmri_prior import (dictionary_roi_shares, ernie_cortical_to_mni, nifti_volume_to_data_prior,
                                    project_mni_peaks_to_data_prior, scores_to_region_gains)
from .models.cortical_prior import (DATA_PRIOR_LENGTHS_MM, DATA_PRIOR_REGIONS, SCENARIO_PRIOR_PRESETS,
                                    exact_scenario_preset, scenario_preset_for)

__all__ = [
    'DATA_PRIOR_SCHEMA',
    'DATA_PRIOR_REGIONS',
    'DATA_PRIOR_LENGTHS_MM',
    'NIFTI_DECOMPRESSED_MAX_BYTES',
    'NIFTI_DECOMPRESSED_TOO_LARGE',
    'NIFTI_GZIP_CORRUPTED',
    'SCENARIO_PRIOR_PRESETS',
    'normalize_data_prior',
    'data_prior_from_file',
    'scenario_preset_for',
    'exact_scenario_preset',
    'load_roi_atlas',
    'dictionary_roi_shares',
    'scores_to_region_gains',
    'ernie_cortical_to_mni',
    'parse_fmri_peak_table',
    'project_mni_peaks_to_data_prior',
    'decompress_gzip_if_needed',
    'parse_nifti_header',
    'nifti_volume_to_data_prior',
    'build_synthetic_fmri_nifti',
    'export_scenario_data_prior_json',
]
