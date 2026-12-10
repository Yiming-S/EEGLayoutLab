"""The fMRI and scenario prior from the model data of a root (``webapp/lib/fmri-prior.ts``, use case by use case).

Each function finds the Ernie-MNI mapping and the ROI atlas of a scientific root (``root``; the repository root for
``None``), reads what it is given with ``eeglayoutlab.adapters.formats``, computes with
``eeglayoutlab.core.models.cortical_prior`` and returns the prior with a summary. The order of the checks is the
interface's: the number of scores, the point, the peaks and the volume are checked before the model data is read;
the threshold, ``rho``, ``length_mm`` and the floor are read after it, with the result.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from ..adapters.formats.data_prior_file import normalize_data_prior
from ..adapters.formats.fmri_peaks import normalized_peaks
from ..adapters.formats.nifti import read_nifti_volume
from ..core.ernie_mni import load_mapping
from ..core.jsmath import js_number
from ..core.models.cortical_prior import (PEAK_ACTIVATION_THRESHOLD, calibration, check_point, check_region_scores,
                                          native_to_mni, noise_condition, project_peaks, project_volume, region_gains)
from ..jobs import nodepath
from ..jobs.runtime import repository_root
from ..schemas import jsjson

__all__ = ['load_roi_atlas', 'dictionary_roi_shares', 'scores_to_region_gains', 'ernie_cortical_to_mni',
           'project_mni_peaks_to_data_prior', 'nifti_volume_to_data_prior']

_ATLAS_MEMO: dict[str, dict[str, Any]] = {}
# (id(mapping), id(atlas)) -> (mapping, atlas, calibration). Both loaders keep one object per file, so there is one
# entry per root; the two objects are held and compared, so an id is never taken for another object's.
_CALIB_MEMO: dict[tuple[int, int], tuple[Any, Any, dict[str, Any]]] = {}


def load_roi_atlas(root: Optional[str] = None) -> dict[str, Any]:
    """Loads and caches ``R/webapp/public/models/ernie/source-roi.json``."""
    resolved = repository_root(nodepath.resolve(root) if root else None)
    path = nodepath.join(resolved, 'webapp/public/models/ernie/source-roi.json')
    cached = _ATLAS_MEMO.get(path)
    if cached is not None:
        return cached
    data = jsjson.parse(Path(path).read_text(encoding='utf-8'))
    _ATLAS_MEMO[path] = data
    return data


def _calibration_bundle(root: Optional[str] = None) -> dict[str, Any]:
    """The calibration of the root's mapping and atlas (``cortical_prior.calibration``), computed once for them."""
    mapping = load_mapping(root)
    atlas = load_roi_atlas(root)
    key = (id(mapping), id(atlas))
    cached = _CALIB_MEMO.get(key)
    if cached is not None and cached[0] is mapping and cached[1] is atlas:
        return cached[2]
    bundle = calibration(mapping, atlas)
    _CALIB_MEMO[key] = (mapping, atlas, bundle)
    return bundle


def dictionary_roi_shares(root: Optional[str] = None) -> tuple[float, ...]:
    """``DICTIONARY_ROI_SHARES`` 7-region dictionary area weights."""
    return _calibration_bundle(root)['shares']


def scores_to_region_gains(
    raw_scores: Sequence[float],
    baseline_floor: Optional[float] = 0.22,
    *,
    root: Optional[str] = None,
) -> list[float]:
    """``scoresToRegionGains`` normalizing 7 nonnegative regional scores into 4-sig-fig ``region_gain``."""
    check_region_scores(raw_scores)
    return region_gains(raw_scores, baseline_floor, dictionary_roi_shares(root))


def ernie_cortical_to_mni(native_mm: Sequence[float], *, root: Optional[str] = None) -> list[float]:
    """``ernieCorticalToMni`` closed-form 3D affine transform from Ernie native mm to MNI152 mm."""
    check_point(native_mm)
    point = (float(native_mm[0]), float(native_mm[1]), float(native_mm[2]))  # read before the model data, as before
    return native_to_mni(point, _calibration_bundle(root)['affine'])


def project_mni_peaks_to_data_prior(
    peaks: Sequence[Mapping[str, Any]],
    *,
    rho: Optional[float] = 0.25,
    length_mm: Any = 20,
    baseline_floor: Optional[float] = 0.2,
    title: Optional[str] = None,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``projectMniPeaksToDataPrior`` projecting MNI activation peaks onto the 7 DK40 cortical regions."""
    norm_peaks = normalized_peaks(peaks)
    anchors = _calibration_bundle(root)['anchors']
    raw_scores, active_sources = project_peaks(norm_peaks, anchors)
    rho_raw, len_val = noise_condition(rho, length_mm)
    floor_val = 0.2 if baseline_floor is None else baseline_floor
    prior = normalize_data_prior({
        'region_gain': scores_to_region_gains(raw_scores, floor_val, root=root),
        'rho': rho_raw,
        'length_mm': len_val,
    })
    assert prior is not None
    return {
        'prior': prior,
        'summary': {
            'source_kind': 'mni_peaks',
            'title': title if title is not None else f'fMRI 峰值激活映射（{len(norm_peaks)} 个峰值簇）',
            'active_sources': active_sources,
            'total_sources': len(anchors),
            'threshold': PEAK_ACTIVATION_THRESHOLD,
            'peak_count': len(norm_peaks),
            'raw_region_scores': raw_scores,
        },
    }


def nifti_volume_to_data_prior(
    data: bytes | bytearray | memoryview,
    *,
    stat_threshold: Optional[float] = 1.5,
    rho: Optional[float] = 0.25,
    length_mm: Any = 20,
    title: Optional[str] = None,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``niftiVolumeToDataPrior`` projecting a single-frame 3D NIfTI statistical map onto cortical ROIs."""
    volume = read_nifti_volume(data)
    nx, ny, nz = volume.dims
    thresh = 1.5 if stat_threshold is None else float(js_number(stat_threshold))
    anchors = _calibration_bundle(root)['anchors']
    raw_scores, active_sources = project_volume(volume.dims, volume.mni_to_vox, volume.voxel, anchors, thresh)
    rho_raw, len_val = noise_condition(rho, length_mm)
    prior = normalize_data_prior({
        'region_gain': scores_to_region_gains(raw_scores, 0.2, root=root),
        'rho': rho_raw,
        'length_mm': len_val,
    })
    assert prior is not None
    return {
        'prior': prior,
        'summary': {
            'source_kind': 'nifti_volume',
            'title': title if title is not None else f'NIfTI 三维激活图 ({nx}×{ny}×{nz})',
            'active_sources': active_sources,
            'total_sources': len(anchors),
            'threshold': thresh,
            'dimensions': [nx, ny, nz],
            'raw_region_scores': raw_scores,
        },
    }
