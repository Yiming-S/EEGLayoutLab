"""``GET /api/extensions`` (``eeglayoutlab-extensions/1``; plan 0006, slice 5; ``server/routes/extensions.py``).

- It lists the built-ins (a format by its labels, suffixes and directions) and, for each environment that computes,
  by its roles, the plugins there with their statuses; no byte of it names a path.
- The environments are those of the runtime, not the serving process's own: ``eeglayoutlab serve`` run by one
  interpreter, with a plugin installed from a wheel and enabled there, lists the plugin of the interpreter that
  computes, installed editable and enabled there, and not its own.
- ``serve --no-plugins`` lists no plugin and probes nothing.
- ``EEGLAYOUTLAB_EXTENSIONS`` in the service's environment never reaches a worker (``jobs.launch``).
- Every string of an entry, refused ones included, that could name a path is withheld.
- A catalog that does not hold what it should is read again, never an error of the route.
- ``contracts/api-formats.md`` and the OpenAPI document (``ExtensionsResponse``) describe the response.
"""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

from eeglayoutlab.jobs import extensions, launch
from eeglayoutlab.jobs.runtime import RuntimeConfig
from eeglayoutlab.plugins import API_VERSION
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server.app import create_app
from eeglayoutlab.server.workspace import read_runtime
from plugins.probe_support import (METRIC, MARKERS, ROOT, Scratch, distribution, imports, plugin, project,
                                   python, simple)

from .service_support import loopback_client, service_config, synthetic_root

SERVICE = all(__import__('importlib').util.find_spec(name) for name in ('fastapi', 'uvicorn', 'httpx'))
# Skipped without the service extra and httpx, except in CI (EEG_REQUIRE_SCHEMA_PARITY=1), where it fails (plan 0006,
# slice 12), as tests/plugins/test_builtin_descriptors.py does without Node.
if not SERVICE and os.environ.get('EEG_REQUIRE_SCHEMA_PARITY') == '1':
    raise RuntimeError('EEG_REQUIRE_SCHEMA_PARITY=1 but the service extra or httpx is not installed')
needs_service = pytest.mark.skipif(not SERVICE, reason='the service extra and httpx are required to run the command')


def _no_path(body: bytes, *places: Path) -> None:
    """No byte of ``body`` names a path: not the places given (as written and as real paths), the checkout, the
    home directory, a temporary directory or an installation's files."""
    text = body.decode('utf-8')
    for place in (*places, ROOT, Path.home()):
        for spelled in {str(place), os.path.realpath(place)}:
            assert spelled not in text, spelled
    for fragment in ('site-packages', '.dist-info', 'file:', '/private/', '/var/folders', '/tmp/', '/Users/',
                     '/home/', 'bin/python'):
        assert fragment not in text, fragment


def _get(root: Path, **config) -> tuple[int, bytes]:
    app = create_app(replace(service_config(root, workspace=root / 'workspace'), **config))
    with loopback_client(app) as client:
        response = client.get('/api/extensions')
        return response.status_code, response.content


