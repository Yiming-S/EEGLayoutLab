"""The conformance kit of plugins (design 0006, section 9): plain functions that a plugin's own tests call, and that
``eeglayoutlab plugins check`` is to run. Each checks one rule of ``eeglayoutlab.plugins`` and raises
``AssertionError`` that says what failed, so that a test runner reports a failure; it returns ``None`` when the rule
holds.

So far it checks the range of interface versions a plugin declares (plan 0006, slice 1), and the resolver's report
and the contract under an audit hook (slice 3). The declarations and the canonical form of options, the values a
plugin returns, and repeated and reordered calls join it as the host gains them.

**The resolver** (``resolver_report``, ``check_resolution``) reads, in this interpreter, what an installed plugin
runs: its modules and resources, every import and what it is, the distributions it depends on, the entry of an
identity's ``extensions`` member it makes, and what it refuses or finds (``eeglayoutlab.adapters.extensions.resolver``
says how).

**The audit** (``audit``) watches the plugin run. Inside ``with audit(distribution, group, name):`` an audit hook
(``sys.addaudithook``) records the files opened, the processes started, the sockets made and used, the native
libraries loaded and the changes of the environment, and the modules loaded are compared with those before. At the
end, what lies outside what the resolver found is reported: a module of the host other than
``eeglayoutlab.plugins``, a module of the plugin that its code does not import by a statement, a module or a file of
a distribution its identity does not name, a file of the plugin's that is not a module or a declared resource, and
every process, socket, native library and change of the environment. It is a diagnostic for cooperative plugins,
not enforcement (design 0006, P7): a plugin can hide from it, and a clock or the global random state leaves no
event. A hook cannot be removed, so the kit adds one, once, at the first audit, and it records nothing outside an
audit and never raises; audits may nest, and each sees what its own block does, not what the kit reads for an audit
inside it.

Inside an audit, modules are imported with ``sys.pycache_prefix`` set to a fresh, empty directory of the audit's own,
so that the plugin runs from the sources the resolver hashed and not from a bytecode cache beside them; the bytecode
the interpreter writes there (its temporary ``*.pyc.<n>`` files among it) is not reported, and the directory is
removed at the end. The probe, the worker and the API that run plugins (plan 0006, slices 5 and 7) import them the
same way.

The kit may call the host's private code (the canonical form, the resolver), which a plugin itself never imports. It
imports that code inside its functions only, so that importing the kit loads nothing of the host and sets nothing
(tests/cli/test_package_layers.py, tests/test_science_import.py).
"""
from __future__ import annotations

import contextlib
import os
import sys
from typing import Any, Iterator

from . import API_VERSION, _accepts

__all__ = ['check_api_range', 'resolver_report', 'check_resolution', 'audit']


def _name(plugin: Any) -> str:
    return getattr(plugin, '__qualname__', None) or type(plugin).__qualname__


def check_api_range(plugin: Any) -> None:
    """``plugin``, a plugin class, declares ``api``: a range in the grammar of a data package's ``accepts_code``,
    every clause of it in the grammar, that this interface's ``API_VERSION`` meets."""
    declared = getattr(plugin, 'api', None)
    if not isinstance(declared, str):
        raise AssertionError(f"{_name(plugin)} declares no 'api', the range of interface versions it accepts "
                             f"(such as '>=0.1.0,<0.2.0')")
    # Clause by clause, since the grammar's reader stops at the first clause that fails.
    for clause in declared.split(','):
        try:
            _accepts(clause, API_VERSION)
        except ValueError:
            raise AssertionError(f'{_name(plugin)}.api {declared!r} has a clause outside the grammar: {clause!r}') \
                from None
    if not _accepts(declared, API_VERSION):
        raise AssertionError(f'{_name(plugin)}.api {declared!r} does not accept this interface, {API_VERSION}')


# --- The resolver's report and the audit -----------------------------------------------------------------------------

def _resolve(distribution: str, group: str, name: str) -> Any:
    from ..adapters.extensions import resolver
    return resolver.resolve(distribution, group, name)


def resolver_report(distribution: str, group: str, name: str) -> str:
    """The resolver's report on the entry point ``name`` of the group ``eeglayoutlab.<group>`` of the installed
    ``distribution``, read in this interpreter: its code, every import and what it is, its dependencies, findings
    and refusals, and whether its entry is formed."""
    return _resolve(distribution, group, name).report()


def check_resolution(distribution: str, group: str, name: str) -> None:
    """The resolver forms the plugin's entry and finds no breach of the contract (an ``exec``, an aliased import, a
    call that loads code from a path); ``AssertionError`` with the report otherwise."""
    resolution = _resolve(distribution, group, name)
    if resolution.refusals or resolution.findings:
        raise AssertionError(f'the resolver {"refuses" if resolution.refusals else "finds breaches in"} '
                             f'{resolution.key} of {distribution}:\n{resolution.report()}')


