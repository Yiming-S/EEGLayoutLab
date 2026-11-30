'use client';
import { useEffect, useRef, useState } from 'react';
import { parseDesign, type ElectrodeDesign } from '../../lib/design-decision';
import { STUDY_DRAFT_LIMIT, studyDesign } from './robustness-draft';
import type { SpacingMm } from '../../lib/spacing';

/**
 * File inputs replace a draft only after validation; superseded reads cannot restore older coordinates. The draft keeps
 * the layout's minimum spacing (plan 0005 slice 9): the coordinate page's, a saved layout's own, 4 mm for a file.
 */
export function useStudyDesignDraft(handoff: ElectrodeDesign | null, selectedStudyId?: string, handoffSpacing: SpacingMm = 4) {
  const [fileDraft, setFileDraft] = useState<{ chosen: boolean; design: ElectrodeDesign | null; spacing?: SpacingMm }>({ chosen: false, design: null });
  const [titleOverride, setTitleOverride] = useState<string | null>(null), [error, setError] = useState('');
  const current = useRef<AbortController | null>(null), mounted = useRef(true), [loading, setLoading] = useState(false);
  useEffect(() => { current.current?.abort(); current.current = null; }, [selectedStudyId]);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; current.current?.abort(); current.current = null; }; }, []);
  const readFile = async (file: File) => {
    current.current?.abort(); const controller = new AbortController(); current.current = controller;
    controller.signal.addEventListener('abort', () => { if (current.current === controller && mounted.current) setLoading(false); }, { once: true });
    setFileDraft({ chosen: true, design: null }); setTitleOverride(''); setError(''); setLoading(true);
    try {
      if (!Number.isSafeInteger(file.size) || file.size < 0 || file.size > STUDY_DRAFT_LIMIT) throw new Error('研究坐标草稿超过64 KiB');
      const raw = await file.text(); if (controller.signal.aborted || current.current !== controller) return;
      const imported = studyDesign(parseDesign(raw, file.name)); setFileDraft({ chosen: true, design: imported }); setTitleOverride(imported.name);
    } catch (caught) { if (!controller.signal.aborted && current.current === controller) setError(caught instanceof Error ? caught.message : '坐标文件无法读取'); }
    finally { if (current.current === controller) { current.current = null; setLoading(false); } }
  };
  /** A saved layout's coordinates replace the draft like a file would. */
  const chooseDesign = (chosen: ElectrodeDesign, spacing: SpacingMm = 4) => {
    current.current?.abort(); current.current = null;
    setFileDraft({ chosen: true, design: chosen, ...(spacing !== 4 ? { spacing } : {}) }); setTitleOverride(chosen.name); setError(''); setLoading(false);
  };
  const design = fileDraft.chosen ? fileDraft.design : handoff;
  const spacing: SpacingMm = fileDraft.chosen ? (fileDraft.spacing ?? 4) : handoffSpacing;
  return { design, spacing, title: titleOverride ?? design?.name ?? '', setTitle: setTitleOverride, error, loading, readFile, chooseDesign };
}
