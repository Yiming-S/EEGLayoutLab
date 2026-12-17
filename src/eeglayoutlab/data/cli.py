"""``eeglayoutlab data list|verify|install|compose|remove|build``.

- ``list``: the installed packages, their size and the packages they still need.
- ``verify [NAME ...]``: checks the size and SHA-256 of every installed file and reports unlisted files; exit 1 when
  anything differs.
- ``install [NAME ...] [--examples] [--from URL|DIR] [--root R] [--no-compose]``: installs packages by name from the
  release index ``data/packages.json`` (defaulting to ``base`` and ``scalp-node-table``, with ``--examples`` adding
  the eleven heads of example 3), resolving dependencies, checking manifest SHA-256 digests and ``base`` against
  ``data/manifest.json``. The index and the bundle list are resources of the package, read for ``R`` as
  ``adapters.resources`` reads them (phase 4, slice 13, step 4: ``R/src``'s copies when R holds the package, else
  this package's). An installed package is read where it is, by the service and by its workers (phase 4, slice 9),
  so nothing is placed in ``R`` unless ``--compose`` is passed. Also accepts a single manifest path or
  ``https://``/``file://`` URL for backwards compatibility.
- ``compose [NAME ...] [--root R]``: places the files of installed packages in a scientific root (by default the
  checkout that holds this package), as hard links or checked copies. A root that is not writable is refused (exit
  2), as ``serve`` refuses it. Compose is a checkout's tool: the installed form, which reads its packages where they
  are installed, is refused (exit 2) before anything is checked or installed, also by ``install --compose`` (phase 4,
  slice 13, step 4).
- ``remove NAME``: removes an installed package.
- ``build --root R --out DIR [--archive NAME ...] [--digest-archives] [--url-base URL [--unpublished NAME ...]]``: the
  author side; writes a manifest for every complete package of ``R``, the archives asked for, ``packages.json`` (no
  URL for an ``--unpublished`` package), ``catalog.json`` and ``report.md`` (sizes against the Zenodo record limits).

Exit status (plan 0007, S4): 0 done; 1 when it failed once it began (a download, an archive, a digest, a file that
cannot be read or written, a path that conflicts, a package that differs from its manifest); 2 when it is refused
before it begins (``Refusal``: a package that does not exist or is not installed, a package index that cannot be read,
a package that does not accept this code, a root that cannot be used or written, a package that is not published and
is asked for without ``--from``, a package that is installed and damaged, a store that another install or removal
holds: ``store.StoreBusy``) and for a usage error. ``install`` holds the store's lock from its first package to its
last (and through ``--compose``), so another install or removal is refused only before it has installed anything.
``install`` and ``remove`` stopped by SIGTERM delete what they had begun to write, as on Ctrl-C, say what was done
(``Terminated``: the packages this install installed and the one it was installing, which was not; whether the
package removed is still installed, and the folder a removal left; that placing files with ``--compose`` is
incomplete, and the ``compose`` command that completes it) and exit 143.

What an install decides before anything is installed: each package asked for (with the packages it needs) exists and
accepts this code; one that is not installed has a download URL, or ``--from`` names a mirror; one that is installed
has every file of its manifest, of the manifest's size (``Store.size_problems``; ``verify`` checks the SHA-256 too).
A damaged one is never called "already installed": the refusal, like ``verify``, gives the command that repairs it
(``repair_command``: ``eeglayoutlab data remove NAME && eeglayoutlab data install NAME``, with the ``--data-dir``,
``--root`` and ``--index`` the command was given, and ``--from`` when the package has no URL; for a package that is
not in the index, removing it and installing it again as it was installed). ``verify`` takes no root: it reads the
index of the default root, as ``install`` does without ``--root``. ``list`` and ``verify`` also report the
directories an install or removal left (``Store.leftovers``), with their size: the deletable ones, which the next
install or removal deletes (or, where the store's lock does not work, which are to be deleted by hand, by path), and
the ones that may belong to an install or removal that is still running.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import pathlib
import shlex
import signal
import sys
import threading
from typing import Any, Iterator, Optional
import urllib.parse

from . import catalog
from . import compose as composing
from . import index as indexing
from .archive import archive_digest, archive_size, write_archive
from .manifest import Manifest, PackageError, accepts
from .store import (
    ArchiveDamaged, Installed, Store, StoreBusy, code_version, data_dir, host_tag, read_source,
)

# Zenodo's default limits per record (https://help.zenodo.org/docs/deposit/create-new-upload/,
# https://about.zenodo.org/policies/): 50 GB and 100 files; larger quotas are granted case by case.
ZENODO_RECORD_BYTES = 50 * 10**9
ZENODO_RECORD_FILES = 100
# The default root, in both forms (jobs.runtime.repository_root).
ROOT_HELP = ('scientific root (default: EEG_REPOSITORY_ROOT, else the checkout that holds this package, else the '
             "installed package's resources)")


def add_commands(commands: Any) -> None:
    """``data`` and its actions on ``commands``. Each parser refuses a prefix of an option (``allow_abbrev``, plan 0007,
    S5), also when ``commands`` makes parsers that would accept one (this module's ``main``)."""
    data = commands.add_parser('data', help='install, list, verify and remove data packages', allow_abbrev=False,
                               description='Data packages in the user data directory (EEGLAYOUTLAB_DATA_DIR).')
    data.add_argument('--data-dir', metavar='D', help='data directory (default: the platform user data directory)')
    actions = data.add_subparsers(dest='data_command', required=True, metavar='ACTION')
    actions.add_parser('list', help='list installed packages', allow_abbrev=False)
    verify = actions.add_parser('verify', help='check installed files against their manifests', allow_abbrev=False)
    verify.add_argument('names', nargs='*', metavar='NAME')
    install = actions.add_parser('install', help='install packages by name from data/packages.json or from a manifest',
                                 allow_abbrev=False)
    install.add_argument('targets', nargs='*', metavar='NAME',
                         help='package names (default: base and scalp-node-table), or a single manifest path/URL')
    install.add_argument('--examples', action='store_true',
                         help='also install head-ernie_xh and the ten IXI heads of example 3')
    install.add_argument('--from', dest='mirror', metavar='URL|DIR',
                         help='mirror directory or https:///file:// base URL holding manifests and archives')
    install.add_argument('--index', metavar='FILE',
                         help="package index file (default: the package's data/packages.json for R)")
    install.add_argument('--root', metavar='R', help=ROOT_HELP)
    install.add_argument('--from-root', metavar='R', help='copy package files from this scientific root instead')
    install.add_argument('--compose', action='store_true',
                         help='also place the installed packages in R, a checkout, afterwards (not needed to run: '
                              'installed packages are read where they are)')
    install.add_argument('--no-compose', action='store_true',
                         help='do not compose into R (the default; kept for scripts that pass it)')
    install.add_argument('--copy', action='store_true', help='copy files instead of hard-linking when composing')
    install.add_argument('--any-code-version', action='store_true',
                         help='install even when the manifest does not accept this code version')
    compose = actions.add_parser('compose', help='place installed packages in a scientific root', allow_abbrev=False,
                                 description='Places the files of installed packages at their paths in a scientific '
                                 'root: hard links when possible, else checked copies. Nothing is written while a '
                                 'path conflicts. The root is a checkout: the installed application reads its '
                                 'packages where they are installed, and is refused.')
    compose.add_argument('names', nargs='*', metavar='NAME',
                         help='packages (default: every installed package); the packages they need are added')
    compose.add_argument('--root', metavar='R', help=ROOT_HELP)
    compose.add_argument('--copy', action='store_true', help='copy the files instead of hard-linking them')
    compose.add_argument('--dry-run', action='store_true', help='report what would be done and write nothing')
    remove = actions.add_parser('remove', help='remove an installed package', allow_abbrev=False)
    remove.add_argument('name', metavar='NAME')
    build = actions.add_parser('build', help='write manifests, packages.json and archives for a scientific root',
                               allow_abbrev=False)
    build.add_argument('--root', required=True, metavar='R', help='scientific root holding data/ and results/v2/')
    build.add_argument('--out', required=True, metavar='DIR', help='output directory')
    build.add_argument('--version', default='1.0.0', metavar='V', help='version of every package (default 1.0.0)')
    build.add_argument('--only', action='append', metavar='NAME', help='only this package (repeatable)')
    build.add_argument('--archive', action='append', default=[], metavar='NAME',
                       help='also write the archive of this package (repeatable)')
    build.add_argument('--digest-archives', action='store_true',
                       help='record deterministic archive sizes and SHA-256s in manifests without writing .tar files')
    build.add_argument('--url-base', metavar='URL',
                       help='https:// or file:// base URL recorded for each manifest in packages.json')
    build.add_argument('--unpublished', action='append', default=[], metavar='NAME',
                       help='record no URL for this package, which is not published yet (repeatable)')


class Refusal(PackageError):
    """What a command refuses before it begins (exit status 2; plan 0007, S4): a package it names that does not
    exist (``install``) or is not installed (``remove``, ``compose``), a package index that cannot be read, a package
    that does not accept this code, a root that cannot be used. What fails once it began is a ``PackageError`` or an
    ``OSError`` (exit status 1)."""


class Terminated(BaseException):
    """SIGTERM during an install or a removal: raised where the process is, so that what it had begun to write is
    deleted (``Store.install``'s cleanup), as for Ctrl-C. The command that catches it raises it again with what it had
    done, which ``run`` prints."""


@contextlib.contextmanager
def _terminate_as_interrupt() -> Iterator[None]:
    """SIGTERM raises ``Terminated`` while the block runs, when this is the main thread and SIGTERM has its default
    action (a process that handles it already keeps its handler); the action is restored afterwards."""
    if (threading.current_thread() is not threading.main_thread()
            or signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL):
        yield
        return

    def terminated(signum: int, frame: Any) -> None:
        raise Terminated()

    signal.signal(signal.SIGTERM, terminated)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def index_state(pkg_index: Optional[indexing.DataIndex], name: str) -> str:
    """What the package index says of package ``name``: ``published`` (it and every package it needs have a download
    URL), ``unpublished``, ``absent`` (not in the index) or ``unknown`` (no index could be read, ``pkg_index`` is
    ``None``, or it cannot resolve the package)."""
    if pkg_index is None:
        return 'unknown'
    if name not in pkg_index.by_name:
        return 'absent'
    try:
        return 'published' if all(entry.urls for entry in pkg_index.resolve([name])) else 'unpublished'
    except PackageError:
        return 'unknown'


def repair_command(name: str, state: str = 'published', *, mirror: Optional[str] = None,
                   executable: str = 'eeglayoutlab', data_dir: Optional[str] = None, root: Optional[str] = None,
                   index: Optional[str] = None, target: Optional[str] = None,
                   placeholder: str = '<URL|DIR>') -> str:
    """The command that replaces an installed package that is damaged: remove it, then install it again, both with
    the options that chose the store (``--data-dir``) and, on the install, the root and the index (``--root``,
    ``--index``) when they were given. ``state`` is ``index_state``'s: an ``unpublished`` package is installed from
    ``mirror``, else from ``--from`` and ``placeholder``; an ``absent`` one (not in this version's index) is to be
    installed again as it was installed; with an ``unknown`` index the command adds ``--from`` only as a note.
    ``target`` is what ``install`` was given instead of the name (a manifest path or URL)."""
    data = f'{executable} data' + (f' --data-dir {shlex.quote(str(data_dir))}' if data_dir else '')
    remove = f'{data} remove {name}'
    if state == 'absent' and target is None:
        return f"{remove}, then install it again as it was installed (it is not in this version's package index)"
    install = f'{data} install {shlex.quote(target) if target else name}'
    install += f' --root {shlex.quote(str(root))}' if root else ''
    install += f' --index {shlex.quote(str(index))}' if index and target is None else ''
    if mirror:
        install += f' --from {shlex.quote(mirror)}'
    elif state == 'unpublished' and target is None:
        install += f' --from {placeholder}'
    command = f'{remove} && {install}'
    if state == 'unknown' and not mirror and target is None:
        command += f' (add --from {placeholder} if it is not published)'
    return command


def _default_index() -> Optional[indexing.DataIndex]:
    """The package index of the default root (``EEG_REPOSITORY_ROOT``, else the checkout, else the installed
    package's resources), which ``install`` reads without ``--root``; ``None`` when it cannot be read."""
    try:
        return indexing.load_index(_resource('data/packages.json', _resolve_root(None)))
    except (PackageError, ValueError, OSError):
        return None


def _report_leftovers(store: Store) -> None:
    """Names the staging and removal directories of ``packages`` with their size (``Store.leftovers``): those left by
    an interrupted install or removal, which the next one deletes where the store's lock works (elsewhere they are
    named by path, to be deleted by hand), and those that may belong to one that is still running."""
    leftovers = store.leftovers()
    deletable = [item for item in leftovers if item.deletable]
    in_use = [item for item in leftovers if not item.deletable]
    if deletable:
        total = _size(sum(item.size for item in deletable))
        if store.lock_works():
            print(f'{len(deletable)} folder(s) left by an interrupted install or removal, {total}; the next '
                  'eeglayoutlab data install or remove deletes them:')
            for item in deletable:
                print(f'  {item.path.name}  {_size(item.size)}')
        else:
            print(f'{len(deletable)} folder(s) left by an interrupted install or removal, {total}; the lock of this '
                  'data directory does not work here, so delete them by hand once no eeglayoutlab data install or '
                  'remove is running:')
            for item in deletable:
                print(f'  {item.path}  {_size(item.size)}')
    if in_use:
        print(f'{len(in_use)} folder(s) of an install or removal that may still be running, '
              f'{_size(sum(item.size for item in in_use))}; they are left alone:')
        for item in in_use:
            print(f'  {item.path.name}  {_size(item.size)}')


def _size(count: int) -> str:
    for unit, scale in (('GB', 10**9), ('MB', 10**6), ('kB', 10**3)):
        if count >= scale:
            return f'{count / scale:.2f} {unit}'
    return f'{count} B'


def _is_manifest_target(target: str) -> bool:
    scheme = urllib.parse.urlsplit(target).scheme
    if scheme in ('https', 'http', 'file', 'ftp'):
        return True
    return '/' in target or '\\' in target or target.endswith('.json')


def run(args: argparse.Namespace) -> int:
    store = Store(pathlib.Path(args.data_dir).expanduser() if args.data_dir else data_dir())
    try:
        if args.data_command == 'list':
            return _list(store)
        if args.data_command == 'verify':
            return _verify(store, args.names, args)
        if args.data_command == 'install':
            with _terminate_as_interrupt():
                return _install(store, args)
        if args.data_command == 'compose':
            return _compose(store, args)
        if args.data_command == 'remove':
            current = store.find(args.name)
            if current is None:
                raise Refusal(f'{args.name} is not installed')
            shared = composing.shared_files(current)
            try:
                with _terminate_as_interrupt():
                    removed = store.remove(args.name)
            except Terminated:
                raise Terminated(_stopped_removal(store, current)) from None
            print(f'Removed {removed.manifest.stem}.')
            if shared:
                print(f'{shared} of its files are still hard-linked elsewhere, for example in a composed root; '
                      'their space is freed when those links are deleted.')
            return 0
        if args.data_command == 'build':
            return _build(args)
    except Terminated as stopped:
        _say(f'eeglayoutlab data: terminated: {str(stopped) or "nothing was installed or removed"}')
        return 143
    except (Refusal, StoreBusy) as error:
        _say(f'eeglayoutlab data: {error}')
        return 2
    except PackageError as error:
        _say(f'eeglayoutlab data: {error}')
        return 1
    except OSError as error:
        _say(f'eeglayoutlab data: {error.filename or ""}: {error.strerror or error}')
        return 1
    _say(f'eeglayoutlab data: unknown action {args.data_command}')
    return 2


def _list(store: Store) -> int:
    installed = store.installed()
    print(f'Data directory: {store.root}')
    if not installed:
        print('No packages are installed.')
        _report_leftovers(store)
        return 0
    names = {item.manifest.name for item in installed}
    for item in installed:
        manifest = item.manifest
        missing = [name for name in manifest.requires if name not in names]
        need = f'  needs {", ".join(missing)}' if missing else ''
        print(f'{manifest.name}  {manifest.version}  {manifest.kind}  {_size(manifest.total_size)}  '
              f'{len(manifest.files)} files{need}')
    _report_leftovers(store)
    return 0


def _stopped_removal(store: Store, current: Installed) -> str:
    """What a removal stopped by SIGTERM did: the package is still installed (it had not been moved away), or it is
    not, and the folder its files were moved to is left, to be deleted by the next install or removal (by hand where
    the store's lock does not work)."""
    stem = current.manifest.stem
    if store.find(current.manifest.name) is not None:
        return f'{stem} is still installed; nothing was removed'
    prefix = f'.removing-{stem}-{host_tag()}-{os.getpid()}-'
    left = [item.path for item in store.leftovers() if item.path.name.startswith(prefix)]
    if not left:
        return f'{stem} was removed'
    advice = ('the next eeglayoutlab data install or remove deletes it' if store.lock_works()
              else 'delete it by hand once no eeglayoutlab data install or remove is running')
    return f'{stem} is no longer installed; the folder its files were moved to, {left[0]}, is left, and {advice}'


def _verify(store: Store, names: list[str], args: argparse.Namespace) -> int:
    results = store.verify(names or None, on_file=None)
    if not results:
        print(f'No packages are installed in {store.root}.')
        _report_leftovers(store)
        return 0
    failed = 0
    stems = {item.manifest.stem: item.manifest.name for item in store.installed()}
    pkg_index: Any = ()  # read once, when a repair is to be said
    for label, problems in results.items():
        if problems:
            failed += 1
            print(f'{label}: {len(problems)} problem(s)')
            for problem in problems:
                print(f'  {problem}')
            # A package whose files differ from its readable manifest is repaired by installing it again, as the
            # index of the default root (``install`` without ``--root``) says it is installed.
            if label in stems:
                if pkg_index == ():
                    pkg_index = _default_index()
                name = stems[label]
                print(f'  repair: {repair_command(name, index_state(pkg_index, name), data_dir=args.data_dir)}')
        else:
            print(f'{label}: intact')
    _report_leftovers(store)
    return 1 if failed else 0


def _damaged(store: Store, current: Installed, command: str) -> Optional[str]:
    """Why ``current`` cannot be called installed, with ``command``, which repairs it (``repair_command``), or
    ``None`` when every file of its manifest is there with its size."""
    problems = store.size_problems(current)
    if not problems:
        return None
    shown = '; '.join(problems[:3]) + (f'; {len(problems) - 3} more' if len(problems) > 3 else '')
    return (f'{current.manifest.stem} is installed but damaged ({shown}); nothing was installed. Repair it with: '
            f'{command}')


def _data_command(args: argparse.Namespace) -> str:
    """``eeglayoutlab data`` with the ``--data-dir`` the command was given."""
    return 'eeglayoutlab data' + (f' --data-dir {shlex.quote(args.data_dir)}' if args.data_dir else '')


def _archive_advice(error: ArchiveDamaged, args: argparse.Namespace, installed: list[str]) -> ArchiveDamaged:
    """``error`` advising the install by name from another mirror with the options this command was given, and
    naming the packages it ``installed`` before."""
    command = f'{_data_command(args)} install {error.name}'
    command += f' --root {shlex.quote(args.root)}' if getattr(args, 'root', None) else ''
    command += f' --index {shlex.quote(args.index)}' if getattr(args, 'index', None) else ''
    return ArchiveDamaged(error.name, error.stem, error.location, error.detail, f'{command} --from <URL|DIR>',
                          tuple(installed))


class _Done:
    """What an install command has done, for the message of a SIGTERM (``Terminated``): the packages it installed,
    the one it was installing, the ones after it, and whether it was placing files in a root (``--compose``)."""

    def __init__(self, store: Store, args: argparse.Namespace, root: Optional[pathlib.Path], stems: list[str]):
        self.store, self.args, self.root, self.stems = store, args, root, stems
        self.installed: list[str] = []
        self.skipped: list[str] = []
        self.current: Optional[Manifest] = None
        self.composing: Optional[list[str]] = None

    def stopped(self) -> str:
        done, current = list(self.installed), self.current
        if current is not None:
            now = self.store.find(current.name)  # renamed into place just before the signal: it is installed
            if (now is not None and now.manifest.version == current.version
                    and now.manifest.content_sha256 == current.content_sha256):
                done.append(current.stem)
                current = None
        parts = []
        if self.composing is not None:
            command = (f'{_data_command(self.args)} compose {" ".join(self.composing)} '
                       f'--root {shlex.quote(str(self.root))}')
            parts.append(f'placing the files of the installed packages in {self.root} is incomplete; {command}'
                         f'{" --copy" if self.args.copy else ""} completes it')
        elif current is not None:
            parts.append(f'{current.stem} was not installed (its partial files were deleted)')
        parts.append(f'this command installed {", ".join(done)}' if done else 'this command installed no package')
        later = [stem for stem in self.stems if stem not in done and stem not in self.skipped
                 and (current is None or stem != current.stem)]
        if later and self.composing is None:
            parts.append(f'not installed either: {", ".join(later)}')
        return '; '.join(parts)


class _Meter:
    def __init__(self, total: int):
        self.total, self.done, self.shown = total, 0, -1

    def __call__(self, count: int) -> None:
        self.done += count
        percent = self.done * 100 // max(self.total, 1)
        if percent // 10 != self.shown // 10:
            self.shown = percent
            _say(f'  {percent}%')


def _resolve_root(explicit: Optional[str]) -> pathlib.Path:
    from ..jobs import nodepath
    from ..jobs.runtime import repository_root
    return pathlib.Path(repository_root(nodepath.resolve(explicit) if explicit else None))


def _should_auto_compose(root: pathlib.Path, args: argparse.Namespace) -> bool:
    # Since phase 4, slice 9 the service and its workers read an installed package in the store, in every form:
    # a root is composed only when it is asked for.
    return bool(args.compose) and not args.no_compose


def _installed_refusal(root: pathlib.Path) -> Optional[str]:
    """Why ``compose`` refuses ``root``, or ``None``: the installed form, whose root is no checkout to place data in
    (phase 4, slice 13, step 4; decision 5: compose is a checkout's tool). It is asked before any write check."""
    from ..jobs.runtime import installed_form

    if not installed_form(str(root)):
        return None
    return (f'{root} is the installed application, which reads its data packages where they are installed; compose '
            'places them in a checkout of EEGLayoutLab, named with --root.')


def _resource(name: str, root: pathlib.Path) -> pathlib.Path:
    """The resource ``name`` of the package for the root ``root`` (``adapters.resources``; phase 4, slice 13, step
    4): the package index and the bundle list are read there, not under the root."""
    from ..adapters import resources

    return pathlib.Path(resources.path(name, str(root)))


def _install_single_manifest(store: Store, manifest_arg: str, args: argparse.Namespace) -> int:
    from ..jobs.runtime import unwritable_root

    root: Optional[pathlib.Path] = None
    auto_compose = False
    if args.root or args.compose or not args.no_compose:
        try:
            root = _resolve_root(args.root)
            auto_compose = _should_auto_compose(root, args)
        except ValueError as error:
            # A root that is named (``--root``, or ``EEG_REPOSITORY_ROOT`` set and not empty, which acts as
            # ``--root``) and cannot be used is refused; one only looked for is not needed to install a manifest.
            if args.root or args.compose or os.environ.get('EEG_REPOSITORY_ROOT'):
                raise Refusal(str(error)) from None
            root = None

    if auto_compose and root is not None:
        problem = _installed_refusal(root) or unwritable_root(str(root))
        if problem is not None:
            _say(f'eeglayoutlab data: {problem}')
            return 2

    source = read_source(manifest_arg)
    manifest = source.manifest
    if root is not None and manifest.name == 'base' and (args.root or auto_compose):
        indexing.verify_base_against_bundle(manifest, _resource('data/manifest.json', root))
    from_root = pathlib.Path(args.from_root).resolve() if args.from_root else None
    current = store.find(manifest.name)
    if (current is not None and current.manifest.version == manifest.version
            and current.manifest.content_sha256 == manifest.content_sha256):
        damaged = _damaged(store, current, repair_command(manifest.name, data_dir=args.data_dir, root=args.root,
                                                          target=manifest_arg))
        if damaged is not None:
            raise Refusal(damaged)
    if current is None:
        if from_root is None and manifest.archive is None:
            raise PackageError(f'{manifest.stem} is published without an archive; install it with --from-root')
        print(f'Installing {manifest.stem} ({_size(manifest.total_size)}, {len(manifest.files)} files) '
              f'into {store.root}', flush=True)
    done = _Done(store, args, root, [manifest.stem])
    with store.lock():  # for the whole command, through --compose
        try:
            done.current = manifest
            try:
                installed, written = store.install(source, from_root, check_code=not args.any_code_version,
                                                   progress=_Meter(manifest.total_size))
            except ArchiveDamaged as error:
                raise _archive_advice(error, args, done.installed) from error
            done.current = None
            if not written:
                done.skipped.append(manifest.stem)
                print(f'{manifest.stem} is already installed; run eeglayoutlab data verify {manifest.name} '
                      'to check it.')
            else:
                done.installed.append(manifest.stem)
                present = {item.manifest.name for item in store.installed()}
                missing = [name for name in manifest.requires if name not in present]
                print(f'Installed {manifest.stem} in {installed.path}.')
                if missing:
                    print(f'It is used together with {", ".join(missing)}, which is not installed.')

            if auto_compose and root is not None:
                done.composing = [manifest.name]
                return _compose_into(store, root, [manifest.name], copy=args.copy, dry_run=False)
            return 0
        except Terminated:
            raise Terminated(done.stopped()) from None


def _install(store: Store, args: argparse.Namespace) -> int:
    from ..jobs.runtime import unwritable_root

    targets = list(args.targets or [])
    if len(targets) == 1 and _is_manifest_target(targets[0]) and not args.examples and not args.mirror and not args.index:
        return _install_single_manifest(store, targets[0], args)
    if any(_is_manifest_target(t) for t in targets):
        _say('eeglayoutlab data: install takes package names from data/packages.json, or one manifest path/URL')
        return 2

    try:
        root = _resolve_root(args.root)
    except ValueError as error:
        _say(f'eeglayoutlab data: {error}')
        return 2

    auto_compose = _should_auto_compose(root, args)
    if auto_compose:
        problem = _installed_refusal(root) or unwritable_root(str(root))
        if problem is not None:
            _say(f'eeglayoutlab data: {problem}')
            return 2

    index_path = (pathlib.Path(args.index).expanduser().resolve() if args.index
                  else _resource('data/packages.json', root))
    try:  # what is decided before any package is installed refuses the command (exit status 2)
        pkg_index = indexing.load_index(index_path)

        requested: list[str] = list(targets) if targets else list(indexing.DEFAULT_PACKAGES)
        if args.examples:
            for name in indexing.examples_packages(root):
                if name not in requested:
                    requested.append(name)

        resolved = pkg_index.resolve(requested)
        if not args.any_code_version:
            ver = code_version()
            for entry in resolved:
                if not accepts(entry.accepts_code, ver):
                    raise PackageError(f'{entry.stem} needs code {entry.accepts_code}; this is {ver}')
        unpublished, damaged = [], []
        for entry in resolved:
            current = store.find(entry.name)
            if current is None:
                if not entry.urls and not args.mirror:
                    unpublished.append(entry.stem)
            elif current.manifest.version == entry.version and current.manifest.content_sha256 == entry.content_sha256:
                problem = _damaged(store, current, repair_command(
                    entry.name, index_state(pkg_index, entry.name), mirror=args.mirror, data_dir=args.data_dir,
                    root=args.root, index=args.index))
                if problem is not None:
                    damaged.append(problem)
        if damaged:
            raise PackageError('\n'.join(damaged))
        if unpublished:
            listed = ', '.join(unpublished)
            raise PackageError(
                f'{listed} {"is" if len(unpublished) == 1 else "are"} not published yet: data/packages.json has no '
                f'download URL for {"it" if len(unpublished) == 1 else "them"}. Nothing was installed; pass --from '
                '<URL|DIR> to install from a mirror or a local package directory.')
    except PackageError as error:
        raise Refusal(str(error)) from None

    from_root = pathlib.Path(args.from_root).resolve() if args.from_root else None
    total_needed = sum(entry.total_size for entry in resolved if store.find(entry.name) is None)
    if resolved:
        names_summary = ', '.join(entry.stem for entry in resolved)
        print(f'Packages ({len(resolved)}): {names_summary} ({_size(total_needed)} to download/extract)', flush=True)

    # The store is locked from the first package to the last, and through --compose (``Store.lock`` is reentrant):
    # another install or removal is refused before this one installed anything, and none runs between two packages.
    done = _Done(store, args, root, [entry.stem for entry in resolved])
    with store.lock():
        try:
            for entry in resolved:
                current = store.find(entry.name)
                if (current is not None and current.manifest.version == entry.version
                        and current.manifest.content_sha256 == entry.content_sha256):
                    if entry.name == 'base':
                        indexing.verify_base_against_bundle(current.manifest, _resource('data/manifest.json', root))
                    done.skipped.append(entry.stem)
                    print(f'{entry.stem} is already installed; run eeglayoutlab data verify {entry.name} to check it.',
                          flush=True)
                    continue
                if current is not None:
                    raise PackageError(f'{current.manifest.stem} is installed; remove it before installing '
                                       f'{entry.stem}')

                locations = pkg_index.manifest_locations(entry, args.mirror)
                last_error: Optional[PackageError] = None
                source = None
                for loc in locations:
                    try:
                        candidate_source = read_source(loc)
                        indexing.verify_manifest_against_index(candidate_source.manifest, candidate_source.raw_bytes,
                                                               entry)
                        source = candidate_source
                        break
                    except PackageError as err:
                        last_error = err
                if source is None:
                    assert last_error is not None
                    raise last_error

                manifest = source.manifest
                if manifest.name == 'base':
                    indexing.verify_base_against_bundle(manifest, _resource('data/manifest.json', root))
                if from_root is None and manifest.archive is None:
                    raise PackageError(f'{manifest.stem} is published without an archive; install it with --from-root')
                print(f'Installing {manifest.stem} ({_size(manifest.total_size)}, {len(manifest.files)} files) '
                      f'into {store.root}', flush=True)
                done.current = manifest
                try:
                    installed, written = store.install(source, from_root, check_code=not args.any_code_version,
                                                       progress=_Meter(manifest.total_size))
                except ArchiveDamaged as error:
                    raise _archive_advice(error, args, done.installed) from error
                done.current = None
                (done.installed if written else done.skipped).append(manifest.stem)
                print(f'Installed {manifest.stem} in {installed.path}.', flush=True)

            if auto_compose:
                done.composing = [entry.name for entry in resolved]
                return _compose_into(store, root, [entry.name for entry in resolved], copy=args.copy, dry_run=False)
            return 0
        except Terminated:
            raise Terminated(done.stopped()) from None


def _compose_into(store: Store, root: pathlib.Path, names: Optional[list[str]], *,
                  copy: bool, dry_run: bool) -> int:
    from ..jobs.runtime import unwritable_root

    if not (root / 'configs').is_dir():
        raise PackageError(f'{root} has no configs/ directory; compose into a checkout of EEGLayoutLab')
    problem = unwritable_root(str(root))
    if problem is not None:
        _say(f'eeglayoutlab data: {problem}')
        return 2
    work = composing.plan(store, root, names or None, on_hash=lambda path: _say(f'compare {path}'))
    if not work.packages:
        print(f'No packages are installed in {store.root}.')
        return 0
    print(f'Root: {root}')
    print('Packages: ' + ', '.join(item.manifest.stem for item in work.packages))
    for name, requirement in work.missing:
        print(f'{name} is used together with {requirement}, which is not installed.')
    print(f'{len(work.place)} file(s) to place ({_size(work.place_bytes)}), {len(work.present)} already in place.')
    if work.conflicts:
        print(f'Nothing was written: {len(work.conflicts)} path(s) conflict.')
        for conflict in work.conflicts:
            print(f'  {conflict}')
        return 1
    if dry_run:
        print('Dry run: nothing was written.')
        return 0
    outcome = composing.apply(work, copy=copy, progress=_Meter(work.place_bytes) if work.place else None)
    copied = f', {outcome.copied} cop{"y" if outcome.copied == 1 else "ies"} ({_size(outcome.copied_bytes)})' \
        if outcome.copied else ''
    print(f'Placed {outcome.linked + outcome.copied} file(s): {outcome.linked} hard link(s){copied}. '
          'They are read-only; eeglayoutlab data verify checks the installed files.')
    return 0


def _compose(store: Store, args: argparse.Namespace) -> int:
    try:
        root = _resolve_root(args.root)
    except ValueError as error:
        _say(f'eeglayoutlab data: {error}')
        return 2
    refusal = _installed_refusal(root)
    if refusal is not None:
        _say(f'eeglayoutlab data: {refusal}')
        return 2
    # A root that is no checkout, and a package that is not installed, are refused before anything is compared.
    if not (root / 'configs').is_dir():
        raise Refusal(f'{root} has no configs/ directory; compose into a checkout of EEGLayoutLab')
    try:
        composing._select(store, args.names or None)
    except PackageError as error:
        raise Refusal(str(error)) from None
    return _compose_into(store, root, args.names or None, copy=args.copy, dry_run=args.dry_run)


def _build(args: argparse.Namespace) -> int:
    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out).resolve()
    if not (root / 'results/v2').is_dir():
        raise PackageError(f'{root} has no results/v2 directory')
    out.mkdir(parents=True, exist_ok=True)
    only = set(args.only) if args.only else None
    wanted_archives = set(args.archive)
    if only is not None and not wanted_archives <= only:
        raise PackageError('--archive names a package that --only leaves out')
    candidates = catalog.discover(root, args.version, only, progress=lambda path: _say(f'hash {path}'))
    complete = {c.name for c in candidates if c.manifest is not None}
    if wanted_archives - complete:
        raise PackageError(f'cannot archive {", ".join(sorted(wanted_archives - complete))}: not a complete package')
    manifests: list[Manifest] = []
    for candidate in candidates:
        manifest = candidate.manifest
        if manifest is None:
            continue
        if manifest.name in wanted_archives:
            _say(f'archive {manifest.stem}.tar')
            size, digest = write_archive(root, manifest, out / f'{manifest.stem}.tar', _Meter(manifest.total_size))
            manifest = manifest.with_archive(f'{manifest.stem}.tar', size, digest)
        elif getattr(args, 'digest_archives', False):
            _say(f'digest archive {manifest.stem}.tar')
            size, digest = archive_digest(root, manifest, _Meter(manifest.total_size))
            manifest = manifest.with_archive(f'{manifest.stem}.tar', size, digest)
        (out / f'{manifest.stem}.json').write_text(manifest.dumps(), 'utf-8')
        manifests.append(manifest)
    ver = code_version()
    pkg_index = indexing.build_index(manifests, ver, url_base=getattr(args, 'url_base', None),
                                     unpublished=getattr(args, 'unpublished', []))
    (out / 'packages.json').write_text(pkg_index.dumps(), 'utf-8')
    summary = summarize(candidates, manifests, ver)
    (out / 'catalog.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', 'utf-8')
    (out / 'report.md').write_text(report(summary), 'utf-8')
    print(f'{len(manifests)} manifest(s), {len(wanted_archives)} archive(s), packages.json and the report are in {out}')
    for candidate in candidates:
        if candidate.problems:
            print(f'not packaged: {candidate.name}: {"; ".join(candidate.problems)}')
    return 0


