/**
 * Coordinate-format plugins on the coordinate page (plan 0006, slice 10; design 0006, sections 4 and 8, P11):
 * what `GET /api/extensions` offers (readers on the import page, writers with the exports), a suffix that only
 * suggests a reader, options made canonical, files checked and sent as their exact bytes, a writer's files checked
 * again before any is offered for download, the two routes posted with the session token and never retried, the
 * panels shown only with an offered plugin, the plugin's own text isolated, and every message of the routes and the
 * page in both languages. `tests/test_conversion_provenance.py` checks the page's file and name checks against the
 * host's.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { PLUGIN_API_VERSION } from '../lib/plugin-options.ts';
import { translateText } from '../lib/i18n/core.ts';
import {
  FAILED_FORMATS, FORMAT_FILE_BYTES, FORMAT_FILES_LIMIT, FORMAT_TIMEOUT_MS, FORMAT_WRITER_NAME_BYTES, LOADING_FORMATS, attempts, base64Bytes,
  exportBody, formatOffer, formatOptions, importFailures, inputProblem, readBody, suggestedFormats, writeOutcome, writeView, writerFiles, writerName,
  writerNameKey, writerNameProblem,
} from '../lib/coordinate-plugins.ts';
import { exportWithFormat, readWithFormat } from '../client/coordinate-formats.ts';
import { ApiError } from '../client/task-client.ts';

const root = path.resolve(import.meta.dirname, '..');
const source = file => fs.readFileSync(path.join(root, '..', file), 'utf8');
const HAN = /[㐀-鿿]/;
/** A lone surrogate, built (the node test map reads this file's literals as well-formed text). */
const LONE = String.fromCharCode(0xd800);

/** A format declaration as the host makes it canonical (the scratch table of tests/plugins/format_support.py). */
const TABLE = {
  api: '>=0.1.0,<0.2.0', capabilities: {},
  description: { en: 'Name, x, y, z and a region, a line.', 'zh-CN': '每行一个电极：名称、x、y、z和分区。' },
  label: { en: 'Scratch table', 'zh-CN': '临时表格' },
  option_schema: { additionalProperties: false, properties: {
    regions: { default: true, type: 'boolean', 'x-label': { en: 'Read regions', 'zh-CN': '读取分区' } },
    unit: { default: 'mm', enum: ['mm', 'cm', 'm'], type: 'string', 'x-label': { en: 'Unit', 'zh-CN': '单位' } },
  }, type: 'object' },
  read: true, suffixes: ['.s10'], write: true,
};
const declaration = (changes = {}) => ({ ...structuredClone(TABLE), ...changes });
const entry = (name, document, extra = {}) => ({
  group: 'coordinate_formats', name, builtin: false, distribution: 's10-formats', version: '0.1.0', status: 'ready', declaration: document,
  reason: null, detail: null, at: null, ...extra,
});
const extensions = (plugins, overrides = {}) => ({
  schema: 'eeglayoutlab-extensions/1', api_version: PLUGIN_API_VERSION, plugins: true,
  builtins: { noise_models: ['iid'], metrics: [], coordinate_formats: [] },
  environments: [
    { roles: ['search'], plugins: [entry('search.only', declaration())] },
    { roles: ['evaluation'], plugins },
  ],
  ...overrides,
});
const READY = [
  entry('s10.table', declaration()),
  entry('s10.reader', declaration({ write: false, suffixes: ['.tsv', '.json'], label: { en: 'Pair reader' } })),
  entry('s10.writer', declaration({ read: false, label: { en: 'Writer \u202eevil' } })),
];
const offer = formatOffer(extensions(READY));

