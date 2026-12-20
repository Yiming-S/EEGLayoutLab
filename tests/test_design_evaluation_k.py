"""Design evaluation of layouts with 8 to 64 electrodes (plan 0005 slices 3 and 5, decisions K3 and K4).

Synthetic dipole fields stand in for the frozen bank, so no data bundle or native
runtime is needed. A K < 64 layout is scored with the radius search's definitions
(LayoutSearchMetrics with count=K on the candidate bank), nominally and after
position offsets (slice 5); 64-electrode layouts keep the arithmetic that predates
K layouts, operation for operation.
"""
from contextlib import contextmanager
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np
import pytest
from scipy.linalg import cho_factor, cho_solve

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.core.metrics import noise_models
from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
from eeglayoutlab.core.metrics.metrics import helmert_contrast
from eeglayoutlab.core.metrics.prototype_localization import evaluate_grid_localization
from eeglayoutlab.workflows import data_prior  # the prior's weights on a root
from eeglayoutlab.core.models import data_prior as prior_model  # the calculation
from eeglayoutlab.core.evaluation import lmmse
from eeglayoutlab.core.types import ElectrodeFields, ForwardInput, SourceSet
from eeglayoutlab.workflows import design_evaluation as de

N, G = 4096, 256


def forward_input(h, xyz, hb, reference_xyz, weights):
    """The ``ForwardInput`` of a layout whose fields hold the dictionary sources only, as the engine and the
    robustness protocol read them. They read no source coordinate: the dictionary's are zeros here and there are
    no generation sources."""
    count = h.shape[1]
    sources = SourceSet(None, np.zeros((count, 3)), np.zeros((0, 3)), weights, np.zeros(0))
    return ForwardInput(sources, ElectrodeFields(hb, reference_xyz, count), ElectrodeFields(h, xyz, count))
SPATIAL = {"kind": "spatial", "rho": .5, "length_mm": 20}
BACKGROUND = {"kind": "brain_background", "fraction": .5}
PRIOR = {"region_gain": [1.037, 2.829, .09946, 1.344, .4122, 1.072, .09946], "rho": .2, "length_mm": 20}


def cap(count, radius, turn=0.):
    """Fibonacci points on the upper hemisphere, about 20 mm apart for 240 points at 90 mm."""
    i = np.arange(count) + .5
    polar = np.arccos(1 - i / count)
    azimuth = np.pi * (1 + 5 ** .5) * i + turn
    return radius * np.c_[np.cos(azimuth) * np.sin(polar), np.sin(azimuth) * np.sin(polar), np.cos(polar)]


def dipoles(electrodes, sources, normals):
    offset = electrodes[:, None, :] - sources[None, :, :]
    return np.einsum("esc,sc->es", offset, normals) / np.linalg.norm(offset, axis=2) ** 3


@pytest.fixture(scope="module")
def bank():
    rng = np.random.default_rng(20261128)
    def sources(count):
        direction = rng.normal(size=(count, 3))
        direction[:, 2] = np.abs(direction[:, 2])
        direction /= np.linalg.norm(direction, axis=1, keepdims=True)
        normals = direction + .3 * rng.normal(size=(count, 3))
        return direction * rng.uniform(55, 70, (count, 1)), normals / np.linalg.norm(normals, axis=1, keepdims=True)
    dictionary, dictionary_normals = sources(N)
    generation, generation_normals = sources(G)
    candidates, reference = cap(240, 90.), cap(64, 91., turn=.4)
    def field(xyz):
        return np.hstack([dipoles(xyz, dictionary, dictionary_normals), dipoles(xyz, generation, generation_normals)])
    data = {"candidate_xyz_mm": candidates, "candidate_leadfield_v_per_am": field(candidates),
            "reference_xyz_mm": reference, "reference_leadfield_v_per_am": field(reference),
            "dictionary_source_count": np.array(N), "source_area_weights": rng.uniform(.2, 2, N), "source_xyz_mm": dictionary,
            "generation_xyz_mm": generation, "generation_area_weights": rng.uniform(.2, 2, G),
            "_allowed_bank": np.ones(len(candidates), bool), "_admission": {"admission": "synthetic"}}
    gains = (rng.uniform(.5, 2, N), rng.uniform(.5, 2, G))
    return {"data": data, "rng": rng, "field": field, "prior_weights": (data["source_area_weights"] * gains[0],
                                                                       data["generation_area_weights"] * gains[1])}


def layout(bank, count, seed=0):
    """Distinct bank rows in a shuffled order, so row order and bank order differ."""
    return np.random.default_rng(seed).choice(len(bank["data"]["candidate_xyz_mm"]), count, replace=False)


def labels_for(count):
    return [0] * 3 + [1] * (count - 3) if count < 64 else [0] * 32 + [1] * 32


def request(points, labels, **extra):
    return {"action": "evaluate", "radius_mm": 6, "seed": 42, "design": {
        "schema": "eeg-electrode-design/1", "coordinate_system": "ernie_native_mm", "unit": "mm", "name": "fixture",
        "xyz_mm": np.asarray(points).tolist(), "region_indices": list(labels)}, **extra}


def evaluate(bank, raw, root=ROOT, **options):
    with patch.object(de, "load_bank", return_value=(bank["data"], {"sha256": "b" * 64}, {})), \
         patch.object(data_prior, "apply", return_value=bank["prior_weights"]):
        return de.evaluate(raw, root=root, **options)


def search_engine(bank, model=None, prior=None):
    """LocalRadiusComputer.engine_for on the synthetic bank: the search's own field engine."""
    d = bank["data"]
    hc, hb = d["candidate_leadfield_v_per_am"][:, :N], d["reference_leadfield_v_per_am"][:, :N]
    if prior is not None:
        kernel = prior_model.kernel(prior)
        return LayoutSearchMetrics(hc, hb, bank["prior_weights"][0], dictionary_xyz_mm=d["source_xyz_mm"],
            noise_kernel=None if kernel is None else (d["candidate_xyz_mm"], d["reference_xyz_mm"], *kernel))
    engine = LayoutSearchMetrics(hc, hb, d["source_area_weights"], dictionary_xyz_mm=d["source_xyz_mm"])
    kernel = noise_models.field_kernel(model)
    return engine if kernel is None else engine.with_noise_kernel((d["candidate_xyz_mm"], d["reference_xyz_mm"], *kernel))


