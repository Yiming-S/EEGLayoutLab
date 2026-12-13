"""The scientific root and the interpreter strings, as Node's ``runtime/config.mjs`` and ``host/config.mjs`` choose
them in a checkout, and as design 0002 chooses them in the installed form.

Both strings enter request keys: the root through ``identity.python`` and library provenance, the
interpreter as ``identity.python`` itself. So in a checkout they follow Node's spelling rules exactly (design 0001,
phase 2):

- the default root is the real path of the checkout that holds this package, as Node's comes from
  ``import.meta.url``: Node resolves its main module with ``fs.realpathSync``, which resolves link targets
  lexically (``nodefs.realpath_sync``), not as ``os.path.realpath`` does;
- an explicit root (``--root`` or ``EEG_REPOSITORY_ROOT``) must be absolute and is only normalized, never
  resolved through symbolic links;
- the native workflows (design evaluation, electrode editor, reception v2) use the managed interpreter when
  the checkout has one, whatever ``python`` or ``EEG_COMPUTE_PYTHON`` say; the service's own
  ``sys.executable`` never enters an identity.

The installed form (design 0002, decision U17 of the phase 3 plan) has no Node counterpart. The package lies in
``P/lib/pythonX.Y/site-packages`` of a conda prefix P (``sys.prefix``) and R in ``P/share/eeglayoutlab/root``:

- the default root is a checkout's when the package is in one, else the real path of the installed root when it
  holds ``src/eeglayoutlab/workers`` (``SCIENCE_MARKER``; ``src/compact_eeg`` until phase 4);
- the worker interpreter is ``<real path of P>/bin/python`` after a managed runtime and before ``python3``, only
  when the package is not in a checkout and R is the installed root. A checkout's strings never change;
- the records of 0.x (``legacy_root``), the built interface (``interface_dir``) and the documentation site
  (``docs_dir``) have places of their own in the installed form (phase 4, slice 13, step 4).

The functions take ``prefix`` (default ``sys.prefix``) and ``package_file`` (default this module) so that both
forms can be tested in one process.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Mapping, Optional

from ..schemas import jsjson
from . import nodefs, nodepath

__all__ = [
    'NATIVE_RUNTIME_RELATIVE', 'TABLE_RUNTIME_RELATIVE', 'INSTALLED_ROOT_RELATIVE', 'INSTALLED_WEB_RELATIVE',
    'INSTALLED_DOCS_RELATIVE', 'RuntimeConfig', 'checkout_root', 'installed_root', 'installed_form',
    'installed_environment', 'environment_python', 'default_repository_root', 'repository_root', 'legacy_root',
    'interface_dir', 'docs_dir', 'native_python_path', 'table_python_path', 'managed_python', 'runtime_config',
    'unwritable_root',
]

NATIVE_RUNTIME_RELATIVE = '.runtime/simnibs-4.6.0'
# Linux runtime without SimNIBS (configs/runtime/manifest-linux-64.json): new coordinates come from published
# scalp-node tables; it cannot solve FEM.
TABLE_RUNTIME_RELATIVE = '.runtime/compute-linux-64'
# R of the installed form, relative to the prefix (design 0002, layout). Since phase 4, slice 13 it is also where
# 0.x left its records (``legacy_root``).
INSTALLED_ROOT_RELATIVE = 'share/eeglayoutlab/root'
# The built interface and the documentation site of the installed form, relative to the prefix (phase 4, slice 13,
# step 4; answer c): ``interface_dir`` and ``docs_dir``.
INSTALLED_WEB_RELATIVE = 'share/eeglayoutlab/web'
INSTALLED_DOCS_RELATIVE = 'share/eeglayoutlab/docs'
# Where 0.x kept its records below its root (``jobs.records.LEGACY_RECORD_DIRECTORIES``).
LEGACY_RECORDS_RELATIVE = 'results/v2'
# What a tree holds when it is a scientific root: the workers, which a calculation starts from R/src.
SCIENCE_MARKER = 'src/eeglayoutlab/workers'


def checkout_root(package_file: Optional[str] = None) -> Optional[str]:
    """The real path of the checkout that contains this package, or ``None`` outside a checkout."""
    checkout = Path(nodefs.realpath_sync(nodepath.resolve(package_file or __file__))).parents[3]
    if (checkout / 'pyproject.toml').is_file() and (checkout / SCIENCE_MARKER).is_dir():
        return str(checkout)
    return None


def installed_root(prefix: Optional[str] = None) -> Optional[str]:
    """The real path of ``P/share/eeglayoutlab/root`` when it holds ``src/eeglayoutlab/workers``, else ``None``."""
    selected = prefix or sys.prefix
    if not selected:
        return None
    candidate = nodepath.join(nodepath.resolve(selected), INSTALLED_ROOT_RELATIVE)
    if not os.path.isdir(nodepath.join(candidate, SCIENCE_MARKER)):
        return None
    try:
        return nodefs.realpath_sync(candidate)
    except (OSError, TypeError):
        return None


def installed_form(root: str, prefix: Optional[str] = None, package_file: Optional[str] = None) -> bool:
    """Whether the package is installed, not in a checkout, and ``root`` is the installed root (U17). The root is
    compared by its real path, so a spelling through a link is the same root."""
    if checkout_root(package_file) is not None:
        return False
    installed = installed_root(prefix)
    if installed is None:
        return False
    try:
        return nodefs.realpath_sync(nodepath.resolve(root)) == installed
    except (OSError, TypeError):
        return False


def installed_environment(root: str, prefix: Optional[str] = None,
                          package_file: Optional[str] = None) -> Optional[str]:
    """The real path of P when in the installed form for ``root`` (U17), else ``None``."""
    if not installed_form(root, prefix, package_file):
        return None
    try:
        return nodefs.realpath_sync(nodepath.resolve(prefix or sys.prefix))
    except (OSError, TypeError):
        return None


def environment_python(prefix: Optional[str] = None) -> Optional[str]:
    """``<real path of P>/bin/python`` when it exists (following links, as ``existsSync`` does), else ``None``."""
    selected = prefix or sys.prefix
    try:
        python = nodepath.join(nodefs.realpath_sync(nodepath.resolve(selected)), 'bin/python')
    except (OSError, TypeError):
        return None
    return python if os.path.exists(python) else None


def default_repository_root(prefix: Optional[str] = None, package_file: Optional[str] = None) -> Optional[str]:
    """The checkout that contains this package, else the installed root, else ``None``."""
    return checkout_root(package_file) or installed_root(prefix)


def repository_root(explicit: Optional[str] = None, env: Mapping[str, str] = os.environ,
                    prefix: Optional[str] = None, package_file: Optional[str] = None) -> str:
    """``hostConfig``'s root: ``explicit || EEG_REPOSITORY_ROOT`` (absolute), else ``default_repository_root``."""
    selected = explicit or env.get('EEG_REPOSITORY_ROOT') or ''
    if selected and not nodepath.is_absolute(selected):
        raise ValueError('EEG_REPOSITORY_ROOT must be absolute.')
    if not selected:
        selected = default_repository_root(prefix, package_file) or ''
        if not selected:
            raise ValueError('A repository root is required.')
    root = nodepath.resolve(selected)
    if not os.path.exists(root):
        raise ValueError('The scientific repository root does not exist.')
    return root


