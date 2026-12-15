"""The workers' import closures and their manifest (design 0003, section 1; phase 4 plan, slice 5).

- ``eeglayoutlab/workers/closures.json`` is the closure of the sources, worker by worker: a change of an import
  without a new manifest fails here (``python -m eeglayoutlab.workers.closure --write`` makes it).
- The reading follows every import statement of this project's packages, at module level or in a function,
  absolute or relative, and adds the packages above each module; it ignores other distributions and names that are
  not modules.
- No closure holds a module of the service: of ``eeglayoutlab`` only the package's own file, its workers and the
  science (``core``, ``forward``, ``adapters``, ``workflows``), which is all a root of code alone holds of it. Every
  closure holds its worker and the two packages above it.
- What the reading cannot follow is refused: a star import of this project and an import by a computed name. Since
  phase 4, slice 7, the project is one package, ``eeglayoutlab``.
- Importing a worker in a fresh process loads no module of this project that its closure lacks.
- ``digests`` gives ``{module: sha256}`` of the recorded closure, and one byte of a module changes it.
- The service (``jobs.identity.code_digests``, for a key) and the workers (``eeglayoutlab.adapters.code_identity.digests``, for a
  result's provenance) read the same manifest and hash the same files: for every worker the same names in the same
  order with the same digests, and a root without a manifest, or whose manifest lacks the worker, fails on both sides.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from eeglayoutlab.workers import closure

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
SERVICE = ('eeglayoutlab.jobs', 'eeglayoutlab.server', 'eeglayoutlab.cli', 'eeglayoutlab.schemas', 'eeglayoutlab.data',
           'eeglayoutlab.compat', 'eeglayoutlab.figures')
# The sub-packages of eeglayoutlab that a worker may import (phase 4, slices 6 and 7): the science; and the interface of
# plugins, which the evaluation's worker imports since plan 0006, slice 7, so that every key of an evaluation holds it.
SCIENCE = ('workers', 'core', 'forward', 'adapters', 'workflows', 'plugins')
NUMERICAL = pytest.mark.skipif(any(importlib.util.find_spec(name) is None for name in ('numpy', 'scipy', 'threadpoolctl')),
                               reason='the workers import numpy, SciPy and threadpoolctl')


def test_the_manifest_is_the_closure_of_the_sources():
    assert closure.SOURCE == SRC
    computed = closure.compute(SRC)
    recorded = closure.recorded(SRC)
    assert recorded == computed, 'run: python -m eeglayoutlab.workers.closure --write'
    assert (SRC / 'eeglayoutlab/workers' / closure.MANIFEST).read_text(encoding='utf-8') == closure._serialized(computed)
    assert closure.main(['--check']) == 0
    started = {path.stem for path in (SRC / 'eeglayoutlab/workers').glob('*.py')} - {'__init__', 'closure',
                                                                                    'runtime_identity_watch'}
    # Fourteen since phase 4, slice 7: the two head builders, scripts until then, are workers. Fifteen since plan 0006,
    # slice 5: the probe of plugins, which adds its own closure and changes no other. Sixteen since slice 10: the
    # coordinate-format worker, likewise.
    assert set(recorded['workers']) == started and len(started) == 16
    assert {'build_head_package', 'build_scalp_node_table', 'extension_probe', 'coordinate_format'} <= started


def test_every_closure_holds_its_worker_and_nothing_of_the_service():
    for worker, modules in closure.recorded(SRC)['workers'].items():
        assert list(modules) == sorted(set(modules)), worker
        assert {'eeglayoutlab', 'eeglayoutlab.workers', f'eeglayoutlab.workers.{worker}'} <= set(modules), worker
        assert not [name for name in modules if name.startswith(SERVICE)], worker
        assert all(name.split('.')[0] in closure.PACKAGES for name in modules), worker
        # Of eeglayoutlab a worker imports its own package and the science (phase 4, slices 6 and 7); the installed
        # root holds those modules and nothing else of the service's package (packaging/conda-forge/eeglayoutlab/
        # build.sh copies what this manifest names).
        assert not [name for name in modules if name.startswith('eeglayoutlab.')
                    and name.split('.')[1] not in SCIENCE], worker
        for name in modules:  # every listed module is a file, and so is each package above it
            assert any((SRC / relative).is_file() for relative in closure.module_path(name)), (worker, name)
            assert '.'.join(name.split('.')[:-1]) in (*modules, ''), (worker, name)
    recorded = closure.recorded(SRC)['workers']
    # What a worker runs is in its closure, through whatever imports it there.
    assert 'eeglayoutlab.workflows.design_evaluation' in recorded['design_evaluation']
    assert 'eeglayoutlab.workflows.design_robustness' in recorded['design_evaluation']  # imported inside a function
    assert 'eeglayoutlab.workflows.personal_head' in recorded['personal_head_evaluation']
    assert 'eeglayoutlab.workflows.electrode_editor' in recorded['electrode_editor']
    assert {'eeglayoutlab.core.search.local_radius', 'eeglayoutlab.workflows.radius_search',
            'eeglayoutlab.workflows.data_prior'} <= set(recorded['run_local_radius_compute'])
    # The data prior is split (slice 7): the fit's worker holds its reading and its calculation, and so does every
    # closure that holds one of the two (the request rules of a search check a prior with the calculation).
    prior = {'eeglayoutlab.workflows.data_prior', 'eeglayoutlab.core.models.data_prior'}
    assert prior <= set(recorded['eeg_data']) and prior <= set(recorded['run_local_radius_compute'])
    assert not [worker for worker in recorded if prior & set(recorded[worker]) not in (set(), prior)]
    assert 'eeglayoutlab.workflows.head_search' in recorded['run_head_radius_compute']
    assert 'eeglayoutlab.workflows.shared_radius_search' in recorded['run_shared_radius_compute']
    assert {'eeglayoutlab.workflows.source_reception',
            'eeglayoutlab.core.simulation.source_reception'} <= set(recorded['run_source_reception'])
    assert 'eeglayoutlab.forward.reception_forward_provider' in recorded['run_source_reception_v2']
    # The v1 calculation is of both versions (v2 runs its functions); the v1 reading of a root is of v1 alone, and
    # v1 holds nothing of version 2 or of the atlas.
    simulation = ('source_reception', 'source_reception_v2', 'source_roi')
    assert {'eeglayoutlab.workflows.source_reception_v2', 'eeglayoutlab.adapters.source_roi',
            *(f'eeglayoutlab.core.simulation.{name}' for name in simulation)} <= set(recorded['run_source_reception_v2'])
    assert 'eeglayoutlab.workflows.source_reception' not in recorded['run_source_reception_v2']
    assert not [name for name in recorded['run_source_reception'] if name.endswith(simulation[1:])]
    assert 'eeglayoutlab.workers.runtime_identity_watch' in recorded['inspect_reception_runtime_snapshot']
    # (``adapters.data_files``, slice 9: where the bank is, a root or the base package's directory.)
    assert recorded['export_history_coordinates'] == ['eeglayoutlab', 'eeglayoutlab.adapters',
                                                      'eeglayoutlab.adapters.data_files', 'eeglayoutlab.workers',
                                                      'eeglayoutlab.workers.export_history_coordinates']
    # The evaluation is split (slice 7): the bank and the forward fields of a layout are modules of ``forward``,
    # which the workflow module imports by name. A closure that holds the workflow module holds both; the workers
    # that only read the bank or compute a field hold them without the evaluation (signal simulation's forward
    # provider, the fit of a data prior, the radius search through the prior's channel fields).
    split = {'eeglayoutlab.forward.bank', 'eeglayoutlab.forward.layout_fields'}
    evaluation = 'eeglayoutlab.workflows.design_evaluation'
    assert split <= set(recorded['design_evaluation'])
    assert all(split <= set(modules) for modules in recorded.values() if evaluation in modules)
    assert {worker for worker, modules in recorded.items() if split <= set(modules) and evaluation not in modules} == {
        'build_head_package', 'build_scalp_node_table', 'eeg_data', 'inspect_reception_runtime',
        'inspect_reception_runtime_snapshot', 'run_local_radius_compute', 'run_source_reception_v2'}
    assert not [worker for worker in recorded if split & set(recorded[worker]) not in (set(), split)]
    # The two head builders (phase 4 plan, slice 7, decision 5). Until the evaluation was split each took the bank
    # and the source model through the evaluation module, so its closure was the design evaluation's. Now it is
    # forward-field code on the file primitives, with the one numeric module the solver imports and no use case.
    # Neither holds the other builder: the table builder is started as a process.
    # (``adapters.resources``, slice 13: the head model reads its configurations among the package's resources.)
    below = {'eeglayoutlab', 'eeglayoutlab.workers', 'eeglayoutlab.adapters', 'eeglayoutlab.adapters.artifacts',
             'eeglayoutlab.adapters.data_files', 'eeglayoutlab.adapters.paths', 'eeglayoutlab.adapters.resources',
             'eeglayoutlab.core', 'eeglayoutlab.core.metrics',
             'eeglayoutlab.core.metrics.metrics', 'eeglayoutlab.forward',
             *(f'eeglayoutlab.forward.{name}' for name in (
                 'bank', 'cortical_fem', 'forward_pilot', 'head_model', 'head_package', 'layout_fields',
                 'scalp_node_table', 'shared_native_forward', 'surface_admissibility'))}
    assert set(recorded['build_head_package']) == below | {'eeglayoutlab.workers.build_head_package'}
    # The table builder also names the code of a native field as the forward provider does.
    assert set(recorded['build_scalp_node_table']) == below | {
        'eeglayoutlab.workers.build_scalp_node_table', 'eeglayoutlab.forward.reception_forward_provider',
        'eeglayoutlab.adapters.code_identity', 'eeglayoutlab.adapters.runtime_identity'}
    for builder in ('build_head_package', 'build_scalp_node_table'):
        assert set(recorded[builder]) - {f'eeglayoutlab.workers.{builder}'} < set(recorded['design_evaluation'])
        assert not [name for name in recorded[builder] if name.startswith('eeglayoutlab.workflows')]


def test_the_builders_lists_of_code_files_are_modules_of_their_closures():
    """The head builder records the files it ran in ``package.json`` and keys each stage by the files the stage
    runs; the table builder records its own in the table's manifest. Each list names the builder at its place among
    the workers, and every file of it is a module of the builder's recorded closure. (Read from the sources: an
    import of a builder sets this process's thread variables.)"""
    def assigned(name: str) -> dict:
        tree = ast.parse((SRC / f'eeglayoutlab/workers/{name}.py').read_text(encoding='utf-8'))
        return {node.targets[0].id: node.value for node in tree.body
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}

    head, table = assigned('build_head_package'), assigned('build_scalp_node_table')
    stage_code = ast.literal_eval(head['STAGE_CODE'])
    assert set(stage_code) == {'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz'}
    for name, values, lists in (
            ('build_head_package', head, [ast.literal_eval(head['CODE']), *stage_code.values()]),
            ('build_scalp_node_table', table, [ast.literal_eval(table['BUILDER_CODE'])])):
        own = f'src/eeglayoutlab/workers/{name}.py'
        # The root is the tree that holds ``src``: three levels above the file's directory.
        assert ast.unparse(values['SOURCE_ROOT']) == 'Path(__file__).resolve().parents[3]'
        assert (SRC / f'eeglayoutlab/workers/{name}.py').resolve().parents[3] == ROOT
        files = {f'src/{relative}' for relative in closure.files(name, SRC).values()}
        assert lists[0][0] == own
        for listed in lists:
            assert len(set(listed)) == len(listed) and set(listed) <= files, (name, set(listed) - files)
            assert all((ROOT / relative).is_file() for relative in listed)
    assert [own for own in stage_code['sources.npz'] + stage_code['mapping.npz'] if 'workers' in own] \
        == ['src/eeglayoutlab/workers/build_head_package.py'] * 2
    assert not (ROOT / 'scripts/build_head_package.py').exists()
    assert not (ROOT / 'scripts/build_scalp_node_table.py').exists()
    # The lists themselves: a file a builder runs and no longer lists would leave a package's record without a word.
    forward = 'src/eeglayoutlab/forward/'
    assert ast.literal_eval(head['CODE']) == (
        'src/eeglayoutlab/workers/build_head_package.py', *(forward + name for name in (
            'head_package.py', 'surface_admissibility.py', 'cortical_fem.py', 'scalp_node_table.py', 'bank.py',
            'layout_fields.py')))
    assert ast.literal_eval(table['BUILDER_CODE']) == (
        'src/eeglayoutlab/workers/build_scalp_node_table.py', *(forward + name for name in (
            'scalp_node_table.py', 'bank.py', 'layout_fields.py', 'head_model.py', 'cortical_fem.py',
            'head_package.py', 'surface_admissibility.py', 'forward_pilot.py', 'reception_forward_provider.py')))


