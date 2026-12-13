"""Shared setup for the key parity tests (tests/service/README.md).

``design_root`` builds a synthetic scientific root, a Python port of ``designContextRoot`` in
``webapp/scripts/helpers/robustness-fixture.mjs`` with a switch for each variant in ``ROOTS``. ``synthetic_cases``
crosses the roots with interpreter configurations (``CONFIGS``) and requests (``REQUESTS`` and the canonical design
requests of the schema parity corpus); ``run_node`` runs the Node driver ``tests/service/parity/identity.mjs`` once
over a list of cases and ``PythonCases`` computes the same cases with ``eeglayoutlab.jobs``.

Like tests/schema_parity_support.py: without Node, or without Pydantic (the service extra, so the native runtime
suite runs unchanged), the parity tests are skipped; with ``EEG_REQUIRE_SCHEMA_PARITY=1`` (set in CI) a missing
dependency is an error instead.

Optimization batch 3 departs from the frozen Node host's identities in four rules, and phase 4 in where a worker is,
how an identity names its code, data and runtime, where records are, and in the versions and members of the
identities of 1.0 (``NODE_DEPARTURES``, ten rules). The service keeps none of the host's file lists, versions or
shapes: they are the ``NODE_*`` constants and functions here.
``frozen_node_rules`` (the ``node_identity_rules`` fixture of tests/conftest.py, the ``under_node_rules`` decorator)
puts Node's rules back in this process, with 0.x's versions of the formats that 1.0 moved on (``NODE_FORMAT_VERSIONS``),
so every comparison with Node still checks everything else byte for byte;
Python's own rules are pinned by Python-only tests.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass
import functools
import errno
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Callable, Optional
import unicodedata

import pytest

from moved_modules import MOVED, MOVED_PACKAGES

from eeglayoutlab.jobs import identity as identity_module, radius as radius_module
from eeglayoutlab.jobs.identity import IdentityError, JSTypeError, design_context
from eeglayoutlab.jobs.integrity import InputIntegrity
from eeglayoutlab.jobs.runtime import runtime_config
from eeglayoutlab.schemas import jsjson
from schema_parity_support import CORPUS, REQUIRED, is_divergent, require  # noqa: F401 - re-exported
import worker_files

ROOT = Path(__file__).resolve().parents[2]


def _node_available() -> bool:
    if not REQUIRED and importlib.util.find_spec('pydantic') is None:
        return False
    if shutil.which('node') is None:
        if REQUIRED:
            raise RuntimeError('EEG_REQUIRE_SCHEMA_PARITY=1 but Node is not on PATH')
        return False
    return True


NODE = _node_available()
needs_node = pytest.mark.skipif(not NODE, reason='Node and the service extra are required for the comparisons with '
                                'Node: the live ones run it, the ones with the recorded host are skipped with them')


def digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


# --- Synthetic roots -------------------------------------------------------------------------------------------

BANK = 'results/v2/bank/runs/r/batches/b/bank.npz'
TABLE_DIR = 'results/v2/scalp_node_table/' + 't' * 64
SCENARIOS = ('skull_x2', 'skull_x0.5')
HEADS = ('ixi002', 'a', 'a_b-c', 'a' * 40)
NATIVE = '.runtime/simnibs-4.6.0'
TABLE_RUNTIME = '.runtime/compute-linux-64'
SITE = 'lib/python3.11/site-packages'
# Code-unit order differs from code-point order for the last two: U+1F600 is D83D DE00 in UTF-16, before U+FF5A.
CONDA_META = ('b.json', 'a.json', 'Z.json', '\u00e4.json', '\uff5a.json', '\U0001F600.json', 'history', 'notes.json.bak')
# JavaScript's '.' does not match a line terminator (\n, \r, U+2028, U+2029) and its '$' is only the end of the
# text, so the names that contain one, or end in '\n', never match the dist-info rules; Python's '.' and '$' would.
LINE_TERMINATOR_DIST_INFO = ('numpy-a\nb.dist-info', 'numpy-a\rb.dist-info', 'numpy-a\u2028b.dist-info',
                             'scipy-a\u2029b.dist-info', 'numpy-1.dist-info\n')
NATIVE_DIST_INFO = ('simnibs-4.6.0.dist-info', 'cortech-0.1.dist-info', 'numpy-2.3.0.dist-info', 'scipy-1.17.1.dist-info',
                    'numpy-.dist-info', 'numba-0.60.0.dist-info', 'numpyx-1.0.dist-info', 'Numpy-1.0.dist-info',
                    'numpy-2.3.0.dist-info.bak', 'simnibs.dist-info', *LINE_TERMINATOR_DIST_INFO)
TABLE_DIST_INFO = ('cortech-0.1.dist-info', 'llvmlite-0.43.0.dist-info', 'nibabel-5.3.2.dist-info', 'numba-0.60.0.dist-info',
                   'numpy-2.3.0.dist-info', 'scipy-1.17.1.dist-info', 'simnibs-4.6.0.dist-info', 'matplotlib-3.10.8.dist-info',
                   *LINE_TERMINATOR_DIST_INFO)

# One broken input each. The scenario and head breaks change SCENARIOS[0] and HEADS[0].
BREAKS = (
    'no_pointer', 'no_source', 'escape', 'escape_prefix', 'report_absolute',
    # the identity checks after the digests
    'bank_sha', 'candidate_sha', 'admission_sha', 'admission_geometry', 'table_sha', 'scenario_sha', 'head_sha',
    # optional pointers: only ENOENT is tolerated
    'table_dir', 'scenario_dir', 'head_dir', 'table_corrupt', 'scenario_corrupt', 'head_corrupt',
    # pointer files read as Node reads them: a BOM is not JSON
    'admission_bom',
    # pointer values Node's code trips over, or skips when they are falsy
    'admission_null', 'table_array', 'table_string', 'table_object', 'table_false', 'table_zero', 'table_empty',
    'table_null', 'scenario_false', 'scenario_null', 'head_zero', 'head_null', 'mesh_null', 'mesh_nul', 'no_mesh_path',
    'no_source_inputs', 'no_init', 'dir_init',
    # an input that cannot be opened (mode 000; not for a user who can read anything)
    'unreadable_sources',
)
# Two breaks in different stages. Synchronous argument errors always settle before any I/O (a path that is not
# a string before one with a NUL byte) and the identity checks run one after another once every digest is in.
# Between the file stages (real paths, opens, reads: a directory opens and fails at its first read) the order is
# fixed only with one thread-pool worker, which the driver uses (NODE_ENV).
COMBINED = (
    'no_init+no_mesh_path', 'mesh_nul+no_init', 'mesh_nul+no_source_inputs', 'dir_init+no_source',
    'dir_init+unreadable_sources',
    'bank_sha+candidate_sha', 'candidate_sha+admission_sha', 'admission_sha+table_sha', 'table_sha+scenario_sha',
    'scenario_sha+head_sha',
)
# A name that is not UTF-8, which Node reads back as U+FFFD; macOS refuses to create it (EILSEQ).
BAD_UTF8_NAME = b'\xff.json'


def _write(root: Path, path: str, body: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding='utf-8')
    worker_files.packages(root, path)  # a worker module is found by ``python -m``


def _runtime_tree(root: Path, runtime: str, dist_info: tuple[str, ...], simnibs: bool, link: bool) -> None:
    # A non-executable interpreter: the Linux fingerprint fails the same way (EACCES) for Node and Python.
    if link:
        _write(root, f'{runtime}/bin/python3.11', 'interpreter')
        (root / runtime / 'bin/python').symlink_to('python3.11')
    else:
        _write(root, f'{runtime}/bin/python', 'interpreter')
    for name in CONDA_META:
        _write(root, f'{runtime}/conda-meta/{name}', f'record {name}')
    for name in dist_info:
        _write(root, f'{runtime}/{SITE}/{name}/METADATA', f'metadata {name}')
    if simnibs:
        _write(root, f'{runtime}/{SITE}/simnibs/simulation/fem.py', 'fem')
        _write(root, f'{runtime}/{SITE}/simnibs/mesh_tools/mesh_io.py', 'mesh io')


BUNDLE_LIST = 'data/manifest.json'


def data_dir() -> str:
    """Where a synthetic root keeps its base files: ``data`` under the Node host's rules, as its recorded answers
    have them, and ``data/external`` under the service's own, a namespace of the data packages."""
    return 'data' if node_rules_in_force() else 'data/external'


def list_base(root: Any, paths: Any) -> None:
    """Adds ``paths`` to the list of the base package of ``root`` (``data/manifest.json``, made when it is not
    there); a path already listed stays where it is. Under the Node host's rules nothing is written."""
    if node_rules_in_force():
        return
    target = Path(root) / BUNDLE_LIST
    listed = ([record['path'] for record in jsjson.parse(target.read_text(encoding='utf-8'))['files']]
              if target.is_file() else [])
    listed += [path for path in paths if path not in listed]
    _write(Path(root), BUNDLE_LIST, jsjson.stringify({'schema_version': 'eeglayoutlab-data-bundle/1',
                                                      'files': [{'path': path} for path in listed]}))


