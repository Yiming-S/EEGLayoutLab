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
  has no capability, as a plugin's has none in interface 1.0.0.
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
aside. No worker imports this module, and it imports no module a worker runs: it starts the probe.

**Discovery** (plan 0006, slice 5; design 0006, section 3). A plugin runs only in the interpreter that computes, in a
process started as a worker is: the probe (``eeglayoutlab.workers.extension_probe``, ``PROBE_SCRIPT``), started
through ``jobs.launch`` with a time limit (``READ_SECONDS`` to read, ``LOAD_SECONDS`` to load), in a fresh temporary
directory that is its working directory and its ``TMPDIR`` and is removed when it ends, in a session of its own whose
processes are all ended when it ends. Its answer comes on a pipe of its own, which no process it starts inherits, and
is taken as soon as it is whole; what it writes is read as it comes, its end alone kept; the limit holds whatever a
plugin leaves running (a process in a session of its own that holds every other descriptor included), since nothing
waits for a descriptor's end (``_run``). It lists the entry points of the three groups from metadata, importing
nothing, and then loads each enabled entry in a process of its own.

- **Environments** (G10). An environment is the interpreter's ``sys.prefix`` as a real path together with the
  configured executable path, made one path per environment (``executable_path``): absolute, its directory as a real
  path and its name kept, and a link followed while it stays in the environment (``bin/python3`` -> ``bin/python``)
  and not out of it (a venv's ``bin/python`` -> its base interpreter). ``.venv/bin/python`` and
  ``.runtime/simnibs-4.6.0/bin/python`` may resolve to one file and have different site directories, and stay two.
  The service's are the search interpreter (``RuntimeConfig.python``) and the evaluation interpreter
  (``native_python``), one environment when they are one executable (``interpreters``). ``doctor`` names the other
  executables of an environment that distributions are enabled under (``elsewhere``).
- **Enablement** is configuration in the data directory, ``extensions/enabled.json``
  (``eeglayoutlab-extensions-enabled/1``), in no key: per environment, each enabled distribution with its version,
  its location (the real path of its metadata) and its source (the URL of the directory it was installed from, for
  an install from a directory, editable or not; else ``null``). A change of any of them shows its entries as
  ``disabled`` (``changed``) until it is enabled again; an editable install stays enabled while its code changes.
  ``enable`` and ``disable`` probe first and then read, change and write the file under a lock
  (``fcntl.flock`` on ``extensions/.lock``), so commands at once lose no change; every load (one that waited its
  turn, or is tried again) reads the enablement again before it starts. A file that is not an enablement (not a
  regular file, not of the schema, or naming an environment twice) enables nothing, is said (``enablement_state``:
  ``unreadable``) and is never replaced (``ExtensionsError`` ``enablement_unreadable``); one that cannot be written
  is ``unwritable``, and so is a lock that is not a regular file. The files of the data directory are opened without
  blocking and read only when they are regular files (``_contents``): a FIFO in place of one blocks nothing.
- **What enabling guarantees.** Disabled code is never loaded through entry points: an entry that is not enabled is
  listed from metadata, never imported. Python's own startup files (a path file's ``import`` lines, run by ``site``
  in every interpreter of the environment before any worker) are outside the plugin system: the listing names each
  (``startup``; ``eeglayoutlab plugins`` and ``doctor`` warn), other than an editable install's finder and
  setuptools' ``distutils-precedence.pth`` of exactly setuptools' bytes, and the probe refuses (``origin``) an entry
  whose modules such a file had already imported when it started.
- **Statuses and reasons** (settled here). Each entry is ``ready``, ``disabled`` or ``refused``, with a reason
  (``REASONS``), checked in this order, the first that holds:

  - ``refused`` ``duplicate``: two or more entries of the environment have its group and name, enabled or not;
  - ``refused`` ``name``: its name is not a plugin's name (``options.check_name``);
  - ``refused`` ``metadata``: its distribution's header cannot be read (no version);
  - ``disabled`` ``not_enabled``: its distribution is not enabled in the environment;
  - ``disabled`` ``changed``: the version, location or source differs from what was enabled;
  - ``refused`` ``resolution``: the resolver refuses it; ``detail`` is the resolver's code (``resolver.REFUSALS``);
  - ``refused`` ``load``: its import raised;
  - ``refused`` ``origin``: the import (or the reading of the declaration) loaded ``eeglayoutlab`` from outside the
    code tree, or a module that the identity does not name, or a startup file had imported its modules before the
    probe started;
  - ``refused`` ``changed_during_probe``: the resolver read another entry after the import, or the environment (its
    import path and site stamp) or the files the entry was read from changed while it was loaded, twice;
  - ``refused`` ``declaration``: its declaration is refused; ``detail`` is the code (``options.DECLARATION_REASONS``)
    and ``at`` where. A text of it that could name a path, or that holds the home directory of the service's process,
    is refused (``text``, ``unit`` or ``enum``; ``_declared``), so no ready entry's declaration holds a path;
  - ``refused`` ``timeout``: its probe ran past ``LOAD_SECONDS``;
  - ``refused`` ``probe_failed``: its probe ended without an answer.

  Only the first three and the two of ``disabled`` are read from metadata alone: a disabled or duplicated entry is
  never imported. An environment that cannot be listed has ``error`` instead (``ENVIRONMENT_ERRORS``):
  ``timeout``, ``probe_failed``, or ``changed_during_probe`` when it changed while it was listed, twice.
- **The catalog** (``extensions/catalog.json``, ``eeglayoutlab-extensions-catalog/2``) keeps the probes' answers per
  environment, to list and offer; it never keys (the identity a key holds is read again when it is formed, slice 7).
  It is a cache: each part is checked when it is read (a ready answer's declaration checked again), and a part that
  is not what it should be is read again. Settled here, its invalidation: every reading identifies the environment
  again (``identify``: its prefix, the directories of its import path, its **site stamp**, which of the modules kept
  answers found missing the import system finds now, and the stamps of the kept answers' witnesses now). Each
  probe that lists or loads takes the import path and the site stamp itself, when it starts and at its end; its
  answer is kept, under its own, only when the two agree with each other and with the reading's ``identify``
  (``_settled``), and is otherwise read once more (``identify`` and ``list`` both, for the listing) and then refused:
  an entry ``changed_during_probe``, an environment ``error`` ``changed_during_probe``. An entry is loaded twice at
  most in a reading. Every
  stamp is the probe's (``adapters.extensions.stamps``, in the interpreter of the environment and with its time
  limit); the service compares them and computes none (it imports no module a worker runs). The listing is kept
  while the probe's code (the digests of its import closure and of the host's modules it and the check of
  declarations run besides: ``eeglayoutlab.plugins`` of the code tree and the service's, ``options`` and
  ``jsjson``), the import path and the site stamp (each directory of the import path by its names, the bytes of its
  path files, of each distribution's ``METADATA``, ``PKG-INFO``, ``entry_points.txt`` and ``direct_url.json`` and of
  its startup modules ``sitecustomize`` and ``usercustomize``, each metadata directory by its real path, and the
  files of every module a startup file had imported when the probe started, other than the standard library's and
  the code tree's, by their bytes) are what they were. A loaded entry's answer is kept while the
  probe's code, the import path, the site stamp and the listing are what they were when it was kept, its
  distribution, version, location, source, target and their enablement too, no module it found missing is found,
  and its **witness** (the resolver's ``files``, ``directories``, ``metadata`` and ``missing``) has the stamp it was
  kept with: each file by its bytes, hashed again without any size or time shortcut, and by its link when it is one;
  each directory by its names; each metadata directory by its real path, its names and the bytes of its files
  (``conda-meta`` by its real path and its names). Only a regular file is read (a FIFO or a device is stamped by its
  kind, never opened to block). The stamp kept is the probe's own, taken of what it read before the import and
  again at its end; an answer whose two stamps differ, or whose stamp a probe finds changed when the answer is kept
  (``stamp``), is loaded once more, and is then ``changed_during_probe``, kept by nothing. An answer without a
  witness of its own is never kept: a load that timed out or failed is kept under the preliminary line it gave
  before its import (what it resolved, with its stamps and environments, as an answer is kept), and one that ended
  before that line is loaded again at the next reading (a witness read after it would be of files it may never have
  run). The statuses are worked out again
  from the listing and the enablement at every reading. ``refresh`` (``eeglayoutlab plugins --refresh``) reads
  everything again, and a reading that must not write (``doctor``) leaves the file as it is.
- **Selection** (plan 0006, slice 7; design 0006, sections 3, 5 and 7), for every group: ``select`` takes the plugins
  a request selects (group, name and options as submitted), reads the environment's catalog again (which identifies
  the environment and re-reads each kept answer's witness from its files' bytes, so a plugin changed on disk is
  loaded again before any key is formed: a stale catalog can only offer a plugin wrongly, never a cache hit), and
  gives each plugin's identity entry, its checked declaration and its canonical options (``options.canonical_options``,
  the one canonicalizer of the command line, the service and the Python interface), or ``SelectionError``. The
  service calls it whenever it forms the key of such a request: at every lookup, at the submission and again before
  publication (``jobs.design``), so a plugin disabled, removed or changed meanwhile is refused or gives another key.
  Its reasons (``SELECTION_REASONS``), checked in this order: ``plugins_off`` (``serve --no-plugins``),
  ``host_mismatch`` (``interface_skew``: the service's ``eeglayoutlab.plugins``, as it imported it, is not, byte for
  byte, the code tree's that the evaluation's worker runs; ``detail`` the module), ``unavailable`` (the evaluation
  interpreter cannot be probed; ``detail`` ``not_kept`` for a view with no kept catalog), ``missing`` (no such entry
  point), ``duplicate``, ``disabled`` (``detail`` ``not_enabled`` or ``changed``), ``refused`` (``detail`` the catalog's reason), ``bounds`` (the action,
  the head or the electrode count is outside what the plugin declares), ``options`` (``detail`` the option's reason
  and name). The message is public: the reason, the plugin and the interpreter's role, no path. ``Selected.payload``
  is what the worker is given in ``EEGLAYOUTLAB_EXTENSIONS`` (``adapters.extensions.running``, which checks it all
  again in the worker): the enablement file, the environment, and each plugin's installed distribution, entry-point
  target, entry with its digests, and checked declaration.
