from pathlib import Path
import json
import os
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np
import pytest
from scipy.sparse import csr_matrix
from eeglayoutlab.core.geometry.radius_domain import JointSpacing, RadiusDomain
from eeglayoutlab.core.search.local_radius import bounded_radius_search, select_radius_center_combinations
from eeglayoutlab.core.types import SearchOutcome
from eeglayoutlab.workflows.local_radius_compute import validate_request, request_rois



def searched(*args, **options):
    """The final snapshot and the diagnostics of a search: what the tests below read of its outcome
    (``eeglayoutlab.core.types.SearchOutcome``; tests/test_internal_types.py reads its other members)."""
    outcome = bounded_radius_search(*args, **options)
    assert isinstance(outcome, SearchOutcome)
    return outcome.winner, outcome.diagnostics


@pytest.mark.parametrize("value", [
    {}, {"region_count": True, "radius_mm": 35, "mode": "low_hair"},
    {"region_count": 5, "radius_mm": 35, "mode": "low_hair"},
    {"region_count": 2, "radius_mm": 34, "mode": "low_hair"},
    {"region_count": 2, "radius_mm": 100, "mode": "low_hair"},
    {"region_count": 2, "radius_mm": float("nan"), "mode": "low_hair"},
    {"region_count": 2, "radius_mm": 35, "mode": "arbitrary"},
    {"region_count": 2, "radius_mm": 35, "mode": "preset", "mask_codes": ["PL"]},
    {"region_count": 2, "radius_mm": 35, "mode": "preset", "mask_codes": ["PL.sub", "PR"]},
    {"region_count": 2, "radius_mm": 35, "mode": "low_hair", "mask_codes": ["PL", "PR"]},
    {"region_count": 2, "radius_mm": 35, "mode": "low_hair", "command": "anything"},
])
def test_invalid_request_rejected_without_substitution(value):
    with pytest.raises(ValueError):
        validate_request(value)


def test_canonical_request_and_exact_masks():
    value = validate_request({"region_count": 2, "radius_mm": 35., "mode": "preset", "mask_codes": ["PL", "FM"]})
    assert value["radius_mm"] == 35
    assert request_rois(value) == ("left_near_ear_posterolateral_approx", "upper_forehead_midline_approx")
    assert validate_request({"region_count": 1, "radius_mm": 15, "mode": "whole_surface"})["mask_codes"] == []


@pytest.mark.parametrize("noise", [None, {"kind": "iid"}, {"kind": "spatial", "rho": .5, "length_mm": 20.},
    {"kind": "spatial", "rho": .5, "length_mm": 20, "x": 1}, {"kind": "brain_background", "fraction": .5}])
def test_optional_fields_accept_only_their_canonical_form(noise):
    base = {"region_count": 2, "radius_mm": 35, "mode": "low_hair"}
    spatial = {"kind": "spatial", "rho": .5, "length_mm": 20}
    assert "noise_model" not in validate_request(base) and validate_request({**base, "noise_model": spatial})["noise_model"] == spatial
    with pytest.raises(ValueError):
        validate_request({**base, "noise_model": noise})


def chain(n=8, spacing=.005):
    vertices = np.column_stack((np.arange(n) * spacing, np.zeros(n), np.zeros(n)))
    graph = np.zeros((n, n))
    for i in range(n - 1):
        graph[i, i+1] = graph[i+1, i] = spacing
    return vertices, csr_matrix(graph)


def test_radius_shrinks_before_touching_and_respects_original_graph():
    v, graph = chain()
    # Distinct ROI labels do not erase the physical edge 3--4.
    masks = {"left": np.arange(8) < 4, "right": np.arange(8) >= 4}
    d = RadiusDomain(v, graph, np.arange(8), np.ones(8), masks,
        {"left": [0], "right": [7]}, ["left", "right"], .035)
    patch = d.patches([0, 7])
    assert patch["union_connected_component_count"] == 2
    assert patch["radius_limited_by_separation"]
    assert patch["radius_m"] == pytest.approx(.01)
    assert not set(patch["patches"][0]) & set(patch["patches"][1])
    assert patch["union_area_cm2"] == 6


def test_roi_paths_never_cross_forbidden_vertices():
    v, graph = chain(5)
    d = RadiusDomain(v, graph, np.arange(5), np.ones(5), {"a": np.array([1, 0, 1, 1, 1], bool)},
        {"a": [0]}, ["a"], .1)
    assert d.patches([0])["patches"][0].tolist() == [0]


def test_touching_centers_and_duplicate_centers_are_rejected():
    v, graph = chain()
    d = RadiusDomain(v, graph, np.arange(8), np.ones(8), {"a": np.ones(8, bool)},
        {"a": [0, 1, 7]}, ["a", "a"], .02)
    assert d.patches([0, 0]) is None
    assert d.patches([0, 1]) is None


def full_layout_domain():
    v, graph = chain(80, .005)
    d = RadiusDomain(v, graph, np.arange(80), np.ones(80), {"a": np.ones(80, bool)},
        {"a": [0]}, ["a"], .35)
    s = {"candidate_bank_indices": list(range(64)), "region_indices": [0] * 64, "centers": [0]}
    return d, s


def test_layout_count_spacing_and_radius_audit():
    d, s = full_layout_domain()
    check = d.validate(s)
    assert check["actual_region_counts"] == [64]
    assert check["minimum_chord_distance_mm"] == pytest.approx(5)
    assert check["maximum_electrode_graph_distances_mm"][0] <= 350
    assert check["union_connected_component_count"] == 1
    s["candidate_bank_indices"][-1] = 79
    with pytest.raises(ValueError, match="leaves"):
        d.validate(s)


def test_duplicate_indices_and_duplicate_physical_coordinates_rejected():
    d, s = full_layout_domain()
    s["candidate_bank_indices"][-1] = 0
    with pytest.raises(ValueError, match="unique"):
        d.validate(s)
    d, s = full_layout_domain()
    d.vertices[1] = d.vertices[0]
    with pytest.raises(ValueError, match="spacing"):
        d.validate(s)


def test_small_mixed_center_space_is_exhaustive_not_random_sixteen():
    vertices, _ = chain(16)
    centers = {"left": np.arange(8), "right": np.arange(8, 16)}
    combinations, report = select_radius_center_combinations(vertices, centers, ["left", "right"], 2026)
    assert len(combinations) == 64
    assert set(combinations) == {(a, b) for a in range(8) for b in range(8, 16)}
    assert (7, 15) in combinations
    assert report["method"] == "exhaustive_finite_center_tuples"
    assert report["center_tuple_space_size_before_duplicate_filter"] == 64
    assert report["selected_center_combination_count"] == 64
    assert report["finite_center_tuples_exhausted"]
    assert not report["point_packings_exhausted"]
    assert not report["infeasibility_certified"]


def test_same_roi_uses_sorted_center_sets_and_existing_allocation_convention():
    vertices, _ = chain(5)
    combinations, report = select_radius_center_combinations(vertices, {"a": [4, 0, 2]}, ["a", "a"], 1)
    assert combinations == ((0, 2), (0, 4), (2, 4))
    assert report["assignment_convention"] == "ascending_center_id"
    assert report["center_tuple_space_size_before_duplicate_filter"] == 3
    empty, report = select_radius_center_combinations(vertices, {"a": [0]}, ["a", "a"], 1)
    assert empty == ()
    assert report["selected_center_combination_count"] == 0


def test_mixed_roi_keeps_region_labels_and_rejects_repeated_centers():
    vertices, _ = chain(3)
    combinations, report = select_radius_center_combinations(vertices, {"a": [0, 1], "b": [1, 2]}, ["a", "b", "a"], 1)
    assert combinations == ((0, 2, 1), (1, 2, 0))
    assert report["assignment_convention"] == "ordered_region_labels"
    assert report["center_tuple_space_size_before_duplicate_filter"] == 8
    assert report["duplicate_center_tuples_rejected"] == 6


