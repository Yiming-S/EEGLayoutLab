"""The minimum electrode spacing in the science code (plan 0005 slice 9, decision K8), on synthetic data.

- The radius worker's request takes ``min_spacing_mm`` from 0.01 to 12 with up to two decimals. The service omits
  explicit default values before calling the worker, and the search seed does not depend on spacing.
- The search at 8, 10 and 12 mm places every pair of electrodes at least the spacing apart and gives the same layout
  and diagnostics when run again; at 4 mm its operations are the literal ones (``.004``, ``.004 ** 2``, ``.0085``,
  ``.020``) or floats equal to them.
- The coordinate evaluation refuses points closer than the request's spacing, its offset trials below it are
  ``geometry_rejected``, the electrode editor keeps the parent's spacing, and the cross-head screen takes 0.75 of it
  (3 mm at 4 mm); every 4 mm message keeps its words.
- Capacity bounds (``eeglayoutlab.workflows.radius_capacity``): the greedy packing, the clique cover and the dual bound
  against exhaustive maximum packings of small point sets, the monotone closures and the stored table's pinned cells.
"""
from __future__ import annotations

from itertools import combinations
import inspect
import json
from pathlib import Path
import sys
import types

import numpy as np
import pytest
from scipy.spatial.distance import pdist

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.core.geometry.radius_domain import RadiusDomain  # noqa: E402
from eeglayoutlab.core.search.local_radius import bounded_radius_search, select_radius_center_combinations  # noqa: E402
from eeglayoutlab.workflows.local_radius_compute import search_seed, validate_request  # noqa: E402
from eeglayoutlab.workflows import design_evaluation as de  # noqa: E402
from eeglayoutlab.forward import layout_fields  # noqa: E402
from eeglayoutlab.workflows import electrode_editor as ee  # noqa: E402
from eeglayoutlab.forward import head_package as hp  # noqa: E402
from eeglayoutlab.workflows import radius_capacity as rc  # noqa: E402

from test_design_evaluation_k import bank, dense, evaluate, request, spread_rows  # noqa: E402,F401 - fixtures
from test_head_package import package, publish  # noqa: E402,F401 - fixtures
from test_local_radius_compute import _grid_patch_fixture  # noqa: E402

# --- The radius worker's request ------------------------------------------------------------------------------------

def test_the_worker_request_keeps_decimal_spacing_and_shares_the_seed():
    base = {"region_count": 2, "radius_mm": 30, "mode": "preset", "mask_codes": ["PL", "FM"]}
    plain = validate_request(base)
    assert plain == base and "min_spacing_mm" not in plain
    for spacing in (0.01, 3.85, 4.25, 6, 8, 10.0, 11.99, 12):
        spaced = validate_request({**base, "electrode_count": 16, "allocation_mode": "adaptive", "min_spacing_mm": spacing})
        assert list(spaced)[-1] == "min_spacing_mm" and spaced["min_spacing_mm"] == spacing
        assert search_seed(spaced) == search_seed(plain)
    for bad in (4, None, 12.01, 0, -10, True, 0.001, 4.251, "10", [10], float("nan"), float("inf")):
        with pytest.raises(ValueError, match="min_spacing_mm must be 0.01–12 mm"):
            validate_request({**base, "min_spacing_mm": bad})


# --- The search -----------------------------------------------------------------------------------------------------

def _search(spacing_m=None, *, total, adaptive):
    domain, engine, idx = _grid_patch_fixture()
    start = ((int(idx[3, 4]), int(idx[22, 4])),)
    extra = {} if spacing_m is None else {"spacing_m": spacing_m}
    outcome = bounded_radius_search(domain, engine, start, seed=202615, adaptive_allocation=adaptive,
                                    objective_mode="composite", total_electrodes=total, **extra)
    return domain, outcome.winner, outcome.diagnostics


def _text(value):
    return json.dumps(value, sort_keys=True, default=lambda o: o.tolist() if hasattr(o, "tolist") else repr(o))


