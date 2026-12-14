"""The records of 0.x (phase 4, slice 12; design 0003, section 5).

0.x kept its records in ``R/results/v2/<kind>_jobs/<key>/`` of the scientific root; 1.0 keeps them in the data
directory (slice 11). ``records.legacy_store`` reads the old trees and never writes them, and the library lists
their radius searches and coordinate evaluations as two datasets of their own, ``legacy_radius`` and
``legacy_design_evaluation``: never compatible, named as 0.x named them, kept in the library's index, and left out
under the frozen Node rules, whose store reads those trees itself.

Each test builds a root with the library's fixture records in the data directory's trees (the tests keep those
beside the root, ``tests/conftest.py``), lists it, then moves the trees to where 0.x had them.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs import library_index, records  # noqa: E402
from eeglayoutlab.jobs.library import DATASETS, LEGACY_DATASETS, Library  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusCache  # noqa: E402
from eeglayoutlab.jobs.records import READ_ONLY, RecordError, RecordStore  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402

from .installed_support import tree_state  # noqa: E402
from .library_support import library_root  # noqa: E402

_KINDS = (('radius', 'cache', 'legacy_radius'), ('design', 'design_evaluation', 'legacy_design_evaluation'))


def library(root: Path, index: Path | None = None) -> Library:
    return Library(str(root), runtime_config(str(root)), index=None if index is None else str(index))


def to_legacy(root: Path) -> None:
    """Moves the records of the data directory's trees to the trees of 0.x under the root."""
    store = RecordStore(str(root))
    for kind in ('radius', 'design'):
        target = root / records.LEGACY_RECORD_DIRECTORIES[kind]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(store.directory(kind), target)


@pytest.fixture
def legacy_root(tmp_path):
    """A root whose records are those of 0.x, its keys, and the listing it gave while they were records of 1.0."""
    root = tmp_path / 'root'
    keys = library_root(root, runtime_config(str(tmp_path)).python)
    before = library(root).list()
    to_legacy(root)
    return root, keys, before


def test_the_records_of_0x_are_listed_as_datasets_of_their_own_and_named_as_0x_named_them(legacy_root):
    root, keys, before = legacy_root
    listing = library(root).list()
    for kind, current, legacy in _KINDS:
        was = [row for row in before['records'] if row['dataset_id'] == current]
        now = [row for row in listing['records'] if row['dataset_id'] == legacy]
        assert was and [row['id'] for row in now] == [row['id'] for row in was]
        for old, new in zip(was, now):
            # The same row, of the dataset of 0.x and never compatible.
            assert new == {**old, 'dataset_id': legacy, 'compatible': False}
        assert not any(row['dataset_id'] == current for row in listing['records'])
    assert [d['id'] for d in listing['datasets']] == [d['id'] for d in (*DATASETS, *LEGACY_DATASETS)]
    counts = {d['id']: d['count'] for d in listing['datasets']}
    assert counts['legacy_radius'] == counts_of(before, 'cache')
    assert counts['legacy_design_evaluation'] == counts_of(before, 'design_evaluation')
    # The records that fail today's checks fail them as records of 0.x too; the check of a compatible search's
    # forward inputs, and its warning, is not made for a record that is never compatible.
    failed = [warning for warning in before['warnings'] if warning.startswith(('一条计算缓存未载入：', '一条坐标评价记录未载入：'))]
    assert failed and len(listing['warnings']) == len(failed)
    assert all(warning.startswith('一条 0.3 及更早版本的记录未载入：') for warning in listing['warnings'])
    lib = library(root)
    lib.list()
    radius = lib.get(keys['radius']['preset'])
    assert radius['dataset_id'] == 'legacy_radius' and radius['compatible'] is False
    assert radius['provenance']['file'] == f"results/v2/local_app_jobs/{keys['radius']['preset']}/cache.json"
    assert 'record' not in radius['provenance']
    design = lib.get(keys['design']['default'], include_geometry=True)
    path = f"results/v2/design_evaluation_jobs/{keys['design']['default']}/cache.json"
    assert design['dataset_id'] == 'legacy_design_evaluation'
    assert design['provenance']['design_result'] == {'path': path, 'sha256': _sha256(root / path)}
    assert 'minimum_chord_distance_mm' in design['geometry']