def test_large_center_space_keeps_bounded_selector(monkeypatch):
    import eeglayoutlab.core.search.local_radius as module  # the centre selection reads the name there
    vertices, _ = chain(34)
    calls = []
    def bounded(vertices, centers, rois, **kwargs):
        calls.append(kwargs)
        return ((0, 17),)
    monkeypatch.setattr(module, "bounded_center_combinations", bounded)
    combinations, report = select_radius_center_combinations(vertices,
        {"left": np.arange(17), "right": np.arange(17, 34)}, ["left", "right"], 1)
    assert combinations == ((0, 17),)
    assert calls[0]["maximum_combinations"] == 16
    assert report["center_tuple_space_size_before_duplicate_filter"] == 289
    assert report["method"] == "bounded_center_shortlist"
    assert report["duplicate_center_tuples_rejected"] is None
    assert not report["finite_center_tuples_exhausted"]


def test_exhaustive_center_limit_is_inclusive():
    vertices, _ = chain(32)
    combinations, report = select_radius_center_combinations(vertices,
        {"a": np.arange(16), "b": np.arange(16, 32)}, ["a", "b"], 1)
    assert len(combinations) == 256
    assert report["finite_center_tuples_exhausted"]


def test_bank_count_screen_preserves_no_layout_without_false_global_proof():
    vertices, graph = chain(8)
    domain = RadiusDomain(vertices, graph, np.arange(8), np.ones(8), {"a": np.ones(8, bool)},
        {"a": [0]}, ["a"], .02)
    # No scoring engine is needed: the finite disk has fewer than64 candidates.
    winner, diagnostics = searched(domain, None, ((0,),), 1)
    assert winner is None
    assert diagnostics["attempts"][0]["status"] == "insufficient_bank_candidates"
    assert diagnostics["attempts"][0]["required_region_counts"] == [64]
    assert diagnostics["scored_layouts"] == 0
    assert diagnostics["coordinate_proposals"] == 0
    assert not diagnostics["infeasibility_certified"]


def _grid_patch_fixture():
    """Two ROI regions on a 2D lattice where high-SNR sources favor shifted centers."""
    from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
    xs, ys = np.meshgrid(np.arange(26) * .005, np.arange(10) * .005, indexing="ij")
    n = xs.size
    vertices = np.column_stack((xs.ravel(), ys.ravel(), np.zeros(n)))
    rows, cols, data = [], [], []
    idx_grid = np.arange(n).reshape(26, 10)
    for ix in range(26):
        for iy in range(10):
            u = idx_grid[ix, iy]
            for dx, dy in ((1, 0), (0, 1)):
                jx, jy = ix + dx, iy + dy
                if jx < 26 and jy < 10:
                    v = idx_grid[jx, jy]
                    rows.extend((u, v))
                    cols.extend((v, u))
                    data.extend((.005, .005))
    graph = csr_matrix((data, (rows, cols)), shape=(n, n))
    masks = {
        "left": vertices[:, 0] <= .058,
        "right": vertices[:, 0] >= .065,
    }
    centers = {
        "left": np.array([idx_grid[3, 4], idx_grid[5, 4], idx_grid[7, 4], idx_grid[8, 5]], dtype=np.int64),
        "right": np.array([idx_grid[17, 5], idx_grid[18, 4], idx_grid[20, 4], idx_grid[22, 4]], dtype=np.int64),
    }
    rng = np.random.default_rng(7712)
    # Create spatially varying signal gain peaking near ix=8 (left) and ix=17 (right) so shifting centers helps.
    gain = np.exp(-((vertices[:, 0] - .040) / .028) ** 2) + np.exp(-((vertices[:, 0] - .085) / .028) ** 2) + .25
    patterns = rng.normal(size=(16, 120))
    spatial = rng.normal(size=(n, 16)) * gain[:, None]
    bank = spatial @ patterns + .02 * rng.normal(size=(n, 120))
    ref_idx = np.linspace(0, n - 1, 64, dtype=int)
    weights = rng.uniform(.2, 1.5, 120)
    engine = LayoutSearchMetrics(bank, bank[ref_idx], weights)
    domain = RadiusDomain(vertices, graph, np.arange(n), np.ones(n), masks, centers, ["left", "right"], .045)
    return domain, engine, idx_grid


def test_convergent_fedorov_and_center_shift_with_out_of_disk_repair():
    domain, engine, idx_grid = _grid_patch_fixture()
    # Start solely from outer low-SNR centers (ix=3 and ix=22) so center shifts with out-of-disk repair are exercised.
    start_combos = ((int(idx_grid[3, 4]), int(idx_grid[22, 4])),)
    winner, diag = searched(domain, engine, start_combos, seed=202611)
    assert winner is not None
    checked = domain.validate(winner)
    assert checked["actual_region_counts"] == [32, 32]
    assert checked["union_connected_component_count"] == 2
    assert checked["minimum_chord_distance_mm"] >= 4.0 - 1e-9
    assert winner["objective"] > diag["initial"]["objective"]
    assert diag["center_moves"]["evaluated"] > 0
    assert diag["center_moves"]["accepted"] >= 1
    assert diag["center_moves"]["repaired_electrodes"] >= 1
    assert any(m.get("kind") == "center_shift_with_repair" for m in diag["trace"])
    assert diag["one_opt_converged"]
    # Verify deterministic bitwise reproducibility for the same seed.
    winner2, diag2 = searched(domain, engine, start_combos, seed=202611)
    assert winner2["candidate_bank_indices"] == winner["candidate_bank_indices"]
    assert winner2["centers"] == winner["centers"]
    assert winner2["objective"] == winner["objective"]
    assert diag2["coordinate_proposals"] == diag["coordinate_proposals"]


def test_allocation_mode_request_validation_and_seed_sharing():
    from eeglayoutlab.workflows.local_radius_compute import search_seed
    base = {"region_count": 2, "radius_mm": 30, "mode": "preset", "mask_codes": ["PL", "FM"]}
    adaptive = validate_request({**base, "allocation_mode": "adaptive"})
    composite = validate_request({**base, "allocation_mode": "adaptive", "objective_mode": "composite"})
    field = validate_request({**base, "objective_mode": "field"})
    assert adaptive["allocation_mode"] == "adaptive"
    assert composite["objective_mode"] == "composite"
    assert field["objective_mode"] == "field"
    assert "allocation_mode" not in validate_request(base)
    assert "objective_mode" not in validate_request(base)
    assert search_seed(adaptive) == search_seed(validate_request(base))
    assert search_seed(composite) == search_seed(validate_request(base))
    assert search_seed(field) == search_seed(validate_request(base))
    for bad in (
        {**base, "allocation_mode": "balanced"},
        {**base, "allocation_mode": None},
        {**base, "allocation_mode": "free"},
        {"region_count": 1, "radius_mm": 30, "mode": "whole_surface", "allocation_mode": "adaptive"},
        {**base, "objective_mode": "min"},
        {**base, "objective_mode": None},
        {**base, "objective_mode": "info_only"},
    ):
        with pytest.raises(ValueError):
            validate_request(bad)


def test_composite_objective_mode_optimizes_field_and_subspace_information():
    domain, engine, idx_grid = _grid_patch_fixture()
    start_combos = ((int(idx_grid[5, 4]), int(idx_grid[20, 4])),)
    win_min, diag_min = searched(
        domain, engine, start_combos, seed=202612, adaptive_allocation=True, objective_mode="min")
    win_comp, diag_comp = searched(
        domain, engine, start_combos, seed=202612, adaptive_allocation=True, objective_mode="composite")
    assert win_min is not None and win_comp is not None
    assert diag_min["objective_mode"] == "min"
    assert diag_comp["objective_mode"] == "composite"
    assert np.isfinite(win_comp["info20"]) and win_comp["info20"] > 0
    assert domain.validate(win_comp, adaptive_allocation=True)["union_connected_component_count"] == 2


