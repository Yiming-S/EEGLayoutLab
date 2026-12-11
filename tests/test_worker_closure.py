"""The workers' import closures and their manifest (design 0003, section 1; phase 4 plan, slice 5).

- ``eeglayoutlab/workers/closures.json`` is the closure of the sources, worker by worker: a change of an import
  without a new manifest fails here (``python -m eeglayoutlab.workers.closure --write`` makes it).
- The reading follows every import statement of this project's packages, at module level or in a function,
  absolute or relative, and adds the packages above each module; it ignores other distributions and names that are
  not modules.
- No closure holds a module of the service; every closure holds its worker and the two packages above it.
- Importing a worker in a fresh process loads no module of this project that its closure lacks.
- ``digests`` gives ``{module: sha256}`` of the recorded closure, and one byte of a module changes it.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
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
        for name in modules:  # every listed module is a file, and so is each package above it
            assert any((SRC / relative).is_file() for relative in closure.module_path(name)), (worker, name)
            assert '.'.join(name.split('.')[:-1]) in (*modules, ''), (worker, name)
    recorded = closure.recorded(SRC)['workers']
    # What a worker runs is in its closure, through whatever imports it there.
    assert 'compact_eeg.workflows.design_evaluation' in recorded['design_evaluation']
    assert 'compact_eeg.workflows.design_robustness' in recorded['design_evaluation']  # imported inside a function
    assert 'compact_eeg.workflows.personal_head' in recorded['personal_head_evaluation']
    assert 'compact_eeg.workflows.electrode_editor' in recorded['electrode_editor']
    assert {'compact_eeg.search.local_radius', 'compact_eeg.workflows.radius_search',
            'compact_eeg.workflows.data_prior'} <= set(recorded['run_local_radius_compute'])
    assert 'compact_eeg.workflows.head_search' in recorded['run_head_radius_compute']
    assert 'compact_eeg.workflows.shared_radius_search' in recorded['run_shared_radius_compute']
    assert 'compact_eeg.workflows.source_reception' in recorded['run_source_reception']
    assert 'compact_eeg.workflows.reception_forward_provider' in recorded['run_source_reception_v2']
    assert 'eeglayoutlab.workers.runtime_identity_watch' in recorded['inspect_reception_runtime_snapshot']
    assert recorded['export_history_coordinates'] == ['eeglayoutlab', 'eeglayoutlab.workers',
                                                      'eeglayoutlab.workers.export_history_coordinates']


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
                                        "if __name__ == '__main__':\n    run()\n"),
        'eeglayoutlab/workers/helper.py': 'from ..workers import other_helper as o\nfrom compact_eeg.c import *\n',
        'eeglayoutlab/workers/other_helper.py': 'import compact_eeg\n',
        'eeglayoutlab/workers/unused.py': 'import compact_eeg.unreached\n',
        'eeglayoutlab/jobs/__init__.py': '', 'eeglayoutlab/jobs/x.py': '',
        'compact_eeg/__init__.py': 'VALUE = 1\n',
        'compact_eeg/a/__init__.py': 'from . import sibling\n', 'compact_eeg/a/deep.py': 'from .. import d\n',
        'compact_eeg/a/sibling.py': '',
        'compact_eeg/b.py': 'class K:\n    def f(self):\n        import compact_eeg.in_method\n',
        'compact_eeg/c.py': '', 'compact_eeg/d.py': 'from .a import deep\n', 'compact_eeg/lazy.py': 'thing = 1\n',
        'compact_eeg/in_method.py': '', 'compact_eeg/unreached.py': '',
        'numpy/__init__.py': 'import compact_eeg.unreached\n',  # another distribution: never read
    })
    assert closure.imported(source, 'eeglayoutlab.workers.one') == [
        'compact_eeg.a.deep', 'compact_eeg', 'compact_eeg.b', 'eeglayoutlab.workers', 'eeglayoutlab.workers.helper',
        'compact_eeg.lazy']
    assert closure.imported(source, 'compact_eeg.a') == ['compact_eeg.a', 'compact_eeg.a.sibling']  # a package: its own
    assert closure.imported(source, 'compact_eeg.a.deep') == ['compact_eeg', 'compact_eeg.d']
    assert closure.closure(source, 'eeglayoutlab.workers.one') == (
        'compact_eeg', 'compact_eeg.a', 'compact_eeg.a.deep', 'compact_eeg.a.sibling', 'compact_eeg.b', 'compact_eeg.c',
        'compact_eeg.d', 'compact_eeg.in_method', 'compact_eeg.lazy', 'eeglayoutlab', 'eeglayoutlab.workers',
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
