"""``POST /api/coordinates/read`` and ``POST /api/coordinates/export`` (plan 0006, slice 10;
``server/routes/coordinates.py``): coordinate-format plugins for the web app.

- A read takes each file as ``{name, bytes_base64}`` and answers ``{design}``, whose ``source_metadata`` is an
  ``electrode-coordinate-source/4`` with the SHA-256 of each file's exact bytes; an export answers
  ``{files: [{name, text}]}`` once every name is checked.
- Both need the session cookie, the compute token and the same origin; both hold the evaluation lane's execution
  slot while they run (``409 compute_busy`` while it is held, ``503`` before the lanes exist) and give it back
  whatever happens.
- A request out of shape, a file refused, a plugin that cannot be used or fails is ``400`` with a public message
  (no path, no text of the plugin's); a body over its limit is ``413``, another media type ``415``;
  ``serve --no-plugins`` refuses every plugin before any worker.
- The OpenAPI document holds both routes and their models.

The plugins are installed in scratch environments only (``tests/plugins/format_support.py``).
"""
from __future__ import annotations

import asyncio
import base64
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs import formats  # noqa: E402
from eeglayoutlab.jobs.runtime import RuntimeConfig  # noqa: E402
from eeglayoutlab.jobs.slot import ExecutionSlot, InstallationLock  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.server.app import create_app  # noqa: E402
from eeglayoutlab.server.openapi import openapi_document  # noqa: E402
from eeglayoutlab.server.routes import coordinates  # noqa: E402

from plugins import format_support as fs  # noqa: E402
from plugins.noise_support import REAL_BANK  # noqa: E402
from plugins.probe_support import ROOT, Scratch, enable_directly  # noqa: E402

from .service_support import TOKENS, loopback_client, service_config  # noqa: E402

READ, EXPORT = '/api/coordinates/read', '/api/coordinates/export'
HEADERS = {'content-type': 'application/json'}


@pytest.fixture(scope='module')
def installed(tmp_path_factory):
    base = tmp_path_factory.mktemp('coordinate-routes')
    return fs.install(Scratch(base), base, enable=False)[1]


@pytest.fixture(scope='module')
def points():
    return fs.bank_points(16)


def service(tmp_path: Path, python: str, *, slots: bool = True, **config):
    """The application on the checkout's root, computing with ``python``, without its lifespan: the evaluation
    lane's slot is set as the started service sets it (``slots``), and the client holds the cookie and the token."""
    runtime = RuntimeConfig(repository_root=str(ROOT), python=python, native_python=python)
    app = create_app(replace(service_config(ROOT, workspace=tmp_path / 'workspace'), runtime=runtime, **config))
    if slots:
        app.compute.slots = {'evaluate': ExecutionSlot(), 'search': ExecutionSlot()}
    return app, loopback_client(app, csrf=True)


@pytest.fixture
def served(installed, tmp_path):
    enable_directly(installed, [fs.DISTRIBUTION])
    return service(tmp_path, installed)


def encoded(data: bytes) -> str:
    return base64.b64encode(data).decode('ascii')


def post(client, path: str, body, **headers):
    data = body if isinstance(body, bytes) else jsjson.stringify(body).encode('utf-8')
    return client.post(path, content=data, headers={**HEADERS, **headers})


def answer(response) -> dict:
    return jsjson.parse(response.content.decode('utf-8'))


def no_path(response) -> None:
    text = response.content.decode('utf-8')
    for fragment in (str(ROOT), str(Path.home()), '/private/', '/var/folders', '/tmp/', 'site-packages', 'Traceback',
                     'private message'):
        assert fragment not in text, fragment


