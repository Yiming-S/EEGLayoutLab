"""Synthetic library roots and the Node reference for test_library.py and test_radius.py (tests/service/README.md).

``library_root`` builds a root with everything the read-only library loads: the radius code files and forward
inputs, the early radius experiments (``single-head-app/1``), a current (external exposure, v4) and a historical
(v3) strict-area report behind their pointers, radius cache records (compatible, written under another code
identity, failing the input check, with a bad checksum, malformed, unreadable, without ``cache.json``), saved
coordinate evaluations (the default protocol, each ``evaluation_condition``, robustness, a perturbation trial, and
records that fail their checks) and electrode-name annotations. ``broken_root`` breaks the three offline datasets
in a chosen way.

``run_node`` runs ``LIBRARY_DRIVER`` (Node's own ``LocalComputeQueue`` and ``ElectrodeAnnotations``) once over a
list of roots, with one thread-pool worker and a queue directory that is never created; ``python_entry`` computes
the same entry with ``eeglayoutlab.jobs``. ``node_generation`` says where the Node that made the recordings
differs from the releases the service follows, and ``sorting_as_node`` runs Python's sorts with that Node's V8
limit. Nothing here needs Pydantic until a root is built.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Callable, Iterator, Optional

import node_recording
import worker_files

from eeglayoutlab.jobs import radius as radius_module
from eeglayoutlab.adapters.source_roi import ATLAS_PATH as ATLAS_FILE
from eeglayoutlab.jobs.identity import request_key
from eeglayoutlab.jobs.integrity import ADMISSION_POINTER, BANK_POINTER
from eeglayoutlab.schemas import jsjson

from .key_parity_support import (NODE_ENV, data_dir, list_base, PRIOR, RECORDED_RADIUS_PRIOR_CODE, RECORDED_RADIUS_WORKER_CODE, SPATIAL,
                                 node_rules_in_force)
from .key_parity_support import DESIGN_JOBS, RADIUS_JOBS  # the record trees, by the layout in force

ROOT = Path(__file__).resolve().parents[2]
WEBAPP = ROOT / 'webapp'

# --- Files -------------------------------------------------------------------------------------------------------


def sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode('utf-8') if isinstance(data, str) else data).hexdigest()


def write(root: Path, relative: str, body: Any) -> bytes:
    """Writes text, bytes or a JSON value (``JSON.stringify`` text); returns the bytes written."""
    if isinstance(body, bytes):
        data = body
    else:
        data = (body if isinstance(body, str) else jsjson.stringify(body)).encode('utf-8')
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    worker_files.packages(root, relative)  # a worker module is found by ``python -m``
    return data


GRID = [[(i % 8) * 6.0, (i // 8) * 6.0, 0.0] for i in range(64)]
# Sorted by UTF-16 code units, U+1F600 (a surrogate pair) comes before U+FF5A; by UTF-8 bytes it comes after.
CODE_NAMES = ('b.py', 'a.py', 'Z.py', 'ä.py', 'ｚ.py', '\U0001F600.py', 'notes.txt', 'cache.pyc')
PROVENANCE_VERSION = 'strict-radius-local/3'


def grid(shift: float = 0.0) -> list[list[float]]:
    return [[x + shift, y, z] for x, y, z in GRID]


def balanced(regions: int) -> list[int]:
    return [i % regions for i in range(64)]


def code_tree(root: Path, linked: Optional[Path] = None) -> None:
    """The code of a radius root, by the rules in force. Under the service's own: the workers' closures
    (``worker_files.code_tree``) and the atlas a data prior reads. Under the Node host's (the roots of the recorded
    comparisons): its script, the modules batch 3 listed and the data-prior files. Either way the search
    configuration and other top-level names of ``src/compact_eeg``, which Node's code identity hashes and the
    service's does not; ``linked`` adds a code file that is a link to a file outside the root, which Node follows."""
    node = node_rules_in_force()
    write(root, radius_module.WORKER_SCRIPT, 'worker')  # read now: a script under Node's rules
    write(root, 'configs/single_head_optimization.json', '{}')
    for path in RECORDED_RADIUS_WORKER_CODE if node else ():
        write(root, path, path.rsplit('/', 1)[1])
    for name in CODE_NAMES:
        write(root, f'src/compact_eeg/{name}', name)
    (root / 'src/compact_eeg/workflows.py.d').mkdir()
    for path in RECORDED_RADIUS_PRIOR_CODE if node else (ATLAS_FILE,):
        write(root, path, path)
    if not node:
        worker_files.code_tree(root)
    if linked is not None:
        (root / 'src/compact_eeg/linked.py').symlink_to(linked)


def forward_inputs(root: Path) -> dict:
    """The bank pointer, the surface-admission pointer and their files; returns a radius provenance that
    ``InputIntegrity.verify`` accepts. Under the service's own rules the files are those of the root's base package
    (``key_parity_support.data_dir`` and ``list_base``: in ``data/external``, and on the package's list). The root
    is its own code tree's resources (``worker_files.resources_link``), so a configuration or an offline dataset it
    does not hold is not there (phase 4, slice 13)."""
    worker_files.resources_link(root)
    D = data_dir()
    pointer = {'path': 'results/v2/bank/runs/r/batches/b/bank.npz', 'candidates': f'{D}/candidates.npz',
               'report': f'{D}/report.json', 'sha256': sha('bank')}
    write(root, pointer['path'], 'bank')
    write(root, pointer['candidates'], 'candidates')
    report = write(root, pointer['report'], {'candidate_sha256': sha('candidates')})
    pointer_bytes = write(root, BANK_POINTER, pointer)
    admission = {'path': f'{D}/admission.npz', 'sha256': sha('mask'), 'geometry_sha256': sha('candidates'),
                 'schema_version': 'native-external-exposure/1'}
    write(root, ADMISSION_POINTER, admission)
    write(root, admission['path'], 'mask')
    list_base(root, [BANK_POINTER, pointer['path'], pointer['candidates'], pointer['report'], ADMISSION_POINTER,
                     admission['path']])
    return {'algorithm_version': PROVENANCE_VERSION, 'bank_path': pointer['path'],
            'geometry_path': pointer['candidates'], 'bank_sha256': pointer['sha256'],
            'pointer_sha256': sha(pointer_bytes), 'geometry_sha256': sha('candidates'),
            'bank_report_sha256': sha(report), 'surface_admissibility_path': admission['path'],
            'surface_admissibility_sha256': admission['sha256'],
            'surface_admissibility_version': admission['schema_version']}


