/* oxlint-disable typescript/no-implied-eval -- compile a trusted repository component for static rendering */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { coordinateReview } from '../features/decision/coordinate-review.ts';
import { exportBIDSElectrodes, parseBIDSElectrodes } from '../lib/bids-electrodes.ts';
import { designSubmission, exportDesign, scientificDesign, validateDesign } from '../lib/design-decision.ts';
import { validateCoordinateSource } from '../contracts/coordinate-source.mjs';
import { evaluationPresentation } from '../features/decision/evaluation-presentation.ts';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const design = { schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'Original scientific design name',
  xyz_mm: Array.from({ length: 64 }, (_, index) => [(index % 8) * 6 + 1.42e-14, Math.floor(index / 8) * 6, -112.31415926535898]),
  region_indices: Array.from({ length: 64 }, (_, index) => index % 2),
  electrode_names: Array.from({ length: 64 }, (_, index) => index === 0 ? ' Fp1, "left" ' : `电极${index + 1}`) };
const fixtureFiles = () => exportBIDSElectrodes(design);

void test('reading a cached native-FEM result is labelled as a read while preserving the original scientific origin', () => {
  const original = { forward_mode: 'direct_fem' }, before = JSON.stringify(original);
  const loaded = evaluationPresentation({ cached: true }, original);
  assert.equal(loaded.heading, '已读取保存的坐标评价'); assert.equal(loaded.origin, '新位置FEM'); assert.equal(loaded.forward_mode, 'direct_fem');
  assert.equal(evaluationPresentation({ cached: false }, original).heading, '坐标评价结果');
  const bank = evaluationPresentation({ cached: true }, { forward_mode: 'cached_fem' });
  assert.equal(bank.heading, loaded.heading); assert.equal(bank.origin, '已有前向库FEM');
  assert.equal(evaluationPresentation({ cached: true }, { forward_mode: 'scalp_node_table' }).origin, '头皮节点预计算FEM');
  assert.equal(evaluationPresentation({ cached: true }, { forward_mode: 'unknown' }).origin, '未记录');
  assert.equal(JSON.stringify(original), before);
});

void test('unevaluated coordinates have no projected positions, zero displacement or qualified status', () => {
  const before = JSON.stringify(design), review = coordinateReview(design);
  assert.equal(review.evaluated, false); assert.equal(review.coordinate_system, 'ernie_native_mm'); assert.equal(review.unit, 'mm');
  assert.equal(review.rows.length, 64);
  for (const [index, row] of review.rows.entries()) {
    assert.equal(row.status, 'not_evaluated'); assert.equal(row.evaluated_xyz_mm, null); assert.equal(row.movement_mm, null);
    assert.strictEqual(row.input_xyz_mm, design.xyz_mm[index]); assert.equal(row.name, design.electrode_names[index]); assert.equal(row.region, design.region_indices[index]);
  }
  assert.equal(JSON.stringify(design), before);
});

void test('per-electrode projection review preserves original/result arrays and full exported coordinate precision', () => {
  const evaluated_xyz_mm = design.xyz_mm.map((point, index) => [point[0], point[1], point[2] + (index === 63 ? 2.1 : 0.5)]), result = { evaluated_xyz_mm };
  const original = JSON.stringify({ design, result }), review = coordinateReview(design, result);
  assert.equal(review.evaluated, true); assert.equal(review.rows[0].movement_mm, 0.5); assert.equal(review.rows[0].status, 'within_projection_limit');
  assert.equal(review.rows[63].status, 'outside_projection_limit');
  assert.strictEqual(review.rows[0].evaluated_xyz_mm, result.evaluated_xyz_mm[0]);
  const exported = JSON.parse(JSON.stringify(review));
  assert.deepEqual(exported.rows.map(row => row.input_xyz_mm), design.xyz_mm);
  assert.deepEqual(exported.rows.map(row => row.evaluated_xyz_mm), evaluated_xyz_mm);
  assert.equal(exported.rows[0].input_xyz_mm[0], 1.42e-14); assert.equal(exported.rows[0].input_xyz_mm[2], -112.31415926535898);
  assert.equal(JSON.stringify({ design, result }), original);
  for (const invalid of [[], evaluated_xyz_mm.slice(1), evaluated_xyz_mm.map((point, index) => index ? point : [NaN, 0, 0])]) {
    const unreviewed = coordinateReview(design, { evaluated_xyz_mm: invalid });
    assert.equal(unreviewed.evaluated, false); assert.ok(unreviewed.rows.every(row => row.status === 'not_evaluated'));
  }
});

