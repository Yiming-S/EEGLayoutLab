"""The files of a layout, in and out: the design that ``eeglayoutlab design`` builds from coordinate files, and the
files that ``eeglayoutlab export`` writes for a design or a search run. The command line (``cli/science.py``) and
the Python interface (``api.py``) both call these; each keeps its own reading of options and its own messages for
them. ``read_layout`` reads the files with ``read_coordinate_file`` (the built-in readers' limit counted in bytes, a
BOM removed: D1, plan 0007, slice 7) unless its caller gives its own reading.

The module is outside the layers of the science (tests/cli/test_package_layers.py): the SVG export draws with
``figures``, which no layer imports, and no worker imports this module. It imports nothing of the service (``jobs``,
``server``, ``cli``) and no ``json``: a run file is read with ``schemas.jsjson``.

**Coordinate-format plugins** (plan 0006, slice 10; design 0006, sections 5 and 8). A plugin reads and writes text in
its worker (``workers.coordinate_format``) or in the Python interface's process; the host's part is here, the same for
the command line, the Python interface and the routes:

- ``read_input_files``: the command line's and the Python interface's reading of the input, its count checked first
  and each file read at most ``PLUGIN_FILE_BYTES`` and one byte, so that a larger one (a pipe, a device) is refused,
  not read whole.
- ``decoded_files``: the input as bytes. At most ``PLUGIN_FILES`` files of at most ``PLUGIN_FILE_BYTES`` bytes each,
  named as a file of ``source_metadata`` is (not blank, no directory, at most 200 UTF-16 units), names distinct. Each
  file's SHA-256 is of its exact bytes; its text is the bytes decoded as strict UTF-8, with one leading BOM removed and
  its line endings kept.
- ``design_from_points``: a reader's points through the imports' own steps: 8 to 64 electrodes whose names keep the
  design's rules (``validate_design``'s: not blank, at most 128 UTF-16 units, no control character), checked before
  the registration, which names a point it refuses, so that a name the design would refuse is never shown; names
  distinct in ASCII lower case; the unit converted to millimetres, a head frame registered onto Ernie's scalp by its
  landmarks and projected onto it (``workflows.coordinates.place_on_ernie``), Ernie's native frame kept; the reader's
  regions, or balanced regions of ``region_count``; and the design checked (``validate_design``). Its ``source_metadata`` is an
  ``electrode-coordinate-source/4``: the files' names and SHA-256, the frame and regions, and the plugin (its name,
  identity entry and canonical options), outside every key.
- ``checked_writer_files``: a writer's files, checked before anything is written, returned or offered for download:
  1 to ``PLUGIN_FILES`` files of at most ``PLUGIN_FILE_BYTES`` bytes of UTF-8 each, each name a plain basename of 1 to
  ``PLUGIN_NAME_BYTES`` bytes of well-formed UTF-8, with no separator (``/``, ``\\``), no control character (C0, DEL,
  C1) and no direction mark, embedding, override or isolate (so that a name is shown as it is saved), no ``..``, no
  leading dot and no white space at either end (a name refused is refused in the words of the first rule it breaks),
  and names distinct as a case-insensitive file system that ignores normalization (APFS) compares them
  (``writer_name_key``: full case folding of the canonical decomposition, then NFC, so that ``ẞ``, ``ß`` and ``ss``,
  ``ς`` and ``σ``, or Greek letters with diacritics composed or not, are one name), so that such a file system writes
  each.
"""
from __future__ import annotations

import hashlib
import os
import re
import unicodedata
from typing import Any, Callable, Mapping, Optional, Sequence

