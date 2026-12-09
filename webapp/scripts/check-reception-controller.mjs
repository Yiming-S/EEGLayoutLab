import * as taskClient from '../client/task-client.ts';
import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { BRAIN_REGIONS, PackedWaveformRow, isPackedSourceResult, packSourceJob, sourceKey, sourceBackLink, receptionNamesParameter } from '../lib/source-reception.ts';
import { listedElectrodeCount, recordAnnotationId } from '../lib/local-library.ts';
import { candidateChannelCount, receptionChannelNames } from '../lib/reception-channels.ts';
import { defaultElectrodeNames } from '../lib/design-decision.ts';
import { canonicalSourceRegions } from '../lib/source-regions.ts';
import { parseAR } from '../lib/lab-workflow.ts';
import { safeReturnHref } from '../lib/ui-language.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';

const request = letter => ({
  record_id: letter.repeat(64), mode: 'multi_source', region_definition: 'dk40-six-roi-v1',
  brain_region: 'frontal', waveform: 'burst', artifact_scale: 1, seed: 2026,
});
const a = request('a'), b = request('b'), c = request('c');
const sourceJob = (request, status = 'queued', id = request.record_id.slice(0, 1)) => ({
  id, key: sourceKey(request), request, status, progress: 0, cached: false,
  message: status, result: status === 'completed' ? { request } : null,
});
const json = value => ({ ok: true, json: async () => value });
const deferred = () => {
  let resolve;
  const promise = new Promise(r => { resolve = r; });
  return { promise, resolve };
};
async function controller(t, fetchSource, { active = null, initial = b, search = `?record=${initial.record_id}`,
  records = [a, b, c].map(r => ({ id: r.record_id, status: 'completed', dataset_id: 'strict_area' })) } = {}) {
  const calls = [];
  const harness = await createHookHarness({
    filename: new URL('../features/reception/use-reception-controller.ts', import.meta.url),
    exportName: 'useReceptionController', maxTimerMs: 10,
    imports: {
      ...taskClient,
      useLanguage: () => ({ tx: value => value, locale: 'en' }),
      safeReturnHref, parseAR, canonicalSourceRegions, BRAIN_REGIONS, packSourceJob, sourceKey, sourceBackLink,
      listedElectrodeCount, recordAnnotationId, candidateChannelCount, receptionChannelNames, receptionNamesParameter,
    },
    globals: {
      window: {
        location: { search },
        history: { replaceState() {} }, addEventListener() {}, removeEventListener() {},
      },
      fetch: async (url, options) => {
        calls.push(url);
        // A fresh listing per reply, as the service sends it.
        if (url.endsWith('/layouts')) return json({ records: records.map(r => ({ ...r })) });
        if (url.endsWith('/health')) return json({ token: 'token', active_job: active });
        return fetchSource(url, options);
      },
    },
  });
  t.after(() => harness.dispose());
  return { harness, calls };
}

/**
 * The workspace queue's answers as the service gives them (src/eeglayoutlab/jobs/queue.py, `view`): first in, first
 * out with one task running; a queued task says '已加入计算队列' with its position; a lookup of a scene that is
 * queued or running answers that task, and one of a computed scene its saved result.
 */
