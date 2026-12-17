"""The Python interface of EEGLayoutLab (phase 4, slice 15): the use cases of the command line as functions. It
shipped in 0.4.0 and is frozen from 1.0.0: a 1.x release may add to it, and only a major release changes it
(docs/stability.md).

``__all__`` is the public surface:

- ``evaluate_design`` and ``search_layout``: a coordinate evaluation (``design-evaluation/2``) and a layout search, on
  Ernie, on an installed head or jointly on several, as the workers of ``eeglayoutlab evaluate`` and ``search``
  compute them;
- ``read_coordinates``, ``place_on_ernie`` and ``export_coordinates``: the coordinate imports of ``eeglayoutlab
  design``, the placement of head-frame points on Ernie, and the exports of ``eeglayoutlab export``;
- ``summarize_recording`` and ``fit_data_prior``: the covariance summary of a recording and the data prior's fit
  (``eeglayoutlab eeg-summary`` and ``prior``); ``project_fmri_peaks`` and ``project_fmri_volume``: the fMRI prior;
- ``rank_results`` and ``select_channels``: the Pareto report and the channel subsets (``eeglayoutlab pareto`` and
  ``channels``);
- ``MissingDataPackage`` and ``NeedsFEM``: the refusal of a calculation whose data are not installed;
- the refusals the use cases raise, each a ``ValueError`` (plan 0007, S3): ``PluginSelectionError``,
  ``PluginRunError``, ``FormatPluginError``, ``FormatRunError`` (a ``PluginRunError``), ``MappedLayoutRefusal``,
  ``HeadSearchRefusal`` and ``CapacityRefusal``. Each is the class its module defines, imported when it is first asked
  for (the module's ``__getattr__``), so that importing this module imports nothing beyond the standard library;
  their modules and constructors are not public, their names and attributes are.

``__version__`` (not in ``__all__``) is the version ``eeglayoutlab --version`` prints (``data.store.code_version``),
read when it is first asked for.

A study is a loop over ``evaluate_design`` and is left to the caller; signal simulation, the electrode editor and the
head builders stay in the service and on the command line.

How a call computes (the plan's decisions 1 to 4):

- **In the caller's process, and only there.** A call starts no process, forms no key, writes no record and looks
  up no stored result: it returns what the command line's worker computes for the same request on the same
  interpreter, the wire dictionary that the command line's result file holds under ``result``. Each function builds
  the canonical request that the worker reads (keyword arguments, ``None`` for a default), and the use case's own
  validation checks it, so nothing of the service (pydantic, the server) is needed.
- **The root and the data are named, not found.** The root is ``jobs.runtime.repository_root()`` (``root=`` names
  another); the data packages are those of the store (``EEGLAYOUTLAB_DATA_DIR`` or the platform's data directory),
  and the performance caches (the bank's mapped copy) are kept in ``<data dir>/cache``, as for a worker. A root that
  holds another copy of the code (another checkout) is refused: a result records the code of its root, and the code
  that runs here is the package imported.
- **What needs FEM is refused before anything is computed.** New coordinates have fields only through the
  scalp-node table; without it the command line solves FEM in the managed interpreter, and this interface raises
  ``NeedsFEM`` instead. A calculation without the forward bank (the package ``base``), and a conductivity scenario,
  a head or a fit whose package is not installed, raise ``MissingDataPackage``. Both name the package.
- **The process is left as it was found.** A calculation runs inside the thread limit its worker computes with
  (``threadpoolctl.threadpool_limits``, restored after; the limit is the process's while the call runs). Nothing sets
  an environment variable after it returns (threadpoolctl sets ``KMP_DUPLICATE_LIB_OK`` when it is first imported,
  so that two OpenMP runtimes can start; it is set only while a calculation runs, as a worker has it, and removed after),
  a flag of ``sys``, the import path, the working directory, logging or a signal handler, and nothing is written but
  the data directory's caches. Importing this module imports nothing beyond the standard library.
- **One calculation at a time.** The thread limit and that variable belong to the process, so the calculations of
  this module (``evaluate_design``, ``search_layout``, ``summarize_recording``, ``fit_data_prior``) are serialized:
  a call from another thread waits until the running one has returned. The lock is re-entrant, so a progress
  callback may call this module itself; it must not wait for a call in another thread.
- **Progress.** Every function that computes takes ``progress``, a callable ``progress(fraction, message)`` (a float
  from 0 to 1 and the use case's message), called in the caller's thread.

Messages of refusals are the use cases' own, some in Chinese; their wording and language are not part of the
interface, their types and ``reason`` codes are. A boolean is no number: where a function asks for a number, a
``bool`` is refused (plan 0007, S7).
"""
from __future__ import annotations

import contextlib
import importlib
import json
import math
import numbers
import operator
import os
from pathlib import Path
import sys
import threading
import time
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence, Union

if TYPE_CHECKING:  # for type checkers only; at run time ``__getattr__`` imports each when it is asked for
    from .adapters.extensions.formats import FormatRunError as FormatRunError
    from .adapters.extensions.running import PluginRunError as PluginRunError
    from .jobs.extensions import PluginSelectionError as PluginSelectionError
    from .jobs.formats import FormatPluginError as FormatPluginError
    from .jobs.radius_capacity import CapacityRefusal as CapacityRefusal
    from .workflows.design_evaluation import MappedLayoutRefusal as MappedLayoutRefusal
    from .workflows.head_search import HeadSearchRefusal as HeadSearchRefusal

__all__ = [
    'MissingDataPackage', 'NeedsFEM',
    'PluginSelectionError', 'PluginRunError', 'FormatPluginError', 'FormatRunError',
    'MappedLayoutRefusal', 'HeadSearchRefusal', 'CapacityRefusal',
    'evaluate_design', 'search_layout',
    'read_coordinates', 'place_on_ernie', 'export_coordinates',
    'summarize_recording', 'fit_data_prior', 'project_fmri_peaks', 'project_fmri_volume',
    'rank_results', 'select_channels',
]

PathLike = Union[str, 'os.PathLike[str]']
Progress = Optional[Callable[[float, str], Any]]

# The command line's noise presets (``cli.run._NOISE_PRESETS``; a test keeps the two equal).
_NOISE_PRESETS: dict[str, Optional[dict[str, Any]]] = {
    'iid': None,
    'spatial_10': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 10},
    'spatial_20': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20},
    'spatial_40': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 40},
    'brain_background': {'kind': 'brain_background', 'fraction': 0.5},
}
# The catalog order of the preset masks (``schemas.radius_search.MASK_CODES``; a test keeps the two equal): the
# service computes a search with its masks in this order (plan 0005, decision K6).
_MASK_CODES = ('PL', 'PR', 'AL', 'AR', 'FL', 'FM', 'FR', 'OL', 'OR')
# The thread limit of each calculation: the count its worker computes with when the command line starts it. The
# command line sets the thread variables of the worker's process (``run_worker_sync(..., threads=N)``), which its
# numerical libraries read when they are loaded. An evaluation: 1 (``evaluate_one``; the worker sets 1 itself). A
# search: 2 (``search_one``; each of the three radius workers sets 2; tests/service/test_key_matrix.py,
# ``THREAD_SPOTS``). A recording's summary: 1 (started with 1). The data prior's fit: 4 (``execute('prior')`` starts
# the ``eeg_data`` worker with 4; the worker sets the variables to 1 for the fit only after numpy and SciPy are
# loaded, which leaves their thread pools at 4).
_THREADS = {'evaluate': 1, 'search': 2, 'summary': 1, 'prior': 4}
_WORKERS = 'eeglayoutlab.workers'
# The workers' import closures (``eeglayoutlab.workers.closure``; a test keeps the schema equal).
_CLOSURES = Path(__file__).resolve().parent / 'workers' / 'closures.json'
_CLOSURES_SCHEMA = 'eeglayoutlab-worker-closures/2'
_DESIGN_SCHEMA = 'eeg-electrode-design/1'
_DEFAULT_DESIGN_NAME = '导入布局'
# The members of a noise model in the order ``core.metrics.noise_models.normalize`` builds them (the command line's
# presets have it), so that a model given in another order is the same request, byte for byte.
_NOISE_MEMBERS = ('kind', 'rho', 'length_mm', 'fraction')
# Every calculation of this module runs holding this lock (``_prepare``): its thread limit and the environment
# variable it sets are the process's, and two calculations at once would each restore what the other had set (a
# search would lose its limit, and the process would be left with the limit of the one that ended last).
# Re-entrant, so that a progress callback may call this module.
_LOCK = threading.RLock()


class MissingDataPackage(RuntimeError):
    """A calculation needs a data package that is not installed; nothing was computed. ``package`` names it
    (``base``, ``scalp-node-table``, ``scalp-node-table-<scenario>`` or ``head-<id>``); ``packages`` names every
    package it needs that is not installed, ``package`` first (a joint search can lack several heads). A pickle
    keeps the class, ``package``, ``packages`` and the message, so that the refusal crosses to another process
    (``concurrent.futures``)."""

    def __init__(self, package: str, message: str, packages: Optional[Sequence[str]] = None):
        super().__init__(message)
        self.package = package
        self.packages = tuple(packages) if packages else (package,)

    def __reduce__(self) -> tuple:
        return type(self), (self.package, str(self)), self.__dict__


class NeedsFEM(MissingDataPackage):
    """New coordinates whose fields this installation could only compute with FEM: without the scalp-node table the
    command line's ``eeglayoutlab evaluate`` solves FEM in the managed interpreter, which this interface never
    starts. ``package`` is ``scalp-node-table``."""


# The refusals of the use cases, public here (plan 0007, S3): name -> the module that defines the class. No class
# moves, and none is imported before it is asked for (``__getattr__``).
_REFUSALS = {
    'PluginSelectionError': 'jobs.extensions',
    'PluginRunError': 'adapters.extensions.running',
    'FormatPluginError': 'jobs.formats',
    'FormatRunError': 'adapters.extensions.formats',
    'MappedLayoutRefusal': 'workflows.design_evaluation',
    'HeadSearchRefusal': 'workflows.head_search',
    'CapacityRefusal': 'jobs.radius_capacity',
}


def __getattr__(name: str) -> Any:
    """The names this module gives on demand: a refusal class of ``_REFUSALS``, imported as a calculation imports
    its modules (``_quietly``), and ``__version__``. Each is kept once resolved."""
    if name in _REFUSALS:
        value = getattr(_quietly(f'{__package__}.{_REFUSALS[name]}'), name)
    elif name == '__version__':
        from .data.store import code_version

        value = code_version()
    else:
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_REFUSALS, '__version__'})


