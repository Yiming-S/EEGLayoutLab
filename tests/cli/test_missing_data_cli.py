"""``evaluate``, ``search`` and ``study`` when the data a request needs is not installed (fixes A and F of the 1.0.0
review of a clean installation; ``jobs.missing_data``).

- **The base model data.** In a root without it, each request of ``evaluate`` and ``search`` that passes its own
  checks fails (exit 1, its error file) with the service's ``BASE_MISSING``, the terminal naming the command that
  installs the package; ``study`` is refused before it prepares a case (exit 2), no output folder made. Before,
  every request failed on the forward bank's file (``ENOENT``).
- **The heads of a shared layout.** A request whose design heads are not installed fails as that request (exit 1,
  its error file) with the message that names every head package to install and the command, in place of the
  identity's ``该头模或其头皮节点表尚未预计算``.
"""
from __future__ import annotations

from pathlib import Path
import sys

from schema_parity_support import require

require('pydantic')

from eeglayoutlab.schemas import jsjson  # noqa: E402
from service.key_parity_support import design_root, radius_root  # noqa: E402

from .cli_support import run_python_cli_inproc  # noqa: E402

BASE = 'Base model data (the data package base) is not installed; nothing was computed.'


def _design(path: Path) -> Path:
    grid = [[(i % 4) * 6.0, (i // 4) * 6.0, 20.0] for i in range(16)]
    path.write_text(jsjson.stringify({'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm',
                                      'unit': 'mm', 'name': 'k16', 'xyz_mm': grid,
                                      'region_indices': [0] * 8 + [1] * 8}), encoding='utf-8')
    return path


def test_a_root_without_the_base_model_data_fails_each_request_with_the_package_to_install(
        tmp_path: Path, capsys) -> None:
    from eeglayoutlab.jobs.missing_data import BASE_MISSING

    root = radius_root(tmp_path / 'root', table=True)
    (Path(root) / 'results/v2/current_multiregion_bank.json').unlink()
    request = tmp_path / 'whole.json'
    request.write_text(jsjson.stringify({'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface'}),
                       encoding='utf-8')
    design = _design(tmp_path / 'design.json')
    for name, argv, stem in (('search', ['search', str(request)], 'whole'),
                             ('evaluate', ['evaluate', '--design', str(design)], 'request')):
        out = tmp_path / f'{name}-out'
        code, _, err = run_python_cli_inproc([*argv, '--root', root, '--python', sys.executable, '--out-dir', str(out)],
                                             capsys)
        assert code == 1, err
        assert f'  failed: {BASE[:-1]}' in err, err
        assert 'data install base' in err or 'before installing base' in err, err
        assert jsjson.parse((out / f'{stem}.error.json').read_text(encoding='utf-8'))['error'] == BASE_MISSING
        assert not (out / f'{stem}.result.json').exists()
    # A request's own refusal still comes first: the seed index is refused as it is with the data installed.
    out = tmp_path / 'refused'
    code, _, err = run_python_cli_inproc(['search', '--regions', '2', '--radius', '35', '--mode', 'preset', '--masks',
                                          'AL,AR', '--electrodes', '8', '--seed-index', '10', '--root', root,
                                          '--python', sys.executable, '--out-dir', str(out)], capsys)
    assert code == 1 and 'The search seed index must be an integer from 0 to 9' in err and BASE[:20] not in err, err


def test_a_study_in_a_root_without_the_base_model_data_is_refused_before_a_case_is_prepared(
        tmp_path: Path, capsys) -> None:
    root = radius_root(tmp_path / 'root', table=True)
    (Path(root) / 'results/v2/current_multiregion_bank.json').unlink()
    design = jsjson.parse(_design(tmp_path / 'design.json').read_text(encoding='utf-8'))
    study = tmp_path / 'study.json'
    study.write_text(jsjson.stringify({'protocol': 'noise_seeds', 'title': 'Two noise seeds', 'design': design,
                                       'cases': [{'seed': 41, 'radius_mm': 6}, {'seed': 42, 'radius_mm': 6}]}),
                     encoding='utf-8')
    out = tmp_path / 'study-out'
    code, _, err = run_python_cli_inproc(['study', str(study), '--root', root, '--python', sys.executable,
                                          '--out-dir', str(out)], capsys)
    assert code == 2, err
    assert f'error: {BASE}\n' in err and ('data install base' in err or 'before installing base' in err), err
    assert not out.exists()


def test_a_shared_layout_whose_heads_are_not_installed_names_every_package_to_install(tmp_path: Path, capsys) -> None:
    root = design_root(tmp_path / 'root', table=True, heads=('ixi002',))
    request = tmp_path / 'shared.json'
    request.write_text(jsjson.stringify({'region_count': 2, 'radius_mm': 30, 'mode': 'whole_surface',
                                         'design_head_ids': ['ixi002', 'ixi013', 'ixi014']}), encoding='utf-8')
    out = tmp_path / 'out'
    code, _, err = run_python_cli_inproc(['search', str(request), '--root', root, '--python', sys.executable,
                                          '--out-dir', str(out)], capsys)
    assert code == 1, err
    message = jsjson.parse((out / 'shared.error.json').read_text(encoding='utf-8'))['error']
    assert message.startswith('共用布局至少需要两个已安装的设计头模，目前只安装了 1 个（ixi002）；未进行计算。安装命令：')
    assert 'eeglayoutlab data install' in message and 'head-ixi013 head-ixi014' in message
    # The terminal says it in English.
    assert 'A shared layout needs at least two installed design heads, and only one is installed (ixi002)' in err
    assert 'head-ixi013' in err and '共用' not in err
