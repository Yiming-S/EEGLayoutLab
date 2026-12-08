"""The library's persistent index (``eeglayoutlab.jobs.library_index``, no Node counterpart): a library that takes
its rows from the index answers as one that reads and checks every record, byte for byte and type for type.

- On the synthetic root of the parity tests (library_support.library_root), a second library reads only the records
  the index does not keep (those that failed); its listing, ``get`` texts, layout shapes and rows (``repr``, so an
  integer stays an integer) are those of a library without an index, and the index is not written again.
- A record whose file moved in any way (a write under the same modification time and size, a touch, a replacement)
  is read again, and a removed one leaves the index, within a process and across processes. A coordinate
  evaluation whose row read the strict-area reference report is read again when the report changes or no longer
  checks; one without a row did not read it and is still taken.
- The whole index counts only in its context (schema, root, code, Python and pydantic, previous search versions);
  a file that does not parse or has another shape is read as empty, and an entry of another shape is skipped alone.
- A write that fails is ignored and not tried again before the next change; the temporaries of an interrupted write
  are removed; ``plain`` admits only what ``json`` gives back unchanged.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
from typing import Any, Callable, Optional
import uuid

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs import library as library_module, library_index  # noqa: E402
from eeglayoutlab.jobs.identity import UNDEFINED  # noqa: E402
from eeglayoutlab.jobs.library import Library  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusCache  # noqa: E402
from eeglayoutlab.jobs.reception_records import _read_stamp  # noqa: E402
from eeglayoutlab.jobs.records import RecordError, RecordStore  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402

from .library_support import CURRENT_POINTER, area_report, library_root, offline_datasets, write  # noqa: E402
from .test_library_memo import bump, design_file, rewrite_in_place  # noqa: E402
from .test_radius_previous_version import DIGESTS, V9, compat_jobs, write_old  # noqa: E402

# The records of library_root that the index keeps, and those it cannot (they fail; ``missing`` has no file). As
# root, the record without read permission is read.
KEPT_RADIUS = ('preset', 'whole', 'spatial', 'prior', 'prior-iid', 'other-code', 'changed-input', 'old-algorithm',
               'no-provenance')
FAILED_RADIUS = ('bad-checksum', 'malformed') + (('unreadable',) if os.geteuid() != 0 else ())
READ_REFERENCE = ('default', 'noise', 'scenario', 'head', 'prior', 'robustness')
KEPT_DESIGN = READ_REFERENCE + ('perturb',)
FAILED_DESIGN = ('checksum', 'identity', 'metrics')


def built(tmp_path: Path) -> tuple[Path, dict]:
    root = tmp_path / 'root'
    return root, library_root(root, runtime_config(str(tmp_path)).python)


def library(root: Path, index: Optional[Path] = None) -> Library:
    return Library(str(root), runtime_config(str(root)), index=None if index is None else str(index))


def state(lib: Library) -> tuple:
    """What a library answers: its listing, the ``get`` text and layout shape of every listed radius record and
    coordinate evaluation (the rows the index keeps), and its rows as Python values."""
    listing = lib.list()
    ids = [row['id'] for row in listing['records'] if row['dataset_id'] in library_index.DATASETS]
    return (jsjson.stringify(listing), {id: jsjson.stringify(lib.get(id)) for id in ids},
            {id: lib.layout_shape(id) for id in ids}, {key: repr(row) for key, row in lib.records.items()})


def stored(index: Path) -> dict:
    return json.loads(index.read_bytes())


def names(keys: dict, kind: str, chosen: tuple) -> set:
    return {keys[kind][name] for name in chosen}


class Reads:
    """The keys every library reads from now on: radius records (``RadiusCache.read_cache``) and coordinate
    evaluations (``_design_record``)."""

    def __init__(self, monkeypatch):
        self.radius: list[str] = []
        self.design: list[str] = []
        read_cache, design_record = RadiusCache.read_cache, library_module._design_record

        def radius(cache: RadiusCache, key: str, *args: Any, **kwargs: Any) -> Any:
            self.radius.append(key)
            return read_cache(cache, key, *args, **kwargs)

        def design(root: str, key: str, *args: Any, **kwargs: Any) -> Any:
            self.design.append(key)
            return design_record(root, key, *args, **kwargs)

        monkeypatch.setattr(RadiusCache, 'read_cache', radius)
        monkeypatch.setattr(library_module, '_design_record', design)


def first_listing(root: Path, index: Path, monkeypatch) -> tuple[Library, set, set]:
    """A library on ``index`` after its first listing, and the keys that listing read (a ``get`` reads the record
    it returns)."""
    reads = Reads(monkeypatch)
    lib = library(root, index)
    lib.list()
    return lib, set(reads.radius), set(reads.design)


@pytest.fixture
def indexed(tmp_path):
    """A root, its keys, what a library without an index answers, and the index a first library wrote."""
    root, keys = built(tmp_path)
    expected = state(library(root))
    index = tmp_path / 'state' / 'library-index.json'
    index.parent.mkdir()
    assert state(library(root, index)) == expected
    return root, keys, expected, index


# --- Taking rows from the index -----------------------------------------------------------------------------------

def test_a_library_from_the_index_answers_as_one_that_reads_every_record(indexed, monkeypatch):
    root, keys, expected, index = indexed
    kept = stored(index)
    assert set(kept) == {'context', 'cache', 'design_evaluation'}
    assert set(kept['cache']) == names(keys, 'radius', KEPT_RADIUS)
    assert set(kept['design_evaluation']) == names(keys, 'design', KEPT_DESIGN)
    assert kept['design_evaluation'][keys['design']['perturb']]['row'] is None
    assert [name for name in KEPT_DESIGN if kept['design_evaluation'][keys['design'][name]]['reference']] == list(
        READ_REFERENCE)
    before = index.stat()
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert radius == names(keys, 'radius', FAILED_RADIUS) and design == names(keys, 'design', FAILED_DESIGN)
    # The layout shapes came with the rows (a record without a layout has none to keep and reads its file).
    shapes = Reads(monkeypatch)
    assert {key: lib.layout_shape(key) for key in names(keys, 'radius', KEPT_RADIUS)} == {
        key: expected[2][key] for key in names(keys, 'radius', KEPT_RADIUS)}
    assert shapes.radius == [keys['radius']['whole']]
    assert state(lib) == expected
    # Nothing was built or dropped: the index is not written again.
    after = index.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def test_a_get_before_the_first_listing_takes_its_rows_and_leaves_the_rest_for_the_listing(indexed, monkeypatch):
    root, keys, expected, index = indexed
    record = keys['design']['noise']
    before = index.stat()
    reads = Reads(monkeypatch)
    lib = library(root, index)
    assert jsjson.stringify(lib.get(record)) == expected[1][record]
    lib.list()
    assert set(reads.radius) == names(keys, 'radius', FAILED_RADIUS)
    assert set(reads.design) == names(keys, 'design', FAILED_DESIGN)
    assert state(lib) == expected
    assert index.stat().st_mtime_ns == before.st_mtime_ns


def _finished_later(data: bytes) -> bytes:
    """The same bytes with the seconds of ``finished_at`` changed: another row of the same size."""
    changed, count = re.subn(rb'("finished_at": ?"[^"]*)0Z"', rb'\g<1>9Z"', data)
    assert count == 1
    return changed


def _replace(file: Path) -> None:
    """The same bytes and modification time in another file (another inode)."""
    copy = file.with_name('copy.json')
    shutil.copy2(file, copy)
    os.replace(copy, file)


CHANGES: dict[str, Callable[[Path], None]] = {
    'rewritten under the same modification time and size': lambda file: rewrite_in_place(
        file, _finished_later(file.read_bytes())),
    'touched': bump,
    'replaced': _replace,
}


@pytest.mark.parametrize('kind,name', [('radius', 'preset'), ('design', 'noise')])
@pytest.mark.parametrize('change', list(CHANGES))
def test_a_record_whose_file_moved_is_read_again(indexed, monkeypatch, kind, name, change):
    root, keys, expected, index = indexed
    key = keys[kind][name]
    file = root / f'results/v2/local_app_jobs/{key}/cache.json' if kind == 'radius' else design_file(root, key)
    CHANGES[change](file)
    now = state(library(root))
    if change.startswith('rewritten'):
        assert now[1][key] != expected[1][key] and '9Z' in now[1][key]
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert (radius if kind == 'radius' else design) == {key} | names(
        keys, kind, FAILED_RADIUS if kind == 'radius' else FAILED_DESIGN)
    assert state(lib) == now
    # The index keeps the row at the new stamp.
    entry = stored(index)['cache' if kind == 'radius' else 'design_evaluation'][key]
    assert tuple(entry['stamp']) == _read_stamp(os.stat(file))


@pytest.mark.parametrize('kind,name', [('radius', 'preset'), ('design', 'noise')])
def test_a_record_whose_file_reading_could_not_reach_is_not_taken(indexed, monkeypatch, kind, name):
    """A row is taken only for a file inside the root (``RecordStore.contained``), as reading it requires."""
    root, keys, expected, index = indexed
    key = keys[kind][name]
    contained = RecordStore.contained

    def leaves(store: RecordStore, path: str) -> str:
        if f'/{key}/' in path:
            raise RecordError('Record path leaves the repository.')
        return contained(store, path)

    monkeypatch.setattr(RecordStore, 'contained', leaves)
    now = state(library(root))
    assert key not in now[1] and now[0] != expected[0]
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert key in (radius if kind == 'radius' else design)
    assert state(lib) == now


def test_a_removed_record_leaves_the_index(indexed):
    root, keys, _, index = indexed
    lib = library(root, index)
    lib.list()

    def remove(name: str, kind: str) -> str:
        key = keys[kind][name]
        directory = 'local_app_jobs' if kind == 'radius' else 'design_evaluation_jobs'
        shutil.rmtree(root / f'results/v2/{directory}/{key}')
        return key

    # Within the process ...
    gone = [remove('spatial', 'radius'), remove('noise', 'design')]
    lib.list()
    kept = stored(index)
    assert gone[0] not in kept['cache'] and gone[1] not in kept['design_evaluation']
    assert len(kept['cache']) == len(KEPT_RADIUS) - 1 and len(kept['design_evaluation']) == len(KEPT_DESIGN) - 1
    # ... and between processes: the entries not taken by the first full refresh are dropped.
    gone = [remove('prior', 'radius'), remove('perturb', 'design')]
    assert state(library(root, index)) == state(library(root))
    kept = stored(index)
    assert gone[0] not in kept['cache'] and gone[1] not in kept['design_evaluation']
    assert len(kept['cache']) == len(KEPT_RADIUS) - 2 and len(kept['design_evaluation']) == len(KEPT_DESIGN) - 2


def _reference_changed(root: Path) -> None:
    report = area_report()
    report['baseline']['reference_xyz_mm'][0][0] += 1.0
    offline_datasets(root, current=report)


def _reference_unchecked(root: Path) -> None:
    pointer = json.loads((root / CURRENT_POINTER).read_bytes())
    report = area_report()
    report['baseline']['reference_xyz_mm'][0][0] += 1.0
    write(root, pointer['report'], report)


@pytest.mark.parametrize('change', [_reference_changed, _reference_unchecked])
def test_a_changed_reference_report_reads_the_evaluations_that_read_it_again(indexed, monkeypatch, change):
    root, keys, expected, index = indexed
    change(root)
    now = state(library(root))
    assert now[1].get(keys['design']['default']) != expected[1][keys['design']['default']]
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert design == names(keys, 'design', READ_REFERENCE + FAILED_DESIGN)
    assert radius == names(keys, 'radius', FAILED_RADIUS)
    assert state(lib) == now


# --- What the index counts in -------------------------------------------------------------------------------------

@pytest.mark.parametrize('member', ['schema', 'root', 'code', 'python', 'pydantic', 'previous_search'])
def test_an_index_of_another_context_is_read_as_empty(indexed, monkeypatch, member):
    root, keys, expected, index = indexed
    value = stored(index)
    context = value['context']
    index.write_text(json.dumps({**value, 'context': {**context, member: 'another'}}))
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert radius == names(keys, 'radius', KEPT_RADIUS + FAILED_RADIUS)
    assert design == names(keys, 'design', KEPT_DESIGN + FAILED_DESIGN)
    assert state(lib) == expected
    assert stored(index) == value


def test_the_context_follows_the_code_and_the_previous_search_versions(tmp_path, monkeypatch):
    package = tmp_path / 'package'
    (package / 'jobs').mkdir(parents=True)
    (package / 'jobs' / 'library_index.py').write_text('index')
    (package / 'a.py').write_text('a')
    monkeypatch.setattr(library_index, '__file__', str(package / 'jobs' / 'library_index.py'))

    def digest() -> str:
        monkeypatch.setattr(library_index, '_code', None)
        return library_index._code_digest()

    first = digest()
    assert len(first) == 64
    (package / '__pycache__').mkdir()
    (package / '__pycache__' / 'a.cpython-312.pyc').write_bytes(b'compiled')
    (package / 'b.pyc').write_bytes(b'compiled')
    assert digest() == first
    (package / 'a.py').write_text('b')
    assert digest() != first
    (package / 'a.py').write_text('a')
    assert digest() == first
    (package / 'a.py').rename(package / 'c.py')
    assert digest() != first
    # Once per process.
    (package / 'c.py').rename(package / 'a.py')
    assert library_index._code_digest() != first
    context = library_index.context('/root', {'versions': []})
    assert context['code'] == library_index._code and context['root'] == '/root'
    assert context['previous_search'] == jsjson.sha256_hex({'versions': []})
    assert library_index.context('/root', None)['previous_search'] != context['previous_search']


def _shaped(change: Callable[[dict], Any]) -> Callable[[dict], bytes]:
    def data(value: dict) -> bytes:
        value = json.loads(json.dumps(value))
        changed = change(value)
        return json.dumps(value if changed is None else changed).encode('ascii')
    return data


UNREADABLE: dict[str, Callable[[dict], bytes]] = {
    'empty': lambda value: b'',
    'truncated': lambda value: json.dumps(value).encode('ascii')[:-1],
    'not UTF-8': lambda value: b'\xff\xfe{}',
    'nested past the recursion limit': lambda value: b'[' * 100_000 + b']' * 100_000,
    'a list': _shaped(lambda value: [value]),
    'without a context': _shaped(lambda value: value.pop('context') and None),
    'a dataset of another shape': _shaped(lambda value: value.update(cache=list(value['cache']))),
    'a dataset missing': _shaped(lambda value: value.pop('design_evaluation') and None),
}


@pytest.mark.parametrize('content', list(UNREADABLE))
def test_an_index_that_does_not_parse_or_has_another_shape_is_read_as_empty(indexed, monkeypatch, content):
    root, keys, expected, index = indexed
    value = stored(index)
    index.write_bytes(UNREADABLE[content](value))
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert radius == names(keys, 'radius', KEPT_RADIUS + FAILED_RADIUS)
    assert design == names(keys, 'design', KEPT_DESIGN + FAILED_DESIGN)
    assert state(lib) == expected
    assert stored(index) == value


def _set(**members: Any) -> Callable[[dict], Any]:
    return lambda entry: {**entry, **members}


def _without(name: str) -> Callable[[dict], Any]:
    return lambda entry: {member: value for member, value in entry.items() if member != name}


# Each makes the entry of one record another value; those a row or memo would take as it is change an answer.
ENTRIES: dict[str, tuple[str, str, Callable[[dict], Any]]] = {
    'a short stamp': ('cache', 'preset', lambda entry: {**entry, 'stamp': entry['stamp'][:7]}),
    'a stamp of booleans': ('cache', 'preset', _set(stamp=[True] * 8)),
    'a stamp of floats': ('cache', 'preset', lambda entry: {**entry, 'stamp': [float(v) for v in entry['stamp']]}),
    'no stamp': ('cache', 'preset', _without('stamp')),
    'a row not an object': ('cache', 'preset', _set(row=[])),
    'no row': ('cache', 'preset', _without('row')),
    'inputs not an object': ('cache', 'preset', _set(inputs=[])),
    'a layout flag not a boolean': ('cache', 'preset', lambda entry: {**entry, 'layout': ['yes', 64]}),
    'a layout of three': ('cache', 'preset', _set(layout=[True, 64, 0])),
    'not an object': ('cache', 'preset', lambda entry: [entry]),
    'a coordinate row not an object': ('design_evaluation', 'noise', _set(row='row')),
    'a reference not a string': ('design_evaluation', 'noise', _set(reference=1)),
    'a coordinate stamp missing': ('design_evaluation', 'noise', _without('stamp')),
    'a coordinate entry not an object': ('design_evaluation', 'noise', lambda entry: None),
}


@pytest.mark.parametrize('entry', list(ENTRIES))
def test_an_entry_of_another_shape_is_skipped_alone(indexed, monkeypatch, entry):
    root, keys, expected, index = indexed
    dataset, name, change = ENTRIES[entry]
    key = keys['radius' if dataset == 'cache' else 'design'][name]
    value = stored(index)
    value[dataset][key] = change(value[dataset][key])
    index.write_text(json.dumps(value))
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert radius == names(keys, 'radius', FAILED_RADIUS) | ({key} if dataset == 'cache' else set())
    assert design == names(keys, 'design', FAILED_DESIGN) | ({key} if dataset != 'cache' else set())
    assert state(lib) == expected


@pytest.mark.parametrize('previous', ['kept', 'a number'])
def test_a_previous_versions_success_keeps_its_version_check(tmp_path, monkeypatch, previous):
    """0.3.0: the library's ``compatible`` of a previous search version's success reads which version's success the
    record is (``previous_version``); the index keeps it with the row, and an entry whose value is not a digest or
    ``None`` is not taken."""
    jobs, provenance = compat_jobs(tmp_path)
    try:
        key, _, _ = write_old(tmp_path, jobs, provenance, version=V9)
        index = tmp_path / 'library-index.json'

        def listed() -> Library:
            lib = Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs, index=str(index))
            lib.list()
            return lib

        expected = jsjson.stringify(Library(str(tmp_path), runtime_config(str(tmp_path)), radius=jobs).list())
        assert jsjson.stringify(listed().list()) == expected
        value = stored(index)
        assert value['cache'][key]['previous'] == DIGESTS[V9] and value['cache'][key]['row']['compatible'] is True
        if previous == 'a number':
            value['cache'][key]['previous'] = 1
            index.write_text(json.dumps(value))
        reads = Reads(monkeypatch)
        lib = listed()
        assert (key in reads.radius) == (previous == 'a number')
        assert jsjson.stringify(lib.list()) == expected
        assert {row['id']: row['compatible'] for row in lib.list()['records']}[key] is True
    finally:
        jobs.dispose()


def test_an_entry_of_a_stamp_not_the_files_is_not_taken(indexed, monkeypatch):
    root, keys, expected, index = indexed
    value = stored(index)
    for dataset, key in (('cache', keys['radius']['preset']), ('design_evaluation', keys['design']['noise'])):
        value[dataset][key]['stamp'][7] += 1  # the change time
    index.write_text(json.dumps(value))
    lib, radius, design = first_listing(root, index, monkeypatch)
    assert radius == names(keys, 'radius', FAILED_RADIUS + ('preset',))
    assert design == names(keys, 'design', FAILED_DESIGN + ('noise',))
    assert state(lib) == expected


# --- Writing ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('where', ['a directory that does not exist', 'a directory'])
def test_an_index_that_cannot_be_written_is_ignored_until_the_next_change(tmp_path, monkeypatch, where):
    root, keys = built(tmp_path)
    expected = state(library(root))
    index = tmp_path / 'state' / 'library-index.json'
    if where == 'a directory':
        index.mkdir(parents=True)
    saves = []
    save = library_index.save

    def counted(*args: Any) -> bool:
        written = save(*args)
        saves.append(written)
        return written

    monkeypatch.setattr(library_index, 'save', counted)
    lib = library(root, index)
    assert state(lib) == expected and saves == [False]
    assert index.is_dir() if where == 'a directory' else not index.parent.exists()
    if where == 'a directory':
        assert [path.name for path in index.parent.iterdir()] == ['library-index.json']
    lib.list()
    assert saves == [False]
    bump(root / f'results/v2/local_app_jobs/{keys["radius"]["preset"]}/cache.json')
    lib.list()
    assert saves == [False, False]


def test_temporaries_of_an_interrupted_write_are_removed(tmp_path):
    root, _ = built(tmp_path)
    directory = tmp_path / 'state'
    directory.mkdir()
    index = directory / 'library-index.json'
    leftovers = [directory / f'library-index.json.{uuid.uuid4()}.tmp' for _ in range(2)]
    others = [directory / 'library-index.json.notes.tmp', directory / f'queue.json.{uuid.uuid4()}.tmp',
              directory / f'library-index.json.{uuid.uuid4()}.tmp.bak',
              directory / f'library-index.json{uuid.uuid4()}.tmp']
    for file in leftovers + others:
        file.write_bytes(b'{')
    library(root, index).list()
    assert sorted(path.name for path in directory.iterdir()) == sorted(['library-index.json',
                                                                        *(file.name for file in others)])


def test_the_index_holds_python_values_as_they_were(indexed):
    """Integers of ``normalize_request`` stay integers, floats floats, key order is kept."""
    root, keys, _, index = indexed
    fresh = library(root)
    fresh.list()
    for dataset in ('cache', 'design_evaluation'):
        for key, entry in stored(index)[dataset].items():
            if entry['row'] is not None:
                assert repr(entry['row']) == repr(fresh.records[key])
    assert isinstance(stored(index)['cache'][keys['radius']['preset']]['row']['region_count'], int)


def test_plain_admits_only_what_json_gives_back_unchanged():
    assert library_index.plain({'a': [1, 2.5, -0.0, 'x', None, True, {'b': []}]})
    deep: list = []
    for _ in range(10_000):
        deep = [deep]
    assert library_index.plain(deep)
    for value in ((1, 2), {'a': (1,)}, {1: 'x'}, UNDEFINED, [{'a': UNDEFINED}], {'a': {1, 2}}, b'bytes',
                  [[[{'a': [object()]}]]]):
        assert not library_index.plain(value), value
