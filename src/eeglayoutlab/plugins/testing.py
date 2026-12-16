"""The conformance kit of plugins (design 0006, section 9): plain functions that a plugin's own tests call, and that
``eeglayoutlab plugins check`` runs. Each checks rules of ``eeglayoutlab.plugins`` and raises ``AssertionError`` that
says what failed, so that a test runner reports a failure; it returns ``None`` when the rules hold.

**A plugin class** (no installation needed):

- ``check_api_range(plugin)``: the range of interface versions it declares (plan 0006, slice 1).
- ``check_declaration(plugin, group, *, name)``: the range, the host's check of the declaration (the declaration
  document as the probe reads it, ``adapters.extensions.options``), construction with the defaults, and the
  canonical form of every option set the kit uses.
- ``check_noise_model(plugin)``, ``check_metric(plugin)`` and ``check_format(plugin)``: the declaration as above, then
  the plugin run on the kit's scenes (below) with the host's own checks of what it gives (design 0006, section 2);
  the same bytes again when the calls are reversed on a second instance and repeated on the first; for a format, a
  writer's file names, the round trips of a format that reads and writes, and the refusal of malformed input; and
  its declaration read the same after it ran. ``options`` (a mapping) runs one option set instead of the kit's.

**An installed entry** (``distribution``, ``group``, ``name``):

- ``resolver_report`` and ``check_resolution``: the resolver's report, read in this interpreter (slice 3).
- ``audit``: the contract under an audit hook (slice 3; below); what it saw outside the contract, each a ``Finding``
  whose ``code`` is one of ``FINDING_CODES``.
- ``check_fresh_processes``: the entry loaded as the host loads it (``running.in_process``) in fresh processes of
  this interpreter, one for each of ``PYTHONHASHSEED`` ``0``, ``1`` and ``2``: the canonical bytes of every value it
  gives on the kit's scenes are the same in each, and so is the digest of its declaration.
- ``check_distribution``: the whole kit on each entry of an installed distribution, in a fresh process of this
  interpreter: the resolver, the load, the declaration, the values and the calls under the audit, the fresh
  processes and the hash seed. That process is ``python -m eeglayoutlab.plugins.testing [--answer-fd N]
  [--seconds S] DISTRIBUTION [GROUP NAME]``, which ``eeglayoutlab plugins check`` starts in the environment of the
  plugin too: it prints a line for each check, writes its answer (``eeglayoutlab-plugin-kit/1``: each entry's
  checks, each ``{check, passed, message}`` with ``check`` one of ``CHECKS``, in that order, and for a format that
  reads and does not write a ``note``, which its ``PASS`` line adds: checked on malformed input only,
  ``_READS_ONLY``) as one JSON line on the descriptor ``N``, and exits 0 when every rule holds and it said so, 1 when
  one fails or the kit stopped, and 2 for misuse. Its options are taken only as written, never abbreviated (plan
  0007, S5). Its report is printed as ``eeglayoutlab plugins`` prints, control and format characters escaped
  (``_printable``).

**Fresh processes** (``check_fresh_processes``, and the kit's process that ``check_distribution`` starts) import the
``eeglayoutlab`` this process imported, alone, from its directory, whatever the interpreter's own path holds, as
``jobs.launch.LOADER`` starts a module in the installed form (``_IMPORT``): a checkout, an installed package and a
computing interpreter that has no ``eeglayoutlab`` of its own (``EEG_COMPUTE_PYTHON``, a managed runtime) alike; each
fresh process checks that it did. Each runs in a session of its own, its output in temporary files; whether it
answered, ran past its time or this process was interrupted, its whole process group is ended (``SIGTERM``, then
``SIGKILL``), so nothing it started outlives it. The kit's process ends the groups of its own fresh processes when
it is ended by ``SIGTERM``; when the process that started it is gone (``SIGKILL``, which no handler sees), it and each
fresh process notice within 0.5 s and end their own groups (``_watch_parent``). **Time.** A fresh process has at most ``_PROCESS_SECONDS`` (300 s). ``--seconds S``
is the time the whole run may take: the kit keeps ``_RESERVE_SECONDS`` (30 s) of it for its answer, and gives each
fresh process what is left, at most 300 s; one not started for want of time fails ``processes`` and ``hash_seed``
with that reason, so the verdict is the kit's, before the starter's limit. ``plugins check`` gives one entry
``jobs.extensions.KIT_SECONDS`` (1200 s: the kit's own run of the plugin, 3 × 300 s and the reserve);
``check_distribution`` gives the whole distribution ``_DISTRIBUTION_SECONDS`` (1800 s). The kit's own run of the
plugin in its process has no limit of its own: past the whole time, the starter's limit ends it without a verdict.

**A plugin's exceptions.** Whatever a call of the plugin's code raises, ``SystemExit`` and ``GeneratorExit``
included, is the plugin's failure of the rule checked (a refusal, for malformed input); a genuine interruption, a
``KeyboardInterrupt`` that is no ``Exception`` (the host's ``running._interrupt``), alone passes.

**The kit's scenes** (slice 11), the same on every platform and with every numpy: the 64 standard64 positions on
Ernie (``golden.standard64`` of the package's ``ernie-mni-mapping.json``) and four random layouts of 8, 16, 37 and 64
electrodes, drawn with the seeds 1, 2, 3 and 4 from splitmix64 (integers only): that many standard64 positions in a
shuffled order, each coordinate moved by up to 2 mm, in 2, 2, 3 and 4 balanced regions. 48 dictionary sources and
12 generation sources (seed 5) lie in a ball of 60 mm below the centre of the standard64 positions; a field is
``1 / (4 pi 0.33 r)`` in V/(A m) with ``r`` in metres, with source weights in [0.5, 1.5), a source moment of 1e-8
A m, and sigma^2 0.01 times the moment squared times the mean squared reference field (each sum ``math.fsum``). A
noise model receives the reference's own scene and a scene of each layout; a metric the standard64 layout and each
random layout as evaluated layouts (synthetic nominal scores by the layout's place among the five, the third random
layout's with the nullable ones ``None``), under the seed the host derives from the request seed 42 and the options
the plugin is constructed with. **Within the declared range.** Both are computed on the layouts within their declared
``electrodes``, from ``m`` to ``n``: standard64 when ``n`` is 64, and the four random layouts, each drawn with its own
seed and regions at its own size brought within the range, ``min(max(K, m), n)`` electrodes (the first that many of
its shuffled order), named ``random-<K>`` at its own size and ``random-<K> (seed <s>)`` otherwise. Over the whole
range, 8 to 64, these are the five layouts above; a plugin of 32 to 32 electrodes gets four random layouts of 32. A
check computed on no layout fails ``values``. Each call receives a scene or an evaluated layout of its own, as the
host builds one for each call, and a covariance is checked against the kit's own K, sigma^2 and ``is_reference``,
kept before the call as the host keeps them, whatever the plugin does to what it was given. A writer
writes four designs of the same positions (64 points named, 16 named, 8 unnamed, 37 named), each as the host's
export gives it (``layout_files.exportable_layout``, then ``formats.writer_design``); a reader reads what it wrote.
The option sets are the defaults and each option alone at its bounds (an enum's first and last values, a boolean's
two); a plugin may refuse an option set at a bound with ``PluginOptionError``, but not its defaults (``declaration``)
nor the options a caller gives (``values``).

**Calls.** A second instance with the same options makes the calls in reverse order, then the first instance repeats
them: each must give the bytes of the first, in-order call. Where that call succeeded, a second instance that cannot
be built, or a reversed or repeated call that raises or gives what the host refuses, fails ``calls`` too.

**Bytes.** A covariance is compared as its float64 bytes, a metric's outputs as float64 bytes in the declared order,
points as their names, unit, frame, float64 coordinates and landmarks and int64 regions, files as their names and
UTF-8 texts, the number of points or files first and each part's length before it, so that one file is never taken
for two; ``describe()`` is checked and not compared (its times and diagnostics). A round trip holds when every
name written is read back, in order, and each coordinate (in millimetres) within ``0.01`` mm of the design's; in a
head frame, each distance between two points within ``0.02`` mm.

**What a reader reads** is taken as the host takes a plugin's read (plan 0006, slice 10), the same functions in the
same order: the input files as the host decodes them (``layout_files.decoded_files``: names, sizes, strict UTF-8, a
leading BOM removed, which the reader does not see), the value's form (``formats._copy_points``), then the host's path
from points to a design (``layout_files.design_from_points``: 8 to 64 points; the names' rules, distinct up to ASCII
case, before the registration of a head frame; the regions; the design's own checks), with one region
(``_REGION_COUNT``, 1, which the host takes for 8 to 64 points) where the points carry none, as a person chooses a
region count for them. Files given must be read to points the host takes (``values``), and so must what a reader
reads back of what it wrote (``round_trip``). The malformed inputs are an empty file, a line of text and control
characters, each named with the format's first suffix (and those given): each is refused when the host refuses the
input files, the reader raises an ``Exception``, or the host refuses what it gives.

**The audit** (``audit``) watches the plugin run. Inside ``with audit(distribution, group, name):`` an audit hook
(``sys.addaudithook``) records the files opened, the processes started, the sockets made and used, the native
libraries loaded and the changes of the environment, and the modules loaded are compared with those before. At the
end, what lies outside what the resolver found is reported: a module of the host other than
``eeglayoutlab.plugins``, a module of the plugin that its code does not import by a statement, a module or a file of
a distribution its identity does not name, a file of the plugin's that is not a module or a declared resource, and
every process, socket, native library and change of the environment. It is a diagnostic for cooperative plugins,
not enforcement (design 0006, P7): a plugin can hide from it, and a clock or the global random state leaves no
event. A hook cannot be removed, so the kit adds one, once, at the first audit, and it records nothing outside an
audit and never raises; audits may nest, and each sees what its own block does, not what the kit reads for an audit
inside it. ``check_distribution`` audits the plugin's calls, not its import, which the host's verifying loader does.

Inside an audit, modules are imported with ``sys.pycache_prefix`` set to a fresh, empty directory of the audit's own,
so that the plugin runs from the sources the resolver hashed and not from a bytecode cache beside them; the bytecode
the interpreter writes there (its temporary ``*.pyc.<n>`` files among it) is not reported, and the directory is
removed at the end. The probe, the worker and the API that run plugins (plan 0006, slices 5 and 7) import them the
same way.

The kit may call the host's private code (the canonical form, the resolver, the runner's checks, the rules of a
writer's file names, the import of a reader's points), which a plugin itself never imports. It imports that code
inside its functions only, so that importing the kit loads nothing of the host and sets nothing
(tests/cli/test_package_layers.py, tests/test_science_import.py). JSON the host wrote (a declaration's or a canonical
form's text) it reads as the host does (``_parsed``, ``schemas.jsjson.parse``): every number a double.
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import math
import os
import struct
import sys
import time
from typing import Any, Callable, Iterator, Mapping, Optional, Sequence

from . import API_VERSION, EvaluatedLayout, HeadPoints, NoiseScene, PluginOptionError, TextFile, _accepts

__all__ = ['check_api_range', 'check_declaration', 'check_noise_model', 'check_metric', 'check_format',
           'check_fresh_processes', 'check_distribution', 'resolver_report', 'check_resolution', 'audit',
           'Finding', 'FINDING_CODES', 'CHECKS']

# The codes of what an audit finds (``Finding.code``): a module imported, a file opened, a process started, a socket
# made or used, a native library loaded, a change of the environment (``resolver.AUDIT_KINDS``, which a test holds
# equal; this module does not import that one when it is imported).
FINDING_CODES = ('import', 'open', 'process', 'network', 'native', 'environment')
# The checks of the kit's answer (``eeglayoutlab-plugin-kit/1``), each entry's ``check``, in the order they run. An
# entry lists those that ran: a check that cannot run without an earlier one is left out, only a format has
# ``names``, ``round_trip`` and ``malformed``, and an entry reached after the kit's time was spent has ``processes``
# alone, failed. A reader of the answer takes a check it does not know as it takes the others (plan 0007, S9).
CHECKS = ('resolver', 'load', 'declaration', 'values', 'calls', 'names', 'round_trip', 'malformed', 'audit',
          'processes', 'hash_seed')

_GROUPS = ('noise_models', 'metrics', 'coordinate_formats')
# The kit's scenes (the module's docstring): (electrodes, seed) of each random layout and its regions.
_RANDOM_LAYOUTS = ((8, 1, 2), (16, 2, 2), (37, 3, 3), (64, 4, 4))
_SOURCES, _GENERATION, _SOURCE_SEED = 48, 12, 5
_SOURCE_RADIUS_MM, _SOURCE_DEPTH_MM, _JITTER_MM = 60.0, 20.0, 2.0
_FOUR_PI_SIGMA = 4.0 * 3.141592653589793 * 0.33
_MOMENT_AM = 1e-8
_REQUEST_SEED = 42
# The label of the option set a caller gives (``options``), which a plugin may not refuse.
_GIVEN = 'the options given'
# The region count the host is given for a reader's points without regions (the module's "What a reader reads").
_REGION_COUNT = 1
# The fresh processes and their hash seeds; the round trip's bounds; the time a fresh process may take, what the kit
# keeps of its whole time for its answer, the whole time ``check_distribution`` gives, and how long a process group
# is given to end after ``SIGTERM`` (the module's "Fresh processes").
_HASH_SEEDS = ('0', '1', '2')
_ROUND_TRIP_MM = 0.01
_PROCESS_SECONDS = 300
_RESERVE_SECONDS = 30
_DISTRIBUTION_SECONDS = 1800
_GRACE_SECONDS = 2.0
# What is kept of a fresh process's standard output and error.
_OUTPUT_LIMIT, _ERRORS_LIMIT = 1 << 20, 1 << 16
_CHILD = 'eeglayoutlab-kit-child '
_ANSWER = 'eeglayoutlab-plugin-kit/1'
_MASK = (1 << 64) - 1
# How a fresh process imports ``eeglayoutlab``: alone, from the package directory given as its first argument, as
# ``jobs.launch.LOADER`` imports it from the code tree it names (the module's "Fresh processes"). Then
# ``_CHILD_CODE`` runs a fresh process of ``check_fresh_processes`` (``_child``), and ``_MODULE_CODE`` this module
# as ``python -m`` runs it, with the arguments that follow.
_IMPORT = ('import importlib.util, os, sys\n'
           'package = sys.argv.pop(1)\n'
           "spec = importlib.util.spec_from_file_location('eeglayoutlab', os.path.join(package, '__init__.py'),\n"
           '                                              submodule_search_locations=[package])\n'
           "sys.modules['eeglayoutlab'] = importlib.util.module_from_spec(spec)\n"
           "spec.loader.exec_module(sys.modules['eeglayoutlab'])\n")
_CHILD_CODE = _IMPORT + ('from eeglayoutlab.plugins import testing\ntesting._watch_parent()\n'
                         'sys.exit(testing._child(sys.argv[1:]))\n')
_MODULE_CODE = _IMPORT + ("import runpy\n"
                          "runpy.run_module('eeglayoutlab.plugins.testing', run_name='__main__', alter_sys=True)\n")
# The process groups of the kit's processes under way (``_process``), which ``SIGTERM`` ends (``_terminated``).
_RUNNING: list[int] = []


def _name(plugin: Any) -> str:
    return getattr(plugin, '__qualname__', None) or type(plugin).__qualname__


def check_api_range(plugin: Any) -> None:
    """``plugin``, a plugin class, declares ``api``: a range in the grammar of a data package's ``accepts_code``,
    every clause of it in the grammar, that this interface's ``API_VERSION`` meets."""
    from ..adapters.extensions import options  # the range to declare, in a failure's message
    declared = getattr(plugin, 'api', None)
    if not isinstance(declared, str):
        raise AssertionError(f"{_name(plugin)} declares no 'api', the range of interface versions it accepts "
                             f"(such as '{options.API_RANGE}')")
    # Clause by clause, since the grammar's reader stops at the first clause that fails.
    for clause in declared.split(','):
        try:
            _accepts(clause, API_VERSION)
        except ValueError:
            raise AssertionError(f'{_name(plugin)}.api {declared!r} has a clause outside the grammar: {clause!r}') \
                from None
    if not _accepts(declared, API_VERSION):
        raise AssertionError(f'{_name(plugin)}.api {declared!r} does not accept this interface, {API_VERSION}: '
                             f'declare {options.API_RANGE!r}')


