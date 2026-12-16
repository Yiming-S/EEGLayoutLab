"""A plugin's declarations, checked, and the canonical form of its options (design 0006, sections 2 and 4; plan
0006, slice 2).

A plugin class declares what it is in plain class attributes (``eeglayoutlab.plugins``, "A plugin class"). The host
reads them into a **declaration document**, a JSON object, and checks it here: discovery refuses a plugin whose
document fails, with a reason code and the place, and the service, the command line and the Python interface take a
plugin's options only through its checked declaration. ``webapp/lib/plugin-options.ts`` makes the same checks and the
same canonical form in TypeScript, and the corpus ``contracts/fixtures/plugin-options.json`` holds the two equal.

- ``declare(plugin, group, name)``: the checked ``Declaration`` of a plugin class, the entry point named ``name`` of
  ``group`` (``declaration_document`` then ``check_declaration``).
- ``check_declaration(group, name, document, home=None, stored=False)``: the same, from a declaration document;
  ``home``, a text no text of it may hold (the host gives its home directory where it accepts a plugin's declaration,
  ``jobs.extensions``, as the worker gives it to the check of ``describe()``); ``stored``, a declaration a stored
  record holds, whose ``api`` is checked against the grammar but not against this interface's version (plan 0007,
  Q13: a record of 0.5, whose plugins declared ``>=0.1.0,<0.2.0``, stays readable).
- ``canonical_options(declaration, options)``: the canonical form of submitted options, a ``CanonicalOptions``.

Errors are ``DeclarationError`` and ``OptionError``, both ``ValueError``, with a ``code`` of ``DECLARATION_REASONS``
or ``OPTION_REASONS`` and ``at``, where the problem is: member names and list positions joined by dots
(``'option_schema.properties.rate.default'``, ``'suffixes.1'``), the option's name for an option, ``''`` for the
whole. Where several things are wrong, the first in the order below is reported, the same in both languages.

**Groups.** ``noise_models``, ``metrics`` and ``coordinate_formats``, the entry-point groups ``eeglayoutlab.<group>``.
A plugin's name is its entry point's name: ``[a-z][a-z0-9_]*`` parts joined by dots, at least two, at most 64
characters (design 0006, section 4).

**The declaration document** has exactly these members, checked in this order:

- ``api``: the range of interface versions accepted, in the grammar of a data package's ``accepts_code``, written
  with ASCII digits, ``.``, ``,``, ``<``, ``>``, ``=`` and spaces only; every clause in the grammar, and
  ``eeglayoutlab.plugins.API_VERSION`` accepted (not checked in a stored record's, ``stored``);
- ``label`` and ``description``: texts, ``{"en": ..., "zh-CN": ...}``, English required, no other language;
- ``option_schema``: ``{"type": "object", "additionalProperties": false, "properties": {...}}``, nothing else, with
  at most 16 properties, each an option (below);
- ``capabilities``: where the plugin may be used, which may only narrow its group's bounds (design 0006, section 1;
  ``BOUNDS``). Noise models and metrics: ``actions``, a nonempty subset of ``["evaluate"]``; ``heads``, of
  ``["ernie"]``, where ``"ernie"`` is the head of a request without ``head_id``, so a plugin is used only in a
  request that names no head; ``electrodes``, ``{"minimum": m, "maximum": n}`` with 8 <= m <= n <= 64, the layouts
  it scores. A member left out takes its bound, and a value outside the bound is refused as widening it. A format
  has no capability in API 1.0.0, so its ``capabilities`` is ``{}``. They are checked here as declared; the actions
  that use a plugin hold a request to them.
- the group's own: a noise model's ``calibration``, ``marginal``, ``contrast_power`` or ``changes_power``; a metric's
  ``outputs``, one to 16 by name, each ``{"label": texts, "unit": ..., "direction": "max" | "min" | "none"}`` with no
  other member; a format's ``suffixes`` (one to 16 distinct lowercase suffixes, ``.bvef`` or ``_electrodes.tsv``:
  ``[._-][a-z0-9]+`` repeated, at most 32 characters each), ``read`` and ``write``, booleans, at least one true.

From a class, ``declaration_document`` reads each member from the class attribute of that name; a property (the
protocol's, when a class subclasses it and leaves the member out) is no value. A noise model needs ``covariance`` and
``describe``, a metric ``compute`` and ``describe``; a format's ``read`` and ``write`` say whether it has those
methods. A method a class inherits unchanged from its protocol is not one it has.

**An option** is a property of ``option_schema``, named ``[a-z][a-z0-9_]*``, at most 64 characters (ASCII, so its
order is the same in UTF-16 and in bytes). Its ``type`` is one of four, and it takes these keywords and no other:

=========== ======================================================================================================
``type``    keywords besides ``type``, ``default`` and ``x-label`` (required) and ``x-description`` (optional)
=========== ======================================================================================================
number      ``minimum``, ``maximum``, ``x-decimals``, ``enum``, ``x-unit``: a finite double
integer     ``minimum``, ``maximum``, ``enum``, ``x-unit``: a safe integer, |n| <= 2^53 - 1, so ``3.0`` is 3
string      ``enum``, required, and ``x-enum-labels``: one of the listed strings, never free text
boolean     none: ``true`` or ``false``
=========== ======================================================================================================

``x-decimals`` (0 to 12) allows a number as many decimals by the rule of the minimum spacing
(``schemas/options.py``, ``spacing_or_none``): ``Math.round(value * 10**d) / 10**d === value``. That rule is exact (a
value passes when it is the double nearest a decimal of at most ``d`` places, and only then) while
``|value| * 10**d <= 2**51``, and past it refuses some such values. So an option with ``x-decimals`` declares
``minimum`` and ``maximum``, and ``max(|minimum|, |maximum|) * 10**d``, multiplied in doubles, is at most 2^51
(2251799813685248): a range within +/-2251.799813685248 for 12 decimals, +/-22517998136852.48 for 2. Every value
within the bounds is then judged exactly.

The bounds are values of the option's type (a number's within its ``x-decimals``) with ``minimum <= maximum``;
``enum`` lists 1 to 32 distinct values, each a value of the option within its bounds; the ``default`` is a value of
the option, ``enum`` included. ``x-unit`` is a unit such as ``mm``, on an integer as on a number, since a count may
have one (design 0006 gives it to numbers). ``x-enum-labels``, optional, is what a form shows for each value of a
string ``enum``: an object whose keys are exactly the values, each a text as a label is,
``{"chord": {"en": "Chord", "zh-CN": "弦长"}, ...}``.

**Texts and their limits,** in UTF-16 code units, as JavaScript counts them (``LIMITS``):

- a text (labels, descriptions, enum strings) is well-formed UTF-16 (no lone surrogate), holds no control character
  (U+0000 to U+001F, U+007F to U+009F; a description may hold line feeds), is not blank (``String.prototype.trim``)
  and names no path;
- a label (an enum value's too) is at most 80 units, a description 500, an enum string 64;
- a unit (``x-unit``, an output's ``unit``) is at most 32 units, without control characters or surrounding blanks,
  and names no path; an output's may be ``''``, an option's ``x-unit`` may not (leave it out);
- **no path** (the adversarial round of plan 0006, T7: no route, record or key holds a path, and the catalog, every
  record and every key that renders a plugin hold its declaration): no free text (each of the above, every language)
  could name a file by the rule of ``describe()`` (``adapters/extensions/running.py``, ``path_like``, of which
  ``_path_like`` is a copy, since the service imports no module a worker runs): no backslash, and no word (split at
  white space) that begins with ``/`` followed by more characters, ``~`` (but for ``~`` and a digit, as in
  ``~1``), ``./``, ``../``, ``file:`` or a drive letter and a separator, or that holds two or more ``/``, a web
  address (``http://``, ``https://``) aside. ``/`` alone, as in ``-d / L``, and a unit such as ``V/(A*m)`` are text. Where the host accepts a plugin's declaration it also refuses a text that holds its home
  directory (``home``), as the worker refuses one in ``describe()``; the check alone (the corpus, a stored record's
  reader, the conformance kit) reads no home directory. A path is refused as the text it is in is (``text``,
  ``unit``, ``enum``), at its place;
- ``api`` is at most 128 characters;
- the declaration's canonical text is at most 32768 units. Each member has a limit of its own, and this one bounds
  their sum, as the catalog and every record that renders the plugin hold it.

**Reason codes.** Of a declaration (``DECLARATION_REASONS``):

- ``group``: no such group; ``name``: the name breaks the pattern; ``declaration``: the document is not an object (a
  plugin, not a class); ``method``: a noise model or metric lacks a method of its protocol;
- ``member``: a member that is no declaration's; ``missing``: a required member or keyword is absent (``minimum``
  and ``maximum`` are required with ``x-decimals``);
- ``api``: the range is outside the grammar; ``api_incompatible``: it does not accept this interface's version (its
  message names the range to declare, ``API_RANGE``);
- ``language``: a text in a language other than ``en`` and ``zh-CN``; ``english``: no English; ``text``: a text that
  is not one (a path among them), or a text map that is not an object; ``text_length``: a text too long;
- ``schema``: ``option_schema`` is not the object above, or a property is not an object; ``options_count``: more
  than 16; ``option_name``; ``option_type``: no type or another; ``keyword``: a keyword the type does not take;
  ``bound``: a minimum or maximum that is no value of the option, or a minimum above the maximum; ``decimals``:
  ``x-decimals`` not an integer from 0 to 12, or bounds too wide for it (above); ``unit`` (a path among them);
  ``enum``: not a list of 1 to 32 distinct values of the option (a string that names a path is none);
  ``enum_labels``: ``x-enum-labels`` not an object, a key that is no value
  of ``enum``, or a value without a label (a label's text is refused as any text is); ``default``: the default is no
  value of the option;
- ``capabilities``: not an object, an unknown member, or a value of the wrong form; ``capability_widens``: a value
  outside the group's bound;
- ``calibration``; ``outputs``: not an object of 1 to 16 outputs; ``output_name``; ``output``: an output that is not
  an object, or one with another member; ``direction``; ``suffixes``; ``reader_or_writer``: ``read`` or ``write``
  not a boolean, or a format that neither reads nor writes;
- ``size``: the canonical text is too long.

Of options (``OPTION_REASONS``): ``options``, the options are not an object with string keys; ``unknown``, a name
the declaration does not have; ``type``, a value of another JSON type (a string given for a number, a boolean for a
number, a number for a boolean, ``null`` for anything); ``not_finite`` (through the Python interface also an
``int`` too large for a double); ``not_integer``; ``unsafe_integer``, an integer with |n| > 2^53 - 1, and through the
Python interface an ``int`` that no double holds exactly, which no JSON number is (``2**53 + 1``; ``2**53`` is the
double 9007199254740992, a number as that JSON number is); ``minimum``; ``maximum``; ``decimals``; ``enum``.

**The canonical form** of options holds every declared option, its default where it was not given, by name in ASCII
order; a number as ``schemas.jsjson`` writes it, which is how ``JSON.stringify`` does, with ``-0`` as ``0``. Unknown
names are refused, then each option is checked in name order. The result, ``CanonicalOptions``, is a read-only
mapping of plain values: ``int`` for an integer, ``float`` for a number, ``str`` and ``bool``; its ``text`` is the
canonical JSON. Two are equal when their texts are, and hash as their texts, so ``{"a": true}`` and ``{"a": 1}``
differ; none equals a plain mapping (compare ``dict(options)``). A plugin is constructed with it, never with the
options as they were submitted, so two submissions with one canonical form compute the same thing. Strings are
compared as JavaScript compares them, by UTF-16 code units. A declaration's canonical text (``Declaration.text``) is
its document so normalized: every object's keys in order, numbers as written, the capabilities with their bounds
filled in.

**The corpus.** ``contracts/fixtures/plugin-options.json`` holds hand-written cases, a declaration or options with
what the check must give: the canonical text, or the reason code and the place. The expectations are written here,

    python -m eeglayoutlab.adapters.extensions.options --write     (``--check`` compares and changes nothing)

and ``tests/plugins/test_options_corpus.py`` and ``webapp/scripts/check-plugin-options.mjs`` read the file.

This module imports the standard library, ``eeglayoutlab.plugins`` and ``schemas.jsjson``, and no pydantic.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from dataclasses import dataclass
import math
from pathlib import Path
import re
import sys
import types
from typing import Any, Optional, Sequence, Union

from ...plugins import (API_VERSION, CoordinateReader, CoordinateWriter, LayoutMetric, NoiseModel, _ELECTRODES,
                        _accepts)
from ...schemas import jsjson

__all__ = [
    'GROUPS', 'MEMBERS', 'CALIBRATIONS', 'DIRECTIONS', 'TYPES', 'LANGUAGES', 'BOUNDS', 'LIMITS', 'API_RANGE',
    'DECLARATION_REASONS', 'OPTION_REASONS', 'DeclarationError', 'OptionError', 'OptionSpec', 'Declaration',
    'CanonicalOptions', 'check_name', 'check_declaration', 'declaration_document', 'declare', 'check_option',
    'canonical_options', 'CORPUS', 'CORPUS_VERSION', 'corpus_text', 'main',
]

OptionValue = Union[bool, int, float, str]

GROUPS = ('noise_models', 'metrics', 'coordinate_formats')
_COMMON = ('api', 'label', 'description', 'option_schema', 'capabilities')
# The members of a declaration document, in the order they are checked.
MEMBERS = types.MappingProxyType({
    'noise_models': (*_COMMON, 'calibration'),
    'metrics': (*_COMMON, 'outputs'),
    'coordinate_formats': (*_COMMON, 'suffixes', 'read', 'write'),
})
CALIBRATIONS = ('marginal', 'contrast_power', 'changes_power')
DIRECTIONS = ('max', 'min', 'none')
TYPES = ('number', 'integer', 'string', 'boolean')
LANGUAGES = ('en', 'zh-CN')
_COMMON_KEYWORDS = ('default', 'type', 'x-description', 'x-label')
_KEYWORDS = {
    'number': (*_COMMON_KEYWORDS, 'enum', 'maximum', 'minimum', 'x-decimals', 'x-unit'),
    'integer': (*_COMMON_KEYWORDS, 'enum', 'maximum', 'minimum', 'x-unit'),
    'string': (*_COMMON_KEYWORDS, 'enum', 'x-enum-labels'),
    'boolean': _COMMON_KEYWORDS,
}
_SCHEMA_KEYWORDS = ('type', 'additionalProperties', 'properties')
_OUTPUT_MEMBERS = ('label', 'unit', 'direction')

# Where a plugin of each group may be used at most (design 0006, section 1): ``evaluate`` on Ernie, a layout of 8 to
# 64 electrodes (``eeglayoutlab.plugins``, as the evaluation scores them). A format has no capability yet.
_EVALUATION_BOUNDS = types.MappingProxyType({
    'actions': ('evaluate',),
    'electrodes': types.MappingProxyType({'minimum': _ELECTRODES[0], 'maximum': _ELECTRODES[1]}),
    'heads': ('ernie',),
})
BOUNDS = types.MappingProxyType({
    'noise_models': _EVALUATION_BOUNDS,
    'metrics': _EVALUATION_BOUNDS,
    'coordinate_formats': types.MappingProxyType({}),
})

MAX_SAFE_INTEGER = 2**53 - 1
# The rule of x-decimals is exact while |value| * 10**d is at most this (the module's "An option").
DECIMALS_RANGE = 2.0**51
MAX_NAME = 64
MAX_OPTIONS = 16
MAX_OUTPUTS = 16
MAX_ENUM = 32
DECIMALS = (0, 12)
MAX_LABEL = 80
MAX_DESCRIPTION = 500
MAX_ENUM_TEXT = 64
MAX_UNIT = 32
MAX_SUFFIXES = 16
MAX_SUFFIX = 32
MAX_API = 128
# The range a plugin for this interface declares, every minor version of its major one (plan 0007, Q7): what a refusal
# of another range tells its author.
API_RANGE = f'>={int(API_VERSION.split(".")[0])}.0.0,<{int(API_VERSION.split(".")[0]) + 1}.0.0'
MAX_DECLARATION = 32768
LIMITS = types.MappingProxyType({
    'api_characters': MAX_API,
    'declaration_units': MAX_DECLARATION,
    'decimals': DECIMALS,
    'decimals_range': DECIMALS_RANGE,
    'description_units': MAX_DESCRIPTION,
    'enum_text_units': MAX_ENUM_TEXT,
    'enum_values': MAX_ENUM,
    'label_units': MAX_LABEL,
    'name_characters': MAX_NAME,
    'options': MAX_OPTIONS,
    'outputs': MAX_OUTPUTS,
    'suffix_characters': MAX_SUFFIX,
    'suffixes': MAX_SUFFIXES,
    'unit_units': MAX_UNIT,
})

DECLARATION_REASONS = (
    'group', 'name', 'declaration', 'method', 'member', 'missing', 'api', 'api_incompatible',
    'language', 'english', 'text', 'text_length',
    'schema', 'options_count', 'option_name', 'option_type', 'keyword', 'bound', 'decimals', 'unit', 'enum',
    'enum_labels', 'default',
    'capabilities', 'capability_widens',
    'calibration', 'outputs', 'output_name', 'output', 'direction', 'suffixes', 'reader_or_writer',
    'size',
)
OPTION_REASONS = ('options', 'unknown', 'type', 'not_finite', 'not_integer', 'unsafe_integer', 'minimum', 'maximum',
                  'decimals', 'enum')

_NAME = re.compile(r'[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+')
_OPTION_NAME = re.compile(r'[a-z][a-z0-9_]*')
_SUFFIX = re.compile(r'[._-][a-z0-9]+(?:[._-][a-z0-9]+)*')
_API = re.compile(r'[ 0-9.,<>=]+')
_ABSENT = object()

_Path = tuple[Union[str, int], ...]


# --- Errors -----------------------------------------------------------------------------------------------------------

def _place(path: _Path) -> str:
    return '.'.join(str(part) for part in path)


class DeclarationError(ValueError):
    """A declaration refused: ``code`` (one of ``DECLARATION_REASONS``) and ``at``, where."""

    def __init__(self, code: str, path: _Path, message: str):
        self.code = code
        self.at = _place(path)
        super().__init__(f'{message} ({code}, at {self.at or "the declaration"})')


class OptionError(ValueError):
    """Options refused: ``code`` (one of ``OPTION_REASONS``) and ``at``, the option's name (``''`` for the whole)."""

    def __init__(self, code: str, path: _Path, message: str):
        self.code = code
        self.at = _place(path)
        super().__init__(f'{message} ({code}, at {self.at or "the options"})')


