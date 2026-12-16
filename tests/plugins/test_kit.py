"""The conformance kit, complete (plan 0006, slice 11; design 0006, section 9; ``eeglayoutlab.plugins.testing``).

Each rule of the kit has a fixture here that breaks it, and only it, and the kit fails that fixture naming the rule;
the well-behaved plugins beside them pass. The rules:

- **declaration**: the range of interface versions, the host's check of the declaration, construction with the
  defaults, the canonical form of every option set the kit uses, and the declaration read the same after the plugin
  ran (``_declaration_fixtures``);
- **values**: the host's checks of what a plugin gives (design 0006, section 2) on the standard64 layout and the
  kit's random layouts within its declared ``electrodes`` (never on none), with the defaults and each option at its
  bounds (``VALUES_NOISE``, ``VALUES_METRIC``), against the scene as the kit gave it;
- **calls**: the same bytes in reversed order, for a repeated scene and from a fresh instance (``CALLS``), and no
  failure there where the call in order succeeded (``CALLS_FAILING``);
- **names**, **round_trip**, **malformed**: a writer's file names, a format's round trips and its refusal of
  malformed input (``FORMAT``), what a reader reads taken as the host takes it (``HOST_READS``);
- **resolver**, **load**, **audit**, **processes**, **hash_seed**: the resolver's report, the host's load, the audit
  hook around the plugin's calls, the same bytes in fresh processes and a declaration digest that does not depend on
  ``PYTHONHASHSEED``. A hook cannot be removed and a fresh process needs an installed entry, so these run in a
  scratch environment's interpreter (``probe_support.Scratch``), on distributions written into it (``KIT``), never
  in this one.

A fixture run in this process fails its rule and no other (``_fails_only``). Whatever a plugin raises is its failure,
``SystemExit`` included, and a genuine ``KeyboardInterrupt`` passes (``test_the_kit_takes_what_a_plugin_raises_*``).

``eeglayoutlab plugins check DISTRIBUTION`` runs the whole kit on each entry it loads: exit 0 when every rule holds, 1
when one fails, with the rule named.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

from eeglayoutlab.adapters import resources
from eeglayoutlab.cli import main as cli_main
from eeglayoutlab.jobs import extensions
from eeglayoutlab.plugins import HeadPoints, PluginError, PluginOptionError, TextFile, testing

from .install_support import HOST_DIRECTORY
from .probe_support import ROOT, Scratch, distribution, enable_directly, gone, python

API = '>=1.0.0,<2.0.0'
_MAPPING = json.loads(Path(resources.path('webapp/public/data/ernie-mni-mapping.json')).read_text(encoding='utf-8'))
# The standard64 positions on Ernie, and Ernie's own landmarks turned a quarter about z as ``HeadTable`` turns points.
STANDARD = [[float(value) for value in point] for point in _MAPPING['golden']['standard64']['xyz_mm']]
TURNED_LANDMARKS = {mark: [-point[1], point[0], point[2]] for mark, point in (
    ('NAS', _MAPPING['landmarks']['native_mm']['Nz']), ('LPA', _MAPPING['landmarks']['native_mm']['LPA']),
    ('RPA', _MAPPING['landmarks']['native_mm']['RPA']))}


def _failed(message: str) -> set:
    """The rules a kit's ``AssertionError`` names as failed."""
    return set(re.findall(r'^\s*(?:kit )?([a-z_]+): FAIL', message, re.M))


def _fails_only(rule: str, run) -> str:
    """The message of the ``AssertionError`` that ``run()`` raises, which fails ``rule`` and no other rule."""
    with pytest.raises(AssertionError) as raised:
        run()
    message = str(raised.value)
    assert _failed(message) == {rule}, message
    return message


def _text(en: str) -> dict:
    return {'en': en}


# --- Well-behaved plugins ------------------------------------------------------------------------------------------

class Noise:
    """An exponential distance model, marginal: what the kit passes."""
    api = API
    label = _text('Kit noise')
    description = _text('Exponential distance noise.')
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.9, 'x-decimals': 2, 'default': 0.5,
                'x-label': _text('Correlated fraction')}}}
    capabilities: dict = {}
    calibration = 'marginal'

    def __init__(self, options):
        self.rho = options['rho']

    def matrix(self, scene):
        xyz = np.asarray(scene.xyz_mm)
        d = np.sqrt(((xyz[:, None, :] - xyz[None, :, :]) ** 2).sum(axis=2))
        c = scene.variance_v2 * ((1 - self.rho) * np.eye(len(xyz)) + self.rho * np.exp(-d / 40.0))
        np.fill_diagonal(c, scene.variance_v2)
        return c

    def covariance(self, scene):
        return self.matrix(scene)

    def describe(self):
        return {'model': 'exponential', 'rho': self.rho}


class Metric:
    """The mean distance to the centroid and the count: what the kit passes."""
    api = API
    label = _text('Kit metric')
    description = _text('Spread and count.')
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'scale': {'type': 'number', 'minimum': 0, 'maximum': 10, 'x-decimals': 1, 'default': 1,
                  'x-label': _text('Scale')}}}
    capabilities: dict = {}
    outputs = {'spread_mm': {'label': _text('Spread'), 'unit': 'mm', 'direction': 'max'},
               'count': {'label': _text('Count'), 'unit': '', 'direction': 'none'}}

    def __init__(self, options):
        self.scale = options['scale']

    def values(self, layout):
        xyz = layout.xyz_mm
        return {'spread_mm': self.scale * float(np.linalg.norm(xyz - xyz.mean(axis=0), axis=1).mean()),
                'count': float(len(xyz))}

    def compute(self, layout):
        return self.values(layout)

    def describe(self):
        return {'method': 'mean distance to the centroid'}


def _rows(files):
    rows = []
    for file in files:
        for number, line in enumerate(file.text.splitlines()):
            if not line.strip() or line.startswith('#'):
                continue
            parts = line.split('\t')
            if len(parts) != 5:
                raise PluginError(f'{file.name}:{number + 1}: five columns')
            try:
                rows.append((parts[0], [float(value) for value in parts[1:4]], int(parts[4])))
            except ValueError:
                raise PluginError(f'{file.name}:{number + 1}: not numbers') from None
    if not rows:
        raise PluginError('no points')
    return rows


class Table:
    """A table of name, x, y, z (mm, Ernie's frame) and region: what the kit passes."""
    api = API
    label = _text('Kit table')
    description = _text('A table of points.')
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {}}
    capabilities: dict = {}
    suffixes = ('.kit',)

    def __init__(self, options):
        self.options = options

    def points(self, rows):
        return HeadPoints(names=[row[0] for row in rows], xyz=[row[1] for row in rows], unit='mm',
                          frame='ernie_native', regions=[row[2] for row in rows])

    def read(self, files):
        return self.points(_rows(files))

    def names(self, design):
        return list(design.get('electrode_names') or [f'E{index + 1}' for index in range(len(design['xyz_mm']))])

    def lines(self, design):
        return [f'{name}\t{x!r}\t{y!r}\t{z!r}\t{region}' for name, (x, y, z), region in
                zip(self.names(design), design['xyz_mm'], design['region_indices'])]

    def write(self, design):
        return [TextFile(name=f'{design["name"]}.kit', text='\n'.join(self.lines(design)) + '\n')]


class HeadTable(Table):
    """Writes the points turned a quarter about z, in a head frame with Ernie's landmarks turned alike (which the
    host's registration takes): its round trip holds as distances."""

    def read(self, files):
        rows = _rows(files)
        return HeadPoints(names=[row[0] for row in rows], xyz=[row[1] for row in rows], unit='mm', frame='head',
                          landmarks=TURNED_LANDMARKS)

    def lines(self, design):
        return [f'{name}\t{-y!r}\t{x!r}\t{z!r}\t{region}' for name, (x, y, z), region in
                zip(self.names(design), design['xyz_mm'], design['region_indices'])]


class NarrowMetric(Metric):
    """Declares 16 to 64 electrodes and refuses fewer: the kit never gives it fewer."""
    capabilities = {'electrodes': {'minimum': 16, 'maximum': 64}}

    def compute(self, layout):
        if len(layout.xyz_mm) < 16:
            raise ValueError('fewer electrodes than declared')
        return self.values(layout)


def test_well_behaved_plugins_pass_every_rule_of_their_kind():
    for plugin, group in ((Noise, 'noise_models'), (Metric, 'metrics'), (Table, 'coordinate_formats'),
                          (HeadTable, 'coordinate_formats'), (NarrowMetric, 'metrics')):
        testing.check_declaration(plugin, group, name='kit.plugin')
    testing.check_noise_model(Noise)
    testing.check_metric(Metric)
    testing.check_metric(NarrowMetric)  # the layouts of fewer than 16 electrodes are left out
    testing.check_format(Table)
    testing.check_format(HeadTable)  # a head frame: the round trip compares the distances between points
    # Options given are checked as given; files given must be read.
    testing.check_noise_model(Noise, {'rho': 0.25})
    files = Table({}).write({'name': 'eight', 'xyz_mm': STANDARD[:8], 'region_indices': [0, 0, 0, 0, 1, 1, 1, 1]})
    testing.check_format(Table, files=[files])


