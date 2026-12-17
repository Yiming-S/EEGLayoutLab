"""Pareto comparison of saved runs: objective values read from records, and the command line's report
(``webapp/lib/pareto.ts`` and the ``pareto`` command of ``webapp/scripts/eeglayoutlab.mjs``, phase 3 slice 11).

Three layers. The mathematics (dominance, fronts, row order) is ``core.decision.ranking``; the rules of a comparison
(objectives, comparison groups, the standard64 reference, seed runs, complete items) are
``core.decision.eligibility``; this module reads the objective values out of a record or a run file
(``robustness_summary_from_block``, ``summary_objectives``, ``run_objectives``) and writes the report
(``pareto_cli_report``). The names the first two layers define are imported from ``core.decision``, where they are
defined; ``__all__`` lists this module's own (plan 0007, slice 6).

Pure Python floats, V8 TimSort (``compat/jssort.py``) and ``schemas/jsjson`` only (no ``numpy``, no stdlib ``json``,
no ``pydantic``).

Plan 0005 slice 12 mirrors the objectives ``electrode_count`` and ``dropout_eighth``, ``PARETO_REFERENCE``,
``is_standard64_reference``, ``seed_group``, ``seed_index_of`` and ``aggregate_seeds`` of ``lib/pareto.ts``. The CLI
report departs from the frozen Node CLI only with new inputs (K2): a run's electrode count is known (Node's is
``null``), and search runs that differ only in their seed index are merged into one row. Without seed runs and
without the ``electrode_count`` objective it is Node's report byte for byte. A plugin noise model, which Node never
had, adds the identity of its code to the condition (``noise_identity``, plan 0006, P13).
"""
from __future__ import annotations

from typing import Any, Sequence

from ..schemas import jsjson
from .decision import (DEFAULT_OBJECTIVES, OBJECTIVE_IDS, PARETO_OBJECTIVES, PARETO_REFERENCE, aggregate_seeds,
                       comparison_group, dominates, eligibility, is_finite_number as _finite, is_standard64_reference,
                       pareto_analysis, pareto_ranks, score_head as _score_head, seed_group, seed_index_of)

__all__ = [
    'PARETO_SCHEMA', 'RUN_SCHEMAS', 'robustness_summary_from_block', 'summary_objectives', 'run_objectives',
    'pareto_cli_report',
]

PARETO_SCHEMA = 'eeglayoutlab-cli-pareto/1'
# The versions of a run file read: ``/1``, from before 0.4.0, and ``/2`` (``cli.science.RUN_SCHEMAS``; phase 4, slice 14).
RUN_SCHEMAS = ('eeglayoutlab-cli-run/1', 'eeglayoutlab-cli-run/2')


def _index_of_number(levels: Any, wanted: float) -> int:
    if not isinstance(levels, list):
        return -1
    for idx, item in enumerate(levels):
        if jsjson.is_number(item) and float(item) == wanted:
            return idx
    return -1


def _level(levels: Any, values: Any, wanted: float) -> Optional_float:
    idx = _index_of_number(levels, wanted)
    if idx < 0 or not isinstance(values, list) or idx >= len(values):
        return None
    val = values[idx]
    return None if val is None else val


Optional_float = Any


def _nullish_median(entry: Any) -> Any:
    if not isinstance(entry, dict):
        return None
    med = entry.get('median')
    return None if med is None else med


