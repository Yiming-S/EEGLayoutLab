'use client';

import { useEffect, useRef, useState } from 'react';
import { apiFetch } from '@/client/task-client';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { localizedRecordTitle } from '@/lib/i18n/records';
import { layoutHref } from '@/lib/layout-page';
import { FIELD_RETENTION_SHORT_DESCRIPTION } from '@/lib/field-retention-copy';
import {
  geometryComparisonGroup,
  rankLayoutGeometry,
  type GeometryRankRow,
} from '@/lib/layout-geometry-ranking';
import type { SavedRecord, SavedSummary } from '@/lib/local-library';

const READ_BATCH_SIZE = 8;
const SHORTLIST_SIZE = 10;

type Ranking = ReturnType<typeof rankLayoutGeometry>;
type LoadState = { key: string; anchorId: string } & (
  | { status: 'loading' }
  | { status: 'ready'; ranking: Ranking; unread: number }
  | { status: 'error' }
);

async function readCandidate(
  record: SavedSummary,
  signal: AbortSignal,
): Promise<SavedRecord | null> {
  try {
    const response = await apiFetch(
      `/api/local-compute/library/${encodeURIComponent(record.id)}`,
      { signal },
    );
    if (!response.ok) return null;
    const { record: detail } = (await response.json()) as {
      record?: SavedRecord;
    };
    if (detail?.id !== record.id) return null;
    return {
      ...detail,
      electrode_count: detail.electrode_count ?? record.electrode_count,
      record_label: record.record_label,
    };
  } catch {
    signal.throwIfAborted();
    return null;
  }
}

