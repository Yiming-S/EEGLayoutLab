"""Which evaluated layouts may be compared, and on what (``webapp/lib/pareto.ts``).

The rules of a comparison, apart from its mathematics (``decision.ranking``):

- the objectives, their directions and units (``PARETO_OBJECTIVES``), and standard64's own values
  (``PARETO_REFERENCE``, ``is_standard64_reference``): the reference is drawn but never ranked;
- the group a record is compared in (``comparison_group``): only current, completed results scored under one noise
  model, conductivity scenario, head and data prior are the same quantity; a plugin noise model also by the
  ``identity_sha256`` of its code (plan 0006, P13; ``noise_identity``, which the command line's report adds to its
  condition too), so records under different plugin code never share a group;
- the searches that differ only in their seed index, which are one alternative (``seed_group``, ``seed_index_of``,
  ``aggregate_seeds``);
- the objectives a comparison may name and the items that have a finite value for each of them
  (``chosen_objectives``, ``complete_items``): an item without one is left out, never scored as zero.

Pure Python floats, V8 TimSort (``compat/jssort.py``) and ``schemas/jsjson`` only, as the interface computes them.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from ...compat.jssort import array_sort
from ...schemas import jsjson

__all__ = [
    'PARETO_OBJECTIVES', 'DEFAULT_OBJECTIVES', 'OBJECTIVE_IDS', 'PARETO_REFERENCE', 'is_finite_number', 'score_head',
    'comparison_group', 'plugin_identity_sha256', 'noise_identity', 'is_standard64_reference', 'seed_group',
    'seed_index_of', 'aggregate_seeds', 'chosen_objectives', 'complete_items',
]

PARETO_OBJECTIVES: tuple[dict[str, str], ...] = (
    {'id': 'field', 'label': '重建保留率', 'direction': 'max', 'unit': 'ratio'},
    {'id': 'sensitivity', 'label': '幅度保留率', 'direction': 'max', 'unit': 'ratio'},
    {'id': 'localization', 'label': '相对定位评分', 'direction': 'max', 'unit': 'ratio'},
    {'id': 'p90', 'label': '定位误差P90', 'direction': 'min', 'unit': 'mm'},
    {'id': 'area', 'label': '电极贴片总面积', 'direction': 'min', 'unit': 'cm2'},
    {'id': 'electrode_count', 'label': '电极数', 'direction': 'min', 'unit': 'count'},
    {'id': 'dropout', 'label': '随机脱落4个电极后的重建保留率', 'direction': 'max', 'unit': 'ratio'},
    {'id': 'dropout_eighth', 'label': '随机脱落1/8电极（向上取整）后的重建保留率', 'direction': 'max', 'unit': 'ratio'},
    {'id': 'impedance', 'label': '电极噪声不均（对数标准差1.0）后的重建保留率', 'direction': 'max', 'unit': 'ratio'},
    {'id': 'replacement', 'label': '重新佩戴10 mm后的重建保留率（沿用原重建器）', 'direction': 'max', 'unit': 'ratio'},
)

DEFAULT_OBJECTIVES: tuple[str, ...] = ('field', 'sensitivity', 'localization')
_OBJECTIVE_BY_ID: dict[str, dict[str, str]] = {obj['id']: obj for obj in PARETO_OBJECTIVES}
OBJECTIVE_IDS: tuple[str, ...] = tuple(obj['id'] for obj in PARETO_OBJECTIVES)
# standard64's own values: every relative score is relative to standard64 in the same condition.
PARETO_REFERENCE: dict[str, int] = {'field': 1, 'sensitivity': 1, 'localization': 1, 'electrode_count': 64}


def is_finite_number(value: Any) -> bool:
    return jsjson.is_number(value) and math.isfinite(float(value))


def score_head(request: dict[str, Any], condition: dict[str, Any]) -> Any:
    design_heads = request.get('design_head_ids')
    if design_heads:
        return ' + '.join(design_heads)
    return condition.get('head_id') or request.get('head_id')


def plugin_identity_sha256(record: dict[str, Any], noise: dict[str, Any]) -> Any:
    """``pluginIdentitySha256(record, noise)``: the ``identity_sha256`` a record keeps for its noise plugin (its
    ``extensions`` member, ``"noise_models:<id>"``), or ``None``: for an ``id`` that is not a string, an entry that
    is not an object, or an identity that is not a string, as ``webapp/lib/pareto.ts`` reads them."""
    extensions, name = record.get('extensions'), noise.get('id')
    entry = extensions.get(f'noise_models:{name}') if isinstance(extensions, dict) and isinstance(name, str) else None
    value = entry.get('identity_sha256') if isinstance(entry, dict) else None
    return value if isinstance(value, str) else None


def noise_identity(noise: Any, extensions: Any) -> dict[str, Any]:
    """The member a noise model adds to the condition a result is compared in (plan 0006, P13), after ``noise``:
    ``{'noise_identity_sha256': <the identity_sha256 of its code, or None>}`` for a noise model of the kind ``plugin``,
    else ``{}``, so a built-in model's condition keeps its text. ``extensions`` is where the result keeps its plugins'
    identities, ``"noise_models:<id>"`` each with its ``identity_sha256``: a library row's ``extensions``
    (``comparison_group``) or a result's ``provenance.extensions`` (``core.pareto``, the command line's report and
    ``api.rank_results``), read by ``plugin_identity_sha256``. One rule for the library, the report and the interface:
    results under different plugin code are never compared, and one whose identity is ``None`` only with others
    whose identity is ``None``."""
    if not (isinstance(noise, dict) and noise.get('kind') == 'plugin'):
        return {}
    return {'noise_identity_sha256': plugin_identity_sha256({'extensions': extensions}, noise)}


def comparison_group(record: dict[str, Any]) -> Any:
    """``comparisonGroup(record)`` from ``webapp/lib/pareto.ts``."""
    ds = record.get('dataset_id')
    current = ds in ('design_evaluation', 'strict_area') or (ds == 'cache' and bool(record.get('compatible')))
    if not current or record.get('status') != 'completed':
        return None
    req = record.get('request') if isinstance(record.get('request'), dict) else {}
    cond = record.get('evaluation_condition') if isinstance(record.get('evaluation_condition'), dict) else {}
    noise = req.get('noise_model') if req.get('noise_model') is not None else cond.get('noise_model')
    prior = req.get('data_prior') if req.get('data_prior') is not None else cond.get('data_prior')
    group: dict[str, Any] = {'noise': noise if noise is not None else None}
    # Plan 0006 (P13): a plugin noise model groups by the identity of its code too, so records computed under
    # different plugin code never share a group. Other groups keep their text.
    group.update(noise_identity(noise, record.get('extensions')))
    group.update({
        'scenario': cond.get('conductivity_scenario') if cond.get('conductivity_scenario') is not None else None,
        # Plan 0005 slice 15: a search on another head groups with the evaluations on that head.
        'head': score_head(req, cond),
    })
    if prior:
        group['prior'] = prior
    return jsjson.stringify(group)


def is_standard64_reference(values: dict[str, Any]) -> bool:
    """``isStandard64Reference(values)``: 64 electrodes with field and sensitivity retention 1 (within ``1e-9``)."""
    count, field, sensitivity = values.get('electrode_count'), values.get('field'), values.get('sensitivity')
    return (is_finite_number(count) and is_finite_number(field) and is_finite_number(sensitivity) and float(count) == 64
            and abs(float(field) - 1) <= 1e-9 and abs(float(sensitivity) - 1) <= 1e-9)


def seed_group(record: dict[str, Any]) -> str | None:
    """``seedGroup(record)``: a radius record's request without ``seed_index`` as ``JSON.stringify`` text, else
    ``None``."""
    request = record.get('request') if isinstance(record, dict) else None
    if record.get('dataset_id') != 'cache' or not isinstance(request, dict):
        return None
    return jsjson.stringify({key: value for key, value in request.items() if key != 'seed_index'})


def seed_index_of(record: dict[str, Any]) -> int:
    """``seedIndexOf(record)``: the request's ``seed_index`` when an integer 1 to 9, else 0."""
    request = record.get('request') if isinstance(record, dict) else None
    seed = request.get('seed_index') if isinstance(request, dict) else None
    if jsjson.is_integer(seed) and 1 <= jsjson.to_number(seed) <= 9:
        return int(jsjson.to_number(seed))
    return 0


