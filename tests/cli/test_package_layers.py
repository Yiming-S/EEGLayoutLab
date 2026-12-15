"""The direction of the imports inside ``eeglayoutlab``, and the tools that keep JavaScript's behaviour.

``compat`` (V8's sort, JavaScript's absent and truthy values) stands on the standard library alone; ``core``
computes on ``compat`` and ``schemas`` and imports no task system; ``adapters`` read and write for ``core``;
``forward`` (since phase 4, slice 7) computes and caches forward fields on both; ``workflows`` put them together.
``plugins``, the public interface of plugins (plan 0006, slice 1), is the lowest layer beside ``compat``: the layers
above may import it, and it stands on the standard library and numpy alone, all that a plugin's author may count on.
What still looks the other way is named here, module by module, so that a new exception fails this file and a
removed one is taken off the list:

- ``adapters/model_data.py`` knows the rule of the scientific root (``jobs.runtime``, ``jobs.nodepath``), the one
  place on this side.
- ``adapters/extensions/resolver.py``, the plugin resolver (plan 0006, slice 3), finds a plugin's modules with
  ``importlib`` (``find_spec``, ``source_from_cache``), importing nothing by a string and running nothing of the
  plugin. The rules it reads code by, shared with the reading of the workers' closures, are
  ``adapters/import_reading.py``'s, which ``workers/closure.py`` imports: no exception of direction.
- ``adapters/extensions/loader.py``, the one loading boundary of plugins (plan 0006, slice 5), makes the only
  ``importlib.metadata.EntryPoint`` and calls its ``load()``, by the target the resolver read from the installed
  metadata; nothing else imports by a string.
- ``plugins/testing.py``, the conformance kit, may call the host's private code of plugins (design 0006, section 2):
  inside its functions, ``eeglayoutlab.plugins`` and ``eeglayoutlab.adapters`` and nothing else; what it imports at
  module level is held to its layer. That importing the kit then loads nothing of the host is held at run time too,
  in a fresh interpreter, by
  ``tests/plugins/test_public_module.py::test_importing_the_module_and_its_kit_loads_numpy_and_nothing_of_the_host``.

``forward/reception_forward_provider.py`` computed a field with the coordinate evaluation of
``workflows/design_evaluation.py`` until that module was split (phase 4 plan, slice 7, decision 2): the bank and the
forward fields of a layout are ``forward/bank.py`` and ``forward/layout_fields.py`` now, the provider takes them
there, and no module of ``forward`` imports a use case (tests/test_design_evaluation_split.py).

Two modules that slice 7 moved whole are named until they are split: ``forward/reception_forward_provider.py`` reads
the metadata of the installed distributions (``importlib.metadata``, ``importlib.util.find_spec``), importing nothing
by a string, and ``adapters/formats/eeg_recording.py`` still takes the scientific root where it finds a cap's file.

Ten modules of ``core`` were old homes: each gave the public names of a module that 0.3.0 split and defined nothing
(``OLD_HOMES``). They left in slice 7 (decision 6) and nothing forwards them (decision F9): there is no such module,
no file names one, and every name one gave is defined in the module that the table here names (``GAVE``).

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
import re
import struct
import sys

import pytest

from eeglayoutlab.adapters import model_data
from eeglayoutlab.compat import jssort, jsvalues
from eeglayoutlab.core.geometry import ernie_surface

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / 'src/eeglayoutlab'

# The ten old homes of ``eeglayoutlab.core``, by the name each had there.
OLD_HOMES = ('bids', 'channel_subset', 'design_file', 'ernie_mni', 'fmri_prior', 'geometry_ranking', 'hardware_sizing',
             'head_personalization', 'head_registration', 'montage')
# {old home: {module of ``eeglayoutlab`` that defines them: the names the old home listed in its ``__all__``}}. The
# public surface of before, name by name: a name leaves this table with a line in the changelog, not silently.
GAVE = {
    'bids': {
        'adapters.formats.bids_electrodes': ('POSITION_PROVENANCE', 'REGION_DESCRIPTION', 'SPARSE_REGION_DESCRIPTION',
                                             'bids_needs_mni_surface', 'export_mni_bids_electrodes'),
        'workflows.coordinates': ('parse_bids_electrodes', 'export_bids_electrodes', 'parse_electrode_labels'),
    },
    'channel_subset': {
        'core.recordings.channel_subset': ('SUBSET_SCHEMA', 'SUMMARY_SCHEMA', 'PRIOR_SCHEMA', 'DEFAULT_COUNTS',
                                           'RANDOM_DRAWS', 'CHANNEL_PRESENCE', 'TEN_TWENTY', 'Matrix', 'stats',
                                           'covariance_matrix', 'restrict', 'reconstruction_error', 'greedy_order',
                                           'generator', 'channel_subsets'),
    },
    'design_file': {
        'core.geometry.electrode_design': ('validate_design', 'scientific_design'),
        'adapters.formats.design_file': ('design_csv', 'parse_design'),
        'workflows.coordinates': ('nearest_cap_labels', 'default_electrode_names'),
    },
    'ernie_mni': {
        'core.geometry.ernie_surface': ('ErnieMniSurface', 'ernie_to_mni', 'mni_to_ernie', 'project_onto_scalp'),
        'adapters.model_data': ('load_mapping', 'verified_surface', 'surface_from_buffers'),
    },
    'fmri_prior': {
        'adapters.formats.data_prior_file': ('DATA_PRIOR_SCHEMA', 'normalize_data_prior', 'data_prior_from_file',
                                             'export_scenario_data_prior_json'),
        'core.models.cortical_prior': ('DATA_PRIOR_REGIONS', 'DATA_PRIOR_LENGTHS_MM', 'SCENARIO_PRIOR_PRESETS',
                                       'scenario_preset_for', 'exact_scenario_preset'),
        'adapters.formats.nifti': ('NIFTI_DECOMPRESSED_MAX_BYTES', 'NIFTI_DECOMPRESSED_TOO_LARGE',
                                   'NIFTI_GZIP_CORRUPTED', 'decompress_gzip_if_needed', 'parse_nifti_header',
                                   'build_synthetic_fmri_nifti'),
        'adapters.model_data': ('load_roi_atlas',),
        'workflows.fmri_prior': ('dictionary_roi_shares', 'scores_to_region_gains', 'ernie_cortical_to_mni',
                                 'project_mni_peaks_to_data_prior', 'nifti_volume_to_data_prior'),
        'adapters.formats.fmri_peaks': ('parse_fmri_peak_table',),
    },
    'geometry_ranking': {
        'workflows.head_fit': ('reference_targets', 'rank_layouts'),
        'core.geometry.ranking': ('coverage_distance_mm', 'coordinate_key'),
    },
    'hardware_sizing': {
        'core.geometry.sizing': ('HARDWARE_SIZING_SCHEMA', 'DEFAULT_HARDWARE_PARAMETERS',
                                 'HARDWARE_PARAMETER_SOURCE_LABEL', 'HARDWARE_PARAMETER_FIELDS',
                                 'HARDWARE_PARAMETER_GROUPS', 'HARDWARE_GEOMETRY_PARAMETER_IDS',
                                 'HARDWARE_TIER_FACTOR_MESSAGE', 'coerce_hardware_parameters',
                                 'hardware_parameter_value', 'with_hardware_parameter',
                                 'is_example_hardware_parameter', 'hardware_parameter_source',
                                 'hardware_parameter_sources', 'changed_hardware_parameter_keys',
                                 'validate_hardware_parameters', 'format_percentile_tag', 'format_circumference_cm',
                                 'format_mount_limit_mm', 'hardware_archetypes', 'size_outline_scale',
                                 'classify_pod_mount', 'pod_mount_label', 'hardware_parameter_record'),
        'workflows.head_fit': ('analyze_hardware_sizing', 'electrode_local_frame', 'export_hardware_openscad'),
        'adapters.formats.hardware_cad': ('export_hardware_cad_csv', 'export_hardware_cad_json',
                                          'hardware_cad_filename'),
    },
    'head_personalization': {
        'core.geometry.personalization': ('PERSONALIZED_MONTAGE_SCHEMA', 'STANDARD64_EQUATOR',
                                          'PHOTO_FRONT_CROWN_BELOW_TRAGI', 'PHOTO_SIDE_CROWN_BELOW_TRAGUS',
                                          'equator_measurements', 'ellipse_circumference_mm',
                                          'dimensions_from_circumference_and_ci', 'classify_cephalic_index',
                                          'cephalic_class_label'),
        'workflows.head_fit': ('ernie_head_measurements', 'ernie_cranial_frame', 'ernie_fit_reference',
                               'photo_nasion_inion_per_fit_length', 'subject_head_presets',
                               'calibrate_from_photo_landmarks', 'morph_layout_to_subject'),
        'adapters.formats.personalized_montage': ('export_personalized_montage_csv',
                                                  'export_personalized_montage_json'),
    },
    'head_registration': {
        'core.geometry.registration': ('LANDMARK_WEIGHT', 'REGION_ASSIGNMENT_METHOD', 'UNIT_MM',
                                       'BALANCED_REGION_DESCRIPTION', 'region_sizes', 'assign_balanced_regions',
                                       'similarity_fit', 'register_head_points', 'imported_regions'),
        'workflows.coordinates': ('ernie_landmarks', 'landmark_similarity', 'place_on_ernie'),
    },
    'montage': {
        'workflows.coordinates': ('export_mne_elc', 'export_eeglab_sfp', 'parse_montage_file'),
        'adapters.formats.montage_files': ('read_mne_elc', 'read_eeglab_sfp', 'read_montage_file'),
    },
}
# What came through an old home beside its ``__all__``: constants and a type of the module that was split. Each is
# still a name of its module, defined there; whether that module lists it is the module's affair.
BESIDE = {
    'bids': {'adapters.formats.bids_electrodes': ('COORDINATE_DESCRIPTION', 'HEAD_COLUMNS', 'MNI_DESCRIPTION',
                                                  'PAIR_ERROR')},
    'design_file': {'core.geometry.electrode_design': ('ELECTRODES', 'MIN_ELECTRODES', 'MIN_REGION_ELECTRODES')},
    'ernie_mni': {'adapters.model_data': ('MAPPING_REL',)},
    'geometry_ranking': {'core.geometry.ranking': ('MAX_ELECTRODES', 'MIN_ELECTRODES')},
    'hardware_sizing': {'core.geometry.sizing': ('Point3',)},
    'head_personalization': {'core.geometry.personalization': ('Point3',)},
    'head_registration': {'core.geometry.registration': ('MAX_ITERATIONS', 'TOLERANCE_MM')},
}


def _statements(path: Path, *, at_import: bool = False) -> list[ast.AST]:
    """The import statements of the module at ``path``, anywhere in its text; with ``at_import``, only those outside
    every function, the ones that can run when the module is imported."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    inside = {id(node) for function in ast.walk(tree) if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
              for node in ast.walk(function) if node is not function} if at_import else set()
    return [node for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom)) and id(node) not in inside]


