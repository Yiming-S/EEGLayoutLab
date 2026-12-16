"""The public module of plugins, ``eeglayoutlab.plugins`` (plan 0006, slice 1).

- ``__all__`` names what the module defines and nothing else, and ``import *`` gives exactly that.
- The protocols of the three groups declare what design 0006, section 2 gives each, as read-only properties that
  plain class attributes match. (That a type checker accepts a plugin written so is checked with mypy by hand: mypy
  is no dependency of the project.)
- The values are frozen and hold C-contiguous float64 (int64) copies that cannot be written or made writable again:
  nothing a plugin does to them reaches what they were made from, and nothing done to that reaches them. A copy, a
  deep copy and a pickle of a value hold the same, as read-only. A member of the wrong type is refused with
  ``TypeError``, one of the wrong shape or value with ``ValueError``.
- The range grammar, private, gives the answers of ``eeglayoutlab.data.manifest.accepts`` on one table of cases.
- Importing the module and its kit loads numpy and the standard library, and nothing of the host. (The direction
  of its imports is tests/cli/test_package_layers.py, that importing it changes no process setting
  tests/test_science_import.py.)
"""
from __future__ import annotations

import ast
import copy
import dataclasses
import inspect
import json
import os
from pathlib import Path
import pickle
import subprocess
import sys
import types
import typing

import numpy as np
import pytest

import eeglayoutlab
from eeglayoutlab import plugins
from eeglayoutlab.data import manifest
from eeglayoutlab.plugins import testing

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / 'src/eeglayoutlab/plugins/__init__.py'
KIT = ROOT / 'src/eeglayoutlab/plugins/testing.py'

PUBLIC = ['API_VERSION',
          'NoiseModel', 'LayoutMetric', 'CoordinateFormat', 'CoordinateReader', 'CoordinateWriter',
          'NoiseScene', 'EvaluatedLayout', 'HeadPoints', 'TextFile',
          'PluginError', 'PluginOptionError']
PROTOCOLS = ('NoiseModel', 'LayoutMetric', 'CoordinateFormat', 'CoordinateReader', 'CoordinateWriter')
VALUES = ('NoiseScene', 'EvaluatedLayout', 'HeadPoints', 'TextFile')
DECLARED = {'api', 'label', 'description', 'option_schema', 'capabilities'}


def _defined(path: Path) -> set[str]:
    """The public names that the top level of the module at ``path`` defines: classes, functions and assignments."""
    names = set()
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names.update(target.id for target in targets if isinstance(target, ast.Name))
    return {name for name in names if not name.startswith('_')}


def test_the_module_lists_what_it_defines_and_nothing_else():
    assert plugins.__all__ == PUBLIC and len(set(PUBLIC)) == len(PUBLIC)
    assert _defined(MODULE) == set(PUBLIC)
    for name in PUBLIC:
        value = getattr(plugins, name)
        if inspect.isclass(value) or inspect.isfunction(value):
            assert value.__module__ == 'eeglayoutlab.plugins', name
    namespace: dict = {}
    exec('from eeglayoutlab.plugins import *', namespace)
    assert set(namespace) - {'__builtins__'} == set(PUBLIC)
    # A version line of its own: not the HTTP interface's.
    assert plugins.API_VERSION == '1.0.0' and eeglayoutlab.API_VERSION == '1'  # 1.0.0 from EEGLayoutLab 1.0
    # The range grammar is private: the kit uses it, and the host's declaration check will.
    assert not hasattr(plugins, 'accepts') and plugins._accepts('>=1.0.0,<2.0.0', plugins.API_VERSION)
    # The kit lists what it defines too.
    assert testing.__all__ == ['check_api_range', 'check_declaration', 'check_noise_model', 'check_metric',
                               'check_format', 'check_fresh_processes', 'check_distribution', 'resolver_report',
                               'check_resolution', 'audit', 'Finding', 'FINDING_CODES', 'CHECKS'] \
        and _defined(KIT) == set(testing.__all__)


def _declarations(protocol) -> dict[str, property]:
    """{name: property} for what ``protocol`` and the protocols above it declare."""
    return {name: value for klass in reversed(protocol.__mro__) for name, value in vars(klass).items()
            if isinstance(value, property)}


def _methods(protocol) -> dict[str, list[str]]:
    """{method: its parameters} for the methods of ``protocol`` and the protocols above it."""
    found = {}
    for klass in reversed(protocol.__mro__):
        if klass in (object, typing.Protocol, typing.Generic) or not getattr(klass, '_is_protocol', False):
            continue
        for name, value in vars(klass).items():
            if inspect.isfunction(value) and (name == '__init__' or not name.startswith('_')):
                found[name] = list(inspect.signature(value).parameters)
    return found


