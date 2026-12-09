'use client';
import { useLanguage } from '@/components/language-provider';

/* oxlint-disable next/no-html-link-for-pages -- preserve established vinext navigation */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

import { apiJson, followTask, submitTask, cancelTask, type TaskConnection, apiFetch } from '@/client/task-client';

import { safeReturnHref } from '@/lib/ui-language';
import { parseAR } from '@/lib/lab-workflow';
import { listedElectrodeCount, recordAnnotationId, type LocalLibrary, type SavedRecord } from '@/lib/local-library';
import { candidateChannelCount, receptionChannelNames } from '@/lib/reception-channels';
import { canonicalSourceRegions, type SourceRegionId } from '@/lib/source-regions';
import {
  BRAIN_REGIONS,
  packSourceJob,
  sourceKey,
  sourceBackLink,
  receptionNamesParameter,
  type SourceJob,
  type SourceRequest,
  type SourceCatalog,
} from '@/lib/source-reception';

export const running = (job: SourceJob | null) =>
  Boolean(job && ['queued', 'running', 'cancelling'].includes(job.status));
type SourceResponse = { job: SourceJob; error?: string; hit?: boolean };
const jobMessage = (job: SourceJob) =>
  job.status === 'completed'
    ? job.cached
      ? '已读取已有结果，不重新计算。'
      : '源—接收对照已计算并保存'
    : job.status === 'queued'
      ? '已加入计算队列'
      : job.status === 'running'
        ? '正在计算当前场景'
        : job.status === 'cancelling'
          ? '正在停止源实验'
          : job.message;

/**
 * The saved electrode names the page's address names for a record (`annotation_id`, read as the layout page reads
 * them), for the candidate channels of a layout of 8 to 63 electrodes (plan 0005 slice 8); null when they cannot be
 * read, and the page then names the channels with the default 10-05 labels.
 */
async function savedChannelNames(id: string, annotation: string, signal: AbortSignal): Promise<string[] | null> {
  try {
    const response = await apiFetch('/api/local-compute/library/' + id + '?annotation_id=' + annotation, { signal, cache: 'no-store' });
    if (!response.ok) return null;
    const { record } = (await response.json()) as { record?: SavedRecord };
    return record?.id === id && record.electrode_annotation?.id === annotation && record.electrode_annotation.record_id === id &&
      Array.isArray(record.electrode_annotation.electrode_names) ? record.electrode_annotation.electrode_names : null;
  } catch (reason) {
    if (signal.aborted) throw reason;
    return null;
  }
}

