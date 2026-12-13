import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { parseDesign, exportDesign, designCSV, defaultElectrodeNames } from '../lib/design-decision.ts';
import { COORDINATE_EXPORT_KINDS, layoutCoordinateFiles, layoutExportAvailability, layoutExportFile, layoutSummaryMarkdown, fetchReproducibilityBundle } from '../lib/layout-exports.ts';
import { exportBIDSElectrodes, exportMniBIDSElectrodes, parseBIDSElectrodes } from '../lib/bids-electrodes.ts';
import { ERNIE_MNI_MAPPING, verifiedSurface } from '../lib/ernie-mni.ts';
import { exportEeglabSfp, exportMneElc, readMontageFile } from '../lib/montage-files.ts';
import catalog from '../lib/i18n/exports-catalog.json' with { type: 'json' };

const fixture = () => ({
  id: 'a'.repeat(64), dataset_id: 'cache', label: 'Saved test layout', region_count: 2,
  mode: 'preset', status: 'completed', compatible: true,
  request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['AL', 'AR'] },
  radius_cap_mm: 35, spacing_mm: 4, finished_at: '2026-09-10T12:00:00Z',
  metrics: { field_relative: .82, field_absolute: .813, reference_field_absolute: .99,
    sensitivity_tail: .31, localization_relative: .42, conditional_global: .31,
    median_mm: 14.9, p90_mm: 32.1, reference_median_mm: 10.9 },
  geometry: { common_graph_radius_mm: 34.9, union_area_cm2: 119.97, minimum_chord_distance_mm: 4.8, union_connected_component_count: 2 },
  layout: { id: 'saved', xyzMm: Array.from({ length: 64 }, (_, i) => [(i % 8) * 6, Math.floor(i / 8) * 6, i ? -i / 10 : 0]),
    regionIndices: Array.from({ length: 64 }, (_, i) => Number(i >= 32)),
    referenceXyzMm: Array.from({ length: 64 }, (_, i) => [i, 1, 2]) },
  provenance: { bank_sha256: 'b'.repeat(64), source: 'original', objective: 'min_field_sensitivity20', seed: 2026 },
});