@pytest.mark.parametrize(("count", "adaptive"), [(8, False), (12, True)])
def test_field_objective_uses_reconstruction_for_moves_but_reports_amplitude(monkeypatch, count, adaptive):
    domain, engine, idx_grid = _grid_patch_fixture()
    start_combos = ((int(idx_grid[5, 4]), int(idx_grid[20, 4])),)

    def uses_tail_to_rank_candidates(*args, **kwargs):
        pytest.fail("The field objective should not rank candidates by their amplitude or composite score")

    monkeypatch.setattr(engine, "tail_dual_certificate", uses_tail_to_rank_candidates)
    monkeypatch.setattr(engine, "best_pruned_exchange", uses_tail_to_rank_candidates)
    monkeypatch.setattr(engine, "best_pruned_addition", uses_tail_to_rank_candidates)
    winner, diagnostics = searched(domain, engine, start_combos, seed=202612,
                                                total_electrodes=count, adaptive_allocation=adaptive,
                                                objective_mode="field")
    assert diagnostics["objective_mode"] == "field" and not diagnostics["dictionary_margin_proxy"]["enabled"]
    assert diagnostics["pruning"]["candidates"] > 0 and diagnostics["pruning"]["exact_tail_evals"] == 0
    assert winner["objective"] == winner["field20"] >= diagnostics["initial"]["field20"]
    assert winner["field20"] == pytest.approx(engine.evaluate(winner["candidate_bank_indices"], snr_db=(20,),
                                                              count=count)["conditions"][0]["field_retention_unclipped"])
    assert np.isfinite(winner["sensitivity_tail"])
    assert domain.validate(winner, adaptive_allocation=adaptive, total_electrodes=count)["union_connected_component_count"] == 2


def test_adaptive_quota_unlocks_asymmetric_apertures_and_improves_objective():
    from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
    xs, ys = np.meshgrid(np.arange(26) * .005, np.arange(10) * .005, indexing="ij")
    n = xs.size
    vertices = np.column_stack((xs.ravel(), ys.ravel(), np.zeros(n)))
    rows, cols, data = [], [], []
    idx_grid = np.arange(n).reshape(26, 10)
    for ix in range(26):
        for iy in range(10):
            u = idx_grid[ix, iy]
            for dx, dy in ((1, 0), (0, 1)):
                jx, jy = ix + dx, iy + dy
                if jx < 26 and jy < 10:
                    v = idx_grid[jx, jy]
                    rows.extend((u, v))
                    cols.extend((v, u))
                    data.extend((.005, .005))
    graph = csr_matrix((data, (rows, cols)), shape=(n, n))
    # Tiny anterior anchor mask (only 12 vertices, < 32) paired with a wide high-SNR mask.
    tiny_mask = (vertices[:, 0] <= .015) & (vertices[:, 1] <= .012)
    wide_mask = vertices[:, 0] >= .050
    assert 8 <= int(np.count_nonzero(tiny_mask)) < 32
    rng = np.random.default_rng(9042)
    gain = np.where(wide_mask, 2.4, 0.7)
    bank = (rng.normal(size=(n, 20)) * gain[:, None]) @ rng.normal(size=(20, 128)) + .02 * rng.normal(size=(n, 128))
    ref_idx = np.linspace(0, n - 1, 64, dtype=int)
    engine = LayoutSearchMetrics(bank, bank[ref_idx], rng.uniform(.3, 1.4, 128))

    tight_domain = RadiusDomain(
        vertices, graph, np.arange(n), np.ones(n),
        {"tiny": tiny_mask, "wide": wide_mask},
        {"tiny": [int(idx_grid[1, 1])], "wide": [int(idx_grid[18, 5])]},
        ["tiny", "wide"], .045,
    )
    combo = ((int(idx_grid[1, 1]), int(idx_grid[18, 5])),)
    bal_none, bal_diag = searched(tight_domain, engine, combo, seed=42, adaptive_allocation=False)
    assert bal_none is None
    assert bal_diag["attempts"][0]["status"] == "insufficient_bank_candidates"

    adap_win, adap_diag = searched(tight_domain, engine, combo, seed=42, adaptive_allocation=True)
    assert adap_win is not None
    geom = tight_domain.validate(adap_win, adaptive_allocation=True)
    assert sum(geom["actual_region_counts"]) == 64
    assert geom["actual_region_counts"][0] >= 4
    assert geom["actual_region_counts"][1] > 32
    assert adap_diag["allocation_mode"] == "adaptive"

    # Reject floor violations (< 4 in any region) even in adaptive mode.
    violated = {
        **adap_win,
        "region_indices": [0, 0, 0] + [1] * 61,
    }
    with pytest.raises(ValueError, match="Adaptive|Electrode leaves"):
        tight_domain.validate(violated, adaptive_allocation=True)

    # Also verify on a balanced-feasible asymmetric-SNR domain that adaptive quota strictly improves over 32+32.
    asym_masks = {"left": vertices[:, 0] <= .045, "right": vertices[:, 0] >= .055}
    asym_gain = np.where(vertices[:, 0] >= .055, 3.2, 0.35)
    asym_bank = (rng.normal(size=(n, 20)) * asym_gain[:, None]) @ rng.normal(size=(20, 128)) + .02 * rng.normal(size=(n, 128))
    asym_engine = LayoutSearchMetrics(asym_bank, asym_bank[ref_idx], rng.uniform(.3, 1.4, 128))
    asym_domain = RadiusDomain(
        vertices, graph, np.arange(n), np.ones(n), asym_masks,
        {"left": [int(idx_grid[4, 4])], "right": [int(idx_grid[18, 4])]},
        ["left", "right"], .045,
    )
    pair = ((int(idx_grid[4, 4]), int(idx_grid[18, 4])),)
    w_bal, _ = searched(asym_domain, asym_engine, pair, seed=77, adaptive_allocation=False)
    w_adap, d_adap = searched(asym_domain, asym_engine, pair, seed=77, adaptive_allocation=True)
    assert w_bal["geometry"]["actual_region_counts"] == [32, 32]
    assert w_adap["geometry"]["actual_region_counts"][1] > 32
    assert w_adap["geometry"]["actual_region_counts"][0] >= 4
    assert w_adap["objective"] > w_bal["objective"] + 1e-4
    assert d_adap["final_region_counts"] == w_adap["geometry"]["actual_region_counts"]


def test_variable_electrode_count_request_and_bounded_search():
    from eeglayoutlab.workflows.local_radius_compute import search_seed
    base = {"region_count": 2, "radius_mm": 30, "mode": "preset", "mask_codes": ["PL", "FM"]}
    req16 = validate_request({**base, "allocation_mode": "adaptive", "objective_mode": "composite", "electrode_count": 16})
    assert req16["electrode_count"] == 16
    assert search_seed(req16) == search_seed(validate_request(base))
    for bad in (
        {**base, "electrode_count": 64},
        {**base, "electrode_count": None},
        {**base, "electrode_count": 20},
        {**base, "electrode_count": True},
        {"region_count": 6, "radius_mm": 30, "mode": "whole_surface", "electrode_count": 8},
        {"region_count": 4, "radius_mm": 30, "mode": "whole_surface", "allocation_mode": "adaptive", "electrode_count": 12},
    ):
        with pytest.raises(ValueError):
            validate_request(bad)

    domain, engine, idx_grid = _grid_patch_fixture()
    start_combos = ((int(idx_grid[3, 4]), int(idx_grid[22, 4])),)
    win8_bal, diag8_bal = searched(
        domain, engine, start_combos, seed=202615, adaptive_allocation=False,
        objective_mode="composite", total_electrodes=8)
    assert win8_bal is not None
    assert diag8_bal["physical_electrode_count"] == 8
    assert domain.validate(win8_bal, total_electrodes=8)["actual_region_counts"] == [4, 4]

    win16_adap, diag16_adap = searched(
        domain, engine, start_combos, seed=202615, adaptive_allocation=True,
        objective_mode="composite", total_electrodes=16)
    assert win16_adap is not None
    geom16 = domain.validate(win16_adap, adaptive_allocation=True, total_electrodes=16)
    assert sum(geom16["actual_region_counts"]) == 16
    assert all(c >= 4 for c in geom16["actual_region_counts"])
    assert diag16_adap["physical_electrode_count"] == 16