# --- What every call shares ----------------------------------------------------------------------------------------

def _root(root: Optional[PathLike]) -> str:
    """The scientific root: ``root`` (made absolute) or ``jobs.runtime.repository_root()``'s default, which an empty
    ``root`` is too (as an empty ``--root`` is, never the working directory). A root that is not a directory is
    refused as a missing one is (``ValueError``), and so is one whose code tree (``adapters.resources.code_tree``: its
    ``src`` when it holds the package) is not the tree of the package imported: the calculation runs the code
    imported, and a result's ``provenance.code_sha256`` would be the digest of the root's."""
    from .adapters import resources
    from .jobs import nodepath, runtime

    given = os.fspath(root) if root is not None else ''
    resolved = runtime.repository_root(nodepath.resolve(given) if given else None)
    if not os.path.isdir(resolved):
        raise ValueError('The scientific repository root is not a directory.')
    tree, imported = os.path.realpath(resources.code_tree(resolved)), os.path.realpath(resources.code_tree(None))
    if tree != imported:
        raise ValueError(f'The root {resolved} holds another copy of eeglayoutlab ({tree}); this interface runs the '
                         f'one imported, from {imported}, and a result names the code of its root. Name a root that '
                         f'holds no code, or the checkout of the package imported.')
    return resolved


def _refuse_missing_base(files: Any) -> None:
    """Raises ``MissingDataPackage('base')`` when the forward bank (its pointer, the marker of the package ``base``)
    is not there, before anything is loaded: every evaluation, search and fit reads it."""
    from .jobs import data_packages

    if not (files / data_packages.marker(data_packages.BASE)).is_file():
        raise MissingDataPackage(data_packages.BASE, 'The forward bank, in the data package base, is not installed '
                                                     'for this root; nothing was computed. '
                                                     + _install(data_packages.BASE))


def _data_files(root: str) -> Any:
    """The data files a worker of ``root`` is given (``jobs.launch.environment``): the packages of the store that the
    root does not hold, the records' directory and the caches' directory of the data directory. The caches are never
    put under the root, not even under the frozen Node host's layout, which kept them there."""
    from .adapters.data_files import DataFiles
    from .jobs import data_packages, launch, nodepath

    directories = launch.data_directories(root)
    results = directories.get(data_packages.RESULTS_ENVIRONMENT)
    cache = directories.get(data_packages.CACHE_ENVIRONMENT)
    if not results or not cache:
        from .data.store import data_dir

        base = nodepath.resolve(str(data_dir()))
        results, cache = nodepath.join(base, 'results'), nodepath.join(base, 'cache')
    return DataFiles(root, data_packages.locations(root).worker_packages(), results, cache)


def _restore_environment(before: Mapping[str, str]) -> None:
    for name in [name for name in os.environ if name not in before]:
        del os.environ[name]
    for name, value in before.items():
        if os.environ.get(name) != value:
            os.environ[name] = value


_PREPARED: set[str] = set()


_IMPORTED_ENVIRONMENT: dict[str, str] = {}


def _closure(worker: str) -> list[str]:
    """The modules of ``worker``'s import closure, as ``workers/closures.json`` records them. The file is read, not
    ``eeglayoutlab.workers.closure`` imported: importing the package ``eeglayoutlab.workers`` checks that a worker
    process imported the code tree its service named (``EEGLAYOUTLAB_CODE_TREE``), and raises ``SystemExit`` in a
    process whose environment names another."""
    manifest = json.loads(_CLOSURES.read_text(encoding='utf-8'))
    workers = manifest.get('workers') if isinstance(manifest, dict) else None
    listed = workers.get(worker) if isinstance(workers, dict) and manifest.get('schema') == _CLOSURES_SCHEMA else None
    if not isinstance(listed, list) or not listed or not all(isinstance(name, str) for name in listed):
        raise ValueError(f'{_CLOSURES} does not record the closure of the worker {worker}')
    return listed


def _quietly(name: str) -> Any:
    """The module ``name``, imported as ``_prepare`` imports a closure: holding ``_LOCK``, with what the import sets
    in the environment (threadpoolctl's ``KMP_DUPLICATE_LIB_OK``) kept aside for the calculations and undone, so that
    the caller's environment is as it was."""
    with _LOCK:
        before = dict(os.environ)
        try:
            return importlib.import_module(name)
        finally:
            _IMPORTED_ENVIRONMENT.update((key, value) for key, value in os.environ.items() if before.get(key) != value)
            _restore_environment(before)


def _prepare(worker: str, threads: int) -> Callable[[], Any]:
    """A context in which a calculation of ``worker``'s runs with ``threads`` threads (``_THREADS``), after the
    modules of the worker's import closure (``_closure``, the worker modules themselves left out) are imported: the
    thread limit applies to the native libraries loaded when it is set, so every library the calculation can load is
    loaded first, as the worker loads it before it computes. In the context the limit is ``threads``, and what the
    imports set in the environment (threadpoolctl's ``KMP_DUPLICATE_LIB_OK``, read when an OpenMP runtime starts) is
    set as a worker has it; both are undone when the context ends. Outside it the environment is the caller's.

    The imports and the whole context hold ``_LOCK``: calculations are serialized, one at a time in the process, so
    that each sets and restores the limit and the environment alone. A call from another thread waits; a call from a
    progress callback (the same thread) goes on."""
    with _LOCK:
        before = dict(os.environ)
        try:
            if worker not in _PREPARED:
                for name in _closure(worker):
                    if name != _WORKERS and not name.startswith(_WORKERS + '.'):
                        importlib.import_module(name)
                _PREPARED.add(worker)
            from threadpoolctl import threadpool_limits
            _IMPORTED_ENVIRONMENT.update((name, value) for name, value in os.environ.items()
                                         if before.get(name) != value)
        finally:
            _restore_environment(before)

    @contextlib.contextmanager
    def computing() -> Iterator[None]:
        with _LOCK:
            outside = dict(os.environ)
            try:
                for name, value in _IMPORTED_ENVIRONMENT.items():
                    os.environ.setdefault(name, value)
                with threadpool_limits(limits=threads):
                    yield
            finally:
                _restore_environment(outside)

    return computing


def _reporter(progress: Progress) -> Callable[[Any, Any], None]:
    if progress is None:
        return lambda fraction, message: None
    if not callable(progress):
        raise TypeError('progress must be a callable progress(fraction, message)')
    return lambda fraction, message: progress(float(fraction), str(message))


def _stages(report: Callable[[Any, Any], None]) -> Callable[..., None]:
    """The searches' ``progress(stage=, message=, progress=)`` as ``progress(fraction, message)``."""
    return lambda **values: report(values.get('progress', 0.0), values.get('message', ''))


def _as_written(value: Any) -> Any:
    """``value`` as the command line writes it (``jsjson.stringify``, into a file or a worker's input) and a JSON
    reader reads it back: what a worker reads as its request, and what a result file holds."""
    from .schemas import jsjson

    return json.loads(jsjson.stringify(value))


def _plugin_options_aside(request: dict) -> tuple[dict, dict[Any, dict]]:
    """``request`` with the options of each plugin it selects (its noise plugin's, key ``None``, and each metric's,
    key its index) as ``{}`` where they are an object, and those options as they were given. A plugin's option values
    are made canonical by its declaration alone (``options.canonical_options``, when the plugin is selected), from the
    values given: never written as JSON first, which rounds an ``int`` that no double holds (``2**53 + 1``), writes
    one too large for a double and NaN as ``null``, and would leave a value of another type to the shape of the
    request (the adversarial round of plan 0006, T9 and D1). So the Python interface refuses what that check refuses,
    with its reason. Options that are not an object are left to the shape of the request."""
    given: dict[Any, dict] = {}
    noise = request.get('noise_model')
    if isinstance(noise, dict) and noise.get('kind') == 'plugin' and isinstance(noise.get('options'), dict):
        given[None] = noise['options']
        request = {**request, 'noise_model': {**noise, 'options': {}}}
    metrics = request.get('extension_metrics')
    if isinstance(metrics, list):
        listed = []
        for index, item in enumerate(metrics):
            if isinstance(item, dict) and isinstance(item.get('options'), dict):
                given[index] = item['options']
                item = {**item, 'options': {}}
            listed.append(item)
        request = {**request, 'extension_metrics': listed}
    return request, given


def _plugin_options_back(request: dict, given: dict[Any, dict]) -> dict:
    """``request`` (``_plugin_options_aside``'s, as written) with the options set aside put back in their places."""
    if None in given:
        request['noise_model'] = {**request['noise_model'], 'options': given[None]}
    for index, options in given.items():
        if index is not None:
            request['extension_metrics'][index] = {**request['extension_metrics'][index], 'options': options}
    return request


def _result(value: Any) -> Any:
    """A worker's result as the command line's result file holds it. A value the worker's line cannot carry (NaN or
    an infinity: every worker writes ``json.dumps(..., allow_nan=False)``) is refused as the worker refuses it."""
    json.dumps(value, allow_nan=False)
    return _as_written(value)


def _read_json(path: PathLike) -> Any:
    """A JSON file as the command line reads it (``cli.science.read_json``)."""
    from .schemas import jsjson

    return jsjson.parse(Path(path).read_text(encoding='utf-8'))


def _is_path(value: Any) -> bool:
    return isinstance(value, (str, os.PathLike))


def _boolean(value: Any) -> bool:
    """A ``bool``, or NumPy's: a ``numpy.bool_`` or an array of no dimension that holds one (told by its type's
    module, its ``dtype`` and its ``shape``, so that numpy is not imported)."""
    kind = type(value)
    if kind is bool:
        return True
    if not kind.__module__.startswith('numpy'):
        return False
    return getattr(getattr(value, 'dtype', None), 'kind', None) == 'b' and getattr(value, 'shape', None) == ()


def _no_boolean(name: str, value: Any, error: type[Exception] = ValueError) -> Any:
    """``value``, or ``error`` when it is a boolean given where a number is asked for (plan 0007, S7: Python takes
    ``True`` and ``False`` for 1 and 0). ``error`` is the type the function gives a value of the wrong type there."""
    if _boolean(value):
        raise error(f'{name} takes numbers, not booleans ({value!r})')
    return value


def _shown_numbers(values: Sequence[float]) -> str:
    """``values`` as a refusal names them: one number alone, several as a list."""
    return repr(values[0]) if len(values) == 1 else repr(list(values))


def _no_booleans(name: str, value: Any, error: type[Exception] = ValueError) -> None:
    """``_no_boolean`` for ``value`` and, when it is a list or a tuple, for each of its items, at any depth."""
    _no_boolean(name, value, error)
    if isinstance(value, (list, tuple)):
        for item in value:
            _no_booleans(name, item, error)