@pytest.mark.parametrize("count", [8, 16, 40])
@pytest.mark.parametrize("option", ["iid", "spatial", "prior"])
def test_k_layout_reproduces_the_search_field_and_sensitivity(bank, count, option):
    rows, d = layout(bank, count, seed=count), bank["data"]
    extra = {"iid": {}, "spatial": {"noise_model": SPATIAL}, "prior": {"data_prior": PRIOR}}[option]
    result = evaluate(bank, request(d["candidate_xyz_mm"][rows], labels_for(count), **extra))
    engine = search_engine(bank, extra.get("noise_model"), extra.get("data_prior"))
    expected = engine.evaluate(rows, snr_db=(20,), count=count)["conditions"][0]
    nominal = result["nominal"]
    assert result["forward_mode"] == "cached_fem" and result["trials"] == []
    assert np.array_equal(result["evaluated_xyz_mm"], d["candidate_xyz_mm"][rows])
    assert nominal["field_relative"] == pytest.approx(expected["field_retention_unclipped"], rel=1e-9, abs=0)
    assert nominal["field_absolute"] == pytest.approx(expected["candidate_field_explained_energy"], rel=1e-9, abs=0)
    assert nominal["reference_field_absolute"] == pytest.approx(expected["reference_field_explained_energy"], rel=1e-9, abs=0)
    assert nominal["sensitivity_tail"] == pytest.approx(engine.sensitivity_tail(rows, count=count), rel=1e-9, abs=0)
    # Localization: evaluation's own paired stream (same layout id and seed rule as at 64), K channels.
    weights, generation = (bank["prior_weights"] if option == "prior" else (d["source_area_weights"], d["generation_area_weights"]))
    model = prior_model.noise_model(PRIOR) if option == "prior" else extra.get("noise_model")
    sigma = np.sqrt(engine.reference_mean_contrast_signal_power_v2 * .01)
    def localize(field, xyz):
        return evaluate_grid_localization(field[:, :N], field[:, N:], d["source_xyz_mm"], d["generation_xyz_mm"], source_moment_am=1e-8,
            physical_electrode_noise_std_v=sigma, noise_seed=42, layout_id="design-evaluation-paired-stream", noise_repetitions=16,
            generation_source_weights=generation, noise_model=noise_models.describe(model), expected_electrodes=len(field),
            physical_noise_covariance_v2=noise_models.localization_covariance(model, xyz, field[:, :N], weights, sigma * sigma, 1e-8)).report
    loc, ref_loc = localize(d["candidate_leadfield_v_per_am"][rows], d["candidate_xyz_mm"][rows]), \
        localize(d["reference_leadfield_v_per_am"], d["reference_xyz_mm"])
    assert ref_loc["source_lower10_utility_dmax50mm"] > 1e-12
    assert nominal["localization_relative"] == pytest.approx(
        loc["source_lower10_utility_dmax50mm"] / ref_loc["source_lower10_utility_dmax50mm"], rel=1e-12)
    assert (nominal["median_mm"], nominal["p90_mm"]) == pytest.approx((loc["median_error_mm"], loc["p90_error_mm"]), rel=1e-12)
    assert (nominal["reference_median_mm"], nominal["reference_p90_mm"]) == (ref_loc["median_error_mm"], ref_loc["p90_error_mm"])


@pytest.mark.parametrize("count", [8, 24, 63])
@pytest.mark.parametrize("model", [None, SPATIAL])
def test_reference_stacked_engine_equals_the_bank_engine(bank, count, model):
    d, rows = bank["data"], layout(bank, count, seed=100 + count)
    kernel = noise_models.field_kernel(model)
    stacked = de.layout_engine(forward_input(
        d["candidate_leadfield_v_per_am"][rows, :N], d["candidate_xyz_mm"][rows],
        d["reference_leadfield_v_per_am"][:, :N], d["reference_xyz_mm"], d["source_area_weights"]), kernel)
    full = search_engine(bank, model)
    assert stacked.point_count == count + 64
    got = stacked.evaluate(np.arange(count), snr_db=(0, 20), count=count)
    want = full.evaluate(rows, snr_db=(0, 20), count=count)
    assert got["reference_mean_contrast_signal_power_v2"] == want["reference_mean_contrast_signal_power_v2"]
    for a, b in zip(got["conditions"], want["conditions"]):
        for key in ("candidate_field_explained_energy", "field_retention_unclipped", "reference_field_explained_energy",
                    "information_retention_unclipped", "candidate_noise_whitened_area_weighted_effective_rank",
                    "reference_noise_whitened_area_weighted_effective_rank", "shared_physical_electrode_noise_variance_v2"):
            assert a[key] == pytest.approx(b[key], rel=1e-12, abs=0), key
    assert stacked.sensitivity_tail(np.arange(count), count=count) == pytest.approx(full.sensitivity_tail(rows, count=count), rel=1e-12, abs=0)
    # 64 electrodes are the engine's whole bank, as before.
    whole = de.layout_engine(forward_input(
        d["candidate_leadfield_v_per_am"][:64, :N], d["candidate_xyz_mm"][:64],
        d["reference_leadfield_v_per_am"][:, :N], d["reference_xyz_mm"], d["source_area_weights"]), kernel)
    assert whole.point_count == 64


def original_mismatch(nominal, true, nominal_reference, true_reference, weights, snr_db=20, noise=None):
    """mismatch_field_retention before K layouts, operation for operation."""
    c = helmert_contrast(64)
    w = np.asarray(weights, float) / np.sum(weights)
    target, true_target, a, b = (c @ np.asarray(x, float) for x in (nominal_reference, true_reference, nominal, true))
    scale = np.sqrt(np.sum(target * target * w) / 63)
    target, true_target, a, b = target / scale, true_target / scale, a / scale, b / scale
    variance = 10. ** (-snr_db / 10)
    n_candidate, n_reference = ((np.eye(63), np.eye(63)) if noise is None else
                                (c @ noise['candidate'] @ c.T, c @ noise['reference'] @ c.T))
    def estimator(h, n):
        covariance = (h * w) @ h.T + variance * n
        return cho_solve(cho_factor(covariance, lower=True), ((target * w) @ h.T).T).T
    def explained(transform, h, n):
        residual = true_target - transform @ h
        error = np.sum(residual * residual * w) + variance * np.sum((transform @ n) * transform)
        return float(1 - error / np.sum(true_target * true_target * w))
    candidate = explained(estimator(a, n_candidate), b, n_candidate)
    reference = explained(estimator(target, n_reference), true_target, n_reference)
    return candidate / reference, candidate, reference


