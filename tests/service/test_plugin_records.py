"""Records of requests that select a plugin, read with no plugin installed (plan 0006, slice 6).

The fixtures of ``contracts/fixtures/plugin-records`` (``plugin_records_support``: a noise plugin, two metric plugins,
both together) are saved coordinate evaluations of ``design-evaluation/3``. Put beside the records of a synthetic
library root (``library_support.library_root``), with no plugin installed and no process started, each is listed,
opened, compared, exported and cited, carried in a project snapshot, a delivery and a reproducibility bundle, and never
recomputed or taken as a cache hit; signal simulation takes the one under the default noise. A record whose stored
``identity_sha256`` (or ``code_sha256``) was changed is refused, as is each other part of a ``/3`` record that does not
check, and the electrode editor takes none of them as a parent.
"""
from __future__ import annotations

import asyncio
import copy
import importlib.metadata
import importlib.util
from pathlib import Path
import random
import shutil
import string
import subprocess

import pytest

from .key_parity_support import require

require('pydantic')

from eeglayoutlab import api  # noqa: E402
from eeglayoutlab.core.decision.eligibility import comparison_group  # noqa: E402
from eeglayoutlab.core.pareto import RUN_SCHEMAS, run_objectives  # noqa: E402
from eeglayoutlab.jobs import design_result  # noqa: E402
from eeglayoutlab.jobs.bundle import experiment_bundle  # noqa: E402
from eeglayoutlab.jobs.design import DesignJobs  # noqa: E402
from eeglayoutlab.jobs.design_result import DesignResultError, normalize_design_request, validate_design_result  # noqa: E402
from eeglayoutlab.jobs.editor import NOT_A_PARENT, EditorContextError, EditorJobs  # noqa: E402
from eeglayoutlab.jobs.editor_records import parents  # noqa: E402
from eeglayoutlab.jobs.extensions import SelectionError  # noqa: E402
from eeglayoutlab.jobs.identity import request_key  # noqa: E402
from eeglayoutlab.jobs.library import Library, noise_model_label  # noqa: E402
from eeglayoutlab.jobs.reception_records import DesignRecordError, design_reception_record, reception_layouts  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.server import delivery as D  # noqa: E402
from eeglayoutlab.server.workspace_projects import ProjectService, ProjectStore  # noqa: E402

from . import plugin_records_support as fixtures  # noqa: E402
from .library_support import library_root  # noqa: E402
from .key_parity_support import DESIGN_JOBS  # noqa: E402  (the record tree, by the layout in force)

NOISE_KEY = 'noise_models:example.exponential'
METRIC_KEYS = ('metrics:example.coverage', 'metrics:example.symmetry')


def run(coroutine, timeout: float = 60):
    return asyncio.run(asyncio.wait_for(coroutine, timeout))


def stored(name: str) -> dict:
    return jsjson.parse(fixtures.read(name))


def write_record(root: Path, cache: dict) -> str:
    """Writes ``cache`` as the record of its key (its bytes as the design jobs write them); returns the key."""
    target = root / f"{DESIGN_JOBS}/{cache['key']}/cache.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(jsjson.stringify(cache), encoding='utf-8')
    return cache['key']


def resum(cache: dict) -> dict:
    cache['result_sha256'] = jsjson.sha256_hex(cache['result'])
    return cache


@pytest.fixture(scope='module')
def site(tmp_path_factory):
    """A library root with its own records and the three fixtures, copied byte for byte."""
    root = tmp_path_factory.mktemp('plugin-records') / 'root'
    library_root(root, runtime_config(str(root.parent)).python)
    keys = {}
    for name in fixtures.NAMES:
        keys[name] = stored(name)['key']
        target = root / f'{DESIGN_JOBS}/{keys[name]}/cache.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fixtures.FIXTURES / f'{name}.json', target)
    return root, keys


@pytest.fixture
def no_process(monkeypatch):
    """Nothing is computed: starting any process fails the test."""
    def refuse(*args, **kwargs):
        raise AssertionError(f'a process was started: {args[:1]}')
    monkeypatch.setattr(subprocess.Popen, '__init__', refuse)
    monkeypatch.setattr(asyncio, 'create_subprocess_exec', refuse)


def library(root: Path) -> Library:
    return Library(str(root), runtime_config(str(root)))


# --- The fixtures -------------------------------------------------------------------------------------------------


