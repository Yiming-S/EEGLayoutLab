/**
 * Read-only comparison of two rankings of one fixed pool of saved layouts.
 * Geometry is the mean distance from each standard64 target to its nearest candidate
 * electrode, in the original Ernie millimetre coordinates. It is a coverage baseline,
 * not a reconstruction estimate. Neither ranking changes a saved scientific result.
 */
import mapping from '../public/data/ernie-mni-mapping.json' with { type: 'json' };
import { exportRecordCoordinates, scoreComparisonIssues } from './design-decision.ts';
import {
  listedElectrodeCount,
  type SavedRecord,
  type SavedSummary,
} from './local-library.ts';
import { comparisonGroup } from './pareto.ts';
import { DEFAULT_SPACING_MM } from './spacing.ts';

export type GeometryExclusionReason =
  | 'not_completed'
  | 'unsupported_protocol'
  | 'unsupported_head'
  | 'invalid_group'
  | 'missing_coordinates'
  | 'invalid_coordinates'
  | 'electrode_count_mismatch'
  | 'missing_field_score'
  | 'invalid_field_score'
  | 'different_group'
  | 'different_evaluation'
  | 'standard64_reference'
  | 'duplicate_coordinates'
  | 'duplicate_record_id'
  | 'invalid_record_id';
export type GeometryExclusion = {
  id: string;
  reason: GeometryExclusionReason;
  keptId?: string;
};
export type GeometryRankRow = {
  record: SavedRecord;
  fieldScore: number;
  geometryDistanceMm: number;
  /** Ordinal ranks; exact ties are ordered by record ID. */
  fieldRank: number;
  geometryRank: number;
};
export type GeometryRanking = {
  rows: GeometryRankRow[];
  geometryRows: GeometryRankRow[];
  excluded: GeometryExclusion[];
  exclusionCounts: Partial<Record<GeometryExclusionReason, number>>;
};

const finite = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);
const positive = (value: unknown): value is number =>
  finite(value) && value > 0;
const electrodeCountValid = (value: number) =>
  Number.isInteger(value) && value >= 8 && value <= 64;
const compareId = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);
const validId = (id: unknown): id is string =>
  typeof id === 'string' && id !== '';
const coordinateKey = (points: readonly (readonly number[])[]) =>
  points
    .map((point) => point.join(','))
    .sort(compareId)
    .join(';');
const targets = mapping.golden.standard64.xyz_mm;
const referenceKey = coordinateKey(targets);

function protocolExclusion(
  record: SavedSummary,
): GeometryExclusionReason | null {
  if (record.status !== 'completed') return 'not_completed';
  if (comparisonGroup(record) === null) return 'unsupported_protocol';
  // ernie_xh is the same anatomy under another protocol; comparisonGroup keeps it separate.
  const heads = [record.request?.head_id, record.evaluation_condition?.head_id];
  if (
    heads.some(
      (head) => head !== undefined && head !== null && head !== 'ernie_xh',
    )
  )
    return 'unsupported_head';
  return null;
}

/**
 * A summary-only key for selecting a pool before fetching complete records.
 * Electrode count, evaluation condition, dataset and design constraints all stay fixed.
 * Area experiments may compare different region counts at one area cap; radius searches
 * keep their region count and sites. Search seeds stay separate candidates in the pool.
 */
export function geometryComparisonGroup(record: SavedSummary): string | null {
  if (protocolExclusion(record)) return null;
  const electrodeCount = listedElectrodeCount(record);
  if (!electrodeCountValid(electrodeCount) || !positive(record.spacing_mm))
    return null;
  let constraints: Record<string, unknown>;
  if (record.dataset_id === 'strict_area') {
    if (electrodeCount !== 64 || !positive(record.area_cap_cm2) || !record.mode)
      return null;
    constraints = {
      areaCapCm2: record.area_cap_cm2,
      mode: record.mode,
      spacingMm: record.spacing_mm,
    };
  } else if (record.dataset_id === 'cache') {
    const request = record.request;
    if (
      !request ||
      !['whole_surface', 'low_hair', 'preset'].includes(request.mode) ||
      !positive(request.radius_mm) ||
      ![1, 2, 3, 4, 6].includes(request.region_count) ||
      request.region_count !== record.region_count ||
      (request.mask_codes !== undefined &&
        (!Array.isArray(request.mask_codes) ||
          request.mask_codes.some((code) => typeof code !== 'string' || !code)))
    )
      return null;
    const spacing = request.min_spacing_mm ?? DEFAULT_SPACING_MM;
    if (!positive(spacing) || spacing !== record.spacing_mm) return null;
    constraints = {
      mode: request.mode,
      maskCodes: [...(request.mask_codes ?? [])].sort(compareId),
      radiusMm: request.radius_mm,
      regionCount: request.region_count,
      allocation: request.allocation_mode ?? 'balanced',
      spacingMm: spacing,
    };
  } else if (record.dataset_id === 'design_evaluation') {
    constraints = { spacingMm: record.spacing_mm };
  } else return null;
  return JSON.stringify({
    condition: JSON.parse(comparisonGroup(record)!),
    dataset: record.dataset_id,
    electrodeCount,
    constraints,
  });
}

