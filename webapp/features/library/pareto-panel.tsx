import { useMemo, useState } from 'react';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { svgToPng } from '@/lib/layout-figure';
import { listedElectrodeCount } from '@/lib/local-library';
import { seedLabel } from '@/lib/local-compute';
import {
  exportParetoCsv,
  exportParetoJson,
  paretoExportFilename,
  paretoFigureSvg,
  paretoNoiseLabel,
  type ParetoLayoutEntry,
} from '@/lib/pareto-exports';
import type { CatalogEntry } from '@/lib/records-catalog';
import { pluginCodeLabel } from '@/lib/extension-records';
import type { Locale } from '@/lib/i18n/core';

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
import {
  DEFAULT_OBJECTIVES,
  PARETO_OBJECTIVES,
  PARETO_REFERENCE,
  aggregateSeeds,
  comparisonGroup,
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
} from '@/lib/pareto';
import {
  conductivityScenarioLabel,
  dataPriorLabel,
} from '../../contracts/scientific-options.mjs';
import { cn } from '@/lib/utils';

type LayoutEntry = Extract<CatalogEntry, { summary: unknown }>;
/** One point of the panel: a record, or the seeds of one search merged (plan 0005 slice 12). */
export type ParetoPoint = SeedAggregate<LayoutEntry>;
export const format = (value: number, unit: string) =>
  unit === 'ratio'
    ? `${(100 * value).toFixed(2)}%`
    : unit === 'mm'
      ? `${value.toFixed(1)} mm`
      : unit === 'count'
        ? Number.isInteger(value) ? String(value) : value.toFixed(1)
        : `${value.toFixed(1)} cm²`;
/**
 * Axis ticks at round steps (1, 2, 2.5 or 5 × 10^k) that cover the values. Every objective is
 * non-negative, so an axis never extends below zero. `minStep` keeps a count axis on whole numbers.
 */
export function niceAxis(values: number[], minStep = 0): { ticks: number[]; step: number } {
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
  for (let k = 0; start + k * step <= end + step * 1e-9; k++) ticks.push(Number((start + k * step).toPrecision(12)));
  return { ticks: ticks.length > 1 ? ticks : [start, start + step], step };
}
/** A tick label with only as many decimals as the step needs. */
const tickLabel = (value: number, unit: string, step: number) => {
  const scale = unit === 'ratio' ? 100 : 1,
    digits = Math.min(2, (String(Number((step * scale).toPrecision(6))).split('.')[1] ?? '').length);
  const text = (value * scale).toFixed(digits);
  return unit === 'ratio' ? `${text}%` : unit === 'mm' ? `${text} mm` : unit === 'count' ? text : `${text} cm²`;
};
/** A group's condition labels; its records label a plugin's noise model (plan 0006, slice 6). */
const groupLabel = (key: string, locale: Locale, entries: readonly LayoutEntry[]): string[] => {
  const g = JSON.parse(key) as {
    noise: unknown;
    noise_identity_sha256?: string | null;
    scenario: string | null;
    head: string | null;
    prior?: unknown;
  };
  return [
    g.prior ? dataPriorLabel(g.prior) : paretoNoiseLabel(g.noise, g.noise_identity_sha256, entries, locale),
    // A plugin's model groups by its code too (plan 0006, P13): two groups of one plugin differ by this part.
    g.noise_identity_sha256 ? pluginCodeLabel(g.noise_identity_sha256) : '',
    g.scenario ? conductivityScenarioLabel(g.scenario) : '',
    g.head ? (locale === 'en' ? `Head ${g.head}` : `头模 ${g.head}`) : '',
  ].filter(Boolean);
};

