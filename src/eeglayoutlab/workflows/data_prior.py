"""The data prior on a scientific root (``eeg-data-prior/1``): its sources' regions, a prior's weights, the fit.

``atlas_groups`` reads the root's region atlas and checks it against the frozen bank; ``apply`` gives the dictionary
and generation-source weights of a request's prior on that atlas; ``channel_fields`` reads the bank and the
scalp-node table for the fields of the dictionary sources at cap positions; ``fit`` checks the covariance summaries
against the root's cap mapping, takes their common channels, fits the model there, chooses the shrinkage by
leave-one-out and puts the file together. The calculation is ``eeglayoutlab.core.models.data_prior``, which reads no
file and holds the scientific description: the model and its fit of one covariance, the form of a prior in a
request and its identifier.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

import numpy as np

from ..adapters import data_files, resources
from ..adapters.formats.eeg_recording import check_summary
from ..core.models.data_prior import (GAIN_BOUNDS, LENGTH_GRID_MM, REGIONS, Model, _quantiles, _restrict, _round,
                                      canonical, prior_id)

PRIOR_SCHEMA = 'eeg-data-prior/1'
ATLAS_PATH = 'webapp/public/models/ernie/source-roi.json'
# The resources this module reads (``adapters.resources``): they enter the code identity of every worker that imports it.
RESOURCES = (ATLAS_PATH,)
ATLAS_ID = 'dk40-six-roi-v1'
SHRINKAGE_GRID = (0., .25, .5, .75, 1.)
MINIMUM_CHANNELS = 16
CHANNEL_PRESENCE = .9


def atlas_groups(root, data):
    """Region index (REGIONS order) of every dictionary and generation source of the frozen bank."""
    atlas = json.loads(Path(resources.path(ATLAS_PATH, data_files.plain(root))).read_text())
    dictionary = np.asarray(atlas.get('dictionary_roi_indices'))
    generation = atlas.get('generation_sources', [])
    if atlas.get('definition_id') != ATLAS_ID or dictionary.shape != (len(data['source_xyz_mm']),) \
            or len(generation) != len(data['generation_xyz_mm']) or not set(np.unique(dictionary)) <= set(range(7)):
        raise ValueError('源区域图谱与前向库不一致')
    if not np.allclose([s['xyz_mm'] for s in generation], data['generation_xyz_mm'], rtol=0, atol=1e-6):
        raise ValueError('源区域图谱的生成源坐标与前向库不一致')
    # Atlas indices: 0 unassigned, 1..6 the ROIs; REGIONS puts 'other' last.
    dictionary_group = np.where(dictionary == 0, 6, dictionary - 1)
    generation_group = np.array([6 if s['roi_id'] is None else REGIONS.index(s['roi_id']) for s in generation])
    return dictionary_group, generation_group


def apply(root, data, value, weights=None, generation_weights=None):
    """Prior-weighted dictionary and generation-source weights for a validated request value."""
    value = canonical(value)
    dictionary_group, generation_group = atlas_groups(root, data)
    gains = np.asarray(value['region_gain'])
    weights = data['source_area_weights'] if weights is None else weights
    generation_weights = data['generation_area_weights'] if generation_weights is None else generation_weights
    return np.asarray(weights) * gains[dictionary_group], np.asarray(generation_weights) * gains[generation_group]


def channel_fields(root, xyz_mm):
    """Dictionary-source fields at cap positions; channels off the scalp-node table are reported, not used."""
    from ..forward import scalp_node_table
    from ..forward.bank import load_bank
    from ..forward.layout_fields import ernie_scalp
    from ..forward.head_package import supporting_rows
    if not scalp_node_table.available(root):
        raise ValueError('拟合数据先验需要预计算头皮节点表，本安装没有。')
    data, pointer, _ = load_bank(root, candidate_fields=False)
    vertices, faces, _ = ernie_scalp(root, data)
    table = scalp_node_table.load(root)
    projection = scalp_node_table.project(vertices, faces, np.asarray(xyz_mm, dtype=float))
    w = projection['barycentric_weights']
    rows = supporting_rows(projection['vertex_rows'], w)
    inside = np.isin(rows, table.vertex_indices).all(axis=1)
    n = int(data['dictionary_source_count'])
    field = table.superpose(rows[inside], w[inside])[:, :n]
    return data, pointer, table, field, inside, projection['distances_mm']


def fit(summaries, root, progress=lambda *a: None):
    """eeg-data-prior/1 from one or more covariance summaries of one band (channels present in 90% of them)."""
    if not summaries:
        raise ValueError('至少需要一个协方差摘要')
    for summary in summaries:
        check_summary(summary, data_files.plain(root))  # the cap mapping is a file of the code tree
    bands = {tuple(s['processing']['band_hz']) for s in summaries}
    if len(bands) != 1:
        raise ValueError('所有摘要须使用同一频带')
    # A channel excluded as bad in a few recordings should not be lost for all of them: keep channels
    # present in at least CHANNEL_PRESENCE of the summaries and leave out the summaries missing one.
    counts, order, position = Counter(), [], {}
    for s in summaries:
        for name, point in zip(s['channels'], s['xyz_mm']):
            counts[name] += 1
            if name not in position:
                order.append(name)
                position[name] = point
    shared = [n for n in order if counts[n] >= CHANNEL_PRESENCE * len(summaries)]
    excluded = [s['label'] for s in summaries if not all(n in s['channels'] for n in shared)]
    summaries = [s for s in summaries if all(n in s['channels'] for n in shared)]
    if not summaries:
        # Every channel can be in 90% of the summaries while each summary misses a different one.
        raise ValueError(f'没有一份摘要包含全部{len(shared)}个共同通道，请去掉缺通道较多的摘要后重试')
    if len(shared) < MINIMUM_CHANNELS:
        raise ValueError(f'各摘要共同的通道少于{MINIMUM_CHANNELS}个（{len(shared)}个）')
    xyz = np.array([position[n] for n in shared])
    progress(.1, '读取头皮节点表，计算记录通道处的前向场')
    data, pointer, table, field, inside, distances = channel_fields(root, xyz)
    names = [n for n, keep in zip(shared, inside) if keep]
    outside = [n for n, keep in zip(shared, inside) if not keep]
    if len(names) < MINIMUM_CHANNELS:
        raise ValueError(f'共同且位于头皮节点表内的通道少于{MINIMUM_CHANNELS}个（{len(names)}个）')
    dictionary_group, _ = atlas_groups(root, data)
    model = Model(field, xyz[inside], data['source_area_weights'], dictionary_group)
    normalized = [c / np.trace(c) for c in (_restrict(s, names) for s in summaries)]
    progress(.3, '拟合区域源功率与噪声结构')
    pooled = model.fit(np.mean(normalized, axis=0))
    per_summary = []
    for k, (s, c) in enumerate(zip(summaries, normalized)):
        progress(.3 + .3 * k / len(summaries), f'逐个摘要拟合 {k + 1}/{len(summaries)}')
        try:
            one = model.fit(c)
        except ValueError as error:
            per_summary.append({'label': s['label'], 'error': str(error)})
            continue
        per_summary.append({'label': s['label'], 'region_gain': [_round(g, 4) for g in one['gains']], 'rho': one['rho'],
                            'length_mm': one['length_mm'], 'relative_residual': _round(one['residual']),
                            'uniform_relative_residual': _round(one['uniform']['residual']),
                            'snr_db': None if one['snr_db'] is None else _round(one['snr_db'], 4)})
    held_out, shrinkage = None, 1.
    if len(summaries) >= 3:
        residuals = np.zeros((len(SHRINKAGE_GRID), len(summaries)))
        for k, c in enumerate(normalized):
            progress(.6 + .35 * k / len(summaries), f'留出检验 {k + 1}/{len(summaries)}')
            train = model.fit(np.mean([x for i, x in enumerate(normalized) if i != k], axis=0))
            for j, t in enumerate(SHRINKAGE_GRID):
                length = train['length_mm'] if t > 0 else train['uniform']['length_mm']
                residuals[j, k] = model.held_out_residual(c, 1 + t * (train['gains'] - 1), length)
        best = int(np.argmin(residuals.mean(axis=1)))
        shrinkage = SHRINKAGE_GRID[best]
        held_out = {'summaries': len(summaries), 'shrinkage_grid': list(SHRINKAGE_GRID),
                    'mean_relative_residual': [_round(v) for v in residuals.mean(axis=1)],
                    'selected_shrinkage': shrinkage,
                    'prior_relative_residual_median': _round(np.median(residuals[best])),
                    'uniform_relative_residual_median': _round(np.median(residuals[0])),
                    'prior_better_count': int(np.sum(residuals[best] < residuals[0] - 1e-12)),
                    'refit_on_held_out': 'region pattern and L fixed; signal scale, correlated and per-channel noise refitted'}
    noise_fit = pooled if shrinkage > 0 else pooled['uniform']
    gains = 1 + shrinkage * (pooled['gains'] - 1)
    request = canonical({'region_gain': [_round(g, 4) for g in gains], 'rho': noise_fit['rho'], 'length_mm': noise_fit['length_mm']})
    uniform = pooled['uniform']
    mean = np.mean(normalized, axis=0)
    fitted, channel, residual = model.refit(mean, np.array(request['region_gain']), request['length_mm'])
    uniform_model = model.refit(mean, np.ones(len(REGIONS)), uniform['length_mm'])[0]
    share = channel * np.diag(model.centring) / np.diag(fitted)
    sd = np.sqrt(np.maximum(channel, 0))
    progress(.97, '写出数据先验')
    return {
        'schema': PRIOR_SCHEMA, 'id': prior_id(request), 'request': request, 'regions': list(REGIONS), 'atlas': ATLAS_ID,
        'fit': {'relative_residual': _round(residual), 'regional_relative_residual': _round(pooled['residual']),
                'uniform_relative_residual': _round(uniform['residual']),
                'uniform_noise': {'rho': uniform['rho'], 'length_mm': uniform['length_mm']},
                'data_snr_db': None if pooled['snr_db'] is None else _round(pooled['snr_db'], 4),
                'channel_noise': {'variance_share': _quantiles(share),
                                  'sd_ratio_to_median': _quantiles(sd / np.median(sd)) if np.median(sd) > 0 else None},
                'fitted_region_gain': [_round(g, 4) for g in pooled['gains']], 'shrinkage': shrinkage,
                'cross_validated': held_out is not None,
                'gain_bounds_relative_to_area_prior_scale': list(GAIN_BOUNDS), 'held_out': held_out, 'per_summary': per_summary},
        'channels': names, 'channels_outside_table': outside, 'summaries_excluded': excluded,
        'channel_rule': f'channels present in at least {CHANNEL_PRESENCE:.0%} of the summaries; summaries missing one are left out',
        'projection_distance_mm_max': _round(float(np.max(distances[inside]))),
        'inputs': [{'label': s['label'], 'file': s['source']['file'], 'sha256': s['source']['sha256'], 'channels': len(s['channels']),
                    'epochs_used': s['epochs']['used'],
                    **({'recording_sha256': s['source']['recording_sha256']} if 'recording_sha256' in s['source'] else {})}
                   for s in summaries],
        'band_hz': list(bands.pop()),
        'channel_model': {'description': 'trace-normalised average-reference model covariances at `channels`',
                          'data_prior': [[_round(v) for v in row] for row in fitted / np.trace(fitted)],
                          'area_prior': [[_round(v) for v in row] for row in uniform_model / np.trace(uniform_model)]},
        'provenance': {'bank_sha256': pointer['sha256'], 'scalp_node_table': table.table_id, 'region_definition': ATLAS_ID,
                       'length_grid_mm': list(LENGTH_GRID_MM), 'norm': 'Frobenius, trace-normalised average-reference covariance'},
    }


__all__ = ['PRIOR_SCHEMA', 'atlas_groups', 'apply', 'fit']