# --- Radius results ----------------------------------------------------------------------------------------------

def radius_result(request: dict, provenance: Optional[dict] = None, *, status: str = 'completed',
                  metrics: Optional[dict] = None) -> dict:
    """A worker result ``validateWorkerResult`` accepts for ``request`` (check-local-compute.mjs ``resultFor``)."""
    if status == 'no_layout':
        result: dict[str, Any] = {'status': 'no_layout', 'request': request, 'layout': None, 'metrics': None}
    else:
        regions = request['region_count']
        result = {'status': 'completed', 'request': request,
                  'layout': {'id': 'fixture', 'xyzMm': grid(), 'referenceXyzMm': grid(0.5),
                             'regionIndices': balanced(regions)},
                  'geometry': {'union_connected_component_count': regions,
                               'common_graph_radius_mm': request['radius_mm'] - 2.5, 'union_area_cm2': 30.25},
                  'metrics': metrics or {'field_relative': 0.8, 'sensitivity_tail': 0.3,
                                         'localization_relative': 0.5, 'conditional_global': 0.3}}
    if provenance is not None:
        result['provenance'] = provenance
    return result


def cache_path(key: str) -> str:
    return f'{RADIUS_JOBS}/{key}/cache.json'


def write_cache(root: Path, key: str, request: dict, result: Any, finished_at: Optional[str] = None, *,
                result_sha256: Optional[str] = None) -> Path:
    """A radius record of ``root``, which holds the configurations and the offline dataset it is given and no
    others (``worker_files.resources_link``; phase 4, slice 13)."""
    worker_files.resources_link(root)
    cache: dict[str, Any] = {'key': key, 'request': request, 'result': result,
                             'result_sha256': result_sha256 or jsjson.sha256_hex(result)}
    if finished_at is not None:
        cache['finished_at'] = finished_at
    write(root, cache_path(key), cache)
    return root / cache_path(key)


RADIUS_REQUESTS = {
    'preset': {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['PL', 'PR']},
    'whole': {'region_count': 1, 'radius_mm': 15, 'mode': 'whole_surface'},
    'spatial': {'region_count': 3, 'radius_mm': 20, 'mode': 'low_hair', 'noise_model': SPATIAL},
    'prior': {'region_count': 4, 'radius_mm': 25, 'mode': 'whole_surface', 'data_prior': PRIOR},
    'prior-iid': {'region_count': 6, 'radius_mm': 80, 'mode': 'preset',
                  'mask_codes': ['FL', 'FM', 'FR', 'OL', 'OR', 'AL'],
                  'data_prior': {**PRIOR, 'rho': 0, 'length_mm': None}},
    'other-code': {'region_count': 2, 'radius_mm': 40, 'mode': 'low_hair'},
    'changed-input': {'region_count': 3, 'radius_mm': 45, 'mode': 'whole_surface'},
    'old-algorithm': {'region_count': 2, 'radius_mm': 50, 'mode': 'whole_surface'},
    'no-provenance': {'region_count': 1, 'radius_mm': 55, 'mode': 'low_hair'},
    'bad-checksum': {'region_count': 1, 'radius_mm': 60, 'mode': 'whole_surface'},
    'malformed': {'region_count': 1, 'radius_mm': 65, 'mode': 'whole_surface'},
    'unreadable': {'region_count': 1, 'radius_mm': 70, 'mode': 'whole_surface'},
    'missing': {'region_count': 1, 'radius_mm': 75, 'mode': 'whole_surface'},
}


def radius_caches(root: Path, provenance: dict, python: str) -> dict[str, str]:
    """The radius cache records of the base root; returns their keys by name."""
    from eeglayoutlab.jobs.radius import RadiusCache

    radius = RadiusCache(str(root), python)
    code = radius.get_identity()
    keys = {name: radius.identity_for(request, code)[1] for name, request in RADIUS_REQUESTS.items()}
    keys['other-code'] = radius.identity_for(RADIUS_REQUESTS['other-code'], {**code, 'retired.py': sha('old')})[1]
    stamp = '2026-09-0{}T12:00:00Z'.format
    for index, name in enumerate(('preset', 'spatial', 'prior', 'prior-iid', 'other-code')):
        write_cache(root, keys[name], RADIUS_REQUESTS[name], radius_result(RADIUS_REQUESTS[name], provenance),
                    stamp(index + 1) if name != 'spatial' else None)
    no_null = {'field_relative': 0.8, 'sensitivity_tail': None, 'localization_relative': 0.5,
               'conditional_global': None}
    write_cache(root, keys['whole'], RADIUS_REQUESTS['whole'],
                radius_result(RADIUS_REQUESTS['whole'], provenance, status='no_layout'), stamp(6))
    write_cache(root, keys['changed-input'], RADIUS_REQUESTS['changed-input'],
                radius_result(RADIUS_REQUESTS['changed-input'], {**provenance, 'pointer_sha256': sha('old pointer')},
                              metrics=no_null), stamp(7))
    old = {key: value for key, value in provenance.items() if not key.startswith('surface_')}
    write_cache(root, keys['old-algorithm'], RADIUS_REQUESTS['old-algorithm'],
                radius_result(RADIUS_REQUESTS['old-algorithm'], {**old, 'algorithm_version': 'strict-radius-local/2'}),
                stamp(8))
    write_cache(root, keys['no-provenance'], RADIUS_REQUESTS['no-provenance'],
                radius_result(RADIUS_REQUESTS['no-provenance']), stamp(9))
    write_cache(root, keys['bad-checksum'], RADIUS_REQUESTS['bad-checksum'],
                radius_result(RADIUS_REQUESTS['bad-checksum'], provenance, status='no_layout'), stamp(1),
                result_sha256=sha('stale'))
    write(root, cache_path(keys['malformed']), '{broken')
    unreadable = write_cache(root, keys['unreadable'], RADIUS_REQUESTS['unreadable'],
                             radius_result(RADIUS_REQUESTS['unreadable'], provenance, status='no_layout'), stamp(2))
    if os.geteuid() != 0:
        unreadable.chmod(0)
    else:
        unreadable.unlink()
    (root / cache_path(keys['missing'])).parent.mkdir(parents=True)
    (root / f'{RADIUS_JOBS}/not-a-key').mkdir()
    return keys


