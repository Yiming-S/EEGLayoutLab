"""JavaScript's absent value and its truthiness, for reading a request's members as the interface reads them.

A member that is absent is ``UNDEFINED``, which is not ``None`` (JavaScript's ``null``); ``js_truthy`` is
``Boolean(value)``. There is one ``UNDEFINED`` for the task system, the file formats and the command line:
``eeglayoutlab.jobs.identity`` gives this object and this function under its own name, as before the two moved
here. ``eeglayoutlab.schemas.projects`` has an ``UNDEFINED`` of its own, another object, for project files.

The class keeps its name and its ``repr``: ``core`` recognises an absent value by them (``core.jsmath``,
``core.geometry.personalization``, ``core.geometry.sizing``), whichever of the two objects it is given.

Standard library only, so a file format can read a request without importing the task system.
"""
from __future__ import annotations

import math
from typing import Any

__all__ = ['UNDEFINED', 'js_truthy']


class _Undefined:
    """JavaScript ``undefined``: a member that is absent, which is not ``null``."""

    def __repr__(self) -> str:
        return 'undefined'


UNDEFINED = _Undefined()


def js_truthy(value: Any) -> bool:
    """JavaScript truthiness: ``{}`` and ``[]`` are true; only ``undefined``, ``null``, ``false``, ``0``, ``NaN``
    and ``''`` are false (Python's ``bool({})`` is ``False``)."""
    if value is None or value is UNDEFINED or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0 and not math.isnan(value)
    if isinstance(value, str):
        return value != ''
    return True
