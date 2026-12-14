"""The author side: the data packages a scientific root holds, read the way the application reads them.

- ``base``: the files of the base data bundle listed in ``data/manifest.json`` (``eeglayoutlab-data-bundle/1``).
- ``scalp-node-table``: ``results/v2/current_scalp_node_table.json`` and the table it names.
- ``scalp-node-table-<scenario>``: ``results/v2/scalp_node_table_scenarios/<scenario>/current.json`` and its table.
- ``head-<id>``: ``results/v2/heads/<id>/`` with the files the evaluation reads, ``stages.json`` and its table.

A package is offered only when it is complete and consistent (the checks of
``webapp/server/runtime/scientific-context.mjs`` and ``DesignEvaluationService.heads``); anything else is listed
with the reason. Each file is hashed once, here. JSON files that name a path in a home directory are reported:
their bytes enter scientific identities, so they are published as they are or rebuilt, never edited.

Which files make a package is said once, in ``package_files`` and the functions it is made of (``bundle_paths``,
``pointed_paths``, ``head_paths``); ``hash_files`` turns such a list into the entries of a manifest. The builders
below add what the author side asks beyond that (sizes, the digests a package records of its own files, licences),
and the service identifies the packages of a root with the same two functions (``eeglayoutlab.jobs.data_packages``:
phase 4 plan, slice 9).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import pathlib
import re
from typing import Any, Callable, Optional, Sequence

from .manifest import FileEntry, Manifest, PackageError, relative_path, sha256_file

# The code versions a package built here accepts, as the manifests of the 15 packages say since 0.4.0 (decision F8 of
# the phase 4 plan).
ACCEPTS_CODE = '>=0.2.0,<2.0.0'
BASE = 'base'
NOMINAL = 'scalp-node-table'
# The list of the base bundle: a file of the code tree, not of the package it lists.
BUNDLE = 'data/manifest.json'
BUNDLE_SCHEMA = 'eeglayoutlab-data-bundle/1'
NOMINAL_POINTER = 'results/v2/current_scalp_node_table.json'
HEAD_FILES = ('package.json', 'scalp.npz', 'admissibility.npz', 'sources.npz', 'mapping.npz', 'table.json')
HEAD_TABLE = 'table.json'
STAGES = 'stages.json'
HEAD_ID = re.compile(r'^[a-z0-9]+(?:[_-][a-z0-9]+)*$')
SCENARIO = re.compile(r'^[a-z0-9]+(?:[_.][a-z0-9]+)*$')
HOME_PATH = re.compile(rb'/(?:Users|home)/[^/"\s]+/')

ERNIE = {
    'source': 'SimNIBS example dataset v4.1 (Ernie)', 'license': 'CC-BY-NC-4.0',
    'copyright': '© SimNIBS developers 2024',
    'url': 'https://github.com/simnibs/example-dataset/releases/tag/v4.1',
    'license_url': 'https://creativecommons.org/licenses/by-nc/4.0/',
}
IXI = {
    'source': 'IXI dataset', 'license': 'CC-BY-SA-3.0',
    'url': 'https://brain-development.org/ixi-dataset/',
    'license_url': 'https://creativecommons.org/licenses/by-sa/3.0/',
}
CODE = 'EEGLayoutLab code that produced the files: GPL-3.0-only (the files themselves carry the data licences).'


class MissingFile(PackageError):
    """Files that the rule of a package names and the root does not hold; ``paths`` are relative to the root."""

    def __init__(self, message: str, paths: Sequence[str]):
        super().__init__(message)
        self.paths = tuple(paths)


def scenario_name(scenario: str) -> str:
    """The package of a conductivity scenario's table."""
    return f'{NOMINAL}-{scenario}'


def head_name(head_id: str) -> str:
    """The package of a head."""
    return f'head-{head_id}'


def scenario_pointer(scenario: str) -> str:
    return f'results/v2/scalp_node_table_scenarios/{scenario}/current.json'


def head_directory(head_id: str) -> str:
    return f'results/v2/heads/{head_id}'


