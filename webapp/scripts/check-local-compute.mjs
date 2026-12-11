import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { requestKey, matchingResult, currentAR, displayJob, DEFAULT_TIME_LIMIT_SECONDS, TIME_LIMIT_EVENT, TIME_LIMIT_RANGE_SECONDS, TIME_LIMIT_STORAGE_KEY,
  DEADLINE_MESSAGE, deadlineReached, isTimeLimit, jobDeadlineReached, parseTimeLimit, readTimeLimit, storeTimeLimit, submissionBody,
  timeLimitField } from '../lib/local-compute.ts';
import { completedTaskLink, taskDeadlineReached } from '../lib/records-catalog.ts';

const request = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'] };
function resultFor(config = request) {
  const xyz = Array.from({ length: 64 }, (_, i) => [i * 5, 0, 0]);
  const labels = Array.from({ length: 64 }, (_, i) => Math.min(config.region_count - 1, Math.floor(i * config.region_count / 64)));
  return { status: 'completed', request: config, layout: { id: 'fixture', xyzMm: xyz,
    referenceXyzMm: xyz, regionIndices: labels }, geometry: { union_connected_component_count: config.region_count,
    common_graph_radius_mm: config.radius_mm, union_area_cm2: 30 }, metrics: { field_relative: .8,
    sensitivity_tail: .3, localization_relative: .5, conditional_global: .3 } };
}

void test('changing radius hides stale scores and AR never changes compute identity', () => {
  const job = { request, status: 'completed', result: resultFor() };
  assert.ok(matchingResult(job, request));
  assert.equal(matchingResult(job, { ...request, radius_mm: 40 }), null);
  assert.equal(matchingResult({ ...job, status: 'running' }, request), null);
  const key = requestKey(request);
  assert.equal(currentAR(.85, 90), false); assert.equal(currentAR(.85, 80), true);
  assert.equal(currentAR(null, 80), null); assert.equal(requestKey(request), key);
});

void test('current cache displays during another job, and new computation retains its fresh source label', () => {
  const cached = { request, status: 'completed', result: resultFor(), cached: true };
  const other = { request: { ...request, radius_mm: 40 }, status: 'running', result: null };
  assert.equal(displayJob(other, cached, request), cached);
  assert.ok(matchingResult(displayJob(other, cached, request), request));
  const fresh = { ...cached, cached: false };
  assert.equal(displayJob(fresh, cached, request), fresh);
  assert.equal(displayJob(fresh, cached, request).cached, false);
  assert.equal(matchingResult(displayJob(other, cached, other.request), other.request), null);
});


// --- Batch 3: the run's time limit ----------------------------------------------------------------------------------