class _Refusal(Exception):
    """A value refused for an option, before the caller says where."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# --- Strings, as JavaScript holds them --------------------------------------------------------------------------------

def _utf16(text: str) -> bytes:
    """``text`` as UTF-16 code units, big-endian, so that byte order is code-unit order."""
    return text.encode('utf-16-be', 'surrogatepass')


def _units(text: str) -> int:
    """The length of ``text`` in UTF-16 code units, JavaScript's ``length``."""
    return len(_utf16(text)) // 2


def _js_string(text: str) -> str:
    """``text`` with each surrogate pair held as one character, as ``json`` reads it, so that two strings JavaScript
    holds equal compare equal (a pair given as two characters is one character)."""
    return _utf16(text).decode('utf-16-be', 'surrogatepass')


def _well_written(text: str, multiline: bool = False) -> bool:
    """Well-formed UTF-16 (every surrogate in a pair) without a control character, U+0000 to U+001F or U+007F to
    U+009F; ``multiline`` allows a line feed."""
    data = _utf16(text)
    high = False
    for index in range(0, len(data), 2):
        unit = data[index] << 8 | data[index + 1]
        if high:
            if not 0xDC00 <= unit <= 0xDFFF:
                return False
            high = False
        elif 0xD800 <= unit <= 0xDBFF:
            high = True
        elif 0xDC00 <= unit <= 0xDFFF:
            return False
        elif (unit < 0x20 and not (multiline and unit == 0x0A)) or 0x7F <= unit <= 0x9F:
            return False
    return not high


