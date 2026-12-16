"""``eeglayoutlab search --time-limit SECONDS`` (optimization batch 3, decision 2).

The run's wall-clock limit, 30 to 900 whole seconds (135 by default), is a run option: the worker reads it beside the
request when it is not the default, the worker's timeout grows by the excess over 135 s, and neither the request, its
key nor the identity in ``<name>.result.json`` changes. Without the flag a request file's own ``time_limit_seconds``
applies; the flag overrides it. A result the limit cut before the work budget is written as usual, with a warning on
stderr and exit status 0. The worker is ``fake_worker.py`` (mode ``deadline`` cuts the search).
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.cli import run as cli_run  # noqa: E402
from eeglayoutlab.cli.english import english  # noqa: E402
from eeglayoutlab.cli.science import HELP  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.radius_search import TIME_LIMIT  # noqa: E402
from service.key_parity_support import radius_root  # noqa: E402

from .cli_support import run_python_cli_inproc  # noqa: E402
from .test_evaluate_search_study import _make_fake_python  # noqa: E402

REQUEST = {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}
WARNING = '  warning: time limit of {} s reached before the work budget; the result depends on this machine\n'


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    root = radius_root(tmp_path / 'rad-root', table=True)
    log = tmp_path / 'inputs.log'
    monkeypatch.setenv('EEG_FAKE_WORKER_INPUT_LOG', str(log))
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    plain = tmp_path / 'plain.json'
    plain.write_text(jsjson.stringify(REQUEST), encoding='utf-8')
    limited = tmp_path / 'limited.json'
    limited.write_text(jsjson.stringify({**REQUEST, 'time_limit_seconds': 600}), encoding='utf-8')
    return {'root': root, 'python': str(_make_fake_python(tmp_path)), 'log': log, 'plain': plain,
            'limited': limited, 'tmp': tmp_path}


def _search(site: dict, capsys, *args: str, out: str = 'out') -> tuple[int, str, Path]:
    out_dir = site['tmp'] / out
    code, _, err = run_python_cli_inproc(
        ['search', *args, '--root', site['root'], '--python', site['python'], '--out-dir', str(out_dir)], capsys)
    return code, err, out_dir


def _inputs(site: dict) -> list[dict]:
    return [json.loads(line) for line in site['log'].read_text(encoding='utf-8').splitlines()]


def test_the_flag_reaches_the_worker_and_changes_neither_the_request_nor_the_key(site, capsys):
    code, err, out = _search(site, capsys, str(site['plain']), out='plain')
    assert code == 0, err
    plain = jsjson.parse((out / 'plain.result.json').read_text(encoding='utf-8'))
    code, err, out = _search(site, capsys, str(site['plain']), '--time-limit', '300', out='flag')
    assert code == 0 and 'warning' not in err, err
    limited = jsjson.parse((out / 'plain.result.json').read_text(encoding='utf-8'))
    assert (limited['request'], limited['key'], limited['identity']) == (plain['request'], plain['key'], plain['identity'])
    assert limited['request'] == REQUEST and 'time_limit_seconds' not in json.dumps(limited['identity'])
    # The file's own limit applies without the flag; the flag overrides it; 135 is the default and is not sent.
    assert _search(site, capsys, str(site['limited']), out='file')[0] == 0
    assert _search(site, capsys, str(site['limited']), '--time-limit', '135', out='default')[0] == 0
    assert _search(site, capsys, str(site['limited']), '--time-limit', '45', out='short')[0] == 0
    assert _inputs(site) == [REQUEST, {**REQUEST, 'time_limit_seconds': 300}, {**REQUEST, 'time_limit_seconds': 600},
                             REQUEST, {**REQUEST, 'time_limit_seconds': 45}]
    result = jsjson.parse((site['tmp'] / 'file/limited.result.json').read_text(encoding='utf-8'))
    assert result['request'] == REQUEST and result['key'] == plain['key']


def test_the_worker_timeout_grows_with_the_limit(site):
    env = cli_run.build_environment('search', {'root': site['root'], 'python': site['python']})
    original = cli_run.run_worker_sync
    with mock.patch.object(cli_run, 'run_worker_sync', side_effect=original) as runner:
        cli_run.search_one(env, REQUEST)
        cli_run.search_one(env, REQUEST, 300)
        cli_run.search_one(env, {**REQUEST, 'time_limit_seconds': 900})
        cli_run.search_one(env, {**REQUEST, 'time_limit_seconds': 900}, None)
    assert [call.kwargs['timeout_ms'] for call in runner.call_args_list] == [180000, 345000, 945000, 180000]
    assert cli_run.SEARCH_TIMEOUT_MS == 180000


def test_a_cut_search_is_written_with_a_warning_and_exit_status_0(site, capsys, monkeypatch):
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'deadline')
    code, err, out = _search(site, capsys, str(site['plain']), '--time-limit', '300')
    assert code == 0, err
    result = jsjson.parse((out / 'plain.result.json').read_text(encoding='utf-8'))
    assert result['result']['diagnostics']['search_stop']['deadline_reached'] is True
    assert WARNING.format(300) in err and err.index('wrote') < err.index('warning')
    code, err, _ = _search(site, capsys, str(site['plain']), out='default')
    assert code == 0 and WARNING.format(135) in err


@pytest.mark.parametrize('value', ['29', '901', '12.5', 'abc', '', ' ', 'true'])
def test_a_bad_limit_is_refused_before_any_search(site, capsys, value):
    code, err, out = _search(site, capsys, str(site['plain']), '--time-limit', value)
    # Printed as the app shows it in English (plan 0007, slice 4).
    assert code == 2 and english(TIME_LIMIT) in err and not site['log'].exists() and not out.exists()


def test_the_flag_belongs_to_search_and_is_documented(site, capsys):
    assert '--time-limit SECONDS' in HELP and cli_run.search_time_limit({}) is cli_run.UNDEFINED
    assert cli_run.search_time_limit({'time-limit': '300'}) == 300
    assert cli_run.search_time_limit({'time-limit': ' 300 '}) == 300
    assert cli_run.search_time_limit({'time-limit': '135'}) is None
    code, _, err = run_python_cli_inproc(['evaluate', str(site['plain']), '--time-limit', '300',
                                          '--out-dir', str(site['tmp'] / 'evaluate')], capsys)
    assert code == 2 and 'time-limit' in err
    # Inline searches take it too.
    code, err, out = _search(site, capsys, '--regions', '2', '--radius', '30', '--mode', 'whole_surface',
                             '--time-limit', '300', out='inline')
    assert code == 0, err
    assert _inputs(site)[-1] == {**REQUEST, 'time_limit_seconds': 300}