def test_the_fixtures_are_what_the_writer_builds_and_no_plugin_is_installed():
    assert fixtures.main(['--check']) == 0
    for group in ('noise_models', 'metrics'):
        assert not [entry for entry in importlib.metadata.entry_points(group=f'eeglayoutlab.{group}')
                    if entry.name.startswith('example.')]
    assert importlib.util.find_spec('example_noise') is None and importlib.util.find_spec('example_metrics') is None
    for name in fixtures.NAMES:
        cache = stored(name)
        result = cache['result']
        assert (result['schema'], cache['identity']['schema']) == ('design-evaluation/3', 'design-evaluation-cache/3')
        request = normalize_design_request(result['request'], plugins=True)
        assert request_key(request, cache['identity']) == cache['key']
        validate_design_result(result, request)
        assert design_result.plugin_identity_matches(cache['identity'], result)
        # A submission of the same request is read as the record's: a noise plugin's since plan 0006, slice 7, and
        # metric plugins' since slice 8, which compute them.
        assert normalize_design_request(result['request']) == request


def test_the_records_of_1_0_differ_from_0_5_only_by_the_range_and_both_are_read(tmp_path, no_process):
    """Plan 0007, Q13: 0.5's fixtures, whose plugins declared ``>=0.1.0,<0.2.0``, are read at 1.0.0 as every test
    here reads them; 1.0's, whose plugins declare ``>=1.0.0,<2.0.0``, hold the same request, and differ only where the
    range is (the declarations, their digests in the entries, and so the keys). A library lists both, each plugin
    with the same label and options and an identity of its own."""
    root = tmp_path / 'root'
    library_root(root, runtime_config(str(tmp_path)).python)
    pairs = {}
    for name in fixtures.NAMES:
        old, new = stored(name), jsjson.parse(fixtures.read(name, '1.0'))
        assert old['result']['request'] == new['result']['request'] and old['key'] != new['key']
        for cache, declared in ((old, '>=0.1.0,<0.2.0'), (new, '>=1.0.0,<2.0.0')):
            request = normalize_design_request(cache['result']['request'], plugins=True)
            assert request_key(request, cache['identity']) == cache['key']
            validate_design_result(cache['result'], request)
            assert design_result.plugin_identity_matches(cache['identity'], cache['result'])
            assert {item['declaration']['api'] for item in cache['result']['provenance']['extensions'].values()} \
                == {declared}
            write_record(root, cache)
        then = jsjson.parse(jsjson.stringify(old).replace('>=0.1.0,<0.2.0', '>=1.0.0,<2.0.0'))
        for key, item in new['result']['provenance']['extensions'].items():
            kept = then['result']['provenance']['extensions'][key]
            assert (kept['declaration'], kept['describe']) == (item['declaration'], item['describe'])
            assert {**kept['entry'], 'declaration_sha256': None} == {**item['entry'], 'declaration_sha256': None}
            assert kept['entry']['declaration_sha256'] != item['entry']['declaration_sha256']
        pairs[name] = (old['key'], new['key'])
    rows = {row['id']: row for row in library(root).list()['records']}
    for old_key, new_key in pairs.values():
        then, now = rows[old_key]['extensions'], rows[new_key]['extensions']
        assert list(then) == list(now)
        for key in then:
            assert {**then[key], 'identity_sha256': None} == {**now[key], 'identity_sha256': None}
            assert then[key]['identity_sha256'] != now[key]['identity_sha256']


# --- Listed, opened, compared -------------------------------------------------------------------------------------