def test_each_group_has_a_protocol_with_its_declarations_and_calls():
    for name in PROTOCOLS:
        protocol = getattr(plugins, name)
        assert typing.Protocol in protocol.__mro__ and protocol._is_protocol, name
    # Construction is part of each protocol: once per job, with the options.
    construction = {'__init__': ['self', 'options']}
    assert set(_declarations(plugins.NoiseModel)) == DECLARED | {'calibration'}
    assert _methods(plugins.NoiseModel) == {**construction, 'covariance': ['self', 'scene'], 'describe': ['self']}
    # A metric describes itself too: every entry of ``provenance.extensions`` has a bounded ``describe()``.
    assert set(_declarations(plugins.LayoutMetric)) == DECLARED | {'outputs'}
    assert _methods(plugins.LayoutMetric) == {**construction, 'compute': ['self', 'layout'], 'describe': ['self']}
    # A format reads, writes or both: the two halves are protocols of their own over the group's declarations.
    assert set(_declarations(plugins.CoordinateFormat)) == DECLARED | {'suffixes'}
    assert _methods(plugins.CoordinateFormat) == construction
    assert _methods(plugins.CoordinateReader) == {**construction, 'read': ['self', 'files']}
    assert _methods(plugins.CoordinateWriter) == {**construction, 'write': ['self', 'design']}
    for name in ('CoordinateReader', 'CoordinateWriter'):
        assert plugins.CoordinateFormat in getattr(plugins, name).__mro__
        assert set(_declarations(getattr(plugins, name))) == DECLARED | {'suffixes'}
    # Read-only properties, so that a plain class attribute matches one (a dict where a mapping is declared, a str for
    # ``calibration``), and no attribute of an instance: ``options`` is left to the instance, to keep its options in.
    for name in PROTOCOLS:
        protocol = getattr(plugins, name)
        assert all(declared.fset is None and declared.fdel is None for declared in _declarations(protocol).values())
        assert 'options' not in _declarations(protocol) and typing.get_type_hints(protocol) == {}, name
    assert typing.get_type_hints(plugins.NoiseModel.calibration.fget) == {'return': str}
    assert typing.get_type_hints(plugins.NoiseModel.option_schema.fget) == {'return': typing.Mapping[str, typing.Any]}


def test_the_errors():
    assert issubclass(plugins.PluginError, Exception)
    assert issubclass(plugins.PluginOptionError, plugins.PluginError)
    assert issubclass(plugins.PluginOptionError, ValueError)  # a refusal of values, as Python's own
    assert not issubclass(plugins.PluginError, ValueError)


# --- The values ------------------------------------------------------------------------------------------------------

RNG = np.random.default_rng(20261214)
D, G = 12, 5
REFERENCE_XYZ = RNG.normal(scale=80.0, size=(64, 3))
# The evaluation's fields hold the dictionary columns and then the generation columns; it passes the dictionary's
# as a column slice, which is not C-contiguous.
REFERENCE_FIELDS = RNG.normal(scale=1e-6, size=(64, D + G))
SOURCE_XYZ = RNG.normal(scale=60.0, size=(D, 3))
GENERATION_XYZ = RNG.normal(scale=60.0, size=(G, 3))
HEAD_XYZ = [[-3.0, 9.0, 1.0], [3.0, 9.0, 1.0], [0.0, 0.0, 10.0]]
LANDMARKS = {'NAS': [0, 10, 0], 'LPA': [-8, 0, 0], 'RPA': [8.0, 0.0, 0.0]}


def _scene(**changes):
    members = dict(xyz_mm=REFERENCE_XYZ[:8].tolist(), field=REFERENCE_FIELDS[:8, :D],
                   source_weights=np.arange(1, D + 1), variance_v2=2.5e-13, source_moment_am=1e-8, is_reference=False,
                   reference_xyz_mm=REFERENCE_XYZ, reference_field=REFERENCE_FIELDS[:, :D])
    return plugins.NoiseScene(**{**members, **changes})


def _scores(**changes):
    return {'field_relative': 0.9, 'field_absolute': 0.45, 'reference_field_absolute': 0.5, 'sensitivity_tail': 0.7,
            'localization_relative': 0.8, 'median_mm': 6.0, 'p90_mm': 15.0, 'reference_median_mm': 5.0,
            'reference_p90_mm': 12.0, **changes}


def _layout(**changes):
    members = dict(xyz_mm=REFERENCE_XYZ[:8], regions=[0, 0, 0, 0, 1, 1, 1, 1], field=REFERENCE_FIELDS[:8, :D],
                   generation_field=REFERENCE_FIELDS[:8, D:], reference_xyz_mm=REFERENCE_XYZ,
                   reference_field=REFERENCE_FIELDS[:, :D], reference_generation_field=REFERENCE_FIELDS[:, D:],
                   source_xyz_mm=SOURCE_XYZ, generation_xyz_mm=GENERATION_XYZ,
                   source_weights=np.full(D, 1 / D), generation_weights=np.full(G, 1 / G), scores=_scores(),
                   noise_model='iid_equal_variance', seed=7)
    return plugins.EvaluatedLayout(**{**members, **changes})


