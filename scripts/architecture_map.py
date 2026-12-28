#!/usr/bin/env python3
"""The architecture map of EEGLayoutLab: one page, ``docs/architecture-map/index.html``, built from this checkout.

The page shows the modules by layer and, inside each module, its files, what uses them and what they use, down to a
single file. Nothing of it is drawn by hand from memory of the code. It is put together from three sources:

- **The code.** The tracked files of ``src/eeglayoutlab``, of the interface (``webapp``) and of ``scripts``, with what
  links them: imports (told apart as loaded with the module, loaded inside a function, or for type annotations only),
  the processes one file starts (``SPAWN`` below, kept by hand and checked against the workers of
  ``closures.json`` and the names given to ``launch.worker``), and the files one reads or generates (``LINKS``, and
  each resource a module names that is itself on the map).
- **The software's own data files**, read as they are: ``src/eeglayoutlab/workers/closures.json`` (the workers and
  what each loads), ``contracts/public-surface.json`` (commands, public Python names, formats, environment),
  ``contracts/generated/openapi.json`` (routes), ``data/packages.json`` and ``data/manifest.json`` (data packages),
  ``webapp/lib/workspace-navigation.ts`` with the i18n catalogs (page names and groups), ``pyproject.toml`` and
  ``webapp/package.json`` (versions). A count or a list these files hold is never written a second time.
- **Written content**, ``docs/architecture-map/source/content.json``: what a module and a file are for, in Chinese and
  English, the flows through the files, the HTTP requests of the interface with the file that answers each, and the
  groups by function of the larger modules. The page itself is ``page.html``, ``page.css`` and ``page.js`` beside it.

For the modules that hold the algorithms (``CODE`` below: ``core``, ``forward``, ``workflows``) the map also lets a
reader read the code. Each of their files gets a small file under ``docs/architecture-map/code/``, loaded when the
reader opens it: the source as it is in the checkout, its functions and classes with their lines, where each name it
imports is defined, and which files import each of its names. Beside the code the page shows two kinds of written
content, both by function or class and both open to contributions: ``source/notes.json``, what a function is for and
how it works, and ``source/suggestions.json``, what could be improved. A note records the digest of the code it was
written for (the function or class and the module-level constants it reads); when the code has changed since, the
page says so and the run names the note. ``--stamp PATH::NAME`` records the present digest for the notes named, once
they have been read again against the code; with no name it does so only for notes that have none yet.

``--write`` writes the page and the code files; ``--check`` exits 1 when one differs from what this checkout gives or
a note or suggestion names a file, function or class that is not there, and with ``--strict`` also when a function or
class has no note or a note is out of date. The page holds
the line count, the public names and the first sentence of every mapped file, so most edits change it: the check
belongs to a release (``docs/release-checklist.md``), not to every push. The files are those git tracks or would
track (untracked and not ignored), read as they are in the working tree. Both name on stderr the mapped files that have no written
description yet (the page then shows the first sentence of the file's own docstring) and the content that names a
file no longer there. A worker of ``closures.json`` that no
row of ``SPAWN`` starts fails the run.

Standard library and ``git``; the script imports nothing of the package and reads no file outside the checkout.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from collections import Counter
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / 'docs' / 'architecture-map'
SOURCE = MAP / 'source'
PACKAGE = 'src/eeglayoutlab/'
RESOURCES = PACKAGE + 'resources/'
# The modules whose code the map lets a reader read, with notes and suggestions by function.
CODE = (PACKAGE + 'core/', PACKAGE + 'forward/', PACKAGE + 'workflows/')

# Files mapped beside the source files of the package, the interface and ``scripts``.
EXTRA = frozenset({
    'webapp/public/data/ernie-mni-mapping.json', 'webapp/public/models/ernie/source-roi.json', 'webapp/app/globals.css',
    'webapp/vite.config.ts', 'webapp/next.config.ts', 'webapp/scripts/helpers/service-session.mjs',
    'webapp/scripts/build-showcase.mjs', 'webapp/scripts/build-showcase-data.mjs',
    'webapp/scripts/precompress-models.mjs', 'contracts/layout.ts', 'contracts/generated/openapi.d.ts',
    'contracts/generated/openapi.json', 'contracts/public-surface.json', 'data/packages.json', 'data/manifest.json',
    PACKAGE + 'workers/closures.json',
})
INTERFACE_SKIPPED = ('/dist/', '/showcase-dist/', '/node_modules/', '/showcase/', '/public/', '/outputs/', '/scripts/')

W = PACKAGE + 'workers/'
# The file that starts a process, and the files it starts: read in the source, one row at a time. ``launch.worker``
# only names a worker; the file that holds the name is often not the one that starts it.
SPAWN = {
    PACKAGE + 'cli/run.py': (W + 'eeg_data.py', W + 'design_evaluation.py', W + 'run_local_radius_compute.py',
                             W + 'run_head_radius_compute.py', W + 'run_shared_radius_compute.py'),
    PACKAGE + 'jobs/radius.py': (W + 'run_local_radius_compute.py', W + 'run_head_radius_compute.py',
                                 W + 'run_shared_radius_compute.py'),
    PACKAGE + 'jobs/design.py': (W + 'design_evaluation.py', W + 'personal_head_evaluation.py'),
    PACKAGE + 'jobs/editor.py': (W + 'electrode_editor.py',),
    PACKAGE + 'jobs/reception.py': (W + 'run_source_reception.py', W + 'run_source_reception_v2.py'),
    PACKAGE + 'jobs/runtime_digest.py': (W + 'inspect_reception_runtime_snapshot.py',
                                         W + 'inspect_reception_runtime.py'),
    PACKAGE + 'jobs/bundle.py': (W + 'export_history_coordinates.py',),
    PACKAGE + 'jobs/extensions.py': (W + 'extension_probe.py', PACKAGE + 'plugins/testing.py'),
    PACKAGE + 'jobs/formats.py': (W + 'coordinate_format.py',),
    PACKAGE + 'jobs/fingerprint.py': (PACKAGE + 'adapters/runtime_identity.py',),
    PACKAGE + 'server/personal_heads.py': (W + 'build_head_package.py', W + 'build_scalp_node_table.py'),
    'scripts/plugin_examples.py': (PACKAGE + 'cli/main.py',),
    'scripts/release_manifest.py': (W + 'inspect_reception_runtime.py',),
    'scripts/setup_local.py': ('scripts/data_bundle.py', 'scripts/check_environment.py', 'scripts/bootstrap_runtime.py'),
}
# Files one file writes (``generate``), reads (``read``) or imports by a computed name (``import``) that no import
# statement and no resource name shows.
LINKS = (
    ('scripts/public_surface.py', PACKAGE + 'api.py', 'import'),
    ('scripts/public_surface.py', PACKAGE + 'plugins/__init__.py', 'import'),
    ('scripts/public_surface.py', PACKAGE + 'plugins/testing.py', 'import'),
    ('scripts/architecture_map.py', PACKAGE + 'workers/closures.json', 'read'),
    ('scripts/architecture_map.py', 'contracts/public-surface.json', 'read'),
    ('scripts/architecture_map.py', 'contracts/generated/openapi.json', 'read'),
    ('scripts/architecture_map.py', 'data/packages.json', 'read'),
    ('scripts/architecture_map.py', 'data/manifest.json', 'read'),
    (PACKAGE + 'server/openapi.py', 'contracts/generated/openapi.json', 'generate'),
    ('contracts/generated/openapi.json', 'contracts/generated/openapi.d.ts', 'generate'),
    (PACKAGE + 'workers/closure.py', PACKAGE + 'workers/closures.json', 'generate'),
    ('scripts/build_ernie_mni_mapping.py', 'webapp/public/data/ernie-mni-mapping.json', 'generate'),
    ('scripts/export_source_roi.py', 'webapp/public/models/ernie/source-roi.json', 'generate'),
    (PACKAGE + 'api.py', PACKAGE + 'workers/closures.json', 'read'),
    (PACKAGE + 'adapters/code_identity.py', PACKAGE + 'workers/closures.json', 'read'),
)
STRENGTH = {'hard': 3, 'lazy': 2, 'type': 1}
CODES = {('import', 'hard'): 'i', ('import', 'lazy'): 'l', ('import', 'type'): 't', ('spawn', 'hard'): 's',
         ('read', 'hard'): 'r', ('generate', 'hard'): 'g'}
# A page that would name a home directory or a private address is not written.
PRIVATE = re.compile(r'(?<![\w.-])/(?:Users|home)/[A-Za-z0-9._-]+/|/private/(?:tmp|var)/|[A-Za-z]:\\{1,2}Users\\{1,2}'
                     r'|(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?![\d.])')


def text(name: str) -> str:
    return (ROOT / name).read_text(encoding='utf-8', errors='replace')


def tracked() -> list[str]:
    """The files of the checkout that git tracks or would track (untracked and not ignored), sorted."""
    command = ['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard']
    try:
        listed = subprocess.run(command, cwd=ROOT, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit('architecture_map: needs git and a git checkout') from error
    return sorted(name for name in listed.decode('utf-8').split('\0') if name and (ROOT / name).is_file())


def mapped(name: str) -> bool:
    if name in EXTRA:
        return True
    if name == PACKAGE + '__init__.py':
        return False
    if name.startswith(PACKAGE):
        return name.endswith('.py') and not name.startswith(RESOURCES)
    if name.startswith('scripts/'):
        return name.endswith('.py') and name.count('/') == 1
    if name.startswith('webapp/'):
        if any(part in name for part in INTERFACE_SKIPPED) or name.count('/') == 1:
            return False
        if re.search(r'\.(test|spec)\.', name) or '/__tests__/' in name or name.endswith('.d.ts'):
            return False
        return name.endswith(('.ts', '.tsx', '.mjs')) or (name.endswith('.json') and name.startswith('webapp/lib/'))
    return False


def first_sentence(value: str | None) -> str:
    if not value:
        return ''
    line = ' '.join(value.split())
    found = re.match(r'(.{20,260}?[.。])(\s|$)', line)
    return found.group(1) if found else line[:260]


def relations(names: list[str]) -> tuple[dict[str, dict], list[list[str]]]:
    """Each mapped file (its lines, first sentence, public names, address) and the links between the files."""
    files = [name for name in names if mapped(name)]
    known = set(files)
    resources = {name[len(RESOURCES):] for name in names if name.startswith(RESOURCES)}
    info: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], str] = {}

    def link(start: str, end: str, kind: str, strength: str = 'hard') -> None:
        key = (start, end, kind)
        if start != end and (key not in edges or STRENGTH[strength] > STRENGTH[edges[key]]):
            edges[key] = strength

    def module_file(parts: list[str]) -> str | None:
        stem = 'src/' + '/'.join(parts)
        return next((name for name in (stem + '.py', stem + '/__init__.py') if name in known), None)

    for name in files:
        source = text(name)
        entry = {'lines': source.count('\n'), 'doc': '', 'names': [], 'route': '', 'imports': {}, 'defined': {}, 'uses': []}
        if name.endswith('.py'):
            tree = ast.parse(source, name)
            entry['doc'] = first_sentence(ast.get_docstring(tree))
            entry['names'] = [node.name for node in tree.body
                              if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
                              and not node.name.startswith('_')]
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                    entry['defined'][node.name] = node.lineno
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                        for leaf in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else [target]):
                            if isinstance(leaf, ast.Name):
                                entry['defined'].setdefault(leaf.id, node.lineno)
            package = name[len('src/'):-3].split('/')[:-1] if name.startswith('src/') else []
            beside = {} if package else {PurePosixPath(other).stem: other for other in files
                                         if other.startswith('scripts/') and other != name}
            inside = {id(node) for function in ast.walk(tree)
                      if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in ast.walk(function)}
            typing = {id(node) for test in ast.walk(tree)
                      if isinstance(test, ast.If) and 'TYPE_CHECKING' in ast.unparse(test.test)
                      for statement in test.body for node in ast.walk(statement)}
            for node in ast.walk(tree):
                targets: list[str | None] = []
                if isinstance(node, ast.ImportFrom):
                    if node.level:
                        if not package:
                            continue
                        base = package[:len(package) - node.level + 1] + (node.module.split('.') if node.module else [])
                    elif node.module and node.module.split('.')[0] == 'eeglayoutlab':
                        base = node.module.split('.')
                    else:
                        targets = [beside.get(node.module or '')]
                        base = []
                    if base:
                        targets = [module_file(base + [alias.name]) or module_file(base) for alias in node.names]
                        for alias, target in zip(node.names, targets):
                            if target:
                                whole = module_file(base + [alias.name]) == target
                                entry['imports'][alias.asname or alias.name] = [target, '' if whole else alias.name]
                elif isinstance(node, ast.Import):
                    targets = [module_file(alias.name.split('.')) if alias.name.split('.')[0] == 'eeglayoutlab'
                               else beside.get(alias.name) for alias in node.names]
                    for alias, target in zip(node.names, targets):
                        if target and alias.asname:
                            entry['imports'][alias.asname] = [target, '']
                elif (isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in known
                      and node.value in resources
                      and not name.endswith(('adapters/resources.py', 'scripts/architecture_map.py'))):
                    link(name, node.value, 'read')
                strength = 'type' if id(node) in typing else 'lazy' if id(node) in inside else 'hard'
                for target in targets:
                    if target:
                        link(name, target, 'import', strength)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    bound = entry['imports'].get(node.value.id)
                    if bound and not bound[1]:
                        entry['uses'].append([bound[0], node.attr])
        elif name.endswith(('.ts', '.tsx', '.mjs')) and not name.endswith('.d.ts'):
            comment = re.match(r'\s*(?:/\*\*?([\s\S]*?)\*/|((?://[^\n]*\n)+))', source)
            if comment:
                body = comment.group(1) or re.sub(r'^\s*//\s?', '', comment.group(2), flags=re.M)
                entry['doc'] = first_sentence(re.sub(r'^\s*\*\s?', '', body, flags=re.M))
            exported = re.findall(r'^export\s+(?:default\s+)?(?:async\s+)?(?:function|const|class|type|interface|enum)'
                                  r'\s+([A-Za-z0-9_]+)', source, re.M)
            entry['names'] = list(dict.fromkeys(exported))
            folder = PurePosixPath(name).parent
            wanted: dict[str, str] = {}
            pattern = (r'''(import\s+type\b[^'"]*?from\s+|export\s+type\b[^'"]*?from\s+|from\s+|import\s*\(\s*'''
                       r'''|import\s+|require\(\s*)['"]([^'"]+)['"]''')
            for found in re.finditer(pattern, source):
                lead, wanted_name = found.group(1), found.group(2)
                strength = ('type' if re.match(r'(import|export)\s+type\b', lead)
                            else 'lazy' if lead.startswith('import') and '(' in lead else 'hard')
                if wanted_name not in wanted or STRENGTH[strength] > STRENGTH[wanted[wanted_name]]:
                    wanted[wanted_name] = strength
            for wanted_name, strength in wanted.items():
                if wanted_name.startswith('@/'):
                    path = PurePosixPath('webapp') / wanted_name[2:]
                elif wanted_name.startswith('.'):
                    path = folder / wanted_name
                else:
                    continue
                parts: list[str] = []
                for part in path.parts:
                    if part == '..':
                        parts.pop()
                    elif part != '.':
                        parts.append(part)
                joined = '/'.join(parts)
                stem = re.sub(r'\.(js|mjs|ts|tsx)$', '', joined)
                candidates = (joined, stem + '.ts', stem + '.tsx', stem + '.mjs', stem + '.d.ts', joined + '.ts',
                              joined + '.tsx', joined + '.mjs', joined + '/index.ts', joined + '/index.tsx')
                target = next((candidate for candidate in candidates if candidate in known and candidate != name), None)
                if target:
                    link(name, target, 'import', strength)
            page = re.match(r'webapp/app/(.*?)/?page\.tsx$', name)
            if page is not None:
                entry['route'] = '/' + page.group(1)
        info[name] = entry

    for start, ends in SPAWN.items():
        for end in ends:
            if start not in known or end not in known:
                raise SystemExit(f'architecture_map: SPAWN names a file that is not mapped: {start} -> {end}')
            link(start, end, 'spawn')
    started = {PurePosixPath(end).stem for ends in SPAWN.values() for end in ends}
    workers = set(json.loads(text(W + 'closures.json'))['workers'])
    if workers - started:
        raise SystemExit(f'architecture_map: SPAWN does not say what starts: {", ".join(sorted(workers - started))}')
    named = {worker for name in files if name.endswith('.py')
             for worker in re.findall(r"launch\.worker\(\s*'([a-z_0-9]+)'", text(name))}
    if named - started:
        raise SystemExit(f'architecture_map: SPAWN does not say what starts: {", ".join(sorted(named - started))}')
    catalogs = [name for name in files if name.startswith('webapp/lib/i18n/') and name.endswith('.json')]
    listed = list(LINKS) + [(PACKAGE + 'cli/english.py', catalog, 'read') for catalog in catalogs]
    for start, end, kind in listed:
        if start not in known or end not in known:
            raise SystemExit(f'architecture_map: LINKS names a file that is not mapped: {start} -> {end}')
        if kind == 'import':
            link(start, end, 'import', 'lazy')
        else:
            link(start, end, kind)
    return info, sorted([start, end, kind, strength] for (start, end, kind), strength in edges.items())


def digest(lines: list[str]) -> str:
    return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()[:12]


def symbols(source: str, name: str) -> list[dict]:
    """The functions and classes of a file, and the methods of its classes, with their lines and digests.

    A digest covers the lines of the function or class, decorators included, and the module-level assignments whose
    names it reads: a note that quotes a constant turns stale when the constant changes."""
    lines = source.split('\n')
    tree = ast.parse(source, name)
    constants: dict[str, tuple[int, int]] = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                for leaf in (target.elts if isinstance(target, (ast.Tuple, ast.List)) else [target]):
                    if isinstance(leaf, ast.Name):
                        constants.setdefault(leaf.id, (node.lineno, node.end_lineno or node.lineno))
    found: list[dict] = []

    def add(node: ast.AST, owner: str = '') -> None:
        kind = 'class' if isinstance(node, ast.ClassDef) else 'method' if owner else 'function'
        start = min([decorator.lineno for decorator in node.decorator_list] + [node.lineno])
        read = sorted({constants[leaf.id] for leaf in ast.walk(node)
                       if isinstance(leaf, ast.Name) and isinstance(leaf.ctx, ast.Load) and leaf.id in constants})
        covered = lines[start - 1:node.end_lineno] + [line for first, last in read for line in lines[first - 1:last]]
        found.append({'name': f'{owner}.{node.name}' if owner else node.name, 'kind': kind, 'line': start,
                      'end': node.end_lineno, 'doc': first_sentence(ast.get_docstring(node)), 'digest': digest(covered)})
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    add(child, node.name)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(node)
    return found


def occurrences(source: str, name: str, imported: dict[str, list]) -> dict[str, list[list[int]]]:
    """Where a file reads each name it imports from the project: line and column, counted as the browser counts.

    A name a function takes as a parameter or assigns is that function's own, and an import made inside a function
    holds inside it only; such a word elsewhere in the file is not the imported name."""
    lines = source.split('\n')
    functions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
    seen: dict[str, list[list[int]]] = {}

    def own(function: ast.AST) -> tuple[set[str], set[str]]:
        arguments = function.args
        bound = {argument.arg for argument in arguments.posonlyargs + arguments.args + arguments.kwonlyargs}
        bound |= {extra.arg for extra in (arguments.vararg, arguments.kwarg) if extra}
        brought: set[str] = set()
        for node in ast.walk(function):
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                bound.add(node.id)
            elif isinstance(node, ast.ExceptHandler) and node.name:
                bound.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                brought |= {alias.asname or alias.name.split('.')[0] for alias in node.names}
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node is not function:
                bound.add(node.name)
        return bound - brought, brought

    def visit(node: ast.AST, scopes: list[tuple[set[str], set[str]]], top: set[str]) -> None:
        if isinstance(node, functions):
            scopes = scopes + [own(node)]
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in imported:
            holds = node.id in top
            for bound, brought in scopes:
                if node.id in brought:
                    holds = True
                elif node.id in bound:
                    holds = False
            if holds:
                before = lines[node.lineno - 1].encode('utf-8')[:node.col_offset].decode('utf-8', errors='replace')
                seen.setdefault(node.id, []).append([node.lineno, len(before.encode('utf-16-le')) // 2])
        for child in ast.iter_child_nodes(node):
            visit(child, scopes, top)

    tree = ast.parse(source, name)
    top: set[str] = set()

    def outside(node: ast.AST) -> None:
        if isinstance(node, functions):
            return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            top.update(alias.asname or alias.name.split('.')[0] for alias in node.names)
        for child in ast.iter_child_nodes(node):
            outside(child)

    outside(tree)
    visit(tree, [], top)
    return seen


def code_slug(path: str) -> str:
    return path[len(PACKAGE):-3].replace('/', '-')


KINDS = ('accuracy', 'robustness', 'simplicity', 'documentation')


def written_content() -> tuple[dict, list]:
    """``notes.json`` and ``suggestions.json``, refused with the entry named when one is not of the form."""
    notes_path, suggestions_path = SOURCE / 'notes.json', SOURCE / 'suggestions.json'
    notes = json.loads(notes_path.read_text(encoding='utf-8')) if notes_path.is_file() else {}
    suggestions = json.loads(suggestions_path.read_text(encoding='utf-8')) if suggestions_path.is_file() else []

    def pair(value: object) -> bool:
        return isinstance(value, list) and len(value) == 2 and all(isinstance(part, str) and part for part in value)

    if not isinstance(notes, dict) or not isinstance(suggestions, list):
        raise SystemExit('architecture_map: notes.json must be an object and suggestions.json a list')
    for path, by_name in notes.items():
        if not isinstance(by_name, dict):
            raise SystemExit(f'architecture_map: notes.json, {path}: an object of notes by function or class is expected')
        for name, note in by_name.items():
            if not (isinstance(note, list) and pair(note[:2]) and len(note) <= 3
                    and all(isinstance(part, str) for part in note)):
                raise SystemExit(f'architecture_map: notes.json, {path}::{name}: ["Chinese", "English"] is expected')
    for number, item in enumerate(suggestions, 1):
        where = f'architecture_map: suggestions.json, entry {number}'
        if not isinstance(item, dict) or not isinstance(item.get('path'), str) or not isinstance(item.get('symbol'), str):
            raise SystemExit(f'{where}: "path" and "symbol" are expected')
        if item.get('kind') not in KINDS or not pair(item.get('title')) or not pair(item.get('text')):
            raise SystemExit(f'{where} ({item["path"]}::{item["symbol"]}): "kind" is one of {", ".join(KINDS)}; '
                             '"title" and "text" are ["Chinese", "English"]')
    private = PRIVATE.search(json.dumps([notes, suggestions], ensure_ascii=False))
    if private:
        raise SystemExit(f'architecture_map: a note or suggestion names a private path or address: {private.group(0)!r}')
    return notes, suggestions


def code_files(info: dict[str, dict], index: dict[str, int],
               stamp: list[str] | None = None) -> tuple[dict[str, str], dict, list[str], dict[str, int]]:
    """The code file of each file under ``CODE`` by name, what the page needs of them, remarks, and the counts."""
    notes, suggestions = written_content()
    pages: dict[str, str] = {}
    listed: dict[str, list] = {}
    readable = [path for path in index if path.startswith(CODE) and path.endswith('.py')]

    def defined_at(target: str, name: str, steps: int = 0) -> tuple[str, int]:
        entry = info[target]
        if name in entry['defined']:
            return target, entry['defined'][name]
        if steps < 4 and name in entry['imports']:
            further, original = entry['imports'][name]
            return defined_at(further, original, steps + 1) if original else (further, 1)
        return target, 1

    users: dict[tuple[str, str], set[int]] = {}
    for path, entry in info.items():
        named = [[target, original] for target, original in entry['imports'].values() if original] + entry['uses']
        for target, original in named:
            users.setdefault((defined_at(target, original)[0], original), set()).add(index[path])
    unexplained, stale, lost, stamped = [], [], [], []
    for path in readable:
        source = text(path)
        written = notes.get(path, {})
        outline = []
        present = set()
        for symbol in symbols(source, path):
            present.add(symbol['name'])
            note = written.get(symbol['name'])
            label = f'{path}::{symbol["name"]}'
            if note and stamp is not None and (label in stamp or path in stamp or (not stamp and len(note) < 3)):
                note[2:] = [symbol['digest']]
                stamped.append(label)
            if not note:
                unexplained.append(label)
            elif len(note) < 3 or note[2] != symbol['digest']:
                stale.append(label)
            outline.append([symbol['name'], symbol['kind'], symbol['line'], symbol['end'],
                            note[0] if note else '', note[1] if note else symbol['doc'],
                            int(bool(note) and (len(note) < 3 or note[2] != symbol['digest'])),
                            sorted(users.get((path, symbol['name']), set()) - {index[path]})])
        lost += [f'{path}::{name} (note)' for name in written if name and name not in present]
        mine = [item for item in suggestions if item['path'] == path]
        lost += [f'{path}::{item["symbol"]} (suggestion)' for item in mine if item['symbol'] and item['symbol'] not in present]
        references = {}
        for local, places in sorted(occurrences(source, path, info[path]['imports']).items()):
            target, original = info[path]['imports'][local]
            where, line = defined_at(target, original) if original else (target, 1)
            if where in index:
                references[local] = [index[where], line, places]
        data = {'p': path, 's': source, 'o': outline, 'r': references, 'f': written.get('', ['', ''])[:2],
                'g': [[item['symbol'], item['kind'], item['title'][0], item['title'][1], item['text'][0],
                       item['text'][1], int(bool(item.get('keys')))] for item in mine]}
        pages[f'code/{code_slug(path)}.js'] = 'archCode(' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ');\n'
        listed[str(index[path])] = [code_slug(path), len(outline), len(mine), ' '.join(row[0] for row in outline)]
    lost += [f'{path} (notes)' for path in notes if path not in readable]
    lost += [f'{item["path"]}::{item["symbol"]} (suggestion)' for item in suggestions if item['path'] not in readable]
    remarks = [f'{len(items)} {label}: ' + ', '.join(items[:40]) + (' ...' if len(items) > 40 else '')
               for label, items in (('functions and classes have no written note', unexplained),
                                    ('notes were written for code that has changed since, or have no digest yet', stale),
                                    ('notes or suggestions name a file, function or class that is not there', lost))
               if items]
    if stamp is not None:
        with (SOURCE / 'notes.json').open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(json.dumps(notes, ensure_ascii=False, indent=1) + '\n')
        remarks.append(f'recorded the digest of the present code for {len(stamped)} notes')
    counts = {'notes': sum(1 for path in readable for name in notes.get(path, {}) if name),
              'stale': len(stale), 'missing': len(unexplained), 'lost': len(lost), 'suggestions': len(suggestions)}
    return pages, listed, remarks, counts


def own_data(names: list[str]) -> dict:
    """What the software's own data files say, as they say it."""
    closures = json.loads(text(PACKAGE + 'workers/closures.json'))

    def closure_file(module: str) -> str:
        stem = 'src/' + module.replace('.', '/')
        return stem + '.py' if (ROOT / (stem + '.py')).is_file() else stem + '/__init__.py'

    surface = json.loads(text('contracts/public-surface.json'))
    commands = surface['command_line']['commands']

    def kind(member: dict) -> str:
        bases = member.get('bases', [])
        if 'typing.Protocol' in bases:
            return 'protocol'
        return 'exception' if 'builtins.BaseException' in bases else member.get('kind', '')

    openapi = json.loads(text('contracts/generated/openapi.json'))
    index = json.loads(text('data/packages.json'))
    manifest = json.loads(text('data/manifest.json'))
    navigation = text('webapp/lib/workspace-navigation.ts')
    catalogs = [name for name in names if name.startswith('webapp/lib/i18n/') and name.endswith('.json')]
    before, _, after = navigation.partition('export const WORKSPACE_TABS')
    groups = re.findall(r"\{ id: '(\w+)', label: '([^']+)' \}", before)
    tabs = {group: re.findall(r"\['(\w+)', '([^']+)'\]", body)
            for group, body in re.findall(r'(\w+): \[(.*?)\n  \],', after.split('} as const')[0], re.S)}
    english: dict[str, str] = {}
    for catalog in catalogs:
        for entry in json.loads(text(catalog)).values():
            if isinstance(entry, dict) and 'source' in entry and 'en' in entry:
                english.setdefault(entry['source'], entry['en'])
    project = tomllib.loads(text('pyproject.toml'))['project']
    interface = json.loads(text('webapp/package.json'))
    packages = {**interface.get('dependencies', {}), **interface.get('devDependencies', {})}
    if not (closures['workers'] and commands and openapi['paths'] and index['packages'] and groups
            and all(tabs.get(group) for group, _ in groups)):
        raise SystemExit('architecture_map: closures.json, public-surface.json, openapi.json, packages.json or '
                         'workspace-navigation.ts does not hold what the map reads from it')
    return {
        'closures': {'workers': {worker: [closure_file(module) for module in modules]
                                 for worker, modules in closures['workers'].items()},
                     'resources': closures['resources']},
        'surface': {
            'commands': [[name, sorted(command.get('options', {})), 'subcommand' in command]
                         for name, command in commands.items()],
            'version': surface['command_line']['version'],
            'top_commands': sorted({name.split(' ')[0] for name in commands}),
            'python': {module: [[name, kind(member)] for name, member in members.items()]
                       for module, members in surface['python'].items()},
            'plugin_groups': surface['plugin_groups'], 'environment': surface['environment'],
            'formats': [[family, versions] for family, versions in surface['formats'].items()],
        },
        'openapi': {'routes': [[method.upper(), path, operation.get('summary', '')]
                               for path, methods in openapi['paths'].items() for method, operation in methods.items()],
                    'schemas': sorted(openapi.get('components', {}).get('schemas', {}))},
        'packages': {'list': [[package['name'], package['version'], package['kind'], package['total_size'],
                               package['archive_size'], package['requires']] for package in index['packages']],
                     'bundle': {'id': manifest['bundle_id'], 'size': manifest['total_size_bytes'],
                                'files': len(manifest['files'])}},
        'nav': {'groups': [[group, label, english.get(label, '')] for group, label in groups],
                'tabs': {group: [[page, label, english.get(label, '')] for page, label in pages]
                         for group, pages in tabs.items()}},
        'urls': {'source': project['urls']['Source'], 'issues': project['urls']['Issues']},
        'versions': {'version': project['version'], 'python': project['requires-python'],
                     'web': {name: packages[name] for name in ('react', 'three', 'typescript') if name in packages}},
    }