def test_the_route_lists_the_builtins_and_each_computing_environment_with_no_path(tmp_path, monkeypatch):
    monkeypatch.setenv(MARKERS, str(tmp_path))
    scratch = Scratch(tmp_path)
    env = scratch.environment('compute')
    simple(scratch.site(env), 'route-metric', 'metrics', 'scratch.route')
    simple(scratch.site(env), 'idle-metric', 'metrics', 'scratch.idle')
    extensions.enable(str(ROOT), [(python(env), extensions.ROLES)], 'route-metric')
    root = synthetic_root(tmp_path / 'root')
    runtime = RuntimeConfig(repository_root=str(root), python=python(env), native_python=python(env))
    status, body = _get(root, runtime=runtime)
    assert status == 200
    _no_path(body, tmp_path, env)
    document = jsjson.parse(body.decode('utf-8'))
    assert list(document) == ['schema', 'api_version', 'plugins', 'builtins', 'environments']
    assert (document['schema'], document['api_version'], document['plugins']) == ('eeglayoutlab-extensions/1',
                                                                                  API_VERSION, True)
    builtins = document['builtins']
    assert len(builtins) == len(extensions.BUILTINS) and all(item['builtin'] is True for item in builtins)
    assert {item['group'] for item in builtins} == set(extensions.GROUPS)
    for item in builtins:
        if item['group'] == 'coordinate_formats':
            assert sorted(item['declaration']) == ['label', 'read', 'suffixes', 'write'] and 'value' not in item
    assert any('value' in item for item in builtins if item['group'] == 'noise_models')
    [environment] = document['environments']
    assert environment['roles'] == ['evaluation', 'search'] and 'error' not in environment
    by = {item['name']: item for item in environment['plugins']}
    ready = by['scratch.route']
    assert sorted(ready) == ['builtin', 'declaration', 'distribution', 'group', 'name', 'status', 'version']
    assert (ready['status'], ready['distribution'], ready['version'], ready['builtin']) == ('ready', 'route-metric',
                                                                                          '1.0', False)
    assert ready['declaration']['label'] == {'en': 'Scratch metric'}
    assert by['scratch.idle'] == {'group': 'metrics', 'name': 'scratch.idle', 'builtin': False,
                                  'distribution': 'idle-metric', 'version': '1.0', 'status': 'disabled',
                                  'reason': 'not_enabled'}
    # An environment that cannot be probed is listed by its roles and its error alone.
    runtime = RuntimeConfig(repository_root=str(root), python=str(tmp_path / 'none/bin/python'),
                            native_python=python(env))
    status, body = _get(root, runtime=runtime)
    _no_path(body, tmp_path, env)
    listed = jsjson.parse(body.decode('utf-8'))['environments']
    assert [item['roles'] for item in listed] == [['evaluation'], ['search']]
    assert listed[1] == {'roles': ['search'], 'error': 'probe_failed', 'plugins': []}


def test_no_plugins_lists_none_and_probes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, '_run', lambda *args: pytest.fail('a probe was started'))
    root = synthetic_root(tmp_path / 'root')
    status, body = _get(root, no_plugins=True)
    assert status == 200
    document = jsjson.parse(body.decode('utf-8'))
    assert (document['plugins'], document['environments']) == (False, [])
    assert len(document['builtins']) == len(extensions.BUILTINS)


def test_an_inherited_extensions_variable_never_reaches_a_worker():
    given = {'EEGLAYOUTLAB_EXTENSIONS': '["inherited"]', 'A': 'b'}
    for script in (launch.worker('design_evaluation'), extensions.PROBE_SCRIPT, 'scripts/other.py'):
        started = launch.environment('/r', script, given)
        assert 'EEGLAYOUTLAB_EXTENSIONS' not in started and started['A'] == 'b'
    assert given['EEGLAYOUTLAB_EXTENSIONS'] == '["inherited"]'
    assert launch.EXTENSIONS_ENVIRONMENT == 'EEGLAYOUTLAB_EXTENSIONS'


def _serve(python_path: str, workspace: Path, root: Path, env: dict, *flags: str) -> tuple[bytes, str]:
    """Runs ``eeglayoutlab serve`` with ``python_path``, opens a session and GETs ``/api/extensions``."""
    import httpx

    process = subprocess.Popen([python_path, '-m', 'eeglayoutlab.cli.main', 'serve', str(workspace), '--root',
                                str(root), '--no-browser', *flags], cwd=root.parent, env=env,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 60
        while (runtime := read_runtime(str(workspace))) is None:
            assert process.poll() is None, process.communicate()[1][-3000:]
            assert time.monotonic() < deadline, 'serve did not write its runtime file'
            time.sleep(0.05)
        with httpx.Client(base_url=f'http://127.0.0.1:{runtime["port"]}', timeout=60) as client:
            assert client.get(f'/open?token={runtime["token"]}').status_code == 303
            response = client.get('/api/extensions')
            assert response.status_code == 200, response.text
            body = response.content
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=30)
        assert process.returncode == 0, err[-3000:]
        return body, out
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


