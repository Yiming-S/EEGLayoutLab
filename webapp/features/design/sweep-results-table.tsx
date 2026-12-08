'use client';
import { useState } from 'react';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { Button } from '@/components/ui/button';
import { METRICS } from '@/lib/lab-workflow';
import type { CapacityAnswer, DataPrior } from '@/lib/local-compute';
import { seedLabel } from '@/lib/local-compute';
import {
  exportSweepCombinationsCsv,
  exportSweepJson,
  exportSweepRunsCsv,
  sweepExportFilename,
  type SweepExportMeta,
} from '@/lib/sweep-exports';
import {
  CAPACITY_CELL_LABELS, DEFAULT_SWEEP_SORT, RUN_SOURCE_LABELS, SWEEP_DEADLINE_MARK, combinationLinks, combinationStatusLine, nextSort, priorLabel,
  regionSetLabel, regionSetTitle, runDeadline, runLinks, runSource, runStatusLabel, sortCombinations, sortRuns, sweepCapacityCell, sweepCombinations, sweepNumber, sweepPercent,
  sweepSeedsOf, type CombinationAxes, type SweepCombination, type SweepMetricKey, type SweepPreview, type SweepRecordInput, type SweepRun,
  type SweepSort, type SweepSortKey,
} from '@/lib/sweeps';
import { cn } from '@/lib/utils';

function downloadTextFile(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: `${mime};charset=utf-8` });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * The results of a sweep (plan 0005 slice 11). With one search seed, one row per run in index order; with several
 * (plan 0005 slice 12), one row per combination with the mean over its completed seeds and the minimum–maximum below,
 * and a toggle that lists each seed's run. Numeric columns sort (a combination by its mean); nothing is ranked or marked
 * best, since the spread between seeds is often as large as the differences between neighbouring combinations.
 */
/** The note of a sweep with one search seed per combination, which names that seed (the service takes any one of 0–9). */
export const sweepOneSeedNote = (seed: number) =>
  `表格逐个列出组合的结果，不做排名：每个组合只用一个搜索种子（${seed}）。原型中，定位评分在种子之间的差异常与相邻半径或电极数之间的差异相当，单个种子不足以区分相近的组合。可点击数值列标题排序。`;
/** The note of a sweep with several seeds per combination. */
export const sweepSeedsNote = (seeds: number) =>
  `每个组合用${seeds}个搜索种子运行，表格给出已完成种子的均值，下方为最小值–最大值。不做排名：范围重叠的组合无法区分；定位评分的种子范围常与相邻组合之间的差异相当。可点击数值列标题按均值排序。`;
export const SWEEP_PER_SEED_TOGGLE = '逐个种子列出';
export const SWEEP_TABLE_TITLE = '各组合结果';
const SORT_HINT = '按此列排序';

/** One run's capacity: regions_fit neutral, uncertain as a warning, refused with its message, a dash at 4 mm. */
export function SweepCapacityCell({ capacity }: { capacity: CapacityAnswer | null }) {
  const { tx } = useLanguage();
  const cell = sweepCapacityCell(capacity);
  return (
    <span data-sweep-capacity={cell.kind} className={cn('block', cell.kind === 'refused' ? 'text-danger' : cell.kind === 'uncertain' ? 'text-warning' : 'text-ink-soft')}>
      {tx(CAPACITY_CELL_LABELS[cell.kind])}
      {cell.kind === 'refused' && <span className="mt-0.5 block max-w-72 whitespace-normal text-[11px] leading-4"><RuntimeMessage message={cell.message} /></span>}
    </span>
  );
}

const axisCells = (axes: CombinationAxes, input: Pick<SweepRecordInput, 'regions' | 'data_priors'>) => {
  const set = input.regions[axes.region_set];
  const prior: DataPrior | null = (input.data_priors ?? [null])[axes.data_prior] ?? null;
  return { set, prior };
};

