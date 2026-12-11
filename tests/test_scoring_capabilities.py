"""What a scoring engine offers a search (``eeglayoutlab.core.metrics.scoring``), checked against what the engines do.

- Every objective that ``PRUNING_BOUNDS`` lists has a bound that holds for the objective as it is computed, and its
  pruned moves are the best moves of a full enumeration on problems small enough to enumerate. An objective that is
  not listed has no pruned moves: the engine refuses it, and ``require_scoring`` refuses a search that asks for them.
- Every incremental score is the score of the same layout from scratch.
- A search starts only with an engine that scores its objective: the joint search's engine scores the field
  objective alone, and the search refuses the others before it scores anything.
"""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from eeglayoutlab.core.metrics import layout_search_metrics, scoring  # noqa: E402
from eeglayoutlab.core.metrics.layout_search_metrics import LayoutSearchMetrics, combine_search_objective  # noqa: E402
from eeglayoutlab.workflows.local_radius_compute import bounded_radius_search  # noqa: E402
from eeglayoutlab.core.metrics.scoring import (IncrementalScorer, LayoutScorer, PRUNING_BOUNDS, PrunedScorer,  # noqa: E402
                                 ScoringCapabilities, capabilities, pruning_assumptions_hold, require_scoring)
from eeglayoutlab.workflows.shared_radius_search import MaximinFieldEngine  # noqa: E402

COUNT = 12


def _engine(seed, points=40, sources=60):
    rng = np.random.default_rng(seed)
    bank = rng.normal(size=(points + 64, 10)) @ rng.normal(size=(10, sources)) + .05 * rng.normal(size=(points + 64, sources))
    return LayoutSearchMetrics(bank, bank[points:], rng.uniform(.2, 2, sources)), points


def _objective(engine, layout, mode):
    state = engine.make_state(layout, count=COUNT)
    return combine_search_objective(state.field_relative, engine.sensitivity_tail(layout, count=COUNT),
                                    state.information_relative, objective_mode=mode)


def test_the_engines_declare_what_they_offer():
    engine, _ = _engine(1)
    offered = capabilities(engine)
    assert offered == ScoringCapabilities(("min", "composite", "field"), True, ("min", "composite"), engine.has_nonlocal_margin)
    assert offered.objectives == scoring.OBJECTIVES and offered.pruned_objectives == tuple(PRUNING_BOUNDS)
    joint = MaximinFieldEngine([engine, _engine(2)[0]])
    assert capabilities(joint) == ScoringCapabilities(("field",), True, (), False)
    for scorer in (engine, joint):
        assert isinstance(scorer, LayoutScorer) and isinstance(scorer, IncrementalScorer)
    assert isinstance(engine, PrunedScorer) and not isinstance(joint, PrunedScorer)
    with pytest.raises(TypeError, match="declares no scoring capabilities"):
        capabilities(object())

    class Undeclared:
        scoring_capabilities = ("field",)
    with pytest.raises(TypeError, match="must be a ScoringCapabilities"):
        capabilities(Undeclared())


def test_a_search_is_refused_an_objective_or_a_bound_its_engine_does_not_have(monkeypatch):
    engine, _ = _engine(3)
    joint = MaximinFieldEngine([engine, _engine(4)[0]])
    for mode in ("min", "composite"):
        assert require_scoring(engine, mode, pruned=True) == capabilities(engine)
        with pytest.raises(ValueError, match=f"does not score objective_mode '{mode}'"):
            require_scoring(joint, mode, pruned=True)
    assert require_scoring(engine, "field", pruned=False) == capabilities(engine)
    assert require_scoring(joint, "field", pruned=False) == capabilities(joint)
    for scorer in (engine, joint):  # the field objective has no bound: every candidate is scored
        with pytest.raises(ValueError, match="No proved pruning bound for objective_mode 'field'"):
            require_scoring(scorer, "field", pruned=True)
    with pytest.raises(ValueError, match="does not score objective_mode 'other'"):
        require_scoring(engine, "other", pruned=False)
    # The search asks before it scores anything: the joint engine has no amplitude objective.
    with pytest.raises(ValueError, match="does not score objective_mode 'min'"):
        bounded_radius_search(None, joint, (), 1, objective_mode="min")
    # A weight that makes the composite fall when the amplitude tail rises breaks its bound, and the search stops.
    assert pruning_assumptions_hold("min") and pruning_assumptions_hold("composite")
    assert not pruning_assumptions_hold("field") and not pruning_assumptions_hold("other")
    monkeypatch.setattr(layout_search_metrics, "COMPOSITE_WEIGHTS", (-0.1, 0.8, 0.3))  # the engine's own weights
    assert not pruning_assumptions_hold("composite")
    with pytest.raises(ValueError, match="pruning bound of objective_mode 'composite' no longer holds"):
        require_scoring(engine, "composite", pruned=True)
    assert require_scoring(engine, "min", pruned=True) == capabilities(engine)


