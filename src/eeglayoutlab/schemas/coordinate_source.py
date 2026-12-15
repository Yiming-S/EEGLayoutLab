"""``electrode-coordinate-source/1``, ``/2``, ``/3`` and ``/4`` (webapp/contracts/coordinate-source.mjs).

Where imported coordinates came from: the input files, their frame and, for converted inputs,
the mapping that produced the Ernie coordinates. It never enters a scientific request or cache
key, but it enters the identity of an electrode-name annotation, so its canonical value must
equal Node's byte for byte. Node returns shallow copies of the input, so the canonical value
keeps the input's key order, not the field order of these models.

``/4`` (plan 0006, slice 10) records a conversion by a coordinate-format plugin (``core.coordinate_source``, whose
checks of shape and bounds these models repeat): no Node normalizer had it. Its identity entry is checked by the
entry's own rules, with one bound for the whole (``ENTRY_UNITS``).
"""
from __future__ import annotations

import copy
import re
from typing import Annotated, Any, ClassVar, Literal, Optional, Union

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, PrivateAttr, TypeAdapter, model_validator

from . import jsjson
from .types import integer, js_integer, known_tag, number

__all__ = [
    'CoordinateSource', 'CoordinateSourceV1', 'CoordinateSourceV2', 'CoordinateSourceV3', 'CoordinateSourceV4',
    'SourceFile', 'PluginEntry', 'FormatExtension', 'MniConversion', 'LabelConversion', 'HeadRegistration', 'FileRegionAssignment', 'BalancedRegionAssignment',
    'canonical', 'normalize_coordinate_source', 'JS_TRIM', 'utf16_length',
    'MNI_COORDINATE_SYSTEMS', 'LABEL_CAP', 'MNI_IMPORT_LIMIT_MM', 'HEAD_REGISTRATION_METHOD',
    'HEAD_REGISTRATION_LIMIT_MM', 'MONTAGE_FORMATS', 'EXTENSION_FORMAT', 'SOURCE_FILES_LIMIT',
]

# BIDS template coordinate systems accepted as MNI input. All are mapped with the SimNIBS MNI152NLin6Asym warp.
MNI_COORDINATE_SYSTEMS = (
    'MNI152NLin6Asym', 'MNI152NLin6Sym', 'MNI152Lin', 'MNI152NLin2009aAsym', 'MNI152NLin2009aSym',
    'MNI152NLin2009bAsym', 'MNI152NLin2009bSym', 'MNI152NLin2009cAsym', 'MNI152NLin2009cSym', 'MNI305',
    'MNIColin27', 'IXI549Space', 'ICBM452AirSpace', 'ICBM452Warp5Space',
)
LABEL_CAP = 'EEG10-20_extended_SPM12'
MNI_IMPORT_LIMIT_MM = 10
# Head-frame coordinates registered onto Ernie's scalp by their landmarks (webapp/lib/head-registration.ts).
HEAD_REGISTRATION_METHOD = 'head-landmarks-surface/1'
HEAD_REGISTRATION_LIMIT_MM = 10
MONTAGE_FORMATS = ('mne-elc/1', 'eeglab-sfp/1')
# ``/4``: a conversion by a coordinate-format plugin, with at most this many input files.
EXTENSION_FORMAT = 'extension/1'
SOURCE_FILES_LIMIT = 16

_COMMON = ('schema', 'format', 'electrodes_file', 'coordsystem_file', 'coordinate_system', 'unit',
           'coordinate_system_description', 'region_index_base', 'region_description')
_CONVERSION = ('method', 'mapping_id', 'input_coordinate_system', 'input_unit', 'max_surface_distance_mm')
_HEAD_CONVERSION = ('method', 'mapping_id', 'input_coordinate_system', 'input_unit', 'landmark_source', 'scale',
                    'rotation_deg', 'max_landmark_residual_mm', 'max_surface_distance_mm', 'iterations')

# --- JavaScript text rules ----------------------------------------------------

# String.prototype.trim's characters, defined in jsjson so that code without Pydantic can use them.
JS_TRIM = jsjson.JS_TRIM


