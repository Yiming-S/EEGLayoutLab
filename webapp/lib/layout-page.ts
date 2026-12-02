import { listedElectrodeCount, recordAnnotationId, type SavedSummary } from './local-library.ts';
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
  if (record.evaluation_condition || record.request?.noise_model || record.request?.data_prior || record.request?.head_id) return 2;
  return record.robustness ? 1 : 0;
}
const DATASET_ORDER: SavedSummary['dataset_id'][] = ['strict_area', 'cache', 'design_evaluation', 'historical_area', 'offline_radius'];
const finished = (record: SavedSummary) => (record.finished_at ? Date.parse(record.finished_at) : 0) || 0;
export function byCondition(a: SavedSummary, b: SavedSummary) {
  return conditionRank(a) - conditionRank(b) || DATASET_ORDER.indexOf(a.dataset_id) - DATASET_ORDER.indexOf(b.dataset_id) ||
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

/** One entry per layout for a layout picker: each layout's nominal evaluation first (`groupByLayout`), none left out. */
export const oneRecordPerLayout = (records: SavedSummary[]) => groupByLayout(records).map(group => group[0]);

/**
 * The conditions of one evaluation, one label each: protocol, electrodes, spacing and seed index (plan 0005 slices 9
 * and 12), allocation, noise, non-default conditions, robustness.
 */
export function evaluationLabels(record: SavedSummary) {
  const noise = recordNoiseLabel(record), allocation = recordAllocationLabel(record), objective = recordObjectiveLabel(record), electrodes = recordElectrodeLabel(record);
  const [searched, evaluated] = recordSpacingParts(record);
  return [protocolName(record.dataset_id), ...(electrodes ? [electrodes] : []), ...searched, ...recordSeedParts(record), ...(allocation ? [allocation] : []), ...(objective ? [objective] : []), ...(noise ? [noise] : []), ...recordConditionLabels(record), ...evaluated, ...(record.robustness ? ['跨会话稳健性'] : [])];
}

const completed = (records: SavedSummary[]) => records.filter(record => record.status === 'completed' && finished(record));
const latest = (group: SavedSummary[]) => Math.max(...group.map(finished));

/** The most recently evaluated layouts, one entry per layout (a record without coordinates is its own), each nominal evaluation first. */
export function recentLayouts(records: SavedSummary[], count: number) {
  return groupByLayout(completed(records)).sort((a, b) => latest(b) - latest(a)).slice(0, count);
}

/** A layout to open as an example: the one evaluated under the most conditions, then the most recent. */
export function exampleLayout(records: SavedSummary[]) {
  const [best] = groupByLayout(completed(records).filter(record => record.layout_key)).sort((a, b) => b.length - a.length || latest(b) - latest(a));
  return best?.[0].layout_key ?? null;
}
