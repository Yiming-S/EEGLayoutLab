"""The workers' import closures and their manifest (design 0003, section 1; phase 4 plan, slice 5).

- ``eeglayoutlab/workers/closures.json`` is the closure of the sources, worker by worker: a change of an import
  without a new manifest fails here (``python -m eeglayoutlab.workers.closure --write`` makes it).
- The reading follows every import statement of this project's packages, at module level or in a function,
  absolute or relative, and adds the packages above each module; it ignores other distributions and names that are
  not modules.
- No closure holds a module of the service: of ``eeglayoutlab`` only the package's own file, its workers and the
  science core, which is all the installed root holds of it. Every closure holds its worker and the two packages
  above it.
- What the reading cannot follow is refused: a star import of this project, an import by a computed name, and a
  source directory without one of the project's packages.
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
    assert set(recorded['workers']) == started and len(started) == 12


def test_every_closure_holds_its_worker_and_nothing_of_the_service():
    for worker, modules in closure.recorded(SRC)['workers'].items():
        assert list(modules) == sorted(set(modules)), worker
        assert {'eeglayoutlab', 'eeglayoutlab.workers', f'eeglayoutlab.workers.{worker}'} <= set(modules), worker
        assert not [name for name in modules if name.startswith(SERVICE)], worker
        assert all(name.split('.')[0] in closure.PACKAGES for name in modules), worker
        # Of eeglayoutlab a worker imports its own package and the science core (phase 4, slice 6); the installed root
        # holds those modules and nothing else of the service's package (packaging/conda-forge/eeglayoutlab/build.sh
        # copies what this manifest names).
        assert not [name for name in modules if name.startswith('eeglayoutlab.')
                    and name.split('.')[1] not in ('workers', 'core')], worker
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
    assert recorded['export_history_coordinates'] == ['eeglayoutlab', 'eeglayoutlab.workers',
                                                      'eeglayoutlab.workers.export_history_coordinates']


def test_the_root_holds_of_the_package_what_the_closures_name(tmp_path, capsys):
    """A worker imports from the scientific root, so the installed root holds, of ``eeglayoutlab``, the modules that
    the closures name and no other: its own file, the workers and the science core. One command copies them
    (``--copy-to``); the recipe runs it and the tests build their installed root with it."""
    named = closure.root_files(SRC)
    assert named == sorted(set(named)) and all((SRC / path).is_file() for path in named)
    recorded = closure.recorded(SRC)['workers']
    wanted = {path for worker in recorded for module, path in closure.files(worker, SRC).items()
              if module.split('.')[0] == 'eeglayoutlab'}
    assert set(named) == wanted and 'eeglayoutlab/__init__.py' in named
    assert {path.split('/')[1] for path in named} == {'__init__.py', 'workers', 'core'}
    assert not [path for path in named if path.startswith('compact_eeg')]
    assert closure.main(['--source', str(SRC), '--copy-to', str(tmp_path / 'src')]) == 0
    assert f'copied {len(named)} files' in capsys.readouterr().out
    copied = sorted(path.relative_to(tmp_path / 'src').as_posix() for path in (tmp_path / 'src').rglob('*') if path.is_file())
    assert copied == named
    assert all((tmp_path / 'src' / path).read_bytes() == (SRC / path).read_bytes() for path in named)
    # With compact_eeg beside it, as the recipe copies it, every worker's closure is whole there.
    shutil.copytree(SRC / 'compact_eeg', tmp_path / 'src/compact_eeg', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(SRC / 'eeglayoutlab/workers' / closure.MANIFEST, tmp_path / 'src/eeglayoutlab/workers' / closure.MANIFEST)
    for worker, modules in recorded.items():
        assert list(closure.digests(worker, tmp_path / 'src')) == modules, worker
    build = (ROOT / 'packaging/conda-forge/eeglayoutlab/build.sh').read_text(encoding='utf-8')
    assert '"${PYTHON}" -m eeglayoutlab.workers.closure --source src --copy-to "${root}/src"\n' in build
    # A source directory without a manifest copies nothing and says so.
    assert closure.main(['--source', str(tmp_path / 'none'), '--copy-to', str(tmp_path / 'other')]) == 1
    assert 'cannot be copied' in capsys.readouterr().err and not (tmp_path / 'other').exists()


def test_the_scripts_of_the_root_find_what_they_import_there():
    """The recipe copies ``scripts`` and ``examples`` into the root beside ``compact_eeg`` and the package's part.
    A script there that imports this project finds every module it reaches: nothing of the service, and of the
    science core only what a closure names. The area-budget script also lists the code of a run by file."""
    held = {path for path in closure.root_files(SRC)}

    def in_root(module: str) -> bool:
        return module.split('.')[0] == 'compact_eeg' or any(relative in held for relative in closure.module_path(module))

    read = 0
    for directory in ('scripts', 'examples'):
        for path in sorted((ROOT / directory).rglob('*.py')):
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
        'eeglayoutlab/workers/one.py': ('import os, json\nimport numpy as np\nimport compact_eeg.a.deep\n'
                                        'from compact_eeg import b, VALUE\nfrom . import helper\n'
                                        'def run():\n    from compact_eeg.lazy import thing\n'
                                        "    import importlib\n    importlib.import_module('compact_eeg.late')\n"
                                        "    __import__('json')\n    importlib.util.find_spec(thing)\n"
                                        "if __name__ == '__main__':\n    run()\n"),
        'eeglayoutlab/workers/helper.py': 'from ..workers import other_helper as o\nimport compact_eeg.c\n'
                                          'from numpy import *\n',
        'eeglayoutlab/workers/other_helper.py': 'import compact_eeg\n',
        'eeglayoutlab/workers/unused.py': 'import compact_eeg.unreached\n',
        'eeglayoutlab/jobs/__init__.py': '', 'eeglayoutlab/jobs/x.py': '',
        'compact_eeg/__init__.py': 'VALUE = 1\n',
        'compact_eeg/a/__init__.py': 'from . import sibling\n', 'compact_eeg/a/deep.py': 'from .. import d\n',
        'compact_eeg/a/sibling.py': '',
        'compact_eeg/b.py': 'class K:\n    def f(self):\n        import compact_eeg.in_method\n',
        'compact_eeg/c.py': '', 'compact_eeg/d.py': 'from .a import deep\n', 'compact_eeg/lazy.py': 'thing = 1\n',
        'compact_eeg/in_method.py': '', 'compact_eeg/unreached.py': '', 'compact_eeg/late.py': '',
        'numpy/__init__.py': 'import compact_eeg.unreached\n',  # another distribution: never read
    })
    assert closure.imported(source, 'eeglayoutlab.workers.one') == [
        'compact_eeg.a.deep', 'compact_eeg', 'compact_eeg.b', 'eeglayoutlab.workers', 'eeglayoutlab.workers.helper',
        'compact_eeg.lazy', 'compact_eeg.late']  # the last by importlib.import_module with a literal name
    assert closure.imported(source, 'compact_eeg.a') == ['compact_eeg.a', 'compact_eeg.a.sibling']  # a package: its own
    assert closure.imported(source, 'compact_eeg.a.deep') == ['compact_eeg', 'compact_eeg.d']
    assert closure.closure(source, 'eeglayoutlab.workers.one') == (
        'compact_eeg', 'compact_eeg.a', 'compact_eeg.a.deep', 'compact_eeg.a.sibling', 'compact_eeg.b', 'compact_eeg.c',
        'compact_eeg.d', 'compact_eeg.in_method', 'compact_eeg.late', 'compact_eeg.lazy', 'eeglayoutlab',
        'eeglayoutlab.workers',
        'eeglayoutlab.workers.helper', 'eeglayoutlab.workers.one', 'eeglayoutlab.workers.other_helper')
    # Only a module with a main block is a worker; the manifest names those.
    assert closure.workers(source) == ['one']
    assert closure.compute(source) == {'schema': closure.SCHEMA, 'workers': {
        'one': list(closure.closure(source, 'eeglayoutlab.workers.one'))}}
    with pytest.raises(FileNotFoundError):
        closure.closure(source, 'eeglayoutlab.workers.none')
    tree(tmp_path, {'compact_eeg/bad.py': 'from .... import x\n'})
    with pytest.raises(ValueError, match='beyond the top-level package'):
        closure.imported(source, 'compact_eeg.bad')


def test_the_reading_refuses_what_it_cannot_follow(tmp_path, capsys):
    """A module that Python would load and the closure would not name is code outside every key. The constructs
    that load one without an import statement naming it are refused when the manifest is made or checked."""
    source = tree(tmp_path / 'src', {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/workers/__init__.py': '',
        'compact_eeg/__init__.py': '', 'compact_eeg/c/__init__.py': "__all__ = ['sub']\n", 'compact_eeg/c/sub.py': '',
        'compact_eeg/star.py': 'from compact_eeg.c import *\n', 'compact_eeg/relative_star.py': 'from .c import *\n',
        'compact_eeg/other_star.py': 'from os.path import *\n',
        'compact_eeg/computed.py': 'import importlib\nname = "compact_eeg.c.sub"\nimportlib.import_module(name)\n',
        'compact_eeg/builtin.py': 'def f(name):\n    return __import__(name)\n',
        'compact_eeg/relative.py': "from importlib import import_module\nimport_module('.c', 'compact_eeg')\n",
        'compact_eeg/literal.py': "from importlib import import_module\nimport_module('compact_eeg.c.sub')\n",
    })
    for module in ('star', 'relative_star'):
        with pytest.raises(ValueError, match='a star import of compact_eeg.c'):
            closure.imported(source, f'compact_eeg.{module}')
    assert closure.imported(source, 'compact_eeg.other_star') == []  # another distribution's: not this project's code
    for module in ('computed', 'builtin', 'relative'):
        with pytest.raises(ValueError, match='an import by a computed name'):
            closure.imported(source, f'compact_eeg.{module}')
    assert closure.imported(source, 'compact_eeg.literal') == ['compact_eeg.c.sub']
    # The whole closure fails with the module that cannot be read, so --write and --check do.
    tree(source, {'eeglayoutlab/workers/one.py': "import compact_eeg.star\nif __name__ == '__main__':\n    pass\n"})
    with pytest.raises(ValueError, match='a star import'):
        closure.compute(source)
    # A directory without the science (the installed package's own, where a reading must name R/src) gives no small
    # closure: the first import of the missing package fails.
    only = tree(tmp_path / 'site', {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': "import compact_eeg.m\nif __name__ == '__main__':\n    pass\n"})
    with pytest.raises(FileNotFoundError, match='compact_eeg is not a package under'):
        closure.compute(only)
    for action in ('--check', '--write'):  # the command says so and writes nothing
        assert closure.main(['--source', str(only), action]) == 1
        assert 'compact_eeg is not a package under' in capsys.readouterr().err
    assert not (only / 'eeglayoutlab/workers' / closure.MANIFEST).exists()


def test_a_package_is_its_init_file_for_every_reader_even_beside_a_plain_module(tmp_path):
    """Python imports ``pkg/__init__.py`` when ``pkg.py`` lies beside it, so the three readers of a closure (the
    manifest's own, the service's and the workers') hash that file; where only the plain module exists, that one."""
    from eeglayoutlab.adapters import code_identity
    from eeglayoutlab.jobs import identity
    from eeglayoutlab.jobs.integrity import InputIntegrity

    root = tmp_path / 'root'
    source = tree(root / 'src', {
        'eeglayoutlab/__init__.py': '', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': "import compact_eeg.both, compact_eeg.plain\nif __name__ == '__main__':\n    pass\n",
        'compact_eeg/__init__.py': '', 'compact_eeg/both/__init__.py': 'KIND = "package"\n',
        'compact_eeg/both.py': 'KIND = "plain"\n', 'compact_eeg/plain.py': 'P = 1\n',
    })
    assert closure.main(['--source', str(source), '--write']) == 0
    probe = subprocess.run([sys.executable, '-c', 'import compact_eeg.both as b; print(b.KIND)'], cwd=str(tmp_path),
                           env={**os.environ, 'PYTHONPATH': str(source)}, capture_output=True, text=True, check=True)
    assert probe.stdout.strip() == 'package'
    package, plain = hashlib.sha256(b'KIND = "package"\n').hexdigest(), hashlib.sha256(b'P = 1\n').hexdigest()
    assert closure.files('one', source)['compact_eeg.both'] == 'compact_eeg/both/__init__.py'
    assert closure.files('one', str(source))['compact_eeg.plain'] == 'compact_eeg/plain.py'
    assert identity.closure_files(str(root), 'one')['compact_eeg.both'] == 'src/compact_eeg/both/__init__.py'
    assert code_identity.files(root, 'one')['compact_eeg.both'] == source / 'compact_eeg/both/__init__.py'
    for digests in (closure.digests('one', source), code_identity.digests(root, 'one'),
                    identity.code_digests(str(root), 'one'),
                    identity.code_digests(str(root), 'one', inputs=InputIntegrity(str(root)))):
        assert (digests['compact_eeg.both'], digests['compact_eeg.plain']) == (package, plain)


def test_the_manifest_is_written_checked_and_read_under_a_source_directory(tmp_path, capsys):
    source = tree(tmp_path, {
        'eeglayoutlab/__init__.py': 'A = 1\n', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': "import compact_eeg.m\nif __name__ == '__main__':\n    pass\n",
        'compact_eeg/__init__.py': '', 'compact_eeg/m.py': 'X = 1\n', 'compact_eeg/n.py': '',
    })
    assert closure.main(['--source', str(source), '--check']) == 1  # no manifest yet
    assert closure.main(['--source', str(source), '--write']) == 0
    assert closure.main(['--source', str(source), '--check']) == 0
    names = ('compact_eeg', 'compact_eeg.m', 'eeglayoutlab', 'eeglayoutlab.workers', 'eeglayoutlab.workers.one')
    assert closure.modules('one', source) == names
    found = closure.digests('one', source)
    assert list(found) == list(names)
    assert found['compact_eeg.m'] == hashlib.sha256(b'X = 1\n').hexdigest()
    assert found['eeglayoutlab'] == hashlib.sha256(b'A = 1\n').hexdigest()
    # One byte of a module of the closure is another digest; a module outside it changes nothing.
    (source / 'compact_eeg/m.py').write_text('X = 2\n', encoding='utf-8')
    (source / 'compact_eeg/n.py').write_text('Y = 1\n', encoding='utf-8')
    changed = closure.digests('one', source)
    assert {name for name in names if changed[name] != found[name]} == {'compact_eeg.m'}
    # A new import without a new manifest fails the check; the manifest still names the old closure.
    (source / 'eeglayoutlab/workers/one.py').write_text(
        "import compact_eeg.m, compact_eeg.n\nif __name__ == '__main__':\n    pass\n", encoding='utf-8')
    assert closure.main(['--source', str(source), '--check']) == 1 and 'not the closure' in capsys.readouterr().err
    assert closure.modules('one', source) == names
    with pytest.raises(ValueError, match="no worker 'two'"):
        closure.modules('two', source)
    (source / 'compact_eeg/m.py').unlink()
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
    inputs = InputIntegrity(str(ROOT))
    for worker, modules in recorded.items():
        science = code_identity.digests(ROOT, worker)
        service = identity.code_digests(str(ROOT), worker)
        assert list(science.items()) == list(service.items()), worker
        assert list(service) == modules and service == closure.digests(worker, SRC), worker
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
    assert list(both) == sorted({*recorded['run_source_reception_v2'], *recorded['inspect_reception_runtime']})
    assert both == {**code_identity.digests(ROOT, 'run_source_reception_v2'),
                    **code_identity.digests(ROOT, 'inspect_reception_runtime')}

    # A root of the test's own, with its manifest: the two sides agree there too.
    root = tmp_path / 'root'
    source = tree(root / 'src', {
        'eeglayoutlab/__init__.py': 'A = 1\n', 'eeglayoutlab/workers/__init__.py': '',
        'eeglayoutlab/workers/one.py': "import compact_eeg.m\nif __name__ == '__main__':\n    pass\n",
        'compact_eeg/__init__.py': 'B = 2\n', 'compact_eeg/m.py': 'X = 1\n', 'compact_eeg/n.py': '',
    })
    assert closure.main(['--source', str(source), '--write']) == 0
    def sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()
    expected = {'compact_eeg': sha(b'B = 2\n'), 'compact_eeg.m': sha(b'X = 1\n'), 'eeglayoutlab': sha(b'A = 1\n'),
                'eeglayoutlab.workers': sha(b''),
                'eeglayoutlab.workers.one': sha((source / 'eeglayoutlab/workers/one.py').read_bytes())}

    def both_sides() -> list:
        return [list(code_identity.digests(root, 'one').items()), list(identity.code_digests(str(root), 'one').items()),
                list(identity.code_digests(str(root), 'one', inputs=InputIntegrity(str(root))).items())]
    assert both_sides() == [list(expected.items())] * 3
    # One byte of a module of the closure changes both the same way; a module outside it changes neither.
    (source / 'compact_eeg/m.py').write_text('X = 2\n', encoding='utf-8')
    (source / 'compact_eeg/n.py').write_text('Y = 1\n', encoding='utf-8')
    changed = {**expected, 'compact_eeg.m': sha(b'X = 2\n')}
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
    (source / 'compact_eeg/m.py').unlink()
    with pytest.raises(OSError) as missing:
        identity.code_digests(str(root), 'one')
    assert error_code(missing.value) == 'ENOENT'
    with pytest.raises(FileNotFoundError):
        identity.code_digests(str(root), 'one', inputs=InputIntegrity(str(root)))
    with pytest.raises(FileNotFoundError):
        code_identity.digests(root, 'one')
    (source / 'compact_eeg/m.py').write_text('X = 2\n', encoding='utf-8')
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


LOADED = ('import importlib, json, sys\n'
          'importlib.import_module(sys.argv[1])\n'
          'print(json.dumps(sorted(name for name in sys.modules '
          'if name.split(".")[0] in ("compact_eeg", "eeglayoutlab"))))\n')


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
