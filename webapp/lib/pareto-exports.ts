import {
  conductivityScenarioLabel,
  dataPriorLabel,
  isPluginNoiseModel,
  noiseModelId,
  noiseModelLabel,
} from '../contracts/scientific-options.mjs';
import { plainText, translateText, type Locale } from './i18n/core.ts';
import { advance, escape, wrap } from './layout-figure.ts';
import { listedElectrodeCount, type SavedSummary } from './local-library.ts';
import {
  PARETO_OBJECTIVES,
  PARETO_REFERENCE,
  aggregateSeeds,
  isStandard64Reference,
  paretoAnalysis,
  paretoRanks,
  seedGroup,
  seedIndexOf,
  summaryObjectives,
  type ObjectiveId,
  type ObjectiveValues,
  type ParetoObjective,
  type SeedAggregate,
} from './pareto.ts';
import type { CatalogEntry } from './records-catalog.ts';
import { scenarioPresetFor } from './scenario-presets.ts';
import { NOISE_GROUP, extensionKey, pluginCodeLabel, pluginNoiseLabel, type PluginNoiseModel } from './extension-records.ts';
import type { DataPrior } from './local-compute.ts';

/** `/2` since 1.0 (phase 4, slice 14): the report names its records by id. Nothing reads it back. */
export const PARETO_REPORT_SCHEMA = 'eeg-pareto-report/2';

export type ParetoLayoutEntry = Extract<CatalogEntry, { summary: SavedSummary }>;
export type ParetoPoint = SeedAggregate<ParetoLayoutEntry>;

export const formatParetoValue = (value: number, unit: string) =>
  unit === 'ratio'
    ? `${(100 * value).toFixed(2)}%`
    : unit === 'mm'
      ? `${value.toFixed(1)} mm`
      : unit === 'count'
        ? Number.isInteger(value)
          ? String(value)
          : value.toFixed(1)
        : `${value.toFixed(1)} cm²`;

/**
 * Axis ticks at round steps (1, 2, 2.5 or 5 × 10^k) that cover the values. Every objective is
 * non-negative, so an axis never extends below zero. `minStep` keeps a count axis on whole numbers.
 */
export function niceParetoAxis(values: number[], minStep = 0): { ticks: number[]; step: number } {
  if (!values.length) return { ticks: [0, 0.25, 0.5, 0.75, 1], step: 0.25 };
  const lo = Math.min(...values),
    hi = Math.max(...values),
    range = hi - lo || Math.abs(hi) * 0.1 || 1;
  const raw = range / 4,
    magnitude = 10 ** Math.floor(Math.log10(raw)),
    step = Math.max(minStep, ([1, 2, 2.5, 5, 10].find((m) => m * magnitude >= raw) ?? 10) * magnitude);
  const start = Math.max(0, Math.floor((lo - range * 0.04) / step) * step),
    end = Math.ceil((hi + range * 0.04) / step) * step;
  const ticks: number[] = [];
  for (let k = 0; start + k * step <= end + step * 1e-9; k++) {
    ticks.push(Number((start + k * step).toPrecision(12)));
  }
  return { ticks: ticks.length > 1 ? ticks : [start, start + step], step };
}

export const paretoTickLabel = (value: number, unit: string, step: number) => {
  const scale = unit === 'ratio' ? 100 : 1,
    digits = Math.min(2, (String(Number((step * scale).toPrecision(6))).split('.')[1] ?? '').length);
  const text = (value * scale).toFixed(digits);
  return unit === 'ratio' ? `${text}%` : unit === 'mm' ? `${text} mm` : unit === 'count' ? text : `${text} cm²`;
};

export const paretoReferenceValue = (id: ObjectiveId): number | null => PARETO_REFERENCE[id] ?? null;

export function paretoGroupPoints(entries: readonly ParetoLayoutEntry[], objectives: ObjectiveId[]) {
  const valued = entries.map((item) => ({
    item,
    values: summaryObjectives({
      ...item.summary,
      electrode_count: listedElectrodeCount(item.summary),
    }) as ObjectiveValues,
  }));
  const references = valued.filter((entry) => isStandard64Reference(entry.values));
  const points = aggregateSeeds(
    valued
      .filter((entry) => !references.includes(entry))
      .map((entry) => ({
        ...entry,
        group: seedGroup(entry.item.summary),
        seed: seedIndexOf(entry.item.summary),
      })),
  );
  const analysis = objectives.length
    ? paretoAnalysis(
        points.map((point) => ({ item: point, values: point.values })),
        objectives,
      )
    : null;
  return { references: references.map((entry) => entry.item), points, analysis };
}

