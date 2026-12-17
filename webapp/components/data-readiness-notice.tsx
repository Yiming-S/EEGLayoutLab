'use client';

import { useCallback, useEffect, useState } from 'react';
import { Check, Copy, Database, Info, RefreshCw } from 'lucide-react';
import { apiJson } from '@/client/task-client';
import { useDocsSite } from '@/components/docs-site';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { SHOWCASE } from '@/lib/showcase';
import { guideManualHrefs } from '@/lib/usage-guide';
import { cn } from '@/lib/utils';

export type DataStatus = {
  schema: 'eeglayoutlab-data-status/1';
  installed_form: boolean;
  cache_only: boolean;
  base_ready: boolean;
  base_present: number;
  base_total: number;
  scalp_node_table_ready: boolean;
  direct_fem_available: boolean;
  coordinate_evaluation_ready: boolean;
  heads: string[];
  scenarios: string[];
  downloadable_packages?: string[];
};

export type DataReadinessScope =
  | 'home'
  | 'design'
  | 'coordinates'
  | 'compare'
  | 'electrodes'
  | 'reception'
  | 'robustness'
  /** Pages that list saved records: the library checks every record against the base model data before listing it. */
  | 'records';

export const DATA_STATUS_REFRESH_EVENT = 'eeg:data-status-refresh';

let cachedStatus: DataStatus | null = null;
let inflightRead: Promise<DataStatus | null> | null = null;

async function fetchDataStatus(force = false): Promise<DataStatus | null> {
  if (SHOWCASE) return null;
  if (!force && cachedStatus) return cachedStatus;
  if (!force && inflightRead) return inflightRead;
  const pending = apiJson<DataStatus>('/api/data-status', { timeoutMs: 8000 })
    .then((data) => {
      if (data && data.schema === 'eeglayoutlab-data-status/1') {
        cachedStatus = data;
        return data;
      }
      return null;
    })
    .catch(() => null)
    .finally(() => {
      if (inflightRead === pending) inflightRead = null;
    });
  inflightRead = pending;
  return pending;
}

export function refreshDataStatus() {
  cachedStatus = null;
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event(DATA_STATUS_REFRESH_EVENT));
  }
}

