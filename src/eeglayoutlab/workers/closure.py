"""The code a worker runs: its import closure within this project (design 0003, section 1; phase 4 plan, slice 5).

The closure of a worker is every module of this project's packages that an import statement reaches from the
worker's module, at module level or inside a function or class, together with the packages above each of them (their
``__init__`` runs when a module below is imported). It is read from the sources, without importing anything: an
import that a request never triggers is in it too, so that no list of what "does not run" has to be kept by hand.
Modules of other distributions are not in it; they belong to the runtime.

``closures.json``, beside this file, records the closure of every worker. It is written at build time,

    python -m eeglayoutlab.workers.closure --write          (``--check`` compares and changes nothing)

and a test compares it with the sources, so a change of an import without a new manifest fails. At run time the
service and the workers read the manifest and hash the listed files; nothing parses sources then. The code
identity of a calculation is ``{module name: sha256 of the module's file}`` over its worker's closure (``digests``).

Only the standard library is used here: a worker may import this module, and the compute interpreter has nothing
else of the service.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys
from typing import Optional, Sequence

__all__ = ['PACKAGES', 'MANIFEST', 'SCHEMA', 'module_path', 'imported', 'closure', 'workers', 'compute', 'recorded',
           'modules', 'digests', 'main']

PACKAGES = ('compact_eeg', 'eeglayoutlab')
MANIFEST = 'closures.json'
SCHEMA = 'eeglayoutlab-worker-closures/1'
WORKERS = 'eeglayoutlab.workers'
# The directory that holds the packages (``R/src``), as the import path names it.
SOURCE = Path(__file__).parents[2]


def module_path(module: str) -> tuple[str, str]:
    """The two files a module can be, relative to the source directory: a package's ``__init__.py`` and a plain
    module's file."""
    base = module.replace('.', '/')
    return f'{base}/__init__.py', f'{base}.py'


def _file(source: Path, module: str) -> Optional[Path]:
    for relative in module_path(module):
        path = source / relative
        if path.is_file():
            return path
    return None


def _ours(module: str) -> bool:
    return module.split('.')[0] in PACKAGES


def imported(source: Path, module: str) -> list[str]:
    """The modules of this project that ``module`` imports, anywhere in its file: for ``import a.b`` the module
    ``a.b``; for ``from a import b`` the module ``a`` and, where ``a.b`` is a module, that too; relative imports
    against the module's package. Names that are not files under ``source`` (attributes, other distributions) are
    left out."""
    path = _file(source, module)
    if path is None:
        raise FileNotFoundError(f'{module} is not a module under {source}')
    package = module.split('.') if path.name == '__init__.py' else module.split('.')[:-1]
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'), str(path))):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level > len(package):
                raise ValueError(f'{path}:{node.lineno}: a relative import beyond the top-level package')
            base = package[:len(package) - node.level + 1] if node.level else []
            origin = '.'.join(base + ([node.module] if node.module else []))
            names = [origin, *(f'{origin}.{alias.name}' for alias in node.names if alias.name != '*')]
        for name in names:
            if name and _ours(name) and _file(source, name) is not None and name not in found:
                found.append(name)
    return found


def closure(source: Path, entry: str) -> tuple[str, ...]:
    """The import closure of ``entry`` under ``source``, sorted: ``entry``, what it and everything reached from it
    import (``imported``), and the packages above each of these."""
    reached: set[str] = set()
    pending = [entry]
    while pending:
        module = pending.pop()
        bits = module.split('.')
        for name in ('.'.join(bits[:count]) for count in range(1, len(bits) + 1)):
            if name not in reached:
                if _file(source, name) is None:
                    raise FileNotFoundError(f'{name} is not a module under {source}')
                reached.add(name)
                pending.extend(imported(source, name))
    return tuple(sorted(reached))


def workers(source: Path) -> list[str]:
    """The worker names: the modules of ``eeglayoutlab.workers`` that can be started (they hold an
    ``if __name__ == '__main__':`` block), without this one."""
    names = []
    for path in sorted((source / WORKERS.replace('.', '/')).glob('*.py')):
        if path.stem in ('__init__', Path(__file__).stem):
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'), str(path))
        if any(isinstance(node, ast.If) and ast.unparse(node.test) in ("__name__ == '__main__'", '__name__ == "__main__"')
               for node in tree.body):
            names.append(path.stem)
    return names


def compute(source: Path = SOURCE) -> dict:
    """The manifest of the sources under ``source``."""
    return {'schema': SCHEMA, 'workers': {name: list(closure(source, f'{WORKERS}.{name}')) for name in workers(source)}}


def _serialized(manifest: dict) -> str:
    return json.dumps(manifest, indent=1) + '\n'


def recorded(source: Path = SOURCE) -> dict:
    """The manifest recorded beside this module under ``source``."""
    path = source / WORKERS.replace('.', '/') / MANIFEST
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(manifest, dict) or manifest.get('schema') != SCHEMA or not isinstance(manifest.get('workers'), dict):
        raise ValueError(f'{path} is not a manifest of worker closures ({SCHEMA})')
    return manifest


def modules(worker: str, source: Path = SOURCE) -> tuple[str, ...]:
    """The recorded closure of ``worker``: module names, sorted."""
    listed = recorded(source)['workers'].get(worker)
    if not isinstance(listed, list) or not all(isinstance(name, str) for name in listed):
        raise ValueError(f'the manifest of worker closures has no worker {worker!r}')
    return tuple(listed)


def digests(worker: str, source: Path = SOURCE) -> dict[str, str]:
    """``{module name: sha256}`` of the files of ``worker``'s recorded closure under ``source``, in the manifest's
    order (sorted by name). A listed module without a file raises ``FileNotFoundError``."""
    out = {}
    for module in modules(worker, source):
        path = _file(source, module)
        if path is None:
            raise FileNotFoundError(f'{module} of the closure of {worker} is not a module under {source}')
        out[module] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='Write or check the manifest of the workers\' import closures.')
    parser.add_argument('--source', type=Path, default=SOURCE, help='the directory that holds the packages')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--write', action='store_true', help=f'write {MANIFEST}')
    action.add_argument('--check', action='store_true', help='fail when the manifest is not the sources\' closure')
    args = parser.parse_args(argv)
    path = args.source / WORKERS.replace('.', '/') / MANIFEST
    manifest = compute(args.source)
    if args.write:
        path.write_text(_serialized(manifest), encoding='utf-8')
        print(f'wrote {path} ({len(manifest["workers"])} workers)')
        return 0
    if not path.is_file() or path.read_text(encoding='utf-8') != _serialized(manifest):
        print(f'{path} is not the closure of the sources; run: python -m eeglayoutlab.workers.closure --write',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
