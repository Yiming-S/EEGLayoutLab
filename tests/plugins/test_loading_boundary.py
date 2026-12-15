"""The one loading boundary of plugins (plan 0006, slice 5; ``eeglayoutlab.adapters.extensions.loader``).

- Nothing in the package loads an entry point but ``loader.load``: no other module names ``EntryPoint``, reads entry
  points through ``importlib.metadata``, ``importlib_metadata`` or ``pkg_resources``, and the probe and the runner
  of plugins (``adapters/extensions/running.py``, slice 7: the evaluation's worker and the Python interface) are
  the modules that call ``loader.load``. A plugin is never imported in the process that lists it.
- The loader's reading of a class's declaration is ``options.declaration_document``'s, as JSON values: the checked
  declaration is the same, and so is each refusal, code and place.
- A plugin is imported under a fresh, empty ``sys.pycache_prefix``: a bytecode cache planted beside its source, which
  an import would otherwise run in place of the source, is not read.
"""
from __future__ import annotations

import ast
import math
import os
import py_compile
import sys
import types

import pytest

from eeglayoutlab.adapters.extensions import loader, options
from eeglayoutlab.jobs import extensions
from eeglayoutlab.plugins import CoordinateReader, CoordinateWriter, LayoutMetric, NoiseModel

from .probe_support import MARKERS, ROOT, Scratch, distribution, enable_directly, imports, plugin, python, simple
from .test_declarations import Exponential, Landmarks, Spacing

PACKAGE = ROOT / 'src/eeglayoutlab'
LOADER = 'adapters/extensions/loader.py'
FORBIDDEN = {'EntryPoint', 'EntryPoints', 'entry_points', 'iter_entry_points', 'load_entry_point'}


def _class(base: type, bases: tuple = (), **members) -> type:
    namespace = {key: value for key, value in vars(base).items() if not key.startswith('__') or key == '__init__'}
    namespace.update(members)
    return type(base.__name__, bases, {key: value for key, value in namespace.items() if value is not None})


def test_no_module_but_the_loader_loads_an_entry_point():
    found = {}
    for path in sorted(PACKAGE.rglob('*.py')):
        relative = str(path.relative_to(PACKAGE))
        tree = ast.parse(path.read_text(encoding='utf-8'))
        named = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in ('importlib.metadata', 'importlib_metadata'):
                named |= {alias.name for alias in node.names} & (FORBIDDEN | {'distribution', 'distributions'})
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or '']
                named |= {module for module in modules if module.split('.')[0] in ('pkg_resources',
                                                                                    'importlib_metadata')}
            elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN:
                named.add(ast.unparse(node))
            elif isinstance(node, ast.Call) and ast.unparse(node.func).startswith('importlib.metadata.'):
                named.add(ast.unparse(node.func))
            elif isinstance(node, ast.Call) and ast.unparse(node.func) in ('loader.load', 'load'):
                named.add(ast.unparse(node.func))
            elif isinstance(node, ast.Attribute) and ast.unparse(node) == 'loader.load':
                # The loader handed to a caller that calls it (the runner's guard of the plugin's code, slice 7).
                named.add('loader.load')
        if named:
            found[relative] = named
    assert found.pop(LOADER) == {'importlib.metadata.EntryPoint'}
    # The probe loads through the loader; it and the resolver read entry points as text (``installed``).
    assert found.pop('workers/extension_probe.py') == {'loader.load', 'found.entry_points'}
    assert found.pop('adapters/extensions/resolver.py') == {'plugin.entry_points'}
    # The runner of plugins (slice 7) loads through the loader too (inside the guard of the plugin's code, which calls
    # it), and reads the installed entries as text.
    assert found.pop('adapters/extensions/running.py') == {'loader.load', 'item.entry_points'}
    # Versions and metadata read by a distribution's name, which load nothing.
    assert found == {'server/delivery.py': {'importlib.metadata.version'},
                     'data/store.py': {'importlib.metadata.version'},
                     'forward/reception_forward_provider.py': {'importlib.metadata.distribution'}}


def test_the_service_lists_and_checks_plugins_without_importing_one(tmp_path, monkeypatch):
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    simple(scratch.site(env), 'boundary-metric', 'metrics', 'scratch.boundary')
    monkeypatch.setenv(MARKERS, str(tmp_path))
    enable_directly(python(env), ['boundary-metric'])
    before = set(sys.modules)
    [environment] = extensions.catalog(str(ROOT), [(python(env), extensions.ROLES)])
    extensions.check(str(ROOT), [(python(env), extensions.ROLES)], 'boundary-metric')
    assert [item['status'] for item in environment['entries']] == ['ready']
    assert not [name for name in set(sys.modules) - before if 'boundary' in name]
    seen = imports(tmp_path, 'scratch.boundary')
    assert len(seen) == 2 and os.getpid() not in [pid for pid, _ in seen]  # the listing's load and the check's