@needs_service
def test_serve_lists_the_plugins_of_the_computing_environment_not_its_own(tmp_path, monkeypatch):
    markers = tmp_path / 'markers'
    markers.mkdir()
    scratch = Scratch(tmp_path)
    # The serving environment: a plugin installed from a wheel, and enabled there.
    serving = scratch.environment('serving')
    wheel = scratch.wheel(project(tmp_path / 'projects/wheel-metric', 'wheel-metric', 'metrics', 'scratch.wheel'),
                          tmp_path / 'wheels')
    scratch.pip(serving, 'install', '--no-index', '--no-deps', str(wheel))
    # The computing environment: another plugin, installed editable, and enabled there.
    computing = scratch.environment('computing')
    source = project(tmp_path / 'projects/editable-metric', 'editable-metric', 'metrics', 'scratch.editable')
    scratch.pip(computing, 'install', '--no-index', '--no-deps', '--no-build-isolation', '-e', str(source))
    for env, name in ((serving, 'wheel-metric'), (computing, 'editable-metric')):
        [environment] = extensions.enable(str(ROOT), [(python(env), extensions.ROLES)], name)
        assert [item['status'] for item in environment['entries']] == ['ready']
    # The service reads everything again, under its own environment.
    Path(extensions.catalog_path()).unlink()
    root = synthetic_root(tmp_path / 'root')
    environment = {name: value for name, value in os.environ.items() if not name.startswith(('EEG_', 'PYTHON'))}
    environment.update(PYTHONPATH=str(ROOT / 'src'), EEG_COMPUTE_PYTHON=python(computing),
                       EEGLAYOUTLAB_EXTENSIONS='["inherited"]', **{MARKERS: str(markers)})
    body, out = _serve(python(serving), tmp_path / 'workspace', root, environment)
    _no_path(body, tmp_path, serving, computing, source)
    document = jsjson.parse(body.decode('utf-8'))
    assert document['plugins'] is True
    [listed] = document['environments']
    assert listed['roles'] == ['evaluation', 'search']
    assert [(item['name'], item['distribution'], item['status']) for item in listed['plugins']] == [
        ('scratch.editable', 'editable-metric', 'ready')]
    # The serving process loaded the computing interpreter's plugin in a probe there, and nothing of its own; the
    # extensions' variable it inherited did not reach the probe.
    assert imports(markers, 'scratch.wheel') == []
    seen = imports(markers, 'scratch.editable')
    assert [value for _, value in seen] == ['None']
    # --no-plugins: none listed, nothing probed.
    body, out = _serve(python(serving), tmp_path / 'workspace', root, environment, '--no-plugins')
    document = jsjson.parse(body.decode('utf-8'))
    assert (document['plugins'], document['environments']) == (False, [])
    assert imports(markers, 'scratch.editable') == seen
    assert sys.executable != python(serving)


def test_no_string_of_an_entry_names_a_path_or_the_person(tmp_path, monkeypatch):
    """Every string the route gives of an entry, refused ones included, is withheld when it could name a path or the
    home directory, or holds a control character, or is too long; the user's name alone is no path, and is given."""
    import getpass

    monkeypatch.setenv(MARKERS, str(tmp_path))
    scratch = Scratch(tmp_path)
    env = scratch.environment('compute')
    site = scratch.site(env)
    user = getpass.getuser()
    points = {'/home/alice/private': 'leak_one:Plugin', f'{Path.home()}/x': 'leak_one:Plugin',
              'scratch.' + 'a' * 300: 'leak_one:Plugin', 'scratch.ctl\x1b[2J': 'leak_one:Plugin',
              f'scratch.{user}': 'leak_one:Plugin'}
    distribution(site, 'leak-one', files={'leak_one.py': plugin('scratch.leak', 'metrics')},
                 points={'metrics': points})
    info = distribution(site, 'leak-two', files={'leak_two.py': plugin('scratch.leaktwo', 'metrics')},
                        points={'metrics': {'scratch.leaktwo': 'leak_two:Plugin'}})
    (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: leak-two\nVersion: 1.0+/home/alice\n',
                                   encoding='utf-8')
    body = METRIC.replace("option_schema = {{'type': 'object', 'additionalProperties': False, 'properties': {{}}}}",
                          "option_schema = {{'type': 'object', 'additionalProperties': False, 'properties': {{"
                          "'/home/alice/key': {{'type': 'number'}}}}}}")
    distribution(site, 'leak-three', files={'leak_three.py': plugin('scratch.leakthree', 'metrics', body=body)},
                 points={'metrics': {'scratch.leakthree': 'leak_three:Plugin'}})
    extensions.enable(str(ROOT), [(python(env), extensions.ROLES)], 'leak-three')
    extensions.enable(str(ROOT), [(python(env), extensions.ROLES)], 'leak-two')
    root = synthetic_root(tmp_path / 'root')
    runtime = RuntimeConfig(repository_root=str(root), python=python(env), native_python=python(env))
    status, body_bytes = _get(root, runtime=runtime)
    assert status == 200
    _no_path(body_bytes, tmp_path, env)
    text = body_bytes.decode('utf-8')
    assert 'alice' not in text and '\\u001b' not in text and 'a' * 100 not in text
    assert f'"scratch.{user}"' in text
    [environment] = jsjson.parse(text)['environments']
    plugins = environment['plugins']
    assert len(plugins) == 7
    for item in plugins:
        for key in ('name', 'distribution', 'version', 'detail', 'at'):
            value = item.get(key)
            assert value is None or value == extensions.WITHHELD or (len(value) <= 128 and '/' not in value), item
    assert sum(item['name'] == extensions.WITHHELD for item in plugins) == 4
    three = [item for item in plugins if item['distribution'] == 'leak-three']
    assert three and three[0]['reason'] == 'declaration' and three[0]['at'] == extensions.WITHHELD


