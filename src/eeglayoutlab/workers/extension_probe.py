"""The probe of plugins (design 0006, section 3; plan 0006, slice 5): the worker that reads, in the interpreter that
computes, which plugins are installed, and loads one enabled plugin to form its identity and read its declaration.
The service and the command line start it through ``jobs.launch`` (``jobs.extensions``), as every worker is started,
with a time limit, one process for each entry they load, so that a plugin that breaks or hangs is refused alone.

It answers with one JSON object and one newline on the descriptor ``--answer-fd`` names (else its standard output),
which it does not leave open to any process it starts, and then ends at once (``os._exit``), so no thread, exit
handler or process of a plugin holds it; anything a plugin writes goes to standard error (standard output is pointed
there before anything is read). The service reads the answer as soon as it is whole, and never waits for a
descriptor to close (``jobs.extensions._run``). A probe that cannot answer exits with another status, and the
service reports ``probe_failed``.

- ``identify [--request FILE]``: the environment: ``prefix`` (``sys.prefix``, as a real path), ``path`` (the
  directories of the import path that exist, as real paths, in its order), ``started``, the modules a startup file
  imported (those imported before this worker ran that are neither the standard library's nor this code tree's,
  ``sitecustomize`` and what a path file's ``import`` line imported among them), and ``site``, the stamp of the path
  (``adapters.extensions.stamps.site``) and of those modules' files (their source and bytecode, by their bytes),
  which the service keys and keeps the catalog by. ``FILE`` (JSON) may name
  ``missing``, modules that kept answers found missing, and ``witnesses``, the witnesses of kept answers: the answer
  then has ``found``, each of those modules the import system now finds (as the resolver looks for a module, running
  no package), and ``stamps``, the stamp of each witness now (``null`` for one that is not a witness).
- ``stamp --request FILE``: ``stamps`` alone, of the ``witnesses`` of ``FILE``: the service's check, when it keeps
  an answer, that what the probe read is still what it was.
- ``list``: ``identify``'s ``prefix``, ``path``, ``site`` and ``started``, and every entry point of the groups
  ``eeglayoutlab.noise_models``, ``eeglayoutlab.metrics`` and ``eeglayoutlab.coordinate_formats`` that the first
  installation of each distribution on the import path declares (as ``importlib.metadata`` takes them), read from the
  metadata, importing nothing (``adapters.extensions.installed``): ``group``, ``name``, ``target``, ``distribution``
  (its normalized name), ``version`` (``None`` when the header cannot be read), ``location`` (the real path of its
  metadata) and ``source`` (the URL of the directory it was installed from, ``direct_url.json``'s ``dir_info``,
  editable or not; else ``None``); ``installed``, the names of every distribution on the import path; ``unreadable``,
  each distribution whose entry points cannot be read; and ``startup``, the real path of each path file (``.pth``) in
  a directory of the import path with a line that Python runs at every start of the interpreter (one that begins with
  ``import``, anywhere in the file, the lines split as Python 3.11 to 3.13 split them, a byte-order mark dropped)
  other than the line of an editable install's finder that the resolver reads (``import __editable___<name>_finder;
  __editable___<name>_finder.install()``), and other than setuptools' own ``distutils-precedence.pth`` when its bytes
  are exactly those setuptools writes (``SETUPTOOLS_PRECEDENCE``; the name alone is not enough). Such a line runs in
  every interpreter of the environment, before any plugin is considered: it is outside the plugin system, which keeps
  disabled code from being loaded through entry points only.
- ``resolve DISTRIBUTION GROUP NAME``: the resolver's reading of the entry (``adapters.extensions.resolver``), which
  imports nothing of the plugin: its report, its refusals and findings, what the files give of the entry
  (``resolved``) and its ``code_sha256`` when nothing is refused, the witnesses
  of its freshness (``files``, ``directories``, ``metadata``, ``missing``) and their ``stamp``.
- ``load DISTRIBUTION GROUP NAME --version V --location L [--source URL]``: loads one entry the person enabled, and
  forms its identity. The distribution must still be the one enabled (version, location, source), else ``disabled``
  with ``changed``. The resolver reads it first; a refusal is ``resolution`` with the resolver's code as ``detail``.
  A module of the plugin, or of a distribution it may import (not the runtime's), that was already imported when the
  probe started (a startup file imported it) is ``origin``: its code ran where no probe watched it (an editable
  install's finder, which its path file imports to map the modules, aside). Then, under a
  fresh, empty ``sys.pycache_prefix`` (``loader.fresh_bytecode``), the only ``EntryPoint.load()`` (``loader.load``)
  imports it: an exception is ``load``. The declaration document is read from the class
  (``loader.declaration_document``; ``declaration`` with ``detail`` ``declaration`` or ``method`` when it cannot be),
  for the service to check (``options.check_declaration``); reading it may run the plugin's code too (a descriptor,
  a metaclass), so what was imported is taken after it. What the import and the reading loaded is checked against
  what the resolver read (``origin``): every module of ``eeglayoutlab`` must come from the code tree this probe runs
  from, and ``resolver.audited`` must find no module outside the identity (a module of a distribution of the runtime,
  such as numpy, which ``eeglayoutlab.plugins`` imports, is the identity's ``runtime`` and is not counted; nor is a
  module that a distribution the plugin may run imported itself, told by who asked for it, which the block's finder
  records, ``loader.Verifier.asked``). The
  resolver then reads the entry again, and a different entry is ``changed_during_probe``. The entry is what the
  resolver read and the digest of the declaration document (``identity.declaration_sha256``; a document that cannot
  be written is ``declaration``). A loaded entry is ``ready``, with its ``entry``, ``code_sha256``,
  ``identity_sha256``, ``declaration``, the resolver's ``findings``, the witnesses, and ``modules``, each module the
  import loaded and its file.

  Every answer with a witness carries ``stamps``: the stamp of the witness (``adapters.extensions.stamps``) taken
  before the import and again at the end. The service keeps the answer under the first only when the two agree and
  its own stamp at the time it keeps the answer agrees too; else it loads the entry once more, and then refuses it
  with ``changed_during_probe``. The stamp is the probe's, of the files the probe read, never one taken later of
  files the probe did not read. Slice 7 forms the keys of its workers the same way: the identity and the stamp of
  what it was formed from, in the process that loads the plugin, before and after.

A ``load`` that resolved its entry and is about to import it first says so, in a line of its own before the
answer: ``{"preliminary": true, ...}`` (``PRELIMINARY``, the first member), with the witness, its ``stamps`` (taken
after the resolution and again then) and ``environments``. The service keeps a probe that then hangs or dies (a
``timeout``, a ``probe_failed``) under that line, as it keeps an answer: what it certifies is the bytes the failed run
resolved, so a fixed source is loaded again. A probe that ends before the line is kept by nothing.

``list`` and ``load`` answer with ``environments`` too: ``[start, end]``, each ``{path, site}`` as ``identify``
gives them, taken when the probe starts and again at its end (of the directories of the start, since a plugin may
change the process's ``sys.path``, which is not the environment). The service keeps an answer only when the two
agree with each other and with its own ``identify`` of the reading, under the probe's own (``jobs.extensions``).

Nothing here keys a calculation: the identity a job's key holds is read again when the key is formed (slice 7).
"""
import os
import sys