# --- Fixtures that each break one rule -----------------------------------------------------------------------------

def _variant(base: type, name: str, **members) -> type:
    """A subclass of ``base`` with ``members``, made afresh for each test (a fixture that mutates its class does not
    reach another test)."""
    return type(name, (base,), members)


def _declaration_fixtures() -> dict:
    def refuses(self, options):
        raise PluginOptionError('no options are good enough')

    def mutates(self, options):
        Noise.__init__(self, options)
        type(self).description = {'en': f'Changed by its construction ({self.rho}).'}

    return {
        'api_range': (_variant(Noise, 'BadRange', api='>=0.2.0,<0.3.0'), 'does not accept this interface'),
        'host_check': (_variant(Noise, 'NoEnglish', label={'zh-CN': '噪声'}), 'english'),
        'defaults': (_variant(Noise, 'RefusesDefaults', __init__=refuses), 'refuses its defaults'),
        'unchanged': (_variant(Noise, 'Mutates', __init__=mutates), 'changed when the plugin ran'),
    }


@pytest.mark.parametrize('rule', ['api_range', 'host_check', 'defaults', 'unchanged'])
def test_the_kit_fails_a_declaration_that_breaks_one_rule(rule):
    plugin, words = _declaration_fixtures()[rule]
    if rule == 'unchanged':  # read again after the plugin ran
        message = _fails_only('declaration', lambda: testing.check_noise_model(plugin))
    else:
        with pytest.raises(AssertionError) as raised:
            testing.check_declaration(plugin, 'noise_models', name='kit.plugin')
        message = str(raised.value)
        assert message.startswith(f'{plugin.__qualname__}: declaration: '), message
    assert words in message, message


def _noise(name: str, body: str, **members) -> type:
    """A variant of ``Noise`` whose ``covariance`` is ``body`` (``c`` is the well-behaved matrix, ``k`` its size)."""
    namespace: dict = {'np': np}
    exec(textwrap.dedent(f'''
        def covariance(self, scene):
            c = self.matrix(scene)
            k = len(c)
            {textwrap.indent(textwrap.dedent(body), '            ').strip()}
    '''), namespace)
    return _variant(Noise, name, covariance=namespace['covariance'], **members)


VALUES_NOISE = {
    'not_finite': ("c[0, 1] = c[1, 0] = np.nan\nreturn c", 'invalid_covariance: not finite'),
    'asymmetric': ("c[0, 1] += 1e-3 * scene.variance_v2\nreturn c", 'not symmetric'),
    'singular': ("return scene.variance_v2 * np.ones((k, k))", 'not positive definite'),
    'shape': ("return c[:-1, :-1]", 'not ('),
    'marginal': ("return 2 * c", 'calibration: marginal'),
    'random_layout': ("if k % 2:\n    raise ValueError('an odd layout')\nreturn c", 'random-37'),
    'option_bounds': ("if self.rho > 0.85:\n    raise ValueError('too correlated')\nreturn c", 'rho=0.9'),
}


@pytest.mark.parametrize('rule', sorted(VALUES_NOISE))
def test_the_kit_fails_a_covariance_that_breaks_one_check_of_the_host(rule):
    body, words = VALUES_NOISE[rule]
    message = _fails_only('values', lambda: testing.check_noise_model(_noise(rule.title().replace('_', ''), body)))
    assert words in message, message


def test_the_reference_scene_and_the_standard64_candidate_are_named_apart():
    """The two noise calls on standard64, the reference's own scene and the candidate's, have labels of their own, so a
    finding says which call failed (plan 0007, slice 4; 0006's "shared label")."""
    body = "if scene.is_reference{}:\n    c[0, 1] = c[1, 0] = np.nan\nreturn c"
    reference = _fails_only('values', lambda: testing.check_noise_model(_noise('OnReference', body.format(''))))
    candidate = _fails_only('values', lambda: testing.check_noise_model(
        _noise('OnCandidate', body.format(' is False and k == 64'))))
    assert 'scene standard64 (reference): ' in reference and 'scene standard64: ' not in reference, reference
    assert 'scene standard64: ' in candidate and '(reference)' not in candidate, candidate


def test_the_kit_fails_a_noise_model_that_breaks_its_declared_calibration_or_describe():
    unscaled = _variant(Noise, 'ContrastUnscaled', calibration='contrast_power')
    message = _fails_only('values', lambda: testing.check_noise_model(unscaled))
    assert 'calibration: contrast_power' in message and 'standard64' in message
    path = _variant(Noise, 'DescribesPath', describe=lambda self: {'file': '/etc/hosts'})
    assert 'describe(): a path' in _fails_only('values', lambda: testing.check_noise_model(path))


def _refuses_all_but_defaults(self, options):
    if options['rho'] != 0.5:
        raise PluginOptionError('only the default rho')
    Noise.__init__(self, options)


def test_the_kit_takes_a_refused_bound_and_fails_refused_options_that_were_given():
    """A plugin may refuse an option set at a bound (the kit's own), not the options a caller gives (review L3)."""
    strict = _variant(Noise, 'OnlyDefaults', __init__=_refuses_all_but_defaults)
    testing.check_noise_model(strict)
    message = _fails_only('values', lambda: testing.check_noise_model(strict, {'rho': 0.25}))
    assert 'with the options given: the plugin refuses them ({"rho":0.25})' in message, message
    testing.check_noise_model(strict, {'rho': 0.5})


def _metric(name: str, function) -> type:
    return _variant(Metric, name, compute=function)


VALUES_METRIC = {
    'undeclared': (lambda self, layout: {**self.values(layout), 'extra': 1.0}, '1 not declared'),
    'not_finite': (lambda self, layout: {**self.values(layout), 'count': float('inf')}, 'count: not finite'),
    'not_a_number': (lambda self, layout: {**self.values(layout), 'count': '8'}, 'count: not a number or None'),
    'standard64': (lambda self, layout: (_ for _ in ()).throw(ValueError('64')) if len(layout.xyz_mm) == 64
                   else self.values(layout), 'standard64'),
}


@pytest.mark.parametrize('rule', sorted(VALUES_METRIC))
def test_the_kit_fails_outputs_that_break_one_check_of_the_host(rule):
    function, words = VALUES_METRIC[rule]
    message = _fails_only('values', lambda: testing.check_metric(_metric(rule.title().replace('_', ''), function)))
    assert words in message, message


def _counting(self, layout):
    self.calls = getattr(self, 'calls', 0) + 1
    values = self.values(layout)
    return {**values, 'spread_mm': values['spread_mm'] + 1e-9 * self.calls}


def _first_kept(self, scene):
    kept = self.__dict__.setdefault('kept', {})
    return kept.setdefault(len(scene.xyz_mm), self.matrix(scene))


def _numbered(self, design):
    self.calls = getattr(self, 'calls', 0) + 1
    return [TextFile(name=f'{design["name"]}.kit', text=f'# call {self.calls}\n' + '\n'.join(self.lines(design)))]


CALLS = {
    'metric_repeated': (lambda: testing.check_metric(_metric('Counts', _counting)), 'spread_mm'),
    'noise_reversed': (lambda: testing.check_noise_model(_variant(Noise, 'KeepsFirst', covariance=_first_kept)),
                       'reversed'),
    'writer_repeated': (lambda: testing.check_format(_variant(Table, 'Numbered', write=_numbered)), 'kit-'),
}


@pytest.mark.parametrize('rule', sorted(CALLS))
def test_the_kit_fails_a_plugin_whose_values_depend_on_its_earlier_calls(rule):
    run, words = CALLS[rule]
    message = _fails_only('calls', run)
    assert words in message, message


def _needs_the_reference(self, scene):
    """Keeps the variance of the reference's scene, which the kit gives first, and fails a scene before it."""
    if scene.is_reference:
        self.kept_variance = scene.variance_v2
    return self.matrix(scene) * (self.kept_variance / scene.variance_v2)


def _one_instance_per_option_set(self, options):
    built = type(self).__dict__.get('built')
    if built is None:
        built = set()
        type(self).built = built
    if options['rho'] in built:
        raise RuntimeError('one instance of these options per process')
    built.add(options['rho'])
    Noise.__init__(self, options)


