import type { ComputedLayout, ComputeRequest, ComputeResult, DataPrior } from './local-compute';
import type { CoordinateSourceMetadata } from '../contracts/coordinate-source';
import type { RobustnessSummary } from './design-robustness';
import type { ExtensionMetrics, ExtensionSummary, PluginNoiseModel } from './extension-records';

export type SavedSummary = {
  id: string;
  dataset_id: 'cache' | 'strict_area' | 'offline_radius' | 'historical_area' | 'design_evaluation' | LegacyDataset;
  label: string;
  region_count: number;
  mode: string;
  status: 'completed' | 'no_layout';
  compatible: boolean;
  request: ComputeRequest | null;
  radius_cap_mm?: number;
  area_cap_cm2?: number;
  spacing_mm: number;
  finished_at?: string;
  metrics: ComputeResult['metrics'];
  /** A coordinate evaluation can have measured spacing without a known search area. */
  geometry: Partial<NonNullable<ComputeResult['geometry']>> | null | undefined;
  /** Saved coordinate evaluations outside the default protocol (absent for the default). */
  evaluation_condition?: EvaluationCondition;
  /** Saved coordinate evaluations that also ran the session-robustness protocol. */
  robustness?: RobustnessSummary;
  /** Digest of the coordinates and region assignment; records of one layout share it (library list only). */
  layout_key?: string;
  /**
   * The points of a coordinate evaluation of 8 to 63 electrodes (library list only, Python service, plan 0005 slice 4):
   * its summary has no request and no layout to count. Absent for 64 points and for every other record.
   */
  electrode_count?: number;
  /** The workspace's label of the record (client/record-labels.ts joins it; the service's records have none). */
  record_label?: RecordLabel;
  /**
   * A coordinate evaluation whose request selected a plugin (`design-evaluation/3`, plan 0006 slice 6): each plugin's
   * declared label, identity and calibration or outputs, then the metric plugins' values (lib/extension-records.ts).
   */
  extensions?: Record<string, ExtensionSummary>;
  extension_metrics?: ExtensionMetrics;
};
/** A record's scenario preset and user-given name (`W/annotations/record-labels/<id>.json`). */
export type RecordLabel = { record_id: string; preset_id?: string; name?: string; updated_at: string };
export type EvaluationCondition = { noise_model?: ComputeRequest['noise_model'] | PluginNoiseModel; conductivity_scenario?: string; head_id?: string; data_prior?: DataPrior };
/**
 * The versions read of the formats a record is exchanged in (phase 4, slice 14): 0.x wrote the first of each, 1.0
 * writes the second. A reproducibility bundle (`GET /api/local-compute/library/<id>/bundle`) and an electrode-name
 * annotation name their record by id.
 */
export const BUNDLE_SCHEMAS = ['eeg-reproducibility-bundle/1', 'eeg-reproducibility-bundle/2'] as const;
export const ANNOTATION_SCHEMAS = ['eeg-electrode-annotation/1', 'eeg-electrode-annotation/2'] as const;
export type ElectrodeAnnotation = { schema: (typeof ANNOTATION_SCHEMAS)[number]; id: string; record_id: string; request_sha256: string; electrode_names: string[]; source_metadata?: CoordinateSourceMetadata };
export type SavedRecord = SavedSummary & { layout: ComputedLayout | null; provenance: Record<string, unknown>; electrode_annotation?: ElectrodeAnnotation };
export type LocalLibrary = {
  schema: 'local-data-library/1';
  datasets: Array<{ id: SavedSummary['dataset_id']; label: string; note: string; count: number }>;
  records: SavedSummary[];
  warnings: string[];
  electrode_annotations?: ElectrodeAnnotation[];
};

export function recordAnnotationId(href: string, recordId: string | null | undefined) {
  if (!recordId) return undefined;
  const q = new URL(href, 'http://localhost').searchParams;
  const value = q.get('annotation_record') === recordId ? q.get('annotation_id') :
    q.get('a') === recordId ? q.get('annotation_a') : q.get('b') === recordId ? q.get('annotation_b') :
    q.get('record') === recordId || q.get('id') === recordId || q.get('parent') === recordId ? q.get('annotation_id') : null;
  return value && /^[a-f0-9]{64}$/.test(value) ? value : undefined;
}

/** A listed record's electrode count: a coordinate evaluation of 8 to 63 points says it, a search its request; else 64. */
export function listedElectrodeCount(record: Pick<SavedSummary, 'request' | 'electrode_count'>): number {
  return record.electrode_count ?? record.request?.electrode_count ?? 64;
}

/** The fewest electrodes signal simulation takes (plan 0005 slice 8); the most is 64. */
export const MIN_SIMULATION_ELECTRODES = 8;

/**
 * Whether signal simulation takes the record, as the service lists them (`/api/source-reception/layouts`): a completed
 * layout searched or evaluated under the default protocol (independent noise, no data prior, no other evaluation
 * condition, on Ernie: a search on another head is not taken, plan 0005 slice 15) of 8 to 64 electrodes (slice 8). A search's layout has the count its request names (64 without
 * one); a coordinate evaluation has 8 to 64 points.
 */
export function canSimulateRecord(record: SavedRecord | null | undefined) {
  // The simulation server rejects layouts searched or evaluated outside the default protocol.
  const count = record?.layout?.xyzMm.length ?? 0;
  return !!record && record.status === 'completed' &&
    ['cache', 'strict_area', 'design_evaluation'].includes(record.dataset_id) &&
    count >= MIN_SIMULATION_ELECTRODES && count <= 64 &&
    (record.dataset_id === 'design_evaluation' || count === (record.request?.electrode_count ?? 64)) &&
    !record.request?.noise_model && !record.request?.data_prior && !record.request?.head_id &&
    !record.request?.design_head_ids?.length && !record.evaluation_condition;
}

/**
 * The records of 0.x (phase 4, slice 12): the radius searches and coordinate evaluations 0.x saved below its scientific
 * root, which the service lists as it reads them. They are opened, compared, exported and cited as saved; none is an
 * edit parent, a simulation layout, a study source or the start of a condition or offset test, and a search's request
 * may be restored in the design page as a new computation's.
 */
export const LEGACY_DATASETS = ['legacy_radius', 'legacy_design_evaluation'] as const;
export type LegacyDataset = (typeof LEGACY_DATASETS)[number];
export const isLegacyRecord = (record: Pick<SavedSummary, 'dataset_id'> | null | undefined) =>
  !!record && (LEGACY_DATASETS as readonly string[]).includes(record.dataset_id);
/** The dataset of this version a record's titles, labels and spacing read as: a record of 0.x as the kind it is. */
export function shownDataset(id: SavedSummary['dataset_id']) {
  return id === 'legacy_radius' ? 'cache' : id === 'legacy_design_evaluation' ? 'design_evaluation' : id;
}

export function designLink(record: SavedSummary, ar = 90) {
  // A historical record may supply parameters, never a current cache result.
  return shownDataset(record.dataset_id) === 'cache' && record.request && !record.request.design_head_ids?.length
    ? `/design?saved=${record.id}&ar=${ar}` : null;
}