_TEXT = (str, bytes, bytearray)


def _no_text(name: str, value: Any) -> None:
    """``ValueError`` when ``value``, or an item of it at any depth (a list or a tuple), is text: a coordinate written
    as text is no number, as the command line reads a design, though ``float`` and numpy read ``' 12 '`` and
    ``'１２'``."""
    if isinstance(value, _TEXT):
        raise ValueError(f'{name} takes numbers, not text ({value!r})')
    if isinstance(value, (list, tuple)):
        for item in value:
            _no_text(name, item)


def _double(name: str, value: Any) -> float:
    """``float(value)``; a number no double holds (an integer past 1.8e308, which ``float`` refuses with
    ``OverflowError``) is a ``ValueError`` naming ``name``."""
    try:
        return float(value)
    except OverflowError:
        raise ValueError(f'{name} holds a number too large for a double') from None


def _held(name: str, value: Any) -> Any:
    """``value``, or ``_double``'s ``ValueError`` when it is an integer or a fraction that no double holds."""
    if isinstance(value, numbers.Rational) and not _boolean(value):
        _double(name, value)
    return value


def _coordinate(name: str, value: Any) -> float:
    """A coordinate given as an argument (``xyz_mm``, ``place_on_ernie``'s points), as a float: a boolean is a
    ``TypeError`` (S7); text (``_no_text``) and a number no double holds (``_double``) are a ``ValueError``."""
    _no_boolean(name, value, TypeError)
    _no_text(name, value)
    return _double(name, value)


def _landmark(mark: str, value: Any, scale: float) -> list[float]:
    """The landmark ``mark`` in millimetres: exactly three finite numbers in the unit of ``scale``, else a
    ``ValueError`` naming it; a boolean among them is a ``TypeError``, as among the points (S7)."""
    refused = ValueError(f'landmarks: {mark} must be three finite numbers')
    if isinstance(value, (*_TEXT, Mapping)) or not isinstance(value, Iterable):
        raise refused
    try:
        items = list(value)  # a 0-d array is iterable by its class, not by its shape
    except TypeError:
        raise refused from None
    for item in items:
        _no_boolean('landmarks', item, TypeError)
    if len(items) != 3 or any(isinstance(item, _TEXT) or getattr(item, 'ndim', 0) for item in items):
        raise refused
    try:
        point = [float(item) * scale for item in items]
    except (TypeError, ValueError, OverflowError):
        raise refused from None
    if not all(math.isfinite(number) for number in point):
        raise refused
    return point


def _install(package: str) -> str:
    return f'Install it with: eeglayoutlab data install {package}'


def _refuse_missing_heads(root: str, heads: Sequence[Any], fewer: bool = False,
                          available: Optional[Callable[[str], bool]] = None) -> None:
    """``MissingDataPackage`` naming every head package a joint search on ``heads`` lacks
    (``jobs.missing_data.head_shortfall``: the requested heads that are not installed, or what to add while fewer
    than two heads are installed), its ``package`` the first; with ``fewer`` (the request names fewer than two
    distinct heads) only while fewer than two heads are installed."""
    from .jobs.missing_data import head_shortfall

    shortfall = head_shortfall(root, list(heads), available=available)
    if shortfall is None or not shortfall.packages or (fewer and len(shortfall.installed) >= 2):
        return
    raise MissingDataPackage(shortfall.packages[0], shortfall.english, shortfall.packages)


# --- Requests ------------------------------------------------------------------------------------------------------

def _noise_model(value: Any) -> Optional[dict[str, Any]]:
    """A preset name (``iid``, ``spatial_10``, ``spatial_20``, ``spatial_40``, ``brain_background``) or a model
    mapping, ``None`` for independent noise; the use case's validation checks what is left."""
    if value is None:
        return None
    if isinstance(value, str):
        if value not in _NOISE_PRESETS:
            raise ValueError(f"unknown noise model {value}; one of {', '.join(_NOISE_PRESETS)}")
        preset = _NOISE_PRESETS[value]
        return None if preset is None else dict(preset)
    if not isinstance(value, Mapping):
        return value
    model = dict(value)
    if model == {'kind': 'iid'}:
        return None
    if model.get('kind') == 'plugin':  # plan 0006, slice 7: its options are made canonical when it is loaded
        options = model.get('options', {})
        return {'kind': 'plugin', 'id': model.get('id'),
                'options': dict(options) if isinstance(options, Mapping) else options,
                **{name: item for name, item in model.items() if name not in ('kind', 'id', 'options')}}
    # The canonical order, then any other member (which the validation refuses).
    return {**{name: model[name] for name in _NOISE_MEMBERS if name in model},
            **{name: item for name, item in model.items() if name not in _NOISE_MEMBERS}}


def _extension_metrics(value: Any) -> Optional[list[Any]]:
    """The metric plugins of ``evaluate_design`` (plan 0006, slice 8): ``None`` or an empty sequence for none, else
    ``[{"id": <name>, "options": {...}}, ...]`` sorted by id (``options`` may be omitted for the defaults; they are
    made canonical when the plugin is loaded), as the command line sorts its ``--metric``. A metric selected twice is
    refused here (``ValueError``); the use case's validation checks what is left (any other member, more than
    ``PLUGIN_METRICS_LIMIT``)."""
    if value is None:
        return None
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Sequence):
        return value
    listed = []
    for item in value:
        if not isinstance(item, Mapping):
            listed.append(item)
            continue
        options = item.get('options', {})
        listed.append({'id': item.get('id'), 'options': dict(options) if isinstance(options, Mapping) else options,
                       **{name: member for name, member in item.items() if name not in ('id', 'options')}})
    if not listed:
        return None
    if all(isinstance(item, dict) and isinstance(item.get('id'), str) for item in listed):
        listed.sort(key=lambda item: item['id'])
        twice = next((first['id'] for first, second in zip(listed, listed[1:]) if first['id'] == second['id']), None)
        if twice is not None:
            raise ValueError(f'extension_metrics selects the metric {twice} twice')
    return listed


def _data_prior(value: Any) -> Optional[dict[str, Any]]:
    """An ``eeg-data-prior/1`` document (or the path of one), as ``--data-prior`` reads it, or a prior
    ``{region_gain, rho, length_mm}`` (``fit_data_prior``'s ``request``, ``project_fmri_*``'s ``prior``)."""
    if value is None:
        return None
    from .adapters.formats.data_prior_file import DATA_PRIOR_SCHEMA, data_prior_from_file, normalize_data_prior

    if _is_path(value):
        value = _read_json(value)
    if isinstance(value, Mapping) and value.get('schema') == DATA_PRIOR_SCHEMA:
        return data_prior_from_file(value)
    return normalize_data_prior(value)


def _design_request(design: Any = None, *, xyz_mm: Any = None, region_indices: Any = None, name: Any = None,
                    action: str = 'evaluate', radius_mm: Any = 6, seed: Any = 42, noise_model: Any = None,
                    data_prior: Any = None, conductivity_scenario: Optional[str] = None,
                    head_id: Optional[str] = None, robustness: Any = None, min_spacing_mm: Any = None,
                    extension_metrics: Any = None) -> dict:
    """The request ``eeglayoutlab evaluate`` sends its worker (``normalize_design_request`` of the command line's
    request), as the worker reads it. A boolean given for a number is refused (S7; NumPy's too, which the JSON writer
    would not take), and so is a coordinate given as text, in a design's mapping or file as the command line refuses
    them (``ValueError``)."""
    from .schemas import jsjson

    if _is_path(design):
        design = _read_json(design)
    if design is not None:
        if not isinstance(design, Mapping):
            raise TypeError('design must be an eeg-electrode-design/1 mapping or the path of its file')
        if xyz_mm is not None or region_indices is not None:
            raise TypeError('give either design or xyz_mm and region_indices')
        # Only the scientific members: names and source metadata annotate a run, never its request.
        points, labels, design_name = design.get('xyz_mm'), design.get('region_indices'), design.get('name')
        _no_booleans('xyz_mm', points)
        _no_booleans('region_indices', labels)
        _no_text('xyz_mm', points)
        scientific = {'schema': design.get('schema'), 'coordinate_system': design.get('coordinate_system'),
                      'unit': design.get('unit')}
    else:
        if xyz_mm is None:
            raise TypeError('evaluate_design needs a design or xyz_mm')
        points = [[_coordinate('xyz_mm', value) for value in point] for point in xyz_mm]
        labels = ([0] * len(points) if region_indices is None
                  else [operator.index(_no_boolean('region_indices', value, TypeError)) for value in region_indices])
        design_name = None
        scientific = {'schema': _DESIGN_SCHEMA, 'coordinate_system': 'ernie_native_mm', 'unit': 'mm'}
    for option, value in (('radius_mm', radius_mm), ('seed', seed), ('min_spacing_mm', min_spacing_mm)):
        _no_boolean(option, value)
    if name is not None:
        design_name = name
    # A name keeps its first 100 UTF-16 units; any other value is the default name.
    design_name = jsjson.slice_utf16(design_name, 100) if isinstance(design_name, str) else _DEFAULT_DESIGN_NAME
    if robustness is True:  # the protocol of the layout's size (plan 0005, decision K5)
        robustness = 'standard/1' if hasattr(points, '__len__') and len(points) == 64 else 'standard/2'
    request: dict[str, Any] = {
        'action': action,
        'design': {**scientific, 'name': design_name, 'xyz_mm': points, 'region_indices': labels},
        'radius_mm': radius_mm,
        'seed': seed,
    }
    noise = _noise_model(noise_model)
    if noise is not None:
        request['noise_model'] = noise
    if conductivity_scenario is not None:
        request['conductivity_scenario'] = conductivity_scenario
    if head_id is not None:
        request['head_id'] = head_id
    if robustness not in (None, False):
        request['robustness'] = robustness
    prior = _data_prior(data_prior)
    if prior is not None:
        request['data_prior'] = prior
    if min_spacing_mm is not None and min_spacing_mm != 4:
        request['min_spacing_mm'] = min_spacing_mm
    metrics = _extension_metrics(extension_metrics)
    if metrics is not None:  # the last member (plan 0006, slice 8)
        request['extension_metrics'] = metrics
    # A plugin's options stay as given, for its declaration to make canonical (``_plugin_options_aside``).
    written, given = _plugin_options_aside(request)
    return _plugin_options_back(_as_written(written), given)


