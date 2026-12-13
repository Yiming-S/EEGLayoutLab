"""The memos of the read-only library (``eeglayoutlab.jobs.library``) and of the saved coordinate evaluations
(``eeglayoutlab.jobs.reception_records``) skip work and change no byte.

- ``design_reception_record`` still reads the strict-area report and checks its SHA-256 for every record, but parses
  it once per SHA-256 and keeps only ``baseline.reference_xyz_mm``; every caller gets its own copy.
- ``Library.refresh`` keeps, by the full stamp of the record's file (``_read_stamp``), the provenance a radius record
  was read with (the forward-input check still runs on every refresh) and the absence of a row of a coordinate
  evaluation that lists none. A touched, changed or removed file is read again or dropped, as the resident rows are,
  and so is one changed in place (a ``chmod``, a rewrite under the same modification time and size), as Node, which
  reads both each time, reads it.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import time

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.jobs import library as library_module, nodefs, reception_records  # noqa: E402
from eeglayoutlab.jobs.identity import IdentityError, JSTypeError, _member  # noqa: E402
from eeglayoutlab.jobs.library import INPUT_WARNING, Library  # noqa: E402
from eeglayoutlab.jobs.radius import RadiusCache  # noqa: E402
from eeglayoutlab.jobs.reception_records import (  # noqa: E402
    DesignRecordError, design_reception_record, reception_layouts,
)
from eeglayoutlab.jobs.runtime import runtime_config  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402

from .key_parity_support import SPATIAL  # noqa: E402
from .library_support import (  # noqa: E402
    CURRENT_POINTER, area_report, design_record, design_request, grid, offline_datasets, radius_result, sha, write,
    write_cache,
)
from .key_parity_support import DESIGN_JOBS  # the record trees, by the layout in force

REQUEST = {'region_count': 1, 'radius_mm': 15, 'mode': 'whole_surface'}
PROVENANCE = {'algorithm_version': 'strict-radius-local/7', 'bank_sha256': sha('bank')}
FINISHED = '2026-09-08T12:00:00Z'


def evaluations(root: Path) -> dict[str, str]:
    """The offline datasets and three saved evaluations: the default protocol, a noise variant and a perturbation
    trial (which lists no row)."""
    offline_datasets(root)
    return {'default': design_record(root, design_request('默认协议')),
            'noise': design_record(root, design_request('spatial', noise_model=SPATIAL)),
            'perturb': design_record(root, design_request('perturb', action='perturb'))}


def library_of(root: Path, verify=lambda result: None) -> tuple[Library, RadiusCache]:
    """A library under an empty code identity whose input check is ``verify``."""
    radius = RadiusCache(str(root), 'python3', get_identity=lambda: {}, verify_inputs=verify)
    return Library(str(root), runtime_config(str(root)), radius=radius), radius


def bump(file: Path) -> None:
    """Moves the modification time one second on: the same bytes under another stamp."""
    info = file.stat()
    os.utime(file, ns=(info.st_atime_ns, info.st_mtime_ns + 1_000_000_000))


def rewrite_in_place(file: Path, data: bytes) -> None:
    """Writes ``data`` under the file's modification time (the same size: only ``st_ctime_ns`` moves)."""
    info = file.stat()
    file.write_bytes(data)
    os.utime(file, ns=(info.st_atime_ns, info.st_mtime_ns))
    while file.stat().st_ctime_ns == info.st_ctime_ns:  # a coarse clock
        time.sleep(0.001)
        os.utime(file, ns=(info.st_atime_ns, info.st_mtime_ns))
    assert (file.stat().st_mtime_ns, file.stat().st_size) == (info.st_mtime_ns, info.st_size)


def design_file(root: Path, key: str) -> Path:
    return root / f'{DESIGN_JOBS}/{key}/cache.json'


def report_text(root: Path) -> str:
    pointer = jsjson.parse((root / CURRENT_POINTER).read_text(encoding='utf-8'))
    return (root / pointer['report']).read_text(encoding='utf-8')