def counts_of(listing: dict, dataset: str) -> int:
    return sum(1 for row in listing['records'] if row['dataset_id'] == dataset)


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_key_that_is_also_a_record_of_the_data_directory_is_listed_once_as_that_record(legacy_root):
    root, keys, _ = legacy_root
    key = keys['design']['default']
    store = RecordStore(str(root))
    Path(store.directory('design')).mkdir(parents=True)
    shutil.copytree(root / records.LEGACY_RECORD_DIRECTORIES['design'] / key, store.path('design', key))
    rows = [row for row in library(root).list()['records'] if row['id'] == key]
    assert [row['dataset_id'] for row in rows] == ['design_evaluation']


def test_the_store_of_0x_reads_and_never_writes(legacy_root):
    root, keys, _ = legacy_root
    legacy = records.legacy_store(str(root))
    assert legacy.root == str(root) and legacy.layout is records.LEGACY_LAYOUT
    assert set(legacy.keys('radius')) >= {keys['radius']['preset']}
    key, batch = keys['radius']['preset'], '11111111-1111-4111-8111-111111111111'
    assert RadiusCache(str(root), runtime_config(str(root)).python).read_cache(key, store=legacy)['key'] == key
    before = sorted(str(path) for path in root.rglob('*'))
    for write in (lambda: legacy.create_batch('radius', key, batch),
                  lambda: legacy.write(legacy.path('radius', key, batch, 'job.json'), {}),
                  lambda: legacy.publish_cache('radius', 'f' * 64, {'key': 'f' * 64}),
                  lambda: records.LEGACY_LAYOUT.lock_directory(str(root))):
        with pytest.raises(RecordError, match=READ_ONLY):
            write()
    assert sorted(str(path) for path in root.rglob('*')) == before
    # A record directory that leaves its tree through a link is not read.
    outside = root.parent / 'outside'
    shutil.move(legacy.path('radius', key), outside)
    os.symlink(outside, legacy.path('radius', key))
    with pytest.raises(RecordError, match='leaves the repository'):
        legacy.read(legacy.path('radius', key, 'cache.json'))


def test_under_the_frozen_node_rules_there_is_no_reader_of_0x(legacy_root, monkeypatch):
    """Under the Node host's layout the trees of 0.x are that host's own records: listed as records of their kind,
    with no reader of 0.x beside them and no dataset of 0.x."""
    from .key_parity_support import NodeRecordLayout

    root, _, _ = legacy_root
    service = library(root).list()
    monkeypatch.setattr(records, 'LAYOUT', NodeRecordLayout())
    assert records.legacy_store(str(root)) is None
    listing = library(root).list()
    assert [d['id'] for d in listing['datasets']] == [d['id'] for d in DATASETS]
    assert not any(row['dataset_id'].startswith('legacy') for row in listing['records'])
    for current, legacy in (('cache', 'legacy_radius'), ('design_evaluation', 'legacy_design_evaluation')):
        assert ({row['id'] for row in listing['records'] if row['dataset_id'] == current}
                == {row['id'] for row in service['records'] if row['dataset_id'] == legacy} != set())


def test_a_record_of_0x_that_links_elsewhere_under_the_root_is_not_read(legacy_root):
    """A record's file must stay inside the root's ``results/v2``, not merely inside the root."""
    root, keys, _ = legacy_root
    legacy = records.legacy_store(str(root))
    linked = []
    for kind, name in (('radius', 'preset'), ('design', 'default')):
        file = Path(legacy.path(kind, keys[kind][name], 'cache.json'))
        elsewhere = root / 'configs' / kind / 'cache.json'
        elsewhere.parent.mkdir(parents=True)
        shutil.move(file, elsewhere)
        file.symlink_to(elsewhere)
        linked.append(keys[kind][name])
        with pytest.raises(RecordError, match='leaves the repository'):
            legacy.read(str(file))
    listing = library(root).list()
    assert not {row['id'] for row in listing['records']} & set(linked)
    assert sum(warning.startswith('一条 0.3 及更早版本的记录未载入：') for warning in listing['warnings']) >= 2


