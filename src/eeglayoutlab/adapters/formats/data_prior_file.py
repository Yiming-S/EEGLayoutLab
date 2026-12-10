"""The ``eeg-data-prior/1`` file and the prior a request carries (``normalizeDataPrior``, ``dataPriorFromFile`` of
``webapp/contracts/scientific-options.mjs`` and ``exportScenarioDataPriorJson`` of ``webapp/lib/fmri-prior.ts``).

``normalize_data_prior`` reads a prior as a request or a file gives it, with JavaScript's reading of what is absent
and of what is truthy: the value by the rule of a prior (``core.models.cortical_prior.checked_data_prior``, which
this module calls and does not repeat), then what the request may not name beside it;
``data_prior_from_file`` takes the prior out of a parsed file; ``export_scenario_data_prior_json`` writes the file
of a scenario or fMRI prior, byte for byte the interface's.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

from ...core.models.cortical_prior import DATA_PRIOR_REGIONS, checked_data_prior
from ...compat.jsvalues import UNDEFINED, js_truthy
from ...schemas import jsjson

__all__ = ['DATA_PRIOR_SCHEMA', 'normalize_data_prior', 'data_prior_from_file', 'export_scenario_data_prior_json']

DATA_PRIOR_SCHEMA = 'eeg-data-prior/1'


def normalize_data_prior(
    value: Any,
    *,
    noise_model: Any = None,
    head: Any = None,
) -> Optional[dict[str, Any]]:
    """Pure-Python port of ``normalizeDataPrior`` (``webapp/contracts/scientific-options.mjs``): no prior for
    ``None`` or an absent value; else the prior by its rule, and then the request's: a prior carries its noise
    structure and is defined on Ernie, so the request names neither a noise model nor another head (as JavaScript's
    truthiness reads them)."""
    if value is None or value is UNDEFINED:
        return None
    prior = checked_data_prior(value)
    if js_truthy(noise_model):
        raise ValueError('数据先验已包含噪声结构，不能同时选择噪声模型')
    if js_truthy(head):
        raise ValueError('数据先验只定义在Ernie头模上')
    return prior


def data_prior_from_file(document: Any) -> Optional[dict[str, Any]]:
    """Pure-Python port of ``dataPriorFromFile`` (``webapp/contracts/scientific-options.mjs``)."""
    if (
        not isinstance(document, Mapping)
        or document.get('schema') != DATA_PRIOR_SCHEMA
        or not isinstance(document.get('regions'), list)
        or jsjson.stringify(document['regions']) != jsjson.stringify(list(DATA_PRIOR_REGIONS))
        or not js_truthy(document.get('fit', UNDEFINED))
        or not isinstance(document.get('channels'), list)
    ):
        raise ValueError('不是eeg-data-prior/1数据先验文件')
    return normalize_data_prior(document.get('request', UNDEFINED))


def export_scenario_data_prior_json(
    prior: Mapping[str, Any],
    label: Optional[str] = 'fMRI / Scenario Prior',
) -> str:
    """``exportScenarioDataPriorJson`` byte-identical ``eeg-data-prior/1`` JSON writer."""
    checked = normalize_data_prior(prior)
    assert checked is not None
    lbl = 'fMRI / Scenario Prior' if label is None else str(label)
    gains_part = '_'.join(jsjson.number_to_string(g) for g in checked['region_gain'])
    rho_part = jsjson.number_to_string(checked['rho'])
    len_part = jsjson.number_to_string(0 if checked['length_mm'] is None else checked['length_mm'])
    doc = {
        'schema': DATA_PRIOR_SCHEMA,
        'id': f'scenario-{gains_part}-r{rho_part}-l{len_part}',
        'origin': 'scenario_or_fmri',
        'label': lbl,
        'request': checked,
        'regions': list(DATA_PRIOR_REGIONS),
        'atlas': 'dk40-six-roi-v1',
        'channels': [],
        'fit': {
            'kind': 'scenario_or_fmri',
            'fitted_region_gain': list(checked['region_gain']),
        },
    }
    return jsjson.stringify(doc, indent=2)
