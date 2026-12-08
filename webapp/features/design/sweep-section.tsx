'use client';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { Button } from '@/components/ui/button';
import { useConfirmDialog } from '@/components/ui/confirm-dialog';
import { TimeLimitField, useTimeLimit, type TimeLimitControl } from '@/components/local-compute-panel';
import { parseTimeLimit, type ComputeRequest } from '@/lib/local-compute';
import { HEAD_SWEEP_ONLY } from '@/lib/head-search';
import {
  SWEEP_CURRENT_LABELS, SWEEP_DEFAULT_TITLE, SWEEP_ELECTRODE_COUNTS, SWEEP_NOTES_LIMIT, SWEEP_RADII_MM, SWEEP_RUN_LIMIT,
  SWEEP_RUN_STATUSES, SWEEP_SEED_CHOICES, SWEEP_SEED_LABELS, SWEEP_STATUS_LABELS, SWEEP_TIME_LIMIT_NOTE, SWEEP_TITLE_LIMIT, priorLabel, regionSetLabel,
  regionSetTitle, runStatusLabel, sharedLabels, sweepActions, sweepProgress, sweepSeedsOf, sweepShareOf, sweepStatusLabel, sweepTimeLimitOf,
  sweepWithTimeLimit, type SweepListEntry, type SweepView,
} from '@/lib/sweeps';
import { cn } from '@/lib/utils';
import { SweepPreviewTable, SweepResultsTable } from './sweep-results-table';
import { useSweepDraft, useSweeps } from './use-sweeps';

export const SWEEP_INTRO = '扫描按电极总数 × 每区半径 × 区域组合 × 数据先验 × 搜索种子的全部组合运行半径搜索，最多500个组合；噪声、配额、优化目标与最小间距取自上方表单。组合逐个提交，一次只运行一个，其他计算任务最多等待一个组合；服务重启后扫描自动继续。';
export const SWEEP_SEED_HINT = '新建每区半径约束方案后才能新建扫描。';
export const SWEEP_START_NOTE = '扫描建立后立即开始运行；同一工作区一次只运行一个扫描。';
export const SWEEP_PRIORS_LOCKED = '已选择空间相关噪声：扫描只使用面积先验（数据先验自带噪声结构）。';
export const SWEEP_ADD_HINT = '在上方表单选择其他位置组合或数据先验后，可继续加入（区域组合最多36项，数据先验最多4项）。';
export const SWEEP_DELETE_MESSAGE = '删除扫描记录及其进度；已计算的结果仍保留在计算记录中。此操作无法撤销。';
export const SWEEP_BLOCKED = '扫描状态无法读取，已停止自动刷新。';
/** The detail's label of the runs' time limit (batch 3). */
export const TIME_LIMIT_DETAIL = '每个组合的时间上限（秒）';

/**
 * Why the page's search cannot seed a sweep: a read-only area record, a head other than Ernie (sweeps run on the Ernie
 * template head only, plan 0005 slice 15, decision R2), no placement choice, or an invalid spacing.
 */
export function sweepSeedHint({ editing, hasChoice, spacingOk, head = false }: { editing: boolean; hasChoice: boolean; spacingOk: boolean; head?: boolean }) {
  if (!editing) return SWEEP_SEED_HINT;
  if (head) return HEAD_SWEEP_ONLY;
  if (!hasChoice) return '请先选择与区域数量兼容的位置组合。';
  return spacingOk ? null : '请先修正电极直径与边缘间隙。';
}
/** A sweep's title as the visitor typed it; only the default title is the interface's own text. */
const useTitle = () => {
  const { tx } = useLanguage();
  return (title: string) => (title === SWEEP_DEFAULT_TITLE ? tx(title) : title);
};
export const sweepCountLine = (count: number) => `组合数：${count}（上限${SWEEP_RUN_LIMIT}）`;
export const previewSummaryLine = (counts: { pending: number; stored: number; refused: number; invalid: number }) =>
  `${counts.pending}个待运行（其中${counts.stored}个已有结果，直接读取） · ${counts.refused}个超出容量 · ${counts.invalid}个配置无效`;
