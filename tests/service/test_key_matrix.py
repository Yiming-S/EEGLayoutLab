"""The key matrix of design 0003, section 7 (phase 4 plan, slice 14, decision 4).

For each kind of key the service forms under its own rules, the key is computed twice while one thing varies: the
design evaluation, the editor, the evaluation on a personal head, the radius search, the head search, the joint
(shared) search, reception v1, reception v2, and the native forward cache's key (``provider_id``, the digest of
``reception_forward_provider._native_identity``, which a worker forms).

Keys stay equal (``=``) when only these vary:

- ``path``: the same bytes in another directory;
- ``installed``: a checkout that holds the package in its ``src`` and its data, against the installed form: the same
  package outside every checkout (``installed_support.fake_prefix``), its root the package's resources, its data in
  a store;
- ``unrelated``: a distribution that is not a numerical one in the environments the runtime is read from;
- ``label``: a data package's version label (the same files installed under another version);
- ``interpreter``: a numerical distribution of the interpreter whose runtime the key does not name (``READS``).

Keys change (``≠``) for:

- ``module``: one byte of a module of the worker's import closure;
- ``resource``: one byte of a resource a module of the closure declares (``RESOURCES``);
- ``data``: one byte of a file of a data package the key names;
- ``version`` and ``build``: a numerical distribution's version, and separately its build, of the interpreter whose
  runtime the key names;
- ``threads``: the thread count, which the worker's own code sets (``THREAD_SPOTS``): another number there;
- ``platform``: the platform.

=========  ====  =========  =========  =====  ===========  ======  ========  ====  =======  =====  =======  ========
kind       path  installed  unrelated  label  interpreter  module  resource  data  version  build  threads  platform
=========  ====  =========  =========  =====  ===========  ======  ========  ====  =======  =====  =======  ========
design     =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
editor     =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
personal   =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
radius     =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
head       =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
joint      =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
v1         =     =          =          =      =            ≠       skip      ≠     ≠        ≠      ≠        ≠
v2         =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
native     =     =          =          =      =            ≠       ≠         ≠     ≠        ≠      ≠        ≠
=========  ====  =========  =========  =====  ===========  ======  ========  ====  =======  =====  =======  ========

``SKIPPED`` says why a cell does not apply. In an equal cell the two identities are equal as well as the keys; in a
changing cell every member in which the two identities differ is the one the row names (``CHANGED``), and any other
difference fails the cell.

The thread count a computation uses is set in its worker's code, a module of the closure and so of ``code``: the
``limits`` of the ``threadpool_limits`` that wraps the computation. So the key changes with the count because the
count is a byte of a closure module; the identity's ``threads`` (the native key's ``thread_limit``) is a label of it,
and ``test_the_label_names_the_count`` keeps the label equal to the count the code sets. The service's
``WORKER_ENV`` of each kind is a default the worker overrides (its environment loop) and wraps (``threadpool_limits``).

How the keys are formed. The service kinds on ``key_parity_support.design_root`` (the nominal table and one head,
``HEAD``), with a personal head in a workspace beside it (``test_personal_head_identity.personal_head``); the native
key on the root of ``test_reception_forward_provider.frozen``, whose arrays the provider's checks accept. The runtime
is read by the real reading (``adapters.runtime_identity.identity``) in this process, from a conda prefix of the test
(``Runtime``) and a platform the test sets, instead of a subprocess of the interpreter. There are two interpreters,
two paths and two prefixes (``Interpreters``): the service's ``COMPUTE`` (``RuntimeConfig.python``) and ``NATIVE``
(``RuntimeConfig.native_python``). The service's reading (``fingerprint.runtime_identity``) is replaced in
``jobs.identity`` and ``jobs.radius`` by one that reads the prefix of the interpreter it is given; the provider's
own (``_runtime_member``, the process it runs in, a native worker) reads ``NATIVE``'s.
"""
from __future__ import annotations

import ast
import asyncio
import dataclasses
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import platform as host_platform
import shutil
from types import SimpleNamespace
from typing import Any, Callable, Optional

import pytest

from eeglayoutlab.adapters import data_files
from eeglayoutlab.adapters import runtime_identity as ri
from eeglayoutlab.data import catalog, manifest as manifests, store as stores
from eeglayoutlab.forward import reception_forward_provider as provider
from eeglayoutlab.jobs import identity as identity_module
from eeglayoutlab.jobs import radius as radius_module
from eeglayoutlab.jobs.editor import EditorJobs
from eeglayoutlab.jobs.identity import design_context
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.personal_heads import PersonalHeadDirectory
from eeglayoutlab.jobs.radius import RadiusCache
from eeglayoutlab.jobs.reception import ReceptionJobs
from eeglayoutlab.jobs.runtime import runtime_config
from eeglayoutlab.jobs.slot import ExecutionSlot
from eeglayoutlab.schemas.source_reception import normalize_reception_request