def utf16_length(text: str) -> int:
    """``text.length``: UTF-16 code units, so an emoji counts twice and a lone surrogate once."""
    return len(text.encode('utf-16-le', errors='surrogatepass')) // 2


def _text(max_units: int, multiline: bool) -> Any:
    """``text(value, max, multiline)``: a string of at most ``max_units`` UTF-16 units that is not blank after JS
    ``trim`` and has no control character (tab, LF and CR are allowed in multiline text) or DEL."""
    allowed = {9, 10, 13} if multiline else set()

    def check(value: str) -> str:
        if (utf16_length(value) > max_units or all(c in JS_TRIM for c in value)
                or any((ord(c) < 32 and ord(c) not in allowed) or ord(c) == 127 for c in value)):
            raise ValueError(f'must be non-blank text of at most {max_units} UTF-16 units without control characters')
        return value

    # Pydantic's own max_length would reject lone surrogates, which Node accepts; the bound is for the schema only.
    return Annotated[str, Field(strict=True, json_schema_extra={'minLength': 1, 'maxLength': max_units}), AfterValidator(check)]


def _file_name(value: str) -> str:
    if '/' in value or '\\' in value or value in ('.', '..'):
        raise ValueError('must be a file name without a directory')
    return value


def _mapping_id(value: str) -> str:
    # fullmatch, because Python's `$` also matches before a trailing newline and JavaScript's does not.
    if not re.fullmatch(r'[0-9a-f]{64}', value):
        raise ValueError('must be 64 lowercase hexadecimal digits')
    return value


def _zero(value: Any) -> Any:
    """``value === 0``: a JSON number equal to zero (``-0`` included); ``false`` is not a number."""
    if jsjson.is_number(value) and jsjson.to_number(value) == 0:
        return 0
    raise ValueError('must be 0')


Text64 = _text(64, multiline=False)
FileName = Annotated[_text(200, multiline=False), AfterValidator(_file_name),
                     Field(json_schema_extra={'pattern': r'^[^/\\]+$'})]
MappingId = Annotated[str, Field(strict=True, json_schema_extra={'pattern': '^[0-9a-f]{64}$'}), AfterValidator(_mapping_id)]
FrameDescription = _text(2048, multiline=True)
RegionDescription = _text(1024, multiline=True)
Zero = Annotated[Literal[0], BeforeValidator(_zero)]


def _node_key_list(keys: Any) -> str:
    """Node's ``keys`` check: names sorted by UTF-16 code units and joined with commas."""
    return ','.join(sorted(keys, key=lambda key: key.encode('utf-16-be', errors='surrogatepass')))


class _NodeObject(BaseModel):
    """An object with exactly ``KEYS``. The validated input is kept, because Node's value is a copy of it."""
    model_config = ConfigDict(extra='forbid')
    KEYS: ClassVar[tuple[str, ...]] = ()
    _input: dict[str, Any] = PrivateAttr(default_factory=dict)

    @model_validator(mode='wrap')
    @classmethod
    def _exact_keys(cls, data: Any, handler: Any) -> Any:
        if isinstance(data, cls):
            return data
        if isinstance(data, dict) and _node_key_list(data) != _node_key_list(cls.KEYS):
            raise ValueError(f'fields must be exactly {", ".join(cls.KEYS)}')
        model = handler(data)
        model._input = copy.deepcopy(data)
        return model


# --- conversions --------------------------------------------------------------

class MniConversion(_NodeObject):
    """MNI template coordinates mapped onto Ernie's scalp with the SimNIBS nonlinear warp."""
    KEYS: ClassVar[tuple[str, ...]] = _CONVERSION
    method: Literal['ernie-mni-scalp/1']
    mapping_id: MappingId
    input_coordinate_system: Literal[MNI_COORDINATE_SYSTEMS]  # type: ignore[valid-type]
    input_unit: Literal['mm']
    max_surface_distance_mm: number(ge=0, le=MNI_IMPORT_LIMIT_MM)


class LabelConversion(_NodeObject):
    """10-05 electrode names placed at the positions of the SimNIBS cap."""
    KEYS: ClassVar[tuple[str, ...]] = _CONVERSION
    method: Literal['cap-labels/1']
    mapping_id: MappingId
    input_coordinate_system: Literal['EEG10-20_extended_SPM12']
    input_unit: None
    max_surface_distance_mm: None