def test_each_record_is_listed_and_opened_from_its_stored_declarations(site, no_process):
    root, keys = site
    shelf = library(root)
    listing = shelf.list()
    rows = {row['id']: row for row in listing['records']}
    assert not [warning for warning in listing['warnings'] if '插件' in warning]
    noise, metrics, both = (rows[keys[name]] for name in fixtures.NAMES)
    assert {row['dataset_id'] for row in (noise, metrics, both)} == {'design_evaluation'}
    # The noise plugin is a condition of its own, labelled from the record: its label, calibration and identity.
    assert noise['evaluation_condition'] == {'noise_model': stored('noise')['result']['request']['noise_model']}
    assert list(noise['extensions']) == [NOISE_KEY]
    assert noise['extensions'][NOISE_KEY] == {
        'label': {'en': 'Exponential noise', 'zh-CN': '指数相关噪声'},
        'identity_sha256': stored('noise')['result']['provenance']['extensions'][NOISE_KEY]['identity_sha256'],
        # The options in the declaration's order, by their declared labels and units, with the request's values.
        'options': {'length_mm': {'label': {'en': 'Correlation length', 'zh-CN': '相关长度'}, 'unit': 'mm', 'value': 30},
                    'rho': {'label': {'en': 'Correlated fraction', 'zh-CN': '相关比例'}, 'value': 0.5}},
        'calibration': 'marginal'}
    assert 'extension_metrics' not in noise
    # Metrics alone leave the default protocol: no condition, the values and the outputs' labels, units, directions.
    assert 'evaluation_condition' not in metrics
    assert list(metrics['extensions']) == list(METRIC_KEYS)
    assert metrics['extensions']['metrics:example.coverage']['outputs'] == {
        'area_cm2': {'direction': 'max', 'label': {'en': 'Covered area', 'zh-CN': '覆盖面积'}, 'unit': 'cm²'},
        'gap_mm': {'direction': 'min', 'label': {'en': 'Largest gap', 'zh-CN': '最大间隙'}, 'unit': 'mm'}}
    assert metrics['extension_metrics'] == {'example.coverage': {'area_cm2': 118.75, 'gap_mm': 9.25},
                                            'example.symmetry': {'index': 0.875}}
    assert list(both['extensions']) == [*METRIC_KEYS, NOISE_KEY]
    assert both['extension_metrics']['example.symmetry'] == {'index': None}
    for row, name in ((metrics, 'metrics'), (both, 'both')):
        request = stored(name)['result']['request']
        given = {f"metrics:{item['id']}": item['options'] for item in request['extension_metrics']}
        given.update({NOISE_KEY: request['noise_model']['options']} if 'noise_model' in request else {})
        assert {key: {option: item['value'] for option, item in summary['options'].items()}
                for key, summary in row['extensions'].items()} == given
    assert both['extensions']['metrics:example.symmetry']['options']['axis']['enum_labels']['coronal']['en']
    # The listing row is the record without layout and provenance; the full record has them.
    for name in fixtures.NAMES:
        record = shelf.get(keys[name])
        assert record['provenance']['extensions'] == stored(name)['result']['provenance']['extensions']
        assert record['layout']['xyzMm'] == stored(name)['result']['evaluated_xyz_mm']
        assert ({key: value for key, value in record.items() if key not in ('layout', 'provenance')}
                == {key: value for key, value in rows[keys[name]].items() if key != 'layout_key'})
        assert record['metrics']['field_relative'] == stored(name)['result']['nominal']['field_relative']
    # Without the record's declaration (a radius search's label), a plugin's model is named by its id and options.
    assert (noise_model_label(noise['evaluation_condition']['noise_model'])
            == 'example.exponential（插件；length_mm=30, rho=0.5；仅定位）')
    assert noise_model_label({'kind': 'plugin', 'id': 'x.y', 'options': {}}) == 'x.y（插件；仅定位）'


def test_comparison_groups_add_the_noise_plugins_identity(site, no_process):
    root, keys = site
    rows = {row['id']: row for row in library(root).list()['records']}
    noise, metrics, both = (rows[keys[name]] for name in fixtures.NAMES)
    identity = noise['extensions'][NOISE_KEY]['identity_sha256']
    assert comparison_group(noise) == jsjson.stringify({
        'noise': {'kind': 'plugin', 'id': 'example.exponential', 'options': {'length_mm': 30, 'rho': 0.5}},
        'noise_identity_sha256': identity, 'scenario': None, 'head': None})
    # Metric plugins do not change the group: the default protocol's, as a record of before has it.
    default = next(row for row in rows.values() if row.get('dataset_id') == 'design_evaluation'
                   and 'evaluation_condition' not in row and row['id'] not in keys.values())
    assert comparison_group(metrics) == comparison_group(default) == '{"noise":null,"scenario":null,"head":null}'
    assert comparison_group(both) != comparison_group(noise)  # other options
    other = copy.deepcopy(noise)
    other['extensions'][NOISE_KEY]['identity_sha256'] = '0' * 64
    assert comparison_group(other) != comparison_group(noise)  # other plugin code never shares a group


def test_changing_only_the_noise_plugin_code_separates_cache_and_ranking(monkeypatch):
    """Both records name the same plugin, version, declaration and options."""
    original = fixtures.cache('noise', '1.0')
    modules = fixtures.ENTRIES[fixtures.NOISE][3]
    monkeypatch.setitem(modules, 'example_noise.exponential', 'class Exponential: scale = 2')
    changed = fixtures.cache('noise', '1.0')
    first, second = original['result'], changed['result']
    assert first['request'] == second['request']
    before = first['provenance']['extensions'][NOISE_KEY]
    after = second['provenance']['extensions'][NOISE_KEY]
    assert before['declaration'] == after['declaration']
    assert before['code_sha256'] != after['code_sha256']
    assert original['key'] != changed['key']
    assert not design_result.plugin_identity_matches(original['identity'], second)
    with pytest.raises(ValueError, match='compare one condition at a time'):
        api.rank_results([first, second])


