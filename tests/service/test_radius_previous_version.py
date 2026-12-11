"""0.3.0's exact-construction fallback through the Python service.

- The previous search versions' successes (``jobs.radius.PREVIOUS_SEARCH``: 9, then 8): a lookup, a submission, the
  queue's adapter, a sweep's expansion and the library's ``compatible`` read a valid, uncut, successful record of a
  previous version under its own key (``RadiusCache.stored_identity_for``, ``record_is_current``) while no valid
  record of the current key exists, without a worker and without writing, 9's before 8's; a previous record without a
  layout (a 9 proof whose deadline went unflagged included), cut by the time limit, damaged, of another version or
  digest, or of one version under the other's key never answers, and the request is computed under the current key;
  another request, another code file, other forward inputs or another search module never read one.
- ``PREVIOUS_SEARCH`` names the search modules of commits 2152d0c and 32203ad and the one in this tree.
- The surface mask: rewritten in place behind an unchanged admission pointer, it refuses the hit of an 8, a 9 and a
  current record alike (and the library marks them incompatible), and its original bytes make them hits again; the
  input check reads it for 3, 8, 9 and 10, and every version a lookup reads is one of them.
- A result without a layout says whether the search proved that none exists on the candidate grid; the job's message
  says so.
- Real Ernie searches (scientific data bundle): the fallback stopped by the run's deadline in the one-request and the
  serving worker, before it found a layout and after, gives a cut result that the service keeps in ``job.json`` and
  never publishes; the same request without a deadline completes through the fallback and is published. At the 30 s
  limit, a deadline passed in the last spacing-table block or the last short depth-first stretch of a request the
  fallback proves infeasible gives a cut ``no_layout`` without a proof, never published or found by a lookup.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import types

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs.identity import IdentityError, request_key  # noqa: E402
from eeglayoutlab.jobs.integrity import MASK_CHECKED_VERSIONS, InputIntegrity  # noqa: E402
from eeglayoutlab.jobs.kinds import DEADLINE_MESSAGE, deadline_flagged, local_compute_adapter  # noqa: E402
from eeglayoutlab.jobs.library import Library  # noqa: E402
from eeglayoutlab.jobs.radius import (  # noqa: E402
    PREVIOUS_SEARCH, SEARCH_CODE, RadiusCache, code_identity, normalize_request, previous_success, previous_version,
    submitted_request,
)
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.radius_sweep import expand, normalize_sweep  # noqa: E402
from eeglayoutlab.server.radius_sweeps import SweepService  # noqa: E402

from .library_support import radius_result, write, write_cache  # noqa: E402
from .radius_support import OTHER, REQUEST, Spawner, code_root, make_jobs, result_for, until  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
V8 = 'strict-radius-local/8-work-budget'
V9 = 'strict-radius-local/9-exact-construction-fallback'
V10 = 'strict-radius-local/10-final-deadline-check'
V11 = 'strict-radius-local/11-field-objective'
CURRENT_VERSION = 'strict-radius-local/12-shared-spacing'
# Stand-in search-module digests of the previous versions on a code root.
DIGESTS = {V10: hashlib.sha256(b'search module 10').hexdigest(), V9: hashlib.sha256(b'search module 9').hexdigest(),
           V8: hashlib.sha256(b'search module 8').hexdigest()}
FINISHED = '2026-11-30T12:00:00Z'
MASK = 'data/admission.npz'  # library_support.forward_inputs' surface mask


def run(coroutine):
    return asyncio.run(coroutine)


def cache_file(root: Path, key: str) -> Path:
    return root / 'results/v2/local_app_jobs' / key / 'cache.json'


def compat_jobs(root: Path, spawner=None, **options):
    """``RadiusJobs`` on a code root whose search module is the supported current one (results of this tree's
    version), 9 and 8 its previous versions, with the input check on."""
    provenance = {**code_root(root), 'algorithm_version': CURRENT_VERSION}
    code = provenance['code_sha256']
    inputs = InputIntegrity(str(root))
    jobs = make_jobs(root, spawner if spawner is not None else Spawner(), get_identity=lambda: code_identity(str(root)),
                     verify_inputs=lambda result: inputs.verify(result['provenance']), **options)
    jobs.previous_search = {'current_sha256': code[SEARCH_CODE],
                            'versions': tuple({'algorithm_version': name, 'sha256': digest}
                                              for name, digest in DIGESTS.items())}
    return jobs, provenance


def old_provenance(provenance: dict, version: str = V8, **members) -> dict:
    return {**provenance, 'algorithm_version': version,
            'code_sha256': {**provenance['code_sha256'], SEARCH_CODE: DIGESTS[version]}, **members}


def old_key(jobs, request: dict, version: str = V8) -> str:
    """The key ``version`` gave ``request`` (``previous_identities_for``)."""
    return next(pair[1] for entry, pair in jobs.previous_identities_for(normalize_request(request))
                if entry['algorithm_version'] == version)


def write_old(root: Path, jobs, provenance: dict, request: dict = REQUEST, status: str = 'completed',
              version: str = V8) -> tuple[str, Path, bytes]:
    """A record of ``version`` for ``request`` under the key that version gave it; returns the key, file, bytes."""
    canonical = normalize_request(request)
    key = old_key(jobs, canonical, version)
    file = write_cache(root, key, canonical, radius_result(canonical, old_provenance(provenance, version),
                                                           status=status), FINISHED)
    return key, file, file.read_bytes()


def current_result(provenance: dict, request: dict = REQUEST) -> dict:
    return radius_result(request, provenance)


# --- The previous versions' successes ---------------------------------------------------------------------------

def test_previous_search_names_the_verified_commits_and_this_tree():
    module = ROOT / SEARCH_CODE
    assert PREVIOUS_SEARCH['current_sha256'] == hashlib.sha256(module.read_bytes()).hexdigest()
    # The search itself, with its version, left this file for its own module; the file's digest still names a version.
    assert f'ALGORITHM_VERSION = "{CURRENT_VERSION}"' in (ROOT / 'src/compact_eeg/search/local_radius.py').read_text()
    assert 'ALGORITHM_VERSION = ' not in module.read_text()
    assert [entry['algorithm_version'] for entry in PREVIOUS_SEARCH['versions']] == [V11, V10, V9, V8]
    assert PREVIOUS_SEARCH['versions'][0]['supports_field'] is True
    for section in ('base_code', 'head_code'):
        for path, (current, _) in PREVIOUS_SEARCH[section].items():
            assert current == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    # The modules that were part of the search module in every previous version, pinned like it.
    assert list(PREVIOUS_SEARCH['added_code']) == [
        'src/compact_eeg/geometry/__init__.py', 'src/compact_eeg/geometry/radius_domain.py',
        'src/compact_eeg/scoring.py', 'src/compact_eeg/search/__init__.py', 'src/compact_eeg/search/local_radius.py',
        'src/compact_eeg/workflows/__init__.py', 'src/compact_eeg/workflows/radius_search.py']
    for path, current in PREVIOUS_SEARCH['added_code'].items():
        assert current == hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), path
    # Every version a lookup reads has its surface mask checked (InputIntegrity.verify).
    assert {CURRENT_VERSION, V11, V10, V9, V8} <= set(MASK_CHECKED_VERSIONS)
    for commit, entry in zip(('0ed9d3d', '2152d0c', '32203ad'), PREVIOUS_SEARCH['versions'][1:]):
        try:
            old = subprocess.run(['git', 'show', f'{commit}:{SEARCH_CODE}'], cwd=ROOT, capture_output=True,
                                 check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            pytest.skip(f'commit {commit} is not in this tree')
        assert hashlib.sha256(old).hexdigest() == entry['sha256']
        assert f'ALGORITHM_VERSION = "{entry["algorithm_version"]}"'.encode() in old


@pytest.mark.parametrize('version', [V10, V9, V8])
def test_an_old_success_is_read_under_its_own_key_without_a_worker(tmp_path, version):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        request = submitted_request(REQUEST)
        current = jobs.identity_for(request)[1]
        key, file, before = write_old(tmp_path, jobs, provenance, version=version)
        assert key != current and jobs.stored_identity_for(request)[1] == key
        stored = jsjson.parse(before.decode())
        hit = await jobs.lookup(REQUEST)
        assert hit['hit'] is True and hit['job']['key'] == key and hit['job']['cached'] is True
        assert hit['job']['result'] == stored['result'] and hit['job']['finished_at'] == FINISHED
        submitted = await jobs.submit(REQUEST)
        assert submitted['job']['cached'] is True and submitted['job']['key'] == key and spawner.children == []
        assert file.read_bytes() == before and not cache_file(tmp_path, current).exists()
        jobs.dispose()
    run(scenario())


# The radius worker's modules as every previous version listed them (jobs.identity.RADIUS_WORKER_CODE before the
# domain, the scoring rules and the workflow left the search module), in the order their keys were made with.
THEN_WORKER_CODE = tuple('src/compact_eeg/' + name for name in (
    '__init__.py', 'area_budget_study.py', 'artifacts.py', 'fixed64_geometry.py', 'inverse_pilot.py',
    'layout_search_metrics.py', 'local_radius_compute.py', 'metrics.py', 'multiregion_geometry.py',
    'multiregion_search.py', 'noise_models.py', 'packing_pilot.py', 'protocol.py', 'prototype_localization.py',
    'surface.py', 'surface_admissibility.py'))


def test_the_identities_built_for_versions_8_to_11_name_the_worker_as_it_is_now_not_as_it_was(tmp_path):
    """Phase 4, slice 3: the radius worker is a module of ``eeglayoutlab.workers``; versions 8 to 11 hashed it as
    ``scripts/run_local_radius_compute.py``, the first file of their identity. A renamed file cannot be put back
    (the rule written at ``PREVIOUS_SEARCH``), so the identity this tree builds for a previous version has the
    module's name there and is not the identity that version had: on a real root its records are no longer found
    and are computed again. The reuse stays exact between trees that name their files alike, which the other tests
    of this file build."""
    from eeglayoutlab.jobs.radius import CODE_FILES

    then, now = 'scripts/run_local_radius_compute.py', 'src/eeglayoutlab/workers/run_local_radius_compute.py'
    assert CODE_FILES[0] == now
    jobs, _ = compat_jobs(tmp_path)
    previous = jobs.previous_identities_for(submitted_request(REQUEST))
    assert [entry['algorithm_version'] for entry, _ in previous] == list(DIGESTS)
    for _, (identity, key) in previous:
        assert list(identity['code'])[0] == now and then not in identity['code']
        # With the name of then in its place, and nothing else changed, the key is another one.
        as_then = {**identity, 'code': {then if path == now else path: digest for path, digest in identity['code'].items()}}
        assert list(as_then['code'])[0] == then and request_key(submitted_request(REQUEST), as_then) != key


def test_a_previous_identity_leaves_out_the_modules_no_previous_version_had(tmp_path):
    """The domain, the scoring rules, the search and the request-to-result workflow were one module in every
    previous version (``PREVIOUS_SEARCH['added_code']``). A previous version's identity lists the modules of then,
    file for file and in its order; a data prior adds the workflow package where it added it then, after the worker's
    code; an old record under that key is read; and an edit to a module that left the search module ends the reuse,
    as an edit to the search module does. The first files are the service's ``CODE_FILES`` of now, whose worker is
    not the file of then (the next test)."""
    from eeglayoutlab.jobs.identity import DATA_PRIOR_FILES, RADIUS_PRIOR_CODE, RADIUS_WORKER_CODE
    from eeglayoutlab.jobs.radius import CODE_FILES

    from .library_support import RADIUS_REQUESTS

    added = tuple(PREVIOUS_SEARCH['added_code'])
    assert set(RADIUS_WORKER_CODE) - set(added) == set(THEN_WORKER_CODE) and len(RADIUS_WORKER_CODE) == 23

    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        code = code_identity(str(tmp_path))
        table = {**jobs.previous_search, 'added_code': {path: code[path] for path in added}}
        jobs.previous_search = table
        for raw, prior in ((REQUEST, ()), (RADIUS_REQUESTS['prior'], RADIUS_PRIOR_CODE)):
            request = submitted_request(raw)
            assert set(added) <= set(jobs.identity_for(request)[0]['code'])
            previous = jobs.previous_identities_for(request)
            assert [entry['algorithm_version'] for entry, _ in previous] == list(DIGESTS)
            for entry, (identity, key) in previous:
                # The modules of then: the worker's sixteen and, with a data prior, the workflow package after.
                assert list(identity['code']) == [*CODE_FILES, *THEN_WORKER_CODE, *prior]
                assert identity['code'][SEARCH_CODE] == entry['sha256']
                assert all(identity['code'][path] == code[path] for path in identity['code'] if path != SEARCH_CODE
                           and path not in DATA_PRIOR_FILES)
                assert key == jsjson.sha256_hex({'request': request, 'identity': identity})
        key, file, before = write_old(tmp_path, jobs, provenance, version=V10)
        hit = await jobs.lookup(REQUEST)
        assert hit['hit'] is True and hit['job']['key'] == key and file.read_bytes() == before and spawner.children == []
        # A module that left the search module, edited: no previous version answers any more.
        for path in added:
            jobs.previous_search = {**table, 'added_code': {**table['added_code'], path: '0' * 64}}
            assert jobs.previous_identities_for(submitted_request(REQUEST)) == []
        jobs.previous_search = table
        assert len(jobs.previous_identities_for(submitted_request(REQUEST))) == len(DIGESTS)
        jobs.dispose()
    run(scenario())


def _digest(root, path: str) -> str:
    return hashlib.sha256((Path(root) / path).read_bytes()).hexdigest()


def test_a_version_named_by_its_own_search_module_is_read_after_the_search_changes(tmp_path):
    """The rule for the version after 12. Since 12 the search is a module of its own, so the next change of the
    search leaves the digest that named 8 to 11 (``SEARCH_CODE``) as it is. An entry with ``named_by`` names such a
    version by its search module's digest of then, lists the other identity files changed since with this tree's
    digest and the version's (``code``) and the files added since (``without``). The identity it rebuilds is the one
    of then, file for file and in its order, for a plain request and for one with a data prior; a file of another
    kind of request in the entry disturbs neither. A record of the version is read under its own key, without a
    worker, with its bytes. An entry that leaves out a changed or an added file gives another key; a listed file
    edited again ends the entry's answers for the requests that have it."""
    from eeglayoutlab.jobs.identity import DATA_PRIOR_FILES
    from eeglayoutlab.jobs.radius import SEARCH_MODULE

    from .library_support import RADIUS_REQUESTS

    scoring, prior_file = 'src/compact_eeg/scoring.py', DATA_PRIOR_FILES[0]
    head_file, added = 'src/compact_eeg/workflows/head_search.py', 'src/compact_eeg/a_later_module.py'

    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        requests = {'plain': submitted_request(REQUEST), 'prior': submitted_request(RADIUS_REQUESTS['prior'])}
        then = code_identity(str(tmp_path))
        before = {name: jobs.identity_for(request) for name, request in requests.items()}
        assert prior_file in before['prior'][0]['code'] and prior_file not in then  # a file the identity takes from the tree
        assert prior_file not in before['plain'][0]['code']
        prior_then = _digest(tmp_path, prior_file)
        canonical = normalize_request(REQUEST)
        file = write_cache(tmp_path, before['plain'][1], canonical, radius_result(canonical, provenance), FINISHED)
        bytes_then = file.read_bytes()
        stored = jsjson.parse(bytes_then.decode())['result']
        assert stored['provenance']['algorithm_version'] == CURRENT_VERSION
        assert stored['provenance']['code_sha256'][SEARCH_MODULE] == then[SEARCH_MODULE]

        # The next version: the search module, a worker module and a data-prior file change, and the worker's code
        # has one more module. The file that named 8 to 11 does not change.
        (tmp_path / SEARCH_MODULE).write_bytes(b'the search of the next version')
        (tmp_path / scoring).write_bytes(b'the scoring rules of the next version')
        (tmp_path / prior_file).write_bytes(b'the data prior of the next version')
        (tmp_path / added).write_bytes(b'a module the next version adds')
        jobs.get_identity = lambda: {**code_identity(str(tmp_path)), added: _digest(tmp_path, added)}
        now = jobs.get_identity()
        assert now[SEARCH_CODE] == then[SEARCH_CODE] and now[SEARCH_MODULE] != then[SEARCH_MODULE]
        current = jobs.identity_for(requests['plain'])[1]
        assert current != before['plain'][1] and (await jobs.lookup(REQUEST))['hit'] is False  # 8 to 11 do not find it
        older = jobs.previous_search['versions']
        entry = {'algorithm_version': CURRENT_VERSION, 'named_by': SEARCH_MODULE, 'sha256': then[SEARCH_MODULE],
                 'code': {scoring: (now[scoring], then[scoring]),
                          prior_file: (_digest(tmp_path, prior_file), prior_then),
                          head_file: ('0' * 64, '1' * 64)},  # a head search's file: no part of these two requests
                 'without': (added,), 'supports_field': True, 'supports_shared': True}
        table = {'current_sha256': now[SEARCH_CODE], 'versions': (entry, *older)}
        jobs.previous_search = table
        for name, request in requests.items():
            previous = jobs.previous_identities_for(request)
            assert [found['algorithm_version'] for found, _ in previous] == [CURRENT_VERSION, *DIGESTS], name
            assert previous[0][1] == before[name], name  # the identity of then and its key
            assert list(previous[0][1][0]['code']) == list(before[name][0]['code']), name  # file for file, in order
        hit = await jobs.lookup(REQUEST)
        assert hit['hit'] is True and hit['job']['key'] == before['plain'][1] and hit['job']['cached'] is True
        assert hit['job']['result'] == stored and spawner.children == []
        assert file.read_bytes() == bytes_then and not cache_file(tmp_path, current).exists()
        assert previous_version(stored, table) == then[SEARCH_MODULE] and previous_success(stored, table, entry)
        assert not previous_success(stored, table, older[0])
        # Named by the file that named 8 to 11, the record is not one of this version: that file's digest is another.
        unnamed = {key: value for key, value in entry.items() if key != 'named_by'}
        assert previous_version(stored, {**table, 'versions': (unnamed,)}) is None

        def first_keys(changed_entry):
            jobs.previous_search = {**table, 'versions': (changed_entry, *older)}
            return {name: [pair[1] for found, pair in jobs.previous_identities_for(request)
                           if found['algorithm_version'] == CURRENT_VERSION] for name, request in requests.items()}

        good = {name: [pair[1]] for name, pair in before.items()}
        assert first_keys(entry) == good
        # A changed worker module or an added one left out: no request has the key of then.
        for incomplete in ({**entry, 'code': {path: pair for path, pair in entry['code'].items() if path != scoring}},
                           {**entry, 'without': ()}):
            keys = first_keys(incomplete)
            assert all(len(keys[name]) == 1 and keys[name] != good[name] for name in requests), incomplete
        # The data-prior file left out: the plain request keeps its key, the one with a prior does not.
        keys = first_keys({**entry, 'code': {path: pair for path, pair in entry['code'].items() if path != prior_file}})
        assert keys['plain'] == good['plain'] and keys['prior'] != good['prior']
        jobs.previous_search = {**table, 'versions': ({**entry, 'code': {}}, *older)}
        assert (await jobs.lookup(REQUEST))['hit'] is False

        # The field objective and the joint search are answered by a version that had them, and only by it.
        jobs.previous_search = table
        field = submitted_request({**REQUEST, 'objective_mode': 'field'})
        assert [found['algorithm_version'] for found, _ in jobs.previous_identities_for(field)] == [CURRENT_VERSION]
        jobs.previous_search = {**table, 'versions': ({**entry, 'supports_field': False}, *older)}
        assert jobs.previous_identities_for(field) == []

        # A listed file edited again: the entry is not for this tree any more, for the requests that have the file.
        (tmp_path / prior_file).write_bytes(b'the data prior, edited again')
        assert first_keys(entry) == {'plain': good['plain'], 'prior': []}
        (tmp_path / scoring).write_bytes(b'the scoring rules, edited again')
        assert first_keys(entry) == {'plain': [], 'prior': []}
        jobs.previous_search = table
        assert [found['algorithm_version'] for found, _ in jobs.previous_identities_for(requests['plain'])] == list(DIGESTS)
        jobs.dispose()
    run(scenario())


