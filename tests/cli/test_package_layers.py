"""The direction of the imports inside ``eeglayoutlab``, and the tools that keep JavaScript's behaviour.

``compat`` (V8's sort, JavaScript's absent and truthy values) stands on the standard library alone; ``core``
computes on ``compat`` and ``schemas`` and imports no task system; ``adapters`` read and write for ``core``;
``forward`` (since phase 4, slice 7) computes and caches forward fields on both; ``workflows`` put them together.
What still looks the other way is named here, module by module, so that a new exception fails this file and a
removed one is taken off the list:

- nine modules of ``core`` are old homes that give the public names they had and define nothing (``fmri_prior``,
  ``ernie_mni``, ``bids``, ``montage``, ``design_file``, ``head_registration``, ``head_personalization``,
  ``hardware_sizing``, ``geometry_ranking``); the modules that still import them are listed too, and there are none;
- ``adapters/model_data.py`` knows the rule of the scientific root (``jobs.runtime``, ``jobs.nodepath``), the one
  place on this side;
- ``forward/reception_forward_provider.py`` computes a field with the coordinate evaluation of
  ``workflows/design_evaluation.py`` until that module is split (phase 4 plan, slice 7, decision 2).

Two modules that slice 7 moved whole are named until they are split: ``forward/reception_forward_provider.py`` reads
the metadata of the installed distributions (``importlib.metadata``, ``importlib.util.find_spec``), importing nothing
by a string, and ``adapters/formats/eeg_recording.py`` still takes the scientific root where it finds a cap's file.

The sort has one module and one ``INSERTION_LIMIT`` (the parity tests set it), and the task system's ``UNDEFINED``
is the object the file formats read with.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import math
from pathlib import Path
import struct
import sys

import pytest

from eeglayoutlab.adapters import model_data
from eeglayoutlab.compat import jssort, jsvalues
from eeglayoutlab.core import ernie_mni
from eeglayoutlab.core.geometry import ernie_surface

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / 'src/eeglayoutlab'


def _statements(path: Path) -> list[ast.AST]:
    return [node for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
            if isinstance(node, (ast.Import, ast.ImportFrom))]


def _targets(path: Path) -> set[str]:
    """The modules of ``eeglayoutlab`` that the module at ``path`` imports, anywhere in its text, by full name. A name
    taken from the package or from one of its sub-packages counts as a module of it (``from ..jobs import nodepath``
    is ``eeglayoutlab.jobs.nodepath``)."""
    package = ['eeglayoutlab', *path.relative_to(PACKAGE).parts[:-1]]
    found: set[str] = set()
    for node in _statements(path):
        if isinstance(node, ast.ImportFrom):
            module = node.module.split('.') if node.module else []
            target = package[:len(package) - (node.level - 1)] + module if node.level else module
            if target[:1] != ['eeglayoutlab']:
                continue
            found.update(['.'.join(target)] if len(target) > 2 else ['.'.join([*target, alias.name]) for alias in node.names])
        else:
            found.update(alias.name for alias in node.names if alias.name.split('.')[0] == 'eeglayoutlab')
    return found


def _reached(path: Path) -> set[str]:
    """The sub-packages of ``eeglayoutlab`` that the module at ``path`` imports."""
    return {target.split('.')[1] for target in _targets(path) if '.' in target}


def _outside(path: Path) -> set[str]:
    """The top-level modules from outside the package that the module at ``path`` imports."""
    found: set[str] = set()
    for node in _statements(path):
        if isinstance(node, ast.ImportFrom):
            if not node.level and node.module.split('.')[0] != 'eeglayoutlab':
                found.add(node.module.split('.')[0])
        else:
            found.update(alias.name.split('.')[0] for alias in node.names if alias.name.split('.')[0] != 'eeglayoutlab')
    return found


def test_the_reading_of_imports_sees_each_form(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], 'PACKAGE', tmp_path)  # a small package of its own to read
    module = tmp_path / 'core' / 'models' / 'thing.py'
    module.parent.mkdir(parents=True)
    module.write_text('from ...jobs import nodepath, runtime as r\nfrom .. import jsmath\nfrom ... import server\n'
                      'import eeglayoutlab.cli.run as run\nimport json\nfrom os import path\nfrom ..ernie_mni import load_mapping\n'
                      'if False:\n    from ...schemas.jsjson import parse\n'
                      'def f():\n    from eeglayoutlab.workflows.x import y\n    from . import sibling\n    from .near import z\n')
    assert _targets(module) == {
        'eeglayoutlab.jobs.nodepath', 'eeglayoutlab.jobs.runtime', 'eeglayoutlab.core.jsmath', 'eeglayoutlab.server',
        'eeglayoutlab.cli.run', 'eeglayoutlab.core.ernie_mni', 'eeglayoutlab.schemas.jsjson', 'eeglayoutlab.workflows.x',
        'eeglayoutlab.core.models', 'eeglayoutlab.core.models.near'}
    assert _reached(module) == {'jobs', 'core', 'server', 'cli', 'schemas', 'workflows'}
    assert _outside(module) == {'json', 'os'}
    package = tmp_path / 'adapters' / '__init__.py'  # a package's own file: one dot is the package itself
    package.parent.mkdir()
    package.write_text('from . import formats\nfrom .. import compat\nfrom ..core.models import cortical_prior\n')
    assert _targets(package) == {'eeglayoutlab.adapters.formats', 'eeglayoutlab.compat', 'eeglayoutlab.core.models'}


def test_the_direction_of_the_imports():
    may_import = {
        'compat': {'compat'},
        'core': {'core', 'compat', 'schemas'},
        'adapters': {'adapters', 'core', 'compat', 'schemas'},
        'forward': {'forward', 'adapters', 'core', 'compat', 'schemas'},
        'workflows': {'workflows', 'forward', 'adapters', 'core', 'compat', 'schemas'},
    }
    looks_the_other_way = {
        # Nine old homes: the public names of before, nothing defined.
        'core/geometry_ranking.py': {'eeglayoutlab.workflows.head_fit'},
        'core/hardware_sizing.py': {'eeglayoutlab.adapters.formats.hardware_cad', 'eeglayoutlab.workflows.head_fit'},
        'core/head_personalization.py': {'eeglayoutlab.adapters.formats.personalized_montage', 'eeglayoutlab.workflows.head_fit'},
        'core/bids.py': {'eeglayoutlab.adapters.formats.bids_electrodes', 'eeglayoutlab.workflows.coordinates'},
        'core/design_file.py': {'eeglayoutlab.adapters.formats.design_file', 'eeglayoutlab.workflows.coordinates'},
        'core/head_registration.py': {'eeglayoutlab.workflows.coordinates'},
        'core/montage.py': {'eeglayoutlab.adapters.formats.montage_files', 'eeglayoutlab.workflows.coordinates'},
        'core/fmri_prior.py': {'eeglayoutlab.adapters.formats.data_prior_file', 'eeglayoutlab.adapters.formats.fmri_peaks',
                               'eeglayoutlab.adapters.formats.nifti', 'eeglayoutlab.adapters.model_data',
                               'eeglayoutlab.workflows.fmri_prior'},
        'core/ernie_mni.py': {'eeglayoutlab.adapters.model_data'},
        # The rule of the scientific root, and Node's path rules for it.
        'adapters/model_data.py': {'eeglayoutlab.jobs.nodepath', 'eeglayoutlab.jobs.runtime'},
        # A field computed with the coordinate evaluation, until the evaluation is split (slice 7, decision 2).
        'forward/reception_forward_provider.py': {'eeglayoutlab.workflows.design_evaluation'},
    }
    reads_metadata = {'forward/reception_forward_provider.py'}
    found = {}
    read = dict.fromkeys(may_import, 0)
    for layer, allowed in may_import.items():
        for path in sorted((PACKAGE / layer).rglob('*.py')):
            read[layer] += 1
            beyond = {target for target in _targets(path) if target.split('.')[1] not in allowed}
            if beyond:
                found[str(path.relative_to(PACKAGE))] = beyond
            # No import by a string either, which this reading would not see.
            tree = ast.parse(path.read_text(encoding='utf-8'))
            if str(path.relative_to(PACKAGE)) in reads_metadata:
                used = {ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and ast.unparse(node.func).startswith('importlib.')}
                assert used == {'importlib.metadata.distribution', 'importlib.util.find_spec'}, used
            else:
                assert 'importlib' not in _outside(path), path
            assert not [node for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id == '__import__'], path
    assert found == looks_the_other_way
    assert all(count >= 2 for count in read.values()), read  # each directory was read
    # ``compat`` is the standard library's and nothing else's.
    for path in sorted((PACKAGE / 'compat').glob('*.py')):
        assert _outside(path) <= {'__future__', 'math', 'typing'}, path.name
    assert {path.name for path in (PACKAGE / 'compat').glob('*.py')} == {'__init__.py', 'jssort.py', 'jsvalues.py'}


def test_the_science_that_came_from_compact_eeg_imports_the_core_alone():
    """Phase 4 plan, slice 6: the numeric modules of ``compact_eeg`` are modules of ``core`` now (metrics, noise and
    scoring, the LMMSE kernels, the surface, packing and region geometry, the searches), and so is the calculation
    of the reception simulation (``core/simulation``: what the three workflow modules of the same names computed;
    the reading of a root's inputs stays in ``compact_eeg/workflows``, tests/test_reception_split.py). A worker
    imports them from the scientific root, which holds of this package only its workers and the science core, so
    they name nothing outside ``eeglayoutlab.core``: not the package they left, no reader, no task system, not even
    ``compat``."""
    core = PACKAGE / 'core'
    simulation = sorted((core / 'simulation').glob('*.py'))
    assert [path.name for path in simulation] == ['__init__.py', 'source_reception.py', 'source_reception_v2.py',
                                                  'source_roi.py']
    moved = [*sorted((core / 'metrics').glob('*.py')), *sorted((core / 'evaluation').glob('*.py')),
             *sorted((core / 'search').glob('*.py')),
             *(core / 'geometry' / name for name in ('surface.py', 'packing_pilot.py', 'fixed64_geometry.py',
                                                     'multiregion_geometry.py', 'radius_domain.py')),
             *simulation]
    assert len([path for path in moved if path.name != '__init__.py']) == 19 and all(path.is_file() for path in moved)
    for path in moved:
        assert [target for target in _targets(path) if not target.startswith('eeglayoutlab.core.')] == [], path
        assert [name for name in _outside(path) if name.split('.')[0] in ('compact_eeg', 'eeglayoutlab')] == [], path
    # They read nothing: what they import from outside the project is the numerical libraries and these modules of
    # the standard library, at module level; the one command that reads files (the benchmark at the end of
    # ``layout_search_metrics``) imports what it needs inside its function.
    libraries = {'__future__', 'collections', 'copy', 'dataclasses', 'hashlib', 'itertools', 'json', 'math', 'numpy',
                 're', 'scipy', 'time', 'typing'}
    nested: dict[str, set[str]] = {}
    for path in moved:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = ({alias.name.split('.')[0] for alias in node.names} if isinstance(node, ast.Import)
                         else {node.module.split('.')[0]} if not node.level and node.module else set())
                if node in tree.body:
                    assert names <= libraries, (path, names - libraries)
                elif names - libraries:
                    nested.setdefault(path.name, set()).update(names - libraries)
    assert nested == {'layout_search_metrics.py': {'argparse', 'pathlib'}}
    # The package they left holds none of them under its old name, and no module that only passes imports on: each
    # module of compact_eeg defines something of its own. (Two of them still give names of the core beside their own,
    # ``local_radius_compute`` the search's and ``workflows.design_evaluation`` the LMMSE kernels', until slice 7.)
    old = PACKAGE.parent / 'compact_eeg'
    for path in sorted(old.rglob('*.py')):
        own = [node for node in ast.parse(path.read_text(encoding='utf-8')).body
               if isinstance(node, (ast.FunctionDef, ast.ClassDef))
               or isinstance(node, ast.Assign) and [getattr(target, 'id', None) for target in node.targets] != ['__all__']]
        assert own or path.name == '__init__.py', f'{path} defines nothing of its own'
    assert not [path for path in moved if (old / path.name).exists() and path.name != '__init__.py']
    assert not any((old / name).exists() for name in ('evaluation', 'geometry', 'search'))


def test_every_module_gives_the_names_it_lists():
    """``__all__`` of each module of the four layers names what the module has, so ``import *`` works and a name
    that moved away is taken off the list it left."""
    read = 0
    for layer in ('compat', 'core', 'adapters', 'workflows'):
        for path in sorted((PACKAGE / layer).rglob('*.py')):
            name = '.'.join(['eeglayoutlab', *path.relative_to(PACKAGE).with_suffix('').parts]).removesuffix('.__init__')
            module = importlib.import_module(name)
            listed = getattr(module, '__all__', ())
            assert len(set(listed)) == len(listed), name
            assert [entry for entry in listed if not hasattr(module, entry)] == [], name
            read += 1
    assert read > 30


def test_the_sorted_parts_take_no_root():
    """Where a module has been sorted, no function takes a scientific root and no format finds the model data: the
    root belongs to the use cases and to ``adapters/model_data.py``."""
    sorted_parts = ('compat', 'core/decision', 'core/geometry', 'core/models', 'core/recordings', 'adapters/formats')
    # Moved whole in phase 4, slice 7, and not split yet: the functions that still take the root.
    not_split = {'adapters/formats/eeg_recording.py': ['cap_lookup', 'summarize', 'check_summary']}
    read = dict.fromkeys(sorted_parts, 0)
    for part in sorted_parts:
        for path in sorted((PACKAGE / part).rglob('*.py')):
            read[part] += 1
            tree = ast.parse(path.read_text(encoding='utf-8'))
            takes_root = [node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                          and 'root' in [arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)]]
            assert takes_root == not_split.get(str(path.relative_to(PACKAGE)), []), (str(path.relative_to(PACKAGE)), takes_root)
            assert 'eeglayoutlab.adapters.model_data' not in _targets(path), str(path.relative_to(PACKAGE))
    assert all(count >= 2 for count in read.values()), read  # each directory was read


def test_an_old_home_only_gives_names_and_is_reached_by_the_modules_named_here():
    """An old home looks up to the formats and the use cases, so what comes through it is listed: its own text is a
    docstring, imports and ``__all__``; it gives the public names it had and no other; and the modules that still
    import it are these. A module of ``core`` that newly reaches a loader through one fails here."""
    from eeglayoutlab.core import (bids, design_file, fmri_prior, geometry_ranking, hardware_sizing, head_personalization,
                                   head_registration, montage)
    from eeglayoutlab.core import channel_subset as old_channel_subset
    old_homes = {
        'eeglayoutlab.core.ernie_mni': (ernie_mni, {'MAPPING_REL'}, set()),  # no module loads the mapping through it
        'eeglayoutlab.core.geometry_ranking': (geometry_ranking, {'MAX_ELECTRODES', 'MIN_ELECTRODES'}, set()),
        'eeglayoutlab.core.hardware_sizing': (hardware_sizing, {'Point3'}, set()),
        'eeglayoutlab.core.head_personalization': (head_personalization, {'Point3'}, set()),
        'eeglayoutlab.core.fmri_prior': (fmri_prior, set(), set()),
        'eeglayoutlab.core.channel_subset': (old_channel_subset, set(), set()),
        'eeglayoutlab.core.bids': (bids, {'COORDINATE_DESCRIPTION', 'HEAD_COLUMNS', 'MNI_DESCRIPTION', 'PAIR_ERROR'}, set()),
        'eeglayoutlab.core.design_file': (design_file, {'ELECTRODES', 'MIN_ELECTRODES', 'MIN_REGION_ELECTRODES'}, set()),
        'eeglayoutlab.core.head_registration': (head_registration, {'MAX_ITERATIONS', 'TOLERANCE_MM'}, set()),
        'eeglayoutlab.core.montage': (montage, set(), set()),
    }
    importers: dict[str, set[str]] = {name: set() for name in old_homes}
    for path in sorted(PACKAGE.rglob('*.py')):
        for target in _targets(path) & set(old_homes):
            importers[target].add(str(path.relative_to(PACKAGE)))
    for name, (module, beside_all, expected) in old_homes.items():
        assert importers[name] == expected, name
        tree = ast.parse(Path(module.__file__).read_text(encoding='utf-8'))
        for index, node in enumerate(tree.body):
            is_docstring = index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
            is_all = isinstance(node, ast.Assign) and [getattr(t, 'id', None) for t in node.targets] == ['__all__']
            assert is_docstring or is_all or isinstance(node, ast.ImportFrom), (name, ast.dump(node)[:80])
        public = {key for key in vars(module) if not key.startswith('_')} - {'annotations'}
        assert public == set(module.__all__) | beside_all, name


def test_the_sort_has_one_module_and_one_limit(monkeypatch):
    from eeglayoutlab.core.decision import eligibility, ranking
    from eeglayoutlab.core.geometry import registration
    from eeglayoutlab.core.recordings import channel_subset
    from eeglayoutlab.jobs import editor_records, studies
    assert importlib.util.find_spec('eeglayoutlab.jobs.jssort') is None  # no second module to set a limit on
    assert editor_records.jssort is jssort and registration.jssort is jssort
    for user in (studies, channel_subset, eligibility, ranking):
        assert user.array_sort is jssort.array_sort

    def comparisons(items, **limit):
        seen = []

        def compare(a, b):
            seen.append((a, b))
            return a - b

        return jssort.array_sort(list(items), compare, **limit), seen

    items = [3, 1, 2, 5, 4]
    assert jssort.INSERTION_LIMIT == 7
    short = comparisons(items)                      # five items: binary insertion alone
    older = comparisons(items, insertion_limit=2)   # V8 before 14: runs first
    assert short[0] == older[0] == [1, 2, 3, 4, 5] and short[1] != older[1]
    assert short == comparisons(items, insertion_limit=7)
    monkeypatch.setattr(jssort, 'INSERTION_LIMIT', 2)  # what the parity tests do: every user sorts by it
    assert comparisons(items) == older
    assert ranking.array_sort.__globals__['INSERTION_LIMIT'] == 2 and editor_records.jssort.INSERTION_LIMIT == 2


def test_the_record_library_and_the_project_files_keep_what_they_had():
    """The two modules that need the service's dependencies: the library sorts with the one module, and project files
    keep an absent value of their own, another object, which ``core`` reads the same way."""
    pytest.importorskip('pydantic')
    from eeglayoutlab.core import jsmath
    from eeglayoutlab.jobs import library
    from eeglayoutlab.schemas import projects
    assert library.jssort is jssort
    assert projects.UNDEFINED is not jsvalues.UNDEFINED and math.isnan(jsmath.js_number(projects.UNDEFINED))
    assert jsvalues.js_truthy(projects.UNDEFINED) is True  # as before: only the task system's own object is absent to it


def test_the_task_system_and_the_formats_read_one_absent_value():
    from eeglayoutlab.adapters.formats import data_prior_file, fmri_peaks, nifti
    from eeglayoutlab.core import jsmath
    from eeglayoutlab.jobs import identity
    undefined = jsvalues.UNDEFINED
    for holder in (identity, data_prior_file, fmri_peaks, nifti):
        assert holder.UNDEFINED is undefined, holder.__name__
    for holder in (identity, data_prior_file, nifti):
        assert holder.js_truthy is jsvalues.js_truthy, holder.__name__
    assert 'js_truthy' in identity.__all__  # the task system still gives it by name
    # ``core`` knows the value by its class's name and its repr, without importing it: the two must stay.
    assert type(undefined).__name__ == '_Undefined' and repr(undefined) == 'undefined'
    assert math.isnan(jsmath.js_number(undefined)) and jsmath.js_number(None) == 0.0
    truthy = jsvalues.js_truthy
    assert [truthy(value) for value in ({}, [], '0', ' ', 1, -1, 0.5, True, object(), math.inf)] == [True] * 10
    assert [truthy(value) for value in (None, undefined, False, 0, 0.0, -0.0, math.nan, '')] == [False] * 8


def _tiny_surface():
    """Four vertices, two triangles of which the first is usable; the scalp buffer starts with eight other bytes.
    The fourth vertex is far above the first triangle, so the second triangle has the longest edges."""
    native_m = [0.0, 0.0, 0.0, 0.1, 0.0, 0.0, 0.0, 0.1, 0.0, 0.1, 0.1, 0.3]
    mni = [10.0, 20.0, 30.0, 110.0, 22.0, 31.0, 12.0, 125.0, 33.0, 111.0, 126.0, 280.0]
    faces = [0, 1, 2, 1, 3, 2]
    scalp = b'\x00' * 8 + struct.pack('<12f', *native_m) + struct.pack('<6H', *faces)
    buffer = struct.pack('<12f', *mni) + bytes([1, 0])
    mapping = {'scalp_buffer': {'vertices': 4, 'triangles': 2, 'position_byte_offset': 8, 'index_byte_offset': 56},
               'mni_buffer': {'byte_length': 50}}
    return scalp, buffer, mapping, native_m, mni, faces


def test_the_surface_is_built_from_bytes_and_a_mapping_and_reads_no_file():
    assert {name for name in _reached(PACKAGE / 'core/geometry/ernie_surface.py')} == {'schemas'}
    assert _outside(PACKAGE / 'core/geometry/ernie_surface.py') == {'__future__', 'dataclasses', 'math', 'struct', 'typing'}
    assert inspect.signature(ernie_surface.unpack_surface).parameters['mapping'].default is inspect.Parameter.empty
    scalp, buffer, mapping, native_m, mni, faces = _tiny_surface()
    surface = ernie_surface.unpack_surface(scalp, buffer, mapping)
    assert surface.mapping is mapping and surface.faces == faces and surface.usable == [1, 0]
    assert surface.native == pytest.approx([1000.0 * value for value in native_m], rel=1e-6) and surface.mni == mni
    assert surface.on_usable == [1, 1, 1, 0]  # the fourth vertex is on the unusable triangle alone
    assert surface.native_edge == pytest.approx(100.0 * math.sqrt(2.0), rel=1e-6)   # of the usable triangle alone
    assert surface.mni_edge == pytest.approx(math.dist(mni[3:6], mni[6:9]), rel=1e-12)
    # A point on a usable vertex is that vertex in the other frame; a point over the triangle keeps its weights.
    there = ernie_surface.ernie_to_mni([[100.0, 0.0, 0.0], [25.0, 25.0, 7.0]], surface)
    assert there['points'][0] == pytest.approx(mni[3:6], abs=1e-4) and there['distances_mm'][0] == pytest.approx(0.0, abs=1e-4)
    weights = (0.5, 0.25, 0.25)
    blend = [sum(w * mni[3 * v + axis] for w, v in zip(weights, (0, 1, 2))) for axis in range(3)]
    assert there['points'][1] == pytest.approx(blend, abs=1e-3) and there['distances_mm'][1] == pytest.approx(7.0, abs=1e-4)
    back = ernie_surface.mni_to_ernie([mni[6:9]], surface)
    assert back['points'][0] == pytest.approx([0.0, 100.0, 0.0], abs=1e-4)
    # The unusable triangle carries nothing: its far vertex comes back from the usable one.
    far = ernie_surface.ernie_to_mni([[100.0, 100.0, 300.0]], surface)
    assert far['distances_mm'][0] == pytest.approx(math.sqrt(50.0 ** 2 * 2 + 300.0 ** 2), rel=1e-6)
    onto = ernie_surface.project_onto_scalp([[100.0, 100.0, 300.0], [25.0, 25.0, -9.0]], surface)  # the whole scalp
    assert onto['distances_mm'] == pytest.approx([0.0, 9.0], abs=1e-4)
    for bad in ([[1.0, 2.0]], [[1.0, 2.0, math.nan]], ['abc']):
        with pytest.raises(ValueError, match='坐标必须是有限的三维数值'):
            ernie_surface.ernie_to_mni(bad, surface)
    with pytest.raises(ValueError, match='长度不符'):
        ernie_surface.unpack_surface(scalp[:-2], buffer, mapping)
    with pytest.raises(ValueError, match='长度不符'):
        ernie_surface.unpack_surface(scalp, buffer + b'\x01', mapping)
    with pytest.raises(ValueError, match='格式不符'):
        ernie_surface.unpack_surface(scalp, buffer[:-1] + b'\x02', mapping)


def test_the_adapter_finds_reads_and_checks_the_files_of_a_root(tmp_path, monkeypatch):
    root = str(ROOT)
    assert model_data.public_dir(root) == str(ROOT / 'webapp/public')
    mapping = model_data.load_mapping(root)
    assert model_data.load_mapping(root) is mapping and ernie_mni.load_mapping(root) is mapping  # parsed once
    assert model_data.load_mapping(root + '/') is mapping and model_data.load_mapping(root + '/webapp/..') is mapping
    atlas = model_data.load_roi_atlas(root)
    assert model_data.load_roi_atlas(root) is atlas and len(atlas['dictionary_roi_indices']) > 0
    surface = model_data.verified_surface(root=root)
    assert surface.mapping is mapping and isinstance(surface, ernie_surface.ErnieMniSurface)
    assert len(surface.native) == 3 * int(mapping['scalp_buffer']['vertices'])
    # The digests are the mapping's: one byte changed in either buffer is refused, before anything is unpacked.
    public = Path(model_data.public_dir(root))
    scalp = (public / str(mapping['scalp_buffer']['file']).lstrip('/')).read_bytes()
    buffer = (public / str(mapping['mni_buffer']['file']).lstrip('/')).read_bytes()
    assert model_data.verified_surface(scalp, buffer, root=root).native == surface.native
    for changed in ((scalp[:-1] + bytes([scalp[-1] ^ 1]), buffer), (scalp, buffer[:-1] + bytes([buffer[-1] ^ 1]))):
        with pytest.raises(ValueError, match='校验失败'):
            model_data.verified_surface(*changed, root=root)
    # No such root, and a root without the files.
    for call in (model_data.public_dir, model_data.load_mapping, model_data.load_roi_atlas,
                 lambda where: model_data.verified_surface(root=where)):
        with pytest.raises(ValueError, match='repository root does not exist'):
            call(str(ROOT / 'no-such-root'))
        with pytest.raises(OSError):
            call(str(tmp_path)) if call is not model_data.public_dir else Path(call(str(tmp_path)), 'x').read_bytes()
    # A mapping that names a buffer which is not there.
    (tmp_path / 'webapp/public/data').mkdir(parents=True)
    (tmp_path / 'webapp/public/data/ernie-mni-mapping.json').write_text(
        '{"scalp_buffer":{"file":"/models/none.bin","sha256":""},"mni_buffer":{"file":"/data/none.bin","sha256":""}}')
    with pytest.raises(ValueError, match='无法读取Ernie–MNI映射数据'):
        model_data.verified_surface(root=str(tmp_path))
    # ``surface_from_buffers`` keeps its optional mapping: none given is that of the root in force.
    scalp, buffer, tiny, *_ = _tiny_surface()
    assert model_data.surface_from_buffers(scalp, buffer, tiny).mapping is tiny
    asked = []
    monkeypatch.setattr(model_data, 'load_mapping', lambda root=None: asked.append(root) or tiny)
    assert model_data.surface_from_buffers(scalp, buffer).usable == [1, 0] and asked == [None]


def test_the_mapping_module_gives_every_name_it_had():
    homes = {
        model_data: ('MAPPING_REL', 'load_mapping', 'surface_from_buffers', 'verified_surface'),
        ernie_surface: ('ErnieMniSurface', 'ernie_to_mni', 'mni_to_ernie', 'project_onto_scalp'),
    }
    for home, names in homes.items():
        for name in names:
            assert getattr(ernie_mni, name) is getattr(home, name), name
    assert ernie_mni.__all__ == ['ErnieMniSurface', 'load_mapping', 'verified_surface', 'surface_from_buffers',
                                 'ernie_to_mni', 'mni_to_ernie', 'project_onto_scalp']
    assert sorted(name for names in homes.values() for name in names if name != 'MAPPING_REL') == sorted(ernie_mni.__all__)
