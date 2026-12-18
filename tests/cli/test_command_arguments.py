"""The command line's arguments that are not a command's work (plan 0007, slice 7): help, the version, and the root.

- **Help:** ``--help`` and ``-h`` are help wherever they stand, in an option's value position too (T16), so that
  ``design labels.tsv --out -h`` prints the help and writes no file named ``-h``.
- **Version and ``help``:** ``--version``, ``-V``, ``version`` and ``help`` take no arguments; one after them is a
  usage error, exit 2 (T17).
- **The root:** a root that is no directory, a regular file too, is refused as a missing one, by every command that
  takes one, before any work (exit 2; D7). ``EEG_REPOSITORY_ROOT`` names the root as ``--root`` does: set and not
  usable, it is refused, ``workspace import-legacy`` with ``--queue-directory`` too (D8).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from eeglayoutlab.adapters.model_data import load_mapping
from eeglayoutlab.cli import main as cli_main, quickstart as quickstart_cli
from eeglayoutlab.data.store import code_version
from eeglayoutlab.jobs import runtime
from eeglayoutlab.schemas import jsjson


@pytest.mark.parametrize('args', [
    ['design', 'labels.tsv', '--out', '-h'],
    ['design', 'labels.tsv', '--out', '--help'],
    ['evaluate', '--design', '-h'],
    ['evaluate', '--design', 'd.json', '--metric-options', 'qa.x', '-h', '--out-dir', 'x'],
    ['search', '--regions', '-h'],
])
def test_a_help_flag_in_an_option_s_value_position_prints_the_help_and_writes_nothing(
        args: list[str], tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli_main.main(args) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith('EEGLayoutLab command line') and captured.err == ''
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('args', [
    ['--version', '--unknown'], ['-V', 'unexpected'], ['version', '--ver'], ['version', '--help'], ['--version', '-h'],
    ['help', 'evaluate'], ['help', '--not-an-option'], ['help', '--help'],
])
def test_an_argument_after_the_version_or_help_is_refused_as_a_usage_error(args: list[str], capsys) -> None:
    assert cli_main.main(args) == 2
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == f'error: {args[0]} takes no arguments\n'


def test_the_version_and_help_alone_are_printed(capsys) -> None:
    for flag in ('--version', '-V', 'version'):
        assert cli_main.main([flag]) == 0
        assert capsys.readouterr().out == f'eeglayoutlab {code_version()}\n'
    assert cli_main.main(['help']) == 0
    assert capsys.readouterr().out.startswith('EEGLayoutLab command line')


def _inputs(tmp: Path) -> None:
    """What each command reads, so that only its root can refuse it."""
    golden = load_mapping()['golden']['standard64']
    rows = ''.join(f'{name}\t{k % 2}\n' for k, name in enumerate(golden['names']))
    (tmp / 'labels.tsv').write_text('name\tregion\n' + rows, encoding='utf-8')
    (tmp / 'design.json').write_text(jsjson.stringify({
        'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'd',
        'xyz_mm': golden['xyz_mm'], 'region_indices': [k % 2 for k in range(64)]}), encoding='utf-8')
    (tmp / 'recording.edf').write_bytes(b'')
    (tmp / 'summary.json').write_text('{"schema": "eeg-covariance-summary/1"}', encoding='utf-8')
    (tmp / 'study.json').write_text('{}', encoding='utf-8')
    (tmp / 'Q').mkdir()
    (tmp / 'Q' / 'queue.json').write_text('{"version": 1, "sequence": 0, "maintenance": false, "tasks": []}',
                                          encoding='utf-8')


# Every command that takes a root, with what it reads; ``{tmp}`` is the test's directory, ``{root}`` the root.
ROOT_COMMANDS = [
    ['doctor', '--root', '{root}'],
    ['doctor', '--root', '{root}', '--json'],
    ['serve', '{tmp}/W', '--root', '{root}', '--no-browser'],
    ['quickstart', '{tmp}/W', '--root', '{root}', '--no-browser'],
    ['workspace', 'import-legacy', '{tmp}/W', '--root', '{root}', '--queue-directory', '{tmp}/Q', '--dry-run'],
    ['workspace', 'import-legacy', '{tmp}/W', '--root', '{root}', '--dry-run'],
    ['data', 'install', 'base', '--root', '{root}'],
    ['data', 'compose', '--root', '{root}'],
    ['plugins', '--root', '{root}'],
    ['examples', 'run', '--root', '{root}', '--out-dir', '{tmp}/out'],
    ['design', '{tmp}/labels.tsv', '--root', '{root}', '--out', '{tmp}/out/design.json'],
    ['export', '{tmp}/design.json', '--format', 'svg', '--root', '{root}', '--out-dir', '{tmp}/out'],
    ['evaluate', '--design', '{tmp}/design.json', '--root', '{root}', '--out-dir', '{tmp}/out'],
    ['search', '--regions', '2', '--radius', '30', '--mode', 'whole_surface', '--root', '{root}', '--out-dir',
     '{tmp}/out'],
    ['eeg-summary', '{tmp}/recording.edf', '--root', '{root}', '--out-dir', '{tmp}/out'],
    ['prior', '{tmp}/summary.json', '--root', '{root}', '--out', '{tmp}/out/prior.json'],
    ['study', '{tmp}/study.json', '--root', '{root}', '--out-dir', '{tmp}/out'],
]


def _no_work(monkeypatch) -> None:
    """A command that took the root would serve, or install data: the test fails instead."""
    def worked(*_args, **_kwargs):
        pytest.fail('the command began its work with a root that is no directory')
    monkeypatch.setattr(cli_main, '_run', worked)
    monkeypatch.setattr(quickstart_cli, 'ensure_quickstart_data', worked)


def test_a_root_that_is_no_directory_is_refused_as_a_missing_one(tmp_path: Path) -> None:
    """D7 (plan 0007, slice 7): ``jobs.runtime.repository_root`` refuses a root that is a regular file, as it
    refuses one that does not exist (``ValueError``)."""
    (tmp_path / 'file').write_bytes(b'x')
    with pytest.raises(ValueError, match='^The scientific repository root does not exist.$'):
        runtime.repository_root(str(tmp_path / 'missing'))
    for selected, env in ((str(tmp_path / 'file'), {}), (None, {'EEG_REPOSITORY_ROOT': str(tmp_path / 'file')})):
        with pytest.raises(ValueError, match='^The scientific repository root is not a directory.$'):
            runtime.repository_root(selected, env)
    assert runtime.repository_root(str(tmp_path)) == str(tmp_path)


@pytest.mark.parametrize('args', ROOT_COMMANDS, ids=lambda args: ' '.join(args[:2]))
@pytest.mark.parametrize('given', ['option', 'environment'])
def test_every_command_refuses_a_root_that_is_a_file_before_any_work(
        args: list[str], given: str, tmp_path: Path, monkeypatch, capsys) -> None:
    """D7 and D8 (plan 0007, slice 7): a regular file as the root, given with ``--root`` or by
    ``EEG_REPOSITORY_ROOT``, is refused by every command that takes a root (exit 2), and nothing is written."""
    _inputs(tmp_path)
    _no_work(monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr('sys.stdin', None)
    root = tmp_path / 'root-file'
    root.write_bytes(b'x')
    argv = [item.format(tmp=tmp_path, root=root) for item in args]
    if given == 'environment':
        at = argv.index('--root')
        del argv[at:at + 2]
        monkeypatch.setenv('EEG_REPOSITORY_ROOT', str(root))
    before = sorted(path.name for path in tmp_path.iterdir())
    assert cli_main.main(argv) == 2
    captured = capsys.readouterr()
    assert 'The scientific repository root is not a directory.' in captured.out + captured.err
    assert sorted(path.name for path in tmp_path.iterdir()) == before


@pytest.mark.parametrize('value, message', [
    ('{tmp}/missing', 'The scientific repository root does not exist.'),
    ('{tmp}/root-file', 'The scientific repository root is not a directory.'),
    ('relative', 'EEG_REPOSITORY_ROOT must be absolute.'),
])
def test_an_environment_root_that_cannot_be_used_is_refused_with_a_queue_directory_too(
        value: str, message: str, tmp_path: Path, monkeypatch, capsys) -> None:
    """D8 (plan 0007, slice 7): ``workspace import-legacy`` refuses ``EEG_REPOSITORY_ROOT`` as it refuses ``--root``
    when it cannot be used, with ``--queue-directory`` too (exit 2, nothing copied); an empty one is unset."""
    _inputs(tmp_path)
    (tmp_path / 'root-file').write_bytes(b'x')
    monkeypatch.setattr('sys.stdin', None)
    argv = ['workspace', 'import-legacy', str(tmp_path / 'W'), '--queue-directory', str(tmp_path / 'Q'), '--dry-run']
    monkeypatch.setenv('EEG_REPOSITORY_ROOT', value.format(tmp=tmp_path))
    assert cli_main.main(argv) == 2
    assert capsys.readouterr().err == f'eeglayoutlab: {message}\n'
    assert not (tmp_path / 'W').exists()
    monkeypatch.setenv('EEG_REPOSITORY_ROOT', '')
    assert cli_main.main(argv) == 0


def test_ctrl_c_ends_any_command_with_130_and_no_traceback(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """T41 (plan 0007, slice 7): a command that runs no worker through ``cli.run.execute`` (here ``doctor``) and is
    interrupted says ``interrupted`` and exits 130, as those that do."""

    def interrupted(args: object) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr(quickstart_cli, 'run_doctor', interrupted)
    assert cli_main.main(['doctor']) == 130
    assert capsys.readouterr().err == 'interrupted\n'


def test_examples_end_with_130_when_a_step_is_interrupted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                         capsys) -> None:
    """T41: a step of ``examples`` that was interrupted (it printed ``interrupted`` and returned 130) ends the run
    with 130, adding no failure of its own."""
    from eeglayoutlab.cli import science as science_cli

    steps: list[list[str]] = []

    def interrupted(cmd: list[str]) -> int:
        steps.append(cmd)
        return 130

    monkeypatch.setattr(science_cli, 'run_science', interrupted)
    assert cli_main.main(['examples', 'run', '--out-dir', str(tmp_path / 'out')]) == 130
    assert len(steps) == 1
    assert 'command failed' not in capsys.readouterr().err


def test_top_level_help_forms_emit_identical_complete_public_usage(capsys):
    import json
    from pathlib import Path
    import re
    from eeglayoutlab.cli.main import main

    outputs = []
    for argv in ([], ['help'], ['--help'], ['-h']):
        code = main(argv)
        captured = capsys.readouterr()
        assert code == 0 and captured.err == '', argv
        outputs.append(captured.out)
    assert outputs[0] and len(set(outputs)) == 1
    text = outputs[0]

    assert 'data build' not in text
    assert '--update-expected' not in text

    surface = json.loads(
        (Path(__file__).resolve().parents[2] / 'contracts/public-surface.json').read_text(encoding='utf-8')
    )
    commands = surface['command_line']['commands']
    for cmd_name, spec in commands.items():
        if ' ' in cmd_name:
            parent, sub = cmd_name.split(' ', 1)
            pattern = rf'\beeglayoutlab\s+{re.escape(parent)}(?:\s+\[--data-dir\s+DIR\])?\s+{re.escape(sub)}\b|\b{re.escape(cmd_name)}\b'
        else:
            pattern = rf'\beeglayoutlab\s+{re.escape(cmd_name)}\b'
        assert re.search(pattern, text), cmd_name
        for opt in spec.get('options', {}):
            assert re.search(rf'(?<!\w){re.escape(opt)}(?!\w)', text), (cmd_name, opt)
    for token in (*surface['command_line']['version'], 'help', '--help', '-h'):
        assert re.search(rf'(?<!\w){re.escape(token)}(?!\w)', text), token
