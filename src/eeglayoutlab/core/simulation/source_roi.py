"""Shared native atlas membership for source simulation and cortex display: the six regions and the choice of the
generation sources of a request within them, from an atlas that was read and checked elsewhere (the workflow module
of the same name reads it from a scientific root)."""
from __future__ import annotations

import numpy as np

DEFINITION_ID = "dk40-six-roi-v1"
REGIONS = ("frontal", "central", "parietal", "occipital", "temporal_left", "temporal_right")


def region_indices(atlas: dict, xyz: np.ndarray, region: str, count: int) -> np.ndarray:
    # Anchors only rank candidates already inside the anatomical ROI. They can
    # never change ROI membership or pull a source across a boundary.
    from .source_reception import REGION_ANCHORS_MM
    available = np.array([s["id"] for s in atlas["generation_sources"] if s["roi_id"] == region], dtype=int)
    if region not in REGIONS or len(available) < count:
        raise ValueError(f"ROI {region} has fewer than {count} original generation sources")
    distance = np.sum((xyz[available] - np.asarray(REGION_ANCHORS_MM[region])) ** 2, axis=1)
    return available[np.lexsort((available, distance))[:count]]


def representatives(atlas: dict, xyz: np.ndarray) -> list[dict]:
    return [{"source_region": region, "generation_source_index": int(region_indices(atlas, xyz, region, 1)[0])}
            for region in REGIONS]


def select_sources(inputs: dict, request: dict) -> tuple[np.ndarray, np.ndarray, dict]:
    atlas = inputs["source_atlas"]
    xyz = np.asarray(inputs["generation_xyz_mm"])
    mode = request["mode"]
    if mode == "single_source":
        ids = np.array([request["source_index"]], dtype=int)
    elif mode == "multi_source":
        ids = region_indices(atlas, xyz, request["brain_region"], 6)
    else:
        ids = np.array([int(region_indices(atlas, xyz, r, 1)[0]) for r in REGIONS if r in request["brain_regions"]])
    weights = np.asarray(inputs["generation_area_weights"])[ids] if mode == "multi_source" else np.ones(len(ids))
    weights = weights / weights.sum()
    selected = [atlas["generation_sources"][i] for i in ids]
    source = {
        "mode": mode, "region": request.get("brain_region", mode),
        "region_definition": DEFINITION_ID, "atlas_sha256": atlas["sha256"],
        "source_regions": [s["roi_id"] for s in selected],
        "source_parcels": [s["parcel_names"] for s in selected],
        "source_hemispheres": [s["hemisphere"] for s in selected],
        "source_parent_triangles": [s["parent_triangle"] for s in selected],
        "selection_method": "Membership from original native-parent-face DK40 atlas labels; nearest-to-fixed-anchor ranking only within each ROI; unassigned or mixed-ROI faces excluded from grouped modes",
        "coordinate_axes": atlas["coordinate_system"], "xyz_mm": xyz[ids].tolist(),
        "patch_count": len(ids), "generation_source_indices": ids.tolist(),
        "bank_source_indices": (int(inputs["dictionary_count"]) + ids).tolist(),
        "patch_area_weights": weights.tolist(), "source_power_weights": weights.tolist(),
        "source_weight_definition": "normalized existing generation-area weights" if mode == "multi_source" else "equal 1/K source-moment power weights, not cortical-area weights",
    }
    if mode == "single_source":
        source["source_index"] = int(ids[0])
    return ids, weights, source
