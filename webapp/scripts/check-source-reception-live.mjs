/** One explicitly bounded real experiment, then read-only cache replay. No new layout search. */
import assert from 'node:assert/strict';
import { readFile, readdir, mkdir, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { resolve, join } from 'node:path';
import { validateSourceResult } from './source-reception-server.mjs';
import { scriptServer } from './helpers/service-session.mjs';

// The Python service (eeglayoutlab serve): with EEG_SERVICE_RUNTIME (its <workspace>/.eeglayoutlab/runtime.json), or
// EEG_SERVICE_TOKEN and EEG_TEST_URL, the script signs in as its launched browser and sends the session cookie
// (helpers/service-session.mjs). With EEG_TEST_URL alone, the legacy Node host there. EEG_REPOSITORY_ROOT is the
// root the server serves (default this checkout); the report is written below it, so run the script on a copy of
// the installation.
const root = resolve(process.env.EEG_REPOSITORY_ROOT || '..');
const { base, service } = await scriptServer({ computes: true });
// Node's host knows a browser by the visitor cookie it issues; without it every poll would be another visitor's,
// and its records list only that browser's receipts.
let visitorCookie = '';
const cookies = (...extra) =>
  [service?.cookie, visitorCookie, ...extra].filter(Boolean).join('; ');
const call = async (path, options = {}) => {
  const headers = new Headers(options.headers);
  const cookie = cookies();
  if (cookie) headers.set('Cookie', cookie);
  const r = await fetch(base + path, { ...options, headers });
  const issued = r.headers.get('set-cookie');
  if (issued) visitorCookie = issued.split(';')[0];
  return r;
};
const json = async (path, options) => {
  const r = await call(path, options);
  const data = await r.json();
  assert.ok(r.ok, `${path}: ${r.status} ${data.error ?? ''}`);
  return data;
};
const originalPaths = [
  'webapp/public/data/single_head_optimization.json',
  'results/v2/current_strict_area_budget_study.json',
  'results/v2/current_multiregion_bank.json',
];
const digests = async () =>
  Promise.all(
    originalPaths.map(async (p) =>
      createHash('sha256')
        .update(await readFile(join(root, p)))
        .digest('hex'),
    ),
  );
const oldJobs = async () =>
  (await readdir(join(root, 'results/v2/local_app_jobs'), { recursive: true }))
    .filter((p) => p.endsWith('request.json'))
    .sort();
const beforeHashes = await digests(),
  beforeJobs = await oldJobs();
const h = await json('/api/source-reception/health');
assert.equal(
  h.active_job,
  null,
  'Do not interrupt an existing source computation',
);
assert.equal(
  (await json('/api/local-compute/health')).active_job,
  null,
  'Do not interrupt an existing layout computation',
);
const library = await json('/api/local-compute/library');
// The 64-electrode layout (no electrode_count): a search of 8 to 63 electrodes is the v2 stage's (plan 0005 slice 8).
const row = library.records.find(
  (r) =>
    r.status === 'completed' &&
    r.dataset_id === 'cache' &&
    r.request?.region_count === 2 &&
    r.request.radius_mm === 35 &&
    !r.request.electrode_count &&
    JSON.stringify(r.request.mask_codes) === JSON.stringify(['AL', 'AR']),
);
assert.ok(
  row,
  'Saved bilateral expanded-ear 32+32 layout must exist; never silently substitute',
);
const { record } = await json('/api/local-compute/library/' + row.id);
const request = {
  record_id: row.id,
  brain_region: 'frontal',
  waveform: 'burst',
  artifact_scale: 1,
  seed: 2026,
};
const options = {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'X-EEG-Compute-Token': h.token,
  },
  body: JSON.stringify(request),
};
const start = performance.now(),
  submitted = await json('/api/source-reception/jobs', options);
let job = submitted.job;
// Both hosts queue a new experiment first; v1's worker stops itself after 120 s.
while (['queued', 'running', 'cancelling'].includes(job.status)) {
  if (performance.now() - start > 240000)
    throw new Error('Integration test polling timed out');
  await new Promise((r) => setTimeout(r, 500));
  job = (await json('/api/source-reception/jobs/' + job.id)).job;
}
assert.equal(job.status, 'completed', job.message);
validateSourceResult(job.result, request, record);
assert.equal(job.result.protocol.sample_rate_hz, 200);
assert.equal(job.result.protocol.duration_s, 20);
const elapsed = performance.now() - start,
  lookupStart = performance.now(),
  stored = await json('/api/source-reception/lookup', options);