# --- Offline experiments -----------------------------------------------------------------------------------------

def offline_radius() -> dict:
    """An early radius experiment file (``webapp/public/data/single_head_optimization.json``)."""
    conditions = []
    rows = [(1, 'bilateral_near_ear', 'whole', 15, 4), (2, None, 'low_hair', 22.5, 4.5),
            (3, 'unknown_family', ['left_ear', 'forehead'], 40, 4), (4, 'left_ear_forehead', 'whole', 60, 5),
            (6, None, 'whole_surface', 80, 4)]
    for index, (regions, family, mode, radius, spacing) in enumerate(rows):
        variants = []
        for objective in ('field_20db', 'field_sensitivity_20db'):
            tail = None if index == 1 and objective == 'field_20db' else 0.3 + index * 1e-3
            scores = [0.8 - index * 1e-2, tail, 0.5]
            variants.append({
                'id': f'v{index}-{objective}', 'objective': objective, 'xyz_mm': grid(index),
                'region_indices': balanced(regions),
                'conditions': [{'snr_db': 10, 'field_relative': 0.1}, {
                    'snr_db': 20, 'field_relative': scores[0], 'sensitivity_tail': tail, 'localization_relative': 0.5,
                    'conditional_global': None if tail is None else min(scores), 'median_mm': 11.5 + index}],
            })
        condition: dict[str, Any] = {'id': f'c{index}', 'R': regions, 'mode': mode, 'radius_mm': radius,
                                     'spacing_mm': spacing, 'variants': variants}
        if family is not None:
            condition['family_id'] = family
        conditions.append(condition)
    return {'schema': 'single-head-app/1', 'scope': {'head_count': 1, 'physical_electrode_count': 64},
            'provenance': {'source': 'fixture', 'generated': '2025-01-01'},
            'baseline': {'xyz_mm': grid(0.25), 'conditions': [{'snr_db': 10, 'field_absolute': 0.5, 'median_mm': 20},
                                                              {'snr_db': 20, 'field_absolute': 0.98, 'median_mm': 8.5}]},
            'conditions': conditions}


AREA_V3 = 'compact-eeg-area-budget-study/3-strict-merge-limited'
AREA_V4 = 'compact-eeg-area-budget-study/4-external-exposure'


def area_report(exterior: bool = True, run_id: str = 'area-run') -> dict:
    """A strict-area report with 30 conditions; the last has no layout."""
    domains = ('whole', 'low_hair', ['PL', 'PR'], 'whole_surface')
    entries = []
    for n in range(30):
        regions = (1, 2, 3, 4, 6)[n % 5]
        cap = (20, 37.5, 60)[n % 3]
        condition = {'id': f'area-{n:02d}', 'region_count': regions, 'domain': domains[n % 4], 'area_cap_cm2': cap}
        if n == 29:
            entries.append({'condition': condition, 'status': 'no_feasible_layout', 'finalists': []})
            continue
        localization = None if n % 7 == 3 else 0.5 + n * 1e-3
        scores = [0.8 + n * 1e-3, 0.3, localization]
        evaluation = {
            'id': f'layout-{n}', 'field20': scores[0], 'sensitivity_tail': 0.3, 'localization_relative20': localization,
            'conditional_global20': None if localization is None else min(scores),
            'field_metrics': {'conditions': [
                {'nominal_reference_snr_db': 10, 'candidate_field_explained_energy': 0.4},
                {'nominal_reference_snr_db': 20, 'candidate_field_explained_energy': 0.7 + n * 1e-3}]},
            'localization': {'dictionary_source_count': 4096, 'generation_source_count': 256,
                             'median_error_mm': 12.5 + n, 'p90_error_mm': 30.25 + n},
            'xyz_mm': grid(-n),
        }
        geometry = {'union_connected_component_count': regions, 'union_area_cm2': cap}
        final: dict[str, Any] = {'xyz_mm': grid(n), 'region_indices': balanced(regions), 'geometry': geometry}
        if exterior:
            geometry['region_areas_cm2'] = [cap / regions] * regions
            final['surface_patch_vertex_indices'] = [[n * 100 + k * 3 + j for j in range(3)] for k in range(regions)]
        entries.append({'condition': condition, 'status': 'completed_best_found', 'finalists': [
            {'objective': 'max_field20', 'evaluation': {}, 'final': {}},
            {'objective': 'min_field_sensitivity20', 'evaluation': evaluation, 'final': final},
        ]})
    report: dict[str, Any] = {
        'schema_version': AREA_V4 if exterior else AREA_V3, 'run_id': run_id, 'batch_id': 'batch-1',
        'formal_population_ar': False,
        'config': {'physical_electrode_count': 64, 'spacing_mm': 4, 'evaluation': {'snr_db': 20},
                   'require_disconnected_regions': True},
        'baseline': {'reference_xyz_mm': grid(0.75),
                     'localization': {'dictionary_source_count': 4096, 'generation_source_count': 256,
                                      'median_error_mm': 9.5},
                     'field_metrics': {'conditions': [{'candidate_field_explained_energy': 0.99}]}},
        'conditions': entries,
    }
    if exterior:
        report['identity'] = {'surface_admissibility_sha256': sha('mask'),
                              'surface_admissibility_version': 'native-external-exposure/1'}
    return report


CURRENT_POINTER = 'results/v2/current_strict_area_budget_study.json'
HISTORICAL_POINTER = 'results/v2/historical_strict_area_budget_study.json'
OFFLINE_RADIUS = 'webapp/public/data/single_head_optimization.json'


def offline_datasets(root: Path, *, radius: Any = None, current: Any = None, historical: Any = None,
                     pointers: Optional[dict] = None) -> None:
    """The three offline datasets; a value replaces a dataset's file body, ``pointers`` its pointer."""
    write(root, OFFLINE_RADIUS, offline_radius() if radius is None else radius)
    for pointer, name, body in ((CURRENT_POINTER, 'current', current if current is not None else area_report()),
                                (HISTORICAL_POINTER, 'historical',
                                 historical if historical is not None else area_report(False, 'historical-run'))):
        report = f'results/v2/campaigns/area/{name}.json'
        data = write(root, report, body)
        write(root, pointer, (pointers or {}).get(name, {'report': report, 'sha256': sha(data)}))


# --- Coordinate evaluations --------------------------------------------------------------------------------------