def _search_request(*, region_count: Any, radius_mm: Any, mode: Any, mask_codes: Any = None,
                    electrode_count: Any = None, allocation_mode: Any = None, objective_mode: Any = None,
                    noise_model: Any = None, data_prior: Any = None, min_spacing_mm: Any = None,
                    seed_index: Any = None, head_id: Any = None, design_head_ids: Any = None) -> dict:
    """The request ``eeglayoutlab search`` computes (``submitted_request``: the canonical form, preset masks in
    catalog order), as the worker reads it. ``seed_index`` ``False`` would be the default seed 0, so a boolean is
    refused here, in the numbers beside it too (NumPy's, which the JSON writer would not take); the search's
    validation refuses one in every other member."""
    for option, value in (('region_count', region_count), ('radius_mm', radius_mm),
                          ('electrode_count', electrode_count), ('min_spacing_mm', min_spacing_mm),
                          ('seed_index', seed_index)):
        _no_boolean(option, value)
    request: dict[str, Any] = {'region_count': region_count, 'radius_mm': radius_mm, 'mode': mode}
    codes = None if mask_codes is None else list(mask_codes)
    if codes is not None and (mode == 'preset' or codes):  # a free mode's empty list is no member
        if all(isinstance(code, str) and code in _MASK_CODES for code in codes):
            codes.sort(key=_MASK_CODES.index)
        request['mask_codes'] = codes
    noise = _noise_model(noise_model)
    if noise is not None:
        request['noise_model'] = noise
    prior = _data_prior(data_prior)
    if prior is not None:
        request['data_prior'] = prior
    if allocation_mode not in (None, 'balanced'):
        request['allocation_mode'] = allocation_mode
    if objective_mode not in (None, 'min'):
        request['objective_mode'] = objective_mode
    if electrode_count is not None and electrode_count != 64:
        request['electrode_count'] = electrode_count
    if min_spacing_mm is not None and min_spacing_mm != 4:
        request['min_spacing_mm'] = min_spacing_mm
    if seed_index is not None and seed_index != 0:
        request['seed_index'] = seed_index
    if head_id is not None:
        request['head_id'] = head_id
    if design_head_ids is not None:
        heads = list(design_head_ids)
        request['design_head_ids'] = sorted(heads) if all(isinstance(head, str) for head in heads) else heads
    return _as_written(request)


# --- Design evaluation and layout search ---------------------------------------------------------------------------

def _refuse_missing_fields(files: Any, request: dict) -> None:
    """Raises ``MissingDataPackage`` or ``NeedsFEM`` when the evaluation of the validated ``request`` would need a
    package that is not installed, deciding as ``design_evaluation.evaluate`` chooses its fields: a scenario needs its
    table and the nominal one, a head its package; bank candidates and the standard64 reference need no new field,
    and other coordinates need the scalp-node table, without which ``evaluate`` would solve FEM. A displacement of
    coordinates that are not bank candidates is left to ``evaluate``, which refuses it before computing."""
    from .forward import scalp_node_table

    scenario, head = request.get('conductivity_scenario'), request.get('head_id')
    if scenario is not None:
        for package, present in ((f'scalp-node-table-{scenario}', scalp_node_table.available(files, scenario)),
                                 ('scalp-node-table', scalp_node_table.available(files))):
            if not present:
                raise MissingDataPackage(package, f'The conductivity scenario {scenario} needs the data package '
                                                  f'{package}, which is not installed; nothing was computed. '
                                                  + _install(package))
        return
    if head is not None:
        if not scalp_node_table.available(files, head=head):
            package = f'head-{head}'
            raise MissingDataPackage(package, f'Head {head} needs the data package {package}, which is not '
                                              f'installed; nothing was computed. ' + _install(package))
        return
    if request['action'] != 'evaluate' or scalp_node_table.available(files):
        return
    import numpy as np
    from scipy.spatial.distance import cdist
    from .forward.bank import load_bank

    data, _, _ = load_bank(files, candidate_fields=False)
    xyz = np.asarray(request['design']['xyz_mm'])
    k = len(xyz)
    distances = cdist(xyz, data['candidate_xyz_mm'])
    ids = distances.argmin(axis=1)
    in_bank = bool(np.all(distances[np.arange(k), ids] <= 1e-7) and len(np.unique(ids)) == k)
    exact_reference = bool(k == 64 and np.allclose(xyz, data['reference_xyz_mm'], atol=1e-7, rtol=0))
    if not (in_bank or exact_reference):
        raise NeedsFEM('scalp-node-table',
                       'New coordinates (not candidates of the forward bank) need the data package '
                       'scalp-node-table, which is not installed; without it their fields need FEM, which this '
                       'interface does not run. Nothing was computed. Install the package (eeglayoutlab data '
                       'install scalp-node-table), or run eeglayoutlab evaluate, which computes them with FEM in '
                       'the managed interpreter.')


def evaluate_design(design: Any = None, *, xyz_mm: Optional[Sequence[Sequence[float]]] = None,
                    region_indices: Optional[Sequence[int]] = None, name: Optional[str] = None,
                    action: str = 'evaluate', radius_mm: int = 6, seed: int = 42, noise_model: Any = None,
                    data_prior: Any = None, conductivity_scenario: Optional[str] = None,
                    head_id: Optional[str] = None, robustness: Union[None, bool, str] = None,
                    min_spacing_mm: Optional[float] = None,
                    extension_metrics: Optional[Sequence[Mapping[str, Any]]] = None,
                    root: Optional[PathLike] = None, progress: Progress = None) -> dict[str, Any]:
    """Evaluates fixed coordinates, as ``eeglayoutlab evaluate`` does: the result (``design-evaluation/2``) of the
    worker for the same request.

    The layout is ``design``, an ``eeg-electrode-design/1`` mapping (``read_coordinates``' result) or the path of its
    file, or else ``xyz_mm``: 8 to 64 points in Ernie native millimetres, with ``region_indices`` (zero-based, 1, 2,
    3, 4 or 6 regions; ``None``: one region) and ``name`` (``None``: the design's name, else ``导入布局``; the first
    100 UTF-16 units are kept). Electrode names and source metadata of a design are not part of the request.

    - ``action``: ``'evaluate'`` (default) or ``'perturb'``, displacements within the bank of radius ``radius_mm``
      (3, 6 or 10; default 6) with ``seed`` (0 to 9999; default 42).
    - ``noise_model``: ``None`` or ``'iid'`` (independent noise), ``'spatial_10'``, ``'spatial_20'``,
      ``'spatial_40'``, ``'brain_background'``, or a model mapping in canonical form; or a noise-model plugin,
      ``{'kind': 'plugin', 'id': <name>, 'options': {...}}`` (plan 0006, slice 7; ``options`` may be omitted for the
      defaults), for ``action='evaluate'`` on Ernie alone. The plugin must be installed in this interpreter and
      enabled for it (``eeglayoutlab plugins enable``); it is loaded in this process, read and hashed before its first
      import, each module of its own checked against its digest as it is imported, and kept for the process: every
      result names the identity loaded. At the start of each later call its files are hashed again and its
      declaration read again, and its files again after the call's last use of the plugin; a module of its own
      imported or reloaded outside its calls (``importlib.reload``, an import of it in between) is not the code
      hashed. Any of these that differs fails the call with ``PluginRunError`` ``changed``, and so does every later
      call while it lasts: an edit that persists is never computed in this process (a new process loads the code as
      it is then). What stays outside: what the caller writes into the plugin's modules or objects in this process,
      and a resource or extension module edited and restored between two hashings. A plugin's code runs in one
      thread at a time, and the state of ``random``, numpy's global stream, ``np.seterr`` and the warnings filters is
      restored after it: another thread of the caller's that draws from those streams while a plugin runs may be
      rewound. Its options are made canonical by its declaration (every declared option, defaults filled in), from the
      values as given: an ``int`` that no double holds is refused (``unsafe_integer``), never rounded, one too large
      for a double or NaN is ``not_finite``, and a ``None``, list or mapping as a value is an invalid option. The
      result is then ``design-evaluation/3`` with ``provenance.extensions`` (contracts/api-formats.md, "Plugin
      records").
    - ``extension_metrics``: metric plugins (plan 0006, slice 8), ``[{'id': <name>, 'options': {...}}, ...]``
      (``options`` may be omitted for the defaults; ``None`` or ``[]``: none), at most 8, each once, in any order
      (the request holds them sorted by id), for ``action='evaluate'`` on Ernie alone. Each is installed, enabled,
      loaded and checked as a noise-model plugin is, constructed once and its ``compute`` called once with the
      evaluated layout, after the nominal scores, which it does not change; the result is ``design-evaluation/3``
      with each metric's declared outputs in ``extension_metrics`` (finite numbers or ``None``). Metrics take no part
      in ranking (``rank_results``).
    - ``data_prior``: ``None``, an ``eeg-data-prior/1`` document or its path, or a prior
      ``{region_gain, rho, length_mm}``; it replaces the noise model and applies to Ernie only.
    - ``conductivity_scenario`` (e.g. ``'skull_x2'``) or ``head_id`` (an installed head): an evaluation under another
      conductivity, or on another head; not together.
    - ``robustness``: ``None`` (none), ``True`` (``standard/1`` for 64 electrodes, ``standard/2`` below), or the
      protocol's name.
    - ``min_spacing_mm``: the layout's minimum spacing, 0.01 to 12 mm in hundredths (``None``: 4 mm).
    - ``root``: the scientific root (``None``: ``jobs.runtime.repository_root()``); ``progress``: see the module.

    Refuses, before anything is computed: a root that holds another copy of the code, and a request the use case's
    validation refuses (``ValueError``, its message); a root without the forward bank (``MissingDataPackage``,
    ``base``); coordinates that are not bank candidates (nor the standard64 reference) when the scalp-node table is
    not installed (``NeedsFEM``: ``eeglayoutlab evaluate`` computes them with FEM); a scenario or head whose package
    is not installed (``MissingDataPackage``). A layout another head cannot carry raises ``MappedLayoutRefusal`` (a
    ``ValueError`` with ``geometry``). A noise-model or metric plugin that is not installed, not enabled, duplicated,
    refused, outside its declared bounds or given invalid options is refused before anything is computed
    (``PluginSelectionError``, a ``ValueError`` with ``reason``), and so is a request outside the bounds of every
    plugin, before any is looked up, as the command line refuses it (``bounds``, its ``detail`` ``action``,
    ``conductivity_scenario``, ``head_id``, ``robustness``, ``data_prior`` or, for more than 8 metrics,
    ``extension_metrics``); one that fails while it computes raises ``PluginRunError`` (a ``ValueError`` with
    ``reason``; a metric's outputs that are not its declared ones, finite or ``None``, ``invalid_outputs``). A boolean
    in ``xyz_mm`` or ``region_indices`` is a ``TypeError``, in a ``design``'s (a mapping or a file) a ``ValueError``;
    a coordinate given as text is a ``ValueError`` in either, and so is a ``head_id`` that is no head's id (blank
    included)."""
    root = _root(root)
    report = _reporter(progress)
    computing = _prepare('design_evaluation', _THREADS['evaluate'])
    from .workflows import design_evaluation

    request = _design_request(design, xyz_mm=xyz_mm, region_indices=region_indices, name=name, action=action,
                              radius_mm=radius_mm, seed=seed, noise_model=noise_model, data_prior=data_prior,
                              conductivity_scenario=conductivity_scenario, head_id=head_id, robustness=robustness,
                              min_spacing_mm=min_spacing_mm, extension_metrics=extension_metrics)
    plugins = None
    if design_evaluation.is_plugin(request.get('noise_model')) or 'extension_metrics' in request:
        # The shape and the bounds of a plugin request first; its options are the selection's to check, with the
        # reason ``options`` (``_plugin_options_aside``).
        shaped = _plugin_options_aside(request)[0]
        _refuse_outside_plugin_bounds(shaped)
        design_evaluation.validate_request(shaped)
        request, plugins = _plugin_selection(request)
    _check_head_id('head_id', request.get('head_id'))
    design_evaluation.validate_request(request)
    files = _data_files(root)
    _refuse_missing_base(files)
    with computing():
        _refuse_missing_fields(files, request)
        result = design_evaluation.evaluate(request, files, progress=report, worker=design_evaluation.WORKER,
                                            plugins=plugins)
    return _result(result)