def test_stage1_stage3_nonlocal_margin_proxy_screening_and_reranking():
    from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
    domain, base_engine, idx_grid = _grid_patch_fixture()
    rng = np.random.default_rng(31415)
    src_xyz = rng.uniform(-60.0, 60.0, size=(120, 3))
    bank_raw = base_engine._bank.copy()
    engine = LayoutSearchMetrics(
        bank_raw, bank_raw[np.linspace(0, len(bank_raw) - 1, 64, dtype=int)],
        rng.uniform(0.3, 1.4, 120), dictionary_xyz_mm=src_xyz, dictionary_anchor_count=32,
    )
    combos = (
        (int(idx_grid[3, 4]), int(idx_grid[22, 4])),
        (int(idx_grid[5, 4]), int(idx_grid[20, 4])),
        (int(idx_grid[7, 4]), int(idx_grid[18, 4])),
    )
    win, diag = searched(
        domain, engine, combos, seed=202620, adaptive_allocation=True,
        objective_mode="composite", total_electrodes=24, enable_localization_proxy=True,
    )
    assert win is not None
    proxy_diag = diag["dictionary_margin_proxy"]
    assert proxy_diag["enabled"] is True
    assert proxy_diag["stage1_evaluations"] >= 3
    assert proxy_diag["stage3_evaluations"] >= 1
    assert np.isfinite(proxy_diag["winner_margin20"]) and proxy_diag["winner_margin20"] > 0.0
    assert domain.validate(win, adaptive_allocation=True, total_electrodes=24)["union_connected_component_count"] == 2


def _margin_fixture():
    """The grid fixture with a source dictionary, so a composite search uses the margin proxy; the engine records
    the electrode sets whose margin the search asked for."""
    from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
    domain, base_engine, idx_grid = _grid_patch_fixture()
    rng = np.random.default_rng(31415)
    src_xyz = rng.uniform(-60.0, 60.0, size=(120, 3))
    bank_raw = base_engine._bank.copy()
    engine = LayoutSearchMetrics(
        bank_raw, bank_raw[np.linspace(0, len(bank_raw) - 1, 64, dtype=int)],
        rng.uniform(0.3, 1.4, 120), dictionary_xyz_mm=src_xyz, dictionary_anchor_count=32,
    )
    asked, margin = [], engine.nonlocal_confusion_margin

    def recorded(indices, **options):
        asked.append(tuple(sorted(int(i) for i in indices)))
        return margin(indices, **options)

    engine.nonlocal_confusion_margin = recorded
    combos = (
        (int(idx_grid[3, 4]), int(idx_grid[22, 4])),
        (int(idx_grid[5, 4]), int(idx_grid[20, 4])),
        (int(idx_grid[7, 4]), int(idx_grid[18, 4])),
    )
    return domain, engine, combos, asked, margin


@pytest.mark.parametrize(("count", "adaptive", "seed"), [
    (8, False, 2), (8, True, 1), (16, False, 1), (16, True, 202620), (24, False, 202620), (24, True, 202620)])
def test_a_composite_search_reports_the_margin_and_the_stage_merit_of_the_layout_it_returns(count, adaptive, seed):
    # A snapshot made by an exchange once kept the margin and the merit of the layout before it, so the finalists
    # were ranked, and the winner reported, by the values of an earlier layout.
    from eeglayoutlab.core.metrics.layout_search_metrics import STAGE_MARGIN_WEIGHT
    domain, engine, combos, asked, margin = _margin_fixture()
    win, diag = searched(domain, engine, combos, seed=seed, adaptive_allocation=adaptive,
                         objective_mode="composite", total_electrodes=count)
    assert diag["dictionary_margin_proxy"]["enabled"] is True
    assert any(move["kind"] in ("coordinate_exchange", "cross_region_quota_exchange") for move in diag["trace"])
    assert tuple(sorted(win["candidate_bank_indices"])) in asked
    own = float(margin(win["candidate_bank_indices"], snr_db=20, count=count))
    assert win["margin20"] == own
    assert win["stage_merit"] == float((1.0 - STAGE_MARGIN_WEIGHT) * win["objective"] + STAGE_MARGIN_WEIGHT * own)
    assert diag["dictionary_margin_proxy"]["winner_margin20"] == win["margin20"]
    assert diag["dictionary_margin_proxy"]["winner_stage_merit"] == win["stage_merit"]
    assert len(asked) == (diag["dictionary_margin_proxy"]["stage1_evaluations"]
                          + diag["dictionary_margin_proxy"]["stage3_evaluations"])


@pytest.mark.parametrize("options", [
    {"objective_mode": "min"}, {"objective_mode": "field"},
    {"objective_mode": "composite", "enable_localization_proxy": False},
])
def test_a_search_without_the_margin_proxy_never_asks_for_a_margin_and_keeps_its_snapshot(options):
    # The min and field objectives, and a composite search without the proxy, hold no margin: their snapshots
    # have the members they always had, in the same order.
    domain, engine, combos, asked, _ = _margin_fixture()
    win, diag = searched(domain, engine, combos, seed=202620, adaptive_allocation=True, total_electrodes=16, **options)
    assert asked == []
    assert list(win) == ["candidate_bank_indices", "region_indices", "centers", "geometry", "field20", "info20",
                         "sensitivity_tail", "min_field_sensitivity", "objective"]
    assert diag["dictionary_margin_proxy"] == {"enabled": False, "stage1_evaluations": 0, "stage3_evaluations": 0,
                                               "elapsed_seconds": 0.0, "winner_margin20": None,
                                               "winner_stage_merit": None}


@pytest.mark.skipif(os.environ.get("LOCAL_RADIUS_REAL_BANK") != "1", reason="opt-in frozen Ernie geometry regression")
def test_real_bank_posterior25_has_same_constraint_32_plus32_solution():
    from eeglayoutlab.core.search.area_budget_study import _initial_layout
    from eeglayoutlab.core.geometry.packing_pilot import build_surface_edge_graph
    from eeglayoutlab.core.geometry.surface import vertex_area_weights
    root = Path(__file__).resolve().parents[1]
    pointer = json.loads((root / "results/v2/current_multiregion_bank.json").read_text())
    with np.load(root / pointer["candidates"], allow_pickle=False) as data:
        vertices, faces = data["surface_vertices_m"], data["surface_triangles"]
        bank_ids = data["candidate_vertex_indices"]
        masks = {str(name): data["surface_roi_masks"][:, i] for i, name in enumerate(data["roi_names"])}
        centers = {k.removeprefix("centers_"): data[k] for k in data.files if k.startswith("centers_")}
    rois = request_rois({"region_count": 2, "mode": "preset", "mask_codes": ["PL", "PR"]})
    domain = RadiusDomain(vertices, build_surface_edge_graph(vertices, faces).adjacency, bank_ids,
        vertex_area_weights(vertices, faces) * 10000, masks, centers, rois, .025)
    combinations, selection = select_radius_center_combinations(vertices, centers, rois, 1)
    assert selection["finite_center_tuples_exhausted"]
    assert len(combinations) == 64
    pair = (20832, 28892)
    assert pair in combinations
    snapshot, counts = _initial_layout(domain, pair, domain.patches(pair), np.arange(len(bank_ids)),
        .004, 0, np.random.default_rng(2026))
    assert snapshot is not None
    assert counts == [32, 32]
    geometry = domain.validate(snapshot)
    assert geometry["requested_radius_mm"] == 25
    assert max(geometry["maximum_electrode_graph_distances_mm"]) <= 25
    assert geometry["minimum_chord_distance_mm"] >= 4
    assert geometry["union_connected_component_count"] == 2
    assert not geometry["radius_limited_by_separation"]
    assert geometry["region_roi_ids"] == list(rois)


