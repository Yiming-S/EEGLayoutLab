"""Metric plugins computed by the evaluation's worker (plan 0006, slice 8; design 0006, sections 2, 5 and 7).

- A metric changes no score: the nominal scores and every other member of the result are those of the same request
  without it (P13), with a noise plugin or without one; the result is ``design-evaluation/3`` and holds the outputs as
  ``extension_metrics``, in the declaration's order of each metric's outputs.
- Each metric is constructed and computed once, after the nominal scores, with the evaluated layout (the candidate's
  evaluated coordinates and fields, the reference's, the sources and weights, the nominal scores and the noise
  description of ``provenance.noise_model``) and a seed of its own: ``running.metric_seed`` of the request's seed, its
  id and its canonical options, whatever else is selected and in whatever order.
- Several metrics, in any order given: one canonical request and key; a metric selected twice, or more than
  ``PLUGIN_METRICS_LIMIT``, is refused before anything is queued. A noise plugin and metrics run in one worker, from
  one distribution or several.
- Outputs that are not exactly the declared ones, each a finite real number or ``None``, fail the job with
  ``invalid_outputs``; each other failure of design 0006, section 7 with its reason; none leaves a record. A
  ``PluginOptionError`` is ``invalid_options``.
- A produced record has the members of ``contracts/fixtures/plugin-records/metrics.json`` and ``both.json`` (slice 6),
  and slice 6's readers accept it.
- Metrics never enter the Pareto ranking (``PARETO_OBJECTIVES``, ``api.rank_results``; P13).

The plugins are installed in scratch environments only (``tests/plugins/metric_support.py``).
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
import pytest

from eeglayoutlab.adapters.extensions import identity, running
from eeglayoutlab.jobs import design_result
from eeglayoutlab.jobs.design_result import DesignResultError, normalize_design_request, validate_design_result
from eeglayoutlab.jobs.identity import request_key
from eeglayoutlab.plugins import EvaluatedLayout
from eeglayoutlab.schemas import jsjson
from plugins import metric_support as ms
from plugins import noise_support as ns
from plugins.probe_support import Scratch, distribution, enable_directly

SPREAD, ECHO, INSPECTS = 'metrics:s8.spread', 'metrics:s8.echo', 'metrics:s8.inspects'
# The members of a result that a metric plugin may add to or change: everything else is the request's without it.
ADDED = ('schema', 'request', 'elapsed_seconds', 'extension_metrics')


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    ns.records_in_data_dir(monkeypatch)
    return Scratch(tmp_path)


@pytest.fixture
def plugin_python(scratch, tmp_path):
    return ms.install(scratch, tmp_path, with_noise=True)[1]


def _without_metrics(result: dict) -> dict:
    """``result`` without what metric plugins add: its schema, request, elapsed time, ``extension_metrics`` and their
    entries of ``provenance.extensions`` (which goes when nothing is left)."""
    out = {name: value for name, value in result.items() if name not in ADDED}
    provenance = dict(out['provenance'])
    kept = {key: entry for key, entry in provenance.pop('extensions', {}).items() if not key.startswith('metrics:')}
    if kept:
        provenance['extensions'] = kept
    out['provenance'] = provenance
    return out


@ns.REAL_BANK
@pytest.mark.parametrize('noise', [None, 's7.exponential'])
def test_metrics_change_no_score_and_no_other_member(plugin_python, noise):
    design = ns.bank_design()
    plain = ns.cli(plugin_python, ns.request(design, noise))
    record = ns.cli(plugin_python, ms.request(design, ['s8.spread', 's8.echo', ('s8.inspects', {})], noise))
    result, base = record['result'], plain['result']
    assert (result['schema'], record['identity']['schema']) == ('design-evaluation/3', 'design-evaluation-cache/3')
    assert base['schema'] == ('design-evaluation/2' if noise is None else 'design-evaluation/3')
    # P13: the nominal scores, the coordinates and every other member, bit for bit.
    assert result['nominal'] == base['nominal']
    assert jsjson.stringify(_without_metrics(result)) == jsjson.stringify(_without_metrics(base))
    # The outputs: each metric's in the declaration's order, after the provenance.
    names = list(result)
    assert names.index('extension_metrics') == names.index('provenance') + 1
    outputs = result['extension_metrics']
    assert list(outputs) == ['s8.echo', 's8.inspects', 's8.spread']
    assert list(outputs['s8.spread']) == ['spread_mm', 'tail'] and outputs['s8.spread']['spread_mm'] > 0
    assert outputs['s8.spread']['tail'] == result['nominal']['sensitivity_tail']
    assert outputs['s8.echo'] == {name: result['nominal'].get(name) for name in sorted(EvaluatedLayout.SCORES)}
    # Its own seed, from the request's seed, its id and its canonical options; a draw from it.
    seed = running.metric_seed(42, 's8.inspects', {'scale': 1})  # its canonical options: the default written in
    assert outputs['s8.inspects'] == {'draw': float(np.random.default_rng(seed).random()), 'seed': float(seed)}
    # Each constructed and computed once, after the noise plugin's last call, with the evaluated layout.
    extensions = result['provenance']['extensions']
    assert list(extensions) == sorted(extensions) == sorted([SPREAD, ECHO, INSPECTS]
                                                            + ([f'noise_models:{noise}'] if noise else []))
    assert list(record['identity']['extensions']) == list(extensions)
    described = extensions[INSPECTS]['describe']
    count = len(design['xyz_mm'])
    sources, generation = result['provenance']['source_count'], result['provenance']['generation_count']
    assert described['shapes'] == {
        'xyz_mm': [count, 3], 'regions': [count], 'field': [count, sources], 'generation_field': [count, generation],
        'reference_xyz_mm': [64, 3], 'reference_field': [64, sources], 'reference_generation_field': [64, generation],
        'source_xyz_mm': [sources, 3], 'generation_xyz_mm': [generation, 3], 'source_weights': [sources],
        'generation_weights': [generation]}
    assert described['regions'] == [count // 2, count - count // 2]
    assert described['noise'] == result['provenance']['noise_model']
    calls = [extensions[key]['describe']['calls'] for key in (ECHO, INSPECTS, SPREAD)]
    assert calls == [3, 3, 3]  # one module: the three calls, one each, before the first describe()
    validate_design_result(result, record['request'])


@ns.REAL_BANK
def test_a_metric_reads_the_evaluated_coordinates(plugin_python):
    """``layout.xyz_mm`` is the evaluated candidate (the bank's vertices the design projects to), whose spread the
    metric gives; its option scales it."""
    design = ns.bank_design()
    record = ns.cli(plugin_python, ms.request(design, [('s8.spread', {'scale': 2})]))
    result = record['result']
    xyz = np.asarray(result['evaluated_xyz_mm'])
    spread = float(np.linalg.norm(xyz - xyz.mean(axis=0), axis=1).mean())
    assert math.isclose(result['extension_metrics']['s8.spread']['spread_mm'], 2 * spread, rel_tol=1e-12)
    assert record['request']['extension_metrics'] == [{'id': 's8.spread', 'options': {'scale': 2}}]


@ns.REAL_BANK
def test_numbers_of_numpy_and_integers_are_written_as_numbers(plugin_python):
    record = ns.cli(plugin_python, ms.request(ns.bank_design(), ['s8.wide']))
    outputs = record['result']['extension_metrics']['s8.wide']
    assert outputs == {'count': 16, 'half': 0.5, 'small': 3}
    # That they become floats is ``test_outputs_are_exactly_the_declared_ones...``'s: the record's reader gives every
    # JSON number as a float, whatever the worker wrote.


# --- Several metrics, reordered and repeated ----------------------------------------------------------------------

@ns.REAL_BANK
def test_several_metrics_in_any_order_are_one_request_and_one_key(plugin_python):
    design = ns.bank_design()
    first, _ = ns.service(plugin_python, ms.request(design, ['s8.spread', 's8.inspects']))
    second, jobs = ns.service(plugin_python, ms.request(design, ['s8.inspects', 's8.spread']))
    assert first.status == 'completed', first.message
    assert first.key == second.key and second.cached
    record = ns.stored(first.key)
    assert [item['id'] for item in record['result']['request']['extension_metrics']] == ['s8.inspects', 's8.spread']
    assert record['result']['request']['extension_metrics'][1]['options'] == {'scale': 1}  # its default written in
    # Each metric's seed is its own: the same alone, with another metric, or listed first or last.
    alone = ns.cli(plugin_python, ms.request(design, ['s8.inspects']))
    assert alone['result']['extension_metrics']['s8.inspects'] == \
        record['result']['extension_metrics']['s8.inspects']
    assert alone['key'] != first.key


@pytest.mark.parametrize('metrics, message', [
    (['s8.spread', 's8.spread'], design_result.PLUGIN_METRICS_TWICE),
    ([('s8.spread', {}), ('s8.spread', {'scale': 2})], design_result.PLUGIN_METRICS_TWICE),
    ([f's8.m{index}' for index in range(design_result.PLUGIN_METRICS_LIMIT + 1)], design_result.PLUGIN_METRICS_COUNT),
])
def test_a_metric_selected_twice_or_too_many_metrics_are_refused_before_anything_is_queued(scratch, tmp_path,
                                                                                           metrics, message):
    from eeglayoutlab.server.routes.compute import public_failure

    raw = ms.request(ns.bank_design() if ns.BANK.is_file() else _synthetic_design(), metrics)
    with pytest.raises(DesignResultError) as refused:
        ns.service(str(tmp_path / 'no-such-python'), raw)
    assert str(refused.value) == message
    assert public_failure(refused.value) == (400, message)


def _synthetic_design() -> dict:
    return {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 's8',
            'xyz_mm': [[10.0 * index, 0.0, 50.0] for index in range(16)], 'region_indices': [0] * 8 + [1] * 8}


@pytest.mark.parametrize('member, value', [('head_id', ''), ('head_id', None), ('data_prior', None),
                                           ('conductivity_scenario', ''), ('robustness', False)])
def test_a_bounded_member_given_empty_is_out_of_a_plugins_bounds_for_both_readers(member, value):
    """A request that selects a plugin (metrics, or a noise plugin) and gives ``head_id``, ``data_prior``,
    ``conductivity_scenario`` or ``robustness`` at all, even empty, is refused alike by the service's reader and by
    the schema's model (the OpenAPI type), ``PLUGIN_BOUNDS``; without a plugin an empty member is no member."""
    from pydantic import ValidationError
    from eeglayoutlab.schemas.design_evaluation import DesignEvaluationRequest

    design = _synthetic_design()
    for raw in (ms.request(design, ['s8.spread']), ns.request(design)):
        raw = {**raw, member: value}
        with pytest.raises(DesignResultError, match=design_result.PLUGIN_BOUNDS):
            normalize_design_request(raw)
        with pytest.raises(ValidationError, match=design_result.PLUGIN_BOUNDS):
            DesignEvaluationRequest.model_validate(raw)
    DesignEvaluationRequest.model_validate({**ns.request(design, None), member: value})


@ns.REAL_BANK
@pytest.mark.parametrize('noise', ['s8.noise', 's7.exponential'])
def test_a_noise_plugin_and_metrics_run_in_one_worker(plugin_python, noise):
    """A noise plugin and metrics, of one distribution (``s8-metrics``: its noise model and metrics share a module)
    or of two (``s7-noise`` and ``s8-metrics``): one worker computes them, the noise plugin's calls first; the scores
    are those of the noise plugin alone."""
    design = ns.bank_design()
    alone = ns.cli(plugin_python, ns.request(design, noise))
    record = ns.cli(plugin_python, ms.request(design, ['s8.spread'], noise))
    assert record['result']['nominal'] == alone['result']['nominal']
    key = f'noise_models:{noise}'
    extensions = record['result']['provenance']['extensions']
    assert list(extensions) == [SPREAD, key] == list(record['identity']['extensions'])
    assert record['request']['noise_model']['id'] == noise and list(record['request'])[-1] == 'extension_metrics'
    if noise == 's8.noise':  # one module: the noise model's two calls (reference, candidate) and the metric's
        assert extensions[key]['describe']['calls'] == extensions[SPREAD]['describe']['calls'] == 3
    else:
        assert extensions[SPREAD]['describe']['calls'] == 1
        assert extensions[key]['describe']['calls'] == 2


# Two distributions, one of which requires the other (the plugin runtime's fix round, T3): ``s8-base`` gives the
# metric ``s8.base`` (7), whose module ``s8base`` also holds ``VALUE`` (13), and ``s8.other`` (5) in a module of its
# own; ``s8-user`` requires ``s8-base`` and gives metrics that read ``s8base.VALUE``: ``s8.a_user`` and ``s8.z_user``
# (one class, whose ids sort before and after ``s8.base``) import it when they compute, ``s8.a_eager``'s module (14)
# when it is loaded. ``s8base`` is the entry ``s8.base``'s own module, a module of the other entries' dependency, and
# for ``s8.other`` a module of its distribution that is not its code.
_VALUE_METRIC = '''
class {name}:
    api = '>=1.0.0,<2.0.0'
    label = {{'en': '{name}'}}
    description = {{'en': 'A metric of two distributions, one requiring the other.'}}
    option_schema = {{'type': 'object', 'additionalProperties': False, 'properties': {{}}}}
    capabilities = {{}}
    outputs = {{'value': {{'label': {{'en': 'Value'}}, 'unit': '', 'direction': 'none'}}}}

    def __init__(self, options):
        pass

    def compute(self, layout):
        {body}

    def describe(self):
        return {{}}
'''
DEPENDENT_FILES = {
    'base': {'s8base.py': 'VALUE = 13\n' + _VALUE_METRIC.format(name='Base', body="return {'value': 7.0}"),
             's8other.py': _VALUE_METRIC.format(name='Other', body="return {'value': 5.0}")},
    'user': {
        's8user.py': _VALUE_METRIC.format(name='User', body="import s8base\n        "
                                                            "return {'value': float(s8base.VALUE)}"),
        's8eager.py': 'import s8base\n' + _VALUE_METRIC.format(name='Eager',
                                                               body="return {'value': float(s8base.VALUE) + 1}"),
    },
}


def _dependent_distributions(scratch, tmp_path) -> str:
    """A scratch environment with ``s8-base`` and ``s8-user`` installed and enabled; its interpreter."""
    return _dependent_environment(scratch, tmp_path)[1]


def _dependent_environment(scratch, tmp_path) -> tuple:
    """``(site, interpreter)`` of ``_dependent_distributions``'s environment."""
    env, interpreter = ns.install(scratch, tmp_path, enable=False)
    site = scratch.site(env)
    distribution(site, 's8-base', '0.1.0', files=DEPENDENT_FILES['base'],
                 points={'metrics': {'s8.base': 's8base:Base', 's8.other': 's8other:Other'}})
    distribution(site, 's8-user', '0.1.0', files=DEPENDENT_FILES['user'], requires=['s8-base'], points={'metrics': {
        's8.a_user': 's8user:User', 's8.z_user': 's8user:User', 's8.a_eager': 's8eager:Eager'}})
    enable_directly(interpreter, ['s8-base', 's8-user'])
    return site, interpreter


@ns.REAL_BANK
def test_metrics_of_a_distribution_and_of_one_requiring_it_run_together_on_every_path(scratch, tmp_path):
    """``s8.base`` with a metric of ``s8-user``, which requires ``s8-base``: whichever runs first, and whether the
    module ``s8base`` is first imported as the entry ``s8.base``'s own code or as the other's dependency, one request
    gives the same outputs and the same entries through the command line (one worker) and the Python interface (in one
    call, and over several calls in one process, in either order); each entry is the one it has alone (T3: the first
    entry's dependency's module, imported by its call, was ``origin`` for the second)."""
    interpreter = _dependent_distributions(scratch, tmp_path)
    design = ns.bank_design()
    user_first = ms.request(design, ['s8.a_user', 's8.base'])  # the dependency's module imported by s8.a_user first
    base_first = ms.request(design, ['s8.base', 's8.z_user'])  # s8.base's own module, then a dependency's
    records = [ns.cli(interpreter, raw) for raw in (user_first, base_first)]
    assert [record['result']['extension_metrics'] for record in records] == [
        {'s8.a_user': {'value': 13}, 's8.base': {'value': 7}}, {'s8.base': {'value': 7}, 's8.z_user': {'value': 13}}]
    keywords = {name: ns.api_keywords(ms.request(design, [name]))
                for name in ('s8.a_user', 's8.other', 's8.base', 's8.z_user')}
    # One process each: the dependent first, then s8.other and s8.base, then both; s8.base first; s8.a_eager loaded
    # first.
    processes = [ns.api(interpreter, [keywords['s8.a_user'], keywords['s8.other'], keywords['s8.base'],
                                      ns.api_keywords(user_first)]),
                 ns.api(interpreter, [keywords['s8.base'], keywords['s8.z_user'], ns.api_keywords(base_first)]),
                 ns.api(interpreter, [ns.api_keywords(ms.request(design, ['s8.a_eager', 's8.base']))])]
    assert all('value' in answer for answers in processes for answer in answers), processes
    assert [[answer['value']['extension_metrics'] for answer in answers] for answers in processes] == [
        [{'s8.a_user': {'value': 13}}, {'s8.other': {'value': 5}}, {'s8.base': {'value': 7}},
         records[0]['result']['extension_metrics']],
        [{'s8.base': {'value': 7}}, {'s8.z_user': {'value': 13}}, records[1]['result']['extension_metrics']],
        [{'s8.a_eager': {'value': 14}, 's8.base': {'value': 7}}]]
    # The entries: through both paths alike, each the one it has alone.
    alone = {key: item['entry'] for answer in (*processes[0][:-1], *processes[1][:-1])
             for key, item in answer['value']['provenance']['extensions'].items()}
    for record, answer in zip(records, (processes[0][-1], processes[1][-1])):
        extensions = record['result']['provenance']['extensions']
        assert answer['value']['provenance']['extensions'] == extensions
        assert list(record['identity']['extensions']) == list(extensions)
        assert {key: item['entry'] for key, item in extensions.items()} == {key: alone[key] for key in extensions}


@ns.REAL_BANK
def test_a_module_edited_after_another_plugin_imported_it_is_not_adopted(scratch, tmp_path):
    """One process: ``s8.a_user`` imports ``s8base`` as its dependency's module; ``s8base.py`` is then edited (7 to 8)
    and ``s8.base`` asked for. The module in memory is the old code, so ``s8.base`` is not computed with it under the
    edited file's digest: its load in the process fails ``changed``, which the interface's listing gives as the
    entry's refusal, ``changed_during_probe`` (review of the fix round: it gave 7 and named the new file's digest)."""
    site, interpreter = _dependent_environment(scratch, tmp_path)
    design = ns.bank_design()
    module = site / 's8base.py'
    assert module.is_file(), module
    answers = ns.api(interpreter, [ns.api_keywords(ms.request(design, [name])) for name in ('s8.a_user', 's8.base')],
                     edit_after_first=[str(module), "return {'value': 7.0}", "return {'value': 8.0}"])
    assert answers[0]['value']['extension_metrics'] == {'s8.a_user': {'value': 13}}, answers
    assert (answers[1].get('error'), answers[1].get('reason')) == ('PluginSelectionError', 'refused'), answers
    assert 'changed_during_probe' in answers[1]['message'], answers


LONG_PROCESS = r'''
import json, sys
from eeglayoutlab.adapters.extensions import running

item = next(item for item in running.installed_listing() if (item['group'], item['name']) == ('metrics', 's8.spread'))
sizes = []
for _ in range(json.loads(sys.argv[1])):
    held = running.in_process('metrics', 's8.spread', item['distribution'], item['version'], item['location'],
                              item['source'])
    sizes.append([len(held._loaded.ignored), len(held._loaded.modules)])
print(json.dumps(sizes))
'''


def test_what_a_long_process_keeps_of_a_plugins_blocks_does_not_grow_with_its_calls(scratch, tmp_path):
    """The Python interface in a long process: every call runs blocks of the plugin's code (here the declaration read
    again), each under a fresh bytecode prefix removed at its end. What the loaded plugin keeps of them, the modules
    its code imported and the prefixes they were imported under, which its audit reads at every call, stays as the
    first call left it (T10: three prefixes more at every call, never cleared)."""
    interpreter = ms.install(scratch, tmp_path)[1]
    sizes = ns.script(interpreter, LONG_PROCESS, 30)
    assert sizes[0][1] >= 1 and sizes[-1] == sizes[0], sizes


# --- Failures -----------------------------------------------------------------------------------------------------

# The failures of design 0006, section 7 a metric can cause, each by the plugin that causes it: (entry point, reason).
FAILURES = [
    ('s8.not_finite', 'invalid_outputs'), ('s8.infinite', 'invalid_outputs'), ('s8.missing', 'invalid_outputs'),
    ('s8.extra', 'invalid_outputs'), ('s8.text', 'invalid_outputs'), ('s8.boolean', 'invalid_outputs'),
    ('s8.huge', 'invalid_outputs'), ('s8.not_mapping', 'invalid_outputs'),
    ('s8.raises', 'plugin_failed'), ('s8.refuses', 'invalid_options'), ('s8.compute_refuses', 'invalid_options'),
    ('s8.describes_path', 'invalid_describe'), ('s8.names_path', 'invalid_outputs'),
    ('s8.names_surrogate', 'invalid_outputs'),
]


@ns.REAL_BANK
@pytest.mark.parametrize('plugin, reason', FAILURES)
def test_each_failure_fails_the_job_with_its_reason_and_leaves_no_record(plugin_python, plugin, reason):
    job, jobs = ns.service(plugin_python, ms.request(ns.bank_design(), ['s8.spread', plugin]))
    assert job.status == 'failed' and job.result is None
    assert f'原因 {reason}' in job.message and plugin in job.message, job.message
    for private in ('/private/path', '/Users/someone', 'Traceback'):
        assert private not in job.message, job.message
    assert ns.stored(job.key) is None
    if reason in ('plugin_failed', 'invalid_options'):  # the plugin's own words: the job's diagnostics alone
        assert 'Traceback' in job.stderr and f'plugin metrics:{plugin}: {reason}' in job.stderr


def test_the_reason_of_outputs_has_its_public_text():
    assert running.REASONS['invalid_outputs'] == '插件指标返回的输出无效'
    refused = running.PluginRunError('invalid_outputs', 'metrics:x.y', 'spread_mm: not finite')
    assert str(refused).startswith('插件指标返回的输出无效（插件 metrics:x.y，原因 invalid_outputs')


OUTPUTS = ('a_mm', 'b')


@pytest.mark.parametrize('value, problem', [
    ({'b': 1.0, 'a_mm': None}, None), ({'a_mm': 1, 'b': np.float64(2.5)}, None),
    ({'a_mm': np.int32(-3), 'b': np.float32(0.25)}, None), ({'a_mm': -0.0, 'b': 1e308}, None),
    ({'a_mm': np.longlong(-3), 'b': np.ulonglong(4)}, None), ({'a_mm': np.intc(1), 'b': np.float16(0.5)}, None),
    ({'a_mm': np.longdouble(1.0), 'b': 1.0}, 'a_mm'), ({'a_mm': np.timedelta64(1, 's'), 'b': 1.0}, 'a_mm'),
    ({'a_mm': 1.0}, 'missing'), ({'a_mm': 1.0, 'b': 2.0, 'c': 3.0}, '1 not declared'),
    # The plugin's own names are never echoed (they are its text): an undeclared one is counted or called so.
    ({'a_mm': 1.0, 'b': 2.0, '/Users/someone/private/path': 3.0, '\ud800': None}, '2 not declared'),
    ({'a_mm': 1.0, 'b': 2.0, '/Users/someone/private/path': 'x'}, 'an output not declared: not a number'),
    ({'a_mm': 1.0, 'b': 2.0, 'x' * 10 ** 6: 10 ** 400}, 'an output not declared: not finite'),
    ({'a_mm': float('nan'), 'b': 1.0}, 'a_mm'),
    ({'a_mm': float('inf'), 'b': 1.0}, 'a_mm'), ({'a_mm': True, 'b': 1.0}, 'a_mm'), ({'a_mm': '1', 'b': 1.0}, 'a_mm'),
    ({'a_mm': 10 ** 400, 'b': 1.0}, 'a_mm'), ({'a_mm': np.bool_(True), 'b': 1.0}, 'a_mm'),
    ({'a_mm': 1j, 'b': 1.0}, 'a_mm'), ({'a_mm': np.array(1.0), 'b': 1.0}, 'a_mm'), ({'a_mm': [1.0], 'b': 1.0}, 'a_mm'),
    ([('a_mm', 1.0), ('b', 2.0)], 'mapping'), (None, 'mapping'), ({1: 1.0, 'b': 2.0}, 'name'),
])
def test_outputs_are_exactly_the_declared_ones_each_a_finite_real_or_none(value, problem):
    copied, refused = running._copy_outputs(value, OUTPUTS)
    if refused is None:
        checked, refused = running.checked_outputs(copied, OUTPUTS)
    if refused is not None:
        assert len(refused) < 200 and '/Users' not in refused and '\ud800' not in refused and 'xxx' not in refused
    if problem is None:
        assert refused is None
        assert list(checked) == list(OUTPUTS)
        assert all(item is None or type(item) is float for item in checked.values())
        assert [checked[name] for name in OUTPUTS] == [None if value[name] is None else float(value[name])
                                                       for name in OUTPUTS]
    else:
        assert refused is not None and problem in refused, refused


def test_a_metrics_seed_is_its_own():
    """``sha256(SEED_DOMAIN + text)``, the first 8 bytes big-endian, masked to 53 bits: ``text`` the declaration text
    (``JSON.stringify``, keys sorted) of ``{"id", "options", "seed"}``. Independent of other metrics and of order (it
    names nothing else), equal for options written alike (30 and 30.0), different for another metric, other options
    or another seed; nonnegative and at most 2^53 - 1."""
    text = '{"id":"x.y","options":{"a":30,"b":"z"},"seed":42}'
    expected = int.from_bytes(hashlib.sha256(b'eeglayoutlab/metric-seed/1\x00' + text.encode()).digest()[:8],
                              'big') & (2 ** 53 - 1)
    assert running.SEED_DOMAIN == b'eeglayoutlab/metric-seed/1\x00'
    assert identity.declaration_text({'seed': 42, 'options': {'b': 'z', 'a': 30}, 'id': 'x.y'}) == text.encode()
    assert running.metric_seed(42, 'x.y', {'b': 'z', 'a': 30}) == expected
    assert running.metric_seed(42, 'x.y', {'a': 30.0, 'b': 'z'}) == expected
    seen = {expected}
    for other in ((43, 'x.y', {'a': 30, 'b': 'z'}), (42, 'x.z', {'a': 30, 'b': 'z'}), (42, 'x.y', {'a': 31, 'b': 'z'}),
                  (42, 'x.y', {})):
        seen.add(running.metric_seed(*other))
    assert len(seen) == 5
    for seed in range(0, 2 ** 31, 2 ** 25):
        value = running.metric_seed(seed, 'x.y', {})
        assert type(value) is int and 0 <= value <= 2 ** 53 - 1


def test_the_bounds_are_one_for_the_schema_the_readers_and_the_worker():
    from eeglayoutlab.schemas import options
    from eeglayoutlab.workflows import design_evaluation

    assert options.PLUGIN_METRICS_LIMIT == design_result.PLUGIN_METRICS_LIMIT == \
        design_evaluation.PLUGIN_METRICS_LIMIT == 8
    assert options.PLUGIN_METRICS_TWICE == design_result.PLUGIN_METRICS_TWICE
    assert options.PLUGIN_METRICS_COUNT == design_result.PLUGIN_METRICS_COUNT == '一次评价最多选择8个插件指标'


def test_a_stored_record_with_more_metrics_than_the_bound_is_refused():
    from service.plugin_records_support import FIXTURES

    cache = jsjson.parse((FIXTURES / 'metrics.json').read_text(encoding='utf-8'))
    request = cache['result']['request']
    listed = [{'id': f'example.m{index}', 'options': {}} for index in range(design_result.PLUGIN_METRICS_LIMIT + 1)]
    with pytest.raises(DesignResultError) as refused:
        normalize_design_request({**request, 'extension_metrics': listed}, plugins=True)
    assert str(refused.value) == design_result.PLUGIN_METRICS_COUNT
    # At the bound, the shape is read (and the record's declarations checked later).
    assert len(normalize_design_request({**request, 'extension_metrics': listed[:-1]}, plugins=True)[
        'extension_metrics']) == design_result.PLUGIN_METRICS_LIMIT
    # A stored record's metrics are read as stored: unsorted or repeated is no canonical record.
    for wrong in (listed[1::-1], [listed[0], listed[0]]):
        with pytest.raises(DesignResultError) as refused:
            normalize_design_request({**request, 'extension_metrics': wrong}, plugins=True)
        assert str(refused.value) == design_result.PLUGIN_METRICS_FORMAT


# --- The produced records ----------------------------------------------------------------------------------------

def _paths(value, path=()):
    """The member paths of ``value``, in order; a map whose names are data (a plugin's code and dependencies, the
    plugin entries by key) as one path."""
    if isinstance(value, dict):
        if path and path[-1] in ('code', 'distributions'):
            return [(*path, '{}')]
        return [found for name, member in value.items() for found in _paths(member, (*path, name))]
    return [path]


def _entry_members(entry: dict) -> list:
    """The member paths of an entry of ``provenance.extensions`` that every plugin of its group has: the declaration
    to its own members (its options and outputs are the plugin's), and no ``describe()`` (the plugin's own)."""
    found = []
    for path in _paths(entry):
        path = path[:2] if path[0] == 'declaration' else path
        if path[0] != 'describe' and path not in found:
            found.append(path)
    return found


@ns.REAL_BANK
@pytest.mark.parametrize('fixture', ['metrics', 'both'])
def test_a_produced_record_has_the_members_of_the_fixture_and_the_readers_accept_it(plugin_python, fixture):
    """The ``cache.json`` the service writes for metrics (and a noise plugin, for ``both``) has the members of
    ``contracts/fixtures/plugin-records/<fixture>.json`` (slice 6) where the plugins are: the record's, the
    identity's and the result's members in their order, the request's ``extension_metrics`` last, the entries of
    ``provenance.extensions`` (in key order, the metrics' before the noise model's) and ``extension_metrics`` after
    the provenance. Slice 6's readers accept it: the request read as a stored one, its key, the result's checks, the
    identity's entries, and the library's summary of its plugins."""
    from service.plugin_records_support import FIXTURES

    noise = 's7.exponential' if fixture == 'both' else None
    raw = ms.request(ns.bank_design(), ['s8.spread', 's8.inspects'], noise, {'length_mm': 30} if noise else None)
    job, jobs = ns.service(plugin_python, raw)
    assert job.status == 'completed', job.message
    produced = ns.stored(job.key)
    held = json.loads((FIXTURES / f'{fixture}.json').read_text(encoding='utf-8'))
    assert list(produced) == list(held)
    assert list(produced['identity']) == list(held['identity'])
    assert [key.split(':')[0] for key in produced['identity']['extensions']] == \
        [key.split(':')[0] for key in held['identity']['extensions']]
    for made, expected in zip(produced['identity']['extensions'].values(), held['identity']['extensions'].values()):
        assert _paths(made) == _paths(expected)
    made, stored = produced['result'], held['result']
    assert list(made) == list(stored) and list(made['nominal']) == list(stored['nominal'])
    assert list(made['request']) == list(stored['request'])
    assert [list(item) for item in made['request']['extension_metrics']] == [['id', 'options']] * 2
    assert [name for name in made['provenance'] if name in stored['provenance']] == list(stored['provenance'])
    assert list(made['provenance'])[-1] == 'extensions'
    assert [key.split(':')[0] for key in made['provenance']['extensions']] == \
        [key.split(':')[0] for key in stored['provenance']['extensions']]
    for used, kept in zip(made['provenance']['extensions'].values(), stored['provenance']['extensions'].values()):
        assert _entry_members(used) == _entry_members(kept)
    assert list(made['extension_metrics']) == ['s8.inspects', 's8.spread']
    assert list(made['extension_metrics']['s8.spread']) == list(
        made['provenance']['extensions'][SPREAD]['declaration']['outputs'])
    # The readers of slice 6.
    request = normalize_design_request(made['request'], plugins=True)
    assert request == made['request'] and request_key(request, produced['identity']) == produced['key']
    validate_design_result(made, request)
    jobs.validate(made, made['request'])
    assert design_result.plugin_identity_matches(produced['identity'], made)
    summary = design_result.plugin_summary(made)
    assert list(summary) == list(made['provenance']['extensions'])
    assert list(summary[SPREAD]['outputs']) == ['spread_mm', 'tail']
    assert summary[SPREAD]['options'] == {'scale': {'label': {'en': 'Scale'}, 'value': 1}}


# --- Ranking ------------------------------------------------------------------------------------------------------

def test_metrics_never_enter_the_ranking():
    """``PARETO_OBJECTIVES`` names no metric plugin's output, and ``api.rank_results`` ranks results with metric
    outputs exactly as the same results without them (P13): a metric's direction is the plugin's word, never an
    objective."""
    from eeglayoutlab import api
    from eeglayoutlab.core.decision.eligibility import OBJECTIVE_IDS, PARETO_OBJECTIVES
    from service.plugin_records_support import FIXTURES

    assert [item['id'] for item in PARETO_OBJECTIVES] == list(OBJECTIVE_IDS) == [
        'field', 'sensitivity', 'localization', 'p90', 'area', 'electrode_count', 'dropout', 'dropout_eighth',
        'impedance', 'replacement']
    result = jsjson.parse((FIXTURES / 'metrics.json').read_text(encoding='utf-8'))['result']
    better = jsjson.parse(jsjson.stringify(result))
    better['extension_metrics'] = {'example.coverage': {'area_cm2': 1e9, 'gap_mm': 0.0},
                                   'example.symmetry': {'index': 1.0}}
    worse = jsjson.parse(jsjson.stringify(result))
    worse['nominal']['field_relative'] = result['nominal']['field_relative'] / 2
    plain = [{name: value for name, value in item.items() if name != 'extension_metrics'} for item in (better, worse)]
    for objectives in (None, 'field,sensitivity,localization,p90,area,electrode_count'):
        ranked = api.rank_results([better, worse], objectives=objectives)
        assert ranked == api.rank_results(plain, objectives=objectives)
        assert 'extension' not in json.dumps(ranked) and 'coverage' not in json.dumps(ranked)
    with pytest.raises(ValueError):
        api.rank_results([better, worse], objectives='example.coverage')
