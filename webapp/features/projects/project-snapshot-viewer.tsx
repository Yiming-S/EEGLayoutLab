'use client';
import { useMemo, useState } from 'react';
import { useLanguage } from '@/components/language-provider';
import { LayoutFigureExport } from '@/components/layout-figure-export';
import { PerformanceSummary } from '@/components/performance-summary';
import { ExperimentResult } from '@/features/reception/experiment-result';
import type { ProjectEntry } from '@/client/projects';
import { defaultElectrodeNames, type RecordCoordinates } from '@/lib/design-decision';
import { validateLayoutPlot } from '@/lib/layout-figure';
import { packSourceResult } from '@/lib/source-reception';
import { metricDistance, metricPercent } from '@/lib/ui-language';
import { projectSnapshotView, type ProjectSnapshotView } from './project-snapshot-view';
import { ThresholdSlider } from '@/components/threshold-slider';

/**
 * The names of a layout entry's electrodes: its annotation's, else for 8 to 63 points the default 10-05 labels its
 * layout page and exports show (plan 0005 slice 7); a 64-point layout without names has none (E1 … E64). An editor
 * entry has none: its snapshot does not hold its parent's coordinates, which name a K parent's slots.
 */
function snapshotNames(view: Exclude<ProjectSnapshotView, { kind: 'source' }>): string[] | undefined {
  if (view.kind !== 'layout') return undefined;
  const xyz = view.record.layout?.xyzMm;
  if (!xyz) return undefined;
  return view.record.electrode_annotation?.electrode_names?.slice(0, xyz.length)
    ?? (xyz.length >= 8 && xyz.length < 64 ? defaultElectrodeNames(xyz) : undefined);
}

function snapshotFigureDesign(
  entry: ProjectEntry,
  view: Exclude<ProjectSnapshotView, { kind: 'source' }>,
): RecordCoordinates | null {
  const xyz = view.kind === 'layout' ? view.record.layout?.xyzMm : view.result.evaluated_xyz_mm;
  if (!xyz || xyz.length < 2 || xyz.length > 64) return null;
  const regionIndices =
    view.kind === 'layout'
      ? view.record.layout!.regionIndices
      : Array<number>(xyz.length).fill(0);
  const names = snapshotNames(view);
  try {
    validateLayoutPlot({
      xyz_mm: xyz,
      region_indices: regionIndices,
      ...(names ? { electrode_names: names } : {}),
    });
    const fallbackTitle =
      view.kind === 'layout'
        ? view.record.label || `Layout ${entry.record_id.slice(0, 8)}`
        : `Edited layout ${entry.record_id.slice(0, 8)}`;
    return {
      name: entry.title || fallbackTitle,
      xyz_mm: xyz.map((p) => [p[0], p[1], p[2]] as [number, number, number]),
      region_indices: [...regionIndices],
      ...(names ? { electrode_names: names } : {}),
    };
  } catch {
    return null;
  }
}

export function ProjectSnapshotViewer({
  entry,
  snapshot,
  snapshotJson,
}: {
  entry: ProjectEntry;
  snapshot?: unknown;
  snapshotJson?: string;
}) {
  const { tx } = useLanguage(), [ar, setAR] = useState(90);
  const parsed = useMemo(() => {
    try {
      const rawSnapshot =
        snapshot !== undefined
          ? snapshot
          : typeof snapshotJson === 'string'
            ? JSON.parse(snapshotJson)
            : undefined;
      const rawView = projectSnapshotView(entry, rawSnapshot);
      const view: ProjectSnapshotView =
        rawView.kind === 'source'
          ? { ...rawView, result: packSourceResult(rawView.result) }
          : rawView;
      const figureDesign = view.kind === 'source' ? null : snapshotFigureDesign(entry, view);
      const names = view.kind === 'source' ? undefined : snapshotNames(view);
      return { ok: true as const, view, figureDesign, names };
    } catch (error) {
      return {
        ok: false as const,
        message: error instanceof Error ? error.message : '项目科学副本格式无效',
      };
    }
  }, [entry, snapshot, snapshotJson]);
  if (!parsed.ok) return <p role="alert">{tx(parsed.message)}</p>;
  const { view, figureDesign, names } = parsed;
  if (view.kind === 'source') return <ExperimentResult result={view.result} label={entry.title} ar={ar} setAR={setAR} cached archived snapshotJson={snapshotJson} />;
  const xyz = view.kind === 'layout' ? view.record.layout!.xyzMm : view.result.evaluated_xyz_mm;
  return <div className="space-y-4">
    <p className="text-sm text-muted-foreground">{tx('直接读取项目保存的坐标与指标，不依赖原任务回执或重新计算。')}</p>
    {view.kind === 'layout' ? <>
      <ThresholdSlider label="项目副本的场景参考线 τ" value={ar} onChange={setAR} />
      <PerformanceSummary metrics={view.record.metrics} ar={ar} basis="项目保存的原始布局评价" returnHref="/projects" compact />
    </> : <section className="rounded-lg border p-4"><h3 className="font-semibold">{tx('编辑副本的原始指标')}</h3><dl className="mt-3 grid gap-3 sm:grid-cols-3">
      <div><dt>{tx('场重建保留率')}</dt><dd>{metricPercent(view.result.edited_metrics.field_relative)}</dd></div>
      <div><dt>{tx('幅度保留率')}</dt><dd>{metricPercent(view.result.edited_metrics.sensitivity_tail)}</dd></div>
      <div><dt>{tx('定位效用保留率')}</dt><dd>{metricPercent(view.result.edited_metrics.localization_relative)}</dd></div>
      <div><dt>{tx('定位中位误差')}</dt><dd>{metricDistance(view.result.edited_metrics.median_mm)}</dd></div>
      <div><dt>{tx('定位90分位误差')}</dt><dd>{metricDistance(view.result.edited_metrics.p90_mm)}</dd></div>
      <div><dt>{tx('实际电极数')}</dt><dd>{view.result.electrode_count}</dd></div>
    </dl><p className="mt-3 text-xs text-muted-foreground">{tx('编辑副本保留其独立评价协议，不进入固定64点信号仿真。')}</p></section>}
    {figureDesign && <LayoutFigureExport design={figureDesign} className="rounded-lg border p-4" />}
    <details className="rounded-lg border p-4"><summary className="cursor-pointer font-medium">{tx('查看已保存坐标')} · {xyz.length}</summary>
      <p className="mt-2 text-xs text-muted-foreground">{tx('坐标系：Ernie 原生空间，单位毫米。')}</p>
      <div className="mt-3 max-h-80 overflow-auto"><table className="w-full text-left text-sm"><thead><tr><th>{tx('电极')}</th>{view.kind === 'layout' && <th>{tx('区域')}</th>}<th>X (mm)</th><th>Y (mm)</th><th>Z (mm)</th></tr></thead><tbody>{xyz.map((point, index) => <tr key={index}><td>{names?.[index] ?? `E${index + 1}`}</td>{view.kind === 'layout' && <td>{view.record.layout!.regionIndices[index]}</td>}{point.map((value, axis) => <td key={axis} className="font-mono">{value.toFixed(6)}</td>)}</tr>)}</tbody></table></div>
    </details>
  </div>;
}
