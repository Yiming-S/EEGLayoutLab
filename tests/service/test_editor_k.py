"""The electrode editor on parents of 8 to 63 electrodes (plan 0005 slice 7, decision K2): Python only.

Node's editor takes 64-electrode parents and 64 slots; the Python service also takes a completed radius-search
layout of 8 to 63 electrodes (``electrode_count``) with saved region boundaries, searched under independent noise
without a data prior, with one slot per electrode. Here, on an editor root (``editor_support.editor_root``) with K-electrode radius caches
added (``k_parents``): the parents listing (64-electrode rows and their order unchanged), the context (Node's checks,
then the slot count against the parent), the result check of a preparation (one original index per parent point),
the records, a real worker process on the stand-in worker, and the routes: listing, preparation, evaluation, the
records, refusals with their messages and a project entry of a K edit; and the parent digest of a K parent searched at
10 mm, whose projection carries its spacing (batch 3). The 64-electrode behaviour is Node's and is compared with Node
in test_editor.py and test_compute_routes.py.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from typing import Any

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs.editor import (  # noqa: E402
    DATA_PRIOR_PARENT, NOT_A_PARENT, NOT_INDEPENDENT, PARENT_CHANGED, SLOT_COUNT_DIFFERS, EditorContextError,
    EditorJobs, parent_electrode_count,
)
from eeglayoutlab.jobs.editor_records import (  # noqa: E402
    EditorResultError, parent_layout, parent_layout_digest, parents as editor_parents, records as editor_records,
    validate_editor_result,
)
from eeglayoutlab.jobs.library import Library  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusCache  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas.radius_search import normalize_request  # noqa: E402

from .design_support import done  # noqa: E402
from .editor_support import (  # noqa: E402
    EDITOR_JOBS, METRICS, STALE, _provenance, editor_root, evaluate_result, parent_records, prepare, prepare_result,
    worker_root,
)
from .key_parity_support import PRIOR, SPATIAL  # noqa: E402
from .library_support import SPACING_GRID, grid, write_cache  # noqa: E402

# The K-electrode radius caches by name: the request (normalized here) and whether the layout has region patches.
K_REQUESTS: dict[str, dict] = {
    'k8': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR'], 'electrode_count': 8},
    'k16': {'region_count': 2, 'radius_mm': 40, 'mode': 'whole_surface', 'electrode_count': 16},
    'k24-three': {'region_count': 3, 'radius_mm': 30, 'mode': 'low_hair', 'electrode_count': 24},
    'k16-prior': {'region_count': 4, 'radius_mm': 25, 'mode': 'whole_surface', 'data_prior': PRIOR,
                  'electrode_count': 16},
    'k16-spatial': {'region_count': 2, 'radius_mm': 45, 'mode': 'low_hair', 'noise_model': SPATIAL,
                    'electrode_count': 16},
    'k8-unpatched': {'region_count': 1, 'radius_mm': 50, 'mode': 'whole_surface', 'electrode_count': 8},
    # A data prior whose noise is independent (rho 0) still reweights the sources by region.
    'k8-prior-iid': {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface',
                     'data_prior': {'region_gain': [1.5, 1, 1, 1, 1, 1, 1], 'rho': 0, 'length_mm': None},
                     'electrode_count': 8},
}
# k16-prior, k8-prior-iid: a data prior reweights the sources by region, the editor scores under the area prior.
K_LISTED = ('k8', 'k16', 'k24-three')
K_PRIORS = ('k16-prior', 'k8-prior-iid')


def k_result(request: dict, provenance: dict, patched: bool) -> dict:
    """A completed radius result of ``request['electrode_count']`` points, balanced over its regions."""
    count, regions = request['electrode_count'], request['region_count']
    result = {'status': 'completed', 'request': request,
              'layout': {'id': 'fixture', 'xyzMm': grid()[:count], 'referenceXyzMm': grid(0.5),
                         'regionIndices': [i % regions for i in range(count)]},
              'geometry': {'union_connected_component_count': regions,
                           'common_graph_radius_mm': request['radius_mm'] - 2.5, 'union_area_cm2': 30.25},
              'metrics': {'field_relative': 0.6, 'sensitivity_tail': 0.2, 'localization_relative': 0.3,
                          'conditional_global': 0.2},
              'provenance': provenance}
    if patched:
        result['layout']['regionPatchVertexIndices'] = [[k * 10 + j for j in range(3)] for k in range(regions)]
        result['layout']['regionAreasCm2'] = [12.5] * regions
    return result


def k_parents(tree: str) -> dict[str, str]:
    """Writes the K-electrode radius caches into the editor root ``tree``; returns their ids by name."""
    radius = RadiusCache(tree, 'python3')
    code, provenance = radius.get_identity(), _provenance(Path(tree))
    ids = {}
    for index, (name, raw) in enumerate(K_REQUESTS.items()):
        request = normalize_request(raw)
        ids[name] = radius.identity_for(request, code)[1]
        write_cache(Path(tree), ids[name], request, k_result(request, provenance, name != 'k8-unpatched'),
                    f'2026-11-{20 + index:02d}T09:00:00Z')
    return ids


def evaluate(parent_id: str, digest: str | None, count: int, disabled: tuple = (), index: Any = None) -> dict:
    """An ``evaluate`` request of ``count`` slots (bank index ``index(i)``, else ``i``) with ``disabled`` off."""
    return {'action': 'evaluate', 'parent_id': parent_id, 'parent_digest': digest or STALE, 'seed': 2026,
            'slots': [{'bank_index': i if index is None else index(i), 'enabled': i not in disabled}
                      for i in range(count)]}


def _service(built: dict, python: str = 'python3') -> EditorJobs:
    config = runtime_config(built['root'], python, env={})
    return EditorJobs(config.repository_root, config.native_python, Library(config.repository_root, config))


def _context(service: EditorJobs, request: dict) -> dict:
    return asyncio.run(service.context(request))


@pytest.fixture(scope='module')
def k_root(tmp_path_factory):
    """An editor root with its 64-electrode parents (``editor_root``) and the K caches; ``before`` is its parents
    listing before the K caches were written."""
    built = editor_root(tmp_path_factory.mktemp('editor-k'))
    before = editor_parents(_service(built).library)
    ids = {**built['ids'], **k_parents(built['tree'])}
    records = parent_records(built['root'], ids, 'python3')
    return {**built, 'ids': ids, 'before': before, 'records': records,
            'digests': {name: None if record is None else parent_layout_digest(record)
                        for name, record in records.items()}}


# --- The parents ------------------------------------------------------------------------------------------------

def test_the_parents_add_k_radius_layouts_and_keep_the_64_electrode_rows_in_their_order(k_root):
    ids, records = k_root['ids'], k_root['records']
    assert all(len(records[name]['layout']['xyzMm']) == K_REQUESTS[name]['electrode_count'] for name in K_REQUESTS)
    rows = editor_parents(_service(k_root).library)
    k_ids = {ids[name] for name in K_REQUESTS}
    assert [row for row in rows if row['id'] not in k_ids] == k_root['before']
    assert {row['id'] for row in rows if row['id'] in k_ids} == {ids[name] for name in K_LISTED}
    # In the library's order among the others.
    listed = [row['id'] for row in Library(*_library_args(k_root)).list()['records']]
    assert [row['id'] for row in rows] == [id for id in listed if id in {row['id'] for row in rows}]
    for row in rows:
        if row['id'] in k_ids:
            assert row['dataset_id'] == 'cache' and 8 <= row['request']['electrode_count'] < 64


def _library_args(built: dict) -> tuple:
    config = runtime_config(built['root'], 'python3', env={})
    return config.repository_root, config


def test_the_parent_count_rule():
    assert parent_electrode_count(grid()) == 64
    assert [parent_electrode_count(grid()[:n]) for n in (7, 8, 16, 63)] == [None, 8, 16, 63]
    assert parent_electrode_count(grid() + [[0, 0, 1]]) is None
    assert parent_electrode_count({'length': 64}) == 64  # Node's `xyzMm?.length === 64`
    assert parent_electrode_count({'length': 16}) is None and parent_electrode_count(None) is None
    assert SLOT_COUNT_DIFFERS.format(64) == 'The draft must retain 64 stable electrode slots'


# --- The context ------------------------------------------------------------------------------------------------

def test_a_k_parent_is_prepared_and_evaluated_with_one_slot_per_electrode(k_root):
    service = _service(k_root)
    ids, digests, records = k_root['ids'], k_root['digests'], k_root['records']
    for name in K_LISTED:
        count = K_REQUESTS[name]['electrode_count']
        prepared = _context(service, prepare(ids[name]))
        assert (prepared['parent'], prepared['parent_digest']) == (records[name], digests[name])
        evaluated = _context(service, evaluate(ids[name], digests[name], count, (0,)))
        assert evaluated['identity'] == prepared['identity'] and evaluated['key'] != prepared['key']
        for slots in (count - 1, count + 1, 64, 8 if count != 8 else 9):
            with pytest.raises(EditorContextError, match=f'^The draft must retain {count} stable electrode slots$'):
                _context(service, evaluate(ids[name], digests[name], slots))
    # A 64-electrode parent refuses 8 to 63 slots with the count it needs; Node's checks come first.
    for slots in (8, 16, 63):
        with pytest.raises(EditorContextError, match='^The draft must retain 64 stable electrode slots$'):
            _context(service, evaluate(ids['cache'], digests['cache'], slots))
    with pytest.raises(EditorContextError, match=f'^{PARENT_CHANGED}$'):
        _context(service, evaluate(ids['k16'], STALE, 64))
    with pytest.raises(EditorContextError, match=f'^{NOT_INDEPENDENT}$'):
        _context(service, evaluate(ids['k16-spatial'], STALE, 15))
    # A K parent searched with a data prior is refused, before its digest, as searched under another source prior,
    # its noise independent (rho 0) or not; a 64-electrode one is Node's parent (editor_support's cache-prior).
    assert DATA_PRIOR_PARENT == ('The electrode editor scores under the area source prior; choose a layout searched '
                                 'without a data prior')
    for name in K_PRIORS:
        count = K_REQUESTS[name]['electrode_count']
        for request in (prepare(ids[name]), evaluate(ids[name], STALE, count)):
            with pytest.raises(EditorContextError, match=f'^{DATA_PRIOR_PARENT}$'):
                _context(service, request)
    assert _context(service, prepare(ids['cache-prior']))['parent_digest'] == digests['cache-prior']
    for request in (prepare(ids['k8-unpatched']), evaluate(ids['k8-unpatched'], STALE, 8)):
        with pytest.raises(EditorContextError, match=f'^{NOT_A_PARENT}$'):
            _context(service, request)


# --- The result check -------------------------------------------------------------------------------------------

def _k_prepared(request: dict, record: dict, count: int, **members: Any) -> dict:
    """A preparation as the worker gives it: the parent's record echoed, one original index per point."""
    labels = record['layout']['regionIndices']
    result = {'schema': 'electrode-editor/1', 'status': 'completed', 'request': request, 'parent': record,
              'original_indices': list(range(count)),
              'regions': [{'bank_indices': [i for i in range(count) if labels[i] == r],
                           'xyz_mm': [grid()[i] for i in range(count) if labels[i] == r]}
                          for r in range(record['region_count'])]}
    result.update(members)
    return result


