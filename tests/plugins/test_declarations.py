"""A plugin's declarations, checked per group (plan 0006, slice 2; ``eeglayoutlab.adapters.extensions.options``).

- A class of each group, written as an author writes one (plain class attributes, dictionaries and tuples), gives its
  declaration: the options in name order with their canonical defaults, the normalized document and its canonical
  text. A plugin may keep anything of its own under other names, ``options`` among them.
- Each group's own members are checked: a noise model's ``calibration``, a metric's ``outputs``, a format's
  ``suffixes``; a format's ``read`` and ``write`` say which methods it has, and a format that has neither is refused,
  as is one that only inherits the protocols' empty methods.
- A noise model or a metric without a method of its protocol is refused, and a member declared as a property is no
  value.
- ``capabilities`` may narrow the group's bounds and never widen them; a format has none.
- An option with ``x-decimals`` declares bounds that keep its rule exact; a string option may label its values.
- A declaration over the size limit is refused; a checked declaration is read-only.

The corpus holds the cases of the document itself, in Python and TypeScript alike (test_options_corpus.py).
"""
from __future__ import annotations

import copy
import dataclasses
import math
import types

import pytest

from eeglayoutlab.adapters.extensions import options as extension_options
from eeglayoutlab.adapters.extensions.options import (BOUNDS, DeclarationError, check_declaration, declaration_document,
                                                       declare)
from eeglayoutlab.plugins import CoordinateReader, CoordinateWriter, LayoutMetric, NoiseModel, PluginOptionError
from eeglayoutlab.schemas import jsjson

API = '>=1.0.0,<2.0.0'


class Exponential:
    """A noise model as its author writes it."""
    api = API
    label = {'en': 'Exponential noise', 'zh-CN': '指数相关噪声'}
    description = {'en': 'Noise correlated by distance.'}
    option_schema = {
        'type': 'object', 'additionalProperties': False,
        'properties': {
            'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.95, 'x-decimals': 2, 'default': 0.5,
                    'x-label': {'en': 'Correlated fraction', 'zh-CN': '相关比例'}},
            'length_mm': {'type': 'number', 'minimum': 1, 'maximum': 100, 'x-decimals': 1, 'x-unit': 'mm',
                          'default': 20, 'x-label': {'en': 'Correlation length'}},
            'terms': {'type': 'integer', 'minimum': 1, 'maximum': 4, 'default': 2.0, 'x-label': {'en': 'Terms'}},
        },
    }
    capabilities: dict = {}
    calibration = 'marginal'

    def __init__(self, options):
        if options['rho'] > 0.9 and options['length_mm'] > 90:
            raise PluginOptionError('too smooth')
        self.options = options

    def covariance(self, scene):
        raise NotImplementedError

    def describe(self):
        return {'model': 'exponential'}


class Spacing:
    """A metric with two outputs and options of the other types."""
    api = API
    label = {'en': 'Electrode spacing'}
    description = {'en': 'Nearest-neighbour spacing.', 'zh-CN': '最近邻间距。'}
    option_schema = types.MappingProxyType({
        'type': 'object', 'additionalProperties': False,
        'properties': {
            'mode': {'type': 'string', 'enum': ('chord', 'geodesic'), 'default': 'chord',
                     'x-label': {'en': 'Distance'}},
            'exclude_reference': {'type': 'boolean', 'default': False, 'x-label': {'en': 'Exclude the reference'}},
        },
    })
    capabilities = {'electrodes': {'minimum': 16}}
    outputs = {
        'min_mm': {'label': {'en': 'Smallest spacing'}, 'unit': 'mm', 'direction': 'max'},
        'mean_mm': {'label': {'en': 'Mean spacing', 'zh-CN': '平均间距'}, 'unit': 'mm', 'direction': 'none'},
    }

    def __init__(self, options):
        self.options = options

    def compute(self, layout):
        raise NotImplementedError

    def describe(self):
        return {}


class Landmarks:
    """A format that reads and writes, with no option."""
    api = API
    label = {'en': 'Landmarks'}
    description = {'en': 'Named points with three landmarks.'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {}}
    capabilities: dict = {}
    suffixes = ('.bvef', '_electrodes.tsv')

    def __init__(self, options):
        self.options = options

    def read(self, files):
        raise NotImplementedError

    def write(self, design):
        raise NotImplementedError