# The modules imported before this worker ran (the interpreter's start, its path files' import lines among them).
_STARTUP = frozenset(sys.modules)

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'
sys.dont_write_bytecode = True

import argparse
import codecs
import contextlib
import dataclasses
import json
import re
import stat
import sysconfig
from typing import Any, Iterator, NoReturn, Optional, Sequence

from eeglayoutlab.adapters.extensions import loader, stamps

SCHEMA = 'eeglayoutlab-extension-probe/1'
GROUPS = loader.GROUPS
HOST = 'eeglayoutlab'
# The longest message of a plugin's exception that is kept (it stays in the catalog and the command line's report).
MESSAGE_LIMIT = 500
# The line of setuptools' editable finder in a path file, which the resolver reads (``installed``).
_FINDER_LINE = re.compile(r'import[ \t]+(__editable___[A-Za-z0-9_]+_finder)[ \t]*;[ \t]*\1\.install\(\)[ \t]*')
_FINDER_MODULE = re.compile(r'__editable___[A-Za-z0-9_]+_finder')
_CHUNK = 1 << 20
# The longest beginning of a path file's line that is kept to judge it (an editable finder's line is far shorter; a
# longer line that begins with ``import`` is named).
_LINE_LIMIT = 4096
# The path file setuptools installs (the same bytes from setuptools 61 to 84), which only puts its own ``distutils``
# first: benign when a file of this name holds exactly these bytes.
# The member that marks the preliminary line of a load, first in it (``{"preliminary": true, ...``).
PRELIMINARY = 'preliminary'
SETUPTOOLS_PRECEDENCE = ('distutils-precedence.pth',
                         b"import os; var = 'SETUPTOOLS_USE_DISTUTILS'; enabled = os.environ.get(var, 'local') == "
                         b"'local'; enabled and __import__('_distutils_hack').add_shim(); \n")


