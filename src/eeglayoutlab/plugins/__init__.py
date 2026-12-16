"""The public interface of plugins (design 0006, section 2; plan 0006, slice 1).

A plugin is a distribution of its own that adds, through an entry point, a noise model (group
``eeglayoutlab.noise_models``), a layout metric (``eeglayoutlab.metrics``) or a coordinate format
(``eeglayoutlab.coordinate_formats``). What its author uses is here, under ``__all__``; no other module of
``eeglayoutlab`` is public to a plugin:

- ``API_VERSION``: the version of this interface;
- ``NoiseModel``, ``LayoutMetric`` and ``CoordinateFormat`` (a reader is a ``CoordinateReader``, a writer a
  ``CoordinateWriter``): the protocols of the three groups;
- ``NoiseScene``, ``EvaluatedLayout``, ``HeadPoints`` and ``TextFile``: the values a plugin receives or returns;
- ``PluginError`` and ``PluginOptionError``: the errors.

The conformance kit is ``eeglayoutlab.plugins.testing``. This module imports the standard library and numpy alone and
sets nothing when it is imported (tests/test_science_import.py); it is the lowest layer of the package
(tests/cli/test_package_layers.py). Discovery, loading, the canonical form of options and a plugin's identity are the
host's own and private, so that their mechanics can change without a new ``API_VERSION``. The package is typed
(``py.typed``), so an author can check a plugin against the protocols with a type checker.

**Versions.** ``API_VERSION`` is a version line of its own, not the HTTP interface's ``eeglayoutlab.API_VERSION``. It
is 1.0.0 from EEGLayoutLab 1.0 (0.5 had the provisional 0.1.0): a minor version adds and a major version breaks. A
plugin declares the versions it accepts as ``api``, a range in the grammar of a data package's ``accepts_code``:
comma-separated ``>=``, ``>``, ``<=``, ``<`` and ``==`` clauses on MAJOR.MINOR.PATCH, such as ``'>=1.0.0,<2.0.0'``.
A plugin whose range excludes the running version is refused. The kit checks it (``testing.check_api_range``).

**A plugin class.** An entry point names a class that matches its group's protocol by structure; it need not subclass
it. Its declarations are plain class attributes, which the protocols read as read-only properties (a ``dict`` where
a mapping is declared, a ``str`` for ``calibration``):

- ``api``, the range above;
- ``label`` and ``description``, each ``{'en': ..., 'zh-CN': ...}`` with English required;
- ``option_schema``, the declaration of its options: an object of at most 16 scalar properties in a subset of JSON
  Schema (design 0006, section 4, which calls it ``options``);
- ``capabilities``, which may only narrow where its group may be used (``{}`` narrows nothing);
- its group's own member: ``calibration``, ``outputs`` or ``suffixes``.

The host reads the distribution, its version and the entry point's target from the installed metadata, which a
plugin cannot state. A module of a plugin that reads files of its own lists them in ``RESOURCES``.

Every entry of a record's ``provenance.extensions`` carries a bounded ``describe()`` (design 0006, sections 5 and 7):
a noise model and a metric each answer ``describe()`` with a small JSON mapping that says what it is, which the host
checks and bounds before it enters the record. A format has no entry there and no ``describe()``: its conversion is
recorded in the design's ``source_metadata``. A format class is a ``CoordinateReader``, a ``CoordinateWriter`` or
both, and the host refuses one that is neither. A class that subclasses a protocol explicitly inherits its empty
methods, so it subclasses only the halves it has.

**Life in a job.** The host constructs the class once per job, as ``Plugin(options)``: ``options`` is a read-only
mapping of every declared option to its canonical value (``int`` for an integer, ``float`` for a number, ``str`` or
``bool``), never the values as they were submitted. The instance keeps them, or what it derives from them, in
attributes of its own, for example ``self.options = options``: no declaration uses that name. A noise model receives
the scene of the standard64 reference and that of the candidate, unless the candidate is the reference itself, when
one call may serve both; a metric is called once. An instance keeps nothing from a call: every result depends only on
the options and that call's inputs, whatever the number and the order of the calls. The instance ends with the job.
``PluginOptionError`` refuses the options; any other exception fails the job. Noise models and metrics are used by
``evaluate`` on the Ernie head alone, without a head, a conductivity scenario, robustness or a data prior.

**Values.** A value is frozen and holds copies, never the host's arrays, so nothing a plugin does to them reaches the
host. Every array is a C-contiguous copy, float64 (int64 for indices), over an immutable buffer: it cannot be written,
nor set writable again (``numpy.array(value)`` gives a writable copy). Every mapping is read-only. A value checks its
members when it is made and refuses a member of the wrong type with ``TypeError`` and one of the wrong shape or value
with ``ValueError``, each naming the member. An array is a numpy array of integers or of floats of at most 64 bits, or
nested sequences of numbers (Python's or numpy's); a boolean is no number, even among numbers. A copy, a deep copy and
a pickle of a value are made again through the
same checks, as read-only as the original. What the evaluation passes
(``eeglayoutlab.workflows.design_evaluation.evaluate``, the arguments of its localization and of
``core.metrics.noise_models.localization_covariance``):

- **Coordinates** are millimetres in Ernie's native frame, the frame of a design (``coordinate_system:
  'ernie_native_mm'``): the electrodes' evaluated positions (a bank node, or a new point's projection onto the scalp),
  the standard64 reference's positions and the sources', all of one head.
- **Fields** are raw potentials against the head model's own reference node, in V/(A·m), one row an electrode and one
  column a source, not re-referenced: the localization removes the common reference itself, with a Helmert contrast.
  A value holds the columns of the D dictionary sources (4096 on Ernie's bank) and, apart, where it has them, those
  of the G generation sources (256).
- **Source weights** are the area weights stored with the forward bank, as the evaluation passes them to its kernels:
  not normalized again here. Each kernel normalizes them itself (the noise models divide by the sum, the scoring
  engine and the localization by the maximum and then by the sum), and a plugin normalizes them as it needs.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
import math
import numbers
import re
import types
from typing import Any, ClassVar, Mapping, Optional, Protocol, Sequence, Union

import numpy as np
from numpy.typing import ArrayLike

__all__ = [
    'API_VERSION',
    'NoiseModel', 'LayoutMetric', 'CoordinateFormat', 'CoordinateReader', 'CoordinateWriter',
    'NoiseScene', 'EvaluatedLayout', 'HeadPoints', 'TextFile',
    'PluginError', 'PluginOptionError',
]

API_VERSION = '1.0.0'

# The electrodes of a layout that the evaluation scores (``workflows.design_evaluation``: 8 to 64), and those of the
# standard64 reference.
_ELECTRODES = (8, 64)
_REFERENCE_ELECTRODES = 64

_Options = Mapping[str, Union[bool, int, float, str]]


# --- The range of versions a plugin accepts --------------------------------------------------------------------------

_VERSION = re.compile(r'^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$')
_CLAUSE = re.compile(r'\s*(>=|<=|==|>|<)\s*([0-9.]+)\s*')


def _version_key(text: str) -> tuple[int, int, int]:
    match = _VERSION.match(text)
    if not match:
        raise ValueError(f'invalid version {text!r}; use MAJOR.MINOR.PATCH')
    return int(match[1]), int(match[2]), int(match[3])


def _accepts(requirement: str, version: str) -> bool:
    """Whether ``version`` meets ``requirement``, a range in the grammar of a data package's ``accepts_code``.

    A copy of ``eeglayoutlab.data.manifest.accepts``, so that this module imports nothing of the host, giving the
    same answer for every requirement and version given as strings (tests/plugins/test_public_module.py). A version
    or a clause outside the grammar raises ``ValueError``, anything but a string ``TypeError``. As there, the clauses
    are read in order and the first that fails answers ``False``, so a malformed clause after it is not read. It is
    private, so that the public interface does not hold its quirks: the kit checks a declared range clause by
    clause, and the host's declaration check will."""
    if not isinstance(requirement, str) or not isinstance(version, str):
        raise TypeError('a requirement and a version are strings')
    have = _version_key(version)
    for clause in requirement.split(','):
        match = _CLAUSE.fullmatch(clause)
        if not match:
            raise ValueError(f'invalid version requirement {requirement!r}')
        want = _version_key(match[2])
        ok = {'>=': have >= want, '<=': have <= want, '==': have == want, '>': have > want, '<': have < want}[match[1]]
        if not ok:
            return False
    return True


