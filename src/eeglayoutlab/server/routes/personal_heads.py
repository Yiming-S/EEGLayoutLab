"""The personal-head routes (plan 0005 slice 14; Python only, the Node host has none).

Every request whose path (as received, without its query) is ``/api/personal-heads`` or starts with
``/api/personal-heads/`` is served here, whatever its method, after the radius sweeps. ``server.access`` has checked
it first (the guard, the session and, for a write, the token, with the default refusal). Then
``personal_heads.PersonalHeadService.handle`` answers:

- ``GET /api/personal-heads``: 200 ``{schema: 'eeglayoutlab-personal-heads/1', requirements, active, heads}``, newest
  first, an unreadable head as ``{id, status: 'unreadable'}``;
- ``POST /api/personal-heads`` with ``{label}``: 201 ``{head}``, a draft (400 for a name that is not 1 to 80
  characters, 409 at 20 heads);
- ``GET /api/personal-heads/<id>``: 200 ``{head, log_tail}`` (404 unknown or malformed id, 409 a damaged record);
  ``PATCH`` with ``{label}``: 200 ``{head}``; ``DELETE``: 200 ``{deleted: id}`` (409 while it builds);
- ``PUT /api/personal-heads/<id>/scans/t1|t2`` with an ``application/octet-stream`` body and ``Content-Length`` (at
  most 1 GiB; ``X-EEG-File-Name`` optional): 200 ``{head}``; ``DELETE .../scans/t2``: 200 ``{head}``;
- ``POST /api/personal-heads/<id>/build|cancel|resume`` with a body that is exactly ``{}``: 200 ``{head}`` (409 for
  another build, a requirement or the state; 503 in cache-only mode).

A query is 400 and another method 405; a JSON body must be JSON (415), at most 4,096 bytes (413) and parse (400).
Errors are ``{error, code}`` with the API headers. Until the application's lifespan has started the service
(``ComputeHost.personal_heads``), every such path is 404 ``个人头模不存在``. The module imports no job module.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Request, Response

from ..app import HEADERS, error_response, raw_path

if TYPE_CHECKING:
    from .compute import ComputeHost

__all__ = ['PREFIX', 'MISSING', 'PersonalHeadRoutes', 'personal_head_path']

PREFIX = '/api/personal-heads'
MISSING = '个人头模不存在'


def personal_head_path(path: str) -> bool:
    """Whether the personal-head routes claim ``path`` (the request target's path as received)."""
    return path == PREFIX or path.startswith(PREFIX + '/')


class PersonalHeadRoutes:
    """The ASGI handler of the personal-head paths over ``compute``'s personal-head service."""

    def __init__(self, compute: 'ComputeHost'):
        self.compute = compute

    @staticmethod
    def claims(path: str) -> bool:
        return personal_head_path(path)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        service = self.compute.personal_heads
        if service is None:
            await error_response(404, MISSING)(scope, receive, send)
            return
        request = Request(scope, receive)
        headers = {name: request.headers[name] for name in ('content-length', 'x-eeg-file-name')
                   if name in request.headers}
        status, data = await service.handle(
            scope['method'], raw_path(scope), query=bool(scope.get('query_string')),
            content_type=request.headers.get('content-type'), body=request.stream(), headers=headers)
        response = Response(data, status_code=status, media_type='application/json; charset=utf-8', headers=HEADERS)
        await response(scope, receive, send)