def test_the_reference_memo_gives_the_bytes_of_a_fresh_parse(tmp_path, monkeypatch):
    """Every caller's record (each option, the variant that returns ``None`` without ``conditions``, the perturbation
    trial), the library's ``get`` and listing and ``reception_layouts`` have the bytes they have when the report is
    parsed for each record, as before the memo; the report is parsed once."""
    root = tmp_path / 'root'
    keys = evaluations(root)
    report = report_text(root)
    parses = []
    parse = jsjson.parse
    monkeypatch.setattr(jsjson, 'parse', lambda text: (parses.append(text == report), parse(text))[1])
    cases = [(keys['default'], {}), (keys['default'], {'conditions': True, 'with_layout_key': True}),
             (keys['noise'], {}), (keys['noise'], {'conditions': True}), (keys['perturb'], {'conditions': True})]

    def outputs() -> list[str]:
        library, _ = library_of(root)
        return [*(jsjson.stringify(design_reception_record(str(root), key, **options)) for key, options in cases),
                jsjson.stringify(library.list()), jsjson.stringify(library.get(keys['default'])),
                jsjson.stringify(reception_layouts(library))]

    memo = reception_records._reference_xyz
    monkeypatch.setattr(reception_records, '_reference_xyz', lambda report, digest: _member(
        _member(jsjson.parse(nodefs.decode(report)), 'baseline'), 'reference_xyz_mm'))
    fresh = outputs()
    # Three of the cases, the library's strict-area dataset, two listed evaluations, one read, and the one default
    # protocol evaluation of the layouts (the noise variant and the perturbation trial return before the report).
    assert fresh[2:5:2] == ['null', 'null'] and parses.count(True) == 8
    monkeypatch.setattr(reception_records, '_reference_xyz', memo)
    monkeypatch.setattr(reception_records, '_reference_memo', None)
    parses.clear()
    assert outputs() == fresh and outputs() == fresh
    # Once for the evaluations, and once by each library for its own strict-area dataset (``Library._offline``).
    assert parses.count(True) == 1 + 2


def test_each_caller_gets_its_own_reference_points(tmp_path):
    root = tmp_path / 'root'
    keys = evaluations(root)
    first = design_reception_record(str(root), keys['default'])
    first['layout']['referenceXyzMm'][0][0] = 'changed'
    first['layout']['referenceXyzMm'].append([1.0, 2.0, 3.0])
    assert design_reception_record(str(root), keys['default'])['layout']['referenceXyzMm'] == grid(0.75)
    nested = {'a': [[1.0], {'b': None}], 'c': 'x'}
    assert reception_records._copy(nested) == nested and reception_records._copy(nested)['a'] is not nested['a']
    deep = jsjson.parse('[' * 5000 + ']' * 5000)  # deeper than Python's recursion limit
    copied, depth = reception_records._copy(deep), 0
    while copied:
        assert copied is not deep and len(copied) == len(deep) == 1
        copied, deep, depth = copied[0], deep[0], depth + 1
    assert (copied, deep, depth) == ([], [], 4999)


def test_a_changed_report_is_parsed_again_and_a_mismatch_fails_every_record(tmp_path):
    root = tmp_path / 'root'
    keys = evaluations(root)
    assert design_reception_record(str(root), keys['default'])['layout']['referenceXyzMm'] == grid(0.75)
    report = area_report()
    report['baseline']['reference_xyz_mm'] = grid(2.5)
    data = write(root, 'results/v2/campaigns/area/next.json', report)
    write(root, CURRENT_POINTER, {'report': 'results/v2/campaigns/area/next.json', 'sha256': sha(data)})
    assert design_reception_record(str(root), keys['default'])['layout']['referenceXyzMm'] == grid(2.5)
    assert reception_records._reference_memo[0] == sha(data)
    # Other bytes behind the same pointer: each record fails its check, as before the memo.
    write(root, 'results/v2/campaigns/area/next.json', {**report, 'run_id': 'other'})
    for _ in range(2):
        with pytest.raises(DesignRecordError, match='^参照坐标报告校验失败$'):
            design_reception_record(str(root), keys['default'])
    # A report whose baseline cannot be read fails every record, and is not kept.
    broken = write(root, 'results/v2/campaigns/area/broken.json', {**report, 'baseline': None})
    write(root, CURRENT_POINTER, {'report': 'results/v2/campaigns/area/broken.json', 'sha256': sha(broken)})
    for _ in range(2):
        with pytest.raises(JSTypeError, match=r"^Cannot read properties of null \(reading 'reference_xyz_mm'\)$"):
            design_reception_record(str(root), keys['default'])
    assert reception_records._reference_memo[0] == sha(data)
    # Without reference points the layout has none, before and after the memo.
    data = write(root, 'results/v2/campaigns/area/bare.json', {**report, 'baseline': {}})
    write(root, CURRENT_POINTER, {'report': 'results/v2/campaigns/area/bare.json', 'sha256': sha(data)})
    for _ in range(2):
        assert 'referenceXyzMm' not in design_reception_record(str(root), keys['default'])['layout']