void test('coordinate review renders unassessed rows without qualification and escapes imported labels', async t => {
  let source = await readFile(new URL('../features/decision/coordinate-review-panel.tsx', import.meta.url), 'utf8');
  const tree = ts.createSourceFile('coordinate-review-panel.tsx', source, ts.ScriptTarget.Latest, true);
  for (const statement of [...tree.statements].reverse()) if (ts.isImportDeclaration(statement)) source = source.slice(0, statement.pos) + source.slice(statement.end);
  const code = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React } }).outputText, exports = {};
  new Function('exports', 'React', 'useLanguage', 'Button', 'coordinateReview', code)(exports, React, () => ({ tx: text => text }), props => React.createElement('button', props), coordinateReview);
  t.mock.method(globalThis, 'fetch', () => { throw new Error('Rendering a review must not contact the server.'); });
  const named = { ...design, electrode_names: design.electrode_names.map((name, index) => index ? name : '<script>alert(1)</script>') };
  const html = renderToStaticMarkup(React.createElement(exports.CoordinateReviewPanel, { design: named, result: null }));
  assert.equal([...html.matchAll(/>未评价<\/td>/g)].length, 64); assert.equal([...html.matchAll(/>合格<\/td>/g)].length, 0);
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/); assert.doesNotMatch(html, /<script>/);
  assert.match(html, /1\.42e-14/); assert.match(html, /-112\.31415926535898/);
  const done = renderToStaticMarkup(React.createElement(exports.CoordinateReviewPanel, { design: named, result: { evaluated_xyz_mm: design.xyz_mm.map(point => [point[0], point[1], point[2] + 0.5]) } }));
  assert.equal([...done.matchAll(/>合格<\/td>/g)].length, 64); assert.match(done, /0\.500000/);
});

void test('the BIDS coordinate subset round-trips names, rows, regions, precise numbers and explicit source declarations', () => {
  const files = fixtureFiles(), original = JSON.stringify(files), parsed = parseBIDSElectrodes(files);
  assert.deepEqual(scientificDesign(parsed), scientificDesign(design));
  assert.deepEqual(parsed.electrode_names, design.electrode_names);
  assert.equal(parsed.source_metadata.format, 'bids-electrodes/1'); assert.equal(parsed.source_metadata.coordinate_system, 'ernie_native_mm'); assert.equal(parsed.source_metadata.unit, 'mm');
  assert.equal(parsed.source_metadata.region_index_base, 0); assert.equal(parsed.source_metadata.electrodes_file, 'electrodes.tsv');
  assert.deepEqual(parseBIDSElectrodes(exportBIDSElectrodes(parsed)), parsed);
  assert.deepEqual(parseBIDSElectrodes(files.slice(0, 2)), parsed, 'The explicit region description can accompany the frame declaration.');
  const multiline = { ...parsed, source_metadata: { ...parsed.source_metadata, coordinate_system_description: 'Ernie native frame.\nOriginal description retained.' } };
  assert.deepEqual(parseBIDSElectrodes(exportBIDSElectrodes(multiline)), multiline);
  assert.equal(JSON.stringify(files), original);
});

void test('BIDS adapters reject undeclared/head/MNI frames, other units, unknown regions, missing coordinates and unmatched pairs', () => {
  const mutateSystem = change => { const files = fixtureFiles(), system = JSON.parse(files[1].text); change(system); files[1].text = JSON.stringify(system); return files; };
  for (const files of [
    fixtureFiles().slice(0, 1),
    mutateSystem(system => { system.EEGCoordinateSystem = 'MNI152NLin6Asym'; }),
    mutateSystem(system => { system.EEGCoordinateSystem = 'head'; }),
    mutateSystem(system => { delete system.EEGLayoutLabCoordinateSystem; }),
    ...['m', 'cm', 'n/a', undefined].map(unit => mutateSystem(system => { system.EEGCoordinateUnits = unit; })),
    mutateSystem(system => { system.EEGLayoutLabRegionIndexBase = 1; }),
  ]) assert.throws(() => parseBIDSElectrodes(files));
  const replaceTSV = change => { const files = fixtureFiles(); files[0].text = change(files[0].text); return files; };
  for (const files of [
    replaceTSV(text => text.split('\n').map(row => row.split('\t').slice(0, 4).join('\t')).join('\n')),
    replaceTSV(text => text.replace('1.42e-14', 'n/a')),
    // 7 electrodes (8 to 64 are a design since plan 0005 slice 4).
    replaceTSV(text => text.split('\n').slice(0, 8).join('\n')),
    replaceTSV(text => text.replace('电极2', design.electrode_names[0])),
    replaceTSV(text => text.replace(/\t1\n/g, '\t4\n')),
    (() => { const files = fixtureFiles(); files[1].name = 'other_coordsystem.json'; return files; })(),
    (() => { const files = fixtureFiles(); files[0].name = '../electrodes.tsv'; files[1].name = '../coordsystem.json'; files[2].name = '../electrodes.json'; return files; })(),
  ]) assert.throws(() => parseBIDSElectrodes(files));
});