@pytest.mark.parametrize('plugin_class,group,name', [
    (Exponential, 'noise_models', 'example.exponential'), (Spacing, 'metrics', 'example.spacing'),
    (Landmarks, 'coordinate_formats', 'example.landmarks'),
    (_class(Exponential, (NoiseModel,)), 'noise_models', 'example.subclass'),
    (_class(Landmarks, (CoordinateReader, CoordinateWriter), write=None), 'coordinate_formats', 'example.half'),
    (_class(Spacing, label=property(lambda self: {'en': 'x'})), 'metrics', 'example.property'),
])
def test_the_loader_reads_a_declaration_as_options_does(plugin_class, group, name):
    document, refusal = loader.declaration_document(plugin_class, group)
    assert refusal is None
    wanted = options.declaration_document(plugin_class, group)
    assert list(document) == list(wanted)
    try:
        checked = options.check_declaration(group, name, wanted)
    except options.DeclarationError as error:
        with pytest.raises(options.DeclarationError) as raised:
            options.check_declaration(group, name, document)
        assert (raised.value.code, raised.value.at) == (error.code, error.at)
    else:
        assert options.check_declaration(group, name, document).text == checked.text


@pytest.mark.parametrize('plugin_class,group', [
    (_class(Exponential, describe=None), 'noise_models'),
    (_class(Spacing, (LayoutMetric,), compute=None), 'metrics'),
    (_class(Exponential, (NoiseModel,), covariance=None), 'noise_models'),
    ('not a class', 'metrics'),
])
def test_the_loader_refuses_what_options_refuses_at_the_same_place(plugin_class, group):
    document, refusal = loader.declaration_document(plugin_class, group)
    assert document is None
    with pytest.raises(options.DeclarationError) as raised:
        options.declaration_document(plugin_class, group)
    assert refusal == (raised.value.code, raised.value.at)


@pytest.mark.parametrize('member,value', [
    ('label', {'en', 'zh-CN'}), ('label', {'en': float('nan')}), ('capabilities', {'electrodes': {1: 2}}),
    ('outputs', {'v': {'label': {'en': 'V'}, 'unit': 'mm', 'direction': 'max', 'scale': 2 ** 80 + 1}}),
    ('description', object()),
])
def test_a_value_json_cannot_hold_is_null_and_refused_where_options_refuses_it(member, value):
    plugin_class = _class(Spacing, **{member: value})
    document, refusal = loader.declaration_document(plugin_class, 'metrics')
    assert refusal is None
    with pytest.raises(options.DeclarationError) as from_loader:
        options.check_declaration('metrics', 'example.value', document)
    assert from_loader.value.at.split('.')[0] == member


def test_json_value_keeps_what_json_holds():
    assert loader.json_value({'a': (1, 2.5, 'x', None, True), 'b': types.MappingProxyType({'c': [False]})}) == {
        'a': [1, 2.5, 'x', None, True], 'b': {'c': [False]}}
    assert [loader.json_value(value) for value in (math.inf, math.nan, 2 ** 53, 2 ** 53 + 1, 10 ** 400, {1: 2},
                                                   {'a'}, b'x')] == [None, None, 2 ** 53, None, None, None, None, None]
    deep: list = []
    for _ in range(loader.DEPTH + 2):
        deep = [deep]
    value, depth = loader.json_value(deep), 0
    while isinstance(value, list):
        value, depth = value[0], depth + 1
    assert value is None and depth == loader.DEPTH + 1
    with pytest.raises(ValueError):
        loader.declaration_document(Spacing, 'colours')
    with pytest.raises(ValueError):
        loader.load('colours', 'a.b', 'json:dumps')


def test_the_loader_mirrors_the_members_and_groups_of_options():
    assert loader.GROUPS == options.GROUPS == extensions.GROUPS
    assert dict(loader.MEMBERS) == {group: tuple(members) for group, members in options.MEMBERS.items()}


def test_a_bytecode_cache_planted_beside_a_plugin_is_not_read(tmp_path, monkeypatch):
    """An unchecked-hash ``.pyc`` in ``__pycache__`` beside the module is what an import runs, whatever the source
    says; under the loader's fresh prefix the source is read."""
    scratch = Scratch(tmp_path)
    env = scratch.environment('env')
    site = scratch.site(env)
    package = 'planted_metric'
    source = plugin('scratch.planted', 'metrics')
    distribution(site, 'planted-metric', files={f'{package}/__init__.py': '', f'{package}/model.py': source},
                 points={'metrics': {'scratch.planted': f'{package}.model:Plugin'}})
    other = tmp_path / 'other.py'
    other.write_text(plugin('planted.bytecode', 'metrics'), encoding='utf-8')
    tag = sys.implementation.cache_tag
    py_compile.compile(str(other), cfile=str(site / package / '__pycache__' / f'model.{tag}.pyc'), doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    monkeypatch.setenv(MARKERS, str(tmp_path))
    # An import that reads the cache beside the source runs the planted code.
    scratch.run(env, f'import {package}.model')
    assert len(imports(tmp_path, 'planted.bytecode')) == 1
    enable_directly(python(env), ['planted-metric'])
    [environment] = extensions.catalog(str(ROOT), [(python(env), extensions.ROLES)])
    assert [item['status'] for item in environment['entries']] == ['ready']
    assert len(imports(tmp_path, 'scratch.planted')) == 1 and len(imports(tmp_path, 'planted.bytecode')) == 1
    # The probe's fresh prefix is gone, and nothing was written beside the source.
    assert sorted(os.listdir(site / package / '__pycache__')) == [f'model.{tag}.pyc']