- **What is listed** (``public``, for ``GET /api/extensions``, ``eeglayoutlab-extensions/1``) holds no path: of a
  ready plugin its group, name, distribution, version and checked declaration (which names no path, above); of the
  others the group, name,
  distribution, version, status, reason, and ``detail`` and ``at`` where they are given. Each string of an entry,
  refused ones included, is ``shown``: ``WITHHELD`` when it could name a path. Messages and witnesses
  stay in the catalog; an environment is named by its roles alone.
"""
from __future__ import annotations

import collections
import concurrent.futures
import contextlib
import contextvars
import dataclasses
import fcntl
import hashlib
import os
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
from typing import Any, Iterable, Iterator, Mapping, Optional, Sequence
import unicodedata
import weakref

from ..adapters.extensions import options
from ..schemas import jsjson
from . import design_result, launch


def _interface_digests() -> dict[str, Optional[str]]:
    """``{module name: sha256 of its file}`` of the plugins' interface (``eeglayoutlab.plugins`` and what is
    imported of it) as this process imported it, read once, when this module is imported, right after ``options``
    imported the interface (``interface_skew`` compares it with the code tree's: an edit of the service's own files
    afterwards is not the code it runs). A boundary: it is read from the file when this module is first imported, so
    an edit made after the service imported ``eeglayoutlab.plugins`` and before this module's import is not seen (the
    service is started from one code tree)."""
    from .. import plugins

    found: dict[str, Optional[str]] = {}
    for name in sorted(sys.modules):
        if name == plugins.__name__ or name.startswith(f'{plugins.__name__}.'):
            path = getattr(sys.modules[name], '__file__', None)
            try:
                with open(path, 'rb') as stream:
                    found[name] = hashlib.sha256(stream.read()).hexdigest()
            except (OSError, TypeError):
                found[name] = None
    return found


_INTERFACE = _interface_digests()

__all__ = ['GROUPS', 'BUILTIN_BOUNDS', 'NOISE', 'SCORES', 'FORMATS', 'BUILTINS', 'NOISE_PRESETS', 'builtin',
           'builtins', 'PROBE', 'PROBE_SCRIPT', 'READ_SECONDS', 'LOAD_SECONDS', 'KIT_SCRIPT', 'KIT_SECONDS',
           'STATUSES', 'DISABLED_REASONS', 'REFUSED_REASONS', 'REASONS', 'ENVIRONMENT_ERRORS', 'ROLES', 'ROUTE_SCHEMA',
           'WITHHELD', 'PUBLIC_LIMIT', 'ProbeError',
           'ExtensionsError', 'interpreters', 'executable_path', 'normalized_name', 'enabled_path', 'catalog_path',
           'enablement_state', 'read_enabled', 'catalog', 'environment_catalog',
           'enable', 'disable', 'check', 'shown', 'public', 'route_document', 'disagreements', 'SELECTION_REASONS',
           'PAYLOAD_SCHEMA', 'PluginSelectionError', 'SelectionError', 'Selection', 'Selected', 'select',
           'checked_selection', 'worker_death', 'refuse_unready', 'in_process_entry', 'kept_catalog', 'kept_selection',
           'interface_skew']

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


# --- Discovery: the probe, enablement and the catalog (plan 0006, slice 5) --------------------------------------------

PROBE = 'extension_probe'
PROBE_SCRIPT = launch.worker(PROBE)
_ANSWER = 'eeglayoutlab-extension-probe/1'
# The time limits of a probe that reads (identify, list, resolve) and of one that loads an entry.
READ_SECONDS = 60.0
LOAD_SECONDS = 30.0
# The conformance kit (plan 0006, slice 11), which ``check`` runs in the plugin's environment when asked: the module
# ``eeglayoutlab.plugins.testing``, its answer's schema and its time limit for one entry, which it is given
# (``--seconds``) to keep within: its own run of the plugin, its three fresh processes of at most 300 s each, and 30 s
# it keeps for its answer (the kit's module docstring, "Fresh processes").
KIT_SCRIPT = launch.SOURCE + '/eeglayoutlab/plugins/testing.py'
_KIT_ANSWER = 'eeglayoutlab-plugin-kit/1'
KIT_SECONDS = 1200.0
# How many entries are loaded at once, each in its own process.
PARALLEL = 4
STATUSES = ('ready', 'disabled', 'refused')
DISABLED_REASONS = ('not_enabled', 'changed')
REFUSED_REASONS = ('duplicate', 'name', 'metadata', 'resolution', 'load', 'origin', 'changed_during_probe',
                   'declaration', 'timeout', 'probe_failed')
REASONS = (*DISABLED_REASONS, *REFUSED_REASONS)
# Why an environment cannot be listed.
ENVIRONMENT_ERRORS = ('timeout', 'probe_failed', 'changed_during_probe')
# The roles of an environment: where evaluations run (``native_python``) and where searches run (``python``).
ROLES = ('evaluation', 'search')
ENABLED_SCHEMA = 'eeglayoutlab-extensions-enabled/1'
CATALOG_SCHEMA = 'eeglayoutlab-extensions-catalog/2'
ROUTE_SCHEMA = 'eeglayoutlab-extensions/1'
# What the route gives in place of a string that could name a path (``public``).
WITHHELD = '<withheld>'
PUBLIC_LIMIT = 128
_MESSAGE_LIMIT = 2000
# The longest answer a probe may give, the time a probe that answered is given to end, and how often a probe that has
# not answered is looked at.
_ANSWER_LIMIT = 64 << 20
_GRACE = 1.0
_TICK = 0.05
_LISTED = ('group', 'name', 'distribution', 'version', 'target', 'location', 'source')
# How the preliminary line of a load begins (``workers/extension_probe.py``, ``PRELIMINARY``).
_PRELIMINARY = b'{"preliminary": true'
_HEX = re.compile(r'[0-9a-f]{64}')
_WRITING = threading.Lock()


class _EnvironmentProbeLock:
    def __init__(self) -> None:
        self.lock = threading.RLock()


_ENV_PROBES_GUARD = threading.Lock()
_ENV_PROBES: weakref.WeakValueDictionary[tuple[str, str, str], _EnvironmentProbeLock] = (
    weakref.WeakValueDictionary()
)


def _environment_probe_lock(root: str, executable: str) -> _EnvironmentProbeLock:
    key = (os.path.abspath(catalog_path()), os.path.abspath(root), executable)
    with _ENV_PROBES_GUARD:
        guard = _ENV_PROBES.get(key)
        if guard is None:
            guard = _EnvironmentProbeLock()
            _ENV_PROBES[key] = guard
        return guard


class ProbeError(Exception):
    """A probe that gave no answer: ``reason`` ``timeout`` or ``probe_failed``, ``message``, what it wrote to
    standard error (local diagnostics: it may hold paths), and ``preliminary``, the line a load gave before its import
    when it gave one (what it resolved), else ``None``."""

    def __init__(self, reason: str, message: str, preliminary: Optional[dict] = None):
        self.reason = reason
        self.message = message
        self.preliminary = preliminary
        super().__init__(f'{reason}: {message}')


class ExtensionsError(ValueError):
    """A command that cannot be done: ``reason`` (``not_installed``, ``no_entry_points``, ``not_an_entry``,
    ``metadata``, ``not_enabled``, ``enablement_unreadable``; ``unwritable`` when the enablement cannot be written;
    an environment's ``error``, ``ENVIRONMENT_ERRORS``, when no environment can be listed) and what to say."""

    def __init__(self, reason: str, message: str):
        self.reason = reason
        super().__init__(message)


def _inside(path: str, directory: str) -> bool:
    return path == directory or path.startswith(directory.rstrip(os.sep) + os.sep)


def executable_path(python: str) -> str:
    """The configured executable as one path per environment (G10): a bare name is looked up on ``PATH``; the
    directory is taken as its real path and the name kept; a link is followed while it stays in the environment (the
    directory above the executable's, as a real path: ``bin/python3`` -> ``bin/python``) and not out of it (a venv's
    ``bin/python`` -> its base interpreter), so one venv is one environment however it is spelled, and a venv and
    its base stay two."""
    if os.sep not in python and not (os.altsep and os.altsep in python):
        python = shutil.which(python) or python
    path = os.path.abspath(python)
    current = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    prefix = os.path.dirname(os.path.dirname(current))
    seen = set()
    while os.path.islink(current) and current not in seen:
        seen.add(current)
        try:
            target = os.path.join(os.path.dirname(current), os.readlink(current))
        except OSError:
            break
        target = os.path.join(os.path.realpath(os.path.dirname(target)), os.path.basename(target))
        if not _inside(target, prefix):
            break
        current = target
    return current


def interpreters(runtime: Any) -> list[tuple[str, tuple[str, ...]]]:
    """The environments of a ``RuntimeConfig`` to probe: ``(executable, roles)``, the evaluation interpreter's first;
    one with both roles when the two are one executable."""
    found: dict[str, list[str]] = {}
    for python, role in ((runtime.native_python, 'evaluation'), (runtime.python, 'search')):
        found.setdefault(executable_path(python), []).append(role)
    return [(executable, tuple(sorted(roles))) for executable, roles in found.items()]


def normalized_name(distribution: str) -> str:
    """A distribution's name as the probe gives it (PEP 503)."""
    return '-'.join(part for part in distribution.replace('_', '-').replace('.', '-').lower().split('-') if part)


# Files of the data directory.

def _directory() -> str:
    from ..data.store import data_dir

    return os.path.join(str(data_dir()), 'extensions')


def enabled_path() -> str:
    return os.path.join(_directory(), 'enabled.json')


def catalog_path() -> str:
    return os.path.join(_directory(), 'catalog.json')


class _NotRegular(OSError):
    """A file of the data directory that is there and is not a regular file (a FIFO, a socket, a device, a
    directory)."""


def _contents(path: str) -> bytes:
    """The bytes of the regular file ``path`` (a link to one followed): ``FileNotFoundError`` when there is nothing,
    ``_NotRegular`` when it is anything else, another ``OSError`` when it cannot be read. As the stamps read a file,
    it is opened without blocking and read only when the descriptor is a regular file's: a FIFO put in its place
    blocks nothing."""
    handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOCTTY', 0))
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise _NotRegular(f'{path} is not a regular file')
        data = bytearray()
        while True:
            chunk = os.read(handle, 1 << 20)
            if not chunk:
                return bytes(data)
            data += chunk
    finally:
        os.close(handle)


def _read(path: str, schema: str) -> Optional[dict]:
    """The object of ``path`` if it is one of ``schema``; ``None`` when it is missing, is not a regular file or
    cannot be read."""
    try:
        value = jsjson.parse(_contents(path).decode('utf-8'))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and value.get('schema') == schema else None


def _write(path: str, value: Any) -> None:
    """``value`` as JSON replaces ``path`` atomically."""
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    data = jsjson.stringify(value).encode('utf-8')
    handle, temporary = tempfile.mkstemp(prefix=f'.{os.path.basename(path)}.', dir=directory)
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _unwritable(path: str, error: OSError) -> ExtensionsError:
    if isinstance(error, _NotRegular):
        return ExtensionsError('unwritable', f'{path} is not a regular file (a FIFO, a socket, a device or a '
                                             'directory); remove it, or name another data directory with --data-dir')
    return ExtensionsError('unwritable', f'{path} cannot be written ({error.strerror or error}); make the data '
                                         'directory writable, or name another with --data-dir')


@contextlib.contextmanager
def _locked() -> Iterator[None]:
    """The whole of a change of the enablement, one process at a time (``fcntl.flock`` on ``extensions/.lock``);
    ``ExtensionsError`` ``unwritable`` when the lock cannot be made."""
    path = os.path.join(_directory(), '.lock')
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # Opened without blocking (a FIFO put in its place blocks nothing) and used only when it is a regular file.
        handle = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOCTTY', 0),
                         0o600)
    except OSError as error:
        raise _unwritable(path, error) from None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise _NotRegular(f'{path} is not a regular file')
        os.set_blocking(handle, True)
        fcntl.flock(handle, fcntl.LOCK_EX)
    except OSError as error:
        os.close(handle)
        raise _unwritable(path, error) from None
    try:
        yield
    finally:
        os.close(handle)  # closing releases the lock