from .adapters.formats.bids_electrodes import (
    PAIR_ERROR, REGION_DESCRIPTION, SPARSE_REGION_DESCRIPTION, bids_needs_mni_surface, export_mni_bids_electrodes,
)
from .adapters.formats.design_file import parse_design
from .adapters.model_data import verified_surface
from .core import pareto
from .core.coordinate_source import EXTENSION_FORMAT, validate_coordinate_source
from .core.geometry.electrode_design import _has_name_control, _names_message, _utf16_codes, validate_design
from .core.geometry.registration import UNIT_MM, imported_regions
from .figures.layout import plot_figure_spacing, plot_figure_svg, validate_layout_plot
from .schemas import jsjson
from .workflows.coordinates import (
    export_bids_electrodes, export_eeglab_sfp, export_mne_elc, parse_bids_electrodes, parse_electrode_labels,
    parse_montage_file, place_on_ernie,
)

__all__ = ['EXPORT_FORMATS', 'COORDINATE_FILE_BYTES', 'read_coordinate_file', 'read_layout', 'exportable_layout',
           'export_layout', 'PLUGIN_FILES', 'PLUGIN_FILE_BYTES', 'PLUGIN_NAME_BYTES', 'read_input_files',
           'decoded_files', 'design_from_points', 'writer_name_key', 'checked_writer_files']

EXPORT_FORMATS = ('bids', 'mni', 'mne', 'eeglab', 'svg')
_SEARCH_ELECTRODE_COUNTS = frozenset({8, 12, 16, 24, 32, 48, 64})

# The largest coordinate file the built-in readers read, in bytes (``read_coordinate_file``), and each reader's
# refusal of a larger one, in its own words (``bids_electrodes``, ``montage_files``).
COORDINATE_FILE_BYTES = 65536
_MONTAGE_TOO_LARGE = '电极坐标文件不超过64 KB。'
_LABELS_TOO_LARGE = '请选择不超过64 KB的.tsv、.csv或.txt电极名称文件。'
_BOM = '\ufeff'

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


def read_coordinate_file(path: str, *, too_large: str = _MONTAGE_TOO_LARGE,
                         whole_design: bool = False) -> dict[str, str]:
    """``{name, text}`` of the input file ``path`` of a built-in reader (named by its base name), the limit counted
    in the file's bytes (D1): at most ``COORDINATE_FILE_BYTES`` and one byte are read, so that a larger file is
    refused (``ValueError(too_large)``) without its being read whole. The bytes are decoded as strict UTF-8 (a
    ``UnicodeDecodeError``, a ``ValueError``, otherwise), one leading BOM is removed, and CRLF and a lone CR become
    LF, so that the readers see the text ``Path.read_text`` gave them. With ``whole_design``, a larger file whose text
    starts, after white space, with ``{`` or ``#`` (a design, a design table or a search run, which have no limit) is
    read whole."""
    with open(path, 'rb') as stream:
        data = stream.read(COORDINATE_FILE_BYTES + 1)
        if len(data) > COORDINATE_FILE_BYTES:
            if not whole_design or _trim_start(data.decode('utf-8', 'ignore'))[:1] not in ('{', '#'):
                raise ValueError(too_large)
            data += stream.read()
    text = data.decode('utf-8')
    if text.startswith(_BOM):
        text = text[1:]
    return {'name': os.path.basename(path), 'text': text.replace('\r\n', '\n').replace('\r', '\n')}


def _run_parts(value: dict) -> tuple[dict, dict]:
    """The ``request`` and ``result`` of a run, each ``{}`` when it is no object."""
    request, result = value.get('request'), value.get('result')
    return request if isinstance(request, dict) else {}, result if isinstance(result, dict) else {}


def _request_number(request: dict, name: str) -> str:
    """The text of the search request's number ``name`` (JavaScript's ``String(n)``); ``ValueError`` naming the
    member when the request has no number there (T39)."""
    value = request.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'search request is missing {name}')
    return jsjson.number_to_string(value)


