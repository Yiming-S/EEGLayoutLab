"""One rule for the command line's exit codes (plan 0007, S4), options named in full (S5), and the command line's own
files (S10, S11).

- **Exit codes:** 0 done, 1 failed once the work began, 2 refused before it began. Node's command line, which the
  science commands followed, gave 2 to everything but a request, recording or case that failed; so an unexpected
  error, a fit that failed, a study that failed once its cases ran and what was computed but cannot be written now
  exit 1, where Node's exited 2. A request of a batch that is refused, by a plugin that cannot be used too, is that
  request's failure (0.5 refused the whole command with 2 for a plugin).
- **Abbreviations:** argparse took any unambiguous prefix of an option (``doctor --js``); every parser of the command
  line now refuses one, so that an option added later cannot make someone's abbreviation ambiguous.
- **Files:** ``<name>.error.json`` names the refusal's ``reason`` where it has one. ``docs/command-line.md`` documents
  the error file, the request files, the members of ``doctor --json`` and the options' request members on its own.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.cli import main as cli_main, run as cli_run, science  # noqa: E402
from eeglayoutlab.data import cli as data_cli  # noqa: E402
from eeglayoutlab.jobs.identity import JSTypeError  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from service.key_parity_support import design_root  # noqa: E402

from .cli_support import ROOT, run_python_cli_inproc  # noqa: E402

FAKE_WORKER = ROOT / 'tests/cli/fake_worker.py'
PAGE = ROOT / 'docs/command-line.md'


def _fake_python(tmp_path: Path) -> Path:
    """An interpreter that runs ``fake_worker.py`` for any worker (``-u`` dropped)."""
    wrapper = tmp_path / 'fake-python'
    wrapper.write_text(f'#!/bin/sh\nif [ "$1" = "-u" ]; then shift; fi\nexec "{sys.executable}" "{FAKE_WORKER}" "$@"\n',
                       encoding='utf-8')
    wrapper.chmod(0o755)
    return wrapper


def _design(count: int = 16) -> dict[str, Any]:
    return {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'd',
            'xyz_mm': [[(i % 8) * 6.0, (i // 8) * 6.0, 20.0] for i in range(count)],
            'region_indices': [int(i >= count // 2) for i in range(count)]}


def _write(path: Path, value: Any) -> str:
    path.write_text(json.dumps(value), encoding='utf-8')
    return str(path)


def _blocked(tmp_path: Path) -> Path:
    """A regular file, so that nothing can be written below it."""
    path = tmp_path / 'blocked'
    path.write_text('', encoding='utf-8')
    return path


# --- S4: 0 done, 1 failed once the work began, 2 refused before it began ---------------------------------------------

@pytest.mark.parametrize('error, status', [
    (RuntimeError('an unexpected error'), 1), (KeyError('an unexpected error'), 1),
    (ValueError('a refusal'), 2), (JSTypeError('a refusal of an input of the wrong shape'), 2),
    (FileNotFoundError(2, 'No such file or directory', 'a.tsv'), 2),
])
def test_an_unexpected_error_exits_1_and_a_refusal_2(tmp_path, capsys, monkeypatch, error, status):
    def raising(files, options):
        raise error
    monkeypatch.setattr(science, 'design_from', raising)
    code, _, err = run_python_cli_inproc(['design', str(tmp_path / 'a.tsv'), '--out', str(tmp_path / 'd.json')], capsys)
    assert code == status, err
    assert err.startswith('error: ') and not (tmp_path / 'd.json').exists()


def _search_run(field: float) -> dict[str, Any]:
    return {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search',
            'request': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']},
            'result': {'status': 'completed', 'geometry': {'union_area_cm2': 10},
                       'metrics': {'field_relative': field, 'sensitivity_tail': 0.2, 'localization_relative': 0.3,
                                   'p90_mm': 20}}}


def _summary(label: str) -> dict[str, Any]:
    names = ['Fp1', 'Fp2', 'F7', 'F3', 'Fz', 'F4', 'F8', 'T7', 'C3', 'Cz', 'C4', 'T8', 'P3', 'Pz', 'P4', 'O1']
    covariance = [[(1.5 if i == j else 0.3 / (abs(i - j) + 1.0)) for j in range(len(names))]
                  for i in range(len(names))]
    return {'schema': 'eeg-covariance-summary/1', 'label': label, 'channels': names, 'covariance': covariance,
            'processing': {'band_hz': [1, 40]}, 'source': {'file': f'{label}.edf', 'sha256': label.encode().hex()
                                                           .ljust(64, '0')}}


def _design_argv(tmp_path: Path, blocked: Path) -> list[str]:
    return ['design', _write(tmp_path / 'd.json', _design()), '--out', str(blocked / 'design.json')]


def _export_argv(tmp_path: Path, blocked: Path) -> list[str]:
    return ['export', _write(tmp_path / 'd.json', _design()), '--format', 'svg', '--out-dir', str(blocked / 'files')]


def _pareto_argv(tmp_path: Path, blocked: Path) -> list[str]:
    return ['pareto', _write(tmp_path / 'a.json', _search_run(0.6)), _write(tmp_path / 'b.json', _search_run(0.7)),
            '--out', str(blocked / 'pareto.json')]


def _channels_argv(tmp_path: Path, blocked: Path) -> list[str]:
    return ['channels', _write(tmp_path / 'a.json', _summary('a')), '--counts', '3,5', '--draws', '20',
            '--out', str(blocked / 'subset.json')]


@pytest.mark.parametrize('argv', [_design_argv, _export_argv, _pareto_argv, _channels_argv],
                         ids=['design', 'export', 'pareto', 'channels'])
def test_what_was_computed_and_cannot_be_written_exits_1(tmp_path, capsys, argv):
    """The command computed what it was asked; writing it fails (a regular file where a folder is needed): exit 1,
    not 2 as Node's command line gave."""
    code, _, err = run_python_cli_inproc(argv(tmp_path, _blocked(tmp_path)), capsys)
    assert code == 1, err
    assert 'error: ' in err and 'blocked' in err


