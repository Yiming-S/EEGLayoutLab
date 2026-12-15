#!/usr/bin/env python3
"""The example plugins in continuous integration (plan 0006, slice 12; design 0006, P16): the work of each tier, so a
workflow only calls it and the same commands run on a maintainer's machine.

The three examples of ``examples/plugins`` (``EXAMPLES``) are built into wheels, installed into an interpreter with no
index and no dependencies, enabled, and run in their three groups (a noise model, a metric, a coordinate format)
through the command line, the Python interface and the service:

``wheels OUT [--offline]``
    The three wheels, ``pip wheel --no-deps`` from copies of the examples, each holding its package alone.
    ``--offline`` adds ``--no-index --no-build-isolation`` (setuptools 77 or later in this interpreter).
``install --python PYTHON --wheels DIR [--enable [--root R] [--default-data-dir]]``
    ``pip --python PYTHON install --no-index --no-deps`` with this interpreter's pip, so ``PYTHON`` needs no pip of
    its own; each distribution is then read back there at its version and, from a checkout, as its source in
    ``examples/plugins`` (``stale``). ``--enable`` runs ``eeglayoutlab plugins enable`` for each with this
    interpreter's ``eeglayoutlab`` (the browser tier), in the data directory ``EEGLAYOUTLAB_DATA_DIR`` names, or in
    the default one with ``--default-data-dir`` (a CI runner's own); with neither it refuses.
``bundle --python PYTHON [--wheels DIR]``
    The fast tier: builds the web bundle (``webapp/dist/client``) with none of the examples installed in
    ``PYTHON``, installs and enables them in a scratch environment made from ``PYTHON`` (which sees its packages;
    ``PYTHON`` itself is left as it was), builds again with that environment's interpreter first on ``PATH``, and
    compares the two trees, every file's name and bytes. Both builds take the same build ID and deployment ID
    (``EEG_WEB_BUILD_ID``, ``NEXT_DEPLOYMENT_ID``; ``webapp/next.config.ts``), without which no two builds are the
    same bytes.
``installed --prefix PREFIX --wheels DIR --work DIR``
    The installed form (``package.yml``): in the environment ``PREFIX``, with no checkout and no root, installs the
    wheels with its own pip, runs ``plugins enable`` and ``plugins check`` for each, then the three groups through
    ``PREFIX/bin/eeglayoutlab``, ``PREFIX/bin/python`` and ``eeglayoutlab serve``.
``run --root R --python PYTHON --work DIR [--record]``
    The three groups on the scientific root ``R`` computing with ``PYTHON`` (the data tier), with this
    interpreter's ``eeglayoutlab``; the results are compared with each example's ``tests/expected-real-data.json``
    (``--record`` writes them instead). It refuses examples installed in ``PYTHON`` that are not their source.

Each surface gives the same results, or the run fails; the service's evaluations must be computed, not answered from
its cache. ``bundle``, ``installed`` and ``run`` refuse to start without ``EEGLAYOUTLAB_DATA_DIR``, where they enable
the plugins (and the service keeps what it computes without a root): a tier names its own. ``install --enable`` needs
it too, or ``--default-data-dir``. The script needs only the standard library, and imports nothing of
``eeglayoutlab``: a copy of it runs against an installed package.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from typing import Any, Iterable, Iterator, Optional
import urllib.error
import urllib.request
import zipfile

CHECKOUT = Path(__file__).resolve().parents[1]
EXAMPLES_DIRECTORY = CHECKOUT / 'examples/plugins'
VERSION = '0.1.0'
# {directory: (distribution, module, group, entry point)}, as tests/plugins/test_examples.py names them.
EXAMPLES = {
    'distance-noise': ('eeglayoutlab-example-distance-noise', 'eeglayoutlab_example_distance_noise', 'noise_models',
                       'example.distance_noise'),
    'nearest-spacing': ('eeglayoutlab-example-nearest-spacing', 'eeglayoutlab_example_nearest_spacing', 'metrics',
                        'example.nearest_spacing'),
    'bvef-format': ('eeglayoutlab-example-bvef', 'eeglayoutlab_example_bvef', 'coordinate_formats', 'example.bvef'),
}
DISTRIBUTIONS = tuple(item[0] for item in EXAMPLES.values())
NOISE, METRIC, FORMAT = (EXAMPLES[name][3] for name in ('distance-noise', 'nearest-spacing', 'bvef-format'))

# The design every surface evaluates: 16 electrodes by 10-20 name in two regions, which ``eeglayoutlab design`` places
# at the cap positions of Ernie (real data: no FEM of new points, and no file of the checkout).
LABELS = (('Fp1', 0), ('F7', 0), ('F3', 0), ('T7', 0), ('C3', 0), ('P7', 0), ('P3', 0), ('O1', 0),
          ('Fp2', 1), ('F8', 1), ('F4', 1), ('T8', 1), ('C4', 1), ('P8', 1), ('P4', 1), ('O2', 1))
DESIGN_NAME = 'plugin examples 16'
NOISE_OPTIONS: dict = {}  # the declared defaults
METRIC_OPTIONS = {'scope': 'region'}
WRITES = {'defaults': {}, 'cm-inline': {'unit': 'cm', 'fiducials': 'inline'}}
# The bvef example's own cap: 16 electrodes in a head frame, in cm, the fiducials in a file of their own. Read when
# the script runs from a checkout (the data tier), it is registered onto Ernie's scalp.
FIXTURES = EXAMPLES_DIRECTORY / 'bvef-format/tests/fixtures'
FIXTURE_FILES = ('cap16.bvef', 'cap16_fiducials.bvef')

REAL_DATA = 'tests/expected-real-data.json'
REAL_DATA_SCHEMA = 'eeglayoutlab-plugin-example-real-data/1'
# Elsewhere than the recorded platform and numpy: the host's numbers (scores, points registered) within an absolute
# 1e-6, the rule of examples/expected.json; a metric's own outputs within a relative 1e-12, the rule of the example's
# tests/expected.json (plan 0006, slice 11). Files written, requests and names are exact everywhere.
HOST_TOLERANCE = 1e-6
METRIC_TOLERANCE = 1e-12

# The ID both builds of the bundle take (webapp/next.config.ts reads EEG_WEB_BUILD_ID; vinext NEXT_DEPLOYMENT_ID).
BUILD_ID = 'plugin-examples-check'
SECONDS = 1800


class Failure(Exception):
    """What a tier found wrong; the command prints it and exits 1."""


# --- Processes ---------------------------------------------------------------------------------------------------

def _environment(base: Optional[dict] = None, **changes: Optional[str]) -> dict:
    environment = dict(os.environ if base is None else base)
    environment.update(PYTHONDONTWRITEBYTECODE='1', PIP_DISABLE_PIP_VERSION_CHECK='1', PIP_NO_INPUT='1')
    for key, value in changes.items():
        if value is None:
            environment.pop(key, None)
        else:
            environment[key] = value
    return environment


def _shown(command: list) -> str:
    """A command as printed: code given with ``-c`` as ``<code>``, a long argument cut."""
    return '$ ' + ' '.join('<code>' if '\n' in str(part) else str(part) if len(str(part)) <= 240
                           else str(part)[:200] + '…' for part in command)


def dumps(value: Any, indent: str = '') -> str:
    """JSON as the records are written: an object one member a line, an array of numbers or strings on one line."""
    inner = indent + ' '
    if isinstance(value, dict) and value:
        return '{\n' + ',\n'.join(f'{inner}{json.dumps(key)}: {dumps(item, inner)}' for key, item in value.items()) \
            + f'\n{indent}}}'
    if isinstance(value, list) and any(isinstance(item, (dict, list)) for item in value):
        return '[\n' + ',\n'.join(inner + dumps(item, inner) for item in value) + f'\n{indent}]'
    return json.dumps(value, ensure_ascii=False)


def _run(command: list, *, environment: Optional[dict] = None, cwd: Optional[Path] = None,
         timeout: float = SECONDS, check: bool = True) -> subprocess.CompletedProcess:
    print(_shown(command), flush=True)
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, errors='backslashreplace',
                          env=_environment() if environment is None else environment, cwd=cwd, timeout=timeout)
    if check and done.returncode != 0:
        raise Failure(f'{" ".join(str(part) for part in command[:5])} exited {done.returncode}:\n'
                      f'{done.stdout[-4000:]}\n{done.stderr[-4000:]}')
    return done


def _data_dir() -> Path:
    value = os.environ.get('EEGLAYOUTLAB_DATA_DIR')
    if not value:
        raise Failure('set EEGLAYOUTLAB_DATA_DIR: the plugins are enabled there, never in your own data directory')
    return Path(value)


def _enabling(default: bool) -> None:
    """Where ``install --enable`` may enable: in the data directory ``EEGLAYOUTLAB_DATA_DIR`` names, or, asked for
    with ``--default-data-dir``, in the default one (the browser tier's runner, whose services read it); never in a
    person's own by accident (the review of slice 12, L1)."""
    named = os.environ.get('EEGLAYOUTLAB_DATA_DIR')
    if default and named:
        raise Failure('--default-data-dir and EEGLAYOUTLAB_DATA_DIR name two data directories: give one')
    if not default and not named:
        raise Failure('set EEGLAYOUTLAB_DATA_DIR to the data directory to enable the plugins in, or pass '
                      "--default-data-dir for the default one (a CI runner's): never your own by accident")


def _interpreter(value: str) -> str:
    """``value`` as an absolute path (a bare name is looked up on PATH), not resolved: an environment's ``bin/python``
    is a link whose target is another environment's."""
    found = value if os.sep in value else shutil.which(value)
    if not found or not os.access(found, os.X_OK):
        raise Failure(f'no interpreter {value}')
    return os.path.abspath(found)


# --- Wheels and installs -----------------------------------------------------------------------------------------

def build_wheels(out: Path, *, offline: bool) -> dict[str, Path]:
    """The wheel of each example, ``{directory: path}``, built into ``out`` from copies."""
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        copies = Path(temporary)
        for directory in EXAMPLES:
            shutil.copytree(EXAMPLES_DIRECTORY / directory, copies / directory,
                            ignore=shutil.ignore_patterns('__pycache__', '*.egg-info', 'build'))
        command = [sys.executable, '-m', 'pip', 'wheel', '--no-deps', '--no-cache-dir', '-w', out]
        if offline:
            command += ['--no-index', '--no-build-isolation']
        _run(command + [copies / directory for directory in EXAMPLES])
    return wheels_in(out)


def wheels_in(directory: Path) -> dict[str, Path]:
    """The one wheel of each example in ``directory``, each holding its package and its ``.dist-info`` alone."""
    found = {}
    for name, (_, module, _, _) in EXAMPLES.items():
        matches = sorted(Path(directory).glob(f'{module}-*.whl'))
        if len(matches) != 1:
            raise Failure(f'{directory} holds {len(matches)} wheels of {module}, not one')
        with zipfile.ZipFile(matches[0]) as wheel:
            tops = {item.split('/')[0] for item in wheel.namelist()}
        if tops != {module, f'{module}-{VERSION}.dist-info'}:
            raise Failure(f'{matches[0].name} holds {sorted(tops)}, not its package alone')
        found[name] = matches[0]
    return found


VERSIONS = r'''
import json, sys
from importlib import metadata
found = {}
for name in sys.argv[1:]:
    try:
        found[name] = metadata.version(name)
    except metadata.PackageNotFoundError:
        found[name] = None
print(json.dumps(found))
'''


def installed_versions(python: str) -> dict[str, Optional[str]]:
    """The version of each example's distribution in ``python`` (``None``: not installed)."""
    done = _run([python, '-I', '-c', VERSIONS, *DISTRIBUTIONS], environment=_environment(PYTHONPATH=None))
    return json.loads(done.stdout.strip().splitlines()[-1])


INSTALLED = r'''
import hashlib, json, sys
from importlib import metadata
found = {}
for name in sys.argv[1:]:
    try:
        distribution = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        found[name] = None
        continue
    files = {}
    for path in distribution.files or ():
        if path.parts[0].endswith('.dist-info') or '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        try:
            files[path.as_posix()] = hashlib.sha256(path.locate().read_bytes()).hexdigest()
        except OSError:
            files[path.as_posix()] = None
    found[name] = {'version': distribution.version, 'files': files,
                   'entry_points': sorted([point.group, point.name, point.value] for point in distribution.entry_points)}
print(json.dumps(found))
'''


def source(directory: Path, example: str) -> dict:
    """What an install of ``example`` from its source in ``directory`` holds: its version, each file of its package
    (``src/<module>``) by SHA-256, and its entry points (``pyproject.toml``)."""
    project = tomllib.loads((directory / example / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    module = EXAMPLES[example][1]
    package = directory / example / 'src' / module
    files = {f'{module}/{path.relative_to(package).as_posix()}': hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(package.rglob('*'))
             if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc'}
    points = sorted([group, name, value] for group, named in project.get('entry-points', {}).items()
                    for name, value in named.items())
    return {'version': project['version'], 'files': files, 'entry_points': points}


def stale_by_distribution(python: str, directory: Optional[Path] = None) -> dict[str, list[str]]:
    """``{distribution: problems}``: how each example installed in ``python`` differs from its source in
    ``directory`` (``examples/plugins``): not installed, another version, a file of its package missing, added or with
    other bytes, or other entry points. Wheels built before the source changed, and not built again, are found so."""
    directory = EXAMPLES_DIRECTORY if directory is None else directory
    done = _run([python, '-I', '-c', INSTALLED, *DISTRIBUTIONS], environment=_environment(PYTHONPATH=None))
    installed = json.loads(done.stdout.strip().splitlines()[-1])
    found: dict[str, list[str]] = {}
    for example, (distribution, _, _, _) in EXAMPLES.items():
        want, got = source(directory, example), installed[distribution]
        problems = found.setdefault(distribution, [])
        if got is None:
            problems.append(f'{distribution}: not installed in {python}')
            continue
        if got['version'] != want['version']:
            problems.append(f"{distribution}: {got['version']} installed, {want['version']} in the source")
        for name in sorted(set(want['files']) | set(got['files'])):
            if name not in got['files']:
                problems.append(f'{distribution}: {name} of the source is not installed')
            elif name not in want['files']:
                problems.append(f'{distribution}: {name} is installed but not in the source')
            elif got['files'][name] != want['files'][name]:
                problems.append(f'{distribution}: the installed {name} is not the source\'s')
        if got['entry_points'] != want['entry_points']:
            problems.append(f"{distribution}: entry points {got['entry_points']} installed, {want['entry_points']} "
                            'in the source')
    return found


def stale(python: str, directory: Optional[Path] = None) -> list[str]:
    """Every difference between the examples installed in ``python`` and their source (``stale_by_distribution``)."""
    return [problem for problems in stale_by_distribution(python, directory).values() for problem in problems]


def install(python: str, wheels: Iterable[Path]) -> None:
    """Installs the examples' ``wheels`` into ``python`` with this interpreter's pip, no index and no
    dependencies; each must then be there at its version, and, where the script runs from a checkout, be its source
    in ``examples/plugins`` (wheels of an older source are refused)."""
    wheels = list(wheels)
    given = {distribution for distribution, module, _, _ in EXAMPLES.values()
             for wheel in wheels if Path(wheel).name.startswith(f'{module}-')}
    if len(given) != len(wheels):
        raise Failure(f'not one wheel of each example given: {[Path(wheel).name for wheel in wheels]}')
    _run([sys.executable, '-m', 'pip', '--python', python, 'install', '--no-index', '--no-deps', '--no-cache-dir',
          *wheels], environment=_environment(PYTHONPATH=None))
    versions = installed_versions(python)
    wrong = {name: version for name, version in versions.items() if name in given and version != VERSION}
    if wrong:
        raise Failure(f'after the install, {python} holds {wrong}, not each at {VERSION}')
    if EXAMPLES_DIRECTORY.is_dir():
        problems = [problem for name, found in stale_by_distribution(python).items() if name in given
                    for problem in found]
        if problems:
            raise Failure(f'the wheels installed into {python} are not the examples\' source:\n' + '\n'.join(problems))


def enable(cli: list, *, python: Optional[str] = None, root: Optional[str] = None,
           environment: Optional[dict] = None) -> None:
    """``plugins enable`` for each example (``python``: its ``--python``, else the evaluation interpreter); each
    entry must then be listed ``ready``."""
    for directory, (distribution, _, group, name) in EXAMPLES.items():
        done = _run([*cli, 'plugins', 'enable', distribution, *(['--python', python] if python else []),
                     *(['--root', root] if root else [])], environment=environment)
        ready = [line for line in done.stdout.splitlines() if line.split()[:3] == ['ready', group, name]]
        if f'Enabled {distribution}.' not in done.stdout or len(ready) != 1:
            raise Failure(f'plugins enable {distribution} did not list {name} ready:\n{done.stdout}{done.stderr}')


def check(cli: list, *, python: Optional[str] = None, root: Optional[str] = None,
          environment: Optional[dict] = None) -> None:
    """``plugins check`` for each example: exit 0, every kit line ``ok``, then ``PASS``."""
    for distribution in DISTRIBUTIONS:
        done = _run([*cli, 'plugins', 'check', distribution, *(['--python', python] if python else []),
                     *(['--root', root] if root else [])], environment=environment, check=False)
        lines = [line for line in done.stdout.splitlines() if line.strip()]
        kit = [line for line in lines if line.strip().startswith('kit ')]
        if done.returncode != 0 or not lines or lines[-1].strip() != 'PASS' or not kit \
                or any(': ok' not in line for line in kit):
            raise Failure(f'plugins check {distribution} exited {done.returncode}:\n{done.stdout}{done.stderr}')


# --- The web bundle ----------------------------------------------------------------------------------------------

def digest(tree: Path) -> dict[str, str]:
    """``{relative path: SHA-256}`` of every file under ``tree``; a link is refused (none is built)."""
    found = {}
    for path in sorted(Path(tree).rglob('*')):
        if path.is_symlink():
            raise Failure(f'{path} is a link')
        if path.is_file():
            found[path.relative_to(tree).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def differences(without: dict[str, str], with_: dict[str, str]) -> list[str]:
    """How the bundle built with the examples differs from the one built without them, file by file."""
    return ([f'only without the examples: {name}' for name in sorted(set(without) - set(with_))]
            + [f'only with the examples: {name}' for name in sorted(set(with_) - set(without))]
            + [f'differs: {name}' for name in sorted(set(without) & set(with_)) if without[name] != with_[name]])


def build_environment(python: str) -> dict:
    """The environment of both builds: the same build and deployment IDs, ``python``'s directory first on PATH."""
    return _environment(EEG_WEB_BUILD_ID=BUILD_ID, NEXT_DEPLOYMENT_ID=BUILD_ID,
                        PATH=os.pathsep.join([str(Path(python).parent), os.environ.get('PATH', '')]))


def build_bundle(environment: dict, webapp: Path = CHECKOUT / 'webapp') -> dict[str, str]:
    _run(['npm', 'run', 'build'], environment=environment, cwd=webapp)
    client = webapp / 'dist/client'
    if not (client / 'index.html').is_file():
        raise Failure(f'the build left no {client}/index.html')
    return digest(client)


SITE_PATH = 'import json, sys; print(json.dumps(sys.path))'


def scratch_environment(python: str, directory: Path) -> str:
    """A virtual environment in ``directory`` made from ``python``, without pip, that sees ``python``'s site
    directories after its own (a ``.pth`` file, read as ``python`` reads them, so its editable installs too), as
    ``install_support`` makes the tests' environments; its interpreter is returned. The examples are installed there,
    never into ``python`` (the review of slice 12, L2)."""
    _run([python, '-m', 'venv', '--without-pip', directory], environment=_environment(PYTHONPATH=None))
    done = _run([python, '-I', '-c', SITE_PATH], environment=_environment(PYTHONPATH=None))
    inherited = [entry for entry in json.loads(done.stdout.strip().splitlines()[-1])
                 if os.path.basename(entry) in ('site-packages', 'dist-packages') and os.path.isdir(entry)]
    sites = sorted(Path(directory).glob('lib/python3.*/site-packages'))
    if len(sites) != 1:
        raise Failure(f'{directory} has {len(sites)} site-packages directories, not one')
    (sites[0] / '_inherit_plugin_examples.pth').write_text(
        ''.join(f'import site; site.addsitedir({entry!r})\n' for entry in inherited), encoding='utf-8')
    return str(Path(directory) / 'bin/python')


def bundle(python: str, wheels: Optional[Path]) -> None:
    _data_dir()
    present = {name: version for name, version in installed_versions(python).items() if version is not None}
    if present:
        raise Failure(f'{python} already holds {present}: the first build must be without the examples')
    with tempfile.TemporaryDirectory() as temporary:
        built = wheels_in(wheels) if wheels else build_wheels(Path(temporary) / 'wheels', offline=True)
        try:
            without = build_bundle(build_environment(python))
            # The examples go into a scratch environment made from python, removed with the temporary directory, so
            # python is left as it was and a second check finds it so. The enablement in EEGLAYOUTLAB_DATA_DIR names
            # that environment.
            examples = scratch_environment(python, Path(temporary) / 'examples-env')
            install(examples, built.values())
            environment = build_environment(examples)
            enable([python, '-m', 'eeglayoutlab.cli.main'], python=examples, environment=environment)
            with_ = build_bundle(environment)
        finally:
            # The deployment ID that makes the two builds comparable also moves the fonts' addresses (vinext), so
            # neither is served: the tree is left as `npm run build` leaves it.
            _run(['npm', 'run', 'build'], environment=_environment(EEG_WEB_BUILD_ID=None, NEXT_DEPLOYMENT_ID=None),
                 cwd=CHECKOUT / 'webapp')
    found = differences(without, with_)
    if found:
        raise Failure('the web bundle differs with the examples installed and enabled:\n' + '\n'.join(found))
    print(f'the web bundle is the same with and without the examples: {len(with_)} files of webapp/dist/client')


# --- The three surfaces ------------------------------------------------------------------------------------------

API = r'''
import json, sys
argument = json.loads(sys.argv[1])
if argument['src']:
    sys.path.insert(0, argument['src'])
from eeglayoutlab import api
found = [getattr(api, call['function'])(*call['arguments'], **call['keywords']) for call in argument['calls']]
sys.stdout.write('\n' + json.dumps(found) + '\n')
'''


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *arguments: Any, **keywords: Any) -> None:
        return None


class Service:
    """``eeglayoutlab serve`` on a workspace of its own, signed in as its browser is (``/open``, then the token of
    ``/api/local-compute/health``)."""

    def __init__(self, command: list, workspace: Path, environment: dict, log: Path):
        self.command, self.workspace, self.environment, self.log = command, workspace, environment, log
        self.process: Optional[subprocess.Popen] = None
        # No proxy: the service listens on 127.0.0.1 only.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)

    def __enter__(self) -> 'Service':
        runtime = self.workspace / '.eeglayoutlab/runtime.json'
        print(_shown(self.command), flush=True)
        with open(self.log, 'ab') as stream:
            self.process = subprocess.Popen([str(part) for part in self.command], stdout=stream,
                                            stderr=subprocess.STDOUT, env=self.environment, start_new_session=True)
        try:
            deadline = time.monotonic() + 300
            while not runtime.is_file():
                if self.process.poll() is not None:
                    raise Failure(f'serve exited {self.process.returncode}:\n{self.log.read_text(errors="replace")}')
                if time.monotonic() > deadline:
                    raise Failure(f'serve wrote no {runtime} in 300 s')
                time.sleep(0.2)
            value = json.loads(runtime.read_text(encoding='utf-8'))
            self.base = f"http://127.0.0.1:{value['port']}"
            try:
                self.opener.open(f"{self.base}/open?token={value['token']}", timeout=60)
                raise Failure('/open did not redirect')
            except urllib.error.HTTPError as answer:
                if answer.code != 303:
                    raise Failure(f'/open answered {answer.code}') from None
                pairs = [line.split(';', 1)[0].strip() for line in answer.headers.get_all('Set-Cookie') or []]
            self.cookie = next(pair for pair in pairs if pair.startswith(f"eeglayoutlab-{value['port']}="))
            self.token = self.call('GET', '/api/local-compute/health')['token']
        except BaseException:
            self.stop()
            raise
        return self

    def __exit__(self, *exception: Any) -> None:
        self.stop()

    def stop(self) -> None:
        if self.process is None:
            return
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
            try:
                self.process.wait(60)
            except subprocess.TimeoutExpired:
                pass
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.process.pid, signal.SIGKILL)  # what it started, if anything is left
        self.process.wait()
        self.process = None

    def call(self, method: str, path: str, body: Any = None, expect: tuple = (200,)) -> Any:
        request = urllib.request.Request(self.base + path, method=method,
                                         data=None if body is None else json.dumps(body).encode('utf-8'))
        request.add_header('Cookie', self.cookie)
        if method != 'GET':
            request.add_header('Origin', self.base)
            request.add_header('X-EEG-Compute-Token', self.token)
            request.add_header('Content-Type', 'application/json')
        try:
            with self.opener.open(request, timeout=600) as response:
                status, text = response.status, response.read()
        except urllib.error.HTTPError as answer:
            status, text = answer.code, answer.read()
        if status not in expect:
            raise Failure(f'{method} {path} answered {status}: {text[:3000].decode("utf-8", "replace")}')
        return json.loads(text)

    def evaluate(self, request: dict) -> dict:
        """The completed job of ``request``, computed by this service (not answered from its cache)."""
        job = self.call('POST', '/api/design-evaluation/jobs', request, expect=(200, 202))['job']
        deadline = time.monotonic() + SECONDS
        while job['status'] in ('queued', 'running', 'cancelling'):
            if time.monotonic() > deadline:
                raise Failure(f'job {job["id"]} ran past {SECONDS} s')
            time.sleep(0.5)
            job = self.call('GET', f"/api/design-evaluation/jobs/{job['id']}")['job']
        if job['status'] != 'completed':
            raise Failure(f"the service's job ended {job['status']}: {job.get('message')}")
        if job.get('cached'):
            raise Failure("the service answered from its cache: its evaluation with the plugin was not computed")
        return job


class Surfaces:
    """The command line, the Python interface and the service of one installation.

    - From a checkout (``root``): this interpreter's ``eeglayoutlab`` with ``--root`` and ``--python``, the interface
      in ``compute`` with the root's ``src`` first on its path, the service with ``EEG_COMPUTE_PYTHON``.
    - Installed (``prefix``): ``PREFIX/bin/eeglayoutlab`` and ``PREFIX/bin/python``, with no root and no interpreter
      named: what a person who installed the package runs.
    """

    def __init__(self, work: Path, *, root: Optional[Path] = None, compute: Optional[str] = None,
                 prefix: Optional[Path] = None):
        self.work = work
        if prefix is not None:
            self.cli = [str(prefix / 'bin/eeglayoutlab')]
            self.api_python, self.src, self.root, self.compute = str(prefix / 'bin/python'), None, None, None
            self.science: list = []
            self.computes: list = []
            self.environment = _environment(PYTHONPATH=None, PYTHONHOME=None, EEG_COMPUTE_PYTHON=None)
        else:
            src = root / 'src'
            self.cli = [sys.executable, '-m', 'eeglayoutlab.cli.main']
            self.api_python, self.root, self.compute = compute, str(root), compute
            self.src = str(src) if src.is_dir() else None
            self.science, self.computes = ['--root', str(root)], ['--python', compute]
            self.environment = _environment(PYTHONPATH=self.src, EEG_COMPUTE_PYTHON=compute)

    def command(self, *arguments: Any, computes: bool = True) -> subprocess.CompletedProcess:
        """The command line with ``arguments``, and the root and the interpreter: ``computes=False`` for a command
        that runs nothing there (``design`` without a reader takes no ``--python``)."""
        return _run([*self.cli, *arguments, *self.science, *(self.computes if computes else [])],
                    environment=self.environment, cwd=self.work)

    def api(self, calls: list) -> list:
        argument = {'src': self.src, 'calls': [{'arguments': [], **call} for call in calls]}
        done = _run([self.api_python, '-I', '-B', '-c', API, json.dumps(argument)], environment=self.environment,
                    cwd=self.work)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def api_keywords(self, **keywords: Any) -> dict:
        return {**keywords, **({'root': self.root} if self.root else {})}

    def service(self) -> Service:
        return Service([*self.cli, 'serve', self.work / 'workspace', '--no-browser', '--port', '0',
                        *(['--root', self.root] if self.root else [])],
                       self.work / 'workspace', self.environment, self.work / 'serve.log')


def _write(directory: Path, files: list[dict]) -> list[Path]:
    directory.mkdir(parents=True)
    for item in files:
        (directory / item['name']).write_bytes(item['text'].encode('utf-8'))
    return [directory / item['name'] for item in files]


def _read_dir(directory: Path) -> list[dict]:
    return [{'name': path.name, 'text': path.read_bytes().decode('utf-8')}
            for path in sorted(directory.iterdir())]


def _scientific(design: dict) -> dict:
    return {key: design[key] for key in ('schema', 'coordinate_system', 'unit', 'name', 'xyz_mm', 'region_indices')}


def _requests(design: dict) -> dict[str, dict]:
    base = {'action': 'evaluate', 'design': _scientific(design), 'radius_mm': 6, 'seed': 42}
    return {'noise': {**base, 'noise_model': {'kind': 'plugin', 'id': NOISE, 'options': NOISE_OPTIONS}},
            'metric': {**base, 'extension_metrics': [{'id': METRIC, 'options': METRIC_OPTIONS}]}}


def run_surfaces(surfaces: Surfaces, *, fixtures: bool) -> dict[str, dict]:
    """``{surface: results}`` of the three groups on each surface: the two evaluations' results, the files written
    with each option set, and the designs read back (and the bvef example's cap, with ``fixtures``)."""
    work = surfaces.work
    labels = work / 'labels16.tsv'
    labels.write_text('name\tregion\n' + ''.join(f'{name}\t{region}\n' for name, region in LABELS), encoding='utf-8')
    surfaces.command('design', labels, '--name', DESIGN_NAME, '--out', work / 'design16.json', computes=False)
    design = json.loads((work / 'design16.json').read_text(encoding='utf-8'))
    if [name for name, _ in LABELS] != design.get('electrode_names') or len(design['xyz_mm']) != len(LABELS):
        raise Failure(f'the design of {labels} is not its 16 named electrodes')
    requests = _requests(design)
    reads = {name: None for name in WRITES}
    if fixtures:
        reads['cap16'] = [FIXTURES / name for name in FIXTURE_FILES]
    found: dict[str, dict] = {}

    # The command line.
    cli: dict[str, Any] = {'design': design, 'write': {}, 'read': {}}
    surfaces.command('evaluate', '--design', work / 'design16.json', '--noise-plugin', NOISE, '--noise-options',
                     json.dumps(NOISE_OPTIONS), '--out-dir', work / 'cli/noise')
    surfaces.command('evaluate', '--design', work / 'design16.json', '--metric', METRIC, '--metric-options', METRIC,
                     json.dumps(METRIC_OPTIONS), '--out-dir', work / 'cli/metric')
    for kind in ('noise', 'metric'):
        cli[kind] = json.loads((work / f'cli/{kind}/request.result.json').read_text(encoding='utf-8'))['result']
    for name, options in WRITES.items():
        surfaces.command('export', work / 'design16.json', '--writer', FORMAT, '--writer-options', json.dumps(options),
                         '--out-dir', work / f'cli/write-{name}')
        cli['write'][name] = _read_dir(work / f'cli/write-{name}')
    for name, given in reads.items():
        paths = given or [work / f'cli/write-{name}' / item['name'] for item in cli['write'][name]]
        surfaces.command('design', *paths, '--reader', FORMAT, '--out', work / f'cli/read-{name}.json')
        cli['read'][name] = json.loads((work / f'cli/read-{name}.json').read_text(encoding='utf-8'))
    found['cli'] = cli

    # The Python interface, in one process: the plugins are loaded there.
    calls = [{'function': 'evaluate_design', 'keywords': surfaces.api_keywords(
                 design=design, noise_model=requests['noise']['noise_model'])},
             {'function': 'evaluate_design', 'keywords': surfaces.api_keywords(
                 design=design, extension_metrics=requests['metric']['extension_metrics'])},
             *({'function': 'export_coordinates', 'arguments': [design],
                'keywords': surfaces.api_keywords(writer=FORMAT, writer_options=options)}
               for options in WRITES.values())]
    answers = surfaces.api(calls)
    written = dict(zip(WRITES, answers[2:]))
    paths = {name: [str(path) for path in (given or _write(work / f'api/write-{name}', written[name]))]
             for name, given in reads.items()}
    read = surfaces.api([{'function': 'read_coordinates', 'arguments': [paths[name]],
                          'keywords': surfaces.api_keywords(reader=FORMAT)} for name in reads])
    found['api'] = {'design': design, 'noise': answers[0], 'metric': answers[1], 'write': written,
                    'read': dict(zip(reads, read))}

    # The service: its catalog lists the three ready for the interpreter that evaluates, and it computes both.
    with surfaces.service() as service:
        listing = service.call('GET', '/api/extensions')
        evaluating = [item for item in listing['environments'] if 'evaluation' in item.get('roles', [])]
        ready = {(item['group'], item['name']) for environment in evaluating for item in environment.get('plugins', [])
                 if item.get('status') == 'ready'}
        wanted = {(group, name) for _, _, group, name in EXAMPLES.values()}
        if listing.get('plugins') is not True or not wanted <= ready:
            raise Failure(f'the service does not list the examples ready for its evaluation: {sorted(ready)}')
        jobs = {kind: service.evaluate(request) for kind, request in requests.items()}
        service_found: dict[str, Any] = {'design': design, 'noise': jobs['noise']['result'],
                                         'metric': jobs['metric']['result'], 'write': {}, 'read': {},
                                         'keys': {kind: job['key'] for kind, job in jobs.items()}}
        for name, options in WRITES.items():
            service_found['write'][name] = service.call('POST', '/api/coordinates/export',
                                                        {'writer': FORMAT, 'options': options, 'design': design})['files']
        for name, given in reads.items():
            files = ([{'name': path.name, 'bytes_base64': base64.b64encode(path.read_bytes()).decode('ascii')}
                      for path in given] if given else
                     [{'name': item['name'], 'bytes_base64': base64.b64encode(item['text'].encode('utf-8')).decode('ascii')}
                      for item in service_found['write'][name]])
            service_found['read'][name] = service.call('POST', '/api/coordinates/read',
                                                       {'reader': FORMAT, 'options': {}, 'files': files})['design']
    found['service'] = service_found
    return found


# What an evaluation's result must hold alike on every surface.
EVALUATION_FIELDS = ('schema', 'status', 'request', 'forward_mode', 'nominal', 'evaluated_xyz_mm', 'extension_metrics')


def disagreements(found: dict[str, dict]) -> list[str]:
    """Where the surfaces' results differ (the command line's are the reference)."""
    problems = []
    reference = found['cli']
    for surface, results in found.items():
        if surface == 'cli':
            continue
        for kind in ('noise', 'metric'):
            for field in EVALUATION_FIELDS:
                if results[kind].get(field) != reference[kind].get(field):
                    problems.append(f'{surface} {kind}: {field} differs from the command line')
            for field in ('extensions',):
                if results[kind]['provenance'].get(field) != reference[kind]['provenance'].get(field):
                    problems.append(f'{surface} {kind}: provenance.{field} differs from the command line')
        for name in reference['write']:
            if sorted(results['write'][name], key=lambda item: item['name']) != reference['write'][name]:
                problems.append(f'{surface}: the files written ({name}) differ from the command line')
        for name in reference['read']:
            if results['read'][name] != reference['read'][name]:
                problems.append(f'{surface}: the design read ({name}) differs from the command line')
    return problems


def _sha256(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, separators=(',', ':'))
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def observations(results: dict) -> dict[str, list[dict]]:
    """The cases of each example's record from one surface's results."""
    noise, metric = results['noise'], results['metric']
    cases = {
        'distance-noise': [{'name': 'defaults', 'noise_model': noise['request']['noise_model'],
                            'nominal': noise['nominal']}],
        'nearest-spacing': [{'name': 'scope region', 'extension_metrics': metric['request']['extension_metrics'],
                             'outputs': metric['extension_metrics'][METRIC], 'nominal': metric['nominal']}],
        'bvef-format': [],
    }
    for name, options in WRITES.items():
        cases['bvef-format'].append({'name': f'write {name}', 'options': options,
                                     'files': {item['name']: _sha256(item['text']) for item in results['write'][name]}})
    for name, design in results['read'].items():
        cases['bvef-format'].append({'name': f'read {name}', 'design_name': design['name'],
                                     'electrode_names': design['electrode_names'],
                                     'region_indices': design['region_indices'], 'xyz_mm': design['xyz_mm']})
    return cases


def _design_summary(design: dict) -> dict:
    return {'name': design['name'], 'labels': [list(item) for item in LABELS],
            'xyz_mm_sha256': _sha256(design['xyz_mm'])}


PLATFORM = r'''
import json, platform, sys
import numpy
print(json.dumps({'platform': f'{sys.platform}-{platform.machine()}', 'python': platform.python_version(),
                  'numpy': numpy.__version__}))
'''


def computing_platform(python: str) -> dict:
    done = _run([python, '-I', '-c', PLATFORM], environment=_environment(PYTHONPATH=None))
    return json.loads(done.stdout.strip().splitlines()[-1])


def _numbers(where: str, got: Any, want: Any, close: Any) -> list[str]:
    if isinstance(want, dict):
        if not isinstance(got, dict) or set(got) != set(want):
            return [f'{where}: {sorted(got) if isinstance(got, dict) else got} named, not {sorted(want)}']
        return [problem for key in want for problem in _numbers(f'{where}.{key}', got[key], want[key], close)]
    if isinstance(want, list):
        if not isinstance(got, list) or len(got) != len(want):
            return [f'{where}: {got} given, not {want}']
        return [problem for index, item in enumerate(want)
                for problem in _numbers(f'{where}[{index}]', got[index], item, close)]
    if isinstance(want, float) and isinstance(got, (int, float)) and not isinstance(got, bool):
        return [] if close(float(got), want) else [f'{where}: {got!r} given, {want!r} recorded']
    return [] if got == want else [f'{where}: {got!r} given, {want!r} recorded']


def compare(directory: str, record: dict, cases: list[dict], design: dict, here: dict) -> list[str]:
    """How the cases found differ from an example's record. What a plugin gives follows slice 11: a metric's
    outputs bit for bit where platform and numpy are the recorded ones, elsewhere within a relative
    ``METRIC_TOLERANCE``; files written exact. The host's numbers computed with them (scores, points read) are within
    ``HOST_TOLERANCE`` everywhere, as ``examples/expected.json``'s are: the data tier's environment is not the one
    recorded, and its linear algebra may differ in the last bits. Everything else (the design, requests, names) is
    exact."""
    if record.get('schema') != REAL_DATA_SCHEMA:
        return [f'{directory}: the record is not {REAL_DATA_SCHEMA}']
    exact = (record['recorded_on']['platform'], record['recorded_on']['numpy']) == (here['platform'], here['numpy'])

    def same(got: float, want: float) -> bool:
        return got == want

    def host(got: float, want: float) -> bool:
        return math.isfinite(got) and abs(got - want) <= HOST_TOLERANCE

    def own(got: float, want: float) -> bool:
        return exact and got == want or not exact and abs(got - want) <= METRIC_TOLERANCE * abs(want)

    problems = _numbers(f'{directory}: design', _design_summary(design), record['design'], same)
    recorded = {case['name']: case for case in record['cases']}
    if sorted(recorded) != sorted(case['name'] for case in cases):
        problems.append(f'{directory}: cases {sorted(case["name"] for case in cases)} found, '
                        f'{sorted(recorded)} recorded')
    for case in cases:
        want = recorded.get(case['name'])
        if want is None:
            continue
        # A field recorded and not found, or found and not recorded, is a difference (the review of slice 12, L5).
        if set(case) != set(want):
            problems.append(f"{directory}: {case['name']}: fields {sorted(case)} found, {sorted(want)} recorded")
        for key in sorted(set(case) & set(want)):
            rule = host if key in ('nominal', 'xyz_mm') else own if key == 'outputs' else same
            problems += _numbers(f"{directory}: {case['name']}: {key}", case[key], want[key], rule)
    return problems


def run(root: Path, python: str, work: Path, *, record: bool = False, fixtures: Optional[bool] = None) -> list[str]:
    """The data tier: enables the examples for ``python`` on ``root`` in the data directory, runs the three groups on
    the three surfaces, and compares with (``record``: writes) each example's ``tests/expected-real-data.json``.
    The problems found are returned. Examples installed in ``python`` that are not their source are refused first:
    their results would be recorded or compared as the source's (the review of slice 12, L6)."""
    _data_dir()
    problems = stale(python)
    if problems:
        raise Failure(f'the examples installed in {python} are not their source in {EXAMPLES_DIRECTORY}; build and '
                      'install the wheels again:\n' + '\n'.join(problems))
    work.mkdir(parents=True, exist_ok=False)
    surfaces = Surfaces(work, root=root, compute=python)
    enable(surfaces.cli, python=python, root=str(root), environment=surfaces.environment)
    found = run_surfaces(surfaces, fixtures=FIXTURES.is_dir() if fixtures is None else fixtures)
    problems = disagreements(found)
    here = computing_platform(python)
    cases = observations(found['cli'])
    design = found['cli']['design']
    (work / 'found.json').write_text(dumps({'computed_on': here, 'cases': cases}) + '\n', encoding='utf-8')
    for directory, items in cases.items():
        path = EXAMPLES_DIRECTORY / directory / REAL_DATA
        if record:
            if problems:
                break
            path.write_text(dumps({'schema': REAL_DATA_SCHEMA, 'recorded_on': here,
                                   'design': _design_summary(design), 'cases': items}) + '\n', encoding='utf-8')
            print(f'wrote {path}')
        else:
            problems += compare(directory, json.loads(path.read_text(encoding='utf-8')), items, design, here)
    return problems


def installed(prefix: Path, wheels: Path, work: Path) -> list[str]:
    """The installed form: the wheels installed with the environment's own pip, enabled and checked by its
    ``eeglayoutlab``, and the three groups on its three surfaces (no checkout: the bvef cap is not read)."""
    _data_dir()
    work.mkdir(parents=True, exist_ok=False)
    python = str(prefix / 'bin/python')
    if Path(sys.executable).resolve() != Path(python).resolve():
        raise Failure(f'run this with {python}: the wheels are installed with its own pip')
    install(python, wheels_in(wheels).values())
    surfaces = Surfaces(work, prefix=prefix)
    enable(surfaces.cli, environment=surfaces.environment)
    check(surfaces.cli, environment=surfaces.environment)
    found = run_surfaces(surfaces, fixtures=False)
    (work / 'found.json').write_text(dumps(observations(found['cli'])) + '\n', encoding='utf-8')
    return disagreements(found)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    commands = parser.add_subparsers(dest='command', required=True)
    wheels = commands.add_parser('wheels', help='build the three wheels')
    wheels.add_argument('out', type=Path)
    wheels.add_argument('--offline', action='store_true')
    installing = commands.add_parser('install', help='install the wheels into an interpreter')
    installing.add_argument('--python', required=True)
    installing.add_argument('--wheels', type=Path, required=True)
    installing.add_argument('--enable', action='store_true')
    installing.add_argument('--root')
    installing.add_argument('--default-data-dir', action='store_true',
                            help="with --enable, enable in the default data directory (a CI runner's), not in "
                                 'EEGLAYOUTLAB_DATA_DIR')
    bundled = commands.add_parser('bundle', help='compare the web bundle with and without the examples')
    bundled.add_argument('--python', required=True)
    bundled.add_argument('--wheels', type=Path)
    form = commands.add_parser('installed', help='the installed form: install, enable, check and run them')
    form.add_argument('--prefix', type=Path, required=True)
    form.add_argument('--wheels', type=Path, required=True)
    form.add_argument('--work', type=Path, required=True)
    data = commands.add_parser('run', help='run them on a scientific root against their real-data records')
    data.add_argument('--root', type=Path, required=True)
    data.add_argument('--python', required=True)
    data.add_argument('--work', type=Path, required=True)
    data.add_argument('--record', action='store_true')
    arguments = parser.parse_args(argv)
    try:
        problems: list[str] = []
        if arguments.command == 'wheels':
            for path in build_wheels(arguments.out, offline=arguments.offline).values():
                print(path)
        elif arguments.command == 'install':
            if arguments.default_data_dir and not arguments.enable:
                parser.error('--default-data-dir goes with --enable')
            if arguments.enable:
                _enabling(arguments.default_data_dir)
            python = _interpreter(arguments.python)
            install(python, wheels_in(arguments.wheels).values())
            if arguments.enable:
                enable([sys.executable, '-m', 'eeglayoutlab.cli.main'], python=python, root=arguments.root)
        elif arguments.command == 'bundle':
            bundle(_interpreter(arguments.python), arguments.wheels)
        elif arguments.command == 'installed':
            problems = installed(arguments.prefix.absolute(), arguments.wheels.absolute(), arguments.work.absolute())
        else:
            problems = run(arguments.root.absolute(), _interpreter(arguments.python), arguments.work.absolute(),
                           record=arguments.record)
    except Failure as failure:
        print(f'FAIL: {failure}', file=sys.stderr)
        return 1
    if problems:
        print('FAIL:\n' + '\n'.join(problems), file=sys.stderr)
        return 1
    print('PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
