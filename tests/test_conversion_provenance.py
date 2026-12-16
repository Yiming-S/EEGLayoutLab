"""The provenance of a conversion by a coordinate-format plugin (plan 0006, slice 10; design 0006, section 4, P12):
``electrode-coordinate-source/4`` and the bytes it records.

- The input files: each file's exact bytes are hashed; it is decoded as strict UTF-8 (anything else is refused, by the
  file's name), one leading BOM is removed and the line endings are kept (CRLF, CR, LF); several files keep their
  order; names and limits are checked first (``layout_files.decoded_files``). A writer's files are checked before
  anything is written, returned or offered (``layout_files.checked_writer_files``). The web app checks both alike,
  in the same words (``webapp/lib/coordinate-plugins.ts``).
- ``/4`` is checked alike, by shape and bounds, by ``core.coordinate_source``, ``schemas.coordinate_source`` and the
  web app's ``coordinate-source.mjs`` (on a corpus of accepted and refused variants).
- P12: a design read by a built-in reader and one read by a plugin that give equal canonical requests share one
  result: one request, one key, one queued evaluation; each submission keeps its own ``source_metadata`` through
  repeated submissions, cache hits and a restart (in its electrode-name annotation), in bundles, and in design files
  (a design's own file and the built-in BIDS export).
"""
from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unicodedata
import uuid

import pytest

from schema_parity_support import require

require('pydantic')

from eeglayoutlab import layout_files  # noqa: E402
from eeglayoutlab.core.coordinate_source import validate_coordinate_source  # noqa: E402
from eeglayoutlab.core.geometry.electrode_design import validate_design  # noqa: E402
from eeglayoutlab.jobs.annotations import (  # noqa: E402
    SCHEMA as ANNOTATION_SCHEMA, WORKSPACE_ANNOTATIONS, ElectrodeAnnotations, design_submission,
)
from eeglayoutlab.jobs.design_result import normalize_design_request  # noqa: E402
from eeglayoutlab.jobs.identity import UNDEFINED, js_truthy, request_key  # noqa: E402
from eeglayoutlab.jobs.queue import WorkspaceQueue  # noqa: E402
from eeglayoutlab.schemas import jsjson  # noqa: E402
from eeglayoutlab.schemas.coordinate_source import normalize_coordinate_source  # noqa: E402

from plugins import format_support as fs  # noqa: E402
from plugins.noise_support import REAL_BANK  # noqa: E402
from plugins.probe_support import ROOT, Scratch, enable_directly  # noqa: E402

HEX = 'ab' * 32
ENTRY = {'distribution': 's10-formats', 'version': '0.1.0', 'entry_point': 's10format:Table',
         'code': {'s10format': HEX}, 'distributions': {}, 'declaration_sha256': HEX}
EXTENSION = {'id': 's10.table', 'entry': ENTRY, 'code_sha256': HEX, 'identity_sha256': HEX,
             'options': {'regions': True, 'unit': 'mm'}}


# --- The input files ---------------------------------------------------------------------------------------------

def test_the_bytes_are_hashed_as_they_are_and_the_text_keeps_its_line_endings():
    text = 'a,1,2,3\r\nb,4,5,6\rc,7,8,9\n'
    bom = b'\xef\xbb\xbf' + text.encode('utf-8')
    [crlf, with_bom, twice] = layout_files.decoded_files([
        ('crlf.s10', text.encode('utf-8')), ('bom.s10', bom), ('twice.s10', b'\xef\xbb\xbf' + bom)])
    assert crlf == {'name': 'crlf.s10', 'text': text, 'sha256': hashlib.sha256(text.encode('utf-8')).hexdigest()}
    assert with_bom['text'] == text and with_bom['sha256'] == hashlib.sha256(bom).hexdigest()
    assert twice['text'] == '\ufeff' + text  # one BOM is removed, the rest is text
    assert [item['name'] for item in layout_files.decoded_files([('b', b'1'), ('a', b'2')])] == ['b', 'a']


@pytest.mark.parametrize('data', [
    'caf\xe9'.encode('latin-1'), b'\xc0\xaf', b'\xed\xa0\x80', b'abc\xe2\x82', b'\xff\xfe' + 'ab'.encode('utf-16-le'),
])
def test_a_file_that_is_not_utf8_is_refused_by_its_name(data):
    with pytest.raises(ValueError, match='^b.s10不是UTF-8文本。$'):
        layout_files.decoded_files([('a.s10', b'ok'), ('b.s10', data)])


@pytest.mark.parametrize('items, message', [
    ([], '格式插件一次读取1–16个文件'),
    ([(f'{index}.s10', b'x') for index in range(17)], '格式插件一次读取1–16个文件'),
    ([('a.s10', b'x' * 65537)], 'a.s10超过64 KB'),
    ([('a.s10', b'x'), ('a.s10', b'y')], '文件名a.s10重复'),
    ([('dir/a.s10', b'x')], '文件名须为不含目录的文本'), ([('a\\b', b'x')], '文件名须为不含目录的文本'),
    ([('..', b'x')], '文件名须为不含目录的文本'), ([(' ', b'x')], '文件名须为不含目录的文本'),
    ([('a\nb', b'x')], '文件名须为不含目录的文本'), ([('x' * 201, b'x')], '文件名须为不含目录的文本'),
])
def test_names_counts_and_sizes_are_checked(items, message):
    with pytest.raises(ValueError, match=message):
        layout_files.decoded_files(items)
    assert layout_files.decoded_files([('x' * 200, b'x' * 65536)])[0]['name'] == 'x' * 200


