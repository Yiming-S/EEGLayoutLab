"""Electrode coordinates in and out on the model data of a scientific root: BIDS pairs, 10-05 label lists,
``.elc`` and ``.sfp`` montages, the default names of a design and the placement of head points on Ernie.

Each function is the one of ``eeglayoutlab.adapters.formats`` or ``eeglayoutlab.core.geometry`` of the same name,
given the Ernie-MNI mapping of ``root`` (for ``None`` the root in force, ``adapters.model_data``). The mapping is
read when the function first needs it (``mapping_of``), so what the caller gave is checked before a root that is
not there is met, as it was when these functions loaded the mapping themselves. ``export_bids_electrodes`` read
it earlier than it used it, so it is given the mapping already read.
"""
from __future__ import annotations

from typing import Any, Optional

from ..adapters.formats import bids_electrodes, montage_files
from ..adapters.model_data import load_mapping, mapping_of
from ..core.geometry import electrode_design, registration
from ..core.geometry.ernie_surface import ErnieMniSurface

__all__ = [
    'nearest_cap_labels', 'default_electrode_names', 'export_mne_elc', 'export_eeglab_sfp', 'parse_montage_file',
    'parse_bids_electrodes', 'export_bids_electrodes', 'parse_electrode_labels', 'ernie_landmarks',
    'landmark_similarity', 'place_on_ernie',
]


def nearest_cap_labels(points: list[list[float]], *, root: Optional[str] = None) -> list[str]:
    """``nearestCapLabels(points)`` on the cap of the root's mapping."""
    return electrode_design.nearest_cap_labels(points, mapping=mapping_of(root))


def default_electrode_names(points: list[list[float]], *, root: Optional[str] = None) -> list[str]:
    """``defaultElectrodeNames(points)``: E1 … E64 for 64 points, the nearest unused 10-05 cap labels otherwise."""
    return electrode_design.default_electrode_names(points, mapping=mapping_of(root))


def export_mne_elc(inp: dict[str, Any], *, root: Optional[str] = None, validate: bool = True) -> dict[str, str]:
    """``exportMneElc``: ASA ``.elc`` file."""
    return montage_files.export_mne_elc(inp, mapping=mapping_of(root), validate=validate)


def export_eeglab_sfp(inp: dict[str, Any], *, root: Optional[str] = None, validate: bool = True) -> dict[str, str]:
    """``exportEeglabSfp``: BESA/EGI ``.sfp`` file."""
    return montage_files.export_eeglab_sfp(inp, mapping=mapping_of(root), validate=validate)


def parse_montage_file(
    file: dict[str, str],
    surface: Optional[ErnieMniSurface],
    *,
    unit: Optional[str] = None,
    region_count: Optional[int] = None,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``parseMontageFile`` from ``webapp/lib/head-frame-import.ts``: 8 to 64 electrodes (plan 0005 slice 4)."""
    return montage_files.parse_montage_file(file, surface, unit=unit, region_count=region_count,
                                            mapping=mapping_of(root))


def parse_bids_electrodes(
    files: list[dict[str, str]],
    surface: Optional[ErnieMniSurface] = None,
    *,
    region_count: Optional[int] = None,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``parseBIDSElectrodes`` from ``webapp/lib/bids-electrodes.ts``."""
    return bids_electrodes.parse_bids_electrodes(files, surface, region_count=region_count, mapping=mapping_of(root))


def export_bids_electrodes(
    inp: dict[str, Any],
    *,
    root: Optional[str] = None,
    validate: bool = True,
    region_description: Optional[str] = None,
) -> list[dict[str, str]]:
    """``exportBIDSElectrodes`` from ``webapp/lib/bids-electrodes.ts``. The design is checked, then the mapping is
    read, then the files are written: this one read the mapping before it looked further at the design."""
    design = electrode_design.validate_design(inp) if validate else inp
    return bids_electrodes.export_bids_electrodes(design, mapping=load_mapping(root), validate=False,
                                                  region_description=region_description)


def parse_electrode_labels(
    file: dict[str, str],
    *,
    region_count: Optional[int] = None,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """``parseElectrodeLabels`` from ``webapp/lib/bids-electrodes.ts``."""
    return bids_electrodes.parse_electrode_labels(file, region_count=region_count, mapping=mapping_of(root))


def ernie_landmarks(root: Optional[str] = None) -> dict[str, list[float]]:
    """The nasion and the two preauricular points of Ernie, by the root's mapping."""
    return registration.ernie_landmarks(mapping_of(root))


def landmark_similarity(
    from_lm: dict[str, list[float]],
    to_lm: Optional[dict[str, list[float]]] = None,
    *,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """The similarity that carries ``from_lm`` onto ``to_lm``, or onto Ernie's landmarks by the root's mapping."""
    return registration.landmark_similarity(from_lm, to_lm, mapping=mapping_of(root))


def place_on_ernie(
    points: list[list[float]],
    landmarks: dict[str, list[float]],
    surface: Optional[ErnieMniSurface],
    inp: dict[str, Any],
    *,
    root: Optional[str] = None,
) -> dict[str, Any]:
    """Points of a head frame on Ernie, by the surface's mapping or, without a surface, the root's."""
    return registration.place_on_ernie(points, landmarks, surface, inp, mapping=mapping_of(root))
