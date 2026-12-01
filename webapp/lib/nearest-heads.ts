/**
 * The nearest heads of plan 0005 slice 13 (decisions K10, N2–N7): the head models closest to a subject's circumference
 * and cephalic index, and the design-evaluation requests that score a layout on them. Pure: no React, no fetch.
 *
 * The measurements come from the service (`GET /api/design-evaluation/head-measurements`, Python only), on the
 * definition of `lib/head-measurements.ts`. The distance is hypot(ΔC / 17 mm, ΔCI / 3.5), the scales the service
 * sends (the IXI heads' sample SDs, rounded; no published source). Ernie and every head of the same subject
 * (`same_subject_as_ernie`, ernie_xh) are never candidates. The Ernie reference row is scored on such a head, Ernie
 * under the cross-head protocol, so that it compares with the other heads' rows.
 */
import { designSubmission, type ElectrodeDesign } from './design-decision.ts';
import type { DesignEvaluationBody, DesignEvaluationRequest } from './api-types';
import type { SpacingMm } from './spacing.ts';

export const HEAD_MEASUREMENTS_SCHEMA = 'eeglayoutlab-head-measurements/1';
export const HEAD_MEASUREMENTS_DEFINITION = 'standard64-equator/1';

export type HeadMeasurements = { circumference_mm: number; cephalic_index: number; length_mm: number; breadth_mm: number };
export type MeasuredHead = {
  head_id: string;
  dataset: string;
  subject: string;
  same_subject_as_ernie: boolean | null;
  measurements: HeadMeasurements | null;
};
export type MeasurementScales = { circumference_mm: number; cephalic_index: number };
export type HeadMeasurementListing = {
  schema: typeof HEAD_MEASUREMENTS_SCHEMA;
  definition: typeof HEAD_MEASUREMENTS_DEFINITION;
  scales: MeasurementScales;
  ernie: HeadMeasurements | null;
  heads: MeasuredHead[];
};
/** The subject's tape circumference (mm) and cephalic index, as the personalizer holds them. */
export type PersonMeasurements = { circumferenceMm: number; cephalicIndex: number };
export type NearestHead = { head: MeasuredHead; distance: number };

export const NEAREST_COUNT = 3;
/** The row key of the Ernie reference row. */
export const ERNIE_ROW = 'ernie';
/** The panel's conditions (decision N7): independent noise, default conductivities, this radius and seed. */
export const NEAREST_RADIUS_MM = 6;
export const NEAREST_SEED = 42;
/** A head farther than this from the subject is marked far (decision N4). */
export const FAR_DISTANCE = 2;
/** The scales of decision N2, shown before the service's listing has arrived; the distances use the listing's. */
export const DEFAULT_MEASUREMENT_SCALES: MeasurementScales = { circumference_mm: 17, cephalic_index: 3.5 };
/** The scores shown for each head, in the order of the columns. */
export const NEAREST_METRICS = ['field_relative', 'sensitivity_tail', 'localization_relative'] as const;

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);
const positive = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value) && value > 0;

function measurements(value: unknown): HeadMeasurements | null {
  if (!isObject(value)) return null;
  const { circumference_mm, cephalic_index, length_mm, breadth_mm } = value;
  return positive(circumference_mm) && positive(cephalic_index) && positive(length_mm) && positive(breadth_mm)
    ? { circumference_mm, cephalic_index, length_mm, breadth_mm } : null;
}

/**
 * The service's listing, or null when it is not one: another schema or definition, scales that are not positive
 * numbers, or a head without a string id. A head's measurements that are not four positive numbers count as none.
 */
export function headMeasurementListing(data: unknown): HeadMeasurementListing | null {
  if (!isObject(data) || data.schema !== HEAD_MEASUREMENTS_SCHEMA || data.definition !== HEAD_MEASUREMENTS_DEFINITION ||
      !Array.isArray(data.heads) || !isObject(data.scales)) return null;
  const { circumference_mm, cephalic_index } = data.scales;
  if (!positive(circumference_mm) || !positive(cephalic_index)) return null;
  const heads: MeasuredHead[] = [];
  for (const row of data.heads) {
    if (!isObject(row) || typeof row.head_id !== 'string' || !row.head_id) return null;
    heads.push({
      head_id: row.head_id,
      dataset: typeof row.dataset === 'string' ? row.dataset : '',
      subject: typeof row.subject === 'string' ? row.subject : '',
      same_subject_as_ernie: typeof row.same_subject_as_ernie === 'boolean' ? row.same_subject_as_ernie : null,
      measurements: measurements(row.measurements),
    });
  }
  return { schema: HEAD_MEASUREMENTS_SCHEMA, definition: HEAD_MEASUREMENTS_DEFINITION,
    scales: { circumference_mm, cephalic_index }, ernie: measurements(data.ernie), heads };
}

