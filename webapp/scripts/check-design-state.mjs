import test from 'node:test';
import { ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, noiseModelId, normalizeDataPrior } from '../contracts/scientific-options.mjs';
import assert from 'node:assert/strict';
import { designViewState } from '../features/design/design-state.ts';
import { DEADLINE_MESSAGE, inCatalogOrder, parseSeedParam, requestKey, requestSeedIndex, seedField, SEED_INDICES, headField, parseHeadParam, jobDeadlineReached } from '../lib/local-compute.ts';
import { exactScenarioPreset } from '../lib/scenario-presets.ts';
import { comparisonLink, parseAR, REGION_COUNTS } from '../lib/lab-workflow.ts';
import { MASK_NAMES } from '../lib/ui-language.ts';
import { DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots } from '../lib/placement-options.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';
import * as spacing from '../lib/spacing.ts';

const input = { ready: true, error: '', editing: true, hasLayout: false, hasChoice: true, currentStatus: null };
const stateFor = patch => designViewState({ ...input, ...patch });
const request = { region_count: 2, radius_mm: 35, mode: 'whole_surface' };
const source = {
  id: 'a'.repeat(64), dataset_id: 'strict_area', label: 'Unit-test area record', mode: 'whole_scalp_free',
  region_count: 2, area_cap_cm2: 60,
  layout: { xyzMm: Array.from({ length: 64 }, (_, i) => [i * 4, -0, 1e-12]), regionIndices: Array.from({ length: 64 }, (_, i) => i % 2) },
  metrics: { field_relative: .8765432109876543, sensitivity_tail: .75, localization_relative: null, conditional_global: null, p90_mm: 21.23456789012345 },
  geometry: { common_graph_radius_mm: 24.12345678901234, union_area_cm2: 59.87654321098765 },
};
const freeze = object => {
  for (const value of Object.values(object)) if (value && typeof value === 'object') freeze(value);
  return Object.freeze(object);
};
freeze(source);

void test('initial loading and load errors do not invite a computation', () => {
  assert.equal(stateFor({ ready: false }).phase, 'loading');
  const failure = stateFor({ ready: false, error: 'Record unavailable' });
  assert.equal(failure.phase, 'load-error');
  assert.equal(failure.action, null);
});

void test('an area record stays a read-only viewing state until an explicit radius configuration is created', () => {
  const state = stateFor({ editing: false, hasLayout: true, currentStatus: { status: 'running' } });
  assert.equal(state.phase, 'area-record');
  assert.equal(state.action, 'new-radius');
  assert.match(state.title, /面积约束/);
  assert.doesNotMatch(state.detail, /正在搜索|正在计算/);
});

void test('unsubmitted configurations distinguish a complete choice from missing region locations', () => {
  const ready = stateFor({}), incomplete = stateFor({ hasChoice: false });
  assert.equal(ready.phase, 'draft');
  assert.equal(incomplete.phase, 'draft');
  assert.match(ready.detail, /相同配置会自动打开已保存结果/);
  assert.match(incomplete.detail, /请先选择/);
  assert.equal(ready.action, 'configure');
});

for (const status of ['queued', 'running', 'cancelling']) void test(`${status} reports the confirmed task state without an estimated percentage`, () => {
  const job = freeze({ status, progress: .333333, message: 'Internal task message', request, result: null });
  const before = JSON.stringify(job), state = stateFor({ currentStatus: job });
  assert.equal(state.phase, status);
  assert.equal(state.action, 'task');
  assert.doesNotMatch(state.title + state.detail, /%|\d+秒|\d+分钟/);
  assert.equal(JSON.stringify(job), before);
});

for (const status of ['failed', 'timeout', 'cancelled', 'no_layout']) void test(`${status} does not present a draft as a completed result`, () => {
  const state = stateFor({ currentStatus: { status } });
  assert.equal(state.phase, status);
  assert.ok(['retry', 'configure'].includes(state.action));
  assert.doesNotMatch(state.title, /已完成|设置半径/);
});

void test('completed status without a loaded layout does not announce an available layout', () => {
  assert.equal(stateFor({ currentStatus: { status: 'completed', cached: true } }).phase, 'result-loading');
});

void test('loaded results describe known cache and compute provenance without inferring missing provenance', () => {
  const cached = stateFor({ hasLayout: true, currentStatus: { status: 'completed', cached: true } });
  const computed = stateFor({ hasLayout: true, currentStatus: { status: 'completed', cached: false } });
  const unknown = stateFor({ hasLayout: true, currentStatus: { status: 'completed' } });
  assert.equal(cached.phase, 'completed');
  assert.match(cached.detail, /未重新计算/);
  assert.match(computed.detail, /计算完成/);
  assert.doesNotMatch(unknown.detail, /计算完成|未重新计算|缓存/);
});

