import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { PARETO_OBJECTIVES, PARETO_REFERENCE, aggregateSeeds, comparisonGroup, dominates, isStandard64Reference, paretoAnalysis, paretoRanks, seedGroup,
  seedIndexOf, summaryObjectives } from '../lib/pareto.ts';
import { robustnessSummary } from '../contracts/scientific-options.mjs';
import { robustnessBlock, robustnessBlockK } from './helpers/robustness-fixture.mjs';

void test('non-dominated sorting ranks fronts and treats ties as equal', () => {
  const points = [[1, 1], [2, 0], [0, 2], [.5, .5], [1, 1], [0, 0], [.4, .4]];
  const { rank, dominatedBy } = paretoRanks(points, ['max', 'max']);
  assert.deepEqual(rank, [1, 1, 1, 2, 1, 4, 3]);
  assert.deepEqual(dominatedBy, [0, 0, 0, 2, 0, 6, 3]);
  assert.equal(dominates([1, 1], [1, 1 - 1e-13], ['max', 'max']), false, 'differences within 1e-12 are ties');
  // Minimized objectives reverse the order.
  assert.deepEqual(paretoRanks([[1, 10], [1, 5], [2, 5]], ['max', 'min']).rank, [3, 2, 1]);
});

void test('analysis excludes records missing a chosen objective and sorts the front first', () => {
  const items = [{ item: 'a', values: { field: .9, p90: 10 } }, { item: 'b', values: { field: .8, p90: 8 } },
    { item: 'c', values: { field: .7, p90: 12 } }, { item: 'd', values: { field: .95, p90: null } }];
  const analysis = paretoAnalysis(items, ['field', 'p90']);
  assert.deepEqual(analysis.rows.map(row => [row.item, row.rank]), [['a', 1], ['b', 1], ['c', 2]]);
  assert.deepEqual(analysis.excluded, ['d']);
  assert.deepEqual(paretoAnalysis(items, ['field']).rows.map(row => row.item), ['d', 'a', 'b', 'c']);
  assert.throws(() => paretoAnalysis(items, []), /目标/);
  assert.throws(() => paretoAnalysis(items, ['field', 'field']), /目标/);
});

void test('library records give their objectives and only same-condition current records are grouped', () => {
  const metrics = { field_relative: .9, sensitivity_tail: .8, localization_relative: .7, p90_mm: 11 };
  const values = summaryObjectives({ metrics, geometry: { union_area_cm2: 30 }, robustness: robustnessSummary(robustnessBlock()) });
  // The eight objectives of before keep their values and order; the electrode count is the caller's (plan 0005 slice 12).
  assert.deepEqual(Object.keys(values), ['field', 'sensitivity', 'localization', 'p90', 'area', 'dropout', 'impedance', 'replacement', 'electrode_count', 'dropout_eighth']);
  assert.deepEqual(values, { field: .9, sensitivity: .8, localization: .7, p90: 11, area: 30, dropout: .998, impedance: .997, replacement: .99,
    electrode_count: null, dropout_eighth: .997 });
  assert.equal(summaryObjectives({ metrics, geometry: null }).replacement, null);
  assert.equal(summaryObjectives({ metrics, geometry: null, robustness: robustnessSummary(robustnessBlock({ table: false })) }).replacement, null);
  const base = { status: 'completed', compatible: true, request: null };
  assert.equal(comparisonGroup({ ...base, dataset_id: 'offline_radius' }), null);
  assert.equal(comparisonGroup({ ...base, dataset_id: 'cache', compatible: false }), null);
  assert.equal(comparisonGroup({ ...base, dataset_id: 'design_evaluation', status: 'no_layout' }), null);
  assert.equal(comparisonGroup({ ...base, dataset_id: 'design_evaluation' }), comparisonGroup({ ...base, dataset_id: 'strict_area' }));
  assert.notEqual(comparisonGroup({ ...base, dataset_id: 'design_evaluation', evaluation_condition: { head_id: 'ixi002' } }), comparisonGroup({ ...base, dataset_id: 'design_evaluation' }));
});