def test_a_catalog_that_does_not_hold_what_it_should_is_no_error_of_the_route(tmp_path, monkeypatch):
    monkeypatch.setenv(MARKERS, str(tmp_path))
    scratch = Scratch(tmp_path)
    env = scratch.environment('compute')
    simple(scratch.site(env), 'route-metric', 'metrics', 'scratch.route')
    extensions.enable(str(ROOT), [(python(env), extensions.ROLES)], 'route-metric')
    path = Path(extensions.catalog_path())
    kept = jsjson.parse(path.read_text(encoding='utf-8'))
    kept['environments'][0]['probes'][0]['result'] = {'status': 'ready'}
    path.write_text(jsjson.stringify(kept), encoding='utf-8')
    root = synthetic_root(tmp_path / 'root')
    runtime = RuntimeConfig(repository_root=str(root), python=python(env), native_python=python(env))
    status, body = _get(root, runtime=runtime)
    assert status == 200
    [environment] = jsjson.parse(body.decode('utf-8'))['environments']
    assert [item['status'] for item in environment['plugins']] == ['ready']


def test_the_contract_and_the_openapi_document_describe_the_route():
    text = (ROOT / 'contracts/api-formats.md').read_text(encoding='utf-8')
    [row] = [line for line in text.splitlines() if line.startswith('| `/api/extensions`')]
    assert '`detail` (the code) for `resolution` and `declaration`, and `at` (where) for `declaration`' in row
    assert 'for `resolution` and `declaration`, `detail` (the code) and `at`' not in row
    from eeglayoutlab.server.openapi import openapi_document

    document = openapi_document()
    operation = document['paths']['/api/extensions']['get']
    schema = operation['responses']['200']['content']['application/json']['schema']
    assert schema == {'$ref': '#/components/schemas/ExtensionsResponse'}
    assert 'ExtensionsResponse' in document['components']['schemas']
    generated = jsjson.parse((ROOT / 'contracts/generated/openapi.json').read_text(encoding='utf-8'))
    assert '/api/extensions' in generated['paths']


def test_a_probe_cancelled_by_the_shutdown_is_answered(monkeypatch):
    """The service's shutdown cancels a request still waiting for the probe of its interpreters: a 503, not a traceback
    in the log (review of plan 0007's slice 4)."""
    import asyncio
    import threading
    from types import SimpleNamespace

    from fastapi import FastAPI

    from eeglayoutlab.server.routes import extensions as route

    started, proceed = threading.Event(), threading.Event()

    def build(config, compute):
        started.set()
        proceed.wait(30)
        return {}
    monkeypatch.setattr(route, 'build_extensions', build)
    app = FastAPI()
    route.add_routes(app, SimpleNamespace())
    [endpoint] = [item.endpoint for item in app.routes if getattr(item, 'name', None) == 'extensions']

    async def scenario():
        task = asyncio.create_task(endpoint())
        assert await asyncio.to_thread(started.wait, 30)
        task.cancel()
        answer = await task
        proceed.set()
        assert answer.status_code == 503 and '计算服务正在重启' in answer.body.decode('utf-8')

    asyncio.run(scenario())
