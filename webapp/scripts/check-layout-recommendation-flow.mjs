import assert from 'node:assert/strict';
import test from 'node:test';
import {
  MAPPED_SPACING_REFUSED, recommendationCounts, recommendationSearchesPerCount,
  runLayoutRecommendation,
} from '../client/layout-recommendation.ts';
import { DEADLINE_MESSAGE } from '../lib/local-compute.ts';

const HEALTH = '/api/local-compute/health';
const SEARCH = '/api/local-compute/jobs';
const CAPACITY = '/api/local-compute/capacity';
const EVALUATE = '/api/design-evaluation/jobs';
const TOKEN = 'recommendation-test-token';
const NOISE = { kind: 'spatial', rho: 0.5, length_mm: 20 };

function plan(extra = {}) {
  return {
    mode: 'single',
    request: { mode: 'preset', region_count: 2, radius_mm: 35, mask_codes: ['AL', 'AR'], min_spacing_mm: 8 },
    designHeads: [], holdoutHeads: [], maxElectrodes: 8, thresholds: {},
    ...extra,
  };
}

function mockQueue(t, answer) {
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    const call = {
      url, method: init.method ?? 'GET', body: init.body && JSON.parse(init.body),
      token: new Headers(init.headers).get('X-EEG-Compute-Token'), signal: init.signal,
    };
    calls.push(call);
    return url === HEALTH ? Response.json({ token: TOKEN }) : answer(call);
  });
  return calls;
}

function coords(count, offset = 0) {
  return {
    xyzMm: Array.from({ length: count }, (_, index) => [offset + 12 * (index % 4), 12 * Math.floor(index / 4), 40]),
    regionIndices: Array.from({ length: count }, (_, index) => Number(index >= count / 2)),
  };
}

function searchJob(request, id, { offset = 0, status = 'completed', message = '' } = {}) {
  const layout = coords(request.electrode_count ?? 64, offset);
  return {
    id, key: id, request, status, message,
    result: status === 'completed' ? { layout, geometry: { union_area_cm2: 31 }, metrics: { field_relative: 1.5 } } : null,
  };
}

function evalJob(id, field, mappedSpacing) {
  return {
    id, key: id, status: 'completed',
    result: {
      nominal: { field_relative: field, sensitivity_tail: 0.4, median_mm: 22, p90_mm: 36 },
      ...(mappedSpacing === undefined ? {} : { native_qa: { head: { minimum_spacing_mm: mappedSpacing } } }),
    },
  };
}

const jobResponse = job => Response.json({ job }, { headers: { 'X-EEG-API-Version': '1' } });
const run = (input, options = {}) => runLayoutRecommendation(input, {
  signal: new AbortController().signal, onProgress() {}, ...options,
});
const searchCalls = calls => calls.filter(call => call.url === SEARCH);
const evaluationCalls = calls => calls.filter(call => call.url === EVALUATE);
const fixedOffset = call => call.body.design.xyz_mm[0][0];

