"""``eeglayoutlab design --reader`` and ``eeglayoutlab export --writer`` (plan 0006, slice 10): coordinate-format
plugins on the command line.

- ``design FILE... --reader NAME [--reader-options JSON] [--name] [--regions] [--python] --out`` reads the files as
  bytes with the plugin in its worker, in the interpreter that runs evaluations (``--python`` as for ``evaluate``),
  and writes the design, its ``source_metadata`` an ``electrode-coordinate-source/4``; ``--unit`` does not go with it.
- ``export DESIGN --writer NAME [--writer-options JSON] [--python] --out-dir DIR`` writes the plugin's files into
  DIR, replacing files of those names as ``--format`` does; nothing is written unless every name and size is
  accepted first, and ``--format``/``--labels`` do not go with it.
- Exit statuses as ``evaluate``'s (review of slice 10, L8): misuse is 2 before anything is read or written (a flag
  out of place, options that are not one JSON object, a name that is no plugin's name), and so is what is refused
  before the plugin runs (an input file refused, a plugin that cannot be used or is not a reader or writer, options
  its declaration refuses); what fails once the plugin runs is 1 (its failure, its own refusal of the options, the
  time limit, and the host's refusal of what it gave), with its reason and the public message alone.
- The input files are read at most 64 KiB and one byte each (review of slice 10, L5); the Python interface reads
  them so too, and refuses a plugin's options without the plugin (L4).

The plugins are installed in scratch environments only (``tests/plugins/format_support.py``).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading

import pytest

from eeglayoutlab import api
from eeglayoutlab.cli import science
from eeglayoutlab.core.coordinate_source import validate_coordinate_source
from eeglayoutlab.jobs import runtime as runtime_module
from eeglayoutlab.layout_files import PLUGIN_FILE_BYTES, read_layout

from plugins import format_support as fs
from plugins.noise_support import REAL_BANK
from plugins.probe_support import Scratch, enable_directly


@pytest.fixture(scope='module')
def installed(tmp_path_factory):
    base = tmp_path_factory.mktemp('cli-formats')
    return fs.install(Scratch(base), base, enable=False)[1]


@pytest.fixture
def python(installed, monkeypatch):
    """The scratch interpreter, enabled; ``--python`` names the interpreter of evaluations (no managed runtime)."""
    monkeypatch.setattr(runtime_module, 'managed_python', lambda root: None)
    enable_directly(installed, [fs.DISTRIBUTION])
    return installed


def run(*argv: str) -> int:
    return science.run_science(list(argv))


def test_the_help_names_the_flags():
    assert 'eeglayoutlab design FILE... --reader NAME [--reader-options JSON]' in science.HELP
    assert 'eeglayoutlab export DESIGN_OR_SEARCH_RUN.json --writer NAME [--writer-options JSON] --out-dir DIR' \
        in science.HELP


@pytest.mark.parametrize('argv, message', [
    (['design', 'a.s10', '--reader-options', '{}', '--out', 'd.json'], '--reader-options needs --reader'),
    (['design', 'a.s10', '--reader', 'Bad Name', '--out', 'd.json'], 'is no plugin\'s name'),
    (['design', 'a.s10', '--reader', 's10.table', '--reader-options', '[1]', '--out', 'd.json'],
     '--reader-options must be one JSON object'),
    (['design', 'a.s10', '--reader', 's10.table', '--unit', 'mm', '--out', 'd.json'],
     '--unit does not go with --reader'),
    (['design', 'a.s10', '--python', 'python3', '--out', 'd.json'], '--python applies to --reader'),
    (['export', 'd.json', '--writer', 's10.table', '--format', 'bids', '--out-dir', 'out'],
     '--writer is instead of --format and --labels'),
    (['export', 'd.json', '--writer-options', '{}', '--format', 'bids', '--out-dir', 'out'],
     '--writer-options needs --writer'),
    (['export', 'd.json', '--format', 'bids', '--python', 'python3', '--out-dir', 'out'],
     '--python applies to --writer'),
])
def test_flags_out_of_place_are_refused_before_anything_is_read(argv, message, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'a.s10').write_text('x', encoding='utf-8')
    (tmp_path / 'd.json').write_text('{}', encoding='utf-8')
    assert run(*argv) == 2
    assert message in capsys.readouterr().err
    assert sorted(path.name for path in tmp_path.iterdir()) == ['a.s10', 'd.json']


@REAL_BANK
def test_design_reads_with_a_reader_and_export_writes_with_a_writer(python, tmp_path, capsys):
    points = fs.bank_points(16)
    table = tmp_path / 'scalp.s10'
    table.write_bytes(b'\xef\xbb\xbf' + fs.table_text(points, newline='\r\n', scale=0.1).encode('utf-8'))
    out = tmp_path / 'design.json'
    assert run('design', str(table), '--reader', 's10.table', '--reader-options', '{"unit": "cm"}', '--python',
               python, '--name', 'From a plugin', '--out', str(out)) == 0, capsys.readouterr().err
    design = json.loads(out.read_text(encoding='utf-8'))
    source = design['source_metadata']
    assert design['name'] == 'From a plugin' and validate_coordinate_source(source) == source
    assert source['extension']['options'] == {'regions': True, 'unit': 'cm'}
    assert source['files'][0]['name'] == 'scalp.s10'
    # The design file reads back, with its source, as every design file does.
    assert read_layout([str(out)], lambda path: {'name': Path(path).name,
                                                 'text': Path(path).read_text(encoding='utf-8')}) == design

    out_dir = tmp_path / 'written'
    out_dir.mkdir()
    (out_dir / 'front.s10').write_text('old', encoding='utf-8')
    (out_dir / 'other.txt').write_text('kept', encoding='utf-8')
    assert run('export', str(out), '--writer', 's10.split', '--python', python, '--out-dir', str(out_dir)) == 0
    assert sorted(path.name for path in out_dir.iterdir()) == ['back.s10', 'front.s10', 'other.txt']
    assert (out_dir / 'front.s10').read_text(encoding='utf-8').startswith('C1, ')
    assert (out_dir / 'other.txt').read_text(encoding='utf-8') == 'kept'


def _error(err: str) -> str:
    """The one ``error:`` line of the command's standard error (the rest is local diagnostics: a plugin's own
    traceback, review of slice 10, L2)."""
    [line] = [line for line in err.splitlines() if line.startswith('error: ')]
    return line


@REAL_BANK
@pytest.mark.parametrize('writer, message, status', [
    ('s10.traverses', 'A file name the format plugin wrote is invalid', 1),
    ('s10.twice', 'The format plugin wrote two files of one name', 1),
    ('s10.folds', 'The format plugin wrote two files of one name', 1), ('s10.many', 'invalid_files', 1), ('s10.raises', 'plugin_failed', 1),
    ('s10.read_only', 'not_a_writer', 2), ('s10.missing', 'reason missing', 2),
])
def test_a_writer_that_breaks_a_rule_writes_nothing(python, tmp_path, writer, message, status, capsys):
    points = fs.bank_points(16)
    table = tmp_path / 'scalp.s10'
    table.write_text(fs.table_text(points), encoding='utf-8')
    design = tmp_path / 'design.json'
    assert run('design', str(table), '--reader', 's10.table', '--python', python, '--out', str(design)) == 0
    capsys.readouterr()
    out_dir = tmp_path / 'written'
    assert run('export', str(design), '--writer', writer, '--python', python, '--out-dir', str(out_dir)) == status
    error = _error(capsys.readouterr().err)
    assert message in error and 'private' not in error
    assert not out_dir.exists() and not (tmp_path / 'escape.s10').exists()


def _writer_gives(monkeypatch, files: list, *, checked: bool = True) -> None:
    """``export --writer`` without a plugin or an interpreter: its worker answers ``files``, which the host checks
    (``checked``) or which reach the command line unchecked, as names the host's key cannot tell apart would."""
    from eeglayoutlab.jobs import formats

    monkeypatch.setattr(science, '_resolved_root', lambda explicit: 'root')
    monkeypatch.setattr(science, '_compute_python', lambda root, options: 'python')
    monkeypatch.setattr(formats, 'prepare_write', lambda *args, **kwargs: ({}, None))
    monkeypatch.setattr(formats, 'run', lambda root, selected, request: {'files': [dict(item) for item in files]})
    if not checked:
        monkeypatch.setattr(formats, 'finish_write', lambda root, prepared: [dict(item) for item in files])


