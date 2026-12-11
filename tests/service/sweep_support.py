"""The radius sweeps under test (plan 0005 slice 11; test_radius_sweeps.py, test_serve_worker.py).

``SWEEP_WORKER`` replaces the radius worker with a stand-in that speaks both of the real worker's
modes: one request on stdin (one-shot), or ``--serve``, a ``ready`` line and then one request per line, each answered
with its result and another ``ready``. It builds a result ``validate_worker_result`` accepts for any request (K points
13 mm apart or the spacing plus 1, balanced regions, the provenance of ``R/sweep-worker.json``) and plays the behaviour
that file's ``plan`` names for ``<electrode_count>/<radius_mm>``: ``no_layout``, ``crash`` (exit 1 with a traceback on
stderr), ``hold`` (sleep until stopped), ``gate:<name>`` (wait until ``release(root, name)``, then complete), ``stale``
(a result of another request) or ``deadline`` (batch 3: a completed result whose ``diagnostics.search_stop`` says the
time limit cut it). Like the real worker it splits a top-level ``time_limit_seconds`` (the run's time limit, batch 3)
off the payload before it reads the request. Each process appends its spawn and each payload it answers (as received),
with its pid, to ``R/sweep-worker.log``; ``rss`` is the peak it reports (``rss_step`` more per request).

``sweep_root`` builds the root (the radius code tree with the workers' closures, the stand-in as the radius worker's
module, the forward inputs; its results carry the root's code identity as ``provenance.code_sha256``), ``set_plan``
changes the behaviours, ``release`` opens a gate, ``worker_log`` reads the log, ``capacity_table`` writes a synthetic
capacity table (every site ``(lower, upper)`` at 30 and 35 mm) that names the root's pointers, and ``sweep_serving``
starts the application with its lifespan, as ``compute_support.serving`` does, with options for the sweep service and
the radius search.
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Iterator, Optional

from eeglayoutlab.jobs import radius_capacity as capacity
from eeglayoutlab.jobs import radius as radius_module
from eeglayoutlab.jobs.runtime import runtime_config
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.server.app import Service, create_app

import worker_files

from .library_support import code_tree, forward_inputs, write
from .service_support import loopback_client, service_config

CONFIG = 'sweep-worker.json'
LOG = 'sweep-worker.log'
SETTLE = 30.0
SWEEPS = '/api/radius-sweeps'

SWEEP_WORKER = r'''import json
import os
import sys
import time

ROOT = os.getcwd()


def config():
    with open(os.path.join(ROOT, 'sweep-worker.json'), encoding='utf-8') as handle:
        return json.load(handle)


def log(entry):
    with open(os.path.join(ROOT, 'sweep-worker.log'), 'a', encoding='utf-8') as handle:
        handle.write(json.dumps({'pid': os.getpid(), **entry}) + '\n')


def emit(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False) + '\n')
    sys.stdout.flush()


def behaviour(cfg, request):
    return cfg.get('plan', {}).get('%s/%s' % (request.get('electrode_count', 64), request['radius_mm']))


def result_for(cfg, request, kind):
    count = request.get('electrode_count', 64)
    regions = request['region_count']
    if kind == 'stale':
        request = dict(request, radius_mm=80 if request['radius_mm'] != 80 else 75)
    if kind == 'no_layout':
        return {'status': 'no_layout', 'request': request, 'layout': None, 'metrics': None, 'geometry': None,
                'provenance': cfg['provenance'], 'message': 'no layout within the budget',
                'elapsed_seconds': 0.5, 'total_elapsed_seconds': 0.6}
    step = max(13.0, request.get('min_spacing_mm', 4) + 1.0)
    xyz = [[(i % 8) * step, (i // 8) * step, 0.0] for i in range(count)]
    indices = [r for r in range(regions) for _ in range(count // regions + int(r < count % regions))]
    return {'status': 'completed', 'request': request,
            'layout': {'id': 'layout-%d-%d' % (count, request['radius_mm']), 'xyzMm': xyz,
                       'referenceXyzMm': [[(i % 8) * 6.0 + 0.5, (i // 8) * 6.0, 0.0] for i in range(64)],
                       'regionIndices': indices},
            'geometry': {'union_connected_component_count': regions,
                         'common_graph_radius_mm': request['radius_mm'] - 2.5, 'union_area_cm2': 30.25,
                         'minimum_chord_distance_mm': step},
            'metrics': {'field_relative': 0.8, 'sensitivity_tail': 0.3, 'localization_relative': 0.5,
                        'conditional_global': 0.3, 'median_mm': 9.5, 'p90_mm': 21.0},
            'provenance': cfg['provenance'], 'elapsed_seconds': 1.25, 'total_elapsed_seconds': 1.5}


def answer(cfg, payload):
    request = dict(payload)
    limit = request.pop('time_limit_seconds', None)
    kind = behaviour(cfg, request)
    emit({'type': 'progress', 'stage': 'geometry', 'message': 'building', 'progress': 0.25})
    if kind == 'hold':
        time.sleep(cfg.get('hold', 120))
    if kind is not None and kind.startswith('gate:'):
        release = os.path.join(ROOT, 'sweep-worker.%s.release' % kind[len('gate:'):])
        while not os.path.exists(release):
            time.sleep(0.02)
    if kind == 'crash':
        sys.stderr.write('Traceback: boom\n')
        sys.stderr.flush()
        sys.exit(1)
    emit({'type': 'progress', 'stage': 'completed', 'message': 'done', 'progress': 1})
    result = result_for(cfg, request, kind)
    if kind == 'deadline':
        result['diagnostics'] = {'search_stop': {'work_units': 100, 'work_budget_units': 12000000,
                                                 'budget_reached': False, 'deadline_reached': True,
                                                 'time_limit_seconds': 135 if limit is None else limit}}
    emit({'type': 'result', 'result': result})


if sys.argv[1:] == ['--serve']:
    cfg = config()
    log({'event': 'spawn'})
    emit({'type': 'progress', 'stage': 'loading', 'message': 'loading', 'progress': 0.05})
    sys.stderr.write('loaded\n')
    sys.stderr.flush()
    emit({'type': 'ready', 'served': 0, 'load_seconds': 0.1, 'rss_peak_bytes': cfg.get('rss', 1000000)})
    served = 0
    while True:
        line = sys.stdin.readline()
        if not line:
            log({'event': 'eof'})
            sys.exit(0)
        cfg = config()
        request = json.loads(line)
        served += 1
        log({'event': 'request', 'served': served, 'request': request})
        answer(cfg, request)
        emit({'type': 'ready', 'served': served,
              'rss_peak_bytes': cfg.get('rss', 1000000) + cfg.get('rss_step', 0) * served})
else:
    cfg = config()
    request = json.loads(sys.stdin.read())
    log({'event': 'oneshot', 'request': request})
    answer(cfg, request)
'''


def sweep_root(root: Path, plan: Optional[dict] = None, **config: Any) -> dict:
    """The root: the radius code, the stand-in worker and the forward inputs; returns the results' provenance."""
    code_tree(root)
    # The stand-in is the radius worker's module of the root (a script under the frozen Node rules): read now.
    worker_files.plant(root, radius_module.WORKER_SCRIPT, SWEEP_WORKER)
    # The code identity in force when the root is built, with the stand-in's bytes: under the service's own rules
    # ``{module name: sha256}`` over the radius worker's closure, which is what a worker reports; Node's file paths
    # under the frozen Node rules (jobs.radius).
    provenance = {**forward_inputs(root), 'code_sha256': radius_module.code_identity(str(root))}
    write(root, CONFIG, {'provenance': provenance, 'plan': plan or {}, **config})
    return provenance