def _record(value: Any) -> bool:
    return (isinstance(value, dict) and isinstance(value.get('version'), str)
            and isinstance(value.get('location'), str) and (value.get('source') is None
                                                            or isinstance(value.get('source'), str)))


def _enablement(value: Any) -> Optional[dict[tuple[str, str], dict[str, dict]]]:
    """The enablement an object of the file holds, or ``None`` when any part of it is not what it should be."""
    if not isinstance(value, dict) or value.get('schema') != ENABLED_SCHEMA or not isinstance(
            value.get('environments'), list):
        return None
    found: dict[tuple[str, str], dict[str, dict]] = {}
    for environment in value['environments']:
        if not isinstance(environment, dict):
            return None
        prefix, executable = environment.get('prefix'), environment.get('executable')
        distributions = environment.get('distributions')
        if not (isinstance(prefix, str) and isinstance(executable, str) and isinstance(distributions, dict)
                and all(isinstance(name, str) and _record(record) for name, record in distributions.items())):
            return None
        if (prefix, executable) in found:  # an environment named twice: which is meant cannot be told
            return None
        found[(prefix, executable)] = {name: dict(record) for name, record in distributions.items()}
    return found


def _load_enabled() -> tuple[str, dict[tuple[str, str], dict[str, dict]]]:
    path = enabled_path()
    try:
        data = _contents(path)
    except FileNotFoundError:
        return 'missing', {}
    except OSError:
        return 'unreadable', {}
    try:
        found = _enablement(jsjson.parse(data.decode('utf-8')))
    except ValueError:
        found = None
    return ('unreadable', {}) if found is None else ('ok', found)


def enablement_state() -> str:
    """``missing`` (nothing is enabled), ``ok``, or ``unreadable``: the file is there and is not an enablement (it
    enables nothing, and ``enable`` and ``disable`` refuse to replace it)."""
    return _load_enabled()[0]


def read_enabled() -> dict[tuple[str, str], dict[str, dict]]:
    """The enablement: ``{(prefix, executable): {distribution: {version, location, source}}}``; nothing when the file
    is missing or cannot be read (``enablement_state``)."""
    return _load_enabled()[1]


def _changeable() -> dict[tuple[str, str], dict[str, dict]]:
    """The enablement to change (under ``_locked``); ``ExtensionsError`` ``enablement_unreadable`` when the file
    cannot be read, which is then left as it is."""
    state, found = _load_enabled()
    if state == 'unreadable':
        raise ExtensionsError('enablement_unreadable',
                              f'{enabled_path()} cannot be read as an enablement (a regular file of '
                              f'{ENABLED_SCHEMA}, each environment named once); it is left as it is: fix it, or move '
                              'it away to start with nothing enabled, then run the command again')
    return found


def _write_enabled(found: Mapping[tuple[str, str], Mapping[str, Mapping]]) -> None:
    environments = [{'prefix': prefix, 'executable': executable,
                     'distributions': {name: dict(found[(prefix, executable)][name])
                                       for name in sorted(found[(prefix, executable)])}}
                    for prefix, executable in sorted(found) if found[(prefix, executable)]]
    try:
        _write(enabled_path(), {'schema': ENABLED_SCHEMA, 'environments': environments})
    except OSError as error:
        raise _unwritable(enabled_path(), error) from None


# The probe.

def _end(process: subprocess.Popen) -> None:
    """Ends every process of the probe's session (what a plugin started in it included)."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        pass


def _take(handle: int, into: bytearray) -> Optional[bool]:
    """Reads what ``handle`` holds now into ``into``: ``False`` at its end, ``None`` when nothing is there yet."""
    found = None
    while True:
        try:
            chunk = os.read(handle, 1 << 16)
        except (BlockingIOError, InterruptedError):
            return found
        except OSError:
            return False
        if not chunk:
            return False
        into += chunk
        found = True
        if len(into) > _ANSWER_LIMIT:
            return False


def _collect(process: subprocess.Popen, answer: int, said: int,
             seconds: float) -> tuple[list[bytes], bytes, bytes, bool]:
    """``(lines, the rest, what it wrote, timed out)``: the whole lines of the answer's descriptor up to the answer,
    which is taken as soon as its line is whole (a preliminary line before it is not the answer); the probe's end is
    seen by its exit, not by the end of a descriptor, which a process it started may hold open."""
    deadline = time.monotonic() + seconds
    found, written = bytearray(), bytearray()
    lines: list[bytes] = []
    reading = {answer: found, said: written}
    with selectors.DefaultSelector() as selector:
        for handle in reading:
            os.set_blocking(handle, False)
            selector.register(handle, selectors.EVENT_READ)
        while True:
            exited = process.poll() is not None
            for handle in list(reading):
                if _take(handle, reading[handle]) is False:
                    del reading[handle]
                    selector.unregister(handle)
                if len(written) > 4 * _MESSAGE_LIMIT:
                    del written[:-4 * _MESSAGE_LIMIT]
            while b'\n' in found:
                end = found.index(b'\n')
                lines.append(bytes(found[:end]))
                del found[:end + 1]
                if not lines[-1].startswith(_PRELIMINARY):
                    return lines, bytes(found), bytes(written), False
            if len(found) > _ANSWER_LIMIT or exited:
                return lines, bytes(found), bytes(written), False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return lines, bytes(found), bytes(written), True
            if reading:
                selector.select(min(remaining, _TICK))
            else:
                time.sleep(min(remaining, _TICK))


def _run(root: str, executable: str, arguments: Sequence[str], seconds: float) -> dict:
    """The answer of the probe started with ``arguments`` in ``executable``, or ``ProbeError``. Bounded in time
    whatever the probe or a process it started does: the answer comes on a pipe of its own, what it writes is read
    as it comes and only its end kept, and once it answered, ended or ran past ``seconds``, its session is ended, it
    is given ``_GRACE`` to be reaped and every descriptor is closed; nothing waits for a descriptor's end."""
    return _started(root, executable, PROBE_SCRIPT, _ANSWER, arguments, seconds)


def _started(root: str, executable: str, script: str, schema: str, arguments: Sequence[str],
             seconds: float) -> dict:
    """``_run`` for the module ``script`` (the probe's, or the kit's, ``KIT_SCRIPT``), whose answer is of
    ``schema``."""
    with tempfile.TemporaryDirectory(prefix='eeglayoutlab-probe-') as cwd:
        # Its working directory is its temporary directory too (the loader's fresh bytecode prefix, and whatever a
        # plugin writes there), removed here however the probe ended.
        environment = {**launch.environment(root, script, os.environ), 'TMPDIR': cwd}
        answer_read, answer_write = os.pipe()
        said_read, said_write = os.pipe()
        command = [executable, '-u', *launch.target(root, script), '--answer-fd', str(answer_write),
                   *arguments]
        try:
            process = subprocess.Popen(command, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                                       stdout=said_write, stderr=said_write, start_new_session=True,
                                       pass_fds=(answer_write,))
        except OSError as error:
            for handle in (answer_read, said_read):
                os.close(handle)
            raise ProbeError('probe_failed', f'{executable} cannot be started: {error}') from None
        finally:
            for handle in (answer_write, said_write):
                os.close(handle)
        try:
            lines, rest, err, timed_out = _collect(process, answer_read, said_read, seconds)
        finally:
            _end(process)
            try:
                process.wait(timeout=_GRACE)
            except subprocess.TimeoutExpired:
                pass
            for handle in (answer_read, said_read):
                os.close(handle)
    said = err.decode('utf-8', 'replace')[-_MESSAGE_LIMIT:]
    who = 'the kit' if script == KIT_SCRIPT else 'the probe'
    preliminary = None
    for line in lines:
        if line.startswith(_PRELIMINARY):
            value = _answer_line(line, schema)
            preliminary = value if value is not None and value.get('preliminary') is True else preliminary
    line = lines[-1] if lines and not lines[-1].startswith(_PRELIMINARY) else None
    if line is None:
        if timed_out:
            raise ProbeError('timeout', f'{who} ran past {seconds:g} s: {said}', preliminary)
        if len(rest) > _ANSWER_LIMIT:
            raise ProbeError('probe_failed', f'{who}\'s answer is longer than {_ANSWER_LIMIT} bytes', preliminary)
        raise ProbeError('probe_failed', f'{who} exited with status {process.returncode} and no answer: {said}',
                         preliminary)
    answer = _answer_line(line, schema)
    if answer is None:
        raise ProbeError('probe_failed', f'{who} gave no answer: {said}', preliminary)
    return answer


