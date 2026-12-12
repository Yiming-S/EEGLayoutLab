"""Search one Ernie layout with the full spacing floor on each design head."""

from dataclasses import dataclass
import hashlib
import time

import numpy as np

from ..adapters import data_files
from ..adapters import code_identity
from ..core.metrics import noise_models
from ..core.metrics.layout_search_metrics import ExchangeScores, LayoutSearchMetrics
from ..core.geometry.radius_domain import JointSpacing, RadiusDomain
from ..core.search.local_radius import SEARCH_BUDGET, bounded_radius_search, select_radius_center_combinations
from ..core.types import SearchStop
from .local_radius_compute import SEED, check_time_limit, request_rois, search_seed, stop_last, validate_request
from ..core.metrics.prototype_localization import evaluate_grid_localization
from ..core.metrics.scoring import ScoringCapabilities
from ..forward.surface_admissibility import load_admissibility
from ..forward import head_package
from . import head_search
from .radius_search import LocalRadiusComputer


SCHEMA = "shared-radius-search/1"
# The worker whose import closure is the code of a joint search (``code_identity``).
WORKER = "run_shared_radius_compute"


def split_request(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("design_head_ids"), list):
        raise ValueError("design_head_ids must identify at least two design heads")
    ids = [head_package.check_head_id(head_id) for head_id in raw["design_head_ids"]]
    if len(ids) < 2 or len(ids) != len(set(ids)):
        raise ValueError("design_head_ids must identify at least two distinct design heads")
    if "head_id" in raw or "data_prior" in raw or raw.get("objective_mode") == "composite":
        raise ValueError("shared radius search uses its own field objective, head cohort and head-specific priors")
    request = validate_request({key: value for key, value in raw.items() if key != "design_head_ids"})
    return sorted(ids), request


@dataclass(frozen=True)
class MaximinState:
    states: tuple

    @property
    def indices(self):
        return self.states[0].indices

    @property
    def field_relative(self):
        return min(state.field_relative for state in self.states)

    @property
    def information_relative(self):
        return min(state.information_relative for state in self.states)


class MaximinFieldEngine:
    """Exact per-candidate minima of head-specific, full-head64-normalized field scores."""

    has_nonlocal_margin = False
    # The minimum of the heads' field scores: the field objective only, every candidate scored, no pruning bound.
    scoring_capabilities = ScoringCapabilities(objectives=("field",), incremental=True, pruned_objectives=(),
                                               nonlocal_margin=False)

    def __init__(self, engines):
        self.engines = tuple(engines)

    def diagonal_signal_power(self):
        return np.minimum.reduce([engine.diagonal_signal_power() for engine in self.engines])

    def make_state(self, indices, *, snr_db=20, count=64):
        return MaximinState(tuple(engine.make_state(indices, snr_db=snr_db, count=count) for engine in self.engines))

    def make_partial_state(self, indices, *, snr_db=20):
        return MaximinState(tuple(engine.make_partial_state(indices, snr_db=snr_db) for engine in self.engines))

    def sensitivity_tail(self, indices, *, count=64):
        sensitivity = [engine.sensitivity_tail(indices, count=count) for engine in self.engines]
        return None if None in sensitivity else min(sensitivity)

    @staticmethod
    def _combine(scores):
        relative = np.stack([score.field_relative for score in scores])
        absolute = np.stack([score.field_absolute for score in scores])
        worst = np.argmin(relative, axis=0)
        columns = np.arange(len(scores[0].candidate_indices))
        return ExchangeScores(scores[0].candidate_indices, absolute[worst, columns], relative[worst, columns], None,
                              sum(score.direct_fallback_count for score in scores))

    def score_exchanges(self, state, position, candidate_indices):
        return self._combine([engine.score_exchanges(head_state, position, candidate_indices)
                              for engine, head_state in zip(self.engines, state.states)])

    def score_additions(self, state, candidate_indices, *, include_sensitivity=False, include_information=False):
        if include_sensitivity or include_information:
            raise ValueError("shared search addition scores support only the field objective")
        return self._combine([engine.score_additions(head_state, candidate_indices)
                              for engine, head_state in zip(self.engines, state.states)])


