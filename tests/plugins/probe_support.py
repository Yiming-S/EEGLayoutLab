"""Scratch environments and plugins for the probe of plugins, its enablement, its catalog, the route and the command
(plan 0006, slice 5).

``Scratch`` makes environments as ``install_support.Installs`` does (``python -m venv --without-pip`` that sees the
test interpreter's site-packages and the directory it imports ``eeglayoutlab`` from), in a fraction of a second each;
the environment with pip (``tools``) is made only when a test installs with pip. ``distribution`` writes an installed
distribution straight into an environment (its ``.dist-info``, ``RECORD`` and entry points), as an installer leaves
it; ``project`` writes a source project for pip to build a wheel of or install editable.

Every scratch plugin has a full declaration of its group (``NOISE``, ``METRIC``, ``FORMAT``). Its module, when it is
imported, appends ``<pid> <EEGLAYOUTLAB_EXTENSIONS>`` to the file named by its marker in the directory
``SCRATCH_PLUGIN_MARKERS`` names, if the variable is set: the probe passes the service's environment on, so a test
sets the variable and reads which processes imported which plugin (``imports``).

Nothing is installed outside the test's temporary directories.
"""
from __future__ import annotations

import os
from pathlib import Path
import textwrap
import time
from typing import Iterable, Optional

from eeglayoutlab.jobs import extensions

from .install_support import Installs, _pyproject, _site_packages

ROOT = Path(__file__).resolve().parents[2]
MARKERS = 'SCRATCH_PLUGIN_MARKERS'
API = "'>=1.0.0,<2.0.0'"

NOISE = '''
    api = {api}
    label = {{'en': 'Scratch noise'}}
    description = {{'en': 'A scratch noise model.'}}
    option_schema = {{'type': 'object', 'additionalProperties': False, 'properties': {{
        'rho': {{'type': 'number', 'minimum': 0, 'maximum': 0.9, 'x-decimals': 2, 'default': 0.5,
                 'x-label': {{'en': 'Correlated fraction'}}}}}}}}
    capabilities = {{}}
    calibration = 'marginal'

    def __init__(self, options):
        self.options = options

    def covariance(self, scene):
        raise NotImplementedError

    def describe(self):
        return {{}}
'''
METRIC = '''
    api = {api}
    label = {{'en': 'Scratch metric'}}
    description = {{'en': 'A scratch metric.'}}
    option_schema = {{'type': 'object', 'additionalProperties': False, 'properties': {{}}}}
    capabilities = {{}}
    outputs = {{'value_mm': {{'label': {{'en': 'Value'}}, 'unit': 'mm', 'direction': 'max'}}}}

    def __init__(self, options):
        self.options = options

    def compute(self, layout):
        raise NotImplementedError

    def describe(self):
        return {{}}
'''
FORMAT = '''
    api = {api}
    label = {{'en': 'Scratch format'}}
    description = {{'en': 'A scratch format.'}}
    option_schema = {{'type': 'object', 'additionalProperties': False, 'properties': {{}}}}
    capabilities = {{}}
    suffixes = ('.scratch',)

    def __init__(self, options):
        self.options = options

    def read(self, files):
        raise NotImplementedError
'''
BODIES = {'noise_models': NOISE, 'metrics': METRIC, 'coordinate_formats': FORMAT}


def plugin(marker: str, group: str, *, before: str = '', after: str = '', body: Optional[str] = None,
           cls: str = 'Plugin') -> str:
    """The source of a module with a plugin class ``cls`` of ``group`` that marks its import as ``marker``;
    ``before`` and ``after`` run at import, before and after the marker is written."""
    head = textwrap.dedent(f'''
        """A scratch plugin of the probe's tests."""
        import os

        {{before}}
        _MARKERS = os.environ.get({MARKERS!r})
        if _MARKERS:
            with open(os.path.join(_MARKERS, {marker!r}), 'a', encoding='utf-8') as _stream:
                _stream.write(f"{{{{os.getpid()}}}} {{{{os.environ.get('EEGLAYOUTLAB_EXTENSIONS')}}}}\\n")
        {{after}}

        class {cls}:''').lstrip('\n')
    text = head.format(before=textwrap.dedent(before).strip(), after=textwrap.dedent(after).strip())
    return text + textwrap.dedent(BODIES[group] if body is None else body).format(api=API).replace('\n', '\n    ') \
        .rstrip() + '\n'


def distribution(site: Path, name: str, version: Optional[str] = '1.0', *, files: dict[str, str],
                 points: Optional[dict[str, dict[str, str]]] = None, requires: Iterable[str] = (),
                 direct: Optional[str] = None) -> Path:
    """Writes the distribution ``name`` installed in ``site``: ``files`` (relative to ``site``), its metadata
    (``version`` ``None`` leaves the header out), ``RECORD``, ``entry_points.txt`` (``{group: {name: target}}``)
    and ``direct_url.json`` (``direct`` is its text). The ``.dist-info`` directory is returned."""
    stem = f'{name.replace("-", "_")}-{version or "0"}'
    info = site / f'{stem}.dist-info'
    info.mkdir(parents=True)
    for relative, text in files.items():
        (site / relative).parent.mkdir(parents=True, exist_ok=True)
        (site / relative).write_text(text, encoding='utf-8')
    metadata = ['Metadata-Version: 2.1', f'Name: {name}', *([f'Version: {version}'] if version else []),
                *(f'Requires-Dist: {item}' for item in requires)]
    (info / 'METADATA').write_text('\n'.join(metadata) + '\n', encoding='utf-8')
    if points:
        (info / 'entry_points.txt').write_text(''.join(
            f'[eeglayoutlab.{group}]\n' + ''.join(f'{point} = {target}\n' for point, target in named.items()) + '\n'
            for group, named in points.items()), encoding='utf-8')
    if direct is not None:
        (info / 'direct_url.json').write_text(direct, encoding='utf-8')
    listed = [*files, *(f'{info.name}/{item.name}' for item in sorted(info.iterdir())), f'{info.name}/RECORD']
    (info / 'RECORD').write_text(''.join(f'{path},,\n' for path in listed), encoding='utf-8')
    return info