void test('a submission carries a time limit other than the default as its last member, a lookup never, and the frozen Node host refuses it', async () => {
  const reversed = { ...request, mask_codes: ['PR', 'PL'] };
  assert.equal(submissionBody(reversed), requestKey(reversed));
  assert.equal(submissionBody(reversed, DEFAULT_TIME_LIMIT_SECONDS), requestKey(reversed));
  assert.equal(submissionBody(reversed, 300), requestKey(reversed).slice(0, -1) + ',"time_limit_seconds":300}');
  assert.equal(Object.keys(JSON.parse(submissionBody(reversed, 30))).at(-1), 'time_limit_seconds');
  for (const value of [29, 901, 12.5, Number.NaN]) assert.equal(submissionBody(reversed, value), requestKey(reversed), String(value));
  assert.deepEqual(timeLimitField(300), { time_limit_seconds: 300 }); assert.deepEqual(timeLimitField(135), {}); assert.deepEqual(timeLimitField(5), {});
  assert.deepEqual([isTimeLimit(30), isTimeLimit(900), isTimeLimit(29), isTimeLimit(901), isTimeLimit(30.5), isTimeLimit('60')], [true, true, false, false, false, false]);
  for (const [text, value] of [['300', 300], [' 30 ', 30], ['900', 900], ['1e2', 100], ['29', null], ['901', null], ['12.5', null], ['', null], [' ', null], ['abc', null]])
    assert.equal(parseTimeLimit(text), value, JSON.stringify(text));
  // The service's constants (schemas/radius_search.py), so the field refuses what the service would.
  const python = await readFile(new URL('../../src/eeglayoutlab/schemas/radius_search.py', import.meta.url), 'utf8');
  assert.equal(Number(/^TIME_LIMIT_SECONDS = (\d+)$/m.exec(python)[1]), DEFAULT_TIME_LIMIT_SECONDS);
  assert.deepEqual(/^TIME_LIMIT_RANGE_SECONDS = \((\d+), (\d+)\)$/m.exec(python).slice(1).map(Number), [...TIME_LIMIT_RANGE_SECONDS]);
  // The panel submits with the viewer's limit and looks up by the request alone.
  const panel = await readFile(new URL('../components/local-compute-panel.tsx', import.meta.url), 'utf8');
  assert.match(panel, /const body = submissionBody\(request, timeLimit\);/);
  assert.match(panel, /submitTask<\{ job\?: ComputeJob \}>\('local-compute', body,/);
  assert.match(panel, /apiJson<\{ hit: boolean; job\?: ComputeJob \}>\('\/api\/local-compute\/lookup', \{[\s\S]{0,200}?body: currentKey,/);
});

void test('the time limit is kept per viewer in this browser, and storage that fails or holds nonsense gives the default', async () => {
  const saved = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const savedWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
  const restore = () => {
    if (saved) Object.defineProperty(globalThis, 'localStorage', saved); else delete globalThis.localStorage;
    if (savedWindow) Object.defineProperty(globalThis, 'window', savedWindow); else delete globalThis.window;
  };
  try {
    const items = new Map();
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
      getItem: (name) => (items.has(name) ? items.get(name) : null), setItem: (name, value) => items.set(name, String(value)), removeItem: (name) => items.delete(name) } });
    assert.equal(readTimeLimit(), 135);
    // Without a window (server render) storing still works; with one, every field of the page is told.
    storeTimeLimit(300); assert.equal(items.get(TIME_LIMIT_STORAGE_KEY), '300'); assert.equal(readTimeLimit(), 300);
    const events = [];
    Object.defineProperty(globalThis, 'window', { configurable: true, value: { dispatchEvent: (event) => events.push(event.type) } });
    storeTimeLimit(450); assert.equal(readTimeLimit(), 450); assert.deepEqual(events, [TIME_LIMIT_EVENT]);
    const panel = await readFile(new URL('../components/local-compute-panel.tsx', import.meta.url), 'utf8');
    assert.match(panel, /window\.addEventListener\(TIME_LIMIT_EVENT, sync\);/);
    assert.match(panel, /window\.addEventListener\('storage', sync\);/);
    assert.match(panel, /event\.key === TIME_LIMIT_STORAGE_KEY/);
    storeTimeLimit(300); assert.equal(items.get(TIME_LIMIT_STORAGE_KEY), '300'); assert.equal(readTimeLimit(), 300);
    storeTimeLimit(135); assert.equal(items.has(TIME_LIMIT_STORAGE_KEY), false);
    for (const stored of ['abc', '29', '12.5', '']) { items.set(TIME_LIMIT_STORAGE_KEY, stored); assert.equal(readTimeLimit(), 135, stored); }
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, get() { throw new Error('blocked'); } });
    assert.equal(readTimeLimit(), 135); assert.doesNotThrow(() => storeTimeLimit(300));
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: { getItem() { throw new Error('denied'); }, setItem() { throw new Error('full'); }, removeItem() { throw new Error('denied'); } } });
    assert.equal(readTimeLimit(), 135); assert.doesNotThrow(() => storeTimeLimit(300)); assert.doesNotThrow(() => storeTimeLimit(135));
  } finally { restore(); }
  assert.equal(readTimeLimit(), 135);
});

void test('a result the time limit cut is told apart by its search_stop', () => {
  const stop = { work_units: 1000, work_budget_units: 12000000, budget_reached: false, deadline_reached: true, time_limit_seconds: 300 };
  assert.equal(deadlineReached({ ...resultFor(), diagnostics: { search_stop: stop } }), true);
  for (const value of [resultFor(), { diagnostics: { search_stop: { ...stop, deadline_reached: false } } }, { diagnostics: { search_stop: { ...stop, deadline_reached: 'true' } } },
    { diagnostics: {} }, { diagnostics: null }, null, undefined]) assert.equal(deadlineReached(value), false);
});