def _module(path: Path) -> str:
    relative = path.relative_to(SRC).with_suffix('')
    return '.'.join(relative.parts[:-1] if relative.name == '__init__' else relative.parts)


# The modules of the science's packages that no worker imports: what the service computes in its own process
# (coordinate files, the priors from files, the head fit, the decision, the geometry of a design) and the file
# formats it reads; ``adapters.protocol`` and ``workflows.radius_capacity`` are run by scripts only.
NO_WORKER_RUNS = (
    # The declarations and the canonical form of a plugin's options (plan 0006, slice 2), which need the service's
    # schemas: the service checks what the probe of plugins reads. The rest of the host's code of plugins (the
    # resolver, the reading of installed distributions, a plugin's identity, the loader, and the reading of a
    # module's imports that the resolver shares with ``workers.closure``) is in the probe's closure since slice 5.
    'eeglayoutlab.adapters.extensions.options',
    'eeglayoutlab.adapters.formats.bids_electrodes', 'eeglayoutlab.adapters.formats.data_prior_file',
    'eeglayoutlab.adapters.formats.design_file', 'eeglayoutlab.adapters.formats.fmri_peaks',
    'eeglayoutlab.adapters.formats.hardware_cad', 'eeglayoutlab.adapters.formats.montage_files',
    'eeglayoutlab.adapters.formats.nifti', 'eeglayoutlab.adapters.formats.personalized_montage',
    'eeglayoutlab.adapters.model_data', 'eeglayoutlab.adapters.protocol',
    'eeglayoutlab.core.coordinate_source', 'eeglayoutlab.core.decision', 'eeglayoutlab.core.decision.analysis',
    'eeglayoutlab.core.decision.eligibility',
    'eeglayoutlab.core.decision.ranking', 'eeglayoutlab.core.geometry.electrode_design',
    'eeglayoutlab.core.geometry.ernie_surface', 'eeglayoutlab.core.geometry.personalization',
    'eeglayoutlab.core.geometry.ranking', 'eeglayoutlab.core.geometry.registration',
    'eeglayoutlab.core.geometry.sizing', 'eeglayoutlab.core.jsmath', 'eeglayoutlab.core.models.cortical_prior',
    'eeglayoutlab.core.pareto', 'eeglayoutlab.core.recordings', 'eeglayoutlab.core.recordings.channel_subset',
    'eeglayoutlab.forward.projection', 'eeglayoutlab.workflows.coordinates', 'eeglayoutlab.workflows.fmri_prior',
    'eeglayoutlab.workflows.head_fit', 'eeglayoutlab.workflows.radius_capacity')