void test('the coordinate page offers the ready format plugins of the evaluation interpreter, readers and writers apart', () => {
  assert.equal(offer.status, 'ready');
  assert.deepEqual(offer.readers.map(format => format.name), ['s10.reader', 's10.table']);
  assert.deepEqual(offer.writers.map(format => format.name), ['s10.table', 's10.writer']);
  const table = offer.readers[1];
  assert.deepEqual([table.distribution, table.version, table.suffixes, table.read, table.write], ['s10-formats', '0.1.0', ['.s10'], true, true]);
  assert.deepEqual(table.declaration.options.map(spec => spec.name), ['regions', 'unit']);
  // Not offered: a built-in, one not ready, two of one name, a declaration refused, another group, another interpreter.
  const others = formatOffer(extensions([
    ...READY, entry('s10.builtin', declaration(), { builtin: true }), entry('s10.off', declaration(), { status: 'disabled' }),
    entry('s10.twice', declaration()), entry('s10.twice', declaration()), entry('s10.bad', declaration({ suffixes: ['s10'] })),
    entry('s10.neither', declaration({ read: false, write: false })),
    { ...entry('s10.noise', declaration()), group: 'noise_models' },
  ]));
  assert.deepEqual([others.readers, others.writers].map(list => list.map(format => format.name)),
    [['s10.reader', 's10.table'], ['s10.table', 's10.writer']]);
  assert.ok(!offer.readers.concat(offer.writers).some(format => format.name === 'search.only'));
});

void test('nothing is offered without a listing, and an unlisted interpreter is a failure the page may read again', () => {
  for (const document of [null, [], {}, { ...extensions(READY), schema: 'other' }, { ...extensions(READY), environments: null }])
    assert.equal(formatOffer(document), FAILED_FORMATS);
  assert.equal(formatOffer(extensions(READY, { environments: [{ roles: ['evaluation'], error: 'timeout', plugins: null }] })), FAILED_FORMATS);
  // `serve --no-plugins`, another interface, no evaluation interpreter: ready, and nothing offered.
  for (const document of [extensions(READY, { plugins: false }), extensions(READY, { api_version: '0.2.0' }),
    extensions(READY, { environments: [{ roles: ['search'], plugins: READY }] })]) {
    const none = formatOffer(document);
    assert.deepEqual([none.status, none.readers.length, none.writers.length], ['ready', 0, 0]);
  }
  assert.equal(LOADING_FORMATS.status, 'loading');
});

void test('a suffix only suggests a reader: every file must match, case aside, and nothing is chosen', () => {
  const names = list => suggestedFormats(offer.readers, list).map(format => format.name);
  assert.deepEqual(names(['cap.S10']), ['s10.table']);
  assert.deepEqual(names(['electrodes.tsv', 'coordsystem.JSON']), ['s10.reader']);
  assert.deepEqual(names(['cap.s10', 'electrodes.tsv']), []);
  assert.deepEqual(names(['.s10']), []);
  assert.deepEqual(names([]), []);
  // The page reads with the plugin chosen, whatever the suffixes: the body names it, never a suggestion.
  assert.equal(readBody('s10.table', {}, [{ name: 'cap.tsv', bytes: new Uint8Array() }]).reader, 's10.table');
});

void test('options are the declaration\'s canonical options, from what the fields hold', () => {
  const table = offer.readers[1];
  assert.deepEqual(formatOptions(table, {}).options, { regions: true, unit: 'mm' });
  assert.deepEqual(formatOptions(table, { unit: 'cm', regions: false }).options, { regions: false, unit: 'cm' });
  assert.deepEqual(formatOptions(table, { unit: 'km' }), { ok: false, code: 'enum', at: 'unit' });
  // An option the declaration no longer has is left out, not sent.
  assert.deepEqual(formatOptions(table, { unit: 'm', gone: 1 }).options, { regions: true, unit: 'm' });
});