@dataclass(frozen=True)
class DesignHead:
    package: head_package.HeadPackage
    table: object
    mapped: dict
    rows: np.ndarray

    def fields(self, indices, dictionary_count, count, model):
        fields = self.table.superpose(self.rows[indices], self.mapped["barycentric_weights"][indices])
        mapping, sources = self.package.mapping, self.package.sources
        reference = self.table.superpose(mapping["reference_vertex_rows"], mapping["reference_weights"])
        if fields.shape[1] != dictionary_count + head_package.GENERATION_COUNT or dictionary_count != head_package.DICTIONARY_COUNT:
            raise ValueError("head fields and Ernie's dictionary differ in their source counts")
        if not (np.isfinite(fields).all() and np.isfinite(reference).all()):
            raise ValueError("头模前向场含非有限值")
        kernel = noise_models.field_kernel(model)
        engine = LayoutSearchMetrics(
            fields[:, :dictionary_count], reference[:, :dictionary_count], sources["source_area_weights"],
            noise_kernel=None if kernel is None else (self.mapped["projected_mm"][indices], mapping["reference_xyz_mm"], *kernel),
            minimum_candidate_count=count,
        )
        return engine, reference

    def report(self, engine, reference, selected, indices, count, model, noise_seed, layout_id, spacing):
        selected_rows = indices[selected]
        xyz = self.mapped["projected_mm"][selected_rows]
        projection = self.mapped["mapping_projection_mm"][selected_rows]
        _, actual_spacing, max_projection, passed = head_package.layout_screen(
            self.package.admission["eligible_vertex_mask"], self.rows[selected_rows], xyz, projection,
            minimum_spacing_mm=spacing)
        if not passed:
            raise RuntimeError(f"shared layout failed the final spacing or scalp screen: {self.package.head_id}")

        fields = self.table.superpose(self.rows[selected_rows], self.mapped["barycentric_weights"][selected_rows])
        baseline = self._localize(engine, reference, self.package.mapping["reference_xyz_mm"], model, noise_seed,
                                  "local_radius_reference64")
        loc = self._localize(engine, fields, xyz, model, noise_seed, "local_radius_" + layout_id)
        field = engine.evaluate(selected, snr_db=(20,), count=count)["conditions"][0]
        reference_utility = baseline["source_lower10_utility_dmax50mm"]
        localization_utility = loc["source_lower10_utility_dmax50mm"]
        relative_loc = localization_utility / reference_utility if reference_utility > 1e-12 else None
        sensitivity = engine.sensitivity_tail(selected, count=count)
        values = [field["field_retention_unclipped"], sensitivity, relative_loc]
        metrics = {
            "field_relative": values[0], "field_absolute": field["candidate_field_explained_energy"],
            "reference_field_absolute": field["reference_field_explained_energy"], "sensitivity_tail": sensitivity,
            "localization_relative": relative_loc, "conditional_global": None if None in values else min(values),
            "median_mm": loc["median_error_mm"], "p90_mm": loc["p90_error_mm"], "p95_mm": loc["p95_error_mm"],
            "reference_median_mm": baseline["median_error_mm"], "reference_p90_mm": baseline["p90_error_mm"],
            "localization_utility": localization_utility, "reference_localization_utility": reference_utility,
            "effective_rank": field["candidate_noise_whitened_area_weighted_effective_rank"],
        }
        return {**self.package.provenance(), "table_id": self.table.table_id, "protocol": head_search.PROTOCOL,
                "minimum_spacing_mm": actual_spacing, "maximum_projection_mm": max_projection, "metrics": metrics}

    def _localize(self, engine, fields, xyz, model, seed, layout_id):
        sources = self.package.sources
        dictionary = fields[:, :head_package.DICTIONARY_COUNT]
        generation = fields[:, head_package.DICTIONARY_COUNT:]
        sigma = np.sqrt(engine.reference_mean_contrast_signal_power_v2 * noise_models.REFERENCE_NOISE_RATIO)
        covariance = noise_models.localization_covariance(model, xyz, dictionary, sources["source_area_weights"], sigma**2, 1e-8)
        return evaluate_grid_localization(
            dictionary, generation, sources["source_xyz_mm"], sources["generation_xyz_mm"], source_moment_am=1e-8,
            physical_electrode_noise_std_v=sigma, noise_seed=seed, layout_id=layout_id, noise_repetitions=16,
            generation_source_weights=sources["generation_area_weights"], physical_noise_covariance_v2=covariance,
            noise_model=noise_models.describe(model), expected_electrodes=len(fields),
        ).report