def test_a_radius_record_is_read_again_only_when_its_file_changes(tmp_path, monkeypatch):
    """The input check runs on every refresh (a failing one still flips ``compatible``, with Node's warning), from the
    provenance kept with the row; the record is read again when its file is touched or changed, and a removed one
    drops its row."""
    root = tmp_path / 'root'
    root.mkdir()
    checked = []
    library, radius = library_of(root, checked.append)
    key = radius.identity_for(REQUEST)[1]
    file = write_cache(root, key, REQUEST, radius_result(REQUEST, PROVENANCE), FINISHED)
    reads = []
    read_cache = radius.read_cache
    monkeypatch.setattr(radius, 'read_cache',
                        lambda key, request=None: (reads.append(key), read_cache(key, request))[1])
    first = jsjson.stringify(library.list())
    assert reads == [key] and checked == [{'provenance': PROVENANCE}]
    assert jsjson.stringify(library.list()) == first
    assert reads == [key] and checked == [{'provenance': PROVENANCE}] * 2

    def changed(result):
        raise IdentityError('changed input')

    radius.verify_inputs = changed
    listed = library.list()
    assert listed['records'][0]['compatible'] is False and listed['warnings'][-1] == INPUT_WARNING
    radius.verify_inputs = checked.append
    assert jsjson.stringify(library.list()) == first and reads == [key]

    bump(file)
    assert jsjson.stringify(library.list()) == first and reads == [key] * 2
    other = {**PROVENANCE, 'bank_sha256': sha('other bank')}
    write_cache(root, key, REQUEST, radius_result(REQUEST, other), '2026-12-31T00:00:00Z')
    bump(file)
    listed = library.list()
    assert reads == [key] * 3 and checked[-1] == {'provenance': other}
    assert listed['records'][0]['finished_at'] == '2026-12-31T00:00:00Z'
    write_cache(root, key, REQUEST, radius_result(REQUEST), FINISHED)
    bump(file)
    library.list()
    assert reads == [key] * 4 and checked[-1] == {}

    file.unlink()
    assert library.list()['records'] == [] and library.get(key) is None and key not in library._inputs
    write_cache(root, key, REQUEST, radius_result(REQUEST, PROVENANCE), FINISHED)
    assert jsjson.stringify(library.list()) == first
    shutil.rmtree(file.parent)
    assert library.list()['records'] == [] and library._inputs == {}


def test_a_listing_reads_the_radius_inputs_once_for_all_its_records(tmp_path):
    """The data packages every radius search reads (``identity.fixed_radius_inputs``: the base package, whose files
    the two pointers are; they were code files for the Node host) are in every radius identity and the same for
    every record, so a refresh reads them once, as it reads the code, and hands them to each record's identity as
    its ``data``; a ``get`` refreshes as far as it reads and does the same."""
    from eeglayoutlab.jobs.identity import RadiusInputs

    def fixed(content: str) -> RadiusInputs:
        inputs = RadiusInputs()
        inputs.data = {'base': sha(content)}
        return inputs

    root = tmp_path / 'root'
    root.mkdir()
    library, radius = library_of(root)
    inputs = fixed('base')
    reads = []
    radius.get_inputs = lambda: (reads.append('inputs'), inputs)[1]
    keys = []
    for request in (REQUEST, {**REQUEST, 'radius_mm': 20}, {**REQUEST, 'radius_mm': 25}):
        identity, key = radius.identity_for(request)
        assert identity['data'] == inputs.data and 'inputs' not in identity
        write_cache(root, key, request, radius_result(request, PROVENANCE), FINISHED)
        keys.append(key)
    reads.clear()
    listed = library.list()
    assert sorted(row['id'] for row in listed['records']) == sorted(keys)
    assert all(row['compatible'] is True for row in listed['records']) and reads == ['inputs']
    assert library.get(keys[1])['id'] == keys[1] and reads == ['inputs'] * 2
    # An identity asked for on its own reads them itself.
    radius.identity_for(REQUEST)
    assert reads == ['inputs'] * 3
    # Other packages are another key for every record: none is compatible, and none is dropped.
    inputs = fixed('another base')
    listed = library.list()
    assert [row['compatible'] for row in listed['records']] == [False] * 3 and reads == ['inputs'] * 4