def _real(path: str) -> str:
    return os.path.realpath(path)


def _inside(path: str, directory: str) -> bool:
    return path == directory or path.startswith(directory.rstrip(os.sep) + os.sep)


def _code_tree() -> str:
    """The directory that holds the ``eeglayoutlab`` this process runs (the workers' guard holds it to the one the
    service named)."""
    return os.path.dirname(os.path.dirname(_real(sys.modules[HOST].__file__)))


def _path() -> list[str]:
    path = []
    for entry in sys.path:
        try:
            directory = _real(entry or os.curdir)
        except (OSError, ValueError, TypeError):
            continue
        if os.path.isdir(directory) and directory not in path:
            path.append(directory)
    return path


def _request(path: Optional[str]) -> dict[str, Any]:
    if path is None:
        return {}
    with open(path, encoding='utf-8') as stream:
        value = json.load(stream)
    return value if isinstance(value, dict) else {}


def _witnessed(value: Any) -> bool:
    return isinstance(value, dict) and all(
        isinstance(value.get(key), list) and all(isinstance(item, str) for item in value[key])
        for key in ('files', 'directories', 'metadata', 'missing'))


_STARTED: Optional[list[tuple[str, Optional[str], Optional[str]]]] = None


def _standard_library() -> list[str]:
    places = {getattr(sys, '_stdlib_dir', None), sysconfig.get_path('stdlib'), sysconfig.get_path('platstdlib')}
    return sorted({_real(place) for place in places if place})


def _standard(name: str, file: Optional[str], places: Sequence[str]) -> bool:
    """Whether the module ``name`` imported from ``file`` is the standard library's: built in or frozen with a name
    of it, or from a file of its directories (not their ``site-packages``)."""
    if file is None:
        return name.split('.')[0] in sys.stdlib_module_names
    real = _real(file)
    for place in places:
        if _inside(real, place):
            return real[len(place):].lstrip(os.sep).split(os.sep, 1)[0] not in ('site-packages', 'dist-packages')
    return False


def started() -> list[tuple[str, Optional[str], Optional[str]]]:
    """The modules imported before this worker ran that are neither the standard library's nor this code tree's
    (what a startup file imported), each with the files it was imported from (``__file__``, ``__cached__``), as
    they were when this was first asked."""
    global _STARTED
    if _STARTED is None:
        places, tree, found = _standard_library(), _code_tree(), []
        for name in sorted(_STARTUP):
            if name == '__main__':
                continue
            module = sys.modules.get(name)
            file, cached = (getattr(module, key, None) for key in ('__file__', '__cached__'))
            file = file if isinstance(file, str) else None
            cached = cached if isinstance(cached, str) else None
            if name.split('.')[0] == HOST and file is not None and _inside(_real(file), tree):
                continue  # the code tree's, which the service stamps as the probe's code
            if module is not None and _standard(name, file, places):
                continue
            found.append((name, file, cached))
        _STARTED = found
    return _STARTED


def environment(path: Optional[Sequence[str]] = None) -> dict[str, Any]:
    """``path`` (else the import path now) and ``site``, its stamp and that of the files of the modules a startup
    file imported, by their bytes now."""
    path = _path() if path is None else list(path)
    modules = [[name, file and stamps.file(file), cached and stamps.file(cached)] for name, file, cached in started()]
    return {'path': path, 'site': stamps.digest([stamps.site(path), modules])}


def stamping(request: dict[str, Any]) -> list[Optional[str]]:
    """The stamp of each witness of ``request`` now."""
    witnesses = request.get('witnesses')
    return [stamps.witness(item) if _witnessed(item) else None
            for item in (witnesses if isinstance(witnesses, list) else ())]