# --- Batch 3: the work budget, the run's time limit and the spacing filter's neighbour lists ----------------------

def _untimed(diagnostics):
    out = json.loads(json.dumps(diagnostics, default=float))
    out["dictionary_margin_proxy"].pop("elapsed_seconds", None)
    return out


def _grid_search(**options):
    domain, engine, idx_grid = _grid_patch_fixture()
    return searched(domain, engine, ((int(idx_grid[3, 4]), int(idx_grid[22, 4])),), seed=202611, **options)


def test_the_work_units_are_the_three_counters_with_their_weights():
    from eeglayoutlab.core.search.local_radius import SEARCH_BUDGET
    _, diagnostics = _grid_search()
    stop, pruning = diagnostics["search_stop"], diagnostics["pruning"]
    assert list(diagnostics)[-1] == "search_stop"
    assert stop == {"work_units": pruning["candidates"] + 30 * pruning["exact_tail_evals"]
                    + 800 * diagnostics["scored_layouts"], "work_budget_units": None,
                    "budget_reached": False, "deadline_reached": False}
    assert SEARCH_BUDGET["work_budget_units"] == 12_000_000 and "soft_deadline_seconds" not in SEARCH_BUDGET
    assert SEARCH_BUDGET["work_unit_weights"] == {"exchange_candidate": 1, "exact_tail_evaluation": 30, "scored_layout": 800}


def test_a_budget_the_search_never_reaches_changes_nothing():
    free_winner, free = _grid_search()
    winner, bounded = _grid_search(work_budget=free["search_stop"]["work_units"] + 1)
    assert winner == free_winner
    assert bounded["search_stop"] == {**free["search_stop"], "work_budget_units": free["search_stop"]["work_units"] + 1}
    assert {**_untimed(bounded), "search_stop": None} == {**_untimed(free), "search_stop": None}


def test_a_reached_budget_stops_the_search_at_the_same_point_every_time():
    _, free = _grid_search()
    budget = free["search_stop"]["work_units"] // 3
    first_winner, first = _grid_search(work_budget=budget)
    second_winner, second = _grid_search(work_budget=budget)
    stop = first["search_stop"]
    assert stop["budget_reached"] is True and stop["deadline_reached"] is False
    assert budget <= stop["work_units"] < free["search_stop"]["work_units"]
    assert first_winner == second_winner and _untimed(first) == _untimed(second)
    assert first["scored_layouts"] < free["scored_layouts"]
    # The budget is tested first: a passed deadline is not read once the budget is reached.
    _, both = _grid_search(work_budget=1, deadline_monotonic=time.perf_counter() - 1)
    assert both["search_stop"]["budget_reached"] is True and both["search_stop"]["deadline_reached"] is False


def test_the_wall_clock_only_flags_a_search_it_stops():
    winner, diagnostics = _grid_search(deadline_monotonic=time.perf_counter() - 1)
    stop = diagnostics["search_stop"]
    assert winner is not None and stop["deadline_reached"] is True and stop["budget_reached"] is False
    assert stop["work_budget_units"] is None


def test_a_search_without_a_start_reports_its_stop():
    vertices, graph = chain(8)
    domain = RadiusDomain(vertices, graph, np.arange(8), np.ones(8), {"a": np.ones(8, bool)}, {"a": [0]}, ["a"], .02)
    _, diagnostics = searched(domain, None, ((0,),), 1, work_budget=5)
    assert list(diagnostics)[-1] == "search_stop"
    assert diagnostics["search_stop"] == {"work_units": 0, "work_budget_units": 5, "budget_reached": False,
                                          "deadline_reached": False}


@pytest.mark.parametrize("value, expected", [(None, 135), (30, 30), (900, 900), (135.0, 135), (60, 60), (60.0, 60)])
def test_the_time_limit_takes_whole_seconds_from_30_to_900(value, expected):
    from eeglayoutlab.workflows.local_radius_compute import check_time_limit, split_time_limit
    limit = check_time_limit(value)
    assert limit == expected and type(limit) is int
    raw = {"region_count": 2, "radius_mm": 35, "mode": "low_hair"}
    assert split_time_limit({**raw, "time_limit_seconds": value}) == (raw, expected)
    assert split_time_limit(raw) == (raw, 135)
    assert split_time_limit([1]) == ([1], 135)


@pytest.mark.parametrize("value", [29, 901, 12.5, True, False, "60", [60], float("inf"), float("nan"), -60, 10 ** 400])
def test_the_time_limit_refuses_anything_else(value):
    from eeglayoutlab.workflows.local_radius_compute import check_time_limit, split_time_limit
    for call in (lambda: check_time_limit(value), lambda: split_time_limit({"time_limit_seconds": value})):
        with pytest.raises(ValueError, match="time_limit_seconds must be an integer from 30 to 900"):
            call()


def test_the_time_limit_constants_match_the_service():
    from eeglayoutlab.workflows import local_radius_compute as lrc
    assert (lrc.TIME_LIMIT_SECONDS, lrc.TIME_LIMIT_RANGE_SECONDS) == (135, (30, 900))
    service = Path(__file__).resolve().parents[1] / "src/eeglayoutlab/schemas/radius_search.py"
    if "TIME_LIMIT_RANGE_SECONDS" not in service.read_text():
        pytest.skip("the service side of the time limit is not in this tree")
    from eeglayoutlab.schemas import radius_search
    assert (radius_search.TIME_LIMIT_SECONDS, tuple(radius_search.TIME_LIMIT_RANGE_SECONDS)) == (
        lrc.TIME_LIMIT_SECONDS, lrc.TIME_LIMIT_RANGE_SECONDS)


def _brute_force_filter(xyz, pool, occupied, spacing_m):
    from eeglayoutlab.core.geometry.radius_domain import _eligible_pool_by_spacing
    return _eligible_pool_by_spacing(xyz, pool, occupied, spacing_m)


@pytest.mark.parametrize("spacing_mm", [4, 6, 8, 10])
def test_the_neighbour_lists_keep_exactly_the_rows_of_the_full_distance_test(spacing_mm):
    from eeglayoutlab.core.geometry.radius_domain import _eligible_pool_by_spacing, spacing_neighbours
    s = spacing_mm / 1000
    rng = np.random.default_rng(spacing_mm)
    xyz = rng.uniform(0, .06, size=(400, 3))
    # Pairs at exactly s and within a hair of it, either side of the 1e-12 tolerance.
    for k, offset in enumerate((0., 1e-13, -1e-13, 1e-9, -1e-9, -2e-12, 2e-12)):
        xyz[300 + k] = xyz[k] + [s + offset, 0., 0.]
    neighbours = spacing_neighbours(xyz, s)
    for trial in range(40):
        pool = rng.integers(0, len(xyz), size=rng.integers(0, 120))
        if trial % 4 == 0:
            pool = np.concatenate([pool, pool[:10]])  # duplicates keep their order and multiplicity
        occupied = rng.choice(len(xyz), size=rng.integers(0, 12), replace=False)
        if trial % 5 == 0 and len(pool):
            occupied = np.concatenate([occupied, pool[:3]])  # occupied rows inside the pool
        if trial % 7 == 0:
            occupied = np.arange(7)
        expected = _brute_force_filter(xyz, pool, occupied, s)
        got = _eligible_pool_by_spacing(xyz, pool, occupied, s, neighbours)
        assert got.dtype == expected.dtype and np.array_equal(got, expected)
    for pool, occupied in (([], [1, 2]), ([1, 2, 3], []), ([], []), (np.arange(300, 307), np.arange(7))):
        expected = _brute_force_filter(xyz, pool, occupied, s)
        got = _eligible_pool_by_spacing(xyz, pool, occupied, s, neighbours)
        assert got.dtype == expected.dtype and np.array_equal(got, expected)