@REAL_BANK
def test_a_read_gives_a_design_with_its_conversion_and_an_export_its_checked_files(served, points):
    app, client = served
    data = b'\xef\xbb\xbf' + fs.table_text(points, newline='\r\n').encode('utf-8')
    response = post(client, READ, {'reader': 's10.table', 'files': [{'name': 'scalp.s10',
                                                                     'bytes_base64': encoded(data)}],
                                   'name': 'From the page'})
    assert response.status_code == 200, response.text
    assert response.headers['content-type'] == 'application/json; charset=utf-8'
    body = answer(response)
    assert list(body) == ['design']
    design = body['design']
    assert design['name'] == 'From the page' and design['electrode_names'][0] == 'C1'
    source = design['source_metadata']
    assert source['schema'] == 'electrode-coordinate-source/4'
    assert source['files'] == [{'name': 'scalp.s10', 'sha256': hashlib.sha256(data).hexdigest()}]
    assert source['extension']['options'] == {'regions': True, 'unit': 'mm'}
    no_path(response)

    response = post(client, EXPORT, {'writer': 's10.split', 'options': {'unit': 'cm'}, 'design': design})
    assert response.status_code == 200, response.text
    files = answer(response)['files']
    assert [item['name'] for item in files] == ['front.s10', 'back.s10']
    assert all(list(item) == ['name', 'text'] for item in files)
    assert not app.compute.slots['evaluate'].busy


@REAL_BANK
def test_a_busy_evaluation_lane_is_409_and_nothing_runs(served, points, monkeypatch):
    app, client = served
    monkeypatch.setattr(formats, 'run', lambda *args, **kwargs: pytest.fail('a worker was started'))
    release = app.compute.slots['evaluate'].acquire('an evaluation')
    try:
        data = fs.table_text(points).encode('utf-8')
        response = post(client, READ, {'reader': 's10.table', 'files': [{'name': 'a.s10',
                                                                         'bytes_base64': encoded(data)}]})
        assert response.status_code == 409 and answer(response)['code'] == 'compute_busy'
        response = post(client, EXPORT, {'writer': 's10.table', 'design': {}})
        assert response.status_code == 409
    finally:
        release()


def _lane(slot: ExecutionSlot, tmp_path: Path, state: str):
    """Puts ``slot`` in ``state``; returns what undoes it."""
    if state == 'busy':
        return slot.acquire('an evaluation')
    if state == 'paused':
        slot.pause()
        return slot.resume
    if state == 'squeezed':
        partner = ExecutionSlot()
        slot.partner, slot.memory = partner, lambda: 0
        release = partner.acquire('a search')
        return lambda: (release(), setattr(slot, 'partner', None))
    path = tmp_path / 'evaluate.lock'
    path.touch()
    other = InstallationLock(str(tmp_path), str(path))
    assert other.try_acquire()
    slot.lock = InstallationLock(str(tmp_path), str(path))
    return lambda: (other.release(), setattr(slot, 'lock', None))


@REAL_BANK
@pytest.mark.parametrize('state, message', [
    ('busy', '评价通道正在计算（坐标评价、电极编辑、信号模拟或另一次格式转换），请稍后再使用格式插件'),
    ('paused', '服务以仅缓存模式运行，评价通道已暂停，不运行格式插件'),
    ('squeezed', '搜索正在计算，且无法确认有足够内存同时转换，请稍后再使用格式插件'),
    ('contended', '同一数据目录中的另一个进程正在用评价通道计算，请稍后再使用格式插件'),
])
def test_409_says_why_the_evaluation_lane_cannot_be_used(served, points, tmp_path, monkeypatch, state, message):
    """Each reason the slot refuses has its own words (review of slice 10, L3); nothing is selected or run."""
    app, client = served
    for name in ('run', 'select_format'):
        monkeypatch.setattr(formats, name, lambda *args, **kwargs: pytest.fail('a plugin was selected or run'))
    undo = _lane(app.compute.slots['evaluate'], tmp_path, state)
    try:
        data = fs.table_text(points).encode('utf-8')
        for path, body in ((READ, {'reader': 's10.table', 'files': [{'name': 'a.s10', 'bytes_base64': encoded(data)}]}),
                           (EXPORT, {'writer': 's10.table', 'design': {}})):
            response = post(client, path, body)
            assert response.status_code == 409 and answer(response) == {'error': message, 'code': 'compute_busy'}
    finally:
        undo()