def build(stamp: list[str] | None = None) -> tuple[dict[str, str], list[str], dict[str, int]]:
    """The page and the code files by name, what the written content lacks or names in vain, and the counts."""
    names = tracked()
    info, links = relations(names)
    content = json.loads((SOURCE / 'content.json').read_text(encoding='utf-8'))
    paths = sorted(info)
    index = {path: number for number, path in enumerate(paths)}
    notes: list[str] = []

    described = content['files']
    missing = [path for path in paths if path not in described]
    if missing:
        notes.append(f'{len(missing)} mapped files have no written description: ' + ', '.join(missing))
    gone = sorted(path for path in described if path not in index)
    if gone:
        notes.append(f'{len(gone)} descriptions are of files no longer mapped: ' + ', '.join(gone))
    rows = []
    for path in paths:
        entry, words = info[path], described.get(path)
        rows.append([path, entry['lines'], words[0] if words else '', words[1] if words else entry['doc'],
                     ' '.join(entry['names'][:10]), entry['route'], ' '.join(entry['names']), len(entry['names'])])
    edges = [[index[start], index[end], CODES[(kind, strength)]] for start, end, kind, strength in links]

    requests, joined = [], set()
    for caller, answer, method, path, chinese, english in content['http']:
        if caller not in index or answer not in index:
            notes.append(f'an HTTP link names a file no longer mapped: {caller} -> {answer}')
            continue
        requests.append([index[caller], index[answer], method, path, chinese, english])
        if (index[caller], index[answer]) not in joined:
            joined.add((index[caller], index[answer]))
            edges.append([index[caller], index[answer], 'h'])

    flows = []
    for flow in content['flows']:
        steps = []
        for step_files, chinese, english in flow['steps']:
            lost = [path for path in step_files if path not in index]
            if lost:
                notes.append(f'the flow "{flow["en"]}" names files no longer mapped: ' + ', '.join(lost))
            steps.append([[index[path] for path in step_files if path in index], chinese, english])
        flows.append({'s': flow['scope'].rstrip('/'), 'z': flow['zh'], 'e': flow['en'], 'st': steps})

    def size(prefix: str, endings: tuple[str, ...], only: str = '') -> list[int]:
        chosen = [name for name in names if name.startswith(prefix) and name.endswith(endings)
                  and (not only or re.search(only, name))]
        return [len(chosen), sum(text(name).count('\n') for name in chosen)]

    modules = content['modules']
    modules['tests']['size'] = size('tests/', ('.py',))
    interface_code = ('.ts', '.tsx', '.mjs')
    totals = {'py': size(PACKAGE, ('.py',)), 'web': size('webapp/', interface_code),
              'tests': size('tests/', ('.py',), r'/test_[^/]*\.py$')}

    def unit(path: str) -> str:
        head = path[len(PACKAGE):].split('/')[0]
        return head[:-3] if head.endswith('.py') else head

    between = Counter((unit(start), unit(end)) for start, end, kind, _ in links
                      if kind == 'import' and start.startswith(PACKAGE) and end.startswith(PACKAGE)
                      and unit(start) != unit(end))
    pages, readable, remarks, counts = code_files(info, index, stamp)
    notes += remarks
    data = {'own': own_data(names), 'code': readable, 'groups': content['groups'], 'mods': modules,
            'edges': sorted([start, end, count] for (start, end), count in between.items()),
            'totals': totals, 'F': rows, 'E': edges, 'H': requests, 'flows': flows}
    blob = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    page = (SOURCE / 'page.html').read_text(encoding='utf-8')
    for mark, value in (('/*CSS*/', (SOURCE / 'page.css').read_text(encoding='utf-8')),
                        ('/*SCRIPT*/', (SOURCE / 'page.js').read_text(encoding='utf-8')),
                        ('{{VERSION}}', data['own']['versions']['version']), ('/*DATA*/', blob)):
        if page.count(mark) != 1:
            raise SystemExit(f'architecture_map: page.html must hold {mark} exactly once')
        page = page.replace(mark, value)
    private = PRIVATE.search(page)
    if private:
        raise SystemExit(f'architecture_map: the page would name a private path or address: {private.group(0)!r}')
    pages['index.html'] = page
    return pages, notes, counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0], allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--write', action='store_true', help='write docs/architecture-map/index.html and code/')
    action.add_argument('--check', action='store_true', help='exit 1 when a file differs from what the checkout gives, '
                        'or a note or suggestion names a file, function or class that is not there')
    action.add_argument('--stamp', nargs='*', metavar='PATH[::NAME]',
                        help='record in source/notes.json the digest of the present code for the notes named, after '
                        'reading them again against the code; with no name, for the notes that have no digest yet')
    parser.add_argument('--strict', action='store_true',
                        help='with --check: also exit 1 when a function or class has no note or a note is out of date')
    arguments = parser.parse_args(argv)
    if arguments.strict and not arguments.check:
        parser.error('--strict goes with --check')
    pages, notes, counts = build(stamp=arguments.stamp)
    for note in notes:
        print(f'architecture map: {note}', file=sys.stderr)
    summary = (f'notes: {counts["notes"] - counts["stale"]} current, {counts["stale"]} out of date, {counts["missing"]} '
               f'functions or classes without a note; suggestions: {counts["suggestions"]}; {counts["lost"]} entries '
               'name something that is not there')
    kept = {MAP / name for name in pages}
    surplus = sorted(path for path in (MAP / 'code').glob('*.js') if path not in kept) if (MAP / 'code').is_dir() else []
    if arguments.check:
        differing = sorted(name for name, page in pages.items()
                           if not (MAP / name).is_file() or (MAP / name).read_bytes() != page.encode('utf-8'))
        differing += [path.relative_to(MAP).as_posix() + ' (no longer generated)' for path in surplus]
        print(summary)
        failed = bool(counts['lost']) or (arguments.strict and bool(counts['stale'] or counts['missing']))
        if differing:
            print(f'docs/architecture-map differs from what this checkout gives in {len(differing)} files '
                  f'({", ".join(differing[:8])}{" ..." if len(differing) > 8 else ""}); run '
                  'python scripts/architecture_map.py --write', file=sys.stderr)
        elif not failed:
            print(f'docs/architecture-map matches this checkout ({len(pages)} files)')
        return 1 if differing or failed else 0
    (MAP / 'code').mkdir(exist_ok=True)
    for name, page in pages.items():
        with (MAP / name).open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(page)
    for path in surplus:
        path.unlink()
    total = sum(len(page.encode('utf-8')) for page in pages.values())
    print(summary)
    print(f'wrote docs/architecture-map: index.html and {len(pages) - 1} code files ({total} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