def _once_per_layout(self, layout):
    seen = self.__dict__.setdefault('seen', set())
    key = (len(layout.xyz_mm), float(layout.xyz_mm[0][0]))
    if key in seen:
        raise RuntimeError('this layout was computed already')
    seen.add(key)
    return self.values(layout)


def _writes_once(self, design):
    seen = self.__dict__.setdefault('seen', set())
    if design['name'] in seen:
        return 'written already'
    seen.add(design['name'])
    return Table.write(self, design)


def _marks_a_write(self, design):
    self.wrote = True
    return Table.write(self, design)


def _reads_after_a_write(self, files):
    if not getattr(self, 'wrote', False):
        raise PluginError('read before any write')
    return Table.read(self, files)


# Where the call in order succeeded, a reversed or repeated call that fails, or a second instance that cannot be
# built, fails ``calls`` (review M3): (the check, what the message names).
CALLS_FAILING = {
    'noise_reversed_raises': (lambda: testing.check_noise_model(_variant(Noise, 'NeedsTheReference',
                                                                         covariance=_needs_the_reference)),
                              'raised AttributeError'),
    'noise_second_instance': (lambda: testing.check_noise_model(_variant(Noise, 'OneInstance',
                                                                         __init__=_one_instance_per_option_set)),
                              'a second instance cannot be built'),
    'metric_repeated_raises': (lambda: testing.check_metric(_metric('OncePerLayout', _once_per_layout)),
                               'when repeated on the first instance'),
    'writer_repeated_invalid': (lambda: testing.check_format(_variant(Table, 'WritesOnce', write=_writes_once)),
                                'not a list of TextFile'),
    'reader_reversed_raises': (lambda: testing.check_format(_variant(Table, 'ReadsAfterAWrite', write=_marks_a_write,
                                                                     read=_reads_after_a_write)),
                               'when the calls were reversed on a second instance'),
}


@pytest.mark.parametrize('rule', sorted(CALLS_FAILING))
def test_the_kit_fails_a_plugin_whose_reversed_or_repeated_calls_fail(rule):
    run, words = CALLS_FAILING[rule]
    message = _fails_only('calls', run)
    assert words in message, message


def _one_file_then_two(self, design):
    """One file whose text holds the old separators and a second name on the first four calls of an instance (the
    calls in order, and the reversed calls of the second instance), then that text as two files (review T14)."""
    self.calls = getattr(self, 'calls', 0) + 1
    if self.calls <= 4:
        return [TextFile(name='a.kit', text='X\x01b.kit\x00Y')]
    return [TextFile(name='a.kit', text='X'), TextFile(name='b.kit', text='Y')]


def test_the_kit_fails_a_writer_whose_repeated_calls_give_two_files_for_one():
    message = _fails_only('calls', lambda: testing.check_format(
        _variant(Table, 'OneFileThenTwo', write=_one_file_then_two, read=None)))
    assert 'when repeated on the first instance' in message, message


def test_the_kits_bytes_tell_apart_points_and_files_whose_parts_run_together():
    """The count first, then each part's length before it (as ``_Values.digest`` keeps its parts apart): no two
    sequences of names, or of files, give the same bytes (review T14)."""
    def points(names):
        return {'names': names, 'unit': 'mm', 'frame': 'ernie_native', 'xyz': [[0.0, 0.0, 0.0]] * len(names),
                'landmarks': None, 'regions': None}

    assert testing._points_bytes(points(['A\x00B', 'C'])) != testing._points_bytes(points(['A', 'B\x00C']))
    one = [{'name': 'a.kit', 'text': 'X\x01b.kit\x00Y'}]
    two = [{'name': 'a.kit', 'text': 'X'}, {'name': 'b.kit', 'text': 'Y'}]
    assert testing._files_bytes(one) != testing._files_bytes(two)
    assert testing._files_bytes([{'name': 'a', 'text': 'bc'}]) != testing._files_bytes([{'name': 'ab', 'text': 'c'}])
    assert testing._files_bytes(two) == testing._files_bytes([dict(file) for file in two])


def _unit_slip(self, design):
    return [TextFile(name=f'{design["name"]}.kit', text='\n'.join(
        f'{name}\t{x / 10!r}\t{y / 10!r}\t{z / 10!r}\t{region}' for name, (x, y, z), region in
        zip(self.names(design), design['xyz_mm'], design['region_indices'])) + '\n')]


def _upper(self, files):
    points = Table.read(self, files)
    return HeadPoints(names=[name.upper() for name in points.names], xyz=points.xyz, unit='mm', frame='ernie_native',
                      regions=points.regions)


def _lenient(self, files):
    try:
        return Table.read(self, files)
    except PluginError:
        return HeadPoints(names=[f'X{index}' for index in range(8)], xyz=[[float(index), 0.0, 80.0]
                                                                          for index in range(8)],
                          unit='mm', frame='ernie_native')


FORMAT = {
    'round_trip': (_variant(Table, 'UnitSlip', write=_unit_slip), 'round_trip', 'mm from what was written'),
    'round_trip_names': (_variant(Table, 'Upper', read=_upper), 'round_trip', 'names'),
    'names': (_variant(Table, 'Traverses', write=lambda self, design: [
        TextFile(name=f'../{file.name}', text=file.text) for file in Table.write(self, design)]), 'names', 'file name'),
    'malformed': (_variant(Table, 'Lenient', read=_lenient), 'malformed', 'empty.kit'),
    'round_trip_host': (_variant(Table, 'NoLandmarks', read=lambda self, files: HeadPoints(
        names=Table.read(self, files).names, xyz=Table.read(self, files).xyz, unit='mm', frame='head',
        landmarks={'NAS': [0.0, 0.0, 0.0], 'LPA': [0.0, 0.0, 0.0], 'RPA': [0.0, 0.0, 0.0]})), 'round_trip',
                        'the host refuses the 64 points read'),
    'points': (_variant(Table, 'NotPoints', read=lambda self, files: {'names': ['a']}), 'values',
               'not a HeadPoints'),
    'files': (_variant(Table, 'NotFiles', write=lambda self, design: 'name\tx'), 'values', 'not a list of TextFile'),
}


@pytest.mark.parametrize('rule', sorted(FORMAT))
def test_the_kit_fails_a_format_that_breaks_one_rule(rule):
    plugin, check, words = FORMAT[rule]
    message = _fails_only(check, lambda: testing.check_format(plugin))
    assert words in message, message


def test_the_kit_fails_a_reader_that_reads_given_files_wrong_or_takes_given_malformed_ones():
    message = _fails_only('values', lambda: testing.check_format(
        Table, files=[[TextFile(name='few.kit', text='a\t1\t2\t3\t0\n')]]))
    assert 'the host refuses the 1 point read' in message and 'few.kit' in message, message
    taken = [TextFile(name='taken.kit', text=''.join(f'E{i}\t{x!r}\t{y!r}\t{z!r}\t0\n'
                                                     for i, (x, y, z) in enumerate(STANDARD[:8])))]
    assert 'taken.kit' in _fails_only('malformed', lambda: testing.check_format(Table, malformed=[taken]))
    # Files the host does not take as a reader's input are no files to give.
    with pytest.raises(ValueError, match='not what the host takes'):
        testing.check_format(Table, files=[[TextFile(name='../up.kit', text='a\t1\t2\t3\t0\n')]])


def _table_file(name: str, names: list) -> list:
    return [TextFile(name=name, text=''.join(f'{label}\t{x!r}\t{y!r}\t{z!r}\t0\n'
                                              for label, (x, y, z) in zip(names, STANDARD)))]


def _coincident_landmarks(self, files):
    points = Table.read(self, files)
    return HeadPoints(names=points.names, xyz=points.xyz, unit='mm', frame='head',
                      landmarks={'NAS': [0.0, 0.0, 0.0], 'LPA': [0.0, 0.0, 0.0], 'RPA': [0.0, 0.0, 0.0]})


def _eight_same(self, files):
    return HeadPoints(names=['E'] * 8, xyz=STANDARD[:8], unit='mm', frame='ernie_native')


# What a reader reads, taken as the host takes a plugin's read (``layout_files.design_from_points``; review M2): a
# reader that reads only, the files given, and what the host's refusal says.
HOST_READS = {
    'names_alike_but_case': (_variant(Table, 'ReadsOnly', write=None),
                             _table_file('case.kit', ['Fz', 'FZ', 'fz', 'C3', 'C4', 'Pz', 'O1', 'O2']), '电极名称不能重复'),
    'blank_names': (_variant(Table, 'ReadsOnly', write=None), _table_file('blank.kit', [' '] * 8),
                    'the host refuses the 8 points read'),
    'coincident_landmarks': (_variant(Table, 'Coincident', write=None, read=_coincident_landmarks),
                             _table_file('head.kit', [f'E{index}' for index in range(8)]), '左右耳前点'),
}