def test_a_module_of_the_science_is_in_a_closure_or_among_those_no_worker_runs():
    """A module of the four packages is either in a worker's closure (so in a key and in a root of code alone) or
    one of the listed ones. A worker-run module that starts to import a listed one puts it in keys and in the root, and
    a new module joins one side: either is seen here, not only as a larger manifest."""
    union = set().union(*map(set, closure.recorded(SRC)['workers'].values()))
    science = {_module(path) for part in SCIENCE[1:5] for path in (SRC / 'eeglayoutlab' / part).rglob('*.py')}
    assert len(NO_WORKER_RUNS) == len(set(NO_WORKER_RUNS)) == 32
    assert sorted(science - union) == sorted(NO_WORKER_RUNS)
    # Slice 9: ``adapters.data_files``, in every closure that reads data; slice 10: ``adapters.runtime_identity``,
    # in every closure that holds the forward provider; slice 13: ``adapters.resources``, in every closure that reads
    # a configuration or a model input. Plan 0006, slices 2 and 3: ``adapters.extensions``, in none; slice 5: the
    # loader joins it, and the probe's closure holds the package, all its modules but ``options``, and
    # ``adapters.import_reading``; the review of slice 5: ``adapters.extensions.stamps``, the probe's stamps. Slice 7:
    # ``adapters.extensions.running``, in the evaluation's closure (with ``eeglayoutlab.plugins``, of no package here).
    # Slice 10: ``adapters.extensions.formats``, in the coordinate-format worker's closure alone, which holds the
    # worker's own module too.
    assert len(science) == 102 and len(union) == 90
    probe = set(closure.recorded(SRC)['workers']['extension_probe'])
    assert {'eeglayoutlab.adapters.extensions', 'eeglayoutlab.adapters.extensions.loader',
            'eeglayoutlab.adapters.extensions.resolver', 'eeglayoutlab.adapters.extensions.stamps',
            'eeglayoutlab.adapters.import_reading'} <= probe
    assert 'eeglayoutlab.adapters.extensions.options' not in probe
    # Slice 7: the evaluation's worker runs plugins: it holds the runner and what it imports (not the probe's stamps,
    # nor ``options``, which needs the service's schemas), and the plugins' interface; no other worker does.
    evaluation = {name for name in closure.recorded(SRC)['workers']['design_evaluation']
                  if name.startswith(('eeglayoutlab.adapters.extensions', 'eeglayoutlab.plugins'))}
    assert evaluation == {'eeglayoutlab.adapters.extensions', 'eeglayoutlab.adapters.extensions.identity',
                          'eeglayoutlab.adapters.extensions.installed', 'eeglayoutlab.adapters.extensions.loader',
                          'eeglayoutlab.adapters.extensions.resolver', 'eeglayoutlab.adapters.extensions.running',
                          'eeglayoutlab.plugins'}
    # Slice 10: the coordinate-format worker runs a format plugin: it holds the runner, what it imports and the new
    # ``formats``, and the plugins' interface; no other worker does.
    formats = {name for name in closure.recorded(SRC)['workers']['coordinate_format']
               if name.startswith(('eeglayoutlab.adapters.extensions', 'eeglayoutlab.plugins'))}
    assert formats == evaluation | {'eeglayoutlab.adapters.extensions.formats'}
    assert not [worker for worker, modules in closure.recorded(SRC)['workers'].items()
                if worker not in ('extension_probe', 'design_evaluation', 'coordinate_format')
                and [name for name in modules if name.startswith(('eeglayoutlab.adapters.extensions',
                                                                  'eeglayoutlab.plugins'))]]
    # The types of the core (slice 8) are in the closure of every worker that runs a search or an evaluation.
    holders = {worker for worker, modules in closure.recorded(SRC)['workers'].items()
               if 'eeglayoutlab.core.types' in modules}
    assert holders == {'design_evaluation', 'electrode_editor', 'personal_head_evaluation', 'run_head_radius_compute',
                       'run_local_radius_compute', 'run_shared_radius_compute'}


def _named(path: Path, module: str) -> set[str]:
    """Every module name an import statement of the file could mean (``a`` and ``a.b`` for ``from a import b``),
    and the literal names given to ``import_module`` and ``__import__``."""
    package = module.split('.') if path.name == '__init__.py' else module.split('.')[:-1]
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'), str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            origin = '.'.join(base + ([node.module] if node.module else []))
            names.update((origin, *(f'{origin}.{alias.name}' for alias in node.names)))
        elif isinstance(node, ast.Call) and getattr(node.func, 'attr', getattr(node.func, 'id', None)) in (
                'import_module', '__import__') and node.args and isinstance(node.args[0], ast.Constant):
            names.add(str(node.args[0].value))
    return names


# The packages whose ``__init__.py`` the closures hold and the service imports, and that hold more than a docstring,
# imports and ``__all__``: both sides run them, each for its reason (the review of plan 0006, slice 7).
SHARED_PACKAGES = (
    # ``API_VERSION``, the HTTP API's version string, is not science; moving it would change every key for nothing.
    'eeglayoutlab',
    # Its check of the code tree is meant to run in every process that imports the package.
    'eeglayoutlab.workers',
    # The public interface of plugins, read by both sides (plan 0006); the service's
    # ``jobs.extensions.interface_skew`` refuses a plugin request when the code tree's copy differs from its own.
    'eeglayoutlab.plugins',
)


def _holds_nothing(path: Path) -> bool:
    """Whether a package's ``__init__.py`` holds nothing but its docstring, imports and ``__all__``: importing it
    runs no code of its own (no function, class, other assignment or statement)."""
    for index, node in enumerate(ast.parse(path.read_text(encoding='utf-8'), str(path)).body):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] \
            if isinstance(node, (ast.AnnAssign, ast.AugAssign)) else []
        if [ast.unparse(target) for target in targets] == ['__all__']:
            continue
        return False
    return True


def _reached(path: Path, module: str) -> set[str]:
    """What importing the file's imports runs of this project: each name ``_named`` reads, and every package above it,
    whose ``__init__.py`` runs first."""
    names = _named(path, module)
    return names | {'.'.join(name.split('.')[:end]) for name in names for end in range(1, name.count('.') + 1)}


def test_the_task_system_imports_no_module_that_a_worker_runs():
    """The installed form holds the science a worker runs twice: under the scientific root, which the keys hash,
    and in the service's own package, which no key names. The task system starts the workers and imports none of
    their modules, so a job cannot run the copy outside its key. A package is no finding only when its
    ``__init__.py`` holds nothing but a docstring, imports and ``__all__`` (importing ``adapters.model_data`` loads
    ``adapters/__init__.py``, which the closures hold too, and runs nothing of it); the packages both sides run are
    ``SHARED_PACKAGES``, each named with its reason. Nor is ``adapters.resources`` (slice 13): it computes nothing, it
    names where the package's resources are, and the service must read them where the workers do."""
    union = set().union(*map(set, closure.recorded(SRC)['workers'].values()))
    packages = {name for name in union if (SRC / name.replace('.', '/') / '__init__.py').is_file()}
    holding = {name for name in packages if not _holds_nothing(SRC / name.replace('.', '/') / '__init__.py')}
    run = (union - packages) | (holding - set(SHARED_PACKAGES))
    run.discard('eeglayoutlab.adapters.resources')
    assert 'eeglayoutlab.workflows.local_radius_compute' in run and 'eeglayoutlab.adapters' not in run
    found, read, reached = [], 0, set()
    for package in SERVICE:
        for path in sorted((SRC / package.replace('.', '/')).rglob('*.py')):
            read += 1
            names = _reached(path, _module(path))
            reached |= names
            found += [(_module(path), name) for name in sorted(names & run)]
    assert found == [] and read > 80, (found, read)
    # Each named exception is needed: its package is held by a closure, holds more than imports, and the service
    # imports it.
    assert set(SHARED_PACKAGES) <= holding & reached, (sorted(holding), sorted(set(SHARED_PACKAGES) - reached))