_PLUGIN_ROLE = 'api'
# The role the command line names in its refusal of a request outside the bounds of every plugin (``cli.run``,
# ``_normalized``): that refusal is the same here, attributes and message.
_BOUNDS_ROLE = 'evaluation'


def _refuse_outside_plugin_bounds(request: dict) -> None:
    """Raises ``PluginSelectionError`` ``bounds`` when ``request`` (``_plugin_options_aside``'s) selects plugins
    outside the bounds of every plugin, as the command line refuses it (``cli.run._normalized``), before any plugin is
    looked up: another action, a conductivity scenario, another head, robustness or a data prior (the detail is
    ``action`` or the first of these members in ``PLUGIN_EXCLUDED``'s order), or more than ``PLUGIN_METRICS_LIMIT``
    metrics (``extension_metrics``), naming the first plugin the request selects in key order. The shape of each
    plugin's selection is checked first (``ValueError``), as the command line checks it; the number of metrics is not
    part of that shape here."""
    from .workflows import design_evaluation

    model, metrics = request.get('noise_model'), request.get('extension_metrics')
    keys = []
    if design_evaluation.is_plugin(model):
        design_evaluation.plugin_noise(model)
        keys.append(f"noise_models:{model['id']}")
    if isinstance(metrics, list) and metrics:
        for item in metrics:
            design_evaluation.plugin_metrics({'extension_metrics': [item]})
        keys += [f"metrics:{item['id']}" for item in metrics]
    if not keys:
        return
    if request.get('action') != 'evaluate':
        detail = 'action'
    else:
        detail = next((name for name in design_evaluation.PLUGIN_EXCLUDED if name in request), None)
        if detail is None and isinstance(metrics, list) and len(metrics) > design_evaluation.PLUGIN_METRICS_LIMIT:
            detail = 'extension_metrics'
    if detail is not None:
        from .jobs.extensions import PluginSelectionError

        raise PluginSelectionError('bounds', sorted(keys)[0], _BOUNDS_ROLE, detail)


def _check_head_id(name: str, head: Any) -> None:
    """A head's id as the use case checks it (``forward.head_package.check_head_id``: a short lower-case identifier),
    refused here with a ``ValueError`` before the head is looked up: the class the use case raises is not public. An
    empty or blank id names no head, never Ernie."""
    if head is None:
        return
    from .forward.head_package import HeadPackageError, check_head_id

    try:
        check_head_id(head)
    except HeadPackageError:
        raise ValueError(f'{name} names a head by its id, a short lowercase identifier, not {head!r}') from None


def _plugin_selection(request: dict) -> tuple[dict, Any]:
    """The request with its plugins' canonical options (its noise plugin's and its metrics', plan 0006 slices 7 and
    8), and the plugins that compute them (``adapters.extensions.running.Plugins``). They are selected as the service
    selects them, by the same code and in its order (the noise plugin, then each metric by id; the first that cannot
    be used is the refusal): the entries this interpreter lists (``running.installed_listing``, the probe's listing)
    with their status from the enablement of this environment (``jobs.extensions.in_process_entry``), loaded in this
    process (``running.in_process``: once, with the worker's checks, and checked again at each call), a refusal read
    as the service reads a catalog's (``jobs.extensions.refuse_unready``), and the declaration, bounds and options
    checked (``jobs.extensions.checked_selection``)."""
    from .adapters.extensions import running
    from .jobs import extensions
    from .schemas import jsjson
    from .workflows import design_evaluation

    model = request.get('noise_model')
    plugin_noise = design_evaluation.is_plugin(model)
    wanted = [('noise_models', model['id'], model['options'])] if plugin_noise else []
    wanted += [('metrics', item['id'], item['options']) for item in request.get('extension_metrics', ())]
    listing = running.installed_listing()
    specs, held, canonical = [], {}, {}
    for group, name, given in wanted:
        key = f'{group}:{name}'
        item = extensions.in_process_entry(listing, group, name, _PLUGIN_ROLE)
        try:
            loaded = running.in_process(group, name, item['distribution'], item['version'], item['location'],
                                        item['source'])
        except running.LoadRefusal as refusal:
            extensions.refuse_unready({'status': refusal.status, 'reason': refusal.reason}, key, _PLUGIN_ROLE)
            raise extensions.PluginSelectionError('refused', key, _PLUGIN_ROLE, refusal.reason) from None
        declaration, options = extensions.checked_selection(
            group, name, loaded.document, given, action=request['action'], head_id=request.get('head_id'),
            electrodes=len(request['design']['xyz_mm']), role=_PLUGIN_ROLE)
        canonical[key] = jsjson.parse(options.text)
        specs.append({'key': key, 'group': group, 'name': name, 'entry': loaded.entry,
                      'code_sha256': loaded.code_sha256, 'identity_sha256': loaded.identity_sha256,
                      'declaration': jsjson.parse(declaration.text)})
        held[key] = loaded
    request = dict(request)
    if plugin_noise:
        request['noise_model'] = {'kind': 'plugin', 'id': model['id'],
                                  'options': canonical[f"noise_models:{model['id']}"]}
    if 'extension_metrics' in request:
        request['extension_metrics'] = [{'id': item['id'], 'options': canonical[f"metrics:{item['id']}"]}
                                        for item in request['extension_metrics']]
    return request, running.Plugins(specs, held=held)


def search_layout(*, region_count: int, radius_mm: int, mode: str, mask_codes: Optional[Sequence[str]] = None,
                  electrode_count: Optional[int] = None, allocation_mode: Optional[str] = None,
                  objective_mode: Optional[str] = None, noise_model: Any = None, data_prior: Any = None,
                  min_spacing_mm: Optional[float] = None, seed_index: Optional[int] = None,
                  head_id: Optional[str] = None, design_head_ids: Optional[Sequence[str]] = None,
                  time_limit_seconds: Optional[int] = None, root: Optional[PathLike] = None,
                  progress: Progress = None) -> dict[str, Any]:
    """Searches a layout, as ``eeglayoutlab search`` does: the worker's result for the same request (``status``
    ``completed`` with ``layout``, ``metrics`` and ``geometry``, or ``no_layout`` with ``message``), with
    ``total_elapsed_seconds``.

    - ``region_count`` (1, 2, 3, 4 or 6), ``radius_mm`` (15 to 80 in steps of 5) and ``mode`` (``'whole_surface'``,
      ``'low_hair'`` or ``'preset'``, which takes one of ``PL PR AL AR FL FM FR OL OR`` a region in ``mask_codes``,
      computed in that catalog order); all three are required.
    - ``electrode_count``: 8, 12, 16, 24, 32, 48 or 64 (``None``: 64); ``allocation_mode``: ``'balanced'`` (``None``)
      or ``'adaptive'``; ``objective_mode``: ``'min'`` (``None``), ``'composite'`` or ``'field'``.
    - ``noise_model``: ``None``, ``'iid'``, ``'spatial_10'``, ``'spatial_20'``, ``'spatial_40'`` or a model mapping;
      ``data_prior``: as for ``evaluate_design`` (Ernie only).
    - ``min_spacing_mm`` (``None``: 4 mm) and ``seed_index`` (0 to 9; ``None``: 0).
    - ``head_id``: search on that installed head; ``design_head_ids``: at least two installed heads that one layout
      must serve (a joint search, field objective, no ``head_id`` or ``data_prior``).
    - ``time_limit_seconds``: the run's wall-clock limit, a whole number of seconds from 30 to 900 (``None``: 135),
      beside the search's fixed work budget.
    - ``root`` and ``progress``: see the module.

    Refuses before computing: a root that holds another copy of the code, and a request the search's validation
    refuses (``ValueError``; a boolean ``seed_index`` too, and a ``head_id`` or one of ``design_head_ids`` that is no
    head's id, blank included); one the root's capacity table proves impossible
    (``CapacityRefusal``, with its ``reason``, as the command line); a root without the forward bank (``base``) and a
    head whose package is not installed (``MissingDataPackage``; for a joint search its ``packages`` and message name
    every head package to install and the command, ``--from`` for one that is not published, and say how many heads
    are installed when fewer than two are, also for ``design_head_ids`` that name fewer than two distinct heads:
    ``jobs.missing_data.head_shortfall``). A head that cannot hold the request's regions
    raises ``HeadSearchRefusal`` (a ``ValueError`` whose ``event`` holds the code and the counts)."""
    started = time.perf_counter()
    root = _root(root)
    report = _reporter(progress)
    worker = ('run_shared_radius_compute' if design_head_ids is not None
              else 'run_head_radius_compute' if head_id is not None else 'run_local_radius_compute')
    computing = _prepare(worker, _THREADS['search'])
    from .workflows.local_radius_compute import check_time_limit, validate_request

    request = _search_request(region_count=region_count, radius_mm=radius_mm, mode=mode, mask_codes=mask_codes,
                              electrode_count=electrode_count, allocation_mode=allocation_mode,
                              objective_mode=objective_mode, noise_model=noise_model, data_prior=data_prior,
                              min_spacing_mm=min_spacing_mm, seed_index=seed_index, head_id=head_id,
                              design_head_ids=design_head_ids)
    _check_head_id('head_id', request.get('head_id'))
    for head in request.get('design_head_ids') or ():
        _check_head_id('design_head_ids', head)
    limit = check_time_limit(time_limit_seconds)
    # The worker's validation, before anything is loaded.
    if worker == 'run_shared_radius_compute':
        from .workflows.shared_radius_search import compute_shared_radius, split_request as split_joint

        try:
            heads, ernie = split_joint(request)
        except ValueError:
            # Fewer than two distinct heads (the first refusal of ``split_joint``): when fewer than two are installed,
            # what to install says more, once the base model data is (whose own refusal comes first). An item that is
            # no head id keeps the refusal of its id.
            from .jobs.missing_data import base_installed, valid_head_ids

            chosen = request.get('design_head_ids')
            if valid_head_ids(chosen) and len(set(chosen)) < 2 and base_installed(root):
                _refuse_missing_heads(root, chosen, fewer=True)
            raise
    elif worker == 'run_head_radius_compute':
        from .workflows.head_search import HeadRadiusComputer, HeadSearchRefusal, split_request as split_head

        head, ernie_raw = split_head(request)
        heads, ernie = [head], validate_request(ernie_raw)
    else:
        from .workflows.radius_search import LocalRadiusComputer

        heads, ernie = [], validate_request(request)
    # The command line's own check (``search_one``): a request the capacity table refuses never starts.
    from .jobs import radius_capacity

    radius_capacity.check(request, radius_capacity.read_table(root) if request.get('min_spacing_mm') is not None
                          else None)
    files = _data_files(root)
    _refuse_missing_base(files)
    from .forward import scalp_node_table

    if worker == 'run_shared_radius_compute':
        _refuse_missing_heads(root, heads, available=lambda head: scalp_node_table.available(files, head=head))
    for head in heads:
        if not scalp_node_table.available(files, head=head):
            package = f'head-{head}'
            raise MissingDataPackage(package, f'Head {head} needs the data package {package}, which is not '
                                              f'installed; nothing was computed. ' + _install(package))
    stages = _stages(report)
    with computing():
        if worker == 'run_shared_radius_compute':
            result = compute_shared_radius(files, request, {}, stages, time_limit_seconds=limit)
        elif worker == 'run_head_radius_compute':
            computer = HeadRadiusComputer(files, heads[0], ernie.get('min_spacing_mm', 4), None, stages)
            refused = computer.refusal(ernie)
            if refused is not None:
                raise HeadSearchRefusal(refused)
            result = computer.compute(request, stages, time_limit_seconds=limit)
        else:
            result = LocalRadiusComputer(files, stages).compute(ernie, stages, time_limit_seconds=limit)
    result['total_elapsed_seconds'] = time.perf_counter() - started
    completed = result['status'] == 'completed'
    report(1.0, '本地计算完成' if completed else result['message'] if worker == 'run_shared_radius_compute'
           else '本次预算未构造出完整布局')
    return _result(result)