def read_layout(paths: Sequence[str], read: Optional[Callable[[str], dict[str, str]]] = None, *,
                name: Optional[str] = None, region_count: Optional[int] = None, unit: Optional[str] = None,
                root: Optional[str] = None) -> dict[str, Any]:
    """``designFrom`` of ``webapp/scripts/eeglayoutlab.mjs``: the ``eeg-electrode-design/1`` of ``paths``, each read
    as ``{name, text}`` by ``read_coordinate_file``, with the refusal of a file over the limit in its reader's words
    (``read(path)`` instead when it is given).

    One ``.elc`` or ``.sfp`` montage is placed on Ernie; one JSON file is a design, or a completed search run; one
    text starting with ``#`` is a design table (named after the file); any other single file is a list of electrode
    names; several files are the BIDS files of one recording (MNI coordinates through the verified surface). A
    non-empty ``name`` replaces the design's name. ``region_count`` and ``unit`` are the checked options of the
    imports, ``root`` the resolved scientific root."""

    def named(design: dict[str, Any]) -> dict[str, Any]:
        return validate_design({**design, 'name': name} if name else design)

    def text_of(path: str, too_large: str, whole_design: bool = False) -> dict[str, str]:
        if read is not None:
            return read(path)
        return read_coordinate_file(path, too_large=too_large, whole_design=whole_design)

    if len(paths) == 1 and re.search(r'\.(elc|sfp)$', paths[0], re.IGNORECASE):
        surface = verified_surface(root=root)
        return named(parse_montage_file(text_of(paths[0], _MONTAGE_TOO_LARGE), surface, region_count=region_count,
                                        unit=unit, root=root))

    if len(paths) == 1:
        file = text_of(paths[0], _LABELS_TOO_LARGE, whole_design=True)
        trimmed = _trim_start(file['text'])
        if trimmed.startswith('{'):
            value = jsjson.parse(trimmed)
            if isinstance(value, dict) and _run_version(value) and value.get('service') == 'radius-search':
                # Each member read is checked, so that a run without one is refused naming it (T39).
                request, result = _run_parts(value)
                if result.get('status') != 'completed':
                    raise ValueError('the search found no layout')
                reg_str = _request_number(request, 'region_count')
                rad_str = _request_number(request, 'radius_mm')
                if 'mode' not in request:
                    raise ValueError('search request is missing mode')
                layout = result.get('layout')
                if not isinstance(layout, dict):
                    raise ValueError('search result is missing layout')
                for member in ('xyzMm', 'regionIndices'):
                    if member not in layout:
                        raise ValueError(f'search layout is missing {member}')
                return named({
                    'schema': 'eeg-electrode-design/1',
                    'coordinate_system': 'ernie_native_mm',
                    'unit': 'mm',
                    'name': f"search {reg_str} regions, {rad_str} mm, {request['mode']}",
                    'xyz_mm': layout['xyzMm'],
                    'region_indices': layout['regionIndices'],
                })
            return named(parse_design(file['text']))
        if trimmed.startswith('#'):
            stem = re.sub(r'\.json$', '', os.path.basename(paths[0]), flags=re.IGNORECASE)
            return named(parse_design(file['text'], stem))
        return named(parse_electrode_labels(file, region_count=region_count, root=root))

    coordinate_files = [text_of(path, PAIR_ERROR) for path in paths]
    if not bids_needs_mni_surface(coordinate_files):
        return named(parse_bids_electrodes(coordinate_files, None, region_count=region_count, root=root))
    return named(parse_bids_electrodes(coordinate_files, verified_surface(root=root),
                                       region_count=region_count, root=root))


def exportable_layout(raw: Any) -> Layout:
    """``(design, strict 64-point design, region description)`` of an 8–64-point ``eeg-electrode-design/1`` or a
    completed 8–64-channel ``radius-search`` run, checked. A design of fewer than 64 points (plan 0005 slice 3) is
    exported as a search run of that size is, with the region description of any allocation."""
    if isinstance(raw, dict) and _run_version(raw) and raw.get('service') == 'radius-search':
        request, result = _run_parts(raw)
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
        reg_str = jsjson.number_to_string(reg_num)
        rad_str = _request_number(request, 'radius_mm')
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