# Each rule of a writer's file name has its own message (T50); a name that breaks several gets the first of them, in
# this order.
NAME_MESSAGES = {
    'empty': '格式插件写出的文件名无效：须为非空文本。',
    'utf8': '格式插件写出的文件名无效：不是UTF-8文本。',
    'long': '格式插件写出的文件名无效：超过255字节（UTF-8）。',
    'control': '格式插件写出的文件名无效：含控制字符。',
    'direction': '格式插件写出的文件名无效：含方向标记、嵌入、覆盖或隔离字符。',
    'unassigned': '格式插件写出的文件名无效：含本机 Unicode 版本尚未分配的字符。',
    'separator': '格式插件写出的文件名无效：不能含斜杠或反斜杠。',
    'dots': '格式插件写出的文件名无效：不能含“..”。',
    'dot': '格式插件写出的文件名无效：不能以点开头。',
    'space': '格式插件写出的文件名无效：不能以空白开头或结尾。',
}
REFUSED_NAMES = [
    ('', 'empty'), (1, 'empty'), (None, 'empty'), ('a\ud800b', 'utf8'), ('\udc00' + 'x' * 300, 'utf8'),
    ('x' * 256, 'long'), ('é' * 128, 'long'), ('../' + 'x' * 300, 'long'),
    ('a\tb', 'control'), ('a\x7fb', 'control'), ('a\x85b', 'control'), ('a\nb', 'control'), ('a\n', 'control'),
    ('a\x00b', 'control'),
    # A direction control would let the shown name differ from the saved one ("txt.exe" shown as "exe.txt").
    ('a\u202etxt.exe', 'direction'), ('a\u2066b', 'direction'), ('a\u2069b', 'direction'),
    ('a\u200fb', 'direction'), ('a\u061cb', 'direction'), ('a\u200eb/', 'direction'),
    # A character the host's Unicode does not assign (a noncharacter is never assigned): a newer Unicode could fold
    # it with another (plan 0007, slice 4).
    ('a\ufdd0b', 'unassigned'), ('\U0010fffe.txt', 'unassigned'), ('a\ufdd0/b', 'unassigned'),
    ('../a.txt', 'separator'), ('a/b.txt', 'separator'), ('a\\b.txt', 'separator'), ('/tmp/a.txt', 'separator'),
    ('..', 'dots'), ('a..b', 'dots'), ('...', 'dots'), (' ..', 'dots'),
    ('.hidden', 'dot'), ('. a', 'dot'),
    (' a.txt', 'space'), ('a.txt ', 'space'), (' ', 'space'), ('\ufeffa.txt', 'space'), ('a.txt\u3000', 'space'),
    ('\u00a0a', 'space'),
]


@pytest.mark.parametrize('name, rule', REFUSED_NAMES)
def test_each_rule_of_a_writers_name_has_its_own_message(name, rule):
    with pytest.raises(ValueError) as refused:
        layout_files.checked_writer_files([{'name': 'first.txt', 'text': ''}, {'name': name, 'text': 'x'}])
    assert str(refused.value) == NAME_MESSAGES[rule]


PLAIN_NAMES = ['x' * 255, 'é' * 127, 'a b.txt', '電極.txt', 'a.b.c', 'a.', 'a\u200db', 'a\u00adb', 'x\u0300',
               '\U0001f600.txt']


def test_a_plain_file_name_breaks_no_rule():
    assert [item['name'] for item in layout_files.checked_writer_files(
        [{'name': name, 'text': ''} for name in PLAIN_NAMES])] == PLAIN_NAMES


# Names one file on a case-insensitive file system (APFS folds case fully) that lower case alone keeps apart: final
# and medial sigma, sharp s, long s, the ff ligature, rounded ve, the beta symbol and the micro sign (review of slice
# 10, M1).
FOLDED_PAIRS = [('ς.txt', 'σ.txt'), ('ß.txt', 'ss.txt'), ('ſ.txt', 's.txt'), ('ﬀ.txt', 'ff.txt'), ('ᲀ.txt', 'в.txt'),
                ('ϐ.txt', 'β.txt'), ('µ.txt', 'μ.txt')]


@pytest.mark.parametrize('pair', FOLDED_PAIRS)
def test_names_a_case_insensitive_file_system_folds_together_are_one_name(pair):
    first, second = pair
    assert first.lower() != second.lower()
    assert layout_files.writer_name_key(first) == layout_files.writer_name_key(second)
    with pytest.raises(ValueError, match='格式插件写出的文件名重复'):
        layout_files.checked_writer_files([{'name': name, 'text': ''} for name in pair])