# --- Coordinates ---------------------------------------------------------------------------------------------------

def _run_version(value: Any) -> bool:
    from .core.pareto import RUN_SCHEMAS

    return isinstance(value, Mapping) and isinstance(value.get('schema'), str) and value['schema'] in RUN_SCHEMAS


def read_coordinates(files: Union[PathLike, Sequence[PathLike]], *, name: Optional[str] = None,
                     region_count: Optional[int] = None, unit: Optional[str] = None, reader: Optional[str] = None,
                     reader_options: Optional[Mapping[str, Any]] = None,
                     root: Optional[PathLike] = None) -> dict[str, Any]:
    """Reads a layout, as ``eeglayoutlab design`` does: the ``eeg-electrode-design/1`` it writes.

    ``files`` is one file or several:

    - one ``.elc`` (MNE/ASA) or ``.sfp`` (EEGLAB/BESA) montage with its landmarks, placed on Ernie;
    - one JSON file: a design, or a completed search run of the command line;
    - one design table (text starting with ``#``) or one list of electrode names (one per line, or a table with a
      ``name`` and a ``region`` column), placed at the cap positions of Ernie;
    - the BIDS files of one recording (``*_electrodes.tsv`` and ``*_coordsystem.json``, with ``electrodes.json``
      when it has one), in Ernie native coordinates or MNI.

    ``name`` replaces the design's name; ``region_count`` (1, 2, 3, 4 or 6) assigns balanced regions to an import
    without its own; ``unit`` (``'mm'``, ``'cm'`` or ``'m'``) is the unit of a ``.sfp`` file that names none.
    Refuses what the format readers refuse (``ValueError``, their messages).

    ``reader`` (plan 0006, slice 10) reads ``files`` with the coordinate-format plugin of that name instead
    (``eeglayoutlab design --reader``): installed in this interpreter, enabled for it and a reader, loaded and run in
    this process with the checks of an evaluation's plugins (``evaluate_design``), with ``reader_options`` (a mapping,
    ``None`` for the defaults) made canonical by its declaration. Its files are read as bytes, at most 16 of 64 KiB
    each, decoded as strict UTF-8 with a leading BOM removed; the points it gives are converted, registered and
    checked as the built-in imports' are, and the design's ``source_metadata`` is an
    ``electrode-coordinate-source/4`` naming the plugin, its options and the SHA-256 of each file. ``unit`` does not go
    with it, nor ``reader_options`` without it (``ValueError``). Each file is read at most 64 KiB and one byte. A
    plugin that cannot be used raises ``PluginSelectionError`` (or ``FormatPluginError`` when it does not read); one
    whose files changed since this process loaded it, ``PluginRunError`` (``changed``); one that fails,
    ``FormatRunError``."""
    from .layout_files import read_layout

    if reader is None and reader_options is not None:
        raise ValueError('reader_options needs reader')
    root = _root(root)
    paths = [os.fspath(files)] if _is_path(files) else [os.fspath(path) for path in files]
    if not paths:
        raise ValueError('read_coordinates needs at least one file')
    if region_count is not None and (_boolean(region_count) or region_count not in (1, 2, 3, 4, 6)):
        raise ValueError('region_count must be 1, 2, 3, 4 or 6')
    if region_count is not None:
        region_count = int(region_count)
    if unit is not None and unit not in ('mm', 'cm', 'm'):
        raise ValueError('unit must be mm, cm or m')
    if reader is not None:
        if unit is not None:
            raise ValueError('unit is the unit of a .sfp file; a reader gives its own')
        from .layout_files import decoded_files, design_from_points, read_input_files

        decoded = decoded_files(read_input_files(paths))
        plugins, item, extension = _format_plugin(reader, reader_options, 'read')
        points = plugins.read(item, [{'name': file['name'], 'text': file['text']} for file in decoded])
        plugins.done()
        return _as_written(design_from_points(points, decoded, extension, name=name, region_count=region_count,
                                              root=root))

    # Each file is read as the command line reads it: the 64 KiB limit counted in its bytes, one BOM removed.
    return _as_written(read_layout(paths, name=name, region_count=region_count, unit=unit, root=root))


def place_on_ernie(xyz: Sequence[Sequence[float]], landmarks: Mapping[str, Sequence[float]], *, unit: str = 'mm',
                   names: Optional[Sequence[str]] = None, coordinate_system: str = 'head frame',
                   landmark_source: str = 'file', root: Optional[PathLike] = None) -> dict[str, Any]:
    """Places head-frame points on the Ernie template head, as the montage and BIDS imports do: ``{xyz,
    conversion, description}``, the points in Ernie native millimetres.

    ``xyz`` are the points and ``landmarks`` the ``NAS``, ``LPA`` and ``RPA`` of the same frame, in ``unit``
    (``'mm'``, default, ``'cm'`` or ``'m'``). Points that already carry Ernie's landmarks (in millimetres) are kept
    (``conversion`` is ``None``); others are registered onto the scalp (landmark alignment refined by an isotropic
    similarity fit) and projected onto it. ``names`` (``None``: ``E1``, ``E2``, ...) name a point in a refusal;
    ``coordinate_system`` and ``landmark_source`` (``'file'`` or ``'coordsystem'``) are recorded in ``conversion``.
    Refuses a landmark that is not three finite numbers, a coordinate given as text or too large for a double, and a
    registration that leaves a point more than the limit from the scalp or scales outside 0.5 to 2 (``ValueError``);
    a boolean among the points or the landmarks is a ``TypeError``."""
    from .adapters.model_data import verified_surface
    from .core.geometry.registration import UNIT_MM
    from .workflows import coordinates

    root = _root(root)
    if unit not in UNIT_MM:
        raise ValueError('unit must be mm, cm or m')
    if landmark_source not in ('file', 'coordsystem'):
        raise ValueError("landmark_source must be 'file' or 'coordsystem'")
    scale = UNIT_MM[unit]
    points = [[_coordinate('xyz', value) * scale for value in point] for point in xyz]
    missing = [mark for mark in ('NAS', 'LPA', 'RPA') if mark not in landmarks]
    if missing:
        raise ValueError(f"landmarks needs NAS, LPA and RPA; missing {', '.join(missing)}")
    marks = {mark: _landmark(mark, landmarks[mark], scale) for mark in ('NAS', 'LPA', 'RPA')}
    labels = [f'E{i + 1}' for i in range(len(points))] if names is None else [str(label) for label in names]
    if len(labels) != len(points):
        raise ValueError('names must name every point')
    placed = coordinates.place_on_ernie(points, marks, verified_surface(root=root),
                                        {'coordinate_system': coordinate_system, 'unit': unit,
                                         'landmark_source': landmark_source, 'names': labels}, root=root)
    return _as_written(placed)