# The audit events the hook records, by what they are (``resolver.AUDIT_KINDS``).
_EVENTS = {
    'open': 'open',
    'subprocess.Popen': 'process', 'os.system': 'process', 'os.exec': 'process', 'os.posix_spawn': 'process',
    'os.spawn': 'process', 'os.fork': 'process', 'os.forkpty': 'process', 'os.startfile': 'process',
    'socket.__new__': 'network', 'socket.bind': 'network', 'socket.connect': 'network',
    'socket.getaddrinfo': 'network', 'socket.gethostbyname': 'network', 'socket.gethostbyaddr': 'network',
    'socket.sendmsg': 'network', 'socket.sendto': 'network', 'urllib.Request': 'network',
    'ctypes.dlopen': 'native',
    'os.putenv': 'environment', 'os.unsetenv': 'environment',
}
# The events of the audits under way, innermost last; the hook adds to each, except while the kit itself reads (an
# audit's resolution and its comparison, which an audit around it does not see).
_RECORDING: list[list[tuple[str, str]]] = []
_PAUSED: list[bool] = []
_HOOKED: list[bool] = []
# For each audit under way, innermost last, the bytecode directories (``sys.pycache_prefix``) of itself and of the
# audits inside it, which it does not report: one inside another writes into its own. Each goes when its audit ends.
_PREFIXES: list[list[str]] = []


@contextlib.contextmanager
def _kit_reading() -> Iterator[None]:
    _PAUSED.append(True)
    try:
        yield
    finally:
        _PAUSED.pop()


def _detail(arguments: tuple) -> str:
    shown = [repr(argument) for argument in arguments if isinstance(argument, (str, bytes, int, float, tuple, list))]
    return ' '.join(shown)[:300]


def _hook(event: str, arguments: tuple) -> None:
    if not _RECORDING or _PAUSED:
        return
    kind = _EVENTS.get(event)
    if kind is None:
        return
    try:
        if kind == 'open':
            path = arguments[0] if arguments else None
            if path is None or isinstance(path, int):
                return
            seen = (kind, os.path.abspath(os.fsdecode(path)))
        else:
            seen = (kind, f'{event} {_detail(arguments)}'.rstrip())
        for events in _RECORDING:
            events.append(seen)
    except Exception:  # a hook that raised would stop what the plugin does: the audit only watches
        pass


@contextlib.contextmanager
def audit(distribution: str, group: str, name: str) -> Iterator[list]:
    """Runs the block under the audit hook (above) and raises ``AssertionError`` at its end when the plugin did
    anything outside what the resolver found, listing it. The list it gives is filled with the findings at the end
    (``resolver.Finding``: ``code`` one of ``import``, ``open``, ``process``, ``network``, ``native``,
    ``environment``), for a test that reads them. The resolver reads the plugin first, and a refusal fails at once;
    a block that raises raises its own error, unaudited. The block imports under a fresh ``sys.pycache_prefix``
    (above)."""
    import shutil
    import tempfile

    with _kit_reading():
        from ..adapters.extensions import resolver
        resolution = resolver.resolve(distribution, group, name)
        if resolution.refusals:
            raise AssertionError(f'the resolver refuses {resolution.key} of {distribution}:\n{resolution.report()}')
        prefix = os.path.realpath(tempfile.mkdtemp(prefix='eeglayoutlab-audit-'))
        for outer in _PREFIXES:
            outer.append(prefix)
        ignored = [prefix]
        _PREFIXES.append(ignored)
    if not _HOOKED:
        sys.addaudithook(_hook)
        _HOOKED.append(True)
    found: list = []
    events: list[tuple[str, str]] = []
    before = set(sys.modules)
    saved = sys.pycache_prefix
    sys.pycache_prefix = prefix
    _RECORDING.append(events)
    try:
        yield found
    finally:
        for index, recording in enumerate(_RECORDING):
            if recording is events:
                del _RECORDING[index]
                break
        for index, own in enumerate(_PREFIXES):
            if own is ignored:
                del _PREFIXES[index]
                break
        sys.pycache_prefix = saved
        with _kit_reading():
            shutil.rmtree(prefix, ignore_errors=True)
    loaded = [(module, getattr(sys.modules.get(module), '__file__', None))
              for module in sorted(set(sys.modules) - before)]
    with _kit_reading():
        found.extend(resolver.audited(resolution, loaded, events, ignored=ignored))
    if found:
        raise AssertionError(f'{resolution.key} of {distribution} did what its identity does not name:\n'
                             + '\n'.join(f'  {finding.code}: {finding.message}' for finding in found))
