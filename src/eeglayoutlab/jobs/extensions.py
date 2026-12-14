"""The extensions the application lists: the built-ins first (plan 0006, slice 4; design 0006, section 10 and P15).

The built-in noise presets, scores and coordinate formats keep their own paths of computation (the ``iid`` path apart,
so results of before reproduce bit for bit; ``spatial`` in field scores and the search, outside any plugin's
covariance). Here they are described in the vocabulary of a plugin's declaration (``adapters/extensions/options.py``,
plan 0006, slice 2), so that a catalog lists built-ins and plugins alike (``GET /api/extensions``, slice 5) and one
form renders both (slice 9). Discovery, enablement and selection join this module in slices 5 and 7.

**A descriptor** (``BUILTINS``, ``builtin``) is a read-only mapping:

- ``group``: ``noise_models``, ``metrics`` or ``coordinate_formats``, the groups of a plugin;
- ``name``: a noise preset's as the command line and the Python interface name it (``evaluate --noise``,
  ``evaluate_design(noise=...)``, ``webapp/contracts/scientific-options.mjs``); ``scores`` for the evaluation's scores;
  a format's as ``export --format`` names a writer (``layout_files.EXPORT_FORMATS``), and ``design`` and ``names`` for
  the readers that write nothing;
- ``builtin``: ``True``;
- ``declaration``: a declaration document of the group with a plugin's members but ``api``: ``label`` and
  ``description`` in English and Chinese, ``option_schema``, ``capabilities``, and the group's own, a noise model's
  ``calibration``, a metric's ``outputs``, a format's ``suffixes``, ``read`` and ``write``. Every object's members are
  in the order of a checked declaration's canonical text (by name), and every text keeps its limits;
- for a noise preset, ``value``: the request's ``noise_model``, ``None`` for the default ``iid``, which a canonical
  request leaves out.

**What differs from a plugin's declaration.**

- *No* ``api``: a built-in is the application's own and accepts no range of interface versions.
- *Where it may be used* is wider (``BUILTIN_BOUNDS``), in the same three members. ``actions``: ``evaluate`` and
  ``perturb``, the two actions of a design evaluation (and the cases of a robustness study), and ``search``, the
  radius search with its sweeps, heads and joint layouts. ``heads``: ``ernie``, a request without ``head_id``, as a
  plugin's, and ``other``, a request on a packaged or personal head. ``electrodes``: 8 to 64. A request's own rules
  apply besides: a data prior replaces any noise model, and ``head_id`` goes with ``evaluate`` alone. A built-in format
  has no capability, as a plugin's has none in interface 0.1.0.
- *Options.* A noise preset is a fixed value, and the scores take none, so their ``option_schema`` has no property. A
  built-in format's choices (``design --regions`` and ``--unit``, ``export --labels``, the import page's selects) may be
  left out, which no plugin's option may (each has a default), so they are not in the option grammar: the command line,
  the Python interface and the import page keep them as they are.
- *Calibration* (design 0006, section 2): ``iid`` and ``spatial`` keep every electrode's variance at the calibrated
  sigma^2 (``marginal``); ``brain_background`` keeps the reference-free trace at the reference (``contrast_power``).

``tests/plugins/test_builtin_descriptors.py`` holds the descriptors to the tables they describe: the noise presets of
the command line (``cli/run.py``), the Python interface (``api.py``), the web app (``scientific-options.mjs``, its
labels and where it offers each) and ``core/metrics/noise_models.py``; the scores of a result
(``schemas/study_options.NOMINAL_METRICS``) and the Pareto objectives among them; the writers of ``layout_files`` and
the readers of the import page. It also checks each declaration with slice 2's checks, ``api`` and ``capabilities``
aside. This module imports the standard library alone, and no worker imports it.
"""
from __future__ import annotations

import types
from typing import Any, Mapping, Optional

__all__ = ['GROUPS', 'BUILTIN_BOUNDS', 'NOISE', 'SCORES', 'FORMATS', 'BUILTINS', 'NOISE_PRESETS', 'builtin',
           'builtins']

GROUPS = ('noise_models', 'metrics', 'coordinate_formats')
_ELECTRODES = {'minimum': 8, 'maximum': 64}
# Where a built-in may be used at most: a plugin's bounds (``options.BOUNDS``) widened.
BUILTIN_BOUNDS: Mapping[str, Any] = types.MappingProxyType({
    'actions': ('evaluate', 'perturb', 'search'),
    'electrodes': types.MappingProxyType(dict(_ELECTRODES)),
    'heads': ('ernie', 'other'),
})


def _frozen(value: Any, *, by_name: bool = True) -> Any:
    """A JSON value, read-only (an object a read-only mapping, a list a tuple), each object's members by name in
    UTF-16 order as a checked declaration orders them, or in their own order when not ``by_name``."""
    if isinstance(value, Mapping):
        keys = sorted(value, key=_units) if by_name else list(value)
        return types.MappingProxyType({key: _frozen(value[key], by_name=by_name) for key in keys})
    if isinstance(value, (list, tuple)):
        return tuple(_frozen(item, by_name=by_name) for item in value)
    return value