def test_a_named_version_rebuilds_head_and_joint_identities_from_their_own_files(tmp_path):
    """A head search and a joint search take files into their identity from the tree (the head workflow, the joint
    workflow and its worker), after the code table. The entry lists those that changed; each request gets back the
    ones it has, in their place, and its key of then. A joint search is answered only with ``supports_shared``, and
    a listed file edited again ends the answers of the requests that have it and of no other."""
    from eeglayoutlab.jobs.head_search import SHARED_WORKFLOW
    from eeglayoutlab.jobs.radius import SEARCH_MODULE

    from .test_head_search_identity import head_cache, head_search_root
    from .test_head_search_jobs import K64
    from .test_personal_head_identity import PERSONAL

    root, workspace = head_search_root(tmp_path)
    for name in SHARED_WORKFLOW:
        path = Path(root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('joint search code')
    cache = head_cache(root, workspace)
    requests = {'head': {**K64, 'head_id': 'ixi002'},
                'joint': {**K64, 'objective_mode': 'field', 'min_spacing_mm': 3.85, 'design_head_ids': ['ixi002', PERSONAL]}}
    then = code_identity(root)
    before = {name: cache.identity_for(request) for name, request in requests.items()}
    head_file, joint_file = 'src/compact_eeg/workflows/head_search.py', SHARED_WORKFLOW[0]
    assert head_file in before['head'][0]['code'] and head_file not in then
    assert joint_file in before['joint'][0]['code'] and joint_file not in before['head'][0]['code'] and joint_file not in then
    files_then = {path: _digest(root, path) for path in (head_file, joint_file)}

    # The next version: the search module and both workflow files.
    for path in (SEARCH_MODULE, head_file, joint_file):
        (Path(root) / path).write_bytes(f'{path} of the next version'.encode())
    now = code_identity(root)
    assert all(cache.identity_for(request)[1] != before[name][1] for name, request in requests.items())
    entry = {'algorithm_version': CURRENT_VERSION, 'named_by': SEARCH_MODULE, 'sha256': then[SEARCH_MODULE],
             'code': {path: (_digest(root, path), files_then[path]) for path in (head_file, joint_file)},
             'supports_field': True, 'supports_shared': True}
    table = {'current_sha256': now[SEARCH_CODE], 'versions': (entry,)}

    def answers(changed_entry=entry):
        cache.previous_search = {**table, 'versions': (changed_entry,)}
        return {name: [pair for _, pair in cache.previous_identities_for(request)] for name, request in requests.items()}

    good = {name: [pair] for name, pair in before.items()}
    assert answers() == good
    for name, request in requests.items():
        (identity, key), = answers()[name]
        assert list(identity['code']) == list(before[name][0]['code']), name
        assert key == jsjson.sha256_hex({'request': request, 'identity': identity}), name
    assert answers({**entry, 'supports_shared': False}) == {'head': good['head'], 'joint': []}
    # A changed file left out: the requests that have it get another key.
    left_out = answers({**entry, 'code': {head_file: entry['code'][head_file]}})
    assert left_out['head'] == good['head'] and len(left_out['joint']) == 1 and left_out['joint'] != good['joint']
    # The joint workflow edited again: the joint search is not answered, the head search is.
    (Path(root) / joint_file).write_bytes(b'the joint workflow, edited again')
    assert answers() == {'head': good['head'], 'joint': []}
    (Path(root) / head_file).write_bytes(b'the head workflow, edited again')
    assert answers() == {'head': [], 'joint': []}


def test_field_objective_has_no_previous_search_cache_key(tmp_path):
    jobs, _ = compat_jobs(tmp_path)
    request = submitted_request({**REQUEST, 'objective_mode': 'field'})
    assert jobs.previous_identities_for(request) == []
    assert jobs.stored_identity_for(request) == jobs.identity_for(request)


@pytest.mark.parametrize('version', [V9, V8])
@pytest.mark.parametrize('variant', ['no_layout', 'unflagged_proof', 'deadline', 'damaged', 'unparsable',
                                     'other_version', 'other_digest', 'older_version', 'other_versions_record'])
def test_an_old_record_without_a_valid_success_never_answers(tmp_path, variant, version):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        request = submitted_request(REQUEST)
        current = jobs.identity_for(request)[1]
        old = old_provenance(provenance, version)
        key = old_key(jobs, request, version)
        if variant == 'no_layout':
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, old, status='no_layout'), FINISHED)
        elif variant == 'unflagged_proof':
            # 9's proof when a deadline passed in the fallback's last stretch: certified, the deadline unflagged.
            proof = {**radius_result(REQUEST, old, status='no_layout'), 'diagnostics': {
                'infeasibility_certified': True, 'search_stop': {'deadline_reached': False},
                'exact_fallback': {'result': 'proven_infeasible', 'stopped_by': None}}}
            file = write_cache(tmp_path, key, request, proof, FINISHED)
        elif variant == 'deadline':
            cut = {**radius_result(REQUEST, old), 'diagnostics': {'search_stop': {'deadline_reached': True}}}
            file = write_cache(tmp_path, key, request, cut, FINISHED)
        elif variant == 'damaged':
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, old), FINISHED, result_sha256='0' * 64)
        elif variant == 'unparsable':
            file = cache_file(tmp_path, key)
            file.parent.mkdir(parents=True)
            file.write_text('{"key":')
        elif variant == 'other_version':
            other = {**old, 'algorithm_version': 'strict-radius-local/7-variable-count'}
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, other), FINISHED)
        elif variant == 'other_digest':
            # The version string of the previous version under another module digest is not that version.
            other = {**old, 'code_sha256': {**old['code_sha256'], SEARCH_CODE: '1' * 64}}
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, other), FINISHED)
        elif variant == 'other_versions_record':
            # The other supported version's success under this version's key is neither version's record.
            other = old_provenance(provenance, V8 if version == V9 else V9)
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, other), FINISHED)
        else:
            file = write_cache(tmp_path, key, request, radius_result(REQUEST, {**provenance}), FINISHED)
        before = file.read_bytes()
        assert jobs.stored_identity_for(request)[1] == current
        assert await jobs.lookup(REQUEST) == {'hit': False}
        submitted = await jobs.submit(REQUEST)
        assert submitted['job']['key'] == current and len(spawner.children) == 1
        spawner.children[0].complete(current_result(provenance))
        await until(lambda: jobs.active is None)
        assert jobs.jobs[submitted['job']['id']].status == 'completed'
        assert cache_file(tmp_path, current).exists() and file.read_bytes() == before
        again = await jobs.lookup(REQUEST)
        assert again['hit'] is True and again['job']['key'] == current
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('version', [V9, V8])
def test_another_request_code_file_or_input_never_reads_an_old_record(tmp_path, version):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        _, file, before = write_old(tmp_path, jobs, provenance, version=version)
        for raw in (OTHER, {**REQUEST, 'min_spacing_mm': 8}, {**REQUEST, 'electrode_count': 16},
                    {**REQUEST, 'seed_index': 1}, {**REQUEST, 'mask_codes': ['PL', 'AR']}):
            assert await jobs.lookup(raw) == {'hit': False}, raw
        # Other forward inputs: the hit's input check refuses the record, as for a current one.
        bank = tmp_path / provenance['bank_path']
        saved = bank.read_bytes()
        bank.write_bytes(b'another bank')
        with pytest.raises(IdentityError):
            await jobs.lookup(REQUEST)
        bank.write_bytes(saved)
        assert (await jobs.lookup(REQUEST))['hit'] is True
        # Another code file than the search module: both keys move, so the old record is not this request's.
        write(tmp_path, 'configs/single_head_optimization.json', '{"changed": true}')
        assert await jobs.lookup(REQUEST) == {'hit': False}
        assert file.read_bytes() == before and spawner.children == []
        jobs.dispose()
    run(scenario())