def test_a_get_reads_only_its_own_record_of_0x(legacy_root, monkeypatch):
    root, keys, _ = legacy_root
    lib = library(root)
    lib.list()
    read: list[str] = []
    step = Library._refresh_legacy_record

    def counted(self, legacy, dataset, kind, key):
        read.append(key)
        return step(self, legacy, dataset, kind, key)

    monkeypatch.setattr(Library, '_refresh_legacy_record', counted)
    lib.get('0' * 64)
    # (only the records that failed, which have no entry, are read again, as the data directory's are)
    assert set(read) <= {key for key in (*keys['radius'].values(), *keys['design'].values())
                         if ('legacy_radius', key) not in lib._legacy and ('legacy_design_evaluation', key) not in lib._legacy}
    read.clear()
    lib.get(keys['radius']['preset'])
    assert keys['radius']['preset'] in read and keys['design']['default'] not in read


def test_the_index_keeps_the_rows_of_0x(legacy_root, tmp_path, monkeypatch):
    root, keys, _ = legacy_root
    index = tmp_path / 'state' / 'library-index.json'
    index.parent.mkdir()
    expected = library(root).list()
    assert library(root, index).list() == expected
    kept = json.loads(index.read_bytes())
    assert kept['context']['schema'] == library_index.INDEX_SCHEMA == 'eeglayoutlab-library-index/4'
    assert set(kept['legacy_radius']) == {row['id'] for row in expected['records']
                                          if row['dataset_id'] == 'legacy_radius'}
    assert kept['legacy_design_evaluation'][keys['design']['perturb']]['row'] is None  # listed without a row
    # A second process takes every row from the index and reads no record.
    reads: list[str] = []
    read_cache = RadiusCache.read_cache

    def counted(cache, key, *args, **kwargs):
        reads.append(key)
        return read_cache(cache, key, *args, **kwargs)

    monkeypatch.setattr(RadiusCache, 'read_cache', counted)
    assert library(root, index).list() == expected
    # (only the records that failed, which the index never keeps, are read again)
    assert set(reads) == {key for key in keys['radius'].values() if key not in kept['legacy_radius']
                          and (root / records.LEGACY_RECORD_DIRECTORIES['radius'] / key / 'cache.json').exists()}
    # The index is a cache: one of 0.x (``/3``; 1.0 is ``/4``, phase 4, slice 14) is not read, and the rows are read
    # again from their records and kept in 1.0's version.
    index.write_text(json.dumps({**kept, 'context': {**kept['context'], 'schema': 'eeglayoutlab-library-index/3'}}),
                     encoding='utf-8')
    reads.clear()
    assert library(root, index).list() == expected
    assert set(kept['legacy_radius']) <= set(reads)
    assert json.loads(index.read_bytes())['context']['schema'] == 'eeglayoutlab-library-index/4'


# --- What a record of 0.x is not, and what it still is (step 2) ----------------------------------------------------

def test_a_record_of_0x_is_exported_with_its_record_named_as_0x_named_it(legacy_root):
    from eeglayoutlab.jobs.bundle import LEGACY_REPRODUCTION, BundleError, experiment_bundle
    from eeglayoutlab.schemas import jsjson

    root, keys, _ = legacy_root
    lib = library(root)
    lib.list()
    for kind, name in (('radius', 'preset'), ('design', 'default')):
        record = lib.get(keys[kind][name])
        path = f"{records.LEGACY_RECORD_DIRECTORIES[kind]}/{keys[kind][name]}/cache.json"
        bundle = experiment_bundle(str(root), record)
        assert bundle['record'] == record and bundle['record_id'] == keys[kind][name]
        assert bundle['source'] == {'path': path, 'sha256': _sha256(root / path)}
        assert bundle['original_record'] == jsjson.parse((root / path).read_text(encoding='utf-8'))
        assert bundle['reproduction']['scope'] == LEGACY_REPRODUCTION
        # A row that names another file, or a record changed since, is refused as a row of its kind is.
        other = keys[kind]['other-code' if kind == 'radius' else 'noise']
        moved = ({**record, 'provenance': {**record['provenance'], 'file': path.replace(keys[kind][name], other)}}
                 if kind == 'radius' else
                 {**record, 'provenance': {**record['provenance'], 'design_result': {
                     **record['provenance']['design_result'], 'path': path.replace(keys[kind][name], other)}}})
        with pytest.raises(BundleError):
            experiment_bundle(str(root), moved)
    original = (root / path).read_bytes()
    (root / path).write_bytes(original + b' ')
    with pytest.raises(BundleError):
        experiment_bundle(str(root), record)


