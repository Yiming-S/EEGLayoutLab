'use client';

import { ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useLanguage } from '@/components/language-provider';
import { mm, offsetTrialCSV, offsetTrialRows, type DesignResult, type ElectrodeDesign } from '@/lib/design-decision';
import { downloadTextFile } from './decision-download';

/**
 * Every offset trial's electrodes, one row per electrode of the design (8 to 64, plan 0005 slice 5) with its name, and
 * the trial's coordinates as an importable CSV when the trial completed, i.e. passed the layout's minimum-spacing check
 * (4 mm, or the spacing of the search or evaluation, plan 0005 slice 9): a geometry-rejected trial has a pair closer
 * than that spacing, so it lists its coordinates only. A trial without a full set of coordinates is left out.
 */
export function OffsetTrialCoordinates({ design, trials }: { design: ElectrodeDesign; trials: DesignResult['trials'] }) {
  const { tx } = useLanguage();
  const shown = trials.flatMap((trial) => {
    const rows = offsetTrialRows(design, trial);
    return rows ? [{ trial, rows }] : [];
  });
  if (!shown.length) return null;
  return (
    <details className="group/trials rounded-xl border border-border/75 bg-muted/25 p-3.5" data-offset-trial-coordinates>
      <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-medium select-none [&::-webkit-details-marker]:hidden">
        <span>{tx('查看每次偏移后的电极坐标')}</span>
        <ChevronDown
          aria-hidden
          className="size-4 text-muted-foreground transition-transform group-open/trials:rotate-180"
        />
      </summary>
      <p className="mt-2 text-xs leading-5 text-muted-foreground">
        {tx(
          '每行是一个电极在此次偏移后所处的候选库位置；位移相对提交的坐标计算。点距通过的试验可导出CSV（坐标导入模板），重新导入评价；点距未通过的试验只列出坐标。',
        )}
      </p>
      {shown.map(({ trial, rows }) => (
        <div key={trial.index} className="mt-3" data-offset-trial={trial.index}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-xs font-semibold">
              {tx(`偏移试验${trial.index + 1}`)}
              {trial.status !== 'completed' && trial.message ? <> · {tx(trial.message)}</> : null}
            </h4>
            {trial.status === 'completed' && (
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => {
                  const csv = offsetTrialCSV(design, trial);
                  if (csv) downloadTextFile(`eeg-offset-trial-${trial.index + 1}.csv`, csv, 'text/csv;charset=utf-8');
                }}
              >
                {tx('导出此次偏移坐标（CSV）')}
              </Button>
            )}
          </div>
          <div className="lab-table-frame mt-2 max-h-64">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border/75 bg-muted/55 font-semibold text-ink-soft">
                  <th className="px-3 py-2">{tx('电极')}</th>
                  <th className="px-2.5 py-2">{tx('区域')}</th>
                  <th className="px-2.5 py-2">X (mm)</th>
                  <th className="px-2.5 py-2">Y (mm)</th>
                  <th className="px-2.5 py-2">Z (mm)</th>
                  <th className="px-2.5 py-2">{tx('相对提交坐标的位移')}</th>
                  <th className="px-3 py-2">{tx('候选库编号')}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.index} className="border-b border-border/60 last:border-0">
                    <td className="px-3 py-1.5 font-medium">{row.name}</td>
                    <td className="px-2.5 py-1.5 font-mono tabular-nums">{row.region}</td>
                    {/* Shown to 0.01 mm; the CSV keeps the full coordinates. */}
                    {row.xyz_mm.map((value, axis) => (
                      <td className="px-2.5 py-1.5 font-mono tabular-nums" key={axis}>
                        {value.toFixed(2)}
                      </td>
                    ))}
                    <td className="px-2.5 py-1.5 font-mono tabular-nums">{tx(mm(row.displacement_mm))}</td>
                    <td className="px-3 py-1.5 font-mono tabular-nums">{row.candidate_bank_index ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </details>
  );
}
