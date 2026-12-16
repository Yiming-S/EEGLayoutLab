"""The selection of plugins (plan 0006, slices 7 and 8; design 0006, sections 3, 5 and 7): ``jobs.extensions.select``,
one for every group, and its three users for a noise model and for metrics: the service, the command line and the
Python interface.

- For each group, a plugin that is missing, duplicated, not enabled, changed since it was enabled, refused by
  discovery, outside its declared bounds or given invalid options is refused with its reason, before any key is
  formed; so is any plugin under ``serve --no-plugins`` and in an interpreter that cannot be probed. A ready plugin
  gives its identity entry and its canonical options (defaults written in).
- A request with a noise plugin or metric plugins is refused before it is queued (the service: a ``ValueError``, so
  400), before any worker (the command line: exit status 2, nothing written) and before anything is computed (the
  Python interface: ``ValueError``), with the same reason and detail, for every reason a selection has; so is a
  metric that cannot be used beside a noise plugin or a metric that can.
- Enablement taken back while the job runs: the job fails at publication, and no record is written.
- The same request through the service, the command line and the Python interface gives the same canonical request,
  key and result, byte for byte but for the elapsed time: a noise plugin, metrics alone, both, and metric options
  written alike.

The plugins are installed in scratch environments only.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re

import pytest

from eeglayoutlab.cli.english import english
from eeglayoutlab.jobs import extensions
from eeglayoutlab.schemas import jsjson

from . import metric_support as ms
from . import noise_support as ns
from .probe_support import BODIES, ROOT, Scratch, distribution, enable_directly, plugin, python as env_python

GROUPS = ('noise_models', 'metrics', 'coordinate_formats')
BOUNDED = "capabilities = {{'electrodes': {{'minimum': 32, 'maximum': 64}}}}"


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    ns.records_in_data_dir(monkeypatch)
    return Scratch(tmp_path)


def _install(scratch: Scratch, root: Path, group: str) -> str:
    """An environment with, for ``group``: ``sel.ready``, ``sel.bounded`` (32 to 64 electrodes, where the group has
    the capability), ``sel.broken`` (its import fails), ``sel.twice`` (in two distributions) and ``sel.idle`` (not
    enabled); all but ``sel-idle`` enabled."""
    env = scratch.environment('env', root)
    site = scratch.site(env)
    body = BODIES[group]
    bounded = body.replace('capabilities = {{}}', BOUNDED) if group != 'coordinate_formats' else body
    distribution(site, 'sel-ready', '1.0', files={
        'sel_ready.py': plugin('ready', group) + plugin('bounded', group, body=bounded, cls='Bounded').split(
            '"""A scratch plugin of the probe\'s tests."""', 1)[1],
    }, points={group: {'sel.ready': 'sel_ready:Plugin', 'sel.bounded': 'sel_ready:Bounded'}})
    distribution(site, 'sel-broken', '1.0', files={'sel_broken.py': plugin('broken', group,
                                                                           before="raise RuntimeError('no')")},
                 points={group: {'sel.broken': 'sel_broken:Plugin'}})
    for name in ('sel-one', 'sel-two'):
        module = name.replace('-', '_')
        distribution(site, name, '1.0', files={f'{module}.py': plugin(name, group)},
                     points={group: {'sel.twice': f'{module}:Plugin'}})
    distribution(site, 'sel-idle', '1.0', files={'sel_idle.py': plugin('idle', group)},
                 points={group: {'sel.idle': 'sel_idle:Plugin'}})
    interpreter = env_python(env)
    enable_directly(interpreter, ['sel-ready', 'sel-broken', 'sel-one', 'sel-two'])
    return interpreter


def _select(interpreter: str, group: str, name: str, given=None, *, electrodes: int = 16, **options):
    action = None if group == 'coordinate_formats' else 'evaluate'
    return extensions.select(str(ROOT), interpreter, [(group, name, {} if given is None else given)], action=action,
                             head_id=None, electrodes=electrodes, **options)


@pytest.mark.parametrize('group', GROUPS)
def test_a_plugin_that_cannot_be_used_is_refused_with_its_reason(scratch, tmp_path, group):
    interpreter = _install(scratch, tmp_path, group)
    chosen = _select(interpreter, group, 'sel.ready')
    (item,) = chosen.plugins
    assert (item.key, item.distribution, item.version, item.target) == (f'{group}:sel.ready', 'sel-ready', '1.0',
                                                                         'sel_ready:Plugin')
    assert chosen.extensions() == {f'{group}:sel.ready': item.entry}
    assert item.identity_sha256 and item.code_sha256 and item.declaration['api']
    expected = {'rho': 0.5} if group == 'noise_models' else {}
    assert jsjson.parse(item.options.text) == expected  # the defaults written in
    payload = json.loads(chosen.payload())
    assert payload['schema'] == extensions.PAYLOAD_SCHEMA and payload['enabled'] == extensions.enabled_path()
    cases = [('sel.absent', 'missing', {}), ('sel.twice', 'duplicate', {}), ('sel.idle', 'disabled', {}),
             ('sel.broken', 'refused', {}), ('sel.ready', 'options', {'given': {'unknown': 1}})]
    if group != 'coordinate_formats':  # a format has no capability (API 1.0.0)
        cases.append(('sel.bounded', 'bounds', {}))
    else:
        assert _select(interpreter, group, 'sel.bounded').plugins
    for name, reason, extra in cases:
        with pytest.raises(extensions.SelectionError) as refused:
            _select(interpreter, group, name, extra.get('given'))
        assert refused.value.reason == reason, (name, str(refused.value))
        assert f'原因 {reason}' in str(refused.value) and '解释器 evaluation' in str(refused.value)
        assert isinstance(refused.value, ValueError) and str(tmp_path) not in str(refused.value)
    with pytest.raises(extensions.SelectionError) as refused:
        _select(interpreter, group, 'sel.ready', no_plugins=True)
    assert refused.value.reason == 'plugins_off'
    with pytest.raises(extensions.SelectionError) as refused:
        _select(str(tmp_path / 'no-such-python'), group, 'sel.ready')
    assert refused.value.reason == 'unavailable'
    # Changed since it was enabled: another version where the enabled one was.
    info = scratch.site(tmp_path / 'env') / 'sel_ready-1.0.dist-info/METADATA'
    info.write_text(info.read_text(encoding='utf-8').replace('Version: 1.0', 'Version: 1.1'), encoding='utf-8')
    with pytest.raises(extensions.SelectionError) as refused:
        _select(interpreter, group, 'sel.ready')
    assert (refused.value.reason, refused.value.detail) == ('disabled', 'changed')


