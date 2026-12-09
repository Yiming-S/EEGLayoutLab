"""A Pareto comparison: the eligibility rules, then the ranking (``paretoAnalysis`` of ``webapp/lib/pareto.ts``)."""
from __future__ import annotations

from typing import Any, Sequence

from .eligibility import chosen_objectives, complete_items
from .ranking import ranked_rows

__all__ = ['pareto_analysis']


def pareto_analysis(items: Sequence[dict[str, Any]], objectives: Sequence[str]) -> dict[str, Any]:
    """``paretoAnalysis(items, objectives)``: the chosen objectives, the ranked rows of the items that have every one
    of them, and the items left out."""
    chosen = chosen_objectives(objectives)
    complete, excluded = complete_items(items, objectives)
    points = [[float(entry['values'][oid]) for oid in objectives] for entry in complete]
    rows = ranked_rows([entry['item'] for entry in complete], points, [obj['direction'] for obj in chosen])
    return {'objectives': chosen, 'rows': rows, 'excluded': excluded}