def test_export_refuses_names_apfs_holds_as_one_file(tmp_path, monkeypatch, capsys):
    """A writer's "ẞ.qa" and "ss.qa" are one file on APFS: refused, exit status 1, nothing written (T51; the command
    used to write both and leave one, holding the second's text)."""
    design = tmp_path / 'design.json'
    design.write_text('{}', encoding='utf-8')
    _writer_gives(monkeypatch, [{'name': 'ẞ.qa', 'text': 'first'}, {'name': 'ss.qa', 'text': 'second'}])
    out_dir = tmp_path / 'written'
    assert run('export', str(design), '--writer', 'fx.names', '--out-dir', str(out_dir)) == 1
    err = capsys.readouterr().err
    assert _error(err) == 'error: The format plugin wrote two files of one name (ignoring case).'
    assert not [line for line in err.splitlines() if line.startswith('wrote')]
    assert not out_dir.exists()


def test_a_reader_that_fails_once_it_runs_exits_1(tmp_path, monkeypatch, capsys):
    """``design --reader`` whose plugin fails once it runs: exit status 1, its public message, nothing written; without
    a plugin or an interpreter, so that every tier holds the command's exit code (plan 0007, slice 1)."""
    from eeglayoutlab.jobs import formats

    def fails(root, prepared, **kwargs):
        raise formats.FormatError('timeout', 'coordinate_formats:fx.names')
    monkeypatch.setattr(science, '_resolved_root', lambda explicit: 'root')
    monkeypatch.setattr(science, '_compute_python', lambda root, options: 'python')
    monkeypatch.setattr(formats, 'prepare_read', lambda *args, **kwargs: ([], None))
    monkeypatch.setattr(formats, 'finish_read', fails)
    source = tmp_path / 'points.s10'
    source.write_text('Fp1 1 2 3\n', encoding='utf-8')
    out = tmp_path / 'design.json'
    assert run('design', str(source), '--reader', 'fx.names', '--out', str(out)) == 1
    err = capsys.readouterr().err
    assert _error(err).startswith('error: ') and 'reason timeout' in err and not out.exists()