def _class(base: type, **members) -> type:
    """``base`` with ``members`` replaced; a member given as ``None`` is removed."""
    namespace = {key: value for key, value in vars(base).items() if not key.startswith('__') or key == '__init__'}
    namespace.update(members)
    return type(base.__name__, (), {key: value for key, value in namespace.items() if value is not None})


def _refused(code: str, at: str, call, *args) -> DeclarationError:
    with pytest.raises(DeclarationError) as raised:
        call(*args)
    assert (raised.value.code, raised.value.at) == (code, at), raised.value
    assert isinstance(raised.value, ValueError) and not isinstance(raised.value, PluginOptionError)
    return raised.value


def test_a_noise_model_gives_its_options_in_name_order_with_canonical_defaults():
    declaration = declare(Exponential, 'noise_models', 'example.exponential')
    assert (declaration.group, declaration.name) == ('noise_models', 'example.exponential')
    assert [spec.name for spec in declaration.options] == ['length_mm', 'rho', 'terms']
    length, rho, terms = declaration.options
    assert (length.type, length.default, length.minimum, length.maximum, length.decimals, length.unit) == \
           ('number', 20.0, 1.0, 100.0, 1, 'mm')
    assert type(length.default) is float and type(terms.default) is int and terms.default == 2
    assert dict(rho.label) == {'en': 'Correlated fraction', 'zh-CN': '相关比例'} and rho.description is None
    assert dict(declaration.defaults) == {'length_mm': 20.0, 'rho': 0.5, 'terms': 2}
    # The document: every object's keys in order, the bounds of the group filled in, the declared values normalized.
    document = declaration.document
    assert list(document) == ['api', 'calibration', 'capabilities', 'description', 'label', 'option_schema']
    assert jsjson.stringify(extension_options._sorted(document)) == declaration.text
    assert declaration.text.startswith('{"api":">=1.0.0,<2.0.0","calibration":"marginal","capabilities":{"actions":'
                                       '["evaluate"],"electrodes":{"maximum":64,"minimum":8},"heads":["ernie"]},')
    assert '"terms":{"default":2,"maximum":4,"minimum":1,"type":"integer","x-label":{"en":"Terms"}}' in declaration.text
    # The class is untouched, and its constructor takes the canonical options.
    assert Exponential.option_schema['properties']['terms']['default'] == 2.0
    assert Exponential(declaration.defaults).options['terms'] == 2


def test_a_plugin_keeps_what_it_likes_under_other_names():
    """``options`` is no declaration: a plugin may keep anything under it, and without ``option_schema`` it declares
    no options and is refused."""
    keeps = _class(Exponential, options={'anything': 1}, cache=[])
    assert declare(keeps, 'noise_models', 'example.keeps').text == \
           declare(Exponential, 'noise_models', 'example.keeps').text
    _refused('missing', 'option_schema', declare, _class(Exponential, option_schema=None, options={}),
             'noise_models', 'example.old')


def test_a_metric_declares_its_outputs():
    declaration = declare(Spacing, 'metrics', 'example.spacing')
    assert list(declaration.document['outputs']) == ['mean_mm', 'min_mm']
    assert dict(declaration.document['outputs']['min_mm']) == {
        'direction': 'max', 'label': types.MappingProxyType({'en': 'Smallest spacing'}), 'unit': 'mm'}
    assert dict(declaration.document['capabilities']['electrodes']) == {'maximum': 64, 'minimum': 16}
    assert [(spec.name, spec.default, spec.enum) for spec in declaration.options] == [
        ('exclude_reference', False, None), ('mode', 'chord', ('chord', 'geodesic'))]
    for outputs, code, at in (
            ({}, 'outputs', 'outputs'),
            ({'Mean': Spacing.outputs['min_mm']}, 'output_name', 'outputs.Mean'),
            ({'mean_mm': {'label': {'en': 'Mean'}, 'unit': 'mm'}}, 'missing', 'outputs.mean_mm.direction'),
            ({'mean_mm': {'label': {'en': 'Mean'}, 'unit': 'mm', 'direction': 'higher'}}, 'direction',
             'outputs.mean_mm.direction'),
            ({'mean_mm': {'label': {'en': 'Mean'}, 'unit': 'mm', 'direction': 'max', 'scale': 1}}, 'output',
             'outputs.mean_mm.scale'),
    ):
        _refused(code, at, declare, _class(Spacing, outputs=outputs), 'metrics', 'example.spacing')
    _refused('method', 'compute', declare, _class(Spacing, compute=None), 'metrics', 'example.spacing')
    _refused('missing', 'outputs', declare, _class(Spacing, outputs=None), 'metrics', 'example.spacing')