def test_the_search_with_neighbour_lists_equals_the_full_distance_test(monkeypatch):
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    winner, diagnostics = _grid_search(adaptive_allocation=True, objective_mode="composite")
    real = lrc._eligible_pool_by_spacing
    calls = []

    def brute(xyz, pool, occupied, spacing_m=.004, neighbours=None):
        calls.append(neighbours is not None)
        return real(xyz, pool, occupied, spacing_m)
    monkeypatch.setattr(lrc, "_eligible_pool_by_spacing", brute)
    brute_winner, brute_diagnostics = _grid_search(adaptive_allocation=True, objective_mode="composite")
    assert calls and all(calls)  # every call site passes the search's lists
    assert brute_winner == winner and _untimed(brute_diagnostics) == _untimed(diagnostics)


def _radius_worker(monkeypatch, root):
    """The radius worker (``eeglayoutlab.workers.run_local_radius_compute``) loaded afresh, with ``root`` as its ROOT;
    its thread settings are undone."""
    import importlib.util
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
                 "NUMEXPR_NUM_THREADS"):
        monkeypatch.setenv(name, os.environ.get(name, "")) if name in os.environ else monkeypatch.delenv(name, raising=False)
    spec = importlib.util.spec_from_file_location("run_local_radius_compute",
                                                  Path(__file__).resolve().parents[1] / "src/eeglayoutlab/workers/run_local_radius_compute.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = Path(root)
    return module


class _RecordingComputer:
    """Stands in for LocalRadiusComputer in the worker: records each request and limit it is given."""
    calls = []

    def __init__(self, root, progress):
        pass

    def compute(self, request, progress, *, time_limit_seconds=None):
        self.calls.append((request, time_limit_seconds))
        return {"status": "completed", "request": request,
                "diagnostics": {"search_stop": {"time_limit_seconds": time_limit_seconds}}}


def _lines(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]


def test_the_radius_worker_takes_the_time_limit_off_the_request(monkeypatch, capsys, tmp_path):
    import io
    module = _radius_worker(monkeypatch, tmp_path)
    monkeypatch.setattr(module, "LocalRadiusComputer", _RecordingComputer)
    request = {"region_count": 2, "radius_mm": 35, "mode": "low_hair"}
    for raw, limit in (({**request, "time_limit_seconds": 300}, 300), (request, 135), ({**request, "time_limit_seconds": None}, 135)):
        _RecordingComputer.calls = []
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(raw)))
        assert module.main() == 0
        result = _lines(capsys)[-1]["result"]
        assert _RecordingComputer.calls == [(validate_request(request), limit)]
        assert result["request"] == validate_request(request) and "time_limit_seconds" not in result["request"]
    for bad in (29, 12.5, "60", True):
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({**request, "time_limit_seconds": bad})))
        assert module.main() == 2
        assert _lines(capsys) == [{"type": "error", "code": "invalid_request",
                                   "message": "time_limit_seconds must be an integer from 30 to 900"}]


def test_the_serving_radius_worker_takes_the_time_limit_per_line(monkeypatch, capsys, tmp_path):
    import io
    module = _radius_worker(monkeypatch, tmp_path)
    monkeypatch.setattr(module, "LocalRadiusComputer", _RecordingComputer)
    _RecordingComputer.calls = []
    request = {"region_count": 2, "radius_mm": 35, "mode": "low_hair"}
    lines = [{**request, "time_limit_seconds": 60}, request, {**request, "time_limit_seconds": 901}]
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(json.dumps(line) + "\n" for line in lines)))
    assert module.serve() == 2
    out = _lines(capsys)
    assert _RecordingComputer.calls == [(validate_request(request), 60), (validate_request(request), 135)]
    assert [line["type"] for line in out if line["type"] != "progress"] == ["ready", "result", "ready", "result", "ready",
                                                                            "error"]
    assert out[-1] == {"type": "error", "code": "invalid_request",
                       "message": "time_limit_seconds must be an integer from 30 to 900"}


# --- 0.3.0: the exact-construction fallback, under the run's own work budget and deadline ---------------------------

class _FallbackClock:
    """``time`` for the search module: ``perf_counter()`` is 0 until it is read from a frame named ``trigger`` for the
    ``after``-th time plus one, and far past any deadline from then on (``fired``). The search's deadline is 1.0."""

    def __init__(self, trigger, after=0):
        self.trigger, self.after, self.seen, self.fired = trigger, after, 0, False

    def perf_counter(self):
        if not self.fired:
            frame = sys._getframe(1)
            for _ in range(4):
                if frame is None:
                    break
                if frame.f_code.co_name == self.trigger:
                    self.seen += 1
                    self.fired = self.seen > self.after
                    break
                frame = frame.f_back
        return 1e9 if self.fired else 0.0


def _no_bounded_construction(monkeypatch):
    """The bounded construction builds nothing, so every search below reaches the fallback."""
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    monkeypatch.setattr(lrc, "_initial_layout", lambda *args, **options: (None, [0, 0]))
    monkeypatch.setattr(lrc, "_pack_region_with_backtrack", lambda *args, **options: None)
    return lrc


def _fallback_search(monkeypatch, clock=None, **options):
    lrc = _no_bounded_construction(monkeypatch)
    if clock is not None:
        monkeypatch.setattr(lrc, "time", clock)
        options.setdefault("deadline_monotonic", 1.0)
    domain, engine, idx_grid = _grid_patch_fixture()
    return lrc, domain, searched(domain, engine, ((int(idx_grid[3, 4]), int(idx_grid[22, 4])),),
                                              seed=202611, **options)


def _fallback_attempts(diagnostics):
    return [a for a in diagnostics["attempts"] if a.get("trial") == "exact_fallback"]


def test_the_fallback_builds_a_layout_the_validator_accepts_and_the_optimizer_starts_from(monkeypatch):
    _, domain, (winner, diagnostics) = _fallback_search(monkeypatch)
    assert winner is not None and domain.validate(winner)["valid"]
    [attempt] = _fallback_attempts(diagnostics)
    assert attempt["outcome"] == "found" and attempt["status"] == "complete" and 0 < attempt["nodes"] < 5_000_000
    summary = diagnostics["exact_fallback"]
    assert summary["result"] == "layouts_found" and summary["layouts_found"] == 1 and summary["stopped_by"] is None
    assert summary["rejected_by_validator"] == 0 and not summary["infeasibility_certified"]
    assert diagnostics["search_stop"]["deadline_reached"] is False and list(diagnostics)[-1] == "search_stop"
    assert all(a["status"] == "no_complete_layout_under_bounded_construction"
               for a in diagnostics["attempts"] if a.get("trial") != "exact_fallback")