def robustness_summary_from_block(block: Any) -> dict[str, Any]:
    """Pure-dict port of ``robustnessSummary`` (``webapp/contracts/scientific-options.mjs``) without Pydantic."""
    if not isinstance(block, dict):
        return {'dropout': {'removed': [], 'candidate': [], 'reference': []},
                'impedance': {'log_sd': [], 'candidate': [], 'reference': []},
                'replacement': None}
    rep_block = block.get('replacement')
    replacement: Any = None
    if isinstance(rep_block, dict) and rep_block.get('status') == 'completed':
        levels = rep_block.get('levels') or []
        replacement = {
            'rms_mm': [lvl.get('rms_mm') if isinstance(lvl, dict) else None for lvl in levels],
            'fixed': {
                'candidate': [
                    _nullish_median((lvl.get('candidate') or {}).get('fixed_estimator'))
                    if isinstance(lvl, dict) and isinstance(lvl.get('candidate'), dict) else None
                    for lvl in levels
                ],
                'reference': [
                    _nullish_median((lvl.get('reference') or {}).get('fixed_estimator'))
                    if isinstance(lvl, dict) and isinstance(lvl.get('reference'), dict) else None
                    for lvl in levels
                ],
            },
            'redigitized': {
                'candidate': [
                    _nullish_median((lvl.get('candidate') or {}).get('redigitized'))
                    if isinstance(lvl, dict) and isinstance(lvl.get('candidate'), dict) else None
                    for lvl in levels
                ],
                'reference': [
                    _nullish_median((lvl.get('reference') or {}).get('redigitized'))
                    if isinstance(lvl, dict) and isinstance(lvl.get('reference'), dict) else None
                    for lvl in levels
                ],
            },
        }
    dropout_block = block.get('dropout')
    dropout_levels = dropout_block.get('random') if isinstance(dropout_block, dict) and isinstance(dropout_block.get('random'), list) else []
    impedance_levels = block.get('impedance') if isinstance(block.get('impedance'), list) else []
    out: dict[str, Any] = {}
    if 'protocol' in block:
        out['protocol'] = block['protocol']
    out['dropout'] = {
        'removed': [lvl.get('removed') if isinstance(lvl, dict) else None for lvl in dropout_levels],
        'candidate': [_nullish_median(lvl.get('candidate')) if isinstance(lvl, dict) else None for lvl in dropout_levels],
        'reference': [_nullish_median(lvl.get('reference')) if isinstance(lvl, dict) else None for lvl in dropout_levels],
    }
    out['impedance'] = {
        'log_sd': [lvl.get('log_sd') if isinstance(lvl, dict) else None for lvl in impedance_levels],
        'candidate': [_nullish_median(lvl.get('candidate')) if isinstance(lvl, dict) else None for lvl in impedance_levels],
        'reference': [_nullish_median(lvl.get('reference')) if isinstance(lvl, dict) else None for lvl in impedance_levels],
    }
    out['replacement'] = replacement
    return out


def _first_level(values: Any) -> Any:
    """``values?.[0] ?? null`` for a list of levels."""
    if not isinstance(values, list) or not values:
        return None
    return None if values[0] is None else values[0]


def summary_objectives(record: dict[str, Any]) -> dict[str, Any]:
    """``summaryObjectives(record)`` from ``webapp/lib/pareto.ts``; ``record['electrode_count']`` is the caller's."""
    m = record.get('metrics') if isinstance(record, dict) else None
    m_dict = m if isinstance(m, dict) else {}
    geom = record.get('geometry') if isinstance(record, dict) else None
    g_dict = geom if isinstance(geom, dict) else {}
    robust = record.get('robustness') if isinstance(record, dict) else None
    r_dict = robust if isinstance(robust, dict) else {}
    dropout = r_dict.get('dropout') if isinstance(r_dict.get('dropout'), dict) else {}
    impedance = r_dict.get('impedance') if isinstance(r_dict.get('impedance'), dict) else {}
    replacement = r_dict.get('replacement') if isinstance(r_dict.get('replacement'), dict) else {}
    fixed_rep = replacement.get('fixed') if isinstance(replacement.get('fixed'), dict) else {}
    count = record.get('electrode_count') if isinstance(record, dict) else None
    return {
        'field': m_dict.get('field_relative') if m_dict.get('field_relative') is not None else None,
        'sensitivity': m_dict.get('sensitivity_tail') if m_dict.get('sensitivity_tail') is not None else None,
        'localization': m_dict.get('localization_relative') if m_dict.get('localization_relative') is not None else None,
        'p90': m_dict.get('p90_mm') if m_dict.get('p90_mm') is not None else None,
        'area': g_dict.get('union_area_cm2') if g_dict.get('union_area_cm2') is not None else None,
        'dropout': _level(dropout.get('removed'), dropout.get('candidate'), 4.0),
        'impedance': _level(impedance.get('log_sd'), impedance.get('candidate'), 1.0),
        'replacement': _level(replacement.get('rms_mm'), fixed_rep.get('candidate'), 10.0),
        'electrode_count': count if _finite(count) else None,
        'dropout_eighth': (_first_level(dropout.get('candidate')) if r_dict.get('protocol') == 'standard/2'
                           else _level(dropout.get('removed'), dropout.get('candidate'), 8.0)),
    }


