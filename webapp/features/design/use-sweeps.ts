'use client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError } from '@/client/task-client';
import { cancelSweep, createSweep, deleteSweep, listSweeps, previewSweep, readSweep, resumeSweep } from '@/client/sweeps';
import type { ComputeRequest, DataPrior } from '@/lib/local-compute';
import {
  addPrior, addRegionSet, hasPrior, hasRegionSet, previewBody, previewRefusal, regionSetOf, sweepBlock, sweepDraftFrom, sweepEntry, sweepInput, sweepRunCount,
  sweepRunning, sweepShared, toggleValue, SWEEP_MAX_FAILURES, SWEEP_POLL_MS, SWEEP_PREVIEW_DELAY_MS, SWEEP_PRIOR_LIMIT, SWEEP_REGION_SET_LIMIT,
  SWEEP_RETRY_MS, SWEEP_RUN_LIMIT, type SweepDraft, type SweepSeedChoice, type SweepInput, type SweepListEntry, type SweepPreview, type SweepView,
} from '@/lib/sweeps';

export const SWEEP_UNCERTAIN = '操作返回前连接中断。请刷新扫描列表，核对已保存状态后再操作。';
type Selected = { id: string; sweep: SweepView | null; unreadable: string | null };
/** An answer the service gave (its error body has a code) is a refusal; anything else leaves the outcome unknown. */
const unknownOutcome = (caught: unknown) => !(caught instanceof ApiError) || caught.status === 0 || caught.status === 408 ||
  (caught.status >= 500 && typeof caught.data?.code !== 'string');
const messageOf = (caught: unknown, fallback: string) => caught instanceof Error && caught.message ? caught.message : fallback;

/**
 * The workspace's sweeps on the design page (plan 0005 slice 11): the list, the sweep the address selects
 * (`sweep=<id>`, held by the design controller), polling while it runs, and its writes. Reads never write; a write
 * whose outcome is unknown blocks further writes until the list is read again.
 */