void test('recommendation captures the plan and evaluates each unique fixed layout after deterministic searches', async t => {
  const original = plan({
    budget: 'extended', maxElectrodes: 12, thresholds: { minFieldPercent: 60, minAmplitudePercent: 30 },
    request: { ...plan().request, seed_index: 3, objective_mode: 'composite', noise_model: { ...NOISE } },
  });
  assert.deepEqual(recommendationCounts(original.request, 12), [8, 12]);
  assert.deepEqual(recommendationCounts({ ...original.request, region_count: 3, allocation_mode: 'adaptive' }, 64), [12, 16, 24, 32, 48]);
  assert.equal(recommendationSearchesPerCount(original), 4);
  let nextSearch = 0, nextEvaluation = 0, firstJob;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) {
      const offset = call.body.electrode_count === 8 && call.body.objective_mode === 'composite' ? 5 : 0;
      const job = searchJob(call.body, `s${++nextSearch}`, { offset });
      if (nextSearch === 1) {
        firstJob = job;
        return jobResponse({ id: job.id, status: 'queued' });
      }
      return jobResponse(job);
    }
    if (call.url === SEARCH + '/s1') return jobResponse(firstJob);
    const field = call.body.design.xyz_mm.length === 12 ? 0.9 : fixedOffset(call) === 5 ? 0.7 : 0.5;
    return jobResponse(evalJob(`e${++nextEvaluation}`, field));
  });
  const captured = structuredClone(original);
  const progress = [];
  const result = await run(original, {
    timeLimitSeconds: 300,
    onProgress(update) {
      progress.push(update);
      if (progress.length !== 1) return;
      original.maxElectrodes = 8;
      original.request.radius_mm = 55;
      original.request.mask_codes.reverse();
      original.request.noise_model.length_mm = 40;
      original.thresholds.minFieldPercent = 100;
      original.designHeads.push('ixi001');
    },
  });
  assert.deepEqual(result.plan, captured);
  assert.deepEqual(result.searchedCounts, [8, 12]);
  assert.deepEqual(calls.map(call => call.url), [HEALTH, SEARCH, SEARCH + '/s1', ...Array(7).fill(SEARCH), ...Array(3).fill(EVALUATE)]);
  assert.deepEqual(calls.filter(call => call.method === 'GET').map(call => call.url), [HEALTH, SEARCH + '/s1']);
  assert.ok(calls.filter(call => call.method === 'POST').every(call => call.token === TOKEN));
  assert.deepEqual(searchCalls(calls).map(({ body }) => [body.electrode_count, body.objective_mode, body.seed_index ?? 0]), [
    [8, 'field', 3], [8, 'field', 0], [8, 'field', 1], [8, 'composite', 3],
    [12, 'field', 3], [12, 'field', 0], [12, 'field', 1], [12, 'composite', 3],
  ]);
  for (const { body } of searchCalls(calls)) {
    assert.deepEqual(body.mask_codes, ['AL', 'AR']);
    assert.deepEqual(body.noise_model, NOISE);
    assert.deepEqual([body.radius_mm, body.min_spacing_mm, body.time_limit_seconds, body.head_id], [35, 8, 300, undefined]);
  }
  const fixed = evaluationCalls(calls).map(call => call.body);
  assert.deepEqual(fixed.map(body => [body.design.xyz_mm.length, body.design.xyz_mm[0][0]]), [[8, 0], [8, 5], [12, 0]]);
  assert.ok(fixed.every(body => body.action === 'evaluate' && body.radius_mm === 6 && body.seed === 42 && body.min_spacing_mm === 8 && !body.head_id && !body.time_limit_seconds));
  for (const body of fixed) assert.deepEqual(body.noise_model, NOISE);
  assert.deepEqual(result.searches.map(search => search.candidateId), ['s1', 's1', 's1', 's4', 's5', 's5', 's5', 's5']);
  assert.deepEqual([result.single.minimum.candidate.id, result.single.highest.candidate.id], ['s4', 's5']);
  assert.deepEqual(progress.at(-1), { phase: 'evaluation', completed: 3, total: 3, headId: '', electrodeCount: 12, spacingMm: 8 });
});