# --- Coordinate-format plugins (plan 0006, slice 10) ----------------------------------------------------------------

PLUGIN_FILES = 16
PLUGIN_FILE_BYTES = 65536
PLUGIN_NAME_BYTES = 255
PLUGIN_FRAME = 'format plugin head frame'
PLUGIN_NATIVE_DESCRIPTION = "Ernie native frame in millimetres, as the format plugin read it."
PLUGIN_REGION_DESCRIPTION = 'Zero-based EEGLayoutLab regions, as the format plugin read them.'


def _control(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def _input_name(name: Any) -> bool:
    """A file name as ``source_metadata`` records one: text of at most 200 UTF-16 units, not blank, without a control
    character or a directory."""
    return (isinstance(name, str) and 0 < len(name.encode('utf-16-le', 'surrogatepass')) // 2 <= 200
            and bool(jsjson.js_trim(name)) and not _control(name) and '/' not in name and '\\' not in name
            and name not in ('.', '..'))


def read_input_files(paths: Sequence[str]) -> list[tuple[str, bytes]]:
    """``(name, bytes)`` of the input files ``paths`` (each named by its base name), as the command line and the
    Python interface read them for a reader: their count checked first, then each file read at most
    ``PLUGIN_FILE_BYTES`` and one byte, so that ``decoded_files`` refuses a larger one without its being read whole
    (a pipe or a device need never end)."""
    if not 0 < len(paths) <= PLUGIN_FILES:
        raise ValueError(f'格式插件一次读取1–{PLUGIN_FILES}个文件。')
    out = []
    for path in paths:
        with open(path, 'rb') as stream:
            out.append((os.path.basename(path), stream.read(PLUGIN_FILE_BYTES + 1)))
    return out


def decoded_files(items: Sequence[tuple[str, bytes]]) -> list[dict[str, str]]:
    """``[{name, text, sha256}]`` of the input files ``items`` (``(name, bytes)``, in their order), as the module's
    "Coordinate-format plugins" says; ``ValueError`` names the first file refused."""
    if not 0 < len(items) <= PLUGIN_FILES:
        raise ValueError(f'格式插件一次读取1–{PLUGIN_FILES}个文件。')
    seen: set[str] = set()
    out = []
    for name, data in items:
        if not _input_name(name):
            raise ValueError('文件名须为不含目录的文本（至多200个字符）。')
        if name in seen:
            raise ValueError(f'文件名{name}重复。')
        seen.add(name)
        if len(data) > PLUGIN_FILE_BYTES:
            raise ValueError(f'{name}超过{PLUGIN_FILE_BYTES // 1024} KB。')
        try:
            text = bytes(data).decode('utf-8')
        except UnicodeDecodeError:
            raise ValueError(f'{name}不是UTF-8文本。') from None
        out.append({'name': name, 'text': text[1:] if text.startswith(_BOM) else text,
                    'sha256': hashlib.sha256(bytes(data)).hexdigest()})
    return out


def design_from_points(points: Mapping[str, Any], files: Sequence[Mapping[str, str]], extension: Mapping[str, Any], *,
                       name: Optional[str] = None, region_count: Optional[int] = None,
                       root: Optional[str] = None) -> dict[str, Any]:
    """The ``eeg-electrode-design/1`` of a reader's ``points`` (``{names, xyz, unit, frame, landmarks, regions}``, as
    the format worker answers them) read from ``files`` (``decoded_files``'), by the plugin ``extension`` (``{id,
    entry, code_sha256, identity_sha256, options}``), as the module's "Coordinate-format plugins" says. A non-empty
    ``name`` replaces the design's name (the first file's, without its suffix); ``region_count`` (1, 2, 3, 4 or 6)
    gives balanced regions to points without their own. ``ValueError`` with the imports' messages."""
    names, xyz = list(points['names']), points['xyz']
    if not 8 <= len(xyz) <= 64:
        raise ValueError(f'坐标导入需要8–64个电极；格式插件读出了{len(xyz)}个电极。')
    # The design's own rules for names (``validate_design``), before the registration, which names the point it
    # refuses: a name the design would refuse (a control character, a terminal escape, a long text) is never shown.
    if any(not isinstance(label, str) or not jsjson.js_trim(label) or len(_utf16_codes(label)) > 128
           or _has_name_control(label) for label in names):
        raise ValueError(_names_message(len(xyz)))
    if len({_ascii_lower(label) for label in names}) != len(names):
        raise ValueError('电极名称不能重复。')
    scale = UNIT_MM[points['unit']]
    in_mm = [[float(value) * scale for value in point] for point in xyz]
    if points['frame'] == 'head':
        marks = {mark: [float(value) * scale for value in points['landmarks'][mark]] for mark in ('NAS', 'LPA', 'RPA')}
        placed = place_on_ernie(in_mm, marks, verified_surface(root=root),
                                {'coordinate_system': PLUGIN_FRAME, 'unit': points['unit'], 'landmark_source': 'file',
                                 'names': names}, root=root)
        placed_xyz, conversion, description = placed['xyz'], placed['conversion'], placed['description']
    else:
        placed_xyz, conversion, description = in_mm, None, PLUGIN_NATIVE_DESCRIPTION
    regions = imported_regions(placed_xyz, points.get('regions'), region_count, PLUGIN_REGION_DESCRIPTION)
    source = validate_coordinate_source({
        'schema': 'electrode-coordinate-source/4',
        'format': EXTENSION_FORMAT,
        'files': [{'name': file['name'], 'sha256': file['sha256']} for file in files],
        'coordinate_system': 'ernie_native_mm',
        'unit': 'mm',
        'coordinate_system_description': description,
        'region_index_base': 0,
        'region_description': regions['region_description'],
        'conversion': conversion,
        'region_assignment': regions['region_assignment'],
        'extension': {'id': extension['id'], 'entry': extension['entry'], 'code_sha256': extension['code_sha256'],
                      'identity_sha256': extension['identity_sha256'], 'options': extension['options']},
    })
    stem = re.sub(r'\.[^.]+$', '', files[0]['name']) or files[0]['name']
    design = validate_design({
        'schema': 'eeg-electrode-design/1',
        'coordinate_system': 'ernie_native_mm',
        'unit': 'mm',
        'name': stem,
        'electrode_names': names,
        'xyz_mm': placed_xyz,
        'region_indices': regions['region_indices'],
        'source_metadata': source,
    })
    return validate_design({**design, 'name': name}) if name else design


def _ascii_lower(text: str) -> str:
    return ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in text)