import worker_files
from test_reception_forward_provider import frozen  # noqa: F401 - the native root, a fixture of this module too
from test_runtime_identity import distribution, record

from .editor_support import prepare
from .installed_support import fake_prefix, imported, root_resource
from .key_parity_support import design_root, digest
from .reception_support import LAYOUT, single, v1
from .test_data_identity import BASE, D, TABLE, head_files
from .test_design_identity import REQUEST
from .test_personal_head_identity import PERSONAL, personal_head

# The two interpreters, never run: the reading of their runtime is the test's (``Interpreters``).
COMPUTE = '/opt/compute/bin/python'
NATIVE = '/opt/native/bin/python'
HEAD = 'ixi002'
FEM_CONFIG = identity_module.FEM_CONFIG
RADIUS_REQUEST = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']}
# The provider's own reading of the runtime, before the native root's fixture replaces it.
RUNTIME_MEMBER = provider._runtime_member

KINDS = ('design', 'editor', 'personal', 'radius', 'head', 'joint', 'v1', 'v2', 'native')
EQUAL = ('path', 'installed', 'unrelated', 'label', 'interpreter')
CHANGE = ('module', 'resource', 'data', 'version', 'build', 'threads', 'platform')

# The interpreter whose runtime each kind names. The native one: the evaluation's (``design_context``), the editor's
# and a personal head's, which are evaluations; v2's, whose ``forward`` is the evaluation's identity of ``{}``; the
# native cache's (a native worker reads its own process); and a search on a head or heads (``RadiusCache``'s
# ``get_head_runtime``: ``native_python``). The service's: a radius search on Ernie (``get_runtime``: ``python``)
# and v1 (``compute_python``).
READS = {'design': NATIVE, 'editor': NATIVE, 'personal': NATIVE, 'radius': COMPUTE, 'head': NATIVE, 'joint': NATIVE,
         'v1': COMPUTE, 'v2': NATIVE, 'native': NATIVE}

# The worker each kind's code is the closure of, and a module of it that only that kind (or the evaluation it is
# built on) imports.
WORKERS = {'design': 'design_evaluation', 'editor': 'electrode_editor', 'personal': 'personal_head_evaluation',
           'radius': 'run_local_radius_compute', 'head': 'run_head_radius_compute',
           'joint': 'run_shared_radius_compute', 'v1': 'run_source_reception', 'v2': 'run_source_reception_v2',
           'native': 'design_evaluation'}
MODULES = {'design': 'eeglayoutlab.core.evaluation.lmmse', 'editor': 'eeglayoutlab.workflows.electrode_editor',
           'personal': 'eeglayoutlab.workflows.personal_head', 'radius': 'eeglayoutlab.core.search.local_radius',
           'head': 'eeglayoutlab.workflows.head_search', 'joint': 'eeglayoutlab.workflows.shared_radius_search',
           'v1': 'eeglayoutlab.core.simulation.source_reception',
           'v2': 'eeglayoutlab.core.simulation.source_reception_v2', 'native': 'eeglayoutlab.core.evaluation.lmmse'}
# A resource every closure but v1's declares.
RESOURCE = 'configs/conductivity_scenarios.json'

SKIPPED = {
    ('v1', 'resource'): "v1's closure (run_source_reception) declares no resource",
}

# Where each kind's worker sets the thread count of its computation: (module, function, a name the computation
# calls). The spot is the ``with threadpool_limits(limits=N):`` in that function whose body calls that name; it
# governs the computation (the environment loop at the top of each worker sets the same count for the pools' start,
# and the computation runs inside the limit). ``thread_spot`` finds it by parsing the source and requires exactly one.
THREAD_SPOTS = {
    # The evaluation: the worker (workers/design_evaluation.py) runs this main.
    'design': ('eeglayoutlab.workflows.design_evaluation', 'main', 'evaluate'),
    'editor': ('eeglayoutlab.workflows.electrode_editor', 'main', 'evaluate'),
    # A personal head: personal_head.main binds the head and runs design_evaluation.main, the evaluation's limit.
    'personal': ('eeglayoutlab.workflows.design_evaluation', 'main', 'evaluate'),
    # Every Ernie search runs in the warm worker (--serve, jobs.radius); the one-request main sets the same count.
    'radius': ('eeglayoutlab.workers.run_local_radius_compute', 'serve', 'LocalRadiusComputer'),
    'head': ('eeglayoutlab.workers.run_head_radius_compute', 'main', 'HeadRadiusComputer'),
    'joint': ('eeglayoutlab.workers.run_shared_radius_compute', 'main', 'compute_shared_radius'),
    'v1': ('eeglayoutlab.workers.run_source_reception', 'main', 'run_experiment'),
    # The simulation, not the catalog (``--catalog``, a read that forms no key).
    'v2': ('eeglayoutlab.workers.run_source_reception_v2', 'main', 'run_experiment'),
    # The native field (``_run_native``), inside the limit its caller sets around it with the same count.
    'native': ('eeglayoutlab.forward.reception_forward_provider', '_run_native', 'native_field'),
}