def _head(**changes):
    members = dict(names=['Fp1', 'Fp2', 'Cz'], xyz=HEAD_XYZ, unit='cm', frame='head', landmarks=LANDMARKS)
    return plugins.HeadPoints(**{**members, **changes})


def _check_frozen_copy(value: np.ndarray, given, dtype=np.float64):
    """``value`` is a read-only C-contiguous copy of ``given`` in ``dtype``, and cannot be made writable."""
    assert value.dtype == dtype and value.flags.c_contiguous and not value.flags.writeable
    assert np.array_equal(value, np.asarray(given))
    if isinstance(given, np.ndarray):
        assert not np.shares_memory(value, given)
    with pytest.raises(ValueError):
        value.setflags(write=True)
    with pytest.raises(ValueError):
        value[(0,) * value.ndim] = 1
    assert np.array(value).flags.writeable  # a copy of its own is the plugin's to change


def _arrays(value) -> dict[str, np.ndarray]:
    """Every array that ``value`` holds, by its member's name; one in a mapping as ``member.key``."""
    found = {}
    for member in dataclasses.fields(value):
        held = getattr(value, member.name)
        if isinstance(held, np.ndarray):
            found[member.name] = held
        elif isinstance(held, typing.Mapping):
            found.update({f'{member.name}.{key}': item for key, item in held.items() if isinstance(item, np.ndarray)})
    return found


def test_a_noise_scene_holds_read_only_float64_copies():
    given = {'xyz_mm': REFERENCE_XYZ[:8].tolist(), 'field': REFERENCE_FIELDS[:8, :D],
             'source_weights': np.arange(1, D + 1), 'reference_xyz_mm': REFERENCE_XYZ,
             'reference_field': REFERENCE_FIELDS[:, :D]}
    assert not given['field'].flags.c_contiguous  # as the evaluation passes a dictionary field
    scene = _scene(**given)
    assert set(_arrays(scene)) == set(given)  # every array it holds
    for name, value in given.items():
        _check_frozen_copy(getattr(scene, name), value)
    # The weights are passed as given (integers here, area weights in the evaluation): not normalized.
    assert scene.source_weights.tolist() == list(range(1, D + 1))
    assert _scene(source_weights=[2 ** 70] * D).source_weights.tolist() == [2.0 ** 70] * D  # an int beyond int64
    assert type(scene.variance_v2) is float and type(scene.source_moment_am) is float and scene.is_reference is False
    assert scene.variance_v2 == 2.5e-13 and scene.source_moment_am == 1e-8
    # What it was made from can change afterwards; the scene does not.
    source = REFERENCE_FIELDS.copy()
    held = _scene(field=source[:8, :D], reference_field=source[:, :D])
    source[:] = 0
    assert np.array_equal(held.field, REFERENCE_FIELDS[:8, :D])
    assert np.array_equal(held.reference_field, REFERENCE_FIELDS[:, :D])
    with pytest.raises(dataclasses.FrozenInstanceError):
        scene.field = source
    with pytest.raises(dataclasses.FrozenInstanceError):
        del scene.is_reference
    # The reference's own call: its coordinates and field are the reference's.
    reference = _scene(xyz_mm=REFERENCE_XYZ, field=REFERENCE_FIELDS[:, :D], is_reference=True)
    assert np.array_equal(reference.field, reference.reference_field) and reference.xyz_mm.shape == (64, 3)
    for count in (8, 37, 64):
        assert _scene(xyz_mm=REFERENCE_XYZ[:count], field=REFERENCE_FIELDS[:count, :D]).field.shape == (count, D)
    # Members are named: no member is taken by its position.
    with pytest.raises(TypeError):
        plugins.NoiseScene(REFERENCE_XYZ[:8], REFERENCE_FIELDS[:8, :D], np.ones(D), 1.0, 1e-8, False, REFERENCE_XYZ,
                           REFERENCE_FIELDS[:, :D])