void test('BIDS coordinate subsets of 8, 16 and 63 electrodes round-trip; 7, 65 and 64-electrode errors keep their messages', () => {
  for (const count of [8, 16, 63]) {
    const subset = { ...design, xyz_mm: design.xyz_mm.slice(0, count), region_indices: Array.from({ length: count }, (_, index) => index < 2 ? 0 : 1),
      electrode_names: design.electrode_names.slice(0, count) };
    const files = exportBIDSElectrodes(subset), parsed = parseBIDSElectrodes(files);
    assert.deepEqual(scientificDesign(parsed), scientificDesign(subset));
    assert.deepEqual(parsed.electrode_names, subset.electrode_names);
    assert.deepEqual(parseBIDSElectrodes(exportBIDSElectrodes(parsed)), parsed);
    // Without a source, the regions of a K design are described as any allocation.
    assert.match(JSON.parse(files[2].text).region.Description, /8–64 channels, balanced or adaptive regional quota/);
    const lonely = files.map(file => file.name === 'electrodes.tsv' ? { ...file, text: file.text.replace(/\t1\n/, '\t2\n') } : file);
    assert.throws(() => parseBIDSElectrodes(lonely), { message: '每个区域至少需要2个电极。' });
    const repeated = files.map(file => file.name === 'electrodes.tsv' ? { ...file, text: file.text.replace('电极2\t', ' Fp1, "left" \t') } : file);
    assert.throws(() => parseBIDSElectrodes(repeated), { message: `需要${count}个不重复的电极名称，每个名称最多128个字符且不含控制字符。` });
    const request = designSubmission(subset, 'evaluate', 6, 42);
    assert.deepEqual(request.electrode_names, subset.electrode_names); assert.equal(request.request.design.xyz_mm.length, count);
  }
  const rows = fixtureFiles()[0].text.split('\n');
  const withRows = lines => [{ ...fixtureFiles()[0], text: lines.join('\n') + '\n' }, fixtureFiles()[1]];
  assert.throws(() => parseBIDSElectrodes(withRows(rows.slice(0, 8))), { message: 'BIDS坐标文件需要8–64个命名电极和完整数值；文件中有7个电极，且不接受n/a坐标。' });
  assert.throws(() => parseBIDSElectrodes(withRows([...rows.slice(0, 65), 'Extra\t1\t2\t3\t0'])), { message: 'BIDS坐标文件需要8–64个命名电极和完整数值；文件中有65个电极，且不接受n/a坐标。' });
  assert.throws(() => parseBIDSElectrodes(withRows(rows.slice(0, 65).map((row, index) => index === 1 ? row.replace('1.42e-14', 'n/a') : row))),
    { message: 'BIDS坐标文件需要64个命名电极和完整数值；不接受n/a坐标。' });
});

// The interface's halves of two tests that also ran the Node host's adapter, annotations and project store on the
// same inputs (the service's own tests hold those: tests/service/test_key_parity.py and test_annotations.py).
void test('names and source declarations stay out of the scientific request, and a source declaration is bounded', () => {
  const parsed = parseBIDSElectrodes(fixtureFiles());
  // The canonical evaluation request of `design`: names and source declarations are presentation metadata.
  const request = { action: 'evaluate', design: scientificDesign(design), radius_mm: 6, seed: 42 };
  const named = designSubmission(design, 'evaluate', 6, 42), sourced = designSubmission(parsed, 'evaluate', 6, 42);
  assert.deepEqual(named.request, request); assert.deepEqual(sourced.request, request);
  assert.equal(JSON.stringify(sourced.request).includes('source_metadata'), false);
  assert.equal(named.source_metadata, undefined); assert.deepEqual(sourced.source_metadata, parsed.source_metadata);
  assert.deepEqual(sourced.electrode_names, named.electrode_names);
  assert.throws(() => validateDesign({ ...parsed, source_metadata: { ...parsed.source_metadata, coordinate_system: 'head' } }));
  assert.throws(() => validateCoordinateSource({ ...parsed.source_metadata, electrodes_file: '/private/input.tsv' }));
  assert.throws(() => validateCoordinateSource({ ...parsed.source_metadata, coordinate_system_description: 'x'.repeat(2049) }));
});

void test('a source declaration stored with a record is exported with its design', () => {
  const parsed = parseBIDSElectrodes(fixtureFiles()), key = 'c'.repeat(64);
  // A record as a project snapshot holds it, with the annotation the service stores for the sourced submission.
  const annotation = { schema: 'eeg-electrode-annotation/1', id: 'd'.repeat(64), record_id: key, request_sha256: 'e'.repeat(64),
    electrode_names: parsed.electrode_names, source_metadata: parsed.source_metadata };
  const record = { id: key, dataset_id: 'design_evaluation', label: design.name, status: 'completed', region_count: 2,
    layout: { xyzMm: design.xyz_mm, regionIndices: design.region_indices }, provenance: {} };
  const exported = exportDesign({ ...record, electrode_annotation: annotation });
  assert.deepEqual(exported.source_metadata, parsed.source_metadata);
  assert.deepEqual(exported.electrode_names, parsed.electrode_names);
  assert.equal(exportDesign(record).source_metadata, undefined);
});
