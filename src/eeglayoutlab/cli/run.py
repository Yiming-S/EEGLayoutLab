"""Worker-running scientific CLI commands: ``evaluate``, ``search`` and ``study`` (phase 3 slice 6; U8, U10, U11, U15).

Follows ``webapp/scripts/eeglayoutlab.mjs`` statement by statement while using ``jobs.runtime.runtime_config``'s
service interpreter rule (U8): ``search`` runs and fingerprints ``config.python`` (``--python``, else
``EEG_COMPUTE_PYTHON``, else managed runtime, else installed ``P/bin/python``, else ``python3``); ``evaluate`` and
``study`` use ``config.native_python``. Writes no service records, queue files or workspace state (U10), and never
imports Python's stdlib ``json`` (B21).

Plan 0005 slice 15: ``search --head HEAD_ID`` (or a request with ``head_id``) searches on a published head of the root
with ``config.native_python`` and the worker module ``run_head_radius_compute``; its identity is the service's
(``jobs.head_search.head_search_identity``, no personal heads: a personal id fails with the service's message), so its
key equals the service's, and a refusal of the worker fails with the service's message.

Phase 4, slice 14: a run file (``science.RUN_SCHEMA``) and a study file (``STUDY_SCHEMA``) hold keys and identities,
so 0.4.0 writes ``eeglayoutlab-cli-run/2`` and ``eeglayoutlab-cli-study/2``. Both are read when a file is written,
so the comparisons with the Node CLI put 0.3's ``/1`` back.

Missing data (``jobs.missing_data``): a request of ``evaluate`` or ``search`` that passes its own checks and meets a
fault while the base model data is not installed fails (exit status 1, its error file) with the service's
``BASE_MISSING`` in place of the forward bank's ``ENOENT``, the terminal adding the command that installs it
(``quickstart.model_data_install_hint``); ``study`` refuses such a root after its own checks and before it prepares
a case (exit status 2). A shared layout's request (``design_head_ids``) whose heads are not installed, or with fewer
than two heads installed, fails as that request's failure with the message that names every head package to install
and its command (``shared_refusal``), in place of the schema's or the identity's own refusal.
"""
from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, replace
import errno
import importlib.util
import math
import os
import stat as statmod
import sys
from typing import Any, Optional, Sequence

from ..core import jsmath
from ..jobs import design as design_jobs, extensions as extension_jobs, launch, nodepath, radius as radius_jobs
from ..jobs.annotations import design_submission
from ..jobs.design_result import (PLUGIN_BOUNDS, PLUGIN_EXCLUDED, PLUGIN_METRICS_COUNT, PLUGIN_METRICS_LIMIT,
                                  DesignResultError, normalize_design_request, validate_design_result)
from ..jobs.fingerprint import runtime_identity
from ..jobs.head_search import (REFUSAL_CODES, SHARED_WORKER_SCRIPT, head_search_identity, is_shared_search,
                                refusal_message, shared_search_identity, uses_head_models)
from ..jobs.identity import UNDEFINED, JSTypeError, _js_string, _member, _same, design_context, js_truthy, request_key, to_number
from ..jobs.integrity import InputIntegrity
from ..jobs.kinds import deadline_flagged
from ..jobs.radius import (RadiusResultError, check_provenance, code_identity, job_timeout, radius_identity, submitted_request, validate_worker_result,
                           worker_input)
from ..jobs.radius_capacity import check as capacity_check, read_table as read_capacity_table
from ..jobs.records import node_message
from ..jobs.runtime import installed_environment, repository_root, runtime_config
from ..jobs.studies import aggregate_study, normalize_study_input, summarize_study_case
from ..jobs.worker import KILL_AFTER_SECONDS, WorkerError, start_worker
from ..schemas import jsjson
from . import science
from .science import read_json, stem, write_json

__all__ = [
    'STUDY_SCHEMA', 'CliEnvironment', 'build_environment', 'run_worker_sync',
    'with_data_prior', 'request_from_options', 'search_request_from_options',
    'evaluate_one', 'search_one', 'run_study', 'execute',
]

STUDY_SCHEMA = 'eeglayoutlab-cli-study/2'
# The worker of recorded EEG (covariance summaries and data-prior fits); only the command line starts it.
EEG_DATA_WORKER_SCRIPT = launch.worker('eeg_data')
SUMMARY_SCHEMA = 'eeg-covariance-summary/1'  # what ``prior`` reads; the fit checks the rest
MAX_CLI_OUTPUT_BYTES = 8 * 1024 * 1024

# The options of ``evaluate --design`` that set members of the request it builds (``request_from_options``), which a
# request file holds itself.
DESIGN_OPTIONS = ('radius', 'seed', 'action', 'noise', 'noise-plugin', 'noise-options', 'metric', 'metric-options',
                  'conductivity', 'head', 'robustness', 'min-spacing')

_NOISE_PRESETS: dict[str, Optional[dict[str, Any]]] = {
    'iid': None,
    'spatial_10': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 10},
    'spatial_20': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20},
    'spatial_40': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 40},
    'brain_background': {'kind': 'brain_background', 'fraction': 0.5},
}


@dataclass(frozen=True)
class CliEnvironment:
    root: str
    python: str
    inputs: InputIntegrity
    # Plan 0005 slice 15: the native interpreter, which runs a search on another head.
    native_python: Optional[str] = None


class WorkerFailed(RuntimeError):
    """A worker that failed: its message, and ``reason``, the code of its error line when that says why the request
    was refused (``refusal_reason``), else ``None`` (plan 0007, S10)."""

    def __init__(self, message: str, reason: Optional[str] = None):
        super().__init__(message)
        self.reason = reason


# The reasons a job with a plugin fails, as ``design_evaluation``'s error line carries them: the keys of
# ``adapters.extensions.running.REASONS``, a module the workers run, which the task system does not import
# (``tests/test_worker_closure.py``); ``tests/cli/test_exit_rule.py`` holds the two equal.
PLUGIN_RUN_REASONS = ('not_enabled', 'changed', 'origin', 'load', 'invalid_options', 'plugin_failed',
                      'invalid_covariance', 'calibration', 'invalid_describe', 'invalid_outputs')


