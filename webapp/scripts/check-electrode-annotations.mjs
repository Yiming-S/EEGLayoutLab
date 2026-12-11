import test from 'node:test';
import { CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS } from '../contracts/scientific-options.mjs';
import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { designCSV, parseDesign, scientificDesign, validateDesign } from '../lib/design-decision.ts';
import { apiFetch, followTask } from '../client/task-client.ts';
import * as decision from '../lib/design-decision.ts';
import { isShowcaseDisplayCopy, verifyShowcaseDisplayCopy } from '../lib/showcase-display-copy.ts';
import { canCompareRecord } from '../lib/workspace-navigation.ts';
import { safeReturnHref } from '../lib/ui-language.ts';
import { createHookHarness } from './helpers/hook-harness.mjs';
import { projectChoiceId, projectRecordChoices } from '../features/projects/project-record-choices.ts';

const hash = value => createHash('sha256').update(typeof value === 'string' ? value : JSON.stringify(value)).digest('hex');
const base = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Shared layout',
  xyz_mm: Array.from({ length: 64 }, (_, i) => [(i % 8) * 6, Math.floor(i / 8) * 6, 1e-14]), region_indices: Array.from({ length: 64 }, (_, i) => i % 2) };
const names = prefix => Array.from({ length: 64 }, (_, i) => `${prefix}${i + 1}`);
const a = { ...base, electrode_names: names('A') };
// The canonical request, as the service's normalizer gives it for these inputs.
const request = { action: 'evaluate', design: base, radius_mm: 6, seed: 42 };

void test('CSV and JSON preserve exact names, coordinate row order and zero-based regions; legacy JSON stays bare', () => {
  const design = { ...a, electrode_names: names('电极').map((n, i) => i === 0 ? ' "Fp,1" ' : i === 1 ? '<script>channel</script>' : n) };
  assert.deepEqual(parseDesign(JSON.stringify(design)), design);
  assert.deepEqual(parseDesign(designCSV(design), design.name), design);
  assert.deepEqual(validateDesign(base), base);
  assert.deepEqual(scientificDesign(design), base);
  assert.equal(designCSV(base).split('\n')[2].split(',')[0], 'E1');
  for (const invalid of [names('A').slice(1), names('A').fill('duplicate'), names('A').map((v, i) => i ? v : 'line\nfeed'), names('A').map((v, i) => i ? v : 'x'.repeat(129))])
    assert.throws(() => validateDesign({ ...base, electrode_names: invalid }));
});

function fixture() {
  const identity = { test_identity: 'frozen' }, key = hash({ request, identity });
  const result = { schema: 'design-evaluation/1', status: 'completed', request, forward_mode: 'cached_fem', evaluated_xyz_mm: base.xyz_mm,
    nominal: { field_relative: 1, field_absolute: 0.9, reference_field_absolute: 0.9, sensitivity_tail: 1, localization_relative: 1, median_mm: 10, p90_mm: 20, reference_median_mm: 10, reference_p90_mm: 20 }, projection_max_mm: 0, trials: [], provenance: { candidate_count: 64, original: [1 / 3, -1e-18, 1.0000000000000002] } };
  const cache = { key, identity, result, result_sha256: hash(result) };
  const record = { id: key, label: base.name, dataset_id: 'design_evaluation', status: 'completed', region_count: 2, mode: 'design_evaluation', compatible: true,
    request: null, spacing_mm: 6, geometry: null, metrics: { ...result.nominal, conditional_global: 1 }, layout: { id: key, xyzMm: result.evaluated_xyz_mm, regionIndices: base.region_indices, referenceXyzMm: base.xyz_mm },
    provenance: { forward_mode: 'cached_fem', design_result: { path: `results/v2/design_evaluation_jobs/${key}/cache.json`, sha256: hash(JSON.stringify(cache)) } } };
  // The annotation the service stores for the named submission of design `a` by this owner: its id is a digest of
  // the names, the record and the request, written here as the service gives it.
  const annotation = { schema: 'eeg-electrode-annotation/1', id: '595c503b90ed4c19a8d46ef326db15036465441e2ae0388a25e492f1ee80f087',
    record_id: key, request_sha256: 'f155c219c6c9c27fc0c60f68e9eba353b52f8c0e0bbe41a2b63801e0f29933e8', electrode_names: a.electrode_names };
  return { key, record, cache, annotation };
}