def test_only_the_supported_search_module_reads_an_old_record(tmp_path):
    jobs, provenance = compat_jobs(tmp_path)
    request = submitted_request(REQUEST)
    key, _, _ = write_old(tmp_path, jobs, provenance)
    assert jobs.stored_identity_for(request)[1] == key
    supported = dict(jobs.previous_search)
    jobs.previous_search = {**supported, 'current_sha256': '2' * 64}  # a later edit of the search module
    assert jobs.previous_identities_for(request) == []
    assert jobs.stored_identity_for(request) == jobs.identity_for(request)
    jobs.previous_search = None
    assert jobs.stored_identity_for(request) == jobs.identity_for(request)
    jobs.dispose()


@pytest.mark.parametrize('version', [V9, V8])
def test_a_valid_current_record_is_read_before_an_old_one(tmp_path, version):
    async def scenario():
        jobs, provenance = compat_jobs(tmp_path)
        request = submitted_request(REQUEST)
        key, _, _ = write_old(tmp_path, jobs, provenance, version=version)
        current = jobs.identity_for(request)[1]
        write_cache(tmp_path, current, request, current_result(provenance), '2026-12-01T00:00:00Z')
        assert jobs.stored_identity_for(request)[1] == current
        hit = await jobs.lookup(REQUEST)
        assert hit['job']['key'] == current and hit['job']['finished_at'] == '2026-12-01T00:00:00Z'
        assert not jobs.record_is_current(key, request) and jobs.record_is_current(current, request)
        jobs.dispose()
    run(scenario())


