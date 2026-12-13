import type { SavedRecord } from './local-library';
import type { XYZ } from '../../contracts/layout';
import { defaultElectrodeNames } from './design-decision.ts';
import { layoutSpacingMm, type SpacingMm } from './spacing.ts';
export type { XYZ } from '../../contracts/layout';
export type Slot = { bank_index: number; enabled: boolean };
export type EditorRequest = {
  action: 'evaluate';
  parent_id: string;
  parent_digest: string;
  seed: 2026;
  slots: Slot[];
};
export type EditorDomain = {
  parent: SavedRecord;
  original_indices: number[];
  regions: { bank_indices: number[]; xyz_mm: XYZ[] }[];
};
export type EditorMetrics = {
  field_relative: number;
  field_absolute: number;
  sensitivity_tail: number | null;
  localization_relative: number | null;
  median_mm: number | null;
  p90_mm: number | null;
  conditional_global?: number | null;
  localization_unavailable?: string | null;
};
export type EditorResult = {
  /** 0.x wrote `/1`; 1.0 writes `/2` (phase 4, slice 14), whose request names its parent by id as before. */
  schema: 'electrode-editor/1' | 'electrode-editor/2';
  request: EditorRequest;
  status: 'completed';
  electrode_count: number;
  active_regions: number;
  declared_regions: number;
  baseline: EditorMetrics;
  parent_metrics: EditorMetrics;
  edited_metrics: EditorMetrics;
  active_slots: number[];
  evaluated_xyz_mm: XYZ[];
  region_indices: number[];
  minimum_distance_mm: number;
  provenance: Record<string, unknown>;
};
export type EditorJob = {
  id: string;
  /** Server FIFO position while queued; 1 means next to start. */
  queue_position?: number;
  key: string;
  status: string;
  progress: number;
  message: string;
  cached: boolean;
  parent_digest?: string;
  result?: EditorDomain | EditorResult;
};
export type EditorRecord = {
  key: string;
  protocol: string;
  finished_at: string;
  parent_label: string;
  parent_id: string;
  electrode_count: number;
  active_regions: number;
  metrics: EditorMetrics;
  request: EditorRequest;
};
/**
 * The minimum spacing an edit keeps (plan 0005 slice 9): the parent's own, a radius-search parent's request value or
 * 4 mm. The editor request names no spacing; the service reads it from the parent too.
 */
export const editorSpacingMm = (domain: Pick<EditorDomain, 'parent'> | null | undefined): SpacingMm => layoutSpacingMm(domain?.parent);
export const initialSlots = (domain: EditorDomain): Slot[] =>
  domain.original_indices.map((bank_index) => ({ bank_index, enabled: true }));
/** One stable slot per electrode of the parent, in the parent's order: 8 to 64 (plan 0005 slice 7). */
export const slotCount = (domain: Pick<EditorDomain, 'original_indices'>) =>
  domain.original_indices.length;
/**
 * A layout the editor takes as its parent (plan 0005 slice 7), as the service lists them
 * (`/api/electrode-editor/parents`): a completed strict-area or radius-search layout of 8 to 64 electrodes with saved
 * region boundaries, searched under independent noise without a data prior.
 */
export function canEditRecord(record: SavedRecord | null | undefined) {
  const count = record?.layout?.xyzMm.length ?? 0;
  return (
    !!record &&
    record.status === 'completed' &&
    count >= 8 &&
    count <= 64 &&
    ['strict_area', 'cache'].includes(record.dataset_id) &&
    !!record.layout?.regionPatchVertexIndices?.length &&
    !record.request?.noise_model &&
    !record.request?.data_prior &&
    // A search on another head scores on that head; the editor evaluates on Ernie (plan 0005 slice 15).
    !record.request?.head_id && !record.request?.design_head_ids?.length
  );
}
const validNames = (names: unknown, count: number): names is string[] =>
  Array.isArray(names) &&
  names.length === count &&
  names.every((name) => typeof name === 'string' && !!name.trim()) &&
  new Set(names).size === count;
/**
 * The names of a parent's slots, in its order. A 64-point parent has none: its slots keep their numbers (E01 … E64).
 * A parent of 8 to 63 takes the names its layout's page shows: the saved names it was read with (`saved`), else the
 * nearest unused 10-05 labels of its coordinates (`defaultElectrodeNames`). A slot keeps its name when it moves.
 */
