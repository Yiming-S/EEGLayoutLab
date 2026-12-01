"""Radius-sweep input (plan 0005, slice 11): the body of ``POST /api/radius-sweeps`` and ``/preview``.

A sweep is the product of a few axes of the radius search, run one combination after another through the service's
queue: electrode counts (1 to 7 values of ``ELECTRODE_COUNTS``), radii (1 to 14 values of ``RADII_MM``), region sets
(1 to 36; a preset combination of 1, 2, 3, 4 or 6 locations, or a free-centre mode with a region count), data priors
(1 to 4; ``null`` is the area prior) and seed indices (1 to 10 of 0–9; a run's request carries its ``seed_index``
when it is not 0, plan 0005 slice 12). ``noise_model``, ``allocation_mode``, ``objective_mode`` and
``min_spacing_mm`` are shared by every run and take the values the radius search accepts. A title (trimmed, at most
200 UTF-16 units; blank or absent: ``布局扫描``) and notes (at most 2000 units) are optional. Python only: Node has no
sweep, so the format is in ``registry.SERVICE_FORMATS``, not in the parity table.

``normalize_sweep`` gives the canonical input, ``{title, notes, electrode_counts, radii_mm, regions, data_priors,
seed_indices, ...shared}``: counts, radii and seed indices deduplicated and sorted (absent or ``null`` seed indices
are ``[0]``, as every input of slice 11 is); a preset set as ``{mode, region_count, mask_codes}`` with its codes in
catalog order (repeats kept), a free set as ``{mode, region_count}``; region sets and priors deduplicated by their
``JSON.stringify`` text, the first kept in place; the shared members exactly as the radius search's canonical request
keeps them (validated once in a probe request at 35 mm on AL+AR, whose message
refuses the sweep). A shared noise model with a data prior is refused with the radius search's message, and so is a
product of the axes above 500 (``TOO_MANY``), counted after deduplication, invalid and refused combinations included.

Batch 3: ``time_limit_seconds``, the time limit of every run (30 to 900 whole seconds; absent, ``null`` and the
default 135 are dropped; else ``TIME_LIMIT``), is a run option of the sweep, not a shared request member: it is kept as
the canonical input's last member and passed with each run's submission, but enters no run's request or key.

``expand`` lists the runs in a fixed order, priors outermost, then region sets, counts, radii and seeds; a run's
request is ``submitted_request`` of its set, radius, count, the shared members, its seed index and its prior, or
``None`` with the radius search's message when that refuses it (for example 8 electrodes over 6 regions). The radius
search drops seed index 0, so a seed-0 run's request and key are those of a search without a seed.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from . import jsjson
from .options import NONDEFAULT_SPACINGS_MM, SPACING_DESCRIPTION, DataPrior, SpatialNoise
from .options import SEED_INDICES as _SEED_INDICES
from .radius_search import (ELECTRODE_COUNTS, MASK_CODES, PRIOR_WITH_NOISE, RADII_MM, REGION_COUNTS,
                            TIME_LIMIT_RANGE_SECONDS, _data_prior, normalize_request, submitted_request,
                            time_limit_or_none)
from .types import integer, js_integer

__all__ = ['RadiusSweepInput', 'normalize_sweep', 'expand', 'canonical', 'shared_members', 'run_count', 'MAX_RUNS',
           'TITLE_UNITS', 'NOTES_UNITS', 'SHARED_FIELDS', 'FIELDS', 'PRESET_REGION_COUNTS', 'FREE_MODES', 'SEED_INDICES',
           'SEED_LIMIT']

MAX_RUNS = 500
TITLE_UNITS = 200
NOTES_UNITS = 2000
MAX_COUNTS = len(ELECTRODE_COUNTS)
MAX_RADII = len(RADII_MM)
MAX_REGION_SETS = 36
MAX_PRIORS = 4
SEED_INDICES = _SEED_INDICES  # 0 to 9 (plan 0005 slice 12)
SEED_LIMIT = len(SEED_INDICES)
DEFAULT_SEED_INDICES = (0,)
PRESET_REGION_COUNTS = (1, 2, 3, 4, 6)
FREE_MODES = ('whole_surface', 'low_hair')
SHARED_FIELDS = ('noise_model', 'allocation_mode', 'objective_mode', 'min_spacing_mm')
# Batch 3: the runs' time limit, a run option (never in a run's request).
FIELDS = ('title', 'notes', 'electrode_counts', 'radii_mm', 'regions', 'data_priors', 'seed_indices', *SHARED_FIELDS,
          'time_limit_seconds')
# The probe that validates the shared members once: a request the radius search accepts with any of them.
_PROBE = {'region_count': 2, 'radius_mm': 35, 'mode': 'preset', 'mask_codes': ['AL', 'AR']}

# Messages (webapp/lib/i18n/catalog.json translates them; TOO_MANY is a template, {n} the number of combinations).
BODY = '扫描配置必须是JSON对象'
FIELDS_MESSAGE = '扫描配置含未支持字段'
TEXT = '扫描标题或备注无效'
DEFAULT_TITLE = '布局扫描'
COUNTS = '电极总数列表须为8、12、16、24、32、48、64中的1–7个值'
RADII = '半径列表须为15–80 mm（步长5 mm）中的1–14个值'
REGIONS = '区域组合须为1–36项；每项是预设部位组合（1、2、3、4或6个部位）或自由中心模式加区域数'
PRIORS = '数据先验列表须有1–4项（null表示面积先验）'
SEEDS = '种子编号列表须为0–9中的1–10个值'
TOO_MANY = '组合数为{n}，超过500个上限；请减少取值'


def _units(text: str) -> int:
    return len(text.encode('utf-16-le', errors='surrogatepass')) // 2


def _list(value: Any, low: int, high: int, message: str) -> list:
    if not isinstance(value, (list, tuple)) or not low <= len(value) <= high:
        raise ValueError(message)
    return list(value)


def _choices(value: Any, allowed: tuple[int, ...], high: int, message: str) -> list[int]:
    """1 to ``high`` integers of ``allowed``, deduplicated and sorted."""
    items = _list(value, 1, high, message)
    if not all(jsjson.is_integer(item) and jsjson.to_number(item) in allowed for item in items):
        raise ValueError(message)
    return sorted({int(jsjson.to_number(item)) for item in items})


def _unique(values: list) -> list:
    """Duplicates (by ``JSON.stringify``) removed, the first kept in place."""
    seen: set[str] = set()
    out = []
    for value in values:
        text = jsjson.stringify(value)
        if text not in seen:
            seen.add(text)
            out.append(value)
    return out


def _region_set(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(REGIONS)
    mode = value.get('mode')
    if mode == 'preset':
        masks, count = value.get('mask_codes'), value.get('region_count')
        if (any(key not in ('mode', 'mask_codes', 'region_count') for key in value)
                or not isinstance(masks, (list, tuple)) or len(masks) not in PRESET_REGION_COUNTS
                or not all(isinstance(code, str) and code in MASK_CODES for code in masks)
                or (count is not None and not (jsjson.is_integer(count) and jsjson.to_number(count) == len(masks)))):
            raise ValueError(REGIONS)
        return {'mode': 'preset', 'region_count': len(masks), 'mask_codes': sorted(masks, key=MASK_CODES.index)}
    if isinstance(mode, str) and mode in FREE_MODES:
        count, masks = value.get('region_count'), value.get('mask_codes', [])
        if (any(key not in ('mode', 'mask_codes', 'region_count') for key in value)
                or not (jsjson.is_integer(count) and jsjson.to_number(count) in REGION_COUNTS)
                or not isinstance(masks, (list, tuple)) or len(masks)):
            raise ValueError(REGIONS)
        return {'mode': mode, 'region_count': int(jsjson.to_number(count))}
    raise ValueError(REGIONS)


def shared_members(value: dict[str, Any]) -> dict[str, Any]:
    """The shared members of a sweep as the radius search's canonical request keeps them (its key order); raises
    the radius search's ``ValueError`` for a value it refuses."""
    probe = normalize_request({**_PROBE, **{key: value[key] for key in SHARED_FIELDS if key in value}})
    return {key: probe[key] for key in SHARED_FIELDS if key in probe}


