import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { SOURCE_REGIONS, SOURCE_ROI_DEFINITION } from '../lib/source-regions.ts';
import { sourceKey } from '../lib/source-reception.ts';
import { NotRecorded, canonicalRequest, recordedNormalizer } from './helpers/recorded-normalizers.mjs';

// What the Node host's reception normalizer answered, from the recording of it; the service's is held to the same.
const reception = recordedNormalizer('source-reception');
const common = { record_id:'a'.repeat(64), waveform:'burst', artifact_scale:1, seed:2026 };
await test('atlas version separates every regional combination from legacy cache identity', () => {
  let subsets = 0;
  for (let mask = 1; mask < 64; mask++) {
    const brain_regions = SOURCE_REGIONS.filter((_,i) => mask & (1 << i)).map(r => r.id);
    const old = {...common, mode:'cross_region', brain_regions};
    // The recording holds a subset with the atlas definition sent reversed, or in order, or not at all.
    let request;
    for (const sent of [[...brain_regions].reverse(), brain_regions]) {
      try { request = canonicalRequest(reception, {...old, brain_regions:sent, region_definition:SOURCE_ROI_DEFINITION}); break; }
      catch (error) { if (!(error instanceof NotRecorded)) throw error; }
    }
    if (!request) continue;
    subsets += 1;
    assert.deepEqual(request.brain_regions, brain_regions);
    assert.equal(sourceKey(request), JSON.stringify(request));
    assert.notEqual(sourceKey(request), sourceKey(old));
  }
  assert.equal(subsets, 53);  // of the 63: the subsets the recording holds with the atlas definition
  for (const mode of ['single_source','multi_source']) {
    const old = {...common, mode, ...(mode === 'single_source' ? {source_index:0} : {brain_region:'frontal'})};
    const request = canonicalRequest(reception, {...old, region_definition:SOURCE_ROI_DEFINITION});
    assert.equal(sourceKey(request), JSON.stringify(request));
    assert.notEqual(sourceKey(request), sourceKey(old));
    assert.equal(reception({...request, region_definition:'unverified'}).accepted, false);
  }
});


await test('atlas assets contain no local user paths; research ROI merges are disjoint by hemisphere', () => {
  const bytes = readFileSync(new URL('../public/models/ernie/source-roi.json', import.meta.url),'utf8');
  assert.doesNotMatch(bytes, /\/Users\/|\/private\/tmp\//);
  const atlas = JSON.parse(bytes), claimed = new Set();
  for (const group of atlas.definition.groups) for (const h of group.hemispheres) for (const label of group.parcels) {
    const key = `${h}:${label}`;
    assert.ok(!claimed.has(key), key); claimed.add(key);
  }
  assert.equal(atlas.generation_sources.length,256);
  assert.equal(atlas.dictionary_roi_indices.length,4096);
});