@dataclass
class Spot:
    """A thread count in a module's source: its value, its line and the byte columns of its literal."""
    count: int
    line: int
    start: int
    end: int


def _called(node: ast.AST) -> Optional[str]:
    function = node.func if isinstance(node, ast.Call) else None
    return function.id if isinstance(function, ast.Name) else function.attr if isinstance(function, ast.Attribute) \
        else None


def thread_spot(source: bytes, function: str, calls: str) -> Spot:
    """The ``limits=N`` of the one ``with threadpool_limits(limits=N):`` in the top-level ``function`` of ``source``
    whose body calls ``calls``."""
    found = []
    for definition in ast.parse(source).body:
        if not (isinstance(definition, ast.FunctionDef) and definition.name == function):
            continue
        for node in ast.walk(definition):
            if not isinstance(node, ast.With) or not any(
                    _called(inner) == calls for statement in node.body for inner in ast.walk(statement)):
                continue
            for item in node.items:
                if _called(item.context_expr) == 'threadpool_limits':
                    limits = [keyword.value for keyword in item.context_expr.keywords if keyword.arg == 'limits']
                    assert len(limits) == 1 and isinstance(limits[0], ast.Constant) \
                        and type(limits[0].value) is int, ast.dump(item.context_expr)
                    value = limits[0]
                    assert value.lineno == value.end_lineno
                    found.append(Spot(value.value, value.lineno, value.col_offset, value.end_col_offset))
    assert len(found) == 1, (function, calls, found)
    return found[0]


def with_count(source: bytes, spot: Spot, count: int) -> bytes:
    """``source`` with the literal at ``spot`` (byte columns, as ``ast`` gives them) replaced by ``count``."""
    lines = source.splitlines(keepends=True)
    line = lines[spot.line - 1]
    lines[spot.line - 1] = line[:spot.start] + str(count).encode() + line[spot.end:]
    return b''.join(lines)


def spot_file(kind: str) -> str:
    """The root-relative file of the module that sets ``kind``'s thread count, a module of its worker's closure."""
    files = worker_files.closure_paths(WORKERS[kind])
    module = THREAD_SPOTS[kind][0]
    assert module in files, (kind, module)
    return files[module]


def label_of(kind: str, identity: dict) -> Any:
    """The thread count an identity names."""
    return identity['thread_limit' if kind == 'native' else 'threads']


# --- The runtime -----------------------------------------------------------------------------------------------------

# A conda prefix with a site directory, as an environment of the recipe has them: the numerical distributions by
# their records, two by their wheels, and FEM's.
RECORDS = {'python': ('3.11.14', 'h18782d2_3_cpython'), 'numpy': ('2.3.0', 'py311h4379d9d_0'),
           'scipy': ('1.17.1', 'py311h9a58382_1'), 'libopenblas': ('0.3.34', 'openmp_h5e6e99c_1'),
           'llvm-openmp': ('23.1.6', 'hdb3d66b_0'), 'mumps-seq': ('5.8.2', 'h49d0c1d_2')}
WHEELS = {'numba': ('0.64.0', 'cp311-cp311-manylinux_2_28_x86_64'),
          'simnibs': ('4.6.0', 'cp311-cp311-manylinux_2_28_x86_64')}


class Runtime:
    """The environment the runtime of every key is read from, and the platform: one numerical distribution's record
    can be replaced (``set``), records and distributions outside the list added (``unrelated``)."""

    def __init__(self, directory: Path):
        self.prefix = directory
        self.site = directory / 'lib/python3.11/site-packages'
        self.site.mkdir(parents=True)
        self.records = dict(RECORDS)
        for name, (version, build) in RECORDS.items():
            record(self.prefix, name, version, build)
        for name, (version, tag) in WHEELS.items():
            distribution(self.site, name, version, (tag,))
        self.system, self.machine = 'Linux', 'x86_64'

    def set(self, name: str, version: str, build: str) -> None:
        old_version, old_build = self.records[name]
        (self.prefix / 'conda-meta' / f'{name}-{old_version}-{old_build}.json').unlink()
        record(self.prefix, name, version, build)
        self.records[name] = (version, build)

    def unrelated(self) -> None:
        record(self.prefix, 'openssl', '3.5.0', 'h1_0')
        record(self.prefix, 'rich', '13.9.0', 'pyhd8ed1ab_0')
        distribution(self.site, 'requests', '2.32.0', ('py3-none-any',))


