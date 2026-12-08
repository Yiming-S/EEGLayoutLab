import test from 'node:test';
import assert from 'node:assert/strict';
import mapping from '../public/data/ernie-mni-mapping.json' with { type: 'json' };
import {
  geometryComparisonGroup,
  rankLayoutGeometry,
} from '../lib/layout-geometry-ranking.ts';

const target = mapping.golden.standard64.xyz_mm;
const record = (
  id,
  {
    count = 16,
    field = 0.7,
    points = target.filter((_, index) => index % 4 === 0),
    ...overrides
  } = {},
) => ({
  id,
  dataset_id: 'design_evaluation',
  label: id,
  region_count: 1,
  mode: 'imported_coordinates',
  status: 'completed',
  compatible: true,
  request: null,
  electrode_count: count,
  spacing_mm: 4,
  metrics: { field_relative: field },
  geometry: null,
  layout: {
    id,
    xyzMm: points.map((point) => [...point]),
    regionIndices: points.map(() => 0),
    referenceXyzMm: target,
  },
  provenance: {},
  ...overrides,
});
const ids = (rows) => rows.map((row) => row.record.id);
const analyze = (records) =>
  rankLayoutGeometry(records, {
    groupKey: geometryComparisonGroup(record('scope')),
  });
const translate = (points, offset) =>
  points.map((point) => point.map((value, axis) => value + offset[axis]));

void test('the target is the existing 64-point scientific bank reference, and distance is mean nearest Euclidean mm', () => {
  assert.equal(target.length, 64);
  assert.equal(
    mapping.golden.standard64.source,
    'forward bank reference_xyz_mm in BioSemi64 order',
  );
  const points = target.filter((_, index) => index % 4 === 0),
    item = record('native', { points });
  const expected =
    target
      .map((t) =>
        Math.sqrt(
          Math.min(
            ...points.map((p) =>
              t.reduce((sum, value, axis) => sum + (value - p[axis]) ** 2, 0),
            ),
          ),
        ),
      )
      .reduce((sum, distance) => sum + distance, 0) / 64;
  const result = analyze([item]);
  assert.ok(Math.abs(result.rows[0].geometryDistanceMm - expected) < 1e-12);
  assert.ok(result.rows[0].geometryDistanceMm > 0);
  // The per-record display/reference array is deliberately irrelevant to the fixed target.
  item.layout.referenceXyzMm = Array.from({ length: 64 }, () => [0, 0, 0]);
  assert.equal(
    analyze([item]).rows[0].geometryDistanceMm,
    result.rows[0].geometryDistanceMm,
  );
});

void test('field and geometry sort the same pool in opposite metric directions without mutating input', () => {
  const near = record('near', { field: 0.6 }),
    far = record('far', {
      field: 0.9,
      points: translate(near.layout.xyzMm, [200, 0, 0]),
    });
  const input = [near, far],
    before = structuredClone(input),
    result = analyze(input);
  assert.deepEqual(ids(result.rows), ['far', 'near']);
  assert.deepEqual(ids(result.geometryRows), ['near', 'far']);
  assert.deepEqual(
    result.rows.map((row) => [row.fieldRank, row.geometryRank]),
    [
      [1, 2],
      [2, 1],
    ],
  );
  assert.deepEqual(input, before);
  assert.deepEqual(result.excluded, []);
  assert.strictEqual(result.rows[0].record, far);
});

void test('the selected model version limits both rankings within one summary group', () => {
  const provenance = { bank_sha256: 'bank', code_sha256: 'evaluation-code' };
  const anchor = record('anchor', { provenance });
  const other = record('other', { points: translate(anchor.layout.xyzMm, [2, 0, 0]), provenance });
  const different = record('different', { points: translate(anchor.layout.xyzMm, [4, 0, 0]),
    provenance: { ...provenance, code_sha256: 'older-code' } });
  const ranking = rankLayoutGeometry([anchor, other, different], { groupKey: geometryComparisonGroup(anchor), anchor });
  assert.equal(geometryComparisonGroup(different), geometryComparisonGroup(anchor));
  assert.deepEqual(ids(ranking.rows).sort(), ['anchor', 'other']);
  assert.deepEqual(ids(ranking.geometryRows).sort(), ['anchor', 'other']);
  assert.deepEqual(ranking.excluded, [{ id: different.id, reason: 'different_evaluation' }]);
});

