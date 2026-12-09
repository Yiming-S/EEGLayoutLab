import assert from 'node:assert/strict';
import test from 'node:test';
import { recommendMultiHead, recommendSingleHead } from '../lib/layout-recommendation.ts';

const metrics = (field, rest = {}) => ({ field_relative: field, sensitivity_tail: 0.4, median_mm: 22, p90_mm: 38, ...rest });
const layout = (id, electrodeCount, field, rest = {}) => ({ id, electrodeCount, metrics: metrics(field), ...rest });
const byId = rows => rows.map(row => row.candidate.id);

void test('single head chooses the fewest passing electrodes and reports the independent highest field', () => {
  const compact = layout('compact', 8, 0.69, { metrics: metrics(0.69, { sensitivity_tail: 0.2 }) });
  const suitable = layout('suitable', 12, 0.65, { coordinates: [[1, 2, 3]], metrics: metrics(0.65, { median_mm: 24 }) });
  const highest = layout('high', 16, 0.94, { metrics: metrics(0.94, { p90_mm: 50 }) });
  const result = recommendSingleHead([highest, compact, suitable], {
    minFieldPercent: 65, minAmplitudePercent: 40, maxMedianMm: 24, maxP90Mm: 38,
  });
  assert.equal(result.state, 'ready');
  assert.strictEqual(result.minimum.candidate, suitable);
  assert.strictEqual(result.highest.candidate, highest);
  assert.deepEqual(result.rows.map(row => row.failed), [['sensitivity_tail'], [], ['p90_mm']]);
  assert.deepEqual(result.byElectrodeCount.map(group => group.electrodeCount), [8, 12, 16]);
  assert.deepEqual(byId(result.pareto), ['compact', 'high']);
});

void test('single head uses deterministic concrete layouts for ties and never averages seeds', () => {
  const rows = [layout('area', 8, 0.6, { areaCm2: 20, radiusMm: 20, seedIndex: 0 }),
    layout('radius', 8, 0.6, { areaCm2: 18, radiusMm: 25, seedIndex: 0 }),
    layout('seed', 8, 0.6, { areaCm2: 18, radiusMm: 20, seedIndex: 1 }),
    layout('stable-b', 8, 0.6, { areaCm2: 18, radiusMm: 20, seedIndex: 0 }),
    layout('stable-a', 8, 0.6, { areaCm2: 18, radiusMm: 20, seedIndex: 0 }),
    layout('lower-field', 8, 0.58, { areaCm2: 15, radiusMm: 20, seedIndex: 2 }),
    layout('same-field-more-electrodes', 12, 0.6, { areaCm2: 16, radiusMm: 20 })];
  for (const inputs of [rows, rows.toReversed()]) {
    const result = recommendSingleHead(inputs, { minFieldPercent: 60 });
    assert.deepEqual(byId(result.rows.slice(0, 6)), ['stable-a', 'stable-b', 'seed', 'radius', 'area', 'lower-field']);
    assert.strictEqual(result.minimum.candidate, rows[4]);
    assert.strictEqual(result.highest.candidate, rows[4]);
    assert.deepEqual(byId(result.pareto), ['stable-a']);
  }
});

void test('single head separates a missing cutoff metric from a missing field score and a geometry refusal', () => {
  const available = layout('available', 12, 0.8);
  const refused = layout('refused', 8, 0.9, { status: 'geometry_refused', reason: 'Physical spacing' });
  const unknown = layout('unknown', 8, 0.75, { metrics: metrics(0.75, { sensitivity_tail: null }) });
  const thresholds = { minAmplitudePercent: 30 };
  const incomplete = recommendSingleHead([available, refused, unknown], thresholds);
  assert.equal(incomplete.state, 'incomplete');
  assert.equal(incomplete.minimum, null);
  assert.equal(incomplete.highest.candidate.id, 'available');
  assert.deepEqual(incomplete.rows.map(row => [row.candidate.id, row.state, row.missing, row.reason]), [
    ['unknown', 'unavailable', ['sensitivity_tail'], null], ['refused', 'geometry_refused', [], 'Physical spacing'],
    ['available', 'qualified', [], null],
  ]);
  const missingField = recommendSingleHead([available, { ...unknown, status: 'unavailable' }, refused], thresholds);
  assert.equal(missingField.highest, null);
  assert.equal(missingField.minimum, null);
  assert.deepEqual(missingField.pareto, []);
  assert.equal(recommendSingleHead([available, refused], thresholds).minimum.candidate.id, 'available');
});

