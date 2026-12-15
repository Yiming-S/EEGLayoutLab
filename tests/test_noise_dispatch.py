"""The explicit dispatch of a request's noise model (plan 0006, slice 4; design 0006, H2 and section 10).

A noise model of kind ``"plugin"`` goes to one hook of the coordinate evaluation (``workflows/design_evaluation.py``,
``plugin_noise``) before anything of ``core/metrics/noise_models.py`` reads it: ``normalize`` would refuse it, and
``describe`` and ``localization_covariance`` would take it for ``brain_background``. Since slice 7 the hook gives the
plugin's model in its canonical shape and the evaluation computes it with the plugins it is given (``plugins``),
still without a call into ``noise_models``: no field kernel, no background scale, the localization's covariance from
the plugin, and the plugin's description. The built-in kinds keep their paths: they make the calls into
``noise_models`` they made before, in the same order and with the same arguments.

**How "before" is known.** ``record`` runs ``evaluate`` (or ``validate_request``) with every public function of
``noise_models`` wrapped, so each call is written down with its arguments and passed on to the real function, and
with stand-ins for what needs data (the bank, the fields of a conductivity scenario or another head, the engine and
the localization, which record what they are handed). ``EXPECTED`` is what ``record`` gave on the base commit of the
slice, ``f4d6af0``, before ``design_evaluation.py`` changed: for each case the functions called, in order, and the
digest of the whole record (every argument: a model or a description by value, an array by its shape, type and
bytes, and a value that an earlier recorded call returned by that call's number, so the model ``normalize`` returned
is seen to be the one the kernel, the covariance and the description are given). ``python tests/test_noise_dispatch.py``
prints the records, to compare two trees of code.

The synthetic inputs are exact in binary (integers and eighths, no transcendental function) and the stand-in engine
reports a fixed signal power, so every recorded number is the same on every platform: no argument passes through
BLAS, and the covariance and the background scale that do are recorded by the call that returned them.

**The metrics hook** adds nothing when a request selects no metric: the members of each result, and of its
provenance, are those the base commit gave (in ``EXPECTED``'s digest), and none is ``extension_metrics``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from eeglayoutlab.core.metrics import noise_models
from eeglayoutlab.core.types import ElectrodeFields, ForwardInput, SourceSet
from eeglayoutlab.workflows import data_prior
from eeglayoutlab.workflows import design_evaluation as de

N, G = 40, 10  # dictionary and generation sources of the synthetic bank (the evaluation's counts are replaced)
BANK = 100  # candidate rows; the first 64 are the standard64 reference
SIGNAL_POWER = 4.  # the stand-in engine's reference contrast signal power: sigma = sqrt(4 * 0.01)
PLUGIN = {'kind': 'plugin', 'id': 'example.exponential', 'options': {'length_mm': 20}}
NOISE = {
    'iid': None,
    'spatial_10': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 10},
    'spatial_20': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 20},
    'spatial_40': {'kind': 'spatial', 'rho': 0.5, 'length_mm': 40},
    'brain_background': {'kind': 'brain_background', 'fraction': 0.5},
}
PRIOR = {'region_gain': [1.037, 2.829, .09946, 1.344, .4122, 1.072, .09946], 'rho': .2, 'length_mm': 20}
# Layouts by bank row: 64 rows that are not the reference, the reference itself, and 16 rows.
LAYOUTS = {'64': list(range(36, BANK)), 'reference': list(range(64)), '16': list(range(3, BANK, 6))[:16]}


def _bank() -> dict:
    """The synthetic bank: a 10 x 10 grid of candidates 10 mm apart, fields and weights in eighths."""
    i = np.arange(BANK)
    xyz = np.c_[(i % 10) * 10. - 45., (i // 10) * 10. - 45., (i * 7 % 5) * 1.]
    rows, columns = np.meshgrid(i, np.arange(N + G), indexing='ij')
    fields = ((rows * 31 + columns * 17) % 23 - 11) / 8.
    sources = np.arange(N + G)
    source_xyz = np.c_[sources % 7 * 9. - 27., sources % 5 * 11. - 22., 40. + sources % 3 * 5.]
    weights = (sources % 5 + 1) / 4.
    data = {'candidate_xyz_mm': xyz, 'reference_xyz_mm': xyz[:64].copy(),
            'reference_leadfield_v_per_am': fields[:64].copy(), 'dictionary_source_count': np.array(N),
            'source_area_weights': weights[:N].copy(), 'source_xyz_mm': source_xyz[:N].copy(),
            'generation_xyz_mm': source_xyz[N:].copy(),
            'generation_area_weights': weights[N:].copy(), '_allowed_bank': np.ones(BANK, bool),
            '_admission': {'admission': 'synthetic'}}
    return {'data': data, 'fields': fields}


def request(layout: str = '64', action: str = 'evaluate', **extra) -> dict:
    rows = LAYOUTS[layout]
    xyz = _bank()['data']['candidate_xyz_mm'][rows]
    k = len(rows)
    return {'action': action, 'radius_mm': 6, 'seed': 7, 'design': {
        'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': 'dispatch',
        'xyz_mm': xyz.tolist(), 'region_indices': [0] * (k // 2) + [1] * (k - k // 2)}, **extra}


class Record:
    """The calls made while a case runs: ``(name, arguments)``, the arguments written by ``value``."""

    def __init__(self):
        self.calls: list = []
        self._returned: list = []

    def value(self, item):
        """An argument as JSON: what an earlier recorded call returned by its number, else the value (an array by its
        shape, type and the digest of its bytes)."""
        if isinstance(item, (np.ndarray, dict, list, tuple, float, np.floating)):
            for number, returned in enumerate(self._returned):
                if returned is item:
                    return {'returned_by': number}
        if item is None or isinstance(item, (bool, str)):
            return item
        if isinstance(item, (int, np.integer)):
            return int(item)
        if isinstance(item, (float, np.floating)):
            return float(item)
        if isinstance(item, np.ndarray):
            data = np.ascontiguousarray(item)
            return {'array': list(data.shape), 'dtype': data.dtype.str,
                    'sha256': hashlib.sha256(data.tobytes()).hexdigest()[:16]}
        if isinstance(item, dict):
            return {'object': [[key, self.value(member)] for key, member in item.items()]}
        if isinstance(item, (list, tuple)):
            return [self.value(member) for member in item]
        raise TypeError(f'no record of {type(item).__name__}')

    def call(self, name: str, args: tuple, kwargs: dict, returned, raised: BaseException | None = None) -> None:
        """Writes down a call that returned ``returned``, or raised ``raised`` (its type and message are written)."""
        entry = [name, [self.value(item) for item in args], [[key, self.value(item)] for key, item in kwargs.items()]]
        if raised is not None:
            entry.append({'raised': f'{type(raised).__name__}: {raised}'})
        self.calls.append(entry)
        self._returned.append(returned)

    def wrap(self, name: str, function):
        def recorded(*args, **kwargs):
            try:
                returned = function(*args, **kwargs)
            except Exception as error:
                self.call(name, args, kwargs, None, error)
                raise
            self.call(name, args, kwargs, returned)
            return returned
        return recorded


class Engine:
    """The stand-in of the scoring engine: fixed scores and a fixed reference signal power."""
    reference_mean_contrast_signal_power_v2 = SIGNAL_POWER

    def evaluate(self, rows, snr_db, count):
        return {'conditions': [{'field_retention_unclipped': .5, 'candidate_field_explained_energy': .25,
                                'reference_field_explained_energy': .5}]}

    def sensitivity_tail(self, rows, count):
        return .75

    def make_state(self, rows, count):
        return SimpleNamespace(field_relative=.5)


def _stand_ins(monkeypatch, record: Record, bank: dict) -> None:
    data, fields = bank['data'], bank['fields']
    for name in noise_models.__all__:
        function = getattr(noise_models, name)
        if callable(function):
            monkeypatch.setattr(noise_models, name, record.wrap(name, function))
    monkeypatch.setattr(de, 'DICTIONARY_COUNT', N)
    monkeypatch.setattr(de, 'GENERATION_COUNT', G)
    monkeypatch.setattr(de, 'load_bank', lambda root, candidate_fields=False: (data, {'sha256': 'b' * 64}, {}))
    monkeypatch.setattr(de, 'candidate_rows', lambda data_, ids: fields[ids])

    def layout_engine(forward, kernel=None):
        engine = Engine()
        record.call('engine', (), {'kernel': kernel}, engine)
        return engine
    monkeypatch.setattr(de, 'layout_engine', layout_engine)

    def localization(*args, **kwargs):
        report = SimpleNamespace(report={'source_lower10_utility_dmax50mm': .5, 'median_error_mm': 3.,
                                         'p90_error_mm': 6.})
        record.call('localization', (), {key: kwargs[key] for key in (
            'physical_electrode_noise_std_v', 'physical_noise_covariance_v2', 'noise_model', 'expected_electrodes')},
            report)
        return report
    monkeypatch.setattr(de, 'evaluate_grid_localization', localization)
    monkeypatch.setattr(de, 'scenario_tables', lambda root, scenario: ('scenario', 'nominal'))

    def scenario_fields(root, tables, points, data_, h, hb, candidate_ids):
        return h * 1.25, hb * .75, {'scenario_table': {'conductivity_scenario': 'skull_x2'}}
    monkeypatch.setattr(de, 'scenario_fields', scenario_fields)

    def head_space(root, head_id, points, data_, progress, spacing_mm):
        rows = [int(np.flatnonzero((data['candidate_xyz_mm'] == point).all(axis=1))[0]) for point in points]
        sources = SourceSet(head_id, data['source_xyz_mm'], data['generation_xyz_mm'],
                            data['source_area_weights'] * 1.5, data['generation_area_weights'])
        return (ForwardInput(sources, ElectrodeFields(fields[:64] * .5, data['reference_xyz_mm'] + 1., N),
                             ElectrodeFields(fields[rows] * .5, points + 1., N)),
                {'head_package': {'mapping': {'same_subject_as_ernie': False}}, 'scalp_node_table': {'table_id': 't'}})
    monkeypatch.setattr(de, 'head_space', head_space)
    gains = (np.arange(N) % 3 + 1) / 2., (np.arange(G) % 3 + 1) / 2.
    monkeypatch.setattr(data_prior, 'apply', lambda root, data_, value: (data['source_area_weights'] * gains[0],
                                                                       data['generation_area_weights'] * gains[1]))


def _cases() -> dict:
    """``{name: (what runs, the request)}``: ``'evaluate'`` runs the evaluation, ``'validate'`` the request's rules."""
    cases = {}
    for noise, model in NOISE.items():
        extra = {} if model is None else {'noise_model': model}
        for layout in LAYOUTS:
            cases[f'evaluate/{noise}/{layout}'] = ('evaluate', request(layout, **extra))
        if noise in ('iid', 'spatial_20', 'brain_background'):
            for layout in ('64', '16'):
                cases[f'perturb/{noise}/{layout}'] = ('evaluate', request(layout, 'perturb', **extra))
            cases[f'scenario/{noise}/64'] = ('evaluate', request('64', conductivity_scenario='skull_x2', **extra))
            cases[f'head/{noise}/16'] = ('evaluate', request('16', head_id='ixi002', **extra))
    cases['prior/64'] = ('evaluate', request('64', data_prior=PRIOR))
    # Refused by the rules of a request, each after the calls of before.
    for name, model in (('iid_written', {'kind': 'iid'}), ('null', None), ('length', {'kind': 'spatial', 'rho': 0.5,
                        'length_mm': 15}), ('unknown', {'kind': 'pink'}), ('text', 'spatial'),
                        ('fraction', {'kind': 'brain_background', 'fraction': 0.25})):
        cases[f'refused/{name}'] = ('validate', request('64', noise_model=model))
    return cases


