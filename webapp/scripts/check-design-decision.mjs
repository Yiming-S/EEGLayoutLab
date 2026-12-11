import test from 'node:test';
import assert from 'node:assert/strict';
import {
  comparisonNotes,
  scoreComparisonIssues,
  parseDesign,
  designCSV,
  qualification,
  decisionMarkdown,
  validateDesign,
  decisionHref,
  parseDecisionThresholds,
  jointDecisionThresholds,
  decisionCriteriaSummary,
  exportRecordCoordinates,
  tryExportDesign,
  recordElectrodeCount,
  defaultElectrodeNames,
  nearestCapLabels,
  designSubmission,
} from '../lib/design-decision.ts';
import { ERNIE_MNI_MAPPING } from '../lib/ernie-mni.ts';
import { assessment } from '../lib/lab-workflow.ts';
const design = {
  schema: 'eeg-electrode-design/1',
  coordinate_system: 'ernie_native_mm',
  unit: 'mm',
  name: 'test',
  xyz_mm: Array.from({ length: 64 }, (_, i) => [
    (i % 8) * 6,
    Math.floor(i / 8) * 6,
    0,
  ]),
  region_indices: Array.from({ length: 64 }, (_, i) => Number(i >= 32)),
};

void test('coordinate round trip preserves all coordinates, order, frame and labels', () => {
  assert.deepEqual(parseDesign(JSON.stringify(design)), design);
  assert.deepEqual(parseDesign(designCSV(design), 'test'), { ...design, electrode_names: Array.from({ length: 64 }, (_, i) => `E${i + 1}`) });
});

void test('method round trip preserves all independent decision thresholds and both records', () => {
  const t = { mode: 'custom', field: 68, sensitivity: 30, localization: null, p90_mm: 20 };
  const href = decisionHref(['a', 'b'], t),
    q = new URL(href, 'http://localhost').searchParams;
  assert.deepEqual(parseDecisionThresholds(q), t);
  assert.equal(q.get('a'), 'a');
  assert.equal(q.get('b'), 'b');
  assert.deepEqual(
    parseDecisionThresholds(new URLSearchParams('ar=0&sensitivity=NaN&p90=-1')),
    { mode: 'custom', field: 90, sensitivity: null, localization: null, p90_mm: null },
  );
});

void test('plain comparison links use the same three-metric decision as the overview', () => {
  const record = { metrics: { field_relative: 0.9231, sensitivity_tail: 0.4666, localization_relative: 0.7405, p90_mm: 20 } };
  const thresholds = parseDecisionThresholds(new URLSearchParams('ar=90'));
  assert.deepEqual(thresholds, jointDecisionThresholds(90));
  assert.equal(assessment(record.metrics, 90).state, 'fail');
  assert.equal(qualification(record, thresholds).state, 'fail');
  assert.equal(qualification(record, thresholds).failed.length, 2);
  assert.equal(qualification(record, { ...thresholds, sensitivity: null, localization: null }).failed.length, 2);
  assert.match(decisionCriteriaSummary(thresholds), /τ = 90%/);
  assert.deepEqual(parseDecisionThresholds(new URL(decisionHref(['a'], thresholds), 'http://localhost').searchParams), thresholds);
  assert.deepEqual(parseDecisionThresholds(new URLSearchParams('ar=1')), jointDecisionThresholds(90));
  assert.equal(parseDecisionThresholds(new URLSearchParams('ar=1&thresholdMode=custom')).field, 1);
});