@pytest.mark.parametrize('changes, error', [
    ({'xyz_mm': REFERENCE_XYZ[:7], 'field': REFERENCE_FIELDS[:7, :D]}, ValueError),      # fewer than 8 electrodes
    ({'xyz_mm': np.vstack([REFERENCE_XYZ, REFERENCE_XYZ[:1]]),
      'field': np.vstack([REFERENCE_FIELDS[:, :D], REFERENCE_FIELDS[:1, :D]])}, ValueError),  # 65
    ({'xyz_mm': REFERENCE_XYZ[:8, :2]}, ValueError),
    ({'xyz_mm': REFERENCE_XYZ[:8].ravel()}, ValueError),
    ({'field': REFERENCE_FIELDS[:9, :D]}, ValueError),                                    # a row for each electrode
    ({'field': REFERENCE_FIELDS[:8, :D - 1]}, ValueError),                               # D of the weights
    ({'reference_xyz_mm': REFERENCE_XYZ[:63]}, ValueError),
    ({'reference_field': REFERENCE_FIELDS[:, :D - 1]}, ValueError),
    ({'field': np.where(np.eye(8, D, dtype=bool), np.nan, REFERENCE_FIELDS[:8, :D])}, ValueError),
    ({'reference_xyz_mm': np.where(np.eye(64, 3, dtype=bool), np.inf, REFERENCE_XYZ)}, ValueError),
    ({'source_weights': np.r_[-1.0, np.ones(D - 1)]}, ValueError),
    ({'source_weights': np.zeros(D)}, ValueError),
    ({'source_weights': np.ones(D + 1)}, ValueError),
    ({'source_weights': np.ones(D, dtype=bool)}, TypeError),
    ({'source_weights': np.ones(D, dtype=np.complex128)}, TypeError),
    ({'source_weights': [1.0] * (D - 1) + [None]}, TypeError),
    ({'source_weights': None}, TypeError),
    ({'source_weights': [10 ** 400] * D}, ValueError),                                   # beyond a double
    ({'xyz_mm': [['a', 'b', 'c']] * 8}, TypeError),
    ({'xyz_mm': [[0.0, 0.0, 0.0]] * 7 + [[0.0, 0.0]]}, ValueError),                     # not rectangular
    ({'variance_v2': 0.0}, ValueError), ({'variance_v2': -1e-12}, ValueError),
    ({'variance_v2': float('nan')}, ValueError), ({'variance_v2': 10 ** 400}, ValueError),
    ({'variance_v2': True}, TypeError), ({'variance_v2': '1e-12'}, TypeError), ({'variance_v2': None}, TypeError),
    ({'source_moment_am': 0}, ValueError), ({'source_moment_am': float('inf')}, ValueError),
    ({'source_moment_am': -10 ** 400}, ValueError),
    ({'is_reference': 1}, TypeError), ({'is_reference': np.True_}, TypeError),
    ({'is_reference': True}, ValueError),                                                # a candidate's arrays
    ({'is_reference': True, 'xyz_mm': REFERENCE_XYZ, 'field': -REFERENCE_FIELDS[:, :D]}, ValueError),
])
def test_a_noise_scene_refuses_what_the_evaluation_never_passes(changes, error):
    with pytest.raises(error):
        _scene(**changes)


def test_an_evaluated_layout_holds_read_only_copies_and_its_scores():
    given = {'xyz_mm': REFERENCE_XYZ[:8], 'regions': np.array([0, 0, 0, 0, 1, 1, 1, 1], dtype=np.int32),
             'field': REFERENCE_FIELDS[:8, :D], 'generation_field': REFERENCE_FIELDS[:8, D:],
             'reference_xyz_mm': REFERENCE_XYZ, 'reference_field': REFERENCE_FIELDS[:, :D],
             'reference_generation_field': REFERENCE_FIELDS[:, D:], 'source_xyz_mm': SOURCE_XYZ,
             'generation_xyz_mm': GENERATION_XYZ, 'source_weights': np.full(D, 1 / D),
             'generation_weights': np.full(G, 1 / G)}
    layout = _layout(**given)
    assert set(_arrays(layout)) == set(given)  # every array it holds
    for name, value in given.items():
        _check_frozen_copy(getattr(layout, name), value, np.int64 if name == 'regions' else np.float64)
    assert layout.field.shape == (8, D) and layout.generation_field.shape == (8, G)
    assert layout.source_xyz_mm.shape == (D, 3) and layout.generation_xyz_mm.shape == (G, 3)
    # The scores in the order of a result's ``nominal``, read-only; two of them may be missing, as a reader allows.
    assert list(layout.scores) == list(plugins.EvaluatedLayout.SCORES) and layout.scores == _scores()
    with pytest.raises(TypeError):
        layout.scores['median_mm'] = 1.0
    missing = _layout(scores=_scores(sensitivity_tail=None, localization_relative=None)).scores
    assert missing['sensitivity_tail'] is None and missing['localization_relative'] is None
    assert type(_layout(scores=_scores(median_mm=6)).scores['median_mm']) is float
    # The noise is the record's description: the iid text, or a mapping, made immutable all the way down.
    assert layout.noise_model == 'iid_equal_variance'
    described = _layout(noise_model={'kind': 'spatial_gaussian_correlation', 'rho': 0.5, 'length_mm': 20,
                                     'applies_to': ['field', 'localization', 'search'], 'extra': {'a': [1, None]}})
    noise = described.noise_model
    assert noise['applies_to'] == ('field', 'localization', 'search') and noise['extra']['a'] == (1, None)
    with pytest.raises(TypeError):
        noise['rho'] = 0.4
    with pytest.raises(TypeError):
        noise['extra']['b'] = 1
    assert _layout(seed=np.int64(12)).seed == 12 and type(_layout(seed=np.int64(12)).seed) is int
    with pytest.raises(dataclasses.FrozenInstanceError):
        layout.seed = 8