void test('coordinate and layout exports reuse the import schema and preserve order exactly', () => {
  const record = fixture(), original = JSON.stringify(record);
  const csv = layoutExportFile(record, 'coordinates_csv', 32);
  const design = layoutExportFile(record, 'design_json', 32);
  assert.equal(csv.content, designCSV(exportDesign(record)) + '\n');
  assert.deepEqual(parseDesign(csv.content, record.label), { ...exportDesign(record), electrode_names: Array.from({ length: 64 }, (_, i) => `E${i + 1}`) });
  assert.deepEqual(parseDesign(design.content), exportDesign(record));
  assert.equal(parseDesign(design.content).xyz_mm[63][2], -6.3);
  assert.match(csv.content, /^# coordinate_system=ernie_native_mm; unit=mm; region=zero_based/);
  assert.match(csv.filename, /-coordinates\.csv$/); assert.match(design.filename, /-layout\.json$/);
  assert.equal(JSON.stringify(record), original);
});

void test('invalid and partial layouts disable importable exports without fabricating coordinates', () => {
  const bad = [
    { ...fixture(), status: 'no_layout', layout: null },
    { ...fixture(), layout: { ...fixture().layout, xyzMm: fixture().layout.xyzMm.slice(0, 63) } },
    { ...fixture(), layout: { ...fixture().layout, xyzMm: Array(64).fill([1, 2, 3]) } },
    { ...fixture(), layout: { ...fixture().layout, regionIndices: Array.from({ length: 64 }, (_, i) => Number(i > 32)) } },
  ];
  for (const record of bad) {
    assert.equal(layoutExportAvailability(record).design, null);
    assert.equal(layoutExportAvailability(record).coordinates, null);
    for (const kind of ['coordinates_csv', 'design_json']) assert.throws(() => layoutExportFile(record, kind, 32));
    assert.deepEqual(JSON.parse(layoutExportFile(record, 'result_json', 32).content), record);
    assert.match(layoutExportFile(record, 'report_md', 32, 'en').content, /Saved metrics and scenario reference comparison/);
  }
});

void test('full-result JSON remains the original record and is distinct from importable design JSON', () => {
  const record = fixture(); record.provenance.original_name = '保留原数据';
  const raw = layoutExportFile(record, 'result_json', 10, 'en');
  assert.deepEqual(JSON.parse(raw.content), record);
  assert.throws(() => parseDesign(raw.content));
  assert.match(raw.filename, /-result\.json$/);
  assert.equal(JSON.parse(layoutExportFile(record, 'design_json', 10).content).schema, 'eeg-electrode-design/1');
});

void test('summary uses the current common threshold, preserves real scores and does not invent metadata', () => {
  const record = fixture(), before = JSON.stringify(record);
  let text = layoutSummaryMarkdown(record, 32, 'en', '2026-09-15T00:00:00Z');
  assert.match(text, /At least one metric is below scenario reference line τ/);
  assert.match(text, /82\.00%/); assert.match(text, /31\.00%/); assert.match(text, /32\.10 mm/);
  assert.match(text, /32%/); assert.match(text, /2026-09-15T00:00:00Z/);
  assert.match(text, /R_field = E_X \/ E_64/);
  assert.match(text, /same clean standard64 scalp-potential field/);
  assert.match(text, /This metric describes simulated field reconstruction/);
  assert.match(text, /retain the nominal estimator/);
  const chinese = layoutSummaryMarkdown(record, 32, 'zh-CN');
  assert.match(chinese, /R_field = E_X \/ E_64/);
  assert.match(chinese, /同一个无噪声 standard64 头皮电位场/);
  assert.match(chinese, /该指标衡量仿真场重建表现/);
  assert.doesNotMatch(text, /[\u3400-\u9fff]|4096|20 dB/);
  assert.match(layoutSummaryMarkdown(record, 30, 'en'), /All three metrics are at or above scenario reference line τ/);
  assert.match(layoutSummaryMarkdown(record, 30, 'zh-CN'), /三项均高于场景参考线 τ/);
  assert.equal(JSON.stringify(record), before);
  record.metrics.field_relative = -0.2; record.metrics.field_absolute = 1.1;
  text = layoutSummaryMarkdown(record, 30, 'en');
  assert.match(text, /-20\.00%/); assert.match(text, /110\.00%/);
  record.metrics.localization_relative = null;
  assert.match(layoutSummaryMarkdown(record, 30, 'en'), /Joint three-metric reference comparison: Not recorded or not assessable/);
  const empty = { ...record, status: 'no_layout', layout: null, metrics: null };
  assert.match(layoutSummaryMarkdown(empty, 30, 'en'), /Not recorded or not assessable/);
  assert.doesNotMatch(layoutSummaryMarkdown(empty, 30, 'en'), /\| 0\.00%/);
});

void test('experiment export issues exactly one read-only GET and validates schema plus record identity', async () => {
  const record = fixture(), calls = [];
  const bundle = { schema: 'eeg-reproducibility-bundle/1', record_id: record.id, record,
    source: { sha256: 'c'.repeat(64) }, search: { trace: [] }, original_record: { keep: true },
    reproduction: { metrics_recomputed: false } };
  const signal = new AbortController().signal;
  const result = await fetchReproducibilityBundle(record, async (url, options) => {
    calls.push({ url, options }); return new Response(JSON.stringify(bundle));
  }, signal);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, `/api/local-compute/library/${record.id}/bundle`);
  assert.equal(calls[0].options.method, 'GET'); assert.equal(calls[0].options.cache, 'no-store');
  assert.strictEqual(calls[0].options.signal, signal);
  assert.deepEqual(JSON.parse(result.content), bundle);
  assert.match(result.filename, /-reproducibility\.json$/);
  // The bundle as 1.0 writes it (phase 4, slice 14) is read as 0.x's is.
  const named = { ...bundle, schema: 'eeg-reproducibility-bundle/2' };
  assert.deepEqual(JSON.parse((await fetchReproducibilityBundle(record, async () => new Response(JSON.stringify(named)))).content), named);
  for (const invalid of [null, { ...bundle, schema: 'wrong/1' }, { ...bundle, schema: 'eeg-reproducibility-bundle/3' }, { ...bundle, record_id: 'd'.repeat(64) },
    { ...bundle, record: { ...record, dataset_id: 'historical_area' } }]) {
    await assert.rejects(fetchReproducibilityBundle(record, async () => new Response(JSON.stringify(invalid))), /不匹配/);
  }
});