for (const scenario of ['complete', 'deadline', 'failed seed', 'missing median', 'missing field']) {
  void test(`single-head searches distinguish observed scores from final recommendations: ${scenario}`, async t => {
    const request = { mode: 'preset', region_count: 2, radius_mm: 35, mask_codes: ['AL', 'AR'] };
    const input = plan({ request: { ...request, min_spacing_mm: 4 }, maxElectrodes: 64, thresholds: { maxMedianMm: 20 } });
    const calls = mockQueue(t, call => {
      if (call.url === SEARCH) {
        const count = call.body.electrode_count ?? 64;
        const seed = call.body.seed_index ?? 0;
        const id = `s${count}-${call.body.objective_mode ?? 'min'}-${seed}`;
        if (id === 's48-field-1' && scenario === 'failed seed') {
          return jobResponse(searchJob(call.body, id, { status: 'failed', message: 'Seed failed' }));
        }
        return jobResponse(searchJob(call.body, id, {
          status: count < 32 ? 'no_layout' : 'completed',
          offset: count === 48 && seed === 1 ? 5 : 0,
          message: id === 's48-field-0' && scenario === 'deadline' ? DEADLINE_MESSAGE : '',
        }));
      }
      const count = call.body.design.xyz_mm.length;
      const id = count === 48 ? fixedOffset(call) === 5 ? 'B' : 'A' : count === 32 ? 'R' : 'C';
      const job = evalJob('e' + id, { R: 0.72, A: 0.80, B: 0.75, C: 0.77 }[id]);
      job.result.nominal.median_mm = id === 'A' ? 25 : 15;
      if (id === 'A' && scenario === 'missing median') job.result.nominal.median_mm = null;
      if (id === 'A' && scenario === 'missing field') job.result.nominal.field_relative = null;
      return jobResponse(job);
    });
    const { searches, searchComplete, single } = await run(input);
    const counts = [8, 12, 16, 24, 32, 48, 64];
    const fixed = scenario === 'failed seed' ? [[32, 0], [48, 0], [64, 0]] : [[32, 0], [48, 0], [48, 5], [64, 0]];
    assert.deepEqual(calls.map(call => [call.method, call.url]), [
      ['GET', HEALTH], ...Array(21).fill(['POST', SEARCH]), ...fixed.map(() => ['POST', EVALUATE]),
    ]);
    // The protocol omits the default 4 mm spacing, 64 electrodes, seed zero and minimum objective.
    assert.deepEqual(searchCalls(calls).map(call => call.body), counts.flatMap(count => {
      const base = count === 64 ? request : { ...request, electrode_count: count };
      return [{ ...base, objective_mode: 'field' }, { ...base, objective_mode: 'field', seed_index: 1 }, base];
    }));
    assert.deepEqual(evaluationCalls(calls).map(call => call.body), fixed.map(([count, offset]) => {
      const { xyzMm, regionIndices } = coords(count, offset);
      return {
        action: 'evaluate', radius_mm: 6, seed: 42,
        design: { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm',
          name: '自动推荐候选布局', xyz_mm: xyzMm, region_indices: regionIndices },
      };
    }));
    const [first, middle, last] = single.byElectrodeCount;
    assert.deepEqual([first.minimum.candidate.recordId, last.minimum.candidate.recordId], ['eR', 'eC']);
    assert.equal(single.state, scenario === 'complete' ? 'ready' : 'incomplete');
    assert.equal(single.minimum?.candidate.id, scenario === 'complete' ? 's32-field-0' : undefined);
    if (scenario === 'deadline' || scenario === 'failed seed') {
      const trials = searches.filter(search => search.electrodeCount === 48);
      assert.equal(searchComplete, false);
      assert.equal(trials[0].deadlineLimited, scenario === 'deadline');
      assert.equal(trials[1].status, scenario === 'deadline' ? 'candidate' : 'unavailable');
      assert.equal(middle.highest.field, 0.8, 'The incomplete count still has a score for inspection');
      assert.equal(single.highest, null);
      return;
    }
    assert.equal(searchComplete, true);
    const candidateB = middle.rows.find(row => row.candidate.id === 's48-field-1');
    assert.deepEqual([candidateB.candidate.recordId, candidateB.field, candidateB.state], ['eB', 0.75, 'qualified']);
    assert.equal(middle.minimum, scenario === 'complete' ? candidateB : null);
    assert.equal(single.highest, middle.highest);
    if (scenario === 'missing field') {
      assert.equal(middle.highest, null);
    } else {
      const { candidate, field, state } = middle.highest;
      assert.deepEqual([candidate.id, candidate.recordId, field, state],
        ['s48-field-0', 'eA', 0.8, scenario === 'complete' ? 'below_threshold' : 'unavailable']);
    }
  });
}

void test('single-head recommendations enforce mapped spacing even without performance thresholds', async t => {
  const input = plan({ request: { ...plan().request, min_spacing_mm: 4 }, designHeads: ['ixi001'] });
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) {
      const seed = call.body.seed_index ?? 0;
      return jobResponse(searchJob(call.body, 's' + seed, { offset: seed * 5 }));
    }
    return jobResponse(fixedOffset(call) === 0 ? evalJob('too-close', 0.99, 3.99) : evalJob('at-limit', 0.7, 4));
  });
  const { single } = await run(input);
  assert.deepEqual(evaluationCalls(calls).map(({ body }) => body.head_id), ['ixi001', 'ixi001']);
  assert.equal(single.state, 'no_thresholds');
  assert.equal(single.minimum, null);
  assert.equal(single.highest.candidate.recordId, 'at-limit');
  const refused = single.rows.find(row => row.candidate.recordId === 'too-close');
  assert.deepEqual([refused.state, refused.field, refused.candidate.mappedMinimumSpacingMm], ['geometry_refused', null, 3.99]);
});