# Names APFS holds as one file that NFC, then upper case, then lower case kept apart (T51): the capital sharp s, whose
# lower case is "ß", not "ss", and Greek letters with dialytika and tonos, varia or perispomeni, or with
# ypogegrammeni, whose case mappings leave text out of NFC. Found by creating every code point of Python 3.11's
# Unicode 14 (not Cc, Cs, Co or Cn) and everything two case mappings or normalizations make of it, 158,498 names, on
# an APFS volume (macOS, case-insensitive): of its 14,052 classes of two or more names, the old key split 10 and
# joined 4 pairs of classes; NFC(casefold(NFD(name))) gives exactly its classes.
APFS_PAIRS = [('ẞ.txt', 'ss.txt'), ('ẞ.txt', 'ß.txt'), ('ẞ.txt', 'SS.txt'), ('\u0390.txt', '\u03aa\u0301.txt'),
              ('\u0390.txt', '\u0399\u0308\u0301.txt'), ('\u03b0.txt', '\u03ab\u0301.txt'),
              ('\u1fd2.txt', '\u03aa\u0300.txt'), ('\u1fd7.txt', '\u03aa\u0342.txt'),
              ('\u1fe2.txt', '\u03ab\u0300.txt'), ('\u1fe7.txt', '\u03ab\u0342.txt'),
              ('\u1fb7.txt', '\u1fbc\u0342.txt'), ('\u1fc7.txt', '\u1fcc\u0342.txt'),
              ('\u1ff7.txt', '\u1ffc\u0342.txt')]
# Names APFS holds as two files that the old key joined: dotless i (full case folding leaves it, only the Turkic
# folding makes it "i"), and Greek capitals with prosgegrammeni and perispomeni against their small letter, iota and
# perispomeni.
APFS_DISTINCT = [('ı.txt', 'i.txt'), ('ı.txt', 'I.txt'), ('\u03b1\u03b9\u0342.txt', '\u1fbc\u0342.txt'),
                 ('\u03b7\u03b9\u0342.txt', '\u1fcc\u0342.txt'), ('\u03c9\u03b9\u0342.txt', '\u1ffc\u0342.txt')]


@pytest.mark.parametrize('pair', APFS_PAIRS)
def test_names_apfs_holds_as_one_file_are_one_name(pair):
    assert layout_files.writer_name_key(pair[0]) == layout_files.writer_name_key(pair[1])
    with pytest.raises(ValueError, match='^格式插件写出的文件名重复'):
        layout_files.checked_writer_files([{'name': name, 'text': ''} for name in pair])


@pytest.mark.parametrize('pair', APFS_DISTINCT)
def test_names_apfs_holds_as_two_files_are_two_names(pair):
    assert layout_files.writer_name_key(pair[0]) != layout_files.writer_name_key(pair[1])
    assert len(layout_files.checked_writer_files([{'name': name, 'text': ''} for name in pair])) == 2


def test_the_key_is_unicodes_canonical_caseless_match():
    """``writer_name_key`` is full case folding of the canonical decomposition, recomposed: two names have one key
    exactly when they are canonical caseless matches (Unicode D145), for every code point the host knows."""
    for code in range(0x110000):
        character = chr(code)
        if unicodedata.category(character) in ('Cs', 'Cn'):
            continue
        assert layout_files.writer_name_key(character) == unicodedata.normalize(
            'NFC', unicodedata.normalize('NFD', unicodedata.normalize('NFD', character).casefold())), hex(code)


def _folds_as_apfs(folder: Path) -> bool:
    """Whether the volume of ``folder`` compares names as APFS does when it ignores case: case folded fully (``ß``
    and ``SS``) and normalization ignored (``é`` composed and decomposed)."""
    probe = folder / 'probe'
    probe.mkdir()
    (probe / 'Straße é.txt').write_text('')
    return all((probe / name).exists() for name in ('STRASSE E\u0301.TXT', 'strasse é.txt'))


def test_the_key_folds_as_this_volume_does_where_it_folds_as_apfs(tmp_path):
    """On a volume that compares names as case-insensitive APFS does (the Mac's default), the pairs above are one
    file and the distinct ones two, as the key says."""
    if sys.platform != 'darwin' or not _folds_as_apfs(tmp_path):
        pytest.skip('the temporary folder is not on a case-insensitive APFS volume')
    for index, (pair, one) in enumerate([*((pair, True) for pair in APFS_PAIRS + FOLDED_PAIRS),
                                         *((pair, False) for pair in APFS_DISTINCT)]):
        folder = tmp_path / str(index)
        folder.mkdir()
        (folder / pair[0]).write_text('')
        assert (folder / pair[1]).exists() is one, pair
        assert (layout_files.writer_name_key(pair[0]) == layout_files.writer_name_key(pair[1])) is one, pair


