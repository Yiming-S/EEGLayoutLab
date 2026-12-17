/**
 * What the pages decide from the data status (`GET /api/data-status`) before they offer a computation, beside the
 * notices of `components/data-readiness-notice.tsx`: whether the base model data blocks a computation, which installed
 * packages are damaged and the command that repairs each, and which head packages to install while a shared layout
 * has fewer than two heads to search on. Pure functions; the components render them.
 */

/** The members of the data status read here (`DataStatus` of `components/data-readiness-notice.tsx`). */
export type DataReadiness = {
  installed_form: boolean;
  cache_only: boolean;
  base_ready: boolean;
  downloadable_packages?: readonly string[];
  /** Installed packages whose files are missing or differ in size from their manifests; absent when there is none. */
  damaged_packages?: readonly string[];
};

export const RECOMMENDATION_BASE_MISSING = '尚未安装基础模型数据（base），暂时不能开始推荐。请按本页上方的提示安装，然后点击“重新检查数据”。';
export const DAMAGED_BODY = '这些数据包的部分文件缺失，或大小与其清单不符。再次安装前须先移除损坏的副本，请运行下列命令。';
export const DAMAGED_MIRROR = '请向维护者获取与当前版本匹配的数据镜像，再把命令中的 /path/to/model-mirror 换成镜像目录。';
export const SHARED_TOO_FEW_INSTALLED = '共用布局至少需要两个已安装的头模。';
export const SHARED_NO_HEADS = '共用布局至少需要两个已安装的头模，目前没有安装任何头模。请运行下列命令安装头模数据包，也可以在稳健性研究中构建个人头模。';
export const SHARED_HEADS_SUFFIX = '安装后刷新本页面，即可读取新的头模列表。';

/** The title of the notice of damaged packages. */
export const damagedTitle = (names: readonly string[]) => `数据包已安装但已损坏：${names.join('、')}`;
/** The notice of a shared layout with one installed head, named by its label. */
export const sharedOneHead = (label: string) =>
  `共用布局至少需要两个已安装的头模，目前只安装了 1 个：${label}。请运行下列命令再安装头模数据包，也可以在稳健性研究中构建个人头模。`;

/** Whether a computation that reads the base model data must wait: the status says it is not ready. A cache-only
 * service computes nothing new anyway, and no status (a showcase, a status that could not be read) decides nothing. */
export function baseMissing(status: DataReadiness | null | undefined): boolean {
  return Boolean(status && !status.cache_only && !status.base_ready);
}

const executable = (status: DataReadiness | null | undefined) => status?.installed_form === false ? '.venv/bin/eeglayoutlab' : 'eeglayoutlab';

/** The command that replaces an installed package that is damaged: remove it, then install it again (from a
 * mirror when the package cannot be downloaded), as `eeglayoutlab data verify` and `doctor` give it. */
export function repairCommand(status: DataReadiness | null | undefined, name: string) {
  const needsMirror = !(status?.downloadable_packages ?? []).includes(name);
  const run = executable(status);
  return { command: `${run} data remove ${name} && ${run} data install ${name}${needsMirror ? ' --from "/path/to/model-mirror"' : ''}`, needsMirror };
}

export type DamagedNotice = {
  title: string;
  body: string;
  commands: { name: string; command: string; needsMirror: boolean }[];
  /** The base model data is among them: the notice of missing data, which would call it not installed, gives way. */
  base: boolean;
};

/** The notice of the installed packages that are damaged, or `null`. */
export function damagedNotice(status: DataReadiness | null | undefined): DamagedNotice | null {
  const names = status && !status.cache_only ? status.damaged_packages ?? [] : [];
  if (!names.length) return null;
  return {
    title: damagedTitle(names), body: DAMAGED_BODY, base: names.includes('base'),
    commands: names.map((name) => ({ name, ...repairCommand(status, name) })),
  };
}

/** What a shared layout lacks, from the heads it can use (packages and ready personal heads): `none` and `one`
 * while fewer than two are installed, `select` while fewer than two are chosen for the design, else `null`. */
export function sharedHeadShortfall(installed: readonly string[], chosen: number): 'none' | 'one' | 'select' | null {
  if (installed.length === 0) return 'none';
  if (installed.length === 1) return 'one';
  return chosen < 2 ? 'select' : null;
}

/** The install targets (`ModelDataInstallHint`) that give a shared layout two heads: the downloadable head packages not
 * installed when they are enough, else the cross-head example set (`--examples`). */
export function headInstallTargets(installed: readonly string[], downloadable: readonly string[] = []): string[] {
  const published = downloadable.filter((name) => name.startsWith('head-') && !installed.includes(name.slice('head-'.length)));
  return installed.length + published.length >= 2 ? published : ['--examples'];
}