# --- Its three users, for a noise model -------------------------------------------------------------------------

def _flags(raw: dict) -> list:
    """The command line's flags of the plugins ``raw`` selects (``--noise-plugin``, ``--metric``)."""
    flags = []
    model = raw.get('noise_model')
    if isinstance(model, dict) and model.get('kind') == 'plugin':
        flags += ['--noise-plugin', model['id'], '--noise-options', json.dumps(model['options'])]
    for item in raw.get('extension_metrics', ()):
        flags += ['--metric', item['id'], '--metric-options', item['id'], json.dumps(item['options'])]
    return flags


def _unusable(group: str, plugin_id: str, options: dict) -> dict:
    design = ns.bank_design()
    if group == 'noise_models':
        return ns.request(design, plugin_id, options)
    return ms.request(design, [(plugin_id, options)])


@ns.REAL_BANK
@pytest.mark.parametrize('group, plugin_id, options, reason', [
    ('noise_models', 's7.absent', {}, 'missing'), ('noise_models', 's7.exponential', {'rho': 2}, 'options'),
    ('noise_models', 's7.exponential', {'unknown': 1}, 'options'),
    ('metrics', 's8.absent', {}, 'missing'), ('metrics', 's8.spread', {'scale': 200}, 'options'),
    ('metrics', 's8.spread', {'unknown': 1}, 'options')])
def test_a_request_with_a_plugin_that_cannot_be_used_is_refused_before_anything_runs(
        scratch, tmp_path, monkeypatch, capsys, group, plugin_id, options, reason):
    from eeglayoutlab.cli import run as cli_run, science
    from eeglayoutlab.server.routes.compute import public_failure

    _, interpreter = ms.install(scratch, tmp_path, with_noise=True)
    raw = _unusable(group, plugin_id, options)
    # The service: refused when the queue prepares it (before a receipt), a 400 with the reason.
    with pytest.raises(extensions.SelectionError) as refused:
        ns.service(interpreter, raw)
    assert refused.value.reason == reason and refused.value.key == f'{group}:{plugin_id}'
    assert public_failure(refused.value) == (400, str(refused.value))
    # The command line: before its worker, the request fails (plan 0007, S4): exit status 1, its error file.
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options_: ns.cli_environment(interpreter))
    design_file, out = tmp_path / 'design.json', tmp_path / 'out'
    design_file.write_text(json.dumps(raw['design']), encoding='utf-8')
    argv = ['evaluate', '--design', str(design_file), *_flags(raw), '--out-dir', str(out)]
    assert science.run_science(argv) == 1
    assert f'reason {reason}' in capsys.readouterr().err
    assert sorted(path.name for path in out.iterdir()) == ['request.error.json']
    assert jsjson.parse((out / 'request.error.json').read_text(encoding='utf-8'))['reason'] == reason
    # The Python interface: a ValueError before anything is computed.
    (answer,) = ns.api(interpreter, [ns.api_keywords(raw)])
    assert (answer['error'], answer['reason']) == ('PluginSelectionError', reason)


def _three_users(interpreter: str, raw: dict, root: Path, monkeypatch, capsys) -> list:
    """``(reason, detail)`` of the refusal of ``raw`` by the service (when the queue prepares it), the command line
    (exit status 2, its message on the standard error, nothing written) and the Python interface."""
    from eeglayoutlab.cli import run as cli_run, science

    found = []
    with pytest.raises(extensions.SelectionError) as refused:
        ns.service(interpreter, raw)
    found.append((refused.value.reason, refused.value.detail))
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options_: ns.cli_environment(interpreter))
    design_file, out = root / 'design.json', root / 'out'
    design_file.write_text(json.dumps(raw['design']), encoding='utf-8')
    capsys.readouterr()
    argv = ['evaluate', '--design', str(design_file), *_flags(raw), '--out-dir', str(out)]
    assert science.run_science(argv) == 1  # the request's failure (plan 0007, S4)
    err = capsys.readouterr().err
    # Printed in English (plan 0007, slice 4): the detail is the service's, as the app shows it in English.
    match = re.search(r'reason (\w+)(?:, (.*?))?, interpreter evaluation', err)
    assert match and sorted(path.name for path in out.iterdir()) == ['request.error.json'], err
    assert (match[2] or '') == english(refused.value.detail or ''), (match[2], refused.value.detail)
    found.append((match[1], refused.value.detail))
    (answer,) = ns.api(interpreter, [ns.api_keywords(raw)])
    assert answer['error'] == 'PluginSelectionError', answer
    found.append((answer['reason'], answer['detail']))
    return found