def test_a_writers_files_are_distinct_in_lower_case_after_nfc_and_within_their_limits():
    assert layout_files.checked_writer_files([{'name': 'x' * 255, 'text': 'x' * 65536}, {'name': 'é' * 127,
                                                                                       'text': ''}])
    # U+A7CC and U+A7CD, a case pair of Unicode 16: a Python that does not assign them (3.11 to 3.13) refuses each,
    # one that does folds them together; either way they are never two files (plan 0007, slice 4). Only the first
    # fails on the code before the slice.
    with pytest.raises(ValueError, match='尚未分配|文件名重复'):
        layout_files.checked_writer_files([{'name': '\ua7cc.txt', 'text': ''}, {'name': '\ua7cd.txt', 'text': ''}])
    for names in (['A.txt', 'a.txt'], ['é.txt', 'e\u0301.txt'], ['É.txt', 'e\u0301.TXT']):
        with pytest.raises(ValueError, match='格式插件写出的文件名重复'):
            layout_files.checked_writer_files([{'name': name, 'text': ''} for name in names])
    for files, message in (([], '1–16'), ([{'name': f'{i}', 'text': ''} for i in range(17)], '1–16'),
                           ([{'name': 'a', 'text': 'x' * 65537}], '超过64 KB'),
                           ([{'name': 'a', 'text': '\ud800'}], '不是UTF-8文本'),
                           ([{'name': 'a', 'text': 'x', 'extra': 1}], '文件无效'), ('a', '1–16')):
        with pytest.raises(ValueError, match=message):
            layout_files.checked_writer_files(files)


CHECKS_SCRIPT = r'''
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const { inputProblem, writerFiles, writerNameKey } = await import(pathToFileURL(process.argv[1]).href);
const { inputs, outputs, keys } = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify({
  inputs: inputs.map(files => inputProblem(files.map(([name, base64]) => ({ name, bytes: Buffer.from(base64, 'base64') })))),
  outputs: outputs.map(answer => { const checked = writerFiles(answer); return checked.ok ? '' : checked.message; }),
  keys: keys.map(name => writerNameKey(name)),
}));
'''


def _message(check, value) -> str:
    try:
        check(value)
    except ValueError as error:
        return str(error)
    return ''


@pytest.mark.skipif(shutil.which('node') is None, reason='Node runs the web app check')
def test_the_page_checks_files_and_names_as_the_host_does():
    """The import page checks the files before it sends them, and the files a writer gave before it offers them
    (``webapp/lib/coordinate-plugins.ts``): the same refusals, in the same words, as ``layout_files``."""
    names = ['layout.s10', 'x' * 255, 'é' * 127, 'a b.txt', '電極.txt', 'a.b.c', 'A.TXT', '../a.txt', 'a/b.txt',
             'a\\b.txt', '.hidden', '..', 'a..b', '', ' a.txt', 'a.txt ', 'a\tb', 'a\x7fb', 'x' * 256, 'é' * 128,
             'a\ud800b', 'a\u202etxt.exe', 'a\u2066b', 'a\u2069b', 'a\u200fb', 'a\u061cb', 'a\x85b', 'a\u200db']
    # Each rule with its own message (T50), and names that break none.
    names += [name for name, _ in REFUSED_NAMES] + PLAIN_NAMES
    outputs = [{'files': [{'name': name, 'text': 'x'}]} for name in names] + [
        {'files': [{'name': 'A.txt', 'text': ''}, {'name': 'a.txt', 'text': ''}]},
        {'files': [{'name': 'é.txt', 'text': ''}, {'name': 'e\u0301.TXT', 'text': ''}]},
        {'files': []}, {'files': [{'name': f'{i}', 'text': ''} for i in range(17)]},
        {'files': [{'name': 'a', 'text': 'x' * 65536}]}, {'files': [{'name': 'a', 'text': 'é' * 32769}]},
        {'files': [{'name': 'a', 'text': '\ud800'}]}, {'files': [{'name': 'a', 'text': 'x', 'extra': 1}]},
        {'files': [{'name': 'a', 'text': 1}]}, {'files': 'a'},
    ] + [{'files': [{'name': name, 'text': ''} for name in pair]} for pair in FOLDED_PAIRS + APFS_PAIRS + APFS_DISTINCT]
    # The two sides fold names to the same keys (full case folding of the canonical decomposition, then NFC).
    keys = [name for pair in FOLDED_PAIRS + APFS_PAIRS + APFS_DISTINCT for name in pair] + [
        'İ.txt', 'ǅ.txt', 'ﬃ.TXT', 'ΐ.txt', 'ΐ.txt', '\u2126.txt', '\u212a.txt', '\u212b.txt', 'ŉ.txt', 'ǰ.txt', 'ẞ.txt',
        'ﬆ.txt', 'Ꭰ.txt', 'ꭰ.txt', 'ﬓ.txt', '電極.txt', 'layout.S10']
    utf8 = 'a,1,2,3\r\n'.encode('utf-8')
    inputs =[[('a.s10', utf8)], [('a.s10', b'\xef\xbb\xbf' + utf8), ('b.s10', b'')], [('a.s10', b'\xff')],
              [('a.s10', b'x' * 65536)], [('a.s10', b'x' * 65537)], [('a', b''), ('a', b'')], [('d/a', b'')],
              [('a\\b', b'')], [('..', b'')], [('.', b'')], [(' ', b'')], [('a\nb', b'')], [('x' * 200, b'')],
              [('x' * 201, b'')], [], [(f'{i}', b'') for i in range(17)], [('\U0001f600' * 100, b'')]]
    done = subprocess.run(['node', '--input-type=module', '-e', CHECKS_SCRIPT,
                           str(ROOT / 'webapp/lib/coordinate-plugins.ts')],
                          input=json.dumps({'outputs': outputs, 'keys': keys, 'inputs': [
                              [[name, base64.b64encode(data).decode()] for name, data in files] for files in inputs]}),
                          capture_output=True, text=True, timeout=120, check=True)
    page = json.loads(done.stdout)
    host_outputs = [_message(layout_files.checked_writer_files, answer['files']) for answer in outputs]
    host_inputs = [_message(layout_files.decoded_files, files) for files in inputs]
    assert page['outputs'] == host_outputs
    assert page['inputs'] == host_inputs
    assert sum(not message for message in host_outputs) == 9 + len(PLAIN_NAMES) + len(APFS_DISTINCT)
    assert sum(not message for message in host_inputs) == 5
    assert page['keys'] == [layout_files.writer_name_key(name) for name in keys]