// Texts of the seed merging and the standard64 reference (plan 0005 slice 12).
export const REFERENCE_TOGGLE = '显示标准64参照';
export const REFERENCE_ROW = '标准64参照（不参与排名）';
export const referenceNote = (count: number) => `另有${count}条标准64记录作为参照绘制，不参与排名。`;
export const seedNote = (groups: number) => `同一搜索设置的${groups}组种子结果各合并为一个点（均值；表格给出范围）。`;
export const seedCount = (seeds: number) => `${seeds}个搜索种子`;
export const DROPOUT_HINT = '“随机脱落4个电极”按固定个数计，只在64、25–32和13–16电极的记录上有值；跨电极数比较请用“随机脱落1/8电极”。';
export const countLine = (points: number, records: number, front: number, merged: boolean) =>
  merged ? `${points}个点（${records}条记录）参与比较，${front}个位于Pareto前沿。` : `${points}条记录参与比较，${front}条位于Pareto前沿。`;
/** The standard64 value of an objective, where every record shares it (relative scores and 64 electrodes), else null. */
export const referenceValue = (id: ObjectiveId): number | null => PARETO_REFERENCE[id] ?? null;

/**
 * The points of one comparison group (plan 0005 slice 12): each record's objectives with its listed electrode count
 * (a search's request, a coordinate evaluation's points; 64 when neither says), the records that are standard64 itself
 * set apart as the reference, and the rest merged by search settings across seed indices. The analysis ranks the points.
 */
export function paretoPoints(entries: readonly LayoutEntry[], objectives: ObjectiveId[]) {
  const valued = entries.map((item) => ({
    item,
    values: summaryObjectives({ ...item.summary, electrode_count: listedElectrodeCount(item.summary) }) as ObjectiveValues,
  }));
  const references = valued.filter((entry) => isStandard64Reference(entry.values));
  const points = aggregateSeeds(
    valued
      .filter((entry) => !references.includes(entry))
      .map((entry) => ({ ...entry, group: seedGroup(entry.item.summary), seed: seedIndexOf(entry.item.summary) })),
  );
  const analysis = objectives.length ? paretoAnalysis(points.map((point) => ({ item: point, values: point.values })), objectives) : null;
  return { references: references.map((entry) => entry.item), points, analysis };
}
const firstId = (point: ParetoPoint) => point.items[0].id;

/**
 * Pareto ranks of the listed layouts under chosen objectives; one evaluation condition at a time. Since plan 0005
 * slice 12 a comparison spans electrode counts (the electrode count is an objective), the seeds of one search are one
 * point (their mean, with whiskers and ranges), and standard64 itself is drawn as the reference and never ranked.
 */