def test_a_noise_model_declares_its_calibration_and_its_methods():
    for calibration in ('marginal', 'contrast_power', 'changes_power'):
        declaration = declare(_class(Exponential, calibration=calibration), 'noise_models', 'example.noise')
        assert declaration.document['calibration'] == calibration
    for calibration in ('Marginal', 'relative', '', 1, None):
        if calibration is None:
            _refused('missing', 'calibration', declare, _class(Exponential, calibration=None), 'noise_models', 'a.b')
        else:
            _refused('calibration', 'calibration', declare, _class(Exponential, calibration=calibration),
                     'noise_models', 'a.b')
    _refused('method', 'covariance', declare, _class(Exponential, covariance=None), 'noise_models', 'a.b')
    _refused('method', 'describe', declare, _class(Exponential, describe='a description'), 'noise_models', 'a.b')


def test_a_format_reads_writes_or_both_and_one_that_does_neither_is_refused():
    both = declare(Landmarks, 'coordinate_formats', 'example.landmarks')
    assert (both.document['read'], both.document['write'], both.document['suffixes']) == \
           (True, True, ('.bvef', '_electrodes.tsv'))
    reader = declare(_class(Landmarks, write=None), 'coordinate_formats', 'example.reader')
    writer = declare(_class(Landmarks, read=None), 'coordinate_formats', 'example.writer')
    assert (reader.document['read'], reader.document['write']) == (True, False)
    assert (writer.document['read'], writer.document['write']) == (False, True)
    _refused('reader_or_writer', '', declare, _class(Landmarks, read=None, write=None), 'coordinate_formats', 'a.b')
    _refused('reader_or_writer', '', declare, _class(Landmarks, read=None, write='not a method'),
             'coordinate_formats', 'a.b')
    for suffixes, at in ((('.BVEF',), 'suffixes.0'), (('.bvef', '.bvef'), 'suffixes.1'), ((), 'suffixes'),
                         ('.bvef', 'suffixes'), (('bvef',), 'suffixes.0')):
        _refused('suffixes', at, declare, _class(Landmarks, suffixes=suffixes), 'coordinate_formats', 'a.b')


def test_a_method_inherited_from_a_protocol_is_none_of_the_plugins():
    """A class that subclasses a protocol inherits its empty methods (eeglayoutlab.plugins, "A plugin class"): they
    are not the plugin's. A format that subclasses both halves and has one reads or writes by that one."""
    members = {key: value for key, value in vars(Landmarks).items() if key in ('api', 'label', 'description',
                                                                               'option_schema', 'capabilities',
                                                                               'suffixes')}
    both_halves = type('BothHalves', (CoordinateReader, CoordinateWriter), dict(members))
    _refused('reader_or_writer', '', declare, both_halves, 'coordinate_formats', 'example.empty')
    reads = type('Reads', (CoordinateReader, CoordinateWriter), {**members, 'read': lambda self, files: None})
    assert dict(declaration_document(reads, 'coordinate_formats'))['write'] is False
    assert declare(reads, 'coordinate_formats', 'example.reads').document['read'] is True
    noise = {key: value for key, value in vars(Exponential).items() if key in ('api', 'label', 'description',
                                                                               'option_schema', 'capabilities',
                                                                               'calibration', 'covariance')}
    _refused('method', 'describe', declare, type('Silent', (NoiseModel,), noise), 'noise_models', 'example.silent')
    described = type('Described', (NoiseModel,), {**noise, 'describe': lambda self: {}})
    assert declare(described, 'noise_models', 'example.described').name == 'example.described'
    # A declaration left to the protocol's property is no value: the member is missing.
    metric = {key: value for key, value in vars(Spacing).items() if key in ('api', 'description', 'option_schema',
                                                                             'capabilities', 'outputs', 'compute',
                                                                             'describe')}
    _refused('missing', 'label', declare, type('Unlabelled', (LayoutMetric,), metric), 'metrics', 'example.unlabelled')
    _refused('missing', 'api', declare, _class(Spacing, api=property(lambda self: API)), 'metrics', 'a.b')