void test('task polling retains the explicitly selected name variant when a shared receipt has a newer variant', async t => {
  const id = 'd'.repeat(64), calls = [], initial = { id: randomUUID(), status: 'running', annotation_id: id };
  t.mock.method(globalThis, 'fetch', async url => { calls.push(url); return { ok: true, status: 200, json: async () => ({ job: { ...initial, status: 'completed' } }) }; });
  await followTask({ service: 'design-evaluation', initial, signal: new AbortController().signal, onJob() {}, onConnection() {}, firstDelayMs: 0 });
  assert.equal(calls[0], `/api/design-evaluation/jobs/${initial.id}?annotation_id=${id}`);
});


void test('opening and refreshing a saved evaluation restores original inputs, exact names, seed and radius with GET only', async t => {
  const f = fixture(), annotation = f.annotation;
  const savedRequest = { ...request, radius_mm: 10, seed: 97 }, actual = base.xyz_mm.map(point => [point[0], point[1], point[2] + 0.25]);
  const record = { ...f.record, electrode_annotation: annotation, layout: { ...f.record.layout, xyzMm: actual } };
  const result = { ...f.cache.result, request: savedRequest, evaluated_xyz_mm: actual, projection_max_mm: 0.25 };
  const bundle = { schema: 'eeg-reproducibility-bundle/1', record_id: f.key, reproduction: { request: savedRequest }, original_record: { result } };
  const calls = [], writes = [], stored = new Map(), location = { search: `?a=${f.key}&annotation_a=${annotation.id}` };
  const globals = { window: { location, history: { replaceState(_state, _unused, href) { location.search = new URL(href, 'http://localhost').search; } } },
    sessionStorage: { getItem: key => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value) },
    fetch: async url => { calls.push(url); return { ok: true, json: async () => url === '/api/local-compute/library' ? { schema: 'local-data-library/1', records: [record] } : url.includes('/bundle') ? bundle : { record } }; } };
  const imports = { ...decision, readRecordLabels: async () => ({}), withRecordLabel: record => record, CONDUCTIVITY_SCENARIOS, NOISE_MODEL_PRESETS, canCompareRecord, safeReturnHref, isShowcaseDisplayCopy, verifyShowcaseDisplayCopy, useLanguage: () => ({ tx: text => text, locale: 'en' }), apiFetch, followTask,
    isTaskRunning: job => ['queued', 'running'].includes(job?.status), cancelTask: () => { throw new Error('Unexpected cancellation'); },
    submitTask: async (_kind, body) => { writes.push(body); return { job: { id: randomUUID(), status: 'completed', key: f.key, result } }; } };
  const create = () => createHookHarness({ filename: new URL('../features/decision/use-decision-controller.ts', import.meta.url), exportName: 'useDecisionController', imports, globals, args: ['coordinates'] });
  let harness = await create();
  t.after(() => harness.dispose());
  await harness.waitFor(value => Boolean(value.result));
  assert.deepEqual(harness.current.design, { ...base, electrode_names: a.electrode_names });
  assert.deepEqual(harness.current.result.evaluated_xyz_mm, actual);
  assert.equal(harness.current.seed, 97); assert.equal(harness.current.radius, 10); assert.equal(writes.length, 0);
  assert.ok(calls.some(url => url.endsWith(`/bundle?annotation_id=${annotation.id}`)));
  assert.equal(new URL(harness.current.here, 'http://localhost').searchParams.has('resume'), false);
  harness.dispose(); harness = await create();
  await harness.waitFor(value => Boolean(value.result));
  assert.equal(writes.length, 0); assert.deepEqual(harness.current.design.electrode_names, a.electrode_names);
  await harness.act(value => value.runEvaluation('evaluate'));
  assert.deepEqual(writes[0].request, savedRequest);
  assert.deepEqual(writes[0].electrode_names, a.electrode_names);
});

// From a test that read the library through the Node host's routes: the name variants of one layout are choices of
// their own when a project attaches a record.
void test('the name variants of one layout are separate project choices', () => {
  const f = fixture(), other = { ...f.annotation, id: 'b'.repeat(64), electrode_names: f.annotation.electrode_names.map(name => name.replace('A', 'B')) };
  const library = { schema: 'local-data-library/1', records: [f.record], electrode_annotations: [f.annotation, other] };
  const choices = projectRecordChoices('layout', library, 'en');
  assert.deepEqual(choices.map(choice => choice.annotation_id), [undefined, f.annotation.id, other.id]);
  assert.equal(new Set(choices.map(projectChoiceId)).size, 3);
  assert.deepEqual(choices.map(projectChoiceId), [`layout:${f.key}`, `layout:${f.key}:${f.annotation.id}`, `layout:${f.key}:${other.id}`]);
});