@pytest.mark.parametrize('changes, error', [
    ({'regions': [0, 0, 0, 0, 1, 1, 1]}, ValueError),
    ({'regions': [0, 0, 0, 0, 1, 1, 1, -1]}, ValueError),
    ({'regions': [0.0] * 8}, TypeError),
    ({'regions': np.full(8, 2 ** 63, dtype=np.uint64)}, ValueError), ({'regions': [2 ** 64] * 8}, ValueError),
    ({'regions': [True] * 8}, TypeError), ({'regions': None}, TypeError),
    ({'source_xyz_mm': [[10 ** 400, 0, 0]] * D}, ValueError),
    ({'generation_field': REFERENCE_FIELDS[:8, D:-1]}, ValueError),
    ({'reference_generation_field': REFERENCE_FIELDS[:63, D:]}, ValueError),
    ({'source_xyz_mm': np.zeros((D + 1, 3))}, ValueError),
    ({'generation_xyz_mm': np.zeros((G, 2))}, ValueError),
    ({'generation_weights': np.zeros(G)}, ValueError),
    ({'scores': {**_scores(), 'other': 1.0}}, ValueError),
    ({'scores': {key: value for key, value in _scores().items() if key != 'p90_mm'}}, ValueError),
    ({'scores': None}, TypeError), ({'scores': list(_scores().items())}, TypeError),
    ({'scores': _scores(median_mm=None)}, TypeError),
    ({'scores': _scores(field_relative=float('nan'))}, ValueError),
    ({'scores': _scores(median_mm=10 ** 400)}, ValueError),
    ({'scores': _scores(p90_mm=True)}, TypeError),
    ({'noise_model': None}, TypeError),
    ({'noise_model': {'kind': 'x', 'value': float('inf')}}, ValueError),
    ({'noise_model': {'kind': 'x', 'value': np.int64(1)}}, TypeError),
    ({'noise_model': {1: 'x'}}, TypeError),
    ({'seed': -1}, ValueError), ({'seed': True}, TypeError), ({'seed': np.True_}, TypeError),
    ({'seed': 1.0}, TypeError), ({'seed': '7'}, TypeError), ({'seed': None}, TypeError),
])
def test_an_evaluated_layout_refuses_what_the_evaluation_never_passes(changes, error):
    with pytest.raises(error):
        _layout(**changes)


def test_head_points_in_a_head_frame_or_in_ernies():
    points = _head()
    assert points.names == ('Fp1', 'Fp2', 'Cz') and points.unit == 'cm' and points.frame == 'head'
    _check_frozen_copy(points.xyz, HEAD_XYZ)
    assert list(points.landmarks) == ['NAS', 'LPA', 'RPA'] and points.regions is None
    _check_frozen_copy(points.landmarks['NAS'], [0.0, 10.0, 0.0])
    with pytest.raises(TypeError):
        points.landmarks['NAS'] = np.zeros(3)
    # Every array it holds, given as arrays: copies of their own.
    given = {'xyz': np.array(HEAD_XYZ), 'regions': np.array([1, 1, 0], dtype=np.int32),
             **{f'landmarks.{mark}': np.array(LANDMARKS[mark], dtype=np.float32) for mark in LANDMARKS}}
    held = _head(xyz=given['xyz'], regions=given['regions'],
                 landmarks={mark: given[f'landmarks.{mark}'] for mark in LANDMARKS})
    assert set(_arrays(held)) == set(given)
    for name, value in given.items():
        _check_frozen_copy(_arrays(held)[name], value, np.int64 if name == 'regions' else np.float64)
    ernie = _head(frame='ernie_native', unit='mm', landmarks=None)
    assert ernie.landmarks is None and ernie.xyz.shape == (3, 3)
    assert plugins.HeadPoints.UNITS == ('mm', 'cm', 'm') and plugins.HeadPoints.FRAMES == ('ernie_native', 'head')
    with pytest.raises(dataclasses.FrozenInstanceError):
        points.unit = 'mm'
    # Members are named, as in the other values; arrays may be any array-like.
    with pytest.raises(TypeError):
        plugins.HeadPoints(['Fp1'], [[0.0, 0.0, 1.0]], 'mm', 'ernie_native')


