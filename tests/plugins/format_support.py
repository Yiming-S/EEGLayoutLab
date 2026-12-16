"""Scratch coordinate-format plugins (plan 0006, slice 10), and the ways to run them.

``SOURCE`` is one module, ``s10format``, of the distribution ``s10-formats`` (``install``): a format per behaviour, each
its own entry point of ``eeglayoutlab.coordinate_formats`` (``ENTRIES``). ``Table`` reads and writes a small text
table (``name, x, y, z[, region]`` a line, ``#`` comments, any line ending), in Ernie's native frame, its unit an
option; ``HeadTable`` reads the same table in a head frame, whose ``NAS``, ``LPA`` and ``RPA`` lines are the
landmarks; ``Split`` writes two files, ``ReadOnly`` only reads and ``WriteOnly`` only writes. The others break one
check of the host each (design 0006, sections 7 and 8). Every plugin is installed in a scratch environment only
(``probe_support.Scratch``), never in the interpreter that runs the tests.

``table_text`` writes a table of ``bank_points``, points of the real bank's allowed candidates (on Ernie's scalp, so
a native design keeps them as they are), for the readers.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional
from .noise_support import ROOT, script
from .probe_support import Scratch, distribution, enable_directly, python as env_python

DISTRIBUTION, VERSION, MODULE = 's10-formats', '0.1.0', 's10format'

SOURCE = r'''
"""Scratch coordinate formats of plan 0006, slice 10."""
import time

import numpy as np
from eeglayoutlab.plugins import HeadPoints, PluginOptionError, TextFile


def _text(en, zh):
    return {'en': en, 'zh-CN': zh}


def _rows(files):
    names, xyz, regions = [], [], []
    for file in files:
        for line in file.text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = [part.strip() for part in line.split(',')]
            names.append(parts[0])
            xyz.append([float(value) for value in parts[1:4]])
            if len(parts) > 4:
                regions.append(int(parts[4]))
    return names, xyz, regions


class Table:
    api = '>=1.0.0,<2.0.0'
    label = _text('Scratch table', '临时表格')
    description = _text('Name, x, y, z and a region, a line.', '每行一个电极：名称、x、y、z和分区。')
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'unit': {'type': 'string', 'enum': ['mm', 'cm', 'm'], 'default': 'mm', 'x-label': _text('Unit', '单位')},
        'regions': {'type': 'boolean', 'default': True, 'x-label': _text('Read regions', '读取分区')}}}
    capabilities = {}
    suffixes = ('.s10',)

    def __init__(self, options):
        self.unit, self.regions = options['unit'], options['regions']

    def read(self, files):
        names, xyz, regions = _rows(files)
        return HeadPoints(names=names, xyz=xyz, unit=self.unit, frame='ernie_native',
                          regions=regions if self.regions and regions else None)

    def lines(self, design):
        names = design.get('electrode_names') or [f'E{index + 1}' for index in range(len(design['xyz_mm']))]
        scale = {'mm': 1.0, 'cm': 0.1, 'm': 0.001}[self.unit]
        return [f'{name}, {x * scale!r}, {y * scale!r}, {z * scale!r}, {region}'
                for name, (x, y, z), region in zip(names, design['xyz_mm'], design['region_indices'])]

    def write(self, design):
        return [TextFile(name='layout.s10', text='# ' + design['name'] + '\n' + '\n'.join(self.lines(design)) + '\n')]


class HeadTable(Table):
    suffixes = ('.s10head',)

    def read(self, files):
        names, xyz, _ = _rows(files)
        marks = {name: point for name, point in zip(names, xyz) if name in ('NAS', 'LPA', 'RPA')}
        kept = [(name, point) for name, point in zip(names, xyz) if name not in marks]
        return HeadPoints(names=[name for name, _ in kept], xyz=[point for _, point in kept], unit=self.unit,
                          frame='head', landmarks=marks)


class ReadOnly(Table):
    write = None


class WriteOnly(Table):
    read = None


class Split(Table):
    def write(self, design):
        lines = self.lines(design)
        half = len(lines) // 2
        return [TextFile(name='front.s10', text='\n'.join(lines[:half]) + '\n'),
                TextFile(name='back.s10', text='\n'.join(lines[half:]) + '\n')]


class Raises(Table):
    def read(self, files):
        raise RuntimeError('a private message of the plugin, /private/path/to/it')

    def write(self, design):
        raise RuntimeError('a private message of the plugin, /private/path/to/it')


class Refuses(Table):
    def __init__(self, options):
        raise PluginOptionError('these options read nothing')


class NotPoints(Table):
    def read(self, files):
        return {'names': ['A'], 'xyz': [[0, 0, 0]]}


class Few(Table):
    def read(self, files):
        names, xyz, _ = _rows(files)
        return HeadPoints(names=names[:4], xyz=xyz[:4], unit='mm', frame='ernie_native')


class Sleeps(Table):
    def read(self, files):
        time.sleep(60)
        return super().read(files)


class Prints(Table):
    """Writes a forged answer to standard output, at both levels, then reads as Table."""
    def read(self, files):
        import json
        import os
        line = json.dumps({'schema': 'eeglayoutlab-format-answer/1', 'error': {'reason': 'forged', 'key': 'x',
                                                                              'message': 'forged'}})
        print(line, flush=True)
        os.write(1, (line + '\n').encode())
        return super().read(files)


class _Named(Table):
    names = ()

    def write(self, design):
        return [TextFile(name=name, text='x\n') for name in self.names]


class Traverses(_Named):
    names = ('../escape.s10',)


class Hidden(_Named):
    names = ('.hidden',)


class Absolute(_Named):
    names = ('/tmp/absolute.s10',)


class Backslash(_Named):
    names = ('a\\b.s10',)


class Twice(_Named):
    names = ('Layout.s10', 'layout.S10')


class Many(_Named):
    names = tuple(f'part{index}.s10' for index in range(17))


class Large(Table):
    def write(self, design):
        return [TextFile(name='large.s10', text='x' * 65537)]


class NotFiles(Table):
    def write(self, design):
        return [{'name': 'layout.s10', 'text': 'x'}]


class EchoesFiles(Table):
    """Reads the table and keeps, as the first name, the text it was given, in Python's repr (to see what it got)."""
    def read(self, files):
        names, xyz, regions = _rows(files)
        names[0] = repr(tuple((file.name, file.text[:12]) for file in files))[:120]
        return HeadPoints(names=names, xyz=xyz, unit=self.unit, frame='ernie_native',
                          regions=regions if self.regions and regions else None)


