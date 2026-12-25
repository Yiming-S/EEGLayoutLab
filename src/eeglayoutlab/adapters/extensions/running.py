"""Plugins in the process that computes (plan 0006, slices 7 and 8; design 0006, sections 2, 3, 5 and 7): what loads
the plugins a request selects, calls them and checks what they give, for the worker that runs them and for the Python
interface alike: noise models (slice 7) and metrics (slice 8), on the same machinery.

**Where it runs.** The design-evaluation worker (``eeglayoutlab.workers.design_evaluation``) builds ``Plugins`` from
the selection the service passed it in ``EEGLAYOUTLAB_EXTENSIONS`` (``from_payload``); the Python interface
(``eeglayoutlab.api``) lists, loads and keeps the plugin in its own process (``installed_listing``, ``in_process``).
The service never imports a plugin, nor this module (the task system imports no module a worker runs).

**The plugin's own code** (its import, the reading of its declaration, its construction, the lookup of each method
and its call, and the reading and copying of what a call gives) runs in one block, ``_Loaded.call``, and nowhere
else, one call at a time in the process:

- whatever it raises is the plugin's failure (``load``, ``plugin_failed``, or ``invalid_options`` for a
  ``PluginOptionError`` of the construction, ``covariance()``, ``compute()`` or ``describe()``), ``SystemExit`` and
  ``GeneratorExit`` included; a genuine interruption alone passes, a ``KeyboardInterrupt`` that is no ``Exception``
  (``_interrupt``: a class of the plugin's deriving from both is its failure, whose text stays private);
- what it gives is converted and copied inside the block: a covariance to a host array of float64
  (``_host_array``, which reads exact types only), a metric's outputs to plain floats and ``None`` read once
  (``_copy_outputs``), a ``describe()`` to a plain copy read once (``_copy_described``), which is then checked and
  kept;
- under ``sys.pycache_prefix`` set to a fresh, empty directory (``loader.fresh_bytecode``), and with each source
  module of the entry it imports found by the verifying finder alone at its witnessed file, read once, checked
  against its digest and compiled as read (``loader.verified_sources``): a module whose file is missing or
  unreadable, or whose bytes are not the hashed ones, is ``changed``, whatever the plugin did with its
  ``ImportError``; a namespace package above them is found by the same finder at the directories its witnessed
  modules give, and one missing is ``changed`` too. Before each call and at the end of the block, a module of
  ``sys.modules`` that has the name or the file of a source module of the entry must still be the one a block
  verified (its ``__spec__.loader``, with the entry's digest; ``_Loaded.unverified``): one imported or reloaded
  outside a block is ``changed``. Only a block that passed makes its modules trusted for a later load or call
  (``_Loaded._settle``): a failed one's modules of the entry are taken out of the process, to be imported again (after
  an ordinary failure, the plugin's error, a dependency's module it imported is recorded by its distribution, as a
  passing block's), and a ``changed`` block that ran with modules of the entry imported before it, or an
  ``origin``, which cannot be undone, fails every later load and call of the entry in the process with that reason
  (``_POISONED``);
- with the state of the process saved before and restored after, each part whatever restoring another raises:
  ``random``'s state, numpy's legacy global stream (its bit generator, the object, then its whole legacy state,
  the cached Gaussian of ``np.random.normal`` included), ``np.seterr`` and its call, and the warnings filters. A
  plugin that replaces a function of the process (monkeypatching), or writes into a module's or an object's
  namespace, is beyond these checks: a plugin runs with the rights of the process (design 0006, section 7, the trust
  boundary);
- in the worker, with standard output (the descriptor, so ``print`` and ``os.write(1, ...)`` alike, and the
  ``sys.stdout`` object) going to standard error; the worker that runs plugins writes its events to a descriptor of
  its own from before the first plugin's import (``workers.design_evaluation``), so nothing a plugin writes, even
  buffered and flushed at the process's end, is an event.

**The worker's checks** (plan 0006, "How a plugin's identity stays fresh"); any failure leaves no record:

- **The environment and enablement again.** The worker's own environment (its prefix) and its own executable, as
  the service resolves one (``_executable_path``), must be the ones the service named; the enablement file the
  service named (``extensions/enabled.json`` of its data directory, read without blocking, a regular file only) must
  still enable the distribution there with the version, location and source it was selected with (else
  ``not_enabled`` or ``changed``). The installed distribution must still be that one (``changed``).
- **The identity before the load and after the last call.** The resolver (``resolver.resolve``) reads the entry from
  the files' bytes before the plugin is imported and again after its last call (``describe`` included); both must
  give the entry the service selected, digest for digest (``changed``).
- **The declaration.** After the load, the declaration of the loaded class, read as the probe reads it
  (``loader.declaration_document``), must have the digest of the entry, ``declaration_sha256``
  (``identity.declaration_sha256``; ``changed``): a declaration that its code does not decide (read from another
  file, say) is the one the key names.
- **Module origins.** A module of the plugin (or of a distribution it may import, not the runtime's) already imported
  before the load is ``origin``: its bytes are unknown; but not one that an earlier load or call of this process
  imported under the block above: a source module of the entry still as the verifying finder loaded it, with the
  entry's digest; another module of the entry from the same file with the same digest; a dependency's with the same
  value in both entries; or a module of the plugin's distribution that is not the entry's (another plugin's of the
  distribution, in disjoint modules), still as the verifying finder loaded it. Where one selected plugin's
  distribution requires another's (the plugin runtime's fix round, T3), its module is imported once, as whichever
  entry imports it first, and is alike for the other: a dependency's module that another entry's block verified as
  its own source, still as verified and its file still those bytes; and a module of the plugin's own distribution
  that another entry's block imported as its dependency's, still the module that block imported and the
  distribution's value now the one it had in that entry. Such a source module of the entry is then trusted as a
  verified one (``_Adopted``), though its bytes were held to its distribution's value, as a dependency's are, and
  not read through the verifying loader. The modules imported while the plugin's own code runs are recorded and
  checked as the probe checks them: a module of ``eeglayoutlab`` from outside the code tree (a package's places read
  as the import system wrote them), or one that ``resolver.audited`` finds outside the identity (a runtime
  distribution's, such as numpy, aside, and what a distribution the plugin may run imported itself, by who asked for
  each module in the block, ``loader.Verifier.asked``), is ``origin``.

What stays outside these checks: a resource the plugin reads, and an extension module, are hashed before the load
and after the last call, but not read through the verifying loader, so an edit made between those two hashings and
undone before the second is not seen; nor is anything the plugin reads from outside its distribution, beyond its
declaration. A source module of the entry that another entry's block imported as its dependency's (``_Adopted``) is
held to the digest its file had when that block imported it, not read through the verifying loader either: an edit
made between that import and that hashing is not seen.

**The Python interface** lists the plugins of its environment as the probe lists them (``installed_listing``) and
reads their status as the service reads it (``jobs.extensions.in_process_entry``); it loads a plugin once in its
process and keeps it (``in_process``), with the checks of the worker, refusing what the probe refuses
(``LoadRefusal``: its status and reason, which the service's ``SelectionError`` reads). At the start of each later
call the files of the entry are hashed again, the loaded class's declaration read again (``InProcess.check``) and
its modules found as a block verified them (``_Loaded.unverified``: a reload or an import outside the calls), and
the files again after the call's last use of the plugin (``Plugins.finish``): a change is ``changed``, at every call
while it lasts, and a new process loads the code as it is then. Its calls are serialized (``_SERIAL``); a thread of
the caller's that draws from ``random`` or numpy's global stream while a plugin runs may be rewound by the restore.
A plugin may not call the Python interface back: from another thread, that call waits for ``_SERIAL`` for ever (a
plugin runs with the rights of the process, and may not return in any case).

**Life of a plugin in a job** (``eeglayoutlab.plugins``): the class is constructed once, ``Plugin(options)``, with a
read-only mapping of the canonical options typed by the declaration (``int`` for an integer, ``float`` for a number,
``str``, ``bool``). A noise model is called for the reference, then for the candidate; where the candidate is the
standard64 reference itself (``exact_reference`` of the evaluation), one call, with ``is_reference`` true, serves
both, as the built-in models' one localization does (plan 0006, slice 7, settled). This is the protocol's meaning of
``is_reference``: the scene is the reference's, and its covariance is the reference's, the candidate's included.
A metric (slice 8) is constructed and its ``compute`` called once, in the order of the request's
``extension_metrics`` (by id), after the nominal scores exist and after every call of a noise plugin; each receives
an ``EvaluatedLayout`` of its own, which differs from another metric's in its ``seed`` alone. The plugins'
``describe()`` are read after the last call of any, in key order (``finish``).

**A metric's seed** (settled in slice 8, ``metric_seed``): derived from the request's ``seed``, the metric's id and
its canonical options alone, so independent of the order of the calls and of the other plugins selected:

    text   = JSON.stringify({"id": <id>, "options": <canonical options>, "seed": <request seed>})
             (members in this order; the options in their canonical order, by name; UTF-8)
    digest = SHA-256("eeglayoutlab/metric-seed/1" || 0x00 || text)
    seed   = (the first 8 bytes of digest, as a big-endian unsigned integer) mod 2^53

a nonnegative integer within 2^53 - 1, which JSON holds exactly. The text is written as ``JSON.stringify`` writes it
(``identity.declaration_text``, which sorts every object's keys: ``id``, ``options``, ``seed`` are in that order, and
canonical options are already sorted), so an option given as ``30``, ``30.0`` or ``3e1`` gives one seed.

**What the host checks of a metric's outputs** (settled in slice 8): ``compute`` gives a mapping whose names are
exactly the declared outputs (in any order; the record holds them in the declaration's order, by name), each value
``None`` or a real number (a Python ``int`` or ``float``, a numpy integer, ``float16``, ``float32`` or
``float64``; never ``longdouble``, a boolean, a string or anything else) that is finite as a float64. Anything else
(``NaN``, an infinity, a missing or an extra output, a wrong type, a mapping that is no ``Mapping``) is
``invalid_outputs``, and the job fails with no record. Its public detail names declared outputs only and counts the
others: an output's name the declaration did not check is the plugin's text.

**What the host checks of a covariance** (settled in slice 7, measured on the built-ins at standard64 and K = 8: on
Ernie sigma^2 = 1.2034773600621317e-15 V^2; the built-in ``spatial`` covariances are exactly symmetric with every
variance exactly sigma^2, the ``brain_background`` one exactly symmetric with its reference-free trace exactly
63 sigma^2 at the reference, and their smallest reference-free eigenvalues are 0.50 to 0.98 sigma^2). K, sigma^2 and
whether the scene is the reference's are the host's own values, taken before the scene is built (a plugin that
changes its scene changes nothing the host checks against). With ``TOLERANCE`` = 1e-9, so ``TOLERANCE * sigma^2`` =
1.2e-24 V^2 on Ernie:

- a K x K array of finite real numbers: an ``ndarray`` (not a subclass) of integers or of ``float16``, ``float32`` or
  ``float64``, or rows (lists or tuples) of Python or such numpy integers and floats; no ``longdouble`` (its width is
  the platform's), booleans, complex numbers, strings or objects (``invalid_covariance``);
- symmetric: ``max |C - C^T| <= TOLERANCE * sigma^2``; the host then uses ``(C + C^T) / 2``, so the localization's
  own symmetry check (relative 1e-10, element by element) holds exactly, and it must still be finite
  (``invalid_covariance``);
- every variance positive, under every calibration (``invalid_covariance``);
- positive definite once the common reference is removed: the Helmert contrast ``W = H C H^T`` (the localization's)
  is finite, has a Cholesky factor and its smallest eigenvalue is at least ``TOLERANCE * sigma^2``
  (``invalid_covariance``);
- the declared calibration (``calibration``): ``marginal``, every variance within ``TOLERANCE * sigma^2`` of
  sigma^2, on every call; ``contrast_power``, at the reference, ``trace(W)`` within ``TOLERANCE * (K - 1) sigma^2``
  of ``(K - 1) sigma^2``; ``changes_power``, neither, which the record says.

**``describe()``** (settled in slice 7; ``jobs/design_result.py`` checks the same bound of a stored record, by a
copy of its own, since the service imports no module a worker runs): a JSON object of at most ``DESCRIBE_DEPTH``
nested levels (the object itself is the first) and ``DESCRIBE_VALUES`` values in all (every member and item,
containers included); keys of 1 to ``DESCRIBE_KEY`` and strings of at most ``DESCRIBE_TEXT`` UTF-16 code units,
well-formed, without control characters (U+0000 to U+001F, U+007F to U+009F); numbers finite (an integer within
2^53 - 1); and no path (``path_like``): no backslash, and no word (split at white space) that begins with ``/``
followed by more characters, ``~`` (but for ``~`` and a digit, as in ``~1``), ``./``, ``../``, ``file:`` or a drive
letter and a separator, or that holds two or more ``/``, a web address (``http://``, ``https://``) aside. ``/``
alone, as in ``-d / L``, and a unit such as ``V/(A*m)`` are text. The worker also refuses a
string holding the home directory. Anything else is ``invalid_describe``. The value is copied once (a mapping by its
keys and items, a list or tuple by its items, a string, integer or float as the plain value it holds), and the copy
is checked and kept.

**Errors** are ``PluginRunError`` (a ``ValueError``): ``reason`` (``REASONS``), ``key`` (``<group>:<name>``) and a
public message the host writes, which names both and no path and holds no text of the plugin's (not the name of a
type it made). The plugin's own message (at most ``MESSAGE_LIMIT`` characters) and the end of its traceback
(``TRACEBACK_LIMIT``) go to standard error alone, which the service keeps as the job's local diagnostics, never in a
record or a public message (design 0006, section 7); an exception that cannot be written is said to be one.
"""
from __future__ import annotations

