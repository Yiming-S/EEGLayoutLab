#!/usr/bin/env python3
"""Local fixed-coordinate evaluation and finite-bank displacement diagnostics.

No optimization or anatomy registration is performed. The unchanged reference defines the target and the physical
noise scale throughout. The fields are those of ``eeglayoutlab.forward``: the rows of the verified candidate bank
(``forward.bank``) for coordinates that are bank candidates, and for new surface coordinates the fields of
``forward.layout_fields``; on another head, the head package's.

A layout has 8 to 64 electrodes. Layouts of K < 64 electrodes are scored with
the radius search's definitions (``LayoutSearchMetrics`` with ``count=K`` and
``evaluate_grid_localization(expected_electrodes=K)``) against the same 64-row
standard64 reference. Position offsets displace the K electrodes within the bank
and score each trial with the same definitions (``fixed_estimator_retention`` with
K-1 candidate contrasts against the 63 of the reference). Session robustness uses
protocol ``standard/1`` at 64 electrodes and ``standard/2`` for K < 64
(``design_robustness``, plan 0005 decision K5), with the K-row engine below.

A request may name the layout's minimum electrode spacing (``min_spacing_mm`` from
0.01 to 12 mm in hundredths; 4 mm when it is left out). The coordinates,
their surface projections and the offset trials keep at least that spacing, and
the cross-head screen requires 0.75 of it.

This module holds the rules of a request (``validate_request`` and what it checks with) and the evaluation itself
(``evaluate`` and ``main``, with ``layout_engine``, ``head_space``, ``MappedLayoutRefusal`` and
``displaced_indices``), and the hooks of plugins (``request_noise_model``, ``plugin_noise`` and ``plugin_metrics``,
plan 0006, slice 4). Until phase 4, slice 7 it also held the bank with its memory-mapped sidecar and the forward
fields of a layout on the frozen head; they are ``forward/bank.py`` and ``forward/layout_fields.py`` now, and this
module imports by name what its own code calls and passes nothing on.

Plan 0006, slice 7: a noise model of kind ``"plugin"`` (``{"kind": "plugin", "id", "options"}``, used by ``evaluate``
on Ernie alone, without a conductivity scenario, another head, robustness or a data prior) is computed by the plugin
``evaluate`` is given (``plugins``: ``adapters.extensions.running.Plugins``, which the worker that runs plugins builds
from what the service selected; this module imports nothing of the plugins' own code). It is dispatched at each place
a built-in model is read: no field kernel (the field and sensitivity scores are those of independent noise, H1 and
P2), no background scale, the localization's covariance from the plugin (one call for the reference and one for the
candidate, one in all when the candidate is the reference), and the plugin's description in the record. The result is
then ``design-evaluation/3`` (``PLUGIN_SCHEMA``) with ``provenance.extensions`` last (contracts/api-formats.md,
"Plugin records").

Plan 0006, slice 8: ``extension_metrics`` (``[{"id", "options"}]``, sorted by id, each once, 1 to
``PLUGIN_METRICS_LIMIT``, used as a noise plugin is) selects metric plugins, which ``plugins`` computes once the
nominal scores exist: each receives the evaluated layout (the candidate's evaluated coordinates, regions and fields,
the standard64 reference's, the sources and their weights, the nominal scores and the noise description the record
holds as ``provenance.noise_model``), and the result holds their outputs as ``extension_metrics``. They change no
other member of the result, the nominal scores included; the result is ``design-evaluation/3``.
"""
from __future__ import annotations
import json
import re
import sys
import time

from ..adapters import code_identity, data_files
from ..adapters.paths import PROJECT_ROOT as ROOT
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist, pdist
from threadpoolctl import threadpool_limits
# The fixed-estimator and mismatch evaluations that the code below calls (they are the core's; this module gives
# them to no one else).
from ..core.evaluation.lmmse import fixed_estimator_retention, mismatch_field_retention
from ..core.metrics.layout_search_metrics import LayoutSearchMetrics
from ..core.metrics import noise_models
from ..core.metrics.prototype_localization import evaluate_grid_localization
from ..core.types import ElectrodeFields, ForwardInput, SourceSet
# The bank and the forward fields of a layout, by name from the modules that define them: what the code below calls.
from ..forward.bank import candidate_rows, load_bank
from ..forward.head_package import DICTIONARY_COUNT, GENERATION_COUNT
from ..forward.layout_fields import (DEFAULT_SPACING_MM, ernie_projection, ernie_scalp, native_field, scenario_fields,
                                     scenario_tables, table_field)


# The version of a result: 1.0's (phase 4, slice 14), whose provenance.code_sha256 is the digest of the identity's
# code, the worker's closure and resources (code_identity.digest), where 0.x's design-evaluation/1 had this file's.
SCHEMA = 'design-evaluation/2'
# A result whose request selects a plugin (plan 0006, slices 6 and 7).
PLUGIN_SCHEMA = 'design-evaluation/3'
WORKER = 'design_evaluation'
REQUIRED_FIELDS = {'action', 'design', 'radius_mm', 'seed'}
OPTIONAL_FIELDS = {'noise_model', 'conductivity_scenario', 'head_id', 'robustness', 'data_prior', 'min_spacing_mm',
                   'extension_metrics'}
