"""First-time onboarding and health commands: ``eeglayoutlab quickstart`` and ``eeglayoutlab doctor``.

- ``quickstart`` turns first-time and repeat Conda launches into a single command:
  checks root writability, installs the default model data (``base`` + ``scalp-node-table``) when
  missing (reusing any packages already cached in the user data directory without re-downloading), optionally
  runs the reproducible smoke calculation (``--verify``), selects ``~/eeglayoutlab-workspace`` by default when
  not already inside a workspace, and opens the local web application.
- ``doctor`` inspects the scientific root, compute interpreter, numerical dependencies, installed model data,
  web interface bundle, read-only package/computation caches, and optional workspace health (``--workspace``,
  ``--json``), and with ``--smoke`` executes Examples 1, 2 & 4 in a temporary directory against
  ``examples/expected.json`` to confirm end-to-end calculation readiness. An installed package whose files are
  missing or of another size than its manifest says is "installed but damaged", with the command that removes and
  installs it again (``model_data_repair_hint``, with the ``--data-dir`` and ``--root`` doctor was given; a failure
  for ``base``, a warning for the others); the JSON report names them in ``model_data.damaged_packages``. The
  folders an interrupted install or removal left in the package cache are a warning with their size, saying whether
  the next install or removal deletes them or they are to be deleted by hand (where the store's lock does not work),
  and those of an install or removal that may still be running are named apart (``Store.leftovers``).

The bundle list and the package index are resources of the package, read for the root as ``adapters.resources``
reads them; the interface, the documentation site and the records of 0.x are where ``jobs.runtime`` says
(``interface_dir``, ``docs_dir``, ``legacy_root``): the installed form has places of its own (phase 4, slice 13,
step 4).

No stdlib ``json`` import: ``test_guards.py`` enforces ``eeglayoutlab.schemas.jsjson`` across ``cli/``.
"""
from __future__ import annotations

import argparse
import contextlib
from dataclasses import dataclass
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, Optional

from ..adapters import resources
from ..data import catalog
from ..data import cli as data_cli
from ..data import index as data_index
from ..jobs import nodepath
from ..jobs.runtime import (
    docs_dir as default_docs_dir, installed_form, interface_dir, legacy_root, repository_root, runtime_config,
    unwritable_data_dir,
)
from ..schemas import jsjson
from ..server.static import export_root
from ..server.workspace import is_workspace

__all__ = [
    'DEFAULT_WORKSPACE_NAME',
    'DOCTOR_SCHEMA',
    'DataReadiness',
    'add_commands',
    'default_workspace_path',
    'inspect_data_readiness',
    'ensure_quickstart_data',
    'model_data_install_hint',
    'model_data_repair_hint',
    'run_smoke_examples',
    'run_doctor',
    'run_quickstart',
]

DEFAULT_WORKSPACE_NAME = 'eeglayoutlab-workspace'
# The defaults of --static and --docs (jobs.runtime.interface_dir and docs_dir), also serve's (cli.main).
STATIC_HELP = 'static interface (default: R/webapp/dist/client; installed: P/share/eeglayoutlab/web)'
DOCS_HELP = 'built documentation site served under /docs/ (default: R/site; installed: P/share/eeglayoutlab/docs)'
# /2 (phase 4, slice 11): the data directory has a member of its own, and whether it is writable left the root's.
DOCTOR_SCHEMA = 'eeglayoutlab-doctor/2'


@dataclass(frozen=True)
class DataReadiness:
    base_ready: bool
    base_present: int
    base_total: int
    table_ready: bool
    heads: tuple[str, ...]
    scenarios: tuple[str, ...]


def default_workspace_path(cwd: str, explicit: Optional[str] = None, home: Optional[str] = None) -> str:
    """Chooses a clean workspace without turning ``~`` or a repository into a workspace."""
    if explicit:
        return os.path.abspath(explicit)
    if is_workspace(cwd):
        return cwd
    base_home = home if home is not None else os.path.expanduser('~')
    return os.path.abspath(os.path.join(base_home, DEFAULT_WORKSPACE_NAME))