void test('shared layouts enforce full mapped spacing and validate only the frozen winner on holdout heads', async t => {
  const input = plan({ mode: 'shared', designHeads: ['ixi002', 'ixi001'], holdoutHeads: ['ixi003'], thresholds: { minFieldPercent: 60 } });
  let nextSearch = 0, nextEvaluation = 0;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) return jobResponse(searchJob(call.body, `s${++nextSearch}`, { offset: (call.body.seed_index ?? 0) * 5 }));
    const { head_id: head } = call.body, offset = fixedOffset(call);
    const field = head === 'ixi003' ? 0.1 : offset === 0 ? 0.95 : 0.65;
    const spacing = offset === 5 ? 8.1 : head === 'ixi001' ? 8 - 0.5e-7 : 8 - 2e-7;
    return jobResponse(evalJob(`e${++nextEvaluation}`, field, spacing));
  });
  const result = await run(input);
  assert.deepEqual(searchCalls(calls).map(({ body }) => [body.head_id, body.design_head_ids, body.objective_mode, body.seed_index ?? 0]), [
    [undefined, ['ixi001', 'ixi002'], 'field', 0], [undefined, ['ixi001', 'ixi002'], 'field', 1],
  ]);
  assert.deepEqual(evaluationCalls(calls).map(call => [fixedOffset(call), call.body.head_id]), [
    [0, 'ixi001'], [0, 'ixi002'], [5, 'ixi001'], [5, 'ixi002'], [5, 'ixi003'],
  ]);
  const row = result.shared.rows[0];
  assert.deepEqual([row.design.qualified, row.design.geometryRefused, row.design.total], [1, 1, 2]);
  assert.equal(row.candidate.evaluations[0].mappedMinimumSpacingMm, 8 - 0.5e-7);
  assert.equal(row.design.heads[1].reason, MAPPED_SPACING_REFUSED);
  assert.equal(result.shared.winner.candidate.id, 's2');
  assert.equal(result.shared.minimum, result.shared.winner);
  assert.deepEqual(result.shared.ranking.map(({ candidate }) => candidate.id), ['s2']);
  assert.equal(result.shared.winner.holdout.belowThreshold, 1);
  assert.equal(result.shared.winner.holdout.heads[0].field, 0.1);
});

void test('shared searches compare every selected count and exact spacing, then validate the overall eligible winner', async t => {
  const input = plan({
    mode: 'shared', designHeads: ['ixi001', 'ixi002'], holdoutHeads: ['ixi003'],
    sharedElectrodeCounts: [64, 32, 48], sharedMinimumSpacingMm: 3.8, sharedSpacingsMm: [4, 5.25, 4],
    thresholds: { minFieldPercent: 60, maxMedianMm: 30 },
  });
  let nextSearch = 0;
  const calls = mockQueue(t, call => {
    const spacing = call.body.min_spacing_mm ?? 4;
    if (call.url === SEARCH) {
      const count = call.body.electrode_count ?? 64;
      const noLayout = count === 64 && spacing === 3.8;
      return jobResponse(searchJob(call.body, `s${++nextSearch}`, { status: noLayout ? 'no_layout' : 'completed' }));
    }
    const count = call.body.design.xyz_mm.length;
    const head = call.body.head_id;
    const mappedSpacing = count === 64 ? spacing - 0.05 : spacing + 0.05;
    const field = head === 'ixi003' ? 0.5 : count === 48 && head === 'ixi002' ? 0.59 : spacing === 5.25 ? 0.83 : spacing === 4 ? 0.8 : 0.72;
    return jobResponse(evalJob(`e-${spacing}-${count}-${head}`, field, mappedSpacing));
  });
  const progress = [];
  const result = await run(input, { onProgress: (update) => progress.push(update) });
  const requests = searchCalls(calls).map(({ body }) => [body.min_spacing_mm, body.electrode_count ?? 64]);
  assert.deepEqual(requests, [3.8, undefined, 5.25].flatMap(spacing => [32, 48, 64].flatMap(count => [[spacing, count], [spacing, count]])));
  assert.ok(searchCalls(calls).every(({ body }) => body.objective_mode === 'field' && !('head_id' in body)));
  assert.deepEqual(result.searchedCounts, [32, 48, 64]);
  assert.deepEqual(result.settings.map(({ spacingMm, electrodeCount, status }) => [spacingMm, electrodeCount, status]), [
    [3.8, 32, 'ready'], [3.8, 48, 'below_threshold'], [3.8, 64, 'not_found'],
    [4, 32, 'ready'], [4, 48, 'below_threshold'], [4, 64, 'geometry_refused'],
    [5.25, 32, 'ready'], [5.25, 48, 'below_threshold'], [5.25, 64, 'geometry_refused'],
  ]);
  assert.equal(result.settings[1].best.design.qualified, 1);
  assert.equal(result.settings[1].best.design.worstField, 0.59);
  assert.equal(result.candidates.length, 8, 'Identical coordinates are distinct observations when the spacing requirement changes.');
  const winner = result.shared.winner;
  assert.deepEqual([winner.candidate.electrodeCount, winner.candidate.spacingMm, winner.design.worstField], [32, 5.25, 0.83]);
  assert.equal(winner.holdout.belowThreshold, 1);
  const fixed = evaluationCalls(calls);
  assert.equal(fixed.filter(({ body }) => body.head_id === 'ixi003').length, 1);
  assert.equal(fixed.at(-1).body.min_spacing_mm, 5.25);
  assert.deepEqual(progress.at(-1), { phase: 'holdout', completed: 1, total: 1, headId: 'ixi003', electrodeCount: 32, spacingMm: 5.25 });
});

