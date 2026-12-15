"""The design-evaluation identity and request key: Node's ``runtime/scientific-context.mjs``, statement by statement.

``request_key(request, identity)`` is ``sha256(JSON.stringify({request, identity}))``. ``design_context`` returns
the identity, the surface-admission pointer and that key for a request; under the frozen Node host's rules
(``tests/service/key_parity_support.frozen_node_rules``) with the bytes Node's ``DesignEvaluationService.context``
gives on the same root with the same interpreter string. The identity is a plain dict built in Node's member order,
so ``jsjson.stringify`` writes Node's text.

The identity under the service's own rules (phase 4, slice 14): ``{schema: 'design-evaluation-cache/2', code, data,
threads: 1, runtime}``. The rows that are not package data, which Node's ``digests`` held, are none under these
rules, and the member left with its version; the Node host's rules keep ``design-evaluation-cache/1`` and
``digests`` (``DataRules.digests_member``), and the interpreter string as ``python``.

Rules that kept the keys equal to Node's (design 0001 phase 2 plan, section 4), which the reading of the pointers
and the checks still follow:

- raw pointer strings (``p.path``, ``config.mesh_path``, ``manifest.source_inputs`` ...) are digest keys
  verbatim; the paths Node builds use ``nodepath`` (B7);
- pointers are read at ``nodepath.join(root, x)`` without a containment check, and digests go through
  ``InputIntegrity`` (B8), all files at once as Node's ``Promise.all`` (``InputIntegrity.digest_all``);
- failures carry Node's code (``ENOENT``, ``EISDIR``, ``ERR_INVALID_ARG_TYPE`` ...) or message: only a missing
  optional pointer (``ENOENT``) is tolerated, and a pointer that is a directory or not JSON fails as in Node;
- only the JavaScript truthiness of ``conductivity_scenario``, ``head_id``, ``robustness`` and ``data_prior``
  is read, and the names are checked with ``re.fullmatch`` (JavaScript's ``$`` is the end of the text) (B12);
- the managed-runtime rows are added only when ``python`` is exactly ``nodepath.join(root, runtime, 'bin/python')``,
  and directory listings are filtered and sorted as Node's (B6);
- ``python`` is ``RuntimeConfig.native_python``, never the service's own interpreter (B5).

Personal heads (plan 0005 slice 14, Python only): a ``head_id`` that is a personal head id (``personal-`` and 12
hexadecimal digits) names a head of the workspace, not of R. Its package files and table enter the identity as
``workspace:heads/<id>/results/v2/heads/<id>/...`` rows, where an R head's rows sit; its worker is
``personal_head_evaluation``, which loads the head from the workspace. ``design_context`` takes the workspace's
resolver (``personal``, a ``jobs.personal_heads.PersonalHeadDirectory``); without one, or for a head that is not a
ready head of that workspace, it refuses with ``该个人头模不在此工作区或尚未构建完成``. Every other request keeps its
rows, their order and its key.

Searches on another head (plan 0005 slice 15, Python only): ``head_rows`` (a head's package and table rows, as above)
and ``interpreter_rows`` (the runtime rows of an interpreter) are the parts of ``design_context`` that the identity of
a radius search on another head (``jobs.head_search.head_search_identity``) shares.

The code (phase 4 plan, slice 5; design 0003, section 1). An identity names its code in one member, ``code``:
``{module name: sha256}`` over the import closure of the worker that computes, read from the manifest of the
workers in the code tree C (``eeglayoutlab/workers/closures.json``, ``eeglayoutlab.workers.closure``; C is the
root's ``src`` when the root holds the package) and hashed from the files there that the worker imports. No list
of code files is kept by hand. The resources the closure's modules declare they read (``RESOURCES``: the FEM
configuration, the conductivity scenarios, the region atlas and its definition, the channel mapping) follow them in
``code`` as ``eeglayoutlab/resources/<name>`` (slice 13, step 3), in every key of that worker whether a request uses
them or not; they were rows of ``digests``, ``inputs`` or ``region_files`` before, members that slice 14 removed.
``CODE_RULES`` says where code enters; the Node host named code files among its rows instead, and the comparisons
with its recorded answers put its rules there
(``tests/service/key_parity_support.frozen_node_rules``). ``runtime`` (``fingerprint.runtime_identity``) enters on
macOS too, which Node's did not. Every identity schema and version string changed together in slice 14 (the plan's
rule 5): ``DESIGN_CACHE_SCHEMA`` here, and those of the editor, the radius search and signal simulation.

The data (phase 4 plan, slice 9; design 0003, section 2). An identity names its data in one member, ``data``:
``{package name: content_sha256}``, sorted by name, over the data packages its rows are files of
(``jobs.data_packages``: ``base``, the nominal scalp-node table when the root has one, the table of a request's
conductivity scenario, the head a request names; a personal head is ``head-personal-<id>``, read from its folder).
A row that is a file of a package left ``digests``, which kept what was not package data: the configurations and
the atlas of a data prior, until they entered ``code`` (slice 13, step 3); with nothing left in it, ``digests`` left
the identity in slice 14. The pointers are read as before and every check of a pointer against the file it names
is made as before, with the digest the package gives for that file; a pointer that names
a file its package does not hold is refused (``data_packages.OUTSIDE``), since the key would not name those bytes.
(In a root that can only happen for ``base``, whose files are a list: a table or a head there is whatever its
pointer names. In the store every package is a list.)
``DATA_RULES`` says how data enters, as ``CODE_RULES`` does for the code: the Node host hashed each file as a row,
and the comparisons with its recorded answers put that rule there (``key_parity_support.frozen_node_rules``).
"""
from __future__ import annotations