def design_root(directory: Path, *, table: bool = False, scenarios: tuple[str, ...] = (), heads: tuple[str, ...] = (),
                runtime: Optional[str] = None, odd_pointers: bool = False, symlinked: bool = False,
                broken: Optional[str] = None, spelling: Optional[str] = None, lexical: bool = False,
                bad_utf8: bool = False, odd_bytes: bool = False, worker_code: bool = True) -> str:
    """A scientific root with placeholder files for every input of a design-evaluation context identity.

    The base tree is ``designContextRoot``'s. ``table`` adds the nominal scalp-node table, ``scenarios`` and
    ``heads`` their pointers and tables (as check-design-decision.mjs builds them), ``runtime`` a fake
    ``simnibs`` (SimNIBS), ``compute-linux-64`` (table runtime), ``both`` or ``dangling`` (a broken
    ``bin/python`` link) tree, ``odd_pointers`` raw pointer strings that are not normalized, ``symlinked`` returns
    a symbolic link to the tree instead of the tree, and ``broken`` breaks one thing (``BREAKS``) or two
    (``'a+b'``, ``COMBINED``).

    The others are about how Node resolves real paths (``eeglayoutlab.jobs.nodefs``). ``spelling`` returns the
    root in another letter case (``upper-root``) or Unicode normalization (``nfd-root``, the tree being named
    ``trée`` in NFC), or keeps it and links ``data/sources.npz`` to a target that spells the root that way
    (``upper-link``, ``nfd-link``); on a case- and normalization-insensitive volume (macOS) the spelled path is the
    same file, elsewhere it does not exist. ``lexical`` returns a link whose target has ``..`` after a symbolic
    link: the kernel reaches the tree, ``fs.realpathSync`` a decoy copy whose ``paths.py`` differs.
    ``bad_utf8`` adds a conda record named ``BAD_UTF8_NAME`` where the file system allows it. ``odd_bytes``
    puts bytes that are not UTF-8 in a string of the admission pointer (Node reads them as U+FFFD) and makes
    ``source_inputs`` the escape of a lone surrogate, which Node opens as the file named U+FFFD.
    ``worker_code`` adds the code the service's identities hash beyond Node's lists: under the service's own rules
    the workers' closures (``worker_files.code_tree``), under Node's the modules batch 3 listed; without it the tree is the
    one of before batch 3. Returns the root string to configure.

    Since phase 4, slice 9 an identity names data packages. Under the service's own rules the tree is a root that
    holds them: the base files are under ``data/external`` (``data_dir()``; a package has no file elsewhere in
    ``data``) and ``data/manifest.json`` lists them. Under the Node host's the tree is the one its recorded answers
    were made on, with those files in ``data`` and no list.
    """
    names = set(broken.split('+')) if broken else set()
    assert names <= set(BREAKS)
    assert spelling in (None, 'upper-root', 'nfd-root', 'upper-link', 'nfd-link')
    D = data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    root = directory / ('tr\u00e9e' if spelling in ('nfd-root', 'nfd-link') else 'tree')
    root.mkdir()
    pointer = {'path': BANK, 'candidates': f'{D}/candidates.npz', 'report': f'{D}/report.json', 'sha256': digest('bank')}
    config = {'mesh_path': f'{D}/head.msh', 'external_node_mapping_path': f'{D}/scalp/mapping.npy'}
    manifest = {'source_inputs': f'{D}/sources.npz'}
    admission = {'path': f'{D}/admission.npz', 'sha256': digest('mask'), 'geometry_sha256': digest('candidates'),
                 'schema_version': 'native-external-exposure/1'}
    report = {'candidate_sha256': digest('candidates')}
    if odd_pointers:
        # Raw strings are digest keys verbatim; join and dirname normalize only the paths Node builds from them.
        pointer['path'] = './results//v2/bank/runs/r/batches/b/bank.npz'
        pointer['candidates'] = str(root / f'{D}/candidates.npz')  # absolute: InputIntegrity resolves it as is
        manifest['source_inputs'] = f'{D}/x/../sources.npz'
        config['mesh_path'] = f'{D}/head.msh/'
        config['external_node_mapping_path'] = f'{D}//scalp/./mapping.npy'
    if 'report_absolute' in names:
        # Digested through resolve (absolute wins), but read through join(root, ...): the read fails.
        pointer['report'] = str(root / f'{D}/report.json')
    if 'bank_sha' in names:
        pointer['sha256'] = digest('another bank')
    if 'candidate_sha' in names:
        report['candidate_sha256'] = digest('other candidates')
    if 'admission_sha' in names:
        admission['sha256'] = digest('another mask')
    if 'admission_geometry' in names:
        # The mask file is intact, but it was screened for other candidates.
        admission['geometry_sha256'] = digest('old candidates')
    if 'mesh_null' in names:
        config['mesh_path'] = None
    if 'mesh_nul' in names:
        config['mesh_path'] = f'{D}/head.msh\0'
    if 'no_mesh_path' in names:
        del config['mesh_path']
    if 'no_source_inputs' in names:
        del manifest['source_inputs']
    if odd_bytes:
        admission['note'] = 'NOT-UTF-8'
        manifest['source_inputs'] = f'{D}/\ud800.npz'
    files = {
        'results/v2/current_multiregion_bank.json': jsjson.stringify(pointer),
        'results/v2/current_surface_admissibility.json': jsjson.stringify(admission),
        f'{D}/admission.npz': 'mask', BANK: 'bank', f'{D}/candidates.npz': 'candidates',
        f'{D}/report.json': jsjson.stringify(report),
        'results/v2/bank/runs/r/run_manifest.json': jsjson.stringify(manifest),
        'configs/ernie_fem_point_pilot.json': jsjson.stringify(config),
        f'{D}/head.msh': 'mesh', f'{D}/scalp/mapping.npy': 'mapping', f'{D}/scalp/external_scalp_vertices_m.npy': 'vertices',
        f'{D}/scalp/external_scalp_triangles.npy': 'triangles', f'{D}/sources.npz': 'sources',
        'webapp/public/models/ernie/source-roi.json': 'atlas',
    }
    for path in BASE_WORKFLOW_FILES:
        files[path] = 'code'
    # The code, by the rules in force. Under the Node host's (the roots of the recorded comparisons): the files of
    # its lists and, with ``worker_code``, the modules the service hashed beyond them when the recordings were made.
    # Under the service's own: the closures of the workers (``worker_files.code_tree``).
    if node_rules_in_force():
        for path in NODE_DESIGN_CODE_FILES:
            files[path] = 'code'
        if worker_code:
            for path in (*RECORDED_RADIUS_WORKER_CODE, *RECORDED_DESIGN_WORKFLOW):
                files.setdefault(path, 'code')
    code_modules = not node_rules_in_force() and worker_code
    if table or scenarios or heads:
        files[f'{TABLE_DIR}/manifest.json'] = 'manifest'
        files[f'{TABLE_DIR}/index.npz'] = 'index'
        files[f'{TABLE_DIR}/rows.npy'] = 'rows'
        files['results/v2/current_scalp_node_table.json'] = jsjson.stringify({
            'schema': 'scalp-node-superposition/1', 'table_id': 't' * 64, 'manifest_path': f'{TABLE_DIR}/manifest.json',
            'manifest_sha256': digest('another manifest' if 'table_sha' in names else 'manifest')})
    if scenarios:
        files['configs/conductivity_scenarios.json'] = 'scenarios'
    for name in scenarios:
        scenario_dir = f'results/v2/scalp_node_table_scenarios/{name}/' + 's' * 64
        for part in ('manifest.json', 'index.npz', 'rows.npy'):
            files[f'{scenario_dir}/{part}'] = f'scenario {name} {part}'
        wrong = 'scenario_sha' in names and name == SCENARIOS[0]
        files[f'results/v2/scalp_node_table_scenarios/{name}/current.json'] = jsjson.stringify({
            'schema': 'scalp-node-superposition/1', 'table_id': 's' * 64, 'manifest_path': f'{scenario_dir}/manifest.json',
            'manifest_sha256': digest('changed' if wrong else f'scenario {name} manifest.json')})
    for head_id in heads:
        head = f'results/v2/heads/{head_id}'
        head_table = f'{head}/table/' + 'h' * 64
        for name in ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz'):
            files[f'{head}/{name}'] = f'{head_id} {name}'
        for part in ('manifest.json', 'index.npz', 'rows.npy'):
            files[f'{head_table}/{part}'] = f'head {head_id} {part}'
        wrong = 'head_sha' in names and head_id == HEADS[0]
        files[f'{head}/table.json'] = jsjson.stringify({
            'schema': 'scalp-node-superposition/1', 'table_id': 'h' * 64, 'manifest_path': f'{head_table}/manifest.json',
            'manifest_sha256': digest('changed' if wrong else f'head {head_id} manifest.json')})
    table_pointer = 'results/v2/current_scalp_node_table.json'
    scenario_pointer = f'results/v2/scalp_node_table_scenarios/{SCENARIOS[0]}/current.json'
    head_pointer = f'results/v2/heads/{HEADS[0]}/table.json'
    admission_pointer = 'results/v2/current_surface_admissibility.json'
    corrupt = '{"schema":"scalp-node-superposition/1","manifest_path":'  # a pointer cut short while written
    for name, path, body in (('table_corrupt', table_pointer, corrupt), ('scenario_corrupt', scenario_pointer, corrupt),
                             ('head_corrupt', head_pointer, corrupt), ('table_array', table_pointer, '[]'),
                             ('table_string', table_pointer, '"x"'), ('table_object', table_pointer, '{}'),
                             ('table_false', table_pointer, 'false'), ('table_zero', table_pointer, '0'),
                             ('table_empty', table_pointer, '""'), ('table_null', table_pointer, 'null'),
                             ('scenario_false', scenario_pointer, 'false'), ('scenario_null', scenario_pointer, 'null'),
                             ('head_zero', head_pointer, '0'), ('head_null', head_pointer, 'null'),
                             ('admission_null', admission_pointer, 'null'),
                             ('admission_bom', admission_pointer, '\ufeff' + files[admission_pointer])):
        if name in names:
            files[path] = body
    for path, body in files.items():
        _write(root, path, body)
    # The list of the base package (``eeglayoutlab.data.catalog``): the files the bank, the admission and the
    # configuration name, at the paths the tree holds them.
    list_base(root, ['results/v2/current_multiregion_bank.json', BANK, f'{D}/candidates.npz', f'{D}/report.json',
                     'results/v2/current_surface_admissibility.json', f'{D}/admission.npz', f'{D}/head.msh',
                     f'{D}/scalp/mapping.npy', 'results/v2/bank/runs/r/run_manifest.json', f'{D}/sources.npz',
                     f'{D}/scalp/external_scalp_vertices_m.npy', f'{D}/scalp/external_scalp_triangles.npy'])
    if code_modules:
        worker_files.code_tree(root)
    if odd_bytes:
        text = (root / admission_pointer).read_bytes()
        (root / admission_pointer).write_bytes(text.replace(b'NOT-UTF-8', b'a\xffb\xed\xa0\x80c\xc3'))
        _write(root, f'{D}/\ufffd.npz', 'sources')
        (root / f'{D}/sources.npz').unlink()
    if 'unreadable_sources' in names:
        (root / f'{D}/sources.npz').chmod(0)
    for name, path in (('table_dir', table_pointer), ('scenario_dir', scenario_pointer), ('head_dir', head_pointer),
                       ('dir_init', 'src/compact_eeg/workflows/__init__.py')):
        if name in names:
            (root / path).unlink()
            (root / path).mkdir()
    if 'no_pointer' in names:
        (root / 'results/v2/current_multiregion_bank.json').unlink()
    if 'no_source' in names:
        (root / f'{D}/sources.npz').unlink()
    if 'no_init' in names:
        (root / 'src/compact_eeg/workflows/__init__.py').unlink()
    # A link out of the project; for escape_prefix its target shares the root's string prefix (tree-outside).
    for name, outside in (('escape', directory / 'outside-sources.npz'),
                          ('escape_prefix', directory / f'{root.name}-outside/sources.npz')):
        if name in names:
            outside.parent.mkdir(exist_ok=True)
            outside.write_text('sources', encoding='utf-8')
            (root / f'{D}/sources.npz').unlink()
            (root / f'{D}/sources.npz').symlink_to(outside)
    if spelling in ('upper-link', 'nfd-link'):
        # An absolute link inside the project whose target spells the root differently.
        (root / f'{D}/real-sources.npz').write_text('sources', encoding='utf-8')
        (root / f'{D}/sources.npz').unlink()
        spelled = str(directory / root.name.upper()) if spelling == 'upper-link' else unicodedata.normalize('NFD', str(root))
        (root / f'{D}/sources.npz').symlink_to(spelled + f'/{D}/real-sources.npz')
    if runtime in ('simnibs', 'both'):
        _runtime_tree(root, NATIVE, NATIVE_DIST_INFO, simnibs=True, link=True)
    if runtime in ('compute-linux-64', 'both'):
        _runtime_tree(root, TABLE_RUNTIME, TABLE_DIST_INFO, simnibs=False, link=False)
    if runtime == 'dangling':
        (root / NATIVE / 'bin').mkdir(parents=True)
        (root / NATIVE / 'bin/python').symlink_to('python3.11')
    if runtime is not None and runtime not in ('simnibs', 'both', 'compute-linux-64', 'dangling'):
        raise ValueError(runtime)
    # A second spelling of the managed interpreter, through a link in the tree.
    if runtime in ('simnibs', 'both'):
        (root / 'py-link').symlink_to(f'{NATIVE}/bin/python')
    if bad_utf8:
        try:
            descriptor = os.open(os.fsencode(root / NATIVE / 'conda-meta') + b'/' + BAD_UTF8_NAME,
                                 os.O_WRONLY | os.O_CREAT, 0o644)
        except OSError:
            pass  # EILSEQ on macOS
        else:
            os.write(descriptor, b'record')
            os.close(descriptor)
    if symlinked:
        link = directory / 'link'
        link.symlink_to(root)
        return str(link)
    if lexical:
        # link -> alias/../real, alias -> deep/b: the kernel reads deep/real (the tree), realpathSync real (a decoy).
        decoy = directory / 'decoy'
        shutil.copytree(root, decoy, symlinks=True)
        (decoy / 'src/compact_eeg/workflows/paths.py').write_text('decoy code', encoding='utf-8')
        (directory / 'deep/b').mkdir(parents=True)
        (directory / 'deep/real').symlink_to(root)
        (directory / 'alias').symlink_to(directory / 'deep/b')
        (directory / 'real').symlink_to(decoy)
        (directory / 'link').symlink_to('alias/../real')
        return str(directory / 'link')
    if spelling == 'upper-root':
        return str(directory / root.name.upper())
    if spelling == 'nfd-root':
        return unicodedata.normalize('NFD', str(root))
    return str(root)


