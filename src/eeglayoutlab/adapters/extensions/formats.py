"""Coordinate-format plugins in the process that runs them (plan 0006, slice 10; design 0006, sections 2, 5, 7 and
8): a reader's ``read(files)`` and a writer's ``write(design)``, called and checked on the machinery of the runner of
plugins (``running``), for the format worker (``eeglayoutlab.workers.coordinate_format``) and the Python interface
alike.

**What runs where.** The worker builds ``Formats`` from the selection the service, the command line or the routes
passed it in ``EEGLAYOUTLAB_EXTENSIONS`` (``Formats.from_payload``: the same payload and the same checks of
enablement, freshness and origins as an evaluation's plugins); the Python interface builds it from the plugin it
loaded in its own process (``running.in_process``). One format is used once in a run: constructed with its canonical
options, its method called once, and then ``done()`` audits the modules it imported and reads its identity from the
files again. A format has no ``describe()``: its conversion is recorded in the design's ``source_metadata`` by the
host (``layout_files``), which also converts the unit, registers and projects the points and checks the writer's file
names; nothing here does either.

**What the host reads of what a plugin gives**, inside the plugin's block (``running._Loaded.call``'s ``convert``),
once, by exact types, so that no code of the plugin's runs outside it:

- a reader's value is a ``HeadPoints`` (that class, no subclass), whose members are read as the value holds them: a
  tuple of 1 to ``POINTS_LIMIT`` names, each a ``str`` of at most ``NAME_UNITS`` UTF-16 units, well formed; ``xyz``
  a float64 array of one row of three finite numbers each; ``unit`` and ``frame`` among the values it allows;
  ``landmarks`` ``NAS``, ``LPA`` and ``RPA`` (three finite numbers each) exactly in a head frame; ``regions`` none or
  an int64 vector of one nonnegative index a point. Anything else is ``invalid_points``. It is copied to plain JSON
  values, which the worker answers with.
- a writer's value is a ``list`` or ``tuple`` of 1 to ``FILES_LIMIT`` ``TextFile`` (that class), each name and text a
  ``str``, the text well formed and at most ``FILE_BYTES`` bytes in UTF-8. Anything else is ``invalid_files``. Its
  names are checked by the host (``layout_files.checked_writer_files``) before anything is written or returned.
- a writer receives the design as read-only JSON values (mappings and tuples), never the host's objects, and alike
  in the worker and in the Python interface's process (``writer_design``): the worker's request is JSON, in which
  ``70.0`` and ``-0.0`` are written ``70`` and ``0``, so a design's numbers are given as that request carries them,
  and then its coordinates as floats (``-0.0`` as ``0.0``), its region indices as ints and its names as strs.

**Errors** are ``FormatRunError`` (a ``running.PluginRunError``): its ``reason`` (``REASONS``), ``key`` and a public
message the host writes for a format, with no text of the plugin's; the plugin's own message and traceback go to
standard error alone, as for every plugin.
"""
from __future__ import annotations

from collections.abc import Mapping
import math
import types
from typing import Any, Optional, Sequence

import numpy as np

from ...plugins import HeadPoints, TextFile
from . import running

__all__ = ['GROUP', 'REASONS', 'POINTS_LIMIT', 'NAME_UNITS', 'FILES_LIMIT', 'FILE_BYTES', 'FormatRunError', 'Formats',
           'frozen_json', 'writer_design']

GROUP = 'coordinate_formats'
# The public texts of a format's failures: the runner's reasons, in the words of a format, and its own two.
REASONS = types.MappingProxyType({
    **running.REASONS,
    'plugin_failed': '格式插件读写文件时出错',
    'invalid_points': '格式插件读出的坐标点无效',
    'invalid_files': '格式插件写出的文件无效',
})
# Bounds of what a reader and a writer give (the host's own checks are narrower: 8 to 64 electrodes, names of at most
# 128 UTF-16 units, ``layout_files``).
POINTS_LIMIT = 4096
NAME_UNITS = 1024
FILES_LIMIT = 16
FILE_BYTES = 65536


class FormatRunError(running.PluginRunError):
    """A format's run that failed: ``reason`` (``REASONS``), ``key``, ``detail`` (the host's words); the message is
    public."""

    def __init__(self, reason: str, key: str, detail: str = ''):
        super().__init__(reason, key, detail)
        ValueError.__init__(self, f'{REASONS.get(reason, reason)}（插件 {key}，原因 {reason}'
                                  f'{"：" + detail if detail else ""}）')