class Interpreters:
    """The two interpreters, each with its environment (``Runtime``). ``current`` is the one the reading in this
    process reads: ``NATIVE``'s, as in the native worker that forms the native key, but for the time of a reading of
    another interpreter (``read``)."""

    def __init__(self, directory: Path):
        self.each = {COMPUTE: Runtime(directory / 'compute'), NATIVE: Runtime(directory / 'native')}
        self.current = self.each[NATIVE]

    def read(self, python: str, fem: bool) -> Any:
        """``runtime_identity`` of ``python``, one of the two (any other is an error of the test)."""
        previous, self.current = self.current, self.each[python]
        try:
            return ri.identity(fem)
        finally:
            self.current = previous

    def named(self, kind: str) -> Runtime:
        """The environment of the interpreter whose runtime ``kind``'s key names."""
        return self.each[READS[kind]]

    def other(self, kind: str) -> Runtime:
        """The environment of the other interpreter."""
        return self.each[COMPUTE if READS[kind] == NATIVE else NATIVE]


@pytest.fixture
def runtime(tmp_path_factory, monkeypatch) -> Interpreters:
    """The runtime of every key read from the prefix of the interpreter it names, on its platform."""
    interpreters = Interpreters(tmp_path_factory.mktemp('runtime'))
    monkeypatch.setattr(ri, '_prefixes', lambda: [str(interpreters.current.prefix)])
    monkeypatch.setattr(ri, '_site_directories', lambda: [str(interpreters.current.site)])
    monkeypatch.setattr(ri, 'platform', SimpleNamespace(
        system=lambda: interpreters.current.system, machine=lambda: interpreters.current.machine,
        python_version=host_platform.python_version, python_implementation=host_platform.python_implementation))

    def runtime_identity(python: str, root: Optional[str] = None, fem: bool = False, run: Any = None) -> Any:
        return interpreters.read(python, fem)

    monkeypatch.setattr(identity_module, 'runtime_identity', runtime_identity)
    monkeypatch.setattr(radius_module, 'runtime_identity', runtime_identity)
    return interpreters


# --- The trees -------------------------------------------------------------------------------------------------------

@dataclass
class Form:
    """Where a key is formed: the root (a ``DataFiles`` for a native key read from a store), the workspace of the
    personal head, and the native key's coordinates."""
    root: Any
    workspace: Optional[Path] = None
    xyz: Any = None
    extra: dict = field(default_factory=dict)


def service_tree(directory: Path) -> Form:
    """The root of the service's kinds (the nominal table and the head ``HEAD``) and a workspace with a ready
    personal head beside it."""
    root = design_root(directory, table=True, heads=(HEAD,))
    workspace = directory / 'w'
    workspace.mkdir()
    personal_head(workspace)
    return Form(root, workspace)


# The files of each data package of ``service_tree`` (test_data_identity's lists).
PACKAGES = {'base': BASE, 'scalp-node-table': TABLE, f'head-{HEAD}': head_files(HEAD)}


# The files of ``frozen`` that are outside the namespaces of a data package, and where they go in one.
NATIVE_MOVES = {'sources.npz': f'{D}/sources.npz', 'geometry.npz': f'{D}/geometry.npz',
                'admission.npz': f'{D}/admission.npz', 'test_head': f'{D}/test_head'}