def _answer_line(line: bytes, schema: str = _ANSWER) -> Optional[dict]:
    """A line of the probe's (or the kit's, of ``schema``), if it is one of its answers' objects."""
    try:
        value = jsjson.parse(line.decode('utf-8'))
    except ValueError:
        return None
    return value if isinstance(value, dict) and value.get('schema') == schema else None


def _asked(root: str, executable: str, mode: str, request: Mapping[str, Any], seconds: float) -> dict:
    """The answer of a probe of ``mode`` given ``request`` (a JSON file it reads, removed after)."""
    handle, path = tempfile.mkstemp(prefix='eeglayoutlab-request-', suffix='.json')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            stream.write(jsjson.stringify(dict(request)))
        return _run(root, executable, [mode, '--request', path], seconds)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _digest(value: Any) -> str:
    return hashlib.sha256(jsjson.stringify(value).encode('utf-8')).hexdigest()


def _file_digest(path: str) -> Optional[str]:
    """The SHA-256 of a regular file's bytes (opened without blocking, read only when it is one)."""
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0))
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None
        found = hashlib.sha256()
        while True:
            chunk = os.read(handle, 1 << 20)
            if not chunk:
                return found.hexdigest()
            found.update(chunk)
    except OSError:
        return None
    finally:
        os.close(handle)


def _host_files(root: str) -> list:
    """The host's modules that the probe and the check of declarations run beyond the probe's closure, by their
    bytes: ``eeglayoutlab.plugins`` of the code tree (a plugin imports it in the probe) and the service's own, the
    checks of a declaration (``options``) and the JSON they read it with (``jsjson``)."""
    package = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    found: list = []
    for place in (os.path.join(launch.code_tree(root), 'eeglayoutlab', 'plugins'), os.path.join(package, 'plugins')):
        try:
            names = sorted(os.listdir(place))
        except OSError:
            names = []
        found += [[os.path.join(place, name), _file_digest(os.path.join(place, name))] for name in names
                  if name.endswith('.py')]
    for module in (options, jsjson):
        path = os.path.abspath(module.__file__)
        found.append([path, _file_digest(path)])
    return found


def _probe_code(root: str) -> str:
    """The probe's code: its code tree, the digests of its import closure there, and the host's modules that it and
    the check of declarations run besides (``_host_files``)."""
    from .identity import IdentityError, code_digests

    try:
        digests: Any = code_digests(root, PROBE)
    except IdentityError:
        digests = None
    return _digest([launch.code_tree(root), digests, _host_files(root)])


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _witness(answer: Mapping) -> Optional[dict]:
    if not all(_strings(answer.get(key)) for key in ('files', 'directories', 'metadata', 'missing')):
        return None
    return {key: list(answer[key]) for key in ('files', 'directories', 'metadata', 'missing')}


# The catalog file: a cache, each part of which is checked when it is read, and read again when it is not what it
# should be.

def _catalog_file() -> dict:
    value = _read(catalog_path(), CATALOG_SCHEMA)
    if value is None or not isinstance(value.get('environments'), list):
        return {'schema': CATALOG_SCHEMA, 'environments': []}
    return value


def _kept(executable: str) -> list[dict]:
    """The environments the catalog keeps for ``executable``."""
    return [environment for environment in _catalog_file()['environments']
            if isinstance(environment, dict) and environment.get('executable') == executable
            and isinstance(environment.get('prefix'), str)]


def _listing(value: Any) -> Optional[dict]:
    """A kept listing, if every part of it is what a listing holds."""
    if not isinstance(value, dict) or not isinstance(value.get('entries'), list):
        return None
    entries = _entries(value['entries'])
    if len(entries) != len(value['entries']) or not _strings(value.get('installed')) \
            or not _strings(value.get('startup')) or not isinstance(value.get('unreadable'), list) \
            or not all(isinstance(item, dict) and isinstance(item.get('distribution'), str)
                       and isinstance(item.get('message', ''), str) for item in value['unreadable']):
        return None
    return {'entries': entries, 'installed': list(value['installed']), 'unreadable': list(value['unreadable']),
            'startup': list(value['startup'])}


def _result(item: Mapping, result: Any) -> bool:
    """Whether a kept result of loading ``item`` is one the probe and ``_answered`` give (a ready one's entry, with
    its digests, and its declaration checked again: an entry of an earlier form, such as one without
    ``declaration_sha256``, is loaded again)."""
    if not isinstance(result, dict):
        return False
    if not all(result.get(key) is None or isinstance(result.get(key), str) for key in ('detail', 'at', 'message')):
        return False
    status = result.get('status')
    if status == 'refused':
        return result.get('reason') in REFUSED_REASONS
    if status != 'ready':
        return False
    if not (isinstance(result.get('entry'), dict) and isinstance(result.get('findings'), list)
            and all(isinstance(result.get(key), str) and _HEX.fullmatch(result[key])
                    for key in ('code_sha256', 'identity_sha256'))):
        return False
    if design_result._entry_digests(result['entry']) != (result['code_sha256'], result['identity_sha256']):
        return False
    try:
        declaration = _declared(item['group'], item['name'], result.get('declaration'))
    except ValueError:
        return False
    return jsjson.parse(declaration.text) == result.get('declaration')


def _declared(group: Any, name: Any, document: Any) -> Any:
    """``options.check_declaration`` as the host accepts a plugin's declaration: with the home directory of this
    process refused in every text (``home``), as the worker refuses it in ``describe()``
    (``running.describe_refusal``), besides the rule of a path every check makes. A probe's answer, a kept answer read
    again and every selection (the service's, the command line's and the Python interface's, ``checked_selection``)
    go through it, so a declaration that names a path is refused at the probe and is never ready (the adversarial
    round of plan 0006, T7)."""
    return options.check_declaration(group, name, document, home=os.path.expanduser('~'))


def _probe_record(probe: Any) -> bool:
    """Whether a kept answer has every part an answer is kept with, its witness and that witness's stamp among them
    (an answer that has none is never kept)."""
    if not isinstance(probe, dict) or not isinstance(probe.get('key'), str) or not _strings(probe.get('path')):
        return False
    if not all(isinstance(probe.get(key), str) for key in ('site', 'listing', 'stamp')):
        return False
    witness = probe.get('witness')
    return isinstance(witness, dict) and _witness(witness) is not None


def _records(environment: Mapping) -> list[dict]:
    """The kept answers of a kept environment that have every part they are kept with."""
    probes = environment.get('probes')
    return [probe for probe in probes if _probe_record(probe)] if isinstance(probes, list) else []


def _store(prefix: str, executable: str, record: dict) -> None:
    """Keeps ``record`` as the environment's in the catalog; a catalog that cannot be written is left as it is."""
    with _WRITING:
        environments = [environment for environment in _catalog_file()['environments']
                        if isinstance(environment, dict) and not (environment.get('prefix') == prefix
                                                                  and environment.get('executable') == executable)]
        environments.append({'prefix': prefix, 'executable': executable, **record})
        environments.sort(key=lambda environment: (str(environment.get('prefix')),
                                                   str(environment.get('executable'))))
        try:
            _write(catalog_path(), {'schema': CATALOG_SCHEMA, 'environments': environments})
        except OSError:
            pass


# Statuses.

def _plugin_name(name: Any) -> bool:
    try:
        options.check_name(name)
    except ValueError:
        return False
    return True


def _entries(listing: Any) -> list[dict]:
    """The well-formed entries of a probe's listing."""
    found = []
    for entry in listing if isinstance(listing, list) else ():
        if (isinstance(entry, dict) and entry.get('group') in GROUPS
                and all(isinstance(entry.get(key), str) for key in ('name', 'distribution', 'target', 'location'))
                and all(entry.get(key) is None or isinstance(entry.get(key), str) for key in ('version', 'source'))):
            found.append({key: entry.get(key) for key in _LISTED})
    return found


def _differs(record: Mapping, entry: Mapping) -> bool:
    return [record['version'], record['location'], record.get('source')] != [entry['version'], entry['location'],
                                                                              entry['source']]


def _statuses(entries: Sequence[Mapping], records: Mapping[str, Mapping]) -> list[dict]:
    """Each entry with what its metadata and the enablement say (the module's "Statuses and reasons"); ``status``
    ``None`` for one to load."""
    counts = collections.Counter((entry['group'], entry['name']) for entry in entries)
    found = []
    for entry in entries:
        item = dict(entry)
        record = records.get(entry['distribution'])
        item['enabled'] = record is not None
        if counts[(entry['group'], entry['name'])] > 1:
            item.update(status='refused', reason='duplicate')
        elif not _plugin_name(entry['name']):
            item.update(status='refused', reason='name')
        elif entry['version'] is None:
            item.update(status='refused', reason='metadata')
        elif record is None:
            item.update(status='disabled', reason='not_enabled')
        elif _differs(record, entry):
            item.update(status='disabled', reason='changed')
        else:
            item['status'] = None
        found.append(item)
    return found