# --- Errors ----------------------------------------------------------------------------------------------------------

class PluginError(Exception):
    """The base of the errors of this interface."""


class PluginOptionError(PluginError, ValueError):
    """Raised by a plugin's constructor to refuse its options: the job fails as one with invalid options, not as a
    broken plugin. The message is the plugin's and goes to the job's local diagnostics only."""


# --- The protocols ---------------------------------------------------------------------------------------------------

class _Plugin(Protocol):
    """What every plugin class declares, and how the host constructs it (the module's "A plugin class"). The
    declarations are read-only properties here so that plain class attributes match them."""

    @property
    def api(self) -> str:
        """The range of interface versions the plugin accepts, such as ``'>=1.0.0,<2.0.0'``."""
        ...

    @property
    def label(self) -> Mapping[str, str]:
        """Its name as the interface shows it, ``{'en': ..., 'zh-CN': ...}``."""
        ...

    @property
    def description(self) -> Mapping[str, str]:
        """What it does, ``{'en': ..., 'zh-CN': ...}``."""
        ...

    @property
    def option_schema(self) -> Mapping[str, Any]:
        """The declaration of its options (design 0006, section 4)."""
        ...

    @property
    def capabilities(self) -> Mapping[str, Any]:
        """Where it may be used, narrower than its group's bounds; ``{}`` narrows nothing."""
        ...

    def __init__(self, options: _Options) -> None:
        """Once per job, with the canonical value of every declared option; ``PluginOptionError`` refuses them."""
        ...


