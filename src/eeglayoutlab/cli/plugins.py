"""``eeglayoutlab plugins [--refresh]``, ``plugins enable DISTRIBUTION``, ``plugins disable DISTRIBUTION`` and
``plugins check DISTRIBUTION [GROUP NAME]`` (plan 0006, slice 5; design 0006, section 3).

A plugin is a distribution installed in an interpreter that computes. Each command works on the environments of
the scientific root (``--root``, as ``serve`` takes it): the evaluation interpreter and the search interpreter
(``jobs.runtime.runtime_config``, ``EEG_COMPUTE_PYTHON`` included), one environment when they are one executable;
``--python PATH`` names one interpreter instead, labelled with the roles ``runtime_config(R, PATH)`` gives it: always
``search``, and ``evaluation`` too only when R has no managed runtime, which otherwise stays the evaluation
interpreter. Nothing is installed here: install a plugin into the interpreter
with its own pip, then enable it.

- ``plugins``: every entry point of the three groups in each environment, with its status (``ready``,
  ``disabled`` or ``refused``) and reason code (``jobs.extensions``, "Statuses and reasons"). The answers are kept
  in the catalog of the data directory and read again where the environment changed; ``--refresh`` reads
  everything again.
- ``plugins enable DISTRIBUTION``: enables the distribution in each environment that has it, bound to its version,
  location and source there; its entries are loaded, each in a probe of its own, and listed.
- ``plugins disable DISTRIBUTION``: disables it in each environment.
- ``plugins check DISTRIBUTION [GROUP NAME]``: the conformance kit, in each environment: the resolver's report of
  each entry (what it runs, every import, its dependencies, its findings and refusals), which imports nothing, and,
  where it is enabled, a fresh load and the check of its declaration; then, for a loaded entry the resolver finds
  nothing in, the whole kit (``eeglayoutlab.plugins.testing``, plan 0006, slice 11) in a process of the
  environment: one line ``kit <check>: ok: ...`` or ``kit <check>: FAIL: ...`` for each of ``resolver``, ``load``,
  ``declaration``, ``values``, ``calls`` (a format's ``names``, ``round_trip`` and ``malformed`` too), ``audit``,
  ``processes`` and ``hash_seed``, and ``PASS`` or ``FAIL`` for the entry (a format that reads and does not write is
  checked on malformed input only, and its ``PASS`` line says so in parentheses). A disabled plugin is not loaded:
  enabling is the person's consent to run its code; its check is not done, so it neither passes nor fails, and the
  command exits 2 with the entry's reason (``not_enabled``, or ``changed`` when it changed since it was enabled).

Enabling governs what is loaded through entry points: disabled code is never loaded through them. Python's own
startup files run in every interpreter of the environment and are outside the plugin system; the listing names each
path file with a line Python runs at start (``startup_hook``), other than an editable install's finder and
setuptools' own ``distutils-precedence.pth`` (its exact bytes).

``--data-dir`` names the data directory (``EEGLAYOUTLAB_DATA_DIR``), where the enablement and the catalog are. An
enablement file that cannot be read enables nothing, is said (``enablement_unreadable``, a warning of the listing
and the check), and is never replaced: ``enable`` and ``disable`` refuse until it is fixed or moved away.

Exit status: 0; 1 when an environment cannot be probed (``timeout``, ``probe_failed``, or
``changed_during_probe`` when it changed while it was listed, twice), the enablement cannot be written
(``unwritable``) or a check of an entry it loaded fails (a refusal, a finding of the resolver, a refused load or
declaration, a check of the kit, or a kit that gave no answer); 2 for a usage error or a request that cannot be
done, said with its reason code: ``not_installed``, ``no_entry_points``, ``not_an_entry``, ``metadata``,
``not_enabled``, ``changed`` (an entry ``check`` does not load, whatever the resolver found in it),
``enablement_unreadable``.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Mapping, Optional, Sequence

from ..jobs import extensions, nodepath
from ..jobs.runtime import repository_root, runtime_config
# The kit's own rule, so that what it prints and what this command prints are escaped alike (plan 0006, slice 11).
from ..plugins.testing import _printable

__all__ = ['REASONS', 'add_commands', 'run', 'environments']

PROGRAM = 'eeglayoutlab'
# The reasons of an environment's failure, which exit 1 (any other reason exits 2).
_FAILURES = ('timeout', 'probe_failed', 'changed_during_probe', 'unwritable')
# Every reason this command says (the module's "Exit status"; ``contracts/public-surface.json``).
REASONS = ('not_installed', 'no_entry_points', 'not_an_entry', 'metadata', 'not_enabled', 'changed',
           'enablement_unreadable', 'usage', 'root', *_FAILURES)


def _options(parser: argparse.ArgumentParser, root_help: str, inherited: bool) -> None:
    """The options of every action; on an action they keep what the command gave when they are not repeated."""
    default: Any = argparse.SUPPRESS if inherited else None
    parser.add_argument('--root', metavar='R', default=default, help=root_help)
    parser.add_argument('--python', metavar='PATH', default=default,
                        help='the interpreter to work on (default: the evaluation and search interpreters of R)')
    parser.add_argument('--data-dir', metavar='D', default=default,
                        help='data directory, where the enablement and the catalog are (default: '
                             'EEGLAYOUTLAB_DATA_DIR, else the platform user data directory)')


def add_commands(commands: Any, root_help: str) -> None:
    plugins = commands.add_parser(
        'plugins', help='list, enable, disable and check plugins',
        description='Plugins installed in the interpreters that compute: list them (the default), enable or disable '
                    'a distribution, or check one with the conformance kit.')
    _options(plugins, root_help, inherited=False)
    plugins.add_argument('--refresh', action='store_true', help='read every environment again, ignoring the catalog')
    actions = plugins.add_subparsers(dest='plugins_command', metavar='ACTION', parser_class=type(plugins))
    for name, text in (('enable', 'enable a distribution, as it is installed now'),
                       ('disable', 'disable a distribution')):
        action = actions.add_parser(name, help=text, description=text[0].upper() + text[1:] + '.')
        action.add_argument('distribution', metavar='DISTRIBUTION')
        _options(action, root_help, inherited=True)
    check = actions.add_parser('check', help="check a distribution's plugins with the conformance kit",
                               description="The resolver's report of each entry point of the distribution, and, "
                                           'where it is enabled, a fresh load, the check of its declaration and '
                                           'the whole conformance kit.')
    check.add_argument('distribution', metavar='DISTRIBUTION')
    check.add_argument('group', metavar='GROUP', nargs='?', choices=extensions.GROUPS,
                       help=f'one of {", ".join(extensions.GROUPS)}, with NAME')
    check.add_argument('name', metavar='NAME', nargs='?', help='the entry point, with GROUP')
    _options(check, root_help, inherited=True)


def _fail(reason: str, message: str, code: int = 2) -> int:
    print(f'{PROGRAM}: {reason}: {message}', file=sys.stderr, flush=True)
    return code


def environments(root: str, python: Optional[str]) -> list[tuple[str, tuple[str, ...]]]:
    """The environments a command works on: ``python`` alone when it is given, with the roles ``runtime_config``
    gives it for the root (``--python`` replaces the search interpreter; a managed runtime stays the evaluation
    one), else those of the root."""
    if python:
        executable = extensions.executable_path(python)
        config = runtime_config(root, python)
        roles = tuple(role for role, chosen in (('evaluation', config.native_python), ('search', config.python))
                      if extensions.executable_path(chosen) == executable)
        return [(executable, roles)]
    return extensions.interpreters(runtime_config(root))


def _row(item: Mapping) -> str:
    status = item['status']
    why = '' if status == 'ready' else ' '.join(str(item[key]) for key in ('reason', 'detail', 'at') if item.get(key))
    version = item['version'] if item['version'] is not None else '?'
    return _printable(f'  {status:<9} {item["group"]:<19} {item["name"]:<28} {item["distribution"]} {version}  '
                      f'{why}'.rstrip())


def _heading(environment: Mapping) -> str:
    roles = ', '.join(environment['roles']) or 'given'
    where = f': {environment["prefix"]}' if environment.get('prefix') else ''
    return f'{environment["executable"]} ({roles}){where}'


def _print(listed: Sequence[Mapping], distribution: Optional[str] = None) -> bool:
    """Prints each environment's entries (of ``distribution`` alone when it is given); whether every environment
    could be listed."""
    readable = True
    hints = set()
    for environment in listed:
        print(_heading(environment), flush=True)
        if environment.get('error'):
            readable = False
            print(f'  cannot be probed: {environment["error"]}: {environment.get("message", "")}'.rstrip(),
                  flush=True)
            continue
        entries = [item for item in environment['entries']
                   if distribution is None or item['distribution'] == distribution]
        for item in sorted(entries, key=lambda item: (extensions.GROUPS.index(item['group']), item['name'],
                                                      item['distribution'])):
            print(_row(item), flush=True)
            if item['status'] == 'disabled':
                hints.add(item['distribution'])
        if not entries:
            print('  no plugins', flush=True)
        for item in environment.get('unreadable', ()) if distribution is None else ():
            print(_printable(f'  unreadable metadata: {item.get("distribution")}: {item.get("message", "")}'
                             .rstrip()), flush=True)
        for path in environment.get('startup', ()) if distribution is None else ():
            print(_printable(f'  warning: startup_hook: {path} runs code at every start of this interpreter, '
                             'outside the plugin system'), flush=True)
    for name in sorted(hints):
        print(f'Enable with: {PROGRAM} plugins enable {name}', flush=True)
    return readable


def _report(checked: Sequence[tuple[Mapping, Sequence[Mapping]]]) -> bool:
    """Prints what ``extensions.check`` gave; whether every entry passed."""
    passed = True
    for environment, entries in checked:
        print(_heading(environment), flush=True)
        for item in entries:
            print(f'{item["group"]} {item["name"]} of {item["distribution"]} {item["version"] or "?"}', flush=True)
            if item.get('read_error'):
                passed = False
                print(f'  the resolver could not be run: {item["read_error"]}', flush=True)
            elif item.get('report'):
                print('\n'.join(f'  {line}' for line in str(item['report']).splitlines()), flush=True)
            failed = bool(item.get('refusals') or item.get('findings') or item.get('read_error')
                          or item['status'] == 'refused')
            if item['status'] == 'disabled':
                # Not loaded, so not checked: what the resolver found is reported, and the entry neither passes nor
                # fails; the command exits 2 with its reason (``_not_loaded``).
                note = ('not loaded: not enabled; enable it to check its declaration' if item['reason'] ==
                        'not_enabled' else 'not loaded: changed since it was enabled; enable it again')
                print(f'  {note} ({item["reason"]})', flush=True)
                print('  NOT CHECKED', flush=True)
                continue
            elif item['status'] == 'refused':
                why = ' '.join(str(item[key]) for key in ('reason', 'detail', 'at') if item.get(key))
                print(f'  refused: {why}', flush=True)
                if item.get('message'):
                    print(f'  {item["message"]}', flush=True)
            else:
                print('  loaded: its declaration is accepted', flush=True)
                failed = _kit(item) or failed
            if not failed and item['status'] == 'ready' and isinstance(item.get('kit_note'), str):
                print(_printable(f'  PASS ({item["kit_note"]})'), flush=True)
            else:
                print(f'  {"FAIL" if failed else "PASS"}', flush=True)
            passed = passed and not failed
    return passed


def _kit(item: Mapping) -> bool:
    """Prints the conformance kit's checks of a loaded entry, one line each (a message's further lines below it);
    whether one failed or the kit gave none. An entry the resolver found something in is not given the kit."""
    if item.get('refusals') or item.get('findings') or item.get('read_error'):
        print('  kit: not run: fix what the resolver found first', flush=True)
        return True
    if item.get('kit_error'):
        print(_printable(f'  kit: gave no answer: {item["kit_error"]}'), flush=True)
        return True
    failed = False
    for check in item.get('kit') or ():
        lines = str(check['message']).splitlines() or ['']
        print(_printable(f'  kit {check["check"]}: {"ok" if check["passed"] else "FAIL"}: {lines[0]}'), flush=True)
        for line in lines[1:]:
            print(_printable(f'    {line}'), flush=True)
        failed = failed or not check['passed']
    return failed


def _not_loaded(checked: Sequence[tuple[Mapping, Sequence[Mapping]]]) -> Optional[tuple[str, str]]:
    """``(reason, message)`` when an entry checked was not loaded (``disabled``)."""
    for environment, entries in checked:
        for item in entries:
            if item['status'] == 'disabled':
                what = ('is not enabled' if item['reason'] == 'not_enabled' else 'changed since it was enabled')
                return item['reason'], (f'{item["distribution"]} {what} in {environment["executable"]}, so its '
                                        f'entries were not loaded or checked; enable it with: {PROGRAM} plugins '
                                        f'enable {item["distribution"]}')
    return None


def _warn_enablement() -> None:
    if extensions.enablement_state() == 'unreadable':
        print(f'{PROGRAM}: warning: enablement_unreadable: {extensions.enabled_path()} cannot be read, so no plugin '
              'is enabled; fix it or move it away (enable and disable leave it as it is)', file=sys.stderr,
              flush=True)


def run(args: argparse.Namespace) -> int:
    if getattr(args, 'data_dir', None):
        os.environ['EEGLAYOUTLAB_DATA_DIR'] = os.path.abspath(os.path.expanduser(args.data_dir))
    try:
        root = repository_root(nodepath.resolve(args.root) if getattr(args, 'root', None) else None)
    except ValueError as error:
        return _fail('root', str(error))
    chosen = environments(root, getattr(args, 'python', None))
    command = getattr(args, 'plugins_command', None)
    try:
        if command is None:
            listed = extensions.catalog(root, chosen, refresh=bool(getattr(args, 'refresh', False)))
            _warn_enablement()
            return 0 if _print(listed) else 1
        if command == 'enable':
            listed = extensions.enable(root, chosen, args.distribution)
            name = extensions.normalized_name(args.distribution)
            print(f'Enabled {name}.', flush=True)
            return 0 if _print(listed, name) else 1
        if command == 'disable':
            listed = extensions.disable(root, chosen, args.distribution)
            name = extensions.normalized_name(args.distribution)
            print(f'Disabled {name}.', flush=True)
            return 0 if _print(listed, name) else 1
        if (args.group is None) != (args.name is None):
            return _fail('usage', 'give GROUP and NAME together, or neither')
        checked = extensions.check(root, chosen, args.distribution, args.group, args.name, kit=True)
        _warn_enablement()
        passed = _report(checked)
        if not passed:
            return 1
        unloaded = _not_loaded(checked)
        return _fail(*unloaded) if unloaded else 0
    except extensions.ExtensionsError as error:
        return _fail(error.reason, str(error), 1 if error.reason in _FAILURES else 2)