void test('input files are checked as the service checks them, and sent as their exact bytes', () => {
  const utf8 = new TextEncoder().encode('a,1,2,3\r\n');
  const bom = new Uint8Array([0xef, 0xbb, 0xbf, ...utf8]);
  assert.equal(inputProblem([{ name: 'a.s10', bytes: utf8 }, { name: 'b.s10', bytes: bom }]), '');
  assert.equal(inputProblem([]), `格式插件一次读取1–${FORMAT_FILES_LIMIT}个文件。`);
  assert.equal(inputProblem([{ name: 'a/b', bytes: utf8 }]), '文件名须为不含目录的文本（至多200个字符）。');
  assert.equal(inputProblem([{ name: 'a', bytes: utf8 }, { name: 'a', bytes: utf8 }]), '文件名a重复。');
  assert.equal(inputProblem([{ name: 'a', bytes: new Uint8Array(FORMAT_FILE_BYTES + 1) }]), 'a超过64 KB。');
  assert.equal(inputProblem([{ name: 'a', bytes: new Uint8Array([0xff]) }]), 'a不是UTF-8文本。');
  const bytes = Uint8Array.from({ length: 0x8000 * 2 + 7 }, (_, index) => (index * 131) % 256);
  assert.equal(base64Bytes(bytes), Buffer.from(bytes).toString('base64'));
  const body = readBody('s10.table', { unit: 'cm' }, [{ name: 'b.s10', bytes: bom }, { name: 'a.s10', bytes: utf8 }], 4);
  assert.deepEqual(body, { reader: 's10.table', options: { unit: 'cm' }, region_count: 4, files: [
    { name: 'b.s10', bytes_base64: Buffer.from(bom).toString('base64') }, { name: 'a.s10', bytes_base64: Buffer.from(utf8).toString('base64') }] });
  assert.ok(!('region_count' in readBody('s10.table', {}, [{ name: 'a', bytes: utf8 }])));
  assert.deepEqual(exportBody('s10.table', {}, { name: 'd' }), { writer: 's10.table', options: {}, design: { name: 'd' } });
  // The page's limits are the host's (layout_files) and it waits longer than the worker may run (jobs.formats).
  const layout = source('src/eeglayoutlab/layout_files.py'), jobs = source('src/eeglayoutlab/jobs/formats.py');
  assert.match(layout, new RegExp(`^PLUGIN_FILES = ${FORMAT_FILES_LIMIT}$`, 'm'));
  assert.match(layout, new RegExp(`^PLUGIN_FILE_BYTES = ${FORMAT_FILE_BYTES}$`, 'm'));
  assert.match(layout, new RegExp(`^PLUGIN_NAME_BYTES = ${FORMAT_WRITER_NAME_BYTES}$`, 'm'));
  assert.ok(FORMAT_TIMEOUT_MS > Number(/^SECONDS = ([\d.]+)$/m.exec(jobs)[1]) * 1000);
});