def _targets(path: Path, *, at_import: bool = False) -> set[str]:
    """The modules of ``eeglayoutlab`` that the module at ``path`` imports, anywhere in its text (``at_import``:
    outside its functions), by full name. A name taken from the package or from one of its sub-packages counts as a
    module of it (``from ..jobs import nodepath`` is ``eeglayoutlab.jobs.nodepath``). A file outside the package
    reaches it by a full name alone."""
    package = ['eeglayoutlab', *path.relative_to(PACKAGE).parts[:-1]] if path.is_relative_to(PACKAGE) else None
    found: set[str] = set()
    for node in _statements(path, at_import=at_import):
        if isinstance(node, ast.ImportFrom):
            module = node.module.split('.') if node.module else []
            if node.level and package is None:
                continue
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


def _outside(path: Path, *, at_import: bool = False) -> set[str]:
    """The top-level modules from outside the package that the module at ``path`` imports (``at_import``: outside its
    functions)."""
    found: set[str] = set()
    for node in _statements(path, at_import=at_import):
        if isinstance(node, ast.ImportFrom):
            if not node.level and node.module.split('.')[0] != 'eeglayoutlab':
                found.add(node.module.split('.')[0])
        else:
            found.update(alias.name.split('.')[0] for alias in node.names if alias.name.split('.')[0] != 'eeglayoutlab')
    return found


