"""The files of a layout, in and out: the design that ``eeglayoutlab design`` builds from coordinate files, and the
files that ``eeglayoutlab export`` writes for a design or a search run. The command line (``cli/science.py``) and
the Python interface (``api.py``) both call these; each keeps its own reading of files and options and its own
messages for them.

The module is outside the layers of the science (tests/cli/test_package_layers.py): the SVG export draws with
``figures``, which no layer imports, and no worker imports this module. It imports nothing of the service (``jobs``,
``server``, ``cli``) and no ``json``: a run file is read with ``schemas.jsjson``.
"""
from __future__ import annotations

import os
import re
from typing import Any, Callable, Optional, Sequence

from .adapters.formats.bids_electrodes import (
    REGION_DESCRIPTION, SPARSE_REGION_DESCRIPTION, bids_needs_mni_surface, export_mni_bids_electrodes,
)
from .adapters.formats.design_file import parse_design
from .adapters.model_data import verified_surface
from .core import pareto
from .core.geometry.electrode_design import validate_design
from .figures.layout import plot_figure_spacing, plot_figure_svg, validate_layout_plot
from .schemas import jsjson
from .workflows.coordinates import (
    export_bids_electrodes, export_eeglab_sfp, export_mne_elc, parse_bids_electrodes, parse_electrode_labels,
    parse_montage_file,
)

__all__ = ['EXPORT_FORMATS', 'read_layout', 'exportable_layout', 'export_layout']

EXPORT_FORMATS = ('bids', 'mni', 'mne', 'eeglab', 'svg')
_SEARCH_ELECTRODE_COUNTS = frozenset({8, 12, 16, 24, 32, 48, 64})

Layout = tuple[dict[str, Any], bool, Optional[str]]


def _trim_start(text: str) -> str:
    i = 0
    while i < len(text) and text[i] in jsjson.JS_TRIM:
        i += 1
    return text[i:]


def _run_version(value: dict) -> bool:
    """``value`` (an object) names a version of a run file that is read (``core.pareto.RUN_SCHEMAS``, looked up when
    a file is read)."""
    return isinstance(value.get('schema'), str) and value['schema'] in pareto.RUN_SCHEMAS


def read_layout(paths: Sequence[str], read: Callable[[str], dict[str, str]], *, name: Optional[str] = None,
                region_count: Optional[int] = None, unit: Optional[str] = None,
                root: Optional[str] = None) -> dict[str, Any]:
    """``designFrom`` of ``webapp/scripts/eeglayoutlab.mjs``: the ``eeg-electrode-design/1`` of ``paths``, each read
    by ``read(path)`` as ``{name, text}``.

    One ``.elc`` or ``.sfp`` montage is placed on Ernie; one JSON file is a design, or a completed search run; one
    text starting with ``#`` is a design table (named after the file); any other single file is a list of electrode
    names; several files are the BIDS files of one recording (MNI coordinates through the verified surface). A
    non-empty ``name`` replaces the design's name. ``region_count`` and ``unit`` are the checked options of the
    imports, ``root`` the resolved scientific root."""

    def named(design: dict[str, Any]) -> dict[str, Any]:
        return validate_design({**design, 'name': name} if name else design)

    if len(paths) == 1 and re.search(r'\.(elc|sfp)$', paths[0], re.IGNORECASE):
        surface = verified_surface(root=root)
        return named(parse_montage_file(read(paths[0]), surface, region_count=region_count, unit=unit, root=root))

    if len(paths) == 1:
        file = read(paths[0])
        trimmed = _trim_start(file['text'])
        if trimmed.startswith('{'):
            value = jsjson.parse(trimmed)
            if isinstance(value, dict) and _run_version(value) and value.get('service') == 'radius-search':
                request = value.get('request') or {}
                result = value.get('result') or {}
                if result.get('status') != 'completed':
                    raise ValueError('the search found no layout')
                reg_str = jsjson.number_to_string(request['region_count'])
                rad_str = jsjson.number_to_string(request['radius_mm'])
                return named({
                    'schema': 'eeg-electrode-design/1',
                    'coordinate_system': 'ernie_native_mm',
                    'unit': 'mm',
                    'name': f"search {reg_str} regions, {rad_str} mm, {request['mode']}",
                    'xyz_mm': result['layout']['xyzMm'],
                    'region_indices': result['layout']['regionIndices'],
                })
            return named(parse_design(file['text']))
        if trimmed.startswith('#'):
            stem = re.sub(r'\.json$', '', os.path.basename(paths[0]), flags=re.IGNORECASE)
            return named(parse_design(file['text'], stem))
        return named(parse_electrode_labels(file, region_count=region_count, root=root))

    coordinate_files = [read(path) for path in paths]
    if not bids_needs_mni_surface(coordinate_files):
        return named(parse_bids_electrodes(coordinate_files, None, region_count=region_count, root=root))
    return named(parse_bids_electrodes(coordinate_files, verified_surface(root=root),
                                       region_count=region_count, root=root))


