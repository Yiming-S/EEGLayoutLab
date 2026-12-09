import test from 'node:test';
import assert from 'node:assert/strict';
import zlib from 'node:zlib';
import fs from 'node:fs';
import path from 'node:path';
import Module, { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

import { dataPriorFromFile, normalizeDataPrior } from '../contracts/scientific-options.mjs';
import { readDataPriorFile } from '../lib/data-prior.ts';
import {
  NIFTI_DECOMPRESSED_TOO_LARGE,
  NIFTI_GZIP_CORRUPTED,
  SCENARIO_PRIOR_PRESETS,
  buildSyntheticFmriNifti,
  decompressGzipIfNeeded,
  exportScenarioDataPriorJson,
  niftiVolumeToDataPrior,
  parseFmriPeakTable,
  parseNiftiHeader,
  projectMniPeaksToDataPrior,
  scoresToRegionGains,
} from '../lib/fmri-prior.ts';
import {
  ERNIE_CRANIAL_FRAME,
  PHOTO_FRONT_CROWN_BELOW_TRAGI,
  PHOTO_SIDE_CROWN_BELOW_TRAGUS,
  SUBJECT_HEAD_PRESETS,
  calibrateFromPhotoLandmarks,
  dimensionsFromCircumferenceAndCi,
  ellipseCircumferenceMm,
  exportPersonalizedMontageCsv,
  exportPersonalizedMontageJson,
  morphLayoutToSubject,
} from '../lib/head-personalization.ts';
import {
  analyzeHardwareSizing,
  exportHardwareCadCsv,
  exportHardwareCadJson,
} from '../lib/hardware-sizing.ts';
import { ERNIE_MNI_MAPPING } from '../lib/ernie-mni.ts';
import { layoutPageCoordinates, savedLayoutNames } from '../lib/layout-exports.ts';
import { layoutChoiceTitle, layoutChoices } from '../lib/layout-page.ts';
import { parseBoundedNumber } from '../lib/number-draft.ts';

const root = path.resolve(import.meta.dirname, '..');
const modules = new Map();
function loadUI(file) {
  let target = path.resolve(root, file);
  if (!fs.existsSync(target)) {
    target = ['.tsx', '.ts', '.json'].map((e) => target + e).find((p) => fs.existsSync(p));
  }
  if (!target) throw new Error('Fixture module not found: ' + file);
  if (target.endsWith('.json')) return JSON.parse(fs.readFileSync(target, 'utf8'));
  if (modules.has(target)) return modules.get(target).exports;
  const unit = new Module(target);
  modules.set(target, unit);
  unit.filename = target;
  unit.paths = Module._nodeModulePaths(path.dirname(target));
  const require = createRequire(target);
  unit.require = (specifier) => {
    if (specifier.startsWith('@/')) return loadUI(specifier.slice(2));
    if (specifier.startsWith('.')) {
      return loadUI(path.relative(root, path.resolve(path.dirname(target), specifier)));
    }
    return require(specifier);
  };
  unit._compile(
    ts.transpileModule(fs.readFileSync(target, 'utf8'), {
      compilerOptions: {
        jsx: ts.JsxEmit.ReactJSX,
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        esModuleInterop: true,
      },
      fileName: target,
    }).outputText,
    target,
  );
  return unit.exports;
}

const { LanguageProvider } = loadUI('components/language-provider.tsx');
const render = (component, props, locale) =>
  renderToStaticMarkup(
    React.createElement(LanguageProvider, { initialLocale: locale }, React.createElement(component, props)),
  );
const visibleText = (html) =>
  html
    .replace(/<(script|style|pre|code|textarea)\b[^>]*>[\s\S]*?<\/\1>/g, '')
    .replace(/<[^>]+>/g, '')
    .replaceAll('简体中文', '');

await test('scenario functional presets and MNI/NIfTI fMRI projections produce canonical data priors', async () => {
  assert.equal(SCENARIO_PRIOR_PRESETS.length, 4);
  for (const preset of SCENARIO_PRIOR_PRESETS) {
    assert.deepEqual(normalizeDataPrior(preset.prior), preset.prior, preset.id);
    // lib/scenario-presets.ts writes the gains out; they are the atlas-weighted gains of the preset's scores.
    assert.deepEqual(preset.prior.region_gain, scoresToRegionGains(preset.scores, preset.floor), preset.id);
    const exported = exportScenarioDataPriorJson(preset.prior, preset.id);
    const reparsed = readDataPriorFile(exported);
    assert.deepEqual(reparsed.value, preset.prior);
  }

  // Occipital MNI peaks must make occipital (index 3) the highest-gain ROI
  const occPeaks = parseFmriPeakTable('L_V1,-12,-88,2,6.5,18\nR_V1,14,-86,4,6.2,18');
  assert.equal(occPeaks.length, 2);
  const occMapped = projectMniPeaksToDataPrior(occPeaks);
  assert.deepEqual(normalizeDataPrior(occMapped.prior), occMapped.prior);
  const occGain = occMapped.prior.region_gain[3];
  for (let i = 0; i < occMapped.prior.region_gain.length; i++) {
    if (i !== 3) assert.ok(occGain > occMapped.prior.region_gain[i], `occipital > region ${i}`);
  }

  // Real binary NIfTI-1 (.nii and gzipped .nii.gz) parsing & cortical projection
  const niftiBuffer = buildSyntheticFmriNifti(occPeaks);
  const hdr = parseNiftiHeader(niftiBuffer);
  assert.deepEqual(hdr.dims.slice(0, 3), [46, 55, 46]);

  const gzBuf = zlib.gzipSync(Buffer.from(niftiBuffer));
  const gzArrayBuf = gzBuf.buffer.slice(gzBuf.byteOffset, gzBuf.byteOffset + gzBuf.byteLength);
  const unzippedBuf = await decompressGzipIfNeeded(gzArrayBuf);
  const fromNifti = niftiVolumeToDataPrior(unzippedBuf, { statThreshold: 1.5 });
  assert.deepEqual(normalizeDataPrior(fromNifti.prior), fromNifti.prior);
  assert.ok(fromNifti.summary.activeSources > 0);
  assert.ok(fromNifti.prior.region_gain[3] > fromNifti.prior.region_gain[0]);
});

await test('anthropometric & photo-landmark head personalization preserves reference geometry and scales camera-invariantly', () => {
  const { lengthMm, breadthMm } = dimensionsFromCircumferenceAndCi(570, 78);
  assert.ok(Math.abs(ellipseCircumferenceMm(lengthMm, breadthMm) - 570) < 1e-6);
  assert.ok(Math.abs((100 * breadthMm) / lengthMm - 78) < 1e-6);

  // Camera zoom invariance: scaling front or side photo normalized coordinates around center preserves calibrated CI & dimensions
  const frontA = { leftTragus: [0.24, 0.6], rightTragus: [0.76, 0.6], vertexTop: [0.5, 0.16] };
  const sideA = { nasion: [0.16, 0.54], inion: [0.84, 0.58], tragus: [0.5, 0.6], vertexTop: [0.5, 0.12] };
  const frontZoomed = {
    leftTragus: [0.5 + (0.24 - 0.5) * 0.7, 0.5 + (0.6 - 0.5) * 0.7],
    rightTragus: [0.5 + (0.76 - 0.5) * 0.7, 0.5 + (0.6 - 0.5) * 0.7],
    vertexTop: [0.5 + (0.5 - 0.5) * 0.7, 0.5 + (0.16 - 0.5) * 0.7],
  };
  const cal1 = calibrateFromPhotoLandmarks(frontA, sideA, 582);
  const cal2 = calibrateFromPhotoLandmarks(frontZoomed, sideA, 582);
  assert.equal(cal1.cephalicIndex, cal2.cephalicIndex);
  assert.equal(cal1.vertexHeightMm, cal2.vertexHeightMm);
  // The page's untouched default marks solve to CI ≈ 92.2; out-of-range solves are reported, not clamped.
  assert.throws(
    () => calibrateFromPhotoLandmarks(
      { leftTragus: [0.22, 0.58], rightTragus: [0.78, 0.58], vertexTop: [0.5, 0.14] },
      { nasion: [0.18, 0.52], inion: [0.84, 0.58], tragus: [0.52, 0.62], vertexTop: [0.5, 0.14] },
      585,
    ),
    /超出成人范围 67–92/,
  );
  assert.throws(
    // CI stays ≈ 82 but the side view implies a ~171 mm vertex height.
    () => calibrateFromPhotoLandmarks({ ...frontA, vertexTop: [0.5, 0.022] }, { ...sideA, tragus: [0.5, 0.739] }, 582),
    /颅顶高度 .* 超出成人范围/,
  );

  const sample8 = [
    [-74.5, 42.8, 6.8],
    [-77.2, 10.5, -1.9],
    [-78.2, -18.2, -7.5],
    [-71.1, -46.5, -9.9],
    [79.7, 43.6, -1.0],
    [80.4, 9.9, -9.2],
    [81.2, -19.6, -15.4],
    [68.4, -46.3, -15.8],
  ];
  const regions8 = [0, 0, 0, 0, 1, 1, 1, 1];

  // The Ernie preset (Ernie's measured equator, 600.7 mm and CI 74.7; plan 0005 slice 13, decision G) leaves Ernie's
  // coordinates within the rounding of its circumference and CI to one decimal.
  const refPreset = SUBJECT_HEAD_PRESETS.find((p) => p.id === 'ernie_reference');
  const refMorphed = morphLayoutToSubject(sample8, regions8, refPreset);
  assert.ok(refMorphed.maxShiftMm < 0.05, `expected near-zero shift on reference, got ${refMorphed.maxShiftMm}`);
  assert.ok(ERNIE_CRANIAL_FRAME.breadthMm > 140 && ERNIE_CRANIAL_FRAME.lengthMm > 185);

  // A compact brachycephalic subject shifts coordinates by several millimetres while preserving safe spacing
  const compactPreset = SUBJECT_HEAD_PRESETS.find((p) => p.id === 'compact_brachy');
  const compactMorphed = morphLayoutToSubject(sample8, regions8, compactPreset);
  assert.ok(compactMorphed.meanShiftMm > 3.0);
  assert.equal(compactMorphed.spacingSafe, true);

  const csv = exportPersonalizedMontageCsv(compactMorphed);
  const json = JSON.parse(exportPersonalizedMontageJson(compactMorphed, 'Ear-8'));
  assert.match(csv, /schema=eeg-personalized-montage\/1/);
  assert.equal(json.schema, 'eeg-personalized-montage/1');
  assert.equal(json.xyz_mm.length, 8);
});

await test('hardware S/M/L sizing reduces required radial spring stroke compared to universal one-size shell', () => {
  const wearable12 = [
    [-49.8, 96.9, 20.8],
    [-25.5, 111.1, 26.3],
    [3.3, 116.0, 31.3],
    [32.6, 112.6, 23.6],
    [56.6, 97.5, 14.8],
    [5.4, 71.6, 86.7],
    [-74.5, 42.8, 6.8],
    [-77.2, 10.5, -1.9],
    [-78.2, -18.2, -7.5],
    [79.7, 43.6, -1.0],
    [80.4, 9.9, -9.2],
    [81.2, -19.6, -15.4],
  ];
  const regions12 = [0, 0, 0, 0, 0, 0, 1, 1, 1, 2, 2, 2];

  const sml = analyzeHardwareSizing(wearable12, regions12, {
    designName: 'Wearable-12',
    sizingMode: 'three_size_sml',
  });
  const oneSize = analyzeHardwareSizing(wearable12, regions12, {
    designName: 'Wearable-12',
    sizingMode: 'one_size_universal',
  });

  assert.equal(sml.electrodeCount, 12);
  assert.ok(
    sml.summary.maxRadialStrokeMm < oneSize.summary.maxRadialStrokeMm,
    'S/M/L split must require smaller plunger travel than one-size',
  );
  for (const e of sml.electrodes) {
    const nLen = Math.hypot(e.normal[0], e.normal[1], e.normal[2]);
    assert.ok(Math.abs(nLen - 1) < 1e-2, `unit normal length ${nLen}`);
  }

  const cadCsv = exportHardwareCadCsv(sml);
  const cadJson = JSON.parse(exportHardwareCadJson(sml));
  assert.match(cadCsv, /normal_x,normal_y,normal_z,radial_stroke_mm/);
  assert.equal(cadJson.schema, 'eeg-hardware-sizing-reference/1');
  assert.equal(cadJson.electrodes.length, 12);
});

await test('upgraded DataPriorPicker, HeadPhotoPersonalizer, and HardwareSizingPanel render bilingually with zero Han leaks in English', () => {
  const { DataPriorPicker } = loadUI('features/data/data-prior-picker.tsx');
  const { HeadPhotoPersonalizer } = loadUI('features/personalize/head-photo-personalizer.tsx');
  const { HardwareSizingPanel } = loadUI('features/robustness/hardware-sizing-panel.tsx');

  const activePrior = SCENARIO_PRIOR_PRESETS[0].prior;
  for (const locale of ['zh-CN', 'en']) {
    const priorHtml = render(
      DataPriorPicker,
      { value: activePrior, source: 'ssvep_occipital', onChange() {} },
      locale,
    );
    const personalizerHtml = render(HeadPhotoPersonalizer, { importedDesign: null }, locale);
    const hardwareHtml = render(HardwareSizingPanel, { draftDesign: null }, locale);

    assert.match(priorHtml, /data-scenario-prior-picker/);
    assert.match(personalizerHtml, /data-head-photo-personalizer/);
    assert.match(hardwareHtml, /data-hardware-sizing-panel/);

    if (locale === 'en') {
      for (const [name, html] of [
        ['DataPriorPicker', priorHtml],
        ['HeadPhotoPersonalizer', personalizerHtml],
        ['HardwareSizingPanel', hardwareHtml],
      ]) {
        const leaked = visibleText(html).match(/.{0,30}[\u3400-\u9fff].{0,30}/g);
        assert.equal(leaked, null, `${name} leaked Chinese in English: ${JSON.stringify(leaked)}`);
      }
    }
  }
});

await test('number fields keep partial text, photo crowns stay above the tragi, a NIfTI map re-thresholds and pickers list each layout once', () => {
  // A field keeps text that is no value yet and keeps its last value (NumberDraftInput).
  const seed = { min: 0, max: 9999, integer: true }, threshold = { min: 0.1, max: 15 }, tape = { min: 480, max: 650 };
  for (const text of ['', ' ', '-', '1.5', '10000']) assert.equal(parseBoundedNumber(text, seed), null, text);
  assert.equal(parseBoundedNumber('0', seed), 0);
  assert.equal(parseBoundedNumber('42', seed), 42);
  for (const text of ['0', '0.', '16']) assert.equal(parseBoundedNumber(text, threshold), null, text);
  assert.equal(parseBoundedNumber('0.5', threshold), 0.5);
  assert.equal(parseBoundedNumber('5', tape), null);
  assert.equal(parseBoundedNumber(' 560 ', tape), 560);
  const { NumberDraftInput } = loadUI('components/number-draft-input.tsx');
  const field = renderToStaticMarkup(React.createElement(NumberDraftInput, { value: 585, min: 480, max: 650, onCommit() {} }));
  assert.match(field, /type="number"/);
  assert.match(field, /value="585"/);
  assert.doesNotMatch(field, /aria-invalid=/);

  // A crown marked below the tragi (a swapped mark, an upside-down photo) is reported; upright marks still solve.
  const front = { leftTragus: [0.24, 0.6], rightTragus: [0.76, 0.6], vertexTop: [0.5, 0.16] };
  const side = { nasion: [0.16, 0.54], inion: [0.84, 0.58], tragus: [0.5, 0.6], vertexTop: [0.5, 0.12] };
  assert.ok(calibrateFromPhotoLandmarks(front, side, 582).cephalicIndex > 0);
  assert.throws(() => calibrateFromPhotoLandmarks({ ...front, vertexTop: [0.5, 0.9] }, side, 582), { message: PHOTO_FRONT_CROWN_BELOW_TRAGI });
  assert.throws(() => calibrateFromPhotoLandmarks(front, { ...side, vertexTop: [0.5, 0.95] }, 582), { message: PHOTO_SIDE_CROWN_BELOW_TRAGUS });

  // The kept NIfTI buffer maps again at another threshold (DataPriorPicker): unchanged, with fewer active sources at a
  // higher threshold, and a threshold above every peak is reported.
  const nifti = buildSyntheticFmriNifti(parseFmriPeakTable('L_V1,-12,-88,2,6.5,18\nR_V1,14,-86,4,6.2,18'));
  const low = niftiVolumeToDataPrior(nifti, { statThreshold: 1.5 }), high = niftiVolumeToDataPrior(nifti, { statThreshold: 5 });
  assert.equal(high.summary.threshold, 5);
  assert.ok(high.summary.activeSources < low.summary.activeSources, `${high.summary.activeSources} < ${low.summary.activeSources}`);
  assert.throws(() => niftiVolumeToDataPrior(nifti, { statThreshold: 15 }), /未检测到覆盖皮层源的激活体素/);
  assert.deepEqual(niftiVolumeToDataPrior(nifti, { statThreshold: 1.5 }), low);

  // The layout pickers list every layout once, by its nominal evaluation, in the library's order.
  const summary = (id, key, extra = {}) => ({ id, status: 'completed', dataset_id: 'design_evaluation', layout_key: key, ...extra });
  const records = [
    summary('a-robust', 'A', { robustness: { protocol: 'standard/2' } }), summary('b', 'B'), summary('a', 'A'),
    ...Array.from({ length: 40 }, (_, i) => summary(`many-${i}`, `K${i}`)), summary('unkeyed', undefined),
  ];
  const rows = layoutChoices(records).map((choice) => choice.record);
  assert.deepEqual(rows.slice(0, 3).map((row) => row.id), ['a', 'b', 'many-0']);
  assert.equal(rows.length, 43);
  assert.equal(rows.at(-1).id, 'unkeyed');

  // A saved layout of 8 to 63 points is named as its page names it; a 64-point one without names keeps none.
  const cap = new Map(ERNIE_MNI_MAPPING.labels.positions_mm.map((row) => [String(row[0]), [Number(row[1]), Number(row[2]), Number(row[3])]]));
  const reference = ERNIE_MNI_MAPPING.golden.standard64.xyz_mm;
  const saved = (xyzMm, regionIndices) => ({ id: 'r', dataset_id: 'cache', status: 'completed', label: 'saved', mode: 'preset', region_count: 2,
    request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], electrode_count: xyzMm.length },
    layout: { id: 'l', xyzMm, regionIndices, referenceXyzMm: reference } });
  const k8 = saved(['Fp1', 'Fp2', 'F3', 'F4', 'P3', 'P4', 'O1', 'O2'].map((label) => cap.get(label)), [0, 0, 0, 0, 1, 1, 1, 1]);
  const names = savedLayoutNames(k8);
  assert.equal(names?.length, 8);
  assert.deepEqual(names, layoutPageCoordinates(k8).electrode_names);
  assert.equal(savedLayoutNames(saved(reference, reference.map((_, i) => Number(i >= 32)))), undefined);
});