@pytest.mark.parametrize('case', sorted(HOST_READS))
def test_the_kit_fails_a_reader_whose_points_the_host_refuses(case):
    plugin, files, words = HOST_READS[case]
    message = _fails_only('values', lambda: testing.check_format(plugin, files=[files]))
    assert words in message and files[0].name in message, message


def test_the_kit_counts_malformed_input_the_host_refuses_as_refused():
    """A reader that reads anything as eight points of one name: the host refuses each, so the malformed inputs
    are refused (review M2), and the files given fail."""
    plugin = _variant(Table, 'EightSame', write=None, read=_eight_same)
    testing.check_format(plugin)
    message = _fails_only('values', lambda: testing.check_format(
        plugin, files=[_table_file('eight.kit', [f'E{index}' for index in range(8)])]))
    assert '电极名称不能重复' in message, message


class _Unprintable(Exception):
    def __str__(self):
        raise RuntimeError('no text')


def _exits_on_malformed(self, files):
    try:
        return Table.read(self, files)
    except PluginError:
        sys.exit(0)


def _interrupted_on_malformed(self, files):
    try:
        return Table.read(self, files)
    except PluginError:
        raise KeyboardInterrupt from None


def test_the_kit_takes_what_a_plugin_raises_as_its_failure():
    """``SystemExit`` and an exception whose text raises are the plugin's failures of the rule checked (review M4,
    L4): a reader's ``SystemExit`` on malformed input is no refusal."""
    message = _fails_only('values', lambda: testing.check_noise_model(_noise('Exits', 'raise SystemExit(0)')))
    assert 'covariance() raised SystemExit: 0' in message, message
    message = _fails_only('values', lambda: testing.check_metric(_metric(
        'Unprintable', lambda self, layout: (_ for _ in ()).throw(_Unprintable()))))
    assert '_Unprintable: (its text cannot be read)' in message, message
    message = _fails_only('values', lambda: testing.check_metric(_metric(
        'Garbled', lambda self, layout: (_ for _ in ()).throw(ValueError('a\rb\nc')))))
    assert 'ValueError: a b c' in message, message
    message = _fails_only('malformed', lambda: testing.check_format(_variant(Table, 'ExitsOnMalformed',
                                                                             read=_exits_on_malformed)))
    assert 'raised SystemExit: 0, which is no Exception' in message, message
    with pytest.raises(AssertionError, match='declaration: constructed with its defaults') as raised:
        testing.check_declaration(_variant(Noise, 'ExitsBuilt', __init__=lambda self, options: sys.exit(3)),
                                  'noise_models', name='kit.plugin')
    assert 'raised SystemExit: 3' in str(raised.value)


def test_the_kit_takes_what_a_plugin_raises_but_a_genuine_interruption():
    with pytest.raises(KeyboardInterrupt):
        testing.check_noise_model(_noise('Interrupted', 'raise KeyboardInterrupt'))
    with pytest.raises(KeyboardInterrupt):
        testing.check_format(_variant(Table, 'InterruptedOnMalformed', read=_interrupted_on_malformed))


# --- The layouts within a plugin's declared electrodes (review T4) --------------------------------------------------

def _electrodes(low: int, high: int) -> dict:
    return {'electrodes': {'minimum': low, 'maximum': high}}


def _kit_layouts(plugin: type, group: str) -> list[tuple[str, int]]:
    """``(label, electrodes)`` of each layout the kit computes ``plugin`` on (a noise model: its candidates)."""
    from eeglayoutlab.adapters.extensions import options

    return [(layout.label, len(layout.names))
            for layout in testing._scenes().within(options.declare(plugin, group, 'kit.plugin'))]


def _recording(seen: list):
    def compute(self, layout):
        seen.append((len(layout.xyz_mm), float(layout.xyz_mm[0][0])))
        return self.values(layout)
    return compute


def test_the_kits_layouts_of_the_whole_range_are_the_documented_ones():
    """standard64 and the random layouts of 8, 16, 37 and 64 electrodes: what the examples' expected results and a
    plugin of the whole range (8 to 64, the bound) are computed on, unchanged by the narrower ranges' rule."""
    whole = [('standard64', 64), ('random-8', 8), ('random-16', 16), ('random-37', 37), ('random-64', 64)]
    assert _kit_layouts(Metric, 'metrics') == whole
    assert _kit_layouts(_variant(Metric, 'Whole', capabilities=_electrodes(8, 64)), 'metrics') == whole
    assert _kit_layouts(Noise, 'noise_models') == whole
    assert _kit_layouts(NarrowMetric, 'metrics') == [
        ('standard64', 64), ('random-16 (seed 1)', 16), ('random-16', 16), ('random-37', 37), ('random-64', 64)]
    assert _kit_layouts(_variant(Metric, 'Small', capabilities=_electrodes(8, 16)), 'metrics') == [
        ('random-8', 8), ('random-16', 16), ('random-16 (seed 3)', 16), ('random-16 (seed 4)', 16)]


def test_the_kit_computes_a_metric_of_a_narrow_range_on_layouts_within_it():
    """A metric that declares 32 to 32 electrodes is computed on four random layouts of 32 (seeds 1 to 4), never on
    none: before, no kit layout lay within its range and the kit passed one whose every output is NaN (review T4)."""
    nan = _variant(Metric, 'NaNThirtyTwo', capabilities=_electrodes(32, 32),
                   compute=lambda self, layout: {**self.values(layout), 'count': float('nan')})
    message = _fails_only('values', lambda: testing.check_metric(nan))
    assert 'random-32 (seed 1)' in message and 'count: not finite' in message, message
    seen: list = []
    exact = _variant(Metric, 'ThirtyTwo', capabilities=_electrodes(32, 32), compute=_recording(seen))
    testing.check_metric(exact, {'scale': 1})
    assert {count for count, _ in seen} == {32} and len(set(seen)) == 4, seen
    assert _kit_layouts(exact, 'metrics') == [(f'random-32 (seed {seed})', 32) for seed in (1, 2, 3, 4)]


def test_the_kit_computes_a_noise_model_of_a_narrow_range_on_layouts_within_it():
    """The reference's own scene (64 electrodes, as the host gives it whatever the layout) and four candidates of 32
    electrodes (review T4)."""
    nan = _noise('NaNThirtyTwo', "if k == 32:\n    c[0, 0] = np.nan\nreturn c", capabilities=_electrodes(32, 32))
    message = _fails_only('values', lambda: testing.check_noise_model(nan))
    assert 'scene random-32 (seed 4): K=32: invalid_covariance: not finite' in message, message
    seen: list = []
    exact = _noise('ThirtyTwo', "type(self).seen.append((k, bool(scene.is_reference)))\nreturn c",
                   capabilities=_electrodes(32, 32), seen=seen)
    testing.check_noise_model(exact, {'rho': 0.5})
    assert set(seen) == {(64, True), (32, False)} and seen.count((32, False)) == 3 * 4, seen


def test_the_kit_fails_a_plugin_it_computed_on_no_layout(monkeypatch):
    """Were no layout of the kit's within what a plugin declares, its values would be checked on none: that fails
    ``values`` and is never reported as taken (review T4)."""
    monkeypatch.setattr(testing._Scenes, 'within', lambda self, declaration: [])
    message = _fails_only('values', lambda: testing.check_metric(Metric))
    assert 'the kit computed it on no layout' in message, message
    message = _fails_only('values', lambda: testing.check_noise_model(Noise))
    assert 'the kit computed it on no layout' in message, message


def test_the_kits_values_line_names_the_layouts_within_the_range():
    from eeglayoutlab.adapters.extensions import options

    plugin = _variant(Metric, 'ThirtyTwo', capabilities=_electrodes(32, 32))
    declaration = options.declare(plugin, 'metrics', 'kit.plugin')
    line = testing._passing('metrics', declaration.document, declaration, 'defaults')['values']
    assert line == ('the host takes every output: random-32 (seed 1), random-32 (seed 2), random-32 (seed 3), '
                    'random-32 (seed 4); option sets: defaults'), line


# --- The scene as it was given (review T5) ---------------------------------------------------------------------------

def _sets_the_variance(self, scene):
    object.__setattr__(scene, 'variance_v2', 1.0)
    return np.eye(len(scene.xyz_mm))


def test_the_kit_checks_a_covariance_against_the_variance_it_gave():
    """sigma^2 is the kit's own, as the host keeps it before the call, not what the scene holds after it: a plugin
    that sets the scene's variance to 1 and gives an identity breaks ``marginal`` (review T5)."""
    plugin = _variant(Noise, 'SetsTheVariance', covariance=_sets_the_variance)
    message = _fails_only('values', lambda: testing.check_noise_model(plugin))
    assert 'calibration: marginal' in message, message