_OLD_HOME_IN_TEXT = re.compile(r'(?<![A-Za-z0-9_])core[./](?:%s)(?![A-Za-z0-9_])' % '|'.join(OLD_HOMES))


def _old_homes_named(path: Path) -> list[str]:
    """Where the Python file at ``path`` names an old home: an import of any form, an attribute of ``core`` in its
    code, and a string that holds the dotted name or the file's path (what ``importlib``, a patch or a file list
    would be given; a docstring is a string too)."""
    full = {f'eeglayoutlab.core.{old}' for old in OLD_HOMES}
    lines = []
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Attribute) and node.attr in OLD_HOMES:
            if ast.unparse(node.value).split('.')[-1] == 'core':
                lines.append((node.lineno, node.col_offset, f'the attribute {ast.unparse(node)}'))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            lines.extend((node.lineno, node.col_offset, f'the string {match.group(0)}')
                         for match in _OLD_HOME_IN_TEXT.finditer(node.value))
    return [*(f'imports {target}' for target in sorted(_targets(path) & full)),
            *(f'line {line}: {what}' for line, _, what in sorted(lines))]


def _own_names(text: str) -> set[str]:
    """The names that the text of a module defines itself: the last statement of its top level that binds the name
    is a ``def``, a ``class`` or an assignment, not an import, and not an assignment of a name that the module
    imported from the project (``name = other.name`` passes a name on; ``LIMIT = math.inf`` is the module's own)."""
    own: set[str] = set()
    project: set[str] = set()
    for node in ast.parse(text).body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = {(alias.asname or alias.name).split('.')[0] for alias in node.names}
            origins = [node.module or ''] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names]
            if getattr(node, 'level', 0) or any(origin.split('.')[0] == 'eeglayoutlab' for origin in origins):
                project |= names
            own -= names
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            own.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {leaf.id for target in targets for leaf in ast.walk(target)
                     if isinstance(leaf, ast.Name) and isinstance(leaf.ctx, ast.Store)}
            value = node.value
            while isinstance(value, ast.Attribute):
                value = value.value
            own = own - names if isinstance(value, ast.Name) and value.id in project else own | names
    return own


