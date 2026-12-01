/**
 * Record labels (plan 0005, slice 2): the scenario preset a saved record was computed with and a name the user gives
 * it, kept by the service in the workspace (`GET /api/record-labels`, `PATCH /api/record-labels/<id>`), outside every
 * key. The library reads stay the service's own; `readLibrary` and `readLibraryRecord` join the labels to them by
 * record id, so every title (lib/i18n/records.ts) can show them. A service without labels (the frozen Node host)
 * gives none.
 */
import { apiJson, sessionToken, type ApiOptions } from './task-client.ts';
import type { LocalLibrary, RecordLabel, SavedRecord, SavedSummary } from '../lib/local-library';

export const RECORD_LABELS_SCHEMA = 'eeglayoutlab-record-labels/1';
export const RECORD_NAME_UNITS = 120;
type Labels = Record<string, RecordLabel>;

/** The workspace's labels by record id; none when the service has none or cannot read them. */
export async function readRecordLabels(signal?: AbortSignal | null): Promise<Labels> {
  try {
    const value = await apiJson<{ schema?: string; labels?: Labels }>('/api/record-labels', { signal, errorMessage: '记录名称未载入' });
    return value.schema === RECORD_LABELS_SCHEMA && value.labels && typeof value.labels === 'object' ? value.labels : {};
  } catch (error) {
    if (signal?.aborted) throw error;
    return {};
  }
}

/** Sent on `window` once a label is saved, so a view holding its own copy of the record (the site header) shows it. */
export const RECORD_LABEL_EVENT = 'eeglayoutlab:record-label';
export type RecordLabelChange = { recordId: string; label: RecordLabel | null };

/** The record with this label, or with none when it is null. */
export function relabelled<T extends SavedSummary>(record: T, label: RecordLabel | null): T {
  return { ...record, record_label: label ?? undefined };
}

export function withRecordLabel<T extends SavedSummary>(record: T, labels: Labels): T {
  const label = labels[record.id];
  return label ? { ...record, record_label: label } : record;
}

/**
 * How long a library read may take. The service's first listing after a start reads every saved record (about 0.1 s
 * for each design evaluation), which passes apiJson's 15 s default on a root with a few hundred evaluations, so
 * every page's first read failed until a reload; later listings take under a second. A first read of one record
 * refreshes the whole library the same way (15.2-15.9 s on the QA root), so it has the same limit.
 */
export const LIBRARY_TIMEOUT_MS = 60_000;

/** `GET /api/local-compute/library` with the labels joined to its records. */
export async function readLibrary(options: ApiOptions = {}): Promise<LocalLibrary> {
  const [library, labels] = await Promise.all([
    apiJson<LocalLibrary>('/api/local-compute/library', { ...options, timeoutMs: options.timeoutMs ?? LIBRARY_TIMEOUT_MS }),
    readRecordLabels(options.signal),
  ]);
  return Array.isArray(library?.records) ? { ...library, records: library.records.map(record => withRecordLabel(record, labels)) } : library;
}

/** `GET /api/local-compute/library/<id>[?annotation_id=…]` with its label joined. */
export async function readLibraryRecord(id: string, options: ApiOptions = {}, annotationId?: string): Promise<{ record: SavedRecord }> {
  const query = annotationId ? '?annotation_id=' + encodeURIComponent(annotationId) : '';
  const [value, labels] = await Promise.all([
    apiJson<{ record: SavedRecord }>('/api/local-compute/library/' + id + query, { ...options, timeoutMs: options.timeoutMs ?? LIBRARY_TIMEOUT_MS }),
    readRecordLabels(options.signal),
  ]);
  return value?.record ? { ...value, record: withRecordLabel(value.record, labels) } : value;
}

/** Sets (or, with null, clears) the preset or the name of a record; the label left, or null once it is removed. */
export async function saveRecordLabel(recordId: string, patch: { preset_id?: string | null; name?: string | null }, signal?: AbortSignal) {
  const token = await sessionToken(signal);
  const value = await apiJson<{ label: RecordLabel | null }>(`/api/record-labels/${recordId}`, {
    method: 'PATCH', token, signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch),
    errorMessage: '记录名称未保存',
  });
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent<RecordLabelChange>(RECORD_LABEL_EVENT, { detail: { recordId, label: value.label } }));
  return value.label;
}
