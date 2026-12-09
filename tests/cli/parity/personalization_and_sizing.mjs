// Node reference driver for tests/cli/test_personalization_and_sizing_parity.py:
// Executes the TypeScript implementations in webapp/lib/{fmri-prior,head-personalization,hardware-sizing,hardware-cad-exports}.ts
// and webapp/contracts/scientific-options.mjs, serializing exact outputs and error strings for byte-for-byte comparison
// against Python eeglayoutlab.core.*.
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import {
  dataPriorFromFile,
  normalizeDataPrior,
} from '../../../webapp/contracts/scientific-options.mjs';
import {
  DICTIONARY_ROI_SHARES,
  SCENARIO_PRIOR_PRESETS,
  buildSyntheticFmriNifti,
  decompressGzipIfNeeded,
  ernieCorticalToMni,
  exportScenarioDataPriorJson,
  niftiVolumeToDataPrior,
  parseFmriPeakTable,
  projectMniPeaksToDataPrior,
} from '../../../webapp/lib/fmri-prior.ts';
import { ERNIE_HEAD_MEASUREMENTS } from '../../../webapp/lib/head-measurements.ts';
import {
  ERNIE_CRANIAL_FRAME,
  ERNIE_FIT_REFERENCE,
  SUBJECT_HEAD_PRESETS,
  calibrateFromPhotoLandmarks,
  exportPersonalizedMontageCsv,
  exportPersonalizedMontageJson,
  morphLayoutToSubject,
} from '../../../webapp/lib/head-personalization.ts';
import {
  DEFAULT_HARDWARE_PARAMETERS,
  analyzeHardwareSizing,
  exportHardwareCadCsv,
  exportHardwareCadJson,
  withHardwareParameter,
} from '../../../webapp/lib/hardware-sizing.ts';
import {
  electrodeLocalFrame,
  exportHardwareOpenScad,
  hardwareCadFilename,
} from '../../../webapp/lib/hardware-cad-exports.ts';

const spec = JSON.parse(readFileSync(process.argv[2], 'utf8'));

