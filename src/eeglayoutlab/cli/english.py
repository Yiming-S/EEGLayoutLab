"""The command line's refusals in English (plan 0007, slice 4).

The command line checks requests with the service's own code, whose refusals are written in Chinese for the web
app, which translates them with its catalogs (``webapp/lib/i18n``). The command line's interface is English, so it
prints them as the app shows them in English: ``english`` is the app's ``translateText(text, 'en')``
(``webapp/lib/i18n/core.ts``) on the same catalogs.

The package carries copies of the catalogs among its resources (``eeglayoutlab/resources/webapp/lib/i18n``), which
``python -m eeglayoutlab.cli.english --check`` holds equal to the app's (``--write`` copies). They are not in
``adapters.resources.NAMES``: that module is in every worker's closure, and no worker reads them.

One departure from the app: a text that no catalog entry or template matches is left as it is, at every depth. The
app then replaces the catalogs' phrases inside it, which can turn a folder named after a phrase into English or leave
Chinese words beside English ones; a path, a file name or a plugin's own text is data. ``tests/cli/test_english.py``
holds the two to the same text wherever the command line gives English. What the command line writes into a file
(``<name>.error.json``) keeps the service's text.
"""
from __future__ import annotations

import argparse
import functools
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Any, Optional, Sequence

from ..adapters import resources
from ..schemas import jsjson

__all__ = ['CATALOGS', 'english', 'copy_path', 'stale', 'main']

# The catalogs, in the order the app reads them (``core.ts``): a later entry of the same text replaces an earlier one.
CATALOGS = tuple(f'webapp/lib/i18n/{name}.json' for name in (
    'catalog', 'editor-catalog', 'simulation-catalog', 'documentation-catalog', 'workspace-catalog',
    'exports-catalog', 'projects-catalog', 'research-workflow-catalog', 'layout-recommendation-catalog'))

# JavaScript's ``\s``: Python's leaves out U+FEFF and counts U+001C–U+001F and U+0085.
_SPACE = '[\t\n\v\f\r    -     　﻿]'
_SPACES = re.compile(_SPACE + '+')
_TOKEN = re.compile(r'\{\{(\d+)\}\}')
_PIECE = re.compile(r'(\{\{\d+\}\})')
_ISOLATE = re.compile('[⁦-⁨]')
_PROTECTED = re.compile('([-])')
_ONE = re.compile(r'\b1 (regions|electrodes|sources|records|layouts|steps|points|trials)\b', re.ASCII)
_COLON = re.compile('：' + _SPACE + '*')


def _normal(text: str) -> str:
    return _SPACES.sub(' ', text).strip(_STRIP)


_STRIP = '\t\n\v\f\r                ' \
         '  　﻿'


def _units(text: str) -> int:
    """``text.length``: UTF-16 code units."""
    return len(text.encode('utf-16-le', 'surrogatepass')) // 2


class _Catalog:
    def __init__(self, entries: list[dict]):
        self.exact: dict[str, dict] = {}
        for entry in entries:
            self.exact[_normal(entry['source'])] = entry
        templates = []
        for entry in entries:
            source = entry['source']
            if not _TOKEN.search(source):
                continue
            tokens, pieces = [], []
            for piece in _PIECE.split(source):
                token = _TOKEN.fullmatch(piece)
                if token:
                    tokens.append(int(token.group(1)))
                    pieces.append('(.*?)')
                elif piece:
                    pieces.append(re.escape(piece))
            weight = _units(_TOKEN.sub('', source))
            if weight >= 4:
                templates.append((weight, entry, tokens, re.compile(''.join(pieces), re.DOTALL)))
        self.templates = [item[1:] for item in sorted(templates, key=lambda item: -item[0])]

    def translated(self, text: str, depth: int = 0) -> Optional[str]:
        """The English of ``text`` by an entry or a template, its values translated the same way (a value no entry
        or template matches is kept); ``None`` at the top when nothing matches (the module's departure)."""
        clean = _normal(text)
        direct = self.exact.get(clean)
        if direct is not None:
            return direct['en']
        if depth < 3:
            for entry, tokens, pattern in self.templates:
                match = pattern.fullmatch(clean)
                if match is None:
                    continue
                values = {}
                for i, token in enumerate(tokens):
                    value = self.translated(match.group(i + 1), depth + 1)
                    values[token] = match.group(i + 1) if value is None else value
                return _TOKEN.sub(lambda token: values.get(int(token.group(1)), ''), entry['en'])
        return None