def _marks_the_scene(self, scene):
    if scene.__dict__.get('marked'):
        raise RuntimeError('a scene given twice')
    object.__setattr__(scene, 'marked', True)
    return self.matrix(scene)


def _marks_the_layout(self, layout):
    if layout.__dict__.get('marked'):
        raise RuntimeError('a layout given twice')
    object.__setattr__(layout, 'marked', True)
    return self.values(layout)


def test_each_call_gets_a_value_of_its_own_as_the_host_gives():
    """The host builds a scene or an evaluated layout for each call, so what a plugin does to one never reaches
    another call (review T5)."""
    testing.check_noise_model(_variant(Noise, 'MarksTheScene', covariance=_marks_the_scene))
    testing.check_metric(_metric('MarksTheLayout', _marks_the_layout))


# --- Canonical options read as the host reads them (review T8) ------------------------------------------------------

class LargeDefault(Metric):
    """A number option whose default, 1000000000000000128.0, has the canonical text 1000000000000000100."""
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'x': {'type': 'number', 'default': 1000000000000000128.0, 'x-label': _text('Large double')}}}

    def __init__(self, options):
        self.x = options['x']

    def compute(self, layout):
        type(self).seeds.append(layout.seed)
        return {'spread_mm': self.x, 'count': 1.0}


def test_the_kit_reads_a_large_double_default_as_the_host_does():
    """``{"x":1000000000000000100}`` is a double to the host (``jsjson.parse``), not an integer beyond 2^53 that
    ``canonical_options`` refuses: the kit takes the default the host takes (review T8)."""
    from eeglayoutlab.adapters.extensions import options, running

    plugin = _variant(LargeDefault, 'LargeDefault', seeds=[])
    declaration = options.declare(plugin, 'metrics', 'kit.plugin')
    assert declaration.defaults.text == '{"x":1000000000000000100}'
    testing.check_declaration(plugin, 'metrics', name='kit.plugin')
    testing.check_metric(plugin, name='kit.plugin')
    typed = running.typed_options(json.loads(declaration.text), {'x': 1000000000000000128.0})
    assert set(plugin.seeds) == {running.metric_seed(42, 'kit.plugin', typed)}, plugin.seeds


def test_the_kit_parses_canonical_forms_as_the_host_does():
    from eeglayoutlab.schemas import jsjson

    for text in ('{"x":1000000000000000100}', '{"a":true,"b":3,"c":"s","d":0.5,"e":-0}', '{}', '{"n":1e+21}'):
        parsed, host = testing._parsed(text), jsjson.parse(text)
        assert parsed == host and [type(value) for value in parsed.values()] == \
            [type(value) for value in host.values()], (text, parsed, host)
    assert type(testing._extension('{"x":1000000000000000100}')['options']['x']) is float


# --- A reader that does not write (review T11) ------------------------------------------------------------------------

def test_the_report_of_a_reader_that_does_not_write_says_what_was_checked():
    checks = [{'check': 'values', 'passed': True, 'message': 'nothing but malformed input to read'}]
    entry = {'group': 'coordinate_formats', 'name': 'kit.reads', 'distribution': 'kit-reads', 'version': '1.0'}
    text = testing._report_text([{**entry, 'checks': checks, 'note': testing._READS_ONLY}])
    assert text.splitlines()[-1] == f'  PASS ({testing._READS_ONLY})', text
    assert 'malformed input only' in testing._READS_ONLY
    assert testing._report_text([{**entry, 'checks': checks}]).splitlines()[-1] == '  PASS'
    failed = [{**checks[0], 'passed': False}]
    assert testing._report_text([{**entry, 'checks': failed, 'note': testing._READS_ONLY}]).splitlines()[-1] == \
        '  FAIL'


# --- Rules that need an installed entry: in a scratch environment ---------------------------------------------------

_HEAD = 'import os\nimport numpy as np\nfrom eeglayoutlab.plugins import HeadPoints, PluginError, TextFile\n'


def _source(*classes: type, extra: str = '') -> str:
    """The module of ``classes``, written from this file's sources (each class's own text)."""
    import inspect

    texts = [inspect.getsource(_text), inspect.getsource(_rows)]
    for cls in classes:
        texts.append(inspect.getsource(cls))
    return _HEAD + f'API = {API!r}\n\n' + '\n\n'.join(texts) + '\n' + textwrap.dedent(extra)


GOOD = _source(Noise, Metric, Table)
KIT = {
    # Every rule holds, for one entry of each group.
    'kit-good': (GOOD, {'noise_models': {'kit.noise': 'kit_good:Noise'}, 'metrics': {'kit.metric': 'kit_good:Metric'},
                        'coordinate_formats': {'kit.table': 'kit_good:Table'}}),
    # processes: an output that each process gives otherwise (its strings' hash).
    'kit-hashed': (GOOD + textwrap.dedent('''
        class Hashed(Metric):
            def compute(self, layout):
                return {**self.values(layout), 'count': float(hash('kit') % 1000)}
        '''), {'metrics': {'kit.hashed': 'kit_hashed:Hashed'}}),
    # hash_seed: suffixes in the order of a set, which PYTHONHASHSEED decides.
    'kit-seeded': (GOOD + textwrap.dedent('''
        class Seeded(Table):
            suffixes = tuple({'.kit', '.kat', '.kot', '.kut', '.tik', '.tak', '.tok', '.tuk'})
        '''), {'coordinate_formats': {'kit.seeded': 'kit_seeded:Seeded'}}),
    # resolver: code the resolver cannot read.
    'kit-exec': (GOOD + "exec('VALUE = 1')\n", {'metrics': {'kit.exec': 'kit_exec:Metric'}}),
    # audit: a covariance that changes the environment of the process.
    'kit-leaky': (GOOD + textwrap.dedent('''
        class Leaky(Noise):
            def covariance(self, scene):
                os.environ['KIT_LEAKY'] = '1'
                return self.matrix(scene)
        '''), {'noise_models': {'kit.leaky': 'kit_leaky:Leaky'}}),
    # load: a module whose import raises, which the host does not load.
    'kit-broken': (GOOD + "raise RuntimeError('kit-broken cannot be imported')\n",
                   {'metrics': {'kit.broken': 'kit_broken:Metric'}}),
    # The command's failure: outputs that are not finite.
    'kit-infinite': (GOOD + textwrap.dedent('''
        class Infinite(Metric):
            def compute(self, layout):
                return {**self.values(layout), 'count': float('inf')}
        '''), {'metrics': {'kit.infinite': 'kit_infinite:Infinite'}}),
    # values: a compute that calls sys.exit(0), in the kit's process too (review M4).
    'kit-exits': (GOOD + textwrap.dedent('''
        import sys

        class Exits(Metric):
            def compute(self, layout):
                sys.exit(0)
        '''), {'metrics': {'kit.exits': 'kit_exits:Exits'}}),
    # declaration: one the host refuses when it loads the entry, before the kit reads it (no compute; review L6).
    'kit-undeclared': (GOOD + textwrap.dedent('''
        class Undeclared(Metric):
            compute = None
        '''), {'metrics': {'kit.undeclared': 'kit_undeclared:Undeclared'}}),
    # values: 32 to 32 electrodes, no layout of the whole range's within them, and outputs that are not finite
    # (review T4).
    'kit-narrow': (GOOD + textwrap.dedent('''
        class Narrow(Metric):
            capabilities = {'electrodes': {'minimum': 32, 'maximum': 32}}

            def compute(self, layout):
                return {**self.values(layout), 'count': float('nan')}
        '''), {'metrics': {'kit.narrow': 'kit_narrow:Narrow'}}),
}

# Installed beside ``KIT`` and checked by their own tests, each under the environment it needs: whether the kit's
# own process has a hash seed of the fresh processes' (review L1, L6), a time limit (L2), what the kit prints (L4).
_HERE = "os.environ.get('PYTHONHASHSEED') in ('0', '1', '2')"
_SLEEPS = textwrap.dedent('''
    def _sleeps(where):
        """Starts a process that sleeps, and sleeps; both pids in a file of KIT_MARKERS."""
        import subprocess
        import time
        child = subprocess.Popen(['sleep', '300'])
        with open(os.path.join(os.environ['KIT_MARKERS'], f'{where}-{os.getpid()}'), 'w') as stream:
            stream.write(f'{os.getpid()} {child.pid}\\n')
        time.sleep(300)
    ''')
