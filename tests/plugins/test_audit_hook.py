"""The kit's audit hook and the resolver's report in the kit (plan 0006, slice 3; design 0006, section 5, P7).

A hook cannot be removed, so the audits run in the scratch environment's interpreter (``install_support``), never in
this one; here the hook function is called by hand, with no hook added. That interpreter writes bytecode (no ``-B``),
as a plugin author's does: what an audited block imports is cached under the audit's own ``sys.pycache_prefix``, and
nothing it writes there is reported.
"""
from __future__ import annotations

import json
import os

import pytest

from eeglayoutlab.adapters.extensions import resolver
from eeglayoutlab.plugins import testing

AUDITS = '''
import json, os, sys
from eeglayoutlab.plugins import testing

results = {'writes_bytecode': not sys.flags.dont_write_bytecode, 'prefix_before': sys.pycache_prefix}
# A plugin that keeps the contract: its modules load inside the audit, it reads its declared resource.
with testing.audit('alpha-noise', 'noise_models', 'scratch.alpha') as found:
    from alpha_noise.model import Alpha
    results['covariance'] = Alpha().covariance(None).tolist()
    inside = sys.pycache_prefix
    results['cached_inside'] = sorted(name for _, _, names in os.walk(inside) for name in names
                                      if name.startswith(('model.', 'helpers.')))
results['alpha'] = [[finding.code, finding.message] for finding in found]
results['prefix_after'] = sys.pycache_prefix
results['prefix_left'] = os.path.exists(inside)

# One that breaks it at run time, where the resolver cannot see.
try:
    with testing.audit('leaky-plugin', 'metrics', 'scratch.leaky') as found:
        from leaky_plugin import Leaky
        Leaky().run()
except AssertionError as error:
    results['leaky_error'] = str(error)
results['leaky'] = [[finding.code, finding.message] for finding in found]

# Audits nest, each seeing what its own block does, and neither what the kit reads for the other. The inner one
# imports a module of the standard library, whose bytecode it writes under its own prefix: the outer one does not
# report that either, and each prefix is let go when its audit ends.
unimported = next(name for name in ('colorsys', 'sched', 'netrc', 'tabnanny', 'pyclbr') if name not in sys.modules)
try:
    with testing.audit('alpha-noise', 'noise_models', 'scratch.alpha') as outer:
        os.environ['OUTER_ONLY'] = '1'
        with testing.audit('alpha-noise', 'noise_models', 'scratch.alpha') as inner:
            __import__(unimported)
            results['prefixes_inside'] = [len(prefixes) for prefixes in testing._PREFIXES]
            results['inner_cached'] = any(name.startswith(unimported + '.') for _, _, names in
                                          os.walk(sys.pycache_prefix) for name in names)
except AssertionError:
    pass
results['nested'] = [[finding.code for finding in outer], [finding.code for finding in inner]]
results['prefixes_after'] = testing._PREFIXES

# A refused plugin fails before its block runs; a block that raises raises its own error.
ran = []
try:
    with testing.audit('host-plugin', 'metrics', 'scratch.host'):
        ran.append(True)
except AssertionError as error:
    results['refused'] = str(error).splitlines()[0]
results['refused_ran'] = ran
try:
    with testing.audit('alpha-noise', 'noise_models', 'scratch.alpha'):
        raise KeyError('its own')
except KeyError as error:
    results['raised'] = str(error)

# Outside an audit the hook records nothing.
with open(sys.executable, 'rb'):
    pass
results['recording'] = len(testing._RECORDING)

# The kit's report and check.
results['report'] = testing.resolver_report('dyn-plugin', 'metrics', 'scratch.dyn')
checked = (('alpha-noise', 'noise_models', 'scratch.alpha'), ('dyn-plugin', 'metrics', 'scratch.dyn'),
           ('stray-plugin', 'metrics', 'scratch.stray'))
for distribution, group, name in checked:
    try:
        testing.check_resolution(distribution, group, name)
        results[f'check {distribution}'] = None
    except AssertionError as error:
        results[f'check {distribution}'] = str(error).splitlines()[0]
print(json.dumps(results))
'''


@pytest.fixture(scope='module')
def audits(installs) -> dict:
    return json.loads(installs.run(installs.wheels_env, AUDITS, bytecode=True).strip().splitlines()[-1])