def test_a_k_parent_at_10_mm_carries_its_spacing_in_its_parent_digest(tmp_path):
    """Batch 3 (decision 3): the parent digest's projection holds the parent's effective minimum spacing. A K8 parent
    searched at 10 mm and the same layout at the default 4 mm (points 12 mm apart) differ in it (and their ids) alone;
    the context's digest is the projection's, and a digest of the 10 mm layout at 4 mm is a changed parent."""
    built = editor_root(tmp_path / 'editor')
    tree = built['tree']
    radius = RadiusCache(tree, 'python3')
    code, provenance = radius.get_identity(), _provenance(Path(tree))
    ids = {}
    for name, extra in (('k8-10mm', {'min_spacing_mm': 10}), ('k8-4mm', {})):
        request = normalize_request({**K_REQUESTS['k8'], **extra})
        ids[name] = radius.identity_for(request, code)[1]
        result = k_result(request, provenance, True)
        result['layout']['xyzMm'] = [list(point) for point in SPACING_GRID[:8]]
        write_cache(Path(tree), ids[name], request, result, '2026-11-30T09:00:00Z')
    records = parent_records(built['root'], ids, 'python3')
    spaced, plain = records['k8-10mm'], records['k8-4mm']
    assert spaced['request']['min_spacing_mm'] == 10 and 'min_spacing_mm' not in plain['request']
    assert parent_layout(spaced)['spacing_mm'] == 10 and parent_layout(plain)['spacing_mm'] == 4
    assert parent_layout(spaced) == {**parent_layout(plain), 'id': ids['k8-10mm'], 'spacing_mm': 10}
    assert parent_layout_digest(spaced) != parent_layout_digest(plain)
    service = _service(built)
    digest = parent_layout_digest(spaced)
    assert _context(service, prepare(ids['k8-10mm']))['parent_digest'] == digest
    assert _context(service, evaluate(ids['k8-10mm'], digest, 8))['parent_digest'] == digest
    at_four = parent_layout_digest({**spaced, 'request': {**spaced['request'], 'min_spacing_mm': 4}})
    with pytest.raises(EditorContextError, match=PARENT_CHANGED):
        _context(service, evaluate(ids['k8-10mm'], at_four, 8))