def _path_like(text: str) -> bool:
    """Whether ``text`` could name a file (the module's "no path"): ``running.path_like``, the rule of
    ``describe()``; tests/plugins/test_declaration_paths.py holds the copies equal."""
    if '\\' in text:
        return True
    for word in text.split():
        lowered = word.lower()
        if lowered.startswith(('http://', 'https://')):
            continue  # a web address, not a file (review of the plugin runtime's fix round)
        if ((word.startswith('~') and not '0' <= word[1:2] <= '9') or word.startswith(('./', '../'))
                or (word.startswith('/') and len(word) > 1) or lowered.startswith('file:') or word.count('/') >= 2
                or (len(word) >= 3 and word[0].isascii() and word[0].isalpha() and word[1] == ':'
                    and word[2] in '/\\')):
            return True
    return False


def _names_path(text: str, home: Optional[str]) -> bool:
    """Whether ``text`` could name a file, or holds ``home`` (a home directory of more than one character)."""
    return _path_like(text) or (home is not None and len(home) > 1 and home in text)


_NO_PATH = ('names no path (no backslash, and no word that begins with /, ~, ./, ../, file: or a drive, or that holds '
            'two /)')


def _keys(mapping: Mapping) -> Optional[list[str]]:
    """The keys of ``mapping`` in UTF-16 code-unit order, as JavaScript sorts strings; ``None`` if one is not a
    string."""
    keys = list(mapping)
    if not all(isinstance(key, str) for key in keys):
        return None
    return sorted(keys, key=_utf16)


