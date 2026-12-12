"""The v2 source/reception request on a scientific root: its source catalog, inputs, code identity and run.

``get_source_catalog`` reads the frozen generation sources and their atlas for the interface; ``load_inputs`` checks
the resolved record, takes the forward fields of its layout from the forward provider (64 points or K = 8 to 63),
reads the atlas when the request names a region definition and names the code of the result, the import closure of
the worker (``code_identity``) after the code rows of the forward field; ``run_experiment`` runs one request. The
calculation is ``eeglayoutlab.core.simulation.source_reception_v2``, which reads no file.

``source_roi`` here is the core module of that name (the regions and the choice of sources within them); the reading
of a root's atlas is ``load_atlas``, taken by name from ``eeglayoutlab.adapters.source_roi``.
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Callable

import numpy as np
import scipy

from ..adapters import data_files
from ..adapters import code_identity
from ..adapters.source_roi import load_atlas
from ..core.simulation import source_roi
from ..core.simulation.source_reception_v2 import (ALGORITHM_VERSION, COORDINATE_SYSTEM, CROSS_REGION_ORDER,
                                                              GENERATION_COUNT, SCHEMA_VERSION, _generation_geometry,
                                                              simulate, validate_request)

CATALOG_SCHEMA_VERSION = "source-catalog/1"


def get_source_catalog(root: Path) -> dict:
    """Read-only catalog for the UI; no FEM, noise generation, or simulation."""
    from ..forward.reception_forward_provider import load_frozen_source_catalog

    catalog, provenance = load_frozen_source_catalog(data_files.resolved(root))
    xyz, normals = _generation_geometry(catalog)
    atlas = load_atlas(data_files.resolved(root), catalog, provenance["source_inputs_sha256"])
    if int(catalog["dictionary_count"]) != 4096:
        raise ValueError("The catalog must share the frozen 4096-source reconstruction prior")
    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "coordinate_system": COORDINATE_SYSTEM,
        "coordinate_unit": "mm", "normal_unit": "dimensionless unit vector",
        "orientation_mode": "fixed_cortical_normal",
        "source_count": GENERATION_COUNT, "dictionary_source_count": 4096,
        "region_definition": source_roi.DEFINITION_ID,
        "atlas_sha256": atlas["sha256"],
        "roi_definition": atlas["definition"],
        "sources": atlas["generation_sources"],
        "cross_region_order": list(CROSS_REGION_ORDER),
        "cross_region_representatives": [
            {**entry, "xyz_mm": xyz[entry["generation_source_index"]].tolist(),
             "bank_source_index": 4096 + entry["generation_source_index"],
             "normal": normals[entry["generation_source_index"]].tolist()}
            for entry in source_roi.representatives(atlas, xyz)],
        "provenance": provenance,
        "limitations": [
            "These are the original off-dictionary generation locations, not a continuous draggable source model.",
            "The normal is an immutable physical direction used in the stored FEM column, not an editable arrow.",
            "ROIs merge native DK40 labels using the published mapping table; mixed-ROI boundary faces and ungrouped parcels remain unassigned. The head model is Ernie.",
        ],
    }


def load_inputs(root: Path, payload: object, progress: Callable[..., None] | None = None) -> tuple[dict, dict, dict, dict]:
    from ..forward.reception_forward_provider import load_reception_forward

    root = data_files.resolved(root)
    if not isinstance(payload, dict) or set(payload) != {"request", "record"}:
        raise ValueError("Input must contain exactly request and the resolved saved record")
    request = validate_request(payload["request"])
    record = payload["record"]
    if not isinstance(record, dict) or record.get("id") != request["record_id"]:
        raise ValueError("Resolved record ID does not match the requested record_id")
    if record.get("status") != "completed" or not isinstance(record.get("layout"), dict):
        raise ValueError("Version 2 requires a completed saved layout, never a design preview")
    if request["mode"] == "multi_source" and not request.get("region_definition") and record.get("dataset_id") != "design_evaluation":
        raise ValueError("Existing bank-layout multi-source experiments remain on v1; v2 multi_source is for completed native-coordinate design_evaluation records")
    provider_progress = None if progress is None else lambda fraction, message: progress(
        stage="forward", progress=.05 + .10 * float(np.clip(fraction, 0., 1.)), message=message)
    inputs, provenance = load_reception_forward(root, record, progress=provider_progress, allow_native=True)
    _generation_geometry(inputs)
    if request.get("region_definition"):
        inputs["source_atlas"] = load_atlas(root, inputs, provenance["source_inputs_sha256"])
        provenance["source_atlas_sha256"] = inputs["source_atlas"]["sha256"]
        provenance["source_roi_definition"] = source_roi.DEFINITION_ID
    if int(inputs["dictionary_count"]) != 4096:
        raise ValueError("A v2 forward record must retain the frozen 4096-source reconstruction prior")
    provenance = {
        **provenance,
        "algorithm_version": ALGORITHM_VERSION, "schema_version": SCHEMA_VERSION,
        "record_id": request["record_id"], "record_dataset_id": record["dataset_id"],
        "record_label": record.get("label"),
        "code_sha256": {**provenance.get("code_sha256", {}), **code_identity.digests(data_files.plain(root), "run_source_reception_v2")},
        "python": sys.version, "numpy": np.__version__, "scipy": scipy.__version__,
        "thread_limit": 1, "layout_optimized": False,
        "orientation_mode": "fixed_cortical_normal", "free_orientation_computed": False,
        "independent_head_validation": False, "formal_population_ar": False,
        "classification_accuracy_computed": False, "source_localization_computed": False,
        "physiological_artifact_forward_model": False,
    }
    return request, record, inputs, provenance


def run_experiment(root: Path, payload: object, progress: Callable[..., None] = lambda **kwargs: None) -> dict:
    progress(stage="loading", progress=.05, message="校验冻结源法向、布局身份及前向数据来源")
    request, record, inputs, provenance = load_inputs(root, payload, progress)
    result = simulate(inputs, request, progress)
    result["layout"] = {key: record["layout"][key] for key in ("xyzMm", "referenceXyzMm", "regionIndices")}
    result["provenance"] = provenance
    return result
