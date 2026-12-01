'use client';
import { useLanguage } from '@/components/language-provider';
import { HEAD_COMPARE_NOTE, HEAD_SHARE_COLUMNS, HEAD_SHARE_TITLE, headScoreNote, headShareRows, shareText, siteName } from '@/lib/head-search';

/**
 * Under a completed search on another head (plan 0005 slice 15): where its scores come from, the share of Ernie's
 * candidate positions each site of the request kept on the head (`provenance.head_search.regions`), and the fair
 * comparison with Ernie (a search on `ernie_xh`). A malformed share table is left out; the notes stay.
 */
export function HeadSearchNote({ head, provenance }: { head: string; provenance: unknown }) {
  const { tx } = useLanguage();
  const rows = headShareRows(provenance);
  return <section className="mt-3 rounded-xl border border-border/80 bg-card/95 px-4 py-3 text-xs leading-6 text-ink-soft shadow-2xs" data-head-search={head}>
    <p>{tx(headScoreNote(head))}</p>
    {rows && <table className="mt-2 w-full text-left tabular-nums" data-head-shares>
      <caption className="text-left font-medium text-foreground">{tx(HEAD_SHARE_TITLE)}</caption>
      <thead><tr className="border-b border-border/70 text-muted-foreground">{HEAD_SHARE_COLUMNS.map((column) => <th key={column} scope="col" className="py-1 pr-3 font-medium">{tx(column)}</th>)}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index} className="border-b border-border/40 last:border-0" data-head-share={row.site}>
        <th scope="row" className="py-1 pr-3 font-normal"><span className="font-mono">{row.site}</span> {tx(siteName(row.site))}</th>
        <td className="py-1 pr-3 font-mono">{row.kept_candidates}</td>
        <td className="py-1 pr-3 font-mono">{row.ernie_candidates}</td>
        <td className="py-1 font-mono">{shareText(row.share)}</td>
      </tr>)}</tbody>
    </table>}
    <p className="mt-2">{tx(HEAD_COMPARE_NOTE)}</p>
  </section>;
}