def native_tree(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Form:
    """The root of the native key: ``frozen``'s (the test's ``tmp_path``), with its files under ``data/external``
    where a data package can hold them (``NATIVE_MOVES``) and the JSON that names them written again, every digest
    it records still right; its runtime read again as the provider reads it (the fixture fixes it). ``extra['data']``
    are the files of the base package."""
    built = request.getfixturevalue('frozen')
    monkeypatch.setattr(provider, '_runtime_member', RUNTIME_MEMBER)
    root = Path(built['root'])
    for old, new in NATIVE_MOVES.items():
        (root / new).parent.mkdir(parents=True, exist_ok=True)
        (root / old).rename(root / new)

    def rewrite(path: Path, edit: Callable[[dict], None]) -> None:
        value = json.loads(path.read_text(encoding='utf-8'))
        edit(value)
        path.write_bytes(provider._json_bytes(value))

    config = root / FEM_CONFIG
    rewrite(config, lambda value: value.update(mesh_path=f'{D}/test_head/head.msh',
                                               external_node_mapping_path=f'{D}/test_head/mapping.npy'))
    rewrite(built['pointer_path'], lambda value: value.update(candidates=f'{D}/geometry.npz'))
    rewrite(built['admission_pointer'], lambda value: value.update(path=f'{D}/admission.npz'))
    rewrite(built['manifest_path'], lambda value: (value.update(source_inputs=f'{D}/sources.npz'),
                                                   value['identity']['head_hashes'].update(
                                                       fem_config=provider.sha256_file(config))))
    data = [Path(built[name]).relative_to(root).as_posix() for name in (
        'bank_path', 'report_path', 'manifest_path', 'pointer_path', 'admission_pointer')]
    data += [*(f'{D}/{name}' for name in ('sources.npz', 'geometry.npz', 'admission.npz')),
             *(f'{D}/test_head/{path.name}' for name, path in built['head_paths'].items() if name != 'fem_config')]
    return Form(root, xyz=built['xyz'][:64], extra={'data': data})


def build(kind: str, directory: Path, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Form:
    return native_tree(request, monkeypatch) if kind == 'native' else service_tree(directory)


def moved(form: Form, directory: Path) -> Form:
    """The same bytes under ``directory``: the root (with a service root, the directory that holds it and the
    workspace)."""
    if form.workspace is None:
        shutil.copytree(form.root, directory / 'root', symlinks=True)
        return Form(directory / 'root', xyz=form.xyz, extra=form.extra)
    shutil.copytree(Path(form.root).parent, directory, symlinks=True)
    return Form(str(directory / Path(form.root).name), directory / 'w')


def install_as(root: Path, store: Path, name: str, paths: list[str], version: str) -> Path:
    """``installed_support.install`` under the version label ``version``."""
    kind = catalog.parse_name(name)[0]
    made = manifests.Manifest(name, version, kind, 'a package of the tests', '>=0.0.0',
                              catalog.hash_files(Path(root), paths), (),
                              ({'files': 'all', 'source': 'tests', 'license': 'CC0-1.0'},), ())
    installed, written = stores.Store(Path(store)).install(stores.Source(made, ''), from_root=Path(root),
                                                           check_code=False)
    assert written and installed.path.name == version
    return installed.path


def without_data(form: Form, directory: Path, packages: dict[str, list[str]]) -> Path:
    """A copy of the root of ``form`` under ``directory`` without the files of ``packages``."""
    bare = directory / 'bare'
    shutil.copytree(form.root, bare, symlinks=True)
    for paths in packages.values():
        for path in paths:
            (bare / path).unlink()
    return bare


# --- The keys --------------------------------------------------------------------------------------------------------

@dataclass
class Keyed:
    identity: dict
    key: str


def _config(form: Form):
    """The service's configuration on the root, with the two interpreters."""
    config = runtime_config(str(form.root), COMPUTE, env={})
    assert config.python == COMPUTE
    return dataclasses.replace(config, native_python=NATIVE)


def design_key(form: Form) -> Keyed:
    config = _config(form)
    context = design_context(config.repository_root, config.native_python, InputIntegrity(config.repository_root),
                             REQUEST)
    return Keyed(context.identity, context.key)


def personal_key(form: Form) -> Keyed:
    config = _config(form)
    inputs = InputIntegrity(config.repository_root, workspace=str(form.workspace))
    context = design_context(config.repository_root, config.native_python, inputs, {**REQUEST, 'head_id': PERSONAL},
                             personal=PersonalHeadDirectory(str(form.workspace)))
    return Keyed(context.identity, context.key)


# An editor parent: a completed radius search with region patches, on the region geometry and the surface admission
# of ``design_root``.
PARENT = {'id': 'e' * 64, 'dataset_id': 'cache', 'status': 'completed', 'region_count': 2,
          'request': {'region_count': 2, 'radius_mm': 35, 'mode': 'whole_surface'},
          'layout': {**LAYOUT, 'regionPatchVertexIndices': [[0, 1, 2], [3, 4, 5]]},
          'provenance': {'geometry_sha256': digest('candidates'), 'surface_admissibility_sha256': digest('mask')}}
# A layout for signal simulation: a completed radius search of 64 points under the running code.
RECORD = {'id': 'a' * 64, 'dataset_id': 'cache', 'status': 'completed', 'compatible': True,
          'request': {'region_count': 2, 'radius_mm': 35, 'mode': 'whole_surface'}, 'layout': LAYOUT,
          'provenance': {'algorithm_version': 'strict-radius-local/10-final-deadline-check'}}


class Records:
    """A library that has one record."""

    def __init__(self, held: dict):
        self.held = held

    def get(self, id: Any) -> Any:
        return self.held if id == self.held['id'] else None


def editor_key(form: Form) -> Keyed:
    config = _config(form)
    service = EditorJobs(config.repository_root, config.native_python, Records(PARENT))
    context = asyncio.run(service.context(prepare(PARENT['id'])))
    return Keyed(context['identity'], context['key'])


def _radius(form: Form, request: dict) -> Keyed:
    identity, key = RadiusCache(str(form.root), COMPUTE, native_python=NATIVE).identity_for(request)
    return Keyed(identity, key)


def radius_key(form: Form) -> Keyed:
    return _radius(form, RADIUS_REQUEST)


def head_key(form: Form) -> Keyed:
    return _radius(form, {**RADIUS_REQUEST, 'head_id': HEAD})


def joint_key(form: Form) -> Keyed:
    return _radius(form, {**RADIUS_REQUEST, 'design_head_ids': [HEAD]})


def _reception(form: Form, request: dict) -> Keyed:
    config = _config(form)
    service = ReceptionJobs(config.repository_root, config.native_python, Records(RECORD),
                            compute_python=config.python, execution_slot=ExecutionSlot())

    async def context() -> dict:
        try:
            return await service.context(normalize_reception_request(request))
        finally:
            await service.aclose()

    found = asyncio.run(context())
    return Keyed(found['identity'], found['key'])


def v1_key(form: Form) -> Keyed:
    return _reception(form, v1(RECORD['id']))


def v2_key(form: Form) -> Keyed:
    return _reception(form, single(RECORD['id']))


def native_key(form: Form) -> Keyed:
    root = data_files.resolved(form.root)
    identity = provider._native_identity(root, provider._load_bundle(root), form.xyz)
    return Keyed(identity, provider._json_sha(identity))


KEYS: dict[str, Callable[[Form], Keyed]] = {
    'design': design_key, 'editor': editor_key, 'personal': personal_key, 'radius': radius_key, 'head': head_key,
    'joint': joint_key, 'v1': v1_key, 'v2': v2_key, 'native': native_key,
}


def runtime_path(kind: str) -> tuple:
    """Where a kind's identity holds its runtime member."""
    return {'v2': ('forward', 'runtime'), 'native': ('native_runtime',)}.get(kind, ('runtime',))


def runtime_of(kind: str, identity: dict) -> dict:
    """The runtime member of a kind's identity."""
    for name in runtime_path(kind):
        identity = identity[name]
    return identity


def leaves(value: Any, path: tuple = ()) -> dict:
    """``{path: value}`` of every member of ``value`` that is not an object (a list is one)."""
    if isinstance(value, dict) and value:
        return {found: leaf for name, member in value.items() for found, leaf in leaves(member, (*path, name)).items()}
    return {path: value}


def differences(first: dict, second: dict) -> set:
    """The paths at which two identities differ."""
    a, b = leaves(first), leaves(second)
    return {path for path in a.keys() | b.keys() if path not in a or path not in b or a[path] != b[path]}


def changed(kind: str, row: str) -> list[tuple]:
    """The members a changing row may change in ``kind``'s identity: every difference is one of these or within
    one. A module's or a resource's digest in ``code`` (in v2's, in its own or its ``forward``'s; the native key's
    ``code_sha256``), the data package's digest in ``data`` (v2's ``forward``'s; the native key's digest of the bank's
    run manifest), the distribution or the platform of the runtime member, the digest of the module that sets the
    thread count."""
    code = 'code_sha256' if kind == 'native' else 'code'
    codes = [(code,), ('forward', 'code')] if kind == 'v2' else [(code,)]
    if row == 'module':
        return [(*where, MODULES[kind]) for where in codes]
    if row == 'resource':
        return [(*where, f'eeglayoutlab/resources/{RESOURCE}') for where in codes]
    if row == 'threads':
        return [(code, THREAD_SPOTS[kind][0])]
    if row == 'data':
        if kind == 'native':
            return [('source_manifest_sha256',)]
        package = {'personal': f'head-{PERSONAL}', 'head': f'head-{HEAD}', 'joint': f'head-{HEAD}'}.get(kind, 'base')
        return [(*(('forward',) if kind == 'v2' else ()), 'data', package)]
    if row in ('version', 'build'):
        return [(*runtime_path(kind), 'distributions', 'numpy')]
    assert row == 'platform', row
    return [(*runtime_path(kind), 'platform')]


# --- The rows --------------------------------------------------------------------------------------------------------

@dataclass
class Cell:
    kind: str
    tmp: Path
    factory: pytest.TempPathFactory
    request: pytest.FixtureRequest
    monkeypatch: pytest.MonkeyPatch
    runtime: Interpreters

    def key(self, form: Form) -> Keyed:
        return KEYS[self.kind](form)

    def build(self) -> Form:
        return build(self.kind, self.tmp / 'a', self.request, self.monkeypatch)

    def elsewhere(self, name: str) -> Path:
        """A directory outside the native root, which is the test's ``tmp_path``."""
        return self.factory.mktemp(name)


def row_path(cell: Cell) -> tuple[Keyed, Keyed]:
    form = cell.build()
    first = cell.key(form)
    other = moved(form, cell.elsewhere('moved') / 'deeper' / 'place')
    assert os.path.realpath(other.root) != os.path.realpath(form.root)
    return first, cell.key(other)


def row_installed(cell: Cell) -> tuple[Keyed, Keyed]:
    """The checkout holds this package's code in its ``src`` (a copy of the installed form's, so the bytes are the
    same) and its data; the installed form is the package in an environment, outside every checkout, whose root is
    its resources and whose data is a store's. The configuration of the synthetic data is put in both as the
    package's resource."""
    base = cell.elsewhere('forms')
    form = cell.build()
    source = Path(form.root)
    prefix = fake_prefix(base / 'P')
    shutil.copyfile(source / FEM_CONFIG, root_resource(prefix.root, FEM_CONFIG))
    checkout = base / 'checkout'
    shutil.copytree(source, checkout, symlinks=True)
    shutil.rmtree(checkout / 'src/eeglayoutlab')
    shutil.copytree(prefix.site / 'eeglayoutlab', checkout / 'src/eeglayoutlab')
    assert not (checkout / 'src/eeglayoutlab/resources').is_symlink()
    store = base / 'store'
    imported(prefix, cell.monkeypatch)
    if cell.kind == 'native':
        installed = install_as(source, store, 'base', form.extra['data'], '1.0.0')
        there = Form(data_files.DataFiles(prefix.root, {'base': installed}), xyz=form.xyz)
        here = Form(checkout, xyz=form.xyz)
    else:
        for name, paths in PACKAGES.items():
            install_as(source, store, name, paths, '1.0.0')
        cell.monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(store))
        here, there = Form(str(checkout), form.workspace), Form(str(prefix.root), form.workspace)
        assert not (prefix.root / 'results').exists()
    first = cell.key(here)
    # The code the two forms hash is this package's, not the planted stand-ins.
    code = first.identity['code_sha256' if cell.kind == 'native' else 'code']
    module = MODULES[cell.kind]
    assert code[module] == digest_file(prefix.site / (module.replace('.', '/') + '.py'))
    return first, cell.key(there)


def digest_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def row_unrelated(cell: Cell) -> tuple[Keyed, Keyed]:
    form = cell.build()
    first = cell.key(form)
    for environment in cell.runtime.each.values():
        environment.unrelated()
    second = cell.key(form)
    # The member is the reading's, before and after.
    for keyed in (first, second):
        assert runtime_of(cell.kind, keyed.identity)['distributions']['numpy'] == '2.3.0 py311h4379d9d_0'
    return first, second


def row_label(cell: Cell) -> tuple[Keyed, Keyed]:
    """A root without its data, which it reads from a store: the same files installed as version 1.0.0, then as
    2.0.0. Both keys are also the key of the root that holds its data, so the store is what was read."""
    form = cell.build()
    held = cell.key(form)
    base = cell.elsewhere('labels')
    packages = {'base': form.extra['data']} if cell.kind == 'native' else PACKAGES
    bare = without_data(form, base, packages)
    keys = []
    for version in ('1.0.0', '2.0.0'):
        store = base / f'store-{version}'
        installed = {name: install_as(Path(form.root), store, name, paths, version)
                     for name, paths in packages.items()}
        if cell.kind == 'native':
            keys.append(cell.key(Form(data_files.DataFiles(bare, installed), xyz=form.xyz)))
        else:
            cell.monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(store))
            keys.append(cell.key(Form(str(bare), form.workspace)))
    assert keys[0].key == held.key
    return keys[0], keys[1]