def summarize(candidates: list[catalog.Candidate], manifests: list[Manifest], version: str) -> dict[str, Any]:
    by_name = {c.name: c for c in candidates}
    packages = []
    for manifest in manifests:
        archived = manifest.archive is not None
        packages.append({
            'name': manifest.name, 'version': manifest.version, 'kind': manifest.kind,
            'files': len(manifest.files), 'total_size': manifest.total_size,
            'content_sha256': manifest.content_sha256, 'requires': list(manifest.requires),
            'licenses': sorted({str(item.get('license')) for item in manifest.licenses}),
            'archive_size': manifest.archive['size'] if archived else archive_size(manifest),
            'archive_written': archived, 'home_paths': by_name[manifest.name].home_paths,
        })
    archives = sum(item['archive_size'] for item in packages)
    largest = max(packages, key=lambda item: item['archive_size'], default=None)
    return {
        'schema': 'eeglayoutlab-data-catalog/1', 'code_version': version,
        'packages': packages,
        'not_packaged': [{'name': c.name, 'problems': c.problems} for c in candidates if c.problems],
        'zenodo': {
            'record_limit_bytes': ZENODO_RECORD_BYTES, 'record_file_limit': ZENODO_RECORD_FILES,
            'all_archives_bytes': archives, 'all_files_in_one_record': 2 * len(packages),
            'fits_one_record': archives <= ZENODO_RECORD_BYTES and 2 * len(packages) <= ZENODO_RECORD_FILES,
            'largest_package': largest and {'name': largest['name'], 'archive_size': largest['archive_size']},
        },
    }