DESIGN_IDENTITY = {'schema': 'design-evaluation-cache/1', 'digests': {'fixture': sha('serialization fixture')},
                   'threads': 1}


def _stats(median: float, count: int) -> dict:
    return {'median': median, 'p10': median - 1e-3, 'minimum': median - 2e-3, 'count': count}


def _side(completed: int, rejected: int) -> dict:
    if completed:
        return {'completed': completed, 'rejected': rejected, 'fixed_estimator': _stats(0.99, completed),
                'redigitized': _stats(0.999, completed), 'displacement_rms_mm': 5.6}
    return {'completed': completed, 'rejected': rejected, 'fixed_estimator': None, 'redigitized': None,
            'displacement_rms_mm': None}


def robustness_block(table: bool = True) -> dict:
    """``robustnessBlock({table})`` of webapp/scripts/helpers/robustness-fixture.mjs."""
    replacement = ({'status': 'completed', 'centre_mm': [0, -10, 40], 'jitter_mm': 2, 'table_id': 't' * 64,
                    'levels': [{'rms_mm': rms, 'trials': 16, 'rotation_deg': 3.6 * (i + 1), 'candidate': _side(15, 1),
                                'reference': _side(0, 16) if i else _side(16, 0)} for i, rms in enumerate((5, 10))]}
                   if table else {'status': 'unavailable', 'reason': '重新佩戴试验需要预计算头皮节点表，本安装没有。'})
    return {'protocol': 'standard/1', 'snr_db': 20,
            'dropout': {'single': {'candidate': [0.999 - i * 1e-6 for i in range(64)], 'reference': _stats(0.9996, 64)},
                        'random': [{'removed': removed, 'draws': 32, 'candidate': _stats(0.999 - i * 1e-3, 32),
                                    'reference': _stats(0.9993 - i * 1e-3, 32)} for i, removed in enumerate((2, 4, 8))]},
            'impedance': [{'log_sd': log_sd, 'draws': 32, 'candidate': _stats(0.999 - i * 2e-3, 32),
                           'reference': _stats(0.9991 - i * 2e-3, 32)} for i, log_sd in enumerate((0.5, 1))],
            'replacement': replacement}


def k_robustness_block(count: int, table: bool = True) -> dict:
    """``robustness_block`` for a layout of ``count`` (8 to 63) electrodes: protocol ``standard/2``, one single
    removal per electrode and two random levels that also name the electrodes removed from the reference (plan 0005
    slice 6)."""
    from eeglayoutlab.jobs.design_result import k_dropout_levels

    block = robustness_block(table)
    block['protocol'] = 'standard/2'
    block['dropout']['single']['candidate'] = block['dropout']['single']['candidate'][:count]
    block['dropout']['random'] = [
        {'removed': removed, 'reference_removed': reference_removed, 'draws': 32, 'candidate': _stats(0.999 - i * 1e-3, 32),
         'reference': _stats(0.9993 - i * 1e-3, 32)} for i, (removed, reference_removed) in enumerate(k_dropout_levels(count))]
    return block


def design_request(name: str, **extra: Any) -> dict:
    from eeglayoutlab.jobs.design_result import normalize_design_request

    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': name,
              'xyz_mm': GRID, 'region_indices': [float(i >= 32) for i in range(64)]}
    return normalize_design_request({'action': 'evaluate', 'radius_mm': 6.0, 'seed': 42.0, 'design': design, **extra})


def design_record(root: Path, request: dict, *, finished_at: Optional[str] = '2026-10-14T00:00:00Z',
                  change: Optional[Callable[[dict], None]] = None) -> str:
    """A saved evaluation of ``request`` (check-coordinate-bundles.mjs ``fixture``); ``change`` edits the cache
    before it is written. Returns its key."""
    key = request_key(request, DESIGN_IDENTITY)
    result: dict[str, Any] = {
        'schema': 'design-evaluation/1', 'status': 'completed', 'request': request,
        'forward_mode': 'head_scalp_node_table' if request.get('head_id') else 'direct_fem',
        'nominal': {'field_relative': 0.9 / 0.99, 'field_absolute': 0.9, 'reference_field_absolute': 0.99,
                    'sensitivity_tail': 0.4, 'localization_relative': 0.5, 'median_mm': 10, 'p90_mm': 20,
                    'reference_median_mm': 9, 'reference_p90_mm': 18},
        'projection_max_mm': 1, 'evaluated_xyz_mm': [[x, y, 1] for x, y, _ in GRID],
        'provenance': {'candidate_count': 64}, 'trials': [],
    }
    if request.get('robustness'):
        result['robustness'] = robustness_block()
    cache = {'key': key, 'identity': DESIGN_IDENTITY, 'result': result, 'result_sha256': jsjson.sha256_hex(result)}
    if finished_at is not None:
        cache['finished_at'] = finished_at
    if change is not None:
        change(cache)
    write(root, f'{DESIGN_JOBS}/{key}/cache.json', cache)
    return key


def design_records(root: Path) -> dict[str, str]:
    """One saved evaluation per protocol variant, a perturbation trial, and records that fail their checks."""
    keys = {
        'default': design_record(root, design_request('默认协议 fixture')),
        'noise': design_record(root, design_request('spatial', noise_model=SPATIAL), finished_at='2026-10-15T00:00:00Z'),
        'scenario': design_record(root, design_request('skull', conductivity_scenario='skull_x2'), finished_at=None),
        'head': design_record(root, design_request('head', head_id='ixi002'), finished_at='2026-10-13T00:00:00Z'),
        'prior': design_record(root, design_request('prior', data_prior=PRIOR), finished_at='2026-10-16T00:00:00Z'),
        'robustness': design_record(root, design_request('robust', robustness='standard/1'),
                                    finished_at='2026-10-17T00:00:00Z'),
        'perturb': design_record(root, design_request('perturb', action='perturb')),
    }

    def checksum(cache: dict) -> None:
        cache['result_sha256'] = sha('stale')

    def identity(cache: dict) -> None:
        cache['identity'] = {**DESIGN_IDENTITY, 'threads': 2}

    def metrics(cache: dict) -> None:
        cache['result']['nominal']['median_mm'] = None
        cache['result_sha256'] = jsjson.sha256_hex(cache['result'])

    keys['checksum'] = design_record(root, design_request('checksum'), change=checksum)
    keys['identity'] = design_record(root, design_request('identity'), change=identity)
    keys['metrics'] = design_record(root, design_request('metrics'), change=metrics)
    keys['missing'] = sha('missing design record')
    (root / f'{DESIGN_JOBS}/{keys["missing"]}').mkdir(parents=True)
    return keys