def test_an_evaluation_without_a_row_is_rebuilt_only_when_its_file_changes(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    keys = evaluations(root)
    library, _ = library_of(root)
    built = []
    build = library_module._design_record  # the build of a listed evaluation (design_reception_record's)
    monkeypatch.setattr(library_module, '_design_record',
                        lambda root, key, *args: (built.append(key), build(root, key, *args))[1])
    first = jsjson.stringify(library.list())
    assert sorted(built) == sorted(keys.values()) and keys['perturb'] not in first
    built.clear()
    assert jsjson.stringify(library.list()) == first and built == []

    perturb = design_file(root, keys['perturb'])
    original = perturb.read_bytes()
    bump(perturb)
    assert jsjson.stringify(library.list()) == first and built == [keys['perturb']]
    assert jsjson.stringify(library.list()) == first and built == [keys['perturb']]
    # The same key now holding an evaluation (without an identity to check) lists its row.
    captured: dict = {}
    design_record(tmp_path / 'other', design_request('后来的评价'), change=captured.update)
    write(root, f'{DESIGN_JOBS}/{keys["perturb"]}/cache.json',
          {key: value for key, value in {**captured, 'key': keys['perturb']}.items() if key != 'identity'})
    bump(perturb)
    built.clear()
    labels = [row['label'] for row in library.list()['records'] if row['id'] == keys['perturb']]
    assert labels == ['后来的评价'] and built == [keys['perturb']]
    perturb.write_bytes(original)
    bump(perturb)
    built.clear()
    assert jsjson.stringify(library.list()) == first and built == [keys['perturb']]
    built.clear()
    assert jsjson.stringify(library.list()) == first and built == []
    shutil.rmtree(perturb.parent)
    assert jsjson.stringify(library.list()) == first and library._no_rows == {}


@pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='root reads a file of mode 000')
def test_a_file_changed_in_place_is_read_again(tmp_path, monkeypatch):
    """A ``chmod`` or a rewrite that keeps the modification time and size moves the full stamp: the radius record is
    read again for the input check and the evaluation without a row is rebuilt, so a file made unreadable drops its
    row with Node's warning (as a fresh library lists it) and a record that no longer checks fails the input check,
    as in Node's refresh, which reads both each time."""
    root = tmp_path / 'root'
    keys = evaluations(root)
    library, radius = library_of(root)
    key = radius.identity_for(REQUEST)[1]
    file = write_cache(root, key, REQUEST, radius_result(REQUEST, PROVENANCE), FINISHED)
    perturb = design_file(root, keys['perturb'])
    reads, built = [], []
    read_cache = radius.read_cache
    monkeypatch.setattr(radius, 'read_cache',
                        lambda key, request=None: (reads.append(key), read_cache(key, request))[1])
    build = library_module._design_record  # the build of a listed evaluation (design_reception_record's)
    monkeypatch.setattr(library_module, '_design_record',
                        lambda root, key, *args: (built.append(key), build(root, key, *args))[1])
    first = jsjson.stringify(library.list())
    stamps = [(target.stat().st_mtime_ns, target.stat().st_size) for target in (file, perturb)]

    for target in (file, perturb):
        target.chmod(0o600)
    reads.clear()
    built.clear()
    assert jsjson.stringify(library.list()) == first and reads == [key] and built == [keys['perturb']]
    assert jsjson.stringify(library.list()) == first and reads == [key] and built == [keys['perturb']]

    for target in (file, perturb):
        target.chmod(0)
    try:
        assert [(target.stat().st_mtime_ns, target.stat().st_size) for target in (file, perturb)] == stamps
        listed = library.list()
        fresh = library_of(root)[0].list()
        missing = library.get(key)
    finally:
        for target in (file, perturb):
            target.chmod(0o644)
    assert jsjson.stringify(listed) == jsjson.stringify(fresh) and missing is None
    assert [warning.split('EACCES')[0] for warning in listed['warnings']] == ['一条计算缓存未载入：',
                                                                                '一条坐标评价记录未载入：']
    assert key not in [row['id'] for row in listed['records']]
    assert jsjson.stringify(library.list()) == first

    data = file.read_bytes()
    assert data.count(b'strict-radius-local/7') == 1
    rewrite_in_place(file, data.replace(b'strict-radius-local/7', b'strict-radius-local/8'))
    reads.clear()
    for _ in range(2):
        listed = library.list()
        rows = [row for row in listed['records'] if row['id'] == key]
        assert len(rows) == 1 and rows[0]['compatible'] is False and listed['warnings'] == [INPUT_WARNING]
    assert reads == [key] * 2 and key not in library._inputs
