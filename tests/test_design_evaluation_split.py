"""The coordinate evaluation is split at its functions (phase 4 plan, slice 7, decision 1).

``eeglayoutlab.forward.bank`` holds the verified candidate bank of a root and its memory-mapped sidecar, and
``eeglayoutlab.forward.layout_fields`` the forward fields of a layout on the frozen head (the projection onto the
screened surface, the scalp-node table, native FEM, the conductivity scenarios). The workflow module,
``eeglayoutlab.workflows.design_evaluation``, keeps the rules of a request and the evaluation itself, and imports by
name what its own code calls. This file reads with ``test_reception_split.py``, which knows a module by its whole
name.

- A name is defined in one module (``STAYS``, ``BANK``, ``FIELDS``). None of the three has an ``__all__``: the module
  they come from had none, so no public name was ever listed.
- The two forward modules import the standard library, numpy, SciPy, threadpoolctl and, inside a function, the
  native libraries; of this project what a module of ``forward`` may (``forward``, ``adapters``, ``core``), which is
  no use case and nothing of the task system, and today the modules listed here.
- The workflow module imports of the two what its own code uses (``USED``), by name, and nothing to pass on.
- No Python file of the sources, the scripts or the tests takes a moved name through the workflow module: not by an
  import, not as an attribute of the module under any name, not in a string or a ``getattr`` that names it. One form
  is no taking and is listed (``REPLACED_WHERE_READ``): a test that replaces a name for a function of the workflow
  module names the workflow module, because that function reads the name there (it imported it by name). Such a
  replacement is of a name of ``USED``, and a name that only a forward module's function reads is replaced in the
  forward module.
- The reading sees each of these forms, a loop over names among them, and tells a replacement from a reading.
"""
from __future__ import annotations

import ast
from collections import Counter
import copy
from pathlib import Path
from typing import Optional

from test_reception_split import _defined, _origin, _taken, _top_level

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
WORKFLOW = 'eeglayoutlab.workflows.design_evaluation'
BANK_MODULE = 'eeglayoutlab.forward.bank'
FIELDS_MODULE = 'eeglayoutlab.forward.layout_fields'
# What the workflow module keeps: the rules of a request and the evaluation itself.
STAYS = {'REQUIRED_FIELDS', 'OPTIONAL_FIELDS', 'MINIMUM_ELECTRODES', 'MINIMUM_REGION_ELECTRODES',
         'validate_spacing_mm', 'validate_request', 'request_spacing_mm', '_check_subset_design',
         'layout_engine', 'MappedLayoutRefusal', 'head_space', 'displaced_indices', 'evaluate', 'main',
         # The result's version and the worker whose code it names (phase 4, slice 14).
         'SCHEMA', 'WORKER',
         # The hooks of plugins (plan 0006, slice 4).
         'PLUGIN_KIND', 'plugin_noise', 'request_noise_model', 'plugin_metrics',
         # A noise plugin computed (slice 7): its name's form, its bounds, the version of its result, the test.
         'PLUGIN_NAME', 'PLUGIN_EXCLUDED', 'PLUGIN_SCHEMA', 'is_plugin',
         # Metric plugins computed (slice 8): their bound, and the check of options that a noise plugin's shares.
         'PLUGIN_METRICS_LIMIT', '_plain_options'}
# The verified bank and its sidecar.
BANK = {'CANDIDATE_FIELDS', 'BANK_MMAP_RELATIVE_ROOT', 'BANK_MMAP_SCHEMA', 'BANK_MMAP_STALE_SECONDS',
        'BANK_MMAP_FREE_MARGIN_BYTES', 'load_bank', 'candidate_rows', 'bank_mmap_directory', '_open_bank_mmap',
        '_mapped_rows', '_discard_bank_mmap', '_bank_mmap_lock', 'publish_bank_mmap', '_remove_dead_temporaries',
        '_remove_stale_bank_mmaps'}
# The forward fields of a layout, and the default spacing that the projection and the rules of a request both read.
FIELDS = {'DEFAULT_SPACING_MM', 'ernie_scalp', 'scenario_tables', 'scenario_fields', 'candidate_projector',
          'frozen_sources', 'ERNIE_SOURCE_EXCEPTIONS', 'checked_native_model', 'source_exceptions',
          'ernie_projection', 'table_field', 'native_field'}
