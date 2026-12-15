import { isLegacyRecord, listedElectrodeCount, recordAnnotationId, type SavedSummary } from './local-library.ts';
import type { Locale } from './i18n/core.ts';
import { protocolName, recordAllocationLabel, recordConditionLabels, recordElectrodeLabel, recordNoiseLabel, recordObjectiveLabel, recordSeedParts, recordSpacingParts } from './ui-language.ts';

/** Address of a layout's page: by its layout key, or by one of its records (the page finds the key). */
export function layoutHref(target: { key: string } | { id: string }, ar = 90) {
  const q = new URLSearchParams('key' in target ? { key: target.key } : { id: target.id });
  q.set('ar', String(ar));
  return '/layout?' + q.toString();
}

/**
 * Whether a layout's page offers "evaluate under other conditions · offset test" (`/decision?a=<id>`): a completed
 * layout whose coordinates the comparison page re-evaluates and offset-tests, a valid design (`tryComparisonDesign`):
 * 8 to 63 electrodes under decision K4 in any allocation, or a balanced 64 (plan 0005 slice 5). A listing row has no
 * layout, but what it says decides the same: of the layouts the service saves, the adaptive 64-electrode search is the
 * only one that is no design (its regions are not balanced), and its request says so; a search of 8 to 63 electrodes
 * names its count in its request, a coordinate evaluation of 8 to 63 points in `electrode_count`. A record without a
 * layout is not completed. Other layouts' page offers the comparison with another layout only.
 */
export function offersConditionTests(record: SavedSummary) {
  return ['strict_area', 'cache', 'design_evaluation'].includes(record.dataset_id) && record.status === 'completed'
    && !(record.request?.allocation_mode === 'adaptive' && listedElectrodeCount(record) === 64);
}

/**
 * A layout page's link to the comparison page (`decision`, i.e. `decisionHref([record.id], …)`, behind "evaluate under
 * other conditions · offset test" and "compare with another layout") with the electrode names the page was opened
 * with. A layout of 8 to 63 electrodes is evaluated and offset-tested with one name per electrode (plan 0005 slices 4
 * and 5), and the comparison page reads a record's names only when its address names the annotation; so when the
 * page's own address (`pageHref`) names one for this record (`annotation_id`, as the coordinate page's "open the
 * layout's page" gives it), the link carries it as `annotation_a`. Without it the comparison page would name the
 * electrodes with the default 10-05 labels. A 64-electrode layout keeps its link: unnamed, it goes out as a bare request.
 */
export function withLayoutNames(decision: string, record: SavedSummary, pageHref: string) {
  const annotation = listedElectrodeCount(record) < 64 ? recordAnnotationId(pageHref, record.id) : undefined;
  if (!annotation) return decision;
  const url = new URL(decision, 'http://localhost');
  url.searchParams.set('annotation_a', annotation);
  return url.pathname + url.search + url.hash;
}

/** Nominal evaluations first, then robustness, then other conditions (a search on another head is one, slice 15). */
export function conditionRank(record: SavedSummary) {
  if (record.evaluation_condition || record.request?.noise_model || record.request?.data_prior ||
      record.request?.head_id || record.request?.design_head_ids?.length) return 2;
  return record.robustness ? 1 : 0;
}
const DATASET_ORDER: SavedSummary['dataset_id'][] = ['strict_area', 'cache', 'design_evaluation', 'historical_area', 'offline_radius',
  'legacy_radius', 'legacy_design_evaluation'];
const finished = (record: SavedSummary) => (record.finished_at ? Date.parse(record.finished_at) : 0) || 0;
/**
 * A layout's records in page order: those of this version before any of 0.x (phase 4, slice 12), so a record of 0.x is
 * never the one a layout page or a library group shows and asks for the layout; then nominal, robustness and other
 * conditions, the dataset order, the newest.
 */
export function byCondition(a: SavedSummary, b: SavedSummary) {
  return Number(isLegacyRecord(a)) - Number(isLegacyRecord(b)) || conditionRank(a) - conditionRank(b) ||
    DATASET_ORDER.indexOf(a.dataset_id) - DATASET_ORDER.indexOf(b.dataset_id) ||
    finished(b) - finished(a) || a.id.localeCompare(b.id);
}

