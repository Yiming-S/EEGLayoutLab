"""The search seed index in the radius worker (plan 0005 slice 12, decisions S1 to S3), on stand-ins.

- The worker's request takes ``seed_index`` 1 to 9 as its last key (after ``min_spacing_mm``) and refuses 0, ``null``
  and anything else; the service drops 0 and ``null`` and turns 1.0 into 1 before the worker sees it.
- The seed index enters the search seed (the electrode count and the spacing do not), so index 0, the request of
  before, keeps its seed; the candidate and the standard64 reference are localized with the noise stream
  ``SEED + index``.
- One computer caches the standard64 reference per model, prior and noise stream: a seed-0 search after a seed-2
  one gives what a fresh computer gives (spec C2). ``compute`` runs here on a stand-in computer whose search,
  geometry, field and localization are fixed; the native worker's runs are in tests/regression/test_k64_baseline.py.
"""
from __future__ import annotations

from pathlib import Path
import sys
import types

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eeglayoutlab.adapters import code_identity  # noqa: E402
from eeglayoutlab.core.search.local_radius import SEARCH_BUDGET  # noqa: E402
from eeglayoutlab.core.types import BankLayout, SearchOutcome, SearchStop  # noqa: E402
from eeglayoutlab.workflows import radius_search as rs  # noqa: E402
import worker_files  # noqa: E402
from eeglayoutlab.workflows.local_radius_compute import SEED, search_seed, validate_request  # noqa: E402

WORKER_SEED = "seed_index must be one of 1..9 when provided; omit for seed 0"
AL_AR = {"region_count": 2, "radius_mm": 35, "mode": "preset", "mask_codes": ["AL", "AR"]}


# --- The request and the search seed ----------------------------------------------------------------------------

def test_the_worker_request_keeps_the_seed_index_last_and_refuses_the_default():
    assert validate_request(AL_AR) == AL_AR
    for index in range(1, 10):
        seeded = validate_request({**AL_AR, "seed_index": index, "electrode_count": 8, "min_spacing_mm": 10})
        assert list(seeded)[-2:] == ["min_spacing_mm", "seed_index"] and seeded["seed_index"] == index
        assert list(validate_request({**AL_AR, "seed_index": index}))[-1] == "seed_index"
    for bad in (0, 10, -1, True, False, 1.0, "1", None, [1], 1.5):
        with pytest.raises(ValueError) as caught:
            validate_request({**AL_AR, "seed_index": bad})
        assert str(caught.value) == WORKER_SEED, bad


def test_the_seed_index_draws_another_search_seed_and_index_0_keeps_the_one_of_before():
    plain = validate_request(AL_AR)
    assert search_seed(plain) == 741392345  # k64-baseline.json's search-balanced-iid, search-k8 and search-k16
    seeds = {index: search_seed(validate_request({**AL_AR, "seed_index": index})) for index in range(1, 10)}
    assert seeds[2] == 1485197238 and len(set(seeds.values()) | {search_seed(plain)}) == 10
    for extra in ({"electrode_count": 8}, {"electrode_count": 16, "min_spacing_mm": 10}, {"objective_mode": "composite"}):
        assert search_seed(validate_request({**AL_AR, **extra})) == search_seed(plain)
        assert search_seed(validate_request({**AL_AR, **extra, "seed_index": 2})) == seeds[2]


# --- compute on a stand-in computer -----------------------------------------------------------------------------

class _Domain:
    def __init__(self, *args):
        pass

    def validate(self, winner, **options):
        return {"region_areas_cm2": [1.5, 1.5], "union_connected_component_count": 2}

    def patches(self, centers):
        return {"patches": [np.array([0]), np.array([1])]}


def _outcome(winner, diagnostics, stop=SearchStop(5, 12_000_000, False, False), certified=False):
    """What the search returns for the final snapshot ``winner`` (or none) and these diagnostics."""
    layout = None if winner is None else BankLayout(
        np.asarray(winner["candidate_bank_indices"], dtype=np.int64),
        np.asarray(winner["region_indices"], dtype=np.int64), tuple(winner["centers"]))
    return SearchOutcome(layout, winner, None if winner is None else winner["sensitivity_tail"], stop, certified,
                         {**diagnostics, "infeasibility_certified": certified, "search_stop": stop.json()})