@pytest.mark.parametrize('changes, error', [
    ({'names': 'Fp1'}, TypeError), ({'names': ['Fp1', 2, 'Cz']}, TypeError), ({'names': None}, TypeError),
    ({'names': ['Fp1', '', 'Cz']}, ValueError),
    ({'names': ['Fp1', 'Fp2']}, ValueError), ({'names': [], 'xyz': np.zeros((0, 3))}, ValueError),
    ({'xyz': [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]]}, ValueError), ({'xyz': [[np.nan, 0, 0]] * 3}, ValueError),
    ({'xyz': [[10 ** 400, 0, 0]] * 3}, ValueError), ({'xyz': [[0, 0, 0], [0, 0, 0], [0, 0]]}, ValueError),
    ({'xyz': 'Fp1 0 0 0'}, TypeError), ({'xyz': [['0', '0', '0']] * 3}, TypeError),
    ({'unit': 'in'}, ValueError), ({'unit': None}, TypeError), ({'frame': 'mni'}, ValueError),
    ({'frame': None}, TypeError),
    ({'landmarks': None}, TypeError), ({'landmarks': [[0, 1, 0], [1, 0, 0], [-1, 0, 0]]}, TypeError),
    ({'landmarks': {'NAS': [0, 1, 0], 'LPA': [1, 0, 0]}}, ValueError),
    ({'landmarks': {'NAS': [0, 1, 0], 'LPA': [1, 0, 0], 'RPA': [-1, 0, 0], 'IN': [0, -1, 0]}}, ValueError),
    ({'landmarks': {'NAS': [0, 1], 'LPA': [1, 0, 0], 'RPA': [-1, 0, 0]}}, ValueError),
    ({'landmarks': {**LANDMARKS, 'NAS': [0, 10 ** 400, 0]}}, ValueError),
    ({'landmarks': {**LANDMARKS, 'NAS': None}}, TypeError),
    ({'frame': 'ernie_native'}, ValueError),                                              # landmarks in Ernie's frame
    ({'regions': [0, 1]}, ValueError), ({'regions': [0, -1, 1]}, ValueError), ({'regions': [0.5, 1, 1]}, TypeError),
])
def test_head_points_refuse_what_the_host_cannot_place(changes, error):
    with pytest.raises(error):
        _head(**changes)


def test_a_text_file_is_a_name_and_a_text():
    file = plugins.TextFile('cap.bvef', '<?xml version="1.0"?>\r\n')
    assert (file.name, file.text) == ('cap.bvef', '<?xml version="1.0"?>\r\n')
    assert plugins.TextFile(name='a', text='').text == ''
    assert file == plugins.TextFile('cap.bvef', '<?xml version="1.0"?>\r\n') and len({file, file}) == 1
    with pytest.raises(dataclasses.FrozenInstanceError):
        file.text = ''
    for name, text in ((b'cap.bvef', ''), ('cap.bvef', b''), (None, '')):
        with pytest.raises(TypeError):
            plugins.TextFile(name, text)


def test_every_value_is_a_frozen_dataclass():
    for name in VALUES:
        value = getattr(plugins, name)
        assert dataclasses.is_dataclass(value) and value.__dataclass_params__.frozen, name
        assert not value.__dataclass_params__.eq or name == 'TextFile', name  # arrays have no one truth value
        # Members by name, but for a text file's two.
        parameters = inspect.signature(value).parameters.values()
        assert all(parameter.kind is inspect.Parameter.KEYWORD_ONLY for parameter in parameters) == (name != 'TextFile')
        assert [parameter.name for parameter in parameters] == [member.name for member in dataclasses.fields(value)]


@pytest.mark.parametrize('make, member', [
    (lambda: _scene(variance_v2=10 ** 400), 'variance_v2'),
    (lambda: _scene(source_moment_am=10 ** 400), 'source_moment_am'),
    (lambda: _scene(source_weights=[10 ** 400] * D), 'source_weights'),
    (lambda: _layout(scores=_scores(median_mm=10 ** 400)), 'median_mm'),
    (lambda: _layout(regions=[2 ** 64] * 8), 'regions'),
    (lambda: _head(xyz=[[10 ** 400, 0, 0]] * 3), 'xyz'),
    (lambda: _head(landmarks={**LANDMARKS, 'RPA': [10 ** 400, 0, 0]}), 'RPA'),
])
def test_a_number_beyond_a_double_is_refused_by_its_member(make, member):
    # Not Python's OverflowError: the value refuses it as it refuses an infinity, naming the member.
    with pytest.raises(ValueError, match=member) as refused:
        make()
    assert not isinstance(refused.value, OverflowError)