def defined_in(module, name: str) -> bool:
    """Whether ``module`` itself defines ``name``: its text does (``_own_names``), and a function or a class says in
    ``__module__`` that it is the module's."""
    value = getattr(module, name, None)
    says = value.__module__ == module.__name__ if inspect.isfunction(value) or inspect.isclass(value) else True
    return name in _own_names(Path(module.__file__).read_text(encoding='utf-8')) and says


def test_the_reading_of_imports_sees_each_form(tmp_path, tmp_path_factory, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], 'PACKAGE', tmp_path)  # a small package of its own to read
    module = tmp_path / 'core' / 'models' / 'thing.py'
    module.parent.mkdir(parents=True)
    module.write_text('from ...jobs import nodepath, runtime as r\nfrom .. import jsmath\nfrom ... import server\n'
                      'import eeglayoutlab.cli.run as run\nimport json\nfrom os import path\nfrom ..pareto import dominates\n'
                      'if False:\n    from ...schemas.jsjson import parse\n'
                      'def f():\n    from eeglayoutlab.workflows.x import y\n    from . import sibling\n    from .near import z\n')
    assert _targets(module) == {
        'eeglayoutlab.jobs.nodepath', 'eeglayoutlab.jobs.runtime', 'eeglayoutlab.core.jsmath', 'eeglayoutlab.server',
        'eeglayoutlab.cli.run', 'eeglayoutlab.core.pareto', 'eeglayoutlab.schemas.jsjson', 'eeglayoutlab.workflows.x',
        'eeglayoutlab.core.models', 'eeglayoutlab.core.models.near'}
    assert _reached(module) == {'jobs', 'core', 'server', 'cli', 'schemas', 'workflows'}
    assert _outside(module) == {'json', 'os'}
    package = tmp_path / 'adapters' / '__init__.py'  # a package's own file: one dot is the package itself
    package.parent.mkdir()
    package.write_text('from . import formats\nfrom .. import compat\nfrom ..core.models import cortical_prior\n')
    assert _targets(package) == {'eeglayoutlab.adapters.formats', 'eeglayoutlab.compat', 'eeglayoutlab.core.models'}
    # A file outside the package reaches it by a full name alone: its relative imports stay where it is.
    outside = tmp_path_factory.mktemp('tests') / 'test_thing.py'
    outside.write_text('from .support import ROOT\nfrom .. import worker_files\n'
                       'from eeglayoutlab.core import jsmath, pareto\nimport eeglayoutlab.jobs.queue as q\nimport pytest\n')
    assert _targets(outside) == {'eeglayoutlab.core.jsmath', 'eeglayoutlab.core.pareto', 'eeglayoutlab.jobs.queue'}
    # What runs when a module is imported: a class body does, a function's body (a method's, a nested one's) not.
    kit = tmp_path / 'plugins' / 'kit.py'
    kit.parent.mkdir()
    kit.write_text('import numpy\nfrom . import API_VERSION\nclass Check:\n    from ..core import jsmath\n'
                   '    def run(self):\n        from ..adapters import extensions\n'
                   'async def later():\n    import eeglayoutlab.jobs.queue\n'
                   'def check():\n    import scipy\n    def inner():\n        from ..workflows import x\n')
    assert _targets(kit) == {'eeglayoutlab.plugins.API_VERSION', 'eeglayoutlab.core.jsmath',
                             'eeglayoutlab.adapters.extensions', 'eeglayoutlab.jobs.queue', 'eeglayoutlab.workflows.x'}
    assert _targets(kit, at_import=True) == {'eeglayoutlab.plugins.API_VERSION', 'eeglayoutlab.core.jsmath'}
    assert _outside(kit) == {'numpy', 'scipy'} and _outside(kit, at_import=True) == {'numpy'}
    assert _targets(module, at_import=True) == {
        'eeglayoutlab.jobs.nodepath', 'eeglayoutlab.jobs.runtime', 'eeglayoutlab.core.jsmath', 'eeglayoutlab.server',
        'eeglayoutlab.cli.run', 'eeglayoutlab.core.pareto', 'eeglayoutlab.schemas.jsjson'}