@pytest.mark.parametrize("spacing_m, total, adaptive", [(.010, 8, False), (.008, 16, True), (.012, 8, True)])
def test_the_search_keeps_a_wider_spacing_between_every_pair_and_is_deterministic(spacing_m, total, adaptive):
    """The fixture's lattice pitch is 5 mm, so the 4 mm search places electrodes 5 mm apart."""
    domain, winner, diagnostics = _search(spacing_m, total=total, adaptive=adaptive)
    assert winner is not None and diagnostics["physical_electrode_count"] == total
    geometry = domain.validate(winner, spacing_m=spacing_m, adaptive_allocation=adaptive, total_electrodes=total)
    xyz = domain.vertices[domain.bank_ids[np.asarray(winner["candidate_bank_indices"])]]
    assert pdist(xyz).min() + 1e-12 >= spacing_m
    assert geometry["minimum_chord_distance_mm"] == pytest.approx(pdist(xyz).min() * 1000, rel=1e-12)
    _, again, again_diagnostics = _search(spacing_m, total=total, adaptive=adaptive)
    assert _text(again) == _text(winner) and _text(again_diagnostics) == _text(diagnostics)
    # The default search is not held to the wider spacing: its layout is refused there.
    _, narrow, _ = _search(total=total, adaptive=adaptive)
    narrow_xyz = domain.vertices[domain.bank_ids[np.asarray(narrow["candidate_bank_indices"])]]
    assert pdist(narrow_xyz).min() + 1e-12 < spacing_m
    with pytest.raises(ValueError, match="Minimum physical spacing violated"):
        domain.validate(narrow, spacing_m=spacing_m, adaptive_allocation=adaptive, total_electrodes=total)


def test_the_4_mm_search_is_the_default_and_its_operations_are_the_literals():
    assert 4 / 1000 == .004 and (4 / 1000) ** 2 == .004 ** 2
    assert .004 * 2.125 == .0085 and (.004 * 5) ** 2 == .020 ** 2
    from eeglayoutlab.core.geometry.radius_domain import _eligible_pool_by_spacing
    from eeglayoutlab.core.search.local_radius import _signal_aware_center_shortlist
    for function in (_signal_aware_center_shortlist, select_radius_center_combinations, bounded_radius_search,
                     RadiusDomain.validate, _eligible_pool_by_spacing):
        assert inspect.signature(function).parameters["spacing_m"].default == .004
    for total, adaptive in ((8, False), (16, True)):
        _, implicit, implicit_diagnostics = _search(total=total, adaptive=adaptive)
        _, explicit, explicit_diagnostics = _search(4 / 1000, total=total, adaptive=adaptive)
        assert _text(implicit) == _text(explicit) and _text(implicit_diagnostics) == _text(explicit_diagnostics)


# --- The coordinate evaluation ----------------------------------------------------------------------------------------

