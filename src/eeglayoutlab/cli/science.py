"""Scientific command-line subcommands: ``design``, ``export``, ``evaluate``, ``search``, ``eeg-summary``,
``prior``, ``channels``, ``pareto`` and ``study`` (``webapp/scripts/eeglayoutlab.mjs``, phase 3 slices 4-6 & 11-13;
decisions U5, U8, U10, U11, U13, U15).

No ``json`` stdlib import: all JSON parsing, formatting and hashing go through ``eeglayoutlab.schemas.jsjson`` so
written files and keys are byte-identical to the Node reference CLI. Pydantic and job modules are imported only
when ``evaluate``, ``search``, ``study`` or ``prior`` runs.

A run file holds its key and identity, so 0.4.0 writes ``eeglayoutlab-cli-run/2`` (phase 4, slice 14); ``export``,
``design`` and ``pareto`` read 0.3's ``eeglayoutlab-cli-run/1`` too (``core.pareto.RUN_SCHEMAS``, the same list as
``RUN_SCHEMAS`` here). Both are looked up when a run is written or read, so the comparisons with the Node CLI put
0.3's back.

What ``design`` reads and ``export`` writes is ``eeglayoutlab.layout_files``, which the Python interface calls too;
the options, the files and the messages about them are this module's.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import re
import stat as statmod
import sys
import tempfile
from typing import Any, Callable, Iterator, Optional, Sequence

from ..core import jsmath
from ..core.recordings.channel_subset import SUMMARY_SCHEMA, channel_subsets
from ..core.pareto import pareto_cli_report
from ..figures.channel_subset import channel_subset_figure_svg
from ..jobs import nodepath
from ..jobs.runtime import repository_root
from ..layout_files import EXPORT_FORMATS, export_layout, exportable_layout, read_input_files, read_layout
from ..schemas import jsjson

__all__ = [
    'RUN_SCHEMA', 'RUN_SCHEMAS', 'HELP', 'SCIENCE_COMMANDS', 'SEARCH_INLINE_OPTIONS', 'add_commands', 'parse_science_args',
    'read_json', 'write_json', 'stem', 'summary_files', 'design_from', 'export_files', 'run_science',
]

RUN_SCHEMA = 'eeglayoutlab-cli-run/2'
RUN_SCHEMAS = ('eeglayoutlab-cli-run/1', RUN_SCHEMA)  # the versions read, 0.x's first
SCIENCE_COMMANDS = frozenset({
    'design', 'export', 'evaluate', 'search', 'eeg-summary', 'prior', 'channels', 'pareto', 'study', 'help',
})
SEARCH_INLINE_OPTIONS = frozenset({
    'regions', 'radius', 'mode', 'masks', 'electrodes', 'allocation', 'objective', 'noise', 'min-spacing',
    'seed-index', 'head',
})

_ALLOWED_OPTIONS: dict[str, frozenset[str]] = {
    'design': frozenset({'name', 'regions', 'unit', 'out', 'root', 'reader', 'reader-options', 'python'}),
    'export': frozenset({'format', 'labels', 'out-dir', 'root', 'writer', 'writer-options', 'python'}),
    'evaluate': frozenset({
        'design', 'radius', 'seed', 'action', 'noise', 'noise-plugin', 'noise-options', 'metric', 'metric-options',
        'conductivity', 'head', 'robustness', 'data-prior', 'min-spacing', 'out-dir', 'root', 'python',
    }),
    'search': frozenset({'data-prior', 'out-dir', 'root', 'python', 'time-limit', *SEARCH_INLINE_OPTIONS}),
    'eeg-summary': frozenset({'band', 'epoch', 'label', 'out-dir', 'root', 'python'}),
    'prior': frozenset({'out', 'root', 'python'}),
    'channels': frozenset({'test', 'prior', 'counts', 'draws', 'seed', 'figure', 'out'}),
    'pareto': frozenset({'objectives', 'out'}),
    'study': frozenset({'out-dir', 'root', 'python'}),
}

HELP = """EEGLayoutLab command line

  eeglayoutlab help | --help | -h
      Print this command-line usage summary.

  eeglayoutlab version | --version | -V
      Print the installed version.

  eeglayoutlab quickstart [WORKSPACE] [--root DIR] [--data-dir DIR] [--from URL|DIR] [--from-root DIR]
      [--base-only] [--examples] [--verify] [--port N] [--no-browser] [--cache-only]
      [--clear-interrupted] [--static DIR] [--docs DIR]
      First-run and daily launch: install/link missing model data, create ~/eeglayoutlab-workspace
      if needed, and open the local web application on 127.0.0.1.

  eeglayoutlab doctor [--root DIR] [--workspace DIR] [--data-dir DIR] [--python PATH]
      [--static DIR] [--docs DIR] [--smoke] [--json]
      Check scientific root, Python worker packages, model data and web UI (--smoke runs a quick calculation).

  eeglayoutlab serve [WORKSPACE] [--root DIR] [--port N] [--no-browser] [--cache-only]
      [--clear-interrupted] [--no-plugins] [--static DIR] [--docs DIR]
      Start the local web application on 127.0.0.1 for a workspace.

  eeglayoutlab data [--data-dir DIR] list | verify [NAME ...] | remove NAME
  eeglayoutlab data [--data-dir DIR] install [NAME ...] [--from URL|DIR] [--from-root DIR] [--index FILE|URL]
      [--root DIR] [--compose | --no-compose] [--copy] [--examples] [--any-code-version]
  eeglayoutlab data [--data-dir DIR] compose [NAME ...] [--root DIR] [--copy] [--dry-run]
      Manage verified scientific data packages in the user data directory
      (data list, data verify, data install, data compose, data remove).

  eeglayoutlab plugins [--root DIR] [--data-dir DIR] [--python PATH] [--refresh]
  eeglayoutlab plugins enable DISTRIBUTION... [--root DIR] [--data-dir DIR] [--python PATH]
  eeglayoutlab plugins disable DISTRIBUTION... [--root DIR] [--data-dir DIR] [--python PATH]
  eeglayoutlab plugins check DISTRIBUTION [GROUP [NAME]] [--root DIR] [--data-dir DIR] [--python PATH]
      List, enable, disable or check installed scientific extension plugins.

  eeglayoutlab workspace import-legacy [WORKSPACE] [--root DIR] [--queue-directory DIR] [--dry-run]
      Import legacy repository records into a workspace directory.

  eeglayoutlab examples run [--root DIR] [--out-dir DIR] [--python PATH] [--skip-cross-head]
      Run the reproducible command-line examples and compare scores against examples/expected.json.

  eeglayoutlab design FILE... [--name NAME] [--regions 1|2|3|4|6] [--unit mm|cm|m] --out DESIGN.json
      Build a design of 8–64 electrodes from coordinate files: a BIDS pair (Ernie native, MNI,
      or a head frame such as CapTrak with NAS/LPA/RPA landmarks), an MNE .elc or EEGLAB .sfp
      file, a 10-05 name list, the layout CSV, a design JSON, or a completed search run of
      8–63 channels or of 64 balanced channels (a 64-point design is balanced). Head-frame,
      .elc and .sfp coordinates are registered onto Ernie's scalp by their landmarks.
      --regions assigns balanced spatial regions (at least 2 electrodes each) to files without
      a region column;
      --unit gives the unit of an .sfp file, which declares none.
  eeglayoutlab design FILE... --reader NAME [--reader-options JSON] [--name NAME] [--regions 1|2|3|4|6]
      --out DESIGN.json
      Read the files with an installed, enabled coordinate-format plugin (its entry point's NAME) instead, in the
      interpreter that runs evaluations (--python, as for evaluate), within 30 s: at most 16 files of 64 KB each,
      read as UTF-8 (a BOM is removed). Its points are converted, registered onto Ernie and checked as the files
      above are; the design records the plugin, its options and each file's SHA-256 in source_metadata.
      --reader-options takes its options as one JSON object (default {}). --unit does not apply. Exit status 2
      when it is refused before it runs (a file, the plugin or its options), 1 when it fails once it runs.

  eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --format bids|mni|mne|eeglab|svg [--labels yes|no] --out-dir DIR
      Write BIDS/MNI/MNE/EEGLAB coordinate files or the 2D layout figure (SVG, English text;
      --labels yes|no, by default names are hidden where they would overlap) from a design JSON
      or any completed 8–64 channel (balanced or adaptive) search result JSON.
  eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --writer NAME [--writer-options JSON] --out-dir DIR
      Write the files of an installed, enabled coordinate-format plugin instead (as design --reader runs one).
      Every file name is checked before any file is written: 1–16 plain file names (no directory, no "..", no
      leading dot), distinct as a case-insensitive file system compares them, of at most 64 KB each. Files of
      those names in DIR are replaced, as --format replaces its own. Exit statuses as design --reader's.

  eeglayoutlab evaluate REQUEST.json... --out-dir DIR
  eeglayoutlab evaluate --design DESIGN.json --radius 6 --seed 42
      [--action evaluate|perturb] [--noise iid|spatial_10|spatial_20|spatial_40|brain_background]
      [--conductivity skull_x0.5|skull_x2] [--head HEAD_ID] [--robustness standard/1|standard/2]
      [--data-prior PRIOR.json] [--min-spacing MM] [--noise-plugin NAME [--noise-options JSON]]
      [--metric NAME [--metric-options NAME JSON]]... --out-dir DIR
      Score fixed coordinates (8–64 electrodes), as /api/design-evaluation does. --action perturb
      moves every electrode to a distinct bank node within --radius (3, 6 or 10 mm; Ernie only).
      --robustness adds electrode dropout, unequal electrode noise and cap re-placement (evaluate
      on Ernie only): standard/1 for 64 electrodes, standard/2 for 8–63.
      --data-prior applies a prior from the prior command (replaces --noise; Ernie only).
      --noise-plugin NAME computes the localization noise with an installed, enabled noise-model plugin (instead
      of --noise; evaluate on Ernie only); --noise-options takes its options as one JSON object (default {}), made
      canonical by the plugin's declaration. A plugin that cannot be used fails its request before anything runs.
      --metric NAME adds an installed, enabled metric plugin's outputs to the result (evaluate on Ernie only; repeat
      it for up to 8 metrics, each once, in any order); --metric-options NAME JSON gives the options of the metric
      NAME as one JSON object (default {}), at most once for each --metric. Metrics change no score and take no part
      in pareto.
      --min-spacing is the layout's minimum electrode spacing from 0.01 to 12 mm in hundredths (default 4), which the
      coordinates, their offsets and the cross-head screen (three quarters of it) keep.

  eeglayoutlab search REQUEST.json... [--data-prior PRIOR.json] [--time-limit SECONDS] --out-dir DIR
  eeglayoutlab search --regions 1|2|3|4|6 --radius MM --mode whole_surface|low_hair|preset
      [--masks CODE,...] [--electrodes 8|12|16|24|32|48|64] [--allocation balanced|adaptive]
      [--objective min|composite|field]
      [--noise iid|spatial_10|spatial_20|spatial_40|brain_background]
      [--min-spacing MM] [--seed-index N] [--head HEAD_ID] [--data-prior PRIOR.json]
      [--time-limit SECONDS] --out-dir DIR
      Search a layout for a region count and radius, as /api/local-compute does.
      --time-limit SECONDS  wall-clock safety net of each search, 30–900 (default 135); the search
      itself stops at a fixed work budget. A search the limit cuts first is flagged deadline_reached,
      depends on this machine, and is reported with a warning (exit status 0).
      --min-spacing is the minimum electrode spacing from 0.01 to 12 mm in hundredths (default 4).
      If a capacity table proves the regions cannot hold the requested electrodes, the search is refused.
      --seed-index N  search seed and localization noise stream, 0–9 (default 0, the results of before).
      --head HEAD_ID  search on a published head of the root (not a data prior): Ernie's candidates
      mapped onto that head, scored there; the result keeps Ernie coordinates.

  eeglayoutlab eeg-summary RECORDING... [--band 1,40] [--epoch 2] [--label TEXT] --out-dir DIR
      Covariance summary of recorded EEG (EDF/EDF+C, BDF, BrainVision .vhdr, EEGLAB .set):
      10-05 channels on Ernie, band-pass and notch, average reference, artifact epochs removed.
      Only the summary leaves this step; the recording is read in place.

  eeglayoutlab prior SUMMARY.json|DIR... --out PRIOR.json
      Fit region source power and noise structure to summaries, with leave-one-out shrinkage
      toward the area prior when there are three or more.

  eeglayoutlab channels SUMMARY.json|DIR... [--test FILE,...|DIR] [--prior PRIOR.json]
      [--counts 8,16,24,32] [--draws 200] [--seed 1] [--figure FIGURE.svg] --out SUBSET.json
      Choose channel subsets that best reconstruct all recorded channels: greedy on the data,
      greedy on the prior's model (with --prior), the 10-20 subset and random subsets,
      scored on the training summaries and on held-out --test summaries. --figure also writes
      the error against subset size as an SVG figure.

  eeglayoutlab pareto RUN.result.json... [--objectives LIST] --out PARETO.json
      Rank evaluate and search results by Pareto dominance. LIST is comma-separated from
      field, sensitivity, localization, p90, area, electrode_count, dropout, dropout_eighth,
      impedance, replacement (default field,sensitivity,localization). All inputs must share one
      evaluation condition.
      Search runs that differ only in --seed-index are merged into one row (mean; ranges, seeds and files listed).

  eeglayoutlab study STUDY.json --out-dir DIR
      Run every case of a robustness study (noise_seeds, grid_displacements or heads)
      and write the same per-case summaries and aggregation as the web study page.

  Options: --root DIR (scientific root; default EEG_REPOSITORY_ROOT, the checkout, or the installed package)
           --python PATH (default: service interpreter rule; search uses --python/EEG_COMPUTE_PYTHON/managed/env)
