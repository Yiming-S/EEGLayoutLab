"""The values that pass between a use case and the core, each with one meaning (phase 4 plan, slice 8).

A use case puts one of these together or receives one; the kernels keep taking arrays. The classes are frozen,
check shape and dtype when they are made and hold arrays as given: nothing is copied, converted or scanned.
This module imports numpy and nothing of the project.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple, Optional

import numpy as np

__all__ = ['BankLayout', 'FieldRetention', 'SearchOutcome', 'SearchStop']


@dataclass(frozen=True, eq=False)
class BankLayout:
    """A layout as rows of the candidate bank a search ran on, in the layout's order.

    ``rows[i]`` is the row of electrode ``i`` in that bank: the bank of the template head, or the smaller bank a
    head search or a joint search derives from it (the use case that derived it maps the rows back).
    ``regions[i]`` is the index of the electrode's region among the domain's regions and ``centers[r]`` the scalp
    vertex at the centre of region ``r``. The order is the layout's: the noise of a localization and the
    identifier of a layout follow it.
    """
    rows: np.ndarray
    regions: np.ndarray
    centers: tuple

    def __post_init__(self):
        for name in ('rows', 'regions'):
            value = getattr(self, name)
            if not isinstance(value, np.ndarray) or value.dtype != np.int64 or value.ndim != 1:
                raise TypeError(f'{name} of a layout is a vector of int64')
        if self.rows.shape != self.regions.shape:
            raise ValueError('a layout has one region for each row')
        if not isinstance(self.centers, tuple) or not all(type(center) is int for center in self.centers):
            raise TypeError('the centres of a layout are a tuple of vertex indices')
        if self.rows.size and (self.rows.min() < 0 or len(np.unique(self.rows)) != self.rows.size):
            raise ValueError('the rows of a layout are distinct rows of its bank')
        if self.regions.size and (self.regions.min() < 0 or self.regions.max() >= len(self.centers)):
            raise ValueError('each electrode of a layout is in one of its regions')


@dataclass(frozen=True)
class SearchStop:
    """Where a search stood when it ended and what ended it.

    ``work_units`` is the work done, ``work_budget_units`` the budget (``None``: none). ``budget_reached`` says
    that a check found the budget reached, ``deadline_reached`` that a check found the clock past the deadline;
    with neither the search ran to its end. Only a search the clock stopped depends on the machine it ran on.
    """
    work_units: int
    work_budget_units: Optional[int]
    budget_reached: bool
    deadline_reached: bool

    def __post_init__(self):
        if type(self.budget_reached) is not bool or type(self.deadline_reached) is not bool:
            raise TypeError('what ended a search is two booleans')

    def json(self, *, time_limit_seconds=None) -> dict:
        """The member ``search_stop`` of a search's diagnostics, in its order: this is its only writer. A use
        case that ran the search under a time limit adds the limit, a member of the run like the elapsed time."""
        stop = {'work_units': self.work_units, 'work_budget_units': self.work_budget_units,
                'budget_reached': self.budget_reached, 'deadline_reached': self.deadline_reached}
        if time_limit_seconds is not None:
            stop['time_limit_seconds'] = time_limit_seconds
        return stop


@dataclass(frozen=True, eq=False)
class SearchOutcome:
    """What a search hands back to the use case that ran it.

    ``layout`` is the layout found, or ``None``; ``winner`` the search's final snapshot of it (the dictionary the
    domain validates and a result keeps as ``diagnostics.final``) and ``sensitivity_tail`` its tail as the search
    scored it (``None`` where the engine has none). ``infeasibility_certified`` says that the search proved there
    is no layout, which it can only without one. ``diagnostics`` is the record a result keeps; its ``search_stop``
    is ``stop.json()`` and its ``infeasibility_certified`` this value.
    """
    layout: Optional[BankLayout]
    winner: Optional[dict]
    sensitivity_tail: Optional[float]
    stop: SearchStop
    infeasibility_certified: bool
    diagnostics: dict

    def __post_init__(self):
        if (self.layout is None) != (self.winner is None):
            raise ValueError('a search has a layout and its snapshot, or neither')
        if type(self.infeasibility_certified) is not bool or (self.infeasibility_certified and self.layout is not None):
            raise ValueError('only a search without a layout can have proved that there is none')
        if self.diagnostics.get('search_stop') != self.stop.json():
            raise ValueError("the diagnostics of a search hold its stop as 'search_stop'")
        if bool(self.diagnostics.get('infeasibility_certified')) != self.infeasibility_certified:
            raise ValueError("the diagnostics of a search hold its proof as 'infeasibility_certified'")


class FieldRetention(NamedTuple):
    """The explained energies of a mismatch evaluation: the candidate's, the reference layout's under the same
    mismatch, and their ratio."""
    relative: float
    candidate: float
    reference: float
