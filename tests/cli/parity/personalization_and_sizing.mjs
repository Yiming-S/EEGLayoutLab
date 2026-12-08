// Node reference driver for tests/cli/test_personalization_and_sizing_parity.py:
// Executes the TypeScript implementations in webapp/lib/{fmri-prior,head-personalization,hardware-sizing,hardware-cad-exports}.ts
// and serializes exact outputs and exported strings for byte-for-byte comparison against Python eeglayoutlab.core.*.
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import {
  DICTIONARY_ROI_SHARES,
  SCENARIO_PRIOR_PRESETS,
  buildSyntheticFmriNifti,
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
} from '../../../webapp/lib/hardware-cad-exports.ts';

const spec = JSON.parse(readFileSync(process.argv[2], 'utf8'));

// 1. fMRI & cognitive scenario prior reference results
const scenarioPresets = SCENARIO_PRIOR_PRESETS.map((p) => ({
  id: p.id,
  prior: p.prior,
  exported_json: exportScenarioDataPriorJson(p.prior, p.id),
}));

const fmriCases = spec.fmri_peak_tables.map((entry) => {
  const peaks = parseFmriPeakTable(entry.text);
  const projected = projectMniPeaksToDataPrior(peaks, {
    rho: entry.rho,
    length_mm: entry.length_mm,
    baselineFloor: entry.baseline_floor,
  });
  const niftiBuf = buildSyntheticFmriNifti(peaks);
  const niftiSha256 = createHash('sha256').update(new Uint8Array(niftiBuf)).digest('hex');
  const fromNifti = niftiVolumeToDataPrior(niftiBuf, {
    statThreshold: entry.stat_threshold,
    rho: entry.rho,
    length_mm: entry.length_mm,
  });
  return {
    name: entry.name,
    peaks,
    projected_prior: projected.prior,
    projected_active_sources: projected.summary.activeSources,
    projected_raw_scores: projected.summary.rawRegionScores,
    projected_json: exportScenarioDataPriorJson(projected.prior, entry.name),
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
  spec.photo_case.label,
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
    c.min_spacing_mm,
  );
  return {
    name: c.name,
    csv: exportPersonalizedMontageCsv(morphed),
    json: exportPersonalizedMontageJson(morphed, c.base_name),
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
    designName: c.design_name,
    sizingMode: c.sizing_mode,
    electrodeNames: c.electrode_names ?? undefined,
    parameters: params,
    minSpacingMm: c.min_spacing_mm,
  });
  return {
    name: c.name,
    csv: exportHardwareCadCsv(report),
    json: exportHardwareCadJson(report),
    scad: exportHardwareOpenScad(report),
    frames: report.electrodes.map((e) => electrodeLocalFrame(e, report)),
  };
});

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
};

writeFileSync(process.argv[3], JSON.stringify(out));