export function useReceptionController() {
  const { tx, locale } = useLanguage();
  const [library, setLibrary] = useState<LocalLibrary | null>(null),
    [id, setId] = useState(''),
    [ready, setReady] = useState(false);
  const [region, setRegion] = useState('frontal'),
    [waveform, setWaveform] = useState<'burst' | 'rhythm'>('burst'),
    [scale, setScale] = useState(1),
    [seed, setSeed] = useState(2026),
    [ar, setAR] = useState(90);
  const [mode, setMode] = useState<'multi_source' | 'single_source' | 'cross_region'>(
    'multi_source',
  );
  const [singleIndex, setSingleIndex] = useState(0);
  const [crossRegions, setCrossRegions] = useState<SourceRegionId[]>(['frontal', 'occipital']);
  const [catalog, setCatalog] = useState<SourceCatalog | null>(null);
  const [catalogError, setCatalogError] = useState('');
  const [back, setBack] = useState('/design'),
    [token, setToken] = useState(''),
    [fatal, setFatal] = useState(''),
    [retry, setRetry] = useState(0);
  const [connection, setConnection] = useState<TaskConnection>('connected');
  const [active, setActive] = useState<SourceJob | null>(null),
    [stored, setStored] = useState<SourceJob | null>(null),
    [submitting, setSubmitting] = useState(false);
  const [lookup, setLookup] = useState({ key: '', message: '' }),
    [error, setError] = useState({ key: '', message: '' });
  // The electrode names the address named for its record, and those read for it (null: unreadable).
  const [annotation, setAnnotation] = useState<{ record: string; id: string } | null>(null),
    [savedNames, setSavedNames] = useState<{ record: string; annotation: string; names: string[] | null } | null>(null);
  useEffect(() => {
    const restore = () => {
      const q = new URLSearchParams(window.location.search),
        value = q.get('record') ?? '';
      if (value && !/^[a-f0-9]{64}$/.test(value)) {
        setFatal('方案编号无效，请从计算记录重新选择。');
        setId(value);
        setReady(true);
        return;
      }
      setFatal('');
      const named = recordAnnotationId('/reception' + window.location.search, value);
      setAnnotation(named ? { record: value, id: named } : null);
      setRegion('frontal');
      setWaveform('burst');
      setScale(1);
      setSeed(2026);
      setSingleIndex(0);
      setCrossRegions(q.has('sources') ? canonicalSourceRegions((q.get('sources') ?? '').split(',')) : ['frontal', 'occipital']);
      setId(value);
      setAR(parseAR(q.get('ar')));
      setMode(
        q.get('sourceMode') === 'single_source'
          ? 'single_source'
          : q.get('sourceMode') === 'cross_region' ? 'cross_region' : 'multi_source',
      );
      const rawSource = q.get('source')?.trim() ?? '';
      if (
        rawSource !== '' &&
        Number.isInteger(Number(rawSource)) &&
        Number(rawSource) >= 0 &&
        Number(rawSource) < 256
      )
        setSingleIndex(Number(rawSource));
      if (BRAIN_REGIONS.some(([key]) => key === q.get('region')))
        setRegion(q.get('region')!);
      if (q.get('wave') === 'rhythm') setWaveform('rhythm');
      const rawScale = q.get('scale')?.trim() ?? '';
      if (rawScale !== '' && [0, 0.5, 1, 2, 4].includes(Number(rawScale)))
        setScale(Number(rawScale));
      const rawSeed = q.get('seed')?.trim() ?? '';
      if (
        rawSeed !== '' &&
        Number.isInteger(Number(rawSeed)) &&
        Number(rawSeed) >= 0 &&
        Number(rawSeed) <= 9999
      )
        setSeed(Number(rawSeed));
      const from = q.get('returnTo');
      setBack(safeReturnHref(from, '/design'));
      setReady(true);
    };
    restore();
    window.addEventListener('popstate', restore);
    return () => window.removeEventListener('popstate', restore);
  }, []);
  useEffect(() => {
    const c = new AbortController();
    void Promise.all([
      apiFetch('/api/source-reception/layouts', {
        signal: c.signal,
        cache: 'no-store',
      }),
      apiFetch('/api/source-reception/health', {
        signal: c.signal,
        cache: 'no-store',
      }),
    ])
      .then(async ([l, h]) => {
        if (!l.ok || !h.ok)
          throw new Error('信号仿真服务暂不可用，请稍后重试。');
        const data = (await l.json()) as LocalLibrary,
          health = (await h.json()) as {
            token: string;
            active_job: SourceJob | null;
          };
        if (c.signal.aborted) return;
        setLibrary(data);
        setToken(health.token);
        setConnection('connected');
        setActive(packSourceJob(health.active_job));
        setFatal('');
      })
      .catch((e) => {
        if (!c.signal.aborted) setFatal(e.message);
      });
    return () => c.abort();
  }, [retry]);
  useEffect(() => {
    if (mode === 'multi_source') return;
    const c = new AbortController();
    apiFetch('/api/source-reception/catalog', {
      signal: c.signal,
      cache: 'no-store',
    })
      .then(async (r) => {
        const data = (await r.json()) as SourceCatalog & { error?: string };
        if (!r.ok) throw new Error(data.error);
        return data;
      })
      .then((value) => {
        if (!c.signal.aborted) {
          setCatalog(value);
          setCatalogError('');
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) setCatalogError(e.message);
      });
    return () => c.abort();
  }, [mode, retry]);
  const records = useMemo(
    () =>
      library?.records.filter(
        (r) => r.status === 'completed' && r.dataset_id !== 'offline_radius',
      ) ?? [],
    [library],
  );
  const selected = records.find((r) => r.id === id);
  const request = useMemo<SourceRequest>(() => {
    const common = { record_id: id, waveform, artifact_scale: scale, seed, region_definition: 'dk40-six-roi-v1' as const };
    return mode === 'cross_region'
      ? { ...common, mode, brain_regions: canonicalSourceRegions(crossRegions) }
      : mode === 'single_source'
      ? { ...common, mode, source_index: singleIndex }
      : { ...common, mode, brain_region: region };
  }, [
    id,
    region,
    waveform,
    scale,
    seed,
    mode,
    singleIndex,
    crossRegions,
  ]);
  const key = sourceKey(request);
  const currentKey = useRef(key);
  useLayoutEffect(() => { currentKey.current = key; }, [key]);
  const validSources = mode !== 'cross_region' || crossRegions.length > 0;
  const job =
    active && sourceKey(active.request) === key
      ? active
      : stored && sourceKey(stored.request) === key
        ? stored
        : null;
  const result =
    job?.status === 'completed' &&
    job.result &&
    sourceKey(job.result.request) === key
      ? job.result
      : null;
  const returnHref = sourceBackLink(back, ar);
  // The layout's electrode count: its result's candidate channels, else as the list gives it (unknown before the list).
  const resultCount = result?.layout ? candidateChannelCount(result) : null;
  const electrodeCount = resultCount ?? (selected ? listedElectrodeCount(selected) : null);
  // A layout of 8 to 63 keeps the names its address named (plan 0005 slice 8); a 64-point page keeps its address.
  const savedAnnotation = annotation?.record === id ? annotation.id : undefined;
  const namesParameter = receptionNamesParameter(electrodeCount ?? 0, savedAnnotation);
  const namedResult = resultCount !== null && resultCount < 64;
  useEffect(() => {
    if (!namedResult || !savedAnnotation) return;
    const c = new AbortController(), record = id, wanted = savedAnnotation;
    void savedChannelNames(record, wanted, c.signal)
      .then((names) => { if (!c.signal.aborted) setSavedNames({ record, annotation: wanted, names }); })
      .catch(() => { /* Aborted: a newer record or annotation is being read. */ });
    return () => c.abort();
  }, [namedResult, id, savedAnnotation]);
  const saved = savedAnnotation && savedNames?.record === id && savedNames.annotation === savedAnnotation ? savedNames : null;
  // The candidate channels' names: the saved ones once read, else (and when unreadable) the default 10-05 labels.
  const channelNames = result && namedResult ? receptionChannelNames(result, saved?.names) : null;
  const namesNotice = !!saved && !!result && namedResult &&
    JSON.stringify(channelNames) !== JSON.stringify(saved.names) ? '所选电极名称无法读取，已使用默认10-05名称。' : '';
  const here = `/reception?record=${id}&ar=${ar}${namesParameter}&region=${region}&wave=${waveform}&scale=${scale}&seed=${seed}&sourceMode=${mode}&source=${singleIndex}${mode === 'cross_region' ? '&sources=' + encodeURIComponent(canonicalSourceRegions(crossRegions).join(',')) : ''}&returnTo=${encodeURIComponent(returnHref)}`;
  useEffect(() => {
    if (ready) window.history.replaceState(null, '', here);
  }, [ready, here]);
  useEffect(() => {
    if (!token || !selected || !ready || !validSources) return;
    const c = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const value = await apiJson<SourceResponse>('/api/source-reception/lookup', {
          method: 'POST', signal: c.signal, token,
          headers: { 'Content-Type': 'application/json' }, body: key,
          errorMessage: '缓存读取失败',
        });
        if (c.signal.aborted) return;
        if (value.hit) {
          const packed = packSourceJob(value.job);
          setStored(packed);
          // A lookup hit can be a shared pending task, rather than a saved result.
          // Follow the selected task even when health restored an earlier task; drop stale completed active results
          // from an earlier scenario so two full waveform buffers are not retained simultaneously.
          setActive((a) =>
            running(packed) || (a && sourceKey(a.request) === key)
              ? packed
              : a && !running(a)
                ? null
                : a,
          );
        }
        setLookup({
          key,
          message: value.hit
            ? jobMessage(value.job)
            : '该源场景尚未计算。点击下方按钮运行；改变AR不触发计算。',
        });
        setError({ key, message: '' });
      } catch (e) {
        if (!c.signal.aborted)
          setError({
            key,
            message: e instanceof Error ? e.message : '读取失败',
          });
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      c.abort();
    };
  }, [key, token, selected, ready, validSources]);
  const busy = running(active) && connection !== 'blocked';
  const activeId = active?.id;
  const activeRequestKey = active ? sourceKey(active.request) : '';
  const activeSnapshot = useRef(active);
  useLayoutEffect(() => { activeSnapshot.current = active; }, [active]);
  useEffect(() => {
    const initial = activeSnapshot.current;
    if (!busy || !activeId || !initial) return;
    const c = new AbortController(), jobId = activeId, activeKey = activeRequestKey;
    void followTask({
      service: 'source-reception', initial, signal: c.signal,
      onJob(value) {
        const packed = packSourceJob(value);
        setActive((a) => a?.id === jobId ? packed : a);
        if (!running(packed)) {
          setStored((s) =>
            s && sourceKey(s.request) === activeKey
              ? packed.status === 'completed'
                ? packed
                : null
              : null,
          );
        }
        if (currentKey.current === activeKey)
          setLookup({ key: activeKey, message: jobMessage(packed) });
      },
      onConnection(state, failure) {
        setConnection(state);
        if (currentKey.current === activeKey)
          setError({ key: activeKey, message: failure?.message ?? '' });
        if (state === 'blocked') setFatal(failure?.message ?? '任务连接中断');
      },
    }).catch(() => { /* The connection callback reports failures; abort is silent. */ });
    return () => c.abort();
  }, [activeId, activeRequestKey, busy]);
  const submit = async () => {
    if (!selected || busy || submitting || !token || !validSources) return;
    setSubmitting(true);
    setError({ key, message: '' });
    try {
      const data = await submitTask<SourceResponse>('source-reception', key, {
        errorMessage: '服务器正忙，请稍后手动重试',
      });
      if (currentKey.current !== key) return;
      const packed = packSourceJob(data.job);
      setConnection('connected');
      setFatal('');
      setActive(packed);
      setStored((s) =>
        packed.status === 'completed'
          ? packed
          : s && sourceKey(s.request) === key
            ? s
            : null,
      );
      setLookup({ key, message: jobMessage(packed) });
    } catch (e) {
      if (currentKey.current === key)
        setError({ key, message: e instanceof Error ? e.message : '提交失败' });
    } finally {
      setSubmitting(false);
    }
  };
  const cancel = async () => {
    if (!active || !token) return;
    const jobId = active.id;
    try {
      const data = await cancelTask<SourceResponse>('source-reception', jobId);
      const packed = packSourceJob(data.job);
      setActive((a) => a?.id === jobId ? packed : a);
      const cancelledKey = sourceKey(packed.request);
      if (currentKey.current === cancelledKey)
        setLookup({ key: cancelledKey, message: jobMessage(packed) });
    } catch {
      if (currentKey.current === key)
        setError({ key, message: '停止请求失败，请刷新服务确认任务状态' });
    }
  };
  return {
    tx,
    locale,
    library,
    id,
    setId,
    ready,
    region,
    setRegion,
    waveform,
    setWaveform,
    scale,
    setScale,
    seed,
    setSeed,
    ar,
    setAR,
    mode,
    setMode,
    crossRegions,
    setCrossRegions,
    validSources,
    singleIndex,
    setSingleIndex,
    catalog,
    catalogError,
    token,
    fatal,
    setRetry,
    active,
    connection,
    submitting,
    lookup,
    error,
    records,
    selected,
    request,
    key,
    job,
    result,
    returnHref,
    here,
    electrodeCount,
    channelNames,
    namesNotice,
    busy,
    submit,
    cancel,
  };
}