from collections.abc import Mapping
import contextlib
import hashlib
import importlib.machinery
import itertools
import math
import os
import random
import re
import shutil
import stat
import sys
import threading
import traceback
import types
from typing import Any, Callable, Iterator, Optional, Sequence
import warnings

import numpy as np

from ...plugins import EvaluatedLayout, NoiseScene, PluginOptionError

# The modules imported to read and load plugins (the resolver's ``packaging`` among them) are the host's: a plugin that
# may import one of them is not refused for finding it loaded (``_preloaded``).
_BEFORE = frozenset(sys.modules)
from . import identity, installed, loader, resolver  # noqa: E402
_MACHINERY = frozenset(sys.modules) - _BEFORE

__all__ = ['ENVIRONMENT', 'PAYLOAD_SCHEMA', 'REASONS', 'TOLERANCE', 'DESCRIBE_DEPTH', 'DESCRIBE_VALUES',
           'DESCRIBE_KEY', 'DESCRIBE_TEXT', 'MESSAGE_LIMIT', 'TRACEBACK_LIMIT', 'PluginRunError', 'LoadRefusal',
           'Plugins', 'NoisePlugin', 'MetricPlugin', 'InProcess', 'in_process', 'loaded', 'installed_listing',
           'describe_refusal', 'path_like', 'checked_covariance', 'checked_outputs', 'typed_options', 'metric_seed',
           'SEED_DOMAIN']

# The variable the service names a job's plugins in (``jobs.launch.EXTENSIONS_ENVIRONMENT``; a worker does not import
# the task system, and a test holds the two equal).
ENVIRONMENT = 'EEGLAYOUTLAB_EXTENSIONS'
PAYLOAD_SCHEMA = 'eeglayoutlab-worker-extensions/1'
ENABLED_SCHEMA = 'eeglayoutlab-extensions-enabled/1'
# Public texts of the reasons a job with a plugin fails (design 0006, section 7).
REASONS = types.MappingProxyType({
    'not_enabled': '插件已不再启用',
    'changed': '插件的代码、元数据或安装在选择后发生变化',
    'origin': '插件导入了身份以外的模块',
    'load': '插件无法加载',
    'invalid_options': '插件拒绝了所给选项',
    'plugin_failed': '插件计算出错',
    'invalid_covariance': '插件返回的噪声协方差无效',
    'calibration': '插件返回的噪声协方差不符合其声明的校准',
    'invalid_describe': '插件的记录描述无效',
    'invalid_outputs': '插件指标返回的输出无效',
})
TOLERANCE = 1e-9
DESCRIBE_DEPTH = 4
DESCRIBE_VALUES = 64
DESCRIBE_KEY = 64
DESCRIBE_TEXT = 256
MESSAGE_LIMIT = 2000
TRACEBACK_LIMIT = 8000
_ENABLED_LIMIT = 16 << 20
_MAX_SAFE_INTEGER = 2**53 - 1
_HOST = 'eeglayoutlab'
_CALIBRATIONS = ('marginal', 'contrast_power', 'changes_power')
_NOISE = 'noise_models'
_METRICS = 'metrics'
# The domain of a metric's seed (the module's "A metric's seed").
SEED_DOMAIN = b'eeglayoutlab/metric-seed/1\x00'
_FINDER_MODULE = re.compile(r'__editable___[A-Za-z0-9_]+_finder')
# The numpy scalars (and array types) a covariance and a metric's outputs may hold: every numpy integer type of C
# (``byte`` to ``longlong``, signed or not, whatever their names on this platform) and half, single and double; never
# ``longdouble``, whose width is the platform's (8 bytes on Apple silicon and Windows, 16 on x86-64 Linux), so that one
# plugin is checked alike on every platform (plan 0006, slice 8).
_NUMPY_REALS = frozenset(np.dtype(code).type for code in 'bhilqBHILQefd')
# A bound on the rows read of a covariance before its shape is checked (a layout has at most 64 electrodes).
_ROWS_LIMIT = 4096
# A bound on the names read of a metric's outputs (a declaration has at most 16; ``options.MAX_OUTPUTS``).
_OUTPUTS_LIMIT = 16


class PluginRunError(ValueError):
    """A job's plugin that failed (``reason`` of ``REASONS``, ``key``); the message is public: it names the plugin and
    the reason and holds no path."""

    def __init__(self, reason: str, key: str, detail: str = ''):
        self.reason, self.key, self.detail = reason, key, detail
        text = REASONS.get(reason, reason)
        super().__init__(f'{text}（插件 {key}，原因 {reason}{"：" + detail if detail else ""}）')


def _type_name(value: Any) -> str:
    """The name of ``value``'s type as the type holds it (a metaclass's ``__name__`` is not asked)."""
    try:
        return type.__dict__['__name__'].__get__(type(value), type)
    except BaseException:  # noqa: BLE001 - never more than a name
        return 'an exception'


def _interrupt(error: BaseException) -> bool:
    """A genuine interruption (Ctrl-C), the one exception that passes a plugin's block: a ``KeyboardInterrupt`` that
    is no ``Exception``. A plugin's class deriving from both, like ``SystemExit`` and ``GeneratorExit``, is the
    plugin's failure. Read from the exception's type (no ``__class__`` of the plugin's is asked)."""
    kind = type(error)
    return issubclass(kind, KeyboardInterrupt) and not issubclass(kind, Exception)