def test_the_records_of_0_5_and_1_0_are_ranked_as_the_library_groups_them(tmp_path, no_process):
    """Plan 0006, P13, one rule for the library, the command line's report and the Python interface
    (``eligibility.noise_identity``): the noise records of 0.5 and 1.0, under plugin code of other identities, are in
    different comparison groups and ``api.rank_results`` refuses them together; the metric records, under the default
    noise, share a group and are ranked together. The report's condition names the identity the record's group names,
    read from the result's ``provenance.extensions`` where the group reads the row's ``extensions``, and ``None`` for
    both when the record keeps none."""
    root = tmp_path / 'root'
    library_root(root, runtime_config(str(tmp_path)).python)
    saved = {(name, release): jsjson.parse(fixtures.read(name, release))
             for name in fixtures.NAMES for release in fixtures.RELEASES}
    for cache in saved.values():
        write_record(root, cache)
    rows = {row['id']: row for row in library(root).list()['records']}

    def run_of(cache: dict) -> dict:
        return {'schema': RUN_SCHEMAS[-1], 'service': 'design-evaluation', 'request': cache['result']['request'],
                'key': cache['key'], 'identity': cache['identity'], 'result': cache['result']}

    def condition(cache: dict) -> dict:
        return run_objectives(f"{cache['key']}.json", run_of(cache))['condition']

    for name in fixtures.NAMES:
        pair = [saved[name, release] for release in fixtures.RELEASES]
        groups = [comparison_group(rows[cache['key']]) for cache in pair]
        if name == 'metrics':
            assert groups[0] == groups[1] == '{"noise":null,"scenario":null,"head":null}'
            report = api.rank_results([cache['result'] for cache in pair])
            assert [row['rank'] for row in report['rows']] == [1, 1]
        else:
            assert groups[0] != groups[1]
            with pytest.raises(ValueError, match='compare one condition at a time'):
                api.rank_results([cache['result'] for cache in pair])
        for cache, group in zip(pair, groups):
            grouped, ranked = jsjson.parse(group), condition(cache)
            assert ('noise_identity_sha256' in ranked) == ('noise_identity_sha256' in grouped) == (name != 'metrics')
            assert (ranked['noise'], ranked.get('noise_identity_sha256')) == \
                (grouped['noise'], grouped.get('noise_identity_sha256'))
    # A record that keeps no identity for its noise plugin: None in its group and in the report's condition alike.
    cache = copy.deepcopy(saved['noise', '1.0'])
    row = copy.deepcopy(rows[cache['key']])
    del cache['result']['provenance']['extensions'][NOISE_KEY], row['extensions'][NOISE_KEY]
    assert jsjson.parse(comparison_group(row))['noise_identity_sha256'] is None
    assert condition(cache)['noise_identity_sha256'] is None
    assert comparison_group(row) != comparison_group(rows[cache['key']])


# --- Exported, cited, carried ------------------------------------------------------------------------------------


def test_the_bundle_cites_the_saved_bytes_and_names_the_plugins_to_install(site, no_process):
    root, keys = site
    shelf = library(root)
    for name in fixtures.NAMES:
        cache = stored(name)
        record = shelf.get(keys[name], include_geometry=True)
        bundle = experiment_bundle(str(root), record, runtime_config(str(root)).python)
        assert bundle['original_record'] == cache
        assert bundle['source']['key'] == keys[name] and bundle['source']['sha256'] == fixtures.sha(fixtures.read(name))
        reproduction = bundle['reproduction']
        assert list(reproduction) == ['scope', 'request', 'identity', 'entrypoint', 'plugins', 'metrics_recomputed',
                                      'ar_changes_recompute']
        assert reproduction['request'] == cache['result']['request'] and reproduction['identity'] == cache['identity']
        assert reproduction['metrics_recomputed'] is False
        entries = cache['result']['provenance']['extensions']
        assert reproduction['plugins'] == {key: {'distribution': item['entry']['distribution'],
                                                 'version': item['entry']['version'],
                                                 'entry_point': item['entry']['entry_point'],
                                                 'identity_sha256': item['identity_sha256']}
                                           for key, item in entries.items()}
    # A record of before keeps its bundle: no plugins member.
    default = next(row for row in shelf.list()['records'] if row.get('dataset_id') == 'design_evaluation'
                   and row['id'] not in keys.values() and 'evaluation_condition' not in row)
    plain = experiment_bundle(str(root), shelf.get(default['id']), runtime_config(str(root)).python)
    assert 'plugins' not in plain['reproduction']


