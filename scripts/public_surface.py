#!/usr/bin/env python3
"""The public surface of EEGLayoutLab, written down and locked (plan 0007, slice 1; decisions Q1 to Q6).

``contracts/public-surface.json`` holds what 1.0 freezes, as the code gives it:

- **Python:** the names of ``eeglayoutlab.api``, ``eeglayoutlab.plugins`` and ``eeglayoutlab.plugins.testing``
  (their ``__all__``), each function's parameters with their kinds and defaults, each class's bases, constructor,
  public members and declared attributes, and each constant's value. Annotations are left out, and so is ``dir()``:
  what a Python version adds to every class (3.13's ``__static_attributes__``) is no change of the surface.
- **Plugins:** the entry-point groups, the grammar of a declaration (its members, option types and keywords,
  calibrations, directions, languages, limits and bounds) and the declaration's and the options' reason codes.
- **Refusals:** the ``reason`` codes of the refusals the public functions raise, and those of ``eeglayoutlab
  plugins`` with the ones that exit 1.
- **The command line:** every command, the number of its arguments and its options, from the parsers that ``--help`` and the
  commands read (``eeglayoutlab.cli.main._parser``), the science commands' accepted options (``cli.science``), the
  version's spellings, ``python -m eeglayoutlab.plugins.testing``'s, and each command's exit codes (``EXIT_CODES``
  below; ``tests/test_public_surface.py`` runs or names a test for each).
- **The environment:** the variables ``docs/stability.md`` names public (``ENVIRONMENT``).
- **Formats:** each public family of ``FORMATS`` with every version the code names (``'family/N'`` as a string in
  ``src/eeglayoutlab`` or the web app's own code): a new version, or one no longer read, changes the file. These are
  named by their ``schema`` member; ``FORMAT_VALUES`` (``format_values`` in the file) are values of another format's
  ``format`` member, found the same way.

``--write`` writes the file, the tables of formats and environment variables of ``docs/stability.md`` and
``docs/stability.zh-CN.md`` (between their ``public-formats`` and ``public-environment`` markers) and the exit codes'
table of ``docs/command-line.md`` (``exit-codes``); ``--check`` exits 1 when one differs from what the code gives.
Objects are written with sorted keys, so an order that means nothing (of options, of ``__all__``) is no change;
lists keep their order (parameters, arguments). A change of the
surface is made together with the code that changes it, and recorded in ``CHANGELOG.md`` (plan 0007, rule 4).

This script lives outside every worker closure; it imports the package from ``src`` of this checkout.
"""
from __future__ import annotations

import argparse
import dataclasses
import importlib
import inspect
import json
from pathlib import Path
import re
import sys
import typing
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
LOCK = ROOT / 'contracts' / 'public-surface.json'
PAGES = (ROOT / 'docs' / 'stability.md', ROOT / 'docs' / 'stability.zh-CN.md')
COMMAND_LINE_PAGE = ROOT / 'docs' / 'command-line.md'
SCHEMA = 'eeglayoutlab-public-surface/1'

MODULES = ('eeglayoutlab.api', 'eeglayoutlab.plugins', 'eeglayoutlab.plugins.testing')

# The environment variables users may set (Q1). Others are the service's, the tests' or the hosted edition's.
ENVIRONMENT = (
    ('EEGLAYOUTLAB_DATA_DIR', 'the data directory: data packages, records and caches',
     '数据目录：数据包、记录和缓存'),
    ('EEG_REPOSITORY_ROOT', 'the scientific root, a source checkout (as `--root`)', '科学根目录，即源码检出（同 `--root`）'),
    ('EEG_COMPUTE_PYTHON', 'the interpreter that computes (as `--python`)', '执行计算的解释器（同 `--python`）'),
)

