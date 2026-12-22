'use client';
import { ChevronDown } from 'lucide-react';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import {
  DEFAULT_HARDWARE_PARAMETERS,
  HARDWARE_PARAMETER_FIELDS,
  HARDWARE_PARAMETER_SOURCE_LABEL,
  hardwareArchetypes,
  hardwareParameterDrafts,
  hardwareParameterSource,
  hardwareParameterSources,
  podMountLabel,
  type HardwareParameterDrafts,
  type HardwareParameterGroup,
  type HardwareParameterId,
  type HardwareParameterProblem,
  type HardwareParameterSource,
  type HardwareParameters,
} from '@/lib/hardware-sizing';
import { cn } from '@/lib/utils';

const FIELD_BY_ID = new Map(HARDWARE_PARAMETER_FIELDS.map((field) => [field.id, field]));

/**
 * The source marker of the hardware values in use, shown wherever the limits or the S/M/L values are presented: of one
 * group when `group` is given, else of the whole set. Values with no published source keep the warning style.
 */
export function HardwareParameterSourceBadge({
  source,
  group,
  className,
}: {
  source: HardwareParameterSource;
  group?: HardwareParameterGroup;
  className?: string;
}) {
  const { tx } = useLanguage();
  return (
    <span
      data-hardware-parameter-source={source}
      data-hardware-parameter-group={group}
      className={cn(
        'inline-flex shrink-0 items-center rounded-md px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset',
        source === 'user_values'
          ? 'bg-secondary text-ink-soft ring-border'
          : 'bg-warning-surface text-warning ring-warning/25',
        className,
      )}
    >
      {tx(HARDWARE_PARAMETER_SOURCE_LABEL[source])}
    </span>
  );
}

/**
 * The hardware parameters of the sizing panel (plan 0005 slice 10, decision K9): the mount limits, the five archetypes
 * and the three-size tier factor, as typed texts. Collapsed by default; the defaults are example values with no
 * published source. The section and each group carry their own marker, so a partial edit leaves the untouched groups
 * marked as example values and a group with some values changed as partly example values.
 */
