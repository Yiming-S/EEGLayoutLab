"""The v1 source/reception request on a scientific root: its inputs, the code of its result and its run.

``load_inputs`` checks the resolved record, reads the frozen forward bank that the root's pointer names (its SHA256
against the pointer and the report, the saved coordinates against the bank's by exact equality) and names the code
of the result, the import closure of the worker (``code_identity``); ``run_experiment`` runs one request. The
calculation is ``eeglayoutlab.core.simulation.source_reception``, which reads no file. No FEM is computed here.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from typing import Callable

import numpy as np
import scipy

from ..adapters import data_files
from ..adapters import code_identity
from ..core.simulation.source_reception import (ALGORITHM_VERSION, _finite_matrix, exact_layout_rows,
                                                           simulate, validate_request)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _contained(root: Path, value: object) -> Path:
    if not isinstance(value, str):
        raise ValueError("Bank pointer path must be a string")
    path = (root / value).resolve()
    if not data_files.inside(root, path) or not path.is_file():
        raise ValueError("Bank pointer must resolve to an existing file inside the repository")
    return path


def load_inputs(root: Path, payload: object) -> tuple[dict, dict, dict, dict]:
    root = data_files.resolved(root)
    if not isinstance(payload, dict) or set(payload) != {"request", "record"}:
        raise ValueError("Input must contain exactly request and resolved record")
    request = validate_request(payload["request"])
    record = payload["record"]
    if not isinstance(record, dict) or record.get("id") != request["record_id"]:
        raise ValueError("Resolved record ID differs from requested record_id")
    if record.get("status", "completed") != "completed":
        raise ValueError("Only completed saved layouts can enter the source experiment")
    layout = record.get("layout")
    if not isinstance(layout, dict):
        raise ValueError("This record does not contain a complete saved layout")
    xyz = _finite_matrix(layout.get("xyzMm"), 64, "layout.xyzMm")
    ref = _finite_matrix(layout.get("referenceXyzMm"), 64, "layout.referenceXyzMm")
    pointer_path = root / "results/v2/current_multiregion_bank.json"
    pointer = json.loads(pointer_path.read_text())
    bank_path = _contained(root, pointer["path"])
    report_path = _contained(root, pointer["report"])
    report = json.loads(report_path.read_text())
    digest = sha256_file(bank_path)
    if digest != pointer.get("sha256") or digest != report.get("array_sha256"):
        raise ValueError("FEM bank SHA256 does not match its pointer and report")
    with np.load(bank_path, allow_pickle=False) as bank:
        reference_xyz = bank["reference_xyz_mm"]
        if not np.array_equal(ref, reference_xyz):
            raise ValueError("Saved standard-64 coordinates differ from the bank's exact reference coordinates")
        n = int(bank["dictionary_source_count"])
        reference_h = bank["reference_leadfield_v_per_am"]
        if np.array_equal(xyz, reference_xyz):
            indices = None
            candidate_h = reference_h.copy()
        else:
            indices = exact_layout_rows(xyz, bank["candidate_xyz_mm"])
            candidate_h = bank["candidate_leadfield_v_per_am"][indices]
        inputs = {
            "baseline_h": reference_h, "candidate_h": candidate_h,
            "baseline_xyz_mm": reference_xyz, "candidate_xyz_mm": xyz,
            "dictionary_count": n, "area_weights": bank["source_area_weights"],
            "generation_xyz_mm": bank["generation_xyz_mm"],
            "generation_area_weights": bank["generation_area_weights"],
        }
    if n != 4096 or reference_h.shape != (64, n + len(inputs["generation_xyz_mm"])):
        raise ValueError("This protocol requires the frozen 4096-source dictionary and its generation bank")
    provenance = {
        "algorithm_version": ALGORITHM_VERSION, "bank_path": str(data_files.relative(root, bank_path)),
        "bank_sha256": digest, "pointer_sha256": sha256_file(pointer_path),
        "bank_report_sha256": sha256_file(report_path), "record_id": request["record_id"],
        "record_dataset_id": record.get("dataset_id"), "record_label": record.get("label"),
        "resolved_record_sha256": hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest(),
        "candidate_bank_indices": None if indices is None else indices.tolist(),
        "code_sha256": code_identity.digests(data_files.plain(root), "run_source_reception"),
        "head_model": "Ernie single-template FEM", "fem_recomputed": False,
        "layout_optimized": False, "independent_head_validation": False,
        "anatomical_atlas_used": False, "physiological_artifact_forward_model": False,
        "classification_accuracy_computed": False, "source_localization_computed": False,
        "source_generation_bank": "256 off-dictionary fixed-normal cortical source locations",
        "python": sys.version, "numpy": np.__version__, "scipy": scipy.__version__,
        "thread_limit": 2,
        "formal_population_ar": False,
    }
    return request, record, inputs, provenance


def run_experiment(root: Path, payload: object, progress: Callable[..., None] = lambda **kwargs: None) -> dict:
    progress(stage="loading", progress=.05, message="校验记录与已有FEM矩阵；不重新计算头模型")
    request, record, inputs, provenance = load_inputs(root, payload)
    result = simulate(inputs, request, progress)
    result["layout"] = {key: record["layout"][key] for key in ("xyzMm", "referenceXyzMm", "regionIndices") if key in record["layout"]}
    result["provenance"] = provenance
    return result