void test('the electrode count and the eighth dropout compare layouts across K (plan 0005 slice 12)', () => {
  assert.deepEqual(PARETO_OBJECTIVES.map(o => o.id), ['field', 'sensitivity', 'localization', 'p90', 'area', 'electrode_count', 'dropout', 'dropout_eighth', 'impedance', 'replacement']);
  assert.deepEqual(PARETO_OBJECTIVES.find(o => o.id === 'electrode_count'), { id: 'electrode_count', label: '电极数', direction: 'min', unit: 'count' });
  const metrics = { field_relative: .7, sensitivity_tail: .2, localization_relative: .3, p90_mm: 20 };
  // standard/2 reads its first level, ceil(K/8) removed; standard/1 (and a block without a protocol) its 8-electrode level.
  // The fixed 4-electrode level exists only where ceil(K/8) or ceil(K/4) is 4 (K = 13-16 and 25-32), and at 64.
  const fixedFour = { 8: null, 12: null, 16: .97, 24: null, 32: .98, 48: null };
  for (const count of [8, 12, 16, 24, 32, 48]) {
    const values = summaryObjectives({ metrics, geometry: null, robustness: robustnessSummary(robustnessBlockK(count)), electrode_count: count });
    assert.equal(values.electrode_count, count);
    assert.equal(values.dropout_eighth, .98, `K=${count}`);
    assert.equal(values.dropout, fixedFour[count], `K=${count}`);
  }
  assert.equal(summaryObjectives({ metrics, geometry: null, robustness: robustnessSummary(robustnessBlockK(13)) }).dropout, .97);
  const { protocol: _protocol, ...legacy } = robustnessSummary(robustnessBlock());
  assert.equal(summaryObjectives({ metrics, geometry: null, robustness: legacy }).dropout_eighth, .997);
  assert.equal(summaryObjectives({ metrics, geometry: null }).dropout_eighth, null);
  for (const count of [Number.NaN, Infinity, undefined, null]) assert.equal(summaryObjectives({ metrics, geometry: null, electrode_count: count }).electrode_count, null);
  // A comparison across K ranks the electrode count with the score.
  const items = [{ item: 'k8', values: { field: .63, electrode_count: 8 } }, { item: 'k16', values: { field: .66, electrode_count: 16 } },
    { item: 'k16-worse', values: { field: .6, electrode_count: 16 } }, { item: 'k64', values: { field: .70, electrode_count: 64 } }];
  assert.deepEqual(paretoAnalysis(items, ['field', 'electrode_count']).rows.map(row => [row.item, row.rank]), [['k64', 1], ['k16', 1], ['k8', 1], ['k16-worse', 2]]);
});

