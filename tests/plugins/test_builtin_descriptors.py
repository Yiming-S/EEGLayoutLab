"""The built-ins described as plugins are (plan 0006, slice 4; ``eeglayoutlab.jobs.extensions``).

The descriptors restate tables the application keeps elsewhere, so each is held to its table:

- the noise presets to the command line's and the Python interface's (``cli/run.py``, ``api.py``), to the web app's
  (``webapp/contracts/scientific-options.mjs``: ids, values, labels and whether the search offers each, read from the
  file), to the labels of the result library and of the English catalog, and to ``noise_models.normalize``, which takes
  each value as it is and refuses the one the search leaves out;
- the scores to a result's (``schemas/study_options.NOMINAL_METRICS``) and to the Pareto objectives among them
  (``core/decision/eligibility.PARETO_OBJECTIVES`` and the mapping of ``webapp/lib/pareto.ts``);
- the formats' writers to ``layout_files.EXPORT_FORMATS`` and the readers' suffixes to the import page's file fields
  (``webapp/features/decision/coordinate-import-fields.tsx``).

Each declaration passes slice 2's checks once given an ``api`` and no capability, and its capabilities lie within
``BUILTIN_BOUNDS``. The module imports the standard library alone and is in no worker's closure.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import types

import pytest

from eeglayoutlab import api
from eeglayoutlab.adapters.extensions.options import BOUNDS, GROUPS, MEMBERS, check_declaration
from eeglayoutlab.cli import run as cli_run
from eeglayoutlab.core.decision.eligibility import PARETO_OBJECTIVES
from eeglayoutlab.core.metrics import noise_models
from eeglayoutlab.jobs import extensions
from eeglayoutlab.jobs.library import noise_model_label
from eeglayoutlab.layout_files import EXPORT_FORMATS
from eeglayoutlab.schemas.study_options import NOMINAL_METRICS

ROOT = Path(__file__).resolve().parents[2]
OPTIONS_MJS = ROOT / 'webapp/contracts/scientific-options.mjs'
IMPORT_FIELDS = ROOT / 'webapp/features/decision/coordinate-import-fields.tsx'
PARETO_TS = ROOT / 'webapp/lib/pareto.ts'
CATALOGS = sorted((ROOT / 'webapp/lib/i18n').glob('*.json'))
API = '>=1.0.0,<2.0.0'
NODE = shutil.which('node')
if NODE is None and os.environ.get('EEG_REQUIRE_SCHEMA_PARITY') == '1':
    raise RuntimeError('EEG_REQUIRE_SCHEMA_PARITY=1 but Node is not available')
needs_node = pytest.mark.skipif(NODE is None, reason='Node reads the web app\'s table')


def _plain(value):
    """A descriptor's value as JSON reads it: read-only mappings dictionaries, tuples lists."""
    if isinstance(value, types.MappingProxyType | dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [_plain(item) for item in value]
    return value


def _web_presets() -> list[dict]:
    """``NOISE_MODEL_PRESETS`` of the web app, as Node evaluates the module (``value: undefined`` read as null)."""
    script = ('const m = await import(process.argv[1]);'
              'process.stdout.write(JSON.stringify(m.NOISE_MODEL_PRESETS.map(p => ({...p, value: p.value ?? null}))));')
    out = subprocess.run([NODE, '--input-type=module', '-e', script, OPTIONS_MJS.as_uri()], check=True,
                         capture_output=True, text=True, cwd=ROOT).stdout
    return json.loads(out)


def _english() -> dict[str, set[str]]:
    """The English of each Chinese source text, over the web app's catalogs."""
    found: dict[str, set[str]] = {}
    for path in CATALOGS:
        for entry in json.loads(path.read_text(encoding='utf-8')).values():
            if isinstance(entry, dict) and isinstance(entry.get('source'), str) and isinstance(entry.get('en'), str):
                found.setdefault(entry['source'], set()).add(entry['en'])
    return found


def test_the_descriptors_are_read_only_and_named_once():
    assert [item['group'] for item in extensions.BUILTINS] == (
        ['noise_models'] * 5 + ['metrics'] + ['coordinate_formats'] * 7)
    assert len({(item['group'], item['name']) for item in extensions.BUILTINS}) == len(extensions.BUILTINS)
    assert extensions.GROUPS == GROUPS
    for item in extensions.BUILTINS:
        assert item['builtin'] is True and extensions.builtin(item['group'], item['name']) is item
        assert set(item['declaration']) == set(MEMBERS[item['group']]) - {'api'}
        assert set(item) == {'group', 'name', 'builtin', 'declaration', *(('value',) if item['group'] ==
                                                                          'noise_models' else ())}
        with pytest.raises(TypeError):
            item['declaration']['label']['en'] = 'x'  # type: ignore[index]
    assert [item['name'] for item in extensions.builtins('metrics')] == ['scores']
    with pytest.raises(ValueError):
        extensions.builtins('noise')
    with pytest.raises(KeyError):
        extensions.builtin('noise_models', 'scores')


def test_the_noise_presets_are_the_command_line_s_and_the_python_interface_s():
    assert list(extensions.NOISE_PRESETS) == list(cli_run._NOISE_PRESETS) == list(api._NOISE_PRESETS)
    assert _plain(dict(extensions.NOISE_PRESETS)) == cli_run._NOISE_PRESETS == api._NOISE_PRESETS
    # Each value as a request writes it, members in its order (the key of a request is its text).
    for name, value in extensions.NOISE_PRESETS.items():
        assert json.dumps(_plain(value)) == json.dumps(cli_run._NOISE_PRESETS[name])


@needs_node
def test_the_noise_presets_are_the_web_app_s():
    web = _web_presets()
    noise = extensions.builtins('noise_models')
    assert [item['id'] for item in web] == [item['name'] for item in noise]
    for item, descriptor in zip(web, noise):
        assert item['value'] == _plain(descriptor['value'])
        assert item['label'] == descriptor['declaration']['label']['zh-CN']
        assert item['search'] == ('search' in descriptor['declaration']['capabilities']['actions'])


def test_the_web_app_s_table_holds_the_labels_as_written():
    """Without Node, the module's text still holds each label (the spatial ones as its template writes them)."""
    text = OPTIONS_MJS.read_text(encoding='utf-8')
    assert re.search(r"SPATIAL_NOISE_LENGTHS_MM = \[10, 20, 40\];", text)
    for descriptor in extensions.builtins('noise_models'):
        label = descriptor['declaration']['label']['zh-CN']
        if descriptor['name'].startswith('spatial_'):
            label = label.replace(f"L={descriptor['value']['length_mm']} mm", 'L=${length} mm')
        assert label in text


def test_the_noise_labels_are_the_library_s_and_the_catalog_s():
    english = _english()
    for descriptor in extensions.builtins('noise_models'):
        label = descriptor['declaration']['label']
        value = descriptor['value']
        assert noise_model_label({} if value is None else _plain(value)) == label['zh-CN']
        assert english[label['zh-CN']] == {label['en']}


def test_each_noise_value_is_canonical_and_the_search_refuses_brain_background():
    for descriptor in extensions.builtins('noise_models'):
        value = None if descriptor['value'] is None else _plain(descriptor['value'])
        assert noise_models.normalize(value) == value
        if 'search' in descriptor['declaration']['capabilities']['actions']:
            assert noise_models.normalize(value, allow_brain_background=False) == value
        else:
            with pytest.raises(ValueError):
                noise_models.normalize(value, allow_brain_background=False)
    calibration = {item['name']: item['declaration']['calibration'] for item in extensions.builtins('noise_models')}
    assert calibration == {'iid': 'marginal', 'spatial_10': 'marginal', 'spatial_20': 'marginal',
                           'spatial_40': 'marginal', 'brain_background': 'contrast_power'}


def _pareto_mapping() -> dict[str, str]:
    """The Pareto objective of each score, as ``webapp/lib/pareto.ts`` reads a result's ``metrics``."""
    text = PARETO_TS.read_text(encoding='utf-8')
    return dict(re.findall(r'(\w+): m\?\.(\w+) \?\? null', text))


def test_the_scores_are_a_result_s_and_the_pareto_objectives_among_them():
    outputs = extensions.SCORES['declaration']['outputs']
    assert set(outputs) == set(NOMINAL_METRICS)
    mapping = _pareto_mapping()
    assert mapping == {'field': 'field_relative', 'sensitivity': 'sensitivity_tail',
                       'localization': 'localization_relative', 'p90': 'p90_mm'}
    for objective in PARETO_OBJECTIVES:
        if objective['id'] in mapping:
            output = outputs[mapping[objective['id']]]
            assert (output['label']['zh-CN'], output['unit'], output['direction']) == (
                objective['label'], objective['unit'], objective['direction'])
    # standard64's own values are shown and never ranked.
    assert {name for name, output in outputs.items() if output['direction'] == 'none'} == {
        name for name in NOMINAL_METRICS if name.startswith('reference_')}
    english = _english()
    for output in outputs.values():
        label = output['label']
        if label['zh-CN'] in english:
            assert label['en'] in english[label['zh-CN']]
    assert sum(output['label']['zh-CN'] in english for output in outputs.values()) >= 7


def test_the_writers_are_the_export_formats_and_the_readers_the_import_page_s():
    formats = extensions.builtins('coordinate_formats')
    assert tuple(item['name'] for item in formats if item['declaration']['write']) == EXPORT_FORMATS
    accepts = re.findall(r'accept="([^"]+)"', IMPORT_FIELDS.read_text(encoding='utf-8'))
    pages = {frozenset(accept.split(',')) for accept in accepts}
    readers = [frozenset(item['declaration']['suffixes']) for item in formats if item['declaration']['read']]
    # The page reads an .elc (MNE) and an .sfp (EEGLAB) through one field.
    merged = {suffixes for suffixes in readers if not suffixes <= {'.elc', '.sfp'}}
    merged.add(frozenset().union(*(suffixes for suffixes in readers if suffixes <= {'.elc', '.sfp'})))
    assert merged == pages and len(accepts) == len(pages)
    for item in formats:
        assert item['declaration']['capabilities'] == {}
        assert list(item['declaration']['suffixes']) == sorted(item['declaration']['suffixes'])


def test_each_declaration_passes_the_checks_of_a_plugin_s_with_an_api():
    for item in extensions.BUILTINS:
        document = {**_plain(item['declaration']), 'api': API, 'capabilities': {}}
        checked = check_declaration(item['group'], f"builtin.{item['name']}", document)
        assert checked.options == ()
        # A built-in's declaration is in the order and the form of a checked one.
        normal = _plain(checked.document)
        assert {key: value for key, value in normal.items() if key not in ('api', 'capabilities')} == {
            key: value for key, value in _plain(item['declaration']).items() if key != 'capabilities'}
        assert [key for key in _plain(item['declaration'])] == sorted(_plain(item['declaration']))


def test_the_capabilities_lie_within_the_built_in_bounds_and_widen_a_plugin_s():
    bounds = extensions.BUILTIN_BOUNDS
    for item in extensions.BUILTINS:
        capabilities = item['declaration']['capabilities']
        if item['group'] == 'coordinate_formats':
            assert capabilities == {} and BOUNDS[item['group']] == {}
            continue
        assert set(capabilities['actions']) <= set(bounds['actions']) and capabilities['actions']
        assert list(capabilities['actions']) == [action for action in bounds['actions']
                                                 if action in capabilities['actions']]
        assert set(capabilities['heads']) <= set(bounds['heads'])
        assert _plain(capabilities['electrodes']) == _plain(bounds['electrodes'])
    for member in ('actions', 'heads'):
        assert set(BOUNDS['noise_models'][member]) < set(bounds[member])
    assert _plain(BOUNDS['noise_models']['electrodes']) == _plain(bounds['electrodes'])


def test_the_module_imports_no_module_a_worker_runs_and_no_worker_reads_it():
    """The descriptors stand on the standard library; since slice 5 the module also starts the probe of plugins and
    keeps its catalog (the standard library, the service's JSON, the check of declarations, ``jobs.launch``, and the
    data directory and the probe's code digests, read in functions), and imports none of the modules the probe runs.
    The review of slice 7 adds the interface of plugins itself (``from .. import plugins``, whose digest the module
    reads once) and the reader of the workers' manifest (``workers.closure``, as ``jobs.identity`` reads it), which no
    worker runs, for ``interface_skew``."""
    source = (ROOT / 'src/eeglayoutlab/jobs/extensions.py').read_text(encoding='utf-8')
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split('.')[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add('.' * node.level + (node.module or ''))
    standard = {name for name in imported if not name.startswith('.')}
    assert standard <= set(sys.stdlib_module_names) | {'__future__'}
    assert imported - standard == {'..adapters.extensions', '..schemas', '.', '..data.store', '.identity',
                                   '..plugins', '..', '..workers'}
    assert 'from .. import plugins\n' in source and 'from ..workers import closure as worker_closure\n' in source
    closures = json.loads((ROOT / 'src/eeglayoutlab/workers/closures.json').read_text(encoding='utf-8'))
    assert 'eeglayoutlab.jobs.extensions' not in json.dumps(closures)