def test_the_direction_of_the_imports():
    may_import = {
        'plugins': {'plugins'},
        'compat': {'compat'},
        'core': {'core', 'compat', 'schemas', 'plugins'},
        'adapters': {'adapters', 'core', 'compat', 'schemas', 'plugins'},
        'forward': {'forward', 'adapters', 'core', 'compat', 'schemas', 'plugins'},
        'workflows': {'workflows', 'forward', 'adapters', 'core', 'compat', 'schemas', 'plugins'},
    }
    looks_the_other_way = {
        # A given root must exist (Node's path rules for it); the files are the package's resources (slice 13).
        'adapters/model_data.py': {'eeglayoutlab.jobs.nodepath', 'eeglayoutlab.jobs.runtime'},
    }
    # The conformance kit may call the host's private code of plugins, from inside its functions only (plan 0006,
    # slice 1): what it imports when it is imported is held to its layer, and what its functions import to these. The
    # host's rules of a writer's file names are ``layout_files``' (slice 11: the kit checks them).
    imports_the_host_in_functions = {'plugins/testing.py': {'plugins', 'adapters', 'layout_files'}}
    # The modules that read the installed distributions with ``importlib``, by the calls each makes.
    reads_metadata = {
        'forward/reception_forward_provider.py': {'importlib.metadata.distribution', 'importlib.util.find_spec'},
        # Finds a plugin's modules without running them, and the source of a bytecode cache (plan 0006, slice 3).
        'adapters/extensions/resolver.py': {'importlib.util.find_spec', 'importlib.util.source_from_cache'},
        # The one loading boundary of plugins: the only EntryPoint.load() (plan 0006, slice 5;
        # tests/plugins/test_loading_boundary.py). Its verifying finder builds the specs of a plugin's witnessed source
        # modules, and of their namespace parents, itself, from the witnessed files (plan 0006, slice 7).
        'adapters/extensions/loader.py': {'importlib.metadata.EntryPoint', 'importlib.util.spec_from_file_location',
                                          'importlib.machinery.ModuleSpec'},
        # Reads ``ModuleSpec`` and ``SOURCE_SUFFIXES`` to check that a module is still as the verifying loader left it,
        # and calls nothing of ``importlib`` (plan 0006, slice 7).
        'adapters/extensions/running.py': set(),
    }
    found = {}
    read = dict.fromkeys(may_import, 0)
    for layer, allowed in may_import.items():
        for path in sorted((PACKAGE / layer).rglob('*.py')):
            read[layer] += 1
            in_functions = imports_the_host_in_functions.get(str(path.relative_to(PACKAGE)))
            beyond = {target for target in _targets(path, at_import=in_functions is not None)
                      if target.split('.')[1] not in allowed}
            if in_functions is not None:
                beyond |= {target for target in _targets(path) if target.split('.')[1] not in in_functions}
            if beyond:
                found[str(path.relative_to(PACKAGE))] = beyond
            # No import by a string either, which this reading would not see.
            tree = ast.parse(path.read_text(encoding='utf-8'))
            if str(path.relative_to(PACKAGE)) in reads_metadata:
                used = {ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and ast.unparse(node.func).startswith('importlib.')}
                assert used == reads_metadata[str(path.relative_to(PACKAGE))], used
            else:
                assert 'importlib' not in _outside(path), path
            assert not [node for node in ast.walk(tree) if isinstance(node, ast.Name) and node.id == '__import__'], path
    assert found == looks_the_other_way
    assert all((PACKAGE / name).is_file() for name in imports_the_host_in_functions)
    assert all(count >= 2 for count in read.values()), read  # each directory was read
    # ``compat`` is the standard library's and nothing else's.
    for path in sorted((PACKAGE / 'compat').glob('*.py')):
        assert _outside(path) <= {'__future__', 'math', 'typing'}, path.name
    assert {path.name for path in (PACKAGE / 'compat').glob('*.py')} == {'__init__.py', 'jssort.py', 'jsvalues.py'}
    # ``plugins`` is the standard library's and numpy's, in every function too (the kit's included).
    for path in sorted((PACKAGE / 'plugins').rglob('*.py')):
        assert _outside(path) - set(sys.stdlib_module_names) <= {'numpy'}, path.name
    assert sorted(path.relative_to(PACKAGE / 'plugins').as_posix() for path in (PACKAGE / 'plugins').rglob('*.py')) \
        == ['__init__.py', 'testing.py']