def test_a_project_snapshot_and_its_delivery_carry_the_records(site, tmp_path, no_process):
    root, keys = site
    store = ProjectStore(str(tmp_path / 'projects'))

    async def versions():
        return {'application_version': '0.5.0-test'}

    service = ProjectService(store=store, library=library(root), root=str(root),
                             python=runtime_config(str(root)).python,
                             delivery=D.ProjectDelivery(store, versions=versions))

    async def scenario():
        created = await service.create({'title': 'Plugin records', 'owner_name': 'Researcher'})
        id = created['project']['id']
        revision = created['project']['revision']
        for name in fixtures.NAMES:
            resolved = await service.resolve_snapshot({'kind': 'layout', 'record_id': keys[name]})
            payload = resolved['snapshot']['payload']
            assert payload['original_record'] == stored(name)
            assert payload['record']['extensions'] == library(root).get(keys[name])['extensions']
            assert resolved['summary']['protocol'] == 'design_evaluation'
            # Signal simulation takes the layout under the default noise only, as reception_layouts lists it.
            assert resolved['summary']['simulation'] is (name == 'metrics'), name
            attached = await service.attach(id, {'revision': revision, 'kind': 'layout', 'record_id': keys[name]})
            revision = attached['project']['revision']
        bundle = await service.export(id)
        await service.aclose()
        return bundle

    bundle = run(scenario())
    assert D.validate_research_delivery(bundle) is True
    assert bundle['scientific_results_recomputed'] is False
    payloads = [jsjson.parse(file['content'])['payload'] for file in bundle['files'] if file['path'].startswith('records/')]
    assert sorted(payload['original_record']['key'] for payload in payloads) == sorted(keys.values())
    for payload in payloads:
        assert payload['reproduction']['plugins'] == {
            key: {**{member: item['entry'][member] for member in ('distribution', 'version', 'entry_point')},
                  'identity_sha256': item['identity_sha256']}
            for key, item in payload['original_record']['result']['provenance']['extensions'].items()}
    readme = bundle['files'][0]['content']
    assert readme.count('| design_evaluation |') >= 3  # each record's saved readings, copied as they are


def test_signal_simulation_takes_the_record_under_the_default_noise(site, no_process, monkeypatch):
    root, keys = site
    shelf = library(root)
    listed = {row['id'] for row in reception_layouts(shelf)['records']}
    assert keys['metrics'] in listed and keys['noise'] not in listed and keys['both'] not in listed

    import numpy as np
    from eeglayoutlab.adapters.data_files import DataFiles
    from eeglayoutlab.forward import reception_forward_provider as provider

    record = shelf.get(keys['metrics'])
    results = (root / f"{DESIGN_JOBS}/{keys['metrics']}/cache.json").parents[2]
    files = DataFiles(root, results=results)
    bundle = {'baseline_xyz': np.asarray(record['layout']['referenceXyzMm'], dtype=float),
              'provenance': {'bank_sha256': stored('metrics')['result']['provenance']['bank_sha256']}}
    xyz, proof = provider._validate_record(files, record, bundle)
    assert xyz.shape == (64, 3) and proof['design_result']['key'] == keys['metrics']
    # 0.4.0's provider read /1 and /2 only.
    monkeypatch.setattr(provider, 'DESIGN_RESULT_SCHEMAS', ('design-evaluation/1', 'design-evaluation/2'))
    with pytest.raises(ValueError, match='not a completed matching evaluation'):
        provider._validate_record(files, record, bundle)


# --- Never recomputed, never a parent -----------------------------------------------------------------------------


def test_a_plugin_request_is_never_a_cache_hit_and_starts_nothing(site, no_process):
    root, keys = site
    spawned = []

    def spawn(*args, **kwargs):
        spawned.append(args)
        raise AssertionError('no worker starts')

    # A plugin's request forms its key by selecting the plugins (a noise plugin's since slice 7, metric plugins'
    # since slice 8), which this service (started with --no-plugins, as a service may be) refuses before any key is
    # formed or any process starts.
    jobs = DesignJobs(str(root), runtime_config(str(root)).python, spawn=spawn, no_plugins=True)
    for name in fixtures.NAMES:
        cache = stored(name)
        for call in (lambda: jobs.lookup(cache['result']['request']), lambda: jobs.submit(cache['result']['request'])):
            with pytest.raises(SelectionError) as refused:
                run(call())
            assert refused.value.reason == 'plugins_off'
    assert spawned == [] and jobs.active is None and not jobs.jobs


