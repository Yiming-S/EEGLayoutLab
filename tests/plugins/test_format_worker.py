"""The coordinate-format worker (plan 0006, slice 10; design 0006, sections 2, 7 and 8): ``jobs.formats`` selects a
format plugin in the interpreter that computes evaluations and runs its ``read(files)`` or ``write(design)`` in the
16th worker, ``workers/coordinate_format.py``, under slice 7's machinery.

- A reader's points come back as plain values and are converted, checked and recorded by the host
  (``layout_files.design_from_points``): Ernie's native frame as it is, a head frame registered onto the scalp; the
  design's ``source_metadata`` is an ``electrode-coordinate-source/4`` naming the plugin, its canonical options and
  each file's SHA-256.
- A plugin is used only as what it declares (a reader reads, a writer writes), only when enabled, only as it was
  selected (its files changed after the selection are ``changed``), within its time limit, in one process that ends.
- Each failure of section 7 has its reason and a public message: no text of the plugin's, no path; what a plugin
  writes to standard output is never the worker's answer.
- A writer's files are checked before they are returned: plain names of at most 255 bytes with no directory, no
  ``..`` and no leading dot, distinct as a case-insensitive file system compares them (NFC, upper case, then lower
  case), 1 to 16 files of at most 64 KiB each. A writer receives the design's values alike on every path.
- A plugin's own message and traceback go to local diagnostics (standard error), whether or not the worker answered;
  a conversion out of time ends the worker's process group.

The plugins are installed in scratch environments only (``tests/plugins/format_support.py``).
"""
from __future__ import annotations

import os
from pathlib import Path
import time

import pytest

from eeglayoutlab import layout_files
from eeglayoutlab.adapters.extensions import formats as plugin_formats
from eeglayoutlab.core.coordinate_source import validate_coordinate_source
from eeglayoutlab.jobs import extensions, formats, launch
from eeglayoutlab.schemas import jsjson

from . import format_support as fs
from .noise_support import REAL_BANK
from .probe_support import ROOT, Scratch, enable_directly, gone

pytestmark = REAL_BANK
RootText = str(ROOT)


@pytest.fixture(scope='module')
def installed(tmp_path_factory):
    """``(environment, interpreter, scratch)``: ``s10-formats`` installed once for the module."""
    base = tmp_path_factory.mktemp('format-worker')
    scratch = Scratch(base)
    env, interpreter = fs.install(scratch, base, enable=False)
    return env, interpreter, scratch


@pytest.fixture
def python(installed):
    """The scratch interpreter, ``s10-formats`` enabled in this test's data directory."""
    enable_directly(installed[1], [fs.DISTRIBUTION])
    return installed[1]


@pytest.fixture(scope='module')
def points():
    return fs.bank_points(16)


def read(python: str, name: str, files: list, given: dict | None = None, **options) -> dict:
    return formats.read_design(RootText, python, name, {} if given is None else given, files, **options)


def test_a_reader_gives_a_checked_design_with_its_conversion_recorded(python, points):
    data = fs.table_text(points).encode('utf-8')
    design = read(python, 's10.table', [('scalp.s10', data)])
    assert (design['schema'], design['name']) == ('eeg-electrode-design/1', 'scalp')
    assert design['electrode_names'] == [f'C{index + 1}' for index in range(16)]
    assert design['region_indices'] == [0] * 8 + [1] * 8
    assert design['xyz_mm'] == points  # on Ernie's scalp already, in millimetres: kept as they are
    source = design['source_metadata']
    assert list(source) == ['schema', 'format', 'files', 'coordinate_system', 'unit', 'coordinate_system_description',
                            'region_index_base', 'region_description', 'conversion', 'region_assignment',
                            'extension']
    assert (source['schema'], source['format'], source['conversion']) == ('electrode-coordinate-source/4',
                                                                          'extension/1', None)
    assert source['files'] == [{'name': 'scalp.s10', 'sha256': __import__('hashlib').sha256(data).hexdigest()}]
    assert source['region_assignment'] == {'method': 'file'}
    extension = source['extension']
    assert list(extension) == ['id', 'entry', 'code_sha256', 'identity_sha256', 'options']
    assert (extension['id'], extension['options']) == ('s10.table', {'regions': True, 'unit': 'mm'})
    entry = extension['entry']
    assert (entry['distribution'], entry['version'], entry['entry_point']) == (fs.DISTRIBUTION, fs.VERSION,
                                                                                f'{fs.MODULE}:Table')
    assert validate_coordinate_source(source) == source