export function editorSlotNames(
  domain: EditorDomain,
  saved?: readonly string[] | null,
): string[] | null {
  const count = slotCount(domain);
  if (count === 64) return null;
  if (validNames(saved, count)) return [...saved];
  const xyz = domain.parent.layout?.xyzMm;
  const points = pointMap(domain);
  return defaultElectrodeNames(
    xyz?.length === count
      ? xyz
      : domain.original_indices.map((bank_index) => points.get(bank_index)!),
  );
}
/** A slot's label: its name, or for a 64-point parent its two-digit number. */
export const slotLabel = (names: readonly string[] | null, slot: number) =>
  names?.[slot] ?? 'E' + String(slot + 1).padStart(2, '0');
/** A slot's accessible name: its name, or for a 64-point parent E1 … E64. */
export const slotAccessibleName = (
  names: readonly string[] | null,
  slot: number,
) => names?.[slot] ?? `E${slot + 1}`;
/** The edited layout's names: those of its active slots, in slot order; none for a 64-point parent. */
export const editedNames = (
  result: Pick<EditorResult, 'active_slots'>,
  names: readonly string[] | null,
) => (names ? result.active_slots.map((slot) => names[slot]) : null);
/**
 * The evaluation's JSON export: the result as the service returned it, with the active slots' names for a parent of
 * 8 to 63 electrodes. A 64-point parent's export keeps its bytes.
 */
export function editorResultJSON(
  result: EditorResult,
  names: readonly string[] | null,
) {
  const active = editedNames(result, names);
  return JSON.stringify(
    active ? { ...result, electrode_names: active } : result,
    null,
    2,
  );
}
export const slotKey = (slots: Slot[]) => JSON.stringify(slots);
export const pointMap = (domain: EditorDomain) =>
  new Map(
    domain.regions.flatMap((r) =>
      r.bank_indices.map((b, i) => [b, r.xyz_mm[i]] as const),
    ),
  );
export function draftError(
  slots: Slot[],
  domain: EditorDomain,
): 'count' | 'region' | 'spacing' | null {
  if (
    !Array.isArray(slots) ||
    slots.length !== slotCount(domain) ||
    slots.some(
      (s) =>
        !s || typeof s.enabled !== 'boolean' || !Number.isInteger(s.bank_index),
    ) ||
    slots.filter((s) => s.enabled).length < 2
  )
    return 'count';
  const regions = domain.parent.layout!.regionIndices;
  if (
    slots.some(
      (s, i) => !domain.regions[regions[i]].bank_indices.includes(s.bank_index),
    )
  )
    return 'region';
  const points = pointMap(domain),
    active = slots
      .filter((s) => s.enabled)
      .map((s) => points.get(s.bank_index)!),
    spacing = editorSpacingMm(domain);
  for (let i = 0; i < active.length; i++)
    for (let j = i + 1; j < active.length; j++)
      if (Math.hypot(...active[i].map((v, k) => v - active[j][k])) < spacing - 1e-7)
        return 'spacing';
  return null;
}
export type EditHistory = { past: Slot[][]; present: Slot[]; future: Slot[][] };
export function editHistory(
  h: EditHistory,
  action: 'undo' | 'redo' | Slot[],
): EditHistory {
  if (action === 'undo')
    return h.past.length
      ? {
          past: h.past.slice(0, -1),
          present: h.past.at(-1)!,
          future: [h.present, ...h.future],
        }
      : h;
  if (action === 'redo')
    return h.future.length
      ? {
          past: [...h.past, h.present],
          present: h.future[0],
          future: h.future.slice(1),
        }
      : h;
  if (slotKey(action) === slotKey(h.present)) return h;
  return {
    past: [...h.past, h.present].slice(-50),
    present: action.map((s) => ({ ...s })),
    future: [],
  };
}
export const editorLink = (parent: string, ar: number) =>
  `/electrodes?parent=${encodeURIComponent(parent)}&ar=${ar}`;
/**
 * The editor's address for a parent read with saved electrode names (`annotation_id`, as a layout's page has it):
 * only a parent of 8 to 63 electrodes carries them; a 64-point parent keeps its link.
 */
export const editorNamesParameter = (
  count: number,
  annotation: string | null | undefined,
) =>
  count < 64 && annotation && /^[a-f0-9]{64}$/.test(annotation)
    ? '&annotation_id=' + annotation
    : '';
