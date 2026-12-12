import types

import numpy as np
import pytest

from eeglayoutlab.adapters import code_identity
from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics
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