def test_options_are_made_canonical_and_change_the_reading(python, points):
    data = fs.table_text(points, scale=0.1, regions=False).encode('utf-8')
    design = read(python, 's10.table', [('cm.s10', data)], {'unit': 'cm', 'regions': False}, region_count=2)
    assert design['source_metadata']['extension']['options'] == {'regions': False, 'unit': 'cm'}
    assert design['source_metadata']['region_assignment']['method'] != 'file'
    assert max(abs(a - b) for row, other in zip(design['xyz_mm'], points) for a, b in zip(row, other)) < 1e-9
    with pytest.raises(extensions.SelectionError) as refused:
        read(python, 's10.table', [('cm.s10', data)], {'unit': 'inch'})
    assert refused.value.reason == 'options'


def test_a_head_frame_is_registered_onto_the_scalp(python, points):
    landmarks = fs.ernie_landmarks()
    data = fs.table_text(points, scale=0.1, landmarks=landmarks).encode('utf-8')
    design = read(python, 's10.head_table', [('head.s10head', data)], {'unit': 'cm'}, region_count=2)
    conversion = design['source_metadata']['conversion']
    assert conversion['method'] == 'head-landmarks-surface/1'
    assert (conversion['input_coordinate_system'], conversion['input_unit'], conversion['landmark_source']) == (
        layout_files.PLUGIN_FRAME, 'cm', 'file')
    assert abs(conversion['scale'] - 1) < 0.05
    assert len(design['xyz_mm']) == 16 and design['electrode_names'][0] == 'C1'


def test_several_files_are_read_in_their_order_and_each_is_hashed(python, points):
    first = fs.table_text(points[:8], prefix='A').encode('utf-8')
    second = fs.table_text(points[8:], prefix='B', newline='\r\n').encode('utf-8')
    design = read(python, 's10.table', [('front.s10', first), ('back.s10', second)], region_count=2,
                  design_name='two files')
    assert design['name'] == 'two files'
    assert design['electrode_names'] == [f'A{index + 1}' for index in range(8)] + [f'B{index + 1}' for index in
                                                                                   range(8)]
    assert [item['name'] for item in design['source_metadata']['files']] == ['front.s10', 'back.s10']


def test_a_writer_gives_checked_files(python, points):
    design = read(python, 's10.table', [('scalp.s10', fs.table_text(points).encode('utf-8'))])
    [written] = formats.write_files(RootText, python, 's10.table', {}, design)
    assert written['name'] == 'layout.s10' and written['text'].startswith('# scalp\nC1, ')
    split = formats.write_files(RootText, python, 's10.split', {'unit': 'cm'}, design)
    assert [item['name'] for item in split] == ['front.s10', 'back.s10']
    # What it wrote reads back as the same points.
    again = read(python, 's10.table', [(item['name'], item['text'].encode('utf-8')) for item in split],
                 {'unit': 'cm'})
    assert max(abs(a - b) for row, other in zip(again['xyz_mm'], design['xyz_mm'])
               for a, b in zip(row, other)) < 1e-9


@pytest.mark.parametrize('plugin, problem', [
    ('s10.traverses', '格式插件写出的文件名无效'), ('s10.hidden', '格式插件写出的文件名无效'),
    ('s10.absolute', '格式插件写出的文件名无效'), ('s10.backslash', '格式插件写出的文件名无效'),
    ('s10.twice', '格式插件写出的文件名重复'), ('s10.folds', '格式插件写出的文件名重复'),
])
def test_a_writers_names_are_checked_before_anything_is_returned(python, points, plugin, problem):
    design = read(python, 's10.table', [('scalp.s10', fs.table_text(points).encode('utf-8'))])
    with pytest.raises(ValueError) as refused:
        formats.write_files(RootText, python, plugin, {}, design)
    assert problem in str(refused.value)
    assert not isinstance(refused.value, (formats.FormatError, plugin_formats.FormatRunError))


@pytest.mark.parametrize('half, plugin, reason', [
    ('read', 's10.raises', 'plugin_failed'), ('read', 's10.refuses', 'invalid_options'),
    ('read', 's10.not_points', 'invalid_points'), ('read', 's10.write_only', 'not_a_reader'),
    ('write', 's10.raises', 'plugin_failed'), ('write', 's10.read_only', 'not_a_writer'),
    ('write', 's10.many', 'invalid_files'), ('write', 's10.large', 'invalid_files'),
    ('write', 's10.not_files', 'invalid_files'),
])
def test_each_failure_has_its_reason_and_says_nothing_of_the_plugins(python, points, half, plugin, reason, capfd):
    data = fs.table_text(points).encode('utf-8')
    design = read(python, 's10.table', [('scalp.s10', data)])
    with pytest.raises(formats.FormatError) as failed:
        if half == 'read':
            read(python, plugin, [('scalp.s10', data)])
        else:
            formats.write_files(RootText, python, plugin, {}, design)
    error = failed.value
    assert (error.reason, error.key) == (reason, f'coordinate_formats:{plugin}')
    message = str(error)
    for private in ('private', '/', 'Traceback', 'RuntimeError'):
        assert private not in message.replace('coordinate_formats:', ''), message
    capfd.readouterr()