import math
import re
import sys
from typing import Any, NamedTuple, Optional

from ..compat.jsvalues import UNDEFINED, js_truthy
from ..schemas import jsjson
from . import launch, nodefs, nodepath
from .fingerprint import runtime_identity
from .runtime import NATIVE_RUNTIME_RELATIVE, TABLE_RUNTIME_RELATIVE, installed_environment

__all__ = [
    'FEM_CONFIG', 'MANIFEST_ERROR', 'CodeRules', 'CODE_RULES', 'closure_files',
    'Rows', 'DataRules', 'DATA_RULES', 'RuntimeRules', 'RUNTIME_RULES',
    'code_digests', 'RadiusInputs', 'fixed_radius_inputs', 'DESIGN_CACHE_SCHEMA', 'CLOSURE_ROOTS',
    'IdentityError', 'JSTypeError', 'DesignContext',
    'js_truthy', 'to_number', 'request_key', '_environment_rows', 'design_context', 'head_rows', 'head_table_row',
    'interpreter_rows',
]

# The FEM configuration of the frozen head, a resource of the package: the identity reads where the mesh and the
# scalp mapping are from it. Its digest is in ``code``, where the workers that read it declare it.
FEM_CONFIG = 'configs/ernie_fem_point_pilot.json'
# The second half is for a checkout: there the command reads and writes the checkout's own ``src``. The installed
# form, whose code is the installed package (phase 4, slice 13, step 4), is repaired by installing again.
MANIFEST_ERROR = ('科学代码清单缺失或无效，请重新安装；源码检出可在其根目录运行 '
                  'PYTHONPATH=src python -m eeglayoutlab.workers.closure --write')


def closure_files(root: str, *workers: str) -> dict[str, str]:
    """``{module name: file}`` of the recorded import closures of ``workers`` in the code tree C of the root
    (``launch.code_tree``), sorted by module name: what those workers import of this project
    (``eeglayoutlab.workers.closure``). A file is named relative to the root (``src/...``) when C is the root's
    ``src``, else as a ``code:`` row of C (``integrity.CODE_PREFIX``). Raises ``IdentityError(MANIFEST_ERROR)`` when
    C has no valid manifest or it does not name a worker."""
    from ..adapters import resources
    from .integrity import CODE_PREFIX  # here: integrity imports this module
    # Here, not at the top: importing the package ``workers`` stops a process whose environment names another code
    # tree (the check of a worker), and a process that only reads the packages (``data_packages``) is no worker.
    from ..workers import closure as worker_closure

    source = launch.code_tree(root)
    prefix = f'{launch.SOURCE}/' if resources.holds_code(nodepath.resolve(root)) else CODE_PREFIX
    files: dict[str, str] = {}
    try:
        for worker in workers:
            files.update(worker_closure.files(worker, source))
    except (OSError, ValueError) as error:
        raise IdentityError(MANIFEST_ERROR) from error
    return {module: f'{prefix}{files[module]}' for module in sorted(files)}


def code_digests(root: str, *workers: str, inputs: Any = None) -> dict[str, str]:
    """The code identity of ``workers``: ``{module name: sha256 of its file in C}``, sorted by module name.
    With ``inputs`` (an ``InputIntegrity`` of the root) the files are hashed as its other rows are, inside the root
    and memoized; without, as raw bytes with links followed, as the radius identity reads its files. A module of the
    manifest without a file fails as a missing input does."""
    files = closure_files(root, *workers)
    if inputs is not None:
        digests = inputs.digest_all(list(files.values()))
        return {module: digests[path] for module, path in files.items()}
    from .records import read_file  # here: records imports this module

    import hashlib

    from .integrity import CODE_PREFIX

    def where(path: str) -> str:
        return (nodepath.join(launch.code_tree(root), path[len(CODE_PREFIX):]) if path.startswith(CODE_PREFIX)
                else nodepath.join(root, path))

    return {module: hashlib.sha256(read_file(where(path))).hexdigest() for module, path in files.items()}


class RadiusInputs(dict):
    """What every radius identity of a root has, whatever the request, beside its code: as ``data`` the data
    packages every search reads (``{'base': content_sha256}``; ``None`` under a rule that names none). The dict
    itself is empty: it held the digests of the fixed input files of the member ``inputs``, which phase 4, slice 13,
    step 3 emptied and slice 14 removed."""

    data: Optional[dict[str, str]] = None


def fixed_radius_inputs(root: str) -> RadiusInputs:
    """What every radius identity of the root has whatever the request: the data packages every search reads as
    ``.data`` (``DataRules.radius``: the base package, whose files the bank and admission pointers are and name); the
    resources a search reads are in its ``code``. They are the same for every request, so a listing reads them once
    for all its records, as it reads the code."""
    fixed = RadiusInputs()
    fixed.data = DATA_RULES.radius(root)
    return fixed