def _computer(monkeypatch, root: Path):
    """A ``LocalRadiusComputer`` without its bank: the search picks bank points 0 to 7 and the localization of a
    layout depends on its noise stream (the reference's utility is 1 + (stream - SEED) / 10). ``calls`` lists each
    localization as ``(layout_id, noise_seed)``. ``root`` gets the manifest of the workers' closures and a stand-in
    file for each module (``worker_files.code_tree``): the computer's code is its worker's closure under its root,
    which ``compute`` reads again when it ends."""
    worker_files.code_tree(root)
    monkeypatch.setattr(rs, "RadiusDomain", _Domain)
    monkeypatch.setattr(rs, "select_radius_center_combinations", lambda *args, **options: ([(0, 1)], {"method": "stub"}))
    winner = {"candidate_bank_indices": list(range(8)), "region_indices": [i % 2 for i in range(8)], "centers": [0, 1],
              "sensitivity_tail": .4}
    monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, **options: _outcome(dict(winner), {"evaluated": 1}))
    computer = object.__new__(rs.LocalRadiusComputer)
    computer.root = computer.code_root = root
    computer.vertices = np.arange(30.).reshape(10, 3)
    computer.adjacency = computer.areas = computer.masks = computer.centers = None
    computer.bank_ids = np.arange(10)
    computer.candidate_xyz_mm = np.arange(30.).reshape(10, 3)
    computer.reference_xyz_mm = np.zeros((64, 3))
    computer.hb, computer.hc = np.zeros((64, 2)), np.zeros((10, 2))
    computer.provenance = {"code_sha256": code_identity.digests(root, computer.worker)}
    computer._baselines = {}
    computer.calls = []

    def localize(field, layout_id, model=None, xyz=None, prior=None, noise_seed=SEED):
        computer.calls.append((layout_id, noise_seed))
        reference = layout_id == "local_radius_reference64"
        utility = 1 + (noise_seed - SEED) / 10 if reference else .5
        report = {"source_lower10_utility_dmax50mm": utility, "median_mm": 20.0, "median_error_mm": 20.0,
                  "p90_error_mm": 30.0, "p95_error_mm": 35.0}
        return types.SimpleNamespace(report=report, errors_mm=np.zeros(2))

    condition = {"field_retention_unclipped": .6, "candidate_field_explained_energy": 1.0,
                 "reference_field_explained_energy": 2.0, "candidate_noise_whitened_area_weighted_effective_rank": 7.0}
    engine = types.SimpleNamespace(has_nonlocal_margin=False, diagonal_signal_power=lambda: None,
                                   evaluate=lambda selected, snr_db, count: {"conditions": [condition]})
    computer._localize = localize
    computer.engine_for = lambda model, prior: (engine, None, None)
    return computer


def _without_elapsed(result):
    return {key: value for key, value in result.items() if key != "elapsed_seconds"}


def test_the_reference_is_cached_per_noise_stream(monkeypatch, tmp_path):
    k8 = {**AL_AR, "electrode_count": 8}
    fresh = _computer(monkeypatch, tmp_path).compute(k8)
    warm = _computer(monkeypatch, tmp_path)
    seeded = warm.compute({**k8, "seed_index": 2})
    after = warm.compute(k8)
    again = warm.compute(k8)
    # The seed-0 search after the seed-2 one equals a fresh computer's, in every member but the time.
    assert _without_elapsed(after) == _without_elapsed(fresh) == _without_elapsed(again)
    assert fresh["metrics"]["localization_relative"] == .5 and seeded["metrics"]["localization_relative"] == .5 / 1.2
    assert seeded["metrics"]["reference_localization_utility"] == 1.2
    # One reference per stream, each computed once; the candidate takes the stream of its request.
    layout = "local_radius_" + seeded["layout"]["id"]
    assert warm.calls == [("local_radius_reference64", SEED + 2), (layout, SEED + 2), ("local_radius_reference64", SEED),
                          (layout, SEED), (layout, SEED)]
    assert sorted(warm._baselines) == [("[null, null]", SEED), ("[null, null]", SEED + 2)]


def test_the_provenance_and_echo_name_the_seed_index(monkeypatch, tmp_path):
    computer = _computer(monkeypatch, tmp_path)
    plain = computer.compute(AL_AR)
    seeded = computer.compute({**AL_AR, "electrode_count": 8, "seed_index": 2})
    assert (plain["provenance"]["search_seed"], plain["provenance"]["localization_noise_seed"]) == (741392345, SEED)
    assert "seed_index" not in plain["provenance"] and "seed_index" not in plain["request"]
    provenance = seeded["provenance"]
    assert (provenance["search_seed"], provenance["localization_noise_seed"], provenance["seed_index"]) == (
        1485197238, 2026090903, 2)
    keys = list(provenance)
    assert keys.index("seed_index") == keys.index("search_seed_excludes_electrode_count") + 1
    assert list(seeded["request"])[-1] == "seed_index" and seeded["request"]["seed_index"] == 2