/** One ranking; each layout links to its page at the comparison page's scenario reference line (`ar`). */
export function RankList({
  title,
  rows,
  by,
  ar,
}: {
  title: string;
  rows: GeometryRankRow[];
  by: 'field' | 'geometry';
  ar: number;
}) {
  const { tx, locale } = useLanguage();
  return (
    <div
      className="min-w-0 rounded-lg border border-border"
      data-geometry-ranking={by}
    >
      <h3 className="border-b border-border px-4 py-2.5 text-sm font-semibold">
        {title}
      </h3>
      <ol className="divide-y divide-border/70">
        {rows.map((row, index) => (
          <li
            key={row.record.id}
            className="flex items-start gap-3 px-4 py-2.5"
            data-layout-id={row.record.id}
          >
            <span
              className={`min-w-5 tabular-nums ${index === 0 ? 'font-semibold text-primary' : 'text-muted-foreground'}`}
            >
              {index + 1}
            </span>
            <div className="min-w-0">
              <a
                href={layoutHref({ id: row.record.id }, ar)}
                className={`break-words text-sm hover:underline ${index === 0 ? 'font-semibold' : ''}`}
              >
                {localizedRecordTitle(row.record, locale)}
              </a>
              <p className="mt-0.5 flex flex-wrap gap-x-3 text-xs tabular-nums text-muted-foreground">
                <span>R_field {(100 * row.fieldScore).toFixed(2)}%</span>
                <span>
                  {tx('平均覆盖距离')} {row.geometryDistanceMm.toFixed(2)} mm
                </span>
              </p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function GeometryComparisonPanel({
  anchor,
  choices,
  ar,
  onCompare,
}: {
  anchor: SavedSummary | undefined;
  choices: SavedSummary[];
  /** The page's scenario reference line τ (`thresholds.field`), kept by the links to the layouts' pages. */
  ar: number;
  onCompare: (fieldId: string, geometryId: string) => void;
}) {
  const { tx } = useLanguage();
  const groupKey = anchor ? geometryComparisonGroup(anchor) : null;
  const candidates = groupKey
    ? choices.filter((record) => geometryComparisonGroup(record) === groupKey)
    : [];
  const key = JSON.stringify([
    groupKey,
    ...candidates.map((record) => record.id).sort(),
  ]);
  const requestKey = JSON.stringify([key, anchor?.id]);
  const [state, setState] = useState<LoadState | null>(null);
  const pending = useRef<{ key: string; controller: AbortController } | null>(
    null,
  );
  const active = state?.key === key && (
    state.anchorId === anchor?.id ||
    (state.status === 'ready' && state.ranking.rows.some(row => row.record.id === anchor?.id))
  ) ? state : null;

  useEffect(
    () => () => {
      const request = pending.current;
      if (request?.key === requestKey) request.controller.abort();
    },
    [requestKey],
  );

  async function load() {
    if (!anchor || !groupKey || candidates.length < 2) return;
    pending.current?.controller.abort();
    const controller = new AbortController();
    pending.current = { key: requestKey, controller };
    const scope = { key, anchorId: anchor.id };
    setState({ ...scope, status: 'loading' });
    try {
      const loaded: SavedRecord[] = [];
      let unread = 0;
      for (let start = 0; start < candidates.length; start += READ_BATCH_SIZE) {
        const batch = await Promise.all(
          candidates
            .slice(start, start + READ_BATCH_SIZE)
            .map((record) => readCandidate(record, controller.signal)),
        );
        controller.signal.throwIfAborted();
        for (const record of batch) {
          if (record) loaded.push(record);
          else unread += 1;
        }
      }
      const anchorRecord = loaded.find(record => record.id === anchor.id);
      if (!anchorRecord) {
        setState({ ...scope, status: 'error' });
        return;
      }
      setState({
        ...scope,
        status: 'ready',
        ranking: rankLayoutGeometry(loaded, { groupKey, anchor: anchorRecord }),
        unread,
      });
    } catch {
      if (!controller.signal.aborted) setState({ ...scope, status: 'error' });
    } finally {
      if (pending.current?.controller === controller) pending.current = null;
    }
  }

  const ranking = active?.status === 'ready' ? active.ranking : null;
  const field = ranking?.rows.slice(0, SHORTLIST_SIZE) ?? [];
  const geometry = ranking?.geometryRows.slice(0, SHORTLIST_SIZE) ?? [];
  const geometryIds = new Set(geometry.map((row) => row.record.id));
  const overlap = field.filter((row) => geometryIds.has(row.record.id)).length;
  const fieldWinner = field[0]?.record.id;
  const geometryWinner = geometry[0]?.record.id;
  const skipped =
    active?.status === 'ready'
      ? active.unread + active.ranking.excluded.length
      : 0;

  return (
    <section
      className="lab-panel space-y-4"
      aria-labelledby="geometry-comparison-heading"
      data-geometry-comparison
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h2
            id="geometry-comparison-heading"
            className="text-lg font-semibold"
          >
            {tx('仿真与几何排名')}
          </h2>
          <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
            {tx(
              '以方案 A 为基准，从已保存布局中找出通道数、评价条件和已记录布局约束相同的候选。',
            )}
          </p>
          <p className="mt-2 max-w-3xl text-xs leading-5 text-muted-foreground">
            {tx(FIELD_RETENTION_SHORT_DESCRIPTION)}
          </p>
        </div>
        <Button
          size="sm"
          variant="outline"
          disabled={candidates.length < 2 || active?.status === 'loading'}
          onClick={() => void load()}
        >
          {tx(
            active?.status === 'loading' ? '正在读取候选布局' : '显示候选排名',
          )}
        </Button>
      </div>
      {!groupKey && (
        <p className="text-sm text-muted-foreground">
          {tx('请选择 Ernie 模板头上的已评价布局作为方案 A。')}
        </p>
      )}
      {groupKey && candidates.length < 2 && (
        <p className="text-sm text-muted-foreground">
          {tx(
            '这组至少需要两个可比的已保存布局。请选择另一组，或先保存更多布局。',
          )}
        </p>
      )}
      {active?.status === 'error' && (
        <p role="alert" className="text-sm text-danger">
          {tx('候选排名暂时无法读取。请重试。')}
        </p>
      )}
      {ranking && (
        <>
          <p className="text-sm text-muted-foreground">
            {tx(
              '仿真按 R_field 由高到低排。几何按标准 64 导中每个位置到最近候选电极的平均三维直线距离由小到大排。',
            )}
          </p>
          <output className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
            <span>{tx(`共${ranking.rows.length}个共用候选`)}</span>
            {field.length > 0 && (
              <span className="text-muted-foreground">
                {tx(`两份前${field.length}名名单有${overlap}个布局相同`)}
              </span>
            )}
            {skipped > 0 && (
              <span className="text-muted-foreground">
                {tx(`已略过${skipped}项缺失或不适用的记录`)}
              </span>
            )}
          </output>
          {ranking.rows.length < 2 ? (
            <p className="text-sm text-muted-foreground">
              {tx('可用布局不足两个，暂不能对比排名。')}
            </p>
          ) : (
            <>
              <div className="grid gap-3 md:grid-cols-2">
                <RankList title={tx('仿真排名')} rows={field} by="field" ar={ar} />
                <RankList
                  title={tx('几何排名')}
                  rows={geometry}
                  by="geometry"
                  ar={ar}
                />
              </div>
              {fieldWinner &&
                geometryWinner &&
                (fieldWinner === geometryWinner ? (
                  <p className="text-sm text-muted-foreground">
                    {tx('两种方法选出了同一个第一名。')}
                  </p>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => onCompare(fieldWinner, geometryWinner)}
                  >
                    {tx('并排查看两种方法的第一名')}
                  </Button>
                ))}
            </>
          )}
        </>
      )}
    </section>
  );
}