void test('failed bundle reads are retryable, and unsafe record IDs never issue requests', async () => {
  const record = fixture(); let calls = 0;
  const fetcher = async () => {
    calls += 1;
    return calls === 1 ? new Response('{}', { status: 500 }) : new Response(JSON.stringify({
      schema: 'eeg-reproducibility-bundle/1', record_id: record.id, record,
    }));
  };
  await assert.rejects(fetchReproducibilityBundle(record, fetcher), /读取失败/);
  const result = await fetchReproducibilityBundle(record, fetcher);
  assert.equal(calls, 2); assert.equal(JSON.parse(result.content).record_id, record.id);
  await assert.rejects(fetchReproducibilityBundle({ ...record, id: '../wrong' }, fetcher), /编号格式/);
  assert.equal(calls, 2);
});

void test('new export translations are bilingual and do not duplicate existing catalog sources', () => {
  const directory = path.resolve(import.meta.dirname, '../lib/i18n');
  const sources = new Set();
  for (const filename of fs.readdirSync(directory).filter((n) => n.endsWith('catalog.json') && n !== 'exports-catalog.json')) {
    for (const entry of Object.values(JSON.parse(fs.readFileSync(path.join(directory, filename), 'utf8')))) sources.add(entry.source);
  }
  for (const [key, value] of Object.entries(catalog)) {
    assert.ok(value.source && value.en, key); assert.doesNotMatch(value.en, /[\u3400-\u9fff]/, key);
    assert.ok(!sources.has(value.source), `Duplicate source: ${value.source}`); sources.add(value.source);
    const tokens = text => [...text.matchAll(/\{\{(\d+)\}\}/g)].map((m) => m[1]);
    assert.deepEqual(tokens(value.source), tokens(value.en), key);
  }
});

// Render without a browser. Loading or opening the menu must not fetch a bundle.
const root = path.resolve(import.meta.dirname, '..'), loaded = new Map();
function loadUI(file) {
  let target = path.resolve(root, file);
  if (!fs.existsSync(target)) target = ['.tsx', '.ts', '.json'].map((extension) => target + extension).find((p) => fs.existsSync(p));
  if (!target) throw new Error('Fixture module not found: ' + file);
  if (target.endsWith('.json')) return JSON.parse(fs.readFileSync(target, 'utf8'));
  if (loaded.has(target)) return loaded.get(target).exports;
  const unit = new Module(target); loaded.set(target, unit); unit.filename = target;
  unit.paths = Module._nodeModulePaths(path.dirname(target)); const require = createRequire(target);
  unit.require = (specifier) => specifier.startsWith('@/') ? loadUI(specifier.slice(2)) : specifier.startsWith('.')
    ? loadUI(path.relative(root, path.resolve(path.dirname(target), specifier))) : require(specifier);
  unit._compile(ts.transpileModule(fs.readFileSync(target, 'utf8'), { compilerOptions: {
    jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true,
  }, fileName: target }).outputText, target);
  return unit.exports;
}

