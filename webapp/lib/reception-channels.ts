import { defaultElectrodeNames } from './design-decision.ts';
import type { Locale } from './i18n/core.ts';
import type { SourceResult } from './source-reception';

/**
 * Signal simulation of a layout of 8 to 64 electrodes (plan 0005 slice 8). The candidate side of a result has one
 * channel per point of its layout (`layout.xyzMm`, the rows of `waveforms.candidate.{brain,ecg,eog,noise}_uv`), with
 * its own common average; its reconstructions (`reconstructed_*`) stay on the 64 standard positions, as does the
 * standard64 side.
 */
export const candidateChannelCount = (result: Pick<SourceResult, 'layout'>) => result.layout.xyzMm.length;

const validNames = (names: unknown, count: number): names is string[] =>
  Array.isArray(names) && names.length === count &&
  names.every((name) => typeof name === 'string' && !!name.trim()) && new Set(names).size === count;

/**
 * The names of a result's candidate channels, in its layout's order. A 64-point layout has none: its channels keep
 * their numbers (电极1 … 电极64), as before. A layout of 8 to 63 takes the names its layout page shows for the record:
 * the saved names it was read with (`saved`: one distinct, non-blank name per point), else the nearest unused 10-05
 * labels of its coordinates (`defaultElectrodeNames`, as `layoutPageCoordinates` gives them).
 */
export function receptionChannelNames(result: Pick<SourceResult, 'layout'>, saved?: readonly string[] | null): string[] | null {
  const count = candidateChannelCount(result);
  if (count === 64) return null;
  return validNames(saved, count) ? [...saved] : defaultElectrodeNames(result.layout.xyzMm);
}

/**
 * A named candidate channel's label in the receiver comparison: its name and region. The name is data and is never
 * translated. (A 64-point layout's channels are labelled `电极N · 区域M` through the catalog.)
 */
export const namedChannelLabel = (name: string, region: number, locale: Locale) =>
  `${name} · ${locale === 'en' ? 'Region' : '区域'}${locale === 'en' ? ' ' : ''}${region + 1}`;

/**
 * The scene's JSON export: the result as the service returned it, with the candidate channels' names
 * (`electrode_names`, one per point of `layout.xyzMm`) for a layout of 8 to 63 electrodes. A 64-point result's export
 * keeps its bytes.
 */
export function receptionResultJSON(result: SourceResult, names: readonly string[] | null) {
  return JSON.stringify(names && candidateChannelCount(result) < 64 ? { ...result, electrode_names: [...names] } : result);
}

/**
 * The candidate side's short label (a table column, a tooltip), for the catalog: 自定义64 as before, 自定义K导 for a
 * layout of 8 to 63 electrodes (a template needs more fixed text than 自定义{{0}}).
 */
export const candidateShortLabel = (count: number) => (count === 64 ? '自定义64' : `自定义${count}导`);