class FStrings(Table):
    """Writes each value as Python's f-string shows it, so a number's type is seen: 70 and 70.0, 0.0 and -0.0."""
    def write(self, design):
        names = design.get('electrode_names') or [f'E{index + 1}' for index in range(len(design['xyz_mm']))]
        lines = [f'{name} {x} {y} {z} {region}'
                 for name, (x, y, z), region in zip(names, design['xyz_mm'], design['region_indices'])]
        return [TextFile(name='fstrings.txt', text='\n'.join(lines) + '\n')]


class EvilNames(HeadTable):
    """Reads a head table, then names its first point with a bidi override, a newline and 900 more characters, and
    its second with a terminal escape, and moves the first point far off the scalp; in centimetres, so that the points
    are registered (Ernie's own landmarks in millimetres would be kept as they are) and registration would name it."""
    def read(self, files):
        points = super().read(files)
        names = list(points.names)
        names[0] = '\u202eEVIL\n' + 'x' * 900
        names[1] = '\x1b]0;owned\x07\x1b[2J'
        scale = {'mm': 0.1, 'cm': 1.0, 'm': 100.0}[points.unit]
        xyz = np.array(points.xyz, dtype=np.float64) * scale
        xyz[0] = xyz[0] * 1.6
        return HeadPoints(names=names, xyz=xyz, unit='cm', frame='head',
                          landmarks={mark: np.array(points.landmarks[mark]) * scale for mark in ('NAS', 'LPA', 'RPA')})


class Spawns(Table):
    """Starts a child process, writes its own pid and the child's to the file S10_PIDS names, then sleeps."""
    def read(self, files):
        import os
        import subprocess
        child = subprocess.Popen(['/bin/sleep', '120'])
        with open(os.environ['S10_PIDS'], 'w', encoding='utf-8') as stream:
            stream.write(f'{os.getpid()} {child.pid}\n')
        time.sleep(120)
        return super().read(files)


class Folds(_Named):
    """Two names a case-insensitive file system folds into one ("ß" is "SS" in upper case)."""
    names = ('Straße.s10', 'STRASSE.s10')
