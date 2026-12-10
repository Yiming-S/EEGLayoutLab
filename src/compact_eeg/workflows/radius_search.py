"""A radius search from its request to its result: the inputs, the scoring engines and the final scores.

``LocalRadiusComputer`` loads and checks the forward bank and the candidate geometry once, builds the scoring engine
of a noise model or data prior (the variants share the signal caches), and for a request builds the domain
(``compact_eeg.geometry.radius_domain``), selects the centre combinations, runs the search
(``compact_eeg.local_radius_compute.bounded_radius_search``), validates the winner, scores it directly from its
frozen points and assembles the result with its provenance. It reads files and writes none.

The search itself, its constructions, its budget and the request rules stay in ``compact_eeg.local_radius_compute``,
which still gives ``LocalRadiusComputer`` under its own name.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import scipy

from ..artifacts import sha256_file
from ..geometry.radius_domain import MIN_ADAPTIVE_REGION_ELECTRODES, RadiusDomain
from ..layout_search_metrics import COMPOSITE_WEIGHTS, LayoutSearchMetrics
from ..local_radius_compute import (ALGORITHM_VERSION, SEARCH_BUDGET, SEED, bounded_radius_search, check_time_limit,
                                    request_rois, search_seed, select_radius_center_combinations, stop_last,
                                    validate_request)
from ..packing_pilot import build_surface_edge_graph
from ..prototype_localization import evaluate_grid_localization
from .. import noise_models
from ..surface import vertex_area_weights

__all__ = ["LocalRadiusComputer"]


class LocalRadiusComputer:
    """Reusable process-local covariance bank; no native FEM or filesystem writes."""

    def __init__(self, root, progress=lambda **kwargs: None, *, ernie_fields=True):
        self.root = Path(root).resolve()
        progress(stage="loading", message="加载并校验本地前向模型", progress=.03)
        pointer_path = self.root / "results/v2/current_multiregion_bank.json"
        pointer = json.loads(pointer_path.read_text())
        bank_path, geometry_path = self.root / pointer["path"], self.root / pointer["candidates"]
        bank_report_path = self.root / pointer["report"]
        bank_report = json.loads(bank_report_path.read_text())
        bank_sha, geometry_sha = sha256_file(bank_path), sha256_file(geometry_path)
        if bank_sha != pointer["sha256"] or geometry_sha != bank_report["candidate_sha256"]:
            raise ValueError("Forward bank or geometry SHA256 mismatch")
        from ..surface_admissibility import load_admissibility
        eligible, admission = load_admissibility(self.root, geometry_sha)
        with np.load(geometry_path, allow_pickle=False) as g, np.load(bank_path, allow_pickle=False) as h:
            self.vertices, self.faces, self.bank_ids = g["surface_vertices_m"], g["surface_triangles"], g["candidate_vertex_indices"]
            if not np.array_equal(self.bank_ids, h["candidate_vertex_indices"]):
                raise ValueError("Forward and geometry bank ordering mismatch")
            self.candidate_xyz_mm, self.reference_xyz_mm = h["candidate_xyz_mm"], h["reference_xyz_mm"]
            if not np.allclose(self.vertices[self.bank_ids] * 1000, self.candidate_xyz_mm, atol=1e-10, rtol=0):
                raise ValueError("Bank millimetre coordinates differ from original surface vertices")
            self.masks = {str(name): g["surface_roi_masks"][:, i] for i, name in enumerate(g["roi_names"])}
            self.centers = {k.removeprefix("centers_"): g[k] for k in g.files if k.startswith("centers_")}
            self.masks = {name: mask & eligible for name, mask in self.masks.items()}
            self.centers = {name: ids[self.masks[name][ids]] for name, ids in self.centers.items()}
            # A search on another head rebinds every field (workflows/head_search.py): Ernie's are not read.
            self.hc, self.hb = ((h["candidate_leadfield_v_per_am"], h["reference_leadfield_v_per_am"]) if ernie_fields
                                else (None, None))
            self.n = int(h["dictionary_source_count"])
            self.weights, self.generation_weights = h["source_area_weights"], h["generation_area_weights"]
            self.source_xyz_mm, self.generation_xyz_mm = h["source_xyz_mm"], h["generation_xyz_mm"]
        progress(stage="loading", message="构建共享信号协方差缓存", progress=.12)
        self.adjacency = build_surface_edge_graph(self.vertices, self.faces).adjacency
        self.areas = vertex_area_weights(self.vertices, self.faces) * 10000
        self.engine = LayoutSearchMetrics(
            self.hc[:, :self.n], self.hb[:, :self.n], self.weights,
            dictionary_xyz_mm=self.source_xyz_mm,
        ) if ernie_fields else None
        self._engines = {None: self.engine} if ernie_fields else {}
        dependency_names = ["__init__.py", "protocol.py", "local_radius_compute.py", "area_budget_study.py", "artifacts.py", "layout_search_metrics.py", "noise_models.py",
            "multiregion_geometry.py", "multiregion_search.py", "packing_pilot.py", "prototype_localization.py",
            "surface.py", "metrics.py", "inverse_pilot.py", "fixed64_geometry.py", "surface_admissibility.py",
            "geometry/__init__.py", "geometry/radius_domain.py", "scoring.py", "workflows/__init__.py",
            "workflows/radius_search.py"]
        dependencies = [self.root / "src/compact_eeg" / name for name in dependency_names]
        dependencies.append(self.root / "scripts/run_local_radius_compute.py")
        self.provenance = {**admission, "algorithm_version": ALGORITHM_VERSION, "head_model": "Ernie single template",
            "bank_path": pointer["path"], "bank_sha256": bank_sha, "geometry_path": pointer["candidates"],
            "geometry_sha256": geometry_sha, "pointer_sha256": sha256_file(pointer_path),
            "bank_report_sha256": sha256_file(bank_report_path),
            "code_sha256": {str(p.relative_to(self.root)): sha256_file(p) for p in dependencies},
            "python": sys.version, "numpy": np.__version__, "scipy": scipy.__version__,
            "candidate_count": len(self.bank_ids), "dictionary_source_count": self.n,
            "generation_source_count": len(self.generation_xyz_mm), "noise_repetitions": 16,
            "source_moment_am": 1e-8, "nominal_reference_snr_db": noise_models.REFERENCE_SNR_DB, "thread_limit": 2,
            "minimum_chord_spacing_mm": 4, "physical_electrode_count": 64,
            "source_prior": "same frozen 4096 cortical area quadrature used for optimization",
            "evaluation_role": "model_conditional_exploration_not_new_independent_validation",
            "optimization_objective": "min(field_relative20,sensitivity_tail)", "search_budget": copy.deepcopy(SEARCH_BUDGET),
            "formal_population_ar": False, "global_optimum_certified": False, "fem_recomputed": False,
            "limitations": ["Finite candidate bank, finite center list and bounded alternating search; no global optimum or infeasibility proof.",
                "Approximate low-hair and periauricular coordinate ROIs are not validated anatomical hair-free or strict behind-ear masks.",
                "Radius is an ROI-restricted mesh-edge path bound, not exact continuous geodesic radius; area is native vertex quadrature.",
                "Exactly R disconnected and non-touching patches on the original mesh; common radius may shrink before patches merge.",
                "Same head, conductivity, source bank and solver; not an independent-head or fresh-source validation and not human accuracy.",
                "Field, amplitude sensitivity and localization utility are different relative metrics; their minimum is a conditional threshold rule.",
                "Localization is evaluated after freezing the joint field/sensitivity winner; its result never selects another layout.",
                "Physical noise is calibrated once from full-head64; localization remains grid-limited with independently seeded layout noise."]}
        self._baselines = {}

    def engine_for(self, model, prior=None):
        """Field engine and source weights for a noise model or data prior; noise variants share the signal caches."""
        if prior is not None:
            key = ("data_prior", json.dumps(prior, sort_keys=True))
            if key not in self._engines:
                from . import data_prior
                data = {"source_xyz_mm": self.source_xyz_mm, "generation_xyz_mm": self.generation_xyz_mm}
                weights, generation = data_prior.apply(self.root, data, prior, self.weights, self.generation_weights)
                kernel = data_prior.kernel(prior)
                engine = LayoutSearchMetrics(
                    self.hc[:, :self.n], self.hb[:, :self.n], weights,
                    noise_kernel=None if kernel is None else (self.candidate_xyz_mm, self.reference_xyz_mm, *kernel),
                    dictionary_xyz_mm=self.source_xyz_mm,
                )
                self._engines[key] = (engine, weights, generation)
            return self._engines[key]
        kernel = noise_models.field_kernel(model)
        if kernel not in self._engines:
            self._engines[kernel] = self.engine.with_noise_kernel((self.candidate_xyz_mm, self.reference_xyz_mm, *kernel))
        return self._engines[kernel], self.weights, self.generation_weights

    def _localize(self, field, layout_id, model=None, xyz=None, prior=None, noise_seed=SEED):
        engine, weights, generation = self.engine_for(model, prior) if prior is not None else (self.engine, self.weights, self.generation_weights)
        sigma = np.sqrt(engine.reference_mean_contrast_signal_power_v2 * noise_models.REFERENCE_NOISE_RATIO)
        covariance = noise_models.localization_covariance(model, xyz, field[:, :self.n], weights, sigma * sigma, 1e-8)
        return evaluate_grid_localization(field[:, :self.n], field[:, self.n:], self.source_xyz_mm, self.generation_xyz_mm,
            source_moment_am=1e-8, physical_electrode_noise_std_v=sigma,
            noise_seed=noise_seed, layout_id=layout_id, noise_repetitions=16, generation_source_weights=generation,
            physical_noise_covariance_v2=covariance, noise_model=noise_models.describe(model),
            expected_electrodes=int(field.shape[0]))

    def compute(self, raw, progress=lambda **kwargs: None, *, enable_localization_proxy=True, time_limit_seconds=None):
        """The search of ``raw``. ``time_limit_seconds`` (``check_time_limit``; a run option, not a request member) is
        the wall-clock safety net, counted from here; the work budget is the search's own stop."""
        started = time.perf_counter()
        limit = check_time_limit(time_limit_seconds)
        deadline = started + limit
        request = validate_request(raw)
        adaptive = request.get("allocation_mode") == "adaptive"
        objective_mode = request.get("objective_mode", "min")
        total_electrodes = int(request.get("electrode_count", 64))
        spacing_mm = request.get("min_spacing_mm", 4)
        spacing_m = spacing_mm / 1000
        seed = search_seed(request)
        # Plan 0005 slice 12: the candidate and the standard64 reference are localized with the stream of the seed index.
        noise_seed = SEED + request.get("seed_index", 0)
        rois = request_rois(request)
        progress(stage="geometry", message="构建ROI约束路径与不接触区域", progress=.16)
        domain = RadiusDomain(self.vertices, self.adjacency, self.bank_ids, self.areas, self.masks, self.centers, rois, request["radius_mm"] / 1000)
        prior = request.get("data_prior")
        if prior is not None:
            from . import data_prior
            model = data_prior.noise_model(prior)
        else:
            model = request.get("noise_model")
        engine = self.engine_for(model, prior)[0]
        use_margin_shortlist = bool(enable_localization_proxy and objective_mode == "composite" and engine.has_nonlocal_margin)
        combinations, center_selection = select_radius_center_combinations(
            self.vertices, self.centers, rois, seed,
            maximum_combinations=SEARCH_BUDGET["initial_center_combinations"],
            domain=domain, signal_power=engine.diagonal_signal_power(),
            adaptive_allocation=adaptive, total_electrodes=total_electrodes,
            engine=engine, use_margin_proxy=use_margin_shortlist, spacing_m=spacing_m)
        winner, diagnostics = bounded_radius_search(
            domain, engine, combinations, seed, progress,
            deadline_monotonic=deadline, work_budget=int(SEARCH_BUDGET["work_budget_units"]), adaptive_allocation=adaptive,
            objective_mode=objective_mode, total_electrodes=total_electrodes,
            enable_localization_proxy=enable_localization_proxy, spacing_m=spacing_m,
            center_tuples_exhaustive=bool(center_selection.get("finite_center_tuples_exhausted")))
        if diagnostics.get("infeasibility_certified"):
            # The fallback searched every admissible centre tuple to the end: no layout exists on the candidate grid.
            center_selection.update(point_packings_exhausted=True, infeasibility_certified=True)
        stop = diagnostics.get("search_stop")
        if isinstance(stop, dict):
            stop["time_limit_seconds"] = limit  # a run member, like elapsed_seconds
        obj_desc = {
            "min": "min(field_relative20,sensitivity_tail)",
            "composite": "0.55*min(field_relative20,sensitivity_tail)+0.30*field_relative20+0.15*information_relative20",
            "field": "field_relative20",
        }[objective_mode]
        provenance = {**self.provenance, "physical_electrode_count": total_electrodes, "minimum_chord_spacing_mm": spacing_mm,
            "search_seed": seed, "localization_noise_seed": noise_seed,
            "region_roi_ids": list(rois), "center_selection": center_selection,
            "allocation_mode": "adaptive" if adaptive else "balanced",
            "objective_mode": objective_mode,
            "optimization_objective": obj_desc,
            **({"min_adaptive_region_electrodes": MIN_ADAPTIVE_REGION_ELECTRODES,
                "search_seed_excludes_allocation_mode": True} if adaptive else {}),
            **({"composite_weights": list(COMPOSITE_WEIGHTS)} if objective_mode == "composite" else {}),
            **({"search_seed_excludes_objective_mode": True} if objective_mode != "min" else {}),
            **({"search_seed_excludes_electrode_count": True} if "electrode_count" in request else {}),
            **({"search_seed_excludes_min_spacing_mm": True} if "min_spacing_mm" in request else {}),
            **({"seed_index": request["seed_index"]} if "seed_index" in request else {}),
            **({"noise_model": noise_models.describe(model), "search_seed_excludes_noise_model": True} if model and not prior else {})}
        if prior is not None:
            prior_files = ["src/compact_eeg/workflows/__init__.py", "src/compact_eeg/workflows/data_prior.py", "src/compact_eeg/workflows/eeg_recording.py", data_prior.ATLAS_PATH]
            provenance.update(data_prior=data_prior.describe(prior), search_seed_excludes_data_prior=True,
                              source_prior="data_prior region gains on the frozen 4096 cortical area quadrature",
                              code_sha256={**provenance["code_sha256"], **{path: sha256_file(self.root / path) for path in prior_files}})
        result = {"status": "no_layout" if winner is None else "completed", "request": request,
            "layout": None, "metrics": None, "geometry": None, "provenance": provenance,
            "diagnostics": {**diagnostics, "center_combinations": [list(c) for c in combinations],
                "center_selection": center_selection}}
        if winner is None:
            stop_last(result["diagnostics"])
            message = (f"已穷举全部候选中心组合与点位：在当前候选网格和{spacing_mm}mm间距下，不存在满足严格区域约束的{total_electrodes}点布局；该证明仅限候选网格。"
                       if diagnostics.get("infeasibility_certified") else
                       f"在当前候选网格、{spacing_mm}mm间距和有限搜索预算内，未构造出满足严格区域约束的{total_electrodes}点布局；这不是数学不可行证明。")
            result.update(message=message, elapsed_seconds=time.perf_counter() - started)
            return result
        selected = np.asarray(winner["candidate_bank_indices"], int)
        layout_id = hashlib.sha256(self.bank_ids[selected].astype("<i8").tobytes()).hexdigest()[:24]
        geometry = domain.validate(winner, spacing_m=spacing_m, adaptive_allocation=adaptive, total_electrodes=total_electrodes)
        progress(stage="metrics", message="冻结点位，评价重建、敏感度及源定位", progress=.84)
        field = engine.evaluate(selected, snr_db=(20,), count=total_electrodes)
        condition = field["conditions"][0]
        key = (json.dumps([model, prior], sort_keys=True), noise_seed)  # a warm worker serves several seed indices
        if key not in self._baselines:
            self._baselines[key] = self._localize(self.hb, "local_radius_reference64", model, self.reference_xyz_mm, prior, noise_seed)
        baseline = self._baselines[key]
        progress(stage="localization", message="计算冻结布局的离散源定位误差", progress=.92)
        loc = self._localize(self.hc[selected], "local_radius_" + layout_id, model, self.candidate_xyz_mm[selected], prior, noise_seed)
        reference_utility = baseline.report["source_lower10_utility_dmax50mm"]
        relative_loc = loc.report["source_lower10_utility_dmax50mm"] / reference_utility if reference_utility > 1e-12 else None
        values = [condition["field_retention_unclipped"], winner["sensitivity_tail"], relative_loc]
        result.update(layout={"id": layout_id, "xyzMm": self.candidate_xyz_mm[selected].tolist(),
                "regionIndices": winner["region_indices"], "referenceXyzMm": self.reference_xyz_mm.tolist(),
                "regionPatchVertexIndices": [p.tolist() for p in domain.patches(winner["centers"])["patches"]],
                "regionAreasCm2": geometry["region_areas_cm2"],
                "candidateBankIndices": selected.tolist(), "electrodeVertexIndices": self.bank_ids[selected].tolist(),
                "centerVertexIndices": winner["centers"], "centerXyzMm": (self.vertices[winner["centers"]] * 1000).tolist()},
            metrics={"field_relative": values[0], "field_absolute": condition["candidate_field_explained_energy"],
                "reference_field_absolute": condition["reference_field_explained_energy"], "sensitivity_tail": values[1],
                "localization_relative": relative_loc, "conditional_global": min(values) if all(v is not None and np.isfinite(v) for v in values) else None,
                "median_mm": loc.report["median_mm"] if "median_mm" in loc.report else loc.report["median_error_mm"],
                "p90_mm": loc.report["p90_error_mm"],
                "p95_mm": loc.report["p95_error_mm"], "reference_median_mm": baseline.report["median_error_mm"],
                "reference_p90_mm": baseline.report["p90_error_mm"],
                "localization_utility": loc.report["source_lower10_utility_dmax50mm"], "reference_localization_utility": reference_utility,
                "effective_rank": condition["candidate_noise_whitened_area_weighted_effective_rank"]}, geometry=geometry)
        result["diagnostics"].update(final=winner, field_report=field, localization_report=loc.report,
            reference_localization_report=baseline.report,
            localization_errors_mm=loc.errors_mm.tolist(), reference_localization_errors_mm=baseline.errors_mm.tolist())
        stop_last(result["diagnostics"])
        result["elapsed_seconds"] = time.perf_counter() - started
        if any(sha256_file(self.root / p) != digest for p, digest in provenance["code_sha256"].items()):
            raise RuntimeError("Scientific source code changed during computation")
        return result