def set_plan(root: Path, plan: Optional[dict] = None, **config: Any) -> None:
    current = json.loads((root / CONFIG).read_text(encoding='utf-8'))
    if plan is not None:
        current['plan'] = plan
    current.update(config)
    write(root, CONFIG, current)


def release(root: Path, gate: str) -> None:
    """Lets every request whose behaviour is ``gate:<gate>`` complete, those waiting now and any later one."""
    (root / f'sweep-worker.{gate}.release').write_text('', encoding='utf-8')


def worker_log(root: Path) -> list[dict]:
    path = root / LOG
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capacity_table(root: Path, values: dict, radii: tuple = (30, 35)) -> dict:
    table = {'schema': capacity.SCHEMA,
             'bank': {'pointer_sha256': _sha_file(root / capacity.BANK_POINTER), 'candidates_sha256': 'c' * 64,
                      'admission_pointer_sha256': _sha_file(root / capacity.ADMISSION_POINTER),
                      'admissibility_sha256': 'd' * 64},
             'radii_mm': list(radii), 'spacings_mm': [6, 8, 10, 12],
             'sites': {site: {str(s): {'lower': [low] * len(radii), 'upper': [up] * len(radii)}
                              for s in (6, 8, 10, 12)} for site, (low, up) in values.items()}}
    write(root, capacity.TABLE, table)
    return table


@contextlib.contextmanager
def sweep_serving(root: Path, workspace: Path, *, sweep_options: Optional[dict] = None,
                  radius_options: Optional[dict] = None, queue_options: Optional[dict] = None,
                  cache_only: bool = False) -> Iterator[tuple[Service, Any]]:
    """The application on ``root`` and ``workspace`` with its lifespan running, and a client holding the session
    cookie and the CSRF token."""
    config = dataclasses.replace(service_config(root, None, workspace),
                                 runtime=runtime_config(str(root), sys.executable, env={}), cache_only=cache_only)
    app = create_app(config)
    app.compute.sweep_options.update({'poll_seconds': 0.02, **(sweep_options or {})})
    app.compute.radius_options.update(radius_options or {})
    app.compute.queue_options.update(queue_options or {})
    client = loopback_client(app, csrf=True)
    with client:
        yield app, client


def body(response: Any) -> Any:
    return jsjson.parse(response.text)


def post(client: Any, path: str, value: Any = None) -> Any:
    data = value if isinstance(value, (bytes, str)) else jsjson.stringify({} if value is None else value)
    return client.post(path, content=data, headers={'content-type': 'application/json'})


def sweep_body(**extra: Any) -> dict:
    """AL+AR at 35 mm (``extra`` adds or replaces members)."""
    return {'electrode_counts': [8, 16], 'radii_mm': [30, 35], 'regions': [{'mode': 'preset', 'mask_codes': ['AL', 'AR']}],
            **extra}


def wait_sweep(client: Any, id: str, statuses: tuple = ('completed', 'cancelled', 'paused'),
               limit: float = SETTLE) -> dict:
    deadline = time.monotonic() + limit
    while True:
        response = client.get(f'{SWEEPS}/{id}')
        assert response.status_code == 200, response.text
        sweep = body(response)['sweep']
        if sweep['status'] in statuses:
            return sweep
        if time.monotonic() > deadline:
            raise AssertionError(f'the sweep did not reach {statuses}: {sweep["status"]} {sweep["counts"]}')
        time.sleep(0.02)


def wait_until(check: Any, limit: float = SETTLE) -> None:
    deadline = time.monotonic() + limit
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError('the service did not settle')
        time.sleep(0.02)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