function AxisCells({ axes, input }: { axes: CombinationAxes; input: Pick<SweepRecordInput, 'regions' | 'data_priors'> }) {
  const { tx } = useLanguage();
  const { set, prior } = axisCells(axes, input);
  return <>
    <td className="px-2 py-1.5 tabular-nums">{axes.electrode_count}</td>
    <td className="px-2 py-1.5 tabular-nums">{axes.radius_mm}</td>
    <td className="px-2 py-1.5" title={set ? tx(regionSetTitle(set)) : undefined}>{set ? tx(regionSetLabel(set)) : '—'}</td>
    <td className="max-w-48 truncate px-2 py-1.5 font-sans" title={tx(priorLabel(prior))}>{tx(priorLabel(prior))}</td>
  </>;
}

/**
 * A run's state, with its message when it did not compute (invalid, failed, timed out, cancelled, no layout); a run its
 * time limit cut (`deadline`, batch 3) is marked, since its result is not in the result library.
 */
function RunStatus({ status, message, stored, deadline = false }: { status: string; message: string | null; stored?: boolean; deadline?: boolean }) {
  const { tx } = useLanguage();
  const label = stored && status === 'pending' ? RUN_SOURCE_LABELS.cache : runStatusLabel(status);
  return (
    <span data-sweep-run-status={status} className={cn('block font-sans', ['invalid', 'refused', 'failed', 'timeout'].includes(status) ? 'text-danger' : status === 'no_layout' ? 'text-warning' : 'text-ink-soft')}>
      {tx(label)}
      {deadline && <span className="mt-0.5 block max-w-72 whitespace-normal text-[11px] leading-4 text-warning" data-sweep-deadline>{tx(SWEEP_DEADLINE_MARK)}</span>}
      {/* A refusal's message is the capacity cell's; a cut run's message is the mark above. */}
      {message && !deadline && !['completed', 'pending', 'refused'].includes(status) && <span className="mt-0.5 block max-w-72 whitespace-normal text-[11px] leading-4"><RuntimeMessage message={message} status={status} /></span>}
    </span>
  );
}

type Column = { key: SweepSortKey | null; label: string };
const RESULT_COLUMNS: Column[] = [
  { key: 'index', label: '#' }, { key: 'electrode_count', label: 'K' }, { key: 'radius_mm', label: '每区半径（mm）' }, { key: null, label: '区域组合' },
  { key: null, label: '数据先验' }, { key: null, label: '容量' }, { key: null, label: '状态' },
  ...METRICS.map((metric) => ({ key: metric.key as SweepSortKey, label: metric.label as string })),
  { key: 'conditional_global', label: '三项最低相对评分 G' }, { key: 'median_mm', label: '定位中位误差（mm）' },
  { key: 'union_area_cm2', label: '总面积（cm²）' }, { key: 'minimum_chord_distance_mm', label: '最近电极对（mm）' },
  { key: 'elapsed_seconds', label: '计算用时（s）' }, { key: null, label: '结果来源' }, { key: null, label: '操作' },
];
export const SWEEP_RESULT_COLUMNS = RESULT_COLUMNS.map((column) => column.label);

function Header({ column, sort, onSort }: { column: Column; sort: SweepSort; onSort: (key: SweepSortKey) => void }) {
  const { tx } = useLanguage();
  const active = column.key !== null && sort.key === column.key;
  return (
    <th scope="col" className="px-2 py-2 text-left align-bottom font-medium whitespace-nowrap" aria-sort={active ? sort.direction : column.key ? 'none' : undefined}>
      {column.key ? (
        <button type="button" className={cn('inline-flex items-center gap-1 hover:text-foreground', active && 'text-primary')} title={tx(SORT_HINT)}
          data-sweep-sort={column.key} onClick={() => onSort(column.key!)}>
          {tx(column.label)}{active && <span aria-hidden>{sort.direction === 'ascending' ? '↑' : '↓'}</span>}
        </button>
      ) : tx(column.label)}
    </th>
  );
}

/** The per-run table's columns with a seed column after the prior (several seeds listed one by one). */
const SEED_COLUMN: Column = { key: null, label: '种子' };
const RUN_COLUMNS_BY_SEED: Column[] = [...RESULT_COLUMNS.slice(0, 5), SEED_COLUMN, ...RESULT_COLUMNS.slice(5)];