SEPARATE = {
    # hash_seed: suffixes in one order in the fresh processes (PYTHONHASHSEED 0, 1, 2) and in another in the kit's.
    'kit-here-seeded': (GOOD + textwrap.dedent(f'''
        class HereSeeded(Table):
            suffixes = ('.kit', '.kat') if {_HERE} else ('.kat', '.kit')
        '''), {'coordinate_formats': {'kit.here_seeded': 'kit_here_seeded:HereSeeded'}}),
    # processes: one output in the fresh processes and another in the kit's.
    'kit-here-values': (GOOD + textwrap.dedent(f'''
        class HereValues(Metric):
            def compute(self, layout):
                return {{**self.values(layout), 'count': 8.0 if {_HERE} else 9.0}}
        '''), {'metrics': {'kit.here_values': 'kit_here_values:HereValues'}}),
    # The fresh process of PYTHONHASHSEED 0 sleeps (with a sleeping child), under KIT_MARKERS.
    'kit-slow-fresh': (GOOD + _SLEEPS + textwrap.dedent('''
        class SlowFresh(Metric):
            def compute(self, layout):
                if os.environ.get('PYTHONHASHSEED') == '0' and os.environ.get('KIT_MARKERS'):
                    _sleeps('fresh')
                return self.values(layout)
        '''), {'metrics': {'kit.slow_fresh': 'kit_slow_fresh:SlowFresh'}}),
    # The kit's own process sleeps (with a sleeping child), under KIT_MARKERS; or exits with status 3, under KIT_DIE.
    'kit-slow-kit': (GOOD + _SLEEPS + textwrap.dedent(f'''
        class SlowKit(Metric):
            def compute(self, layout):
                if not {_HERE} and os.environ.get('KIT_MARKERS'):
                    _sleeps('kit')
                if not {_HERE} and os.environ.get('KIT_DIE'):
                    os._exit(3)
                return self.values(layout)
        '''), {'metrics': {'kit.slow_kit': 'kit_slow_kit:SlowKit'}}),
    # A format that reads and does not write: under the kit, malformed input only (review T11).
    'kit-reads-only': (GOOD + textwrap.dedent('''
        class ReadsOnly(Table):
            write = None
        '''), {'coordinate_formats': {'kit.reads_only': 'kit_reads_only:ReadsOnly'}}),
    # What the kit prints of a message with a lone surrogate, a terminal escape and a bidi override (review L4).
    'kit-garbled': (GOOD + textwrap.dedent('''
        class Garbled(Metric):
            def compute(self, layout):
                raise ValueError('bad \\udcff, \\x1b[31mred\\x1b[0m and \\u202etxt.exe')
        '''), {'metrics': {'kit.garbled': 'kit_garbled:Garbled'}}),
}

CHECKS = '''
import json, sys
from eeglayoutlab.plugins import testing
out = {}
for distribution in json.loads(sys.argv[1]):
    try:
        testing.check_distribution(distribution)
        out[distribution] = None
    except AssertionError as error:
        out[distribution] = str(error)
print(json.dumps(out))
'''


@pytest.fixture(scope='module')
def kit_env(tmp_path_factory) -> tuple[Scratch, Path]:
    scratch = Scratch(tmp_path_factory.mktemp('kit'))
    env = scratch.environment('env')
    for name, (source, points) in {**KIT, **SEPARATE}.items():
        distribution(scratch.site(env), name, '1.0', files={f'{name.replace("-", "_")}.py': source}, points=points)
    return scratch, env


@pytest.fixture(scope='module')
def kit_results(kit_env) -> dict:
    scratch, env = kit_env
    output = scratch.run(env, CHECKS, json.dumps(sorted(KIT)))
    return json.loads(output.strip().splitlines()[-1])


def test_the_whole_kit_passes_a_distribution_that_keeps_every_rule(kit_results):
    assert kit_results['kit-good'] is None


@pytest.mark.parametrize('name,rule,words', [
    ('kit-hashed', 'processes', 'fresh processes'),
    ('kit-seeded', 'hash_seed', 'PYTHONHASHSEED'),
    ('kit-exec', 'resolver', 'dynamic_code'),
    ('kit-broken', 'load', 'refused: load'),
    ('kit-leaky', 'audit', "os.putenv b'KIT_LEAKY'"),
    ('kit-infinite', 'values', 'count: not finite'),
    ('kit-exits', 'values', 'compute() raised SystemExit: 0'),
    ('kit-undeclared', 'declaration', 'the host refuses its declaration'),
    ('kit-narrow', 'values', 'layout random-32 (seed 1): K=32: count: not finite'),
])
def test_the_whole_kit_fails_a_distribution_that_breaks_one_rule(kit_results, name, rule, words):
    message = kit_results[name]
    assert message is not None and f'{rule}: FAIL' in message and words in message, message
    failed = {line.split(':')[0].split()[-1] for line in message.splitlines() if ': FAIL' in line}
    assert failed == {rule}, message


def test_the_kit_checks_fresh_processes_of_an_installed_entry_on_its_own(kit_env):
    scratch, env = kit_env
    code = '''
import json
from eeglayoutlab.plugins import testing
out = []
for distribution, group, name in (('kit-good', 'metrics', 'kit.metric'), ('kit-hashed', 'metrics', 'kit.hashed'),
                                  ('kit-seeded', 'coordinate_formats', 'kit.seeded')):
    try:
        testing.check_fresh_processes(distribution, group, name)
        out.append(None)
    except AssertionError as error:
        out.append(str(error))
print(json.dumps(out))
'''
    good, hashed, seeded = json.loads(scratch.run(env, code).strip().splitlines()[-1])
    assert good is None
    assert 'gave other values in fresh processes' in hashed
    assert 'declaration digest depends on PYTHONHASHSEED' in seeded and 'PYTHONHASHSEED=0' in seeded


def test_plugins_check_runs_the_whole_kit(kit_env, capsys, tmp_path, monkeypatch):
    scratch, env = kit_env
    data = tmp_path / 'data'
    common = ('--root', str(ROOT), '--python', python(env), '--data-dir', str(data))
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(data))
    enable_directly(python(env), ['kit-good', 'kit-infinite'])
    code = cli_main.main(['plugins', 'check', 'kit-good', *common])
    out = capsys.readouterr().out
    assert code == 0, out
    for rule in ('declaration', 'values', 'calls', 'audit', 'processes', 'hash_seed'):
        assert f'  kit {rule}: ok' in out, out
    assert out.count('  PASS') == 3 and 'FAIL' not in out
    code = cli_main.main(['plugins', 'check', 'kit-infinite', *common])
    captured = capsys.readouterr()
    assert code == 1, captured.out
    assert '  kit values: FAIL' in captured.out and 'count: not finite' in captured.out
    assert captured.out.rstrip().endswith('FAIL')
    # A plugin's sys.exit(0) is its failure, which the command reports (review M4).
    enable_directly(python(env), ['kit-exits'])
    code = cli_main.main(['plugins', 'check', 'kit-exits', *common])
    captured = capsys.readouterr()
    assert code == 1, captured.out
    assert '  kit values: FAIL' in captured.out and 'compute() raised SystemExit: 0' in captured.out, captured.out
    # A format that reads and does not write passes on malformed input only, and its PASS line says so (review T11).
    enable_directly(python(env), ['kit-reads-only'])
    code = cli_main.main(['plugins', 'check', 'kit-reads-only', *common])
    captured = capsys.readouterr()
    assert code == 0, captured.out
    assert captured.out.rstrip().splitlines()[-1] == f'  PASS ({testing._READS_ONLY})', captured.out


def test_the_kit_runs_as_a_module_and_answers_on_its_descriptor(kit_env, tmp_path):
    """What ``plugins check`` starts: ``python -m eeglayoutlab.plugins.testing [--answer-fd N] DISTRIBUTION [GROUP
    NAME]``, its exit status 0 when every rule holds and 1 when one fails."""
    scratch, env = kit_env
    code = '''
import json, os, subprocess, sys
results = []
for arguments in (['kit-good', 'metrics', 'kit.metric'], ['kit-infinite'], ['kit-exits']):
    read, write = os.pipe()
    done = subprocess.run([sys.executable, '-m', 'eeglayoutlab.plugins.testing', '--answer-fd', str(write),
                           *arguments], pass_fds=(write,), capture_output=True, text=True, timeout=600)
    os.close(write)
    with os.fdopen(read, 'rb') as stream:
        answer = json.loads(stream.read().decode('utf-8'))
    results.append([done.returncode, answer, done.stdout])
print(json.dumps(results))
'''
    (good, good_answer, good_out), (bad, bad_answer, bad_out), (exits, exits_answer, exits_out) = json.loads(
        scratch.run(env, code).strip().splitlines()[-1])
    assert good == 0 and bad == 1
    assert good_answer['schema'] == 'eeglayoutlab-plugin-kit/1'
    [entry] = good_answer['entries']
    assert (entry['group'], entry['name'], entry['distribution']) == ('metrics', 'kit.metric', 'kit-good')
    assert [check['check'] for check in entry['checks']] == ['resolver', 'load', 'declaration', 'values', 'calls',
                                                             'audit', 'processes', 'hash_seed']
    assert all(check['passed'] for check in entry['checks'])
    [entry] = bad_answer['entries']
    assert [check['check'] for check in entry['checks'] if not check['passed']] == ['values']
    assert 'kit values: FAIL' in bad_out and 'kit.metric' not in bad_out
    # A plugin that calls sys.exit(0) does not end the kit, which says so and exits 1 (review M4).
    assert exits == 1 and 'kit values: FAIL' in exits_out and 'SystemExit' in exits_out, exits_out
    [entry] = exits_answer['entries']
    assert [check['check'] for check in entry['checks'] if not check['passed']] == ['values']
    assert 'note' not in good_answer['entries'][0] and good_out.rstrip().endswith('\n  PASS'), good_out