@REAL_BANK
def test_the_plugin_is_selected_before_the_slot_is_taken(served, points, monkeypatch):
    """Selecting a plugin may probe its interpreter (up to the probes' own limits); it runs before the evaluation
    lane's slot is taken, as ``GET /api/extensions`` and an evaluation's submission select, so the slot is held only
    while the worker converts (review of slice 10, L1)."""
    app, client = served
    slot, seen = app.compute.slots['evaluate'], []
    select, run = formats.select_format, formats.run

    def selecting(*args, **kwargs):
        seen.append(('select', slot.busy))
        return select(*args, **kwargs)

    def running(*args, **kwargs):
        seen.append(('run', slot.busy))
        return run(*args, **kwargs)

    monkeypatch.setattr(formats, 'select_format', selecting)
    monkeypatch.setattr(formats, 'run', running)
    data = fs.table_text(points).encode('utf-8')
    response = post(client, READ, {'reader': 's10.table', 'files': [{'name': 'a.s10', 'bytes_base64': encoded(data)}]})
    assert response.status_code == 200, response.text
    assert seen == [('select', False), ('run', True)]
    assert not slot.busy


@REAL_BANK
def test_the_slot_is_given_back_after_a_timeout_and_the_next_conversion_runs(served, points, monkeypatch):
    app, client = served
    monkeypatch.setattr(formats, 'SECONDS', 2.0)
    data = fs.table_text(points).encode('utf-8')
    body = {'files': [{'name': 'a.s10', 'bytes_base64': encoded(data)}]}
    response = post(client, READ, {'reader': 's10.sleeps', **body})
    assert response.status_code == 400 and '原因 timeout' in answer(response)['error'], response.text
    assert not app.compute.slots['evaluate'].busy
    response = post(client, READ, {'reader': 's10.table', **body})
    assert response.status_code == 200, response.text


def test_the_slot_is_held_until_the_conversion_has_ended_even_when_its_request_is_cancelled():
    """The service's shutdown cancels a request still converting once its graceful wait is over (uvicorn's
    ``timeout_graceful_shutdown``, ``cli/main.py``). The conversion's thread runs on, and the evaluation lane's slot
    is given back only once that thread has ended, so that nothing else of the data directory computes beside it
    (the plugin runtime's fix round, T6: it was given back at the cancellation). The cancelled request is answered
    503, not ended by the cancellation, which the server logged with a traceback (plan 0007, slice 4)."""
    slot, started, proceed, seen = ExecutionSlot(), threading.Event(), threading.Event(), []

    def finish(prepared):
        started.set()
        proceed.wait(30)
        seen.append(('finished', slot.busy))
        return {'files': []}

    async def scenario():
        host = SimpleNamespace(slots={'evaluate': slot})
        task = asyncio.create_task(coordinates._admitted(host, lambda: None, finish))
        assert await asyncio.to_thread(started.wait, 30)
        task.cancel()
        answer = await task
        assert answer.status_code == 503 and coordinates.STOPPING in answer.body.decode('utf-8')
        seen.append(('cancelled', slot.busy))
        proceed.set()
        for _ in range(3000):
            if not slot.busy:
                break
            await asyncio.sleep(0.01)
        seen.append(('after', slot.busy))

    asyncio.run(scenario())
    assert seen == [('cancelled', True), ('finished', True), ('after', False)]



def test_a_request_cancelled_while_its_plugin_is_selected_is_answered_and_holds_nothing():
    """The shutdown's cancellation can come while the selection runs, before the slot is taken: the request is
    answered 503 and the slot stays free (review of plan 0007's slice 4)."""
    slot, started, proceed = ExecutionSlot(), threading.Event(), threading.Event()

    def prepare():
        started.set()
        proceed.wait(30)

    async def scenario():
        host = SimpleNamespace(slots={'evaluate': slot})
        task = asyncio.create_task(coordinates._admitted(host, prepare, lambda prepared: {'files': []}))
        assert await asyncio.to_thread(started.wait, 30)
        task.cancel()
        answer = await task
        proceed.set()
        assert answer.status_code == 503 and coordinates.STOPPING in answer.body.decode('utf-8')
        assert not slot.busy

    asyncio.run(scenario())