export function useSweeps({ selectedId, onSelect }: { selectedId: string | null; /** Stable (a state setter). */ onSelect: (id: string | null) => void }) {
  const [directory, setDirectory] = useState<SweepListEntry[]>([]), [listed, setListed] = useState(false);
  const [selected, setSelected] = useState<Selected | null>(null);
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [uncertain, setUncertain] = useState(false);
  const [connection, setConnection] = useState<'connected' | 'reconnecting' | 'blocked'>('connected');
  const [round, setRound] = useState(0);
  const writing = useRef<AbortController | null>(null), uncertainRef = useRef(false), mounted = useRef(true);
  // Whether the error shown is a failed read of the selected sweep, which the next read that succeeds clears.
  const readFailed = useRef(false);
  const accept = useCallback((view: SweepView) => {
    setSelected((previous) => previous?.id === view.id && previous.sweep && previous.sweep.revision > view.revision
      ? previous : { id: view.id, sweep: view, unreadable: null });
    setDirectory((rows) => rows.some((row) => row.id === view.id)
      ? rows.map((row) => (row.id === view.id ? sweepEntry(view) : row)) : [sweepEntry(view), ...rows]);
  }, []);
  // The list: once, and again on reload. A read list is the saved state a visitor checks after an unknown outcome.
  useEffect(() => {
    const controller = new AbortController();
    listSweeps(controller.signal).then((rows) => {
      if (controller.signal.aborted) return;
      setDirectory(rows); setListed(true);
      if (uncertainRef.current) { uncertainRef.current = false; setUncertain(false); setError(''); }
    }).catch((caught) => { if (!controller.signal.aborted) { setListed(true); readFailed.current = false; setError(messageOf(caught, '扫描列表无法读取')); } });
    return () => { controller.abort(); };
  }, [round]);
  const readAgain = useCallback(() => {
    setConnection('connected');
    if (readFailed.current) { readFailed.current = false; setError(''); }
  }, []);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; writing.current?.abort(); };
  }, []);
  // The selected sweep: read when the address names it; a damaged record (409) is shown as such, a missing one (404)
  // leaves the address.
  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    readSweep(selectedId, controller.signal).then((view) => {
      if (!controller.signal.aborted) { accept(view); readAgain(); }
    }).catch((caught) => {
      if (controller.signal.aborted) return;
      if (caught instanceof ApiError && caught.status === 409) setSelected({ id: selectedId, sweep: null, unreadable: caught.message });
      else { readFailed.current = false; setError(messageOf(caught, '扫描无法读取')); if (caught instanceof ApiError && (caught.status === 404 || caught.status === 400)) onSelect(null); }
    });
    return () => { controller.abort(); };
  }, [selectedId, round, accept, onSelect, readAgain]);
  const current = selected && selected.id === selectedId ? selected : null;
  const sweep = current?.sweep ?? null;
  // Poll a running or cancelling sweep every second; after three failed reads in a row, stop until reloaded.
  const pollId = sweep && sweepRunning(sweep.status) ? sweep.id : null;
  useEffect(() => {
    if (!pollId) return;
    const controller = new AbortController();
    let failures = 0, timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const view = await readSweep(pollId, controller.signal);
        if (controller.signal.aborted) return;
        failures = 0; accept(view); readAgain();
        if (sweepRunning(view.status)) timer = setTimeout(poll, SWEEP_POLL_MS);
      } catch (caught) {
        if (controller.signal.aborted) return;
        failures += 1;
        setConnection(failures >= SWEEP_MAX_FAILURES ? 'blocked' : 'reconnecting');
        // An unknown write outcome keeps its message until the list is read again.
        if (!uncertainRef.current) { readFailed.current = true; setError(messageOf(caught, '扫描连接中断')); }
        if (failures < SWEEP_MAX_FAILURES) timer = setTimeout(poll, SWEEP_RETRY_MS);
      }
    };
    timer = setTimeout(poll, SWEEP_POLL_MS);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [pollId, round, accept, readAgain]);
  const perform = async (work: (signal: AbortSignal) => Promise<SweepView | string>): Promise<boolean> => {
    if (writing.current || uncertainRef.current) return false;
    const controller = new AbortController();
    writing.current = controller;
    setBusy(true); setError(''); readFailed.current = false;
    try {
      const value = await work(controller.signal);
      if (!mounted.current || controller.signal.aborted) return false;
      if (typeof value === 'string') {
        setDirectory((rows) => rows.filter((row) => row.id !== value));
        setSelected(null); onSelect(null);
      } else { accept(value); onSelect(value.id); }
      return true;
    } catch (caught) {
      if (!mounted.current || controller.signal.aborted) return false;
      const unknown = unknownOutcome(caught);
      uncertainRef.current = unknown; setUncertain(unknown);
      setError(unknown ? SWEEP_UNCERTAIN : messageOf(caught, '扫描操作失败'));
      return false;
    } finally {
      if (writing.current === controller) { writing.current = null; if (mounted.current) setBusy(false); }
    }
  };
  const removable = sweep?.id ?? (current?.unreadable ? current.id : undefined);
  return {
    directory, listed, sweep, unreadable: current?.unreadable ?? null, loading: !!selectedId && !current, error, busy, uncertain, connection,
    open: (target: string) => onSelect(target),
    close: () => onSelect(null),
    reload: () => { setConnection('connected'); setError(''); readFailed.current = false; setRound((value) => value + 1); },
    create: (input: SweepInput) => perform((signal) => createSweep(input, signal)),
    cancel: () => (sweep ? perform((signal) => cancelSweep(sweep.id, signal)) : Promise.resolve(false)),
    resume: () => (sweep ? perform((signal) => resumeSweep(sweep.id, signal)) : Promise.resolve(false)),
    remove: () => (removable ? perform((signal) => deleteSweep(removable, signal)) : Promise.resolve(false)),
  };
}

export type SweepPreviewState =
  | { phase: 'idle' }
  | { phase: 'checking' }
  | { phase: 'ready'; preview: SweepPreview }
  | { phase: 'refused'; message: string }
  | { phase: 'error'; message: string };

