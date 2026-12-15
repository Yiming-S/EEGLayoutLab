"""The example's own tests: EEGLayoutLab's conformance kit, and the expected results of its fixtures.

Run them in the interpreter that has EEGLayoutLab and the example installed (the computing interpreter):

    python -m pytest -q examples/plugins/distance-noise/tests

``tests/expected.json`` holds the results recorded on the platform it names: there each covariance must be the same
float64 bytes (its SHA-256) when numpy is the version recorded; on another platform, or with another numpy, each
recorded number (the sum, the trace and every element of the first row) within a relative 1e-12 of its own value,
give or take 1e-300 of the trace (``_close``): ``np.exp`` may differ in its last bit, and an element so small that it
is no normal double has no relative precision. After an intended change, write it again with
``python tests/test_distance_noise.py --record``.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import types

import numpy as np

from eeglayoutlab.plugins import NoiseScene, testing
from eeglayoutlab_example_distance_noise import DistanceNoise

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / 'expected.json'
SCHEMA = 'eeglayoutlab-plugin-example-expected/1'
DISTRIBUTION, NAME = 'eeglayoutlab-example-distance-noise', 'example.distance_noise'
PLATFORM = f'{sys.platform}-{platform.machine()}'
# Elsewhere: each number within a relative TOLERANCE of its own recorded value, give or take FLOOR times the trace.
TOLERANCE, FLOOR = 1e-12, 1e-300


def _close(got: float, want: float, trace: float) -> bool:
    return abs(got - want) <= TOLERANCE * abs(want) + FLOOR * abs(trace)


def _standard64() -> tuple[list[str], list[list[float]]]:
    names, xyz = [], []
    for line in (HERE / 'fixtures/standard64.tsv').read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            name, *values = line.split('\t')
            names.append(name)
            xyz.append([float(value) for value in values])
    return names, xyz


def _field(xyz: np.ndarray, sources: np.ndarray) -> np.ndarray:
    """1 / (4 pi 0.33 r), r in metres: a field for each electrode and source."""
    delta = xyz[:, None, :] - sources[None, :, :]
    return 1.0 / (4.0 * math.pi * 0.33 * (np.sqrt((delta * delta).sum(axis=2)) / 1000.0))


def _scenes() -> dict[str, NoiseScene]:
    cases = json.loads((HERE / 'fixtures/cases.json').read_text(encoding='utf-8'))
    names, xyz = _standard64()
    reference = np.array(xyz)
    sources = np.array(cases['sources_mm'])
    common = dict(source_weights=cases['source_weights'], variance_v2=cases['variance_v2'],
                  source_moment_am=cases['source_moment_am'], reference_xyz_mm=reference,
                  reference_field=_field(reference, sources))
    scenes = {}
    for label, chosen in cases['layouts'].items():
        points = reference if chosen is None else np.array([xyz[names.index(name)] for name in chosen])
        scenes[label] = NoiseScene(xyz_mm=points, field=_field(points, sources), is_reference=chosen is None,
                                   **common)
    return scenes


def _option_sets() -> dict[str, types.MappingProxyType]:
    """Each option set of the fixtures, complete as the host gives it (the defaults, then the set's own)."""
    cases = json.loads((HERE / 'fixtures/cases.json').read_text(encoding='utf-8'))
    defaults = {name: float(spec['default']) for name, spec in DistanceNoise.option_schema['properties'].items()}
    return {label: types.MappingProxyType({**defaults, **{key: float(value) for key, value in given.items()}})
            for label, given in cases['options'].items()}


def _results() -> list[dict]:
    found = []
    scenes = _scenes()
    for label, options in _option_sets().items():
        model = DistanceNoise(options)
        for layout, scene in scenes.items():
            covariance = np.asarray(model.covariance(scene), dtype='<f8')
            found.append({'layout': layout, 'options': label,
                          'sha256': hashlib.sha256(covariance.tobytes()).hexdigest(),
                          'sum': math.fsum(covariance.ravel().tolist()),
                          'trace': math.fsum(np.diag(covariance).tolist()),
                          'first_row': covariance[0].tolist()})
    return found


def _recorded_on() -> dict:
    return {'platform': PLATFORM, 'python': platform.python_version(), 'numpy': np.__version__}


def test_the_class_passes_the_kit():
    testing.check_noise_model(DistanceNoise, name=NAME)


def test_the_installed_distribution_passes_the_whole_kit():
    testing.check_distribution(DISTRIBUTION)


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
        if exact:
            assert got == want, f'{where}: other bytes than recorded on {PLATFORM} with numpy {np.__version__}'
            continue
        for key in ('sum', 'trace'):
            assert _close(got[key], want[key], want['trace']), (where, key)
        assert len(got['first_row']) == len(want['first_row'])
        for column, (a, b) in enumerate(zip(got['first_row'], want['first_row'])):
            assert _close(a, b, want['trace']), (where, 'first_row', column, a, b)


def test_elsewhere_each_number_is_held_to_its_own_relative_tolerance(monkeypatch):
    """As on another platform: a last-bit change of every number passes; the smallest element of a first row, against
    the trace, moved by more than a relative 1e-12 (here by at least 1%) fails."""
    import pytest

    module = sys.modules[__name__]
    recorded = json.loads(EXPECTED.read_text(encoding='utf-8'))['cases']
    monkeypatch.setattr(module, 'PLATFORM', 'elsewhere')

    def changed(cases: list[dict]) -> None:
        monkeypatch.setattr(module, '_results', lambda: cases)
        module.test_the_fixtures_give_the_expected_results()

    def ulp(value: float) -> float:
        return float(np.nextafter(value, math.inf))

    changed([{**case, 'sum': ulp(case['sum']), 'trace': ulp(case['trace']),
              'first_row': [ulp(value) for value in case['first_row']]} for case in recorded])
    index, column = min(((i, j) for i, case in enumerate(recorded) for j, value in enumerate(case['first_row'])
                         if value), key=lambda at: abs(recorded[at[0]]['first_row'][at[1]] / recorded[at[0]]['trace']))
    case = recorded[index]
    value = case['first_row'][column]
    moved = value * (1.0 + 0.5 * 1e-12 * abs(case['trace'] / value))
    assert abs(moved - value) / abs(value) > 0.01
    cases = [dict(each) for each in recorded]
    cases[index] = {**case, 'first_row': [moved if j == column else each for j, each in enumerate(case['first_row'])]}
    with pytest.raises(AssertionError, match='first_row'):
        changed(cases)


if __name__ == '__main__':
    if sys.argv[1:] != ['--record']:
        sys.exit('usage: python tests/test_distance_noise.py --record')
    EXPECTED.write_text(json.dumps({'schema': SCHEMA, 'recorded_on': _recorded_on(), 'cases': _results()},
                                   indent=1) + '\n', encoding='utf-8')
    print(f'wrote {EXPECTED}')