def _private(key: str, reason: str, error: BaseException) -> None:
    """The plugin's own message and the end of its traceback, to standard error: the job's local diagnostics. An
    exception whose text or representation raises is said to be one that cannot be written."""
    name = _type_name(error)
    try:
        text = f'{name}: {error}'[:MESSAGE_LIMIT]
    except BaseException:  # noqa: BLE001 - its __str__ is the plugin's
        text = f'{name}: (the exception cannot be written)'
    try:
        trace = ''.join(traceback.format_exception(type(error), error, error.__traceback__))[-TRACEBACK_LIMIT:]
    except BaseException:  # noqa: BLE001 - so are its traceback's texts
        trace = ''
    try:
        sys.stderr.write(f'plugin {key}: {reason}: {text}\n{trace}')
        sys.stderr.flush()
    except BaseException:  # noqa: BLE001 - diagnostics that cannot be written are none
        pass


# --- describe() ------------------------------------------------------------------------------------------------------

def _units(text: str) -> int:
    return len(text.encode('utf-16-le', 'surrogatepass')) // 2


def _well_written(text: str) -> bool:
    try:
        text.encode('utf-8')
    except UnicodeEncodeError:  # a lone surrogate
        return False
    return not any(ord(character) < 0x20 or 0x7f <= ord(character) <= 0x9f for character in text)


def path_like(text: str) -> bool:
    """Whether ``text`` could name a file (the module's "describe()")."""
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


_NOT_JSON = 'a value that is not a JSON value'


def describe_refusal(value: Any, home: Optional[str] = None) -> Optional[str]:
    """Why ``value`` is not a ``describe()`` a record may hold (the module's bound), else ``None``. ``home``: a text
    no string may hold (the worker gives the home directory). The reasons are the host's words alone."""
    if not isinstance(value, Mapping):
        return 'not an object'
    count = 0

    def text(item: str, limit: int, empty: bool) -> Optional[str]:
        if not _well_written(item) or _units(item) > limit or (not empty and not item):
            return 'a text that is not one, or too long'
        if path_like(item) or (home and len(home) > 1 and home in item):
            return 'a path'
        return None

    def members(item: Any, level: int) -> Optional[str]:
        """The members of the object or list ``item``, a container at nesting level ``level``."""
        if level > DESCRIBE_DEPTH:
            return f'nested deeper than {DESCRIBE_DEPTH} levels'
        if isinstance(item, Mapping):
            for key in item:
                if not isinstance(key, str):
                    return 'a key that is not a string'
                problem = text(key, DESCRIBE_KEY, False) or visit(item[key], level + 1)
                if problem:
                    return problem
            return None
        for member in item:
            problem = visit(member, level + 1)
            if problem:
                return problem
        return None

    def visit(item: Any, level: int) -> Optional[str]:
        """A member's value, which is at nesting level ``level`` if it is a container."""
        nonlocal count
        count += 1
        if count > DESCRIBE_VALUES:
            return f'more than {DESCRIBE_VALUES} values'
        if item is None or item is True or item is False:
            return None
        if isinstance(item, str):
            return text(item, DESCRIBE_TEXT, True)
        if isinstance(item, int):
            return None if abs(item) <= _MAX_SAFE_INTEGER else 'an integer beyond 2^53 - 1'
        if isinstance(item, float):
            return None if math.isfinite(item) else 'a number that is not finite'
        if isinstance(item, (Mapping, list, tuple)):
            return members(item, level)
        return _NOT_JSON

    return members(value, 1)  # the object itself is the first level and no value of its own


class _Unplain(Exception):
    """A ``describe()`` that is not copied: the host's reason."""


def _copy_described(value: Any) -> tuple[Optional[dict], Optional[str]]:
    """``(copy, None)``: a plain copy of what ``describe()`` gave, read once (dicts, lists, and strings, integers and
    floats of exact types, ``True``, ``False``, ``None``), within the bound's depth and count; or ``(None, reason)``.
    Run in the plugin's block: reading a mapping or a list runs the plugin's code."""
    count = 0

    def container(item: Any, level: int) -> Any:
        if level > DESCRIBE_DEPTH:
            raise _Unplain(f'nested deeper than {DESCRIBE_DEPTH} levels')
        if isinstance(item, Mapping):
            out = {}
            for key in itertools.islice(iter(item), DESCRIBE_VALUES + 1):
                if not issubclass(type(key), str):
                    raise _Unplain('a key that is not a string')
                out[str.__str__(key)] = copy(item[key], level + 1)
            return out
        return [copy(member, level + 1) for member in itertools.islice(iter(item), DESCRIBE_VALUES + 1)]

    def copy(item: Any, level: int) -> Any:
        nonlocal count
        count += 1
        if count > DESCRIBE_VALUES:
            raise _Unplain(f'more than {DESCRIBE_VALUES} values')
        if item is None or item is True or item is False:
            return item
        kind = type(item)
        if issubclass(kind, str):
            return str.__str__(item)
        if issubclass(kind, int):
            return int.__int__(item)
        if issubclass(kind, float):
            return float.__float__(item)
        if issubclass(kind, (Mapping, list, tuple)):
            return container(item, level)
        raise _Unplain(_NOT_JSON)

    if not isinstance(value, Mapping):
        return None, 'not an object'
    try:
        return container(value, 1), None
    except _Unplain as refused:
        return None, refused.args[0]


# --- The covariance --------------------------------------------------------------------------------------------------

def _helmert(k: int) -> np.ndarray:
    from ...core.metrics.prototype_localization import helmert_contrast

    return helmert_contrast(k)


def _host_array(value: Any) -> Optional[np.ndarray]:
    """``value`` as a new float64 array of the host's, or ``None`` when it is not an array of real numbers (the
    module's "What the host checks of a covariance"). Exact types only: nothing of a subclass's is called."""
    try:
        if type(value) is np.ndarray:
            if value.dtype.type in _NUMPY_REALS:
                return np.array(value, dtype=np.float64, copy=True)
            return None
        if type(value) not in (list, tuple) or len(value) > _ROWS_LIMIT:
            return None
        rows = []
        for row in value:
            if type(row) not in (list, tuple) or len(row) > _ROWS_LIMIT:
                return None
            items = []
            for item in row:
                kind = type(item)
                if kind is int:
                    items.append(float(item))
                elif kind is float:
                    items.append(item)
                elif kind in _NUMPY_REALS:
                    items.append(float(np.float64(item)))
                else:
                    return None
            rows.append(items)
        if len({len(row) for row in rows}) > 1:
            return None
        return np.array(rows, dtype=np.float64).reshape(len(rows), len(rows[0]) if rows else 0)
    except (OverflowError, ValueError, TypeError, MemoryError):
        return None


def checked_covariance(value: Any, count: int, variance: float, calibration: str,
                       is_reference: bool) -> tuple[Optional[np.ndarray], Optional[str], Optional[str]]:
    """``(covariance, None, None)``, the symmetrized covariance the localization takes, or ``(None, reason,
    detail)`` (the module's "What the host checks of a covariance"); ``count``, ``variance`` and ``is_reference`` are
    the host's own."""
    array = _host_array(value)
    if array is None:
        return None, 'invalid_covariance', 'not an array of real numbers'
    if array.shape != (count, count):
        return None, 'invalid_covariance', f'shape {array.shape}, not ({count}, {count})'
    with np.errstate(all='ignore'):
        if not np.all(np.isfinite(array)):
            return None, 'invalid_covariance', 'not finite'
        tolerance = TOLERANCE * variance
        if not float(np.max(np.abs(array - array.T))) <= tolerance:
            return None, 'invalid_covariance', 'not symmetric'
        array = .5 * (array + array.T)
        if not np.all(np.isfinite(array)):
            return None, 'invalid_covariance', 'not finite'
        if not np.all(np.diag(array) > 0):
            return None, 'invalid_covariance', 'a variance is not positive'
        contrast = _helmert(count)
        whitening = contrast @ array @ contrast.T
        whitening = .5 * (whitening + whitening.T)
        if not np.all(np.isfinite(whitening)):
            return None, 'invalid_covariance', 'not finite after the reference is removed'
        try:
            np.linalg.cholesky(whitening)
            smallest = float(np.linalg.eigvalsh(whitening)[0])
        except np.linalg.LinAlgError:
            return None, 'invalid_covariance', 'not positive definite after the reference is removed'
        if not smallest >= tolerance:
            return None, 'invalid_covariance', 'not positive definite after the reference is removed'
        if calibration == 'marginal' and not float(np.max(np.abs(np.diag(array) - variance))) <= tolerance:
            return None, 'calibration', 'marginal: a variance is not sigma^2'
        if calibration == 'contrast_power' and is_reference \
                and not abs(float(np.trace(whitening)) - (count - 1) * variance) <= tolerance * (count - 1):
            return None, 'calibration', \
                'contrast_power: the reference-free trace is not (K - 1) sigma^2 at the reference'
    return array, None, None


# --- A metric's outputs and seed ---------------------------------------------------------------------------------------

def _copy_outputs(value: Any, declared: Sequence[str]) -> tuple[Optional[dict], Optional[str]]:
    """``(copy, None)``: what ``compute()`` gave, read once into ``{name: float or None}`` (the module's "What the
    host checks of a metric's outputs"), at most one more name than a declaration may have; or ``(None, problem)``.
    Run in the plugin's block: reading a mapping runs the plugin's code. Whether the names are the declared ones and
    the numbers finite is ``checked_outputs``'s, outside the block. A problem names only a declared output
    (``declared``, names the declaration's check made host text): the public message holds no text of the plugin's."""
    if not isinstance(value, Mapping):
        return None, 'not a mapping'
    out: dict[str, Optional[float]] = {}
    for key in itertools.islice(iter(value), _OUTPUTS_LIMIT + 1):
        if not issubclass(type(key), str):
            return None, 'a name that is not a string'
        name = str.__str__(key)
        named = name if name in declared else 'an output not declared'
        item = value[key]
        kind = type(item)
        if item is None:
            out[name] = None
        elif kind is bool or kind not in _NUMPY_REALS and not issubclass(kind, (int, float)):
            return None, f'{named}: not a number or None'
        else:
            try:
                if kind in _NUMPY_REALS:
                    out[name] = float(np.float64(item))
                elif issubclass(kind, float):
                    out[name] = float.__float__(item)
                else:
                    out[name] = float(int.__int__(item))
            except OverflowError:
                return None, f'{named}: not finite'
    return out, None