def _plugin_identities(result: dict[str, Any]) -> Any:
    """Where a result keeps the identities of its plugins: ``provenance.extensions`` (``None`` without it)."""
    provenance = result.get('provenance')
    return provenance.get('extensions') if isinstance(provenance, dict) else None


def _condition(request: dict[str, Any], result: dict[str, Any], scenario: Any) -> dict[str, Any]:
    """The condition a run is ranked in: its noise model, for a plugin noise model the ``identity_sha256`` of its code
    (``noise_identity``: the rule of ``comparison_group``, plan 0006, P13), the conductivity scenario, the head and
    the data prior. A built-in noise model's condition is Node's."""
    noise = request.get('noise_model') if request.get('noise_model') is not None else None
    return {
        'noise': noise,
        **eligibility.noise_identity(noise, _plugin_identities(result)),
        'scenario': scenario,
        'head': _score_head(request, {}),
        'prior': request.get('data_prior') if request.get('data_prior') is not None else None,
    }


def run_objectives(path: str, run: Any) -> dict[str, Any]:
    """``runObjectives(path)`` from ``webapp/scripts/eeglayoutlab.mjs``, with two Python-only members (plan 0005 slice
    12): the values carry the run's ``electrode_count`` (Node's is ``null``), and the item its ``group``
    (``seed_group`` of a search run, else ``None``) and ``seed`` (a search run's seed index, else 0). A search run's
    condition names its ``head_id`` (slice 15), so a search on another head ranks with evaluations on that head and
    never with Ernie's runs. The condition of a run under a plugin noise model names the identity of the plugin's
    code after ``noise`` (``_condition``), so runs under different plugin code are never ranked together."""
    if not isinstance(run, dict) or run.get('schema') not in RUN_SCHEMAS or not run.get('result'):
        raise ValueError(f'{path} is not an evaluate or search result of this tool')
    request = run.get('request') if isinstance(run.get('request'), dict) else {}
    result = run.get('result') if isinstance(run.get('result'), dict) else {}
    service = run.get('service')
    if service == 'design-evaluation':
        if request.get('action') != 'evaluate':
            raise ValueError(f'{path}: perturbation runs have no single nominal score')
        design = request.get('design') if isinstance(request.get('design'), dict) else {}
        rob_raw = result.get('robustness')
        points = design.get('xyz_mm')
        return {
            'name': design.get('name'),
            'condition': _condition(request, result, request.get('conductivity_scenario')
                                    if request.get('conductivity_scenario') is not None else None),
            'values': summary_objectives({
                'metrics': result.get('nominal'),
                'geometry': None,
                'robustness': robustness_summary_from_block(rob_raw) if rob_raw else None,
                'electrode_count': len(points) if isinstance(points, list) else None,
            }),
            'group': None,
            'seed': 0,
        }
    if service == 'radius-search':
        if result.get('status') != 'completed':
            raise ValueError(f'{path}: the search found no layout')
        reg_s = jsjson.number_to_string(request['region_count'])
        rad_s = jsjson.number_to_string(request['radius_mm'])
        return {
            'name': f"search {reg_s} regions, {rad_s} mm, {request.get('mode')}",
            'condition': _condition(request, result, None),
            'values': summary_objectives({
                'metrics': result.get('metrics'),
                'geometry': result.get('geometry'),
                'electrode_count': request.get('electrode_count') or 64,
            }),
            'group': seed_group({'dataset_id': 'cache', 'request': request}),
            'seed': seed_index_of({'request': request}),
        }
    raise ValueError(f'{path}: unknown service {service}')