def test_the_editor_takes_no_such_record_as_a_parent(site, no_process):
    root, keys = site
    shelf = library(root)
    assert not {row['id'] for row in parents(shelf)} & set(keys.values())
    for name in fixtures.NAMES:
        with pytest.raises(EditorContextError) as caught:
            EditorJobs._parent_digest({'action': 'evaluate', 'parent_id': keys[name]}, shelf.get(keys[name]))
        assert str(caught.value) == NOT_A_PARENT


# --- Refusals -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize('member', ['identity_sha256', 'code_sha256'])
def test_a_tampered_digest_is_refused(tmp_path, member):
    root = tmp_path / 'root'
    library_root(root, runtime_config(str(root.parent)).python)
    cache = stored('both')
    cache['result']['provenance']['extensions'][NOISE_KEY][member] = fixtures.sha('another plugin')
    key = write_record(root, resum(cache))
    listing = library(root).list()
    assert key not in {row['id'] for row in listing['records']}
    assert '一条坐标评价记录未载入：插件身份校验失败' in listing['warnings']
    assert library(root).get(key) is None


def _refusal(change) -> str:
    cache = stored('both')
    change(cache)
    result = cache['result']
    try:
        request = normalize_design_request(result['request'], plugins=True)
        validate_design_result(result, request)
    except DesignResultError as error:
        return str(error)
    return 'accepted'


def _set(path: tuple, value):
    def change(cache):
        target = cache
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = value
    return change


def _drop(path: tuple):
    def change(cache):
        target = cache
        for part in path[:-1]:
            target = target[part]
        del target[path[-1]]
    return change


EXTENSION = ('result', 'provenance', 'extensions')
REQUEST = ('result', 'request')


@pytest.mark.parametrize('change, message', [
    (_set(('result', 'schema'), 'design-evaluation/2'), '设计评价结果身份错误'),
    (_set((*EXTENSION, NOISE_KEY, 'entry', 'version'), '0.1.1'), design_result.PLUGIN_IDENTITY),
    (_set((*EXTENSION, NOISE_KEY, 'entry', 'code'), {}), design_result.PLUGIN_IDENTITY),
    (_drop((*EXTENSION, 'metrics:example.symmetry')), design_result.PLUGIN_IDENTITY),
    (_set((*EXTENSION, NOISE_KEY, 'declaration', 'calibration'), 'sometimes'), design_result.PLUGIN_DECLARATION),
    (_set((*EXTENSION, NOISE_KEY, 'describe'), 'a text'), design_result.PLUGIN_DESCRIBE),
    (_set((*REQUEST, 'noise_model', 'options', 'length_mm'), 1000), design_result.PLUGIN_OPTIONS),
    (_drop((*REQUEST, 'noise_model', 'options', 'rho')), design_result.PLUGIN_OPTIONS),
    (_set((*REQUEST, 'noise_model', 'id'), 'Example'), design_result.PLUGIN_NOISE_FORMAT),
    (_set((*REQUEST, 'extension_metrics'), []), design_result.PLUGIN_METRICS_FORMAT),
    (lambda cache: cache['result']['request']['extension_metrics'].reverse(), design_result.PLUGIN_METRICS_FORMAT),
    (_set((*REQUEST, 'robustness'), 'standard/1'), design_result.PLUGIN_BOUNDS),
    (_set((*REQUEST, 'action'), 'perturb'), design_result.PLUGIN_BOUNDS),
    (_set(('result', 'provenance', 'noise_model', 'applies_to'), ['field', 'localization']),
     design_result.PLUGIN_NOISE_DESCRIPTION),
    (_set(('result', 'extension_metrics', 'example.coverage', 'gap_mm'), 'wide'), design_result.PLUGIN_METRIC_VALUES),
    (_drop(('result', 'extension_metrics', 'example.symmetry')), design_result.PLUGIN_METRIC_VALUES),
    (_drop(('result', 'extension_metrics')), design_result.PLUGIN_METRIC_VALUES),
    # The relative-against-absolute check applies unchanged.
    (_set(('result', 'nominal', 'field_relative'), 0.5), '绝对指标与相对指标不一致'),
])
def test_each_part_of_a_plugin_record_that_does_not_check_is_refused(change, message):
    assert _refusal(change) == message


# Characters the stored strings may hold: ASCII, then unicode, emoji, control characters, the line and paragraph
# separators JSON.stringify leaves as they are, and what it escapes.
_CHARACTERS = (string.ascii_letters + string.digits + string.punctuation + ' ', 'éßЖ中文', '😀🧠', '\x00\x01\x1f\x7f',
               '\u2028\u2029', '\b\f\n\r\t"\\', '\u00ad\ufeff\U0010fffd')