def _aggregate_metrics(heads):
    measurements = [head["metrics"] for head in heads]
    fields = [metrics["field_relative"] for metrics in measurements]
    worst = int(np.argmin(fields))
    metrics = {key: measurements[worst][key] for key in ("field_relative", "field_absolute", "reference_field_absolute")}
    for key in ("sensitivity_tail", "localization_relative", "conditional_global"):
        values = [row[key] for row in measurements]
        metrics[key] = None if None in values else min(values)
    metrics.update({key: max(row[key] for row in measurements) for key in ("median_mm", "p90_mm", "p95_mm")})
    return metrics, heads[worst]["head_id"], float(np.median(fields))


def compute_shared_radius(root, raw, head_roots, progress=lambda **kwargs: None, *, time_limit_seconds=None):
    started = time.perf_counter()
    limit = check_time_limit(time_limit_seconds)
    design_head_ids, request = split_request(raw)
    template = LocalRadiusComputer(root, progress, ernie_fields=False)
    count, spacing = request.get("electrode_count", 64), request.get("min_spacing_mm", 4)
    adaptive, model = request.get("allocation_mode") == "adaptive", request.get("noise_model")
    rois, seed = request_rois(request), search_seed(request)
    noise_seed = SEED + request.get("seed_index", 0)
    geometry_sha = template.provenance["geometry_sha256"]
    allowed = load_admissibility(data_files.directory(template.root, data_files.BASE),
                                 geometry_sha)[0][template.bank_ids].astype(bool, copy=True)
    heads = []
    for i, head_id in enumerate(design_head_ids):
        progress(stage="head", message=f"映射候选电极位置到头模 {head_id}", progress=.13 + .04 * i / len(design_head_ids))
        package, table, mapped, rows, near, screened, in_table = head_search.map_candidate_bank(
            template, head_roots.get(head_id, template.root), head_id)
        allowed &= near & screened & in_table
        heads.append(DesignHead(package, table, mapped, rows))

    ernie_indices = np.flatnonzero(allowed)
    code = code_identity.digests(data_files.plain(template.root), WORKER)
    shared = {"schema": SCHEMA, "design_head_ids": design_head_ids, "spacing_mm": spacing,
              "joint_candidate_count": len(ernie_indices), "joint_candidate_sha256": head_search._sha256_rows(ernie_indices),
              "objective": "maximum_worst_head_field_relative", "template_minimum_spacing_mm": None,
              "heads": [{**head.package.provenance(), "table_id": head.table.table_id} for head in heads]}
    provenance = {**template.provenance, "head_model": "shared radius search on the specified design heads",
                  "physical_electrode_count": count, "minimum_chord_spacing_mm": spacing,
                  "search_seed": seed, "localization_noise_seed": noise_seed, "region_roi_ids": list(rois),
                  "allocation_mode": "adaptive" if adaptive else "balanced", "objective_mode": "field",
                  "optimization_objective": "max_layout(min_design_heads(field_relative20))",
                  "source_prior": "each design head's own frozen cortical area quadrature",
                  "evaluation_role": "design_cohort_exploration", "shared_search": shared, "code_sha256": code,
                  "limitations": ["Finite candidate bank, finite center list and bounded search; no global optimality claim.",
                      "Region masks and bounded mesh paths are defined on the Ernie template.",
                      "Scores on design heads describe these head models and are not independent validation.",
                      "Sensitivity and localization describe the frozen layout and do not select it."],
                  **({"noise_model": noise_models.describe(model)} if model else {})}
    result = {"status": "no_layout", "request": {**request, "design_head_ids": design_head_ids}, "layout": None,
              "metrics": None, "geometry": None, "provenance": provenance}
    if len(ernie_indices) < count:
        result.update(diagnostics={"infeasibility_certified": True, "global_optimum_certified": False,
                                   # No search ran: the stop of a search that did no work, in the search's form.
                                   "search_stop": SearchStop(0, SEARCH_BUDGET["work_budget_units"], False, False).json(
                                       time_limit_seconds=limit)},
                      message=f"当前候选网格上全部设计头模共同可用的候选点少于{count}个。")
    else:
        _search(result, template, heads, ernie_indices, request, rois, seed, count, spacing, adaptive, model,
                noise_seed, started, limit, progress)
    result["elapsed_seconds"] = time.perf_counter() - started
    if code_identity.digests(data_files.plain(template.root), WORKER) != code:
        raise RuntimeError("Scientific source code changed during computation")
    stop_last(result["diagnostics"])
    return result