@ns.REAL_BANK
@pytest.mark.parametrize('group', ['noise_models', 'metrics'])
@pytest.mark.parametrize('name, options, expected', [
    ('sel.absent', {}, ('missing', '')), ('sel.twice', {}, ('duplicate', '')),
    ('sel.idle', {}, ('disabled', 'not_enabled')), ('sel.changed', {}, ('disabled', 'changed')),
    ('sel.broken', {}, ('refused', 'load')), ('sel.bounded', {}, ('bounds', '')),
    ('sel.ready', {'rho': 2}, ('options', 'maximum rho')), ('sel.ready', {'unknown': 1}, ('options', 'unknown unknown')),
])
def test_the_three_users_refuse_a_plugin_alike(scratch, tmp_path, monkeypatch, capsys, group, name, options,
                                               expected):
    """Discovery, enablement and the selection's checks are one code for the service, the command line and the
    Python interface (``jobs.extensions``: ``_statuses``, ``refuse_unready``, ``checked_selection``; the Python
    interface lists and loads in its own process): a plugin missing, duplicated, not enabled, changed since it was
    enabled, refused by its load, outside its declared bounds or given invalid options is refused by all three with
    the same reason and detail (the review of slice 7, K), a noise model and a metric alike (slice 8: a metric
    declares no option ``rho``)."""
    interpreter = _install(scratch, tmp_path, group)
    if name == 'sel.changed':
        info = scratch.site(tmp_path / 'env') / 'sel_ready-1.0.dist-info/METADATA'
        info.write_text(info.read_text(encoding='utf-8').replace('Version: 1.0', 'Version: 1.1'), encoding='utf-8')
        name = 'sel.ready'
    if group == 'metrics' and 'rho' in options:
        expected = ('options', 'unknown rho')
    raw = _unusable(group, name, options)
    assert _three_users(interpreter, raw, tmp_path, monkeypatch, capsys) == [expected] * 3


@ns.REAL_BANK
@pytest.mark.parametrize('selected, expected', [
    # A ready noise plugin and a metric that is missing; a metric that can be used and one that cannot.
    ({'noise': 's7.exponential', 'metrics': ['s8.absent']}, ('missing', '', 'metrics:s8.absent')),
    ({'metrics': ['s8.spread', ('s8.inspects', {'scale': -1})]}, ('options', 'minimum scale', 'metrics:s8.inspects')),
    # A noise plugin that cannot be used beside metrics that can: the noise plugin is the first refused.
    ({'noise': 's7.absent', 'metrics': ['s8.spread']}, ('missing', '', 'noise_models:s7.absent')),
])
def test_the_three_users_refuse_a_metric_beside_plugins_that_can_be_used(scratch, tmp_path, monkeypatch, capsys,
                                                                       selected, expected):
    _, interpreter = ms.install(scratch, tmp_path, with_noise=True)
    raw = ms.request(ns.bank_design(), selected['metrics'], selected.get('noise'))
    found = _three_users(interpreter, raw, tmp_path, monkeypatch, capsys)
    assert found == [expected[:2]] * 3
    with pytest.raises(extensions.SelectionError) as refused:
        ns.service(interpreter, raw)
    assert refused.value.key == expected[2]


LISTING = r'''
import json
from eeglayoutlab.adapters.extensions import running
print(json.dumps(running.installed_listing()))
'''


@pytest.mark.parametrize('group', GROUPS)
def test_the_python_interface_lists_what_the_probe_lists(scratch, tmp_path, group):
    """``running.installed_listing``, which the Python interface reads its plugins' statuses from, lists the entries
    the probe's listing gives the service (``extension_probe.listing``), member for member and in order."""
    interpreter = _install(scratch, tmp_path, group)
    probe = extensions._run(str(ROOT), extensions.executable_path(interpreter), ['list'], extensions.READ_SECONDS)
    assert ns.script(interpreter, LISTING, None) == probe['entries'] and len(probe['entries']) == 6


@ns.REAL_BANK
def test_the_command_line_takes_its_flags_and_refuses_them_together_with_noise(scratch, tmp_path, monkeypatch, capsys):
    from eeglayoutlab.cli import run as cli_run, science

    _, interpreter = ns.install(scratch, tmp_path)
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options_: ns.cli_environment(interpreter))
    design_file, out = tmp_path / 'design.json', tmp_path / 'out'
    design_file.write_text(json.dumps(ns.bank_design()), encoding='utf-8')
    base = ['evaluate', '--design', str(design_file), '--out-dir', str(out)]
    for extra, message in ((['--noise', 'spatial_20', '--noise-plugin', 's7.exponential'], 'exclusive'),
                           (['--noise-options', '{}'], 'needs --noise-plugin'),
                           (['--noise-plugin', 's7.exponential', '--noise-options', '[1]'], 'one JSON object')):
        assert science.run_science([*base, *extra]) == 2
        assert message in capsys.readouterr().err
    assert science.run_science([*base, '--noise-plugin', 's7.exponential', '--noise-options', '{"length_mm": 30}']) \
        == 0
    record = jsjson.parse((out / 'request.result.json').read_text(encoding='utf-8'))
    assert record['request']['noise_model'] == {'kind': 'plugin', 'id': 's7.exponential',
                                                'options': {'length_mm': 30, 'rho': 0.5}}
    assert record['identity']['schema'] == 'design-evaluation-cache/3'


