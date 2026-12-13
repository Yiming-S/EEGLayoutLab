"""The native atlas of a scientific root for source simulation and cortex display: where its two files are, and their
reading, checked against the definition, the frozen source archive and the membership rule (``load_atlas``). The
regions and the selection of sources within them are ``eeglayoutlab.core.simulation.source_roi``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from ..core.simulation.source_roi import DEFINITION_ID, REGIONS
from . import data_files, resources

ATLAS_PATH = "webapp/public/models/ernie/source-roi.json"
DEFINITION_PATH = "webapp/public/models/ernie/source-roi-definition.json"
# The resources this module reads (``adapters.resources``): they enter the code identity of every worker that imports it.
RESOURCES = (ATLAS_PATH, DEFINITION_PATH)


def load_atlas(root: Path, inputs: dict, source_sha: str) -> dict:
    """The atlas and its definition, resources of the package in the code tree of ``root`` (phase 4, slice 13)."""
    plain = data_files.plain(root)
    raw = Path(resources.path(ATLAS_PATH, plain)).read_bytes()
    atlas = json.loads(raw)
    definition_raw = Path(resources.path(DEFINITION_PATH, plain)).read_bytes()
    definition = json.loads(definition_raw)
    if (atlas.get("schema") != "source-roi-atlas/1" or atlas.get("definition_id") != DEFINITION_ID
            or definition.get("id") != DEFINITION_ID or atlas.get("definition") != definition
            or atlas.get("definition_sha256") != hashlib.sha256(definition_raw).hexdigest()
            or atlas.get("source_inputs_sha256") != source_sha):
        raise ValueError("Atlas and frozen source archive identities do not match")
    if [group["id"] for group in definition["groups"]] != list(REGIONS):
        raise ValueError("Atlas ROI order is invalid")
    sources = atlas["generation_sources"]
    if len(sources) != 256 or [s["id"] for s in sources] != list(range(256)):
        raise ValueError("Atlas must retain all 256 original generation sources")
    for field, key in (("xyz_mm", "generation_xyz_mm"), ("normal", "generation_normals")):
        if not np.array_equal(np.asarray([s[field] for s in sources]), inputs[key]):
            raise ValueError(f"Atlas {field} differ from the frozen FEM source geometry")
    for source in sources:
        roi = source["roi_id"]
        if roi is not None and roi not in REGIONS:
            raise ValueError("Unknown source ROI")
        expected = 0 if roi is None else REGIONS.index(roi) + 1
        if source["material_index"] != expected or (source["mixed_roi_boundary"] and roi is not None):
            raise ValueError("Source membership conflicts with native mesh membership")
        labels = source["parent_atlas_labels"]
        names = atlas["atlas_label_names"]
        assigned = []
        for label in labels:
            parcel = names[label] if label >= 0 else "unlabeled"
            matching = [g["id"] for g in definition["groups"] if (0 if source["hemisphere"] == "lh" else 1) in g["hemispheres"] and parcel in g["parcels"]]
            if len(matching) > 1:
                raise ValueError("Overlapping atlas groups")
            assigned.append(matching[0] if matching else None)
        inherited = assigned[0] if len(set(assigned)) == 1 else None
        if len(labels) != 3 or inherited != roi:
            raise ValueError("Source ROI does not follow the three parent atlas labels")
    return {**atlas, "sha256": hashlib.sha256(raw).hexdigest()}