void test('a writer\'s files are checked again before any is offered for download', () => {
  assert.deepEqual(writerFiles({ files: [{ name: 'layout.s10', text: '# a\n' }, { name: '電極.txt', text: '' }] }),
    { ok: true, files: [{ name: 'layout.s10', text: '# a\n' }, { name: '電極.txt', text: '' }] });
  // Each rule of a name has its own message (T50); a name that breaks several gets the first of them, in this order.
  const NAME_MESSAGES = {
    empty: '格式插件写出的文件名无效：须为非空文本。',
    utf8: '格式插件写出的文件名无效：不是UTF-8文本。',
    long: '格式插件写出的文件名无效：超过255字节（UTF-8）。',
    control: '格式插件写出的文件名无效：含控制字符。',
    direction: '格式插件写出的文件名无效：含方向标记、嵌入、覆盖或隔离字符。',
    unassigned: '格式插件写出的文件名无效：含本机 Unicode 版本尚未分配的字符。',
    separator: '格式插件写出的文件名无效：不能含斜杠或反斜杠。',
    dots: '格式插件写出的文件名无效：不能含“..”。',
    dot: '格式插件写出的文件名无效：不能以点开头。',
    space: '格式插件写出的文件名无效：不能以空白开头或结尾。',
  };
  for (const [name, rule] of [['', 'empty'], [1, 'empty'], [null, 'empty'], ['a' + LONE, 'utf8'], [LONE + 'x'.repeat(300), 'utf8'],
    ['x'.repeat(256), 'long'], ['é'.repeat(128), 'long'], ['a\nb', 'control'], ['a\u0085b', 'control'], ['a\u007fb', 'control'],
    ['a\u202etxt.exe', 'direction'], ['a\u2066b', 'direction'], ['a\u200eb/', 'direction'], ['a\ufdd0b', 'unassigned'],
    ['a\ufdd0/b', 'unassigned'], ['../a', 'separator'], ['a/b', 'separator'],
    ['a\\b', 'separator'], ['..', 'dots'], ['a..b', 'dots'], ['.hidden', 'dot'], [' a', 'space'], ['a ', 'space'], ['\ufeffa', 'space']]) {
    assert.equal(writerName(name), false, JSON.stringify(name));
    assert.equal(writerNameProblem(name), NAME_MESSAGES[rule], JSON.stringify(name));
    assert.deepEqual(writerFiles({ files: [{ name: 'first.txt', text: '' }, { name, text: '' }] }), { ok: false, message: NAME_MESSAGES[rule] });
  }
  for (const message of Object.values(NAME_MESSAGES)) assert.doesNotMatch(translateText(message, 'en'), /[㐀-鿿]|\{\{|\//, message);
  assert.equal(writerName('x'.repeat(FORMAT_WRITER_NAME_BYTES)), true);
  assert.equal(writerFiles({ files: [{ name: 'É.txt', text: '' }, { name: 'e\u0301.TXT', text: '' }] }).message, '格式插件写出的文件名重复（不区分大小写）。');
  // A case-insensitive file system folds more than lower case does (review of slice 10, M1): each pair is one name.
  for (const pair of [['ς.txt', 'σ.txt'], ['ß.txt', 'ss.txt'], ['ſ.txt', 's.txt'], ['ﬀ.txt', 'ff.txt'], ['ᲀ.txt', 'в.txt'], ['ϐ.txt', 'β.txt'], ['µ.txt', 'μ.txt']]) {
    assert.notEqual(pair[0].toLowerCase(), pair[1].toLowerCase(), pair.join());
    assert.equal(writerNameKey(pair[0]), writerNameKey(pair[1]), pair.join());
    assert.equal(writerFiles({ files: pair.map(name => ({ name, text: '' })) }).message, '格式插件写出的文件名重复（不区分大小写）。', pair.join());
  }
  // Names APFS holds as one file that NFC, upper case and lower case kept apart (T51), and names it holds as two that
  // they joined; tests/test_conversion_provenance.py checks the page's keys against the host's for every character.
  for (const pair of [['ẞ.txt', 'ss.txt'], ['ẞ.txt', 'ß.txt'], ['\u0390.txt', '\u03aa\u0301.txt'], ['\u1fb7.txt', '\u1fbc\u0342.txt'],
    ['\u1fd2.txt', '\u03aa\u0300.txt']]) {
    assert.equal(writerNameKey(pair[0]), writerNameKey(pair[1]), pair.join());
    assert.equal(writerFiles({ files: pair.map(name => ({ name, text: '' })) }).message, '格式插件写出的文件名重复（不区分大小写）。', pair.join());
  }
  for (const pair of [['ı.txt', 'i.txt'], ['\u03b1\u03b9\u0342.txt', '\u1fbc\u0342.txt']]) {
    assert.notEqual(writerNameKey(pair[0]), writerNameKey(pair[1]), pair.join());
    assert.equal(writerFiles({ files: pair.map(name => ({ name, text: '' })) }).ok, true, pair.join());
  }
  assert.equal(writerFiles({ files: [] }).message, '格式插件须写出1–16个文件。');
  assert.equal(writerFiles({ files: [{ name: 'a', text: 'é'.repeat(32769) }] }).message, '格式插件写出的文件超过64 KB。');
  assert.equal(writerFiles({ files: [{ name: 'a', text: String.fromCharCode(0xdc00) }] }).message, '格式插件写出的文件不是UTF-8文本。');
  assert.equal(writerFiles({ files: [{ name: 'a', text: '', path: '/tmp/a' }] }).message, '格式插件写出的文件无效。');
  assert.equal(writerFiles(null).ok, false);
});

const answer = (value, status = 200) => ({ ok: status < 400, status, headers: new Headers(), json: async () => value });
const BUSY = '评价通道正在计算（坐标评价、电极编辑、信号模拟或另一次格式转换），请稍后再使用格式插件';

void test('the routes are posted with the session token, never retried, and a refused name never reaches a download', async t => {
  const calls = [];
  let next = [];
  t.mock.method(globalThis, 'fetch', async (url, init = {}) => {
    calls.push({ url, method: init.method ?? 'GET', token: new Headers(init.headers).get('X-EEG-Compute-Token'),
      type: new Headers(init.headers).get('Content-Type'), body: init.body });
    return url === '/api/local-compute/health' ? answer({ token: 'session' }) : next.shift();
  });
  const files = [{ name: 'cap.s10', bytes: new TextEncoder().encode('a') }];
  next = [answer({ design: { schema: 'eeg-electrode-design/1' } })];
  assert.deepEqual(await readWithFormat('s10.table', { unit: 'cm' }, files, 2), { schema: 'eeg-electrode-design/1' });
  assert.deepEqual(calls.map(call => [call.url, call.method]), [['/api/local-compute/health', 'GET'], ['/api/coordinates/read', 'POST']]);
  assert.deepEqual([calls[1].token, calls[1].type], ['session', 'application/json']);
  assert.deepEqual(JSON.parse(calls[1].body), { reader: 's10.table', options: { unit: 'cm' }, region_count: 2, files: [{ name: 'cap.s10', bytes_base64: 'YQ==' }] });
  // A busy slot is the service's 409 and message; the page does not ask again by itself.
  calls.length = 0;
  next = [answer({ error: BUSY, code: 'compute_busy' }, 409)];
  await assert.rejects(readWithFormat('s10.table', {}, files), error => error instanceof ApiError && error.status === 409
    && error.message === BUSY);
  assert.equal(calls.filter(call => call.url === '/api/coordinates/read').length, 1);
  calls.length = 0;
  next = [answer({ files: [{ name: 'layout.s10', text: 'x' }] })];
  assert.deepEqual(await exportWithFormat('s10.table', {}, { name: 'd' }), [{ name: 'layout.s10', text: 'x' }]);
  assert.deepEqual(JSON.parse(calls[1].body), { writer: 's10.table', options: {}, design: { name: 'd' } });
  next = [answer({ files: [{ name: '../layout.s10', text: 'x' }] })];
  await assert.rejects(exportWithFormat('s10.table', {}, { name: 'd' }), error => error instanceof ApiError && error.status === 502
    && error.message === '格式插件写出的文件名无效：不能含斜杠或反斜杠。');
  next = [answer({ nothing: true })];
  await assert.rejects(readWithFormat('s10.table', {}, files), error => error instanceof ApiError && error.status === 502);
});

// Compile UI modules in memory for server rendering, as scripts/check-i18n.mjs does; `stubs` replace modules by their
// path from the web app's root, without a suffix.
function loader(stubs = {}) {
  const modules = new Map();
  return function loadUI(file) {
    if (Object.hasOwn(stubs, file)) return stubs[file];
    let target = path.resolve(root, file);
    if (!fs.existsSync(target)) target = ['.tsx', '.ts', '.json'].map(e => target + e).find(p => fs.existsSync(p));
    if (!target) throw new Error('Fixture module not found: ' + file);
    if (target.endsWith('.json')) return JSON.parse(fs.readFileSync(target, 'utf8'));
    if (modules.has(target)) return modules.get(target).exports;
    const unit = new Module(target); modules.set(target, unit);
    unit.filename = target; unit.paths = Module._nodeModulePaths(path.dirname(target));
    const require = createRequire(target);
    unit.require = (specifier) => {
      if (specifier.startsWith('@/')) return loadUI(specifier.slice(2));
      if (specifier.startsWith('.')) return loadUI(path.relative(root, path.resolve(path.dirname(target), specifier)));
      return require(specifier);
    };
    unit._compile(ts.transpileModule(fs.readFileSync(target, 'utf8'), { compilerOptions: {
      jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true,
    }, fileName: target }).outputText, target);
    return unit.exports;
  };
}
const loadUI = loader();
const { LanguageProvider } = loadUI('components/language-provider.tsx');
const render = (component, props, locale) => renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)));
const visibleText = html => html.replace(/<(script|style|pre|code)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, '').replaceAll('简体中文', '');