# The formats a user keeps or exchanges (Q1), by kind: (English, Chinese, families). Caches and identities are not
# here (Q5), nor what only the web app and the service exchange (Q2). Each family's versions are those the code names
# (``_source_texts``: the package and the web app's own code), so a new version, or one no longer read, changes the
# lock.
FORMATS = (
    ('Designs and coordinates', '设计与坐标',
     ('eeg-electrode-design', 'electrode-coordinate-source', 'eeg-personalized-montage',
      'eeg-hardware-sizing-reference')),
    ('Requests', '请求', ('design-submission', 'eeg-robustness-study')),
    ('Results and records', '结果与记录',
     ('design-evaluation', 'electrode-editor', 'source-reception', 'source-reception-v1', 'source-reception-v2',
      'eeglayoutlab-radius-sweep')),
    ('Studies and projects', '研究与项目', ('eeg-robustness-study-export', 'research-project', 'research-project-snapshot')),
    ('Bundles and deliveries', '复现包与交付', ('eeg-reproducibility-bundle', 'eeg-research-delivery')),
    ('Recordings and priors', '记录与先验', ('eeg-covariance-summary', 'eeg-data-prior', 'eeg-channel-subset')),
    ('Command line', '命令行',
     ('eeglayoutlab-cli-run', 'eeglayoutlab-cli-study', 'eeglayoutlab-cli-pareto', 'eeglayoutlab-doctor')),
    ('Data packages', '数据包', ('eeglayoutlab-data-package', 'eeglayoutlab-data-index')),
    ('Plugins', '插件', ('eeglayoutlab-plugin-kit',)),
)

# The public values of a ``format`` member, which name no ``schema``: (family, the format whose member it is, English,
# Chinese). Their versions are found as ``FORMATS``' are. ``extension/1`` is the ``format`` of an
# ``electrode-coordinate-source/4``, the source of a design that a coordinate-format plugin read.
FORMAT_VALUES = (
    ('extension', 'electrode-coordinate-source/4',
     'the `format` of an `electrode-coordinate-source/4`, the source of a design a reader plugin read',
     '`electrode-coordinate-source/4` 的 `format`，即读取插件读出的设计的来源'),
)

# The reason codes of the refusals (Q6): (name, module, attribute); a mapping's keys, or a sequence.
REASONS = (
    ('declaration', 'eeglayoutlab.adapters.extensions.options', 'DECLARATION_REASONS'),
    ('options', 'eeglayoutlab.adapters.extensions.options', 'OPTION_REASONS'),
    ('plugin_status', 'eeglayoutlab.jobs.extensions', 'REASONS'),
    ('PluginSelectionError', 'eeglayoutlab.jobs.extensions', 'SELECTION_REASONS'),
    ('PluginRunError', 'eeglayoutlab.adapters.extensions.running', 'REASONS'),
    ('FormatRunError', 'eeglayoutlab.adapters.extensions.formats', 'REASONS'),
    ('FormatPluginError', 'eeglayoutlab.jobs.formats', 'FORMAT_REASONS'),
    ('HeadSearchRefusal', 'eeglayoutlab.workflows.head_search', 'HEAD_REFUSAL_CODES'),
    ('CapacityRefusal', 'eeglayoutlab.jobs.radius_capacity', 'CapacityRefusal.REASONS'),
)

# The refusal classes of ``eeglayoutlab.api`` (plan 0007, S3) are public by their name, their public bases and the
# attributes a caller reads, which their constructors set; their modules and constructors are not public, so the lock
# names the attributes by hand. Every exception class of ``api.__all__`` must be here.
REFUSAL_ATTRIBUTES: dict[str, tuple[str, ...]] = {
    'MissingDataPackage': ('package', 'packages'),
    'NeedsFEM': ('package',),
    'PluginSelectionError': ('reason', 'key', 'detail'),
    'PluginRunError': ('reason', 'key', 'detail'),
    'FormatPluginError': ('reason', 'key'),
    'FormatRunError': ('reason', 'key', 'detail'),
    'MappedLayoutRefusal': ('geometry',),
    'HeadSearchRefusal': ('event',),
    'CapacityRefusal': ('reason',),
}