def _units(text: str) -> bytes:
    return text.encode('utf-16-be', 'surrogatepass')


def _text(en: str, zh: str) -> dict[str, str]:
    return {'en': en, 'zh-CN': zh}


_NO_OPTIONS = {'additionalProperties': False, 'properties': {}, 'type': 'object'}


def _capabilities(actions: tuple[str, ...]) -> dict[str, Any]:
    return {'actions': list(actions), 'electrodes': dict(_ELECTRODES), 'heads': list(BUILTIN_BOUNDS['heads'])}


def _descriptor(group: str, name: str, declaration: dict[str, Any], **extra: Any) -> Mapping[str, Any]:
    """A descriptor; ``extra`` (a noise preset's ``value``) keeps its members' order, a request's."""
    return types.MappingProxyType({'group': group, 'name': name, 'builtin': True, 'declaration': _frozen(declaration),
                                   **{key: _frozen(value, by_name=False) for key, value in extra.items()}})


# --- Noise presets ----------------------------------------------------------------------------------------------------

_EVERYWHERE = ('evaluate', 'perturb', 'search')
_LOCALIZATION_ONLY = ('evaluate', 'perturb')  # brain background is not searched (noise_models.normalize)


def _noise(name: str, value: Optional[dict[str, Any]], label: dict[str, str], description: dict[str, str],
           calibration: str, actions: tuple[str, ...]) -> Mapping[str, Any]:
    return _descriptor('noise_models', name, {
        'label': label, 'description': description, 'option_schema': _NO_OPTIONS,
        'capabilities': _capabilities(actions), 'calibration': calibration}, value=value)


def _spatial(length: int) -> Mapping[str, Any]:
    return _noise(
        f'spatial_{length}', {'kind': 'spatial', 'rho': 0.5, 'length_mm': length},
        _text(f'Spatially correlated noise ρ=0.5, L={length} mm', f'空间相关噪声 ρ=0.5，L={length} mm'),
        _text(f'Electrode noise with Gaussian spatial correlation (1 − ρ) I + ρ exp(−d²/2L²), ρ = 0.5 and '
              f'L = {length} mm, and the calibrated variance at every electrode: nearby electrodes share noise. '
              'Used by field reconstruction, localization and the layout search.',
              f'电极噪声按高斯空间相关 (1 − ρ) I + ρ exp(−d²/2L²)，ρ = 0.5，L = {length} mm，'
              '每个电极保持校准方差：相邻电极共享部分噪声。用于场重建、定位与布局搜索。'),
        'marginal', _EVERYWHERE)


NOISE = (
    _noise('iid', None, _text('Independent noise (default)', '独立噪声（默认）'),
           _text('Independent electrode noise of equal variance, calibrated to 20 dB at the standard64 reference.',
                 '各电极噪声相互独立、方差相等，按标准64导参照的20 dB校准。'),
           'marginal', _EVERYWHERE),
    *(_spatial(length) for length in (10, 20, 40)),
    _noise('brain_background', {'kind': 'brain_background', 'fraction': 0.5},
           _text('Brain background noise (localization only, 50%)', '脑背景活动噪声（仅定位，50%）'),
           _text('Half of the reference noise power is ongoing cortical activity of the dictionary sources, the same '
                 'for every layout. Localization only: field and sensitivity scores stay those of independent noise. '
                 'The total contrast noise power at the reference is kept.',
                 '参照噪声功率的一半来自字典源的持续皮层活动，各布局相同。仅用于定位：场重建与幅度评分与独立噪声相同。保持参照处对比'
                 '噪声的总功率。'),
           'contrast_power', _LOCALIZATION_ONLY),
)

# --- The evaluation's scores ------------------------------------------------------------------------------------------


def _output(en: str, zh: str, unit: str, direction: str) -> dict[str, Any]:
    return {'label': _text(en, zh), 'unit': unit, 'direction': direction}


