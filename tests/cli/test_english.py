"""The command line's refusals in English (plan 0007, slice 4): ``cli.english`` gives the web app's English.

``english`` is the app's ``translateText(text, 'en')`` (``webapp/lib/i18n/core.ts``) on the package's copies of the
app's catalogs. With Node the two are run on every text of the catalogs, every template filled, the service's own
refusals and texts that test the edges (white space, isolated runs, the plural of one); they give the same text.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from eeglayoutlab.cli import english as english_module, science
from eeglayoutlab.cli.english import english
from eeglayoutlab.jobs import formats
from eeglayoutlab.schemas import options as schema_options, radius_search

ROOT = Path(__file__).resolve().parents[2]
CJK = re.compile('[\u3400-\u9fff]')

TRANSLATE_SCRIPT = r'''
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const { translateText } = await import(pathToFileURL(process.argv[1]).href);
const texts = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(texts.map(text => translateText(text, 'en'))));
'''


def _entries() -> list[dict]:
    return [entry for name in english_module.CATALOGS
            for entry in json.loads((ROOT / name).read_text(encoding='utf-8')).values()]


def _texts() -> list[str]:
    entries = _entries()
    sources = [entry['source'] for entry in entries]
    filled = []
    for index, source in enumerate(source for source in sources if '{{' in source):
        # A Chinese text of the catalogs for the first value (translated again, as a nested message), plain values
        # for the rest.
        filled.append(re.sub(r'\{\{(\d+)\}\}', lambda token: '计算未完成，错误记录已保存' if token.group(1) == '0'
                             else f'v{index}', source))
    service = [schema_options.SEED_INDEX_VALUE, schema_options.SPACING_VALUE, radius_search.HEAD_ID_VALUE,
               radius_search.TIME_LIMIT, *formats.FORMAT_REASONS.values(),
               formats.FormatError('worker_failed', 'coordinate_formats:fx.names').args[0]]
    edges = ['', '   ', ' 计算未完成，错误记录已保存 ', '计算未完成，　错误记录已保存', '﻿计算未完成，错误记录已保存',
             '插件 ⁨计算未完成⁩ 的选项 x 无效：y', '⁦未闭合的数据', 'no catalog knows this', 'AR 区',
             '1 regions and 2 regions', '头模：ixi002', '甲、乙、丙']
    return sources + filled + service + edges


def test_the_catalogs_are_the_packages_copies_of_the_app_s():
    assert english_module.stale() == [] and all(english_module.copy_path(name).is_file()
                                                for name in english_module.CATALOGS)
    assert not set(english_module.CATALOGS) & set(english_module.resources.NAMES)  # no worker's resource
    assert english('计算未完成，错误记录已保存') == 'The calculation did not complete. An error record was saved.'
    assert english(None) is None and english('') == '' and english('no catalog knows this') == 'no catalog knows this'


@pytest.mark.skipif(shutil.which('node') is None, reason='Node runs the web app check')
def test_the_command_line_translates_as_the_app_does():
    texts = _texts()
    done = subprocess.run(['node', '--input-type=module', '-e', TRANSLATE_SCRIPT,
                           str(ROOT / 'webapp/lib/i18n/core.ts')],
                          input=json.dumps(texts), capture_output=True, text=True, timeout=300, check=True)
    page = json.loads(done.stdout)
    # The command line gives the app's English, or keeps a text that no entry or template matches as it is, where
    # the app replaces phrases and punctuation inside it (``cli.english``): never another English.
    mine = [english(text) for text in texts]
    differ = [(text, theirs, ours) for text, theirs, ours in zip(texts, page, mine)
              if ours != theirs and ours != text and not CJK.search(ours)]
    assert not differ, differ[:5]
    assert sum(ours == theirs for ours, theirs in zip(mine, page)) > 4000
    assert english(science.ONE_FILE) == science.ONE_FILE


def test_a_text_no_entry_matches_is_kept_whole():
    """The app would give "格式Plugins写出的…" for a sentence it does not know that holds the phrase "插件", and turn a
    folder named "插件" into "Plugins"; the command line prints such text as it is, without the app's punctuation
    either (review of slice 4)."""
    for text in ('格式插件写出的文件名重复（在输出目录的另一个文件系统中）。', '/data/插件/design.json', 'a、b：c.json',
                 '1 regions/x.json', '未知：甲、乙'):
        assert english(text) == text
    assert english('计算未完成，错误记录已保存（插件 x，原因 worker_failed：未知中文细节）') == (
        'The calculation did not complete. An error record was saved. (plugin x, reason worker_failed: 未知中文细节)')


def test_a_refusal_of_the_command_line_is_printed_in_english(tmp_path, monkeypatch, capsys):
    """``search --seed-index 10``: the service's refusal, printed as the app shows it in English; the error file keeps
    the service's text (plan 0007, slice 4; 0006's known limit)."""
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(tmp_path / 'data'))
    status = science.run_science(['search', '--regions', '2', '--radius', '35', '--mode', 'preset', '--masks',
                                  'AL,AR', '--electrodes', '8', '--seed-index', '10', '--out-dir', str(tmp_path)])
    err = capsys.readouterr().err
    assert status == 1 and '  failed: The search seed index must be an integer from 0 to 9' in err, err
    assert not CJK.search(err), err
    assert json.loads((tmp_path / 'search.error.json').read_text(encoding='utf-8'))['error'] == \
        schema_options.SEED_INDEX_VALUE