def original_nominal(bank, rows, model):
    """The 64-electrode nominal scores of design evaluation before K layouts, operation for operation."""
    d = bank["data"]
    h, hb, weights = d["candidate_leadfield_v_per_am"][rows], d["reference_leadfield_v_per_am"], d["source_area_weights"]
    xyz, reference_xyz = d["candidate_xyz_mm"][rows], d["reference_xyz_mm"]
    kernel = noise_models.field_kernel(model)
    engine = LayoutSearchMetrics(h[:, :N], hb[:, :N], weights, noise_kernel=None if kernel is None else (xyz, reference_xyz, *kernel))
    own = engine.evaluate(np.arange(64), snr_db=(20,))["conditions"][0]
    sigma = np.sqrt(engine.reference_mean_contrast_signal_power_v2 * .01)
    kappa = (noise_models.background_scale(hb[:, :N], weights, sigma * sigma, model["fraction"], 1e-8)
             if model and model["kind"] == "brain_background" else None)
    def localize(field, points):
        covariance = noise_models.localization_covariance(model, points, field[:, :N], weights, sigma * sigma, 1e-8, kappa)
        return evaluate_grid_localization(field[:, :N], field[:, N:], d["source_xyz_mm"], d["generation_xyz_mm"], source_moment_am=1e-8,
            physical_electrode_noise_std_v=sigma, noise_seed=42, layout_id="design-evaluation-paired-stream", noise_repetitions=16,
            generation_source_weights=d["generation_area_weights"], physical_noise_covariance_v2=covariance,
            noise_model=noise_models.describe(model)).report
    ref_loc, loc = localize(hb, reference_xyz), localize(h, xyz)
    u = ref_loc["source_lower10_utility_dmax50mm"]
    return {"field_relative": own["field_retention_unclipped"], "field_absolute": own["candidate_field_explained_energy"],
            "reference_field_absolute": own["reference_field_explained_energy"], "sensitivity_tail": engine.sensitivity_tail(np.arange(64)),
            "localization_relative": loc["source_lower10_utility_dmax50mm"] / u if u > 1e-12 else None,
            "median_mm": loc["median_error_mm"], "p90_mm": loc["p90_error_mm"],
            "reference_median_mm": ref_loc["median_error_mm"], "reference_p90_mm": ref_loc["p90_error_mm"]}


@pytest.mark.parametrize("model", [None, SPATIAL, BACKGROUND])
def test_k64_scores_follow_the_original_arithmetic_bit_for_bit(bank, model):
    rows = layout(bank, 64, seed=64)
    raw = request(bank["data"]["candidate_xyz_mm"][rows], labels_for(64), **({} if model is None else {"noise_model": model}))
    result = evaluate(bank, raw)
    assert result["nominal"] == original_nominal(bank, rows, model)
    assert result["request"] == raw and result["schema"] == "design-evaluation/2"


@pytest.mark.parametrize("correlated", [False, True])
def test_k64_mismatch_follows_the_original_arithmetic_bit_for_bit(bank, correlated):
    d, rows = bank["data"], layout(bank, 64, seed=7)
    rng = np.random.default_rng(3)
    h, hb = d["candidate_leadfield_v_per_am"][rows, :N], d["reference_leadfield_v_per_am"][:, :N]
    true, true_reference = h * (1 + .2 * rng.normal(size=(64, 1))), hb * (1 + .2 * rng.normal(size=(64, 1)))
    noise = None if not correlated else {"candidate": noise_models.spatial_correlation(d["candidate_xyz_mm"][rows], .5, 20),
                                         "reference": noise_models.spatial_correlation(d["reference_xyz_mm"], .5, 20)}
    for snr in (10, 20):
        assert lmmse.mismatch_field_retention(h, true, hb, true_reference, d["source_area_weights"], snr, noise) == \
            original_mismatch(h, true, hb, true_reference, d["source_area_weights"], snr, noise)


def test_localization_covariance_for_k_electrodes(bank):
    d = bank["data"]
    reference = d["reference_leadfield_v_per_am"][:, :N]
    weights, variance = d["source_area_weights"], .25
    kappa = noise_models.background_scale(reference, weights, variance, .5, 1e-8)
    full = noise_models.localization_covariance(BACKGROUND, None, reference, weights, variance, 1e-8, kappa)
    assert full.shape == (64, 64)
    rows = np.array([3, 17, 22, 40, 41, 50, 58, 63, 0, 9])
    subset = noise_models.localization_covariance(BACKGROUND, None, reference[rows], weights, variance, 1e-8, kappa)
    # The same formula with a K x K identity: the principal submatrix of the 64-electrode covariance.
    assert subset.shape == (10, 10)
    np.testing.assert_allclose(subset, full[np.ix_(rows, rows)], rtol=1e-12, atol=0)
    assert np.array_equal(subset, subset.T)
    xyz = d["reference_xyz_mm"][rows]
    assert np.array_equal(noise_models.localization_covariance(SPATIAL, xyz, reference[rows], weights, variance, 1e-8),
                          variance * noise_models.spatial_correlation(xyz, .5, 20))
    assert noise_models.localization_covariance(None, xyz, reference[rows], weights, variance, 1e-8) is None
    assert not hasattr(de, "localization_covariance")


def test_k_layouts_run_under_spatial_and_brain_background_noise(bank):
    rows, d = layout(bank, 12, seed=12), bank["data"]
    results = {name: evaluate(bank, request(d["candidate_xyz_mm"][rows], [0] * 6 + [1] * 6, **extra))["nominal"]
               for name, extra in (("iid", {}), ("spatial", {"noise_model": SPATIAL}), ("background", {"noise_model": BACKGROUND}))}
    for nominal in results.values():
        assert all(np.isfinite(nominal[key]) for key in ("field_relative", "sensitivity_tail", "localization_relative", "median_mm"))
    # Brain background is a localization-only model: the field and sensitivity stay the iid ones.
    for key in ("field_relative", "field_absolute", "reference_field_absolute", "sensitivity_tail"):
        assert results["background"][key] == results["iid"][key]
    assert results["background"]["localization_relative"] != results["iid"]["localization_relative"]
    assert results["spatial"]["field_relative"] != results["iid"]["field_relative"]


