"""The runtime of a calculation, as its key names it: the platform, and the numerical distributions by version and
build (phase 4 plan, slice 10; design 0003, sections 3 and 4). The standard library only.

``identity(fem)`` is the member ``runtime`` of an identity::

    {"platform": "osx-arm64", "distributions": {"numpy": "2.3.0 py311h4379d9d_0", "python": "3.11.14 h18782d2_3_cpython", ...}}

- ``platform`` is the conda name of the machine: results are reused only where they were computed (0003, decision 1).
- ``distributions`` names, of ``DISTRIBUTIONS`` (and of ``FEM_DISTRIBUTIONS`` for a calculation that can solve
  FEM), those the running interpreter has, sorted by name, each ``"<version> <build>"``:

  - from the conda record of the prefix (``conda-meta/<name>-<version>-<build>.json``: its ``version`` and
    ``build``), when there is one; a virtual environment is read with the prefix it stands on (``sys.base_prefix``);
  - else from the distribution's metadata: its version and the tag of its ``WHEEL`` (``Tag:`` lines, joined by
    ``.``), or ``pip`` where there is no ``WHEEL``;
  - a distribution installed from a directory (``direct_url.json`` with ``dir_info``, editable or not) has the
    digest of the files its ``RECORD`` lists in place of a build: ``"<version> files:<sha256>"``. One installed
    from a wheel file (``archive_info``) is an ordinary distribution.

  ``python`` is the interpreter: its conda record, else ``"<version> <implementation>"``.

No path is in the answer: the same distributions under another prefix are the same runtime. Nothing is imported
but the standard library, so reading the runtime loads no numerical library and starts no thread.

A worker calls ``identity``. The service does not import this module (it is code of the keys): it runs the file
under the interpreter that computes, ``python -I runtime_identity.py [--fem]``, and reads one JSON line
``{"runtime": ..., "watch": [...]}``; ``watch`` are the directories whose change means the answer may have
changed (the conda records and the site directories), which the service stats before it reuses an answer.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys

__all__ = ['DISTRIBUTIONS', 'FEM_DISTRIBUTIONS', 'CONDA_NAMES', 'conda_platform', 'identity', 'watched', 'main']

# The distributions a number can depend on: the numerical packages the science imports, the BLAS and LAPACK, the
# OpenMP runtime, and the interpreter.
DISTRIBUTIONS = ('python', 'numpy', 'scipy', 'numba', 'llvmlite', 'nibabel', 'cortech', 'matplotlib',
                 'threadpoolctl', 'libblas', 'libcblas', 'liblapack', 'libopenblas', 'mkl', 'blis', 'llvm-openmp',
                 'libgomp')
# Added for the calculations that can solve FEM.
FEM_DISTRIBUTIONS = ('simnibs', 'mumps-seq', 'mumps-mpi', 'python-mumps', 'libscotch')
# A distribution whose conda record has another name.
CONDA_NAMES = {'matplotlib': ('matplotlib', 'matplotlib-base')}
_SYSTEMS = {'Darwin': 'osx', 'Linux': 'linux', 'Windows': 'win'}
_MACHINES = {'x86_64': '64', 'amd64': '64', 'arm64': 'arm64', 'aarch64': 'aarch64', 'ppc64le': 'ppc64le'}


def conda_platform(system: str = '', machine: str = '') -> str:
    """The conda name of a platform (``osx-arm64``, ``linux-64``, ``linux-aarch64``, ``win-64``); an unknown system
    or machine is written as it is, in lower case."""
    system, machine = system or platform.system(), (machine or platform.machine())
    name = _SYSTEMS.get(system, system.lower())
    arch = _MACHINES.get(machine.lower(), machine.lower())
    if name == 'osx' and arch == 'aarch64':
        arch = 'arm64'
    if name == 'linux' and arch == 'arm64':
        arch = 'aarch64'
    return f'{name}-{arch}'


def _prefixes() -> list[str]:
    """The prefix of the interpreter and, for a virtual environment, the prefix it stands on."""
    found = []
    for prefix in (sys.prefix, sys.base_prefix):
        real = os.path.realpath(prefix)
        if real not in found:
            found.append(real)
    return found


def _conda_records(prefixes: list[str]) -> dict[str, str]:
    """``{name: "version build"}`` of every conda record of ``prefixes``; a name in an earlier prefix stands."""
    records: dict[str, str] = {}
    for prefix in prefixes:
        directory = os.path.join(prefix, 'conda-meta')
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            continue
        for filename in names:
            if not filename.endswith('.json'):
                continue
            try:
                with open(os.path.join(directory, filename), encoding='utf-8') as stream:
                    record = json.load(stream)
            except (OSError, ValueError):
                continue
            name, version, build = (record.get(key) if isinstance(record, dict) else None
                                    for key in ('name', 'version', 'build'))
            if isinstance(name, str) and isinstance(version, str) and isinstance(build, str):
                records.setdefault(name, f'{version} {build}')
    return records


def _site_directories() -> list[str]:
    found = []
    for path in sys.path:
        if path and os.path.isdir(path) and os.path.basename(path) in ('site-packages', 'dist-packages'):
            real = os.path.realpath(path)
            if real not in found:
                found.append(real)
    return found


def _normalized(name: str) -> str:
    return name.lower().replace('_', '-').replace('.', '-')


def _metadata(sites: list[str]) -> dict[str, str]:
    """``{normalized name: "version build"}`` of every distribution with a ``*.dist-info`` in ``sites``; the first
    found stands, as the import system finds it."""
    found: dict[str, str] = {}
    for site in sites:
        try:
            entries = sorted(os.listdir(site))
        except OSError:
            continue
        for entry in entries:
            if not entry.endswith('.dist-info'):
                continue
            directory = os.path.join(site, entry)
            fields = _fields(os.path.join(directory, 'METADATA'))
            name, version = fields.get('Name'), fields.get('Version')
            if not name or not version:
                continue
            found.setdefault(_normalized(name[0]), f'{version[0]} {_build(site, directory)}')
    return found


def _fields(path: str) -> dict[str, list[str]]:
    """The header fields of a metadata file, up to its first empty line."""
    fields: dict[str, list[str]] = {}
    try:
        with open(path, encoding='utf-8', errors='replace') as stream:
            for line in stream:
                if not line.strip():
                    break
                key, separator, value = line.partition(':')
                if separator and not key.startswith((' ', '\t')):
                    fields.setdefault(key.strip(), []).append(value.strip())
    except OSError:
        pass
    return fields


def _build(site: str, directory: str) -> str:
    """What stands for a build of a distribution without a conda record: the digest of its files when it was
    installed from a directory, else its wheel tag, else ``pip``."""
    try:
        with open(os.path.join(directory, 'direct_url.json'), encoding='utf-8') as stream:
            direct = json.load(stream)
    except (OSError, ValueError):
        direct = None
    if isinstance(direct, dict) and 'dir_info' in direct:
        return 'files:' + _files_digest(site, directory, direct)
    tags = _fields(os.path.join(directory, 'WHEEL')).get('Tag')
    return '.'.join(tags) if tags else 'pip'


def _files_digest(site: str, directory: str, direct: dict) -> str:
    """The SHA-256 of the lines ``<sha256> <path>`` of the files a distribution's ``RECORD`` lists, as they are
    now; an editable distribution, whose files are where it was installed from, has those of that directory."""
    lines = []
    paths: list[tuple[str, str]] = []
    try:
        with open(os.path.join(directory, 'RECORD'), encoding='utf-8', errors='replace') as stream:
            for line in stream:
                relative = line.rsplit(',', 2)[0].strip()
                if relative and not relative.endswith(('.pyc', 'RECORD')):
                    paths.append((relative, os.path.join(site, relative)))
    except OSError:
        pass
    url = direct.get('url') if isinstance(direct.get('url'), str) else ''
    if isinstance(direct.get('dir_info'), dict) and direct['dir_info'].get('editable') and url.startswith('file://'):
        source = url[len('file://'):]
        for base, _directories, names in sorted(os.walk(source)):
            if any(part.startswith('.') or part in ('__pycache__', 'node_modules') for part in
                   os.path.relpath(base, source).split(os.sep) if part != '.'):
                continue
            for name in sorted(names):
                if name.endswith('.py'):
                    full = os.path.join(base, name)
                    paths.append((os.path.relpath(full, source).replace(os.sep, '/'), full))
    for relative, full in sorted(set(paths)):
        try:
            with open(full, 'rb') as stream:
                lines.append(f'{hashlib.sha256(stream.read()).hexdigest()} {relative}\n')
        except OSError:
            lines.append(f'missing {relative}\n')
    return hashlib.sha256(''.join(lines).encode('utf-8')).hexdigest()


def identity(fem: bool = False) -> dict:
    """The member ``runtime`` of an identity for the running interpreter (the module's text)."""
    prefixes, sites = _prefixes(), _site_directories()
    records, metadata = _conda_records(prefixes), _metadata(sites)
    distributions: dict[str, str] = {}
    for name in (*DISTRIBUTIONS, *(FEM_DISTRIBUTIONS if fem else ())):
        value = next((records[conda] for conda in CONDA_NAMES.get(name, (name,)) if conda in records), None)
        if value is None:
            value = metadata.get(_normalized(name))
        if value is None and name == 'python':
            value = f'{platform.python_version()} {platform.python_implementation().lower()}'
        if value is not None:
            distributions[name] = value
    return {'platform': conda_platform(), 'distributions': {name: distributions[name] for name in sorted(distributions)}}


def watched() -> list[str]:
    """The directories whose change can change ``identity``: the conda records and the site directories."""
    return [*(os.path.join(prefix, 'conda-meta') for prefix in _prefixes()), *_site_directories()]


def main(argv: list[str]) -> int:
    print(json.dumps({'runtime': identity('--fem' in argv), 'watch': watched()}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
