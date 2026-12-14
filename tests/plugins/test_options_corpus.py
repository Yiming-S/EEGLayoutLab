"""The corpus of plugin declarations and options, ``contracts/fixtures/plugin-options.json`` (plan 0006, slice 2,
decision G8).

- The corpus is current: ``python -m eeglayoutlab.adapters.extensions.options --write`` would change nothing, and
  ``--check`` fails on a corpus with one expectation changed, which ``--write`` mends.
- Python gives each expectation: each declaration's canonical text, or its reason code and place; each option
  input's canonical text or refusal. (``webapp/scripts/check-plugin-options.mjs`` holds the same for TypeScript.)
- A plugin class with a case's members gives that case's expectation too, where a class can hold the case.
- Every reason code has a case, but two that no JSON document can reach: ``method`` (a class's) and ``size`` (a
  declaration of more than 32768 units, test_declarations.py and the TypeScript check).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from eeglayoutlab.adapters.extensions import options as extension_options
from eeglayoutlab.adapters.extensions.options import (DECLARATION_REASONS, OPTION_REASONS, DeclarationError,
                                                       OptionError, canonical_options, check_declaration, declare)
from eeglayoutlab.plugins import API_VERSION
from eeglayoutlab.schemas import jsjson

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / 'contracts/fixtures/plugin-options.json'
TEXT = CORPUS.read_text(encoding='utf-8')
CASES = jsjson.parse(TEXT)


def _input(case, member):
    return jsjson.parse(case[f'{member}_json']) if f'{member}_json' in case else case[member]


def _declared(case):
    try:
        declaration = check_declaration(case['group'], case['name'], _input(case, 'declaration'))
    except DeclarationError as error:
        return {'refused': error.code, 'at': error.at}, None
    return {'canonical': declaration.text}, declaration


DECLARED = {case['case']: _declared(case)[1] for case in CASES['declarations']}


def test_the_corpus_is_the_one_the_module_writes():
    assert extension_options.CORPUS == CORPUS
    assert extension_options.corpus_text(TEXT) == TEXT
    assert extension_options.main(['--check']) == 0
    assert (CASES['version'], CASES['api_version']) == ('eeglayoutlab-plugin-options/1', API_VERSION)
    assert CASES['limits'] == extension_options._sorted(extension_options.LIMITS)
    assert CASES['bounds'] == extension_options._sorted(extension_options.BOUNDS)
    assert CASES['reasons'] == {'declaration': list(DECLARATION_REASONS), 'options': list(OPTION_REASONS)}
    names = [case['case'] for part in ('declarations', 'options') for case in CASES[part]]
    assert len(names) == len(set(names)) and len(CASES['declarations']) > 150 and len(CASES['options']) > 80


def test_check_fails_on_a_changed_expectation_and_write_mends_it(tmp_path, capsys):
    stale = tmp_path / 'plugin-options.json'
    changed = TEXT.replace('"expect": {"refused":"language","at":"label.fr"}',
                           '"expect": {"refused":"text","at":"label"}', 1)
    assert changed != TEXT
    stale.write_text(changed, encoding='utf-8')
    assert extension_options.main(['--check', '--corpus', str(stale)]) == 1
    assert '--write' in capsys.readouterr().err
    assert extension_options.main(['--write', '--corpus', str(stale)]) == 0
    assert stale.read_text(encoding='utf-8') == TEXT
    # A corpus that names a refused declaration for its options, or repeats a case's name, is no corpus.
    broken = jsjson.parse(TEXT)
    broken['options'][0]['plugin'] = 'group-unknown'
    stale.write_text(jsjson.stringify(broken), encoding='utf-8')
    assert extension_options.main(['--check', '--corpus', str(stale)]) == 1
    broken['options'][0] = {**broken['options'][1]}
    stale.write_text(jsjson.stringify(broken), encoding='utf-8')
    assert extension_options.main(['--write', '--corpus', str(stale)]) == 1
    assert 'name of its own' in capsys.readouterr().err


@pytest.mark.parametrize('case', CASES['declarations'], ids=lambda case: case['case'])
def test_each_declaration_gives_its_expectation(case):
    assert _declared(case)[0] == case['expect']


@pytest.mark.parametrize('case', CASES['options'], ids=lambda case: case['case'])
def test_each_option_input_gives_its_expectation(case):
    declaration = DECLARED[case['plugin']]
    try:
        canonical = canonical_options(declaration, _input(case, 'options'))
    except OptionError as error:
        assert {'refused': error.code, 'at': error.at} == case['expect']
    else:
        assert {'canonical': canonical.text} == case['expect']
        assert jsjson.stringify(dict(canonical)) == canonical.text
        types = {spec.name: {'number': float, 'integer': int, 'string': str, 'boolean': bool}[spec.type]
                 for spec in declaration.options}
        assert {name: type(value) for name, value in canonical.items()} == types


def _as_class(case):
    """A plugin class with the members of a case's document: a method of each protocol, and for a format ``read``
    and ``write`` as its document says. ``None`` where a class cannot hold the case: no document, a member that is
    no declaration's (a class keeps what it likes), a format whose ``read`` or ``write`` is absent or no boolean."""
    document = _input(case, 'declaration')
    group = case['group']
    if group not in extension_options.GROUPS or not isinstance(document, dict) \
            or case['expect'].get('refused') == 'member':
        return None
    members = {key: value for key, value in document.items() if key not in ('read', 'write')}
    if group == 'coordinate_formats':
        if not all(document.get(member) in (True, False) for member in ('read', 'write')):
            return None
        members.update({member: (lambda self, value: None) for member in ('read', 'write') if document[member]})
    else:
        method = 'covariance' if group == 'noise_models' else 'compute'
        members.update({method: lambda self, value: None, 'describe': lambda self: {}})
    return type('Case', (), members)


def test_a_class_with_the_members_of_a_case_gives_its_expectation():
    read = 0
    for case in CASES['declarations']:
        plugin = _as_class(case)
        if plugin is None:
            continue
        read += 1
        try:
            outcome = {'canonical': declare(plugin, case['group'], case['name']).text}
        except DeclarationError as error:
            outcome = {'refused': error.code, 'at': error.at}
        assert outcome == case['expect'], case['case']
    assert read > 150


def test_every_reason_code_has_a_case_but_two_no_document_reaches():
    refused = {case['expect'].get('refused') for part in ('declarations', 'options') for case in CASES[part]}
    assert [code for code in DECLARATION_REASONS if code not in refused] == ['method', 'size']
    assert [code for code in OPTION_REASONS if code not in refused] == []