void test('groups fix condition, count, dataset and design constraints, while area experiments may vary region count', () => {
  const base = record('base'),
    key = geometryComparisonGroup(base);
  for (const change of [
    { electrode_count: 8 },
    { spacing_mm: 6 },
    {
      evaluation_condition: {
        noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 },
      },
    },
    { evaluation_condition: { conductivity_scenario: 'skull_x2' } },
    {
      evaluation_condition: {
        data_prior: { region_gain: [1, 2], rho: 0, length_mm: 0 },
      },
    },
  ])
    assert.notEqual(geometryComparisonGroup({ ...base, ...change }), key);
  assert.notEqual(
    geometryComparisonGroup({
      ...base,
      evaluation_condition: { head_id: 'ernie_xh' },
    }),
    key,
  );
  assert.equal(
    geometryComparisonGroup({
      ...base,
      evaluation_condition: { head_id: 'ixi002' },
    }),
    null,
  );
  const area = {
    ...base,
    dataset_id: 'strict_area',
    electrode_count: 64,
    mode: 'whole_scalp_free',
    area_cap_cm2: 120,
    compatible: false,
  };
  assert.equal(
    geometryComparisonGroup(area),
    geometryComparisonGroup({ ...area, region_count: 4 }),
  );
  for (const change of [
    { area_cap_cm2: 60 },
    { mode: 'low_hair_free' },
    { spacing_mm: 6 },
  ])
    assert.notEqual(
      geometryComparisonGroup({ ...area, ...change }),
      geometryComparisonGroup(area),
    );
  const search = {
    ...base,
    dataset_id: 'cache',
    region_count: 2,
    request: {
      mode: 'preset',
      radius_mm: 40,
      region_count: 2,
      mask_codes: ['AL', 'AR'],
      electrode_count: 16,
    },
  };
  assert.equal(
    geometryComparisonGroup(search),
    geometryComparisonGroup({
      ...search,
      request: { ...search.request, mask_codes: ['AR', 'AL'], seed_index: 3 },
    }),
  );
  for (const request of [
    { radius_mm: 50 },
    { mask_codes: ['FL', 'FR'] },
    { mode: 'whole_surface' },
    { allocation_mode: 'adaptive' },
  ])
    assert.notEqual(
      geometryComparisonGroup({
        ...search,
        request: { ...search.request, ...request },
      }),
      geometryComparisonGroup(search),
    );
  assert.notEqual(
    geometryComparisonGroup({
      ...search,
      region_count: 1,
      request: { ...search.request, region_count: 1 },
    }),
    geometryComparisonGroup(search),
  );
  assert.notEqual(
    geometryComparisonGroup({
      ...search,
      spacing_mm: 6,
      request: { ...search.request, min_spacing_mm: 6 },
    }),
    geometryComparisonGroup(search),
  );
  assert.equal(geometryComparisonGroup({ ...search, compatible: false }), null);
});

void test('missing, malformed and incomparable candidates are excluded from both rankings with displayable reasons', () => {
  const invalid = record('invalid');
  invalid.layout.xyzMm[0][1] = NaN;
  const repeated = record('repeated');
  repeated.layout.xyzMm[1] = [...repeated.layout.xyzMm[0]];
  const wrongCount = record('wrong-count', { count: 8 });
  const records = [
    record('valid'),
    record('missing-geometry', { layout: null }),
    invalid,
    repeated,
    wrongCount,
    record('missing-score', { metrics: null }),
    record('nonfinite-score', { field: Infinity }),
    record('negative-score', { field: -1 }),
    record('different-spacing', { spacing_mm: 6 }),
    record('historical', { dataset_id: 'historical_area' }),
    record('other-head', { evaluation_condition: { head_id: 'ixi002' } }),
    record('unfinished', { status: 'no_layout' }),
    record('invalid-group', { spacing_mm: NaN }),
  ];
  const result = analyze(records);
  assert.deepEqual(ids(result.rows), ['valid']);
  assert.deepEqual(ids(result.geometryRows), ['valid']);
  assert.deepEqual(
    Object.fromEntries(result.excluded.map((row) => [row.id, row.reason])),
    {
      'different-spacing': 'different_group',
      historical: 'unsupported_protocol',
      invalid: 'invalid_coordinates',
      'invalid-group': 'invalid_group',
      'missing-geometry': 'missing_coordinates',
      'missing-score': 'missing_field_score',
      'negative-score': 'invalid_field_score',
      'nonfinite-score': 'invalid_field_score',
      'other-head': 'unsupported_head',
      repeated: 'invalid_coordinates',
      unfinished: 'not_completed',
      'wrong-count': 'electrode_count_mismatch',
    },
  );
  assert.equal(
    Object.values(result.exclusionCounts).reduce(
      (sum, count) => sum + count,
      0,
    ),
    records.length - 1,
  );
  assert.equal(result.exclusionCounts.invalid_coordinates, 2);
  const detailed = record('detail');
  delete detailed.electrode_count;
  assert.deepEqual(
    ids(analyze([detailed]).rows),
    ['detail'],
    'detail responses need not repeat list-only channel count',
  );
  assert.deepEqual(analyze([]), {
    rows: [],
    geometryRows: [],
    excluded: [],
    exclusionCounts: {},
  });
});