def test_the_editor_refuses_a_parent_of_0x(legacy_root):
    from eeglayoutlab.jobs.editor import LEGACY_PARENT, EditorContextError, EditorJobs

    root, keys, _ = legacy_root
    lib = library(root)
    lib.list()
    parent = lib.get(keys['radius']['preset'])
    with pytest.raises(EditorContextError, match=LEGACY_PARENT):
        EditorJobs._parent_digest({'action': 'preview'}, parent)
    # The same record in the data directory is a parent (or refused for what it is, not for where it is).
    try:
        EditorJobs._parent_digest({'action': 'preview'}, {**parent, 'dataset_id': 'cache'})
    except EditorContextError as error:
        assert str(error) != LEGACY_PARENT


def test_a_receipt_of_0x_reads_its_result_in_the_tree_of_0x_and_is_never_a_hit(tmp_path):
    import asyncio

    from eeglayoutlab.jobs.reception import SAVED_MISSING, ReceptionError

    from .reception_support import REQ, Fixture

    async def scenario():
        f = Fixture(tmp_path)
        try:
            await f.source.submit(REQ)
            job = await f.complete()
            original = job.result
            kind = {name: kind for kind, name in records.RECORD_DIRECTORIES.items()}[Path(job.directory).parent.name]
            target = tmp_path / records.LEGACY_RECORD_DIRECTORIES[kind] / job.key
            target.parent.mkdir(parents=True)
            shutil.move(job.directory, target)
            assert (await f.source.lookup(REQ))['hit'] is False  # never reused
            assert await f.source.saved_result(job.key, REQ) == original
            cache = json.loads((target / 'cache.json').read_bytes())
            cache['result_sha256'] = '0' * 64
            (target / 'cache.json').write_text(json.dumps(cache), encoding='utf-8')
            with pytest.raises(ReceptionError, match='校验失败'):
                await f.source.saved_result(job.key, REQ)
            shutil.rmtree(target)
            with pytest.raises(ReceptionError, match=SAVED_MISSING):
                await f.source.saved_result(job.key, REQ)
        finally:
            await f.aclose()
    asyncio.run(scenario())


def test_the_import_of_a_node_workspace_finds_a_result_in_either_tree(tmp_path):
    from eeglayoutlab.server.legacy_import import _has_result

    key = 'a' * 64
    for request, kind in (({}, 'source'), ({'mode': 'single'}, 'sourceV2')):
        receipt = {'key': key, 'request': request}
        assert not _has_result(str(tmp_path), receipt)
        legacy = tmp_path / records.LEGACY_RECORD_DIRECTORIES[kind] / key
        legacy.mkdir(parents=True)
        (legacy / 'cache.json').write_text('{}', encoding='utf-8')
        assert _has_result(str(tmp_path), receipt)
        shutil.rmtree(legacy)
        current = Path(RecordStore(str(tmp_path)).path(kind, key))
        current.mkdir(parents=True)
        (current / 'cache.json').write_text('{}', encoding='utf-8')
        assert _has_result(str(tmp_path), receipt)
        shutil.rmtree(current)


def test_a_search_of_0x_keeps_its_history_in_its_bundle(tmp_path):
    from eeglayoutlab.jobs.bundle import HISTORY_NOTE, LEGACY_REPRODUCTION, experiment_bundle

    from .bundle_support import HISTORY_REQUESTS, bundle_root

    root = tmp_path / 'root'
    keys = bundle_root(root, runtime_config(str(tmp_path)).python)
    lib = library(root)
    lib.list()
    before = {name: experiment_bundle(str(root), lib.get(keys['radius'][name])) for name in HISTORY_REQUESTS}
    to_legacy(root)
    lib = library(root)
    lib.list()
    for name, was in before.items():
        now = experiment_bundle(str(root), lib.get(keys['radius'][name]))
        assert was['search']['history_status'] != 'not_available_in_loaded_record', name
        assert now['search'] == was['search'] and now['snapshots'] == was['snapshots'], name
        assert now['reproduction']['scope'] == LEGACY_REPRODUCTION
        missing = any(s is not None and not s.get('xyzMm') for s in now['snapshots'])
        assert now['coordinate_note'] == (HISTORY_NOTE if now['search']['initial'] and missing else None), name


# --- The installed form (phase 4, slice 13, step 4) -----------------------------------------------------------------
# The installed form has no scientific root: its root is the package's resources and its data is the store's, and
# 0.x left its records in its installed root ``P/share/eeglayoutlab/root``, which the library reads while that
# folder's ``results/v2`` is a directory, and only the record trees there, never the data 0.x composed there.