def test_a_package_that_holds_code_is_no_longer_exempt(tmp_path):
    """The rule of the exemption itself: an ``__init__.py`` of a docstring, imports and ``__all__`` holds nothing; one
    with a function, a class, an assignment or any other statement holds code."""
    samples = {
        '': True,
        '"""A package."""\n': True,
        '"""A package."""\nimport os\nfrom . import a\nfrom .b import c as _c\n__all__ = [\'a\']\n': True,
        '__all__: list = []\n': True,
        'def f():\n    return 1\n': False,
        '"""A package."""\nAPI_VERSION = \'1\'\n': False,
        'VALUE: int = 1\n': False,
        'class C:\n    pass\n': False,
        'import os as _os\nif _os.environ.get(\'X\'):\n    raise SystemExit(1)\n': False,
        '__all__ = []\n__all__ += [\'a\']\n': True,
        '__all__ = []\nVERSION = __all__\n': False,
        'import os\n"""Not the first statement: no docstring."""\n': False,
    }
    for index, (text, nothing) in enumerate(samples.items()):
        path = tmp_path / f'sample{index}' / '__init__.py'
        path.parent.mkdir()
        path.write_text(text, encoding='utf-8')
        assert _holds_nothing(path) is nothing, text
    assert all(not _holds_nothing(SRC / name.replace('.', '/') / '__init__.py') for name in SHARED_PACKAGES)


def test_the_reading_of_the_task_systems_imports_sees_each_form(tmp_path):
    forms = {
        'from ..workflows import local_radius_compute\n': 'eeglayoutlab.workflows.local_radius_compute',
        'from ..workflows.local_radius_compute import validate_request\n': 'eeglayoutlab.workflows.local_radius_compute',
        'def f():\n    import eeglayoutlab.core.search.local_radius as search\n': 'eeglayoutlab.core.search.local_radius',
        "import importlib\nimportlib.import_module('eeglayoutlab.forward.bank')\n": 'eeglayoutlab.forward.bank',
        'from .. import workflows\n': 'eeglayoutlab.workflows',
        "COMMAND = ['-m', 'eeglayoutlab.workers.design_evaluation']\n": None,  # starting a worker is no import
    }
    for index, (text, name) in enumerate(forms.items()):
        path = tmp_path / f'sample{index}.py'
        path.write_text(text, encoding='utf-8')
        named = _named(path, 'eeglayoutlab.jobs.sample')
        assert (name in named) if name else not [got for got in named if got.startswith('eeglayoutlab.workers.')], text


def test_the_root_holds_of_the_package_what_the_closures_name(tmp_path, capsys):
    """A worker imports from the scientific root's ``src`` when it has one, so a root of code alone holds, of
    ``eeglayoutlab``, the modules that the closures name and no other: its own file, the workers and the science. One
    command copies them (``--copy-to``); the tests build such a root with it. The recipe ran it for the installed
    root until phase 4, slice 13, step 4, and runs it no more: the installed form has no scientific root."""
    named = closure.root_files(SRC)
    assert named == sorted(set(named)) and all((SRC / path).is_file() for path in named)
    recorded = closure.recorded(SRC)['workers']
    wanted = {path for worker in recorded for module, path in closure.files(worker, SRC).items()
              if module.split('.')[0] == 'eeglayoutlab'}
    # With the package's resources, which the workers read where their code is (slice 13).
    from eeglayoutlab.adapters import resources
    wanted |= {f'{resources.DIRECTORY}/{name}' for name in resources.NAMES}
    assert set(named) == wanted and 'eeglayoutlab/__init__.py' in named
    assert {path.split('/')[1] for path in named} == {'__init__.py', 'resources', *SCIENCE}
    assert closure.main(['--source', str(SRC), '--copy-to', str(tmp_path / 'src')]) == 0
    assert f'copied {len(named)} files' in capsys.readouterr().out
    copied = sorted(path.relative_to(tmp_path / 'src').as_posix() for path in (tmp_path / 'src').rglob('*') if path.is_file())
    assert copied == named
    assert all((tmp_path / 'src' / path).read_bytes() == (SRC / path).read_bytes() for path in named)
    # With the manifest beside them, every worker's closure is whole there: the root needs nothing else of src.
    shutil.copy(SRC / 'eeglayoutlab/workers' / closure.MANIFEST, tmp_path / 'src/eeglayoutlab/workers' / closure.MANIFEST)
    declared = closure.recorded(SRC)['resources']
    for worker, modules in recorded.items():
        assert list(closure.digests(worker, tmp_path / 'src')) == [
            *modules, *(f'{closure.RESOURCES_DIRECTORY}/{name}' for name in declared[worker])], worker
    build = (ROOT / 'packaging/conda-forge/eeglayoutlab/build.sh').read_text(encoding='utf-8')
    assert 'eeglayoutlab.workers.closure' not in build and '--copy-to' not in build
    # A source directory without a manifest copies nothing and says so.
    assert closure.main(['--source', str(tmp_path / 'none'), '--copy-to', str(tmp_path / 'other')]) == 1
    assert 'cannot be copied' in capsys.readouterr().err and not (tmp_path / 'other').exists()


def test_the_scripts_of_the_root_find_what_they_import_there():
    """A script of ``scripts`` or ``examples`` beside a root's part of the package (as the recipe copied them until
    phase 4, slice 13, step 4) that imports this project finds every module it reaches: nothing of the service, and
    of the science only what a closure names. The one maintainer tool whose module no closure names is left out. The
    area-budget script also lists the code of a run by file."""
    held = {path for path in closure.root_files(SRC)}
    left_out = {'scripts/build_radius_capacity.py'}
    # The example plugins (plan 0006, slice 11) are distributions of their own, installed where the package is
    # installed whole: their tests run the conformance kit, which reaches the host's private code.
    plugins = 'examples/plugins/'

    def in_root(module: str) -> bool:
        return any(relative in held for relative in closure.module_path(module))

    read = 0
    for directory in ('scripts', 'examples'):
        for path in sorted((ROOT / directory).rglob('*.py')):
            if path.relative_to(ROOT).as_posix() in left_out or path.relative_to(ROOT).as_posix().startswith(plugins):
                continue
            direct = set()
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Import):
                    direct.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                    direct.update([node.module, *(f'{node.module}.{alias.name}' for alias in node.names)])
            reached = set()
            for module in direct:
                if module.split('.')[0] in closure.PACKAGES and any(
                        (SRC / relative).is_file() for relative in closure.module_path(module)):
                    reached.update(closure.closure(SRC, module))
            read += bool(reached)
            assert [module for module in sorted(reached) if not in_root(module)] == [], path
    assert read >= 5  # scripts and examples that import this project
    script = ast.parse((ROOT / 'scripts/run_area_budget_study.py').read_text(encoding='utf-8'))
    listed = [ast.literal_eval(node.value) for node in script.body if isinstance(node, ast.Assign)
              and [getattr(target, 'id', None) for target in node.targets] == ['DEPENDENCIES']]
    assert len(listed) == 1 and len(listed[0]) == 14 == len(set(listed[0]))
    assert all((ROOT / path).is_file() and path.startswith('src/') for path in listed[0])
    assert all(in_root(path[len('src/'):-len('.py')].replace('/', '.')) for path in listed[0])