# --- Findings ---------------------------------------------------------------------------------------------------------

class _Findings:
    """What failed, by rule (``declaration``, ``values``, ``calls``, ``names``, ``round_trip``, ``malformed``), in
    the order found; the first few of each rule are kept."""

    KEPT = 12

    def __init__(self) -> None:
        self.by_rule: dict[str, list[str]] = {}

    def add(self, rule: str, message: str) -> None:
        held = self.by_rule.setdefault(rule, [])
        if len(held) < self.KEPT:
            held.append(message)
        elif len(held) == self.KEPT:
            held.append('...')

    def failed(self, rule: str) -> bool:
        return bool(self.by_rule.get(rule))

    def text(self, rules: Optional[Sequence[str]] = None) -> str:
        return '\n'.join(f'{rule}: FAIL: ' + '\n  '.join(messages) for rule, messages in self.by_rule.items()
                         if messages and (rules is None or rule in rules))

    def raise_any(self, plugin: Any) -> None:
        if any(self.by_rule.values()):
            raise AssertionError(f'{_name(plugin)} breaks the kit\'s rules:\n{self.text()}')


def _interrupted(error: BaseException) -> bool:
    """A genuine interruption, which passes whatever the kit is doing; anything else a plugin raises is its failure
    (the module's "A plugin's exceptions"; the host's ``running._interrupt``)."""
    from ..adapters.extensions import running

    return running._interrupt(error)


def _error(error: BaseException) -> str:
    """``Type: text`` of ``error``, on one line and cut short; an exception whose text raises is said to be one."""
    from ..adapters.extensions import running

    name = running._type_name(error)
    try:
        text = str(error)
    except BaseException as failure:  # noqa: BLE001 - its __str__ is the plugin's
        if _interrupted(failure):
            raise
        text = '(its text cannot be read)'
    text = text.replace('\r', ' ').replace('\n', ' ')
    return f'{name}: {text[:300]}' if text else name


def _called(function: Callable[[], Any]) -> tuple[Any, Optional[str]]:
    """``(value, None)`` of a call of the plugin's code, or ``(None, 'raised ...')`` whatever it raised but a genuine
    interruption."""
    try:
        return function(), None
    except BaseException as error:  # noqa: BLE001 - the plugin's: SystemExit and GeneratorExit included
        if _interrupted(error):
            raise
        return None, f'raised {_error(error)}'


def _printable(value: object) -> str:
    """``value`` as text that a terminal shows as it is: control and format characters escaped (a lone surrogate
    among them), as ``eeglayoutlab plugins`` prints every line (``cli/plugins.py``)."""
    import unicodedata

    return ''.join(character if unicodedata.category(character)[0] != 'C' else
                   repr(character)[1:-1] for character in str(value))


# --- The declaration --------------------------------------------------------------------------------------------------

def _declaration_digest(plugin: Any, group: str) -> Optional[str]:
    """The digest of the declaration document of ``plugin`` as the probe reads it (``None`` when it reads none)."""
    from ..adapters.extensions import identity, loader

    document, refusal = loader.declaration_document(plugin, group)
    if refusal is not None:
        return None
    try:
        return identity.declaration_sha256(document)
    except (ValueError, TypeError, RecursionError):
        return None


def _declared(plugin: Any, group: str, name: str) -> Any:
    """The host's checked ``Declaration`` of ``plugin``, read as the probe reads it; ``AssertionError`` otherwise."""
    from ..adapters.extensions import loader, options

    if group not in _GROUPS:
        raise ValueError(f'a plugin\'s group is one of {", ".join(_GROUPS)}')
    try:
        check_api_range(plugin)
    except AssertionError as error:
        raise AssertionError(f'{_name(plugin)}: declaration: {error}') from None
    document, refusal = loader.declaration_document(plugin, group)
    if refusal is not None:
        code, place = refusal
        raise AssertionError(f'{_name(plugin)}: declaration: the host reads no declaration of {group} from it '
                             f'({code}{" " + place if place else ""})')
    try:
        return options.check_declaration(group, name, document)
    except options.DeclarationError as error:
        place = '.'.join(str(part) for part in error.at) if isinstance(getattr(error, 'at', None), tuple) \
            else str(getattr(error, 'at', ''))
        raise AssertionError(f'{_name(plugin)}: declaration: the host refuses it: {error.code} at '
                             f'{place or "the whole"}: {error}') from None


def _option_sets(declaration: Any, given: Optional[Mapping[str, Any]]) -> list[tuple[str, Any]]:
    """``[(label, canonical options)]``: ``given`` alone, or the defaults and each option at its bounds (the module's
    docstring), each canonical once."""
    from ..adapters.extensions import options

    if given is not None:
        try:
            return [(_GIVEN, options.canonical_options(declaration, given))]
        except options.OptionError as error:
            raise AssertionError(f'the options given are refused by the declaration: {error.code}: {error}') \
                from None
    sets = [('defaults', declaration.defaults)]
    seen = {sets[0][1].text}
    for spec in declaration.options:
        if spec.enum:
            corners: list = [spec.enum[0], spec.enum[-1]]
        elif spec.type == 'boolean':
            corners = [False, True]
        else:
            corners = [value for value in (spec.minimum, spec.maximum) if value is not None]
        for value in corners:
            canonical = options.canonical_options(declaration, {spec.name: value})
            if canonical.text not in seen:
                seen.add(canonical.text)
                sets.append((f'{spec.name}={json.dumps(canonical[spec.name])}', canonical))
    return sets


def _constant(name: str) -> Any:
    raise ValueError(f'JSON.parse rejects {name}')