SCORES = _descriptor('metrics', 'scores', {
    'label': _text('Evaluation scores', '评价指标'),
    'description': _text(
        'The scores of every design evaluation, against the standard64 reference in the same condition: field '
        'reconstruction, amplitude of the weakest sources and localization. A reference value is standard64\'s own.',
        '每次布局评价的指标，均与同一条件下的标准64导参照比较：场重建、最弱源的幅度与定位。参照值为标准64导自身的值。'),
    'option_schema': _NO_OPTIONS,
    'capabilities': _capabilities(_LOCALIZATION_ONLY),
    'outputs': {
        'field_relative': _output('Reconstruction retention', '重建保留率', 'ratio', 'max'),
        'field_absolute': _output('Explained reconstruction energy (absolute)', '重建解释率（绝对）', 'ratio', 'max'),
        'reference_field_absolute': _output('Standard-64 explained signal energy', '标准64重建解释率', 'ratio', 'none'),
        'sensitivity_tail': _output('Amplitude retention', '幅度保留率', 'ratio', 'max'),
        'localization_relative': _output('Relative Localization Utility', '相对定位评分', 'ratio', 'max'),
        'median_mm': _output('Median localization error', '定位误差中位数', 'mm', 'min'),
        'p90_mm': _output('90th-percentile localization error', '定位误差P90', 'mm', 'min'),
        'reference_median_mm': _output("Standard 64's median localization error", '标准64导定位误差中位数', 'mm', 'none'),
        'reference_p90_mm': _output("Standard 64's 90th-percentile localization error", '标准64导定位误差P90', 'mm',
                                    'none'),
    },
})

# --- Coordinate formats -----------------------------------------------------------------------------------------------


def _format(name: str, label: dict[str, str], description: dict[str, str], suffixes: tuple[str, ...], read: bool,
            write: bool) -> Mapping[str, Any]:
    return _descriptor('coordinate_formats', name, {
        'label': label, 'description': description, 'option_schema': _NO_OPTIONS, 'capabilities': {},
        'suffixes': list(suffixes), 'read': read, 'write': write})


FORMATS = (
    _format('design', _text('Electrode design (CSV or JSON)', '电极设计（CSV或JSON）'),
            _text('An eeg-electrode-design/1 file, a design table whose first line starts with #, or a completed '
                  'radius-search run.',
                  'eeg-electrode-design/1文件、首行以#开头的设计表，或已完成的半径搜索结果。'),
            ('.csv', '.json'), True, False),
    _format('bids', _text('BIDS coordinate files', 'BIDS坐标文件'),
            _text('electrodes.tsv with its coordsystem.json (and electrodes.json): Ernie coordinates, MNI coordinates '
                  'through the verified surface, or a digitized head frame with NAS, LPA and RPA.',
                  'electrodes.tsv及其coordsystem.json（与electrodes.json）：Ernie坐标、经验证表面换算的MNI坐标，或带NAS、LPA、RPA'
                  '基准点的数字化头坐标。'),
            ('.json', '.tsv'), True, True),
    _format('mni', _text('MNI coordinate files (BIDS)', 'MNI坐标文件（BIDS）'),
            _text('The layout in MNI152NLin6Asym, through the nonlinear SimNIBS transform sampled on the Ernie scalp, '
                  'as BIDS files. The BIDS reader reads them back.',
                  '布局换算到MNI152NLin6Asym（SimNIBS非线性变换，在Ernie头皮上取样），写为BIDS文件；由BIDS读取器读回。'),
            ('.json', '.tsv'), False, True),
    _format('mne', _text('MNE electrode file (.elc)', 'MNE电极文件（.elc）'),
            _text('An ASA .elc montage with the Ernie template landmarks.', '带Ernie模板基准点的ASA .elc电极文件。'),
            ('.elc',), True, True),
    _format('eeglab', _text('EEGLAB electrode file (.sfp)', 'EEGLAB电极文件（.sfp）'),
            _text('A BESA/EGI .sfp montage with the Ernie template landmarks; it declares no unit.',
                  '带Ernie模板基准点的BESA/EGI .sfp电极文件；文件不含单位。'),
            ('.sfp',), True, True),
    _format('svg', _text('Layout figure (SVG)', '布局图（SVG）'),
            _text('A figure of the layout on the Ernie template head.', 'Ernie模板头上的布局图。'),
            ('.svg',), False, True),
    _format('names', _text('10-05 electrode names', '10-05电极名称'),
            _text('A list of 10-05 electrode names, placed at their positions on Ernie.',
                  '10-05电极名称列表，按名称放到Ernie上的位置。'),
            ('.csv', '.tsv', '.txt'), True, False),
)

BUILTINS: tuple[Mapping[str, Any], ...] = (*NOISE, SCORES, *FORMATS)
# The request's ``noise_model`` of each noise preset, by name, in the order of the command line's table.
NOISE_PRESETS: Mapping[str, Any] = types.MappingProxyType({item['name']: item['value'] for item in NOISE})
_BY_NAME = {(item['group'], item['name']): item for item in BUILTINS}


def builtins(group: str) -> tuple[Mapping[str, Any], ...]:
    """The descriptors of ``group``'s built-ins, in the order the application lists them."""
    if group not in GROUPS:
        raise ValueError(f'no group {group!r}; one of {", ".join(GROUPS)}')
    return tuple(item for item in BUILTINS if item['group'] == group)


def builtin(group: str, name: str) -> Mapping[str, Any]:
    """The descriptor of the built-in ``name`` of ``group``, or ``KeyError``."""
    return _BY_NAME[(group, name)]