def _values() -> dict[str, typing.Any]:
    """One value of each kind, each frame and each form of the members that a copy rebuilds."""
    return {
        'scene': _scene(),
        "the reference's scene": _scene(xyz_mm=REFERENCE_XYZ, field=REFERENCE_FIELDS[:, :D], is_reference=True),
        'layout': _layout(scores=_scores(sensitivity_tail=None),
                          noise_model={'kind': 'spatial_gaussian_correlation', 'rho': 0.5, 'length_mm': 20,
                                       'applies_to': ['field', 'localization'], 'extra': {'a': [1, None, {'b': 2}]}}),
        'head points in a head frame': _head(regions=[1, 1, 0]),
        "head points in Ernie's frame": _head(frame='ernie_native', unit='mm', landmarks=None),
        'text file': plugins.TextFile('cap.bvef', 'Fp1\t0\t0\r\n'),
    }


def _same(copied, original, name: str) -> None:
    """``copied`` holds what ``original`` holds, of the same types, as read-only, and shares no array with it."""
    if dataclasses.is_dataclass(original):
        assert type(copied) is type(original) and copied is not original, name
        for member in dataclasses.fields(original):
            _same(getattr(copied, member.name), getattr(original, member.name), f'{name}.{member.name}')
    elif isinstance(original, np.ndarray):
        assert type(copied) is np.ndarray and copied.dtype == original.dtype and copied.flags.c_contiguous, name
        assert np.array_equal(copied, original) and not np.shares_memory(copied, original), name
        assert not copied.flags.writeable, name
        with pytest.raises(ValueError):
            copied.setflags(write=True)
    elif isinstance(original, types.MappingProxyType):
        assert type(copied) is types.MappingProxyType and list(copied) == list(original), name
        for key in original:
            _same(copied[key], original[key], f'{name}.{key}')
    elif isinstance(original, tuple):
        assert type(copied) is tuple and len(copied) == len(original), name
        for index, item in enumerate(original):
            _same(copied[index], item, f'{name}[{index}]')
    else:
        assert type(copied) is type(original) and copied == original, name


@pytest.mark.parametrize('protocol', range(pickle.HIGHEST_PROTOCOL + 1))
def test_a_pickled_value_is_made_again_as_read_only(protocol):
    for name, value in _values().items():
        _same(pickle.loads(pickle.dumps(value, protocol=protocol)), value, name)


def test_a_copied_value_is_made_again_as_read_only():
    for name, value in _values().items():
        _same(copy.copy(value), value, name)
        _same(copy.deepcopy(value), value, name)
    # Made again through the constructor, and so through its checks.
    rebuild, (kind, members) = _scene().__reduce__()
    assert kind is plugins.NoiseScene and set(members) == {member.name for member in dataclasses.fields(kind)}
    with pytest.raises(ValueError, match='variance_v2'):
        rebuild(kind, {**members, 'variance_v2': -1.0})


# --- The range grammar -----------------------------------------------------------------------------------------------

RANGES = [
    # (requirement, version, the answer of both: True, False or ValueError)
    ('>=0.1.0,<0.2.0', '0.1.0', True), ('>=0.1.0,<0.2.0', '0.1.9', True), ('>=0.1.0,<0.2.0', '0.2.0', False),
    ('>=0.1.0,<0.2.0', '0.0.9', False), ('>=1.0.0,<2.0.0', '0.1.0', False), ('>=1.0.0,<2.0.0', '1.7.3', True),
    ('==0.1.0', '0.1.0', True), ('==0.1.0', '0.1.1', False), ('>0.1.0', '0.1.0', False), ('>0.1.0', '0.1.1', True),
    ('<=0.1.0', '0.1.0', True), ('<0.1.0', '0.1.0', False), ('<0.1.0', '0.0.99', True),
    ('>=0.10.0', '0.9.0', False), ('>=10.0.0', '9.99.99', False),  # numbers, not strings
    (' >= 0.1.0 , < 0.2.0 ', '0.1.5', True), ('>=0.1.0\n', '0.1.0', True), ('>= 0.1.0', '0.1.0', True),
    ('>=0.1.0,>=0.1.0,<9.0.0', '0.1.0', True),
    ('>=0.1.0', '0.1.0\n', True),                         # ``$`` matches before a final newline, there and here
    ('<0.0.1,nonsense', '0.1.0', False),                  # the first clause fails: the rest is not read
    ('>=0.0.1,nonsense', '0.1.0', ValueError),
    ('', '0.1.0', ValueError), (',', '0.1.0', ValueError), ('>=0.1.0,', '0.1.0', ValueError),
    ('0.1.0', '0.1.0', ValueError), ('=>0.1.0', '0.1.0', ValueError), ('~=0.1.0', '0.1.0', ValueError),
    ('!=0.1.0', '0.1.0', ValueError), ('>=0.1.0;<0.2.0', '0.1.0', ValueError), ('>=0.1.0 <0.2.0', '0.1.0', ValueError),
    ('>=0.1', '0.1.0', ValueError), ('>=0.1.0.0', '0.1.0', ValueError), ('>=01.0.0', '1.0.0', ValueError),
    ('>=0.1.0-rc1', '0.1.0', ValueError), ('>=0.1.0rc1', '0.1.0', ValueError), ('>=v0.1.0', '0.1.0', ValueError),
    ('>=0.1.0', '0.1', ValueError), ('>=0.1.0', 'v0.1.0', ValueError), ('>=0.1.0', '0.1.0-rc1', ValueError),
    ('>=0.1.0', ' 0.1.0', ValueError), ('>=0.1.0', '00.1.0', ValueError), ('>=0.1.0', '', ValueError),
    ('>=0.1.0', '0.1.0.0', ValueError),
]


