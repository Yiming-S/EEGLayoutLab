import { BUNDLE_SCHEMAS, type SavedRecord } from './local-library.ts';
import { defaultElectrodeNames, designCSV, exportDesign, exportValidRecordCoordinates, tryExportDesign, type ElectrodeDesign, type RecordCoordinates } from './design-decision.ts';
import { assessment } from './lab-workflow.ts';
import type { Locale } from './i18n/core.ts';
import type { CoordinateFile } from './bids-electrodes.ts';
import type { ErnieMniSurface } from './ernie-mni.ts';
import catalog from './i18n/exports-catalog.json' with { type: 'json' };
import { isShowcaseDisplayCopy, verifyShowcaseDisplayCopy } from './showcase-display-copy.ts';
import { declaredText, extensionMetricRows, formatMetricValue, hasExtensions, pluginNoise } from './extension-records.ts';

/** Coordinate files of the importable design: BIDS in the Ernie frame or in MNI152NLin6Asym, MNE `.elc`, EEGLAB `.sfp`. */
export type CoordinateExportKind = 'bids_files' | 'mni_files' | 'mne_elc' | 'eeglab_sfp';
export type LayoutExportKind = 'coordinates_csv' | 'design_json' | CoordinateExportKind | 'result_json' | 'report_md' | 'bundle_json';
export const COORDINATE_EXPORT_KINDS: readonly CoordinateExportKind[] = ['bids_files', 'mni_files', 'mne_elc', 'eeglab_sfp'];
export const isCoordinateExportKind = (kind: LayoutExportKind): kind is CoordinateExportKind =>
  (COORDINATE_EXPORT_KINDS as readonly string[]).includes(kind);
