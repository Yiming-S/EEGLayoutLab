import test from 'node:test';
import assert from 'node:assert/strict';
import { FIELD_RESOLUTION, LOCALIZATION_RESOLUTION, scoreGap } from '../lib/score-resolution.ts';

void test('a score gap is equal, unresolved below the resolution, or a signed difference of B from A', () => {
  assert.equal(FIELD_RESOLUTION, 0.01);
  assert.equal(LOCALIZATION_RESOLUTION, 0.03);
  assert.deepEqual(scoreGap(0.5622, 0.5622, FIELD_RESOLUTION), { state: 'same', points: 0 });
  // Below 0.005 points the two scores print alike.
  assert.equal(scoreGap(0.5622, 0.56224, FIELD_RESOLUTION).state, 'same');
  assert.equal(scoreGap(0.5622, 0.5662, FIELD_RESOLUTION).state, 'unresolved');
  assert.equal(scoreGap(0.5662, 0.5622, FIELD_RESOLUTION).state, 'unresolved');
  assert.ok(Math.abs(scoreGap(0.5662, 0.5622, FIELD_RESOLUTION).points + 0.4) < 1e-9);
  assert.equal(scoreGap(0.5, 0.52, FIELD_RESOLUTION).state, 'higher');
  assert.equal(scoreGap(0.52, 0.5, FIELD_RESOLUTION).state, 'lower');
  // The same gap can be resolved for the field score and unresolved for localization.
  assert.equal(scoreGap(0.2, 0.22, FIELD_RESOLUTION).state, 'higher');
  assert.equal(scoreGap(0.2, 0.22, LOCALIZATION_RESOLUTION).state, 'unresolved');
  assert.equal(scoreGap(0.2, 0.24, LOCALIZATION_RESOLUTION).state, 'higher');
  // Scores above 1 and negative scores are read as they are.
  assert.equal(scoreGap(1.02, 1.005, FIELD_RESOLUTION).state, 'lower');
  assert.equal(scoreGap(-0.01, 0.02, FIELD_RESOLUTION).state, 'higher');
  for (const missing of [null, undefined, NaN, Infinity, '0.5']) {
    assert.equal(scoreGap(missing, 0.5, FIELD_RESOLUTION), null);
    assert.equal(scoreGap(0.5, missing, FIELD_RESOLUTION), null);
  }
});
