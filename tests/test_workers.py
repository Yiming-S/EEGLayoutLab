"""The workers are modules of ``eeglayoutlab.workers`` and are started as such (phase 4 plan, slice 3).

- ``jobs.launch`` turns a worker's root-relative file into ``-m <module>`` with ``R/src`` first on the import path,
  and any other file into a script path with the environment unchanged.
- Each worker sets its thread variables, with the values the scripts had, and ``sys.dont_write_bytecode`` before it
  imports anything that is not the standard library.
- A worker imports nothing of ``eeglayoutlab`` but its own package and the science (``core``, ``forward``,
  ``adapters``, ``workflows``; phase 4, slices 6 and 7): the compute interpreter has neither the service nor its
  dependencies.
- Started as the service starts it, a worker module answers on its protocol, and its scientific root is the tree
  that holds the ``eeglayoutlab`` it imported, also when that root's ``src`` is a link (the two head builders
  differ: they read their root from their own file's real place, as the scripts did).
- The start does not depend on the working directory, which is off the import path, and writes no bytecode.
- The scripts are gone; the names the service starts are the modules' files, every worker has a closure in the
  manifest, and neither the service nor the science package keeps a list of code files (phase 4 plan, slice 5).
- The two head builders are workers too (phase 4 plan, slice 7, decision 5): the service starts them for a personal
  head as modules, and they keep the lines they had as scripts, in the scripts' order (``BUILDERS``).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from eeglayoutlab.adapters import paths, resources
from eeglayoutlab.jobs import (bundle, design, editor, extensions, formats, head_search, identity, launch, radius,
                               reception, runtime_digest)
from eeglayoutlab.cli import run as cli_run
from eeglayoutlab.server import personal_heads
from eeglayoutlab.workers import closure

ROOT = Path(__file__).resolve().parents[1]
WORKERS = ROOT / 'src/eeglayoutlab/workers'
THREADS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')
RADIUS_THREADS = (*THREADS, 'NUMEXPR_NUM_THREADS')
# worker: (the variables it sets, their value, whether a value already there stays). The values of the scripts
# they were; the two inspectors and the history export set none (the service's environment gives theirs). For the
# two head builders: what holds once the module is imported (``BUILDERS`` has how they get there).
SETTINGS = {
    'build_head_package': (THREADS, '1', False),
    'build_scalp_node_table': (THREADS, '1', False),
    'design_evaluation': (THREADS, '1', False),
    'personal_head_evaluation': (THREADS, '1', False),
    'electrode_editor': (THREADS, '1', False),
    'run_local_radius_compute': (RADIUS_THREADS, '2', False),
    'run_head_radius_compute': (RADIUS_THREADS, '2', False),
    'run_shared_radius_compute': (RADIUS_THREADS, '2', False),
    'run_source_reception': (RADIUS_THREADS, '2', False),
    'run_source_reception_v2': (RADIUS_THREADS, '1', False),
    'eeg_data': (THREADS, '1', True),
    'export_history_coordinates': ((), None, False),
    'inspect_reception_runtime': ((), None, False),
    'inspect_reception_runtime_snapshot': ((), None, False),
    # The probe of plugins (plan 0006, slice 5): one thread, as an evaluation's, for what a plugin's import starts.
    'extension_probe': (THREADS, '1', False),
    # The coordinate-format worker (slice 10): one thread, as the probe's.
    'coordinate_format': (THREADS, '1', False),
}
# The two head builders keep their lines as the scripts had them, which is not the other workers' order: the thread
# variables, the root's ``src`` put on the import path (a table shard is started by the file's path in isolated
# mode, and a maintainer may start a builder so), numpy, and only then ``sys.dont_write_bytecode``, where the
# evaluation module's import set it until slice 4 (the start's environment says it from the first line). builder:
# its loops over the thread variables in order, each (value, whether a value already there stays); the head builder
# leaves a value that is there until numpy is loaded and sets one thread after it.
BUILDERS = {
    'build_head_package': (('1', True), ('1', False)),
    'build_scalp_node_table': (('1', False),),
}
# Not workers: the snapshot inspector's observations, and the reader of the workers' import closures.
HELPERS = {'runtime_identity_watch', 'closure'}
# The sub-packages of eeglayoutlab that a worker may import: its own and the science; and the interface of plugins
# (``eeglayoutlab.plugins``, a module of no package here), which the evaluation's worker imports since plan 0006,
# slice 7, so that every key of an evaluation holds it (tests/test_worker_closure.py, ``SCIENCE``).
SCIENCE = ('workers', 'core', 'forward', 'adapters', 'workflows', 'plugins')
NUMERICAL = pytest.mark.skipif(any(importlib.util.find_spec(name) is None for name in ('numpy', 'scipy', 'threadpoolctl')),
                               reason='the workers import numpy, SciPy and threadpoolctl')


def test_the_package_holds_the_workers_and_the_scripts_are_gone():
    modules = {path.stem for path in WORKERS.glob('*.py')} - {'__init__'}
    assert modules == set(SETTINGS) | HELPERS
    for name in (*modules, 'reception_forward_provider', 'source_reception', 'source_reception_v2'):
        assert not (ROOT / 'scripts' / f'{name}.py').exists(), name


def test_a_file_under_src_is_started_as_its_module_and_any_other_as_a_script():
    script = launch.worker('design_evaluation')
    assert script == 'src/eeglayoutlab/workers/design_evaluation.py' and (ROOT / script).is_file()
    assert launch.module(script) == 'eeglayoutlab.workers.design_evaluation'
    assert launch.target('/r', script) == ['-m', 'eeglayoutlab.workers.design_evaluation']
    assert launch.MODULE_ENV == {'PYTHONSAFEPATH': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
    # The code tree C comes first (phase 4, slice 13): a root that holds no package (``/r``) runs this package's
    # directory, and the worker is told C and the root, under the names the worker reads.
    assert (launch.CODE_TREE_ENVIRONMENT, launch.ROOT_ENVIRONMENT) == (paths.CODE_TREE_ENVIRONMENT, paths.ROOT_ENVIRONMENT)
    assert f"_os.environ.get('{launch.CODE_TREE_ENVIRONMENT}')" in (WORKERS / '__init__.py').read_text(encoding='utf-8')
    package = str(ROOT / 'src')
    named = {paths.CODE_TREE_ENVIRONMENT: package, paths.ROOT_ENVIRONMENT: '/r'}
    assert launch.environment('/r', script, {'A': 'b'}) == {'A': 'b', 'PYTHONPATH': package, **named,
                                                         **launch.MODULE_ENV, **launch.data_directories('/r')}
    assert launch.environment('/r', script, {'PYTHONPATH': '/x'})['PYTHONPATH'] == os.pathsep.join([package, '/x'])
    assert launch.environment('/r/sub/..', script, {})[paths.ROOT_ENVIRONMENT] == '/r'
    # A root that holds the package runs its own: R/src first, before anything an inherited path names.
    for root in (str(ROOT), f'{ROOT}/sub/..'):
        started = launch.environment(root, script, {'PYTHONPATH': '/x'})
        assert started['PYTHONPATH'] == os.pathsep.join([package, '/x']) == os.pathsep.join([f'{ROOT}/src', '/x'])
        assert (started[paths.CODE_TREE_ENVIRONMENT], started[paths.ROOT_ENVIRONMENT]) == (package, str(ROOT))
        assert launch.path(root, script) == str(ROOT / script)
    # The two settings hold whatever the service's own environment says.
    assert launch.environment('/r', script, {'PYTHONSAFEPATH': '', 'PYTHONDONTWRITEBYTECODE': ''})['PYTHONSAFEPATH'] == '1'
    given = {'A': 'b'}
    assert launch.environment('/r', script, given) is not given and given == {'A': 'b'}
    # A script: its path under the root, by the caller's own join, and the environment as it is but for where the
    # data is, which every worker is told.
    for other in ('scripts/design_evaluation.py', 'tools/worker.py', 'src/notes.txt', 'srcs/a.py'):
        assert launch.module(other) is None
        assert launch.target('/r', other) == [f'/r/{other}']
        assert launch.environment('/r', other, {'A': 'b', 'PYTHONPATH': '/x'}) == {
            'A': 'b', 'PYTHONPATH': '/x', **launch.data_directories('/r')}
        assert launch.path('/r', other) == f'/r/{other}'
    assert launch.target('/r/./', 'scripts/a.py', lambda root, script: f'<{root}|{script}>') == ['</r/./|scripts/a.py>']



def test_a_code_tree_in_site_packages_is_named_and_not_put_on_the_path(monkeypatch):
    """C in a ``site-packages`` or ``dist-packages`` directory: the worker's interpreter imports its own package, so
    the directory is not put first, where it would put every distribution before the standard library; it is still
    named to the worker, which stops if its package is another (slice 13)."""
    script = launch.worker('design_evaluation')
    for tree in ('/p/lib/python3.11/site-packages', '/usr/lib/python3/dist-packages'):
        monkeypatch.setattr(resources, '_PACKAGE_TREE', Path(tree))
        started = launch.environment('/r', script, {'PYTHONPATH': '/x'})
        assert started['PYTHONPATH'] == '/x' and started[paths.CODE_TREE_ENVIRONMENT] == tree
        assert 'PYTHONPATH' not in launch.environment('/r', script, {})
        assert launch.path('/r', script) == f'{tree}/eeglayoutlab/workers/design_evaluation.py'


def test_a_worker_that_imported_another_package_stops_before_it_computes(tmp_path):
    """``python -m`` imports ``eeglayoutlab.workers`` before the worker's first line; a package that is not in the
    code tree the service named stops the start there, with that tree and its own place."""
    script = launch.worker('eeg_data')
    inherited = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
    started = launch.environment(str(ROOT), script, inherited)
    for named, stops in ((str(tmp_path), True), (str(ROOT / 'src'), False), (f'{ROOT}/src/../src', False)):
        done = subprocess.run([sys.executable, '-u', *launch.target(str(ROOT), script)], input='{}', capture_output=True,
                              text=True, timeout=60, cwd=tmp_path, env={**started, paths.CODE_TREE_ENVIRONMENT: named})
        assert ('不在服务指定的代码树' in done.stderr) is stops, done.stderr[-2000:]
        if stops:
            assert done.returncode == 1 and named in done.stderr and str(ROOT / 'src/eeglayoutlab') in done.stderr

# The hand-kept lists of code files, which left with the import closures (phase 4 plan, slice 5): by module, the
# names that are gone. The science's own lists are named with the file that holds the module now.
REMOVED_LISTS = {
    identity: ('WORKFLOW_BASE', 'DESIGN_WORKFLOW', 'DESIGN_CODE_FILES', 'RECEPTION_WORKFLOW', 'RECEPTION_V2_WORKFLOW',
               'EDITOR_WORKFLOW', 'PERSONAL_HEAD_WORKFLOW', 'HEAD_SEARCH_WORKFLOW', 'PERSONAL_HEAD_SEARCH_WORKFLOW',
               'RADIUS_WORKER_CODE', 'RADIUS_PRIOR_CODE', 'DATA_PRIOR_FILES'),
    radius: ('CODE_FILES', 'RADIUS_WORKER_CODE', 'RADIUS_PRIOR_CODE', 'PREVIOUS_SEARCH', 'SEARCH_CODE', 'SEARCH_MODULE',
             'previous_success'),
    reception: ('V1_CODE', 'V2_CODE', 'ATLAS_CODE', 'RECEPTION_WORKFLOW', 'RECEPTION_V2_WORKFLOW'),
    head_search: ('SHARED_WORKFLOW', 'HEAD_SEARCH_WORKFLOW', 'PERSONAL_HEAD_SEARCH_WORKFLOW'),
    editor: ('EDITOR_WORKFLOW',),
    design: ('DESIGN_WORKFLOW', 'DESIGN_CODE_FILES', 'PERSONAL_HEAD_WORKFLOW'),
    cli_run: ('CODE_FILES', 'RADIUS_PRIOR_CODE', 'PREVIOUS_SEARCH'),
}
REMOVED_SCIENCE_LISTS = {
    'workflows/head_search.py': ('CODE_FILES', 'PERSONAL_CODE_FILES', 'head_code_sha256'),
    'workflows/shared_radius_search.py': ('SHARED_CODE_FILES', 'CODE_FILES', 'PERSONAL_CODE_FILES'),
    'workflows/radius_search.py': ('dependency_names', 'prior_files'),
    'workflows/source_reception.py': ('DEPENDENCY_PATHS',),
    'workflows/source_reception_v2.py': ('DEPENDENCY_PATHS',),
    'forward/reception_forward_provider.py': ('CODE_PATHS',),
}


def test_the_service_names_the_modules_files_where_it_starts_a_worker_and_keeps_no_list_of_code():
    named = {
        'design_evaluation': [design.WORKER_SCRIPT, design.DesignJobs.script_name, bundle.ENTRYPOINTS['design_evaluation']],
        'personal_head_evaluation': [design.PERSONAL_WORKER_SCRIPT],
        'electrode_editor': [editor.WORKER_SCRIPT, editor.EditorJobs.script_name],
        'run_local_radius_compute': [radius.WORKER_SCRIPT, bundle.ENTRYPOINTS['cache']],
        'run_head_radius_compute': [radius.HEAD_WORKER_SCRIPT, launch.worker(head_search.HEAD_WORKER)],
        'run_shared_radius_compute': [head_search.SHARED_WORKER_SCRIPT, launch.worker(head_search.SHARED_WORKER)],
        'run_source_reception': [reception.V1_SCRIPT],
        'run_source_reception_v2': [reception.V2_SCRIPT],
        'inspect_reception_runtime': [runtime_digest.LEGACY_SCRIPT],
        'inspect_reception_runtime_snapshot': [runtime_digest.SNAPSHOT_SCRIPT],
        'export_history_coordinates': [bundle.HISTORY_SCRIPT],
        'eeg_data': [cli_run.EEG_DATA_WORKER_SCRIPT],
        'build_head_package': [personal_heads.SCRIPTS['builder']],
        'build_scalp_node_table': [personal_heads.SCRIPTS['table']],
        'extension_probe': [extensions.PROBE_SCRIPT],
        'coordinate_format': [formats.WORKER_SCRIPT],
    }
    assert set(personal_heads.SCRIPTS) == {'builder', 'table'}
    assert set(named) == set(SETTINGS)
    for name, values in named.items():
        assert set(values) == {f'src/eeglayoutlab/workers/{name}.py'}, name
    # Every worker has a closure in the manifest, which holds the worker's own module; the file the service hashes
    # for that module is the file it starts.
    recorded = closure.recorded(ROOT / 'src')['workers']
    declared = closure.recorded(ROOT / 'src')['resources']
    assert set(recorded) == set(SETTINGS)
    for name in SETTINGS:
        files = identity.closure_files(str(ROOT), name)
        # The modules, then the resources they declare, each the file of that name under src (slice 13, step 3).
        resources = [f'{closure.RESOURCES_DIRECTORY}/{resource}' for resource in declared[name]]
        assert list(files) == [*recorded[name], *resources] and recorded[name] == sorted(set(recorded[name])), name
        assert [files[resource] for resource in resources] == [f'src/{resource}' for resource in resources], name
        assert files[f'eeglayoutlab.workers.{name}'] == launch.worker(name) == named[name][0], name
        assert list(identity.code_digests(str(ROOT), name)) == list(files), name
    with pytest.raises(identity.IdentityError) as refused:
        identity.closure_files(str(ROOT), 'run_no_such_worker')
    assert str(refused.value) == identity.MANIFEST_ERROR
    # No hashed code file is a script: every file of every closure is a module under src/ that exists. The forward
    # inspector script, which the design identity named, is in no closure and no rule.
    hashed = {module: path for module, path in identity.closure_files(str(ROOT), *SETTINGS).items() if '/' not in module}
    assert len(hashed) > 50 and all(path.startswith('src/') and path.endswith('.py') for path in hashed.values())
    for path in hashed.values():
        assert (ROOT / path).is_file(), path
    assert hashed['eeglayoutlab.workflows'] == 'src/eeglayoutlab/workflows/__init__.py'  # a package is its __init__.py
    # The service keeps no list of code files: the names of the lists are gone, and its rules name no file beside
    # the closures (the region atlas, its definition and the configurations are declared by their readers and are in
    # ``code``; the radius search's configuration is in no identity: phase 4, slice 13, step 3).
    for module, names in REMOVED_LISTS.items():
        assert not [name for name in names if hasattr(module, name)], module.__name__
    rules = identity.CODE_RULES
    assert type(rules) is identity.CodeRules
    # (Python 3.13 gives a class ``__static_attributes__``, a tuple too: the places are the class's own names.)
    places = {name: value for name, value in vars(identity.CodeRules).items()
              if isinstance(value, tuple) and not name.startswith('__')}
    assert set(places) == {'design_workflow', 'design_code', 'design_config', 'scenario', 'personal_head',
                           'robustness', 'data_prior', 'reception_workflow', 'reception_code', 'reception_v2', 'atlas'}
    assert {name: value for name, value in places.items() if value} == {}
    assert not [name for name in ('ATLAS_FILE', 'ATLAS_DEFINITION_FILE', 'RADIUS_INPUTS') if hasattr(identity, name)]
    # Nor does the science package: its workers read the same manifest (``eeglayoutlab.adapters.code_identity``).
    for relative, names in REMOVED_SCIENCE_LISTS.items():
        tree = ast.parse((ROOT / 'src/eeglayoutlab' / relative).read_text(encoding='utf-8'))
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        used |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        assert not used & set(names), relative
        # The head search names its worker and inherits the reading from the radius computer.
        assert 'code_identity' in used or relative == 'workflows/head_search.py', relative
    head = ast.parse((ROOT / 'src/eeglayoutlab/workflows/head_search.py').read_text(encoding='utf-8'))
    assert [node.value.value for node in ast.walk(head) if isinstance(node, ast.Assign)
            and [getattr(target, 'id', None) for target in node.targets] == ['worker']] == ['run_head_radius_compute']


def _statements(name: str) -> list[ast.stmt]:
    return ast.parse((WORKERS / f'{name}.py').read_text(encoding='utf-8')).body


def _imported(node: ast.stmt) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        return [node.module or '']
    return []


@pytest.mark.parametrize('name', sorted(set(SETTINGS) - set(BUILDERS)))
def test_a_worker_sets_its_threads_before_it_imports_anything_numerical(name):
    names, value, keeps = SETTINGS[name]
    body = _statements(name)
    foreign = [index for index, node in enumerate(body)
               if any(module.split('.')[0] not in sys.stdlib_module_names for module in _imported(node))]
    loops = [(index, node) for index, node in enumerate(body) if isinstance(node, ast.For)
             and isinstance(node.iter, ast.Tuple) and all(isinstance(item, ast.Constant) for item in node.iter.elts)]
    flags = [index for index, node in enumerate(body) if isinstance(node, ast.Assign)
             and ast.unparse(node.targets[0]) == 'sys.dont_write_bytecode' and ast.unparse(node.value) == 'True']
    if not names:
        assert not loops
        return
    assert len(loops) == 1 and len(flags) == 1, name
    index, loop = loops[0]
    assert tuple(item.value for item in loop.iter.elts) == names
    variable = loop.target.id
    wanted = (f"os.environ.setdefault({variable}, '{value}')" if keeps else f"os.environ[{variable}] = '{value}'")
    assert [ast.unparse(node) for node in loop.body] == [wanted]
    assert foreign and index < flags[0] < min(foreign), name


@pytest.mark.parametrize('name', sorted(BUILDERS))
def test_a_builder_keeps_the_order_of_the_script_it_was(name):
    """Threads, then the root's ``src`` on the import path, then numpy, then the bytecode flag, then the science:
    numpy is loaded under the thread variables of the first loop, and nothing of this project is imported before
    the last loop and the flag."""
    names, value, keeps = SETTINGS[name]
    assert (names, keeps) == (THREADS, False) and BUILDERS[name][-1] == (value, False)
    body = _statements(name)
    foreign = [index for index, node in enumerate(body)
               if any(module.split('.')[0] not in sys.stdlib_module_names for module in _imported(node))]
    loops = [(index, node) for index, node in enumerate(body) if isinstance(node, ast.For)
             and isinstance(node.iter, ast.Tuple) and all(isinstance(item, ast.Constant) for item in node.iter.elts)]
    flags = [index for index, node in enumerate(body) if isinstance(node, ast.Assign)
             and ast.unparse(node.targets[0]) == 'sys.dont_write_bytecode' and ast.unparse(node.value) == 'True']
    assert len(loops) == len(BUILDERS[name]) and len(flags) == 1, name
    for (index, loop), (wanted_value, stays) in zip(loops, BUILDERS[name]):
        assert tuple(item.value for item in loop.iter.elts) == THREADS
        variable = loop.target.id
        wanted = (f"os.environ.setdefault({variable}, '{wanted_value}')" if stays
                  else f"os.environ[{variable}] = '{wanted_value}'")
        assert [ast.unparse(node) for node in loop.body] == [wanted]
    # The first import that is not the standard library's is numpy, after the first loop; every other one is of
    # this project's science, after the last loop and the flag.
    numpy, science = foreign[0], foreign[1:]
    assert _imported(body[numpy]) == ['numpy'] and loops[0][0] < numpy < flags[0]
    assert science and all(module.split('.')[0] == 'eeglayoutlab' for index in science for module in _imported(body[index]))
    assert max(index for index, _ in loops) < flags[0] < min(science)
    # The root: the tree that holds ``src/``, three levels above the file's directory (``R/scripts`` was one), put
    # on the import path before anything is imported from it.
    lines = [ast.unparse(node) for node in body[:numpy]]
    root, path = 'SOURCE_ROOT = Path(__file__).resolve().parents[3]', "sys.path.insert(0, str(SOURCE_ROOT / 'src'))"
    assert root in lines and path in lines and loops[0][0] < lines.index(root) < lines.index(path)
    # A started builder runs ``main`` and nothing else; an import starts nothing.
    assert ast.unparse(body[-1]) == "if __name__ == '__main__':\n    raise SystemExit(main())"
    assert not [node for node in body[:-1] if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                and ast.unparse(node.value.func) != 'sys.path.insert']


@pytest.mark.parametrize('name', sorted(SETTINGS) + sorted(HELPERS))
def test_a_worker_imports_nothing_of_the_service(name):
    for node in ast.walk(ast.parse((WORKERS / f'{name}.py').read_text(encoding='utf-8'))):
        for module in _imported(node):
            assert not (isinstance(node, ast.ImportFrom) and node.level), f'{name}: a relative import'
            if module.split('.')[0] == 'eeglayoutlab':
                assert module == 'eeglayoutlab' or module.split('.')[1] in SCIENCE, f'{name} imports {module}'
    package = ast.parse((WORKERS / '__init__.py').read_text(encoding='utf-8'))
    # The package itself runs nothing but the check of where it was imported from (slice 13).
    assert [type(node) for node in package.body] == [ast.Expr, ast.Import, ast.If]
    assert ast.unparse(package.body[1]) == 'import os as _os'
    assert not [node for node in ast.walk(package.body[2]) if isinstance(node, (ast.Import, ast.ImportFrom))]
    assert ast.parse((ROOT / 'src/eeglayoutlab/__init__.py').read_text(encoding='utf-8')).body \
        and not any(_imported(node) for node in ast.parse((ROOT / 'src/eeglayoutlab/__init__.py').read_text()).body)


def _start(script: str, *arguments: str, stdin: str = '', cwd: Path = ROOT, **env: str) -> subprocess.CompletedProcess:
    """The worker ``script`` as the service starts it on this checkout, with this interpreter."""
    environment = {key: value for key, value in os.environ.items()
                   if key not in (*RADIUS_THREADS, 'PYTHONPATH', 'PYTHONDONTWRITEBYTECODE')}
    return subprocess.run([sys.executable, '-u', *launch.target(str(ROOT), script), *arguments], input=stdin,
                          capture_output=True, text=True, timeout=120, cwd=cwd,
                          env=launch.environment(str(ROOT), script, {**environment, **env}))


PROBE = ('import json, os, sys, importlib; module = importlib.import_module(sys.argv[1]); '
         'import eeglayoutlab; '
         'print(json.dumps({"threads": {name: os.environ.get(name) for name in sys.argv[2:]}, '
         '"bytecode": sys.dont_write_bytecode, "root": str(getattr(module, "ROOT", "")), '
         '"source_root": str(getattr(module, "SOURCE_ROOT", "")), '
         '"service": sorted(name for name in sys.modules if name.split(".")[0] == "eeglayoutlab"), '
         '"package": eeglayoutlab.__file__}))')


@NUMERICAL
@pytest.mark.parametrize('name', sorted(set(SETTINGS) - {'export_history_coordinates'}))
def test_importing_a_worker_in_a_fresh_process_sets_what_the_script_set(name, tmp_path):
    names, value, keeps = SETTINGS[name]
    module = f'eeglayoutlab.workers.{name}'
    environment = {key: item for key, item in os.environ.items()
                   if key not in (*RADIUS_THREADS, 'PYTHONPATH', 'PYTHONDONTWRITEBYTECODE')}
    environment = launch.environment(str(ROOT), launch.worker(name), {**environment, 'OMP_NUM_THREADS': '7'})
    done = subprocess.run([sys.executable, '-c', PROBE, module, *RADIUS_THREADS], capture_output=True, text=True,
                          timeout=120, cwd=tmp_path, env=environment)
    assert done.returncode == 0, done.stderr[-2000:]
    seen = json.loads(done.stdout)
    wanted = {variable: None for variable in RADIUS_THREADS}
    wanted['OMP_NUM_THREADS'] = '7'
    for variable in names:
        wanted[variable] = '7' if keeps and variable == 'OMP_NUM_THREADS' else value
    # The two inspectors set no thread variable themselves, and since slice 4 nothing they import does.
    assert seen.pop('threads') == wanted
    assert seen['bytecode'] is True  # from the start's environment for every worker, and from the workers' own line
    # The worker ran from this checkout's source, loaded nothing of the service, and its root is the tree of the
    # eeglayoutlab it imported, whatever the working directory.
    assert seen['package'] == str(ROOT / 'src/eeglayoutlab/__init__.py')
    # Of eeglayoutlab it loaded its own package and the science (phase 4, slices 6 and 7), all of it named by the
    # manifest of its import closure.
    assert set(seen['service']) <= set(closure.modules(name))
    assert not [loaded for loaded in seen['service'] if loaded.split('.')[1:2] not in ([], *([part] for part in SCIENCE))]
    if name in ('run_local_radius_compute', 'run_head_radius_compute', 'run_shared_radius_compute', 'eeg_data'):
        assert seen['root'] == str(ROOT)
    else:
        assert seen['root'] == ''
    # The builders name their root themselves, from their file's place; an import of one starts no build (the
    # probe's line is the only output, and nothing is left in the working directory).
    assert seen['source_root'] == (str(ROOT) if name in BUILDERS else '')
    assert not list(tmp_path.iterdir())


@NUMERICAL
@pytest.mark.parametrize('name,arguments,status,code', [
    ('run_local_radius_compute', (), 2, 'invalid_request'),
    ('run_head_radius_compute', (), 2, 'invalid_request'),
    ('run_head_radius_compute', ('--no-such-option',), 2, 'invalid_request'),
    ('run_shared_radius_compute', (), 2, 'invalid_request'),
])
def test_a_radius_worker_started_as_a_module_refuses_a_bad_request_on_its_protocol(name, arguments, status, code):
    done = _start(launch.worker(name), *arguments, stdin='{"mode": "no such mode"}')
    lines = [json.loads(line) for line in done.stdout.splitlines()]
    assert done.returncode == status and lines[-1]['type'] == 'error' and lines[-1]['code'] == code, done.stderr[-2000:]
    assert 'Traceback' not in done.stderr


@NUMERICAL
def test_the_other_workers_started_as_modules_answer_on_their_protocols(tmp_path):
    # Recorded EEG: an error event and status 1.
    done = _start(cli_run.EEG_DATA_WORKER_SCRIPT, stdin='{"action": "no such action"}')
    assert done.returncode == 1 and json.loads(done.stdout.splitlines()[-1]) == {
        'type': 'error', 'message': 'action must be summary or prior'}
    # Reception: argparse names the module's file as the script was named, and a missing request is an error event.
    for script, code in ((reception.V1_SCRIPT, 'source_reception_error'), (reception.V2_SCRIPT, 'source_reception_v2_error')):
        usage = _start(script)
        assert usage.returncode == 2 and f'usage: {Path(script).name}' in usage.stderr
        done = _start(script, '--repository-root', str(tmp_path), '--request', str(tmp_path / 'none.json'),
                      '--output', str(tmp_path / 'out.json'))
        event = json.loads(done.stdout.splitlines()[-1])
        assert done.returncode == 1 and event['type'] == 'error' and event['code'] == code
    # The history export: its message on stderr and status 2.
    done = _start(bundle.HISTORY_SCRIPT, '--repository-root', str(tmp_path), '--bank-sha256', 'no', '--indices', '[]')
    assert done.returncode == 2 and done.stdout == '' and 'bank_sha256 must be' in done.stderr
    # A personal-head evaluation without its head: an error event, as the design worker reports one.
    done = _start(design.PERSONAL_WORKER_SCRIPT, '--head-root', str(tmp_path / 'personal-none'), stdin='{}')
    assert done.returncode == 1 and '"type": "error"' in done.stdout and 'Traceback' not in done.stderr


@NUMERICAL
def test_the_builders_started_as_modules_read_their_arguments_and_build_nothing(tmp_path):
    """The two head builders as the service starts them (``server.personal_heads.default_commands`` and
    ``step_environment``): argparse names the module's file as the script was named, the options are the scripts',
    and a start that is refused, or is a preview, writes nothing."""
    builder, table = personal_heads.SCRIPTS['builder'], personal_heads.SCRIPTS['table']
    commands = personal_heads.default_commands(str(ROOT), sys.executable)
    assert commands == {'builder': [sys.executable, '-u', '-m', 'eeglayoutlab.workers.build_head_package'],
                        'table': [sys.executable, '-u', '-m', 'eeglayoutlab.workers.build_scalp_node_table']}
    environment = personal_heads.step_environment(str(ROOT), 'builder', {'A': 'b', 'PYTHONPATH': '/x'})
    assert environment == {'A': 'b', 'PYTHONPATH': os.pathsep.join([str(ROOT / 'src'), '/x']), **launch.MODULE_ENV,
                           paths.CODE_TREE_ENVIRONMENT: str(ROOT / 'src'), paths.ROOT_ENVIRONMENT: str(ROOT),
                           **personal_heads.STEP_ENV, **launch.data_directories(str(ROOT))}
    assert environment == launch.environment(str(ROOT), builder, {'A': 'b', 'PYTHONPATH': '/x', **personal_heads.STEP_ENV})
    for script, options in ((builder, ('--repository-root', '--package-root', '--head-id', '--m2m', '--t1', '--t2',
                                       '--charm-resume', '--charm-forceqform', '--ernie-m2m', '--dataset', '--subject',
                                       '--execute')),
                            (table, ('--repository-root', '--jobs', '--block-size', '--method', '--execute', '--verify',
                                     '--conductivity-scenario', '--head'))):
        usage = _start(script, '--help', cwd=tmp_path)
        assert usage.returncode == 0 and usage.stdout.startswith(f'usage: {Path(script).name}'), usage.stderr[-2000:]
        assert all(option in usage.stdout for option in options)
        assert f'-m eeglayoutlab.workers.{Path(script).stem}' in usage.stdout  # the docstring's own commands
        assert 'scripts/' not in usage.stdout
    # The head builder without its arguments, and a personal head without its folder: refused before the plan line.
    done = _start(builder, cwd=tmp_path)
    assert done.returncode == 2 and done.stdout == '' and f'usage: {Path(builder).name}' in done.stderr
    done = _start(builder, '--repository-root', str(tmp_path), '--head-id', 'personal-0123456789ab', '--t1', 'none.nii.gz',
                  '--dataset', 'd', '--subject', 's', '--execute', cwd=tmp_path)
    assert done.returncode == 1 and done.stdout == '' and '--package-root' in done.stderr
    # Its preview: the plan line with the place of the package under the root it was given, and no file.
    done = _start(builder, '--repository-root', str(tmp_path), '--head-id', 'h1', '--m2m', 'm2m_h1', '--dataset', 'd',
                  '--subject', 's', cwd=tmp_path)
    assert done.returncode == 0, done.stderr[-2000:]
    assert [json.loads(line) for line in done.stdout.splitlines()] == [{
        'stage': 'plan', 'head_id': 'h1', 'output': str(Path(os.path.realpath(tmp_path)) / 'results/v2/heads/h1'),
        'charm': False, 'execute': False}]
    # The table builder: a number of jobs it refuses, before anything is read.
    done = _start(table, '--repository-root', str(tmp_path), '--jobs', '0', cwd=tmp_path)
    assert done.returncode == 2 and done.stdout == '' and '--jobs and --block-size must be between 1 and 16' in done.stderr
    assert not list(tmp_path.iterdir()) and 'Traceback' not in done.stderr


def test_a_stand_in_under_the_roots_source_is_what_python_m_finds(tmp_path):
    """The root's ``src`` is first on the import path: a root's own worker runs, not this checkout's, even when
    the inherited path names this checkout."""
    import worker_files

    script = launch.worker('design_evaluation')
    worker_files.plant(tmp_path, script, 'import os, sys\nprint(os.getcwd(), __name__, sys.argv[1:])\n')
    assert (tmp_path / 'src/eeglayoutlab/__init__.py').read_text() == ''
    assert (tmp_path / 'src/eeglayoutlab/workers/__init__.py').read_text() == ''
    inherited = {**os.environ, 'PYTHONPATH': str(ROOT / 'src')}
    done = subprocess.run([sys.executable, *worker_files.command(tmp_path, script, 'x')], capture_output=True, text=True,
                          timeout=60, cwd=tmp_path, env=launch.environment(str(tmp_path), script, inherited))
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == [os.path.realpath(tmp_path), '__main__', "['x']"]
    # The Node host's place is a script and gets no package beside it.
    worker_files.plant(tmp_path, 'scripts/design_evaluation.py', 'print(1)\n')
    assert sorted(path.name for path in (tmp_path / 'scripts').iterdir()) == ['design_evaluation.py']
    assert worker_files.command(tmp_path, 'scripts/design_evaluation.py') == ['-u', f'{tmp_path}/scripts/design_evaluation.py']


STAND_IN = ('import json, os, sys\n'
            'import hashlib  # a module the directory it is started in also offers\n'
            'print(json.dumps({"cwd": os.getcwd(), "first": sys.path[0], "hashlib": hashlib.__file__, '
            '"package": sys.modules["eeglayoutlab"].__file__, "flag": sys.flags.dont_write_bytecode, '
            '"safe": sys.flags.safe_path}))\n')


def test_a_start_does_not_depend_on_the_working_directory_and_writes_no_bytecode(tmp_path):
    """``python -m`` alone would put the working directory before ``R/src``, and would compile the package and the
    worker into R before the worker's first line runs. A start is not always made in R (the history export runs
    where the service was started), so neither may hold: from a directory that offers its own ``hashlib`` and its
    own ``eeglayoutlab``, with the service's environment, the root's worker runs, imports the real modules and
    leaves no file behind."""
    import worker_files

    root, elsewhere = tmp_path / 'root', tmp_path / 'elsewhere'
    script = launch.worker('export_history_coordinates')
    worker_files.plant(root, script, STAND_IN)
    (elsewhere / 'eeglayoutlab/workers').mkdir(parents=True)
    for name in ('hashlib.py', 'eeglayoutlab/__init__.py', 'eeglayoutlab/workers/__init__.py',
                 'eeglayoutlab/workers/export_history_coordinates.py'):
        (elsewhere / name).write_text('raise SystemExit("the working directory was imported from")\n')
    before = sorted(path.relative_to(root).as_posix() for path in root.rglob('*'))
    service = {key: value for key, value in os.environ.items()
               if key not in ('PYTHONPATH', 'PYTHONDONTWRITEBYTECODE', 'PYTHONSAFEPATH')}
    for cwd in (elsewhere, root):
        done = subprocess.run([sys.executable, *launch.target(str(root), script)], capture_output=True, text=True,
                              timeout=60, cwd=cwd, env=launch.environment(str(root), script, service))
        assert done.returncode == 0, done.stderr
        seen = json.loads(done.stdout)
        assert seen['cwd'] == os.path.realpath(cwd) and seen['first'] == str(root / 'src')
        assert seen['package'] == str(root / 'src/eeglayoutlab/__init__.py')
        assert Path(seen['hashlib']).parent != elsewhere and seen['flag'] == 1 and seen['safe'] is True
    assert sorted(path.relative_to(root).as_posix() for path in root.rglob('*')) == before  # no __pycache__
    # Without the two settings the same start, as ``python -m`` makes it, would do both.
    plain = subprocess.run([sys.executable, *launch.target(str(root), script)], capture_output=True, text=True,
                           timeout=60, cwd=elsewhere, env={**service, 'PYTHONPATH': str(root / 'src')})
    assert plain.returncode != 0 and 'the working directory was imported from' in plain.stderr


@NUMERICAL
@pytest.mark.parametrize('name', ['run_local_radius_compute', 'run_head_radius_compute', 'run_shared_radius_compute',
                                  'eeg_data'])
def test_a_root_whose_source_tree_is_a_link_is_still_the_workers_root(name, tmp_path):
    """The script took R from its own place in ``R/scripts``; the module takes it from two levels above
    ``eeglayoutlab`` as the import path names it. A root with ``src`` linked to another tree's is therefore still
    that root (its real path), not the tree the link points into, whose data the worker would otherwise read."""
    real = tmp_path / 'real'
    real.mkdir()
    (real / 'src').symlink_to(ROOT / 'src')
    linked = tmp_path / 'linked'
    linked.symlink_to(real)  # the root itself named through a link, as a script's own path could be
    probe = (f'import json, importlib; module = importlib.import_module("eeglayoutlab.workers.{name}"); '
             'import eeglayoutlab; print(json.dumps([str(module.ROOT), eeglayoutlab.__file__]))')
    script = launch.worker(name)
    for root in (real, linked):
        done = subprocess.run([sys.executable, '-c', probe], capture_output=True, text=True, timeout=120, cwd=tmp_path,
                              env=launch.environment(str(root), script, os.environ))
        assert done.returncode == 0, done.stderr[-2000:]
        found, science = json.loads(done.stdout)
        assert found == os.path.realpath(real) != str(ROOT)
        assert science == str(root / 'src/eeglayoutlab/__init__.py')


@NUMERICAL
@pytest.mark.parametrize('name', sorted(BUILDERS))
def test_a_builder_takes_its_root_from_its_own_files_real_place(name, tmp_path):
    """Not the rule of the workers above: a builder reads its root from its own file with links followed, as the
    script did from ``R/scripts``, so in a root whose ``src`` is a link it names the tree the link points into. That
    root is where its code is hashed (the same files) and the default of ``--repository-root``, which the service
    gives at every step (``tests/service/test_personal_heads.py``)."""
    real = tmp_path / 'real'
    real.mkdir()
    (real / 'src').symlink_to(ROOT / 'src')
    probe = (f'import json, importlib; module = importlib.import_module("eeglayoutlab.workers.{name}"); '
             'import eeglayoutlab; print(json.dumps([str(module.SOURCE_ROOT), module.__file__, eeglayoutlab.__file__]))')
    script = launch.worker(name)
    done = subprocess.run([sys.executable, '-c', probe], capture_output=True, text=True, timeout=120, cwd=tmp_path,
                          env=launch.environment(str(real), script, os.environ))
    assert done.returncode == 0, done.stderr[-2000:]
    found, file, science = json.loads(done.stdout)
    assert file == str(real / script) and science == str(real / 'src/eeglayoutlab/__init__.py')
    assert found == str(ROOT) != os.path.realpath(real)


@NUMERICAL
def test_a_table_shard_is_started_by_the_files_path_and_runs_its_roots_package(tmp_path):
    """The table builder starts each shard as ``python -I <its own file> --shard ...``. Isolated mode ignores
    ``PYTHONPATH``, so a shard cannot be a module start: the file puts its root's ``src`` on the import path itself,
    before it imports anything of this project. In a root that holds what the closures name, a start by the path
    therefore runs that root's package, whatever else is importable, and leaves no bytecode there."""
    script = personal_heads.SCRIPTS['table']
    build = [node for node in _statements('build_scalp_node_table')
             if isinstance(node, ast.FunctionDef) and node.name == 'build']
    commands = [ast.unparse(node.value) for node in ast.walk(build[0]) if isinstance(node, ast.Assign)
                and [getattr(target, 'id', None) for target in node.targets] == ['command']]
    assert len(build) == 1 and len(commands) == 1
    assert commands[0].startswith("[sys.executable, '-I', str(Path(__file__).resolve()), '--repository-root', str(root), "
                                  "'--shard', f'{index}/{jobs}', '--staging', str(staging), ")
    root = tmp_path / 'root'
    copied = closure.copy_root_files(ROOT / 'src', root / 'src')
    assert script[len('src/'):] in copied and not (root / 'scripts').exists()
    real = Path(os.path.realpath(root))
    probe = ('import json, runpy, sys; module = runpy.run_path(sys.argv[1], run_name="shard"); import eeglayoutlab; '
             'print(json.dumps([sys.flags.isolated, sys.path[0], eeglayoutlab.__file__, str(module["SOURCE_ROOT"]), '
             'sys.dont_write_bytecode]))')
    environment = {**os.environ, 'PYTHONPATH': str(tmp_path / 'elsewhere')}
    done = subprocess.run([sys.executable, '-I', '-c', probe, str(root / script)], capture_output=True, text=True,
                          timeout=120, cwd=tmp_path, env=environment)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.loads(done.stdout) == [1, str(real / 'src'), str(real / 'src/eeglayoutlab/__init__.py'), str(real), True]
    # The start itself, with arguments the builder refuses before it reads anything.
    done = subprocess.run([sys.executable, '-I', str(root / script), '--repository-root', str(tmp_path / 'none'),
                           '--jobs', '0'], capture_output=True, text=True, timeout=120, cwd=tmp_path, env=environment)
    assert done.returncode == 2 and done.stdout == '' and 'Traceback' not in done.stderr
    assert '--jobs and --block-size must be between 1 and 16' in done.stderr
    assert not list(root.rglob('__pycache__')) and not (tmp_path / 'none').exists()