def _changed(cell: Cell, change: Callable[[Form], None]) -> tuple[Keyed, Keyed]:
    form = cell.build()
    first = cell.key(form)
    change(form)
    return first, cell.key(form)


def _one_byte(path: Path) -> None:
    path.write_bytes(path.read_bytes() + b' ')


def row_module(cell: Cell) -> tuple[Keyed, Keyed]:
    files = worker_files.closure_paths(WORKERS[cell.kind])
    module = MODULES[cell.kind]
    assert module in files, module
    return _changed(cell, lambda form: _one_byte(Path(form.root) / files[module]))


def row_resource(cell: Cell) -> tuple[Keyed, Keyed]:
    assert RESOURCE in worker_files.declared(WORKERS[cell.kind])
    # The root is its own code tree's resources (``worker_files.resources_link``).
    return _changed(cell, lambda form: _one_byte(Path(form.root) / RESOURCE))


def row_data(cell: Cell) -> tuple[Keyed, Keyed]:
    """A file of a package the key names that no pointer records a digest of (one that is recorded is refused, not
    keyed again): the base package's sources for a key on Ernie, the head's scalp for a search on the head, the
    personal head's in its workspace, and the bank's run manifest for the native key, whose digest it holds."""
    def change(form: Form) -> None:
        if cell.kind == 'native':
            _one_byte(Path(form.root) / 'results/v2/campaigns/frozen/runs/id/run_manifest.json')
        elif cell.kind == 'personal':
            _one_byte(form.workspace / f'heads/{PERSONAL}/results/v2/heads/{PERSONAL}/scalp.npz')
        elif cell.kind in ('head', 'joint'):
            _one_byte(Path(form.root) / f'results/v2/heads/{HEAD}/scalp.npz')
        else:
            _one_byte(Path(form.root) / f'{D}/sources.npz')
    return _changed(cell, change)


