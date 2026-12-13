"""Batch 2 service speedups that change no byte: ``Library.get(id)`` refreshes only what that id depends on
(``Library._refresh_for``), ``reception_layouts`` keeps its rows by file stamp and report digest, and
``editor_records.parents`` reads a radius parent's layout from what its row was built with (``Library.layout_shape``).

- ``get`` is compared with a full ``refresh()`` followed by the lookup (``get(id, refresh=False)``): cold and after
  a listing on the library roots of test_library.py (every record kind and failure, the broken offline datasets, a
  root without code, ids in two datasets), and on libraries that live through the same changes (a new, removed,
  unreadable or rewritten file, a changed forward input or code file, a changed offline report, ids in two
  datasets and back). A later ``list()``, warnings included, is the one of a library that refreshed in full, and
  so is the order of its rows, which the listing's stable sort keeps among rows it ties on.
- ``reception_layouts`` gives the bytes of the loop it replaces (``design_reception_record`` for every key), builds
  only a record whose file or report changed, and repeats every failure's warning, in order, on every call.
- ``parents`` gives the rows of its old loop (``get(id, refresh=False)`` for every candidate) without reading an
  unchanged radius record, and ``layout_shape`` answers (or raises) as that read does when the file changed after the
  listing.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
from typing import Any

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs import library as library_module, reception_records  # noqa: E402
from eeglayoutlab.jobs.editor_records import _k_count, _length, _opt, parents  # noqa: E402
from eeglayoutlab.jobs.identity import UNDEFINED, _same, js_truthy  # noqa: E402
from eeglayoutlab.jobs.library import INPUT_WARNING, Library  # noqa: E402
from eeglayoutlab.jobs.reception_records import (  # noqa: E402
    K_MIN, _k_search, _option, design_reception_record, reception_layouts, summary,
)
from eeglayoutlab.jobs.records import KEY, node_message  # noqa: E402
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402

from .editor_support import editor_root  # noqa: E402
from .key_parity_support import SPATIAL  # noqa: E402
from .library_support import (  # noqa: E402
    BROKEN, CURRENT_POINTER, area_report, broken_offline, cache_path, code_tree, design_record, design_request,
    forward_inputs, library_root, offline_datasets, radius_result, sha, write, write_cache,
)
from .test_editor_k import k_parents  # noqa: E402
from .test_library_memo import bump, rewrite_in_place  # noqa: E402
from .key_parity_support import DESIGN_JOBS, RADIUS_JOBS  # the record trees, by the layout in force

UNREADABLE_OK = not hasattr(os, 'geteuid') or os.geteuid() == 0
EXTRA_IDS = ['0' * 64, 'A' * 64, '../cache.json', 7, None]
NEW_REQUEST = {'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}


def outcome(call) -> tuple:
    """A call's ``JSON.stringify`` text, or its failure as the library's warnings write it."""
    try:
        return 'ok', jsjson.stringify(call())
    except Exception as error:  # noqa: BLE001
        return type(error).__name__, node_message(error)


def full(library: Library, id) -> dict:
    """``get(id)`` as before: an id that is not a key is ``None``, any other a full refresh, then the lookup."""
    if not (isinstance(id, str) and KEY.fullmatch(id)):
        return None
    library.refresh()
    return library.get(id, refresh=False)


def library_of(root: Path) -> Library:
    return Library(str(root), runtime_config(str(root)))


def offline_ids(library: Library) -> list:
    """The ids of the offline records ``library`` lists."""
    listed = outcome(library.list)
    return [row['id'] for row in jsjson.parse(listed[1])['records']
            if row['dataset_id'] in ('offline_radius', 'historical_area', 'strict_area')] if listed[0] == 'ok' else []


def ids_of(root: Path, offline: int = 100) -> list:
    """``EXTRA_IDS``, every record directory's key and at most ``offline`` of the offline records a fresh listing
    has (69 alike on a library root)."""
    library = library_of(root)
    return list(dict.fromkeys([*EXTRA_IDS, *library.store.keys('radius'), *library.store.keys('design'),
                               *offline_ids(library)[:offline]]))


def colliding(root: Path) -> list[Path]:
    """A radius directory named after an offline record (a copy of a radius record, its ``key`` changed: it reads,
    but its key is not its request's) and a coordinate directory named after a radius record (a copy of an
    evaluation, which then fails its identity check)."""
    listed = jsjson.parse(outcome(library_of(root).list)[1])['records']
    offline = next(row['id'] for row in listed if row['dataset_id'] == 'strict_area')
    radius = next(row['id'] for row in listed if row['dataset_id'] == 'cache' and row['status'] == 'completed')
    design = next(row['id'] for row in listed if row['dataset_id'] == 'design_evaluation')
    cache = jsjson.parse((root / cache_path(radius)).read_text(encoding='utf-8'))
    write(root, cache_path(offline), {**cache, 'key': offline})
    evaluation = jsjson.parse((root / f'{DESIGN_JOBS}/{design}/cache.json').read_text('utf-8'))
    write(root, f'{DESIGN_JOBS}/{radius}/cache.json', {**evaluation, 'key': radius})
    return [root / f'{RADIUS_JOBS}/{offline}', root / f'{DESIGN_JOBS}/{radius}']


@pytest.fixture(scope='module')
def roots(tmp_path_factory) -> dict:
    base = tmp_path_factory.mktemp('targeted')
    python = runtime_config(str(base)).python
    library_root(base / 'base', python)
    (base / 'bare').mkdir()
    (base / 'minimal').mkdir()
    code_tree(base / 'minimal')
    forward_inputs(base / 'minimal')
    for kind in BROKEN:
        broken_offline(base / f'broken-{kind}', kind)
    library_root(base / 'collide', python)
    colliding(base / 'collide')
    names = ['base', 'bare', 'minimal', *(f'broken-{kind}' for kind in BROKEN), 'collide']
    return {name: base / name for name in names}


@pytest.mark.parametrize('name', ['base', 'bare', 'minimal', *(f'broken-{kind}' for kind in BROKEN), 'collide'])
def test_a_get_answers_as_after_a_full_refresh(roots, name):
    """Cold (a fresh library each) and after a listing, every id answers (or fails) as a full refresh followed by
    the lookup; a library that only ever got ids then lists as a fresh one."""
    root = roots[name]
    ids = ids_of(root, 3 if name == 'collide' else 100)  # with an id in two datasets, every get refreshes in full
    listed, refreshed, cold = library_of(root), library_of(root), library_of(root)
    for library in (listed, refreshed):
        outcome(library.list)
    for id in ids:
        expected = outcome(lambda: full(refreshed, id))
        assert outcome(lambda: cold.get(id)) == outcome(lambda: listed.get(id)) == expected, id
    # The first get of a process, for each kind of id (the offline datasets are 69 records alike).
    offline = offline_ids(refreshed)
    sample = [id for id in ids if id not in offline or id in offline[:3]]
    if name == 'collide':  # the ids in two datasets and a few others
        radius, design = set(refreshed.store.keys('radius')), set(refreshed.store.keys('design'))
        loaded = set().union(*refreshed._offline_ids.values())
        shared = (radius & design) | (radius & loaded) | (design & loaded)
        assert len(shared) == 2
        sample = [*EXTRA_IDS[:2], *shared, *sorted(radius - shared)[:2], *sorted(design - shared)[:2], offline[0]]
    for id in sample:
        assert outcome(lambda: library_of(root).get(id)) == outcome(lambda: full(library_of(root), id)), id
    fresh = outcome(library_of(root).list)
    for library in (cold, listed, refreshed):
        assert outcome(library.list) == fresh
    if name == 'bare':  # no package: the service's own code (slice 13), then the first input the root lacks
        assert fresh[0] == 'FileNotFoundError' and 'results/v2/current_multiregion_bank.json' in fresh[1]
    if name == 'collide':
        assert '一条坐标评价记录未载入：设计记录身份校验失败' in fresh[1]


def test_a_get_reads_only_its_own_record(roots, monkeypatch):
    """After a listing, ``get`` reads its own record and those a listing reads again (the keys without a row, which a
    full refresh would add: here records that fail on every refresh), not every record. The first ``get`` of a
    process, with no row yet, and a ``get`` with an id in two datasets read them all, as a full refresh."""
    listed = jsjson.parse(outcome(library_of(roots['base']).list)[1])['records']
    radius = next(row['id'] for row in listed if row['dataset_id'] == 'cache' and row['compatible'])
    design = next(row['id'] for row in listed if row['dataset_id'] == 'design_evaluation')
    offline = next(row['id'] for row in listed if row['dataset_id'] == 'offline_radius')
    reads, built = [], []
    build = library_module.design_reception_record
    monkeypatch.setattr(library_module, 'design_reception_record',
                        lambda root, key, *args, **options: (built.append(key), build(root, key, *args, **options))[1])

    def watched(name: str) -> Library:
        library = library_of(roots[name])
        read_cache = library.radius.read_cache
        monkeypatch.setattr(library.radius, 'read_cache',
                            lambda key, request=None: (reads.append(key), read_cache(key, request))[1])
        return library

    def reads_of(library: Library, call) -> tuple:
        reads.clear()
        built.clear()
        call(library)
        return sorted(reads), sorted(built)

    library = watched('base')
    library.list()
    again = reads_of(library, Library.list)
    assert len(again[0]) + len(again[1]) < len(library.store.keys('radius')) + len(library.store.keys('design')) / 2
    assert reads_of(library, lambda library: library.get(radius)) == (sorted([*again[0], radius]), again[1])
    assert reads_of(library, lambda library: library.get(design)) == (again[0], sorted([*again[1], design]))
    assert reads_of(library, lambda library: library.get(offline)) == again
    assert reads_of(library, lambda library: library.get('0' * 64)) == again
    for name in ('base', 'collide'):
        refreshed, rebuilt = reads_of(watched(name), Library.refresh)
        assert reads_of(watched(name), lambda library: library.get(radius)) == (sorted([*refreshed, radius]), rebuilt)


def test_a_get_adds_rows_in_the_order_of_a_full_refresh(tmp_path):
    """The listing's sort is stable, so rows its comparator ties on (no ``finished_at``, one label) keep the order of
    ``records``: the order a full refresh adds rows in. A ``get`` that comes first, in a new library or once new
    records are saved after a listing, adds every row a full refresh would add, as it would, and the libraries then
    list alike."""
    root = tmp_path / 'root'
    keys = library_root(root, runtime_config(str(tmp_path)).python)
    for seed in range(4):
        design_record(root, design_request('tie', seed=40.0 + seed), finished_at=None)
    fresh = outcome(library_of(root).list)
    tied = [row['id'] for row in jsjson.parse(fresh[1])['records'] if row['label'] == 'tie']
    assert len(tied) == 4
    for id in (tied[-1], tied[1]):
        library = library_of(root)
        assert library.get(id)['id'] == id
        assert outcome(library.list) == fresh

    # After a listing: a new radius record and evaluations under its label, none with finished_at; the last of them
    # is got first.
    targeted, refreshed = library_of(root), library_of(root)
    for library in (targeted, refreshed):
        library.list()
    new = targeted.radius.identity_for(NEW_REQUEST)[1]
    write_cache(root, new, NEW_REQUEST, radius_result(NEW_REQUEST, keys['provenance']))
    label = library_of(root).get(new)['label']
    created = {design_record(root, design_request(label, seed=50.0 + seed), finished_at=None) for seed in range(3)}
    order = [new, *(key for key in targeted.store.keys('design') if key in created)]
    assert outcome(lambda: targeted.get(order[-1])) == outcome(lambda: full(refreshed, order[-1]))
    listing = outcome(targeted.list)
    assert listing == outcome(refreshed.list)
    assert [row['id'] for row in jsjson.parse(listing[1])['records'] if row['label'] == label] == order
    assert list(targeted.records) == list(refreshed.records)


def three_libraries(root: Path) -> tuple:
    """A library that gets ids, one that refreshes in full before each lookup, and one that only ever gets."""
    return library_of(root), library_of(root), library_of(root)


def same_answers(root: Path, libraries: tuple, ids: list, *, listing: bool = True, fresh: Any = None) -> None:
    """Each id answers alike in the three libraries and, unless a file changed under its old modification time and
    size (whose row a library that listed it may keep, as Node's does; ``fresh=False``), in a fresh library (the
    ``fresh`` ids, by default those of a short list: test_a_get_answers_as_after_a_full_refresh covers every kind
    cold); then the libraries list alike."""
    targeted, refreshed, only = libraries
    for id in ids:
        expected = outcome(lambda: full(refreshed, id))
        assert outcome(lambda: targeted.get(id)) == expected, id
        assert outcome(lambda: only.get(id)) == expected, id
        if (fresh is None and len(ids) <= 6) or (fresh not in (None, False) and id in fresh):
            assert outcome(lambda: library_of(root).get(id)) == expected, id
    if listing:
        assert outcome(targeted.list) == outcome(refreshed.list)
        assert list(targeted.records) == list(refreshed.records)
        if fresh is not False:
            assert outcome(refreshed.list) == outcome(library_of(root).list)


@pytest.mark.skipif(UNREADABLE_OK, reason='root reads a file of mode 000')
def test_a_get_follows_every_change_as_a_full_refresh(tmp_path):
    """Libraries that live through the same changes answer alike, and list alike at each step."""
    root = tmp_path / 'root'
    keys = library_root(root, runtime_config(str(tmp_path)).python)
    libraries = three_libraries(root)
    ids = ids_of(root, 10)
    same_answers(root, libraries, ids)
    radius = libraries[0].radius
    compatible = keys['radius']['preset']
    file = root / cache_path(compatible)
    evaluation = root / f"{DESIGN_JOBS}/{keys['design']['default']}/cache.json"

    # A new radius record, and one rewritten under the same modification time and size.
    new = radius.identity_for(NEW_REQUEST)[1]
    write_cache(root, new, NEW_REQUEST, radius_result(NEW_REQUEST, keys['provenance']), '2026-12-01T00:00:00Z')
    same_answers(root, libraries, [new, compatible], listing=False)
    data = file.read_bytes()
    assert data.count(b'"pointer_sha256":"') == 1
    start = data.index(b'"pointer_sha256":"') + len(b'"pointer_sha256":"')
    rewrite_in_place(file, data[:start] + b'0' * 64 + data[start + 64:])
    same_answers(root, libraries, [compatible, new], fresh=False)
    rewrite_in_place(file, data)
    same_answers(root, libraries, [compatible], listing=False)

    # Unreadable files: the radius row drops; the evaluation keeps its row (its stamp did not move, as in Node) and
    # its lookup fails, where a fresh library lists none.
    for target in (file, evaluation):
        target.chmod(0)
    try:
        same_answers(root, libraries, [compatible, keys['design']['default']], fresh=False)
    finally:
        for target in (file, evaluation):
            target.chmod(0o644)
    same_answers(root, libraries, [compatible, keys['design']['default']], listing=False)

    # A forward input changes: it is a file of the base package, which every key names since phase 4, slice 9, so
    # no key is current (before, the keys stood and each compatible record failed its input check; that check is
    # test_radius_fallback.py's). Then a code file (no key is current).
    report = root / 'data/external/report.json'
    original = report.read_bytes()
    report.write_bytes(original + b' ')
    assert INPUT_WARNING not in jsjson.parse(outcome(libraries[1].list)[1])['warnings']
    assert radius.identity_for(NEW_REQUEST)[1] != new
    same_answers(root, libraries, ids, listing=False)
    report.write_bytes(original)
    write(root, 'src/compact_eeg/added.py', 'added')
    same_answers(root, libraries, [compatible, new, keys['radius']['spatial']])
    (root / 'src/compact_eeg/added.py').unlink()

    # Removed records, a new evaluation, a no-row record touched, a changed offline report.
    shutil.rmtree(file.parent)
    shutil.rmtree(evaluation.parent)
    added = design_record(root, design_request('后来的评价'))
    bump(root / f"{DESIGN_JOBS}/{keys['design']['perturb']}/cache.json")
    same_answers(root, libraries, [compatible, keys['design']['default'], added, keys['design']['perturb']])
    old = ids_of(root, 10)
    current = area_report(run_id='another-run')
    data = write(root, 'results/v2/campaigns/area/current.json', current)
    write(root, CURRENT_POINTER, {'report': 'results/v2/campaigns/area/current.json', 'sha256': sha(data)})
    now = ids_of(root, 10)
    same_answers(root, libraries, list(dict.fromkeys(old + now)), fresh=[old[-1], now[-1]])

    # Ids in two datasets, then apart again: the record of an offline id that a radius record took stays out of the
    # libraries that listed both, until its dataset reloads (as in Node), where a fresh library lists it.
    created = colliding(root)
    same_answers(root, libraries, ids_of(root, 3), fresh=[path.name for path in created])
    for path in created:
        shutil.rmtree(path)
    same_answers(root, libraries, list(dict.fromkeys(old + ids_of(root, 3))), fresh=False)


# --- reception_layouts ------------------------------------------------------------------------------------------

def layouts_as_before(library) -> dict:
    """The loop ``reception_layouts`` replaced: ``design_reception_record`` for every key."""
    listed = library.list()
    records = [record for record in listed['records']
               if record.get('dataset_id') in ('cache', 'strict_area') and _same(record.get('status'), 'completed')
               and not js_truthy(_option(record.get('request'), 'noise_model'))
               and not js_truthy(_option(record.get('request'), 'data_prior'))
               and not js_truthy(_option(record.get('request'), 'head_id'))
               and (not js_truthy(_option(record.get('request'), 'electrode_count')) or _k_search(record))]
    warnings = list(listed['warnings'])
    for key in library.store.keys('design'):
        try:
            record = design_reception_record(library.root, key, library.store)
            count = len(record['layout']['xyzMm']) if record else 0
            if record and K_MIN <= count <= 64:
                row = summary(record)
                if count < 64:
                    row['electrode_count'] = count
                records.append(row)
        except Exception as error:  # noqa: BLE001
            warnings.append(f'一条坐标评价记录未载入：{node_message(error)}')
    return {**listed, 'records': records, 'warnings': warnings}


def evaluation_root(root: Path) -> dict:
    """The offline datasets and saved evaluations: the default protocol, robustness, a noise variant, a
    perturbation trial and one that fails its checksum."""
    offline_datasets(root)

    def checksum(cache: dict) -> None:
        cache['result_sha256'] = sha('stale')

    return {'default': design_record(root, design_request('默认协议')),
            'robust': design_record(root, design_request('robust', robustness='standard/1')),
            'noise': design_record(root, design_request('spatial', noise_model=SPATIAL)),
            'perturb': design_record(root, design_request('perturb', action='perturb')),
            'checksum': design_record(root, design_request('checksum'), change=checksum)}


def evaluation_file(root: Path, key: str) -> Path:
    return root / f'{DESIGN_JOBS}/{key}/cache.json'


def labels(layouts: dict) -> list:
    return [row['label'] for row in layouts['records'] if row['dataset_id'] == 'design_evaluation']


def test_reception_layouts_keep_unchanged_rows_and_repeat_every_warning(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    keys = evaluation_root(root)
    library = Library(str(root), runtime_config(str(root)),
                      radius=library_module.RadiusCache(str(root), 'python3', get_identity=lambda: {}))
    built = []
    build = reception_records._design_record
    monkeypatch.setattr(reception_records, '_design_record',
                        lambda root, key, *args: (built.append(key), build(root, key, *args))[1])

    def check(rebuilt: set) -> dict:
        """One listing, which builds the ``rebuilt`` records and the failing one (a failure is never kept) and gives
        the bytes of before; its ``own`` warnings are those after the library's."""
        built.clear()
        layouts = reception_layouts(library)
        assert set(built) == rebuilt | {keys['checksum']}
        built.clear()
        assert jsjson.stringify(layouts) == jsjson.stringify(layouts_as_before(library))
        return {**layouts, 'own': layouts['warnings'][len(library.list()['warnings']):]}

    first = check(set(keys.values()))
    assert labels(first) == ['默认协议', 'robust']
    assert first['own'] == ['一条坐标评价记录未载入：设计记录校验失败']
    assert jsjson.stringify(check(set())) == jsjson.stringify(first)
    # The rows are copies: changing one changes no later listing.
    first['records'][-1]['metrics']['field_relative'] = 'changed'
    assert jsjson.stringify(check(set())) != jsjson.stringify(first)

    # A touched, rewritten or unreadable file is read again; a removed one drops its row.
    bump(evaluation_file(root, keys['default']))
    check({keys['default']})
    data = evaluation_file(root, keys['robust']).read_bytes()
    assert data.count(b'"finished_at":"2026-10-14T') == 1
    rewrite_in_place(evaluation_file(root, keys['robust']), data.replace(b'"finished_at":"2026-10-14T',
                                                                         b'"finished_at":"2026-10-19T'))
    rows = [row for row in check({keys['robust']})['records'] if row['id'] == keys['robust']]
    assert [row['finished_at'] for row in rows] == ['2026-10-19T00:00:00Z']
    if not UNREADABLE_OK:
        evaluation_file(root, keys['noise']).chmod(0)
        try:
            warnings = check({keys['noise']})['own']
            assert warnings[0].startswith('一条坐标评价记录未载入：EACCES') and len(warnings) == 2
            assert check({keys['noise']})['own'] == warnings
        finally:
            evaluation_file(root, keys['noise']).chmod(0o644)
        check({keys['noise']})

    # Another report behind the pointer: the records that read it are built again, the others are not.
    report = area_report()
    report['baseline']['reference_xyz_mm'] = [[1.0, 2.0, 3.0]] * 64
    data = write(root, 'results/v2/campaigns/area/next.json', report)
    write(root, CURRENT_POINTER, {'report': 'results/v2/campaigns/area/next.json', 'sha256': sha(data)})
    check({keys['default'], keys['robust']})
    check(set())
    # A report that does not check fails each record that reads it, on every call; the noise variant returns before.
    write(root, CURRENT_POINTER, {'report': 'results/v2/campaigns/area/next.json', 'sha256': sha('another')})
    order = [key for key in library.store.keys('design') if key in (keys['default'], keys['robust'], keys['checksum'])]
    expected = ['一条坐标评价记录未载入：' + ('设计记录校验失败' if key == keys['checksum'] else '参照坐标报告校验失败')
                for key in order]
    # The kept rows fail at the check, are dropped, and are built (and fail) on the next call.
    assert check(set())['own'] == expected
    assert check({keys['default'], keys['robust']})['own'] == expected
    write(root, CURRENT_POINTER, {'report': 'results/v2/campaigns/area/next.json', 'sha256': sha(data)})
    check({keys['default'], keys['robust']})
    shutil.rmtree(evaluation_file(root, keys['default']).parent)
    assert labels(check(set())) == ['robust']
    table = reception_records._layout_rows[(library.root, library.store.root)]
    assert keys['default'] not in table and keys['checksum'] not in table and keys['perturb'] in table