'''

# {entry point: class}.
ENTRIES = {
    's10.table': 'Table', 's10.head_table': 'HeadTable', 's10.read_only': 'ReadOnly', 's10.write_only': 'WriteOnly',
    's10.split': 'Split', 's10.raises': 'Raises', 's10.refuses': 'Refuses', 's10.not_points': 'NotPoints',
    's10.few': 'Few', 's10.sleeps': 'Sleeps', 's10.prints': 'Prints', 's10.traverses': 'Traverses',
    's10.hidden': 'Hidden', 's10.absolute': 'Absolute', 's10.backslash': 'Backslash', 's10.twice': 'Twice',
    's10.many': 'Many', 's10.large': 'Large', 's10.not_files': 'NotFiles', 's10.echoes_files': 'EchoesFiles',
    's10.fstrings': 'FStrings', 's10.evil_names': 'EvilNames', 's10.spawns': 'Spawns', 's10.folds': 'Folds',
}


def install(scratch: Scratch, root: Path, name: str = 'env', *, enable: bool = True) -> tuple[Path, str]:
    """A scratch environment ``name`` under ``root`` with ``s10-formats`` installed and, by default, enabled.
    ``(environment, interpreter)``."""
    env = scratch.environment(name, root)
    distribution(scratch.site(env), DISTRIBUTION, VERSION, files={f'{MODULE}.py': SOURCE},
                 points={'coordinate_formats': {point: f'{MODULE}:{cls}' for point, cls in ENTRIES.items()}})
    interpreter = env_python(env)
    if enable:
        enable_directly(interpreter, [DISTRIBUTION])
    return env, interpreter


def bank_points(count: int = 16) -> list[list[float]]:
    """``count`` allowed candidates of the real bank (on Ernie's scalp), in millimetres."""
    import numpy as np
    from eeglayoutlab.forward.bank import load_bank

    data, _, _ = load_bank(ROOT, candidate_fields=False)
    ids = np.flatnonzero(data['_allowed_bank'])[::300][:count]
    return data['candidate_xyz_mm'][ids].tolist()


def table_text(points: list[list[float]], *, newline: str = '\n', regions: bool = True, prefix: str = 'C',
               scale: float = 1.0, landmarks: Optional[dict] = None) -> str:
    """A table of ``points`` (two regions, first half and second), named ``<prefix>1``..., and of ``landmarks``
    (``{NAS, LPA, RPA}``, for ``HeadTable``) first."""
    half = len(points) // 2
    rows = [f'{name}, {x * scale!r}, {y * scale!r}, {z * scale!r}' for name, (x, y, z) in (landmarks or {}).items()]
    rows += [f'{prefix}{index + 1}, {x * scale!r}, {y * scale!r}, {z * scale!r}'
             + (f', {int(index >= half)}' if regions else '') for index, (x, y, z) in enumerate(points)]
    return '# scratch table' + newline + newline.join(rows) + newline


def ernie_landmarks() -> dict:
    """Ernie's nasion and preauricular points in its native frame (a head frame that is Ernie's own)."""
    from eeglayoutlab.workflows.coordinates import ernie_landmarks as landmarks

    return landmarks(str(ROOT))


API = r'''
import json, sys
from eeglayoutlab import api
arguments = json.loads(sys.argv[1])
results = []
for call in arguments['calls']:
    function = getattr(api, call.pop('function'))
    try:
        results.append({'value': function(**call)})
    except Exception as error:
        results.append({'error': type(error).__name__, 'reason': getattr(error, 'reason', None),
                        'message': str(error)})
print(json.dumps(results))
'''


def api(interpreter: str, calls: list) -> list:
    """The Python interface's answers in a fresh scratch interpreter, one per call (``{'function', **keywords}``):
    ``{'value'}`` or ``{'error', 'reason', 'message'}``."""
    return script(interpreter, API, {'calls': calls})


def install_into(site: Path) -> Path:
    """Writes ``s10-formats`` as an installed distribution into the site-packages directory ``site`` of a scratch
    interpreter (the browser check of slice 10); never into the checkout's own environments. Its ``.dist-info`` is
    returned."""
    real = Path(os.path.realpath(site))
    for held in ('.venv', '.runtime', '.push-gate'):
        if real.is_relative_to(Path(os.path.realpath(ROOT / held))):
            raise SystemExit(f"{site} is in the checkout's {held}: install into a scratch interpreter only")
    return distribution(real, DISTRIBUTION, VERSION, files={f'{MODULE}.py': SOURCE},
                        points={'coordinate_formats': {point: f'{MODULE}:{cls}' for point, cls in ENTRIES.items()}})


__all__ = ['DISTRIBUTION', 'VERSION', 'MODULE', 'SOURCE', 'ENTRIES', 'install', 'bank_points', 'table_text', 'ernie_landmarks', 'api',
           'install_into']


if __name__ == '__main__':  # cd tests && python -m plugins.format_support SITE_PACKAGES
    import sys

    if len(sys.argv) != 2:
        raise SystemExit('usage: python -m plugins.format_support SITE_PACKAGES (of a scratch interpreter)')
    print(install_into(Path(sys.argv[1])))
