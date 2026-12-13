"""A radius search on another head (plan 0005 slice 15): its identity and its refusal messages, for the radius jobs
(``jobs.radius``), the library and the command line. JSON only: the search itself is
``eeglayoutlab.workflows.head_search`` (``eeglayoutlab.workers.run_head_radius_compute``), run by the native interpreter.

A request with ``head_id`` (``schemas.radius_search``) searches the Ernie bank's candidates mapped onto that head and
scores them there; its record keeps Ernie coordinates. Its identity is the radius identity of the request's code plus
what only such a search reads (phase 4, slice 14)::

    {schema: 'local-radius-queue/2' (jobs.radius.RADIUS_IDENTITY_VERSION),
     code: {module name: sha256} over the import closure of the head worker (the joint worker's for a joint search),
     data: {package name: content_sha256}: the base package and the head's (each head's for a joint search),
     threads: 2,
     head: {schema: 'head-radius-search/1'} (a joint search's: shared_heads: {schema: 'shared-radius-search/1'}),
     runtime?: runtime identity of the native interpreter}

The closure holds the radius worker's and what only such a search imports (``personal_head`` among it, whose
import is inside a function: the closure follows it for every head search, personal or not). ``head`` and
``shared_heads`` keep only their ``schema``, which marks the kind: their ``digests``, which held the rows that are not
package data, left with ``inputs`` in slice 14, since the service's rules have none (under the Node host's rules,
``DataRules.digests_member``, they keep the rows).

The head's files are those ``jobs.identity.head_rows`` names (the design identity's): an R head's under
``results/v2/heads/<id>/``, a personal head's as ``workspace:heads/<id>/...``, read from the head's package, so no
absolute path enters the identity. A request without ``head_id`` never comes here: its identity is the radius
search's.

The worker refuses three cases before it searches, with an error line whose ``code`` is in ``REFUSAL_CODES`` and
whose other members are numbers and a site code; ``refusal_message`` turns a validated line into the message the job
shows. The worker's own text is never shown.
"""
from __future__ import annotations

import math
from typing import Any, Optional

from ..schemas import jsjson
from ..schemas.radius_search import HEAD_DATA_PRIOR, MASK_CODES, MODES
from . import launch
from . import identity as identity_rules
from .identity import (IdentityError, Rows, _js_string, _member, _same, code_digests, fixed_radius_inputs, head_rows,
                       head_table_row, interpreter_rows, js_truthy, radius_data)

__all__ = ['SCHEMA', 'SHARE_FLOOR', 'HEAD_DATA_PRIOR', 'SITES', 'REFUSAL_CODES', 'NOT_PRECOMPUTED',
           'TABLE_MISMATCH', 'head_search_identity', 'shared_search_identity', 'refusal_message', 'is_head_search',
           'is_shared_search', 'uses_head_models']

SCHEMA = 'head-radius-search/1'
SHARED_SCHEMA = 'shared-radius-search/1'
SHARED_WORKER_SCRIPT = launch.worker('run_shared_radius_compute')
# The workers of a search on another head and of a joint search (``eeglayoutlab.workers``).
HEAD_WORKER = 'run_head_radius_compute'
SHARED_WORKER = 'run_shared_radius_compute'
# The quota's share floor (eeglayoutlab.workflows.head_search.SHARE_FLOOR), for the message.
SHARE_FLOOR = 0.8
# The 11 sites of a request: the nine preset masks and the two free modes.
SITES = (*MASK_CODES, *(mode for mode in MODES if mode != 'preset'))
REFUSAL_CODES = ('head_region_capacity', 'head_region_share', 'head_reference_screen')
NOT_PRECOMPUTED = '该头模或其头皮节点表尚未预计算'
TABLE_MISMATCH = '头模头皮节点表身份不匹配'


def is_head_search(request: Any) -> bool:
    """Whether a radius request searches on another head (it has a ``head_id``)."""
    return isinstance(request, dict) and js_truthy(request.get('head_id'))