await test('layout pickers offer each set of saved electrode names, and a layout read with one is named by it', () => {
  // The personalizer and hardware sizing pickers, as the study's picker: a set of names saved with any record of an 8
  // to 63 electrode layout is its own entry, read by that record with ?annotation_id=; 64 electrodes have none.
  const digest = (c) => c.repeat(64);
  const summary = (id, key, count, extra = {}) => ({ id, status: 'completed', dataset_id: 'cache', layout_key: key, electrode_count: count, ...extra });
  const records = [summary('k8-nominal', 'K8', 8), summary('k8-robust', 'K8', 8, { robustness: { protocol: 'standard/2' } }), summary('full', 'F', 64)];
  const annotations = [
    { id: digest('a'), record_id: 'k8-robust' }, { id: digest('b'), record_id: 'k8-nominal' },
    { id: 'not-a-digest', record_id: 'k8-nominal' }, { id: digest('c'), record_id: 'full' }, { id: digest('d'), record_id: 'elsewhere' },
  ];
  const choices = layoutChoices(records, annotations);
  assert.deepEqual(choices.map(({ value, id, annotation_id, record }) => [value, id, annotation_id, record.id]), [
    ['k8-nominal', 'k8-nominal', undefined, 'k8-nominal'],
    [`k8-robust:${digest('a')}`, 'k8-robust', digest('a'), 'k8-nominal'],
    [`k8-nominal:${digest('b')}`, 'k8-nominal', digest('b'), 'k8-nominal'],
    ['full', 'full', undefined, 'full'],
  ]);
  assert.deepEqual(layoutChoices(records, undefined).map((choice) => choice.value), ['k8-nominal', 'full']);
  assert.equal(layoutChoiceTitle(choices[0], 'K8', 'Saved electrode names'), 'K8');
  assert.equal(layoutChoiceTitle(choices[1], 'K8', 'Saved electrode names'), 'K8 · Saved electrode names aaaaaaaa');

  // The record read with a set of names carries it (electrode_annotation); the panels name the points by it.
  const cap = new Map(ERNIE_MNI_MAPPING.labels.positions_mm.map((row) => [String(row[0]), [Number(row[1]), Number(row[2]), Number(row[3])]]));
  const custom = ['L-ear-1', 'L-ear-2', 'L-ear-3', 'L-ear-4', 'R-ear-1', 'R-ear-2', 'R-ear-3', 'R-ear-4'];
  const record = { id: 'k8-robust', dataset_id: 'cache', status: 'completed', label: 'saved', mode: 'preset', region_count: 2,
    request: { region_count: 2, radius_mm: 35, mode: 'preset', mask_codes: ['PL', 'PR'], electrode_count: 8 },
    layout: { id: 'l', xyzMm: ['Fp1', 'Fp2', 'F3', 'F4', 'P3', 'P4', 'O1', 'O2'].map((label) => cap.get(label)), regionIndices: [0, 0, 0, 0, 1, 1, 1, 1],
      referenceXyzMm: ERNIE_MNI_MAPPING.golden.standard64.xyz_mm } };
  assert.notDeepEqual(savedLayoutNames(record), custom);
  assert.deepEqual(savedLayoutNames({ ...record, electrode_annotation: { schema: 'eeg-electrode-annotation/1', id: digest('a'),
    record_id: 'k8-robust', request_sha256: digest('e'), electrode_names: custom } }), custom);

  // An invalid draft is marked with a red border.
  const { NumberDraftInput } = loadUI('components/number-draft-input.tsx');
  assert.match(renderToStaticMarkup(React.createElement(NumberDraftInput, { value: 7, min: 0, max: 9999, integer: true, className: 'lab-select', onCommit() {} })),
    /class="lab-select aria-invalid:border-danger"/);
});

