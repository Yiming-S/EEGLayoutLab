#!/usr/bin/env python3
"""Adds the public Conda channel and the one-line installer to a built website.

``pages.yml`` runs it on the built showcase, so the site serves, beside the pages:

    conda/{noarch,osx-arm64,linux-64}/   the packages of every published release, with the index conda reads
    conda/latest                         the newest version, which install.sh reads
    environment.yml                      `conda env create -f URL` for the newest version
    environment-X.Y.Z.yml                the same for each version, to cite or attach to a paper
    install.sh                           scripts/install.sh

The packages are the ``.conda`` assets of the published ``vX.Y.Z`` releases on GitHub, each checked against the
SHA-256 GitHub records for it. Drafts, pre-releases and packages of any other name are left out or refused.

A file name keeps its content for good: a lock file names a package by its SHA-256, and each release builds
cortech again under the same name with other bytes. So the oldest release that published a name provides it.

Needs only the standard library, ``rattler-index`` and ``zstd`` (a .conda archive holds its metadata in a .tar.zst).
``--packages DIR`` takes the ``.conda`` files of a directory instead of the releases, for a check without a network.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
from typing import Any, Optional
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'Yiming-S/EEGLayoutLab'
SITE_URL = 'https://eeglayout.org'
APPLICATION = 'eeglayoutlab'
# The packages the channel may hold; everything else comes from conda-forge.
SUBDIRS = {APPLICATION: ('noarch',), 'cortech': ('osx-arm64', 'linux-64')}
RELEASE_TAG = re.compile(r'v\d+\.\d+\.\d+\Z')
VERSION = re.compile(r'\d+\.\d+\.\d+\Z')
# GitHub Pages refuses a site over 1 GB; each release adds about 20 MB.
SITE_WARNING_BYTES = 800_000_000


class ChannelError(RuntimeError):
    """The channel cannot be built as described."""


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split('.'))


def published_packages(releases: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The ``.conda`` assets of the published releases, one per file name: the oldest release's."""
    chosen: dict[str, dict[str, str]] = {}
    public = [release for release in releases
              if not release['draft'] and not release['prerelease'] and RELEASE_TAG.match(release['tag_name'])]
    for release in sorted(public, key=lambda item: item['published_at']):
        for asset in release['assets']:
            name = asset['name']
            if not name.endswith('.conda') or name in chosen:
                continue
            algorithm, _, digest = str(asset.get('digest') or '').partition(':')
            if algorithm != 'sha256' or not digest:
                raise ChannelError(f'{release["tag_name"]}: GitHub gives no SHA-256 for {name}')
            chosen[name] = {'name': name, 'tag': release['tag_name'], 'sha256': digest,
                            'url': asset['browser_download_url']}
    return list(chosen.values())


def _get(url: str, accept: Optional[str] = None) -> bytes:
    if urllib.parse.urlsplit(url).scheme != 'https':
        raise ChannelError(f'refusing a URL that is not https: {url}')
    request = urllib.request.Request(url, headers={'User-Agent': 'EEGLayoutLab-Channel/1.0'})
    if accept:
        request.add_header('Accept', accept)
        token = os.environ.get('GH_TOKEN')
        if token:
            # Unredirected: the token is for the API host alone.
            request.add_unredirected_header('Authorization', f'Bearer {token}')
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def fetch_releases(repository: str) -> list[dict[str, Any]]:
    releases: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = json.loads(_get(f'https://api.github.com/repos/{repository}/releases?per_page=100&page={page}',
                                'application/vnd.github+json'))
        releases.extend(batch)
        if len(batch) < 100:
            return releases
        page += 1


def download(packages: list[dict[str, str]], directory: Path) -> list[Path]:
    paths = []
    for package in packages:
        content = _get(package['url'])
        digest = hashlib.sha256(content).hexdigest()
        if digest != package['sha256']:
            raise ChannelError(f'{package["name"]} ({package["tag"]}): SHA-256 {digest}, expected {package["sha256"]}')
        path = directory / package['name']
        path.write_bytes(content)
        paths.append(path)
        print(f'  {package["tag"]}: {package["name"]} ({len(content) / 1e6:.1f} MB, SHA-256 verified)', flush=True)
    return paths