def refusal_reason(code: Any) -> Optional[str]:
    """The ``code`` of a worker's error line when it says why the request was refused: a plugin's reason
    (``PLUGIN_RUN_REASONS``) or a head search's refusal (``jobs.head_search.REFUSAL_CODES``); else ``None``, also for
    the radius workers' ``invalid_request`` and ``compute_error``, which only say where a search stopped."""
    return code if isinstance(code, str) and (code in PLUGIN_RUN_REASONS or code in REFUSAL_CODES) else None


def error_record(raw: Any, error: BaseException) -> dict[str, Any]:
    """``<name>.error.json``: the request as it was given, the service's message (``error``) and, when the refusal has
    one, its ``reason`` (plan 0007, S10): a plugin's (``SelectionError``, ``PluginRunError``), a capacity refusal's,
    a worker's (``WorkerFailed``)."""
    record: dict[str, Any] = {'schema': science.RUN_SCHEMA, 'request': raw, 'error': _error_text(error)}
    reason = getattr(error, 'reason', None)
    if isinstance(reason, str) and reason:
        record['reason'] = reason
    return record


def _error_text(error: BaseException) -> str:
    if isinstance(error, OSError):
        return node_message(error)
    msg = getattr(error, 'message', None)
    return msg if isinstance(msg, str) and msg else str(error)


def build_environment(command: str, options: dict[str, str]) -> CliEnvironment:
    """Builds the CLI execution environment per U8 and Slice 3."""
    explicit_root = nodepath.resolve(options['root']) if options.get('root') else None
    root = repository_root(explicit_root)
    config = runtime_config(root, options.get('python'))
    python_exe = config.python if command == 'search' else config.native_python
    inputs = InputIntegrity(config.repository_root, installed_environment(config.repository_root))
    return CliEnvironment(root=config.repository_root, python=python_exe, inputs=inputs,
                          native_python=config.native_python)


async def _run_worker_async(
    env: CliEnvironment,
    script: str,
    request: Any,
    *,
    threads: int,
    timeout_ms: int,
    label: str,
    refusal: Optional[Any] = None,
    extensions: Optional[str] = None,
) -> Any:
    terminal: list[Any] = [None]
    failure: list[Optional[str]] = [None]
    reason: list[Optional[str]] = [None]  # the refusal's code of the last error line (plan 0007, S10)
    errored = [False]
    stopped: list[Optional[str]] = [None]
    last_progress = [-1]
    limit = str(threads)

    worker_env = {
        **os.environ,
        'OMP_NUM_THREADS': limit,
        'OPENBLAS_NUM_THREADS': limit,
        'MKL_NUM_THREADS': limit,
        'VECLIB_MAXIMUM_THREADS': limit,
        'PYTHONDONTWRITEBYTECODE': '1',
        'PYTHONUNBUFFERED': '1',
    }

    def on_event(event: dict[str, Any], _append: Any) -> None:
        ev_type = event.get('type', UNDEFINED)
        if _same(ev_type, 'progress'):
            num = to_number(event.get('progress', UNDEFINED))
            pct = math.floor(100.0 * (num if js_truthy(num) and math.isfinite(num) else 0.0))
            if pct >= last_progress[0] + 10 or pct == 100:
                last_progress[0] = pct
                raw_msg = event.get('message', None)
                msg_str = '' if raw_msg is None or raw_msg is UNDEFINED else _js_string(raw_msg)
                from .english import english  # the worker's stage text is the service's; the terminal reads English
                sys.stderr.write(f'  {label}: {pct}% {english(msg_str)}\n')
                sys.stderr.flush()
        if _same(ev_type, 'result'):
            terminal[0] = event.get('result', UNDEFINED)
        if _same(ev_type, 'error'):
            errored[0] = True
            # Plan 0005 slice 15: a head search's refusal line has numbers, not a message.
            refused = refusal(event) if refusal is not None else None
            message, code = event.get('message', UNDEFINED), event.get('code', UNDEFINED)
            reason[0] = refusal_reason(code)
            if refused is not None:
                failure[0] = refused
            elif message is not UNDEFINED and message is not None:
                failure[0] = _js_string(message)
            else:
                # A refusal line with no message (a joint search's, or a head search's whose numbers do not
                # validate): its code, not ``undefined`` (plan 0007, slice 4); without one, the exit status.
                failure[0] = f'the search was refused ({code})' if isinstance(code, str) and code else None

    def on_stderr(text: str) -> None:
        if not js_truthy(failure[0]):
            trimmed = jsjson.js_trim(text)
            if trimmed:
                failure[0] = trimmed.split('\n')[-1]

    def on_error(error: WorkerError) -> None:
        errored[0] = True  # a spawn or transport error is not a plugin's death
        failure[0] = error.message

    def on_stop(reason: str) -> None:
        stopped[0] = reason

    environment = launch.environment(env.root, script, worker_env)
    if extensions is not None:  # the plugins selected for this run (plan 0006, slice 7), after launch.environment
        environment[launch.EXTENSIONS_ENVIRONMENT] = extensions
    worker = await start_worker(
        env.python,
        ['-u', *launch.target(env.root, script)],
        cwd=env.root,
        env=environment,
        input=request,
        timeout=timeout_ms / 1000.0,
        max_output_bytes=MAX_CLI_OUTPUT_BYTES,
        on_event=on_event,
        on_stderr=on_stderr,
        on_error=on_error,
        on_stop=on_stop,
        on_close=None,
    )
    try:
        outcome = await worker.wait()
    except asyncio.CancelledError:
        # Ctrl+C: ``asyncio.run`` cancels this task, then raises ``KeyboardInterrupt`` (T41). The worker leads a process
        # group of its own (``start_worker``), which the terminal's signal does not reach: its group is stopped here
        # (SIGTERM, SIGKILL after ``KILL_AFTER_SECONDS``) and waited for, so that it does not run on unseen.
        worker.stop('interrupted')
        await asyncio.wait({asyncio.ensure_future(worker.wait())}, timeout=KILL_AFTER_SECONDS + 1)
        raise
    if stopped[0]:
        if stopped[0] == 'timeout':
            mins = jsjson.number_to_string(timeout_ms / 60000.0)
            raise RuntimeError(f'time limit of {mins} min reached')
        raise RuntimeError(f'stopped ({stopped[0]})')
    if outcome.code != 0 or not js_truthy(terminal[0]):
        code_text = 'null' if outcome.code is None else str(outcome.code)
        text = failure[0] if js_truthy(failure[0]) else f'worker exited with code {code_text}'
        # A worker that died with no error line while plugins were selected: which, and how (plan 0007, slice 4).
        death = extension_jobs.worker_death(extensions, outcome.code, outcome.signal) \
            if outcome.code != 0 and not errored[0] else None
        if death:
            text += f' (plugin{"s" if len(death[0]) > 1 else ""} {", ".join(death[0])}; {death[1]})'
        raise WorkerFailed(text, reason[0])
    return terminal[0]