def radius_data(fixed: Any, *more: Optional[dict[str, str]]) -> Optional[dict[str, str]]:
    """The ``data`` member of a radius identity: the packages of ``fixed`` (a ``RadiusInputs``; a plain dict, which
    a caller with its own code identity gives, names none) and of ``more`` (the heads of a head or joint search),
    sorted by name; ``None`` when no rule in force names a package."""
    named = [data for data in (getattr(fixed, 'data', None), *more) if data is not None]
    if not named:
        return None
    merged = {name: digest for data in named for name, digest in data.items()}
    return {name: merged[name] for name in sorted(merged)}


class CodeRules:
    """Where code enters an identity under the service's own rules: as the member ``code``, the import closure of
    the worker that computes with the resources its modules declare (``closure``), and nowhere among the data rows.

    The tuples are the places where the Node host's identities held code files and the data files beside them among
    their rows, each empty here: the configurations and the atlas that sat there are in ``code`` since phase 4,
    slice 13, step 3. ``frozen_node_rules`` replaces this object with the host's lists and no ``code`` member, for
    the comparisons with its recorded answers; nothing else reads them."""

    design_workflow: tuple[str, ...] = ()   # before the bank pointer
    design_code: tuple[str, ...] = ()       # after the surface-admission rows
    design_config: tuple[str, ...] = ()     # after them: the FEM configuration
    scenario: tuple[str, ...] = ()          # with a conductivity scenario: the scenarios' configuration
    personal_head: tuple[str, ...] = ()     # after a personal head's rows
    robustness: tuple[str, ...] = ()        # with a robustness protocol
    data_prior: tuple[str, ...] = ()        # with a data prior: its code and the atlas it weighs regions by
    reception_workflow: tuple[str, ...] = ()     # reception v1, before the bank pointer
    reception_code: tuple[str, ...] = ()         # reception v1, after the bank files
    reception_v2: tuple[str, ...] = ()           # reception v2's code rows
    atlas: tuple[str, ...] = ()                  # reception v2 with a region definition: the atlas and its definition

    def closure(self, root: str, inputs: Any, *workers: str) -> Optional[dict[str, str]]:
        """The ``code`` member of an identity whose workers are ``workers``; ``None`` gives the identity none."""
        return code_digests(root, *workers, inputs=inputs)

    def editor(self, identity: dict, root: str, inputs: Any, script: str) -> None:
        """What an edit adds to the design identity it is built on: its own worker's closure in place of the
        design worker's."""
        module = launch.module(script)
        worker = module.rsplit('.', 1)[1] if module is not None else 'electrode_editor'
        identity['code'] = code_digests(root, worker, inputs=inputs)


CODE_RULES = CodeRules()


class RuntimeRules:
    """How the runtime enters an identity under the service's own rules (phase 4, slice 10; design 0003, sections
    3 and 4): as the member ``runtime``, ``{platform, distributions}`` of the interpreter that computes
    (``fingerprint.runtime_identity``), and in no other way: no row of the interpreter's prefix, and no member
    ``python``, so that no absolute path is in a key.

    ``frozen_node_rules`` replaces this object with the host's rule (the interpreter string as ``python``, the rows
    of a managed or installed interpreter, the fingerprint), for the comparisons with its recorded answers."""

    python_member = False   # whether an evaluation's identity has the interpreter string as ``python``
    inspector = False       # whether version 2 of signal simulation runs the inspector for its runtime digest

    def rows(self, root: str, python: str, prefix: Optional[str] = None,
             package_file: Optional[str] = None) -> list[str]:
        """The rows of ``digests`` that identify the interpreter: none."""
        return []

    def runtime(self, python: str, root: str, fem: bool) -> Any:
        return runtime_identity(python, root, fem)


RUNTIME_RULES = RuntimeRules()


class Rows:
    """The rows of an identity in their order. Each is a digest key; a row that is a file of a data package also has
    the package's name and the file's path in the directory that holds the package (the root, or ``where[name]``
    for a personal head, whose keys carry a prefix that is no part of the path)."""

    def __init__(self) -> None:
        self.items: list[tuple[Optional[str], Any, Any]] = []  # (package or None, path in its directory, key)
        self.where: dict[str, str] = {}

    def plain(self, *keys: Any) -> None:
        """Rows that are not package data."""
        self.items += [(None, key, key) for key in keys]

    def package(self, name: str, *keys: Any, prefix: str = '', directory: Optional[str] = None) -> None:
        """Rows that are files of package ``name``."""
        self.items += [(name, key[len(prefix):] if prefix and isinstance(key, str) else key, key) for key in keys]
        if directory is not None:
            self.where[name] = directory

    def keys(self) -> list[Any]:
        return [key for _, _, key in self.items]


