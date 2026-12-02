import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import { mkdtemp, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { LocalComputeQueue, normalizeRequest, loopbackRequest, validateWorkerResult, computeMiddleware } from './local-compute-server.mjs';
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
function fakeSpawner() {
  const children = [];
  const spawnProcess = (...args) => {
    const child = new EventEmitter();
    child.stdout = new PassThrough(); child.stderr = new PassThrough(); child.stdin = new PassThrough();
    child.kills = []; child.kill = (signal) => { child.kills.push(signal); return true; };
    child.args = args; children.push(child); return child;
  };
  return { spawnProcess, children };
}
async function makeQueue(options = {}) {
  const root = await mkdtemp(join(tmpdir(), 'eeg-queue-test-'));
  const fake = fakeSpawner();
  const queue = new LocalComputeQueue({ repositoryRoot: root, spawnProcess: fake.spawnProcess,
    getIdentity: () => ({}), timeoutMs: 3000, ...options });
  return { queue, ...fake };
}
async function waitUntil(predicate) {
  for (let i = 0; i < 100; i++) { if (predicate()) return; await new Promise((r) => setTimeout(r, 5)); }
  throw new Error('test timed out');
}
function complete(child, result) { child.stdout.write(JSON.stringify({ type: 'result', result }) + '\n'); child.emit('close', 0); }

void test('only bounded parameter schema is accepted; AR cannot trigger a compute request', () => {
  assert.deepEqual(normalizeRequest(request), request);
  for (const bad of [{ ...request, radius_mm: 9999 }, { ...request, radius_mm: 36 },
    { ...request, region_count: 5 }, { ...request, mask_codes: ['PL_superior', 'PR'] },
    { ...request, command: 'anything' }, { ...request, AR: .9 }, null, []]) {
    assert.throws(() => normalizeRequest(bad));
  }
  assert.deepEqual(normalizeRequest({ region_count: 1, radius_mm: 15, mode: 'whole_surface', mask_codes: [] }),
    { region_count: 1, radius_mm: 15, mode: 'whole_surface' });
});
void test('local origin, Host and remote address are all checked', () => {
  const req = { socket: { remoteAddress: '127.0.0.1' }, headers: { host: 'localhost:3000', origin: 'http://localhost:3000' } };
  assert.equal(loopbackRequest(req), true);
  assert.equal(loopbackRequest({ ...req, headers: { ...req.headers, origin: 'https://example.org' } }), false);
  assert.equal(loopbackRequest({ ...req, headers: { host: 'attacker.example:3000' } }), false);
  assert.equal(loopbackRequest({ ...req, socket: { remoteAddress: '192.168.1.3' } }), false);
  assert.equal(loopbackRequest({ ...req, headers: { ...req.headers, 'sec-fetch-site': 'cross-site' } }), false);
});
void test('result validation rejects stale request, duplicated points, wrong components and false G', () => {
  validateWorkerResult(resultFor(), request);
  assert.throws(() => validateWorkerResult(resultFor({ ...request, radius_mm: 40 }), request));
  const duplicate = resultFor(); duplicate.layout.xyzMm[1] = duplicate.layout.xyzMm[0];
  assert.throws(() => validateWorkerResult(duplicate, request));
  const merged = resultFor(); merged.geometry.union_connected_component_count = 1;
  assert.throws(() => validateWorkerResult(merged, request));
  const wrong = resultFor(); wrong.metrics.conditional_global = .9;
  assert.throws(() => validateWorkerResult(wrong, request));
  validateWorkerResult({ status: 'no_layout', request, layout: null, metrics: null }, request);
});
void test('queue has one child, deduplicates identical in-flight requests and records progress', async () => {
  const { queue, children } = await makeQueue();
  const first = await queue.submit(request), same = await queue.submit(request);
  assert.equal(first.job.id, same.job.id); assert.equal(children.length, 1);
  assert.equal((await queue.submit({ ...request, radius_mm: 40 })).busy, true);
  assert.equal(children[0].args[2].shell, false);
  assert.equal(children[0].args[2].env.OPENBLAS_NUM_THREADS, '2');
  children[0].stdout.write(JSON.stringify({ type: 'progress', progress: .5, stage: 'geometry', message: '真实检查' }) + '\n');
  assert.equal(queue.active.progress, .5);
  complete(children[0], resultFor()); await waitUntil(() => !queue.active);
  assert.equal(queue.jobs.get(first.job.id).status, 'completed');
  const cached = await queue.submit(request); assert.equal(cached.job.cached, true); assert.equal(children.length, 1);
  queue.dispose();
});
void test('disk cache survives queue restart and source identity invalidates it', async () => {
  const { queue, children } = await makeQueue(); await queue.submit(request); complete(children[0], resultFor());
  await waitUntil(() => !queue.active);
  const job = [...queue.jobs.values()][0]; assert.equal(JSON.parse(await readFile(join(job.batch, 'job.json'), 'utf8')).status, 'completed');
  const next = new LocalComputeQueue({ repositoryRoot: queue.root, getIdentity: () => ({}), spawnProcess: () => { throw new Error('cache must not spawn'); } });
  assert.equal((await next.submit(request)).job.cached, true);
  const changed = new LocalComputeQueue({ repositoryRoot: queue.root, getIdentity: () => ({ version: 'changed' }), spawnProcess: () => { throw new Error('expected new calculation'); } });
  const newJob = await changed.submit(request); assert.notEqual(newJob.job.key, job.key);
  await waitUntil(() => !changed.active); assert.equal(changed.jobs.get(newJob.job.id).status, 'failed');
  queue.dispose(); next.dispose(); changed.dispose();
});
void test('cancellation does not release capacity until child closes; no result is cached', async () => {
  const { queue, children } = await makeQueue(); const first = await queue.submit(request);
  assert.equal(queue.cancel(first.job.id), true); assert.deepEqual(children[0].kills, ['SIGTERM']);
  assert.equal((await queue.submit({ ...request, radius_mm: 40 })).busy, true);
  children[0].emit('close', null); await waitUntil(() => !queue.active);
  assert.equal(queue.jobs.get(first.job.id).status, 'cancelled');
  await queue.submit(request); assert.equal(children.length, 2);
  complete(children[1], { status: 'no_layout', request }); await waitUntil(() => !queue.active); queue.dispose();
});
void test('wall-clock timeout terminates the worker and returns a non-numeric failure', async () => {
  const { queue, children } = await makeQueue({ timeoutMs: 20 }); const first = await queue.submit(request);
  await waitUntil(() => children[0].kills.length > 0); children[0].emit('close', null); await waitUntil(() => !queue.active);
  assert.equal(queue.jobs.get(first.job.id).status, 'timeout'); assert.equal(queue.jobs.get(first.job.id).result, null); queue.dispose();
});
void test('malformed or mismatched worker output fails without crashing the server', async () => {
  const { queue, children } = await makeQueue(); const first = await queue.submit(request);
  complete(children[0], { status: 'completed', request: { command: 'bad' } }); await waitUntil(() => !queue.active);
  assert.equal(queue.jobs.get(first.job.id).status, 'failed'); queue.dispose();
});
void test('mutation endpoint requires the random local-session token, including unicode input', async () => {
  const { queue } = await makeQueue(); const middleware = computeMiddleware(queue);
  for (const token of [undefined, 'wrong', '文'.repeat(64)]) {
    let code;
    const req = { url: '/api/local-compute/jobs', method: 'POST', socket: { remoteAddress: '127.0.0.1' },
      headers: { host: 'localhost:3000', 'x-eeg-compute-token': token } };
    await middleware(req, { writeHead(status) { code = status; }, end() {} }, () => assert.fail());
    assert.equal(code, 403);
  }
  queue.dispose();
});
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

void test('adaptive cross-region allocation mode normalizes cleanly and enforces >= 4 per region', () => {
  const adaptiveReq = normalizeRequest({ ...request, allocation_mode: 'adaptive' });
  assert.deepEqual(adaptiveReq, { ...request, allocation_mode: 'adaptive' });
  assert.deepEqual(normalizeRequest({ ...request, allocation_mode: 'balanced' }), request);
  assert.deepEqual(normalizeRequest({ ...request, allocation_mode: null }), request);
  assert.notEqual(requestKey(adaptiveReq), requestKey(request));
  assert.throws(() => normalizeRequest({ region_count: 1, radius_mm: 30, mode: 'whole_surface', allocation_mode: 'adaptive' }), /单区域/);
  assert.throws(() => normalizeRequest({ ...request, allocation_mode: 'invalid' }), /配额模式无效/);

  const asymmetric = resultFor(adaptiveReq);
  asymmetric.layout.regionIndices = Array.from({ length: 64 }, (_, i) => (i < 12 ? 0 : 1));
  validateWorkerResult(asymmetric, adaptiveReq);
  assert.throws(() => validateWorkerResult({ ...asymmetric, request }, request), /区域分配错误/);

  const belowFloor = resultFor(adaptiveReq);
  belowFloor.layout.regionIndices = Array.from({ length: 64 }, (_, i) => (i < 3 ? 0 : 1));
  assert.throws(() => validateWorkerResult(belowFloor, adaptiveReq), /区域分配错误/);

  const compositeReq = normalizeRequest({ ...adaptiveReq, objective_mode: 'composite' });
  assert.deepEqual(compositeReq, { ...adaptiveReq, objective_mode: 'composite' });
  assert.deepEqual(normalizeRequest({ ...request, objective_mode: 'min' }), request);
  assert.deepEqual(normalizeRequest({ ...request, objective_mode: null }), request);
  assert.notEqual(requestKey(compositeReq), requestKey(adaptiveReq));
  assert.throws(() => normalizeRequest({ ...request, objective_mode: 'invalid' }), /优化目标模式无效/);
  validateWorkerResult({ ...asymmetric, request: compositeReq }, compositeReq);

  const k16Req = normalizeRequest({ ...compositeReq, electrode_count: 16 });
  assert.deepEqual(k16Req, { ...compositeReq, electrode_count: 16 });
  assert.deepEqual(normalizeRequest({ ...request, electrode_count: 64 }), request);
  assert.deepEqual(normalizeRequest({ ...request, electrode_count: null }), request);
  assert.notEqual(requestKey(k16Req), requestKey(compositeReq));
  assert.throws(() => normalizeRequest({ ...request, electrode_count: 20 }), /电极总数只支持/);
  assert.throws(() => normalizeRequest({ region_count: 4, radius_mm: 30, mode: 'whole_surface', allocation_mode: 'adaptive', electrode_count: 12 }), /至少为每区4导/);
  assert.throws(() => normalizeRequest({ region_count: 6, radius_mm: 30, mode: 'whole_surface', electrode_count: 8 }), /每区至少2导/);
  const k16Result = resultFor(k16Req);
  k16Result.layout.xyzMm = k16Result.layout.xyzMm.slice(0, 16);
  k16Result.layout.regionIndices = Array.from({ length: 16 }, (_, i) => (i < 6 ? 0 : 1));
  validateWorkerResult(k16Result, k16Req);
  assert.throws(() => validateWorkerResult({ ...k16Result, layout: { ...k16Result.layout, xyzMm: k16Result.layout.xyzMm.slice(0, 15) } }, k16Req), /无效16点坐标/);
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
  // The Node host stays frozen at tag node-host-freeze: the option is an unknown field there.
  assert.throws(() => normalizeRequest({ ...request, time_limit_seconds: 300 }), /配置含未支持字段/);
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