def test_the_host_refuses_too_few_points_and_names_that_repeat(python, points):
    data = fs.table_text(points).encode('utf-8')
    with pytest.raises(ValueError, match='坐标导入需要8–64个电极；格式插件读出了4个电极'):
        read(python, 's10.few', [('scalp.s10', data)])
    repeated = fs.table_text(points[:8], prefix='X') + fs.table_text(points[8:], prefix='x')
    with pytest.raises(ValueError, match='电极名称不能重复'):
        read(python, 's10.table', [('scalp.s10', repeated.encode('utf-8'))])


def test_the_text_a_reader_gets_is_strict_utf8_without_a_bom_and_with_its_line_endings(python, points):
    text = fs.table_text(points, newline='\r\n')
    design = read(python, 's10.echoes_files', [('crlf.s10', b'\xef\xbb\xbf' + text.encode('utf-8'))])
    assert design['electrode_names'][0] == repr((('crlf.s10', '# scratch ta'),))
    assert design['source_metadata']['files'][0]['sha256'] == __import__('hashlib').sha256(
        b'\xef\xbb\xbf' + text.encode('utf-8')).hexdigest()
    with pytest.raises(ValueError, match='不是UTF-8文本'):
        read(python, 's10.table', [('latin.s10', text.replace('scratch', 'scr\xe4tch').encode('latin-1'))])


def test_what_a_plugin_writes_to_standard_output_is_never_the_answer(python, points, capfd):
    design = read(python, 's10.prints', [('scalp.s10', fs.table_text(points).encode('utf-8'))])
    assert design['source_metadata']['extension']['id'] == 's10.prints'
    assert len(design['xyz_mm']) == 16


def test_a_plugin_not_enabled_or_not_installed_is_refused_before_any_worker(installed, points, monkeypatch):
    started = []
    monkeypatch.setattr(formats, 'run', lambda *a, **k: started.append(a) or pytest.fail('started'))
    data = fs.table_text(points).encode('utf-8')
    with pytest.raises(extensions.SelectionError) as refused:
        read(installed[1], 's10.table', [('scalp.s10', data)])
    assert refused.value.reason in ('disabled', 'not_enabled')
    enable_directly(installed[1], [fs.DISTRIBUTION])
    with pytest.raises(extensions.SelectionError) as refused:
        read(installed[1], 's10.missing', [('scalp.s10', data)])
    assert refused.value.reason == 'missing'
    with pytest.raises(extensions.SelectionError) as refused:
        read(installed[1], 's10.table', [('scalp.s10', data)], no_plugins=True)
    assert not started


def test_a_plugin_whose_files_change_after_its_selection_is_changed(python, installed, points):
    env, _, scratch = installed
    module = scratch.site(env) / f'{fs.MODULE}.py'
    selected = formats.select_format(RootText, python, 's10.table', {}, half='read')
    original = module.read_text(encoding='utf-8')
    try:
        module.write_text(original.replace("'Scratch table'", "'Edited table'"), encoding='utf-8')
        with pytest.raises(formats.FormatError) as failed:
            formats.run(RootText, selected, {'half': 'read', 'files': [{'name': 'a.s10',
                                                                         'text': fs.table_text(points)}]})
    finally:
        module.write_text(original, encoding='utf-8')
    assert failed.value.reason == 'changed'


def test_a_conversion_out_of_time_is_stopped(python, points, monkeypatch):
    monkeypatch.setattr(formats, 'SECONDS', 2.0)
    started = time.monotonic()
    with pytest.raises(formats.FormatError) as failed:
        read(python, 's10.sleeps', [('scalp.s10', fs.table_text(points).encode('utf-8'))])
    assert failed.value.reason == 'timeout' and time.monotonic() - started < 20