class HeadRegistration(_NodeObject):
    """Digitized head-frame coordinates registered onto Ernie's scalp by their landmarks."""
    KEYS: ClassVar[tuple[str, ...]] = _HEAD_CONVERSION
    method: Literal['head-landmarks-surface/1']
    mapping_id: MappingId
    input_coordinate_system: Text64
    input_unit: Literal['mm', 'cm', 'm']
    landmark_source: Literal['coordsystem', 'file']
    scale: number(ge=0.5, le=2)
    rotation_deg: number(ge=0, le=180)
    max_landmark_residual_mm: number(ge=0, le=1000)
    max_surface_distance_mm: number(ge=0, le=HEAD_REGISTRATION_LIMIT_MM)
    iterations: integer(ge=0, le=1000)


class FileRegionAssignment(_NodeObject):
    """The regions were read from the file."""
    KEYS: ClassVar[tuple[str, ...]] = ('method',)
    method: Literal['file']


class BalancedRegionAssignment(_NodeObject):
    """The regions were assigned on import, balanced in space."""
    KEYS: ClassVar[tuple[str, ...]] = ('method', 'region_count')
    method: Literal['balanced-spatial/1']
    region_count: Annotated[Literal[1, 2, 3, 4, 6], BeforeValidator(js_integer)]


ConversionV2 = Annotated[Union[MniConversion, LabelConversion], Field(discriminator='method'),
                         known_tag('method', ('ernie-mni-scalp/1', 'cap-labels/1'))]
ConversionV3 = Optional[Annotated[Union[MniConversion, LabelConversion, HeadRegistration], Field(discriminator='method'),
                                  known_tag('method', ('ernie-mni-scalp/1', 'cap-labels/1', HEAD_REGISTRATION_METHOD))]]
RegionAssignment = Annotated[Union[FileRegionAssignment, BalancedRegionAssignment], Field(discriminator='method'),
                             known_tag('method', ('file', 'balanced-spatial/1'))]


# --- sources -------------------------------------------------------------------

class _Source(_NodeObject):
    electrodes_file: FileName
    coordinate_system: Literal['ernie_native_mm']
    unit: Literal['mm']
    coordinate_system_description: FrameDescription
    region_index_base: Zero
    region_description: RegionDescription


class CoordinateSourceV1(_Source):
    """An Ernie-native coordinate file."""
    KEYS: ClassVar[tuple[str, ...]] = _COMMON
    schema_: Literal['electrode-coordinate-source/1'] = Field(alias='schema')
    format: Literal['bids-electrodes/1']
    coordsystem_file: FileName


class CoordinateSourceV2(_Source):
    """A converted input: an MNI coordinate file, or a list of 10-05 electrode names (no coordinate-system file)."""
    KEYS: ClassVar[tuple[str, ...]] = _COMMON + ('conversion',)
    schema_: Literal['electrode-coordinate-source/2'] = Field(alias='schema')
    format: Literal['bids-electrodes/1', 'electrode-labels/1']
    coordsystem_file: Optional[FileName]
    conversion: ConversionV2

    @model_validator(mode='after')
    def _format_rules(self) -> CoordinateSourceV2:
        labels = self.format == 'electrode-labels/1'
        if (self.coordsystem_file is None) != labels:
            raise ValueError('coordsystem_file is null exactly for electrode-labels/1')
        if isinstance(self.conversion, LabelConversion) != labels:
            raise ValueError('electrode-labels/1 uses cap-labels/1 and bids-electrodes/1 uses ernie-mni-scalp/1')
        return self