@pytest.mark.parametrize("count", [8, 20, 63])
@pytest.mark.parametrize("model", [None, SPATIAL])
def test_matched_mismatch_metric_is_the_search_lmmse_for_k(bank, count, model):
    d, rows = bank["data"], layout(bank, count, seed=200 + count)
    h, hb, weights = d["candidate_leadfield_v_per_am"][rows, :N], d["reference_leadfield_v_per_am"][:, :N], d["source_area_weights"]
    kernel = noise_models.field_kernel(model)
    noise = None if kernel is None else {"candidate": noise_models.spatial_correlation(d["candidate_xyz_mm"][rows], *kernel),
                                         "reference": noise_models.spatial_correlation(d["reference_xyz_mm"], *kernel)}
    relative, candidate, reference = lmmse.mismatch_field_retention(h, h, hb, hb, weights, noise=noise)
    own = search_engine(bank, model).evaluate(rows, snr_db=(20,), count=count)["conditions"][0]
    assert relative == pytest.approx(own["field_retention_unclipped"], rel=1e-10)
    assert candidate == pytest.approx(own["candidate_field_explained_energy"], rel=1e-10)
    assert reference == pytest.approx(own["reference_field_explained_energy"], rel=1e-10)
    with pytest.raises(ValueError, match="K candidate rows"):
        lmmse.mismatch_field_retention(h, h[:-1], hb, hb, weights)


def test_conductivity_scenario_scores_k_layouts_against_the_scenario_head(bank):
    d, rows = bank["data"], layout(bank, 10, seed=10)
    rng = np.random.default_rng(9)
    true_h = d["candidate_leadfield_v_per_am"][rows] * (1 + .2 * rng.normal(size=(10, 1)))
    true_hb = d["reference_leadfield_v_per_am"] * (1 + .2 * rng.normal(size=(64, 1)))
    def scenario_fields(root, tables, points, data, h, hb, candidate_ids):
        assert len(points) == len(h) == len(candidate_ids) == 10 and len(hb) == 64
        return true_h, true_hb, {"scenario_table": {"conductivity_scenario": "skull_x2"}}
    raw = request(d["candidate_xyz_mm"][rows], labels_for(10), conductivity_scenario="skull_x2", noise_model=SPATIAL)
    with patch.object(de, "scenario_tables", return_value=("scenario", "nominal")), \
         patch.object(de, "scenario_fields", side_effect=scenario_fields):
        result = evaluate(bank, raw)
    plain = evaluate(bank, request(d["candidate_xyz_mm"][rows], labels_for(10), noise_model=SPATIAL))
    nominal, matched = result["nominal"], result["provenance"]["model_mismatch"]["matched_model"]
    assert matched == plain["nominal"]
    noise = {"candidate": noise_models.spatial_correlation(d["candidate_xyz_mm"][rows], .5, 20),
             "reference": noise_models.spatial_correlation(d["reference_xyz_mm"], .5, 20)}
    expected = lmmse.mismatch_field_retention(d["candidate_leadfield_v_per_am"][rows, :N], true_h[:, :N],
                                           d["reference_leadfield_v_per_am"][:, :N], true_hb[:, :N], d["source_area_weights"], noise=noise)
    assert (nominal["field_relative"], nominal["field_absolute"], nominal["reference_field_absolute"]) == expected
    true_engine = LayoutSearchMetrics(np.vstack([true_h[:, :N], true_hb[:, :N]]), true_hb[:, :N], d["source_area_weights"])
    assert nominal["sensitivity_tail"] == true_engine.sensitivity_tail(np.arange(10), count=10)
    assert np.isfinite(nominal["localization_relative"])


def test_other_head_scores_k_layouts_with_the_head_reference(bank):
    d, rows = bank["data"], layout(bank, 9, seed=9)
    head_h, head_hb = d["candidate_leadfield_v_per_am"][rows] * 1.1, d["reference_leadfield_v_per_am"] * .9
    head_xyz, head_reference = d["candidate_xyz_mm"][rows] * 1.05, d["reference_xyz_mm"] * 1.05
    weights = d["source_area_weights"] * 1.3
    def head_space(root, head_id, points, data, progress, spacing_mm):
        assert len(points) == 9 and spacing_mm == 4  # the request's minimum spacing (plan 0005 slice 9)
        sources = SourceSet(head_id, d["source_xyz_mm"], d["generation_xyz_mm"], weights, d["generation_area_weights"])
        return (ForwardInput(sources, ElectrodeFields(head_hb, head_reference, N), ElectrodeFields(head_h, head_xyz, N)),
                {"head_package": {"mapping": {"same_subject_as_ernie": False}}, "scalp_node_table": {"table_id": "t"}})
    with patch.object(de, "head_space", side_effect=head_space):
        result = evaluate(bank, request(d["candidate_xyz_mm"][rows], [0] * 4 + [1] * 5, head_id="ixi002", noise_model=SPATIAL))
    engine = LayoutSearchMetrics(np.vstack([head_h[:, :N], head_hb[:, :N]]), head_hb[:, :N], weights,
                                 noise_kernel=(np.vstack([head_xyz, head_reference]), head_reference, .5, 20))
    own = engine.evaluate(np.arange(9), snr_db=(20,), count=9)["conditions"][0]
    assert result["forward_mode"] == "head_scalp_node_table"
    assert result["nominal"]["field_relative"] == own["field_retention_unclipped"]
    assert result["nominal"]["sensitivity_tail"] == engine.sensitivity_tail(np.arange(9), count=9)


def test_k_results_keep_the_64_electrode_format(bank):
    d = bank["data"]
    small = evaluate(bank, request(d["candidate_xyz_mm"][layout(bank, 8, seed=1)], labels_for(8)))
    full = evaluate(bank, request(d["candidate_xyz_mm"][layout(bank, 64, seed=1)], labels_for(64)))
    assert small["schema"] == full["schema"] == "design-evaluation/2"
    assert list(small) == list(full) and list(small["nominal"]) == list(full["nominal"])
    assert list(small["provenance"]) == list(full["provenance"])
    assert len(small["evaluated_xyz_mm"]) == 8 and len(full["evaluated_xyz_mm"]) == 64


def test_an_extension_metric_with_the_same_name_cannot_replace_a_nominal_score(bank):
    """Exercise the real scoring path on synthetic fields with and without a metric."""
    raw = request(bank["data"]["candidate_xyz_mm"][layout(bank, 48)], labels_for(48))
    plain = evaluate(bank, raw)
    selected = [{"id": "example.other", "options": {}}]

    class Metric:
        def metrics(self, items, seed, inputs):
            assert items == selected and seed == raw["seed"]
            assert inputs["scores"] == plain["nominal"]
            return {"example.other": {"field_relative": -1.0}}

        def finish(self):
            return {"metrics:example.other": {"describe": {}}}

    extended = evaluate(bank, {**raw, "extension_metrics": selected}, plugins=Metric())
    assert "extension_metrics" not in plain
    assert extended["extension_metrics"]["example.other"]["field_relative"] == -1.0
    assert extended["nominal"] == plain["nominal"]
    assert extended["evaluated_xyz_mm"] == plain["evaluated_xyz_mm"]