CASES = _cases()


def record(monkeypatch, case: str) -> dict:
    """The record of ``case``: the calls, then what the evaluation gave (the members of the result and of its
    provenance, and the description it records) or the message it refused with."""
    how, raw = CASES[case]
    calls = Record()
    _stand_ins(monkeypatch, calls, _bank())
    outcome: dict = {}
    try:
        if how == 'validate':
            de.validate_request(raw)
            outcome['accepted'] = True
        else:
            result = de.evaluate(raw, root=ROOT)
            outcome = {'members': list(result), 'provenance': list(result['provenance']),
                       'noise_model': calls.value(result['provenance']['noise_model'])}
    except ValueError as error:
        outcome['refused'] = str(error)
    finally:
        monkeypatch.undo()
    return {'calls': calls.calls, **outcome}


def digest(recorded: dict) -> str:
    return hashlib.sha256(json.dumps(recorded, ensure_ascii=False, sort_keys=False).encode('utf-8')).hexdigest()


def summary(recorded: dict) -> tuple[str, str]:
    """``(the functions called, in order, the digest of the record)``, as ``EXPECTED`` holds them."""
    return ' '.join(call[0] for call in recorded['calls']), digest(recorded)


# The digest of ``core/metrics/noise_models.py`` as it was before plan 0006 (its file at f4d6af0, unchanged since
# 9ac5314).
NOISE_MODELS_SHA256 = 'fe5c31a964b70f8385a53dce02883449a89f3595eb814eb209c056dac2036b81'
# Recorded on f4d6af0, the base commit of plan 0006, slice 4, by ``record`` (the module's text).
EXPECTED: dict[str, tuple[str, str]] = {
    'evaluate/brain_background/16': (
        'normalize normalize field_kernel engine background_scale localization_covariance describe localization '
        'localization_covariance describe localization describe',
        '815b1c64064eb577af11fbc67cbb0a609b219e6623f875fdbe95dcad66034985'),
    'evaluate/brain_background/64': (
        'normalize normalize field_kernel engine background_scale localization_covariance describe localization '
        'localization_covariance describe localization describe',
        'a3bb9e6fed40a96baceb1ff0489d92e459a76a634b6134291ca28a7c89b85bc5'),
    'evaluate/brain_background/reference': (
        'normalize normalize field_kernel engine background_scale localization_covariance describe localization '
        'describe',
        '477ac7ea89ba371599dfd342e3da20fee7906df9402c5ce6f42b572fc19f85d5'),
    'evaluate/iid/16': (
        'normalize field_kernel engine localization_covariance describe localization localization_covariance '
        'describe localization describe',
        '30a7890fd3ee2ba715fd3b2da8e56d75e6504a3c54e52770931ebd2d792e767b'),
    'evaluate/iid/64': (
        'normalize field_kernel engine localization_covariance describe localization localization_covariance '
        'describe localization describe',
        '39da0734f2db055f62f3cfcc4e033adedb069eaf029c31ad87ec7afdf9110715'),
    'evaluate/iid/reference': (
        'normalize field_kernel engine localization_covariance describe localization describe',
        '4d4e5b1038fcd501c11d7dadd6cc34b2fec885889efdc3ac3961e0987293745e'),
    'evaluate/spatial_10/16': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'describe',
        '3b699e749667e1b966ff59c7b601ef0a72bf3dbbeba10f3eef65e136efc7995e'),
    'evaluate/spatial_10/64': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'describe',
        'ae2f0ecb2e1ed3f2ba377837283ea4fe95ff7637df98628ca81856b00a3f9ba0'),
    'evaluate/spatial_10/reference': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization describe',
        '4bc07174209e9bf9a2de9f7d116e71ac295acaff18c6d43377e718a0a5feee08'),
    'evaluate/spatial_20/16': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'describe',
        'e4a10d0664553ed7ae3e8e59d70c449ee0adc702d14d455860ac00758c9a7864'),
    'evaluate/spatial_20/64': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'describe',
        'ed9f2184294f06d8bc5030c35515babb9232643982af64712d087447050ce216'),
    'evaluate/spatial_20/reference': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization describe',
        '71746495b5873936507b4d2c62f8c4ebea1118719fb528b97c121e3fc769d4b4'),
    'evaluate/spatial_40/16': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'describe',
        'df965caca96481a4aebcf15958f92ce7ee2d09f1ae5c8832fe0f482487eb55be'),
    'evaluate/spatial_40/64': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'describe',
        'b3835aaa794f5a95abcffb85dd2b4cb6554cf951d9c060e88ccd54961fe55dd8'),
    'evaluate/spatial_40/reference': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization describe',
        'c33c9961f96be1d223615f7dc33430582a9011857baf7057861ff17f7793e2a7'),
    'head/brain_background/16': (
        'normalize normalize field_kernel engine background_scale localization_covariance describe localization '
        'localization_covariance describe localization describe',
        '632f1f6bb09b7331c0492159f8b363fdff6028028c266b3b8e81c343165143d7'),
    'head/iid/16': (
        'normalize field_kernel engine localization_covariance describe localization localization_covariance '
        'describe localization describe',
        'e0196665ccbd023707b26228e143647af3eef5b85da7acda6590995bc78fabd5'),
    'head/spatial_20/16': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'describe',
        '6d682e3e9043115525eebbb6a5ac3ab0baf5109f072d59d1682541ecf216af02'),
    'perturb/brain_background/16': (
        'normalize normalize field_kernel engine background_scale localization_covariance describe localization '
        'localization_covariance describe localization engine engine engine engine describe',
        '7826c89eb941da45375fe133cb7a1c9a92c11238b089dc39ae7f712430f51c9f'),
    'perturb/brain_background/64': (
        'normalize normalize field_kernel engine background_scale localization_covariance describe localization '
        'localization_covariance describe localization engine engine engine engine describe',
        '655306fc1369c88a0816f8caef5687c6e185cae44670dd1c56a7875fab5d5d61'),
    'perturb/iid/16': (
        'normalize field_kernel engine localization_covariance describe localization localization_covariance '
        'describe localization engine engine engine engine describe',
        '28e3e8336d0ee116e51687d3cabbec02001dabf00d9dc603aa20a346162fd482'),
    'perturb/iid/64': (
        'normalize field_kernel engine localization_covariance describe localization localization_covariance '
        'describe localization engine engine engine engine describe',
        'd85de0ad7bca2e1405164f165ccdde3c4252c27ba98f70c499f0794202539097'),
    'perturb/spatial_20/16': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'engine gaussian_cross spatial_correlation gaussian_cross spatial_correlation gaussian_cross '
        'spatial_correlation engine gaussian_cross spatial_correlation gaussian_cross spatial_correlation '
        'gaussian_cross spatial_correlation engine gaussian_cross spatial_correlation gaussian_cross '
        'spatial_correlation gaussian_cross spatial_correlation engine gaussian_cross spatial_correlation '
        'gaussian_cross spatial_correlation gaussian_cross spatial_correlation describe',
        'fc28ce6719b5b693e7ee7eb507b8b9bc44e337648d5e80b9efcc14973907c2a2'),
    'perturb/spatial_20/64': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'engine gaussian_cross spatial_correlation gaussian_cross spatial_correlation gaussian_cross '
        'spatial_correlation engine gaussian_cross spatial_correlation gaussian_cross spatial_correlation '
        'gaussian_cross spatial_correlation engine gaussian_cross spatial_correlation gaussian_cross '
        'spatial_correlation gaussian_cross spatial_correlation engine gaussian_cross spatial_correlation '
        'gaussian_cross spatial_correlation gaussian_cross spatial_correlation describe',
        'e302859679c0c276ef8f8edd53fcc98aa71a6985b13bfad085ab7c2f7f77ce05'),
    'prior/64': (
        'field_kernel engine gaussian_cross spatial_correlation localization_covariance describe localization '
        'gaussian_cross spatial_correlation localization_covariance describe localization describe',
        '3fd7f0ac668bc6d0df528f1ae3157371f66b34a6aa97754987600374466b68d2'),
    'refused/fraction': (
        'normalize',
        'c2ffe66c280a9e128368f5b51c16d4f39a8ad9e6d9c5d67eba56f3b69cfb6742'),
    'refused/iid_written': (
        'normalize',
        'c99f2205c49e01a2743e878c1944614acea5e216285a169f478718e4fc6e0db3'),
    'refused/length': (
        'normalize',
        '9023df9d1f099d05cc4918787704379f5e32714e771f69057dc7871fb3effb84'),
    'refused/null': (
        '',
        '70d8a5c04e92d88846fccef89aaf3f022e3af9b0bf6bb785fb2202c950f6b7a6'),
    'refused/text': (
        'normalize',
        '3a0fc71a00de09bd0d754bc0fe8c6e6688c01a6f41187d55a73ce99b800e0443'),
    'refused/unknown': (
        'normalize',
        '2393cfb1d5111fd1c77daf6f279d9c0070b8537dfaddad7d4f1aea20faf5bb59'),
    'scenario/brain_background/64': (
        'normalize normalize field_kernel engine background_scale localization_covariance describe localization '
        'localization_covariance describe localization engine localization_covariance describe localization '
        'localization_covariance describe localization describe',
        '09c17854101c009a204c0b1f2cddd84e244d16f6efdbdb5100b0639f1a629b03'),
    'scenario/iid/64': (
        'normalize field_kernel engine localization_covariance describe localization localization_covariance '
        'describe localization engine localization_covariance describe localization localization_covariance '
        'describe localization describe',
        '4b63ff5fcad2cecc0c240a551392fb3442431ecd644cb70d2a58ad4b10ac847b'),
    'scenario/spatial_20/64': (
        'normalize normalize field_kernel engine gaussian_cross spatial_correlation localization_covariance '
        'describe localization gaussian_cross spatial_correlation localization_covariance describe localization '
        'gaussian_cross spatial_correlation gaussian_cross spatial_correlation engine gaussian_cross '
        'spatial_correlation localization_covariance describe localization gaussian_cross spatial_correlation '
        'localization_covariance describe localization describe',
        '76e41b64c60cb13d63bca6deb4166bffa822bc2ecf155162621a0179e6fd9b41'),
}