MOVED = BANK | FIELDS
# What the workflow module's own code uses of the two forward modules.
USED = {BANK_MODULE: {'candidate_rows', 'load_bank'},
        FIELDS_MODULE: {'DEFAULT_SPACING_MM', 'ernie_projection', 'ernie_scalp', 'native_field', 'scenario_fields',
                        'scenario_tables', 'table_field'}}
# {test file: the names it replaces in the workflow module}, each for ``evaluate``, which reads them there.
REPLACED_WHERE_READ = {
    'tests/test_conductivity_scenarios.py': {'load_bank', 'table_field', 'native_field', 'ernie_projection',
                                             'scenario_fields'},
    'tests/test_design_evaluation.py': {'load_bank', 'ernie_projection', 'table_field', 'native_field'},
    'tests/test_design_evaluation_k.py': {'load_bank', 'scenario_tables', 'scenario_fields', 'native_field'},
    'tests/test_design_robustness_k.py': {'load_bank', 'ernie_scalp'},
    # The calls of the noise models' dispatch, recorded around ``evaluate`` (plan 0006, slice 4).
    'tests/test_noise_dispatch.py': {'load_bank', 'candidate_rows', 'scenario_tables', 'scenario_fields'},
}
# The calls that replace an attribute: ``monkeypatch.setattr``, ``setattr``, ``patch.object``, ``patch``, ``delattr``.
REPLACERS = ('setattr', 'object', 'patch', 'delattr')


def _tree(module: str) -> ast.Module:
    return ast.parse((SRC / f'{module.replace(".", "/")}.py').read_text(encoding='utf-8'))


def test_a_name_is_defined_in_one_module():
    workflow, bank, fields = _defined(WORKFLOW), _defined(BANK_MODULE), _defined(FIELDS_MODULE)
    assert workflow == STAYS and bank == BANK and fields == FIELDS
    assert not workflow & bank and not workflow & fields and not bank & fields
    for module in (WORKFLOW, BANK_MODULE, FIELDS_MODULE):  # as the module they come from: no list of public names
        assert '__all__' not in _top_level(module), module
    # The workflow module is still what the worker runs: its entry is the last statement of the file.
    last = _tree(WORKFLOW).body[-1]
    assert isinstance(last, ast.If) and ast.unparse(last.test) == "__name__ == '__main__'"


def test_the_forward_modules_import_no_use_case_and_nothing_of_the_task_system():
    outside = {}
    for module in (BANK_MODULE, FIELDS_MODULE):
        tree = _tree(module)
        outside[module] = {'top': set(), 'nested': set()}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [_origin(node, module.split('.')[:-1])]
            else:
                continue
            for name in names:
                if name.split('.')[0] == 'eeglayoutlab':  # of this project: what ``forward`` stands on
                    assert name.split('.')[1] in ('forward', 'adapters', 'core'), (module, name)
                else:
                    outside[module]['top' if node in tree.body else 'nested'].add(name.split('.')[0])
        # No import by a string, and no name of the module that gives one that it lacks.
        assert not [node for node in ast.walk(tree) if isinstance(node, ast.Name)
                    and node.id in ('__import__', 'import_module', 'importlib')], module
        assert '__getattr__' not in {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}, module
    # The bank reads, hashes and maps files; the lock of its sidecar is where the platform has one.
    assert outside[BANK_MODULE] == {
        'top': {'__future__', 'contextlib', 'hashlib', 'json', 'os', 'pathlib', 'shutil', 'time', 'uuid', 'numpy'},
        'nested': {'fcntl'}}
    # The fields are numbers; the surface projection is the native runtime's and is imported where it is used.
    assert outside[FIELDS_MODULE] == {'top': {'__future__', 'json', 'time', 'numpy', 'scipy', 'threadpoolctl'},
                                      'nested': {'cortech'}}
    # Today: the bank stands on the file primitives and the admission mask; the fields on the forward backends, each
    # imported inside the function that runs it. Neither imports the other, the provider, the core or a worker.
    imported = {}
    for module in (BANK_MODULE, FIELDS_MODULE):
        origins = {_origin(node, module.split('.')[:-1]) for node in ast.walk(_tree(module))
                   if isinstance(node, ast.ImportFrom)}
        imported[module] = {origin for origin in origins if origin.startswith('eeglayoutlab')}
    # (``eeglayoutlab.adapters`` is ``from ..adapters import data_files``: where a file of a data package is, slice 9.)
    assert imported[BANK_MODULE] == {'eeglayoutlab.adapters', 'eeglayoutlab.adapters.artifacts',
                                     'eeglayoutlab.forward.surface_admissibility'}
    assert imported[FIELDS_MODULE] == {
        'eeglayoutlab.adapters.artifacts', 'eeglayoutlab.forward', 'eeglayoutlab.forward.head_model',
        'eeglayoutlab.forward.head_package', 'eeglayoutlab.forward.cortical_fem',
        'eeglayoutlab.forward.scalp_node_table', 'eeglayoutlab.forward.shared_native_forward'}
    # No forward module looks up into the use cases any more: the provider takes the fields where they are.
    for path in sorted((SRC / 'eeglayoutlab/forward').glob('*.py')):
        package = ['eeglayoutlab', 'forward']
        origins = {_origin(node, package) for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
                   if isinstance(node, ast.ImportFrom)}
        assert not [origin for origin in origins if origin.startswith('eeglayoutlab.workflows')], path.name