KEYS_SCRIPT = r'''
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const { writerNameKey } = await import(pathToFileURL(process.argv[1]).href);
const names = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(names.map(name => (/\p{Cn}/u.test(name) ? null : writerNameKey(name)))));
'''


@pytest.mark.skipif(shutil.which('node') is None, reason='Node runs the web app check')
def test_the_page_folds_every_character_as_the_host_does():
    """``writerNameKey`` and ``writer_name_key`` agree on every code point both know (the page's Unicode may be newer
    than the host's: a code point Node does not know is left out), and on the names of the pairs above."""
    names = [chr(code) for code in range(0x110000) if unicodedata.category(chr(code)) not in ('Cs', 'Cn')]
    names += [name for pair in FOLDED_PAIRS + APFS_PAIRS + APFS_DISTINCT for name in pair]
    done = subprocess.run(['node', '--input-type=module', '-e', KEYS_SCRIPT,
                           str(ROOT / 'webapp/lib/coordinate-plugins.ts')],
                          input=json.dumps(names), capture_output=True, text=True, timeout=120, check=True)
    page = json.loads(done.stdout)
    known = [(name, key) for name, key in zip(names, page) if key is not None]
    assert len(known) > 0.99 * len(names)
    assert [key for _, key in known] == [layout_files.writer_name_key(name) for name, _ in known]


# --- /4, checked alike in three places ---------------------------------------------------------------------------

def source(**changes) -> dict:
    value = {'schema': 'electrode-coordinate-source/4', 'format': 'extension/1',
             'files': [{'name': 'scalp.s10', 'sha256': HEX}], 'coordinate_system': 'ernie_native_mm', 'unit': 'mm',
             'coordinate_system_description': layout_files.PLUGIN_NATIVE_DESCRIPTION, 'region_index_base': 0,
             'region_description': layout_files.PLUGIN_REGION_DESCRIPTION, 'conversion': None,
             'region_assignment': {'method': 'file'}, 'extension': copy.deepcopy(EXTENSION)}
    for path, item in changes.items():
        target, parts = value, path.split('__')
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        if item is UNDEFINED:
            del target[parts[-1]]
        else:
            target[parts[-1]] = item
    return value


LONG_WHEEL_VALUE = '2.1.3 ' + '.'.join(
    f'{python}-{python}-{platform}' for python in ('cp310', 'cp311', 'cp312', 'cp313')
    for platform in ('manylinux_2_17_x86_64', 'manylinux2014_x86_64', 'musllinux_1_2_x86_64', 'macosx_11_0_arm64',
                     'macosx_10_9_universal2'))