@pytest.mark.parametrize('case', sorted(CASES))
def test_a_built_in_kind_makes_the_calls_of_before(monkeypatch, case):
    recorded = record(monkeypatch, case)
    assert 'extension_metrics' not in recorded.get('members', ())
    assert summary(recorded) == EXPECTED[case], json.dumps(recorded, ensure_ascii=False, indent=1)


def test_every_case_was_recorded_on_the_base_commit():
    assert set(EXPECTED) == set(CASES)


def test_the_cases_reach_each_call_of_the_built_in_paths():
    """The cases reach every function of ``noise_models`` that the evaluation calls, on each path that calls it: the
    canonical form in the rules of a request and again in the evaluation (once, in the evaluation, when the request
    has no model), the field kernel, the background scale of ``brain_background``, a covariance and a description
    per localization (one localization for the reference itself), and the correlations of offsets and of a
    conductivity scenario."""
    names = {name for case in EXPECTED.values() for name in case[0].split()}
    assert {'normalize', 'field_kernel', 'describe', 'background_scale', 'localization_covariance',
            'spatial_correlation', 'gaussian_cross', 'engine', 'localization'} <= names
    assert EXPECTED['evaluate/spatial_20/64'][0].split()[:3] == ['normalize', 'normalize', 'field_kernel']
    iid = EXPECTED['evaluate/iid/64'][0].split()
    assert iid[:2] == ['normalize', 'field_kernel'] and iid.count('localization') == 2
    assert EXPECTED['evaluate/iid/reference'][0].split().count('localization') == 1
    assert 'background_scale' in EXPECTED['evaluate/brain_background/16'][0].split()
    assert 'normalize' not in EXPECTED['prior/64'][0].split()  # a data prior brings its own noise structure
    assert 'spatial_correlation' in EXPECTED['perturb/spatial_20/16'][0].split()[-4:]