def test_a_deadline_passed_before_the_fallback_starts_stops_it_there(monkeypatch):
    calls = []
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    real = lrc._exact_construction
    monkeypatch.setattr(lrc, "_exact_construction", lambda *args, **options: calls.append(1) or real(*args, **options))
    _, _, (winner, diagnostics) = _fallback_search(monkeypatch, _FallbackClock("search_exhausted"))
    assert winner is None and calls == [] and _fallback_attempts(diagnostics) == []
    summary = diagnostics["exact_fallback"]
    assert summary["stopped_by"] == "time_limit" and summary["result"] == "not_found"
    assert summary["nodes"] == 0 and not summary["infeasibility_certified"] and not diagnostics["infeasibility_certified"]
    assert diagnostics["search_stop"]["deadline_reached"] is True and diagnostics["search_stop"]["budget_reached"] is False


def test_a_deadline_during_the_spacing_table_stops_it_between_row_blocks(monkeypatch):
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    monkeypatch.setattr(lrc, "EXACT_CONSTRUCTION_BLOCK_ROWS", 4)
    tables = []
    real = lrc._spacing_compatibility
    monkeypatch.setattr(lrc, "_spacing_compatibility",
                        lambda *args, **options: tables.append(real(*args, **options)) or tables[-1])
    clock = _FallbackClock("_spacing_compatibility", after=2)
    _, _, (winner, diagnostics) = _fallback_search(monkeypatch, clock)
    assert winner is None and tables == [None] and clock.seen == 3  # the third block's check stopped it
    [attempt] = _fallback_attempts(diagnostics)
    assert attempt["outcome"] == "stopped" and attempt["nodes"] == 0
    assert diagnostics["exact_fallback"]["stopped_by"] == "time_limit"
    assert diagnostics["search_stop"]["deadline_reached"] is True and not diagnostics["infeasibility_certified"]


def test_a_deadline_during_the_depth_first_search_stops_it_within_a_check_interval(monkeypatch):
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    monkeypatch.setattr(lrc, "EXACT_CONSTRUCTION_CHECK_NODES", 8)
    clock = _FallbackClock("place", after=1)
    _, _, (winner, diagnostics) = _fallback_search(monkeypatch, clock)
    assert winner is None and clock.seen == 2
    [attempt] = _fallback_attempts(diagnostics)
    assert attempt["outcome"] == "stopped" and attempt["nodes"] == 16  # the second check, at node 16
    assert diagnostics["exact_fallback"]["stopped_by"] == "time_limit"
    assert diagnostics["search_stop"]["deadline_reached"] is True and not diagnostics["infeasibility_certified"]


def test_the_node_budget_stops_the_fallback_at_the_same_point_without_a_deadline(monkeypatch):
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    monkeypatch.setitem(lrc.SEARCH_BUDGET, "exact_construction_nodes", 10)
    runs = [_fallback_search(monkeypatch)[2] for _ in range(2)]
    for winner, diagnostics in runs:
        assert winner is None
        [attempt] = _fallback_attempts(diagnostics)
        assert attempt["outcome"] == "node_budget" and attempt["nodes"] == 10
        summary = diagnostics["exact_fallback"]
        assert summary["stopped_by"] == "node_budget" and summary["result"] == "not_found"
        assert not summary["infeasibility_certified"] and not diagnostics["infeasibility_certified"]
        # Deterministic: not cut by the clock, so its record may be stored and read again.
        assert diagnostics["search_stop"]["deadline_reached"] is False
    assert _untimed({**runs[0][1], "dictionary_margin_proxy": {}}) == _untimed({**runs[1][1], "dictionary_margin_proxy": {}})


def test_a_layout_the_production_validator_refuses_never_starts_the_optimizer(monkeypatch):
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    real = lrc._exact_construction

    def misplaced(*args, **options):
        found, nodes, outcome = real(*args, **options)
        ids, labels = found
        return (ids, [1 - label for label in labels]), nodes, outcome  # each point in the other region
    monkeypatch.setattr(lrc, "_exact_construction", misplaced)
    _, _, (winner, diagnostics) = _fallback_search(monkeypatch)
    assert winner is None and diagnostics["scored_layouts"] == 0
    [attempt] = _fallback_attempts(diagnostics)
    assert attempt["status"] == "rejected_by_production_validator" and attempt["outcome"] == "rejected"
    assert attempt["validator_error"] == "Electrode leaves its ROI-connected radius disk"
    summary = diagnostics["exact_fallback"]
    assert summary["rejected_by_validator"] == 1 and summary["result"] == "not_found"
    assert not summary["infeasibility_certified"]


def test_the_spacing_table_in_blocks_equals_the_whole_distance_matrix():
    from eeglayoutlab.core.search.local_radius import _spacing_compatibility
    rng = np.random.default_rng(5)
    for n, spacing in ((1, .01), (255, .008), (256, .01), (257, .012), (900, .01)):
        points = rng.uniform(0, .08, size=(n, 3))
        if n > 10:
            points[5] = points[4] + [spacing, 0, 0]  # a pair at exactly the spacing
            points[7] = points[6] + [spacing - 1e-13, 0, 0]
        whole = np.linalg.norm(points[:, None] - points[None], axis=2) + 1e-12 >= spacing
        np.fill_diagonal(whole, False)
        assert np.array_equal(_spacing_compatibility(points, spacing), whole)
    assert _spacing_compatibility(rng.uniform(size=(300, 3)), .01, lambda: True) is None


def _chain_domain(n, masks, centers, rois, radius_m):
    vertices, graph = chain(n)
    return RadiusDomain(vertices, graph, np.arange(n), np.ones(n), masks, centers, rois, radius_m)


def test_a_fallback_that_proves_every_centre_tuple_empty_certifies_only_an_exhaustive_set(monkeypatch):
    _no_bounded_construction(monkeypatch)
    # Eight collinear points 5 mm apart in one region: no eight of them are 12 mm apart.
    domain = _chain_domain(8, {"a": np.ones(8, bool)}, {"a": [0, 3]}, ["a"], .05)
    for exhaustive in (True, False):
        winner, diagnostics = searched(domain, None, ((0,), (3,)), 1, total_electrodes=8, spacing_m=.012,
                                                    center_tuples_exhaustive=exhaustive)
        assert winner is None
        summary = diagnostics["exact_fallback"]
        assert [a["outcome"] for a in _fallback_attempts(diagnostics)] == ["exhausted", "exhausted"]
        assert summary["proven_empty"] == 2 and summary["stopped_by"] is None and summary["orderings_covered"]
        assert summary["infeasibility_certified"] is exhaustive and diagnostics["infeasibility_certified"] is exhaustive
        assert summary["result"] == ("proven_infeasible" if exhaustive else "not_found")


@pytest.mark.parametrize("adaptive,force_exact", [(False, False), (True, False), (False, True)])
def test_shared_search_starts_and_keeps_head_specific_spacing(adaptive, force_exact, monkeypatch):
    from scipy.spatial.distance import pdist
    from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
    from eeglayoutlab.workflows.shared_radius_search import MaximinFieldEngine

    domain, first_engine, points = _grid_patch_fixture()
    xyz = domain.vertices[domain.bank_ids]
    head = xyz * [0.80, 0.80, 1.0]
    other_head = xyz * [1.0, 0.73, 1.0]
    spacing = .00425  # grid neighbors satisfy the template but fail on one or more heads
    domain.joint_spacing = JointSpacing([xyz, head, other_head], spacing)
    rng = np.random.default_rng(6601)
    other_fields = rng.normal(size=(len(xyz), 28))
    second_engine = LayoutSearchMetrics(other_fields, other_fields[::4][:64], np.ones(28))
    engine = MaximinFieldEngine([first_engine, second_engine])
    if force_exact:
        _no_bounded_construction(monkeypatch)

    winner, diagnostics = searched(
        domain, engine, ((int(points[3, 4]), int(points[22, 4])),), seed=421, objective_mode="field",
        adaptive_allocation=adaptive, total_electrodes=12, spacing_m=spacing, work_budget=20_000)
    assert ("exact_fallback" in diagnostics) is force_exact
    for layout in (diagnostics["initial"], winner):
        selected = layout["candidate_bank_indices"]
        for positions in (xyz, head, other_head):
            assert pdist(positions[selected]).min() >= spacing
        direct = [model.make_state(selected, count=12).field_relative for model in (first_engine, second_engine)]
        # The search's state and this one hold the same electrodes in another order: equal to rounding, and bit for
        # bit only under some BLAS builds (OpenBLAS yes, Accelerate one unit in the last place apart).
        assert layout["objective"] == pytest.approx(min(direct), rel=1e-12, abs=0)