def _summaries(tmp_path: Path) -> list[str]:
    return [_write(tmp_path / f'{label}.summary.json', _summary(label)) for label in ('a', 'b')]


def _cli_root(tmp_path: Path) -> str:
    root = tmp_path / 'root'
    for folder in ('configs', 'src/compact_eeg'):
        (root / folder).mkdir(parents=True)
    return str(root)


def test_a_prior_whose_fit_fails_or_cannot_be_written_exits_1(tmp_path, capsys, monkeypatch):
    common = ['--root', _cli_root(tmp_path), '--python', str(_fake_python(tmp_path))]
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'error_event')
    code, _, err = run_python_cli_inproc(['prior', *_summaries(tmp_path), *common, '--out', str(tmp_path / 'p.json')],
                                         capsys)
    assert code == 1, err
    assert err.endswith('error: synthetic worker error event\n') and not (tmp_path / 'p.json').exists()
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    blocked = _blocked(tmp_path)
    code, _, err = run_python_cli_inproc(['prior', *_summaries(tmp_path), *common, '--out', str(blocked / 'p.json')],
                                         capsys)
    assert code == 1, err
    # Refused before the fit: no summary found.
    code, _, err = run_python_cli_inproc(['prior', str(tmp_path / 'root'), *common, '--out', str(tmp_path / 'p.json')],
                                         capsys)
    assert code == 2 and err.endswith('error: no covariance summaries found\n'), err
    # Refused before the fit: a file that is no summary, or no JSON (the review of slice 3); the worker never starts.
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'error_event')
    for text in ('{}', '[1]', 'not json', '{"schema": "eeg-data-prior/1"}'):
        bad = tmp_path / 'bad.json'
        bad.write_text(text, encoding='utf-8')
        code, _, err = run_python_cli_inproc(['prior', str(bad), *common, '--out', str(tmp_path / 'p.json')], capsys)
        assert code == 2 and 'synthetic' not in err and not (tmp_path / 'p.json').exists(), (text, err)