def simple(site: Path, name: str, group: str, entry: str, version: str = '1.0', **options) -> Path:
    """A distribution ``name`` with one plugin of ``group``, the entry ``entry``, in the module of its name."""
    module = name.replace('-', '_')
    return distribution(site, name, version, files={f'{module}.py': plugin(entry, group, **options)},
                        points={group: {entry: f'{module}:Plugin'}})


def project(directory: Path, name: str, group: str, entry: str, version: str = '1.0', **options) -> Path:
    """A source project ``name`` (flat layout, one module) with one plugin of ``group``, for pip."""
    module = name.replace('-', '_')
    directory.mkdir(parents=True)
    text = _pyproject(name, version, entry_points={group: {entry: f'{module}:Plugin'}},
                      setuptools=f'[tool.setuptools]\npy-modules = ["{module}"]\n')
    (directory / 'pyproject.toml').write_text(text, encoding='utf-8')
    (directory / f'{module}.py').write_text(plugin(entry, group, **options), encoding='utf-8')
    return directory


class Scratch(Installs):
    """``Installs``' environments and pip without the session's builds (above)."""

    def __init__(self, root: Path):
        self.root = root
        self.timings: dict[str, float] = {}
        self._check_tools()
        self._tools: Optional[Path] = None

    @property
    def tools(self) -> Path:
        if self._tools is None:
            started = time.monotonic()
            self._python('-m', 'venv', str(self.root / 'tools'))
            self._tools = self.root / 'tools'
            self.timings['tools'] = time.monotonic() - started
        return self._tools

    def wheel(self, source: Path, wheels: Path) -> Path:
        """The wheel of the project ``source``, built into ``wheels`` from a copy."""
        name = source.name
        built = self._build_wheels([name], source.parent, wheels)
        return built[name]

    def site(self, env: Path) -> Path:
        return _site_packages(env)


def python(env: Path) -> str:
    """The environment's interpreter as the catalog and the enablement name it (``extensions.executable_path``)."""
    return extensions.executable_path(str(env / 'bin/python'))


def entries(catalog: dict) -> dict[tuple[str, str, str], dict]:
    """The entries of one environment's catalog by ``(group, name, distribution)``."""
    return {(item['group'], item['name'], item['distribution']): item for item in catalog['entries']}


def imports(markers: Path, marker: str) -> list[tuple[int, str]]:
    """``(pid, EEGLAYOUTLAB_EXTENSIONS as the plugin saw it)`` of each import of the plugin marked ``marker``."""
    path = markers / marker
    if not path.exists():
        return []
    found = []
    for line in path.read_text(encoding='utf-8').splitlines():
        pid, seen = line.split(' ', 1)
        found.append((int(pid), seen))
    return found


def gone(pid: int, seconds: float = 10.0) -> bool:
    """Whether the process ``pid`` has ended (within ``seconds``)."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)


def enable_directly(python_path: str, distributions: Iterable[str]) -> None:
    """Enables ``distributions`` in the environment of ``python_path`` as they are installed there, by one listing
    (what ``extensions.enable`` records, without loading anything)."""
    root, executable = str(ROOT), extensions.executable_path(python_path)
    listing = extensions._run(root, executable, ['list'], extensions.READ_SECONDS)
    found = extensions.read_enabled()
    held = found.setdefault((listing['prefix'], executable), {})
    wanted = set(distributions)
    for entry in listing['entries']:
        if entry['distribution'] in wanted:
            held[entry['distribution']] = {'version': entry['version'], 'location': entry['location'],
                                           'source': entry['source']}
    assert wanted <= set(held), (wanted, sorted(held))
    extensions._write_enabled(found)


def resolved(python_path: str, distribution_name: str, group: str, name: str, root: str = str(ROOT)) -> dict:
    """A fresh reading of the resolver in the environment of ``python_path`` (the probe's ``resolve``), which imports
    nothing of the plugin: what any answer kept for the entry must agree with."""
    return extensions._run(root, extensions.executable_path(python_path), ['resolve', distribution_name, group, name],
                           extensions.READ_SECONDS)


def within(seconds: float, function, *arguments, **keywords) -> tuple[bool, object, float]:
    """``(finished, result, elapsed)`` of ``function`` run in a thread of its own for at most ``seconds``; a call that
    has not finished is left running (its thread is a daemon), and raises nothing here."""
    import threading

    box: dict = {}

    def run() -> None:
        try:
            box['result'] = function(*arguments, **keywords)
        except BaseException as error:  # noqa: BLE001 - handed to the test
            box['error'] = error

    started = time.monotonic()
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    elapsed = time.monotonic() - started
    if 'error' in box:
        raise box['error']
    return not thread.is_alive(), box.get('result'), elapsed


def kill_listed(path: Path) -> None:
    """Kills each process whose pid a line of ``path`` holds (the detached children a scratch plugin started)."""
    import signal

    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').split():
        try:
            os.kill(int(line), signal.SIGKILL)
        except (ValueError, ProcessLookupError, PermissionError):
            pass


__all__ = ['ROOT', 'MARKERS', 'NOISE', 'METRIC', 'FORMAT', 'Scratch', 'distribution', 'simple', 'project', 'plugin',
           'python', 'entries', 'imports', 'gone', 'enable_directly', 'resolved', 'within', 'kill_listed']