def test_the_science_that_came_from_compact_eeg_imports_the_core_alone():
    """Phase 4 plan, slice 6: the numeric modules of ``compact_eeg`` are modules of ``core`` now (metrics, noise and
    scoring, the LMMSE kernels, the surface, packing and region geometry, the searches), and so is the calculation
    of the reception simulation (``core/simulation``: what the three workflow modules of the same names computed;
    the reading of a root's inputs is in ``workflows`` and ``adapters``, tests/test_reception_split.py). Slice 7
    split the data prior the same way: its calculation is ``core/models/data_prior.py``, the reading of a root and
    the fit over summaries stay in the workflow module of that name (tests/test_data_prior_split.py). The split of
    the coordinate evaluation is not of this list: its bank and its layout fields read a root's files and are
    modules of ``forward`` (tests/test_design_evaluation_split.py). A worker imports the modules listed here from
    the scientific root, which holds of this package only its workers and the science, so they name nothing outside
    ``eeglayoutlab.core``: not the package they left, no reader, no task system, not even ``compat``."""
    core = PACKAGE / 'core'
    simulation = sorted((core / 'simulation').glob('*.py'))
    assert [path.name for path in simulation] == ['__init__.py', 'source_reception.py', 'source_reception_v2.py',
                                                  'source_roi.py']
    moved = [*sorted((core / 'metrics').glob('*.py')), *sorted((core / 'evaluation').glob('*.py')),
             *sorted((core / 'search').glob('*.py')),
             *(core / 'geometry' / name for name in ('surface.py', 'packing_pilot.py', 'fixed64_geometry.py',
                                                     'multiregion_geometry.py', 'radius_domain.py')),
             *simulation, core / 'models' / 'data_prior.py']
    assert len([path for path in moved if path.name != '__init__.py']) == 20 and all(path.is_file() for path in moved)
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
    # The package they left is gone (slice 7): ``src`` holds one package and nothing forwards the old names. That
    # no module passes on a name of the core it does not use is tests/test_passed_on_names.py.
    assert sorted(path.name for path in PACKAGE.parent.iterdir()
                  if path.name != '__pycache__' and not path.name.endswith('.egg-info')) == ['eeglayoutlab']
    assert importlib.util.find_spec('compact_eeg') is None


def _imports_of_the_package_that_left(path: Path) -> list[int]:
    return [node.lineno for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'), str(path)))
            for name in ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                         else [node.module or ''] if isinstance(node, ast.ImportFrom) and not node.level else [])
            if name.split('.')[0] == 'compact_eeg']