function scriptedQueue() {
  const tasks = [], saved = new Map();
  let sequence = 0;
  const done = task => ['completed', 'no_layout'].includes(task.status);
  const view = (task, result = true) => ({
    id: task.id, key: task.key, kind: 'source-reception', request: task.request, status: task.status, stage: task.status,
    created_at: task.created_at, finished_at: done(task) ? task.finished_at : null, cached: false, source: 'local_compute',
    catalog: null, progress: task.progress,
    queue_position: task.status === 'queued' ? tasks.filter(t => t.status === 'queued' && t.sequence <= task.sequence).length : 0,
    message: task.status === 'queued' ? '已加入计算队列' : task.status,
    ...(result ? { result: done(task) ? task.result : null } : {}),
  });
  const pending = task => ['queued', 'running'].includes(task.status);
  return {
    submit(request) {
      const task = { id: randomUUID(), sequence: ++sequence, key: sourceKey(request), request, status: 'queued', progress: 0,
        created_at: new Date(Date.UTC(2026, 10, 25, 8, 0, sequence)).toISOString() };
      tasks.push(task);
      return { job: view(task) };
    },
    lookup(request) {
      const key = sourceKey(request), task = tasks.find(t => t.key === key && pending(t));
      if (task) return { hit: true, job: view(task) };
      return saved.has(key) ? { hit: true, job: { ...view(saved.get(key)), cached: true, source: 'local_cache' } } : { hit: false };
    },
    tick() {
      if (tasks.some(t => t.status === 'running')) return;
      const next = tasks.find(t => t.status === 'queued');
      if (next) next.status = 'running';
    },
    complete(request) {
      const task = tasks.find(t => t.key === sourceKey(request) && t.status === 'running');
      Object.assign(task, { status: 'completed', progress: 1, result: { request }, finished_at: new Date(Date.UTC(2026, 10, 25, 9)).toISOString() });
      saved.set(task.key, task);
      this.tick();
    },
    read: id => ({ job: view(tasks.find(t => t.id === id)) }),
    active() {
      const task = tasks.find(pending);
      return task ? view(task, false) : null;
    },
  };
}

void test('refresh restores the selected queued task instead of the earlier health task, then displays its result', async t => {
  const queue = scriptedQueue();
  queue.submit(a);
  const receiptB = queue.submit(b).job;
  queue.tick();
  const { harness, calls } = await controller(t, async (url, options) => {
    if (url.endsWith('/lookup')) return json(queue.lookup(JSON.parse(options.body)));
    return json(queue.read(decodeURIComponent(url.split('/').at(-1))));
  }, { active: queue.active() });
  await harness.waitFor(s => s.active?.id === receiptB.id && s.job?.status === 'queued');
  assert.equal(harness.current.busy, true);
  assert.equal(harness.current.lookup.message, '已加入计算队列');
  assert.equal(harness.current.result, null);
  await harness.waitFor(() => calls.some(url => url.endsWith('/' + receiptB.id)));
  queue.complete(a);
  await harness.waitFor(s => s.job?.status === 'running');
  queue.complete(b);
  await harness.waitFor(s => s.result?.request.record_id === b.record_id);
  assert.equal(harness.current.job.id, receiptB.id);
  assert.equal(harness.current.busy, false);
  assert.equal(harness.current.lookup.message, '源—接收对照已计算并保存');
  const lookupCount = calls.filter(url => url.endsWith('/lookup')).length;
  await harness.act(s => s.setAR(70));
  assert.equal(calls.filter(url => url.endsWith('/lookup')).length, lookupCount);
  harness.dispose();
});

void test('a late lookup reply cannot replace a newly selected cached scene', async t => {
  const late = deferred(); let queriedB = false;
  const cachedC = { ...sourceJob(c, 'completed'), cached: true };
  const { harness, calls } = await controller(t, async (url, options) => {
    assert.ok(url.endsWith('/lookup'));
    if (JSON.parse(options.body).record_id === b.record_id) { queriedB = true; return late.promise; }
    return json({ hit: true, job: cachedC });
  });
  await harness.waitFor(() => queriedB);
  await harness.act(s => s.setId(c.record_id));
  await harness.waitFor(s => s.result?.request.record_id === c.record_id);
  late.resolve(json({ hit: true, job: sourceJob(b) }));
  await harness.flush();
  assert.equal(harness.current.result.request.record_id, c.record_id);
  assert.equal(harness.current.lookup.key, sourceKey(c));
  assert.equal(harness.current.lookup.message, '已读取已有结果，不重新计算。');
  assert.equal(calls.some(url => url.endsWith('/jobs/b')), false);
});