# Names of a public module outside its ``__all__``, locked by hand: ``api.__version__`` (S12), whose value is the
# version.
HAND: dict[str, dict[str, dict]] = {'eeglayoutlab.api': {'__version__': {'kind': 'value', 'type': 'str'}}}

# Each command's exit codes and when (Q1, Q6). ``tests/test_public_surface.py`` runs each, or names the test that
# does (``EXIT_CASES`` there). ``KIT`` is the conformance kit's own command. One rule holds for every command (plan
# 0007, S4): 0 done, 1 failed once its work began, 2 refused before it began.
KIT = 'python -m eeglayoutlab.plugins.testing'
_USAGE = 'a usage error'
_DATA = {'0': 'done', '1': 'it failed: a file cannot be read or written', '2': _USAGE}
_SCIENCE = {'0': 'every request, recording or case was computed and written',
            '1': 'a request, recording or case failed or was refused, a plugin that cannot be used among them (its '
                 'error is written or reported; the others were computed), or what was computed cannot be written',
            '2': 'refused before any was computed: a usage error, a file that cannot be read, or an option or a '
                 'prior that is refused'}
# ``study`` prepares every case, reading the base model data, before the first runs (1.0.0 review of a clean
# installation); in ``evaluate`` and ``search`` a request without it fails as a request does.
_STUDY_BASE = {**_SCIENCE, '2': 'refused before any was computed: a usage error, a file that cannot be read, an '
                                'option or a prior that is refused, or the base model data is not installed'}
_CONVERSION = {'1': 'a format plugin failed once it ran (nothing was written), or the design cannot be written',
               '2': 'refused before anything was written: a usage error, an input that cannot be read or is refused, '
                    'or a format plugin that cannot be used'}