def _broken_options(broken: str) -> dict:
    names = broken.split('+')
    if any(name.startswith(('scenario_', 'head_')) for name in names):
        return {'broken': broken, 'table': True, 'scenarios': SCENARIOS, 'heads': HEADS}
    return {'broken': broken, 'table': any(name.startswith('table_') for name in names)}


# --- Cases -------------------------------------------------------------------------------------------------------

ROOTS: dict[str, dict] = {
    'base': {},
    'table': {'table': True},
    'full': {'table': True, 'scenarios': SCENARIOS, 'heads': HEADS},
    'simnibs': {'runtime': 'simnibs'},
    'linux64': {'runtime': 'compute-linux-64'},
    'both': {'runtime': 'both', 'table': True},
    'dangling': {'runtime': 'dangling'},
    'odd': {'odd_pointers': True, 'table': True},
    'symlinked': {'runtime': 'simnibs', 'symlinked': True},
    'lexical': {'lexical': True},
    'upper-root': {'spelling': 'upper-root'},
    'nfd-root': {'spelling': 'nfd-root'},
    'upper-link': {'spelling': 'upper-link'},
    'nfd-link': {'spelling': 'nfd-link'},
    'bad-utf8': {'runtime': 'simnibs', 'bad_utf8': True},
    'odd-bytes': {'odd_bytes': True},
    **{f'broken-{name}': _broken_options(name) for name in (*BREAKS, *COMBINED)},
}

# Interpreter configurations: the queue's explicit python, EEG_COMPUTE_PYTHON, or a direct scientificContext call
# with a given interpreter string. In `direct`, '{root}' is replaced by the configured root string.
CONFIGS: dict[str, dict] = {
    'default': {},
    'explicit': {'python': '/explicit/python'},
    'env': {'env': {'EEG_COMPUTE_PYTHON': '/env/python'}},
    'env-empty': {'env': {'EEG_COMPUTE_PYTHON': ''}},
    'explicit-empty': {'python': '', 'env': {'EEG_COMPUTE_PYTHON': '/env/python'}},
    'direct-exact': {'direct': '{root}/.runtime/simnibs-4.6.0/bin/python'},
    'direct-dot': {'direct': '{root}/./.runtime/simnibs-4.6.0/bin/python'},
    'direct-dotdot': {'direct': '{root}/.runtime/simnibs-4.6.0/bin/../bin/python'},
    'direct-link': {'direct': '{root}/py-link'},
    'direct-realpath': {'direct': '{real}/.runtime/simnibs-4.6.0/bin/python'},
    'direct-table': {'direct': '{root}/.runtime/compute-linux-64/bin/python'},
}

ROOT_CONFIGS: dict[str, tuple[str, ...]] = {
    'base': ('default', 'explicit', 'env', 'env-empty', 'explicit-empty'),
    'simnibs': ('default', 'explicit', 'env', 'env-empty', 'explicit-empty', 'direct-exact', 'direct-dot', 'direct-dotdot', 'direct-link'),
    'linux64': ('default', 'env', 'explicit'),
    'both': ('default', 'direct-table'),
    'symlinked': ('default', 'direct-realpath'),
    'dangling': ('default', 'env'),
}