# --- parents ----------------------------------------------------------------------------------------------------

def parents_as_before(library: Library) -> list:
    """The loop ``parents`` replaced: ``get(id, refresh=False)`` for every candidate."""
    rows = []
    for row in library.list()['records']:
        count = _opt(row.get('request', UNDEFINED), 'electrode_count')
        if (not _same(row.get('status', UNDEFINED), 'completed') or row.get('dataset_id', UNDEFINED) not in (
                'strict_area', 'cache') or js_truthy(_opt(row.get('request', UNDEFINED), 'noise_model'))
                or js_truthy(_opt(row.get('request', UNDEFINED), 'head_id'))
                or (js_truthy(count) and (not _k_count(count)
                                          or js_truthy(_opt(row.get('request', UNDEFINED), 'data_prior'))))):
            continue
        record = library.get(row['id'], refresh=False)
        if (js_truthy(_opt(_opt(record, 'layout'), 'regionPatchVertexIndices'))
                and _same(_length(_opt(_opt(record, 'layout'), 'xyzMm')), count if js_truthy(count) else 64)):
            rows.append(row)
    return rows


def shape_as_before(library: Library, id: str) -> tuple:
    record = library.get(id, refresh=False)
    return (js_truthy(_opt(_opt(record, 'layout'), 'regionPatchVertexIndices')),
            _length(_opt(_opt(record, 'layout'), 'xyzMm')))


