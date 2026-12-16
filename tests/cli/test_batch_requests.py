"""The requests of one ``evaluate`` or ``search`` run: what each writes, and what one does to the others.

- **Names:** each request writes ``<name>.result.json`` or ``<name>.error.json``, its name its file's name without
  ``.json``. Two requests whose names are one name, ignoring case, would write one file, so the run is refused before
  any request runs (exit 2), as ``eeg-summary`` refuses two recordings of one name.
- **Outcomes:** a request's result file and its error file are its two outcomes. Once one is written, the other, left
  by an earlier run in the same folder, is removed.
- **A data prior:** ``--data-prior`` goes with a request whose noise is independent (``{"kind": "iid"}``), as the
  service and the Python interface take it. It is put into each request in turn: a request it conflicts with is that
  request's failure (exit 1, its error file), and the other requests are computed.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.schemas import jsjson  # noqa: E402
from service.key_parity_support import PRIOR, SPATIAL, design_root, radius_root  # noqa: E402

from .cli_support import ROOT, run_python_cli_inproc  # noqa: E402

FAKE_WORKER = ROOT / 'tests/cli/fake_worker.py'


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


def _evaluation(**members: Any) -> dict[str, Any]:
    return {'action': 'evaluate', 'design': _design(), 'radius_mm': 6, 'seed': 42, **members}


def _write(path: Path, value: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')
    return str(path)


def _read(path: Path) -> Any:
    return jsjson.parse(path.read_text(encoding='utf-8'))


def _prior(tmp_path: Path) -> str:
    return _write(tmp_path / 'prior.json', {
        'schema': 'eeg-data-prior/1', 'id': 'prior-test-01',
        'regions': ['frontal', 'central', 'parietal', 'occipital', 'temporal_left', 'temporal_right', 'other'],
        'channels': [f'Ch{i + 1}' for i in range(64)], 'fit': {'summaries': 3}, 'request': PRIOR})


# --- Names -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('command', ['evaluate', 'search'])
@pytest.mark.parametrize('first, second', [('a/same.json', 'b/same.json'), ('a/same.json', 'b/SAME.JSON'),
                                           ('a/Same.json', 'b/same')])
def test_two_requests_of_one_name_are_refused_before_any_runs(tmp_path, capsys, monkeypatch, command, first,
                                                              second):
    """Two requests that would write one file, ignoring case (one folder's file system may tell the names apart,
    another not): refused with 2, before any worker starts and before anything is written."""
    root = radius_root(tmp_path / 'root', table=True) if command == 'search' else \
        design_root(tmp_path / 'root', table=True)
    request = _evaluation() if command == 'evaluate' else {'region_count': 2, 'radius_mm': 30,
                                                           'mode': 'whole_surface'}
    log = tmp_path / 'inputs.log'
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    monkeypatch.setenv('EEG_FAKE_WORKER_INPUT_LOG', str(log))
    files = [_write(tmp_path / name, request) for name in (first, second)]
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc([command, *files, '--root', root, '--python', str(_fake_python(tmp_path)),
                                          '--out-dir', str(out)], capsys)
    assert code == 2, err
    stem = Path(second).name.split('.')[0]
    assert err == (f'error: two requests would both write {stem}.result.json ({files[0]}, {files[1]}); rename one, '
                   'or run them into different --out-dir folders\n')
    assert not out.exists() and not log.exists()


def test_requests_of_distinct_names_each_write_their_own_file(tmp_path, capsys, monkeypatch):
    root = design_root(tmp_path / 'root', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    files = [_write(tmp_path / 'a' / 'same.json', _evaluation()), _write(tmp_path / 'b' / 'other.json', _evaluation())]
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc(['evaluate', *files, '--root', root, '--python', str(_fake_python(tmp_path)),
                                          '--out-dir', str(out)], capsys)
    assert code == 0, err
    assert sorted(path.name for path in out.iterdir()) == ['other.result.json', 'same.result.json']


# --- Outcomes --------------------------------------------------------------------------------------------------------

def test_a_requests_new_outcome_removes_the_file_of_its_other_outcome(tmp_path, capsys, monkeypatch):
    """A failed run leaves ``request.error.json``; the next run in the same folder succeeds and removes it; a failed
    run after it removes the result again. Another request's files stay."""
    root = design_root(tmp_path / 'root', table=True)
    design = _write(tmp_path / 'design.json', _design())
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'other.error.json').write_text('{}', encoding='utf-8')

    def evaluate(mode: str) -> int:
        monkeypatch.setenv('EEG_FAKE_WORKER_MODE', mode)
        code, _, err = run_python_cli_inproc(['evaluate', '--design', design, '--root', root, '--python',
                                              str(_fake_python(tmp_path)), '--out-dir', str(out)], capsys)
        return code

    assert evaluate('error_event') == 1
    assert sorted(path.name for path in out.iterdir()) == ['other.error.json', 'request.error.json']
    assert evaluate('ok') == 0
    assert sorted(path.name for path in out.iterdir()) == ['other.error.json', 'request.result.json']
    assert _read(out / 'request.result.json')['service'] == 'design-evaluation'
    assert evaluate('error_event') == 1
    assert sorted(path.name for path in out.iterdir()) == ['other.error.json', 'request.error.json']
    assert _read(out / 'request.error.json')['error'] == 'synthetic worker error event'


