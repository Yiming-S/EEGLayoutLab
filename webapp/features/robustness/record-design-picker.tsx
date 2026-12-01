'use client';
import { LIBRARY_TIMEOUT_MS, readLibrary } from '@/client/record-labels';
import { useEffect, useMemo, useState } from 'react';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { apiJson } from '@/client/task-client';
import { DESIGN_ELECTRODES, exportDesign, type ElectrodeDesign } from '@/lib/design-decision';
import { localizedRecordTitle } from '@/lib/i18n/records';
import type { Locale } from '@/lib/i18n/core';
import { groupByLayout } from '@/lib/layout-page';
import { listedElectrodeCount, type LocalLibrary, type SavedRecord, type SavedSummary } from '@/lib/local-library';
import { layoutSpacingMm, type SpacingMm } from '@/lib/spacing';
import { studyDesign } from './robustness-draft';

const STUDY_SOURCES = ['strict_area', 'cache', 'design_evaluation'];
const DIGEST = /^[a-f0-9]{64}$/;

export type StudyDesignChoice = { value: string; id: string; annotation_id?: string; title: string };

/**
 * The saved layouts a study takes its coordinates from: one choice per layout, its nominal record named, for every
 * completed layout of 8 to 64 electrodes (plan 0005 slice 6). A layout of 8 to 63 electrodes adds one choice per set of
 * electrode names saved with one of its records (the listing's `electrode_annotations`), read with those names; without
 * one, its points take the default 10-05 labels (`studyDesign`). A 64-electrode layout keeps its one choice.
 */
export function studyDesignChoices(library: Pick<LocalLibrary, 'records' | 'electrode_annotations'>, locale: Locale, savedNames = '已保存的电极名称'): StudyDesignChoice[] {
  const title = (record: SavedSummary) => localizedRecordTitle({ ...record, evaluation_condition: undefined }, locale);
  const annotations = Array.isArray(library.electrode_annotations) ? library.electrode_annotations : [];
  return groupByLayout(library.records.filter(record => record.status === 'completed' && record.layout_key && STUDY_SOURCES.includes(record.dataset_id)))
    .flatMap(group => {
      const record = group[0], base = { value: record.id, id: record.id, title: title(record) };
      if (listedElectrodeCount(record) >= DESIGN_ELECTRODES) return [base];
      const ids = new Set(group.map(row => row.id));
      return [base, ...annotations.filter(annotation => ids.has(annotation?.record_id) && typeof annotation.id === 'string' && DIGEST.test(annotation.id))
        .map(annotation => ({ value: `${annotation.record_id}:${annotation.id}`, id: annotation.record_id, annotation_id: annotation.id,
          title: `${base.title} · ${savedNames} ${annotation.id.slice(0, 8)}` }))];
    });
}

/** A study's coordinates taken from a saved layout: one choice per layout, nominal record named. */
export function RecordDesignPicker({ disabled, onChoose }: { disabled?: boolean; onChoose: (design: ElectrodeDesign, spacing: SpacingMm) => void }) {
  const { tx, locale } = useLanguage();
  const [library, setLibrary] = useState<LocalLibrary | null>(null), [error, setError] = useState(''), [reading, setReading] = useState(false);
  const [value, setValue] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    readLibrary({ signal: controller.signal, errorMessage: '方案目录暂时无法读取，请稍后重试。' })
      .then(data => setLibrary(data))
      .catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '方案目录暂时无法读取，请稍后重试。'); });
    return () => controller.abort();
  }, []);
  const choices = useMemo(() => library ? studyDesignChoices(library, locale, tx('已保存的电极名称')) : [], [library, locale, tx]);
  const choose = async (chosen: string) => {
    setValue(chosen); setError('');
    const choice = choices.find(item => item.value === chosen);
    if (!choice) return;
    setReading(true);
    try {
      const query = choice.annotation_id ? '?annotation_id=' + choice.annotation_id : '';
      const { record } = await apiJson<{ record: SavedRecord }>('/api/local-compute/library/' + choice.id + query, { errorMessage: '方案读取失败或完整性校验未通过', timeoutMs: LIBRARY_TIMEOUT_MS });
      // 8 to 64 electrodes; a K layout read without names takes the default labels.
      const design = studyDesign(exportDesign(record));
      // The layout's own minimum spacing goes with its coordinates (plan 0005 slice 9).
      onChoose({ ...design, name: localizedRecordTitle({ ...record, evaluation_condition: undefined }, locale) }, layoutSpacingMm(record));
    } catch (reason) { setError(reason instanceof Error ? reason.message : '方案读取失败或完整性校验未通过'); setValue(''); }
    finally { setReading(false); }
  };
  return <label className="lab-label">
    {tx('从已保存布局选择')}
    <select className="lab-select mt-2" value={value} disabled={disabled || reading || !library} onChange={event => void choose(event.target.value)}>
      <option value="">{tx(library ? '选择已保存布局' : '读取方案目录…')}</option>
      {choices.map(choice => <option key={choice.value} value={choice.value}>{choice.title}</option>)}
    </select>
    {reading && <span className="mt-1 block text-xs font-normal text-muted-foreground">{tx('读取所选方案的坐标与指标…')}</span>}
    {error && <span role="alert" className="mt-1 block text-xs font-normal text-danger"><RuntimeMessage message={error} /></span>}
  </label>;
}