"""


def add_commands(commands: Any) -> None:
    """Registers scientific and example subcommands on the top-level ``argparse`` subparsers for ``--help``."""
    commands.add_parser('help', help='show command-line usage')
    design = commands.add_parser('design', help='build an electrode design JSON from coordinate files')
    design.add_argument('files', nargs='*', metavar='FILE')
    design.add_argument('--name', metavar='NAME')
    design.add_argument('--regions', metavar='1|2|3|4|6')
    design.add_argument('--unit', metavar='mm|cm|m')
    design.add_argument('--reader', metavar='NAME', help='a coordinate-format plugin that reads the files')
    design.add_argument('--reader-options', metavar='JSON', help="the reader's options, one JSON object")
    design.add_argument('--root', metavar='DIR')
    design.add_argument('--python', metavar='PATH')
    design.add_argument('--out', metavar='DESIGN.json')

    export = commands.add_parser('export', help='export BIDS, MNI, MNE, EEGLAB or SVG layout files')
    export.add_argument('design_file', nargs='?', metavar='DESIGN_OR_RUN.json')
    export.add_argument('--format', metavar='bids|mni|mne|eeglab|svg')
    export.add_argument('--labels', metavar='yes|no')
    export.add_argument('--writer', metavar='NAME', help='a coordinate-format plugin that writes the files')
    export.add_argument('--writer-options', metavar='JSON', help="the writer's options, one JSON object")
    export.add_argument('--root', metavar='DIR')
    export.add_argument('--python', metavar='PATH')
    export.add_argument('--out-dir', metavar='DIR')

    evaluate = commands.add_parser('evaluate', help='score fixed electrode coordinates')
    evaluate.add_argument('files', nargs='*', metavar='REQUEST.json')
    evaluate.add_argument('--design', metavar='DESIGN.json')
    evaluate.add_argument('--radius', metavar='MM')
    evaluate.add_argument('--seed', metavar='N')
    evaluate.add_argument('--action', metavar='evaluate|perturb')
    evaluate.add_argument('--noise', metavar='PRESET')
    evaluate.add_argument('--noise-plugin', metavar='NAME')
    evaluate.add_argument('--noise-options', metavar='JSON')
    evaluate.add_argument('--metric', metavar='NAME', action='append',
                          help='a metric plugin; repeat for up to 8, each once')
    evaluate.add_argument('--metric-options', nargs=2, metavar=('NAME', 'JSON'), action='append',
                          help="the options of the metric NAME, one JSON object")
    evaluate.add_argument('--conductivity', metavar='SCENARIO')
    evaluate.add_argument('--head', metavar='HEAD_ID')
    evaluate.add_argument('--robustness', metavar='standard/1|standard/2')
    evaluate.add_argument('--data-prior', metavar='PRIOR.json')
    evaluate.add_argument('--min-spacing', metavar='MM')
    evaluate.add_argument('--root', metavar='DIR')
    evaluate.add_argument('--python', metavar='PATH')
    evaluate.add_argument('--out-dir', metavar='DIR')

    search = commands.add_parser('search', help='search a compact layout for a region count and radius')
    search.add_argument('files', nargs='*', metavar='REQUEST.json')
    search.add_argument('--regions', metavar='1|2|3|4|6')
    search.add_argument('--radius', metavar='MM')
    search.add_argument('--mode', metavar='whole_surface|low_hair|preset')
    search.add_argument('--masks', metavar='CODE,...')
    search.add_argument('--electrodes', metavar='8|12|16|24|32|48|64')
    search.add_argument('--allocation', metavar='balanced|adaptive')
    search.add_argument('--objective', metavar='OBJECTIVE')
    search.add_argument('--noise', metavar='PRESET')
    search.add_argument('--min-spacing', metavar='MM')
    search.add_argument('--seed-index', metavar='N')
    search.add_argument('--head', metavar='HEAD_ID')
    search.add_argument('--data-prior', metavar='PRIOR.json')
    search.add_argument('--time-limit', metavar='SECONDS')
    search.add_argument('--root', metavar='DIR')
    search.add_argument('--python', metavar='PATH')
    search.add_argument('--out-dir', metavar='DIR')

    eeg_sum = commands.add_parser('eeg-summary', help='compute covariance summary from recorded EEG files')
    eeg_sum.add_argument('files', nargs='*', metavar='RECORDING')
    eeg_sum.add_argument('--band', metavar='LO,HI')
    eeg_sum.add_argument('--epoch', metavar='SECONDS')
    eeg_sum.add_argument('--label', metavar='TEXT')
    eeg_sum.add_argument('--root', metavar='DIR')
    eeg_sum.add_argument('--python', metavar='PATH')
    eeg_sum.add_argument('--out-dir', metavar='DIR')

    prior = commands.add_parser('prior', help='fit empirical data prior from covariance summaries')
    prior.add_argument('files', nargs='*', metavar='SUMMARY.json|DIR')
    prior.add_argument('--root', metavar='DIR')
    prior.add_argument('--python', metavar='PATH')
    prior.add_argument('--out', metavar='PRIOR.json')

    channels = commands.add_parser('channels', help='select and evaluate channel subsets from covariance summaries')
    channels.add_argument('files', nargs='*', metavar='SUMMARY.json|DIR')
    channels.add_argument('--test', metavar='FILE,...|DIR')
    channels.add_argument('--prior', metavar='PRIOR.json')
    channels.add_argument('--counts', metavar='8,16,24,32')
    channels.add_argument('--draws', metavar='N')
    channels.add_argument('--seed', metavar='N')
    channels.add_argument('--figure', metavar='FIGURE.svg')
    channels.add_argument('--out', metavar='SUBSET.json')

    pareto = commands.add_parser('pareto', help='rank evaluate and search results by Pareto dominance')
    pareto.add_argument('files', nargs='*', metavar='RUN.result.json')
    pareto.add_argument('--objectives', metavar='LIST')
    pareto.add_argument('--out', metavar='PARETO.json')

    study = commands.add_parser('study', help='run all cases of a robustness study')
    study.add_argument('files', nargs='*', metavar='STUDY.json')
    study.add_argument('--root', metavar='DIR')
    study.add_argument('--python', metavar='PATH')
    study.add_argument('--out-dir', metavar='DIR')

    examples = commands.add_parser('examples', help='run reproducible command-line examples')
    ex_sub = examples.add_subparsers(dest='examples_command', required=True, metavar='ACTION')
    ex_run = ex_sub.add_parser('run', help='run the examples and compare scores with expected.json')
    ex_run.add_argument('--root', metavar='DIR')
    ex_run.add_argument('--out-dir', metavar='DIR')
    ex_run.add_argument('--python', metavar='PATH')
    ex_run.add_argument('--skip-cross-head', action='store_true')
    ex_run.add_argument('--update-expected', action='store_true')


# ``evaluate``'s repeatable options (plan 0006, slice 8): ``--metric NAME`` and ``--metric-options NAME JSON``, which
# takes two values. Each gathers its occurrences, in order, as a list in the options (``cli.run.metric_plugins``).
REPEATED_OPTIONS: dict[str, dict[str, int]] = {'evaluate': {'metric': 1, 'metric-options': 2}}


def parse_science_args(argv: Sequence[str]) -> tuple[Optional[str], list[str], dict[str, Any]]:
    """``parseArgs(argv)`` from ``webapp/scripts/eeglayoutlab.mjs``: every ``--option`` takes one value, a later one
    replacing an earlier. ``evaluate``'s ``--metric`` and ``--metric-options`` (``REPEATED_OPTIONS``, which Node's
    command line does not have) are gathered instead: a list of the values given (``--metric-options`` a list of
    ``[NAME, JSON]``)."""
    if not argv:
        return None, [], {}
    command = argv[0]
    rest = list(argv[1:])
    files: list[str] = []
    options: dict[str, Any] = {}
    repeated = REPEATED_OPTIONS.get(command, {})
    index = 0
    while index < len(rest):
        value = rest[index]
        if not value.startswith('--'):
            files.append(value)
            index += 1
            continue
        name = value[2:]
        count = repeated.get(name, 1)
        values = rest[index + 1:index + 1 + count]
        if len(values) < count or any(item.startswith('--') for item in values):
            raise ValueError(f'--{name} needs a value' if count == 1 else f'--{name} needs {count} values')
        if name in repeated:
            options.setdefault(name, []).append(values[0] if count == 1 else list(values))
        else:
            options[name] = values[0]
        index += 1 + count
    allowed = _ALLOWED_OPTIONS.get(command)
    if allowed is not None:
        unknown = next((key for key in options if key not in allowed), None)
        if unknown is not None:
            raise ValueError(f'unknown option --{unknown}')
    return command, files, options


def read_json(path: str) -> Any:
    return jsjson.parse(Path(path).read_text(encoding='utf-8'))


def write_json(path: str, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(jsjson.stringify(value, indent=2) + '\n', encoding='utf-8')


def stem(path: str) -> str:
    return re.sub(r'\.json$', '', os.path.basename(path), flags=re.IGNORECASE)


def summary_files(paths: Sequence[str]) -> list[str]:
    """``summaryFiles(paths)`` from ``webapp/scripts/eeglayoutlab.mjs``."""
    resolved: list[str] = []
    for path in paths:
        st = os.stat(path)
        if not statmod.S_ISDIR(st.st_mode):
            resolved.append(nodepath.resolve(path))
            continue
        names = nodepath.js_sort([name for name in os.listdir(path) if name.endswith('.json')])
        for name in names:
            candidate = nodepath.resolve(path, name)
            try:
                val = read_json(candidate)
                if isinstance(val, dict) and val.get('schema') == SUMMARY_SCHEMA:
                    resolved.append(candidate)
            except Exception:  # noqa: BLE001 - matches JS try/catch filter
                pass
    return resolved


def _resolved_root(explicit: Optional[str]) -> str:
    return repository_root(nodepath.resolve(explicit) if explicit else None)


def _format_plugin(options: dict[str, str], flag: str) -> Optional[tuple[str, dict[str, Any]]]:
    """``--reader NAME`` or ``--writer NAME`` (``flag``) with ``--<flag>-options JSON`` (one JSON object, default
    ``{}``): ``(name, options as given)``, made canonical later by the plugin's declaration
    (``jobs.formats.select_format``); ``None`` without the flag. Anything else is ``ValueError`` (exit status 2,
    before anything is read or written)."""
    from .run import _json_object, _plugin_name

    name = options.get(flag)
    if name is None:
        if f'{flag}-options' in options:
            raise ValueError(f'--{flag}-options needs --{flag}')
        return None
    return (_plugin_name(name, f'--{flag}'),
            _json_object(options.get(f'{flag}-options', '{}'), f'--{flag}-options'))


class Failed(Exception):
    """A command that failed once its work began (plan 0007, S4): exit status 1, where what is refused before it
    begins is 2. ``translate`` false: a system error's message, printed as it is (a path is data); else the message is
    the service's, printed in English."""

    def __init__(self, message: str, translate: bool = True):
        super().__init__(message)
        self.translate = translate