export type ExportFile = { filename: string; content: string; mime: string };
export type ReproducibilityBundle = {
  schema: (typeof BUNDLE_SCHEMAS)[number]; record_id: string; record: SavedRecord;
  [key: string]: unknown;
};
const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const fileId = (id: string) => id.replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 12) || 'record';
const json = (value: unknown) => JSON.stringify(value, null, 2) + '\n';
const plain = (value: string) => value.replace(/[\r\n|]/g, ' ').replace(/[\\`*_{}[\]<>]/g, '\\$&');

/** Read-only serialization. Coordinates are never repaired, reordered or padded.
 * The importable design (layout JSON, CSV and the coordinate files) is any layout `validateDesign` accepts: 64 balanced
 * electrodes, or 8 to 63 with at least 2 per region (plan 0005 slice 4), with the record's electrode names. A layout of
 * 8 to 63 points without names (a search result, a bare evaluation) takes the nearest unused 10-05 labels; a 64-point
 * one keeps its files unchanged (E1 … E64). */
export function layoutExportAvailability(record: SavedRecord): {
  coordinates: RecordCoordinates | null;
  design: ElectrodeDesign | null;
  csvReason: string | null;
  reason: string | null;
} {
  if (record.status !== 'completed' || !record.layout) {
    return { coordinates: null, design: null, csvReason: catalog.exports_no_layout.source, reason: catalog.exports_no_layout.source };
  }
  try {
    const exported = exportDesign(record);
    const design = exported.electrode_names || exported.xyz_mm.length === 64 ? exported
      : { ...exported, electrode_names: defaultElectrodeNames(exported.xyz_mm) };
    return { coordinates: design, design, csvReason: null, reason: null };
  } catch {
    const coordinates = exportValidRecordCoordinates(record);
    // A 64-point layout keeps its messages; another count is described by the 8–64 format.
    const full = Array.isArray(record.layout.xyzMm) && record.layout.xyzMm.length === 64;
    const bad = (full ? catalog.exports_bad_design : catalog.exports_bad_design_k).source;
    return {
      coordinates,
      design: null,
      csvReason: coordinates ? null : bad,
      reason: coordinates ? (full ? catalog.exports_design_64_only : catalog.exports_design_k_invalid).source : bad,
    };
  }
}

/**
 * The coordinates a saved layout's page draws in its 2D figure, whose names also label its 3D head: the record's valid
 * coordinates, else for 8 to 63 points its importable design (a design evaluation whose count or allocation no search
 * makes). A layout of 8 to 63 points without names takes the default labels its exports carry (the nearest unused
 * 10-05 labels, as `layoutExportAvailability` gives them), which the electrode editor also gives a K parent's slots
 * (plan 0005 slice 7); a 64-point layout keeps its names or none (E1 … E64).
 */
export function layoutPageCoordinates(record: SavedRecord): Pick<RecordCoordinates, 'xyz_mm' | 'region_indices' | 'electrode_names'> | null {
  const layout = record.status === 'completed' ? record.layout : null;
  const coords = exportValidRecordCoordinates(record) ?? (layout && layout.xyzMm.length < 64 ? tryExportDesign(record) : null);
  if (!coords) return null;
  const names = coords.electrode_names ?? (coords.xyz_mm.length < 64 ? defaultElectrodeNames(coords.xyz_mm) : undefined);
  return { xyz_mm: coords.xyz_mm, region_indices: coords.region_indices, ...(names ? { electrode_names: names } : {}) };
}

/** The names a saved layout's page gives its points (`layoutPageCoordinates`), when there is one for every point. */
export function savedLayoutNames(record: SavedRecord): string[] | undefined {
  const names = layoutPageCoordinates(record)?.electrode_names;
  return names && names.length === record.layout?.xyzMm?.length ? names : undefined;
}

const coordinateMime = (name: string) => name.endsWith('.tsv') ? 'text/tab-separated-values;charset=utf-8'
  : name.endsWith('.json') ? 'application/json' : 'text/plain;charset=utf-8';

/**
 * The coordinate files of a saved layout's importable design, as the coordinate evaluation exports them
 * (`bids-electrodes.ts`, `montage-files.ts`): its points in order, its region labels and its electrode names (those of
 * `layoutExportAvailability`). Each file name starts with the record's stem, so the BIDS files keep one prefix. The
 * MNI files read the Ernie–MNI mapping (`surface`) only when asked; the exporters load on first use.
 */
export async function layoutCoordinateFiles(record: SavedRecord, kind: CoordinateExportKind,
  surface?: () => Promise<ErnieMniSurface>): Promise<ExportFile[]> {
  const availability = layoutExportAvailability(record);
  if (!availability.design) throw new Error(availability.reason ?? catalog.exports_bad_design.source);
  const design = availability.design;
  let files: CoordinateFile[];
  if (kind === 'bids_files') files = (await import('./bids-electrodes.ts')).exportBIDSElectrodes(design);
  else if (kind === 'mni_files') {
    const [bids, mni] = await Promise.all([import('./bids-electrodes.ts'), surface ? null : import('./ernie-mni.ts')]);
    files = bids.exportMniBIDSElectrodes(design, await (surface ?? mni!.loadErnieMniSurface)());
  } else {
    const montage = await import('./montage-files.ts');
    files = [kind === 'mne_elc' ? montage.exportMneElc(design) : montage.exportEeglabSfp(design)];
  }
  const stem = `eeg-${fileId(record.id)}_`;
  return files.map(file => ({ filename: stem + file.name, content: file.text, mime: coordinateMime(file.name) }));
}

export function layoutSummaryMarkdown(record: SavedRecord, ar: number, locale: Locale = 'zh-CN', generatedAt = new Date().toISOString()) {
  const t = (key: keyof typeof catalog) => locale === 'en' ? catalog[key].en : catalog[key].source;
  const missing = t('exports_unknown');
  const percent = (value: unknown) => finite(value) ? `${(100 * value).toFixed(2)}%` : missing;
  const number = (value: unknown, unit = '') => finite(value) ? `${value.toFixed(2)}${unit ? ' ' + unit : ''}` : missing;
  const thresholdValid = finite(ar) && ar > 0 && ar <= 100;
  const state = record.status === 'completed' && thresholdValid ? assessment(record.metrics, ar).state : 'undefined';
  const decision = t(state === 'pass' ? 'exports_pass' : state === 'fail' ? 'exports_fail' : 'exports_unknown');
  const row = (key: keyof typeof catalog, value: string) => `| ${t(key)} | ${value} |`;
  const m = record.metrics;
  return [
    `# ${t('exports_report_title')}`, '', t('exports_report_basis'), '',
    `- ${t('exports_report_time')}: ${plain(generatedAt)}`,
    `- ${t('exports_record_name')}: ${plain(record.label)}`,
    `- ${t('exports_record_id')}: ${plain(record.id)}`,
    `- ${t('exports_dataset')}: ${plain(record.dataset_id)}`,
    `- ${t('exports_status')}: ${plain(record.status)}`,
    `- ${t('exports_saved')}: ${record.finished_at ? plain(record.finished_at) : missing}`, '',
    `## ${t('exports_geometry')}`, '',
    `- ${t('exports_count')}: ${record.layout?.xyzMm.length ?? missing}`,
    `- ${t('exports_regions')}: ${record.region_count}`,
    `- ${t('exports_frame')}: ${record.layout ? t('exports_frame_value') : missing}`,
    `- ${t('exports_region_area')}: ${number(record.geometry?.union_area_cm2, 'cm²')}`,
    `- ${t('exports_area_cap')}: ${number(record.area_cap_cm2, 'cm²')}`,
    `- ${t('exports_radius_cap')}: ${number(record.radius_cap_mm, 'mm')}`,
    `- ${t('exports_spacing')}: ${number(record.spacing_mm, 'mm')}`,
    `- ${t('exports_measured_spacing')}: ${number(record.geometry?.minimum_chord_distance_mm, 'mm')}`, '',
    `## ${t('exports_metrics')}`, '',
    `- ${t('exports_requirement')}: ${thresholdValid ? `${ar}%` : missing}`,
    `- ${t('exports_assessment')}: ${decision}`, '', t('exports_rule'), '',
    `| ${t('exports_metric_column')} | ${t('exports_value_column')} |`, '| --- | ---: |',
    row('exports_field', percent(m?.field_relative)),
    row('exports_sensitivity', percent(m?.sensitivity_tail)),
    row('exports_localization', percent(m?.localization_relative)),
    row('exports_absolute', percent(m?.field_absolute)),
    row('exports_baseline_absolute', percent(m?.reference_field_absolute)),
    row('exports_median', number(m?.median_mm, 'mm')),
    row('exports_p90', number(m?.p90_mm, 'mm')),
    row('exports_baseline_median', number(m?.reference_median_mm, 'mm')), '',
    ...pluginReport(record, locale, t),
    t('exports_field_definition'), '', t('exports_field_reading'), '', t('exports_field_estimator_note'), '',
    t('exports_metric_scope'), '', `## ${t('exports_provenance')}`, '', t('exports_provenance_note'), '',
    // Four-backtick fences keep any literal triple-backtick source strings inside the data block.
    '````json', json(record.provenance).trimEnd(), '````', '',
    `### ${t('exports_request')}`, '', '````json', json(record.request).trimEnd(), '````', '',
  ].join('\n');
}