_REPORT = 'refused: a usage error, or an input that cannot be read or is refused'
EXIT_CODES: dict[str, dict[str, str]] = {
    'version': {'0': 'the version was printed', '2': 'an argument after it: ' + _USAGE},
    'help': {'0': 'the help was printed', '2': 'an argument after it: ' + _USAGE},
    'serve': {'0': 'the service stopped, or it was already running and was opened',
              '1': 'the service could not start or stop cleanly',
              '2': "refused before the service starts: the service's packages are missing, the root or the data "
                   "directory cannot be used, no workspace was named without a terminal or none was chosen, the "
                   "workspace is the Node host's queue directory, cannot be opened or another process holds it, or "
                   + _USAGE},
    'workspace import-legacy': {
        '0': 'nothing was refused',
        '1': 'a record was refused',
        '2': 'refused before anything was copied: pydantic is missing, the root or the queue directory cannot be '
             'used, no workspace was named without a terminal or none was chosen, the workspace cannot be opened or '
             'it is in use, or ' + _USAGE},
    'quickstart': {'0': 'the data were ready and the app ran',
                   '1': 'the data could not be installed or verified, or as `serve`',
                   '2': 'refused: the root or the data directory cannot be used, or as `data install`, `examples run` '
                        '(`--verify`) and `serve`, or ' + _USAGE},
    'doctor': {'0': 'no check failed', '1': 'a check failed', '2': 'the root cannot be found, or ' + _USAGE},
    'data list': _DATA,
    'data verify': {**_DATA, '1': 'a package differs from its manifest or is not installed, or a file cannot be read'},
    'data remove': {**_DATA, '1': 'it failed: a file cannot be removed, or the package is a symbolic link',
                    '2': 'refused: the package is not installed, another install or removal is working in the data '
                         'directory, or ' + _USAGE},
    'data install': {**_DATA,
                     '1': 'it failed once it began: a manifest or an archive cannot be read or does not match, a file '
                          'cannot be written, or placing the packages (`--compose`) failed',
                     '2': 'refused before any package was installed: a package that does not exist, an index that '
                          'cannot be read, a package that does not accept this version, a package without a download '
                          'URL asked for without `--from`, a package that is installed but damaged (the message gives '
                          'the command that repairs it), another install or removal working in the data directory, a '
                          'root that cannot be used or written, or ' + _USAGE},
    'data compose': {**_DATA, '1': 'it failed once it began: a path conflicts, or a file cannot be read or written',
                     '2': 'refused before anything was compared: a package that is not installed, a root that is no '
                          'checkout or cannot be used or written, or ' + _USAGE},
    'plugins': {'0': 'every environment was listed', '1': 'an environment could not be probed',
                '2': 'the root cannot be found, or ' + _USAGE},
    'plugins enable': {'0': 'done', '1': 'an environment could not be probed, or the enablement cannot be written',
                       '2': 'it cannot be done, with its reason (`not_installed`, ...), or ' + _USAGE},
    'plugins disable': {'0': 'done', '1': 'an environment could not be probed, or the enablement cannot be written',
                        '2': 'it cannot be done, with its reason (`not_enabled`, ...), or ' + _USAGE},
    'plugins check': {'0': 'every rule holds', '1': 'a check failed, or an environment could not be probed',
                      '2': 'it cannot be done, with its reason (`not_installed`, `not_enabled`, ...), or ' + _USAGE},
    KIT: {'0': 'every rule holds', '1': 'a rule failed, or the kit stopped', '2': 'no such entry, or ' + _USAGE},
    'examples run': {'0': 'every score is within its tolerance',
                     '1': 'a score differs, an example did not run, or a step failed',
                     '2': 'refused before any example ran: the root, its examples or the output directory cannot be '
                          'used, or ' + _USAGE},
    'design': {'0': 'the design was written', **_CONVERSION},
    'export': {'0': 'the files were written', **_CONVERSION,
               '1': 'a format plugin failed once it ran, or two of its files would be one file on the disk (nothing '
                    'was written), or the files cannot be written'},
    'evaluate': _SCIENCE, 'search': _SCIENCE, 'eeg-summary': _SCIENCE,
    'study': {**_STUDY_BASE,
              '1': 'a case failed (its error is in `study.json`; the others were computed), or the study failed once '
                   'its cases began, or what was computed cannot be written'},
    'prior': {'0': 'the prior was written',
              '1': 'the fit failed, a summary it cannot use among its causes, or the prior cannot be written',
              '2': 'refused before the fit: a usage error, no summary found, or a file that cannot be read or is no '
                   'covariance summary'},
    'channels': {'0': 'the report was written', '1': 'the report or the figure cannot be written', '2': _REPORT},
    'pareto': {'0': 'the report was written', '1': 'the report cannot be written', '2': _REPORT},
}

# The maintainer's tools, which are not public (plan 0007, S8; ``docs/stability.md``): a command left out of the lock
# whole (no options named), or the options named of a public command.
MAINTAINER: dict[str, tuple[str, ...]] = {'data build': (), 'examples run': ('--update-expected',)}

_MARK = ('<!-- public-formats:start -->', '<!-- public-formats:end -->')
_EXIT_MARK = ('<!-- exit-codes:start -->', '<!-- exit-codes:end -->')
_ENV_MARK = ('<!-- public-environment:start -->', '<!-- public-environment:end -->')
_SIMPLE = (type(None), bool, int, float, str)


def _imported(name: str) -> Any:
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    return importlib.import_module(name)


def _default(value: Any) -> Any:
    if isinstance(value, _SIMPLE):
        return repr(value)
    if isinstance(value, (tuple, frozenset)) and all(isinstance(item, _SIMPLE) for item in value):
        return repr(value)
    return f'<{type(value).__name__}>'