# --- Annotations -------------------------------------------------------------------------------------------------

NAMES = [f'E{i}' for i in range(64)]


def annotation(owner: str, record_id: str, names: Optional[list] = None) -> dict:
    """An annotation file as Node's ``ElectrodeAnnotations.identity`` writes it."""
    identity = {'schema': 'eeg-electrode-annotation/1', 'owner': owner, 'record_id': record_id,
                'request_sha256': sha(owner + record_id), 'xyz_sha256': sha('xyz'), 'regions_sha256': sha('regions'),
                'electrode_names': names or NAMES}
    return {'id': jsjson.sha256_hex(identity), **identity}


def write_annotation(directory: Path, value: dict, body: Any = None) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f'{value["id"]}.json').write_bytes(jsjson.stringify(value if body is None else body).encode('utf-8'))
    return value['id']


NODE_ANNOTATIONS = 'results/v2/design_evaluation_jobs/electrode_annotations'


def annotations(root: Path, record_id: str, *, broken: bool = False) -> dict:
    """Annotations in Node's directory: two owners of one record or, ``broken``, a tampered file and one with
    invalid names."""
    directory = root / NODE_ANNOTATIONS
    if broken:
        tampered = annotation('browser-a', record_id)
        invalid = annotation('browser-c', record_id, ['same'] * 64)
        write_annotation(directory, tampered, {**tampered, 'owner': 'browser-z'})
        write_annotation(directory, invalid)
        return {'tampered': tampered, 'invalid': invalid}
    first, second = annotation('browser-a', record_id), annotation('browser-b', record_id, [f'Ch{i}' for i in range(64)])
    write_annotation(directory, first)
    write_annotation(directory, second)
    return {'first': first, 'second': second}


# --- Roots -------------------------------------------------------------------------------------------------------

def library_root(root: Path, python: str, *, linked: Optional[Path] = None) -> dict:
    """The base root; returns the keys and annotations it holds."""
    root.mkdir(parents=True)
    code_tree(root, linked)
    provenance = forward_inputs(root)
    offline_datasets(root)
    return {'radius': radius_caches(root, provenance, python), 'design': design_records(root),
            'provenance': provenance}


def broken_offline(root: Path, kind: str) -> None:
    """A root whose offline datasets each fail in one way (``kind`` picks the set)."""
    root.mkdir(parents=True)
    code_tree(root)
    forward_inputs(root)
    current, historical = area_report(), area_report(False, 'historical-run')
    if kind == 'paths':
        radius = {**offline_radius(), 'schema': 'single-head-app/2'}
        offline_datasets(root, radius=radius, pointers={
            'current': {'sha256': sha('x')},
            'historical': {'report': 'results/v2/elsewhere/historical.json', 'sha256': sha('x')}})
        write(root, 'results/v2/elsewhere/historical.json', historical)
    elif kind == 'digests':
        radius = {**offline_radius(), 'conditions': {'0': {}}}
        historical['config']['spacing_mm'] = 2
        offline_datasets(root, radius=radius, historical=historical, pointers={
            'current': {'report': 'results/v2/campaigns/area/current.json', 'sha256': sha('another report')}})
    elif kind == 'protocols':
        radius = offline_radius()
        del radius['baseline']
        historical['schema_version'] = AREA_V4
        current['conditions'][0]['finalists'] = []
        offline_datasets(root, radius=radius, current=current, historical=historical)
    elif kind == 'records':
        radius = offline_radius()
        radius['conditions'][1]['variants'][0]['region_indices'] = [0] * 64
        current['baseline']['localization']['generation_source_count'] = 512
        historical['conditions'][3]['finalists'][1]['evaluation']['conditional_global20'] = 0.9
        offline_datasets(root, radius=radius, current=current, historical=historical)
    elif kind == 'patches':
        radius = offline_radius()
        radius['conditions'][1]['mode'] = 5
        current['conditions'][4]['finalists'][1]['final']['surface_patch_vertex_indices'][0] = [1, 1, 2]
        historical['conditions'][1]['condition']['region_count'] = 5
        offline_datasets(root, radius=radius, current=current, historical=historical)
    elif kind == 'counts':
        radius = offline_radius()
        radius['conditions'][2]['variants'][1]['conditions'] = [{'snr_db': 10}]
        current['conditions'][5]['finalists'][1]['final']['geometry']['union_connected_component_count'] = 99
        historical['conditions'][0]['condition'] = None
        offline_datasets(root, radius=radius, current=current, historical=historical)
    else:
        raise ValueError(kind)


BROKEN = ('paths', 'digests', 'protocols', 'records', 'patches', 'counts')


# --- Node reference ----------------------------------------------------------------------------------------------

LIBRARY_DRIVER = r"""
// Node reference of tests/service/library_support.py: for each root, Node's own LocalComputeQueue (a fresh one,
// with a queue directory that is never created) lists the library, gets every listed id and the extra ids, derives
// identityFor of each request, and reads the annotations of Node's directory.
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const [specPath, outPath] = process.argv.slice(2);
const spec = JSON.parse(readFileSync(specPath, 'utf8'));
const load = path => import(pathToFileURL(`${spec.webapp}/${path}`).href);
const { LocalComputeQueue } = await load('server/local-compute-server.mjs');
const { ElectrodeAnnotations } = await load('server/annotations/electrode-names.mjs');
const failure = error => ({ ok: false, code: error?.code ?? null, name: error?.name ?? null,
  message: String(error?.message ?? error), status: error?.status ?? null });
async function attempt(run) {
  try { return { ok: true, value: await run() }; } catch (error) { return failure(error); }
}
const out = {};
for (const item of spec.roots) {
  const queue = new LocalComputeQueue({ repositoryRoot: item.root, queueDirectory: spec.queueDirectory });
  const entry = { root: queue.root, python: queue.python, get: {}, identity: {} };
  entry.list = await attempt(async () => JSON.stringify(await queue.library.list()));
  const ids = [...item.ids];
  if (entry.list.ok) for (const row of JSON.parse(entry.list.value).records) if (!ids.includes(row.id)) ids.push(row.id);
  for (const id of ids) entry.get[id] = await attempt(async () => JSON.stringify(await queue.library.get(id)));
  for (const [name, request] of Object.entries(item.requests)) {
    entry.identity[name] = await attempt(() => {
      const { identity, key } = queue.identityFor(request);
      return { identity: JSON.stringify(identity), key };
    });
  }
  if (item.annotations) {
    const store = new ElectrodeAnnotations(item.root);
    entry.annotations = { reads: [], lists: [] };
    for (const [id, owner, record] of item.annotations.reads)
      entry.annotations.reads.push(await attempt(() => JSON.stringify(store.read(id, owner, record))));
    for (const owner of item.annotations.owners)
      entry.annotations.lists.push(await attempt(() => store.list(owner).map(value => JSON.stringify(value))));
  }
  queue.dispose();
  out[item.id] = entry;
}
writeFileSync(outPath, JSON.stringify(out));
process.exit(0);
"""