def test_parents_read_no_unchanged_radius_record(tmp_path, monkeypatch):
    built = editor_root(tmp_path / 'editor')
    tree = Path(built['tree'])
    ids = {**built['ids'], **k_parents(built['tree'])}
    config = runtime_config(built['root'], 'python3', env={})
    library = Library(config.repository_root, config)
    reads = []
    read_cache = library.radius.read_cache
    monkeypatch.setattr(library.radius, 'read_cache',
                        lambda key, request=None: (reads.append(key), read_cache(key, request))[1])
    expected = jsjson.stringify(parents_as_before(library))
    rows = parents(library)
    assert jsjson.stringify(rows) == expected
    assert {ids['cache'], ids['k8'], ids['k16']} <= {row['id'] for row in rows}
    assert ids['cache-unpatched'] not in {row['id'] for row in rows}
    # Only the listing reads (a record that fails its checks, on every refresh): no parent is read again.
    reads.clear()
    library.list()
    listing = list(reads)
    assert listing == [ids['cache-zero-patches']]
    reads.clear()
    assert jsjson.stringify(parents(library)) == expected and reads == listing
    radius_ids = [row['id'] for row in library.list()['records'] if row['dataset_id'] == 'cache']
    for id in radius_ids:
        assert library.layout_shape(id) == shape_as_before(library, id)

    # A file changed after the listing is read again, and answers (or fails) as the read of before.
    file = tree / cache_path(ids['cache'])
    file.chmod(0o600)
    reads.clear()
    assert jsjson.stringify(parents(library)) == expected and sorted(reads) == sorted([ids['cache']] * 2 + listing)
    data = file.read_bytes()
    cache = jsjson.parse(data.decode('utf-8'))
    del cache['result']['layout']['regionPatchVertexIndices']
    del cache['result']['layout']['regionAreasCm2']
    cache['result_sha256'] = jsjson.sha256_hex(cache['result'])
    file.write_bytes(jsjson.stringify(cache).encode('utf-8'))
    assert library.layout_shape(ids['cache']) == shape_as_before(library, ids['cache']) == (False, 64)
    assert jsjson.stringify(parents(library)) == jsjson.stringify(parents_as_before(library)) != expected
    file.write_bytes(data)
    if not UNREADABLE_OK:
        library.list()
        file.chmod(0)
        try:
            assert outcome(lambda: library.layout_shape(ids['cache'])) == outcome(
                lambda: shape_as_before(library, ids['cache']))
            assert outcome(lambda: library.layout_shape(ids['cache']))[0] == 'PermissionError'
        finally:
            file.chmod(0o644)
    assert jsjson.stringify(parents(library)) == expected
    assert library.layout_shape(ids['missing']) == (False, UNDEFINED)
