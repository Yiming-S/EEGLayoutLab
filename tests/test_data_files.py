"""Where a worker finds its data (``eeglayoutlab.adapters.data_files``; phase 4 plan, slice 9, step 4).

- A relative path belongs to a package by its place: a head's, a table's, a scenario's table, else ``base``.
- A ``DataFiles`` without directories reads what the plain root reads; with a directory, the files of that package
  come from it, and a path of ``base`` that the base directory does not hold comes from the root (a configuration, a
  cache, a record).
- The functions give for a plain root what the ``pathlib`` expressions gave, and for a ``DataFiles`` the same
  root-relative path for a file in a package's directory.
- The service's variable: one line a package; anything else is refused; without it the root is returned unchanged.
- The module imports the standard library only, and a ``DataFiles`` is no path.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path, PurePosixPath

import pytest

from eeglayoutlab.adapters import data_files as df

SOURCE = Path(df.__file__)


def _write(base: Path, relative: str, body: str = 'x') -> Path:
    path = base / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding='utf-8')
    return path


@pytest.mark.parametrize('path, package', [
    ('results/v2/heads/ixi002/scalp.npz', 'head-ixi002'),
    ('results/v2/heads/personal-0123456789ab/table/t/rows.npy', 'head-personal-0123456789ab'),
    ('results/v2/heads', 'base'),
    ('results/v2/current_scalp_node_table.json', 'scalp-node-table'),
    ('results/v2/scalp_node_table/abc/rows.npy', 'scalp-node-table'),
    ('results/v2/scalp_node_table_scenarios/skull_x0.5/current.json', 'scalp-node-table-skull_x0.5'),
    ('results/v2/scalp_node_table_scenarios', 'base'),
    ('results/v2/current_multiregion_bank.json', 'base'),
    ('data/external/m2m_ernie/ernie.msh', 'base'),
    ('configs/ernie_fem_point_pilot.json', 'base'),
    ('results/v2/bank_mmap/abc/rows.npy', 'base'),
])
def test_a_path_belongs_to_a_package_by_its_place(path, package):
    assert df.package_of(path) == package == df.package_of(Path(path))


def test_files_come_from_the_directory_of_their_package_and_the_rest_from_the_root(tmp_path):
    root, base, head, table = (tmp_path / name for name in ('root', 'store/base/1.0.0', 'store/head-a/1.0.0',
                                                            'store/scalp-node-table/1.0.0'))
    _write(root, 'configs/c.json')
    _write(base, 'results/v2/current_multiregion_bank.json')
    _write(base, 'data/external/mesh.msh')
    _write(head, 'results/v2/heads/a/scalp.npz')
    _write(table, 'results/v2/current_scalp_node_table.json')
    data = df.DataFiles(root, {'base': base, 'head-a': head, 'scalp-node-table': table})
    real = lambda path: Path(os.path.realpath(path))  # noqa: E731
    assert data / 'results/v2/current_multiregion_bank.json' == real(base) / 'results/v2/current_multiregion_bank.json'
    assert data / 'data/external/mesh.msh' == real(base) / 'data/external/mesh.msh'
    assert data / 'results/v2/heads/a/scalp.npz' == real(head) / 'results/v2/heads/a/scalp.npz'
    # A file of a head or a table is looked for in its package alone, there or not.
    assert data / 'results/v2/heads/a/missing.npz' == real(head) / 'results/v2/heads/a/missing.npz'
    assert data / 'results/v2/scalp_node_table/t/rows.npy' == real(table) / 'results/v2/scalp_node_table/t/rows.npy'
    # What the base directory does not hold is under the root: a configuration, a cache, a record, a new file.
    for path in ('configs/c.json', 'results/v2/bank_mmap/abc/rows.npy', 'results/v2/design_evaluation_jobs/k/cache.json',
                 'webapp/public/models/ernie/source-roi.json'):
        assert data / path == real(root) / path
    # A directory is never the package's (a worker makes its caches and records under the root), an empty path is
    # the root, and the package is read off the path as it is without ``.`` and ``..``.
    for path in ('results/v2', 'data/external', 'data', '.', ''):
        assert data / path == real(root) / path, path
    # (Its package is ``base``, and it is the package's only when the path leads to a file there as it is written.)
    assert data / 'results/v2/heads/a/../../current_multiregion_bank.json' == \
        real(root) / 'results/v2/heads/a/../../current_multiregion_bank.json'
    assert data / 'data/external/../../results/v2/current_multiregion_bank.json' == \
        real(base) / 'data/external/../../results/v2/current_multiregion_bank.json'
    assert data / './results/v2/heads/a/./scalp.npz' == real(head) / 'results/v2/heads/a/scalp.npz'
    assert data / 'results/v2/current_multiregion_bank.json/' == real(base) / 'results/v2/current_multiregion_bank.json'
    # A package whose directory was not given is read under the root; an absolute path is itself.
    assert data / 'results/v2/heads/b/scalp.npz' == real(root) / 'results/v2/heads/b/scalp.npz'
    assert data / str(tmp_path / 'elsewhere') == tmp_path / 'elsewhere'
    assert data.at(Path('configs/c.json')) == data / 'configs/c.json' and data.resolve() is data
    # Without directories: what the plain root reads, for every path.
    plain = df.DataFiles(root)
    for path in ('results/v2/current_multiregion_bank.json', 'results/v2/heads/a/scalp.npz', 'configs/c.json'):
        assert plain / path == real(root) / path
    assert df.directory(data, 'head-a') == real(head) and df.directory(data, 'head-b') == real(root)
    assert df.directory(root, 'head-a') == root and df.directory(str(root), 'base') == root


def test_the_functions_do_for_either_what_the_path_expressions_did(tmp_path):
    root, base = tmp_path / 'root', tmp_path / 'store/base'
    bank = _write(base, 'results/v2/campaigns/run/bank.npz')
    config = _write(root, 'configs/c.json')
    data = df.DataFiles(root, {'base': base})
    real_root, real_base = Path(os.path.realpath(root)), Path(os.path.realpath(base))
    # A plain root: the expressions themselves.
    assert df.resolved(str(root)) == Path(root).resolve() == df.plain(root)
    assert df.relative(real_root, real_root / 'configs/c.json') == PurePosixPath('configs/c.json')
    assert str(df.relative(real_root, real_root / 'configs/c.json')) == str((real_root / 'configs/c.json').relative_to(real_root))
    assert df.inside(real_root, real_root / 'x') and not df.inside(real_root, tmp_path / 'x')
    with pytest.raises(ValueError):
        df.relative(real_root, tmp_path / 'x')
    # A DataFiles: the same root-relative path wherever the file is, and nothing outside both.
    assert df.resolved(data) is data and df.plain(data) == real_root
    assert str(df.relative(data, (data / 'results/v2/campaigns/run/bank.npz').resolve())) == 'results/v2/campaigns/run/bank.npz'
    assert str(df.relative(data, real_root / 'configs/c.json')) == 'configs/c.json'
    assert df.inside(data, real_base / 'results/v2/x') and df.inside(data, real_root / 'y')
    assert not df.inside(data, tmp_path / 'store/other/x')
    with pytest.raises(ValueError):
        df.relative(data, tmp_path / 'store/other/x')
    assert bank.is_file() and config.is_file()
    # A directory inside the root (a store under it): the nearest one names the path.
    nested = df.DataFiles(root, {'base': root / 'packages/base'})
    assert str(df.relative(nested, real_root / 'packages/base/results/v2/x')) == 'results/v2/x'


def test_the_services_variable_names_one_package_a_line(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    assert df.from_environment(root, {}) is root and df.from_environment(root, {df.ENVIRONMENT: ''}) is root
    packages = {'scalp-node-table': str(tmp_path / 'b'), 'base': str(tmp_path / 'a = b'), 'head-a': str(tmp_path / 'c')}
    value = df.environment_value(packages)
    assert value.split('\n') == [f'{name}={packages[name]}' for name in ('base', 'head-a', 'scalp-node-table')]
    data = df.from_environment(root, {df.ENVIRONMENT: value})
    assert isinstance(data, df.DataFiles) and data.root == Path(os.path.realpath(root))
    assert {name: str(path) for name, path in data.packages.items()} == {
        name: os.path.realpath(path) for name, path in packages.items()}
    assert df.from_environment(data, {df.ENVIRONMENT: 'x'}) is data
    for bad in ('base', 'base=relative/dir', '=/x', f'base=/a\nbase=/b', 'base=/a\n', '{"base": "/a"}'):
        with pytest.raises(ValueError, match=df.ENVIRONMENT):
            df.from_environment(root, {df.ENVIRONMENT: bad})


def test_the_module_is_the_standard_librarys_and_a_data_files_is_no_path(tmp_path):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    imported = {node.module if isinstance(node, ast.ImportFrom) else alias.name
                for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names}
    assert imported == {'__future__', 'os', 'pathlib', 'typing'}
    assert not any(isinstance(node, ast.ImportFrom) and node.level for node in ast.walk(tree))
    data = df.DataFiles(tmp_path)
    with pytest.raises(TypeError):
        Path(data)
    with pytest.raises(TypeError):
        os.fspath(data)
    with pytest.raises(TypeError):
        open(data)


def test_a_cache_is_in_the_caches_directory_given_else_under_the_root(tmp_path):
    """Phase 4, slice 11: the service tells a worker where its caches are (``CACHE``), and a cache names its files
    relative to that directory; a worker started by hand keeps them under its root, named from the root, as before."""
    root, cache = tmp_path / 'root', tmp_path / 'cache'
    root.mkdir()
    given = df.from_environment(root, {df.CACHE: str(cache)})
    assert isinstance(given, df.DataFiles) and given.cache == cache.resolve() and given.packages == {}
    assert df.cache_directory(given, 'reception-forward') == cache.resolve() / 'reception-forward'
    assert df.cache_directory(given, 'bank-mmap') == cache.resolve() / 'bank-mmap'
    assert df.cache_directory(root, 'reception-forward') == root.resolve() / 'results/v2/reception_forward'
    assert df.cache_directory(str(root), 'bank-mmap') == root.resolve() / 'results/v2/bank_mmap'
    with pytest.raises(ValueError, match='Unknown cache'):
        df.cache_directory(given, 'results')
    path = df.cache_directory(given, 'reception-forward') / 'entry/cache.json'
    assert df.cache_name(given, path) == 'reception-forward/entry/cache.json'
    assert df.cache_name(root, df.cache_directory(root, 'reception-forward') / 'entry/cache.json') == \
        'results/v2/reception_forward/entry/cache.json'
    path.parent.mkdir(parents=True)
    path.write_text('{}', encoding='utf-8')
    assert df.cache_file(given, 'reception-forward/entry/cache.json') == path
    (cache / 'out').symlink_to(root, target_is_directory=True)
    (root / 'a').write_text('x', encoding='utf-8')
    for name in ('../root/a', str(root / 'a'), '', '.', 'out/a', None, 1):
        with pytest.raises(ValueError):
            df.cache_file(given, name)


def test_a_record_is_named_by_kind_and_key_in_the_results_directory_given_else_under_the_root(tmp_path):
    """Phase 4, slice 11: a worker reads a record by kind and key, in the records' directory the service gave
    (``RESULTS``), or where a root held its records until 1.0 for a worker started by hand. Neither the records' nor
    the caches' directory is a place of data files: ``inside`` and ``relative`` know only the root and packages."""
    root, results, cache = tmp_path / 'root', tmp_path / 'results', tmp_path / 'cache'
    root.mkdir()
    key = 'ab' * 32
    given = df.from_environment(root, {df.RESULTS: str(results), df.CACHE: str(cache)})
    assert df.record_file(given, 'design-evaluation', key) == results.resolve() / f'design-evaluation/{key}/cache.json'
    assert df.record_file(root, 'design-evaluation', key) == \
        root.resolve() / f'results/v2/design_evaluation_jobs/{key}/cache.json'
    assert df.record_file(df.from_environment(root, {df.CACHE: str(cache)}), 'radius-search', key) == \
        root.resolve() / f'results/v2/local_app_jobs/{key}/cache.json'
    for kind, name in (('design', key), (['design-evaluation'], key), (None, key), ('design-evaluation', key.upper()),
                       ('design-evaluation', key[:-1]), ('design-evaluation', '../' + key[3:]), ('radius-search', 7)):
        with pytest.raises(ValueError, match='kind and its key'):
            df.record_file(given, kind, name)
    assert given.directories() == [root.resolve()]
    for path in (results.resolve() / 'design-evaluation' / key / 'cache.json', cache.resolve() / 'bank-mmap/x'):
        assert not df.inside(given, path)
        with pytest.raises(ValueError):
            df.relative(given, path)