/**
 * The plugins of a `design-evaluation/3` record (plan 0006, slice 6), from what it stores: the noise plugin, said to
 * change the localization scores only (and the noise power, when it declares `changes_power`), and each metric output
 * with its declared label, unit and direction. No lines for any other record, whose report keeps its bytes.
 */
function pluginReport(record: SavedRecord, locale: Locale, t: (key: keyof typeof catalog) => string): string[] {
  if (!hasExtensions(record)) return [];
  const noise = pluginNoise(record);
  const metrics = extensionMetricRows(record, locale);
  const direction = { max: 'exports_direction_max', min: 'exports_direction_min', none: 'exports_direction_none' } as const;
  return [
    `## ${t('exports_plugins')}`, '',
    ...(noise ? [
      `- ${t('exports_plugin_noise')}: ${plain(declaredText(noise.summary?.label, locale) || noise.model.id)} (${plain(noise.model.id)})`,
      `- ${t('exports_plugin_identity')}: ${plain(noise.summary?.identity_sha256 ?? '')}`, '',
      t('exports_plugin_noise_scope'), '',
      ...(noise.summary?.calibration === 'changes_power' ? [t('exports_plugin_changes_power'), ''] : []),
    ] : []),
    ...(metrics.length ? [
      `| ${t('exports_plugin_metric_column')} | ${t('exports_value_column')} | ${t('exports_direction_column')} |`, '| --- | ---: | --- |',
      ...metrics.map(row => `| ${plain(row.label)} | ${plain(formatMetricValue(row.value, row.unit))} | ${t(direction[row.direction])} |`), '',
    ] : []),
  ];
}