@ns.REAL_BANK
@pytest.mark.parametrize('group', ['noise_models', 'metrics'])
def test_enablement_taken_back_while_the_job_runs_fails_it_without_a_record(scratch, tmp_path, monkeypatch, group):
    from eeglayoutlab.jobs.design import DesignJobs
    from eeglayoutlab.jobs.kinds import design_evaluation_adapter

    gate, started = tmp_path / 'gate', tmp_path / 'started'
    source = ns.SOURCE + f'''

class Waits(Exponential):
    def covariance(self, scene):
        import os, time
        open({str(started)!r}, 'w').close()
        while not os.path.exists({str(gate)!r}):
            time.sleep(0.02)
        return super().covariance(scene)
'''
    metric = ms.SOURCE + f'''

class Waits(Spread):
    def compute(self, layout):
        import os, time
        open({str(started)!r}, 'w').close()
        while not os.path.exists({str(gate)!r}):
            time.sleep(0.02)
        return super().compute(layout)
'''
    if group == 'noise_models':
        _, interpreter = ns.install(scratch, tmp_path, source=source, entries={**ns.ENTRIES, 's7.waits': 'Waits'})
        raw = ns.request(ns.bank_design(), 's7.waits')
    else:  # a metric that waits, beside a noise plugin of another distribution, which stays enabled
        _, interpreter = ms.install(scratch, tmp_path, with_noise=True, source=metric,
                                    entries={**ms.ENTRIES, 's8.waits': 'Waits'})
        raw = ms.request(ns.bank_design(), ['s8.waits'], 's7.exponential')

    async def scenario():
        jobs = DesignJobs(str(ROOT), interpreter, timeout_ms=300000)
        prepared = await design_evaluation_adapter(jobs).prepare(raw)
        submitted = await jobs.submit(prepared)
        while not started.exists():
            await asyncio.sleep(0.05)
        (ns.disable if group == 'noise_models' else ms.disable)(interpreter)
        gate.write_text('', encoding='utf-8')
        while jobs.active is not None:
            await asyncio.sleep(0.05)
        return jobs.jobs[submitted['job']['id']]

    job = asyncio.run(scenario())
    assert job.status == 'failed' and '原因 disabled' in job.message, job.message
    assert ns.stored(job.key) is None


@ns.REAL_BANK
def test_the_worker_reads_its_own_executable_not_the_one_it_is_told(scratch, tmp_path, monkeypatch):
    """The worker finds its enablement under the executable it resolves itself (``running._executable_path``, the
    service's ``executable_path``), and compares it with the one the service named: a payload that names another
    executable, enabled under that one, fails the job with ``changed`` (the review of slice 7, M)."""
    from eeglayoutlab.jobs.design import DesignJobs
    from eeglayoutlab.jobs.kinds import design_evaluation_adapter

    _, interpreter = ns.install(scratch, tmp_path)
    found = extensions.read_enabled()
    ((prefix, executable), held), = [(environment, item) for environment, item in found.items()
                                     if environment[1] == extensions.executable_path(interpreter)]
    other = str(tmp_path / 'elsewhere' / 'bin' / 'python')
    found[(prefix, other)] = dict(held)
    extensions._write_enabled(found)
    original = extensions.Selected.payload

    def payload(self):
        return original(self).replace(json.dumps(executable)[1:-1], other)

    monkeypatch.setattr(extensions.Selected, 'payload', payload)

    async def scenario():
        jobs = DesignJobs(str(ROOT), interpreter, timeout_ms=300000)
        prepared = await design_evaluation_adapter(jobs).prepare(ns.request(ns.bank_design(), 's7.exponential'))
        submitted = await jobs.submit(prepared)
        while jobs.active is not None:
            await asyncio.sleep(0.05)
        return jobs.jobs[submitted['job']['id']]

    job = asyncio.run(scenario())
    assert job.status == 'failed' and '原因 changed' in job.message, job.message
    assert ns.stored(job.key) is None


def test_the_worker_resolves_an_executable_as_the_service_does(tmp_path):
    """``running._executable_path`` is a copy of ``jobs.extensions.executable_path`` (a worker imports nothing of
    the task system): equal on a real interpreter, a link in its directory, a link out of its environment and a bare
    name."""
    import os
    import sys

    from eeglayoutlab.adapters.extensions import running

    env = tmp_path / 'env' / 'bin'
    env.mkdir(parents=True)
    (env / 'python').symlink_to(sys.executable)
    (env / 'python3').symlink_to('python')
    for given in (sys.executable, str(env / 'python'), str(env / 'python3'), 'python3', os.path.basename(sys.executable)):
        assert running._executable_path(given) == extensions.executable_path(given), given


def _http(interpreter: str, workspace: Path, bodies: list) -> list:
    """Each body posted to ``/api/design-evaluation/jobs`` of the application on the checkout, whose evaluation
    interpreter is ``interpreter``: ``(status, answer)``, the answer of an accepted one its job's view at its end."""
    import dataclasses

    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.server.app import create_app
    from service.compute_support import json_body, poll, post
    from service.service_support import loopback_client, service_config

    workspace.mkdir()
    runtime = dataclasses.replace(runtime_config(str(ROOT), interpreter, env={}), native_python=interpreter)
    app = create_app(dataclasses.replace(service_config(ROOT, None, workspace), runtime=runtime))
    app.compute.radius_options.update({'serve_searches': False})
    app.compute.memory = lambda: 0
    answers = []
    with loopback_client(app, csrf=True) as client:
        for body in bodies:
            response = post(client, '/api/design-evaluation/jobs', body)
            if response.status_code not in (200, 202):
                answers.append((response.status_code, json_body(response)))
                continue
            job = json_body(response)['job']
            answers.append((200, poll(client, job['id'], kind='design-evaluation', limit=600)))
    return answers


def _design_records() -> list:
    from eeglayoutlab.jobs.records import RecordStore

    return sorted(Path(RecordStore(str(ROOT)).path('design', '0' * 64)).parent.glob('*/cache.json'))