def legacy_root(root: str, prefix: Optional[str] = None, package_file: Optional[str] = None) -> Optional[str]:
    """The folder whose ``results/v2`` holds the records 0.x left for the root ``root`` (phase 4, slice 13, step 4):
    ``root`` itself unless in the installed form, where 0.x left them in ``P/share/eeglayoutlab/root``: the real path
    of that folder while its ``results/v2`` is a directory, else ``None`` (there are none). The library, the bundle,
    reception, doctor and the 0.x import read there (``jobs.records.legacy_store``), and only ``results/v2`` and the
    Node host's queue directory, never data composed beside them.

    Until step 4's switch the installed root is that folder, so nothing changes; after it the root of the installed
    form is the package's resources, and this is where the records of 0.x are still found."""
    if not installed_form(root, prefix, package_file):
        return root
    try:
        folder = nodefs.realpath_sync(nodepath.join(nodepath.resolve(prefix or sys.prefix), INSTALLED_ROOT_RELATIVE))
    except (OSError, TypeError):
        return None
    return folder if os.path.isdir(nodepath.join(folder, LEGACY_RECORDS_RELATIVE)) else None


def _shared(root: str, relative: str, in_root: str, prefix: Optional[str], package_file: Optional[str]) -> str:
    """``<real path of P>/<relative>`` in the installed form, else ``R/<in_root>``.

    Until step 4's switch (phase 4, slice 13, part e) the recipe still installs the interface and the documentation
    in the root's copy, ``P/share/eeglayoutlab/root``, so the installed form falls back to ``R/<in_root>`` while
    ``P/<relative>`` is not a directory. The switch removes the fallback."""
    environment = installed_environment(root, prefix, package_file)
    if environment is not None:
        shared = nodepath.join(environment, relative)
        if os.path.isdir(shared):
            return shared
    return nodepath.join(root, in_root)


def interface_dir(root: str, prefix: Optional[str] = None, package_file: Optional[str] = None) -> str:
    """The built interface ``serve`` serves when ``--static`` names none: ``R/webapp/dist/client``, which
    ``npm run build`` writes, unless in the installed form, where it is ``<real path of P>/share/eeglayoutlab/web``
    (phase 4, slice 13, step 4; answer c)."""
    return _shared(root, INSTALLED_WEB_RELATIVE, 'webapp/dist/client', prefix, package_file)


def docs_dir(root: str, prefix: Optional[str] = None, package_file: Optional[str] = None) -> str:
    """The documentation site ``serve`` serves under ``/docs/`` when ``--docs`` names none: ``R/site``, which
    ``mkdocs build`` writes, unless in the installed form, where it is ``<real path of P>/share/eeglayoutlab/docs``
    (phase 4, slice 13, step 4; answer c)."""
    return _shared(root, INSTALLED_DOCS_RELATIVE, 'site', prefix, package_file)