def _key(item: Mapping) -> str:
    return jsjson.stringify([item[key] for key in _LISTED])


def _answered(item: Mapping, answer: Mapping) -> dict:
    """What a load's answer says of ``item``: its status, reason and what goes with them, and its checked
    declaration when it is ready."""
    status, reason = answer.get('status'), answer.get('reason')
    if status == 'ready':
        try:
            declaration = _declared(item['group'], item['name'], answer.get('declaration'))
        except ValueError as error:
            return {'status': 'refused', 'reason': 'declaration', 'detail': getattr(error, 'code', 'declaration'),
                    'at': getattr(error, 'at', ''), 'message': str(error)[:_MESSAGE_LIMIT]}
        result = {'status': 'ready', 'declaration': jsjson.parse(declaration.text)}
        for key in ('entry', 'code_sha256', 'identity_sha256', 'findings'):
            result[key] = answer.get(key)
        if not _result(item, result):
            return {'status': 'refused', 'reason': 'probe_failed', 'message': 'the probe gave an incomplete answer'}
        return result
    if (status, reason) == ('disabled', 'changed') or (status == 'refused' and reason in REFUSED_REASONS):
        result = {'status': status, 'reason': reason}
        for key in ('detail', 'at', 'message'):
            if isinstance(answer.get(key), str):
                result[key] = answer[key][:_MESSAGE_LIMIT]
        return result
    return {'status': 'refused', 'reason': 'probe_failed', 'message': 'the probe gave an answer of no status'}


_CHANGING = {'status': 'refused', 'reason': 'changed_during_probe',
             'message': 'the environment, or the files the entry was read from, changed while it was loaded, twice'}


def _environments(answer: Mapping) -> Optional[list[tuple[list[str], str]]]:
    """The import path and site stamp a probe took when it started and at its end (``environments``)."""
    given = answer.get('environments')
    if not isinstance(given, list) or len(given) != 2:
        return None
    found = []
    for environment in given:
        if not isinstance(environment, dict) or not _strings(environment.get('path')) \
                or not isinstance(environment.get('site'), str):
            return None
        found.append((list(environment['path']), environment['site']))
    return found


def _settled(answer: Mapping, now: Mapping[str, Any]) -> bool:
    """Whether a probe read the environment of the reading throughout: its import path and site stamp when it started
    and at its end are those of ``now``, the reading's ``identify``."""
    found = _environments(answer)
    return found is not None and all(environment == (list(now['path']), now['site']) for environment in found)


def _load(root: str, environment: tuple[str, str], item: Mapping, seconds: float,
          now: Mapping[str, Any]) -> tuple[dict, Optional[dict], bool]:
    """``(result, kept, settled)`` of one load of ``item`` in a probe of its own. The enablement is read first, before
    every load (one that waited its turn, or is tried again, for an entry disabled meanwhile loads nothing).

    ``kept`` (``path``, ``site``, ``witness`` and ``stamp``, all the probe's own) is ``None`` for an answer not to be
    kept: one of no witness, one that is not ``settled``, and a probe that timed out or failed before it said what it
    resolved (it read nothing it stamped; it is loaded again at the next reading). A probe that timed out or failed
    after its preliminary line is kept under that line, as an answer is: its witness's stamp certifies the bytes the
    failed run resolved. ``settled`` is false when the probe did not read the reading's environment throughout
    (``_settled``) or the stamps it took of its witness differ: the caller loads it once more, and no more."""
    prefix, executable = environment
    record = read_enabled().get((prefix, executable), {}).get(item['distribution'])
    if record is None:
        return {'status': 'disabled', 'reason': 'not_enabled'}, None, True
    if _differs(record, item):
        return {'status': 'disabled', 'reason': 'changed'}, None, True
    arguments = ['load', item['distribution'], item['group'], item['name'], '--version', item['version'],
                 '--location', item['location']]
    if item['source'] is not None:
        arguments += ['--source', item['source']]
    try:
        answer = _run(root, executable, arguments, seconds)
        result = _answered(item, answer)
    except ProbeError as error:
        result = {'status': 'refused', 'reason': error.reason, 'message': error.message}
        if error.preliminary is None:
            return result, None, True
        answer = error.preliminary
    if not _settled(answer, now):
        return result, None, False
    witness, given = _witness(answer), answer.get('stamps')
    if witness is None:  # an answer of no witness (``disabled``): the entry is not the one listed
        return result, None, True
    if not (_strings(given) and len(given) == 2 and given[0] == given[1]):
        return result, None, False
    path, site = (_environments(answer) or [([], '')])[0]
    return result, {'path': path, 'site': site, 'witness': witness, 'stamp': given[0]}, True


def _fresh(probe: Any, item: Mapping, now: Mapping[str, Any], listed: str, current: Optional[str]) -> bool:
    """Whether a kept answer of ``item`` holds: whole (``_probe_record``), kept under the import path, site stamp and
    listing of ``now`` (the environment's ``identify``) and ``listed``, no module it found missing found now, and its
    witness's stamp now, ``current``, the one it was kept with."""
    if not _probe_record(probe) or not _result(item, probe.get('result')):
        return False
    if probe['path'] != list(now['path']) or probe['site'] != now['site'] or probe['listing'] != listed:
        return False
    if set(probe['witness']['missing']) & now['found']:
        return False
    return current is not None and current == probe['stamp']


def _stamps(root: str, executable: str, witnesses: Sequence[Mapping]) -> list[Optional[str]]:
    """The stamp of each witness now, read by a probe (``stamp``); ``None`` for each when it cannot be."""
    try:
        found = _asked(root, executable, 'stamp', {'witnesses': list(witnesses)}, READ_SECONDS).get('stamps')
    except ProbeError:
        found = None
    if not isinstance(found, list) or len(found) != len(witnesses):
        return [None] * len(witnesses)
    return [stamp if isinstance(stamp, str) else None for stamp in found]


def _identify(root: str, executable: str, request: Optional[Mapping[str, Any]] = None) -> dict:
    """The environment of ``executable`` now (the probe's ``identify``): ``prefix``, ``path``, ``site``, and, of
    ``request``, ``found`` (a set) and ``stamps``."""
    if request:
        answer = _asked(root, executable, 'identify', request, READ_SECONDS)
    else:
        answer = _run(root, executable, ['identify'], READ_SECONDS)
    prefix, path, site = answer.get('prefix'), answer.get('path'), answer.get('site')
    found, given = answer.get('found', []), answer.get('stamps', [])
    if not isinstance(prefix, str) or not _strings(path) or not isinstance(site, str) or not _strings(found) \
            or not isinstance(given, list):
        raise ProbeError('probe_failed', 'the probe gave no environment')
    return {'prefix': prefix, 'path': list(path), 'site': site, 'found': set(found),
            'stamps': [stamp if isinstance(stamp, str) else None for stamp in given]}


def environment_catalog(root: str, python: str, roles: Sequence[str] = ROLES, *, refresh: Any = False,
                        write: bool = True, seconds: Optional[float] = None) -> dict:
    """The catalog of one environment: ``executable``, ``roles``, ``prefix``, ``entries`` (each with ``group``,
    ``name``, ``distribution``, ``version``, ``target``, ``location``, ``source``, ``enabled``, ``status``,
    ``reason`` and what goes with them), ``installed`` (the distributions' names), ``unreadable``, ``startup`` (the
    path files that run code at every start of the interpreter), ``elsewhere`` (other executables of the same
    environment that distributions are enabled under) and ``enablement`` (``enablement_state``); or ``error``
    (``ENVIRONMENT_ERRORS``) and ``message`` when it cannot be listed. ``refresh``: ``True`` reads
    everything again, a set of distributions' names loads their entries again. ``write``: keep what was read."""
    executable = executable_path(python)
    guard = _environment_probe_lock(root, executable) if refresh is False and write else None
    with (guard.lock if guard is not None else contextlib.nullcontext()):
        return _environment_catalog_unlocked(
            root, executable, roles, refresh=refresh, write=write, seconds=seconds
        )