def export_coordinates(layout: Any, format: Optional[str] = None, *, labels: Optional[bool] = None,
                       writer: Optional[str] = None, writer_options: Optional[Mapping[str, Any]] = None,
                       root: Optional[PathLike] = None) -> list[dict[str, str]]:
    """Exports a layout, as ``eeglayoutlab export`` does: the files it writes, ``[{name, text}]``.

    ``layout`` is an ``eeg-electrode-design/1`` mapping of 8 to 64 points, a completed ``search_layout`` result
    (8 to 64 channels), a search run of the command line, or the path of a file holding one of these. ``format``:

    - ``'bids'``: ``electrodes.tsv``, ``coordsystem.json`` and ``electrodes.json`` in Ernie native coordinates;
    - ``'mni'``: the same in MNI152 coordinates, through the verified Ernie–MNI surface;
    - ``'mne'``: an ASA ``.elc`` file; ``'eeglab'``: a BESA/EGI ``.sfp`` file;
    - ``'svg'``: ``layout.svg``, a figure of the layout on the template head, with electrode names when ``labels``
      is true (``None``: when the electrodes are far enough apart to read them).

    Refuses a layout or format the exports refuse (``ValueError``): a mapping or a file that names a ``schema`` other
    than a design's or a run's of a version read is no search result, which has no ``schema``.

    ``writer`` (plan 0006, slice 10), instead of ``format`` and ``labels``: the files the coordinate-format plugin of
    that name writes for the layout's design (``eeglayoutlab export --writer``), loaded and run in this process as
    ``read_coordinates``' ``reader`` is, with ``writer_options``. Its files are checked before they are returned: 1 to
    16 files of at most 64 KiB of UTF-8 each, each name a plain file name (no directory, no ``..``, no leading dot)
    of at most 255 bytes, distinct as a case-insensitive file system compares them; so a returned name may be joined
    to a directory. ``writer_options`` without ``writer`` is ``ValueError``."""
    from .core.pareto import RUN_SCHEMAS
    from .layout_files import EXPORT_FORMATS, checked_writer_files, export_layout, exportable_layout

    if writer is None and writer_options is not None:
        raise ValueError('writer_options needs writer')
    raw = _read_json(layout) if _is_path(layout) else layout
    # A search result is exported as its run; one that names a schema is not a search result (an unknown version of
    # a run is refused, as the command line refuses its file).
    if isinstance(raw, Mapping) and 'schema' not in raw and 'status' in raw and 'request' in raw and 'layout' in raw:
        raw = {'schema': RUN_SCHEMAS[-1], 'service': 'radius-search', 'request': raw['request'], 'result': raw}
    if isinstance(raw, Mapping):
        raw = dict(raw)
    if writer is not None:
        if format is not None or labels is not None:
            raise ValueError('writer is instead of format and labels')
        checked = exportable_layout(raw)
        root = _root(root)
        plugins, item, _ = _format_plugin(writer, writer_options, 'write')
        files = plugins.write(item, checked[0])
        plugins.done()
        return _as_written(checked_writer_files(files))
    if format not in EXPORT_FORMATS:
        raise ValueError(f"format must be {', '.join(EXPORT_FORMATS[:-1])} or {EXPORT_FORMATS[-1]}")
    if labels is not None and not isinstance(labels, bool):
        raise TypeError('labels must be True, False or None')
    checked = exportable_layout(raw)
    return _as_written(export_layout(checked, format, labels=labels, root=_root(root)))


def _format_plugin(name: Any, given: Any, half: str) -> tuple[Any, dict, dict]:
    """``(plugins, item, extension)`` of the coordinate-format plugin ``name`` (plan 0006, slice 10), selected as
    ``_plugin_selection`` selects an evaluation's plugins and loaded in this process: ``plugins`` runs it
    (``adapters.extensions.formats.Formats``), ``item`` is ``{id, options}`` (canonical) and ``extension`` what the
    design's ``source_metadata`` records of it."""
    from .adapters.extensions import formats as plugin_formats, running
    from .jobs import extensions, formats
    from .schemas import jsjson

    if not isinstance(name, str):
        raise TypeError(f'{"reader" if half == "read" else "writer"} is the name of a coordinate-format plugin')
    group = plugin_formats.GROUP
    key = f'{group}:{name}'
    item = extensions.in_process_entry(running.installed_listing(), group, name, _PLUGIN_ROLE)
    try:
        loaded = running.in_process(group, name, item['distribution'], item['version'], item['location'],
                                    item['source'])
    except running.LoadRefusal as refusal:
        extensions.refuse_unready({'status': refusal.status, 'reason': refusal.reason}, key, _PLUGIN_ROLE)
        raise extensions.PluginSelectionError('refused', key, _PLUGIN_ROLE, refusal.reason) from None
    declaration, options = extensions.checked_selection(group, name, loaded.document, {} if given is None else given,
                                                        action=None, head_id=None, electrodes=None,
                                                        role=_PLUGIN_ROLE)
    declared = jsjson.parse(declaration.text)
    if declared.get(half) is not True:
        raise formats.FormatPluginError('not_a_reader' if half == 'read' else 'not_a_writer', key)
    canonical = jsjson.parse(options.text)
    spec = {'key': key, 'group': group, 'name': name, 'entry': loaded.entry, 'code_sha256': loaded.code_sha256,
            'identity_sha256': loaded.identity_sha256, 'declaration': declared}
    extension = {'id': name, 'entry': dict(loaded.entry), 'code_sha256': loaded.code_sha256,
                 'identity_sha256': loaded.identity_sha256, 'options': canonical}
    return plugin_formats.Formats([spec], held={key: loaded}), {'id': name, 'options': canonical}, extension


# --- Recorded EEG and priors ---------------------------------------------------------------------------------------

_BAND = 'band_hz must be two numbers'
_EPOCH = 'epoch_s must be 0.5 to 10 seconds'


def summarize_recording(path: PathLike, *, band_hz: Sequence[float] = (1, 40), epoch_s: float = 2,
                        label: Optional[str] = None, root: Optional[PathLike] = None,
                        progress: Progress = None) -> dict[str, Any]:
    """The covariance summary of one recording (``eeg-covariance-summary/1``), as ``eeglayoutlab eeg-summary``
    computes it: the 10-05 channels read, band-pass filtered and averaged over clean epochs.

    ``path`` is an EDF, BDF, BrainVision (``.vhdr``) or EEGLAB (``.set``) recording; ``band_hz`` the pass band
    (default 1–40 Hz); ``epoch_s`` the epoch length, 0.5 to 10 s (default 2); ``label`` names the summary (at most 200
    characters; ``None``: the file's). Refuses what the reader refuses (``ValueError``)."""
    from .jobs import nodepath

    root = _root(root)
    report = _reporter(progress)
    given = list(band_hz)
    # A boolean is no number (plan 0007, S7); the command line's options never give one. NumPy's are refused before
    # the request is written, which would not take them.
    if any(_boolean(b) for b in given):
        raise ValueError(_BAND)
    if _boolean(epoch_s):
        raise ValueError(_EPOCH)
    request = _as_written({'action': 'summary', 'path': nodepath.resolve(os.fspath(path)),
                           'band_hz': given, 'epoch_s': epoch_s, 'label': label})
    # The worker's checks (workers/eeg_data.py).
    band, epoch, label = request['band_hz'], request['epoch_s'], request['label']
    if (not isinstance(band, list) or len(band) != 2
            or not all(isinstance(b, (int, float)) and not isinstance(b, bool) for b in band)):
        raise ValueError(_BAND)
    if isinstance(epoch, bool) or not isinstance(epoch, (int, float)) or not .5 <= epoch <= 10:
        raise ValueError(_EPOCH)
    if label is not None and (not isinstance(label, str) or len(label) > 200):
        raise ValueError('label must be text of at most 200 characters')
    computing = _prepare('eeg_data', _THREADS['summary'])
    from .adapters.formats import eeg_recording

    with computing():
        result = eeg_recording.summarize(Path(request['path']), Path(root), band=tuple(band),
                                         epoch_seconds=float(epoch), label=label,
                                         progress=lambda value: report(.05 + .9 * value, '读取、滤波并分段'))
    return _result(result)


def _summaries(items: Any, parse: Callable[[str], Any]) -> list[Any]:
    """Covariance summaries: mappings, files, and directories whose ``.json`` files of that schema are read in name
    order (``cli.science.summary_files``); a file is read with ``parse``, a mapping as a file of it would be."""
    from .core.recordings.channel_subset import SUMMARY_SCHEMA
    from .jobs import nodepath
    from .schemas import jsjson

    if _is_path(items) or isinstance(items, Mapping):
        items = [items]
    out = []
    for item in items:
        if isinstance(item, Mapping):
            out.append(parse(jsjson.stringify(item)))
            continue
        path = os.fspath(item)
        if not os.path.isdir(path):
            out.append(parse(Path(nodepath.resolve(path)).read_text(encoding='utf-8')))
            continue
        for name in nodepath.js_sort([name for name in os.listdir(path) if name.endswith('.json')]):
            try:
                text = Path(nodepath.resolve(path, name)).read_text(encoding='utf-8')
                if not (isinstance(value := jsjson.parse(text), dict) and value.get('schema') == SUMMARY_SCHEMA):
                    continue
            except Exception:  # noqa: BLE001 - the command line leaves out what it cannot read
                continue
            out.append(parse(text))
    return out


def fit_data_prior(summaries: Any, *, root: Optional[PathLike] = None, progress: Progress = None) -> dict[str, Any]:
    """Fits a data prior (``eeg-data-prior/1``) to covariance summaries of one band, as ``eeglayoutlab prior`` does:
    regional source power and noise structure, with a held-out check from three summaries on. Its ``request`` is
    the prior that ``evaluate_design`` and ``search_layout`` take (as does the document itself).

    ``summaries``: 1 to 2000 summaries, given as mappings (``summarize_recording``'s results), files, or directories
    whose summary files are read. Refuses, before computing, a root that holds another copy of the code
    (``ValueError``) and an installation without the forward bank (``base``) or the scalp-node table
    (``MissingDataPackage``); and what the fit refuses (``ValueError``). The fit computes with four threads, as the
    command line's."""
    root = _root(root)
    report = _reporter(progress)
    loaded = _summaries(summaries, json.loads)
    if not loaded or len(loaded) > 2000:
        raise ValueError('prior needs 1 to 2000 summary files')
    computing = _prepare('eeg_data', _THREADS['prior'])
    from .adapters.formats.data_prior_file import data_prior_from_file
    from .forward import scalp_node_table
    from .workflows import data_prior

    files = _data_files(root)
    _refuse_missing_base(files)
    if not scalp_node_table.available(files):
        raise MissingDataPackage('scalp-node-table', 'The data prior is fitted on the scalp-node table, the data '
                                                     'package scalp-node-table, which is not installed; nothing was '
                                                     'computed. ' + _install('scalp-node-table'))
    with computing():
        result = data_prior.fit(loaded, files, report)
    result = _result(result)
    data_prior_from_file(result)  # the command line's check of what it writes
    return result