def copy_path(name: str) -> Path:
    """The package's copy of the catalog ``name`` (one of ``CATALOGS``), where the imported package is."""
    return Path(resources.code_tree(None)) / resources.DIRECTORY / name


def stale(tree: Optional[Path] = None, repository: Optional[Path] = None) -> list[str]:
    """The catalogs whose copy under ``tree`` (a checkout's ``src``) is missing or differs from the app's file."""
    tree = Path(tree or resources.code_tree(None))
    repository = repository or resources.checkout(tree)
    if repository is None:
        raise ValueError(f'{tree} is not the src directory of a checkout')
    return [name for name in CATALOGS if not (tree / resources.DIRECTORY / name).is_file()
            or (tree / resources.DIRECTORY / name).read_bytes() != (Path(repository) / name).read_bytes()]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check or write the package's copies of the web app's catalogs.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--check', action='store_true', help='fail when a copy differs from its file')
    action.add_argument('--write', action='store_true', help='copy every file that differs')
    args = parser.parse_args(argv)
    tree = Path(resources.code_tree(None))
    repository = resources.checkout(tree)
    if repository is None:
        print(f'{tree} is not the src directory of a checkout', file=sys.stderr)
        return 1
    differing = stale(tree, repository)
    if args.check:
        for name in differing:
            print(f'{resources.DIRECTORY}/{name} is not {name}; run: python -m eeglayoutlab.cli.english --write',
                  file=sys.stderr)
        return 1 if differing else 0
    for name in differing:
        target = tree / resources.DIRECTORY / name
        os.makedirs(target.parent, exist_ok=True)
        shutil.copyfile(Path(repository) / name, target)
    print(f'{len(differing)} of {len(CATALOGS)} catalogs copied')
    return 0


@functools.lru_cache(maxsize=1)
def _catalog() -> Optional[_Catalog]:
    entries: list[dict] = []
    try:
        for name in CATALOGS:
            with open(copy_path(name), encoding='utf-8') as handle:
                value = jsjson.parse(handle.read())
            entries += [entry for entry in value.values()
                        if isinstance(entry, dict) and isinstance(entry.get('source'), str)
                        and isinstance(entry.get('en'), str)]
    except (OSError, ValueError, AttributeError):
        return None
    return _Catalog(entries)


def _protected(text: str) -> tuple[str, list[str]]:
    """``protectIsolates``: the isolated runs of ``text`` (data, as a plugin's own label) as placeholders."""
    runs: list[str] = []
    out, last, depth, start = '', 0, 0, 0
    for index, character in enumerate(text):
        if '⁦' <= character <= '⁨':
            if depth == 0:
                start = index
            depth += 1
        elif character == '⁩' and depth > 0:
            depth -= 1
            if depth == 0:
                out += text[last:start] + '' + chr(0xe100 + len(runs)) + ''
                runs.append(text[start:index + 1])
                last = index + 1
    if depth > 0:
        out += text[last:start] + '' + chr(0xe100 + len(runs)) + ''
        runs.append(text[start:])
        last = len(text)
    return out + text[last:], runs


def english(text: Any) -> Any:
    """``translateText(text, 'en')`` of the web app: ``text`` as the app shows it in English; ``text`` itself when
    it is not a string, or the catalogs cannot be read."""
    catalog = _catalog()
    if not isinstance(text, str) or catalog is None or not text.strip(_STRIP):
        return text
    shown, runs = _protected(text) if _ISOLATE.search(text) else (text, [])
    body = shown.strip(_STRIP)
    leading = shown[:len(shown) - len(shown.lstrip(_STRIP))]
    trailing = shown[len(shown.rstrip(_STRIP)):] if body else ''
    result = catalog.translated(body)
    if result is None:
        return text
    result = _COLON.sub(': ', _ONE.sub(lambda match: '1 ' + match.group(1)[:-1], result).replace('、', ', '))
    done = leading + result + trailing
    if not runs:
        return done
    return _PROTECTED.sub(lambda match: runs[ord(match.group(1)) - 0xe100]
                          if ord(match.group(1)) - 0xe100 < len(runs) else match.group(0), done)


if __name__ == '__main__':
    sys.exit(main())