_GRID = [[(i % 8) * 6.0, (i // 8) * 6.0, 0.0] for i in range(64)]
_DESIGN = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'test',
           'xyz_mm': _GRID, 'region_indices': [float(i >= 32) for i in range(64)]}
EVALUATE = {'action': 'evaluate', 'design': _DESIGN, 'radius_mm': 6.0, 'seed': 42.0}
PRIOR = {'region_gain': [1.037, 2.829, 0.09946, 1.344, 0.4122, 1.072, 0.09946], 'rho': 0.2, 'length_mm': 20.0}
SPATIAL = {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20.0}

def _nested(value: Any, depth: int) -> Any:
    for _ in range(depth):
        value = [value]
    return value


# Each option alone and the combinations that reach several rows, the reception v2 `forward` context ({}), and
# requests the normalizer would refuse, for the truthiness and name rules of scientificContext itself.
REQUESTS: dict[str, Any] = {
    'empty': {},
    'evaluate': EVALUATE,
    'perturb': {**EVALUATE, 'action': 'perturb'},
    'robustness': {**EVALUATE, 'robustness': 'standard/1'},
    'data_prior': {**EVALUATE, 'data_prior': PRIOR},
    'noise_model': {**EVALUATE, 'noise_model': SPATIAL},
    'scenario': {**EVALUATE, 'conductivity_scenario': 'skull_x2'},
    'scenario-x0.5': {**EVALUATE, 'conductivity_scenario': 'skull_x0.5'},
    'head': {**EVALUATE, 'head_id': 'ixi002'},
    'scenario+data_prior': {**EVALUATE, 'conductivity_scenario': 'skull_x2', 'data_prior': PRIOR},
    'scenario+head': {**EVALUATE, 'conductivity_scenario': 'skull_x2', 'head_id': 'ixi002'},
    'robustness+data_prior': {**EVALUATE, 'robustness': 'standard/1', 'data_prior': PRIOR},
    'forward_mode': {**EVALUATE, 'forward_mode': 'scalp_node_table'},
    'bad-scenario': {**EVALUATE, 'conductivity_scenario': 'Skull_x2'},
    'bad-scenario-newline': {**EVALUATE, 'conductivity_scenario': 'skull_x2\n'},
    'bad-head': {**EVALUATE, 'head_id': 'IXI002'},
    'bad-head-newline': {**EVALUATE, 'head_id': 'ixi002\n'},
    'bad-head-dot': {**EVALUATE, 'head_id': 'ixi.002'},
    'bad-scenario-dash': {**EVALUATE, 'conductivity_scenario': 'skull-x2'},
    'scenario-object': {**EVALUATE, 'conductivity_scenario': {}},
    'scenario-tostring': {**EVALUATE, 'conductivity_scenario': {'toString': 1.0}},
    'head-tostring': {**EVALUATE, 'head_id': {'toString': 'ixi002'}},
    'head-array': {**EVALUATE, 'head_id': ['ixi002']},
    'head-deep-array': {**EVALUATE, 'head_id': _nested('ixi002', 1000)},
    'head-empty-array-first': {**EVALUATE, 'head_id': [[], 'ixi002']},  # String() gives ',ixi002'
    'scenario-number': {**EVALUATE, 'conductivity_scenario': 2.0},
    'robustness-object': {**EVALUATE, 'robustness': {}},
    'data_prior-zero': {**EVALUATE, 'data_prior': 0.0},
    'data_prior-empty-list': {**EVALUATE, 'data_prior': []},
    'scenario-empty': {**EVALUATE, 'conductivity_scenario': ''},
    'null': None,
}


def canonical_requests() -> dict[str, Any]:
    """Every accepted design-evaluation variant of the phase 1 corpus, as Node's canonical request. Listed
    divergences (tests/schema_parity/divergences.json) have no Node key and are left out."""
    if CORPUS is None:
        return {}
    return {f'canonical-{variant["name"]}': jsjson.parse(variant['canonical'])['request']
            for variant in CORPUS['formats']['design-evaluation']['variants']
            if variant['accepted'] and not is_divergent('design-evaluation', variant)}


@dataclass(frozen=True)
class Case:
    id: str
    root: str
    config: str
    request: str


def synthetic_cases() -> list[Case]:
    cases = []
    for root in ROOTS:
        for config in ROOT_CONFIGS.get(root, ('default',)):
            for request in REQUESTS:
                cases.append(Case(f'{root}/{config}/{request}', root, config, request))
    for root in ('base', 'full'):
        for request in canonical_requests():
            cases.append(Case(f'{root}/default/{request}', root, 'default', request))
    return cases


def all_requests() -> dict[str, Any]:
    return {**REQUESTS, **canonical_requests()}


def spec_case(case: Case, root: str, real: str, requests: dict[str, Any]) -> dict:
    """The driver's case: {id, root, python?, env?, direct?, request}."""
    config = CONFIGS[case.config]
    entry: dict[str, Any] = {'id': case.id, 'root': root}
    if 'python' in config:
        entry['python'] = config['python']
    if 'env' in config:
        entry['env'] = config['env']
    if 'direct' in config:
        entry['direct'] = {'python': config['direct'].replace('{root}', root).replace('{real}', real)}
    entry['request'] = requests[case.request]
    return entry


# One thread-pool worker: libuv then runs the queued file requests strictly in order, so when two inputs fail
# Node reports the same one every time (InputIntegrity.digest_all reproduces that order). With the default pool
# of 4, an input can reach its open or read before another finishes an earlier step, and such pairs come out
# either way (about 1-3% of runs for an unreadable file against a directory); keys never depend on it.
NODE_ENV = {**os.environ, 'UV_THREADPOOL_SIZE': '1'}


def _error(error: BaseException) -> dict:
    """A Python failure in the compared form: by Node's code, by ``SyntaxError`` for text that is not JSON (V8's
    messages are not reproduced), or by Node's message (``IdentityError``, ``JSTypeError``)."""
    code = getattr(error, 'code', None)
    if isinstance(code, str):  # ERR_INVALID_ARG_TYPE, ERR_INVALID_ARG_VALUE
        return {'code': code}
    if isinstance(error, OSError) and error.errno in errno.errorcode:
        return {'code': errno.errorcode[error.errno]}
    if isinstance(error, jsjson.JSONSyntaxError):
        return {'name': 'SyntaxError'}
    if isinstance(error, (IdentityError, JSTypeError)):
        return {'message': str(error)}
    return {'unexpected': f'{type(error).__name__}: {error}'}


# --- Departures from the frozen Node host's identities (optimization batch 3) ----------------------------------------

# The Node host is frozen at tag node-host-freeze (tests/schema_parity/README.md). Batch 3 changes these identity rules
# in Python only (decisions 3 and 4); every key they reach changes value, no identity schema or version string does.
# Phase 4 adds where a worker is (slice 3) and how an identity names its code (slice 5), which gives the second and
# the third rule their present form.
NODE_DEPARTURES = {
    'runtime-on-macos': 'jobs.fingerprint.runtime_identity gives the interpreter fingerprint on macOS too; Node\'s '
                        'runtimeIdentity gives none there, so its design, editor, reception v2 and radius identities '
                        'have no runtime member on a Mac',
    'radius-code-closure': 'the radius code identity covers what the radius worker imports and nothing else of '
                           'src/compact_eeg (batch 3: a hand-kept list of the worker\'s modules, the data-prior '
                           'modules only with a data prior; since code-as-closure the worker\'s import closure, '
                           'which holds them for every request); Node\'s codeIdentity hashes every top-level '
                           'src/compact_eeg/*.py and, with a data prior, its data-prior files',
    'design-worker-code': 'the design identity also covers src/compact_eeg/__init__.py, protocol.py, artifacts.py, '
                          'forward_pilot.py, evaluation/__init__.py and evaluation/lmmse.py, which the design worker '
                          'imports and Node\'s list (webapp/server/project-paths.mjs) leaves out (batch 3: appended '
                          'to the design workflow list; since code-as-closure modules of the design worker\'s '
                          'closure, with everything else it imports)',
    'editor-parent-digest': 'the electrode editor\'s parent_digest is the digest of the parent\'s layout-defining '
                            'members (jobs.editor_records.parent_layout_digest); Node\'s is '
                            'sha256(JSON.stringify(parent)) of the whole library record',
    'workers-as-modules': 'a worker is a module of eeglayoutlab.workers, started as python -u -m with R/src on the '
                          'import path (phase 4, slice 3) and hashed as the module eeglayoutlab.workers.<name> of its '
                          'own closure; Node starts and hashes R/scripts/<name>.py, and hashes three more scripts '
                          'that only passed an import on (source_reception.py, source_reception_v2.py, '
                          'reception_forward_provider.py)',
    'code-as-closure': 'an identity names its code in one member, code: {module name: sha256} over the import closure '
                       'of the worker that computes (jobs.identity.code_digests, from the manifest '
                       'eeglayoutlab/workers/closures.json; phase 4, slice 5), whatever the request uses of it, and '
                       'its other rows are data: the design digests, reception v1\'s digests, a region definition\'s '
                       'atlas files (region_files) and the radius inputs (the search configuration and the two '
                       'pointers). Node\'s identities hold root-relative code files among those rows, from hand-kept '
                       'lists, some only for a request with a robustness protocol, a data prior or a region '
                       'definition, a script no worker imports (inspect_ernie_cortical_forward.py) and, for an edit, '
                       'two more members (editor_sha256, editor_implementation_sha256)',
    'data-as-packages': 'an identity names its data in one member, data: {package name: content_sha256} over the '
                        'data packages its rows are files of (jobs.identity.DataRules, jobs.data_packages; phase 4, '
                        'slice 9), and its rows keep what is not package data; a pointer that names a file its '
                        'package does not hold is refused. Node\'s identities hash each data file as a row under '
                        'its path, the raw strings of the pointers among them',
    'runtime-by-distribution': 'an identity names its runtime in one member, runtime: {platform, distributions} of '
                               'the interpreter that computes: the conda name of the platform and the numerical '
                               'distributions by version and build (jobs.fingerprint.runtime_identity, read by '
                               'adapters/runtime_identity.py; phase 4, slice 10), and no absolute path: no member '
                               'python, no row of the interpreter\'s prefix, and for reception v2 the digest of '
                               'that member where the inspector\'s reading was. Node\'s identities hold the '
                               'interpreter string, the rows of a managed interpreter and a fingerprint {machine, '
                               'numpy, python, scipy, system} (none on macOS)',
    'records-in-the-data-directory': 'records are in <data dir>/results/<kind>/<key>/ (jobs.records.RecordLayout; '
                                     'phase 4, slice 11), with the execution locks, and one record names another by '
                                     '{kind, key, sha256}: provenance.design_result, and provenance.record of a '
                                     'library row of a radius search. Node keeps them in R/results/v2/<kind>_jobs and '
                                     'names them by root-relative path (design_result.path, provenance.file)',
    'identities-at-1.0': 'every identity names its kind and version in the member schema, with versions of 1.0 '
                         '(design-evaluation-cache/2, electrode-editor-cache/2, local-radius-queue/2, '
                         'source-reception-v1-cache/2, source-reception-v2-cache/2; phase 4, slice 14), and has no '
                         'member that the rules above emptied: no digests (design, editor, reception v1, a head '
                         'search\'s head), no numerical_runtime_sha256 and no inspector\'s closure in reception v2\'s '
                         'code. Node\'s identities keep NODE_IDENTITY_VERSIONS, version for the radius search and '
                         'reception, digests, and the runtime inspector\'s digest',
}
# The versions of Node's identities, which ``frozen_node_rules`` puts back (the service's are those of 1.0).
NODE_IDENTITY_VERSIONS = {'design': 'design-evaluation-cache/1', 'editor': 'electrode-editor-cache/1',
                          'radius': 'local-radius-queue/1', 'reception_v1': 'source-reception-cache/1',
                          'reception_v2': 'source-reception-cache/2'}
# The versions of the formats that hold an identity, its digest, a key or a record id, as the Node host and 0.x wrote
# and read them, which ``frozen_node_rules`` puts back: ``(module, name, value)``. 1.0 writes each format's next
# version and reads both (phase 4, slice 14), which is no identity rule and so no departure: the comparisons with the
# host write and read 0.x's version only, as the host did. A worker's own version (the results of the design, editor
# and reception workers) is not here: the comparisons run scripted workers, whose results name 0.x's versions.
NODE_FORMAT_VERSIONS = (
    ('eeglayoutlab.jobs.design_result', 'RESULT_SCHEMAS', ('design-evaluation/1',)),
    ('eeglayoutlab.jobs.editor_records', 'EDITOR_RESULT_SCHEMA', 'electrode-editor/1'),
    ('eeglayoutlab.jobs.editor_records', 'EDITOR_RESULT_SCHEMAS', ('electrode-editor/1',)),
    ('eeglayoutlab.jobs.reception', 'V1_RESULT_SCHEMA', 'source-reception/1'),
    ('eeglayoutlab.jobs.reception', 'V2_RESULT_SCHEMA', 'source-reception/2'),
    ('eeglayoutlab.jobs.reception', 'V1_RESULT_SCHEMAS', ('source-reception/1',)),
    ('eeglayoutlab.jobs.reception', 'V2_RESULT_SCHEMAS', ('source-reception/2',)),
    ('eeglayoutlab.jobs.bundle', 'BUNDLE_SCHEMA', 'eeg-reproducibility-bundle/1'),
    ('eeglayoutlab.jobs.annotations', 'SCHEMA', 'eeg-electrode-annotation/1'),
    ('eeglayoutlab.jobs.annotations', 'SCHEMAS', ('eeg-electrode-annotation/1',)),
    ('eeglayoutlab.jobs.queue', 'QUEUE_SCHEMA', 'eeglayoutlab-queue/1'),
    ('eeglayoutlab.jobs.queue', 'QUEUE_SCHEMAS', ('eeglayoutlab-queue/1',)),
    ('eeglayoutlab.jobs.record_labels', 'SCHEMA', 'eeglayoutlab-record-label/1'),
    ('eeglayoutlab.jobs.record_labels', 'SCHEMAS', ('eeglayoutlab-record-label/1',)),
    ('eeglayoutlab.schemas.projects', 'PROJECT_SCHEMA', 'research-project/1'),
    ('eeglayoutlab.schemas.projects', 'SNAPSHOT_SCHEMA', 'research-project-snapshot/1'),
    ('eeglayoutlab.schemas.projects', 'PROJECT_SCHEMAS', ('research-project/1',)),
    ('eeglayoutlab.schemas.projects', 'SNAPSHOT_SCHEMAS', ('research-project-snapshot/1',)),
    ('eeglayoutlab.server.delivery', 'DELIVERY_SCHEMA', 'eeg-research-delivery/1'),
    ('eeglayoutlab.server.delivery', 'DELIVERY_SCHEMAS', ('eeg-research-delivery/1',)),
    ('eeglayoutlab.server.workspace_studies', 'STUDY_SCHEMA', 'eeg-robustness-study/1'),
    ('eeglayoutlab.server.workspace_studies', 'STUDY_SCHEMAS', ('eeg-robustness-study/1',)),
    ('eeglayoutlab.server.workspace_studies', 'EXPORT_SCHEMA', 'eeg-robustness-study-export/1'),
    ('eeglayoutlab.server.radius_sweeps', 'SCHEMA', 'eeglayoutlab-radius-sweep/1'),
    ('eeglayoutlab.server.radius_sweeps', 'SCHEMAS', ('eeglayoutlab-radius-sweep/1',)),
    ('eeglayoutlab.cli.science', 'RUN_SCHEMA', 'eeglayoutlab-cli-run/1'),
    ('eeglayoutlab.cli.science', 'RUN_SCHEMAS', ('eeglayoutlab-cli-run/1',)),
    ('eeglayoutlab.cli.run', 'STUDY_SCHEMA', 'eeglayoutlab-cli-study/1'),
    ('eeglayoutlab.core.pareto', 'RUN_SCHEMAS', ('eeglayoutlab-cli-run/1',)),
)
# Where the Node host has each worker, and its lists that name them (``NODE_WORKERS`` values are root-relative).
NODE_WORKERS = {name: f'scripts/{name}.py' for name in (
    'design_evaluation', 'electrode_editor', 'run_local_radius_compute', 'run_source_reception',
    'run_source_reception_v2', 'inspect_reception_runtime', 'inspect_reception_runtime_snapshot',
    'export_history_coordinates',
    # Python's alone, and a script too when the snapshots of a personal head's identity were taken.
    'personal_head_evaluation')}
# webapp/runtime/scientific-context.mjs: the design worker's other code.
NODE_DESIGN_CODE_FILES = (
    'src/compact_eeg/surface_admissibility.py',
    'scripts/design_evaluation.py',
    'scripts/inspect_ernie_cortical_forward.py',
    'src/compact_eeg/cortical_fem.py',
    'src/compact_eeg/layout_search_metrics.py',
    'src/compact_eeg/noise_models.py',
    'src/compact_eeg/metrics.py',
    'src/compact_eeg/prototype_localization.py',
    'src/compact_eeg/inverse_pilot.py',
)
# source-reception-server.mjs:66 and reception-v2-support.mjs:155.
NODE_V1_CODE = ('scripts/source_reception.py', 'scripts/run_source_reception.py')
NODE_V2_CODE = ('scripts/source_reception.py', 'scripts/run_source_reception.py', 'scripts/source_reception_v2.py',
                'scripts/run_source_reception_v2.py', 'scripts/reception_forward_provider.py',
                'scripts/inspect_reception_runtime.py')
# experiment-bundle.mjs: the entry point a bundle names for each dataset.
NODE_ENTRYPOINTS = {'cache': 'scripts/run_local_radius_compute.py', 'strict_area': 'scripts/run_area_budget_study.py',
                    'design_evaluation': 'scripts/design_evaluation.py'}
_W = 'src/compact_eeg/workflows/'
# The workflow files of ``designContextRoot``'s base tree, under the names of Node's lists, under either rule set.
BASE_WORKFLOW_FILES = tuple(_W + f'{name}.py' for name in (
    '__init__', 'paths', 'design_evaluation', 'head_model', 'reception_forward_provider', 'shared_native_forward',
    'scalp_node_table', 'head_package', 'design_robustness', 'data_prior', 'eeg_recording'))
# webapp/server/project-paths.mjs: Node's design workflow list.
NODE_DESIGN_WORKFLOW = (
    _W + '__init__.py', _W + 'paths.py', _W + 'design_evaluation.py', _W + 'head_model.py',
    _W + 'reception_forward_provider.py', _W + 'shared_native_forward.py', _W + 'scalp_node_table.py',
    _W + 'head_package.py',
)
# project-paths.mjs: the reception and editor workflow lists; scientific-options.mjs: the data-prior files; the
# atlas files of a region definition; the files of the radius code identity before the listing of top-level modules.
NODE_RECEPTION_WORKFLOW = (_W + '__init__.py', _W + 'source_reception.py')
NODE_RECEPTION_V2_WORKFLOW = (_W + '__init__.py', _W + 'paths.py', _W + 'source_reception.py',
                              _W + 'source_reception_v2.py', _W + 'reception_forward_provider.py',
                              _W + 'shared_native_forward.py')
NODE_EDITOR_WORKFLOW = (_W + 'electrode_editor.py',)
NODE_DATA_PRIOR_FILES = (_W + 'data_prior.py', _W + 'eeg_recording.py', 'webapp/public/models/ernie/source-roi.json')
NODE_ATLAS_CODE = (_W + 'source_roi.py', 'webapp/public/models/ernie/source-roi.json',
                   'webapp/public/models/ernie/source-roi-definition.json')
NODE_RADIUS_CODE_FILES = ('scripts/run_local_radius_compute.py', 'configs/single_head_optimization.json',
                          'results/v2/current_multiregion_bank.json', 'results/v2/current_surface_admissibility.json')
NODE_ROBUSTNESS = (_W + 'design_robustness.py',)
# What the service hashed beyond Node's lists when the recordings were made (optimization batch 3): the files a
# recorded root holds when it was built with ``worker_code``. Frozen with the recordings; no rule reads them.
RECORDED_DESIGN_WORKFLOW = (*NODE_DESIGN_WORKFLOW, 'src/compact_eeg/__init__.py', 'src/compact_eeg/protocol.py',
                            'src/compact_eeg/artifacts.py', 'src/compact_eeg/forward_pilot.py',
                            'src/compact_eeg/evaluation/__init__.py', 'src/compact_eeg/evaluation/lmmse.py')
RECORDED_RADIUS_WORKER_CODE = tuple('src/compact_eeg/' + name for name in (
    '__init__.py', 'area_budget_study.py', 'artifacts.py', 'fixed64_geometry.py', 'geometry/__init__.py',
    'geometry/radius_domain.py', 'inverse_pilot.py', 'layout_search_metrics.py', 'local_radius_compute.py',
    'metrics.py', 'multiregion_geometry.py', 'multiregion_search.py', 'noise_models.py', 'packing_pilot.py',
    'protocol.py', 'prototype_localization.py', 'scoring.py', 'search/__init__.py', 'search/local_radius.py',
    'surface.py', 'surface_admissibility.py', 'workflows/__init__.py', 'workflows/radius_search.py',
))


RECORDED_RADIUS_PRIOR_CODE = (_W + '__init__.py', *NODE_DATA_PRIOR_FILES)


# Where the modules of ``compact_eeg`` are since phase 4 (``tests/moved_modules.py``): the Node host's lists name the
# files they were, and stay as the host had them; a test that reads one root under both rule sets writes each moved
# file under both names (``node_copies``).
MOVED_TO_CORE = MOVED  # the name the tests of slice 6 use


def node_copies(root: str) -> dict[str, str]:
    """Writes, for every moved module whose file ``root`` holds (a package with a counterpart among them, by its
    ``__init__.py``), the same bytes at the path the Node host read it at, so that both rule sets find it there;
    returns ``{the host's path: the module's file now}``. The only file already there may be the base tree's
    placeholder of a workflow module (``BASE_WORKFLOW_FILES``), which no rule of the service reads since phase 4,
    slice 7 moved the module."""
    def file(module: str, package: bool) -> str:
        return f'src/{module.replace(".", "/")}' + ('/__init__.py' if package else '.py')

    moved = {**{file(old, False): file(new, False) for old, new in MOVED.items()},
             **{file(old, True): file(new, True) for old, new in MOVED_PACKAGES.items() if new}}
    copies = {}
    for then, now in moved.items():
        if (Path(root) / now).is_file():
            assert not (Path(root) / then).exists() or then in BASE_WORKFLOW_FILES, then
            (Path(root) / then).parent.mkdir(parents=True, exist_ok=True)
            (Path(root) / then).write_bytes((Path(root) / now).read_bytes())
            copies[then] = now
    return copies


class NodeCodeRules(identity_module.CodeRules):
    """Where the Node host's identities hold code: files among their rows, from its lists, and no ``code`` member
    (``jobs.identity.CodeRules`` is the service's own rule)."""

    design_workflow = NODE_DESIGN_WORKFLOW
    design_code = NODE_DESIGN_CODE_FILES
    # The data files the host held among those rows; the service's code identity names them (slice 13, step 3).
    design_config = ('configs/ernie_fem_point_pilot.json',)
    scenario = ('configs/conductivity_scenarios.json',)
    # The personal-head worker was Python's alone, and a script when the snapshots of its identity were taken.
    personal_head = (_W + 'personal_head.py', 'scripts/personal_head_evaluation.py')
    robustness = NODE_ROBUSTNESS
    data_prior = NODE_DATA_PRIOR_FILES
    reception_workflow = NODE_RECEPTION_WORKFLOW
    reception_code = NODE_V1_CODE
    reception_v2 = (*NODE_RECEPTION_V2_WORKFLOW, *NODE_V2_CODE)
    atlas = NODE_ATLAS_CODE

    def closure(self, root: str, inputs: Any, *workers: str) -> None:
        return None

    def editor(self, identity: dict, root: str, inputs: Any, script: str) -> None:
        """B17: the editor's script and its workflow file, appended."""
        identity['editor_sha256'] = inputs.digest(script)
        identity['editor_implementation_sha256'] = inputs.digest_all(NODE_EDITOR_WORKFLOW)


class NodeDataRules(identity_module.DataRules):
    """How the Node host's identities hold data: every row a file of the root, hashed among the rows, which are the
    member ``digests``, and no ``data`` member (``jobs.identity.DataRules`` is the service's own rule)."""

    digests_member = True

    def digests(self, root: str, inputs: Any, rows: Any) -> tuple:
        digests = inputs.digest_all([identity_module._path(key) for key in rows.keys()])
        return digests, None, digests

    def radius(self, root: str) -> None:
        return None

    def file_digest(self, inputs: Any, path: Any) -> Any:
        return inputs.digest(path)


def node_rules_in_force() -> bool:
    """Whether ``frozen_node_rules`` is in force now (a root is then built as the recorded comparisons have it)."""
    return isinstance(identity_module.CODE_RULES, NodeCodeRules)


class LazyText(os.PathLike):
    """A text whose value is read when it is used, not when it is written down: ``str``, ``os.fspath``, formatting
    and every method of ``str`` (``replace``, ``format``, ``startswith`` ...) see the value of that moment. Adding
    text to it gives another one, so a path under a record tree written at the top of a module (a step of a
    comparison) is the tree of the layout that is in force when the step runs."""

    def __init__(self, *parts: Any):
        self.parts = parts

    def __fspath__(self) -> str:
        return ''.join(str(part) for part in self.parts)

    __str__ = __fspath__

    def __repr__(self) -> str:
        return repr(self.__fspath__())

    def __format__(self, spec: str) -> str:
        return format(self.__fspath__(), spec)

    def __truediv__(self, other: Any) -> Path:
        return Path(self.__fspath__()) / other

    def __add__(self, other: Any) -> 'LazyText':
        return LazyText(*self.parts, other)

    def __radd__(self, other: Any) -> 'LazyText':
        return LazyText(other, *self.parts)

    def __eq__(self, other: Any) -> bool:
        return self.__fspath__() == (other.__fspath__() if isinstance(other, LazyText) else other)

    def __hash__(self) -> int:
        return hash(self.__fspath__())

    def __contains__(self, item: str) -> bool:
        return item in self.__fspath__()

    def __getattr__(self, name: str) -> Any:
        if name.startswith('__'):
            raise AttributeError(name)
        return getattr(self.__fspath__(), name)


class RecordsPath(LazyText):
    """The tree of one kind of record as a test names it, by the layout in force when it is used: the records'
    directory of the layout and the kind's directory. Under the tests' layout that is ``data-dir/results/<kind>``
    below the root (``tests/conftest.py``), under the Node host's the tree ``results/v2/<kind>_jobs``."""

    def __init__(self, kind: str):
        self.kind = kind
        self.parts = (self,)

    def __fspath__(self) -> str:
        from eeglayoutlab.jobs import records

        layout = records.LAYOUT
        return layout.directories[self.kind] if layout.in_root else f"{layout.base('')}/{layout.directories[self.kind]}"

    __str__ = __fspath__

    def __add__(self, other: Any) -> LazyText:
        return LazyText(self, other)

    def __radd__(self, other: Any) -> LazyText:
        return LazyText(other, self)


RADIUS_JOBS, DESIGN_JOBS, EDITOR_JOBS = RecordsPath('radius'), RecordsPath('design'), RecordsPath('editor')
SOURCE_JOBS, SOURCE_V2_JOBS = RecordsPath('source'), RecordsPath('sourceV2')


class NodeRecordLayout:
    """Where the Node host kept records and how one named another: the five trees ``results/v2/<kind>_jobs`` under
    the scientific root, the execution locks in ``results/v2``, and references by root-relative path
    (``jobs.records.RecordLayout`` is the service's own layout: the data directory, ``{kind, key, sha256}``)."""

    in_root = True

    def __init__(self) -> None:
        from eeglayoutlab.jobs import records

        self.directories = records.LEGACY_RECORD_DIRECTORIES

    def base(self, root: str) -> str:
        return root

    def lock_directory(self, root: str) -> str:
        from eeglayoutlab.jobs import nodepath

        return nodepath.join(root, 'results/v2')

    def design_reference(self, key: str, sha256: str) -> dict:
        return {'path': f'results/v2/design_evaluation_jobs/{key}/cache.json', 'sha256': sha256}

    def radius_reference(self, key: str) -> dict:
        return {'file': f'results/v2/local_app_jobs/{key}/cache.json'}


class NodeResourceLayout:
    """Where the Node host read the configurations and the model inputs: at the checkout's path under the root
    (``adapters.resources.PackageLayout`` is the service's own rule: the package's resources)."""

    def base(self, root: Any = None) -> str:
        from eeglayoutlab.jobs.runtime import repository_root

        return repository_root(root if root else None)

    def path(self, name: str, root: Any = None) -> str:
        import os

        return os.path.join(self.base(root), name)


class NodeRuntimeRules(identity_module.RuntimeRules):
    """How the Node host's identities hold the runtime: the interpreter string as ``python``, the rows of a managed
    or installed interpreter among ``digests``, the fingerprint as ``runtime`` (none on macOS), and for version 2
    the inspector's digest (``jobs.identity.RuntimeRules`` is the service's own rule)."""

    python_member = True
    inspector = True

    def rows(self, root: str, python: str, prefix: Any = None, package_file: Any = None) -> list:
        return identity_module.interpreter_rows(root, python, prefix, package_file)

    def runtime(self, python: str, root: str, fem: bool) -> Any:
        return node_runtime_identity(python)


def node_runtime_identity(python: str, *rest: Any, **options: Any) -> Any:
    """Node's ``runtimeIdentity``: no runtime member on macOS, the interpreter fingerprint elsewhere."""
    from eeglayoutlab.jobs import fingerprint

    return None if sys.platform == 'darwin' else fingerprint.python_fingerprint(python)


def node_code_identity(root: str) -> dict[str, str]:
    """Node's ``codeIdentity``: ``NODE_RADIUS_CODE_FILES``, then every top-level ``src/compact_eeg`` name ending in
    ``.py`` (``readdirSync``; a missing directory raises ``ENOENT``, a directory so named fails to read with
    ``EISDIR``), sorted by UTF-16 code units, each the SHA-256 of its raw bytes, links followed."""
    from eeglayoutlab.jobs import nodepath
    from eeglayoutlab.jobs.records import read_file, scandir

    names = [name for name, _ in scandir(nodepath.join(root, 'src/compact_eeg')) if name.endswith('.py')]
    paths = [*NODE_RADIUS_CODE_FILES, *(f'src/compact_eeg/{name}' for name in nodepath.js_sort(names))]
    return {path: hashlib.sha256(read_file(nodepath.join(root, path))).hexdigest() for path in paths}


def node_radius_identity(root: str, request: Any, code: dict, runtime: Any, fixed: Any = None) -> dict:
    """Node's ``identityFor(request, code).identity``: ``{version, code: {...code, ...prior}, threads, runtime?}``,
    the data-prior files (raw bytes) added only for a request with a ``data_prior``."""
    from eeglayoutlab.compat.jsvalues import js_truthy
    from eeglayoutlab.jobs import nodepath, radius
    from eeglayoutlab.jobs.identity import _member
    from eeglayoutlab.jobs.records import read_file

    prior = ({path: hashlib.sha256(read_file(nodepath.join(root, path))).hexdigest() for path in NODE_DATA_PRIOR_FILES}
             if js_truthy(_member(request, 'data_prior')) else {})
    identity: dict[str, Any] = {'version': NODE_IDENTITY_VERSIONS['radius'], 'code': {**code, **prior},
                                'threads': radius.RADIUS_THREADS}
    if js_truthy(runtime):
        identity['runtime'] = runtime
    return identity


def node_v1_identity(record: Any, code: Any, data: Any, digests: Any, *interpreter: Any) -> dict:
    """Node's v1 reception identity (``source-reception-server.mjs``): ``{version, record_id, layout, digests,
    threads: 2}``, with the members ``code`` and ``data`` only where a rule in force names them (Node's: none). The
    host named no runtime, so the interpreter and root the service's rule reads it from are not read."""
    from eeglayoutlab.jobs.design import _defined
    from eeglayoutlab.jobs.identity import _member

    return _defined(('version', NODE_IDENTITY_VERSIONS['reception_v1']), ('record_id', _member(record, 'id')),
                    ('layout', _member(record, 'layout')), *([('code', code)] if code is not None else []),
                    *([('data', data)] if data is not None else []), ('digests', digests), ('threads', 2))


def node_v2_identity(forward: Any, code: Any, rows: Any, record: Any, scope: str, runtime: Any) -> dict:
    """Node's v2 reception identity (``reception-v2-support.mjs``): ``{version, forward, code, layout,
    record_provenance, layout_scope, numerical_runtime_sha256, threads: 1}``, its ``code`` the digests of the files
    of its lists (``rows``), or the closure where a rule in force names one, beside the rows as ``region_files``, and
    ``numerical_runtime_sha256`` the runtime inspector's digest (``runtime``)."""
    from eeglayoutlab.jobs.design import _defined, _get
    from eeglayoutlab.jobs.identity import _member

    return _defined(
        ('version', NODE_IDENTITY_VERSIONS['reception_v2']), ('forward', forward),
        *([('code', rows)] if code is None else [('code', code), *([('region_files', rows)] if rows else [])]),
        ('layout', _member(record, 'layout')), ('record_provenance', _member(record, 'provenance')),
        ('layout_scope', scope), ('numerical_runtime_sha256', _get(runtime, 'sha256')), ('threads', 1))


@contextlib.contextmanager
def frozen_node_rules():
    """The frozen Node host's identity rules (``NODE_DEPARTURES``) in this process, for comparisons with Node: every
    module that binds a departing name gets Node's (``runtime_identity`` in ``jobs.identity``, ``jobs.radius`` and
    ``cli.run``; ``code_identity`` and ``radius_identity`` in ``jobs.radius`` and ``cli.run``;
    ``jobs.identity.CODE_RULES``, which becomes ``NodeCodeRules``: the host's files among the rows and no ``code``
    member; ``jobs.records.LAYOUT`` and ``adapters.resources.LAYOUT``, the host's places of records and of the
    configurations and model inputs; ``jobs.editor.parent_layout_digest``; the workers' files, which ``jobs.launch`` then starts as the
    scripts they name, and a bundle's entry points; the versions of the identities, ``NODE_IDENTITY_VERSIONS``, and
    Node's shape of the reception identities, ``node_v1_identity`` and ``node_v2_identity``). These are read when an
    identity is formed or a worker is started, so a context, library record or key computed inside is Node's and a
    worker started inside is ``R/scripts/<name>.py``; values computed before are not changed. The formats are put
    back too (``versions_of_0x``): inside, the service writes and reads 0.x's version of each, as the host did."""
    from eeglayoutlab.adapters import resources
    from eeglayoutlab.cli import run as cli_run
    from eeglayoutlab.jobs import bundle, design, editor, identity, radius, reception, records, runtime_digest

    patches = ((identity, 'runtime_identity', node_runtime_identity),
               (radius, 'runtime_identity', node_runtime_identity),
               (cli_run, 'runtime_identity', node_runtime_identity),
               (radius, 'code_identity', node_code_identity),
               (cli_run, 'code_identity', node_code_identity),
               (radius, 'radius_identity', node_radius_identity),
               (cli_run, 'radius_identity', node_radius_identity),
               (identity, 'CODE_RULES', NodeCodeRules()),
               (identity, 'DATA_RULES', NodeDataRules()),
               (identity, 'RUNTIME_RULES', NodeRuntimeRules()),
               (records, 'LAYOUT', NodeRecordLayout()),
               (resources, 'LAYOUT', NodeResourceLayout()),
               (editor, 'parent_layout_digest', jsjson.sha256_hex),
               # The versions of Node's identities, and its shape of the reception identities.
               (identity, 'DESIGN_CACHE_SCHEMA', NODE_IDENTITY_VERSIONS['design']),
               (editor, 'EDITOR_CACHE_SCHEMA', NODE_IDENTITY_VERSIONS['editor']),
               (radius, 'RADIUS_IDENTITY_VERSION', NODE_IDENTITY_VERSIONS['radius']),
               (reception, 'V1_CACHE_SCHEMA', NODE_IDENTITY_VERSIONS['reception_v1']),
               (reception, 'V2_CACHE_SCHEMA', NODE_IDENTITY_VERSIONS['reception_v2']),
               (reception, 'v1_identity', node_v1_identity),
               (reception, 'v2_identity', node_v2_identity),
               # Workers as the Node host's scripts.
               (design, 'WORKER_SCRIPT', NODE_WORKERS['design_evaluation']),
               (design.DesignJobs, 'script_name', NODE_WORKERS['design_evaluation']),
               (editor, 'WORKER_SCRIPT', NODE_WORKERS['electrode_editor']),
               (editor.EditorJobs, 'script_name', NODE_WORKERS['electrode_editor']),
               (radius, 'WORKER_SCRIPT', NODE_WORKERS['run_local_radius_compute']),
               (reception, 'V1_SCRIPT', NODE_WORKERS['run_source_reception']),
               (reception, 'V2_SCRIPT', NODE_WORKERS['run_source_reception_v2']),
               (design, 'PERSONAL_WORKER_SCRIPT', NODE_WORKERS['personal_head_evaluation']),
               (runtime_digest, 'SNAPSHOT_SCRIPT', NODE_WORKERS['inspect_reception_runtime_snapshot']),
               (runtime_digest, 'LEGACY_SCRIPT', NODE_WORKERS['inspect_reception_runtime']),
               (bundle, 'HISTORY_SCRIPT', NODE_WORKERS['export_history_coordinates']),
               (bundle, 'ENTRYPOINTS', NODE_ENTRYPOINTS))
    with contextlib.ExitStack() as stack:
        for module, name, value in patches:
            assert hasattr(module, name), (module.__name__, name)
            stack.enter_context(_patched(module, name, value))
        stack.enter_context(versions_of_0x())
        yield


@contextlib.contextmanager
def versions_of_0x():
    """0.x's versions of the formats that 1.0 moved on (``NODE_FORMAT_VERSIONS``) in this process, and nothing else:
    inside, the service writes and reads what 0.x wrote and read (the files a test keeps as 0.x's, for one)."""
    with contextlib.ExitStack() as stack:
        for module_name, name, value in NODE_FORMAT_VERSIONS:
            module = importlib.import_module(module_name)
            assert hasattr(module, name), (module_name, name)
            stack.enter_context(_patched(module, name, value))
        yield


@contextlib.contextmanager
def _patched(module: Any, name: str, value: Any):
    saved = getattr(module, name)
    setattr(module, name, value)
    try:
        yield
    finally:
        setattr(module, name, saved)


def under_node_rules(function: Callable) -> Callable:
    """``function`` run under ``frozen_node_rules``: the Python side of a comparison with Node."""
    @functools.wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        with frozen_node_rules():
            return function(*args, **kwargs)
    return wrapped


class PythonCases:
    """``eeglayoutlab.jobs`` over driver cases. With ``reuse``, one InputIntegrity per root configuration."""

    def __init__(self, reuse: bool = False):
        self.reuse = reuse
        self._inputs: dict[str, InputIntegrity] = {}

    @under_node_rules
    def run(self, case: dict) -> dict:
        outcome: dict[str, Any] = {'id': case['id'], 'ok': False}
        try:
            config = runtime_config(case['root'], case.get('python'), env=case.get('env', {}))
            if self.reuse and config.repository_root in self._inputs:
                inputs = self._inputs[config.repository_root]
            else:
                InputIntegrity(config.repository_root)  # the queue's own, as LocalComputeQueue builds one
                inputs = self._inputs[config.repository_root] = InputIntegrity(config.repository_root)
            outcome['config'] = {'repositoryRoot': config.repository_root, 'python': config.python,
                                 'nativePython': config.native_python}
            python = case['direct']['python'] if 'direct' in case else config.native_python
            context = design_context(config.repository_root, python, inputs, case['request'])
        except Exception as error:  # noqa: BLE001 - every failure is compared with Node's
            outcome.update(_error(error))
            return outcome
        return {'id': case['id'], 'ok': True, 'config': outcome['config'], 'identity': jsjson.stringify(context.identity),
                'admission': jsjson.stringify(context.admission), 'key': context.key}


def build_roots(base: Path) -> dict[str, tuple[str, str]]:
    """Every root in ROOTS under ``base``: name -> (configured root string, real path of the tree)."""
    roots = {}
    for name, options in ROOTS.items():
        root = design_root(base / name, **options)
        roots[name] = (root, os.path.realpath(root))
    return roots


# --- The radius identity (phase 2 slice 3) -----------------------------------------------------------------------

LIBRARY_DRIVER = ROOT / 'tests/service/parity/library.mjs'
# Top-level names of src/compact_eeg beside design_root's: codeIdentity keeps those ending in '.py' (a dot file
# too) and sorts them by UTF-16 code units, where U+1F600 (D83D DE00) comes before U+FF5A.
RADIUS_CODE_NAMES = ('b.py', 'Z.py', 'ä.py', 'ｚ.py', '\U0001F600.py', '.hidden.py', 'notes.txt', 'cache.pyc',
                     'module.py.bak')
# One radius-specific change each: a code file linked out of the root (Node follows it, plan B8), a directory, a
# dangling link or an unreadable file among the code files, no src/compact_eeg, no worker, no data-prior module.
RADIUS_BREAKS = ('linked', 'py_directory', 'dangling_code', 'unreadable_code', 'no_src', 'no_worker', 'no_prior')
RADIUS_ROOTS: dict[str, dict] = {
    'radius-base': {},
    'radius-simnibs': {'runtime': 'simnibs'},
    'radius-linux64': {'runtime': 'compute-linux-64'},
    'radius-dangling': {'runtime': 'dangling'},
    'radius-symlinked': {'runtime': 'simnibs', 'symlinked': True},
    **{f'radius-{name}': {'radius': name} for name in RADIUS_BREAKS},
}
# The radius identity takes the compute interpreter (`python || EEG_COMPUTE_PYTHON || managed || 'python3'`).
RADIUS_ROOT_CONFIGS: dict[str, tuple[str, ...]] = {
    'radius-base': ('default', 'explicit', 'env', 'env-empty', 'explicit-empty'),
    'radius-simnibs': ('default', 'explicit', 'env', 'env-empty', 'explicit-empty'),
    'radius-linux64': ('default', 'env', 'explicit'),
    'radius-dangling': ('default', 'env'),
}
# identityFor takes any value: the canonical requests (normalizeRequest), and values it never sees from the routes,
# for its own rules (the data-prior files only for a truthy data_prior, V8's key order, a member read of null).
RADIUS_KEY_REQUESTS: dict[str, Any] = {
    'whole': {'region_count': 1, 'radius_mm': 15, 'mode': 'whole_surface'},
    'preset': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR']},
    'spatial': {'region_count': 3, 'radius_mm': 20, 'mode': 'low_hair', 'noise_model': SPATIAL},
    'prior': {'region_count': 4, 'radius_mm': 25, 'mode': 'whole_surface', 'data_prior': PRIOR},
    'prior-iid': {'region_count': 6, 'radius_mm': 80, 'mode': 'preset', 'mask_codes': ['FL', 'FM', 'FR', 'OL', 'OR', 'AL'],
                  'data_prior': {**PRIOR, 'rho': 0, 'length_mm': None}},
    'empty': {},
    'prior-zero': {'data_prior': 0.0},
    'prior-empty-string': {'data_prior': ''},
    'prior-empty-object': {'data_prior': {}},
    'index-keys': {'2': 'b', 'mode': 'whole_surface', '1': 'a'},
    'array': [],
    'string': 'whole_surface',
    'null': None,
}


def radius_root(directory: Path, *, radius: Optional[str] = None, **options: Any) -> str:
    """``design_root(directory, **options)`` plus the files of the radius identity (``codeIdentity``): the worker,
    its configuration and more top-level code files (``RADIUS_CODE_NAMES``); ``radius`` breaks one thing
    (``RADIUS_BREAKS``). Returns the root string to configure."""
    assert radius in (None, *RADIUS_BREAKS)
    root = design_root(directory, **options)
    tree = Path(os.path.realpath(root))
    _write(tree, radius_module.WORKER_SCRIPT, 'radius worker')
    _write(tree, 'configs/single_head_optimization.json', '{"restarts":2}')
    for name in RADIUS_CODE_NAMES:
        _write(tree, f'src/compact_eeg/{name}', f'code {name}')
    code = tree / 'src/compact_eeg'
    if radius == 'linked':
        outside = directory / 'outside.py'
        outside.write_text('outside code', encoding='utf-8')
        (code / 'linked.py').symlink_to(outside)
    elif radius == 'py_directory':
        (code / 'package.py').mkdir()
    elif radius == 'dangling_code':
        (code / 'gone.py').symlink_to(directory / 'no-such-file.py')
    elif radius == 'unreadable_code':
        (code / 'b.py').chmod(0)  # read by a user who can read anything: the base identity instead
    elif radius == 'no_src':
        shutil.rmtree(code)
    elif radius == 'no_worker':
        (tree / radius_module.WORKER_SCRIPT).unlink()
    elif radius == 'no_prior':
        (tree / 'src/compact_eeg/workflows/eeg_recording.py').unlink()
    return root


def radius_cases(roots: dict[str, tuple[str, str]], corpus: dict[str, Any]) -> list[dict]:
    """The driver's identity cases ``{id, root, python?, env?, request}``: every request of ``RADIUS_KEY_REQUESTS``
    on every radius root and configuration, and the ``corpus`` requests on the base root."""
    cases = []
    for name in RADIUS_ROOTS:
        for config in RADIUS_ROOT_CONFIGS.get(name, ('default',)):
            for request_name, request in RADIUS_KEY_REQUESTS.items():
                cases.append({'id': f'{name}/{config}/{request_name}', 'root': roots[name][0],
                              **CONFIGS[config], 'request': request})
    for request_name, request in corpus.items():
        cases.append({'id': f'radius-base/default/{request_name}', 'root': roots['radius-base'][0], 'request': request})
    return cases


def radius_corpus() -> dict[str, Any]:
    """Every distinct canonical request of the radius-search corpus (``normalizeRequest``'s output)."""
    if CORPUS is None:
        return {}
    texts = {variant['canonical']: variant['name'] for variant in CORPUS['formats']['radius-search']['variants']
             if variant['accepted']}
    return {f'canonical-{name}': jsjson.parse(text) for text, name in texts.items()}


def run_library_node(spec: dict, scratch: Path) -> dict:
    """Runs ``parity/library.mjs`` once over ``spec`` (its header documents the members); the queue directory is
    only resolved, never created."""
    queue = scratch / 'node-queue'
    spec_path, out_path = scratch / 'library-spec.json', scratch / 'library-node.json'
    spec_path.write_text(jsjson.stringify({'queueDirectory': str(queue), **spec}), encoding='utf-8')
    subprocess.run(['node', str(LIBRARY_DRIVER), str(spec_path), str(out_path)], check=True, cwd=ROOT, env=NODE_ENV)
    assert not queue.exists()
    return json.loads(out_path.read_text(encoding='utf-8'))


@under_node_rules
def radius_outcome(case: dict) -> dict:
    """The driver's identity outcome computed with ``eeglayoutlab.jobs``: ``LocalComputeQueue``'s configuration (a
    fresh one per case) and ``identityFor(request)``."""
    from eeglayoutlab.jobs.radius import RadiusCache

    outcome: dict[str, Any] = {'id': case['id'], 'ok': False}
    try:
        config = runtime_config(case['root'], case.get('python'), env=case.get('env', {}))
        radius = RadiusCache(config.repository_root, config.python)
        outcome['config'] = {'repositoryRoot': config.repository_root, 'python': config.python}
        identity, key = radius.identity_for(case['request'])
    except Exception as error:  # noqa: BLE001 - every failure is compared with Node's
        outcome.update(_error(error))
        return outcome
    return {'id': case['id'], 'ok': True, 'config': outcome['config'], 'identity': jsjson.stringify(identity),
            'key': key}


# --- The design submission envelope and electrode names (phase 2 slice 5) ----------------------------------------

ANNOTATIONS_DRIVER = ROOT / 'tests/service/parity/annotations.mjs'
# designSubmission returns a request without an envelope as it is, so the driver writes back the corpus's arrays nested
# 5000 deep (tests/schema_parity/formats/design-evaluation.mjs). Node 24 on Linux ran out of its default 984 KB stack
# writing them, and the reference then reads as a stack overflow; 4 MB stays well inside the 8 MB main-thread stack
# of Linux and macOS.
ANNOTATIONS_STACK_KB = 4000


def run_annotations_node(spec: dict, scratch: Path) -> dict:
    """Runs ``parity/annotations.mjs`` once over ``spec`` (its header documents the members); the queue directory is
    only resolved, never created."""
    queue = scratch / 'node-queue'
    spec_path, out_path = scratch / 'annotations-spec.json', scratch / 'annotations-node.json'
    spec_path.write_text(jsjson.stringify({'queueDirectory': str(queue), **spec}), encoding='utf-8')
    subprocess.run(['node', f'--stack-size={ANNOTATIONS_STACK_KB}', str(ANNOTATIONS_DRIVER), str(spec_path), str(out_path)],
                   check=True, cwd=ROOT, env=NODE_ENV)
    assert not queue.exists()
    return json.loads(out_path.read_text(encoding='utf-8'))


def coordinate_sources() -> dict[str, Any]:
    """The valid coordinate sources of the phase 1 corpus (``SOURCES`` of tests/schema_parity/formats/
    coordinate-source.mjs), by name."""
    if CORPUS is None:
        return {}
    return {variant['name'][len('valid-'):]: jsjson.parse(variant['text'])
            for variant in CORPUS['formats']['coordinate-source']['variants']
            if variant['accepted'] and variant['name'].startswith('valid-')}


def browser_submission(design: dict, action: str = 'evaluate', radius_mm: Any = 6, seed: Any = 42, **options: Any) -> Any:
    """``designSubmission`` of webapp/lib/design-decision.ts (what the interface sends): the scientific design in the
    request; names (E1..E64 when only a source is given) and the source in a ``design-submission/1`` envelope."""
    scientific = {key: value for key, value in design.items() if key not in ('electrode_names', 'source_metadata')}
    request = {'action': action, 'design': scientific, 'radius_mm': radius_mm, 'seed': seed, **options}
    if not design.get('electrode_names') and not design.get('source_metadata'):
        return request
    return {'schema': 'design-submission/1', 'request': request,
            'electrode_names': design.get('electrode_names') or [f'E{i + 1}' for i in range(64)],
            **({'source_metadata': design['source_metadata']} if design.get('source_metadata') else {})}


def failure(error: BaseException) -> dict:
    """A Python failure in the driver's form, compared by message, status and ``annotationSafe``."""
    status = getattr(error, 'status', None)
    return {'ok': False, 'message': str(error), 'status': status if isinstance(status, int) else None,
            'safe': bool(getattr(error, 'annotation_safe', False))}


def node_failure(result: dict) -> dict:
    """A driver failure in the compared form (``name`` and ``code`` are Node's own)."""
    return {'ok': False, 'message': result['message'], 'status': result['status'], 'safe': result['safe']}


class EnvelopeCases:
    """The production design-evaluation adapter's ``prepare`` (community-adapters.mjs:18-21) over driver cases, as the
    service wires it: ``jobs.kinds.design_evaluation_adapter`` over a ``jobs.design.DesignJobs`` of the case's root
    and native interpreter (``design_submission``, the service's ``normalize`` and scientific ``context``).
    ``worker_input`` is that service's ``worker_input`` of a job holding the prepared request, as the driver records
    Node's ``workerInput({request})``."""

    def __init__(self) -> None:
        self._services: dict[tuple[str, str], Any] = {}

    @under_node_rules
    def run(self, case: dict) -> dict:
        import asyncio

        from eeglayoutlab.jobs.design import DesignJob, DesignJobs
        from eeglayoutlab.jobs.kinds import design_evaluation_adapter

        try:
            config = runtime_config(case['root'], case.get('python'), env={})
            service = self._services.setdefault((config.repository_root, config.native_python), DesignJobs(
                config.repository_root, config.native_python, inputs=InputIntegrity(config.repository_root)))
            prepared = asyncio.run(design_evaluation_adapter(service).prepare(case['raw']))
        except Exception as error:  # noqa: BLE001 - every failure is compared with Node's
            return failure(error)
        job = DesignJob('envelope', prepared['key'], 'running', 0, '', request=prepared['request'], ctx=prepared['ctx'])
        return {'ok': True, 'keys': list(prepared), 'request': jsjson.stringify(prepared['request']),
                'key': prepared['key'], 'identity': jsjson.stringify(prepared['ctx']['identity']),
                'electrode_names': jsjson.stringify(prepared['electrode_names']) if 'electrode_names' in prepared else None,
                'source_metadata': jsjson.stringify(prepared['source_metadata']) if 'source_metadata' in prepared else None,
                'worker_input': jsjson.stringify(service.worker_input(job))}


# --- The electrode editor's context (phase 2 slice 6) ------------------------------------------------------------

# The parents of an editor root (tests/service/editor_support.py ``editor_root``) by name: strict-area conditions of
# the current report (n of ``area_report``), the other library records, the radius caches, and an id of no record.
EDITOR_STRICT = {'strict': 0, 'strict-2': 1, 'strict-null-localization': 3, 'strict-no-layout': 29}
EDITOR_CACHES = ('cache', 'cache-prior', 'cache-spatial', 'cache-unpatched', 'cache-zero-patches', 'cache-no-layout',
                 'cache-geometry', 'cache-admission', 'cache-other-code')
EDITOR_PARENTS = (*EDITOR_STRICT, 'historical', 'offline', 'design', *EDITOR_CACHES, 'missing')
# What the editor starts from on the base root: completed layouts with region patches, searched under independent
# noise, whose region geometry and surface admission are the design context's (compatible or not).
EDITOR_ACCEPTED = ('strict', 'strict-2', 'strict-null-localization', 'cache', 'cache-prior', 'cache-other-code')
EDITOR_ROOTS: dict[str, dict] = {
    'editor-base': {},
    'editor-table': {'table': True},
    'editor-simnibs': {'runtime': 'simnibs'},
    'editor-symlinked': {'runtime': 'simnibs', 'symlinked': True},
    'editor-no-geometry': {'editor': 'no_geometry'},
    'editor-other-admission': {'editor': 'other_admission'},
    'editor-no-script': {'editor': 'no_script'},
    'editor-no-code': {'editor': 'no_code'},
    'editor-code-dir': {'editor': 'code_dir'},
    'editor-broken-bank': {'broken': 'bank_sha'},
    'editor-no-library': {'editor': 'no_library'},
}
EDITOR_ROOT_CONFIGS: dict[str, tuple[str, ...]] = {
    'editor-base': ('default', 'explicit', 'env', 'env-empty'),
    'editor-simnibs': ('default', 'explicit', 'env'),
}
# Every parent on the base root's configurations, these elsewhere.
EDITOR_SOME = ('strict', 'strict-2', 'cache', 'cache-other-code', 'cache-spatial', 'design', 'missing')
# Values the routes never pass (the context takes the request as it is): its members are read as in V8.
EDITOR_ODD_REQUESTS = ('null', 'empty', 'no-action', 'no-digest', 'index-keys')


def _editor_request(kind: str, parent_id: str, parent_digest: Optional[str]) -> dict:
    if kind == 'prepare':
        return {'action': 'prepare', 'parent_id': parent_id}
    return {'action': 'evaluate', 'parent_id': parent_id, 'parent_digest': parent_digest or 'd' * 64, 'seed': 2026,
            'slots': [{'bank_index': i, 'enabled': i != 7} for i in range(64)]}


def editor_context_cases(roots: dict[str, dict]) -> list[dict]:
    """The driver's ``contexts`` cases ``{id, root, python?, env?, request}`` over built editor roots (``roots``:
    ``editor_support.build_editor_roots``): a preparation and an evaluation of each parent, the evaluation with the
    digest of the parent as Python's library gives it on that configuration (a stale one where there is no record),
    an evaluation with a stale digest, and odd values on the base root. The digests are Node's
    (``frozen_node_rules``: Node's library record and formula)."""
    from .editor_support import parent_digests  # Pydantic: the library imports the radius-search schema

    cases = []
    for name in EDITOR_ROOTS:
        built = roots[name]
        for config in EDITOR_ROOT_CONFIGS.get(name, ('default',)):
            options = CONFIGS[config]
            with frozen_node_rules():
                digests = parent_digests(built['root'], built['ids'], options.get('python'), options.get('env'))
            for parent in (EDITOR_PARENTS if name == 'editor-base' else EDITOR_SOME):
                for kind in ('prepare', 'evaluate'):
                    cases.append({'id': f'{name}/{config}/{kind}-{parent}', 'root': built['root'], **options,
                                  'request': _editor_request(kind, built['ids'][parent], digests[parent])})
            cases.append({'id': f'{name}/{config}/stale-cache', 'root': built['root'], **options,
                          'request': _editor_request('evaluate', built['ids']['cache'], None)})
    base, cache = roots['editor-base']['root'], roots['editor-base']['ids']['cache']
    odd = {'null': None, 'empty': {}, 'no-action': {'parent_id': cache},
           'no-digest': {'action': 'evaluate', 'parent_id': cache},
           'index-keys': {'parent_id': cache, '2': 'b', 'action': 'prepare', '1': ['a', {'2': 'b', '1': 'a'}]}}
    assert tuple(odd) == EDITOR_ODD_REQUESTS
    cases += [{'id': f'editor-base/default/odd-{name}', 'root': base, 'request': request}
              for name, request in odd.items()]
    return cases


class EditorCases:
    """``EditorJobs.context`` (``eeglayoutlab.jobs.editor``) over driver cases: the root's ``LocalComputeQueue``
    configuration, a library of the root and the editor service of the native interpreter, fresh per case or, with
    ``reuse``, one per root and configuration (as the driver shares Node's). The service's permit never takes the
    installation lock: its lock file would be ``scratch``'s."""

    def __init__(self, scratch: Path, reuse: bool = False):
        self.scratch = scratch
        self.reuse = reuse
        self._services: dict[str, Any] = {}

    def _service(self, case: dict) -> tuple[Any, dict]:
        from eeglayoutlab.jobs.editor import EditorJobs
        from eeglayoutlab.jobs.library import Library
        from eeglayoutlab.jobs.slot import ExecutionSlot, InstallationLock

        id = jsjson.stringify([case['root'], case.get('python'), case.get('env')])
        config = runtime_config(case['root'], case.get('python'), env=case.get('env', {}))
        described = {'repositoryRoot': config.repository_root, 'python': config.python,
                     'nativePython': config.native_python}
        if self.reuse and id in self._services:
            return self._services[id], described
        slot = ExecutionSlot(InstallationLock(config.repository_root, str(self.scratch / 'execution.lock')))
        service = EditorJobs(config.repository_root, config.native_python, Library(config.repository_root, config),
                             execution_slot=slot)
        if self.reuse:
            self._services[id] = service
        return service, described

    @under_node_rules
    def run(self, case: dict) -> dict:
        import asyncio

        from eeglayoutlab.jobs.design import DesignJob
        from eeglayoutlab.jobs.editor import EditorContextError

        outcome: dict[str, Any] = {'id': case['id'], 'ok': False}
        try:
            service, outcome['config'] = self._service(case)
            context = asyncio.run(service.context(case['request']))
        except EditorContextError as error:  # Node's plain Error
            outcome['message'] = str(error)
            return outcome
        except Exception as error:  # noqa: BLE001 - every failure is compared with Node's
            outcome.update(_error(error))
            return outcome
        job = DesignJob('editor', context['key'], 'running', 0, '', request=case['request'], ctx=context)
        return {'id': case['id'], 'ok': True, 'config': outcome['config'], 'keys': list(context),
                'identity': jsjson.stringify(context['identity']), 'admission': jsjson.stringify(context['admission']),
                'parent': jsjson.stringify(context['parent']), 'parent_digest': context['parent_digest'],
                'key': context['key'], 'worker_input': jsjson.stringify(service.worker_input(job))}


# --- Signal reception's contexts (phase 2 slice 7) ---------------------------------------------------------------

# Reception roots (tests/service/reception_support.py ``reception_root``) by name: editor roots with the reception
# files, a design-root or library variant, or one of reception_root's own variants (``reception``).
RECEPTION_ROOTS: dict[str, dict] = {
    'reception-base': {},
    'reception-table': {'table': True},
    'reception-simnibs': {'runtime': 'simnibs'},
    'reception-no-library': {'editor': 'no_library'},
    'reception-broken-bank': {'broken': 'bank_sha'},
    'reception-broken-candidates': {'broken': 'candidate_sha'},
    'reception-no-v1-script': {'reception': 'no_v1_script'},
    'reception-no-v2-code': {'reception': 'no_v2_code'},
    'reception-no-atlas': {'reception': 'no_atlas'},
    'reception-no-workflow': {'reception': 'no_workflow'},
    'reception-legacy-inspector': {'reception': 'legacy_inspector'},
    'reception-bad-digest': {'reception': 'bad_digest'},
    'reception-inspector-fails': {'reception': 'inspector_fails'},
}
RECEPTION_ROOT_CONFIGS: dict[str, tuple[str, ...]] = {'reception-base': ('default', 'explicit')}
# Every parent on the base root, these elsewhere; each with a v1 request and v2's three modes, with and without the
# atlas definition (``single-atlas`` is the interface's single-source request; ``multi-legacy`` on a radius cache is
# v2's legacy refusal).
RECEPTION_SOME = ('strict', 'cache', 'cache-other-code', 'cache-spatial', 'historical', 'design', 'missing')
RECEPTION_REQUESTS = ('v1', 'single', 'single-atlas', 'multi', 'multi-legacy', 'cross', 'cross-legacy')
# Values the routes never pass (the context takes the request as it is): its members are read as in V8.
RECEPTION_ODD_REQUESTS = ('null', 'empty', 'unnormalized', 'mode-only')


def reception_request(kind: str, record_id: str) -> dict:
    """The canonical request of ``kind`` (``RECEPTION_REQUESTS``) for a parent."""
    from eeglayoutlab.schemas.source_reception import REGION_DEFINITION, normalize_reception_request

    from .reception_support import cross, multi, single, v1

    raw = {'v1': lambda: v1(record_id), 'single': lambda: single(record_id),
           'single-atlas': lambda: single(record_id, region_definition=REGION_DEFINITION),
           'multi': lambda: multi(record_id), 'multi-legacy': lambda: multi(record_id, definition=False),
           'cross': lambda: cross(record_id, ['occipital', 'frontal']),
           'cross-legacy': lambda: cross(record_id, ['central'], definition=False)}[kind]()
    return normalize_reception_request(raw)


def build_reception_roots(base: Path) -> dict[str, dict]:
    """Every root of ``RECEPTION_ROOTS`` under ``base``, by name (``reception_root``'s ``{root, tree, ids}``)."""
    from .reception_support import reception_root

    return {name: reception_root(base / name, **options) for name, options in RECEPTION_ROOTS.items()}


def reception_context_cases(roots: dict[str, dict]) -> list[dict]:
    """The driver's ``contexts`` cases ``{id, root, python?, request}`` over built reception roots."""
    cases = []
    for name in RECEPTION_ROOTS:
        built = roots[name]
        for config in RECEPTION_ROOT_CONFIGS.get(name, ('default',)):
            for parent in (EDITOR_PARENTS if name == 'reception-base' else RECEPTION_SOME):
                cases += [{'id': f'{name}/{config}/{request}-{parent}', 'root': built['root'], **CONFIGS[config],
                           'request': reception_request(request, built['ids'][parent])}
                          for request in RECEPTION_REQUESTS]
    base, cache = roots['reception-base']['root'], roots['reception-base']['ids']['cache']
    odd = {'null': None, 'empty': {}, 'unnormalized': {'record_id': cache, 'mode': 'single_source'},
           'mode-only': {'mode': 'single_source'}}
    assert tuple(odd) == RECEPTION_ODD_REQUESTS
    cases += [{'id': f'reception-base/default/odd-{name}', 'root': base, 'request': request}
              for name, request in odd.items()]
    return cases