void test('export menu and 2D figure export support sparse and adaptive layouts in both languages without automatic fetch', () => {
  const { LayoutCoordinatesDownload, LayoutExportMenu } = loadUI('components/layout-export-menu.tsx');
  const { LayoutFigureExport } = loadUI('components/layout-figure-export.tsx');
  const { LanguageProvider } = loadUI('components/language-provider.tsx');
  const original = globalThis.fetch; let calls = 0;
  globalThis.fetch = async () => { calls += 1; throw new Error('Unexpected fetch'); };
  try {
    const sparse24 = {
      ...fixture(),
      request: { ...fixture().request, electrode_count: 24, allocation_mode: 'adaptive' },
      layout: {
        ...fixture().layout,
        xyzMm: fixture().layout.xyzMm.slice(0, 24),
        regionIndices: [...Array(8).fill(0), ...Array(16).fill(1)],
      },
    };
    const sparseAvail = layoutExportAvailability(sparse24);
    assert.equal(sparseAvail.coordinates?.xyz_mm.length, 24);
    // Plan 0005 slice 4: a layout of 8 to 63 points with at least 2 per region is importable, in any allocation.
    assert.equal(sparseAvail.design?.xyz_mm.length, 24);
    assert.equal(layoutExportFile(sparse24, 'coordinates_csv', 32).content.trim().split('\n').length, 26);
    assert.equal(parseDesign(layoutExportFile(sparse24, 'design_json', 32).content).xyz_mm.length, 24);

    for (const locale of ['en', 'zh-CN']) {
      const html = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
        React.createElement(LayoutExportMenu, { record: fixture(), ar: 32 })));
      assert.match(html, /<details/); assert.equal((html.match(/<button/g) ?? []).length, 9);
      for (const label of locale === 'en' ? ['BIDS coordinate files (Ernie native)', 'BIDS coordinate files (MNI152NLin6Asym)', 'MNE-Python coordinate file .elc', 'EEGLAB coordinate file .sfp']
        : ['BIDS 坐标文件（Ernie原生）', 'BIDS 坐标文件（MNI152NLin6Asym）', 'MNE-Python 坐标文件 .elc', 'EEGLAB 坐标文件 .sfp']) assert.ok(html.includes(label), label);
      assert.equal((html.match(/disabled=""/g) ?? []).length, 0);
      if (locale === 'en') assert.doesNotMatch(html.replace(/<[^>]+>/g, ''), /[\u3400-\u9fff]/);
      const invalid = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
        React.createElement(LayoutExportMenu, { record: { ...fixture(), layout: null }, ar: 32 })));
      assert.equal((invalid.match(/disabled=""/g) ?? []).length, 6);
      const sparseHtml = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
        React.createElement(LayoutExportMenu, { record: sparse24, ar: 32 })));
      assert.equal((sparseHtml.match(/disabled=""/g) ?? []).length, 0);
      const direct = record => renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
        React.createElement(LayoutCoordinatesDownload, { record })));
      assert.match(direct(sparse24), /<button[^>]*>.*(?:Download electrode coordinates CSV|下载电极坐标 CSV)<\/button>/);
      assert.equal(direct({ ...fixture(), layout: null }), '');
      const figHtml = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
        React.createElement(LayoutFigureExport, { design: sparseAvail.coordinates })));
      assert.match(figHtml, /data:image\/svg\+xml/);
      if (locale === 'en') {
        assert.doesNotMatch(sparseHtml.replace(/<[^>]+>/g, ''), /[\u3400-\u9fff]/);
        assert.doesNotMatch(figHtml.replace(/<[^>]+>/g, ''), /[\u3400-\u9fff]/);
        assert.match(decodeURIComponent(figHtml), /24 channels · 2 regions · Ernie template head/);
      }
      const showcase = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
        React.createElement(LayoutExportMenu, { record: fixture(), ar: 32, showcase: true })));
      assert.equal((showcase.match(/<button/g) ?? []).length, 9);
      assert.match(showcase, /Redacted display copy JSON|脱敏展示副本 JSON/);
      assert.doesNotMatch(showcase, /Reproducibility bundle JSON|复现实验包 JSON|The original saved record|原始保存记录/);
      if (locale === 'en') assert.doesNotMatch(showcase.replace(/<[^>]+>/g, ''), /[\u3400-\u9fff]/);
    }
  } finally { globalThis.fetch = original; }
  assert.equal(calls, 0);
});

// --- Plan 0005 slice 4: K-electrode design evaluations and search layouts ------------------------------------------