export type ParsedParetoCondition = {
  noise: unknown;
  /** A plugin's noise model only (plan 0006, P13): the identity of its code. */
  noise_identity_sha256?: string | null;
  scenario: string | null;
  head: string | null;
  prior: DataPrior | null;
};

export function parseParetoConditionKey(groupKey: string): ParsedParetoCondition {
  try {
    const parsed = JSON.parse(groupKey) as {
      noise?: unknown;
      noise_identity_sha256?: string | null;
      scenario?: string | null;
      head?: string | null;
      prior?: DataPrior | null;
    };
    return {
      noise: parsed.noise ?? null,
      ...(parsed.noise_identity_sha256 !== undefined ? { noise_identity_sha256: parsed.noise_identity_sha256 } : {}),
      scenario: parsed.scenario ?? null,
      head: parsed.head ?? null,
      prior: parsed.prior ?? null,
    };
  } catch {
    return { noise: null, scenario: null, head: null, prior: null };
  }
}

/**
 * The label of a group's noise model in `locale`. A plugin's (plan 0006, slice 6) is labelled from the declaration its
 * records keep (all of a group's are of one code): its label and options, localization only, and a declared change of
 * noise power; by its id and options when no record is at hand. A built-in model keeps its label.
 */
export function paretoNoiseLabel(
  noise: unknown,
  identity: string | null | undefined,
  entries: readonly { summary: Pick<SavedSummary, 'extensions'> }[],
  locale: Locale,
): string {
  if (!isPluginNoiseModel(noise)) return noiseModelLabel((noise ?? undefined) as never);
  const model = noise as PluginNoiseModel, key = extensionKey(NOISE_GROUP, model.id);
  const summary = entries.map((entry) => entry.summary.extensions?.[key]).find((item) => item?.identity_sha256 === identity);
  return pluginNoiseLabel(model, summary, locale);
}

/** A group's condition labels in `locale`; `entries`, the group's records, label a plugin's noise model. */
export function paretoConditionLabels(
  groupKey: string,
  locale: Locale,
  entries: readonly { summary: Pick<SavedSummary, 'extensions'> }[] = [],
): string[] {
  const g = parseParetoConditionKey(groupKey);
  const raw = [
    g.prior ? (scenarioPresetFor(g.prior)?.label ?? dataPriorLabel(g.prior)) : paretoNoiseLabel(g.noise, g.noise_identity_sha256, entries, locale),
    g.noise_identity_sha256 ? pluginCodeLabel(g.noise_identity_sha256) : '',
    g.scenario ? conductivityScenarioLabel(g.scenario) : '',
    g.head ? (locale === 'en' ? `Head ${g.head}` : `头模 ${g.head}`) : '',
  ].filter(Boolean);
  return raw.map((part) => translateText(part, locale));
}

function sanitizeCommentValue(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined || value === '') return 'none';
  const cleaned = String(value).replace(/[\r\n;]+/g, ' ').trim();
  return cleaned || 'none';
}