void test('shared search freezes both distinct recommendations before evaluating their unchanged layouts on holdout heads', async t => {
  const designHeads = ['ixi001', 'ixi002'];
  const input = plan({
    mode: 'shared', designHeads, holdoutHeads: ['ixi003'], sharedElectrodeCounts: [12, 16, 24],
    thresholds: { minFieldPercent: 65 },
  });
  let nextSearch = 0, refusedOnHoldout = 24;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) return jobResponse(searchJob(call.body, `s${++nextSearch}`));
    const { head_id: head, design } = call.body;
    const count = design.xyz_mm.length;
    const field = head === 'ixi003' ? 0.8 : count === 12 ? 0.64 : count === 16 ? 0.69 : 0.72;
    const spacing = head === 'ixi003' && count === refusedOnHoldout ? 7.5 : 8.1;
    return jobResponse(evalJob(`e-${count}-${head}`, field, spacing));
  });
  const progress = [];
  const result = await run(input, { onProgress: update => progress.push(update) });
  assert.equal(result.shared.winner.candidate.electrodeCount, 24);
  assert.equal(result.shared.minimum.candidate.electrodeCount, 16);
  assert.equal(result.shared.winner.holdout.geometryRefused, 1);
  assert.equal(result.shared.minimum.holdout.qualified, 1);
  const fixed = evaluationCalls(calls).map(call => call.body);
  assert.deepEqual(fixed.map(body => body.head_id), [...designHeads, ...designHeads, ...designHeads, 'ixi003', 'ixi003']);
  assert.deepEqual(fixed.slice(-2).map(body => body.design.xyz_mm), [coords(24).xyzMm, coords(16).xyzMm]);
  assert.deepEqual(progress.at(-1), { phase: 'holdout', completed: 2, total: 2, headId: 'ixi003', electrodeCount: 16, spacingMm: 8 });

  const firstRun = calls.splice(0);
  nextSearch = 0;
  refusedOnHoldout = 16;
  const repeat = await run(input);
  assert.equal(repeat.shared.winner.holdout.qualified, 1);
  assert.equal(repeat.shared.minimum.holdout.geometryRefused, 1);
  const requests = batch => batch.map(({ url, method, body }) => [url, method, body]);
  const designOrder = shared => shared.ranking.map(({ candidate, design }) => [candidate.id, design]);
  assert.deepEqual(requests(calls), requests(firstRun));
  assert.deepEqual(designOrder(repeat.shared), designOrder(result.shared));
  assert.equal(repeat.shared.winner.candidate.id, result.shared.winner.candidate.id);
  assert.equal(repeat.shared.minimum.candidate.id, result.shared.minimum.candidate.id);
});