def _units(text: str) -> int:
    return len(text.encode('utf-16-le', 'surrogatepass')) // 2


def _well_formed(text: str) -> bool:
    try:
        text.encode('utf-8')
    except UnicodeEncodeError:  # a lone surrogate
        return False
    return True


def _finite_rows(array: Any, shape: tuple) -> Optional[list]:
    """The rows of a float64 ``ndarray`` (that class) of ``shape``, as plain floats, all finite; else ``None``."""
    if type(array) is not np.ndarray or array.dtype != np.float64 or array.shape != shape:
        return None
    rows = array.tolist()
    flat = rows if len(shape) == 1 else [value for row in rows for value in row]
    return rows if all(type(value) is float and math.isfinite(value) for value in flat) else None


def _copy_points(value: Any) -> tuple[Optional[dict], Optional[str]]:
    """``(points, problem)``: a reader's ``HeadPoints`` as plain JSON values (the module's "What the host reads")."""
    if type(value) is not HeadPoints:
        return None, 'not a HeadPoints'
    held = object.__getattribute__
    names, xyz, unit, frame = (held(value, name) for name in ('names', 'xyz', 'unit', 'frame'))
    landmarks, regions = held(value, 'landmarks'), held(value, 'regions')
    if type(names) is not tuple or not 0 < len(names) <= POINTS_LIMIT:
        return None, f'names: 1 to {POINTS_LIMIT}'
    if not all(type(name) is str and name and _units(name) <= NAME_UNITS and _well_formed(name) for name in names):
        return None, f'names: nonempty, well-formed text of at most {NAME_UNITS} UTF-16 units'
    rows = _finite_rows(xyz, (len(names), 3))
    if rows is None:
        return None, 'xyz: one row of three finite numbers for each name'
    if (type(unit) is not str or unit not in HeadPoints.UNITS or type(frame) is not str
            or frame not in HeadPoints.FRAMES):
        return None, 'unit or frame'
    marks = None
    if frame == 'head':
        if type(landmarks) is not types.MappingProxyType or sorted(landmarks) != sorted(HeadPoints.LANDMARKS):
            return None, 'landmarks: NAS, LPA and RPA in a head frame'
        marks = {}
        for mark in HeadPoints.LANDMARKS:
            point = _finite_rows(landmarks[mark], (3,))
            if point is None:
                return None, f'landmarks: {mark}'
            marks[mark] = point
    elif landmarks is not None:
        return None, "landmarks: none in Ernie's native frame"
    indices = None
    if regions is not None:
        if type(regions) is not np.ndarray or regions.dtype != np.int64 or regions.shape != (len(names),):
            return None, 'regions: one index for each point'
        indices = [int(index) for index in regions.tolist()]
        if any(index < 0 for index in indices):
            return None, 'regions: nonnegative'
    return {'names': list(names), 'xyz': rows, 'unit': unit, 'frame': frame, 'landmarks': marks,
            'regions': indices}, None


def _copy_files(value: Any) -> tuple[Optional[list], Optional[str]]:
    """``(files, problem)``: a writer's list or tuple of ``TextFile`` as ``[{name, text}]`` (the module's "What the
    host reads"; the protocol's annotation, ``CoordinateWriter.write``, says the same). Any other sequence, a
    ``UserList`` among them, is ``invalid_files``."""
    if type(value) not in (list, tuple):
        return None, 'not a list of TextFile'
    if not 0 < len(value) <= FILES_LIMIT:
        return None, f'1 to {FILES_LIMIT} files'
    held = object.__getattribute__
    out = []
    for item in value:
        if type(item) is not TextFile:
            return None, 'not a list of TextFile'
        name, text = held(item, 'name'), held(item, 'text')
        if type(name) is not str or type(text) is not str or not _well_formed(name) or not _well_formed(text):
            return None, 'a name or a text that is not well-formed text'
        if len(text.encode('utf-8')) > FILE_BYTES:
            return None, f'a file of more than {FILE_BYTES} bytes'
        out.append({'name': name, 'text': text})
    return out, None


