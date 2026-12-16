"""``eeglayoutlab evaluate`` with a noise-model plugin (plan 0006, slice 7): ``--noise-plugin NAME`` and
``--noise-options JSON``; and with metric plugins (slice 8): ``--metric NAME`` and ``--metric-options NAME JSON``,
each repeatable.

- The flags build the request ``{"kind": "plugin", "id": NAME, "options": {...}}`` (options as given, ``{}`` when
  none are; the selection makes them canonical, as for the service and the Python interface); ``--noise-options``
  without ``--noise-plugin``, with ``--noise``, or not one JSON object is refused (exit status 2).
- In an environment that has the plugin installed and enabled, the run writes the record of ``design-evaluation/3``,
  whose identity names the plugin; run again, it is the same, number for number.
- A plugin that fails in the worker fails the run with its reason, and writes nothing; its own words are on the
  standard error only as the worker's diagnostics.
- ``--metric`` builds ``extension_metrics`` sorted by id whatever the order of the flags; a metric given twice, more
  than 8, ``--metric-options`` for a metric not selected or given twice for one, or not one JSON object, is refused
  (exit status 2), as is a metric outside the bounds of every plugin and a request file with more than 8 metrics.

The plugins are installed in scratch environments only (``tests/plugins/noise_support.py``).
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Optional

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.cli import run as cli_run, science  # noqa: E402
from eeglayoutlab.jobs.design_result import validate_design_result  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402

from plugins import metric_support as ms  # noqa: E402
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
    assert f'reason {reason}' in err and plugin in err
    out = tmp_path / 'out'
    assert not out.exists() or not any(path.name.endswith('.result.json') for path in out.iterdir())


@pytest.mark.parametrize('extra', [['--head', 'ixi002'], ['--action', 'perturb'], ['--conductivity', 'skull_x2'],
                                   ['--robustness', 'standard/2']])
def test_a_plugin_outside_its_bounds_is_refused_before_anything_is_written(extra, tmp_path, capsys, monkeypatch):
    """``--noise-plugin`` with another head, another action, a conductivity scenario or robustness: the plugin is
    refused as a selection is (reason ``bounds``, the member named) and no catalog is read (the review of slice 7,
    N). The request fails: exit status 1, ``request.error.json`` with its reason and no result (plan 0007, S4)."""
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
    assert status == 1, err
    assert 'reason bounds' in err and 'noise_models:s7.exponential' in err, err
    assert _only_error(tmp_path / 'out')['reason'] == 'bounds'


def _only_error(out: Path, name: str = 'request') -> dict:
    """The one file a refused request leaves (plan 0007, S4): ``<name>.error.json``, no result."""
    assert sorted(path.name for path in out.iterdir()) == [f'{name}.error.json']
    return jsjson.parse((out / f'{name}.error.json').read_text(encoding='utf-8'))


# --- Metric plugins (plan 0006, slice 8): ``--metric NAME`` and ``--metric-options NAME JSON`` ---------------------

def _argv(tmp_path: Path, *extra: str, design: Optional[dict] = None) -> list:
    path = tmp_path / 'design.json'
    if not path.exists():
        path.write_text(json.dumps(design or _plain_design()), encoding='utf-8')
    return ['evaluate', '--design', str(path), '--out-dir', str(tmp_path / 'out'), *extra]


def _plain_design() -> dict:
    return {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'd',
            'xyz_mm': [[float(i), 0.0, 50.0] for i in range(16)], 'region_indices': [0] * 8 + [1] * 8}


def test_the_metric_flags_build_the_request_in_id_order(tmp_path):
    """``--metric`` repeated, in any order, with ``--metric-options`` for some of them: ``extension_metrics`` sorted
    by id, the request's last member, each metric's options as given (``{}`` when none are)."""
    argv = _argv(tmp_path, '--metric', 'c.d', '--metric-options', 'c.d', '{"y": 2e1}', '--metric', 'a.b',
                 '--min-spacing', '5', '--metric', 'b.c', '--metric-options', 'a.b', '{"x": "z"}')
    command, files, options = science.parse_science_args(argv)
    assert (command, files) == ('evaluate', [])
    assert options['metric'] == ['c.d', 'a.b', 'b.c']
    assert options['metric-options'] == [['c.d', '{"y": 2e1}'], ['a.b', '{"x": "z"}']]
    request = cli_run.request_from_options(options)
    assert list(request)[-1] == 'extension_metrics'
    assert jsjson.stringify(request['extension_metrics']) == \
        '[{"id":"a.b","options":{"x":"z"}},{"id":"b.c","options":{}},{"id":"c.d","options":{"y":20}}]'
    # Other orders of the flags: the same request.
    again = science.parse_science_args(_argv(tmp_path, '--metric', 'b.c', '--metric', 'a.b', '--metric-options', 'a.b',
                                             '{"x": "z"}', '--metric', 'c.d', '--metric-options', 'c.d', '{"y": 20}',
                                             '--min-spacing', '5'))[2]
    assert jsjson.stringify(cli_run.request_from_options(again)) == jsjson.stringify(request)
    assert 'extension_metrics' not in cli_run.request_from_options(science.parse_science_args(_argv(tmp_path))[2])


@pytest.mark.parametrize('extra, message', [
    (['--metric-options', 'a.b', '{}'], '--metric-options needs --metric'),
    (['--metric', 'a.b', '--metric', 'a.b'], '--metric a.b is given twice'),
    ([item for index in range(9) for item in ('--metric', f'a.b{index}')], 'at most 8 --metric may be given'),
    (['--metric', 'a.b', '--metric-options', 'c.d', '{}'], '--metric-options c.d names no --metric'),
    (['--metric', 'a.b', '--metric-options', 'a.b', '{}', '--metric-options', 'a.b', '{"x": 1}'],
     '--metric-options a.b is given twice'),
    (['--metric', 'a.b', '--metric-options', 'a.b', '[1]'], '--metric-options must be one JSON object'),
    (['--metric', 'a.b', '--metric-options', 'a.b', '{'], '--metric-options must be one JSON object'),
    (['--metric', 'a.b', '--metric-options', 'a.b'], '--metric-options needs 2 values'),
    (['--metric'], '--metric needs a value'),
    (['--metric', 'Spread'], '--metric "Spread" is no plugin\'s name'),
    (['--metric', 'spread'], '--metric "spread" is no plugin\'s name'),
    (['--metric', ''], '--metric "" is no plugin\'s name'),
    (['--metric', 'a.b', '--metric', 'a.' + 'b' * 63], 'is no plugin\'s name'),
    (['--noise-plugin', 'Exponential'], '--noise-plugin "Exponential" is no plugin\'s name'),
])
def test_the_metric_flags_are_refused_when_repeated_unselected_or_malformed(extra, message, tmp_path, capsys):
    assert science.run_science(_argv(tmp_path, *extra)) == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / 'out').exists()


def test_the_help_names_the_metric_flags():
    assert '[--metric NAME [--metric-options NAME JSON]]...' in science.HELP
    assert 'take no part\n      in pareto' in science.HELP or 'no part in pareto' in ' '.join(science.HELP.split())


@pytest.mark.parametrize('extra', [['--head', 'ixi002'], ['--action', 'perturb'], ['--conductivity', 'skull_x2'],
                                   ['--robustness', 'standard/2']])
def test_a_metric_outside_its_bounds_is_refused_before_anything_is_written(extra, tmp_path, capsys, monkeypatch):
    """``--metric`` with another head, another action, a conductivity scenario or robustness: refused as a selection
    is (reason ``bounds``, the first plugin in key order and the member named), no catalog read; the request fails
    (exit status 1, its error file, no result; plan 0007, S4)."""
    from eeglayoutlab.jobs import extensions

    def never(*arguments, **keywords):
        raise AssertionError('the catalog was read')

    monkeypatch.setattr(extensions, 'environment_catalog', never)
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options: ns.cli_environment(sys.executable))
    status = science.run_science(_argv(tmp_path, '--metric', 's8.spread', '--metric', 's8.echo',
                                       '--noise-plugin', 's7.exponential', *extra))
    err = capsys.readouterr().err
    assert status == 1, err
    assert 'reason bounds' in err and 'metrics:s8.echo' in err, err
    assert _only_error(tmp_path / 'out')['reason'] == 'bounds'


def test_a_request_file_with_more_metrics_than_the_bound_is_refused_as_a_selection(tmp_path, capsys, monkeypatch):
    from eeglayoutlab.jobs import extensions

    def never(*arguments, **keywords):
        raise AssertionError('the catalog was read')

    monkeypatch.setattr(extensions, 'environment_catalog', never)
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options: ns.cli_environment(sys.executable))
    request = tmp_path / 'request.json'
    request.write_text(json.dumps({'action': 'evaluate', 'design': _plain_design(), 'radius_mm': 6, 'seed': 42,
                                   'extension_metrics': [{'id': f'a.m{index}', 'options': {}} for index in range(9)]}),
                       encoding='utf-8')
    status = science.run_science(['evaluate', str(request), '--out-dir', str(tmp_path / 'out')])
    err = capsys.readouterr().err
    assert status == 1, err
    assert 'reason bounds, extension_metrics' in err and 'metrics:a.m0' in err, err
    assert _only_error(tmp_path / 'out', 'request')['reason'] == 'bounds'


@pytest.fixture
def metric_python(tmp_path, monkeypatch):
    ns.records_in_data_dir(monkeypatch)
    _, python = ms.install(Scratch(tmp_path), tmp_path)
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options: ns.cli_environment(python))
    return python


@ns.REAL_BANK
def test_evaluate_with_metrics_writes_their_outputs(metric_python, tmp_path, capsys):
    design = ns.bank_design()
    assert science.run_science(_argv(tmp_path, '--metric', 's8.spread', '--metric-options', 's8.spread',
                                     '{"scale": 2}', '--metric', 's8.inspects', design=design)) == 0
    record = jsjson.parse((tmp_path / 'out/request.result.json').read_text(encoding='utf-8'))
    assert record['identity']['schema'] == 'design-evaluation-cache/3'
    assert list(record['identity']['extensions']) == ['metrics:s8.inspects', 'metrics:s8.spread']
    assert record['request']['extension_metrics'] == [{'id': 's8.inspects', 'options': {'scale': 1}},
                                                      {'id': 's8.spread', 'options': {'scale': 2}}]
    result = record['result']
    assert list(result['extension_metrics']) == ['s8.inspects', 's8.spread']
    validate_design_result(result, record['request'])
    # Again, the flags in another order and the default written: the same request, key and numbers.
    out = tmp_path / 'again'
    assert science.run_science(['evaluate', '--design', str(tmp_path / 'design.json'), '--out-dir', str(out),
                                '--metric', 's8.inspects', '--metric-options', 's8.inspects', '{"scale": 1.0}',
                                '--metric', 's8.spread', '--metric-options', 's8.spread', '{"scale": 2.0}']) == 0
    again = jsjson.parse((out / 'request.result.json').read_text(encoding='utf-8'))
    assert (again['key'], again['identity'], again['request']) == (record['key'], record['identity'],
                                                                   record['request'])
    assert jsjson.stringify({**again['result'], 'elapsed_seconds': 0}) == \
        jsjson.stringify({**result, 'elapsed_seconds': 0})


@ns.REAL_BANK
@pytest.mark.parametrize('plugin, reason', [('s8.not_finite', 'invalid_outputs'), ('s8.raises', 'plugin_failed')])
def test_a_metric_that_fails_fails_the_run_and_writes_nothing(metric_python, tmp_path, capsys, plugin, reason):
    status = science.run_science(_argv(tmp_path, '--metric', plugin, '--metric', 's8.spread', design=ns.bank_design()))
    err = capsys.readouterr().err
    assert status != 0
    assert f'reason {reason}' in err and plugin in err
    out = tmp_path / 'out'
    assert not out.exists() or not any(path.name.endswith('.result.json') for path in out.iterdir())