void test('the import and export panels appear only with an offered plugin, in both languages, the plugin\'s text isolated', () => {
  const { CoordinateImportFields } = loadUI('features/decision/coordinate-import-fields.tsx');
  const { CoordinateFormatExport } = loadUI('features/decision/coordinate-format-export.tsx');
  const fields = formats => ({ draftNotice: '', importError: '', onImported() {}, onImportError() {}, onFormatImportError() {}, formats, onReloadFormats() {} });
  const exportProps = formats => ({ design: { name: 'd' }, formats, save() {} });
  for (const locale of ['en', 'zh-CN']) {
    const page = render(CoordinateImportFields, fields(offer), locale);
    assert.match(page, /data-format-import/);
    assert.match(page, locale === 'en' ? /Import with a format plugin/ : /用格式插件导入/);
    // A label in an <option> is isolated; the writer's override stays inside its own isolate.
    // Two plugins may share a label: each choice names its plugin.
    assert.match(page, locale === 'en' ? /<option value="s10.table">\u2068Scratch table\u2069 \(s10.table\)<\/option>/ : /<option value="s10.table">\u2068临时表格\u2069（s10.table）<\/option>/);
    const writers = render(CoordinateFormatExport, exportProps(offer), locale);
    assert.match(writers, /data-format-export/);
    assert.match(writers, locale === 'en' ? /<option value="s10.writer">\u2068Writer \u202eevil\u2069 \(s10.writer\)<\/option>/ : /<option value="s10.writer">\u2068Writer \u202eevil\u2069（s10.writer）<\/option>/);
    if (locale === 'en') for (const html of [page, writers]) assert.doesNotMatch(visibleText(html), HAN);
    // Without an offered plugin the page is as before: no panel, no notice.
    for (const formats of [LOADING_FORMATS, FAILED_FORMATS, formatOffer(extensions([]))]) {
      assert.doesNotMatch(render(CoordinateImportFields, fields(formats), locale), /data-format-import|data-formats-unlisted/);
      assert.equal(render(CoordinateFormatExport, exportProps(formats), locale), '');
    }
    assert.doesNotMatch(render(CoordinateImportFields, { ...fields(offer), formats: undefined }, locale), /data-format-import/);
  }
});

