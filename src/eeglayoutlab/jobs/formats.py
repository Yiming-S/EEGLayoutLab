"""Coordinate-format plugins on the host's side (plan 0006, slice 10; design 0006, sections 1, 5, 7 and 8): the
selection of a reader or a writer, its run in the format worker, and the host's own steps around it, for the command
line (``eeglayoutlab design --reader``, ``export --writer``) and the routes (``POST /api/coordinates/read`` and
``/export``). The Python interface runs a format in its own process instead (``eeglayoutlab.api``).

- **Selection.** The plugin ``name`` of ``eeglayoutlab.coordinate_formats`` in the interpreter that computes
  evaluations (the role ``evaluation``), as an evaluation's plugins are selected (``extensions.select``: the catalog,
  enablement, the plugins' interface, the declaration and canonical options), and one that reads (``read`` true in its
  declaration) for a reader, one that writes for a writer; else ``FormatError`` ``not_a_reader`` or ``not_a_writer``.
- **The run** (``run``): the worker ``workers/coordinate_format.py`` started through ``jobs.launch`` in that
  interpreter, with the selection in ``EEGLAYOUTLAB_EXTENSIONS`` and the conversion in a request file, its working
  directory (its ``TMPDIR``) a temporary directory of its own. Its answer comes on a pipe of its own; once it answered,
  ended or ran past ``SECONDS``, its session is ended, as a probe's is (``extensions._collect``, ``_end``), so no
  process it started outlives it. A plugin's failure is ``FormatError`` with the worker's reason and public message;
  no answer is ``worker_failed``, and the time limit ``timeout``. What the worker wrote to its standard output and
  error (a plugin's own message and traceback) goes to this process's standard error, its local diagnostics, as its
  last ``worker.STDERR_LIMIT`` UTF-16 units, whether or not it answered; never to a public message.
- **Reading** (``read_design``): ``prepare_read``, the bytes decoded and hashed (``layout_files.decoded_files``) and the
  reader selected, then ``finish_read``, the reader run on their text and its points made a design with
  ``electrode-coordinate-source/4`` (``layout_files.design_from_points``).
- **Writing** (``write_files``): ``prepare_write``, the layout checked as the built-in exports check it
  (``layout_files.exportable_layout``) and the writer selected, then ``finish_write``, its design given to the writer
  and its files checked (``layout_files.checked_writer_files``) before the caller writes or returns any.

The two halves are apart so that a caller may tell what is refused before the plugin runs from what fails once it runs
(the command line's exit statuses 2 and 1, as ``evaluate``'s), and select the plugin (which may probe its interpreter)
before it takes the evaluation lane's execution slot for the run alone (the routes).

No ``json`` import: the request is written and the answer read with ``schemas.jsjson``. Nothing here imports a plugin
or a module a worker runs.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Optional, Sequence

from .. import layout_files
from ..schemas import jsjson
from . import extensions, launch
from .worker import STDERR_LIMIT, _tail

__all__ = ['WORKER', 'WORKER_SCRIPT', 'SECONDS', 'GROUP', 'ROLE', 'REQUEST_SCHEMA', 'ANSWER_SCHEMA', 'FORMAT_REASONS',
           'FormatPluginError', 'FormatError', 'select_format', 'run', 'prepare_read', 'finish_read', 'read_design',
           'prepare_write', 'finish_write', 'write_files']

WORKER = 'coordinate_format'
WORKER_SCRIPT = launch.worker(WORKER)
# The time limit of one conversion: the worker's start, the plugin's load and its one call (settled in slice 10).
SECONDS = 30.0
GROUP = 'coordinate_formats'
ROLE = 'evaluation'
REQUEST_SCHEMA = 'eeglayoutlab-format-request/1'
ANSWER_SCHEMA = 'eeglayoutlab-format-answer/1'
# The host's own reasons; a plugin's failures carry the worker's (``adapters.extensions.formats.REASONS``).
FORMAT_REASONS = {
    'not_a_reader': '该格式插件不读取坐标文件',
    'not_a_writer': '该格式插件不写出坐标文件',
    'timeout': f'格式插件未在{int(SECONDS)}秒内完成',
    'worker_failed': '格式插件的进程没有给出答复',
}
_MESSAGE_LIMIT = 2000


class FormatPluginError(ValueError):
    """A conversion that could not be done: ``reason`` (``FORMAT_REASONS`` or the worker's), ``key``
    (``coordinate_formats:<name>``) and a public message (no path, no text of the plugin's). Public as
    ``eeglayoutlab.api.FormatPluginError`` (plan 0007, S3); ``FormatError`` is its internal alias."""

    def __init__(self, reason: str, key: str, message: Optional[str] = None):
        self.reason, self.key = reason, key
        super().__init__(message or f'{FORMAT_REASONS.get(reason, reason)}（插件 {extensions.shown(key)}，原因 {reason}）')

    def __reduce__(self) -> tuple:
        # Its args hold the message only: a pickle (a refusal in a worker process) needs the constructor's.
        return type(self), (self.reason, self.key, str(self)), self.__dict__


FormatError = FormatPluginError


def select_format(root: str, python: str, name: str, given: Any, *, half: str,
                  no_plugins: bool = False) -> extensions.Selected:
    """The reader (``half`` ``read``) or writer (``write``) ``name`` with the options ``given``, selected in the
    environment of ``python`` (the module's "Selection"); ``extensions.SelectionError`` or ``FormatError``."""
    selected = extensions.select(root, python, [(GROUP, name, given)], action=None, head_id=None, electrodes=None,
                                 role=ROLE, no_plugins=no_plugins)
    item = selected.plugins[0]
    if item.declaration.get(half) is not True:
        raise FormatError('not_a_reader' if half == 'read' else 'not_a_writer', item.key)
    return selected


def run(root: str, selected: extensions.Selected, request: Mapping[str, Any],
        seconds: Optional[float] = None) -> dict:
    """The worker's answer to ``request`` (``half`` and its ``files`` or ``design``; the plugin's ``id`` and canonical
    ``options`` are the selection's), or ``FormatError`` (the module's "The run")."""
    item = selected.plugins[0]
    seconds = SECONDS if seconds is None else seconds
    body = {'schema': REQUEST_SCHEMA, 'half': request['half'], 'id': item.name,
            'options': jsjson.parse(item.options.text),
            **{name: request[name] for name in ('files', 'design') if name in request}}
    with tempfile.TemporaryDirectory(prefix='eeglayoutlab-format-') as cwd:
        path = os.path.join(cwd, 'request.json')
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write(jsjson.stringify(body))
        environment = {**launch.environment(root, WORKER_SCRIPT, os.environ), 'TMPDIR': cwd,
                       launch.EXTENSIONS_ENVIRONMENT: selected.payload()}
        answer_read, answer_write = os.pipe()
        said_read, said_write = os.pipe()
        command = [selected.executable, '-u', *launch.target(root, WORKER_SCRIPT), '--answer-fd', str(answer_write),
                   '--request', path]
        try:
            process = subprocess.Popen(command, cwd=cwd, env=environment, stdin=subprocess.DEVNULL, stdout=said_write,
                                       stderr=said_write, start_new_session=True, pass_fds=(answer_write,))
        except OSError:
            for handle in (answer_read, said_read):
                os.close(handle)
            raise FormatError('worker_failed', item.key) from None
        finally:
            for handle in (answer_write, said_write):
                os.close(handle)
        try:
            lines, _rest, said, timed_out = extensions._collect(process, answer_read, said_read, seconds)
        finally:
            extensions._end(process)
            try:
                process.wait(timeout=extensions._GRACE)
            except subprocess.TimeoutExpired:
                pass
            for handle in (answer_read, said_read):
                os.close(handle)
    diagnostics = _tail(said.decode('utf-8', 'replace'), STDERR_LIMIT)
    if diagnostics:
        sys.stderr.write(f'coordinate format {item.key}: {diagnostics}\n')
        sys.stderr.flush()
    answer = _answer(lines[-1]) if lines else None
    if answer is None:
        raise FormatError('timeout' if timed_out else 'worker_failed', item.key)
    if 'error' in answer:
        error = answer['error']
        message = error.get('message') if isinstance(error, dict) else None
        reason = error.get('reason') if isinstance(error, dict) else None
        if not isinstance(message, str) or not isinstance(reason, str) or len(message) > _MESSAGE_LIMIT:
            raise FormatError('worker_failed', item.key)
        raise FormatError(reason, item.key, message)
    return answer


def _answer(line: bytes) -> Optional[dict]:
    try:
        value = jsjson.parse(line.decode('utf-8'))
    except ValueError:
        return None
    if not isinstance(value, dict) or value.get('schema') != ANSWER_SCHEMA:
        return None
    return value if any(name in value for name in ('points', 'files', 'error')) else None


def _extension(selected: extensions.Selected) -> dict:
    """What ``source_metadata`` records of the selected plugin (``layout_files.design_from_points``)."""
    item = selected.plugins[0]
    return {'id': item.name, 'entry': extensions._plain(item.entry), 'code_sha256': item.code_sha256,
            'identity_sha256': item.identity_sha256, 'options': jsjson.parse(item.options.text)}


def _points(value: Any) -> dict:
    """The worker's points, as ``layout_files.design_from_points`` takes them; ``FormatError`` for anything else."""
    members = ('names', 'xyz', 'unit', 'frame', 'landmarks', 'regions')
    if not isinstance(value, dict) or set(value) != set(members):
        raise ValueError('the worker gave no points')
    return value


def prepare_read(root: str, python: str, name: str, given: Any, files: Sequence[tuple[str, bytes]], *,
                 no_plugins: bool = False) -> tuple[list[dict], extensions.Selected]:
    """The first half of ``read_design``, before any worker: ``(decoded files, selection)``. ``ValueError`` (the
    input's refusal), ``extensions.SelectionError`` or ``FormatError`` (``not_a_reader``)."""
    decoded = layout_files.decoded_files(files)
    return decoded, select_format(root, python, name, given, half='read', no_plugins=no_plugins)


def finish_read(root: str, prepared: tuple[list[dict], extensions.Selected], *, design_name: Optional[str] = None,
                region_count: Optional[int] = None) -> dict:
    """The second half of ``read_design``: the reader run and its points made a design. ``FormatError`` (its run)
    or ``ValueError`` (the host's refusal of its points)."""
    decoded, selected = prepared
    answer = run(root, selected, {'half': 'read', 'files': [{'name': file['name'], 'text': file['text']}
                                                            for file in decoded]})
    try:
        points = _points(answer.get('points'))
    except ValueError:
        raise FormatError('worker_failed', selected.plugins[0].key) from None
    return layout_files.design_from_points(points, decoded, _extension(selected), name=design_name,
                                           region_count=region_count, root=root)


def read_design(root: str, python: str, name: str, given: Any, files: Sequence[tuple[str, bytes]], *,
                design_name: Optional[str] = None, region_count: Optional[int] = None,
                no_plugins: bool = False) -> dict:
    """The design the reader ``name`` (options ``given``) reads from ``files`` (``(name, bytes)``), as the module's
    "Reading" says. ``ValueError`` (the input's or the design's refusal), ``extensions.SelectionError`` or
    ``FormatError``."""
    return finish_read(root, prepare_read(root, python, name, given, files, no_plugins=no_plugins),
                       design_name=design_name, region_count=region_count)


def prepare_write(root: str, python: str, name: str, given: Any, layout: Any, *,
                  no_plugins: bool = False) -> tuple[dict, extensions.Selected]:
    """The first half of ``write_files``, before any worker: ``(design, selection)``. ``ValueError`` (the layout's
    refusal), ``extensions.SelectionError`` or ``FormatError`` (``not_a_writer``)."""
    design = layout_files.exportable_layout(layout)[0]
    return design, select_format(root, python, name, given, half='write', no_plugins=no_plugins)


def finish_write(root: str, prepared: tuple[dict, extensions.Selected]) -> list:
    """The second half of ``write_files``: the writer run and its files checked. ``FormatError`` (its run) or
    ``ValueError`` (the host's refusal of its files)."""
    design, selected = prepared
    answer = run(root, selected, {'half': 'write', 'design': design})
    return layout_files.checked_writer_files(answer.get('files'))


def write_files(root: str, python: str, name: str, given: Any, layout: Any, *, no_plugins: bool = False) -> list:
    """The files the writer ``name`` (options ``given``) writes for ``layout`` (a design or a search run, as the
    built-in exports take it), checked, as the module's "Writing" says. ``ValueError``,
    ``extensions.SelectionError`` or ``FormatError``."""
    return finish_write(root, prepare_write(root, python, name, given, layout, no_plugins=no_plugins))