function HeaderRow({ columns, sort, onSort }: { columns: Column[]; sort: SweepSort; onSort: (key: SweepSortKey) => void }) {
  return <tr>{columns.map((column) => <Header key={column.label} column={column} sort={sort} onSort={onSort} />)}</tr>;
}

/** One run per row, as in slice 11; `seeded` adds its seed index after the prior. */
function RunRows({ runs, input, ar, sweepId, sort, seeded }: { runs: SweepRun[]; input: SweepRecordInput; ar: number; sweepId: string; sort: SweepSort; seeded: boolean }) {
  const { tx } = useLanguage();
  return <>
    {sortRuns(runs, sort).map((run) => {
      const links = runLinks(run, ar, sweepId), source = runSource(run), summary = run.summary;
      return (
        <tr key={run.index} className="border-t border-border/60 align-top" data-sweep-run={run.index}>
          <td className="px-2 py-1.5 tabular-nums text-muted-foreground">{run.index + 1}</td>
          <AxisCells axes={run.axes} input={input} />
          {seeded && <td className="px-2 py-1.5 tabular-nums" data-sweep-run-seed={run.axes.seed_index}>{run.axes.seed_index}</td>}
          <td className="px-2 py-1.5 font-sans"><SweepCapacityCell capacity={run.capacity} /></td>
          <td className="px-2 py-1.5"><RunStatus status={run.status} message={run.message} deadline={runDeadline(run)} /></td>
          {METRICS.map((metric) => <td key={metric.key} className="px-2 py-1.5 tabular-nums">{sweepPercent(summary?.[metric.key])}</td>)}
          <td className="px-2 py-1.5 tabular-nums">{sweepPercent(summary?.conditional_global)}</td>
          <td className="px-2 py-1.5 tabular-nums">{sweepNumber(summary?.median_mm, 1)}</td>
          <td className="px-2 py-1.5 tabular-nums">{sweepNumber(summary?.union_area_cm2, 2)}</td>
          <td className="px-2 py-1.5 tabular-nums">{sweepNumber(summary?.minimum_chord_distance_mm, 2)}</td>
          <td className="px-2 py-1.5 tabular-nums">{sweepNumber(summary?.elapsed_seconds, 1)}</td>
          <td className="px-2 py-1.5 font-sans whitespace-nowrap" data-sweep-source={source ?? 'none'}>{source ? tx(RUN_SOURCE_LABELS[source]) : '—'}</td>
          <td className="px-2 py-1.5 font-sans whitespace-nowrap">
            {links.layout && <a className="text-primary underline underline-offset-2" href={links.layout}>{tx('布局详情')}</a>}
            {links.layout && links.design && ' · '}
            {links.design && <a className="text-primary underline underline-offset-2" href={links.design}>{tx('在设计页打开')}</a>}
            {!links.layout && !links.design && '—'}
          </td>
        </tr>
      );
    })}
  </>;
}

/** A combination's mean, with its minimum–maximum below in small muted text (nothing below without a value). */
function MeanCell({ combination, metric, format }: { combination: SweepCombination; metric: SweepMetricKey; format: (value: number | null | undefined) => string }) {
  const range = combination.range[metric];
  return (
    <td className="px-2 py-1.5 tabular-nums" data-sweep-mean={metric}>
      {format(combination.mean[metric])}
      {range && <span className="block text-[10px] leading-4 text-muted-foreground" data-sweep-range={metric}>{format(range[0])}–{format(range[1])}</span>}
    </td>
  );
}