def test_shared_exact_fallback_cannot_certify_pairs_on_the_template_alone(monkeypatch):
    _no_bounded_construction(monkeypatch)
    domain = _chain_domain(8, {"a": np.ones(8, bool)}, {"a": [0]}, ["a"], .05)
    xyz = domain.vertices
    domain.joint_spacing = JointSpacing([xyz, xyz * .8], .00425)
    assert len(domain.joint_spacing.eligible(np.arange(8), [0])) == 6
    winner, diagnostics = searched(
        domain, None, ((0,),), 1, total_electrodes=8, spacing_m=.00425, center_tuples_exhaustive=True)
    assert winner is None and diagnostics["infeasibility_certified"]
    assert diagnostics["exact_fallback"]["proven_empty"] == 1


def test_identical_rois_with_unequal_quotas_are_never_certified(monkeypatch):
    _no_bounded_construction(monkeypatch)
    # Three regions of one ROI and four points: quotas 2, 1, 1, so the ascending centre tuple is not every ordering.
    n = 30
    domain = _chain_domain(n, {"a": np.ones(n, bool)}, {"a": [0, 10, 20]}, ["a", "a", "a"], .01)
    winner, diagnostics = searched(domain, None, ((0, 10, 20),), 1, total_electrodes=4, spacing_m=.04,
                                                center_tuples_exhaustive=True)
    assert winner is None
    summary = diagnostics["exact_fallback"]
    assert summary["orderings_covered"] is False and summary["stopped_by"] is None
    assert not summary["infeasibility_certified"] and summary["result"] == "not_found"


# --- 10: the fallback reads the stop once more after its last block, its last stretch and before its verdict --------

class _BoundaryClock:
    """``time`` for the search module at a 30 s deadline: ``perf_counter()`` reads 29.999 until ``cross()``, 30.001
    after. With ``at``, the depth-first search's stop check at that node count is the last to read 29.999: the rest of
    the search runs past the deadline without another check."""

    def __init__(self, at=None):
        self.now, self.at = 29.999, at

    def cross(self):
        self.now = 30.001

    def perf_counter(self):
        now = self.now
        if self.at is not None and now < 30:
            frame = sys._getframe(1)
            while frame is not None and frame.f_code.co_name != "place":
                frame = frame.f_back
            if frame is not None and frame.f_locals.get("nodes") == self.at:
                self.cross()
        return now


def _chain_proof(monkeypatch, clock=None, n=20, spacing_m=.015):
    """``n`` collinear points 5 mm apart, one region, eight electrodes ``spacing_m`` apart: none fit. The fallback
    proves it in one depth-first search: for 20 points and 15 mm, 610 nodes (two stop checks, at 256 and 512, then a
    last stretch of 98 nodes); for 8 points and 12 mm, 2 nodes (no check at all)."""
    lrc = _no_bounded_construction(monkeypatch)
    if clock is not None:
        monkeypatch.setattr(lrc, "time", clock)
    domain = _chain_domain(n, {"a": np.ones(n, bool)}, {"a": [0]}, ["a"], .5)
    return searched(domain, None, ((0,),), 1, total_electrodes=8, spacing_m=spacing_m,
                                 deadline_monotonic=30.0 if clock is not None else None, center_tuples_exhaustive=True)


def _cut_without_proof(diagnostics, outcome, nodes):
    [attempt] = _fallback_attempts(diagnostics)
    assert (attempt["outcome"], attempt["nodes"]) == (outcome, nodes)
    summary = diagnostics["exact_fallback"]
    assert summary["stopped_by"] == "time_limit" and summary["result"] == "not_found" and summary["proven_empty"] == 0
    assert not summary["infeasibility_certified"] and not diagnostics["infeasibility_certified"]
    assert diagnostics["search_stop"]["deadline_reached"] is True


@pytest.mark.parametrize("n, spacing_m, nodes", [(20, .015, 610), (8, .012, 2)])
def test_the_chain_proof_without_a_deadline_is_certified(monkeypatch, n, spacing_m, nodes):
    winner, diagnostics = _chain_proof(monkeypatch, n=n, spacing_m=spacing_m)
    [attempt] = _fallback_attempts(diagnostics)
    assert winner is None and (attempt["outcome"], attempt["nodes"]) == ("exhausted", nodes)
    assert diagnostics["infeasibility_certified"] and diagnostics["search_stop"]["deadline_reached"] is False
    # 29.999 s throughout: the same proof.
    clock = _BoundaryClock()
    timed = _chain_proof(monkeypatch, clock, n, spacing_m)[1]
    assert _untimed({**timed, "dictionary_margin_proxy": {}}) == _untimed({**diagnostics, "dictionary_margin_proxy": {}})
    assert clock.now == 29.999


@pytest.mark.parametrize("n, spacing_m", [(20, .015), (8, .012)])
def test_a_deadline_passed_in_the_last_spacing_block_starts_no_search_and_proves_nothing(monkeypatch, n, spacing_m):
    clock = _BoundaryClock()
    real = np.linalg.norm

    def norm(*args, **options):
        value = real(*args, **options)
        caller = sys._getframe(1)
        if caller.f_code.co_name == "_spacing_compatibility" and caller.f_locals["high"] == len(caller.f_locals["points"]):
            clock.cross()  # the last block's rows take the clock from 29.999 s to 30.001 s
        return value
    monkeypatch.setattr(np.linalg, "norm", norm)
    winner, diagnostics = _chain_proof(monkeypatch, clock, n, spacing_m)
    assert winner is None and clock.now == 30.001
    _cut_without_proof(diagnostics, "stopped", 0)


def test_a_deadline_passed_in_the_last_short_stretch_of_the_search_proves_nothing(monkeypatch):
    clock = _BoundaryClock(at=512)  # the check at node 512 reads 29.999 s; the last 98 nodes take it past 30 s
    winner, diagnostics = _chain_proof(monkeypatch, clock)
    assert winner is None and clock.now == 30.001
    _cut_without_proof(diagnostics, "stopped", 610)


def test_a_layout_found_as_the_deadline_passes_stays_a_cut_result(monkeypatch):
    import eeglayoutlab.core.search.local_radius as lrc  # the module that runs the search
    clock = _BoundaryClock()
    real = lrc._exact_construction

    def construction(*args, **options):
        found = real(*args, **options)
        clock.cross()  # the search's last stretch, which built the layout, ends past the deadline
        return found
    monkeypatch.setattr(lrc, "_exact_construction", construction)
    _, domain, (winner, diagnostics) = _fallback_search(monkeypatch, clock, deadline_monotonic=30.0)
    [attempt] = _fallback_attempts(diagnostics)
    assert attempt["outcome"] == "found" and winner is not None and domain.validate(winner)["valid"]
    summary = diagnostics["exact_fallback"]
    assert summary["layouts_found"] == 1 and summary["stopped_by"] == "time_limit"
    assert summary["result"] == "layouts_found" and not diagnostics["infeasibility_certified"]
    assert diagnostics["search_stop"]["deadline_reached"] is True