def test_a_9_success_is_read_before_an_8_one(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        request = submitted_request(REQUEST)
        key8, file8, before8 = write_old(tmp_path, jobs, provenance, version=V8)
        key9, file9, before9 = write_old(tmp_path, jobs, provenance, version=V9)
        assert jobs.stored_identity_for(request)[1] == key9
        assert (await jobs.lookup(REQUEST))['job']['key'] == key9
        library = Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs)
        rows = {row['id']: row for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows[key9]['compatible'] is True and rows[key8]['compatible'] is False
        # 9's record damaged: 8's success answers, and the library follows.
        file9.write_text('{"key":')
        jobs.jobs.clear()
        assert jobs.stored_identity_for(request)[1] == key8
        assert (await jobs.lookup(REQUEST))['job']['key'] == key8
        rows = {row['id']: row for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows[key8]['compatible'] is True and key9 not in rows
        assert file8.read_bytes() == before8 and spawner.children == []
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('version', [V9, V8])
def test_the_queue_sweeps_and_library_use_the_same_rule(tmp_path, version):
    async def scenario():
        jobs, provenance = compat_jobs(tmp_path)
        request = submitted_request(REQUEST)
        key, file, before = write_old(tmp_path, jobs, provenance, version=version)
        no_layout_key, _, _ = write_old(tmp_path, jobs, provenance, OTHER, status='no_layout', version=version)
        # The queue's adapter keys the receipt with the old record's key and its lookup reads it.
        adapter = local_compute_adapter(jobs)
        prepared = await adapter.prepare(REQUEST)
        assert prepared['key'] == key and prepared['ctx']['key'] == key
        found = await adapter.lookup(prepared)
        assert found['hit'] is True and found['job']['key'] == key
        other = await adapter.prepare(OTHER)
        assert other['key'] == jobs.identity_for(submitted_request(OTHER))[1] != no_layout_key
        # A sweep's run of that request has the same key.
        canonical = normalize_sweep({'electrode_counts': [64], 'radii_mm': [35],
                                     'regions': [{'mode': 'preset', 'mask_codes': ['PL', 'PR']}]})
        [run_request] = [run['request'] for run in expand(canonical)]
        sweep_key, _, _ = write_old(tmp_path, jobs, provenance, run_request, version=version)
        [(record, stored)] = SweepService._expand_sync(types.SimpleNamespace(radius=jobs), canonical)
        assert record['key'] == sweep_key and stored is True
        # The library lists the old success as compatible and the old record without a layout as not.
        library = Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs)
        rows = {row['id']: row for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows[key]['compatible'] is True and rows[no_layout_key]['compatible'] is False
        assert library.get(key)['compatible'] is True
        # Once a valid current record of the request exists, it is read and the old one is history.
        write_cache(tmp_path, jobs.identity_for(request)[1], request, current_result(provenance), FINISHED)
        rows = {row['id']: row for row in library.list()['records'] if row['dataset_id'] == 'cache'}
        assert rows[key]['compatible'] is False and rows[jobs.identity_for(request)[1]]['compatible'] is True
        assert file.read_bytes() == before
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('index', [0, 1])
def test_previous_success_reads_status_cut_version_and_digest(index):
    entry, other = PREVIOUS_SEARCH['versions'][index], PREVIOUS_SEARCH['versions'][1 - index]
    good = {'status': 'completed', 'provenance': {'algorithm_version': entry['algorithm_version'],
                                                  'code_sha256': {SEARCH_CODE: entry['sha256']}}}
    assert previous_success(good) and previous_success(good, version=entry) and not previous_success(good, version=other)
    assert previous_version(good) == entry['sha256']
    mixed = {**good, 'provenance': {**good['provenance'], 'code_sha256': {SEARCH_CODE: other['sha256']}}}
    for bad in ({**good, 'status': 'no_layout'}, {**good, 'diagnostics': {'search_stop': {'deadline_reached': True}}},
                {**good, 'provenance': {**good['provenance'], 'algorithm_version': 'strict-radius-local/7'}},
                {**good, 'provenance': {**good['provenance'], 'code_sha256': {SEARCH_CODE: '3' * 64}}},
                {**good, 'provenance': {**good['provenance'], 'algorithm_version': CURRENT_VERSION}},
                mixed, {**good, 'provenance': None}, {'status': 'completed'}, None, []):
        assert not previous_success(bad) and previous_version(bad) is None, bad


# --- The surface mask behind an unchanged admission pointer --------------------------------------------------------

def test_a_mask_rewritten_behind_its_pointer_refuses_old_and_current_records(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs, provenance = compat_jobs(tmp_path, spawner)
        third = normalize_request({**REQUEST, 'radius_mm': 45})
        key8, file8, _ = write_old(tmp_path, jobs, provenance, REQUEST, version=V8)
        key9, file9, _ = write_old(tmp_path, jobs, provenance, OTHER, version=V9)
        current = jobs.identity_for(submitted_request(third))[1]
        file10 = write_cache(tmp_path, current, third, current_result(provenance, third), FINISHED)
        files = {key8: (REQUEST, file8), key9: (OTHER, file9), current: (third, file10)}
        before = {key: file.read_bytes() for key, (_, file) in files.items()}
        pointer = tmp_path / 'results/v2/current_surface_admissibility.json'
        pointer_bytes, mask = pointer.read_bytes(), tmp_path / MASK
        original = mask.read_bytes()
        library = Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs)

        async def hits():
            jobs.jobs.clear()
            found = {}
            for key, (raw, _) in files.items():
                try:
                    found[key] = (await jobs.lookup(raw))['job']['key']
                except IdentityError as error:
                    found[key] = str(error)
            rows = {row['id']: row['compatible'] for row in library.list()['records'] if row['dataset_id'] == 'cache'}
            return found, {key: rows[key] for key in files}

        assert await hits() == ({key: key for key in files}, {key: True for key in files})
        mask.write_bytes(b'another mask')  # the pointer, and so every key, unchanged
        assert pointer.read_bytes() == pointer_bytes
        changed = '本地前向数据发生变化，不能使用旧缓存；请核对模型文件'
        assert await hits() == ({key: changed for key in files}, {key: False for key in files})
        assert library.list()['warnings']
        mask.write_bytes(original)
        assert await hits() == ({key: key for key in files}, {key: True for key in files})
        assert {key: file.read_bytes() for key, (_, file) in files.items()} == before and spawner.children == []
        jobs.dispose()
    run(scenario())


@pytest.mark.parametrize('version, checked', [
    ('strict-radius-local/3', True), ('strict-radius-local/3-external-exposure', True), (V8, True), (V9, True),
    (CURRENT_VERSION, True), ('strict-radius-local/7-variable-count', False)])
def test_the_input_check_reads_the_surface_mask_of_3_8_9_and_10(tmp_path, version, checked):
    provenance = {**code_root(tmp_path), 'algorithm_version': version}
    inputs = InputIntegrity(str(tmp_path))
    inputs.verify(provenance)
    original = (tmp_path / MASK).read_bytes()
    (tmp_path / MASK).write_bytes(b'another mask')
    if checked:
        with pytest.raises(IdentityError, match='本地前向数据发生变化'):
            inputs.verify(provenance)
    else:
        inputs.verify(provenance)
    (tmp_path / MASK).write_bytes(original)
    inputs.verify(provenance)


# --- A proof that no layout exists --------------------------------------------------------------------------------

def test_a_proven_no_layout_says_so_and_an_unproven_one_does_not(tmp_path):
    async def scenario():
        spawner = Spawner()
        jobs = make_jobs(tmp_path, spawner)
        no_layout = {'status': 'no_layout', 'request': REQUEST, 'layout': None, 'metrics': None}
        for diagnostics, message in (({'infeasibility_certified': True}, '已证明当前候选网格上不存在64点布局'),
                                     ({'infeasibility_certified': False}, '本次搜索预算内未构造出64点布局'),
                                     (None, '本次搜索预算内未构造出64点布局')):
            for path in (tmp_path / 'results/v2/local_app_jobs').glob('*/cache.json'):
                path.unlink()
            submitted = await jobs.submit(REQUEST)
            result = {**no_layout, **({'diagnostics': diagnostics} if diagnostics is not None else {})}
            spawner.children[-1].complete(result)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            assert (job.status, job.message) == ('no_layout', message)
            assert cache_file(tmp_path, job.key).exists()  # deterministic, so stored either way
            jobs.jobs.clear()
        jobs.dispose()
    run(scenario())


# --- Real Ernie searches: the fallback under the run's deadline -----------------------------------------------------

# Rescued by the fallback (the bounded construction builds no layout for any of its eight centres).
RESCUED = {'region_count': 1, 'radius_mm': 15, 'mode': 'preset', 'mask_codes': ['PL'], 'electrode_count': 8,
           'min_spacing_mm': 10}


class _Clock:
    """``time`` for the search module, armed per search: ``table`` passes the deadline at the fallback's first
    spacing-table check, ``found`` once the fallback has built and returned a layout; ``None`` never."""

    def __init__(self):
        self.mode, self.fired = None, False

    def arm(self, mode):
        self.mode, self.fired = mode, False

    def perf_counter(self):
        if self.mode == 'table' and not self.fired and sys._getframe(2).f_code.co_name == '_spacing_compatibility':
            self.fired = True
        return 1e9 if self.fired else 0.0


def _clocked_worker(monkeypatch, plans):
    from test_local_radius_compute import _radius_worker
    import compact_eeg.search.local_radius as lrc  # the module that runs the search
    module = _radius_worker(monkeypatch, ROOT)
    clock = _Clock()
    monkeypatch.setattr(lrc, 'time', clock)
    real = lrc._exact_construction

    def construction(*args, **options):
        found = real(*args, **options)
        if clock.mode == 'found' and found[2] == 'found':
            clock.fired = True
        return found
    monkeypatch.setattr(lrc, '_exact_construction', construction)

    class Clocked(module.LocalRadiusComputer):
        def compute(self, request, progress=lambda **kwargs: None, **options):
            clock.arm(plans.pop(0))
            return super().compute(request, progress, **options)
    monkeypatch.setattr(module, 'LocalRadiusComputer', Clocked)
    return module


def _results(capsys) -> list[dict]:
    return [line['result'] for line in map(json.loads, capsys.readouterr().out.splitlines()) if line['type'] == 'result']


def _check_cut(result: dict, status: str) -> None:
    summary = result['diagnostics']['exact_fallback']
    assert result['status'] == status and deadline_flagged(result)
    assert summary['stopped_by'] == 'time_limit' and not result['diagnostics']['infeasibility_certified']
    assert (summary['layouts_found'] == 0) is (status == 'no_layout')


def _check_whole(result: dict) -> None:
    """A complete result of the fallback: eight points at least 10 mm apart, not cut, fallback layouts found."""
    import numpy as np
    xyz = np.asarray(result['layout']['xyzMm'])
    gaps = np.linalg.norm(xyz[:, None] - xyz[None], axis=2)[np.triu_indices(len(xyz), 1)]
    assert result['status'] == 'completed' and not deadline_flagged(result) and len(xyz) == 8 and gaps.min() >= 10
    assert result['diagnostics']['exact_fallback']['result'] == 'layouts_found'
    assert result['provenance']['algorithm_version'] == CURRENT_VERSION


def _serve_through_the_service(tmp_path, results, request=RESCUED):
    """Each result answered in turn by the service's warm worker (``test_serve_worker.FakeServeChild``)."""
    from .test_serve_worker import Spawner as ServeSpawner

    async def scenario():
        spawner = ServeSpawner()
        code = code_identity(str(ROOT))
        jobs = make_jobs(tmp_path, spawner, get_identity=lambda: code, serve_searches=True)
        key = jobs.identity_for(submitted_request(request))[1]
        outcomes = []
        for served, result in enumerate(results, 1):
            submitted = await jobs.submit(request)
            child = spawner.children[-1]
            if served == 1:
                child.ready(0)
            child.stdout({'type': 'result', 'result': result})
            child.ready(served)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            record = json.loads((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))
            outcomes.append((job.status, job.message, cache_file(tmp_path, key).exists(), record['result'] == result,
                             (await jobs.lookup(request))['hit']))
        jobs.dispose()
        return outcomes, len(spawner.children)
    return run(scenario())


def _one_shot_through_the_service(tmp_path, results, request=RESCUED):
    """Each result answered in turn by a one-request worker of the service (``radius_support.FakeChild``)."""
    async def scenario():
        spawner = Spawner()
        code = code_identity(str(ROOT))
        jobs = make_jobs(tmp_path, spawner, get_identity=lambda: code)
        key = jobs.identity_for(submitted_request(request))[1]
        outcomes = []
        for result in results:
            submitted = await jobs.submit(request)
            spawner.children[-1].complete(result)
            await until(lambda: jobs.active is None)
            job = jobs.jobs[submitted['job']['id']]
            record = json.loads((Path(job.batch) / 'job.json').read_text(encoding='utf-8'))
            outcomes.append((job.status, job.message, cache_file(tmp_path, key).exists(), record['result'] == result,
                             (await jobs.lookup(request))['hit']))
        jobs.dispose()
        return outcomes, len(spawner.children)
    return run(scenario())


def test_real_fallback_deadline_in_the_one_request_worker(monkeypatch, capsys, tmp_path):
    module = _clocked_worker(monkeypatch, ['table', 'found', None])
    results = []
    for _ in range(3):
        monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(RESCUED)))
        assert module.main() == 0
        results += _results(capsys)
    cut_early, cut_late, whole = results
    _check_cut(cut_early, 'no_layout')
    assert cut_early['diagnostics']['exact_fallback']['nodes'] == 0
    _check_cut(cut_late, 'completed')
    _check_whole(whole)
    outcomes, children = _one_shot_through_the_service(tmp_path, results)
    assert children == 3
    assert outcomes == [('no_layout', DEADLINE_MESSAGE, False, True, False),
                        ('completed', DEADLINE_MESSAGE, False, True, False),
                        ('completed', '当前配置已计算', True, True, True)]