void test('the service\'s and the page\'s format messages translate into English', () => {
  const messages = [];
  const python = (file, from = 0) => {
    for (const line of source(file).split('\n').slice(from)) {
      if (!/raise \w+\(|^\s+'\w+': |^NOT_STARTED = /.test(line)) continue;
      for (const [, f, literal] of line.matchAll(/(f?)'([^']*)'/g)) {
        if (!HAN.test(literal)) continue;
        // An f-string's fields as the host fills them: a count, the file limits, the time limit, a name.
        messages.push(!f ? literal : literal.replace(/\{(?:layout_files\.)?PLUGIN_FILES\}/, '16').replace('{PLUGIN_FILE_BYTES // 1024}', '64')
          .replace('{int(SECONDS)}', '30').replace(/\{[^{}]*\}/g, '12'));
      }
    }
  };
  const layout = source('src/eeglayoutlab/layout_files.py').split('\n');
  python('src/eeglayoutlab/layout_files.py', layout.findIndex(line => line.startsWith('# --- Coordinate-format plugins')));
  python('src/eeglayoutlab/jobs/formats.py');
  python('src/eeglayoutlab/adapters/extensions/formats.py');
  python('src/eeglayoutlab/server/routes/coordinates.py');
  for (const file of ['webapp/lib/coordinate-plugins.ts', 'webapp/client/coordinate-formats.ts', 'webapp/features/decision/coordinate-format-import.tsx',
    'webapp/features/decision/coordinate-format-export.tsx']) {
    for (const [, quote, literal] of source(file).matchAll(/(['`])((?:(?!\1)[^\n])*)\1/g))
      if (HAN.test(literal)) messages.push(quote === '`' ? literal.replace(/\$\{FORMAT_FILES_LIMIT\}/g, '16').replace(/\$\{FORMAT_FILE_BYTES \/ 1024\}/g, '64').replace(/\$\{[^}]*\}/g, 'a.s10') : literal);
  }
  assert.ok(messages.length >= 50, String(messages.length));
  for (const message of messages) assert.doesNotMatch(translateText(message, 'en'), /[㐀-鿿]|\{\{\d/, message);
  // A refusal of the worker or the host, as the routes give it, keeps the plugin's key, reason and detail.
  assert.equal(translateText('格式插件读出的坐标点无效（插件 coordinate_formats:s10.few，原因 invalid_points：xyz has 3 points）', 'en'),
    'The points the format plugin read are invalid (plugin coordinate_formats:s10.few, reason invalid_points: xyz has 3 points)');
  assert.equal(translateText('格式插件未在30秒内完成（插件 coordinate_formats:s10.sleeps，原因 timeout）', 'en'),
    'The format plugin did not finish within 30 seconds (plugin coordinate_formats:s10.sleeps, reason timeout)');
  assert.equal(translateText('\u2068Pair reader\u2069未声明这些文件的后缀；仍按所选插件读取。', 'en'),
    '\u2068Pair reader\u2069 does not declare these files\' suffixes; the chosen plugin still reads them.');
});

// --- The review of slice 10 ------------------------------------------------------------------------------------------

void test('a file pick read after a later pick, and a write that ends after its layout changed, are dropped', () => {
  // Numbered attempts: only the latest is applied when it ends (L10).
  const begin = attempts();
  const first = begin(), second = begin();
  assert.deepEqual([first(), second()], [false, true]);
  assert.equal(begin()(), true);
  // No write starts while one runs, whatever it was started for; files are shown only for the key they were written for.
  assert.deepEqual(writeView({ key: 'a', busy: true }, 'b'), { busy: true, shown: null });
  assert.deepEqual(writeView({ key: 'a', busy: true }, 'a'), { busy: true, shown: null });
  const done = { key: 'a', files: [{ name: 'a.s10', text: '' }] };
  assert.deepEqual(writeView(done, 'a'), { busy: false, shown: done });
  assert.deepEqual(writeView(done, 'b'), { busy: false, shown: null });
  // The latest write's result is kept only when its writer, options and layout are unchanged.
  assert.equal(writeOutcome(done, 'a'), done);
  assert.equal(writeOutcome(done, 'b'), null);
  // The panels use them: a pick is applied only while it is the latest; the export's controls wait for the write.
  const importer = source('webapp/features/decision/coordinate-format-import.tsx');
  const pick = importer.slice(importer.indexOf('const pick = async'), importer.indexOf('const run = async'));
  assert.match(pick, /const latest = beginPick\(\);[\s\S]*await Promise\.all[\s\S]*if \(!latest\(\)\) return;\s*setFileProblem/);
  const exporter = source('webapp/features/decision/coordinate-format-export.tsx');
  assert.match(exporter, /const \{ busy, shown: current \} = writeView\(written, key\);/);
  assert.match(exporter, /if \(latest\(\)\) setWritten\(writeOutcome\(outcome, latestKey\.current\)\);/);
  assert.equal((exporter.match(/disabled=\{busy\}/g) ?? []).length, 2);
  assert.match(exporter, /disabled=\{!writer \|\| !options\?\.ok \|\| busy\}/);
});

void test('a format plugin\'s read that fails keeps the design and only shows its message', () => {
  // The two failures (B2): a built-in import's clears the design, as before; a plugin's keeps it.
  const calls = [];
  const failures = importFailures(() => calls.push('clear'), message => calls.push(['show', message]));
  failures.plugin('格式插件读取失败');
  assert.deepEqual(calls, [['show', '格式插件读取失败']]);
  failures.builtin('导入失败');
  assert.deepEqual(calls.slice(1), ['clear', ['show', '导入失败']]);
  // The import fields give the plugin's panel its own failure, never the built-in imports'.
  const captured = [];
  const stubbed = loader({
    'features/decision/coordinate-format-import': { CoordinateFormatImport: props => { captured.push(props); return null; } },
    'components/language-provider': loadUI('components/language-provider.tsx'),
  });
  const { CoordinateImportFields } = stubbed('features/decision/coordinate-import-fields.tsx');
  const props = { draftNotice: '', importError: '', onImported: () => {}, onImportError: () => {}, onFormatImportError: () => {}, formats: offer };
  render(CoordinateImportFields, props, 'en');
  assert.equal(captured.length, 1);
  assert.equal(captured[0].onImportError, props.onFormatImportError);
  assert.notEqual(captured[0].onImportError, props.onImportError);
  // The coordinate page wires the two failures so.
  const section = source('webapp/features/decision/position-evaluation-section.tsx');
  assert.match(section, /const failures = importFailures\(\(\) => setImported\(null\), setImportError\);/);
  assert.match(section, /onImportError=\{failures\.builtin\}/);
  assert.match(section, /onFormatImportError=\{failures\.plugin\}/);
});

void test('the plugin import says how points without regions are divided, in both languages', () => {
  const { CoordinateFormatImport } = loadUI('features/decision/coordinate-format-import.tsx');
  const props = { formats: offer, regionCount: 0, begin: () => () => true, onImported() {}, onImportError() {} };
  const zh = render(CoordinateFormatImport, props, 'zh-CN'), en = render(CoordinateFormatImport, props, 'en');
  assert.match(zh, /格式插件读出的坐标若不带分区，按上方CSV\/JSON卡片中“没有region列时的区域数”的选择均衡分区/);
  assert.match(en, /Region count for files without a region column/);
  assert.doesNotMatch(visibleText(en), HAN);
});
