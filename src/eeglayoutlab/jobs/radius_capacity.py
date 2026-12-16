"""How many electrodes the regions of a radius search can hold at its minimum spacing (plan 0005 slice 9).

``configs/radius_capacity.json`` (built by ``scripts/build_radius_capacity.py`` with
``eeglayoutlab.workflows.radius_capacity``) gives, for each region site (a preset mask code or a free mode), each
radius cap and each spacing of 6, 8, 10 and 12 mm, a ``lower`` count one region of that site can be built with and an
``upper`` count no region can exceed (``null`` when it is 64 or more). It names the digests of the root's bank and
surface-admission pointer files; it is used only while both match, and otherwise (or when it is missing or not in its
format) capacity is unavailable and nothing is refused. This module reads JSON only: the service never imports
the science (``eeglayoutlab.workflows.radius_capacity`` builds the table).

``assess(request, table)`` judges a canonical radius request, its sites in submitted (catalog) order, every region of
a free mode the mode's own, with ``K`` its ``electrode_count`` or 64:

- balanced: region ``i`` needs ``K // n``, plus one for the first ``K % n`` regions; ``refused`` when one needs more
  than its ``upper`` (the first gives the message), ``regions_fit`` when each needs at most its ``lower``;
- adaptive: ``refused`` when a region's ``upper`` is below 4 or the ``upper`` bounds, all known, add up to less than
  ``K``; ``regions_fit`` when every ``lower`` is at least 4 and they add up to ``K`` or more;
- otherwise ``uncertain``: the regions need more electrodes than the table's construction placed in them.

Only ``refused`` is a proof. ``regions_fit`` says that each region, on its own, has room for its share; it does not
promise that the search builds the layout. The bounds are per site: they cannot see that the regions keep the
spacing between them, that two regions of one site or of overlapping sites share one area, that the common radius
shrinks when regions would touch, or which centre tuples the search tries; and a ``lower`` may come from a smaller
radius or a wider spacing (the table's monotone closure). FL + FR at 60 mm and 10 mm with 64 electrodes needs 32 per
region and each region's ``lower`` is 32, yet the search's attempts place 32 in one region with at most 23 in the
other and it constructs no layout; PL + PL at 80 mm and 10 mm (``lower`` 41 each) constructs none either, its common
radius shrinking to 56 mm or less. Under either verdict the search may end without a layout, and its ``no_layout``
answer is no proof either.

A request without ``min_spacing_mm`` (4 mm) is never judged: its answer is unavailable, so no request of before is
refused. ``check(request, table)`` raises ``CapacityRefusal`` (a ``ValueError`` with status 400) with the refusal's
message and its ``reason`` (``CapacityRefusal.REASONS``); the queue calls it on a submission, after a lookup found nothing and before the queue's own admission, never
on a lookup, and the command line before it starts the worker.
"""
from __future__ import annotations

import hashlib
import os
from typing import Any, Optional

from ..schemas import jsjson

SCHEMA = 'eeglayoutlab-radius-capacity/1'
TABLE = 'configs/radius_capacity.json'
BANK_POINTER = 'results/v2/current_multiregion_bank.json'
ADMISSION_POINTER = 'results/v2/current_surface_admissibility.json'
DEFAULT_ELECTRODES = 64
MIN_ADAPTIVE_REGION_ELECTRODES = 4
VERDICTS = ('regions_fit', 'uncertain', 'refused')
_ADVICE = '（容量上界），本次需要{required}个。请增大半径、减少电极总数或减小间距。'

__all__ = ['SCHEMA', 'TABLE', 'VERDICTS', 'CapacityRefusal', 'region_message', 'each_region_message',
           'total_message', 'read_table', 'unavailable', 'assess', 'check', 'CapacityTable']


class CapacityRefusal(ValueError):
    """A search the capacity table refuses: answered 400 with ``message``. ``reason`` names the bound that refuses it
    (``REASONS``): ``region_capacity``, one region of a preset mask holds fewer electrodes than it needs;
    ``each_region_capacity``, each region of a free mode does; ``total_capacity``, the regions of an adaptive
    allocation together hold fewer than its electrodes. Public as ``eeglayoutlab.api.CapacityRefusal`` (plan 0007,
    S3); a pickle keeps ``reason`` and the message."""

    status = 400
    REASONS = ('region_capacity', 'each_region_capacity', 'total_capacity')

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason, self.message = reason, message

    def __reduce__(self) -> tuple:
        return type(self), (self.reason, self.message), self.__dict__