def test_the_evaluation_request_refuses_points_closer_than_its_spacing():
    xyz = [[(i % 8) * 12.0, (i // 8) * 12.0, 80.0] for i in range(16)]
    raw = request(xyz, [i % 2 for i in range(16)])
    assert de.validate_request(raw) is raw and de.request_spacing_mm(raw) == 4
    for spacing in (3.8, 3.85, 4.5, 6, 8, 10, 12, 10.0):
        spaced = {**raw, "min_spacing_mm": spacing}
        assert de.validate_request(spaced) is spaced and de.request_spacing_mm(spaced) == spacing
    close = request([xyz[0], [xyz[0][0] + 9.0, *xyz[0][1:]], *xyz[2:]], [i % 2 for i in range(16)])
    assert de.validate_request(close) is close and de.validate_request({**close, "min_spacing_mm": 8})
    with pytest.raises(ValueError) as caught:
        de.validate_request({**close, "min_spacing_mm": 10})
    assert str(caught.value) == "最小直线点距需达到10 mm；请修改坐标后计算。"
    closer = request([xyz[0], [xyz[0][0] + 3.0, *xyz[0][1:]], *xyz[2:]], [i % 2 for i in range(16)])
    with pytest.raises(ValueError) as caught:
        de.validate_request(closer)
    assert str(caught.value) == "最小直线点距需达到4 mm；请修改坐标后计算。"
    precise = request([xyz[0], [xyz[0][0] + 3.85, *xyz[0][1:]], *xyz[2:]], [i % 2 for i in range(16)])
    assert de.validate_request({**precise, "min_spacing_mm": 3.85})
    with pytest.raises(ValueError, match="最小直线点距需达到3.86 mm"):
        de.validate_request({**precise, "min_spacing_mm": 3.86})
    with pytest.raises(ValueError, match="omit min_spacing_mm for the 4 mm default"):
        de.validate_request({**raw, "min_spacing_mm": 4})
    for bad in (None, 3.851, True, "10"):
        with pytest.raises(ValueError, match="at most two decimals"):
            de.validate_request({**raw, "min_spacing_mm": bad})


def test_offset_trials_below_the_spacing_are_geometry_rejected(dense):
    """Two electrodes about 11.5 mm apart in different regions: 10 mm offsets bring them as close as 6.2 mm. At 4 mm
    every trial completes; at 10 mm the closer ones are rejected and the others keep their 4 mm scores."""
    d = dense["data"]
    xyz = d["candidate_xyz_mm"]
    rows = spread_rows(xyz, 10, 25., seed=3)
    distance = np.linalg.norm(xyz - xyz[rows[0]], axis=1)
    near = int(next(i for i in np.argsort(distance) if 10.5 <= distance[i] <= 13))
    layout, labels = xyz[np.r_[rows[:9], near]], [0] * 5 + [1] * 5
    rejected = 0
    for seed in range(4):
        default = evaluate(dense, request(layout, labels, action="perturb", radius_mm=10, seed=seed))
        spaced = evaluate(dense, request(layout, labels, action="perturb", radius_mm=10, seed=seed, min_spacing_mm=10))
        for before, after in zip(default["trials"], spaced["trials"], strict=True):
            assert before["status"] == "completed" and before["xyz_mm"] == after["xyz_mm"]
            if before["minimum_chord_distance_mm"] < 10 - 1e-7:
                rejected += 1
                assert after["status"] == "geometry_rejected" and after["message"] == "偏移后点距小于10 mm"
                assert after["field_relative"] is None and after["fixed_estimator_field_relative"] is None
                assert "sensitivity_tail" not in after  # a rejected trial is not scored: the member is not there
            else:
                assert after == before
    assert rejected > 0


def test_the_surface_projection_keeps_the_spacing(monkeypatch):
    """``candidate_projector`` with a stand-in projection that returns the requested points."""
    surface = types.SimpleNamespace(Surface=lambda vertices, faces: types.SimpleNamespace(
        project_points=lambda points, pttris: (np.zeros(len(points), int), None, np.asarray(points, float), None)))
    monkeypatch.setitem(sys.modules, "cortech", surface)
    data = {"_eligible_surface": np.ones(3, bool)}
    faces = np.array([[0, 1, 2]])
    points = np.array([[0., 0, 0], [9., 0, 0], [30., 0, 0]])
    assert np.array_equal(layout_fields.candidate_projector(None, faces, data)(points), points)
    assert np.array_equal(layout_fields.candidate_projector(None, faces, data, 8)(points), points)
    with pytest.raises(ValueError) as caught:
        layout_fields.candidate_projector(None, faces, data, 10)(points)
    assert str(caught.value) == "表面投影后的电极点距小于10 mm。"
    with pytest.raises(ValueError) as caught:
        layout_fields.candidate_projector(None, faces, data)(points * [.4, 1, 1])
    assert str(caught.value) == "表面投影后的电极点距小于4 mm。"


def test_the_cross_head_screen_takes_three_quarters_of_the_spacing(package, monkeypatch):
    root, faces, eligible = package
    xyz = hp.load(root, "synthetic").scalp["vertices_mm"]
    inside = faces[np.all(eligible[faces], axis=1)][:4]
    corner = np.tile([1., 0, 0], (4, 1))
    # The reference keeps the 3 mm screen at every spacing: 3.5 mm apart, it is accepted for a 10 mm layout.
    reference = xyz[inside[:, 0]].copy()
    reference[1] = reference[0] + [0, 0, 3.5]
    publish(root, {"reference_vertex_rows": inside, "reference_xyz_mm": reference, "reference_weights": corner,
                   "reference_projection_mm": np.zeros(4)})
    data = {"_candidate_sha256": "c" * 64, "_surface_vertices_mm": None, "_surface_faces": None}

    def evaluate_at(gap, *spacing):
        points = xyz[inside[:, 0]].copy()
        points[1] = points[0] + [0, 0, gap]
        monkeypatch.setattr(hp, "map_points", lambda *a: {
            "vertex_rows": inside, "barycentric_weights": np.full((4, 3), 1 / 3), "projected_mm": points,
            "mapping_projection_mm": np.zeros(4)})
        return de.head_space(root, "synthetic", None, data, lambda *a: None, *spacing)

    assert hp.LAYOUT_SPACING_FRACTION * 4 == hp.LAYOUT_MINIMUM_SPACING_MM == 3.0
    assert inspect.signature(hp.layout_screen).parameters["minimum_spacing_mm"].default == hp.LAYOUT_MINIMUM_SPACING_MM
    for spacing, floor, text in ((4, 3.0, "3"), (6, 4.5, "4.5"), (8, 6.0, "6"), (10, 7.5, "7.5"), (12, 9.0, "9")):
        assert hp.LAYOUT_SPACING_FRACTION * spacing == floor
        assert evaluate_at(floor, spacing)[-1]["minimum_spacing_mm"] == pytest.approx(floor)
        with pytest.raises(ValueError) as caught:
            evaluate_at(floor - .1, spacing)
        assert str(caught.value) == (f"布局映射到头模 synthetic 后最小电极间距为 {floor - .1:.2f} mm，低于{text} mm；"
                                     "该布局在此头模上不评价。")
    with pytest.raises(ValueError, match="2.90 mm，低于3 mm；"):  # the 4 mm default, as before
        evaluate_at(2.9)
    # layout_screen: the default floor and a wider one.
    points = xyz[inside[:, 0]].copy()
    points[1] = points[0] + [0, 0, 7.4]
    assert hp.layout_screen(eligible, inside, points, np.zeros(4))[3]
    assert not hp.layout_screen(eligible, inside, points, np.zeros(4), minimum_spacing_mm=7.5)[3]
    assert hp.layout_screen(eligible, inside, points, np.zeros(4)) == \
        hp.layout_screen(eligible, inside, points, np.zeros(4), minimum_spacing_mm=3.0)


# --- The electrode editor ---------------------------------------------------------------------------------------------

def test_the_editor_keeps_the_parents_spacing():
    assert ee.parent_spacing_mm({"dataset_id": "cache", "request": {"min_spacing_mm": 10}}) == 10
    assert ee.parent_spacing_mm({"dataset_id": "cache", "request": {"min_spacing_mm": 3.85}}) == 3.85
    for parent in ({"dataset_id": "cache", "request": {"region_count": 2}}, {"dataset_id": "cache"},
                   {"dataset_id": "area", "request": {"min_spacing_mm": 10}}, {}):
        assert ee.parent_spacing_mm(parent) == 4
    bank_xyz = np.array([[i * 6.0, 0, 0] for i in range(8)])
    labels = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    allowed = [set(range(4)), set(range(4, 8))]
    original = np.arange(8)
    slots = [{"bank_index": i, "enabled": i % 2 == 0} for i in range(8)]  # 12 mm apart
    for spacing in (4, 6, 8, 10, 12):
        active, chosen = ee.validate_slots(slots, original, labels, allowed, bank_xyz, spacing)
        assert active.tolist() == [0, 2, 4, 6] and chosen.tolist() == [0, 2, 4, 6]
    every = [{"bank_index": i, "enabled": True} for i in range(8)]  # 6 mm apart
    assert ee.validate_slots(every, original, labels, allowed, bank_xyz)[0].tolist() == list(range(8))
    with pytest.raises(ValueError) as caught:
        ee.validate_slots(every, original, labels, allowed, bank_xyz, 8)
    assert str(caught.value) == "Active electrodes must be distinct and at least 8 mm apart"
    close = np.array([[i * 3.0, 0, 0] for i in range(8)])
    with pytest.raises(ValueError) as caught:
        ee.validate_slots(every, original, labels, allowed, close)
    assert str(caught.value) == "Active electrodes must be distinct and at least 4 mm apart"


# --- Capacity bounds -----------------------------------------------------------------------------------------------

def _conflicts(points, spacing_m):
    return lambda i, j: np.linalg.norm(points[i] - points[j]) + rc.CONFLICT_TOLERANCE_M < spacing_m


def _largest_packing(points, spacing_m):
    conflict = _conflicts(points, spacing_m)
    for size in range(len(points), 0, -1):
        if any(all(not conflict(i, j) for i, j in combinations(subset, 2))
               for subset in combinations(range(len(points)), size)):
            return size
    return 0


def test_the_bounds_of_a_line_are_exact():
    """21 points 1 mm apart at 5 mm: five electrodes fit (0, 5, 10, 15, 20 mm), and both bounds say so."""
    points = np.c_[np.arange(21) / 1000, np.zeros(21), np.zeros(21)]
    spacing = .005
    assert rc.maximin_count(points, np.arange(21), 0, spacing) == 5
    cover = rc.clique_cover(points, spacing)
    assert [sorted(clique) for clique in cover] == [[0, 1, 2, 3, 4], [5, 6, 7, 8, 9], [10, 11, 12, 13, 14],
                                                    [15, 16, 17, 18, 19], [20]]
    assert rc.lp_upper_bound(points, spacing, cover) == (5, 5)


@pytest.mark.parametrize("seed", range(6))
def test_the_bounds_enclose_the_largest_packing(seed):
    rng = np.random.default_rng(seed)
    points = np.c_[rng.uniform(0, .025, (13, 2)), np.zeros(13)]
    spacing = (.006, .008, .010)[seed % 3]
    exact = _largest_packing(points, spacing)
    pool = np.arange(len(points))
    lower = max(rc.maximin_count(points, pool, first, spacing) for first in pool)
    cover = rc.clique_cover(points, spacing)
    conflict = _conflicts(points, spacing)
    assert sorted(i for clique in cover for i in clique) == list(range(len(points)))
    assert all(conflict(i, j) for clique in cover for i, j in combinations(clique, 2))
    bound, size = rc.lp_upper_bound(points, spacing, cover)
    assert size == len(cover) and lower <= exact <= min(bound, size)
    assert rc.lp_upper_bound(points, spacing) == (bound, size)
    assert rc.clique_cover(points, spacing) == cover


def test_the_closures_are_monotone_and_capped():
    radii, spacings = rc.RADII_MM, rc.SPACINGS_MM
    rng = np.random.default_rng(11)
    lower, upper = {}, {}
    for radius in radii:
        for spacing in spacings:
            low = int(rng.integers(0, 70))
            lower[radius, spacing] = low
            upper[radius, spacing] = np.inf if low >= rc.CAP else low + int(rng.integers(0, 40))
    # Make the raw bounds consistent with some capacity so that the closures cannot cross.
    for radius in radii:
        for spacing in spacings:
            lower[radius, spacing] = min(lower[radius, spacing], min(
                upper[r, s] for r in radii if r >= radius for s in spacings if s <= spacing))
    closed = rc.close(lower, upper)
    assert list(closed) == [str(s) for s in spacings]
    for s, cell in closed.items():
        assert len(cell["lower"]) == len(cell["upper"]) == len(radii)
        assert cell["lower"] == sorted(cell["lower"]) and max(cell["lower"]) <= rc.CAP
        known = [u for u in cell["upper"] if u is not None]
        assert known == sorted(known) and all(u < rc.CAP for u in known)
        for radius, low, up in zip(radii, cell["lower"], cell["upper"]):
            assert up is None or low <= up
            raw_low = max(lower[r, t] for r in radii if r <= radius for t in spacings if t >= int(s))
            raw_up = min(upper[r, t] for r in radii if r >= radius for t in spacings if t <= int(s))
            assert (up is None) == (raw_low >= rc.CAP or raw_up >= rc.CAP)
    with pytest.raises(RuntimeError, match="capacity bounds cross"):
        rc.close({(r, s): 10 for r in radii for s in spacings}, {(r, s): 5 for r in radii for s in spacings})


def test_the_stored_table_has_its_pinned_cells():
    table = json.loads((ROOT / rc.TABLE_RELATIVE).read_text(encoding="utf-8"))
    assert table["schema"] == rc.SCHEMA and table["radii_mm"] == list(rc.RADII_MM)
    assert table["spacings_mm"] == list(rc.SPACINGS_MM) and list(table["sites"]) == list(rc.site_rois())
    assert set(table["bank"]) == {"pointer_sha256", "candidates_sha256", "admission_pointer_sha256", "admissibility_sha256"}

    def cell(site, radius, spacing):
        index = rc.RADII_MM.index(radius)
        values = table["sites"][site][str(spacing)]
        return values["lower"][index], values["upper"][index]

    pinned = {("AL", 35, 10): (19, 29), ("AR", 35, 10): (20, 30), ("AL", 35, 8): (28, 39), ("AL", 30, 10): (14, 20),
              ("AR", 30, 10): (12, 21), ("whole_surface", 80, 12): (64, None), ("PL", 20, 10): (9, 15),
              ("PL", 30, 10): (16, 29), ("whole_surface", 40, 10): (34, 55), ("OL", 40, 10): (18, 29)}
    assert {key: cell(*key) for key in pinned} == pinned
    for site, cells in table["sites"].items():
        for index in range(len(rc.RADII_MM)):
            for narrow, wide in zip(rc.SPACINGS_MM, rc.SPACINGS_MM[1:]):
                low_n, up_n = cell(site, rc.RADII_MM[index], narrow)
                low_w, up_w = cell(site, rc.RADII_MM[index], wide)
                assert low_w <= low_n and (up_n is None or (up_w is not None and up_w <= up_n))
        for spacing, values in cells.items():
            assert values["lower"] == sorted(values["lower"]) and max(values["lower"]) <= rc.CAP
            for low, up in zip(values["lower"], values["upper"]):
                assert (up is None and low <= rc.CAP) or low <= up < rc.CAP
            known = [u for u in values["upper"] if u is not None]
            assert known == sorted(known) and values["upper"][:len(known)] == known  # unknown (64 or more) last