def failure(error: BaseException) -> Failed:
    """``error``, raised once the work began, as a ``Failed`` with its message."""
    if isinstance(error, Failed):
        return error
    if isinstance(error, OSError):
        from ..jobs.records import node_message
        return Failed(node_message(error), translate=False)
    message = getattr(error, 'message', None)
    return Failed(message if isinstance(message, str) and message else str(error))


@contextlib.contextmanager
def working() -> Iterator[None]:
    """The part of a command that runs once its work began (writing what it computed, a fit, a study's cases): what
    it raises is a failure, exit status 1, not a refusal (plan 0007, S4)."""
    try:
        yield
    except Failed:
        raise
    except Exception as error:  # noqa: BLE001 - every failure once the work began is exit status 1
        raise failure(error) from error


class ConversionFailed(Failed):
    """A coordinate-format conversion that failed once its plugin ran (its failure, its own refusal of its options,
    the time limit, or the host's refusal of the points or files it gave): exit status 1, as ``evaluate``'s plugin
    that fails is a failed case. What is refused before it runs stays exit status 2. The message is the public one."""


def _converted(convert: Callable[[], Any]) -> Any:
    """``convert()``, the second half of a conversion (``jobs.formats.finish_read``, ``finish_write``); what it
    raises is ``ConversionFailed`` with its message."""
    try:
        return convert()
    except Exception as error:  # noqa: BLE001 - every failure once the plugin runs is exit status 1
        message = getattr(error, 'message', None)
        raise ConversionFailed(message if isinstance(message, str) and message else str(error)) from None


