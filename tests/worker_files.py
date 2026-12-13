"""A worker in a test's scientific root, where the service starts it (phase 4 plan, slice 3).

The service names a worker by its file relative to the root (``jobs.design.WORKER_SCRIPT`` and the like) and
``jobs.launch`` starts a file under ``src/`` as its module, with ``R/src`` first on the import path. A stand-in must
therefore be a module of a package: ``plant`` writes the file and the ``__init__.py`` of each package above it, so
that the stand-in and not the real worker is what ``python -m eeglayoutlab.workers.<name>`` finds. Under
``frozen_node_rules`` the same names are the Node host's scripts, and ``plant`` writes the file alone, as the roots of
the recorded comparisons have it.

Read a worker's name when it is used (``design.WORKER_SCRIPT``, not a name imported from the module): the rules a
test runs under decide it.

A root whose ``src`` holds the workers is its own code tree, where the package's resources are read (slice 13,
``adapters.resources``): ``plant`` and ``code_tree`` make that tree's ``eeglayoutlab/resources`` a link to the root
itself (``resources_link``), so the configurations and model inputs a test plants at the checkout's paths are the
root's resources, as the Node host read them there.

The code a key hashes is the workers' import closures, which a root records in ``closures.json`` beside its workers
(phase 4 plan, slice 5), with the resources their modules declare (slice 13, step 3). ``code_tree`` gives a test
root this checkout's manifest, a stand-in file for every module it names and one for every declared resource the
root does not hold; under ``frozen_node_rules`` a root holds the files of the Node host's lists instead, and no
manifest.
"""
from __future__ import annotations

from pathlib import Path
import shutil
from typing import Union

from eeglayoutlab.adapters import resources
from eeglayoutlab.jobs import launch
from eeglayoutlab.workers import closure

__all__ = ['plant', 'packages', 'resources_link', 'command', 'code_tree', 'declared', 'resource_paths', 'closure_paths']


def plant(root: Union[str, Path], script: str, text: Union[str, bytes]) -> Path:
    """Write ``text`` as the worker ``script`` of ``root``; returns the file."""
    path = Path(root) / script
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding='utf-8')
    packages(root, script)
    return path


def packages(root: Union[str, Path], script: str) -> None:
    """For a worker module (a file under ``launch.WORKERS``), the ``__init__.py`` of ``eeglayoutlab`` and of
    ``eeglayoutlab.workers`` under ``root/src``, empty, where there is none; for a resource written at the checkout's
    path under the service's rules, ``resources_link``. Nothing for any other file: a root's ``src/compact_eeg`` holds
    exactly the files a test gives it, since its listing enters Node's code identity."""
    if script in resources.NAMES and isinstance(resources.LAYOUT, resources.PackageLayout):
        resources_link(root)
        return
    if not script.startswith(launch.WORKERS):
        return
    package = (Path(root) / script).parent
    while package != Path(root) / launch.SOURCE:
        marker = package / '__init__.py'
        if not marker.exists():
            marker.write_text('', encoding='utf-8')
        package = package.parent
    resources_link(root)


def resources_link(root: Union[str, Path]) -> Path:
    """Makes ``root`` its own code tree's resources: ``root/src/eeglayoutlab/resources`` a link to ``root``
    (``../..``) and an empty ``src/eeglayoutlab/__init__.py``, each where there is nothing yet, so the files the test
    plants at the checkout's paths are what the service and a worker read. Returns ``root``."""
    if not isinstance(resources.LAYOUT, resources.PackageLayout):  # the Node host read them under the root
        return Path(root)
    package = Path(root) / launch.SOURCE / 'eeglayoutlab'
    package.mkdir(parents=True, exist_ok=True)
    if not (package / '__init__.py').exists():
        (package / '__init__.py').write_text('', encoding='utf-8')
    link = package / 'resources'
    if not link.exists() and not link.is_symlink():
        link.symlink_to('../..', target_is_directory=True)
    return Path(root)


def command(root: Union[str, Path], script: str, *arguments: str) -> list[str]:
    """What follows the interpreter when the service starts ``script`` unbuffered: ``['-u', '-m', <module>, ...]``
    for a module, ``['-u', '<root>/<script>', ...]`` for a script."""
    return ['-u', *launch.target(str(root), script), *arguments]


REPOSITORY = Path(__file__).resolve().parents[1]


def declared(*workers: str) -> tuple[str, ...]:
    """The resources the real closures of ``workers`` declare (all workers when none is named), by name, sorted."""
    source = REPOSITORY / launch.SOURCE
    names = workers or tuple(closure.recorded(source)['workers'])
    return tuple(sorted({name for worker in names for name in closure.resources(worker, source)}))


def resource_paths(*workers: str) -> dict[str, str]:
    """``{name: root-relative file}`` of the resources the real closures of ``workers`` declare (all workers when none
    is named), as a key names them after the modules (``eeglayoutlab/resources/<name>``) and as a root that is its
    own code tree holds them (``src/eeglayoutlab/resources/<name>``, which ``resources_link`` makes the root's file
    ``<name>``)."""
    return {f'{closure.RESOURCES_DIRECTORY}/{name}': f'{launch.SOURCE}/{closure.RESOURCES_DIRECTORY}/{name}'
            for name in declared(*workers)}


def closure_paths(*workers: str) -> dict[str, str]:
    """``{module name: root-relative file}`` of the real import closures of ``workers`` (all of them when none is
    named), as this checkout's manifest and tree have them."""
    source = REPOSITORY / launch.SOURCE
    names = workers or tuple(closure.recorded(source)['workers'])
    out = {}
    for module in sorted({module for worker in names for module in closure.modules(worker, source)}):
        package, plain = closure.module_path(module)
        out[module] = f'{launch.SOURCE}/{package if (source / package).is_file() else plain}'
    return out


def code_tree(root: Union[str, Path]) -> dict[str, str]:
    """The code of a test root under the service's own rules: this checkout's manifest of worker closures, a
    stand-in file for every module it names that the root does not hold yet (a comment naming the module, so a
    package's ``__init__.py`` can be imported by a worker started on the root), and one for every resource the
    closures declare that the root does not hold (a line naming it, at the checkout's path under the root, which is
    the root's own resources: ``resources_link``). Files that exist are left as they are: a stand-in worker or
    resource planted before or after is not overwritten. Returns ``closure_paths()``."""
    root = Path(root)
    manifest = root / launch.WORKERS / closure.MANIFEST
    manifest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPOSITORY / launch.WORKERS / closure.MANIFEST, manifest)
    paths = closure_paths()
    for module, relative in paths.items():
        target = root / relative
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f'# {module}\n', encoding='utf-8')
    resources_link(root)
    for name in declared() if isinstance(resources.LAYOUT, resources.PackageLayout) else ():
        target = root / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f'# {name}\n', encoding='utf-8')
    return paths
