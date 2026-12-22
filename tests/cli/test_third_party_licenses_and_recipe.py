"""Tests for Phase 3 Slice 9: ``webapp/scripts/third-party-licenses.mjs``, ``recipe.yaml`` and ``run_test.py``."""
from __future__ import annotations

from pathlib import Path
import json
import os
import stat
import subprocess
import sys
import tomllib

import pytest
from service.installed_support import fake_prefix

from .cli_support import NODE, ROOT, needs_node

LICENSE_SCRIPT = ROOT / 'webapp/scripts/third-party-licenses.mjs'
RECIPE_DIR = ROOT / 'packaging/conda-forge/eeglayoutlab'


def _project_version() -> str:
    return tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']


@needs_node
def test_third_party_web_licenses_script_includes_runtime_closure_and_excludes_build_only(tmp_path: Path) -> None:
    assert NODE is not None
    out_a = tmp_path / 'THIRD_PARTY_WEB_LICENSES_A.txt'
    out_b = tmp_path / 'THIRD_PARTY_WEB_LICENSES_B.txt'
    res_a = subprocess.run([NODE, str(LICENSE_SCRIPT), '--out', str(out_a)], cwd=ROOT,
                           check=True, capture_output=True, text=True)
    subprocess.run([NODE, str(LICENSE_SCRIPT), '--out', str(out_b)], cwd=ROOT,
                   check=True, capture_output=True, text=True)
    assert out_a.read_bytes() == out_b.read_bytes(), 'license output must be deterministic'
    text = out_a.read_text(encoding='utf-8')
    assert 'wrote ' in res_a.stdout

    # Must include core bundled client packages and their license texts
    for expected_pkg in (
        '- react@',
        '- react-dom@',
        '- @base-ui/react@',
        '- three@',
        '- recharts@',
        '- lucide-react@',
        '- clsx@',
        '- tailwind-merge@',
        '- vinext@',
    ):
        assert expected_pkg in text, f'missing {expected_pkg}'

    # Must exclude build-only native/CLI/type packages (LGPL sharp-libvips, CC-BY caniuse-lite, dev toolchains)
    for forbidden in (
        '- @img/sharp',
        '- caniuse-lite@',
        '- playwright@',
        '- oxlint@',
        '- typescript@',
        '- @types/',
        '- @vercel/og@',
        '- satori@',
    ):
        assert forbidden not in text, f'unexpected build-only package {forbidden} in bundled web licenses'


