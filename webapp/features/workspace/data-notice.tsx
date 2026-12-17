'use client';

import { useState } from 'react';
import { Check, Copy, Database, RefreshCw } from 'lucide-react';
import {
  DataReadinessNotice, refreshDataStatus, useDataStatus, type DataReadinessScope,
} from '@/components/data-readiness-notice';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { DAMAGED_MIRROR, damagedNotice, type DataReadiness } from '@/lib/data-readiness';
import { SHOWCASE } from '@/lib/showcase';
import { cn } from '@/lib/utils';

/**
 * The installed packages whose files are missing or differ in size from their manifests (`damaged_packages` of the
 * data status): "installed but damaged", with the command that removes and installs each again. An install alone
 * would only say the package is installed.
 */
export function DamagedDataBanner({ status, refreshing = false, onRefresh, className }: {
  status: DataReadiness | null;
  refreshing?: boolean;
  onRefresh?: () => void;
  className?: string;
}) {
  const { tx } = useLanguage();
  const [copied, setCopied] = useState('');
  const notice = damagedNotice(status);
  if (!notice) return null;
  const copy = (command: string) => {
    if (typeof navigator === 'undefined' || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(command).then(() => {
      setCopied(command);
      setTimeout(() => setCopied(''), 1800);
    });
  };
  return (
    <output aria-live="polite" data-damaged-packages={notice.commands.map(({ name }) => name).join(' ')}
      className={cn('block rounded-xl border border-warning/35 bg-warning-surface/80 px-4 py-3.5 text-sm text-foreground shadow-2xs sm:px-5 sm:py-4', className)}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-1.5">
          <p className="flex items-center gap-2 font-semibold">
            <Database aria-hidden className="size-4 shrink-0 text-warning" />
            <span>{tx(notice.title)}</span>
          </p>
          <p className="text-[0.8125rem] leading-6 text-ink-soft">{tx(notice.body)}</p>
          {status?.installed_form === false && <p className="text-xs text-muted-foreground">{tx('请在仓库根目录的终端中运行下列命令。')}</p>}
          {notice.commands.some(({ needsMirror }) => needsMirror) && <p className="text-xs text-muted-foreground">{tx(DAMAGED_MIRROR)}</p>}
        </div>
        {onRefresh && <Button type="button" size="sm" variant="outline" disabled={refreshing} onClick={onRefresh} className="shrink-0">
          <RefreshCw aria-hidden className={cn('size-3.5', refreshing && 'animate-spin')} />
          {tx(refreshing ? '正在重新检查…' : '重新检查数据')}
        </Button>}
      </div>
      {notice.commands.map(({ command }) => <div key={command} className="mt-3 flex flex-wrap items-center gap-2">
        <code className="rounded-lg border border-border bg-card px-3 py-1.5 font-mono text-xs font-medium text-foreground select-all">{command}</code>
        <Button type="button" size="sm" variant="outline" onClick={() => copy(command)}>
          {copied === command ? <Check aria-hidden className="size-3.5" /> : <Copy aria-hidden className="size-3.5" />}
          {tx(copied === command ? '已复制' : '复制命令')}
        </Button>
      </div>)}
    </output>
  );
}

/**
 * The data notice of a page: the damaged packages first, when there are any, then the notice of missing data
 * (`DataReadinessNotice`), which gives way when the base model data is installed and damaged (it would call it not
 * installed).
 */
export function DataNotice({ scope, className }: { scope: DataReadinessScope; className?: string }) {
  const { status, refreshing, reload } = useDataStatus();
  if (SHOWCASE) return null;
  const notice = damagedNotice(status);
  return <>
    {notice && <DamagedDataBanner status={status} refreshing={refreshing} className={className} onRefresh={() => {
      refreshDataStatus();
      void reload();
    }} />}
    {!notice?.base && <DataReadinessNotice scope={scope} className={className} />}
  </>;
}
