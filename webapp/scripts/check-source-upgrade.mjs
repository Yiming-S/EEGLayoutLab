import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { stripTypeScriptTypes } from 'node:module';
import { sourceKey } from '../lib/source-reception.ts';
import { canonicalRequest, recordedNormalizer } from './helpers/recorded-normalizers.mjs';
const fieldSource = stripTypeScriptTypes(
  await readFile(new URL('../lib/source-field.ts', import.meta.url), 'utf8'),
).replace(
  "'./source-reception'",
  JSON.stringify(new URL('../lib/source-reception.ts', import.meta.url).href),
);
const { fieldFrames } = await import(
  'data:text/javascript;base64,' + Buffer.from(fieldSource).toString('base64')
);
void test('field display uses both complete previews for a common scale, and common-target residuals', () => {
  const components = (brain, recon) =>
    Object.fromEntries(
      [
        'brain_uv',
        'ecg_uv',
        'eog_uv',
        'noise_uv',
        'reconstructed_brain_uv',
        'reconstructed_ecg_uv',
        'reconstructed_eog_uv',
        'reconstructed_noise_uv',
      ].map((k) => [
        k,
        Array.from({ length: 64 }, () =>
          Array(400).fill(
            k === 'brain_uv'
              ? brain
              : k === 'reconstructed_brain_uv'
                ? recon
                : 0,
          ),
        ),
      ]),
    );
  const result = {
    waveforms: { baseline: components(2, 1), candidate: components(-4, 3) },
  };
  result.waveforms.candidate.brain_uv[63][399] = 9;
  const brain = fieldFrames(result, 'clean', 'brain');
  assert.equal(brain.limit, 9);
  assert.equal(brain.sides[1][0][0], -4);
  assert.equal(brain.target, false);
  const residual = fieldFrames(result, 'clean', 'residual');
  assert.equal(residual.target, true);
  assert.equal(residual.sides[0][0][0], -1);
  assert.equal(residual.sides[1][0][0], 1);
  assert.equal(result.waveforms.candidate.brain_uv[63][399], 9);
});

// What the Node host's reception normalizer answered, from the recording of it; the service's is held to the same.
const reception = recordedNormalizer('source-reception');
const request = {
  record_id: 'a'.repeat(64),
  mode: 'single_source',
  source_index: 2,
  waveform: 'burst',
  artifact_scale: 1,
  seed: 2026,
};
void test('v2 identities separate source modes, preserve v1 keys and exclude AR', () => {
  const r = canonicalRequest(reception, request);
  assert.equal(sourceKey(r), JSON.stringify(r));
  for (const x of [
    { ...request, ar: 90 },
    { ...request, source_index: 256 },
    { ...request, source_index: -1 },
    { ...request, brain_region: 'frontal' },
    { ...request, mode: 'other' },
  ])
    assert.equal(reception(x).accepted, false);
  const v1 = {
    record_id: request.record_id,
    brain_region: 'frontal',
    waveform: 'burst',
    artifact_scale: 1,
    seed: 2026,
  };
  assert.deepEqual(canonicalRequest(reception, v1), v1);
  assert.equal(sourceKey(v1), JSON.stringify(v1));
  assert.notEqual(sourceKey(r), sourceKey({ ...r, source_index: 3 }));
});