LISTING = '''import json
from eeglayoutlab.jobs import runtime
from eeglayoutlab.jobs.library import Library
root = runtime.default_repository_root()
listing = Library(root, runtime.runtime_config(root)).list()
print(json.dumps({'root': root, 'legacy': runtime.legacy_root(root), 'listing': listing}))
'''


def _installed(legacy_root, tmp_path):
    """installed_support's prefix whose 0.x folder holds the fixture's records of 0.x, moved there, and a store that
    holds the root's data as package ``base`` (every file the fixture placed under ``data/external`` and
    ``results/v2``, the pointers and reports of its offline datasets too); with the checkout's listing of the same
    records."""
    from .installed_support import environment, fake_prefix, install, legacy_folder

    root, keys, _ = legacy_root
    listing = library(root).list()
    prefix = fake_prefix(tmp_path / 'P')
    folder = legacy_folder(prefix, source=root)
    files = sorted(path.relative_to(root).as_posix() for top in ('data/external', 'results/v2')
                   for path in (root / top).rglob('*') if path.is_file())
    store = tmp_path / 'store'
    install(root, store, 'base', files)
    return prefix, folder, keys, listing, environment(EEGLAYOUTLAB_DATA_DIR=str(store))


def _legacy_rows(listing: dict) -> dict:
    return {dataset: [row for row in listing['records'] if row['dataset_id'] == dataset]
            for dataset in ('legacy_radius', 'legacy_design_evaluation')}


def test_in_the_installed_form_the_records_0x_left_in_its_folder_are_listed_and_its_data_is_never_read(
        legacy_root, tmp_path):
    prefix, folder, keys, checkout, env = _installed(legacy_root, tmp_path)
    run = prefix.run(LISTING, env=env)
    assert run.returncode == 0, run.stderr
    found = json.loads(run.stdout)
    assert found['root'] == os.path.realpath(prefix.root) and found['legacy'] == os.path.realpath(folder)
    rows = _legacy_rows(found['listing'])
    assert rows == _legacy_rows(checkout) and all(rows.values())
    assert keys['radius']['preset'] in {row['id'] for row in rows['legacy_radius']}
    assert keys['design']['default'] in {row['id'] for row in rows['legacy_design_evaluation']}
    failed = [warning for warning in checkout['warnings'] if warning.startswith('一条 0.3 及更早版本的记录未载入：')]
    assert len([w for w in found['listing']['warnings'] if w.startswith('一条 0.3 及更早版本的记录未载入：')]) == len(failed)
    # The data 0.x composed in its installed root, in results/v2 and beside it, is not read: pointers and files that
    # name other bytes change nothing (the store's are read), and the folder is left as it was.
    for relative in ('results/v2/current_multiregion_bank.json', 'results/v2/current_surface_admissibility.json',
                     'results/v2/current_strict_area_budget_study.json', 'data/external/candidates.npz',
                     'data/external/report.json', 'configs/ernie_fem_point_pilot.json'):
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_text('{"composed": "by 0.x"}', encoding='utf-8')
    before = tree_state(prefix.path)
    run = prefix.run(LISTING, env=env)
    assert run.returncode == 0, run.stderr
    assert _legacy_rows(json.loads(run.stdout)['listing']) == rows
    assert tree_state(prefix.path) == before


def test_in_the_installed_form_without_the_folder_of_0x_there_are_no_records_of_0x(legacy_root, tmp_path):
    prefix, folder, _, _, env = _installed(legacy_root, tmp_path)
    for gone in (lambda: shutil.rmtree(folder / 'results/v2'), lambda: shutil.rmtree(folder)):
        gone()
        run = prefix.run(LISTING, env=env)
        assert run.returncode == 0, run.stderr
        found = json.loads(run.stdout)
        assert found['legacy'] is None
        assert _legacy_rows(found['listing']) == {'legacy_radius': [], 'legacy_design_evaluation': []}
        counts = {d['id']: d['count'] for d in found['listing']['datasets']}
        assert counts['legacy_radius'] == counts['legacy_design_evaluation'] == 0
        assert not any(w.startswith('一条 0.3 及更早版本的记录未载入：') for w in found['listing']['warnings'])
