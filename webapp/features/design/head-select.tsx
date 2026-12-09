'use client';
import { useEffect, useState } from 'react';
import { useLanguage } from '@/components/language-provider';
import { listHeadPackages } from '@/client/robustness';
import { listPersonalHeads, PERSONAL_HEADS_UNREADABLE } from '@/client/personal-heads';
import { designHeadOptions, ERNIE_HEAD_OPTION, headScoreNote, HEAD_COMPARE_NOTE } from '@/lib/head-search';
import { HEAD_DATA_PRIOR } from '@/lib/local-compute';
import { headOptionText, mergeHeadLists, type HeadListEntry } from '@/lib/personal-heads';

export const HEADS_UNREADABLE = '头模列表读取失败';
/** The heads a search may score on after Ernie, and why a list could not be read (each list fails on its own). */
export type DesignHeadLists = { heads: HeadListEntry[]; error: string; loading?: boolean };

/**
 * The heads of the design page's selector (plan 0005 slice 15): the scientific root's packages
 * (`/api/design-evaluation/heads`), then the workspace's ready personal heads with their labels
 * (`/api/personal-heads`), read once the page edits a search. A failed list leaves the other usable.
 */
export function useDesignHeads(enabled: boolean): DesignHeadLists {
  const [lists, setLists] = useState<DesignHeadLists>({ heads: [], error: '', loading: true });
  useEffect(() => {
    if (!enabled) return;
    const abort = new AbortController();
    const settle = <T,>(promise: Promise<T>) => promise.then((value) => value, (caught) => {
      if (abort.signal.aborted) throw caught;
      return null;
    });
    void Promise.all([settle(listHeadPackages(abort.signal)), settle(listPersonalHeads(abort.signal))])
      .then(([packages, personal]) => {
        if (abort.signal.aborted) return;
        setLists({ heads: mergeHeadLists(packages?.heads ?? [], personal?.heads ?? []), error: !packages ? HEADS_UNREADABLE : !personal ? PERSONAL_HEADS_UNREADABLE : '' });
      })
      .catch(() => undefined);
    return () => abort.abort();
  }, [enabled]);
  return lists;
}

/**
 * The head a search scores on, next to the noise model and the data prior: the Ernie template head (the default), a
 * package of the scientific root, or a ready personal head named by its label (display only, decision L1). With a data
 * prior nothing runs (decision K12) and the selector says why.
 */
export function HeadSelect({ value, lists, priorRefused, onChange, disabled = false }: {
  value: string; lists: DesignHeadLists; priorRefused: boolean; onChange: (head: string) => void; disabled?: boolean;
}) {
  const { tx } = useLanguage();
  const options = designHeadOptions(lists.heads, value);
  return <div className="grid gap-1" data-head-select={value || 'ernie'}>
    <label className="lab-label">
      {tx('头模')}
      <select className="lab-select mt-2" aria-label={tx('头模')} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
        <option value="">{tx(ERNIE_HEAD_OPTION)}</option>
        {options.map((entry) => <option key={entry.head_id} value={entry.head_id}>{headOptionText(entry, tx)}</option>)}
      </select>
    </label>
    {priorRefused ? <output className="block rounded-lg border border-warning/30 bg-warning-surface/70 px-3 py-2 text-sm leading-6 text-warning" data-head-prior-refused>{tx(HEAD_DATA_PRIOR)}</output>
      : value && <span className="block text-xs leading-5 text-muted-foreground" data-head-hint>{tx(headScoreNote(value))} {tx(HEAD_COMPARE_NOTE)}</span>}
    {lists.error && <span className="block text-xs leading-5 text-muted-foreground" data-head-lists-error>{tx(lists.error)}</span>}
  </div>;
}
