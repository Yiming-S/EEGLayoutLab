// The interface's half of the cross-region contract: the key the browser builds for a reception request is the
// canonical request of the service. What the Node host's normalizer answered is read from the recording of it
// (helpers/recorded-normalizers.mjs); the host's own half of these tests left the repository with it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { sourceKey, BRAIN_REGIONS } from '../lib/source-reception.ts';
import { canonicalRequest, recordedNormalizer, recordedOptions } from './helpers/recorded-normalizers.mjs';

const reception = recordedNormalizer('source-reception');
const SOURCE_REGIONS = recordedOptions('source-reception').source_regions;
const common = { record_id: 'a'.repeat(64), waveform: 'burst', artifact_scale: 1, seed: 2026 };
const cross = (brain_regions) => ({ ...common, mode: 'cross_region', brain_regions });

await test('all 63 nonempty subsets canonicalize identically in UI and server', () => {
  assert.equal(SOURCE_REGIONS.length, 6);
  assert.deepEqual(BRAIN_REGIONS.map(([id]) => id), SOURCE_REGIONS);
  for (let mask = 1; mask < 64; mask++) {
    const canonical = SOURCE_REGIONS.filter((_, i) => mask & (1 << i));
    const reverse = [...canonical].reverse();
    const request = canonicalRequest(reception, cross(reverse));
    assert.deepEqual(request.brain_regions, canonical);
    assert.equal(sourceKey(cross(reverse)), sourceKey(cross(canonical)));
    assert.equal(sourceKey(request), JSON.stringify(request));
    assert.equal(sourceKey(cross(reverse)), JSON.stringify(request));
    assert.ok(!Object.hasOwn(request, 'brain_region'));
    assert.ok(!Object.hasOwn(request, 'source_index'));
  }
});

await test('legacy request keys survive and new mode, selected set, and physical conditions remain distinct', () => {
  const v1 = { record_id: common.record_id, brain_region: 'frontal', waveform: 'burst', artifact_scale: 1, seed: 2026 };
  assert.deepEqual(canonicalRequest(reception, v1), v1);
  assert.equal(sourceKey(v1), JSON.stringify(v1));
  const single = canonicalRequest(reception, { ...common, mode: 'single_source', source_index: 0 });
  const multi = canonicalRequest(reception, { ...common, mode: 'multi_source', brain_region: 'frontal' });
  assert.equal(sourceKey(single), JSON.stringify(single));
  assert.equal(sourceKey(multi), JSON.stringify(multi));
  const base = cross(['frontal']);
  for (const other of [v1, single, multi, cross(['central']), cross(['frontal', 'central']),
    { ...base, seed: 2027 }, { ...base, waveform: 'rhythm' }, { ...base, artifact_scale: 2 }]) {
    assert.notEqual(sourceKey(base), sourceKey(other));
  }
});