_LONE = ('\ud800', '\udfff', '\udbff')
_DIGEST = '0123456789abcdef'


def _string(rng: random.Random, size: int = 12) -> str:
    return ''.join(rng.choice(rng.choice(_CHARACTERS)) for _ in range(rng.randint(1, size)))


def _identifier(rng: random.Random) -> str:
    first = string.ascii_letters + '_'
    return rng.choice(first) + ''.join(rng.choice(first + string.digits) for _ in range(rng.randint(0, 8)))


def _distribution(rng: random.Random) -> str:
    """A normalized name: numeric-looking names (array indices for JSON.stringify, and not) among them."""
    if rng.random() < 0.3:
        return rng.choice(('0', '1', '9', '10', '01', '007', '4294967294', '4294967295', '99999999999', str(rng.randrange(10**6))))
    alphabet = string.ascii_lowercase + string.digits
    return '-'.join(''.join(rng.choice(alphabet) for _ in range(rng.randint(1, 6))) for _ in range(rng.randint(1, 3)))


def _random_entry(rng: random.Random):
    """An entry, canonical or not: random parts, 1 to 400 modules, a random order, then up to two changes, each of
    which leaves the entry canonical, or not, or no entry at all."""
    distribution = _distribution(rng)
    count = rng.choice((1, 2, 3, rng.randint(1, 40), rng.randint(1, 400)))
    digest = lambda: ''.join(rng.choice(_DIGEST) for _ in range(64))  # noqa: E731
    code = {'.'.join(_identifier(rng) for _ in range(rng.randint(1, 3))): digest() for _ in range(count)}
    for _ in range(rng.choice((0, 0, 1, 3))):
        path = '/'.join(''.join(rng.choice(string.ascii_letters + string.digits + ' -_.~[]') for _ in range(rng.randint(1, 8)))
                        for _ in range(rng.randint(1, 3)))
        code[f'{distribution}/{path}'] = digest()
    depends = {name: _string(rng) for name in (_distribution(rng) for _ in range(rng.choice((0, 1, 2, 5, 12))))
               if name != distribution}
    entry = {'distribution': distribution, 'version': _string(rng), 'entry_point': f'{_identifier(rng)}.{_identifier(rng)}:{_identifier(rng)}',
             'code': code, 'distributions': depends, 'declaration_sha256': digest()}
    if rng.random() < 0.6:  # the canonical order, by the identity module's rules, or the one it was made in
        from eeglayoutlab.adapters.extensions import identity
        modules = sorted((n for n in code if '/' not in n), key=identity._utf16)
        resources = sorted((n for n in code if '/' in n), key=identity._utf16)
        entry['code'] = {name: code[name] for name in (*modules, *resources)}
        entry['distributions'] = {name: depends[name] for name in identity._js_order(depends)}
    for _ in range(rng.choice((0, 0, 1, 2))):
        entry = rng.choice(_CHANGES)(rng, entry)
    return entry


def _without(entry: dict, member: str) -> dict:
    return {key: value for key, value in entry.items() if key != member}


def _first(entry: dict, member: str):
    return next(iter(entry[member]), None) if isinstance(entry, dict) and isinstance(entry.get(member), dict) else None


def _change(member: str, value):
    return lambda rng, entry: {**entry, member: value(rng, entry) if callable(value) else value} if isinstance(entry, dict) else entry


def _rename(member: str, name):
    """The member's first name replaced by ``name(rng, entry)``, its value kept."""
    def change(rng, entry):
        old = _first(entry, member)
        if old is None:
            return entry
        new = name(rng, entry)
        return {**entry, member: {(new if key == old else key): value for key, value in entry[member].items()}}
    return change


def _revalue(member: str, value):
    def change(rng, entry):
        old = _first(entry, member)
        return entry if old is None else {**entry, member: {**entry[member], old: value(rng, entry)}}
    return change