const captureSync = (fn) => {
  try {
    return { ok: true, value: fn() };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
};

const captureAsync = async (fn) => {
  try {
    return { ok: true, value: await fn() };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
};

const b64ToArrayBuffer = (b64) => {
  const buf = Buffer.from(b64, 'base64');
  return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
};

// 1. fMRI & cognitive scenario prior reference results
const scenarioPresets = SCENARIO_PRIOR_PRESETS.map((p) => ({
  id: p.id,
  prior: p.prior,
  exported_json: exportScenarioDataPriorJson(p.prior, p.id),
}));

const fmriCases = spec.fmri_peak_tables.map((entry) => {
  const peaks = parseFmriPeakTable(entry.text);
  const projected = projectMniPeaksToDataPrior(peaks, {
    rho: entry.rho ?? undefined,
    length_mm: entry.length_mm === 'UNDEFINED' ? undefined : entry.length_mm,
    baselineFloor: entry.baseline_floor ?? undefined,
  });
  const niftiBuf = buildSyntheticFmriNifti(peaks);
  const niftiSha256 = createHash('sha256').update(new Uint8Array(niftiBuf)).digest('hex');
  const fromNifti = niftiVolumeToDataPrior(niftiBuf, {
    statThreshold: entry.stat_threshold ?? undefined,
    rho: entry.rho ?? undefined,
    length_mm: entry.length_mm === 'UNDEFINED' ? undefined : entry.length_mm,
  });
  return {
    name: entry.name,
    peaks,
    projected_prior: projected.prior,
    projected_active_sources: projected.summary.activeSources,
    projected_raw_scores: projected.summary.rawRegionScores,
    projected_json: exportScenarioDataPriorJson(
      projected.prior,
      entry.export_label === null ? undefined : (entry.export_label ?? entry.name),
    ),
    nifti_byte_length: niftiBuf.byteLength,
    nifti_sha256: niftiSha256,
    nifti_prior: fromNifti.prior,
    nifti_active_sources: fromNifti.summary.activeSources,
    nifti_raw_scores: fromNifti.summary.rawRegionScores,
    nifti_json: exportScenarioDataPriorJson(fromNifti.prior, `${entry.name}-nifti`),
  };
});

// 2. Head personalization reference results
const photoCalibrated = calibrateFromPhotoLandmarks(
  spec.photo_case.front,
  spec.photo_case.side,
  spec.photo_case.circumference_mm,
  spec.photo_case.label ?? undefined,
);

const personalizationCases = spec.personalization_cases.map((c) => {
  const preset =
    c.profile_kind === 'photo'
      ? photoCalibrated
      : SUBJECT_HEAD_PRESETS.find((p) => p.id === c.preset_id);
  const morphed = morphLayoutToSubject(
    c.xyz_mm,
    c.region_indices,
    preset,
    c.electrode_names ?? undefined,
    c.min_spacing_mm ?? undefined,
  );
  return {
    name: c.name,
    csv: exportPersonalizedMontageCsv(morphed),
    json: exportPersonalizedMontageJson(morphed, c.base_name ?? undefined),
  };
});

// 3. Hardware sizing & OpenSCAD reference results
const applyEdits = (edits) =>
  Object.entries(edits).reduce(
    (acc, [paramId, val]) => withHardwareParameter(acc, paramId, val),
    DEFAULT_HARDWARE_PARAMETERS,
  );

const hardwareCases = spec.hardware_cases.map((c) => {
  const params = applyEdits(c.edits);
  const report = analyzeHardwareSizing(c.xyz_mm, c.region_indices, {
    designName: c.design_name ?? undefined,
    sizingMode: c.sizing_mode ?? undefined,
    electrodeNames: c.electrode_names ?? undefined,
    parameters: params,
    minSpacingMm: c.min_spacing_mm ?? undefined,
  });
  return {
    name: c.name,
    filename_scad: hardwareCadFilename(report.sizingMode, 'scad'),
    csv: exportHardwareCadCsv(report),
    json: exportHardwareCadJson(report),
    scad_zh: exportHardwareOpenScad(report, 'zh-CN'),
    scad_en: exportHardwareOpenScad(report, 'en'),
    frames: report.electrodes.map((e) => electrodeLocalFrame(e, report)),
  };
});

// 4. Edge-case parity results (A2.1–A2.6, A3.1–A3.3)
const basePresetPrior = SCENARIO_PRIOR_PRESETS[0].prior;
const baseDoc = JSON.parse(exportScenarioDataPriorJson(basePresetPrior, 'edge-doc'));
const samplePeaks = parseFmriPeakTable('label,x,y,z,t,fwhm\nA,-12,-88,2,6.5,18');
const sampleNifti = buildSyntheticFmriNifti(samplePeaks);

const edgeCases = {
  fit_empty_object: captureSync(() => dataPriorFromFile({ ...baseDoc, fit: {} })),
  fit_null: captureSync(() => dataPriorFromFile({ ...baseDoc, fit: null })),
  fit_false: captureSync(() => dataPriorFromFile({ ...baseDoc, fit: false })),
  noise_model_empty_object: captureSync(() => normalizeDataPrior(basePresetPrior, { noiseModel: {} })),
  head_empty_object: captureSync(() => normalizeDataPrior(basePresetPrior, { head: {} })),
  peaks_fractional_length: captureSync(() => projectMniPeaksToDataPrior(samplePeaks, { length_mm: 15.5 })),
  nifti_fractional_length: captureSync(() => niftiVolumeToDataPrior(sampleNifti, { length_mm: 15.5 })),
  null_coords_coalesce: captureSync(() =>
    parseFmriPeakTable('{"peaks":[{"x":null,"x_mm":12,"y":null,"y_mm":-80,"z":null,"z_mm":4}]}'),
  ),
  null_stat_vs_t: captureSync(() =>
    parseFmriPeakTable('{"peaks":[{"x":12,"y":-80,"z":4,"stat":null,"t":5.5}]}'),
  ),
  null_fwhm_rejected: captureSync(() =>
    parseFmriPeakTable('{"peaks":[{"x":12,"y":-80,"z":4,"fwhm_mm":null}]}'),
  ),
  array_item_peak: captureSync(() => parseFmriPeakTable('[[10,20,30]]')),
  nested_array_mni_mm: captureSync(() => parseFmriPeakTable('{"peaks":[{"mni_mm":[[10],[20],[30]]}]}')),
  multi_member_gzip: await captureAsync(async () => {
    const ab = await decompressGzipIfNeeded(b64ToArrayBuffer(spec.edge_binaries.multi_member_gzip_b64));
    return ab.byteLength;
  }),
  nifti_nan_pixdim_qform: captureSync(() =>
    niftiVolumeToDataPrior(b64ToArrayBuffer(spec.edge_binaries.nifti_nan_pixdim_qform_b64)),
  ),
  nifti_nan_vox_offset: captureSync(() =>
    niftiVolumeToDataPrior(b64ToArrayBuffer(spec.edge_binaries.nifti_nan_vox_offset_b64)),
  ),
  nifti_inf_vox_offset: captureSync(() =>
    niftiVolumeToDataPrior(b64ToArrayBuffer(spec.edge_binaries.nifti_inf_vox_offset_b64)),
  ),
};

const out = {
  roi_shares: [...DICTIONARY_ROI_SHARES],
  cortical_sample_mni: spec.sample_native_points.map((pt) => ernieCorticalToMni(pt)),
  scenario_presets: scenarioPresets,
  fmri_cases: fmriCases,
  ernie_head_measurements: ERNIE_HEAD_MEASUREMENTS,
  ernie_cranial_frame: ERNIE_CRANIAL_FRAME,
  ernie_fit_reference: ERNIE_FIT_REFERENCE,
  photo_calibrated: photoCalibrated,
  personalization_cases: personalizationCases,
  hardware_cases: hardwareCases,
  edge_cases: edgeCases,
};

writeFileSync(process.argv[3], JSON.stringify(out));