def test_the_history_export_runs_the_roots_module_from_the_services_directory(tmp_path, monkeypatch):
    """``jobs.bundle`` starts the export where the service runs, not in R (as the Node host did): the start is the
    module of the root, with the root's source first on the import path and the working directory off it."""
    import worker_files
    from eeglayoutlab.schemas import jsjson

    root, elsewhere = tmp_path / 'root', tmp_path / 'service'
    elsewhere.mkdir()
    (elsewhere / 'hashlib.py').write_text('raise SystemExit("the working directory was imported from")\n')
    worker_files.plant(root, bundle.HISTORY_SCRIPT, (
        'import hashlib, json, os, sys\n'
        'print(json.dumps({"xyz_mm": {"0": [os.getcwd(), sys.argv[1:], sys.path[0], hashlib.__name__, '
        '{name: os.environ.get(name) for name in ("PYTHONPATH", "PYTHONSAFEPATH", "PYTHONDONTWRITEBYTECODE", '
        '"OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")}], "1": None}}))\n'))
    monkeypatch.chdir(elsewhere)
    monkeypatch.delenv('PYTHONPATH', raising=False)
    record = {'provenance': {'bank_sha256': 'b' * 64}}
    search = {'initial': {'candidate_bank_indices': [1, 2]}, 'final': {'candidate_bank_indices': [3, 4]}}
    snapshots = [{}, {}]
    bundle._history_coordinates(str(root), record, search, snapshots, sys.executable, bundle.exec_file)
    cwd, argv, first, name, env = snapshots[0]['xyzMm']
    assert cwd == os.path.realpath(elsewhere) and first == str(root / 'src') and name == 'hashlib'
    assert argv == ['--repository-root', str(root), '--bank-sha256', 'b' * 64, '--indices', jsjson.stringify([[1, 2], [3, 4]])]
    assert env == {'PYTHONPATH': str(root / 'src'), 'PYTHONSAFEPATH': '1', **bundle.HISTORY_ENV}
    assert not list(root.rglob('__pycache__'))