_KINDS = {
    inspect.Parameter.POSITIONAL_ONLY: 'positional',
    inspect.Parameter.POSITIONAL_OR_KEYWORD: 'positional_or_keyword',
    inspect.Parameter.VAR_POSITIONAL: 'var_positional',
    inspect.Parameter.KEYWORD_ONLY: 'keyword',
    inspect.Parameter.VAR_KEYWORD: 'var_keyword',
}


def parameters(function: Any) -> Any:
    """Each parameter as ``[name, kind]``, or ``[name, kind, default]`` with the default's ``repr``."""
    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        return None
    out = []
    for parameter in signature.parameters.values():
        item = [parameter.name, _KINDS[parameter.kind]]
        if parameter.default is not inspect.Parameter.empty:
            item.append(_default(parameter.default))
        out.append(item)
    return out


def _qualified(cls: type) -> str:
    return f'{cls.__module__}.{cls.__qualname__}'


def _member(value: Any) -> dict:
    if isinstance(value, (staticmethod, classmethod)):
        return {'kind': type(value).__name__, 'parameters': parameters(value.__func__)}
    if isinstance(value, property):
        return {'kind': 'property'}
    if inspect.isfunction(value):
        return {'kind': 'method', 'parameters': parameters(value)}
    if isinstance(value, _SIMPLE):
        return {'kind': 'attribute', 'value': value}
    if isinstance(value, (tuple, frozenset)) and all(isinstance(item, _SIMPLE) for item in value):
        return {'kind': 'attribute', 'value': sorted(value) if isinstance(value, frozenset) else list(value)}
    return {'kind': 'attribute', 'type': type(value).__name__}


def _private_base(cls: type) -> bool:
    return cls.__module__.split('.')[0] == 'eeglayoutlab' and cls.__name__.startswith('_')


def describe(value: Any) -> dict:
    """A name of ``__all__``: a class, a function or a constant. A class's ``bases`` are the public classes of its
    method resolution order (``object`` and ``typing.Generic`` left out); its members and declared attributes include
    those of its private bases in ``eeglayoutlab``, so that moving one between them is no change of the surface."""
    if inspect.isclass(value):
        out: dict[str, Any] = {'kind': 'class', 'bases': [
            _qualified(base) for base in value.__mro__[1:]
            if not _private_base(base) and base not in (object, typing.Generic)]}
        if dataclasses.is_dataclass(value):
            out['fields'] = [field.name for field in dataclasses.fields(value)]
        if '__init__' in vars(value) and not getattr(value, '_is_protocol', False):
            out['init'] = parameters(value.__init__)
        own: dict[str, Any] = {}
        declared: set[str] = set()
        for cls in reversed([value, *[base for base in value.__mro__[1:] if _private_base(base)]]):
            own.update(vars(cls))
            declared.update(name for name in vars(cls).get('__annotations__', {}) if not name.startswith('_'))
        if declared:
            out['declared'] = sorted(declared)
        members = {name: _member(item) for name, item in sorted(own.items())
                   if not name.startswith('_') and name not in out.get('fields', ())}
        if members:
            out['members'] = members
        return out
    if callable(value):
        return {'kind': 'function', 'parameters': parameters(value)}
    if isinstance(value, _SIMPLE):
        return {'kind': 'value', 'value': value}
    if isinstance(value, tuple) and all(isinstance(item, _SIMPLE) for item in value):
        return {'kind': 'value', 'value': list(value)}  # the kit's FINDING_CODES and CHECKS (plan 0007, S9)
    return {'kind': 'value', 'type': type(value).__name__}