class DataRules:
    """How data enters an identity under the service's own rules: the packages its rows are files of, in the member
    ``data``. The rows that are not package data are none under these rules, and since phase 4, slice 14 no identity
    has a member for them (``digests_member``): the design and reception v1 identities and the ``head`` and
    ``shared_heads`` of a head or joint search lost their ``digests``.

    ``frozen_node_rules`` replaces this object with the host's rule (every row hashed as a file and kept in
    ``digests``, no ``data`` member), for the comparisons with its recorded answers."""

    digests_member = False  # whether an identity keeps its rows that are not package data as the member ``digests``

    def digests(self, root: str, inputs: Any, rows: Rows) -> tuple[dict[str, str], Optional[dict[str, str]], dict]:
        """``(digests, data, found)`` of ``rows``: the digests of the rows that are not package data, as ``inputs``
        (an ``InputIntegrity``) hashes them, in their order; ``{package name: content_sha256}`` sorted by name; and
        the digest of every row by its key, for the checks of a pointer against the file it names. A package is
        identified where it is (``data_packages.from_root``), and a row that names no file of its package is
        refused. Raises ``DataPackageError`` (an ``IdentityError``) and what ``inputs`` raises."""
        from . import data_packages  # here: data_packages imports this module

        packages: dict[str, dict[str, str]] = {}
        data: dict[str, str] = {}
        found: dict[Any, str] = {}
        for name, path, key in rows.items:
            if name is None:
                continue
            if name not in packages:
                # A personal head is read from its folder; any other package where it is (the root or the store).
                package = (data_packages.from_root(rows.where[name], name) if name in rows.where
                           else data_packages.locations(root).identify(name))
                if package is None:  # the nominal table's pointer was there when its rows were read
                    raise data_packages.DataPackageError(data_packages.NOT_THERE.format(name), name)
                packages[name], data[name] = package.digests(), package.content_sha256
            if not isinstance(path, str) or path not in packages[name]:
                raise data_packages.DataPackageError(data_packages.OUTSIDE.format(name, _js_string(path)), name)
            found[key] = packages[name][path]
        digests = inputs.digest_all([_path(key) for name, _, key in rows.items if name is None])
        found.update(digests)
        return digests, {name: data[name] for name in sorted(data)}, found

    def radius(self, root: str) -> Optional[dict[str, str]]:
        """The data packages every radius search of ``root`` reads: ``{'base': content_sha256}``. The bank and
        admission pointers are read, and each must be, and name, files of the package (``OUTSIDE`` otherwise): the
        worker reads the bank, the candidates, the report and the mask through them. A pointer that is not there
        fails as a missing file, as it did when it was hashed as an input."""
        from ..data import catalog
        from . import data_packages  # here: data_packages imports this module

        pointer, admission = _read_json(root, _BANK_POINTER), _read_json(root, _ADMISSION_POINTER)
        package = data_packages.locations(root).identify(catalog.BASE)
        files = package.digests()
        for path in (_BANK_POINTER, _member(pointer, 'path'), _member(pointer, 'candidates'),
                     _member(pointer, 'report'), _ADMISSION_POINTER, _member(admission, 'path')):
            if not isinstance(path, str) or path not in files:
                raise data_packages.DataPackageError(data_packages.OUTSIDE.format(catalog.BASE, _js_string(path)),
                                                     catalog.BASE)
        return {catalog.BASE: package.content_sha256}

    def file_digest(self, inputs: Any, path: Any) -> Any:
        """The digest of the file ``path`` of the base package of ``inputs.root``, for the check of a radius
        result's recorded inputs (``InputIntegrity.verify``): what the package has for it, or ``None`` when the
        package holds no such file (the check then fails, as it does for other bytes)."""
        from ..data import catalog
        from . import data_packages  # here: data_packages imports this module

        package = data_packages.locations(inputs.root).identify(catalog.BASE)
        return package.digests().get(path) if isinstance(path, str) else None


DATA_RULES = DataRules()

# Read when an identity is formed: the comparisons with the Node host put its version back (``frozen_node_rules``).
DESIGN_CACHE_SCHEMA = 'design-evaluation-cache/2'
# The identity of an evaluation whose request selects a plugin (plan 0006, slices 6 and 7).
PLUGIN_CACHE_SCHEMA = 'design-evaluation-cache/3'
_BANK_POINTER = 'results/v2/current_multiregion_bank.json'
_ADMISSION_POINTER = 'results/v2/current_surface_admissibility.json'
_TABLE_POINTER = 'results/v2/current_scalp_node_table.json'
_HEAD_PACKAGE_FILES = ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz', 'table.json')
# JavaScript's "." matches anything but a line terminator; its "$" (without the m flag) is the end of the text.
_JS_DOT = '[^\n\r\u2028\u2029]'
_SCENARIO_NAME = re.compile('[a-z0-9]+(?:[_.][a-z0-9]+)*')
_HEAD_ID = re.compile('[a-z0-9]+(?:[_-][a-z0-9]+)*')
_NATIVE_DIST_INFO = re.compile(f'(simnibs|cortech|numpy|scipy)-{_JS_DOT}*\\.dist-info')
_TABLE_DIST_INFO = re.compile(f'(cortech|llvmlite|nibabel|numba|numpy|scipy)-{_JS_DOT}*\\.dist-info')
_ENV_EGG_INFO = re.compile(f'llvmlite-{_JS_DOT}*\\.egg-info')
_SPEC_NAME = re.compile(r'[^\s<>=!~]+')
# Phase 3, decision U16: the numerical closure of conda-meta records in an installed prefix (never eeglayoutlab's
# own record or service-only packages).
CLOSURE_ROOTS = (
    'python', 'numpy', 'scipy', 'numba', 'llvmlite', 'nibabel', 'cortech',
    'libblas', 'libcblas', 'liblapack', 'libopenblas', 'blas', 'mkl', 'blis', 'threadpoolctl',
)
# The application's own record, under the distribution's name and under the one it had until 0.4.0: these rows are
# the rule of 0.3 and earlier (``frozen_node_rules`` and the recipe's run test read them), whose environments may
# hold either.
_CLOSURE_EXCLUDED = ('eeglayoutlab', 'compact-eeg')