def test_a_result_names_the_digest_of_the_code_of_the_worker_that_computed_it(bank):
    """Phase 4, slice 14 (``design-evaluation/2``): ``provenance.code_sha256`` is the digest of the code the service's
    identity names for that worker on the root (``jobs.identity.code_digests``: its closure with its resources), the
    design worker's, or a personal head's when that worker runs it (``personal_head.main``); 0.x's was this module's
    file alone."""
    from eeglayoutlab.jobs import identity
    from eeglayoutlab.schemas import jsjson
    from eeglayoutlab.workflows import personal_head

    raw = request(bank["data"]["candidate_xyz_mm"][layout(bank, 8, seed=2)], labels_for(8))
    for worker, options in (("design_evaluation", {}), ("personal_head_evaluation", {"worker": personal_head.WORKER})):
        result = evaluate(bank, raw, **options)
        assert result["schema"] == "design-evaluation/2"
        assert result["provenance"]["code_sha256"] == jsjson.sha256_hex(identity.code_digests(str(ROOT), worker))


def test_direct_fem_for_k_holds_the_native_lock_and_publishes_nothing(bank, tmp_path):
    d = bank["data"]
    points = d["candidate_xyz_mm"][layout(bank, 10, seed=5)] + [0, 0, 1.]  # off the bank: a new solve
    calls = []
    def native_field(root, xyz, data, pointer, report, progress, **options):
        if len(xyz) < 64:  # 64 electrodes take the lock inside the (here replaced) reception session
            assert (Path(root).resolve() / "results/v2/reception_forward/native-worker.lock").is_file()
        calls.append(options)
        return bank["field"](xyz), xyz, 0., {"head_hashes": {}}
    refused = AssertionError("K layouts must not open the reception forward session")
    with patch("eeglayoutlab.forward.scalp_node_table.available", return_value=False), \
         patch.object(de, "native_field", side_effect=native_field), \
         patch("eeglayoutlab.forward.reception_forward_provider.design_forward_session", side_effect=refused):
        result = evaluate(bank, request(points, labels_for(10)), root=tmp_path)
    # The request's minimum spacing (plan 0005 slice 9) reaches the solve's projection: 4 mm by default.
    assert calls == [{"spacing_mm": 4}] and result["forward_mode"] == "direct_fem"
    # 64 electrodes keep the reception session and its publisher.
    @contextmanager
    def session(root, xyz):
        assert len(xyz) == 64
        yield "publisher"
    points = d["candidate_xyz_mm"][layout(bank, 64, seed=5)] + [0, 0, 1.]
    with patch("eeglayoutlab.forward.scalp_node_table.available", return_value=False), \
         patch.object(de, "native_field", side_effect=native_field), \
         patch("eeglayoutlab.forward.reception_forward_provider.design_forward_session", side_effect=session):
        evaluate(bank, request(points, labels_for(64)), root=tmp_path)
    assert calls[-1] == {"reception_publisher": "publisher", "spacing_mm": 4}


def k_request(count=10, **design):
    xyz = cap(count, 90.)
    raw = request(xyz, labels_for(count))
    raw["design"].update(design)
    return raw


def refusal(raw):
    with pytest.raises(ValueError) as error:
        de.validate_request(raw)
    return str(error.value)