def test_real_fallback_deadline_in_the_serving_worker(monkeypatch, capsys, tmp_path):
    module = _clocked_worker(monkeypatch, ['table', 'found', None])
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(RESCUED) + '\n' + json.dumps(RESCUED) + '\n'
                                                  + json.dumps(RESCUED) + '\n'))
    assert module.serve() == 0
    cut_early, cut_late, whole = _results(capsys)
    _check_cut(cut_early, 'no_layout')
    _check_cut(cut_late, 'completed')
    _check_whole(whole)
    outcomes, children = _serve_through_the_service(tmp_path, [cut_early, cut_late, whole])
    assert children == 1
    assert outcomes == [('no_layout', DEADLINE_MESSAGE, False, True, False),
                        ('completed', DEADLINE_MESSAGE, False, True, False),
                        ('completed', '当前配置已计算', True, True, True)]


# --- Real Ernie searches: a deadline passed in the fallback's last stretch, at the 30 s limit ------------------------

# Proven infeasible on the candidate grid by the fallback; its last centre tuple's search has fewer nodes than one
# check interval, so before 10 a deadline passed in it went unread.
PROVEN = {'region_count': 1, 'radius_mm': 15, 'mode': 'preset', 'mask_codes': ['OR'], 'electrode_count': 8,
          'min_spacing_mm': 10}