class NoiseModel(_Plugin, Protocol):
    """A noise model: the physical covariance of electrode noise under which a layout is localized.

    It changes the localization scores alone (``localization_relative``, ``median_mm``, ``p90_mm`` and the
    reference's); the field and sensitivity scores are those of independent noise. ``calibration`` says what it keeps
    of the calibrated variance σ² (``NoiseScene.variance_v2``), and the host checks it: ``'marginal'``, every
    electrode's variance is σ² (as the built-in ``spatial``), on every call; ``'contrast_power'``, the trace after
    the common reference is removed is (K − 1)σ² at the reference (as ``brain_background``); ``'changes_power'``,
    neither, which the record says. Any other value is refused."""

    @property
    def calibration(self) -> str:
        """``'marginal'``, ``'contrast_power'`` or ``'changes_power'``."""
        ...

    def covariance(self, scene: NoiseScene) -> np.ndarray:
        """The K x K physical noise covariance of the scene's electrodes, in V² and in their order: finite, symmetric,
        and positive definite once the common reference is removed, as the localization's Cholesky factor needs."""
        ...

    def describe(self) -> Mapping[str, Any]:
        """A small JSON mapping that says what the model is, kept, bounded, with its entry in the record's
        ``provenance.extensions``; no path, time or machine."""
        ...


class LayoutMetric(_Plugin, Protocol):
    """A layout metric: scalar outputs of its own, computed from an evaluated layout. It changes no other score, and
    its outputs take no part in Pareto ranking.

    ``outputs`` declares each output as ``{name: {'label': {'en': ..., 'zh-CN': ...}, 'unit': ..., 'direction': ...}}``,
    ``direction`` being ``'max'`` (more is better), ``'min'`` or ``'none'``."""

    @property
    def outputs(self) -> Mapping[str, Mapping[str, Any]]:
        """Each output, with its label, unit and direction."""
        ...

    def compute(self, layout: EvaluatedLayout) -> Mapping[str, Optional[float]]:
        """Exactly the declared outputs, each a finite float or ``None``."""
        ...

    def describe(self) -> Mapping[str, Any]:
        """A small JSON mapping that says what the metric is, kept, bounded, with its entry in the record's
        ``provenance.extensions``; no path, time or machine."""
        ...