async function controller(t, search, records = [source]) {
  const calls = [], history = [];
  const apiJson = async (url, options) => {
    calls.push({ url, options });
    if (url === '/data/experiment_protocol_v2.json') return { anatomical_preset_matrix: { 2: [{ masks: ['PL', 'PR'] }, { masks: ['AL', 'AR'] }] } };
    const record = records.find(item => url === '/api/local-compute/library/' + item.id);
    if (record) return { record };
    throw new Error('Unexpected controller request: ' + url);
  };
  const harness = await createHookHarness({
    filename: new URL('../features/design/use-design-controller.ts', import.meta.url), exportName: 'useDesignController',
    imports: {
      requestKey, inCatalogOrder, parseSeedParam, requestSeedIndex, seedField, SEED_INDICES, headField, parseHeadParam, jobDeadlineReached, exactScenarioPreset, ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, normalizeDataPrior, presetIdFor: noiseModelId, comparisonLink, parseAR, REGION_COUNTS, MASK_NAMES, DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots,
      apiJson, readLibraryRecord: (id, options) => apiJson('/api/local-compute/library/' + id, options),
      saveRecordLabel: async () => { throw new Error('Unexpected record label'); }, ...spacing,
    },
    globals: { window: { location: { search }, matchMedia: () => ({ matches: false }), history: { replaceState: (_state, _title, href) => history.push(href) } } },
  });
  t.after(() => harness.dispose());
  await harness.waitFor(state => state.ready);
  return { harness, calls, history };
}
const view = state => designViewState({ ready: state.ready, error: state.error, editing: state.editing, hasLayout: !!state.layout, hasChoice: !!state.choice, currentStatus: state.currentStatus });

void test('a fresh design defaults to 48 around-ear electrodes and permits 64', async t => {
  const { harness } = await controller(t, '');
  const defaults = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'] };
  assert.deepEqual(harness.current.request, { ...defaults, electrode_count: 48 });
  await harness.act(state => state.selectElectrodeCount(64));
  assert.equal(harness.current.electrodeCount, 64);
  assert.deepEqual(harness.current.request, defaults);
});

void test('real design controller restores area records and creates the same radius request only after the explicit action', async t => {
  const { harness, calls } = await controller(t, `?from=${source.id}&ar=87`);
  const before = JSON.stringify(source);
  assert.equal(view(harness.current).phase, 'area-record');
  assert.equal(harness.current.layout, source.layout);
  assert.equal(harness.current.metrics, source.metrics);
  assert.equal(harness.current.receptionId, source.id);
  assert.equal(harness.current.editorId, source.id);
  await harness.act(state => state.startRadius());
  assert.equal(view(harness.current).phase, 'draft');
  assert.deepEqual(harness.current.request, request);
  assert.equal(harness.current.layout, undefined);
  assert.equal(harness.current.metrics, undefined);
  assert.equal(harness.current.receptionId, null);
  assert.equal(harness.current.source, source);
  assert.equal(JSON.stringify(source), before);
  assert.equal(calls.length, 2);
  assert.ok(calls.every(call => !call.options.method || call.options.method === 'GET'));
});

void test('real controller keeps scientific objects and URL parameters while rejecting stale task presentation after parameter edits', async t => {
  const { harness, calls } = await controller(t, `?from=${source.id}&ar=87&project=keep-context`);
  await harness.act(state => state.startRadius());
  const result = freeze({ status: 'completed', request: { ...request }, layout: source.layout, metrics: source.metrics, geometry: source.geometry });
  const job = freeze({ id: 'test-task', key: 'b'.repeat(64), request: { ...request }, status: 'completed', cached: true, result, progress: 1 });
  const before = JSON.stringify({ request: harness.current.request, result, job });
  await harness.act(state => { state.setComputed(result); state.setStatus(job); });
  assert.equal(view(harness.current).phase, 'completed');
  assert.equal(harness.current.layout, result.layout);
  assert.equal(harness.current.metrics, result.metrics);
  assert.equal(harness.current.geometry, result.geometry);
  assert.equal(Object.is(harness.current.layout.xyzMm[0][1], -0), true);
  assert.equal(harness.current.receptionId, job.key);
  assert.equal(harness.current.editorId, job.key);
  await harness.act(state => state.setAR(72));
  assert.equal(JSON.stringify({ request: harness.current.request, result, job }), before);
  const sameResultURL = new URL(harness.current.here, 'http://localhost');
  assert.equal(sameResultURL.searchParams.get('project'), 'keep-context');
  assert.equal(sameResultURL.searchParams.get('from'), source.id);
  assert.equal(sameResultURL.searchParams.get('ar'), '72');
  assert.equal(sameResultURL.searchParams.get('radius'), '35');
  await harness.act(state => { state.setRadius(40); state.setDraft(true); });
  assert.equal(harness.current.currentStatus, null);
  assert.equal(harness.current.metrics, undefined);
  assert.equal(harness.current.layout, undefined);
  assert.equal(view(harness.current).phase, 'draft');
  assert.deepEqual(harness.current.request, { ...request, radius_mm: 40 });
  assert.equal(new URL(harness.current.here, 'http://localhost').searchParams.get('radius'), '40');
  assert.equal(JSON.stringify(result), JSON.stringify(job.result));
  assert.equal(calls.length, 2);
});

