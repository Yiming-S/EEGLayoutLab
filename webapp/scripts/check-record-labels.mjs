// Record labels and mask order (plan 0005, slice 2): titles name the scenario preset and the user-given name, the
// client joins the service's labels to its records, and requests list their masks in catalog order.
import { readdirSync, readFileSync } from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { inCatalogOrder, requestKey } from '../lib/local-compute.ts';
import { localizedRecordTitle, recordSearchText } from '../lib/i18n/records.ts';
import { SCENARIO_PRIOR_PRESETS, exactScenarioPreset, scenarioPresetFor } from '../lib/scenario-presets.ts';
import { readLibrary, readLibraryRecord, readRecordLabels, saveRecordLabel, LIBRARY_TIMEOUT_MS, RECORD_LABEL_EVENT, RECORD_LABELS_SCHEMA } from '../client/record-labels.ts';

const HAN = /[㐀-鿿]/;
const [ssvep, motor] = SCENARIO_PRIOR_PRESETS;
const record = (letter, extra = {}) => ({
  id: letter.repeat(64), dataset_id: 'cache', status: 'completed', label: 'fixture', compatible: true, mode: 'preset', region_count: 2,
  radius_cap_mm: 35, spacing_mm: 4, metrics: {}, geometry: {},
  request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'] }, ...extra,
});
const withPrior = (letter, prior, extra) => record(letter, { request: { ...record(letter).request, data_prior: prior }, ...extra });

void test('masks are requested in catalog order with their repeats', () => {
  assert.deepEqual(inCatalogOrder(['OR', 'PR', 'FM', 'PR', 'PL']), ['PL', 'PR', 'PR', 'FM', 'OR']);
  assert.deepEqual(inCatalogOrder(['XX', 'AR', 'PL']), ['PL', 'AR', 'XX']);
  const request = { region_count: 3, radius_mm: 35, mode: 'preset', mask_codes: ['FM', 'PL', 'PR'] };
  assert.equal(requestKey(request), requestKey({ ...request, mask_codes: ['PL', 'PR', 'FM'] }));
  assert.deepEqual(JSON.parse(requestKey(request)).mask_codes, ['PL', 'PR', 'FM']);
  assert.deepEqual(request.mask_codes, ['FM', 'PL', 'PR']);
});

void test('titles name the scenario preset, so presets of equal noise stay apart, in both languages', () => {
  assert.equal(ssvep.prior.rho, motor.prior.rho);
  assert.equal(ssvep.prior.length_mm, motor.prior.length_mm);
  const a = withPrior('a', ssvep.prior), b = withPrior('b', motor.prior);
  for (const locale of ['zh-CN', 'en']) assert.notEqual(localizedRecordTitle(a, locale), localizedRecordTitle(b, locale));
  assert.match(localizedRecordTitle(a, 'zh-CN'), /稳态视觉诱发 SSVEP/);
  assert.match(localizedRecordTitle(b, 'en'), /SMR/);
  assert.doesNotMatch(localizedRecordTitle(a, 'en'), HAN);
  // A prior that is no preset keeps its noise label; a label's preset names the prior it was submitted with.
  const custom = withPrior('c', { ...ssvep.prior, rho: 0.4 });
  assert.match(localizedRecordTitle(custom, 'zh-CN'), /数据先验（噪声ρ=0.4，L=20 mm）/);
  assert.equal(scenarioPresetFor(custom.request.data_prior), undefined);
  assert.equal(scenarioPresetFor(custom.request.data_prior, motor.id), motor);
  assert.equal(exactScenarioPreset(ssvep.prior, ssvep.id), ssvep);
  assert.equal(exactScenarioPreset(custom.request.data_prior, ssvep.id), undefined);
  assert.equal(exactScenarioPreset(ssvep.prior, motor.id), undefined);
});