await test('scenario prior exports carry honest metadata, NIfTI guards 4D and gzip bounds, CSV escapes custom names, and custom minimum spacing gates safety', async () => {
  // 1. Scenario/fMRI prior export carries no fabricated EEG covariance fit and avoids 32-char ID collisions.
  const priorA = normalizeDataPrior({ region_gain: [1.111, 1.222, 1.333, 1.444, 1.555, 0.45, 0.885], rho: 0.25, length_mm: 20 });
  const priorB = normalizeDataPrior({ region_gain: [1.111, 1.222, 1.333, 1.444, 1.555, 0.885, 0.45], rho: 0.25, length_mm: 20 });
  const priorC = normalizeDataPrior({ region_gain: priorA.region_gain, rho: 0.5, length_mm: 40 });
  const jsonA = exportScenarioDataPriorJson(priorA, 'Preset A');
  const jsonB = exportScenarioDataPriorJson(priorB, 'Preset B');
  const jsonC = exportScenarioDataPriorJson(priorC, 'Preset C');
  const docA = JSON.parse(jsonA), docB = JSON.parse(jsonB), docC = JSON.parse(jsonC);
  assert.notEqual(docA.id, docB.id);
  assert.notEqual(docA.id, docC.id);
  assert.equal(docA.origin, 'scenario_or_fmri');
  assert.deepEqual(docA.channels, []);
  assert.equal('relative_residual' in docA.fit, false);
  assert.equal('uniform_relative_residual' in docA.fit, false);
  assert.equal('data_snr_db' in docA.fit, false);
  assert.equal('band_hz' in docA, false);
  assert.equal('epochs_used' in docA, false);
  assert.deepEqual(dataPriorFromFile(docA), priorA);
  const parsedA = readDataPriorFile(jsonA);
  assert.deepEqual(parsedA, { value: priorA, details: null, origin: 'scenario_or_fmri', label: 'Preset A' });

  // 2. Streaming gzip cap, localized corrupted-gzip error, and 4D multi-frame NIfTI guard.
  const occPeaks = parseFmriPeakTable('L_V1,-12,-88,2,6.5,18\nR_V1,14,-86,4,6.2,18');
  const nifti3d = buildSyntheticFmriNifti(occPeaks);
  const gzBuf = zlib.gzipSync(Buffer.from(nifti3d));
  const gzArrayBuf = gzBuf.buffer.slice(gzBuf.byteOffset, gzBuf.byteOffset + gzBuf.byteLength);
  await assert.rejects(() => decompressGzipIfNeeded(gzArrayBuf, 1024), { message: NIFTI_DECOMPRESSED_TOO_LARGE });
  const corruptGz = Uint8Array.from([0x1f, 0x8b, 0x08, 0x00, 0xff, 0xfe, 0xfd, 0xfc]).buffer;
  await assert.rejects(() => decompressGzipIfNeeded(corruptGz), { message: NIFTI_GZIP_CORRUPTED });

  const nifti4dSingle = nifti3d.slice(0);
  new DataView(nifti4dSingle).setInt16(40, 4, true);
  new DataView(nifti4dSingle).setInt16(48, 1, true);
  assert.ok(niftiVolumeToDataPrior(nifti4dSingle, { statThreshold: 1.5 }).summary.activeSources > 0);

  const nifti4dMulti = new ArrayBuffer(nifti3d.byteLength * 2);
  new Uint8Array(nifti4dMulti).set(new Uint8Array(nifti3d), 0);
  new DataView(nifti4dMulti).setInt16(40, 4, true);
  new DataView(nifti4dMulti).setInt16(48, 5, true);
  assert.throws(() => niftiVolumeToDataPrior(nifti4dMulti, { statThreshold: 1.5 }), /检测到4D多帧NIfTI图像（共5帧）/);

  // 3. RFC-4180 CSV escaping for custom electrode names containing commas and double quotes.
  const splitCsvRow = (line) => {
    const cells = [];
    let cur = '', inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (inQuotes) {
        if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; }
        else if (ch === '"') inQuotes = false;
        else cur += ch;
      } else if (ch === '"') {
        inQuotes = true;
      } else if (ch === ',') {
        cells.push(cur); cur = '';
      } else {
        cur += ch;
      }
    }
    cells.push(cur);
    return cells;
  };
  const closePair8 = [
    [-74.5, 42.8, 6.8],
    [-74.5, 35.8, 6.8],
    [-78.2, -18.2, -7.5],
    [-71.1, -46.5, -9.9],
    [79.7, 43.6, -1.0],
    [80.4, 9.9, -9.2],
    [81.2, -19.6, -15.4],
    [68.4, -46.3, -15.8],
  ];
  const regions8 = [0, 0, 0, 0, 1, 1, 1, 1];
  const trickyNames = ['Ear_L, "top"', 'Ear_L, 2', 'Ear_L_3', 'Ear_L_4', 'Ear_R, "top"', 'Ear_R_2', 'Ear_R_3', 'Ear_R_4'];
  const compactPreset = SUBJECT_HEAD_PRESETS.find((p) => p.id === 'compact_brachy');
  const morphedDefault = morphLayoutToSubject(closePair8, regions8, compactPreset, trickyNames, 4.0);
  assert.equal(morphedDefault.spacingSafe, true);
  assert.equal(morphedDefault.requiredMinSpacingMm, 4.0);

  const pCsvLines = exportPersonalizedMontageCsv(morphedDefault).split('\n').filter((l) => l && !l.startsWith('#'));
  assert.equal(pCsvLines.length, 9);
  for (const row of pCsvLines) assert.equal(splitCsvRow(row).length, 9, row);
  assert.equal(splitCsvRow(pCsvLines[1])[0], 'Ear_L, "top"');

  // 4. Custom minimum spacing threshold (e.g. 10 mm dry-electrode cap) flags ~6.5 mm spacing as unsafe.
  const morphedStrict = morphLayoutToSubject(closePair8, regions8, compactPreset, trickyNames, 10.0);
  assert.ok(morphedStrict.subjectMinSpacingMm >= 4.0 && morphedStrict.subjectMinSpacingMm < 10.0);
  assert.equal(morphedStrict.requiredMinSpacingMm, 10.0);
  assert.equal(morphedStrict.spacingSafe, false);
  const pJsonStrict = JSON.parse(exportPersonalizedMontageJson(morphedStrict, 'Dry-10mm'));
  assert.equal(pJsonStrict.summary.required_min_spacing_mm, 10.0);
  assert.equal(pJsonStrict.summary.spacing_safe, false);
  assert.equal(pJsonStrict.summary.spacing_safe_4mm, true);

  const hwDefault = analyzeHardwareSizing(closePair8, regions8, { electrodeNames: trickyNames, minSpacingMm: 4.0 });
  const hwStrict = analyzeHardwareSizing(closePair8, regions8, { electrodeNames: trickyNames, minSpacingMm: 10.0 });
  assert.equal('spacingSafe' in hwDefault.summary, false);
  assert.equal(hwStrict.summary.requiredMinSpacingMm, 10.0);
  assert.equal(hwStrict.summary.spacingSafe, false);

  const hwCsvLines = exportHardwareCadCsv(hwStrict).split('\n').filter((l) => l && !l.startsWith('#'));
  assert.equal(hwCsvLines.length, 9);
  for (const row of hwCsvLines) assert.equal(splitCsvRow(row).length, 18, row);
  assert.equal(splitCsvRow(hwCsvLines[1])[0], 'Ear_L, "top"');
  const hwJsonStrict = JSON.parse(exportHardwareCadJson(hwStrict));
  assert.equal(hwJsonStrict.summary.required_min_spacing_mm, 10.0);
  assert.equal(hwJsonStrict.summary.spacing_safe, false);

  const { HardwareSizingPanel } = loadUI('features/robustness/hardware-sizing-panel.tsx');
  const draftDesign = {
    schema: 'eeg-electrode-design/1',
    coordinate_system: 'ernie_native_mm',
    unit: 'mm',
    name: 'Dry-8',
    xyz_mm: closePair8,
    region_indices: regions8,
  };
  for (const locale of ['zh-CN', 'en']) {
    const safeHtml = render(HardwareSizingPanel, { draftDesign, draftSpacing: 4 }, locale);
    const unsafeHtml = render(HardwareSizingPanel, { draftDesign, draftSpacing: 10 }, locale);
    assert.match(safeHtml, /text-success[^>]*>\s*\d+\.\d+ mm/);
    assert.match(unsafeHtml, /text-warning[^>]*>\s*\d+\.\d+ mm/);
    if (locale === 'en') {
      assert.equal(visibleText(unsafeHtml).match(/[\u3400-\u9fff]/), null);
    }
  }
});