@pytest.mark.parametrize('group', ['noise_models', 'metrics'])
def test_capabilities_narrow_the_bounds_of_the_group_and_never_widen_them(group):
    plugin = Exponential if group == 'noise_models' else Spacing
    assert dict(BOUNDS[group]) == {'actions': ('evaluate',), 'electrodes': {'minimum': 8, 'maximum': 64},
                                   'heads': ('ernie',)}
    for capabilities, expected in (
            ({}, {'actions': ('evaluate',), 'electrodes': {'maximum': 64, 'minimum': 8}, 'heads': ('ernie',)}),
            ({'actions': ['evaluate'], 'heads': ('ernie',)},
             {'actions': ('evaluate',), 'electrodes': {'maximum': 64, 'minimum': 8}, 'heads': ('ernie',)}),
            ({'electrodes': {'minimum': 64}}, {'actions': ('evaluate',), 'electrodes': {'maximum': 64, 'minimum': 64},
                                               'heads': ('ernie',)}),
            ({'electrodes': {'minimum': 8.0, 'maximum': 32}},
             {'actions': ('evaluate',), 'electrodes': {'maximum': 32, 'minimum': 8}, 'heads': ('ernie',)}),
    ):
        declared = declare(_class(plugin, capabilities=capabilities), group, 'example.narrow').document['capabilities']
        assert {key: dict(value) if isinstance(value, types.MappingProxyType) else value
                for key, value in declared.items()} == expected
    for capabilities, at in (
            ({'actions': ['evaluate', 'search']}, 'capabilities.actions.1'),
            ({'actions': ['perturb']}, 'capabilities.actions.0'),
            ({'heads': ['ernie', 'personal']}, 'capabilities.heads.1'),
            ({'electrodes': {'maximum': 128}}, 'capabilities.electrodes.maximum'),
            ({'electrodes': {'minimum': 4}}, 'capabilities.electrodes.minimum'),
            ({'electrodes': {'minimum': 0, 'maximum': 256}}, 'capabilities.electrodes.minimum'),
    ):
        _refused('capability_widens', at, declare, _class(plugin, capabilities=capabilities), group, 'example.wide')
    for capabilities, at in (
            ({'robustness': True}, 'capabilities.robustness'),
            ({'actions': []}, 'capabilities.actions'),
            ({'electrodes': {'minimum': 32, 'maximum': 16}}, 'capabilities.electrodes'),
            ({'electrodes': {'minimum': True}}, 'capabilities.electrodes.minimum'),
            ([], 'capabilities'),
    ):
        _refused('capabilities', at, declare, _class(plugin, capabilities=capabilities), group, 'example.odd')
    _refused('missing', 'capabilities', declare, _class(plugin, capabilities=None), group, 'example.none')


def test_a_format_has_no_capability_to_narrow():
    assert dict(BOUNDS['coordinate_formats']) == {}
    assert dict(declare(Landmarks, 'coordinate_formats', 'example.f').document['capabilities']) == {}
    for capabilities, at in (({'electrodes': {'minimum': 8}}, 'capabilities.electrodes'),
                             ({'actions': ['read']}, 'capabilities.actions')):
        _refused('capabilities', at, declare, _class(Landmarks, capabilities=capabilities), 'coordinate_formats',
                 'example.f')


def _one_option(base: type, option: dict) -> type:
    return _class(base, option_schema={'type': 'object', 'additionalProperties': False, 'properties': option})