def test_a_data_prior_search_names_the_atlas_it_read(monkeypatch, tmp_path):
    """A data prior weighs regions by the atlas, a resource its module declares: in ``code_sha256`` after the
    worker's modules for every search (phase 4, slice 13, step 3), and for a search with a prior named the same way
    with its digest in ``input_sha256``, which the service compares with the key's."""
    import hashlib

    from eeglayoutlab.workflows import data_prior

    atlas = tmp_path / data_prior.ATLAS_PATH  # before the computer, which hashes its code when it starts
    atlas.parent.mkdir(parents=True)
    atlas.write_bytes(b"an atlas")
    computer = _computer(monkeypatch, tmp_path)
    named = f"eeglayoutlab/resources/{data_prior.ATLAS_PATH}"
    assert data_prior.ATLAS_PATH == "webapp/public/models/ernie/source-roi.json"
    assert "input_sha256" not in computer.compute(AL_AR)["provenance"]
    prior = {"region_gain": [1.037, 2.829, 0.09946, 1.344, 0.4122, 1.072, 0.09946], "rho": 0.2, "length_mm": 20}
    provenance = computer.compute({**AL_AR, "data_prior": prior})["provenance"]
    assert provenance["input_sha256"] == {named: hashlib.sha256(b"an atlas").hexdigest()}
    assert provenance["code_sha256"] == code_identity.digests(tmp_path, computer.worker)
    assert provenance["code_sha256"][named] == provenance["input_sha256"][named]
    assert [name for name in provenance["code_sha256"] if "/" in name] == list(
        worker_files.resource_paths(computer.worker))
    assert list(provenance)[-1] == "input_sha256" and provenance["data_prior"]["kind"] == "data_prior"


def test_a_module_changed_while_the_search_ran_fails_the_computation(monkeypatch, tmp_path):
    """The code a result names is the code that ran: ``compute`` hashes its worker's closure again when it ends, and
    a module that changed meanwhile fails the computation; a file outside the closure does not."""
    computer = _computer(monkeypatch, tmp_path)
    files = worker_files.closure_paths(computer.worker)
    assert computer.compute(AL_AR)["provenance"]["code_sha256"] == code_identity.digests(tmp_path, computer.worker)
    search = rs.bounded_radius_search

    def editing(path):
        def run(*args, **options):
            with open(tmp_path / path, "ab") as handle:
                handle.write(b"\n# edited while the search ran\n")
            return search(*args, **options)
        return run

    (tmp_path / "src/eeglayoutlab/unlisted.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(rs, "bounded_radius_search", editing("src/eeglayoutlab/unlisted.py"))
    assert computer.compute(AL_AR)["status"] == "completed"
    for module in ("eeglayoutlab.core.search.local_radius", f"eeglayoutlab.workers.{computer.worker}", "eeglayoutlab.workflows"):
        monkeypatch.setattr(rs, "bounded_radius_search", editing(files[module]))
        with pytest.raises(RuntimeError, match="Scientific source code changed during computation"):
            computer.compute(AL_AR)
        # The computer keeps the digests it started with: the next request fails too, until a new process.
        monkeypatch.setattr(rs, "bounded_radius_search", search)
        with pytest.raises(RuntimeError, match="Scientific source code changed during computation"):
            computer.compute(AL_AR)
        computer.provenance["code_sha256"] = code_identity.digests(tmp_path, computer.worker)
        assert computer.compute(AL_AR)["status"] == "completed"


# --- Batch 3: the run's time limit and the work budget -------------------------------------------------------------

def test_compute_records_the_run_limit_and_passes_the_work_budget(monkeypatch, tmp_path):
    import time
    computer = _computer(monkeypatch, tmp_path)
    seen = []
    winner = {"candidate_bank_indices": list(range(8)), "region_indices": [i % 2 for i in range(8)], "centers": [0, 1],
              "sensitivity_tail": .4}

    def search(*args, **options):
        seen.append((time.perf_counter(), options))
        return _outcome(dict(winner), {"evaluated": 1}, SearchStop(5, options["work_budget"], False, False))
    monkeypatch.setattr(rs, "bounded_radius_search", search)
    k8 = {**AL_AR, "electrode_count": 8}
    for limit, expected in ((None, 135), (300, 300), (30.0, 30)):
        started = time.perf_counter()
        result = computer.compute(k8, time_limit_seconds=limit)
        called, options = seen[-1]
        assert options["work_budget"] == SEARCH_BUDGET["work_budget_units"] == 12_000_000
        assert started + expected <= options["deadline_monotonic"] <= called + expected
        assert result["diagnostics"]["search_stop"] == {"work_units": 5, "work_budget_units": 12_000_000,
                                                        "budget_reached": False, "deadline_reached": False,
                                                        "time_limit_seconds": expected}
        assert "time_limit_seconds" not in result["request"]
    with pytest.raises(ValueError, match="time_limit_seconds"):
        computer.compute(k8, time_limit_seconds=901)


def test_search_stop_is_the_last_diagnostics_member_of_a_result(monkeypatch, tmp_path):
    # Batch 3, decision 1: compute adds center_combinations, center_selection and (with a layout) the reports after
    # the search's own members; search_stop still ends the diagnostics, of a no_layout result too.
    computer = _computer(monkeypatch, tmp_path)
    stop = {"work_units": 5, "work_budget_units": 12_000_000, "budget_reached": False, "deadline_reached": False}
    winner = {"candidate_bank_indices": list(range(8)), "region_indices": [i % 2 for i in range(8)], "centers": [0, 1],
              "sensitivity_tail": .4}
    for found, status in ((winner, "completed"), (None, "no_layout")):
        monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, found=found, **options: _outcome(
            None if found is None else dict(found), {"evaluated": 1}, SearchStop(**stop)))
        result = computer.compute({**AL_AR, "electrode_count": 8})
        diagnostics = result["diagnostics"]
        assert result["status"] == status
        assert list(diagnostics)[-1] == "search_stop", list(diagnostics)
        assert {"evaluated", "center_combinations", "center_selection"} <= set(diagnostics)
        assert ("final" in diagnostics) is (found is not None)
        assert diagnostics["search_stop"] == {**stop, "time_limit_seconds": 135}
        # A search without a layout has none of the three members a layout gives, and says why in its message.
        absent = [result[member] is None for member in ("layout", "metrics", "geometry")]
        assert absent == [found is None] * 3 and ("message" in result) is (found is None)