@pytest.mark.parametrize("mode", sorted(PRUNING_BOUNDS))
def test_each_listed_bound_holds_for_the_objective_as_it_is_computed(mode):
    """The two steps of ``PRUNING_BOUNDS[mode].bound``: the objective is at most its value with f for min(f, s), and
    it never falls when s rises (so an upper bound of s gives an upper bound of the objective)."""
    rng = np.random.default_rng(11)
    f, s, i = rng.uniform(-.2, 1.2, 4000), rng.uniform(-.2, 1.2, 4000), rng.uniform(0, 1.2, 4000)
    value = combine_search_objective(f, s, i, objective_mode=mode)
    with_field = combine_search_objective(f, np.maximum(f, s), i, objective_mode=mode)  # min(f, max(f, s)) = f
    assert np.all(value <= with_field + 1e-15)
    raised = combine_search_objective(f, s + rng.uniform(0, .5, 4000), i, objective_mode=mode)
    assert np.all(value <= raised + 1e-15)
    if mode == "composite":
        w_min, w_field, w_info = layout_search_metrics.COMPOSITE_WEIGHTS
        np.testing.assert_allclose(with_field, (w_min + w_field) * f + w_info * i, rtol=0, atol=1e-15)
    assert PRUNING_BOUNDS[mode].objective == mode and PRUNING_BOUNDS[mode].assumes


@pytest.mark.parametrize("mode", sorted(PRUNING_BOUNDS))
def test_pruned_moves_are_the_best_moves_of_the_full_enumeration(mode):
    engine, points = _engine(21)
    rng = np.random.default_rng(22)
    checked = 0
    for trial in range(8):
        layout = rng.choice(points, COUNT, replace=False)
        state = engine.make_state(layout, count=COUNT)
        position = int(trial % COUNT)
        pool = np.setdiff1d(np.arange(points), layout)
        scores = {}
        for candidate in pool:
            moved = layout.copy()
            moved[position] = candidate
            scores[int(candidate)] = _objective(engine, moved, mode)
        current = _objective(engine, layout, mode)
        best = max(scores, key=lambda candidate: (scores[candidate], -candidate))
        for floor in (current, -1.0, scores[best] + 1e-6):
            found = engine.best_pruned_exchange(state, position, pool, objective_floor=floor, tol=1e-9, objective_mode=mode)
            if scores[best] > floor + 1e-9:
                assert found.best_candidate == best
                assert found.objective == pytest.approx(scores[best], rel=0, abs=1e-10)
                checked += 1
            else:
                assert found.best_candidate is None
        # An addition to the layout without one electrode: the same best move, from a partial state.
        partial = engine.make_partial_state(np.delete(layout, position))
        added = engine.best_pruned_addition(partial, pool, objective_floor=-1.0, tol=0.0, objective_mode=mode)
        assert added.best_candidate == best and added.objective == pytest.approx(scores[best], rel=0, abs=1e-10)
    assert checked >= 8


@pytest.mark.parametrize("mode", ["field", "other"])
def test_an_objective_without_a_bound_has_no_pruned_moves(mode):
    engine, points = _engine(31)
    layout = np.arange(COUNT)
    state = engine.make_state(layout, count=COUNT)
    assert mode not in PRUNING_BOUNDS
    with pytest.raises(ValueError, match="Unsupported objective_mode"):
        engine.best_pruned_exchange(state, 0, np.arange(COUNT, points), objective_floor=-1.0, objective_mode=mode)
    with pytest.raises(ValueError, match="Unsupported objective_mode"):
        engine.best_pruned_addition(engine.make_partial_state(layout[1:]), np.arange(COUNT, points), objective_mode=mode)


def test_incremental_scores_are_the_scores_from_scratch():
    first, points = _engine(41)
    second, _ = _engine(42)
    joint = MaximinFieldEngine([first, second])
    rng = np.random.default_rng(43)
    for trial in range(6):
        layout = rng.choice(points, COUNT, replace=False)
        position = int(trial % COUNT)
        pool = np.setdiff1d(np.arange(points), layout)
        for engine in (first, joint):
            state = engine.make_state(layout, count=COUNT)
            exchanged = engine.score_exchanges(state, position, pool)
            added = engine.score_additions(engine.make_partial_state(np.delete(layout, position)), pool)
            for column, candidate in enumerate(exchanged.candidate_indices):
                moved = layout.copy()
                moved[position] = candidate
                direct = engine.make_state(moved, count=COUNT).field_relative
                assert exchanged.field_relative[column] == pytest.approx(direct, rel=0, abs=1e-10)
                assert added.field_relative[column] == pytest.approx(direct, rel=0, abs=1e-10)
        # The joint score is the lowest of the heads', candidate by candidate.
        heads = [engine.score_exchanges(engine.make_state(layout, count=COUNT), position, pool).field_relative
                 for engine in (first, second)]
        np.testing.assert_array_equal(joint.score_exchanges(joint.make_state(layout, count=COUNT), position, pool).field_relative,
                                      np.minimum(*heads))