@REAL_BANK
def test_names_a_reader_gives_are_refused_without_being_shown(served, points):
    """Review of slice 10, M3: the design's own rules, before registration; the message is bounded and names none."""
    _, client = served
    data = fs.table_text(points, landmarks=fs.ernie_landmarks()).encode('utf-8')
    response = post(client, READ, {'reader': 's10.evil_names', 'region_count': 2,
                                   'files': [{'name': 'h.s10head', 'bytes_base64': encoded(data)}]})
    assert response.status_code == 400
    message = answer(response)['error']
    assert message == '需要16个不重复的电极名称，每个名称最多128个字符且不含控制字符。'
    assert not any(mark in response.text for mark in ('EVIL', '\\u202e', '\u202e', '\\n', '\\u001b', 'xxx'))


@REAL_BANK
def test_a_writer_writes_the_same_bytes_through_the_route_the_command_line_and_the_api(served, installed, tmp_path,
                                                                                    monkeypatch):
    """A writer that formats numbers with f-strings writes one text on every path (review of slice 10, M2): the
    worker's request carries 70.0 and -0.0 as JSON's 70 and 0, the Python interface its own floats."""
    from eeglayoutlab.cli import science
    from eeglayoutlab.jobs import runtime as runtime_module

    monkeypatch.setattr(runtime_module, 'managed_python', lambda root: None)  # --python names the interpreter

    _, client = served
    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
              'name': 'integral', 'electrode_names': [f'E{index}' for index in range(8)],
              'xyz_mm': [[70.0, -0.0, float(index)] for index in range(8)], 'region_indices': [0] * 4 + [1] * 4}
    response = post(client, EXPORT, {'writer': 's10.fstrings', 'design': design})
    assert response.status_code == 200, response.text
    [route] = answer(response)['files']

    path = tmp_path / 'integral.json'
    path.write_text(json.dumps(design), encoding='utf-8')
    assert '-0.0' in path.read_text(encoding='utf-8') and '70.0' in path.read_text(encoding='utf-8')
    out = tmp_path / 'out'
    assert science.run_science(['export', str(path), '--writer', 's10.fstrings', '--python', installed,
                                '--out-dir', str(out)]) == 0
    command_line = (out / 'fstrings.txt').read_bytes()

    [api] = fs.api(installed, [{'function': 'export_coordinates', 'layout': design, 'writer': 's10.fstrings'}])
    assert 'value' in api, api
    [api_file] = api['value']
    assert route['text'].encode('utf-8') == command_line == api_file['text'].encode('utf-8')
    assert route['text'].startswith('E0 70.0 0.0 0.0 0\n')


def test_before_the_lanes_exist_it_is_503(installed, tmp_path):
    _, client = service(tmp_path, installed, slots=False)
    response = post(client, EXPORT, {'writer': 's10.table', 'design': {}})
    assert response.status_code == 503 and answer(response)['code'] == 'service_unavailable'


@REAL_BANK
@pytest.mark.parametrize('path, body, message', [
    (READ, {'files': []}, '请求须为JSON对象'),
    (READ, {'reader': 's10.table', 'files': [], 'extra': 1}, '请求须为JSON对象'),
    (READ, {'reader': 1, 'files': []}, 'reader须为插件名'),
    (READ, {'reader': 's10.table', 'files': []}, 'files须为1–16个文件'),
    (READ, {'reader': 's10.table', 'files': [{'name': 'a', 'bytes_base64': 'eA=='}] * 17}, 'files须为1–16个文件'),
    (READ, {'reader': 's10.table', 'files': [{'name': 'a'}]}, '每个文件须为{name, bytes_base64}'),
    (READ, {'reader': 's10.table', 'files': [{'name': 'a', 'bytes_base64': 'not base64!'}]}, '标准Base64'),
    (READ, {'reader': 's10.table', 'options': [1], 'files': [{'name': 'a', 'bytes_base64': 'eA=='}]},
     'options须为JSON对象'),
    (READ, {'reader': 's10.table', 'region_count': 5, 'files': [{'name': 'a', 'bytes_base64': 'eA=='}]},
     'region_count须为1、2、3、4或6'),
    (READ, {'reader': 's10.table', 'files': [{'name': '../a.s10', 'bytes_base64': 'eA=='}]}, '文件名须为不含目录的文本'),
    (READ, {'reader': 's10.table', 'files': [{'name': 'a.s10', 'bytes_base64': encoded(b'caf\xe9')}]},
     'a.s10不是UTF-8文本'),
    (READ, {'reader': 's10.table', 'files': [{'name': 'a.s10', 'bytes_base64': encoded(b'x' * 65537)}]},
     'a.s10超过64 KB'),
    (EXPORT, {'writer': 's10.table'}, '请求须为JSON对象'),
    (EXPORT, {'writer': 's10.table', 'design': {'schema': 'eeg-electrode-design/1'}}, None),
])
def test_requests_out_of_shape_and_files_refused_are_400(served, monkeypatch, path, body, message):
    app, client = served
    monkeypatch.setattr(formats, 'run', lambda *args, **kwargs: pytest.fail('a worker was started'))
    response = post(client, path, body)
    assert response.status_code == 400, response.text
    error = answer(response)
    assert error['code'] == 'invalid_request'
    if message is not None:
        assert message in error['error']
    no_path(response)
    assert not app.compute.slots['evaluate'].busy