class CoordinateSourceV3(_Source):
    """`/2` plus montage files, head-frame registration and regions assigned on import; conversion is null for an
    Ernie-native input."""
    KEYS: ClassVar[tuple[str, ...]] = _COMMON + ('conversion', 'region_assignment')
    schema_: Literal['electrode-coordinate-source/3'] = Field(alias='schema')
    format: Literal[('bids-electrodes/1', 'electrode-labels/1') + MONTAGE_FORMATS]  # type: ignore[valid-type]
    coordsystem_file: Optional[FileName]
    conversion: ConversionV3
    region_assignment: RegionAssignment

    @model_validator(mode='after')
    def _format_rules(self) -> CoordinateSourceV3:
        montage = self.format in MONTAGE_FORMATS
        labels = self.format == 'electrode-labels/1'
        if (self.coordsystem_file is None) != (montage or labels):
            raise ValueError('coordsystem_file is null exactly for montage files and electrode-labels/1')
        if self.conversion is None or isinstance(self.conversion, HeadRegistration):
            if labels:
                raise ValueError('electrode-labels/1 needs the cap-labels/1 conversion')
        elif montage or isinstance(self.conversion, LabelConversion) != labels:
            raise ValueError('the conversion does not match the format')
        return self


# --- /4: a conversion by a coordinate-format plugin --------------------------------------------------------------

_PLUGIN_NAME = re.compile(r'[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+')
_OPTION_NAME = re.compile(r'[a-z][a-z0-9_]*')
# The identity entry's own rules (``adapters.extensions.identity._checked``; ``core.coordinate_source`` the same), and
# at most ``ENTRY_UNITS`` UTF-16 units of names and values in all: more than an entry from a probe, whose answer is at
# most 64 MiB of UTF-8 (``jobs.extensions``), can hold.
ENTRY_UNITS = 64 << 20
_IDENTIFIER = r'[A-Za-z_][A-Za-z0-9_]*'
_MODULE = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_ENTRY_POINT = re.compile(rf'{_IDENTIFIER}(?:\.{_IDENTIFIER})*:{_IDENTIFIER}(?:\.{_IDENTIFIER})*')
_DISTRIBUTION = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
_RESOURCE_PATH = re.compile(r'[ -\[\]-~]+')


def _well_formed(value: str) -> str:
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        raise ValueError('must be well-formed text') from None
    if not value:
        raise ValueError('must not be empty')
    return value


def _distribution(value: str) -> str:
    if not _DISTRIBUTION.fullmatch(value):
        raise ValueError('must be a normalized distribution name')
    return value


def _entry_point(value: str) -> str:
    if not _ENTRY_POINT.fullmatch(value):
        raise ValueError('must be an entry point "module:attribute"')
    return value


WellFormed = Annotated[str, Field(strict=True), AfterValidator(_well_formed)]


def _resource(name: str, distribution: str) -> bool:
    head, separator, path = name.partition('/')
    return (head == distribution and bool(separator) and bool(_RESOURCE_PATH.fullmatch(path))
            and not any(part in ('', '.', '..') for part in path.split('/')))


def _plugin_name(value: str) -> str:
    if len(value) > 64 or not _PLUGIN_NAME.fullmatch(value):
        raise ValueError("must be a plugin's name: lowercase words joined by dots, at most 64 characters")
    return value


def _options(value: dict[str, Any]) -> dict[str, Any]:
    """Canonical options: at most 16, each named as an option and a boolean, a finite number or a string of at most
    256 UTF-16 units."""
    if len(value) > 16:
        raise ValueError('at most 16 options')
    for name, item in value.items():
        if len(name) > 64 or not _OPTION_NAME.fullmatch(name):
            raise ValueError("an option's name is a lowercase word")
        if isinstance(item, bool):
            continue
        if isinstance(item, str):
            if utf16_length(item) > 256:
                raise ValueError("an option's text has at most 256 UTF-16 units")
            continue
        if not (jsjson.is_number(item) and jsjson.to_number(item) == jsjson.to_number(item)
                and abs(jsjson.to_number(item)) != float('inf')):
            raise ValueError("an option's value is a boolean, a finite number or a string")
    return value


class SourceFile(_NodeObject):
    """An input file of a plugin's conversion: its name and the SHA-256 of its exact bytes."""
    KEYS: ClassVar[tuple[str, ...]] = ('name', 'sha256')
    name: FileName
    sha256: MappingId