def corpus() -> dict[str, tuple[dict, bool]]:
    head = layout_files.design_from_points(
        {'names': [f'C{i}' for i in range(16)], 'xyz': [[x / 10 for x in row] for row in fs.bank_points(16)],
         'unit': 'cm', 'frame': 'head', 'landmarks': {k: [x / 10 for x in v] for k, v in fs.ernie_landmarks().items()},
         'regions': [0] * 8 + [1] * 8},
        [{'name': 'h.s10', 'text': '', 'sha256': HEX}], EXTENSION, root=str(ROOT))['source_metadata']
    accepted = {
        'native': source(), 'head': head,
        'two files': source(files=[{'name': 'a', 'sha256': HEX}, {'name': 'b', 'sha256': 'cd' * 32}]),
        'balanced': source(region_assignment={'method': 'balanced-spatial/1', 'region_count': 2}),
        'options of every kind': source(extension__options={'a': True, 'b': -1.5, 'c': '', 'd': 'x' * 256, 'e': 0}),
        'no options': source(extension__options={}),
        'dependencies': source(extension__entry__distributions={'numpy': '2.1.0'}),
        'reordered': dict(reversed(list(source().items()))),
        'sixteen files': source(files=[{'name': f'{i}', 'sha256': HEX} for i in range(16)]),
        # What an identity entry may hold, /4 holds (review of slice 10, L7): no string of the entry has a length of
        # its own. A wheel that lists many platform tags enters its dependency as "<version> <tag>.<tag>...".
        'a long wheel tag': source(extension__entry__distributions={'numpy': LONG_WHEEL_VALUE}),
        'a long local version': source(extension__entry__version='0.1.0.post3.dev12+' + '.'.join(['g' + HEX[:40]] * 6)),
        'a version with a tab': source(extension__entry__version='1.0\t'),
        'a deep resource': source(extension__entry__code={'s10format': HEX,
                                                          's10-formats/' + 'data/' * 300 + 'table.json': HEX}),
        'many modules': source(extension__entry__code={f's10format.m{i}': HEX for i in range(5000)}),
        'many dependencies': source(extension__entry__distributions={f'dep{i}': '1.0 pip' for i in range(1500)}),
    }
    huge_scale = copy.deepcopy(head)
    huge_scale['conversion']['scale'] = 10 ** 400
    refused = {
        # A number beyond a double is refused alike, never an OverflowError (review of slice 10, L6).
        'a huge option': source(extension__options={'a': 10 ** 400}),
        'a huge base': source(region_index_base=10 ** 400), 'a huge scale': huge_scale,
        # The identity entry's own rules (review of slice 10, L7), and the bound of the whole entry.
        'an entry over its bound': source(extension__entry__distributions={'numpy': 'x' * (64 << 20)}),
        'a distribution not normalized': source(extension__entry__distribution='S10_Formats'),
        'a lone surrogate in a version': source(extension__entry__version='1.0\ud800'),
        'a code name neither module nor resource': source(extension__entry__code={'not a module': HEX}),
        'a resource of another distribution': source(extension__entry__code={'other/table.json': HEX}),
        'a dependency named as the plugin': source(extension__entry__distributions={'s10-formats': '0.1.0 pip'}),
        'a blank dependency value': source(extension__entry__distributions={'numpy': ''}),
        'a bad entry point': source(extension__entry__entry_point='s10format'),
        'other format': source(format='extension/2'), 'no files': source(files=[]),
        'seventeen files': source(files=[{'name': f'{i}', 'sha256': HEX} for i in range(17)]),
        'same name twice': source(files=[{'name': 'a', 'sha256': HEX}, {'name': 'a', 'sha256': HEX}]),
        'a directory': source(files=[{'name': 'd/a', 'sha256': HEX}]),
        'not hex': source(files__0__sha256='AB' * 32), 'a file member more': source(files=[{'name': 'a',
                                                                                         'sha256': HEX, 'x': 1}]),
        'another frame': source(coordinate_system='mni_mm'), 'another unit': source(unit='cm'),
        'base one': source(region_index_base=1), 'blank description': source(region_description=' '),
        'no conversion member': source(conversion=UNDEFINED), 'a member more': source(extra=1),
        'a bad conversion': source(conversion={'method': 'head-landmarks-surface/1'}),
        'a bad assignment': source(region_assignment={'method': 'other'}),
        'no extension': source(extension=UNDEFINED), 'a bad name': source(extension__id='Table'),
        'a one-word name': source(extension__id='table'), 'a long name': source(extension__id='a.' + 'b' * 63),
        'an extension member more': source(extension__describe={}),
        'no entry code': source(extension__entry__code={}),
        'a bad code digest': source(extension__entry__code={'m': 'x'}),
        'an entry member more': source(extension__entry__extra=1),
        'a blank distribution': source(extension__entry__distribution=''),
        'a bad digest': source(extension__identity_sha256='x'),
        'seventeen options': source(extension__options={f'o{i}': i for i in range(17)}),
        'a nested option': source(extension__options={'a': {'b': 1}}),
        'a list option': source(extension__options={'a': [1]}), 'a null option': source(extension__options={'a': None}),
        'a long option': source(extension__options={'a': 'x' * 257}),
        'a bad option name': source(extension__options={'A': 1}),
        'options not an object': source(extension__options=[]),
    }
    return {**{name: (value, True) for name, value in accepted.items()},
            **{name: (value, False) for name, value in refused.items()}}


def _python(value: dict) -> dict:
    out = {}
    for name, validate in (('core', validate_coordinate_source), ('schema', normalize_coordinate_source)):
        try:
            out[name] = jsjson.stringify(validate(json.loads(json.dumps(value))))
        except ValueError:
            out[name] = None
    return out


NODE_SCRIPT = r'''
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const { validateCoordinateSource, coordinateSourceFiles } = await import(pathToFileURL(process.argv[1]).href);
const cases = JSON.parse(readFileSync(0, 'utf8'));
const out = {};
for (const [name, value] of Object.entries(cases)) {
  try {
    const checked = validateCoordinateSource(value);
    out[name] = [JSON.stringify(checked), coordinateSourceFiles(checked)];
  } catch {
    out[name] = null;
  }
}
process.stdout.write(JSON.stringify(out));
'''