/** One combination per row: its mean scores and ranges, its seeds' state, sources and links (plan 0005 slice 12). */
function CombinationRows({ combinations, input, ar, sweepId, sort }: { combinations: SweepCombination[]; input: SweepRecordInput; ar: number; sweepId: string; sort: SweepSort }) {
  const { tx } = useLanguage();
  const number = (digits: number) => (value: number | null | undefined) => sweepNumber(value, digits);
  return <>
    {sortCombinations(combinations, sort).map((combination) => {
      const links = combinationLinks(combination, ar, sweepId);
      const sources = [...new Set(combination.runs.map(runSource).filter((source) => source !== null))];
      // Seeds that did not complete, and completed seeds the time limit cut (batch 3), each with its state.
      const open = combination.runs.filter((run) => run.status !== 'completed' || runDeadline(run));
      return (
        <tr key={combination.index} className="border-t border-border/60 align-top" data-sweep-combination={combination.index}>
          <td className="px-2 py-1.5 tabular-nums text-muted-foreground">{combination.index + 1}</td>
          <AxisCells axes={combination.axes} input={input} />
          <td className="px-2 py-1.5 font-sans"><SweepCapacityCell capacity={combination.runs[0]?.capacity ?? null} /></td>
          <td className="px-2 py-1.5 font-sans" data-sweep-seeds-completed={combination.completed}>
            <span className="block text-ink-soft">{tx(combinationStatusLine(combination))}</span>
            {open.map((run) => (
              <span key={run.index} className="mt-0.5 block" data-sweep-seed-status={run.axes.seed_index}>
                <span className="text-[11px] text-muted-foreground">{tx(seedLabel(run.axes.seed_index))}</span>
                <RunStatus status={run.status} message={run.message} deadline={runDeadline(run)} />
              </span>
            ))}
          </td>
          {METRICS.map((metric) => <MeanCell key={metric.key} combination={combination} metric={metric.key} format={sweepPercent} />)}
          <MeanCell combination={combination} metric="conditional_global" format={sweepPercent} />
          <MeanCell combination={combination} metric="median_mm" format={number(1)} />
          <MeanCell combination={combination} metric="union_area_cm2" format={number(2)} />
          <MeanCell combination={combination} metric="minimum_chord_distance_mm" format={number(2)} />
          <MeanCell combination={combination} metric="elapsed_seconds" format={number(1)} />
          <td className="px-2 py-1.5 font-sans whitespace-nowrap" data-sweep-source={sources.join(' ') || 'none'}>{sources.length ? sources.map((source) => tx(RUN_SOURCE_LABELS[source])).join(' · ') : '—'}</td>
          <td className="px-2 py-1.5 font-sans whitespace-nowrap">
            {links.layouts.map(({ seed, href }, index) => <span key={seed}>{index > 0 && ' · '}<a className="text-primary underline underline-offset-2" href={href} data-sweep-seed-link={seed}>{tx(seedLabel(seed))}</a></span>)}
            {links.layouts.length > 0 && links.design && ' · '}
            {links.design && <a className="text-primary underline underline-offset-2" href={links.design}>{tx('在设计页打开')}</a>}
            {!links.layouts.length && !links.design && '—'}
          </td>
        </tr>
      );
    })}
  </>;
}