def test_a_conversion_out_of_time_ends_its_process_group(python, points, tmp_path, monkeypatch):
    """The worker and a process the plugin started are gone once the time limit ends the conversion (review of
    slice 10, L9)."""
    pids = tmp_path / 'pids'
    monkeypatch.setenv('S10_PIDS', str(pids))
    monkeypatch.setattr(formats, 'SECONDS', 8.0)
    with pytest.raises(formats.FormatError) as failed:
        read(python, 's10.spawns', [('scalp.s10', fs.table_text(points).encode('utf-8'))])
    assert failed.value.reason == 'timeout'
    worker, child = (int(pid) for pid in pids.read_text(encoding='utf-8').split())
    assert gone(worker, 5) and gone(child, 5)


def test_a_plugins_traceback_goes_to_local_diagnostics_whether_or_not_the_worker_answered(python, points, capfd):
    """A plugin that fails is answered ``plugin_failed`` with the host's words; its own message and traceback are
    written to standard error, the process's local diagnostics, never to the public message (review of slice 10,
    L2)."""
    capfd.readouterr()
    with pytest.raises(formats.FormatError) as failed:
        read(python, 's10.raises', [('scalp.s10', fs.table_text(points).encode('utf-8'))])
    assert failed.value.reason == 'plugin_failed' and 'private' not in str(failed.value)
    said = capfd.readouterr().err
    assert 'coordinate format coordinate_formats:s10.raises' in said
    assert 'a private message of the plugin' in said and 'Traceback' in said


def test_names_a_reader_gives_are_checked_by_the_designs_rules_before_registration(python, points):
    """A name with a control character, or longer than a design's names may be, is refused before the points are
    registered, with the design's own message, which names no electrode (review of slice 10, M3)."""
    landmarks = fs.ernie_landmarks()
    data = fs.table_text(points, landmarks=landmarks).encode('utf-8')
    with pytest.raises(ValueError) as refused:
        read(python, 's10.evil_names', [('head.s10head', data)], region_count=2)
    message = str(refused.value)
    assert message == '需要16个不重复的电极名称，每个名称最多128个字符且不含控制字符。'
    assert not any(mark in message for mark in ('EVIL', '\u202e', '\n', '\x1b', 'xxx'))


def test_a_writer_gets_the_same_values_whichever_way_the_design_came(python):
    """Integral coordinates and -0.0 reach a writer as floats, as they do in the Python interface's process (review
    of slice 10, M2): the worker's request is JSON, in which 70.0 and -0.0 are written 70 and 0."""
    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
              'name': 'integral', 'electrode_names': [f'E{index}' for index in range(8)],
              'xyz_mm': [[70.0, -0.0, float(index)] for index in range(8)], 'region_indices': [0] * 4 + [1] * 4}
    [written] = formats.write_files(RootText, python, 's10.fstrings', {}, design)
    assert written['text'].splitlines()[:2] == ['E0 70.0 0.0 0.0 0', 'E1 70.0 0.0 1.0 0']
    # The one function both paths call just before the writer.
    assert str(plugin_formats.writer_design(design)['xyz_mm'][0]) == '[70.0, 0.0, 0.0]'
    assert str(plugin_formats.writer_design({**design, 'xyz_mm': [[70, 0, 1]] * 8})['xyz_mm'][0]) == '[70.0, 0.0, 1.0]'
    assert str(plugin_formats.writer_design({**design, 'region_indices': [0.0] * 4 + [1.0] * 4})['region_indices']) \
        == str([0] * 4 + [1] * 4)


def test_the_worker_without_a_selection_loads_nothing(tmp_path):
    import subprocess
    import sys

    request = tmp_path / 'request.json'
    request.write_text(jsjson.stringify({'schema': formats.REQUEST_SCHEMA, 'half': 'read', 'id': 's10.table',
                                         'options': {}, 'files': []}), encoding='utf-8')
    environment = launch.environment(RootText, formats.WORKER_SCRIPT, {**os.environ,
                                                                       launch.EXTENSIONS_ENVIRONMENT: 'x'})
    assert launch.EXTENSIONS_ENVIRONMENT not in environment
    done = subprocess.run([sys.executable, *launch.target(RootText, formats.WORKER_SCRIPT), '--request',
                           str(request)], env=environment, capture_output=True, timeout=60)
    assert done.returncode == 1 and done.stdout == b''
    assert b'names no plugin' in done.stderr


def test_the_limits_are_the_settled_ones():
    assert (formats.SECONDS, formats.WORKER, formats.ROLE) == (30.0, 'coordinate_format', 'evaluation')
    assert (layout_files.PLUGIN_FILES, layout_files.PLUGIN_FILE_BYTES, layout_files.PLUGIN_NAME_BYTES) == (
        16, 65536, 255)
    assert (plugin_formats.FILES_LIMIT, plugin_formats.FILE_BYTES) == (16, 65536)
    assert Path(ROOT / formats.WORKER_SCRIPT).is_file()
