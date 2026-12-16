"""Root and interpreter strings (plan B4, B5): ports of webapp/scripts/check-runtime-storage.mjs ('explicit runtime
roots preserve interpreter precedence ...', 'the Linux table runtime is selected only when the SimNIBS runtime is
absent') and the interpreter part of check-service-storage.mjs ('native services preserve managed interpreter
precedence over radius overrides')."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

import pytest

from eeglayoutlab.adapters import resources
from eeglayoutlab.cli import english
from eeglayoutlab.jobs import nodepath
from eeglayoutlab.jobs import runtime as runtime_module
from eeglayoutlab.jobs.runtime import (
    default_repository_root, managed_python, repository_root, runtime_config,
)
from eeglayoutlab.schemas import jsjson

from .installed_support import (
    DISTRIBUTION, PYTHON_VERSION, SITE, VERSION, environment, fake_prefix, legacy_folder, links_in, needs_non_root,
    read_only, tree_state,
)

CHECKOUT = Path(__file__).resolve().parents[2]
# The checkout that holds the package under test (this one, unless the package is imported from elsewhere).
PACKAGE_CHECKOUT = Path(os.path.realpath(runtime_module.__file__)).parents[3]


def _fixture(path: str) -> None:
    os.makedirs(nodepath.dirname(path), exist_ok=True)
    Path(path).write_text('fixture', encoding='utf-8')


def test_explicit_runtime_roots_preserve_interpreter_precedence(tmp_path):
    # check-runtime-storage.mjs:9. Its queue-directory assertions are not ported: the workspace replaces Node's
    # queue directory (plan 2.2), so RuntimeConfig has none.
    root = str(tmp_path)
    assert runtime_config(root, env={}).python == 'python3'
    native = nodepath.join(root, '.runtime/simnibs-4.6.0/bin/python')
    _fixture(native)
    config = runtime_config(root, python='/explicit/python', env={})
    assert config.python == '/explicit/python'
    assert config.native_python == native


def test_linux_table_runtime_is_selected_only_without_simnibs(tmp_path):
    # check-runtime-storage.mjs:22
    root = str(tmp_path)
    table = nodepath.join(root, '.runtime/compute-linux-64/bin/python')
    native = nodepath.join(root, '.runtime/simnibs-4.6.0/bin/python')
    _fixture(table)
    assert runtime_config(root, env={}).python == table
    assert runtime_config(root, env={'EEG_COMPUTE_PYTHON': '/env/python'}).python == '/env/python'
    assert runtime_config(root, env={'EEG_COMPUTE_PYTHON': '/env/python'}).native_python == table
    _fixture(native)
    assert runtime_config(root, env={}).native_python == native


def test_native_services_use_the_managed_interpreter_over_radius_overrides(tmp_path):
    # check-service-storage.mjs:33: the queue keeps its explicit interpreter; the design, reception and editor
    # services (one RuntimeConfig.native_python here) use the managed one, also for a queue without a runtime
    # configuration (`new SourceReceptionService({root, python: '/fallback/python'})`).
    root = str(tmp_path)
    native = nodepath.join(root, '.runtime/simnibs-4.6.0/bin/python')
    _fixture(native)
    config = runtime_config(root, python='/explicit/python', env={})
    assert config.python == '/explicit/python'
    assert config.native_python == native
    assert runtime_config(root, python='/fallback/python', env={}).native_python == native


def test_interpreter_precedence_uses_javascript_or(tmp_path):
    root = str(tmp_path)
    assert runtime_config(root, python='', env={'EEG_COMPUTE_PYTHON': '/env/python'}).python == '/env/python'
    assert runtime_config(root, env={'EEG_COMPUTE_PYTHON': ''}).python == 'python3'
    assert runtime_config(root, python='/explicit/python', env={'EEG_COMPUTE_PYTHON': '/env/python'}).python == '/explicit/python'
    # Without a managed runtime the native interpreter is the compute one.
    assert runtime_config(root, python='/explicit/python', env={}).native_python == '/explicit/python'


def test_managed_runtime_must_exist_through_links(tmp_path):
    root = str(tmp_path)
    native = Path(nodepath.join(root, '.runtime/simnibs-4.6.0/bin/python'))
    native.parent.mkdir(parents=True)
    native.symlink_to('python3.11')  # dangling: existsSync follows links
    assert managed_python(root) is None
    assert runtime_config(root, env={}).native_python == 'python3'
    (native.parent / 'python3.11').write_text('fixture', encoding='utf-8')
    assert managed_python(root) == str(native)


def test_root_strings_are_normalized_never_resolved_through_links(tmp_path):
    (tmp_path / 'real').mkdir()
    (tmp_path / 'link').symlink_to(tmp_path / 'real')
    spelled = f'{tmp_path}//link/./x/..'
    assert runtime_config(spelled, env={}).repository_root == f'{tmp_path}/link'
    assert repository_root(spelled, env={}) == f'{tmp_path}/link'
    assert repository_root(env={'EEG_REPOSITORY_ROOT': f'{tmp_path}/link/'}) == f'{tmp_path}/link'
    # The explicit value wins over the environment, with JavaScript's ||.
    assert repository_root(f'{tmp_path}/real', env={'EEG_REPOSITORY_ROOT': f'{tmp_path}/link'}) == f'{tmp_path}/real'
    assert repository_root('', env={'EEG_REPOSITORY_ROOT': f'{tmp_path}/link'}) == f'{tmp_path}/link'


def test_root_errors_are_nodes(tmp_path):
    with pytest.raises(ValueError, match='^EEG_REPOSITORY_ROOT must be absolute.$'):
        repository_root('relative/root', env={})
    with pytest.raises(ValueError, match='^EEG_REPOSITORY_ROOT must be absolute.$'):
        repository_root(env={'EEG_REPOSITORY_ROOT': 'relative/root'})
    with pytest.raises(ValueError, match='^The scientific repository root does not exist.$'):
        repository_root(str(tmp_path / 'missing'), env={})
    for blank in ('', ' \u3000\ufeff'):
        with pytest.raises(ValueError, match='^A repository root is required.$'):
            runtime_config(blank, env={})


def test_default_root_is_the_real_path_of_this_checkout():
    # Node's default comes from import.meta.url, in which symbolic links are resolved.
    assert default_repository_root() == os.path.realpath(CHECKOUT)
    assert repository_root(env={}) == os.path.realpath(CHECKOUT)


def _default_root_through(source: str, cwd: Path) -> str:
    """``default_repository_root()`` in a fresh interpreter that imports this package from ``source``."""
    script = 'from eeglayoutlab.jobs.runtime import default_repository_root; print(default_repository_root())'
    environment = {**os.environ, 'PYTHONPATH': source}
    return subprocess.run([sys.executable, '-B', '-c', script], check=True, capture_output=True, text=True, cwd=cwd,
                          env=environment).stdout.strip()


def test_default_root_resolves_a_checkout_reached_through_a_link(tmp_path):
    # Under pytest the package is imported from the real checkout, so the test above cannot see a lost realpath.
    (tmp_path / 'link').symlink_to(PACKAGE_CHECKOUT)
    assert _default_root_through(f'{tmp_path}/link/src', tmp_path) == str(PACKAGE_CHECKOUT)


def test_default_root_resolves_link_targets_as_node_does(tmp_path):
    # Node resolves its main module with fs.realpathSync, which resolves `alias/..` in a link target lexically:
    # through link -> alias/../real the kernel imports this checkout (deep/real) but Node's real path is the decoy
    # (real). The decoy holds only the names realpathSync stats and the checkout test looks for.
    decoy = tmp_path / 'decoy'
    (decoy / 'src/eeglayoutlab/jobs').mkdir(parents=True)
    (decoy / 'src/eeglayoutlab/jobs/runtime.py').write_text('', encoding='utf-8')
    (decoy / 'src/eeglayoutlab/workers').mkdir()
    (decoy / 'pyproject.toml').write_text('', encoding='utf-8')
    (tmp_path / 'deep/b').mkdir(parents=True)
    (tmp_path / 'deep/real').symlink_to(PACKAGE_CHECKOUT)
    (tmp_path / 'alias').symlink_to(tmp_path / 'deep/b')
    (tmp_path / 'real').symlink_to(decoy)
    (tmp_path / 'link').symlink_to('alias/../real')
    assert _default_root_through(f'{tmp_path}/link/src', tmp_path) == os.path.realpath(decoy)


# --- The installed form (design 0002, changes 1 and 2; phase 3 slice 2; phase 4, slice 13, step 4) ---------------
# No Node counterpart: the Node host is not shipped in the installed form, which since phase 4, slice 13, step 4 has
# no scientific root: its root is the package's resources. The functions take the prefix and the package file, so a
# layout under tmp_path stands in for an environment P in process; the subprocess cases below run the default call
# path on installed_support's fake prefix.

def _installed(base: Path, name: str = 'P') -> tuple[str, str, str]:
    """(P, the package's runtime.py inside P, the package's resources) of a minimal installed form under ``base``."""
    prefix = base / name
    package = prefix / 'lib/python3.11/site-packages/eeglayoutlab/jobs/runtime.py'
    package.parent.mkdir(parents=True)
    package.write_text('', encoding='utf-8')
    (prefix / 'lib/python3.11/site-packages/eeglayoutlab/resources').mkdir()
    (prefix / 'bin').mkdir()
    (prefix / 'bin/python3.11').write_text('fixture', encoding='utf-8')
    (prefix / 'bin/python').symlink_to('python3.11')
    return str(prefix), str(package), str(prefix / 'lib/python3.11/site-packages/eeglayoutlab/resources')


def test_installed_defaults_follow_the_order_of_precedence(tmp_path):
    prefix, package, root = _installed(tmp_path)
    where = {'prefix': prefix, 'package_file': package}
    assert runtime_module.checkout_root(package) is None
    assert runtime_module.package_root(package) == root and runtime_module.installed_form(root, **where)
    assert default_repository_root(**where) == root
    assert repository_root(env={}, **where) == root
    assert runtime_module.installed_environment(root, **where) == prefix
    environment = f'{prefix}/bin/python'
    config = runtime_config(root, env={}, **where)
    assert (config.repository_root, config.python, config.native_python) == (root, environment, environment)
    # python || EEG_COMPUTE_PYTHON || managed || P/bin/python || 'python3'; the native one follows.
    assert runtime_config(root, env={'EEG_COMPUTE_PYTHON': '/env/python'}, **where).native_python == '/env/python'
    assert runtime_config(root, '/explicit/python', env={'EEG_COMPUTE_PYTHON': '/env/python'}, **where).python == \
        '/explicit/python'
    table = nodepath.join(root, '.runtime/compute-linux-64/bin/python')
    _fixture(table)
    config = runtime_config(root, env={}, **where)
    assert (config.python, config.native_python) == (table, table)
    assert runtime_config(root, '/explicit/python', env={}, **where).native_python == table
    native = nodepath.join(root, '.runtime/simnibs-4.6.0/bin/python')
    _fixture(native)
    assert runtime_config(root, env={'EEG_COMPUTE_PYTHON': '/env/python'}, **where).native_python == native
    os.remove(native)
    os.remove(table)
    # An environment without its interpreter (a dangling bin/python) falls through to python3.
    os.remove(f'{prefix}/bin/python3.11')
    assert runtime_config(root, env={}, **where).python == 'python3'


def test_the_root_without_a_checkout_is_the_real_path_of_the_packages_resources(tmp_path):
    """``package_root`` is the directory ``adapters.resources.base(None)`` names for the imported package, by its real
    path; for this package it is this checkout's resources (the checkout is the default root here)."""
    assert runtime_module.package_root() == os.path.realpath(resources.base(None))
    assert runtime_module.package_root() == str(PACKAGE_CHECKOUT / 'src/eeglayoutlab/resources')
    prefix, package, root = _installed(tmp_path / 'real')
    # A package reached through a linked prefix, and resources that are a link: the real path.
    (tmp_path / 'link').symlink_to(tmp_path / 'real')
    assert runtime_module.package_root(package.replace('/real/', '/link/')) == root
    shutil.move(root, tmp_path / 'elsewhere')
    os.symlink(tmp_path / 'elsewhere', root)
    assert runtime_module.package_root(package) == str(tmp_path / 'elsewhere')
    assert runtime_module.installed_form(root, prefix=prefix, package_file=package)
    # Resources that are not a directory: no root.
    os.remove(root)
    Path(root).write_text('not a directory', encoding='utf-8')
    assert runtime_module.package_root(package) is None
    assert not runtime_module.installed_form(root, prefix=prefix, package_file=package)


