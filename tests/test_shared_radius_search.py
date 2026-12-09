import numpy as np
import pytest

from compact_eeg.layout_search_metrics import LayoutSearchMetrics
from compact_eeg.workflows.shared_radius_search import MaximinFieldEngine, split_request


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