_CHANGES = (
    _change('version', lambda rng, entry: _string(rng) + rng.choice(_LONE) + _string(rng)),
    _change('version', ''),
    _change('version', 7),
    _change('distribution', lambda rng, entry: rng.choice(('Example', 'a_b', '-a', 'a--b', '', 'ü', 'a.b'))),
    _change('entry_point', lambda rng, entry: rng.choice(('mod', 'a:b:c', ':x', 'ü:x', 'a.:b', '1a:b', ''))),
    _change('code', {}),
    _change('code', []),
    _change('distributions', []),
    _change('distributions', lambda rng, entry: dict(reversed(list(entry['distributions'].items())))
            if isinstance(entry.get('distributions'), dict) else {}),
    _change('code', lambda rng, entry: dict(reversed(list(entry['code'].items()))) if isinstance(entry.get('code'), dict) else {}),
    _rename('code', lambda rng, entry: rng.choice(('1a', 'a..b', 'a.', 'ä', 'a b', 'a-b'))),
    _rename('code', lambda rng, entry: rng.choice(('other-dist/x.json', f"{entry.get('distribution')}/../x", f"{entry.get('distribution')}/a\\b",
                                                   f"{entry.get('distribution')}//x", f"{entry.get('distribution')}/é", f"{entry.get('distribution')}/"))),
    _revalue('code', lambda rng, entry: rng.choice(('A' * 64, 'a' * 63, 'g' * 64, 64, None))),
    _change('declaration_sha256', lambda rng, entry: rng.choice(('A' * 64, 'a' * 63, 'g' * 64, 64, None, ''))),
    _rename('distributions', lambda rng, entry: rng.choice((entry.get('distribution'), 'Upper', 'a_b', '', '-x'))),
    _revalue('distributions', lambda rng, entry: rng.choice(('', 1, None, rng.choice(_LONE), 'v' + rng.choice(_LONE)))),
    lambda rng, entry: {**entry, 'extra': 1} if isinstance(entry, dict) else entry,
    lambda rng, entry: _without(entry, rng.choice(list(entry))) if isinstance(entry, dict) and entry else entry,
    lambda rng, entry: dict(rng.sample(list(entry.items()), len(entry))) if isinstance(entry, dict) else entry,
    lambda rng, entry: [entry],
)


def _entry_cases(count: int = 2000, seed: int = 6):
    """Each fixture's entry, then ``count`` random entries, the same on every run."""
    yield from (item['entry'] for name in fixtures.NAMES for item in stored(name)['result']['provenance']['extensions'].values())
    rng = random.Random(seed)
    for _ in range(count):
        yield _random_entry(rng)


def test_the_service_reads_an_entry_as_the_identity_module_writes_it():
    """The service checks the stored entries by the identity module's formulas, which it may not import (a worker
    runs that module): an entry in its canonical form has that module's digests, and anything else none. Random
    entries, seeded: unicode, emoji, control characters, U+2028, lone surrogates, 1 to 400 modules and numeric-looking
    dependency names, in canonical order or not."""
    from eeglayoutlab.adapters.extensions import identity

    seen = refused = 0
    for entry in _entry_cases():
        try:
            canonical = identity.check_entry(entry)
            expected = ((identity.code_sha256(entry), identity.identity_sha256(entry))
                        if list(canonical) == list(entry) and jsjson.stringify(canonical) == jsjson.stringify(entry)
                        else None)
        except (ValueError, TypeError):
            expected = None
        assert design_result._entry_digests(entry) == expected, entry
        seen += expected is not None
        refused += expected is None
    # Both kinds, each many times over.
    assert seen > 500 and refused > 500, (seen, refused)


def test_the_identity_holds_the_stored_entries_and_a_plugin_result_its_own_format(tmp_path):
    root = tmp_path / 'root'
    library_root(root, runtime_config(str(root.parent)).python)
    # An identity of /2 under a /3 result (re-keyed, so only the plugin check refuses it).
    cache = stored('noise')
    cache['identity'] = {**cache['identity'], 'schema': 'design-evaluation-cache/2'}
    cache['key'] = request_key(normalize_design_request(cache['result']['request'], plugins=True), cache['identity'])
    write_record(root, resum(cache))
    # A /2 result whose request selects no plugin, under a /3 identity.
    plain = stored('metrics')
    del plain['result']['request']['extension_metrics'], plain['result']['extension_metrics']
    plain['result']['provenance'] = {key: value for key, value in plain['result']['provenance'].items()
                                     if key != 'extensions'}
    plain['result']['schema'] = 'design-evaluation/2'
    plain['key'] = request_key(normalize_design_request(plain['result']['request']), plain['identity'])
    write_record(root, resum(plain))
    shelf = library(root)
    listing = shelf.list()
    assert not {cache['key'], plain['key']} & {row['id'] for row in listing['records']}
    assert '一条坐标评价记录未载入：设计记录身份校验失败' in listing['warnings']
    for key in (cache['key'], plain['key']):
        with pytest.raises(DesignRecordError, match='设计记录身份校验失败'):
            design_reception_record(str(root), key, shelf.store, conditions=True)