ONE_FILE = 'The format plugin wrote two names that are one file on the file system of the output folder.'


def _one_file_each(out_dir: str, names: Sequence[str]) -> None:
    """``ConversionFailed`` (``ONE_FILE``) unless the file system of ``out_dir``, an existing folder, holds each of a
    writer's ``names`` as a file of its own (T51). The host's key (``layout_files.writer_name_key``) folds names as
    APFS does with the host's Unicode; another file system, or a newer Unicode, may fold more. Each name is created,
    empty and exclusively, in a new hidden folder inside ``out_dir``, which is removed again, so that two names that
    are one file there are refused before any file is written, instead of the second replacing the first. A probe
    that cannot be made (the folder not writable, a name the file system refuses) leaves the files to be written as
    before, which fails as it did."""
    try:
        probe = tempfile.mkdtemp(prefix='.eeglayoutlab-names-', dir=out_dir)
    except OSError:
        return
    made = []
    try:
        for name in names:
            try:
                os.close(os.open(os.path.join(probe, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            except FileExistsError:
                raise ConversionFailed(ONE_FILE) from None
            except OSError:
                return
            made.append(name)
    finally:
        for name in made:
            with contextlib.suppress(OSError):
                os.unlink(os.path.join(probe, name))
        with contextlib.suppress(OSError):
            os.rmdir(probe)


def _compute_python(root: str, options: dict[str, str]) -> str:
    """The interpreter that runs evaluations, where a format plugin runs (``--python``, as for ``evaluate``)."""
    from ..jobs.runtime import runtime_config

    return runtime_config(root, options.get('python')).native_python


def design_from(files: Sequence[str], options: dict[str, str]) -> dict[str, Any]:
    """``designFrom(files, options)`` from ``webapp/scripts/eeglayoutlab.mjs``: the options checked here, the
    reading in ``layout_files.read_layout``. ``--reader`` (plan 0006, slice 10): the files read as bytes
    (``layout_files.read_input_files``) by a coordinate-format plugin in its worker (``jobs.formats``); a refusal
    before the plugin runs is ``ValueError`` and the rest ``ConversionFailed``."""
    root = _resolved_root(options.get('root'))
    plugin = _format_plugin(options, 'reader')
    if plugin is None and 'python' in options:
        raise ValueError('--python applies to --reader')

    region_count: Optional[int] = None
    if 'regions' in options:
        parsed_regions = jsmath.js_number(options['regions'])
        if parsed_regions not in (1.0, 2.0, 3.0, 4.0, 6.0):
            raise ValueError('--regions must be 1, 2, 3, 4 or 6')
        region_count = int(parsed_regions)
    unit = options.get('unit')
    if unit is not None and unit not in ('mm', 'cm', 'm'):
        raise ValueError('--unit must be mm, cm or m')
    if plugin is not None:
        if unit is not None:
            raise ValueError('--unit does not go with --reader: a reader gives its own unit')
        from ..jobs import formats

        given = read_input_files(files)
        prepared = formats.prepare_read(root, _compute_python(root, options), plugin[0], plugin[1], given)
        return _converted(lambda: formats.finish_read(root, prepared, design_name=options.get('name'),
                                                      region_count=region_count))
    # Each file is read by ``layout_files.read_coordinate_file``: its limit counted in bytes, a BOM removed (D1).
    return read_layout(files, name=options.get('name'), region_count=region_count, unit=unit, root=root)


def export_files(
    path: str,
    fmt: str,
    labels: Optional[str] = None,
    *,
    root_option: Optional[str] = None,
) -> list[dict[str, str]]:
    """``exportFiles(path, format, labels)`` supporting 8–64-point designs and 8–64-channel search runs (U15): the
    layout checked, then the root, then the format (``layout_files``)."""
    layout = exportable_layout(read_json(path))
    root = _resolved_root(root_option)
    if fmt not in EXPORT_FORMATS:
        raise ValueError('--format must be bids, mni, mne, eeglab or svg')
    return export_layout(layout, fmt, labels=None if labels is None else labels == 'yes', root=root)


def _csv_items(value: str) -> list[str]:
    return [trimmed for item in value.split(',') if (trimmed := jsjson.js_trim(item))]


def _run_channels(files: Sequence[str], options: dict[str, str]) -> int:
    if not files or not options.get('out'):
        raise ValueError('channels needs training summaries and --out')
    training = [read_json(p) for p in summary_files(files)]
    held = [read_json(p) for p in summary_files(_csv_items(options['test']))] if options.get('test') else []
    prior_val = read_json(options['prior']) if options.get('prior') else None
    if options.get('prior') and not isinstance(prior_val, dict):
        # A file that is no JSON object is no prior, ``null`` too, which would mean none (T39).
        raise ValueError('不是eeg-data-prior/1数据先验文件')
    counts_val = [jsmath.js_number(x) for x in _csv_items(options['counts'])] if options.get('counts') else None
    draws_val = jsmath.js_number(options['draws']) if 'draws' in options else None
    seed_val = jsmath.js_number(options['seed']) if 'seed' in options else None

    report = channel_subsets(
        training=training,
        test=held,
        prior=prior_val,
        counts=counts_val,
        draws=draws_val,
        seed=seed_val,
    )
    with working():  # the report is computed: what fails now is no refusal (plan 0007, S4)
        write_json(options['out'], report)

        if options.get('figure'):
            held_out = len(report['test']) > 0
            standard = report['standard_10_20']
            fig_path = Path(options['figure'])
            Path(nodepath.resolve(options['figure'])).parent.mkdir(parents=True, exist_ok=True)
            b0 = jsjson.number_to_string(float(report['band_hz'][0]))
            b1 = jsjson.number_to_string(float(report['band_hz'][1]))
            svg = channel_subset_figure_svg(
                report,
                {
                    'title': 'Reconstruction error of channel subsets',
                    'subtitle': ' · '.join([
                        'Mean held-out error' if held_out else 'Training error',
                        f"{len(report['universe'])} shared channels",
                        f'{b0}–{b1} Hz',
                    ]),
                    'xLabel': 'Channels in the subset',
                    'yLabel': 'Unexplained variance (lower is better)',
                    'names': {
                        'data': 'Greedy on the data',
                        'data_prior': 'Greedy on the data-prior model',
                        'area_prior': 'Greedy on the area-prior model',
                        'random': 'Random subsets, median and P10–P90',
                        'standard': f"10-20 system ({standard['count']})" if standard else '',
                    },
                    'channels': lambda count: f'{count} channels',
                    'caption': [
                        'Error is the unexplained variance fraction of the average-referenced shared channels. '
                        'Each subset is recorded against one of its own channels; the reconstructor is fitted on '
                        'the training summaries.',
                        (
                            "Curves are the mean held-out error; the band is the P10–P90 of the random subsets' "
                            'mean held-out error over draws. The data-greedy curve includes the size of the 10-20 subset.'
                            if held_out
                            else 'Without held-out summaries the curves are training errors, optimistic for greedy '
                            "selection on the data; the band is the P10–P90 of the random subsets' training error."
                        ),
                    ],
                },
            )
            fig_path.write_text(svg, encoding='utf-8')
            sys.stderr.write(f"wrote {options['figure']}\n")

        def cell(row: dict[str, Any]) -> str:
            base = jsmath.to_fixed(float(row['train_error']), 3)
            if row.get('test_error'):
                return f"{base}/{jsmath.to_fixed(float(row['test_error']['mean']), 3)}"
            return base

        method_keys = list(report['methods'].keys())
        method_vals = list(report['methods'].values())
        methods_hdr = '\t'.join(method_keys)
        sys.stdout.write(f'count\t{methods_hdr}\trandom median\n')
        for k, count in enumerate(report['counts']):
            m_cells = '\t'.join(cell(m['counts'][k]) for m in method_vals)
            r_row = report['random']['counts'][k]
            r_cell = jsmath.to_fixed(float(r_row['train_error']['median']), 3)
            if r_row.get('test_error_mean'):
                r_cell += f"/{jsmath.to_fixed(float(r_row['test_error_mean']['median']), 3)}"
            sys.stdout.write(f'{count}\t{m_cells}\t{r_cell}\n')

        standard = report['standard_10_20']
        if standard:
            extra = f"\tdata greedy {cell(standard['data_same_count'])}" if standard.get('data_same_count') else ''
            sys.stdout.write(f"10-20 ({standard['count']})\t{cell(standard)}{extra}\n")
        sys.stdout.flush()

        left_parts = [
            f'{cnt} {role} summaries lack a channel and were left out'
            for cnt, role in ((len(report['training_skipped']), 'training'), (len(report['test_skipped']), 'held-out'))
            if cnt
        ]
        left_str = f" ({'; '.join(left_parts)})" if left_parts else ''
        sys.stderr.write(
            f"wrote {options['out']}: {len(report['universe'])} channels, {len(report['training'])} training and "
            f"{len(report['test'])} held-out summaries{left_str}; errors are training/held-out\n"
        )
        sys.stderr.flush()
    return 0


def _error_exit(message: str, translate: bool = True, status: int = 2) -> int:
    """``error: message`` and exit ``status``, 2 (refused) unless given: the service's message as the app shows it
    in English (plan 0007, slice 4); a system error's message (``translate`` false: a path is data) as it is."""
    from .english import english
    sys.stderr.write(f'error: {english(message) if translate else message}\n')
    sys.stderr.flush()
    return status


def _refusals() -> tuple[type, ...]:
    """The exceptions that refuse what a command was given, before its work began (exit status 2, plan 0007, S4):
    ``ValueError`` (every refusal of the service's checks, a plugin's selection, a JSON text that is no JSON) and the
    ``TypeError`` by which Node's code refuses an input of the wrong shape (``jobs.identity.JSTypeError``). Any other
    exception is an unexpected error: exit status 1."""
    from ..jobs.identity import JSTypeError
    return (ValueError, JSTypeError)


def _has_help_flag(argv: Sequence[str]) -> bool:
    """Whether ``argv`` asks for the help: no command, ``help``, or ``--help`` or ``-h`` wherever it stands, in an
    option's value position too (``design labels.tsv --out -h``, T16)."""
    if not argv or argv[0] in ('help', '--help', '-h'):
        return True
    index = 1
    while index < len(argv):
        token = argv[index]
        if token in ('--help', '-h'):
            return True
        if token.startswith('--'):
            count = REPEATED_OPTIONS.get(argv[0], {}).get(token[2:], 1)
            if any(item in ('--help', '-h') for item in argv[index + 1:index + 1 + count]):
                return True
            index += 1 + count
        else:
            index += 1
    return False


def run_science(argv: Sequence[str]) -> int:
    """Runs any scientific command with Node's option grammar and output bytes. Exit status (plan 0007, S4): 0 done,
    1 failed once the work began (a request, recording or case that failed, a fit that failed, what was computed and
    cannot be written, an unexpected error), 2 refused before it began (a usage error, an input that cannot be read or
    is refused: ``_refusals()`` and ``OSError``; a request of a batch that is refused, by its plugin too, is that
    request's failure). Node's command line gave 2 to all but a
    failed request, recording or case. ``help`` takes no arguments: one after it is a usage error (T17)."""
    if argv and argv[0] == 'help' and len(argv) > 1:
        return _error_exit('help takes no arguments')
    if _has_help_flag(argv):
        sys.stdout.write(HELP)
        sys.stdout.flush()
        return 0
    try:
        command, files, options = parse_science_args(argv)
        if command == 'design':
            if not files or not options.get('out'):
                raise ValueError('design needs input files and --out')
            design = design_from(files, options)
            with working():
                write_json(options['out'], design)
            sys.stderr.write(f"wrote {options['out']} ({design['name']})\n")
            sys.stderr.flush()
            return 0

        if command == 'pareto':
            if len(files) < 2 or not options.get('out'):
                raise ValueError('pareto needs at least two result files and --out')
            try:
                report = pareto_cli_report([(f, read_json(f)) for f in files], options.get('objectives'))
            except KeyError as error:
                # A run without a member a result has: refused naming it (T39).
                raise ValueError(f'a result is missing {error.args[0]}') from error
            except (IndexError, TypeError, AttributeError) as error:
                # A run of another shape than a result's: an input refused, not a failure (the review of slice 3).
                raise ValueError(str(error)) from error
            with working():
                write_json(options['out'], report)
                for row in report['rows']:
                    vals = '\t'.join(jsjson.number_to_string(float(row['values'][o])) for o in report['objectives'])
                    sys.stdout.write(f"{row['rank']}\t{row['name']}\t{vals}\n")
                sys.stdout.flush()
            front_count = sum(1 for row in report['rows'] if row['rank'] == 1)
            sys.stderr.write(f"wrote {options['out']}: {front_count} of {len(report['rows'])} on the front\n")
            sys.stderr.flush()
            return 0

        if command == 'channels':
            return _run_channels(files, options)

        if command == 'prior':
            if not files or not options.get('out'):
                raise ValueError('prior needs summary files and --out')
            from . import run as cli_run
            return cli_run.execute('prior', files, options)

        if command not in ('eeg-summary', 'export', 'evaluate', 'search', 'study'):
            raise ValueError(f'unknown command {command}\n\n{HELP}')
        if not options.get('out-dir'):
            raise ValueError(f'{command} needs --out-dir')

        if command == 'eeg-summary':
            if not files:
                raise ValueError('eeg-summary needs recording files')
            if 'label' in options and len(files) > 1:
                raise ValueError('--label applies to a single recording')
            names = [re.sub(r'\.(edf|bdf|rec|vhdr|set)$', '', os.path.basename(f), flags=re.IGNORECASE) for f in files]
            clash = next(
                (
                    name for k, name in enumerate(names)
                    if next(i for i, other in enumerate(names) if other.lower() == name.lower()) != k
                ),
                None,
            )
            if clash is not None:
                raise ValueError(
                    f'two recordings would both write {clash}.summary.json; run them into different --out-dir folders'
                )
            from . import run as cli_run
            return cli_run.execute('eeg-summary', files, options, recording_names=names)

        if command == 'export':
            writer = _format_plugin(options, 'writer')
            if writer is not None:
                if len(files) != 1:
                    raise ValueError('export takes one design file and --writer')
                if 'format' in options or 'labels' in options:
                    raise ValueError('--writer is instead of --format and --labels')
                from ..jobs import formats

                layout = read_json(files[0])
                root = _resolved_root(options.get('root'))
                # Every name and size is checked before any file is written (``layout_files.checked_writer_files``).
                prepared = formats.prepare_write(root, _compute_python(root, options), writer[0], writer[1], layout)
                written = _converted(lambda: formats.finish_write(root, prepared))
            else:
                if len(files) != 1 or not options.get('format'):
                    raise ValueError('export takes one design file and --format')
                if 'python' in options:
                    raise ValueError('--python applies to --writer')
                labels = options.get('labels')
                if labels is not None and labels not in ('yes', 'no'):
                    raise ValueError('--labels must be yes or no')
                written = export_files(files[0], options['format'], labels, root_option=options.get('root'))
            out_dir = Path(options['out-dir'])
            with working():  # the files are computed: what fails now is no refusal (plan 0007, S4)
                if writer is not None:
                    # Names the folder's file system holds as one file are refused before any is written (T51); a
                    # folder made for them is removed again, so that nothing is left.
                    made = [folder for folder in (out_dir, *out_dir.parents) if not folder.exists()]
                    out_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        _one_file_each(options['out-dir'], [item['name'] for item in written])
                    except ConversionFailed:
                        for folder in made:
                            with contextlib.suppress(OSError):
                                folder.rmdir()
                        raise
                for item in written:
                    out_dir.mkdir(parents=True, exist_ok=True)
                    target = nodepath.join(options['out-dir'], item['name'])
                    Path(target).write_text(item['text'], encoding='utf-8')
                    sys.stderr.write(f'wrote {target}\n')
            sys.stderr.flush()
            return 0

        if command not in ('evaluate', 'search', 'study'):
            raise ValueError(f'unknown command {command}\n\n{HELP}')
        if command == 'study' and len(files) != 1:
            raise ValueError('study takes one study file')
        if command == 'evaluate' and not files and not options.get('design'):
            raise ValueError('evaluate needs request files or --design')
        if command == 'search':
            has_inline_search = any(k in options for k in SEARCH_INLINE_OPTIONS)
            if files and has_inline_search:
                raise ValueError('search takes either request files or inline options, not both')
            if not files and not has_inline_search:
                raise ValueError('search needs request files')

        from . import run as cli_run
        return cli_run.execute(command, files, options)
    except Failed as failed:  # once the work began; a format plugin that failed once it ran (plan 0006, slice 10)
        return _error_exit(str(failed), translate=failed.translate, status=1)
    except OSError as error:  # an input that cannot be read
        from ..jobs.records import node_message
        return _error_exit(node_message(error), translate=False)
    except Exception as error:  # noqa: BLE001 - Node's command line gave every rejection exit status 2
        msg = getattr(error, 'message', None)
        text = msg if isinstance(msg, str) and msg else str(error)
        # A refusal exits 2; anything else is an unexpected error, a failure (plan 0007, S4).
        return _error_exit(text, status=2 if isinstance(error, _refusals()) else 1)
