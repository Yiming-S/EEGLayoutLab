// Node reference for tests/cli/test_geometry_ranking.py: the interface's own ranking of each pool of the spec.
import { readFileSync, writeFileSync } from 'node:fs';
import mapping from '../../../webapp/public/data/ernie-mni-mapping.json' with { type: 'json' };
import { geometryComparisonGroup, rankLayoutGeometry } from '../../../webapp/lib/layout-geometry-ranking.ts';

const target = mapping.golden.standard64.xyz_mm;
// A coordinate evaluation on Ernie under the default protocol, as the library lists it.
const record = (item, count) => ({
  id: item.id,
  dataset_id: 'design_evaluation',
  label: item.id,
  region_count: 1,
  mode: 'imported_coordinates',
  status: 'completed',
  compatible: true,
  request: null,
  electrode_count: count,
  spacing_mm: 4,
  metrics: 'field_relative' in item ? { field_relative: item.field_relative } : {},
  geometry: null,
  layout: item.xyz_mm === null ? undefined : {
    id: item.id,
    xyzMm: item.xyz_mm,
    regionIndices: item.xyz_mm.map(() => 0),
    referenceXyzMm: target,
  },
  provenance: {},
});

const spec = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const row = (entry) => ({
  id: entry.record.id,
  field_relative: entry.fieldScore,
  geometry_distance_mm: entry.geometryDistanceMm,
  field_rank: entry.fieldRank,
  geometry_rank: entry.geometryRank,
});
const results = spec.pools.map(({ count, items }) => {
  const records = items.map((item) => record(item, count));
  const groupKey = geometryComparisonGroup(record({ id: 'scope', xyz_mm: target.slice(0, count), field_relative: 0.5 }, count));
  const ranking = rankLayoutGeometry(records, { groupKey });
  return {
    rows: ranking.rows.map(row),
    geometry_rows: ranking.geometryRows.map(row),
    excluded: ranking.excluded.map(({ id, reason, keptId }) => ({ id, reason, ...(keptId === undefined ? {} : { kept_id: keptId }) })),
    exclusion_counts: ranking.exclusionCounts,
  };
});
writeFileSync(process.argv[3], JSON.stringify({ target, results }));