def frozen_json(value: Any) -> Any:
    """JSON values made read-only: an object a read-only mapping, an array a tuple (what a writer receives)."""
    if isinstance(value, Mapping):
        return types.MappingProxyType({key: frozen_json(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(frozen_json(item) for item in value)
    return value


def _transported(value: Any) -> Any:
    """A JSON value as the worker's request carries it (``jsjson.stringify`` read back by ``json``): a finite number
    that is integral and below 1e21 in magnitude an ``int`` (``-0.0`` is ``0``), another finite number a ``float``, a
    number that is not finite ``None``; objects and arrays member by member."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except OverflowError:
            return None
        if not math.isfinite(number):
            return None
        return int(number) if number.is_integer() and abs(number) < 1e21 else number
    if isinstance(value, Mapping):
        return {key: _transported(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_transported(item) for item in value]
    return value


def writer_design(design: Mapping[str, Any]) -> Any:
    """The design a writer receives, the same whichever way it came (the module's "What the host reads"): its
    numbers as the worker's JSON request carries them, then its coordinates (``xyz_mm``) floats with ``-0.0`` made
    ``0.0``, its region indices ints and its names strs. The worker and the Python interface both call it, just
    before the writer."""
    out = _transported(design)
    if not isinstance(out, dict):
        return out
    if isinstance(out.get('xyz_mm'), list):
        out['xyz_mm'] = [[float(value) + 0.0 if isinstance(value, (int, float)) and not isinstance(value, bool)
                          else value for value in point] if isinstance(point, list) else point
                         for point in out['xyz_mm']]
    if isinstance(out.get('region_indices'), list):
        out['region_indices'] = [int(index) if isinstance(index, (int, float)) and not isinstance(index, bool)
                                 else index for index in out['region_indices']]
    if isinstance(out.get('electrode_names'), list):
        out['electrode_names'] = [str(name) for name in out['electrode_names']]
    return out


class Formats(running.Plugins):
    """The format of one run (the module's docstring): ``read(item, files)`` or ``write(item, design)`` once, then
    ``done()``. ``item`` is ``{id, options}``, the options canonical."""

    def _start(self, item: Mapping[str, Any], half: str) -> tuple[str, Any, Any]:
        key = f'{GROUP}:{item["id"]}'
        if key in self._used:
            raise FormatRunError('changed', key, 'used twice in one run')
        spec = self._specs.get(key)
        if spec is not None and spec['declaration'].get(half) is not True:
            raise FormatRunError('changed', key, f'not a {"reader" if half == "read" else "writer"}')
        try:
            spec, held, instance, _ = self._construct(key, item.get('options'))
        except running.PluginRunError as error:
            raise FormatRunError(error.reason, error.key, error.detail) from None
        self._used[key] = running._Constructed(self, spec, held, instance)
        return key, held, instance

    def read(self, item: Mapping[str, Any], files: Sequence[Mapping[str, str]]) -> dict:
        """The points the reader ``item`` gives for ``files`` (``[{name, text}]``, in their order), checked."""
        key, held, instance = self._start(item, 'read')
        given = tuple(TextFile(name=file['name'], text=file['text']) for file in files)
        try:
            points, problem = held.call(running._method, instance, 'read', given, options=True,
                                        convert=_copy_points)
        except running.PluginRunError as error:
            raise FormatRunError(error.reason, error.key, error.detail) from None
        if problem is not None:
            raise FormatRunError('invalid_points', key, problem)
        return points

    def write(self, item: Mapping[str, Any], design: Mapping[str, Any]) -> list:
        """The files the writer ``item`` gives for the checked ``design``, ``[{name, text}]``; their names are the
        host's to check."""
        key, held, instance = self._start(item, 'write')
        try:
            files, problem = held.call(running._method, instance, 'write', frozen_json(writer_design(design)),
                                       options=True, convert=_copy_files)
        except running.PluginRunError as error:
            raise FormatRunError(error.reason, error.key, error.detail) from None
        if problem is not None:
            raise FormatRunError('invalid_files', key, problem)
        return files

    def done(self) -> None:
        """The checks of the end, after the format's call: the modules it imported (``origin``) and its identity read
        from the files again (``changed``)."""
        for key in sorted(self._used):
            spec, held = self._specs[key], self._used[key]._held
            try:
                held.audit()
                if self._payload is not None:
                    running._resolved(key, spec['distribution'], spec['group'], spec['name'], spec['version'],
                                      spec['location'], spec['source'], spec['entry'])
                else:
                    self._held[key].files()
            except running.PluginRunError as error:
                raise FormatRunError(error.reason, error.key, error.detail) from None