class IdentityError(ValueError):
    """A scientific identity that cannot be formed; the message is Node's, verbatim."""


class JSTypeError(TypeError):
    """The ``TypeError`` V8 throws for the same input (a member of ``null``, an object without a string form);
    the message is V8's, verbatim."""


class DesignContext(NamedTuple):
    identity: dict
    admission: Any
    key: str


def _same(a: Any, b: Any) -> bool:
    """``a === b`` for parsed JSON values: no coercion, objects by identity."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if jsjson.is_number(a) and jsjson.is_number(b):
        return a == b
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return a is b


def _member(value: Any, key: str) -> Any:
    """``value.key`` on parsed JSON: ``UNDEFINED`` for an absent member; ``null`` and ``undefined`` throw."""
    if value is None or value is UNDEFINED:
        raise JSTypeError(f"Cannot read properties of {'null' if value is None else 'undefined'} (reading '{key}')")
    if isinstance(value, dict):
        return value.get(key, UNDEFINED)
    return UNDEFINED


def _option(request: Any, key: str) -> Any:
    """``request?.key``."""
    if isinstance(request, dict):
        return request.get(key, UNDEFINED)
    return UNDEFINED


def _js_string(value: Any) -> str:
    """``String(value)`` for parsed JSON, as a template literal or ``RegExp.prototype.test`` converts it.

    An object converts through ``toString`` and then ``valueOf``. A parsed object with its own ``toString``
    member (a JSON value, never a function) skips it, and ``Object.prototype.valueOf`` returns the object, so V8
    throws; otherwise ``Object.prototype.toString`` gives ``[object Object]``.
    """
    if isinstance(value, str):
        return value
    if value is True:
        return 'true'
    if value is False:
        return 'false'
    if value is None:
        return 'null'
    if value is UNDEFINED:
        return 'undefined'
    if jsjson.is_number(value):
        number = jsjson.to_number(value)
        if math.isnan(number):
            return 'NaN'
        if math.isinf(number):
            return 'Infinity' if number > 0 else '-Infinity'
        return jsjson.number_to_string(number)
    if isinstance(value, (list, tuple)):
        return ','.join(_join_leaves(value))
    if isinstance(value, dict) and 'toString' in value:
        raise JSTypeError('Cannot convert object to primitive value')
    return '[object Object]'


_END = object()


def _join_leaves(value: list) -> list[str]:
    """The parts ``Array.prototype.join`` writes for ``value``, without recursion (V8 joins nested arrays thousands
    of levels deep). A nested array writes its own items, so the result is the leaves in order; an empty array is
    one empty part, and ``null`` and ``undefined`` are empty parts as well."""
    parts: list[str] = []
    stack = [iter(value)]
    while stack:
        item = next(stack[-1], _END)
        if item is _END:
            stack.pop()
        elif isinstance(item, (list, tuple)) and item:
            stack.append(iter(item))
        elif isinstance(item, (list, tuple)) or item is None or item is UNDEFINED:
            parts.append('')
        else:
            parts.append(_js_string(item))
    return parts


_DECIMAL = re.compile(r'[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)')
_RADIX = re.compile(r'0([xXoObB])([0-9a-fA-F]+)')


def _string_to_number(text: str) -> float:
    """ECMA-262 StringToNumber: JavaScript's whitespace trimmed, ``''`` is 0, ``0x``/``0o``/``0b`` literals without
    a sign, decimal literals with ASCII digits and ``Infinity``; anything else is ``NaN``."""
    s = jsjson.js_trim(text)
    if not s:
        return 0.0
    radix = _RADIX.fullmatch(s)
    if radix:
        try:
            return jsjson.to_number(int(radix.group(2), {'x': 16, 'o': 8, 'b': 2}[radix.group(1).lower()]))
        except ValueError:
            return math.nan
    if not _DECIMAL.fullmatch(s):
        return math.nan
    if s.endswith('Infinity'):
        return -math.inf if s.startswith('-') else math.inf
    return float(s)


def to_number(value: Any) -> float:
    """``Number(value)`` for parsed JSON (``ToNumber``, as ``v * 1000`` applies it): ``null`` is 0, a string goes
    through StringToNumber, an array through its ``join``; an object is ``NaN``, or V8's ``TypeError`` when it has
    its own ``toString`` member (a JSON value, never a function)."""
    if value is UNDEFINED:
        return math.nan
    if value is None or value is False:
        return 0.0
    if value is True:
        return 1.0
    if jsjson.is_number(value):
        return jsjson.to_number(value)
    if isinstance(value, (str, list)):
        return _string_to_number(_js_string(value))
    if isinstance(value, dict) and 'toString' in value:
        raise JSTypeError('Cannot convert object to primitive value')
    return math.nan


def _path(value: Any) -> Any:
    """A raw pointer member as Node passes it to ``path`` functions; ``undefined`` becomes ``None`` (a TypeError there)."""
    return None if value is UNDEFINED else value


def _read_json(root: str, relative: Any) -> Any:
    """``JSON.parse(await readFile(join(root, relative), 'utf8'))``: text that is not JSON raises
    ``jsjson.JSONSyntaxError`` where Node throws a ``SyntaxError``."""
    from . import data_packages  # here: data_packages imports this module

    return jsjson.parse(nodefs.decode(nodefs.read_file(data_packages.path(root, _path(relative)))))


def request_key(request: Any, identity: Any) -> str:
    """``sha256(JSON.stringify({request, identity}))``, with ``request`` first."""
    return jsjson.sha256_hex({'request': request, 'identity': identity})


def _runtime_rows(root: str, runtime_root: str, python: str, dist_info: re.Pattern, simnibs: bool) -> list[str]:
    rows = [nodepath.relative(root, python)]
    metadata = nodepath.join(runtime_root, 'conda-meta')
    for name in nodepath.js_sort(n for n in nodefs.readdir(nodepath.join(root, metadata)) if n.endswith('.json')):
        rows.append(nodepath.join(metadata, name))
    site = nodepath.join(runtime_root, 'lib/python3.11/site-packages')
    for name in nodepath.js_sort(n for n in nodefs.readdir(nodepath.join(root, site)) if dist_info.fullmatch(n)):
        rows.append(nodepath.join(site, name, 'METADATA'))
    if simnibs:
        rows += [nodepath.join(site, 'simnibs/simulation/fem.py'), nodepath.join(site, 'simnibs/mesh_tools/mesh_io.py')]
    return rows


def _spec_package_name(spec: Any) -> Optional[str]:
    if not isinstance(spec, str):
        return None
    tail = spec.split('::', 1)[-1].strip()
    match = _SPEC_NAME.match(tail)
    return match.group(0) if match is not None else None


def _closure_conda_records(environment: str) -> list[str]:
    """``conda-meta/<name>.json`` records of the numerical closure (U16), sorted with ``nodepath.js_sort``."""
    meta_dir = nodepath.join(environment, 'conda-meta')
    by_name: dict[str, list[tuple[str, list[str]]]] = {}
    for filename in (n for n in nodefs.readdir(meta_dir) if n.endswith('.json')):
        record = jsjson.parse(nodefs.decode(nodefs.read_file(nodepath.join(meta_dir, filename))))
        pkg = record.get('name') if isinstance(record, dict) else None
        if not isinstance(pkg, str) or not pkg or pkg in _CLOSURE_EXCLUDED:
            continue
        raw_depends = record.get('depends') if isinstance(record, dict) else None
        deps = [dep for item in (raw_depends if isinstance(raw_depends, list) else ())
                if (dep := _spec_package_name(item)) is not None]
        by_name.setdefault(pkg, []).append((filename, deps))
    queue = [pkg for pkg in CLOSURE_ROOTS if pkg in by_name]
    visited = set(queue)
    selected: list[str] = []
    index = 0
    while index < len(queue):
        pkg = queue[index]
        index += 1
        for filename, deps in by_name.get(pkg, ()):
            selected.append(filename)
            for dep in deps:
                if dep not in visited and dep not in _CLOSURE_EXCLUDED and dep in by_name:
                    visited.add(dep)
                    queue.append(dep)
    return [f'environment:conda-meta/{name}' for name in nodepath.js_sort(selected)]


def _environment_rows(prefix: str, python: Optional[str] = None, *,
                      python_version: Optional[str] = None) -> list[str]:
    """Environment identity rows in the installed form (design 0002, change 3; phase 3 slice 3):

    - ``environment:bin/python``;
    - ``environment:conda-meta/<name>.json`` for the numerical closure only (U16), sorted with ``nodepath.js_sort``;
    - ``environment:lib/pythonX.Y/site-packages/<dist>/METADATA`` for cortech, nibabel, numba, numpy and scipy,
      and llvmlite's ``*.egg-info/PKG-INFO`` (or ``METADATA`` if packaged as dist-info), using the running
      interpreter's ``X.Y`` version rather than a literal ``python3.11``.
    """
    _ = python
    real_prefix = nodefs.realpath_sync(nodepath.resolve(prefix))
    rows = ['environment:bin/python', *_closure_conda_records(real_prefix)]
    version = python_version or f'{sys.version_info.major}.{sys.version_info.minor}'
    site = f'lib/python{version}/site-packages'
    entries = nodefs.readdir(nodepath.join(real_prefix, site))
    for name in nodepath.js_sort(n for n in entries if _TABLE_DIST_INFO.fullmatch(n)):
        rows.append(f'environment:{site}/{name}/METADATA')
    for name in nodepath.js_sort(n for n in entries if _ENV_EGG_INFO.fullmatch(n)):
        rows.append(f'environment:{site}/{name}/PKG-INFO')
    return rows


def head_rows(root: str, head_id: Any, personal: Any = None) -> tuple[list[Any], Any, str]:
    """``(rows, head_table, prefix)`` of a truthy ``head_id``: the head package's files and its table's manifest,
    index and rows, read from its ``table.json`` (an R head under ``root``; a personal head, through ``personal``, a
    ``PersonalHeadDirectory``, as ``workspace:heads/<id>/...`` rows with ``prefix`` ``workspace:heads/<id>/``).
    Raises ``IdentityError``: ``头模编号无效``, ``该头模或其头皮节点表尚未预计算`` for an R head without a table, and
    ``NOT_READY`` for a personal head that is not a ready head of that workspace or whose table leaves its folder."""
    if not _HEAD_ID.fullmatch(_js_string(head_id)):
        raise IdentityError('头模编号无效')
    from .personal_heads import NOT_READY, is_personal
    head = f'results/v2/heads/{_js_string(head_id)}'
    prefix = ''
    if is_personal(head_id):
        # A personal head: its package and table are read from W/heads/<id> and named relative to W.
        if personal is None:
            raise IdentityError(NOT_READY)
        base = personal.directory(head_id)
        prefix = f'workspace:heads/{head_id}/'
        try:
            head_table = _read_json(base, nodepath.join(head, 'table.json'))
        except FileNotFoundError:
            raise IdentityError(NOT_READY) from None
        manifest = _member(head_table, 'manifest_path')
        # The table stays inside the head's own folder.
        if (not isinstance(manifest, str) or not manifest.startswith(f'{head}/table/')
                or any(part in ('', '.', '..') for part in manifest.split('/'))):
            raise IdentityError(NOT_READY)
    else:
        try:
            head_table = _read_json(root, nodepath.join(head, 'table.json'))
        except FileNotFoundError:
            raise IdentityError('该头模或其头皮节点表尚未预计算') from None
    directory = nodepath.dirname(_path(_member(head_table, 'manifest_path')))
    rows: list[Any] = [f'{prefix}{head}/{name}' for name in _HEAD_PACKAGE_FILES]
    rows += [head_table_row(head_table, prefix),
             prefix + nodepath.join(directory, 'index.npz'), prefix + nodepath.join(directory, 'rows.npy')]
    return rows, head_table, prefix


def head_table_row(head_table: Any, prefix: str) -> Any:
    """The digest row of a head table's manifest: its ``manifest_path``, after ``prefix`` for a personal head."""
    return prefix + _path(_member(head_table, 'manifest_path')) if prefix else _member(head_table, 'manifest_path')


