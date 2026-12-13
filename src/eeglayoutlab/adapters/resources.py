"""The files of the package that are neither code nor a data package (phase 4 plan, slice 13; decision F13).

The configurations the workers read and the model inputs that the web app also serves are package data of
``eeglayoutlab``, under ``eeglayoutlab/resources`` at the path the checkout gives each file (``configs/...``,
``webapp/public/...``): a resource's name is the checkout's file it copies. Since step 4 so are the rest of the files
the service reads without a checkout: the two runtime locks (``configs/runtime/``), the package index
(``data/manifest.json``, ``data/packages.json``) and the examples' inputs (``examples/``); no worker reads them. The
checkout keeps the files where the web app, the documents and the maintainer's scripts name them;
``python -m eeglayoutlab.adapters.resources --check`` (``--write`` copies) holds every copy equal to its file, as
``closures.json`` is held to the sources.

They are read where the code is, in the code tree C (``code_tree``): a root's ``src`` when it holds the package
(``src/eeglayoutlab/__init__.py``: a checkout's, and a test's planted tree, which a worker started on that root
imports), else the directory that holds this package (a checkout's ``src`` or ``site-packages``). Under the frozen
Node rules ``LAYOUT`` is the host's, which read each file at its path under the root.

A module that reads a resource declares it, as a module-level ``RESOURCES``: a tuple of names, each a string or a
module-level string constant (slice 13, step 3; design 0003, an extension's declared data files). The closure
manifest records each worker's declared files beside its modules (``workers.closure``), and a worker's code
identity names them ``eeglayoutlab/resources/<name>`` with their digests, so every key of a worker that reads a
resource changes with it. ``NAMES`` here is the catalogue of every resource, not a declaration.

Standard library only: the workers import it.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Optional, Sequence

__all__ = ['NAMES', 'DIRECTORY', 'code_tree', 'PackageLayout', 'LAYOUT', 'base', 'path', 'checkout', 'stale']

# Every resource of the package, by name. The locks, the index and the examples are step 4's (phase 4, slice 13).
NAMES = (
    'configs/conductivity_scenarios.json',
    'configs/ernie_fem_point_pilot.json',
    'configs/radius_capacity.json',
    'configs/runtime/manifest-linux-64.json',
    'configs/runtime/manifest.json',
    'configs/single_head_optimization.json',
    'data/manifest.json',
    'data/packages.json',
    'examples/01-standard64/standard64-labels.tsv',
    'examples/02-compact-search/search.json',
    'examples/03-cross-head/heads.json',
    'examples/04-eight-channel/search.json',
    'examples/README.md',
    'examples/expected.json',
    'webapp/public/data/ernie-mni-mapping.json',
    'webapp/public/data/ernie-scalp-mni.bin',
    'webapp/public/data/single_head_optimization.json',
    'webapp/public/models/ernie/scalp.bin',
    'webapp/public/models/ernie/source-roi-definition.json',
    'webapp/public/models/ernie/source-roi.json',
)
# The resources' directory under the code tree.
DIRECTORY = 'eeglayoutlab/resources'
# The directory that holds this package: the real path of the directory three above this file, as
# ``eeglayoutlab.workers`` finds the tree a worker imported, so that the two agree where an installer links each file
# of the package rather than copying it (phase 4, slice 13, review).
_PACKAGE_TREE = Path(os.path.realpath(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))


def holds_code(root: Any) -> bool:
    """Whether ``root`` holds the package in its ``src`` (``src/eeglayoutlab/__init__.py``): a checkout, the
    installed root until slice 13's step 4, a test's planted tree. ``None`` or ``''`` holds none."""
    return (root is not None and bool(str(root))
            and os.path.isfile(os.path.join(os.path.abspath(str(root)), 'src', 'eeglayoutlab', '__init__.py')))


def code_tree(root: Any = None) -> str:
    """The code tree C of ``root``: ``root/src`` when it holds the package's file ``eeglayoutlab/__init__.py``, else
    the directory that holds the imported ``eeglayoutlab``. ``root`` is a path, as given (not resolved through
    links), or ``None``."""
    return os.path.join(os.path.abspath(str(root)), 'src') if holds_code(root) else str(_PACKAGE_TREE)


class PackageLayout:
    """The service's rule: a resource is ``C/eeglayoutlab/resources/<name>``."""

    def base(self, root: Any = None) -> str:
        """The directory the resources are under, for the root ``root``."""
        return os.path.join(code_tree(root), DIRECTORY)

    def path(self, name: str, root: Any = None) -> str:
        """The file of the resource ``name`` (one of ``NAMES``)."""
        if name not in NAMES:
            raise ValueError(f'{name} is not a resource of eeglayoutlab')
        return os.path.join(self.base(root), name)


LAYOUT: Any = PackageLayout()


def base(root: Any = None) -> str:
    """``LAYOUT.base(root)``, read now: the comparisons with the Node host replace the layout."""
    return LAYOUT.base(root)


def path(name: str, root: Any = None) -> str:
    """``LAYOUT.path(name, root)``, read now."""
    return LAYOUT.path(name, root)


def checkout(tree: Path = _PACKAGE_TREE) -> Optional[Path]:
    """The checkout whose ``src`` is ``tree``, or ``None`` when ``tree`` is not a checkout's (an installation)."""
    candidate = Path(tree).parent
    if Path(tree).name == 'src' and (candidate / 'pyproject.toml').is_file():
        return candidate
    return None


def stale(tree: Path = _PACKAGE_TREE, repository: Optional[Path] = None) -> list[str]:
    """The resources whose copy under ``tree`` is missing or differs from the checkout's file, by name."""
    repository = repository or checkout(tree)
    if repository is None:
        raise ValueError(f'{tree} is not the src directory of a checkout')
    out = []
    for name in NAMES:
        copy, source = Path(tree) / DIRECTORY / name, Path(repository) / name
        if not copy.is_file() or copy.read_bytes() != source.read_bytes():
            out.append(name)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check or write the package's copies of the checkout's resources.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true', help='fail when a copy differs from its file')
    action.add_argument('--write', action='store_true', help='copy every file that differs')
    args = parser.parse_args(argv)
    repository = checkout()
    if repository is None:
        print(f'{_PACKAGE_TREE} is not the src directory of a checkout', file=sys.stderr)
        return 1
    differing = stale(_PACKAGE_TREE, repository)
    if args.check:
        for name in differing:
            print(f'{DIRECTORY}/{name} is not {name}; run: python -m eeglayoutlab.adapters.resources --write',
                  file=sys.stderr)
        return 1 if differing else 0
    for name in differing:
        target = _PACKAGE_TREE / DIRECTORY / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repository / name, target)
    print(f'{len(differing)} of {len(NAMES)} resources copied')
    return 0


if __name__ == '__main__':
    sys.exit(main())
