'use client';

import { useEffect, useMemo, useState } from 'react';
import { followTask, isTaskRunning, sessionToken, submitTask } from '@/client/task-client';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { Button } from '@/components/ui/button';
import { downloadTextFile } from '@/features/decision/decision-download';
import type { DesignJob } from '@/lib/design-decision';
import { mappedDistanceText, personalMappedSpacing } from '@/lib/mapped-layout-spacing';
import { headEvaluationBody } from '@/lib/nearest-heads';
import type { PersonalHeadView } from '@/lib/personal-heads';
import {
  PERSONAL_LAYOUT_COUNTS, PERSONAL_LAYOUT_DEFAULT_COUNT, personalLayoutPreset, type PersonalLayoutCount,
} from '@/lib/personal-layout-presets';
import { DEFAULT_SPACING_MM, isSpacingMm, MAX_SPACING_MM, MIN_SPACING_MM, SPACING_FIELD_STEP_MM } from '@/lib/spacing';

type CheckState = { job: DesignJob; error?: never } | { job?: never; error: string } | null;
const SUBMISSION_FAILED = '布局检查未启动';
const CONNECTION_FAILED = '布局检查连接中断';

export function PersonalLayoutCheckResult({ headId, count, requiredMm, state, onUse48 }: {
  headId: string;
  count: PersonalLayoutCount;
  requiredMm: number | null;
  state: CheckState;
  onUse48: () => void;
}) {
  const { tx } = useLanguage();
  const job = state?.job;
  const running = !state || !!job && isTaskRunning(job);
  const geometry = useMemo(() => job ? personalMappedSpacing(job, headId, count, requiredMm) : null, [job, headId, count, requiredMm]);
  const status = !geometry || requiredMm === null ? 'unknown' : geometry.conflicts.length ? 'below' : 'pass';
  const score = job?.status === 'completed' ? job.result?.nominal?.field_relative : undefined;
  return <div className="mt-3 space-y-2 text-sm" data-personal-preset-check-result>
    <dl className="grid gap-2 sm:grid-cols-2" aria-live="polite">
      <div>
        <dt className="text-xs text-muted-foreground">{tx('映射后最小间距')}</dt>
        <dd className="font-mono tabular-nums">{geometry ? `${mappedDistanceText(geometry.minimumMm, requiredMm)} mm` : '—'}</dd>
      </div>
      <div>
        <dt className="text-xs text-muted-foreground">{tx(requiredMm === null ? '间距要求' : `间距要求 ${requiredMm} mm`)}</dt>
        <dd data-personal-preset-spacing-status={status} className={status === 'below' ? 'text-warning' : ''}>
          {tx(status === 'pass' ? '间距达标' : status === 'below' ? '间距未达标' : running ? '正在检查间距…' : '间距未知')}
        </dd>
      </div>
    </dl>
    {typeof score === 'number' && Number.isFinite(score) && <p className="font-mono tabular-nums">
      {tx('场重建保留率')} · {(score * 100).toFixed(2)}%
    </p>}
    {state?.error && <p role="alert" className="text-xs text-danger"><RuntimeMessage message={state.error} status="failed" /></p>}
    {job && !geometry && job.status === 'completed' &&
      <p className="text-xs text-muted-foreground">{tx('结果缺少可用的映射坐标。')}</p>}
    {job && job.status !== 'completed' &&
      <p className="text-xs text-muted-foreground">
        <RuntimeMessage message={job.message} status={job.status} queuePosition={job.queue_position} />
      </p>}
    {count === 64 && geometry && geometry.conflicts.length > 0 && <>
      <details open className="rounded-lg border border-border px-3 py-2" data-personal-preset-conflicts>
        <summary className="cursor-pointer font-medium">{tx(`冲突电极对（${geometry.conflicts.length} 对）`)}</summary>
        <ul className="mt-2 grid max-h-48 gap-1 overflow-y-auto font-mono tabular-nums sm:grid-cols-2 md:grid-cols-3">
          {geometry.conflicts.map(({ first, second, distanceMm }) =>
            <li key={`${first}-${second}`} data-personal-preset-conflict={`${first}-${second}`}>
              {`E${first} / E${second} · ${mappedDistanceText(distanceMm, requiredMm)} mm`}
            </li>)}
        </ul>
      </details>
      <Button type="button" variant="outline" size="sm" onClick={onUse48} data-personal-preset-switch-48>
        {tx('切回 48 导并检查')}
      </Button>
    </>}
  </div>;
}