await test('invalid imported spacing gates HeadPhotoPersonalizer exports and safety badge, anthropometric edits reset photoSolved, and file pickers guard stale reads', () => {
  const { HeadPhotoPersonalizer } = loadUI('features/personalize/head-photo-personalizer.tsx');
  const closePair8 = [
    [-74.5, 42.8, 6.8],
    [-74.5, 35.8, 6.8],
    [-78.2, -18.2, -7.5],
    [-71.1, -46.5, -9.9],
    [79.7, 43.6, -1.0],
    [80.4, 9.9, -9.2],
    [81.2, -19.6, -15.4],
    [68.4, -46.3, -15.8],
  ];
  const importedDesign = {
    schema: 'eeg-electrode-design/1',
    coordinate_system: 'ernie_native_mm',
    unit: 'mm',
    name: 'Invalid-Spacing-8',
    xyz_mm: closePair8,
    region_indices: [0, 0, 0, 0, 1, 1, 1, 1],
  };

  for (const locale of ['zh-CN', 'en']) {
    const html = render(HeadPhotoPersonalizer, { importedDesign, importedSpacing: null }, locale);
    const txt = visibleText(html);
    assert.ok(
      txt.includes(
        locale === 'en'
          ? 'The spacing settings of the coordinate import are invalid; correct them above first.'
          : '坐标导入的电极间距设置无效，请先在上方修正。',
      ),
      locale,
    );
    // Must not mark spacing green at fallback 4.0 mm while importedSpacing === null.
    assert.doesNotMatch(html, /text-success[^>]*>\s*\d+\.\d+ mm/);
    // Both personalized montage export buttons must be disabled.
    const csvLabel = locale === 'en' ? 'Export Subject Montage CSV' : '导出个体专属电极坐标 CSV';
    const jsonLabel = locale === 'en' ? 'Export Subject Montage JSON' : '导出个体专属方案 JSON';
    for (const label of [csvLabel, jsonLabel]) {
      assert.match(html, new RegExp(`<button[^>]*disabled=""[^>]*>${label}</button>`), `${locale}: ${label}`);
    }
    if (locale === 'en') {
      assert.equal(txt.match(/[\u3400-\u9fff]/), null);
    }
  }

  // Anthropometric preset click + all three range sliders must reset photoSolved(false).
  const personalizerSrc = fs.readFileSync(path.join(root, 'features/personalize/head-photo-personalizer.tsx'), 'utf8');
  const anthroBlock = personalizerSrc.split("mode === 'anthropometric' ? (")[1].split(') : (')[0];
  assert.equal((anthroBlock.match(/setPhotoSolved\(false\);/g) ?? []).length, 4);

  // All four CoordinateImportFields pickers and both DataPriorPicker pickers clear input.value and guard stale async loads.
  const coordSrc = fs.readFileSync(path.join(root, 'features/decision/coordinate-import-fields.tsx'), 'utf8');
  assert.equal((coordSrc.match(/\.target\.value = '';/g) ?? []).length, 4);
  assert.equal((coordSrc.match(/if \(!mountedRef\.current \|\| seq !== loadSeqRef\.current\) return;/g) ?? []).length, 8);

  const priorPickerSrc = fs.readFileSync(path.join(root, 'features/data/data-prior-picker.tsx'), 'utf8');
  assert.equal((priorPickerSrc.match(/event\.target\.value = '';/g) ?? []).length, 2);
  assert.ok((priorPickerSrc.match(/\+\+loadSeqRef\.current/g) ?? []).length >= 6);
  assert.equal((priorPickerSrc.match(/if \(!mountedRef\.current \|\| seq !== loadSeqRef\.current\) return;/g) ?? []).length, 4);
  assert.ok(priorPickerSrc.includes('decompressGzipIfNeeded(file)'), 'DataPriorPicker streams File directly without file.arrayBuffer()');
  assert.equal(priorPickerSrc.includes('file.arrayBuffer()'), false);
});