# The direction marks, embeddings, overrides and isolates, with which a name would be shown otherwise than saved
# ("a\u202etxt.exe").
_DIRECTION = frozenset(chr(code) for code in (0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)))

# Why a writer's file name is refused, each rule in its own words, in the order they are checked
# (``_writer_name_problem``; the page's ``writerNameProblem``, ``webapp/lib/coordinate-plugins.ts``).
_NAME_REFUSALS = {
    'empty': '格式插件写出的文件名无效：须为非空文本。',
    'utf8': '格式插件写出的文件名无效：不是UTF-8文本。',
    'long': f'格式插件写出的文件名无效：超过{PLUGIN_NAME_BYTES}字节（UTF-8）。',
    'control': '格式插件写出的文件名无效：含控制字符。',
    'direction': '格式插件写出的文件名无效：含方向标记、嵌入、覆盖或隔离字符。',
    'unassigned': '格式插件写出的文件名无效：含本机 Unicode 版本尚未分配的字符。',
    'separator': '格式插件写出的文件名无效：不能含斜杠或反斜杠。',
    'dots': '格式插件写出的文件名无效：不能含“..”。',
    'dot': '格式插件写出的文件名无效：不能以点开头。',
    'space': '格式插件写出的文件名无效：不能以空白开头或结尾。',
}


