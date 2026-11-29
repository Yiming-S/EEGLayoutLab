"""Design evaluation of layouts with 8 to 64 electrodes (plan 0005 slice 3, decisions K3 and K4).

Synthetic dipole fields stand in for the frozen bank, so no data bundle or native
runtime is needed. A K < 64 layout is scored with the radius search's definitions
(LayoutSearchMetrics with count=K on the candidate bank); 64-electrode layouts
keep the arithmetic that predates K layouts, operation for operation.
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
from compact_eeg import noise_models
from compact_eeg.layout_search_metrics import LayoutSearchMetrics
from compact_eeg.metrics import helmert_contrast
from compact_eeg.prototype_localization import evaluate_grid_localization
from compact_eeg.workflows import data_prior
from compact_eeg.workflows import design_evaluation as de

N, G = 4096, 256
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


def evaluate(bank, raw, root=ROOT):
    with patch.object(de, "load_bank", return_value=(bank["data"], {"sha256": "b" * 64}, {})), \
         patch.object(data_prior, "apply", return_value=bank["prior_weights"]):
        return de.evaluate(raw, root=root)


def search_engine(bank, model=None, prior=None):
    """LocalRadiusComputer.engine_for on the synthetic bank: the search's own field engine."""
    d = bank["data"]
    hc, hb = d["candidate_leadfield_v_per_am"][:, :N], d["reference_leadfield_v_per_am"][:, :N]
    if prior is not None:
        kernel = data_prior.kernel(prior)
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
    model = data_prior.noise_model(PRIOR) if option == "prior" else extra.get("noise_model")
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
    stacked = de.layout_engine(d["candidate_leadfield_v_per_am"][rows, :N], d["candidate_xyz_mm"][rows],
                               d["reference_leadfield_v_per_am"][:, :N], d["reference_xyz_mm"], d["source_area_weights"], kernel)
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
    whole = de.layout_engine(d["candidate_leadfield_v_per_am"][:64, :N], d["candidate_xyz_mm"][:64],
                             d["reference_leadfield_v_per_am"][:, :N], d["reference_xyz_mm"], d["source_area_weights"], kernel)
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
    assert result["request"] == raw and result["schema"] == "design-evaluation/1"


@pytest.mark.parametrize("correlated", [False, True])
def test_k64_mismatch_follows_the_original_arithmetic_bit_for_bit(bank, correlated):
    d, rows = bank["data"], layout(bank, 64, seed=7)
    rng = np.random.default_rng(3)
    h, hb = d["candidate_leadfield_v_per_am"][rows, :N], d["reference_leadfield_v_per_am"][:, :N]
    true, true_reference = h * (1 + .2 * rng.normal(size=(64, 1))), hb * (1 + .2 * rng.normal(size=(64, 1)))
    noise = None if not correlated else {"candidate": noise_models.spatial_correlation(d["candidate_xyz_mm"][rows], .5, 20),
                                         "reference": noise_models.spatial_correlation(d["reference_xyz_mm"], .5, 20)}
    for snr in (10, 20):
        assert de.mismatch_field_retention(h, true, hb, true_reference, d["source_area_weights"], snr, noise) == \
            original_mismatch(h, true, hb, true_reference, d["source_area_weights"], snr, noise)


