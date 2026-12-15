"""``eeglayoutlab evaluate`` with a noise-model plugin (plan 0006, slice 7): ``--noise-plugin NAME`` and
``--noise-options JSON``.

- The flags build the request ``{"kind": "plugin", "id": NAME, "options": {...}}`` (options as given, ``{}`` when
  none are; the selection makes them canonical, as for the service and the Python interface); ``--noise-options``
  without ``--noise-plugin``, with ``--noise``, or not one JSON object is refused (exit status 2).
- In an environment that has the plugin installed and enabled, the run writes the record of ``design-evaluation/3``,
  whose identity names the plugin; run again, it is the same, number for number.
- A plugin that fails in the worker fails the run with its reason, and writes nothing; its own words are on the
  standard error only as the worker's diagnostics.

The plugins are installed in scratch environments only (``tests/plugins/noise_support.py``).
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.cli import run as cli_run, science  # noqa: E402
from eeglayoutlab.jobs.design_result import validate_design_result  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402

from plugins import noise_support as ns  # noqa: E402
from plugins.probe_support import Scratch  # noqa: E402


@pytest.mark.parametrize('options, expected', [
    ({'noise-plugin': 'a.b'}, {'kind': 'plugin', 'id': 'a.b', 'options': {}}),
    ({'noise-plugin': 'a.b', 'noise-options': '{"rho": 0.5, "length_mm": 2e1}'},
     {'kind': 'plugin', 'id': 'a.b', 'options': {'rho': 0.5, 'length_mm': 20}}),
])
def test_the_flags_build_the_request(options, expected, tmp_path):
    design = tmp_path / 'design.json'
    design.write_text(json.dumps({'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm',
                                  'unit': 'mm', 'name': 'd', 'xyz_mm': [[float(i), 0.0, 50.0] for i in range(16)],
                                  'region_indices': [0] * 8 + [1] * 8}), encoding='utf-8')
    request = cli_run.request_from_options({'design': str(design), **options})
    assert jsjson.stringify(request['noise_model']) == jsjson.stringify(expected)


@pytest.mark.parametrize('options, message', [
    ({'noise-options': '{}'}, '--noise-options needs --noise-plugin'),
    ({'noise': 'iid', 'noise-plugin': 'a.b'}, '--noise and --noise-plugin are exclusive'),
    ({'noise-plugin': 'a.b', 'noise-options': '[1]'}, '--noise-options must be one JSON object'),
    ({'noise-plugin': 'a.b', 'noise-options': '{'}, '--noise-options must be one JSON object'),
])
def test_the_flags_are_refused_together_or_malformed(options, message, tmp_path, capsys):
    design = tmp_path / 'design.json'
    design.write_text('{}', encoding='utf-8')
    argv = ['evaluate', '--design', str(design), '--out-dir', str(tmp_path / 'out')]
    for name, value in options.items():
        argv += [f'--{name}', value]
    assert science.run_science(argv) == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / 'out').exists()


def test_the_help_names_the_flags():
    assert '--noise-plugin NAME [--noise-options JSON]' in science.HELP


@pytest.fixture
def plugin_python(tmp_path, monkeypatch):
    ns.records_in_data_dir(monkeypatch)
    _, python = ns.install(Scratch(tmp_path), tmp_path)
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options: ns.cli_environment(python))
    return python


def _evaluate(tmp_path: Path, plugin: str, options: str, out: str) -> int:
    design = tmp_path / 'design.json'
    if not design.exists():
        design.write_text(json.dumps(ns.bank_design()), encoding='utf-8')
    return science.run_science(['evaluate', '--design', str(design), '--noise-plugin', plugin,
                                '--noise-options', options, '--out-dir', str(tmp_path / out)])


@ns.REAL_BANK
def test_evaluate_with_a_plugin_writes_its_record(plugin_python, tmp_path, capsys):
    assert _evaluate(tmp_path, 's7.exponential', '{"length_mm": 30}', 'out') == 0
    written = sorted(path.name for path in (tmp_path / 'out').iterdir())
    record = jsjson.parse((tmp_path / 'out/request.result.json').read_text(encoding='utf-8'))
    assert record['identity']['schema'] == 'design-evaluation-cache/3'
    assert list(record['identity'])[-1] == 'extensions'
    entry = record['identity']['extensions']['noise_models:s7.exponential']
    assert (entry['distribution'], entry['version'], entry['entry_point']) == ('s7-noise', '0.1.0',
                                                                             's7noise:Exponential')
    result = record['result']
    assert result['schema'] == 'design-evaluation/3'
    assert record['request']['noise_model'] == {'kind': 'plugin', 'id': 's7.exponential',
                                                'options': {'length_mm': 30, 'rho': 0.5}}
    validate_design_result(result, record['request'])
    # Again, with the options in another order and the default written: the same request, key and numbers.
    assert _evaluate(tmp_path, 's7.exponential', '{"rho": 0.5, "length_mm": 30.0}', 'again') == 0
    assert sorted(path.name for path in (tmp_path / 'again').iterdir()) == written
    again = jsjson.parse((tmp_path / 'again/request.result.json').read_text(encoding='utf-8'))
    assert (again['key'], again['identity'], again['request']) == (record['key'], record['identity'],
                                                                   record['request'])
    assert jsjson.stringify({**again['result'], 'elapsed_seconds': 0}) == \
        jsjson.stringify({**result, 'elapsed_seconds': 0})


@ns.REAL_BANK
@pytest.mark.parametrize('plugin, reason', [('s7.raises', 'plugin_failed'), ('s7.singular', 'invalid_covariance'),
                                            ('s7.refuses', 'invalid_options')])
def test_a_plugin_that_fails_fails_the_run_and_writes_nothing(plugin_python, tmp_path, capsys, plugin, reason):
    status = _evaluate(tmp_path, plugin, '{}', 'out')
    err = capsys.readouterr().err
    assert status != 0
    assert f'原因 {reason}' in err and plugin in err
    out = tmp_path / 'out'
    assert not out.exists() or not any(path.name.endswith('.result.json') for path in out.iterdir())


@pytest.mark.parametrize('extra', [['--head', 'ixi002'], ['--action', 'perturb'], ['--conductivity', 'skull_x2'],
                                   ['--robustness', 'standard/2']])
def test_a_plugin_outside_its_bounds_is_refused_before_anything_is_written(extra, tmp_path, capsys, monkeypatch):
    """``--noise-plugin`` with another head, another action, a conductivity scenario or robustness: the plugin is
    refused as a selection is (exit status 2, reason ``bounds``, the member named), no ``request.error.json`` is
    written and no catalog is read (the review of slice 7, N)."""
    from eeglayoutlab.jobs import extensions

    def never(*arguments, **keywords):
        raise AssertionError('the catalog was read')

    monkeypatch.setattr(extensions, 'environment_catalog', never)
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options: ns.cli_environment(sys.executable))
    design = tmp_path / 'design.json'
    design.write_text(json.dumps({'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm',
                                  'unit': 'mm', 'name': 'd', 'xyz_mm': [[float(i), 0.0, 50.0] for i in range(16)],
                                  'region_indices': [0] * 8 + [1] * 8}), encoding='utf-8')
    status = science.run_science(['evaluate', '--design', str(design), '--noise-plugin', 's7.exponential',
                                  '--out-dir', str(tmp_path / 'out'), *extra])
    err = capsys.readouterr().err
    assert status == 2, err
    assert '原因 bounds' in err and 'noise_models:s7.exponential' in err, err
    out = tmp_path / 'out'
    assert not out.exists() or list(out.iterdir()) == []