def region_message(spacing_mm: int, radius_mm: int, site: str, upper: int, required: int) -> str:
    """The refusal naming one preset region: at most ``upper`` electrodes there, ``required`` needed."""
    return (f'最小间距{spacing_mm} mm、半径{radius_mm} mm时，{site}区最多容纳{upper}个电极'
            + _ADVICE.format(required=required))


def each_region_message(spacing_mm: int, radius_mm: int, upper: int, required: int) -> str:
    """The refusal of a free mode, whose regions all have the mode's capacity."""
    return (f'最小间距{spacing_mm} mm、半径{radius_mm} mm时，每个区域最多容纳{upper}个电极'
            + _ADVICE.format(required=required))


def total_message(spacing_mm: int, radius_mm: int, upper: int, required: int) -> str:
    """The refusal of an adaptive allocation whose regions together hold fewer than its electrodes."""
    return (f'最小间距{spacing_mm} mm、半径{radius_mm} mm时，各区合计最多容纳{upper}个电极'
            + _ADVICE.format(required=required))


def _sha256(path: str) -> Optional[str]:
    try:
        with open(path, 'rb') as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return None


def _count(value: Any) -> bool:
    return not isinstance(value, bool) and jsjson.is_integer(value) and value >= 0


def _integers(table: dict) -> dict:
    """A well-formed table with its counts as ``int`` (``jsjson.parse`` reads every number as a JavaScript number)."""
    def counts(values: list) -> list:
        return [None if v is None else int(v) for v in values]
    spacings = counts(table['spacings_mm'])
    sites = {site: {str(s): {'lower': counts(cells[str(s)]['lower']), 'upper': counts(cells[str(s)]['upper'])}
                    for s in spacings}
             for site, cells in table['sites'].items()}
    return {**table, 'radii_mm': counts(table['radii_mm']), 'spacings_mm': spacings, 'sites': sites}


def _well_formed(table: Any) -> bool:
    if not isinstance(table, dict) or table.get('schema') != SCHEMA or not isinstance(table.get('bank'), dict):
        return False
    radii, spacings, sites = table.get('radii_mm'), table.get('spacings_mm'), table.get('sites')
    if not (isinstance(radii, list) and radii and all(_count(r) for r in radii)
            and isinstance(spacings, list) and all(_count(s) for s in spacings) and isinstance(sites, dict)):
        return False
    for site in sites.values():
        if not isinstance(site, dict):
            return False
        for spacing in spacings:
            cell = site.get(str(int(spacing)))
            if (not isinstance(cell, dict) or not isinstance(cell.get('lower'), list)
                    or not isinstance(cell.get('upper'), list) or len(cell['lower']) != len(radii)
                    or len(cell['upper']) != len(radii) or not all(_count(v) for v in cell['lower'])
                    or not all(v is None or _count(v) for v in cell['upper'])):
                return False
    return True


def read_table(root: str) -> Optional[dict]:
    """The capacity table of ``root`` when it is in its format and names the digests of the root's bank and
    surface-admission pointers, else ``None``."""
    from . import data_packages  # the table is a resource of the package; the pointers are files of the base package
    try:
        with open(data_packages.path(root, TABLE), encoding='utf-8') as handle:
            table = jsjson.parse(handle.read())
    except (OSError, ValueError):
        return None
    if not _well_formed(table):
        return None
    table = _integers(table)
    bank = table['bank']
    if (bank.get('pointer_sha256') != _sha256(data_packages.path(root, BANK_POINTER))
            or bank.get('admission_pointer_sha256') != _sha256(data_packages.path(root, ADMISSION_POINTER))):
        return None
    return table


def unavailable(request: Any) -> dict:
    """The answer when nothing is judged: a 4 mm request, or no table that matches the root."""
    spacing = request.get('min_spacing_mm') if isinstance(request, dict) else None
    radius = request.get('radius_mm') if isinstance(request, dict) else None
    return {'spacing_mm': 4 if spacing is None else spacing, 'radius_mm': radius, 'available': False,
            'verdict': None, 'message': None, 'regions': [], 'total': None}


