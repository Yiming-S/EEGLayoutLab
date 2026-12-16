"""A plugin's entry of an identity's ``extensions`` member: its canonical bytes, its order and its digests (plan 0006,
slice 3; design 0006, section 5), and that a wheel and an editable install of the same bytes give the same entry.
Since the review of slice 7 the entry ends with ``declaration_sha256``, the digest of the raw declaration document a
loaded class gives, written as ``JSON.stringify`` writes it (``identity.declaration_text``)."""
from __future__ import annotations

import decimal
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from eeglayoutlab.adapters.extensions import identity
from eeglayoutlab.schemas import jsjson

from .install_support import ALPHA, BETA

SHA = {letter: letter * 64 for letter in 'abcdef'}


def _entry(**changes) -> dict:
    value = {'distribution': 'alpha-noise', 'version': '0.1.0', 'entry_point': 'alpha_noise.model:Alpha',
             'code': {'alpha_noise.model': SHA['b'], 'alpha-noise/alpha_noise/data/z.json': SHA['c'],
                      'alpha_noise': SHA['a'], 'alpha-noise/alpha_noise/data/a.json': SHA['d']},
             'distributions': {'dep-b': '1.0 pyh_0', 'dep-a': '1.0 py3-none-any'}, 'declaration_sha256': SHA['f']}
    value.update(changes)
    return value


def test_the_canonical_bytes_are_json_stringify_of_the_canonical_order():
    entry = identity.check_entry(_entry())
    assert list(entry) == list(identity.MEMBERS) == ['distribution', 'version', 'entry_point', 'code',
                                                      'distributions', 'declaration_sha256']
    assert identity.RESOLVED == identity.MEMBERS[:5]
    # Modules first, then resources, each part sorted; dependencies sorted.
    assert list(entry['code']) == ['alpha_noise', 'alpha_noise.model', 'alpha-noise/alpha_noise/data/a.json',
                                   'alpha-noise/alpha_noise/data/z.json']
    assert list(entry['distributions']) == ['dep-a', 'dep-b']
    text = identity.text(_entry())
    assert text == (
        b'{"distribution":"alpha-noise","version":"0.1.0","entry_point":"alpha_noise.model:Alpha","code":{'
        b'"alpha_noise":"' + SHA['a'].encode() + b'","alpha_noise.model":"' + SHA['b'].encode() + b'",'
        b'"alpha-noise/alpha_noise/data/a.json":"' + SHA['d'].encode() + b'",'
        b'"alpha-noise/alpha_noise/data/z.json":"' + SHA['c'].encode() + b'"},'
        b'"distributions":{"dep-a":"1.0 py3-none-any","dep-b":"1.0 pyh_0"},'
        b'"declaration_sha256":"' + SHA['f'].encode() + b'"}')
    # The bytes JSON.stringify writes of the canonical form, and of the text read back (JSON.parse keeps the order).
    assert text == jsjson.encode(entry) == jsjson.stringify(json.loads(text)).encode('utf-8')
    # The order of the input does not matter, and a stored entry comes back to the same bytes.
    shuffled = dict(reversed(list(_entry().items())))
    shuffled['code'] = dict(reversed(list(shuffled['code'].items())))
    assert identity.text(shuffled) == text == identity.text(json.loads(text))