def parse_name(name: Any) -> tuple[str, Optional[str]]:
    """``(kind, scenario or head id)`` of a package name: ``base``, ``scalp-node-table``,
    ``scalp-node-table-<scenario>`` or ``head-<id>``, the whole text; anything else is a ``PackageError``."""
    if name == BASE:
        return 'base', None
    if name == NOMINAL:
        return 'scalp-node-table', None
    if isinstance(name, str):
        for prefix, kind, pattern in ((f'{NOMINAL}-', 'conductivity-scenario-table', SCENARIO),
                                      ('head-', 'head', HEAD_ID)):
            if name.startswith(prefix) and pattern.fullmatch(name[len(prefix):]):
                return kind, name[len(prefix):]
    raise PackageError(f'{name!r} is not the name of a data package')


@dataclass
class Candidate:
    """A package found in a root: its manifest when complete, else the reasons it is not."""
    name: str
    kind: str
    manifest: Optional[Manifest] = None
    problems: list[str] = field(default_factory=list)
    home_paths: list[str] = field(default_factory=list)


def _read_json(root: pathlib.Path, path: str) -> Any:
    try:
        return json.loads((root / path).read_text('utf-8'))
    except FileNotFoundError as error:
        raise MissingFile(f'{path}: {error}', [path]) from error
    except (OSError, ValueError) as error:
        raise PackageError(f'{path}: {error}') from error


def read_bundle(root: pathlib.Path) -> Any:
    """The list of the base bundle in ``root`` (``data/manifest.json``, ``eeglayoutlab-data-bundle/1``)."""
    bundle = _read_json(root, BUNDLE)
    if bundle.get('schema_version') != BUNDLE_SCHEMA:
        raise PackageError('data/manifest.json is not an eeglayoutlab-data-bundle/1 manifest')
    return bundle


def bundle_paths(bundle: Any) -> list[str]:
    """The files of ``base``: every file the bundle lists, in its order."""
    return [record['path'] for record in bundle['files']]


def table_paths(pointer_path: str, pointer: Any) -> list[str]:
    """The table that the pointer read from ``pointer_path`` names: its manifest, and the index and the rows beside
    it. No file is read."""
    manifest_path = pointer.get('manifest_path') if isinstance(pointer, dict) else None
    if not isinstance(manifest_path, str) or not manifest_path.endswith('/manifest.json'):
        raise PackageError(f'{pointer_path} names no table manifest')
    relative_path(manifest_path)
    directory = manifest_path.rsplit('/', 1)[0]
    return [manifest_path, f'{directory}/index.npz', f'{directory}/rows.npy']


def pointed_paths(pointer_path: str, pointer: Any) -> list[str]:
    """The files of a table package: its pointer and the table it names."""
    return [pointer_path, *table_paths(pointer_path, pointer)]


def require_head_files(root: pathlib.Path, head_id: str) -> None:
    """A head is a package only with every file the evaluation reads (``HEAD_FILES``)."""
    base = head_directory(head_id)
    missing = [name for name in HEAD_FILES if not (root / base / name).is_file()]
    if missing:
        raise MissingFile(f'incomplete head package: no {", ".join(missing)}', [f'{base}/{name}' for name in missing])


def head_paths(root: pathlib.Path, head_id: str) -> tuple[list[str], Any]:
    """The files of a head, and its ``table.json`` as read: the files the evaluation reads, ``stages.json`` when the
    head has it, and the table that ``table.json`` names (its manifest, index and rows, the last three)."""
    base = head_directory(head_id)
    files = [f'{base}/{name}' for name in HEAD_FILES]
    if (root / base / STAGES).is_file():
        files.append(f'{base}/{STAGES}')
    table = _read_json(root, f'{base}/{HEAD_TABLE}')
    return files + table_paths(f'{base}/{HEAD_TABLE}', table), table


def defining_files(name: str) -> list[str]:
    """The files whose bytes, or whose absence, decide which files make package ``name``: the bundle's list for
    ``base``, the pointer of a table, and for a head its ``table.json`` and ``stages.json``. While they are what
    they were, ``package_files`` gives what it gave."""
    kind, argument = parse_name(name)
    if kind == 'base':
        return [BUNDLE]
    if kind == 'scalp-node-table':
        return [NOMINAL_POINTER]
    if kind == 'conductivity-scenario-table':
        return [scenario_pointer(argument)]
    return [f'{head_directory(argument)}/{HEAD_TABLE}', f'{head_directory(argument)}/{STAGES}']