const golden = ERNIE_MNI_MAPPING.golden.standard64;
const publicBuffer = file => { const bytes = fs.readFileSync(path.resolve(import.meta.dirname, '../public' + file)); return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength); };
const surface = () => verifiedSurface(publicBuffer(ERNIE_MNI_MAPPING.scalp_buffer.file), publicBuffer(ERNIE_MNI_MAPPING.mni_buffer.file));
const annotation = (record_id, electrode_names) => ({ schema: 'eeg-electrode-annotation/1', id: 'e'.repeat(64), record_id, request_sha256: 'f'.repeat(64), electrode_names });
/** A layout on the standard64 positions of Ernie's scalp (so the MNI conversion accepts it), optionally named. */
function kRecord({ id, dataset_id, count, regions, names, request }) {
  return { ...fixture(), id, dataset_id, label: `K${count} layout`, region_count: new Set(regions).size, request,
    layout: { id: 'k', xyzMm: golden.xyz_mm.slice(0, count), regionIndices: regions, referenceXyzMm: golden.xyz_mm },
    ...(names ? { electrode_annotation: annotation(id, names) } : {}) };
}
// A named 10-point design evaluation in an uneven allocation (2 + 8), which no search makes.
const kEvaluation = () => kRecord({ id: 'c'.repeat(64), dataset_id: 'design_evaluation', count: 10, regions: [0, 0, 1, 1, 1, 1, 1, 1, 1, 1],
  names: Array.from({ length: 10 }, (_, i) => `K10-${i + 1}`), request: undefined });
// An unnamed balanced 16-electrode search layout: its names are the nearest unused 10-05 labels.
const kSearch = () => kRecord({ id: 'd'.repeat(64), dataset_id: 'cache', count: 16, regions: Array.from({ length: 16 }, (_, i) => i % 2),
  request: { ...fixture().request, electrode_count: 16 } });
const rows = text => text.trimEnd().split('\n');

void test('K design evaluations and K search layouts export design JSON, CSV, BIDS, MNI, MNE and EEGLAB with K rows and names', async () => {
  const cases = [[kEvaluation(), Array.from({ length: 10 }, (_, i) => `K10-${i + 1}`)], [kSearch(), golden.names.slice(0, 16)]];
  assert.deepEqual(defaultElectrodeNames(golden.xyz_mm.slice(0, 16)), golden.names.slice(0, 16));
  for (const [record, names] of cases) {
    const before = JSON.stringify(record), k = names.length, points = record.layout.xyzMm, regions = record.layout.regionIndices;
    const { design, coordinates, reason } = layoutExportAvailability(record);
    assert.equal(reason, null);
    assert.deepEqual(design.xyz_mm, points); assert.deepEqual(design.region_indices, regions); assert.deepEqual(design.electrode_names, names);
    assert.equal(coordinates, design);

    const json = parseDesign(layoutExportFile(record, 'design_json', 32).content);
    assert.deepEqual(json, design);
    const csv = layoutExportFile(record, 'coordinates_csv', 32).content;
    assert.equal(rows(csv).length, k + 2);
    assert.deepEqual(parseDesign(csv, record.label), { ...design, name: record.label });

    const stem = `eeg-${record.id.slice(0, 12)}_`;
    const bids = await layoutCoordinateFiles(record, 'bids_files');
    assert.deepEqual(bids.map(file => file.filename), ['electrodes.tsv', 'coordsystem.json', 'electrodes.json'].map(name => stem + name));
    assert.deepEqual(bids.map(file => file.content), exportBIDSElectrodes(design).map(file => file.text));
    assert.equal(bids[0].mime, 'text/tab-separated-values;charset=utf-8'); assert.equal(bids[1].mime, 'application/json');
    const tsv = rows(bids[0].content);
    assert.equal(tsv.length, k + 1);
    assert.deepEqual(tsv.slice(1).map(row => row.split('\t')[0]), names);
    assert.deepEqual(tsv.slice(1).map(row => Number(row.split('\t')[4])), regions);
    assert.deepEqual(tsv.slice(1).map(row => row.split('\t').slice(1, 4).map(Number)), points);
    const back = parseBIDSElectrodes(bids.map(file => ({ name: file.filename, text: file.content })));
    assert.deepEqual([back.xyz_mm, back.region_indices, back.electrode_names], [points, regions, names]);

    let reads = 0;
    const mni = await layoutCoordinateFiles(record, 'mni_files', () => { reads++; return surface(); });
    assert.equal(reads, 1);
    assert.deepEqual(mni.map(file => file.filename), ['electrodes.tsv', 'coordsystem.json', 'electrodes.json'].map(name => `${stem}space-MNI152NLin6Asym_${name}`));
    assert.deepEqual(mni.map(file => file.content), exportMniBIDSElectrodes(design, await surface()).map(file => file.text));
    const mniRows = rows(mni[0].content);
    assert.equal(mniRows.length, k + 1);
    assert.deepEqual(mniRows.slice(1).map(row => row.split('\t')[0]), names);

    const [elc] = await layoutCoordinateFiles(record, 'mne_elc'), [sfp] = await layoutCoordinateFiles(record, 'eeglab_sfp');
    assert.deepEqual([elc.filename, sfp.filename], [stem + 'electrodes.elc', stem + 'electrodes.sfp']);
    assert.equal(elc.content, exportMneElc(design).text); assert.equal(sfp.content, exportEeglabSfp(design).text);
    assert.match(elc.content, new RegExp(`NumberPositions=\\t${k + 3}\\n`));
    assert.equal(rows(sfp.content).length, k + 3);
    for (const file of [elc, sfp]) {
      const read = readMontageFile({ name: file.filename, text: file.content });
      assert.deepEqual(read.names, names); assert.deepEqual(read.points, points);
    }
    assert.equal(JSON.stringify(record), before);
  }
  // 64 points keep their files: no default names, E1 … E64 in the coordinate files.
  const full = fixture(), design = exportDesign(full);
  assert.equal(layoutExportAvailability(full).design.electrode_names, undefined);
  assert.equal(layoutExportFile(full, 'design_json', 32).content, JSON.stringify(design, null, 2) + '\n');
  assert.deepEqual((await layoutCoordinateFiles(full, 'bids_files')).map(file => file.content), exportBIDSElectrodes(design).map(file => file.text));
  assert.equal(rows((await layoutCoordinateFiles(full, 'bids_files'))[0].content)[64].split('\t')[0], 'E64');
});

