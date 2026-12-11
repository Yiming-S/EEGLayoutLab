"""The radius search's identity and stored results: Node's ``local-compute-server.mjs``, statement by statement.

- ``validate_worker_result`` is ``validateWorkerResult`` (line 65): a result is accepted only for the request it
  was computed for, with 64 distinct points at least 4 mm apart, balanced regions, the geometry of the request and
  a consistent minimum of the three retention scores. Since plan 0005 slice 9 the points are at least the request's
  ``min_spacing_mm`` apart (4 mm when it is left out, Node's check).
- ``code_identity`` is ``codeIdentity`` (99-109) with batch 3's file list: the raw bytes of the radius worker, its
  configuration, the bank and surface-mask pointers and the worker's import closure (``RADIUS_WORKER_CODE``, where
  Node hashes every top-level ``src/compact_eeg/*.py``), read at ``nodepath.join(root, path)`` without a containment
  check, links followed (plan B8: unlike the design inputs).
- ``RadiusCache`` is the read side of ``LocalComputeQueue``: ``identity_for`` (148-155, the key format of every
  radius record), ``read_cache`` (157-170) and the input check of a cache hit (``InputIntegrity.verify``); since plan
  0005 slice 9 also ``capacity``, the root's capacity table (``jobs.radius_capacity.CapacityTable``), whose check
  the queue applies to a submission at a spacing other than 4 mm.
- ``RadiusJobs`` adds the run path (111-303): ``health``, ``view``, ``lookup``, ``submit``, ``run``, ``finish``,
  ``cancel`` and ``dispose``, with Node's messages, statuses and record bytes (see its docstring); since plan 0005
  slice 11 also the warm worker of a sweep (``serve_keys``, ``serve_info``, ``release_serve``), which since batch 2
  computes every Ernie search (``serve_searches``, ``retire_serve``).

The request format itself is ``eeglayoutlab.schemas.radius_search.normalize_request`` (``normalizeRequest``).
``lookup`` and ``submit`` key and compute ``submitted_request``, its masks in catalog order (plan 0005, decision
K6), where Node keeps the order given; stored records are read with ``normalize_request``, in their own order.
The runtime member comes from ``runtime_identity`` of the compute interpreter (``RuntimeConfig.python``, Node's
``computePython``), never from the native one; since batch 3 on macOS too (Node leaves it out there).

The run's time limit (batch 3, Python only). A submission may carry ``time_limit_seconds`` beside the request (the
queue's prepared ``run``, or the raw submission: ``split_submission``), 30 to 900 s, default 135: never in the request,
its key, ``request.json`` or ``cache.json``'s request. The job keeps it (``RadiusJob.time_limit``); the worker's input is
the request with the member added last when it is not the default (``worker_input``), and the job's timeout is the
service's plus the excess over 135 s (``job_timeout``: 180 s by default, L + 45 s above 135), for a worker of its own
and for the warm worker's handoff alike. A result whose search the limit cut (``deadline_flagged``:
``diagnostics.search_stop.deadline_reached``) depends on the machine: the job ends ``completed`` or ``no_layout`` with
``DEADLINE_MESSAGE``, its ``job.json`` and view keep the result, but it is never published to ``cache.json``; a lookup
does not answer with it, and ``read_cache`` treats a flagged ``cache.json`` (one the frozen Node host wrote, say) as a
miss, which ``publish_cache`` replaces. ``health()``'s ``timeout_seconds`` stays the service's 180.

Searches on another head (plan 0005 slice 15, Python only). A request with ``head_id`` has the identity of
``jobs.head_search.head_search_identity``: the code identity plus the head-search code, and the head's package and
table rows and the native interpreter's rows (``head``), with the native interpreter's runtime; ``identity_for``
raises ``IdentityError`` without a native interpreter. ``lookup`` and ``submit`` compute it in a worker thread. Such
a job runs ``native_python -u -m eeglayoutlab.workers.run_head_radius_compute`` (with ``--head-root <W/heads/id>`` for a personal
head, resolved again at the spawn), never the warm worker; a refusal line of the worker (``REFUSAL_CODES``) fails the
job with ``refusal_message``, built here from its validated numbers, and for a personal head every text the job
stores or shows names the workspace ``workspace:`` (``personal_heads.private_text``). Requests without ``head_id``
take exactly the path they took before.

The previous search versions' successes. The exact-construction fallback (9), its final deadline check (10) and the
field objective (11) change the search module, so every radius key changes. The first two do not alter a layout the
search already built; the third leaves the previous objectives' search path in place. A lookup therefore
reads ``stored_identity_for``'s record: the current key's when that record is a valid result, else the record of the
newest previous version (``PREVIOUS_SEARCH['versions']``, newest first: the same canonical request and service identity
as that version had it, with its search-module digest, the earlier digests of the files changed since and without
the modules that were part of the search module then) that is a valid, uncut, successful result of that version,
under its own key, bytes, layout id and provenance; it is never rewritten. That holds only while the running search
module and the modules that left it are exactly this tree's (``PREVIOUS_SEARCH['current_sha256']`` and the digests
of ``added_code``). Since 12 the search is a module of its own, so the entry that will keep 12's records readable
names that version by its search module's digest (``named_by``) and lists the files changed since with their
digests of then (``code``); the comment at ``PREVIOUS_SEARCH`` says what to add when the search version next
changes, and what cannot be kept. A previous record without a layout (a proof of 9 that a
deadline passed in its last stretch included), cut by the time limit or failing the record checks never answers, and
the request is computed under the current key. The search's lookup and submission, the queue
(``kinds.local_compute_adapter``), sweeps and the library's ``compatible`` (``record_is_current``) use this one rule.
A hit of any version passes the same input check (``InputIntegrity.verify``: the bank and, for 3, 8–11, the
surface mask's bytes). A result without a layout says whether the search proved that none exists on the candidate
grid (``diagnostics.infeasibility_certified``); the job's message says so too.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import logging
import math
import os
import secrets
import time
from typing import Any, Awaitable, Callable, Optional
import uuid

from ..schemas import jsjson
from ..schemas.radius_search import (MASK_CODES, TIME_LIMIT_MEMBER, TIME_LIMIT_SECONDS, normalize_request,
                                     split_submission, submitted_request, time_limit_or_none)
from . import launch, nodepath
from .bundle import to_number as js_number
from .fingerprint import runtime_identity
from .head_search import (REFUSAL_CODES, SHARED_SCHEMA, SHARED_WORKER_SCRIPT, head_search_identity, is_head_search,
                          is_shared_search, refusal_message, shared_search_identity, uses_head_models)
from .identity import (DATA_PRIOR_FILES, RADIUS_PRIOR_CODE, RADIUS_WORKER_CODE, UNDEFINED, IdentityError, _js_string,
                       _member, _same, js_truthy, request_key)
from .integrity import ADMISSION_POINTER, BANK_POINTER, InputIntegrity
from .kinds import DEADLINE_MESSAGE, deadline_flagged
from .personal_heads import is_personal, private_text
from .radius_capacity import CapacityTable
from .records import RecordStore, node_message, read_file
from .runtime import installed_environment
from .serve_worker import SERVE_ARGUMENT, ServeWorker, start_serve
from .slot import ExecutionSlot, InstallationLock
from .worker import KILL_AFTER_SECONDS, WorkerError, start_worker

__all__ = ['MASK_CODES', 'RADIUS_IDENTITY_VERSION', 'RADIUS_THREADS', 'RadiusResultError', 'validate_worker_result',
           'code_identity', 'radius_identity', 'RadiusCache', 'normalize_request', 'submitted_request', 'RadiusJobs',
           'RadiusJob', 'RadiusJobError', 'WORKER_SCRIPT', 'WORKER_ENV', 'MAX_OUTPUT_BYTES', 'TIMEOUT_MS', 'iso_time',
           'LOADING', 'REUSED', 'SERVE_IDLE_SECONDS', 'SERVE_RSS_LIMIT', 'SERVE_HIGH_RSS_BYTES',
           'SERVE_PRESSURE_MEMORY_BYTES', 'HIGH_WATER_IDLE_SECONDS', 'SERVE_REQUEST_LIMIT', 'SERVE_INFO_LIMIT',
           'SEARCH_IDLE_SECONDS', 'SERVE_WATCH_SECONDS', 'HEAD_WORKER_SCRIPT', 'DEADLINE_MESSAGE', 'deadline_flagged',
           'worker_input', 'job_timeout', 'SEARCH_CODE', 'SEARCH_MODULE', 'PREVIOUS_SEARCH', 'previous_success',
           'previous_version']

RADIUS_IDENTITY_VERSION = 'local-radius-queue/1'
RADIUS_THREADS = 2
MIN_ADAPTIVE_REGION_ELECTRODES = 4
CODE_FILES = (launch.worker('run_local_radius_compute'), 'configs/single_head_optimization.json', BANK_POINTER,
              ADMISSION_POINTER)
_SCORES = ('field_relative', 'sensitivity_tail', 'localization_relative')
# The file whose digest names a search version of 8 to 11 in a record's provenance and in its code identity: it held
# the whole search then. It keeps the request rules now and the search is one of ``added_code``, so an edit to the
# search no longer changes this digest. A version from 12 on is named by the file that holds its search (an entry's
# ``named_by``, SEARCH_MODULE for 12).
SEARCH_CODE = 'src/compact_eeg/local_radius_compute.py'
# The module that holds the search since version 12 (compact_eeg.search.local_radius).
SEARCH_MODULE = 'src/compact_eeg/search/local_radius.py'
# These versions used the same single-head searches at the supported spacings.
# The old code hashes allow unchanged requests to reuse their verified records. ``added_code`` lists the worker's
# modules that no previous version had: the domain, the scoring-capability rules, the search itself and the
# request-to-result workflow were all in local_radius_compute.py then, so a previous version's identity has none of
# them (and the workflow package
# only where a data prior or a head search adds it, after the worker's code). Each is named with its digest in this
# tree: like the search module they came from, an edit to one of them ends the reuse of the previous versions' records.
#
# An entry of ``versions`` is one of two kinds. Versions 8 to 11 are named by SEARCH_CODE's digest of then
# (``sha256``); their identity is this tree's without ``added_code`` and with the earlier digests of ``base_code`` and
# ``head_code``. A version whose search is a module of its own has
#   ``named_by``  the file whose digest of then is its ``sha256``, in a record's provenance and in its identity;
#   ``code``      {path: (this tree's digest, the version's)} for every other file of an identity, of any kind of
#                 request (the worker's modules, the data-prior files, the head and the joint workflow), that has
#                 changed since. The first digest pins the entry to this tree: if the file is not exactly that here,
#                 the entry answers nothing, as with ``added_code``;
#   ``without``   the files of an identity that the version did not have (added to the lists since).
# Its identity is this tree's with those digests put back and those files left out, each file in its place.
# ``supports_field`` and ``supports_shared`` say whether the version had the field objective and the joint search.
#
# When the search version changes after 12:
# 1. Give the pins this tree's new digests: ``added_code``, ``current_sha256``, the first digest of each
#    ``base_code`` and ``head_code`` pair; add a ``base_code`` pair for each file of the identities of 8 to 11 that
#    changed (else those versions stop being read).
# 2. Add, before the others,
#        {'algorithm_version': 'strict-radius-local/12-shared-spacing', 'named_by': SEARCH_MODULE,
#         'sha256': <the digest of SEARCH_MODULE in the last tree of version 12>,
#         'code': {<each other identity file changed since that tree>: (<its digest now>, <its digest in that tree>)},
#         'without': (<each file added to the identity lists since>),
#         'supports_field': True, 'supports_shared': True}
#    It reads the records of that last tree only. A file taken off the identity lists or renamed since cannot be put
#    back: version 12's records then stop being read and are computed again, which the changelog must say.
# 3. At every later change, bring the first digest of each pair of every such entry up to date and add the files
#    changed since; add the new version to ``integrity.MASK_CHECKED_VERSIONS``.
# 4. Compare the keys on a real root: the keys this tree gives the previous versions must be the keys those versions
#    gave (tests/service/test_radius_previous_version.py rebuilds them on a small root for each kind of request).
#
# Phase 4, slice 3: the radius worker and the head worker became modules of eeglayoutlab.workers, so the first file
# of every radius identity has another name than in versions 8 to 11 (scripts/run_local_radius_compute.py then). By
# the rule of step 2 a renamed file cannot be put back: the identities built here for those versions are no longer
# the ones they had, and their records on a real root are computed again. The pins below are kept at this tree's
# digests, and the rule itself still holds between trees that name the files alike; it leaves with the hand-kept
# lists when the code identity becomes the import closure (phase 4 plan, slice 5; design 0003, decision 4).
PREVIOUS_SEARCH = {
    'added_code': {
        'src/compact_eeg/geometry/__init__.py':
            'f3617ff775bc0fac37922d9b182b56f484e2de76d4935d7fdbb7bb8c772e5911',
        'src/compact_eeg/geometry/radius_domain.py':
            'cb9b9139ff19a652f6043f97291bfb35491bba88c575cc26e1382a26da99e0e0',
        'src/compact_eeg/scoring.py':
            'f3979ec325c83a396c5bd07fe44ee623d8f1ef670b4c7048b213c86bb45f471e',
        'src/compact_eeg/search/__init__.py':
            '9b58c2d11e4077039d04583fe811f19b6384e361f3128df5c243eec15d306021',
        'src/compact_eeg/search/local_radius.py':
            'c8f42a38e5881087760c06a18978af09e00fd1ca953ae43cbf21e11edbb9f012',
        'src/compact_eeg/workflows/__init__.py':
            '4b65646e2029e39ed139b1f68bffc114e8eb73bccf967d0fc67d1e3bc33d3d71',
        'src/compact_eeg/workflows/radius_search.py':
            '617fcebbc21d5356a4af621a8d47402e4a3f180fb71352cd2532d01e97e0abcf',
    },
    'current_sha256': '86ceaf4f58f6b3b31c534133c135d71215e7f3ad9b75e52d262509ef45135adb',
    'base_code': {
        'src/compact_eeg/layout_search_metrics.py': (
            '1df8469c255111b208c326cb3f08889b099d76ce2b2cbe0735c6bd9e3a70b9f0',
            'd7a50ebfbbb4a0a9a5ac6dea5ac170aa21bcdab3bd55320a8fa8c5cd803a3bce'),
    },
    'head_code': {
        'src/compact_eeg/workflows/head_search.py': (
            'da0b7d9e454dd41077dce237eb5e7335651bdff3312bf35ee903431424a8f027',
            '6fd65dc42ad90ce150138c7c05d674558da94254b1d8b44acb0114ed8cf6ca51'),
    },
    'versions': (
        {'algorithm_version': 'strict-radius-local/11-field-objective', 'supports_field': True,
         'sha256': '054f958f0901742808ab609acf48217729e4a841356629aa90e3c98964ff7a02'},
        {'algorithm_version': 'strict-radius-local/10-final-deadline-check',
         'sha256': '20f2fe27e0126a26be58f3d1fbb9469db918b3ebc9521c3eb455161dfc3fe5dd'},
        {'algorithm_version': 'strict-radius-local/9-exact-construction-fallback',
         'sha256': '0dabec1c0745bea41f88a57d4d09ef85cc20f0e5c4c58392c7c1d3004d9778bb'},
        {'algorithm_version': 'strict-radius-local/8-work-budget',
         'sha256': '89d959b5761a4f77df088623c28c6f71e7db2380505cfd109019431e73b0c44d'},
    ),
}


def previous_version(result: Any, previous: Optional[Mapping] = None) -> Optional[str]:
    """The search-module digest of the supported previous version (``previous['versions']``) of which ``result`` (a
    record's, ``read_cache`` checked) is a successful search, else ``None``: status ``completed``, not cut by the time
    limit, ``provenance.algorithm_version`` that version's and the search module's digest in ``provenance.code_sha256``
    its ``sha256``. The search module is the version's ``named_by``, SEARCH_CODE for the versions that have none."""
    previous = PREVIOUS_SEARCH if previous is None else previous
    provenance = result.get('provenance') if isinstance(result, dict) else None
    sources = provenance.get('code_sha256') if isinstance(provenance, dict) else None
    if not isinstance(sources, dict) or result.get('status') != 'completed' or deadline_flagged(result):
        return None
    for version in previous['versions']:
        if (provenance.get('algorithm_version') == version['algorithm_version']
                and sources.get(version.get('named_by', SEARCH_CODE)) == version['sha256']):
            return version['sha256']
    return None


def previous_success(result: Any, previous: Optional[Mapping] = None, version: Optional[Mapping] = None) -> bool:
    """Whether ``result`` is a successful search of a supported previous version (``previous_version``), of
    ``version`` (one of ``previous['versions']``) when it is given."""
    digest = previous_version(result, previous)
    return digest is not None and (version is None or digest == version['sha256'])


class RadiusResultError(ValueError):
    """A worker result ``validateWorkerResult`` refuses; the message is Node's, verbatim."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _finite(value: Any) -> bool:
    """``Number.isFinite(value)``."""
    return jsjson.is_number(value) and math.isfinite(jsjson.to_number(value))


def _coordinates(rows: Any, expected_len: int = 64) -> bool:
    return (isinstance(rows, list) and len(rows) == expected_len
            and all(isinstance(row, list) and len(row) == 3 and all(_finite(v) for v in row) for row in rows))


def _joined(point: list) -> str:
    """``point.join(',')`` of finite numbers (``-0`` is written ``0``)."""
    return ','.join(jsjson.number_to_string(jsjson.to_number(v)) for v in point)


def balanced_count(region: int, regions: int, total: int = 64) -> int:
    """``Math.floor(total / regions) + Number(region < total % regions)``."""
    return total // regions + int(region < total % regions)


def validate_worker_result(result: Any, request: dict) -> None:
    """``validateWorkerResult(result, request)``; ``request`` is a canonical radius request. Raises
    ``RadiusResultError`` (or the format's ``ValueError`` for a result request Node's normalizer refuses)."""
    if (not js_truthy(result) or _member(result, 'status') not in ('completed', 'no_layout')
            or jsjson.stringify(normalize_request(_member(result, 'request'))) != jsjson.stringify(request)):
        raise RadiusResultError('结果配置不一致')
    if result['status'] == 'no_layout':
        if _member(result, 'layout') not in (None, UNDEFINED) or _member(result, 'metrics') not in (None, UNDEFINED):
            raise RadiusResultError('无布局任务不能附带分数')
        return
    layout, geometry, metrics = _member(result, 'layout'), _member(result, 'geometry'), _member(result, 'metrics')
    regions = int(request['region_count'])
    raw_ec = _member(request, 'electrode_count')
    expected_count = 64 if raw_ec in (None, UNDEFINED) else int(raw_ec)
    if (not js_truthy(layout) or not _coordinates(_member(layout, 'xyzMm'), expected_count)
            or not _coordinates(_member(layout, 'referenceXyzMm'), 64)
            or len({_joined(row) for row in layout['xyzMm']}) != expected_count
            or not isinstance(_member(layout, 'regionIndices'), list) or len(layout['regionIndices']) != expected_count
            or not all(jsjson.is_integer(r) and 0 <= r < regions for r in layout['regionIndices'])):
        raise RadiusResultError(f'无效{expected_count}点坐标')
    labels = layout['regionIndices']
    if _same(_member(request, 'allocation_mode'), 'adaptive'):
        if any(sum(1 for v in labels if v == r) < MIN_ADAPTIVE_REGION_ELECTRODES for r in range(regions)):
            raise RadiusResultError('区域分配错误')
    elif any(sum(1 for v in labels if v == r) != balanced_count(r, regions, expected_count) for r in range(regions)):
        raise RadiusResultError('区域分配错误')
    if not js_truthy(geometry) or not _same(_member(geometry, 'union_connected_component_count'), request['region_count']):
        raise RadiusResultError('区域几何无效')
    radius = _member(geometry, 'common_graph_radius_mm')
    area = _member(geometry, 'union_area_cm2')
    if (not _finite(radius) or radius <= 0 or radius > request['radius_mm'] + 1e-7
            or not _finite(area) or area <= 0):
        raise RadiusResultError('区域几何无效')
    xyz = layout['xyzMm']
    # Plan 0005 slice 9: the request's spacing; 4 mm (Node's) when it has none.
    raw_spacing = _member(request, 'min_spacing_mm')
    spacing = 4 if raw_spacing in (None, UNDEFINED) else raw_spacing
    for i in range(expected_count):
        for j in range(i + 1, expected_count):
            if jsjson.hypot(*(a - b for a, b in zip(xyz[i], xyz[j]))) < spacing - 1e-7:
                raise RadiusResultError('电极间距不足')
    if not js_truthy(metrics):
        raise RadiusResultError('指标无效')
    scores = [_member(metrics, name) for name in _SCORES]
    if any(score is not None and not _finite(score) for score in scores):
        raise RadiusResultError('指标无效')
    expected = None if any(score is None for score in scores) else min(scores)
    conditional = _member(metrics, 'conditional_global')
    if (conditional is not None if expected is None
            else not (_finite(conditional) and abs(conditional - expected) <= 1e-10)):
        raise RadiusResultError('综合约束计算不一致')
    if is_shared_search(request):
        _validate_shared_result(result, request, spacing)


def _validate_shared_result(result: dict, request: dict, spacing: float) -> None:
    shared = _member(_member(result, 'provenance'), 'shared_search')
    heads = _member(shared, 'heads')

    def full_spacing(value: Any) -> bool:
        return _finite(value) and value >= spacing - 1e-7

    if (_member(shared, 'schema') != SHARED_SCHEMA or _member(shared, 'spacing_mm') != spacing
            or _member(shared, 'design_head_ids') != request['design_head_ids']
            or not full_spacing(_member(shared, 'template_minimum_spacing_mm'))
            or not isinstance(heads, list)
            or [_member(head, 'head_id') for head in heads] != request['design_head_ids']
            or not all(full_spacing(_member(head, 'minimum_spacing_mm')) for head in heads)):
        raise RadiusResultError('共用布局的逐头模间距或头模编号无效')
    fields = [_member(_member(head, 'metrics'), 'field_relative') for head in heads]
    field = _member(result['metrics'], 'field_relative')
    if not all(_finite(value) for value in fields) or not _finite(field) or abs(field - min(fields)) > 1e-10:
        raise RadiusResultError('共用布局的最低场重建保留率不一致')


# --- Identity ----------------------------------------------------------------------------------------------------

def code_identity(root: str) -> dict[str, str]:
    """``codeIdentity(repositoryRoot)``: SHA-256 of the raw bytes of each code file, ``CODE_FILES`` first.

    Batch 3: the ``src/compact_eeg`` files are the worker's import closure, ``RADIUS_WORKER_CODE`` (UTF-16 order;
    ``tests/test_code_closure.py`` keeps it equal to the imports), where Node lists the directory and hashes every
    top-level ``.py``. A missing file raises ``ENOENT`` and a directory ``EISDIR``, as Node's reads do.
    """
    paths = [*CODE_FILES, *RADIUS_WORKER_CODE]
    return {path: _sha256(read_file(nodepath.join(root, path))) for path in paths}


def radius_identity(root: str, request: Any, code: dict, runtime: Any) -> dict:
    """``identityFor(request, code).identity``: ``{version, code: {...code, ...prior}, threads, runtime?}``.

    The data-prior code (``RADIUS_PRIOR_CODE``: the workflow package and ``DATA_PRIOR_FILES``, raw bytes) is added
    only for a request with a ``data_prior``, so the keys of other requests are unchanged; a path ``code`` already has
    keeps its place there (the workflow package, among the worker's modules now, is added here only when a previous
    version's identity is rebuilt without it); ``runtime`` only when it is truthy.
    """
    prior = ({path: _sha256(read_file(nodepath.join(root, path))) for path in RADIUS_PRIOR_CODE}
             if js_truthy(_member(request, 'data_prior')) else {})
    identity: dict[str, Any] = {'version': RADIUS_IDENTITY_VERSION, 'code': {**code, **prior},
                                'threads': RADIUS_THREADS}
    if js_truthy(runtime):
        identity['runtime'] = runtime
    return identity


class RadiusCache:
    """The read side of Node's ``LocalComputeQueue`` on one root.

    ``python`` is the compute interpreter (``RuntimeConfig.python``), whose fingerprint is the identity's runtime
    (since batch 3 on macOS too). As in Node, a ``get_identity`` override (a test fixture) also turns the runtime off and makes the
    input check a no-op unless those are given too.

    Plan 0005 slice 15: ``native_python`` (``RuntimeConfig.native_python``) runs and identifies a search on another
    head, and ``personal_heads`` (the workspace's ``PersonalHeadDirectory``) resolves a personal one; ``head_inputs``
    digests their rows (``environment:`` and ``workspace:`` rows too). A head search's runtime is the native
    interpreter's (``get_head_runtime``; off, as the radius one, under a ``get_identity`` override).
    """

    def __init__(self, root: str, python: str, *, get_identity: Optional[Callable[[], dict]] = None,
                 get_runtime: Optional[Callable[[], Any]] = None,
                 verify_inputs: Optional[Callable[[Any], None]] = None, native_python: Optional[str] = None,
                 personal_heads: Any = None, get_head_runtime: Optional[Callable[[], Any]] = None):
        self.root = nodepath.resolve(root)
        self.python = python
        self.store = RecordStore(self.root)
        self.get_identity = get_identity or (lambda: code_identity(self.root))
        # The supported previous search versions (PREVIOUS_SEARCH); None turns the fallback to their records off.
        self.previous_search: Optional[Mapping] = PREVIOUS_SEARCH
        if get_head_runtime is None:
            get_head_runtime = ((lambda: None) if get_identity or not native_python
                                else (lambda: runtime_identity(native_python)))
        if get_runtime is None:
            get_runtime = (lambda: None) if get_identity else (lambda: runtime_identity(self.python))
        self.get_runtime = get_runtime
        self.native_python = native_python
        self.personal_heads = personal_heads
        self.get_head_runtime = get_head_runtime
        self.head_inputs = InputIntegrity(
            self.root, installed_environment(self.root),
            workspace=personal_heads.path if personal_heads is not None else None)
        inputs = InputIntegrity(self.root)
        # Plan 0005 slice 9: the capacity table of the root (configs/radius_capacity.json), read for each question.
        self.capacity = CapacityTable(self.root)
        if verify_inputs is None:
            verify_inputs = ((lambda result: None) if get_identity
                             else (lambda result: inputs.verify(_member(result, 'provenance'))))
        self.verify_inputs = verify_inputs

    def identity_for(self, request: Any, code: Optional[dict] = None) -> tuple[dict, str]:
        """``identityFor(request, code = this.getIdentity())``: the identity and its key. A request with ``head_id``
        (plan 0005 slice 15) has ``head_search_identity``'s; without a native interpreter it raises
        ``IdentityError('该头模或其头皮节点表尚未预计算')``."""
        if uses_head_models(request):
            if not self.native_python:
                raise IdentityError('该头模或其头皮节点表尚未预计算')
            if code is None:
                code = self.get_identity()
            build_identity = shared_search_identity if is_shared_search(request) else head_search_identity
            identity = build_identity(self.root, request, code, self.head_inputs, self.native_python,
                                      self.personal_heads, self.get_head_runtime())
            return identity, request_key(request, identity)
        if code is None:
            code = self.get_identity()
        runtime = self.get_runtime()
        identity = radius_identity(self.root, request, code, runtime)
        return identity, request_key(request, identity)

    async def identity_off_loop(self, request: Any) -> tuple[dict, str]:
        """``identity_for(request)``: a head search's in a worker thread (its first table digest takes about half a
        second), any other request's at once, as before."""
        if uses_head_models(request):
            return await asyncio.to_thread(self.identity_for, request)
        return self.identity_for(request)

    def previous_identities_for(self, request: Any, code: Optional[dict] = None
                                ) -> list[tuple[Mapping, tuple[dict, str]]]:
        """Each supported previous search version (``previous_search['versions']``, newest first) with the identity
        and key it gave ``request``: ``identity_for`` with the search module's digest replaced by that version's, the
        modules no previous version had left out (``added_code``) and the earlier digests of the files that changed
        since (``base_code``, ``head_code``) put back; all else (the other code, threads, runtime, head) is the
        running service's. Empty unless the running search module's digest is exactly
        ``previous_search['current_sha256']`` and the modules that left it (``added_code``) and the files changed
        since (``base_code``) have exactly the digests named there. A version with ``named_by`` (its search a module
        of its own) has ``_named_version_identity``'s, and answers only while the files it lists are this tree's. A
        joint search is answered only by a version that had it (``supports_shared``), a field objective only by one
        with ``supports_field``."""
        previous = self.previous_search
        shared = is_shared_search(request)
        if shared and not any(version.get('supports_shared') for version in (previous or {}).get('versions', ())):
            return []
        if code is None:
            code = self.get_identity()
        if previous is None or not _same(code.get(SEARCH_CODE, UNDEFINED), previous['current_sha256']):
            return []
        base_code = previous.get('base_code', {})
        if any(code.get(path) != new for path, (new, _) in base_code.items()):
            return []
        added = previous.get('added_code', {})
        if any(code.get(path) != digest for path, digest in added.items()):
            return []
        base = {path: digest for path, digest in code.items() if path not in added}
        base.update({path: old for path, (_, old) in base_code.items()})
        head_code = previous.get('head_code', {}) if is_head_search(request) else {}
        field_only = _member(request, 'objective_mode') == 'field'
        compatible = []
        for version in previous['versions']:
            if field_only and not version.get('supports_field'):
                continue
            if shared and not version.get('supports_shared'):
                continue
            if 'named_by' in version:
                answer = self._named_version_identity(request, code, version)
                if answer is not None:
                    compatible.append((version, answer))
                continue
            identity, key = self.identity_for(request, {**base, SEARCH_CODE: version['sha256']})
            if head_code:
                if any(identity['code'].get(path) != new for path, (new, _) in head_code.items()):
                    return []
                identity['code'].update({path: old for path, (_, old) in head_code.items()})
                key = request_key(request, identity)
            compatible.append((version, (identity, key)))
        return compatible

    def _named_version_identity(self, request: Any, code: dict, version: Mapping) -> Optional[tuple[dict, str]]:
        """The identity and key a version with ``named_by`` gave ``request``: this tree's, with the version's digest
        of its search module and of the files changed since (``code``: path to this tree's digest and the
        version's) put back and the files it did not have (``without``) left out, every other file in its place.
        ``None`` when a file of ``code`` that this request's identity has is not this tree's pinned digest. Files of
        the code table are replaced there; the files an identity takes from the tree (data prior, head and joint
        workflow) after it is built, so a file is never given to a request that does not have it."""
        pinned = version.get('code', {})
        absent = version.get('without', ())
        if any(code[path] != now for path, (now, _) in pinned.items() if path in code):
            return None
        then = {version['named_by']: version['sha256'], **{path: old for path, (_, old) in pinned.items()}}
        table = {path: then.get(path, digest) for path, digest in code.items() if path not in absent}
        identity, key = self.identity_for(request, table)
        files = identity['code']
        from_tree = {path: pair for path, pair in pinned.items() if path not in code and path in files}
        if any(files[path] != now for path, (now, _) in from_tree.items()):
            return None
        if from_tree or any(path in files for path in absent) or (version['named_by'] not in code
                                                                 and version['named_by'] in files):
            late = {**{path: old for path, (_, old) in from_tree.items()}, version['named_by']: version['sha256']}
            identity['code'] = {path: late.get(path, digest) if path not in table else digest
                                for path, digest in files.items() if path not in absent}
            key = request_key(request, identity)
        return identity, key

    def _stored_choice(self, request: Any, current: tuple[dict, str],
                       previous: list[tuple[Mapping, tuple[dict, str]]],
                       memo: Optional[tuple[str, Callable[[str, Mapping], bool]]] = None) -> tuple[dict, str]:
        """``current``, unless its record is no valid result (``read_cache``): then the first of ``previous``
        (``previous_identities_for``) whose record is a valid successful search of its own version
        (``previous_success``; for the key ``memo[0]``, ``memo[1](key, version)`` answers from a memo), else
        ``current``."""
        if self.read_cache(current[1], request) is not None:
            return current
        for version, pair in previous:
            if memo is not None and _same(pair[1], memo[0]):
                ok = memo[1](pair[1], version)
            else:
                cache = self.read_cache(pair[1], request)
                ok = cache is not None and previous_success(cache['result'], self.previous_search, version)
            if ok:
                return pair
        return current

    def identities_for(self, request: Any, code: Optional[dict] = None) -> tuple[tuple[dict, str], tuple[dict, str]]:
        """``(current, stored)``: ``identity_for(request, code)`` and ``stored_identity_for``'s pair."""
        if code is None:
            code = self.get_identity()
        current = self.identity_for(request, code)
        previous = self.previous_identities_for(request, code)
        return current, self._stored_choice(request, current, previous) if previous else current

    def stored_identity_for(self, request: Any, code: Optional[dict] = None) -> tuple[dict, str]:
        """The identity and key of the record a lookup of ``request`` reads, for the search's lookup and submission,
        the queue, sweeps and the library alike: the current code's (``identity_for``), unless its record is missing
        or no valid result and the request's record of a previous version (``previous_identities_for``: the same
        canonical request, other code, threads, runtime and head; newest first) is a valid, uncut, successful result
        of that version (``previous_success``); the first such record is then read as it is, under its own key. A
        previous record without a layout, cut by the time limit or failing ``read_cache``'s checks never answers: the
        request is computed under the current key. Nothing is written."""
        return self.identities_for(request, code)[1]

    def record_is_current(self, key: str, request: Any, code: Optional[dict] = None,
                          previous_ok: Optional[Callable[[str, Mapping], bool]] = None) -> bool:
        """Whether ``key`` is the record ``stored_identity_for(request, code)`` reads (the library's ``compatible``);
        a record of the current key answers without reading a file, ``previous_ok(key, version)`` may answer the check
        of ``key``'s own record against its version from a memo (the other versions' records are read)."""
        if code is None:
            code = self.get_identity()
        current = self.identity_for(request, code)
        if _same(current[1], key):
            return True
        previous = self.previous_identities_for(request, code)
        if not any(_same(pair[1], key) for _, pair in previous):
            return False
        memo = (key, previous_ok) if previous_ok is not None else None
        return _same(self._stored_choice(request, current, previous, memo)[1], key)

    async def identities_off_loop(self, request: Any) -> tuple[tuple[dict, str], tuple[dict, str]]:
        """``identities_for(request)``: a head search's in a worker thread; any other request's identity at once, as
        ``identity_off_loop``, and the record reads of the previous version's check in a worker thread."""
        if uses_head_models(request):
            return await asyncio.to_thread(self.identities_for, request)
        code = self.get_identity()
        current = self.identity_for(request, code)
        previous = self.previous_identities_for(request, code)
        if not previous:
            return current, current
        return current, await asyncio.to_thread(self._stored_choice, request, current, previous)

    def read_cache(self, key: str, request: Optional[dict] = None) -> Optional[dict]:
        """``await readCache(key, request)``: the stored ``{key, request, result, result_sha256, finished_at}`` with
        the canonical request, or ``None`` for a record that is missing, corrupt or not this request's. Only
        ``EACCES`` and ``EPERM`` raise: an unreadable record is not a miss. Batch 3: a result the run's time limit cut
        (``deadline_flagged``) is a miss too."""
        try:
            cache = self.store.read(self.store.path('radius', key, 'cache.json'))
            result = _member(cache, 'result')
            if not _same(_member(cache, 'key'), key) or result is UNDEFINED:
                # JSON.stringify(undefined) cannot be hashed: Node throws, which is a miss here too.
                return None
            result = jsjson.pre_encode(result)
            if not _same(_member(cache, 'result_sha256'), jsjson.sha256_pre_encoded(result)):
                return None
            normalized = normalize_request(_member(cache, 'request'))
            if request is not None and jsjson.stringify(normalized) != jsjson.stringify(request):
                return None
            validate_worker_result(result, normalized)
            if deadline_flagged(result):
                # Batch 3: a result the run's time limit cut is never a cached result (the frozen Node host may write
                # one); publish_cache replaces it with a deterministic one.
                return None
            return {**cache, 'request': normalized, 'result': result}
        except Exception as error:
            if isinstance(error, OSError) and error.errno in (errno.EACCES, errno.EPERM):
                raise
            return None


# --- The run path ------------------------------------------------------------------------------------------------

WORKER_SCRIPT = launch.worker('run_local_radius_compute')
# Plan 0005 slice 15: the worker of a search on another head, run by the native interpreter.
HEAD_WORKER_SCRIPT = launch.worker('run_head_radius_compute')
# The worker's threads (B10): Node's environment overrides, added to the service's own environment.
WORKER_ENV = {'OMP_NUM_THREADS': '2', 'OPENBLAS_NUM_THREADS': '2', 'MKL_NUM_THREADS': '2',
              'VECLIB_MAXIMUM_THREADS': '2', 'PYTHONUNBUFFERED': '1'}
TIMEOUT_MS = 180000
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
JOB_LIMIT = 100
RUNNING = ('queued', 'running', 'cancelling')
DONE = ('completed', 'no_layout')
LOADING = '正在加载本地头模与前向矩阵'
# Plan 0005 slice 11: the warm worker of a sweep.
REUSED = '复用已加载的本地前向矩阵'
SERVE_IDLE_SECONDS = 60.0
SERVE_RSS_LIMIT = 3 * 1024 ** 3  # bytes of peak resident memory past which the worker is not reused
SERVE_HIGH_RSS_BYTES = 850 * 1024 * 1024  # heavy warm worker footprint (e.g. second data-prior engine ~0.97 GiB)
# Free memory below which a warm worker waits at most HIGH_WATER_IDLE_SECONDS, and an idle heavy one of no sweep
# is retired at once.
SERVE_PRESSURE_MEMORY_BYTES = 6 * 1024 ** 3
HIGH_WATER_IDLE_SECONDS = 20.0
SERVE_REQUEST_LIMIT = 100  # requests one process serves at most
SERVE_INFO_LIMIT = 200
# Batch 2: the warm worker of any other search waits this long for the next one (SERVE_IDLE_SECONDS after a sweep's
# job), and an idle one checks this often whether another kind of job holds the permit or the slot is paused.
SEARCH_IDLE_SECONDS = 120.0
SERVE_WATCH_SECONDS = 0.5
_log = logging.getLogger(__name__)


class RadiusJobError(RuntimeError):
    """A refusal Node throws as a plain ``Error`` (``计算服务正在重启``); the message is Node's, verbatim."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def iso_time(milliseconds: float) -> str:
    """``new Date(milliseconds).toISOString()`` for years 0 to 9999: UTC, milliseconds and ``Z``."""
    moment = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=int(milliseconds))
    return moment.strftime('%Y-%m-%dT%H:%M:%S.') + f'{moment.microsecond // 1000:03d}Z'


def _now_ms() -> int:
    """``Date.now()``."""
    return time.time_ns() // 1_000_000


def _message(error: BaseException) -> str:
    """``error.message``."""
    message = getattr(error, 'message', None)
    return message if isinstance(message, str) else str(error)


def _entries(value: Any) -> list[tuple[str, Any]]:
    """``Object.entries(value)`` of parsed JSON: an object's members (V8's key order), an array's or a string's
    indices (a string by UTF-16 unit); numbers and booleans have none."""
    if isinstance(value, dict):
        return [(key, value[key]) for key in jsjson._own_keys(value)]
    if isinstance(value, list):
        return [(str(i), item) for i, item in enumerate(value)]
    if isinstance(value, str):
        data = value.encode('utf-16-le', errors='surrogatepass')
        return [(str(i // 2), data[i:i + 2].decode('utf-16-le', errors='surrogatepass'))
                for i in range(0, len(data), 2)]
    return []


def _key_of(identity_key: Any) -> Any:
    """``(identityKey || ...).key``: the pair ``identity_for`` returns, or a mapping with ``key`` (Node's ``{key}``
    and the queue's ``ctx``)."""
    if isinstance(identity_key, tuple):
        return identity_key[1]
    if isinstance(identity_key, Mapping):
        return identity_key.get('key', UNDEFINED)
    return identity_key


def worker_input(request: dict, time_limit: Optional[int]) -> dict:
    """Batch 3: what the worker reads for one job, the request itself, or with a non-default time limit the request
    and ``time_limit_seconds`` as its last member (the worker takes it off before it validates the request)."""
    return request if time_limit is None else {**request, TIME_LIMIT_MEMBER: time_limit}


def job_timeout(timeout_ms: float, time_limit: Optional[int]) -> float:
    """Batch 3: a job's timeout in seconds, the service's (``timeout_ms``, 180 s by default) plus the excess of its
    time limit over the default 135 s; a smaller limit never shortens it."""
    return timeout_ms / 1000 + max(0, (TIME_LIMIT_SECONDS if time_limit is None else time_limit) - TIME_LIMIT_SECONDS)


class RadiusJob:
    """One job of ``LocalComputeQueue``: Node's plain object, with its members as attributes.

    A submitted job has them all; a cached job made by ``lookup`` has the eleven ``view`` reads. ``result`` and
    ``finished_at`` are ``UNDEFINED`` until set (``view`` writes ``null`` for them), ``cached`` is ``None`` for a
    computed job (Node: absent). ``done`` (Python) resolves once ``finish`` has written the records and released
    the permit."""

    def __init__(self, id: str, key: str, request: dict, status: str, stage: str, progress: Any, message: str,
                 created_at: str, *, result: Any = UNDEFINED, finished_at: Any = UNDEFINED, cached: Any = None):
        self.id = id
        self.key = key
        self.request = request
        self.status = status
        self.stage = stage
        self.progress = progress
        self.message = message
        self.result = result
        self.created_at = created_at
        self.finished_at = finished_at
        self.cached = cached
        # A computed job's members (submit and run).
        self.release_execution: Optional[Callable[[], None]] = None
        self.batch: Optional[str] = None
        self.cache_path: Optional[str] = None
        self.events: list = []
        self.stderr = ''
        self.child: Any = None
        self.worker: Any = None
        self.identity: Any = None
        self.cancel_reason: Optional[str] = None
        self.spawn_error: Optional[str] = None
        # Python: a stop asked for while the worker was being spawned (Node spawns synchronously).
        self.pending_stop: Optional[str] = None
        self.done: Optional[asyncio.Future] = None
        # Plan 0005 slice 11: computed by the warm worker (its key was in serve_keys when it was submitted; since
        # batch 2 any Ernie search of a service with serve_searches), which then waits serve_idle seconds.
        self.serve = False
        self.serve_idle = SERVE_IDLE_SECONDS
        self.serve_reuse = False
        self.serve_worker: Optional[ServeWorker] = None
        self.serve_info: Optional[dict] = None
        # Batch 3: the run's non-default time limit in seconds (None: the default 135 s), never part of the request.
        self.time_limit: Optional[int] = None

    @property
    def pid(self) -> Optional[int]:
        """``job.child?.pid``."""
        return self.worker.pid if self.worker is not None else None


class RadiusJobs(RadiusCache):
    """Node's ``LocalComputeQueue`` on one root: the radius search's lookups and its one computation at a time.

    The members follow Node's in snake case: ``health()``, ``view(job)``, ``identity_for``, ``read_cache``,
    ``await lookup(raw, identity_key)``, ``await submit(raw)``, ``run(job)``, ``finish(job, status,
    message)``, ``cancel(id, reason)`` and ``dispose()``, with the state the queue's adapter reads (``jobs``, an
    insertion-ordered map of at most 100 jobs, ``active``, ``submitting`` and ``active_pid()``).

    The worker is ``python -u -m eeglayoutlab.workers.run_local_radius_compute`` (``python`` is ``RuntimeConfig.python``,
    Node's ``computePython``) with the request as ``JSON.stringify`` on stdin, ``cwd`` R, the shell off, the
    service's environment plus ``WORKER_ENV`` (two threads, B10), a 180 s timeout and 8 MiB of output. A batch is
    ``local_app_jobs/<key>/<uuid>/`` with ``request.json`` (``{request, identity, key}``, written before the
    spawn) and ``job.json`` (the view with ``events`` and ``stderr``, written when the job ends); a completed or
    ``no_layout`` result, validated and still made by the code of its identity, then becomes the key's
    ``cache.json`` (``{key, request, result, result_sha256, finished_at}``). Bytes, statuses and messages are
    Node's, and the permit of ``execution_slot`` is held from the spawn until the records are written.

    Differences from Node, all deliberate:

    - ``cache.json`` is published once (``RecordStore.publish_cache``, B16): when another workspace has already
      published a valid one for the key, it stays, and this job keeps its own result (its ``job.json`` has it).
    - The slot defaults to one with the installation lock (``R/results/v2/.eeglayoutlab-execution.lock``).
    - Node spawns synchronously; here ``run`` marks the job ``running`` and returns the task that spawns it, so a
      ``cancel`` that comes meanwhile is applied as soon as the worker exists (the job is ``cancelling`` at once,
      as in Node). ``submit`` awaits that task shielded: a cancelled caller never strands an active job.
    - ``finish`` does Node's synchronous part at once and returns the task that writes the records; files are
      written and read in worker threads, as Node's ``fs.promises`` does, so the event loop keeps serving.
    - ``finish_callbacks``: each ``callback(job)`` is called once the job is terminal, its records are written,
      ``active`` is cleared and the permit released. The queue finalizes from it, where Node's polls ``busy()``.
    - ``clock`` (``Date.now()`` in milliseconds), ``random_uuid`` and ``spawn`` (``jobs.worker``'s hook) replace
      the time, the job identifiers and the process for tests, as Node's ``spawnProcess`` does.
    - Every Ernie search runs in the warm worker (below, batch 2), so its ``job.json`` ends with a ``worker`` member,
      a reused job's first message is ``REUSED`` and its events have no loading lines; ``cache.json`` is the same
      apart from the timing members. ``serve_searches=False`` gives Node's one worker per job (the parity tests).

    The warm worker (plan 0005 slice 11, no Node counterpart). A job whose key is in ``serve_keys`` when it is
    submitted (the sweep service adds the key of the run it submits) and, since batch 2, every Ernie search when
    ``serve_searches`` is on (the default) is computed by one ``python -u -m eeglayoutlab.workers.run_local_radius_compute
    --serve`` process (``jobs.serve_worker``), which answers the next such job too: the 174 MB bank is loaded once.
    A search on another head, and with ``serve_searches=False`` every job whose key is not in ``serve_keys``, runs its
    own worker as above, byte for byte as before. Per job nothing else changes: the permit, the timeout and the output
    bound (from the handoff; the first job's handoff is the spawn), the result validation, the input check, the
    records; a reused job's first message is ``REUSED`` instead of ``LOADING``, and its ``job.json`` alone gains
    ``worker: {mode: 'serve', reused, served}`` (``serve_info(job_id)`` keeps the same for the newest 200 such jobs).
    The process stays warm only after a validated ``completed`` or ``no_layout`` result: ``serve_idle_seconds`` after a
    sweep's job, ``search_idle_seconds`` after any other. It is retired (its input closed, then SIGTERM and SIGKILL to
    its group) when a job fails, times out or is cancelled, when it reports a peak resident memory above
    ``SERVE_RSS_LIMIT`` or has served ``SERVE_REQUEST_LIMIT`` jobs, when a search with a data prior other than the one
    it has computed with comes (each prior's engine stays in the process, about 0.6 GiB), after its idle time, when a
    job of its own worker starts (a search on another head), when another kind of job holds the permit (with lane
    slots: when the evaluation lane computes and memory is short, ``ExecutionSlot.memory_short``), the slot is
    paused or work outside the permit wants the memory (``memory_wanted``: the host's personal head build; checked
    every ``SERVE_WATCH_SECONDS`` while it is idle), on ``release_serve()`` (the sweep service: no sweep runs), on
    ``retire_serve()`` (which also waits for its exit: a personal head's build awaits it before it counts the available
    memory, and so does a listing of the heads that the memory of the idle workers, ``idle_serve_bytes()``, alone keeps
    below the bound) and on ``dispose``; before each handoff a fingerprint of the code identity, the runtime, the
    data-prior files and the bank and admission pointers is compared with the one taken at its spawn, and a mismatch
    spawns a fresh process. While it computes, its pid is the active job's, so the queue's receipt and restart rules
    apply unchanged; idle, it holds no permit and no receipt, and it exits at the end of its input when the service
    dies.
    """

    def __init__(self, root: str, python: str, *, timeout_ms: float = TIMEOUT_MS, spawn: Optional[Callable] = None,
                 get_identity: Optional[Callable[[], dict]] = None, get_runtime: Optional[Callable[[], Any]] = None,
                 verify_inputs: Optional[Callable[[Any], None]] = None,
                 execution_slot: Optional[ExecutionSlot] = None, clock: Optional[Callable[[], float]] = None,
                 random_uuid: Optional[Callable[[], str]] = None, token: Optional[str] = None,
                 serve_idle_seconds: float = SERVE_IDLE_SECONDS, kill_after: float = KILL_AFTER_SECONDS,
                 native_python: Optional[str] = None, personal_heads: Any = None,
                 get_head_runtime: Optional[Callable[[], Any]] = None, serve_searches: bool = True,
                 search_idle_seconds: float = SEARCH_IDLE_SECONDS,
                 high_water_idle_seconds: float = HIGH_WATER_IDLE_SECONDS):
        super().__init__(root, python, get_identity=get_identity, get_runtime=get_runtime,
                         verify_inputs=verify_inputs, native_python=native_python, personal_heads=personal_heads,
                         get_head_runtime=get_head_runtime)
        self.execution_slot = execution_slot if execution_slot is not None else ExecutionSlot(
            InstallationLock(self.root))
        self.timeout_ms = timeout_ms
        self.spawn = spawn
        self.clock = clock or _now_ms
        self.random_uuid = random_uuid or (lambda: str(uuid.uuid4()))
        self.jobs: dict[str, RadiusJob] = {}
        self.active: Optional[RadiusJob] = None
        self.submitting = False
        self.disposed = False
        self.token = token if token is not None else secrets.token_hex(32)
        self.local_only: Optional[bool] = None
        self.finish_callbacks: list[Callable[[RadiusJob], Any]] = []
        # Plan 0005 slice 11: the warm worker.
        self.serve_keys: set[str] = set()
        self.serve_idle_seconds = serve_idle_seconds
        # Batch 2: every Ernie search, not only a sweep's.
        self.serve_searches = serve_searches
        self.search_idle_seconds = search_idle_seconds
        self.high_water_idle_seconds = high_water_idle_seconds
        self.kill_after = kill_after
        self._serve: Optional[ServeWorker] = None
        self._serve_workers: set[ServeWorker] = set()
        self._serve_info: dict[str, dict] = {}
        self._serve_idle: Optional[asyncio.TimerHandle] = None
        self._serve_watch: Optional[asyncio.TimerHandle] = None
        # Batch 2: whether work outside the permit wants the machine's memory now (set by the host: a personal head's
        # build runs); an idle warm worker then gives way at its next look.
        self.memory_wanted: Optional[Callable[[], bool]] = None

    def _date(self) -> str:
        """``new Date().toISOString()``."""
        return iso_time(self.clock())

    def health(self) -> dict:
        """``health()``: the service part of the four health routes."""
        available = (os.path.exists(nodepath.join(self.root, WORKER_SCRIPT))
                     and os.path.exists(nodepath.join(self.root, BANK_POINTER)))
        return {'available': available, 'local_only': True if self.local_only is None else self.local_only,
                'token': self.token, 'max_concurrent_jobs': 1, 'threads': RADIUS_THREADS,
                'timeout_seconds': self.timeout_ms / 1000, 'supported_masks': list(MASK_CODES),
                'active_job': self.view(self.active) if self.active is not None else None}

    def view(self, job: RadiusJob) -> dict:
        """``view(job)``."""
        result = job.result
        finished = job.finished_at
        return {'id': job.id, 'key': job.key, 'request': job.request, 'status': job.status, 'stage': job.stage,
                'progress': job.progress, 'message': job.message,
                'result': None if result is UNDEFINED else result, 'created_at': job.created_at,
                'finished_at': None if finished is UNDEFINED else finished,
                'cached': False if job.cached is None else job.cached,
                'source': 'local_cache' if job.cached else 'local_compute'}

    def active_pid(self) -> Optional[int]:
        """``active?.child?.pid``: the process-group leader of the running worker."""
        return self.active.pid if self.active is not None else None

    async def _verify(self, result: Any) -> None:
        """``await this.verifyInputs(result)``: hashing the forward inputs runs in a worker thread."""
        await asyncio.to_thread(self.verify_inputs, result)

    async def lookup(self, raw: Any, identity_key: Any = None) -> dict:
        """``await lookup(raw, identityKey)``: ``{'hit': False}``, or ``{'hit': True, 'job': view}`` from a finished
        job of this key or from its ``cache.json`` (a new cached job, as in Node). Never takes the permit. Raises the
        normalizer's ``ValueError``, ``IdentityError`` when the forward inputs of a hit changed, and ``EACCES`` or
        ``EPERM`` reading the record."""
        request = submitted_request(raw)
        # 0.3.0: without a key, the record stored_identity_for reads (a previous version's success, when current).
        key = _key_of(identity_key) if identity_key is not None else (await self.identities_off_loop(request))[1][1]
        # Batch 3: a job whose run the time limit cut is no hit; a submission computes the key again.
        same = next((job for job in self.jobs.values()
                     if _same(job.key, key) and job.status in DONE and not deadline_flagged(job.result)), None)
        if same is not None:
            await self._verify(same.result)
            return {'hit': True, 'job': {**self.view(same), 'cached': True, 'source': 'local_cache'}}
        cache = await asyncio.to_thread(self.read_cache, key, request)
        if cache is None:
            return {'hit': False}
        await self._verify(cache['result'])
        job = RadiusJob(self.random_uuid(), key, request, cache['result']['status'], 'cached', 1,
                        '已读取相同模型与配置的已有计算记录', self._date(), result=cache['result'],
                        finished_at=cache.get('finished_at', UNDEFINED), cached=True)
        self.jobs[job.id] = job
        while len(self.jobs) > JOB_LIMIT:
            oldest = next((entry for entry in self.jobs.values() if entry is not self.active), None)
            if oldest is None:
                break
            del self.jobs[oldest.id]
        return {'hit': True, 'job': self.view(job)}

    async def submit(self, raw: Any) -> dict:
        """``await submit(raw)``: ``{'job': view}`` (a hit, the running job of this key, or the new job, spawned),
        ``{'busy': True, 'active_job': view}`` while another key runs, ``{'busy': True, 'maintenance': paused}``
        when the permit is held elsewhere or paused (``execution_slot.contended``: another workspace of this
        installation computes), or ``{'busy': True}`` while another submit is in progress. ``raw`` may also be the
        queue's prepared ``{'request', 'key', 'ctx'}``, whose request is normalized again (Node's adapter passes
        the request). Raises ``RadiusJobError('计算服务正在重启')`` after ``dispose``, the normalizer's
        ``ValueError``, a failed record write, or what the installation lock raises (an ``OSError``, or
        ``createBatch``'s ``RecordError`` for a record tree out of the root).

        Batch 3: the run's time limit is the prepared value's ``run`` or, for a raw submission, its
        ``time_limit_seconds`` (``split_submission``); a new job keeps it (``RadiusJob.time_limit``), and the running
        job of the same key keeps its own."""
        if self.disposed:
            raise RadiusJobError('计算服务正在重启')
        if isinstance(raw, dict) and {'request', 'key', 'ctx'} <= raw.keys():
            run = raw.get('run')
            raw = raw['request']
            limit = time_limit_or_none(run.get(TIME_LIMIT_MEMBER)) if isinstance(run, dict) else None
        else:
            raw, run = split_submission(raw)
            limit = run.get(TIME_LIMIT_MEMBER)
        request = submitted_request(raw)
        if self.submitting:
            return {'busy': True}
        self.submitting = True
        release: Optional[Callable[[], None]] = None
        job: Optional[RadiusJob] = None
        try:
            # 0.3.0: the lookup reads stored_identity_for's record; a new job always has the current identity and key.
            (identity, key), (_, stored_key) = await self.identities_off_loop(request)
            # Reading a ready result does not consume compute capacity, even while another job runs.
            stored = await self.lookup(request, {'key': stored_key})
            if stored['hit']:
                return {'job': stored['job']}
            if not _same(stored_key, key):
                # The previous version's record went away meanwhile: the current key's, as before.
                stored = await self.lookup(request, {'key': key})
                if stored['hit']:
                    return {'job': stored['job']}
            if self.disposed:
                raise RadiusJobError('计算服务正在重启')
            if self.active is not None:
                if _same(self.active.key, key):
                    return {'job': self.view(self.active)}
                return {'busy': True, 'active_job': self.view(self.active)}
            release = self.execution_slot.acquire(self)
            if release is None:
                return {'busy': True, 'maintenance': self.execution_slot.paused}
            cache_path = self.store.path('radius', key, 'cache.json')
            id = self.random_uuid()
            batch = await asyncio.to_thread(self.store.create_batch, 'radius', key, id)
            await asyncio.to_thread(self.store.write, nodepath.join(batch, 'request.json'),
                                    {'request': request, 'identity': identity, 'key': key})
            if self.disposed:
                raise RadiusJobError('计算服务正在重启')
            if self.execution_slot.paused:
                return {'busy': True, 'maintenance': True}
            job = RadiusJob(id, key, request, 'queued', 'queued', 0, '等待计算进程启动', self._date(), result=None)
            job.release_execution, job.batch, job.cache_path, job.identity = release, batch, cache_path, identity
            job.time_limit = limit
            # Plan 0005 slice 15: a search on another head never runs in the warm worker. Batch 2: any other search
            # does when serve_searches is on, not only a sweep's (serve_keys), whose worker keeps its idle time.
            sweep = key in self.serve_keys
            job.serve = (sweep or self.serve_searches) and not uses_head_models(request)
            job.serve_idle = self.serve_idle_seconds if sweep else self.search_idle_seconds
            job.done = asyncio.get_running_loop().create_future()
            self.jobs[id] = job
            self.active = job
            release = None
        finally:
            if release is not None:
                release()
            self.submitting = False
        # Spawn only after the previous process has emitted close, never on cancel request. The spawn goes on if
        # the caller is cancelled meanwhile: the job is active and holds the permit, so it must reach its close.
        await asyncio.shield(self.run(job))
        return {'job': self.view(job)}

    def run(self, job: RadiusJob) -> Awaitable[None]:
        """``run(job)``: the job is ``running`` at once; the returned task spawns the worker and settles once it
        is spawned or the spawn failed (a failed spawn finishes the job: ``无法启动Python：<message>``). The close
        decides the status: the stop reason first (``timeout``; ``failed`` after an input error; ``cancelled``),
        then a validated ``completed``/``no_layout`` result of exit status 0, else ``failed``."""
        if self.disposed:
            self.finish(job, 'cancelled', '服务重启，任务未启动')
            settled = asyncio.get_running_loop().create_future()
            settled.set_result(None)
            return settled
        job.status, job.stage, job.message = 'running', 'starting', LOADING
        if job.serve:
            job.serve_reuse = self._claim_serve(job)
            if job.serve_reuse:
                job.message = REUSED
        else:
            # A job of its own worker: the warm one is not needed meanwhile.
            self._retire_serve()
        return asyncio.ensure_future(self._start(job))

    def _personal(self, job: RadiusJob) -> bool:
        """Plan 0005 slice 15: the job searches on a personal head of this workspace's directory."""
        return (self.personal_heads is not None and isinstance(job.request, Mapping)
                and (is_personal(job.request.get('head_id')) or any(is_personal(head) for head in job.request.get('design_head_ids', ()))))

    def _private(self, job: RadiusJob, text: Any) -> Any:
        """``text`` with the workspace written ``workspace:`` for a search on a personal head
        (``personal_heads.private_text``); any other job's text unchanged."""
        return private_text(self.personal_heads, text) if self._personal(job) else text

    def _private_event(self, job: RadiusJob, event: Any) -> Any:
        """An event as stored: for a search on a personal head, its text members through ``private_text``; any
        other job's event itself."""
        if not isinstance(event, dict) or not self._personal(job):
            return event
        return {name: private_text(self.personal_heads, value) for name, value in event.items()}

    async def _head_arguments(self, job: RadiusJob) -> list[str]:
        """The worker's arguments of a search on another head: its script, and ``--head-root P`` for a personal
        head, P resolved again now (``IdentityError(NOT_READY)`` when it is no longer a ready head)."""
        shared = is_shared_search(job.request)
        arguments = ['-u', *launch.target(self.root, SHARED_WORKER_SCRIPT if shared else HEAD_WORKER_SCRIPT)]
        if self._personal(job):
            heads = job.request['design_head_ids'] if shared else [job.request['head_id']]
            for head in filter(is_personal, heads):
                folder = await asyncio.to_thread(self.personal_heads.directory, head)
                arguments += ['--head-root', f'{head}={folder}' if shared else folder]
        return arguments

    async def _start(self, job: RadiusJob) -> None:
        terminal: list[Any] = [None]  # terminalResult

        def on_event(event: dict, _append: Any) -> None:
            kind = event.get('type', UNDEFINED)
            if _same(kind, 'progress') and not job.cancel_reason:
                number = js_number(event.get('progress', UNDEFINED))
                job.progress = max(job.progress, min(0.99, number if js_truthy(number) else 0))
                stage = event.get('stage', UNDEFINED)
                job.stage = _js_string(stage if js_truthy(stage) else 'computing')
                message = event.get('message', UNDEFINED)
                job.message = self._private(job, _js_string(message if js_truthy(message) else '正在计算'))
            elif _same(kind, 'result'):
                terminal[0] = event.get('result', UNDEFINED)
            job.events.append(self._private_event(job, event))

        def on_stop(reason: str) -> None:
            job.cancel_reason, job.status, job.message = reason, 'cancelling', '正在停止计算'

        def on_error(error: WorkerError) -> None:
            job.spawn_error = self._private(job, error.message)

        def on_stderr(text: str) -> None:
            job.stderr = self._private(job, text)

        def on_log(text: str) -> None:
            job.events.append({'type': 'log', 'text': self._private(job, text)})

        script = WORKER_SCRIPT
        python, arguments = self.python, ['-u', *launch.target(self.root, script)]
        if uses_head_models(job.request):
            # Plan 0005 slice 15: the native interpreter runs a search on another head.
            script = SHARED_WORKER_SCRIPT if is_shared_search(job.request) else HEAD_WORKER_SCRIPT
            try:
                python, arguments = self.native_python, await self._head_arguments(job)
            except IdentityError as error:
                self.finish(job, 'failed', _message(error))
                return
        try:
            if job.serve:
                worker: Any = await self._serve_handoff(
                    job, on_event=on_event, on_log=on_log,
                    on_stderr=on_stderr, on_error=on_error, on_stop=on_stop,
                    on_close=lambda code, signal: self._closed(job, code, terminal[0]))
            else:
                worker = await start_worker(
                    python, arguments, cwd=self.root,
                    env=launch.environment(self.root, script, {**os.environ, **WORKER_ENV}),
                    input=worker_input(job.request, job.time_limit), timeout=job_timeout(self.timeout_ms, job.time_limit),
                    max_output_bytes=MAX_OUTPUT_BYTES, on_event=on_event,
                    on_log=on_log, on_stderr=on_stderr,
                    on_error=on_error, on_stop=on_stop,
                    on_close=lambda code, signal: self._closed(job, code, terminal[0]), spawn=self.spawn)
        except Exception as error:  # noqa: BLE001 - Node's catch: any spawn failure fails the job
            self.finish(job, 'failed', f'无法启动Python：{_message(error)}')
            return
        job.worker, job.child = worker, worker.child
        if job.pending_stop is not None:
            worker.stop(job.pending_stop)

    def _closed(self, job: RadiusJob, code: Optional[int], terminal: Any) -> None:
        """``onClose(code)``: the worker and its whole process group have exited."""
        if job.cancel_reason:
            timed = job.cancel_reason == 'timeout'
            status = 'timeout' if timed else 'failed' if job.cancel_reason == 'input_error' else 'cancelled'
            self.finish(job, status, '达到计算时限，任务已停止；未把缺失结果写成0' if timed else '任务已停止')
        elif (code == 0 and js_truthy(terminal)
              and _same_status(_member(terminal, 'status'))):
            try:
                validate_worker_result(terminal, job.request)
                provenance = _member(terminal, 'provenance')
                sources = (UNDEFINED if provenance is None or provenance is UNDEFINED
                           else _member(provenance, 'code_sha256'))
                code_digests = job.identity['code']
                for path, digest in _entries({} if sources is None or sources is UNDEFINED else sources):
                    if not _same(code_digests.get(path, UNDEFINED), digest):
                        raise RadiusResultError('任务排队后科学代码已变化')
            except Exception as error:  # noqa: BLE001 - Node's catch
                self.finish(job, 'failed', f'计算结果校验失败：{_message(error)}')
                return
            job.result = jsjson.pre_encode(terminal)
            status = terminal['status']
            raw_ec = _member(job.request, 'electrode_count')
            expected_count = 64 if raw_ec in (None, UNDEFINED) else int(raw_ec)
            if deadline_flagged(terminal):
                # Batch 3: the time limit cut the search; the view and job.json keep the result, cache.json never.
                self.finish(job, status, DEADLINE_MESSAGE)
                return
            # 0.3.0: a search without a layout either ran out of budget or proved that none exists on the candidate
            # grid (the exact-construction fallback's ``diagnostics.infeasibility_certified``).
            diagnostics = terminal.get('diagnostics') if isinstance(terminal, dict) else None
            proven = isinstance(diagnostics, dict) and diagnostics.get('infeasibility_certified') is True
            self.finish(job, status, '当前配置已计算' if status == 'completed'
                        else f'已证明当前候选网格上不存在{expected_count}点布局' if proven
                        else f'本次搜索预算内未构造出{expected_count}点布局')
        else:
            refusal = self._refusal(job, code)
            if refusal is not None:
                # Plan 0005 slice 15: the head search's refusal, built here from its validated numbers.
                self.finish(job, 'failed', refusal)
                return
            self.finish(job, 'failed', f'Python启动失败：{job.spawn_error}' if job.spawn_error
                        else '计算未成功完成；错误记录已保存，可重新计算')

    def _refusal(self, job: RadiusJob, code: Optional[int]) -> Optional[str]:
        """The message of a head search's refusal: a non-zero exit whose last event is an error line with a code
        of ``REFUSAL_CODES`` that ``refusal_message`` validates; ``None`` otherwise."""
        if code == 0 or job.spawn_error or not is_head_search(job.request) or not job.events:
            return None
        event = job.events[-1]
        if (not isinstance(event, dict) or not _same(event.get('type', UNDEFINED), 'error')
                or event.get('code', UNDEFINED) not in REFUSAL_CODES):
            return None
        return refusal_message(job.request['head_id'], event)

    def finish(self, job: RadiusJob, status: str, message: str) -> Awaitable[None]:
        """``finish(job, status, message)``: Node's synchronous part (status, stage, message, ``finished_at``,
        progress 1 for a result) happens now; the returned task writes ``job.json`` and, for a result, publishes
        ``cache.json``, then clears ``active``, releases the permit, trims ``jobs`` to 100 and calls the
        ``finish_callbacks``. A failed write makes the job ``failed`` with ``计算记录保存失败：<Node's message>``."""
        job.status, job.stage, job.message = status, status, self._private(job, message)
        job.finished_at = self._date()
        job.progress = 1 if status in DONE else job.progress
        # Node builds job.json's value here, before its first await.
        value = {**self.view(job), 'events': job.events, 'stderr': job.stderr}
        if job.serve:
            # Plan 0005 slice 11: only a job of the warm worker says so; it stays warm after a result alone.
            value['worker'] = dict(job.serve_info or {'mode': 'serve', 'reused': False, 'served': 0})
            if job.serve_worker is not None:
                self._after_serve(job.serve_worker, status in DONE and not job.cancel_reason, job.serve_idle)
        return asyncio.ensure_future(self._store(job, status, value))

    def _publish(self, job: RadiusJob) -> Any:
        cache = {'key': job.key, 'request': job.request, 'result': job.result,
                 'result_sha256': jsjson.sha256_pre_encoded(job.result), 'finished_at': job.finished_at}
        return self.store.publish_cache('radius', job.key, cache, lambda: self.read_cache(job.key, job.request))

    async def _store(self, job: RadiusJob, status: str, value: dict) -> None:
        try:
            try:
                await asyncio.to_thread(self.store.write, nodepath.join(job.batch, 'job.json'), value)
                if status in DONE and not deadline_flagged(job.result):
                    # A valid cache.json another workspace published first stays; this job keeps its own result. A
                    # result the time limit cut (batch 3) stays in job.json only.
                    await asyncio.to_thread(self._publish, job)
            except Exception as error:  # noqa: BLE001 - Node's catch
                job.status, job.message, job.result = 'failed', f'计算记录保存失败：{node_message(error)}', None
            finally:
                if self.active is job:
                    self.active = None
                release, job.release_execution = job.release_execution, None
                if release is not None:
                    release()
                # Retain a bounded number of job summaries; durable results stay on disk.
                while len(self.jobs) > JOB_LIMIT:
                    del self.jobs[next(iter(self.jobs))]
            for callback in list(self.finish_callbacks):
                try:
                    callback(job)
                except Exception:  # noqa: BLE001 - a callback never breaks the run path
                    _log.exception('radius finish callback failed')
        finally:
            if job.done is not None and not job.done.done():
                job.done.set_result(None)

    def cancel(self, id: Any, reason: str = 'user') -> bool:
        """``cancel(id, reason)``: ``False`` for an unknown or finished job; else the worker gets ``SIGTERM`` (the
        job is ``cancelling`` until its close) and ``True``."""
        job = self.jobs.get(id) if isinstance(id, str) else None
        if job is None or job.status not in RUNNING:
            return False
        if job.cancel_reason:
            return True
        if job.worker is not None:
            job.worker.stop(reason)
        elif job.status == 'running' and job.batch is not None:
            # Still spawning: stopped as soon as the worker exists, cancelling from now on as in Node.
            job.pending_stop = reason
            job.cancel_reason, job.status, job.message = reason, 'cancelling', '正在停止计算'
        return True

    def dispose(self) -> None:
        """``dispose()``: refuses new submits and stops the running worker (``server_restart``); an idle warm
        worker gets the end of its input and SIGTERM at once."""
        self.disposed = True
        if self.active is not None:
            self.cancel(self.active.id, 'server_restart')
        self._cancel_idle()
        for worker in list(self._serve_workers):
            if not worker.busy:
                worker.kill()

    async def aclose(self) -> None:
        """``dispose()``, then waits until the active job has finished and written its records and every warm
        worker's group has exited (Python: the service's shutdown, so no worker outlives it)."""
        self.dispose()
        job = self.active
        if job is not None and job.done is not None:
            await asyncio.shield(job.done)
        for worker in list(self._serve_workers):
            await worker.wait_closed()

    # --- The warm worker (plan 0005 slice 11) ----------------------------------------------------------------------

    def serve_info(self, job_id: Any) -> Optional[dict]:
        """``{mode: 'serve', reused, served}`` of a job the warm worker computed (the newest 200), else ``None``."""
        info = self._serve_info.get(job_id) if isinstance(job_id, str) else None
        return dict(info) if info is not None else None

    def release_serve(self) -> None:
        """No sweep needs the warm worker any more: an idle one is retired now, a busy one after its job."""
        worker = self._serve
        if worker is None:
            return
        if worker.busy:
            worker.retire_after = True
        else:
            self._retire_serve()

    async def retire_serve(self) -> None:
        """Batch 2: ``release_serve()``, then waits until every warm worker that is not computing has exited, so its
        memory is free (at most ``3 * kill_after`` seconds each: its input is closed, SIGTERM and SIGKILL follow). For
        work outside the permit that counts the machine's memory first, such as a personal head's build."""
        self.release_serve()
        for worker in list(self._serve_workers):
            if not worker.busy:
                await worker.wait_closed()

    def idle_serve_bytes(self) -> int:
        """Batch 2: the memory of the warm workers that are not computing, what ``retire_serve()`` frees: the last
        peak resident memory each reported (``SERVE_RSS_LIMIT`` for one that reported none)."""
        return sum(SERVE_RSS_LIMIT if worker.rss_peak_bytes is None else worker.rss_peak_bytes
                   for worker in self._serve_workers if not worker.busy and not worker.closed)

    def serve_fingerprint(self) -> Optional[str]:
        """What a warm worker must still match: the code identity, the runtime, the data-prior files and the bank
        and admission pointers (raw bytes; a missing file is ``None``); ``None`` when one cannot be read otherwise,
        which never matches."""
        def digest(path: str) -> Optional[str]:
            try:
                return _sha256(read_file(nodepath.join(self.root, path)))
            except OSError as error:
                if getattr(error, 'code', None) == 'ENOENT' or error.errno == errno.ENOENT:
                    return None
                raise

        try:
            return jsjson.sha256_hex({'code': self.get_identity(), 'runtime': self.get_runtime(),
                                      'priors': {path: digest(path) for path in DATA_PRIOR_FILES},
                                      'pointers': {path: digest(path) for path in (BANK_POINTER, ADMISSION_POINTER)}})
        except Exception:  # noqa: BLE001 - an input that cannot be read: a fresh worker reports it
            return None

    def _claim_serve(self, job: RadiusJob) -> bool:
        """Whether ``job`` can take the idle warm worker: it runs, its fingerprint is still the inputs' and it has
        computed with no data prior other than the job's (batch 2: the engine of each prior stays in the process)."""
        worker = self._serve
        if worker is None or not worker.usable or worker.busy or worker.retire_after:
            return False
        fingerprint = self.serve_fingerprint()
        prior = _prior_text(job.request)
        if (fingerprint is None or fingerprint != worker.fingerprint
                or (prior is not None and worker.data_prior is not None and prior != worker.data_prior)):
            self._retire_serve()
            return False
        self._cancel_idle()
        return True

    async def _serve_handoff(self, job: RadiusJob, **callbacks: Any) -> Any:
        """The job's request handed to the warm worker, a fresh one spawned first unless ``run`` claimed it."""
        worker = self._serve if job.serve_reuse else None
        if worker is None or not worker.usable or worker.busy:
            self._retire_serve()
            fingerprint = self.serve_fingerprint()
            worker = await start_serve(
                self.python, ['-u', *launch.target(self.root, WORKER_SCRIPT), SERVE_ARGUMENT], cwd=self.root,
                env=launch.environment(self.root, WORKER_SCRIPT, {**os.environ, **WORKER_ENV}),
                kill_after=self.kill_after, spawn=self.spawn,
                on_exit=self._serve_exited)
            worker.fingerprint = fingerprint
            self._serve_workers.add(worker)
            self._serve = worker
        prior = _prior_text(job.request)
        if prior is not None:
            worker.data_prior = prior
        handle = worker.request(worker_input(job.request, job.time_limit),
                                timeout=job_timeout(self.timeout_ms, job.time_limit),
                                max_output_bytes=MAX_OUTPUT_BYTES, **callbacks)
        job.serve_worker = worker
        job.serve_info = {'mode': 'serve', 'reused': handle.ordinal > 1, 'served': handle.ordinal}
        self._serve_info[job.id] = job.serve_info
        while len(self._serve_info) > SERVE_INFO_LIMIT:
            del self._serve_info[next(iter(self._serve_info))]
        return handle

    def _available_memory(self) -> Optional[int]:
        """Known free bytes reported by ``execution_slot.memory``, or ``None`` when unconfigured or non-integer."""
        reader = self.execution_slot.memory
        if reader is None:
            return None
        value = reader()
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def _effective_idle(self, idle: float) -> float:
        """A warm worker waits ``idle`` seconds for the next job, at most ``high_water_idle_seconds`` when the known
        positive free memory is below ``SERVE_PRESSURE_MEMORY_BYTES``; its own size does not shorten the wait."""
        available = self._available_memory()
        if available is not None and 0 < available < SERVE_PRESSURE_MEMORY_BYTES:
            return min(idle, self.high_water_idle_seconds)
        return idle

    def _after_serve(self, worker: ServeWorker, keep: bool, idle: float) -> None:
        """A warm worker's job has ended: it waits ``idle`` seconds for the next one, or is retired."""
        exhausted = ((worker.rss_peak_bytes is not None and worker.rss_peak_bytes > SERVE_RSS_LIMIT)
                     or worker.served >= SERVE_REQUEST_LIMIT)
        if (not keep or exhausted or worker.retire_after or self.disposed or worker is not self._serve
                or not worker.usable or worker.busy):
            if worker is self._serve:
                self._retire_serve()
            elif not worker.busy:
                worker.retire()
            return
        self._cancel_idle()
        loop = asyncio.get_running_loop()
        self._serve_idle = loop.call_later(self._effective_idle(idle), self._idle_expired, worker)
        self._serve_watch = loop.call_later(SERVE_WATCH_SECONDS, self._watch, worker)

    def _idle_expired(self, worker: ServeWorker) -> None:
        self._serve_idle = None
        if worker is self._serve and not worker.busy:
            self._retire_serve()

    def _watch(self, worker: ServeWorker) -> None:
        """Batch 2: an idle warm worker gives the machine up once another kind of job holds the permit (a coordinate
        evaluation, an edit, a signal simulation), the slot is paused or ``memory_wanted()`` (a personal head's build
        runs); else it looks again later. The permit this service holds itself (``submitting``, ``active``) does not
        count. With lane slots (``slot.lane_slots``) the other kinds compute in the other lane, and the worker gives
        the machine up while that lane computes (here or in another workspace) and memory is short
        (``ExecutionSlot.memory_short``). Tier A2: an idle heavy non-sweep worker also retires proactively when known
        positive free memory drops below ``SERVE_PRESSURE_MEMORY_BYTES``."""
        self._serve_watch = None
        if worker is not self._serve or worker.busy:
            return
        slot = self.execution_slot
        partner = slot.partner
        available = self._available_memory()
        heavy_pressure = (not self.serve_keys and _heavy_serve_worker(worker)
                          and available is not None and 0 < available < SERVE_PRESSURE_MEMORY_BYTES)
        if (slot.paused or (slot.busy and self.active is None and not self.submitting)
                or (partner is not None and partner.computing() and slot.memory_short())
                or (self.memory_wanted is not None and self.memory_wanted())
                or heavy_pressure):
            self._retire_serve()
            return
        self._serve_watch = asyncio.get_running_loop().call_later(SERVE_WATCH_SECONDS, self._watch, worker)

    def _cancel_idle(self) -> None:
        for timer in (self._serve_idle, self._serve_watch):
            if timer is not None:
                timer.cancel()
        self._serve_idle = self._serve_watch = None

    def _retire_serve(self) -> None:
        worker, self._serve = self._serve, None
        self._cancel_idle()
        if worker is not None and not worker.closed:
            worker.retire()

    def _serve_exited(self, worker: ServeWorker) -> None:
        self._serve_workers.discard(worker)
        if worker is self._serve:
            self._serve = None
            self._cancel_idle()


def _same_status(status: Any) -> bool:
    """``['completed', 'no_layout'].includes(status)``."""
    return isinstance(status, str) and status in DONE


def _heavy_serve_worker(worker: ServeWorker) -> bool:
    """Whether ``worker`` retains a second ``data_prior`` engine or high resident memory (>= ``SERVE_HIGH_RSS_BYTES``)."""
    return worker.data_prior is not None or ((worker.rss_peak_bytes or 0) >= SERVE_HIGH_RSS_BYTES)


def _prior_text(request: Any) -> Optional[str]:
    """``JSON.stringify`` of a request's data prior, ``None`` for the area prior (batch 2: the prior whose engine a
    warm worker builds)."""
    prior = _member(request, 'data_prior') if isinstance(request, Mapping) else None
    return jsjson.stringify(prior) if js_truthy(prior) else None
