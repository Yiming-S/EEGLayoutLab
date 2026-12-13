"""Design-evaluation identity rules without Node: ports of webapp/scripts/check-design-decision.mjs ('source, scalp
and manifest bytes all invalidate the real context identity'), check-data-prior.mjs ('the prior modules and atlas
enter the computation identity only for requests with a prior') and check-design-robustness.mjs ('the robustness
module enters the context identity only for requests that use it').

Each Node test builds `new DesignEvaluationService({root, python: 'python3'})`; here that is
`runtime_config(root, 'python3').native_python` with one InputIntegrity, so memos persist across file changes as in
the Node service.

The code is the service's own rule since slice 5 of the phase 4 plan: the member ``code``, ``{module name: sha256}``
over the import closure of the design worker, and no code file among the rows of ``digests``, which with nothing
left in it left the identity in slice 14. The closure is the
whole static one, so the modules of a data prior and of a robustness protocol are code of every request; what a
prior still adds to the rows is its atlas, and a protocol adds nothing. The Node host's rule (code files among the
rows, the prior's and the protocol's only for requests that use them) is ``key_parity_support.NodeCodeRules``, which
the comparisons with its recorded answers run under.

The data is the service's own rule since slice 9: the member ``data`` names the packages by their content, and the
rows keep what is not package data (``tests/service/test_data_identity.py``). The base files of the synthetic root
are in ``data/external`` (``D``), where a package has them.
"""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from eeglayoutlab.jobs import data_packages, nodefs
from eeglayoutlab.adapters.source_roi import ATLAS_PATH as ATLAS_FILE
from eeglayoutlab.jobs.identity import MANIFEST_ERROR, IdentityError, closure_files, design_context
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.runtime import runtime_config
from eeglayoutlab.schemas import jsjson

import worker_files

from .key_parity_support import design_root, digest, under_node_rules

D = 'data/external'  # key_parity_support.data_dir() under the service's rules

WORKER = 'design_evaluation'

