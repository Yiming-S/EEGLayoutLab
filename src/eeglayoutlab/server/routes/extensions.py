"""``GET /api/extensions``: the built-ins and the plugins the application lists (``eeglayoutlab-extensions/1``; plan
0006, slice 5; design 0006, section 3).

``jobs.extensions.route_document`` builds it: the version of the plugins' interface, whether plugins are on
(``serve --no-plugins`` turns them off, and then no interpreter is probed), the built-in noise presets, scores and
formats (a format by its labels, suffixes and directions), and, for each environment that computes (its roles,
``evaluation`` and ``search``), every entry point of the three groups with its status: a ready plugin with its
distribution, version and checked declaration, any other with its reason code. No byte names a path: the
interpreters are named by their roles, messages and witnesses stay in the catalog of the data directory, and every
string of an entry that could name a path is withheld (``extensions.shown``).

The probes run in a thread, so the service answers other requests meanwhile. ``ExtensionsResponse`` is the
response's model, which ``contracts/generated/openapi.json`` describes (``server/openapi.py``) and
``contracts/api-formats.md`` too. No stdlib ``json`` import (``test_guards.py``).
"""
from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Literal, Optional

from fastapi import FastAPI, Response
from pydantic import BaseModel, ConfigDict, Field

from ...jobs import extensions
from ...jobs.runtime import runtime_config
from ..app import error_response, json_response

if TYPE_CHECKING:
    from ..app import ServiceConfig
    from .compute import ComputeHost


_Group = Literal[extensions.GROUPS]


class _Model(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True)


class BuiltinExtension(_Model):
    """A built-in noise preset, the scores or a format, in the vocabulary of a plugin's declaration."""
    group: _Group
    name: str
    builtin: Literal[True]
    declaration: dict[str, Any] = Field(description="A format's has only label, suffixes, read and write.")
    value: Optional[Any] = Field(None, description="A noise preset's: the request's noise_model (null for iid).")


class PluginExtension(_Model):
    """An entry point of a plugin in one environment, with its status."""
    group: _Group
    name: str = Field(description=f"The entry point's name, or {extensions.WITHHELD!r} when it could name a path "
                                  '(so are distribution, version, detail and at).')
    builtin: Literal[False]
    distribution: str
    version: Optional[str]
    status: Literal[extensions.STATUSES]
    declaration: Optional[dict[str, Any]] = Field(None, description='When ready: the checked declaration.')
    reason: Optional[Literal[extensions.REASONS]] = Field(None, description='When not ready.')
    detail: Optional[str] = Field(None, description='For resolution and declaration: the code.')
    at: Optional[str] = Field(None, description='For declaration: where.')


class ExtensionsEnvironment(_Model):
    """An interpreter that computes, named by its roles."""
    roles: list[Literal[extensions.ROLES]]
    error: Optional[Literal[extensions.ENVIRONMENT_ERRORS]] = Field(
        None, description='When it cannot be listed (changed_during_probe: it changed while it was listed, twice).')
    plugins: list[PluginExtension]


class ExtensionsResponse(_Model):
    """``GET /api/extensions`` (``eeglayoutlab-extensions/1``)."""
    schema_: Literal[extensions.ROUTE_SCHEMA] = Field(alias='schema')
    api_version: str = Field(description="The plugins' interface (eeglayoutlab.plugins.API_VERSION).")
    plugins: bool = Field(description='False under serve --no-plugins, when environments is [].')
    builtins: list[BuiltinExtension]
    environments: list[ExtensionsEnvironment]


def build_extensions(config: 'ServiceConfig', compute: Optional['ComputeHost'] = None) -> dict[str, Any]:
    runtime = config.runtime
    if runtime is None and compute is not None and callable(getattr(compute, 'runtime', None)):
        runtime = compute.runtime()
    if runtime is None:
        runtime = runtime_config(config.root)
    return extensions.route_document(config.root, runtime, no_plugins=bool(config.no_plugins))


def add_routes(app: FastAPI, config: 'ServiceConfig', compute: Optional['ComputeHost'] = None) -> None:
    async def endpoint() -> Response:
        try:
            return json_response(200, await asyncio.to_thread(build_extensions, config, compute))
        except asyncio.CancelledError:
            # The service's shutdown cancelled the probe's wait: an answer, not a traceback in the log (plan 0007,
            # slice 4). The probe's thread ends on its own.
            return error_response(503, '计算服务正在重启')

    app.add_api_route('/api/extensions', endpoint, methods=['GET'], response_model=ExtensionsResponse,
                      name='extensions')
