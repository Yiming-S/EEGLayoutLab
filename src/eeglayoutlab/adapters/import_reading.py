"""The reading of a module's imports and declarations from its source, without importing it: the rules that
``workers.closure`` reads this project's modules by and that ``adapters.extensions.resolver`` reads a plugin's by
(plan 0006, slice 3, which moved them here from ``workers/closure.py``).

- ``module_path`` and ``module_file``: where a module's file is below the directory it is imported from.
- ``by_name``: a call of ``importlib.import_module`` or ``__import__``, however it is reached.
- ``declarations`` and ``declared``: the resources a module declares it reads (``RESOURCES``, phase 4 plan, slice 13,
  step 3; design 0003, an extension's declared data files).

Only the standard library is used, and nothing here imports a module of this project: the resolver imports this
module and not ``eeglayoutlab.workers``, whose package checks the code tree when it is imported. No worker's closure
holds it (``workers.closure`` does not run in a worker).
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Optional

__all__ = ['DECLARATION', 'module_path', 'module_file', 'by_name', 'declarations', 'declared']

# The module-level name a module declares the resources it reads by.
DECLARATION = 'RESOURCES'


def module_path(module: str) -> tuple[str, str]:
    """The two files a module can be, relative to the directory it is imported from: a package's ``__init__.py`` and
    a plain module's file."""
    base = module.replace('.', '/')
    return f'{base}/__init__.py', f'{base}.py'


def module_file(source: Path, module: str) -> Optional[Path]:
    """The file of ``module`` below ``source``, if it has one (``module_path``)."""
    for relative in module_path(module):
        path = source / relative
        if path.is_file():
            return path
    return None


def by_name(call: ast.Call) -> bool:
    """A call of ``importlib.import_module`` or ``__import__``, however it is reached."""
    function = call.func
    name = function.id if isinstance(function, ast.Name) else getattr(function, 'attr', None)
    return name in ('import_module', '__import__')


def _bindings(tree: ast.AST) -> dict[str, list[ast.AST]]:
    """Every place a name is bound or unbound in a module, in any scope: an assignment or a deletion, an import, a
    definition, a ``global`` statement, an argument, a handler's or a pattern's name. A module constant is a name with
    one such place."""
    found: dict[str, list[ast.AST]] = {}

    def add(name: Optional[str], node: ast.AST) -> None:
        if name:
            found.setdefault(name, []).append(node)

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            add(node.id, node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                add(alias.asname or alias.name.split('.')[0], node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(node.name, node)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                add(name, node)
        elif isinstance(node, ast.arg):
            add(node.arg, node)
        elif isinstance(node, ast.ExceptHandler):
            add(node.name, node)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)):
            add(node.name, node)
        elif isinstance(node, ast.MatchMapping):
            add(node.rest, node)
    return found


def declarations(tree: ast.Module, path: str, strict: bool = False) -> list[str]:
    """The resources the module whose syntax tree is ``tree`` declares it reads, in its order: its module-level
    ``RESOURCES``, a tuple or list whose items are strings or module constants assigned before it. A module without
    one declares none. ``strict`` (a plugin's module, which the resolver reads) asks for what no code can change:
    ``RESOURCES`` is a tuple of string literals, or one string literal.

    A module constant is a name the module binds once, anywhere in it, by an assignment of a string at its top: a name
    bound again (under ``if`` or ``try``, in a function, by an import, a loop, a deletion), or bound to anything else,
    is not one, and an item that names it is refused. ``RESOURCES`` itself is bound once, by that assignment.

    What the reading cannot follow is refused with ``ValueError`` (``<path>:<line>: why``), as an import by a computed
    name is: another value, an item that is neither, a second declaration or another binding of the name, a name
    that is not a relative path inside the resources."""
    bindings = _bindings(tree)
    top = {id(node) for node in tree.body}
    for node in ast.walk(tree):
        if id(node) in top or not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(target, ast.Name) and target.id == DECLARATION for target in targets):
            raise ValueError(f'{path}:{node.lineno}: {DECLARATION} is not assigned at the top of the module')
    declaring = [node for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign))
                 and any(isinstance(target, ast.Name) and target.id == DECLARATION
                         for target in (node.targets if isinstance(node, ast.Assign) else [node.target]))]
    for node in declaring:
        if isinstance(node, ast.AugAssign):
            raise ValueError(f'{path}:{node.lineno}: {DECLARATION} is extended, not declared once')
    if len(declaring) > 1:
        raise ValueError(f'{path}:{declaring[1].lineno}: a second {DECLARATION}')
    if not declaring:
        others = bindings.get(DECLARATION, [])
        if others:
            raise ValueError(f'{path}:{getattr(others[0], "lineno", 0)}: {DECLARATION} is bound, not declared')
        return []
    node = declaring[0]
    # The declaration's own target is one binding; any other (an import, a loop, a deletion) is one more.
    own = [target for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
           if isinstance(target, ast.Name) and target.id == DECLARATION]
    if len(bindings.get(DECLARATION, [])) != len(own):
        other = next(found for found in bindings[DECLARATION] if found not in own)
        raise ValueError(f'{path}:{getattr(other, "lineno", node.lineno)}: {DECLARATION} is bound again, not '
                         'declared once')
    value = node.value
    if strict:
        items = [value] if isinstance(value, ast.Constant) else value.elts if isinstance(value, ast.Tuple) else None
        if items is None or not all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in items):
            raise ValueError(f'{path}:{node.lineno}: {DECLARATION} is not a tuple of string literals, or one')
        value = ast.Tuple(elts=items, ctx=ast.Load())
    if not isinstance(value, (ast.Tuple, ast.List)):
        raise ValueError(f'{path}:{node.lineno}: {DECLARATION} is not a tuple of names')
    constants: dict[str, str] = {}
    for statement in tree.body:
        if statement is node:
            break
        if isinstance(statement, (ast.Assign, ast.AnnAssign)) and isinstance(statement.value, ast.Constant) \
                and isinstance(statement.value.value, str):
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            for target in targets:
                if isinstance(target, ast.Name) and len(bindings.get(target.id, [])) == 1:
                    constants[target.id] = statement.value.value
    found: list[str] = []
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
    return found


def declared(source: Path, module: str) -> list[str]:
    """The resources ``module`` declares, read from its file below ``source`` (``declarations``);
    ``FileNotFoundError`` when it has none."""
    path = module_file(source, module)
    if path is None:
        raise FileNotFoundError(f'{module} is not a module under {source}')
    return declarations(ast.parse(path.read_text(encoding='utf-8'), str(path)), str(path))