def run_worker_sync(
    env: CliEnvironment,
    script: str,
    request: Any,
    *,
    threads: int,
    timeout_ms: int,
    label: str,
    refusal: Optional[Any] = None,
    extensions: Optional[str] = None,
) -> Any:
    return asyncio.run(_run_worker_async(env, script, request, threads=threads, timeout_ms=timeout_ms, label=label,
                                         refusal=refusal, extensions=extensions))


def with_data_prior(raw: Any, prior: Optional[dict[str, Any]]) -> Any:
    """``withDataPrior(raw, prior)`` from ``webapp/scripts/eeglayoutlab.mjs``, which also takes a request whose noise
    is independent, ``{"kind": "iid"}``, the default noise model that the service's check leaves out (T36). Another
    noise model raises ``ValueError``."""
    if not prior:
        return raw
    is_sub = isinstance(raw, dict) and raw.get('schema') == 'design-submission/1'
    request = raw.get('request') if is_sub else raw
    noise = request.get('noise_model') if isinstance(request, dict) else None
    if js_truthy(noise) and not (isinstance(noise, dict) and list(noise) == ['kind'] and noise['kind'] == 'iid'):
        raise ValueError('--data-prior replaces the noise model; remove noise_model from the request')
    merged = {**(request if isinstance(request, dict) else {}), 'data_prior': prior}
    return {**raw, 'request': merged} if is_sub else merged


def request_from_options(options: dict[str, Any]) -> dict[str, Any]:
    """``requestFromOptions(options)`` from ``webapp/scripts/eeglayoutlab.mjs``; and, since plan 0006, the plugins of
    ``--noise-plugin`` (slice 7) and ``--metric`` (slice 8, ``extension_metrics``, the request's last member).

    An option given sets its member, whatever its value (T15); a blank one is refused (``_refuse_blank_options``)."""
    _refuse_blank_options(options)
    design = read_json(options['design'])
    if design is None:
        raise JSTypeError("Cannot destructure property 'electrode_names' of 'design' as it is null.")
    action = options.get('action', 'evaluate')
    noise_name = options.get('noise')
    if noise_name is not None and noise_name not in _NOISE_PRESETS:
        raise ValueError(f'unknown --noise {noise_name}')
    noise_val = _NOISE_PRESETS.get(noise_name) if noise_name is not None else None
    plugin = noise_plugin(options)
    if plugin is not None:
        noise_val = plugin
    metrics = metric_plugins(options)
    design_dict = design if isinstance(design, dict) else {}
    electrode_names = design_dict.get('electrode_names')
    source_metadata = design_dict.get('source_metadata')
    scientific = {k: v for k, v in design_dict.items() if k not in ('electrode_names', 'source_metadata')}
    request: dict[str, Any] = {
        'action': action,
        'design': scientific,
        'radius_mm': jsmath.js_number(options.get('radius', '6')),
        'seed': jsmath.js_number(options.get('seed', '42')),
    }
    if noise_val:
        request['noise_model'] = noise_val
    if 'conductivity' in options:
        request['conductivity_scenario'] = options['conductivity']
    if 'head' in options:
        request['head_id'] = options['head']
    if 'robustness' in options:
        request['robustness'] = options['robustness']
    if 'min-spacing' in options:  # plan 0005 slice 9: 4 is dropped by the normalizer
        request['min_spacing_mm'] = jsmath.js_number(options['min-spacing'])
    if metrics is not None:
        request['extension_metrics'] = metrics
    if js_truthy(electrode_names):
        envelope: dict[str, Any] = {
            'schema': 'design-submission/1',
            'request': request,
            'electrode_names': electrode_names,
        }
        if js_truthy(source_metadata):
            envelope['source_metadata'] = source_metadata
        return envelope
    return request


def _refuse_blank_options(options: dict[str, Any],
                          names: Sequence[str] = ('seed', 'head', 'conductivity', 'robustness')) -> None:
    """``ValueError`` (exit status 2, before any request runs) for a blank option of ``names``: ``--seed``,
    ``--head``, ``--conductivity`` or ``--robustness`` of ``evaluate --design`` (T15), ``--head`` or ``--seed-index``
    of a search without request files, as the Python interface refuses a blank value: Node's command line dropped a
    blank condition (Ernie for ``--head ''``) and read a blank seed as 0."""
    blank = next((name for name in names if name in options and not jsjson.js_trim(options[name])), None)
    if blank is not None:
        raise ValueError(f'--{blank} needs a value')


def noise_plugin(options: dict[str, str]) -> Optional[dict[str, Any]]:
    """``--noise-plugin NAME`` with ``--noise-options JSON`` (one JSON object, default ``{}``): the request's
    ``{kind: "plugin", id, options}`` (plan 0006, slice 7), its options made canonical later by the plugin's
    declaration (``jobs.extensions.select``); ``None`` without ``--noise-plugin``."""
    name = options.get('noise-plugin')
    if name is None:
        if 'noise-options' in options:
            raise ValueError('--noise-options needs --noise-plugin')
        return None
    if 'noise' in options:
        raise ValueError('--noise and --noise-plugin are exclusive')
    return {'kind': 'plugin', 'id': _plugin_name(name, '--noise-plugin'),
            'options': _json_object(options.get('noise-options', '{}'), '--noise-options')}