@ns.REAL_BANK
def test_the_service_the_command_line_and_the_python_interface_give_the_same_bytes(scratch, tmp_path):
    """The same request over HTTP (the application, its queue and the service), by the command line and by the
    Python interface, in one scratch interpreter: one canonical request, one key and identity, the same result but
    for its elapsed time. Over HTTP a plugin that cannot be used is a 400 with its reason, before any receipt."""
    _, interpreter = ns.install(scratch, tmp_path)
    raw = ns.request(ns.bank_design(), 's7.exponential', {'length_mm': 30})
    (status, view), (refused, error) = _http(interpreter, tmp_path / 'workspace',
                                             [raw, ns.request(raw['design'], 's7.absent')])
    assert status == 200 and view['status'] == 'completed', view
    assert refused == 400 and '原因 missing' in json.dumps(error, ensure_ascii=False), error
    (record,) = _design_records()
    stored = jsjson.parse(record.read_text(encoding='utf-8'))
    cli = ns.cli(interpreter, raw)
    (answer,) = ns.api(interpreter, [ns.api_keywords(raw)])
    assert 'value' in answer, answer

    def masked(result):
        return jsjson.stringify({**result, 'elapsed_seconds': 0})

    assert stored['key'] == cli['key'] and _design_records() == [record]  # the command line writes no record
    assert stored['identity'] == cli['identity'] and list(cli['identity'])[-1] == 'extensions'
    assert masked(stored['result']) == masked(cli['result']) == masked(answer['value'])
    assert stored['result']['request'] == cli['request']


@ns.REAL_BANK
def test_metrics_through_the_service_the_command_line_and_the_python_interface_give_the_same_bytes(scratch, tmp_path):
    """A corpus of requests with metric plugins (plan 0006, slice 8) over HTTP, by the command line and by the Python
    interface: metrics alone (given out of order, one with options written as a float), metrics with a noise plugin,
    and the first again with its options written otherwise. Each gives one canonical request, key and identity, and
    the same result but for its elapsed time; the options written otherwise are the same request and key (over HTTP a
    cached view). A metric that cannot be used is a 400 with its reason, before any receipt."""
    _, interpreter = ms.install(scratch, tmp_path, with_noise=True)
    design = ns.bank_design()
    corpus = [ms.request(design, [('s8.spread', {'scale': 2.0}), 's8.inspects']),
              ms.request(design, ['s8.echo', 's8.spread'], 's7.exponential', {'length_mm': 30}),
              ms.request(design, [('s8.inspects', {'scale': 1}), ('s8.spread', {'scale': 2})])]
    bodies = [jsjson.stringify(raw) for raw in corpus]
    bodies[2] = bodies[2].replace('"scale":2}', '"scale":2e0}', 1)
    answers = _http(interpreter, tmp_path / 'workspace', [jsjson.parse(body) for body in bodies]
                    + [ms.request(design, ['s8.spread', 's8.absent'])])
    *accepted, (refused, error) = answers
    assert all(status == 200 and view['status'] == 'completed' for status, view in accepted), accepted
    assert refused == 400 and '原因 missing' in json.dumps(error, ensure_ascii=False), error
    assert accepted[0][1]['key'] == accepted[2][1]['key'] != accepted[1][1]['key']
    records = {jsjson.parse(path.read_text(encoding='utf-8'))['key']: jsjson.parse(path.read_text(encoding='utf-8'))
               for path in _design_records()}
    assert sorted(records) == sorted({accepted[0][1]['key'], accepted[1][1]['key']})
    # One process a call: a plugin's module counts its calls in its describe(), across the calls of one process.
    answers = [ns.api(interpreter, [ns.api_keywords(raw)])[0] for raw in corpus[:2]]

    def masked(result):
        return jsjson.stringify({**result, 'elapsed_seconds': 0})

    for raw, answer, (_, view) in zip(corpus, answers, accepted):
        assert 'value' in answer, answer
        stored = records[view['key']]
        cli = ns.cli(interpreter, raw)
        assert stored['key'] == cli['key'] and stored['identity'] == cli['identity']
        assert masked(stored['result']) == masked(cli['result']) == masked(answer['value']) == masked(view['result'])
        assert stored['result']['request'] == cli['request'] == answer['value']['request']
        assert [item['id'] for item in stored['result']['request']['extension_metrics']] == sorted(
            item['id'] for item in raw['extension_metrics'])
    assert len(_design_records()) == 2  # the command line writes no record


# --- The canonical options, the same for the three users (the review of slice 7, P) -------------------------------

# Groups of options given for ``s7.typed`` (an integer ``order``, 1 to 10, default 2; a number ``scale``, default 1; a
# number ``offset``, -1 to 1, default 0), each as JSON text: within a group, one canonical request and one key for
# every user. Negative zero, 1e21 written three ways, 30.0 against 30, an integer given as 3.0, defaults left out or
# written.
OPTION_GROUPS = [
    ['{}', '{"order": 2, "scale": 1, "offset": 0}', '{"offset": -0}', '{"order": 2.0, "scale": 1.0, "offset": -0.0}',
     '{"offset": 0e5, "scale": 1e0}'],
    ['{"scale": 1e21}', '{"scale": 1000000000000000000000}', '{"scale": 1E+21, "order": 2}'],
    ['{"order": 3.0}', '{"order": 3}', '{"order": 3e0, "offset": -0}'],
    ['{"scale": 30.0}', '{"scale": 30}', '{"scale": 3e1, "order": 2.0}'],
]

API_CANONICAL = r'''
import json, sys
from eeglayoutlab import api
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.workflows import design_evaluation

arguments = json.loads(sys.argv[1])
out = []
for text in arguments['options']:
    options = jsjson.parse(text)  # the values a caller of the Python interface gives: -0.0, 1e+21, 30.0, 3.0
    request = api._design_request(arguments['design'], xyz_mm=None, region_indices=None, name=None, action='evaluate',
                                  radius_mm=6, seed=42, noise_model={'kind': 'plugin', 'id': 's7.typed',
                                                                     'options': options},
                                  data_prior=None, conductivity_scenario=None, head_id=None, robustness=None,
                                  min_spacing_mm=None)
    design_evaluation.validate_request(request)
    canonical, _ = api._plugin_selection(request)
    out.append(jsjson.stringify(canonical))
print(json.dumps(out))
'''