const cacheRoundtripMs = performance.now() - lookupStart;
assert.equal(stored.hit, true);
assert.equal(stored.job.cached, true);
assert.deepEqual(stored.job.result, job.result);
// Plan 0005 slice 8 (Python service only): a v2 experiment, as the reception page sends it, on a layout of 8 to 63
// electrodes that signal simulation lists. The candidate side receives on its K channels; its reconstructions and the
// standard64 side stay on 64; the protocol states K and K - 1.
let kStage = null;
if (service) {
  const layouts = await json('/api/source-reception/layouts');
  const kRow = layouts.records.find((r) => r.status === 'completed' && r.dataset_id === 'cache' && r.request?.electrode_count >= 8
    && r.request.electrode_count < 64);
  assert.ok(kRow, 'A listed radius-search layout of 8 to 63 electrodes is required');
  const count = kRow.request.electrode_count;
  const kRequest = { record_id: kRow.id, mode: 'multi_source', brain_region: 'frontal', waveform: 'burst', artifact_scale: 1,
    seed: 2026, region_definition: 'dk40-six-roi-v1' };
  const kOptions = { ...options, body: JSON.stringify(kRequest) };
  const kStart = performance.now();
  let kJob = (await json('/api/source-reception/jobs', kOptions)).job;
  while (['queued', 'running', 'cancelling'].includes(kJob.status)) {
    if (performance.now() - kStart > 240000) throw new Error('Integration test polling timed out');
    await new Promise((r) => setTimeout(r, 500));
    kJob = (await json('/api/source-reception/jobs/' + kJob.id)).job;
  }
  assert.equal(kJob.status, 'completed', kJob.message);
  const k = kJob.result, wave = k.waveforms;
  assert.equal(k.schema_version, 'source-reception/2');
  assert.equal(k.layout.xyzMm.length, count);
  assert.equal(k.layout.regionIndices.length, count);
  assert.equal(k.layout.referenceXyzMm.length, 64);
  assert.equal(k.protocol.physical_electrode_count, count);
  assert.equal(k.protocol.independent_reference_dimensions, count - 1);
  for (const trace of ['brain_uv', 'ecg_uv', 'eog_uv', 'noise_uv']) {
    assert.equal(wave.candidate[trace].length, count, trace);
    assert.equal(wave.baseline[trace].length, 64, trace);
    assert.equal(wave.candidate['reconstructed_' + trace].length, 64, trace);
  }
  const kStored = await json('/api/source-reception/lookup', kOptions);
  assert.equal(kStored.hit, true);
  assert.deepEqual(kStored.job.result, k);
  const kSaved = await json(`/api/community/records/${kJob.id}/result`);
  assert.deepEqual(kSaved.result, k);
  kStage = { record_id: kRow.id, electrode_count: count, job_id: kJob.id, result_key: kJob.key, computed_or_reused: kJob.cached ? 'reused' : 'computed',
    submit_to_result_ms: performance.now() - kStart, conditions: k.conditions };
}
// The records list names the receipt without its waveforms; its original download is the same result.
const records = await json('/api/community/records');
assert.equal(records.schema, 'browser-experiment-records/1');
const listed = records.records.find((r) => r.id === job.id);
assert.ok(listed, 'The completed experiment is a record of this browser or workspace');
assert.equal(listed.catalog.parent_id, row.id);
if (kStage) {
  const kListed = records.records.find((r) => r.id === kStage.job_id);
  assert.ok(kListed, 'The K experiment is a record of this workspace');
  assert.equal(kListed.catalog.electrode_count, kStage.electrode_count);
}
assert.ok(!JSON.stringify(records).includes('waveforms'));
const saved = await json(`/api/community/records/${job.id}/result`);
assert.deepEqual(saved.result, job.result);
assert.deepEqual(await oldJobs(), beforeJobs);
assert.deepEqual(await digests(), beforeHashes);
const unauthed = await call('/api/source-reception/jobs', {
  ...options,
  headers: { 'Content-Type': 'application/json' },
});
await unauthed.arrayBuffer();
assert.equal(unauthed.status, 403);
for (const route of [
  '/',
  '/design',
  '/library',
  '/reception?record=' + row.id + '&ar=90',
  ...(kStage ? ['/reception?record=' + kStage.record_id + '&ar=90'] : []),
]) {
  // The Python service serves its pages to the session only.
  const page = await call(route);
  await page.arrayBuffer();
  assert.equal(page.status, 200, route);
}
const report = {
  status: 'passed',
  completed_utc: new Date().toISOString(),
  host: service ? 'python' : 'node',
  layout_label: row.label,
  record_id: row.id,
  request,
  result_key: job.key,
  computed_or_reused: job.cached ? 'reused' : 'computed',
  submit_to_result_ms: elapsed,
  cache_roundtrip_ms: cacheRoundtripMs,
  old_layout_jobs_unchanged: true,
  original_data_unchanged: true,
  conditions: job.result.conditions,
  brain_amplitude_ratio: job.result.metrics.pure_brain_amplitude_ratio,
  source_xyz_mm: job.result.source.xyz_mm,
  preview_points: job.result.waveforms.time_s.length,
  result_bytes: Buffer.byteLength(JSON.stringify(job.result)),
  k_stage: kStage,
  browser_testing_performed: false,
};
const directory = join(
  root,
  'webapp/outputs/source-reception',
  new Date().toISOString().replaceAll(':', '-'),
);
await mkdir(directory, { recursive: true });
await writeFile(
  join(directory, 'integration.json'),
  JSON.stringify(report, null, 2),
);
console.log(
  JSON.stringify(
    { ...report, report_path: join(directory, 'integration.json') },
    null,
    2,
  ),
);
