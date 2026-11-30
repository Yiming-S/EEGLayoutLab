"""The radius-sweep routes (plan 0005 slice 11; Python only, the Node host has none).

Every request whose path (as received, without its query) is ``/api/radius-sweeps`` or starts with
``/api/radius-sweeps/`` is served here, whatever its method, after the study and project paths. ``server.access`` has
checked it first (the guard, the session and, for a write, the token, with the default refusal). Then
``radius_sweeps.SweepService.handle`` answers:

- ``GET /api/radius-sweeps``: 200 ``{schema: 'eeglayoutlab-radius-sweeps/1', sweeps}``, newest first, each
  ``{id, title, status, created_at, updated_at, finished_at, counts, last_error}`` or ``{id, status: 'unreadable'}``;
- ``POST /api/radius-sweeps/preview``: 200 ``{preview: {input, counts, runs}}``, nothing written;
- ``POST /api/radius-sweeps``: 201 ``{sweep}``, a new running sweep (409 ``ACTIVE`` while another runs, 409 ``LIMIT``
  at 100 sweeps, 400 when no combination can be computed, 503 in cache-only mode);
- ``GET /api/radius-sweeps/<id>``: 200 ``{sweep}`` (404 unknown or malformed id, 409 a damaged record);
- ``POST /api/radius-sweeps/<id>/cancel`` and ``/resume`` with a body that is exactly ``{}``: 200 ``{sweep}``;
- ``DELETE /api/radius-sweeps/<id>``: 200 ``{deleted: id}`` (409 while it runs).

``{sweep}`` is the record with ``counts`` (per run status, and ``total``) and ``current`` (the submitted run's
receipt while it is queued, running or cancelling: ``{index, receipt_id, status, stage, progress, message}``, else
``null``). A query is 400 and another method 405 (``UNSUPPORTED``); a body must be JSON (415), at most 65,536 bytes
(413) and parse (400). Errors are ``{error, code}`` with the API headers. Until the application's lifespan has started
the sweep service (``ComputeHost.sweeps``), every such path is 404 ``MISSING``. The module imports no job module.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Request, Response

from ..app import HEADERS, error_response, raw_path

if TYPE_CHECKING:
    from .compute import ComputeHost

__all__ = ['PREFIX', 'MISSING', 'SweepRoutes', 'sweep_path']

PREFIX = '/api/radius-sweeps'
MISSING = '扫描不存在'


def sweep_path(path: str) -> bool:
    """Whether the sweep routes claim ``path`` (the request target's path as received)."""
    return path == PREFIX or path.startswith(PREFIX + '/')


class SweepRoutes:
    """The ASGI handler of the sweep paths over ``compute``'s sweep service."""

    def __init__(self, compute: 'ComputeHost'):
        self.compute = compute

    @staticmethod
    def claims(path: str) -> bool:
        return sweep_path(path)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        service = self.compute.sweeps
        if service is None:
            await error_response(404, MISSING)(scope, receive, send)
            return
        request = Request(scope, receive)
        status, data = await service.handle(
            scope['method'], raw_path(scope), query=bool(scope.get('query_string')),
            content_type=request.headers.get('content-type'), body=request.stream())
        response = Response(data, status_code=status, media_type='application/json; charset=utf-8', headers=HEADERS)
        await response(scope, receive, send)