def _answer(function, requirement, version):
    try:
        return function(requirement, version)
    except ValueError:  # the manifest's PackageError is one
        return ValueError


def test_the_range_grammar_answers_as_the_data_manifests_does():
    assert len({(requirement, version) for requirement, version, _ in RANGES}) == len(RANGES)
    answers = {True: 0, False: 0, ValueError: 0}
    for requirement, version, expected in RANGES:
        ours = _answer(plugins._accepts, requirement, version)
        theirs = _answer(manifest.accepts, requirement, version)
        assert ours == theirs == expected, (requirement, version, ours, theirs)
        answers[expected] += 1
    assert min(answers.values()) >= 5  # each answer is reached
    # The copy raises Python's own error: it imports nothing of the host, the package error included.
    with pytest.raises(manifest.PackageError):
        manifest.accepts('>=0.1', '0.1.0')
    with pytest.raises(ValueError) as refused:
        plugins._accepts('>=0.1', '0.1.0')
    assert type(refused.value) is ValueError
    for requirement, version in ((None, '0.1.0'), ('>=0.1.0', None), (b'>=0.1.0', '0.1.0'), ('>=0.1.0', (0, 1, 0))):
        with pytest.raises(TypeError):
            plugins._accepts(requirement, version)


# --- The kit ---------------------------------------------------------------------------------------------------------

def test_the_kit_checks_the_declared_range():
    class Accepting:
        api = '>=1.0.0,<2.0.0'

    testing.check_api_range(Accepting)
    testing.check_api_range(Accepting())
    # 0.5's range is refused at 1.0.0, and the failure names the range to declare (plan 0007, Q7).
    for declared, says in ((None, "declares no 'api'.*'>=1.0.0,<2.0.0'"), (1, "declares no 'api'"),
                           ('>=0.1.0,<0.2.0', r"does not accept this interface, 1\.0\.0: declare '>=1\.0\.0,<2\.0\.0'"),
                           ('>=2.0.0', 'does not accept'), ('<1.0.0', 'does not accept'), ('>=0.1', 'outside the grammar'),
                           # ``_accepts`` alone answers False and never reads the second clause; the kit does.
                           ('<0.0.1,nonsense', "outside the grammar: 'nonsense'")):
        class Declaring:
            api = declared

        with pytest.raises(AssertionError, match=says):
            testing.check_api_range(Declaring)
    class Silent:
        pass

    with pytest.raises(AssertionError, match='Silent declares'):
        testing.check_api_range(Silent)


# --- What importing it loads -----------------------------------------------------------------------------------------

LOADED = '''
import json, sys
before = set(sys.modules)
import numpy
numerical = set(sys.modules)
import eeglayoutlab.plugins, eeglayoutlab.plugins.testing
print(json.dumps({'numpy': sorted(numerical - before), 'plugins': sorted(set(sys.modules) - numerical)}))
'''


def test_importing_the_module_and_its_kit_loads_numpy_and_nothing_of_the_host(tmp_path):
    environment = {**os.environ, 'PYTHONPATH': str(ROOT / 'src'), 'PYTHONPYCACHEPREFIX': str(tmp_path / 'pycache')}
    done = subprocess.run([sys.executable, '-c', LOADED], capture_output=True, text=True, timeout=120, cwd=tmp_path,
                          env=environment)
    assert done.returncode == 0, done.stderr[-3000:]
    loaded = json.loads(done.stdout.strip().splitlines()[-1])
    assert 'numpy' in loaded['numpy'] and not any(name.startswith('eeglayoutlab') for name in loaded['numpy'])
    ours = {name for name in loaded['plugins'] if name.split('.')[0] == 'eeglayoutlab'}
    assert ours == {'eeglayoutlab', 'eeglayoutlab.plugins', 'eeglayoutlab.plugins.testing'}
    # numpy's own modules (``numpy.typing``, for the annotations of ``HeadPoints``) and the standard library's.
    others = {name.split('.')[0] for name in loaded['plugins']} - {'eeglayoutlab', 'numpy'}
    assert others <= set(sys.stdlib_module_names), others - set(sys.stdlib_module_names)
