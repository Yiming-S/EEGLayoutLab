"""A minimal BrainVision-style electrode file with its fiducials: an example plugin of EEGLayoutLab
(``examples/plugins/bvef-format``).

The files are XML in the shape of a BrainVision electrode file (``.bvef``), with Cartesian coordinates::

    <?xml version="1.0" encoding="UTF-8"?>
    <BrainVisionElectrodes Version="1.0" Unit="mm">
      <Electrode>
        <Name>Fp1</Name>
        <X>-25.5</X>
        <Y>111.1</Y>
        <Z>26.3</Z>
        <Region>0</Region>
      </Electrode>
      ...
      <Fiducial>
        <Name>Nasion</Name>
        <X>0.7</X>
        <Y>108.0</Y>
        <Z>0.0</Z>
      </Fiducial>
      ...
    </BrainVisionElectrodes>

``Unit`` is ``mm``, ``cm`` or ``m`` (``mm`` when it is left out), the same in every file. ``Region``, zero-based, is
EEGLayoutLab's and optional: every electrode has one, or none does. An electrode's name is its ``Name`` exactly, spaces
included; two electrodes do not have the same name. The three fiducials are ``Fiducial`` elements named ``Nasion``,
``LPA`` and ``RPA`` (in any case), in the same file or in a file of their own, so that an electrode may have any name
(``LPA`` too): the reader takes one or more files that belong together, the electrodes of all of them in order, and
each fiducial exactly once. It gives the points in the head frame the fiducials define, which the host registers onto
Ernie.

This is a subset for an example, not BrainVision's format: BrainVision's own ``.bvef`` files give spherical
``Theta``, ``Phi`` and ``Radius`` and no fiducials, and this reader refuses them.

The writer writes a design's electrodes in Ernie's native frame, with Ernie's own fiducials, so that what it writes
reads back to the same points and names; a name that XML 1.0 cannot hold (U+FFFE, U+FFFF, a lone surrogate) is
refused. Its options: ``unit`` and ``fiducials``, ``separate`` (``<name>.bvef`` and
``<name>_fiducials.bvef``) or ``inline`` (one file). Coordinates are written as Python writes a float, the shortest
text that reads back to the same double, so the files are the same on every platform.

It imports the standard library and ``eeglayoutlab.plugins`` alone, as a plugin may.
"""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, Optional, Sequence
from xml.etree import ElementTree

from eeglayoutlab.plugins import HeadPoints, PluginError, TextFile

__all__ = ['BrainVisionElectrodes']

ROOT = 'BrainVisionElectrodes'
UNITS = {'mm': 1.0, 'cm': 10.0, 'm': 1000.0}
# The fiducials as a file names them (in any case), and as EEGLayoutLab's landmarks.
FIDUCIALS = {'nasion': 'NAS', 'lpa': 'LPA', 'rpa': 'RPA'}
# Ernie's fiducials in its native frame, in millimetres (the landmarks of EEGLayoutLab's ernie-mni-mapping.json),
# which the host registers a head frame onto.
ERNIE_FIDUCIALS = (('Nasion', (2.405479821026462, 113.79372885433126, -11.92714155384257)),
                   ('LPA', (-76.87869776334487, 7.476731768261367, -29.68023622982339)),
                   ('RPA', (79.72422197741204, 7.272328664566654, -30.742701156947007)))
# XML that declares a document type may expand entities without bound: it is refused before it is parsed.
_DECLARATION = re.compile(r'<!\s*(DOCTYPE|ENTITY)', re.IGNORECASE)
# What XML 1.0 cannot hold in a text, besides the control characters EEGLayoutLab refuses in a name.
_NOT_XML = re.compile('[\ud800-\udfff\ufffe\uffff]')


def _text(element: ElementTree.Element, tag: str, where: str, exact: bool = False) -> Optional[str]:
    """The text of the one ``tag`` of ``element``, stripped unless ``exact`` (a name), or ``None``."""
    found = element.findall(tag)
    if len(found) > 1:
        raise PluginError(f'{where}: more than one {tag}')
    if not found:
        return None
    text = found[0].text or ''
    return text if exact else text.strip()