def writer_name_key(name: str) -> str:
    """The key under which two writer names are one file on a case-insensitive file system that ignores
    normalization (APFS): the full case folding of the name's canonical decomposition, recomposed (NFC). Two names
    share a key exactly when they are canonical caseless matches (Unicode D145): ``ẞ``, ``ß`` and ``ss``, ``ς`` and
    ``σ``, ``ΐ`` and ``Ϊ́`` fold together, dotless ``ı`` and ``i`` do not (only the Turkic folding joins them). The
    page's ``writerNameKey`` (``webapp/lib/coordinate-plugins.ts``) gives the same keys. A name with a character
    this Python does not assign is refused before its key is formed (``_NAME_REFUSALS['unassigned']``)."""
    return unicodedata.normalize('NFC', unicodedata.normalize('NFD', name).casefold())


def _writer_name_problem(name: Any) -> str:
    """Why ``name`` is not a writer's file name, the first rule it breaks in ``_NAME_REFUSALS``' order; ``''`` if it
    is one."""
    if not isinstance(name, str) or not name:
        return _NAME_REFUSALS['empty']
    try:
        size = len(name.encode('utf-8'))
    except UnicodeEncodeError:
        return _NAME_REFUSALS['utf8']
    if size > PLUGIN_NAME_BYTES:
        return _NAME_REFUSALS['long']
    if any(ord(c) < 32 or 127 <= ord(c) < 160 for c in name):
        return _NAME_REFUSALS['control']
    if not _DIRECTION.isdisjoint(name):
        return _NAME_REFUSALS['direction']
    if any(unicodedata.category(c) == 'Cn' for c in name):
        # A character this Python's Unicode does not assign folds to itself (``writer_name_key``), so a newer
        # Unicode may make it one file with another name. Unicode's stability policies keep the folding of assigned
        # characters, so refusing these is enough (plan 0007, slice 4).
        return _NAME_REFUSALS['unassigned']
    if '/' in name or '\\' in name:
        return _NAME_REFUSALS['separator']
    if '..' in name:
        return _NAME_REFUSALS['dots']
    if name.startswith('.'):
        return _NAME_REFUSALS['dot']
    if name != jsjson.js_trim(name):
        return _NAME_REFUSALS['space']
    return ''


def checked_writer_files(files: Any) -> list[dict[str, str]]:
    """A writer's files ``[{name, text}]``, checked as the module's "Coordinate-format plugins" says, before anything
    is written, returned or offered; ``ValueError`` otherwise (its message names no file the plugin gave, and says
    which rule a name breaks)."""
    if not isinstance(files, list) or not 0 < len(files) <= PLUGIN_FILES:
        raise ValueError(f'格式插件须写出1–{PLUGIN_FILES}个文件。')
    seen: set[str] = set()
    out = []
    for item in files:
        if not isinstance(item, dict) or set(item) != {'name', 'text'} or not isinstance(item['text'], str):
            raise ValueError('格式插件写出的文件无效。')
        problem = _writer_name_problem(item['name'])
        if problem:
            raise ValueError(problem)
        folded = writer_name_key(item['name'])
        if folded in seen:
            raise ValueError('格式插件写出的文件名重复（不区分大小写）。')
        seen.add(folded)
        try:
            size = len(item['text'].encode('utf-8'))
        except UnicodeEncodeError:
            raise ValueError('格式插件写出的文件不是UTF-8文本。') from None
        if size > PLUGIN_FILE_BYTES:
            raise ValueError(f'格式插件写出的文件超过{PLUGIN_FILE_BYTES // 1024} KB。')
        out.append({'name': item['name'], 'text': item['text']})
    return out