void test('a user-given name comes first in every title, untranslated, and is searched', () => {
  const label = { record_id: 'a'.repeat(64), name: '左耳 SSVEP 头带', updated_at: '2026-11-28T12:00:00.000Z' };
  const named = withPrior('a', ssvep.prior, { record_label: label });
  assert.ok(localizedRecordTitle(named, 'en').startsWith('左耳 SSVEP 头带 · 2 regions'));
  assert.ok(localizedRecordTitle(named, 'zh-CN').startsWith('左耳 SSVEP 头带 · 2个区域'));
  assert.doesNotMatch(localizedRecordTitle(named, 'en').slice(label.name.length), HAN);
  assert.match(recordSearchText(named), /左耳 ssvep 头带/);
  const evaluation = record('b', { dataset_id: 'design_evaluation', label: 'imported cap', request: null, record_label: { ...label, record_id: 'b'.repeat(64) } });
  assert.ok(localizedRecordTitle(evaluation, 'en').startsWith('左耳 SSVEP 头带 · 2 regions · imported cap'));
  assert.equal(localizedRecordTitle(record('c', { record_label: { record_id: 'c'.repeat(64), name: '  ', updated_at: '' } }), 'en'),
    localizedRecordTitle(record('c'), 'en'));
});

const reply = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json', 'X-EEG-API-Version': '1' } });

void test('the client joins labels to the library and saves them with the session token', async t => {
  const labelled = { record_id: 'a'.repeat(64), preset_id: ssvep.id, updated_at: '2026-11-28T12:00:00.000Z' };
  const calls = [];
  let labels = reply({ schema: RECORD_LABELS_SCHEMA, labels: { [labelled.record_id]: labelled } });
  t.mock.method(globalThis, 'fetch', async (url, init = {}) => {
    calls.push({ url, method: init.method ?? 'GET', token: new Headers(init.headers).get('X-EEG-Compute-Token'), body: init.body });
    if (url === '/api/local-compute/library') return reply({ schema: 'local-data-library/1', records: [record('a'), record('b')], warnings: [] });
    if (url === '/api/local-compute/library/' + 'a'.repeat(64) + '?annotation_id=' + 'f'.repeat(64)) return reply({ record: record('a') });
    if (url === '/api/record-labels') return labels.clone();
    if (url === '/api/local-compute/health') return reply({ token: 'csrf-token' });
    if (url === '/api/record-labels/' + 'b'.repeat(64)) return reply({ label: { record_id: 'b'.repeat(64), name: 'x', updated_at: 'now' } });
    throw new Error('Unexpected request ' + url);
  });
  const library = await readLibrary();
  assert.deepEqual(library.records.map(row => row.record_label ?? null), [labelled, null]);
  const { record: single } = await readLibraryRecord('a'.repeat(64), {}, 'f'.repeat(64));
  assert.deepEqual(single.record_label, labelled);
  // A saved label is announced on the window, so the site header's own copy of the record shows the new name.
  const announced = [];
  globalThis.window = new EventTarget();
  window.addEventListener(RECORD_LABEL_EVENT, event => announced.push(event.detail));
  try {
    assert.deepEqual(await saveRecordLabel('b'.repeat(64), { name: 'x' }), { record_id: 'b'.repeat(64), name: 'x', updated_at: 'now' });
  } finally { delete globalThis.window; }
  assert.deepEqual(announced, [{ recordId: 'b'.repeat(64), label: { record_id: 'b'.repeat(64), name: 'x', updated_at: 'now' } }]);
  const patch = calls.at(-1);
  assert.deepEqual([patch.method, patch.token, JSON.parse(patch.body)], ['PATCH', 'csrf-token', { name: 'x' }]);
  // A service without labels (the frozen Node host answers 404) or another answer gives no labels.
  for (const answer of [reply({ error: 'Not Found' }, 404), reply({ schema: 'other', labels: { x: {} } }), reply({ labels: null })]) {
    labels = answer;
    assert.deepEqual(await readRecordLabels(), {});
  }
  labels = reply({ error: 'Not Found' }, 404);
  assert.deepEqual((await readLibrary()).records.map(row => row.record_label ?? null), [null, null]);
});

