import { translateText, withoutBidiControls, type Locale } from './core.ts';
import { labelNamesEvaluation, labelNamesRegions, recordAllocationLabel, recordBaseTitle, recordConditionLabels, recordElectrodeLabel, recordNameParts, recordNoiseLabel, recordObjectiveLabel, recordSeedParts, recordSpacingParts, recordTitle } from '../ui-language.ts';
import { shownDataset, type SavedSummary } from '../local-library.ts';
import type { EditorRecord } from '../electrode-editor';

/** User-assigned names are data, not translation keys. Old source records stay untouched. */
export function localizedRecordTitle(record: SavedSummary, locale: Locale): string {
  if (!record.mode) return record.label;
  if (shownDataset(record.dataset_id) === 'design_evaluation') {  // a coordinate evaluation of 0.x too (slice 12)
    const count = labelNamesRegions(record.label, record.region_count) ? [] : [locale === 'en'
      ? `${record.region_count} ${record.region_count === 1 ? 'region' : 'regions'}` : `${record.region_count}个区域`];
    return [...recordNameParts(record), ...count, record.label, ...(labelNamesEvaluation(record.label) ? [] : [locale === 'en' ? 'evaluated coordinates' : '已评价坐标']),
      ...recordConditionLabels(record, locale).map(label => translateText(label, locale)),
      ...recordSpacingParts(record)[1].map(label => translateText(label, locale))].join(' · ');
  }
  const noise = recordNoiseLabel(record);
  const allocation = recordAllocationLabel(record);
  const objective = recordObjectiveLabel(record);
  const electrodes = recordElectrodeLabel(record);
  return [...recordNameParts(record), translateText(recordBaseTitle(record), locale), ...(noise ? [translateText(noise, locale)] : []),
    ...(allocation ? [translateText(allocation, locale)] : []),
    ...(objective ? [translateText(objective, locale)] : []),
    ...(electrodes ? [translateText(electrodes, locale)] : []),
    ...recordSpacingParts(record)[0].map(label => translateText(label, locale)),
    ...recordSeedParts(record).map(label => translateText(label, locale)),
    // A search on another head ends with it (plan 0005 slice 15), as its untranslated title does.
    ...recordConditionLabels(record, locale).map(label => translateText(label, locale))].join(' · ');
}

/** Use parent metadata for system titles; unknown names remain original data. */
export function localizedEditorParentTitle(
  record: Pick<EditorRecord, 'parent_id' | 'parent_label'>,
  parents: SavedSummary[],
  locale: Locale,
) {
  const parent = parents.find((row) => row.id === record.parent_id);
  return parent ? localizedRecordTitle(parent, locale) : record.parent_label;
}

/** Both languages remain searchable without changing selection when locale changes. The id is searched separately (lib/library-search.ts). */
export function recordSearchText(record: SavedSummary): string {
  const masks = record.request?.mask_codes ?? [];
  const synonyms = [
    masks.some((m) => ['PL', 'PR'].includes(m)) ? 'ear behind-ear postauricular' : '',
    masks.some((m) => ['AL', 'AR'].includes(m)) ? 'ear around-ear ear-surround periauricular' : '',
    masks.some((m) => ['FL', 'FM', 'FR'].includes(m)) ? 'forehead frontal' : '',
    masks.some((m) => ['OL', 'OR'].includes(m)) ? 'eye orbital periocular' : '',
  ];
  // A plugin's text in a title is isolated (`isolateText`); it is searched as it reads.
  return withoutBidiControls([recordTitle(record), record.label, localizedRecordTitle(record, 'en'), localizedRecordTitle(record, 'zh-CN'), ...synonyms].join(' ')).toLowerCase();
}