def test_a_plugin_that_keeps_the_contract_leaves_nothing_outside(audits):
    assert audits['alpha'] == []
    assert audits['covariance'] == [[3.0, 0.0], [0.0, 3.0]]  # it ran, with its resource (2) and dep_a ("a")
    # Its bytecode was written, under the audit's prefix, which is gone after it and the prefix before it restored.
    assert audits['writes_bytecode'] and audits['prefix_before'] is not None
    assert [name.split('.')[0] for name in audits['cached_inside']] == ['helpers', 'model']
    assert audits['prefix_after'] == audits['prefix_before'] and audits['prefix_left'] is False


def test_what_a_plugin_does_outside_its_identity_is_reported(audits):
    """leaky-plugin passes the resolver; at run time it reads an undeclared file of its own, starts a process,
    changes the environment, makes a socket and imports, by a name the reading cannot see, a distribution its
    identity does not name."""
    found = audits['leaky']
    assert sorted({code for code, _ in found}) == ['environment', 'import', 'network', 'open', 'process']
    messages = {code: [message for kind, message in found if kind == code] for code, _ in found}
    assert messages['import'] == ['dep_d, a module of dep-d, which its identity does not name']
    assert any(message.endswith('leaky_plugin/notes.txt, a file of leaky-plugin that the identity does not name')
               for message in messages['open'])
    assert any('dep_d.py, a file of dep-d' in message for message in messages['open'])
    assert messages['environment'] == ["os.putenv b'LEAKY_PLUGIN' b'1'"]
    assert any(message.startswith(('subprocess.Popen', 'os.posix_spawn')) for message in messages['process'])
    assert messages['network'][0].startswith('socket.__new__')
    assert audits['leaky_error'].startswith('metrics:scratch.leaky of leaky-plugin did what its identity does not '
                                            'name:')
    assert all(f'  {code}: {message}' in audits['leaky_error'] for code, message in found)


def test_audits_nest_and_fail_or_raise_as_their_blocks_do(audits):
    assert audits['nested'] == [['environment'], []]
    # Inside the inner audit, the outer one ignores both prefixes and the inner one its own; after, none is kept.
    assert audits['prefixes_inside'] == [2, 1] and audits['inner_cached'] and audits['prefixes_after'] == []
    assert audits['refused'] == 'the resolver refuses metrics:scratch.host of host-plugin:'
    assert audits['refused_ran'] == []
    assert audits['raised'] == "'its own'"
    assert audits['recording'] == 0


def test_the_kit_gives_the_resolvers_report_and_check(audits):
    assert audits['report'].startswith('metrics:scratch.dyn of dyn-plugin 1.0: dyn_plugin:Dyn')
    assert 'dyn_plugin.py:5: exec() runs code the resolver cannot read (dynamic_code)' in audits['report']
    assert audits['check alpha-noise'] is None
    assert audits['check dyn-plugin'] == 'the resolver finds breaches in metrics:scratch.dyn of dyn-plugin:'
    assert audits['check stray-plugin'] == 'the resolver refuses metrics:scratch.stray of stray-plugin:'


def test_the_hook_records_only_during_an_audit_and_never_raises(tmp_path, monkeypatch):
    """The hook function itself, called by hand: nothing is added to this interpreter's hooks."""
    assert testing._RECORDING == []
    testing._hook('open', ('x', 'r', 0))  # outside an audit: nothing to record into, nothing recorded
    events: list = []
    monkeypatch.setattr(testing, '_RECORDING', [events])
    monkeypatch.chdir(tmp_path)
    testing._hook('open', ('relative.txt', 'r', 0))
    testing._hook('open', (b'bytes.txt', 'r', 0))
    testing._hook('open', (3, 'r', 0))  # a file descriptor names no file
    testing._hook('open', (None, 'r', 0))
    testing._hook('open', (object(), 'r', 0))  # what os.fsdecode refuses is let pass
    testing._hook('socket.connect', (object(), ('127.0.0.1', 80)))
    testing._hook('os.system', (b'true',))
    testing._hook('compile', (b'x = 1', '<string>'))  # not an event the audit reports
    assert events == [('open', os.path.join(str(tmp_path), 'relative.txt')),
                      ('open', os.path.join(str(tmp_path), 'bytes.txt')),
                      ('network', "socket.connect ('127.0.0.1', 80)"), ('process', "os.system b'true'")]
    assert set(testing._EVENTS.values()) <= set(resolver.AUDIT_KINDS) and 'import' in resolver.AUDIT_KINDS