def test_no_file_imports_the_package_that_left(tmp_path):
    """``compact_eeg`` is gone (slice 7). An import of it in a function or in a branch that rarely runs would fail
    only when that line runs, and the closure, which reads one package, would not see it. No Python file of the
    project has such a statement (the names of the old modules in strings are the Node host's, kept for the
    recorded comparisons)."""
    found, read = [], 0
    for directory in ('src', 'scripts', 'tests', 'packaging', 'examples'):
        for path in sorted((ROOT / directory).rglob('*.py')):
            read += 1
            found += [f'{path.relative_to(ROOT)}:{line}' for line in _imports_of_the_package_that_left(path)]
    assert found == [] and read > 300, (found, read)
    sample = tmp_path / 'sample.py'
    sample.write_text('import os\nimport compact_eeg\ndef f():\n    from compact_eeg.surface_admissibility import x\n'
                      '    import compact_eeg.workflows.paths as paths\n    from . import compact_eeg\n'
                      "NAME = 'compact_eeg.metrics'\n", encoding='utf-8')
    assert _imports_of_the_package_that_left(sample) == [2, 4, 5]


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


def test_there_is_no_old_home_and_no_file_names_one():
    """Phase 4 plan, slice 7, decision 6, and decision F9: the ten modules are not there, as a file, as a package, as
    a module that can be found or as a name of ``core`` (which a ``__getattr__`` of the package would be), and no
    Python file of the project imports one or names one in a string."""
    core = importlib.import_module('eeglayoutlab.core')
    assert len(OLD_HOMES) == len(set(OLD_HOMES)) == 10
    for old in OLD_HOMES:
        assert not (PACKAGE / 'core' / f'{old}.py').exists() and not (PACKAGE / 'core' / old).exists(), old
        assert importlib.util.find_spec(f'eeglayoutlab.core.{old}') is None, old
        assert not hasattr(core, old), old
    found = []
    read = dict.fromkeys(('src', 'tests', 'scripts', 'packaging', 'examples'), 0)
    for directory in read:
        assert (ROOT / directory).is_dir(), directory
        for path in sorted((ROOT / directory).rglob('*.py')):
            read[directory] += 1
            found += [f'{path.relative_to(ROOT)}: {what}' for what in _old_homes_named(path)]
    assert found == []
    # Each directory that holds Python was read (the recipe and the examples hold none today).
    assert read['src'] > 150 and read['tests'] > 150 and read['scripts'] > 5, read


def test_the_reading_of_old_homes_sees_each_form(tmp_path, monkeypatch):
    """Each way a file could still name an old home is a finding, and the modules that hold the code now are not.
    The samples are put together here, so that this file holds no such name in a string of its own."""
    monkeypatch.setattr(sys.modules[__name__], 'PACKAGE', tmp_path / 'eeglayoutlab')
    old, other = 'montage', 'design_file'
    outside = tmp_path / 'tests' / 'test_thing.py'
    outside.parent.mkdir()
    outside.write_text('\n'.join((
        f'"""What ``core.{other}`` gave."""',
        f'from eeglayoutlab.core.{old} import read_mne_elc',
        f'from eeglayoutlab.core import jsmath, {other} as d',
        f'import eeglayoutlab.core.{old} as m',
        f'import eeglayoutlab.core.{old}',
        'from eeglayoutlab import core',
        f'core.{other}.parse_design, eeglayoutlab.core.{old}.read_mne_elc',
        f'patch("eeglayoutlab.core.{old}.read_mne_elc")',
        f'FILES = ["src/eeglayoutlab/core/{other}.py"]',
        f'from .{old} import x',  # a module of the tests' own
        '')))
    assert _old_homes_named(outside) == [
        f'imports eeglayoutlab.core.{other}', f'imports eeglayoutlab.core.{old}',
        f'line 1: the string core.{other}', f'line 7: the attribute core.{other}',
        f'line 7: the attribute eeglayoutlab.core.{old}', f'line 8: the string core.{old}',
        f'line 9: the string core/{other}']
    inside = tmp_path / 'eeglayoutlab' / 'core' / 'geometry' / 'thing.py'
    inside.parent.mkdir(parents=True)
    inside.write_text(f'from .. import {old}\n')
    assert _old_homes_named(inside) == [f'imports eeglayoutlab.core.{old}']
    inside.write_text(f'def f():\n    from ..{other} import parse_design\n')
    assert _old_homes_named(inside) == [f'imports eeglayoutlab.core.{other}']
    use_case = tmp_path / 'eeglayoutlab' / 'workflows' / 'thing.py'
    use_case.parent.mkdir()
    use_case.write_text(f'from ..core.{old} import read_mne_elc\nfrom ..core import {other}\n')
    assert _old_homes_named(use_case) == [f'imports eeglayoutlab.core.{other}', f'imports eeglayoutlab.core.{old}']
    # The modules that hold the code, and names that only look alike.
    use_case.write_text('\n'.join((
        '"""``core.geometry.ranking``, ``core.recordings.channel_subset``, ``adapters.formats.design_file``."""',
        'from ..core.geometry import ranking, registration',
        'from ..core.recordings.channel_subset import channel_subsets',
        'from ..adapters.formats import design_file, montage_files',
        'from ..adapters.formats.bids_electrodes import export_mni_bids_electrodes',
        'from . import fmri_prior',
        f'PATHS = ["adapters/formats/{other}.py", "score.{old}", "core.{old}_files", "encore/{old}.py"]',
        f'design_file.parse_design, fmri_prior.load_mapping, score.{old}',
        '')))
    assert _old_homes_named(use_case) == []