@ns.REAL_BANK
def test_options_written_alike_give_one_request_and_key_to_every_user(scratch, tmp_path, monkeypatch):
    """The options of ``OPTION_GROUPS`` over HTTP (the body's JSON text as given), by the command line
    (``--noise-options`` as given) and by the Python interface (the values JSON gives): within a group one canonical
    request, byte for byte, and one key; across groups, other keys. The service computes one record per group."""
    from eeglayoutlab.cli import run as cli_run, science

    _, interpreter = ns.install(scratch, tmp_path)
    design = ns.bank_design()
    base = jsjson.stringify(ns.request(design, 's7.typed', {}))
    bodies = [base.replace('"options":{}', f'"options":{text}', 1) for group in OPTION_GROUPS for text in group]
    answers = _http(interpreter, tmp_path / 'workspace', bodies)
    assert all(status == 200 and view['status'] == 'completed' for status, view in answers), answers
    http = [(view['key'], jsjson.stringify(view['result']['request'])) for _, view in answers]

    # The command line: its key and canonical request as it forms them before its worker (stopped there).
    class Stop(Exception):
        pass

    formed = []
    original = cli_run.design_context

    def context(*arguments, **keywords):
        found = original(*arguments, **keywords)
        formed.append((found.key, jsjson.stringify(arguments[3])))
        raise Stop

    monkeypatch.setattr(cli_run, 'design_context', context)
    environment = ns.cli_environment(interpreter)  # one reading of the inputs for every run
    monkeypatch.setattr(cli_run, 'build_environment', lambda command, options_: environment)
    design_file = tmp_path / 'design.json'
    design_file.write_text(json.dumps(design), encoding='utf-8')
    for index, group in enumerate(OPTION_GROUPS):
        for number, text in enumerate(group):
            assert science.run_science(['evaluate', '--design', str(design_file), '--noise-plugin', 's7.typed',
                                        '--noise-options', text, '--out-dir',
                                        str(tmp_path / f'cli-{index}-{number}')]) != 0
    assert len(formed) == len(bodies)
    api = ns.script(interpreter, API_CANONICAL, {'design': design,
                                                 'options': [text for group in OPTION_GROUPS for text in group]})

    assert http == formed and [request for _, request in http] == api
    offset = 0
    keys = []
    for group in OPTION_GROUPS:
        found = http[offset:offset + len(group)]
        assert len(set(found)) == 1, (group, found)
        keys.append(found[0][0])
        offset += len(group)
    assert len(set(keys)) == len(OPTION_GROUPS)
    first, large = (jsjson.parse(http[0][1]), jsjson.parse(http[len(OPTION_GROUPS[0])][1]))
    assert jsjson.stringify(first['noise_model']) == \
        '{"kind":"plugin","id":"s7.typed","options":{"offset":0,"order":2,"scale":1}}'
    assert jsjson.stringify(large['noise_model']['options']) == '{"offset":0,"order":2,"scale":1e+21}'


# --- A finished task's view, and a prepared request (the review of slice 7, decision 1 and H) -----------------------

@ns.REAL_BANK
def test_a_finished_task_is_viewed_from_the_kept_catalog_and_a_disabled_plugin_fails_the_view(scratch, tmp_path,
                                                                                             monkeypatch):
    """The view of a finished task that the next instance of the application no longer holds forms its key again
    from the catalog as it was kept, with the enablement read now: no probe starts (``_identify`` is not called)
    while the catalog answers. With the plugin disabled since, the view is failed with the selection's public
    message and says that the record stays in the library; the record is there, and the plugin enabled again shows
    the result (decision 1 of the review of slice 7)."""
    import dataclasses

    from eeglayoutlab.jobs import queue as queue_module
    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.server.app import create_app
    from service.compute_support import json_body, poll, post
    from service.service_support import loopback_client, service_config

    _, interpreter = ns.install(scratch, tmp_path)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    runtime = dataclasses.replace(runtime_config(str(ROOT), interpreter, env={}), native_python=interpreter)

    def application():
        app = create_app(dataclasses.replace(service_config(ROOT, None, workspace), runtime=runtime))
        app.compute.radius_options.update({'serve_searches': False})
        app.compute.memory = lambda: 0
        return loopback_client(app, csrf=True)

    with application() as client:
        response = post(client, '/api/design-evaluation/jobs', ns.request(ns.bank_design(), 's7.exponential'))
        assert response.status_code in (200, 202), response.text
        job = poll(client, json_body(response)['job']['id'], kind='design-evaluation', limit=600)
        assert job['status'] == 'completed', job
    probes = []
    original = extensions._identify

    def identify(*arguments, **keywords):
        probes.append(arguments)
        return original(*arguments, **keywords)

    monkeypatch.setattr(extensions, '_identify', identify)
    path = f"/api/design-evaluation/jobs/{job['id']}"
    with application() as client:
        probes.clear()  # what the view starts, not the application
        view = json_body(client.get(path))['job']
        assert view['status'] == 'completed' and view['key'] == job['key'] and probes == [], view
    ns.disable(interpreter)
    with application() as client:
        probes.clear()  # what the view starts, not the application
        view = json_body(client.get(path))['job']
        assert view['status'] == 'failed' and view['result'] is None, view
        assert '原因 disabled' in view['message'] and view['message'].endswith(queue_module.VIEW_PLUGIN_RECORD_KEPT)
        assert probes == [] and ns.stored(job['key']) is not None
    enable_directly(interpreter, [ns.DISTRIBUTION])
    with application() as client:
        probes.clear()  # what the view starts, not the application
        view = json_body(client.get(path))['job']
        assert view['status'] == 'completed' and probes == [], view


