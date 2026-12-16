"""The package's resources (phase 4 plan, slice 13): copies of the checkout's configurations and model inputs, read
where the code is, and by the frozen Node rules where the Node host read them."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tomllib

import pytest

from eeglayoutlab.adapters import model_data, resources
from eeglayoutlab.cli import english
from eeglayoutlab.jobs import data_packages, identity

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'


def test_every_copy_is_the_checkouts_file_and_ships_as_package_data():
    assert resources.stale() == []
    assert resources.main(['--check']) == 0
    # Ten since step 1; step 4 adds the two runtime locks, the package index and the examples' inputs.
    assert sorted(resources.NAMES) == list(resources.NAMES) and len(resources.NAMES) == 20
    assert {name for name in resources.NAMES if name.startswith(('configs/runtime/', 'data/', 'examples/'))} == {
        'configs/runtime/manifest-linux-64.json', 'configs/runtime/manifest.json', 'data/manifest.json',
        'data/packages.json', 'examples/01-standard64/standard64-labels.tsv', 'examples/02-compact-search/search.json',
        'examples/03-cross-head/heads.json', 'examples/04-eight-channel/search.json', 'examples/README.md',
        'examples/expected.json'}
    held = sorted(path.relative_to(SRC / resources.DIRECTORY).as_posix()
                  for path in (SRC / resources.DIRECTORY).rglob('*') if path.is_file())
    # Nothing else is there but the web app's catalogs, which only the command line reads (``cli.english``, plan
    # 0007's slice 4): not resources of ``NAMES``, whose module is in every worker's closure.
    assert held == sorted([*resources.NAMES, *english.CATALOGS])
    assert english.stale() == [] and english.main(['--check']) == 0
    package_data = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['tool']['setuptools'][
        'package-data']
    assert package_data['eeglayoutlab'] == ['resources/**/*', 'py.typed']  # and the typing marker (plan 0006, slice 1)
    # The files the identities named under the root are resources now, and the code identity names those the
    # workers read (step 3); the search configuration, which nothing reads, is in no identity.
    assert identity.FEM_CONFIG in resources.NAMES
    assert not hasattr(resources, 'RESOURCES')  # the catalogue is ``NAMES``: ``RESOURCES`` is a reader's declaration


def test_a_copy_that_differs_is_found_and_written_again(tmp_path):
    tree, repository = tmp_path / 'src', tmp_path
    (repository / 'pyproject.toml').write_text('', encoding='utf-8')
    for name in resources.NAMES:
        source = repository / name
        source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, source)
    assert resources.stale(tree, repository) == list(resources.NAMES)  # no copy yet
    for name in resources.NAMES:
        (tree / resources.DIRECTORY / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tree / resources.DIRECTORY / name)
    assert resources.stale(tree, repository) == []
    (repository / 'configs/conductivity_scenarios.json').write_text('{}', encoding='utf-8')
    assert resources.stale(tree, repository) == ['configs/conductivity_scenarios.json']
    assert resources.checkout(tree) == repository and resources.checkout(tmp_path / 'site-packages') is None
    with pytest.raises(ValueError, match='not the src directory of a checkout'):
        resources.stale(tmp_path / 'site-packages')


def test_the_code_tree_is_a_roots_src_with_the_workers_else_this_package(tmp_path):
    package_tree = str(SRC)
    assert resources.code_tree() == resources.code_tree(None) == resources.code_tree('') == package_tree
    assert resources.code_tree(tmp_path) == package_tree  # a root without code
    (tmp_path / 'src/eeglayoutlab/workers').mkdir(parents=True)
    assert resources.code_tree(tmp_path) == package_tree  # a directory is no package (what an old environment leaves)
    (tmp_path / 'src/eeglayoutlab/__init__.py').write_text('', encoding='utf-8')
    assert resources.code_tree(tmp_path) == str(tmp_path / 'src')
    assert resources.path('configs/ernie_fem_point_pilot.json', tmp_path) == str(
        tmp_path / 'src/eeglayoutlab/resources/configs/ernie_fem_point_pilot.json')
    with pytest.raises(ValueError, match='is not a resource'):
        resources.path('configs/area_budget_study.json')


def test_the_service_reads_a_resource_among_the_resources_and_the_node_rules_under_the_root(tmp_path):
    from service.key_parity_support import frozen_node_rules

    name = 'configs/ernie_fem_point_pilot.json'
    (tmp_path / 'configs').mkdir()
    (tmp_path / name).write_text('{"planted": true}', encoding='utf-8')
    root = str(tmp_path)
    assert data_packages.path(root, name) == str((SRC / resources.DIRECTORY / name).resolve())
    assert data_packages.path(root, 'configs/area_budget_study.json') == str(tmp_path / 'configs/area_budget_study.json')
    with frozen_node_rules():
        assert data_packages.path(root, name) == str(tmp_path / name)
        assert json.loads(Path(resources.path(name, root)).read_text()) == {'planted': True}
        # Step 4's names too: the Node host read the locks, the index and the examples under the root.
        for later in ('configs/runtime/manifest.json', 'data/packages.json', 'examples/expected.json'):
            assert resources.path(later, root) == str(tmp_path / later)
    assert resources.path('data/packages.json', root) == str(SRC / resources.DIRECTORY / 'data/packages.json')


def test_the_model_inputs_need_no_root():
    mapping = model_data.load_mapping()
    assert model_data.public_dir() == str(SRC / resources.DIRECTORY / 'webapp/public')
    assert model_data.load_mapping(str(ROOT)) is mapping  # the checkout's code tree is this package's
    assert model_data.load_roi_atlas()['definition_id'] == 'dk40-six-roi-v1'
    assert model_data.verified_surface() is not None