def run_count(value: dict[str, Any]) -> int:
    """The number of combinations of a canonical input."""
    return (len(value['data_priors']) * len(value['regions']) * len(value['electrode_counts'])
            * len(value['radii_mm']) * len(value['seed_indices']))


def normalize_sweep(value: Any) -> dict[str, Any]:
    """The canonical input; raises ``ValueError`` with the message of the first rule ``value`` breaks."""
    if not isinstance(value, dict):
        raise ValueError(BODY)
    if any(key not in FIELDS for key in value):
        raise ValueError(FIELDS_MESSAGE)
    title, notes = value.get('title'), value.get('notes')
    if (title is not None and not isinstance(title, str)) or (notes is not None and not isinstance(notes, str)):
        raise ValueError(TEXT)
    title = jsjson.js_trim(title) if title is not None else ''
    notes = notes if notes is not None else ''
    if _units(title) > TITLE_UNITS or _units(notes) > NOTES_UNITS:
        raise ValueError(TEXT)
    counts = _choices(value.get('electrode_counts'), ELECTRODE_COUNTS, MAX_COUNTS, COUNTS)
    radii = _choices(value.get('radii_mm'), RADII_MM, MAX_RADII, RADII)
    regions = _unique([_region_set(item) for item in _list(value.get('regions'), 1, MAX_REGION_SETS, REGIONS)])
    raw_priors = value['data_priors'] if value.get('data_priors') is not None else [None]
    priors = _unique([_data_prior(item, None) for item in _list(raw_priors, 1, MAX_PRIORS, PRIORS)])
    raw_seeds = value['seed_indices'] if value.get('seed_indices') is not None else list(DEFAULT_SEED_INDICES)
    seeds = _choices(raw_seeds, SEED_INDICES, SEED_LIMIT, SEEDS)
    shared = shared_members(value)
    if 'noise_model' in shared and any(prior is not None for prior in priors):
        raise ValueError(PRIOR_WITH_NOISE)
    limit = time_limit_or_none(value.get('time_limit_seconds'))
    out = {'title': title or DEFAULT_TITLE, 'notes': notes, 'electrode_counts': counts, 'radii_mm': radii,
           'regions': regions, 'data_priors': priors, 'seed_indices': seeds, **shared,
           **({'time_limit_seconds': limit} if limit is not None else {})}
    total = run_count(out)
    if total > MAX_RUNS:
        raise ValueError(TOO_MANY.format(n=total))
    return out