def inspect_data_readiness(root: str, data_dir: Optional[str] = None) -> DataReadiness:
    """Fast filesystem check of the model data of ``root``: each file where its data package is, under the root
    or in the package's installed directory (``jobs.data_packages.Locations``; phase 4, slice 9), as the bundle list
    (a resource of the package for ``root``; slice 13) names them."""
    from ..jobs import data_packages
    where = data_packages.locations(root, Path(data_dir).expanduser() if data_dir else None)
    manifest_path = Path(resources.path('data/manifest.json', root))
    base_present = 0
    base_total = 0
    base_ready = False
    if manifest_path.is_file():
        try:
            parsed = jsjson.parse(manifest_path.read_text(encoding='utf-8'))
            entries = parsed.get('files') if isinstance(parsed, dict) else None
            if isinstance(entries, list) and entries:
                base_total = len(entries)
                for entry in entries:
                    rel = entry.get('path') if isinstance(entry, dict) else None
                    size = entry.get('size_bytes') if isinstance(entry, dict) else None
                    if (
                        isinstance(rel, str)
                        and isinstance(size, (int, float))
                        and not isinstance(size, bool)
                    ):
                        candidate = Path(where.path(rel))
                        try:
                            st = candidate.lstat()
                        except OSError:
                            continue
                        if Path(candidate).is_file() and not candidate.is_symlink() and st.st_size == int(size):
                            base_present += 1
                base_ready = base_present == base_total and base_total > 0
        except Exception:  # noqa: BLE001
            base_ready = False
    else:
        bank = Path(where.path('results/v2/current_multiregion_bank.json'))
        if bank.is_file():
            base_ready = True
            base_present = base_total = 1

    table_ready = Path(where.path('results/v2/current_scalp_node_table.json')).is_file()

    heads_dir = Path(nodepath.join(root, 'results/v2/heads'))
    heads = tuple(sorted({
        *(entry.name for entry in (heads_dir.iterdir() if heads_dir.is_dir() else ())
          if entry.is_dir() and (entry / 'table.json').is_file()),
        *(head_id for head_id in where.heads()
          if os.path.isfile(where.path(f'results/v2/heads/{head_id}/table.json')))}))
    # A scenario's table is in the root when its package's marker is there (``data_packages.marker``: the pointer
    # ``<scenario>/current.json``), as an evaluation finds it (D6), else in the store.
    scen_dir = Path(nodepath.join(root, 'results/v2/scalp_node_table_scenarios'))
    scenarios = tuple(sorted({
        *(entry.name for entry in (scen_dir.iterdir() if scen_dir.is_dir() else ())
          if catalog.SCENARIO.fullmatch(entry.name) and where.in_root(catalog.scenario_name(entry.name))),
        *(name[len('scalp-node-table-'):] for name in where.worker_packages() if name.startswith('scalp-node-table-'))}))
    return DataReadiness(
        base_ready=base_ready,
        base_present=base_present,
        base_total=base_total,
        table_ready=table_ready,
        heads=heads,
        scenarios=scenarios,
    )


def model_data_install_hint(root: str, package: str) -> str:
    """Print a copyable command for the indexed package and its dependencies."""
    try:
        index = data_index.load_index(Path(resources.path('data/packages.json', root)))
        downloadable = all(entry.urls for entry in index.resolve([package]))
    except ValueError:
        return f'Restore a valid data/packages.json for this version before installing {package}.'

    if installed_form(root):
        prompt, executable = 'Run this command.', 'eeglayoutlab'
    else:
        prompt, executable = 'Run this command from the source checkout.', '.venv/bin/eeglayoutlab'
    command = f'{executable} data install {package}'
    if downloadable:
        return f'{prompt}\n{command}'
    return (
        f'{prompt}\n{command} --from "/path/to/model-mirror"\n'
        'Replace /path/to/model-mirror with the model mirror directory or URL supplied by the maintainers.'
    )


def model_data_repair_hint(root: str, package: str, data_dir: Optional[str] = None,
                           root_option: Optional[str] = None) -> str:
    """A copyable command that replaces an installed package whose files are damaged: remove it, then install it
    again (``data.cli.repair_command``) in the store ``data_dir`` and with the root ``root_option`` when they were
    given, with the mirror placeholder when the package is not downloadable (as a note when the index of ``root``
    cannot be read), or saying to install it again as it was installed when it is not in that index."""
    try:
        index = data_index.load_index(Path(resources.path('data/packages.json', root)))
    except (ValueError, OSError):
        index = None
    state = data_cli.index_state(index, package)
    if installed_form(root):
        prompt, executable = 'Run this command.', 'eeglayoutlab'
    else:
        prompt, executable = 'Run this command from the source checkout.', '.venv/bin/eeglayoutlab'
    command = data_cli.repair_command(package, state, executable=executable, data_dir=data_dir, root=root_option,
                                      placeholder='"/path/to/model-mirror"')
    if state not in ('unpublished', 'unknown'):
        return f'{prompt}\n{command}'
    return (
        f'{prompt}\n{command}\n'
        'Replace /path/to/model-mirror with the model mirror directory or URL supplied by the maintainers.'
    )


def _problems(problems: list[str]) -> str:
    shown = '; '.join(problems[:2])
    return f'{shown}; {len(problems) - 2} more' if len(problems) > 2 else shown