SHAPE = 'noise_model of kind "plugin" must be'
BOUNDS = 'a noise-model plugin applies to the evaluate action on Ernie alone'


class Plugins:
    """A stand-in of the plugins a worker is given (``adapters.extensions.running.Plugins``): its noise model records
    each covariance asked, and gives a fixed one."""

    def __init__(self, record: Record):
        self.record, self.finished = record, 0

    def noise(self, model):
        plugins = self

        class Noise:
            description = {'kind': 'plugin', 'id': model['id'], 'calibration': 'marginal',
                           'applies_to': ['localization']}

            def covariance(self, **scene):
                count = len(scene['xyz_mm'])
                covariance = np.eye(count) * scene['variance_v2']
                plugins.record.call('plugin.covariance', (), {'is_reference': scene['is_reference'],
                                                              'xyz_mm': scene['xyz_mm']}, covariance)
                return covariance
        self.record.call('plugin.noise', (model,), {}, None)
        return Noise()

    def finish(self):
        self.finished += 1
        return {'noise_models:example.exponential': {'describe': {}}}


@pytest.mark.parametrize('how', ['perturb', 'head', 'scenario', 'prior'])
def test_a_plugin_kind_outside_its_bounds_makes_no_call_into_noise_models_and_is_refused(monkeypatch, how):
    extra = {'perturb': {}, 'head': {'head_id': 'ixi002'}, 'scenario': {'conductivity_scenario': 'skull_x2'},
             'prior': {'data_prior': PRIOR}}[how]
    raw = request('16', 'perturb' if how == 'perturb' else 'evaluate', noise_model=PLUGIN, **extra)
    calls = Record()
    _stand_ins(monkeypatch, calls, _bank())
    for call in (lambda: de.validate_request(raw), lambda: de.evaluate(raw, root=ROOT, plugins=Plugins(calls))):
        with pytest.raises(ValueError) as refused:
            call()
        # The hook names no built-in kind and takes the plugin for none of them.
        assert not any(kind in str(refused.value) for kind in ('iid', 'spatial', 'brain_background'))
    assert calls.calls == []