class CoordinateFormat(_Plugin, Protocol):
    """A coordinate format: a reader of text files into head points, a writer of a design into text files, or both.
    Its class is a ``CoordinateReader``, a ``CoordinateWriter`` or both, and one that is neither is refused. A format
    is used only when it is chosen; ``suffixes`` only suggest it for a file."""

    @property
    def suffixes(self) -> Sequence[str]:
        """The file suffixes it suggests itself for, such as ``('.bvef',)``."""
        ...


class CoordinateReader(CoordinateFormat, Protocol):
    """A coordinate format that reads."""

    def read(self, files: Sequence[TextFile]) -> HeadPoints:
        """The points of ``files``: one file, or several that belong together, in the order given."""
        ...


class CoordinateWriter(CoordinateFormat, Protocol):
    """A coordinate format that writes."""

    def write(self, design: Mapping[str, Any]) -> Union[list[TextFile], tuple[TextFile, ...]]:
        """The files of ``design``, a checked ``eeg-electrode-design/1`` given as a read-only mapping (its coordinates
        are in Ernie's native millimetres): a list or tuple of ``TextFile`` (those two types alone, not another
        sequence). The host checks the files' names before anything is written."""
        ...


# --- The values ------------------------------------------------------------------------------------------------------

_ARRAY_MEMBERS = ('__array__', '__array_interface__', '__array_struct__')  # how numpy reads an array of one dtype


def _numbers(value: Any, name: str, *, integer: bool) -> np.ndarray:
    """``value`` as an array of integers (``integer``) or of real numbers, not yet copied: ``TypeError`` for anything
    else, a boolean among numbers included, ``ValueError`` for a number that numpy cannot hold in 64 bits."""
    try:
        array = np.asarray(value)
    except ValueError:
        raise ValueError(f'{name} is a rectangular array') from None
    kind = numbers.Integral if integer else numbers.Real

    def number(item: Any) -> bool:
        if isinstance(item, np.ndarray) and item.ndim == 0:  # a 0-d array is read by its dtype, as numpy reads it
            return item.dtype.kind in ('iu' if integer else 'iuf') and item.dtype.itemsize <= 8
        return isinstance(item, kind) and not isinstance(item, (bool, np.bool_))

    refused = TypeError(f'{name} is an array of {"integers" if integer else "real numbers"}')
    if array.dtype.kind == 'O' and all(number(item) for item in array.flat):
        try:
            array = array.astype(np.int64 if integer else np.float64)
        except OverflowError:
            raise ValueError(f'{name} holds a number out of range') from None
    elif array.dtype.kind in 'iuf' and not any(hasattr(value, member) for member in _ARRAY_MEMBERS):
        # Nested sequences (a list, a tuple or any other), not an array of one type (an array-like of its own dtype is
        # read as numpy reads it): numpy makes a boolean among numbers 1 or 0 (the adversarial round of plan 0006,
        # T45; a ``UserList``, 1.0's whole-surface round, T12), so each member is read as it was given, as the host
        # reads a covariance's rows.
        try:
            items = np.asarray(value, dtype=object)
        except (ValueError, TypeError):
            raise refused from None
        if items.shape != array.shape or not all(number(item) for item in items.flat):
            raise refused
    if array.dtype.kind not in ('iu' if integer else 'iuf') or (array.dtype.kind == 'f' and array.dtype.itemsize > 8):
        raise refused
    return array


def _frozen(array: np.ndarray, dtype: type) -> np.ndarray:
    """A C-contiguous copy of ``array`` over an immutable buffer: read-only, and not to be made writable again."""
    converted: np.ndarray = np.ascontiguousarray(array, dtype=dtype)
    return np.frombuffer(converted.tobytes(), dtype=dtype).reshape(converted.shape)