def expand(value: dict[str, Any]) -> list[dict[str, Any]]:
    """The runs of a canonical input (``input`` of a record may lack the title and notes), in order:
    ``[{index, axes: {electrode_count, radius_mm, region_set, data_prior, seed_index}, request, message}]``, where
    ``request`` is ``None`` and ``message`` the radius search's message for a combination it refuses."""
    shared = {key: value[key] for key in SHARED_FIELDS if key in value}
    runs: list[dict[str, Any]] = []
    for p, prior in enumerate(value['data_priors']):
        for r, region_set in enumerate(value['regions']):
            for count in value['electrode_counts']:
                for radius in value['radii_mm']:
                    for seed in value['seed_indices']:
                        raw = {**region_set, 'radius_mm': radius, 'electrode_count': count, **shared,
                               'seed_index': seed, **({'data_prior': prior} if prior is not None else {})}
                        try:
                            request, message = submitted_request(raw), None
                        except ValueError as error:
                            request, message = None, str(error)
                        runs.append({'index': len(runs),
                                     'axes': {'electrode_count': count, 'radius_mm': radius, 'region_set': r,
                                              'data_prior': p, 'seed_index': seed},
                                     'request': request, 'message': message})
    return runs


# --- Schema --------------------------------------------------------------------

def _absent_default(schema: dict[str, Any]) -> None:
    # Optional but not nullable: the canonical input leaves the field out instead of writing null.
    schema.pop('default', None)


_EXACT = ConfigDict(extra='forbid')
ElectrodeCount = Annotated[Literal[ELECTRODE_COUNTS], BeforeValidator(js_integer)]  # type: ignore[valid-type]
Radius = Annotated[Literal[RADII_MM], BeforeValidator(js_integer)]  # type: ignore[valid-type]


class PresetRegionSet(BaseModel):
    """1, 2, 3, 4 or 6 preset locations, in catalog order, repeats allowed; ``region_count`` is their number."""
    model_config = _EXACT
    mode: Literal['preset']
    region_count: Annotated[Literal[PRESET_REGION_COUNTS], BeforeValidator(js_integer)]  # type: ignore[valid-type]
    mask_codes: Annotated[list[Literal[MASK_CODES]], Field(min_length=1, max_length=6)]  # type: ignore[valid-type]

    def canonical(self) -> dict[str, Any]:
        return {'mode': 'preset', 'region_count': self.region_count, 'mask_codes': list(self.mask_codes)}