class PluginEntry(_NodeObject):
    """A plugin's identity entry (design 0006, section 5), by the entry's own rules."""
    KEYS: ClassVar[tuple[str, ...]] = ('distribution', 'version', 'entry_point', 'code', 'distributions',
                                       'declaration_sha256')
    distribution: Annotated[str, Field(strict=True), AfterValidator(_distribution)]
    version: WellFormed
    entry_point: Annotated[str, Field(strict=True), AfterValidator(_entry_point)]
    code: Annotated[dict[str, MappingId], Field(strict=True, min_length=1)]
    distributions: Annotated[dict[str, WellFormed], Field(strict=True)]
    declaration_sha256: MappingId

    @model_validator(mode='after')
    def _entry_rules(self) -> PluginEntry:
        if not all(_MODULE.fullmatch(name) or _resource(name, self.distribution) for name in self.code):
            raise ValueError(f'code names modules or resources of {self.distribution}')
        if not all(_DISTRIBUTION.fullmatch(name) and name != self.distribution for name in self.distributions):
            raise ValueError('distributions names other distributions by their normalized names')
        units = (len(self.distribution) + utf16_length(self.version) + len(self.entry_point) + 64
                 + sum(len(name) + 64 for name in self.code)
                 + sum(len(name) + utf16_length(given) for name, given in self.distributions.items()))
        if units > ENTRY_UNITS:
            raise ValueError(f'an entry holds at most {ENTRY_UNITS} UTF-16 units of names and values')
        return self


class FormatExtension(_NodeObject):
    """The coordinate-format plugin of a conversion: its name, entry, digests and canonical options."""
    KEYS: ClassVar[tuple[str, ...]] = ('id', 'entry', 'code_sha256', 'identity_sha256', 'options')
    id: Annotated[str, Field(strict=True), AfterValidator(_plugin_name)]
    entry: PluginEntry
    code_sha256: MappingId
    identity_sha256: MappingId
    options: Annotated[dict[str, Any], Field(strict=True), AfterValidator(_options)]


def _distinct_files(value: list[SourceFile]) -> list[SourceFile]:
    if len({item.name for item in value}) != len(value):
        raise ValueError('the files have distinct names')
    return value


class CoordinateSourceV4(_NodeObject):
    """A conversion by a coordinate-format plugin (plan 0006, slice 10): the input files with the SHA-256 of their
    bytes, the frame and regions as ``/3`` records them (conversion null for Ernie's native frame), and the plugin."""
    KEYS: ClassVar[tuple[str, ...]] = ('schema', 'format', 'files', 'coordinate_system', 'unit',
                                       'coordinate_system_description', 'region_index_base', 'region_description',
                                       'conversion', 'region_assignment', 'extension')
    schema_: Literal['electrode-coordinate-source/4'] = Field(alias='schema')
    format: Literal['extension/1']
    files: Annotated[list[SourceFile], Field(min_length=1, max_length=SOURCE_FILES_LIMIT), AfterValidator(_distinct_files)]
    coordinate_system: Literal['ernie_native_mm']
    unit: Literal['mm']
    coordinate_system_description: FrameDescription
    region_index_base: Zero
    region_description: RegionDescription
    conversion: Optional[HeadRegistration]
    region_assignment: RegionAssignment
    extension: FormatExtension


CoordinateSource = Annotated[
    Union[CoordinateSourceV1, CoordinateSourceV2, CoordinateSourceV3, CoordinateSourceV4], Field(discriminator='schema_'),
    known_tag('schema', ('electrode-coordinate-source/1', 'electrode-coordinate-source/2', 'electrode-coordinate-source/3',
                         'electrode-coordinate-source/4')),
]

_ADAPTER: TypeAdapter = TypeAdapter(CoordinateSource)


def canonical(value: CoordinateSourceV1 | CoordinateSourceV2 | CoordinateSourceV3 | CoordinateSourceV4) -> dict[str, Any]:
    """``validateCoordinateSource``'s return value: a copy of the validated input, in its key order."""
    return copy.deepcopy(value._input)


def normalize_coordinate_source(raw: Any) -> dict[str, Any]:
    """``validateCoordinateSource(raw)``; raises ``ValueError`` where Node throws."""
    return canonical(_ADAPTER.validate_python(raw))
