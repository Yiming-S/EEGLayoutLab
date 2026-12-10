"""What a scoring engine offers a layout search, and which objectives may use its accelerations.

A search can ask three things of an engine, each faster than the one before and each needing more to hold:

- the basic evaluation (``LayoutScorer``): the scores of a fixed layout, from its points alone;
- incremental scores (``IncrementalScorer``): the scores of every one-electrode exchange or addition, from a state
  the same engine made;
- pruned moves (``PrunedScorer``): the best exchange or addition without scoring every candidate exactly, by an
  upper bound of the objective.

The first is always enough. A bound belongs to one objective: ``PRUNING_BOUNDS`` names the objectives that have a
proved one, the bound and what it assumes, and ``pruning_assumptions_hold`` checks the assumptions that are numbers.
An objective without a bound is searched by scoring every candidate (``objective_mode="field"`` is), never with the
bound of another.

``capabilities`` says what an engine offers and ``require_scoring`` refuses a search that asks an engine for an
objective it does not score, or for pruned moves of an objective that has no proved bound or whose assumptions no
longer hold. An engine other than ``LayoutSearchMetrics`` declares ``scoring_capabilities`` itself.

Changing an objective, or adding one, therefore changes ``PRUNING_BOUNDS`` in the same change, and
``tests/test_scoring_capabilities.py`` compares the pruned moves of every objective listed here with the full
enumeration, and every incremental score with the score from scratch.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from . import layout_search_metrics
from .layout_search_metrics import LayoutSearchMetrics

__all__ = ["OBJECTIVES", "LayoutScorer", "IncrementalScorer", "PrunedScorer", "PruningBound", "PRUNING_BOUNDS",
           "pruning_assumptions_hold", "ScoringCapabilities", "capabilities", "require_scoring"]

# The search objectives (``layout_search_metrics.combine_search_objective`` and the field-only search).
OBJECTIVES = ("min", "composite", "field")


@runtime_checkable
class LayoutScorer(Protocol):
    """The basic evaluation: a state of a fixed layout scored from scratch, and its amplitude tail."""

    def make_state(self, indices: Any, *, snr_db: Any = 20, count: int = 64) -> Any: ...

    def sensitivity_tail(self, indices: Any, *, count: int = 64) -> Any: ...

    def diagonal_signal_power(self) -> Any: ...


@runtime_checkable
class IncrementalScorer(LayoutScorer, Protocol):
    """Scores of every one-electrode exchange or addition, from a state this engine made."""

    def make_partial_state(self, indices: Any, *, snr_db: Any = 20) -> Any: ...

    def score_exchanges(self, state: Any, position: Any, candidate_indices: Any) -> Any: ...

    def score_additions(self, state: Any, candidate_indices: Any) -> Any: ...


@runtime_checkable
class PrunedScorer(IncrementalScorer, Protocol):
    """The best exchange or addition by an upper bound of the objective, exact for the objectives it is proved for."""

    def best_pruned_exchange(self, state: Any, position: Any, candidate_indices: Any = None, *, objective_floor: Any,
                             objective_mode: str = "min") -> Any: ...

    def best_pruned_addition(self, partial_state: Any, candidate_indices: Any = None, *, objective_floor: Any = -1.0,
                             objective_mode: str = "min") -> Any: ...


@dataclass(frozen=True)
class PruningBound:
    """The upper bound that lets a search skip candidates under one objective, and what it assumes."""

    objective: str
    bound: str
    assumes: tuple[str, ...]


# f: field retention, s: amplitude lower-tail retention, i: information retention, s_ub >= s: the dual tail bound.
PRUNING_BOUNDS = {
    "min": PruningBound(
        "min", "min(f, s) <= f, then min(f, s) <= min(f, s_ub)",
        ("the objective never falls when s rises", "s_ub is an upper bound of s for the candidate")),
    "composite": PruningBound(
        "composite",
        "w_min*min(f, s) + w_field*f + w_info*i <= (w_min + w_field)*f + w_info*i, then the same with s_ub for s",
        ("w_min >= 0, so the objective never falls when s rises", "s_ub is an upper bound of s for the candidate")),
}


def pruning_assumptions_hold(objective_mode: str) -> bool:
    """Whether the numeric assumptions of ``objective_mode``'s bound hold for the constants in use. ``False`` for an
    objective without a bound."""
    if objective_mode == "min":
        return True
    if objective_mode == "composite":
        # The weights the engine's bound and ``combine_search_objective`` read, at the time of the call.
        weights = layout_search_metrics.COMPOSITE_WEIGHTS
        return len(weights) == 3 and float(weights[0]) >= 0
    return False


@dataclass(frozen=True)
class ScoringCapabilities:
    """What an engine offers a search."""

    objectives: tuple[str, ...]         # the objectives it scores a layout for
    incremental: bool                   # exchange and addition scores from its own states
    pruned_objectives: tuple[str, ...]  # the objectives whose best move it finds by a proved bound
    nonlocal_margin: bool               # the dictionary confusion margin of the composite search's shortlist


def capabilities(engine: Any) -> ScoringCapabilities:
    """``engine.scoring_capabilities`` when it declares them; ``LayoutSearchMetrics`` scores every objective,
    incrementally, with pruned moves for the objectives of ``PRUNING_BOUNDS``. Any other engine is refused."""
    declared = getattr(engine, "scoring_capabilities", None)
    if declared is not None:
        if not isinstance(declared, ScoringCapabilities):
            raise TypeError("scoring_capabilities must be a ScoringCapabilities")
        return declared
    if isinstance(engine, LayoutSearchMetrics):
        return ScoringCapabilities(OBJECTIVES, True, tuple(PRUNING_BOUNDS), bool(engine.has_nonlocal_margin))
    raise TypeError(f"{type(engine).__name__} declares no scoring capabilities (scoring_capabilities)")


def require_scoring(engine: Any, objective_mode: str, *, pruned: bool) -> ScoringCapabilities:
    """The capabilities of ``engine`` for a search under ``objective_mode``; ``pruned`` says the search will ask for
    pruned moves. ``ValueError`` when the engine does not score the objective, when it has no pruned moves for it, or
    when the objective's bound is missing or its assumptions no longer hold."""
    offered = capabilities(engine)
    if objective_mode not in offered.objectives:
        raise ValueError(f"The scoring engine does not score objective_mode {objective_mode!r}")
    if pruned:
        if objective_mode not in PRUNING_BOUNDS or objective_mode not in offered.pruned_objectives:
            raise ValueError(f"No proved pruning bound for objective_mode {objective_mode!r}: score every candidate")
        if not pruning_assumptions_hold(objective_mode):
            raise ValueError(f"The pruning bound of objective_mode {objective_mode!r} no longer holds: "
                             f"{'; '.join(PRUNING_BOUNDS[objective_mode].assumes)}")
    return offered
