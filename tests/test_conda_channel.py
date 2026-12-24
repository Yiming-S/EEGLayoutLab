"""``scripts/conda_channel.py``: which packages the public channel holds, and the files written beside it."""
from __future__ import annotations

import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import zipfile

import conda_channel
import pytest
import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[1]
NAMES = {
    'eeglayoutlab-1.0.0-py_0.conda': ('eeglayoutlab', '1.0.0', 'py_0', 'noarch'),
    'eeglayoutlab-1.10.0-py_0.conda': ('eeglayoutlab', '1.10.0', 'py_0', 'noarch'),
    'eeglayoutlab-1.9.0-py_0.conda': ('eeglayoutlab', '1.9.0', 'py_0', 'noarch'),
    'cortech-0.1-mac_0.conda': ('cortech', '0.1', 'mac_0', 'osx-arm64'),
    'cortech-0.1-linux_0.conda': ('cortech', '0.1', 'linux_0', 'linux-64'),
}


def _release(tag: str, day: int, *names: str, draft: bool = False, prerelease: bool = False) -> dict:
    return {'tag_name': tag, 'draft': draft, 'prerelease': prerelease, 'published_at': f'2027-01-{day:02d}T00:00:00Z',
            'assets': [{'name': name, 'digest': f'sha256:{tag}-{name}', 'browser_download_url': f'https://x/{tag}/{name}'}
                       for name in names]}


@pytest.fixture
def packages(tmp_path: Path, monkeypatch) -> Path:
    directory = tmp_path / 'packages'
    directory.mkdir()
    for name in NAMES:
        (directory / name).write_text(name, encoding='utf-8')
    monkeypatch.setattr(conda_channel, 'package_metadata',
                        lambda path: dict(zip(('name', 'version', 'build', 'subdir'), NAMES[path.name])))
    return directory


def test_takes_each_file_name_from_the_oldest_published_release() -> None:
    chosen = conda_channel.published_packages([
        _release('v1.1.0', 9, 'cortech-0.1-mac_0.conda', 'eeglayoutlab-1.1.0-py_0.conda', 'SHA256SUMS.txt'),
        _release('v1.0.0', 2, 'cortech-0.1-mac_0.conda', 'eeglayoutlab-1.0.0-py_0.conda'),
        _release('data-1.0.0', 1, 'cortech-0.1-mac_0.conda'),
        _release('v1.2.0', 10, 'eeglayoutlab-1.2.0-py_0.conda', draft=True),
        _release('v1.3.0', 11, 'eeglayoutlab-1.3.0-py_0.conda', prerelease=True),
    ])
    assert [(item['tag'], item['name']) for item in chosen] == [
        ('v1.0.0', 'cortech-0.1-mac_0.conda'), ('v1.0.0', 'eeglayoutlab-1.0.0-py_0.conda'),
        ('v1.1.0', 'eeglayoutlab-1.1.0-py_0.conda')]
    assert chosen[0]['sha256'] == 'v1.0.0-cortech-0.1-mac_0.conda'


def test_refuses_an_asset_without_a_digest_and_a_download_that_does_not_match(tmp_path: Path, monkeypatch) -> None:
    release = _release('v1.0.0', 1, 'eeglayoutlab-1.0.0-py_0.conda')
    release['assets'][0]['digest'] = None
    with pytest.raises(conda_channel.ChannelError, match='no SHA-256'):
        conda_channel.published_packages([release])
    monkeypatch.setattr(conda_channel, '_get', lambda url: b'other bytes')
    with pytest.raises(conda_channel.ChannelError, match='expected 00'):
        conda_channel.download([{'name': 'a.conda', 'tag': 'v1.0.0', 'sha256': '00', 'url': 'https://x/a'}], tmp_path)
    assert not list(tmp_path.iterdir())


def test_places_packages_and_writes_the_files_the_installers_read(packages: Path, tmp_path: Path) -> None:
    site = tmp_path / 'site'
    site.mkdir()
    versions = conda_channel.place(sorted(packages.iterdir()), site / 'conda')
    assert versions == ['1.0.0', '1.9.0', '1.10.0']
    assert {str(path.relative_to(site / 'conda')) for path in (site / 'conda').rglob('*.conda')} == {
        f'{subdir}/{name}' for name, (_, _, _, subdir) in NAMES.items()}
    conda_channel.write_site_files(site, versions, conda_channel.SITE_URL)
    assert (site / 'conda/latest').read_text() == '1.10.0\n'
    assert (site / 'install.sh').read_bytes() == (ROOT / 'scripts/install.sh').read_bytes()
    environment = yaml.safe_load((site / 'environment-1.0.0.yml').read_text())
    # pip beside the application: not every tool adds it by itself (micromamba 2.10 does not), and a plugin is
    # installed with it.
    assert environment == {'name': 'eeglayoutlab', 'dependencies': ['eeglayoutlab=1.0.0', 'pip'],
                           'channels': ['https://eeglayout.org/conda', 'conda-forge', 'nodefaults']}
    assert yaml.safe_load((site / 'environment.yml').read_text())['dependencies'] == ['eeglayoutlab=1.10.0', 'pip']


@pytest.mark.parametrize('name, metadata, message', [
    ('numpy-2.3.0-py_0.conda', ('numpy', '2.3.0', 'py_0', 'noarch'), 'does not hold'),
    ('cortech-0.1-win_0.conda', ('cortech', '0.1', 'win_0', 'win-64'), 'does not hold'),
    ('eeglayoutlab-2.0.0-py_0.conda', ('eeglayoutlab', '1.0.0', 'py_0', 'noarch'), 'holds eeglayoutlab 1.0.0'),
    ('eeglayoutlab-1.0.0rc1-py_0.conda', ('eeglayoutlab', '1.0.0rc1', 'py_0', 'noarch'), 'not X.Y.Z'),
])
def test_refuses_a_package_it_should_not_hold(packages: Path, tmp_path: Path, monkeypatch, name: str,
                                              metadata: tuple[str, ...], message: str) -> None:
    (packages / name).write_text('x', encoding='utf-8')
    monkeypatch.setitem(NAMES, name, metadata)
    with pytest.raises(conda_channel.ChannelError, match=message):
        conda_channel.place(sorted(packages.iterdir()), tmp_path / 'conda')


def test_refuses_a_channel_that_lacks_a_platform(packages: Path, tmp_path: Path) -> None:
    (packages / 'cortech-0.1-linux_0.conda').unlink()
    with pytest.raises(conda_channel.ChannelError, match=r'no package for cortech \(linux-64\)'):
        conda_channel.place(sorted(packages.iterdir()), tmp_path / 'conda')


@pytest.mark.skipif(shutil.which('zstd') is None, reason='needs zstd')
def test_reads_the_metadata_of_a_package(tmp_path: Path) -> None:
    content = json.dumps({'name': 'eeglayoutlab', 'subdir': 'noarch'}).encode()
    unpacked = io.BytesIO()
    with tarfile.open(fileobj=unpacked, mode='w') as tar:
        entry = tarfile.TarInfo('info/index.json')
        entry.size = len(content)
        tar.addfile(entry, io.BytesIO(content))
    packed = subprocess.run(['zstd', '-c'], input=unpacked.getvalue(), capture_output=True, check=True).stdout
    path = tmp_path / 'a.conda'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('metadata.json', '{}')
        archive.writestr('info-a.tar.zst', packed)
        archive.writestr('pkg-a.tar.zst', b'')
    assert conda_channel.package_metadata(path) == {'name': 'eeglayoutlab', 'subdir': 'noarch'}