def test_check_distribution_fails_an_entry_the_distribution_does_not_have_as_the_kits_command_line_does(kit_env):
    """A name it does not have, or has in another group: the command line's answer is that error, exit status 2, and
    ``check_distribution`` raises it, having checked no entry (review T10)."""
    scratch, env = kit_env
    code = '''
import json, os, subprocess, sys
from eeglayoutlab.plugins import testing
results = []
for arguments in (['kit-good', 'metrics', 'kit.missing'], ['kit-good', 'noise_models', 'kit.metric']):
    read, write = os.pipe()
    done = subprocess.run([sys.executable, '-m', 'eeglayoutlab.plugins.testing', '--answer-fd', str(write),
                           *arguments], pass_fds=(write,), capture_output=True, text=True, timeout=600)
    os.close(write)
    with os.fdopen(read, 'rb') as stream:
        answer = json.loads(stream.read().decode('utf-8'))
    try:
        testing.check_distribution(*arguments)
        message = None
    except AssertionError as error:
        message = str(error)
    results.append([arguments, done.returncode, done.stdout, answer, message])
print(json.dumps(results))
'''
    for (distribution, group, name), status, out, answer, message in json.loads(
            scratch.run(env, code).strip().splitlines()[-1]):
        error = f'{distribution} has no installed entry point {name} of eeglayoutlab.{group} here'
        assert status == 2 and out == '', (status, out)
        assert answer == {'schema': 'eeglayoutlab-plugin-kit/1', 'entries': [], 'error': error}, answer
        assert message == error, message


def test_the_kit_says_a_reader_that_does_not_write_passed_on_malformed_input_only(kit_env):
    """Its PASS line, and the answer's ``note``, say so; the exit status is 0 as for any pass (review T11)."""
    scratch, env = kit_env
    code = '''
import json, os, subprocess, sys
read, write = os.pipe()
done = subprocess.run([sys.executable, '-m', 'eeglayoutlab.plugins.testing', '--answer-fd', str(write),
                       'kit-reads-only'], pass_fds=(write,), capture_output=True, text=True, timeout=600)
os.close(write)
with os.fdopen(read, 'rb') as stream:
    answer = json.loads(stream.read().decode('utf-8'))
print(json.dumps([done.returncode, answer, done.stdout]))
'''
    status, answer, out = json.loads(scratch.run(env, code).strip().splitlines()[-1])
    assert status == 0, out
    [entry] = answer['entries']
    assert entry['note'] == testing._READS_ONLY and all(check['passed'] for check in entry['checks']), entry
    assert 'kit values: ok: nothing but malformed input to read' in out, out
    assert out.rstrip().splitlines()[-1] == f'  PASS ({testing._READS_ONLY})', out


def _run_with(env: Path, code: str, environment: dict, *arguments: str, seconds: float = 900) -> str:
    """``code`` run by ``env``'s interpreter (not isolated: it reads ``PYTHON*`` variables) with ``environment``
    added to this process's, as ``Scratch`` runs (no ``PYTHONPATH``); its standard output."""
    base = {key: value for key, value in os.environ.items()
            if key not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'PYTHONSTARTUP', 'PYTHONHASHSEED')
            and not key.startswith(('PIP_', 'EEGLAYOUTLAB_CODE_TREE'))}
    done = subprocess.run([str(env / 'bin/python'), '-B', '-c', code, *arguments], capture_output=True, text=True,
                          env={**base, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1', **environment},
                          timeout=seconds)
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout


DISTRIBUTIONS = '''
import json, sys
from eeglayoutlab.plugins import testing
if len(sys.argv) > 2:
    testing._DISTRIBUTION_SECONDS = float(sys.argv[2])
out = {}
for distribution in json.loads(sys.argv[1]):
    try:
        testing.check_distribution(distribution)
        out[distribution] = None
    except AssertionError as error:
        out[distribution] = str(error)
print(json.dumps(out))
'''


def test_the_kit_compares_its_own_process_with_the_fresh_ones(kit_env):
    """The kit's process, here under PYTHONHASHSEED 7, gives the values and the declaration digest of the fresh
    processes (review L1, L6)."""
    scratch, env = kit_env
    found = json.loads(_run_with(env, DISTRIBUTIONS, {'PYTHONHASHSEED': '7'},
                                 json.dumps(['kit-here-seeded', 'kit-here-values'])).strip().splitlines()[-1])
    seeded, values = found['kit-here-seeded'], found['kit-here-values']
    assert _failed(seeded) == {'hash_seed'} and 'here (PYTHONHASHSEED=7)' in seeded, seeded
    assert _failed(values) == {'processes'} and 'than in this one' in values, values


def _pids(markers: Path) -> list[int]:
    return [int(pid) for path in markers.iterdir() for pid in path.read_text(encoding='utf-8').split()]


def _ended(markers: Path) -> list[int]:
    """The pids in ``markers`` that are still running, each then killed (nothing is left behind)."""
    running = [pid for pid in _pids(markers) if not gone(pid, 5.0)]
    for pid in running:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return running


def test_the_kit_ends_a_fresh_process_past_its_time_and_what_it_started(kit_env, tmp_path):
    """The fresh process of PYTHONHASHSEED 0 sleeps beside a child: within its 50 s the kit ends both, says so as
    ``processes``, and starts no other once its time is spent (review L2)."""
    scratch, env = kit_env
    markers = tmp_path / 'markers'
    markers.mkdir()
    try:
        found = json.loads(_run_with(env, DISTRIBUTIONS, {'KIT_MARKERS': str(markers)},
                                     json.dumps(['kit-slow-fresh']), '50').strip().splitlines()[-1])
    finally:
        left = _ended(markers)
    assert not left, f'left running: {left}'
    message = found['kit-slow-fresh']
    assert _failed(message) == {'processes', 'hash_seed'}, message
    assert "PYTHONHASHSEED=0: ran past" in message and "what was left of the kit's 50 s" in message, message
    assert "not started: no time was left of the kit's 50 s" in message, message
    assert [path.name.split('-')[0] for path in markers.iterdir()] == ['fresh'] and not left, left


def test_the_kit_ends_its_whole_process_group_past_the_whole_time(kit_env, tmp_path):
    """The kit's own process sleeps beside a child: past ``check_distribution``'s time both are ended (review L2)."""
    scratch, env = kit_env
    markers = tmp_path / 'markers'
    markers.mkdir()
    try:
        found = json.loads(_run_with(env, DISTRIBUTIONS, {'KIT_MARKERS': str(markers)},
                                     json.dumps(['kit-slow-kit']), '15').strip().splitlines()[-1])
    finally:
        left = _ended(markers)
    assert len(_pids(markers)) == 2 and not left, f'left running: {left}'
    assert found['kit-slow-kit'] == 'the kit ran past 15 s on kit-slow-kit'


KILLED = '''
import json, os, signal, subprocess, sys, time
markers = sys.argv[1]
read, write = os.pipe()
kit = subprocess.Popen([sys.executable, '-m', 'eeglayoutlab.plugins.testing', '--answer-fd', str(write),
                        'kit-slow-fresh'], pass_fds=(write,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       env={**os.environ, 'KIT_MARKERS': markers}, start_new_session=True)
os.close(write)
deadline = time.monotonic() + 300
while not os.listdir(markers) and time.monotonic() < deadline:
    time.sleep(0.2)
time.sleep(1.0)
os.killpg(kit.pid, signal.SIGKILL)
kit.wait()
os.close(read)
print(json.dumps(sorted(os.listdir(markers))))
'''


def test_a_fresh_process_ends_its_group_when_the_kit_is_killed(kit_env, tmp_path):
    """``plugins check`` ends the kit's session with ``SIGKILL``, which no handler sees: the fresh process under way,
    in a session of its own, notices and ends its group, its sleeping child too (review L2)."""
    scratch, env = kit_env
    markers = tmp_path / 'markers'
    markers.mkdir()
    try:
        found = json.loads(_run_with(env, KILLED, {}, str(markers)).strip().splitlines()[-1])
    finally:
        left = _ended(markers)
    assert len(found) == 1 and found[0].startswith('fresh-') and len(_pids(markers)) == 2, found
    assert not left, f'left running: {left}'


def test_plugins_check_reports_the_kits_verdict_or_why_it_gave_none(kit_env, capsys, tmp_path, monkeypatch):
    """Within ``KIT_SECONDS`` the kit's verdict names ``processes``; a kit that exits or runs past it gives no
    answer, and the command says the kit's (review L2, L6, W3). Nothing it started is left."""
    scratch, env = kit_env
    data, markers = tmp_path / 'data', tmp_path / 'markers'
    markers.mkdir()
    common = ('--root', str(ROOT), '--python', python(env), '--data-dir', str(data))
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(data))
    enable_directly(python(env), ['kit-slow-fresh', 'kit-slow-kit'])
    try:
        monkeypatch.setattr(extensions, 'KIT_SECONDS', 50.0)
        monkeypatch.setenv('KIT_MARKERS', str(markers))
        code = cli_main.main(['plugins', 'check', 'kit-slow-fresh', *common])
        out = capsys.readouterr().out
        assert code == 1 and '  kit processes: FAIL: a fresh process did not answer: PYTHONHASHSEED=0: ran past' \
            in out, out
        monkeypatch.setattr(extensions, 'KIT_SECONDS', 15.0)
        code = cli_main.main(['plugins', 'check', 'kit-slow-kit', *common])
        out = capsys.readouterr().out
        assert code == 1 and '  kit: gave no answer: timeout: the kit ran past 15 s' in out, out
        monkeypatch.delenv('KIT_MARKERS')
        monkeypatch.setenv('KIT_DIE', '1')
        code = cli_main.main(['plugins', 'check', 'kit-slow-kit', *common])
        out = capsys.readouterr().out
        assert code == 1 and '  kit: gave no answer: probe_failed: the kit exited with status 3 and no answer' \
            in out, out
    finally:
        left = _ended(markers)
    assert sorted(path.name.split('-')[0] for path in markers.iterdir()) == ['fresh', 'kit'] and not left, left