def refusal(value: type, name: str, public: Mapping[type, str]) -> dict:
    """A refusal class of ``eeglayoutlab.api``: its public bases (the API's own, by their public names, and Python's),
    the attributes a caller reads (``REFUSAL_ATTRIBUTES``) and its constants (``CapacityRefusal.REASONS``); no module,
    no constructor, no other class attribute (``CapacityRefusal.status`` is the service's)."""
    if name not in REFUSAL_ATTRIBUTES:
        raise SystemExit(f'public_surface: the refusal class {name} of eeglayoutlab.api has no REFUSAL_ATTRIBUTES')
    bases = [public.get(base, _qualified(base)) for base in value.__mro__[1:]
             if base in public or (base.__module__ == 'builtins' and base is not object)]
    out: dict[str, Any] = {'kind': 'class', 'bases': bases, 'attributes': list(REFUSAL_ATTRIBUTES[name])}
    members = {key: _member(item) for key, item in sorted(vars(value).items())
               if key.isupper() and not inspect.isfunction(item)}
    if members:
        out['members'] = members
    return out


def python_surface() -> dict:
    out = {}
    api = _imported('eeglayoutlab.api')
    public = {getattr(api, item): f'eeglayoutlab.api.{item}' for item in api.__all__
              if inspect.isclass(getattr(api, item))}
    for name in MODULES:
        module = _imported(name)
        out[name] = {item: refusal(getattr(module, item), item, public)
                     if module is api and inspect.isclass(getattr(module, item))
                     and issubclass(getattr(module, item), BaseException)
                     else describe(getattr(module, item)) for item in module.__all__}
        for item, entry in HAND.get(name, {}).items():
            if not hasattr(module, item):
                raise SystemExit(f'public_surface: {name}.{item} is locked by hand but does not exist')
            out[name][item] = entry
    return out


def _plain(value: Any) -> Any:
    """A constant as JSON: mappings as objects, sequences as lists."""
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    return value


# The grammar of a plugin's declaration (Q1): the constants of ``adapters.extensions.options`` that say it.
DECLARATION = ('MEMBERS', 'TYPES', '_KEYWORDS', '_SCHEMA_KEYWORDS', '_OUTPUT_MEMBERS', 'CALIBRATIONS', 'DIRECTIONS',
               'LANGUAGES', 'LIMITS', 'BOUNDS')


def declaration() -> dict:
    options = _imported('eeglayoutlab.adapters.extensions.options')
    return {name.strip('_').lower(): _plain(getattr(options, name)) for name in DECLARATION}


def reasons() -> dict:
    out = {}
    for name, module, attribute in REASONS:
        value = _imported(module)
        for part in attribute.split('.'):
            value = getattr(value, part)
        out[name] = list(value.keys()) if isinstance(value, Mapping) else list(value)
    command = _imported('eeglayoutlab.cli.plugins')
    out['plugins_command'] = list(command.REASONS)
    out['plugins_command_exit_1'] = list(command._FAILURES)
    return out


def _action(action: argparse.Action) -> dict:
    nargs = action.nargs
    if nargs == 0:
        out: dict[str, Any] = {'values': 0}
    else:
        out = {'values': 1 if nargs is None else nargs}
    if isinstance(action, argparse._AppendAction):
        out['repeat'] = True
    if action.choices is not None and not isinstance(action, argparse._SubParsersAction):
        out['choices'] = list(action.choices)
    return out


def parser_surface(parser: argparse.ArgumentParser) -> dict[str, dict]:
    """Every (sub)command of ``parser`` that runs: its arguments, in order, and its options (``-h`` left out). A
    command with subcommands is listed too when it takes arguments or options of its own (``plugins``)."""
    out: dict[str, dict] = {}

    def walk(current: argparse.ArgumentParser, path: tuple[str, ...]) -> None:
        arguments, options, children = [], {}, []
        for action in current._actions:
            if isinstance(action, argparse._HelpAction):
                continue
            if isinstance(action, argparse._SubParsersAction):
                children.append(action)
            elif action.option_strings:
                options['|'.join(sorted(action.option_strings))] = _action(action)
            else:
                arguments.append(_action(action))  # by position: its name is help text
        if path and (not children or arguments or options):
            out[' '.join(path)] = {'arguments': arguments, 'options': options}
            if children:
                out[' '.join(path)]['subcommand'] = 'required' if children[0].required else 'optional'
        for action in children:
            for name, child in action.choices.items():
                walk(child, (*path, name))

    walk(parser, ())
    return out