void test('coordinate files refuse layouts outside 8–64 points or K4 with the export reason, and 64-point messages are unchanged', async () => {
  const seven = kRecord({ id: 'c'.repeat(64), dataset_id: 'design_evaluation', count: 7, regions: [0, 0, 0, 1, 1, 1, 1] });
  const single = kRecord({ id: 'c'.repeat(64), dataset_id: 'design_evaluation', count: 10, regions: [0, 1, 1, 1, 1, 1, 1, 1, 1, 1] });
  for (const record of [seven, single]) {
    const availability = layoutExportAvailability(record);
    assert.equal(availability.design, null);
    assert.equal(availability.reason, catalog.exports_bad_design_k.source);
    for (const kind of COORDINATE_EXPORT_KINDS) await assert.rejects(layoutCoordinateFiles(record, kind, () => assert.fail('no MNI read')), { message: catalog.exports_bad_design_k.source });
    assert.throws(() => layoutExportFile(record, 'design_json', 32), { message: catalog.exports_bad_design_k.source });
  }
  // A K layout whose names do not fit keeps CSV (without the names) and says why the importable design is refused.
  const misnamed = { ...kSearch(), electrode_annotation: annotation('d'.repeat(64), golden.names.slice(0, 15)) };
  assert.equal(layoutExportAvailability(misnamed).reason, catalog.exports_design_k_invalid.source);
  assert.equal(layoutExportAvailability(misnamed).coordinates.xyz_mm.length, 16);
  // 64 points: the same reasons as before.
  const adaptive64 = { ...fixture(), request: { ...fixture().request, allocation_mode: 'adaptive' },
    layout: { ...fixture().layout, regionIndices: Array.from({ length: 64 }, (_, i) => Number(i >= 20)) } };
  assert.equal(layoutExportAvailability(adaptive64).reason, catalog.exports_design_64_only.source);
  const duplicate64 = { ...fixture(), layout: { ...fixture().layout, xyzMm: Array(64).fill([1, 2, 3]) } };
  assert.equal(layoutExportAvailability(duplicate64).reason, catalog.exports_bad_design.source);
  assert.equal(layoutExportAvailability(duplicate64).csvReason, catalog.exports_bad_design.source);
});