def run_node(roots: list[dict], scratch: Path) -> dict:
    """Runs ``LIBRARY_DRIVER`` once over ``roots`` (``{id, root, ids, requests, annotations?}``)."""
    queue = scratch / 'node-queue'  # resolved by the queue, never created
    driver, spec_path, out_path = scratch / 'library.mjs', scratch / 'library-spec.json', scratch / 'library-node.json'
    driver.write_text(LIBRARY_DRIVER, encoding='utf-8')
    spec_path.write_text(jsjson.stringify({'webapp': str(WEBAPP), 'queueDirectory': str(queue), 'roots': roots}),
                         encoding='utf-8')
    subprocess.run(['node', str(driver), str(spec_path), str(out_path)], check=True, cwd=ROOT, env=NODE_ENV)
    assert not queue.exists()
    return json.loads(out_path.read_text(encoding='utf-8'))


# Where Node releases differ in what the service reproduces: V8's short-array sort (compat/jssort) and the Received part
# of ERR_INVALID_ARG_TYPE (reception_records.received).
def node_generation() -> dict:
    """The Node whose answers the recordings hold (``tests/service/recorded/NODE``): ``insertionLimit``, the longest
    array its V8 sorts by binary insertion alone (7 on Node 26, the service's; 2, no such path, on Node 24 and
    older), and ``receivedHardened``, whether its ``ERR_INVALID_ARG_TYPE`` names an object only by a non-empty string
    ``constructor.name`` (nodejs/node#65607, the service's; Node 26.5 and 24.21 do not). While the host was in the
    repository this was measured on the running Node; the recorded messages and orders are that one Node's."""
    return node_recording.node_generation()


@contextlib.contextmanager
def sorting_as_node() -> Iterator[None]:
    """Python's sorts (``jssort.INSERTION_LIMIT``) with the limit of the Node that made the recordings, for
    comparisons with what it answered."""
    from eeglayoutlab.compat import jssort

    saved = jssort.INSERTION_LIMIT
    jssort.INSERTION_LIMIT = node_generation()['insertionLimit']
    try:
        yield
    finally:
        jssort.INSERTION_LIMIT = saved


# --- Python side -------------------------------------------------------------------------------------------------

def failure(error: BaseException) -> dict:
    """A Python failure in the compared form (see ``node_failure``)."""
    from eeglayoutlab.jobs.records import error_code

    code = error_code(error)
    if code is not None:
        return {'ok': False, 'code': code}
    if isinstance(error, jsjson.JSONSyntaxError):
        return {'ok': False, 'name': 'SyntaxError'}
    status = getattr(error, 'status', None)
    return {'ok': False, 'message': str(error), **({'status': status} if status is not None else {})}


def node_failure(result: dict) -> dict:
    """A driver result in the compared form: by Node's code where the error has one (system errors carry absolute
    paths), a ``SyntaxError`` by name, the others by message (and status for annotation errors)."""
    if result['ok']:
        return result
    if result['code']:
        return {'ok': False, 'code': result['code']}
    if result['name'] == 'SyntaxError':
        return {'ok': False, 'name': 'SyntaxError'}
    return {'ok': False, 'message': result['message'],
            **({'status': result['status']} if result['status'] is not None else {})}


def attempt(run: Callable[[], Any]) -> dict:
    try:
        return {'ok': True, 'value': run()}
    except Exception as error:  # noqa: BLE001 - compared with Node
        return failure(error)


def python_entry(item: dict) -> dict:
    """The driver's entry for one root, computed with ``eeglayoutlab.jobs``."""
    from eeglayoutlab.jobs.annotations import ElectrodeAnnotations
    from eeglayoutlab.jobs.library import Library
    from eeglayoutlab.jobs.runtime import runtime_config

    config = runtime_config(item['root'])
    library = Library(item['root'], config)
    entry: dict[str, Any] = {'root': library.root, 'python': config.python, 'get': {}, 'identity': {}}
    entry['list'] = attempt(lambda: jsjson.stringify(library.list()))
    ids = list(item['ids'])
    if entry['list']['ok']:
        ids += [row['id'] for row in jsjson.parse(entry['list']['value'])['records'] if row['id'] not in ids]
    for id in ids:
        entry['get'][id] = attempt(lambda: jsjson.stringify(library.get(id)))
    for name, request in item['requests'].items():
        def derive(request: dict = request) -> dict:
            identity, key = library.radius.identity_for(request)
            return {'identity': jsjson.stringify(identity), 'key': key}
        entry['identity'][name] = attempt(derive)
    if 'annotations' in item:
        store = ElectrodeAnnotations.local(None, item['root'])
        entry['annotations'] = {
            'reads': [attempt(lambda id=id, record=record: jsjson.stringify(store.read(id, record)))
                      for id, _, record in item['annotations']['reads']],
            'list': attempt(lambda: [jsjson.stringify(value) for value in store.list()]),
        }
    return entry


def records_by_text(list_text: str) -> tuple[list[str], dict]:
    """A library list as the sorted texts of its records and the rest of the document."""
    document = jsjson.parse(list_text)
    records = document.pop('records')
    return sorted(jsjson.stringify(record) for record in records), document


def finished_order(list_text: str) -> list:
    return [record.get('finished_at') for record in jsjson.parse(list_text)['records']]