def test_installed_defaults_are_spelled_with_the_real_path_of_a_linked_prefix(tmp_path):
    prefix, package, root = _installed(tmp_path / 'real')
    (tmp_path / 'link').symlink_to(tmp_path / 'real')
    linked_prefix, linked_package = prefix.replace('/real/', '/link/'), package.replace('/real/', '/link/')
    where = {'prefix': linked_prefix, 'package_file': linked_package}
    assert default_repository_root(**where) == root
    assert runtime_config(root, env={}, **where).python == f'{prefix}/bin/python'
    # An explicit root through the link is kept as spelled (never resolved), but it is the installed form's root.
    linked_root = root.replace('/real/', '/link/')
    assert repository_root(linked_root, env={}, **where) == linked_root
    config = runtime_config(linked_root, env={}, **where)
    assert (config.repository_root, config.python) == (linked_root, f'{prefix}/bin/python')


def test_a_package_without_its_resources_has_no_root_and_the_root_of_0x_is_none(tmp_path):
    """0.x's installed root ``P/share/eeglayoutlab/root``, with the workers that marked it until phase 4, slice 13, step
    4, is no default root and not the installed form; a package without its resources has no default root."""
    prefix, package, root = _installed(tmp_path)
    where = {'prefix': prefix, 'package_file': package}
    old = Path(prefix) / 'share/eeglayoutlab/root'
    (old / 'src/eeglayoutlab/workers').mkdir(parents=True)
    assert default_repository_root(**where) == root
    assert not runtime_module.installed_form(str(old), **where)
    assert runtime_config(str(old), env={}, **where).python == 'python3'
    os.rmdir(root)
    assert runtime_module.package_root(package) is None and default_repository_root(**where) is None
    with pytest.raises(ValueError, match='^A repository root is required.$'):
        repository_root(env={}, **where)
    assert runtime_config(root, env={}, **where).python == 'python3'


