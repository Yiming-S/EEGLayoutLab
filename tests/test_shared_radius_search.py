import time
import types

import numpy as np
import pytest

from eeglayoutlab.adapters import code_identity
from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
from eeglayoutlab.core.types import BankLayout, SearchOutcome, SearchStop
from eeglayoutlab.workflows import shared_radius_search
from eeglayoutlab.workflows.shared_radius_search import MaximinFieldEngine, split_request
import worker_files


def test_shared_request_keeps_sorted_cohort_and_fractional_spacing():
    request = {"region_count": 1, "radius_mm": 25, "mode": "whole_surface", "min_spacing_mm": 4.25}
    heads, base = split_request({**request, "design_head_ids": ["ixi002", "ernie_xh"]})
    assert heads == ["ernie_xh", "ixi002"]
    assert base == {**request, "mask_codes": []}
    for invalid in ({"head_id": "ixi002"}, {"data_prior": {}}, {"objective_mode": "composite"},
                    {"design_head_ids": ["ixi002", "ixi002"]}, {"design_head_ids": ["ixi002"]}):
        with pytest.raises(ValueError):
            split_request({**request, "design_head_ids": heads, **invalid})


def test_maximin_scores_match_direct_head_specific_normalization_for_swaps_and_additions():
    rng = np.random.default_rng(1212)
    engines = []
    for scale in (1, 1e4):
        # The candidate intersection can contain fewer than 64 rows, while the reference remains standard64.
        bank = rng.normal(size=(24, 8)) * scale
        reference = rng.normal(size=(64, 8)) * scale
        engines.append(LayoutSearchMetrics(bank, reference, np.ones(8), minimum_candidate_count=8))
    engine = MaximinFieldEngine(engines)
    selected = np.arange(8)
    retained = selected[1:]
    candidates = np.arange(8, 24)
    swap = engine.score_exchanges(engine.make_state(selected, count=8), 0, candidates)
    addition = engine.score_additions(engine.make_partial_state(retained), candidates)
    per_head = np.array([[head.make_state(np.r_[retained, index], count=8).field_relative for index in candidates]
                         for head in engines])
    assert len(np.unique(per_head.argmin(axis=0))) == 2
    np.testing.assert_array_equal(swap.candidate_indices, candidates)
    np.testing.assert_allclose(swap.field_relative, per_head.min(axis=0), rtol=1e-10)
    np.testing.assert_allclose(addition.field_relative, per_head.min(axis=0), rtol=1e-10)


def test_a_joint_result_names_the_joint_workers_closure_and_fails_when_it_changes(monkeypatch, tmp_path):
    """The code of a joint search is the import closure of its own worker (phase 4 plan, slice 5), not the radius
    worker's that the template computer recorded; it is hashed again when the search ends, and a module that changed
    meanwhile fails the computation. The search itself is not run: no candidate is common to the two heads."""
    worker_files.code_tree(tmp_path)
    radius_code = code_identity.digests(tmp_path, "run_local_radius_compute")
    template = types.SimpleNamespace(root=tmp_path, bank_ids=np.arange(10),
                                     provenance={"geometry_sha256": "geometry", "code_sha256": radius_code})
    monkeypatch.setattr(shared_radius_search, "LocalRadiusComputer", lambda root, progress, ernie_fields: template)
    monkeypatch.setattr(shared_radius_search, "load_admissibility", lambda root, sha: (np.ones(10, bool),))
    edited = []

    class Package:
        def provenance(self):  # read after the code was hashed, before the search ends
            for path in edited:
                with open(tmp_path / path, "ab") as handle:
                    handle.write(b"\n# edited while the search ran\n")
            return {"head_id": "stand-in"}

    def mapped(template, root, head_id):
        none = np.zeros(10, bool)
        return Package(), types.SimpleNamespace(table_id="table"), None, None, none, none, none

    monkeypatch.setattr(shared_radius_search.head_search, "map_candidate_bank", mapped)
    request = {"region_count": 1, "radius_mm": 25, "mode": "whole_surface", "design_head_ids": ["ernie_xh", "ixi002"]}
    result = shared_radius_search.compute_shared_radius(tmp_path, request, {})
    assert (result["status"], result["diagnostics"]["infeasibility_certified"]) == ("no_layout", True)
    assert shared_radius_search.WORKER == "run_shared_radius_compute"
    code = code_identity.digests(tmp_path, shared_radius_search.WORKER)
    assert result["provenance"]["code_sha256"] == code != radius_code
    assert set(radius_code) - set(code) == {"eeglayoutlab.workers.run_local_radius_compute"}
    assert {"eeglayoutlab.workers.run_shared_radius_compute", "eeglayoutlab.workflows.shared_radius_search",
            "eeglayoutlab.workflows.head_search"} <= set(code) - set(radius_code)
    files = worker_files.closure_paths(shared_radius_search.WORKER)
    (tmp_path / "src/eeglayoutlab/unlisted.py").write_text("", encoding="utf-8")
    edited[:] = ["src/eeglayoutlab/unlisted.py"]  # a file outside the closure
    assert shared_radius_search.compute_shared_radius(tmp_path, request, {})["status"] == "no_layout"
    for module in ("eeglayoutlab.workflows.shared_radius_search", "eeglayoutlab.core.search.local_radius",
                   "eeglayoutlab.workers.run_shared_radius_compute"):
        edited[:] = [files[module]]
        with pytest.raises(RuntimeError, match="Scientific source code changed during computation"):
            shared_radius_search.compute_shared_radius(tmp_path, request, {})