def identify(request: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    request = request or {}
    here = environment()
    found = []
    missing = request.get('missing')
    if isinstance(missing, list) and missing:
        from eeglayoutlab.adapters.extensions import resolver

        specs = resolver._Specs()
        for name in missing:
            if isinstance(name, str):
                spec = specs(name)
                if spec is not None and not isinstance(spec, Exception):
                    found.append(name)
    return {'schema': SCHEMA, 'mode': 'identify', 'prefix': _real(sys.prefix), **here,
            'started': [name for name, _, _ in started()], 'found': found, 'stamps': stamping(request)}


def _chunks(path: str) -> Iterator[bytes]:
    """The bytes of a regular file in chunks, opened without blocking (a FIFO is not read); nothing for anything
    else."""
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOCTTY', 0))
    except OSError:
        return
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return
        while True:
            chunk = os.read(handle, _CHUNK)
            if not chunk:
                return
            yield chunk
    except OSError:
        return
    finally:
        os.close(handle)


def _runs(line: str, cut: bool) -> bool:
    """Whether ``site`` runs the path file's line (its beginning, ``cut`` when longer) other than as an editable
    install's finder."""
    return line.startswith(('import ', 'import\t')) and (cut or not _FINDER_LINE.fullmatch(line))


def runs_code(path: str) -> bool:
    """Whether the path file ``path`` has a line Python runs at start, read whole and streamed. Its lines are
    split at every boundary ``str.splitlines`` knows: 3.13 splits the text so, and 3.11 and 3.12 split it at
    ``\\n``, ``\\r`` and ``\\r\\n``, among them; a leading byte-order mark is dropped (3.13 reads
    ``utf-8-sig``)."""
    with contextlib.closing(_chunks(path)) as chunks:
        return _any_line_runs(chunks)


def _any_line_runs(chunks: Iterator[bytes]) -> bool:
    decoder = codecs.getincrementaldecoder('utf-8')('replace')
    line, cut, first = '', False, True
    while True:
        chunk = next(chunks, b'')
        text = decoder.decode(chunk, final=not chunk)
        if first and text:
            text, first = text[1:] if text.startswith('\ufeff') else text, False
        for part in text.splitlines(keepends=True):
            body = part.splitlines()[0] if part.splitlines() else ''
            if not cut:
                line += body
                if len(line) > _LINE_LIMIT:
                    line, cut = line[:_LINE_LIMIT], True
            if len(body) != len(part):  # the line ended
                if _runs(line, cut):
                    return True
                line, cut = '', False
        if not chunk:
            return _runs(line, cut)


def _setuptools_precedence(name: str, path: str) -> bool:
    exact = SETUPTOOLS_PRECEDENCE[1]
    if name != SETUPTOOLS_PRECEDENCE[0]:
        return False
    data = b''
    with contextlib.closing(_chunks(path)) as chunks:
        for chunk in chunks:
            data += chunk
            if len(data) > len(exact):
                return False
    return data == exact


def startup_files(path: Sequence[str]) -> list[str]:
    """The path files of ``path`` with a line Python runs at start, other than an editable finder's and setuptools'
    own (above)."""
    found = []
    for directory in path:
        for name in stamps.names(directory) or ():
            full = os.path.join(directory, name)
            if not name.endswith('.pth') or _setuptools_precedence(name, full) or not runs_code(full):
                continue
            if _real(full) not in found:
                found.append(_real(full))
    return found


def _source(found: Any) -> Optional[str]:
    """The URL of the directory ``found`` was installed from, editable or not (``direct_url.json``), else ``None``."""
    from eeglayoutlab.adapters.extensions import installed

    try:
        direct = found.direct()
    except installed.Unreadable:
        return None
    if direct and isinstance(direct.get('dir_info'), dict) and isinstance(direct.get('url'), str):
        return direct['url']
    return None


def listing() -> dict[str, Any]:
    from eeglayoutlab.adapters.extensions import installed

    start = environment()
    reading = installed.Environment()
    groups = {f'{HOST}.{group}': group for group in GROUPS}
    entries, unreadable = [], []
    for found in reading.installed:
        if not found.first:
            continue  # an earlier installation of the name hides it, as it does from importlib.metadata
        try:
            points = found.entry_points()
        except installed.Unreadable as error:
            unreadable.append({'distribution': found.name, 'message': str(error)[:MESSAGE_LIMIT]})
            continue
        ours = [(groups[group], name, target) for group, name, target in points if group in groups]
        if not ours:
            continue
        location, source = _real(found.metadata), _source(found)
        for group, name, target in ours:
            entries.append({'group': group, 'name': name, 'target': target, 'distribution': found.name,
                            'version': found.version, 'location': location, 'source': source})
    installed_names = sorted({found.name for found in reading.installed})
    startup = startup_files(start['path'])
    return {'schema': SCHEMA, 'mode': 'list', 'prefix': _real(sys.prefix), **start,
            'started': [name for name, _, _ in started()], 'entries': entries, 'installed': installed_names,
            'unreadable': unreadable, 'startup': startup, 'environments': [start, environment(start['path'])]}


def _witness(resolution: Any) -> dict[str, Any]:
    return {'files': list(resolution.files), 'directories': list(resolution.directories),
            'metadata': list(resolution.metadata), 'missing': list(resolution.missing)}


def _preloaded(resolution: Any, environment: Any) -> list[str]:
    """The modules of the plugin, or of a distribution it may import other than the runtime's, that were imported
    before this worker ran."""
    from eeglayoutlab.adapters.extensions import resolver

    watched = ({resolution.distribution} | set(resolution.allowed)) - resolver.RUNTIME
    found = []
    for module in sorted(_STARTUP):
        if _FINDER_MODULE.fullmatch(module):
            continue  # an editable install's finder, which its path file imports to map its modules (``installed``)
        if module in resolution.modules:
            found.append(module)
            continue
        file = getattr(sys.modules.get(module), '__file__', None)
        if isinstance(file, str) and {owner.name for owner in environment.owners(file)} & watched:
            found.append(module)
    return found


def _found(items: Sequence[Any]) -> list[dict[str, Any]]:
    return [dataclasses.asdict(item) for item in items]


def resolving(distribution: str, group: str, name: str) -> dict[str, Any]:
    from eeglayoutlab.adapters.extensions import resolver

    resolution = resolver.resolve(distribution, group, name)
    witness = _witness(resolution)
    stamp = stamps.witness(witness)
    formed = None if resolution.refusals else resolution.document()
    return {'schema': SCHEMA, 'mode': 'resolve', 'group': group, 'name': name,
            'distribution': resolution.distribution, 'version': resolution.version, 'report': resolution.report(),
            'refusals': _found(resolution.refusals), 'findings': _found(resolution.findings),
            'resolved': formed and formed['resolved'], 'code_sha256': formed and formed['code_sha256'],
            **witness, 'stamp': stamp}


def loading(distribution: str, group: str, name: str, version: str, location: str,
            source: Optional[str]) -> dict[str, Any]:
    from eeglayoutlab.adapters.extensions import identity, resolver

    start = environment()
    head = {'schema': SCHEMA, 'mode': 'load', 'group': group, 'name': name, 'distribution': distribution,
            'version': version}

    def ended(**found: Any) -> dict[str, Any]:
        """An answer with the environment of the probe's start and of its end."""
        return {**head, **found, 'environments': [start, environment(start['path'])]}

    reading = resolver.Environment()
    found = reading.first.get(distribution)
    if (found is None or found.version != version or _real(found.metadata) != location
            or _source(found) != source):
        return ended(status='disabled', reason='changed')
    resolution = resolver.resolve(distribution, group, name, environment=reading)
    witness = _witness(resolution)
    first = stamps.witness(witness)

    def answer(**found: Any) -> dict[str, Any]:
        """An answer with the witness and its stamps, before and now."""
        return ended(**found, **witness, stamps=[first, stamps.witness(witness)])

    if resolution.refusals:
        return answer(status='refused', reason='resolution', detail=resolution.refusals[0].code,
                      refusals=_found(resolution.refusals))
    preloaded = _preloaded(resolution, reading)
    if preloaded:
        return answer(status='refused', reason='origin',
                      message=(f'{", ".join(preloaded)} imported when the interpreter started (a startup file), '
                               'before the probe')[:MESSAGE_LIMIT])
    # What the import runs is resolved: said before it runs, so that a probe that hangs or dies in it is known by what
    # it resolved (``preliminary``, above).
    _send({PRELIMINARY: True, **answer()})
    with loader.fresh_bytecode() as prefix, loader.verified_sources({}) as finder:  # the finder records who asks
        before = set(sys.modules)
        try:
            plugin = loader.load(group, name, resolution.entry_point)
        except BaseException as error:  # whatever the plugin's import raises, SystemExit included, refuses it alone
            return answer(status='refused', reason='load', message=f'{type(error).__name__}: {error}'[:MESSAGE_LIMIT])
        try:
            document, refusal = loader.declaration_document(plugin, group)
        except BaseException as error:  # noqa: BLE001 - a reading that ends the process is the plugin's
            return answer(status='refused', reason='load', message=f'{type(error).__name__}: {error}'[:MESSAGE_LIMIT])
        # After the declaration is read: a descriptor or a metaclass imports when an attribute is read.
        loaded = loader.loaded_since(before)
    tree = _code_tree()
    outside = []
    for module, file in loaded:
        if module.split('.')[0] != HOST:
            continue
        places = [file] if file else list(getattr(sys.modules.get(module), '__path__', None) or [None])
        if not all(place and _inside(_real(place), tree) for place in places):
            outside.append(module)
    # A module of a distribution of the runtime (numpy, which the public interface imports) is the identity's
    # ``runtime`` member; every other module must be one the resolution names.
    counted = [(module, file) for module, file in loaded
               if file is None or not ({owner.name for owner in reading.owners(file)} & resolver.RUNTIME)]
    seen = [finding for finding in resolver.audited(resolution, counted, (), reading, ignored=[prefix],
                                                    asked=finder.asked)
            if finding.code == 'import']
    if outside or seen:
        messages = [f'{module}, a module of eeglayoutlab from outside the code tree' for module in outside]
        messages += [finding.message for finding in seen]
        return answer(status='refused', reason='origin', message='; '.join(messages)[:MESSAGE_LIMIT], modules=loaded)
    again = resolver.resolve(distribution, group, name, environment=resolver.Environment(reading.path))
    if again.refusals or again.resolved() != resolution.resolved():
        return ended(status='refused', reason='changed_during_probe', **_witness(again))
    if refusal is not None:
        return answer(status='refused', reason='declaration', detail=refusal[0], at=refusal[1])
    try:  # the entry's digest of the declaration document, as the host reads and writes it
        formed = identity.entry(resolution.resolved(), identity.declaration_sha256(document))
    except (ValueError, TypeError, RecursionError):
        return answer(status='refused', reason='declaration', detail='declaration', at='')
    return answer(status='ready', entry=formed, code_sha256=identity.code_sha256(formed),
                  identity_sha256=identity.identity_sha256(formed), declaration=document,
                  findings=_found(resolution.findings), modules=loaded)


_CHANNEL: Optional[int] = None


def _send(value: dict[str, Any]) -> None:
    """One line of JSON on the answer's descriptor."""
    data = (json.dumps(value, allow_nan=False) + '\n').encode('utf-8')
    while data:
        data = data[os.write(_CHANNEL, data):]


def main(argv: Optional[Sequence[str]] = None) -> NoReturn:
    parser = argparse.ArgumentParser(prog='python -m eeglayoutlab.workers.extension_probe',
                                     description='The plugins installed in this interpreter, and one loaded.')
    parser.add_argument('--answer-fd', type=int, help='the descriptor to answer on (default: standard output)')
    modes = parser.add_subparsers(dest='mode', required=True)
    modes.add_parser('identify').add_argument('--request')
    modes.add_parser('stamp').add_argument('--request', required=True)
    modes.add_parser('list')
    for mode in ('resolve', 'load'):
        command = modes.add_parser(mode)
        command.add_argument('distribution')
        command.add_argument('group', choices=GROUPS)
        command.add_argument('name')
        if mode == 'load':
            command.add_argument('--version', required=True)
            command.add_argument('--location', required=True)
            command.add_argument('--source')
    args = parser.parse_args(argv)
    # The answer alone goes to its descriptor, which no process started here inherits; what a plugin prints, at the
    # descriptor of standard output or through ``sys.stdout``, goes to standard error.
    global _CHANNEL
    channel = _CHANNEL = os.dup(1) if args.answer_fd is None else args.answer_fd
    os.set_inheritable(channel, False)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    if args.mode == 'identify':
        result = identify(_request(args.request))
    elif args.mode == 'stamp':
        result = {'schema': SCHEMA, 'mode': 'stamp', 'stamps': stamping(_request(args.request))}
    elif args.mode == 'list':
        result = listing()
    elif args.mode == 'resolve':
        result = resolving(args.distribution, args.group, args.name)
    else:
        result = loading(args.distribution, args.group, args.name, args.version, args.location, args.source)
    _send(result)
    os.close(channel)
    try:
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    os._exit(0)  # no thread, exit handler or process of a plugin (or of a startup file) holds the process


if __name__ == '__main__':
    main()