function CheckOnHead({ headId, count, requiredMm, onUse48 }: {
  headId: string; count: PersonalLayoutCount; requiredMm: number | null; onUse48: () => void;
}) {
  const [state, setState] = useState<CheckState>(null);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const receive = (next: CheckState) => { if (!signal.aborted) setState(next); };
    async function check() {
      try {
        const token = await sessionToken(signal);
        signal.throwIfAborted();
        const body = headEvaluationBody(personalLayoutPreset(count), headId, DEFAULT_SPACING_MM);
        const { job } = await submitTask<{ job: DesignJob }>('design-evaluation', body,
          { token, signal, errorMessage: SUBMISSION_FAILED });
        receive({ job });
        if (isTaskRunning(job)) await followTask<DesignJob>({
          service: 'design-evaluation', initial: job, signal,
          onJob: (next) => receive({ job: next }),
          onConnection: (status, failure) => {
            if (status === 'blocked') receive({ error: failure?.message || CONNECTION_FAILED });
          },
        });
      } catch (error) {
        receive({ error: error instanceof Error && error.message ? error.message : CONNECTION_FAILED });
      }
    }
    void check();
    return () => controller.abort();
  }, [headId, count]);
  return <PersonalLayoutCheckResult headId={headId} count={count} requiredMm={requiredMm} state={state} onUse48={onUse48} />;
}

export function PersonalLayoutPresetCheck({ heads }: { heads: PersonalHeadView[] }) {
  const { tx } = useLanguage();
  const [headId, setHeadId] = useState('');
  const [count, setCount] = useState<PersonalLayoutCount>(PERSONAL_LAYOUT_DEFAULT_COUNT);
  const [spacingText, setSpacingText] = useState(String(DEFAULT_SPACING_MM));
  const requestedMm = Number(spacingText);
  const requiredMm = isSpacingMm(requestedMm) ? requestedMm : null;
  const ready = heads.filter((head) => head.status === 'ready');
  const selected = ready.find((head) => head.id === headId);

  // Changing the head, model package, table, or layout starts a fresh result immediately.
  const checkKey = selected && JSON.stringify([
    selected.id, selected.package?.package_sha256, selected.package?.table_id, selected.finished_at, count,
  ]);
  return <section id="personal-layout-presets" aria-labelledby="personal-layout-presets-heading"
    className="scroll-mt-24 rounded-xl border border-border/75 p-3.5" data-personal-layout-preset>
    <h3 className="text-sm font-semibold" id="personal-layout-presets-heading">{tx('双侧耳周布局')}</h3>
    <div className="mt-2 grid gap-2 sm:grid-cols-3">
      <label className="lab-label">
        {tx('选择个人头模')}
        <select className="lab-select mt-1.5" value={selected?.id ?? ''} onChange={(event) => setHeadId(event.target.value)}
          disabled={!ready.length} data-personal-preset-head>
          <option value="">{tx(ready.length ? '请选择头模' : '暂无就绪的个人头模')}</option>
          {ready.map((head) => <option key={head.id} value={head.id}>{head.label}</option>)}
        </select>
      </label>
      <label className="lab-label">
        {tx('电极数量')}
        <select className="lab-select mt-1.5" value={count}
          onChange={(event) => setCount(event.target.value === '64' ? 64 : PERSONAL_LAYOUT_DEFAULT_COUNT)}
          data-personal-preset-count>
          {PERSONAL_LAYOUT_COUNTS.map((option) => <option key={option} value={option}>
            {tx(option === PERSONAL_LAYOUT_DEFAULT_COUNT ? '48 导（默认）' : '64 导')}
          </option>)}
        </select>
      </label>
      <label className="lab-label">
        {tx('最小电极间距（mm）')}
        <input type="number" className="lab-select mt-1.5 font-mono tabular-nums" inputMode="decimal"
          min={MIN_SPACING_MM} max={MAX_SPACING_MM} step={SPACING_FIELD_STEP_MM} value={spacingText}
          aria-invalid={requiredMm === null || undefined} onChange={(event) => setSpacingText(event.target.value)}
          data-personal-preset-threshold />
      </label>
    </div>
    {requiredMm === null && <p className="mt-2 text-xs text-warning">{tx('请输入 0.01 至 12 mm 的间距，最多两位小数。')}</p>}
    {selected && <CheckOnHead key={checkKey} headId={selected.id} count={count} requiredMm={requiredMm}
      onUse48={() => setCount(PERSONAL_LAYOUT_DEFAULT_COUNT)} />}
    <Button type="button" variant="outline" size="sm" className="mt-3" data-personal-preset-download
      onClick={() => downloadTextFile(`periauricular-${count}.json`, JSON.stringify(personalLayoutPreset(count), null, 2), 'application/json')}>
      {tx('下载模板坐标')}
    </Button>
  </section>;
}
