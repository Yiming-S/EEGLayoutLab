"""Shared setup for the schema parity tests (tests/schema_parity/README.md).

The corpus has two parts. What the Node host's request normalizers answer is read from the recording
``tests/schema_parity/formats.json.gz`` (``record_formats.py``; phase 4 plan, slice 1). The reference corpora of V8
and the Node runtime are generated once per test session by ``tests/schema_parity/generate.mjs --reference``,
which loads nothing of the host.

Without Pydantic, FastAPI or Node the parity tests are skipped, so the native runtime suite runs unchanged.
With ``EEG_REQUIRE_SCHEMA_PARITY=1`` (set in CI) a missing dependency is an error instead.
"""
from __future__ import annotations

import base64
import gzip
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = os.environ.get('EEG_REQUIRE_SCHEMA_PARITY') == '1'


def require(module: str) -> ModuleType:
    """Import a dependency of the parity tests, or skip the module (an error when parity is required)."""
    if REQUIRED:
        return importlib.import_module(module)
    return pytest.importorskip(module)


FORMATS_PATH = ROOT / 'tests/schema_parity/formats.json.gz'


def _node_corpus() -> dict[str, Any] | None:
    # Without the service extra every consumer of the corpus skips, so it is not generated: a failure of the
    # generator must not stop the native runtime suite, which has no Pydantic.
    if not REQUIRED and importlib.util.find_spec('pydantic') is None:
        return None
    if shutil.which('node') is None:
        if REQUIRED:
            raise RuntimeError('EEG_REQUIRE_SCHEMA_PARITY=1 but Node is not on PATH')
        return None
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'corpus.json'
        subprocess.run(['node', str(ROOT / 'tests/schema_parity/generate.mjs'), '--reference', str(path)], check=True,
                       cwd=ROOT)
        reference = json.loads(path.read_text(encoding='utf-8'))
    # The host's outcomes come from the recording; ``node`` stays the version of the Node that runs the tests.
    recorded = json.loads(gzip.decompress(FORMATS_PATH.read_bytes()).decode('utf-8'))
    return {'node': reference.pop('node'), 'formats': recorded['formats'], 'formats_node': recorded['node'],
            **reference}


DIVERGENCES_PATH = ROOT / 'tests/schema_parity/divergences.json'
DIVERGENCES_SCHEMA = 'eeglayoutlab-parity-divergences/1'


def load_divergences(path: Path = DIVERGENCES_PATH) -> dict[tuple[str, str], dict[str, Any]]:
    """The deliberate departures from Node (plan 0005, decision K2), keyed by (format, variant name).

    Each entry names a corpus variant, the slice that introduced it and why, Node's outcome (``node``: parsed,
    accepted, and the SHA-256 of the canonical text or null) and Python's (``python``: parsed, accepted, and the
    canonical text or null). Raises ``ValueError`` when the file is malformed."""
    document = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(document, dict) or document.get('schema') != DIVERGENCES_SCHEMA:
        raise ValueError(f'{path.name}: schema must be {DIVERGENCES_SCHEMA!r}')
    entries = document.get('divergences')
    if not isinstance(entries, list):
        raise ValueError(f'{path.name}: divergences must be a list')
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for index, entry in enumerate(entries):
        where = f'{path.name}: divergences[{index}]'
        if not isinstance(entry, dict) or set(entry) != {'format', 'variant', 'slice', 'reason', 'node', 'python'}:
            raise ValueError(f'{where} needs exactly format, variant, slice, reason, node and python')
        if not all(isinstance(entry[key], str) and entry[key] for key in ('format', 'variant', 'reason')):
            raise ValueError(f'{where}: format, variant and reason must be non-empty strings')
        if not isinstance(entry['slice'], int) or isinstance(entry['slice'], bool) or entry['slice'] < 0:
            raise ValueError(f'{where}: slice must be a plan 0005 slice number')
        for side, text_key in (('node', 'canonical_sha256'), ('python', 'canonical')):
            outcome = entry[side]
            if not isinstance(outcome, dict) or set(outcome) != {'parsed', 'accepted', text_key}:
                raise ValueError(f'{where}.{side} needs exactly parsed, accepted and {text_key}')
            if not isinstance(outcome['parsed'], bool) or not isinstance(outcome['accepted'], bool):
                raise ValueError(f'{where}.{side}: parsed and accepted must be booleans')
            if outcome['accepted'] != isinstance(outcome[text_key], str) or (outcome['accepted'] and not outcome['parsed']):
                raise ValueError(f'{where}.{side}: {text_key} is a string exactly when the variant is accepted')
        if (entry['node']['parsed'], entry['node']['accepted']) == (entry['python']['parsed'], entry['python']['accepted']) \
                and entry['node']['canonical_sha256'] == _sha256(entry['python']['canonical']):
            raise ValueError(f'{where}: Node and Python outcomes are the same, so this is not a divergence')
        key = (entry['format'], entry['variant'])
        if key in out:
            raise ValueError(f'{where}: {key} is listed twice')
        out[key] = entry
    return out


