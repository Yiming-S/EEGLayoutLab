#!/usr/bin/env python3
"""Keeps the website's links to the documentation working once the documentation has versions.

``pages.yml`` runs it on the built site, after the documentation is in place. Until the first release the
documentation is at ``/docs/<page>/``. From then on ``mike`` keeps one copy for each release, and the site serves

    docs/<version>/   each release, and docs/latest, the newest of them
    docs/dev/         the documentation of main
    docs/index.html   a page that forwards to docs/latest/

so ``/docs/<page>/``, which the showcase, the application and older links name, would be a 404. This script

1. writes a page at the address without a version, for every page of ``docs/latest`` and then for every page that
   only ``docs/dev`` has, which forwards to it and keeps the query and the fragment. Nothing that exists is
   replaced, and a site whose documentation has no versions is left as it is;
2. then reads every link to ``/docs/…`` in the pages outside ``docs/`` and fails, naming the link and its pages,
   when one leads nowhere.

Needs only the standard library.
"""
from __future__ import annotations

import argparse
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import sys
from typing import Optional
import urllib.parse

DOCS = 'docs'
# Where an address without a version leads: the newest release, and main for a page that no release has yet.
SOURCES = ('latest', 'dev')
# What the documentation's own trees hold besides pages; the site has one 404 page, at its root.
NOT_PAGES = ('404.html',)
# The page `mike set-default` writes at docs/index.html, with the canonical address search engines are given.
PAGE = '''<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Redirecting</title>
  <link rel="canonical" href="{href}">
  <noscript>
    <meta http-equiv="refresh" content="1; url={href}" />
  </noscript>
  <script>
    window.location.replace(
      {script} + window.location.search + window.location.hash
    );
  </script>
</head>
<body>
  Redirecting to <a href="{href}">{href}</a>...
</body>
</html>
'''


def _pages(top: Path) -> list[Path]:
    """The pages of the tree ``top``, relative to it, in order. ``docs/latest`` may be a link to its version."""
    real = Path(os.path.realpath(top))
    found = []
    for directory, _, names in os.walk(real):
        found += [Path(directory, name).relative_to(real) for name in names
                  if name.endswith('.html') and name not in NOT_PAGES]
    return sorted(found)


def target(page: Path, source: str) -> str:
    """The address of ``page`` (relative to ``docs/<source>``) as seen from its place directly under ``docs/``."""
    parts = page.parts[:-1] if page.name == 'index.html' else page.parts
    address = '/'.join(urllib.parse.quote(part) for part in (source, *parts))
    return '../' * (len(page.parts) - 1) + address + ('/' if page.name == 'index.html' else '')


def forward(site: Path) -> dict[str, int]:
    """Writes the forwarding pages of ``site`` and returns how many lead to each of ``SOURCES``; ``{}`` when the
    documentation has no versions. What ``docs/`` holds already (the versions, ``dev``, mike's own files) is not
    written into."""
    docs = site / DOCS
    if not (docs / SOURCES[0]).is_dir():
        return {}
    taken = {entry.name for entry in docs.iterdir()}
    written = {}
    for source in SOURCES:
        written[source] = 0
        if not (docs / source).is_dir():
            continue
        for page in _pages(docs / source):
            place = docs / page
            if page.parts[0] in taken or place.exists():
                continue
            address = target(page, source)
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_text(PAGE.format(href=html.escape(address, quote=True), script=json.dumps(address)),
                             encoding='utf-8')
            written[source] += 1
    return written


class _Links(HTMLParser):
    """The ``href`` values of a page that start with ``/docs/``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        self.found += [value for name, value in attrs if name == 'href' and value and value.startswith(f'/{DOCS}/')]


def served(site: Path, address: str) -> bool:
    """Whether GitHub Pages answers ``address`` (a path from the site's root, with any query and fragment) from the
    files of ``site``: the file, ``<path>.html``, or the ``index.html`` of the directory."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(address).path)
    parts = [part for part in path.split('/') if part]
    if '..' in parts:
        return False
    place = site.joinpath(*parts)
    if path.endswith('/'):
        return (place / 'index.html').is_file()
    return place.is_file() or place.with_name(place.name + '.html').is_file() or (place / 'index.html').is_file()


def check(site: Path) -> tuple[int, dict[str, list[str]]]:
    """``(links, lost)``: how many links to ``/docs/…`` the pages outside ``docs/`` hold, and those that lead
    nowhere, each with the pages that hold it."""
    links = 0
    lost: dict[str, list[str]] = {}
    for directory, directories, names in os.walk(site):
        if Path(directory) == site:
            directories[:] = [name for name in directories if name != DOCS]
        directories.sort()
        for name in sorted(names):
            if not name.endswith('.html'):
                continue
            page = Path(directory, name)
            reader = _Links()
            reader.feed(page.read_text(encoding='utf-8', errors='replace'))
            reader.close()
            links += len(reader.found)
            for address in dict.fromkeys(reader.found):
                if not served(site, address):
                    lost.setdefault(address, []).append(page.relative_to(site).as_posix())
    return links, lost


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or '').splitlines()[0])
    parser.add_argument('--site', type=Path, required=True, metavar='DIR',
                        help='the built website, with the documentation under docs/')
    site = parser.parse_args(argv).site
    if not (site / DOCS).is_dir():
        raise SystemExit(f'{site} has no {DOCS}/: build the documentation into it first')
    written = forward(site)
    if written:
        print('Addresses without a version: '
              + ', '.join(f'{count} forward to {DOCS}/{source}/' for source, count in written.items()), flush=True)
    else:
        print('The documentation has no versions: its pages are at the addresses without one', flush=True)
    links, lost = check(site)
    for address, pages in lost.items():
        print(f'::error::{address} leads nowhere; it is linked from {", ".join(pages)}', flush=True)
    print(f'{links} links to /{DOCS}/ outside it; {len(lost)} lead nowhere', flush=True)
    return 1 if lost else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except OSError as err:
        print(f'docs_links: {err}', file=sys.stderr, flush=True)
        sys.exit(1)