void test('coordinate validation rejects nonnumeric, out-of-frame, incomplete and undersized layouts', () => {
  const textCoordinate = record('text-coordinate');
  textCoordinate.layout.xyzMm[0][0] = '1';
  const outside = record('outside');
  outside.layout.xyzMm[0][0] = 501;
  const incomplete = record('incomplete');
  incomplete.layout.xyzMm[0] = [1, 2];
  const missingRegions = record('missing-regions');
  delete missingRegions.layout.regionIndices;
  const tooSmall = record('too-small', {
    count: 7,
    points: target.slice(0, 7),
  });
  const result = analyze([
    textCoordinate,
    outside,
    incomplete,
    missingRegions,
    tooSmall,
  ]);
  assert.equal(result.rows.length, 0);
  assert.equal(result.geometryRows.length, 0);
  assert.equal(result.exclusionCounts.invalid_coordinates, 5);
  for (const count of [NaN, Infinity, 7, 65, 16.5, '16'])
    assert.equal(geometryComparisonGroup(record('bad-count', { count })), null);
});

void test('coordinate duplicates keep the first record ID independently of scores, order and region assignment', () => {
  const high = record('high', { field: 0.9 }),
    tie = record('z-tie', {
      field: 0.9,
      points: [...high.layout.xyzMm].reverse(),
    });
  const low = record('a-low', {
    field: 0.5,
    points: [...high.layout.xyzMm].reverse(),
    region_count: 2,
  });
  low.layout.regionIndices = low.layout.xyzMm.map((_, index) => index % 2);
  const result = analyze([low, tie, high]);
  assert.deepEqual(ids(result.rows), ['a-low']);
  assert.deepEqual(result.excluded, [
    { id: 'high', reason: 'duplicate_coordinates', keptId: 'a-low' },
    { id: 'z-tie', reason: 'duplicate_coordinates', keptId: 'a-low' },
  ]);
  assert.deepEqual(analyze([high, tie, low]), result);
  const repeatedId = analyze([
    record('same-id'),
    record('same-id', { field: 0.8 }),
  ]);
  assert.equal(repeatedId.rows.length, 0);
  assert.equal(repeatedId.exclusionCounts.duplicate_record_id, 2);
  // An empty or non-string ID cannot name a row; it is listed under '' (core/geometry_ranking.py does the same).
  const sixteen = target.filter((_, index) => index % 4 === 0);
  const unusableIds = analyze([
    record(''),
    record(7, { points: translate(sixteen, [5, 0, 0]) }),
    record('7', { points: translate(sixteen, [0, 5, 0]) }),
  ]);
  assert.deepEqual(ids(unusableIds.rows), ['7']);
  assert.deepEqual(unusableIds.excluded, [
    { id: '', reason: 'invalid_record_id' },
    { id: '', reason: 'invalid_record_id' },
  ]);
});

void test('canonical standard64 coordinates are reference-only even with non-unit scores; scores near one do not identify references', () => {
  const reference = record('reference', {
    count: 64,
    points: [...target].reverse(),
    field: 0.8,
  });
  const candidate = record('candidate', {
    count: 64,
    points: translate(target, [0.001, 0, 0]),
    field: 1,
  });
  const result = rankLayoutGeometry([reference, candidate], {
    groupKey: geometryComparisonGroup(candidate),
  });
  assert.deepEqual(ids(result.rows), ['candidate']);
  assert.deepEqual(result.excluded, [
    { id: 'reference', reason: 'standard64_reference' },
  ]);
});

void test('exact score ties use ID; top-1 and top-10 are deterministic slices of one eligible pool', () => {
  const records = Array.from({ length: 12 }, (_, index) =>
    record(`id-${String(index).padStart(2, '0')}`, {
      field: 0.7,
      points: translate(
        target.filter((_, point) => point % 4 === 0),
        [index, 0, 0],
      ),
    }),
  );
  const forward = analyze(records),
    reverse = analyze([...records].reverse());
  assert.deepEqual(
    ids(forward.rows),
    records.map((row) => row.id),
  );
  assert.deepEqual(ids(forward.rows), ids(reverse.rows));
  assert.deepEqual(ids(forward.geometryRows), ids(reverse.geometryRows));
  for (const size of [1, 10]) {
    assert.equal(forward.rows.slice(0, size).length, size);
    assert.equal(forward.geometryRows.slice(0, size).length, size);
    assert.deepEqual(
      ids(forward.rows.slice(0, size)),
      ids(reverse.rows.slice(0, size)),
    );
  }
});

void test('exact geometry ties use ID independently of field score', () => {
  // Every target is closest to the common origin; other electrodes differ but are farther away.
  const points = (sign) => [
    [0, 0, 0],
    ...Array.from({ length: 15 }, (_, index) => [
      sign * (400 + index),
      sign * 400,
      sign * 400,
    ]),
  ];
  const first = record('a', { field: 0.5, points: points(1) }),
    last = record('z', { field: 0.9, points: points(-1) });
  const result = analyze([last, first]);
  assert.deepEqual(ids(result.rows), ['z', 'a']);
  assert.equal(
    result.rows[0].geometryDistanceMm,
    result.rows[1].geometryDistanceMm,
  );
  assert.deepEqual(ids(result.geometryRows), ['a', 'z']);
  assert.deepEqual(ids(analyze([first, last]).geometryRows), ['a', 'z']);
});