def aggregate_seeds(entries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """``aggregateSeeds(entries)``: ``[{item, values, group, seed}]`` merged into ``[{items, seeds, values, ranges}]``,
    one per group in order of first appearance; a ``None`` group, or a seed its group already holds, stays alone.
    Each objective is the mean of the members (summed in seed order with ``+``, never ``fsum``) and its
    ``[min, max]``, or ``None`` without a range when a member lacks it."""
    buckets: list[list[dict[str, Any]]] = []
    by_group: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        group = entry.get('group')
        bucket = None if group is None else by_group.get(group)
        if bucket is not None and not any(member['seed'] == entry['seed'] for member in bucket):
            bucket.append(entry)
            continue
        created = [entry]
        buckets.append(created)
        if group is not None and bucket is None:
            by_group[group] = created
    out: list[dict[str, Any]] = []
    for bucket in buckets:
        members = array_sort(list(bucket), lambda a, b: float(a['seed'] - b['seed']))
        values: dict[str, Any] = {}
        ranges: dict[str, list[float]] = {}
        for oid in OBJECTIVE_IDS:
            numbers = [(member.get('values') or {}).get(oid) for member in members]
            if not all(is_finite_number(number) for number in numbers):
                values[oid] = None
                continue
            listed = [float(number) for number in numbers]
            total = listed[0]
            for number in listed[1:]:
                total = total + number
            values[oid] = total / len(listed)
            ranges[oid] = [min(listed), max(listed)]
        out.append({'items': [member['item'] for member in members], 'seeds': [member['seed'] for member in members],
                    'values': values, 'ranges': ranges})
    return out


def chosen_objectives(objectives: Sequence[str]) -> list[dict[str, str]]:
    """The catalog entries of a comparison's objectives, in the order given: at least one, each known and named
    once, else ``ValueError``."""
    if not objectives or len(set(objectives)) != len(objectives) or any(oid not in _OBJECTIVE_BY_ID for oid in objectives):
        raise ValueError('请选择不重复的比较目标')
    return [dict(_OBJECTIVE_BY_ID[oid]) for oid in objectives]


def complete_items(items: Sequence[dict[str, Any]], objectives: Sequence[str]) -> tuple[list[dict[str, Any]], list[Any]]:
    """``items`` (``{item, values}``) split into those with a finite value for every objective, in order, and the
    ``item`` of each of the others."""
    complete_indices = [
        idx for idx, entry in enumerate(items)
        if all(is_finite_number((entry.get('values') or {}).get(oid)) for oid in objectives)
    ]
    complete_set = set(complete_indices)
    complete = [items[idx] for idx in complete_indices]
    excluded = [items[idx]['item'] for idx in range(len(items)) if idx not in complete_set]
    return complete, excluded