def test_localization_covariance_for_k_electrodes(bank):
    d = bank["data"]
    reference = d["reference_leadfield_v_per_am"][:, :N]
    weights, variance = d["source_area_weights"], .25
    kappa = noise_models.background_scale(reference, weights, variance, .5, 1e-8)
    full = noise_models.localization_covariance(BACKGROUND, None, reference, weights, variance, 1e-8, kappa)
    # 64 electrodes take noise_models' own function, so its value is the same array bit for bit.
    assert np.array_equal(de.localization_covariance(BACKGROUND, None, reference, weights, variance, 1e-8, kappa), full)
    rows = np.array([3, 17, 22, 40, 41, 50, 58, 63, 0, 9])
    subset = de.localization_covariance(BACKGROUND, None, reference[rows], weights, variance, 1e-8, kappa)
    # The same formula with a K x K identity: the principal submatrix of the 64-electrode covariance.
    assert subset.shape == (10, 10)
    np.testing.assert_allclose(subset, full[np.ix_(rows, rows)], rtol=1e-12, atol=0)
    assert np.array_equal(subset, subset.T)
    xyz = d["reference_xyz_mm"][rows]
    assert np.array_equal(de.localization_covariance(SPATIAL, xyz, reference[rows], weights, variance, 1e-8),
                          variance * noise_models.spatial_correlation(xyz, .5, 20))
    assert de.localization_covariance(None, xyz, reference[rows], weights, variance, 1e-8) is None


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
    relative, candidate, reference = de.mismatch_field_retention(h, h, hb, hb, weights, noise=noise)
    own = search_engine(bank, model).evaluate(rows, snr_db=(20,), count=count)["conditions"][0]
    assert relative == pytest.approx(own["field_retention_unclipped"], rel=1e-10)
    assert candidate == pytest.approx(own["candidate_field_explained_energy"], rel=1e-10)
    assert reference == pytest.approx(own["reference_field_explained_energy"], rel=1e-10)
    with pytest.raises(ValueError, match="K candidate rows"):
        de.mismatch_field_retention(h, h[:-1], hb, hb, weights)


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
    expected = de.mismatch_field_retention(d["candidate_leadfield_v_per_am"][rows, :N], true_h[:, :N],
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
    def head_space(root, head_id, points, data, progress):
        assert len(points) == 9
        return (head_h, head_hb, head_xyz, head_reference, weights, (d["source_xyz_mm"], d["generation_xyz_mm"], d["generation_area_weights"]),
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
    assert small["schema"] == full["schema"] == "design-evaluation/1"
    assert list(small) == list(full) and list(small["nominal"]) == list(full["nominal"])
    assert list(small["provenance"]) == list(full["provenance"])
    assert len(small["evaluated_xyz_mm"]) == 8 and len(full["evaluated_xyz_mm"]) == 64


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
    with patch("compact_eeg.workflows.scalp_node_table.available", return_value=False), \
         patch.object(de, "native_field", side_effect=native_field), \
         patch("compact_eeg.workflows.reception_forward_provider.design_forward_session", side_effect=refused):
        result = evaluate(bank, request(points, labels_for(10)), root=tmp_path)
    assert calls == [{}] and result["forward_mode"] == "direct_fem"
    # 64 electrodes keep the reception session and its publisher.
    @contextmanager
    def session(root, xyz):
        assert len(xyz) == 64
        yield "publisher"
    points = d["candidate_xyz_mm"][layout(bank, 64, seed=5)] + [0, 0, 1.]
    with patch("compact_eeg.workflows.scalp_node_table.available", return_value=False), \
         patch.object(de, "native_field", side_effect=native_field), \
         patch("compact_eeg.workflows.reception_forward_provider.design_forward_session", side_effect=session):
        evaluate(bank, request(points, labels_for(64)), root=tmp_path)
    assert calls[-1] == {"reception_publisher": "publisher"}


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
    assert refusal({**k_request(10), "action": "perturb"}).startswith("Position offsets (action perturb) need a 64-electrode layout")
    assert refusal({**k_request(10), "robustness": "standard/1"}).startswith("Session robustness needs a 64-electrode layout")
    assert refusal({**k_request(10), "seed": -1}) == "Unsupported evaluation action, displacement or seed"
    close = k_request(10); close["design"]["xyz_mm"][1] = [close["design"]["xyz_mm"][0][0] + 3., *close["design"]["xyz_mm"][0][1:]]
    assert refusal(close) == "最小直线点距需达到4 mm；请修改坐标后计算。"


def test_validate_request_keeps_every_64_electrode_message():
    base = k_request(64)
    assert de.validate_request(base) is base
    assert de.validate_request({**base, "action": "perturb"})
    assert de.validate_request({**base, "robustness": "standard/1"})
    duplicate = k_request(64); duplicate["design"]["xyz_mm"][4] = duplicate["design"]["xyz_mm"][2]
    assert refusal(duplicate) == "Requires 64 distinct finite electrode coordinates"
    assert refusal(k_request(64, xyz_mm=[p[:2] for p in base["design"]["xyz_mm"]])) == "Requires 64 distinct finite electrode coordinates"
    assert refusal(k_request(64, region_indices=[0] * 10 + [1] * 10 + [2] * 10 + [3] * 10 + [4] * 24)) == "Invalid region labels"
    assert refusal(k_request(64, region_indices=[0] * 31 + [1] * 33)) == "Region allocation must be balanced and zero-based"
    assert refusal(k_request(64, region_indices=[1] * 32 + [2] * 32)) == "Region allocation must be balanced and zero-based"
    assert refusal({**base, "action": "search"}) == "Unsupported evaluation action, displacement or seed"
    close = k_request(64); close["design"]["xyz_mm"][1] = [close["design"]["xyz_mm"][0][0] + 3., *close["design"]["xyz_mm"][0][1:]]
    assert refusal(close) == "最小直线点距需达到4 mm；请修改坐标后计算。"