def test_each_name_an_old_home_gave_is_defined_in_the_module_named_here():
    """What an old home gave as the same object is a name of the module that holds the code: an attribute of it,
    defined there and not passed on from another module, and listed in its ``__all__`` when the old home listed it.
    A name that moves again fails here until the table names its module."""
    assert sorted(GAVE) == sorted(OLD_HOMES) and set(BESIDE) <= set(GAVE)
    assert {old: sum(len(names) for names in homes.values()) for old, homes in GAVE.items()} == {
        'bids': 8, 'channel_subset': 15, 'design_file': 6, 'ernie_mni': 7, 'fmri_prior': 22, 'geometry_ranking': 4,
        'hardware_sizing': 29, 'head_personalization': 18, 'head_registration': 12, 'montage': 6}
    checked = 0
    for old in OLD_HOMES:
        given = [name for table in (GAVE, BESIDE) for names in table.get(old, {}).values() for name in names]
        assert len(set(given)) == len(given), old  # one module for each name
        for table in (GAVE, BESIDE):
            for home, names in table.get(old, {}).items():
                module = importlib.import_module(f'eeglayoutlab.{home}')
                for name in names:
                    assert hasattr(module, name), (old, home, name)
                    assert defined_in(module, name), (old, home, name)
                    assert table is BESIDE or name in module.__all__, (old, home, name)
                    checked += 1
    assert checked == 127 + 14
    # The reading tells a definition from a name passed on: the use cases import the loaders they call.
    fmri_prior = importlib.import_module('eeglayoutlab.workflows.fmri_prior')
    assert fmri_prior.load_mapping is model_data.load_mapping
    assert defined_in(model_data, 'load_mapping') and not defined_in(fmri_prior, 'load_mapping')
    assert not defined_in(model_data, 'no_such_name') and not defined_in(model_data, 'Path')
    sample = ('from ..adapters import model_data\nfrom .ranking import rank_layouts, coordinate_key as key\n'
              'import math\n'
              'def reference_targets(root=None):\n    return 1\n'
              'class Surface:\n    pass\n'
              'LIMIT = math.inf\nPoint3 = tuple[float, float, float]\nA, B = 1, 2\nC: int = 3\nD: int\n'
              'load_mapping = model_data.load_mapping\nMAPPING_REL = model_data.MAPPING_REL\nSurface.kind = 2\n'
              'def rank_layouts():\n    pass\n'            # imported, then defined: the module's own
              'def coverage():\n    pass\nfrom .ranking import coverage\n'  # defined, then imported: passed on
              'E = 1\nE = model_data.E\nif C:\n    F = 1\n')
    assert _own_names(sample) == {'reference_targets', 'Surface', 'LIMIT', 'Point3', 'A', 'B', 'C', 'rank_layouts'}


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
    from worker_files import resources_link

    root = str(ROOT)
    # The files are the package's resources, in the checkout's code tree (phase 4, slice 13).
    assert model_data.public_dir(root) == str(ROOT / 'src/eeglayoutlab/resources/webapp/public')
    mapping = model_data.load_mapping(root)
    assert model_data.load_mapping(root) is mapping  # parsed once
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
    # No such root; a root without code reads the package's files; a code tree without the files.
    assert model_data.public_dir(str(tmp_path)) == model_data.public_dir()
    resources_link(tmp_path)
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
