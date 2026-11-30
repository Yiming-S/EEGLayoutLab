'use client';
import { useLanguage } from '@/components/language-provider';
import { SEED_INDICES } from '@/lib/local-compute';

/** What the seed index changes, and how to read several (plan 0005 slice 12). */
export const SEED_HINT = '改变搜索的随机起点与定位噪声实现；0与之前的结果相同。比较几个种子的结果，可以看出单次搜索的不确定程度。';
/** An option of the seed select: 0 is named as the default. */
export const seedOptionLabel = (seed: number) => (seed === 0 ? '0（默认）' : String(seed));

/**
 * The search seed index of the design page's search (plan 0005 slice 12, decision K7): 0, the default, to 9. It sets the
 * search's random start and the localization noise realization; the request carries it only when it is not 0.
 */
export function SeedControl({ seed, onChange, disabled = false }: { seed: number; onChange: (seed: number) => void; disabled?: boolean }) {
  const { tx } = useLanguage();
  return (
    <label className="lab-label text-xs" data-seed-control data-seed={seed}>
      <span className="block text-xs font-medium text-foreground">{tx('搜索种子')}</span>
      <select className="lab-select mt-1 font-mono tabular-nums" value={seed} disabled={disabled} onChange={(event) => onChange(Number(event.target.value))}>
        {SEED_INDICES.map((value) => <option key={value} value={value}>{tx(seedOptionLabel(value))}</option>)}
      </select>
      <span className="mt-1 block text-[11px] font-normal leading-4 text-muted-foreground">{tx(SEED_HINT)}</span>
    </label>
  );
}