void test('standard64 is the reference and searches of several seeds merge into one point (plan 0005 slice 12)', () => {
  assert.deepEqual(PARETO_REFERENCE, { field: 1, sensitivity: 1, localization: 1, electrode_count: 64 });
  assert.equal(isStandard64Reference({ field: 1, sensitivity: 1 - 1e-10, electrode_count: 64, localization: .9 }), true);
  assert.equal(isStandard64Reference({ field: 1, sensitivity: 1 - 1e-8, electrode_count: 64 }), false);
  assert.equal(isStandard64Reference({ field: 1, sensitivity: 1, electrode_count: 32 }), false);
  assert.equal(isStandard64Reference({ field: 1, sensitivity: null, electrode_count: 64 }), false);
  const request = { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'], electrode_count: 8 };
  const seeded = seed => ({ dataset_id: 'cache', request: seed ? { ...request, seed_index: seed } : request });
  assert.equal(seedGroup(seeded(2)), JSON.stringify(request));
  assert.equal(seedGroup(seeded(0)), seedGroup(seeded(2)));
  assert.equal(seedGroup({ dataset_id: 'design_evaluation', request: null }), null);
  assert.equal(seedGroup({ dataset_id: 'cache', request: null }), null);
  assert.deepEqual([0, 1, 9].map(seed => seedIndexOf(seeded(seed))), [0, 1, 9]);
  assert.deepEqual([10, -1, 1.5, '1', null].map(seed => seedIndexOf({ request: { seed_index: seed } })), [0, 0, 0, 0, 0]);
  const entry = (item, seed, field, group = 'g') => ({ item, seed, group, values: { field, sensitivity: .2, electrode_count: 8 } });
  const merged = aggregateSeeds([entry('s2', 2, .3), entry('alone', 0, .9, null), entry('s0', 0, .1), entry('again', 2, .5), entry('s1', 1, .2),
    entry('other', 0, .4, 'h'), entry('gap', 3, null)]);
  assert.deepEqual(merged.map(point => point.items), [['s0', 's1', 's2', 'gap'], ['alone'], ['again'], ['other']]);
  assert.deepEqual(merged.map(point => point.seeds), [[0, 1, 2, 3], [0], [2], [0]]);
  assert.deepEqual(merged[0].values.field, null, 'a member without the value leaves the mean out');
  assert.equal(merged[0].ranges.field, undefined);
  assert.deepEqual(merged[0].ranges.sensitivity, [.2, .2]);
  assert.equal(merged[1].values.field, .9);
  assert.deepEqual(merged[1].ranges.field, [.9, .9]);
  const [three] = aggregateSeeds([entry('b', 2, .3), entry('a', 0, .1), entry('c', 1, .2)]);
  assert.equal(three.values.field, (.1 + .2 + .3) / 3, 'summed in seed order');
  assert.deepEqual(three.ranges.field, [.1, .3]);
  assert.deepEqual(Object.keys(three.values), PARETO_OBJECTIVES.map(o => o.id));
  const analysis = paretoAnalysis(aggregateSeeds([entry('a', 0, .1), entry('b', 1, .3), entry('c', 0, .25, 'h')]).map(point => ({ item: point, values: point.values })), ['field']);
  assert.deepEqual(analysis.rows.map(row => [row.item.items, row.values[0]]), [[['c'], .25], [['a', 'b'], .2]]);
});

void test('the pareto command ranks result files of one condition', () => {
  const directory = mkdtempSync(join(tmpdir(), 'eeg-pareto-'));
  try {
    const cli = fileURLToPath(new URL('./eeglayoutlab.mjs', import.meta.url));
    const run = (...args) => spawnSync(process.execPath, [cli, ...args], { encoding: 'utf8' });
    const design = name => ({ schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name, xyz_mm: [], region_indices: [] });
    const evaluation = (name, field, localization, extra = {}) => ({ schema: 'eeglayoutlab-cli-run/1', service: 'design-evaluation',
      request: { action: 'evaluate', design: design(name), radius_mm: 6, seed: 42, ...extra },
      result: { nominal: { field_relative: field, sensitivity_tail: .8, localization_relative: localization, p90_mm: 10 } } });
    const files = Object.entries({ a: evaluation('a', .9, .5), b: evaluation('b', .8, .7), c: evaluation('c', .7, .4),
      search: { schema: 'eeglayoutlab-cli-run/1', service: 'radius-search', request: { region_count: 2, radius_mm: 30, mode: 'whole_surface' },
        result: { status: 'completed', metrics: { field_relative: .95, sensitivity_tail: .5, localization_relative: .6, p90_mm: 9 }, geometry: { union_area_cm2: 40 } } },
      spatial: evaluation('s', .99, .99, { noise_model: { kind: 'spatial', rho: .5, length_mm: 20 } }) })
      .map(([name, value]) => { const path = join(directory, name + '.json'); writeFileSync(path, JSON.stringify(value)); return path; });
    const out = join(directory, 'pareto.json');
    const ranked = run('pareto', ...files.slice(0, 4), '--objectives', 'field,localization', '--out', out);
    assert.equal(ranked.status, 0, ranked.stderr);
    const report = JSON.parse(readFileSync(out, 'utf8'));
    assert.equal(report.schema, 'eeglayoutlab-cli-pareto/1');
    assert.deepEqual(report.rows.map(row => [row.name, row.rank]), [['search 2 regions, 30 mm, whole_surface', 1], ['b', 1], ['a', 2], ['c', 3]]);
    assert.equal(run('pareto', ...files.slice(0, 4), '--objectives', 'field,area', '--out', out).status, 0);
    assert.deepEqual(JSON.parse(readFileSync(out, 'utf8')).excluded.map(item => item.missing), [['area'], ['area'], ['area']]);
    assert.match(run('pareto', files[0], files[4], '--out', out).stderr, /one condition/);
    assert.match(run('pareto', files[0], files[1], '--objectives', 'speed', '--out', out).stderr, /unknown objective/);
    assert.match(run('pareto', files[0], '--out', out).stderr, /at least two/);
  } finally { rmSync(directory, { recursive: true, force: true }); }
});