export function useDataStatus() {
  const [status, setStatus] = useState<DataStatus | null>(cachedStatus);
  const [refreshing, setRefreshing] = useState(false);

  const reload = useCallback(async (force = true) => {
    if (SHOWCASE) return;
    setRefreshing(true);
    try {
      const next = await fetchDataStatus(force);
      setStatus(next);
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    if (SHOWCASE) return;
    let cancelled = false;
    void fetchDataStatus(false).then((next) => {
      if (!cancelled && next) setStatus(next);
    });
    const onRefresh = () => {
      void fetchDataStatus(true).then((next) => {
        if (!cancelled) setStatus(next);
      });
    };
    window.addEventListener(DATA_STATUS_REFRESH_EVENT, onRefresh);
    return () => {
      cancelled = true;
      window.removeEventListener(DATA_STATUS_REFRESH_EVENT, onRefresh);
    };
  }, []);

  return { status, refreshing, reload: () => reload(true) };
}

const MIRROR_INSTRUCTIONS = '请向维护者获取与当前版本匹配的数据镜像，再把命令中的 /path/to/model-mirror 换成镜像目录。';

const EXAMPLE_PACKAGES = [
  'base',
  'scalp-node-table',
  'head-ernie_xh',
  'head-ixi002',
  'head-ixi012',
  'head-ixi013',
  'head-ixi015',
  'head-ixi017',
  'head-ixi019',
  'head-ixi020',
  'head-ixi035',
  'head-ixi230',
  'head-ixi231',
] as const;

function modelDataInstall(status: DataStatus | null, target: string) {
  const fromSource = status?.installed_form === false;
  const executable = fromSource ? '.venv/bin/eeglayoutlab' : 'eeglayoutlab';
  const downloadable = status?.downloadable_packages ?? [];
  const needsMirror =
    target === '--examples'
      ? !EXAMPLE_PACKAGES.every((pkg) => downloadable.includes(pkg))
      : !downloadable.includes(target);
  const mirror = needsMirror ? ' --from "/path/to/model-mirror"' : '';
  // An installed package is read where it is, in a checkout too: nothing is composed into the root.
  return { command: `${executable} data install ${target}${mirror}`, needsMirror };
}

type DataInstallErrorHint = {
  target: string | readonly string[];
  suffix: string;
};

/** Identify the package mentioned in a worker diagnostic. */
export function modelDataInstallHintForError(message: string): DataInstallErrorHint | null {
  if (!message) return null;
  const headMatch = /头模\s+([a-z0-9_-]+)\s+的头皮节点表尚未预计算/i.exec(message);
  if (headMatch) {
    return {
      target: `head-${headMatch[1]}`,
      suffix: '安装头模数据后重试。',
    };
  }
  if (message.includes('该头模或其头皮节点表尚未预计算')) {
    return {
      target: '--examples',
      suffix: '安装跨头模示例数据包（或指定 head-<编号>）后重试。',
    };
  }
  if (
    message.includes('名义头皮节点表') ||
    message.includes('需要预计算头皮节点表，本安装没有') ||
    /No module named ['"]simnibs['"]/i.test(message) ||
    (/\bernie\.msh\b|\bm2m_Ernie\b/i.test(message) && /not found|不存在|No such file|ENOENT/i.test(message))
  ) {
    return {
      target: 'scalp-node-table',
      suffix: '安装头皮节点表后重试。',
    };
  }
  if (message.includes('current_multiregion_bank') || message.includes('基础模型数据')) {
    return {
      target: 'base',
      suffix: '安装基础模型数据后重试。',
    };
  }
  const scenario = /电导率情景 (skull_x(?:0\.5|2)) 的头皮节点表尚未预计算/.exec(message);
  if (scenario) return { target: `scalp-node-table-${scenario[1]}`, suffix: '安装头皮节点表后重试。' };
  if (message.includes('该电导率情景的头皮节点表尚未预计算')) {
    return {
      target: ['scalp-node-table-skull_x0.5', 'scalp-node-table-skull_x2'],
      suffix: '请只运行与你所选电导率情景对应的命令，安装后重试。',
    };
  }
  return null;
}

/** Inline instructions for a missing package outside the startup banner. */
export function ModelDataInstallHint({ target, suffix }: { target: string | readonly string[]; suffix?: string }) {
  const { tx } = useLanguage();
  const { status } = useDataStatus();
  const commands = (typeof target === 'string' ? [target] : target).map(name => modelDataInstall(status, name));
  return (
    <span className="mt-1.5 block space-y-1 text-xs font-normal text-foreground/90">
      {commands.length === 1 && <span className="block">{tx(status?.installed_form === false ? '请在仓库根目录的终端中运行下列命令。' : '请在终端运行下列命令。')}</span>}
      {commands.some(item => item.needsMirror) && <span className="block">{tx(MIRROR_INSTRUCTIONS)}</span>}
      {commands.map(({ command }) => (
        <span className="block" key={command}>
          <code className="rounded border border-border bg-card px-1.5 py-0.5 font-mono text-[11px] text-foreground select-all">{command}</code>
        </span>
      ))}
      {suffix && <span className="block">{tx(suffix)}</span>}
    </span>
  );
}

type NoticeSpec = {
  tone: 'warning' | 'info';
  title: string;
  body: string;
  command: string;
  needsMirror: boolean;
};

export function resolveDataNotice(
  status: DataStatus | null,
  scope: DataReadinessScope,
): NoticeSpec | null {
  if (!status || status.cache_only) return null;

  if (!status.base_ready) {
    return {
      tone: 'warning',
      title: '尚未安装基础模型数据（base）',
      body: scope === 'records'
        ? '计算记录要先与基础模型数据核对才能列出。先安装基础模型数据（base，约 0.41 GB），安装后无需重启服务。'
        : '先安装基础模型数据（base，约 0.41 GB），即可运行区域搜索。',
      ...modelDataInstall(status, 'base'),
    };
  }

  if (!status.scalp_node_table_ready && !status.direct_fem_available) {
    if (scope === 'coordinates' || scope === 'robustness') {
      return {
        tone: 'warning',
        title: '尚未安装头皮节点表（scalp-node-table）',
        body: '基础数据已就绪。当前环境需要预计算头皮节点表（约 1.40 GB）才能评价新导入的电极坐标。',
        ...modelDataInstall(status, 'scalp-node-table'),
      };
    }
    if (scope === 'home') {
      return {
        tone: 'info',
        title: '尚未安装头皮节点表（scalp-node-table）',
        body: '基础数据已就绪，可以运行区域搜索。要评价新导入的电极坐标，请再安装预计算头皮节点表（约 1.40 GB）。',
        ...modelDataInstall(status, 'scalp-node-table'),
      };
    }
    return null;
  }

  if (!status.scalp_node_table_ready && status.direct_fem_available && scope === 'coordinates') {
    return {
      tone: 'info',
      title: '可选数据包：头皮节点表（scalp-node-table）尚未安装',
      body: '当前可通过 SimNIBS 评价新导入的电极坐标。安装预计算头皮节点表（约 1.40 GB）可以加快评价。',
      ...modelDataInstall(status, 'scalp-node-table'),
    };
  }

  return null;
}

export function shouldShowReceptionDirectFemNotice(
  status: DataStatus | null,
  mode: 'multi_source' | 'cross_region' | 'single_source',
  hasCachedResult: boolean,
): boolean {
  return Boolean(
    status &&
      !status.cache_only &&
      status.base_ready &&
      !status.direct_fem_available &&
      mode !== 'multi_source' &&
      !hasCachedResult,
  );
}

export function ReceptionDirectFemNoticeBanner({
  status,
  mode,
  hasCachedResult,
  onSwitchToMultiSource,
  className,
}: {
  status: DataStatus | null;
  mode: 'multi_source' | 'cross_region' | 'single_source';
  hasCachedResult: boolean;
  onSwitchToMultiSource?: () => void;
  className?: string;
}) {
  const { tx } = useLanguage();
  if (!shouldShowReceptionDirectFemNotice(status, mode, hasCachedResult)) return null;
  return (
    <output
      aria-live="polite"
      className={cn(
        'block rounded-xl border border-primary/25 bg-primary/[0.045] px-3.5 py-3 text-xs leading-5 text-foreground',
        className,
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-2.5">
        <div className="min-w-0 flex-1 space-y-1">
          <p className="flex items-center gap-1.5 font-semibold text-foreground">
            <Info aria-hidden className="size-3.5 shrink-0 text-primary" />
            <span>{tx('当前运行环境未配置 SimNIBS 皮层法向求解器')}</span>
          </p>
          <p className="text-ink-soft">
            {tx(
              '已保存的跨区域多源与单源结果可直接读取回放，“区域内6源”模式也可直接运行新仿真；计算未缓存的新皮层法向源场景（v2）需在已安装 SimNIBS 的 macOS Apple Silicon 源码环境中执行。',
            )}
          </p>
        </div>
        {onSwitchToMultiSource && (
          <Button type="button" size="sm" variant="outline" onClick={onSwitchToMultiSource} className="shrink-0">
            {tx('切换到区域内6源模式')}
          </Button>
        )}
      </div>
    </output>
  );
}

export function ReceptionDirectFemNotice({
  mode,
  hasCachedResult,
  onSwitchToMultiSource,
  className,
}: {
  mode: 'multi_source' | 'cross_region' | 'single_source';
  hasCachedResult: boolean;
  onSwitchToMultiSource?: () => void;
  className?: string;
}) {
  const { status } = useDataStatus();
  if (SHOWCASE) return null;
  return (
    <ReceptionDirectFemNoticeBanner
      status={status}
      mode={mode}
      hasCachedResult={hasCachedResult}
      onSwitchToMultiSource={onSwitchToMultiSource}
      className={className}
    />
  );
}

export function DataReadinessBanner({
  status,
  scope,
  refreshing = false,
  onRefresh,
  className,
}: {
  status: DataStatus | null;
  scope: DataReadinessScope;
  refreshing?: boolean;
  onRefresh?: () => void;
  className?: string;
}) {
  const { tx } = useLanguage();
  const [copied, setCopied] = useState(false);
  const spec = resolveDataNotice(status, scope);
  if (!spec) return null;

  const copyCommand = () => {
    if (typeof navigator === 'undefined' || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(spec.command).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  };

  const isWarning = spec.tone === 'warning';
  return (
    <output
      aria-live="polite"
      className={cn(
        'block rounded-xl border px-4 py-3.5 text-sm shadow-2xs sm:px-5 sm:py-4',
        isWarning
          ? 'border-warning/35 bg-warning-surface/80 text-foreground'
          : 'border-primary/25 bg-primary/[0.045] text-foreground',
        className,
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-1.5">
          <p className="flex items-center gap-2 font-semibold">
            <Database
              aria-hidden
              className={cn('size-4 shrink-0', isWarning ? 'text-warning' : 'text-primary')}
            />
            <span>{tx(spec.title)}</span>
          </p>
          <p className="text-[0.8125rem] leading-6 text-ink-soft">{tx(spec.body)}</p>
          {!status?.installed_form && <p className="text-xs text-muted-foreground">{tx('请在仓库根目录的终端中运行下列命令。')}</p>}
          {spec.needsMirror && <p className="text-xs text-muted-foreground">{tx(MIRROR_INSTRUCTIONS)}</p>}
        </div>
        {onRefresh && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={refreshing}
            onClick={onRefresh}
            className="shrink-0"
          >
            <RefreshCw aria-hidden className={cn('size-3.5', refreshing && 'animate-spin')} />
            {tx(refreshing ? '正在重新检查…' : '重新检查数据')}
          </Button>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <code className="rounded-lg border border-border bg-card px-3 py-1.5 font-mono text-xs font-medium text-foreground select-all">
          {spec.command}
        </code>
        <Button type="button" size="sm" variant="outline" onClick={copyCommand}>
          {copied ? <Check aria-hidden className="size-3.5" /> : <Copy aria-hidden className="size-3.5" />}
          {tx(copied ? '已复制' : '复制命令')}
        </Button>
      </div>
      <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
        {tx('安装完成后无需重启服务，点击“重新检查数据”即可立即使用。')}{' '}<InstallationGuideLink />
      </p>
    </output>
  );
}

function InstallationGuideLink() {
  const { tx, locale } = useLanguage();
  const site = useDocsSite(locale);
  return <a className="underline underline-offset-2" href={guideManualHrefs(locale, site).installation}>{tx('安装说明')}</a>;
}

export function DataReadinessNotice({
  scope,
  className,
}: {
  scope: DataReadinessScope;
  className?: string;
}) {
  const { status, refreshing, reload } = useDataStatus();
  if (SHOWCASE) return null;
  return (
    <DataReadinessBanner
      status={status}
      scope={scope}
      refreshing={refreshing}
      onRefresh={() => {
        refreshDataStatus();
        void reload();
      }}
      className={className}
    />
  );
}