void test('a job the time limit cut, with a layout or without one, is never presented as a saved record', async () => {
  // Batch 3 review: the job, the design page and the task list tell a cut search apart and link no library page to it.
  const kinds = await readFile(new URL('../../src/eeglayoutlab/jobs/kinds.py', import.meta.url), 'utf8');
  assert.equal(/^DEADLINE_MESSAGE = '([^']+)'$/m.exec(kinds)[1], DEADLINE_MESSAGE);
  const stop = { work_units: 1000, work_budget_units: 12000000, budget_reached: false, deadline_reached: true, time_limit_seconds: 300 };
  const job = (status, extra = {}) => ({ id: 'j', key: 'a'.repeat(64), request, status, stage: status, progress: 1, message: '当前配置已计算', result: null, ...extra });
  const cut = { ...resultFor(), diagnostics: { search_stop: stop } };
  const noLayout = { status: 'no_layout', request, diagnostics: { search_stop: stop } };
  for (const value of [job('completed', { result: cut }), job('no_layout', { result: noLayout }), job('completed', { message: DEADLINE_MESSAGE }),
    job('no_layout', { message: DEADLINE_MESSAGE })]) assert.equal(jobDeadlineReached(value), true, JSON.stringify(value).slice(0, 80));
  for (const value of [job('completed', { result: resultFor() }), job('no_layout', { message: '本次搜索预算内未构造出8点布局' }),
    job('failed', { message: DEADLINE_MESSAGE }), job('running', { result: cut }), null, undefined]) assert.equal(jobDeadlineReached(value), false);
  // The task list: a cut radius receipt links no layout page and shows why; others keep their links.
  const receipt = { id: 'r', key: 'b'.repeat(64), kind: 'local-compute', status: 'completed', created_at: '2026-12-01T00:00:00Z', request };
  assert.equal(completedTaskLink(receipt), `/layout?id=${receipt.key}&ar=90`);
  for (const status of ['completed', 'no_layout']) {
    assert.equal(taskDeadlineReached({ ...receipt, status, message: DEADLINE_MESSAGE }), true);
    assert.equal(completedTaskLink({ ...receipt, status, message: DEADLINE_MESSAGE }), null);
  }
  assert.equal(taskDeadlineReached({ ...receipt, kind: 'design-evaluation', message: DEADLINE_MESSAGE }), false);
  const status = await readFile(new URL('../components/community-status.tsx', import.meta.url), 'utf8');
  assert.match(status, /\{taskDeadlineReached\(task\) && <p [^>]*data-deadline-reached><RuntimeMessage message=\{task\.message\} \/><\/p>\}/);
  // The panel marks a cut no_layout search too, and offers neither the saved record nor the search record.
  const panel = await readFile(new URL('../components/local-compute-panel.tsx', import.meta.url), 'utf8');
  assert.match(panel, /const deadline = !!shownJob && requestKey\(shownJob\.request\) === currentKey && jobDeadlineReached\(shownJob\);/);
  assert.match(panel, /result && !deadline \? '读取已保存结果' : shownJob\?\.status === 'no_layout' && !deadline && /);
  assert.match(panel, /tx\(deadline \? PANEL_DEADLINE_NO_LAYOUT : proven \? PANEL_PROVEN_NO_LAYOUT : "相同版本和参数会复用这条记录。/);
  // 0.3.0: a search that proved no layout exists on the candidate grid says so; one that ran out of budget does not.
  assert.match(panel, /const proven = !deadline && shownJob\?\.result\?\.diagnostics\?\.infeasibility_certified === true;/);
  // The design page names no saved record for a cut search, so it links no library page, editor or signal experiment.
  const controller = await readFile(new URL('../features/design/use-design-controller.ts', import.meta.url), 'utf8');
  assert.match(controller, /currentStatus\?\.status === 'completed' && !jobDeadlineReached\(currentStatus\) \? currentStatus\.key : null/);
  assert.match(controller, /const receptionId = correlatedNoise \|\| headSearch \? null : savedId;/);
  assert.match(controller, /const editorId = correlatedNoise \|\| headSearch \? null : savedId;/);
});

// The interface's half of a test of the Node host's normalizer and result validator: each option that the service
// keeps in a canonical request gives the request another key.
void test('the allocation mode, the objective and the electrode count each give a request another key', () => {
  const adaptive = { ...request, allocation_mode: 'adaptive' };
  assert.notEqual(requestKey(adaptive), requestKey(request));
  const composite = { ...adaptive, objective_mode: 'composite' };
  assert.notEqual(requestKey(composite), requestKey(adaptive));
  const k16 = { ...composite, electrode_count: 16 };
  assert.notEqual(requestKey(k16), requestKey(composite));
});