def _plugin_name(name: str, flag: str) -> str:
    """``name`` if it is a plugin's name (``adapters.extensions.options.check_name``); else ``ValueError`` (exit
    status 2, before anything is written), as the request's own check would refuse it after the batch began."""
    from ..adapters.extensions import options as plugin_options
    try:
        return plugin_options.check_name(name)
    except plugin_options.DeclarationError:
        raise ValueError(f'{flag} {jsjson.stringify(name)} is no plugin\'s name (lowercase words joined by dots, '
                         f'such as "example.exponential", at most {plugin_options.MAX_NAME} characters)') from None


def _json_object(text: str, flag: str) -> dict[str, Any]:
    try:
        given = jsjson.parse(text)
    except ValueError:
        raise ValueError(f'{flag} must be one JSON object') from None
    if not isinstance(given, dict):
        raise ValueError(f'{flag} must be one JSON object')
    return given


def metric_plugins(options: dict[str, Any]) -> Optional[list[dict[str, Any]]]:
    """``--metric NAME`` (repeated, each name once, at most ``PLUGIN_METRICS_LIMIT``) with ``--metric-options NAME
    JSON`` (one JSON object, default ``{}``, at most once for each metric named by ``--metric``): the request's
    ``extension_metrics`` (plan 0006, slice 8), ``[{id, options}]`` sorted by id whatever the order of the flags, the
    options made canonical later by each plugin's declaration (``jobs.extensions.select``); ``None`` without
    ``--metric``. Anything else raises ``ValueError`` (exit status 2, before anything runs)."""
    names = list(options.get('metric') or ())
    given = list(options.get('metric-options') or ())
    if not names:
        if given:
            raise ValueError('--metric-options needs --metric')
        return None
    for name in names:
        _plugin_name(name, '--metric')
    twice = next((name for index, name in enumerate(names) if name in names[:index]), None)
    if twice is not None:
        raise ValueError(f'--metric {twice} is given twice')
    if len(names) > PLUGIN_METRICS_LIMIT:
        raise ValueError(f'at most {PLUGIN_METRICS_LIMIT} --metric may be given')
    chosen: dict[str, dict[str, Any]] = {}
    for name, text in given:
        if name not in names:
            raise ValueError(f'--metric-options {name} names no --metric')
        if name in chosen:
            raise ValueError(f'--metric-options {name} is given twice')
        chosen[name] = _json_object(text, '--metric-options')
    return [{'id': name, 'options': chosen.get(name, {})} for name in sorted(names)]


def search_request_from_options(options: dict[str, str]) -> dict[str, Any]:
    """Builds a canonical ``radius-search`` request from inline CLI flags (U15)."""
    missing = [flag for flag in ('regions', 'radius', 'mode') if flag not in options]
    if missing:
        flags = ', '.join(f'--{flag}' for flag in missing)
        raise ValueError(f'inline search needs {flags}')
    noise_name = options.get('noise')
    if noise_name is not None and noise_name not in _NOISE_PRESETS:
        raise ValueError(f'unknown --noise {noise_name}')
    noise_val = _NOISE_PRESETS.get(noise_name) if noise_name is not None else None
    request: dict[str, Any] = {
        'region_count': jsmath.js_number(options['regions']),
        'radius_mm': jsmath.js_number(options['radius']),
        'mode': options['mode'],
    }
    if 'masks' in options:
        request['mask_codes'] = [trimmed for item in options['masks'].split(',') if (trimmed := jsjson.js_trim(item))]
    if 'electrodes' in options:
        request['electrode_count'] = jsmath.js_number(options['electrodes'])
    if 'allocation' in options:
        request['allocation_mode'] = options['allocation']
    if 'objective' in options:
        # The objectives' names in the study's records; ``min_field_sensitivity20`` is the default ``min`` (plan
        # 0007, slice 6: it named ``default``, which the request check refuses).
        obj_aliases = {
            'min_field_sensitivity20': 'min',
            'subspace_info_composite': 'composite',
        }
        request['objective_mode'] = obj_aliases.get(options['objective'], options['objective'])
    if noise_val:
        request['noise_model'] = noise_val
    if 'min-spacing' in options:  # plan 0005 slice 9: 4 is dropped by the normalizer
        request['min_spacing_mm'] = jsmath.js_number(options['min-spacing'])
    if 'seed-index' in options:  # plan 0005 slice 12: index 0 is the request without the field
        raw_seed = options['seed-index']
        # A blank value stays text, which normalize_request refuses as it refuses 10; Number('') is 0, which would run
        # seed 0 without a word.
        seed_index = jsmath.js_number(raw_seed) if jsjson.js_trim(raw_seed) else raw_seed
        if seed_index != 0:
            request['seed_index'] = seed_index
    if 'head' in options:  # plan 0005 slice 15: a blank id is refused by normalize_request, never Ernie
        request['head_id'] = options['head']
    return request


def search_time_limit(options: dict[str, str]) -> Any:
    """Batch 3: the ``--time-limit`` of a search, ``UNDEFINED`` without the flag (each request file's own limit
    applies), else ``None`` for the default 135 s or the limit; a value that is not an integer from 30 to 900 raises
    ``TIME_LIMIT``."""
    if 'time-limit' not in options:
        return UNDEFINED
    from ..schemas.radius_search import TIME_LIMIT, time_limit_or_none

    raw = options['time-limit']
    if not jsjson.js_trim(raw):  # Number('') is 0, which the range refuses too; the message is the limit's
        raise ValueError(TIME_LIMIT)
    return time_limit_or_none(jsmath.js_number(raw))


