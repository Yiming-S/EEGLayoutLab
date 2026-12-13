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

The data files a worker reads with its code are in its code identity too (phase 4 plan, slice 13, step 3; design
0003, an extension's declared data files). A module that reads a resource of the package (``adapters.resources``)
declares it as a module-level ``RESOURCES`` (``declared``), and the manifest records, beside each worker's modules,
the resources its closure declares (``resources``). ``files`` and ``digests`` name each as
``eeglayoutlab/resources/<name>``, its file under the source directory, after the modules.

Only the standard library is used here: a worker may import this module, and the compute interpreter has nothing
else of the service.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import shutil
import sys
from typing import Optional, Sequence

__all__ = ['PACKAGES', 'MANIFEST', 'SCHEMA', 'DECLARATION', 'RESOURCES_DIRECTORY', 'module_path', 'imported',
           'declared', 'closure', 'workers', 'compute', 'recorded', 'modules', 'resources', 'files', 'digests', 'main']

PACKAGES = ('eeglayoutlab',)
MANIFEST = 'closures.json'
SCHEMA = 'eeglayoutlab-worker-closures/2'
# The module-level name a module declares the resources it reads by, and where they are under the source directory
# (``adapters.resources.DIRECTORY``, which a test holds equal).
DECLARATION = 'RESOURCES'
RESOURCES_DIRECTORY = 'eeglayoutlab/resources'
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


def _by_name(call: ast.Call) -> bool:
    """A call of ``importlib.import_module`` or ``__import__``, however it is reached."""
    function = call.func
    name = function.id if isinstance(function, ast.Name) else getattr(function, 'attr', None)
    return name in ('import_module', '__import__')


def imported(source: Path, module: str) -> list[str]:
    """The modules of this project that ``module`` imports, anywhere in its file: for ``import a.b`` the module
    ``a.b``; for ``from a import b`` the module ``a`` and, where ``a.b`` is a module, that too; relative imports
    against the module's package; for ``import_module('a.b')`` or ``__import__('a.b')`` with a literal name, the
    module ``a.b``. Names that are not files under ``source`` (attributes, other distributions) are left out.

    What the reading cannot follow is refused, so that no module runs outside the recorded closure: a star import
    of a module of this project (its ``__all__`` may name submodules), an import by a computed or a relative name,
    and an import of a module of this project that ``source`` does not hold (``import a.b``, the ``a`` of
    ``from a import b``, a literal name: a tree that lacks the file would otherwise give a smaller closure without
    a word)."""
    path = _file(source, module)
    if path is None:
        raise FileNotFoundError(f'{module} is not a module under {source}')
    package = module.split('.') if path.name == '__init__.py' else module.split('.')[:-1]
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'), str(path))):
        names: list[str] = []
        modules: list[str] = []  # of ``names``, those the statement says are modules
        if isinstance(node, ast.Import):
            names = modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level > len(package):
                raise ValueError(f'{path}:{node.lineno}: a relative import beyond the top-level package')
            base = package[:len(package) - node.level + 1] if node.level else []
            origin = '.'.join(base + ([node.module] if node.module else []))
            if _ours(origin) and any(alias.name == '*' for alias in node.names):
                raise ValueError(f'{path}:{node.lineno}: a star import of {origin}, which the closure cannot follow')
            names = [origin, *(f'{origin}.{alias.name}' for alias in node.names if alias.name != '*')]
            modules = [origin]
        elif isinstance(node, ast.Call) and _by_name(node):
            target = node.args[0] if node.args else None
            literal = target.value if isinstance(target, ast.Constant) and isinstance(target.value, str) else None
            if literal is None or literal.startswith('.'):
                raise ValueError(f'{path}:{node.lineno}: an import by a computed name, which the closure cannot follow')
            names = modules = [literal]
        for name in names:
            if not name or not _ours(name):
                continue
            if _file(source, name) is None:
                if name in modules:
                    raise FileNotFoundError(f'{path}:{node.lineno}: {name} is not a module under {source}')
                continue
            if name not in found:
                found.append(name)
    return found


def declared(source: Path, module: str) -> list[str]:
    """The resources ``module`` declares it reads, in its order: the module-level ``RESOURCES`` of its file, a tuple
    or list whose items are strings or names of module-level strings assigned before it. A module without one
    declares none. What the reading cannot follow is refused, as an import by a computed name is: another value, an
    item that is neither, a second declaration, a name that is not a relative path inside the resources."""
    path = _file(source, module)
    if path is None:
        raise FileNotFoundError(f'{module} is not a module under {source}')
    constants: dict[str, str] = {}
    found: Optional[list[str]] = None
    tree = ast.parse(path.read_text(encoding='utf-8'), str(path))
    # A declaration is read at the module's top level only: one under ``if`` or ``try``, or in a function or a class,
    # is refused rather than left unread (the review of slice 13).
    top = {id(node) for node in tree.body}
    for node in ast.walk(tree):
        if id(node) in top or not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(target, ast.Name) and target.id == DECLARATION for target in targets):
            raise ValueError(f'{path}:{node.lineno}: {DECLARATION} is not assigned at the top of the module')
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            if target.id != DECLARATION:
                # A name bound again to anything but a plain string is no longer a constant the reading can follow.
                if isinstance(node, ast.Assign) and isinstance(value, ast.Constant) and isinstance(value.value, str):
                    constants[target.id] = value.value
                else:
                    constants.pop(target.id, None)
                continue
            if isinstance(node, ast.AugAssign):
                raise ValueError(f'{path}:{node.lineno}: {DECLARATION} is extended, not declared once')
            if found is not None:
                raise ValueError(f'{path}:{node.lineno}: a second {DECLARATION}')
            if not isinstance(value, (ast.Tuple, ast.List)):
                raise ValueError(f'{path}:{node.lineno}: {DECLARATION} is not a tuple of names')
            found = []
            for item in value.elts:
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    name = item.value
                elif isinstance(item, ast.Name) and item.id in constants:
                    name = constants[item.id]
                else:
                    raise ValueError(f'{path}:{node.lineno}: an item of {DECLARATION} the reading cannot follow')
                if (not name or name.startswith('/') or '\\' in name
                        or any(part in ('', '.', '..') for part in name.split('/'))):
                    raise ValueError(f'{path}:{node.lineno}: {name!r} is not the name of a resource')
                if name not in found:
                    found.append(name)
    return found or []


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
    """The manifest of the sources under ``source``: each worker's closure, and the resources its modules declare,
    sorted."""
    closures = {name: list(closure(source, f'{WORKERS}.{name}')) for name in workers(source)}
    return {'schema': SCHEMA, 'workers': closures,
            'resources': {name: sorted({resource for module in modules for resource in declared(source, module)})
                          for name, modules in closures.items()}}