def add_commands(commands: Any, root_help: str, port_type: Any) -> None:
    """Registers ``quickstart`` and ``doctor`` on the top-level CLI parser."""
    quick = commands.add_parser(
        'quickstart',
        help='install/link missing model data if needed and open the local web application',
        description=(
            'One-command launch: checks scientific root writability, installs the default model data '
            '(base + scalp-node-table) when missing, creates ~/eeglayoutlab-workspace by default, and opens the '
            'application in your browser.'
        ),
    )
    quick.add_argument(
        'workspace', nargs='?', metavar='WORKSPACE',
        help=f'workspace directory (default: current directory if already a workspace, else ~/{DEFAULT_WORKSPACE_NAME})',
    )
    quick.add_argument('--root', metavar='R', help=root_help)
    quick.add_argument('--port', type=port_type, default=0, metavar='N', help='loopback port (default: a free port)')
    quick.add_argument('--static', metavar='DIR', help=STATIC_HELP)
    quick.add_argument('--docs', metavar='DIR', help=DOCS_HELP)
    quick.add_argument('--data-dir', metavar='D', help='user data package directory (default: platform user data dir)')
    quick.add_argument('--from', dest='mirror', metavar='URL|DIR',
                       help='mirror directory or URL holding package manifests and archives')
    quick.add_argument('--from-root', metavar='R', help='copy missing package files from an existing scientific root')
    quick.add_argument('--base-only', action='store_true',
                       help='install only the base package (0.41 GB) and skip scalp-node-table (1.40 GB)')
    quick.add_argument('--examples', action='store_true',
                       help='also install the 11 head packages required by cross-head Example 3')
    quick.add_argument('--verify', action='store_true',
                       help='run a fast reproducible calculation check before opening the browser')
    quick.add_argument('--no-browser', action='store_true', help='print the address instead of opening a browser')
    quick.add_argument('--cache-only', action='store_true',
                       help='serve stored results only; skip data installation and refuse new computations')
    quick.add_argument('--clear-interrupted', action='store_true',
                       help='clear an unconfirmed interrupted task state before starting')

    doctor = commands.add_parser(
        'doctor',
        help='check installation, Python worker packages, model data, caches/workspace and optional smoke calculation',
        description=(
            'Inspect local installation readiness, read-only package/computation caches and workspace status, '
            'and optionally run a reproducible smoke calculation.'
        ),
    )
    doctor.add_argument('--root', metavar='R', help=root_help)
    doctor.add_argument('--static', metavar='DIR', help=STATIC_HELP)
    doctor.add_argument('--docs', metavar='DIR', help=DOCS_HELP)
    doctor.add_argument('--data-dir', metavar='D', help='user data package directory')
    doctor.add_argument('--workspace', metavar='W',
                        help=f'workspace directory to inspect read-only (default: current directory or ~/{DEFAULT_WORKSPACE_NAME} if present)')
    doctor.add_argument('--python', metavar='PATH', help='explicit compute Python interpreter to inspect')
    doctor.add_argument('--smoke', action='store_true',
                        help='run Examples 1, 2 & 4 in a temporary directory and verify scores against expected.json')
    doctor.add_argument('--json', action='store_true', dest='json_output',
                        help='emit machine-readable JSON diagnostics (launch tokens are always redacted)')