def deadline_warning(result: Any) -> str:
    """Batch 3: the stderr line of a search the time limit cut before the work budget (the exit status stays 0)."""
    stop = _member(_member(result, 'diagnostics'), 'search_stop')
    limit = _member(stop, 'time_limit_seconds')
    text = jsjson.number_to_string(limit) if jsjson.is_number(limit) else '?'
    return f'  warning: time limit of {text} s reached before the work budget; the result depends on this machine\n'


def _normalized(body: Any) -> dict[str, Any]:
    """``normalize_design_request(body)``; a request that selects a plugin outside the bounds of every plugin
    (``PLUGIN_BOUNDS``: another action, head, conductivity scenario, robustness or a data prior), or more metric
    plugins than ``PLUGIN_METRICS_LIMIT`` (``PLUGIN_METRICS_COUNT``, plan 0006 slice 8), is refused as a selection is,
    ``SelectionError`` with ``bounds`` and the member as its detail (``extension_metrics`` for the number of metrics),
    naming the first plugin it selects in key order: the request fails with it, wherever it is in the run, exit status
    1 with ``bounds`` as the ``reason`` of its error file (plan 0007, S4 and S10; 0.5 refused the run with 2 when it
    was the first request). The service and the Python interface answer the same request with their own message, as a
    request they cannot read."""
    try:
        return normalize_design_request(body)
    except DesignResultError as error:
        if str(error) not in (PLUGIN_BOUNDS, PLUGIN_METRICS_COUNT):
            raise
        from ..jobs.extensions import SelectionError  # here: the catalog of plugins is read for a plugin request only

        if str(error) == PLUGIN_METRICS_COUNT:
            member = 'extension_metrics'
        else:
            member = 'action' if not _same(body.get('action', UNDEFINED), 'evaluate') else \
                next(name for name in PLUGIN_EXCLUDED if name in body)
        noise = body.get('noise_model')
        keys = [f"noise_models:{noise['id']}"] if isinstance(noise, dict) and noise.get('kind') == 'plugin' else []
        keys += [f"metrics:{item['id']}" for item in body.get('extension_metrics') or ()]
        raise SelectionError('bounds', sorted(keys)[0], 'evaluation', member) from None


def evaluate_one(env: CliEnvironment, raw: Any) -> dict[str, Any]:
    """``evaluateOne(env, raw)`` from ``webapp/scripts/eeglayoutlab.mjs``."""
    submitted = design_submission(raw)
    body = submitted['request']
    electrode_names = submitted.get('electrode_names')
    source_metadata = submitted.get('source_metadata')
    request = _normalized(body)
    # Plan 0006, slices 7 and 8: the plugins (noise, metrics) are selected (``SelectionError``: refused before the
    # worker), their options made canonical, and selected again after the calculation, which must give the same key.
    selected = design_jobs.plugin_selection(env.root, env.python, request)
    extensions = None
    if selected is not None:
        request, chosen = selected
        extensions = chosen
    context = design_context(env.root, env.python, env.inputs, request,
                             extensions=extensions.extensions() if extensions is not None else None)
    result = run_worker_sync(
        env, design_jobs.WORKER_SCRIPT, request, threads=1, timeout_ms=600000, label=request['action'],
        extensions=extensions.payload() if extensions is not None else None,
    )
    validate_design_result(result, request, context.admission)
    if extensions is not None:
        try:
            again = design_jobs.plugin_selection(env.root, env.python, request)
        except ValueError as error:
            raise RuntimeError(f'inputs or code changed during the calculation: {error}') from None
        extensions = again[1]
    after = design_context(env.root, env.python, env.inputs, request,
                           extensions=extensions.extensions() if extensions is not None else None)
    if after.key != context.key:
        raise RuntimeError('inputs or code changed during the calculation')
    out: dict[str, Any] = {
        'schema': science.RUN_SCHEMA,
        'service': 'design-evaluation',
        'request': request,
        'key': context.key,
        'identity': context.identity,
    }
    if electrode_names:
        ann: dict[str, Any] = {'electrode_names': electrode_names}
        if source_metadata:
            ann['source_metadata'] = source_metadata
        out['annotation'] = ann
    out['result'] = result
    return out


SEARCH_TIMEOUT_MS = 180000


def _missing_heads(env: CliEnvironment, raw: Any, error: ValueError) -> None:
    """Raises the refusal that names the head packages a shared layout's request ``raw`` needs
    (``missing_data.shared_refusal``) in place of ``error``; returns when ``error`` is about something else."""
    from ..jobs.missing_data import shared_refusal

    refusal = shared_refusal(env.root, raw, error)
    if refusal is not None:
        raise refusal from None


def _missing_base(root: str, error: BaseException) -> Optional[ValueError]:
    """The failure of a request of ``evaluate`` or ``search`` that met a fault, not a refusal, while the base model
    data is not installed for ``root``: the service's ``BASE_MISSING``, as it answers such a submission (400), in
    place of the fault (the forward bank's ``ENOENT``); ``None`` for a refusal, which the request's own checks give
    before it reads the bank, and when the data is installed. The request fails (exit status 1), as every request
    that cannot be computed does (plan 0007, S4)."""
    if isinstance(error, ValueError):
        return None
    from ..jobs.missing_data import BASE_MISSING, base_installed

    return None if base_installed(root) else ValueError(BASE_MISSING)


def _refuse_missing_base(root: str) -> None:
    """``ValueError`` (exit status 2, before any case is prepared) when the base model data is not installed for
    ``root``: ``study`` prepares every case, reading the forward bank, before the first runs, and what refuses one
    refuses the study."""
    from ..jobs.missing_data import BASE_MISSING_ENGLISH, base_installed

    if not base_installed(root):
        from .quickstart import model_data_install_hint

        raise ValueError(f'{BASE_MISSING_ENGLISH}.\n{model_data_install_hint(root, "base")}')