void test('shared setting validation rejects unsupported counts and spacings before fetching a session', async t => {
  const calls = mockQueue(t, () => assert.fail('No requests expected'));
  const input = plan({ mode: 'shared', designHeads: ['ixi001', 'ixi002'], sharedMinimumSpacingMm: 3.8 });
  await assert.rejects(run({ ...input, sharedSpacingsMm: [3.75] }), /额外间距/);
  await assert.rejects(run({ ...input, sharedSpacingsMm: [4.001] }), /额外间距/);
  await assert.rejects(run({ ...input, request: { ...input.request, allocation_mode: 'adaptive' }, sharedElectrodeCounts: [64] }), /电极数量/);
  assert.deepEqual(calls, []);
});

void test('head screening distinguishes refusal of that candidate from missing technical results', async t => {
  const designHeads = ['ixi001', 'ixi002', 'ixi003'];
  let nextSearch = 0;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) return jobResponse(searchJob(call.body, `s${++nextSearch}`));
    if (call.body.head_id === 'ixi001') return jobResponse({
      id: 'physical', status: 'failed', message: '布局映射到头模 ixi001 后，有电极距该头模头皮 11 mm，超过10 mm；该布局在此头模上不评价。',
    });
    if (call.body.head_id === 'ixi002') return jobResponse({
      id: 'reference', status: 'failed', message: '头模 ixi002 上映射后的标准64参照未通过映射筛选；该头模不用于评价。',
    });
    return jobResponse(evalJob('no-geometry', 0.99));
  });
  const result = await run(plan({ mode: 'shared', designHeads, holdoutHeads: ['ixi004'] }));
  const { design } = result.shared.rows[0];
  assert.deepEqual(design.heads.map(head => head.state), ['geometry_refused', 'unavailable', 'unavailable']);
  assert.equal(design.total, 3);
  assert.equal(design.geometryRefused, 1);
  assert.equal(design.unavailable, 2);
  assert.deepEqual(evaluationCalls(calls).map(call => call.body.head_id), designHeads);
  assert.equal(result.shared.state, 'incomplete');
  assert.equal(result.shared.winner, null);
  assert.equal(result.settings[0].status, 'incomplete');
});

void test('an ambiguous submission stops the queue even after earlier work completed', async t => {
  let nextSearch = 0;
  const calls = mockQueue(t, call => {
    if (++nextSearch === 1) return jobResponse(searchJob(call.body, 'first'));
    return Response.json({ error: 'Submission status unknown' }, { status: 503 });
  });
  await assert.rejects(run(plan({ maxElectrodes: 12 })), { status: 503 });
  assert.deepEqual(calls.map(call => call.url), [HEALTH, SEARCH, SEARCH]);
});

void test('stopping while the server owns an active job prevents all subsequent submissions', async t => {
  const controller = new AbortController();
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) return jobResponse(searchJob(call.body, 'running', { status: 'running' }));
    controller.abort();
    return jobResponse({ id: 'running', status: 'completed' });
  });
  await assert.rejects(run(plan({ maxElectrodes: 12 }), { signal: controller.signal }), { name: 'AbortError' });
  assert.deepEqual(calls.map(call => [call.method, call.url]), [['GET', HEALTH], ['POST', SEARCH], ['GET', SEARCH + '/running']]);
  assert.equal(calls.at(-1).signal.aborted, true);
});

void test('losing an accepted evaluation stops the queue before another layout is submitted', async t => {
  let nextSearch = 0;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) {
      const offset = 5 * nextSearch;
      return jobResponse(searchJob(call.body, `s${++nextSearch}`, { offset }));
    }
    if (call.url === EVALUATE) return jobResponse({ id: 'unobserved', status: 'queued' });
    return Response.json({ error: 'Job receipt missing' }, { status: 404 });
  });
  await assert.rejects(run(plan()), /Job receipt missing/);
  assert.deepEqual(calls.map(call => call.url), [HEALTH, SEARCH, SEARCH, EVALUATE, EVALUATE + '/unobserved']);
});