def _serialized(manifest: dict) -> str:
    return json.dumps(manifest, indent=1) + '\n'


def recorded(source: Path = SOURCE) -> dict:
    """The manifest recorded beside this module under ``source``."""
    path = source / WORKERS.replace('.', '/') / MANIFEST
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(manifest, dict) or manifest.get('schema') != SCHEMA or not isinstance(manifest.get('workers'), dict)
            or not isinstance(manifest.get('resources'), dict)):
        raise ValueError(f'{path} is not a manifest of worker closures ({SCHEMA})')
    return manifest


def modules(worker: str, source: Path = SOURCE) -> tuple[str, ...]:
    """The recorded closure of ``worker``: module names, sorted. A closure holds its worker at least, so an empty
    one is no closure."""
    listed = recorded(Path(source))['workers'].get(worker)
    if not isinstance(listed, list) or not listed or not all(isinstance(name, str) for name in listed):
        raise ValueError(f'the manifest of worker closures has no worker {worker!r}')
    return tuple(listed)


def resources(worker: str, source: Path = SOURCE) -> tuple[str, ...]:
    """The resources ``worker``'s closure declares, as the manifest records them (sorted names)."""
    listed = recorded(Path(source))['resources'].get(worker)
    if not isinstance(listed, list) or not all(isinstance(name, str) for name in listed):
        raise ValueError(f'the manifest of worker closures records no resources of the worker {worker!r}')
    return tuple(listed)