def search_one(env: CliEnvironment, raw: Any, time_limit: Any = UNDEFINED) -> dict[str, Any]:
    """``searchOne(env, raw)`` from ``webapp/scripts/eeglayoutlab.mjs``, with the masks in catalog order
    (``submitted_request``, plan 0005 decision K6), as the service computes them. A request its root's capacity
    table refuses (plan 0005 slice 9) raises that refusal before the worker starts.

    Batch 3: the run's time limit is ``time_limit`` (``--time-limit``: ``None`` for the default 135 s) or, without the
    flag, the request file's own ``time_limit_seconds`` (``split_submission``); it enters neither the request nor the
    key. The worker reads it beside the request when it is not the default, and its timeout grows by the excess over
    135 s, as the service's does."""
    from ..schemas.radius_search import split_submission

    raw, run = split_submission(raw)
    limit = run.get('time_limit_seconds') if time_limit is UNDEFINED else time_limit
    try:
        request = submitted_request(raw)
    except ValueError as error:
        _missing_heads(env, raw, error)
        raise
    stdin = worker_input(request, limit)
    timeout_ms = int(job_timeout(SEARCH_TIMEOUT_MS, limit) * 1000)
    capacity_check(request, read_capacity_table(env.root) if request.get('min_spacing_mm') is not None else None)
    if uses_head_models(request):
        env = replace(env, python=env.native_python or env.python)
        shared = is_shared_search(request)
        build_identity = shared_search_identity if shared else head_search_identity
        try:
            identity = build_identity(env.root, request, code_identity(env.root), env.inputs, env.python,
                                      None, runtime_identity(env.python, env.root))
        except ValueError as error:
            _missing_heads(env, raw, error)
            raise
        result = run_worker_sync(
            env, SHARED_WORKER_SCRIPT if shared else radius_jobs.HEAD_WORKER_SCRIPT, stdin,
            threads=2, timeout_ms=timeout_ms, label='search',
            refusal=lambda event: (refusal_message(request.get('head_id'), event) if event.get('code', UNDEFINED) in REFUSAL_CODES
                                   else None))
    else:
        runtime = runtime_identity(env.python, env.root)
        identity = radius_identity(env.root, request, code_identity(env.root), runtime)
        result = run_worker_sync(
            env, radius_jobs.WORKER_SCRIPT, stdin, threads=2, timeout_ms=timeout_ms, label='search'
        )
    validate_worker_result(result, request)
    provenance = _member(result, 'provenance')
    try:
        # The modules the worker ran and, with a data prior, the atlas it read are those of the key.
        check_provenance(identity, provenance)
    except RadiusResultError:
        raise RuntimeError('scientific code changed during the search') from None
    if _member(result, 'status') == 'completed':
        env.inputs.verify(provenance)
    return {
        'schema': science.RUN_SCHEMA,
        'service': 'radius-search',
        'request': request,
        'key': request_key(request, identity),
        'identity': identity,
        'result': result,
    }


def run_study(env: CliEnvironment, raw_input: Any) -> dict[str, Any]:
    """``study(env, input)`` from ``webapp/scripts/eeglayoutlab.mjs``."""
    normalized = normalize_study_input(raw_input)
    _refuse_missing_base(env.root)  # after the study's own checks, before its cases are prepared (exit status 2)
    heads = normalized['protocol'] == 'heads'
    cases: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    requests = normalized['requests']
    total = len(requests)
    # Every case is prepared (its head, its condition and its inputs resolved) before the first runs (T40): what
    # refuses one, a head that is not installed among them, refuses the study (exit status 2), whatever its place.
    for request in requests:
        design_context(env.root, env.python, env.inputs, request)
    for index, request in enumerate(requests):
        if heads:
            label = str(request['head_id'])
        else:
            seed_s = jsjson.number_to_string(request['seed'])
            rad_s = jsjson.number_to_string(request['radius_mm'])
            label = f'seed {seed_s}, {rad_s} mm'
        sys.stderr.write(f'case {index + 1}/{total} ({label})\n')
        sys.stderr.flush()
        # Before the first case runs, what is raised refuses the study (exit status 2); once one ran, it is a failure
        # of the study (exit status 1, plan 0007, S4).
        with science.working() if cases else contextlib.nullcontext():
            context = design_context(env.root, env.python, env.inputs, request)
            identity_sha256 = jsjson.sha256_hex(context.identity)
            if not heads and cases and identity_sha256 != cases[0]['identity_sha256']:
                raise RuntimeError('scientific identity changed between cases')
        try:
            result = run_worker_sync(
                env, design_jobs.WORKER_SCRIPT, request, threads=1, timeout_ms=600000, label=label
            )
            validate_design_result(result, request, context.admission)
            cases.append({
                'index': index,
                'request': request,
                'key': context.key,
                'identity_sha256': identity_sha256,
                'status': 'completed',
                'error': None,
                'summary': summarize_study_case(result),
            })
            runs.append({
                'index': index,
                'run': {
                    'schema': science.RUN_SCHEMA,
                    'service': 'design-evaluation',
                    'request': request,
                    'key': context.key,
                    'identity': context.identity,
                    'result': result,
                },
            })
        except Exception as error:  # noqa: BLE001 - per-case failure recorded in study.json
            cases.append({
                'index': index,
                'request': request,
                'key': context.key,
                'identity_sha256': identity_sha256,
                'status': 'failed',
                'error': _error_text(error),
                'summary': None,
            })
    with science.working():
        metadata = {k: v for k, v in normalized.items() if k != 'requests'}
        study_identity_sha = (
            jsjson.sha256_hex([entry['identity_sha256'] for entry in cases])
            if heads
            else cases[0]['identity_sha256']
        )
        study_record = {
            'schema': STUDY_SCHEMA,
            **metadata,
            'identity_sha256': study_identity_sha,
            'cases': cases,
            'aggregation': aggregate_study(normalized['protocol'], cases),
        }
    return {'runs': runs, 'study': study_record}