def _number(element: ElementTree.Element, tag: str, where: str) -> float:
    text = _text(element, tag, where)
    if text is None:
        raise PluginError(f'{where}: no {tag}')
    try:
        value = float(text)
    except ValueError:
        raise PluginError(f'{where}: {tag} is not a number') from None
    if not math.isfinite(value):
        raise PluginError(f'{where}: {tag} is not finite')
    return value


def _escaped(text: str) -> str:
    """``text`` as XML character data, read back exactly (a carriage return as a reference, which a parser keeps)."""
    if _NOT_XML.search(text):
        raise PluginError(f'the name {text!r} has a character that XML 1.0 cannot hold')
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('\r', '&#13;')


class BrainVisionElectrodes:
    """The entry point ``example.bvef`` of the group ``eeglayoutlab.coordinate_formats``: a reader and a writer."""

    api = '>=0.1.0,<0.2.0'
    label = {'en': 'BrainVision-style electrodes (example)', 'zh-CN': 'BrainVision 风格电极文件（示例）'}
    description = {
        'en': 'Cartesian electrodes and the Nasion, LPA and RPA fiducials in XML files in the shape of a BrainVision '
              '.bvef; one file, or the electrodes and the fiducials apart.',
        'zh-CN': '以 BrainVision .bvef 形式的 XML 文件给出的笛卡尔坐标电极与 Nasion、LPA、RPA 基准点；'
                 '可为一个文件，或电极与基准点分开的两个文件。',
    }
    option_schema = {
        'type': 'object',
        'additionalProperties': False,
        'properties': {
            'unit': {
                'type': 'string', 'enum': ['mm', 'cm', 'm'], 'default': 'mm',
                'x-label': {'en': 'Unit written', 'zh-CN': '写出的单位'},
                'x-enum-labels': {'mm': {'en': 'Millimetres', 'zh-CN': '毫米'},
                                  'cm': {'en': 'Centimetres', 'zh-CN': '厘米'},
                                  'm': {'en': 'Metres', 'zh-CN': '米'}},
            },
            'fiducials': {
                'type': 'string', 'enum': ['separate', 'inline'], 'default': 'separate',
                'x-label': {'en': 'Fiducials written', 'zh-CN': '基准点写法'},
                'x-enum-labels': {'separate': {'en': 'In a file of their own', 'zh-CN': '单独一个文件'},
                                  'inline': {'en': 'With the electrodes', 'zh-CN': '与电极同一文件'}},
            },
        },
    }
    capabilities: Mapping[str, Any] = {}
    suffixes = ('.bvef',)

    def __init__(self, options: Mapping[str, Any]) -> None:
        self.unit = options['unit']
        self.fiducials = options['fiducials']

    # --- Reading -----------------------------------------------------------------------------------------------------

    def read(self, files: Sequence[TextFile]) -> HeadPoints:
        names: list[str] = []
        xyz: list[list[float]] = []
        regions: list[Optional[int]] = []
        landmarks: dict[str, list[float]] = {}
        units = set()
        for file in files:
            if _DECLARATION.search(file.text):
                raise PluginError(f'{file.name}: a document type or an entity declaration, which is not read')
            try:
                root = ElementTree.fromstring(file.text)
            except ElementTree.ParseError as error:
                raise PluginError(f'{file.name}: not XML ({error})') from None
            if root.tag != ROOT:
                raise PluginError(f'{file.name}: the root element is not {ROOT}')
            unit = root.get('Unit', 'mm')
            if unit not in UNITS:
                raise PluginError(f'{file.name}: the unit is not mm, cm or m')
            units.add(unit)
            for number, fiducial in enumerate(root.iter('Fiducial'), 1):
                where = f'{file.name}: fiducial {number}'
                name = _text(fiducial, 'Name', where) or ''
                mark = FIDUCIALS.get(name.lower())
                if mark is None:
                    raise PluginError(f'{where}: a fiducial is Nasion, LPA or RPA')
                if mark in landmarks:
                    raise PluginError(f'{where}: the fiducial {name} is given twice')
                landmarks[mark] = [_number(fiducial, axis, where) for axis in ('X', 'Y', 'Z')]
            for number, electrode in enumerate(root.iter('Electrode'), 1):
                where = f'{file.name}: electrode {number}'
                name = _text(electrode, 'Name', where, exact=True)
                if not name:
                    raise PluginError(f'{where}: no name')
                if _text(electrode, 'X', where) is None and _text(electrode, 'Theta', where) is not None:
                    raise PluginError(f'{where}: spherical Theta, Phi and Radius are not read; give X, Y and Z')
                point = [_number(electrode, axis, where) for axis in ('X', 'Y', 'Z')]
                region = _text(electrode, 'Region', where)
                if region is not None and not re.fullmatch(r'[0-9]{1,6}', region):
                    raise PluginError(f'{where}: the region is not a nonnegative integer')
                names.append(name)
                xyz.append(point)
                regions.append(None if region is None else int(region))
        if len(units) > 1:
            raise PluginError('the files give their coordinates in different units')
        if not names:
            raise PluginError('no electrodes')
        missing = [name for name, mark in (('Nasion', 'NAS'), ('LPA', 'LPA'), ('RPA', 'RPA')) if mark not in landmarks]
        if missing:
            raise PluginError(f'no {", ".join(missing)} fiducial: give each once, in any of the files')
        if len(set(names)) != len(names):
            raise PluginError('two electrodes have the same name')
        given = [region is not None for region in regions]
        if any(given) and not all(given):
            raise PluginError('some electrodes have a region and others none')
        return HeadPoints(names=names, xyz=xyz, unit=units.pop(), frame='head', landmarks=landmarks,
                          regions=regions if all(given) else None)

    # --- Writing -----------------------------------------------------------------------------------------------------

    def _lines(self, points: Sequence[tuple[str, str, Sequence[float], Optional[int]]]) -> list[str]:
        """A file of ``points``, each ``(element, name, xyz in mm, region)``."""
        scale = UNITS[self.unit]
        lines = ['<?xml version="1.0" encoding="UTF-8"?>', f'<{ROOT} Version="1.0" Unit="{self.unit}">']
        for element, name, point, region in points:
            lines += [f'  <{element}>', f'    <Name>{_escaped(name)}</Name>']
            lines += [f'    <{axis}>{float(value) / scale!r}</{axis}>' for axis, value in zip('XYZ', point)]
            if region is not None:
                lines.append(f'    <Region>{region}</Region>')
            lines.append(f'  </{element}>')
        return [*lines, f'</{ROOT}>', '']

    def write(self, design: Mapping[str, Any]) -> Sequence[TextFile]:
        xyz = design['xyz_mm']
        names = design.get('electrode_names') or [f'E{index}' for index in range(1, len(xyz) + 1)]
        electrodes = [('Electrode', name, point, region) for name, point, region in
                      zip(names, xyz, design['region_indices'])]
        fiducials = [('Fiducial', name, point, None) for name, point in ERNIE_FIDUCIALS]
        # A plain file name from the design's: letters, digits, '_' and '-' kept, any other run one '-'.
        stem = re.sub(r'[^A-Za-z0-9_-]+', '-', str(design.get('name') or '')).strip('-')[:96] or 'layout'
        if self.fiducials == 'inline':
            return [TextFile(name=f'{stem}.bvef', text='\n'.join(self._lines(electrodes + fiducials)))]
        return [TextFile(name=f'{stem}.bvef', text='\n'.join(self._lines(electrodes))),
                TextFile(name=f'{stem}_fiducials.bvef', text='\n'.join(self._lines(fiducials)))]
