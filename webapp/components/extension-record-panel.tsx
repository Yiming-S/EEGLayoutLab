'use client';
import { useId } from 'react';
import { useLanguage } from '@/components/language-provider';
import {
  PLUGIN_NOISE_CHANGES_POWER, PLUGIN_NOISE_SCOPE, declaredText, directionLabel, extensionMetricRows, formatMetricValue, hasExtensions,
  pluginNoise, type ExtensionRecord,
} from '@/lib/extension-records';

/**
 * The plugins of a saved coordinate evaluation (plan 0006, slice 6), from what the record stores: the noise plugin by
 * its declared label and id, localization only, with a declared change of noise power, and each metric output with
 * its declared label, unit and direction. No plugin, discovery or service is asked; a declared label is data, shown in
 * the page's language when the plugin gave one, else in English. Nothing for a record without plugins.
 */
export function ExtensionRecordPanel({ record }: { record: ExtensionRecord }) {
  const { tx, locale } = useLanguage();
  const heading = useId();
  if (!hasExtensions(record)) return null;
  const noise = pluginNoise(record);
  const rows = extensionMetricRows(record, locale);
  return (
    <section aria-labelledby={heading} className="lab-panel space-y-3 text-sm" data-extension-record>
      <h3 id={heading} className="text-base font-semibold">{tx('插件')}</h3>
      {noise && (
        <div className="space-y-1" data-plugin-noise={noise.model.id}>
          <p>
            <span className="text-muted-foreground">{tx('噪声模型')} · </span>
            <span className="font-medium">{declaredText(noise.summary?.label, locale) || noise.model.id}</span>{' '}
            <code className="font-mono text-xs text-muted-foreground">{noise.model.id}</code>
          </p>
          <p className="text-xs text-muted-foreground">{tx(PLUGIN_NOISE_SCOPE)}</p>
          {noise.summary?.calibration === 'changes_power' && (
            <p className="text-xs text-warning" data-changes-power>{tx(PLUGIN_NOISE_CHANGES_POWER)}</p>
          )}
        </div>
      )}
      {rows.length > 0 && (
        <div className="lab-table-frame">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-border/75 bg-muted/55 text-xs font-semibold tracking-wide text-ink-soft">
                <th className="px-3 py-2">{tx('插件指标')}</th>
                <th className="px-3 py-2 text-right">{tx('保存数值')}</th>
                <th className="px-3 py-2">{tx('方向')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key} className="border-b border-border/65" data-extension-metric={row.key}>
                  <th className="px-3 py-2 font-normal">{row.label}</th>
                  <td className="px-3 py-2 text-right font-mono tabular-nums"><MetricValue value={row.value} unit={row.unit} /></td>
                  <td className="px-3 py-2 text-muted-foreground">{tx(directionLabel(row.direction))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** A plugin metric's value with its unit; a value the plugin could not give (null), or a record without the output,
 * is a dash that a screen reader reads as "no value". */
export function MetricValue({ value, unit }: { value: number | null | undefined; unit: string }) {
  const { tx } = useLanguage();
  if (value === null || value === undefined)
    return <><span aria-hidden="true">{formatMetricValue(value, unit)}</span><span className="sr-only">{tx('无值')}</span></>;
  return <>{formatMetricValue(value, unit)}</>;
}
