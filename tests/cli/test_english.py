"""The command line's refusals in English (plan 0007, slice 4): ``cli.english`` gives the web app's English.

``english`` is the app's ``translateText(text, 'en')`` (``webapp/lib/i18n/core.ts``) on the package's copies of the
app's catalogs. With Node the two are run on every text of the catalogs, every template filled, the service's own
refusals and texts that test the edges (white space, isolated runs, the plural of one); they give the same text.
"""
from __future__ import annotations

import ast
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


def _stage_texts() -> dict[str, str]:
    """The text of every ``progress(…)`` and ``report(…)`` call of the package, a value as ``7``, and its file."""
    def texts(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.JoinedStr):
            yield ''.join(part.value if isinstance(part, ast.Constant) else '7' for part in node.values)
        elif isinstance(node, ast.IfExp):
            yield from texts(node.body)
            yield from texts(node.orelse)

    found = {}
    for path in sorted((ROOT / 'src/eeglayoutlab').rglob('*.py')):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', None)) in ('progress',
                                                                                                          'report'):
                for argument in (*node.args, *(keyword.value for keyword in node.keywords)):
                    found.update((text, str(path.relative_to(ROOT))) for text in texts(argument) if CJK.search(text))
    return found


def test_every_stage_a_worker_reports_has_an_english_text():
    found = _stage_texts()
    assert len(found) > 40
    assert not {text: file for text, file in found.items() if CJK.search(english(text))}


def _summary(label: str, file: str, recording_sha256: str) -> dict:
    names = ['Fp1', 'Fp2', 'F3', 'F4', 'C3', 'Cz', 'C4', 'P3', 'Pz', 'O1']
    covariance = [[(1.5 if i == j else 0.3 / (abs(i - j) + 1.0)) for j in range(len(names))] for i in range(len(names))]
    return {'schema': 'eeg-covariance-summary/1', 'label': label, 'channels': names, 'covariance': covariance,
            'processing': {'band_hz': [1, 40]},
            'source': {'file': file, 'sha256': label.encode().hex().ljust(64, '0'),
                       'recording_sha256': recording_sha256}}


def test_a_prior_fitted_on_a_test_recording_is_refused_in_english(tmp_path, monkeypatch, capsys):
    """``channels --test --prior``: a data prior whose ``inputs`` list a test recording (renamed: the hashes decide)
    is refused before anything is written (exit 2), its message printed as the app shows it in English; a prior fitted
    on the training summaries only is accepted and says so (``prior.independent_of_test``)."""
    monkeypatch.setenv('EEGLAYOUTLAB_DATA_DIR', str(tmp_path / 'data'))
    message = '数据先验的拟合摘要包含检验录制：held.edf'
    assert english(message) == 'The data prior was fitted on a test recording: held.edf.'
    train = _summary('train', 'train.edf', 'a' * 64)
    held = _summary('held', 'held.edf', 'b' * 64)
    fitted = [{'label': s['label'], 'file': s['source']['file'], 'sha256': s['source']['sha256'], 'channels': 10,
               'epochs_used': 100, 'recording_sha256': s['source']['recording_sha256']} for s in (train, held)]
    model = train['covariance']
    prior = {'schema': 'eeg-data-prior/1', 'id': '0123456789abcdef', 'channels': train['channels'], 'band_hz': [1, 40],
             'channel_model': {'data_prior': model, 'area_prior': model}, 'inputs': fitted}
    for name, value in (('train.json', train), ('held.json', {**held, 'source': {**held['source'], 'file': 'x.edf'}}),
                        ('prior.json', prior), ('training-prior.json', {**prior, 'inputs': fitted[:1]})):
        (tmp_path / name).write_text(json.dumps(value), encoding='utf-8')
    out, figure = tmp_path / 'out/subset.json', tmp_path / 'out/subset.svg'
    argv = ['channels', str(tmp_path / 'train.json'), '--test', str(tmp_path / 'held.json'), '--counts', '3',
            '--draws', '10', '--figure', str(figure), '--out', str(out)]
    status = science.run_science([*argv, '--prior', str(tmp_path / 'prior.json')])
    captured = capsys.readouterr()
    assert (status, captured.out, captured.err) == (
        2, '', 'error: The data prior was fitted on a test recording: x.edf.\n')
    assert not out.exists() and not figure.exists() and not (tmp_path / 'out').exists()
    status = science.run_science([*argv, '--prior', str(tmp_path / 'training-prior.json')])
    assert status == 0, capsys.readouterr().err
    assert json.loads(out.read_text(encoding='utf-8'))['prior'] == {'id': '0123456789abcdef',
                                                                     'independent_of_test': True}