@pytest.mark.parametrize('layout', ['16', 'reference'])
def test_a_plugin_kind_is_computed_by_its_plugins_without_a_call_into_noise_models(monkeypatch, layout):
    """Slice 7: no field kernel (the engine is given none: independent noise for the field scores), no background
    scale, a covariance of the plugin per localization (the reference first; one, at the reference, for the reference
    itself), its description in the localization and the record, and ``finish`` once, after the last call. Without
    ``plugins`` the request is refused before any call."""
    raw = request(layout, noise_model=PLUGIN)
    calls = Record()
    _stand_ins(monkeypatch, calls, _bank())
    assert de.validate_request(raw) == raw and calls.calls == []
    with pytest.raises(ValueError, match='worker that runs plugins'):
        de.evaluate(raw, root=ROOT)
    assert calls.calls == []
    plugins = Plugins(calls)
    result = de.evaluate(raw, root=ROOT, plugins=plugins)
    names = [call[0] for call in calls.calls]
    localizations = 1 if layout == 'reference' else 2
    assert names == ['plugin.noise', 'engine', *(['plugin.covariance', 'localization'] * localizations)]
    assert calls.calls[1][2] == [['kernel', None]]
    covariances = [call for call in calls.calls if call[0] == 'plugin.covariance']
    assert [dict(call[2])['is_reference'] for call in covariances] == [True, False][:localizations]
    description = {'kind': 'plugin', 'id': 'example.exponential', 'calibration': 'marginal',
                   'applies_to': ['localization']}
    assert all(dict(call[2])['noise_model'] == calls.value(description) for call in calls.calls
               if call[0] == 'localization')
    assert result['schema'] == 'design-evaluation/3' and plugins.finished == 1
    assert result['provenance']['noise_model'] == description
    assert list(result['provenance'])[-1] == 'extensions'


