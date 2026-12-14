"""A plugin's entry of an identity's ``extensions`` member: its canonical bytes, its order and its digests (plan 0006,
slice 3; design 0006, section 5), and that a wheel and an editable install of the same bytes give the same entry."""
from __future__ import annotations

import hashlib
import json

import pytest

from eeglayoutlab.adapters.extensions import identity
from eeglayoutlab.schemas import jsjson

from .install_support import ALPHA, BETA

SHA = {letter: letter * 64 for letter in 'abcdef'}


def _entry(**changes) -> dict:
    value = {'distribution': 'alpha-noise', 'version': '0.1.0', 'entry_point': 'alpha_noise.model:Alpha',
             'code': {'alpha_noise.model': SHA['b'], 'alpha-noise/alpha_noise/data/z.json': SHA['c'],
                      'alpha_noise': SHA['a'], 'alpha-noise/alpha_noise/data/a.json': SHA['d']},
             'distributions': {'dep-b': '1.0 pyh_0', 'dep-a': '1.0 py3-none-any'}}
    value.update(changes)
    return value


def test_the_canonical_bytes_are_json_stringify_of_the_canonical_order():
    entry = identity.check_entry(_entry())
    assert list(entry) == list(identity.MEMBERS) == ['distribution', 'version', 'entry_point', 'code',
                                                      'distributions']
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
        b'"distributions":{"dep-a":"1.0 py3-none-any","dep-b":"1.0 pyh_0"}}')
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
                    {'distributions': {'dep-a': '1.0 py3-none-any', 'dep-b': '1.0 pyh_1'}}):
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
])
def test_what_is_not_an_entry_is_refused(changes, message):
    with pytest.raises(ValueError, match=message):
        identity.check_entry(_entry(**changes))
    with pytest.raises(ValueError, match='exactly the members'):
        identity.check_entry({**_entry(), 'label': 'x'})
    with pytest.raises(ValueError, match='a name is both'):
        identity.entry('alpha-noise', '1', 'a:B', {'a': SHA['a']}, {'a': SHA['a']}, {})


def test_a_wheel_and_an_editable_install_of_the_same_bytes_give_the_same_entry(resolved, resolved_editable):
    """alpha-noise editable by a static ``.pth`` (src layout), beta-metric by a finder (flat layout): the same
    entry, bytes and digests as their wheels, though every file is elsewhere."""
    for key in (ALPHA, BETA):
        wheel, editable = resolved[key], resolved_editable[key]
        assert wheel['entry'] is not None and wheel['entry'] == editable['entry'], key
        assert wheel['text'] == editable['text'] and wheel['identity_sha256'] == editable['identity_sha256'], key
        assert wheel['code_sha256'] == editable['code_sha256'], key
        assert set(wheel['files']).isdisjoint(editable['files']), key
        # The document's text and digests are this module's, of its entry.
        assert wheel['text'].encode() == identity.text(wheel['entry'])
        assert wheel['identity_sha256'] == identity.identity_sha256(wheel['entry'])
        assert wheel['code_sha256'] == identity.code_sha256(wheel['entry'])
    assert resolved[ALPHA]['identity_sha256'] != resolved[BETA]['identity_sha256']