void test('a library read waits for a slow first listing instead of failing at 15 s', async t => {
  // A service's first listing after a start reads every record and took 15.1 s on the QA root (169 design evaluations).
  t.mock.timers.enable({ apis: ['setTimeout'] });
  let listing, finish;
  t.mock.method(globalThis, 'fetch', (url, init = {}) => {
    if (url === '/api/record-labels') return Promise.resolve(reply({ error: 'Not Found' }, 404));
    if (url !== '/api/local-compute/library') throw new Error('Unexpected request ' + url);
    listing = init.signal;
    return new Promise(resolve => { finish = () => resolve(reply({ schema: 'local-data-library/1', records: [record('a')], warnings: [] })); });
  });
  const read = readLibrary();
  await new Promise(resolve => setImmediate(resolve));
  t.mock.timers.tick(15_001);
  assert.equal(listing.aborted, false);
  finish();
  assert.deepEqual((await read).records.map(row => row.id), ['a'.repeat(64)]);
  // It still gives up in the end, and a caller's own limit wins.
  const slow = readLibrary({ errorMessage: '方案目录暂时无法读取，请稍后重试。' });
  await new Promise(resolve => setImmediate(resolve));
  t.mock.timers.tick(LIBRARY_TIMEOUT_MS);
  assert.equal(listing.aborted, true);
  finish();
  await assert.rejects(slow, /方案目录暂时无法读取/);
  const own = readLibrary({ timeoutMs: 1000 });
  await new Promise(resolve => setImmediate(resolve));
  t.mock.timers.tick(1000);
  assert.equal(listing.aborted, true);
  finish();
  await assert.rejects(own);
});

void test('a saved record read waits for a slow first read instead of failing at 15 s', async t => {
  // A first read of one record after a start refreshes the whole library: 15.2-15.9 s on the QA root, so opening
  // /design?saved=<id> as the first request failed with 所选方案无法读取.
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const id = 'a'.repeat(64);
  let reading, finish;
  t.mock.method(globalThis, 'fetch', (url, init = {}) => {
    if (url === '/api/record-labels') return Promise.resolve(reply({ error: 'Not Found' }, 404));
    if (url !== '/api/local-compute/library/' + id) throw new Error('Unexpected request ' + url);
    reading = init.signal;
    return new Promise(resolve => { finish = () => resolve(reply({ record: record('a') })); });
  });
  const read = readLibraryRecord(id);
  await new Promise(resolve => setImmediate(resolve));
  t.mock.timers.tick(15_001);
  assert.equal(reading.aborted, false);
  finish();
  assert.equal((await read).record.id, id);
  // It still gives up in the end, and a caller's own limit wins.
  const slow = readLibraryRecord(id, { errorMessage: '所选方案无法读取' });
  await new Promise(resolve => setImmediate(resolve));
  t.mock.timers.tick(LIBRARY_TIMEOUT_MS);
  assert.equal(reading.aborted, true);
  finish();
  await assert.rejects(slow, /所选方案无法读取/);
  const own = readLibraryRecord(id, { timeoutMs: 1000 });
  await new Promise(resolve => setImmediate(resolve));
  t.mock.timers.tick(1000);
  assert.equal(reading.aborted, true);
  finish();
  await assert.rejects(own);
  // The interface's own apiJson reads of one record give the same limit (its apiFetch reads have none), and the callers
  // of readLibraryRecord take its default (the personalizer and the hardware sizing panel) without a shorter one.
  const reads = [], short = [];
  const walk = directory => {
    for (const entry of readdirSync(new URL(`../${directory}/`, import.meta.url), { withFileTypes: true })) {
      const path = `${directory}/${entry.name}`;
      if (entry.isDirectory()) walk(path);
      else if (/\.(ts|tsx|mjs)$/.test(entry.name)) {
        const source = readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
        for (const call of source.matchAll(/apiJson(?:<[^>]*>)?\(\s*'\/api\/local-compute\/library\/'[^}]*}/g)) {
          reads.push(path);
          if (!/timeoutMs: (?:options\.timeoutMs \?\? )?LIBRARY_TIMEOUT_MS/.test(call[0])) short.push(path);
        }
        if (path === 'client/record-labels.ts') continue;
        for (const call of source.matchAll(/\breadLibraryRecord\([^)]*\)/g)) {
          reads.push(path);
          if (/timeoutMs/.test(call[0])) short.push(path);
        }
      }
    }
  };
  for (const directory of ['app', 'client', 'components', 'features', 'lib']) walk(directory);
  assert.ok(reads.length >= 4, reads.join(', '));
  assert.deepEqual(short, []);
});