@pytest.mark.parametrize('model', [{'kind': 'plugin'}, {'kind': 'plugin', 'id': 'x.y', 'options': {}, 'z': 1},
                                   {'kind': 'plugin', 'id': 'X.y', 'options': {}},
                                   {'kind': 'plugin', 'id': 'x.y', 'options': {'a': [1]}},
                                   {'kind': 'plugin', 'id': 'x.y', 'options': {'a': float('nan')}}])
def test_the_hook_takes_every_plugin_kind_whatever_its_other_members(monkeypatch, model):
    calls = Record()
    _stand_ins(monkeypatch, calls, _bank())
    assert de.plugin_noise(PLUGIN) == de.request_noise_model(PLUGIN) == PLUGIN
    with pytest.raises(ValueError, match=SHAPE):
        de.request_noise_model(model)
    with pytest.raises(ValueError, match=SHAPE):
        de.plugin_noise(model)
    assert calls.calls == []


def test_the_dispatch_passes_a_built_in_kind_to_normalize_alone(monkeypatch):
    calls = Record()
    _stand_ins(monkeypatch, calls, _bank())
    for model in (*NOISE.values(), {'kind': 'iid'}):
        calls.calls.clear()
        returned = de.request_noise_model(model)
        assert [call[0] for call in calls.calls] == ['normalize']
        assert returned == (None if model in (None, {'kind': 'iid'}) else model)
    for wrong in ('plugin', ['plugin'], {'kind': ['plugin']}, {'kind': 'Plugin'}, {'id': 'x.y'}):
        calls.calls.clear()
        with pytest.raises(ValueError, match='noise_model'):
            de.request_noise_model(wrong)
        assert [call[0] for call in calls.calls] == ['normalize']  # not a plugin: refused by normalize, as before