def test_a_score_that_cannot_be_formed_is_none_and_so_is_the_rule_over_the_three(monkeypatch, tmp_path):
    """The numbers of a search result that can be absent, each with its condition (phase 4 plan, slice 8): the
    relative localization when the reference's utility is not positive, the tail when the engine has none, and
    the conditional rule when one of its three numbers is absent or not finite."""
    computer = _computer(monkeypatch, tmp_path)
    winner = {"candidate_bank_indices": list(range(8)), "region_indices": [i % 2 for i in range(8)], "centers": [0, 1],
              "sensitivity_tail": .4}
    k8 = {**AL_AR, "electrode_count": 8}
    metrics = computer.compute(k8)["metrics"]
    assert metrics["localization_relative"] == .5 and metrics["sensitivity_tail"] == .4
    assert metrics["conditional_global"] == min(.6, .4, .5)
    # The engine has no tail for this source set: the search scored the field alone.
    monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, **options: _outcome(
        {**winner, "sensitivity_tail": None}, {"evaluated": 1}))
    metrics = computer.compute(k8)["metrics"]
    assert metrics["sensitivity_tail"] is None and metrics["conditional_global"] is None
    assert metrics["field_relative"] == .6 and metrics["localization_relative"] == .5
    # A tail that is not a finite number: it is reported as it is, and the rule over the three has no value.
    monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, **options: _outcome(
        {**winner, "sensitivity_tail": float("nan")}, {"evaluated": 1}))
    metrics = computer.compute(k8)["metrics"]
    assert np.isnan(metrics["sensitivity_tail"]) and metrics["conditional_global"] is None
    # The reference localizes nothing: there is no ratio to it.
    monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, **options: _outcome(dict(winner), {"evaluated": 1}))
    real = computer._localize

    def no_reference_utility(field, layout_id, *args, **options):
        found = real(field, layout_id, *args, **options)
        if layout_id == "local_radius_reference64":
            found.report["source_lower10_utility_dmax50mm"] = 0.0
        return found
    computer._localize = no_reference_utility
    computer._baselines = {}
    metrics = computer.compute(k8)["metrics"]
    assert metrics["localization_relative"] is None and metrics["conditional_global"] is None
    assert metrics["sensitivity_tail"] == .4 and metrics["reference_localization_utility"] == 0.0


def test_a_search_that_proved_there_is_no_layout_says_so_in_its_selection_and_its_message(monkeypatch, tmp_path):
    computer = _computer(monkeypatch, tmp_path)
    k8 = {**AL_AR, "electrode_count": 8}
    for certified in (False, True):
        monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, certified=certified, **options: _outcome(
            None, {"evaluated": 1}, certified=certified))
        result = computer.compute(k8)
        selection = result["diagnostics"]["center_selection"]
        assert result["status"] == "no_layout" and result["provenance"]["center_selection"] is selection
        assert (selection.get("infeasibility_certified"), selection.get("point_packings_exhausted")) == (
            (True, True) if certified else (None, None))
        assert result["message"].startswith("已穷举全部候选中心组合与点位") is certified
        assert result["diagnostics"]["infeasibility_certified"] is certified