def test_a_k_preparation_has_one_original_index_per_parent_point(k_root):
    ids, records = k_root['ids'], k_root['records']
    for name in K_LISTED:
        parent, count = records[name], K_REQUESTS[name]['electrode_count']
        request = prepare(ids[name])
        validate_editor_result(_k_prepared(request, parent, count), request)
        for members in ({'original_indices': list(range(64))}, {'original_indices': list(range(count - 1))},
                        {'parent': {'id': ids[name], 'region_count': parent['region_count']}},
                        {'parent': {**parent, 'layout': {**parent['layout'], 'xyzMm': grid()[:7]}}}):
            with pytest.raises(EditorResultError, match='^Invalid editor region data$'):
                validate_editor_result(_k_prepared(request, parent, count, **members), request)
    # A 64-electrode echo, or none, is Node's rule: 64 indices.
    request = prepare(ids['cache'])
    validate_editor_result(prepare_result(request), request)
    validate_editor_result(_k_prepared(request, records['cache'], 64), request)
    with pytest.raises(EditorResultError, match='^Invalid editor region data$'):
        validate_editor_result(prepare_result(request, original_indices=list(range(16))), request)
    # An evaluation follows its request's slots for any count.
    for count in (8, 16, 63):
        request = evaluate(ids['k16'], 'e' * 64, count, (1, 3))
        validate_editor_result(evaluate_result(request), request)
        with pytest.raises(EditorResultError, match='^Invalid edited electrode count$'):
            validate_editor_result(evaluate_result(request, electrode_count=count), request)