await test('decompressGzipIfNeeded streams Blob and ArrayBuffer inputs into a fixed-length ArrayBuffer without retaining chunks', async () => {
  const occPeaks = parseFmriPeakTable('L_V1,-12,-88,2,6.5,18\nR_V1,14,-86,4,6.2,18');
  const nifti = buildSyntheticFmriNifti(occPeaks);

  // 1. Uncompressed .nii Blob passes through intact without spurious gzip failure.
  const rawBlob = new Blob([nifti]);
  const fromRawBlob = await decompressGzipIfNeeded(rawBlob);
  assert.equal(fromRawBlob.byteLength, nifti.byteLength);
  assert.equal(Buffer.compare(Buffer.from(fromRawBlob), Buffer.from(nifti)), 0);

  // 2. Multi-chunk .nii.gz payload (~2 MiB uncompressed) streams via ResizableArrayBuffer -> fixed-length ArrayBuffer.
  const largeBytes = new Uint8Array(2 * 1024 * 1024);
  largeBytes.set(new Uint8Array(nifti), 0);
  for (let i = nifti.byteLength; i < largeBytes.byteLength; i++) {
    largeBytes[i] = (i * 31 + (i >>> 7)) & 0xff;
  }
  const gzLarge = zlib.gzipSync(Buffer.from(largeBytes.buffer));
  const gzBlob = new Blob([gzLarge]);
  const unzipped = await decompressGzipIfNeeded(gzBlob, 4 * 1024 * 1024);
  assert.ok(unzipped instanceof ArrayBuffer);
  assert.equal(unzipped.resizable, false);
  assert.equal(unzipped.detached, false);
  assert.equal(unzipped.byteLength, largeBytes.byteLength);
  assert.equal(Buffer.compare(Buffer.from(unzipped), Buffer.from(largeBytes.buffer)), 0);
  assert.ok(niftiVolumeToDataPrior(unzipped, { statThreshold: 1.5 }).summary.activeSources > 0);

  // 3. Progressive-chunk-release fallback path (triggered when maxBytes is non-integer Infinity) produces identical bytes.
  const fallbackUnzipped = await decompressGzipIfNeeded(gzBlob, Number.POSITIVE_INFINITY);
  assert.equal(fallbackUnzipped.resizable, false);
  assert.equal(Buffer.compare(Buffer.from(fallbackUnzipped), Buffer.from(largeBytes.buffer)), 0);

  // 4. Size cap and corrupted gzip errors work identically on Blob inputs.
  await assert.rejects(() => decompressGzipIfNeeded(gzBlob, 64 * 1024), { message: NIFTI_DECOMPRESSED_TOO_LARGE });
  const corruptBlob = new Blob([Uint8Array.from([0x1f, 0x8b, 0x08, 0x00, 0xde, 0xad, 0xbe, 0xef])]);
  await assert.rejects(() => decompressGzipIfNeeded(corruptBlob), { message: NIFTI_GZIP_CORRUPTED });
});