# --- Plan 0005, decision K2: layouts only Python takes -------------------------------------------------------------
# Layouts of 8 to 63 electrodes are the Python service's alone, and the frozen Node host leaves them out:
# - radius searches with an ``electrode_count`` of 8 to 63: both libraries list them, but Node leaves every search with
#   a count out of the editor's parents and the reception layouts (slices 7 and 8);
# - coordinate evaluations of 8 to 63 points (slices 3 to 6), which Node does not load: its library leaves out their
#   rows (and its dataset count with them), and its library and reception layouts warn about each record
#   (``K_DESIGN_REFUSALS``).
# The installation comparisons check that Node lacks them and compare the rest (``k_library_view``,
# ``k_rows_view``, ``k_layouts_view``).

# Node's design-record refusals (``normalizeDesignRequest``) of a coordinate evaluation of 8 to 63 points, as its
# listings warn with them; since plan 0005 slice 9 (K8) also its refusals of a record at a wider spacing: an
# evaluation's ``min_spacing_mm`` is an unknown field, and a radius cache whose request has one fails its check.
K_DESIGN_REFUSALS = ('一条坐标评价记录未载入：需要64个互异的有限坐标', '一条坐标评价记录未载入：不支持的稳健性协议',
                     '一条坐标评价记录未载入：设计评价字段错误')
SPACING_CACHE_REFUSAL = '一条计算缓存未载入：缓存完整性校验未通过'
K_REFUSALS = (*K_DESIGN_REFUSALS, SPACING_CACHE_REFUSAL)