/** The dry run of an input, after a pause in editing, and only for the current input (as the capacity check). */
export function useSweepPreview(input: SweepInput | null): SweepPreviewState {
  const key = input ? JSON.stringify(previewBody(input)) : '';
  const [answer, setAnswer] = useState<{ key: string; state: SweepPreviewState }>({ key: '', state: { phase: 'idle' } });
  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      previewSweep(JSON.parse(key) as SweepInput, controller.signal)
        .then((preview) => { if (!controller.signal.aborted) setAnswer({ key, state: { phase: 'ready', preview } }); })
        .catch((caught) => {
          if (controller.signal.aborted) return;
          // A 4xx is the service refusing these settings (the sweep would be refused the same way).
          const refused = caught instanceof ApiError && caught.status >= 400 && caught.status < 500 && caught.status !== 404 && caught.status !== 408;
          const message = messageOf(caught, '扫描预览无法读取');
          setAnswer({ key, state: refused ? { phase: 'refused', message } : { phase: 'error', message } });
        });
    }, SWEEP_PREVIEW_DELAY_MS);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [key]);
  if (!key) return { phase: 'idle' };
  return answer.key === key ? answer.state : { phase: 'checking' };
}

/**
 * A new sweep's axes, prefilled from the design page's current search (`seed`), whose noise model, allocation,
 * objective and spacing every run shares. The region sets and priors are added from the page's current choice; the
 * search seeds per combination are the draft's own (3 by default), never the page's seed index.
 */
export function useSweepDraft(seed: ComputeRequest | null) {
  const [draft, setDraft] = useState<SweepDraft | null>(null);
  const shared = useMemo(() => (seed ? sweepShared(seed) : null), [seed]);
  const input = useMemo(() => (draft && shared ? sweepInput(draft, shared) : null), [draft, shared]);
  const count = input ? sweepRunCount(input) : 0;
  const preview = useSweepPreview(input && count >= 1 && count <= SWEEP_RUN_LIMIT ? input : null);
  const seedSet = seed ? regionSetOf(seed) : null, seedPrior: DataPrior | null = seed?.data_prior ?? null;
  const update = (change: (value: SweepDraft) => SweepDraft) => setDraft((value) => (value ? change(value) : value));
  const priorsLocked = !!shared?.noise_model;
  return {
    draft, shared, input, count, preview, priorsLocked,
    // The service refuses the settings (a 4xx preview), or its preview has no combination it can compute.
    block: draft ? sweepBlock(count, preview.phase === 'refused' ? preview.message : preview.phase === 'ready' ? previewRefusal(preview.preview) : null) : null,
    canAddRegionSet: !!draft && !!seedSet && !hasRegionSet(draft.regions, seedSet) && draft.regions.length < SWEEP_REGION_SET_LIMIT,
    canAddAreaPrior: !!draft && !priorsLocked && !hasPrior(draft.priors, null) && draft.priors.length < SWEEP_PRIOR_LIMIT,
    canAddSeedPrior: !!draft && !priorsLocked && !!seedPrior && !hasPrior(draft.priors, seedPrior) && draft.priors.length < SWEEP_PRIOR_LIMIT,
    start: () => { if (seed) setDraft(sweepDraftFrom(seed)); },
    discard: () => setDraft(null),
    toggleElectrodeCount: (total: number) => update((value) => ({ ...value, electrodeCounts: toggleValue(value.electrodeCounts, total) })),
    toggleRadius: (radius: number) => update((value) => ({ ...value, radii: toggleValue(value.radii, radius) })),
    addRegionSet: () => { if (seedSet) update((value) => ({ ...value, regions: addRegionSet(value.regions, seedSet) })); },
    removeRegionSet: (index: number) => update((value) => ({ ...value, regions: value.regions.filter((_, i) => i !== index) })),
    addAreaPrior: () => update((value) => ({ ...value, priors: addPrior(value.priors, null) })),
    addSeedPrior: () => { if (seedPrior) update((value) => ({ ...value, priors: addPrior(value.priors, seedPrior) })); },
    removePrior: (index: number) => update((value) => ({ ...value, priors: value.priors.filter((_, i) => i !== index) })),
    setSeeds: (seeds: SweepSeedChoice) => update((value) => ({ ...value, seeds })),
    setTitle: (title: string) => update((value) => ({ ...value, title })),
    setNotes: (notes: string) => update((value) => ({ ...value, notes })),
  };
}
