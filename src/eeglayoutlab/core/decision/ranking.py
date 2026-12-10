"""Pareto ranking of points: dominance, non-dominated fronts and the order of ranked rows.

Numbers only. A point holds one value per objective, and each objective is maximized (``'max'``) or minimized
(``'min'``); two values within ``TIE`` of each other are equal. Nothing here knows what an objective measures or
which results may be compared with which: those rules are ``decision.eligibility``. The operations and their order
are those of ``webapp/lib/pareto.ts`` (``dominates``, ``paretoRanks`` and the row order of ``paretoAnalysis``), so a
ranking is the interface's.
"""
from __future__ import annotations

from typing import Any, Sequence

from ...compat.jssort import array_sort

__all__ = ['TIE', 'dominates', 'pareto_ranks', 'ranked_rows']

# Two objective values closer than this are a tie.
TIE = 1e-12


def dominates(a: Sequence[float], b: Sequence[float], directions: Sequence[str]) -> bool:
    """``dominates(a, b, directions)``: ties within ``TIE`` are equal."""
    better = False
    for k in range(len(a)):
        gain = (a[k] - b[k]) if directions[k] == 'max' else (b[k] - a[k])
        if gain < -TIE:
            return False
        if gain > TIE:
            better = True
    return better


def pareto_ranks(points: Sequence[Sequence[float]], directions: Sequence[str]) -> dict[str, list[int]]:
    """``paretoRanks(points, directions)``: 1-based non-dominated front rank and dominating count per point."""
    n = len(points)
    dominated_by = [0] * n
    dominating: list[list[int]] = [[] for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j and dominates(points[i], points[j], directions):
                dominating[i].append(j)
                dominated_by[j] += 1
    rank = [0] * n
    remaining = list(dominated_by)
    front = [i for i, count in enumerate(remaining) if count == 0]
    current = 1
    while front:
        nxt: list[int] = []
        for i in front:
            rank[i] = current
            for j in dominating[i]:
                remaining[j] -= 1
                if remaining[j] == 0:
                    nxt.append(j)
        front = nxt
        current += 1
    return {'rank': rank, 'dominatedBy': dominated_by}


def ranked_rows(items: Sequence[Any], points: Sequence[Sequence[float]], directions: Sequence[str]) -> list[dict[str, Any]]:
    """One row ``{item, values, rank, dominated_by}`` per point, by rank and within a rank by the first objective,
    best first. The sort is V8's (``compat/jssort.py``), so rows that tie keep the order they came in."""
    ranks_info = pareto_ranks(points, directions)
    ranks = ranks_info['rank']
    dom_by = ranks_info['dominatedBy']
    first_dir = -1.0 if directions[0] == 'max' else 1.0
    unsorted_rows = [
        {
            'item': item,
            'values': points[i],
            'rank': ranks[i],
            'dominated_by': dom_by[i],
        }
        for i, item in enumerate(items)
    ]

    def _cmp(a: dict[str, Any], b: dict[str, Any]) -> float:
        diff = a['rank'] - b['rank']
        if diff != 0:
            return float(diff)
        return first_dir * (a['values'][0] - b['values'][0])

    return array_sort(unsorted_rows, _cmp)