void test('a late submit reply cannot replace a newer selected scene', async t => {
  const late = deferred(); let submitted = false;
  const cachedC = { ...sourceJob(c, 'completed'), cached: true };
  const { harness } = await controller(t, async (url, options) => {
    if (url.endsWith('/jobs')) { submitted = true; return late.promise; }
    if (url.endsWith('/lookup')) return json(JSON.parse(options.body).record_id === c.record_id
      ? { hit: true, job: cachedC } : { hit: false });
    throw new Error(url);
  });
  await harness.waitFor(s => s.lookup.key === sourceKey(b));
  const submission = harness.current.submit();
  await harness.waitFor(() => submitted);
  await harness.act(s => s.setId(c.record_id));
  await harness.waitFor(s => s.result?.request.record_id === c.record_id);
  late.resolve(json({ job: sourceJob(b) }));
  await submission;
  await harness.flush();
  assert.equal(harness.current.active, null);
  assert.equal(harness.current.result.request.record_id, c.record_id);
  assert.equal(harness.current.lookup.key, sourceKey(c));
});

void test('late poll and cancellation replies cannot overwrite the newly restored task', async t => {
  const oldPoll = deferred(), oldCancel = deferred(); let pollingB = false;
  const jobB = sourceJob(b), jobC = sourceJob(c);
  const { harness } = await controller(t, async (url, options) => {
    if (url.endsWith('/lookup')) return json({ hit: true, job: JSON.parse(options.body).record_id === b.record_id ? jobB : jobC });
    if (url.endsWith('/b/cancel')) return oldCancel.promise;
    if (url.endsWith('/jobs/b')) { pollingB = true; return oldPoll.promise; }
    if (url.endsWith('/jobs/c')) return json({ job: jobC });
    throw new Error(url);
  });
  await harness.waitFor(() => pollingB);
  const cancellation = harness.current.cancel();
  await harness.act(s => s.setId(c.record_id));
  await harness.waitFor(s => s.active?.id === 'c');
  oldCancel.resolve(json({ job: sourceJob(b, 'cancelled') }));
  oldPoll.resolve(json({ job: sourceJob(b, 'completed') }));
  await cancellation;
  await harness.flush();
  assert.equal(harness.current.active.id, 'c');
  assert.equal(harness.current.job.status, 'queued');
  assert.equal(harness.current.lookup.key, sourceKey(c));
  assert.equal(harness.current.result, null);
});

for (const status of ['failed', 'cancelled', 'timeout']) {
  void test(`a recovered task reaching ${status} stops polling and never becomes a cached result`, async t => {
    const { harness } = await controller(t, async url => {
      if (url.endsWith('/lookup')) return json({ hit: true, job: sourceJob(b) });
      return json({ job: sourceJob(b, status) });
    });
    await harness.waitFor(s => s.job?.status === status);
    assert.equal(harness.current.busy, false);
    assert.equal(harness.current.result, null);
    assert.equal(harness.current.lookup.message, status);
  });
}

void test('leaving a shared queued task through cancellation immediately restores idle state', async t => {
  const { harness } = await controller(t, async url => {
    if (url.endsWith('/cancel')) return json({ job: {
      ...sourceJob(b, 'cancelled'), message: '已退出共享任务，其他访客的计算继续',
    } });
    return json({ hit: true, job: sourceJob(b) });
  });
  await harness.waitFor(s => s.active?.status === 'queued');
  await harness.act(s => s.cancel());
  assert.equal(harness.current.busy, false);
  assert.equal(harness.current.job.status, 'cancelled');
  assert.equal(harness.current.lookup.message, '已退出共享任务，其他访客的计算继续');
  assert.equal(harness.current.result, null);
});

void test('a transient connection error keeps the known task running and later recovers its result', async t => {
  const recovered = deferred(); let polls = 0;
  const { harness } = await controller(t, async url => {
    if (url.endsWith('/lookup')) return json({ hit: true, job: sourceJob(b, 'running') });
    polls++;
    if (polls === 1) throw new TypeError('Offline');
    return recovered.promise;
  });
  await harness.waitFor(s => s.connection === 'reconnecting');
  assert.equal(harness.current.job.status, 'running');
  assert.equal(harness.current.busy, true);
  recovered.resolve(json({ job: sourceJob(b, 'completed') }));
  await harness.waitFor(s => s.result?.request.record_id === b.record_id);
  assert.equal(harness.current.connection, 'connected');
  assert.equal(harness.current.error.message, '');
});