def _environment_catalog_unlocked(root: str, executable: str, roles: Sequence[str], *,
                                  refresh: Any = False, write: bool = True,
                                  seconds: Optional[float] = None) -> dict:
    state, enabled = _load_enabled()
    head: dict[str, Any] = {'executable': executable, 'roles': list(roles), 'enablement': state}
    empty = {'entries': [], 'installed': [], 'unreadable': [], 'startup': [], 'elsewhere': []}
    candidates = [] if refresh is True else _kept(executable)
    # What the kept answers need checked now: the modules they found missing, and their witnesses' stamps.
    witnesses: dict[str, dict] = {}
    missing: set[str] = set()
    for environment in candidates:
        for probe in _records(environment):
            witnesses.setdefault(jsjson.stringify(probe['witness']), probe['witness'])
            missing.update(probe['witness']['missing'])
    asked = list(witnesses)
    request = {'missing': sorted(missing), 'witnesses': [witnesses[key] for key in asked]} if asked or missing \
        else None
    code = _probe_code(root)
    # The listing is kept only when the probe that listed read the environment of the reading's ``identify``
    # throughout; else the environment is identified and listed once more, and then it cannot be listed.
    listing: Optional[dict] = None
    elsewhere: list[str] = []
    kept: Optional[dict] = None
    for _attempt in range(2):
        try:
            now = _identify(root, executable, request)
        except ProbeError as error:
            return {**head, 'prefix': None, 'error': error.reason, 'message': error.message, **empty}
        prefix, path, site = now['prefix'], now['path'], now['site']
        head['prefix'] = prefix
        elsewhere = sorted(other for (held, other), distributions in enabled.items()
                           if held == prefix and other != executable and distributions)
        kept = next((environment for environment in candidates if environment['prefix'] == prefix
                     and environment.get('code') == code), None)
        listing = _listing(kept.get('listing')) if kept is not None and kept.get('path') == path \
            and kept.get('site') == site else None
        if listing is not None:
            break
        try:
            answer = _run(root, executable, ['list'], READ_SECONDS)
        except ProbeError as error:
            return {**head, 'error': error.reason, 'message': error.message, **empty, 'elsewhere': elsewhere}
        if _settled(answer, now):
            listing = {'entries': _entries(answer.get('entries')),
                       'installed': [name for name in answer.get('installed', []) if isinstance(name, str)],
                       'unreadable': [item for item in answer.get('unreadable', []) if isinstance(item, dict)],
                       'startup': [name for name in answer.get('startup', []) if isinstance(name, str)]}
            break
    if listing is None:
        return {**head, 'error': 'changed_during_probe',
                'message': 'the environment changed while it was listed, twice; list it again', **empty,
                'elsewhere': elsewhere}
    current = dict(zip(asked, now['stamps'])) if len(now['stamps']) == len(asked) else {}
    records = enabled.get((prefix, executable), {})
    listed = _digest(listing)
    items = _statuses(listing['entries'], records)
    probes = {probe['key']: probe for probe in (_records(kept) if kept is not None else [])}
    renewed = set(refresh) if isinstance(refresh, (set, frozenset, list, tuple)) else set()
    loading = [item for item in items if item['status'] is None]
    # Of each entry loaded: its ``result``, the ``record`` kept (``None`` when it is not), and whether its answer
    # was ``settled``.
    results: dict[str, dict] = {}
    pending = []
    for item in loading:
        key, probe = _key(item), probes.get(_key(item))
        stamp = current.get(jsjson.stringify(probe['witness'])) if probe is not None else None
        if item['distribution'] not in renewed and _fresh(probe, item, now, listed, stamp):
            results[key] = {'result': probe['result'], 'record': probe, 'settled': True}
        else:
            pending.append(item)
    limit = LOAD_SECONDS if seconds is None else seconds

    def load_all(chosen: Sequence[Mapping]) -> None:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(PARALLEL, len(chosen)))) as pool:
            answers = list(pool.map(lambda item: _load(root, (prefix, executable), item, limit, now), chosen))
        for item, (result, kept_as, settled) in zip(chosen, answers):
            record = None if kept_as is None else {'key': _key(item), 'result': result, 'listing': listed, **kept_as}
            results[_key(item)] = {'result': result, 'record': record, 'settled': settled}

    def unsettled(chosen: Sequence[Mapping]) -> list[Mapping]:
        """Of ``chosen``, those whose answer did not settle, or is to be kept with a stamp that is not its files'
        now."""
        held = [item for item in chosen if results[_key(item)]['record'] is not None]
        now_stamps = _stamps(root, executable, [results[_key(item)]['record']['witness'] for item in held]) \
            if held else []
        moved = {_key(item) for item, stamp in zip(held, now_stamps) if stamp != results[_key(item)]['record']['stamp']}
        return [item for item in chosen if not results[_key(item)]['settled'] or _key(item) in moved]

    if pending:
        load_all(pending)
        # Each entry is loaded twice at most: once more when its answer did not settle, and then refused.
        again = unsettled(pending)
        if again:
            load_all(again)
            for item in unsettled(again):
                results[_key(item)].update(result=dict(_CHANGING), record=None)
    for item in loading:
        item.update(results[_key(item)]['result'])
    if write:
        kept_probes = [results[_key(item)]['record'] for item in loading if results[_key(item)]['record'] is not None]
        _store(prefix, executable, {'code': code, 'path': path, 'site': site, 'listing': listing,
                                    'probes': kept_probes})
    return {**head, 'entries': items, 'installed': list(listing['installed']),
            'unreadable': list(listing['unreadable']), 'startup': list(listing['startup']), 'elsewhere': elsewhere}


def catalog(root: str, environments: Iterable[tuple[str, Sequence[str]]], *, refresh: Any = False,
            write: bool = True) -> list[dict]:
    """The catalog of each environment ``(executable, roles)`` (``environment_catalog``)."""
    return [environment_catalog(root, python, roles, refresh=refresh, write=write) for python, roles in environments]


# Enablement.

def _installed_entries(environments: Sequence[Mapping], distribution: str) -> list[tuple[Mapping, list[dict]]]:
    """Of each environment that could be listed, the entries of ``distribution``; ``ExtensionsError`` when no
    environment has the distribution, or none declares an entry point of it."""
    readable = [environment for environment in environments if not environment.get('error')]
    if not readable:
        failed = environments[0] if environments else {'error': 'probe_failed', 'executable': '', 'message': ''}
        raise ExtensionsError(failed['error'], f'{failed["executable"]} cannot be probed: {failed.get("message", "")}'
                              .rstrip(': '))
    holding = [(environment, [item for item in environment['entries'] if item['distribution'] == distribution])
               for environment in readable]
    if not any(entries for _, entries in holding):
        if any(distribution in environment.get('installed', ()) for environment in readable):
            raise ExtensionsError('no_entry_points', f'{distribution} declares no entry point of '
                                                     f'{", ".join(f"eeglayoutlab.{group}" for group in GROUPS)}')
        raise ExtensionsError('not_installed', f'no distribution {distribution} is installed in '
                                               + ', '.join(environment['executable'] for environment in environments))
    return [(environment, entries) for environment, entries in holding if entries]


def enable(root: str, environments: Sequence[tuple[str, Sequence[str]]], distribution: str) -> list[dict]:
    """Enables ``distribution`` in every environment of ``environments`` that has entry points of it, as it is
    installed there (version, location, source), and gives the catalogs after. The environments are probed first;
    the enablement is then read, changed and written under ``_locked``, so that commands at once lose none of their
    changes."""
    distribution = normalized_name(distribution)
    if enablement_state() == 'unreadable':
        _changeable()
    listed = catalog(root, environments)
    holding = _installed_entries(listed, distribution)
    for environment, entries in holding:
        if entries[0]['version'] is None:
            raise ExtensionsError('metadata', f'the metadata of {distribution} cannot be read in '
                                              f'{environment["executable"]}')
    with _locked():
        found = _changeable()
        for environment, entries in holding:
            entry = entries[0]
            found.setdefault((environment['prefix'], environment['executable']), {})[distribution] = {
                'version': entry['version'], 'location': entry['location'], 'source': entry['source']}
        _write_enabled(found)
    return catalog(root, environments, refresh={distribution})


def disable(root: str, environments: Sequence[tuple[str, Sequence[str]]], distribution: str) -> list[dict]:
    """Disables ``distribution`` in every environment of ``environments`` (``ExtensionsError`` ``not_enabled`` when
    it is enabled in none), and gives the catalogs after; the environments are identified first, and the change is
    made under ``_locked`` (``enable``)."""
    distribution = normalized_name(distribution)
    if enablement_state() == 'unreadable':
        _changeable()
    identified: list[tuple[str, Optional[str]]] = []
    for python, _roles in environments:
        executable = executable_path(python)
        try:
            identified.append((executable, _identify(root, executable)['prefix']))
        except ProbeError:  # an environment that no longer starts: its records under this executable
            identified.append((executable, None))
    with _locked():
        found = _changeable()
        removed = False
        for executable, prefix in identified:
            prefixes = [prefix] if prefix is not None else [held for held, other in found if other == executable]
            for each in prefixes:
                held = found.get((each, executable), {})
                if distribution in held:
                    del held[distribution]
                    removed = True
        if not removed:
            raise ExtensionsError('not_enabled', f'{distribution} is not enabled in '
                                                 + ', '.join(executable for executable, _ in identified))
        _write_enabled(found)
    return catalog(root, environments)


def check(root: str, environments: Sequence[tuple[str, Sequence[str]]], distribution: str,
          group: Optional[str] = None, name: Optional[str] = None, *,
          kit: bool = False) -> list[tuple[dict, list[dict]]]:
    """The checks of ``distribution``'s entries (or its entry ``name`` of ``group``) in each environment: the
    resolver's report (``report``, ``refusals``, ``findings``), which imports nothing, and, when it is enabled there,
    a fresh load and the check of its declaration (the entry's ``status`` and ``reason``). An entry that is not loaded
    (``disabled``) is not checked: the command says so and does not pass (``cli/plugins.py``).

    With ``kit``, an entry that is ``ready`` and that the resolver finds nothing in is then given the whole
    conformance kit (``eeglayoutlab.plugins.testing``, plan 0006, slice 11), started as the probe is in its
    environment, with ``KIT_SECONDS``: ``kit``, its checks (``check``, ``passed``, ``message``) in order, or
    ``kit_error`` when it gave none (``timeout``, ``probe_failed``, or what it said)."""
    distribution = normalized_name(distribution)
    listed = catalog(root, environments, refresh={distribution})
    checked = []
    for environment, entries in _installed_entries(listed, distribution):
        chosen = [item for item in entries if group is None or (item['group'], item['name']) == (group, name)]
        if not chosen:
            raise ExtensionsError('not_an_entry', f'{distribution} declares no entry point {name} of '
                                                  f'eeglayoutlab.{group}')
        for item in chosen:
            try:
                read = _run(root, environment['executable'], ['resolve', distribution, item['group'], item['name']],
                            READ_SECONDS)
            except ProbeError as error:
                item.update(report=None, refusals=[], findings=[], read_error=error.reason)
                continue
            item.update(report=read.get('report'), refusals=read.get('refusals') or [],
                        findings=read.get('findings') or [])
            if kit and item.get('status') == 'ready' and not item['refusals'] and not item['findings']:
                _kit(root, environment['executable'], item)
        checked.append((environment, chosen))
    return checked