def package_metadata(path: Path) -> dict[str, Any]:
    """``info/index.json`` of a ``.conda`` archive."""
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if name.startswith('info-') and name.endswith('.tar.zst')]
        if len(members) != 1:
            raise ChannelError(f'{path.name} is not a .conda package')
        packed = archive.read(members[0])
    unpacked = subprocess.run(['zstd', '-dc'], input=packed, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(unpacked)) as info:
        member = info.extractfile('info/index.json')
        if member is None:
            raise ChannelError(f'{path.name} holds no info/index.json')
        return json.load(member)


def place(paths: list[Path], channel: Path) -> list[str]:
    """Copies each package into the subdirectory it was built for; returns the application's versions, oldest first."""
    versions = []
    held = set()
    for path in paths:
        meta = package_metadata(path)
        name, subdir = meta['name'], meta['subdir']
        if subdir not in SUBDIRS.get(name, ()):
            raise ChannelError(f'{path.name} is {name} for {subdir}, which this channel does not hold')
        if path.name != f'{name}-{meta["version"]}-{meta["build"]}.conda':
            raise ChannelError(f'{path.name} holds {name} {meta["version"]} {meta["build"]}')
        if name == APPLICATION:
            if not VERSION.match(meta['version']):
                raise ChannelError(f'{path.name}: version {meta["version"]} is not X.Y.Z')
            versions.append(meta['version'])
        held.add((name, subdir))
        (channel / subdir).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, channel / subdir / path.name)
    missing = [f'{name} ({subdir})' for name, subdirs in SUBDIRS.items() for subdir in subdirs
               if (name, subdir) not in held]
    if missing:
        raise ChannelError(f'no package for {", ".join(missing)}')
    return sorted(set(versions), key=version_key)


def environment_file(version: str, site_url: str) -> str:
    # pip is named because not every tool adds it when Python is only a dependency of what is asked for (micromamba
    # 2.10 does not), and a plugin is installed with the environment's own pip.
    return (f'# EEGLayoutLab {version} (macOS 14+ on Apple Silicon, Linux x86_64):\n'
            f'#   conda env create -f {site_url}/environment-{version}.yml\n'
            f'#   conda activate {APPLICATION}\n'
            f'#   {APPLICATION} quickstart\n'
            f'name: {APPLICATION}\n'
            'channels:\n'
            f'  - {site_url}/conda\n'
            '  - conda-forge\n'
            '  - nodefaults\n'
            'dependencies:\n'
            f'  - {APPLICATION}={version}\n'
            '  - pip\n')


def write_site_files(site: Path, versions: list[str], site_url: str) -> None:
    for version in versions:
        (site / f'environment-{version}.yml').write_text(environment_file(version, site_url), encoding='utf-8')
    (site / 'environment.yml').write_text(environment_file(versions[-1], site_url), encoding='utf-8')
    (site / 'conda/latest').write_text(f'{versions[-1]}\n', encoding='utf-8')
    shutil.copyfile(ROOT / 'scripts/install.sh', site / 'install.sh')


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='Add the Conda channel and install.sh to a built website.')
    parser.add_argument('--site', type=Path, required=True, metavar='DIR', help='the built website, which is extended')
    parser.add_argument('--packages', type=Path, metavar='DIR',
                        help='take the .conda files of DIR instead of those of the published releases')
    parser.add_argument('--repository', default=REPOSITORY, metavar='OWNER/NAME')
    parser.add_argument('--site-url', default=SITE_URL, metavar='URL', help='where the site is served')
    args = parser.parse_args(argv)

    if not args.site.is_dir():
        raise ChannelError(f'{args.site} is not a directory')
    channel = args.site / 'conda'
    if channel.exists():
        raise ChannelError(f'{channel} exists already')
    with tempfile.TemporaryDirectory() as scratch:
        if args.packages:
            paths = sorted(args.packages.glob('*.conda'))
        else:
            paths = download(published_packages(fetch_releases(args.repository)), Path(scratch))
        versions = place(paths, channel)
    subprocess.run(['rattler-index', 'fs', str(channel)], check=True)
    write_site_files(args.site, versions, args.site_url.rstrip('/'))
    total = sum(path.stat().st_size for path in args.site.rglob('*') if path.is_file())
    print(f'Channel with EEGLayoutLab {", ".join(versions)}; the site is {total / 1e6:.0f} MB', flush=True)
    if total > SITE_WARNING_BYTES:
        print('::warning::The site is close to the 1 GB limit of GitHub Pages; the channel needs another host.',
              flush=True)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ChannelError, OSError, subprocess.CalledProcessError) as err:
        print(f'conda_channel: {err}', file=sys.stderr, flush=True)
        sys.exit(1)