for (const status of [401, 403, 404]) {
  void test(`a blocked HTTP ${status} task can reconnect without changing server state or resubmitting`, async t => {
    let restored = false, submissions = 0;
    const { harness } = await controller(t, async url => {
      if (url.endsWith('/lookup')) return json({ hit: true, job: sourceJob(b, 'running') });
      if (url.endsWith('/jobs')) submissions++;
      return restored ? json({ job: sourceJob(b, 'completed') })
        : { ok: false, status, json: async () => ({ error: 'Unavailable' }) };
    });
    await harness.waitFor(s => s.connection === 'blocked');
    assert.equal(harness.current.job.status, 'running');
    assert.equal(harness.current.busy, false);
    assert.ok(harness.current.fatal);
    restored = true;
    await harness.act(s => s.setRetry(n => n + 1));
    await harness.waitFor(s => s.result?.request.record_id === b.record_id);
    assert.equal(harness.current.connection, 'connected');
    assert.equal(submissions, 0);
  });
}

// Plan 0005 slice 8: a layout of 8 to 63 electrodes keeps the names its address names; a 64-point page keeps its address.
const kRecord = request('d'), kAnnotation = 'e'.repeat(64);
const kXyz = Array.from({ length: 8 }, (_, i) => {
  const azimuth = (2 * Math.PI * i) / 8, elevation = i % 2 ? 0.35 : 0.9;
  return [90 * Math.cos(elevation) * Math.cos(azimuth), 90 * Math.cos(elevation) * Math.sin(azimuth), 90 * Math.sin(elevation)];
});
const kNames = ['Fp1', 'Fp2', 'C3', 'C4', 'O1', 'O2', 'T7', 'T8'];
const kResult = { request: kRecord, layout: { xyzMm: kXyz, referenceXyzMm: [], regionIndices: kXyz.map((_, i) => i % 2) } };
const kListing = [{ id: kRecord.record_id, status: 'completed', dataset_id: 'design_evaluation', electrode_count: 8 }];

async function kController(t, library) {
  return controller(t, async url => {
    if (url.endsWith('/lookup')) return json({ hit: true, job: { ...sourceJob(kRecord, 'completed'), cached: true, result: kResult } });
    if (url.includes('/api/local-compute/library/')) return library(url);
    throw new Error('unexpected ' + url);
  }, { initial: kRecord, records: kListing, search: `?record=${kRecord.record_id}&annotation_id=${kAnnotation}&ar=40` });
}

void test('a K-electrode result reads the saved names its address names and keeps them in its address', async t => {
  const { harness, calls } = await kController(t, () => json({ record: {
    id: kRecord.record_id, electrode_annotation: { id: kAnnotation, record_id: kRecord.record_id, electrode_names: kNames },
  } }));
  await harness.waitFor(s => s.result?.request.record_id === kRecord.record_id && s.channelNames?.[0] === 'Fp1');
  assert.deepEqual(harness.current.channelNames, kNames);
  assert.equal(harness.current.electrodeCount, 8);
  assert.equal(harness.current.namesNotice, '');
  assert.match(harness.current.here, new RegExp(`^/reception\\?record=${kRecord.record_id}&ar=40&annotation_id=${kAnnotation}&region=`));
  assert.deepEqual(calls.filter(url => url.includes('/library/')), [`/api/local-compute/library/${kRecord.record_id}?annotation_id=${kAnnotation}`]);
});

void test('a K-electrode result whose saved names cannot be read uses the default 10-05 names and says so', async t => {
  const { harness } = await kController(t, () => ({ ok: false, status: 404, json: async () => ({ error: 'Not found' }) }));
  await harness.waitFor(s => s.result?.request.record_id === kRecord.record_id && s.namesNotice !== '');
  assert.deepEqual(harness.current.channelNames, defaultElectrodeNames(kXyz));
  assert.equal(harness.current.namesNotice, '所选电极名称无法读取，已使用默认10-05名称。');
  assert.match(harness.current.here, new RegExp(`&annotation_id=${kAnnotation}&`));
});

