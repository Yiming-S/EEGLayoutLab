"""Pareto ranking of results under a plugin noise model (plan 0006, P13): the condition names the plugin's code.

``contracts/fixtures/plugin-records`` holds the records of 0.5 and of 1.0 (``tests/service/plugin_records_support.py``,
``RELEASES``): the same requests and numbers, apart from the plugins' declarations and so their ``identity_sha256``.
The library groups records by that identity (``comparison_group``); ``api.rank_results`` and ``eeglayoutlab pareto``
read it from the result's ``provenance.extensions`` by the same rule (``core.decision.eligibility.noise_identity``),
so the noise records of 0.5 and 1.0 are refused together as results of different conditions, with the message the
command line has always given, while the metric records, under the default noise, are ranked together. A record that
keeps no identity for its noise plugin is ranked only with others that keep none. A built-in model's condition keeps
its text (``tests/cli/test_pareto_eeg_channels.py`` holds it to Node's); ``tests/service/test_plugin_records.py``
checks the report's condition against the library's groups.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from eeglayoutlab import api
from eeglayoutlab.core.decision.eligibility import noise_identity
from eeglayoutlab.core.pareto import RUN_SCHEMAS
from eeglayoutlab.schemas import jsjson

from .cli_support import ROOT, run_python_cli_inproc

FIXTURES = ROOT / 'contracts/fixtures/plugin-records'
RELEASES = {'0.5': FIXTURES, '1.0': FIXTURES / '1.0'}  # the directories of plugin_records_support.RELEASES
NOISE_KEY = 'noise_models:example.exponential'
REFUSAL = ('the results use different noise models, data priors, conductivity scenarios or heads; '
           'compare one condition at a time')
CONDITION = ['noise', 'noise_identity_sha256', 'scenario', 'head', 'prior']


def cache(name: str, release: str) -> dict[str, Any]:
    return jsjson.parse((RELEASES[release] / f'{name}.json').read_text(encoding='utf-8'))


def result(name: str, release: str) -> dict[str, Any]:
    return cache(name, release)['result']


def identity(name: str, release: str) -> Any:
    """The ``identity_sha256`` the record keeps for its noise plugin (``None``: it selects none)."""
    entry = result(name, release)['provenance']['extensions'].get(NOISE_KEY)
    return None if entry is None else entry['identity_sha256']


def another(value: dict[str, Any]) -> dict[str, Any]:
    """A copy with a lower field retention: the same condition, a dominated layout."""
    copied = copy.deepcopy(value)
    copied['nominal']['field_relative'] = 0.5
    return copied


def without_identity(value: dict[str, Any]) -> dict[str, Any]:
    """A copy whose ``provenance.extensions`` keeps no entry for the noise plugin."""
    copied = copy.deepcopy(value)
    del copied['provenance']['extensions'][NOISE_KEY]
    return copied


def run_file(path: Path, saved: dict[str, Any], value: dict[str, Any] | None = None) -> str:
    """A run file of the record, as ``eeglayoutlab evaluate`` writes one (``cli.run``): its request, key, identity and
    result (``value``: another result in its place)."""
    value = saved['result'] if value is None else value
    path.write_text(jsjson.stringify({'schema': RUN_SCHEMAS[-1], 'service': 'design-evaluation',
                                      'request': value['request'], 'key': saved['key'], 'identity': saved['identity'],
                                      'result': value}), encoding='utf-8')
    return str(path)


def ranks(report: dict[str, Any]) -> dict[str, int]:
    return {row['file']: row['rank'] for row in report['rows']}


def test_the_noise_member_of_a_condition_is_the_plugin_s_identity_and_nothing_for_a_built_in_model():
    extensions = result('noise', '1.0')['provenance']['extensions']
    plugin = result('noise', '1.0')['request']['noise_model']
    assert noise_identity(plugin, extensions) == {'noise_identity_sha256': identity('noise', '1.0')}
    for builtin in (None, 'iid_equal_variance', {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}, {'id': 'x.y'}):
        assert noise_identity(builtin, extensions) == {}
    # Read as the web reads it: an id, entry or identity of the wrong type is no identity.
    for odd_noise, odd_extensions in (({**plugin, 'id': 7}, extensions), (plugin, None), (plugin, []),
                                      (plugin, {NOISE_KEY: 'a9d8'}), (plugin, {NOISE_KEY: {'identity_sha256': 42}})):
        assert noise_identity(odd_noise, odd_extensions) == {'noise_identity_sha256': None}


def test_rank_results_refuses_the_noise_records_of_0_5_and_1_0_together_and_ranks_the_metric_records():
    for name in ('noise', 'both'):
        old, new = result(name, '0.5'), result(name, '1.0')
        assert old['request'] == new['request'] and old['nominal'] == new['nominal']
        assert isinstance(identity(name, '0.5'), str) and identity(name, '0.5') != identity(name, '1.0')
        for pair in ([old, new], [new, old], [old, another(old), new]):
            with pytest.raises(ValueError) as refused:
                api.rank_results(pair)
            assert str(refused.value) == REFUSAL
    # Metric plugins are not objectives and leave the condition the default noise's: ranked together, as before.
    report = api.rank_results([result('metrics', '0.5'), result('metrics', '1.0')])
    assert report['condition'] == {'noise': None, 'scenario': None, 'head': None, 'prior': None}
    assert ranks(report) == {'result 1': 1, 'result 2': 1}


def test_each_noise_record_ranks_with_a_copy_of_itself_and_the_condition_names_its_code():
    for release in RELEASES:
        for name in ('noise', 'both'):
            value = result(name, release)
            report = api.rank_results([value, another(value)])
            assert list(report['condition']) == CONDITION
            assert report['condition']['noise'] == value['request']['noise_model']
            assert report['condition']['noise_identity_sha256'] == identity(name, release)
            assert ranks(report) == {'result 1': 1, 'result 2': 2}


def test_a_record_that_keeps_no_identity_ranks_only_with_others_that_keep_none():
    value = result('noise', '1.0')
    bare = without_identity(value)
    for pair in ([value, bare], [bare, value]):
        with pytest.raises(ValueError) as refused:
            api.rank_results(pair)
        assert str(refused.value) == REFUSAL
    # It stays readable: beside another record without an identity (one of the wrong type is none), it is ranked.
    odd = copy.deepcopy(another(value))
    odd['provenance']['extensions'][NOISE_KEY]['identity_sha256'] = 42
    for pair in ([bare, another(bare)], [bare, odd]):
        report = api.rank_results(pair)
        assert list(report['condition']) == CONDITION and report['condition']['noise_identity_sha256'] is None
        assert ranks(report) == {'result 1': 1, 'result 2': 2}


def test_the_pareto_command_refuses_the_noise_runs_of_0_5_and_1_0_and_writes_no_report(tmp_path, capsys):
    for name in ('noise', 'both'):
        files = [run_file(tmp_path / f'{name}-{release}.json', cache(name, release)) for release in RELEASES]
        out = tmp_path / f'{name}.pareto.json'
        code, stdout, stderr = run_python_cli_inproc(['pareto', *files, '--out', str(out)], capsys)
        assert (code, stdout, stderr) == (2, '', f'error: {REFUSAL}\n')
        assert not out.exists()
    # The metric runs are ranked together; a noise run with another run of its own code too, its condition naming it.
    metrics = [run_file(tmp_path / f'metrics-{release}.json', cache('metrics', release)) for release in RELEASES]
    out = tmp_path / 'metrics.pareto.json'
    code, _, stderr = run_python_cli_inproc(['pareto', *metrics, '--out', str(out)], capsys)
    assert (code, stderr) == (0, f'wrote {out}: 2 of 2 on the front\n')
    assert 'noise_identity_sha256' not in jsjson.parse(out.read_text(encoding='utf-8'))['condition']
    for release in RELEASES:
        saved = cache('noise', release)
        files = [run_file(tmp_path / f'noise-{release}.json', saved),
                 run_file(tmp_path / f'noise-{release}-copy.json', saved, another(saved['result']))]
        out = tmp_path / f'noise-{release}.pareto.json'
        code, _, stderr = run_python_cli_inproc(['pareto', *files, '--out', str(out)], capsys)
        assert (code, stderr) == (0, f'wrote {out}: 1 of 2 on the front\n')
        report = jsjson.parse(out.read_text(encoding='utf-8'))
        assert list(report['condition']) == CONDITION
        assert report['condition']['noise_identity_sha256'] == identity('noise', release)