def ensure_quickstart_data(
    root: str,
    *,
    data_dir: Optional[str] = None,
    mirror: Optional[str] = None,
    from_root: Optional[str] = None,
    base_only: bool = False,
    examples: bool = False,
) -> int:
    """Installs any missing target packages (they are read in the store); fast no-op when already present."""
    status = inspect_data_readiness(root, data_dir)
    needed_heads: list[str] = []
    if examples:
        for pkg_name in data_index.examples_packages(Path(root)):
            if pkg_name.startswith('head-'):
                needed_heads.append(pkg_name[len('head-'):])

    missing_base = not status.base_ready
    missing_table = (not base_only) and (not status.table_ready)
    missing_heads = [hid for hid in needed_heads if hid not in status.heads]

    if not missing_base and not missing_table and not missing_heads:
        parts = ['base']
        if status.table_ready:
            parts.append('scalp-node-table')
        if status.heads:
            parts.append(f'{len(status.heads)} head(s)')
        print(f'Model data ready ({", ".join(parts)}).', flush=True)
        return 0

    index_file = Path(resources.path('data/packages.json', root))
    if not index_file.is_file():
        print(
            f'eeglayoutlab: model data is missing under {root} and data/packages.json was not found; '
            'run eeglayoutlab data install with a manifest path.',
            file=sys.stderr,
            flush=True,
        )
        return 1

    pkg_index = data_index.load_index(index_file)
    store_obj = data_cli.Store(Path(data_dir).expanduser() if data_dir else data_cli.data_dir())

    def _source_available(pkg_name: str) -> bool:
        if mirror or from_root or store_obj.find(pkg_name) is not None:
            return True
        entry = pkg_index.by_name.get(pkg_name)
        return bool(entry and entry.urls)

    if (
        not installed_form(root)
        and not missing_base
        and missing_table
        and not missing_heads
        and not _source_available('scalp-node-table')
    ):
        print(
            'Model data ready (base). To evaluate custom coordinates with the table runtime, install the '
            f'scalp-node table.\n{model_data_install_hint(root, "scalp-node-table")}',
            flush=True,
        )
        return 0

    targets = ['base'] if base_only else []
    label = 'base (0.41 GB)' if base_only else 'base + scalp-node-table (1.80 GB)'
    if examples:
        label += ' + 11 example heads (13.34 GB)'
    print(f'Preparing model data ({label})...', flush=True)

    install_ns = argparse.Namespace(
        data_command='install',
        data_dir=data_dir,
        targets=targets,
        examples=examples,
        mirror=mirror,
        index=None,
        root=root,
        from_root=from_root,
        compose=False,
        no_compose=False,
        copy=False,
        any_code_version=False,
    )
    return data_cli.run(install_ns)


def run_smoke_examples(
    root: str,
    *,
    include_cross_head: bool = False,
    python: Optional[str] = None,
) -> int:
    """Runs the reproducible CLI examples into a temporary folder and verifies scores against ``expected.json``."""
    from . import examples as examples_cli

    with tempfile.TemporaryDirectory(prefix='eeglayoutlab-smoke-') as tmp_dir:
        out_dir = os.path.join(tmp_dir, 'outputs')
        ns = argparse.Namespace(
            root=root,
            out_dir=out_dir,
            python=python,
            skip_cross_head=not include_cross_head,
            update_expected=False,
        )
        return examples_cli.run_examples_cli(ns)


_PROBE_CODE = (
    'import importlib.util, sys\n'
    'mods = ("numpy", "scipy", "cortech", "numba", "nibabel", "simnibs")\n'
    'found = [m for m in mods if importlib.util.find_spec(m) is not None]\n'
    'print(sys.version.split()[0] + "|" + ",".join(found))\n'
)


def _probe_compute_python(executable: str) -> tuple[bool, str, set[str]]:
    """Checks the compute Python interpreter and which scientific packages it can import."""
    env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
    env['PYTHONNOUSERSITE'] = '1'
    try:
        res = subprocess.run(
            [executable, '-c', _PROBE_CODE],
            capture_output=True,
            text=True,
            timeout=20,
            env=env,
        )
    except OSError as err:
        return False, str(err), set()
    except subprocess.TimeoutExpired:
        return False, 'timed out probing interpreter', set()
    if res.returncode != 0:
        detail = (res.stderr or res.stdout).strip().splitlines()
        return False, (detail[-1] if detail else f'exit code {res.returncode}'), set()
    line = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else ''
    ver, _, raw_mods = line.partition('|')
    mods = {item for item in raw_mods.split(',') if item}
    return True, ver, mods


def _doctor_plugins(root: str, cfg: Any, probe: bool, emit: Any) -> dict[str, Any]:
    """The plugins of each interpreter that computes, read without writing the catalog (plan 0006, slice 5), and the
    plugins the interpreters disagree on. Information only: a plugin is never needed to compute."""
    from collections import Counter

    from ..jobs import extensions

    if not probe:
        emit('[INFO] Plugins: not probed (the compute Python cannot be started)')
        return {'probed': False, 'environments': [], 'disagree': []}
    listed = extensions.catalog(root, extensions.interpreters(cfg), write=False)
    environments = []
    for environment in listed:
        roles = ', '.join(environment['roles'])
        counts = Counter(item['status'] for item in environment['entries'])
        environments.append({
            'executable': environment['executable'], 'roles': list(environment['roles']),
            'prefix': environment.get('prefix'), 'error': environment.get('error'),
            'ready': sorted(f"{item['group']}:{item['name']}" for item in environment['entries']
                            if item['status'] == 'ready'),
            'disabled': counts['disabled'], 'refused': counts['refused'],
        })
        if environment.get('error'):
            emit(f"[WARN] Plugins ({roles}): {environment['executable']} cannot be probed ({environment['error']})")
        else:
            emit(f"[INFO] Plugins ({roles}): {counts['ready']} ready, {counts['disabled']} disabled, "
                 f"{counts['refused']} refused ({environment['executable']})")
    disagree = extensions.disagreements(listed)
    if disagree:
        emit(f"[WARN] Plugins differ between the interpreters: {', '.join(disagree)}")
        emit('       Install and enable each plugin in every interpreter it runs in (eeglayoutlab plugins).')
    # Warnings that are no failure: an enablement that cannot be read, plugins enabled under another executable of
    # the same environment, and path files that run code at every start of an interpreter (outside the plugin
    # system: enabling governs what is loaded through entry points, not what Python runs at start).
    if extensions.enablement_state() == 'unreadable':
        emit(f'[WARN] Plugins: enablement_unreadable: {extensions.enabled_path()} cannot be read, so no plugin is '
             'enabled; fix it or move it away')
    for environment, shown in zip(listed, environments):
        roles = ', '.join(environment['roles'])
        shown['startup'] = list(environment.get('startup', ()))
        shown['elsewhere'] = list(environment.get('elsewhere', ()))
        for other in shown['elsewhere']:
            emit(f"[WARN] Plugins ({roles}): enabled for {other}, another executable of this environment, and not "
                 f"for {environment['executable']}; enable them for it to use them here")
        if shown['startup']:
            emit(f"[WARN] Plugins ({roles}): startup files run code in every interpreter of this environment, "
                 f"outside the plugin system: {', '.join(shown['startup'])}")
    return {'probed': True, 'environments': environments, 'disagree': disagree}


