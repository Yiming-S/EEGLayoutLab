/**
 * Search on another head (plan 0005 slice 15, decisions U1, C1, L1 and K12): what the design page says about a radius
 * search scored on a package of the scientific root or a ready personal head. The search maps Ernie's candidate
 * positions onto the head, scores there under the cross-head protocol, and returns its layout in Ernie coordinates, so
 * the page keeps showing positions and regions on the Ernie template head. Pure: no React, no fetch.
 */
import type { HeadSearchRegion } from './api-types';
import type { HeadListEntry } from './personal-heads';
import { isPersonalHeadId } from './personal-heads.ts';
import { DOMAIN_NAMES, MASK_NAMES } from './ui-language.ts';

/** The selector's first option: the Ernie template head, the default (no `head_id`). */
export const ERNIE_HEAD_OPTION = 'Ernie模板头（默认）';
/** Under the result of a head search: where the scores come from and where the page draws the layout. */
export const headScoreNote = (head: string) => `分数在头模 ${head} 上按跨头协议计算；电极坐标和区域显示在Ernie模板头上。`;
/** The design page's limits text names the head a search scores on in place of 单Ernie头模 (`designLimitsText`). */
export const headLimitsPart = (head: string) => `头模 ${head}（跨头协议）`;
/** The fair comparison with Ernie is a search on Ernie's own cross-head package (spec A8). */
export const HEAD_COMPARE_NOTE = '与Ernie的比较请在 ernie_xh 上搜索，不要与Ernie模板头上的分数直接比较。';
export const HEAD_SHARE_TITLE = '各区域保留的候选位置';
export const HEAD_SHARE_COLUMNS = ['区域部位', '保留候选', 'Ernie候选', '保留比例'] as const;
/** Sweeps stay on Ernie (decision R2): each head search reloads its own worker. */
export const HEAD_SWEEP_ONLY = '参数扫描只在Ernie模板头上运行';
/** The `head` address parameter of a draft is not a head id. */
export const HEAD_DRAFT_INVALID = '草稿头模无效';
/** "Next step" for a layout searched on another head: neither the editor nor signal simulation takes it (decision L1). */
export const HEAD_NEXT_STEP = '布局详情汇总这个布局在各条件下的评价。在其他头模上搜索的布局不进入电极编辑和信号仿真。';

/** The sites a search names: the nine preset masks and the two free modes. */
const SITE_NAMES: Record<string, string> = { ...MASK_NAMES, whole_surface: DOMAIN_NAMES.whole, low_hair: DOMAIN_NAMES.lowHair };
export const HEAD_SITES = Object.keys(SITE_NAMES);
/** A site's display name (Chinese source text; the page translates it); its code is shown beside it, untranslated. */
export const siteName = (site: string) => SITE_NAMES[site] ?? site;
/** A share kept with one decimal, rounded to the nearest: 0.91497 → `91.5%` (the service's share refusal rounds down, so a share below 80% never reads 80.0%). */
export const shareText = (share: number) => `${(share * 100).toFixed(1)}%`;

const count = (value: unknown): value is number => Number.isInteger(value) && (value as number) >= 0;
/**
 * The rows of the share table from a result's `provenance` (`head_search.regions`, the request's sites in request
 * order), or null when it has no well-formed table: a site the search knows, kept ≤ Ernie candidates, a share in
 * [0, 1]. A malformed table is not shown at all, rather than in part.
 */
export function headShareRows(provenance: unknown): HeadSearchRegion[] | null {
  const regions = (provenance as { head_search?: { regions?: unknown } } | null | undefined)?.head_search?.regions;
  if (!Array.isArray(regions) || !regions.length) return null;
  const rows: HeadSearchRegion[] = [];
  for (const row of regions as Partial<HeadSearchRegion>[]) {
    if (!row || typeof row.site !== 'string' || !HEAD_SITES.includes(row.site) || !count(row.ernie_candidates) || !count(row.kept_candidates) ||
        row.kept_candidates > row.ernie_candidates || typeof row.share !== 'number' || !Number.isFinite(row.share) || row.share < 0 || row.share > 1) return null;
    rows.push({ site: row.site, ernie_candidates: row.ernie_candidates, kept_candidates: row.kept_candidates, share: row.share });
  }
  return rows;
}

/**
 * The heads the selector offers after Ernie: the packages, then the ready personal heads (`mergeHeadLists`), and the
 * page's current head when the lists do not hold it (a list not read yet or not readable, a personal head of another
 * workspace or since deleted), named by its id so that the selector always shows what the request names.
 */
export function designHeadOptions(heads: readonly HeadListEntry[], current: string): HeadListEntry[] {
  if (!current || heads.some((entry) => entry.head_id === current)) return [...heads];
  return [...heads, { head_id: current, dataset: '', subject: '', ...(isPersonalHeadId(current) ? { personal: true as const } : {}) }];
}
