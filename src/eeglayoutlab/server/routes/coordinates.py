"""``POST /api/coordinates/read`` and ``POST /api/coordinates/export``: coordinate-format plugins for the web app's
import page and exports (plan 0006, slice 10; design 0006, sections 4 and 8, P11). The built-in formats stay in the
browser (H5); a plugin format reaches the page through these two routes alone, chosen by name.

- **Access.** As every computing route: the session cookie, the compute token and the same-origin checks of
  ``server.access`` (``contracts/api-formats.md``), which hold for every ``POST`` under ``/api``.
- **Admission.** A conversion holds the evaluation lane's execution slot (``ComputeHost.slots['evaluate']``) while its
  worker runs and the host checks what it gave, so it never overlaps an evaluation, an editor task or signal
  simulation of this installation; a request cancelled meanwhile (the service's shutdown) holds it until that run's
  thread has ended (``_admitted``). The plugin is selected first, without the slot (``jobs.formats.prepare_read``,
  ``prepare_write``), as ``GET /api/extensions`` and an evaluation's submission select one: a selection may probe the
  interpreter, within the probes' own limits, and the worker checks the plugin's enablement and identity again from
  the selection it is given. A slot that cannot be taken is ``409`` ``compute_busy`` at once, before anything is
  selected or run, and again if it was taken meanwhile; nothing is queued (the page may ask again). Its message says
  why (``LANE_REFUSALS``): the slot is held, the lane is paused (cache-only), another process holds the lane's
  installation lock, or a search computes and memory is short for both. The worker has ``jobs.formats.SECONDS``;
  the selection and the host's checks are not counted.
- **Input.** ``read``: ``{reader, options?, files: [{name, bytes_base64}], name?, region_count?}``, each file's bytes in
  standard base64 within ``READ_BODY_LIMIT`` for the whole body (16 files of 64 KiB, as text); the bytes are hashed,
  decoded and read as ``jobs.formats.read_design`` says. ``export``: ``{writer, options?, design}``, a design or a
  search run as the built-in exports take one, within ``EXPORT_BODY_LIMIT``.
- **Output.** ``read``: ``{design}``, an ``eeg-electrode-design/1`` whose ``source_metadata`` is an
  ``electrode-coordinate-source/4``. ``export``: ``{files: [{name, text}]}``, every name checked
  (``layout_files.checked_writer_files``) before the answer is written.
- **Refusals** are ``400`` ``invalid_request`` with a public message (a request out of shape, a file refused, a plugin
  that cannot be used, one that fails or runs out of time), ``413`` over the body's limit, ``415`` for another media
  type, ``503`` before the service has started its lanes.

No stdlib ``json`` import (``test_guards.py``).
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import contextvars
import functools
from typing import TYPE_CHECKING, Any, Literal, Optional

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ... import layout_files
from ...jobs import extensions, formats
from ...jobs.runtime import runtime_config
from ..app import ApiError, error_response, json_response, read_json_body

if TYPE_CHECKING:
    from ..app import ServiceConfig
    from .compute import ComputeHost

# The bodies' limits as received (settled in slice 10): 16 files of 64 KiB in base64 (87,384 bytes each) with room for
# the rest of the request; a design with its source metadata.
READ_BODY_LIMIT = 1536 * 1024
EXPORT_BODY_LIMIT = 1024 * 1024
NOT_STARTED = '服务尚未就绪'
# A request the service's shutdown cancelled while it converted (``personal_heads.STOPPING``).
STOPPING = '计算服务正在重启'
# Why the evaluation lane's slot cannot be taken, as ``ExecutionSlot`` says it (``paused``, ``busy``, ``contended``,
# ``squeezed``): each its own words (409 ``compute_busy``).
LANE_REFUSALS = {
    'busy': '评价通道正在计算（坐标评价、电极编辑、信号模拟或另一次格式转换），请稍后再使用格式插件',
    'paused': '服务以仅缓存模式运行，评价通道已暂停，不运行格式插件',
    'contended': '同一数据目录中的另一个进程正在用评价通道计算，请稍后再使用格式插件',
    'squeezed': '搜索正在计算，且无法确认有足够内存同时转换，请稍后再使用格式插件',
}
_REFUSED = (extensions.SelectionError, formats.FormatError, ValueError)
_READ_MEMBERS = ('reader', 'options', 'files', 'name', 'region_count')
_EXPORT_MEMBERS = ('writer', 'options', 'design')


class _Model(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True)


class CoordinateFileBytes(_Model):
    """An input file: its name and its exact bytes in standard base64."""
    name: str = Field(description='A file name without a directory, at most 200 UTF-16 units.')
    bytes_base64: str


class CoordinateReadRequest(_Model):
    """``POST /api/coordinates/read``."""
    reader: str = Field(description="The coordinate-format plugin's name (its entry point's).")
    options: Optional[dict[str, Any]] = Field(None,
                                              description='Its options as given; made canonical by its declaration.')
    files: list[CoordinateFileBytes] = Field(min_length=1, max_length=layout_files.PLUGIN_FILES)
    name: Optional[str] = Field(None, description="Replaces the design's name.")
    region_count: Optional[Literal[1, 2, 3, 4, 6]] = Field(
        None, description='Balanced regions for points without their own.')


class CoordinateReadResponse(_Model):
    design: dict[str, Any] = Field(description='An eeg-electrode-design/1 with electrode-coordinate-source/4.')


class CoordinateExportRequest(_Model):
    """``POST /api/coordinates/export``."""
    writer: str = Field(description="The coordinate-format plugin's name (its entry point's).")
    options: Optional[dict[str, Any]] = None
    design: dict[str, Any] = Field(description='An eeg-electrode-design/1 or a completed search run.')


class CoordinateTextFile(_Model):
    name: str
    text: str


class CoordinateExportResponse(_Model):
    files: list[CoordinateTextFile] = Field(
        description='Checked plain file names, distinct as a case-insensitive file system compares them.')


def _object(body: Any, members: tuple[str, ...], required: tuple[str, ...]) -> dict:
    if not isinstance(body, dict) or set(body) - set(members) or any(name not in body for name in required):
        raise ApiError(400, f'请求须为JSON对象，成员为{"、".join(members)}（{"、".join(required)}必需）')
    if not isinstance(body[required[0]], str):
        raise ApiError(400, f'{required[0]}须为插件名')
    if body.get('options') is not None and not isinstance(body['options'], dict):
        raise ApiError(400, 'options须为JSON对象')
    return body


def read_request(body: Any) -> tuple[str, dict, list[tuple[str, bytes]], Optional[str], Optional[int]]:
    """``(reader, options, files as (name, bytes), name, region_count)`` of a read request, or ``ApiError`` (400)."""
    body = _object(body, _READ_MEMBERS, ('reader', 'files'))
    files = body['files']
    if not isinstance(files, list) or not 0 < len(files) <= layout_files.PLUGIN_FILES:
        raise ApiError(400, f'files须为1–{layout_files.PLUGIN_FILES}个文件')
    given = []
    for item in files:
        if not isinstance(item, dict) or set(item) != {'name', 'bytes_base64'} or not isinstance(item['name'], str) \
                or not isinstance(item['bytes_base64'], str):
            raise ApiError(400, '每个文件须为{name, bytes_base64}')
        try:
            data = base64.b64decode(item['bytes_base64'].encode('ascii'), validate=True)
        except (UnicodeEncodeError, binascii.Error, ValueError):
            raise ApiError(400, 'bytes_base64须为标准Base64') from None
        given.append((item['name'], data))
    name = body.get('name')
    if name is not None and not isinstance(name, str):
        raise ApiError(400, 'name须为文本')
    region_count = body.get('region_count')
    if region_count is not None:
        if isinstance(region_count, bool) or region_count not in (1, 2, 3, 4, 6):
            raise ApiError(400, 'region_count须为1、2、3、4或6')
        region_count = int(region_count)
    return body['reader'], body.get('options') or {}, given, name or None, region_count


def export_request(body: Any) -> tuple[str, dict, Any]:
    """``(writer, options, design)`` of an export request, or ``ApiError`` (400)."""
    body = _object(body, _EXPORT_MEMBERS, ('writer', 'design'))
    return body['writer'], body.get('options') or {}, body['design']


def _python(config: 'ServiceConfig', compute: 'ComputeHost') -> str:
    runtime = config.runtime
    if runtime is None and callable(getattr(compute, 'runtime', None)):
        runtime = compute.runtime()
    if runtime is None:
        runtime = runtime_config(config.root)
    return runtime.native_python


def _refusal(slot: Any, order: tuple[str, ...]) -> str:
    """Why ``slot`` was refused, by the flags its last ``available`` or ``acquire`` left: ``order`` is the order in
    which that call checks them, so that a flag it did not reach this time is not read."""
    for reason in order:
        if getattr(slot, reason):
            return LANE_REFUSALS[reason]
    return LANE_REFUSALS['busy']


async def _admitted(compute: 'ComputeHost', prepare: Any, finish: Any) -> Response:
    """``prepare()`` (the selection) in a thread, then ``finish(prepared)`` (the run) in a thread while this request
    holds the evaluation lane's slot (the module's "Admission"); their refusals as answers.

    The slot is given back, on the event loop, once the run's thread has ended, whatever ended the request: a request
    cancelled while it waits (the service's shutdown cancels what still runs after its graceful wait) leaves the
    thread running, shielded, so the slot stays held until the thread is done (the loop's shutdown waits for its
    threads), and no other conversion or evaluation of the data directory overlaps it. Such a request is answered 503
    (``STOPPING``) rather than ended by its cancellation, which the server would log as an error of the application
    with its traceback (plan 0007, slice 4; 0006's "T6 at shutdown")."""
    slots = getattr(compute, 'slots', None)
    if not slots or 'evaluate' not in slots:
        return error_response(503, NOT_STARTED)
    slot = slots['evaluate']
    with slot.probe('coordinate-format'):
        if not slot.available():
            return error_response(409, _refusal(slot, ('paused', 'busy', 'contended', 'squeezed')))
    try:
        prepared = await asyncio.to_thread(prepare)
    except _REFUSED as error:
        return error_response(400, str(error))
    except asyncio.CancelledError:
        return error_response(503, STOPPING)  # the selection's thread ends on its own; nothing was acquired
    with slot.probe('coordinate-format'):
        release = slot.acquire(('coordinate-format', object()))
    if release is None:
        return error_response(409, _refusal(slot, ('paused', 'busy', 'squeezed', 'contended')))
    run: Optional[asyncio.Future] = None
    try:
        # A future, not a task: the loop's shutdown cancels its tasks, never the thread's own future.
        run = asyncio.get_running_loop().run_in_executor(
            None, functools.partial(contextvars.copy_context().run, finish, prepared))
        return json_response(200, await asyncio.shield(run))
    except _REFUSED as error:
        return error_response(400, str(error))
    except asyncio.CancelledError:
        return error_response(503, STOPPING)
    finally:
        if run is None or run.done():
            release()  # nothing started (the executor refused it), or it ended
        else:
            run.add_done_callback(lambda _: release())


def add_routes(app: FastAPI, config: 'ServiceConfig', compute: 'ComputeHost') -> None:
    async def read(request: Request) -> Response:
        try:
            reader, options, files, name, region_count = read_request(await read_json_body(request, READ_BODY_LIMIT))
        except ApiError as error:
            return error_response(error.status, error.message)

        def prepare() -> Any:
            return formats.prepare_read(config.root, _python(config, compute), reader, options, files,
                                        no_plugins=bool(config.no_plugins))

        def finish(prepared: Any) -> dict:
            return {'design': formats.finish_read(config.root, prepared, design_name=name,
                                                  region_count=region_count)}
        return await _admitted(compute, prepare, finish)

    async def export(request: Request) -> Response:
        try:
            writer, options, design = export_request(await read_json_body(request, EXPORT_BODY_LIMIT))
        except ApiError as error:
            return error_response(error.status, error.message)

        def prepare() -> Any:
            return formats.prepare_write(config.root, _python(config, compute), writer, options, design,
                                         no_plugins=bool(config.no_plugins))

        def finish(prepared: Any) -> dict:
            return {'files': formats.finish_write(config.root, prepared)}
        return await _admitted(compute, prepare, finish)

    app.add_api_route('/api/coordinates/read', read, methods=['POST'], response_model=CoordinateReadResponse,
                      name='coordinates_read')
    app.add_api_route('/api/coordinates/export', export, methods=['POST'], response_model=CoordinateExportResponse,
                      name='coordinates_export')