def command_line() -> dict:
    main = _imported('eeglayoutlab.cli.main')
    science = _imported('eeglayoutlab.cli.science')
    kit = _imported('eeglayoutlab.plugins.testing')
    commands = parser_surface(main._parser())
    for command, options in MAINTAINER.items():  # a renamed tool fails here, not silently
        if options:
            for option in options:
                del commands[command]['options'][option]
        else:
            del commands[command]
    return {
        'version': list(main.VERSION_FORMS),
        'commands': commands,
        'science_options': {command: sorted(names) for command, names in sorted(science._ALLOWED_OPTIONS.items())},
        'science_repeated': {command: dict(sorted(names.items()))
                             for command, names in sorted(science.REPEATED_OPTIONS.items())},
        'plugin_kit': parser_surface(_KitParser(kit._parser())).get('kit', {}),
        'exit_codes': {command: sorted(int(code) for code in codes) for command, codes in sorted(EXIT_CODES.items())},
    }


class _KitParser(argparse.ArgumentParser):
    """The kit's parser as the one command ``kit`` (``parser_surface`` names leaves by their path)."""

    def __init__(self, kit: argparse.ArgumentParser):
        super().__init__(add_help=False)
        commands = self.add_subparsers()
        commands._name_parser_map['kit'] = kit
        commands.choices['kit'] = kit


# The web app's own code (its tests and scripts left out), which reads formats too (a bundle of 0.3).
_WEB_SOURCES = ('app', 'client', 'components', 'features', 'hooks', 'lib', 'viewer')


def _source_texts() -> Iterable[str]:
    paths = sorted((SRC / 'eeglayoutlab').rglob('*.py'))
    for folder in _WEB_SOURCES:
        paths += sorted(path for suffix in ('*.ts', '*.tsx') for path in (ROOT / 'webapp' / folder).rglob(suffix)
                        if '.test.' not in path.name and 'node_modules' not in path.parts)
    for path in paths:
        yield path.read_text(encoding='utf-8')


def _versions(family: str, texts: list[str]) -> list[str]:
    """The versions of ``family`` the source names, as ``'family/N'`` or ``"family/N"``."""
    pattern = re.compile(r"""['"]""" + re.escape(family) + r"""/([0-9]+)['"]""")
    versions = sorted({int(found) for text in texts for found in pattern.findall(text)})
    if not versions:
        raise SystemExit(f'public_surface: no version of {family} is named in the code')
    return [f'{family}/{version}' for version in versions]


def formats() -> dict:
    """Each public family of ``FORMATS`` with the versions the source names."""
    texts = list(_source_texts())
    return {family: _versions(family, texts) for _english, _chinese, families in FORMATS for family in families}


def format_values() -> dict:
    """Each family of ``FORMAT_VALUES``: the format whose ``format`` member it is, and the versions the source
    names."""
    texts = list(_source_texts())
    return {family: {'member': 'format', 'of': of, 'versions': _versions(family, texts)}
            for family, of, _english, _chinese in FORMAT_VALUES}


def environment() -> list[str]:
    texts = '\n'.join(_source_texts())
    for name, _english, _chinese in ENVIRONMENT:
        if f"'{name}'" not in texts and f'"{name}"' not in texts:
            raise SystemExit(f'public_surface: {name} is read nowhere in the code')
    return [name for name, _english, _chinese in ENVIRONMENT]


def surface() -> dict:
    groups = _imported('eeglayoutlab.adapters.extensions.loader').GROUPS
    return {
        'schema': SCHEMA,
        'python': python_surface(),
        'plugin_groups': [f'eeglayoutlab.{group}' for group in groups],
        'declaration': declaration(),
        'reasons': reasons(),
        'command_line': command_line(),
        'environment': environment(),
        'formats': formats(),
        'format_values': format_values(),
    }