def interpreter_rows(root: str, python: str, prefix: Optional[str] = None,
                     package_file: Optional[str] = None) -> list[str]:
    """The rows that identify the interpreter ``python``: the managed native runtime's (SimNIBS) or the Linux table
    runtime's when ``python`` is exactly ``nodepath.join(root, runtime, 'bin/python')``, the installed environment's
    (``_environment_rows``) when it is that environment's interpreter, else none."""
    if python == nodepath.join(root, NATIVE_RUNTIME_RELATIVE, 'bin/python'):
        return _runtime_rows(root, NATIVE_RUNTIME_RELATIVE, python, _NATIVE_DIST_INFO, simnibs=True)
    if python == nodepath.join(root, TABLE_RUNTIME_RELATIVE, 'bin/python'):
        # The Linux table runtime has no SimNIBS; its conda records and the projection packages identify it.
        return _runtime_rows(root, TABLE_RUNTIME_RELATIVE, python, _TABLE_DIST_INFO, simnibs=False)
    environment = installed_environment(root, prefix=prefix, package_file=package_file)
    if environment is not None and python == nodepath.join(environment, 'bin/python'):
        return _environment_rows(environment, python)
    return []


def design_context(root: str, python: str, inputs: Any, request: Any, *,
                   prefix: Optional[str] = None, package_file: Optional[str] = None,
                   personal: Any = None, extensions: Optional[dict] = None) -> DesignContext:
    """``scientificContext({root, python, inputs}, request)``: the shared frozen-model identity.

    ``root`` is the configured root string (``RuntimeConfig.repository_root``), ``python`` the native
    interpreter string (``RuntimeConfig.native_python``) and ``inputs`` an ``InputIntegrity`` of that root.
    The identity is the module docstring's. Under the Node host's rules (``frozen_node_rules``) it preserves Node's
    file order in a checkout, so the serialized identity and key are Node's, and in the installed form (U17) adds
    ``_environment_rows`` when ``python`` is the environment's own interpreter. ``personal`` is the
    workspace's ``PersonalHeadDirectory`` (plan 0005 slice 14; ``inputs`` then resolves its ``workspace:`` rows).
    ``extensions``: the entries of the plugins the request selects (``jobs.extensions.Selected.extensions``; plan 0006,
    slice 7), which make the identity ``design-evaluation-cache/3`` with ``extensions`` last
    (contracts/api-formats.md, "Plugin records"); ``None`` for none.
    """
    from ..data import catalog  # the names of the packages (the standard library only)

    p = _read_json(root, _BANK_POINTER)
    admission = _read_json(root, _ADMISSION_POINTER)
    config = _read_json(root, FEM_CONFIG)
    rules = CODE_RULES  # read now: the comparisons with the Node host replace it
    data_rules = DATA_RULES
    files = Rows()
    files.plain(*rules.design_workflow)
    files.package(catalog.BASE, _BANK_POINTER, _member(p, 'path'), _member(p, 'candidates'), _member(p, 'report'),
                  _ADMISSION_POINTER, _member(admission, 'path'))
    files.plain(*rules.design_code, *rules.design_config)
    files.package(catalog.BASE, _member(config, 'mesh_path'), _member(config, 'external_node_mapping_path'))
    manifest_path = nodepath.join(
        nodepath.dirname(nodepath.dirname(nodepath.dirname(_path(_member(p, 'path'))))),
        'run_manifest.json',
    )
    manifest = _read_json(root, manifest_path)
    scalp = nodepath.dirname(_path(_member(config, 'external_node_mapping_path')))
    files.package(catalog.BASE, manifest_path, _member(manifest, 'source_inputs'),
                  nodepath.join(scalp, 'external_scalp_vertices_m.npy'),
                  nodepath.join(scalp, 'external_scalp_triangles.npy'))
    # A published scalp-node table replaces per-request FEM for new coordinates;
    # its pointer, manifest, index and full row bytes enter the identity.
    table: Any = None
    try:
        table = _read_json(root, _TABLE_POINTER)
    except FileNotFoundError:
        pass
    if js_truthy(table):
        directory = nodepath.dirname(_path(_member(table, 'manifest_path')))
        files.package(catalog.NOMINAL, _TABLE_POINTER, _member(table, 'manifest_path'),
                      nodepath.join(directory, 'index.npz'), nodepath.join(directory, 'rows.npy'))
    # A conductivity scenario adds its definition and its own published table.
    scenario_table: Any = None
    scenario = _option(request, 'conductivity_scenario')
    if js_truthy(scenario):
        if not _SCENARIO_NAME.fullmatch(_js_string(scenario)):
            raise IdentityError('电导率情景名称无效')
        # The worker checks scenario rows against the nominal table; without it, new coordinates would solve FEM
        # first and fail after.
        if not js_truthy(table):
            raise IdentityError('电导率情景评价需要名义头皮节点表，用于核对同一电极采样。')
        scenario_pointer = f'results/v2/scalp_node_table_scenarios/{_js_string(scenario)}/current.json'
        try:
            scenario_table = _read_json(root, scenario_pointer)
        except FileNotFoundError:
            raise IdentityError('该电导率情景的头皮节点表尚未预计算') from None
        directory = nodepath.dirname(_path(_member(scenario_table, 'manifest_path')))
        files.plain(*rules.scenario)
        files.package(catalog.scenario_name(_js_string(scenario)), scenario_pointer,
                      _member(scenario_table, 'manifest_path'),
                      nodepath.join(directory, 'index.npz'), nodepath.join(directory, 'rows.npy'))
    # An additional head adds its package files and its own table only when requested.
    head_table: Any = None
    head_id = _option(request, 'head_id')
    head_prefix = ''
    if js_truthy(head_id):
        rows, head_table, head_prefix = head_rows(root, head_id, personal)
        # A personal head is a package of its own folder, which holds it at the paths a root does.
        files.package(catalog.head_name(_js_string(head_id)), *rows, prefix=head_prefix,
                      directory=personal.directory(head_id) if head_prefix else None)
        if head_prefix:
            files.plain(*rules.personal_head)
    # What a robustness protocol and a data prior add to the rows: nothing under the service's rules.
    if js_truthy(_option(request, 'robustness')):
        files.plain(*rules.robustness)
    if js_truthy(_option(request, 'data_prior')):
        files.plain(*rules.data_prior)
    runtime_rules = RUNTIME_RULES  # read now: the comparisons with the Node host replace it
    files.plain(*runtime_rules.rows(root, python, prefix, package_file))
    # The rows that are not package data, hashed as Object.fromEntries(await Promise.all(...)) did (a repeated path
    # keeps its first position); the packages; and the digest of every row, for the checks below.
    digests, data, found = data_rules.digests(root, inputs, files)
    if not _same(found[_member(p, 'path')], _member(p, 'sha256')):
        raise IdentityError('前向库身份不匹配')
    report = _read_json(root, _member(p, 'report'))
    if not _same(found[_member(p, 'candidates')], _member(report, 'candidate_sha256')):
        raise IdentityError('候选坐标身份不匹配')
    if (not _same(found[_member(admission, 'path')], _member(admission, 'sha256'))
            or not _same(_member(admission, 'geometry_sha256'), _member(report, 'candidate_sha256'))):
        raise IdentityError('外部表面筛选文件身份不匹配')
    if js_truthy(table) and not _same(found[_member(table, 'manifest_path')], _member(table, 'manifest_sha256')):
        raise IdentityError('预计算头皮节点表身份不匹配')
    if (js_truthy(scenario_table)
            and not _same(found[_member(scenario_table, 'manifest_path')], _member(scenario_table, 'manifest_sha256'))):
        raise IdentityError('电导率情景头皮节点表身份不匹配')
    if (js_truthy(head_table)
            and not _same(found[head_table_row(head_table, head_prefix)], _member(head_table, 'manifest_sha256'))):
        raise IdentityError('头模头皮节点表身份不匹配')
    # The runtime: the platform and the numerical distributions of the interpreter, those of FEM among them (an
    # evaluation solves FEM where there is no table).
    runtime = runtime_rules.runtime(python, root, True)
    # The code: the closure of the worker that evaluates, which for a personal head is its own, with the resources
    # its modules declare (the FEM configuration, the scenarios, the atlas, the mapping).
    code = rules.closure(root, inputs, 'personal_head_evaluation' if head_prefix else 'design_evaluation')
    identity: dict[str, Any] = {'schema': DESIGN_CACHE_SCHEMA}
    if code is not None:
        identity['code'] = code
    if data is not None:
        identity['data'] = data
    if data_rules.digests_member:
        identity['digests'] = digests
    if runtime_rules.python_member:
        identity['python'] = python
    identity['threads'] = 1
    if js_truthy(runtime):
        identity['runtime'] = runtime
    if extensions:
        identity['schema'] = PLUGIN_CACHE_SCHEMA
        identity['extensions'] = extensions
    return DesignContext(identity=identity, admission=admission, key=request_key(request, identity))