def _sha256(text: str | None) -> str | None:
    import hashlib

    return None if text is None else hashlib.sha256(text.encode('utf-8')).hexdigest()


CORPUS = _node_corpus()
DIVERGENCES = load_divergences()


def is_divergent(format_name: str, variant: dict[str, Any]) -> bool:
    """True for a variant the Python service answers differently from Node on purpose; Node-driven comparisons
    (key parity, annotations) skip it."""
    return (format_name, variant['name']) in DIVERGENCES


def expected_outcome(format_name: str, variant: dict[str, Any]) -> dict[str, Any]:
    """What the Python service must answer for a corpus variant: Node's outcome, or the listed divergence."""
    entry = DIVERGENCES.get((format_name, variant['name']))
    if entry is None:
        return {'parsed': variant['parsed'], 'accepted': variant['accepted'], 'canonical': variant['canonical']}
    return dict(entry['python'])


def divergence_problems(corpus: dict[str, Any] | None = None,
                        divergences: dict[tuple[str, str], dict[str, Any]] | None = None) -> list[str]:
    """Entries of the divergence list that no longer describe the Node corpus: an unknown variant, or a Node
    outcome other than the recorded one."""
    corpus = CORPUS if corpus is None else corpus
    divergences = DIVERGENCES if divergences is None else divergences
    variants = {(name, variant['name']): variant
                for name, entry in (corpus or {}).get('formats', {}).items() for variant in entry['variants']}
    problems = []
    for key, entry in sorted(divergences.items()):
        variant = variants.get(key)
        if variant is None:
            problems.append(f'{key[0]}/{key[1]}: no such variant in the Node corpus')
            continue
        node = {'parsed': variant['parsed'], 'accepted': variant['accepted'],
                'canonical_sha256': _sha256(variant['canonical'])}
        if node != entry['node']:
            problems.append(f'{key[0]}/{key[1]}: Node now answers {node}, the list records {entry["node"]}')
    return problems


needs_node = pytest.mark.skipif(CORPUS is None, reason='Node and the service extra are required: the reference '
                                'corpora of V8 are generated by it, and the recorded formats are read with them')
FORMATS: dict[str, list[dict[str, Any]]] = {name: entry['variants'] for name, entry in (CORPUS or {}).get('formats', {}).items()}
CASES = [(name, variant) for name, variants in sorted(FORMATS.items()) for variant in variants]


def case_id(case: tuple[str, dict[str, Any]]) -> str:
    return f'{case[0]}/{case[1]["name"]}'


def body_bytes(variant: dict[str, Any]) -> bytes:
    """The request body as sent: raw bytes, or the text in UTF-8. Unpaired surrogates appear in texts only as
    escapes; a raw one has no UTF-8 form and is sent as bytes instead."""
    if 'bytes' in variant:
        return base64.b64decode(variant['bytes'])
    return variant['text'].encode('utf-8')


def body_text(variant: dict[str, Any]) -> str:
    from eeglayoutlab.schemas import jsjson

    return jsjson.decode_body(base64.b64decode(variant['bytes'])) if 'bytes' in variant else variant['text']