/** Every saved evaluation of one set of coordinates, nominal first. */
export function layoutEvaluations(records: SavedSummary[], key: string) {
  return records.filter(record => record.layout_key === key).sort(byCondition);
}
export const primaryRecord = (records: SavedSummary[]) => records.slice().sort(byCondition)[0] ?? null;

/** One library row per layout key; a record without a key (no layout) is its own row. */
export function groupByLayout(records: SavedSummary[]) {
  const groups = new Map<string, SavedSummary[]>(), rows: SavedSummary[][] = [];
  for (const record of records) {
    if (!record.layout_key) { rows.push([record]); continue; }
    const group = groups.get(record.layout_key);
    if (group) group.push(record);
    else { const created = [record]; groups.set(record.layout_key, created); rows.push(created); }
  }
  return rows.map(group => group.sort(byCondition));
}

const DIGEST = /^[a-f0-9]{64}$/;

/**
 * The sets of electrode names saved with the records of one layout (`groupByLayout`'s group; the library listing's
 * `electrode_annotations`), each read by its record with `?annotation_id=`. A layout of 64 electrodes has none: its
 * names are not saved apart from its record.
 */
export function layoutAnnotations(group: readonly SavedSummary[], annotations: unknown): { record_id: string; id: string }[] {
  if (!group.length || listedElectrodeCount(group[0]) >= 64 || !Array.isArray(annotations)) return [];
  const ids = new Set(group.map(record => record.id));
  return annotations.filter((annotation): annotation is { record_id: string; id: string } => !!annotation && typeof annotation === 'object'
    && ids.has(annotation.record_id) && typeof annotation.id === 'string' && DIGEST.test(annotation.id));
}

/** A layout picker's entry: a layout, read by its nominal record (`record`), or one set of names saved with it. */
export type LayoutChoice = { value: string; record: SavedSummary; id: string; annotation_id?: string };

/**
 * A layout picker's entries: every layout once, by its nominal evaluation (`groupByLayout`), none left out, then for a
 * layout of 8 to 63 electrodes one entry per set of electrode names saved with it (`layoutAnnotations`), as the
 * study's layout picker offers them (`studyDesignChoices`).
 */
/** A layout picker entry's text: the layout's title, then for a set of saved names "<savedNames> <its first 8 hex>". */
export const layoutChoiceTitle = (choice: LayoutChoice, title: string, savedNames: string) =>
  choice.annotation_id ? `${title} · ${savedNames} ${choice.annotation_id.slice(0, 8)}` : title;

export function layoutChoices(records: SavedSummary[], annotations?: unknown): LayoutChoice[] {
  return groupByLayout(records).flatMap(group => [
    { value: group[0].id, record: group[0], id: group[0].id },
    ...layoutAnnotations(group, annotations).map(annotation => ({
      value: `${annotation.record_id}:${annotation.id}`, record: group[0], id: annotation.record_id, annotation_id: annotation.id,
    })),
  ]);
}

/**
 * The conditions of one evaluation, one label each: protocol, electrodes, spacing and seed index (plan 0005 slices 9
 * and 12), allocation, noise, non-default conditions, robustness. A plugin's label (plan 0006, slice 6) is its
 * declaration's, in `locale`.
 */
export function evaluationLabels(record: SavedSummary, locale: Locale = 'zh-CN') {
  const noise = recordNoiseLabel(record), allocation = recordAllocationLabel(record), objective = recordObjectiveLabel(record), electrodes = recordElectrodeLabel(record);
  const [searched, evaluated] = recordSpacingParts(record);
  return [protocolName(record.dataset_id), ...(electrodes ? [electrodes] : []), ...searched, ...recordSeedParts(record), ...(allocation ? [allocation] : []), ...(objective ? [objective] : []), ...(noise ? [noise] : []), ...recordConditionLabels(record, locale), ...evaluated, ...(record.robustness ? ['跨会话稳健性'] : [])];
}

const latest = (group: SavedSummary[]) => group.reduce((time, row) => Math.max(time, finished(row)), 0);

/** Layouts made by the local app, one group per layout and newest first. */
export function savedLocalLayouts(records: SavedSummary[]) {
  return groupByLayout(records.filter(record => record.status === 'completed'
    && (record.dataset_id === 'cache' || record.dataset_id === 'design_evaluation')))
    .sort((a, b) => latest(b) - latest(a));
}