void test('custom reconstruction-only requirements and legacy independent limits survive reload', () => {
  const thresholds = { mode: 'custom', field: 90, sensitivity: null, localization: null, p90_mm: null };
  const q = new URL(decisionHref(['a'], thresholds), 'http://localhost').searchParams;
  assert.deepEqual(parseDecisionThresholds(q), thresholds);
  assert.match(decisionCriteriaSummary(thresholds), /^仅对照场重建/);
  assert.equal(qualification({ metrics: { field_relative: 0.95, sensitivity_tail: 0.1, localization_relative: 0.2 } }, thresholds).state, 'pass');
  assert.deepEqual(parseDecisionThresholds(new URLSearchParams('ar=68&sensitivity=30&p90=20')), { mode: 'custom', field: 68, sensitivity: 30, localization: null, p90_mm: 20 });
});
void test('input rejects unknown frames, blank CSV numbers, duplicates and invalid labels', () => {
  assert.throws(() => validateDesign({ ...design, unit: 'm' }));
  assert.throws(() =>
    parseDesign(designCSV(design).replace('E1,0,0,0,0', 'E1,0,,0,0')),
  );
  // That the service refuses coincident points, a region index out of range and a negative seed is tested with
  // the service's normalizer over the design-evaluation corpus (tests/test_schema_parity.py); the host's ran here
  // until it left.
});
void test('thresholds preserve missing and negative values, and support independent physical units', () => {
  const record = {
    metrics: {
      field_relative: 0.8,
      sensitivity_tail: 0.2,
      localization_relative: 0.3,
      p90_mm: 25,
    },
  };
  assert.equal(
    qualification(record, {
      field: 80,
      sensitivity: null,
      localization: null,
      p90_mm: 30,
    }).state,
    'pass',
  );
  assert.equal(
    qualification(record, {
      field: 80,
      sensitivity: 50,
      localization: null,
      p90_mm: 20,
    }).failed.length,
    2,
  );
  assert.equal(
    qualification({ metrics: { field_relative: null } }, { field: 1 }).state,
    'missing',
  );
  assert.equal(
    qualification(
      { metrics: { field_relative: -0.1 } },
      { field: 1, sensitivity: null, localization: null, p90_mm: null },
    ).state,
    'fail',
  );
});
void test('comparison blocks protocol mixing and reports unmatched actual area', () => {
  const a = {
    dataset_id: 'strict_area',
    area_cap_cm2: 60,
    spacing_mm: 4,
    geometry: { union_area_cm2: 60 },
    provenance: { sha256: 'a' },
  };
  assert.deepEqual(comparisonNotes([a, a]), []);
  assert.ok(
    comparisonNotes([a, { ...a, dataset_id: 'cache' }]).some((s) =>
      s.includes('协议不同'),
    ),
  );
  assert.ok(
    comparisonNotes([a, { ...a, geometry: { union_area_cm2: 50 } }]).some((s) =>
      s.includes('99%'),
    ),
  );
  const sparse24 = {
    id: 's24',
    label: '24ch adaptive',
    dataset_id: 'cache',
    region_count: 2,
    request: { electrode_count: 24, allocation_mode: 'adaptive' },
    provenance: { sha256: 'a' },
    metrics: { field_relative: 0.72 },
    layout: {
      xyzMm: design.xyz_mm.slice(0, 24),
      regionIndices: [...Array(8).fill(0), ...Array(16).fill(1)],
      regionPatchVertexIndices: [[1], [2]],
    },
  };
  const full64 = {
    ...sparse24,
    id: 'f64',
    label: '64ch balanced',
    request: { electrode_count: 64, allocation_mode: 'balanced' },
    layout: {
      xyzMm: design.xyz_mm,
      regionIndices: design.region_indices,
      regionPatchVertexIndices: [[1], [2]],
    },
  };
  assert.equal(recordElectrodeCount(sparse24), 24);
  // A 24-channel adaptive layout is a design since plan 0005 slice 4 (8 to 64 points, at least 2 per region).
  assert.deepEqual(tryExportDesign(sparse24)?.region_indices, sparse24.layout.regionIndices);
  assert.equal(tryExportDesign({ ...sparse24, layout: { ...sparse24.layout, regionIndices: [0, ...Array(23).fill(1)] } }), null);
  assert.equal(tryExportDesign(full64)?.xyz_mm.length, 64);
  const exported24 = exportRecordCoordinates(sparse24);
  assert.equal(exported24?.xyz_mm.length, 24);
  assert.deepEqual(exported24?.region_indices.slice(0, 9), [0, 0, 0, 0, 0, 0, 0, 0, 1]);
  assert.equal(designCSV(exported24).trim().split('\n').length, 26);
  const sparseNotes = comparisonNotes([sparse24, full64]);
  assert.ok(sparseNotes.some((s) => s.includes('电极总数不同')));
  assert.ok(sparseNotes.some((s) => s.includes('区域通道配额方式不同')));
});
void test('report retains negative scores, original provenance and independent stage scope', () => {
  const r = {
    id: 'x',
    label: 'layout',
    dataset_id: 'strict_area',
    region_count: 2,
    provenance: { sha256: 'a' },
    metrics: { field_relative: -0.1, field_absolute: -0.08, reference_field_absolute: 0.8, reference_median_mm: 10.25 },
  };
  const report = decisionMarkdown([r], {
    field: 90,
    sensitivity: null,
    localization: null,
    p90_mm: null,
  });
  assert.ok(report.includes('-10.00%'));
  assert.ok(report.includes('512独立源复评'));
  assert.ok(report.includes('"sha256": "a"'));
  assert.ok(report.includes('R_field = E_X / E_64'));
  assert.ok(report.includes('该指标衡量仿真场重建表现'));
  assert.ok(report.includes('候选布局重建解释能量 -8.00%；标准64导重建解释能量 80.00%；标准64导定位中位数 10.25 mm'));
  const sparseReportZh = decisionMarkdown(
    [{ ...r, request: { electrode_count: 16 } }, r],
    { field: 90, sensitivity: null, localization: null, p90_mm: null },
  );
  assert.ok(sparseReportZh.includes('|方案|电极数|区域数|'));
  assert.ok(sparseReportZh.includes('|16|2|'));
  const sparseReportEn = decisionMarkdown(
    [{ ...r, request: { electrode_count: 16 } }, r],
    { field: 90, sensitivity: null, localization: null, p90_mm: null },
    undefined,
    'en',
  );
  assert.ok(sparseReportEn.includes('|Plan|Electrodes|Regions|') || sparseReportEn.includes('|Layout|Electrodes|Regions|'));
  assert.ok(sparseReportEn.includes('same clean standard64 scalp-potential field'));
  assert.ok(sparseReportEn.includes('retain the nominal estimator'));
  assert.ok(sparseReportEn.includes('candidate explained reconstruction energy -8.00%; standard64 explained reconstruction energy 80.00%; standard64 median localization error 10.25 mm'));
  const strippedEn = sparseReportEn.replace(/```json[\s\S]*?```/g, '');
  assert.equal(/[\u3400-\u9fff]/.test(strippedEn), false);
});
void test('score deltas require matching protocols and evaluation settings, independent of design constraints', () => {
  const base = {
    dataset_id: 'cache',
    id: 'search',
    mode: 'whole_surface',
    region_count: 2,
    request: { electrode_count: 8, seed_index: 1 },
    metrics: { field_relative: 0.5622 },
    provenance: { bank_sha256: 'bank', code_sha256: 'code', surface_admissibility_sha256: 'surface' },
  };
  const other = { ...base, id: 'other', request: { electrode_count: 16, seed_index: 7 }, metrics: { field_relative: 0.7041 } };
  assert.deepEqual(scoreComparisonIssues(base, other), []);
  assert.match(scoreComparisonIssues(base, { ...other, provenance: {} })[0], /模型或计算版本/);
  assert.match(scoreComparisonIssues(base, { ...other, provenance: { ...other.provenance, code_sha256: 'changed' } })[0], /模型或计算版本/);
  assert.match(scoreComparisonIssues(base, { ...other, provenance: { ...other.provenance, surface_admissibility_sha256: 'changed' } })[0], /表面筛选版本/);
  assert.match(scoreComparisonIssues(base, { ...other, request: { head_id: 'ixi002' } })[0], /Ernie.*ixi002/);
  assert.match(scoreComparisonIssues(base, { ...other, request: { noise_model: { kind: 'spatial', rho: 0.5, length_mm: 20 } } })[0], /独立噪声.*20 mm/);
  const prior = { region_gain: [1, 1, 1, 1, 1, 1, 1], rho: 0, length_mm: null };
  assert.match(scoreComparisonIssues({ ...base, request: { data_prior: prior } }, { ...other, request: { data_prior: { ...prior, region_gain: [2, 1, 1, 1, 1, 1, 1] } } })[0], /数据先验不同/);

  const evaluated = { ...other, dataset_id: 'design_evaluation', request: null, provenance: { ...other.provenance, forward_mode: 'cached_fem' } };
  const evaluateOther = { ...evaluated, id: 'eval-2', provenance: { ...evaluated.provenance, design_result: { sha256: 'individual record digest' } } };
  assert.deepEqual(scoreComparisonIssues(evaluated, evaluateOther), []);
  assert.match(scoreComparisonIssues(evaluated, { ...evaluateOther, evaluation_condition: { conductivity_scenario: 'skull_x2' } })[0], /电导率情景不同/);
  const report = decisionMarkdown([base, evaluated], jointDecisionThresholds(90), undefined, 'en');
  assert.match(report, /Read the two records' scores separately/);
  assert.match(report, /Evaluation protocols differ/);
  assert.match(report, /56\.22%/);
  assert.match(report, /70\.41%/);
  assert.doesNotMatch(report.replace(/```json[\s\S]*?```/g, ''), /[\u3400-\u9fff]/);
});


void test('missing cache identities and different anatomical domains are never silent matches', () => {
  const a = { dataset_id: 'cache', provenance: {}, mode: 'whole_surface' };
  assert.ok(comparisonNotes([a, a]).some((s) => s.includes('身份未匹配')));
  assert.ok(
    comparisonNotes([a, { ...a, mode: 'low_hair' }]).some((s) =>
      s.includes('位置范围不同'),
    ),
  );
});


const kDesign = (count, regions = Array.from({ length: count }, (_, i) => i % 2), extra = {}) =>
  ({ ...design, xyz_mm: design.xyz_mm.slice(0, count), region_indices: regions, ...extra });
const message = text => ({ message: text });

void test('designs of 8 to 63 points take any allocation of at least 2 electrodes per region (plan 0005, decision K4)', () => {
  for (const count of [8, 16, 63]) {
    const names = Array.from({ length: count }, (_, i) => `K${i}`);
    assert.deepEqual(validateDesign(kDesign(count, undefined, { electrode_names: names })), kDesign(count, undefined, { electrode_names: names }));
    assert.deepEqual(validateDesign(kDesign(count, [0, 0, ...Array(count - 2).fill(1)])).region_indices, [0, 0, ...Array(count - 2).fill(1)]);
    assert.deepEqual(validateDesign(kDesign(count, Array(count).fill(0))).region_indices, Array(count).fill(0));
    assert.throws(() => validateDesign(kDesign(count, [...Array(count - 1).fill(0), 1])), message('每个区域至少需要2个电极。'));
    assert.throws(() => validateDesign(kDesign(count, Array.from({ length: count - 1 }, (_, i) => i % 2))), message(`需要${count}个区域标签，每个电极一个。`));
    assert.throws(() => validateDesign({ ...kDesign(count), xyz_mm: [...design.xyz_mm.slice(0, count - 1), design.xyz_mm[0]] }), message(`${count}个电极坐标必须互不重复。`));
    assert.throws(() => validateDesign({ ...kDesign(count), xyz_mm: [...design.xyz_mm.slice(0, count - 1), [0, 0]] }), message(`需要${count}行有限数值坐标，每行包含x、y、z。`));
    for (const electrode_names of [Array(count).fill('A'), names.slice(1), [...names.slice(1), ' ']])
      assert.throws(() => validateDesign(kDesign(count, undefined, { electrode_names })), message(`需要${count}个不重复的电极名称，每个名称最多128个字符且不含控制字符。`));
    // The CSV template carries 8 to 63 rows as well.
    const csv = designCSV(kDesign(count, undefined, { electrode_names: names }));
    assert.deepEqual(parseDesign(csv, 'test'), kDesign(count, undefined, { electrode_names: names }));
    assert.throws(() => parseDesign(csv.replace('K1,', 'K0,'), 'test'), message(`CSV需要${count}行不重复的电极名称和完整数值。`));
  }
  for (const count of [7, 65]) {
    const xyz_mm = count < 64 ? design.xyz_mm.slice(0, count) : [...design.xyz_mm, [99, 99, 99]];
    assert.throws(() => validateDesign({ ...design, xyz_mm, region_indices: Array.from({ length: count }, (_, i) => i % 2) }), message('需要8–64行有限数值坐标，每行包含x、y、z。'));
  }
  const rows = designCSV(design).split('\n');
  assert.throws(() => parseDesign(rows.slice(0, 9).join('\n'), 'test'), message('CSV需要8–64行不重复的电极名称和完整数值。'));
  assert.throws(() => parseDesign([...rows, 'E65,0,99,99,99'].join('\n'), 'test'), message('CSV需要8–64行不重复的电极名称和完整数值。'));
});

void test('64-point designs keep every check and message', () => {
  assert.throws(() => validateDesign({ ...design, region_indices: [...Array(40).fill(0), ...Array(24).fill(1)] }), message('每区电极数须均衡分配，总数64。'));
  assert.throws(() => validateDesign({ ...design, xyz_mm: [...design.xyz_mm.slice(0, 63), design.xyz_mm[0]] }), message('64个电极坐标必须互不重复。'));
  assert.throws(() => validateDesign({ ...design, xyz_mm: [...design.xyz_mm.slice(0, 63), [0, 0]] }), message('需要64行有限数值坐标，每行包含x、y、z。'));
  assert.throws(() => validateDesign({ ...design, region_indices: design.region_indices.slice(1) }), message('区域标签须从0连续编号，区域数量为1、2、3、4或6。'));
  assert.throws(() => validateDesign({ ...design, electrode_names: Array(64).fill('A') }), message('需要64个不重复的电极名称，每个名称最多128个字符且不含控制字符。'));
  assert.throws(() => parseDesign(designCSV({ ...design, electrode_names: Array(64).fill('A') }), 'test'), message('CSV需要64行不重复的电极名称和完整数值。'));
  assert.throws(() => parseDesign(designCSV(design).replace('E1,0,0,0,0', 'E1,0,,0,0'), 'test'), message('CSV需要64行不重复的电极名称和完整数值。'));
});

void test('default names are the nearest unused 10-05 cap labels, without repeats; 64 points keep E1 … E64', () => {
  const golden = ERNIE_MNI_MAPPING.golden.standard64, aliases = ERNIE_MNI_MAPPING.labels.aliases;
  const cap = ERNIE_MNI_MAPPING.labels.positions_mm.filter(([label]) => !(label in aliases));
  assert.equal(cap.length, 339);
  // Points placed exactly on cap positions get those positions' labels, in any order.
  const picked = cap.filter((_, index) => index % 5 === 2).slice(0, 63).reverse();
  assert.deepEqual(nearestCapLabels(picked.map(([, ...xyz]) => xyz)), picked.map(([label]) => label));
  for (const count of [8, 16, 63]) {
    const indices = Array.from({ length: count }, (_, i) => Math.floor(i * 64 / count));
    assert.deepEqual(defaultElectrodeNames(indices.map(i => golden.xyz_mm[i])), indices.map(i => golden.names[i]));
  }
  // Off-cap points: deterministic, no repeats, never the alias names T3/T4/T5/T6.
  const crowded = Array.from({ length: 24 }, (_, i) => [golden.xyz_mm[14][0] + (i % 6) * 0.7, golden.xyz_mm[14][1] - Math.floor(i / 6) * 0.9, golden.xyz_mm[14][2]]);
  const names = defaultElectrodeNames(crowded);
  assert.deepEqual(defaultElectrodeNames(crowded), names);
  assert.equal(new Set(names).size, 24); assert.equal(names[0], 'T7');
  assert.ok(names.every(name => cap.some(([label]) => label === name)) && !names.some(name => name in aliases));
  // Each name is the nearest label left once the points named before it took theirs (greedy over all pairs).
  const at = Object.fromEntries(cap.map(([label, ...xyz]) => [label, xyz])), d = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  const claimed = names.map((name, i) => ({ i, distance: d(crowded[i], at[name]) })).sort((a, b) => a.distance - b.distance || a.i - b.i);
  claimed.forEach(({ i, distance }, rank) => {
    const taken = new Set(claimed.slice(0, rank).map(item => names[item.i]));
    assert.ok(cap.every(([label, ...xyz]) => taken.has(label) || d(crowded[i], xyz) >= distance - 1e-9), names[i]);
  });
  assert.deepEqual(defaultElectrodeNames(design.xyz_mm), Array.from({ length: 64 }, (_, i) => `E${i + 1}`));
  assert.throws(() => nearestCapLabels([[0, 0]]), message('需要最多339个有限三维坐标。'));
  // A K design sent with its source but without names carries the default names; a 64-point design keeps E1 … E64.
  const source = { schema: 'electrode-coordinate-source/1', format: 'bids-electrodes/1', electrodes_file: 'electrodes.tsv', coordsystem_file: 'coordsystem.json',
    coordinate_system: 'ernie_native_mm', unit: 'mm', coordinate_system_description: 'Ernie native frame.', region_index_base: 0, region_description: 'Regions.' };
  const k = { ...kDesign(16), xyz_mm: golden.xyz_mm.slice(0, 16), source_metadata: source };
  assert.deepEqual(designSubmission(k, 'evaluate', 6, 42).electrode_names, golden.names.slice(0, 16));
  assert.deepEqual(designSubmission({ ...design, source_metadata: source }, 'evaluate', 6, 42).electrode_names, Array.from({ length: 64 }, (_, i) => `E${i + 1}`));
});