def is_shared_search(request: Any) -> bool:
    return isinstance(request, dict) and bool(request.get('design_head_ids'))


def uses_head_models(request: Any) -> bool:
    return is_head_search(request) or is_shared_search(request)


def _with_worker(root: str, code: dict, worker: str, inputs: Any) -> dict[str, str]:
    """``code`` (the radius code identity the caller has) with the import closure of ``worker``, which holds the
    radius worker's, sorted by module name. The worker's files are hashed as the head's rows are (``inputs``: inside
    the root, and read again only when a file's stamp moved, so a listing does not read them for every record)."""
    return dict(sorted({**code, **code_digests(root, worker, inputs=inputs)}.items()))


def _head_digests(root: str, inputs: Any, head_id: Any, rows: list, prefix: str, personal: Any,
                  more: Any) -> tuple[dict[str, str], Optional[dict[str, str]], dict]:
    """``(digests, data, found)`` of a head's rows (``identity.head_rows``) and the rows ``more`` that are not
    package data, by the data rule in force (``identity.DATA_RULES.digests``): under the service's own the head is
    the package ``head-<id>`` of ``data``, a personal head read from its folder, and ``digests`` holds ``more``
    alone. A head whose files are not all there is refused with the messages of before: ``NOT_READY`` for a
    personal head, ``NOT_PRECOMPUTED`` for a head of the root."""
    from ..data import catalog
    from .data_packages import DataPackageError
    from .personal_heads import NOT_READY

    table = Rows()
    table.package(catalog.head_name(_js_string(head_id)), *rows, prefix=prefix,
                  directory=personal.directory(head_id) if prefix else None)
    table.plain(*more)
    try:
        return identity_rules.DATA_RULES.digests(root, inputs, table)
    except FileNotFoundError:
        raise IdentityError(NOT_READY if prefix else NOT_PRECOMPUTED) from None
    except DataPackageError as error:
        if error.missing:
            raise IdentityError(NOT_READY if prefix else NOT_PRECOMPUTED) from None
        raise


def head_search_identity(root: str, request: Any, code: dict, inputs: Any, native_python: Optional[str],
                         personal: Any = None, runtime: Any = None, *,
                         fixed: Optional[dict[str, str]] = None) -> dict:
    """The identity of a head search (module docstring). ``code`` is the radius code identity
    (``jobs.radius.code_identity``), ``inputs`` an ``InputIntegrity`` of ``root`` (with the workspace for a personal
    head), ``personal`` the workspace's ``PersonalHeadDirectory`` and ``runtime`` the native interpreter's runtime
    identity. Raises ``IdentityError``: the messages of ``head_rows``, ``NOT_PRECOMPUTED`` without a native
    interpreter or for an R head whose package or table is missing (``NOT_READY`` for a personal head),
    ``TABLE_MISMATCH`` when the table's manifest is not the one ``table.json`` names, and ``HEAD_DATA_PRIOR``."""
    if not js_truthy(native_python):
        raise IdentityError(NOT_PRECOMPUTED)
    if js_truthy(_member(request, 'data_prior')):
        raise IdentityError(HEAD_DATA_PRIOR)
    head_id = _member(request, 'head_id')
    rows, head_table, prefix = head_rows(root, head_id, personal)
    digests, data, found = _head_digests(root, inputs, head_id, rows, prefix, personal,
                                         identity_rules.RUNTIME_RULES.rows(root, native_python))
    if not _same(found[head_table_row(head_table, prefix)], _member(head_table, 'manifest_sha256')):
        raise IdentityError(TABLE_MISMATCH)
    if fixed is None:
        fixed = fixed_radius_inputs(root)
    return _identity(root, code, HEAD_WORKER, inputs, radius_data(fixed, data), 'head', SCHEMA, digests, runtime)


