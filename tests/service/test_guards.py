"""Guards for key equality (plan B21, B7).

- B21: the service never writes hashed or stored JSON with Python's ``json`` (``1.0``, ``1e-07``, insertion-order
  integer keys, ``ensure_ascii``), so ``eeglayoutlab.jobs`` and ``eeglayoutlab.server`` do not import it.
- B7: key strings are built with ``nodepath``, never ``os.path``.

The guard of plan B11 left with the hand-kept code lists (phase 4 plan, slice 5): ``identity_inputs.json`` recorded
the SHA-256 of every file those lists hashed into a request key, so that no identity input changed by accident. The
code of an identity is now the import closure of its worker, which ``src/eeglayoutlab/workers/closures.json`` records
and ``tests/test_worker_closure.py`` compares with the sources: a change of what a key hashes is a change of that
manifest, and a change of a module's bytes is a change of the keys of the workers whose closure holds it.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / 'src/eeglayoutlab'
# The OpenAPI document is a pretty-printed contract file (contracts/generated/openapi.json), never hashed into a
# key or stored as a record; JSON.stringify cannot indent it, so it keeps json.dumps.
# jobs/library_index.py: a private cache of Python values read back as they were (integers stay integers), never
# hashed and never compared with Node.
# core/metrics/prototype_localization.py, core/metrics/layout_search_metrics.py: science that came from compact_eeg
# (phase 4, slice 6), whose JSON is its own (the text a localization noise stream's seed is derived from, the output
# of a benchmark command), in the science's own spelling and never compared with Node.
# core/models/data_prior.py: the calculation of the data prior, split from workflows/data_prior.py in slice 7: the
# identifier of a prior is a digest of its canonical form as the science's own JSON (``prior_id``), as it was in
# the module it left.
# forward/bank.py, forward/layout_fields.py: the bank and the forward fields of a layout, split from
# workflows/design_evaluation.py in slice 7: they read the science's own files (the bank's pointer and report, the
# sidecar's manifest, the run manifest of the bank), as they did in the module they left.
# The modules that came whole from compact_eeg in slice 7: the workers' readers and writers of the science's own files
# (manifests, stage records, worker messages, results), which this guard never read before the move and whose bodies
# the move left alone (phase 4 plan, slice 7, decision 8).
SCIENCE_JSON = {
    'adapters/artifacts.py', 'adapters/code_identity.py', 'adapters/runtime_identity.py', 'adapters/formats/eeg_recording.py', 'adapters/protocol.py',
    'adapters/source_roi.py', 'forward/head_model.py', 'forward/head_package.py',
    'forward/reception_forward_provider.py', 'forward/scalp_node_table.py', 'forward/shared_native_forward.py',
    'forward/surface_admissibility.py', 'workflows/data_prior.py', 'workflows/design_evaluation.py',
    'workflows/electrode_editor.py', 'workflows/local_radius_compute.py', 'workflows/personal_head.py',
    'workflows/radius_capacity.py', 'workflows/radius_search.py', 'workflows/source_reception.py',
}
JSON_ALLOWED = {'server/openapi.py', 'jobs/library_index.py', 'core/metrics/prototype_localization.py',
                'core/metrics/layout_search_metrics.py', 'core/models/data_prior.py', 'forward/bank.py',
                'forward/layout_fields.py', *SCIENCE_JSON}


def _imports_json(tree: ast.AST) -> list[int]:
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name == 'json' or alias.name.startswith('json.') for alias in node.names):
            lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module and (
                node.module == 'json' or node.module.startswith('json.')):
            lines.append(node.lineno)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == '__import__' and node.args \
                and isinstance(node.args[0], ast.Constant) and str(node.args[0].value).split('.')[0] == 'json':
            lines.append(node.lineno)
    return lines


def test_service_code_does_not_import_python_json():
    offenders = {}
    for directory in ('jobs', 'server', 'core', 'figures', 'cli', 'adapters', 'workflows', 'compat', 'forward'):
        for path in sorted((PACKAGE / directory).rglob('*.py')):
            relative = path.relative_to(PACKAGE).as_posix()
            lines = _imports_json(ast.parse(path.read_text(encoding='utf-8'), str(path)))
            if lines and relative not in JSON_ALLOWED:
                offenders[relative] = lines
    assert offenders == {}, 'use eeglayoutlab.schemas.jsjson for hashed or stored JSON'
    assert all((PACKAGE / path).is_file() for path in JSON_ALLOWED)  # an allowance whose module is gone is taken off
    assert (PACKAGE / 'jobs/identity.py').is_file()


def test_the_json_guard_sees_every_import_form():
    for source in ('import json', 'import json.decoder', 'from json import dumps', 'from json.decoder import scanstring',
                   'import os, json as j', 'x = __import__("json")'):
        assert _imports_json(ast.parse(source)), source
    for source in ('from . import jsjson', 'from ..schemas import jsjson', 'import jsonschema', 'from .json import x'):
        assert not _imports_json(ast.parse(source)), source


def test_key_strings_are_not_built_with_os_path():
    # The identity module builds every key string; os.path, posixpath and pathlib spell paths differently from Node.
    banned = ('os.path', 'posixpath', 'pathlib')
    lines = []
    for node in ast.walk(ast.parse((PACKAGE / 'jobs/identity.py').read_text(encoding='utf-8'))):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and f'{node.value.id}.{node.attr}' in banned:
            lines.append(node.lineno)
        elif isinstance(node, ast.Import) and any(alias.name in banned for alias in node.names):
            lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and (node.module in banned or node.module == 'os' and
                                                   any(alias.name == 'path' for alias in node.names)):
            lines.append(node.lineno)
    assert lines == []