DESIGN = {
    'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'test',
    'xyz_mm': [[(i % 8) * 6, (i // 8) * 6, 0] for i in range(64)],
    'region_indices': [int(i >= 32) for i in range(64)],
}
REQUEST = {'action': 'evaluate', 'design': DESIGN, 'radius_mm': 6, 'seed': 42}
PRIOR = {'region_gain': [1.037, 2.829, 0.09946, 1.344, 0.4122, 1.072, 0.09946], 'rho': 0.2, 'length_mm': 20}
ROBUST_REQUEST = {**REQUEST, 'robustness': 'standard/1'}


class Service:
    """``DesignEvaluationService({root, python: 'python3'})``: its ``context(request)``."""

    def __init__(self, root: str):
        self.config = runtime_config(root, 'python3', env={})
        self.inputs = InputIntegrity(self.config.repository_root)

    def context(self, request):
        return design_context(self.config.repository_root, self.config.native_python, self.inputs, request)


def _write(root: Path, path: str, body: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(body, encoding='utf-8')


def test_source_scalp_and_manifest_bytes_all_invalidate_the_context_identity(tmp_path):
    # check-design-decision.mjs:367. Its first assertion (the reception service's nativeContext equals this
    # context) belongs to signal reception, ported in slice 7.
    root = Path(design_root(tmp_path))
    service = Service(str(root))
    previous = service.context(REQUEST).key
    for path in ('src/eeglayoutlab/workflows/design_evaluation.py', 'src/eeglayoutlab/forward/head_model.py',
                 'src/eeglayoutlab/forward/reception_forward_provider.py', 'src/eeglayoutlab/forward/shared_native_forward.py',
                 'src/eeglayoutlab/forward/scalp_node_table.py', 'src/eeglayoutlab/core/metrics/noise_models.py',
                 'src/eeglayoutlab/forward/head_package.py', f'{D}/sources.npz', f'{D}/scalp/external_scalp_vertices_m.npy',
                 f'{D}/scalp/external_scalp_triangles.npy'):
        _write(root, path, 'changed')
        current = service.context(REQUEST).key
        assert current != previous
        previous = current
    _write(root, f'{D}/admission.npz', 'changed mask')
    with pytest.raises(IdentityError, match='筛选'):
        service.context(REQUEST)
    _write(root, 'results/v2/current_surface_admissibility.json', jsjson.stringify({
        'path': f'{D}/admission.npz', 'sha256': digest('changed mask'), 'geometry_sha256': digest('candidates'),
        'schema_version': 'native-external-exposure/2'}))
    previous = service.context(REQUEST).key
    # A published scalp-node table enters the identity: pointer, manifest, index and row bytes.
    table_dir = 'results/v2/scalp_node_table/' + 't' * 64

    def table_pointer(manifest):
        return jsjson.stringify({'schema': 'scalp-node-superposition/1', 'table_id': 't' * 64,
                                 'manifest_path': table_dir + '/manifest.json', 'manifest_sha256': digest(manifest)})

    for name, body in (('manifest.json', 'manifest'), ('index.npz', 'index'), ('rows.npy', 'rows')):
        _write(root, f'{table_dir}/{name}', body)
    _write(root, 'results/v2/current_scalp_node_table.json', table_pointer('manifest'))
    current = service.context(REQUEST).key
    assert current != previous
    previous = current
    _write(root, f'{table_dir}/rows.npy', 'changed rows')
    current = service.context(REQUEST).key
    assert current != previous
    # A conductivity scenario adds its definition and its own table only when requested.
    _write(root, f'{table_dir}/manifest.json', 'manifest')
    _write(root, f'{table_dir}/rows.npy', 'rows')
    nominal_key = service.context(REQUEST).key
    scenario_request = {**REQUEST, 'conductivity_scenario': 'skull_x2'}
    with pytest.raises(IdentityError, match='尚未预计算'):
        service.context(scenario_request)
    # Without the nominal table the worker would solve FEM before rejecting a scenario.
    (root / 'results/v2/current_scalp_node_table.json').unlink()
    with pytest.raises(IdentityError, match='名义头皮节点表'):
        service.context(scenario_request)
    _write(root, 'results/v2/current_scalp_node_table.json', table_pointer('manifest'))
    scenario_dir = 'results/v2/scalp_node_table_scenarios/skull_x2/' + 's' * 64
    for name, body in (('manifest.json', 'scenario manifest'), ('index.npz', 'scenario index'), ('rows.npy', 'scenario rows')):
        _write(root, f'{scenario_dir}/{name}', body)
    _write(root, 'configs/conductivity_scenarios.json', 'scenarios')
    _write(root, 'results/v2/scalp_node_table_scenarios/skull_x2/current.json', jsjson.stringify({
        'schema': 'scalp-node-superposition/1', 'table_id': 's' * 64, 'manifest_path': scenario_dir + '/manifest.json',
        'manifest_sha256': digest('scenario manifest')}))
    # The scenarios' configuration is code of every request (the evaluation's modules declare it; phase 4, slice 13,
    # step 3): writing it changed the key of a request without a scenario too.
    assert service.context(REQUEST).key != nominal_key
    nominal_key = service.context(REQUEST).key
    previous = service.context(scenario_request).key
    for path in (scenario_dir + '/rows.npy', scenario_dir + '/index.npz'):
        _write(root, path, 'changed')
        current = service.context(scenario_request).key
        assert current != previous
        previous = current
    assert service.context(REQUEST).key == nominal_key
    _write(root, 'configs/conductivity_scenarios.json', 'changed')
    assert service.context(scenario_request).key != previous and service.context(REQUEST).key != nominal_key
    nominal_key = service.context(REQUEST).key
    _write(root, f'{scenario_dir}/manifest.json', 'changed scenario manifest')
    with pytest.raises(IdentityError, match='电导率情景头皮节点表'):
        service.context(scenario_request)
    _write(root, f'{scenario_dir}/manifest.json', 'scenario manifest')
    # A head package adds its package files and its own table only when requested.
    head_request = {**REQUEST, 'head_id': 'ixi002'}
    with pytest.raises(IdentityError, match='尚未预计算'):
        service.context(head_request)
    head, head_table = 'results/v2/heads/ixi002', 'results/v2/heads/ixi002/table/' + 'h' * 64
    head_files = ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz')
    for name in head_files:
        _write(root, f'{head}/{name}', name)
    for name, body in (('manifest.json', 'head manifest'), ('index.npz', 'head index'), ('rows.npy', 'head rows')):
        _write(root, f'{head_table}/{name}', body)
    _write(root, f'{head}/table.json', jsjson.stringify({
        'schema': 'scalp-node-superposition/1', 'table_id': 'h' * 64, 'manifest_path': head_table + '/manifest.json',
        'manifest_sha256': digest('head manifest')}))
    assert service.context(REQUEST).key == nominal_key
    previous = service.context(head_request).key
    for path in (*(f'{head}/{name}' for name in head_files), head_table + '/rows.npy', head_table + '/index.npz'):
        _write(root, path, 'changed')
        current = service.context(head_request).key
        assert current != previous
        previous = current
    assert service.context(REQUEST).key == nominal_key
    _write(root, f'{head_table}/manifest.json', 'changed head manifest')
    with pytest.raises(IdentityError, match='头模头皮节点表'):
        service.context(head_request)
    _write(root, f'{table_dir}/manifest.json', 'changed manifest')
    with pytest.raises(IdentityError, match='头皮节点表'):
        service.context(REQUEST)


def test_the_code_is_the_design_workers_closure_by_module_name(tmp_path):
    """Phase 4, slice 5: ``code`` is ``{module name: sha256}`` over the import closure the root's manifest records
    for the design worker, sorted by name, each the digest of the module's file under ``R/src``, and after the
    modules the resources they declare (slice 13, step 3); the identity holds no rows (slice 14). One byte
    of any module or resource of the closure is another key; a module of another worker's closure alone, or a file
    of ``src`` that no closure names, is not."""
    root = Path(design_root(tmp_path))
    service = Service(str(root))
    first = service.context(REQUEST)
    files, resources = worker_files.closure_paths(WORKER), worker_files.resource_paths(WORKER)
    assert closure_files(str(root), WORKER) == {**files, **resources}
    code = first.identity['code']
    assert list(code) == [*files, *resources] and list(files) == sorted(files) and len(files) > 20
    assert list(resources) == [
        'eeglayoutlab/resources/configs/conductivity_scenarios.json',
        'eeglayoutlab/resources/configs/ernie_fem_point_pilot.json',
        'eeglayoutlab/resources/webapp/public/data/ernie-mni-mapping.json',
        'eeglayoutlab/resources/webapp/public/models/ernie/source-roi.json']
    assert all(code[name] == digest((root / path).read_text(encoding='utf-8'))
               for name, path in {**files, **resources}.items())
    assert files['eeglayoutlab.workers.design_evaluation'] == 'src/eeglayoutlab/workers/design_evaluation.py'
    assert files['eeglayoutlab'] == 'src/eeglayoutlab/__init__.py'  # a package is its __init__.py
    assert code['eeglayoutlab.core.metrics.metrics'] == digest('# eeglayoutlab.core.metrics.metrics\n')
    # No rows: what was neither code nor package data, none is left (the configuration is a declared resource
    # since slice 13, step 3, and the twelve other files of this root are files of ``base``, named in ``data``), so
    # ``digests`` left the identity (slice 14).
    assert 'digests' not in first.identity and list(first.identity['data']) == ['base']
    # Every module of the closure, whatever a request uses of it.
    previous = first.key
    for module, path in files.items():
        _write(root, path, f'changed {module}')
        current = service.context(REQUEST)
        assert current.key != previous, module
        assert current.identity['code'][module] == digest(f'changed {module}')
        assert current.identity['data'] == first.identity['data']
        previous = current.key
    # Every resource the closure declares, whatever a request uses of it (one byte more keeps the JSON valid).
    for name, path in resources.items():
        _write(root, path, (root / path).read_text(encoding='utf-8') + '\n')
        current = service.context(REQUEST)
        assert current.key != previous and current.identity['code'][name] == digest((root / path).read_text()), name
        previous = current.key
    # What only other workers import, and what no worker does, is not this calculation's code.
    others = {module: path for module, path in worker_files.closure_paths().items() if module not in files}
    assert {'eeglayoutlab.workflows.electrode_editor', 'eeglayoutlab.workflows.source_reception',
            'eeglayoutlab.workflows.personal_head', 'eeglayoutlab.workflows.local_radius_compute'} <= set(others)
    for path in (*others.values(), 'src/eeglayoutlab/unlisted.py', 'src/eeglayoutlab/workflows/unlisted.py',
                 'scripts/design_evaluation.py', 'scripts/inspect_ernie_cortical_forward.py'):
        _write(root, path, 'changed')
        assert service.context(REQUEST).key == previous, path


def test_a_missing_module_fails_like_a_missing_input_and_a_missing_manifest_with_its_own_message(tmp_path):
    root = Path(design_root(tmp_path))
    files = worker_files.closure_paths(WORKER)
    assert Service(str(root)).context(REQUEST)
    (root / files['eeglayoutlab.core.metrics.noise_models']).unlink()
    with pytest.raises(FileNotFoundError):
        Service(str(root)).context(REQUEST)
    (root / files['eeglayoutlab.core.metrics.noise_models']).mkdir()
    with pytest.raises(IsADirectoryError):
        Service(str(root)).context(REQUEST)
    (root / files['eeglayoutlab.core.metrics.noise_models']).rmdir()
    _write(root, files['eeglayoutlab.core.metrics.noise_models'], 'back')
    assert Service(str(root)).context(REQUEST)
    # A module linked out of the root is refused as any input is.
    outside = tmp_path / 'outside.py'
    outside.write_text('outside', encoding='utf-8')
    (root / files['eeglayoutlab.core.metrics.metrics']).unlink()
    (root / files['eeglayoutlab.core.metrics.metrics']).symlink_to(outside)
    with pytest.raises(IdentityError, match='^输入文件超出本项目$'):
        Service(str(root)).context(REQUEST)
    (root / files['eeglayoutlab.core.metrics.metrics']).unlink()
    _write(root, files['eeglayoutlab.core.metrics.metrics'], 'back')
    # The manifest of closures: missing, not a manifest, or without the worker.
    manifest = root / 'src/eeglayoutlab/workers/closures.json'
    recorded = manifest.read_text(encoding='utf-8')
    for text in (None, 'not json', '{"schema": "another/1", "workers": {}}',
                 '{"schema": "eeglayoutlab-worker-closures/1", "workers": {}}',
                 '{"schema": "eeglayoutlab-worker-closures/1", "workers": {"design_evaluation": "compact_eeg"}}'):
        if text is None:
            manifest.unlink()
        else:
            manifest.write_text(text, encoding='utf-8')
        with pytest.raises(IdentityError) as refused:
            Service(str(root)).context(REQUEST)
        assert str(refused.value) == MANIFEST_ERROR, text
    manifest.write_text(recorded, encoding='utf-8')
    assert Service(str(root)).context(REQUEST)
    # A root of before the slice (no manifest, no closure) forms no identity.
    with pytest.raises(IdentityError) as refused:
        Service(design_root(tmp_path / 'bare', worker_code=False)).context(REQUEST)
    assert str(refused.value) == MANIFEST_ERROR


def test_a_prior_adds_no_row_and_its_modules_and_its_atlas_are_code_of_every_request(tmp_path):
    """check-data-prior.mjs:98 under the closure rule: the prior's modules are in the design worker's closure, so
    they are code of every request (the plan's decision 1: no gate for a request option), and so is the atlas the
    prior weighs regions by, which its module declares (phase 4, slice 13, step 3: the user's answer (a)); a prior
    adds no row. Its last part (the radius queue's identity) is test_radius.py's."""
    root = Path(design_root(tmp_path))
    service = Service(str(root))
    plain, with_prior = service.context(REQUEST), service.context({**REQUEST, 'data_prior': PRIOR})
    assert ATLAS_FILE == 'webapp/public/models/ernie/source-roi.json'
    atlas = f'eeglayoutlab/resources/{ATLAS_FILE}'
    assert with_prior.identity == plain.identity and with_prior.key != plain.key  # the request alone differs
    assert 'digests' not in plain.identity and plain.identity['code'][atlas] == digest('atlas')
    modules = ('eeglayoutlab.workflows.data_prior', 'eeglayoutlab.adapters.formats.eeg_recording')
    assert set(modules) <= set(plain.identity['code'])
    files = worker_files.closure_paths(WORKER)
    # The atlas: the key of every request.
    _write(root, ATLAS_FILE, 'changed')
    assert service.context(REQUEST).key != plain.key
    changed = service.context({**REQUEST, 'data_prior': PRIOR})
    assert changed.key != with_prior.key and changed.identity['code'][atlas] == digest('changed')
    # A module of the prior: every key.
    for module in modules:
        before = service.context(REQUEST).key, service.context({**REQUEST, 'data_prior': PRIOR}).key
        _write(root, files[module], f'changed {module}')
        after = service.context(REQUEST).key, service.context({**REQUEST, 'data_prior': PRIOR}).key
        assert after[0] != before[0] and after[1] != before[1], module
    # Without the atlas every request fails as with a missing input, a prior or not.
    (root / ATLAS_FILE).unlink()
    for request in (REQUEST, {**REQUEST, 'data_prior': PRIOR}):
        with pytest.raises(FileNotFoundError):
            service.context(request)


def test_the_robustness_module_is_code_of_every_request_and_a_protocol_adds_no_row(tmp_path):
    """check-design-robustness.mjs:80 under the closure rule: the robustness module is in the design worker's
    closure, so it is code of every request, and a request with a protocol has the rows and the code of one
    without (its key differs by the request alone)."""
    root = Path(design_root(tmp_path))
    service = Service(str(root))
    plain, robust = service.context(REQUEST), service.context(ROBUST_REQUEST)
    module = 'eeglayoutlab.workflows.design_robustness'
    path = worker_files.closure_paths(WORKER)[module]
    assert path == 'src/eeglayoutlab/workflows/design_robustness.py'
    assert 'digests' not in plain.identity and 'digests' not in robust.identity
    assert module in plain.identity['code']
    assert jsjson.stringify(robust.identity) == jsjson.stringify(plain.identity) and robust.key != plain.key
    _write(root, path, 'changed')
    assert service.context(REQUEST).key != plain.key
    assert service.context(ROBUST_REQUEST).key != robust.key
    assert service.context(ROBUST_REQUEST).identity['code'][module] == digest('changed')


def test_identity_members_and_key_formula(tmp_path):
    service = Service(design_root(tmp_path))
    context = service.context(REQUEST)
    # No member ``python`` since phase 4, slice 10: the interpreter is in a key as ``runtime`` alone, by its
    # platform and distributions, and no path is in a key. No member ``digests`` and the version of 1.0 since
    # slice 14.
    assert list(context.identity) == ['schema', 'code', 'data', 'threads', 'runtime']
    assert context.identity['schema'] == 'design-evaluation-cache/2'
    assert context.identity['threads'] == 1
    assert context.key == jsjson.sha256_hex({'request': REQUEST, 'identity': context.identity})
    assert jsjson.parse(jsjson.stringify(context.admission))['schema_version'] == 'native-external-exposure/1'


def test_symlink_leaving_the_root_is_refused(tmp_path):
    """A row that is not package data (the configuration) is refused as every input was; a file of a package that
    is a link is no file of the package, wherever it leads."""
    root = Path(design_root(tmp_path / 'row'))
    outside = tmp_path / 'outside.json'
    outside.write_bytes((root / 'configs/ernie_fem_point_pilot.json').read_bytes())
    (root / 'configs/ernie_fem_point_pilot.json').unlink()
    (root / 'configs/ernie_fem_point_pilot.json').symlink_to(outside)
    with pytest.raises(IdentityError, match='^输入文件超出本项目$'):
        Service(str(root)).context(REQUEST)
    root = Path(design_root(tmp_path / 'package', broken='escape'))
    with pytest.raises(data_packages.DataPackageError) as refused:
        Service(str(root)).context(REQUEST)
    assert refused.value.package == 'base' and f'{D}/sources.npz' in str(refused.value)


def test_missing_inputs_raise_file_not_found(tmp_path):
    """A pointer or a configuration that is not there fails as a missing file; a file of a package that is not
    there is a package that is not whole, refused by name with the file."""
    for broken in ('no_pointer',):
        root = design_root(tmp_path / broken, broken=broken)
        with pytest.raises(FileNotFoundError):
            Service(root).context(REQUEST)
    root = Path(design_root(tmp_path / 'no_config'))
    (root / 'configs/ernie_fem_point_pilot.json').unlink()
    with pytest.raises(FileNotFoundError):
        Service(str(root)).context(REQUEST)
    with pytest.raises(data_packages.DataPackageError) as refused:
        Service(design_root(tmp_path / 'no_source', broken='no_source')).context(REQUEST)
    assert (refused.value.package, refused.value.missing) == ('base', (f'{D}/sources.npz',))


def test_a_file_that_changes_while_it_is_hashed_is_refused(tmp_path, monkeypatch):
    # local-input-integrity.mjs:16: the stamp is taken again after reading, so bytes of a file rewritten during
    # the read (a concurrent publish) never enter a key or the memo.
    root = design_root(tmp_path)
    inputs = InputIntegrity(root)
    target = nodefs.realpath(f'{root}/{D}/sources.npz')
    real_stat, calls = nodefs.stat, []

    def stat(path):
        info = real_stat(path)
        if path != target:
            return info
        calls.append(path)
        if len(calls) != 2:
            return info
        return SimpleNamespace(st_dev=info.st_dev, st_ino=info.st_ino, st_size=info.st_size,
                               st_mtime_ns=info.st_mtime_ns + 1, st_ctime_ns=info.st_ctime_ns)

    monkeypatch.setattr(nodefs, 'stat', stat)
    with pytest.raises(IdentityError, match='^输入文件正在变化$'):
        inputs.digest(f'{D}/sources.npz')
    assert len(calls) == 2 and inputs._memo == {}
    assert inputs.digest(f'{D}/sources.npz') == digest('sources')
    assert list(inputs._memo) == [target]


@under_node_rules
def test_runtime_rows_name_files_as_node_lists_them(tmp_path, monkeypatch):
    # Node's readdir decodes a name that is not UTF-8 with U+FFFD (that row then fails with ENOENT); os.listdir
    # of a str would keep it as a surrogate escape that opens the file. macOS cannot create such a name, so the
    # listing is replaced; tests/service/test_key_parity.py runs the real file on Linux (the bad-utf8 root).
    # The rows of a managed interpreter are the Node host's rule (the service names a runtime by its distributions
    # since phase 4, slice 10), so this runs under its frozen rules.
    root = design_root(tmp_path, runtime='simnibs')
    conda = f'{root}/.runtime/simnibs-4.6.0/conda-meta'
    real_listdir = os.listdir

    def listdir(path):
        names = real_listdir(path)
        if path == os.fsencode(conda):
            return [*names, b'\xff.json']
        return [*names, '\udcff.json'] if path == conda else names

    class Recorder:
        def digest_all(self, files):
            self.files = files
            raise LookupError('recorded')

    monkeypatch.setattr(os, 'listdir', listdir)
    recorder = Recorder()
    with pytest.raises(LookupError):
        design_context(root, f'{root}/.runtime/simnibs-4.6.0/bin/python', recorder, REQUEST)
    rows = [path for path in recorder.files if path.startswith('.runtime/simnibs-4.6.0/conda-meta/')]
    assert '.runtime/simnibs-4.6.0/conda-meta/\ufffd.json' in rows
    assert not any('\udcff' in path for path in rows)