void test('a completed search of 8 to 63 electrodes offers the electrode editor and signal simulation, and correlated noise neither', async t => {
  // Plan 0005 slices 7 and 8: the editor and signal simulation take layouts of 8 to 64 electrodes under independent noise.
  const { harness } = await controller(t, `?from=${source.id}&ar=87`);
  await harness.act(state => state.startRadius());
  await harness.act(state => state.selectElectrodeCount(8));
  const complete = async (key, current) => {
    const layout = { ...source.layout, xyzMm: source.layout.xyzMm.slice(0, 8), regionIndices: source.layout.regionIndices.slice(0, 8) };
    const result = { status: 'completed', request: { ...current }, layout, metrics: source.metrics, geometry: source.geometry };
    await harness.act(state => { state.setComputed(result); state.setStatus({ id: 'task-' + key, key, request: { ...current }, status: 'completed', cached: true, result, progress: 1 }); });
  };
  assert.equal(harness.current.request.electrode_count, 8);
  await complete('c'.repeat(64), harness.current.request);
  assert.equal(harness.current.savedId, 'c'.repeat(64));
  assert.equal(harness.current.editorId, 'c'.repeat(64));
  assert.equal(harness.current.receptionId, 'c'.repeat(64));
  await harness.act(state => state.selectNoiseModel('spatial_20'));
  assert.ok(harness.current.request.noise_model);
  await complete('d'.repeat(64), harness.current.request);
  assert.equal(harness.current.savedId, 'd'.repeat(64));
  assert.equal(harness.current.editorId, null);
  assert.equal(harness.current.receptionId, null);
});

void test('a search the time limit cut names no saved record, so the page links no library page, editor or signal simulation (batch 3)', async t => {
  const { harness } = await controller(t, `?from=${source.id}&ar=87`);
  await harness.act(state => state.startRadius());
  const current = harness.current.request, key = 'e'.repeat(64);
  const stop = { work_units: 1000, work_budget_units: 12000000, budget_reached: false, deadline_reached: true, time_limit_seconds: 300 };
  const cut = { status: 'completed', request: { ...current }, layout: source.layout, metrics: source.metrics, geometry: source.geometry,
    diagnostics: { search_stop: stop } };
  const job = { id: 'task-cut', key, request: { ...current }, status: 'completed', progress: 1, message: DEADLINE_MESSAGE, result: cut };
  await harness.act(state => { state.setComputed(cut); state.setStatus(job); });
  // The layout is shown, but it is in no library.
  assert.equal(harness.current.layout, source.layout);
  assert.deepEqual([harness.current.savedId, harness.current.editorId, harness.current.receptionId], [null, null, null]);
  // The same by the message alone (a view without its result), and a full result of the key is saved as before.
  await harness.act(state => state.setStatus({ ...job, result: null }));
  assert.equal(harness.current.savedId, null);
  const full = { ...cut, diagnostics: { search_stop: { ...stop, deadline_reached: false } } };
  await harness.act(state => { state.setComputed(full); state.setStatus({ ...job, message: '当前配置已计算', result: full }); });
  assert.deepEqual([harness.current.savedId, harness.current.editorId, harness.current.receptionId], [key, key, key]);
});