def test_a_checkout_wins_over_an_installed_package_in_its_prefix(tmp_path):
    # This package lies in a checkout: its root and the checkout's interpreter rule hold, whatever the prefix holds.
    prefix, _, root = _installed(tmp_path)
    assert default_repository_root(prefix=prefix) == str(PACKAGE_CHECKOUT)
    assert repository_root(env={}, prefix=prefix) == str(PACKAGE_CHECKOUT)
    assert runtime_config(root, env={}, prefix=prefix).python == 'python3'
    assert not runtime_module.installed_form(root, prefix=prefix)
    # This checkout's own resources are no installed form either.
    assert not runtime_module.installed_form(runtime_module.package_root(), prefix=prefix)


def test_explicit_roots_and_interpreters_win_over_the_installed_defaults(tmp_path):
    prefix, package, root = _installed(tmp_path)
    where = {'prefix': prefix, 'package_file': package}
    other = tmp_path / 'other'
    other.mkdir()
    assert repository_root(str(other), env={}, **where) == str(other)
    assert repository_root(env={'EEG_REPOSITORY_ROOT': str(other)}, **where) == str(other)
    # Another R keeps the checkout's rule: python3, not the environment's interpreter.
    assert runtime_config(str(other), env={}, **where).python == 'python3'
    # A checkout named by hand is a checkout, whatever runs it (phase 4, slice 13, decision 5).
    assert repository_root(str(PACKAGE_CHECKOUT), env={}, **where) == str(PACKAGE_CHECKOUT)
    assert not runtime_module.installed_form(str(PACKAGE_CHECKOUT), **where)
    assert runtime_module.installed_environment(str(PACKAGE_CHECKOUT), **where) is None
    assert runtime_config(str(PACKAGE_CHECKOUT), env={}, **where).python != f'{prefix}/bin/python'
    # Empty strings fall through as with JavaScript's ||.
    assert repository_root('', env={'EEG_REPOSITORY_ROOT': ''}, **where) == root
    assert runtime_config(root, '', env={'EEG_COMPUTE_PYTHON': ''}, **where).python == f'{prefix}/bin/python'