@ns.REAL_BANK
def test_a_prepared_request_is_selected_again_when_it_is_submitted(scratch, tmp_path):
    """The queue's prepared request holds the key it was prepared with; the service normalizes its request and
    selects its plugin again at the submission, so a plugin disabled between the two is refused there (H: no context
    prepared earlier is trusted by a submission)."""
    from eeglayoutlab.jobs.design import DesignJobs
    from eeglayoutlab.jobs.kinds import design_evaluation_adapter

    _, interpreter = ns.install(scratch, tmp_path)

    async def scenario():
        jobs = DesignJobs(str(ROOT), interpreter, timeout_ms=300000)
        prepared = await design_evaluation_adapter(jobs).prepare(ns.request(ns.bank_design(), 's7.exponential'))
        ns.disable(interpreter)
        with pytest.raises(extensions.SelectionError) as refused:
            await jobs.submit(prepared)
        assert refused.value.reason == 'disabled' and jobs.active is None

    asyncio.run(scenario())


# --- One interface for the service and the worker (the review of slice 7, the interface's sharing) ------------------

def _code_root(tmp_path: Path) -> Path:
    """A scientific root that holds code: what the closures name of the checkout's ``src``, and the manifest
    (``eeglayoutlab.workers.closure --copy-to``)."""
    import shutil

    from eeglayoutlab.workers import closure

    root = tmp_path / 'root'
    assert closure.main(['--source', str(ROOT / 'src'), '--copy-to', str(root / 'src')]) == 0
    shutil.copy(ROOT / 'src/eeglayoutlab/workers' / closure.MANIFEST,
                root / 'src/eeglayoutlab/workers' / closure.MANIFEST)
    return root


@ns.REAL_BANK
def test_a_code_tree_whose_plugin_interface_is_not_the_services_refuses_a_plugin(scratch, tmp_path):
    """The service makes a plugin's options canonical with its own ``eeglayoutlab.plugins``, the worker computes with
    the code tree's. A root whose ``src`` holds the interface one byte apart is refused at the selection
    (``host_mismatch``, a public message), and a submission runs nothing and writes no record; the same root with the
    same bytes selects as the checkout does. A request that selects no plugin does not read the interface."""
    from eeglayoutlab.jobs import design
    from eeglayoutlab.jobs.design import DesignJobs

    _, interpreter = ns.install(scratch, tmp_path)
    root = _code_root(tmp_path)
    raw = ns.request(ns.bank_design(), 's7.exponential', {'length_mm': 30})
    assert extensions.interface_skew(str(ROOT)) is None and extensions.interface_skew(str(root)) is None
    canonical, chosen = design.plugin_selection(str(root), interpreter, raw)
    assert canonical == design.plugin_selection(str(ROOT), interpreter, raw)[0] and chosen.plugins

    interface = root / 'src/eeglayoutlab/plugins/__init__.py'
    original = interface.read_bytes()
    interface.write_bytes(original + b'\n')
    assert extensions.interface_skew(str(root)) == 'eeglayoutlab.plugins'
    with pytest.raises(extensions.SelectionError) as refused:
        design.plugin_selection(str(root), interpreter, raw)
    assert (refused.value.reason, refused.value.detail) == ('host_mismatch', 'eeglayoutlab.plugins')
    assert '服务与代码树中的插件接口不同' in str(refused.value) and '原因 host_mismatch' in str(refused.value)
    assert str(tmp_path) not in str(refused.value)

    async def scenario():
        jobs = DesignJobs(str(root), interpreter, timeout_ms=300000)
        with pytest.raises(extensions.SelectionError) as again:
            await jobs.submit(raw)
        assert again.value.reason == 'host_mismatch' and jobs.active is None and not jobs.jobs

    asyncio.run(scenario())
    assert _design_records() == []
    assert design.plugin_selection(str(root), interpreter, ns.request(ns.bank_design(), None)) is None

    interface.write_bytes(original)
    assert design.plugin_selection(str(root), interpreter, raw)[0] == canonical


def test_the_interface_is_compared_as_the_service_imported_it(tmp_path, monkeypatch):
    """The digest of the service's interface is read once, when ``jobs.extensions`` is imported: the service's file
    edited afterwards, and the code tree's alike, is not the code the service runs, and a plugin request is refused
    (the second review of slice 7, 7). Nothing is probed before the refusal."""
    from eeglayoutlab import plugins

    root = _code_root(tmp_path)
    assert extensions.interface_skew(str(root)) is None
    edited = Path(plugins.__file__).read_bytes() + b'\n'
    service = tmp_path / 'service/eeglayoutlab/plugins/__init__.py'
    service.parent.mkdir(parents=True)
    service.write_bytes(edited)
    monkeypatch.setattr(plugins, '__file__', str(service))  # the service's own file, edited after its import
    (root / 'src/eeglayoutlab/plugins/__init__.py').write_bytes(edited)  # and the code tree's, alike
    assert extensions.interface_skew(str(root)) == 'eeglayoutlab.plugins'
    monkeypatch.setattr(extensions, '_identify', lambda *arguments, **keywords: pytest.fail('a probe'))
    with pytest.raises(extensions.SelectionError) as refused:
        extensions.select(str(root), str(tmp_path / 'python'), [('noise_models', 'x.y', {})], action='evaluate',
                          head_id=None, electrodes=16)
    assert refused.value.reason == 'host_mismatch'