def exportable_layout(raw: Any) -> Layout:
    """``(design, strict 64-point design, region description)`` of an 8–64-point ``eeg-electrode-design/1`` or a
    completed 8–64-channel ``radius-search`` run, checked. A design of fewer than 64 points (plan 0005 slice 3) is
    exported as a search run of that size is, with the region description of any allocation."""
    if isinstance(raw, dict) and _run_version(raw) and raw.get('service') == 'radius-search':
        request = raw.get('request') if isinstance(raw.get('request'), dict) else {}
        result = raw.get('result') if isinstance(raw.get('result'), dict) else {}
        if result.get('status') != 'completed':
            raise ValueError('the search found no layout')
        layout = result.get('layout') if isinstance(result.get('layout'), dict) else {}
        xyz_mm = layout.get('xyzMm')
        region_indices = layout.get('regionIndices')
        plot = validate_layout_plot({'xyz_mm': xyz_mm, 'region_indices': region_indices})
        total = len(plot['xyz_mm'])
        if total not in _SEARCH_ELECTRODE_COUNTS:
            raise ValueError('search layout electrode count must be 8, 12, 16, 24, 32, 48 or 64')
        reg_num = request.get('region_count')
        if not jsjson.is_integer(reg_num):
            raise ValueError('search request is missing region_count')
        r = int(float(reg_num))
        regs = [int(float(v)) for v in plot['region_indices']]
        if len(set(regs)) != r:
            raise ValueError('search layout region indices do not match request region_count')
        counts = [regs.count(k) for k in range(r)]
        is_adaptive = request.get('allocation_mode') == 'adaptive'
        if is_adaptive:
            if r < 2 or any(c < 4 for c in counts):
                raise ValueError('adaptive search layout requires at least 2 regions and 4 electrodes per region')
        else:
            if total < 2 * r:
                raise ValueError('balanced search layout requires at least 2 electrodes per region')
            expected = [total // r + (1 if k < total % r else 0) for k in range(r)]
            if sorted(counts, reverse=True) != expected:
                raise ValueError('balanced search layout region counts must split evenly')
        reg_str = jsjson.number_to_string(request['region_count'])
        rad_str = jsjson.number_to_string(request['radius_mm'])
        mode_str = str(request.get('mode', ''))
        doc: dict[str, Any] = {
            'schema': 'eeg-electrode-design/1',
            'coordinate_system': 'ernie_native_mm',
            'unit': 'mm',
            'name': f'search {reg_str} regions, {rad_str} mm, {mode_str}'[:100],
            'xyz_mm': [[float(v) for v in pt] for pt in plot['xyz_mm']],
            'region_indices': regs,
        }
        if total == 64 and not is_adaptive:
            return validate_design(doc), True, REGION_DESCRIPTION
        return doc, False, SPARSE_REGION_DESCRIPTION
    design = validate_design(raw)
    if len(design['xyz_mm']) < 64:
        # An imported K-point design keeps its source's region description, so its BIDS export reads back (slice 4).
        return design, False, None if 'source_metadata' in design else SPARSE_REGION_DESCRIPTION
    return design, True, REGION_DESCRIPTION


def export_layout(layout: Layout, fmt: str, *, labels: Optional[bool] = None,
                  root: Optional[str] = None) -> list[dict[str, str]]:
    """``exportFiles`` of ``webapp/scripts/eeglayoutlab.mjs`` for ``layout`` (``exportable_layout``'s result): the
    files of ``fmt`` (``EXPORT_FORMATS``) as ``[{name, text}]``. The SVG figure shows electrode names when
    ``labels`` is true (``None``: when ``figures.layout.plot_figure_spacing`` of the design is 16 or more)."""
    design, is_strict_64, reg_desc = layout
    if fmt == 'bids':
        return export_bids_electrodes(
            design,
            root=root,
            validate=is_strict_64,
            region_description=None if is_strict_64 else reg_desc,
        )
    if fmt == 'mni':
        return export_mni_bids_electrodes(
            design,
            verified_surface(root=root),
            validate=is_strict_64,
            region_description=None if is_strict_64 else reg_desc,
        )
    if fmt == 'mne':
        return [export_mne_elc(design, root=root, validate=is_strict_64)]
    if fmt == 'eeglab':
        return [export_eeglab_sfp(design, root=root, validate=is_strict_64)]
    if fmt == 'svg':
        count = max(design['region_indices']) + 1
        total = len(design['xyz_mm'])
        show_names = plot_figure_spacing(design, root=root) >= 16.0 if labels is None else labels
        svg = plot_figure_svg(
            design,
            {
                'title': design['name'],
                'subtitle': f"{total} electrodes · {count} region{'s' if count > 1 else ''} · Ernie template head",
                'region': lambda index, *_rest: f'Region {index + 1}',
                'caption': [
                    'Head frame from the Ernie template landmarks NAS, LPA and RPA (x toward RPA, y toward NAS); '
                    'azimuthal equidistant projection by angle from the vertical axis.',
                    'The circle is the NAS–LPA–RPA plane; electrodes below it lie outside. Positions are design '
                    'positions on the template head, not measured positions.',
                ],
            },
            labels=show_names,
            root=root,
        )
        return [{'name': 'layout.svg', 'text': svg}]
    raise ValueError('format must be bids, mni, mne, eeglab or svg')