def test_the_records_of_0x_are_the_roots_unless_installed_where_0x_left_them(tmp_path):
    """Phase 4, slice 13, step 4: ``legacy_root`` is any root that is not the installed form, as it is; in the
    installed form it is the real path of ``P/share/eeglayoutlab/root`` while its ``results/v2`` is a directory, and
    none while that folder is absent or holds no ``results/v2``."""
    prefix, package, root = _installed(tmp_path / 'real')
    where = {'prefix': prefix, 'package_file': package}
    other = tmp_path / 'other'
    other.mkdir()
    folder = f'{prefix}/share/eeglayoutlab/root'
    # A checkout (this package's), or another root, whatever it holds.
    assert runtime_module.legacy_root(str(PACKAGE_CHECKOUT)) == str(PACKAGE_CHECKOUT)
    assert runtime_module.legacy_root(root, prefix=prefix) == root
    assert runtime_module.legacy_root(str(other), **where) == str(other)
    assert runtime_module.legacy_root(f'{tmp_path}/missing', **where) == f'{tmp_path}/missing'
    # The installed form: none until 0.x left its records there, then the folder, by its real path.
    assert runtime_module.legacy_root(root, **where) is None
    os.makedirs(f'{folder}/results')
    assert runtime_module.legacy_root(root, **where) is None
    Path(f'{folder}/results/v2').write_text('not a directory', encoding='utf-8')
    assert runtime_module.legacy_root(root, **where) is None
    os.remove(f'{folder}/results/v2')
    os.makedirs(f'{folder}/results/v2')
    assert runtime_module.legacy_root(root, **where) == folder
    (tmp_path / 'link').symlink_to(tmp_path / 'real')
    linked = {'prefix': prefix.replace('/real/', '/link/'), 'package_file': package.replace('/real/', '/link/')}
    assert runtime_module.legacy_root(root.replace('/real/', '/link/'), **linked) == folder
    # The folder 0.x left is never the root.
    assert runtime_module.legacy_root(folder, **where) == folder and not runtime_module.installed_form(folder, **where)