def _identity(root: str, code: dict, worker: str, inputs: Any, data: Optional[dict[str, str]], kind: str,
              schema: str, digests: dict[str, str], runtime: Any) -> dict:
    """The identity of a head or joint search (the module docstring): the radius identity's members with the code of
    ``worker``, then ``kind`` (``head`` or ``shared_heads``) with its ``schema`` and, under a rule that keeps the rows
    that are not package data (the Node host's: ``DataRules.digests_member``), those rows as ``digests``."""
    from . import radius  # here: jobs.radius imports this module

    rows = {'digests': digests} if identity_rules.DATA_RULES.digests_member else {}
    identity: dict[str, Any] = {'schema': radius.RADIUS_IDENTITY_VERSION,
                                'code': _with_worker(root, code, worker, inputs),
                                **({'data': data} if data is not None else {}), 'threads': radius.RADIUS_THREADS,
                                kind: {'schema': schema, **rows}}
    if js_truthy(runtime):
        identity['runtime'] = runtime
    return identity


def shared_search_identity(root: str, request: dict, code: dict, inputs: Any, native_python: str,
                           personal: Any = None, runtime: Any = None, *,
                           fixed: Optional[dict[str, str]] = None) -> dict:
    """Identify all the forward models and mappings used by a joint search, in canonical cohort order."""
    from .personal_heads import NOT_READY

    digests = inputs.digest_all(identity_rules.RUNTIME_RULES.rows(root, native_python))
    heads: list[Optional[dict[str, str]]] = []
    for head_id in request['design_head_ids']:
        rows, table, prefix = head_rows(root, head_id, personal)
        head_digests, data, found = _head_digests(root, inputs, head_id, rows, prefix, personal, ())
        if not _same(found[head_table_row(table, prefix)], _member(table, 'manifest_sha256')):
            raise IdentityError(TABLE_MISMATCH)
        digests.update(head_digests)
        heads.append(data)
    if fixed is None:
        fixed = fixed_radius_inputs(root)
    return _identity(root, code, SHARED_WORKER, inputs, radius_data(fixed, *heads), 'shared_heads', SHARED_SCHEMA,
                     digests, runtime)


def _count(value: Any) -> Optional[int]:
    if jsjson.is_integer(value) and not isinstance(value, bool) and value >= 0:
        return int(value)
    return None


def _share_text(share: float) -> str:
    """A share in percent with one decimal, rounded down (0.7999 is 79.9, never 80.0)."""
    tenths = math.floor(share * 1000 + 1e-9)
    return f'{tenths // 10}.{tenths % 10}'


def refusal_message(head_id: Any, event: Any) -> Optional[str]:
    """The message of a worker's refusal line ``event`` on head ``head_id``, or ``None`` when it is not a valid one:
    ``code`` in ``REFUSAL_CODES``; for a region refusal ``site`` one of ``SITES``, ``kept``, ``needed`` and
    ``candidates`` integers of at least 0 and ``share`` a finite number in [0, 1]."""
    if not isinstance(event, dict) or not isinstance(head_id, str) or not head_id:
        return None
    code = event.get('code')
    if code == 'head_reference_screen':
        return f'头模 {head_id} 上映射后的标准64参照未通过映射筛选；该头模不用于搜索'
    if code not in ('head_region_capacity', 'head_region_share'):
        return None
    site = event.get('site')
    kept, needed, candidates = (_count(event.get(name)) for name in ('kept', 'needed', 'candidates'))
    share = event.get('share')
    if (site not in SITES or kept is None or needed is None or candidates is None
            or not jsjson.is_number(share) or isinstance(share, bool) or not math.isfinite(share)
            or not 0 <= share <= 1):
        return None
    if code == 'head_region_capacity':
        return f'头模 {head_id} 上 {site} 区只剩 {kept} 个候选电极位置，少于该区需要的 {needed} 个电极；此配置不在该头模上搜索'
    return f'头模 {head_id} 上 {site} 区只保留了 {_share_text(float(share))}% 的候选电极位置（下限80%）；此配置不在该头模上搜索'