LIMIT = {'time_limit_seconds': 30}


class _LimitClock:
    """``time`` for the search module at the 30 s limit, armed per search: the run starts at 0 s (its deadline is 30 s)
    and reads 29.999 s until the planned crossing, 30.001 s after. ``last_block``: during the last block of the last
    spacing table the fallback builds; ``last_stretch``: in the last depth-first search, after its last node check (or,
    with fewer nodes than one check interval, after its table's last check); ``None``: never, which also teaches the
    clock how many searches the fallback runs and how many nodes the last one takes."""

    def __init__(self):
        self.mode, self.now, self.calls, self.searches, self.last_nodes = None, None, 0, None, None

    def arm(self, mode):
        self.mode, self.now, self.calls = mode, None, 0

    def cross(self):
        self.now = 30.001

    def last(self, mode):
        return self.mode == mode and self.calls == self.searches and self.now == 29.999

    def perf_counter(self):
        if self.now is None:  # the run's start
            self.now = 29.999
            return 0.0
        now = self.now
        if self.last('last_stretch') and self.last_nodes >= self._interval:
            frame = sys._getframe(1)
            while frame is not None and frame.f_code.co_name != 'place':
                frame = frame.f_back
            if frame is not None and frame.f_locals.get('nodes') == self.last_nodes // self._interval * self._interval:
                self.cross()
        return now


