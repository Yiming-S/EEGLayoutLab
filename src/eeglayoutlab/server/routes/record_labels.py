"""Record labels (plan 0005, slice 2): the scenario preset and the name of saved records, in the workspace
(``jobs.record_labels``). They are this service's own routes; the frozen Node host has none.

- ``GET /api/record-labels``: 200 ``{schema: 'eeglayoutlab-record-labels/1', labels}``, ``labels`` the label of each
  labelled record by its id (``{record_id, preset_id?, name?, updated_at}``);
- ``PATCH /api/record-labels/<64 hex>`` with ``{preset_id?, name?}`` (at least one; ``null`` clears it): 200
  ``{label}``, the merged label, or ``{label: null}`` once it has neither member and is removed.

The library listing stays Node's text: the interface reads the labels here and joins them by record id. A refusal
keeps its status and message (400 for an invalid id or patch, 409 storage that needs inspection, 413 a body over
``BODY_LIMIT``, 503 a failed write, 507 the label limit); any other failure is 500.
"""
from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, Optional

from fastapi import FastAPI, Request, Response

from ..app import ApiError, error_response, json_response, read_json_body

if TYPE_CHECKING:
    from ...jobs.record_labels import RecordLabels
    from ..app import ServiceConfig

LOG = logging.getLogger('eeglayoutlab.server')

LIST_SCHEMA = 'eeglayoutlab-record-labels/1'
BODY_LIMIT = 4096
UNREADABLE = 'Record labels could not be read.'
KEY = re.compile('[a-f0-9]{64}')


def add_routes(app: FastAPI, config: 'ServiceConfig') -> None:
    store: list[Optional['RecordLabels']] = [None]

    def labels() -> 'RecordLabels':
        from ...jobs.record_labels import RecordLabels

        if store[0] is None:
            store[0] = RecordLabels(config.user.workspace)
        return store[0]

    def refusal(error: Exception) -> Response:
        if getattr(error, 'annotation_safe', False):
            return error_response(error.status, error.message)  # type: ignore[attr-defined]
        LOG.exception('record label request failed')
        return error_response(500, UNREADABLE)

    def listing(request: Request) -> Response:
        try:
            return json_response(200, {'schema': LIST_SCHEMA, 'labels': labels().list()})
        except Exception as error:  # noqa: BLE001
            return refusal(error)

    async def update(request: Request) -> Response:
        import asyncio

        id = request.path_params['id']
        if not KEY.fullmatch(id):
            return error_response(404, 'Not Found')
        try:
            patch: Any = await read_json_body(request, BODY_LIMIT)
        except ApiError as error:
            return error_response(error.status, error.message)
        try:
            label = await asyncio.to_thread(labels().update, id, patch)
        except Exception as error:  # noqa: BLE001
            return refusal(error)
        return json_response(200, {'label': label})

    # Plain function for the listing: FastAPI runs it in a worker thread, since it reads files.
    app.add_api_route('/api/record-labels', listing, methods=['GET'], include_in_schema=False, name='record_labels')
    app.add_api_route('/api/record-labels/{id}', update, methods=['PATCH'], include_in_schema=False,
                      name='record_label')