class _Domain:
    def __init__(self, *args, **options):
        pass

    def validate(self, winner, **options):
        return {"region_areas_cm2": [1.5, 1.5], "minimum_chord_distance_mm": 5.5}

    def patches(self, centers):
        return {"patches": [np.array([0]), np.array([1])]}


def _joint(monkeypatch, outcome):
    """``_search`` of a joint search on a joint bank of five of the template's ten candidates (rows 1, 3, 5, 7, 9),
    with stand-ins for the domain, the engine, the centre selection and the search, which returns ``outcome``."""
    module = shared_radius_search
    monkeypatch.setattr(module, "RadiusDomain", _Domain)
    monkeypatch.setattr(module, "JointSpacing", lambda *args: None)
    monkeypatch.setattr(module, "MaximinFieldEngine", lambda engines: types.SimpleNamespace(diagonal_signal_power=lambda: None))
    monkeypatch.setattr(module, "select_radius_center_combinations",
                        lambda *args, **options: ([(0, 1)], {"method": "stub", "finite_center_tuples_exhausted": True}))
    seen = {}

    def search(*args, **options):
        seen.update(options)
        return outcome
    monkeypatch.setattr(module, "bounded_radius_search", search)
    template = types.SimpleNamespace(candidate_xyz_mm=np.arange(30.).reshape(10, 3), bank_ids=np.arange(100, 110),
                                     vertices=np.arange(60.).reshape(20, 3) / 1000, adjacency=None, areas=None,
                                     masks=None, centers=None, n=2, reference_xyz_mm=np.zeros((64, 3)))
    metrics = {"field_relative": .7, "field_absolute": 1., "reference_field_absolute": 2., "sensitivity_tail": .6,
               "localization_relative": .5, "conditional_global": .5, "median_mm": 20., "p90_mm": 30., "p95_mm": 35.}
    heads = [types.SimpleNamespace(
        mapped={"projected_mm": np.arange(30.).reshape(10, 3) + shift}, package=types.SimpleNamespace(head_id=name),
        fields=lambda *args: (None, None),
        report=lambda *args, name=name: {"head_id": name, "metrics": dict(metrics)}) for name, shift in (("a", 1.), ("b", 2.))]
    result = {"status": "no_layout", "layout": None, "metrics": None, "geometry": None,
              "provenance": {"shared_search": {}}}
    module._search(result, template, heads, np.array([1, 3, 5, 7, 9]), {"radius_mm": 25}, ["a", "b"], 7, 4, 4, False,
                   None, 11, time.perf_counter(), 135, lambda **kwargs: None)
    return result, seen


def _joint_outcome(winner, certified=False, stop=SearchStop(5, 12_000_000, False, False)):
    layout = None if winner is None else BankLayout(np.asarray(winner["candidate_bank_indices"], dtype=np.int64),
                                                    np.asarray(winner["region_indices"], dtype=np.int64), (0, 1))
    return SearchOutcome(layout, winner, None, stop, certified,
                         {"evaluated": 1, "infeasibility_certified": certified, "search_stop": stop.json()})


def test_a_joint_search_gives_its_layout_in_the_templates_rows(monkeypatch):
    """The search runs on the joint bank; the result names the template's rows, vertices and coordinates (phase 4
    plan, slice 8: ``BankLayout.rows`` are rows of the bank the search ran on, and the joint search maps them back)."""
    winner = {"candidate_bank_indices": [0, 2, 4, 1], "region_indices": [0, 0, 1, 1], "centers": [0, 1],
              "sensitivity_tail": None}
    result, seen = _joint(monkeypatch, _joint_outcome(winner))
    layout = result["layout"]
    assert result["status"] == "completed" and "message" not in result
    assert layout["candidateBankIndices"] == [1, 5, 9, 3]            # rows of the template's bank
    assert layout["electrodeVertexIndices"] == [101, 105, 109, 103]
    assert layout["xyzMm"] == np.arange(30.).reshape(10, 3)[[1, 5, 9, 3]].tolist()
    assert layout["regionIndices"] == [0, 0, 1, 1] and layout["centerVertexIndices"] == [0, 1]
    assert result["diagnostics"]["search_stop"] == {"work_units": 5, "work_budget_units": 12_000_000,
                                                    "budget_reached": False, "deadline_reached": False,
                                                    "time_limit_seconds": 135}
    assert result["diagnostics"]["center_combinations"] == [[0, 1]]
    assert result["metrics"]["field_relative"] == .7 and result["geometry"]["minimum_chord_distance_mm"] == 5.5
    assert result["provenance"]["shared_search"]["template_minimum_spacing_mm"] == 5.5
    assert seen["center_tuples_exhaustive"] is True and seen["objective_mode"] == "field"


@pytest.mark.parametrize("certified, message", [(False, "本次搜索预算内未找到每个设计头模均满足4毫米间距的4点布局。"),
                                                (True, "已穷举当前候选网格，未找到每个设计头模均满足4毫米间距的4点布局。")])
def test_a_joint_search_without_a_layout_says_whether_it_proved_there_is_none(monkeypatch, certified, message):
    result, _ = _joint(monkeypatch, _joint_outcome(None, certified))
    assert (result["status"], result["layout"], result["metrics"], result["geometry"]) == ("no_layout", None, None, None)
    assert result["message"] == message
    selection = result["diagnostics"]["center_selection"]
    assert result["provenance"]["center_selection"] is selection
    assert ("infeasibility_certified" in selection, "point_packings_exhausted" in selection) == (certified, certified)
    assert result["diagnostics"]["search_stop"]["time_limit_seconds"] == 135