def _ignores_case(folder: Path) -> bool:
    probe = folder / 'Case.probe'
    probe.write_text('', encoding='utf-8')
    try:
        return (folder / 'CASE.PROBE').exists()
    finally:
        probe.unlink()


def test_export_writes_no_file_over_another_it_writes(tmp_path, monkeypatch, capsys):
    """Names the file system of ``--out-dir`` holds as one file are refused before any file is written, whatever the
    host's key says (T51): each is first created, empty and exclusively, in a new hidden folder inside ``--out-dir``,
    which is removed again; a folder the command made for it is removed too. A file already there of one of the names
    is still replaced, as ``--format`` replaces it."""
    design = tmp_path / 'design.json'
    design.write_text('{}', encoding='utf-8')
    out_dir = tmp_path / 'made' / 'written'
    export = ('export', str(design), '--writer', 'fx.names', '--out-dir', str(out_dir))
    _writer_gives(monkeypatch, [{'name': 'Layout.qa', 'text': 'first'}, {'name': 'LAYOUT.qa', 'text': 'second'}],
                  checked=False)
    if not _ignores_case(tmp_path):  # a case-sensitive file system holds the two as two files
        assert run(*export) == 0
        assert sorted(path.name for path in out_dir.iterdir()) == ['LAYOUT.qa', 'Layout.qa']
        return
    assert run(*export) == 1
    err = capsys.readouterr().err
    assert _error(err) == f'error: {science.ONE_FILE}'
    assert not [line for line in err.splitlines() if line.startswith('wrote')] and not (tmp_path / 'made').exists()
    out_dir.mkdir(parents=True)
    (out_dir / 'layout.qa').write_text('old', encoding='utf-8')
    assert run(*export) == 1
    assert [(path.name, path.read_text(encoding='utf-8')) for path in out_dir.iterdir()] == [('layout.qa', 'old')]
    _writer_gives(monkeypatch, [{'name': 'Layout.qa', 'text': 'first'}, {'name': 'Other.qa', 'text': 'second'}],
                  checked=False)
    assert run(*export) == 0
    assert sorted((path.name, path.read_text(encoding='utf-8')) for path in out_dir.iterdir()) == [
        ('Other.qa', 'second'), ('layout.qa', 'first')]


@REAL_BANK
@pytest.mark.parametrize('name, options, reason, status', [
    # Refused before the plugin runs, as an evaluation's plugin is: exit status 2.
    ('s10.missing', '{}', 'missing', 2), ('s10.write_only', '{}', 'not_a_reader', 2),
    ('s10.table', '{"unit": "km"}', 'options', 2),
    # Failed once it runs, as an evaluation's plugin that fails is: exit status 1.
    ('s10.raises', '{}', 'plugin_failed', 1), ('s10.refuses', '{}', 'invalid_options', 1),
    ('s10.not_points', '{}', 'invalid_points', 1),
])
def test_a_reader_refused_before_it_runs_is_2_and_one_that_fails_is_1(python, tmp_path, capsys, name, options,
                                                                       reason, status):
    table = tmp_path / 'scalp.s10'
    table.write_text(fs.table_text(fs.bank_points(16)), encoding='utf-8')
    out = tmp_path / 'design.json'
    assert run('design', str(table), '--reader', name, '--reader-options', options, '--python', python,
               '--out', str(out)) == status
    error = _error(capsys.readouterr().err)
    assert f'reason {reason}' in error and 'private' not in error
    assert not out.exists()