def test_the_digests_are_those_of_the_code_identity_and_of_the_text():
    entry = _entry()
    code = identity.check_entry(entry)['code']
    # ``adapters/code_identity.py``: the SHA-256 of JSON.stringify of ``code`` with its names sorted.
    sorted_code = {name: code[name] for name in sorted(code)}
    expected = hashlib.sha256(json.dumps(sorted_code, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    assert identity.code_sha256(entry) == expected == jsjson.sha256_hex(sorted_code)
    assert identity.identity_sha256(entry) == hashlib.sha256(identity.text(entry)).hexdigest()
    # One byte anywhere changes the identity; only the code changes code_sha256.
    for changes in ({'version': '0.1.1'}, {'entry_point': 'alpha_noise.model:Beta'},
                    {'distributions': {'dep-a': '1.0 py3-none-any', 'dep-b': '1.0 pyh_1'}},
                    {'declaration_sha256': SHA['e']}):
        assert identity.identity_sha256(_entry(**changes)) != identity.identity_sha256(entry), changes
        assert identity.code_sha256(_entry(**changes)) == identity.code_sha256(entry), changes
    changed = _entry(code={**entry['code'], 'alpha_noise': SHA['e']})
    assert identity.code_sha256(changed) != identity.code_sha256(entry)
    assert identity.identity_sha256(changed) != identity.identity_sha256(entry)


def test_the_text_is_written_here_as_json_stringify_writes_it():
    """``identity`` writes the text itself (it imports neither Python's ``json`` nor the service's ``jsjson``): every
    escape of ``JSON.stringify``, other characters as they are, byte for byte ``jsjson``'s."""
    odd = ''.join(map(chr, range(0x20))) + '"\\/\x7f  é\U0001f600 end'
    entry = _entry(version=odd, distributions={'dep-a': odd, '7': 'x', 'dep-b': '1.0 vcs:"quoted"'})
    assert identity.text(entry) == jsjson.encode(identity.check_entry(entry))
    assert identity.text(entry) == jsjson.stringify(json.loads(identity.text(entry))).encode('utf-8')
    assert '\\u001f' in identity.text(entry).decode() and ' ' in identity.text(entry).decode()


def test_code_sha256_is_over_the_names_sorted_not_the_stored_order():
    """The stored ``code`` holds modules first; the digest sorts all its names, so a resource that sorts before a
    module (``alpha-noise/...`` before ``alpha_noise``) makes the two orders differ."""
    entry = identity.check_entry(_entry())
    stored = hashlib.sha256(jsjson.encode(entry['code'])).hexdigest()
    assert list(entry['code'])[0] == 'alpha_noise' and sorted(entry['code'])[0].startswith('alpha-noise/')
    assert identity.code_sha256(entry) != stored
    assert identity.code_sha256(entry) == jsjson.sha256_hex({name: entry['code'][name] for name in sorted(
        entry['code'])})


def test_a_name_json_stringify_would_put_first_is_written_where_it_puts_it():
    """No module or resource name can be an array index; a distribution's normalized name can, and JSON.stringify
    writes it first, in numeric order."""
    entry = _entry(distributions={'dep-a': '1', '12': '1', '3': '1', '03': '1'})
    assert list(identity.check_entry(entry)['distributions']) == ['3', '12', '03', 'dep-a']
    assert identity.text(entry) == jsjson.encode(json.loads(identity.text(entry)))


def test_the_extensions_member_is_in_utf16_order():
    entries = {'metrics:a.\U00010000': _entry(), 'metrics:a.｡': _entry(), 'noise_models:a.b': _entry(),
               'coordinate_formats:z.z': _entry()}
    # U+10000 is a surrogate pair, D800 DC00, before U+FF61 in UTF-16 and after it in code points.
    assert list(identity.extensions(entries)) == ['coordinate_formats:z.z', 'metrics:a.\U00010000',
                                                  'metrics:a.｡', 'noise_models:a.b']
    assert identity.key('metrics', 'example.spacing') == 'metrics:example.spacing'
    with pytest.raises(ValueError, match='<group>:<name>'):
        identity.extensions({'metrics': _entry()})


@pytest.mark.parametrize('changes, message', [
    ({'distribution': 'Alpha_Noise'}, 'normalized'),
    ({'version': ''}, 'version'),
    ({'version': 'v\ud800'}, 'version'),
    ({'entry_point': 'alpha_noise.model'}, 'module:attribute'),
    ({'entry_point': 'alpha_noise.model:Alpha [extra]'}, 'module:attribute'),
    ({'code': {}}, 'nonempty'),
    ({'code': {'alpha_noise': 'A' * 64}}, 'SHA-256'),
    ({'code': {'alpha_noise/x': SHA['a']}}, 'module or a resource'),
    ({'code': {'beta-noise/x.json': SHA['a']}}, 'module or a resource'),
    ({'code': {'alpha-noise/../x.json': SHA['a']}}, 'module or a resource'),
    ({'code': {'alpha-noise/data\\x.json': SHA['a']}}, 'module or a resource'),
    ({'code': {'alpha-noise/dé.json': SHA['a']}}, 'module or a resource'),
    ({'distributions': {'alpha-noise': '1.0'}}, 'other distributions'),
    ({'distributions': {'Dep_A': '1.0'}}, 'other distributions'),
    ({'distributions': {'dep-a': 1}}, 'well-formed'),
    ({'distributions': []}, 'object'),
    ({'declaration_sha256': 'F' * 64}, 'declaration'),
    ({'declaration_sha256': None}, 'declaration'),
])
def test_what_is_not_an_entry_is_refused(changes, message):
    with pytest.raises(ValueError, match=message):
        identity.check_entry(_entry(**changes))
    with pytest.raises(ValueError, match='exactly the members'):
        identity.check_entry({**_entry(), 'label': 'x'})
    with pytest.raises(ValueError, match='a name is both'):
        identity.resolved('alpha-noise', '1', 'a:B', {'a': SHA['a']}, {'a': SHA['a']}, {})
    with pytest.raises(ValueError, match='exactly the members'):
        identity.check_resolved(_entry())


def test_a_wheel_and_an_editable_install_of_the_same_bytes_give_the_same_entry(resolved, resolved_editable):
    """alpha-noise editable by a static ``.pth`` (src layout), beta-metric by a finder (flat layout): the same
    entry, bytes and digests as their wheels, though every file is elsewhere."""
    for key in (ALPHA, BETA):
        wheel, editable = resolved[key], resolved_editable[key]
        assert wheel['resolved'] is not None and wheel['resolved'] == editable['resolved'], key
        assert wheel['code_sha256'] == editable['code_sha256'], key
        assert set(wheel['files']).isdisjoint(editable['files']), key
        # What the files give is this module's canonical form, and the code's digest its formula's; the declaration's
        # digest completes the entry once the class is loaded.
        assert wheel['resolved'] == identity.check_resolved(wheel['resolved'])
        assert wheel['code_sha256'] == identity.code_sha256(wheel['resolved'])
        full = identity.entry(wheel['resolved'], SHA['f'])
        assert identity.code_sha256(full) == wheel['code_sha256'] and list(full)[-1] == 'declaration_sha256'
    assert resolved[ALPHA]['resolved'] != resolved[BETA]['resolved']


# The raw declaration documents of the digest: as ``loader.declaration_document`` gives them (JSON values, members in
# the order read), with what ``JSON.stringify`` writes in its own way.
DOCUMENTS = [
    {'api': '>=1.0.0,<2.0.0', 'label': {'en': 'Noise', 'zh-CN': '噪声'}, 'description': {'en': 'A model.'},
     'option_schema': {'type': 'object', 'properties': {'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.9,
                                                                'default': 0.5}}},
     'capabilities': {}, 'calibration': 'marginal'},
    {'z': 1, 'a': 2, '10': 3, '2': 4, '02': 5, '4294967295': 6, '4294967294': 7},
    {'numbers': [0, -0.0, 1e21, 1e-7, 123456789012345680000, 5e-324, 1.7976931348623157e308, 0.1, 30, 30.0, -1.5e-10,
                 2**53, 2**53 + 2, 1.0]},
    {'texts': ['', '"\\/', ''.join(map(chr, range(0x20))), '\x7f\u2028\u2029 é', '\U0001f600', '\ud800', 'x\udfff'],
     'null': None, 'flags': [True, False], 'nested': [[[]], {}]},
]


def _sorted(value):
    """``value`` with every object's keys inserted in UTF-16 order, lists in their order."""
    if isinstance(value, dict):
        return {name: _sorted(value[name]) for name in sorted(value, key=lambda name: name.encode('utf-16-be',
                                                                                                'surrogatepass'))}
    if isinstance(value, list):
        return [_sorted(item) for item in value]
    return value


def _reordered(value):
    if isinstance(value, dict):
        return {name: _reordered(value[name]) for name in reversed(list(value))}
    if isinstance(value, list):
        return [_reordered(item) for item in value]
    return value


def test_the_declaration_text_is_json_stringify_of_the_document_with_its_keys_sorted():
    """``identity.declaration_text`` writes the document itself (a worker imports neither ``json`` nor ``jsjson``):
    byte for byte ``jsjson.stringify`` of the document with every object's keys sorted in UTF-16 order (array-index
    names first, as ``JSON.stringify`` puts them), numbers as ``Number::toString``, lone surrogates escaped; the
    digest is its SHA-256. Another order of the keys is the same text (the second review of slice 7, 5); another
    order of a list is another."""
    for document in DOCUMENTS:
        text = identity.declaration_text(document)
        assert text == jsjson.stringify(_sorted(document)).encode('utf-8'), document
        assert identity.declaration_sha256(document) == hashlib.sha256(text).hexdigest()
        assert identity.declaration_text(_reordered(document)) == text
    assert identity.declaration_text({'a': [1, 2]}) != identity.declaration_text({'a': [2, 1]})


SEEDED = r'''
import json
from eeglayoutlab.adapters.extensions import identity

names = {'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'zeta', 'eta', 'theta', 'iota', 'kappa'}
document = {'label': {'en': 'Seeded'}, 'option_schema': {'type': 'object', 'properties': {
    name: {'type': 'number', 'default': 1, 'x-label': {'en': name}} for name in names}}, 'capabilities': {}}
print(json.dumps([list(document['option_schema']['properties']), identity.declaration_sha256(document)]))
'''


def test_a_declaration_built_from_a_set_has_one_digest_in_every_process():
    """Its options built from a set: in processes of other hash seeds the mapping has another order, and one digest
    (the second review of slice 7, 5; the plugin kit of slice 11 should check that a declaration is the same in two
    processes)."""
    source = str(Path(identity.__file__).resolve().parents[3])
    seen = []
    for seed in ('1', '2', '3', '4'):
        done = subprocess.run([sys.executable, '-c', SEEDED], capture_output=True, text=True, timeout=120,
                              env={**os.environ, 'PYTHONHASHSEED': seed, 'PYTHONPATH': source})
        assert done.returncode == 0, done.stderr
        seen.append(json.loads(done.stdout))
    assert len({tuple(order) for order, _ in seen}) > 1, seen  # the orders differ
    assert len({digest for _, digest in seen}) == 1, seen


def test_the_declaration_text_does_not_read_the_process_decimal_context():
    """A plugin may change the process's decimal context when it is imported: the numbers are written in a context
    of the identity module's own (the second review of slice 7, 5)."""
    values = (0.121, 0.122, 1e21, 123456.789, 5e-324, 1.7976931348623157e308)
    expected = [identity.declaration_text({'a': value}) for value in values]
    assert expected[0] == b'{"a":0.121}' and expected[1] == b'{"a":0.122}'
    with decimal.localcontext() as context:
        context.prec = 2
        context.traps[decimal.Rounded] = True
        context.traps[decimal.Inexact] = True
        assert [identity.declaration_text({'a': value}) for value in values] == expected


@pytest.mark.parametrize('document', [
    [1], 'text', {'a': float('nan')}, {'a': float('inf')}, {'a': {1, 2}}, {'a': object()}, {1: 'a'},
    {'a': (1, 2)}, {'a': type('Text', (str,), {})('x')},
])
def test_a_document_that_is_not_json_has_no_digest(document):
    """Not an object of JSON values (a tuple, a subclass, a set or a key that is not a string among them): no digest,
    ``ValueError``, which the probe refuses as ``declaration``."""
    with pytest.raises(ValueError):
        identity.declaration_sha256(document)