def _floats(value: Any, name: str, ndim: int) -> np.ndarray:
    """``value`` as a frozen float64 array of ``ndim`` dimensions, every number finite."""
    array = _numbers(value, name, integer=False)
    if array.ndim != ndim:
        raise ValueError(f'{name} has {ndim} dimension{"s" if ndim > 1 else ""}')
    frozen = _frozen(array, np.float64)
    if not np.all(np.isfinite(frozen)):
        raise ValueError(f'{name} is finite')
    return frozen


def _indices(value: Any, name: str, length: int) -> np.ndarray:
    """``value`` as a frozen int64 vector of ``length`` nonnegative integers."""
    array = _numbers(value, name, integer=True)
    if array.shape != (length,):
        raise ValueError(f'{name} has one entry for each of the {length} points')
    frozen = _frozen(array, np.int64)
    if not np.array_equal(frozen, array) or (length and frozen.min() < 0):
        raise ValueError(f'{name} are nonnegative integers within 64 bits')
    return frozen


def _shape(array: np.ndarray, name: str, shape: tuple[int, ...]) -> None:
    if array.shape != shape:
        raise ValueError(f'{name} has shape {shape}, not {array.shape}')


def _weights(value: Any, name: str, count: int) -> np.ndarray:
    """Area weights as the kernels take them: one finite nonnegative weight a source, with a positive total."""
    weights = _floats(value, name, 1)
    _shape(weights, name, (count,))
    if np.any(weights < 0) or not np.any(weights > 0):
        raise ValueError(f'{name} are nonnegative, with a positive total')
    return weights


def _electrodes(xyz_mm: np.ndarray, name: str) -> int:
    count = xyz_mm.shape[0]
    if xyz_mm.shape[1:] != (3,) or not _ELECTRODES[0] <= count <= _ELECTRODES[1]:
        raise ValueError(f'{name} has one row of three coordinates for each of {_ELECTRODES[0]} to {_ELECTRODES[1]} '
                         f'electrodes')
    return count


def _real(value: Any, name: str) -> float:
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, numbers.Real):
        raise TypeError(f'{name} is a real number')
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise ValueError(f'{name} is finite')
    return number