def test_the_interface_and_the_documentation_are_the_roots_unless_installed(tmp_path):
    """Phase 4, slice 13, step 4 (answer c): ``R/webapp/dist/client`` and ``R/site``, unless in the installed form,
    where they are ``<real path of P>/share/eeglayoutlab/web`` and ``docs``, whether the recipe installed them or
    not."""
    prefix, package, root = _installed(tmp_path / 'real')
    where = {'prefix': prefix, 'package_file': package}
    other = str(tmp_path / 'other')
    for function, in_root, shared in ((runtime_module.interface_dir, 'webapp/dist/client', 'web'),
                                      (runtime_module.docs_dir, 'site', 'docs')):
        assert function(str(PACKAGE_CHECKOUT)) == f'{PACKAGE_CHECKOUT}/{in_root}'
        assert function(other, **where) == f'{other}/{in_root}'
        assert function(root, prefix=prefix) == f'{root}/{in_root}'  # this checkout's package: not installed
        assert function(root, **where) == f'{prefix}/share/eeglayoutlab/{shared}'
        os.makedirs(f'{prefix}/share/eeglayoutlab/{shared}')
        assert function(root, **where) == f'{prefix}/share/eeglayoutlab/{shared}'
        assert function(other, **where) == f'{other}/{in_root}'
    # Through a linked prefix, the real path of P.
    (tmp_path / 'link').symlink_to(tmp_path / 'real')
    linked = {'prefix': prefix.replace('/real/', '/link/'), 'package_file': package.replace('/real/', '/link/')}
    assert runtime_module.interface_dir(root, **linked) == f'{prefix}/share/eeglayoutlab/web'
    assert runtime_module.docs_dir(root, **linked) == f'{prefix}/share/eeglayoutlab/docs'