def tree(base: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (base / name).parent.mkdir(parents=True, exist_ok=True)
        (base / name).write_text(text, encoding='utf-8')
    return base


def test_the_reading_follows_every_import_of_the_project_and_nothing_else(tmp_path):
    source = tree(tmp_path, {
        'eeglayoutlab/__init__.py': '',
        'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': ('import os, json\nimport numpy as np\nimport eeglayoutlab.sci.a.deep\n'
                                        'from eeglayoutlab.sci import b, VALUE\nfrom . import helper\n'
                                        'def run():\n    from eeglayoutlab.sci.lazy import thing\n'
                                        "    import importlib\n    importlib.import_module('eeglayoutlab.sci.late')\n"
                                        "    __import__('json')\n    importlib.util.find_spec(thing)\n"
                                        "if __name__ == '__main__':\n    run()\n"),
        'eeglayoutlab/workers/helper.py': 'from ..workers import other_helper as o\nimport eeglayoutlab.sci.c\n'
                                          'from numpy import *\n',
        'eeglayoutlab/workers/other_helper.py': 'import eeglayoutlab.sci\n',
        'eeglayoutlab/workers/unused.py': 'import eeglayoutlab.sci.unreached\n',
        'eeglayoutlab/jobs/__init__.py': '', 'eeglayoutlab/jobs/x.py': '',
        'eeglayoutlab/sci/__init__.py': 'VALUE = 1\n',
        'eeglayoutlab/sci/a/__init__.py': 'from . import sibling\n', 'eeglayoutlab/sci/a/deep.py': 'from .. import d\n',
        'eeglayoutlab/sci/a/sibling.py': '',
        'eeglayoutlab/sci/b.py': 'class K:\n    def f(self):\n        import eeglayoutlab.sci.in_method\n',
        'eeglayoutlab/sci/c.py': '', 'eeglayoutlab/sci/d.py': 'from .a import deep\n',
        'eeglayoutlab/sci/lazy.py': 'thing = 1\n',
        'eeglayoutlab/sci/in_method.py': '', 'eeglayoutlab/sci/unreached.py': '', 'eeglayoutlab/sci/late.py': '',
        'numpy/__init__.py': 'import eeglayoutlab.sci.unreached\n',  # another distribution: never read
    })
    assert closure.imported(source, 'eeglayoutlab.workers.one') == [
        'eeglayoutlab.sci.a.deep', 'eeglayoutlab.sci', 'eeglayoutlab.sci.b', 'eeglayoutlab.workers',
        'eeglayoutlab.workers.helper', 'eeglayoutlab.sci.lazy',
        'eeglayoutlab.sci.late']  # the last by importlib.import_module with a literal name
    assert closure.imported(source, 'eeglayoutlab.sci.a') == ['eeglayoutlab.sci.a',
                                                              'eeglayoutlab.sci.a.sibling']  # a package: its own
    assert closure.imported(source, 'eeglayoutlab.sci.a.deep') == ['eeglayoutlab.sci', 'eeglayoutlab.sci.d']
    assert closure.closure(source, 'eeglayoutlab.workers.one') == (
        'eeglayoutlab', 'eeglayoutlab.sci', 'eeglayoutlab.sci.a', 'eeglayoutlab.sci.a.deep', 'eeglayoutlab.sci.a.sibling',
        'eeglayoutlab.sci.b', 'eeglayoutlab.sci.c', 'eeglayoutlab.sci.d', 'eeglayoutlab.sci.in_method',
        'eeglayoutlab.sci.late', 'eeglayoutlab.sci.lazy', 'eeglayoutlab.workers',
        'eeglayoutlab.workers.helper', 'eeglayoutlab.workers.one', 'eeglayoutlab.workers.other_helper')
    # Only a module with a main block is a worker; the manifest names those.
    assert closure.workers(source) == ['one']
    assert closure.compute(source) == {'schema': closure.SCHEMA, 'workers': {
        'one': list(closure.closure(source, 'eeglayoutlab.workers.one'))}, 'resources': {'one': []}}
    with pytest.raises(FileNotFoundError):
        closure.closure(source, 'eeglayoutlab.workers.none')
    tree(tmp_path, {'eeglayoutlab/sci/bad.py': 'from .... import x\n'})
    with pytest.raises(ValueError, match='beyond the top-level package'):
        closure.imported(source, 'eeglayoutlab.sci.bad')
    # compact_eeg is another distribution since phase 4, slice 7: an import of it is not this project's code.
    tree(tmp_path, {'eeglayoutlab/sci/old.py': 'import compact_eeg.m\n', 'compact_eeg/__init__.py': '',
                    'compact_eeg/m.py': ''})
    assert closure.imported(source, 'eeglayoutlab.sci.old') == []


def test_the_reading_refuses_what_it_cannot_follow(tmp_path, capsys):
    """A module that Python would load and the closure would not name is code outside every key. The constructs
    that load one without an import statement naming it are refused when the manifest is made or checked."""
    source = tree(tmp_path / 'src', {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/sci/__init__.py': '', 'eeglayoutlab/sci/c/__init__.py': "__all__ = ['sub']\n",
        'eeglayoutlab/sci/c/sub.py': '',
        'eeglayoutlab/sci/star.py': 'from eeglayoutlab.sci.c import *\n',
        'eeglayoutlab/sci/relative_star.py': 'from .c import *\n',
        'eeglayoutlab/sci/other_star.py': 'from os.path import *\n',
        'eeglayoutlab/sci/computed.py': 'import importlib\nname = "eeglayoutlab.sci.c.sub"\nimportlib.import_module(name)\n',
        'eeglayoutlab/sci/builtin.py': 'def f(name):\n    return __import__(name)\n',
        'eeglayoutlab/sci/relative.py': "from importlib import import_module\nimport_module('.c', 'eeglayoutlab.sci')\n",
        'eeglayoutlab/sci/literal.py': "from importlib import import_module\nimport_module('eeglayoutlab.sci.c.sub')\n",
    })
    for module in ('star', 'relative_star'):
        with pytest.raises(ValueError, match='a star import of eeglayoutlab.sci.c'):
            closure.imported(source, f'eeglayoutlab.sci.{module}')
    assert closure.imported(source, 'eeglayoutlab.sci.other_star') == []  # another distribution's: not this project's
    for module in ('computed', 'builtin', 'relative'):
        with pytest.raises(ValueError, match='an import by a computed name'):
            closure.imported(source, f'eeglayoutlab.sci.{module}')
    assert closure.imported(source, 'eeglayoutlab.sci.literal') == ['eeglayoutlab.sci.c.sub']
    # The whole closure fails with the module that cannot be read, so --write and --check do, and write nothing.
    tree(source, {'eeglayoutlab/workers/one.py': "import eeglayoutlab.sci.star\nif __name__ == '__main__':\n    pass\n"})
    with pytest.raises(ValueError, match='a star import'):
        closure.compute(source)
    for action in ('--check', '--write'):
        assert closure.main(['--source', str(source), action]) == 1
        assert 'a star import' in capsys.readouterr().err
    assert not (source / 'eeglayoutlab/workers' / closure.MANIFEST).exists()
    # A module of the project that the tree does not hold is refused however it is named: the closure of a tree
    # that lacks a file would be smaller without a word, and --write would record it.
    lacking = tree(tmp_path / 'lacking', {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/workers/__init__.py': '', 'eeglayoutlab/sci/__init__.py': '',
        'eeglayoutlab/sci/plain.py': 'import eeglayoutlab.gone.bank\n',
        'eeglayoutlab/sci/origin.py': 'def f():\n    from eeglayoutlab.gone.bank import load\n',
        'eeglayoutlab/sci/relative.py': 'from .gone import load\n',
        'eeglayoutlab/sci/literal.py': "from importlib import import_module\nimport_module('eeglayoutlab.gone')\n",
        'eeglayoutlab/sci/attribute.py': 'from eeglayoutlab.sci import no_module\nfrom . import neither\n',
        'eeglayoutlab/workers/one.py': "from eeglayoutlab.sci import origin\nif __name__ == '__main__':\n    pass\n",
    })
    for module, missing in (('plain', 'eeglayoutlab.gone.bank'), ('origin', 'eeglayoutlab.gone.bank'),
                            ('relative', 'eeglayoutlab.sci.gone'), ('literal', 'eeglayoutlab.gone')):
        with pytest.raises(FileNotFoundError, match=f'{missing} is not a module under'):
            closure.imported(lacking, f'eeglayoutlab.sci.{module}')
    # A name taken from a package may be an attribute of it: only the package is a module by the statement.
    assert closure.imported(lacking, 'eeglayoutlab.sci.attribute') == ['eeglayoutlab.sci']
    for action in ('--check', '--write'):
        assert closure.main(['--source', str(lacking), action]) == 1
        assert 'eeglayoutlab.gone.bank is not a module under' in capsys.readouterr().err
    assert not (lacking / 'eeglayoutlab/workers' / closure.MANIFEST).exists()
    # A directory without the package gives no closure either.
    only = tree(tmp_path / 'site', {'compact_eeg/__init__.py': ''})
    with pytest.raises(FileNotFoundError, match='eeglayoutlab is not a module under'):
        closure.closure(only, 'eeglayoutlab.workers.one')


def test_a_package_is_its_init_file_for_every_reader_even_beside_a_plain_module(tmp_path):
    """Python imports ``pkg/__init__.py`` when ``pkg.py`` lies beside it, so the three readers of a closure (the
    manifest's own, the service's and the workers') hash that file; where only the plain module exists, that one."""
    from eeglayoutlab.adapters import code_identity
    from eeglayoutlab.jobs import identity
    from eeglayoutlab.jobs.integrity import InputIntegrity

    root = tmp_path / 'root'
    source = tree(root / 'src', {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': ("import eeglayoutlab.sci.both, eeglayoutlab.sci.plain\n"
                                        "if __name__ == '__main__':\n    pass\n"),
        'eeglayoutlab/sci/__init__.py': '', 'eeglayoutlab/sci/both/__init__.py': 'KIND = "package"\n',
        'eeglayoutlab/sci/both.py': 'KIND = "plain"\n', 'eeglayoutlab/sci/plain.py': 'P = 1\n',
    })
    assert closure.main(['--source', str(source), '--write']) == 0
    probe = subprocess.run([sys.executable, '-c', 'import eeglayoutlab.sci.both as b; print(b.KIND)'],
                           cwd=str(tmp_path), env={**os.environ, 'PYTHONPATH': str(source)}, capture_output=True,
                           text=True, check=True)
    assert probe.stdout.strip() == 'package'
    package, plain = hashlib.sha256(b'KIND = "package"\n').hexdigest(), hashlib.sha256(b'P = 1\n').hexdigest()
    assert closure.files('one', source)['eeglayoutlab.sci.both'] == 'eeglayoutlab/sci/both/__init__.py'
    assert closure.files('one', str(source))['eeglayoutlab.sci.plain'] == 'eeglayoutlab/sci/plain.py'
    assert identity.closure_files(str(root), 'one')['eeglayoutlab.sci.both'] == 'src/eeglayoutlab/sci/both/__init__.py'
    assert code_identity.files(root, 'one')['eeglayoutlab.sci.both'] == source / 'eeglayoutlab/sci/both/__init__.py'
    for digests in (closure.digests('one', source), code_identity.digests(root, 'one'),
                    identity.code_digests(str(root), 'one'),
                    identity.code_digests(str(root), 'one', inputs=InputIntegrity(str(root)))):
        assert (digests['eeglayoutlab.sci.both'], digests['eeglayoutlab.sci.plain']) == (package, plain)