def report(summary: dict[str, Any]) -> str:
    zenodo = summary['zenodo']
    lines = [
        '# Data package sizes', '',
        f'Code version {summary["code_version"]}. Archive sizes are exact: written archives are measured, the '
        'others are computed from the manifest (uncompressed pax tar).', '',
        '| Package | Kind | Files | Data | Archive | Written | Licences | Home paths in JSON |',
        '| --- | --- | ---: | ---: | ---: | --- | --- | --- |',
    ]
    for item in summary['packages']:
        lines.append(f'| {item["name"]} | {item["kind"]} | {item["files"]} | {_size(item["total_size"])} | '
                     f'{_size(item["archive_size"])} | {"yes" if item["archive_written"] else "no"} | '
                     f'{", ".join(item["licenses"])} | {len(item["home_paths"]) or ""} |')
    lines += [
        '', f'All archives: {_size(zenodo["all_archives_bytes"])} in {len(summary["packages"])} archives '
        f'({zenodo["all_files_in_one_record"]} files with their manifests).', '',
        f'Zenodo accepts {_size(zenodo["record_limit_bytes"])} and {zenodo["record_file_limit"]} files per record. '
        + ('All packages together fit in one record. ' if zenodo['fits_one_record'] else
           'All packages together do not fit in one record. ')
        + (f'The largest package, {zenodo["largest_package"]["name"]}, is '
           f'{_size(zenodo["largest_package"]["archive_size"])}.' if zenodo['largest_package'] else ''),
    ]
    if summary['not_packaged']:
        lines += ['', 'Not packaged:', '']
        lines += [f'- {item["name"]}: {"; ".join(item["problems"])}' for item in summary['not_packaged']]
    return '\n'.join(lines) + '\n'


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog='eeglayoutlab', allow_abbrev=False)
    add_commands(parser.add_subparsers(dest='command', required=True))
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    sys.exit(main())