@REAL_BANK
@pytest.mark.parametrize('path, plugin, reason', [
    (READ, 's10.raises', 'plugin_failed'), (READ, 's10.write_only', 'not_a_reader'),
    (READ, 's10.missing', 'missing'), (READ, 's10.not_points', 'invalid_points'),
    (EXPORT, 's10.raises', 'plugin_failed'), (EXPORT, 's10.read_only', 'not_a_writer'),
    (EXPORT, 's10.many', 'invalid_files'),
])
def test_a_plugin_that_cannot_be_used_or_fails_is_400_with_its_reason(served, points, path, plugin, reason):
    app, client = served
    data = fs.table_text(points).encode('utf-8')
    if path == READ:
        body = {'reader': plugin, 'files': [{'name': 'a.s10', 'bytes_base64': encoded(data)}]}
    else:
        design = answer(post(client, READ, {'reader': 's10.table', 'files': [
            {'name': 'a.s10', 'bytes_base64': encoded(data)}]}))['design']
        body = {'writer': plugin, 'design': design}
    response = post(client, path, body)
    assert response.status_code == 400, response.text
    assert f'原因 {reason}' in answer(response)['error']
    no_path(response)
    assert not app.compute.slots['evaluate'].busy


@REAL_BANK
@pytest.mark.parametrize('plugin', ['s10.traverses', 's10.hidden', 's10.absolute', 's10.twice'])
def test_a_writers_bad_names_are_never_answered(served, points, plugin):
    _, client = served
    data = fs.table_text(points).encode('utf-8')
    design = answer(post(client, READ, {'reader': 's10.table', 'files': [
        {'name': 'a.s10', 'bytes_base64': encoded(data)}]}))['design']
    response = post(client, EXPORT, {'writer': plugin, 'design': design})
    assert response.status_code == 400
    text = response.content.decode('utf-8')
    assert 'escape' not in text and 'hidden' not in text and 'absolute' not in text and 'Layout.s10' not in text


def test_bodies_over_their_limits_and_other_media_types_are_refused(installed, tmp_path, monkeypatch):
    _, client = service(tmp_path, installed)
    monkeypatch.setattr(formats, 'run', lambda *args, **kwargs: pytest.fail('a worker was started'))
    padding = b' ' * coordinates.READ_BODY_LIMIT
    response = post(client, READ, b'{"reader": "s10.table", "files": []}' + padding)
    assert response.status_code == 413 and answer(response)['code'] == 'request_too_large'
    response = post(client, EXPORT, b'{"writer": "s10.table", "design": {}}' + b' ' * coordinates.EXPORT_BODY_LIMIT)
    assert response.status_code == 413
    response = client.post(READ, content=b'{}', headers={'content-type': 'text/plain'})
    assert response.status_code == 415
    # The limits leave room for 16 files of 64 KiB in base64.
    assert coordinates.READ_BODY_LIMIT > 16 * len(encoded(b'x' * 65536)) + 4096