def lock_text(value: Mapping[str, Any]) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + '\n'


def formats_table(found: Mapping[str, list[str]], values: Mapping[str, Mapping[str, Any]], chinese: bool) -> str:
    """A row for each kind of ``FORMATS``, then one for the values of a ``format`` member (``FORMAT_VALUES``)."""
    head = ('| 类别 | 格式及其版本 |\n| --- | --- |' if chinese else '| Kind | Formats and their versions |\n| --- | --- |')
    rows = []
    for english, zh, families in FORMATS:
        names = '; '.join(', '.join(f'`{name}`' for name in found[family]) for family in families)
        rows.append(f'| {zh if chinese else english} | {names} |')
    names = '; '.join(', '.join(f'`{name}`' for name in values[family]['versions']) + (f'：{zh}' if chinese else
                                                                                         f': {english}')
                      for family, _of, english, zh in FORMAT_VALUES)
    rows.append(f'| {"`format` 成员的取值（不是 `schema`）" if chinese else "A value of a `format` member (no `schema`)"} '
                f'| {names} |')
    return '\n'.join([head, *rows])


def exit_codes_table() -> str:
    rows = ['| Command | `0` | `1` | `2` |', '| --- | --- | --- | --- |']
    for command, codes in EXIT_CODES.items():
        name = command if command == KIT else f'eeglayoutlab {"--version" if command == "version" else command}'
        rows.append(f'| `{name}` | ' + ' | '.join(codes.get(code, '—') for code in '012') + ' |')
    return '\n'.join(rows)


def _between(path: Path, marks: tuple[str, str], table: str) -> str:
    return _between_text(path.read_text(encoding='utf-8'), path, marks, table)


def _between_text(text: str, path: Path, marks: tuple[str, str], table: str) -> str:
    start, end = text.find(marks[0]), text.find(marks[1])
    if start < 0 or end < start:
        raise SystemExit(f'public_surface: {path.relative_to(ROOT)} lacks the markers {marks[0]}')
    return text[:start + len(marks[0])] + '\n' + table + '\n' + text[end:]


def environment_table(chinese: bool) -> str:
    rows = ['| 变量 | 含义 |' if chinese else '| Variable | What it names |', '| --- | --- |']
    rows += [f'| `{name}` | {zh if chinese else english[0].upper() + english[1:]} |'
             for name, english, zh in ENVIRONMENT]
    return '\n'.join(rows)


def page_text(path: Path, found: Mapping[str, list[str]], values: Mapping[str, Mapping[str, Any]]) -> str:
    chinese = path.name.endswith('.zh-CN.md')
    text = _between(path, _MARK, formats_table(found, values, chinese))
    return _between_text(text, path, _ENV_MARK, environment_table(chinese))


def main(argv: Any = None) -> int:
    parser = argparse.ArgumentParser(description='Write or check contracts/public-surface.json (plan 0007, slice 1).')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--write', action='store_true', help='write the lock file and the formats tables')
    group.add_argument('--check', action='store_true', help='exit 1 when the lock file or a table differs')
    args = parser.parse_args(argv)
    found = surface()
    wanted = {LOCK: lock_text(found),
              **{page: page_text(page, found['formats'], found['format_values']) for page in PAGES},
              COMMAND_LINE_PAGE: _between(COMMAND_LINE_PAGE, _EXIT_MARK, exit_codes_table())}
    if args.write:
        for path, text in wanted.items():
            path.write_text(text, encoding='utf-8')
        return 0
    stale = [str(path.relative_to(ROOT)) for path, text in wanted.items()
             if not path.exists() or path.read_text(encoding='utf-8') != text]
    if stale:
        print('public_surface: the public surface changed: ' + ', '.join(stale) + '. If the change is meant, run '
              'scripts/public_surface.py --write and record it in CHANGELOG.md (plan 0007, rule 4).', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