void test('single head handles optional limits, negative retention, invalid input and no passing layout', () => {
  const candidate = layout('negative', 8, -0.2);
  const unthresholded = recommendSingleHead([candidate]);
  assert.equal(unthresholded.state, 'no_thresholds');
  assert.equal(unthresholded.minimum, null);
  assert.equal(unthresholded.highest.field, -0.2);
  assert.equal(recommendSingleHead([candidate], { minFieldPercent: -20 }).state, 'ready');
  assert.equal(recommendSingleHead([candidate], { minFieldPercent: 0 }).state, 'none_pass');
  assert.equal(recommendSingleHead([candidate], { maxMedianMm: -1 }).state, 'invalid_thresholds');
  assert.equal(recommendSingleHead([candidate], { minAmplitudePercent: Infinity }).minimum, null);
  assert.equal(recommendSingleHead([], { minAmplitudePercent: 30 }).state, 'no_candidates');
});

const onHead = (headId, field) => ({ headId, status: 'evaluated', metrics: metrics(field) });
const onDesign = (id, fields, rest = []) => ({
  id, electrodeCount: 8, evaluations: [...fields.map((field, index) => onHead(`h${index + 1}`, field)), ...rest],
});
const five = ['h1', 'h2', 'h3', 'h4', 'h5'];

void test('multi head counts refused heads in coverage and ranks by coverage then worst then median field', () => {
  const broad = onDesign('broad', [0.64, 0.65, 0.66, 0.67, 0.68]);
  const refused = onDesign('refused', [0.8, 0.82, 0.81, 0.8], [
    { headId: 'h5', status: 'geometry_refused', reason: 'Physical spacing' },
  ]);
  const weakTail = onDesign('weak-tail', [0.4, 0.75, 0.8, 0.8, 0.8]);
  const strongerTail = onDesign('stronger-tail', [0.59, 0.61, 0.7, 0.72, 0.73]);
  const higherMedian = onDesign('higher-median', [0.59, 0.61, 0.72, 0.73, 0.73]);
  const result = recommendMultiHead([weakTail, broad, refused, strongerTail, higherMedian], {
    designHeadIds: five, thresholds: { minFieldPercent: 60 },
  });
  assert.equal(result.state, 'ready');
  assert.deepEqual(byId(result.ranking), ['broad', 'refused', 'higher-median', 'stronger-tail', 'weak-tail']);
  assert.strictEqual(result.winner.candidate, broad);
  const { design } = result.rows.find(row => row.candidate.id === 'refused');
  assert.deepEqual([design.qualified, design.geometryRefused, design.unavailable, design.total], [4, 1, 0, 5]);
  assert.equal(design.heads.at(-1).reason, 'Physical spacing');
});

void test('without thresholds the shared layout uses successful geometry coverage and worst field', () => {
  const higherMedian = onDesign('higher-median', [0.5, 0.9, 0.98]);
  const safer = onDesign('safer', [0.6, 0.61, 0.62]);
  const higherObservedButRefused = onDesign('refused', [0.8, 0.82], [{ headId: 'h3', status: 'geometry_refused' }]);
  const result = recommendMultiHead([higherMedian, safer, higherObservedButRefused], { designHeadIds: five.slice(0, 3) });
  assert.equal(result.state, 'ready');
  assert.equal(result.thresholdsActive, false);
  assert.equal(result.minimum, null);
  assert.deepEqual(byId(result.ranking), ['safer', 'higher-median', 'refused']);
  assert.equal(result.winner.design.qualified, 3);
  assert.equal(result.winner.design.worstField, 0.6);
  assert.equal(result.winner.design.medianField, 0.61);
});