function meanNearestDistance(points: readonly (readonly number[])[]): number {
  let sum = 0;
  for (const target of targets) {
    let nearest = Infinity;
    for (const point of points)
      nearest = Math.min(
        nearest,
        Math.hypot(
          target[0] - point[0],
          target[1] - point[1],
          target[2] - point[2],
        ),
      );
    sum += nearest;
  }
  return sum / targets.length;
}

/**
 * Both rankings use exactly the same complete, comparable, coordinate-distinct pool.
 * `rows` is field retention descending; `geometryRows` is coverage distance ascending.
 * The caller may take slice(0, 1) or slice(0, 10) from either, without rebuilding the pool.
 * Exclusions and their counts are returned for display; input records are never mutated.
 */
export function rankLayoutGeometry(
  records: readonly SavedRecord[],
  { groupKey, anchor }: { groupKey: string; anchor?: SavedRecord },
): GeometryRanking {
  const excluded: GeometryExclusion[] = [];
  const candidates: (GeometryRankRow & { coordinates: string })[] = [];
  const ids = new Map<string, number>();
  for (const record of records)
    if (validId(record.id)) ids.set(record.id, (ids.get(record.id) ?? 0) + 1);
  for (const record of records) {
    // An empty or non-string ID is reported as '', as src/eeglayoutlab/core/geometry_ranking.py does.
    const id = validId(record.id) ? record.id : '';
    const exclude = (reason: GeometryExclusionReason) =>
      excluded.push({ id, reason });
    const protocol = protocolExclusion(record);
    if (protocol) {
      exclude(protocol);
      continue;
    }
    if (!id) {
      exclude('invalid_record_id');
      continue;
    }
    if ((ids.get(id) ?? 0) > 1) {
      exclude('duplicate_record_id');
      continue;
    }
    if (!record.layout) {
      exclude('missing_coordinates');
      continue;
    }
    const coordinates = exportRecordCoordinates(record);
    if (
      !coordinates ||
      !electrodeCountValid(coordinates.xyz_mm.length) ||
      new Set(coordinates.region_indices).size !== record.region_count
    ) {
      exclude('invalid_coordinates');
      continue;
    }
    const count = coordinates.xyz_mm.length;
    if (
      (record.electrode_count !== undefined &&
        record.electrode_count !== count) ||
      (record.dataset_id === 'cache' &&
        (record.request?.electrode_count ?? 64) !== count) ||
      (record.dataset_id === 'strict_area' && count !== 64)
    ) {
      exclude('electrode_count_mismatch');
      continue;
    }
    // Detailed coordinate records need not repeat the list-only electrode_count member.
    const group = geometryComparisonGroup({
      ...record,
      electrode_count: count,
    });
    if (group === null) {
      exclude('invalid_group');
      continue;
    }
    if (group !== groupKey) {
      exclude('different_group');
      continue;
    }
    // The summary group avoids fetching other protocols. Full records can also establish the model version.
    if (anchor && scoreComparisonIssues(anchor, record).length) {
      exclude('different_evaluation');
      continue;
    }
    const field = record.metrics?.field_relative;
    if (field === null || field === undefined) {
      exclude('missing_field_score');
      continue;
    }
    if (!finite(field) || field < 0) {
      exclude('invalid_field_score');
      continue;
    }
    const key = coordinateKey(coordinates.xyz_mm);
    if (key === referenceKey) {
      exclude('standard64_reference');
      continue;
    }
    candidates.push({
      record,
      fieldScore: field,
      geometryDistanceMm: meanNearestDistance(coordinates.xyz_mm),
      fieldRank: 0,
      geometryRank: 0,
      coordinates: key,
    });
  }
  // Pick the representative of identical positions by ID, independently of both scores.
  candidates.sort((a, b) => compareId(a.record.id, b.record.id));
  const seen = new Map<string, string>();
  const rows: GeometryRankRow[] = [];
  for (const { coordinates, ...row } of candidates) {
    const keptId = seen.get(coordinates);
    if (keptId !== undefined) {
      excluded.push({
        id: row.record.id,
        reason: 'duplicate_coordinates',
        keptId,
      });
    } else {
      seen.set(coordinates, row.record.id);
      rows.push(row);
    }
  }
  rows.sort(
    (a, b) =>
      b.fieldScore - a.fieldScore || compareId(a.record.id, b.record.id),
  );
  rows.forEach((row, index) => {
    row.fieldRank = index + 1;
  });
  const geometryRows = [...rows].sort(
    (a, b) =>
      a.geometryDistanceMm - b.geometryDistanceMm ||
      compareId(a.record.id, b.record.id),
  );
  geometryRows.forEach((row, index) => {
    row.geometryRank = index + 1;
  });
  excluded.sort(
    (a, b) => compareId(a.id, b.id) || compareId(a.reason, b.reason),
  );
  const exclusionCounts: GeometryRanking['exclusionCounts'] = {};
  for (const { reason } of excluded)
    exclusionCounts[reason] = (exclusionCounts[reason] ?? 0) + 1;
  return { rows, geometryRows, excluded, exclusionCounts };
}