def _json(value: Any, name: str) -> Any:
    """A JSON value, made immutable: an object a read-only mapping, an array a tuple."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f'{name} holds finite numbers only')
        return float(value)
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise TypeError(f'the keys in {name} are strings')
        return types.MappingProxyType({key: _json(item, name) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_json(item, name) for item in value)
    raise TypeError(f'{name} is JSON: None, a boolean, a number, a string, a list or a mapping')


def _set(value: Any, **members: Any) -> None:
    for name, member in members.items():
        object.__setattr__(value, name, member)


def _thawed(member: Any) -> Any:
    """A member as its constructor takes it: a read-only mapping as a dict (which pickles), all the way down."""
    if isinstance(member, types.MappingProxyType):
        return {key: _thawed(item) for key, item in member.items()}
    if isinstance(member, tuple):
        return tuple(_thawed(item) for item in member)
    return member


def _rebuild(kind: type, members: dict[str, Any]) -> Any:
    """A value made again from its members, through its checks (``_Value.__reduce__``)."""
    return kind(**members)


class _Value:
    """What the values share: a copy, a deep copy and a pickle are made again from the members through the
    constructor, so that they are checked and hold read-only copies, as the original does."""

    def __reduce__(self):
        return _rebuild, (type(self), {member.name: _thawed(getattr(self, member.name)) for member in fields(self)})


@dataclass(frozen=True, eq=False, kw_only=True)
class NoiseScene(_Value):
    """What a noise model's ``covariance`` receives: the K electrodes of one layout on Ernie, and what calibrates
    their noise. Arrays are float64 and read-only (the module's "Values").

    - ``xyz_mm`` (K, 3): the electrodes' evaluated positions, in the layout's order; K is 8 to 64 for a candidate and
      64 for the reference.
    - ``field`` (K, D): their fields from the D dictionary sources, in V/(A·m).
    - ``source_weights`` (D,): the dictionary sources' area weights, nonnegative with a positive total, not normalized.
    - ``variance_v2``: σ², the physical noise variance of one electrode in V², calibrated once at the standard64
      reference (its mean contrast signal power times 0.01, a 20 dB SNR) and the same for every layout.
    - ``source_moment_am``: the moment of a source dipole, in A·m (1e-8).
    - ``is_reference``: whether the scene is the standard64 reference's own.
    - ``reference_xyz_mm`` (64, 3) and ``reference_field`` (64, D): the standard64 reference, in every scene; in the
      reference's own they equal ``xyz_mm`` and ``field``.

    The built-in ``brain_background`` makes its covariance from the same inputs: ``field`` times ``source_moment_am``,
    weighted by ``source_weights`` divided by their sum, scaled at the reference.
    """
    xyz_mm: np.ndarray
    field: np.ndarray
    source_weights: np.ndarray
    variance_v2: float
    source_moment_am: float
    is_reference: bool
    reference_xyz_mm: np.ndarray
    reference_field: np.ndarray

    def __post_init__(self):
        xyz = _floats(self.xyz_mm, 'xyz_mm', 2)
        count = _electrodes(xyz, 'xyz_mm')
        field = _floats(self.field, 'field', 2)
        sources = field.shape[1]
        _shape(field, 'field', (count, sources))
        if sources < 1:
            raise ValueError('field has a column for each dictionary source')
        reference_xyz = _floats(self.reference_xyz_mm, 'reference_xyz_mm', 2)
        _shape(reference_xyz, 'reference_xyz_mm', (_REFERENCE_ELECTRODES, 3))
        reference_field = _floats(self.reference_field, 'reference_field', 2)
        _shape(reference_field, 'reference_field', (_REFERENCE_ELECTRODES, sources))
        variance, moment = _real(self.variance_v2, 'variance_v2'), _real(self.source_moment_am, 'source_moment_am')
        if variance <= 0:
            raise ValueError('variance_v2 is positive')
        if moment <= 0:
            raise ValueError('source_moment_am is positive')
        if type(self.is_reference) is not bool:
            raise TypeError('is_reference is a bool')
        if self.is_reference and not (np.array_equal(xyz, reference_xyz) and np.array_equal(field, reference_field)):
            raise ValueError("is_reference: the reference's own scene has the reference's coordinates and field")
        _set(self, xyz_mm=xyz, field=field, source_weights=_weights(self.source_weights, 'source_weights', sources),
             variance_v2=variance, source_moment_am=moment, reference_xyz_mm=reference_xyz,
             reference_field=reference_field)


@dataclass(frozen=True, eq=False, kw_only=True)
class EvaluatedLayout(_Value):
    """What a metric's ``compute`` receives: one evaluated layout of K electrodes on Ernie, its reference, its sources
    and its nominal scores. Arrays are float64 (``regions`` int64) and read-only (the module's "Values").

    - ``xyz_mm`` (K, 3) and ``regions`` (K,): the evaluated positions (a result's ``evaluated_xyz_mm``) and the
      zero-based region of each electrode (the design's ``region_indices``); K is 8 to 64.
    - ``field`` (K, D) and ``generation_field`` (K, G): their fields from the D dictionary sources and from the G
      generation sources, in V/(A·m).
    - ``reference_xyz_mm`` (64, 3), ``reference_field`` (64, D) and ``reference_generation_field`` (64, G): the
      standard64 reference.
    - ``source_xyz_mm`` (D, 3) and ``generation_xyz_mm`` (G, 3): the sources' positions; ``source_weights`` (D,) and
      ``generation_weights`` (G,): their area weights, nonnegative with a positive total, not normalized.
    - ``scores``: the result's ``nominal`` scores, a read-only mapping in the order of ``SCORES``, each a float;
      ``sensitivity_tail`` and ``localization_relative`` may be ``None``, as a result's reader allows.
    - ``noise_model``: the noise the scores were computed under, as a result's ``provenance.noise_model`` records it:
      ``'iid_equal_variance'``, or a read-only mapping.
    - ``seed``: a nonnegative integer of the metric's own for any random draw it makes, which the host derives.
    """
    SCORES: ClassVar[tuple[str, ...]] = (
        'field_relative', 'field_absolute', 'reference_field_absolute', 'sensitivity_tail', 'localization_relative',
        'median_mm', 'p90_mm', 'reference_median_mm', 'reference_p90_mm')
    NULLABLE_SCORES: ClassVar[tuple[str, ...]] = ('sensitivity_tail', 'localization_relative')

    xyz_mm: np.ndarray
    regions: np.ndarray
    field: np.ndarray
    generation_field: np.ndarray
    reference_xyz_mm: np.ndarray
    reference_field: np.ndarray
    reference_generation_field: np.ndarray
    source_xyz_mm: np.ndarray
    generation_xyz_mm: np.ndarray
    source_weights: np.ndarray
    generation_weights: np.ndarray
    scores: Mapping[str, Optional[float]]
    noise_model: Union[str, Mapping[str, Any]]
    seed: int

    def __post_init__(self):
        if isinstance(self.seed, (bool, np.bool_)) or not isinstance(self.seed, (int, np.integer)):
            raise TypeError('seed is an integer')
        if self.seed < 0:
            raise ValueError('seed is nonnegative')
        xyz = _floats(self.xyz_mm, 'xyz_mm', 2)
        count = _electrodes(xyz, 'xyz_mm')
        source_xyz = _floats(self.source_xyz_mm, 'source_xyz_mm', 2)
        generation_xyz = _floats(self.generation_xyz_mm, 'generation_xyz_mm', 2)
        sources, generation = len(source_xyz), len(generation_xyz)
        if sources < 1 or generation < 1:
            raise ValueError('source_xyz_mm and generation_xyz_mm each hold at least one source')
        _shape(source_xyz, 'source_xyz_mm', (sources, 3))
        _shape(generation_xyz, 'generation_xyz_mm', (generation, 3))
        arrays = {}
        for name, rows, columns in (('field', count, sources), ('generation_field', count, generation),
                                    ('reference_field', _REFERENCE_ELECTRODES, sources),
                                    ('reference_generation_field', _REFERENCE_ELECTRODES, generation),
                                    ('reference_xyz_mm', _REFERENCE_ELECTRODES, 3)):
            arrays[name] = _floats(getattr(self, name), name, 2)
            _shape(arrays[name], name, (rows, columns))
        _set(self, xyz_mm=xyz, regions=_indices(self.regions, 'regions', count), source_xyz_mm=source_xyz,
             generation_xyz_mm=generation_xyz, **arrays,
             source_weights=_weights(self.source_weights, 'source_weights', sources),
             generation_weights=_weights(self.generation_weights, 'generation_weights', generation),
             scores=self._scores(self.scores), noise_model=self._noise_model(self.noise_model), seed=int(self.seed))

    @classmethod
    def _scores(cls, value: Any) -> Mapping[str, Optional[float]]:
        if not isinstance(value, Mapping):
            raise TypeError('scores is a mapping')
        if set(value) != set(cls.SCORES):
            raise ValueError(f'scores holds exactly {", ".join(cls.SCORES)}')
        scores: dict[str, Optional[float]] = {}
        for name in cls.SCORES:
            if value[name] is None and name in cls.NULLABLE_SCORES:
                scores[name] = None
            else:
                scores[name] = _real(value[name], f'the score {name}')
        return types.MappingProxyType(scores)

    @staticmethod
    def _noise_model(value: Any) -> Union[str, Mapping[str, Any]]:
        if not isinstance(value, (str, Mapping)):
            raise TypeError('noise_model is a string or a mapping')
        return _json(value, 'noise_model')


@dataclass(frozen=True, eq=False, init=False)
class HeadPoints(_Value):
    """What a format's ``read`` returns: named points of one head, in one unit and one frame. ``xyz`` and each
    landmark are float64 and read-only, ``regions`` int64 (the module's "Values"). Its members are given by name;
    arrays may be given as any array-like (nested lists, for instance).

    - ``names``: a nonempty name for each point, in the points' order (a tuple once made).
    - ``xyz`` (N, 3): the points, in ``unit``.
    - ``unit``: one of ``UNITS``.
    - ``frame``: ``'ernie_native'``, Ernie's native frame, or ``'head'``, a head frame that its landmarks define and
      that the host registers onto Ernie.
    - ``landmarks``: in a head frame, the nasion and the two preauricular points of ``LANDMARKS``, each three
      coordinates in the same frame and unit, as a read-only mapping; ``None`` in Ernie's frame.
    - ``regions`` (N,): zero-based region indices, or ``None`` when the host is to assign regions.

    The host then converts the unit, registers, projects and checks spacing and regions as for its own imports.
    """
    UNITS: ClassVar[tuple[str, ...]] = ('mm', 'cm', 'm')
    FRAMES: ClassVar[tuple[str, ...]] = ('ernie_native', 'head')
    LANDMARKS: ClassVar[tuple[str, ...]] = ('NAS', 'LPA', 'RPA')

    names: tuple[str, ...]
    xyz: np.ndarray
    unit: str
    frame: str
    landmarks: Optional[Mapping[str, np.ndarray]] = None
    regions: Optional[np.ndarray] = None

    def __init__(self, *, names: Sequence[str], xyz: ArrayLike, unit: str, frame: str,
                 landmarks: Optional[Mapping[str, ArrayLike]] = None, regions: Optional[ArrayLike] = None) -> None:
        if isinstance(names, (str, bytes)) or not isinstance(names, Sequence) \
                or not all(isinstance(name, str) for name in names):
            raise TypeError('names is a sequence of strings')
        if not all(names):
            raise ValueError('names are nonempty')
        held = tuple(names)
        points = _floats(xyz, 'xyz', 2)
        if not held or points.shape != (len(held), 3):
            raise ValueError('xyz has one row of three coordinates for each name')
        if not isinstance(unit, str):
            raise TypeError('unit is a string')
        if unit not in self.UNITS:
            raise ValueError(f'unit is one of {", ".join(self.UNITS)}')
        if not isinstance(frame, str):
            raise TypeError('frame is a string')
        if frame not in self.FRAMES:
            raise ValueError(f'frame is one of {", ".join(self.FRAMES)}')
        marks: Optional[Mapping[str, np.ndarray]] = None
        if frame == 'head':
            if not isinstance(landmarks, Mapping):
                raise TypeError('landmarks, in a head frame, is a mapping')
            if set(landmarks) != set(self.LANDMARKS):
                raise ValueError(f'landmarks, in a head frame, are {", ".join(self.LANDMARKS)}')
            given = {}
            for mark in self.LANDMARKS:
                given[mark] = _floats(landmarks[mark], f'the landmark {mark}', 1)
                _shape(given[mark], f'the landmark {mark}', (3,))
            marks = types.MappingProxyType(given)
        elif landmarks is not None:
            raise ValueError("landmarks: Ernie's native frame has none")
        _set(self, names=held, xyz=points, unit=unit, frame=frame, landmarks=marks,
             regions=None if regions is None else _indices(regions, 'regions', len(held)))


@dataclass(frozen=True)
class TextFile(_Value):
    """A text file a format reads or writes: ``name``, its file name, and ``text``, its content as text (the host
    decodes and encodes the bytes). The host checks the names a writer returns before anything is written. Two text
    files with the same name and text are equal."""
    name: str
    text: str

    def __post_init__(self):
        if not isinstance(self.name, str) or not isinstance(self.text, str):
            raise TypeError('a text file has a name and a text, both strings')
