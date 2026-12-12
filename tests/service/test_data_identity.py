"""How an identity names its data: the packages its rows are files of, by content (phase 4 plan, slice 9; design
0003, section 2). The coordinate evaluation's identity, which the editor's and signal simulation's version 2 are
built on, on the synthetic roots of ``key_parity_support.design_root``:

- ``data`` is ``{package name: content_sha256}`` between ``code`` and ``digests``, sorted by name: ``base``, the
  nominal table when the root has one, the table of the request's scenario, the head the request names. Each digest
  is the formula of a package's content, written out here over the files this module lists.
- ``digests`` keeps what is not package data, in the order it had: the configurations, the atlas of a data prior,
  the rows of the runtime.
- One byte of a file of a named package is another key, also of a file that no row ever named; a file of a package
  the request does not name leaves the key alone.
- The same bytes in another directory have the same identity and key.
- A pointer that names a file its package does not hold is refused, whatever is at that path; so are a path that is
  not written as the package writes it, an absolute path and a value that is not a string.
- The checks of a pointer against the file it names are made as before, with their messages.
- A package that cannot be identified is refused by its name, with the files that are missing.
- A nominal pointer that holds a falsy value keeps the table out of ``data``, as it kept its rows out.
- Under the Node host's rule (``frozen_node_rules``) there is no ``data`` and every file is a row.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil

import pytest

from eeglayoutlab.jobs import data_packages as dp
from eeglayoutlab.jobs.identity import ATLAS_FILE, IdentityError, design_context
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.runtime import runtime_config
from eeglayoutlab.schemas import jsjson

from .key_parity_support import BANK, BUNDLE_LIST, HEADS, SCENARIOS, TABLE_DIR, design_root, frozen_node_rules

D = 'data/external'
BANK_POINTER = 'results/v2/current_multiregion_bank.json'
ADMISSION_POINTER = 'results/v2/current_surface_admissibility.json'
TABLE_POINTER = 'results/v2/current_scalp_node_table.json'
CONFIG = 'configs/ernie_fem_point_pilot.json'
SCENARIO_CONFIG = 'configs/conductivity_scenarios.json'
# The files of each package of a synthetic root, written out here: the catalog's rule is not asked.
BASE = [BANK_POINTER, BANK, f'{D}/candidates.npz', f'{D}/report.json', ADMISSION_POINTER, f'{D}/admission.npz',
        f'{D}/head.msh', f'{D}/scalp/mapping.npy', 'results/v2/bank/runs/r/run_manifest.json', f'{D}/sources.npz',
        f'{D}/scalp/external_scalp_vertices_m.npy', f'{D}/scalp/external_scalp_triangles.npy']
TABLE = [TABLE_POINTER, f'{TABLE_DIR}/manifest.json', f'{TABLE_DIR}/index.npz', f'{TABLE_DIR}/rows.npy']
# The files whose digest a pointer records: other bytes there fail a check, where any other file gives another key.
CHECKED = {BANK: '前向库身份不匹配', f'{D}/candidates.npz': '候选坐标身份不匹配',
           f'{D}/admission.npz': '外部表面筛选文件身份不匹配', f'{TABLE_DIR}/manifest.json': '预计算头皮节点表身份不匹配'}

REQUEST = {'action': 'evaluate', 'radius_mm': 6, 'seed': 42}


def scenario_files(name: str) -> list[str]:
    directory = f'results/v2/scalp_node_table_scenarios/{name}'
    return [f'{directory}/current.json', *(f'{directory}/{"s" * 64}/{part}'
                                           for part in ('manifest.json', 'index.npz', 'rows.npy'))]


def head_files(head_id: str) -> list[str]:
    head = f'results/v2/heads/{head_id}'
    return [*(f'{head}/{name}' for name in ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz',
                                            'mapping.npz', 'table.json')),
            *(f'{head}/table/{"h" * 64}/{part}' for part in ('manifest.json', 'index.npz', 'rows.npy'))]


def content(root: Path, paths: list[str]) -> str:
    """The content digest of a package with the files ``paths``: the SHA-256 of the sorted lines
    ``<sha256> <size> <path>``."""
    lines = []
    for path in paths:
        data = (root / path).read_bytes()
        lines.append(f'{hashlib.sha256(data).hexdigest()} {len(data)} {path}\n')
    return hashlib.sha256(''.join(sorted(lines)).encode('utf-8')).hexdigest()


class Service:
    """The context of a request on ``root``, with one ``InputIntegrity`` as the service keeps one."""

    def __init__(self, root: str):
        self.config = runtime_config(root, 'python3', env={})
        self.inputs = InputIntegrity(self.config.repository_root)

    def context(self, request=REQUEST):
        return design_context(self.config.repository_root, self.config.native_python, self.inputs, request)


def write(root: Path, path: str, body: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(body, encoding='utf-8')


def list_base(root: Path, paths: list[str]) -> None:
    write(root, BUNDLE_LIST, jsjson.stringify({'schema_version': 'eeglayoutlab-data-bundle/1',
                                               'files': [{'path': path} for path in paths]}))


def test_data_names_the_packages_of_the_request_by_their_content(tmp_path):
    root = Path(design_root(tmp_path / 'full', table=True, scenarios=SCENARIOS, heads=HEADS[:2]))
    service = Service(str(root))
    base, table = content(root, BASE), content(root, TABLE)
    plain = service.context().identity
    assert list(plain)[:4] == ['schema', 'code', 'data', 'digests']
    assert plain['data'] == {'base': base, 'scalp-node-table': table}
    assert list(plain['digests']) == [CONFIG]
    scenario, head = SCENARIOS[1], HEADS[1]
    assert (scenario, head) == ('skull_x0.5', 'a')
    with_scenario = service.context({**REQUEST, 'conductivity_scenario': scenario}).identity
    assert with_scenario['data'] == {'base': base, 'scalp-node-table': table,
                                     f'scalp-node-table-{scenario}': content(root, scenario_files(scenario))}
    assert list(with_scenario['digests']) == [CONFIG, SCENARIO_CONFIG]
    with_head = service.context({**REQUEST, 'head_id': head}).identity
    assert with_head['data'] == {'base': base, f'head-{head}': content(root, head_files(head)),
                                 'scalp-node-table': table}
    assert list(with_head['data']) == ['base', 'head-a', 'scalp-node-table']  # by name, not in the order of the rows
    assert list(with_head['digests']) == [CONFIG]
    everything = service.context({**REQUEST, 'conductivity_scenario': scenario, 'head_id': head,
                                  'data_prior': {'rho': 0.2}, 'robustness': 'standard/1'}).identity
    assert list(everything['data']) == ['base', 'head-a', 'scalp-node-table', 'scalp-node-table-skull_x0.5']
    assert list(everything['digests']) == [CONFIG, SCENARIO_CONFIG, ATLAS_FILE]
    # No file of a package is a row any more, and the service's own reading gives the same digests.
    for identity in (plain, with_scenario, with_head, everything):
        assert not any(row.startswith(('results/', 'data/')) for row in identity['digests'])
        assert identity['data'] == {name: dp.from_root(root, name).content_sha256 for name in identity['data']}
    # A root without a nominal table names none; the rows of a runtime stay rows, after the configuration.
    bare = Path(design_root(tmp_path / 'bare', runtime='simnibs'))
    config = runtime_config(str(bare), None, env={})
    identity = design_context(config.repository_root, f'{config.repository_root}/.runtime/simnibs-4.6.0/bin/python',
                              InputIntegrity(config.repository_root), REQUEST).identity
    assert identity['data'] == {'base': content(bare, BASE)}
    rows = list(identity['digests'])
    assert rows[0] == CONFIG and len(rows) > 5 and all(row.startswith('.runtime/') for row in rows[1:])


def test_one_byte_of_a_file_of_a_named_package_is_another_key(tmp_path):
    root = Path(design_root(tmp_path, table=True, scenarios=SCENARIOS[:1], heads=HEADS[:1]))
    service = Service(str(root))
    scenario_request = {**REQUEST, 'conductivity_scenario': SCENARIOS[0]}
    head_request = {**REQUEST, 'head_id': HEADS[0]}
    requests = (REQUEST, scenario_request, head_request)

    def keys() -> list[str]:
        return [service.context(request).key for request in requests]

    previous = keys()
    for path in (*BASE, *TABLE):
        original = (root / path).read_bytes()
        if path in CHECKED:
            (root / path).write_bytes(original + b' ')
            with pytest.raises(IdentityError, match=f'^{CHECKED[path]}$'):
                service.context()
        elif path.endswith('.json'):
            continue  # a pointer or a list that other files are read through: its own tests
        else:
            (root / path).write_bytes(original + b' ')
            current = keys()
            assert all(a != b for a, b in zip(current, previous)), path
        (root / path).write_bytes(original)
        assert keys() == previous, path
    # A file of ``base`` that no row ever named: listed, it is a file of the package, and its bytes are in every key.
    write(root, f'{D}/notes.txt', 'notes')
    assert keys() == previous
    list_base(root, [*BASE, f'{D}/notes.txt'])
    listed = keys()
    assert all(a != b for a, b in zip(listed, previous))
    assert service.context().identity['data']['base'] == content(root, [*BASE, f'{D}/notes.txt'])
    write(root, f'{D}/notes.txt', 'other notes')
    assert all(a != b for a, b in zip(keys(), listed))
    write(root, f'{D}/notes.txt', 'notes')
    assert keys() == listed
    # A file of the scenario's table or of the head: the key of the request that names that package, alone.
    for path, changed in ((scenario_files(SCENARIOS[0])[3], 1), (head_files(HEADS[0])[1], 2)):
        (root / path).write_bytes((root / path).read_bytes() + b' ')
        current = keys()
        assert [a != b for a, b in zip(current, listed)] == [index == changed for index in range(3)], path
        listed = current


def test_the_same_bytes_in_another_directory_have_the_same_identity_and_key(tmp_path):
    root = Path(design_root(tmp_path / 'one', table=True, scenarios=SCENARIOS[:1], heads=HEADS[:1]))
    other = tmp_path / 'elsewhere/deeper/tree'
    shutil.copytree(root, other, symlinks=True)
    for request in (REQUEST, {**REQUEST, 'conductivity_scenario': SCENARIOS[0], 'head_id': HEADS[0]}):
        here, there = Service(str(root)).context(request), Service(str(other)).context(request)
        assert jsjson.stringify(here.identity) == jsjson.stringify(there.identity) and here.key == there.key
        assert str(tmp_path) not in jsjson.stringify(here.identity)


def test_a_pointer_that_names_a_file_outside_its_package_is_refused(tmp_path):
    def refusal(root: str, request=REQUEST) -> dp.DataPackageError:
        with pytest.raises(dp.DataPackageError) as refused:
            Service(root).context(request)
        return refused.value

    # A file that is there and that the list of the package does not hold.
    root = Path(design_root(tmp_path / 'other'))
    pointer = jsjson.parse((root / BANK_POINTER).read_text(encoding='utf-8'))
    write(root, f'{D}/other.npz', 'candidates')
    write(root, BANK_POINTER, jsjson.stringify({**pointer, 'candidates': f'{D}/other.npz'}))
    error = refusal(str(root))
    assert str(error) == dp.OUTSIDE.format('base', f'{D}/other.npz') == f'数据包 base 不含其指针所指的文件：{D}/other.npz'
    assert error.package == 'base' and error.missing == ()
    # Listed, the same pointer is accepted: the file is then of the package.
    list_base(root, [*BASE, f'{D}/other.npz'])
    assert Service(str(root)).context().identity['data']['base'] == content(root, [*BASE, f'{D}/other.npz'])
    # A path that is not written as the package writes it (the first such row is the bank's), an absolute path,
    # and a value that is not a string: the key would name no bytes of the package.
    odd = design_root(tmp_path / 'odd', odd_pointers=True)
    assert str(refusal(odd)) == dp.OUTSIDE.format('base', './results//v2/bank/runs/r/batches/b/bank.npz')
    absolute = Path(design_root(tmp_path / 'absolute'))
    write(absolute, BANK_POINTER, jsjson.stringify({**pointer, 'report': str(absolute / f'{D}/report.json')}))
    assert str(refusal(str(absolute))) == dp.OUTSIDE.format('base', str(absolute / f'{D}/report.json'))
    for broken, text in (('mesh_null', 'null'), ('no_mesh_path', 'undefined')):
        assert str(refusal(design_root(tmp_path / broken, broken=broken))) == dp.OUTSIDE.format('base', text)


@pytest.mark.parametrize('broken, options, request_options, message', [
    ('bank_sha', {}, {}, '前向库身份不匹配'),
    ('candidate_sha', {}, {}, '候选坐标身份不匹配'),
    ('admission_sha', {}, {}, '外部表面筛选文件身份不匹配'),
    ('admission_geometry', {}, {}, '外部表面筛选文件身份不匹配'),
    ('table_sha', {'table': True}, {}, '预计算头皮节点表身份不匹配'),
    ('scenario_sha', {'scenarios': SCENARIOS[:1]}, {'conductivity_scenario': SCENARIOS[0]}, '电导率情景头皮节点表身份不匹配'),
    ('head_sha', {'heads': HEADS[:1]}, {'head_id': HEADS[0]}, '头模头皮节点表身份不匹配'),
])
def test_a_pointer_is_checked_against_the_file_it_names_as_before(tmp_path, broken, options, request_options, message):
    root = design_root(tmp_path, broken=broken, **options)
    with pytest.raises(IdentityError) as refused:
        Service(root).context({**REQUEST, **request_options})
    assert str(refused.value) == message and not isinstance(refused.value, dp.DataPackageError)


def test_a_package_that_cannot_be_identified_is_refused_by_its_name(tmp_path):
    def refusal(root: Path, request=REQUEST) -> dp.DataPackageError:
        with pytest.raises(dp.DataPackageError) as refused:
            Service(str(root)).context(request)
        return refused.value

    # No list of the base package.
    root = Path(design_root(tmp_path / 'unlisted'))
    (root / BUNDLE_LIST).unlink()
    error = refusal(root)
    assert (error.package, error.missing) == ('base', (BUNDLE_LIST,))
    assert str(error) == dp.INCOMPLETE.format('base', BUNDLE_LIST)
    # A file of the list that is not there, and one that is a link.
    root = Path(design_root(tmp_path / 'missing', broken='no_source'))
    error = refusal(root)
    assert (error.package, error.missing) == ('base', (f'{D}/sources.npz',))
    root = Path(design_root(tmp_path / 'linked', broken='escape'))
    error = refusal(root)
    assert error.package == 'base' and error.missing == () and f'{D}/sources.npz' in str(error)
    # A head without one of its files; the request that does not name the head is identified.
    root = Path(design_root(tmp_path / 'head', heads=HEADS[:1]))
    scalp = f'results/v2/heads/{HEADS[0]}/scalp.npz'
    (root / scalp).unlink()
    error = refusal(root, {**REQUEST, 'head_id': HEADS[0]})
    assert (error.package, error.missing) == (f'head-{HEADS[0]}', (scalp,))
    assert Service(str(root)).context().identity['data'].keys() == {'base', 'scalp-node-table'}
    # Every refusal is an identity's: the service answers it as a request it cannot serve, with the message.
    assert isinstance(error, IdentityError) and isinstance(error, ValueError)


@pytest.mark.parametrize('broken', ['table_false', 'table_zero', 'table_empty', 'table_null'])
def test_a_nominal_pointer_that_holds_a_falsy_value_names_no_table(tmp_path, broken):
    root = Path(design_root(tmp_path, table=True, broken=broken))
    identity = Service(str(root)).context().identity
    assert identity['data'] == {'base': content(root, BASE)} and list(identity['digests']) == [CONFIG]


def test_under_the_node_hosts_rule_every_file_is_a_row_and_no_identity_has_data(tmp_path):
    with frozen_node_rules():
        root = Path(design_root(tmp_path, table=True))
        identity = Service(str(root)).context().identity
        assert not (root / BUNDLE_LIST).exists() and (root / 'data/sources.npz').is_file()
    assert 'data' not in identity and 'code' not in identity
    rows = list(identity['digests'])
    assert {BANK_POINTER, BANK, 'data/candidates.npz', ADMISSION_POINTER, TABLE_POINTER, f'{TABLE_DIR}/rows.npy'} <= set(rows)
    assert rows.index(BANK_POINTER) < rows.index(CONFIG) < rows.index('data/head.msh')


# --- The radius searches and signal simulation's version 1 (step 3) -----------------------------------------------

def radius_root(tmp_path: Path) -> tuple[Path, dict]:
    """A root with the code of a radius search and its forward inputs (``library_support``); the provenance a
    result of that root records."""
    from .library_support import code_tree, forward_inputs

    root = tmp_path / 'root'
    root.mkdir(parents=True)
    code_tree(root)
    return root, forward_inputs(root)


RADIUS_BASE = [BANK_POINTER, BANK, f'{D}/candidates.npz', f'{D}/report.json', ADMISSION_POINTER, f'{D}/admission.npz']
RADIUS_REQUEST = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']}


def test_a_radius_search_names_the_base_package_and_its_pointers_are_no_rows(tmp_path):
    from eeglayoutlab.jobs.identity import RADIUS_INPUTS, fixed_radius_inputs
    from eeglayoutlab.jobs.radius import RadiusCache

    root, _ = radius_root(tmp_path)
    cache = RadiusCache(str(root), 'python3', get_runtime=lambda: None)
    identity, key = cache.identity_for(RADIUS_REQUEST)
    assert list(identity) == ['version', 'code', 'data', 'inputs', 'threads']
    assert identity['data'] == {'base': content(root, RADIUS_BASE)}
    assert list(identity['inputs']) == list(RADIUS_INPUTS) == ['configs/single_head_optimization.json']
    # What a listing reads once for all its records carries the package with the fixed input.
    fixed = fixed_radius_inputs(str(root))
    assert dict(fixed) == identity['inputs'] and fixed.data == identity['data']
    assert cache.identity_for(RADIUS_REQUEST, fixed=fixed) == (identity, key)
    # One byte of any file of the package is another key: the pointers, the files they name, and a file no
    # pointer names once the list has it. (The bank and the mask have no check here: the worker makes it.)
    for path in RADIUS_BASE:
        original = (root / path).read_bytes()
        (root / path).write_bytes(original + b' ')
        assert cache.identity_for(RADIUS_REQUEST)[1] != key, path
        (root / path).write_bytes(original)
        assert cache.identity_for(RADIUS_REQUEST)[1] == key, path
    write(root, f'{D}/notes.txt', 'notes')
    assert cache.identity_for(RADIUS_REQUEST)[1] == key
    list_base(root, [*RADIUS_BASE, f'{D}/notes.txt'])
    assert cache.identity_for(RADIUS_REQUEST)[1] != key
    list_base(root, RADIUS_BASE)
    # A pointer that names a file the package does not hold is refused, for the bank and for the mask.
    for pointer_path, member in ((BANK_POINTER, 'candidates'), (ADMISSION_POINTER, 'path')):
        original = (root / pointer_path).read_text(encoding='utf-8')
        write(root, f'{D}/elsewhere.npz', 'elsewhere')
        write(root, pointer_path, jsjson.stringify({**jsjson.parse(original), member: f'{D}/elsewhere.npz'}))
        with pytest.raises(dp.DataPackageError) as refused:
            cache.identity_for(RADIUS_REQUEST)
        assert str(refused.value) == dp.OUTSIDE.format('base', f'{D}/elsewhere.npz')
        write(root, pointer_path, original)
    assert cache.identity_for(RADIUS_REQUEST) == (identity, key)
    # A pointer that is not there fails as a missing file, as it did when it was an input.
    (root / ADMISSION_POINTER).rename(root / 'moved.json')
    with pytest.raises(FileNotFoundError):
        cache.identity_for(RADIUS_REQUEST)


def test_the_check_of_a_results_inputs_reads_the_digests_of_the_package(tmp_path):
    from eeglayoutlab.jobs import nodefs

    root, provenance = radius_root(tmp_path)
    inputs = InputIntegrity(str(root))
    inputs.verify(provenance)
    # No file is hashed by the check itself: the digests are the package's.
    assert inputs._memo == {}
    # A recorded digest that is not the package's, and a recorded path that is no file of the package.
    with pytest.raises(IdentityError, match='^本地前向数据发生变化'):
        inputs.verify({**provenance, 'bank_report_sha256': '0' * 64})
    report = root / f'{D}/report.json'
    original = report.read_bytes()
    report.write_bytes(original + b' ')
    with pytest.raises(IdentityError, match='^本地前向数据发生变化'):
        inputs.verify(provenance)
    report.write_bytes(original)
    inputs.verify(provenance)
    # A package without the report on its list.
    write(root, BUNDLE_LIST, jsjson.stringify({'schema_version': 'eeglayoutlab-data-bundle/1', 'files': [
        {'path': path} for path in RADIUS_BASE if path != f'{D}/report.json']}))
    with pytest.raises(IdentityError, match='^本地前向数据发生变化'):
        inputs.verify(provenance)
    # Under the Node host's rule the check hashes each file, as before.
    with frozen_node_rules():
        other, node_provenance = radius_root(tmp_path / 'node')
        node_inputs = InputIntegrity(str(other))
        node_inputs.verify(node_provenance)
        assert len(node_inputs._memo) >= 4 and nodefs.realpath(str(other / 'data/report.json')) in node_inputs._memo