function csvCell(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '';
  const cell = String(value);
  return /[",\r\n]/.test(cell) || cell.trim() !== cell ? `"${cell.replaceAll('"', '""')}"` : cell;
}

function priorConditionCode(prior: DataPrior | null): string {
  if (!prior) return 'area_prior';
  const preset = scenarioPresetFor(prior);
  if (preset) return preset.id;
  return `data_prior(rho=${prior.rho},L=${prior.length_mm ?? 0},gain=${prior.region_gain.join('|')})`;
}

export function paretoExportFilename(
  kind: 'csv' | 'json' | 'svg' | 'png',
  axes?: readonly [ObjectiveId, ObjectiveId],
): string {
  if (kind === 'csv') return 'pareto-ranking.csv';
  if (kind === 'json') return 'pareto-ranking.json';
  const pair = axes ? `${axes[0]}-vs-${axes[1]}` : 'scatter';
  return `pareto-${pair}.${kind}`;
}

/** Exports all ranked Pareto rows as full-precision CSV with condition and reference metadata in line 1. */
export function exportParetoCsv(options: {
  groupKey: string;
  entries: readonly ParetoLayoutEntry[];
  objectives: ObjectiveId[];
  title: (entry: ParetoLayoutEntry) => string;
}): string {
  const { groupKey, entries, objectives, title } = options;
  const { references, analysis } = paretoGroupPoints(entries, objectives);
  if (!analysis) {
    throw new Error('请至少选择一个目标。');
  }
  const cond = parseParetoConditionKey(groupKey);
  const hasMergedSeeds = analysis.rows.some((row) => row.item.items.length > 1);
  const refPairs = analysis.objectives
    .map((o) => [o.id, paretoReferenceValue(o.id)] as const)
    .filter(([, val]) => val !== null)
    .map(([id, val]) => `${id}:${val}`);

  const comment = `# ${[
    `schema=${PARETO_REPORT_SCHEMA}`,
    `noise=${sanitizeCommentValue(cond.prior ? 'from_data_prior' : noiseModelId(cond.noise as never))}`,
    // A plugin's noise model names its options (in its id) and its code (plan 0006, P13); every other report keeps its line.
    ...(cond.noise_identity_sha256 !== undefined ? [`noise_identity_sha256=${sanitizeCommentValue(cond.noise_identity_sha256)}`] : []),
    `data_prior=${sanitizeCommentValue(priorConditionCode(cond.prior))}`,
    `conductivity_scenario=${sanitizeCommentValue(cond.scenario ?? 'nominal')}`,
    `head=${sanitizeCommentValue(cond.head ?? 'ernie')}`,
    `objectives=${analysis.objectives.map((o) => `${o.id}(${o.direction})`).join('|')}`,
    `standard64_reference=${refPairs.length ? refPairs.join('|') : 'none'}`,
    `reference_records=${references.length}`,
  ].join('; ')}`;

  const objectiveColId = (id: ObjectiveId) =>
    id === 'electrode_count' ? 'objective_electrode_count' : id;
  const objectiveHeaders = analysis.objectives.flatMap((o) => {
    const col = objectiveColId(o.id);
    return hasMergedSeeds ? [col, `${col}_min`, `${col}_max`] : [col];
  });
  const header = [
    'rank',
    'dominated_by',
    'record_id',
    'title',
    'dataset_id',
    'electrode_count',
    'seeds_merged',
    'seed_indices',
    'record_ids',
    ...objectiveHeaders,
  ].join(',');

  const rows = analysis.rows.map((row) => {
    const primary = row.item.items[0];
    const elecCount = listedElectrodeCount(primary.summary);
    const metricCells = analysis.objectives.flatMap((o, idx) => {
      const val = row.values[idx];
      if (!hasMergedSeeds) return [val];
      const range = row.item.items.length > 1 ? row.item.ranges[o.id] : [val, val];
      return [val, range ? range[0] : val, range ? range[1] : val];
    });
    const cells: (string | number | null)[] = [
      row.rank,
      row.dominated_by,
      primary.id,
      // A title holds a plugin's text isolated for the page (`isolateText`); the file holds it without the isolates.
      plainText(title(primary)),
      primary.summary.dataset_id,
      elecCount,
      row.item.items.length,
      row.item.seeds.join('|'),
      row.item.items.map((item) => item.id).join('|'),
      ...metricCells,
    ];
    return cells.map(csvCell).join(',');
  });

  return [comment, header, ...rows].join('\n') + '\n';
}

/** Exports full Pareto multi-objective ranking report as structured JSON aligned with CLI pareto output. */
export function exportParetoJson(options: {
  groupKey: string;
  entries: readonly ParetoLayoutEntry[];
  objectives: ObjectiveId[];
  axes: readonly [ObjectiveId, ObjectiveId];
  showReference: boolean;
  title: (entry: ParetoLayoutEntry) => string;
  locale?: Locale;
}): string {
  const { groupKey, entries, objectives, axes, showReference, title, locale = 'zh-CN' } = options;
  const { references, analysis } = paretoGroupPoints(entries, objectives);
  if (!analysis) {
    throw new Error('请至少选择一个目标。');
  }
  const cond = parseParetoConditionKey(groupKey);

  return (
    JSON.stringify(
      {
        schema: PARETO_REPORT_SCHEMA,
        condition: {
          noise: cond.noise,
          scenario: cond.scenario,
          head: cond.head,
          prior: cond.prior,
          // Labels and titles without the page's isolates around a plugin's text (`plainText`); the data as it is.
          labels: paretoConditionLabels(groupKey, locale, entries).map(plainText),
        },
        objectives: analysis.objectives.map((o) => o.id),
        directions: Object.fromEntries(analysis.objectives.map((o) => [o.id, o.direction])),
        axes: [axes[0], axes[1]],
        show_reference: showReference,
        reference: {
          values: Object.fromEntries(analysis.objectives.map((o) => [o.id, paretoReferenceValue(o.id)])),
          record_count: references.length,
          record_ids: references.map((r) => r.id),
        },
        rows: analysis.rows.map((row) => {
          const primary = row.item.items[0];
          const merged = row.item.items.length > 1;
          return {
            id: primary.id,
            title: plainText(title(primary)),
            dataset_id: primary.summary.dataset_id,
            electrode_count: listedElectrodeCount(primary.summary),
            rank: row.rank,
            dominated_by: row.dominated_by,
            values: Object.fromEntries(analysis.objectives.map((o, idx) => [o.id, row.values[idx]])),
            ...(merged
              ? {
                  seeds: [...row.item.seeds],
                  record_ids: row.item.items.map((item) => item.id),
                  ranges: Object.fromEntries(
                    analysis.objectives
                      .filter((o) => row.item.ranges[o.id] !== undefined)
                      .map((o) => [o.id, [...row.item.ranges[o.id]!]]),
                  ),
                }
              : {}),
          };
        }),
        excluded: analysis.excluded.map((point) => {
          const primary = point.items[0];
          const merged = point.items.length > 1;
          return {
            id: primary.id,
            title: plainText(title(primary)),
            dataset_id: primary.summary.dataset_id,
            missing: objectives.filter((oid) => {
              const v = point.values[oid];
              return typeof v !== 'number' || !Number.isFinite(v);
            }),
            ...(merged
              ? {
                  seeds: [...point.seeds],
                  record_ids: point.items.map((item) => item.id),
                }
              : {}),
          };
        }),
      },
      null,
      2,
    ) + '\n'
  );
}

const FIGURE_INK = {
  primary: '#0b0b0b',
  secondary: '#52514e',
  muted: '#6f6e69',
  axis: '#8a8984',
  grid: '#e6e5e0',
  surface: '#ffffff',
  front: '#2451d8',
  frontHalo: '#e6ecfc',
  rank2Fill: '#dbe4fb',
  rank2Stroke: '#2451d8',
  rank3Stroke: '#7b96e4',
  reference: '#3f3f46',
  badgeBg: '#eef2ff',
} as const;

const fixed = (value: number) => Number(value.toFixed(2));

function buildEnvelopePath(
  plotted: readonly ParetoPoint[],
  x: ParetoObjective,
  y: ParetoObjective,
  px: (v: number) => number,
  py: (v: number) => number,
): string {
  if (plotted.length < 2 || x.id === y.id) return '';
  const at = (p: ParetoPoint, id: ObjectiveId) => p.values[id] as number;
  const ranks2d = paretoRanks(
    plotted.map((p) => [at(p, x.id), at(p, y.id)]),
    [x.direction, y.direction],
  ).rank;
  const sameSign = x.direction === y.direction;
  const front2d = plotted
    .filter((_, idx) => ranks2d[idx] === 1)
    .sort(
      (a, b) =>
        at(a, x.id) - at(b, x.id) ||
        (sameSign ? at(b, y.id) - at(a, y.id) : at(a, y.id) - at(b, y.id)),
    );
  if (front2d.length < 2) return '';
  const cmds = [`M ${fixed(px(at(front2d[0], x.id)))} ${fixed(py(at(front2d[0], y.id)))}`];
  for (let i = 1; i < front2d.length; i++) {
    const prev = front2d[i - 1],
      curr = front2d[i],
      cornerX = x.direction === 'max' ? at(prev, x.id) : at(curr, x.id),
      cornerY = x.direction === 'max' ? at(curr, y.id) : at(prev, y.id);
    cmds.push(
      `L ${fixed(px(cornerX))} ${fixed(py(cornerY))}`,
      `L ${fixed(px(at(curr, x.id)))} ${fixed(py(at(curr, y.id)))}`,
    );
  }
  return cmds.join(' ');
}

/**
 * Builds a standalone publication-grade SVG scatter figure of the active Pareto comparison
 * (pure hex inks, white background, explicit title/subtitle/legend/axes/caption; compatible with `svgToPng`).
 */
export function paretoFigureSvg(options: {
  groupKey: string;
  entries: readonly ParetoLayoutEntry[];
  objectives: ObjectiveId[];
  axes: readonly [ObjectiveId, ObjectiveId];
  showReference: boolean;
  title: (entry: ParetoLayoutEntry) => string;
  locale: Locale;
}): string {
  const { groupKey, entries, objectives, axes, showReference, title, locale } = options;
  const tr = (text: string) => translateText(text, locale);
  const { analysis } = paretoGroupPoints(entries, objectives);
  if (!analysis || !analysis.rows.length) {
    throw new Error('请至少选择一个目标。');
  }
  const x = PARETO_OBJECTIVES.find((o) => o.id === axes[0])!;
  const y = PARETO_OBJECTIVES.find((o) => o.id === axes[1])!;
  const at = (p: ParetoPoint, id: ObjectiveId) => p.values[id] as number;
  const rankedPoints = analysis.rows.map((row) => row.item);
  const plotted = rankedPoints.filter(
    (p) => Number.isFinite(p.values[x.id]) && Number.isFinite(p.values[y.id]),
  );
  if (!plotted.length) {
    throw new Error('当前条件下没有同时具有这两项目标的记录。');
  }

  const firstId = (p: ParetoPoint) => p.items[0].id;
  const rankOf = new Map(analysis.rows.map((row) => [firstId(row.item), row.rank]));
  const xReference = showReference ? paretoReferenceValue(x.id) : null;
  const yReference = showReference ? paretoReferenceValue(y.id) : null;

  const extent = (o: ParetoObjective, ref: number | null) => [
    ...plotted.flatMap((p) => [at(p, o.id), ...(p.ranges[o.id] ?? [])]),
    ...(ref === null ? [] : [ref]),
  ];
  const xAxis = niceParetoAxis(extent(x, xReference), x.unit === 'count' ? 1 : 0);
  const yAxis = niceParetoAxis(extent(y, yReference), y.unit === 'count' ? 1 : 0);
  const [x0, x1] = [xAxis.ticks[0], xAxis.ticks[xAxis.ticks.length - 1]];
  const [y0, y1] = [yAxis.ticks[0], yAxis.ticks[yAxis.ticks.length - 1]];

  const xAxisTitle = tr(x.label) + (x.direction === 'min' ? tr('（越小越好）') : '');
  const yAxisTitle = tr(y.label) + (y.direction === 'min' ? tr('（越小越好）') : '');
  const PLOT_HEIGHT = 290;
  const yTitleLines = wrap(yAxisTitle, 11.5, PLOT_HEIGHT - 16);
  const WIDTH = 680;
  const LEFT = yTitleLines.length > 1 ? 92 : 78;
  const RIGHT = 648;
  const xTitleLines = wrap(xAxisTitle, 11.5, RIGHT - LEFT);

  const heading = tr('多目标比较（Pareto前沿）');
  // The condition and the titles without the page's isolates around a plugin's text (`plainText`).
  const condText = plainText(paretoConditionLabels(groupKey, locale, entries).join(' · '));
  const frontCount = analysis.rows.filter((r) => r.rank === 1).length;
  const totalRecords = rankedPoints.reduce((sum, p) => sum + p.items.length, 0);
  const mergedAny = rankedPoints.some((p) => p.items.length > 1);
  const countSummary = tr(
    mergedAny
      ? `${analysis.rows.length}个点（${totalRecords}条记录）参与比较，${frontCount}个位于Pareto前沿。`
      : `${analysis.rows.length}条记录参与比较，${frontCount}条位于Pareto前沿。`,
  );
  const excludedRecords = analysis.excluded.reduce((sum, p) => sum + p.items.length, 0);
  const excludedLines =
    excludedRecords > 0
      ? wrap(
          tr(
            `另有${excludedRecords}条缺少所选目标（如面积只属于搜索记录，稳健性只属于加评稳健性的坐标评价），未参与。`,
          ),
          11.5,
          WIDTH - 64,
        )
      : [];
  const subtitleLines = [
    ...wrap([condText, countSummary].filter(Boolean).join(' · '), 12, WIDTH - 64),
    ...excludedLines,
  ];

  const cornerText =
    x.direction === 'max'
      ? y.direction === 'max'
        ? '↗ ' + tr('最优方向：右上')
        : '↘ ' + tr('最优方向：右下')
      : y.direction === 'max'
        ? '↖ ' + tr('最优方向：左上')
        : '↙ ' + tr('最优方向：左下');

  const topTempPx = (v: number) => LEFT + ((v - x0) / (x1 - x0)) * (RIGHT - LEFT);
  const hasEnvelope = buildEnvelopePath(plotted, x, y, topTempPx, (v) => v) !== '';
  const hasRefLine = xReference !== null || yReference !== null;

  type LegendItem = { label: string; draw: (lx: number, ly: number) => string };
  const legendItems: LegendItem[] = [
    {
      label: cornerText,
      draw: (lx, ly) =>
        `<rect x="${lx}" y="${ly - 9}" width="8" height="12" rx="3" fill="${FIGURE_INK.badgeBg}"/>` +
        `<circle cx="${lx + 4}" cy="${ly - 3}" r="2.5" fill="${FIGURE_INK.front}"/>`,
    },
    {
      label: tr('第1层（Pareto前沿）'),
      draw: (lx, ly) => `<circle cx="${lx + 6}" cy="${ly - 3}" r="5" fill="${FIGURE_INK.front}"/>`,
    },
    {
      label: tr('第2层'),
      draw: (lx, ly) =>
        `<circle cx="${lx + 6}" cy="${ly - 3}" r="4.3" fill="${FIGURE_INK.rank2Fill}" stroke="${FIGURE_INK.rank2Stroke}" stroke-width="1.6"/>`,
    },
    {
      label: tr('第3层及以后'),
      draw: (lx, ly) =>
        `<circle cx="${lx + 6}" cy="${ly - 3}" r="3.6" fill="${FIGURE_INK.surface}" stroke="${FIGURE_INK.rank3Stroke}" stroke-width="1.3"/>`,
    },
    ...(hasEnvelope
      ? [
          {
            label: tr('二维前沿包络'),
            draw: (lx: number, ly: number) =>
              `<line x1="${lx}" y1="${ly - 3}" x2="${lx + 16}" y2="${ly - 3}" stroke="${FIGURE_INK.front}" stroke-width="1.6" stroke-dasharray="4 3"/>`,
          },
        ]
      : []),
    ...(hasRefLine
      ? [
          {
            label: tr('标准64参照（不参与排名）'),
            draw: (lx: number, ly: number) =>
              `<line x1="${lx}" y1="${ly - 3}" x2="${lx + 16}" y2="${ly - 3}" stroke="${FIGURE_INK.reference}" stroke-width="1.3" stroke-dasharray="5 3"/>`,
          },
        ]
      : []),
  ];

  const legendNodes: string[] = [];
  let lx = 32;
  let ly = 64 + subtitleLines.length * 16 + 10;
  for (const item of legendItems) {
    const itemWidth = 22 + advance(item.label) * 11 + 16;
    if (lx > 32 && lx + itemWidth > WIDTH - 24) {
      lx = 32;
      ly += 20;
    }
    legendNodes.push(
      `<g>${item.draw(lx, ly)}<text x="${lx + 20}" y="${ly + 1}" font-size="11" fill="${FIGURE_INK.primary}">${escape(item.label)}</text></g>`,
    );
    lx += itemWidth;
  }

  const top = ly + 22;
  const bottom = top + PLOT_HEIGHT;
  const px = (v: number) => LEFT + ((v - x0) / (x1 - x0)) * (RIGHT - LEFT);
  const py = (v: number) => bottom - ((v - y0) / (y1 - y0)) * PLOT_HEIGHT;
  const envelopePath = buildEnvelopePath(plotted, x, y, px, py);

  const gridNodes: string[] = [];
  xAxis.ticks.forEach((v, i) => {
    const gx = fixed(px(v));
    gridNodes.push(
      `<line x1="${gx}" y1="${top}" x2="${gx}" y2="${bottom}" stroke="${i === 0 ? FIGURE_INK.axis : FIGURE_INK.grid}" stroke-width="1" ${i === 0 ? '' : 'stroke-dasharray="3 3"'}/>`,
      `<text x="${gx}" y="${bottom + 17}" font-size="10.5" text-anchor="${i === 0 ? 'start' : i === xAxis.ticks.length - 1 ? 'end' : 'middle'}" fill="${FIGURE_INK.secondary}">${escape(paretoTickLabel(v, x.unit, xAxis.step))}</text>`,
    );
  });
  yAxis.ticks.forEach((v, i) => {
    const gy = fixed(py(v));
    gridNodes.push(
      `<line x1="${LEFT}" y1="${gy}" x2="${RIGHT}" y2="${gy}" stroke="${i === 0 ? FIGURE_INK.axis : FIGURE_INK.grid}" stroke-width="1" ${i === 0 ? '' : 'stroke-dasharray="3 3"'}/>`,
      `<text x="${LEFT - 8}" y="${fixed(gy + 3.5)}" font-size="10.5" text-anchor="end" fill="${FIGURE_INK.secondary}">${escape(paretoTickLabel(v, y.unit, yAxis.step))}</text>`,
    );
  });

  const referenceNodes: string[] = [];
  const refTitle = escape(tr('标准64参照（不参与排名）'));
  if (xReference !== null) {
    const rx = fixed(px(xReference));
    referenceNodes.push(
      `<line x1="${rx}" y1="${top}" x2="${rx}" y2="${bottom}" stroke="${FIGURE_INK.reference}" stroke-opacity="0.65" stroke-width="1.2" stroke-dasharray="6 4"><title>${refTitle}</title></line>`,
    );
  }
  if (yReference !== null) {
    const ry = fixed(py(yReference));
    referenceNodes.push(
      `<line x1="${LEFT}" y1="${ry}" x2="${RIGHT}" y2="${ry}" stroke="${FIGURE_INK.reference}" stroke-opacity="0.65" stroke-width="1.2" stroke-dasharray="6 4"><title>${refTitle}</title></line>`,
    );
  }
  if (xReference !== null && yReference !== null) {
    const rx = fixed(px(xReference));
    const ry = fixed(py(yReference) - 6);
    referenceNodes.push(
      `<path d="M ${rx} ${ry} l 6 6 l -6 6 l -6 -6 Z" fill="${FIGURE_INK.surface}" stroke="${FIGURE_INK.reference}" stroke-width="1.5"><title>${refTitle}</title></path>`,
    );
  }

  const pointTitle = (p: ParetoPoint) =>
    plainText(title(p.items[0])) + (p.items.length > 1 ? ` · ${tr(`${p.items.length}个搜索种子`)}` : '');

  // Draw higher rank numbers first so rank-1 front markers stay cleanly visible on top.
  const sortedForDraw = [...plotted].sort(
    (a, b) => (rankOf.get(firstId(b)) ?? 99) - (rankOf.get(firstId(a)) ?? 99),
  );

  const pointNodes = sortedForDraw.map((p) => {
    const id = firstId(p);
    const rank = rankOf.get(id) ?? 3;
    const cx = fixed(px(at(p, x.id)));
    const cy = fixed(py(at(p, y.id)));
    const r = rank === 1 ? 5.2 : rank === 2 ? 4.3 : 3.6;
    const xRange = p.items.length > 1 ? p.ranges[x.id] : undefined;
    const yRange = p.items.length > 1 ? p.ranges[y.id] : undefined;
    const tooltip = `${pointTitle(p)} · ${tr(x.label)} ${formatParetoValue(at(p, x.id), x.unit)} · ${tr(y.label)} ${formatParetoValue(at(p, y.id), y.unit)}`;
    const whiskers: string[] = [];
    if (xRange && xRange[1] > xRange[0]) {
      const wx0 = fixed(px(xRange[0]));
      const wx1 = fixed(px(xRange[1]));
      whiskers.push(
        `<path d="M ${wx0} ${fixed(cy - 3)} v 6 M ${wx0} ${cy} H ${wx1} M ${wx1} ${fixed(cy - 3)} v 6" stroke="${FIGURE_INK.front}" stroke-width="1" stroke-opacity="0.65" fill="none"/>`,
      );
    }
    if (yRange && yRange[1] > yRange[0]) {
      const wy0 = fixed(py(yRange[0]));
      const wy1 = fixed(py(yRange[1]));
      whiskers.push(
        `<path d="M ${fixed(cx - 3)} ${wy0} h 6 M ${cx} ${wy0} V ${wy1} M ${fixed(cx - 3)} ${wy1} h 6" stroke="${FIGURE_INK.front}" stroke-width="1" stroke-opacity="0.65" fill="none"/>`,
      );
    }
    const halo =
      rank === 1
        ? `<circle cx="${cx}" cy="${cy}" r="${fixed(r + 2.6)}" fill="${FIGURE_INK.frontHalo}"/>`
        : '';
    const circle =
      rank === 1
        ? `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${FIGURE_INK.front}" stroke="${FIGURE_INK.surface}" stroke-width="1.2"/>`
        : rank === 2
          ? `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${FIGURE_INK.rank2Fill}" stroke="${FIGURE_INK.rank2Stroke}" stroke-width="1.6"/>`
          : `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${FIGURE_INK.surface}" stroke="${FIGURE_INK.rank3Stroke}" stroke-width="1.3"/>`;
    return `<g><title>${escape(tooltip)}</title>${whiskers.join('')}${halo}${circle}</g>`;
  });

  const objListText = analysis.objectives
    .map((o) => tr(o.label))
    .join(locale === 'en' ? ', ' : '、');
  const captionLines = [
    ...wrap(tr('实心圆点表示在全部所选比较目标下均未被支配的第1层（Pareto前沿）布局；浅色或空心圆点表示后续分层。'), 10, WIDTH - 64),
    ...wrap(`${tr('比较目标')} (${objectives.length}): ${objListText}`, 10, WIDTH - 64),
  ];

  const captionY = bottom + 44 + xTitleLines.length * 14;
  const height = captionY + captionLines.length * 14 + 14;

  return (
    [
      `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${height}" viewBox="0 0 ${WIDTH} ${height}" font-family="Helvetica, Arial, 'PingFang SC', 'Noto Sans CJK SC', sans-serif">`,
      `<title>${escape(heading)}</title>`,
      `<rect width="${WIDTH}" height="${height}" fill="${FIGURE_INK.surface}"/>`,
      `<text x="32" y="36" font-size="16" font-weight="600" fill="${FIGURE_INK.primary}">${escape(heading)}</text>`,
      ...subtitleLines.map(
        (line, idx) =>
          `<text x="32" y="${56 + idx * 16}" font-size="12" fill="${FIGURE_INK.secondary}">${escape(line)}</text>`,
      ),
      ...legendNodes,
      ...gridNodes,
      ...referenceNodes,
      ...(envelopePath
        ? [
            `<path d="${envelopePath}" fill="none" stroke="${FIGURE_INK.front}" stroke-width="1.6" stroke-dasharray="5 3" stroke-opacity="0.8"/>`,
          ]
        : []),
      ...pointNodes,
      ...xTitleLines.map(
        (line, idx) =>
          `<text x="${fixed((LEFT + RIGHT) / 2)}" y="${bottom + 38 + idx * 14}" text-anchor="middle" font-size="11.5" font-weight="500" fill="${FIGURE_INK.primary}">${escape(line)}</text>`,
      ),
      ...yTitleLines.map(
        (line, idx) =>
          `<text transform="translate(${yTitleLines.length > 1 ? 16 + idx * 14 : 20} ${fixed((top + bottom) / 2)}) rotate(-90)" text-anchor="middle" font-size="11.5" font-weight="500" fill="${FIGURE_INK.primary}">${escape(line)}</text>`,
      ),
      ...captionLines.map(
        (line, idx) =>
          `<text x="32" y="${captionY + idx * 14}" font-size="10" fill="${FIGURE_INK.muted}">${escape(line)}</text>`,
      ),
      '</svg>',
    ].join('\n') + '\n'
  );
}