MINIMUM_ELECTRODES = 8


def validate_spacing_mm(value):
    """Accept an exact positive hundredth up to the supported 12 mm cap."""
    if type(value) not in (int, float) or not 0.01 <= value <= 12 or round(value * 100) / 100 != value:
        raise ValueError('min_spacing_mm must be between 0.01 and 12 mm with at most two decimals')
    return int(value) if int(value) == value else value
MINIMUM_REGION_ELECTRODES = 2

# The hooks of plugins (plan 0006, slice 4). A noise model of kind "plugin" goes to ``plugin_noise`` alone, never to
# ``noise_models``: not to its canonical form, field kernel, description or covariance. A built-in kind goes to
# ``noise_models.normalize`` as before. ``plugin_metrics`` gives the scores of the metric plugins a request selects,
# none when it selects none. Since slice 7 ``plugin_noise`` gives a plugin's model in its canonical shape (its options
# are checked against the declaration by the plugin's loader), and since slice 8 ``plugin_metrics`` the request's
# metric plugins in theirs.
PLUGIN_KIND = 'plugin'
PLUGIN_NAME = re.compile(r'[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+')
# The request members a plugin is never used with (design 0006, section 1, P1).
PLUGIN_EXCLUDED = ('conductivity_scenario', 'head_id', 'robustness', 'data_prior')
# The metric plugins a request may select (plan 0006, slice 8; ``schemas.options.PLUGIN_METRICS_LIMIT``, which a test
# holds equal).
PLUGIN_METRICS_LIMIT = 8


def _plain_options(options):
    """Whether ``options`` is an object of plain option values (the plugin's declaration checks them)."""
    return isinstance(options, dict) and all(
        isinstance(name, str) and (type(value) in (bool, str, int) or (type(value) is float and np.isfinite(value)))
        for name, value in options.items())


def plugin_noise(raw):
    """The hook of a noise-model plugin, ``{"kind": "plugin", "id", "options"}``: the model in its canonical shape,
    ``id`` a plugin's name and ``options`` an object of plain values (the plugin's declaration checks them)."""
    if (not isinstance(raw, dict) or set(raw) != {'kind', 'id', 'options'} or not isinstance(raw['id'], str)
            or len(raw['id']) > 64 or not PLUGIN_NAME.fullmatch(raw['id']) or not _plain_options(raw['options'])):
        raise ValueError('noise_model of kind "plugin" must be {"kind": "plugin", "id": <name>, "options": {...}}')
    return {'kind': PLUGIN_KIND, 'id': raw['id'], 'options': dict(raw['options'])}


def is_plugin(model):
    """Whether a canonical noise model is a plugin's."""
    return isinstance(model, dict) and model.get('kind') == PLUGIN_KIND


def request_noise_model(raw):
    """A request's noise model: a plugin's to ``plugin_noise``, a built-in kind's canonical form (``None`` for iid)."""
    if isinstance(raw, dict) and isinstance(raw.get('kind'), str) and raw['kind'] == PLUGIN_KIND:
        return plugin_noise(raw)
    return noise_models.normalize(raw)


def plugin_metrics(request):
    """The hook of metric plugins: the metrics ``request`` selects, its ``extension_metrics`` in their canonical
    shape (``[{"id", "options"}]``, 1 to ``PLUGIN_METRICS_LIMIT``, sorted by id, each once), or ``None`` when it
    selects none (the result then has no ``extension_metrics``)."""
    if 'extension_metrics' not in request:
        return None
    listed = request['extension_metrics']
    if (not isinstance(listed, list) or not 1 <= len(listed) <= PLUGIN_METRICS_LIMIT
            or not all(isinstance(item, dict) and set(item) == {'id', 'options'} and isinstance(item['id'], str)
                       and len(item['id']) <= 64 and PLUGIN_NAME.fullmatch(item['id'])
                       and _plain_options(item['options']) for item in listed)
            or any(first['id'] >= second['id'] for first, second in zip(listed, listed[1:]))):
        raise ValueError(f'extension_metrics must be 1 to {PLUGIN_METRICS_LIMIT} metric plugins '
                         '[{"id": <name>, "options": {...}}], sorted by id, each once')
    return [{'id': item['id'], 'options': dict(item['options'])} for item in listed]


