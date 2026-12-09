"""Decisions over evaluated layouts: which results may be compared, and how they rank.

- ``ranking``: the mathematics (dominance, non-dominated fronts, the order of ranked rows).
- ``eligibility``: the rules (the objectives and their directions, the group a record is compared in, the standard64
  reference, seed runs that are one alternative, the items that have every chosen objective).
- ``analysis``: a comparison, the rules first and the ranking after.

Records are read and reports written elsewhere (``core.pareto``).
"""
from .analysis import pareto_analysis
from .eligibility import (DEFAULT_OBJECTIVES, OBJECTIVE_IDS, PARETO_OBJECTIVES, PARETO_REFERENCE, aggregate_seeds,
                          chosen_objectives, comparison_group, complete_items, is_finite_number,
                          is_standard64_reference, score_head, seed_group, seed_index_of)
from .ranking import TIE, dominates, pareto_ranks, ranked_rows

__all__ = [
    'TIE', 'dominates', 'pareto_ranks', 'ranked_rows',
    'PARETO_OBJECTIVES', 'DEFAULT_OBJECTIVES', 'OBJECTIVE_IDS', 'PARETO_REFERENCE', 'is_finite_number', 'score_head',
    'comparison_group', 'is_standard64_reference', 'seed_group', 'seed_index_of', 'aggregate_seeds',
    'chosen_objectives', 'complete_items', 'pareto_analysis',
]