# --- A worker process and the records ---------------------------------------------------------------------------

def test_a_worker_prepares_and_evaluates_a_k_parent_and_its_edit_is_an_editor_record(tmp_path):
    """The stand-in worker as Node runs it, through ``EditorJobs`` with the real library and context."""
    built = worker_root(tmp_path)
    ids = {**built['ids'], **k_parents(built['tree'])}
    records = parent_records(built['root'], ids, sys.executable)

    async def scenario():
        config = runtime_config(built['root'], sys.executable, env={})
        service = EditorJobs(built['root'], sys.executable, Library(config.repository_root, config),
                             timeout_ms=60000)
        try:
            first = await service.submit(prepare(ids['k16']))
            await done(service)
            job = service.jobs[first['job']['id']]
            assert job.status == 'completed', job.message
            assert job.result['original_indices'] == list(range(16)) and job.result['parent'] == records['k16']
            assert [len(region['bank_indices']) for region in job.result['regions']] == [8, 8]
            assert service.view(job)['parent_digest'] == parent_layout_digest(records['k16'])
            request = evaluate(ids['k16'], parent_layout_digest(records['k16']), 16, (3, 12))
            second = await service.submit(request)
            await done(service)
            job = service.jobs[second['job']['id']]
            assert (job.status, job.result['electrode_count']) == ('completed', 14)
            assert job.result['active_slots'] == [i for i in range(16) if i not in (3, 12)]
            rows = service.records()
            assert [(row['key'], row['parent_id'], row['electrode_count']) for row in rows] == [
                (job.key, ids['k16'], 14)]
            assert rows == editor_records(service.store) and rows[0]['request'] == request
            assert (Path(built['tree']) / EDITOR_JOBS / job.key / 'cache.json').is_file()
            hit = await service.lookup(request)
            assert hit['hit'] is True
        finally:
            await asyncio.wait_for(service.aclose(), 10)
    asyncio.run(scenario())


