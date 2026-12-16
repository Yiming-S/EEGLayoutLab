"""The synthetic plugin records of ``contracts/fixtures/plugin-records`` (plan 0006, slice 6), and their writer.

Each fixture is the ``cache.json`` of a saved coordinate evaluation whose request selects plugins, as the design
worker of slices 7 and 8 will write it (``contracts/api-formats.md``, "Plugin records"): ``noise.json`` a noise
plugin, ``metrics.json`` two metric plugins, ``both.json`` the noise plugin and both metrics. No plugin is installed
anywhere: the entries, declarations and descriptions are written here, with the host's own code of plugins
(``adapters.extensions.identity`` for the entries and their digests, ``adapters.extensions.options`` for the
declarations and the canonical options, ``schemas.design_evaluation`` for the rest of the request), so the digests
and every check of the readers hold. The scores are synthetic and consistent: a noise plugin changes the
localization scores only, the field scores are those of independent noise.

Two releases' fixtures are kept (plan 0007, Q13): 0.5's, whose plugins declared ``>=0.1.0,<0.2.0``, byte for byte
in ``plugin-records``, read at 1.0.0 as stored records (their range not checked against the running interface); and
1.0's, whose plugins declare ``>=1.0.0,<2.0.0``, in ``plugin-records/1.0``. They differ only where the range is: the
declarations, their digests in the entries, and so the keys.

``python tests/service/plugin_records_support.py --write`` writes the fixtures; ``--check`` (and
``tests/service/test_plugin_records.py``) compares them with what this module builds.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Any, Optional

from eeglayoutlab.adapters.extensions import identity as plugin_identity, options as plugin_options
from eeglayoutlab.jobs.identity import request_key
from eeglayoutlab.schemas import jsjson
from eeglayoutlab.schemas.design_evaluation import normalize_design_request

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / 'contracts/fixtures/plugin-records'
NAMES = ('noise', 'metrics', 'both')
# {release: (the range its plugins declare, the directory of its fixtures)}; 0.5's are the module's DECLARATIONS.
RELEASES = {'0.5': ('>=0.1.0,<0.2.0', FIXTURES), '1.0': ('>=1.0.0,<2.0.0', FIXTURES / '1.0')}
CURRENT = '1.0'
NOISE = 'example.exponential'
COVERAGE = 'example.coverage'
SYMMETRY = 'example.symmetry'
FINISHED_AT = {'noise': '2026-12-14T09:00:00.000Z', 'metrics': '2026-12-14T09:05:00.000Z',
               'both': '2026-12-14T09:10:00.000Z'}
GRID = [[(i % 8) * 6.0, (i // 8) * 6.0, 0.0] for i in range(64)]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _texts(en: str, zh: str) -> dict:
    return {'en': en, 'zh-CN': zh}


DECLARATIONS = {
    NOISE: ('noise_models', {
        'api': '>=0.1.0,<0.2.0',
        'label': _texts('Exponential noise', '指数相关噪声'),
        'description': _texts('Electrode noise correlated by distance:\nσ²((1 − ρ)I + ρ exp(−d/L)).',
                              '按电极距离相关的噪声。'),
        'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': {
            'length_mm': {'type': 'number', 'minimum': 1, 'maximum': 100, 'x-decimals': 1, 'x-unit': 'mm',
                          'default': 20, 'x-label': _texts('Correlation length', '相关长度')},
            'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.95, 'x-decimals': 2, 'default': 0.5,
                    'x-label': _texts('Correlated fraction', '相关比例')}}},
        'capabilities': {},
        'calibration': 'marginal',
    }),
    COVERAGE: ('metrics', {
        'api': '>=0.1.0,<0.2.0',
        'label': _texts('Scalp coverage', '头皮覆盖'),
        'description': _texts('The scalp area the evaluated electrodes cover, and the largest gap between them.',
                              '已评价电极覆盖的头皮面积及最大间隙。'),
        'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': {
            'margin_mm': {'type': 'integer', 'minimum': 0, 'maximum': 20, 'x-unit': 'mm', 'default': 5,
                          'x-label': _texts('Margin', '边距')}}},
        'capabilities': {'electrodes': {'minimum': 16, 'maximum': 64}},
        'outputs': {
            'area_cm2': {'label': _texts('Covered area', '覆盖面积'), 'unit': 'cm²', 'direction': 'max'},
            'gap_mm': {'label': _texts('Largest gap', '最大间隙'), 'unit': 'mm', 'direction': 'min'}},
    }),
    SYMMETRY: ('metrics', {
        'api': '>=0.1.0,<0.2.0',
        'label': _texts('Hemispheric symmetry', '半球对称性'),
        'description': _texts('How symmetric the evaluated layout is about a plane of the head.',
                              '已评价布局相对头部平面的对称程度。'),
        'option_schema': {'type': 'object', 'additionalProperties': False, 'properties': {
            'axis': {'type': 'string', 'enum': ['sagittal', 'coronal'], 'default': 'sagittal',
                     'x-label': _texts('Plane', '平面'),
                     'x-enum-labels': {'sagittal': _texts('Sagittal', '矢状面'),
                                       'coronal': _texts('Coronal', '冠状面')}},
            'weighted': {'type': 'boolean', 'default': False, 'x-label': _texts('Weighted by field', '按场加权')}}},
        'capabilities': {},
        'outputs': {'index': {'label': _texts('Symmetry index', '对称指数'), 'unit': '', 'direction': 'none'}},
    }),
}

# The installed distributions the entries name: their modules and resources (``{name: text}``, hashed), and the
# distributions they depend on.
ENTRIES = {
    NOISE: ('example-noise', '0.1.0', 'example_noise.exponential:Exponential',
            {'example_noise': '"""Example noise."""', 'example_noise.exponential': 'class Exponential: ...'}, {}, {}),
    COVERAGE: ('example-metrics', '0.2.1', 'example_metrics.coverage:Coverage',
               {'example_metrics': '"""Example metrics."""', 'example_metrics.coverage': 'class Coverage: ...'},
               {'example-metrics/example_metrics/data/weights.json': '{"weights": [1, 2, 3]}'},
               {'scipy': '1.14.1 cp312-cp312-macosx_14_0_arm64'}),
    SYMMETRY: ('example-metrics', '0.2.1', 'example_metrics.symmetry:Symmetry',
               {'example_metrics': '"""Example metrics."""', 'example_metrics.symmetry': 'class Symmetry: ...'},
               {}, {}),
}

DESCRIBE = {
    NOISE: {'form': 'exponential', 'formula': 'sigma^2 ((1 - rho) I + rho exp(-d / L))'},
    COVERAGE: {'method': 'convex hull of the evaluated electrodes on the scalp'},
    SYMMETRY: {'method': 'mirrored nearest-neighbour distance'},
}

# Per fixture: the design's name, the noise plugin's options as submitted (or none), and each metric's.
SELECTIONS = {
    'noise': ('Plugin noise fixture', {'length_mm': 30}, None),
    'metrics': ('Plugin metrics fixture', None, {COVERAGE: {}, SYMMETRY: {'axis': 'sagittal'}}),
    'both': ('Plugin noise and metrics fixture', {'length_mm': 10, 'rho': 0.25},
             {SYMMETRY: {'axis': 'coronal', 'weighted': True}, COVERAGE: {'margin_mm': 10}}),
}
VALUES = {
    'metrics': {COVERAGE: {'area_cm2': 118.75, 'gap_mm': 9.25}, SYMMETRY: {'index': 0.875}},
    'both': {COVERAGE: {'area_cm2': 121.5, 'gap_mm': 8.5}, SYMMETRY: {'index': None}},
}


def document(name: str, release: str = '0.5') -> dict:
    """The plugin's declaration document as the plugins of ``release`` declared it."""
    return {**DECLARATIONS[name][1], 'api': RELEASES[release][0]}