def _object_keys(mapping: Mapping, path: _Path, code: str) -> list[str]:
    keys = _keys(mapping)
    if keys is None:
        raise DeclarationError(code, path, 'the keys of an object are strings')
    return keys


def _sorted(value: Any) -> Any:
    """A JSON value with every object's keys in code-unit order, lists for tuples."""
    if isinstance(value, Mapping):
        return {key: _sorted(value[key]) for key in sorted(value, key=_utf16)}
    if isinstance(value, (list, tuple)):
        return [_sorted(item) for item in value]
    return value


def _frozen(value: Any) -> Any:
    """A JSON value made read-only: an object a read-only mapping, a list a tuple."""
    if isinstance(value, Mapping):
        return types.MappingProxyType({key: _frozen(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_frozen(item) for item in value)
    return value


# --- Values of an option ----------------------------------------------------------------------------------------------

def _decimals_factor(decimals: int) -> float:
    """10 to the ``decimals``, exact as a double."""
    return float(10 ** decimals)


def _has_decimals(value: float, decimals: int) -> bool:
    """At most ``decimals`` decimals, by the rule of the minimum spacing: ``Math.round(value * f) / f === value``,
    ``f`` being 10 to the ``decimals``; exact while ``|value| * f <= DECIMALS_RANGE``, as the bounds of an option
    with ``x-decimals`` hold every value of it."""
    factor = _decimals_factor(decimals)
    return jsjson.round_half_up(value * factor) / factor == value


def _typed(kind: str, value: Any, minimum: Optional[float] = None, maximum: Optional[float] = None,
           decimals: Optional[int] = None, enum: Optional[tuple] = None) -> OptionValue:
    """``value`` as a canonical value of an option of type ``kind``, or ``_Refusal`` with a code of
    ``OPTION_REASONS``."""
    if kind == 'boolean':
        if value is True or value is False:
            return value
        raise _Refusal('type')
    if kind == 'string':
        if not isinstance(value, str):
            raise _Refusal('type')
        text = _js_string(value)
        if enum is not None and text not in enum:
            raise _Refusal('enum')
        return text
    if not jsjson.is_number(value):
        raise _Refusal('type')
    number = jsjson.to_number(value)  # a Python int too large for a double is infinite
    if not math.isfinite(number):
        raise _Refusal('not_finite')
    if isinstance(value, int) and number != value:
        raise _Refusal('unsafe_integer')  # a Python int that no double holds, as no JSON number is
    result: Union[int, float]
    if kind == 'integer':
        if not number.is_integer():
            raise _Refusal('not_integer')
        if abs(number) > MAX_SAFE_INTEGER:
            raise _Refusal('unsafe_integer')
        result = int(number)
    else:
        result = number + 0.0  # -0 is 0
    if enum is not None:
        if result not in enum:
            raise _Refusal('enum')
        return result
    if minimum is not None and result < minimum:
        raise _Refusal('minimum')
    if maximum is not None and result > maximum:
        raise _Refusal('maximum')
    if decimals is not None and not _has_decimals(result, decimals):
        raise _Refusal('decimals')
    return result


# --- Declarations -----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class OptionSpec:
    """One declared option, checked: its ``name``, ``type`` (one of ``TYPES``) and canonical ``default``; its
    ``label`` and ``description`` (read-only text maps; ``description`` ``None`` when not declared); and, where
    declared, ``unit``, ``minimum``, ``maximum``, ``decimals``, ``enum`` (a tuple of canonical values) and
    ``enum_labels`` (a read-only mapping from each value of ``enum`` to its text map)."""
    name: str
    type: str
    default: OptionValue
    label: Mapping[str, str]
    description: Optional[Mapping[str, str]] = None
    unit: Optional[str] = None
    minimum: Optional[Union[int, float]] = None
    maximum: Optional[Union[int, float]] = None
    decimals: Optional[int] = None
    enum: Optional[tuple] = None
    enum_labels: Optional[Mapping[str, Mapping[str, str]]] = None


@dataclass(frozen=True)
class Declaration:
    """A checked declaration: the plugin's ``group`` and ``name``, its ``options`` in name order, ``document``, the
    normalized declaration document (read-only: objects are read-only mappings, lists tuples), and ``text``, its
    canonical JSON."""
    group: str
    name: str
    options: tuple[OptionSpec, ...]
    document: Mapping[str, Any]
    text: str

    @property
    def defaults(self) -> CanonicalOptions:
        """The canonical options when none is given."""
        return canonical_options(self, {})


def check_name(name: Any) -> str:
    """``name`` if it is a plugin's name: ``[a-z][a-z0-9_]*`` parts joined by dots, at least two, at most 64
    characters; else ``DeclarationError`` ``name``."""
    if not isinstance(name, str) or not _NAME.fullmatch(name) or len(name) > MAX_NAME:
        raise DeclarationError('name', ('name',), 'a plugin\'s name is lowercase words joined by dots, such as '
                                                   f'"example.exponential", at most {MAX_NAME} characters')
    return str(name)


def _group(group: Any) -> str:
    if not isinstance(group, str) or group not in GROUPS:
        raise DeclarationError('group', ('group',), f'a plugin\'s group is one of {", ".join(GROUPS)}')
    return group


def _api(value: Any, path: _Path, stored: bool = False) -> str:
    if not isinstance(value, str) or len(value) > MAX_API or not _API.fullmatch(value):
        raise DeclarationError('api', path, f'api is a range such as "{API_RANGE}"')
    for clause in value.split(','):
        try:
            _accepts(clause, API_VERSION)
        except ValueError:
            raise DeclarationError('api', path, f'api has a clause outside the grammar: {clause!r}') from None
    if not stored and not _accepts(value, API_VERSION):
        raise DeclarationError('api_incompatible', path, f'api {value} does not accept this interface, {API_VERSION}: '
                                                         f'a plugin for it declares api = "{API_RANGE}"')
    return str(value)


def _texts(value: Any, path: _Path, limit: int, multiline: bool = False, home: Optional[str] = None) -> dict[str, str]:
    """A text map, ``{"en": ..., "zh-CN": ...}``, English required; no text names a path or holds ``home``."""
    if not isinstance(value, Mapping):
        raise DeclarationError('text', path, 'a text is {"en": ..., "zh-CN": ...}')
    for language in _object_keys(value, path, 'language'):
        if language not in LANGUAGES:
            raise DeclarationError('language', (*path, language), f'a text is in {" or ".join(LANGUAGES)}')
    if 'en' not in value:
        raise DeclarationError('english', path, 'a text is given in English ("en")')
    texts = {}
    for language in LANGUAGES:
        if language in value:
            text = value[language]
            if not isinstance(text, str) or not _well_written(text, multiline) or jsjson.js_trim(text) == '':
                raise DeclarationError('text', (*path, language),
                                       'a text is a string, not blank, without control characters or lone surrogates')
            if _names_path(text, home):
                raise DeclarationError('text', (*path, language), f'a text {_NO_PATH}')
            if _units(text) > limit:
                raise DeclarationError('text_length', (*path, language), f'a text here is at most {limit} UTF-16 units')
            texts[language] = str(text)
    return texts


def _unit(value: Any, path: _Path, *, empty: bool, home: Optional[str] = None) -> str:
    if (not isinstance(value, str) or not _well_written(value) or jsjson.js_trim(value) != value
            or _units(value) > MAX_UNIT or (value == '' and not empty)):
        raise DeclarationError('unit', path, f'a unit is a string of at most {MAX_UNIT} UTF-16 units without control '
                                             'characters or surrounding blanks' + ('' if empty else ', not empty'))
    if _names_path(value, home):
        raise DeclarationError('unit', path, f'a unit {_NO_PATH}')
    return str(value)


def _enum_text(value: Any) -> str:
    if (not isinstance(value, str) or not _well_written(value) or jsjson.js_trim(value) == ''
            or _units(value) > MAX_ENUM_TEXT):
        raise _Refusal('enum')
    return _js_string(value)


def _enum_labels(value: Any, enum: tuple, path: _Path, home: Optional[str] = None) -> dict[str, dict[str, str]]:
    """``x-enum-labels``: a text map for each value of ``enum``, keyed by the values; first a key that is no value
    (in code-unit order), then a value without a label (in the order of ``enum``), then each label."""
    if not isinstance(value, Mapping):
        raise DeclarationError('enum_labels', path, 'x-enum-labels is an object with a label for each value of enum')
    given: dict[str, Any] = {}
    for key in _object_keys(value, path, 'enum_labels'):
        text = _js_string(key)
        if text not in enum or text in given:
            raise DeclarationError('enum_labels', (*path, key), 'the keys of x-enum-labels are the values of enum')
        given[text] = value[key]
    for item in enum:
        if item not in given:
            raise DeclarationError('enum_labels', (*path, item), 'x-enum-labels has a label for each value of enum')
    return {item: _texts(label, (*path, item), MAX_LABEL, home=home) for item, label in given.items()}


def _option(name: str, value: Any, path: _Path, home: Optional[str] = None) -> tuple[OptionSpec, dict[str, Any]]:
    """One property of ``option_schema``: its spec and its normalized document."""
    if not isinstance(value, Mapping):
        raise DeclarationError('schema', path, 'an option is an object')
    kind = value.get('type', _ABSENT)
    if not isinstance(kind, str) or kind not in TYPES:
        raise DeclarationError('option_type', (*path, 'type'), f'an option\'s type is one of {", ".join(TYPES)}')
    allowed = _KEYWORDS[kind]
    for keyword in _object_keys(value, path, 'keyword'):
        if keyword not in allowed:
            raise DeclarationError('keyword', (*path, keyword), f'an option of type {kind} takes '
                                                                f'{", ".join(sorted(allowed))}')
    if 'x-label' not in value:
        raise DeclarationError('missing', (*path, 'x-label'), 'an option has a label, x-label')
    document: dict[str, Any] = {'type': kind,
                                'x-label': _texts(value['x-label'], (*path, 'x-label'), MAX_LABEL, home=home)}
    description = None
    if 'x-description' in value:
        description = _texts(value['x-description'], (*path, 'x-description'), MAX_DESCRIPTION, multiline=True,
                             home=home)
        document['x-description'] = description
    unit = None
    if 'x-unit' in value:
        unit = document['x-unit'] = _unit(value['x-unit'], (*path, 'x-unit'), empty=False, home=home)
    decimals = None
    if 'x-decimals' in value:
        given = value['x-decimals']
        if not jsjson.is_integer(given) or not DECIMALS[0] <= jsjson.to_number(given) <= DECIMALS[1]:
            raise DeclarationError('decimals', (*path, 'x-decimals'),
                                   f'x-decimals is an integer from {DECIMALS[0]} to {DECIMALS[1]}')
        decimals = document['x-decimals'] = int(jsjson.to_number(given))
    bounds: dict[str, Any] = {}
    for keyword in ('minimum', 'maximum'):
        if keyword in value:
            try:
                bound = _typed(kind, value[keyword])
            except _Refusal:
                raise DeclarationError('bound', (*path, keyword), f'{keyword} is a value of the option') from None
            bounds[keyword] = document[keyword] = bound
    if decimals is not None:  # bounds that keep the rule of x-decimals exact
        for keyword in ('minimum', 'maximum'):
            if keyword not in bounds:
                raise DeclarationError('missing', (*path, keyword), f'an option with x-decimals has a {keyword}')
        if max(abs(bounds['minimum']), abs(bounds['maximum'])) * _decimals_factor(decimals) > DECIMALS_RANGE:
            raise DeclarationError('decimals', (*path, 'x-decimals'), f'with {decimals} decimals, the bounds lie '
                                   f'within +/-{jsjson.stringify(DECIMALS_RANGE / _decimals_factor(decimals))}')
        for keyword in ('minimum', 'maximum'):
            if not _has_decimals(bounds[keyword], decimals):
                raise DeclarationError('bound', (*path, keyword), f'{keyword} has at most {decimals} decimals')
    minimum, maximum = bounds.get('minimum'), bounds.get('maximum')
    if minimum is not None and maximum is not None and minimum > maximum:
        raise DeclarationError('bound', (*path, 'maximum'), 'maximum is at least minimum')
    if kind == 'string' and 'enum' not in value:
        raise DeclarationError('missing', (*path, 'enum'), 'a string option lists its values, enum')
    enum = None
    if 'enum' in value:
        listed = value['enum']
        if not isinstance(listed, (list, tuple)) or not 1 <= len(listed) <= MAX_ENUM:
            raise DeclarationError('enum', (*path, 'enum'), f'enum is a list of 1 to {MAX_ENUM} values')
        values: list[OptionValue] = []
        for index, item in enumerate(listed):
            try:
                canonical = _enum_text(item) if kind == 'string' else _typed(kind, item, minimum, maximum, decimals)
            except _Refusal:
                raise DeclarationError('enum', (*path, 'enum', index), 'each value of enum is a value of the option') \
                    from None
            if kind == 'string' and _names_path(canonical, home):
                raise DeclarationError('enum', (*path, 'enum', index), f'a value of enum {_NO_PATH}')
            if canonical in values:
                raise DeclarationError('enum', (*path, 'enum', index), 'the values of enum are distinct')
            values.append(canonical)
        enum = tuple(values)
        document['enum'] = values
    enum_labels = None
    if 'x-enum-labels' in value and enum is not None:  # a string's (``_KEYWORDS``), whose enum is required
        enum_labels = document['x-enum-labels'] = _enum_labels(value['x-enum-labels'], enum, (*path, 'x-enum-labels'),
                                                               home)
    if 'default' not in value:
        raise DeclarationError('missing', (*path, 'default'), 'an option has a default')
    try:
        default = _typed(kind, value['default'], minimum, maximum, decimals, enum)
    except _Refusal as refusal:
        raise DeclarationError('default', (*path, 'default'),
                               f'the default is a value of the option ({refusal.code})') from None
    document['default'] = default
    spec = OptionSpec(name=name, type=kind, default=default, label=_frozen(document['x-label']),
                      description=None if description is None else _frozen(description), unit=unit,
                      minimum=minimum, maximum=maximum, decimals=decimals, enum=enum,
                      enum_labels=None if enum_labels is None else _frozen(enum_labels))
    return spec, document


def _option_schema(value: Any, path: _Path,
                   home: Optional[str] = None) -> tuple[tuple[OptionSpec, ...], dict[str, Any]]:
    if not isinstance(value, Mapping):
        raise DeclarationError('schema', path, 'option_schema is {"type": "object", "additionalProperties": false, '
                                               '"properties": {...}}')
    for keyword in _object_keys(value, path, 'schema'):
        if keyword not in _SCHEMA_KEYWORDS:
            raise DeclarationError('schema', (*path, keyword), 'option_schema has type, additionalProperties and '
                                                               'properties, nothing else')
    for keyword in _SCHEMA_KEYWORDS:
        if keyword not in value:
            raise DeclarationError('missing', (*path, keyword), f'option_schema has {keyword}')
    if not isinstance(value['type'], str) or value['type'] != 'object':
        raise DeclarationError('schema', (*path, 'type'), 'option_schema\'s type is "object"')
    if value['additionalProperties'] is not False:
        raise DeclarationError('schema', (*path, 'additionalProperties'),
                               'option_schema\'s additionalProperties is false')
    properties = value['properties']
    at = (*path, 'properties')
    if not isinstance(properties, Mapping):
        raise DeclarationError('schema', at, 'option_schema\'s properties is an object')
    if len(properties) > MAX_OPTIONS:
        raise DeclarationError('options_count', at, f'a plugin has at most {MAX_OPTIONS} options')
    names = _object_keys(properties, at, 'option_name')
    for name in names:
        if not _OPTION_NAME.fullmatch(name) or len(name) > MAX_NAME:
            raise DeclarationError('option_name', (*at, name), 'an option\'s name is [a-z][a-z0-9_]*, at most '
                                                               f'{MAX_NAME} characters')
    specs, documents = [], {}
    for name in names:
        spec, documents[name] = _option(name, properties[name], (*at, name), home)
        specs.append(spec)
    return tuple(specs), {'additionalProperties': False, 'properties': documents, 'type': 'object'}


def _safe_integer(value: Any) -> Optional[int]:
    if (not jsjson.is_number(value) or (isinstance(value, int) and abs(value) > MAX_SAFE_INTEGER)
            or not jsjson.is_integer(value) or abs(jsjson.to_number(value)) > MAX_SAFE_INTEGER):
        return None
    return int(jsjson.to_number(value))


def _capabilities(group: str, value: Any, path: _Path) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise DeclarationError('capabilities', path, 'capabilities is an object')
    bounds = BOUNDS[group]
    for member in _object_keys(value, path, 'capabilities'):
        if member not in bounds:
            raise DeclarationError('capabilities', (*path, member), f'a plugin of {group} has the capabilities '
                                                                    f'{", ".join(bounds) or "none"}')
    capabilities: dict[str, Any] = {}
    for member in sorted(bounds):
        bound = bounds[member]
        at = (*path, member)
        if member not in value:
            capabilities[member] = _sorted(bound)
        elif isinstance(bound, Mapping):  # a range
            given = value[member]
            if not isinstance(given, Mapping):
                raise DeclarationError('capabilities', at, f'{member} is {{"minimum": ..., "maximum": ...}}')
            for key in _object_keys(given, at, 'capabilities'):
                if key not in bound:
                    raise DeclarationError('capabilities', (*at, key), f'{member} has minimum and maximum')
            ranged = {}
            for key in ('minimum', 'maximum'):
                if key not in given:
                    ranged[key] = bound[key]
                    continue
                number = _safe_integer(given[key])
                if number is None:
                    raise DeclarationError('capabilities', (*at, key), f'{member}.{key} is an integer')
                if not bound['minimum'] <= number <= bound['maximum']:
                    raise DeclarationError('capability_widens', (*at, key), f'{member} lies within '
                                           f'{bound["minimum"]} to {bound["maximum"]}, the bounds of {group}')
                ranged[key] = number
            if ranged['minimum'] > ranged['maximum']:
                raise DeclarationError('capabilities', at, f'{member}.minimum is at most its maximum')
            capabilities[member] = _sorted(ranged)
        else:  # a set
            given = value[member]
            if not isinstance(given, (list, tuple)) or not given:
                raise DeclarationError('capabilities', at, f'{member} is a nonempty list')
            seen: list[str] = []
            for index, item in enumerate(given):
                if not isinstance(item, str) or item in seen:
                    raise DeclarationError('capabilities', (*at, index), f'{member} lists distinct strings')
                if item not in bound:
                    raise DeclarationError('capability_widens', (*at, index), f'{member} is a subset of '
                                           f'{", ".join(bound)}, the bounds of {group}')
                seen.append(item)
            capabilities[member] = [item for item in bound if item in seen]
    return capabilities


def _outputs(value: Any, path: _Path, home: Optional[str] = None) -> dict[str, Any]:
    if not isinstance(value, Mapping) or not 1 <= len(value) <= MAX_OUTPUTS:
        raise DeclarationError('outputs', path, f'outputs is an object of 1 to {MAX_OUTPUTS} outputs')
    names = _object_keys(value, path, 'output_name')
    for name in names:
        if not _OPTION_NAME.fullmatch(name) or len(name) > MAX_NAME:
            raise DeclarationError('output_name', (*path, name), 'an output\'s name is [a-z][a-z0-9_]*, at most '
                                                                 f'{MAX_NAME} characters')
    outputs = {}
    for name in names:
        output, at = value[name], (*path, name)
        if not isinstance(output, Mapping):
            raise DeclarationError('output', at, 'an output is {"label": ..., "unit": ..., "direction": ...}')
        for member in _object_keys(output, at, 'output'):
            if member not in _OUTPUT_MEMBERS:
                raise DeclarationError('output', (*at, member), 'an output has label, unit and direction')
        for member in _OUTPUT_MEMBERS:
            if member not in output:
                raise DeclarationError('missing', (*at, member), f'an output has {member}')
        label = _texts(output['label'], (*at, 'label'), MAX_LABEL, home=home)
        unit = _unit(output['unit'], (*at, 'unit'), empty=True, home=home)
        direction = output['direction']
        if not isinstance(direction, str) or direction not in DIRECTIONS:
            raise DeclarationError('direction', (*at, 'direction'), f'direction is one of {", ".join(DIRECTIONS)}')
        outputs[name] = {'direction': direction, 'label': label, 'unit': unit}
    return outputs


def _suffixes(value: Any, path: _Path) -> list[str]:
    if not isinstance(value, (list, tuple)) or not 1 <= len(value) <= MAX_SUFFIXES:
        raise DeclarationError('suffixes', path, f'suffixes is a list of 1 to {MAX_SUFFIXES} suffixes')
    seen: list[str] = []
    for index, suffix in enumerate(value):
        if not isinstance(suffix, str) or not _SUFFIX.fullmatch(suffix) or len(suffix) > MAX_SUFFIX or suffix in seen:
            raise DeclarationError('suffixes', (*path, index), 'suffixes are distinct, lowercase, such as ".bvef", '
                                                               f'at most {MAX_SUFFIX} characters')
        seen.append(str(suffix))
    return seen


def check_declaration(group: Any, name: Any, document: Any, *, home: Optional[str] = None,
                      stored: bool = False) -> Declaration:
    """The checked declaration of the plugin ``name`` of ``group`` from its declaration document (the module's
    "The declaration document"), or ``DeclarationError``. ``home``: a text that no text of it may hold (the module's
    "no path"; one of a single character is none). ``stored``: the declaration of a stored record, whose ``api`` need
    not accept this interface's version (plan 0007, Q13); a probe and a selection check it."""
    group = _group(group)
    name = check_name(name)
    if not isinstance(document, Mapping):
        raise DeclarationError('declaration', (), 'a declaration is an object')
    members = MEMBERS[group]
    for member in _object_keys(document, (), 'member'):
        if member not in members:
            raise DeclarationError('member', (member,), f'a declaration of {group} has {", ".join(members)}')
    for member in members:
        if member not in document:
            raise DeclarationError('missing', (member,), f'a declaration of {group} has {member}')
    normalized: dict[str, Any] = {
        'api': _api(document['api'], ('api',), stored),
        'label': _texts(document['label'], ('label',), MAX_LABEL, home=home),
        'description': _texts(document['description'], ('description',), MAX_DESCRIPTION, multiline=True, home=home),
    }
    options, normalized['option_schema'] = _option_schema(document['option_schema'], ('option_schema',), home)
    normalized['capabilities'] = _capabilities(group, document['capabilities'], ('capabilities',))
    if group == 'noise_models':
        calibration = document['calibration']
        if not isinstance(calibration, str) or calibration not in CALIBRATIONS:
            raise DeclarationError('calibration', ('calibration',),
                                   f'calibration is one of {", ".join(CALIBRATIONS)}')
        normalized['calibration'] = calibration
    elif group == 'metrics':
        normalized['outputs'] = _outputs(document['outputs'], ('outputs',), home)
    else:
        normalized['suffixes'] = _suffixes(document['suffixes'], ('suffixes',))
        for member in ('read', 'write'):
            if document[member] is not True and document[member] is not False:
                raise DeclarationError('reader_or_writer', (member,), f'{member} is true or false')
            normalized[member] = document[member]
        if not (normalized['read'] or normalized['write']):
            raise DeclarationError('reader_or_writer', (), 'a format reads, writes or both')
    canonical = _sorted(normalized)
    text = jsjson.stringify(canonical)
    if _units(text) > MAX_DECLARATION:
        raise DeclarationError('size', (), f'a declaration is at most {MAX_DECLARATION} UTF-16 units as canonical '
                                           'JSON')
    return Declaration(group=group, name=name, options=options, document=_frozen(canonical), text=text)


# --- A plugin class ---------------------------------------------------------------------------------------------------

_PROTOCOLS: dict[str, Any] = {'noise_models': NoiseModel, 'metrics': LayoutMetric}
_METHODS = {'noise_models': ('covariance', 'describe'), 'metrics': ('compute', 'describe')}
_HALVES = (('read', CoordinateReader), ('write', CoordinateWriter))


def _implements(plugin: type, method: str, protocol: Any) -> bool:
    """Whether ``plugin`` has ``method``, other than the empty one of ``protocol`` it inherits by subclassing it."""
    found = getattr(plugin, method, None)
    return callable(found) and found is not getattr(protocol, method, None)


def declaration_document(plugin: Any, group: Any) -> dict[str, Any]:
    """The declaration document of ``plugin``, a class of ``group``: each member's class attribute, as it is (a
    property is no value, and the member is left out), and for a format whether it reads and writes. A noise model
    or a metric without a method of its protocol raises ``DeclarationError`` ``method``. The document is checked by
    ``check_declaration``."""
    group = _group(group)
    if not isinstance(plugin, type):
        raise DeclarationError('declaration', (), 'a plugin is a class')
    for method in _METHODS.get(group, ()):
        if not _implements(plugin, method, _PROTOCOLS[group]):
            raise DeclarationError('method', (method,), f'a plugin of {group} has the method {method}')
    document: dict[str, Any] = {}
    for member in MEMBERS[group]:
        if member in ('read', 'write'):
            continue
        value = getattr(plugin, member, _ABSENT)
        if value is not _ABSENT and not isinstance(value, property):
            document[member] = value
    if group == 'coordinate_formats':
        for member, protocol in _HALVES:
            document[member] = _implements(plugin, member, protocol)
    return document


def declare(plugin: Any, group: Any, name: Any) -> Declaration:
    """The checked declaration of ``plugin``, the class that the entry point ``name`` of ``group`` names."""
    group = _group(group)
    name = check_name(name)
    return check_declaration(group, name, declaration_document(plugin, group))


# --- Options ----------------------------------------------------------------------------------------------------------

class CanonicalOptions(Mapping):
    """The canonical options of a plugin: a read-only mapping from each declared option's name, in ASCII order, to a
    plain ``bool``, ``int`` (an integer), ``float`` (a number) or ``str``. ``text`` is its canonical JSON. It cannot be
    changed; a copy, a deep copy and a pickle are made again through its checks. Two are equal when their texts are,
    and it hashes as its text, so ``true`` and ``1`` differ as JSON has them; it equals no other mapping (compare
    ``dict(options)``)."""
    __slots__ = ('_values', '_text')

    def __init__(self, values: Mapping[str, OptionValue]):
        held = {}
        for name, value in values.items():
            if not isinstance(name, str) or type(value) not in (bool, int, float, str) \
                    or (type(value) is float and not math.isfinite(value)) \
                    or (type(value) is int and abs(value) > MAX_SAFE_INTEGER):
                raise TypeError('canonical options map names to plain bool, int, float or str values')
            held[name] = value
        if list(held) != sorted(held, key=_utf16):
            raise ValueError('canonical options are in name order')
        object.__setattr__(self, '_values', types.MappingProxyType(held))
        object.__setattr__(self, '_text', jsjson.stringify(held))

    def __getitem__(self, name: str) -> OptionValue:
        return self._values[name]

    def __iter__(self):
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return f'CanonicalOptions({self._text})'

    def __eq__(self, other: object) -> bool:
        if isinstance(other, CanonicalOptions):
            return self._text == other._text
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self._text)

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError('canonical options cannot be changed')

    def __delattr__(self, name: str) -> None:
        raise AttributeError('canonical options cannot be changed')

    def __reduce__(self):
        return CanonicalOptions, (dict(self._values),)

    @property
    def text(self) -> str:
        """The canonical JSON, as ``JSON.stringify`` writes the same object."""
        return self._text


def check_option(spec: OptionSpec, value: Any) -> OptionValue:
    """``value`` as the canonical value of the option ``spec``, or ``OptionError``."""
    try:
        return _typed(spec.type, value, spec.minimum, spec.maximum, spec.decimals, spec.enum)
    except _Refusal as refusal:
        raise OptionError(refusal.code, (spec.name,), f'{spec.name} is not a value of the option') from None


def canonical_options(declaration: Declaration, options: Any) -> CanonicalOptions:
    """The canonical form of ``options``, a mapping of option names to values as submitted (``{}`` for the
    defaults), under ``declaration``; or ``OptionError``: first an unknown name (the first in code-unit order), then
    each declared option in name order."""
    if not isinstance(options, Mapping):
        raise OptionError('options', (), 'options are an object')
    names = _keys(options)
    if names is None:
        raise OptionError('options', (), 'options are an object with string keys')
    specs = {spec.name: spec for spec in declaration.options}
    for name in names:
        if name not in specs:
            raise OptionError('unknown', (name,), f'{declaration.name} has no option {name!r}')
    return CanonicalOptions({spec.name: check_option(spec, options[spec.name]) if spec.name in options
                             else spec.default for spec in declaration.options})


# --- The corpus -------------------------------------------------------------------------------------------------------

CORPUS = Path(__file__).resolve().parents[4] / 'contracts' / 'fixtures' / 'plugin-options.json'
CORPUS_VERSION = 'eeglayoutlab-plugin-options/1'


def _case_input(case: Mapping[str, Any], member: str) -> Any:
    """A case's input: ``<member>`` as a JSON value, or ``<member>_json`` as JSON text, for numbers a value cannot
    keep through the writer (``-0``, ``1e400``, ``1.0``)."""
    if (member in case) == (f'{member}_json' in case):
        raise ValueError(f'case {case.get("case")!r} has {member} or {member}_json, one of them')
    return jsjson.parse(case[f'{member}_json']) if f'{member}_json' in case else case[member]


def _expected(corpus: Mapping[str, Any]) -> dict[str, Any]:
    """The corpus with every expectation written by this module."""
    if not isinstance(corpus, Mapping) or corpus.get('version') != CORPUS_VERSION:
        raise ValueError(f'the corpus is {CORPUS_VERSION}')
    cases = [case['case'] for part in ('declarations', 'options') for case in corpus[part]]
    if len(set(cases)) != len(cases):
        raise ValueError('each case of the corpus has a name of its own')
    declared: dict[str, Declaration] = {}
    declarations = []
    for case in corpus['declarations']:
        try:
            declaration = check_declaration(case['group'], case['name'], _case_input(case, 'declaration'))
        except DeclarationError as error:
            expect: dict[str, Any] = {'refused': error.code, 'at': error.at}
        else:
            declared[case['case']] = declaration
            expect = {'canonical': declaration.text}
        declarations.append({**{key: item for key, item in case.items() if key != 'expect'}, 'expect': expect})
    options = []
    for case in corpus['options']:
        if case['plugin'] not in declared:
            raise ValueError(f'case {case["case"]!r} names {case["plugin"]!r}, which is no accepted declaration')
        try:
            canonical = canonical_options(declared[case['plugin']], _case_input(case, 'options'))
        except OptionError as error:
            expect = {'refused': error.code, 'at': error.at}
        else:
            expect = {'canonical': canonical.text}
        options.append({**{key: item for key, item in case.items() if key != 'expect'}, 'expect': expect})
    return {
        'version': CORPUS_VERSION,
        'about': corpus.get('about', ''),
        'api_version': API_VERSION,
        'limits': _sorted(LIMITS),
        'bounds': _sorted(BOUNDS),
        'reasons': {'declaration': list(DECLARATION_REASONS), 'options': list(OPTION_REASONS)},
        'declarations': declarations,
        'options': options,
    }


_HEADS = ('case', 'group', 'name', 'plugin')


def _member(key: str, value: Any) -> str:
    return f'{jsjson.stringify(key)}: {jsjson.stringify(value)}'


def _case_text(case: Mapping[str, Any]) -> str:
    """A case in a few lines: its name and plugin, then each input and its expectation, one a line."""
    head = ', '.join(_member(key, case[key]) for key in case if key in _HEADS)
    lines = [head, *(_member(key, case[key]) for key in case if key not in _HEADS)]
    return '    {' + ',\n     '.join(lines) + '}'


def corpus_text(text: str) -> str:
    """The corpus whose text is ``text``, with every expectation (and the limits, bounds and reason codes) as this
    module writes them: the text ``--write`` writes. It is JSON with one member a line and a case in a few lines, so
    that a change of one expectation is one line of a diff."""
    corpus = _expected(jsjson.parse(text))
    members = []
    for key, value in corpus.items():
        if key in ('declarations', 'options'):
            members.append(f'  {jsjson.stringify(key)}: [\n' + ',\n'.join(map(_case_text, value)) + '\n  ]')
        else:
            members.append(f'  {_member(key, value)}')
    return '{\n' + ',\n'.join(members) + '\n}\n'


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='Write or check the expectations of the corpus of plugin '
                                                 'declarations and options.')
    parser.add_argument('--corpus', type=Path, default=CORPUS, help='the corpus file')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--write', action='store_true', help='write every expectation')
    action.add_argument('--check', action='store_true', help='fail when an expectation is not this module\'s')
    args = parser.parse_args(argv)
    try:
        text = args.corpus.read_text(encoding='utf-8')
        written = corpus_text(text)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'the corpus {args.corpus} cannot be read: {error}', file=sys.stderr)
        return 1
    if args.write:
        args.corpus.write_text(written, encoding='utf-8')
        print(f'wrote {args.corpus}')
        return 0
    if written != text:
        print(f'{args.corpus} holds expectations this module does not give; run: '
              'python -m eeglayoutlab.adapters.extensions.options --write', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
