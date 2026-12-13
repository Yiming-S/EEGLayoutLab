import type { SavedRecord, SavedSummary } from './local-library';
import { canSimulateRecord, isLegacyRecord } from './local-library.ts';
import { assessment, parseAR, radiusDesignLink } from './lab-workflow.ts';
import { safeReturnHref } from './ui-language.ts';
import { decisionHref, jointDecisionThresholds } from './design-decision.ts';
import { canEditRecord, editorNamesParameter } from './electrode-editor.ts';
import { receptionNamesParameter, sourceExperimentLink } from './source-reception.ts';

const overviewKeys = ['domain', 'area', 'r', 'metric'];
const recordsKeys = [
  'record',
  'filter',
  'regions',
  'q',
  'page',
  'sort',
  'history',
  'kind',
  'electrodes',
  'location',
];

// Each route owns its controls; carry only the other view's state through it.
export function preserveResultsContext(
  destination: string,
  previousSearch: string,
) {
  const url = new URL(destination, 'http://localhost');
  const previous = new URLSearchParams(previousSearch);
  for (const key of url.pathname === '/library' ? overviewKeys : recordsKeys) {
    const value = previous.get(key);
    if (value !== null && !url.searchParams.has(key))
      url.searchParams.set(key, value);
  }
  return url.pathname + '?' + url.searchParams.toString() + url.hash;
}

export function resultsViewHref(
  view: 'overview' | 'records',
  search: string,
  selected?: SavedSummary | null,
) {
  const q = new URLSearchParams(search);
  q.set('ar', String(parseAR(q.get('ar'))));
  if (view === 'records' && !q.has('record') && selected)
    q.set('record', selected.id);
  if (
    view === 'overview' &&
    !q.has('domain') &&
    selected?.dataset_id === 'strict_area'
  ) {
    q.set('domain', selected.mode);
    q.set('area', String(selected.area_cap_cm2));
    q.set('r', String(selected.region_count));
  }
  return (view === 'overview' ? '/findings' : '/library') + '?' + q.toString();
}

export function resultQualification(record: SavedSummary, ar: number) {
  if (record.status !== 'completed') return '无法判断';
  const state = assessment(record.metrics, ar).state;
  return state === 'pass'
    ? '高于参考线 τ'
    : state === 'fail'
      ? '低于参考线 τ'
      : '无法判断';
}

export function savedLayoutActions(
  record: SavedRecord,
  ar: number,
  back: string,
) {
  const complete =
    record.status === 'completed' && (record.layout?.xyzMm.length ?? 0) >= 2;
  // A record of 0.x is compared too, as saved (phase 4, slice 12): the comparison page tests nothing of it.
  const current = ['strict_area', 'cache', 'design_evaluation'].includes(
    record.dataset_id,
  ) || isLegacyRecord(record);
  const withReturn = (href: string | null) =>
    href
      ? href +
        '&returnTo=' +
        encodeURIComponent(safeReturnHref(back, '/library?ar=' + ar))
      : null;
  return {
    design: withReturn(radiusDesignLink(record, ar)),
    // A parent of 8 to 64 electrodes (plan 0005 slice 7); one of 8 to 63 read with its names keeps them in the editor.
    edit: canEditRecord(record)
      ? withReturn(`/electrodes?parent=${record.id}&ar=${ar}` +
        editorNamesParameter(record.layout!.xyzMm.length, record.electrode_annotation?.id))
      : null,
    // A layout of 8 to 63 read with its electrode names keeps them on the comparison page (plan 0005 slices 4–5).
    compare:
      complete && current
        ? withReturn(decisionHref([record.id], jointDecisionThresholds(ar)) +
          (record.electrode_annotation && (record.layout?.xyzMm.length ?? 64) < 64 ? '&annotation_a=' + record.electrode_annotation.id : ''))
        : null,
    // A layout of 8 to 63 read with its electrode names keeps them on the reception page (plan 0005 slice 8).
    reception:
      canSimulateRecord(record)
        ? sourceExperimentLink(record.id, ar, back, receptionNamesParameter(record.layout!.xyzMm.length, record.electrode_annotation?.id))
        : null,
  };
}