export function SweepResultsTable({ runs, input, ar, sweepId, sweepMeta, initialSort = DEFAULT_SWEEP_SORT, initialPerSeed = false }: {
  runs: SweepRun[];
  input: SweepRecordInput;
  ar: number;
  sweepId: string;
  sweepMeta?: SweepExportMeta;
  initialSort?: SweepSort;
  /** Several seeds: list each seed's run instead of one row per combination. */
  initialPerSeed?: boolean;
}) {
  const { tx } = useLanguage();
  const [sort, setSort] = useState<SweepSort>(initialSort);
  const [perSeed, setPerSeed] = useState(initialPerSeed);
  const seedIndices = sweepSeedsOf(input), seeds = seedIndices.length, several = seeds > 1;
  const onSort = (key: SweepSortKey) => setSort((value) => nextSort(value, key));
  const isCombinationView = several && !perSeed;
  const handleExportCsv = () => {
    if (!runs.length) return;
    const content = isCombinationView
      ? exportSweepCombinationsCsv(runs, input, { sweepId, sort })
      : exportSweepRunsCsv(runs, input, { sweepId, sort });
    const filename = sweepExportFilename(sweepId, isCombinationView ? 'combinations-csv' : 'runs-csv');
    downloadTextFile(filename, content, 'text/csv');
  };
  const handleExportJson = () => {
    if (!runs.length) return;
    const content = exportSweepJson(runs, input, { sweepId, meta: sweepMeta });
    downloadTextFile(sweepExportFilename(sweepId, 'json'), content, 'application/json');
  };
  return (
    <div className="space-y-2" data-sweep-results data-sweep-view={several ? perSeed ? 'seeds' : 'combinations' : undefined}>
      <h3 className="text-sm font-semibold">{tx(SWEEP_TABLE_TITLE)}</h3>
      <p className="text-xs leading-5 text-muted-foreground" data-sweep-no-ranking>{tx(several ? sweepSeedsNote(seeds) : sweepOneSeedNote(seedIndices[0] ?? 0))}</p>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {several ? (
          <label className="inline-flex items-center gap-1.5 text-xs text-ink-soft">
            <input type="checkbox" checked={perSeed} onChange={(event) => setPerSeed(event.target.checked)} data-sweep-per-seed />
            {tx(SWEEP_PER_SEED_TOGGLE)}
          </label>
        ) : (
          <span aria-hidden="true" />
        )}
        <div className="flex flex-wrap items-center gap-1.5">
          <Button type="button" size="xs" variant="outline" disabled={!runs.length} data-sweep-export="csv" onClick={handleExportCsv}>
            {tx('导出扫描 CSV')}
          </Button>
          <Button type="button" size="xs" variant="outline" disabled={!runs.length} data-sweep-export="json" onClick={handleExportJson}>
            {tx('导出扫描 JSON')}
          </Button>
        </div>
      </div>
      <div className="lab-table-frame max-h-[32rem] overflow-y-auto">
        <table className="w-full text-xs">
          <thead className="sticky top-0 z-[1] bg-card text-muted-foreground shadow-[0_1px_0_var(--border)]">
            <HeaderRow columns={several && perSeed ? RUN_COLUMNS_BY_SEED : RESULT_COLUMNS} sort={sort} onSort={onSort} />
          </thead>
          <tbody className="font-mono">
            {several && !perSeed
              ? <CombinationRows combinations={sweepCombinations(runs)} input={input} ar={ar} sweepId={sweepId} sort={sort} />
              : <RunRows runs={runs} input={input} ar={ar} sweepId={sweepId} sort={sort} seeded={several} />}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const PREVIEW_COLUMNS = ['#', 'K', '每区半径（mm）', '区域组合', '数据先验', '容量', '状态'];
const PREVIEW_COLUMNS_BY_SEED = [...PREVIEW_COLUMNS.slice(0, 5), SEED_COLUMN.label, ...PREVIEW_COLUMNS.slice(5)];

/**
 * The runs a new sweep would have: capacity per run and its state (stored results are read, not computed); with several
 * seeds, each run's seed index after its prior.
 */
export function SweepPreviewTable({ preview }: { preview: SweepPreview }) {
  const { tx } = useLanguage();
  const seeded = sweepSeedsOf(preview.input).length > 1;
  return (
    <div className="lab-table-frame max-h-80 overflow-y-auto" data-sweep-preview-runs>
      <table className="w-full text-xs">
        <thead className="sticky top-0 z-[1] bg-card text-muted-foreground shadow-[0_1px_0_var(--border)]">
          <tr>{(seeded ? PREVIEW_COLUMNS_BY_SEED : PREVIEW_COLUMNS).map((label) => <th key={label} scope="col" className="px-2 py-2 text-left font-medium whitespace-nowrap">{tx(label)}</th>)}</tr>
        </thead>
        <tbody className="font-mono">
          {preview.runs.map((run) => (
            <tr key={run.index} className="border-t border-border/60 align-top" data-sweep-preview-run={run.index}>
              <td className="px-2 py-1.5 tabular-nums text-muted-foreground">{run.index + 1}</td>
              <AxisCells axes={run.axes} input={preview.input} />
              {seeded && <td className="px-2 py-1.5 tabular-nums" data-sweep-run-seed={run.axes.seed_index}>{run.axes.seed_index}</td>}
              <td className="px-2 py-1.5 font-sans"><SweepCapacityCell capacity={run.capacity} /></td>
              <td className="px-2 py-1.5"><RunStatus status={run.status} message={run.message} stored={run.stored} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