def files(worker: str, source: Path = SOURCE) -> dict[str, str]:
    """``{name: file relative to source}`` of ``worker``'s recorded closure, in the manifest's order: for a module,
    a package's ``__init__.py`` where that file exists, else the plain module's file, which reading then finds or
    reports missing; then each declared resource, ``eeglayoutlab/resources/<name>`` named by its file."""
    source = Path(source)
    out = {}
    for module in modules(worker, source):
        package, plain = module_path(module)
        out[module] = package if (source / package).is_file() else plain
    for name in resources(worker, source):
        out[f'{RESOURCES_DIRECTORY}/{name}'] = f'{RESOURCES_DIRECTORY}/{name}'
    return out


def digests(worker: str, source: Path = SOURCE) -> dict[str, str]:
    """``{name: sha256}`` of the files of ``worker``'s recorded closure under ``source`` (``files``), in its order.
    A listed module without a file raises ``FileNotFoundError``, as a missing resource does."""
    out = {}
    for module in modules(worker, source):
        path = _file(source, module)
        if path is None:
            raise FileNotFoundError(f'{module} of the closure of {worker} is not a module under {source}')
        out[module] = hashlib.sha256(path.read_bytes()).hexdigest()
    for name in resources(worker, source):
        named = f'{RESOURCES_DIRECTORY}/{name}'
        out[named] = hashlib.sha256((Path(source) / named).read_bytes()).hexdigest()
    return out


def root_files(source: Path = SOURCE, package: str = WORKERS.split('.')[0]) -> list[str]:
    """The files of ``package`` that the recorded closures name, and its resources (phase 4 plan, slice 13:
    ``adapters.resources``, which the workers read where their code is), relative to ``source``, sorted: what a
    scientific root holds of the service's package, since a worker imports from the root and nothing else of that
    package belongs there (a root of code alone, which the tests build; the installed form copied these until phase 4,
    slice 13, step 4, and has no scientific root since)."""
    from eeglayoutlab.adapters import resources  # the standard library only; a worker imports by absolute names

    source = Path(source)
    named: set[str] = set()
    for worker in recorded(source)['workers']:
        named.update(path for module, path in files(worker, source).items()
                     if '/' not in module and module.split('.')[0] == package)
    if package == resources.DIRECTORY.split('/')[0]:
        named.update(f'{resources.DIRECTORY}/{name}' for name in resources.NAMES
                     if (source / resources.DIRECTORY / name).is_file())
    return sorted(named)


def copy_root_files(source: Path, target: Path) -> list[str]:
    """Copies ``root_files(source)`` to the same relative paths under ``target``; returns them."""
    copied = root_files(source)
    for relative in copied:
        (Path(target) / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(source) / relative, Path(target) / relative)
    return copied


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='Write or check the manifest of the workers\' import closures.')
    parser.add_argument('--source', type=Path, default=SOURCE, help='the directory that holds the packages')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--write', action='store_true', help=f'write {MANIFEST}')
    action.add_argument('--check', action='store_true', help='fail when the manifest is not the sources\' closure')
    action.add_argument('--copy-to', type=Path, metavar='DIRECTORY',
                        help='copy what the recorded closures name of this package into the src directory of a root')
    args = parser.parse_args(argv)
    if args.copy_to is not None:
        try:
            copied = copy_root_files(args.source, args.copy_to)
        except (OSError, ValueError) as error:
            print(f'the closures under {args.source} cannot be copied: {error}', file=sys.stderr)
            return 1
        print(f'copied {len(copied)} files to {args.copy_to}')
        return 0
    path = args.source / WORKERS.replace('.', '/') / MANIFEST
    try:
        manifest = compute(args.source)
    except (OSError, ValueError, SyntaxError) as error:  # sources the reading refuses: nothing is written
        print(f'the closures under {args.source} cannot be read: {error}', file=sys.stderr)
        return 1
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