def _search(result, template, heads, ernie_indices, request, rois, seed, count, spacing, adaptive, model,
            noise_seed, started, limit, progress):
    spacing_m = spacing / 1000
    xyz = [template.candidate_xyz_mm[ernie_indices], *(head.mapped["projected_mm"][ernie_indices] for head in heads)]
    joint_spacing = JointSpacing([positions / 1000 for positions in xyz], spacing_m)
    bank_ids = template.bank_ids[ernie_indices]
    domain = RadiusDomain(template.vertices, template.adjacency, bank_ids, template.areas, template.masks,
                          template.centers, rois, request["radius_mm"] / 1000, joint_spacing=joint_spacing)
    models = [head.fields(ernie_indices, template.n, count, model) for head in heads]
    engine = MaximinFieldEngine([field_engine for field_engine, _ in models])
    combinations, center_selection = select_radius_center_combinations(
        template.vertices, template.centers, rois, seed, domain=domain,
        maximum_combinations=SEARCH_BUDGET["initial_center_combinations"], signal_power=engine.diagonal_signal_power(),
        adaptive_allocation=adaptive, total_electrodes=count, spacing_m=spacing_m)
    outcome = bounded_radius_search(
        domain, engine, combinations, seed, progress, deadline_monotonic=started + limit,
        work_budget=SEARCH_BUDGET["work_budget_units"], adaptive_allocation=adaptive, objective_mode="field",
        total_electrodes=count, spacing_m=spacing_m, enable_localization_proxy=False,
        center_tuples_exhaustive=bool(center_selection.get("finite_center_tuples_exhausted")))
    winner, diagnostics = outcome.winner, outcome.diagnostics
    if outcome.infeasibility_certified:
        center_selection.update(point_packings_exhausted=True, infeasibility_certified=True)
    diagnostics["search_stop"] = outcome.stop.json(time_limit_seconds=limit)
    diagnostics.update(center_combinations=[list(c) for c in combinations], center_selection=center_selection)
    result["diagnostics"] = diagnostics
    provenance = result["provenance"]
    provenance["center_selection"] = center_selection
    if outcome.layout is None:
        result["message"] = (f"已穷举当前候选网格，未找到每个设计头模均满足{spacing}毫米间距的{count}点布局。"
                             if outcome.infeasibility_certified else
                             f"本次搜索预算内未找到每个设计头模均满足{spacing}毫米间距的{count}点布局。")
        return

    layout = outcome.layout
    selected = layout.rows  # rows of the joint bank; ``ernie_indices`` maps them to the template's
    original_rows = ernie_indices[selected]
    layout_id = hashlib.sha256(bank_ids[selected].astype("<i8").tobytes()).hexdigest()[:24]
    geometry = domain.validate(winner, spacing_m=spacing_m, adaptive_allocation=adaptive, total_electrodes=count)
    centers = list(layout.centers)
    measurements = []
    for i, (head, (field_engine, reference)) in enumerate(zip(heads, models)):
        progress(stage="metrics", message=f"评价冻结布局在头模 {head.package.head_id} 上的指标",
                 progress=.84 + .15 * i / len(heads))
        measurements.append(head.report(field_engine, reference, selected, ernie_indices, count, model, noise_seed,
                                        layout_id, spacing))
    metrics, worst, median = _aggregate_metrics(measurements)
    provenance["shared_search"].update(heads=measurements, worst_field_head_id=worst, median_field_relative=median,
                                       worst_field_relative=metrics["field_relative"],
                                       template_minimum_spacing_mm=geometry["minimum_chord_distance_mm"])
    result.update(status="completed", metrics=metrics, geometry=geometry, layout={
        "id": layout_id, "xyzMm": template.candidate_xyz_mm[original_rows].tolist(), "regionIndices": layout.regions.tolist(),
        "referenceXyzMm": template.reference_xyz_mm.tolist(), "regionAreasCm2": geometry["region_areas_cm2"],
        "regionPatchVertexIndices": [patch.tolist() for patch in domain.patches(centers)["patches"]],
        "candidateBankIndices": original_rows.tolist(), "electrodeVertexIndices": bank_ids[selected].tolist(),
        "centerVertexIndices": centers, "centerXyzMm": (template.vertices[centers] * 1000).tolist(),
    })
    head_search.restore_ernie_diagnostics(diagnostics, ernie_indices)