def validate_request(raw):
    if not isinstance(raw, dict) or not REQUIRED_FIELDS <= set(raw) or set(raw) - REQUIRED_FIELDS - OPTIONAL_FIELDS:
        raise ValueError('Invalid design evaluation fields')
    # Optional fields are present only with a non-default value, so default requests keep their original keys.
    if 'noise_model' in raw and (raw['noise_model'] is None or request_noise_model(raw['noise_model']) != raw['noise_model']):
        raise ValueError('noise_model must be a non-default preset in canonical form')
    if is_plugin(raw.get('noise_model')) and (raw.get('action') != 'evaluate' or any(name in raw for name in PLUGIN_EXCLUDED)):
        raise ValueError('a noise-model plugin applies to the evaluate action on Ernie alone, without a conductivity '
                         'scenario, another head, robustness or a data prior')
    if 'extension_metrics' in raw:
        if plugin_metrics(raw) != raw['extension_metrics']:
            raise ValueError('extension_metrics must be in canonical form')
        if raw.get('action') != 'evaluate' or any(name in raw for name in PLUGIN_EXCLUDED):
            raise ValueError('a metric plugin applies to the evaluate action on Ernie alone, without a conductivity '
                             'scenario, another head, robustness or a data prior')
    if 'conductivity_scenario' in raw:
        from ..forward.head_model import conductivity_scenario
        conductivity_scenario(ROOT, raw['conductivity_scenario'])
        if raw.get('action') != 'evaluate':
            raise ValueError('conductivity_scenario applies to the evaluate action only')
    if 'head_id' in raw:
        from ..forward.head_package import check_head_id
        check_head_id(raw['head_id'])
        if raw.get('action') != 'evaluate' or 'conductivity_scenario' in raw:
            raise ValueError('head_id applies to the evaluate action only, without a conductivity scenario')
    if 'robustness' in raw:
        from .design_robustness import validate
        validate(raw['robustness'], raw)
    if 'data_prior' in raw:
        from ..core.models.data_prior import canonical
        if canonical(raw['data_prior']) != raw['data_prior'] or 'noise_model' in raw or 'head_id' in raw:
            raise ValueError('data_prior must be canonical; it replaces noise_model and applies to the Ernie head only')
    spacing = request_spacing_mm(raw)
    if 'min_spacing_mm' in raw and spacing == DEFAULT_SPACING_MM:
        raise ValueError('omit min_spacing_mm for the 4 mm default')
    d = raw['design']
    if not isinstance(d, dict) or d.get('schema') != 'eeg-electrode-design/1' or d.get('coordinate_system') != 'ernie_native_mm' or d.get('unit') != 'mm':
        raise ValueError('Requires Ernie native millimetre coordinates')
    xyz = np.asarray(d.get('xyz_mm'), dtype=float)
    labels = np.asarray(d.get('region_indices'))
    # Any other electrode count takes the K-electrode rules; 64 keeps every check and message below.
    subset = bool(xyz.ndim) and len(xyz) != 64
    if subset:
        _check_subset_design(xyz, labels)
    else:
        if xyz.shape != (64, 3) or not np.all(np.isfinite(xyz)) or np.max(np.abs(xyz)) > 500 or len(np.unique(xyz, axis=0)) != 64:
            raise ValueError('Requires 64 distinct finite electrode coordinates')
        if labels.shape != (64,) or labels.dtype.kind not in 'iu' or len(np.unique(labels)) not in (1, 2, 3, 4, 6):
            raise ValueError('Invalid region labels')
        r = len(np.unique(labels))
        if not np.array_equal(np.unique(labels), np.arange(r)) or sorted(np.bincount(labels), reverse=True) != [64 // r + int(i < 64 % r) for i in range(r)]:
            raise ValueError('Region allocation must be balanced and zero-based')
    if raw['action'] not in ('evaluate', 'perturb') or type(raw['radius_mm']) is not int or raw['radius_mm'] not in (3, 6, 10) or type(raw['seed']) is not int or not 0 <= raw['seed'] <= 9999:
        raise ValueError('Unsupported evaluation action, displacement or seed')
    if float(pdist(xyz).min()) < spacing - 1e-7:
        raise ValueError(f'最小直线点距需达到{spacing} mm；请修改坐标后计算。')
    return raw


def request_spacing_mm(request):
    """The minimum electrode spacing of a validated request in millimetres: 4 unless ``min_spacing_mm`` is given."""
    return validate_spacing_mm(request.get('min_spacing_mm', DEFAULT_SPACING_MM))


def _check_subset_design(xyz, labels):
    """Coordinates and region labels of a layout with fewer than 64 electrodes (decision K4).

    8 to 63 distinct finite points; 1, 2, 3, 4 or 6 zero-based contiguous regions with at least two
    electrodes each, balanced or not.
    """
    k = len(xyz)
    if (xyz.shape != (k, 3) or not MINIMUM_ELECTRODES <= k < 64 or not np.all(np.isfinite(xyz))
            or np.max(np.abs(xyz)) > 500 or len(np.unique(xyz, axis=0)) != k):
        raise ValueError(f'Requires {MINIMUM_ELECTRODES} to 64 distinct finite electrode coordinates')
    if labels.shape != (k,) or labels.dtype.kind not in 'iu' or len(np.unique(labels)) not in (1, 2, 3, 4, 6):
        raise ValueError('Invalid region labels')
    if not np.array_equal(np.unique(labels), np.arange(len(np.unique(labels)))):
        raise ValueError('Region labels must be zero-based and contiguous')
    if np.bincount(labels).min() < MINIMUM_REGION_ELECTRODES:
        raise ValueError(f'Every region needs at least {MINIMUM_REGION_ELECTRODES} electrodes')


def layout_engine(forward, kernel=None):
    """LayoutSearchMetrics that scores the layout of ``forward`` (a ``ForwardInput``: its electrodes, its reference
    and the weights of its dictionary sources) as its rows 0..K-1 with the radius search's definitions.

    The engine needs at least 64 candidate rows, so a layout of K < 64 electrodes is stacked onto the
    64 reference rows (and the noise kernel onto the reference coordinates); score it with
    ``np.arange(K)`` and ``count=K``. The engine centres its rows by their mean, which neither the
    common-reference precision identity (field) nor the bipolar peak-to-peak (sensitivity) sees, so
    the scores are those of the same rows inside the full candidate bank. The physical noise scale
    comes from the reference alone. A 64-electrode layout is the engine's whole bank, as before.
    """
    field, xyz = forward.electrodes.dictionary, forward.electrodes.xyz_mm
    reference, reference_xyz = forward.reference.dictionary, forward.reference.xyz_mm
    if len(field) < 64:
        field = np.vstack([field, reference])
        xyz = None if kernel is None else np.vstack([xyz, reference_xyz])
    return LayoutSearchMetrics(field, reference, forward.sources.dictionary_weights,
                               noise_kernel=None if kernel is None else (xyz, reference_xyz, *kernel))


class MappedLayoutRefusal(ValueError):
    """A score was refused after the layout's electrode positions were mapped."""

    def __init__(self, message, head_id, xyz_mm):
        super().__init__(message)
        self.geometry = {'head_id': head_id, 'head_xyz_mm': xyz_mm.tolist()}


def head_space(root, head_id, ernie_points, data, progress, spacing_mm=DEFAULT_SPACING_MM):
    """Fields, sources and positions of a layout mapped onto an additional head package: the ``ForwardInput`` of
    that head (its sources, the mapped reference and the mapped layout, in the head's own space) and the QA.

    The layout and the standard64 reference use the same mapping (barycentric
    interpolation of Ernie scalp vertices mapped through MNI, then projection).
    Layout electrodes must pass head_package.layout_screen on that head (within
    10 mm of its scalp, on admissible triangles, at least 3 mm apart, or 0.75 of
    the layout's specified minimum spacing, if any); the mapped
    reference normalizes every score, so it must pass the same screen at 3 mm. Corners
    with zero barycentric weight do not count: a point on a vertex or an edge is
    judged and superposed by the vertices that carry it, as in scenario_fields.
    """
    from ..forward import head_package, scalp_node_table
    progress(.8, f'映射到头模 {head_id} 并读取其预计算前向场')
    package = head_package.load(data_files.directory(root, f'head-{head_id}'), head_id)
    if not scalp_node_table.available(root, head=head_id):
        raise ValueError(f'头模 {head_id} 的头皮节点表尚未预计算。')
    table = scalp_node_table.load(root, head=head_id)
    if package.manifest['ernie']['bank_candidate_sha256'] != data['_candidate_sha256']:
        raise ValueError(f'头模 {head_id} 的映射基于另一版本的Ernie表面。')
    eligible = package.admission['eligible_vertex_mask']
    mapped = head_package.map_points(ernie_points, data['_surface_vertices_mm'], data['_surface_faces'],
                                     package.mapping['ernie_scalp_to_head_mm'], package.scalp['vertices_mm'], package.scalp['triangles'])
    head_xyz = mapped['projected_mm']
    if not head_package.layout_screen(eligible, package.mapping['reference_vertex_rows'], package.mapping['reference_xyz_mm'],
                                      package.mapping['reference_projection_mm'])[3]:
        raise MappedLayoutRefusal(f'头模 {head_id} 上映射后的标准64参照未通过映射筛选（10 mm投影距离、外部曝光或3 mm间距）；该头模不用于评价。',
                                  head_id, head_xyz)
    rows = head_package.supporting_rows(mapped['vertex_rows'], mapped['barycentric_weights'])
    floor = head_package.LAYOUT_SPACING_FRACTION * spacing_mm  # 3.0 at the 4 mm default
    screened, spacing, projection, passes = head_package.layout_screen(eligible, rows, head_xyz,
                                                                       mapped['mapping_projection_mm'],
                                                                       minimum_spacing_mm=floor)
    screened = screened and bool(np.isin(rows, table.vertex_indices).all())
    if not (passes and screened):  # thresholds live in layout_screen; the message names the first failed test
        if projection > head_package.LAYOUT_PROJECTION_LIMIT_MM:
            shown = np.ceil(projection * 10 - 1e-9) / 10  # rounded away from the limit, never "10.0 mm, more than 10 mm"
            raise MappedLayoutRefusal(f'布局映射到头模 {head_id} 后，有电极距该头模头皮 {shown:.1f} mm，超过10 mm；该布局在此头模上不评价。',
                                      head_id, head_xyz)
        if not screened:
            raise MappedLayoutRefusal(f'布局映射到头模 {head_id} 后，有电极落在外部曝光筛选未通过的面片；该布局在此头模上不评价。',
                                      head_id, head_xyz)
        shown = np.floor(spacing * 100 + 1e-9) / 100
        raise MappedLayoutRefusal(f'布局映射到头模 {head_id} 后最小电极间距为 {shown:.2f} mm，低于{floor:g} mm；该布局在此头模上不评价。',
                                  head_id, head_xyz)
    h = table.superpose(rows, mapped['barycentric_weights'])
    hb = table.superpose(package.mapping['reference_vertex_rows'], package.mapping['reference_weights'])
    if not (np.all(np.isfinite(h)) and np.all(np.isfinite(hb))):
        raise MappedLayoutRefusal('头模前向场含非有限值', head_id, head_xyz)
    s = package.sources
    qa = {'head_package': package.provenance(), 'scalp_node_table': table.provenance(),
          'mapping_projection_mm': {'maximum': float(mapped['mapping_projection_mm'].max()),
                                    'median': float(np.median(mapped['mapping_projection_mm']))},
          'minimum_spacing_mm': spacing, 'head_xyz_mm': head_xyz.tolist()}
    sources = SourceSet(head_id, s['source_xyz_mm'], s['generation_xyz_mm'], s['source_area_weights'],
                        s['generation_area_weights'])
    count = len(sources.dictionary_xyz_mm)
    return ForwardInput(sources, ElectrodeFields(hb, package.mapping['reference_xyz_mm'], count),
                        ElectrodeFields(h, head_xyz, count)), qa


def displaced_indices(xyz, labels, bank_xyz, radius, rng, allowed=None):
    """One global distinct-node assignment; no performance-based resampling.

    Each of the K electrodes (8 <= K <= 64) gets its own bank node within ``radius``
    of it, nearest to the electrode moved by ``radius`` along its region's random
    direction (one direction per region, for any region count).
    """
    directions = rng.normal(size=(int(max(labels)) + 1, 3))
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    target = xyz + radius * directions[labels]
    actual = cdist(xyz, bank_xyz)
    target_cost = cdist(target, bank_xyz)
    cost = np.where(actual <= radius + 1e-7, target_cost ** 2, 1e15)
    if allowed is not None:
        cost[:, ~np.asarray(allowed, bool)] = 1e15
    row, chosen = linear_sum_assignment(cost)
    if len(row) != len(xyz) or np.any(cost[row, chosen] >= 1e15):
        raise ValueError('No distinct bank assignment within displacement cap')
    moved = bank_xyz[chosen]
    distance = np.linalg.norm(moved - xyz, axis=1)
    return chosen, {
        'actual_max_mm': float(distance.max()), 'actual_mean_mm': float(distance.mean()),
        'target_error_max_mm': float(np.linalg.norm(moved - target, axis=1).max()),
        'unchanged_fraction': float(np.mean(distance <= 1e-7)),
        'minimum_chord_distance_mm': float(pdist(moved).min()),
        'xyz_mm': moved.tolist(), 'requested_xyz_mm': target.tolist(),
        'candidate_bank_indices': chosen.tolist(), 'region_indices': labels.tolist(),
    }


def evaluate(raw, root=ROOT, progress=lambda *args: None, worker=WORKER, plugins=None):
    """The result of the request ``raw`` on ``root``. ``worker`` names the worker that computes, whose code the
    result's ``provenance.code_sha256`` is the digest of: this module's, or a personal head's
    (``personal_head.main``). ``plugins`` (``adapters.extensions.running.Plugins``) computes the plugins the request
    selects (plan 0006, slices 7 and 8); a request that selects one is refused without it."""
    started = time.perf_counter()
    request = validate_request(raw)
    if is_plugin(request.get('noise_model')) and plugins is None:
        raise ValueError('a noise model of kind "plugin" is computed by the worker that runs plugins, which loads it')
    selected_metrics = plugin_metrics(request)
    if selected_metrics is not None and plugins is None:
        raise ValueError('a metric plugin is computed by the worker that runs plugins, which loads it')
    data, pointer, bank_report = load_bank(root, candidate_fields=False)
    scenario, head_id = request.get('conductivity_scenario'), request.get('head_id')
    # A scenario needs both tables; a missing or stale one fails before any forward computation.
    tables = scenario_tables(root, scenario) if scenario is not None else None
    d = request['design']; xyz = np.asarray(d['xyz_mm']); labels = np.asarray(d['region_indices'])
    k = len(xyz)  # 8..64 electrodes; the standard64 reference keeps its 64 rows
    spacing = request_spacing_mm(request)  # 4 mm unless the request names the layout's spacing
    bank_xyz = data['candidate_xyz_mm']; hb = data['reference_leadfield_v_per_am']
    n = int(data['dictionary_source_count']); weights = data['source_area_weights']
    if n != DICTIONARY_COUNT or len(data['generation_xyz_mm']) != GENERATION_COUNT:
        raise ValueError('本评价协议要求4096个字典源与256个生成源；新源协议需单独注册。')
    distances = cdist(xyz, bank_xyz); ids = distances.argmin(axis=1)
    in_bank = bool(np.all(distances[np.arange(k), ids] <= 1e-7) and len(np.unique(ids)) == k)
    exact_reference = bool(k == 64 and np.allclose(xyz, data['reference_xyz_mm'], atol=1e-7, rtol=0))
    if request['action'] == 'perturb' and not in_bank:
        raise ValueError(f'网格偏移需要{k}点均存在于候选前向库。新坐标请使用“评价当前坐标”，执行FEM评价。')
    progress(.08, f'核对{k}点坐标与前向模型')
    mode = 'cached_fem'; projected = xyz; projection_max = 0.; qa = {}
    if in_bank:
        if not np.all(data['_allowed_bank'][ids]):
            raise ValueError('该布局含未通过外部表面筛选的电极，请使用新版布局或修改坐标。')
        # On another head, head_space supplies the fields.
        h = candidate_rows(data, ids) if head_id is None else None
        projected = bank_xyz[ids]
        projection_max = float(np.linalg.norm(projected - xyz, axis=1).max())
    elif exact_reference:
        h = hb.copy()
        projected = data['reference_xyz_mm']
        projection_max = float(np.linalg.norm(projected - xyz, axis=1).max())
    elif head_id is not None:
        # The head package supplies every field below; only the Ernie surface gate runs here.
        projected, projection_max, qa = ernie_projection(root, xyz, data, progress, spacing)
    else:
        from ..forward import scalp_node_table
        if scalp_node_table.available(root):
            # A published table replaces the per-request solve; an invalid table is an error, not a fallback.
            h, projected, projection_max, qa = table_field(root, xyz, data, pointer, bank_report, progress,
                                                           table=None if tables is None else tables[1],
                                                           spacing_mm=spacing)
            mode = 'scalp_node_table'
        elif k == 64:
            from ..forward.reception_forward_provider import design_forward_session
            with design_forward_session(root, xyz) as publish:
                h, projected, projection_max, qa = native_field(root, xyz, data, pointer, bank_report, progress,
                                                               reception_publisher=publish, spacing_mm=spacing)
            mode = 'direct_fem'
        else:
            # Signal simulation takes 64 candidate channels, so nothing is published for it; the
            # design solve still holds the native lock that serializes direct FEM.
            from ..forward.reception_forward_provider import _native_lock, native_cache
            with _native_lock(native_cache(data_files.resolved(root))):
                h, projected, projection_max, qa = native_field(root, xyz, data, pointer, bank_report, progress,
                                                               spacing_mm=spacing)
            mode = 'direct_fem'
    prior = request.get('data_prior')
    if prior is not None:
        from . import data_prior
        from ..core.models import data_prior as prior_model
        # Region gains reweight both source sets; the fitted noise enters like a spatial preset.
        weights, generation_weights = data_prior.apply(root, data, prior)
        model = prior_model.noise_model(prior)
    else:
        model, generation_weights = request_noise_model(request.get('noise_model')), data['generation_area_weights']
    # A plugin's model has no field kernel: the field and sensitivity scores are those of independent noise (H1, P2).
    plugin = plugins.noise(model) if is_plugin(model) else None
    kernel = None if plugin is not None else noise_models.field_kernel(model)
    if head_id is None:
        forward = ForwardInput(SourceSet(None, data['source_xyz_mm'], data['generation_xyz_mm'], weights, generation_weights),
                               ElectrodeFields(hb, data['reference_xyz_mm'], n), ElectrodeFields(h, projected, n))
    else:
        # Every quantity below comes from the head package; evaluated_xyz_mm stays the Ernie layout.
        forward, head_qa = head_space(root, head_id, projected, data, progress, spacing)
        qa = {**qa, 'head': head_qa}
        mode = 'head_scalp_node_table'
    # One forward input from here on: the names below are its members, of one head and one source set.
    sources = forward.sources
    h, candidate_xyz = forward.electrodes.potentials, forward.electrodes.xyz_mm
    hb, reference_xyz = forward.reference.potentials, forward.reference.xyz_mm
    weights = sources.dictionary_weights
    source_sets = (sources.dictionary_xyz_mm, sources.generation_xyz_mm, sources.generation_weights)
    def field_engine(field, xyz):
        return layout_engine(forward.with_electrodes(field, xyz), kernel)
    engine = layout_engine(forward, kernel)
    own = engine.evaluate(np.arange(k), snr_db=(20,), count=k)['conditions'][0]
    sigma = np.sqrt(engine.reference_mean_contrast_signal_power_v2 * noise_models.REFERENCE_NOISE_RATIO)
    if scenario is not None:
        progress(.8, '读取电导率情景的预计算前向场')
        true_h, true_hb, scenario_qa = scenario_fields(root, tables, projected, data, h, hb, ids if in_bank else None)
    kappa = (noise_models.background_scale(hb[:, :n], weights, sigma * sigma, model['fraction'], 1e-8)
             if plugin is None and model and model['kind'] == 'brain_background' else None)
    progress(.84, '固定坐标，评价重建、幅度与定位')
    def localize(field, xyz, true=None, is_reference=False):
        # Under a conductivity scenario the generating head (sources and any brain
        # background) is the true one; the scanner keeps the nominal dictionary.
        physical = field if true is None else true
        if plugin is not None:  # the plugin's covariance, checked (plan 0006, slice 7); never with a scenario
            covariance = plugin.covariance(xyz_mm=xyz, field=physical[:, :n], source_weights=weights,
                                           variance_v2=sigma * sigma, source_moment_am=1e-8, is_reference=is_reference,
                                           reference_xyz_mm=reference_xyz, reference_field=hb[:, :n])
            description = plugin.description
        else:
            covariance = noise_models.localization_covariance(model, xyz, physical[:, :n], weights, sigma * sigma, 1e-8, kappa)
            description = noise_models.describe(model)
        return evaluate_grid_localization(field[:, :n], physical[:, n:], source_sets[0], source_sets[1], source_moment_am=1e-8,
            physical_electrode_noise_std_v=sigma, noise_seed=request['seed'], layout_id='design-evaluation-paired-stream', noise_repetitions=16,
            generation_source_weights=source_sets[2], physical_noise_covariance_v2=covariance,
            noise_model=description, expected_electrodes=len(field)).report
    def summary(field_scores, sensitivity, loc, ref_loc):
        u = ref_loc['source_lower10_utility_dmax50mm']
        return {**field_scores, 'sensitivity_tail': sensitivity,
            'localization_relative': loc['source_lower10_utility_dmax50mm'] / u if u > 1e-12 else None,
            'median_mm': loc['median_error_mm'], 'p90_mm': loc['p90_error_mm'], 'reference_median_mm': ref_loc['median_error_mm'], 'reference_p90_mm': ref_loc['p90_error_mm']}
    # The reference first, then the candidate; the reference's own localization serves a candidate that is the
    # reference, one call of a plugin included (plan 0006, slice 7).
    ref_loc = localize(hb, reference_xyz, is_reference=True); loc = ref_loc if exact_reference else localize(h, candidate_xyz)
    nominal = summary({'field_relative': own['field_retention_unclipped'], 'field_absolute': own['candidate_field_explained_energy'],
        'reference_field_absolute': own['reference_field_explained_energy']}, engine.sensitivity_tail(np.arange(k), count=k), loc, ref_loc)
    mismatch = None
    if scenario is not None:
        # The reported scores use the scenario head as truth; the matched scores stay in provenance.
        correlations = None if kernel is None else {'candidate': noise_models.spatial_correlation(projected, *kernel),
                                                    'reference': noise_models.spatial_correlation(reference_xyz, *kernel)}
        retention = mismatch_field_retention(h[:, :n], true_h[:, :n], hb[:, :n], true_hb[:, :n], weights, noise=correlations)
        true_engine = layout_engine(ForwardInput(sources, ElectrodeFields(true_hb, reference_xyz, n),
                                                 ElectrodeFields(true_h, projected, n)))
        true_ref_loc = localize(hb, reference_xyz, true_hb)
        true_loc = true_ref_loc if exact_reference else localize(h, projected, true_h)
        mismatch = {'matched_model': nominal, 'scenario': scenario_qa['scenario_table']['conductivity_scenario'],
                    'inversion': 'nominal SimNIBS 4.6 conductivities (frozen bank and nominal table)',
                    'data_generation': 'scenario table: candidate, reference and generation sources',
                    'field': 'nominal LMMSE applied to scenario observations, scenario reference target; noise variance fixed in volts',
                    'sensitivity': 'scenario fields for candidate and reference',
                    'localization': 'nominal dictionary, scenario generation fields; noise covariance from the scenario head'}
        nominal = summary({'field_relative': retention.relative, 'field_absolute': retention.candidate,
                           'reference_field_absolute': retention.reference},
                          true_engine.sensitivity_tail(np.arange(k), count=k), true_loc, true_ref_loc)
        qa = {**qa, 'conductivity_scenario': scenario_qa}
    trials = []
    if request['action'] == 'perturb':
        for i in range(4):
            progress(.87 + i * .025, f'网格位置偏移 {i + 1}/4')
            chosen, trial = displaced_indices(xyz, labels, bank_xyz, request['radius_mm'], np.random.default_rng(np.random.SeedSequence([request['seed'], i])), data['_allowed_bank'])
            trial.update(index=i, status='completed')
            if trial['minimum_chord_distance_mm'] < spacing - 1e-7:
                trial.update(status='geometry_rejected', message=f'偏移后点距小于{spacing} mm', field_relative=None, fixed_estimator_field_relative=None)
            else:
                # K displaced rows, scored as the nominal layout is (rows 0..K-1 of layout_engine, count=K).
                changed = np.ascontiguousarray(candidate_rows(data, chosen)[:, :n])
                changed_engine = field_engine(changed, bank_xyz[chosen])
                trial['field_relative'] = changed_engine.make_state(np.arange(k), count=k).field_relative
                trial['sensitivity_tail'] = changed_engine.sensitivity_tail(np.arange(k), count=k)
                correlations = None if kernel is None else {name: noise_models.spatial_correlation(points, *kernel) for name, points in
                    (('nominal', projected), ('observed', bank_xyz[chosen]), ('reference', reference_xyz))}
                trial['fixed_estimator_field_relative'] = fixed_estimator_retention(h[:, :n], changed, hb[:, :n], weights, noise=correlations)
            trials.append(trial)
    robustness = None
    if request.get('robustness'):
        # standard/1 for 64 electrodes, standard/2 for the K rows of a smaller layout: its K-row engine, fields and points.
        from . import design_robustness
        vertices, faces, _ = ernie_scalp(root, data)
        robustness = design_robustness.evaluate({
            'root': root, 'data': data, 'kernel': kernel, 'scalp': (vertices, faces), 'forward': forward,
            'engine': engine, 'reference_engine': field_engine(hb, reference_xyz)}, request['seed'], progress)
    metrics = noise_description = None
    if selected_metrics is not None:
        # The metric plugins (plan 0006, slice 8), once the nominal scores exist and after the last call of a noise
        # plugin: each its own EvaluatedLayout of the evaluated candidate (never with a scenario, another head or
        # offsets, so the nominal head's fields), with its own seed, and the noise the scores are computed under as
        # the record's provenance.noise_model holds it (described here once; without metrics where it always was,
        # so a request without them makes the calls of before).
        noise_description = plugin.description if plugin is not None else noise_models.describe(model)
        metrics = plugins.metrics(selected_metrics, request['seed'], {
            'xyz_mm': candidate_xyz, 'regions': labels, 'field': h[:, :n], 'generation_field': h[:, n:],
            'reference_xyz_mm': reference_xyz, 'reference_field': hb[:, :n],
            'reference_generation_field': hb[:, n:], 'source_xyz_mm': sources.dictionary_xyz_mm,
            'generation_xyz_mm': sources.generation_xyz_mm, 'source_weights': weights,
            'generation_weights': sources.generation_weights, 'scores': nominal, 'noise_model': noise_description})
    # After the last call of a plugin: its describe(), the checks of the end, and its entries of the record.
    extensions = plugins.finish() if plugin is not None or metrics is not None else None
    return {'schema': PLUGIN_SCHEMA if extensions else SCHEMA, 'status': 'completed', 'request': request, 'forward_mode': mode,
        'nominal': nominal, 'projection_max_mm': projection_max, 'evaluated_xyz_mm': projected.tolist(),
        'trials': trials, 'provenance': {**data['_admission'], 'head_count': 1, 'bank_sha256': pointer['sha256'],
            **({'head': {'head_id': head_id, **qa['head']['head_package'], 'table_id': qa['head']['scalp_node_table']['table_id'],
                         'protocol': 'cross-head: package sources, mapped standard64 reference, default conductivities'}} if head_id else {}),
            'surface_point_rule': 'bank_vertex_mask; new points require all three projected face vertices; fixed standard64 reference exempt',
            'source_count': n, 'generation_count': len(data['generation_xyz_mm']), 'candidate_count': len(bank_xyz), 'noise_repetitions': 16,
            'noise_model': noise_description if noise_description is not None
            else plugin.description if plugin is not None else noise_models.describe(model),
            'nominal_reference_snr_db': noise_models.REFERENCE_SNR_DB,
            **({'model_mismatch': mismatch} if mismatch else {}),
            'source_prior': 'frozen_area_weights' if prior is None else 'data_prior_region_gains_on_area_weights',
            **({'data_prior': prior_model.describe(prior)} if prior is not None else {}), 'estimator_training': 'known_prior_LMMSE',
            'reference_perturbed': False, 'regional_boundary_requalified': False,
            # Recorded by the package builder from the mesh bytes; a package without it is not claimed independent.
            'independent_head_validation': bool(head_id) and qa['head']['head_package']['mapping']['same_subject_as_ernie'] is False,
            'paired_localization_noise': True, 'thread_limit': 1, 'seed': request['seed'],
            'code_sha256': code_identity.digest(data_files.plain(root), worker), 'numpy': np.__version__,
            'python': sys.version, **({'extensions': extensions} if extensions else {})},
        **({'robustness': robustness} if robustness else {}),
        **({'extension_metrics': metrics} if metrics else {}),
        'native_qa': qa, 'elapsed_seconds': time.perf_counter() - started}


def main(worker=WORKER, plugins=None, events=None):
    """The request on stdin, JSON lines of progress, then the result or an error. ``worker`` and ``plugins`` are
    ``evaluate``'s; a plugin's failure (``reason``, plan 0006 slice 7) adds its ``code`` to the error. ``events``: the
    stream the lines go to (``None``: standard output; the worker that runs plugins gives a descriptor of its own)."""
    def emit(x): print(json.dumps(x, ensure_ascii=False, allow_nan=False), file=events, flush=True)
    try:
        body = sys.stdin.read(65537)
        if len(body) > 65536: raise ValueError('Request too large')
        with threadpool_limits(limits=1):
            result = evaluate(json.loads(body), data_files.from_environment(ROOT),
                              progress=lambda p, message: emit({'type': 'progress', 'progress': p, 'message': message}),
                              worker=worker, plugins=plugins)
        emit({'type': 'result', 'result': result})
        return 0
    except MappedLayoutRefusal as e:
        emit({'type': 'error', 'message': str(e), 'mapped_geometry': e.geometry})
        return 1
    except Exception as e:
        reason = getattr(e, 'reason', None)
        emit({'type': 'error', 'message': str(e), **({'code': reason} if isinstance(reason, str) else {})})
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