void test('the design page takes the search seed last, restores it from a saved record and its address, and keys the request with it (plan 0005 slice 12)', async t => {
  // The key: a seed index of 1 to 9 is the last member, after the spacing; 0 (or anything else) leaves the bytes of before.
  const plain = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PR', 'PL'], electrode_count: 8, min_spacing_mm: 8 };
  assert.equal(requestKey({ ...plain, seed_index: 2 }), requestKey(plain).slice(0, -1) + ',"seed_index":2}');
  assert.deepEqual(Object.keys(JSON.parse(requestKey({ seed_index: 2, ...plain }))).slice(-2), ['min_spacing_mm', 'seed_index']);
  for (const value of [0, null, undefined]) assert.equal(requestKey({ ...plain, seed_index: value }), requestKey(plain), String(value));
  assert.notEqual(requestKey({ ...plain, seed_index: 1 }), requestKey({ ...plain, seed_index: 2 }));
  assert.deepEqual([seedField(0), seedField(3), seedField(10)], [{}, { seed_index: 3 }, {}]);
  assert.deepEqual([requestSeedIndex({ seed_index: 9 }), requestSeedIndex({}), requestSeedIndex(null), requestSeedIndex({ seed_index: 1.5 })], [9, 0, 0, 0]);
  assert.deepEqual(['0', '7', '9', null, '10', '-1', '1.0', ' 3', 'x', ''].map(parseSeedParam), [0, 7, 9, 0, 0, 0, 0, 0, 0, 0]);
  assert.deepEqual([...SEED_INDICES], [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  // A saved search at seed 2 reopens with it, its request the record's byte for byte.
  const saved = freeze({ ...source, id: 'e'.repeat(64), dataset_id: 'cache', compatible: true, mode: 'preset', label: 'Unit-test seed record',
    request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], electrode_count: 8, min_spacing_mm: 8, seed_index: 2 } });
  const { harness } = await controller(t, `?saved=${saved.id}&ar=87`, [saved]);
  assert.equal(harness.current.seed, 2);
  assert.equal(requestKey(harness.current.request), requestKey(saved.request));
  assert.deepEqual(Object.keys(harness.current.request).slice(-2), ['min_spacing_mm', 'seed_index']);
  assert.doesNotMatch(harness.current.here, /seed=/);
  // Choosing another seed makes a draft whose address names it; seed 0 removes it, and the request is the one of before.
  await harness.act(state => state.selectSeed(5));
  assert.equal(harness.current.request.seed_index, 5); assert.match(harness.current.here, /[?&]seed=5(&|$)/);
  assert.match(harness.current.here, /[?&]spacing=8&seed=5(&|$)/);
  await harness.act(state => state.selectSeed(0));
  assert.equal('seed_index' in harness.current.request, false); assert.doesNotMatch(harness.current.here, /seed=/);
  assert.equal(JSON.stringify(harness.current.request), JSON.stringify({ region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], electrode_count: 8, min_spacing_mm: 8 }));
  // Anything but 0 to 9 is not a seed.
  for (const value of [10, -1, 1.5, Number.NaN]) {
    await harness.act(state => state.selectSeed(value));
    assert.equal(harness.current.seed, 0, String(value));
  }
  // A draft address: an integer 0 to 9 is restored, anything else ignored (seed 0), never an invalid draft.
  const draft = '?draft=1&r=2&radius=35&mode=whole_surface&electrodes=32';
  const { harness: seeded } = await controller(t, draft + '&seed=7');
  assert.equal(seeded.current.seed, 7);
  assert.equal(JSON.stringify(seeded.current.request), JSON.stringify({ region_count: 2, radius_mm: 35, mode: 'whole_surface', electrode_count: 32, seed_index: 7 }));
  assert.match(seeded.current.here, /[?&]seed=7(&|$)/);
  for (const value of ['12', 'x', '-3', '0']) {
    const { harness: ignored } = await controller(t, draft + '&seed=' + value);
    assert.equal(ignored.current.ready, true, value); assert.equal(ignored.current.seed, 0, value);
    assert.equal('seed_index' in ignored.current.request, false, value); assert.doesNotMatch(ignored.current.here, /seed=/, value);
  }
  // A new radius configuration from an area record starts at seed 0.
  const { harness: area } = await controller(t, `?from=${source.id}&ar=87&draft=1&r=2&radius=35&mode=whole_surface&seed=4`);
  assert.equal(area.current.seed, 4);
  await area.act(state => state.startRadius());
  assert.equal(area.current.seed, 0); assert.deepEqual(area.current.request, request);
});

void test('saved field objectives and draft links restore the same search request after editing or reopening', async t => {
  const saved = freeze({ ...source, id: '7'.repeat(64), dataset_id: 'cache', compatible: true,
    request: { ...request, objective_mode: 'field', electrode_count: 12 } });
  const { harness } = await controller(t, `?saved=${saved.id}`, [saved]);
  assert.equal(harness.current.objectiveMode, 'field');
  assert.deepEqual(harness.current.request, saved.request);
  await harness.act(state => { state.setRadius(40); state.setDraft(true); });
  const edited = new URL(harness.current.here, 'http://localhost');
  assert.equal(edited.searchParams.get('objective'), 'field');
  const { harness: reloaded } = await controller(t, edited.search, [saved]);
  assert.equal(reloaded.current.objectiveMode, 'field');
  assert.deepEqual(reloaded.current.request, { ...saved.request, radius_mm: 40 });
  await reloaded.act(state => state.selectObjectiveMode('min'));
  assert.equal('objective_mode' in reloaded.current.request, false);
  assert.equal(new URL(reloaded.current.here, 'http://localhost').searchParams.get('objective'), null);
});