def test_access_needs_the_cookie_the_token_and_the_same_origin(installed, tmp_path, monkeypatch):
    app, _ = service(tmp_path, installed)
    monkeypatch.setattr(formats, 'run', lambda *args, **kwargs: pytest.fail('a worker was started'))
    body = b'{"writer": "s10.table", "design": {}}'
    anonymous = loopback_client(app, authenticate=False, csrf=True)
    assert anonymous.post(EXPORT, content=body, headers=HEADERS).status_code == 401
    tokenless = loopback_client(app, csrf=False)
    assert tokenless.post(EXPORT, content=body, headers=HEADERS).status_code == 403
    _, client = service(tmp_path, installed)
    response = client.post(EXPORT, content=body, headers={**HEADERS, 'origin': 'http://evil.example'})
    assert response.status_code == 403
    assert client.get(EXPORT).status_code in (404, 405)


@REAL_BANK
def test_no_plugins_refuses_every_plugin_before_any_worker(installed, tmp_path, points, monkeypatch):
    enable_directly(installed, [fs.DISTRIBUTION])
    _, client = service(tmp_path, installed, no_plugins=True)
    monkeypatch.setattr(formats, 'run', lambda *args, **kwargs: pytest.fail('a worker was started'))
    data = fs.table_text(points).encode('utf-8')
    response = post(client, READ, {'reader': 's10.table', 'files': [{'name': 'a.s10', 'bytes_base64': encoded(data)}]})
    assert response.status_code == 400 and '原因 plugins_off' in answer(response)['error'], response.text


def test_the_openapi_document_holds_both_routes():
    document = openapi_document()
    for half, request, response in (('read', 'CoordinateReadRequest', 'CoordinateReadResponse'),
                                    ('export', 'CoordinateExportRequest', 'CoordinateExportResponse')):
        operation = document['paths'][f'/api/coordinates/{half}']['post']
        assert operation['requestBody']['content']['application/json']['schema'] == {
            '$ref': f'#/components/schemas/{request}'}
        assert operation['responses']['200']['content']['application/json']['schema'] == {
            '$ref': f'#/components/schemas/{response}'}
        assert set(operation['responses']) == {'200', '400', '409', '413', '415'}
    schemas = document['components']['schemas']
    assert 'CoordinateSourceV4' in schemas and 'FormatExtension' in schemas
    assert TOKENS.csrf not in jsjson.stringify(document)


@REAL_BANK
def test_format_routes_run_alongside_search_under_lightweight_memory_budget(served, points):
    from eeglayoutlab.jobs.slot import EVALUATE_PEAK_BYTES, SEARCH_PEAK_BYTES

    app, client = served
    avail = [5 << 30]
    search = ExecutionSlot(memory=lambda: avail[0], peak_bytes=SEARCH_PEAK_BYTES)
    evaluate = ExecutionSlot(memory=lambda: avail[0], peak_bytes=EVALUATE_PEAK_BYTES)
    search.partner, evaluate.partner = evaluate, search
    app.compute.slots = {'search': search, 'evaluate': evaluate}

    rel_search = search.acquire('active-search')
    assert rel_search is not None
    try:
        # 5 GiB available beside a search that still reserves its 1.5 GiB is < 6 GiB + 1.5 GiB for an evaluation
        # that may solve, yet >= 1.5 GiB + 1.5 GiB (3 GiB) for coordinate format conversion.
        assert evaluate.required_memory_bytes() == EVALUATE_PEAK_BYTES + SEARCH_PEAK_BYTES
        assert not evaluate.available() and evaluate.squeezed
        data = fs.table_text(points).encode('utf-8')
        read_res = post(client, READ, {'reader': 's10.table',
                                       'files': [{'name': 'scalp.s10', 'bytes_base64': encoded(data)}]})
        assert read_res.status_code == 200, read_res.text
        design = answer(read_res)['design']

        export_res = post(client, EXPORT, {'writer': 's10.split', 'options': {'unit': 'cm'}, 'design': design})
        assert export_res.status_code == 200, export_res.text

        # Dropping below 3 GiB while search still reserves 1.5 GiB returns 409 (squeezed).
        avail[0] = (3 << 30) - 1
        squeezed_res = post(client, READ, {'reader': 's10.table',
                                           'files': [{'name': 'scalp.s10', 'bytes_base64': encoded(data)}]})
        assert squeezed_res.status_code == 409, squeezed_res.text
    finally:
        rel_search()