def checked_outputs(value: Optional[Mapping[str, Optional[float]]], declared: Sequence[str]) \
        -> tuple[Optional[dict], Optional[str]]:
    """``(outputs, None)``: a metric's copied outputs in the declared order (``declared``), each a finite float or
    ``None``; or ``(None, problem)`` (``invalid_outputs``), which names declared outputs alone and counts the others
    (the plugin's names are its text, not the host's)."""
    if value is None:
        return None, 'not a mapping'
    missing = [name for name in declared if name not in value]
    extra = sum(1 for name in value if name not in declared)
    if missing or extra:
        return None, '; '.join(([f'missing {", ".join(missing)}'] if missing else [])
                               + ([f'{extra} not declared'] if extra else []))
    out = {}
    for name in declared:
        number = value[name]
        if number is not None and not math.isfinite(number):
            return None, f'{name}: not finite'
        out[name] = number
    return out, None


def metric_seed(seed: int, name: str, options: Mapping[str, Any]) -> int:
    """The seed of the metric ``name`` with its canonical ``options`` in a request of ``seed`` (the module's "A
    metric's seed"): nonnegative, within 2^53 - 1."""
    text = identity.declaration_text({'id': name, 'options': dict(options), 'seed': int(seed)})
    digest = hashlib.sha256(SEED_DOMAIN + text).digest()
    return int.from_bytes(digest[:8], 'big') & _MAX_SAFE_INTEGER


# --- Options ---------------------------------------------------------------------------------------------------------

def typed_options(declaration: Mapping[str, Any], given: Mapping[str, Any]) -> Optional[Mapping[str, Any]]:
    """The canonical options of a request (every declared option, by name) as the plugin receives them: a read-only
    mapping, ``int`` for an integer, ``float`` for a number, ``str``, ``bool``; ``None`` when they are not the
    declaration's canonical options."""
    properties = declaration.get('option_schema', {}).get('properties', {})
    if not isinstance(given, Mapping) or list(given) != list(properties):
        return None
    values: dict[str, Any] = {}
    for name, spec in properties.items():
        value, kind = given[name], spec.get('type')
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if kind == 'boolean' and isinstance(value, bool):
            values[name] = bool(value)
        elif kind == 'string' and isinstance(value, str):
            values[name] = str(value)
        elif kind == 'integer' and number and math.isfinite(value) and float(value).is_integer():
            values[name] = int(value)
        elif kind == 'number' and number and math.isfinite(value):
            values[name] = float(value) + 0.0
        else:
            return None
    return types.MappingProxyType(values)


# --- The state of the process around a plugin's code -----------------------------------------------------------------

def _flush(stream: Any) -> None:
    try:
        stream.flush()
    except BaseException:  # noqa: BLE001 - a stream the plugin broke
        pass


def _restored(*steps: Callable[[], Any]) -> None:
    """Runs every step, each whatever the others raise, then raises the first error."""
    first = None
    for step in steps:
        try:
            step()
        except BaseException as error:  # noqa: BLE001 - every part of the state is restored
            first = first or error
    if first is not None:
        raise first


@contextlib.contextmanager
def _host_state() -> Iterator[None]:
    """A block after which ``random``'s state, numpy's legacy global stream (its bit generator, the object, then its
    whole legacy state: the generator's state and the cached Gaussian of ``np.random.normal``), ``np.seterr`` with its
    call and the warnings filters are what they were before it; each is restored whatever restoring another raises."""
    held_random = random.getstate()
    generator = np.random.get_bit_generator()
    held_numpy = np.random.get_state(legacy=False)
    held_errors = np.geterr()
    held_call = np.geterrcall()
    filters = warnings.catch_warnings()
    filters.__enter__()
    try:
        yield
    finally:
        _restored(lambda: random.setstate(held_random),
                  lambda: np.random.set_bit_generator(generator),
                  lambda: np.random.set_state(held_numpy),
                  lambda: np.seterr(**held_errors),
                  lambda: np.seterrcall(held_call),
                  lambda: filters.__exit__(None, None, None))


@contextlib.contextmanager
def _stdout_to_stderr(active: bool) -> Iterator[None]:
    """When ``active`` (the worker): a block whose standard output, the descriptor and the ``sys.stdout`` object, is
    standard error's; what was written to it is flushed there before the descriptor is given back."""
    if not active:
        yield
        return
    held_out, held_err = sys.stdout, sys.stderr
    _flush(held_out)
    saved = os.dup(1)
    try:
        os.dup2(2, 1)
        try:
            yield
        finally:
            _flush(sys.stdout)
            _flush(held_out)
            sys.stdout, sys.stderr = held_out, held_err
            os.dup2(saved, 1)
    finally:
        os.close(saved)


# --- Loading ---------------------------------------------------------------------------------------------------------

def _regular(path: str, limit: int) -> Optional[bytes]:
    """The bytes of the regular file ``path`` (opened without blocking: a FIFO is not read), else ``None``."""
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOCTTY', 0))
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None
        data = bytearray()
        while len(data) <= limit:
            chunk = os.read(handle, 1 << 20)
            if not chunk:
                return bytes(data)
            data += chunk
        return None
    except OSError:
        return None
    finally:
        os.close(handle)