def project_fmri_peaks(peaks: Any, *, rho: Optional[float] = 0.25, length_mm: Any = 20,
                       baseline_floor: Optional[float] = 0.2, title: Optional[str] = None,
                       root: Optional[PathLike] = None) -> dict[str, Any]:
    """A data prior from fMRI activation peaks in MNI152 millimetres, as the interface's fMRI import makes it:
    ``{prior, summary}``, ``prior`` being ``{region_gain, rho, length_mm}``.

    ``peaks`` is a sequence of mappings ``{mni_mm: [x, y, z], stat, fwhm_mm}`` (``stat`` 5 and ``fwhm_mm`` 20 when
    left out), the text of a peak table (CSV, TSV, JSON or whitespace-separated), or a ``pathlib.Path`` of one.
    ``rho`` and ``length_mm`` are the prior's noise correlation (default 0.25 at 20 mm), ``baseline_floor`` the gain
    floor of regions without activation, a number from 0 to 1 (default 0.2), ``title`` the summary's title. Refuses
    peaks the format refuses (``ValueError``), mappings too: coordinates and ``stat`` finite, ``fwhm_mm`` above 1 and
    at most 120 mm (plan 0007, slice 6: a kernel of 0 divided by zero); peaks that are not mappings (bytes, a single
    mapping, a sequence holding anything else); and a ``baseline_floor`` that is not a finite number from 0 to 1."""
    from .adapters.formats.fmri_peaks import normalized_peaks, parse_fmri_peak_table
    from .workflows import fmri_prior

    root = _root(root)
    floor = _baseline_floor(baseline_floor)
    _held('rho', rho)
    if isinstance(peaks, os.PathLike):
        peaks = Path(peaks).read_text(encoding='utf-8')
    if isinstance(peaks, str):
        peaks = parse_fmri_peak_table(peaks)  # a table's text is read as the web app reads it
    else:
        if isinstance(peaks, (bytes, bytearray, memoryview, Mapping)) or not isinstance(peaks, Iterable):
            raise ValueError('peaks are a sequence of mappings {mni_mm, stat, fwhm_mm}, the text of a peak table or '
                             f'a pathlib.Path of one, not {type(peaks).__name__}')
        peaks = list(peaks)
        for index, peak in enumerate(peaks):
            if not isinstance(peak, Mapping):
                raise ValueError(f'peak {index + 1} is not a mapping {{mni_mm, stat, fwhm_mm}} '
                                 f'({type(peak).__name__})')
            _no_booleans('mni_mm', peak.get('mni_mm'))
            _no_boolean('stat', peak.get('stat'))
            _no_boolean('fwhm_mm', peak.get('fwhm_mm'))
        for index, peak in enumerate(normalized_peaks(peaks)):
            for member, values in (('mni_mm', peak['mni_mm']), ('stat', (peak['stat'],)),
                                   ('fwhm_mm', (peak['fwhm_mm'],))):
                if not all(math.isfinite(value) for value in values) or \
                        (member == 'fwhm_mm' and not 1.0 < peak['fwhm_mm'] <= 120.0):
                    raise ValueError(f'peak {index + 1}: {member} is {_shown_numbers(values)}; mni_mm and stat must be '
                                     'finite and fwhm_mm above 1 and at most 120 mm, as in a peak table')
    return _as_written(fmri_prior.project_mni_peaks_to_data_prior(
        peaks, rho=rho, length_mm=length_mm, baseline_floor=floor, title=title, root=root))


def _baseline_floor(value: Any) -> Optional[float]:
    """``project_fmri_peaks``' ``baseline_floor``: ``None`` (the default, 0.2), or a finite real number from 0 to 1,
    as a float. Anything else is a ``ValueError``: a boolean (S7), text, NaN, an infinity, a number outside 0 to 1
    (below 0 the active region would get the lowest gain, and NaN or an infinity would give every region the gains'
    lower limit). At 0 a region without activation keeps no gain of its own: the gains' lower limit, 0.1, holds it."""
    if value is None:
        return None
    _no_boolean('baseline_floor', value)
    if not isinstance(value, numbers.Real):
        raise ValueError(f'baseline_floor is a number from 0 to 1, not {type(value).__name__}')
    floor = _double('baseline_floor', value)
    if not 0.0 <= floor <= 1.0:
        raise ValueError(f'baseline_floor is a number from 0 to 1, not {floor!r}')
    return floor


def project_fmri_volume(volume: Union[PathLike, bytes, bytearray, memoryview], *,
                        stat_threshold: Optional[float] = 1.5, rho: Optional[float] = 0.25, length_mm: Any = 20,
                        title: Optional[str] = None, root: Optional[PathLike] = None) -> dict[str, Any]:
    """A data prior from a 3D statistical map (NIfTI-1, ``.nii`` or ``.nii.gz``) in MNI152 space, as the
    interface's fMRI import makes it: ``{prior, summary}``.

    ``volume`` is the file's path or its bytes (gzip is undone); ``stat_threshold`` the statistic above which a voxel
    counts (default 1.5); ``rho``, ``length_mm`` and ``title`` as for ``project_fmri_peaks``. Refuses a volume the
    reader refuses (``ValueError``: several frames, an unsupported voxel type, a truncated file)."""
    from .adapters.formats.nifti import decompress_gzip_if_needed
    from .workflows import fmri_prior

    root = _root(root)
    _no_boolean('stat_threshold', stat_threshold)
    _held('rho', rho)
    data = Path(volume).read_bytes() if _is_path(volume) else volume
    return _as_written(fmri_prior.nifti_volume_to_data_prior(
        decompress_gzip_if_needed(data), stat_threshold=stat_threshold, rho=rho, length_mm=length_mm, title=title,
        root=root))


# --- Comparisons ---------------------------------------------------------------------------------------------------

def _run_of(value: Any, label: str) -> dict[str, Any]:
    """A command-line run of a result of ``evaluate_design`` (``schema`` a version of ``design-evaluation`` that is
    read) or ``search_layout`` (no ``schema``): the request the command line records (a free-mode search's empty
    ``mask_codes`` left out) and the result; a run itself as it is. A mapping that names another ``schema`` (an
    unknown version of a run or a result) is refused, as the command line refuses its file."""
    from .core.pareto import RUN_SCHEMAS
    from .jobs.design_result import RESULT_SCHEMAS

    if _run_version(value):
        return dict(value)
    if isinstance(value, Mapping) and isinstance(value.get('request'), Mapping):
        schema = value.get('schema')
        if isinstance(schema, str) and schema in RESULT_SCHEMAS:
            return {'schema': RUN_SCHEMAS[-1], 'service': 'design-evaluation', 'request': dict(value['request']),
                    'result': dict(value)}
        if 'schema' not in value and 'status' in value:
            request = {key: item for key, item in value['request'].items() if not (key == 'mask_codes' and not item)}
            return {'schema': RUN_SCHEMAS[-1], 'service': 'radius-search', 'request': request, 'result': dict(value)}
    named = f' (its schema is {value["schema"]!r})' if isinstance(value, Mapping) and 'schema' in value else ''
    raise ValueError(f'{label} is not a result of evaluate_design or search_layout, nor a run of a version read'
                     f'{named}')


def rank_results(results: Sequence[Any], *, labels: Optional[Sequence[str]] = None,
                 objectives: Union[None, str, Sequence[str]] = None) -> dict[str, Any]:
    """Ranks results of one condition by Pareto dominance, as ``eeglayoutlab pareto`` does: its report
    (``eeglayoutlab-cli-pareto/1``); searches that differ only in ``seed_index`` are merged into one row.

    ``results``: at least two results of ``evaluate_design`` (action ``evaluate``) or ``search_layout``
    (completed), runs of the command line, or paths of run files, all of one noise model, data prior, conductivity
    scenario and head; under a plugin noise model, also of one plugin code (the ``identity_sha256`` the result keeps
    in ``provenance.extensions``, which the report's ``condition`` names as ``noise_identity_sha256``; plan 0006,
    P13). ``labels`` name them in the report (``file``; ``None``: ``result 1``, ``result 2``, ..., a file its path).
    ``objectives``: the objective ids, a sequence or a comma-separated text (``None``: the default set). Refuses
    results of several conditions (plugin code included), unknown objectives, a result or run of a version not read
    and a run of another shape than a result's (``ValueError``, as the command line refuses its file)."""
    from .core.pareto import pareto_cli_report
    from .schemas import jsjson

    items = list(results)
    if labels is not None and len(labels) != len(items):
        raise ValueError('labels must name every result')
    runs = []
    for i, item in enumerate(items):
        if _is_path(item):
            label, run = os.fspath(item), _read_json(item)
        else:
            label = f'result {i + 1}'
            run = jsjson.parse(jsjson.stringify(_run_of(item, label)))
        runs.append((label if labels is None else str(labels[i]), run))
    if len(runs) < 2:
        raise ValueError('rank_results needs at least two results')
    chosen = objectives if objectives is None or isinstance(objectives, str) else ','.join(objectives)
    try:
        report = pareto_cli_report(runs, chosen)
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        # A run of another shape than a result's: an input refused, as ``eeglayoutlab pareto`` refuses it.
        raise ValueError(str(error)) from error
    return _as_written(report)


def _js_number(name: str, value: Any) -> Any:
    """A number as the command line passes an option (``Number(text)``, a float); an integer no double holds is a
    ``ValueError`` naming ``name`` (``_double``)."""
    return _double(name, value) if isinstance(value, int) and not isinstance(value, bool) else value


def select_channels(training: Any, *, test: Any = None, prior: Any = None, counts: Optional[Sequence[int]] = None,
                    draws: Optional[int] = None, seed: Optional[int] = None) -> dict[str, Any]:
    """Compares channel subsets of recorded EEG, as ``eeglayoutlab channels`` does: its report, the reconstruction
    error of greedy subsets (on the data, on the data prior's model, on the area prior's), random subsets and the
    10-20 subset, on the training summaries and, with ``test``, on held-out ones.

    ``training`` and ``test``: covariance summaries as for ``fit_data_prior`` (mappings, files or directories);
    ``prior``: an ``eeg-data-prior/1`` document or its path; ``counts`` the subset sizes, ``draws`` the random draws
    and ``seed`` their seed (``None``: the defaults). Refuses inputs the comparison refuses (``ValueError``)."""
    from .core.recordings.channel_subset import channel_subsets
    from .schemas import jsjson

    if _is_path(prior):
        prior = _read_json(prior)
        if not isinstance(prior, dict):  # no JSON object is no prior, ``null`` too, as on the command line
            raise ValueError('不是eeg-data-prior/1数据先验文件')
    elif prior is not None:
        prior = jsjson.parse(jsjson.stringify(prior))
    report = channel_subsets(
        training=_summaries(training, jsjson.parse),
        test=_summaries(test, jsjson.parse) if test is not None else [],
        prior=prior,
        counts=None if counts is None else [_js_number('counts', count) for count in counts],
        draws=_js_number('draws', draws),
        seed=_js_number('seed', seed),
    )
    return _as_written(report)