def test_the_manifest_is_written_checked_and_read_under_a_source_directory(tmp_path, capsys):
    source = tree(tmp_path, {
        'eeglayoutlab/__init__.py': 'A = 1\n', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': "import eeglayoutlab.sci.m\nif __name__ == '__main__':\n    pass\n",
        'eeglayoutlab/sci/__init__.py': '', 'eeglayoutlab/sci/m.py': 'X = 1\n', 'eeglayoutlab/sci/n.py': '',
    })
    assert closure.main(['--source', str(source), '--check']) == 1  # no manifest yet
    assert closure.main(['--source', str(source), '--write']) == 0
    assert closure.main(['--source', str(source), '--check']) == 0
    names = ('eeglayoutlab', 'eeglayoutlab.sci', 'eeglayoutlab.sci.m', 'eeglayoutlab.workers', 'eeglayoutlab.workers.one')
    assert closure.modules('one', source) == names
    found = closure.digests('one', source)
    assert list(found) == list(names)
    assert found['eeglayoutlab.sci.m'] == hashlib.sha256(b'X = 1\n').hexdigest()
    assert found['eeglayoutlab'] == hashlib.sha256(b'A = 1\n').hexdigest()
    # One byte of a module of the closure is another digest; a module outside it changes nothing.
    (source / 'eeglayoutlab/sci/m.py').write_text('X = 2\n', encoding='utf-8')
    (source / 'eeglayoutlab/sci/n.py').write_text('Y = 1\n', encoding='utf-8')
    changed = closure.digests('one', source)
    assert {name for name in names if changed[name] != found[name]} == {'eeglayoutlab.sci.m'}
    # A new import without a new manifest fails the check; the manifest still names the old closure.
    (source / 'eeglayoutlab/workers/one.py').write_text(
        "import eeglayoutlab.sci.m, eeglayoutlab.sci.n\nif __name__ == '__main__':\n    pass\n", encoding='utf-8')
    assert closure.main(['--source', str(source), '--check']) == 1 and 'not the closure' in capsys.readouterr().err
    assert closure.modules('one', source) == names
    with pytest.raises(ValueError, match="no worker 'two'"):
        closure.modules('two', source)
    (source / 'eeglayoutlab/sci/m.py').unlink()
    with pytest.raises(FileNotFoundError):
        closure.digests('one', source)
    (source / 'eeglayoutlab/workers' / closure.MANIFEST).write_text('{"schema": "other"}', encoding='utf-8')
    with pytest.raises(ValueError, match='not a manifest'):
        closure.recorded(source)