def _kit(root: str, executable: str, item: dict) -> None:
    """The kit's checks of the entry ``item`` in ``executable`` (``check``), into ``item``."""
    try:
        answer = _started(root, executable, KIT_SCRIPT, _KIT_ANSWER,
                          ['--seconds', f'{KIT_SECONDS:g}', item['distribution'], item['group'], item['name']],
                          KIT_SECONDS)
    except ProbeError as error:
        item['kit_error'] = f'{error.reason}: {error.message}'
        return
    entries = answer.get('entries')
    found = entries[0] if isinstance(entries, list) and len(entries) == 1 and isinstance(entries[0], dict) else None
    checks = found.get('checks') if found is not None else None
    if not isinstance(checks, list) or not checks or not all(
            isinstance(one, dict) and isinstance(one.get('check'), str) and isinstance(one.get('passed'), bool)
            and isinstance(one.get('message'), str) for one in checks):
        item['kit_error'] = str(answer.get('error') or 'the kit gave no checks')
        return
    item['kit'] = [{'check': one['check'], 'passed': one['passed'], 'message': one['message']} for one in checks]
    if isinstance(found.get('note'), str):
        # What the entry's PASS line adds: a format that reads and does not write is checked on malformed input only.
        item['kit_note'] = found['note']


# What is listed.

def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _public_builtin(item: Mapping) -> dict:
    declaration = item['declaration']
    if item['group'] == 'coordinate_formats':  # labels, suffixes and directions (the plan's departures, slice 4)
        declaration = {key: declaration[key] for key in ('label', 'read', 'suffixes', 'write')}
    shown = {'group': item['group'], 'name': item['name'], 'builtin': True, 'declaration': _plain(declaration)}
    if 'value' in item:
        shown['value'] = _plain(item['value'])
    return shown


def shown(value: Any) -> Any:
    """``value`` as the route may give it: a string that is too long (``PUBLIC_LIMIT``), holds a control or format
    character, a path's separator or the home directory, or starts as a path does (absolute, ``~``, ``.``) is
    ``WITHHELD``; ``None`` stays ``None``."""
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > PUBLIC_LIMIT:
        return WITHHELD
    if any(unicodedata.category(character)[0] in 'CZ' and character != ' ' for character in value):
        return WITHHELD
    if any(separator in value for separator in ('/', '\\', os.sep)) or value.startswith(('~', '.')) \
            or os.path.isabs(value):
        return WITHHELD
    home = os.path.expanduser('~')
    if len(home) > 1 and home in value:
        return WITHHELD
    return value


def public(environments: Iterable[Mapping]) -> list[dict]:
    """The environments as ``GET /api/extensions`` lists them: no path, no message, and each string of an entry
    as ``shown`` gives it (the module's "What is listed")."""
    listed_all = []
    for environment in environments:
        listed: dict[str, Any] = {'roles': list(environment['roles'])}
        if environment.get('error'):
            listed['error'] = environment['error'] if environment['error'] in ENVIRONMENT_ERRORS else 'probe_failed'
        plugins = []
        for item in sorted(environment['entries'], key=lambda item: (GROUPS.index(item['group']), item['name'],
                                                                     item['distribution'])):
            status = item['status'] if item['status'] in STATUSES else 'refused'
            plugin: dict[str, Any] = {'group': item['group'], 'name': shown(item['name']), 'builtin': False,
                                      'distribution': shown(item['distribution']), 'version': shown(item['version']),
                                      'status': status}
            if status == 'ready':
                plugin['declaration'] = item['declaration']
            else:
                plugin['reason'] = item['reason'] if item.get('reason') in REASONS else 'probe_failed'
                for key in ('detail', 'at'):
                    if item.get(key):
                        plugin[key] = shown(item[key])
            plugins.append(plugin)
        listed['plugins'] = plugins
        listed_all.append(listed)
    return listed_all


def route_document(root: str, runtime: Any, no_plugins: bool = False) -> dict:
    """``GET /api/extensions`` (``eeglayoutlab-extensions/1``): the interface's version, whether plugins are on
    (``serve --no-plugins`` turns them off, and nothing is probed), the built-ins, and each environment's plugins."""
    from ..plugins import API_VERSION

    environments = [] if no_plugins else public(catalog(root, interpreters(runtime)))
    return {'schema': ROUTE_SCHEMA, 'api_version': API_VERSION, 'plugins': not no_plugins,
            'builtins': [_public_builtin(item) for item in BUILTINS], 'environments': environments}


def disagreements(environments: Sequence[Mapping]) -> list[str]:
    """``group:name`` of each plugin that the environments do not agree on: ready in one and not in another, or
    ready in two with different identities."""
    readable = [environment for environment in environments if not environment.get('error')]
    if len(readable) < 2:
        return []
    ready = [{f'{item["group"]}:{item["name"]}': item.get('identity_sha256') for item in environment['entries']
              if item['status'] == 'ready'} for environment in readable]
    keys = sorted(set().union(*ready))
    return [key for key in keys if len({found.get(key) for found in ready}) > 1]


# Selection (plan 0006, slice 7): the plugins a request selects, read again whenever its key is formed.

SELECTION_REASONS = ('plugins_off', 'host_mismatch', 'unavailable', 'missing', 'duplicate', 'disabled', 'refused',
                     'bounds', 'options')
_SELECTION_TEXTS = {
    'plugins_off': '本服务以 --no-plugins 启动，不使用插件',
    'host_mismatch': '服务与代码树中的插件接口不同，插件请求无法由同一接口检查和计算',
    'unavailable': '无法探查计算解释器中的插件',
    'missing': '计算解释器中没有安装该插件',
    'duplicate': '计算解释器中有两个同名插件，均不使用',
    'disabled': '插件未启用，或启用后其安装已变化',
    'refused': '插件未通过发现检查',
    'bounds': '插件不用于该请求（动作、头模或电极数超出其声明）',
    'options': '插件选项无效',
}
# What the worker is given (``adapters.extensions.running.PAYLOAD_SCHEMA``).
PAYLOAD_SCHEMA = 'eeglayoutlab-worker-extensions/1'


class PluginSelectionError(ExtensionsError):
    """A plugin a request selects that cannot be used: ``reason`` (``SELECTION_REASONS``), the plugin's ``key``
    (``<group>:<name>``), the interpreter's ``role`` and a ``detail``; the message is public (no path). Public as
    ``eeglayoutlab.api.PluginSelectionError`` (plan 0007, S3); ``SelectionError`` is its internal alias."""

    def __init__(self, reason: str, key: str, role: str, detail: str = ''):
        self.key, self.role, self.detail = key, role, detail
        given = f'，{shown(detail)}' if detail else ''
        super().__init__(reason, f'{_SELECTION_TEXTS[reason]}（插件 {shown(key)}，原因 {reason}{given}，解释器 {role}）')

    def __reduce__(self) -> tuple:
        # Its args hold the message only: a pickle (a refusal in a worker process) needs the constructor's.
        return type(self), (self.reason, self.key, self.role, self.detail), self.__dict__


SelectionError = PluginSelectionError


@dataclasses.dataclass(frozen=True)
class Selection:
    """One selected plugin: its ``key``, ``group`` and ``name``, its canonical ``options`` (``CanonicalOptions``), its
    identity ``entry`` with ``code_sha256`` and ``identity_sha256``, its checked ``declaration`` (the canonical
    document, as JSON values), and the installed distribution it was read from (``distribution``, ``version``,
    ``location``, ``source``, ``target``)."""
    key: str
    group: str
    name: str
    options: Any
    entry: Mapping[str, Any]
    code_sha256: str
    identity_sha256: str
    declaration: Mapping[str, Any]
    distribution: str
    version: str
    location: str
    source: Optional[str]
    target: str


@dataclasses.dataclass(frozen=True)
class Selected:
    """The plugins of one request in one environment (``role``, ``prefix``, ``executable``), in key order, and the
    enablement file they were read under (``enabled``)."""
    role: str
    prefix: str
    executable: str
    enabled: str
    plugins: tuple[Selection, ...]

    def extensions(self) -> dict:
        """The identity's ``extensions``: ``{key: entry}``, keys in UTF-16 order."""
        return {item.key: _plain(item.entry) for item in self.plugins}

    def get(self, key: str) -> Selection:
        return next(item for item in self.plugins if item.key == key)

    def payload(self) -> str:
        """``EEGLAYOUTLAB_EXTENSIONS`` for the job's worker."""
        return jsjson.stringify({
            'schema': PAYLOAD_SCHEMA, 'enabled': self.enabled, 'prefix': self.prefix, 'executable': self.executable,
            'plugins': [{'key': item.key, 'group': item.group, 'name': item.name, 'distribution': item.distribution,
                         'version': item.version, 'location': item.location, 'source': item.source,
                         'target': item.target, 'entry': _plain(item.entry), 'code_sha256': item.code_sha256,
                         'identity_sha256': item.identity_sha256, 'declaration': _plain(item.declaration)}
                        for item in self.plugins]})


def _utf16_key(text: str) -> bytes:
    return text.encode('utf-16-be', 'surrogatepass')


def worker_death(payload: Any, code: Optional[int], signal: Optional[str]) -> Optional[tuple[list, str]]:
    """For a worker that ended with an exit status other than 0 and no error line, while the plugins of ``payload``
    (its ``EEGLAYOUTLAB_EXTENSIONS``, ``Selected.payload``) were selected: their keys as a route may give them
    (``shown``) and the exit's cause, the signal or ``exit N``; ``None`` when no plugin was selected. The worker does
    not say which plugin call was under way, so with several plugins all are named (plan 0007, slice 4)."""
    try:
        value = jsjson.parse(payload) if isinstance(payload, str) else None
    except ValueError:
        value = None
    plugins = value.get('plugins') if isinstance(value, dict) else None
    keys = [shown(item['key']) for item in plugins if isinstance(item, dict) and isinstance(item.get('key'), str)] \
        if isinstance(plugins, list) else []
    if not keys:
        return None
    return keys, signal if isinstance(signal, str) and signal else f'exit {code}'