@ns.REAL_BANK
def test_a_finished_task_whose_catalog_is_not_kept_is_failed_without_a_probe(scratch, tmp_path, monkeypatch):
    """The view of a finished task never probes: with the kept catalog gone, the plugin is ``unavailable``
    (``not_kept``) for the view, which is failed with that public message and says the record stays (the second
    review of slice 7, 9)."""
    import dataclasses
    import os

    from eeglayoutlab.jobs import queue as queue_module
    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.server.app import create_app
    from service.compute_support import json_body, poll, post
    from service.service_support import loopback_client, service_config

    _, interpreter = ns.install(scratch, tmp_path)
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    runtime = dataclasses.replace(runtime_config(str(ROOT), interpreter, env={}), native_python=interpreter)

    def application():
        app = create_app(dataclasses.replace(service_config(ROOT, None, workspace), runtime=runtime))
        app.compute.radius_options.update({'serve_searches': False})
        app.compute.memory = lambda: 0
        return loopback_client(app, csrf=True)

    with application() as client:
        response = post(client, '/api/design-evaluation/jobs', ns.request(ns.bank_design(), 's7.exponential'))
        assert response.status_code in (200, 202), response.text
        job = poll(client, json_body(response)['job']['id'], kind='design-evaluation', limit=600)
        assert job['status'] == 'completed', job
    probes = []
    original = extensions._identify

    def identify(*arguments, **keywords):
        probes.append(arguments)
        return original(*arguments, **keywords)

    monkeypatch.setattr(extensions, '_identify', identify)
    with application() as client:
        probes.clear()  # what the view starts, not the application
        os.remove(extensions.catalog_path())
        view = json_body(client.get(f"/api/design-evaluation/jobs/{job['id']}"))['job']
        assert view['status'] == 'failed' and view['result'] is None, view
        assert '原因 unavailable' in view['message'] and 'not_kept' in view['message'], view['message']
        assert view['message'].endswith(queue_module.VIEW_PLUGIN_RECORD_KEPT) and probes == []
    assert ns.stored(job['key']) is not None


# --- Plugin API 1.0.0: 0.5's range on every live path (plan 0007, Q7 and Q13; the review of slice 5) -------------

class _Old:
    """A noise model written for 0.5: its range, ``>=0.1.0,<0.2.0``, does not hold 1.0.0."""
    api = '>=0.1.0,<0.2.0'
    label = {'en': 'Old noise'}
    description = {'en': 'Written for 0.5.'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {}}
    capabilities: dict = {}
    calibration = 'marginal'

    def __init__(self, options):
        self.options = options

    def covariance(self, scene):
        raise NotImplementedError

    def describe(self):
        return {}


_DETAIL = 'declaration api_incompatible >=1.0.0,<2.0.0'


def _documents() -> tuple[dict, dict]:
    """0.5's declaration document of ``_Old`` and 1.0's, both canonical (the old one read as a stored record's)."""
    from eeglayoutlab.adapters.extensions import options
    old = options.declaration_document(_Old, 'noise_models')
    stored = jsjson.parse(options.check_declaration('noise_models', 'example.old', old, stored=True).text)
    return stored, {**stored, 'api': options.API_RANGE}


def test_a_selection_of_a_plugin_with_the_range_of_0_5_names_the_range_to_declare():
    """The one check of a selection (the service, the command line, the Python API) and the one reading of a catalog's
    status refuse it with ``declaration api_incompatible >=1.0.0,<2.0.0`` as its detail, which the command line prints
    in English; another refused declaration keeps the detail ``declaration``."""
    old, new = _documents()
    common = {'action': 'evaluate', 'head_id': None, 'electrodes': 64, 'role': 'evaluation'}
    with pytest.raises(extensions.SelectionError) as refused:
        extensions.checked_selection('noise_models', 'example.old', old, {}, **common)
    assert (refused.value.reason, refused.value.detail) == ('refused', _DETAIL)
    assert str(refused.value) == ('插件未通过发现检查（插件 noise_models:example.old，原因 refused，'
                                  f'{_DETAIL}，解释器 evaluation）')
    assert english(str(refused.value)) == ('The plugin did not pass the discovery checks (plugin noise_models:example.old, '
                                           f'reason refused, {_DETAIL}, interpreter evaluation)')
    assert extensions.checked_selection('noise_models', 'example.old', new, {}, **common)[0].document['api'] == \
        '>=1.0.0,<2.0.0'
    with pytest.raises(extensions.SelectionError) as refused:
        extensions.checked_selection('noise_models', 'example.old', {**new, 'label': {'fr': 'Bruit'}}, {}, **common)
    assert refused.value.detail == 'declaration'
    listed = {'status': 'refused', 'reason': 'declaration', 'detail': 'api_incompatible', 'at': 'api'}
    for item, detail in ((listed, _DETAIL), ({**listed, 'detail': 'language', 'at': 'label.fr'}, 'declaration')):
        with pytest.raises(extensions.SelectionError) as refused:
            extensions.refuse_unready(item, 'noise_models:example.old', 'evaluation')
        assert (refused.value.reason, refused.value.detail) == ('refused', detail)


def test_a_probe_and_a_kept_answer_refuse_the_range_of_0_5(monkeypatch):
    """A probe's ready answer with 0.5's range is refused (``declaration``, ``api_incompatible`` at ``api``, its
    message naming the range to declare), and a kept ready answer that holds it is loaded again: no live path reads a
    declaration as stored."""
    old, new = _documents()
    item = {'group': 'noise_models', 'name': 'example.old'}
    answered = extensions._answered(item, {'status': 'ready', 'declaration': old})
    assert {key: answered[key] for key in ('status', 'reason', 'detail', 'at')} == \
        {'status': 'refused', 'reason': 'declaration', 'detail': 'api_incompatible', 'at': 'api'}
    assert 'a plugin for it declares api = ">=1.0.0,<2.0.0"' in answered['message']
    monkeypatch.setattr(extensions.design_result, '_entry_digests', lambda entry: ('a' * 64, 'b' * 64))
    kept = {'status': 'ready', 'entry': {}, 'findings': [], 'code_sha256': 'a' * 64, 'identity_sha256': 'b' * 64}
    assert extensions._result(item, {**kept, 'declaration': new})
    assert not extensions._result(item, {**kept, 'declaration': old})