def declaration(name: str, release: str = '0.5') -> plugin_options.Declaration:
    """The checked declaration: an earlier release's as a stored record's is read (plan 0007, Q13)."""
    return plugin_options.check_declaration(group_of(name), name, document(name, release), stored=release != CURRENT)


def entry(name: str, release: str = '0.5') -> dict:
    """The plugin's identity entry: what its files would give (``identity.resolved``), and the digest of its raw
    declaration document as the probe would read it from the class (``identity.declaration_sha256``, the review of
    slice 7)."""
    distribution, version, target, modules, resources, depends = ENTRIES[name]
    resolved = plugin_identity.resolved(distribution, version, target,
                                        {key: sha(text) for key, text in modules.items()},
                                        {key: sha(text) for key, text in resources.items()}, depends)
    return plugin_identity.entry(resolved, plugin_identity.declaration_sha256(document(name, release)))


def stored_entry(name: str, release: str = '0.5') -> dict:
    """The plugin's member of ``provenance.extensions``: ``{entry, code_sha256, identity_sha256, declaration,
    describe}``."""
    value = entry(name, release)
    return {'entry': value, 'code_sha256': plugin_identity.code_sha256(value),
            'identity_sha256': plugin_identity.identity_sha256(value),
            'declaration': jsjson.parse(declaration(name, release).text), 'describe': DESCRIBE[name]}


def canonical(name: str, given: dict) -> dict:
    """The canonical options: the range does not enter them, so they are the same in every release."""
    return dict(plugin_options.canonical_options(declaration(name, CURRENT), given))


def request(fixture: str) -> dict:
    """The canonical request: the schema's form of the rest, then the plugin parts in their places."""
    title, noise, metrics = SELECTIONS[fixture]
    design = {'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm', 'unit': 'mm', 'name': title,
              'xyz_mm': GRID, 'region_indices': [int(i >= 32) for i in range(64)]}
    value = normalize_design_request({'action': 'evaluate', 'design': design, 'radius_mm': 6, 'seed': 42})
    if noise is not None:
        value['noise_model'] = {'kind': 'plugin', 'id': NOISE, 'options': canonical(NOISE, noise)}
    if metrics is not None:
        value['extension_metrics'] = [{'id': name, 'options': canonical(name, metrics[name])}
                                      for name in sorted(metrics)]
    return value