# --- A data prior ----------------------------------------------------------------------------------------------------

def test_a_data_prior_goes_with_independent_noise(tmp_path, capsys, monkeypatch):
    """``{"kind": "iid"}`` is the default noise, which the canonical request leaves out: the prior replaces it, as
    the service's check and the Python interface take it."""
    root = design_root(tmp_path / 'root', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    request = _write(tmp_path / 'iid.json', _evaluation(noise_model={'kind': 'iid'}))
    envelope = _write(tmp_path / 'named.json', {'schema': 'design-submission/1',
                                                'request': _evaluation(noise_model={'kind': 'iid'}),
                                                'electrode_names': [f'E{i}' for i in range(16)]})
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc(['evaluate', request, envelope, '--data-prior', _prior(tmp_path),
                                          '--root', root, '--python', str(_fake_python(tmp_path)),
                                          '--out-dir', str(out)], capsys)
    assert code == 0, err
    for name in ('iid', 'named'):
        computed = _read(out / f'{name}.result.json')['request']
        assert computed['data_prior'] == PRIOR and 'noise_model' not in computed


@pytest.mark.parametrize('command', ['evaluate', 'search'])
def test_a_request_the_data_prior_conflicts_with_is_that_requests_failure(tmp_path, capsys, monkeypatch, command):
    """The second request has spatial noise, which the prior would replace: its error file, with the request as it
    was given, and exit 1; the first and the third are computed with the prior."""
    root = radius_root(tmp_path / 'root', table=True) if command == 'search' else \
        design_root(tmp_path / 'root', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    base = _evaluation() if command == 'evaluate' else {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}
    spatial = {**base, 'noise_model': SPATIAL}
    files = [_write(tmp_path / 'first.json', base), _write(tmp_path / 'second.json', spatial),
             _write(tmp_path / 'third.json', base)]
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc([command, *files, '--data-prior', _prior(tmp_path), '--root', root,
                                          '--python', str(_fake_python(tmp_path)), '--out-dir', str(out)], capsys)
    assert code == 1, err
    assert sorted(path.name for path in out.iterdir()) == ['first.result.json', 'second.error.json',
                                                           'third.result.json']
    record = _read(out / 'second.error.json')
    assert record == {'schema': 'eeglayoutlab-cli-run/2', 'request': spatial,
                      'error': '--data-prior replaces the noise model; remove noise_model from the request'}
    assert '  failed: --data-prior replaces the noise model' in err
    for name in ('first', 'third'):
        assert _read(out / f'{name}.result.json')['request']['data_prior'] == PRIOR


@pytest.mark.parametrize('command', ['evaluate', 'search'])
def test_options_the_data_prior_conflicts_with_are_refused_before_any_runs(tmp_path, capsys, monkeypatch, command):
    """Without request files the request is the options': `--noise` with `--data-prior` is a usage error, refused
    before the request runs (exit 2, nothing written; review of slice 7), as a request file's conflict is not."""
    root = radius_root(tmp_path / 'root', table=True) if command == 'search' else \
        design_root(tmp_path / 'root', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    form = ['--design', _write(tmp_path / 'design.json', _design())] if command == 'evaluate' else \
        ['--regions', '2', '--radius', '30', '--mode', 'whole_surface']
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc([command, *form, '--noise', 'spatial_10', '--data-prior', _prior(tmp_path),
                                          '--root', root, '--python', str(_fake_python(tmp_path)),
                                          '--out-dir', str(out)], capsys)
    assert code == 2 and err.endswith('\nerror: --data-prior replaces the noise model; remove noise_model from the '
                                      'request\n'), err
    assert not out.exists()


@pytest.mark.parametrize('option', ['head', 'seed-index'])
def test_a_blank_option_of_an_inline_search_is_refused_before_it_runs(tmp_path, capsys, monkeypatch, option):
    """``search`` without request files refuses a blank `--head` or `--seed-index` (exit 2, nothing written), as
    `evaluate --design` refuses its blank options (review of slice 7)."""
    root = radius_root(tmp_path / 'root', table=True)
    monkeypatch.setenv('EEG_FAKE_WORKER_MODE', 'ok')
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc(['search', '--regions', '2', '--radius', '30', '--mode', 'whole_surface',
                                          f'--{option}', ' ', '--root', root, '--python',
                                          str(_fake_python(tmp_path)), '--out-dir', str(out)], capsys)
    assert (code, err) == (2, f'error: --{option} needs a value\n')
    assert not out.exists()