def _declaration_detail(code: Any) -> str:
    """The ``detail`` of a selection refused for its declaration: ``declaration``; for a range without this interface,
    its code and the range to declare (plan 0007, Q7: a plugin of 0.5, ``>=0.1.0,<0.2.0``, is told
    ``declaration api_incompatible >=1.0.0,<2.0.0``). The range is the host's, so the detail names no path."""
    return f'declaration api_incompatible {options.API_RANGE}' if code == 'api_incompatible' else 'declaration'


def checked_selection(group: str, name: str, document: Any, given: Any, *, action: Optional[str], head_id: Any,
                      electrodes: Optional[int], role: str) -> tuple[Any, Any]:
    """``(declaration, canonical options)`` of a plugin whose class gave the declaration ``document``, for a request
    of ``action`` on ``head_id`` (``None``: Ernie) with ``electrodes`` electrodes and the options ``given``; else
    ``SelectionError`` (``refused`` with ``declaration``, ``bounds``, ``options``). The one check of the service, the
    command line and the Python interface (``eeglayoutlab.api``), for every group: each capability the declaration
    has (``actions``, ``heads``, ``electrodes``; a format has none) bounds the request."""
    key = f'{group}:{name}'
    try:
        declaration = _declared(group, name, document)
    except ValueError as error:
        raise SelectionError('refused', key, role, _declaration_detail(getattr(error, 'code', None))) from None
    capabilities = declaration.document['capabilities']
    bounds = capabilities.get('electrodes')
    if (('actions' in capabilities and action not in capabilities['actions'])
            or ('heads' in capabilities and (head_id is not None or 'ernie' not in capabilities['heads']))
            or (bounds is not None and not (isinstance(electrodes, int)
                                            and bounds['minimum'] <= electrodes <= bounds['maximum']))):
        raise SelectionError('bounds', key, role)
    try:
        canonical = options.canonical_options(declaration, given)
    except options.OptionError as error:
        raise SelectionError('options', key, role, f'{error.code} {error.at}'.strip()) from None
    return declaration, canonical


def refuse_unready(item: Mapping[str, Any], key: str, role: str) -> None:
    """``SelectionError`` for an entry of a catalog (``status`` and ``reason``, the module's "Statuses and reasons")
    that is not ``ready``: ``duplicate``, ``disabled`` (``detail`` its reason) or ``refused`` (``detail`` its reason;
    a declaration's names the range to declare when its range is the refusal, ``_declaration_detail``).
    The one reading of a status of the service, the command line and the Python interface (``in_process_entry``)."""
    if item['status'] == 'refused' and item.get('reason') == 'duplicate':
        raise SelectionError('duplicate', key, role)
    if item['status'] == 'disabled':
        raise SelectionError('disabled', key, role, str(item.get('reason') or ''))
    if item['status'] != 'ready':
        reason = item.get('reason')
        detail = _declaration_detail(item.get('detail')) if reason == 'declaration' else str(reason or '')
        raise SelectionError('refused', key, role, detail)


def in_process_entry(entries: Sequence[Mapping[str, Any]], group: str, name: str, role: str) -> dict:
    """For the Python interface, which loads plugins in its own process: the entry ``name`` of ``group`` among the
    ``entries`` this process lists (each with the members a probe's listing has, ``_LISTED``), with its status as the
    catalog gives it from the listing and the enablement of this process's environment (``_statuses``). An entry the
    listing alone refuses raises the service's ``SelectionError`` (``missing``, ``duplicate``, ``disabled``,
    ``refused``); the one returned is to be loaded (``status`` ``None``)."""
    key = f'{group}:{name}'
    listed = _entries(list(entries))
    executable = executable_path(sys.executable)
    _state, enabled = _load_enabled()
    records = enabled.get((os.path.realpath(sys.prefix), executable), {})
    found = [item for item in _statuses(listed, records) if item['group'] == group and item['name'] == name]
    if not found:
        raise SelectionError('missing', key, role)
    if found[0]['status'] is not None:
        refuse_unready(found[0], key, role)
    return found[0]


# Whether ``select`` reads the catalog as it was kept, with the enablement read now (``kept_catalog``), when it holds
# an answer: for a view of a finished task, which forms its key again only to find its record (``kept_selection``).
_KEPT_ONLY: contextvars.ContextVar[bool] = contextvars.ContextVar('eeglayoutlab_kept_selection', default=False)


@contextlib.contextmanager
def kept_selection() -> Iterator[None]:
    """A block in which ``select`` reads the kept catalog (``kept_catalog``), never a probe: the queue's view of a
    finished task (decision of the review of plan 0006, slice 7). Where no kept catalog answers, the selection is
    ``unavailable`` (``detail`` ``not_kept``) and the view is failed with that public message. A lookup, a submission
    and a publication read the environment again, always."""
    token = _KEPT_ONLY.set(True)
    try:
        yield
    finally:
        _KEPT_ONLY.reset(token)


def kept_catalog(root: str, python: str, roles: Sequence[str] = ROLES) -> Optional[dict]:
    """The catalog of one environment as it was kept, without a probe: its kept listing and loads, each entry's status
    with the enablement as it is now (``_statuses``); ``None`` when the catalog keeps no single environment of
    ``python`` for this probe's code, or no load of an entry that would be loaded. Nothing is checked of the files
    (the stamps of the witnesses), so it forms a key only to find a record kept under it."""
    executable = executable_path(python)
    code = _probe_code(root)
    candidates = [environment for environment in _kept(executable) if environment.get('code') == code]
    if len(candidates) != 1:
        return None
    kept = candidates[0]
    listing = _listing(kept.get('listing'))
    if listing is None:
        return None
    state, enabled = _load_enabled()
    prefix = kept['prefix']
    items = _statuses(listing['entries'], enabled.get((prefix, executable), {}))
    probes = {probe['key']: probe for probe in _records(kept)}
    listed = _digest(listing)
    for item in items:
        if item['status'] is None:
            probe = probes.get(_key(item))
            if probe is None or probe['listing'] != listed or not _result(item, probe.get('result')):
                return None
            item.update(probe['result'])
    return {'executable': executable, 'roles': list(roles), 'enablement': state, 'prefix': prefix, 'entries': items,
            'installed': list(listing['installed']), 'unreadable': list(listing['unreadable']),
            'startup': list(listing['startup']), 'elsewhere': []}


# The worker that computes a request that selects a plugin; its code holds the plugins' interface.
_INTERFACE_WORKER = 'design_evaluation'


def interface_skew(root: str) -> Optional[str]:
    """The first module of the plugins' interface (``eeglayoutlab.plugins``) that this process imported and that
    the evaluation's worker runs from the code tree C of ``root`` (its recorded closure there, the modules that enter
    its ``code``) whose file in C does not have the digest of the file this process imported (``_INTERFACE``, read
    when this module was imported); ``None`` when there is none. The service checks a plugin's declaration and makes
    its options canonical with its own interface, the worker computes with C's: in a checkout and in the installed
    form they are the same files, while a root whose ``src`` holds another version would make a request canonical by
    one interface and compute it by the other. An interface
    that C's worker does not run is a difference too; a manifest C does not have is the key's to refuse
    (``identity.MANIFEST_ERROR``), not this check's. Service code only: no worker imports this module."""
    from .. import plugins
    # Here, as ``identity.closure_files`` reads it: importing the package ``workers`` checks the code tree.
    from ..workers import closure as worker_closure

    source = launch.code_tree(root)
    try:
        held = worker_closure.files(_INTERFACE_WORKER, source)
    except (OSError, ValueError):
        return None
    if plugins.__name__ not in held:
        return plugins.__name__
    for name, digest in _INTERFACE.items():
        relative = held.get(name)
        if relative is None:
            continue  # imported here, run by no worker
        try:
            with open(os.path.join(source, relative), 'rb') as theirs:
                same = digest is not None and hashlib.sha256(theirs.read()).hexdigest() == digest
        except OSError:
            same = False
        if not same:
            return name
    return None


def select(root: str, python: str, wanted: Sequence[tuple[str, str, Any]], *, action: Optional[str], head_id: Any,
           electrodes: Optional[int], role: str = 'evaluation', no_plugins: bool = False) -> Selected:
    """The plugins ``wanted`` (``(group, name, options as submitted)``) as the environment of ``python`` has them now
    (the module's "Selection"); ``SelectionError`` for the first that cannot be used. ``head_id`` is the request's
    (``None`` on Ernie)."""
    keys = [f'{group}:{name}' for group, name, _ in wanted]
    if no_plugins:
        raise SelectionError('plugins_off', keys[0], role)
    skew = interface_skew(root)
    if skew is not None:
        raise SelectionError('host_mismatch', keys[0], role, skew)
    if _KEPT_ONLY.get():
        # The view of a finished task (``kept_selection``) never probes: without a kept catalog, the plugin cannot be
        # used for it, and the view says so.
        environment = kept_catalog(root, python, (role,))
        if environment is None:
            raise SelectionError('unavailable', keys[0], role, 'not_kept')
    else:
        environment = environment_catalog(root, python, (role,))
    if environment.get('error'):
        raise SelectionError('unavailable', keys[0], role, environment['error'])
    chosen = []
    for (group, name, given), key in zip(wanted, keys):
        entries = [item for item in environment['entries'] if item['group'] == group and item['name'] == name]
        if not entries:
            raise SelectionError('missing', key, role)
        item = entries[0]
        refuse_unready(item, key, role)
        declaration, canonical = checked_selection(group, name, item['declaration'], given, action=action,
                                                   head_id=head_id, electrodes=electrodes, role=role)
        chosen.append(Selection(key=key, group=group, name=name, options=canonical, entry=item['entry'],
                                code_sha256=item['code_sha256'], identity_sha256=item['identity_sha256'],
                                declaration=jsjson.parse(declaration.text), distribution=item['distribution'],
                                version=item['version'], location=item['location'], source=item['source'],
                                target=item['target']))
    chosen.sort(key=lambda item: _utf16_key(item.key))
    return Selected(role=role, prefix=environment['prefix'], executable=environment['executable'],
                    enabled=enabled_path(), plugins=tuple(chosen))
