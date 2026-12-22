#!/usr/bin/env python3
"""Local pre-release verifier for the EEG Layout Lab version in pyproject.toml (never pushes, tags or uploads).

Checks:
1. Version consistency across the seven version fields (pyproject.toml, webapp/package.json, the top level and
   `packages[""]` of webapp/package-lock.json, recipe.yaml, CITATION.cff and .zenodo.json), and confirms every
   data package in data/packages.json accepts that version (`>=0.2.0,<2.0.0`, the range of the packages' manifests
   since 0.4.0).
2. The 15 data packages of data/packages.json: each entry's range, content digest, sizes and manifest digest against
   the values pinned here (the manifests of 0.4.0; the contents and archives of 0.3.0), and the 21 files of
   data/manifest.json. With `--verify-archives DIR`, the manifests in DIR (`<name>-<version>.json`, as
   `eeglayoutlab data install --from DIR` finds them) are checked against data/packages.json, and the archive each
   names (in DIR, or in `--archive-dir`) against that manifest's size and SHA-256: `base` and `scalp-node-table` must
   be there, any other package is checked when its manifest is. The 0.4.0 manifests and the 0.3.0 archives are in
   two directories: `--verify-archives <0.4.0 manifests> --archive-dir <0.3.0 mirror>`.
3. Three-command onboarding (`quickstart`, `doctor`, `scripts/setup_local.py`) and local web UI missing-data
   guidance (`/api/data-status`, `DataReadinessNotice`) wiring.
4. All 9 GitHub Actions workflows parse cleanly with read-only top-level permissions, and release metadata
   files (`CITATION.cff`, `.zenodo.json`, `SECURITY.md`, `THIRD_PARTY_NOTICES.md`, `CHANGELOG.md`, `mkdocs.yml`)
   are present and valid.
5. CHANGELOG.md: its first `## ` heading is `## X.Y.Z — YYYY-MM` for that version. A missing heading is reported
   as the next step, not as a failure: the script reports readiness and does not block work in progress.
6. The packages a release needs published (`PUBLISHED_FOR_RELEASE`, plan 0007, Q9: those built from Ernie) have an
   https URL in data/packages.json; a package without one is reported as the next step, like the heading. The
   others may have none (`data build --unpublished`): the IXI heads wait for their licence (U20).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

# Plan 0007, Q9: the packages built from Ernie are published (the GitHub Release data-1.0.0) before the 1.0.0 tag;
# the two skull tables join them once their archives are written, and the IXI heads once their licence is settled
# (U20).
PUBLISHED_FOR_RELEASE = ('base', 'scalp-node-table', 'head-ernie_xh')

EXPECTED_WORKFLOWS = {
    'checks.yml',
    'docs.yml',
    'pages.yml',
    'data.yml',
    'install.yml',
    'application.yml',
    'package.yml',
    'browser.yml',
    'release.yml',
}

# The 15 packages of data/packages.json, in its order, each at version 1.0.0: (manifest_sha256, content_sha256,
# total_size, archive_size). The manifests are those of 0.4.0, which accept code `>=0.2.0,<2.0.0`; the contents and
# archives are those of 0.3.0 (phase 4 plan 0001, slice 16, decision 3).
EXPECTED_PACKAGES = {
    'base': ('803d7ac1034279c61bb05fc0e83d647c60f77061478d8202550bec473f28435c',
             '01083d8e504feee233b8a4142ce3a0204ad48b28550c3ee06c59b4206ef9c694',
             406226293, 406261760),
    'scalp-node-table': ('74834349ff97433b57a8c827bed257e7ca9e3412cf97511312a027b8716e39f6',
                         '9a99d6420362fe060a9c30862a89a288e325c836f494071f799804daca652bd6',
                         1395744261, 1395752960),
    'scalp-node-table-skull_x0.5': ('41787544f7eb9900954fea6d26aa6e901079cb045d0ea770a4aa09ae0493a5c1',
                                    '10235c1c03fcc0ea061fd121ffcdc5771375220de5260a21c151b5a4c073ad59',
                                    1395752118, 1395763200),
    'scalp-node-table-skull_x2': ('1481d185901454078d401f698d902511d5985915ce6000c2971489aecebc422d',
                                  '0e8f744af8591468f868b205756c58538147ec86f338636312cc8712d8152545',
                                  1395734795, 1395742720),
    'head-ernie_xh': ('257099e51789e933bb40fb219bb77bbfbfd7c1750d1585bd32556094c52d7996',
                      '7733154c872c217a0223d976a66dad68d574fd5f381f7a16f673e5be4f97bcc5',
                      1399296767, 1399316480),
    'head-ixi002': ('23b0c35d8bef004494d88fc99d6033f5daa6c7ad45574f00fc2ba466f621531d',
                    'f26ce38a0d428a526f50011dd5952fbc42f8a1d854f4fc065ff770e3873deb1a',
                    1123995594, 1124014080),
    'head-ixi012': ('d0849d5ab49d9ffee9687c5ffa5dc1b14ad14617224a222ca6fbc7ccd72d93ca',
                    '22d522b5cf240b322f6db1ec99c742bec79ac3109e2cfa236816b66cc06f0a9d',
                    1257188833, 1257205760),
    'head-ixi013': ('5c73f6052b7def5236b6dbce795e7eacd289f132784da10b9f0f7e9622a96568',
                    '70cc11a784eda6c759d3fd3ef11f5dda37991871385f81725fbe5439d7a6bccc',
                    1238023680, 1238036480),
    'head-ixi015': ('d9824e1939ad41d21f022d254f1a14c9ec4b784d76e26dd613082036fbd187ba',
                    '47ed0e70eb9baf49c034a275c43ae646798fa97b500800d1ae3b72b049cf3aff',
                    1181361304, 1181378560),
    'head-ixi017': ('58a32e5e30edbc47b5e3528ffea1ff44e5698f5c06e922dc9511f3c384aa4896',
                    '2aa5fc7eb8f2a4772a0db54419af6556499839fc7dde4be662917d1d809ce663',
                    1189364321, 1189376000),
    'head-ixi019': ('3203964ebe5302c0b032ac84de9b2883471bbabdb534c5968d6df0b7a0602b07',
                    '924600970cef09136b1eb6c3e97f9255795466fb7a1142d10145666572588f1b',
                    1268952987, 1268971520),
    'head-ixi020': ('62404d73c92654e2dce834cd0fbf5b91f9446cffe3f86cd4038d14640bca7806',
                    'd38d1c810195e4d19e311c3426c02682bc110d582e997414cac71484bd5e20dc',
                    1231637975, 1231656960),
    'head-ixi035': ('b8f15f62674f74424651f30976b8f19806020eae709ae99cd4b2d046a9999255',
                    '01c1f63053f2ada08778be2c561ca7776033e9b92465799ced8ec4100a971929',
                    1203716155, 1203732480),
    'head-ixi230': ('476666a9cf560f9e6cf309c0dd34bdb17efb070632b7ecb48d2616d6b91406d3',
                    '3568465ea6fa4ab178fa6f34ea44369030d888bc4d0e8d4915201020b64525fb',
                    1127650569, 1127669760),
    'head-ixi231': ('56f78790e7571a71e11a3d6016c19de69e9357a6232c75f358b70244dacc59e5',
                    '60cc785e9c341c50aa2b7325ed6a33904abe4871c47a6af432ed45d80977848f',
                    1114620086, 1114634240),
}
PACKAGE_VERSION = '1.0.0'
# The default set of `eeglayoutlab data install`: `--verify-archives` requires their manifests and archives.
DEFAULT_PACKAGES = ('base', 'scalp-node-table')


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _extract_regex(path: Path, pattern: str, label: str) -> str:
    text = path.read_text(encoding='utf-8')
    match = re.search(pattern, text, flags=re.MULTILINE)
    if not match:
        raise ValueError(f'{label}: could not extract version pattern in {path.relative_to(ROOT)}')
    return match.group(1)


VERSION_RE = re.compile(r'^[0-9]+\.[0-9]+\.[0-9]+$')
ACCEPTS_CODE = '>=0.2.0,<2.0.0'


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split('.'))


def _accepts(requirement: str, version: str) -> bool:
    """Whether ``version`` meets ``requirement``, read as ``eeglayoutlab.data.manifest.accepts`` reads it: comma-
    separated ``>=``, ``>``, ``<=``, ``<`` and ``==`` clauses on X.Y.Z versions."""
    have = _version_tuple(version)
    for clause in requirement.split(','):
        match = re.fullmatch(r'\s*(>=|<=|==|>|<)\s*([0-9]+\.[0-9]+\.[0-9]+)\s*', clause)
        if not match:
            raise ValueError(f'invalid version requirement {requirement!r}')
        want = _version_tuple(match[2])
        if not {'>=': have >= want, '<=': have <= want, '==': have == want, '>': have > want,
                '<': have < want}[match[1]]:
            return False
    return True


def check_versions(root: Path) -> tuple[str, list[str]]:
    notes: list[str] = []
    py_ver = _extract_regex(root / 'pyproject.toml', r'^version\s*=\s*"([^"]+)"', 'pyproject.toml')
    pkg_json = json.loads((root / 'webapp/package.json').read_text(encoding='utf-8'))
    web_ver = str(pkg_json.get('version', ''))
    lock_json = json.loads((root / 'webapp/package-lock.json').read_text(encoding='utf-8'))
    lock_ver = str(lock_json.get('version', ''))
    lock_root_ver = str(((lock_json.get('packages') or {}).get('') or {}).get('version', ''))
    recipe_ver = _extract_regex(
        root / 'packaging/conda-forge/eeglayoutlab/recipe.yaml',
        r'^\s*version:\s*"?([0-9]+\.[0-9]+\.[0-9]+)"?',
        'recipe.yaml',
    )
    cff_ver = _extract_regex(root / 'CITATION.cff', r'^version:\s*"?([0-9]+\.[0-9]+\.[0-9]+)"?', 'CITATION.cff')
    zenodo = json.loads((root / '.zenodo.json').read_text(encoding='utf-8'))
    zen_ver = str(zenodo.get('version', ''))

    versions = {
        'pyproject.toml': py_ver,
        'webapp/package.json': web_ver,
        'webapp/package-lock.json': lock_ver,
        'webapp/package-lock.json packages[""]': lock_root_ver,
        'recipe.yaml': recipe_ver,
        'CITATION.cff': cff_ver,
        '.zenodo.json': zen_ver,
    }
    unique = set(versions.values())
    if len(unique) != 1:
        raise ValueError(f'Version mismatch across metadata files: {versions}')
    current = next(iter(unique))
    if not VERSION_RE.fullmatch(current):
        raise ValueError(f'Version {current!r} is not of the form X.Y.Z')
    notes.append(f'Version {current} agrees across all {len(versions)} version fields')
    return current, notes


def check_changelog(root: Path, version: str) -> tuple[bool, list[str]]:
    """True when the first ``## `` heading of CHANGELOG.md is ``## {version} — YYYY-MM``."""
    lines = (root / 'CHANGELOG.md').read_text(encoding='utf-8').splitlines()
    first = next((line for line in lines if line.startswith('## ')), None)
    if first is not None and re.fullmatch(rf'## {re.escape(version)} — [0-9]{{4}}-[0-9]{{2}}', first):
        return True, [f'CHANGELOG.md opens with "{first}"']
    return False, []