def _limit_worker(monkeypatch):
    from test_local_radius_compute import _radius_worker
    import compact_eeg.search.local_radius as lrc  # the module that runs the search
    import numpy as np
    module = _radius_worker(monkeypatch, ROOT)
    clock = _LimitClock()
    clock._interval = lrc.EXACT_CONSTRUCTION_CHECK_NODES
    # The run's clock is read by the computer (its start and deadline) and by the search: one clock for both.
    from compact_eeg.workflows import radius_search
    monkeypatch.setattr(radius_search, 'time', clock)
    monkeypatch.setattr(lrc, 'time', clock)
    real_search, real_table, real_norm = lrc._exact_construction, lrc._spacing_compatibility, np.linalg.norm

    def search(*args, **options):
        clock.calls += 1
        found = real_search(*args, **options)
        if clock.mode is None:
            clock.searches, clock.last_nodes = clock.calls, found[1]
        return found

    def table(*args, **options):
        built = real_table(*args, **options)
        if clock.last('last_stretch') and clock.last_nodes < clock._interval:
            clock.cross()  # the whole search is its last stretch: it starts at 29.999 s and ends past 30 s
        return built

    def norm(*args, **options):
        value = real_norm(*args, **options)
        caller = sys._getframe(1)
        if (clock.last('last_block') and caller.f_code.co_name == '_spacing_compatibility'
                and caller.f_locals['high'] == len(caller.f_locals['points'])):
            clock.cross()
        return value
    monkeypatch.setattr(lrc, '_exact_construction', search)
    monkeypatch.setattr(lrc, '_spacing_compatibility', table)
    monkeypatch.setattr(np.linalg, 'norm', norm)
    plans = [None, 'last_block', 'last_stretch']

    class Clocked(module.LocalRadiusComputer):
        def compute(self, request, progress=lambda **kwargs: None, **options):
            clock.arm(plans.pop(0))
            return super().compute(request, progress, **options)
    monkeypatch.setattr(module, 'LocalRadiusComputer', Clocked)
    return module, clock