@REAL_BANK
def test_the_hosts_refusal_of_what_a_reader_gave_is_1_and_an_input_refused_is_2(python, tmp_path, capsys):
    table = tmp_path / 'scalp.s10'
    table.write_text(fs.table_text(fs.bank_points(16)), encoding='utf-8')
    out = tmp_path / 'design.json'
    assert run('design', str(table), '--reader', 's10.few', '--python', python, '--out', str(out)) == 1
    assert 'the format plugin read 4' in _error(capsys.readouterr().err)
    latin = tmp_path / 'latin.s10'
    latin.write_bytes('# caf\xe9\n'.encode('latin-1'))
    assert run('design', str(latin), '--reader', 's10.table', '--python', python, '--out', str(out)) == 2
    assert 'latin.s10 is not UTF-8 text' in _error(capsys.readouterr().err)
    assert not out.exists()


def _fifo(path: Path, total: int) -> tuple[threading.Thread, list]:
    """A named pipe at ``path`` that a thread feeds ``total`` bytes into, as fast as they are read; the list holds
    the bytes written, which stop short of ``total`` once the reader closes it."""
    os.mkfifo(path)
    written = [0]

    def feed() -> None:
        chunk = b'x' * 65536
        try:
            handle = os.open(path, os.O_WRONLY)
        except OSError:
            return
        try:
            while written[0] < total:
                written[0] += os.write(handle, chunk)
        except BrokenPipeError:
            pass
        finally:
            os.close(handle)

    thread = threading.Thread(target=feed, daemon=True)
    thread.start()
    return thread, written


def test_an_input_file_is_read_at_most_one_byte_past_its_limit(python, tmp_path, capsys):
    """The command line and the Python interface stop reading a file one byte past 64 KiB and refuse it, so an
    endless input (a pipe, a device) is refused, not read (review of slice 10, L5)."""
    large = tmp_path / 'large.s10'
    large.write_bytes(b'x' * (PLUGIN_FILE_BYTES + 1))
    out = tmp_path / 'design.json'
    assert run('design', str(large), '--reader', 's10.table', '--python', python, '--out', str(out)) == 2
    assert _error(capsys.readouterr().err) == 'error: large.s10 is larger than 64 KB.'
    with pytest.raises(ValueError, match='large.s10超过64 KB。'):
        api.read_coordinates(large, reader='s10.table')

    total = 64 << 20
    for index, reading in enumerate((
            lambda path: run('design', str(path), '--reader', 's10.table', '--python', python, '--out', str(out)),
            lambda path: api.read_coordinates(path, reader='s10.table'))):
        pipe = tmp_path / f'endless{index}.s10'
        thread, written = _fifo(pipe, total)
        try:
            reading(pipe)
        except ValueError as error:
            assert '超过64 KB' in str(error)
        thread.join(30)
        assert not thread.is_alive() and written[0] < total, written[0]
    assert 'larger than 64 KB' in _error(capsys.readouterr().err)
    # More files than a reader takes are refused before any is opened.
    assert run('design', *[str(tmp_path / f'absent{index}.s10') for index in range(17)], '--reader', 's10.table',
               '--python', python, '--out', str(out)) == 2
    assert _error(capsys.readouterr().err) == 'error: A format plugin reads 1–16 files at a time.'
    assert not out.exists()


def test_the_python_interface_refuses_a_plugins_options_without_the_plugin(tmp_path):
    """As the command line refuses ``--reader-options`` without ``--reader`` (review of slice 10, L4)."""
    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
              'name': 'd', 'xyz_mm': [[float(index), 0.0, 50.0] for index in range(8)],
              'region_indices': [0] * 4 + [1] * 4}
    path = tmp_path / 'd.json'
    path.write_text(json.dumps(design), encoding='utf-8')
    with pytest.raises(ValueError, match='^reader_options needs reader$'):
        api.read_coordinates(path, reader_options={})
    with pytest.raises(ValueError, match='^writer_options needs writer$'):
        api.export_coordinates(design, 'bids', writer_options={})