FIT_STAND_IN = (
    'import os\n'
    'NAMES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")\n'
    'AT_IMPORT = {name: os.environ.get(name) for name in NAMES}\n'
    'def fit(summaries, root, progress):\n'
    '    return {"at_import": AT_IMPORT, "at_fit": {name: os.environ.get(name) for name in NAMES}, '
    '"summaries": summaries, "root": str(getattr(root, "root", root))}\n')


def test_a_prior_fit_has_the_thread_variables_at_one_from_where_the_evaluation_module_set_them(tmp_path):
    """Until slice 4 a fit ran under whatever the process was started with (the command line gives four threads)
    until ``data_prior.channel_fields`` imported the evaluation module, which set the four variables to one. That
    module sets nothing now: the worker does, after the fit's module is imported and before the fit is called. The
    libraries loaded by then (numpy's and SciPy's) keep the threads they started with; the variables govern what
    the fit loads afterwards."""
    import worker_files

    root = tmp_path / 'root'
    script = cli_run.EEG_DATA_WORKER_SCRIPT
    worker_files.plant(root, script, (ROOT / script).read_bytes())  # the real worker, on a stand-in for the science
    for name, text in (('__init__.py', ''), ('workflows/__init__.py', ''), ('workflows/data_prior.py', FIT_STAND_IN)):
        (root / 'src/eeglayoutlab' / name).parent.mkdir(parents=True, exist_ok=True)
        (root / 'src/eeglayoutlab' / name).write_text(text, encoding='utf-8')
    # The worker asks where its data packages are (slice 9) and which root the service named (slice 13): the real
    # modules, the standard library's alone.
    (root / 'src/eeglayoutlab/adapters').mkdir()
    (root / 'src/eeglayoutlab/adapters/__init__.py').write_text('', encoding='utf-8')
    for name in ('data_files.py', 'paths.py'):
        (root / 'src/eeglayoutlab/adapters' / name).write_bytes((ROOT / 'src/eeglayoutlab/adapters' / name).read_bytes())
    summary = tmp_path / 'one.summary.json'
    summary.write_text('{"label": "one"}', encoding='utf-8')
    started = {'OMP_NUM_THREADS': '4', 'OPENBLAS_NUM_THREADS': '4', 'MKL_NUM_THREADS': '4', 'VECLIB_MAXIMUM_THREADS': '4'}
    environment = {key: value for key, value in os.environ.items() if key not in RADIUS_THREADS}
    done = subprocess.run([sys.executable, '-u', *launch.target(str(root), script)],
                          input=json.dumps({'action': 'prior', 'files': [str(summary)]}), capture_output=True, text=True,
                          timeout=60, cwd=root, env=launch.environment(str(root), script, {**environment, **started}))
    assert done.returncode == 0, done.stdout + done.stderr
    result = json.loads(done.stdout.splitlines()[-1])['result']
    assert result['summaries'] == [{'label': 'one'}] and result['root'] == os.path.realpath(root)
    assert result['at_import'] == {**started, 'NUMEXPR_NUM_THREADS': None}
    assert result['at_fit'] == {**{name: '1' for name in started}, 'NUMEXPR_NUM_THREADS': None}