export const sweepDoneLine = (done: number, runnable: number) => `已结束${done}/${runnable}个组合`;
export const currentRunLine = (index: number) => `当前组合 #${index + 1}`;

const chip = (active: boolean) => cn('rounded-lg border px-1.5 py-1.5 text-center font-mono text-xs font-medium tabular-nums transition-colors',
  active ? 'border-primary bg-primary/10 text-primary' : 'border-border bg-card text-ink-soft hover:border-foreground/30');

export function SweepDirectory({ entries, listed, selectedId, onOpen }: {
  entries: SweepListEntry[]; listed: boolean; selectedId: string | null; onOpen: (id: string) => void;
}) {
  const { tx, date } = useLanguage();
  const title = useTitle();
  if (!listed) return <p className="text-sm text-muted-foreground">{tx('正在读取扫描列表…')}</p>;
  if (!entries.length) return <p className="text-sm text-muted-foreground" data-sweep-directory="empty">{tx('还没有保存的扫描。')}</p>;
  return (
    <ul className="max-h-56 divide-y divide-border/60 overflow-y-auto rounded-lg border border-border bg-card" aria-label={tx('已保存扫描')} data-sweep-directory>
      {entries.map((entry) => {
        const progress = entry.status === 'unreadable' ? null : sweepProgress(entry.counts);
        return (
          <li key={entry.id}>
            <button type="button" onClick={() => onOpen(entry.id)} aria-current={entry.id === selectedId ? 'true' : undefined} data-sweep-entry={entry.id}
              className={cn('flex w-full flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 px-3 py-2 text-left text-sm hover:bg-secondary/60', entry.id === selectedId && 'bg-primary/8')}>
              {entry.status === 'unreadable' ? <>
                <span className="font-medium text-danger">{tx(SWEEP_STATUS_LABELS.unreadable)}</span>
                <span className="font-mono text-xs text-muted-foreground">{entry.id.slice(0, 8)}</span>
              </> : <>
                <span className="font-medium">{title(entry.title)}</span>
                <span className="text-xs text-muted-foreground">{tx(sweepStatusLabel(entry.status))} · <span className="font-mono tabular-nums">{progress!.done}/{progress!.runnable}</span> · {date(entry.created_at, true)}</span>
              </>}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

type DraftController = ReturnType<typeof useSweepDraft>;

/**
 * A new sweep: the axes, the shared settings of the page's search, the count, and the dry run with capacity per run;
 * with `timeLimit` (batch 3), the runs' time limit, this viewer's as on the run panel, which the sweep keeps.
 */
export function SweepDraftForm({ controller, busy, disabled, onCreate, timeLimit }: {
  controller: DraftController; busy: boolean; disabled: boolean; onCreate: () => void; timeLimit?: TimeLimitControl;
}) {
  const { tx } = useLanguage();
  const { draft, shared, count, preview, block, priorsLocked } = controller;
  if (!draft || !shared) return null;
  const timeLimitValid = timeLimit ? (timeLimit.valid ?? parseTimeLimit(timeLimit.text) !== null) : true;
  return (
    <div className="space-y-4 rounded-xl border border-border/70 bg-muted/20 p-4" data-sweep-draft>
      <h3 className="text-base font-semibold">{tx('新建扫描')}</h3>
      <fieldset className="space-y-1.5">
        <legend className="block text-xs font-medium text-foreground">{tx('电极总数 K')}</legend>
        <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
          {SWEEP_ELECTRODE_COUNTS.map((k) => <button key={k} type="button" className={chip(draft.electrodeCounts.includes(k))} aria-pressed={draft.electrodeCounts.includes(k)}
            data-sweep-k={k} onClick={() => controller.toggleElectrodeCount(k)}>{k}</button>)}
        </div>
      </fieldset>
      <fieldset className="space-y-1.5">
        <legend className="block text-xs font-medium text-foreground">{tx('每区半径（mm）')}</legend>
        <div className="grid grid-cols-7 gap-1.5">
          {SWEEP_RADII_MM.map((radius) => <button key={radius} type="button" className={chip(draft.radii.includes(radius))} aria-pressed={draft.radii.includes(radius)}
            data-sweep-radius={radius} onClick={() => controller.toggleRadius(radius)}>{radius}</button>)}
        </div>
      </fieldset>
      <fieldset className="space-y-1.5">
        <legend className="block text-xs font-medium text-foreground">{tx('区域组合')}</legend>
        <ul className="flex flex-wrap gap-1.5">
          {draft.regions.map((set, index) => (
            <li key={index} className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-xs" data-sweep-region-set={index}>
              <span className="font-mono" title={tx(regionSetTitle(set))}>{tx(regionSetLabel(set))}</span>
              <button type="button" className="text-muted-foreground underline underline-offset-2 hover:text-foreground" onClick={() => controller.removeRegionSet(index)}>{tx('移除')}</button>
            </li>
          ))}
        </ul>
        <Button type="button" size="xs" variant="outline" disabled={!controller.canAddRegionSet} onClick={controller.addRegionSet}>{tx('加入当前位置组合')}</Button>
      </fieldset>
      <fieldset className="space-y-1.5" disabled={priorsLocked} data-sweep-priors={priorsLocked ? 'locked' : 'open'}>
        <legend className="block text-xs font-medium text-foreground">{tx('数据先验')}</legend>
        <ul className="flex flex-wrap gap-1.5">
          {(priorsLocked ? [null] : draft.priors).map((prior, index) => (
            <li key={index} className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-xs" data-sweep-prior={index}>
              <span>{tx(priorLabel(prior))}</span>
              {!priorsLocked && <button type="button" className="text-muted-foreground underline underline-offset-2 hover:text-foreground" onClick={() => controller.removePrior(index)}>{tx('移除')}</button>}
            </li>
          ))}
        </ul>
        {priorsLocked ? <p className="text-[11px] leading-4 text-muted-foreground">{tx(SWEEP_PRIORS_LOCKED)}</p> : <div className="flex flex-wrap gap-1.5">
          <Button type="button" size="xs" variant="outline" disabled={!controller.canAddAreaPrior} onClick={controller.addAreaPrior}>{tx('加入面积先验')}</Button>
          <Button type="button" size="xs" variant="outline" disabled={!controller.canAddSeedPrior} onClick={controller.addSeedPrior}>{tx('加入当前数据先验')}</Button>
        </div>}
      </fieldset>
      <p className="text-[11px] leading-4 text-muted-foreground">{tx(SWEEP_ADD_HINT)}</p>
      {/* Search seeds per combination (plan 0005 slice 12): 3 by default; the form's own seed index is not used. */}
      <fieldset className="space-y-1.5">
        <legend className="block text-xs font-medium text-foreground">{tx('搜索种子数')}</legend>
        <div className="grid grid-cols-2 gap-1.5 sm:max-w-80">
          {SWEEP_SEED_CHOICES.map((seeds) => <button key={seeds} type="button" className={chip(draft.seeds === seeds)} aria-pressed={draft.seeds === seeds}
            data-sweep-seeds={seeds} onClick={() => controller.setSeeds(seeds)}>{tx(SWEEP_SEED_LABELS[seeds])}</button>)}
        </div>
      </fieldset>
      <div className="space-y-1" data-sweep-shared>
        <p className="text-xs font-medium text-foreground">{tx('共用设置（取自上方表单）')}</p>
        <ul className="flex flex-wrap gap-1.5">{sharedLabels(shared).map((label) => <li key={label} className="lab-chip font-sans">{tx(label)}</li>)}</ul>
      </div>
      {timeLimit && <div className="space-y-1" data-sweep-time-limit={timeLimit.limit}>
        <TimeLimitField id="sweep-time-limit" control={timeLimit} />
        <p className="text-[11px] leading-4 text-muted-foreground">{tx(SWEEP_TIME_LIMIT_NOTE)}</p>
      </div>}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="lab-label">{tx('扫描标题')}
          <input className="lab-input" value={draft.title} maxLength={SWEEP_TITLE_LIMIT} placeholder={tx(SWEEP_DEFAULT_TITLE)} onChange={(event) => controller.setTitle(event.target.value)} />
        </label>
        <label className="lab-label">{tx('扫描备注')}
          <textarea className="lab-input min-h-10" rows={1} value={draft.notes} maxLength={SWEEP_NOTES_LIMIT} onChange={(event) => controller.setNotes(event.target.value)} />
        </label>
      </div>
      <div className="space-y-1.5 text-sm" data-sweep-count={count}>
        <p className="font-medium">{tx(sweepCountLine(count))}</p>
        {block && <p role="alert" className="text-danger" data-sweep-block><RuntimeMessage message={block} /></p>}
        {preview.phase === 'checking' && <p className="text-xs text-muted-foreground" data-sweep-preview="checking">{tx('正在核对各组合的容量与已有结果…')}</p>}
        {preview.phase === 'error' && <p className="text-xs text-warning" data-sweep-preview="error"><RuntimeMessage message={preview.message} /></p>}
        {preview.phase === 'ready' && <div className="space-y-1.5" data-sweep-preview="ready">
          <p className="text-xs text-ink-soft">{tx(previewSummaryLine(preview.preview.counts))}</p>
          <details className="text-xs">
            <summary className="cursor-pointer font-medium text-ink-soft">{tx('逐个组合查看容量与状态')}</summary>
            <div className="mt-2"><SweepPreviewTable preview={preview.preview} /></div>
          </details>
        </div>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" disabled={!!block || !controller.input || busy || disabled || !timeLimitValid} onClick={onCreate} data-sweep-create>{tx('开始扫描')}</Button>
        <Button type="button" size="sm" variant="ghost" onClick={controller.discard}>{tx('放弃草稿')}</Button>
        <span className="text-xs text-muted-foreground">{tx(SWEEP_START_NOTE)}</span>
      </div>
    </div>
  );
}

/** A saved sweep: status, progress and the run in the queue, its buttons, its axes and the results table. */
export function SweepDetail({ sweep, ar, busy, disabled, connection, onCancel, onResume, onDelete, onReload, onClose }: {
  sweep: SweepView; ar: number; busy: boolean; disabled: boolean; connection: 'connected' | 'reconnecting' | 'blocked';
  onCancel: () => void; onResume: () => void; onDelete: () => void; onReload: () => void; onClose: () => void;
}) {
  const { tx, date } = useLanguage();
  const title = useTitle();
  const { done, runnable } = sweepProgress(sweep.counts), actions = sweepActions(sweep.status), input = sweep.input;
  const current = sweep.current;
  return (
    <div className="space-y-4 rounded-xl border border-border/70 bg-muted/20 p-4" data-sweep={sweep.id} data-sweep-status={sweep.status}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold">{title(sweep.title)}</h3>
          <p className="mt-1 text-xs text-muted-foreground">{tx('创建时间')} {date(sweep.created_at, true)}{sweep.finished_at && <> · {tx('结束时间')} {date(sweep.finished_at, true)}</>}</p>
          {sweep.notes && <p className="mt-1 whitespace-pre-wrap text-sm text-ink-soft">{sweep.notes}</p>}
        </div>
        <output className="rounded-full bg-primary/12 px-3 py-1 text-xs font-semibold text-primary ring-1 ring-inset ring-primary/22" aria-live="polite">{tx(sweepStatusLabel(sweep.status))}</output>
      </div>
      <div>
        <p className="text-sm">{tx(sweepDoneLine(done, runnable))}</p>
        <progress aria-label={tx('扫描进度')} max={Math.max(1, runnable)} value={done} className="mt-1.5 h-2 w-full accent-primary" />
        <ul className="mt-2 flex flex-wrap gap-1.5" data-sweep-counts>
          {SWEEP_RUN_STATUSES.filter((status) => sweep.counts[status] > 0).map((status) => (
            <li key={status} className="lab-chip font-sans" data-sweep-count-status={status}>{tx(runStatusLabel(status))} <span className="font-mono tabular-nums">{sweep.counts[status]}</span></li>
          ))}
        </ul>
      </div>
      {current && <p className="text-sm text-ink-soft" data-sweep-current={current.index} data-sweep-stage={current.stage ?? undefined}>
        {tx(currentRunLine(current.index))} · {tx(SWEEP_CURRENT_LABELS[current.status] ?? current.status)}
        {typeof current.progress === 'number' && Number.isFinite(current.progress) && <> · <span className="font-mono tabular-nums">{Math.round(current.progress * 100)}%</span></>}
        {/* Before its job reports, the queue's message is the receipt's status word, which the status label already says. */}
        {current.message && current.message !== current.status && <> · <RuntimeMessage message={current.message} status={current.status} /></>}
      </p>}
      {sweep.last_error && <p role="alert" className="text-sm text-warning" data-sweep-last-error={sweep.last_error.code}><RuntimeMessage message={sweep.last_error.message} /></p>}
      {connection !== 'connected' && <p className="flex flex-wrap items-center gap-2 text-sm text-warning" data-sweep-connection={connection}>
        {tx(connection === 'blocked' ? SWEEP_BLOCKED : '正在重新连接扫描…')}
        {connection === 'blocked' && <Button type="button" size="xs" variant="outline" onClick={onReload}>{tx('重新读取')}</Button>}
      </p>}
      <div className="flex flex-wrap gap-2" data-sweep-actions={actions.join(' ')}>
        {actions.includes('resume') && <Button type="button" size="sm" disabled={busy || disabled} data-sweep-action="resume" onClick={onResume}>{tx('继续扫描')}</Button>}
        {actions.includes('cancel') && <Button type="button" size="sm" variant="outline" disabled={busy || disabled} data-sweep-action="cancel" onClick={onCancel}>{tx('取消扫描')}</Button>}
        {actions.includes('delete') && <Button type="button" size="sm" variant="destructive" disabled={busy || disabled} data-sweep-action="delete" onClick={onDelete}>{tx('删除扫描')}</Button>}
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>{tx('关闭扫描')}</Button>
      </div>
      <dl className="grid gap-x-4 gap-y-1 text-xs sm:grid-cols-[max-content_minmax(0,1fr)]" data-sweep-axes>
        <dt className="text-muted-foreground">{tx('电极总数 K')}</dt><dd className="font-mono tabular-nums">{input.electrode_counts.join(', ')}</dd>
        <dt className="text-muted-foreground">{tx('每区半径（mm）')}</dt><dd className="font-mono tabular-nums">{input.radii_mm.join(', ')}</dd>
        <dt className="text-muted-foreground">{tx('区域组合')}</dt><dd>{input.regions.map((set) => tx(regionSetLabel(set))).join(' · ')}</dd>
        <dt className="text-muted-foreground">{tx('数据先验')}</dt><dd>{(input.data_priors ?? [null]).map((prior) => tx(priorLabel(prior))).join(' · ')}</dd>
        <dt className="text-muted-foreground">{tx('搜索种子')}</dt><dd className="font-mono tabular-nums" data-sweep-seed-axis>{sweepSeedsOf(input).join(', ')}</dd>
        <dt className="text-muted-foreground">{tx('共用设置')}</dt><dd>{sharedLabels(sweepShareOf(input)).map((label) => tx(label)).join(' · ')}</dd>
        <dt className="text-muted-foreground">{tx(TIME_LIMIT_DETAIL)}</dt><dd className="font-mono tabular-nums" data-sweep-time-limit={sweepTimeLimitOf(input)}>{sweepTimeLimitOf(input)}</dd>
      </dl>
      <SweepResultsTable runs={sweep.runs} input={input} ar={ar} sweepId={sweep.id} sweepMeta={sweep} />
    </div>
  );
}

/** A sweep record that failed its integrity checks: its message, and delete. */
export function SweepUnreadable({ id, message, busy, disabled, onDelete, onClose }: {
  id: string; message: string; busy: boolean; disabled: boolean; onDelete: () => void; onClose: () => void;
}) {
  const { tx } = useLanguage();
  return (
    <div className="space-y-3 rounded-xl border border-danger/30 bg-danger-surface/50 p-4" data-sweep={id} data-sweep-status="unreadable">
      <p className="text-sm font-medium text-danger">{tx(SWEEP_STATUS_LABELS.unreadable)} <span className="font-mono text-xs text-muted-foreground">{id}</span></p>
      <p className="text-sm"><RuntimeMessage message={message} /></p>
      <div className="flex flex-wrap gap-2" data-sweep-actions={sweepActions('unreadable').join(' ')}>
        <Button type="button" size="sm" variant="destructive" disabled={busy || disabled} data-sweep-action="delete" onClick={onDelete}>{tx('删除扫描')}</Button>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>{tx('关闭扫描')}</Button>
      </div>
    </div>
  );
}

/**
 * The sweeps section of the design page (plan 0005 slice 11), below "next step": the saved sweeps, the one the address
 * selects, and a new sweep seeded by the page's current search. The page's single search is unchanged by it.
 */
export function SweepSection({ seed, seedHint, selectedId, onSelect, ar }: {
  seed: ComputeRequest | null; seedHint: string | null; selectedId: string | null; onSelect: (id: string | null) => void; ar: number;
}) {
  const { tx } = useLanguage();
  // A search on another head seeds no sweep (decision R2): the section then offers no new sweep and says why.
  const usable = seed && !seed.head_id ? seed : null;
  const hint = seed?.head_id ? HEAD_SWEEP_ONLY : seedHint;
  const sweeps = useSweeps({ selectedId, onSelect });
  const draft = useSweepDraft(usable);
  // The runs' time limit (batch 3): this viewer's, kept in this browser and shared with the run panel.
  const timeLimit = useTimeLimit();
  const { confirm, dialog } = useConfirmDialog();
  const writes = sweeps.busy || sweeps.uncertain;
  const create = async () => {
    if (!timeLimit.valid) return;
    if (draft.input && !draft.block && await sweeps.create(sweepWithTimeLimit(draft.input, timeLimit.limit))) draft.discard();
  };
  const remove = async () => {
    if (await confirm({ title: '删除扫描', message: SWEEP_DELETE_MESSAGE, confirmLabel: '删除扫描', destructive: true })) await sweeps.remove();
  };
  return (
    <section aria-labelledby="design-sweeps" className="lab-panel mt-5 space-y-4" data-sweeps>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-3xl">
          <h2 id="design-sweeps" className="font-semibold">{tx(SWEEP_DEFAULT_TITLE)}</h2>
          <p className="mt-1 text-sm leading-6 text-muted-foreground">{tx(SWEEP_INTRO)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant="outline" disabled={sweeps.busy} onClick={sweeps.reload}>{tx('刷新扫描列表')}</Button>
          <Button type="button" size="sm" disabled={!usable || writes} onClick={() => { sweeps.close(); draft.start(); }} data-sweep-new>{tx('按当前设置新建扫描')}</Button>
        </div>
      </div>
      {!usable && hint && <p className="text-xs text-muted-foreground" data-sweep-seed-hint>{tx(hint)}</p>}
      <SweepDirectory entries={sweeps.directory} listed={sweeps.listed} selectedId={selectedId} onOpen={sweeps.open} />
      {sweeps.error && <p role="alert" className="text-sm text-danger"><RuntimeMessage message={sweeps.error} /></p>}
      {sweeps.busy && <output aria-live="polite" className="block text-sm text-primary">{tx('正在提交扫描操作…')}</output>}
      {selectedId ? (
        sweeps.sweep ? <SweepDetail sweep={sweeps.sweep} ar={ar} busy={sweeps.busy} disabled={sweeps.uncertain} connection={sweeps.connection}
          onCancel={() => void sweeps.cancel()} onResume={() => void sweeps.resume()} onDelete={() => void remove()} onReload={sweeps.reload} onClose={sweeps.close} />
          : sweeps.unreadable !== null ? <SweepUnreadable id={selectedId} message={sweeps.unreadable} busy={sweeps.busy} disabled={sweeps.uncertain} onDelete={() => void remove()} onClose={sweeps.close} />
            : <output aria-live="polite" className="block text-sm text-muted-foreground">{tx('正在读取扫描…')}</output>
      ) : <SweepDraftForm controller={draft} busy={sweeps.busy} disabled={sweeps.uncertain} onCreate={() => void create()} timeLimit={timeLimit} />}
      {dialog}
    </section>
  );
}
