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
    assert all(warning.startswith('一条0.x记录未载入：') for warning in listing['warnings'])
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
    root, _, _ = legacy_root

    class InRoot(records.RecordLayout):
        in_root = True

    monkeypatch.setattr(records, 'LAYOUT', InRoot())
    assert records.legacy_store(str(root)) is None
    listing = library(root).list()
    assert not any(row['dataset_id'].startswith('legacy') for row in listing['records'])
    assert [d['id'] for d in listing['datasets']] == [d['id'] for d in DATASETS]


def test_the_index_keeps_the_rows_of_0x(legacy_root, tmp_path, monkeypatch):
    root, keys, _ = legacy_root
    index = tmp_path / 'state' / 'library-index.json'
    index.parent.mkdir()
    expected = library(root).list()
    assert library(root, index).list() == expected
    kept = json.loads(index.read_bytes())
    assert kept['context']['schema'] == library_index.INDEX_SCHEMA == 'eeglayoutlab-library-index/3'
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