void test('a time-limited candidate stays identified as partial and retains a later saved duplicate link', async t => {
  let nextSearch = 0;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) {
      const id = `s${++nextSearch}`;
      return jobResponse(searchJob(call.body, id, { message: id === 's1' ? DEADLINE_MESSAGE : '' }));
    }
    return jobResponse(evalJob('e1', 0.75));
  });
  const result = await run(plan({ thresholds: { minFieldPercent: 60 } }));
  assert.equal(result.searchComplete, false);
  assert.equal(result.single.state, 'incomplete');
  assert.equal(result.single.minimum, null);
  assert.equal(result.single.highest, null);
  assert.deepEqual(result.searches.map(search => search.deadlineLimited), [true, false]);
  assert.deepEqual(result.candidates.map(candidate => [candidate.id, candidate.layoutRecordId]), [['s1', 's2']]);
  assert.equal(evaluationCalls(calls).length, 1);
});

void test('only a capacity-confirmed search refusal leaves the other electrode counts eligible for recommendation', async t => {
  const capacityMessage = '最小间距8 mm、半径35 mm时，AL区最多容纳5个电极（容量上界），本次需要6个。请增大半径、减少电极总数或减小间距。';
  let searchError, verdict;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) {
      if (call.body.electrode_count === 8) return jobResponse(searchJob(call.body, `s8-${call.body.seed_index ?? 0}`));
      return Response.json({ error: searchError }, { status: 400 });
    }
    if (call.url === CAPACITY) return Response.json({
      spacing_mm: 8, radius_mm: 35, available: true, verdict, message: capacityMessage,
      regions: [{ site: 'AL', required: 6, lower: 5, upper: 5 }, { site: 'AR', required: 6, lower: 6, upper: 7 }],
      total: { required: 12, lower: 11, upper: 12 },
    });
    return jobResponse(evalJob('e1', 0.75));
  });
  for (const scenario of [
    { searchError: capacityMessage, verdict: 'refused', verified: true },
    { searchError: 'Invalid request', verdict: 'refused', verified: false },
    { searchError: capacityMessage, verdict: 'uncertain', verified: false },
  ]) {
    ({ searchError, verdict } = scenario);
    const previousCalls = calls.length;
    const result = await run(plan({ maxElectrodes: 12, thresholds: { minFieldPercent: 60 } }), { timeLimitSeconds: 300 });
    const checked = calls.slice(previousCalls);
    assert.deepEqual(checked.map(call => call.url), [HEALTH, SEARCH, SEARCH, SEARCH, CAPACITY, SEARCH, CAPACITY, EVALUATE]);
    for (const index of [4, 6]) {
      const { time_limit_seconds: _limit, ...search } = checked[index - 1].body;
      assert.deepEqual(checked[index].body, search);
      assert.equal(checked[index].token, TOKEN);
    }
    assert.deepEqual(result.searchedCounts, [8, 12]);
    assert.equal(result.searchComplete, scenario.verified);
    assert.deepEqual(result.searches.slice(2).map(search => [search.status, search.reason]),
      Array.from({ length: 2 }, () => [scenario.verified ? 'no_layout' : 'unavailable', searchError]));
    assert.equal(result.single.state, scenario.verified ? 'ready' : 'incomplete');
    assert.equal(result.single.minimum?.candidate.electrodeCount ?? null, scenario.verified ? 8 : null);
    assert.equal(result.candidates[0].metrics.field_relative, 0.75);
  }
});

void test('incomplete shared search reports observed results without choosing or validating a winner', async t => {
  const designHeads = ['ixi001', 'ixi002'];
  let nextSearch = 0;
  const calls = mockQueue(t, call => {
    if (call.url === SEARCH) {
      const id = `s${++nextSearch}`;
      return jobResponse(searchJob(call.body, id, id === 's2' ? { status: 'failed', message: 'Definitive search failure' } : {}));
    }
    return jobResponse(evalJob('e-' + call.body.head_id, 0.8, 8.1));
  });
  const result = await run(plan({ mode: 'shared', designHeads, holdoutHeads: ['ixi003'], thresholds: { minFieldPercent: 65 } }));
  assert.equal(result.searchComplete, false);
  assert.equal(result.searches[1].reason, 'Definitive search failure');
  assert.equal(result.shared.rows[0].design.qualified, 2);
  assert.equal(result.shared.state, 'incomplete');
  assert.equal(result.shared.winner, null);
  assert.equal(result.shared.minimum, null);
  assert.deepEqual(evaluationCalls(calls).map(call => call.body.head_id), designHeads);
});