def k_count(value: Any) -> bool:
    """Whether ``value`` is an electrode count of 8 to 63 (parsed JSON's floats included)."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool) and float(value).is_integer()
            and 8 <= value < 64)


def spacing_row(row: Any) -> bool:
    """Whether a library or catalog row is a Python-only layout, as the retired live comparison with
    the Node host read it (``helpers/key-parity.mjs`` ``spacingLayoutIds``, until phase 4, slice 14): one at a minimum spacing of 6 to 12 mm (plan 0005 slice 9, K8), a search's by its request's
    ``min_spacing_mm``, an evaluation's by its ``spacing_mm``, or a search at a seed index of 1 to 9 (its request's
    ``seed_index``, slice 12, K7), or a search on another head (its request's ``head_id``, slice 15). Node loads none
    of them."""
    if not isinstance(row, dict):
        return False
    request = row.get('request')
    if isinstance(request, dict) and request.get('min_spacing_mm') in (6, 8, 10, 12):
        return True
    head = request.get('head_id') if isinstance(request, dict) else None
    if row.get('dataset_id') == 'cache' and isinstance(head, str) and head != '':
        return True
    seed = request.get('seed_index') if isinstance(request, dict) else None
    if isinstance(seed, (int, float)) and not isinstance(seed, bool) and float(seed).is_integer() and 1 <= seed <= 9:
        return True  # parsed JSON's floats included
    return row.get('dataset_id') == 'design_evaluation' and row.get('spacing_mm') in (6, 8, 10, 12)


def k_row(row: Any) -> bool:
    """Whether a library or catalog row is a layout Node does not take, as the retired live comparison read
    it (``kLayoutIds``): one of 8 to 63 electrodes (an evaluation's row by its ``electrode_count``, a search's by its
    request's), or one at a wider spacing (``spacing_row``, slice 9)."""
    if not isinstance(row, dict):
        return False
    request = row.get('request')
    return spacing_row(row) or k_count(row['electrode_count'] if 'electrode_count' in row
                                       else request.get('electrode_count') if isinstance(request, dict) else None)


def k_evaluation_ids(mine: Any, theirs: Any) -> set:
    """The ids of the rows Python's library document ``mine`` lists and Node's ``theirs`` must not: coordinate
    evaluations of 8 to 63 points, and every layout at a wider spacing (slice 9; ``set()`` when either is no
    document)."""
    if not isinstance(mine, dict):
        return set()
    ids = {row.get('id') for row in mine.get('records') or []
           if (k_row(row) and row.get('dataset_id') == 'design_evaluation') or spacing_row(row)}
    if ids and isinstance(theirs, dict):
        listed = {row.get('id') for row in theirs.get('records') or [] if isinstance(row, dict)}
        assert not ids & listed, ('Node lists a coordinate evaluation of 8 to 63 points', sorted(ids & listed))
    return ids


def k_design_records(root: Any) -> int:
    """The saved coordinate evaluations under ``root`` whose request names 8 to 63 points or a minimum spacing
    (slice 9) and that Python reads (``design_reception_record`` does not refuse them): Node's design record refuses
    each with one of ``K_DESIGN_REFUSALS``."""
    from eeglayoutlab.jobs.reception_records import design_reception_record
    from eeglayoutlab.jobs.records import RecordStore

    store = RecordStore(str(root))
    try:
        keys = store.keys('design')
    except Exception:  # noqa: BLE001 - a tree that cannot be listed holds no record either host reads
        return 0
    count = 0
    for key in keys:
        try:
            cache = store.read(store.path('design', key, 'cache.json'))
            request = cache['result']['request']
            points = request['design']['xyz_mm']
            if not (isinstance(points, list) and 8 <= len(points) < 64) and 'min_spacing_mm' not in request:
                continue
            design_reception_record(str(root), key, store)
        except Exception:  # noqa: BLE001 - refused by Python too: both hosts warn alike
            continue
        count += 1
    return count


def k_warnings(mine: list, theirs: list, *, exact: Optional[int] = None, at_most: Optional[int] = None) -> None:
    """Node's warnings ``theirs`` are Python's ``mine`` with refusals of K design records added: ``mine`` in their
    order among them, every other one of ``K_DESIGN_REFUSALS``, ``exact`` of them (a listing that warns once per
    record) or at most ``at_most`` (a deduplicated one)."""
    extra, matched = [], 0
    for warning in theirs:
        if matched < len(mine) and warning == mine[matched]:
            matched += 1
        else:
            extra.append(warning)
    assert matched == len(mine), ('Python warns where Node does not', mine, theirs)
    assert all(warning in K_REFUSALS for warning in extra), ('Node warns for more than K records', extra)
    if exact is not None:
        assert len(extra) == exact, ('K refusals', len(extra), exact)
    if at_most is not None:
        assert len(extra) <= at_most, ('K refusals', len(extra), at_most)


def k_library_view(mine: dict, theirs: dict, k_designs: int) -> dict:
    """Python's library document ``mine`` as Node gives it: without the rows of coordinate evaluations of 8 to 63
    points (``k_evaluation_ids``) and their dataset count, and with Node's warnings once Python's are among them with
    only K refusals added (deduplicated: at most one of each, none without a K record)."""
    ids = k_evaluation_ids(mine, theirs)
    k_warnings(mine['warnings'], theirs['warnings'], at_most=len(K_REFUSALS) if k_designs or ids else 0)
    # The rows Node leaves out, by dataset (coordinate evaluations, and radius searches at a wider spacing).
    removed: dict = {}
    for row in mine['records']:
        if row.get('id') in ids:
            removed[row.get('dataset_id')] = removed.get(row.get('dataset_id'), 0) + 1
    datasets = [{**dataset, 'count': dataset['count'] - removed[dataset.get('id')]}
                if isinstance(dataset, dict) and dataset.get('id') in removed else dataset
                for dataset in mine['datasets']]
    return {**mine, 'records': [row for row in mine['records'] if row.get('id') not in ids],
            'warnings': theirs['warnings'], 'datasets': datasets}


def k_rows_view(mine: list, theirs: list) -> list:
    """Python's catalog rows ``mine`` (the editor's parents, the reception layouts) without those of layouts of 8 to
    63 electrodes (``k_row``), which Node's ``theirs`` must not have."""
    departing = {row.get('id') for row in mine if k_row(row)}
    listed = {row.get('id') for row in theirs if isinstance(row, dict)}
    assert not departing & listed, ('Node lists a layout of 8 to 63 electrodes', sorted(departing & listed))
    return [row for row in mine if row.get('id') not in departing]


def k_layouts_view(mine: dict, theirs: dict, lists: tuple[dict, dict], k_designs: int) -> dict:
    """Python's reception-layouts document ``mine`` as Node gives it: without the rows of K layouts
    (``k_rows_view``), with Node's library members (``lists``: Python's and Node's library documents, which both
    hosts' layouts begin with; ``k_library_view`` compares them) and Node's warnings, once those after the library's
    show Python's among them with one refusal per K design record (``k_designs``)."""
    my_list, their_list = lists
    count_mine, count_theirs = len(my_list['warnings']), len(their_list['warnings'])
    assert mine['warnings'][:count_mine] == my_list['warnings'], 'Python layouts begin with its library warnings'
    assert theirs['warnings'][:count_theirs] == their_list['warnings'], 'Node layouts begin with its library warnings'
    k_warnings(mine['warnings'][count_mine:], theirs['warnings'][count_theirs:], exact=k_designs)
    assert jsjson.stringify(mine['datasets']) == jsjson.stringify(my_list['datasets'])
    assert jsjson.stringify(theirs['datasets']) == jsjson.stringify(their_list['datasets'])
    return {**mine, 'records': k_rows_view(mine['records'], theirs['records']), 'warnings': theirs['warnings'],
            'datasets': theirs['datasets']}


# --- Plan 0005 slice 9 (decision K8): layouts at a wider spacing -------------------------------------------------
# A radius search and a coordinate evaluation at 10 mm, which only Python loads: Node refuses ``min_spacing_mm`` in
# either request, so its library leaves both out and warns about each (``K_REFUSALS``), answers 404 for their
# records and bundles, and offers neither as an editor parent or a reception layout.
SPACING_GRID = [[(i % 8) * 12.0, (i // 8) * 12.0, 0.0] for i in range(64)]
SPACING_SEARCH = {'region_count': 2, 'radius_mm': 40, 'mode': 'whole_surface', 'min_spacing_mm': 10}
# Plan 0005 slice 12 (K7): a K8 search at seed index 1 (4 mm), whose seed_index Node refuses as an unknown field, so
# that its cache fails Node's check (``SPACING_CACHE_REFUSAL``) like a wider spacing's.
SEED_SEARCH = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR'], 'electrode_count': 8,
               'seed_index': 1}


def spacing_layouts(root: Path, provenance: dict, python: str) -> dict[str, str]:
    """Writes one radius search (with region patches, so the editor offers it) and one coordinate evaluation at
    10 mm, and one K8 search at seed index 1 (``SEED_SEARCH``, patched too), into the library root ``root``; returns
    their ids (``search``, ``evaluation``, ``seed``)."""
    from eeglayoutlab.jobs.design_result import normalize_design_request
    from eeglayoutlab.jobs.radius import RadiusCache
    from eeglayoutlab.schemas.radius_search import normalize_request

    radius = RadiusCache(str(root), python)
    request = normalize_request(SPACING_SEARCH)
    search = radius.identity_for(request)[1]
    result = radius_result(request, provenance)
    result['layout']['xyzMm'] = [list(point) for point in SPACING_GRID]
    result['layout']['referenceXyzMm'] = grid(0.5)
    result['layout']['regionPatchVertexIndices'] = [[k * 10 + j for j in range(3)] for k in range(2)]
    result['layout']['regionAreasCm2'] = [12.5, 12.5]
    write_cache(root, search, request, result, '2026-11-28T09:00:00Z')
    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
              'name': '10 mm fixture', 'xyz_mm': SPACING_GRID, 'region_indices': [float(i >= 32) for i in range(64)]}
    evaluation_request = normalize_design_request({'action': 'evaluate', 'radius_mm': 6.0, 'seed': 42.0,
                                                   'design': design, 'min_spacing_mm': 10})

    def spaced(cache: dict) -> None:
        cache['result']['evaluated_xyz_mm'] = [[x, y, 1] for x, y, _ in SPACING_GRID]
        cache['result_sha256'] = jsjson.sha256_hex(cache['result'])
    evaluation = design_record(root, evaluation_request, finished_at='2026-11-28T10:00:00Z', change=spaced)
    seed_request = normalize_request(SEED_SEARCH)
    seed = radius.identity_for(seed_request)[1]
    seeded = radius_result(seed_request, provenance)
    seeded['layout'].update(xyzMm=[list(point) for point in SPACING_GRID[:8]], regionIndices=[i % 2 for i in range(8)],
                            referenceXyzMm=grid(0.5), regionPatchVertexIndices=[[k * 10 + j for j in range(3)] for k in range(2)],
                            regionAreasCm2=[12.5, 12.5])
    write_cache(root, seed, seed_request, seeded, '2026-11-28T11:00:00Z')
    return {'search': search, 'evaluation': evaluation, 'seed': seed}