def test_the_service_and_the_workers_hash_the_same_closure(tmp_path):
    """What a key hashes is what a worker records: ``RadiusJobs._closed`` and ``cli.run.search_one`` compare a
    result's ``provenance.code_sha256`` with the identity's ``code`` entry for entry, so the two readers of the
    manifest must agree module for module."""
    from eeglayoutlab.adapters import code_identity
    from eeglayoutlab.jobs import identity
    from eeglayoutlab.jobs.integrity import InputIntegrity
    from eeglayoutlab.jobs.records import error_code

    assert code_identity.MANIFEST == f'src/eeglayoutlab/workers/{closure.MANIFEST}'
    assert code_identity.SCHEMA == closure.SCHEMA
    recorded = closure.recorded(SRC)['workers']
    declared = closure.recorded(SRC)['resources']
    inputs = InputIntegrity(str(ROOT))
    for worker, modules in recorded.items():
        science = code_identity.digests(ROOT, worker)
        service = identity.code_digests(str(ROOT), worker)
        assert list(science.items()) == list(service.items()), worker
        # The modules, then the resources they declare (slice 13, step 3).
        resources = [f'{closure.RESOURCES_DIRECTORY}/{name}' for name in declared[worker]]
        assert list(service) == [*modules, *resources] and service == closure.digests(worker, SRC), worker
        assert code_identity.modules(ROOT, worker) == tuple(modules), worker
        # Hashed as the other rows of an identity are (inside the root, memoized): the same.
        assert list(identity.code_digests(str(ROOT), worker, inputs=inputs).items()) == list(service.items()), worker
        # The same files: a package is its __init__.py for both.
        files = identity.closure_files(str(ROOT), worker)
        assert {module: path.relative_to(ROOT).as_posix()
                for module, path in code_identity.files(ROOT, worker).items()} == files, worker
        assert all(service[module] == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
                   for module, path in files.items()), worker
    # Several workers for the service: the union of their closures, sorted by module name.
    both = identity.code_digests(str(ROOT), 'run_source_reception_v2', 'inspect_reception_runtime')
    assert list(both) == sorted({*closure.files('run_source_reception_v2', SRC),
                                 *closure.files('inspect_reception_runtime', SRC)})
    assert [name for name in both if '/' in name] == [  # the resources after the modules, each once
        f'{closure.RESOURCES_DIRECTORY}/{name}'
        for name in sorted({*declared['run_source_reception_v2'], *declared['inspect_reception_runtime']})]
    assert both == {**code_identity.digests(ROOT, 'run_source_reception_v2'),
                    **code_identity.digests(ROOT, 'inspect_reception_runtime')}

    # A root of the test's own, with its manifest: the two sides agree there too.
    root = tmp_path / 'root'
    source = tree(root / 'src', {
        'eeglayoutlab/__init__.py': 'A = 1\n', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': "import eeglayoutlab.sci.m\nif __name__ == '__main__':\n    pass\n",
        'eeglayoutlab/sci/__init__.py': 'B = 2\n', 'eeglayoutlab/sci/m.py': 'X = 1\n', 'eeglayoutlab/sci/n.py': '',
    })
    assert closure.main(['--source', str(source), '--write']) == 0
    def sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()
    expected = {'eeglayoutlab': sha(b'A = 1\n'), 'eeglayoutlab.sci': sha(b'B = 2\n'), 'eeglayoutlab.sci.m': sha(b'X = 1\n'),
                'eeglayoutlab.workers': sha(b''),
                'eeglayoutlab.workers.one': sha((source / 'eeglayoutlab/workers/one.py').read_bytes())}

    def both_sides() -> list:
        return [list(code_identity.digests(root, 'one').items()), list(identity.code_digests(str(root), 'one').items()),
                list(identity.code_digests(str(root), 'one', inputs=InputIntegrity(str(root))).items())]
    assert both_sides() == [list(expected.items())] * 3
    # One byte of a module of the closure changes both the same way; a module outside it changes neither.
    (source / 'eeglayoutlab/sci/m.py').write_text('X = 2\n', encoding='utf-8')
    (source / 'eeglayoutlab/sci/n.py').write_text('Y = 1\n', encoding='utf-8')
    changed = {**expected, 'eeglayoutlab.sci.m': sha(b'X = 2\n')}
    assert both_sides() == [list(changed.items())] * 3

    def refused(worker: str = 'one') -> None:
        """Both sides fail: the service with its message, the worker with its own error."""
        with pytest.raises(identity.IdentityError) as error:
            identity.code_digests(str(root), worker)
        assert str(error.value) == identity.MANIFEST_ERROR
        with pytest.raises(identity.IdentityError) as error:
            identity.code_digests(str(root), worker, inputs=InputIntegrity(str(root)))
        assert str(error.value) == identity.MANIFEST_ERROR
        with pytest.raises((ValueError, FileNotFoundError)) as error:
            code_identity.digests(root, worker)
        assert not isinstance(error.value, identity.IdentityError)

    # A manifest that lacks the worker.
    refused('two')
    with pytest.raises(ValueError, match='does not record the code of the worker two'):
        code_identity.digests(root, 'two')
    # A module of the closure without its file: a missing input for the service, a missing file for the worker.
    (source / 'eeglayoutlab/sci/m.py').unlink()
    with pytest.raises(OSError) as missing:
        identity.code_digests(str(root), 'one')
    assert error_code(missing.value) == 'ENOENT'
    with pytest.raises(FileNotFoundError):
        identity.code_digests(str(root), 'one', inputs=InputIntegrity(str(root)))
    with pytest.raises(FileNotFoundError):
        code_identity.digests(root, 'one')
    (source / 'eeglayoutlab/sci/m.py').write_text('X = 2\n', encoding='utf-8')
    assert both_sides() == [list(changed.items())] * 3
    # A manifest of another schema, one that is not JSON, and none.
    manifest = source / 'eeglayoutlab/workers' / closure.MANIFEST
    good = manifest.read_text(encoding='utf-8')
    manifest.write_text(good.replace(closure.SCHEMA, 'eeglayoutlab-worker-closures/0'), encoding='utf-8')
    refused()
    manifest.write_text(good[:-3], encoding='utf-8')
    refused()
    manifest.unlink()
    refused()
    with pytest.raises(FileNotFoundError):
        code_identity.digests(root, 'one')
    manifest.write_text(good, encoding='utf-8')
    assert both_sides() == [list(changed.items())] * 3


def test_a_module_declares_the_resources_it_reads_and_the_reading_refuses_what_it_cannot_follow(tmp_path):
    """``RESOURCES`` (phase 4 plan, slice 13, step 3): a tuple or list at module level whose items are strings or
    names of module-level strings assigned before it, read without importing the module, in its order, each once."""
    source = tree(tmp_path, {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/sci/__init__.py': '',
        'eeglayoutlab/sci/a.py': "ATLAS = 'webapp/atlas.json'\nRESOURCES = (ATLAS, 'configs/x.json', ATLAS)\n",
        'eeglayoutlab/sci/b.py': 'X = 1\n',
        'eeglayoutlab/sci/c.py': "RESOURCES: tuple = ['configs/y.json']\n",
    })
    assert closure.declared(source, 'eeglayoutlab.sci.a') == ['webapp/atlas.json', 'configs/x.json']
    assert closure.declared(source, 'eeglayoutlab.sci.b') == []
    assert closure.declared(source, 'eeglayoutlab.sci.c') == ['configs/y.json']
    for text, message in (("RESOURCES = 'configs/x.json'\n", 'is not a tuple of names'),
                          ("import os\nRESOURCES = (os.sep,)\n", 'cannot follow'),
                          ("RESOURCES = (LATER,)\nLATER = 'configs/x.json'\n", 'cannot follow'),
                          ("RESOURCES = ('configs/' + 'x.json',)\n", 'cannot follow'),
                          ("RESOURCES = ('configs/x.json',)\nRESOURCES = ()\n", 'a second RESOURCES'),
                          # Not at the top of the module, extended, or a name bound again to what is not a string
                          # (the review of slice 13): refused, not left unread or read stale.
                          ("if True:\n    RESOURCES = ('configs/x.json',)\n", 'not assigned at the top'),
                          ("try:\n    RESOURCES = ('configs/x.json',)\nexcept OSError:\n    pass\n",
                           'not assigned at the top'),
                          ("def f():\n    RESOURCES = ('configs/x.json',)\n", 'not assigned at the top'),
                          ("RESOURCES = ('configs/x.json',)\nRESOURCES += ('configs/y.json',)\n", 'extended'),
                          ("NAME = 'configs/x.json'\nNAME = NAME.upper()\nRESOURCES = (NAME,)\n", 'cannot follow'),
                          # A name bound once more anywhere (under a condition, by an import, in a function that
                          # declares it global) is not provably the string (plan 0006, slice 3, its review).
                          ("NAME = 'configs/x.json'\nif X:\n    NAME = 'configs/y.json'\nRESOURCES = (NAME,)\n",
                           'cannot follow'),
                          ("NAME = 'configs/x.json'\nfrom other import NAME\nRESOURCES = (NAME,)\n", 'cannot follow'),
                          ("NAME = 'configs/x.json'\ndef f():\n    global NAME\n    NAME = 'configs/y.json'\n"
                           "RESOURCES = (NAME,)\n", 'cannot follow'),
                          ("NAME = 'configs/x.json'\nfor NAME in ():\n    pass\nRESOURCES = (NAME,)\n",
                           'cannot follow'),
                          ("from x import y as RESOURCES\nRESOURCES = ('configs/x.json',)\n", 'bound again'),
                          ("RESOURCES = ('../x.json',)\n", 'is not the name of a resource'),
                          ("RESOURCES = ('/x.json',)\n", 'is not the name of a resource'),
                          ("RESOURCES = ('configs//x.json',)\n", 'is not the name of a resource'),
                          ("RESOURCES = ('',)\n", 'is not the name of a resource')):
        tree(tmp_path, {'eeglayoutlab/sci/bad.py': text})
        with pytest.raises(ValueError, match=message):
            closure.declared(source, 'eeglayoutlab.sci.bad')
    with pytest.raises(FileNotFoundError):
        closure.declared(source, 'eeglayoutlab.sci.none')


