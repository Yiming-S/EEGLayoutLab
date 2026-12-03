'use client';
import { useLanguage } from '@/components/language-provider';
import { OutcomeBadge } from '@/components/retention-bar';
import { qualification, SCORE_COMPARISON_UNAVAILABLE, type DecisionThresholds } from '@/lib/design-decision';
import type { SavedRecord } from '@/lib/local-library';

/** Compare scores only after confirming the two records use matching evaluation settings. */
export function ComparisonConclusion({ a, b, thresholds, scoreIssues }: { a?: SavedRecord; b?: SavedRecord; thresholds: DecisionThresholds; scoreIssues: string[] }) {
  const { tx } = useLanguage();
  if (!a && !b) return null;
  if (scoreIssues.length) return <section aria-label={tx('对比结论')} className="lab-panel border-l-4 border-l-warning">
    <h2 className="text-lg font-semibold">{tx(SCORE_COMPARISON_UNAVAILABLE)}</h2>
    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-ink-soft">
      {scoreIssues.map(issue => <li key={issue}>{tx(issue)}</li>)}
    </ul>
    <p className="mt-2 text-sm text-muted-foreground">{tx('用同一套评价设置复评两个布局后，即可查看评分差值。')}</p>
  </section>;
  const verdict = (record: SavedRecord, name: string) => {
    const q = qualification(record, thresholds);
    return { name, state: q.state, text: q.state === 'pass' ? `${name}均高于启用参考线` : q.state === 'missing' ? `${name}数据不完整：${q.missing.join('、')}`
      : `${name}低于参考线：${q.failed.join('、')}` };
  };
  const rows = [...(a ? [verdict(a, '方案A')] : []), ...(b ? [verdict(b, '方案B')] : [])];
  const passed = rows.filter(row => row.state === 'pass');
  const summary = rows.length < 2 ? (a ? '选择方案B后显示对比结论。' : '选择方案A后显示对比结论。')
    : passed.length === 2 ? '两个方案均高于全部启用参考线。'
    : passed.length === 1 ? `${passed[0].name}高于全部启用参考线。` : '两个方案均有分项低于当前参考线（全头64导仅作100%刻度，请按目标场景权衡）。';
  const fa = a?.metrics?.field_relative, fb = b?.metrics?.field_relative;
  const gap = a && b && Number.isFinite(fa) && Number.isFinite(fb) ? (fb! - fa!) * 100 : null;
  return <section aria-label={tx('对比结论')} className="lab-panel border-l-4 border-l-primary">
    <h2 className="text-lg font-semibold">{tx(summary)}</h2>
    <ul className="mt-2 flex flex-wrap gap-2 text-sm">
      {rows.map(row => <li key={row.name}><OutcomeBadge outcome={row.state === 'pass' ? 'pass' : row.state === 'missing' ? 'undefined' : 'fail'} className="whitespace-normal text-sm">{tx(row.text)}</OutcomeBadge></li>)}
    </ul>
    {gap !== null && <p className="mt-2 text-sm">{tx(Math.abs(gap) < 0.005 ? '两个方案的信号重建保留率相同。'
      : gap > 0 ? `方案B的信号重建保留率比方案A高${gap.toFixed(2)}个百分点。` : `方案B的信号重建保留率比方案A低${(-gap).toFixed(2)}个百分点。`)}</p>}
  </section>;
}