export function ParetoPanel({
  entries,
  title,
  onChoose,
  initialObjectives = DEFAULT_OBJECTIVES,
  initialAxes = ['field', 'localization'],
  initialShowReference = true,
}: {
  entries: CatalogEntry[];
  title: (entry: CatalogEntry) => string;
  onChoose: (id: string) => void;
  initialObjectives?: ObjectiveId[];
  initialAxes?: [ObjectiveId, ObjectiveId];
  initialShowReference?: boolean;
}) {
  const { tx, locale } = useLanguage();
  const [objectives, setObjectives] = useState<ObjectiveId[]>(initialObjectives);
  const [axes, setAxes] = useState<[ObjectiveId, ObjectiveId]>(initialAxes);
  const [showReference, setShowReference] = useState(initialShowReference);
  const [showAllRows, setShowAllRows] = useState(false);
  const [exportError, setExportError] = useState('');
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const groups = useMemo(() => {
    const map = new Map<string, LayoutEntry[]>();
    for (const entry of entries) {
      if (!('summary' in entry)) continue;
      const key = comparisonGroup(entry.summary);
      if (key) map.set(key, [...(map.get(key) ?? []), entry as LayoutEntry]);
    }
    return [...map.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [entries]);
  const [groupKey, setGroupKey] = useState('');
  const active = groups.find(([key]) => key === groupKey) ?? groups[0];
  const { references, points, analysis } = useMemo(
    () => (active ? paretoPoints(active[1], objectives) : { references: [], points: [], analysis: null }),
    [active, objectives],
  );
  if (!groups.length) return null;
  const toggle = (id: ObjectiveId) =>
    setObjectives((list) =>
      list.includes(id)
        ? list.filter((value) => value !== id)
        : PARETO_OBJECTIVES.map((o) => o.id).filter((o) => o === id || list.includes(o)),
    );
  const merged = points.filter((point) => point.items.length > 1);
  const records = (list: ParetoPoint[]) => list.reduce((sum, point) => sum + point.items.length, 0);
  const front = analysis?.rows.filter((row) => row.rank === 1) ?? [];
  const x = PARETO_OBJECTIVES.find((o) => o.id === axes[0])!,
    y = PARETO_OBJECTIVES.find((o) => o.id === axes[1])!;
  const plotted = points.filter((p) => Number.isFinite(p.values[x.id]) && Number.isFinite(p.values[y.id]));
  const at = (p: ParetoPoint, id: ObjectiveId) => p.values[id] as number;
  const rankOf = new Map(analysis?.rows.map((row) => [firstId(row.item), row.rank]) ?? []);
  // The reference of an axis whose objective standard64 fixes (relative scores, 64 electrodes), while shown.
  const xReference = showReference ? referenceValue(x.id) : null,
    yReference = showReference ? referenceValue(y.id) : null;
  const tableReference = showReference && !!analysis && analysis.objectives.some((o) => referenceValue(o.id) !== null);
  // The axes cover the points, their seed ranges and the reference.
  const extent = (o: ParetoObjective, reference: number | null) => [
    ...plotted.flatMap((p) => [at(p, o.id), ...(p.ranges[o.id] ?? [])]),
    ...(reference === null ? [] : [reference]),
  ];
  const xAxis = niceAxis(extent(x, xReference), x.unit === 'count' ? 1 : 0),
    yAxis = niceAxis(extent(y, yReference), y.unit === 'count' ? 1 : 0);
  const [x0, x1] = [xAxis.ticks[0], xAxis.ticks[xAxis.ticks.length - 1]],
    [y0, y1] = [yAxis.ticks[0], yAxis.ticks[yAxis.ticks.length - 1]];
  const W = 560,
    H = 320,
    L = 64,
    R = 18,
    T = 18,
    B = 42;
  const px = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - R),
    py = (v: number) => H - B - ((v - y0) / (y1 - y0)) * (H - T - B);
  const xTicks = xAxis.ticks,
    yTicks = yAxis.ticks;

  const envelopePath = (() => {
    if (plotted.length < 2 || x.id === y.id) return '';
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
    const cmds = [`M ${px(at(front2d[0], x.id)).toFixed(2)} ${py(at(front2d[0], y.id)).toFixed(2)}`];
    for (let i = 1; i < front2d.length; i++) {
      const prev = front2d[i - 1],
        curr = front2d[i],
        cornerX = x.direction === 'max' ? at(prev, x.id) : at(curr, x.id),
        cornerY = x.direction === 'max' ? at(curr, y.id) : at(prev, y.id);
      cmds.push(
        `L ${px(cornerX).toFixed(2)} ${py(cornerY).toFixed(2)}`,
        `L ${px(at(curr, x.id)).toFixed(2)} ${py(at(curr, y.id)).toFixed(2)}`,
      );
    }
    return cmds.join(' ');
  })();

  const cornerLabel =
    x.direction === 'max'
      ? y.direction === 'max'
        ? '最优方向：右上'
        : '最优方向：右下'
      : y.direction === 'max'
        ? '最优方向：左上'
        : '最优方向：左下';
  const cornerArrow =
    x.direction === 'max'
      ? y.direction === 'max'
        ? '↗'
        : '↘'
      : y.direction === 'max'
        ? '↖'
        : '↙';
  const activePoint = plotted.find((p) => firstId(p) === hoveredId) ?? null;
  const activeRank = activePoint ? rankOf.get(firstId(activePoint)) : undefined;
  const pointTitle = (p: ParetoPoint) => title(p.items[0]) + (p.items.length > 1 ? ` · ${tx(seedCount(p.items.length))}` : '');
  const dropoutChosen = objectives.includes('dropout') || axes.includes('dropout');

  return (
    <details className="lab-panel mt-4">
      <summary className="cursor-pointer font-semibold">{tx('多目标比较（Pareto前沿）')}</summary>
      <p className="mt-2 text-sm leading-6 text-muted-foreground">
        {tx(
          '在当前筛选的已完成布局中，找出没有被其他布局在全部所选目标上同时超过的方案（第1层）。只比较同一评价条件下的记录；历史实验按原协议单独解释。',
        )}
      </p>
      <div className="mt-3 grid gap-3 md:grid-cols-[1fr_2fr]">
        <label className="lab-label">
          {tx('评价条件')}
          <select
            className="lab-select"
            value={active?.[0] ?? ''}
            onChange={(event) => setGroupKey(event.target.value)}
          >
            {groups.map(([key, list]) => (
              <option key={key} value={key}>
                {groupLabel(key, locale, list).map((part) => tx(part)).join(' · ')} ·{' '}
                {locale === 'en'
                  ? `${list.length} ${list.length === 1 ? 'record' : 'records'}`
                  : `${list.length}条`}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="text-sm">
          <legend className="lab-label">{tx('比较目标')}</legend>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
            {PARETO_OBJECTIVES.map((o) => (
              <label key={o.id} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={objectives.includes(o.id)}
                  onChange={() => toggle(o.id)}
                  data-pareto-objective={o.id}
                />
                {tx(o.label)}
                {tx(o.direction === 'min' ? '（越小越好）' : '')}
              </label>
            ))}
          </div>
        </fieldset>
      </div>
      {dropoutChosen && (
        <p className="mt-2 text-xs leading-5 text-muted-foreground" data-pareto-dropout-hint>
          {tx(DROPOUT_HINT)}
        </p>
      )}
      {!objectives.length ? (
        <p className="mt-3 text-sm text-warning">{tx('请至少选择一个目标。')}</p>
      ) : (
        analysis && (
          <>
            <p className="mt-3 text-sm" data-pareto-count={analysis.rows.length}>
              {tx(countLine(analysis.rows.length, records(analysis.rows.map((row) => row.item)), front.length, merged.length > 0))}
              {analysis.excluded.length > 0 && (
                <span className="text-muted-foreground">
                  {tx(
                    `另有${records(analysis.excluded)}条缺少所选目标（如面积只属于搜索记录，稳健性只属于加评稳健性的坐标评价），未参与。`,
                  )}
                </span>
              )}
              {references.length > 0 && (
                <span className="text-muted-foreground" data-pareto-reference-note={references.length}>
                  {locale === 'en' && ' '}
                  {tx(referenceNote(references.length))}
                </span>
              )}
              {merged.length > 0 && (
                <span className="text-muted-foreground" data-pareto-seed-note={merged.length}>
                  {locale === 'en' && ' '}
                  {tx(seedNote(merged.length))}
                </span>
              )}
            </p>
            <div className="relative mt-2 overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead>
                  <tr className="border-b text-muted-foreground">
                    <th className="py-2">{tx('层')}</th>
                    <th>{tx('布局')}</th>
                    {analysis.objectives.map((o) => (
                      <th key={o.id}>{tx(o.label)}</th>
                    ))}
                    <th>
                      <span className="sr-only">{tx('操作')}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {tableReference && (
                    <tr className="border-b text-muted-foreground" data-pareto-reference-row>
                      <td className="py-2 tabular-nums">—</td>
                      <td>{tx(REFERENCE_ROW)}</td>
                      {analysis.objectives.map((o) => {
                        const value = referenceValue(o.id);
                        return (
                          <td key={o.id} className="tabular-nums">
                            {value === null ? '—' : format(value, o.unit)}
                          </td>
                        );
                      })}
                      <td aria-hidden="true" />
                    </tr>
                  )}
                  {(showAllRows ? analysis.rows : analysis.rows.slice(0, 20)).map((row) => {
                    const id = firstId(row.item),
                      isHovered = hoveredId === id,
                      seeds = row.item.items.length > 1;
                    return (
                      <tr
                        key={id}
                        className={cn(
                          'border-b transition-colors last:border-0',
                          isHovered && 'bg-primary/10',
                        )}
                        data-pareto-row={id}
                        data-pareto-seeds={seeds ? row.item.seeds.join(',') : undefined}
                        onMouseEnter={() => setHoveredId(id)}
                        onMouseLeave={() =>
                          setHoveredId((cur) => (cur === id ? null : cur))
                        }
                      >
                        <td className="py-2 tabular-nums font-medium">{row.rank}</td>
                        <td>
                          {title(row.item.items[0])}
                          {seeds && (
                            <span className="block text-xs text-muted-foreground">
                              {tx(seedCount(row.item.items.length))}
                              {row.item.items.map((item, k) => (
                                <span key={item.id}>
                                  {' · '}
                                  <button
                                    type="button"
                                    className="text-primary underline underline-offset-2"
                                    data-pareto-seed-link={row.item.seeds[k]}
                                    onClick={() => onChoose(item.id)}
                                  >
                                    {tx(seedLabel(row.item.seeds[k]))}
                                  </button>
                                </span>
                              ))}
                            </span>
                          )}
                          {row.dominated_by > 0 && (
                            <span className="block text-xs text-muted-foreground">
                              {tx(`被${row.dominated_by}条记录全面超过`)}
                            </span>
                          )}
                        </td>
                        {row.values.map((value, k) => {
                          const objective = analysis.objectives[k],
                            range = seeds ? row.item.ranges[objective.id] : undefined;
                          return (
                            <td key={k} className="tabular-nums">
                              {format(value, objective.unit)}
                              {range && (
                                <span className="block text-[10px] leading-4 text-muted-foreground" data-pareto-range={objective.id}>
                                  {format(range[0], objective.unit)}–{format(range[1], objective.unit)}
                                </span>
                              )}
                            </td>
                          );
                        })}
                        <td>
                          <Button
                            size="sm"
                            variant="outline"
                            onFocus={() => setHoveredId(id)}
                            onBlur={() =>
                              setHoveredId((cur) => (cur === id ? null : cur))
                            }
                            onClick={() => onChoose(id)}
                          >
                            {tx('查看布局')}
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {analysis.rows.length > 20 && (
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                {!showAllRows && (
                  <span>{tx(`只列出前20条，共${analysis.rows.length}条。`)}</span>
                )}
                <button
                  type="button"
                  className="font-medium text-primary underline underline-offset-2"
                  data-pareto-toggle-rows
                  onClick={() => setShowAllRows((prev) => !prev)}
                >
                  {tx(showAllRows ? '收起至前20条' : `展开全部（${analysis.rows.length}条）`)}
                </button>
              </div>
            )}
          </>
        )
      )}
      <div className="mt-4 flex flex-wrap items-end justify-between gap-3 text-sm">
        <div className="flex flex-wrap items-end gap-3">
          {(['横轴', '纵轴'] as const).map((name, k) => (
            <label key={name} className="lab-label">
              {tx(name)}
              <select
                className="lab-select"
                value={axes[k]}
                onChange={(event) =>
                  setAxes((a) =>
                    k
                      ? [a[0], event.target.value as ObjectiveId]
                      : [event.target.value as ObjectiveId, a[1]],
                  )
                }
              >
                {PARETO_OBJECTIVES.map((o) => (
                  <option key={o.id} value={o.id}>
                    {tx(o.label)}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <label className="inline-flex items-center gap-1.5 pb-2 text-xs text-ink-soft">
            <input
              type="checkbox"
              checked={showReference}
              onChange={(event) => setShowReference(event.target.checked)}
              data-pareto-reference-toggle
            />
            {tx(REFERENCE_TOGGLE)}
          </label>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            size="xs"
            variant="outline"
            disabled={!active || !analysis || analysis.rows.length === 0}
            data-pareto-export="csv"
            onClick={() => {
              if (!active || !analysis || !analysis.rows.length) return;
              setExportError('');
              const content = exportParetoCsv({
                groupKey: active[0],
                entries: active[1] as unknown as ParetoLayoutEntry[],
                objectives,
                title: (entry) => title(entry as CatalogEntry),
              });
              downloadBlob(new Blob([content], { type: 'text/csv;charset=utf-8' }), paretoExportFilename('csv'));
            }}
          >
            {tx('导出排名 CSV')}
          </Button>
          <Button
            type="button"
            size="xs"
            variant="outline"
            disabled={!active || !analysis}
            data-pareto-export="json"
            onClick={() => {
              if (!active || !analysis) return;
              setExportError('');
              const content = exportParetoJson({
                groupKey: active[0],
                entries: active[1] as unknown as ParetoLayoutEntry[],
                objectives,
                axes,
                showReference,
                title: (entry) => title(entry as CatalogEntry),
                locale,
              });
              downloadBlob(new Blob([content], { type: 'application/json;charset=utf-8' }), paretoExportFilename('json'));
            }}
          >
            {tx('导出排名 JSON')}
          </Button>
          <Button
            type="button"
            size="xs"
            variant="outline"
            disabled={
              !active ||
              !analysis ||
              !analysis.rows.some(
                (r) =>
                  Number.isFinite(r.item.values[x.id]) &&
                  Number.isFinite(r.item.values[y.id]),
              )
            }
            data-pareto-export="svg"
            onClick={() => {
              if (
                !active ||
                !analysis ||
                !analysis.rows.some(
                  (r) =>
                    Number.isFinite(r.item.values[x.id]) &&
                    Number.isFinite(r.item.values[y.id]),
                )
              ) {
                return;
              }
              setExportError('');
              const svg = paretoFigureSvg({
                groupKey: active[0],
                entries: active[1] as unknown as ParetoLayoutEntry[],
                objectives,
                axes,
                showReference,
                title: (entry) => title(entry as CatalogEntry),
                locale,
              });
              downloadBlob(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }), paretoExportFilename('svg', axes));
            }}
          >
            {tx('导出散点图 SVG')}
          </Button>
          <Button
            type="button"
            size="xs"
            variant="outline"
            disabled={
              !active ||
              !analysis ||
              !analysis.rows.some(
                (r) =>
                  Number.isFinite(r.item.values[x.id]) &&
                  Number.isFinite(r.item.values[y.id]),
              )
            }
            data-pareto-export="png"
            onClick={async () => {
              if (
                !active ||
                !analysis ||
                !analysis.rows.some(
                  (r) =>
                    Number.isFinite(r.item.values[x.id]) &&
                    Number.isFinite(r.item.values[y.id]),
                )
              ) {
                return;
              }
              setExportError('');
              try {
                const svg = paretoFigureSvg({
                  groupKey: active[0],
                  entries: active[1] as unknown as ParetoLayoutEntry[],
                  objectives,
                  axes,
                  showReference,
                  title: (entry) => title(entry as CatalogEntry),
                  locale,
                });
                const png = await svgToPng(svg, 3);
                downloadBlob(png, paretoExportFilename('png', axes));
              } catch {
                setExportError('散点图渲染失败。');
              }
            }}
          >
            {tx('导出散点图 PNG')}
          </Button>
        </div>
        {plotted.length > 0 && (
          <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-0.5 font-medium text-primary">
              <span aria-hidden="true">{cornerArrow}</span>
              {tx(cornerLabel)}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="inline-block size-2.5 rounded-full bg-primary" />
              {tx('第1层（Pareto前沿）')}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block size-2.5 rounded-full border-2 border-primary bg-primary/25"
              />
              {tx('第2层')}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block size-2.5 rounded-full border border-primary/50 bg-transparent"
              />
              {tx('第3层及以后')}
            </span>
            {envelopePath && (
              <span className="inline-flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="inline-block w-4 border-t-2 border-dashed border-primary/70"
                />
                {tx('二维前沿包络')}
              </span>
            )}
            {(xReference !== null || yReference !== null) && (
              <span className="inline-flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="inline-block w-4 border-t border-dashed border-foreground/55"
                />
                {tx(REFERENCE_ROW)}
              </span>
            )}
          </div>
        )}
      </div>
      {plotted.length > 0 ? (
        <div className="mt-3 max-w-[680px] space-y-2" data-pareto-scatter>
          <div className="min-h-9 rounded-md border bg-muted/25 px-3 py-1.5 text-xs flex flex-wrap items-center justify-between gap-2">
            {activePoint ? (
              <>
                <span className="font-medium text-foreground">
                  {activeRank != null && (
                    <span className="mr-2 rounded bg-primary/15 px-1.5 py-0.5 font-mono text-[11px] text-primary">
                      #{activeRank}
                    </span>
                  )}
                  {pointTitle(activePoint)}
                </span>
                <span className="font-mono tabular-nums text-muted-foreground">
                  {tx(x.label)} {format(at(activePoint, x.id), x.unit)} · {tx(y.label)}{' '}
                  {format(at(activePoint, y.id), y.unit)}
                </span>
              </>
            ) : (
              <span className="text-muted-foreground">
                {tx('悬停或聚焦图上圆点与表格行可联动查看精确指标；点击圆点直接打开布局。')}
              </span>
            )}
          </div>
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="w-full rounded-lg border bg-background/50"
          >
            <title>{tx('两项目标的散点图，前沿方案以实心点表示')}</title>
            {xTicks.map((v, i) => (
              <g key={'xg' + i}>
                <line
                  x1={px(v)}
                  y1={T}
                  x2={px(v)}
                  y2={H - B}
                  stroke="currentColor"
                  strokeOpacity={i === 0 ? 0.32 : 0.1}
                  strokeDasharray={i === 0 ? undefined : '3 3'}
                />
                <text
                  x={px(v)}
                  y={H - B + 16}
                  fontSize="10.5"
                  textAnchor={i === 0 ? 'start' : i === xTicks.length - 1 ? 'end' : 'middle'}
                  fill="currentColor"
                  opacity=".72"
                >
                  {tickLabel(v, x.unit, xAxis.step)}
                </text>
              </g>
            ))}
            {yTicks.map((v, i) => (
              <g key={'yg' + i}>
                <line
                  x1={L}
                  y1={py(v)}
                  x2={W - R}
                  y2={py(v)}
                  stroke="currentColor"
                  strokeOpacity={i === 0 ? 0.32 : 0.1}
                  strokeDasharray={i === 0 ? undefined : '3 3'}
                />
                <text
                  x={L - 6}
                  y={py(v) + 3.5}
                  fontSize="10.5"
                  textAnchor="end"
                  fill="currentColor"
                  opacity=".72"
                >
                  {tickLabel(v, y.unit, yAxis.step)}
                </text>
              </g>
            ))}
            <text
              x={(L + W - R) / 2}
              y={H - 6}
              fontSize="11.5"
              fontWeight="500"
              textAnchor="middle"
              fill="currentColor"
            >
              {tx(x.label)}
              {x.direction === 'min' ? tx('（越小越好）') : ''}
            </text>
            {/* standard64: a line on each axis it fixes, a hollow diamond where both meet. */}
            {xReference !== null && (
              <line
                x1={px(xReference)}
                y1={T}
                x2={px(xReference)}
                y2={H - B}
                stroke="currentColor"
                strokeOpacity={0.55}
                strokeDasharray="6 4"
                data-pareto-reference-line="x"
              >
                <title>{tx(REFERENCE_ROW)}</title>
              </line>
            )}
            {yReference !== null && (
              <line
                x1={L}
                y1={py(yReference)}
                x2={W - R}
                y2={py(yReference)}
                stroke="currentColor"
                strokeOpacity={0.55}
                strokeDasharray="6 4"
                data-pareto-reference-line="y"
              >
                <title>{tx(REFERENCE_ROW)}</title>
              </line>
            )}
            {xReference !== null && yReference !== null && (
              <path
                d={`M ${px(xReference).toFixed(2)} ${(py(yReference) - 6).toFixed(2)} l 6 6 l -6 6 l -6 -6 Z`}
                fill="none"
                stroke="currentColor"
                strokeWidth={1.4}
                strokeOpacity={0.8}
                data-pareto-reference-point
              >
                <title>{tx(REFERENCE_ROW)}</title>
              </path>
            )}
            {envelopePath && (
              <path
                d={envelopePath}
                fill="none"
                stroke="var(--primary)"
                strokeWidth={1.6}
                strokeDasharray="5 3"
                strokeOpacity={0.75}
              />
            )}
            {plotted.map((p) => {
              const id = firstId(p),
                rank = rankOf.get(id) ?? 3,
                isHovered = hoveredId === id,
                cx = px(at(p, x.id)),
                cy = py(at(p, y.id)),
                baseRadius = rank === 1 ? 5.2 : rank === 2 ? 4.3 : 3.5,
                xRange = p.items.length > 1 ? p.ranges[x.id] : undefined,
                yRange = p.items.length > 1 ? p.ranges[y.id] : undefined;
              return (
                <g
                  key={id}
                  className="cursor-pointer"
                  data-pareto-point={id}
                  onMouseEnter={() => setHoveredId(id)}
                  onMouseLeave={() =>
                    setHoveredId((cur) => (cur === id ? null : cur))
                  }
                  onClick={() => onChoose(id)}
                >
                  <title>
                    {`${pointTitle(p)} · ${tx(x.label)} ${format(at(p, x.id), x.unit)} · ${tx(y.label)} ${format(at(p, y.id), y.unit)}`}
                  </title>
                  {/* The seeds' minimum–maximum on each axis with a range. */}
                  {xRange && xRange[1] > xRange[0] && (
                    <path
                      d={`M ${px(xRange[0]).toFixed(2)} ${(cy - 3).toFixed(2)} v 6 M ${px(xRange[0]).toFixed(2)} ${cy.toFixed(2)} H ${px(xRange[1]).toFixed(2)} M ${px(xRange[1]).toFixed(2)} ${(cy - 3).toFixed(2)} v 6`}
                      stroke="var(--primary)"
                      strokeWidth={1}
                      strokeOpacity={0.6}
                      fill="none"
                      data-pareto-whisker="x"
                    />
                  )}
                  {yRange && yRange[1] > yRange[0] && (
                    <path
                      d={`M ${(cx - 3).toFixed(2)} ${py(yRange[0]).toFixed(2)} h 6 M ${cx.toFixed(2)} ${py(yRange[0]).toFixed(2)} V ${py(yRange[1]).toFixed(2)} M ${(cx - 3).toFixed(2)} ${py(yRange[1]).toFixed(2)} h 6`}
                      stroke="var(--primary)"
                      strokeWidth={1}
                      strokeOpacity={0.6}
                      fill="none"
                      data-pareto-whisker="y"
                    />
                  )}
                  {(rank === 1 || isHovered) && (
                    <circle
                      cx={cx}
                      cy={cy}
                      r={isHovered ? baseRadius + 4.5 : baseRadius + 2.5}
                      fill="var(--primary)"
                      fillOpacity={isHovered ? 0.22 : 0.12}
                    />
                  )}
                  <circle
                    cx={cx}
                    cy={cy}
                    r={isHovered ? baseRadius + 1.5 : baseRadius}
                    fill={
                      rank === 1
                        ? 'var(--primary)'
                        : rank === 2
                          ? 'color-mix(in srgb, var(--primary) 28%, transparent)'
                          : 'transparent'
                    }
                    stroke="var(--primary)"
                    strokeWidth={isHovered ? 2.2 : rank <= 2 ? 1.6 : 1.2}
                    strokeOpacity={rank === 1 || isHovered ? 1 : rank === 2 ? 0.8 : 0.48}
                  />
                </g>
              );
            })}
          </svg>
        </div>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">
          {tx('当前条件下没有同时具有这两项目标的记录。')}
        </p>
      )}
      {exportError && (
        <p role="alert" className="mt-2 text-xs text-danger" data-pareto-export-error>
          {tx(exportError)}
        </p>
      )}
      <p className="mt-1.5 text-xs text-muted-foreground">
        {tx('纵轴：')}
        {tx(y.label)}
        {tx('。实心点为所选全部目标下的第1层；点击打开记录。')}
      </p>
    </details>
  );
}