/** The normalized distance between the subject and a head's measurements. */
export function headDistance(person: PersonMeasurements, m: Pick<HeadMeasurements, 'circumference_mm' | 'cephalic_index'>, scales: MeasurementScales) {
  return Math.hypot(
    (person.circumferenceMm - m.circumference_mm) / scales.circumference_mm,
    (person.cephalicIndex - m.cephalic_index) / scales.cephalic_index,
  );
}

/** Heads that may be offered: measured, and known not to be Ernie's subject (decision N6). */
export const isCandidate = (head: MeasuredHead) => head.measurements !== null && head.same_subject_as_ernie === false;

/**
 * The `count` candidate heads nearest to the subject, nearest first; exact ties keep the listing's order (head ids in
 * UTF-16 order). Fewer when fewer candidates exist.
 */
export function nearestHeads(person: PersonMeasurements, listing: Pick<HeadMeasurementListing, 'heads' | 'scales'>, count = NEAREST_COUNT): NearestHead[] {
  return listing.heads
    .flatMap((head, index) => isCandidate(head) ? [{ head, index, distance: headDistance(person, head.measurements!, listing.scales) }] : [])
    .filter(({ distance }) => Number.isFinite(distance))
    .sort((a, b) => a.distance - b.distance || a.index - b.index)
    .slice(0, count)
    .map(({ head, distance }) => ({ head, distance }));
}

export const isFar = (distance: number) => distance > FAR_DISTANCE;

/**
 * The head the Ernie reference row is scored on: the first measured head of Ernie's own subject
 * (`same_subject_as_ernie`, ernie_xh), Ernie packaged under the cross-head protocol. Its sources are sampled as on the
 * other heads, so its scores compare with theirs; the production Ernie score (no `head_id`) samples other sources and
 * differs, in localization especially (docs/validation.md: cross-head comparisons use `ernie_xh` as the Ernie
 * baseline). Null when there is no such head: the Ernie row is then not scored.
 */
export function referenceHead(listing: Pick<HeadMeasurementListing, 'heads'>): MeasuredHead | null {
  return listing.heads.find((head) => head.same_subject_as_ernie === true && head.measurements !== null) ?? null;
}

/**
 * What one run evaluates, in submission order: each nearest head on its own row, then the Ernie row on the reference
 * head when there is one. Every target names a head, so the coordinate page never takes a panel job back as its own.
 */
export function runTargets(nearest: readonly NearestHead[], reference: MeasuredHead | null): { row: string; headId: string }[] {
  return [
    ...nearest.map(({ head }) => ({ row: head.head_id, headId: head.head_id })),
    ...(reference ? [{ row: ERNIE_ROW, headId: reference.head_id }] : []),
  ];
}

/** The smallest and largest of the finite values, and how many there are; null when there are none. */
export function scoreRange(values: readonly (number | null | undefined)[]): { min: number; max: number; n: number } | null {
  const finite = values.filter((value): value is number => typeof value === 'number' && Number.isFinite(value));
  return finite.length ? { min: Math.min(...finite), max: Math.max(...finite), n: finite.length } : null;
}

/**
 * The design evaluation of the layout itself under the panel's conditions: on another head, with `head_id` after the
 * seed (a slice 3 request), as the panel submits it; with `headId` null, exactly the coordinate page's request under
 * these conditions, which the panel keeps as the layout's identity for its stale note. A design with names or source
 * metadata keeps its envelope.
 */
export function headEvaluationBody(design: ElectrodeDesign, headId: string | null, spacing: SpacingMm): DesignEvaluationBody {
  const body = designSubmission(design, 'evaluate', NEAREST_RADIUS_MM, NEAREST_SEED, undefined, undefined, false, undefined, spacing);
  if (headId === null) return body;
  const onHead = ({ action, design: points, radius_mm, seed, ...rest }: DesignEvaluationRequest): DesignEvaluationRequest =>
    ({ action, design: points, radius_mm, seed, head_id: headId, ...rest });
  return 'schema' in body ? { ...body, request: onHead(body.request) } : onHead(body);
}