def test_an_option_with_decimals_has_bounds_that_keep_its_rule_exact():
    """``Math.round(value * 10**d) / 10**d === value`` is exact while ``|value| * 10**d <= 2**51``, so the bounds of
    an option with ``x-decimals`` are required and lie within that range, multiplied as doubles."""
    assert extension_options.LIMITS['decimals_range'] == 2**51

    def rate(**keywords) -> type:
        return _one_option(Exponential, {'rate': {'type': 'number', 'x-decimals': 12, 'default': 0,
                                                  'x-label': {'en': 'Rate'}, **keywords}})
    edge = 2**51 / 10**12
    assert edge == 2251.799813685248 and edge * 1e12 == 2.0**51
    [declared] = declare(rate(minimum=-edge, maximum=edge), 'noise_models', 'a.b').options
    assert (declared.minimum, declared.maximum, declared.decimals) == (-edge, edge, 12)
    for keywords in ({'minimum': 0, 'maximum': math.nextafter(edge, math.inf)}, {'minimum': -2251.8, 'maximum': 0},
                     {'minimum': 0, 'maximum': 4105.81}, {'minimum': 0, 'maximum': 1e21}):
        _refused('decimals', 'option_schema.properties.rate.x-decimals', declare, rate(**keywords), 'noise_models',
                 'a.b')
    _refused('missing', 'option_schema.properties.rate.minimum', declare, rate(maximum=1), 'noise_models', 'a.b')
    _refused('missing', 'option_schema.properties.rate.maximum', declare, rate(minimum=0), 'noise_models', 'a.b')
    _refused('bound', 'option_schema.properties.rate.maximum', declare,
             rate(minimum=0, maximum=0.1 + 0.2), 'noise_models', 'a.b')
    # Without x-decimals a number needs no bounds.
    assert declare(_one_option(Exponential, {'rate': {'type': 'number', 'default': 0, 'x-label': {'en': 'Rate'}}}),
                   'noise_models', 'a.b').options[0].maximum is None


def test_a_string_option_may_label_its_values():
    """``x-enum-labels`` gives each value of a string's ``enum`` a label, what a form shows for the value."""
    pair = chr(0xD83D) + chr(0xDE00)  # a surrogate pair held as two characters: the value JavaScript reads, 😀
    assert len(pair) == 2
    labels = {'geodesic': {'en': 'Along the scalp', 'zh-CN': '沿头皮'}, 'chord': {'en': 'Chord'},
              pair: {'en': 'Smile'}}

    def mode(given) -> type:
        return _one_option(Spacing, {'mode': {'type': 'string', 'enum': ('chord', 'geodesic', '😀'),
                                              'default': 'chord', 'x-label': {'en': 'Distance'},
                                              'x-enum-labels': given}})
    declaration = declare(mode(labels), 'metrics', 'example.labelled')
    [option] = declaration.options
    assert option.enum == ('chord', 'geodesic', '😀') and list(option.enum_labels) == ['chord', 'geodesic', '😀']
    assert dict(option.enum_labels['geodesic']) == {'en': 'Along the scalp', 'zh-CN': '沿头皮'}
    assert '"x-enum-labels":{"chord":{"en":"Chord"},"geodesic":{"en":"Along the scalp","zh-CN":"沿头皮"},' \
           '"😀":{"en":"Smile"}}' in declaration.text
    with pytest.raises(TypeError):
        option.enum_labels['chord'] = {'en': 'Changed'}  # type: ignore[index]
    with pytest.raises(TypeError):
        option.enum_labels['chord']['en'] = 'Changed'  # type: ignore[index]
    assert declare(Spacing, 'metrics', 'example.spacing').options[1].enum_labels is None
    at = 'option_schema.properties.mode.x-enum-labels'
    for given, code, where in (
            ({**labels, '😀': {'en': 'Again'}}, 'enum_labels', f'{at}.😀'),  # one value twice
            ({**labels, 'arc': {'en': 'Arc'}}, 'enum_labels', f'{at}.arc'),
            ({'chord': {'en': 'Chord'}}, 'enum_labels', f'{at}.geodesic'),
            ({**labels, 1: {'en': 'One'}}, 'enum_labels', at),
            ((('chord', {'en': 'Chord'}),), 'enum_labels', at),
            ({**labels, 'chord': {'en': 'Chord', 'de': 'Sehne'}}, 'language', f'{at}.chord.de'),
            ({**labels, 'chord': {'en': 'c' * 81}}, 'text_length', f'{at}.chord.en'),
    ):
        _refused(code, where, declare, mode(given), 'metrics', 'a.b')
    _refused('keyword', 'option_schema.properties.flag.x-enum-labels', declare, _one_option(Spacing, {'flag': {
        'type': 'boolean', 'default': False, 'x-label': {'en': 'Flag'}, 'x-enum-labels': {}}}), 'metrics', 'a.b')


