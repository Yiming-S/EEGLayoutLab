"""The values that pass between a use case and the core, each with one meaning (phase 4 plan, slice 8).

A use case puts one of these together or receives one; the kernels keep taking arrays. The classes are frozen,
check shape and dtype when they are made and hold arrays as given: no array is copied or converted, and no field
is scanned (the K rows of a layout are checked to be distinct rows and its regions to have a centre each).
This module imports numpy and nothing of the project.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple, Optional

import numpy as np

__all__ = ['BankLayout', 'ElectrodeFields', 'FieldRetention', 'ForwardInput', 'SearchOutcome', 'SearchStop',
           'SourceSet']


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
    is no layout, which it can only without one. ``diagnostics`` is the record a result keeps; when the outcome is
    made its ``search_stop`` is ``stop.json()`` and its ``infeasibility_certified`` this value. The use case that
    ran the search then writes ``search_stop`` again with the run's time limit.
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


def _array(value, name, ndim, columns=None):
    if not isinstance(value, np.ndarray) or value.ndim != ndim or (columns is not None and value.shape[-1] != columns):
        shape = f'{ndim}-dimensional' if columns is None else f'N x {columns}'
        raise TypeError(f'{name} is an array, {shape}')


@dataclass(frozen=True, eq=False)
class SourceSet:
    """The sources that the columns of every field of one head stand for.

    A field has one column for each dictionary source and then, where it has them, one for each generation source.
    ``head_id`` names the head whose space the coordinates are in; ``None`` is the template head, in Ernie's native
    space. Coordinates are in millimetres. The weights are area weights as stored, with a data prior's gains
    applied where one is used; they are not normalized, each kernel does that itself.
    """
    head_id: Optional[str]
    dictionary_xyz_mm: np.ndarray
    generation_xyz_mm: np.ndarray
    dictionary_weights: np.ndarray
    generation_weights: np.ndarray

    def __post_init__(self):
        if self.head_id is not None and not isinstance(self.head_id, str):
            raise TypeError('a head is named by its identifier, the template by None')
        _array(self.dictionary_xyz_mm, 'the coordinates of the dictionary sources', 2, 3)
        _array(self.generation_xyz_mm, 'the coordinates of the generation sources', 2, 3)
        _array(self.dictionary_weights, 'the weights of the dictionary sources', 1)
        _array(self.generation_weights, 'the weights of the generation sources', 1)
        if len(self.dictionary_weights) != len(self.dictionary_xyz_mm) \
                or len(self.generation_weights) != len(self.generation_xyz_mm):
            raise ValueError('each source has one weight')


@dataclass(frozen=True, eq=False)
class ElectrodeFields:
    """The fields of the electrodes of one layout: row ``i`` is the electrode at ``xyz_mm[i]``.

    ``potentials`` holds raw potentials against the model's own reference node, in V/(A m), one column a source:
    the first ``dictionary_count`` columns are the dictionary's, any after them the generation sources'. Nothing
    is re-referenced here, since each kernel applies its own reference. ``xyz_mm`` is in the space of the head
    the fields were computed on. The rows are in the layout's order.
    """
    potentials: np.ndarray
    xyz_mm: np.ndarray
    dictionary_count: int

    def __post_init__(self):
        _array(self.potentials, 'the potentials of a layout', 2)
        if not np.issubdtype(self.potentials.dtype, np.floating):
            raise TypeError('the potentials of a layout are floating-point numbers')
        _array(self.xyz_mm, 'the coordinates of a layout', 2, 3)
        if len(self.xyz_mm) != len(self.potentials):
            raise ValueError('each electrode has one row of potentials')
        if type(self.dictionary_count) is not int or not 0 < self.dictionary_count <= self.potentials.shape[1]:
            raise ValueError('the dictionary is the first columns of a field')

    @property
    def dictionary(self) -> np.ndarray:
        """The columns of the dictionary sources: a view, as ``potentials[:, :n]`` is."""
        return self.potentials[:, :self.dictionary_count]

    @property
    def generation(self) -> np.ndarray:
        """The columns of the generation sources: a view, empty where the field has only the dictionary."""
        return self.potentials[:, self.dictionary_count:]


@dataclass(frozen=True, eq=False)
class ForwardInput:
    """What the scores of a layout on one head are computed from: the sources, the fields of the reference layout
    (64 electrodes in every protocol; the kernels that need that check it), and the fields of the layout or of a
    bank of candidates, all of one head and one source set."""
    sources: SourceSet
    reference: ElectrodeFields
    electrodes: ElectrodeFields

    def __post_init__(self):
        dictionary, generation = len(self.sources.dictionary_xyz_mm), len(self.sources.generation_xyz_mm)
        for fields in (self.reference, self.electrodes):
            if fields.dictionary_count != dictionary \
                    or fields.potentials.shape[1] not in (dictionary, dictionary + generation):
                raise ValueError('the columns of a field are the dictionary sources, or those and the generation sources')

    def with_electrodes(self, potentials, xyz_mm) -> 'ForwardInput':
        """The same sources and reference with other rows: a displaced or re-placed layout, the reference itself."""
        return ForwardInput(self.sources, self.reference,
                            ElectrodeFields(potentials, xyz_mm, self.reference.dictionary_count))

    def noise_kernel(self, kernel):
        """The spatial noise kernel an engine takes for these rows: the coordinates of the electrodes, those of
        the reference, then the kernel's own numbers; ``None`` without a kernel."""
        return None if kernel is None else (self.electrodes.xyz_mm, self.reference.xyz_mm, *kernel)


class FieldRetention(NamedTuple):
    """The explained energies of a mismatch evaluation: the candidate's, the reference layout's under the same
    mismatch, and their ratio."""
    relative: float
    candidate: float
    reference: float
