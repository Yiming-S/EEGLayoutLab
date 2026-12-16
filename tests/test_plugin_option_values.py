"""A plugin's option values as submitted reach the one check of options as they are (the adversarial round of plan
0006: T9, D1 and T36; ``adapters/extensions/options.py``, ``canonical_options``; contracts/api-formats.md, "Plugin
records": invalid options are refused before the request is queued, HTTP 400, exit status 2, ``ValueError``, with
``原因 <reason>``).

- The Python interface keeps a plugin's options as they were given until the plugin's declaration makes them
  canonical: an ``int`` that no double holds (``2**53 + 1``) is refused as ``unsafe_integer`` and one too large for a
  double (``10**400``) or NaN as ``not_finite``, as ``canonical_options`` refuses them, never rounded or written
  ``null`` first.
- An option's value of any other JSON type (``null``, a list, an object) is no malformed request: the service, the
  command line and the Python interface refuse it as invalid options (``options``, with the option's reason and
  name), like a string given for a number. Options that are not an object stay a selection of the wrong shape, and
  a stored record is read as before.

The plugins are installed in scratch environments only (``tests/plugins/metric_support.py``); nothing is computed, so
the checkout's bank is not needed.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

from eeglayoutlab import api
from eeglayoutlab.cli.english import english
from eeglayoutlab.jobs import design_result, extensions
from eeglayoutlab.jobs.design_result import DesignResultError, normalize_design_request
from eeglayoutlab.schemas import jsjson
from plugins import metric_support as ms
from plugins import noise_support as ns
from plugins.probe_support import Scratch

DESIGN = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'values',
          'xyz_mm': [[10.0 * index, 0.0, 50.0] for index in range(16)], 'region_indices': [0] * 8 + [1] * 8}


# --- The Python interface keeps the options as given (T9) ---------------------------------------------------------

def test_the_python_interface_keeps_a_plugins_options_as_given():
    unsafe, huge, nan = 2**53 + 1, 10**400, float('nan')
    request = api._design_request(DESIGN, noise_model={'kind': 'plugin', 'id': 'c.d', 'options': {'n': 2**53 + 3}},
                                  extension_metrics=[{'id': 'b.c', 'options': {'x': unsafe, 'y': huge, 'z': nan}},
                                                     {'id': 'a.b'}, {'id': 'e.f', 'options': [3]}])
    assert request['noise_model'] == {'kind': 'plugin', 'id': 'c.d', 'options': {'n': 2**53 + 3}}
    assert [item['id'] for item in request['extension_metrics']] == ['a.b', 'b.c', 'e.f']
    given = request['extension_metrics'][1]['options']
    assert type(given['x']) is int and given['x'] == unsafe and given['y'] == huge and given['z'] != given['z']
    assert request['extension_metrics'][0]['options'] == {} and request['extension_metrics'][2]['options'] == [3]
    # Everything else is as the command line writes it.
    assert jsjson.stringify({key: value for key, value in request.items()
                             if key not in ('noise_model', 'extension_metrics')}) == \
        jsjson.stringify({'action': 'evaluate', 'design': DESIGN, 'radius_mm': 6, 'seed': 42})


# --- A value of another JSON type is an invalid option, not a malformed request (D1, T36) -------------------------

@pytest.mark.parametrize('value', [None, [3], {}, {'a': 1}, '3', 3])
def test_a_submission_keeps_any_option_value_for_the_selection(value):
    raw = {'action': 'evaluate', 'design': DESIGN, 'radius_mm': 6, 'seed': 42,
           'noise_model': {'kind': 'plugin', 'id': 'c.d', 'options': {'rho': value}},
           'extension_metrics': [{'id': 'b.c', 'options': {'x': value}}, {'id': 'a.b', 'options': {'y': [value]}}]}
    request = normalize_design_request(raw)
    assert request['noise_model'] == {'kind': 'plugin', 'id': 'c.d', 'options': {'rho': value}}
    assert request['extension_metrics'] == [{'id': 'a.b', 'options': {'y': [value]}},
                                            {'id': 'b.c', 'options': {'x': value}}]


@pytest.mark.parametrize('stored', [False, True])
@pytest.mark.parametrize('noise, metrics, message', [
    ({'kind': 'plugin', 'id': 'c.d', 'options': [1]}, None, design_result.PLUGIN_NOISE_FORMAT),
    ({'kind': 'plugin', 'id': 'c.d', 'options': None}, None, design_result.PLUGIN_NOISE_FORMAT),
    (None, [{'id': 'b.c', 'options': None}], design_result.PLUGIN_METRICS_FORMAT),
    (None, [{'id': 'b.c', 'options': 'x'}], design_result.PLUGIN_METRICS_FORMAT),
])
def test_options_that_are_not_an_object_are_a_selection_of_the_wrong_shape(stored, noise, metrics, message):
    raw = {'action': 'evaluate', 'design': DESIGN, 'radius_mm': 6, 'seed': 42}
    if noise is not None:
        raw['noise_model'] = noise
    if metrics is not None:
        raw['extension_metrics'] = metrics
    with pytest.raises(DesignResultError) as refused:
        normalize_design_request(raw, plugins=stored)
    assert str(refused.value) == message


@pytest.mark.parametrize('noise, metrics, message', [
    ({'kind': 'plugin', 'id': 'c.d', 'options': {'rho': None}}, None, design_result.PLUGIN_NOISE_FORMAT),
    (None, [{'id': 'b.c', 'options': {'x': [3]}}], design_result.PLUGIN_METRICS_FORMAT),
    (None, [{'id': 'b.c', 'options': {'x': {}}}], design_result.PLUGIN_METRICS_FORMAT),
])
def test_a_stored_record_is_read_as_before(noise, metrics, message):
    raw = {'action': 'evaluate', 'design': DESIGN, 'radius_mm': 6, 'seed': 42}
    if noise is not None:
        raw['noise_model'] = noise
    if metrics is not None:
        raw['extension_metrics'] = metrics
    with pytest.raises(DesignResultError) as refused:
        normalize_design_request(raw, plugins=True)
    assert str(refused.value) == message


@pytest.fixture
def plugin_python(tmp_path, monkeypatch) -> str:
    ns.records_in_data_dir(monkeypatch)
    return ms.install(Scratch(tmp_path), tmp_path, with_noise=True)[1]


def _flags(raw: dict) -> list:
    flags = []
    model = raw.get('noise_model')
    if isinstance(model, dict) and model.get('kind') == 'plugin':
        flags += ['--noise-plugin', model['id'], '--noise-options', json.dumps(model['options'])]
    for item in raw.get('extension_metrics', ()):
        flags += ['--metric', item['id'], '--metric-options', item['id'], json.dumps(item['options'])]
    return flags


def _three_users(interpreter: str, raw: dict, root: Path, monkeypatch, capsys) -> list:
    """``(reason, detail)`` of the refusal of ``raw`` by the service (when the queue prepares it, and its public
    answer), the command line (exit status 2, nothing written) and the Python interface."""
    from eeglayoutlab.cli import run as cli_run, science
    from eeglayoutlab.server.routes.compute import public_failure

    found = []
    with pytest.raises(extensions.SelectionError) as refused:
        ns.service(interpreter, raw)
    status, message = public_failure(refused.value)
    assert status == 400 and f'原因 {refused.value.reason}' in message, message
    found.append((refused.value.reason, refused.value.detail))
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options_: ns.cli_environment(interpreter))
    design_file, out = root / 'design.json', root / 'out'
    design_file.write_text(json.dumps(raw['design']), encoding='utf-8')
    capsys.readouterr()
    assert science.run_science(['evaluate', '--design', str(design_file), *_flags(raw), '--out-dir', str(out)]) == 1
    err = capsys.readouterr().err
    # Printed in English (plan 0007, slice 4): the detail is the service's, as the app shows it in English.
    match = re.search(r'reason (\w+)(?:, (.*?))?, interpreter evaluation', err)
    assert match and sorted(path.name for path in out.iterdir()) == ['request.error.json'], err  # plan 0007, S4
    assert (match[2] or '') == english(refused.value.detail or ''), (match[2], refused.value.detail)
    found.append((match[1], refused.value.detail))
    (answer,) = ns.api(interpreter, [ns.api_keywords(raw)])
    assert answer['error'] == 'PluginSelectionError', answer
    found.append((answer['reason'], answer['detail']))
    return found


@pytest.mark.parametrize('selected, expected', [
    ({'metrics': [('s8.spread', {'scale': None})]}, ('options', 'type scale')),
    ({'metrics': [('s8.spread', {'scale': [3]})]}, ('options', 'type scale')),
    ({'metrics': [('s8.spread', {'scale': {}})]}, ('options', 'type scale')),
    ({'metrics': [], 'noise': ('s7.exponential', {'rho': None})}, ('options', 'type rho')),
])
def test_an_option_value_of_another_json_type_is_refused_as_invalid_options_by_the_three_users(
        plugin_python, tmp_path, monkeypatch, capsys, selected, expected):
    noise, noise_options = selected.get('noise', (None, None))
    raw = ms.request(DESIGN, selected['metrics'], noise, noise_options)
    if not selected['metrics']:
        del raw['extension_metrics']
    assert _three_users(plugin_python, raw, tmp_path, monkeypatch, capsys) == [expected] * 3


def test_the_python_interface_refuses_what_the_check_of_options_refuses(plugin_python):
    """``s8.spread``'s ``scale`` is a number from 0 to 100: the reason is ``canonical_options``' for the value given,
    never for a value rounded or written as JSON first."""
    values = {2**53: 'maximum', 2**53 + 1: 'unsafe_integer', 2**53 + 2: 'maximum', 2**53 + 3: 'unsafe_integer',
              -(2**53 + 1): 'unsafe_integer', 10**400: 'not_finite', -10**400: 'not_finite'}
    calls = [{**ns.api_keywords(ms.request(DESIGN, [('s8.spread', {'scale': value})]))} for value in values]
    calls.append({**ns.api_keywords(ms.request(DESIGN, [('s8.spread', {'scale': float('nan')})]))})
    answers = ns.api(plugin_python, calls)
    expected = [*values.values(), 'not_finite']
    assert [(answer.get('error'), answer.get('reason'), answer.get('detail')) for answer in answers] == [
        ('PluginSelectionError', 'options', f'{code} scale') for code in expected]