# --- The routes -------------------------------------------------------------------------------------------------

EDITOR = '/api/electrode-editor'


def test_the_routes_list_prepare_evaluate_and_save_a_k_edit(tmp_path):
    require('fastapi')
    require('httpx')
    from .compute_support import editor_compute_root, json_body, poll, post, serving, stored_edit

    built = editor_compute_root(tmp_path / 'editor')
    root, ids = Path(built['root']), {**built['ids'], **k_parents(built['root'])}
    digests = {name: parent_layout_digest(record) for name, record in
               parent_records(str(root), ids, sys.executable, {}).items() if record is not None}
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    stored_request = evaluate(ids['k8'], digests['k8'], 8, (2,))
    stored = stored_edit(str(root), stored_request, evaluate_result(stored_request, active_regions=2))

    def error(response) -> tuple[int, str]:
        return response.status_code, json_body(response)['error']

    with serving(root, workspace) as (app, client):
        listed = [row['id'] for row in json_body(client.get(f'{EDITOR}/parents'))['records']]
        assert {ids[name] for name in K_LISTED} <= set(listed)
        assert not set(listed) & {ids['k16-spatial'], ids['k8-unpatched'], *(ids[name] for name in K_PRIORS)}
        rows = json_body(client.get(f'{EDITOR}/records'))['records']
        assert stored in {row['key'] for row in rows}
        assert next(row for row in rows if row['key'] == stored)['electrode_count'] == 7

        job = json_body(post(client, f'{EDITOR}/jobs', prepare(ids['k16'])))['job']
        prepared = poll(client, job['id'], kind='electrode-editor')
        assert prepared['status'] == 'completed', prepared['message']
        assert (len(prepared['result']['original_indices']), prepared['parent_digest']) == (16, digests['k16'])
        assert prepared['catalog']['electrode_count'] == 16
        body = evaluate(ids['k16'], prepared['parent_digest'], 16, (0, 9),
                        lambda i: prepared['result']['original_indices'][i])
        evaluated = poll(client, json_body(post(client, f'{EDITOR}/jobs', body))['job']['id'], kind='electrode-editor')
        assert (evaluated['status'], evaluated['result']['electrode_count']) == ('completed', 14)
        assert evaluated['catalog']['electrode_count'] == 14
        rows = {row['key']: row for row in json_body(client.get(f'{EDITOR}/records'))['records']}
        assert rows[evaluated['key']]['parent_id'] == ids['k16'] and rows[evaluated['key']]['request'] == body

        for path in (f'{EDITOR}/lookup', f'{EDITOR}/jobs'):
            assert error(post(client, path, evaluate(ids['k16'], digests['k16'], 64))) == (
                400, 'The draft must retain 16 stable electrode slots')
            assert error(post(client, path, evaluate(ids['cache'], digests['cache'], 16))) == (
                400, 'The draft must retain 64 stable electrode slots')
            assert error(post(client, path, evaluate(ids['k8'], digests['k8'], 7))) == (
                400, 'Invalid stable electrode slots')
            assert error(post(client, path, evaluate(ids['k8'], digests['k8'], 8, tuple(range(7))))) == (
                400, 'At least two active electrodes are required')
            assert error(post(client, path, prepare(ids['k8-unpatched']))) == (400, NOT_A_PARENT)
            assert error(post(client, path, prepare(ids['k16-spatial']))) == (400, NOT_INDEPENDENT)
            for name in K_PRIORS:
                assert error(post(client, path, prepare(ids[name]))) == (400, DATA_PRIOR_PARENT)

        # Saved in a project: the edit of a K parent is an entry with its active count.
        created = json_body(post(client, '/api/projects', {'title': 'K edit', 'owner_name': 'Researcher'}))
        project = created['project']['id']
        attached = post(client, f'/api/projects/{project}/entries',
                        {'revision': 1, 'kind': 'editor', 'record_id': evaluated['key']})
        assert attached.status_code == 201, attached.text
        entry = json_body(attached)['entry']
        assert entry['kind'] == 'editor' and entry['summary']['electrode_count'] == 14
        assert entry['summary']['parent_id'] == ids['k16']
    assert METRICS['field_relative'] == 0.8