def _check_boundary(whole: dict, cut_block: dict, cut_stretch: dict, clock: _LimitClock) -> None:
    assert whole['status'] == 'no_layout' and whole['diagnostics']['infeasibility_certified']
    assert not deadline_flagged(whole) and whole['message'].startswith('已穷举')
    assert whole['provenance']['algorithm_version'] == CURRENT_VERSION
    assert clock.searches >= 1 and 0 < clock.last_nodes < clock._interval
    for cut, nodes in ((cut_block, 0), (cut_stretch, clock.last_nodes)):
        diagnostics = cut['diagnostics']
        assert cut['status'] == 'no_layout' and deadline_flagged(cut) and cut['elapsed_seconds'] > 30
        assert not diagnostics['infeasibility_certified'] and not cut['message'].startswith('已穷举')
        assert not diagnostics['center_selection'].get('infeasibility_certified')
        summary = diagnostics['exact_fallback']
        assert summary['stopped_by'] == 'time_limit' and summary['result'] == 'not_found'
        last = [a for a in diagnostics['attempts'] if a.get('trial') == 'exact_fallback'][-1]
        assert (last['outcome'], last['nodes']) == ('stopped', nodes)


BOUNDARY_OUTCOMES = [('no_layout', DEADLINE_MESSAGE, False, True, False),
                     ('no_layout', DEADLINE_MESSAGE, False, True, False),
                     ('no_layout', '已证明当前候选网格上不存在8点布局', True, True, True)]


def test_real_final_deadline_checks_in_the_one_request_worker(monkeypatch, capsys, tmp_path):
    module, clock = _limit_worker(monkeypatch)
    results = []
    for _ in range(3):
        monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps({**PROVEN, **LIMIT})))
        assert module.main() == 0
        results += _results(capsys)
    whole, cut_block, cut_stretch = results
    _check_boundary(whole, cut_block, cut_stretch, clock)
    # The cut results first: neither is published nor found; then the proof, published and found.
    outcomes, children = _one_shot_through_the_service(tmp_path, [cut_block, cut_stretch, whole], PROVEN)
    assert children == 3 and outcomes == BOUNDARY_OUTCOMES


def test_real_final_deadline_checks_in_the_serving_worker(monkeypatch, capsys, tmp_path):
    module, clock = _limit_worker(monkeypatch)
    monkeypatch.setattr(sys, 'stdin', io.StringIO(''.join(json.dumps({**PROVEN, **LIMIT}) + '\n' for _ in range(3))))
    assert module.serve() == 0
    whole, cut_block, cut_stretch = _results(capsys)
    _check_boundary(whole, cut_block, cut_stretch, clock)
    outcomes, children = _serve_through_the_service(tmp_path, [cut_block, cut_stretch, whole], PROVEN)
    assert children == 1 and outcomes == BOUNDARY_OUTCOMES