def selected(fixture: str) -> list[str]:
    _, noise, metrics = SELECTIONS[fixture]
    return ([NOISE] if noise is not None else []) + sorted(metrics or ())


def group_of(name: str) -> str:
    return DECLARATIONS[name][0]


def identity(fixture: str, release: str = '0.5') -> dict:
    code = {'eeglayoutlab/workflows/design_evaluation.py': sha('design evaluation'),
            'eeglayoutlab/core/metrics/noise_models.py': sha('noise models')}
    return {'schema': 'design-evaluation-cache/3', 'code': code,
            'data': {'data/external/bank.npz': sha('bank'), 'data/external/candidates.npz': sha('candidates')},
            'threads': 1, 'runtime': {'python': '3.12.8', 'numpy': '2.1.3'},
            'extensions': plugin_identity.extensions({plugin_identity.key(group_of(name), name): entry(name, release)
                                                      for name in selected(fixture)})}


def result(fixture: str, value: Optional[dict] = None, release: str = '0.5') -> dict:
    value = request(fixture) if value is None else value
    noise = SELECTIONS[fixture][1] is not None
    # A noise plugin changes the localization scores only (design 0006, section 1).
    localization = {'localization_relative': 0.45, 'median_mm': 11, 'p90_mm': 22} if noise else \
        {'localization_relative': 0.5, 'median_mm': 10, 'p90_mm': 20}
    nominal = {'field_relative': 0.9 / 0.99, 'field_absolute': 0.9, 'reference_field_absolute': 0.99,
               'sensitivity_tail': 0.4, 'localization_relative': localization['localization_relative'],
               'median_mm': localization['median_mm'], 'p90_mm': localization['p90_mm'],
               'reference_median_mm': 9, 'reference_p90_mm': 18}
    code = identity(fixture)['code']
    described = ({'kind': 'plugin', 'id': NOISE, 'calibration': DECLARATIONS[NOISE][1]['calibration'],
                  'applies_to': ['localization']} if noise else 'iid_equal_variance')
    provenance = {'head_count': 1, 'bank_sha256': sha('bank'), 'candidate_count': 64, 'noise_repetitions': 16,
                  'noise_model': described, 'seed': 42,
                  'code_sha256': jsjson.sha256_hex({name: code[name] for name in sorted(code)}),
                  'extensions': {plugin_identity.key(group_of(name), name): stored_entry(name, release)
                                 for name in sorted(selected(fixture), key=lambda name: group_of(name) + ':' + name)}}
    built: dict[str, Any] = {
        'schema': 'design-evaluation/3', 'status': 'completed', 'request': value, 'forward_mode': 'direct_fem',
        'nominal': nominal, 'projection_max_mm': 1, 'evaluated_xyz_mm': [[x, y, 1] for x, y, _ in GRID],
        'trials': [], 'provenance': provenance,
    }
    if fixture in VALUES:
        built['extension_metrics'] = {name: VALUES[fixture][name] for name in sorted(VALUES[fixture])}
    built['native_qa'] = {'forward': 'synthetic fixture: no field was computed'}
    built['elapsed_seconds'] = 1.5
    return built


def cache(fixture: str, release: str = '0.5') -> dict:
    """The fixture's ``cache.json``, as the design jobs write one: ``{key, identity, result, result_sha256,
    finished_at}``."""
    value = request(fixture)
    ident = identity(fixture, release)
    built = result(fixture, value, release)
    return {'key': request_key(value, ident), 'identity': ident, 'result': built,
            'result_sha256': jsjson.sha256_hex(built), 'finished_at': FINISHED_AT[fixture]}


def text(fixture: str, release: str = '0.5') -> str:
    """The fixture's bytes: ``JSON.stringify``, as the design jobs write a record (``records.json_bytes``)."""
    return jsjson.stringify(cache(fixture, release))


def path_of(fixture: str, release: str = '0.5') -> Path:
    return RELEASES[release][1] / f'{fixture}.json'


def read(fixture: str, release: str = '0.5') -> str:
    return path_of(fixture, release).read_text(encoding='utf-8')


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--write', action='store_true', help='write the fixtures')
    action.add_argument('--check', action='store_true', help='compare the fixtures with what this module builds')
    args = parser.parse_args(argv)
    stale = []
    for release in RELEASES:
        for fixture in NAMES:
            path = path_of(fixture, release)
            if args.write:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text(fixture, release), encoding='utf-8')
            elif not path.is_file() or path.read_text(encoding='utf-8') != text(fixture, release):
                stale.append(str(path.relative_to(FIXTURES)))
    if stale:
        print('stale fixtures: ' + ', '.join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