def run_doctor(args: argparse.Namespace) -> int:
    """Prints a clear readiness summary of root, compute runtime, model data, caches/workspace and optional smoke check."""
    json_mode = bool(getattr(args, 'json_output', False))
    failures = 0

    def emit(message: str) -> None:
        if not json_mode:
            print(message, flush=True)

    try:
        root = repository_root(nodepath.resolve(args.root) if getattr(args, 'root', None) else None)
    except ValueError as err:
        if json_mode:
            print(jsjson.stringify({
                'schema': DOCTOR_SCHEMA,
                'ok': False,
                'exit_code': 2,
                'failures': 1,
                'error': str(err),
            }, indent=2), flush=True)
        else:
            print(f'[FAIL] Scientific root: {err}', file=sys.stderr, flush=True)
        return 2

    is_installed = installed_form(root)
    form_label = 'installed Conda environment' if is_installed else 'source checkout'
    emit(f'[ OK ] Scientific root: {root} ({form_label})')
    # The records and the caches are in the data directory (phase 4, slice 11); the root is only read. --data-dir
    # names it for every reading below, the record count's too, as the variable names it for the service.
    from ..data.store import data_dir as default_data_dir
    data_arg = getattr(args, 'data_dir', None)
    if data_arg:
        os.environ['EEGLAYOUTLAB_DATA_DIR'] = os.path.abspath(os.path.expanduser(data_arg))
    data_path = nodepath.resolve(str(default_data_dir()))
    problem = unwritable_data_dir(data_path)
    if problem is not None:
        emit(f'[FAIL] Data directory: {data_path} — not writable')
        emit(f'       {problem}')
        failures += 1
    else:
        emit(f'[ OK ] Data directory: {data_path} (writable)')

    missing_service = [name for name in ('fastapi', 'uvicorn', 'pydantic') if importlib.util.find_spec(name) is None]
    if missing_service:
        emit(f'[FAIL] Local service packages: missing {", ".join(missing_service)}')
        failures += 1
    else:
        emit('[ OK ] Local service packages: fastapi, uvicorn, pydantic ready')

    cfg = runtime_config(root, python=getattr(args, 'python', None))
    ok_py, py_info, mods = _probe_compute_python(cfg.python)
    compute_ready = False
    compute_missing: list[str] = []
    has_simnibs = False
    has_table_stack = False
    if not ok_py:
        emit(f'[FAIL] Compute Python: {cfg.python} ({py_info})')
        if not is_installed:
            emit('       Run: python3 scripts/setup_local.py  (or python3 scripts/bootstrap_runtime.py --execute)')
        failures += 1
    else:
        missing_core = [m for m in ('numpy', 'scipy') if m not in mods]
        has_simnibs = 'simnibs' in mods
        has_table_stack = all(m in mods for m in ('cortech', 'numba', 'nibabel'))
        if missing_core or (not has_simnibs and not has_table_stack):
            compute_missing = missing_core or [m for m in ('cortech', 'numba', 'nibabel') if m not in mods]
            emit(f'[FAIL] Compute Python: {cfg.python} (Python {py_info}; missing {", ".join(compute_missing)})')
            failures += 1
        else:
            compute_ready = True
            fem_note = (
                'SimNIBS available (direct FEM & signal simulation v2 enabled)'
                if has_simnibs
                else 'table-mode runtime (SimNIBS not installed; signal simulation v2 disabled)'
            )
            emit(f'[ OK ] Compute Python: {cfg.python} (Python {py_info}; {fem_note})')

    plugins = _doctor_plugins(root, cfg, ok_py, emit)

    data = inspect_data_readiness(root, getattr(args, 'data_dir', None))
    # Installed packages whose files are missing or of another size than their manifests say: "installed but
    # damaged", with the command that installs them again, never "missing" with an install that would do nothing.
    from ..jobs.missing_data import damaged_packages
    damaged = damaged_packages(root, getattr(args, 'data_dir', None))

    def repair(package: str) -> str:
        return model_data_repair_hint(root, package, getattr(args, 'data_dir', None), getattr(args, 'root', None))

    if 'base' in damaged:
        emit(f"[WARN] Base model data: installed but damaged ({_problems(damaged['base'])})")
        emit(repair('base'))
        failures += 1
    elif data.base_ready:
        count_note = f' ({data.base_present}/{data.base_total} files)' if data.base_total else ''
        emit(f'[ OK ] Base model data: ready{count_note}')
    else:
        count_note = f' ({data.base_present}/{data.base_total} files present)' if data.base_total else ''
        emit(f'[WARN] Base model data: missing{count_note}')
        emit(model_data_install_hint(root, 'base'))
        failures += 1

    if 'scalp-node-table' in damaged:
        emit(f"[WARN] Scalp-node table: installed but damaged ({_problems(damaged['scalp-node-table'])})")
        emit(repair('scalp-node-table'))
    elif data.table_ready:
        emit('[ OK ] Scalp-node table: ready (coordinate evaluation without SimNIBS enabled)')
    else:
        table_use = ('optional with direct SimNIBS FEM; speeds up coordinate evaluation'
                     if ok_py and 'simnibs' in mods else 'needed to evaluate custom coordinates')
        emit(f'[INFO] Scalp-node table: not installed ({table_use}).')
        emit(model_data_install_hint(root, 'scalp-node-table'))

    if data.heads or data.scenarios:
        emit(f'[INFO] Optional data: {len(data.heads)} head package(s), {len(data.scenarios)} conductivity scenario(s)')
    for name, problems in damaged.items():
        if name not in ('base', 'scalp-node-table'):
            emit(f'[WARN] Data package {name}: installed but damaged ({_problems(problems)})')
            emit(repair(name))

    static_arg = getattr(args, 'static', None)
    static_dir = os.path.abspath(static_arg) if static_arg else interface_dir(root)
    web_ready = export_root(static_dir) is not None
    if web_ready:
        emit(f'[ OK ] Web interface: ready ({static_dir})')
    else:
        emit(f'[WARN] Web interface: not built ({static_dir})')
        if not is_installed:
            emit('       Run: (cd webapp && npm ci && npm run build)  or  python3 scripts/setup_local.py')
        failures += 1

    docs_arg = getattr(args, 'docs', None)
    docs_dir = os.path.abspath(docs_arg) if docs_arg else default_docs_dir(root)
    docs_ready = Path(docs_dir, 'index.html').is_file()
    if docs_ready:
        emit(f'[ OK ] Local /docs/ site: built ({docs_dir})')
    else:
        emit('[INFO] Local /docs/ site: not built locally (method links open online documentation)')

    # Read-only package store, computation cache, and workspace diagnostics.
    from . import doctor_storage

    pkg_store = doctor_storage.inspect_package_store(getattr(args, 'data_dir', None))
    if pkg_store['error'] is not None:
        emit(f"[FAIL] Package cache: {pkg_store['path']} — cannot read ({pkg_store['error']})")
        failures += 1
    else:
        emit(
            f"[INFO] Package cache: {pkg_store['package_count']} package(s), "
            f"{doctor_storage.format_bytes(pkg_store['total_bytes'])} ({pkg_store['path']})"
        )
        package_store = data_cli.Store(Path(pkg_store['path']))
        leftovers = package_store.leftovers()
        deletable = [item for item in leftovers if item.deletable]
        in_use = [item for item in leftovers if not item.deletable]
        if deletable:
            left = (f"[WARN] Package cache: {len(deletable)} folder(s) left by an interrupted install or removal, "
                    f"{doctor_storage.format_bytes(sum(item.size for item in deletable))}")
            if package_store.lock_works():
                emit(f"{left} ({', '.join(item.path.name for item in deletable)}); the next eeglayoutlab data "
                     'install or remove deletes them')
            else:
                paths = ', '.join(str(item.path) for item in deletable)
                emit(f'{left}; the lock of this data directory does not work here, so delete them by hand once no '
                     f'eeglayoutlab data install or remove is running: {paths}')
        if in_use:
            emit(f"[INFO] Package cache: {len(in_use)} folder(s) of an install or removal that may still be running, "
                 f"{doctor_storage.format_bytes(sum(item.size for item in in_use))} "
                 f"({', '.join(item.path.name for item in in_use)}); they are left alone")

    rec_cache = doctor_storage.inspect_record_cache(root)
    emit(
        f"[INFO] Record cache: {rec_cache['total_records']} cached computation(s), "
        f"{doctor_storage.format_bytes(rec_cache['total_bytes'])}"
    )
    # Phase 4, slice 12: the records 0.x kept below the scientific root, which the library lists and only reads; in
    # the installed form below P/share/eeglayoutlab/root (slice 13, ``legacy_root``).
    legacy_records = doctor_storage.inspect_record_cache(root, legacy=True)
    if legacy_records['total_records']:
        emit(
            f"[INFO] Records of 0.3 and earlier: {legacy_records['total_records']} record(s), "
            f"{doctor_storage.format_bytes(legacy_records['total_bytes'])} under {legacy_root(root)}/results/v2 "
            '(read only)'
        )

    ws_explicit = getattr(args, 'workspace', None)
    ws_path, ws_source = doctor_storage.resolve_doctor_workspace(
        os.getcwd(),
        explicit=ws_explicit,
        default_name=DEFAULT_WORKSPACE_NAME,
    )
    ws_info: Optional[dict[str, Any]] = None
    if ws_path is None:
        emit(f'[INFO] Workspace: none found in current directory or ~/{DEFAULT_WORKSPACE_NAME}')
    else:
        ws_info = doctor_storage.inspect_workspace_readonly(ws_path, source=ws_source)
        if not ws_info['valid']:
            emit(f"[FAIL] Workspace: {ws_info['path']} — {ws_info['error']}")
            failures += 1
        else:
            rt = ws_info['runtime']
            rt_note = f"server running (PID {rt['pid']}, port {rt['port']})" if rt['running'] else 'server stopped'
            free_note = (
                f", {doctor_storage.format_bytes(ws_info['disk_free_bytes'])} free"
                if ws_info['disk_free_bytes'] is not None
                else ''
            )
            emit(f"[ OK ] Workspace: {ws_info['path']} ({rt_note}{free_note})")
            assets = ws_info['assets']
            heads_info = assets['personal_heads']
            heads_note = (
                f"{heads_info['count']} head(s) ({heads_info['ready_count']} ready)"
                if heads_info['count']
                else '0 head(s)'
            )
            emit(
                f"[INFO] Workspace assets: {assets['projects']['count']} project(s), "
                f"{assets['studies']['count']} study/studies, {assets['sweeps']['count']} sweep(s), "
                f"{heads_note}, {assets['electrode_annotations']['count']} annotation(s), "
                f"{assets['record_labels']['count']} label(s) "
                f"({doctor_storage.format_bytes(assets['total_bytes'])})"
            )
            q_info = ws_info['queue']
            if q_info['needs_attention']:
                parts_q = []
                if q_info['blocked_pids']:
                    parts_q.append(f"{len(q_info['blocked_pids'])} live worker group(s) ({', '.join(str(p) for p in q_info['blocked_pids'])})")
                if q_info['unconfirmed_starting_count']:
                    parts_q.append(f"{q_info['unconfirmed_starting_count']} unconfirmed starting")
                if q_info['interrupted_count']:
                    parts_q.append(f"{q_info['interrupted_count']} interrupted active task(s)")
                emit(f"[WARN] Workspace queue: {q_info['task_count']} receipt(s); {', '.join(parts_q)}")
                if q_info['clear_hint']:
                    emit(f"       Recovery hint: {q_info['clear_hint']}")
            elif q_info['present']:
                sc = q_info['status_counts']
                emit(
                    f"[INFO] Workspace queue: {q_info['task_count']} receipt(s) "
                    f"({sc['completed']} completed, {sc['queued'] + sc['running']} active, "
                    f"{sc['failed'] + sc['timeout']} failed)"
                )

    smoke_requested = bool(getattr(args, 'smoke', False))
    smoke_status = 'not_requested'
    if smoke_requested:
        if failures:
            smoke_status = 'skipped'
            emit('[SKIP] Smoke calculation skipped until the items above are resolved.')
        else:
            emit('Running reproducible smoke calculation (Examples 1, 2 & 4)...')
            if json_mode:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    rc = run_smoke_examples(root, include_cross_head=False, python=getattr(args, 'python', None))
            else:
                rc = run_smoke_examples(root, include_cross_head=False, python=getattr(args, 'python', None))
            if rc == 130:  # Ctrl+C: the step said ``interrupted`` (into the buffer for --json); doctor ends with it
                if json_mode:
                    print('interrupted', file=sys.stderr, flush=True)
                return 130
            if rc != 0:
                smoke_status = 'failed'
                failures += 1
                emit('[FAIL] Smoke calculation did not match examples/expected.json.')
            else:
                smoke_status = 'passed'
                emit('[ OK ] Smoke calculation: Examples 1, 2 & 4 matched examples/expected.json within 1e-6.')

    exit_code = 0 if failures == 0 else 1
    if json_mode:
        report = {
            'schema': DOCTOR_SCHEMA,
            'ok': exit_code == 0,
            'exit_code': exit_code,
            'failures': failures,
            'scientific_root': {
                'path': root,
                'form': 'installed' if is_installed else 'source',
            },
            'data_directory': {
                'path': data_path,
                'writable': problem is None,
                'error': problem,
            },
            'service_packages': {
                'ready': len(missing_service) == 0,
                'missing': missing_service,
            },
            'compute_python': {
                'executable': cfg.python,
                'probed': ok_py,
                'version': py_info if ok_py else None,
                'error': None if ok_py else py_info,
                'ready': compute_ready,
                'modules': sorted(mods),
                'missing': compute_missing,
                'direct_fem': has_simnibs,
                'table_runtime': has_table_stack,
            },
            'model_data': {
                'base_ready': data.base_ready,
                'base_present': data.base_present,
                'base_total': data.base_total,
                'table_ready': data.table_ready,
                'heads': list(data.heads),
                'scenarios': list(data.scenarios),
                'damaged_packages': sorted(damaged),
            },
            'web_interface': {
                'path': static_dir,
                'ready': web_ready,
            },
            'docs_site': {
                'path': docs_dir,
                'ready': docs_ready,
            },
            'package_store': pkg_store,
            'record_cache': rec_cache,
            'legacy_records': legacy_records,
            'workspace': ws_info,
            'smoke': {
                'requested': smoke_requested,
                'status': smoke_status,
            },
            'plugins': plugins,
        }
        print(jsjson.stringify(report, indent=2), flush=True)
        return exit_code

    if failures == 0:
        executable = 'eeglayoutlab' if is_installed else '.venv/bin/eeglayoutlab'
        base_only = '' if data.table_ready else ' --base-only'
        print(f'All required checks passed. Launch with this command.\n{executable} quickstart{base_only}', flush=True)
        return 0
    return 1


