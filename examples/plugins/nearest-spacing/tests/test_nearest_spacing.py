"""The example's own tests: EEGLayoutLab's conformance kit, and the expected results of its fixtures.

Run them in the interpreter that has EEGLayoutLab and the example installed (the computing interpreter):

    python -m pytest -q examples/plugins/nearest-spacing/tests

``tests/expected.json`` holds the results recorded on the platform it names: there each output must be the same
double (with the same numpy); elsewhere within a relative 1e-12, although square roots and sums of Python floats
should give the same doubles on every platform. After an intended change, write it again with
``python tests/test_nearest_spacing.py --record``.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import platform
import sys
import types

import numpy as np

from eeglayoutlab.plugins import EvaluatedLayout, testing
from eeglayoutlab_example_nearest_spacing import NearestSpacing

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / 'expected.json'
SCHEMA = 'eeglayoutlab-plugin-example-expected/1'
DISTRIBUTION, NAME = 'eeglayoutlab-example-nearest-spacing', 'example.nearest_spacing'
PLATFORM = f'{sys.platform}-{platform.machine()}'
TOLERANCE = 1e-12
OUTPUTS = tuple(NearestSpacing.outputs)
# What makes an evaluated layout whole besides its positions and regions, which the metric does not read.
SOURCES = [[0.0, 10.0, 40.0], [-30.0, -20.0, 30.0], [35.0, -15.0, 25.0], [0.0, -40.0, 50.0]]
GENERATION = [[10.0, 0.0, 45.0], [-10.0, -30.0, 35.0]]
SCORES = {'field_relative': 1.0, 'field_absolute': 1e-6, 'reference_field_absolute': 1e-6, 'sensitivity_tail': 1.0,
          'localization_relative': 1.0, 'median_mm': 10.75, 'p90_mm': 20.8, 'reference_median_mm': 10.75,
          'reference_p90_mm': 20.8}


def _standard64() -> tuple[list[str], list[list[float]]]:
    names, xyz = [], []
    for line in (HERE / 'fixtures/standard64.tsv').read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            name, *values = line.split('\t')
            names.append(name)
            xyz.append([float(value) for value in values])
    return names, xyz


def _field(xyz: np.ndarray, sources: list) -> np.ndarray:
    delta = xyz[:, None, :] - np.array(sources)[None, :, :]
    return 1.0 / (4.0 * math.pi * 0.33 * (np.sqrt((delta * delta).sum(axis=2)) / 1000.0))


def _cases() -> dict:
    return json.loads((HERE / 'fixtures/cases.json').read_text(encoding='utf-8'))


def _layouts() -> dict[str, EvaluatedLayout]:
    names, xyz = _standard64()
    reference = np.array(xyz)
    layouts = {}
    for label, regions in _cases()['layouts'].items():
        chosen = [(name, region) for region, members in enumerate(regions) for name in members]
        points = np.array([xyz[names.index(name)] for name, _ in chosen])
        layouts[label] = EvaluatedLayout(
            xyz_mm=points, regions=[region for _, region in chosen], field=_field(points, SOURCES),
            generation_field=_field(points, GENERATION), reference_xyz_mm=reference,
            reference_field=_field(reference, SOURCES), reference_generation_field=_field(reference, GENERATION),
            source_xyz_mm=SOURCES, generation_xyz_mm=GENERATION, source_weights=[1.0] * len(SOURCES),
            generation_weights=[1.0] * len(GENERATION), scores=SCORES, noise_model='iid_equal_variance', seed=0)
    return layouts


def _results() -> list[dict]:
    found = []
    layouts = _layouts()
    for label, options in _cases()['options'].items():
        metric = NearestSpacing(types.MappingProxyType(dict(options)))
        for layout, value in layouts.items():
            outputs = metric.compute(value)
            found.append({'layout': layout, 'options': label, 'outputs': {name: outputs[name] for name in OUTPUTS}})
    return found


def test_the_class_passes_the_kit():
    testing.check_metric(NearestSpacing, name=NAME)


def test_the_installed_distribution_passes_the_whole_kit():
    testing.check_distribution(DISTRIBUTION)


def test_a_lone_electrode_has_no_neighbour_in_its_region():
    outputs = NearestSpacing(types.MappingProxyType({'scope': 'region'})).compute(_layouts()['isolated-8'])
    assert outputs == {'nearest_median_mm': None, 'nearest_min_mm': None}


def test_the_fixtures_give_the_expected_results():
    expected = json.loads(EXPECTED.read_text(encoding='utf-8'))
    assert expected['schema'] == SCHEMA
    found = _results()
    assert [(case['layout'], case['options']) for case in found] == \
        [(case['layout'], case['options']) for case in expected['cases']]
    recorded = expected['recorded_on']
    exact = (recorded['platform'], recorded['numpy']) == (PLATFORM, np.__version__)
    for want, got in zip(expected['cases'], found):
        where = f"{want['layout']} with {want['options']}"
        for name in OUTPUTS:
            a, b = got['outputs'][name], want['outputs'][name]
            if exact or a is None or b is None:
                assert a == b, (where, name, a, b)
            else:
                assert abs(a - b) <= TOLERANCE * abs(b), (where, name, a, b)


if __name__ == '__main__':
    if sys.argv[1:] != ['--record']:
        sys.exit('usage: python tests/test_nearest_spacing.py --record')
    recorded_on = {'platform': PLATFORM, 'python': platform.python_version(), 'numpy': np.__version__}
    EXPECTED.write_text(json.dumps({'schema': SCHEMA, 'recorded_on': recorded_on, 'cases': _results()}, indent=1)
                        + '\n', encoding='utf-8')
    print(f'wrote {EXPECTED}')