def test_the_group_the_name_and_the_class_are_checked_first():
    _refused('group', 'group', declare, Exponential, 'eeglayoutlab.noise_models', 'example.exponential')
    _refused('group', 'group', check_declaration, 'filters', 'example.exponential', {})
    for name in ('exponential', 'Example.exponential', 'example..x', 'example.my-noise', 'a' * 32 + '.' + 'b' * 32,
                 None, b'example.exponential'):
        _refused('name', 'name', declare, Exponential, 'noise_models', name)
    assert declare(Exponential, 'noise_models', 'a' * 31 + '.' + 'b' * 32).name == 'a' * 31 + '.' + 'b' * 32
    instance = Exponential(declare(Exponential, 'noise_models', 'example.e').defaults)
    _refused('declaration', '', declare, instance, 'noise_models', 'example.instance')
    _refused('declaration', '', check_declaration, 'noise_models', 'example.list', [])


def _oversized(units: int) -> dict:
    """16 string options of 32 values of ``units`` characters (webapp/scripts/check-plugin-options.mjs builds the
    same)."""
    properties = {}
    for index in range(16):
        values = [f'{value:02d}' + 'x' * (units - 2) for value in range(32)]
        properties[f'option_{index:02d}'] = {'type': 'string', 'enum': values, 'default': values[0],
                                             'x-label': {'en': 'Option'}}
    return {'api': API, 'label': {'en': 'Large'}, 'description': {'en': 'Large.'},
            'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': properties},
            'capabilities': {}, 'calibration': 'marginal'}


def test_a_declaration_over_the_size_limit_is_refused():
    assert extension_options.LIMITS['declaration_units'] == 32768
    _refused('size', '', check_declaration, 'noise_models', 'example.large', _oversized(64))
    under = check_declaration('noise_models', 'example.large', _oversized(56))
    assert 32768 - 500 < len(under.text) <= 32768


def test_a_declaration_is_read_only():
    declaration = declare(Spacing, 'metrics', 'example.spacing')
    with pytest.raises(dataclasses.FrozenInstanceError):
        declaration.text = '{}'  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        declaration.options[0].default = True  # type: ignore[misc]
    with pytest.raises(TypeError):
        declaration.document['api'] = '>=0.0.0'  # type: ignore[index]
    with pytest.raises(TypeError):
        declaration.document['outputs']['mean_mm']['label']['en'] = 'Changed'  # type: ignore[index]
    assert isinstance(declaration.document['option_schema']['properties']['mode']['enum'], tuple)
    assert isinstance(declaration.options[1].label, types.MappingProxyType)
    # Changing the class afterwards changes nothing declared.
    plugin = _class(Spacing, outputs=copy.deepcopy(Spacing.outputs))
    declared = declare(plugin, 'metrics', 'example.spacing')
    plugin.outputs['mean_mm']['unit'] = 'cm'
    assert declared.document['outputs']['mean_mm']['unit'] == 'mm'


def test_a_range_without_this_interface_is_refused_with_the_range_to_declare_but_read_in_a_stored_record():
    """Plan 0007, Q7 and Q13: at 1.0.0 a plugin that declares 0.5's range, ``>=0.1.0,<0.2.0``, is refused
    ``api_incompatible``, and the message names the range to declare; the declaration a 0.5 record stored is read
    (``stored``), its range in the grammar but not checked against this interface, and a range outside the grammar is
    refused there as anywhere."""
    assert (extension_options.API_VERSION, extension_options.API_RANGE) == ('1.0.0', '>=1.0.0,<2.0.0')
    document = declaration_document(Exponential, 'noise_models')
    old = {**document, 'api': '>=0.1.0,<0.2.0'}
    with pytest.raises(DeclarationError) as refused:
        check_declaration('noise_models', 'example.exponential', old)
    assert (refused.value.code, refused.value.at) == ('api_incompatible', 'api')
    assert str(refused.value) == ('api >=0.1.0,<0.2.0 does not accept this interface, 1.0.0: a plugin for it declares '
                                  'api = ">=1.0.0,<2.0.0" (api_incompatible, at api)')
    stored = check_declaration('noise_models', 'example.exponential', old, stored=True)
    assert stored.document['api'] == '>=0.1.0,<0.2.0'
    assert stored.text == check_declaration('noise_models', 'example.exponential', document).text.replace(
        '>=1.0.0,<2.0.0', '>=0.1.0,<0.2.0')
    for broken in ('>=0.1', '~=0.1.0', '>=0.1.0,'):
        with pytest.raises(DeclarationError) as refused:
            check_declaration('noise_models', 'example.exponential', {**document, 'api': broken}, stored=True)
        assert refused.value.code == 'api'