INSTALLED_PROBE = """
import os
from eeglayoutlab.jobs import runtime
from eeglayoutlab.schemas import jsjson
root = runtime.repository_root()
config = runtime.runtime_config(root)
print(jsjson.stringify({'file': runtime.__file__, 'default': runtime.default_repository_root(), 'root': root,
                        'python': config.python, 'native': config.native_python,
                        'installed': runtime.installed_form(root), 'legacy': runtime.legacy_root(root),
                        'web': runtime.interface_dir(root), 'docs': runtime.docs_dir(root)}))
"""


def _probe(installed, **kwargs) -> dict:
    result = installed.run(INSTALLED_PROBE, **kwargs)
    assert result.returncode == 0, result.stderr
    return jsjson.parse(result.stdout)


def test_the_installed_default_call_path(tmp_path):
    # A fresh interpreter whose sys.prefix is P imports the copy of the package in P's site-packages, as an
    # installed eeglayoutlab does, and calls everything with its defaults.
    prefix = fake_prefix(tmp_path / 'P')
    real = os.path.realpath(prefix.path)
    found = _probe(prefix)
    assert found['file'] == f'{prefix.site}/eeglayoutlab/jobs/runtime.py'
    resources_dir = f'{real}/{SITE}/eeglayoutlab/resources'
    assert found == {**found, 'default': resources_dir, 'root': resources_dir, 'python': f'{real}/bin/python',
                     'native': f'{real}/bin/python', 'installed': True, 'legacy': None,
                     'web': f'{real}/share/eeglayoutlab/web', 'docs': f'{real}/share/eeglayoutlab/docs'}
    # Through a linked prefix the strings are those of its real path.
    (tmp_path / 'link').symlink_to(tmp_path / 'P')
    linked = _probe(prefix, prefix=tmp_path / 'link')
    assert linked == {**found, 'file': f'{tmp_path}/link/{SITE}/eeglayoutlab/jobs/runtime.py'}
    # The folder 0.x left its records in.
    legacy_folder(prefix)
    assert _probe(prefix) == {**found, 'legacy': f'{real}/share/eeglayoutlab/root'}
    # The overrides win in the installed form too; a checkout named by hand is a checkout.
    other = tmp_path / 'other'
    other.mkdir()
    assert _probe(prefix, env=environment(EEG_REPOSITORY_ROOT=str(other))) == {
        **found, 'root': str(other), 'python': 'python3', 'native': 'python3', 'installed': False,
        'legacy': str(other), 'web': f'{other}/webapp/dist/client', 'docs': f'{other}/site'}
    checkout = _probe(prefix, env=environment(EEG_REPOSITORY_ROOT=str(CHECKOUT)))
    assert (checkout['root'], checkout['installed'], checkout['legacy']) == (str(CHECKOUT), False, str(CHECKOUT))
    assert _probe(prefix, env=environment(EEG_COMPUTE_PYTHON='/env/python')) == {
        **found, 'legacy': f'{real}/share/eeglayoutlab/root', 'python': '/env/python', 'native': '/env/python'}