NEWER = ('2.3.1', RECORDS['numpy'][1])          # numpy's next version, the same build string
REBUILT = (RECORDS['numpy'][0], 'py311h4379d9d_1')  # numpy's version, another build


def row_version(cell: Cell) -> tuple[Keyed, Keyed]:
    return _changed(cell, lambda form: cell.runtime.named(cell.kind).set('numpy', *NEWER))


def row_build(cell: Cell) -> tuple[Keyed, Keyed]:
    return _changed(cell, lambda form: cell.runtime.named(cell.kind).set('numpy', *REBUILT))


def row_interpreter(cell: Cell) -> tuple[Keyed, Keyed]:
    """numpy's version and then its build in the interpreter whose runtime the key does not name: the other's
    reading changes, the key's runtime does not."""
    form = cell.build()
    first = cell.key(form)
    other = cell.runtime.other(cell.kind)
    python = COMPUTE if READS[cell.kind] == NATIVE else NATIVE
    keys = []
    for version, build in (NEWER, REBUILT):
        other.set('numpy', version, build)
        assert cell.runtime.read(python, True)['distributions']['numpy'] == f'{version} {build}'
        keys.append(cell.key(form))
        assert keys[-1].key == first.key and keys[-1].identity == first.identity
    assert runtime_of(cell.kind, first.identity)['distributions']['numpy'] == ' '.join(RECORDS['numpy'])
    return first, keys[-1]