def test_a_study_whose_cases_ran_and_cannot_be_written_exits_1(tmp_path, capsys, monkeypatch):
    root = design_root(tmp_path / 'root', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    study = _write(tmp_path / 'study.json', {'protocol': 'noise_seeds', 'design': _design(64),
                                             'cases': [{'seed': 41, 'radius_mm': 6}, {'seed': 42, 'radius_mm': 6}]})
    common = ['--root', root, '--python', str(_fake_python(tmp_path))]
    code, _, err = run_python_cli_inproc(['study', study, *common, '--out-dir', str(_blocked(tmp_path) / 'out')],
                                         capsys)
    assert code == 1, err
    assert 'case 2/2' in err and 'error: ' in err
    code, _, err = run_python_cli_inproc(['study', study, *common, '--out-dir', str(tmp_path / 'out')], capsys)
    assert code == 0, err


def test_a_plugin_refused_in_a_batch_is_that_requests_failure(tmp_path, capsys, monkeypatch):
    """The first request of a batch fails (refused by the service's checks, its error file written); the second
    selects a plugin outside every plugin's bounds: it is the second request's failure, with its reason, as it is
    when it comes first (``test_evaluate_plugin``)."""
    from eeglayoutlab.jobs import extensions

    def never(*arguments, **keywords):
        raise AssertionError('the catalog was read')
    monkeypatch.setattr(extensions, 'environment_catalog', never)
    root = design_root(tmp_path / 'root', table=True)
    first = _write(tmp_path / 'first.json', {})
    second = _write(tmp_path / 'second.json', {
        'action': 'evaluate', 'design': _design(), 'radius_mm': 6, 'seed': 42, 'head_id': 'ixi002',
        'noise_model': {'kind': 'plugin', 'id': 's7.exponential', 'options': {}}})
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc(['evaluate', first, second, '--root', root, '--python', sys.executable,
                                          '--out-dir', str(out)], capsys)
    assert code == 1, err
    assert sorted(path.name for path in out.iterdir()) == ['first.error.json', 'second.error.json']
    record = jsjson.parse((out / 'second.error.json').read_text(encoding='utf-8'))
    assert record['reason'] == 'bounds' and 'noise_models:s7.exponential' in record['error']
    assert 'reason' not in jsjson.parse((out / 'first.error.json').read_text(encoding='utf-8'))


# --- S10: the error file's reason ---------------------------------------------------------------------------------

@pytest.mark.parametrize('mode, code, reason', [
    ('error_code', 'plugin_failed', 'plugin_failed'),  # a plugin's reason, as design_evaluation's line gives it
    ('error_code', 'head_region_capacity', 'head_region_capacity'),  # a head search's refusal
    ('error_code', 'compute_error', None),  # a radius worker's own code: where it stopped, no refusal
    ('error_event', None, None),  # no code: the file is Node's, byte for byte (test_evaluate_search_study)
])
def test_the_error_file_names_the_refusals_reason(tmp_path, capsys, monkeypatch, mode, code, reason):
    root = design_root(tmp_path / 'root', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', mode)
    if code is not None:
        monkeypatch.setenv('EEG_FAKE_WORKER_CODE', code)
    design = _write(tmp_path / 'design.json', _design(64))
    out = tmp_path / 'out'
    status, _, err = run_python_cli_inproc(['evaluate', '--design', design, '--root', root, '--python',
                                            str(_fake_python(tmp_path)), '--out-dir', str(out)], capsys)
    assert status == 1, err
    record = jsjson.parse((out / 'request.error.json').read_text(encoding='utf-8'))
    assert list(record) == ['schema', 'request', 'error'] + (['reason'] if reason else [])
    assert record.get('reason') == reason
    assert record['error'] in ('synthetic worker error with a code', 'synthetic worker error event')


def test_the_command_line_knows_every_reason_a_plugin_run_gives():
    """``cli.run`` keeps its own copy of the plugin run reasons, since the task system imports no module the workers
    run."""
    from eeglayoutlab.adapters.extensions import running

    assert list(cli_run.PLUGIN_RUN_REASONS) == list(running.REASONS)


def test_the_error_file_names_a_capacity_refusals_reason(tmp_path, capsys, monkeypatch):
    """A search the capacity table refuses (``CapacityRefusal``) before its worker starts: its bound. The table is
    the package's, whatever the root's data packages are (the push gate's tree has none)."""
    from eeglayoutlab.jobs import radius_capacity

    table = radius_capacity.read_table(str(ROOT))
    if table is None:  # no base package in this checkout: the table, bound to the bank's digests, is not used
        monkeypatch.setattr(cli_run, 'capacity_check', lambda request, table_: (_ for _ in ()).throw(
            radius_capacity.CapacityRefusal('region_capacity', radius_capacity.region_message(12, 15, 'AL', 1, 64))))
    else:
        monkeypatch.setattr(cli_run, 'read_capacity_table', lambda root: table)
    root = design_root(tmp_path / 'root', table=True)
    request = _write(tmp_path / 'narrow.json', {'region_count': 1, 'radius_mm': 15, 'mode': 'preset',
                                                'mask_codes': ['AL'], 'electrode_count': 64, 'min_spacing_mm': 12})
    out = tmp_path / 'out'
    status, _, err = run_python_cli_inproc(['search', request, '--root', root, '--python', str(_fake_python(tmp_path)),
                                            '--out-dir', str(out)], capsys)
    assert status == 1, err
    record = jsjson.parse((out / 'narrow.error.json').read_text(encoding='utf-8'))
    assert record['reason'] == 'region_capacity' and record['error'].startswith('最小间距12 mm')


# --- S5: options named in full -----------------------------------------------------------------------------------

def _parsers(parser: argparse.ArgumentParser, path: tuple[str, ...] = ()):
    yield path, parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, child in action.choices.items():
                yield from _parsers(child, (*path, name))


def test_every_parser_refuses_a_prefix_of_an_option():
    found = list(_parsers(cli_main._parser()))
    assert len(found) > 20
    assert [' '.join(path) for path, parser in found if parser.allow_abbrev] == []
    parser = argparse.ArgumentParser(allow_abbrev=False)  # data's own entry point, as the command line's
    data_cli.add_commands(parser.add_subparsers(dest='command'))
    assert [' '.join(path) for path, child in _parsers(parser) if child.allow_abbrev] == []


@pytest.mark.parametrize('argv, prefix', [
    (['doctor', '--js', '--root', '{tmp}/missing'], '--js'),
    (['plugins', '--ref', '--root', '{tmp}/missing'], '--ref'),
    (['data', '--data-d={tmp}/d', 'list'], '--data-d='),
    (['data', 'install', '--exam', '--root', '{tmp}/missing'], '--exam'),
    (['workspace', 'import-legacy', '{tmp}/w', '--queue-dir', '{tmp}/q', '--dry'], '--queue-dir'),
])
def test_a_prefix_of_an_option_is_refused(tmp_path, capsys, argv, prefix):
    with pytest.raises(SystemExit) as stop:
        cli_main.main([part.format(tmp=tmp_path) for part in argv])
    assert stop.value.code == 2
    assert f'unrecognized arguments: {prefix}' in capsys.readouterr().err
    assert not (tmp_path / 'w').exists()


def test_a_prefix_is_refused_by_the_data_commands_own_entry_point_and_by_examples(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        data_cli.main(['data', f'--data-d={tmp_path / "d"}', 'list'])
    assert stop.value.code == 2 and 'unrecognized arguments: --data-d=' in capsys.readouterr().err
    code, _, err = run_python_cli_inproc(['examples', 'run', '--skip-cross', '--root', str(tmp_path / 'missing')],
                                         capsys)
    assert code == 2 and 'unrecognized arguments: --skip-cross' in err
    # The science commands read their options by their whole names (``science._ALLOWED_OPTIONS``).
    code, _, err = run_python_cli_inproc(['design', str(tmp_path / 'a.tsv'), '--ou', str(tmp_path / 'd.json')],
                                         capsys)
    assert code == 2 and err == 'error: unknown option --ou\n'


# --- S10, S11: the page documents the command line's own files ---------------------------------------------------

def _section(title: str) -> str:
    text = PAGE.read_text(encoding='utf-8')
    start = text.index(f'\n## {title}\n')
    end = text.find('\n## ', start + 1)
    return text[start:end if end >= 0 else len(text)]


def test_the_page_names_each_options_request_member():
    """S11: every option of ``evaluate`` and ``search`` is in the table from options to request members, with the
    member it sets or what it does instead."""
    table = _section('Options and request members')
    for command in ('evaluate', 'search'):
        for option in science._ALLOWED_OPTIONS[command]:
            assert re.search(rf'[`\[ ]--{re.escape(option)}[ `\]]', table), (command, option)
    for member in ('action', 'design', 'radius_mm', 'seed', 'noise_model', 'conductivity_scenario', 'head_id',
                   'robustness', 'data_prior', 'min_spacing_mm', 'extension_metrics', 'region_count', 'mode',
                   'mask_codes', 'electrode_count', 'allocation_mode', 'objective_mode', 'seed_index',
                   'time_limit_seconds'):
        assert f'`{member}`' in table, member


def test_the_page_documents_the_request_files_and_the_error_file(tmp_path, capsys):
    requests = _section('Request files')
    for member in ('schema', 'request', 'electrode_names', 'source_metadata', 'design-submission/1', 'action',
                   'design', 'radius_mm', 'seed', 'region_count', 'mode', 'time_limit_seconds', 'design_head_ids'):
        assert f'`{member}`' in requests, member
    errors = _section('Error files')
    for member in ('schema', 'request', 'error', 'reason', 'eeglayoutlab-cli-run/2'):
        assert f'`{member}`' in errors, member
    for reason in ('bounds', 'plugin_failed', 'head_region_capacity'):
        assert f'`{reason}`' in errors, reason


def test_the_page_documents_every_member_of_doctor_json(tmp_path, capsys, monkeypatch):
    from eeglayoutlab.cli import quickstart

    monkeypatch.setattr(quickstart, '_probe_compute_python', lambda _: (False, 'not probed in this test', set()))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('HOME', str(tmp_path))
    code = cli_main.main(['doctor', '--json', '--data-dir', str(tmp_path / 'd'), '--static', str(tmp_path / 's')])
    report = jsjson.parse(capsys.readouterr().out)
    assert code == 1 and report['schema'] == 'eeglayoutlab-doctor/2'
    section = _section('`doctor --json`')
    missing = [name for name in report if f'`{name}`' not in section]
    for name, value in report.items():
        if isinstance(value, dict):
            missing += [f'{name}.{member}' for member in value if f'`{member}`' not in section]
    assert missing == []
    for name in ('runtime', 'assets', 'queue', 'probed', 'environments', 'disagree'):  # without a workspace or probe
        assert f'`{name}`' in section, name
    assert re.search(r'`exit_code`', section) and '`error`' in section


_SEARCH_RUN = {'schema': 'eeglayoutlab-cli-run/2', 'service': 'radius-search', 'result': {'status': 'completed'}}


@pytest.mark.parametrize('run', [{**_SEARCH_RUN, 'request': [1]},  # no region_count (KeyError)
                                 {**_SEARCH_RUN, 'request': {'region_count': '2', 'radius_mm': 35}},  # TypeError
                                 [1, 2], {}])
def test_pareto_refuses_a_run_of_another_shape_with_2(tmp_path, capsys, run):
    """A run that is no result (a list as its request, a number as text, no object at all) is an input refused, exit
    2 with nothing written, not a failure of the work (the review of slice 3)."""
    files = [_write(tmp_path / f'{name}.json', run) for name in ('a', 'b')]
    code, out, err = run_python_cli_inproc(['pareto', *files, '--out', str(tmp_path / 'p.json')], capsys)
    assert code == 2 and err.startswith('error: ') and out == '' and not (tmp_path / 'p.json').exists(), err