def test_every_module_of_a_closure_declares_the_resources_it_names():
    """A module of a worker's closure that names a resource of the package (a string equal to its name) declares it,
    so no file a worker reads is left out of its keys; the catalogue (``adapters.resources``, which names them all and
    reads none) declares nothing. Every declared name is a resource, and the manifest records each worker's."""
    from eeglayoutlab.adapters import resources

    assert closure.RESOURCES_DIRECTORY == resources.DIRECTORY and not hasattr(resources, closure.DECLARATION)
    manifest = closure.recorded(SRC)
    assert set(manifest['resources']) == set(manifest['workers'])
    for worker, modules in manifest['workers'].items():
        union: set[str] = set()
        for module in modules:
            declared = closure.declared(SRC, module)
            assert set(declared) <= set(resources.NAMES), module
            union |= set(declared)
            if module == 'eeglayoutlab.adapters.resources':
                assert declared == [], module
                continue
            path = next(SRC / relative for relative in closure.module_path(module) if (SRC / relative).is_file())
            named = {node.value for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
                     if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in resources.NAMES}
            assert named <= set(declared), (worker, module, sorted(named - set(declared)))
        assert manifest['resources'][worker] == sorted(union), worker
    # The files a design evaluation's keys name; the radius search's configuration, which nothing reads, is in none.
    assert manifest['resources']['design_evaluation'] == [
        'configs/conductivity_scenarios.json', 'configs/ernie_fem_point_pilot.json',
        'webapp/public/data/ernie-mni-mapping.json', 'webapp/public/models/ernie/source-roi.json']
    assert manifest['resources']['run_source_reception_v2'] == [
        'configs/conductivity_scenarios.json', 'configs/ernie_fem_point_pilot.json',
        'webapp/public/models/ernie/source-roi-definition.json', 'webapp/public/models/ernie/source-roi.json']
    assert 'configs/single_head_optimization.json' not in {name for names in manifest['resources'].values()
                                                           for name in names}


def test_a_declared_resource_is_in_the_code_of_every_worker_whose_closure_reads_it(tmp_path):
    """The service's key and the worker's own reading name a declared resource the same way, after the modules, and
    one byte of it changes the code of the workers that read it and of no other."""
    from eeglayoutlab.adapters import code_identity
    from eeglayoutlab.jobs import identity
    from eeglayoutlab.jobs.integrity import InputIntegrity
    from eeglayoutlab.jobs.records import error_code

    root = tmp_path / 'root'
    source = tree(root / 'src', {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': "import eeglayoutlab.sci.m\nif __name__ == '__main__':\n    pass\n",
        'eeglayoutlab/workers/two.py': "if __name__ == '__main__':\n    pass\n",
        'eeglayoutlab/sci/__init__.py': '',
        'eeglayoutlab/sci/m.py': "CONFIG = 'configs/c.json'\nRESOURCES = (CONFIG, 'webapp/a.json')\n",
        'eeglayoutlab/resources/configs/c.json': '{}', 'eeglayoutlab/resources/webapp/a.json': 'atlas',
    })
    assert closure.main(['--source', str(source), '--write']) == 0
    assert closure.recorded(source)['resources'] == {'one': ['configs/c.json', 'webapp/a.json'], 'two': []}

    def sides(worker: str) -> list:
        return [list(code_identity.digests(root, worker).items()), list(identity.code_digests(str(root), worker).items()),
                list(identity.code_digests(str(root), worker, inputs=InputIntegrity(str(root))).items())]

    def sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    first, other = sides('one'), sides('two')
    assert first == [first[0]] * 3 and other == [other[0]] * 3
    assert first[0][-2:] == [('eeglayoutlab/resources/configs/c.json', sha(b'{}')),
                             ('eeglayoutlab/resources/webapp/a.json', sha(b'atlas'))]
    assert [name for name, _ in first[0][:-2]] == list(closure.recorded(source)['workers']['one'])
    assert not [name for name, _ in other[0] if '/' in name]  # a worker that reads none names none
    (source / 'eeglayoutlab/resources/webapp/a.json').write_text('another atlas', encoding='utf-8')
    after = sides('one')
    assert after == [[*first[0][:-1], ('eeglayoutlab/resources/webapp/a.json', sha(b'another atlas'))]] * 3
    assert sides('two') == other
    # A declared resource without its file fails both sides, as a module without its file does.
    (source / 'eeglayoutlab/resources/configs/c.json').unlink()
    with pytest.raises(OSError) as missing:
        identity.code_digests(str(root), 'one')
    assert error_code(missing.value) == 'ENOENT'
    with pytest.raises(FileNotFoundError):
        identity.code_digests(str(root), 'one', inputs=InputIntegrity(str(root)))
    with pytest.raises(FileNotFoundError):
        code_identity.digests(root, 'one')
    # A manifest that records no resources is not this schema's: both sides refuse it.
    manifest = source / 'eeglayoutlab/workers' / closure.MANIFEST
    recorded = json.loads(manifest.read_text(encoding='utf-8'))
    del recorded['resources']
    manifest.write_text(json.dumps(recorded), encoding='utf-8')
    with pytest.raises(identity.IdentityError) as error:
        identity.code_digests(str(root), 'two')
    assert str(error.value) == identity.MANIFEST_ERROR
    with pytest.raises(ValueError, match='does not record the code of the worker two'):
        code_identity.digests(root, 'two')


LOADED = ('import importlib, json, sys\n'
          'importlib.import_module(sys.argv[1])\n'
          'print(json.dumps(sorted(name for name in sys.modules '
          'if name.split(".")[0] == "eeglayoutlab")))\n')


@NUMERICAL
@pytest.mark.parametrize('worker', sorted(closure.recorded(SRC)['workers']))
def test_importing_a_worker_loads_no_module_of_the_project_outside_its_closure(worker, tmp_path):
    environment = {**os.environ, 'PYTHONPATH': str(SRC), 'PYTHONDONTWRITEBYTECODE': '1'}
    done = subprocess.run([sys.executable, '-c', LOADED, f'eeglayoutlab.workers.{worker}'], capture_output=True,
                          text=True, timeout=120, cwd=tmp_path, env=environment)
    assert done.returncode == 0, done.stderr[-2000:]
    loaded = set(json.loads(done.stdout.strip().splitlines()[-1]))
    listed = set(closure.modules(worker, SRC))
    assert loaded <= listed, sorted(loaded - listed)
    assert f'eeglayoutlab.workers.{worker}' in loaded