@REAL_BANK
@pytest.mark.skipif(shutil.which('node') is None, reason='Node runs the web app contract')
def test_the_three_validators_of_v4_agree():
    cases = corpus()
    done = subprocess.run(['node', '--input-type=module', '-e', NODE_SCRIPT,
                           str(ROOT / 'webapp/contracts/coordinate-source.mjs')],
                          input=json.dumps({name: value for name, (value, _) in cases.items()}),
                          capture_output=True, text=True, timeout=120, check=True)
    node = json.loads(done.stdout)
    for name, (value, expected) in cases.items():
        python = _python(value)
        assert (python['core'] is not None, python['schema'] is not None, node[name] is not None) == (expected,) * 3, \
            name
        if expected:
            assert python['core'] == python['schema'] == node[name][0] == jsjson.stringify(value), name
            assert node[name][1] == layout_files_source_files(value), name


def layout_files_source_files(value: dict) -> str:
    from eeglayoutlab.core.coordinate_source import coordinate_source_files

    return coordinate_source_files(value)


# --- P12: one result, each submission's source -------------------------------------------------------------------

@pytest.fixture(scope='module')
def plugin_python(tmp_path_factory):
    base = tmp_path_factory.mktemp('provenance')
    return fs.install(Scratch(base), base, enable=False)[1]


def builtin_and_plugin(python: str, tmp_path: Path) -> tuple[dict, dict]:
    """The same 16 points read by the built-in BIDS reader and by the plugin ``s10.table`` (as the format worker)."""
    from eeglayoutlab.jobs import formats

    original = validate_design({'schema': 'eeg-electrode-design/1', 'coordinate_system': 'ernie_native_mm',
                                'unit': 'mm', 'name': 'shared', 'xyz_mm': fs.bank_points(16),
                                'region_indices': [0] * 8 + [1] * 8})
    exported = layout_files.export_layout(layout_files.exportable_layout(original), 'bids', root=str(ROOT))
    tmp_path.mkdir(parents=True, exist_ok=True)
    for item in exported:
        (tmp_path / item['name']).write_text(item['text'], encoding='utf-8')
    builtin = layout_files.read_layout(
        [str(tmp_path / item['name']) for item in exported],
        lambda path: {'name': os.path.basename(path), 'text': Path(path).read_text(encoding='utf-8')},
        root=str(ROOT))
    table = fs.table_text(builtin['xyz_mm'], prefix='P')
    enable_directly(python, [fs.DISTRIBUTION])
    plugin = formats.read_design(str(ROOT), python, 's10.table', {}, [('shared.s10', table.encode('utf-8'))])
    return builtin, plugin


def evaluation(design: dict) -> dict:
    scientific = {key: value for key, value in design.items() if key not in ('electrode_names', 'source_metadata')}
    return {'action': 'evaluate', 'design': {**scientific, 'name': 'shared'}, 'radius_mm': 6, 'seed': 42}


def submission(design: dict) -> dict:
    return {'schema': 'design-submission/1', 'request': evaluation(design),
            'electrode_names': design['electrode_names'], 'source_metadata': design['source_metadata']}


IDENTITY = {'test_identity': 'frozen'}


class _Adapter:
    """The design adapter's prepare (``jobs.kinds.DesignAdapter``) with a frozen identity, and a cache hit for
    every key (a stored result): no worker runs."""

    def __init__(self) -> None:
        self.callbacks: list = []

    async def prepare(self, raw):
        submitted = design_submission(raw)
        request = normalize_design_request(submitted['request'])
        key = request_key(request, IDENTITY)
        prepared = {'request': request, 'key': key, 'ctx': {'identity': IDENTITY, 'key': key}}
        for name in ('electrode_names', 'source_metadata'):
            if js_truthy(submitted.get(name, UNDEFINED)):
                prepared[name] = submitted[name]
        return prepared

    async def lookup(self, prepared):
        return {'hit': True, 'job': {'id': str(uuid.uuid4()), 'key': prepared['key'], 'status': 'completed',
                                     'message': '设计评价已完成', 'progress': 1, 'result': {'request': prepared['request']},
                                     'cached': True}}

    async def start(self, prepared):
        raise AssertionError('no worker runs')

    def get(self, id):
        return None

    def busy(self):
        return False

    def pid(self):
        return None

    def cancel(self, id):
        raise AssertionError('no cancellation')

    def on_finish(self, callback):
        self.callbacks.append(callback)