export function layoutCoordinatesCsvFile(record: SavedRecord): ExportFile {
  const { coordinates, csvReason } = layoutExportAvailability(record);
  if (!coordinates) throw new Error(csvReason ?? catalog.exports_bad_design.source);
  return { filename: `eeg-${fileId(record.id)}-coordinates.csv`, mime: 'text/csv;charset=utf-8', content: designCSV(coordinates) + '\n' };
}

export function layoutExportFile(record: SavedRecord, kind: Exclude<LayoutExportKind, 'bundle_json' | CoordinateExportKind>, ar: number, locale: Locale = 'zh-CN'): ExportFile {
  if (kind === 'coordinates_csv') return layoutCoordinatesCsvFile(record);
  const stem = `eeg-${fileId(record.id)}`;
  if (kind === 'result_json') return { filename: `${stem}-result.json`, mime: 'application/json', content: json(record) };
  if (kind === 'report_md') return { filename: `${stem}-report-${locale}.md`, mime: 'text/markdown;charset=utf-8', content: layoutSummaryMarkdown(record, ar, locale) };
  const availability = layoutExportAvailability(record);
  if (!availability.design) throw new Error(availability.reason ?? catalog.exports_bad_design.source);
  return { filename: `${stem}-layout.json`, mime: 'application/json', content: json(availability.design) };
}

/** Invoked only by the export click handler. This endpoint packages existing records. */
export async function fetchReproducibilityBundle(record: SavedRecord, fetcher: typeof fetch = fetch, signal?: AbortSignal): Promise<ExportFile> {
  if (!/^[a-f0-9]{64}$/.test(record.id)) throw new Error(catalog.exports_invalid_id.source);
  const annotation = record.electrode_annotation?.id;
  const response = await fetcher(`/api/local-compute/library/${record.id}/bundle${annotation ? '?annotation_id=' + encodeURIComponent(annotation) : ''}`, { method: 'GET', cache: 'no-store', signal });
  if (!response.ok) throw new Error(catalog.exports_bundle_failed.source);
  const value: unknown = await response.json();
  if (!value || typeof value !== 'object') throw new Error(catalog.exports_bundle_mismatch.source);
  if (isShowcaseDisplayCopy(value)) {
    await verifyShowcaseDisplayCopy(value, record);
    return { filename: `eeg-${fileId(record.id)}-display-copy.json`, mime: 'application/json', content: json(value) };
  }
  const bundle = value as ReproducibilityBundle;
  if (!(BUNDLE_SCHEMAS as readonly unknown[]).includes(bundle.schema) || bundle.record_id !== record.id ||
      bundle.record?.id !== record.id || bundle.record?.dataset_id !== record.dataset_id) throw new Error(catalog.exports_bundle_mismatch.source);
  return { filename: `eeg-${fileId(record.id)}-reproducibility.json`, mime: 'application/json', content: json(bundle) };
}