def run_quickstart(args: argparse.Namespace) -> int:
    """Ensures default model data is ready, picks ~/eeglayoutlab-workspace by default, and starts ``serve``."""
    from . import main as cli_main

    missing = [name for name in ('fastapi', 'uvicorn') if importlib.util.find_spec(name) is None]
    if missing:
        print(f'eeglayoutlab: the service needs {", ".join(missing)}; {cli_main._service_hint()}',
              file=sys.stderr, flush=True)
        return 2
    try:
        root = repository_root(nodepath.resolve(args.root) if args.root else None)
    except ValueError as err:
        print(f'eeglayoutlab: {err}', file=sys.stderr, flush=True)
        return 2
    # The store this run installs into is the one the service and its workers read (phase 4, slice 9), and the
    # directory of its records and caches (slice 11).
    if args.data_dir:
        os.environ['EEGLAYOUTLAB_DATA_DIR'] = os.path.abspath(os.path.expanduser(args.data_dir))
    problem = unwritable_data_dir(names=('packages', 'results', 'cache'))
    if problem is not None:
        print(f'eeglayoutlab: {problem}', file=sys.stderr, flush=True)
        return 2
    if not args.cache_only:
        rc = ensure_quickstart_data(
            root,
            data_dir=args.data_dir,
            mirror=args.mirror,
            from_root=args.from_root,
            base_only=args.base_only,
            examples=args.examples,
        )
        if rc != 0:
            return rc

    if args.verify:
        which = 'Examples 1–4' if args.examples else 'Examples 1, 2 & 4'  # --examples adds example 3's heads
        print(f'Verifying installation with a real calculation ({which})...', flush=True)
        rc = run_smoke_examples(root, include_cross_head=args.examples)
        if rc != 0:
            return rc

    chosen_workspace = default_workspace_path(os.getcwd(), args.workspace)
    serve_ns = argparse.Namespace(
        workspace=chosen_workspace,
        root=root,
        port=args.port,
        static=args.static,
        docs=args.docs,
        no_browser=args.no_browser,
        cache_only=args.cache_only,
        clear_interrupted=args.clear_interrupted,
    )
    return cli_main.serve(serve_ns)