@REAL_BANK
def test_a_builtin_and_a_plugin_reading_share_one_result_and_each_keeps_its_source(plugin_python, tmp_path):
    builtin, plugin = builtin_and_plugin(plugin_python, tmp_path / 'files')
    assert builtin['source_metadata']['schema'] == 'electrode-coordinate-source/1'
    assert plugin['source_metadata']['schema'] == 'electrode-coordinate-source/4'
    assert builtin['xyz_mm'] == plugin['xyz_mm'] and builtin['region_indices'] == plugin['region_indices']
    assert builtin['electrode_names'] != plugin['electrode_names']
    requests = [normalize_design_request(evaluation(design)) for design in (builtin, plugin)]
    assert jsjson.stringify(requests[0]) == jsjson.stringify(requests[1])
    assert request_key(requests[0], IDENTITY) == request_key(requests[1], IDENTITY)

    workspace = tmp_path / 'W'
    workspace.mkdir()
    store = lambda: ElectrodeAnnotations.local(str(workspace.joinpath(*WORKSPACE_ANNOTATIONS)), str(tmp_path / 'R'))
    adapter = _Adapter()
    queue = WorkspaceQueue(str(workspace / '.eeglayoutlab'), {'design-evaluation': adapter}, annotations=store())

    async def body() -> None:
        nonlocal queue
        first = await queue.submit('design-evaluation', submission(builtin))
        second = await queue.submit('design-evaluation', submission(plugin))
        again = await queue.submit('design-evaluation', submission(plugin))
        assert first['job']['key'] == second['job']['key'] == again['job']['key']
        assert first['job']['annotation_id'] != second['job']['annotation_id'] == again['job']['annotation_id']
        for _ in range(2):
            for answer, design in ((first, builtin), (second, plugin)):
                task = queue.own(answer['job']['id'])
                shown = await queue.view(task, False, answer['job']['annotation_id'])
                annotation = shown['electrode_annotation']
                assert annotation['source_metadata'] == design['source_metadata']
                assert annotation['electrode_names'] == design['electrode_names']
            queue.dispose()
            queue = WorkspaceQueue(str(workspace / '.eeglayoutlab'), {'design-evaluation': adapter},
                                   annotations=store())
        queue.dispose()

    asyncio.run(body())
    stored = sorted(path.read_text(encoding='utf-8') for path in workspace.joinpath(*WORKSPACE_ANNOTATIONS).iterdir())
    assert len(stored) == 2 and sum('electrode-coordinate-source/4' in text for text in stored) == 1


@REAL_BANK
def test_design_files_keep_the_source(plugin_python, tmp_path):
    _, plugin = builtin_and_plugin(plugin_python, tmp_path / 'files')
    # A design's own file.
    path = tmp_path / 'design.json'
    path.write_text(jsjson.stringify(plugin, indent=2) + '\n', encoding='utf-8')
    read = lambda name: {'name': os.path.basename(name), 'text': Path(name).read_text(encoding='utf-8')}  # noqa: E731
    assert layout_files.read_layout([str(path)], read, root=str(ROOT)) == plugin
    # The built-in BIDS export carries it (EEGLayoutLabSourceMetadata), and the built-in reader keeps it.
    exported = layout_files.export_layout(layout_files.exportable_layout(plugin), 'bids', root=str(ROOT))
    directory = tmp_path / 'bids'
    directory.mkdir()
    for item in exported:
        (directory / item['name']).write_text(item['text'], encoding='utf-8')
    again = layout_files.read_layout([str(directory / item['name']) for item in exported], read, root=str(ROOT))
    assert again['source_metadata'] == plugin['source_metadata']
    assert again['xyz_mm'] == plugin['xyz_mm']


def test_bundles_carry_each_submissions_source(tmp_path):
    from service.library_support import NODE_ANNOTATIONS, NAMES, library_root, sha, write_annotation
    from service.service_support import PORT, TOKENS, asgi_request
    from eeglayoutlab.jobs.runtime import runtime_config
    from eeglayoutlab.server.app import ServiceConfig, create_app
    from eeglayoutlab.server.workspace import UserContext

    root, workspace = tmp_path / 'root', tmp_path / 'workspace'
    record = library_root(root, 'python3')['design']['default']
    sources = [source(), source(files=[{'name': 'other.s10', 'sha256': 'cd' * 32}])]
    ids = []
    for owner, value in zip(('first', 'second'), sources):
        identity = {'schema': ANNOTATION_SCHEMA, 'owner': owner, 'record_id': record,
                    'request_sha256': sha(owner + record), 'xyz_sha256': sha('xyz'), 'regions_sha256': sha('regions'),
                    'electrode_names': NAMES, 'source_metadata': value}
        ids.append(write_annotation(root / NODE_ANNOTATIONS, {'id': jsjson.sha256_hex(identity), **identity}))
    app = create_app(ServiceConfig(root=str(root), port=PORT, tokens=TOKENS,
                                   user=UserContext.local(str(workspace), str(root)),
                                   runtime=runtime_config(str(root), 'python3', env={})))
    for id, value in zip(ids, sources):
        reply = asgi_request(app, 'GET', f'/api/local-compute/library/{record}/bundle?annotation_id={id}')
        assert reply.status == 200, reply.body[:300]
        bundle = jsjson.parse(reply.body.decode('utf-8'))
        assert bundle['electrode_annotation']['source_metadata'] == value
        assert bundle['record']['electrode_annotation']['source_metadata'] == value