def test_the_fake_prefix_has_the_layout_without_a_scientific_root(tmp_path):
    prefix = fake_prefix(tmp_path / 'P')
    # P holds real files only; its one link is bin/python, to the interpreter of the running X.Y inside P.
    assert links_in(prefix.path) == ['bin/python'] and os.readlink(prefix.python) == f'python{PYTHON_VERSION}'
    assert os.path.realpath(prefix.python).startswith(os.path.realpath(prefix.path) + '/')
    # No scientific root (phase 4, slice 13, step 4): the interface and the documentation beside the package.
    assert sorted(path.name for path in (prefix.path / 'share/eeglayoutlab').iterdir()) == ['docs', 'web']
    assert (prefix.web / 'index.html').is_file() and (prefix.web / 'THIRD_PARTY_WEB_LICENSES.txt').is_file()
    assert (prefix.docs / 'index.html').is_file()
    # One package (phase 4, slice 7), whole in site-packages with its resources, each the checkout's copy byte for
    # byte, and nothing in it that a wheel leaves out.
    assert not (prefix.site / 'compact_eeg').exists() and (prefix.site / 'eeglayoutlab/jobs/runtime.py').is_file()
    assert prefix.root == prefix.site / 'eeglayoutlab/resources'
    # With the web app's catalogs, which only the command line reads (plan 0007, slice 4; ``cli.english``).
    held = {path.relative_to(prefix.root).as_posix() for path in prefix.root.rglob('*') if path.is_file()}
    assert held == {*resources.NAMES, *english.CATALOGS}
    assert all((prefix.root / name).read_bytes() == (CHECKOUT / name).read_bytes() for name in held)
    assert (prefix.site / 'eeglayoutlab/workers/closures.json').is_file()
    assert (prefix.site / 'eeglayoutlab/py.typed').is_file()  # the package is typed (plan 0006, slice 1)
    assert not list(prefix.site.rglob('__pycache__')) and not list(prefix.site.rglob('*.pyc'))
    metadata = (prefix.site / f'eeglayoutlab-{VERSION}.dist-info/METADATA').read_text(encoding='utf-8')
    assert f'Name: {DISTRIBUTION}\n' in metadata and f'Version: {VERSION}\n' in metadata
    assert sorted(path.name for path in prefix.site.glob('*-info')) == [
        'cortech-0.1.dist-info', f'eeglayoutlab-{VERSION}.dist-info', f'llvmlite-0.46.0-py{PYTHON_VERSION}.egg-info',
        'nibabel-5.3.3.dist-info', 'numba-0.64.0.dist-info', 'numpy-2.3.0.dist-info', 'scipy-1.17.1.dist-info']
    assert SITE == f'lib/python{PYTHON_VERSION}/site-packages'
    records = sorted(path.name for path in prefix.conda_meta.iterdir())
    assert 'history' in records and f'eeglayoutlab-{VERSION}-pyh4616a5c_0.json' in records
    assert all(name.endswith('.json') for name in records if name != 'history')
    # bin/python runs this interpreter, and imports P's package, as an environment's interpreter imports its own.
    result = subprocess.run([str(prefix.python), '-B', '-c',
                             'import sys, eeglayoutlab; print(sys.version_info[:2], eeglayoutlab.__file__)'],
                            capture_output=True, text=True, timeout=60, env=environment(), cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == f'{tuple(sys.version_info[:2])} {prefix.site}/eeglayoutlab/__init__.py\n'


def test_the_fake_prefix_imports_the_package_from_no_checkout(tmp_path):
    # An editable install (CI's pip install -e) appends a checkout's src to sys.path through a .pth file, after
    # site-packages; so does bootstrap_runtime.py in a managed runtime. Here that entry is appended before the prelude.
    # The one package is importable from P's site-packages and from no other entry of the path (until phase 4,
    # slice 7, the checkout's entry showed in ``compact_eeg``, which only it held).
    prefix = fake_prefix(tmp_path / 'P')
    probe = ('import importlib.util\nimport eeglayoutlab\n'
             'holders = [entry for entry in sys.path if os.path.isdir(os.path.join(entry, "eeglayoutlab"))]\n'
             'print(importlib.util.find_spec("compact_eeg"), holders, eeglayoutlab.__file__)\n')
    editable = prefix.command(probe)
    code = editable.index('-c') + 1
    editable[code] = f'import sys\nsys.path.append({str(CHECKOUT / "src")!r})\n' + editable[code]
    for command in (prefix.command(probe), editable):
        result = subprocess.run(command, cwd=tmp_path, env=environment(), stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        assert result.stdout == f'None {[str(prefix.site)]} {prefix.site}/eeglayoutlab/__init__.py\n'


# --- A read-only R (0002, decision 3) ----------------------------------------------------------------------------

def test_read_only_puts_back_the_mode_each_directory_had(tmp_path):
    # Under umask 002 (an ordinary user on Ubuntu or Fedora) a new directory is 0775; tree_state compares modes.
    first, second = tmp_path / 'first', tmp_path / 'second'
    for path, mode in ((first, 0o775), (second, 0o700)):
        path.mkdir()
        path.chmod(mode)
    before = tree_state(tmp_path)
    with read_only(first, second, first):
        assert stat.S_IMODE(first.stat().st_mode) == stat.S_IMODE(second.stat().st_mode) == 0o555
    assert tree_state(tmp_path) == before


@needs_non_root
def test_a_read_only_root_is_reported_without_writing(tmp_path):
    """For ``data compose``, which places files under R (since phase 4, slice 11 nothing else writes there). Compose
    refuses the installed form before it asks (phase 4, slice 13, step 4), so every root gets the same remedy."""
    root = str(tmp_path / 'R')
    os.mkdir(root)
    assert runtime_module.unwritable_root(root) is None
    before = tree_state(Path(root))
    with read_only(Path(root)):
        message = runtime_module.unwritable_root(root)
        assert message.startswith(f'{root} is not writable. ') and 'use a root you can write (--root)' in message
    assert tree_state(Path(root)) == before
    # Below R: the deepest of results/v2 and results that exists.
    (Path(root) / 'results/v2').mkdir(parents=True)
    with read_only(Path(root) / 'results'):
        assert runtime_module.unwritable_root(root) is None
    with read_only(Path(root) / 'results/v2'):
        assert runtime_module.unwritable_root(root).startswith(f'{root}/results/v2 is not writable. ')
    os.rmdir(Path(root) / 'results/v2')
    with read_only(Path(root) / 'results'):
        assert runtime_module.unwritable_root(root).startswith(f'{root}/results is not writable. ')


@needs_non_root
def test_an_unwritable_data_directory_is_reported_without_writing(tmp_path, monkeypatch):
    """Phase 4, slice 11: the service keeps its records and caches in ``results`` and ``cache`` of the data
    directory, which are made on the first write: each, or else the deepest of its parents that exists, must be a
    writable directory. The variable names the directory when none is given; nothing is written to find out."""
    data = tmp_path / 'data'
    assert runtime_module.unwritable_data_dir(str(data)) is None  # nothing there yet: tmp_path is writable
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(data))
    assert runtime_module.unwritable_data_dir() is None
    remedy = (f'The service keeps its data packages, records and caches in the data directory ({data}); set '
              'EEGLAYOUTLAB_DATA_DIR')
    before = tree_state(tmp_path)
    with read_only(tmp_path):
        assert runtime_module.unwritable_data_dir() == f'{tmp_path} is not writable. {remedy} to a directory you can write.'
    assert tree_state(tmp_path) == before
    (data / 'results').mkdir(parents=True)
    with read_only(data / 'results'):
        assert runtime_module.unwritable_data_dir().startswith(f'{data}/results is not writable. {remedy}')
    with read_only(data):  # results is writable, cache is to be made in data
        assert runtime_module.unwritable_data_dir().startswith(f'{data} is not writable. {remedy}')
    (data / 'cache').mkdir()
    with read_only(data):
        assert runtime_module.unwritable_data_dir() is None
    with read_only(data / 'cache'):
        assert runtime_module.unwritable_data_dir().startswith(f'{data}/cache is not writable. ')
    (data / 'cache').rmdir()
    (data / 'cache').write_text('', encoding='utf-8')
    assert runtime_module.unwritable_data_dir().startswith(f'{data}/cache is not a directory. {remedy}')