def native_python_path(root: str) -> str:
    """``nativePythonPath(root)``."""
    return nodepath.join(root, NATIVE_RUNTIME_RELATIVE, 'bin/python')


def table_python_path(root: str) -> str:
    """``tablePythonPath(root)``."""
    return nodepath.join(root, TABLE_RUNTIME_RELATIVE, 'bin/python')


def managed_python(root: str) -> Optional[str]:
    """The SimNIBS runtime's interpreter, else the Linux table runtime's, else ``None``.

    ``existsSync`` follows symbolic links, as ``os.path.exists`` does: a dangling link is absent.
    """
    native, table = native_python_path(root), table_python_path(root)
    if os.path.exists(native):
        return native
    if os.path.exists(table):
        return table
    return None


def _installed_python(root: str, prefix: Optional[str], package_file: Optional[str]) -> Optional[str]:
    return environment_python(prefix) if installed_form(root, prefix, package_file) else None


@dataclass(frozen=True)
class RuntimeConfig:
    """``runtimeConfig(...)`` without the queue directory, which the workspace replaces."""

    repository_root: str
    python: str
    """``computePython``: the radius worker's interpreter and the one its fingerprint describes."""
    native_python: str
    """The interpreter of the native workflows, and ``identity.python`` of design and editor keys."""


def runtime_config(repository_root: str, python: Optional[str] = None, env: Mapping[str, str] = os.environ,
                   prefix: Optional[str] = None, package_file: Optional[str] = None) -> RuntimeConfig:
    """``runtimeConfig({repositoryRoot, python, env})``: ``python || EEG_COMPUTE_PYTHON || managed || 'python3'``,
    with the environment's interpreter before ``'python3'`` in the installed form.

    The ``or`` chain follows JavaScript's ``||``: an empty string falls through, like an absent value. The
    installed form is looked at only when everything before it is empty.
    """
    if not isinstance(repository_root, str) or not jsjson.js_trim(repository_root):
        raise ValueError('A repository root is required.')
    root = nodepath.resolve(repository_root)
    managed = managed_python(root)
    compute = (python or env.get('EEG_COMPUTE_PYTHON') or managed or _installed_python(root, prefix, package_file)
               or 'python3')
    return RuntimeConfig(repository_root=root, python=compute,
                         native_python=managed if managed is not None else compute)


def _writable(path: str) -> bool:
    effective = os.access in os.supports_effective_ids
    return os.access(path, os.W_OK | os.X_OK, effective_ids=effective)


def unwritable_root(root: str, prefix: Optional[str] = None, package_file: Optional[str] = None) -> Optional[str]:
    """Why the files of data packages cannot be placed under ``root`` (``eeglayoutlab data compose``), or ``None``:
    R must be writable, and so must the deepest of ``results/v2`` and ``results`` that exists. Nothing is written to
    find out, and the superuser passes every check. Since phase 4, slice 11 nothing else writes under R: the service
    keeps its records and caches in the data directory (``unwritable_data_dir``), so a read-only installation runs."""
    candidates = [root]
    for relative in ('results/v2', 'results'):
        path = nodepath.join(root, relative)
        if os.path.isdir(path):
            candidates.append(path)
            break
    blocked = next((path for path in candidates if not _writable(path)), None)
    if blocked is None:
        return None
    if installed_form(root, prefix, package_file):
        return (f'{blocked} is not writable. The installed application reads its data packages in the data '
                'directory, so nothing needs to be placed in the environment.')
    return (f'{blocked} is not writable. compose places the files of data packages under the scientific root; use '
            'a root you can write (--root).')


def unwritable_data_dir(data_dir: Optional[str] = None, names: tuple[str, ...] = ('results', 'cache')) -> Optional[str]:
    """Why the service cannot keep its records and caches in the data directory (``data_dir``, else
    ``data.store.data_dir()``, which honours ``EEGLAYOUTLAB_DATA_DIR``), or ``None`` (phase 4, slice 11). Each of
    ``results`` and ``cache`` under it is made on the first write, so each, or else the deepest of its parents that
    exists, must be a writable directory; ``quickstart``, which installs packages there too, adds ``packages``.
    Nothing is written to find out, and the superuser passes every check."""
    from ..data.store import data_dir as default_data_dir

    base = nodepath.resolve(os.path.expanduser(data_dir) if data_dir else str(default_data_dir()))
    for name in names:
        path = nodepath.join(base, name)
        while not os.path.isdir(path):
            if os.path.lexists(path):
                return (f'{path} is not a directory. The service keeps its data packages, records and caches in the '
                        f'data directory ({base}); set EEGLAYOUTLAB_DATA_DIR to a directory you can write.')
            parent = nodepath.dirname(path)
            if parent == path:
                break
            path = parent
        if not _writable(path):
            return (f'{path} is not writable. The service keeps its data packages, records and caches in the data '
                    f'directory ({base}); set EEGLAYOUTLAB_DATA_DIR to a directory you can write.')
    return None
