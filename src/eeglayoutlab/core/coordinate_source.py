"""Pure-Python port of ``webapp/contracts/coordinate-source.mjs`` (no Pydantic dependency).

Used by ``eeglayoutlab design`` and ``eeglayoutlab export`` so those commands run without the ``[service]`` extra.

``electrode-coordinate-source/4`` (plan 0006, slice 10) records a conversion by a coordinate-format plugin: the input
files by name and the SHA-256 of their exact bytes (``files``), the frame and regions as ``/3`` has them (a head frame
registered by its landmarks, or Ernie's native frame with ``conversion`` null), and the plugin (``extension``): its
name, its identity entry with ``code_sha256`` and ``identity_sha256``, and its canonical options. Its checks are of
shape and bounds alone (the digests are the host's when it writes them), the same here, in ``schemas.coordinate_source``
and in the web app's contract. The identity entry is checked by its own rules (``adapters.extensions.identity``), with
one bound for the whole (``_ENTRY_UNITS``), so that whatever an entry holds, ``/4`` holds. A number is read as
JavaScript holds it (``jsjson.to_number``): one beyond a double is infinite, so refused, never an ``OverflowError``.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from ..schemas import jsjson

__all__ = [
    'MNI_COORDINATE_SYSTEMS', 'LABEL_CAP', 'MNI_IMPORT_LIMIT_MM',
    'HEAD_REGISTRATION_METHOD', 'HEAD_REGISTRATION_LIMIT_MM', 'MONTAGE_FORMATS', 'EXTENSION_FORMAT',
    'SOURCE_FILES_LIMIT', 'validate_coordinate_source', 'coordinate_source_files',
]

_COMMON = (
    'schema', 'format', 'electrodes_file', 'coordsystem_file', 'coordinate_system',
    'unit', 'coordinate_system_description', 'region_index_base', 'region_description',
)
_CONVERSION_FIELDS = ('method', 'mapping_id', 'input_coordinate_system', 'input_unit', 'max_surface_distance_mm')
MNI_COORDINATE_SYSTEMS = (
    'MNI152NLin6Asym', 'MNI152NLin6Sym', 'MNI152Lin', 'MNI152NLin2009aAsym', 'MNI152NLin2009aSym',
    'MNI152NLin2009bAsym', 'MNI152NLin2009bSym', 'MNI152NLin2009cAsym', 'MNI152NLin2009cSym',
    'MNI305', 'MNIColin27', 'IXI549Space', 'ICBM452AirSpace', 'ICBM452Warp5Space',
)
LABEL_CAP = 'EEG10-20_extended_SPM12'
MNI_IMPORT_LIMIT_MM = 10
HEAD_REGISTRATION_METHOD = 'head-landmarks-surface/1'
HEAD_REGISTRATION_LIMIT_MM = 10
MONTAGE_FORMATS = ('mne-elc/1', 'eeglab-sfp/1')
_HEAD_CONVERSION_FIELDS = (
    'method', 'mapping_id', 'input_coordinate_system', 'input_unit', 'landmark_source',
    'scale', 'rotation_deg', 'max_landmark_residual_mm', 'max_surface_distance_mm', 'iterations',
)
_HEX64 = re.compile(r'^[0-9a-f]{64}$')
# ``/4`` (plan 0006, slice 10): a conversion by a coordinate-format plugin.
EXTENSION_FORMAT = 'extension/1'
SOURCE_FILES_LIMIT = 16
_V4_FIELDS = ('schema', 'format', 'files', 'coordinate_system', 'unit', 'coordinate_system_description',
              'region_index_base', 'region_description', 'conversion', 'region_assignment', 'extension')
_EXTENSION_FIELDS = ('id', 'entry', 'code_sha256', 'identity_sha256', 'options')
_ENTRY_FIELDS = ('distribution', 'version', 'entry_point', 'code', 'distributions', 'declaration_sha256')
_PLUGIN_NAME = re.compile(r'[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+')
_OPTION_NAME = re.compile(r'[a-z][a-z0-9_]*')
# Bounds of what ``/4`` records of a plugin (its name and options as the declaration checks bound them).
_NAME_CHARACTERS = 64
_OPTIONS = 16
_OPTION_TEXT = 256
# A plugin's identity entry as ``/4`` holds it: by the entry's own rules (``adapters.extensions.identity._checked``,
# which the core does not import): a normalized distribution name, a nonempty well-formed version, an entry point
# ``module:attribute``, one or more modules or resources of that distribution with their SHA-256, other distributions
# by their normalized names with nonempty well-formed values. No string of it has a length of its own; its names and
# values hold at most ``_ENTRY_UNITS`` UTF-16 units in all, more than an entry from a probe, whose answer is at most
# 64 MiB of UTF-8 (``jobs.extensions``), can hold.
_ENTRY_UNITS = 64 << 20
_IDENTIFIER = r'[A-Za-z_][A-Za-z0-9_]*'
_MODULE = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_ENTRY_POINT = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*:{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_DISTRIBUTION = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
# A resource's path below its distribution's name: printable ASCII without a backslash, parts neither empty nor
# ``.`` or ``..``.
_RESOURCE_PATH = re.compile(r'[ -\[\]-~]+')


def _utf16_codes(s: str) -> list[int]:
    data = s.encode('utf-16-le', errors='surrogatepass')
    return [data[i] | (data[i + 1] << 8) for i in range(0, len(data), 2)]


def _text(value: Any, max_len: int, multiline: bool = False) -> bool:
    if not isinstance(value, str):
        return False
    codes = _utf16_codes(value)
    if len(codes) > max_len or not jsjson.js_trim(value):
        return False
    for code in codes:
        if (code < 32 and not (multiline and code in (9, 10, 13))) or code == 127:
            return False
    return True


def _file_name(name: Any) -> bool:
    return _text(name, 200) and '/' not in name and '\\' not in name and name not in ('.', '..')


def _plain(value: Any) -> bool:
    return isinstance(value, dict)


def _keys_equal(value: dict, expected: tuple[str, ...]) -> bool:
    return sorted(value.keys()) == sorted(expected)


def _finite_in(value: Any, low: float, high: float) -> bool:
    if not jsjson.is_number(value):
        return False
    number = jsjson.to_number(value)
    return math.isfinite(number) and low <= number <= high


def _conversion_valid(value: Any, fmt: str) -> bool:
    if not _plain(value) or not _keys_equal(value, _CONVERSION_FIELDS):
        return False
    mapping_id = value.get('mapping_id')
    if not isinstance(mapping_id, str) or not _HEX64.match(mapping_id):
        return False
    if fmt == 'bids-electrodes/1':
        return (
            value.get('method') == 'ernie-mni-scalp/1'
            and value.get('input_coordinate_system') in MNI_COORDINATE_SYSTEMS
            and value.get('input_unit') == 'mm'
            and _finite_in(value.get('max_surface_distance_mm'), 0, MNI_IMPORT_LIMIT_MM)
        )
    return (
        value.get('method') == 'cap-labels/1'
        and value.get('input_coordinate_system') == LABEL_CAP
        and value.get('input_unit') is None
        and value.get('max_surface_distance_mm') is None
    )


def _head_conversion_valid(value: Any) -> bool:
    if not _plain(value) or not _keys_equal(value, _HEAD_CONVERSION_FIELDS):
        return False
    mapping_id = value.get('mapping_id')
    iterations = value.get('iterations')
    return (
        value.get('method') == HEAD_REGISTRATION_METHOD
        and isinstance(mapping_id, str)
        and bool(_HEX64.match(mapping_id))
        and _text(value.get('input_coordinate_system'), 64)
        and value.get('input_unit') in ('mm', 'cm', 'm')
        and value.get('landmark_source') in ('coordsystem', 'file')
        and _finite_in(value.get('scale'), 0.5, 2)
        and _finite_in(value.get('rotation_deg'), 0, 180)
        and _finite_in(value.get('max_landmark_residual_mm'), 0, 1000)
        and _finite_in(value.get('max_surface_distance_mm'), 0, HEAD_REGISTRATION_LIMIT_MM)
        and jsjson.is_integer(iterations)
        and 0 <= int(float(iterations)) <= 1000
    )


def _region_assignment_valid(value: Any) -> bool:
    if not _plain(value):
        return False
    if value.get('method') == 'file':
        return _keys_equal(value, ('method',))
    rc = value.get('region_count')
    return (
        value.get('method') == 'balanced-spatial/1'
        and _keys_equal(value, ('method', 'region_count'))
        and jsjson.is_integer(rc)
        and int(float(rc)) in (1, 2, 3, 4, 6)
    )


def _v3_valid(value: dict) -> bool:
    if not _keys_equal(value, (*_COMMON, 'conversion', 'region_assignment')):
        return False
    if not _region_assignment_valid(value.get('region_assignment')):
        return False
    fmt = value.get('format')
    montage = fmt in MONTAGE_FORMATS
    if not (montage or fmt in ('bids-electrodes/1', 'electrode-labels/1')):
        return False
    cs_ok = (value.get('coordsystem_file') is None
             if (montage or fmt == 'electrode-labels/1')
             else _file_name(value.get('coordsystem_file')))
    if not cs_ok:
        return False
    conv = value.get('conversion')
    if conv is None:
        return fmt != 'electrode-labels/1'
    if _plain(conv) and conv.get('method') == HEAD_REGISTRATION_METHOD:
        return fmt != 'electrode-labels/1' and _head_conversion_valid(conv)
    return (not montage) and _conversion_valid(conv, fmt)


def _same_zero(value: Any) -> bool:
    return jsjson.is_number(value) and jsjson.to_number(value) == 0.0


def _hex(value: Any) -> bool:
    return isinstance(value, str) and bool(_HEX64.match(value)) and len(value) == 64


def _well_formed(value: Any) -> bool:
    """A nonempty string without a lone surrogate."""
    if not isinstance(value, str) or not value:
        return False
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return True


def _units(value: str) -> int:
    return len(value.encode('utf-16-le', errors='surrogatepass')) // 2


def _resource(name: str, distribution: str) -> bool:
    head, separator, path = name.partition('/')
    return (head == distribution and bool(separator) and bool(_RESOURCE_PATH.fullmatch(path))
            and not any(part in ('', '.', '..') for part in path.split('/')))


def _entry_valid(value: Any) -> bool:
    """A plugin's identity entry, by the entry's own rules and one bound for the whole (``_ENTRY_UNITS``)."""
    if not _plain(value) or not _keys_equal(value, _ENTRY_FIELDS):
        return False
    distribution, version, target = value.get('distribution'), value.get('version'), value.get('entry_point')
    code, depends = value.get('code'), value.get('distributions')
    if not (isinstance(distribution, str) and _DISTRIBUTION.fullmatch(distribution) and _well_formed(version)
            and isinstance(target, str) and _ENTRY_POINT.fullmatch(target) and _hex(value.get('declaration_sha256'))
            and _plain(code) and len(code) > 0 and _plain(depends)):
        return False
    if not all(isinstance(name, str) and (_MODULE.fullmatch(name) or _resource(name, distribution)) and _hex(digest)
               for name, digest in code.items()):
        return False
    if not all(isinstance(name, str) and _DISTRIBUTION.fullmatch(name) and name != distribution and _well_formed(given)
               for name, given in depends.items()):
        return False
    units = (len(distribution) + _units(version) + len(target) + 64 + sum(len(name) + 64 for name in code)
             + sum(len(name) + _units(given) for name, given in depends.items()))
    return units <= _ENTRY_UNITS


def _option_value(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, str):
        return len(_utf16_codes(value)) <= _OPTION_TEXT
    return jsjson.is_number(value) and math.isfinite(jsjson.to_number(value))


def _extension_valid(value: Any) -> bool:
    """The plugin of a ``/4`` conversion: its name, entry, digests and canonical options."""
    if not _plain(value) or not _keys_equal(value, _EXTENSION_FIELDS):
        return False
    name, options = value.get('id'), value.get('options')
    return (
        isinstance(name, str) and len(name) <= _NAME_CHARACTERS and bool(_PLUGIN_NAME.fullmatch(name))
        and _entry_valid(value.get('entry'))
        and _hex(value.get('code_sha256')) and _hex(value.get('identity_sha256'))
        and _plain(options) and len(options) <= _OPTIONS
        and all(len(key) <= _NAME_CHARACTERS and _OPTION_NAME.fullmatch(key) and _option_value(item)
                for key, item in options.items())
    )


def _files_valid(value: Any) -> bool:
    """The input files of a ``/4`` conversion: 1 to ``SOURCE_FILES_LIMIT`` of ``{name, sha256}``, names distinct."""
    if not isinstance(value, list) or not 0 < len(value) <= SOURCE_FILES_LIMIT:
        return False
    if not all(_plain(item) and _keys_equal(item, ('name', 'sha256')) and _file_name(item.get('name'))
               and _hex(item.get('sha256')) for item in value):
        return False
    return len({item['name'] for item in value}) == len(value)


def _v4_valid(value: dict) -> bool:
    if not _keys_equal(value, _V4_FIELDS) or value.get('format') != EXTENSION_FORMAT:
        return False
    conv = value.get('conversion')
    return (
        _files_valid(value.get('files'))
        and (conv is None or _head_conversion_valid(conv))
        and _region_assignment_valid(value.get('region_assignment'))
        and _extension_valid(value.get('extension'))
    )


def validate_coordinate_source(value: Any) -> dict[str, Any]:
    """``validateCoordinateSource(value)``: raises ``ValueError('坐标来源说明格式无效')`` on invalid metadata."""
    if _plain(value) and value.get('schema') == 'electrode-coordinate-source/4':
        if (
            value.get('coordinate_system') != 'ernie_native_mm'
            or value.get('unit') != 'mm'
            or not _same_zero(value.get('region_index_base'))
            or not _text(value.get('coordinate_system_description'), 2048, True)
            or not _text(value.get('region_description'), 1024, True)
            or not _v4_valid(value)
        ):
            raise ValueError('坐标来源说明格式无效')
        out = copy.deepcopy(value)
        out['region_index_base'] = 0
        return out
    if _plain(value) and value.get('schema') == 'electrode-coordinate-source/3':
        if (
            value.get('coordinate_system') != 'ernie_native_mm'
            or value.get('unit') != 'mm'
            or not _same_zero(value.get('region_index_base'))
            or not _text(value.get('coordinate_system_description'), 2048, True)
            or not _text(value.get('region_description'), 1024, True)
            or not _file_name(value.get('electrodes_file'))
            or not _v3_valid(value)
        ):
            raise ValueError('坐标来源说明格式无效')
        out = dict(value)
        out['region_index_base'] = 0
        out['conversion'] = dict(value['conversion']) if value['conversion'] is not None else None
        out['region_assignment'] = dict(value['region_assignment'])
        return out
    v2 = _plain(value) and value.get('schema') == 'electrode-coordinate-source/2'
    if (
        not _plain(value)
        or not (v2 or value.get('schema') == 'electrode-coordinate-source/1')
        or not _keys_equal(value, (*_COMMON, 'conversion') if v2 else _COMMON)
        or not (value.get('format') == 'bids-electrodes/1' or (v2 and value.get('format') == 'electrode-labels/1'))
        or value.get('coordinate_system') != 'ernie_native_mm'
        or value.get('unit') != 'mm'
        or not _same_zero(value.get('region_index_base'))
        or not _text(value.get('coordinate_system_description'), 2048, True)
        or not _text(value.get('region_description'), 1024, True)
        or not _file_name(value.get('electrodes_file'))
        or not (value.get('coordsystem_file') is None if value.get('format') == 'electrode-labels/1'
                else _file_name(value.get('coordsystem_file')))
        or (v2 and not _conversion_valid(value.get('conversion'), value['format']))
    ):
        raise ValueError('坐标来源说明格式无效')
    out = dict(value)
    out['region_index_base'] = 0
    if v2:
        out['conversion'] = dict(value['conversion'])
    return out


def coordinate_source_files(source: dict[str, Any]) -> str:
    if source.get('schema') == 'electrode-coordinate-source/4':
        names = ' + '.join(item['name'] for item in source['files'])
        return f"{names} · {source['extension']['id']}"
    files = ' + '.join(x for x in (source.get('electrodes_file'), source.get('coordsystem_file')) if x)
    conv = source.get('conversion')
    return f"{files} · {conv['input_coordinate_system']} → Ernie" if conv else files
