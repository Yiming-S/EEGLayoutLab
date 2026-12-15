"""A noise-model plugin computed by the evaluation's worker (plan 0006, slice 7; design 0006, sections 2, 5 and 7).

- The field and sensitivity scores of a request with a noise plugin are those of independent noise, bit for bit (H1,
  P2): only the localization scores change.
- Each failure of design 0006, section 7 fails the job with its reason, leaves no record and says nothing private in
  the public message (the plugin's message and traceback go to the job's standard error); a ``PluginOptionError`` is
  ``invalid_options``.
- The calibration is checked for the reference and the candidate separately: ``marginal`` on every call,
  ``contrast_power`` at the reference; ``changes_power`` neither. A candidate that is the reference is one call.
- A plugin that draws from the global ``random`` and ``numpy.random`` streams leaves the host's results unchanged.
- ``describe()``: the worker and the readers of records hold it to one bound (``running.describe_refusal`` and
  ``design_result.describe_refusal``, equal on a corpus); a path in it is refused.
- The covariance tolerances (``running.TOLERANCE``) hold for the built-in models, measured at standard64 and K = 8.

The plugins are installed in scratch environments only (``tests/plugins/noise_support.py``).
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from eeglayoutlab.adapters.extensions import running
from eeglayoutlab.jobs import design_result
from eeglayoutlab.jobs.design_result import validate_design_result
from plugins import noise_support as ns
from plugins.probe_support import ROOT, Scratch

FIELD_SCORES = ('field_relative', 'field_absolute', 'reference_field_absolute', 'sensitivity_tail',
                'reference_sensitivity_tail')
LOCALIZATION = ('localization_relative', 'median_mm', 'p90_mm')


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    ns.records_in_data_dir(monkeypatch)
    return Scratch(tmp_path)


@pytest.fixture
def plugin_python(scratch, tmp_path):
    return ns.install(scratch, tmp_path)[1]


@ns.REAL_BANK
def test_the_field_and_sensitivity_scores_are_those_of_independent_noise(plugin_python):
    design = ns.bank_design()
    iid = ns.cli(plugin_python, ns.request(design, None))['result']
    record = ns.cli(plugin_python, ns.request(design, 's7.exponential', {'length_mm': 30}))
    result = record['result']
    assert (result['schema'], record['identity']['schema']) == ('design-evaluation/3', 'design-evaluation-cache/3')
    assert iid['schema'] == 'design-evaluation/2'
    nominal, base = result['nominal'], iid['nominal']
    assert [nominal[name] for name in FIELD_SCORES if name in base] == [base[name] for name in FIELD_SCORES
                                                                        if name in base]
    assert [name for name in FIELD_SCORES if name in base]
    assert any(nominal[name] != base[name] for name in LOCALIZATION)
    assert result['evaluated_xyz_mm'] == iid['evaluated_xyz_mm']
    assert result['provenance']['noise_model'] == {'kind': 'plugin', 'id': 's7.exponential',
                                                   'calibration': 'marginal', 'applies_to': ['localization']}
    assert record['request']['noise_model'] == {'kind': 'plugin', 'id': 's7.exponential',
                                                'options': {'length_mm': 30, 'rho': 0.5}}
    extensions = result['provenance']['extensions']
    assert list(extensions) == ['noise_models:s7.exponential'] and list(result['provenance'])[-1] == 'extensions'
    entry = extensions['noise_models:s7.exponential']
    assert list(entry) == list(design_result.PLUGIN_ENTRY_MEMBERS)
    assert entry['entry'] == record['identity']['extensions']['noise_models:s7.exponential']
    # A reference and a candidate: two calls, the reference's first.
    assert entry['describe'] == {'form': 'exponential', 'formula': 'sigma^2 ((1 - rho) I + rho exp(-d / L))',
                                 'calls': 2, 'reference_calls': 1}
    validate_design_result(result, record['request'])


@ns.REAL_BANK
def test_a_candidate_that_is_the_reference_is_one_call_at_the_reference(plugin_python):
    record = ns.cli(plugin_python, ns.request(ns.reference_design(), 's7.contrast_power'))
    describe = record['result']['provenance']['extensions']['noise_models:s7.contrast_power']['describe']
    assert (describe['calls'], describe['reference_calls']) == (1, 1)
    nominal = record['result']['nominal']
    assert nominal['localization_relative'] == 1 or math.isclose(nominal['median_mm'], nominal['reference_median_mm'])


# The failures of design 0006, section 7, each by the plugin that causes it: (entry point, reason).
FAILURES = [
    ('s7.not_finite', 'invalid_covariance'), ('s7.asymmetric', 'invalid_covariance'),
    ('s7.singular', 'invalid_covariance'), ('s7.wrong_shape', 'invalid_covariance'),
    ('s7.raises', 'plugin_failed'), ('s7.refuses', 'invalid_options'),
    ('s7.marginal_at_reference', 'calibration'), ('s7.contrast_off', 'calibration'),
    ('s7.describes_path', 'invalid_describe'), ('s7.describes_deep', 'invalid_describe'),
    # The review of slice 7. A value whose conversion would run the plugin's code is not converted (A); a type named
    # like a path is not named (B); an exception that cannot be written is still the plugin's failure (B).
    ('s7.array_raises', 'invalid_covariance'), ('s7.named_like_path', 'invalid_describe'),
    ('s7.unprintable', 'plugin_failed'),
    # The calibration is checked against the host's own values, not the scene the plugin had (E).
    ('s7.flips_reference', 'calibration'), ('s7.scales_variance', 'calibration'),
    # Real numbers alone, and a positive variance under every calibration (F).
    ('s7.complex_valued', 'invalid_covariance'), ('s7.numeric_strings', 'invalid_covariance'),
    ('s7.booleans', 'invalid_covariance'), ('s7.negative_variances', 'invalid_covariance'),
    # A PluginOptionError of a call is the options' (L).
    ('s7.covariance_refuses', 'invalid_options'), ('s7.describe_refuses', 'invalid_options'),
    # The lookup of a method is the plugin's code too (the second review, 1).
    ('s7.lookup_raises', 'plugin_failed'),
    # A KeyboardInterrupt that is an Exception too, SystemExit and GeneratorExit: the plugin's failures, whose text
    # stays private (the third review, H3).
    ('s7.raises_interrupted', 'plugin_failed'), ('s7.raises_exit', 'plugin_failed'),
    ('s7.raises_generator_exit', 'plugin_failed'),
]


@ns.REAL_BANK
@pytest.mark.parametrize('plugin, reason', FAILURES)
def test_each_failure_fails_the_job_with_its_reason_and_leaves_no_record(plugin_python, plugin, reason):
    job, jobs = ns.service(plugin_python, ns.request(ns.bank_design(), plugin))
    assert job.status == 'failed' and job.result is None
    assert f'原因 {reason}' in job.message and plugin in job.message, job.message
    for private in ('/private/path', '/Users/someone', 'Traceback'):
        assert private not in job.message, job.message
    assert ns.stored(job.key) is None
    if reason in ('plugin_failed', 'invalid_options'):  # the plugin's own words: the job's diagnostics alone
        assert 'Traceback' in job.stderr and f'plugin noise_models:{plugin}: {reason}' in job.stderr


@ns.REAL_BANK
def test_a_description_is_read_once_and_kept_as_it_was_checked(plugin_python):
    """A mapping that reads plainly once and as a path afterwards: the host copies it once, checks the copy and
    keeps that copy (the review of slice 7, A)."""
    job, _ = ns.service(plugin_python, ns.request(ns.bank_design(), 's7.two_faced'))
    assert job.status == 'completed', job.message
    record = ns.stored(job.key)
    assert record['result']['provenance']['extensions']['noise_models:s7.two_faced']['describe'] == {'face': 'plain'}
    assert '/Users/someone' not in json.dumps(record)


@ns.REAL_BANK
def test_what_a_plugin_writes_to_standard_output_reaches_standard_error_alone(plugin_python):
    """The worker's events are lines of its standard output: while a plugin runs, that descriptor is standard
    error's, so a plugin's lines (``print`` or ``os.write(1, ...)``) are diagnostics and never events (B)."""
    design = ns.bank_design()
    job, _ = ns.service(plugin_python, ns.request(design, 's7.prints_events'))
    plain, _ = ns.service(plugin_python, ns.request(design, 's7.exponential'))
    assert job.status == 'completed', job.message
    assert job.result['nominal'] == plain.result['nominal']
    assert 'forged by the plugin' in job.stderr and 'forged at the descriptor' in job.stderr


STATE = r'''
import hashlib, json, random, sys, warnings
import numpy as np
from eeglayoutlab import api

def state():
    numpy_state = np.random.get_state()
    return {'random': hashlib.sha256(repr(random.getstate()).encode()).hexdigest(),
            'numpy': hashlib.sha256(numpy_state[1].tobytes() + repr(numpy_state[2:]).encode()).hexdigest(),
            'errors': np.geterr(), 'warnings': [repr(item) for item in warnings.filters]}

calls = json.loads(sys.argv[1])
random.seed(7)
np.random.seed(7)
warnings.simplefilter('default', DeprecationWarning)
seen = [state()]
for keywords in calls:
    api.evaluate_design(**keywords)
    seen.append(state())
print(json.dumps(seen))
'''


@ns.REAL_BANK
def test_a_plugins_buffered_output_flushed_at_the_end_never_reaches_the_events(plugin_python):
    """A plugin's buffered stream on descriptor 1, flushed when the worker ends: the worker that runs plugins moved
    its events to a descriptor of their own before the plugin was imported, so the line is a diagnostic (the second
    review of slice 7, 8)."""
    design = ns.bank_design()
    job, _ = ns.service(plugin_python, ns.request(design, 's7.buffered_writes'))
    plain, _ = ns.service(plugin_python, ns.request(design, 's7.exponential'))
    assert job.status == 'completed', job.message
    assert job.result['nominal'] == plain.result['nominal'] and 'forged buffered' in job.stderr


@ns.REAL_BANK
def test_a_plugin_leaves_the_random_streams_numpy_errors_and_warnings_of_its_process(plugin_python):
    """A plugin that seeds ``random`` and numpy's global stream, makes numpy raise and warnings errors, when it is
    built and when it is called, leaves the process (here the Python interface's) as a plugin that does not: each
    of them is saved before the plugin's code runs and restored after (the review of slice 7, G)."""
    design = ns.bank_design()
    plain = ns.script(plugin_python, STATE, [ns.api_keywords(ns.request(design, 's7.exponential'))])
    stated = ns.script(plugin_python, STATE, [ns.api_keywords(ns.request(design, 's7.sets_state'))])
    assert stated == plain
    # A plugin that replaces numpy's bit generator: the generator and its state are restored, and so, each on its
    # own, are numpy's errors and the warnings (the second review, 4).
    generated = ns.script(plugin_python, STATE, [ns.api_keywords(ns.request(design, 's7.sets_generator'))])
    assert generated == plain


def test_the_audit_reads_a_packages_places_without_running_its_code():
    """The audit of origins reads a package's ``__path__`` as the import system writes it, a list of names or the
    namespace path of a namespace package (``eeglayoutlab.resources``), and nothing else: an object of the plugin's
    there is not iterated, and the package counts as outside the code tree (the second review of slice 7, 2)."""
    import importlib

    from eeglayoutlab import plugins

    resources = importlib.import_module('eeglayoutlab.resources')
    assert type(resources.__path__) is not list
    assert running._search(running._namespace(resources)) == [str(ROOT / 'src/eeglayoutlab/resources')]
    assert running._search(running._namespace(plugins)) == [str(ROOT / 'src/eeglayoutlab/plugins')]

    class Places(list):
        def __iter__(self):
            raise AssertionError('iterated')

    assert running._search({'__path__': Places([str(ROOT)])}) is None
    assert running._search({'__path__': [str(ROOT), 1]}) is None and running._search({}) is None


def test_the_runner_restores_the_host_state_around_the_plugins_code():
    """``_Loaded.running``, the block every import, construction and call of a plugin runs in, on its own."""
    import random
    import types
    import warnings

    held = running._Loaded('noise_models:x.y', None, types.SimpleNamespace(modules={}, code={}), None)
    random.seed(3)
    np.random.seed(3)
    before = (random.getstate(), np.random.get_state()[1].copy(), np.geterr(), list(warnings.filters))
    with warnings.catch_warnings():
        with held.running():
            random.seed(0)
            np.random.seed(0)
            np.seterr(all='raise')
            warnings.simplefilter('error')
        assert random.getstate() == before[0] and np.array_equal(np.random.get_state()[1], before[1])
        assert np.geterr() == before[2] and list(warnings.filters) == before[3]
        # Another bit generator: the host's comes back, with its state, and the rest is restored all the same.
        generator = np.random.get_bit_generator()
        with held.running():
            np.random.set_bit_generator(np.random.PCG64(0))
            np.seterr(all='raise')
            warnings.simplefilter('error')
        assert np.random.get_bit_generator() is generator and np.array_equal(np.random.get_state()[1], before[1])
        assert np.geterr() == before[2] and list(warnings.filters) == before[3]
    # The cached Gaussian of numpy's legacy stream: a normal drawn in the block takes it, and it comes back (the third
    # review, M1).
    np.random.seed(3)
    np.random.normal()
    cached = np.random.get_state(legacy=False)
    assert cached['has_gauss'] == 1
    with held.running():
        np.random.normal()
    after = np.random.get_state(legacy=False)
    assert (after['has_gauss'], after['gauss']) == (cached['has_gauss'], cached['gauss'])
    assert np.array_equal(after['state']['key'], cached['state']['key'])


@ns.REAL_BANK
def test_two_plugins_of_one_distribution_load_in_one_process(plugin_python):
    """The Python interface loads a second plugin whose module an earlier one imported under the runner, with the
    same bytes: it is no ``origin`` (the review of slice 7, I)."""
    design = ns.bank_design()
    answers = ns.api(plugin_python, [ns.api_keywords(ns.request(design, name))
                                     for name in ('s7.exponential', 's7.changes_power', 's7.exponential')])
    assert all('value' in answer for answer in answers), answers


@ns.REAL_BANK
def test_two_plugins_of_one_distribution_in_disjoint_modules_load_in_one_process(scratch, tmp_path):
    """``s7pair.a:A``, then ``s7pair.b:B``: B's identity does not hold ``s7pair.a``, which A's load verified; it is
    not B's code and no ``origin`` of B's (the second review of slice 7, 6)."""
    env, interpreter = ns.install(scratch, tmp_path)
    ns.install_extra(scratch, env, interpreter)
    design = ns.bank_design()
    answers = ns.api(interpreter, [ns.api_keywords(ns.request(design, name)) for name in ('s7x.a', 's7x.b', 's7x.a')])
    assert all('value' in answer for answer in answers), answers
    assert [answer['value']['provenance']['extensions'][f'noise_models:{name}']['describe']
            for answer, name in zip(answers, ('s7x.a', 's7x.b', 's7x.a'))] == [{'plugin': 'a'}, {'plugin': 'b'},
                                                                               {'plugin': 'a'}]


@ns.REAL_BANK
@pytest.mark.parametrize('plugin, outcome, module', [
    ('s7x.helper', 'A', None),  # the helper imported lazily, as hashed
    ('s7x.vanishing', 'changed', 's7lazy_helper'),  # taken away, the ImportError caught, put back before the end
    ('s7x.finder_after', 'A', None),  # a finder after the host's: never asked for a module of the entry
    ('s7x.finder_first', 'changed', 's7lazy_helper'),  # a finder before it: not the module the block verified
    # A helper in a namespace package (one directory, no __init__), found by the verifying finder too; its directory
    # taken away while it is imported is changed, though only the package's import is asked for (the third review,
    # H2). A regular package's __init__ is a source module of the entry: taken away, it is changed as well.
    ('s7x.namespace_helper', 'A', None),
    ('s7x.namespace_away', 'changed', 's7vendor'),
    ('s7x.regular_away', 'changed', 's7regular'),
])
def test_a_module_of_the_entry_is_found_by_the_verifying_finder_alone(scratch, tmp_path, plugin, outcome, module):
    """The verifying finder resolves each source module of the entry itself, at its witnessed file: a helper taken
    away is ``changed`` even when the plugin catches the ``ImportError``, a finder of the plugin's own after it is
    never asked, and one put before it gives a module the block did not verify (the second review of slice 7, 3)."""
    env, interpreter = ns.install(scratch, tmp_path)
    ns.install_extra(scratch, env, interpreter)
    job, _ = ns.service(interpreter, ns.request(ns.bank_design(), plugin))
    if outcome == 'changed':
        assert job.status == 'failed' and '原因 changed' in job.message and ns.stored(job.key) is None, job.message
        assert module in job.stderr
    else:
        assert job.status == 'completed', job.message
        assert job.result['provenance']['extensions'][f'noise_models:{plugin}']['describe'] == {'helper': outcome}


STALE = r'''
import importlib, json, sys
from eeglayoutlab import api

arguments = json.loads(sys.argv[1])
keywords, helper, how = arguments['keywords'], arguments['helper'], arguments['how']
key = 'noise_models:' + keywords['noise_model']['id']
out = [api.evaluate_design(**keywords)['provenance']['extensions'][key]['describe']]
original = open(helper, encoding='utf-8').read()
import s7lazy_helper
open(helper, 'w', encoding='utf-8').write("VALUE = 'B'\n")
if how == 'reload':
    importlib.reload(s7lazy_helper)
else:
    del sys.modules['s7lazy_helper']
    import s7lazy_helper  # noqa: F811
open(helper, 'w', encoding='utf-8').write(original)
for _ in range(2):
    try:
        out.append(api.evaluate_design(**keywords)['provenance']['extensions'][key]['describe'])
    except ValueError as error:
        out.append({'reason': getattr(error, 'reason', None), 'message': str(error)})
print(json.dumps(out))
'''


@ns.REAL_BANK
@pytest.mark.parametrize('how', ['reload', 'import'])
def test_a_module_reloaded_or_imported_outside_the_plugins_calls_is_changed(scratch, tmp_path, how):
    """The Python interface: after a call that imported the helper under the block, the caller edits the helper,
    reloads it (or imports it again) outside any call, and puts the file back. Both readings of the files see the
    hashed bytes, but the module is not the one the block verified: every later call is ``changed`` while it is
    there (the second review of slice 7, 2)."""
    env, interpreter = ns.install(scratch, tmp_path)
    helper = ns.install_extra(scratch, env, interpreter)
    keywords = ns.api_keywords(ns.request(ns.bank_design(), 's7x.helper'))
    first, *later = ns.script(interpreter, STALE, {'keywords': keywords, 'helper': str(helper), 'how': how})
    assert first == {'helper': 'A'}
    assert [item.get('reason') for item in later] == ['changed', 'changed'], later
    assert all('/' not in item['message'] for item in later), later


GAUSS = r'''
import json, sys
import numpy as np
from eeglayoutlab import api

keywords = json.loads(sys.argv[1])
np.random.seed(5)
drawn = [np.random.normal()]
api.evaluate_design(**keywords)
drawn.append(np.random.normal())
np.random.seed(5)
print(json.dumps({'drawn': drawn, 'control': [np.random.normal(), np.random.normal()]}))
'''


@ns.REAL_BANK
@pytest.mark.parametrize('plugin', ['s7.exponential', 's7.draws_normal'])
def test_the_callers_next_normal_is_the_one_it_would_have_drawn(plugin_python, plugin):
    """The caller seeds numpy's legacy stream and draws a normal, which caches the second of its pair; a plugin that
    draws a normal when built takes that cached one. The caller's next normal is still the one an undisturbed
    sequence gives (the third review of slice 7, M1)."""
    seen = ns.script(plugin_python, GAUSS, ns.api_keywords(ns.request(ns.bank_design(), plugin)))
    assert seen['drawn'] == seen['control'], seen


SEQUENCE = r'''
import json, os, sys
from eeglayoutlab import api

arguments = json.loads(sys.argv[1])
keywords = arguments['keywords']
key = 'noise_models:' + keywords['noise_model']['id']
out = []
for hide in arguments['hide']:
    if hide:
        os.environ['S7_HIDE'] = '1'
    else:
        os.environ.pop('S7_HIDE', None)
    try:
        out.append(api.evaluate_design(**keywords)['provenance']['extensions'][key]['describe'])
    except ValueError as error:
        out.append({'reason': getattr(error, 'reason', None), 'detail': getattr(error, 'detail', None) or None,
                    'message': str(error)})
print(json.dumps(out))
'''
CHANGED = {'reason': 'changed', 'detail': None}
REFUSED_CHANGED = {'reason': 'refused', 'detail': 'changed_during_probe'}
REFUSED_ORIGIN = {'reason': 'refused', 'detail': 'origin'}


@ns.REAL_BANK
@pytest.mark.parametrize('plugin, hide, expected', [
    # The module took its fallback when it was imported, its helper away: it is imported again, as hashed.
    ('s7x.model', [True, False, False], [REFUSED_CHANGED, {'helper': 'A'}, {'helper': 'A'}]),
    # A module imported before kept its fallback: that cannot be undone, and every later call is changed.
    ('s7x.cached', [True, False, False], [CHANGED, CHANGED, CHANGED]),
    # A module from outside the identity, imported at the load: it stays imported, and every later load is origin.
    ('s7x.outside', [False, False], [REFUSED_ORIGIN, REFUSED_ORIGIN]),
])
def test_a_failed_block_leaves_no_trust_for_a_later_call(scratch, tmp_path, plugin, hide, expected):
    """The Python interface after a block that failed: what the block imported is not trusted later. A module of
    the entry the failed block imported is imported again by the next call; a failure that cannot be undone
    (``changed`` with modules of the entry imported before the block, or ``origin``) fails every later load and call
    in the process (the third review of slice 7, H1)."""
    env, interpreter = ns.install(scratch, tmp_path)
    ns.install_extra(scratch, env, interpreter)
    keywords = ns.api_keywords(ns.request(ns.bank_design(), plugin))
    seen = ns.script(interpreter, SEQUENCE, {'keywords': keywords, 'hide': hide})
    assert [{name: item.get(name) for name in ('reason', 'detail')} if 'reason' in item else item
            for item in seen] == expected, seen
    assert all('/' not in item.get('message', '') for item in seen), seen


RETRY = r'''
import json, os, sys
from eeglayoutlab import api

arguments = json.loads(sys.argv[1])
key = 'noise_models:' + arguments['calls'][0]['keywords']['noise_model']['id']
out = []
for call in arguments['calls']:
    if call['fail']:
        os.environ['S7_FAIL'] = '1'
    else:
        os.environ.pop('S7_FAIL', None)
    try:
        value = api.evaluate_design(**call['keywords'])
        out.append({'nominal': value['nominal'], 'extension': value['provenance']['extensions'][key]})
    except ValueError as error:
        out.append({'reason': getattr(error, 'reason', None), 'detail': getattr(error, 'detail', None) or None})
print(json.dumps(out))
'''


@ns.REAL_BANK
@pytest.mark.parametrize('plugin, first, failed', [
    # The construction refuses the options: invalid_options, then the right options compute.
    ('s7x.picky', {'options': {'rho': 0.95}, 'fail': False}, {'reason': 'invalid_options', 'detail': None}),
    # The plugin's module raises when it is imported, once: the load fails, then a load computes.
    ('s7x.fails_once', {'options': {'rho': 0.5}, 'fail': True}, {'reason': 'refused', 'detail': 'load'}),
])
def test_a_dependency_first_imported_by_an_ordinary_failure_is_trusted_after_it(scratch, tmp_path, plugin, first,
                                                                                failed):
    """A block that fails in an ordinary way (the plugin's error, not ``changed`` or ``origin``) imported a module of
    a dependency (``s7depmod``) for the first time: the module is recorded as a passing block's would be, by its
    distribution, so the next call in the process, with the right options or a load that succeeds, computes, and gives
    what a new process gives (the decision on the third review of slice 7)."""
    env, interpreter = ns.install(scratch, tmp_path)
    ns.install_extra(scratch, env, interpreter)
    design = ns.bank_design()
    good = ns.api_keywords(ns.request(design, plugin, options={'rho': 0.5}))
    calls = [{'keywords': ns.api_keywords(ns.request(design, plugin, options=first['options'])), 'fail': first['fail']},
             {'keywords': good, 'fail': False}]
    seen = ns.script(interpreter, RETRY, {'calls': calls})
    fresh = ns.script(interpreter, RETRY, {'calls': [{'keywords': good, 'fail': False}]})
    assert seen[0] == failed, seen
    assert 'nominal' in seen[1], seen
    assert seen[1] == fresh[0]


@ns.REAL_BANK
def test_the_calibration_is_checked_for_the_reference_and_the_candidate_apart(plugin_python):
    """``contrast_power`` holds at the reference and not at the candidate: accepted; ``changes_power``: accepted and
    said; ``marginal`` holding at the reference alone: refused (``test_each_failure...``)."""
    design = ns.bank_design()
    for plugin, calibration in (('s7.contrast_power', 'contrast_power'), ('s7.changes_power', 'changes_power')):
        job, _ = ns.service(plugin_python, ns.request(design, plugin))
        assert job.status == 'completed', job.message
        assert job.result['provenance']['noise_model']['calibration'] == calibration
        assert ns.stored(job.key)['result'] == job.result


@ns.REAL_BANK
def test_a_plugin_that_draws_from_the_global_random_streams_leaves_the_host_unchanged(plugin_python):
    design = ns.bank_design()
    plain = ns.cli(plugin_python, ns.request(design, 's7.exponential'))['result']
    drawn = ns.cli(plugin_python, ns.request(design, 's7.draws'))['result']
    for name in ('nominal', 'evaluated_xyz_mm'):
        assert drawn[name] == plain[name]


def test_the_bound_of_describe_is_one_for_the_worker_and_the_readers():
    accepted = [{}, {'form': 'exponential', 'formula': 'sigma^2 ((1 - rho) I + rho exp(-d / L))'},
                {'unit': 'V/(A*m)', 'n': 2 ** 53 - 1, 'x': -1.5, 'b': True, 'z': None, 'list': [1, 'a', [2]]},
                {'a': {'b': {'c': {'d': 1}}}}, {f'k{i}': i for i in range(64)}, {'s': 'x' * 256}, {'k' * 64: 1},
                {'text': '中文 / 说明'}]
    refused = [[], 'text', {'a': {'b': {'c': {'d': {'e': 1}}}}}, {f'k{i}': i for i in range(65)}, {'s': 'x' * 257},
               {'k' * 65: 1}, {'': 1}, {'n': 2 ** 53}, {'x': float('nan')}, {'x': float('inf')},
               {'p': '/Users/someone/file'}, {'p': '~/file'}, {'p': './file'}, {'p': '../file'},
               {'p': 'C:\\file'}, {'p': 'C:/file'}, {'p': 'file:///x'}, {'p': 'a/b/c'}, {'p': 'a\\b'},
               {'/abs': 1}, {'c': 'a\x00b'}, {'c': 'a\x85b'}, {'s': '\ud800'}, {'l': [[[[1]]]]},
               {'o': object()}]
    for value in accepted:
        assert running.describe_refusal(value) is None, value
        assert design_result.describe_refusal(json.loads(json.dumps(value))) is None, value
    for value in refused:
        assert running.describe_refusal(value) is not None, value
        try:
            plain = json.loads(json.dumps(value))
        except (TypeError, ValueError):
            continue
        if not any(isinstance(item, str) and '\ud800' in item for item in (value.values() if isinstance(value, dict)
                                                                            else ())):
            assert design_result.describe_refusal(plain) is not None, value
    # The worker also refuses the home directory, which a reader cannot know.
    assert running.describe_refusal({'p': 'in /Users/me today'}, '/Users/me') is not None
    assert (running.DESCRIBE_DEPTH, running.DESCRIBE_VALUES, running.DESCRIBE_KEY, running.DESCRIBE_TEXT) == (
        design_result.DESCRIBE_DEPTH, design_result.DESCRIBE_VALUES, design_result.DESCRIBE_KEY,
        design_result.DESCRIBE_TEXT)


def test_the_covariance_checks_accept_the_built_in_models_and_refuse_what_section_7_names():
    """The tolerances settled in slice 7, on the built-in models at standard64 and at K = 8 (their asymmetry and
    their variance's departure are 0 V^2, their smallest reference-free eigenvalue at least half sigma^2)."""
    from eeglayoutlab.core.metrics import noise_models
    from eeglayoutlab.forward.bank import load_bank

    if not ns.BANK.is_file():
        pytest.skip('real bank not restored')
    data, _, _ = load_bank(ns.ROOT, candidate_fields=False)
    sigma2 = 1.2034773600621317e-15
    for rows in (np.arange(64), np.linspace(0, 63, 8).round().astype(int)):
        xyz = data['reference_xyz_mm'][rows]
        for length in (10, 20, 40):
            model = {'kind': 'spatial', 'rho': 0.5, 'length_mm': length}
            covariance = noise_models.localization_covariance(model, xyz, None, None, sigma2, 1e-8, None)
            checked, reason, _ = running.checked_covariance(covariance, len(rows), sigma2, 'marginal', True)
            assert reason is None and np.array_equal(checked, covariance)
    k = 8
    eye = np.eye(k) * sigma2
    cases = {
        'invalid_covariance': [np.full((k, k), np.nan), eye[:-1, :-1], eye + np.triu(np.ones((k, k)), 1) * 1e-20,
                               np.full((k, k), sigma2), 'text'],
        'calibration': [eye * (1 + 1e-6)],
    }
    for reason, values in cases.items():
        for value in values:
            assert running.checked_covariance(value, k, sigma2, 'marginal', False)[1] == reason
    assert running.checked_covariance(eye * (1 + 1e-12), k, sigma2, 'marginal', False)[1] is None
    assert running.checked_covariance(eye * 2, k, sigma2, 'contrast_power', True)[1] == 'calibration'
    assert running.checked_covariance(eye * 2, k, sigma2, 'contrast_power', False)[1] is None
    assert running.checked_covariance(eye * 2, k, sigma2, 'changes_power', True)[1] is None


def test_a_covariance_of_numpy_types_is_read_alike_on_every_platform():
    """Plan 0006, slice 8: every numpy integer type of C (``longlong`` too, which is not ``int64`` on every platform)
    and half, single and double are read, as arrays or rows; ``longdouble``, whose width is the platform's, never is
    (not even where it is 8 bytes), nor ``timedelta64``."""
    k, sigma2 = 4, 2.0
    eye = np.eye(k) * sigma2
    for kind in (np.longlong, np.ulonglong, np.intc, np.int64, np.uint8, np.float16, np.float32, np.float64):
        assert running.checked_covariance(eye.astype(kind), k, sigma2, 'marginal', False)[1] is None, kind
        rows = [[kind(value) for value in row] for row in eye]
        assert running.checked_covariance(rows, k, sigma2, 'marginal', False)[1] is None, kind
    for value in (eye.astype(np.longdouble), [[np.longdouble(item) for item in row] for row in eye],
                  [[np.timedelta64(int(item), 's') for item in row] for row in eye]):
        assert running.checked_covariance(value, k, sigma2, 'marginal', False)[1] == 'invalid_covariance'


def test_options_reach_a_plugin_typed_and_read_only():
    declaration = {'option_schema': {'properties': {'a': {'type': 'integer'}, 'b': {'type': 'number'},
                                                    'c': {'type': 'string'}, 'd': {'type': 'boolean'}}}}
    typed = running.typed_options(declaration, {'a': 3.0, 'b': 2, 'c': 'x', 'd': False})
    assert dict(typed) == {'a': 3, 'b': 2.0, 'c': 'x', 'd': False}
    assert [type(value) for value in typed.values()] == [int, float, str, bool]
    with pytest.raises(TypeError):
        typed['a'] = 4
    assert running.typed_options(declaration, {'b': 2, 'a': 3, 'c': 'x', 'd': False}) is None  # not canonical
    assert running.typed_options(declaration, {'a': 3.5, 'b': 2, 'c': 'x', 'd': False}) is None



def _paths(value, path=()):
    """The member paths of ``value``, in order; a map whose names are data (a plugin's code and dependencies, the
    plugin entries by key) as one path."""
    if isinstance(value, dict):
        if path and path[-1] in ('code', 'distributions'):
            return [(*path, '{}')]
        return [found for name, member in value.items() for found in _paths(member, (*path, name))]
    return [path]


@ns.REAL_BANK
def test_a_produced_record_has_the_members_of_the_fixture(plugin_python):
    """The ``cache.json`` the service writes for a noise plugin has the members of ``contracts/fixtures/
    plugin-records/noise.json`` (slice 6) where the plugin is: the record's, the identity's and the result's members
    in their order, the request's and the provenance's noise model, and the plugin's entry of ``provenance.extensions``
    (its declaration as the fixture's, its ``describe()`` the plugin's own), last in the provenance as the fixture's
    is (whose other members are synthetic, a subset in the same order). The readers' checks accept it."""
    from service.plugin_records_support import FIXTURES

    job, jobs = ns.service(plugin_python, ns.request(ns.bank_design(), 's7.exponential', {'length_mm': 30}))
    assert job.status == 'completed', job.message
    produced = ns.stored(job.key)
    fixture = json.loads((FIXTURES / 'noise.json').read_text(encoding='utf-8'))
    assert list(produced) == list(fixture)
    assert list(produced['identity']) == list(fixture['identity'])
    (entry,) = produced['identity']['extensions'].values()
    (expected,) = fixture['identity']['extensions'].values()
    assert _paths(entry) == _paths(expected)
    made, held = produced['result'], fixture['result']
    assert list(made) == list(held) and list(made['nominal']) == list(held['nominal'])
    assert list(made['request']) == list(held['request'])
    assert list(made['request']['noise_model']) == list(held['request']['noise_model'])
    assert list(made['provenance']['noise_model']) == list(held['provenance']['noise_model'])
    assert [name for name in made['provenance'] if name in held['provenance']] == list(held['provenance'])
    assert list(made['provenance'])[-1] == 'extensions'
    (used,) = made['provenance']['extensions'].values()
    (stored,) = held['provenance']['extensions'].values()
    assert [path for path in _paths(used) if path[0] != 'describe'] == \
        [path for path in _paths(stored) if path[0] != 'describe']
    jobs.validate(made, made['request'])