def _sites(request: dict) -> list[str]:
    if request['mode'] == 'preset':
        return list(request['mask_codes'])
    return [request['mode']] * int(request['region_count'])


def assess(request: dict, table: Optional[dict]) -> dict:
    """The capacity answer of a canonical radius request (the endpoint's body): ``{spacing_mm, radius_mm,
    available, verdict, message, regions: [{site, required, lower, upper}], total: {required, lower, upper}}``,
    ``required`` of a region ``None`` under adaptive allocation."""
    return _assessed(request, table)[0]


def _assessed(request: dict, table: Optional[dict]) -> tuple[dict, Optional[str]]:
    """``assess``'s answer and, when it refuses, the refusal's reason (``CapacityRefusal.REASONS``), else ``None``.
    The reason is not a member of the answer, which is the endpoint's body."""
    spacing = request.get('min_spacing_mm')
    if spacing is None or table is None:
        return unavailable(request), None
    radius = int(request['radius_mm'])
    sites = _sites(request)
    try:
        index = table['radii_mm'].index(radius)
        cells = [table['sites'][site][str(spacing)] for site in sites]
    except (KeyError, ValueError):
        return unavailable(request), None
    lower = [cell['lower'][index] for cell in cells]
    upper = [cell['upper'][index] for cell in cells]
    total = int(request.get('electrode_count') or DEFAULT_ELECTRODES)
    regions = len(sites)
    preset = request['mode'] == 'preset'

    def refusal(i: int, required: int) -> tuple[str, str]:
        if preset:
            return 'region_capacity', region_message(spacing, radius, sites[i], upper[i], required)
        return 'each_region_capacity', each_region_message(spacing, radius, upper[i], required)

    reason: Optional[str] = None
    message = None
    if request.get('allocation_mode') == 'adaptive':
        required: list[Optional[int]] = [None] * regions
        short = next((i for i in range(regions)
                      if upper[i] is not None and upper[i] < MIN_ADAPTIVE_REGION_ELECTRODES), None)
        if short is not None:
            reason, message = refusal(short, MIN_ADAPTIVE_REGION_ELECTRODES)
        elif all(u is not None for u in upper) and sum(upper) < total:
            reason, message = 'total_capacity', total_message(spacing, radius, sum(upper), total)
        regions_fit = all(low >= MIN_ADAPTIVE_REGION_ELECTRODES for low in lower) and sum(lower) >= total
    else:
        quotient, remainder = divmod(total, regions)
        required = [quotient + int(i < remainder) for i in range(regions)]
        over = next((i for i in range(regions) if upper[i] is not None and required[i] > upper[i]), None)
        if over is not None:
            reason, message = refusal(over, required[over])
        regions_fit = all(need <= low for need, low in zip(required, lower))
    verdict = 'refused' if message is not None else 'regions_fit' if regions_fit else 'uncertain'
    return {'spacing_mm': spacing, 'radius_mm': radius, 'available': True, 'verdict': verdict, 'message': message,
            'regions': [{'site': site, 'required': need, 'lower': low, 'upper': up}
                        for site, need, low, up in zip(sites, required, lower, upper)],
            'total': {'required': total, 'lower': sum(lower),
                      'upper': None if any(u is None for u in upper) else sum(upper)}}, reason


def check(request: dict, table: Optional[dict]) -> None:
    """Raises ``CapacityRefusal`` when ``assess`` refuses ``request``; a 4 mm request is never refused."""
    if request.get('min_spacing_mm') is None:
        return
    answer, reason = _assessed(request, table)
    if answer['verdict'] == 'refused':
        raise CapacityRefusal(reason, answer['message'])


class CapacityTable:
    """The table of one root, read again for every question (three small files), so a rebuilt bank or table counts
    at once."""

    def __init__(self, root: str):
        self.root = root

    def assess(self, request: dict) -> dict:
        return assess(request, read_table(self.root) if request.get('min_spacing_mm') is not None else None)

    def check(self, request: dict) -> None:
        if request.get('min_spacing_mm') is not None:
            check(request, read_table(self.root))