def _parsed(text: str) -> Any:
    """JSON the host wrote (a declaration's or a canonical form's text) read as the host reads it
    (``schemas.jsjson.parse``, ``JSON.parse``): every number a double, so that the text of a double beyond 2^53,
    ``1000000000000000100``, is that double again, not an integer that ``canonical_options`` refuses as unsafe. The
    kit's functions may not import ``schemas`` (``tests/cli/test_package_layers.py``); ``tests/plugins/test_kit.py``
    holds the two equal."""
    return json.loads(text, parse_int=float, parse_constant=_constant)


def _typed(declaration: Any, canonical: Any) -> Mapping[str, Any]:
    """The options a plugin is constructed with, as the host types the canonical options of a request
    (``running.typed_options``), which a metric's seed is derived from too (``running.metric_seed``)."""
    from ..adapters.extensions import running

    typed = running.typed_options(_parsed(declaration.text), _parsed(canonical.text))
    if typed is None:  # the host's own form of canonical options: never, unless the host is wrong
        raise AssertionError(f'the canonical options {canonical.text} are not the declaration\'s')
    return typed


def check_declaration(plugin: Any, group: str, *, name: str = 'example.plugin') -> None:
    """``plugin``, a class of ``group`` that the entry point ``name`` names, declares what the host accepts: ``api``
    meets this interface (``check_api_range``), the declaration document the probe reads from it passes the host's
    check, the class is constructed with its defaults, and every option set the kit uses (the defaults and each option
    at its bounds) has one canonical form, which the host's checks of a request take as it is."""
    from ..adapters.extensions import options

    declaration = _declared(plugin, group, name)
    for label, canonical in _option_sets(declaration, None):
        again = options.canonical_options(declaration, _parsed(canonical.text))
        if again != canonical:
            raise AssertionError(f'{_name(plugin)}: declaration: the options {label} are not canonical again '
                                 f'({canonical.text}, then {again.text})')
        typed = _typed(declaration, canonical)
        if label != 'defaults':
            continue
        try:
            plugin(typed)
        except PluginOptionError as error:
            raise AssertionError(f'{_name(plugin)}: declaration: the plugin refuses its defaults '
                                 f'{canonical.text}: {_error(error)}') from None
        except BaseException as error:  # noqa: BLE001 - the plugin's: SystemExit and GeneratorExit included
            if _interrupted(error):
                raise
            raise AssertionError(f'{_name(plugin)}: declaration: constructed with its defaults {canonical.text}, '
                                 f'the plugin raised {_error(error)}') from None


# --- The kit's scenes -------------------------------------------------------------------------------------------------

