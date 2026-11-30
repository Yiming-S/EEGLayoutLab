'use client';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import type { CapacityRegion, CapacityState } from '@/lib/local-compute';
import { DOMAIN_NAMES, MASK_NAMES } from '@/lib/ui-language';
import { cn } from '@/lib/utils';

/** A capacity site's name: a mask code, or the free mode every region of a whole-surface or low-hair search uses. */
export const capacitySiteName = (site: string) =>
  MASK_NAMES[site] ?? (site === 'whole_surface' ? DOMAIN_NAMES.whole : site === 'low_hair' ? DOMAIN_NAMES.lowHair : site);
const upper = (value: number | null) => (value === null ? '≥64' : String(value));
/** One region's line: what it needs (none under adaptive allocation), what was constructed and the upper bound. */
export const capacityRegionLine = (region: CapacityRegion, index: number) =>
  region.required === null
    ? `区域${index + 1} · ${capacitySiteName(region.site)} · 可构造 ≥${region.lower} · 上界 ${upper(region.upper)}`
    : `区域${index + 1} · ${capacitySiteName(region.site)} · 需要${region.required}个 · 可构造 ≥${region.lower} · 上界 ${upper(region.upper)}`;
export const capacityTotalLine = (total: NonNullable<Extract<CapacityState, { phase: 'ready' }>['answer']['total']>) =>
  total.required === null
    ? `合计 · 可构造 ≥${total.lower} · 上界 ${upper(total.upper)}`
    : `合计 · 需要${total.required}个 · 可构造 ≥${total.lower} · 上界 ${upper(total.upper)}`;
export const CAPACITY_UNAVAILABLE = '当前模型数据没有对应的容量表，无法预先检查容量。';
/**
 * What a verdict other than a refusal says. Neither promises a layout: the table bounds each region on its own, so even
 * when every region alone has room for its share, the spacing between regions, a common radius that shrinks when
 * regions come close and the finite search can leave the search without a layout.
 */
export const CAPACITY_VERDICT = {
  regions_fit: '每个区域单独都能容纳所需电极（不超过其可构造下界），但这不保证整个布局可以构造：区域相互靠近或重叠时共同半径会缩小，区域之间也须保持最小间距。此请求可以运行，但搜索仍可能找不到完整布局。',
  uncertain: '所需电极数介于可构造下界与容量上界之间：此请求可以运行，但搜索可能找不到完整布局。',
} as const;
export const CAPACITY_FOOTNOTE = '可构造为单个区域内贪心构造放置的电极数（下界）；上界为线性规划给出的单个区域最多电极数。';

/**
 * The capacity of the request's regions at its spacing, shown before a run (plan 0005 slice 9): a line per region with
 * the constructed lower bound and the packing upper bound, then the verdict. A request above an upper bound is refused
 * here, as the service refuses it, and its run is disabled; no other verdict is shown as a success. Nothing is shown at
 * 4 mm.
 */
export function CapacityNotice({ capacity, className }: { capacity: CapacityState; className?: string }) {
  const { tx } = useLanguage();
  if (capacity.phase === 'idle') return null;
  if (capacity.phase === 'checking')
    return <p className={cn('text-xs text-muted-foreground', className)} data-capacity="checking">{tx('正在检查各区容量…')}</p>;
  if (capacity.phase === 'unavailable')
    return <p className={cn('text-xs leading-5 text-muted-foreground', className)} data-capacity="unavailable">{tx(CAPACITY_UNAVAILABLE)}</p>;
  if (capacity.phase === 'error')
    return <p role="alert" className={cn('text-xs leading-5 text-warning', className)} data-capacity="error"><RuntimeMessage message={capacity.message} /></p>;
  const { answer } = capacity, verdict = answer.verdict!;
  return (
    <div
      className={cn('space-y-1.5 rounded-lg border px-3 py-2.5 text-xs leading-5',
        verdict === 'refused' ? 'border-danger/30 bg-danger-surface/60' : verdict === 'uncertain' ? 'border-warning/30 bg-warning-surface/70' : 'border-border/70 bg-card',
        className)}
      data-capacity={verdict}
    >
      <p className="font-medium text-foreground">{tx(`最小间距${answer.spacing_mm} mm、半径${answer.radius_mm} mm下的各区容量`)}</p>
      <ul className="space-y-0.5 font-mono tabular-nums text-ink-soft">
        {answer.regions.map((region, index) => <li key={index} data-capacity-region={region.site}>{tx(capacityRegionLine(region, index))}</li>)}
        {answer.total && <li data-capacity-total>{tx(capacityTotalLine(answer.total))}</li>}
      </ul>
      <p className={verdict === 'refused' ? 'font-medium text-danger' : verdict === 'uncertain' ? 'text-warning' : 'text-foreground'} role={verdict === 'refused' ? 'alert' : undefined}>
        {verdict === 'refused' ? <RuntimeMessage message={answer.message!} /> : tx(CAPACITY_VERDICT[verdict])}
      </p>
      <p className="text-[11px] leading-4 text-muted-foreground">{tx(CAPACITY_FOOTNOTE)}</p>
    </div>
  );
}