GARBLED = '''
import json, os, subprocess, sys
read, write = os.pipe()
module = subprocess.run([sys.executable, '-m', 'eeglayoutlab.plugins.testing', '--answer-fd', str(write),
                         'kit-garbled'], pass_fds=(write,), capture_output=True, timeout=600,
                        env={**os.environ, 'PYTHONIOENCODING': 'utf-8:strict'})
os.close(write)
with os.fdopen(read, 'rb') as stream:
    answer = stream.read()
checks = subprocess.run([sys.executable, '-c', sys.argv[1], json.dumps(['kit-garbled'])], capture_output=True,
                        timeout=900, env={**os.environ, 'PYTHONUTF8': '1'})
def text(data):
    return data.decode('utf-8', 'backslashreplace')
print(json.dumps([module.returncode, text(module.stdout), text(module.stderr)[-3000:], text(answer),
                  checks.returncode, text(checks.stdout), text(checks.stderr)[-3000:]]))
'''


def test_the_kit_prints_and_answers_what_a_plugin_says_escaped(kit_env):
    """A message with a lone surrogate, a terminal escape and a bidi override: the module prints it escaped as
    ``eeglayoutlab plugins`` prints, under a strict UTF-8 output, and answers; ``check_distribution`` reads it in
    UTF-8 mode (review L4)."""
    scratch, env = kit_env
    status, out, err, answer, checks_status, checks_out, checks_err = json.loads(
        _run_with(env, GARBLED, {}, DISTRIBUTIONS).strip().splitlines()[-1])
    assert status == 1 and '  kit values: FAIL' in out, (out, err)
    for escaped in ('\\udcff', '\\x1b[31mred', '\\u202etxt.exe'):
        assert escaped in out, out
    assert not {'\x1b', '\u202e'} & set(out), out
    [entry] = json.loads(answer)['entries']
    assert [check['check'] for check in entry['checks'] if not check['passed']] == ['values']
    assert checks_status == 0, checks_err
    message = json.loads(checks_out.strip().splitlines()[-1])['kit-garbled']
    assert _failed(message) == {'values'} and '\\x1b[31mred' in message and '\x1b' not in message, message


def test_a_fresh_process_that_imported_another_eeglayoutlab_says_so(capsys):
    request = {'distribution': 'none', 'group': 'metrics', 'name': 'none', 'package': '/elsewhere/eeglayoutlab/'
                                                                                      '__init__.py'}
    assert testing._child([json.dumps(request)]) == 1
    [line] = [line for line in capsys.readouterr().out.splitlines() if line.startswith(testing._CHILD)]
    error = json.loads(line[len(testing._CHILD):])['error']
    assert error.startswith(f'imported eeglayoutlab from {testing._package_file()}, not from /elsewhere/'), error


CLI = 'import sys\nfrom eeglayoutlab.cli.main import main\nsys.exit(main(sys.argv[1:]))\n'


def _linked(site: Path, name: str) -> None:
    """Links this interpreter's installed package ``name`` and its metadata into ``site``."""
    import importlib.metadata
    import importlib.util

    package = Path(next(iter(importlib.util.find_spec(name).submodule_search_locations)))
    found = importlib.metadata.distribution(name)
    metadata = next(file for file in found.files if file.name == 'METADATA').locate().parent
    for each in (package, Path(metadata)):
        (site / each.name).symlink_to(each, target_is_directory=True)


def test_the_kit_imports_the_services_eeglayoutlab_in_a_computing_interpreter_without_one(tmp_path):
    """A service whose eeglayoutlab is an installed package, and a computing interpreter with numpy and scipy and
    no eeglayoutlab (``EEG_COMPUTE_PYTHON``): the kit's process and its fresh processes import the service's, for
    ``plugins check`` and ``check_distribution`` alike (review M1)."""
    import shutil

    scratch = Scratch(tmp_path)
    service = tmp_path / 'service'
    scratch._python('-m', 'venv', '--without-pip', str(service))
    service_site = scratch.site(service)
    shutil.copytree(HOST_DIRECTORY / 'eeglayoutlab', service_site / 'eeglayoutlab',
                    ignore=shutil.ignore_patterns('__pycache__'))
    inherited = dict.fromkeys(os.path.realpath(entry) for entry in sys.path
                              if os.path.basename(entry) in ('site-packages', 'dist-packages') and os.path.isdir(entry))
    (service_site / '_inherit.pth').write_text(''.join(f'import site; site.addsitedir({entry!r})\n'
                                                       for entry in inherited), encoding='utf-8')
    compute = tmp_path / 'compute'
    scratch._python('-m', 'venv', '--without-pip', str(compute))
    for name in ('numpy', 'scipy', 'packaging'):
        _linked(scratch.site(compute), name)
    distribution(scratch.site(compute), 'kit-compute', '1.0', files={'kit_compute.py': _source(Metric)},
                 points={'metrics': {'kit.metric': 'kit_compute:Metric'}})
    data, root = tmp_path / 'data', tmp_path / 'root'
    root.mkdir()
    environment = {key: value for key, value in os.environ.items()
                   if key not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'PYTHONSTARTUP')
                   and not key.startswith(('PIP_', 'EEGLAYOUTLAB_'))}
    environment.update(EEGLAYOUTLAB_DATA_DIR=str(data), PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
    common = ['--root', str(root), '--python', str(compute / 'bin/python'), '--data-dir', str(data)]

    def run(python_path: Path, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(python_path), '-I', '-B', *arguments], capture_output=True, text=True,
                              env=environment, timeout=900)

    assert 'No module named' in run(compute / 'bin/python', '-c', 'import eeglayoutlab').stderr
    where = run(service / 'bin/python', '-c', 'import eeglayoutlab; print(eeglayoutlab.__file__)').stdout
    assert where.strip() == str(service_site / 'eeglayoutlab/__init__.py')
    done = run(service / 'bin/python', '-c', CLI, 'plugins', 'enable', 'kit-compute', *common)
    assert done.returncode == 0, done.stdout + done.stderr
    done = run(service / 'bin/python', '-c', CLI, 'plugins', 'check', 'kit-compute', *common)
    assert done.returncode == 0 and '  kit processes: ok' in done.stdout and '  kit hash_seed: ok' in done.stdout, \
        done.stdout + done.stderr
    code = (f'import sys\nsys.path.insert(0, {str(service_site)!r})\nfrom eeglayoutlab.plugins import testing\n'
            "testing.check_distribution('kit-compute')\nprint('passed', testing._package_file())\n")
    done = run(compute / 'bin/python', '-c', code)
    assert done.returncode == 0 and done.stdout.split() == ['passed', str(service_site / 'eeglayoutlab/__init__.py')], \
        done.stdout + done.stderr