void test('a 64-point result keeps its address and channel numbers when an annotation is named', async t => {
  const { harness, calls } = await controller(t, async url => {
    if (url.endsWith('/lookup')) return json({ hit: true, job: { ...sourceJob(b, 'completed'), cached: true, result: { request: b, layout: { xyzMm: Array.from({ length: 64 }, () => [0, 0, 90]) } } } });
    throw new Error('unexpected ' + url);
  }, { search: `?record=${b.record_id}&annotation_id=${kAnnotation}&ar=40` });
  await harness.waitFor(s => s.result?.request.record_id === b.record_id);
  await harness.flush();
  assert.equal(harness.current.channelNames, null);
  assert.equal(harness.current.electrodeCount, 64);
  assert.equal(harness.current.namesNotice, '');
  assert.doesNotMatch(harness.current.here, /annotation_id/);
  assert.match(harness.current.here, new RegExp(`^/reception\\?record=${b.record_id}&ar=40&region=`));
  assert.equal(calls.some(url => url.includes('/library/')), false);
});

void test('completed reception jobs pack waveforms into one Float32Array slab and release stale active buffers on scene switch', async t => {
  const side = (count, bias) => Object.fromEntries([
    'brain_uv', 'ecg_uv', 'eog_uv', 'noise_uv',
    'reconstructed_brain_uv', 'reconstructed_ecg_uv', 'reconstructed_eog_uv', 'reconstructed_noise_uv',
  ].map(k => [k, Array.from({ length: count }, (_, ch) => Array.from({ length: 400 }, (_, i) => bias + ch * 0.1 + i * 0.01))]));
  const fullWaveforms = bias => ({
    time_s: Array.from({ length: 400 }, (_, i) => i * 0.02),
    source_nam: [Array.from({ length: 400 }, (_, i) => Math.sin(i / 10) + bias)],
    ecg_latent: Array.from({ length: 400 }, () => 0.25),
    eog_latent: Array.from({ length: 400 }, () => -0.25),
    baseline: side(64, bias),
    candidate: side(64, bias + 1),
  });
  const resultFor = (req, bias) => ({
    status: 'completed', schema_version: 'source-reception/2', request: req,
    layout: { xyzMm: Array.from({ length: 64 }, () => [0, 0, 90]), referenceXyzMm: Array.from({ length: 64 }, () => [0, 0, 90]), regionIndices: Array(64).fill(0) },
    waveforms: fullWaveforms(bias),
  });

  let submittedB = false;
  const { harness } = await controller(t, async (url, options) => {
    if (url.endsWith('/lookup')) {
      const req = JSON.parse(options.body);
      if (req.record_id === c.record_id) {
        return json({ hit: true, job: { ...sourceJob(c, 'completed'), cached: true, result: resultFor(c, 5) } });
      }
      return json(submittedB
        ? { hit: true, job: { ...sourceJob(b, 'completed'), cached: true, result: resultFor(b, 1) } }
        : { hit: false });
    }
    if (url.endsWith('/jobs')) {
      submittedB = true;
      return json({ job: { ...sourceJob(b, 'completed'), result: resultFor(b, 1) } });
    }
    throw new Error('unexpected ' + url);
  });

  await harness.waitFor(s => s.lookup.key === sourceKey(b));
  await harness.act(s => s.submit());
  await harness.waitFor(s => s.result?.request.record_id === b.record_id);
  assert.equal(isPackedSourceResult(harness.current.result), true);
  const slabB = harness.current.result.waveforms.baseline.brain_uv[0].buffer;
  assert.ok(harness.current.result.waveforms.baseline.brain_uv[0] instanceof PackedWaveformRow);
  assert.equal(harness.current.result.waveforms.candidate.reconstructed_noise_uv[63].buffer, slabB);
  assert.equal(harness.current.result.waveforms.source_nam[0].buffer, slabB);

  // Switching to cached scene C packs C and clears the completed active job for B so slabB is no longer pinned.
  await harness.act(s => s.setId(c.record_id));
  await harness.waitFor(s => s.result?.request.record_id === c.record_id);
  assert.equal(isPackedSourceResult(harness.current.result), true);
  assert.equal(harness.current.active, null);
  assert.notEqual(harness.current.result.waveforms.baseline.brain_uv[0].buffer, slabB);
});