def check_published(root: Path) -> tuple[list[str], list[str]]:
    """``(notes, missing)``: the packages of data/packages.json with URLs, each an https URL, and the packages of
    ``PUBLISHED_FOR_RELEASE`` without one (the next step before the tag, Q9). A URL that is not https fails."""
    packages = json.loads((root / 'data/packages.json').read_text(encoding='utf-8')).get('packages') or []
    published = []
    for pkg in packages:
        urls = pkg.get('urls') or []
        for url in urls:
            if not isinstance(url, str) or not url.startswith('https://'):
                raise ValueError(f"Package {pkg.get('name')} has a URL that is not https: {url!r}")
        if urls:
            published.append(pkg['name'])
    missing = [name for name in PUBLISHED_FOR_RELEASE if name not in published]
    notes = [f'{len(published)} of {len(packages)} data packages have a published URL'
             + (f' ({", ".join(published)})' if published else '')] if not missing else []
    return notes, missing


def check_data_packages(root: Path, version: str, manifest_dir: Path | None = None,
                        archive_dir: Path | None = None) -> list[str]:
    notes: list[str] = []
    packages_doc = json.loads((root / 'data/packages.json').read_text(encoding='utf-8'))
    if packages_doc.get('schema') != 'eeglayoutlab-data-index/1':
        raise ValueError('data/packages.json schema must be eeglayoutlab-data-index/1')
    packages: list[dict[str, Any]] = packages_doc.get('packages') or []
    names = [pkg.get('name') for pkg in packages]
    if names != list(EXPECTED_PACKAGES):
        raise ValueError(f'data/packages.json names {names}, expected the 15 packages {list(EXPECTED_PACKAGES)}')

    if not _accepts(ACCEPTS_CODE, version):
        raise ValueError(f'Version {version} is outside the data packages\' accepts_code range {ACCEPTS_CODE}')
    for pkg in packages:
        accepts = pkg.get('accepts_code')
        if accepts != ACCEPTS_CODE:
            raise ValueError(
                f"Package {pkg['name']} accepts_code={accepts!r} is not {ACCEPTS_CODE} (version {version})"
            )
        manifest_sha, content_sha, total_size, archive_size = EXPECTED_PACKAGES[pkg['name']]
        expected = {'version': PACKAGE_VERSION, 'manifest_sha256': manifest_sha, 'content_sha256': content_sha,
                    'total_size': total_size, 'archive_size': archive_size}
        for field, exp_val in expected.items():
            if pkg.get(field) != exp_val:
                raise ValueError(f"Package {pkg['name']} {field}={pkg.get(field)!r} != expected {exp_val!r}")

    by_name = {pkg['name']: pkg for pkg in packages}
    if by_name['scalp-node-table'].get('requires') != ['base']:
        raise ValueError("scalp-node-table must declare requires=['base']")

    manifest_doc = json.loads((root / 'data/manifest.json').read_text(encoding='utf-8'))
    base_files = manifest_doc.get('files') or []
    if len(base_files) != 21:
        raise ValueError(f'Expected 21 files in data/manifest.json, found {len(base_files)}')

    notes.append(
        f'data/packages.json verified: 15 packages accept {ACCEPTS_CODE}, which covers {version}; their manifest '
        'and content digests and sizes match the pinned values (base: 0.41 GB, 21 files)'
    )
    if manifest_dir is not None:
        notes += verify_staged_packages(packages, manifest_dir, archive_dir)
    return notes


