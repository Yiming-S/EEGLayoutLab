import test from 'node:test';
import assert from 'node:assert/strict';
import {
  combinedTrace,
  sourceKey,
  sourcePass,
  sourceExperimentLink,
  sourceBackLink,
} from '../lib/source-reception.ts';

const req = {
  record_id: 'a'.repeat(64),
  brain_region: 'frontal',
  waveform: 'burst',
  artifact_scale: 1,
  seed: 2026,
};
const layout = {
  xyzMm: Array.from({ length: 64 }, (_, i) => [i * 5, 0, 0]),
  referenceXyzMm: Array.from({ length: 64 }, (_, i) => [i * 5, 1, 0]),
  regionIndices: Array.from({ length: 64 }, (_, i) => i % 2),
};
function result() {
  const a = Array.from({ length: 64 }, () => Array(400).fill(1));
  const traces = Object.fromEntries(
    [
      'brain_uv',
      'ecg_uv',
      'eog_uv',
      'noise_uv',
      'reconstructed_brain_uv',
      'reconstructed_ecg_uv',
      'reconstructed_eog_uv',
      'reconstructed_noise_uv',
    ].map((k) => [k, a]),
  );
  const score = (condition, artifact_scale) => ({
    condition,
    artifact_scale,
    baseline: { nmse: 0.1, explained_energy: 0.9, brain_artifact_ratio_db: 10 },
    candidate: { nmse: 0.2, explained_energy: 0.8, brain_artifact_ratio_db: 5 },
    field_retention: 0.8 / 0.9,
  });
  return {
    schema_version: 'source-reception/1',
    status: 'completed',
    request: req,
    layout,
    source: { xyz_mm: [[1, 2, 3]] },
    waveforms: {
      time_s: Array.from({ length: 400 }, (_, i) => i / 50),
      baseline: traces,
      candidate: traces,
    },
    conditions: ['clean', 'ecg', 'eog', 'mixed'].map((c) =>
      score(c, c === 'clean' ? 0 : 1),
    ),
    strength_curve: [
      score('clean', 0),
      ...['ecg', 'eog', 'mixed'].flatMap((c) =>
        [0, 0.5, 1, 2, 4].map((s) => score(c, s)),
      ),
    ],
  };
}

void test('waveform composition keeps brain, artifacts and electronic noise separate; AR is display-only', () => {
  const c = result().waveforms.baseline;
  assert.deepEqual(combinedTrace(c, 0, 'clean')[0], {
    brain: 1,
    artifact: 0,
    mixed: 2,
  });
  assert.deepEqual(combinedTrace(c, 0, 'mixed')[0], {
    brain: 1,
    artifact: 2,
    mixed: 4,
  });
  assert.deepEqual(combinedTrace(c, 0, 'ecg', true)[0], {
    brain: 1,
    artifact: 1,
    mixed: 3,
  });
  assert.equal(sourcePass(-0.1, 90), 'fail');
  assert.equal(sourcePass(null, 90), 'undefined');
  assert.equal(sourcePass(0.9, 90), 'pass');
  assert.equal(sourceKey({ ...req, ar: 20 }), sourceKey(req));
  const back = '/design?draft=1&r=2&radius=35&mode=preset&masks=AL,AR&ar=50';
  const u = new URL(
    sourceExperimentLink(req.record_id, 50, back),
    'http://localhost',
  );
  assert.equal(u.searchParams.get('returnTo'), back);
  assert.equal(u.searchParams.get('ar'), '50');
  const returned = new URL(sourceBackLink(back, 30), 'http://localhost');
  assert.equal(returned.searchParams.get('ar'), '30'); assert.equal(returned.searchParams.get('masks'), 'AL,AR');
});