def package_files(root: pathlib.Path, name: str) -> list[str]:
    """The files that make package ``name`` in ``root``, relative to it and in the order of a manifest: the rule of
    each kind, as the builders of ``discover`` apply it. It reads the JSON that names them (``defining_files``) and
    hashes nothing; whether the files are there is ``hash_files``'s to say, but for the files of a head's own
    directory and the JSON read here (``MissingFile``). A JSON of another shape than its format's fails as it does
    in ``discover``, with the error of the member that is not there."""
    kind, argument = parse_name(name)
    if kind == 'base':
        return bundle_paths(read_bundle(root))
    if kind == 'scalp-node-table':
        return pointed_paths(NOMINAL_POINTER, _read_json(root, NOMINAL_POINTER))
    if kind == 'conductivity-scenario-table':
        pointer_path = scenario_pointer(argument)
        return pointed_paths(pointer_path, _read_json(root, pointer_path))
    require_head_files(root, argument)
    return head_paths(root, argument)[0]


def _checked_table(root: pathlib.Path, pointer_path: str, pointer: Any, manifest_path: str) -> None:
    """The author side offers a table only when its manifest has the SHA-256 its pointer records."""
    digest, _ = sha256_file(root / manifest_path)
    if digest != pointer.get('manifest_sha256'):
        raise PackageError(f'{manifest_path} does not match the SHA-256 in {pointer_path}')


def hash_files(root: pathlib.Path, paths: Sequence[str], progress: Optional[Callable[[str], None]] = None,
               digest: Callable[[pathlib.Path], tuple[str, int]] = sha256_file) -> tuple[FileEntry, ...]:
    """The entries of a manifest for ``paths`` under ``root``, each file hashed as it is found. A path outside the
    package namespaces, a link and anything that is not a regular file are refused; a file that is not there is a
    ``MissingFile``. ``digest`` gives a file's SHA-256 and size (the service passes one that remembers)."""
    entries = []
    for path in paths:
        relative_path(path)
        file = root / path
        if file.is_symlink() or not file.is_file():
            message = f'{path} is missing or not a regular file'
            if not file.is_symlink() and not file.exists():
                raise MissingFile(message, [path])
            raise PackageError(message)
        if progress:
            progress(path)
        value, size = digest(file)
        entries.append(FileEntry(path, size, value))
    return tuple(entries)


def _home_paths(root: pathlib.Path, paths: list[str]) -> list[str]:
    found = []
    for path in paths:
        if path.endswith('.json'):
            count = len(HOME_PATH.findall((root / path).read_bytes()))
            if count:
                found.append(f'{path} ({count})')
    return found


def _candidate(name: str, kind: str, root: pathlib.Path, build: Callable[[], dict[str, Any]], version: str,
               progress: Optional[Callable[[str], None]]) -> Candidate:
    candidate = Candidate(name, kind)
    try:
        spec = build()
        files = hash_files(root, spec['files'], progress)
        for entry in files:
            expected = spec.get('expect', {}).get(entry.path)
            if expected is not None and expected != entry.sha256:
                raise PackageError(f'{entry.path} differs from the SHA-256 its package records')
        candidate.manifest = Manifest(name, version, kind, spec['description'], ACCEPTS_CODE, files,
                                      tuple(spec.get('requires', ())), tuple(spec['licenses']), tuple(spec.get('notes', ())))
        candidate.home_paths = _home_paths(root, spec['files'])
    except PackageError as error:
        candidate.problems.append(str(error))
    except OSError as error:
        candidate.problems.append(f'{error.filename or name}: {error.strerror}')
    return candidate


def _base(root: pathlib.Path) -> dict[str, Any]:
    bundle = read_bundle(root)
    records = bundle['files']
    for record in records:
        file = root / relative_path(record['path'])
        if not file.is_file() or file.stat().st_size != record['size_bytes']:
            raise PackageError(f'{record["path"]} is missing or differs from data/manifest.json')
    return {
        'files': bundle_paths(bundle),
        'expect': {record['path']: record['sha256'] for record in records},
        'description': f'Base data bundle {bundle["bundle_id"]}: the Ernie FEM mesh, the frozen forward bank, '
                       'candidate geometry, scalp mappings, source arrays and the supplied result records.',
        'licenses': [dict(ERNIE, applies_to=['all files except data/SOURCES.md']),
                     {'source': 'EEGLayoutLab', 'license': 'GPL-3.0-only', 'applies_to': ['data/SOURCES.md']}],
        'notes': [CODE, 'The per-file sources and roles are in data/manifest.json of the matching code release.'],
    }