def row_threads(cell: Cell) -> tuple[Keyed, Keyed]:
    """The module that sets the count, planted with this package's bytes (the planted tree holds a stand-in), then
    with another count at the spot (``THREAD_SPOTS``)."""
    relative = spot_file(cell.kind)
    _, function, calls = THREAD_SPOTS[cell.kind]
    form = cell.build()
    planted = Path(form.root) / relative
    planted.write_bytes((worker_files.REPOSITORY / relative).read_bytes())
    first = cell.key(form)
    source = planted.read_bytes()
    spot = thread_spot(source, function, calls)
    planted.write_bytes(with_count(source, spot, spot.count + 1))
    assert thread_spot(planted.read_bytes(), function, calls).count == spot.count + 1
    return first, cell.key(form)


def row_platform(cell: Cell) -> tuple[Keyed, Keyed]:
    """The machine, both interpreters' platform."""
    def change(form: Form) -> None:
        for environment in cell.runtime.each.values():
            environment.system, environment.machine = 'Darwin', 'arm64'
    first, second = _changed(cell, change)
    assert (runtime_of(cell.kind, first.identity)['platform'], runtime_of(cell.kind, second.identity)['platform']) \
        == ('linux-64', 'osx-arm64')
    return first, second


ROWS = {'path': row_path, 'installed': row_installed, 'unrelated': row_unrelated, 'label': row_label,
        'interpreter': row_interpreter, 'module': row_module, 'resource': row_resource, 'data': row_data,
        'version': row_version, 'build': row_build, 'threads': row_threads, 'platform': row_platform}


def _cells() -> list:
    cells = []
    for kind in KINDS:
        for row in (*EQUAL, *CHANGE):
            marks = [pytest.mark.skip(reason=SKIPPED[kind, row])] if (kind, row) in SKIPPED else []
            cells.append(pytest.param(kind, row, marks=marks, id=f'{kind}-{row}'))
    return cells


@pytest.mark.parametrize('kind, row', _cells())
def test_the_key_matrix(kind, row, tmp_path, tmp_path_factory, request, monkeypatch, runtime):
    first, second = ROWS[row](Cell(kind, tmp_path, tmp_path_factory, request, monkeypatch, runtime))
    if row in EQUAL:
        assert second.key == first.key
        assert second.identity == first.identity
    else:
        assert second.key != first.key
        found = differences(first.identity, second.identity)
        allowed = changed(kind, row)
        assert found, 'the keys differ, the identities do not'
        assert {path for path in found if not any(path[:len(member)] == member for member in allowed)} == set(), \
            (sorted(found), allowed)


@pytest.mark.parametrize('kind', KINDS)
def test_the_label_names_the_count(kind, tmp_path, request, monkeypatch, runtime):
    """The identity's ``threads`` (the native key's ``thread_limit``) is the count the worker's closure sets, read
    from this package's source as the ``threads`` row finds it."""
    relative = spot_file(kind)
    _, function, calls = THREAD_SPOTS[kind]
    spot = thread_spot((worker_files.REPOSITORY / relative).read_bytes(), function, calls)
    identity = KEYS[kind](build(kind, tmp_path / 'a', request, monkeypatch)).identity
    assert label_of(kind, identity) == spot.count


def test_the_matrix_names_every_cell_once():
    """Every kind against every row; a cell is skipped only with a reason."""
    assert set(ROWS) == {*EQUAL, *CHANGE}
    assert set(KEYS) == set(KINDS) == set(WORKERS) == set(MODULES) == set(THREAD_SPOTS)
    assert {kind for kind, _ in SKIPPED} <= set(KINDS) and {row for _, row in SKIPPED} <= set(ROWS)
    assert all(SKIPPED.values())