def _row_name(aggregate: dict[str, Any]) -> str:
    """Node's name for one run (with ``, seed index <n>`` for a lone run at another index), or the base name and the
    seeds of a merged search (``, seeds 0, 1, 2``)."""
    name, seeds = aggregate['items'][0]['name'], aggregate['seeds']
    if len(seeds) > 1:
        return f"{name}, seeds {', '.join(str(seed) for seed in seeds)}"
    return f'{name}, seed index {seeds[0]}' if seeds[0] else name


def _merged(aggregate: dict[str, Any]) -> dict[str, Any]:
    """The members a merged row adds: its seeds and files in seed order."""
    if len(aggregate['items']) < 2:
        return {}
    return {'seeds': list(aggregate['seeds']), 'files': [item['file'] for item in aggregate['items']]}


def pareto_cli_report(file_runs: Sequence[tuple[str, Any]], objectives_list: str | None = None) -> dict[str, Any]:
    """``pareto(files, list)`` from ``webapp/scripts/eeglayoutlab.mjs``. Plan 0005 slice 12: the items are merged by
    ``aggregate_seeds`` after the condition check; a merged row is named with its seeds and lists ``seeds``,
    ``files`` and the ``ranges`` of the chosen objectives after its values (an excluded one ``seeds`` and ``files``).
    Without seed runs every row is Node's. Runs under one plugin noise model with different code (another
    ``identity_sha256``, or none beside one) are runs of different conditions, refused with the same message."""
    objectives = (
        [jsjson.js_trim(v) for v in objectives_list.split(',')]
        if objectives_list
        else list(DEFAULT_OBJECTIVES)
    )
    unknown = [oid for oid in objectives if oid not in OBJECTIVE_IDS]
    if unknown:
        raise ValueError(f"unknown objective {', '.join(unknown)}")
    items = [{'file': path, **run_objectives(path, raw)} for path, raw in file_runs]
    if len({jsjson.stringify(item['condition']) for item in items}) > 1:
        raise ValueError(
            'the results use different noise models, data priors, conductivity scenarios or heads; '
            'compare one condition at a time'
        )
    aggregates = aggregate_seeds([{'item': item, 'values': item['values'], 'group': item['group'], 'seed': item['seed']}
                                  for item in items])
    analysis = pareto_analysis(
        [{'item': aggregate, 'values': aggregate['values']} for aggregate in aggregates],
        objectives,
    )
    chosen = analysis['objectives']
    return {
        'schema': PARETO_SCHEMA,
        'objectives': [obj['id'] for obj in chosen],
        'directions': {obj['id']: obj['direction'] for obj in chosen},
        'condition': items[0]['condition'],
        'rows': [
            {
                'file': row['item']['items'][0]['file'],
                'name': _row_name(row['item']),
                'rank': row['rank'],
                'dominated_by': row['dominated_by'],
                'values': {obj['id']: row['values'][k] for k, obj in enumerate(chosen)},
                **({**_merged(row['item']), 'ranges': {obj['id']: list(row['item']['ranges'][obj['id']]) for obj in chosen}}
                   if len(row['item']['items']) > 1 else {}),
            }
            for row in analysis['rows']
        ],
        'excluded': [
            {
                'file': aggregate['items'][0]['file'],
                'name': _row_name(aggregate),
                'missing': [oid for oid in objectives if not _finite(aggregate['values'].get(oid))],
                **_merged(aggregate),
            }
            for aggregate in analysis['excluded']
        ],
    }