export function HardwareParametersEditor({
  drafts,
  parameters,
  problems,
  onChange,
}: {
  drafts: HardwareParameterDrafts;
  parameters: HardwareParameters;
  problems: readonly HardwareParameterProblem[];
  onChange: (drafts: HardwareParameterDrafts) => void;
}) {
  const { tx } = useLanguage();
  const source = hardwareParameterSource(parameters);
  const sources = hardwareParameterSources(parameters);
  const legend = (text: string, group: HardwareParameterGroup) => (
    <legend className="text-xs font-semibold text-foreground">
      <span className="inline-flex flex-wrap items-center gap-2">
        <span>{tx(text)}</span>
        <HardwareParameterSourceBadge source={sources[group]} group={group} />
      </span>
    </legend>
  );
  const invalid = new Set(problems.flatMap((problem) => problem.fields));
  const archetypes = hardwareArchetypes(parameters);
  const input = (id: HardwareParameterId) => {
    const field = FIELD_BY_ID.get(id)!;
    return (
      <input
        className="h-8 w-20 rounded-md border border-input bg-card px-2 font-mono text-xs text-foreground tabular-nums transition-colors outline-none hover:border-foreground/30 focus:border-foreground focus:ring-2 focus:ring-ring/15 aria-invalid:border-danger"
        type="number"
        inputMode="decimal"
        min={field.min}
        max={field.max}
        step={field.step}
        value={drafts[id]}
        aria-label={tx(field.name)}
        aria-invalid={invalid.has(id) || undefined}
        data-hardware-parameter={id}
        onChange={(event) => onChange({ ...drafts, [id]: event.target.value })}
      />
    );
  };
  const th = 'px-2.5 py-1.5 font-semibold';
  const td = 'px-2.5 py-1.5';
  return (
    <details className="group/params rounded-xl border border-border/75 bg-muted/20 p-3.5" data-hardware-parameters>
      <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 text-sm font-semibold select-none [&::-webkit-details-marker]:hidden">
        <span className="flex flex-wrap items-center gap-2">
          <span>{tx('硬件参数：安装阈值、S/M/L 尺码与覆盖系数')}</span>
          <HardwareParameterSourceBadge source={source} />
        </span>
        <ChevronDown aria-hidden className="size-4 text-muted-foreground transition-transform group-open/params:rotate-180" />
      </summary>
      <div className="mt-3 space-y-4 text-xs">
        <p className="leading-5 text-muted-foreground">
          {tx(
            '默认数值是示例值，没有公开来源：安装阈值不是测得的器件极限，S/M/L 头围、头型与百分位标签也不是实测人群数据。请换成你的硬件与目标人群的数值。每组旁的标记说明其数值是示例值、部分为示例值还是用户输入值；分析与导出按这里的数值计算，导出文件记录所用数值、各组的标记与改动过的数值。',
          )}
        </p>

        <fieldset className="min-w-0 space-y-1.5">
          {legend('安装结构阈值', 'mount_limits')}
          <div className="lab-table-frame">
            <table className="w-full min-w-[420px] text-left text-xs">
              <thead>
                <tr className="border-b border-border/75 bg-muted/55 text-ink-soft">
                  <th className={th}>{tx('安装结构')}</th>
                  <th className={th}>{tx('法向行程上限 (mm)')}</th>
                  <th className={th}>{tx('切向漂移上限 (mm)')}</th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-b border-border/60">
                  <th scope="row" className={cn(td, 'font-medium')}>{tx('刚性壳体直装')}</th>
                  <td className={td}>{input('rigidPod.strokeMm')}</td>
                  <td className={td}>{input('rigidPod.driftMm')}</td>
                </tr>
                <tr className="border-b border-border/60">
                  <th scope="row" className={cn(td, 'font-medium')}>{tx('弹性顶针/硅胶悬臂')}</th>
                  <td className={td}>{input('springPlunger.strokeMm')}</td>
                  <td className={td}>{input('springPlunger.driftMm')}</td>
                </tr>
                <tr>
                  <td colSpan={3} className={cn(td, 'text-ink-soft')}>
                    {tx(podMountLabel('slotted_rail', parameters))}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p className="leading-5 text-muted-foreground">
            {tx(
              '行程与漂移都不超过刚性上限时为刚性壳体直装；否则都不超过弹性上限时为弹性顶针；其余为分档滑槽。恰好等于上限的值归入较紧的一档。',
            )}
          </p>
        </fieldset>

        <fieldset className="min-w-0 space-y-1.5">
          {legend('尺码与头型极值', 'sizes')}
          <div className="lab-table-frame">
            <table className="w-full min-w-[620px] text-left text-xs">
              <thead>
                <tr className="border-b border-border/75 bg-muted/55 text-ink-soft">
                  <th className={th}>{tx('尺码')}</th>
                  <th className={th}>{tx('百分位标签')}</th>
                  <th className={th}>{tx('头围 (mm)')}</th>
                  <th className={th}>CI</th>
                  <th className={th}>{tx('颅顶高度 (mm)')}</th>
                </tr>
              </thead>
              <tbody>
                {(['S', 'M', 'L'] as const).map((size, i) => (
                  <tr key={size} className="border-b border-border/60" data-hardware-archetype={archetypes[i].sizeGroup}>
                    <th scope="row" className={cn(td, 'font-medium')}>{tx(archetypes[i].label)}</th>
                    <td className={td}>{input(`sizes.${size}.percentile`)}</td>
                    <td className={td}>{input(`sizes.${size}.circumferenceMm`)}</td>
                    <td className={td}>{input(`sizes.${size}.cephalicIndex`)}</td>
                    <td className={td}>{input(`sizes.${size}.vertexHeightMm`)}</td>
                  </tr>
                ))}
                {(['dolicho', 'brachy'] as const).map((shape, i) => (
                  <tr key={shape} className="border-b border-border/60 last:border-0" data-hardware-archetype={shape}>
                    <th scope="row" className={cn(td, 'font-medium')}>{tx(archetypes[3 + i].label)}</th>
                    <td className={cn(td, 'text-muted-foreground')}>—</td>
                    <td className={cn(td, 'font-mono text-muted-foreground tabular-nums')}>{drafts['sizes.M.circumferenceMm'] || '—'}</td>
                    <td className={td}>{input(`shapes.${shape}.cephalicIndex`)}</td>
                    <td className={td}>{input(`shapes.${shape}.vertexHeightMm`)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="leading-5 text-muted-foreground">
            {tx('百分位只是标签，不参与计算。长头型与圆阔头型极值沿用 M 码头围。')}
          </p>
        </fieldset>

        <fieldset className="min-w-0 space-y-1.5">
          {legend('三尺码覆盖系数', 'three_size_tier_factor')}
          {input('threeSizeTierFactor')}
          <p className="leading-5 text-muted-foreground">
            {tx('三尺码模式下，每个尺码壳体覆盖 M 码到 S 码、M 码到 L 码位移的这一比例，再加上两种头型极值。')}
          </p>
        </fieldset>

        {problems.length > 0 && (
          <ul role="alert" className="list-disc space-y-0.5 pl-4 text-danger" data-hardware-parameter-problems>
            {problems.map((problem) => (
              <li key={problem.message}>{tx(problem.message)}</li>
            ))}
          </ul>
        )}

        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={source === 'example_values_no_published_source'}
          onClick={() => onChange(hardwareParameterDrafts(DEFAULT_HARDWARE_PARAMETERS))}
        >
          {tx('恢复示例值')}
        </Button>
      </div>
    </details>
  );
}