def _nominal(root: pathlib.Path) -> dict[str, Any]:
    pointer = _read_json(root, NOMINAL_POINTER)
    files = pointed_paths(NOMINAL_POINTER, pointer)
    _checked_table(root, NOMINAL_POINTER, pointer, files[1])
    return {
        'files': files, 'requires': ['base'],
        'description': 'Scalp-node superposition table of the nominal Ernie model: evaluation of new coordinates '
                       'without a FEM solve.',
        'licenses': [dict(ERNIE, applies_to=['all files'])], 'notes': [CODE],
    }


def _scenario(root: pathlib.Path, scenario: str) -> dict[str, Any]:
    pointer_path = scenario_pointer(scenario)
    pointer = _read_json(root, pointer_path)
    files = pointed_paths(pointer_path, pointer)
    _checked_table(root, pointer_path, pointer, files[1])
    return {
        'files': files, 'requires': ['base', 'scalp-node-table'],
        'description': f'Scalp-node table of the Ernie model under the conductivity scenario {scenario} '
                       '(configs/conductivity_scenarios.json).',
        'licenses': [dict(ERNIE, applies_to=['all files'])], 'notes': [CODE],
    }


def _head(root: pathlib.Path, head_id: str) -> dict[str, Any]:
    base = head_directory(head_id)
    require_head_files(root, head_id)
    package = _read_json(root, f'{base}/package.json')
    if package.get('head_id') != head_id:
        raise PackageError(f'{base}/package.json names head {package.get("head_id")!r}')
    recorded = package.get('files') or {}
    expect = {f'{base}/{name}': recorded.get(name) for name in HEAD_FILES if name.endswith('.npz')}
    if None in expect.values():
        raise PackageError(f'{base}/package.json does not record every array file')
    files, table = head_paths(root, head_id)
    _checked_table(root, f'{base}/{HEAD_TABLE}', table, files[-3])
    dataset = package.get('dataset') or {}
    if dataset.get('name') == 'IXI':
        licenses = [dict(IXI, subject=dataset.get('subject', ''),
                         applies_to=['all files: segmentation, scalp, sources, admissibility and table of this subject']),
                    dict(ERNIE, applies_to=[f'{base}/mapping.npz: Ernie scalp positions mapped onto this head'])]
        notes = [CODE, 'Open question before publication: this package combines IXI-derived data (CC BY-SA 3.0, '
                       'ShareAlike) with an Ernie-derived mapping (CC BY-NC 4.0, NonCommercial). One licence for '
                       'the whole package needs a decision; the two terms are not compatible as one adaptation.']
    else:
        licenses = [dict(ERNIE, applies_to=['all files'])]
        notes = [CODE, 'Ernie packaged with the cross-head protocol (head-package source sampling).']
    return {
        'files': files, 'requires': ['base'], 'expect': expect,
        'description': f'Head package {head_id} ({dataset.get("name", "")} {dataset.get("subject", "")}) with its '
                       'scalp-node table, for cross-head evaluation.',
        'licenses': licenses, 'notes': notes,
    }


def discover(root: pathlib.Path, version: str = '1.0.0', only: Optional[set[str]] = None,
             progress: Optional[Callable[[str], None]] = None) -> list[Candidate]:
    """Every package of ``root``, complete or not; ``only`` restricts the names that are hashed."""
    plans: list[tuple[str, str, Callable[[], dict[str, Any]]]] = [
        (BASE, 'base', lambda: _base(root)),
        (NOMINAL, 'scalp-node-table', lambda: _nominal(root)),
    ]
    scenarios = root / 'results/v2/scalp_node_table_scenarios'
    if scenarios.is_dir():
        for entry in sorted(scenarios.iterdir()):
            if entry.is_dir() and SCENARIO.match(entry.name):
                plans.append((scenario_name(entry.name), 'conductivity-scenario-table',
                              lambda name=entry.name: _scenario(root, name)))
    heads = root / 'results/v2/heads'
    if heads.is_dir():
        for entry in sorted(heads.iterdir()):
            if entry.is_dir() and HEAD_ID.match(entry.name):
                plans.append((head_name(entry.name), 'head', lambda name=entry.name: _head(root, name)))
    return [_candidate(name, kind, root, build, version, progress)
            for name, kind, build in plans if only is None or name in only]