class _Draws:
    """splitmix64: integers and exact doubles in [0, 1), the same on every platform and with every numpy."""

    def __init__(self, seed: int):
        self.state = seed & _MASK

    def integer(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & _MASK
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK
        return z ^ (z >> 31)

    def uniform(self) -> float:
        return (self.integer() >> 11) * 2.0 ** -53

    def shuffled(self, count: int) -> list[int]:
        order = list(range(count))
        for index in range(count - 1, 0, -1):
            other = self.integer() % (index + 1)
            order[index], order[other] = order[other], order[index]
        return order


class _Layout:
    """A layout of the kit's: its place among the five (``slot``: 0 standard64, 1 to 4 the random layouts of
    ``_RANDOM_LAYOUTS``, which picks its synthetic scores), and its fields from the sources."""

    def __init__(self, label: str, names: list[str], xyz: Any, regions: list[int], slot: int, field: Any,
                 generation_field: Any):
        self.label, self.names, self.xyz, self.regions, self.slot = label, names, xyz, regions, slot
        self.field, self.generation_field = field, generation_field


class _Scenes:
    """The kit's scenes (the module's docstring), built once per process; a random layout of a size other than its
    own is drawn when a plugin's declared ``electrodes`` first need it (``within``)."""

    def __init__(self) -> None:
        import numpy as np

        from ..adapters import resources

        with open(resources.path('webapp/public/data/ernie-mni-mapping.json'), encoding='utf-8') as stream:
            mapping = json.load(stream)
        golden, marks = mapping['golden']['standard64'], mapping['landmarks']['native_mm']
        # Ernie's own landmarks, for the host's import of points in a head frame (``_warm``).
        self.landmarks = {mark: [float(v) for v in marks[key]]
                          for mark, key in (('NAS', 'Nz'), ('LPA', 'LPA'), ('RPA', 'RPA'))}
        names, reference = [str(name) for name in golden['names']], [[float(v) for v in p] for p in golden['xyz_mm']]
        self.names, self.points = names, reference
        self.reference = np.array(reference, dtype=np.float64)
        # The sources first (their own draws, seed 5), so that each layout is made with its fields.
        centre = [math.fsum(point[axis] for point in reference) / 64 for axis in range(3)]
        centre[2] -= _SOURCE_DEPTH_MM
        draws = _Draws(_SOURCE_SEED)
        self.sources = self._ball(draws, centre, _SOURCES)
        self.generation = self._ball(draws, centre, _GENERATION)
        self.weights = np.array([0.5 + draws.uniform() for _ in range(_SOURCES)], dtype=np.float64)
        self.generation_weights = np.array([0.5 + draws.uniform() for _ in range(_GENERATION)], dtype=np.float64)
        self.reference_field = self.field(self.reference, self.sources)
        self.reference_generation_field = self.field(self.reference, self.generation)
        squares = (self.reference_field * self.reference_field).ravel().tolist()
        self.variance = 0.01 * _MOMENT_AM * _MOMENT_AM * (math.fsum(squares) / len(squares))
        self._drawn: dict[tuple[int, int], _Layout] = {}
        # The five layouts of the whole range (8 to 64): standard64 and each random layout of its own size.
        self.layouts = [self._made('standard64', names, self.reference, [index * 4 // 64 for index in range(64)], 0)]
        self.layouts += [self.random(slot, count) for slot, (count, _, _) in enumerate(_RANDOM_LAYOUTS, start=1)]

    def _made(self, label: str, names: list[str], xyz: Any, regions: list[int], slot: int) -> _Layout:
        return _Layout(label, names, xyz, regions, slot, self.field(xyz, self.sources),
                       self.field(xyz, self.generation))

    def random(self, slot: int, count: int) -> _Layout:
        """The random layout ``slot`` (1 to 4) of ``count`` electrodes, drawn with the seed and the regions of
        ``_RANDOM_LAYOUTS[slot - 1]``: the first ``count`` standard64 positions of its shuffled order, each moved.
        Its label is ``random-<count>`` at its own size, else ``random-<count> (seed <seed>)``."""
        import numpy as np

        key = (slot, count)
        if key not in self._drawn:
            own, seed, regions = _RANDOM_LAYOUTS[slot - 1]
            draws = _Draws(seed)
            chosen = draws.shuffled(64)[:count]
            xyz = [[self.points[index][axis] + (draws.uniform() - 0.5) * (2.0 * _JITTER_MM) for axis in range(3)]
                   for index in chosen]
            label = f'random-{count}' if count == own else f'random-{count} (seed {seed})'
            self._drawn[key] = self._made(label, [self.names[index] for index in chosen],
                                          np.array(xyz, dtype=np.float64),
                                          [index * regions // count for index in range(count)], slot)
        return self._drawn[key]

    @staticmethod
    def _ball(draws: _Draws, centre: list[float], count: int) -> Any:
        import numpy as np

        found = []
        while len(found) < count:
            u = [2.0 * draws.uniform() - 1.0 for _ in range(3)]
            if u[0] * u[0] + u[1] * u[1] + u[2] * u[2] <= 1.0:
                found.append([centre[axis] + _SOURCE_RADIUS_MM * u[axis] for axis in range(3)])
        return np.array(found, dtype=np.float64)

    @staticmethod
    def field(xyz: Any, sources: Any) -> Any:
        """``1 / (4 pi sigma r)``, elementwise operations only (each rounded as IEEE 754 rounds it)."""
        import numpy as np

        dx = xyz[:, None, 0] - sources[None, :, 0]
        dy = xyz[:, None, 1] - sources[None, :, 1]
        dz = xyz[:, None, 2] - sources[None, :, 2]
        return 1.0 / (_FOUR_PI_SIGMA * (np.sqrt(dx * dx + dy * dy + dz * dz) / 1000.0))

    def within(self, declaration: Any) -> list[_Layout]:
        """The layouts a noise model's or a metric's values are computed on (the module's "The kit's scenes"),
        within its declared ``electrodes`` ``[low, high]``: standard64 when 64 lies within them, then each random
        layout with its own seed and regions, of its own size brought within them (``min(max(K, low), high)``). None
        when the kit's scenes, ``evaluate`` on Ernie, lie outside its declared ``actions`` or ``heads`` (which API
        1.0.0 does not allow), and a check on none fails (``_no_layout``)."""
        capabilities = declaration.document.get('capabilities', {})
        if 'evaluate' not in capabilities.get('actions', ('evaluate',)) or \
                'ernie' not in capabilities.get('heads', ('ernie',)):
            return []
        bounds = dict(capabilities.get('electrodes') or {})
        low, high = bounds.get('minimum', 8), bounds.get('maximum', 64)
        return ([self.layouts[0]] if low <= 64 <= high else []) + [
            self.random(slot, min(max(count, low), high)) for slot, (count, _, _) in enumerate(_RANDOM_LAYOUTS, 1)]

    def noise(self, layout: Optional[_Layout]) -> NoiseScene:
        """A new scene, as the host builds one for each call: the reference's own (``layout`` ``None``) or that of
        ``layout``."""
        if layout is None:
            return NoiseScene(xyz_mm=self.reference, field=self.reference_field, source_weights=self.weights,
                              variance_v2=self.variance, source_moment_am=_MOMENT_AM, is_reference=True,
                              reference_xyz_mm=self.reference, reference_field=self.reference_field)
        return NoiseScene(xyz_mm=layout.xyz, field=layout.field, source_weights=self.weights,
                          variance_v2=self.variance, source_moment_am=_MOMENT_AM, is_reference=False,
                          reference_xyz_mm=self.reference, reference_field=self.reference_field)

    def evaluated(self, layout: _Layout, seed: int) -> EvaluatedLayout:
        """A new evaluated layout, as the host builds one for each call, with the synthetic scores of the layout's
        slot (the nullable ones ``None`` in slot 3, ``random-37`` of the whole range) and its noise model."""
        index = layout.slot
        draws = _Draws(1000 + index)
        relative = [draws.uniform() for _ in range(6)]
        nullable = index == 3
        scores = {'field_relative': 0.5 + 0.5 * relative[0], 'field_absolute': 1e-6 * (1.0 + relative[1]),
                  'reference_field_absolute': 2e-6, 'sensitivity_tail': None if nullable else relative[2],
                  'localization_relative': None if nullable else relative[3], 'median_mm': 10.0 + 20.0 * relative[4],
                  'p90_mm': 30.0 + 40.0 * relative[5], 'reference_median_mm': 10.75, 'reference_p90_mm': 20.8}
        noise_model: Any = 'iid_equal_variance' if index % 2 == 0 else {
            'kind': 'plugin', 'id': 'example.noise', 'calibration': 'marginal', 'applies_to': ['localization']}
        return EvaluatedLayout(
            xyz_mm=layout.xyz, regions=layout.regions, field=layout.field,
            generation_field=layout.generation_field, reference_xyz_mm=self.reference,
            reference_field=self.reference_field, reference_generation_field=self.reference_generation_field,
            source_xyz_mm=self.sources, generation_xyz_mm=self.generation, source_weights=self.weights,
            generation_weights=self.generation_weights, scores=scores, noise_model=noise_model, seed=seed)

    def designs(self) -> list[dict]:
        """The writer's designs: 64 named, 16 named, 8 unnamed and 37 named points."""
        out = []
        for layout in (self.layouts[0], self.layouts[2], self.layouts[1], self.layouts[3]):
            design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
                      'name': f'kit-{layout.label}', 'xyz_mm': layout.xyz.tolist(),
                      'region_indices': list(layout.regions)}
            if len(layout.names) != 8:
                design['electrode_names'] = list(layout.names)
            out.append(design)
        return out


_SCENES: list[_Scenes] = []


def _scenes() -> _Scenes:
    if not _SCENES:
        _SCENES.append(_Scenes())
    return _SCENES[0]


# --- Canonical bytes --------------------------------------------------------------------------------------------------

def _float_bytes(values: Sequence[Optional[float]]) -> bytes:
    return b''.join(b'\xff' * 8 if value is None else struct.pack('<d', value) for value in values)


def _counted(count: int, parts: Sequence[bytes]) -> bytes:
    """``count`` (8 bytes, little-endian), then each part with its length before it, as ``_Values.digest`` keeps its
    parts apart: whatever bytes the parts hold, two different sequences never give the same bytes."""
    out = [count.to_bytes(8, 'little')]
    for part in parts:
        out += [len(part).to_bytes(8, 'little'), part]
    return b''.join(out)


def _points_bytes(points: Mapping[str, Any]) -> bytes:
    """The number of points, then each name, the unit, the frame, the coordinates, the landmarks (in a head frame) and
    the regions (none when the points carry none), each with its length before it (``_counted``)."""
    import numpy as np

    parts = [name.encode('utf-8') for name in points['names']]
    parts += [points['unit'].encode(), points['frame'].encode(), np.asarray(points['xyz'], dtype='<f8').tobytes()]
    for mark in ('NAS', 'LPA', 'RPA'):
        if points['landmarks'] is not None:
            parts.append(np.asarray(points['landmarks'][mark], dtype='<f8').tobytes())
    parts.append(b'' if points['regions'] is None else np.asarray(points['regions'], dtype='<i8').tobytes())
    return _counted(len(points['names']), parts)


def _files_bytes(files: Sequence[Mapping[str, str]]) -> bytes:
    """The number of files, then each file's name and UTF-8 text, each with its length before it (``_counted``)."""
    return _counted(len(files), [part.encode('utf-8', 'surrogatepass') for file in files
                                 for part in (file['name'], file['text'])])


class _Values:
    """The canonical bytes of every value a plugin gave, by ``(option set, call)``, and their digest."""

    def __init__(self) -> None:
        self.records: list[tuple[str, bytes]] = []

    def add(self, label: str, data: bytes) -> None:
        self.records.append((label, data))

    def digest(self) -> str:
        found = hashlib.sha256()
        for label, data in self.records:
            for part in (label.encode('utf-8'), data):
                found.update(len(part).to_bytes(8, 'little'))
                found.update(part)
        return found.hexdigest()


# --- Running a plugin -------------------------------------------------------------------------------------------------

def _home() -> str:
    return os.path.expanduser('~')


def _describe(instance: Any, findings: _Findings, where: str) -> None:
    from ..adapters.extensions import running

    copied, problem = _called(lambda: running._copy_described(instance.describe()))
    if problem is None:
        plain, problem = copied
        problem = problem or running.describe_refusal(plain, _home())
    if problem is not None:
        findings.add('values', f'{where}: describe(): {problem}')


def _instance(plugin: Any, declaration: Any, canonical: Any) -> tuple[Any, Optional[str], bool]:
    """``(instance, None, False)`` of ``plugin`` constructed with ``canonical``, else ``(None, its error, refused)``:
    ``refused`` when it refused the options with ``PluginOptionError``."""
    typed = _typed(declaration, canonical)
    try:
        return plugin(typed), None, False
    except BaseException as error:  # noqa: BLE001 - the plugin's: SystemExit and GeneratorExit included
        if _interrupted(error):
            raise
        return None, _error(error), isinstance(error, PluginOptionError)


def _construct(plugin: Any, declaration: Any, label: str, canonical: Any, findings: _Findings) -> Any:
    """The first instance of the option set ``label``, or ``None``. A refusal of an option at a bound is the plugin's
    right; a refusal of its defaults fails ``declaration``, a refusal of the options given and any other failure
    ``values`` (the module's docstring)."""
    instance, error, refused = _instance(plugin, declaration, canonical)
    if instance is not None:
        return instance
    if refused and label == 'defaults':
        findings.add('declaration', f'the plugin refuses its defaults {canonical.text}: {error}')
    elif refused and label == _GIVEN:
        findings.add('values', f'with {label}: the plugin refuses them ({canonical.text}): {error}')
    elif not refused:
        findings.add('values', f'with {label}: constructing the plugin raised {error}')
    return None


def _second(plugin: Any, declaration: Any, canonical: Any) -> tuple[Any, Optional[str]]:
    """``(instance, None)``: a second instance with the options of the first, or ``(None, why not)``."""
    instance, error, refused = _instance(plugin, declaration, canonical)
    if instance is not None:
        return instance, None
    return None, f'the plugin {"refuses its options" if refused else "raised"}: {error}'


def _canonical(value: Any) -> bytes:
    return value if isinstance(value, bytes) else _float_bytes(value)


def _first(run: Callable[[Any, tuple], tuple], instance: Any, calls: list, findings: _Findings, label: str,
           values: _Values, to_bytes: Callable[[Any], bytes]) -> list:
    """The calls in order on the first instance: what each gave, ``None`` where it failed (``values``), its bytes
    added to ``values``."""
    first = []
    for call in calls:
        value, problem = run(instance, call)
        if problem is not None:
            findings.add('values', f'with {label}, {call[0]}: {problem}')
        first.append(value)
        values.add(f'{label} {call[0]}', b'' if value is None else to_bytes(value))
    return first


def _compared(findings: _Findings, label: str, call: str, first: Any, again: tuple, how: str,
              detail: Callable[[Any, Any], str]) -> None:
    """``again``, the ``(value, problem)`` of a reversed or repeated call, against ``first``, the value of the call in
    order (``None`` when it failed, which ``values`` has found)."""
    value, problem = again
    if first is None:
        return
    if problem is not None:
        findings.add('calls', f'with {label}, {call}: {problem}, {how}')
    elif _canonical(first) != _canonical(value):
        findings.add('calls', f'with {label}, {call}: other bytes {how}{detail(first, value)}')


def _repeat(run: Callable[[Any, tuple], tuple], fresh: Callable[[], tuple], instance: Any, calls: list,
            first: list, findings: _Findings, label: str,
            detail: Callable[[Any, Any], str] = lambda a, b: '') -> None:
    """The calls reversed on a second instance (``fresh()``), then repeated on the first (the module's "Calls"):
    where the call in order succeeded, the same bytes, and no failure; nor a second instance that cannot be built."""
    if all(value is None for value in first):
        return
    other, problem = fresh()
    if other is None:
        findings.add('calls', f'with {label}: a second instance cannot be built, so the calls were not reversed on '
                              f'it: {problem}')
    else:
        reversed_values = {index: run(other, calls[index]) for index in reversed(range(len(calls)))}
        for index, call in enumerate(calls):
            _compared(findings, label, call[0], first[index], reversed_values[index],
                      'when the calls were reversed on a second instance', detail)
    for index, call in enumerate(calls):
        _compared(findings, label, call[0], first[index], run(instance, call), 'when repeated on the first instance',
                  detail)


def _no_layout(declaration: Any) -> str:
    """Why ``values`` fails when no layout of the kit lies within the plugin's declared capabilities (``within``)."""
    capabilities = json.dumps(_plain(declaration.document.get('capabilities', {})), sort_keys=True)
    return (f'the kit computed it on no layout: no layout of the kit\'s (evaluate on Ernie) lies within the '
            f'capabilities it declares, {capabilities}')


def _plain(value: Any) -> Any:
    """A value of a frozen declaration document as plain dicts and lists."""
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _run_noise(plugin: Any, declaration: Any, option_sets: list, findings: _Findings, values: _Values) -> None:
    from ..adapters.extensions import running

    scenes = _scenes()
    calibration = declaration.document['calibration']
    layouts = scenes.within(declaration)
    if not layouts:
        findings.add('values', _no_layout(declaration))
        return
    # The reference's own scene is labelled apart from the standard64 candidate's (plan 0007, slice 4).
    calls = [('scene standard64 (reference)', None)] + [(f'scene {layout.label}', layout) for layout in layouts]

    def run(target: Any, call: tuple) -> tuple[Optional[bytes], Optional[str]]:
        # A new scene for each call, as the host builds one; its K, sigma^2 and is_reference the kit's own, kept
        # before the call as the host keeps them (``running.NoisePlugin.covariance``), whatever the plugin does to
        # the scene it was given.
        layout = call[1]
        count, reference = len(scenes.reference if layout is None else layout.names), layout is None
        scene = scenes.noise(layout)
        given, problem = _called(lambda: target.covariance(scene))
        if problem is not None:
            return None, f'covariance() {problem}'
        _, reason, detail = running.checked_covariance(given, count, scenes.variance, calibration, reference)
        if reason is not None:
            return None, f'K={count}: {reason}: {detail}'
        return running._host_array(given).astype('<f8').tobytes(), None

    for label, canonical in option_sets:
        instance = _construct(plugin, declaration, label, canonical, findings)
        if instance is None:
            continue
        first = _first(run, instance, calls, findings, label, values, bytes)
        _describe(instance, findings, f'with {label}')
        _repeat(run, lambda: _second(plugin, declaration, canonical), instance, calls, first, findings, label)


def _run_metric(plugin: Any, declaration: Any, name: str, option_sets: list, findings: _Findings,
                values: _Values) -> None:
    from ..adapters.extensions import running

    scenes = _scenes()
    outputs = tuple(declaration.document['outputs'])
    layouts = scenes.within(declaration)
    if not layouts:
        findings.add('values', _no_layout(declaration))
        return

    def run(target: Any, call: tuple) -> tuple[Optional[tuple], Optional[str]]:
        # A new evaluated layout for each call, as the host builds one (``running.MetricPlugin.compute``).
        _, layout, seed = call
        value = scenes.evaluated(layout, seed)
        copied, problem = _called(lambda: running._copy_outputs(target.compute(value), outputs))
        if problem is not None:
            return None, f'compute() {problem}'
        copied, problem = copied
        checked, problem = running.checked_outputs(copied, outputs) if problem is None else (None, problem)
        if problem is not None:
            return None, f'K={len(layout.names)}: {problem}'
        return tuple(checked[output] for output in outputs), None

    def detail(a: tuple, b: tuple) -> str:
        return ': ' + ', '.join(output for output, x, y in zip(outputs, a, b)
                                if _float_bytes([x]) != _float_bytes([y]))

    for label, canonical in option_sets:
        instance = _construct(plugin, declaration, label, canonical, findings)
        if instance is None:
            continue
        # The seed the host derives from the typed options it constructs the plugin with.
        seed = running.metric_seed(_REQUEST_SEED, name, _typed(declaration, canonical))
        calls = [(f'layout {layout.label}', layout, seed) for layout in layouts]
        first = _first(run, instance, calls, findings, label, values, _float_bytes)
        _describe(instance, findings, f'with {label}')
        _repeat(run, lambda: _second(plugin, declaration, canonical), instance, calls, first, findings, label,
                detail)


_MALFORMED = (('empty', ''), ('text', 'This is not a file of coordinates.\n'),
              ('control', '\x00\x01\x02\x1b[2J�\n' * 16))


def _round_trip(design: Mapping[str, Any], points: Mapping[str, Any]) -> Optional[str]:
    """Why ``points``, read from what was written of ``design``, are not its points (the module's "Bytes")."""
    import numpy as np

    written = np.asarray(design['xyz_mm'], dtype=np.float64)
    if len(points['names']) != len(written):
        return f'{len(points["names"])} points read, {len(written)} written'
    names = design.get('electrode_names')
    if names is not None and list(points['names']) != list(names):
        return 'the names read are not the names written, in their order'
    if points['regions'] is not None and list(points['regions']) != list(design['region_indices']):
        return 'the regions read are not the regions written'
    scale = {'mm': 1.0, 'cm': 10.0, 'm': 1000.0}[points['unit']]
    read = np.asarray(points['xyz'], dtype=np.float64) * scale
    if points['frame'] == 'ernie_native':
        far = float(np.max(np.abs(read - written)))
        return f'a point read {far:.6g} mm from what was written' if not far <= _ROUND_TRIP_MM else None

    def distances(xyz: Any) -> Any:
        delta = xyz[:, None, :] - xyz[None, :, :]
        return np.sqrt((delta * delta).sum(axis=2))

    far = float(np.max(np.abs(distances(read) - distances(written))))
    return (f'in its head frame, a distance between two points read {far:.6g} mm from what was written'
            if not far <= 2 * _ROUND_TRIP_MM else None)


def _decoded(given: Sequence[Any]) -> tuple[Optional[list], Optional[str]]:
    """``given`` (``TextFile``\\ s, or ``{name, text}``) as the host decodes a reader's input files
    (``layout_files.decoded_files``: ``[{name, text, sha256}]``), or ``(None, why it refuses them)``."""
    from .. import layout_files

    items = []
    for file in given:
        name, text = (file['name'], file['text']) if isinstance(file, Mapping) else (file.name, file.text)
        items.append((name, text.encode('utf-8', 'surrogatepass')))
    try:
        return layout_files.decoded_files(items), None
    except ValueError as error:
        return None, str(error)


def _extension(options: str) -> dict:
    """What the host gives ``layout_files.design_from_points`` of the plugin, for a design's ``source_metadata``: a
    stand-in entry and digests (a class has none; the kit keeps no design), and the canonical ``options`` read as the
    host reads them (``jobs.formats._extension``: ``_parsed``)."""
    stand_in = '0' * 64
    return {'id': 'kit.plugin', 'code_sha256': stand_in, 'identity_sha256': stand_in,
            'entry': {'distribution': 'kit-plugin', 'version': '0', 'entry_point': 'kit_plugin:Plugin',
                      'code': {'kit_plugin': stand_in}, 'distributions': {}, 'declaration_sha256': stand_in},
            'options': _parsed(options)}


def _host_refusal(points: Mapping[str, Any], decoded: list, options: str) -> Optional[str]:
    """Why the host makes no design of a reader's ``points`` read from the files ``decoded``, as it imports a
    plugin's read (``layout_files.design_from_points``, the module's "What a reader reads"), the plugin's canonical
    ``options`` (text) in its source; ``None`` when it makes one."""
    from .. import layout_files

    count = len(points['names'])
    # The host's own reading (Ernie's surface, for a head frame) is not the plugin's: an audit around it does not see
    # it.
    with _kit_reading():
        try:
            layout_files.design_from_points(points, decoded, _extension(options), region_count=_REGION_COUNT)
        except Exception as error:  # noqa: BLE001 - the host's refusal (ValueError), or its failure
            text = str(error) if isinstance(error, ValueError) else _error(error)
            return f'the host refuses the {count} point{"" if count == 1 else "s"} read: {text}'
    return None


def _run_format(plugin: Any, declaration: Any, option_sets: list, findings: _Findings, values: _Values,
                files: Sequence[Sequence[TextFile]], malformed: Sequence[Sequence[TextFile]], host: bool) -> None:
    from ..adapters.extensions import formats
    from .. import layout_files

    document = declaration.document
    reads, writes = bool(document['read']), bool(document['write'])
    suffix = document['suffixes'][0]
    designs = [layout_files.exportable_layout(design)[0] for design in _scenes().designs()]
    given = []
    for each in files:
        decoded, refused = _decoded(each)
        if decoded is None:
            raise ValueError(f'the files given ({", ".join(file.name for file in each)}) are not what the host takes '
                             f'as a reader\'s input: {refused}')
        given.append((f'read {", ".join(file["name"] for file in decoded)}', decoded, None))
    corpus = [(f'{name}{suffix}', [TextFile(name=f'{name}{suffix}', text=text)]) for name, text in _MALFORMED]
    corpus += [(', '.join(file.name for file in each), list(each)) for each in malformed]

    def write(target: Any, call: tuple) -> tuple[Optional[list], Optional[str]]:
        given_design = formats.frozen_json(formats.writer_design(call[1]))
        result, problem = _called(lambda: formats._copy_files(target.write(given_design)))
        if problem is not None:
            return None, f'write() {problem}'
        copied, problem = result
        return (None, problem) if problem is not None else (copied, None)

    def read(target: Any, call: tuple) -> tuple[Optional[dict], Optional[str]]:
        texts = tuple(TextFile(name=file['name'], text=file['text']) for file in call[1])
        result, problem = _called(lambda: formats._copy_points(target.read(texts)))
        if problem is not None:
            return None, f'read() {problem}'
        points, problem = result
        return (None, problem) if problem is not None else (points, None)

    def write_bytes(target: Any, call: tuple) -> tuple[Optional[bytes], Optional[str]]:
        copied, problem = write(target, call)
        return (None, problem) if problem is not None else (_files_bytes(copied), None)

    def read_bytes(target: Any, call: tuple) -> tuple[Optional[bytes], Optional[str]]:
        points, problem = read(target, call)
        return (None, problem) if problem is not None else (_points_bytes(points), None)

    for label, canonical in option_sets:
        instance = _construct(plugin, declaration, label, canonical, findings)
        if instance is None:
            continue
        calls = [(f'write {design["name"]}', design) for design in designs] if writes else []
        written = _first(write, instance, calls, findings, label, values, _files_bytes)
        # What it reads: what it wrote, under names the host takes, as the host takes it as input (a round trip),
        # then the files given.
        read_calls = []
        for (where, design), copied in zip(calls, written):
            if copied is None:
                continue
            try:
                layout_files.checked_writer_files(copied)
            except ValueError as error:
                names = ', '.join(repr(file['name']) for file in copied)
                findings.add('names', f'with {label}, {where}: a file name the host refuses among {names[:300]} '
                                      f'({error})')
                continue
            if not reads:
                continue
            decoded, refused = _decoded(copied)
            where = 'read ' + where[len('write '):]
            if decoded is None:
                findings.add('round_trip', f'with {label}, {where}: the host does not take the files it wrote as a '
                                           f'reader\'s input: {refused}')
                continue
            read_calls.append((where, decoded, design))
        if reads:
            read_calls += given
        first_read = []
        for where, decoded, design in read_calls:
            points, problem = read(instance, (where, decoded))
            if problem is not None:  # what the host refuses of a reader's value: never a refusal of the input
                findings.add('values', f'with {label}, {where}: {problem}')
                first_read.append(None)
                continue
            first_read.append(_points_bytes(points))
            values.add(f'{label} {where}', first_read[-1])
            problem = (_host_refusal(points, decoded, canonical.text) if host else None) or (
                _round_trip(design, points) if design is not None else None)
            if problem is not None:
                findings.add('round_trip' if design is not None else 'values', f'with {label}, {where}: {problem}')
        for where, each in corpus if reads else ():
            decoded, refused = _decoded(each)
            if decoded is None:  # the host refuses the input itself: the reader never sees it
                continue
            texts = tuple(TextFile(name=file['name'], text=file['text']) for file in decoded)
            try:
                points, problem = formats._copy_points(instance.read(texts))
            except BaseException as error:  # noqa: BLE001 - the plugin's: an Exception is a refusal
                if _interrupted(error):
                    raise
                if not isinstance(error, Exception):
                    findings.add('malformed', f'with {label}, {where}: read() raised {_error(error)}, which is no '
                                              'Exception')
                continue
            if problem is not None or not host or _host_refusal(points, decoded, canonical.text) is not None:
                continue
            findings.add('malformed', f'with {label}, {where}: read {len(points["names"])} points from malformed '
                                      'input, which the host takes')
        fresh = lambda: _second(plugin, declaration, canonical)  # noqa: E731
        if writes:
            _repeat(write_bytes, fresh, instance, calls,
                    [None if copied is None else _files_bytes(copied) for copied in written], findings, label)
        if read_calls:
            _repeat(read_bytes, fresh, instance, [(where, decoded) for where, decoded, _ in read_calls], first_read,
                    findings, label)


def _behave(plugin: Any, group: str, name: str, given: Optional[Mapping[str, Any]], findings: _Findings,
            values: _Values, files: Sequence[Sequence[TextFile]] = (),
            malformed: Sequence[Sequence[TextFile]] = (), host: bool = True) -> Any:
    """Runs ``plugin`` on the kit's scenes and adds what failed to ``findings`` and its bytes to ``values``; the
    declaration (``AssertionError`` when the host refuses it). ``host`` false leaves out the host's import of a
    reader's points, which a fresh process does not need for its values (``_child``)."""
    declaration = _declared(plugin, group, name)
    before = _declaration_digest(plugin, group)
    option_sets = _option_sets(declaration, given)
    if group == 'noise_models':
        _run_noise(plugin, declaration, option_sets, findings, values)
    elif group == 'metrics':
        _run_metric(plugin, declaration, name, option_sets, findings, values)
    else:
        _run_format(plugin, declaration, option_sets, findings, values, files, malformed, host)
    if _declaration_digest(plugin, group) != before:
        findings.add('declaration', 'its declaration changed when the plugin ran: what the host read of it at '
                                    'the start is not what it reads now')
    return declaration


def _check_kind(plugin: Any, group: str, name: str, options: Optional[Mapping[str, Any]],
                files: Sequence[Sequence[TextFile]] = (), malformed: Sequence[Sequence[TextFile]] = ()) -> None:
    findings = _Findings()
    _behave(plugin, group, name, options, findings, _Values(), files, malformed)
    findings.raise_any(plugin)


def check_noise_model(plugin: Any, options: Optional[Mapping[str, Any]] = None, *,
                      name: str = 'example.noise') -> None:
    """The noise model ``plugin`` (a class) on the kit's scenes (the module's docstring): its declaration
    (``check_declaration``); every covariance the host's check takes (finite, symmetric, positive definite once the
    reference is removed, its declared calibration); ``describe()`` within the host's bound; the same bytes when the
    calls are reversed on another instance and repeated on the first; and its declaration unchanged after. With
    ``options``, that option set alone."""
    _check_kind(plugin, 'noise_models', name, options)


def check_metric(plugin: Any, options: Optional[Mapping[str, Any]] = None, *, name: str = 'example.metric') -> None:
    """The metric ``plugin`` (a class) on the kit's evaluated layouts (the module's docstring), with the seed the
    host derives for ``name``: its declaration; exactly its declared outputs, each a finite number or ``None``;
    ``describe()`` within the host's bound; the same bytes reversed and repeated; its declaration unchanged after.
    With ``options``, that option set alone."""
    _check_kind(plugin, 'metrics', name, options)


def check_format(plugin: Any, options: Optional[Mapping[str, Any]] = None, *, name: str = 'example.format',
                 files: Sequence[Sequence[TextFile]] = (), malformed: Sequence[Sequence[TextFile]] = ()) -> None:
    """The coordinate format ``plugin`` (a class): its declaration; a writer's files for the kit's designs, which the
    host takes, under names it takes; a reader that writes too reads back what it wrote (the module's "Bytes"), to
    points the host makes a design of; a reader reads each set of ``files`` given (each a sequence of ``TextFile``,
    which the host must take as input; ``ValueError`` otherwise) to points the host makes a design of, and refuses
    the kit's malformed inputs and each set of ``malformed`` given (the module's "What a reader reads"); the same
    bytes reversed and repeated; its declaration unchanged after. With ``options``, that option set alone."""
    _check_kind(plugin, 'coordinate_formats', name, options, files, malformed)


# --- The resolver's report and the audit -----------------------------------------------------------------------------

def _resolve(distribution: str, group: str, name: str) -> Any:
    from ..adapters.extensions import resolver
    return resolver.resolve(distribution, group, name)


def resolver_report(distribution: str, group: str, name: str) -> str:
    """The resolver's report on the entry point ``name`` of the group ``eeglayoutlab.<group>`` of the installed
    ``distribution``, read in this interpreter: its code, every import and what it is, its dependencies, findings
    and refusals, and whether its entry is formed."""
    return _resolve(distribution, group, name).report()


def check_resolution(distribution: str, group: str, name: str) -> None:
    """The resolver forms the plugin's entry and finds no breach of the contract (an ``exec``, an aliased import, a
    call that loads code from a path); ``AssertionError`` with the report otherwise."""
    resolution = _resolve(distribution, group, name)
    if resolution.refusals or resolution.findings:
        raise AssertionError(f'the resolver {"refuses" if resolution.refusals else "finds breaches in"} '
                             f'{resolution.key} of {distribution}:\n{resolution.report()}')


@dataclasses.dataclass(frozen=True)
class Finding:
    """What an audit saw the plugin do outside what the resolver found (``audit``): ``code``, one of
    ``FINDING_CODES``, and ``message``, what it was (a module and whose it is, a file and whose it is, or an event and
    its arguments)."""
    code: str
    message: str


# The audit events the hook records, by what they are (``resolver.AUDIT_KINDS``).
_EVENTS = {
    'open': 'open',
    'subprocess.Popen': 'process', 'os.system': 'process', 'os.exec': 'process', 'os.posix_spawn': 'process',
    'os.spawn': 'process', 'os.fork': 'process', 'os.forkpty': 'process', 'os.startfile': 'process',
    'socket.__new__': 'network', 'socket.bind': 'network', 'socket.connect': 'network',
    'socket.getaddrinfo': 'network', 'socket.gethostbyname': 'network', 'socket.gethostbyaddr': 'network',
    'socket.sendmsg': 'network', 'socket.sendto': 'network', 'urllib.Request': 'network',
    'ctypes.dlopen': 'native',
    'os.putenv': 'environment', 'os.unsetenv': 'environment',
}
# The events of the audits under way, innermost last; the hook adds to each, except while the kit itself reads (an
# audit's resolution and its comparison, which an audit around it does not see).
_RECORDING: list[list[tuple[str, str]]] = []
_PAUSED: list[bool] = []
_HOOKED: list[bool] = []
# For each audit under way, innermost last, the bytecode directories (``sys.pycache_prefix``) of itself and of the
# audits inside it, which it does not report: one inside another writes into its own. Each goes when its audit ends.
_PREFIXES: list[list[str]] = []


@contextlib.contextmanager
def _kit_reading() -> Iterator[None]:
    _PAUSED.append(True)
    try:
        yield
    finally:
        _PAUSED.pop()


def _detail(arguments: tuple) -> str:
    shown = [repr(argument) for argument in arguments if isinstance(argument, (str, bytes, int, float, tuple, list))]
    return ' '.join(shown)[:300]


def _hook(event: str, arguments: tuple) -> None:
    if not _RECORDING or _PAUSED:
        return
    kind = _EVENTS.get(event)
    if kind is None:
        return
    try:
        if kind == 'open':
            path = arguments[0] if arguments else None
            if path is None or isinstance(path, int):
                return
            seen = (kind, os.path.abspath(os.fsdecode(path)))
        else:
            seen = (kind, f'{event} {_detail(arguments)}'.rstrip())
        for events in _RECORDING:
            events.append(seen)
    except Exception:  # a hook that raised would stop what the plugin does: the audit only watches
        pass


@contextlib.contextmanager
def audit(distribution: str, group: str, name: str) -> Iterator[list]:
    """Runs the block under the audit hook (above) and raises ``AssertionError`` at its end when the plugin did
    anything outside what the resolver found, listing it. The list it gives is filled with the findings at the end
    (``Finding``, each ``code`` one of ``FINDING_CODES``), for a test that reads them. The resolver reads the plugin
    first, and a refusal fails at once; a block that raises raises its own error, unaudited. The block imports under
    a fresh ``sys.pycache_prefix`` (above)."""
    import shutil
    import tempfile

    with _kit_reading():
        from ..adapters.extensions import resolver
        resolution = resolver.resolve(distribution, group, name)
        if resolution.refusals:
            raise AssertionError(f'the resolver refuses {resolution.key} of {distribution}:\n{resolution.report()}')
        prefix = os.path.realpath(tempfile.mkdtemp(prefix='eeglayoutlab-audit-'))
        for outer in _PREFIXES:
            outer.append(prefix)
        ignored = [prefix]
        _PREFIXES.append(ignored)
    if not _HOOKED:
        sys.addaudithook(_hook)
        _HOOKED.append(True)
    found: list = []
    events: list[tuple[str, str]] = []
    before = set(sys.modules)
    saved = sys.pycache_prefix
    sys.pycache_prefix = prefix
    _RECORDING.append(events)
    try:
        yield found
    finally:
        for index, recording in enumerate(_RECORDING):
            if recording is events:
                del _RECORDING[index]
                break
        for index, own in enumerate(_PREFIXES):
            if own is ignored:
                del _PREFIXES[index]
                break
        sys.pycache_prefix = saved
        with _kit_reading():
            shutil.rmtree(prefix, ignore_errors=True)
    loaded = [(module, getattr(sys.modules.get(module), '__file__', None))
              for module in sorted(set(sys.modules) - before)]
    with _kit_reading():
        found.extend(Finding(finding.code, finding.message)
                     for finding in resolver.audited(resolution, loaded, events, ignored=ignored))
    if found:
        raise AssertionError(f'{resolution.key} of {distribution} did what its identity does not name:\n'
                             + '\n'.join(f'  {finding.code}: {finding.message}' for finding in found))


# --- Installed entries: the load, fresh processes and the whole kit ---------------------------------------------------

def _entries(distribution: str, group: Optional[str] = None, name: Optional[str] = None) -> list[dict]:
    """The installed entries of ``distribution`` this interpreter lists as the host lists them (of ``group`` and
    ``name`` when given); a distribution's name compared as PEP 503 normalizes it."""
    import re

    from ..adapters.extensions import running

    def normalized(text: str) -> str:
        return re.sub(r'[-_.]+', '-', text).lower()

    wanted = normalized(distribution)
    found = [item for item in running.installed_listing() if normalized(item['distribution']) == wanted
             and (group is None or (item['group'], item['name']) == (group, name))]
    return sorted(found, key=lambda item: (_GROUPS.index(item['group']), item['name']))


def _loaded(item: Mapping[str, Any]) -> Any:
    """The entry ``item`` loaded as the Python interface loads it (``running.in_process``)."""
    from ..adapters.extensions import running

    return running.in_process(item['group'], item['name'], item['distribution'], item['version'], item['location'],
                              item['source'])


def _entry(distribution: str, group: str, name: str) -> dict:
    found = _entries(distribution, group, name)
    if not found:
        raise AssertionError(f'{distribution} has no installed entry point {name} of eeglayoutlab.{group} here')
    return found[0]


def _package_file() -> str:
    """The real path of the ``__init__.py`` of the ``eeglayoutlab`` this process imported (the kit's own)."""
    return os.path.realpath(sys.modules['eeglayoutlab'].__file__)


def _child(argv: Sequence[str]) -> int:
    """A fresh process of ``check_fresh_processes`` (``_CHILD_CODE``): the entry loaded, its declaration's digest and
    the digest of its values on the kit's scenes (the host's import of a reader's points left out: no value of the
    plugin's), on one line of standard output. It stops when it did not import the ``eeglayoutlab`` it was asked
    to."""
    request = json.loads(argv[0])
    if _package_file() != request['package']:
        print('\n' + _CHILD + json.dumps({'error': f'imported eeglayoutlab from {_package_file()}, not from '
                                                   f'{request["package"]}'}), flush=True)
        return 1
    try:
        held = _loaded(_entry(request['distribution'], request['group'], request['name']))
        findings, values = _Findings(), _Values()
        _behave(held.plugin, request['group'], request['name'], None, findings, values, host=False)
        answer = {'declaration': held.entry['declaration_sha256'], 'values': values.digest()}
    except BaseException as error:  # noqa: BLE001 - said to the parent
        if _interrupted(error):
            raise
        answer = {'error': _error(error)}
    print('\n' + _CHILD + json.dumps(answer), flush=True)
    return 0


def _environment(seed: Optional[str] = None) -> dict[str, str]:
    """The environment of a fresh process of the kit: this one's, every entry of ``PYTHONPATH`` made absolute, the
    working directory off the import path and no bytecode written; ``PYTHONHASHSEED`` ``seed`` when it is given. The
    process imports ``eeglayoutlab`` from this one's directory itself (``_IMPORT``): nothing is put on its path for
    it."""
    environment = dict(os.environ)
    paths = [os.path.abspath(entry) for entry in environment.get('PYTHONPATH', '').split(os.pathsep) if entry]
    if paths:
        environment['PYTHONPATH'] = os.pathsep.join(dict.fromkeys(paths))
    environment.update(PYTHONSAFEPATH='1', PYTHONDONTWRITEBYTECODE='1')
    if seed is not None:
        environment['PYTHONHASHSEED'] = seed
    return environment


def _tail(stream: Any, limit: int) -> bytes:
    stream.seek(0, os.SEEK_END)
    stream.seek(max(0, stream.tell() - limit))
    return stream.read()


def _end_group(process: Any) -> None:
    """Ends the process group of ``process``, which leads a session of its own: ``SIGTERM`` (a kit's process ends
    the groups of its own fresh processes then, ``_terminated``), then ``SIGKILL`` after ``_GRACE_SECONDS`` at most;
    ``process`` is reaped."""
    import signal
    import subprocess

    for number in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, number)
        except OSError:  # no process of the group is left
            break
        try:
            process.wait(timeout=_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            pass
    try:
        process.wait(timeout=_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        pass


def _process(command: Sequence[str], environment: Mapping[str, str], seconds: float,
             pass_fds: Sequence[int] = ()) -> tuple[Optional[int], bytes, bytes]:
    """``(exit status, the end of its standard output, the end of its standard error)`` of ``command``, started in
    a session of its own, its output in temporary files (a process it started that holds them open does not hold
    this one); the status is ``None`` when it ran past ``seconds``. However it ended (it exited, it ran past
    ``seconds``, this process was interrupted), its whole process group is ended (``_end_group``)."""
    import subprocess
    import tempfile

    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(list(command), env=dict(environment), stdin=subprocess.DEVNULL, stdout=output,
                                   stderr=errors, pass_fds=tuple(pass_fds), start_new_session=True)
        _RUNNING.append(process.pid)
        try:
            try:
                status: Optional[int] = process.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                status = None
        finally:
            _end_group(process)
            _RUNNING.remove(process.pid)
        return status, _tail(output, _OUTPUT_LIMIT), _tail(errors, _ERRORS_LIMIT)


def _watch_parent() -> None:
    """In a process the kit or the host started (``_child``; ``_main`` with ``--answer-fd``): when the process that
    started it is gone (``plugins check`` ends the kit's session with ``SIGKILL``, which no handler sees), the groups
    of its own fresh processes are ended, and its own group when it leads one (what the plugin started in it), and it
    exits."""
    import signal
    import threading

    parent = os.getppid()

    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(0.5)
        for pid in list(_RUNNING):
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
        if os.getpgrp() == os.getpid():
            os.killpg(0, signal.SIGKILL)
        os._exit(1)

    threading.Thread(target=watch, name='eeglayoutlab-kit-parent', daemon=True).start()


def _terminated(number: int, frame: Any) -> None:
    """``SIGTERM`` to the kit's process (``_main``): the groups of its fresh processes under way are ended, and it
    exits at once."""
    import signal

    for pid in list(_RUNNING):
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass
    os._exit(128 + number)


def _fresh(distribution: str, group: str, name: str,
           budget: Optional[tuple[float, float]] = None) -> list[tuple[str, dict]]:
    """``[(hash seed, answer)]`` of the fresh processes (``_HASH_SEEDS``), one after another, each this interpreter
    started anew (``_CHILD_CODE``, ``_environment``, ``_process``) with at most ``_PROCESS_SECONDS``, and within
    ``budget``, ``(deadline, the whole time)`` of the kit's run, when it is given (the module's "Fresh processes")."""
    package = os.path.dirname(_package_file())
    request = json.dumps({'distribution': distribution, 'group': group, 'name': name, 'package': _package_file()})
    out = []
    for seed in _HASH_SEEDS:
        seconds, limited = float(_PROCESS_SECONDS), ''
        if budget is not None and budget[0] - time.monotonic() < seconds:
            seconds, limited = budget[0] - time.monotonic(), f', what was left of the kit\'s {budget[1]:g} s'
            if seconds < 1.0:
                out.append((seed, {'error': f'not started: no time was left of the kit\'s {budget[1]:g} s'}))
                continue
        status, output, errors = _process([sys.executable, '-c', _CHILD_CODE, package, request], _environment(seed),
                                          seconds)
        if status is None:
            out.append((seed, {'error': f'ran past {seconds:.0f} s{limited}'}))
            continue
        lines = [line[len(_CHILD):] for line in output.decode('utf-8', 'backslashreplace').splitlines()
                 if line.startswith(_CHILD)]
        try:
            answer = json.loads(lines[-1]) if lines else None
        except ValueError:
            answer = None
        if not isinstance(answer, dict) or not ('error' in answer or {'declaration', 'values'} <= set(answer)):
            said = errors.decode('utf-8', 'backslashreplace').strip()[-600:]
            out.append((seed, {'error': f'exited with status {status} and no answer: {said}'}))
            continue
        out.append((seed, answer))
    return out


def _fresh_findings(distribution: str, group: str, name: str,
                    budget: Optional[tuple[float, float]] = None) -> tuple[Optional[str], Optional[str], list]:
    """``(processes problem, hash seed problem, answers)``."""
    answers = _fresh(distribution, group, name, budget)
    errors = [f'PYTHONHASHSEED={seed}: {answer["error"]}' for seed, answer in answers if 'error' in answer]
    if errors:
        problem = 'a fresh process did not answer: ' + '; '.join(errors)
        return problem, problem, answers
    shown = ', '.join(f'PYTHONHASHSEED={seed} gave {answer["declaration"][:12]}' for seed, answer in answers)
    seeded = None if len({answer['declaration'] for _, answer in answers}) == 1 else \
        f'the declaration digest depends on PYTHONHASHSEED: {shown} (a set\'s order, say)'
    shown = ', '.join(f'PYTHONHASHSEED={seed} gave {answer["values"][:12]}' for seed, answer in answers)
    processes = None if len({answer['values'] for _, answer in answers}) == 1 else \
        f'{group}:{name} gave other values in fresh processes: {shown}'
    return processes, seeded, answers


def check_fresh_processes(distribution: str, group: str, name: str) -> None:
    """The installed entry ``name`` of ``group`` of ``distribution``, loaded as the host loads it in fresh processes
    of this interpreter, one for each ``PYTHONHASHSEED`` of 0, 1 and 2, each importing the ``eeglayoutlab`` this
    process imported (the module's "Fresh processes"): the same canonical bytes of every value on the kit's scenes in
    each, and the same declaration digest."""
    processes, seeded, _ = _fresh_findings(distribution, group, name)
    problems = [problem for problem in (processes, seeded) if problem]
    if problems:
        raise AssertionError('\n'.join(dict.fromkeys(problems)))


def _warm() -> None:
    """Imports and runs once what the kit's checks call, so that an audit of the plugin's calls sees only them: the
    host's import of a reader's points among them, in Ernie's frame and in a head frame (Ernie's own landmarks)."""
    import numpy as np

    from .. import layout_files
    from ..adapters.extensions import formats, identity, loader, options, running  # noqa: F401 - imported here

    for count in (8, 64):
        running.checked_covariance(np.eye(count), count, 1.0, 'contrast_power', True)
    running.describe_refusal(running._copy_described({'a': [1, 'b']})[0], _home())
    running.checked_outputs(running._copy_outputs({'a': 1.0}, ('a',))[0], ('a',))
    formats._copy_points(HeadPoints(names=['a'], xyz=[[0.0, 0.0, 0.0]], unit='mm', frame='ernie_native'))
    formats._copy_files([TextFile(name='a.txt', text='a')])
    scenes = _scenes()
    design = layout_files.exportable_layout(scenes.designs()[2])[0]
    formats.frozen_json(formats.writer_design(design))
    layout_files.checked_writer_files([{'name': 'a.txt', 'text': 'a'}])
    decoded, _ = _decoded([TextFile(name='a.txt', text='a')])
    for frame, landmarks in (('ernie_native', None), ('head', scenes.landmarks)):
        points = {'names': list(scenes.layouts[2].names), 'xyz': scenes.layouts[2].xyz.tolist(), 'unit': 'mm',
                  'frame': frame, 'landmarks': landmarks, 'regions': None}
        _host_refusal(points, decoded, '{}')


def _result(check: str, passed: bool, message: str) -> dict:
    return {'check': check, 'passed': passed, 'message': message}


# What the PASS line of a format that reads and does not write adds, the answer's ``note`` of its entry: the kit has
# no valid files of its format to read (plan 0006, slice 11, "Left open").
_READS_ONLY = ('checked on malformed input only: it reads and does not write, so the kit has no valid files of its '
               'format; its own tests give them to check_format as files')


def _note(group: str, document: Mapping[str, Any]) -> Optional[str]:
    """What the entry's PASS line adds (``_READS_ONLY``), or ``None``."""
    reads_only = group == 'coordinate_formats' and bool(document.get('read')) and not bool(document.get('write'))
    return _READS_ONLY if reads_only else None


def _seed_here() -> str:
    """This process's hash seed, as it was given."""
    given = None if sys.flags.ignore_environment else os.environ.get('PYTHONHASHSEED')
    return f'PYTHONHASHSEED={given}' if given not in (None, '', 'random') else 'a random hash seed'


def _passing(group: str, document: Mapping[str, Any], declaration: Any, labels: str) -> dict[str, str]:
    """What each rule that holds says (the report's ``ok`` lines)."""
    scenes = _scenes()
    if group == 'coordinate_formats':
        reads, writes = bool(document.get('read')), bool(document.get('write'))
        given = [*(['the files it writes for the kit\'s 4 designs'] if writes else []),
                 *(['the points it reads back, which the host makes designs of'] if reads and writes else [])]
        values = (f'the host takes {" and ".join(given)}; option sets: {labels}' if given else
                  f'nothing but malformed input to read; option sets: {labels}')
    else:
        layouts = ', '.join(layout.label for layout in scenes.within(declaration))
        what = 'covariance: the reference\'s own scene and' if group == 'noise_models' else 'output:'
        values = f'the host takes every {what} {layouts}; option sets: {labels}'
    reads, writes = bool(document.get('read')), bool(document.get('write'))
    return {'declaration': 'accepted, constructed with its defaults, unchanged after it ran',
            'values': values,
            'calls': 'the same bytes reversed on a second instance and repeated on the first',
            'names': 'the host takes every file name it writes' if writes else 'no file names: it does not write',
            'round_trip': 'what it writes reads back as written' if reads and writes else
            'no round trip: it does not both read and write',
            'malformed': 'it refuses the malformed inputs' if reads else 'no malformed input: it does not read'}


def _entry_checks(item: Mapping[str, Any],
                  budget: Optional[tuple[float, float]] = None) -> tuple[list[dict], Optional[str]]:
    """The whole kit on one installed entry (``check_distribution``): one result for each check run, in order; a
    check that cannot run without an earlier one is left out. ``budget`` bounds the fresh processes (``_fresh``).
    With them, what its PASS line adds (``_note``), once it is loaded."""
    from ..adapters.extensions import running

    distribution, group, name = item['distribution'], item['group'], item['name']
    results = []
    resolution = _resolve(distribution, group, name)
    if resolution.refusals or resolution.findings:
        results.append(_result('resolver', False, f'the resolver {"refuses" if resolution.refusals else "finds"} '
                                                  f'breaches in it:\n{resolution.report()}'))
        if resolution.refusals:
            return results, None
    else:
        results.append(_result('resolver', True, 'its entry is formed, and no breach is found'))
    try:
        held = _loaded(item)
    except (running.LoadRefusal, running.PluginRunError) as error:
        if getattr(error, 'reason', None) == 'declaration':
            results.append(_result('declaration', False, 'the host refuses its declaration; check_declaration on its '
                                                         'class says why'))
        else:
            results.append(_result('load', False, f'the host does not load it: {error}'))
        return results, None
    results.append(_result('load', True, f'loaded as the host loads it: {item["target"]}'))
    note = _note(group, held.document)
    _warm()
    findings, values = _Findings(), _Values()
    declared: Optional[str] = None
    sets: list = []
    declaration = None
    audited = None
    # Every call of the plugin's code (its declaration read, its construction, its methods) runs under the audit.
    try:
        with audit(distribution, group, name):
            try:
                check_declaration(held.plugin, group, name=name)
                declaration = _declared(held.plugin, group, name)
                sets = _option_sets(declaration, None)
            except AssertionError as error:
                declared = str(error)
            else:
                _behave(held.plugin, group, name, None, findings, values)
    except AssertionError as error:
        audited = str(error)
    if declared is not None:
        return results + [_result('declaration', False, declared),
                          _result('audit', audited is None, audited or 'it did nothing its identity does not name')], \
            note
    rules = ['declaration', 'values', 'calls']
    if group == 'coordinate_formats':
        rules += ['names', 'round_trip', 'malformed']
    passing = _passing(group, held.document, declaration, ', '.join(label for label, _ in sets))
    for rule in rules:
        if findings.failed(rule):
            results.append(_result(rule, False, findings.text([rule]).split(': FAIL: ', 1)[1]))
        else:
            results.append(_result(rule, True, passing[rule]))
    results.append(_result('audit', audited is None, audited or 'its calls did nothing its identity does not name'))
    processes, seeded, answers = _fresh_findings(distribution, group, name, budget)
    # Each fresh process's values and declaration digest against this process's too.
    if processes is None and answers and answers[0][1].get('values') != values.digest():
        processes = (f'{group}:{name} gave other values in fresh processes than in this one: '
                     f'{answers[0][1]["values"][:12]}, here {values.digest()[:12]}')
    here = held.entry['declaration_sha256']
    if seeded is None and answers and answers[0][1].get('declaration') != here:
        seeded = (f'the declaration digest depends on PYTHONHASHSEED: here ({_seed_here()}) it is {here[:12]}, in '
                  f'the fresh processes {answers[0][1]["declaration"][:12]} (a set\'s order, say)')
    seeds = ', '.join(seed for seed, _ in answers)
    results.append(_result('processes', processes is None,
                           processes or f'the same bytes here and in {len(answers)} fresh processes '
                                        f'({values.digest()[:12]})'))
    results.append(_result('hash_seed', seeded is None,
                           seeded or f'one declaration digest here ({_seed_here()}) and under PYTHONHASHSEED '
                                     f'{seeds}'))
    return results, note


def _report(distribution: str, group: Optional[str] = None, name: Optional[str] = None,
            budget: Optional[tuple[float, float]] = None) -> list[dict]:
    entries = _entries(distribution, group, name)
    if not entries:
        raise AssertionError(f'{distribution} has no installed entry point of eeglayoutlab here'
                             if group is None else
                             f'{distribution} has no installed entry point {name} of eeglayoutlab.{group} here')
    reports = []
    for item in entries:
        note = None
        if reports and budget is not None and time.monotonic() >= budget[0]:
            checks = [_result('processes', False, f'not run: the kit\'s {budget[1]:g} s were spent on the entries '
                                                  'before it')]
        else:
            checks, note = _entry_checks(item, budget)
        reports.append({'group': item['group'], 'name': item['name'], 'distribution': item['distribution'],
                        'version': item['version'], 'checks': checks, **({'note': note} if note else {})})
    return reports


def _report_text(reports: Sequence[Mapping[str, Any]]) -> str:
    """The report, a line for each check (a message's further lines below it), each line printable
    (``_printable``); ``PASS`` with the entry's ``note`` when it has one, or ``FAIL``."""
    lines = []
    for report in reports:
        lines.append(f'{report["group"]}:{report["name"]} of {report["distribution"]} {report["version"]}')
        for check in report['checks']:
            message = str(check['message']).splitlines() or ['']
            lines.append(f'  kit {check["check"]}: {"ok" if check["passed"] else "FAIL"}: {message[0]}')
            lines.extend(f'    {line}' for line in message[1:])
        passed = all(check['passed'] for check in report['checks'])
        lines.append('  FAIL' if not passed else f'  PASS ({report["note"]})' if report.get('note') else '  PASS')
    return '\n'.join(_printable(line) for line in lines)


def check_distribution(distribution: str, group: Optional[str] = None, name: Optional[str] = None) -> None:
    """The whole kit on each installed entry of ``distribution`` (or its entry ``name`` of ``group``): the resolver
    (``check_resolution``), the load as the host loads it, the declaration (``check_declaration``), the values and
    the calls (as ``check_noise_model``, ``check_metric`` or ``check_format``) under the audit, the fresh processes
    and the hash seed (``check_fresh_processes``). It runs in a fresh process of this interpreter
    (``python -m eeglayoutlab.plugins.testing``, importing the ``eeglayoutlab`` this process imported, the module's
    "Fresh processes"), within ``_DISTRIBUTION_SECONDS``, so that the plugin is loaded there as the host loads it,
    whatever this process has imported (a plugin's own tests import its classes), and the audit hook is added there,
    not here. ``group`` and ``name`` are given together or not at all, as the process takes ``GROUP NAME``: half of
    them is a ``TypeError``, before anything runs."""
    import tempfile

    if (group is None) != (name is None):
        raise TypeError('give group and name together, or neither')
    arguments = [distribution] + ([group, name] if group is not None else [])
    with tempfile.TemporaryFile() as answer:
        status, _, errors = _process(
            [sys.executable, '-c', _MODULE_CODE, os.path.dirname(_package_file()), '--answer-fd',
             str(answer.fileno()), '--seconds', f'{_DISTRIBUTION_SECONDS:g}', *arguments], _environment(),
            _DISTRIBUTION_SECONDS, pass_fds=(answer.fileno(),))
        if status is None:
            raise AssertionError(f'the kit ran past {_DISTRIBUTION_SECONDS:g} s on {distribution}')
        answer.seek(0)
        text = answer.read().decode('utf-8', 'replace').strip()
    try:
        found = json.loads(text.splitlines()[-1]) if text else None
    except ValueError:
        found = None
    if not isinstance(found, dict) or found.get('schema') != _ANSWER:
        said = _printable(errors.decode('utf-8', 'backslashreplace').strip()[-2000:]).replace('\\n', '\n')
        raise AssertionError(f'the kit gave no answer on {distribution} (exit status {status}):\n{said}')
    if found.get('error'):
        raise AssertionError(_printable(found['error']))
    reports = found['entries']
    if not reports or not all(check['passed'] for report in reports for check in report['checks']):
        failing = [{**report, 'checks': [check for check in report['checks'] if not check['passed']]}
                   for report in reports]
        raise AssertionError(f'{distribution} breaks the kit\'s rules:\n' + _report_text(
            [report for report in failing if report['checks']]))


def _parser() -> Any:
    """The command line of ``_main`` (``contracts/public-surface.json`` reads it)."""
    import argparse

    # An option is taken only as written: a prefix of one (``--sec``) could name another that a 1.x kit adds.
    parser = argparse.ArgumentParser(prog='python -m eeglayoutlab.plugins.testing',
                                     description="The conformance kit on an installed distribution's plugins.",
                                     allow_abbrev=False)
    parser.add_argument('--answer-fd', type=int, metavar='N', help='write the answer, one JSON line, to descriptor N')
    parser.add_argument('--seconds', type=float, metavar='S', help='the time the whole run may take')
    parser.add_argument('distribution')
    parser.add_argument('group', nargs='?', choices=_GROUPS)
    parser.add_argument('name', nargs='?')
    return parser


def _open_descriptor(descriptor: int) -> bool:
    """Whether ``descriptor`` is a file descriptor open in this process."""
    if descriptor < 0:
        return False
    try:
        os.fstat(descriptor)
    except (OSError, OverflowError, ValueError):  # not open, or no C int (review of 1.0's whole-surface round)
        return False
    return True


def _main(argv: Optional[Sequence[str]] = None) -> int:
    """``python -m eeglayoutlab.plugins.testing [--answer-fd N] [--seconds S] DISTRIBUTION [GROUP NAME]``: the whole
    kit on the distribution's entries, within ``S`` seconds (the module's "Fresh processes"), reported on standard
    output and, as one JSON line, on the descriptor ``N``; exit 0 when every rule holds and the report said so, 1 when
    one fails or the kit stopped (its answer's ``error``), 2 for misuse (among it a descriptor ``N`` that is not open,
    refused before anything runs)."""
    import signal

    parser = _parser()
    args = parser.parse_args(argv)
    if (args.group is None) != (args.name is None):
        parser.error('give GROUP and NAME together, or neither')
    if args.seconds is not None and not (math.isfinite(args.seconds) and args.seconds > 0):
        parser.error('--seconds is a positive number')
    if args.answer_fd is not None and not _open_descriptor(args.answer_fd):
        parser.error('--answer-fd is an open file descriptor')
    budget = None if args.seconds is None else (time.monotonic() + args.seconds - _RESERVE_SECONDS, args.seconds)
    signal.signal(signal.SIGTERM, _terminated)
    if args.answer_fd is not None:
        _watch_parent()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='backslashreplace')
        except (AttributeError, ValueError):
            pass
    reports: list = []
    try:
        reports = _report(args.distribution, args.group, args.name, budget)
        answer: dict = {'schema': _ANSWER, 'entries': reports}
        status = 0 if reports and all(check['passed'] for report in reports for check in report['checks']) else 1
    except AssertionError as error:  # no such entry
        answer, status = {'schema': _ANSWER, 'entries': [], 'error': str(error)}, 2
    except BaseException as error:  # noqa: BLE001 - whatever stopped the kit is no pass
        if _interrupted(error):
            raise
        answer, status = {'schema': _ANSWER, 'entries': [], 'error': f'the kit stopped: {_error(error)}'}, 1
        reports = []
    if 'error' in answer:
        print(_printable(f'eeglayoutlab.plugins.testing: {answer["error"]}'), file=sys.stderr, flush=True)
    if reports:
        print(_report_text(reports), flush=True)
    if args.answer_fd is not None:
        with os.fdopen(args.answer_fd, 'wb', closefd=True) as stream:
            stream.write((json.dumps(answer) + '\n').encode('utf-8'))
    return status


if __name__ == '__main__':
    sys.exit(_main())