class FreeRegionSet(BaseModel):
    """A free-centre mode and its number of regions."""
    model_config = _EXACT
    mode: Literal[FREE_MODES]  # type: ignore[valid-type]
    region_count: Annotated[Literal[REGION_COUNTS], BeforeValidator(js_integer)]  # type: ignore[valid-type]

    def canonical(self) -> dict[str, Any]:
        return {'mode': self.mode, 'region_count': self.region_count}


RegionSet = Annotated[Union[PresetRegionSet, FreeRegionSet], Field(discriminator='mode')]


class RadiusSweepInput(BaseModel):
    """Body of ``POST /api/radius-sweeps`` and ``/preview`` in its canonical form: counts and radii ascending
    without repeats, region sets and priors without repeats, shared members left out at their defaults. At most 500
    combinations (priors x region sets x counts x radii x seeds)."""
    model_config = _EXACT
    title: Annotated[str, Field(strict=True, json_schema_extra={'minLength': 1, 'maxLength': TITLE_UNITS})] = (
        DEFAULT_TITLE)
    notes: Annotated[str, Field(strict=True, json_schema_extra={'maxLength': NOTES_UNITS})] = ''
    electrode_counts: Annotated[list[ElectrodeCount], Field(min_length=1, max_length=MAX_COUNTS)]
    radii_mm: Annotated[list[Radius], Field(min_length=1, max_length=MAX_RADII)]
    regions: Annotated[list[RegionSet], Field(min_length=1, max_length=MAX_REGION_SETS)]
    data_priors: Annotated[list[Optional[DataPrior]], Field(min_length=1, max_length=MAX_PRIORS)] = Field(
        default=None, json_schema_extra=_absent_default)
    seed_indices: Annotated[list[Annotated[Literal[SEED_INDICES], BeforeValidator(js_integer)]],  # type: ignore[valid-type]
                            Field(min_length=1, max_length=SEED_LIMIT)] = Field(
        default=None, json_schema_extra=_absent_default)
    noise_model: SpatialNoise = Field(default=None, json_schema_extra=_absent_default)
    allocation_mode: Literal['adaptive'] = Field(default=None, json_schema_extra=_absent_default)
    objective_mode: Literal['composite'] = Field(default=None, json_schema_extra=_absent_default)
    min_spacing_mm: Annotated[Literal[NONDEFAULT_SPACINGS_MM], BeforeValidator(js_integer)] = Field(  # type: ignore[valid-type]
        default=None, json_schema_extra=_absent_default, description=SPACING_DESCRIPTION)
    time_limit_seconds: integer(ge=TIME_LIMIT_RANGE_SECONDS[0], le=TIME_LIMIT_RANGE_SECONDS[1]) = Field(  # type: ignore[valid-type]
        default=None, json_schema_extra=_absent_default, description=(
            'Wall-clock limit of each run in whole seconds, 30 to 900; left out (or null, or 135) for the default 135 s. '
            'A run option: it enters no run request or key. A run this limit cuts before the work budget is flagged '
            'deadline_reached in its summary and its result is not saved to the result library.'))

    @model_validator(mode='before')
    @classmethod
    def _sweep_rules(cls, data: Any) -> Any:
        # The sweep's rules decide and give the message; the fields then check the canonical input.
        return data if isinstance(data, cls) else normalize_sweep(data)

    def canonical(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            'title': self.title, 'notes': self.notes, 'electrode_counts': list(self.electrode_counts),
            'radii_mm': list(self.radii_mm), 'regions': [region.canonical() for region in self.regions],
            'data_priors': [None if prior is None else prior.canonical() for prior in (self.data_priors or [None])],
            'seed_indices': sorted(set(self.seed_indices or DEFAULT_SEED_INDICES))}
        if self.noise_model is not None:
            out['noise_model'] = self.noise_model.canonical()
        if self.allocation_mode is not None:
            out['allocation_mode'] = self.allocation_mode
        if self.objective_mode is not None:
            out['objective_mode'] = self.objective_mode
        if self.min_spacing_mm is not None:
            out['min_spacing_mm'] = self.min_spacing_mm
        if self.time_limit_seconds is not None:
            out['time_limit_seconds'] = self.time_limit_seconds
        return out


def canonical(value: RadiusSweepInput) -> dict[str, Any]:
    """The registry's canonical value of a validated input."""
    return value.canonical()