void test('joint policy requires geometry and thresholds on every head, then ranks by worst and median field', () => {
  const designs = [
    onDesign('refused', [0.98], [{ headId: 'h2', status: 'geometry_refused' }]),
    onDesign('lower-median', [0.72, 0.73]),
    onDesign('higher-median', [0.72, 0.8]),
    onDesign('failed-amplitude', [0.77], [{ headId: 'h2', status: 'evaluated', metrics: metrics(0.79, { sensitivity_tail: 0.05 }) }]),
  ];
  const options = { designHeadIds: ['h1', 'h2'], thresholds: { minFieldPercent: 60, minAmplitudePercent: 20 }, policy: 'joint' };
  const result = recommendMultiHead(designs, options);
  assert.deepEqual(byId(result.ranking), ['failed-amplitude', 'higher-median', 'lower-median']);
  assert.equal(result.winner.candidate.id, 'higher-median');
  assert.equal(result.winner.design.qualified, 2);
  const below = recommendMultiHead([designs[0], designs[3]], options);
  assert.equal(below.state, 'none_pass');
  assert.equal(below.winner, null);
  assert.equal(below.minimum, null);
  assert.equal(below.rows[1].design.qualified, 1);
});

void test('joint policy picks the fewest qualified electrodes and breaks count ties by rank', () => {
  const candidates = [
    { ...onDesign('geometry-refused', [0.98], [{ headId: 'h2', status: 'geometry_refused' }]), electrodeCount: 8 },
    { ...onDesign('below-floor', [0.9, 0.59]), electrodeCount: 12 },
    { ...onDesign('lower-score', [0.63, 0.9]), electrodeCount: 16 },
    { ...onDesign('minimum', [0.65, 0.7]), electrodeCount: 16 },
    { ...onDesign('winner', [0.74, 0.76]), electrodeCount: 24 },
  ];
  const options = { designHeadIds: ['h1', 'h2'], policy: 'joint' };
  const result = recommendMultiHead(candidates, { ...options, thresholds: { minFieldPercent: 60 } });
  assert.equal(result.winner.candidate.id, 'winner');
  assert.equal(result.minimum.candidate.id, 'minimum');
  assert.equal(recommendMultiHead(candidates, options).minimum, null);
});

void test('missing design-head evaluations withhold rankings without discarding observed head results', () => {
  const withFailures = onDesign('unsettled', [0.7], [
    { headId: 'h2', status: 'geometry_refused', reason: 'Projection distance' },
    { headId: 'h3', status: 'unavailable', reason: 'Missing head model' },
    onHead('h4', 0.9), onHead('h4', 0.9),
  ]);
  const competitor = onDesign('competing', [0.65, 0.65, 0.65, 0.65, 0.65]);
  const result = recommendMultiHead([withFailures, competitor], { designHeadIds: five, thresholds: { minFieldPercent: 60 } });
  assert.equal(result.state, 'incomplete');
  assert.equal(result.winner, null);
  assert.deepEqual(result.ranking, []);
  const { design } = result.rows[0];
  assert.deepEqual([design.qualified, design.geometryRefused, design.unavailable, design.total], [1, 1, 3, 5]);
  assert.equal(design.heads[2].reason, 'Missing head model');
});

void test('holdout outcomes are reported separately and never change design selection', () => {
  const options = { designHeadIds: ['h1', 'h2'], holdoutHeadIds: ['holdout'], thresholds: { minFieldPercent: 60 } };
  const a = onDesign('a', [0.7, 0.75]);
  const b = onDesign('b', [0.6, 0.9]);
  const initial = recommendMultiHead([a, b], options);
  const validated = recommendMultiHead([
    { ...a, evaluations: [...a.evaluations, onHead('holdout', 0.2)] },
    { ...b, evaluations: [...b.evaluations, onHead('holdout', 0.99)] },
  ], options);
  assert.equal(initial.state, 'ready');
  assert.equal(initial.winner.holdout.unavailable, 1);
  assert.equal(validated.winner.candidate.id, 'a');
  assert.equal(validated.winner.holdout.belowThreshold, 1);
  assert.equal(validated.rows[1].holdout.qualified, 1);
  assert.deepEqual(byId(validated.ranking), byId(initial.ranking));
  assert.equal(recommendMultiHead([a, b], { ...options, thresholds: { minFieldPercent: 100 } }).winner, null);
  assert.equal(recommendMultiHead([a, b], { designHeadIds: [] }).state, 'no_design_heads');
});