def test_the_metrics_hook_adds_nothing_when_no_metric_is_selected():
    assert de.plugin_metrics(request('64')) is None
    assert de.plugin_metrics(request('16', noise_model=NOISE['spatial_20'])) is None
    # Since plan 0006, slice 8 the hook gives the selected metrics in their canonical shape, and refuses any other.
    selected = [{'id': 'x.y', 'options': {'a': 1}}, {'id': 'x.z', 'options': {}}]
    assert de.plugin_metrics({**request('64'), 'extension_metrics': selected}) == selected
    assert de.validate_request({**request('64'), 'extension_metrics': selected})['extension_metrics'] == selected
    for wrong in ([], None, selected[::-1], [selected[0]] * 2, [{'id': 'x.y'}], [{'id': 'X.y', 'options': {}}],
                  [{'id': 'x.y', 'options': {'a': float('nan')}}], [{'id': 'x.y', 'options': {'a': [1]}}],
                  [{'id': f'x.y{index}', 'options': {}} for index in range(de.PLUGIN_METRICS_LIMIT + 1)]):
        with pytest.raises(ValueError, match='extension_metrics'):
            de.plugin_metrics({**request('64'), 'extension_metrics': wrong})
        with pytest.raises(ValueError, match='extension_metrics'):
            de.validate_request({**request('64'), 'extension_metrics': wrong})
    with pytest.raises(ValueError, match='a metric plugin applies to the evaluate action on Ernie alone'):
        de.validate_request({**request('64'), 'extension_metrics': selected, 'head_id': 'ixi_002'})
    # Without the worker that runs plugins, a request that selects one is refused before anything is read.
    with pytest.raises(ValueError, match='a metric plugin is computed by the worker that runs plugins'):
        de.evaluate({**request('64'), 'extension_metrics': selected}, root='/nonexistent')


def test_noise_models_is_unchanged_by_the_dispatch():
    """``noise_models`` knows no plugin: the hook is the evaluation's. Slice 4 changes ``design_evaluation.py`` alone,
    and ``noise_models.py``, in six worker closures, stays byte for byte (plan 0006, rule 2), so the local radius
    search keeps its keys."""
    data = (ROOT / 'src/eeglayoutlab/core/metrics/noise_models.py').read_bytes()
    assert hashlib.sha256(data).hexdigest() == NOISE_MODELS_SHA256
    with pytest.raises(ValueError, match='kind must be iid, spatial or brain_background'):
        noise_models.normalize(PLUGIN)


if __name__ == '__main__':  # the records of this tree, to compare two trees of code
    patch = pytest.MonkeyPatch()
    print(json.dumps({case: record(patch, case) for case in sorted(CASES)}, ensure_ascii=False, indent=1))