def verify_staged_packages(packages: list[dict[str, Any]], manifest_dir: Path,
                           archive_dir: Path | None = None) -> list[str]:
    """Checks staged data packages against the index entries ``packages`` and reads nothing else: the manifest
    ``<name>-<version>.json`` in ``manifest_dir`` must have the entry's ``manifest_sha256``, and the archive it names,
    in ``archive_dir`` (default ``manifest_dir``), the manifest's size and SHA-256. The packages of
    ``DEFAULT_PACKAGES`` must be there; another package is checked when its manifest is there, and its archive when
    that is."""
    archive_dir = manifest_dir if archive_dir is None else archive_dir
    for directory in (manifest_dir, archive_dir):
        if not directory.is_dir():
            raise ValueError(f'Directory not found: {directory}')
    verified: list[str] = []
    manifest_only: list[str] = []
    absent: list[str] = []
    for pkg in packages:
        stem = f"{pkg['name']}-{pkg['version']}"
        required = pkg['name'] in DEFAULT_PACKAGES
        manifest_path = manifest_dir / f'{stem}.json'
        if not manifest_path.is_file():
            if required:
                raise ValueError(f'Missing manifest file {manifest_path}')
            absent.append(stem)
            continue
        raw = manifest_path.read_bytes()
        actual = hashlib.sha256(raw).hexdigest()
        if actual != pkg['manifest_sha256']:
            raise ValueError(f'{manifest_path.name} SHA-256 {actual} is not the {pkg["manifest_sha256"]} of '
                             'data/packages.json')
        manifest = json.loads(raw)
        archive = manifest.get('archive') or {}
        if (manifest.get('name'), manifest.get('version'), manifest.get('content_sha256')) != (
                pkg['name'], pkg['version'], pkg['content_sha256']) or archive.get('name') != f'{stem}.tar' \
                or archive.get('size') != pkg['archive_size']:
            raise ValueError(f'{manifest_path.name} does not describe the {stem} of data/packages.json')
        archive_path = archive_dir / archive['name']
        if not archive_path.is_file():
            if required:
                raise ValueError(f'Missing archive file {archive_path}')
            manifest_only.append(stem)
            continue
        size = archive_path.stat().st_size
        if size != archive['size']:
            raise ValueError(f'{archive_path.name} size {size} != {archive["size"]} of its manifest')
        digest = _sha256_file(archive_path)
        if digest != archive['sha256']:
            raise ValueError(f'{archive_path.name} SHA-256 {digest} != {archive["sha256"]} of its manifest')
        verified.append(stem)
    notes = [f'{len(verified)} staged package(s) verified, the manifest against data/packages.json and the archive '
             f'against its manifest: {", ".join(verified) or "none"}']
    if manifest_only:
        notes.append(f'Manifest verified, archive not in {archive_dir}: {", ".join(manifest_only)}')
    if absent:
        notes.append(f'Not staged in {manifest_dir}: {", ".join(absent)}')
    return notes