def _summary_options(band: Any, epoch: Any, label: Any) -> None:
    """The checks of ``eeg-summary``'s ``--band``, ``--epoch`` and ``--label`` that the worker makes
    (``workers/eeg_data.py``), made before any worker starts, as the Python interface makes them
    (``api.summarize_recording``), on the values as the worker would read them (a number that is no number, ``NaN``,
    is ``null`` there): ``ValueError`` (exit status 2, T4), where each recording failed with them."""
    request = jsjson.parse(jsjson.stringify({'band_hz': band, 'epoch_s': epoch, 'label': label}))
    band, epoch, label = request['band_hz'], request['epoch_s'], request['label']
    if not isinstance(band, list) or len(band) != 2 or not all(jsjson.is_number(item) for item in band):
        raise ValueError('band_hz must be two numbers')
    if not jsjson.is_number(epoch) or not .5 <= epoch <= 10:
        raise ValueError('epoch_s must be 0.5 to 10 seconds')
    if label is not None and (not isinstance(label, str) or len(label) > 200):
        raise ValueError('label must be text of at most 200 characters')


def _readable(path: str) -> None:
    """Opens the recording ``path`` for reading and closes it again: ``OSError`` (exit status 2, before any worker
    starts) when it is missing, a folder or cannot be read (T5), as a request file that cannot be read is refused.
    A named pipe is opened without waiting for a writer."""
    handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0))
    try:
        if statmod.S_ISDIR(os.fstat(handle).st_mode):
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), path)
    finally:
        os.close(handle)


def execute(
    command: str,
    files: Sequence[str],
    options: dict[str, str],
    *,
    recording_names: Optional[Sequence[str]] = None,
) -> int:
    """Executes ``evaluate``, ``search``, ``study``, ``prior`` or ``eeg-summary`` and returns Node's exit code. A
    command interrupted (Ctrl+C) says ``interrupted`` on stderr and exits 130, as a shell gives a command that SIGINT
    ended, with no traceback (T41); a worker that ran was stopped and waited for (``_run_worker_async``)."""
    try:
        return _execute(command, files, options, recording_names=recording_names)
    except KeyboardInterrupt:
        sys.stderr.write('interrupted\n')
        sys.stderr.flush()
        return 130


def _execute(
    command: str,
    files: Sequence[str],
    options: dict[str, str],
    *,
    recording_names: Optional[Sequence[str]] = None,
) -> int:
    if command != 'eeg-summary' and importlib.util.find_spec('pydantic') is None:
        from .main import _service_hint
        raise ValueError(f'{command} needs pydantic; {_service_hint()}')

    if command == 'prior':
        from ..schemas.options import DATA_PRIOR_REGIONS, data_prior_from_file
        from .science import summary_files

        inputs = summary_files(files)
        if not inputs:
            raise ValueError('no covariance summaries found')
        for path in inputs:  # refused before the fit (exit 2): a file that is no summary; what the fit refuses is 1
            summary = science.read_json(path)
            if not isinstance(summary, dict) or summary.get('schema') != SUMMARY_SCHEMA:
                raise ValueError(f'{path} is not a covariance summary ({SUMMARY_SCHEMA})')
        env = build_environment('prior', options)
        sys.stderr.write(f'scientific root {env.root}\npython {env.python}\n{len(inputs)} summaries\n')
        sys.stderr.flush()
        with science.working():  # the fit, and the prior it writes: a failure is exit status 1 (plan 0007, S4)
            prior_res = run_worker_sync(
                env, EEG_DATA_WORKER_SCRIPT, {'action': 'prior', 'files': inputs},
                threads=4, timeout_ms=3600000, label='prior',
            )
            data_prior_from_file(prior_res)
            write_json(options['out'], prior_res)
            req = prior_res['request']
            held = prior_res['fit'].get('held_out')
            lines = [
                f"{region}\t{jsjson.number_to_string(float(req['region_gain'][k]))}"
                for k, region in enumerate(DATA_PRIOR_REGIONS)
            ]
            noise_str = (
                f"rho {jsjson.number_to_string(float(req['rho']))}, L {jsjson.number_to_string(float(req['length_mm']))} mm"
                if js_truthy(req.get('rho'))
                else 'independent'
            )
            lines.append(f'noise\t{noise_str}')
            if js_truthy(held):
                lines.append(
                    f"held-out\t{jsjson.number_to_string(float(held['prior_better_count']))}/"
                    f"{jsjson.number_to_string(float(held['summaries']))} better than the area prior, "
                    f"shrinkage {jsjson.number_to_string(float(held['selected_shrinkage']))}"
                )
            else:
                lines.append('held-out\tnot run (fewer than 3 summaries)')
            sys.stdout.write('\n'.join(lines) + '\n')
            sys.stdout.flush()
            sys.stderr.write(f"wrote {options['out']} ({len(prior_res['channels'])} channels, id {prior_res['id']})\n")
            sys.stderr.flush()
        return 0

    if command == 'eeg-summary':
        import re as _re

        band: list[Any] = (
            [1, 40]
            if 'band' not in options
            else [jsmath.js_number(x) for x in options['band'].split(',')]
        )
        epoch: Any = 2 if 'epoch' not in options else jsmath.js_number(options['epoch'])
        _summary_options(band, epoch, options.get('label', None))
        for file_path in files:
            _readable(file_path)
        out_dir = nodepath.resolve(options['out-dir'])
        names = list(recording_names) if recording_names is not None else [
            _re.sub(r'\.(edf|bdf|rec|vhdr|set)$', '', os.path.basename(f), flags=_re.IGNORECASE)
            for f in files
        ]
        env = build_environment('eeg-summary', options)
        sys.stderr.write(f'scientific root {env.root}\npython {env.python}\n')
        sys.stderr.flush()
        failed = 0
        for k, file_path in enumerate(files):
            name = names[k]
            sys.stderr.write(f'{name}\n')
            sys.stderr.flush()
            try:
                summary = run_worker_sync(
                    env,
                    EEG_DATA_WORKER_SCRIPT,
                    {
                        'action': 'summary',
                        'path': nodepath.resolve(file_path),
                        'band_hz': band,
                        'epoch_s': epoch,
                        'label': options.get('label', None),
                    },
                    threads=1,
                    timeout_ms=1800000,
                    label='summary',
                )
                target = nodepath.join(out_dir, f'{name}.summary.json')
                write_json(target, summary)
                epochs = summary.get('epochs') or {}
                sys.stderr.write(
                    f"  wrote {target} ({len(summary.get('channels') or ())} channels, "
                    f"{epochs.get('used')}/{epochs.get('analysed')} epochs)\n"
                )
                sys.stderr.flush()
            except Exception as error:  # noqa: BLE001
                failed += 1
                from .english import english
                sys.stderr.write(f'  failed: {english(_error_text(error))}\n')
                sys.stderr.flush()
        return 1 if failed else 0

    from ..schemas.options import data_prior_from_file

    if command == 'evaluate' and files:
        _request_files_alone(options)
    elif command == 'evaluate':
        _refuse_blank_options(options)
    elif command == 'search' and not files:
        _refuse_blank_options(options, ('head', 'seed-index'))
    if command != 'study':
        _distinct_names(files)
    env = build_environment(command, options)
    out_dir = nodepath.resolve(options['out-dir'])
    sys.stderr.write(f'scientific root {env.root}\npython {env.python}\n')
    sys.stderr.flush()

    if command == 'study':
        outcome = run_study(env, read_json(files[0]))
        record = outcome['study']
        with science.working():  # the cases ran: what fails now is no refusal (plan 0007, S4)
            for item in outcome['runs']:
                idx_str = str(item['index'] + 1).zfill(2)
                write_json(nodepath.join(out_dir, 'cases', f'{idx_str}.result.json'), item['run'])
            study_path = nodepath.join(out_dir, 'study.json')
            write_json(study_path, record)
        completed = record['aggregation']['completed_cases']
        sys.stderr.write(f"wrote {study_path}: {completed}/{len(record['cases'])} cases completed\n")
        sys.stderr.flush()
        return 0 if completed == len(record['cases']) else 1

    prior = data_prior_from_file(read_json(options['data-prior'])) if options.get('data-prior') else None
    inline = True
    if command == 'evaluate' and options.get('design'):
        raw_jobs = [('request', request_from_options(options))]
    elif command == 'search' and not files:
        raw_jobs = [('search', search_request_from_options(options))]
    else:
        raw_jobs = [(stem(path), read_json(path)) for path in files]
        inline = False
    if inline and prior is not None:
        # Without request files both come from the options: a conflict is a usage error, refused before the request
        # runs (exit status 2); a request file's conflict is that request's failure (T36).
        with_data_prior(raw_jobs[0][1], prior)
    time_limit = search_time_limit(options) if command == 'search' else UNDEFINED
    failed = 0
    hinted = False
    for name, given in raw_jobs:
        sys.stderr.write(f'{name}\n')
        sys.stderr.flush()
        raw = given
        try:
            # The prior is put into each request in turn: a request it conflicts with is that request's failure (T36).
            raw = with_data_prior(given, prior)
            run_record = evaluate_one(env, raw) if command == 'evaluate' else search_one(env, raw, time_limit)
            out_path = _write_outcome(out_dir, name, 'result', run_record)
            sys.stderr.write(f"  wrote {out_path} (key {run_record['key'][:12]})\n")
            if command == 'search' and deadline_flagged(run_record.get('result')):
                sys.stderr.write(deadline_warning(run_record['result']))
            sys.stderr.flush()
        except Exception as error:  # noqa: BLE001 - batch item failure writes <name>.error.json and exits 1
            # Every request of a batch is the command's work: one the service's checks refuse, a plugin that cannot
            # be used among them, is that request's failure, whatever its place (plan 0007, S4; 0.5 exited 2).
            failed += 1
            missing = _missing_base(env.root, error)
            record = error_record(raw, missing or error)
            with science.working():
                _write_outcome(out_dir, name, 'error', record)
            from .english import english  # the file keeps the service's text; the terminal reads English
            sys.stderr.write(f"  failed: {english(record['error'])}\n")
            if missing is not None and not hinted:
                from .quickstart import model_data_install_hint

                sys.stderr.write(f"{model_data_install_hint(env.root, 'base')}\n")
                hinted = True
            sys.stderr.flush()
    return 1 if failed else 0


