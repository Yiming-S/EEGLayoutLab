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
import compact_eeg.local_radius_compute as lrc  # noqa: E402
from compact_eeg.workflows import radius_search as rs  # noqa: E402
from compact_eeg.local_radius_compute import SEED, search_seed, validate_request  # noqa: E402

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


def _computer(monkeypatch, root: Path):
    """A ``LocalRadiusComputer`` without its bank: the search picks bank points 0 to 7 and the localization of a
    layout depends on its noise stream (the reference's utility is 1 + (stream - SEED) / 10). ``calls`` lists each
    localization as ``(layout_id, noise_seed)``."""
    monkeypatch.setattr(rs, "RadiusDomain", _Domain)
    monkeypatch.setattr(rs, "select_radius_center_combinations", lambda *args, **options: ([(0, 1)], {"method": "stub"}))
    winner = {"candidate_bank_indices": list(range(8)), "region_indices": [i % 2 for i in range(8)], "centers": [0, 1],
              "sensitivity_tail": .4}
    monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, **options: (dict(winner), {"evaluated": 1}))
    computer = object.__new__(lrc.LocalRadiusComputer)
    computer.root = root
    computer.vertices = np.arange(30.).reshape(10, 3)
    computer.adjacency = computer.areas = computer.masks = computer.centers = None
    computer.bank_ids = np.arange(10)
    computer.candidate_xyz_mm = np.arange(30.).reshape(10, 3)
    computer.reference_xyz_mm = np.zeros((64, 3))
    computer.hb, computer.hc = np.zeros((64, 2)), np.zeros((10, 2))
    computer.provenance = {"code_sha256": {}}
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


# --- Batch 3: the run's time limit and the work budget -------------------------------------------------------------

def test_compute_records_the_run_limit_and_passes_the_work_budget(monkeypatch, tmp_path):
    import time
    computer = _computer(monkeypatch, tmp_path)
    seen = []
    winner = {"candidate_bank_indices": list(range(8)), "region_indices": [i % 2 for i in range(8)], "centers": [0, 1],
              "sensitivity_tail": .4}

    def search(*args, **options):
        seen.append((time.perf_counter(), options))
        return dict(winner), {"evaluated": 1, "search_stop": {"work_units": 5, "work_budget_units": options["work_budget"],
                                                              "budget_reached": False, "deadline_reached": False}}
    monkeypatch.setattr(rs, "bounded_radius_search", search)
    k8 = {**AL_AR, "electrode_count": 8}
    for limit, expected in ((None, 135), (300, 300), (30.0, 30)):
        started = time.perf_counter()
        result = computer.compute(k8, time_limit_seconds=limit)
        called, options = seen[-1]
        assert options["work_budget"] == lrc.SEARCH_BUDGET["work_budget_units"] == 12_000_000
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
        monkeypatch.setattr(rs, "bounded_radius_search", lambda *args, found=found, **options: (
            None if found is None else dict(found), {"evaluated": 1, "search_stop": dict(stop)}))
        result = computer.compute({**AL_AR, "electrode_count": 8})
        diagnostics = result["diagnostics"]
        assert result["status"] == status
        assert list(diagnostics)[-1] == "search_stop", list(diagnostics)
        assert {"evaluated", "center_combinations", "center_selection"} <= set(diagnostics)
        assert ("final" in diagnostics) is (found is not None)
        assert diagnostics["search_stop"] == {**stop, "time_limit_seconds": 135}