def _enabled(path: str, prefix: str, executable: str, distribution: str) -> Optional[dict]:
    """The enablement record of ``distribution`` in the environment ``(prefix, executable)`` of the file ``path``,
    ``None`` when there is none or the file is not an enablement."""
    data = _regular(path, _ENABLED_LIMIT)
    if data is None:
        return None
    try:
        value = installed.json_value(data.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(value, dict) or value.get('schema') != ENABLED_SCHEMA \
            or not isinstance(value.get('environments'), list):
        return None
    found = [item for item in value['environments'] if isinstance(item, dict) and item.get('prefix') == prefix
             and item.get('executable') == executable]
    if len(found) != 1 or not isinstance(found[0].get('distributions'), dict):
        return None
    record = found[0]['distributions'].get(distribution)
    return record if isinstance(record, dict) else None


def _source(found: Any) -> Optional[str]:
    """The URL of the directory ``found`` was installed from, as the probe reads it (``extension_probe._source``)."""
    try:
        direct = found.direct()
    except installed.Unreadable:
        return None
    if direct and isinstance(direct.get('dir_info'), dict) and isinstance(direct.get('url'), str):
        return direct['url']
    return None


def _code_tree() -> str:
    return os.path.dirname(os.path.dirname(os.path.realpath(sys.modules[_HOST].__file__)))


def _inside(path: str, directory: str) -> bool:
    return path == directory or path.startswith(directory.rstrip(os.sep) + os.sep)


def _standard(name: str) -> bool:
    return name.split('.')[0] in sys.stdlib_module_names


def _executable_path(python: str) -> str:
    """``jobs.extensions.executable_path``, of which this is a copy (a worker imports nothing of the task system; a
    test holds the two equal): the configured executable as one path per environment."""
    if os.sep not in python and not (os.altsep and os.altsep in python):
        python = shutil.which(python) or python
    path = os.path.abspath(python)
    current = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    prefix = os.path.dirname(os.path.dirname(current))
    seen = set()
    while os.path.islink(current) and current not in seen:
        seen.add(current)
        try:
            target = os.path.join(os.path.dirname(current), os.readlink(current))
        except OSError:
            break
        target = os.path.join(os.path.realpath(os.path.dirname(target)), os.path.basename(target))
        if not _inside(target, prefix):
            break
        current = target
    return current


# The modules this process imported while a plugin's own code ran (``_Loaded.running``): a module of an entry by its
# file and digest, ``('module', file, digest)``; a dependency's by its file, its distribution, the distribution's
# value in the entry, the module's loader and, for a source module, its file's digest then, ``('dependency', file,
# distribution, value, loader, digest)``. A later load may find them imported (``_preloaded``).
_IMPORTED: dict[str, tuple] = {}
# The loader (``loader.VerifiedSource``) of each module of an entry that a plugin's block verified as it imported it,
# or the adoption (``_Adopted``) of one a block imported as a dependency's: a module whose ``__spec__.loader`` is no
# longer that one was imported or reloaded outside the block.
_VERIFIED: dict[str, Any] = {}
# A plugin's code runs in one thread at a time (``_Loaded.call``).
_SERIAL = threading.RLock()
# The modules of an entry whose plugin's code ran in a block that failed in a way that cannot be undone (``changed``
# with modules of the entry already imported, ``origin``), with that reason: every later load or call of an entry
# that holds one fails so in this process (``_Loaded._settle``).
_POISONED: dict[str, str] = {}


def _namespace(module: Any) -> Optional[dict]:
    """The namespace of a module of ``sys.modules``, read without running anything of the module's (no
    ``__getattr__``, ``__getattribute__`` or ``__class__`` of its own); ``None`` for what is not a module."""
    if not issubclass(type(module), types.ModuleType):
        return None
    namespace = types.ModuleType.__dict__['__dict__'].__get__(module)
    return namespace if type(namespace) is dict else None


# The import system's search path of a namespace package (``eeglayoutlab.resources`` is one).
_NAMESPACE_PATH = getattr(sys.modules.get('importlib._bootstrap_external'), '_NamespacePath', None)


def _search(namespace: dict) -> Optional[list]:
    """The places of a package's ``__path__``, read without running anything: a list of names, or the import
    system's own namespace path (its last computed list); ``None`` for anything else."""
    search = namespace.get('__path__')
    if _NAMESPACE_PATH is not None and type(search) is _NAMESPACE_PATH:
        held = object.__getattribute__(search, '__dict__')
        search = held.get('_path') if type(held) is dict else None
    if type(search) is not list or not all(type(place) is str for place in search):
        return None
    return list(search)


def _file(module: Any) -> Optional[str]:
    """A module's ``__file__``, read as ``_namespace`` reads it."""
    namespace = _namespace(module)
    file = namespace.get('__file__') if namespace is not None else None
    return file if type(file) is str else None


def _loader(module: Any) -> Any:
    """The ``__spec__.loader`` of a module of ``sys.modules``, read as ``_namespace`` reads it; ``None`` without one."""
    spec = (_namespace(module) or {}).get('__spec__')
    return spec.loader if type(spec) is importlib.machinery.ModuleSpec else None


class _Adopted:
    """A source module of an entry that a block of another entry imported as a module of its dependency, the entry's
    own distribution, taken as the entry's own module (``_preloaded``, ``_dependency_alike``): ``_verified`` gives it
    while the module is still the one that block imported (its ``__spec__.loader`` is ``loader``), with the entry's
    ``digest`` and ``path``, as it gives the verifying loader of a module a block verified. Its bytes were never read
    through the verifying loader: they are held to its distribution's value, as a dependency's are, and to the digest
    its file had when that block imported it (``_remember``), which must be the entry's (review of the fix round)."""

    __slots__ = ('loader', 'digest', 'path')

    def __init__(self, loader: Any, digest: str, path: str):
        self.loader, self.digest, self.path = loader, digest, path


def _verified(name: str, module: Any, pending: Optional[Mapping[str, Any]] = None) -> Optional[Any]:
    """The verifying loader a plugin's block imported the module ``name`` with (one that passed, ``_VERIFIED``, or the
    block still running, ``pending``), or its adoption (``_Adopted``), when the module is still the one it loaded (its
    ``__spec__.loader`` is that loader); else ``None``."""
    held = (pending or {}).get(name, _VERIFIED.get(name))
    if held is None or _namespace(module) is None:
        return None
    if _loader(module) is not (held.loader if type(held) is _Adopted else held):
        return None
    return held


def _poison(resolution: Any, reason: str) -> None:
    for name in resolution.modules:
        _POISONED.setdefault(name, reason)


def _poisoned(resolution: Any) -> Optional[str]:
    """The reason a module of the entry ``resolution`` was poisoned for this process (``_POISONED``), if one was."""
    found = [_POISONED[name] for name in sorted(resolution.modules) if name in _POISONED]
    return found[0] if found else None


def _discard(names: Sequence[str]) -> None:
    """Takes the modules ``names`` out of ``sys.modules`` (and out of their parent package's namespace, where it
    holds them; deepest first), with what this process recorded of them, so that an import imports them again."""
    for name in sorted(set(names), key=lambda name: (-name.count('.'), name)):
        module = sys.modules.pop(name, None)
        _VERIFIED.pop(name, None)
        _IMPORTED.pop(name, None)
        parent, _, child = name.rpartition('.')
        namespace = _namespace(sys.modules.get(parent)) if parent else None
        if module is not None and namespace is not None and namespace.get(child) is module:
            del namespace[child]


def _owner(file: str, resolution: Any, environment: Any) -> Optional[str]:
    """The one dependency of ``resolution`` that owns ``file``, if one does."""
    owners = sorted({owner.name for owner in environment.owners(file)} & set(resolution.distributions))
    return owners[0] if len(owners) == 1 else None


def _remember(resolution: Any, environment: Any, found: Sequence[tuple[str, Optional[str]]],
              changed: Sequence[str]) -> None:
    for module, file in found:
        if module in changed or not isinstance(file, str):
            continue
        real = os.path.realpath(file)
        if module in resolution.modules:
            if module in resolution.code and real == os.path.realpath(resolution.modules[module]):
                _IMPORTED[module] = ('module', real, resolution.code[module])
            continue
        owner = _owner(file, resolution, environment)
        if owner is not None:
            # The digest of a source module's file as the block imported it, which an adoption must find again.
            data = _regular(real, installed.SOURCE_LIMIT) \
                if real.endswith(tuple(importlib.machinery.SOURCE_SUFFIXES)) else None
            _IMPORTED[module] = ('dependency', real, owner, resolution.distributions[owner],
                                 _loader(sys.modules.get(module)),
                                 hashlib.sha256(data).hexdigest() if data is not None else None)


def _still_verified(module: str, real: str) -> bool:
    """Whether the module ``module`` of ``sys.modules`` is still the one a block verified (or adopted) at the file
    ``real`` (``_verified``), and that file still holds the bytes of its digest."""
    held = _verified(module, sys.modules.get(module))
    if held is None or os.path.realpath(held.path) != real:
        return False
    data = _regular(real, installed.SOURCE_LIMIT)
    return data is not None and hashlib.sha256(data).hexdigest() == held.digest


def _imported_alike(module: str, file: Any, resolution: Any, environment: Any) -> bool:
    """Whether ``module``, found imported, was imported by a plugin's code of this process as the entry
    ``resolution`` would import it (the module's "Module origins"): a module of the entry from its file with its
    digest; a dependency's as a module of that dependency with the same value in both entries, or verified as a source
    module of an entry of that distribution, still as verified, its file still those bytes (the plugin runtime's fix
    round, T3)."""
    held = _IMPORTED.get(module)
    if held is None or not isinstance(file, str):
        return False
    real = os.path.realpath(file)
    if module in resolution.modules:
        return held == ('module', real, resolution.code.get(module)) \
            and real == os.path.realpath(resolution.modules[module])
    owner = _owner(file, resolution, environment)
    if owner is None:
        return False
    if held[0] == 'module':
        return held[1] == real and _still_verified(module, real)
    return held[:4] == ('dependency', real, owner, resolution.distributions[owner])


def _dependency_alike(module: str, held: Any, file: Optional[str], distribution: str,
                      value: Callable[[], Optional[str]]) -> bool:
    """Whether the module ``module`` (``held``, at ``file``) of the distribution ``distribution`` of an entry being
    loaded was imported by a block of this process as a module of its dependency (``_IMPORTED``), is still the module
    that block imported (its ``__spec__.loader``), and the distribution's value now (``value()``) is the one it had in
    that block's entry: imported as that entry would import it, held to its distribution's value as a dependency's
    module is (the plugin runtime's fix round, T3)."""
    record = _IMPORTED.get(module)
    if record is None or record[0] != 'dependency' or not isinstance(file, str):
        return False
    loader = _loader(held)
    return (record[1:3] == (os.path.realpath(file), distribution) and loader is not None and record[4] is loader
            and record[3] == value())


class _Loaded:
    """A loaded plugin class with what it was read from: its ``resolution``, the import path's distributions
    (``environment``), and the modules its own code imported (``modules``, each once) under the bytecode prefixes
    ``ignored`` (those of the blocks that imported them, ``_record``): both grow with what its code imports, not with
    its calls; ``asked`` holds who asked for each of them (``loader.Verifier.asked``). ``quiet``: its standard output
    goes to standard error (the worker)."""

    def __init__(self, key: str, plugin: Any, resolution: Any, environment: Any, quiet: bool = False):
        self.key, self.plugin, self.resolution, self.environment = key, plugin, resolution, environment
        self.quiet = quiet
        self.modules: list[tuple[str, Optional[str]]] = []
        self.ignored: list[str] = []
        self.asked: dict[str, tuple[str, ...]] = {}

    def _expected(self) -> dict[str, tuple[str, str, str]]:
        """The source modules of the entry, ``{name: (real path, sha256, path)}``, for ``loader.verified_sources``
        (an extension module is not read through it)."""
        return {name: (os.path.realpath(path), self.resolution.code[name], os.path.abspath(path))
                for name, path in self.resolution.modules.items()
                if name in self.resolution.code and path.endswith(tuple(importlib.machinery.SOURCE_SUFFIXES))}

    def _namespaces(self) -> dict[str, tuple[str, ...]]:
        """The namespace packages above the entry's modules (each name a module's prefix that is no module of the
        entry), ``{name: directories}``, each directory derived from the file of a module below it, for
        ``loader.verified_sources``. A regular package of the entry is a source module of it."""
        found: dict[str, set[str]] = {}
        for name, path in self.resolution.modules.items():
            directory = os.path.dirname(os.path.realpath(path))
            if os.path.basename(path).split('.')[0] == '__init__':
                directory = os.path.dirname(directory)
            parts = name.split('.')
            for depth in range(len(parts) - 1, 0, -1):
                prefix = '.'.join(parts[:depth])
                if prefix not in self.resolution.modules:
                    found.setdefault(prefix, set()).add(directory)
                directory = os.path.dirname(directory)
        return {name: tuple(sorted(places)) for name, places in found.items()}

    def unverified(self, pending: Optional[Mapping[str, Any]] = None) -> list[str]:
        """The modules of ``sys.modules`` named as a source module of the entry, or whose file is one, that are not
        the module a plugin's block verified with that name, file and digest (``_verified``; ``pending``: what the
        block that is ending verified): imported or reloaded outside the block, or under another name."""
        expected = self._expected()
        files = {real: name for name, (real, _, _) in expected.items()}
        names = {os.path.basename(real) for real in files}
        found = []
        for name, module in list(sys.modules.items()):
            file = _file(module)
            real = os.path.realpath(file) if file is not None and os.path.basename(file) in names else None
            if name not in expected and real not in files:
                continue
            held = _verified(name, module, pending)
            if (held is None or name not in expected or held.digest != expected[name][1]
                    or os.path.realpath(held.path) != expected[name][0]):
                found.append(name)
        return sorted(found)

    @contextlib.contextmanager
    def running(self) -> Iterator[Any]:
        """A block in which the plugin's own code runs (the module's "The plugin's own code"): fresh bytecode, the
        entry's modules verified as they are imported, the state of the process kept, and the modules it imports
        recorded. It gives the verifier, whose ``changed`` names a module whose bytes were not the hashed ones; at the
        end, its ``found`` holds the modules the block imported and ``held`` the modules of the entry imported before
        it. Nothing of the block is trusted until ``_settle`` says how it ended."""
        with loader.fresh_bytecode() as prefix, _stdout_to_stderr(self.quiet), _host_state(), \
                loader.verified_sources(self._expected(), self._namespaces()) as verifier:
            before = set(sys.modules)
            verifier.held = sorted(name for name in self.resolution.modules if name in before)
            verifier.found = []
            try:
                yield verifier
            finally:
                verifier.changed += [name for name in self.unverified(verifier.loaded) if name not in verifier.changed]
                verifier.found = loader.loaded_since(before)
                self.asked.update((name, verifier.asked[name]) for name, _ in verifier.found if name in verifier.asked)
                self._record(prefix, verifier.found)

    def _record(self, prefix: str, found: Sequence[tuple[str, Optional[str]]]) -> None:
        """Keeps, of the modules a block imported (``found``), those ``modules`` does not hold yet, and then the block's
        bytecode prefix in ``ignored``, which the audit reads with them (a block that imported nothing new, as every
        call of a long process does once its modules are imported, adds nothing; the plugin runtime's fix round,
        T10)."""
        held = set(self.modules)
        new = [item for item in found if item not in held]
        if new:
            self.modules += new
            self.ignored.append(prefix)

    def _settle(self, verifier: Any, failed: bool) -> None:
        """What a block leaves, once it has ended. A block that passed: the modules it verified are trusted
        (``_VERIFIED``) and those it imported recorded (``_remember``), for a later load or call. A block that failed
        (``changed``, the plugin's error, or its end raising): no module of the entry it imported is trusted, and those
        (with the namespace packages above them) are taken out of the process (``_discard``), so that a later call
        imports them again. After an ordinary failure (the plugin's error: ``load``, ``plugin_failed``,
        ``invalid_options``, its end raising), the modules of dependencies it imported for the first time are recorded
        as a passing block's are, by their distribution, so that a later load of the plugin is not ``origin`` for them;
        after ``changed`` nothing is. A ``changed`` block that ran with modules of the entry imported before it, which
        may keep what that run made of them, poisons the entry's modules (``_POISONED``): every later load or call is
        ``changed``."""
        if not failed:
            _VERIFIED.update(verifier.loaded)
            if self.environment is not None:
                _remember(self.resolution, self.environment, verifier.found, ())
            return
        namespaces = self._namespaces()
        entry = [name for name, _ in verifier.found if name in self.resolution.modules or name in namespaces]
        _discard(entry)
        if not verifier.changed and self.environment is not None:
            _remember(self.resolution, self.environment,
                      [(name, file) for name, file in verifier.found if name not in entry], ())
        if verifier.changed and verifier.held:
            _poison(self.resolution, 'changed')

    def call(self, function: Callable[..., Any], *arguments: Any, failure: str = 'plugin_failed',
             options: bool = False, convert: Optional[Callable[[Any], Any]] = None) -> Any:
        """``function(*arguments)``, converted by ``convert``, both in the plugin's block, one call of a plugin's code
        at a time in the process. Whatever they raise is ``PluginRunError`` ``failure`` (``invalid_options`` for a
        ``PluginOptionError`` when ``options``), its text the job's diagnostics alone. A module of the entry not as
        hashed, before the call (``unverified``: imported or reloaded outside a block since) or in it, is
        ``changed``."""
        with _SERIAL:
            poisoned = _poisoned(self.resolution)
            if poisoned is not None:
                sys.stderr.write(f'plugin {self.key}: {poisoned}: a block of this process failed with it, and what it '
                                 'left cannot be undone\n')
                raise PluginRunError(poisoned, self.key)
            stale = self.unverified()
            if stale:
                sys.stderr.write(f'plugin {self.key}: changed: {", ".join(stale)[:MESSAGE_LIMIT]} not imported as '
                                 'it was hashed\n')
                raise PluginRunError('changed', self.key)
            return self._call(function, arguments, failure, options, convert)

    def _call(self, function: Callable[..., Any], arguments: Sequence[Any], failure: str, options: bool,
              convert: Optional[Callable[[Any], Any]]) -> Any:
        outcome = None
        value = None
        verifier = None
        interrupted = None
        try:
            with self.running() as verifier:
                try:
                    value = function(*arguments)
                    if convert is not None:
                        value = convert(value)
                except BaseException as error:  # noqa: BLE001 - the plugin's: SystemExit, GeneratorExit included
                    if _interrupt(error):
                        interrupted = error
                        raise
                    outcome = 'invalid_options' if options and issubclass(type(error), PluginOptionError) else failure
                    _private(self.key, outcome, error)
                    value = None
        except BaseException as error:  # noqa: BLE001 - the end of the block: what the plugin left behind raised
            if verifier is not None:
                self._settle(verifier, failed=True)
            if interrupted is not None:  # a genuine interruption passes (no truth of the exception's is asked)
                raise interrupted
            if _interrupt(error):
                raise
            _private(self.key, failure, error)
            raise PluginRunError(failure, self.key) from None
        self._settle(verifier, failed=outcome is not None or bool(verifier.changed))
        if verifier.changed:
            sys.stderr.write(f'plugin {self.key}: changed: {", ".join(verifier.changed)[:MESSAGE_LIMIT]} not the '
                             'source that was hashed\n')
            raise PluginRunError('changed', self.key)
        if outcome is not None:
            raise PluginRunError(outcome, self.key)
        return value

    def declared(self, group: str) -> tuple[Optional[dict], Optional[tuple], Optional[str]]:
        """``(document, refusal, digest)``: the declaration of the loaded class as the probe reads it
        (``loader.declaration_document``) and its ``identity.declaration_sha256``, ``None`` when it cannot be written
        as the probe writes it; read in the plugin's block (``load`` when that raises)."""
        return self.call(_declaration, self.plugin, group, failure='load')

    def audit(self) -> None:
        """``origin`` when a module the plugin's code imported is outside the identity (the module's "Module
        origins")."""
        tree = _code_tree()
        outside = []
        for module, file in self.modules:
            if module.split('.')[0] != _HOST:
                continue
            places = [file] if file else (_search(_namespace(sys.modules.get(module)) or {}) or [None])
            if not all(place and _inside(os.path.realpath(place), tree) for place in places):
                outside.append(module)
        counted = [(module, file) for module, file in self.modules
                   if file is None or not ({owner.name for owner in self.environment.owners(file)} & resolver.RUNTIME)]
        seen = [finding for finding in resolver.audited(self.resolution, counted, (), self.environment,
                                                        ignored=self.ignored, asked=self.asked)
                if finding.code == 'import']
        if outside or seen:
            messages = [f'{module}, a module of eeglayoutlab from outside the code tree' for module in outside]
            messages += [finding.message for finding in seen]
            sys.stderr.write(f'plugin {self.key}: origin: {"; ".join(messages)[:MESSAGE_LIMIT]}\n')
            # The module from outside stays imported, where a later import of it records nothing: never undone.
            _poison(self.resolution, 'origin')
            raise PluginRunError('origin', self.key)


def _declaration(plugin: Any, group: str) -> tuple[Optional[dict], Optional[tuple], Optional[str]]:
    document, refusal = loader.declaration_document(plugin, group)
    digest = None
    if refusal is None:
        try:
            digest = identity.declaration_sha256(document)
        except (ValueError, TypeError, RecursionError):
            digest = None
    return document, refusal, digest


def _value_now(environment: Any, distribution: str) -> Optional[str]:
    """The value the installed ``distribution`` would enter an entry with now (``installed.Environment.value``),
    ``None`` when it cannot be formed."""
    found = environment.first.get(distribution)
    try:
        return environment.value(found)[0] if found is not None else None
    except installed.Unreadable:
        return None


def _preloaded(resolution: Any, environment: Any, adopted: Optional[dict] = None,
               changed: Optional[list] = None) -> list[str]:
    """The modules of the plugin, or of a distribution it may import other than the runtime's, already imported (the
    host's own machinery aside, ``_MACHINERY``), but for those an earlier load or call imported alike: a source module
    of the entry still as a plugin's block verified it with the entry's digest (``_verified``), another module of the
    entry or a dependency's as ``_imported_alike`` finds it, and a module of the plugin's distribution that is not
    the entry's (another plugin's of that distribution) still as a block verified it. A module of the plugin's
    distribution that another entry's block imported as its dependency's is alike too while the distribution's value
    is the one it had in that entry (``_dependency_alike``; the plugin runtime's fix round, T3): a source module of the
    entry so imported is put in ``adopted`` (``_Adopted``), for the load to trust as it trusts a verified one, when
    its file had the entry's digest as that block imported it; when it had another, the module is put in ``changed``
    (the file changed since the module was imported) instead."""
    watched = ({resolution.distribution} | set(resolution.allowed)) - resolver.RUNTIME
    value: list[Optional[str]] = []

    def own_value() -> Optional[str]:
        """The value of the plugin's distribution now, read once and only when a module asks for it."""
        if not value:
            value.append(_value_now(environment, resolution.distribution))
        return value[0]

    found = []
    for module in sorted(set(sys.modules) - _MACHINERY):
        held = sys.modules.get(module)
        file = _file(held)
        verified = _verified(module, held)
        if module in resolution.modules:
            path = resolution.modules[module]
            if path.endswith(tuple(importlib.machinery.SOURCE_SUFFIXES)):
                alike = verified is not None and verified.digest == resolution.code.get(module) \
                    and os.path.realpath(verified.path) == os.path.realpath(path)
                if not alike and adopted is not None and isinstance(file, str) \
                        and os.path.realpath(file) == os.path.realpath(path) and module in resolution.code \
                        and _dependency_alike(module, held, file, resolution.distribution, own_value):
                    if _IMPORTED[module][5] == resolution.code[module]:
                        adopted[module] = _Adopted(_loader(held), resolution.code[module], path)
                        alike = True
                    elif changed is not None:
                        changed.append(module)  # the module in memory is not the file's bytes now
                        alike = True
            else:
                alike = _imported_alike(module, file, resolution, environment)
            if not alike:
                found.append(module)
            continue
        if module.split('.')[0] == _HOST or _standard(module) or _FINDER_MODULE.fullmatch(module):
            continue  # an editable install's finder, which its path file imports to map its modules (as the probe)
        if file is None:
            continue
        owners = {owner.name for owner in environment.owners(file)}
        if not owners & watched:
            continue
        if verified is not None and resolution.distribution in owners \
                and os.path.realpath(verified.path) == os.path.realpath(file):
            continue  # not the entry's code: another plugin's of its distribution, verified as that one imported it
        if resolution.distribution in owners \
                and _dependency_alike(module, held, file, resolution.distribution, own_value):
            continue  # not the entry's code either: another entry's dependency's, its distribution unchanged
        if not _imported_alike(module, file, resolution, environment):
            found.append(module)
    return found


def _reading(distribution: str, version: str, location: str, source: Optional[str]) -> Optional[Any]:
    """The import path's distributions now, when ``distribution`` is installed there as ``(version, location,
    source)``; else ``None``."""
    environment = resolver.Environment()
    found = environment.first.get(distribution)
    if (found is None or found.version != version or os.path.realpath(found.metadata) != location
            or _source(found) != source):
        return None
    return environment


def _resolved(key: str, distribution: str, group: str, name: str, version: str, location: str,
              source: Optional[str], expected: Mapping[str, Any]) -> tuple[Any, Any]:
    """``(resolution, environment)`` of an entry read from its files now, which must be the installed distribution
    ``(version, location, source)`` and give what the files gave of the entry ``expected``, digest for digest; else
    ``changed``."""
    environment = _reading(distribution, version, location, source)
    if environment is None:
        raise PluginRunError('changed', key)
    resolution = resolver.resolve(distribution, group, name, environment=environment)
    if resolution.refusals or resolution.resolved() != {member: expected.get(member) for member in identity.RESOLVED}:
        raise PluginRunError('changed', key)
    return resolution, environment


def _load(key: str, group: str, name: str, resolution: Any, environment: Any,
          quiet: bool = False) -> tuple[_Loaded, tuple]:
    """The class of the entry, imported in the plugin's block through the one loading boundary (``loader.load``),
    with its declaration (``_Loaded.declared``), and the origins of what both imported checked; no other plugin code
    runs meanwhile (``_SERIAL``)."""
    with _SERIAL:
        poisoned = _poisoned(resolution)
        if poisoned is not None:
            sys.stderr.write(f'plugin {key}: {poisoned}: a block of this process failed with it, and what it left '
                             'cannot be undone\n')
            raise PluginRunError(poisoned, key)
        adopted: dict[str, _Adopted] = {}
        changed: list[str] = []
        preloaded = _preloaded(resolution, environment, adopted, changed)
        if changed:
            sys.stderr.write(f'plugin {key}: changed: {", ".join(changed)[:MESSAGE_LIMIT]} changed on disk since '
                             'another plugin imported it\n')
            raise PluginRunError('changed', key)
        if preloaded:
            sys.stderr.write(f'plugin {key}: origin: {", ".join(preloaded)[:MESSAGE_LIMIT]} imported before the '
                             'plugin was loaded\n')
            raise PluginRunError('origin', key)
        _VERIFIED.update(adopted)
        held = _Loaded(key, None, resolution, environment, quiet)
        held.plugin = held.call(loader.load, group, name, resolution.entry_point, failure='load')
        declared = held.declared(group)
        held.audit()
        return held, declared


# --- The Python interface's loads: once per process --------------------------------------------------------------------

class LoadRefusal(Exception):
    """A plugin the Python interface does not load, as the probe would refuse it: ``status`` (``disabled`` or
    ``refused``) and ``reason`` (the catalog's), which ``jobs.extensions.refuse_unready`` reads."""

    def __init__(self, status: str, reason: str):
        self.status, self.reason = status, reason
        super().__init__(f'{status}: {reason}')


class InProcess:
    """A plugin the Python interface loaded in its process (``in_process``): its class, its entry (``entry``,
    ``code_sha256``, ``identity_sha256``), the installed distribution it came from and the declaration document its
    class gave (``document``)."""

    def __init__(self, key: str, group: str, name: str, loaded_class: _Loaded, entry: Mapping[str, Any],
                 held: Mapping[str, Any], declaration: Mapping[str, Any]):
        self.key, self.group, self.name, self._loaded = key, group, name, loaded_class
        self.entry = dict(entry)
        self.code_sha256, self.identity_sha256 = identity.code_sha256(entry), identity.identity_sha256(entry)
        self.installed = dict(held)
        self.document = declaration

    @property
    def plugin(self) -> Any:
        return self._loaded.plugin

    def files(self) -> None:
        """``changed`` unless the files give the entry loaded, digest for digest."""
        held = self.installed
        _resolved(self.key, held['distribution'], self.group, self.name, held['version'], held['location'],
                  held['source'], self.entry)

    def check(self) -> None:
        """``changed`` unless the files give the entry loaded and the loaded class still gives its declaration (the
        module's "The Python interface")."""
        self.files()
        _, refusal, digest = self._loaded.declared(self.group)
        if refusal is not None or digest != self.entry['declaration_sha256']:
            raise PluginRunError('changed', self.key)


_PROCESS: dict[str, InProcess] = {}


def installed_listing() -> list[dict]:
    """The entry points of ``eeglayoutlab.<group>`` of every group, of the distributions this process imports from (the
    first installation of each name), as the probe lists them (``extension_probe.listing``): ``{group, name, target,
    distribution, version, location, source}`` each."""
    groups = {f'{_HOST}.{group}': group for group in loader.GROUPS}
    found = []
    for item in installed.Environment().installed:
        if not item.first:
            continue
        try:
            points = item.entry_points()
        except installed.Unreadable:
            continue
        ours = [(groups[group], name, target) for group, name, target in points if group in groups]
        if not ours:
            continue
        location, source = os.path.realpath(item.metadata), _source(item)
        for group, name, target in ours:
            found.append({'group': group, 'name': name, 'target': target, 'distribution': item.name,
                          'version': item.version, 'location': location, 'source': source})
    return found


def in_process(group: str, name: str, distribution: str, version: str, location: str,
               source: Optional[str]) -> InProcess:
    """The plugin ``name`` of ``group`` of the installed ``distribution`` as this process loaded it (the module's
    "The Python interface"): loaded once, with the worker's checks, and checked again at each later call
    (``InProcess.check``, ``PluginRunError`` ``changed``). What the probe would refuse is ``LoadRefusal``."""
    key = f'{group}:{name}'
    held = _PROCESS.get(key)
    if held is not None:
        if held.installed != {'distribution': distribution, 'version': version, 'location': location,
                              'source': source}:
            raise PluginRunError('changed', key, 'loaded in this process from another installation')
        held.check()
        return held
    environment = _reading(distribution, version, location, source)
    if environment is None:
        raise LoadRefusal('disabled', 'changed')
    resolution = resolver.resolve(distribution, group, name, environment=environment)
    if resolution.refusals:
        raise LoadRefusal('refused', 'resolution')
    try:
        loaded_class, (document, refusal, digest) = _load(key, group, name, resolution, environment)
    except PluginRunError as error:  # load, origin; changed: a module not as hashed when it was imported
        raise LoadRefusal('refused', 'changed_during_probe' if error.reason == 'changed' else error.reason) from None
    again = resolver.resolve(distribution, group, name, environment=resolver.Environment(environment.path))
    if again.refusals or again.resolved() != resolution.resolved():
        raise LoadRefusal('refused', 'changed_during_probe')
    if refusal is not None or digest is None:
        raise LoadRefusal('refused', 'declaration')
    held = InProcess(key, group, name, loaded_class, resolution.entry(digest),
                     {'distribution': distribution, 'version': version, 'location': location, 'source': source},
                     document)
    _PROCESS[key] = held
    return held


def loaded(key: str) -> Optional[InProcess]:
    """What this process loaded of the plugin ``key``, if anything."""
    return _PROCESS.get(key)


# --- A job's plugins -----------------------------------------------------------------------------------------------------

def _method(instance: Any, name: str, *arguments: Any) -> Any:
    """The method ``name`` of the plugin's ``instance``, looked up and called: both are the plugin's code (a
    ``__getattribute__`` of its own, an import it makes there), so both run in its block (``_Loaded.call``)."""
    return getattr(instance, name)(*arguments)


class _Constructed:
    """A plugin constructed for one job (its instance, of the class ``held`` loaded): what every group shares, its
    bounded ``describe()``."""

    def __init__(self, owner: Plugins, spec: Mapping[str, Any], held: _Loaded, instance: Any):
        self._owner, self._spec, self._held, self._instance = owner, spec, held, instance
        self.key, self.id = spec['key'], spec['name']
        self.calls = 0

    def _describe(self, home: Optional[str]) -> dict:
        plain, problem = self._held.call(_method, self._instance, 'describe', options=True, convert=_copy_described)
        problem = problem or describe_refusal(plain, home)
        if problem is not None:
            raise PluginRunError('invalid_describe', self.key, problem)
        return plain


class NoisePlugin(_Constructed):
    """A noise-model plugin constructed for one job: ``covariance`` checks and gives what the localization takes,
    ``description`` is the record's ``provenance.noise_model``."""

    def __init__(self, owner: Plugins, spec: Mapping[str, Any], held: _Loaded, instance: Any):
        super().__init__(owner, spec, held, instance)
        self.calibration = spec['declaration']['calibration']

    @property
    def description(self) -> dict:
        return {'kind': 'plugin', 'id': self.id, 'calibration': self.calibration, 'applies_to': ['localization']}

    def covariance(self, *, xyz_mm: Any, field: Any, source_weights: Any, variance_v2: float, source_moment_am: float,
                   is_reference: bool, reference_xyz_mm: Any, reference_field: Any) -> np.ndarray:
        """The checked K x K covariance of one scene (read-only copies of the host's arrays), checked against the
        host's own K, sigma^2 and ``is_reference``, taken before the scene is built."""
        count, variance, reference = int(np.shape(xyz_mm)[0]), float(variance_v2), bool(is_reference)
        scene = NoiseScene(xyz_mm=xyz_mm, field=field, source_weights=source_weights, variance_v2=variance,
                           source_moment_am=float(source_moment_am), is_reference=reference,
                           reference_xyz_mm=reference_xyz_mm, reference_field=reference_field)
        value = self._held.call(_method, self._instance, 'covariance', scene, options=True, convert=_host_array)
        self.calls += 1
        covariance, reason, detail = checked_covariance(value, count, variance, self.calibration, reference)
        if reason is not None:
            raise PluginRunError(reason, self.key, detail or '')
        return covariance


class MetricPlugin(_Constructed):
    """A metric plugin constructed for one job: ``compute`` gives its checked outputs for one evaluated layout."""

    def __init__(self, owner: Plugins, spec: Mapping[str, Any], held: _Loaded, instance: Any,
                 options: Mapping[str, Any]):
        super().__init__(owner, spec, held, instance)
        self.outputs = tuple(spec['declaration']['outputs'])
        self._options = options

    def compute(self, seed: int, layout: Mapping[str, Any]) -> dict:
        """The metric's outputs, ``{name: float or None}`` in the declared order, for the evaluated layout whose
        members are ``layout`` (``EvaluatedLayout``'s but ``seed``: read-only copies of the host's arrays), with the
        metric's own seed derived from the request's ``seed`` (``metric_seed``)."""
        value = EvaluatedLayout(**layout, seed=metric_seed(seed, self.id, self._options))
        outputs = self.outputs
        copied, problem = self._held.call(_method, self._instance, 'compute', value, options=True,
                                          convert=lambda given: _copy_outputs(given, outputs))
        self.calls += 1
        outputs, problem = checked_outputs(copied, self.outputs) if problem is None else (None, problem)
        if problem is not None:
            raise PluginRunError('invalid_outputs', self.key, problem)
        return outputs


class Plugins:
    """The plugins of one job (the module's docstring): ``noise(model)`` constructs the noise model a request's
    ``noise_model`` selects, ``metrics(selected, seed, layout)`` constructs and computes the metrics its
    ``extension_metrics`` selects, and ``finish()``, after the last call, gives ``provenance.extensions`` once every
    check of the end passed."""

    def __init__(self, specs: Sequence[Mapping[str, Any]], *, payload: Optional[Mapping[str, Any]] = None,
                 held: Optional[Mapping[str, InProcess]] = None):
        self._specs = {spec['key']: spec for spec in specs}
        self._payload = payload
        self._held = dict(held or {})
        self._used: dict[str, _Constructed] = {}

    @classmethod
    def from_payload(cls, payload: Any) -> Plugins:
        """The plugins the service selected for a job (``EEGLAYOUTLAB_EXTENSIONS``, parsed)."""
        if not isinstance(payload, dict) or payload.get('schema') != PAYLOAD_SCHEMA \
                or not isinstance(payload.get('plugins'), list) \
                or not all(isinstance(payload.get(name), str) for name in ('enabled', 'prefix', 'executable')):
            raise ValueError(f'{ENVIRONMENT} is not a selection of plugins')
        specs = []
        for spec in payload['plugins']:
            members = ('key', 'group', 'name', 'distribution', 'version', 'location', 'target', 'code_sha256',
                       'identity_sha256')
            if not isinstance(spec, dict) or not all(isinstance(spec.get(name), str) for name in members) \
                    or not (spec.get('source') is None or isinstance(spec.get('source'), str)) \
                    or not all(isinstance(spec.get(name), dict) for name in ('entry', 'declaration')) \
                    or not isinstance(spec['entry'].get('declaration_sha256'), str) \
                    or spec['key'] != f'{spec["group"]}:{spec["name"]}':
                raise ValueError(f'{ENVIRONMENT} is not a selection of plugins')
            specs.append(spec)
        return cls(specs, payload=payload)

    def _worker_load(self, spec: Mapping[str, Any]) -> _Loaded:
        payload, key = self._payload, spec['key']
        if os.path.realpath(sys.prefix) != payload['prefix']:
            raise PluginRunError('changed', key, 'another environment')
        if _executable_path(sys.executable) != payload['executable']:
            raise PluginRunError('changed', key, 'another interpreter')
        record = _enabled(payload['enabled'], payload['prefix'], payload['executable'], spec['distribution'])
        if record is None:
            raise PluginRunError('not_enabled', key)
        if [record.get('version'), record.get('location'), record.get('source')] != [
                spec['version'], spec['location'], spec['source']]:
            raise PluginRunError('changed', key)
        resolution, environment = _resolved(key, spec['distribution'], spec['group'], spec['name'], spec['version'],
                                            spec['location'], spec['source'], spec['entry'])
        if resolution.entry_point != spec['target']:
            raise PluginRunError('changed', key)
        held, (_, refusal, digest) = _load(key, spec['group'], spec['name'], resolution, environment, quiet=True)
        # The declaration of the class loaded is the one the probe read and the key names (``declaration_sha256``).
        if refusal is not None or digest != spec['entry']['declaration_sha256']:
            raise PluginRunError('changed', key)
        return held

    def _construct(self, key: str, given: Any) -> tuple[Mapping[str, Any], _Loaded, Any, Mapping[str, Any]]:
        """``(spec, loaded class, instance, typed options)`` of the selected plugin ``key``, loaded (in the worker) and
        constructed with the canonical options ``given``, in its block."""
        spec = self._specs.get(key)
        if spec is None:
            raise PluginRunError('changed', key, 'not selected for this job')
        options = typed_options(spec['declaration'], given)
        if options is None:
            raise PluginRunError('invalid_options', key, 'not the canonical options of the declaration')
        if self._payload is not None:
            held = self._worker_load(spec)
        else:
            held = self._held[key]._loaded
        return spec, held, held.call(held.plugin, options, options=True), options

    def noise(self, model: Mapping[str, Any]) -> NoisePlugin:
        """The noise model ``model`` (a request's ``{kind: "plugin", id, options}``) selects, constructed once."""
        key = f'{_NOISE}:{model["id"]}'
        if key in self._used:
            return self._used[key]  # type: ignore[return-value]
        spec = self._specs.get(key)
        if spec is not None and spec['declaration'].get('calibration') not in _CALIBRATIONS:
            raise PluginRunError('changed', key, 'no calibration')
        spec, held, instance, _ = self._construct(key, model.get('options'))
        running = NoisePlugin(self, spec, held, instance)
        self._used[key] = running
        return running

    def metrics(self, selected: Sequence[Mapping[str, Any]], seed: int, layout: Mapping[str, Any]) -> dict:
        """``{id: outputs}`` of the metrics ``selected`` (a request's ``extension_metrics``: ``{id, options}`` each,
        sorted by id), each constructed and computed once, in that order (``MetricPlugin.compute``: ``seed`` is the
        request's, ``layout`` the members of the ``EvaluatedLayout`` but its seed)."""
        out = {}
        for item in selected:
            key = f'{_METRICS}:{item["id"]}'
            if key in self._used:
                raise PluginRunError('changed', key, 'computed twice in one job')
            spec = self._specs.get(key)
            if spec is not None and not isinstance(spec['declaration'].get('outputs'), Mapping):
                raise PluginRunError('changed', key, 'no outputs')
            spec, held, instance, options = self._construct(key, item.get('options'))
            running = MetricPlugin(self, spec, held, instance, options)
            self._used[key] = running
            out[item['id']] = running.compute(seed, layout)
        return out

    def finish(self) -> dict:
        """``provenance.extensions`` of the plugins this job used, in key order, after the checks of the end: each
        ``describe()`` bounded, the modules imported checked and the identity read from the files again (the module's
        docstring). Every selected plugin was used: one that was not has no entry, which no record lacks."""
        unused = sorted(set(self._specs) - set(self._used))
        if unused:
            raise PluginRunError('changed', unused[0], 'selected for this job and not used')
        home = os.path.expanduser('~')
        described = {key: self._used[key]._describe(home) for key in sorted(self._used)}
        out = {}
        for key in sorted(self._used):
            spec, held = self._specs[key], self._used[key]._held
            held.audit()
            if self._payload is not None:
                _resolved(key, spec['distribution'], spec['group'], spec['name'], spec['version'], spec['location'],
                          spec['source'], spec['entry'])
            else:
                self._held[key].files()
            out[key] = {'entry': spec['entry'], 'code_sha256': spec['code_sha256'],
                        'identity_sha256': spec['identity_sha256'], 'declaration': spec['declaration'],
                        'describe': described[key]}
        return out