def _request_files_alone(options: dict[str, Any]) -> None:
    """``ValueError`` (exit status 2, before any request runs) when ``evaluate`` is given request files with
    ``--design`` (T2) or with an option that sets a member of the request ``--design`` builds (``DESIGN_OPTIONS``,
    T3): a request file is computed as it is written, so such an option would be ignored without a word. ``search``
    refuses its inline options with request files likewise."""
    if 'design' in options:
        raise ValueError('evaluate takes either request files or --design, not both')
    given = [f'--{name}' for name in options if name in DESIGN_OPTIONS]
    if given:
        raise ValueError(f'{", ".join(given)} appl{"ies" if len(given) == 1 else "y"} to evaluate --design, not to '
                         'request files')


def _distinct_names(files: Sequence[str]) -> None:
    """``ValueError`` (exit status 2, before any request runs) when two request files have one name, ignoring case
    (T1): they would write one ``<name>.result.json`` on a file system that ignores case, the second's outcome
    replacing the first's, as ``eeg-summary`` refuses two recordings of one name."""
    seen: dict[str, str] = {}
    for path in files:
        name = stem(path)
        if name.casefold() in seen:
            raise ValueError(f'two requests would both write {name}.result.json ({seen[name.casefold()]}, {path}); '
                             'rename one, or run them into different --out-dir folders')
        seen[name.casefold()] = path


def _write_outcome(out_dir: str, name: str, outcome: str, record: dict[str, Any]) -> str:
    """Writes ``<name>.<outcome>.json`` (``outcome`` ``result`` or ``error``) and removes the request's file of the
    other outcome, which an earlier run in the same folder left (T20), so that the folder holds the last outcome
    alone. Returns the path written."""
    path = nodepath.join(out_dir, f'{name}.{outcome}.json')
    write_json(path, record)
    other = 'error' if outcome == 'result' else 'result'
    with contextlib.suppress(FileNotFoundError):
        os.unlink(nodepath.join(out_dir, f'{name}.{other}.json'))
    return path