def test_conda_recipe_yaml_and_run_test_pass_in_installed_prefix(tmp_path: Path) -> None:
    recipe_text = (RECIPE_DIR / 'recipe.yaml').read_text(encoding='utf-8')
    assert 'nodejs >=22.18' in recipe_text
    assert 'THIRD_PARTY_WEB_LICENSES.txt' in recipe_text
    assert 'EEG_PACKAGE_VERSION=${{ version }} python run_test.py' in recipe_text
    assert '\n      - python -m pytest tests/test_iid_pin.py -q\n' in recipe_text
    # No scientific root since phase 4, slice 13, step 4: the package with its resources, the interface and the
    # documentation beside it, and no import path of the root's.
    build = (RECIPE_DIR / 'build.sh').read_text(encoding='utf-8')
    for text in (recipe_text, build):
        assert 'share/eeglayoutlab/root' not in text and 'PYTHONPATH' not in text and 'closure' not in text
    assert 'shared="${PREFIX}/share/eeglayoutlab"\n' in build
    assert 'cp -R webapp/dist/client "${shared}/web"\n' in build
    assert 'mkdocs build --strict --site-dir "${shared}/docs"\n' in build

    # Build an installed-layout prefix and run the real packaging/conda-forge/eeglayoutlab/run_test.py!
    prefix = fake_prefix(tmp_path / 'P')

    # Entry-point script $PREFIX/bin/eeglayoutlab matching recipe.yaml's entry_points
    eeg_bin = prefix.path / 'bin/eeglayoutlab'
    boot = (
        'import os, sys; '
        f'sys.prefix = sys.exec_prefix = {str(prefix.path)!r}; '
        "sys.path[:] = [e for e in sys.path if not any(os.path.isdir(os.path.join(e, n)) for n in ('compact_eeg', 'eeglayoutlab'))]; "
        f'sys.path.insert(0, {str(prefix.site)!r}); '
        'from eeglayoutlab.cli.main import main; '
        'sys.exit(main(sys.argv[1:]))'
    )
    eeg_bin.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" -I -B -c {boot!r} "$@"\n',
        encoding='utf-8',
    )
    eeg_bin.chmod(eeg_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    run_test_code = (RECIPE_DIR / 'run_test.py').read_text(encoding='utf-8')
    clean_env = {
        k: v for k, v in os.environ.items()
        if k not in ('EEG_REPOSITORY_ROOT', 'EEG_COMPUTE_PYTHON', 'PYTHONPATH')
    }
    clean_env['EEG_PACKAGE_VERSION'] = _project_version()
    clean_env['PATH'] = f"{prefix.path / 'bin'}:{clean_env.get('PATH', '')}"

    res = prefix.run(run_test_code, env=clean_env)
    assert res.returncode == 0, f'stdout:\n{res.stdout}\nstderr:\n{res.stderr}'
    assert res.stdout == ('layout without a scientific root, default root, interpreter, environment rows, worker '
                          'start, data verify and CLI verified\n')


def test_conda_run_test_asserts_runtime_fingerprint_off_darwin(tmp_path: Path, monkeypatch) -> None:
    """Slice 18, as phase 4 slice 10 left it: an installed D identity carries ``runtime`` and no row of the prefix."""
    from unittest.mock import patch

    from eeglayoutlab.jobs.identity import design_context
    from eeglayoutlab.jobs.integrity import InputIntegrity
    from eeglayoutlab.jobs.runtime import installed_environment, runtime_config
    from service.test_installed_identity import REQUEST, _installed_data

    prefix = fake_prefix(tmp_path / 'P_linux')
    _installed_data(prefix, tmp_path, monkeypatch)
    pkg = str(prefix.site / 'eeglayoutlab/jobs/runtime.py')
    where = {'prefix': str(prefix.path), 'package_file': pkg}
    env_base = installed_environment(str(prefix.root), **where)
    assert env_base is not None
    cfg = runtime_config(str(prefix.root), env={}, **where)
    # Phase 4, slice 10: on every platform an installed evaluation's identity holds ``runtime`` (the platform and
    # the distributions), and nothing else of the environment: no ``environment:`` row and no interpreter path.
    linux = {'platform': 'linux-64', 'distributions': {'numpy': '2.3.0 py311_0', 'python': '3.11.14 h_0',
                                                       'scipy': '1.17.1 py311_1'}}
    with patch('eeglayoutlab.jobs.identity.runtime_identity', return_value=linux):
        ctx = design_context(cfg.repository_root, cfg.native_python, InputIntegrity(cfg.repository_root, env_base),
                             REQUEST, **where)
    assert ctx.identity.get('runtime') == linux and 'python' not in ctx.identity
    assert 'digests' not in ctx.identity and 'environment:' not in repr(ctx.identity)  # no rows: phase 4, slice 14
    assert str(tmp_path) not in repr(ctx.identity)


def test_github_workflows_and_release_readiness_parse_cleanly() -> None:
    import yaml  # type: ignore[import-untyped]

    workflows_dir = ROOT / '.github/workflows'
    expected = {'checks.yml', 'docs.yml', 'pages.yml', 'data.yml', 'install.yml', 'application.yml', 'package.yml',
                'browser.yml', 'release.yml'}
    present = {p.name for p in workflows_dir.glob('*.yml')}
    assert expected <= present, f'missing workflows: {expected - present}'

    for name in sorted(present):
        raw = (workflows_dir / name).read_text(encoding='utf-8')
        parsed = yaml.safe_load(raw)
        assert isinstance(parsed, dict), name
        assert isinstance(parsed.get('name'), str) and parsed['name'].strip(), name
        triggers = parsed.get('on') or parsed.get(True)
        assert isinstance(triggers, dict) and triggers, f'{name} missing triggers'
        assert parsed.get('permissions') == {'contents': 'read'}, f'{name} top-level permissions should be read-only'
        jobs = parsed.get('jobs')
        assert isinstance(jobs, dict) and jobs, f'{name} missing jobs'

    data_wf = yaml.safe_load((workflows_dir / 'data.yml').read_text(encoding='utf-8'))
    assert {'seed-cache', 'probe', 'data'} == set(data_wf['jobs'])
    pkg_wf = yaml.safe_load((workflows_dir / 'package.yml').read_text(encoding='utf-8'))
    # example-wheels: the example plugins' wheels, which verify-installed installs (plan 0006, slice 12).
    assert {'build-packages', 'example-wheels', 'verify-installed'} == set(pkg_wf['jobs'])
    browser_wf = yaml.safe_load((workflows_dir / 'browser.yml').read_text(encoding='utf-8'))
    assert {'probe', 'browser'} == set(browser_wf['jobs'])
    # The data and browser tiers wait for a probe of the default data cache. They run when it is seeded or when
    # data/packages.json has URLs for the default set (the GitHub Release data-1.0.0), installing it from those URLs
    # on a cache miss; only without either is the tier not run, and the probe then reports NOT READY in the job
    # summary, never a pass. Each tier job ends with its PASS or FAIL in the summary, whatever happened before.
    # Every step that saves or restores the cache names one path: actions/cache versions an entry by its path
    # text, so a store seeded on Linux restores on macOS only if both name the same path.
    for workflow, job in ((data_wf, 'data'), (browser_wf, 'browser')):
        spec = workflow['jobs'][job]
        assert spec['needs'] == 'probe'
        assert spec['if'] == "needs.probe.outputs.ready == 'true'"
        probe = workflow['jobs']['probe']
        assert set(probe['outputs']) == {'seeded', 'ready', 'cache_key'}
        assert any(step.get('with', {}).get('lookup-only') is True for step in probe['steps'])
        not_ready = [step for step in probe['steps'] if 'NOT READY' in step.get('run', '')]
        assert len(not_ready) == 1 and 'published' in not_ready[0]['if'] and 'not a pass' in not_ready[0]['run']
        install = [step for step in spec['steps'] if 'data install base scalp-node-table' in step.get('run', '')]
        assert len(install) == 1 and install[0]['if'] == "steps.data-cache.outputs.cache-hit != 'true'"
        assert '--from' not in install[0]['run']
        last = spec['steps'][-1]
        assert last['if'] == 'always()' and 'PASS' in last['run'] and 'FAIL' in last['run']
    # The installed package is checked with examples 1, 2 and 4 on every tag (example 3 needs the unpublished IXI
    # heads), and its summary says which examples passed, failed or did not run.
    verify = pkg_wf['jobs']['verify-installed']['steps']
    examples = next(step for step in verify if step.get('id') == 'examples')
    assert "inputs.data_release_tag != '' && inputs.skip_cross_head != true" in examples['env']['FULL']
    assert 'examples run --skip-cross-head' in examples['run']
    assert verify[-1]['if'] == 'always()' and 'NOT RUN' in verify[-1]['run']
    cache_paths = {
        step['with']['path']
        for workflow in (data_wf, pkg_wf, browser_wf)
        for spec in workflow['jobs'].values()
        for step in spec['steps']
        if str(step.get('uses', '')).startswith('actions/cache')
    }
    assert cache_paths == {'~/eeglayoutlab-data-store'}
    release_wf = yaml.safe_load((workflows_dir / 'release.yml').read_text(encoding='utf-8'))
    assert {'conda-packages', 'web-bundles', 'versioned-docs', 'draft-release'} == set(release_wf['jobs'])
    # The install routes run the documented Linux steps, so the Intel Mac steps must name the same image, Node and
    # service command.
    install_wf = yaml.safe_load((workflows_dir / 'install.yml').read_text(encoding='utf-8'))
    linux_job = install_wf['jobs']['linux']
    assert 'ubuntu:24.04' in linux_job['strategy']['matrix']['image']
    runs = [step.get('run', '') for step in linux_job['steps']]
    route = next(run for run in runs if 'linux-install.sh' in run)
    node = route.split('NODE_VERSION=')[1].split()[0]
    serve = next(line.strip() for run in runs for line in run.splitlines() if 'eeglayoutlab serve' in line)
    serve = serve.removeprefix('exec ').split(' >')[0]
    for doc in ('docs/source-installation.md', 'docs/source-installation.zh-CN.md'):
        text = (ROOT / doc).read_text(encoding='utf-8')
        assert f'node-v{node}-linux-x64' in text, doc
        assert '-p 127.0.0.1:8765:8765 ubuntu:24.04 bash' in text, doc
        assert f'\n{serve}\n' in text, doc

    res = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/prepare_release.py'), '--check'],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    assert '[ OK ]' in res.stdout
    version = _project_version()
    assert f'EEG Layout Lab {version} Pre-Release Check' in res.stdout
    assert f'Version {version} agrees across all 7 version fields' in res.stdout


def test_release_check_reads_the_changelog_heading_of_the_version(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location('prepare_release', ROOT / 'scripts/prepare_release.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    changelog = tmp_path / 'CHANGELOG.md'
    changelog.write_text('# Changelog\n\nIntro.\n\n## 0.3.0 — 2026-11\n\n### Added\n', encoding='utf-8')
    assert module.check_changelog(tmp_path, '0.3.0') == (True, ['CHANGELOG.md opens with "## 0.3.0 — 2026-11"'])
    assert module.check_changelog(tmp_path, '0.3.1') == (False, [])
    changelog.write_text('# Changelog\n\n## Unreleased\n\n## 0.3.0 — 2026-11\n', encoding='utf-8')
    assert module.check_changelog(tmp_path, '0.3.0') == (False, [])
    changelog.write_text('# Changelog\n\n## 0.3.0 — 2026-11-30\n', encoding='utf-8')
    assert module.check_changelog(tmp_path, '0.3.0') == (False, [])


def test_release_check_needs_the_data_notice_to_build_both_install_commands(tmp_path: Path) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location('prepare_release', ROOT / 'scripts/prepare_release.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for rel in ('scripts/setup_local.py', 'src/eeglayoutlab/cli/quickstart.py',
                'src/eeglayoutlab/server/routes/data_status.py', 'webapp/scripts/build-browser-fixtures.mjs'):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text('', encoding='utf-8')
    notice = tmp_path / 'webapp/components/data-readiness-notice.tsx'
    notice.parent.mkdir(parents=True)
    source = (ROOT / 'webapp/components/data-readiness-notice.tsx').read_text(encoding='utf-8')
    notice.write_text(source, encoding='utf-8')
    assert module.check_onboarding_and_ui_guidance(tmp_path)
    notice.write_text(source.replace("'.venv/bin/eeglayoutlab'", "'eeglayoutlab'"), encoding='utf-8')
    with pytest.raises(ValueError, match='DataReadinessNotice'):
        module.check_onboarding_and_ui_guidance(tmp_path)


def _release_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location('prepare_release', ROOT / 'scripts/prepare_release.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_release_check_pins_the_range_data_build_writes() -> None:
    """Phase 4 plan, slice 16 (decision F8): the release check wants the range of the packages' manifests that
    ``data build`` writes, read as the store reads it."""
    from eeglayoutlab.data import catalog
    from eeglayoutlab.data.manifest import accepts

    module = _release_module()
    assert module.ACCEPTS_CODE == catalog.ACCEPTS_CODE == '>=0.2.0,<2.0.0'
    assert list(module.EXPECTED_PACKAGES)[:2] == list(module.DEFAULT_PACKAGES)
    for version in ('0.1.9', '0.2.0', '0.4.0', '1.0.0', '1.9.9', '2.0.0'):
        assert module._accepts(module.ACCEPTS_CODE, version) == accepts(module.ACCEPTS_CODE, version), version
    assert module._accepts(module.ACCEPTS_CODE, _project_version())


def test_release_check_verifies_staged_manifests_against_the_index_and_archives_against_their_manifests(
    tmp_path: Path,
) -> None:
    """``--verify-archives DIR [--archive-dir A]``: a manifest ``<name>-<version>.json`` must have the
    ``manifest_sha256`` of its index entry, and the archive it names the manifest's size and SHA-256; ``base`` and
    ``scalp-node-table`` must be there, another package is checked when it is there. Nothing is written."""
    import hashlib
    import json

    module = _release_module()
    manifests, archives = tmp_path / 'manifests', tmp_path / 'archives'
    manifests.mkdir()
    archives.mkdir()
    packages = []
    for number, name in enumerate(('base', 'scalp-node-table', 'scalp-node-table-skull_x2', 'head-ixi002')):
        data = bytes([number]) * (1000 + number)
        manifest = {'name': name, 'version': '1.0.0', 'content_sha256': f'{number}' * 64,
                    'archive': {'name': f'{name}-1.0.0.tar', 'size': len(data),
                                'sha256': hashlib.sha256(data).hexdigest()}}
        raw = (json.dumps(manifest, indent=2) + '\n').encode()
        packages.append({'name': name, 'version': '1.0.0', 'content_sha256': f'{number}' * 64,
                         'archive_size': len(data), 'manifest_sha256': hashlib.sha256(raw).hexdigest()})
        if name != 'head-ixi002':
            (manifests / f'{name}-1.0.0.json').write_bytes(raw)
        if name not in ('scalp-node-table-skull_x2', 'head-ixi002'):
            (archives / f'{name}-1.0.0.tar').write_bytes(data)

    notes = module.verify_staged_packages(packages, manifests, archives)
    assert notes[0].startswith('2 staged package(s) verified') and notes[0].endswith(
        'base-1.0.0, scalp-node-table-1.0.0')
    assert notes[1:] == [f'Manifest verified, archive not in {archives}: scalp-node-table-skull_x2-1.0.0',
                         f'Not staged in {manifests}: head-ixi002-1.0.0']
    with pytest.raises(ValueError, match='Missing archive file'):
        module.verify_staged_packages(packages, manifests)  # the archives are not beside the manifests

    base_tar = archives / 'base-1.0.0.tar'
    good = base_tar.read_bytes()
    base_tar.write_bytes(b'\xff' + good[1:])
    with pytest.raises(ValueError, match='base-1.0.0.tar SHA-256'):
        module.verify_staged_packages(packages, manifests, archives)
    base_tar.write_bytes(good + b'\0')
    with pytest.raises(ValueError, match='base-1.0.0.tar size'):
        module.verify_staged_packages(packages, manifests, archives)
    base_tar.write_bytes(good)
    table = manifests / 'scalp-node-table-1.0.0.json'
    table.write_bytes(table.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='scalp-node-table-1.0.0.json SHA-256'):
        module.verify_staged_packages(packages, manifests, archives)
    table.unlink()
    with pytest.raises(ValueError, match='Missing manifest file'):
        module.verify_staged_packages(packages, manifests, archives)


def test_the_release_needs_the_packages_built_from_ernie_published(tmp_path: Path) -> None:
    """Plan 0007, slice 7 (Q9): ``base``, ``scalp-node-table`` and ``head-ernie_xh`` need an https URL before the
    tag; the IXI heads may have none (U20); a URL that is not https fails the check."""
    module = _release_module()
    index = json.loads((ROOT / 'data/packages.json').read_text(encoding='utf-8'))
    (tmp_path / 'data').mkdir()

    def published(urls: dict) -> tuple[list[str], list[str]]:
        packages = [{**pkg, 'urls': urls.get(pkg['name'], [])} for pkg in index['packages']]
        (tmp_path / 'data/packages.json').write_text(json.dumps({**index, 'packages': packages}), encoding='utf-8')
        return module.check_published(tmp_path)

    assert module.PUBLISHED_FOR_RELEASE == ('base', 'scalp-node-table', 'head-ernie_xh')
    assert published({}) == ([], ['base', 'scalp-node-table', 'head-ernie_xh'])
    ernie = {name: [f'https://zenodo.org/records/1/files/{name}-1.0.0.json'] for name in module.PUBLISHED_FOR_RELEASE}
    assert published({**ernie, 'head-ernie_xh': []})[1] == ['head-ernie_xh']
    assert published(ernie) == (['3 of 15 data packages have a published URL (base, scalp-node-table, head-ernie_xh)'],
                                [])
    with pytest.raises(ValueError, match='not https'):
        published({**ernie, 'head-ixi002': ['file:///tmp/head-ixi002-1.0.0.json']})
