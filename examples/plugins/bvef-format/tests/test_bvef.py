"""The example's own tests: EEGLayoutLab's conformance kit, and the expected results of its fixtures.

Run them in the interpreter that has EEGLayoutLab and the example installed (the computing interpreter):

    python -m pytest -q examples/plugins/bvef-format/tests

``tests/expected.json`` holds what the reader gives for each set of fixture files and what the writer writes of
``fixtures/design.json`` with each option set. A float is read from its text and written as its shortest text, both
exact, so the results are the same on every platform: they are compared exactly everywhere. After an intended
change, write them again with ``python tests/test_bvef.py --record``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import sys
import types

import numpy as np
import pytest

from eeglayoutlab.plugins import PluginError, TextFile, testing
from eeglayoutlab_example_bvef import BrainVisionElectrodes

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / 'fixtures'
EXPECTED = HERE / 'expected.json'
SCHEMA = 'eeglayoutlab-plugin-example-expected/1'
DISTRIBUTION, NAME = 'eeglayoutlab-example-bvef', 'example.bvef'
PLATFORM = f'{sys.platform}-{platform.machine()}'
# What the reader reads: the electrodes and the fiducials apart (in either order) and in one file.
READS = {'cap16': ['cap16.bvef', 'cap16_fiducials.bvef'],
         'cap16-fiducials-first': ['cap16_fiducials.bvef', 'cap16.bvef'],
         'cap8-inline': ['cap8_inline.bvef']}
# What it refuses: spherical coordinates (BrainVision's own .bvef), entities, no fiducials, a fiducial twice.
MALFORMED = ['malformed/spherical.bvef', 'malformed/entities.bvef', 'malformed/no_fiducials.bvef',
             'malformed/twice.bvef']
WRITES = {'defaults': {}, 'cm-inline': {'unit': 'cm', 'fiducials': 'inline'}, 'm-separate': {'unit': 'm'}}
# Electrode names that EEGLayoutLab takes, read back exactly as written: a fiducial's name, spaces around a name, XML's
# own characters.
NAMES = {0: 'LPA', 1: 'nasion', 2: ' F7 ', 3: 'a<b>&"c\''}


def _files(names: list[str]) -> list[TextFile]:
    return [TextFile(name=Path(name).name, text=(FIXTURES / name).read_text(encoding='utf-8')) for name in names]


def _format(**given: str) -> BrainVisionElectrodes:
    defaults = {name: spec['default'] for name, spec in BrainVisionElectrodes.option_schema['properties'].items()}
    return BrainVisionElectrodes(types.MappingProxyType({**defaults, **given}))


def _results() -> list[dict]:
    found = []
    for label, names in READS.items():
        points = _format().read(_files(names))
        value = {'names': list(points.names), 'unit': points.unit, 'frame': points.frame, 'xyz': points.xyz.tolist(),
                 'landmarks': {mark: points.landmarks[mark].tolist() for mark in ('NAS', 'LPA', 'RPA')},
                 'regions': None if points.regions is None else points.regions.tolist()}
        found.append({'read': label, 'points': value})
    design = json.loads((FIXTURES / 'design.json').read_text(encoding='utf-8'))
    for label, options in WRITES.items():
        files = _format(**options).write(types.MappingProxyType(design))
        found.append({'write': label, 'files': [
            {'name': file.name, 'sha256': hashlib.sha256(file.text.encode('utf-8')).hexdigest(),
             'lines': file.text.count('\n')} for file in files]})
    return found


def test_the_class_passes_the_kit():
    testing.check_format(BrainVisionElectrodes, name=NAME, files=[_files(names) for names in READS.values()],
                         malformed=[_files([name]) for name in MALFORMED])


def test_the_installed_distribution_passes_the_whole_kit():
    testing.check_distribution(DISTRIBUTION)


@pytest.mark.parametrize('name,words', [
    ('malformed/spherical.bvef', 'spherical'), ('malformed/entities.bvef', 'entity'),
    ('malformed/no_fiducials.bvef', 'no Nasion, LPA, RPA fiducial'), ('malformed/twice.bvef', 'given twice')])
def test_the_reader_says_why_it_refuses(name, words):
    with pytest.raises(PluginError, match=words):
        _format().read(_files([name]))


def test_what_is_written_reads_back_to_the_design():
    design = json.loads((FIXTURES / 'design.json').read_text(encoding='utf-8'))
    for options in WRITES.values():
        points = _format().read(_format(**options).write(types.MappingProxyType(design)))
        scale = {'mm': 1.0, 'cm': 10.0, 'm': 1000.0}[points.unit]
        assert list(points.names) == design['electrode_names']
        assert points.regions.tolist() == design['region_indices']
        assert np.max(np.abs(points.xyz * scale - np.array(design['xyz_mm']))) < 1e-9


def _renamed(names: dict) -> dict:
    design = json.loads((FIXTURES / 'design.json').read_text(encoding='utf-8'))
    renamed = list(design['electrode_names'])
    for index, name in names.items():
        renamed[index] = name
    return {**design, 'electrode_names': renamed}


def test_every_name_the_host_takes_reads_back_exactly():
    design = _renamed(NAMES)
    for options in WRITES.values():
        points = _format().read(_format(**options).write(types.MappingProxyType(design)))
        assert list(points.names) == design['electrode_names']
    testing.check_format(BrainVisionElectrodes, name=NAME, files=[_format().write(types.MappingProxyType(design))])


def test_the_writer_refuses_a_name_that_xml_cannot_hold():
    with pytest.raises(PluginError, match='XML 1.0 cannot hold'):
        _format().write(types.MappingProxyType(_renamed({0: 'F7\ufffe'})))


def test_the_fixtures_give_the_expected_results():
    expected = json.loads(EXPECTED.read_text(encoding='utf-8'))
    assert expected['schema'] == SCHEMA
    assert _results() == expected['cases']


if __name__ == '__main__':
    if sys.argv[1:] != ['--record']:
        sys.exit('usage: python tests/test_bvef.py --record')
    recorded_on = {'platform': PLATFORM, 'python': platform.python_version(), 'numpy': np.__version__}
    EXPECTED.write_text(json.dumps({'schema': SCHEMA, 'recorded_on': recorded_on, 'cases': _results()}, indent=1)
                        + '\n', encoding='utf-8')
    print(f'wrote {EXPECTED}')