def check_onboarding_and_ui_guidance(root: Path) -> list[str]:
    required_paths = [
        'scripts/setup_local.py',
        'src/eeglayoutlab/cli/quickstart.py',
        'src/eeglayoutlab/server/routes/data_status.py',
        'webapp/components/data-readiness-notice.tsx',
        'webapp/scripts/build-browser-fixtures.mjs',
    ]
    for rel in required_paths:
        if not (root / rel).is_file():
            raise ValueError(f'Missing onboarding/UI/CI file: {rel}')

    # The banner names one package's install command, with the executable of the installed or the source form;
    # check-i18n.mjs checks the rendered commands, this only that the source still builds them.
    notice_src = (root / 'webapp/components/data-readiness-notice.tsx').read_text(encoding='utf-8')
    if not all(part in notice_src for part in ('data install ${target}', "'eeglayoutlab'", "'.venv/bin/eeglayoutlab'")):
        raise ValueError('DataReadinessNotice must build eeglayoutlab data install commands for the installed and '
                         'the source form')

    return [
        '3-command onboarding (quickstart, doctor, setup_local.py) and web UI /api/data-status banner verified'
    ]


def check_workflows_and_release_metadata(root: Path) -> list[str]:
    import yaml  # type: ignore[import-untyped]

    wf_dir = root / '.github/workflows'
    present = {p.name for p in wf_dir.glob('*.yml')}
    missing = EXPECTED_WORKFLOWS - present
    if missing:
        raise ValueError(f'Missing GitHub Actions workflows: {sorted(missing)}')

    for name in sorted(present):
        parsed = yaml.safe_load((wf_dir / name).read_text(encoding='utf-8'))
        if not isinstance(parsed, dict):
            raise ValueError(f'{name}: workflow YAML did not parse as mapping')
        if parsed.get('permissions') != {'contents': 'read'}:
            raise ValueError(f'{name}: top-level permissions must be {{"contents": "read"}}')

    for meta_rel in ('CITATION.cff', '.zenodo.json', 'SECURITY.md', 'THIRD_PARTY_NOTICES.md', 'CHANGELOG.md'):
        path = root / meta_rel
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f'Missing or empty release metadata file: {meta_rel}')

    cff_parsed = yaml.safe_load((root / 'CITATION.cff').read_text(encoding='utf-8'))
    if cff_parsed.get('cff-version') != '1.2.0' or cff_parsed.get('license') != 'GPL-3.0-only':
        raise ValueError('CITATION.cff must declare cff-version 1.2.0 and license GPL-3.0-only')

    mkdocs_text = (root / 'mkdocs.yml').read_text(encoding='utf-8')
    if 'provider: mike' not in mkdocs_text:
        raise ValueError('mkdocs.yml must configure extra.version.provider: mike')

    return [
        f'All {len(present)} GitHub Actions workflows, mike config, and release metadata files verified'
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Verify local readiness for a release of the EEG Layout Lab version in pyproject.toml.'
    )
    parser.add_argument('--root', type=Path, default=ROOT, help='Repository root to inspect')
    parser.add_argument('--check', action='store_true', default=True, help='Run non-mutating pre-release checks')
    parser.add_argument(
        '--verify-archives',
        type=Path,
        default=None,
        metavar='DIR',
        help='Also check the data package manifests in DIR (<name>-<version>.json) against data/packages.json and '
             'their .tar archives against the manifests (read only)',
    )
    parser.add_argument(
        '--archive-dir',
        type=Path,
        default=None,
        metavar='DIR',
        help='Where the .tar archives are, when not beside the manifests of --verify-archives',
    )
    args = parser.parse_args(argv)
    if args.archive_dir is not None and args.verify_archives is None:
        parser.error('--archive-dir needs --verify-archives')
    root = args.root.resolve()

    try:
        current_ver, ver_notes = check_versions(root)
        data_notes = check_data_packages(root, current_ver, args.verify_archives, args.archive_dir)
        ui_notes = check_onboarding_and_ui_guidance(root)
        wf_notes = check_workflows_and_release_metadata(root)
        changelog_ready, changelog_notes = check_changelog(root, current_ver)
        published_notes, unpublished = check_published(root)
    except Exception as exc:  # noqa: BLE001
        print(f'[FAIL] release readiness check failed: {exc}', file=sys.stderr)
        return 1

    print(f'EEG Layout Lab {current_ver} Pre-Release Check')
    for line in [*ver_notes, *data_notes, *ui_notes, *wf_notes, *changelog_notes, *published_notes]:
        print(f'  [ OK ] {line}')

    if changelog_ready and not unpublished:
        print(
            f'  [READY] The version fields and CHANGELOG.md are at {current_ver}, and the packages a release needs '
            f'are published; ready for the maintainer\'s commit and v{current_ver} tag (docs/release-checklist.md).'
        )
    if not changelog_ready:
        print(f'  [NEXT] add "## {current_ver} — YYYY-MM" to CHANGELOG.md (docs/release-checklist.md).')
    if unpublished:
        print(f'  [NEXT] publish {", ".join(unpublished)} and write their URLs into data/packages.json '
              '(data build --url-base, --unpublished for the others; docs/release-checklist.md).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