def test_the_workflow_module_imports_of_the_forward_modules_what_it_uses():
    tree, package = _tree(WORKFLOW), WORKFLOW.split('.')[:-1]
    for module, used in USED.items():
        # One import of each, at the top and by name: the module has no name for either as a whole.
        of_module = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and module in (
            _origin(node, package), *(f'{_origin(node, package)}.{alias.name}' for alias in node.names))]
        assert len(of_module) == 1 and of_module[0] in tree.body and _origin(of_module[0], package) == module
        assert module not in _top_level(WORKFLOW).values()
        imported = {alias.asname or alias.name for alias in of_module[0].names}
        assert imported == used <= _defined(module) and not [alias for alias in of_module[0].names if alias.asname]
        # Each is read in the module's own code: no import is kept to pass on.
        assert used <= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert not [node for node in ast.walk(tree) if isinstance(node, ast.Import)
                and any(alias.name.startswith('eeglayoutlab') for alias in node.names)]
    assert '__getattr__' not in {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    # What moved and the workflow does not call, it does not have: a reader finds it in the forward module alone.
    bound = {alias.asname or alias.name for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
             for alias in node.names} | _defined(WORKFLOW)
    assert bound & MOVED == USED[BANK_MODULE] | USED[FIELDS_MODULE]


def _replacements(text: str) -> Counter:
    """``{(line, name): count}`` of the calls in a text that replace an attribute by name: ``setattr(x, 'name', ...)``,
    ``monkeypatch.setattr(x, 'name', ...)``, ``patch.object(x, 'name', ...)``, and the forms that name the target in
    one string (``patch('a.b.name')``, ``monkeypatch.setattr('a.b.name', ...)``), under the line ``_taken`` gives."""
    found: Counter = Counter()
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        if getattr(node.func, 'attr', getattr(node.func, 'id', None)) not in REPLACERS:
            continue
        first, second = node.args[0], node.args[1] if len(node.args) > 1 else None
        if isinstance(second, ast.Constant) and isinstance(second.value, str) and not isinstance(first, ast.Constant):
            found[(node.lineno, second.value)] += 1
        elif isinstance(first, ast.Constant) and isinstance(first.value, str) and '.' in first.value:
            found[(first.lineno, first.value.rsplit('.', 1)[1])] += 1
    return found


def _unrolled(text: str) -> Optional[str]:
    """The text with every loop over a literal sequence of strings written out, one copy of its body for each string
    with the loop's name replaced by it (``for name in ('a', 'b'): setattr(module, name, None)``); None if the text
    has no such loop. The lines are those of the new text."""
    made = []

    class Put(ast.NodeTransformer):
        def __init__(self, name: str, value: str):
            self.name, self.value = name, value

        def visit_Name(self, node: ast.Name) -> ast.AST:
            return ast.Constant(self.value) if node.id == self.name and isinstance(node.ctx, ast.Load) else node

    class Unroll(ast.NodeTransformer):
        def visit_For(self, node: ast.For) -> object:
            self.generic_visit(node)
            elements = node.iter.elts if isinstance(node.iter, (ast.Tuple, ast.List)) else []
            if not (isinstance(node.target, ast.Name) and elements and all(
                    isinstance(element, ast.Constant) and isinstance(element.value, str) for element in elements)):
                return node
            made.append(node.lineno)
            return [Put(node.target.id, element.value).visit(copy.deepcopy(statement))
                    for element in elements for statement in node.body]

    tree = Unroll().visit(ast.parse(text))
    return ast.unparse(ast.fix_missing_locations(tree)) if made else None


def _through_the_workflow(text: str, package: Optional[list[str]]) -> tuple[list[tuple[object, str]], set[str]]:
    """``(taken, replaced)``: the moved names a text takes through the workflow module, as ``(line, name)``, and the
    moved names it only replaces there. A reading and a replacement of one name on one line are both counted. A
    name that only a loop over names reaches is read from the loop written out, and has ``'a loop'`` for its line."""
    def read(source: str) -> tuple[list[tuple[int, str]], set[str]]:
        replacements = _replacements(source)
        taken, replaced = [], set()
        for line, module, name in _taken(source, package):
            if module != WORKFLOW or name not in MOVED:
                continue
            if replacements[(line, name)] > 0:
                replacements[(line, name)] -= 1
                replaced.add(name)
            else:
                taken.append((line, name))
        return taken, replaced

    taken, replaced = read(text)
    unrolled = _unrolled(text)
    if unrolled is not None:
        more, more_replaced = read(unrolled)
        seen = {name for _, name in taken}
        taken += [('a loop', name) for name in sorted({name for _, name in more} - seen)]
        replaced |= more_replaced
    return taken, replaced


def test_no_file_takes_a_moved_name_through_the_workflow_module():
    assert MOVED == (_defined(BANK_MODULE) | _defined(FIELDS_MODULE))
    own = f'src/{WORKFLOW.replace(".", "/")}.py'
    found, replaced, read, takers = [], {}, 0, {BANK_MODULE: set(), FIELDS_MODULE: set()}
    for directory in ('src', 'scripts', 'tests', 'packaging', 'examples'):
        for path in sorted((ROOT / directory).rglob('*.py')):
            if path == Path(__file__).resolve():  # the forms are spelled below, to be seen
                continue
            relative = path.relative_to(ROOT).as_posix()
            package = list(path.relative_to(SRC).parts[:-1]) if directory == 'src' else None
            read += 1
            text = path.read_text(encoding='utf-8')
            for _, module, name in _taken(text, package):
                if module in takers and name in _defined(module):
                    takers[module].add(relative)
            if relative == own:
                continue  # the workflow module's own use of what it imported
            taken, only_replaced = _through_the_workflow(text, package)
            found += [f'{relative}:{line}: {name} through {WORKFLOW}' for line, name in taken]
            if only_replaced:
                replaced[relative] = only_replaced
    assert found == [], f'a moved name is taken from {BANK_MODULE} or {FIELDS_MODULE}'
    # A replacement names the module whose function reads the name: the workflow module for what ``evaluate`` calls,
    # and only for that. An exception that is gone is taken off the list.
    assert replaced == REPLACED_WHERE_READ
    assert all(names <= USED[BANK_MODULE] | USED[FIELDS_MODULE] for names in replaced.values())
    assert all(file.startswith('tests/') for file in replaced)
    assert read > 300
    # The files that take the bank and the fields where they are: the workflow module, the reception forward
    # provider (which looked up into the workflow module until the split), the editor and the data prior, the two
    # builders, and the tests of the moved functions.
    package, workers = 'src/eeglayoutlab', 'src/eeglayoutlab/workers'
    assert {own, f'{package}/forward/reception_forward_provider.py', f'{package}/workflows/electrode_editor.py',
            f'{package}/workflows/data_prior.py', f'{workers}/build_head_package.py',
            f'{workers}/build_scalp_node_table.py', 'scripts/build_ernie_mni_mapping.py',
            'tests/test_design_evaluation.py'} <= takers[BANK_MODULE]
    assert {own, f'{package}/forward/reception_forward_provider.py', f'{package}/workflows/data_prior.py',
            f'{workers}/build_head_package.py', f'{workers}/build_scalp_node_table.py',
            'tests/test_conductivity_scenarios.py', 'tests/test_min_spacing.py'} <= takers[FIELDS_MODULE]


FORMS = '''
import importlib
import eeglayoutlab.workflows.design_evaluation
from eeglayoutlab.workflows import design_evaluation as de
from eeglayoutlab.forward import bank, layout_fields as fields
from eeglayoutlab.workflows.design_evaluation import load_bank, evaluate as run
from . import design_evaluation
from .design_evaluation import ernie_scalp
from ..forward.bank import candidate_rows
a = de
b = importlib.import_module('eeglayoutlab.workflows.design_evaluation')
eeglayoutlab.workflows.design_evaluation.table_field(1)
de.candidate_projector, de.head_space, de.REQUIRED_FIELDS
design_evaluation.CANDIDATE_FIELDS, design_evaluation.validate_request
a.native_field
b.publish_bank_mmap
bank.load_bank, fields.checked_native_model
getattr(de, 'frozen_sources')
patch.object(de, 'scenario_tables', None)
monkeypatch.setattr(de, 'scenario_fields', de.scenario_fields)
monkeypatch.setattr('eeglayoutlab.workflows.design_evaluation.ernie_projection', None)
setattr(de, 'head_space', None)
patch.object(fields, 'ernie_scalp', None)
for name in ('native_field', 'head_space', 'evaluate'):
    monkeypatch.setattr(de, name, None)
for name in ['_mapped_rows']:
    print(getattr(de, name))
"""Prose that names eeglayoutlab.workflows.design_evaluation.source_exceptions, and
eeglayoutlab.forward.bank.bank_mmap_directory where it is."""


def later():
    from eeglayoutlab.workflows import design_evaluation as c
    return c.DEFAULT_SPACING_MM
'''


def test_the_reading_sees_each_form_and_tells_a_replacement_from_a_reading():
    package = ['eeglayoutlab', 'workflows']
    taken = _taken(FORMS, package)
    through = {name for _, origin, name in taken if origin == WORKFLOW}
    assert through & MOVED == {
        'load_bank', 'ernie_scalp', 'table_field', 'candidate_projector', 'CANDIDATE_FIELDS', 'native_field',
        'publish_bank_mmap', 'frozen_sources', 'scenario_tables', 'scenario_fields', 'ernie_projection',
        'source_exceptions', 'DEFAULT_SPACING_MM'}
    # What stays is read as taken too, and is no moved name; a name taken from a forward module is that module's.
    assert through - MOVED == {'evaluate', 'head_space', 'REQUIRED_FIELDS', 'validate_request'} <= STAYS
    assert {name for _, origin, name in taken if origin == BANK_MODULE} == {'candidate_rows', 'load_bank',
                                                                           'bank_mmap_directory'}
    assert {name for _, origin, name in taken if origin == FIELDS_MODULE} == {'checked_native_model', 'ernie_scalp'}
    # A replacement in the workflow module is told from a reading: three names are only replaced; the one whose new
    # value is read through the module on the same line is a reading too.
    read, replaced = _through_the_workflow(FORMS, package)
    assert replaced == {'scenario_tables', 'scenario_fields', 'ernie_projection', 'native_field'}
    assert {name for _, name in read} == (through & MOVED - {'scenario_tables', 'ernie_projection'}) | {'_mapped_rows'}
    assert len([name for _, name in read if name == 'scenario_fields']) == 1
    # A loop over names is read written out: a replacement of each name, and a reading of each name.
    assert [entry for entry in read if entry[0] == 'a loop'] == [('a loop', '_mapped_rows')]
    assert _unrolled('for name in names:\n    setattr(de, name, None)\n') is None
    assert _unrolled("for name in ('a', 'b'):\n    setattr(de, name, name)\n") == (
        "setattr(de, 'a', 'a')\nsetattr(de, 'b', 'b')")
    # A name that stays is no finding however it is replaced, and ``getattr`` is a reading.
    assert 'head_space' not in replaced and 'frozen_sources' in {name for _, name in read}
    # A relative import is read against the package of the file; where that is not known it names no module.
    assert not [name for _, origin, name in _taken('from .design_evaluation import load_bank\n') if origin == WORKFLOW]
    relative = 'from ..forward.layout_fields import table_field\n'
    assert [(origin, name) for _, origin, name in _taken(relative, package)] == [(FIELDS_MODULE, 'table_field')]
