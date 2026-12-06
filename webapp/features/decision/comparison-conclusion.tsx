'use client';
import { useLanguage } from '@/components/language-provider';
import { OutcomeBadge } from '@/components/retention-bar';
import type { comparisonConclusion } from '@/lib/design-decision';

export function ComparisonConclusion({ conclusion }: { conclusion: ReturnType<typeof comparisonConclusion> }) {
  const { tx } = useLanguage();
  const { summary, rows, scoreIssues, guidance, field, localization } = conclusion;
  if (scoreIssues.length) return <section aria-label={tx('对比结论')} className="lab-panel border-l-4 border-l-warning">
    <h2 className="text-lg font-semibold">{tx(summary)}</h2>
    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-ink-soft">
      {scoreIssues.map(issue => <li key={issue}>{tx(issue)}</li>)}
    </ul>
    <p className="mt-2 text-sm text-muted-foreground">{tx(guidance)}</p>
  </section>;
  return <section aria-label={tx('对比结论')} className="lab-panel border-l-4 border-l-primary">
    <h2 className="text-lg font-semibold">{tx(summary)}</h2>
    <ul className="mt-2 flex flex-wrap gap-2 text-sm">
      {rows.map(row => <li key={row.name}><OutcomeBadge outcome={row.state === 'pass' ? 'pass' : row.state === 'missing' ? 'undefined' : 'fail'} className="whitespace-normal text-sm">{tx(row.text)}</OutcomeBadge></li>)}
    </ul>
    {field && <p className="mt-2 text-sm" data-score-gap={field.state}>{tx(field.text)}</p>}
    {localization && <p className="mt-2 text-sm text-ink-soft" data-localization-gap={localization.state}>{tx(localization.text)}</p>}
  </section>;
}