def test_validate_request_accepts_8_to_64_electrodes_with_free_allocation():
    for count, labels in ((8, [0] * 3 + [1] * 5), (12, [i // 2 for i in range(12)]), (63, [0] * 2 + [1] * 61),
                          (9, [0] * 9), (16, [0, 1, 2, 3] * 4), (20, [2] * 5 + [0] * 10 + [1] * 5)):
        raw = k_request(count, region_indices=labels)
        assert de.validate_request(raw) is raw
    base = k_request(10)
    for extra in ({"noise_model": SPATIAL}, {"noise_model": BACKGROUND}, {"conductivity_scenario": "skull_x2"},
                  {"head_id": "ixi002"}, {"data_prior": PRIOR}):
        assert de.validate_request({**base, **extra})


def test_validate_request_refuses_k_layouts_with_clear_messages():
    coordinates = "Requires 8 to 64 distinct finite electrode coordinates"
    assert refusal(k_request(7)) == coordinates
    assert refusal(k_request(65)) == coordinates
    assert refusal(k_request(0, xyz_mm=[], region_indices=[])) == coordinates
    duplicate = k_request(10); duplicate["design"]["xyz_mm"][4] = duplicate["design"]["xyz_mm"][2]
    assert refusal(duplicate) == coordinates
    for value in (float("nan"), 501.):
        bad = k_request(10); bad["design"]["xyz_mm"][1][0] = value
        assert refusal(bad) == coordinates
    assert refusal(k_request(10, xyz_mm=[p[:2] for p in k_request(10)["design"]["xyz_mm"]])) == coordinates
    assert refusal(k_request(10, region_indices=[0] * 9 + [1])) == "Every region needs at least 2 electrodes"
    assert refusal(k_request(10, region_indices=[0, 0, 1, 1, 2, 2, 3, 3, 4, 4])) == "Invalid region labels"  # five regions
    assert refusal(k_request(10, region_indices=[0] * 5 + [2] * 5)) == "Region labels must be zero-based and contiguous"
    assert refusal(k_request(10, region_indices=[1] * 5 + [2] * 5)) == "Region labels must be zero-based and contiguous"
    assert refusal(k_request(10, region_indices=[0] * 9)) == "Invalid region labels"
    assert refusal(k_request(10, region_indices=[0.] * 5 + [1.] * 5)) == "Invalid region labels"
    # Position offsets take K layouts since slice 5; session robustness since slice 6, under protocol standard/2.
    for radius in (3, 6, 10):
        perturb = {**k_request(10), "action": "perturb", "radius_mm": radius}
        assert de.validate_request(perturb) is perturb
    robust = {**k_request(10), "robustness": "standard/2"}
    assert de.validate_request(robust) is robust
    assert refusal({**k_request(10), "robustness": "standard/1"}) == \
        'robustness must be "standard/2" for layouts of fewer than 64 electrodes'
    assert refusal({**k_request(10), "seed": -1}) == "Unsupported evaluation action, displacement or seed"
    close = k_request(10); close["design"]["xyz_mm"][1] = [close["design"]["xyz_mm"][0][0] + 3., *close["design"]["xyz_mm"][0][1:]]
    assert refusal(close) == "最小直线点距需达到4 mm；请修改坐标后计算。"


def test_validate_request_keeps_every_64_electrode_message():
    base = k_request(64)
    assert de.validate_request(base) is base
    assert de.validate_request({**base, "action": "perturb"})
    assert de.validate_request({**base, "robustness": "standard/1"})
    assert refusal({**base, "robustness": "standard/2"}) == 'robustness must be "standard/1"'
    duplicate = k_request(64); duplicate["design"]["xyz_mm"][4] = duplicate["design"]["xyz_mm"][2]
    assert refusal(duplicate) == "Requires 64 distinct finite electrode coordinates"
    assert refusal(k_request(64, xyz_mm=[p[:2] for p in base["design"]["xyz_mm"]])) == "Requires 64 distinct finite electrode coordinates"
    assert refusal(k_request(64, region_indices=[0] * 10 + [1] * 10 + [2] * 10 + [3] * 10 + [4] * 24)) == "Invalid region labels"
    assert refusal(k_request(64, region_indices=[0] * 31 + [1] * 33)) == "Region allocation must be balanced and zero-based"
    assert refusal(k_request(64, region_indices=[1] * 32 + [2] * 32)) == "Region allocation must be balanced and zero-based"
    assert refusal({**base, "action": "search"}) == "Unsupported evaluation action, displacement or seed"
    close = k_request(64); close["design"]["xyz_mm"][1] = [close["design"]["xyz_mm"][0][0] + 3., *close["design"]["xyz_mm"][0][1:]]
    assert refusal(close) == "最小直线点距需达到4 mm；请修改坐标后计算。"


# --- Position offsets for K electrodes (plan 0005 slice 5) ------------------------------------------------------

def original_fixed_estimator(nominal, observed, reference, weights, snr_db=20, noise=None):
    """fixed_estimator_retention before K layouts, operation for operation."""
    c = helmert_contrast(64)
    w = np.asarray(weights, float) / np.sum(weights)
    t, a, b = (c @ x for x in (reference, nominal, observed))
    scale = np.sqrt(np.sum(t * t * w) / 63)
    t, a, b = t / scale, a / scale, b / scale
    variance = 10. ** (-snr_db / 10)
    if noise is None:
        n_nominal = n_observed = n_reference = np.eye(63)
    else:
        n_nominal, n_observed, n_reference = (c @ noise[key] @ c.T for key in ('nominal', 'observed', 'reference'))
    def estimator(h, n):
        covariance = (h * w) @ h.T + variance * n
        return cho_solve(cho_factor(covariance, lower=True), ((t * w) @ h.T).T).T
    def explained(transform, h, n):
        residual = t - transform @ h
        error = np.sum(residual * residual * w) + variance * (np.sum(transform * transform) if noise is None else np.sum((transform @ n) * transform))
        return float(1 - error / np.sum(t * t * w))
    baseline = explained(estimator(t, n_reference), t, n_reference)
    return explained(estimator(a, n_nominal), b, n_observed) / baseline


def direct_fixed_estimator(nominal, observed, reference, weights, snr_db=20, noise=None):
    """The frozen nominal LMMSE written out with other bases, for any K: the candidate is observed through its
    differences to its first electrode (any invertible map of the K-1 reference-free channels gives the same
    estimate), the target is the reference in an orthonormal zero-sum basis from a QR factorization (any such
    basis explains the same energy), and the noise of each side is transformed with its own map."""
    def zero_sum_basis(count):
        q, _ = np.linalg.qr(np.eye(count) - 1. / count)
        return q[:, :count - 1].T
    def differences(count):
        return np.hstack([-np.ones((count - 1, 1)), np.eye(count - 1)])
    k = len(nominal)
    w = np.asarray(weights, float) / np.sum(weights)
    q, d = zero_sum_basis(64), differences(k)
    target = q @ reference
    scale2 = np.sum(target * target * w) / 63
    variance = 10. ** (-snr_db / 10) * scale2
    n = {key: np.eye(len(x)) if noise is None else noise[key] for key, x in
         (('nominal', nominal), ('observed', observed), ('reference', reference))}
    def explained(trained, trained_noise, seen, seen_noise):
        covariance = (trained * w) @ trained.T + variance * trained_noise
        transform = np.linalg.solve(covariance, trained @ (target * w).T).T
        residual = target - transform @ seen
        error = np.sum(residual * residual * w) + variance * np.trace(transform @ seen_noise @ transform.T)
        return 1 - error / np.sum(target * target * w)
    r = zero_sum_basis(64) @ reference  # the reference observes its own contrasts
    baseline = explained(r, q @ n['reference'] @ q.T, r, q @ n['reference'] @ q.T)
    return explained(d @ nominal, d @ n['nominal'] @ d.T, d @ observed, d @ n['observed'] @ d.T) / baseline


@pytest.mark.parametrize("snr", [10, 20])
@pytest.mark.parametrize("correlated", [False, True])
def test_k64_fixed_estimator_follows_the_original_arithmetic_bit_for_bit(bank, snr, correlated):
    d = bank["data"]
    rng = np.random.default_rng(64 + snr)
    rows, moved = layout(bank, 64, seed=snr), layout(bank, 64, seed=snr + 1)
    fields = [d["candidate_leadfield_v_per_am"][rows, :N], d["candidate_leadfield_v_per_am"][moved, :N],
              d["reference_leadfield_v_per_am"][:, :N]]
    noise = None if not correlated else {name: noise_models.spatial_correlation(points, .5, 20) for name, points in
        (("nominal", d["candidate_xyz_mm"][rows]), ("observed", d["candidate_xyz_mm"][moved]), ("reference", d["reference_xyz_mm"]))}
    for nominal, observed, reference, weights in ((*fields, d["source_area_weights"]),
                                                  (*rng.normal(size=(3, 64, 300)), rng.uniform(.1, 1, 300))):
        assert lmmse.fixed_estimator_retention(nominal, observed, reference, weights, snr, noise) == \
            original_fixed_estimator(nominal, observed, reference, weights, snr, noise)


@pytest.mark.parametrize("count", [8, 16, 40, 63, 64])
@pytest.mark.parametrize("correlated", [False, True])
def test_fixed_estimator_for_k_electrodes_is_the_frozen_lmmse(bank, count, correlated):
    d = bank["data"]
    rows, moved = layout(bank, count, seed=300 + count), layout(bank, count, seed=400 + count)
    h, changed, hb = (d["candidate_leadfield_v_per_am"][rows, :N], d["candidate_leadfield_v_per_am"][moved, :N],
                      d["reference_leadfield_v_per_am"][:, :N])
    noise = None if not correlated else {name: noise_models.spatial_correlation(points, .5, 20) for name, points in
        (("nominal", d["candidate_xyz_mm"][rows]), ("observed", d["candidate_xyz_mm"][moved]), ("reference", d["reference_xyz_mm"]))}
    weights = d["source_area_weights"]
    for snr in (10, 20):
        assert lmmse.fixed_estimator_retention(h, changed, hb, weights, snr, noise) == pytest.approx(
            direct_fixed_estimator(h, changed, hb, weights, snr, noise), rel=1e-9, abs=1e-12)
    # Unmoved electrodes: the frozen estimator is the matched one, i.e. the search's field retention with count=K.
    model = None if not correlated else SPATIAL
    own = search_engine(bank, model).make_state(rows, count=count).field_relative
    assert lmmse.fixed_estimator_retention(h, h, hb, weights, noise=None if noise is None else {**noise, "observed": noise["nominal"]}) \
        == pytest.approx(own, rel=1e-10)
    with pytest.raises(ValueError, match="K nominal and observed rows and 64 reference rows"):
        lmmse.fixed_estimator_retention(h, changed[:-1], hb, weights)
    with pytest.raises(ValueError, match="K nominal and observed rows and 64 reference rows"):
        lmmse.fixed_estimator_retention(h, changed, hb[:-1], weights)


def spread_rows(xyz, count, gap, seed=1):
    """``count`` bank rows at least ``gap`` mm apart, in a shuffled order."""
    chosen = []
    for i in np.random.default_rng(seed).permutation(len(xyz)):
        if all(np.linalg.norm(xyz[i] - xyz[j]) >= gap for j in chosen):
            chosen.append(int(i))
        if len(chosen) == count:
            return np.array(chosen)
    raise AssertionError("bank too sparse for the layout")


@pytest.mark.parametrize("count, regions", [(8, 2), (12, 6), (16, 3), (40, 4), (63, 1)])
def test_displaced_indices_give_k_distinct_nodes_within_the_cap(count, regions):
    bank_xyz = cap(1200, 90.)
    rows = spread_rows(bank_xyz, count, 22.)
    xyz, labels = bank_xyz[rows], np.arange(count) % regions
    allowed = np.ones(len(bank_xyz), bool)
    allowed[rows[:2]] = False  # two electrodes must move off their own node
    chosen, trial = de.displaced_indices(xyz, labels, bank_xyz, 10, np.random.default_rng(np.random.SeedSequence([42, 0])), allowed)
    moved = bank_xyz[chosen]
    assert chosen.shape == (count,) and len(set(chosen.tolist())) == count and allowed[chosen].all()
    assert np.linalg.norm(moved - xyz, axis=1).max() <= 10 + 1e-7 and not np.isin(rows[:2], chosen).any()
    assert np.array_equal(trial["xyz_mm"], moved) and trial["candidate_bank_indices"] == chosen.tolist()
    assert trial["region_indices"] == labels.tolist() and len(trial["requested_xyz_mm"]) == count
    # One random direction per region, of any count, drawn first from the trial's stream.
    directions = np.random.default_rng(np.random.SeedSequence([42, 0])).normal(size=(regions, 3))
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    np.testing.assert_allclose(np.asarray(trial["requested_xyz_mm"]) - xyz, 10 * directions[labels], rtol=0, atol=1e-12)
    assert trial["unchanged_fraction"] == np.mean(np.linalg.norm(moved - xyz, axis=1) <= 1e-7)
    assert trial["minimum_chord_distance_mm"] == pytest.approx(float(np.min(np.linalg.norm(moved[:, None] - moved[None], axis=2)[np.triu_indices(count, 1)])))
    again, same = de.displaced_indices(xyz, labels, bank_xyz, 10, np.random.default_rng(np.random.SeedSequence([42, 0])), allowed)
    assert np.array_equal(again, chosen) and same == trial
    # Without a free node within the cap for every electrode there is no assignment.
    lonely = np.ones(len(bank_xyz), bool)
    lonely[np.linalg.norm(bank_xyz - xyz[0], axis=1) <= 10] = False
    with pytest.raises(ValueError, match="No distinct bank assignment within displacement cap"):
        de.displaced_indices(xyz, labels, bank_xyz, 10, np.random.default_rng(1), lonely)


@pytest.fixture(scope="module")
def dense(bank):
    """The synthetic bank with 1,200 candidates about 6 mm apart, so a 10 mm offset finds several nodes."""
    candidates = cap(1200, 90.)
    data = {**bank["data"], "candidate_xyz_mm": candidates, "candidate_leadfield_v_per_am": bank["field"](candidates),
            "_allowed_bank": np.ones(len(candidates), bool)}
    return {**bank, "data": data}


def dense_engine(dense, model=None, prior=False):
    d = dense["data"]
    weights = dense["prior_weights"][0] if prior else d["source_area_weights"]
    kernel = prior_model.kernel(PRIOR) if prior else noise_models.field_kernel(model)
    return LayoutSearchMetrics(d["candidate_leadfield_v_per_am"][:, :N], d["reference_leadfield_v_per_am"][:, :N], weights,
        noise_kernel=None if kernel is None else (d["candidate_xyz_mm"], d["reference_xyz_mm"], *kernel)), weights, kernel


@pytest.mark.parametrize("count", [8, 16])
@pytest.mark.parametrize("option", ["iid", "spatial", "prior"])
def test_k_layout_offsets_score_each_trial_with_the_search_definitions(dense, count, option):
    d = dense["data"]
    rows = spread_rows(d["candidate_xyz_mm"], count, 25., seed=count)
    labels = [i % 2 for i in range(count)]
    extra = {"iid": {}, "spatial": {"noise_model": SPATIAL}, "prior": {"data_prior": PRIOR}}[option]
    raw = request(d["candidate_xyz_mm"][rows], labels, **{**extra, "action": "perturb", "radius_mm": 10})
    result = evaluate(dense, raw)
    engine, weights, kernel = dense_engine(dense, SPATIAL if option == "spatial" else None, prior=option == "prior")
    assert result["nominal"]["field_relative"] == pytest.approx(
        engine.make_state(rows, count=count).field_relative, rel=1e-9)
    hc, hb = d["candidate_leadfield_v_per_am"][:, :N], d["reference_leadfield_v_per_am"][:, :N]
    trials = result["trials"]
    assert [t["index"] for t in trials] == [0, 1, 2, 3] and all(t["status"] == "completed" for t in trials)
    for i, trial in enumerate(trials):
        chosen, expected = de.displaced_indices(d["candidate_xyz_mm"][rows], np.asarray(labels), d["candidate_xyz_mm"], 10,
                                                np.random.default_rng(np.random.SeedSequence([42, i])), d["_allowed_bank"])
        assert trial["candidate_bank_indices"] == chosen.tolist() and len(trial["xyz_mm"]) == count
        assert {key: trial[key] for key in expected} == expected
        assert trial["actual_max_mm"] > 0 and trial["unchanged_fraction"] < 1
        # Field and sensitivity: the search's own scores of the displaced rows (count=K).
        assert trial["field_relative"] == pytest.approx(engine.make_state(chosen, count=count).field_relative, rel=1e-9)
        assert trial["sensitivity_tail"] == pytest.approx(engine.sensitivity_tail(chosen, count=count), rel=1e-9)
        noise = None if kernel is None else {name: noise_models.spatial_correlation(points, *kernel) for name, points in
            (("nominal", d["candidate_xyz_mm"][rows]), ("observed", d["candidate_xyz_mm"][chosen]), ("reference", d["reference_xyz_mm"]))}
        assert trial["fixed_estimator_field_relative"] == lmmse.fixed_estimator_retention(hc[rows], hc[chosen], hb, weights, noise=noise)
        assert trial["fixed_estimator_field_relative"] == pytest.approx(
            direct_fixed_estimator(hc[rows], hc[chosen], hb, weights, noise=noise), rel=1e-9)
    assert list(result) == list(evaluate(dense, {**raw, "action": "evaluate"}))


def test_k64_offsets_follow_the_original_arithmetic_bit_for_bit(dense):
    """The perturbation loop of a 64-electrode layout before K layouts, operation for operation."""
    d = dense["data"]
    rows = spread_rows(d["candidate_xyz_mm"], 64, 20., seed=7)
    labels = np.array([i % 4 for i in range(64)])
    for extra in ({}, {"noise_model": SPATIAL}):
        result = evaluate(dense, request(d["candidate_xyz_mm"][rows], labels.tolist(), action="perturb", radius_mm=10, **extra))
        kernel = noise_models.field_kernel(extra.get("noise_model"))
        hc, hb, weights = d["candidate_leadfield_v_per_am"], d["reference_leadfield_v_per_am"], d["source_area_weights"]
        xyz, bank_xyz, reference_xyz = d["candidate_xyz_mm"][rows], d["candidate_xyz_mm"], d["reference_xyz_mm"]
        for i, trial in enumerate(result["trials"]):
            chosen, expected = de.displaced_indices(xyz, labels, bank_xyz, 10, np.random.default_rng(np.random.SeedSequence([42, i])), d["_allowed_bank"])
            changed = hc[chosen, :N]
            engine = LayoutSearchMetrics(changed, hb[:, :N], weights, noise_kernel=None if kernel is None else (bank_xyz[chosen], reference_xyz, *kernel))
            correlations = None if kernel is None else {name: noise_models.spatial_correlation(points, *kernel) for name, points in
                (("nominal", xyz), ("observed", bank_xyz[chosen]), ("reference", reference_xyz))}
            assert trial == {**expected, "index": i, "status": "completed",
                             "field_relative": engine.make_state(np.arange(64)).field_relative,
                             "sensitivity_tail": engine.sensitivity_tail(np.arange(64)),
                             "fixed_estimator_field_relative": original_fixed_estimator(hc[rows, :N], changed, hb[:, :N], weights, noise=correlations)}


def test_k_offsets_reject_geometry_below_4_mm_and_need_bank_points(dense):
    d = dense["data"]
    xyz = d["candidate_xyz_mm"]
    rows = spread_rows(xyz, 10, 25., seed=3)
    # Two electrodes about 6.6 mm apart and a bank node between them; the other nodes are at least 6.5 mm apart, so
    # within 6 mm an electrode keeps its node or one of the two takes the middle one, 3.3 mm from the other.
    near = int(np.argsort(np.linalg.norm(xyz - xyz[rows[0]], axis=1))[1])
    close = np.r_[rows[:9], near]
    middle = (xyz[rows[0]] + xyz[near]) / 2
    middle *= 90. / np.linalg.norm(middle)
    crowded = {**dense, "data": {**d, "candidate_xyz_mm": np.vstack([xyz, middle]), "_allowed_bank": np.ones(len(xyz) + 1, bool),
                                 "candidate_leadfield_v_per_am": np.vstack([d["candidate_leadfield_v_per_am"], dense["field"](middle[None])])}}
    statuses = set()
    for seed in range(12):
        result = evaluate(crowded, request(xyz[close], [0] * 5 + [1] * 5, action="perturb", radius_mm=6, seed=seed))
        for trial in result["trials"]:
            statuses.add(trial["status"])
            if trial["status"] == "geometry_rejected":
                assert trial["minimum_chord_distance_mm"] < 4 - 1e-7 and trial["message"] == "偏移后点距小于4 mm"
                assert trial["field_relative"] is None and trial["fixed_estimator_field_relative"] is None
                assert "sensitivity_tail" not in trial and len(trial["xyz_mm"]) == 10
    assert statuses == {"completed", "geometry_rejected"}
    # Offsets index the bank: a point off the bank is refused, with the layout's own count.
    off = xyz[rows].copy(); off[3] += [0, 0, .5]
    with pytest.raises(ValueError) as caught:
        evaluate(dense, request(off, [0] * 5 + [1] * 5, action="perturb"))
    assert str(caught.value) == "网格偏移需要10点均存在于候选前向库。新坐标请使用“评价当前坐标”，执行FEM评价。"
    full = xyz[spread_rows(xyz, 64, 20., seed=7)].copy(); full[0] += [0, 0, .5]
    with pytest.raises(ValueError) as caught:
        evaluate(dense, request(full, labels_for(64), action="perturb"))
    assert str(caught.value) == "网格偏移需要64点均存在于候选前向库。新坐标请使用“评价当前坐标”，执行FEM评价。"


def test_k_offset_results_pass_the_service_validator(dense):
    pytest.importorskip("pydantic")
    import json
    from eeglayoutlab.jobs.design_result import normalize_design_request, validate_design_result
    from eeglayoutlab.schemas import jsjson
    d = dense["data"]
    rows = spread_rows(d["candidate_xyz_mm"], 12, 25., seed=12)
    raw = request(d["candidate_xyz_mm"][rows], [i % 3 for i in range(12)], action="perturb", radius_mm=10)
    canonical = normalize_design_request(raw)  # the worker's input in the service
    result = jsjson.parse(json.dumps(evaluate(dense, canonical), ensure_ascii=False, allow_nan=False))
    validate_design_result(result, canonical)
    assert len(result["trials"]) == 4 and all(len(t["candidate_bank_indices"]) == 12 for t in result["trials"])