void test('the export menu offers every format for K layouts in both languages and reads nothing until a click', () => {
  const { LayoutExportMenu } = loadUI('components/layout-export-menu.tsx');
  const { LanguageProvider } = loadUI('components/language-provider.tsx');
  const original = globalThis.fetch; let calls = 0;
  globalThis.fetch = async () => { calls += 1; throw new Error('Unexpected fetch'); };
  try {
    for (const locale of ['en', 'zh-CN']) for (const record of [kEvaluation(), kSearch()]) {
      const html = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(LayoutExportMenu, { record, ar: 32 })));
      assert.equal((html.match(/<button/g) ?? []).length, 9);
      assert.equal((html.match(/disabled=""/g) ?? []).length, 0);
      if (locale === 'en') assert.doesNotMatch(html.replace(/<[^>]+>/g, ''), /[\u3400-\u9fff]/);
    }
  } finally { globalThis.fetch = original; }
  assert.equal(calls, 0);
});

void test('saved-layout details of a K layout draw it, offer the editor for a K search and signal simulation with its names', () => {
  const { SavedLayoutContent } = loadUI('components/saved-layout-details.tsx');
  const { LanguageProvider } = loadUI('components/language-provider.tsx');
  // Plan 0005 slice 7: a K search with saved region boundaries is an editor parent; a coordinate evaluation is none.
  const patched = record => ({ ...record, layout: { ...record.layout, regionPatchVertexIndices: [[1], [2]] } });
  for (const locale of ['en', 'zh-CN']) for (const record of [kEvaluation(), kSearch(), patched(kEvaluation()), patched(kSearch())]) {
    const html = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: locale },
      React.createElement(SavedLayoutContent, { record, ar: 32, returnHref: '/library?ar=32' })));
    // Plan 0005 slice 8: signal simulation takes layouts of 8 to 64 electrodes; no note says it is 64-point.
    assert.doesNotMatch(html, /fewer than 64 channels|少于64导|only to 64-channel|仅适用于64导/);
    assert.ok(html.includes('href="/reception?record=' + record.id + '&amp;ar=32'), record.id);
    const named = record.electrode_annotation?.id;
    assert.equal(html.includes('&amp;annotation_id=' + named + '&amp;returnTo='), !!named, record.id);
    assert.doesNotMatch(html, /electrode editing and signal simulation|电极编辑与信号仿真/);
    const editor = record.dataset_id === 'cache' && record.layout.regionPatchVertexIndices;
    assert.equal(html.includes('href="/electrodes?parent=' + record.id + '&amp;ar=32&amp;returnTo='), !!editor, record.id);
    assert.equal(html.includes(locale === 'en' ? '>Edit Electrodes<' : '>编辑电极<'), !!editor, record.id);
    assert.doesNotMatch(html, /supports 3D viewing, export|支持三维查看、导出/);
    assert.match(html, /data:image\/svg\+xml/, 'the 2D figure of the K layout');
    if (locale === 'en') assert.doesNotMatch(html.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]+>/g, ''), /[㐀-鿿]/);
  }
  const full = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: 'en' },
    React.createElement(SavedLayoutContent, { record: fixture(), ar: 32, returnHref: '/library?ar=32' })));
  assert.doesNotMatch(full, /fewer than 64 channels/);
  // A K search read with saved names hands them to the editor (annotation_id); a 64-point one keeps its bare link.
  const named = { ...patched(kSearch()), electrode_annotation: annotation('d'.repeat(64), golden.names.slice(0, 16)) };
  const namedHtml = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: 'en' },
    React.createElement(SavedLayoutContent, { record: named, ar: 32, returnHref: '/library?ar=32' })));
  assert.ok(namedHtml.includes('href="/electrodes?parent=' + named.id + '&amp;ar=32&amp;annotation_id=' + 'e'.repeat(64) + '&amp;returnTo='));
  const full64 = { ...fixture(), layout: { ...fixture().layout, regionPatchVertexIndices: [[1], [2]] }, electrode_annotation: annotation('a'.repeat(64), Array.from({ length: 64 }, (_, i) => 'N' + i)) };
  const fullHtml = renderToStaticMarkup(React.createElement(LanguageProvider, { initialLocale: 'en' },
    React.createElement(SavedLayoutContent, { record: full64, ar: 32, returnHref: '/library?ar=32' })));
  assert.ok(fullHtml.includes('href="/electrodes?parent=' + full64.id + '&amp;ar=32&amp;returnTo='));
  assert.doesNotMatch(fullHtml, /electrodes\?[^"]*annotation_id/);
});
