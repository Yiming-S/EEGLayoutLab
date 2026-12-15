'use client';
import { readRecordLabels, withRecordLabel } from '@/client/record-labels';
import { NOISE_MODEL_PRESETS, normalizeDataPrior } from '../../contracts/scientific-options.mjs';
import { useLanguage } from '@/components/language-provider';

/* oxlint-disable next/no-html-link-for-pages -- preserve established vinext navigation */
import { useEffect, useMemo, useRef, useState } from 'react';

import { followTask, submitTask, cancelTask, isTaskRunning, type TaskConnection, apiFetch } from '@/client/task-client';

import { canCompareRecord } from '@/lib/workspace-navigation';
import { safeReturnHref } from '@/lib/ui-language';
import type { LocalLibrary, SavedRecord } from '@/lib/local-library';
import type { DataPrior } from '@/lib/local-compute';
import type { ConductivityScenarioId, PerturbationRadius } from '@/lib/api-types';
import { isShowcaseDisplayCopy, verifyShowcaseDisplayCopy } from '@/lib/showcase-display-copy';
import type { SpacingFields, SpacingMm } from '@/lib/spacing';

import {
  comparisonNotes,
  jointDecisionThresholds,
  parseDecisionThresholds,
  decisionHref,
  defaultElectrodeNames,
  DESIGN_ELECTRODES,
  STANDARD64_REFERENCE_XYZ_MM,
  exportDesign,
  tryComparisonDesign,
  designSubmission,
  isConductivityScenario,
  isPerturbationRadius,
  restoreDesignEvaluation,
  restorableCoordinateRequest,
  PLUGIN_RESTORE_UNAVAILABLE,
  selectsPlugin,
  FAILED_OFFER,
  LOADING_OFFER,
  FAILED_FORMATS,
  LOADING_FORMATS,
  formatOffer,
  NO_PLUGINS,
  choosesPlugins,
  pluginChoiceOfRequest,
  pluginIdentity,
  pluginOffer,
  pluginRequest,
  readPluginChoice,
  robustnessProtocol,
  validateDesign,
  qualification,
  DEFAULT_SPACING_FIELDS,
  fieldsForSpacing,
  layoutSpacingMm,
  meetsSpacing,
  requestSpacingMm,
  spacingFromFields,
  spacingRefusal,
  type ElectrodeDesign,
  type DecisionThresholds,
  type DesignJob,
  type NoiseModel,
} from '@/lib/design-decision';
import type { PluginChoice, PluginContext, PluginOffer } from '@/lib/plugin-conditions';
import type { FormatOffer } from '@/lib/coordinate-plugins';

/** `GET /api/extensions` that gave no document (a refusal, a network error, an answer that is no JSON). */
const FAILED_DOCUMENT = Symbol('no extensions document');

/**
 * What a result was computed for: the fields the request carries, after the defaults each option implies. `plugins` is
 * `pluginIdentity` of the plugins chosen (plan 0006, slice 9), absent without one; `noise` is `plugin` while a noise
 * plugin replaces the preset.
 */
function evaluationIdentity(value: { action: string; design: unknown; radius_mm?: number; seed?: number; noise: string; scenario: string; robustness: boolean; prior: DataPrior | null; spacing: SpacingMm | null; plugins?: string }) {
  const evaluate = value.action === 'evaluate';
  return JSON.stringify({ action: value.action, design: value.design, radius_mm: value.radius_mm, seed: value.seed,
    // A data prior carries its own noise, so the noise choice is not part of the request.
    noise: value.prior ? '' : value.noise, scenario: evaluate ? value.scenario : '', robustness: evaluate && !value.scenario && value.robustness, prior: value.prior,
    spacing: value.spacing, ...(value.plugins ? { plugins: value.plugins } : {}) });
}

/** The noise of an identity: the preset's id, or `plugin` while a noise plugin replaces it. */
const noiseKey = (preset: string, plugins: PluginChoice) => (plugins.noise ? 'plugin' : preset);

/** A coordinate draft keeps the typed diameter and edge gap, when there are any. */
function draftSpacingFields(value: unknown): SpacingFields | null {
  const fields = value as Partial<SpacingFields> | null | undefined;
  if (!fields || typeof fields.diameter !== 'string' || typeof fields.gap !== 'string' || fields.diameter.length > 16 || fields.gap.length > 16) return null;
  return { diameter: fields.diameter, gap: fields.gap };
}

/**
 * A design of 8 to 63 points always carries one name per point (plan 0005 slice 4): its own, else the nearest unused
 * 10-05 cap labels, which the page shows, lets the user edit and submits with an evaluation or an offset test (slice
 * 5). A 64-point design is kept as it is.
 */
function namedDesign(design: ElectrodeDesign): ElectrodeDesign {
  return design.xyz_mm.length < DESIGN_ELECTRODES && !design.electrode_names
    ? { ...design, electrode_names: defaultElectrodeNames(design.xyz_mm) } : design;
}

export function useDecisionController(
  mode: 'compare' | 'coordinates' = 'compare',
) {
  const { tx, locale } = useLanguage();
  const [library, setLibrary] = useState<LocalLibrary | null>(null),
    [ids, setIds] = useState<string[]>(['', '']);
  const [records, setRecords] = useState<SavedRecord[]>([]),
    [error, setError] = useState(''),
    [ready, setReady] = useState(false);
  const [selectionError, setSelectionError] = useState('');
  const [annotationRefs, setAnnotationRefs] = useState<Record<string, string>>({});
  const [draftNotice, setDraftNotice] = useState('');
  const [returnTo, setReturnTo] = useState('');
  const [thresholds, setThresholds] = useState<DecisionThresholds>(jointDecisionThresholds());
  const [imported, setImportedState] = useState<ElectrodeDesign | null>(null),
    [importError, setImportError] = useState('');
  const setImported = (value: ElectrodeDesign | null) => setImportedState(value && namedDesign(value));
  const [pollRevision, setPollRevision] = useState(0);
  const [connection, setConnection] = useState<TaskConnection>('connected');
  const alive = useRef(true);
  const requestController = useRef<AbortController | null>(null);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; requestController.current?.abort(); };
  }, []);
  const [job, setJob] = useState<DesignJob | null>(null);
  const [jobIdentity, setJobIdentity] = useState('');
  const [restoredRecord, setRestoredRecord] = useState('');
  const [busy, setBusy] = useState(false),
    [computeError, setComputeError] = useState(''),
    [testTarget, setTestTarget] = useState(
      mode === 'coordinates' ? 'import' : 'a',
    );
  const [radius, setRadius] = useState<PerturbationRadius>(6),
    [seed, setSeed] = useState(42),
    [noiseModelId, setNoiseModelId] = useState('iid'),
    [scenarioId, setScenarioId] = useState<ConductivityScenarioId | ''>(''),
    [robustness, setRobustness] = useState(false),
    [dataPrior, setDataPrior] = useState<DataPrior | null>(null),
    [dataPriorSource, setDataPriorSource] = useState('');
  // The electrode diameter and edge gap typed for imported coordinates (plan 0005 slice 9).
  const [spacingFields, setSpacingFields] = useState<SpacingFields>(DEFAULT_SPACING_FIELDS);
  // The plugins the form offers (GET /api/extensions) and the ones chosen (plan 0006, slice 9). Until the service
  // answers, and when it cannot, nothing is offered and the form is as before.
  const [offer, setOffer] = useState<PluginOffer>(LOADING_OFFER);
  // The coordinate-format plugins of the same document, for the import page and the exports (slice 10).
  const [formats, setFormats] = useState<FormatOffer>(LOADING_FORMATS);
  // Each reading of GET /api/extensions; a retry after the plugins could not be listed reads it again.
  const [offerReading, setOfferReading] = useState(0);
  const [plugins, setPlugins] = useState<PluginChoice>(NO_PLUGINS);
  const noiseModel = NOISE_MODEL_PRESETS.find((preset) => preset.id === noiseModelId)?.value as NoiseModel | undefined;
  const [action, setAction] = useState<'evaluate' | 'perturb'>('evaluate');
  const [showEvaluated, setShowEvaluated] = useState(true);
  // The plugins the service's evaluation interpreter offers; anything but its document offers none, and is `failed`
  // (the plugins could not be listed) until a retry reads them.
  useEffect(() => {
    const controller = new AbortController();
    void apiFetch('/api/extensions', { signal: controller.signal, cache: 'no-store' })
      .then(async (response): Promise<unknown> => (response.ok ? await response.json() : FAILED_DOCUMENT))
      .catch(() => FAILED_DOCUMENT)
      .then((document) => {
        if (controller.signal.aborted) return;
        setOffer(document === FAILED_DOCUMENT ? FAILED_OFFER : pluginOffer(document));
        setFormats(document === FAILED_DOCUMENT ? FAILED_FORMATS : formatOffer(document));
      });
    return () => controller.abort();
  }, [offerReading]);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (controller.signal.aborted) return;
      setReturnTo(q.get('returnTo') ?? '');
      if (mode === 'coordinates' && q.has('a') && q.get('resume') !== '1') setTestTarget('a');
      if (mode === 'coordinates' && q.get('resume') === '1') {
        try {
          const raw = sessionStorage.getItem('eeg-coordinate-tab-draft');
          if (raw) {
            const draft = JSON.parse(raw);
            setImported(validateDesign(draft.design));
            if (
              Number.isInteger(draft.seed) &&
              draft.seed >= 0 &&
              draft.seed <= 9999
            )
              setSeed(draft.seed);
            if (isPerturbationRadius(draft.radius_mm)) setRadius(draft.radius_mm);
            if (['evaluate', 'perturb'].includes(draft.action)) setAction(draft.action);
            if (NOISE_MODEL_PRESETS.some((preset) => preset.id === draft.noise_model_id)) setNoiseModelId(draft.noise_model_id);
            if (draft.conductivity_scenario === '' || isConductivityScenario(draft.conductivity_scenario)) setScenarioId(draft.conductivity_scenario);
            if (draft.robustness === true) setRobustness(true);
            const fields = draftSpacingFields(draft.spacing_fields);
            if (fields) setSpacingFields(fields);
            try {
              const prior = normalizeDataPrior(draft.data_prior) as DataPrior | undefined;
              if (prior) { setDataPrior(prior); setDataPriorSource(typeof draft.data_prior_source === 'string' ? draft.data_prior_source.slice(0, 200) : ''); }
            } catch { /* An invalid stored prior is dropped; the draft still restores. */ }
            // The plugins chosen come back as chosen (shown unavailable when no longer offered); a choice that cannot
            // be read is said, never left to look like the built-in model (plan 0006, slice 9).
            const chosen = draft.plugins === undefined ? NO_PLUGINS : readPluginChoice(draft.plugins);
            if (chosen) setPlugins(chosen);
            setDraftNotice(chosen ? '已恢复坐标草稿；尚未重新评价。' : '已恢复坐标草稿，但其中的插件选择无法读取；请重新选择插件噪声模型和插件指标。');
          }
        } catch {
          setImportError('坐标草稿无法恢复，请重新导入文件。');
        }
      }
    });
    apiFetch('/api/local-compute/library', { signal: controller.signal })
      .then(async (r) => {
        if (!r.ok) throw new Error('方案目录暂时无法读取，请稍后重试。');
        const listed = (await r.json()) as LocalLibrary;
        if (listed.schema !== 'local-data-library/1')
          throw new Error('目录格式错误');
        const labels = await readRecordLabels(controller.signal);
        const data: LocalLibrary = { ...listed, records: listed.records.map((record) => withRecordLabel(record, labels)) };
        setThresholds(parseDecisionThresholds(q));
        setLibrary(data);
        const eligible = data.records.filter(canCompareRecord);
        const a = q.has('a')
          ? eligible.find((r) => r.id === q.get('a'))
          : (eligible.find(
              (r) =>
                r.dataset_id === 'strict_area' &&
                r.area_cap_cm2 === 60 &&
                r.region_count === 2 &&
                r.mode.includes('whole'),
            ) ?? eligible[0]);
        const b = q.has('b')
          ? eligible.find((r) => r.id === q.get('b'))
          : eligible.find(
              (r) =>
                r.id !== a?.id &&
                r.dataset_id === a?.dataset_id &&
                r.area_cap_cm2 === a?.area_cap_cm2 &&
                r.region_count === 4 &&
                r.mode === a?.mode,
            );
        setIds([a?.id ?? '', b?.id !== a?.id ? (b?.id ?? '') : '']);
        const refs: Record<string, string> = {};
        for (const [row, key] of [[a, 'annotation_a'], [b, 'annotation_b']] as const) {
          const value = q.get(key);
          if (row && value && /^[a-f0-9]{64}$/.test(value)) refs[row.id] = value;
        }
        setAnnotationRefs(refs);
        if (mode === 'coordinates' && a?.dataset_id === 'design_evaluation' && q.has('a') && q.get('resume') !== '1') setRestoredRecord(a.id);
        if ((q.has('a') && !a) || (q.has('b') && !b))
          setSelectionError('指定记录不支持此工具，请重新选择布局。');
        setReady(true);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [mode]);
  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    Promise.all(
      ids.filter(Boolean).map(async (id) => {
        const r = await apiFetch('/api/local-compute/library/' + id + (annotationRefs[id] ? '?annotation_id=' + annotationRefs[id] : ''), {
          signal: controller.signal,
        });
        if (!r.ok) throw new Error('所选记录读取失败');
        const value = (await r.json()) as { record: SavedRecord };
        if (value.record?.id !== id) throw new Error('返回记录身份不匹配');
        let saved, displayDesign;
        if (id === restoredRecord) {
          const response = await apiFetch('/api/local-compute/library/' + id + '/bundle' + (annotationRefs[id] ? '?annotation_id=' + annotationRefs[id] : ''), { signal: controller.signal });
          if (!response.ok) throw new Error('保存的坐标评价读取失败');
          const bundle = await response.json();
          if (isShowcaseDisplayCopy(bundle)) {
            const copy = await verifyShowcaseDisplayCopy(bundle, value.record);
            // The copy supplies coordinates for a new draft, never a restored cache identity or job.
            displayDesign = exportDesign(copy.record);
          } else saved = restoreDesignEvaluation(bundle, value.record);
        }
        return { record: value.record, saved, displayDesign };
      }),
    )
      .then((rows) => {
        if (controller.signal.aborted) return;
        setRecords(rows.map(row => row.record));
        const display = rows.find(row => row.displayDesign);
        if (display?.displayDesign) {
          setImported(display.displayDesign); setTestTarget('import');
          setJob(null); setJobIdentity('');
          setDraftNotice('已载入脱敏展示副本的坐标草稿；未恢复原始计算身份或已评价任务。');
        }
        const saved = rows.find(row => row.saved);
        if (saved?.saved) {
          const { action, radius_mm, seed, noise_model_id, conductivity_scenario, robustness: robust, data_prior, spacing, result } = saved.saved, design = namedDesign(saved.saved.design);
          setImported(design); setTestTarget('import'); setAction(action); setRadius(radius_mm); setSeed(seed); setNoiseModelId(noise_model_id); setScenarioId(conductivity_scenario); setRobustness(robust);
          setDataPrior(data_prior ?? null); setDataPriorSource(''); setSpacingFields(fieldsForSpacing(spacing)); setPlugins(NO_PLUGINS);
          setJobIdentity(evaluationIdentity({ action, design, radius_mm, seed, noise: noise_model_id, scenario: conductivity_scenario, robustness: robust, prior: data_prior ?? null, spacing }));
          setJob({ id: 'saved-' + saved.record.id, key: saved.record.id, status: 'completed', message: '已载入保存的坐标评价。', progress: 1, result, cached: true,
            ...(saved.record.electrode_annotation ? { annotation_id: saved.record.electrode_annotation.id, electrode_annotation: saved.record.electrode_annotation } : {}) });
        }
        setError('');
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [ids, ready, annotationRefs, restoredRecord]);
  const shown = records.filter((r) => ids.includes(r.id));
  // The comparison page's link to the coordinate page names record A; for a layout of 8 to 63 electrodes it also carries
  // the electrode names A was opened with (`annotation_a`), so a saved K evaluation reopens there with them rather than
  // with the default 10-05 labels (plan 0005 slice 5). A 64-electrode record keeps its link.
  const first = records.find((r) => r.id === ids[0]);
  const coordinateNames = mode === 'compare' && first?.layout && first.layout.xyzMm.length < DESIGN_ELECTRODES ? annotationRefs[first.id] : undefined;
  const loaded =
    ready && ids.filter(Boolean).every((id) => shown.some((r) => r.id === id));
  const choices = library?.records.filter(canCompareRecord) ?? [];
  const notes = loaded ? comparisonNotes(shown, locale) : [];
  const targetRecord = shown.find(
    (r) => r.id === ids[testTarget === 'b' ? 1 : 0],
  );
  // A saved layout is re-evaluated and offset-tested when it is a valid design (`tryComparisonDesign`, the pair cards'
  // rule): 8 to 63 points, named as above, or a balanced 64 (plan 0005 slice 5).
  const savedDesign = useMemo(() => {
    const value = tryComparisonDesign(targetRecord);
    return value && namedDesign(value);
  }, [targetRecord]);
  const design = testTarget === 'import' ? imported : savedDesign;
  // The minimum spacing an evaluation checks (plan 0005 slice 9): the typed diameter and edge gap for imported
  // coordinates, a saved layout's own spacing otherwise (shown read-only). Null while the typed fields are invalid.
  const spacingChoice = spacingFromFields(spacingFields);
  const spacing: SpacingMm | null = testTarget === 'import' ? (spacingChoice.ok ? spacingChoice.spacing : null) : layoutSpacingMm(targetRecord);
  // Coordinates closer than a non-default spacing are refused before submitting; the service refuses them as well.
  const spacingProblem = design && spacing !== null && spacing !== 4 && !meetsSpacing(design.xyz_mm, spacing) ? spacingRefusal(spacing) : '';
  // Session robustness and position offsets take every design: a 64-point one is evaluated under standard/1, one of 8
  // to 63 points under standard/2 (plan 0005 slice 6, decision K5), which `designSubmission` picks by the point count.
  const robust = robustness;
  // The plugins chosen (plan 0006, slice 9) and what keeps them from an evaluation of this design: a request built
  // under `pluginContext`, or why there is none (shown beside the run button).
  const pluginContext = (run: string): PluginContext => ({ action: run, electrodes: design ? design.xyz_mm.length : null, scenario: !!scenarioId, robustness: robust, dataPrior: !!dataPrior });
  const pluginSubmission = pluginRequest(plugins, offer, pluginContext('evaluate'));
  const pluginKey = pluginIdentity(plugins, offer);
  const requestIdentity = evaluationIdentity({ action, design, radius_mm: radius, seed, noise: noiseKey(noiseModelId, plugins), scenario: scenarioId, robustness: robust, prior: dataPrior, spacing, plugins: pluginKey });
  const result =
    jobIdentity === requestIdentity && job?.status === 'completed'
      ? job.result
      : null;
  const resultQualification = result
    ? qualification({ metrics: result.nominal }, thresholds)
    : null;
  // The coordinates page keeps only the AR and the evaluation it reopens; a
  // comparison carries both records and the full requirement.
  const hereUrl = new URL(
    mode === 'coordinates'
      ? '/coordinates?' + new URLSearchParams({ ar: String(thresholds.field),
        ...(library?.records.some(r => r.id === ids[0] && r.dataset_id === 'design_evaluation') ? { a: ids[0] } : {}) }).toString()
      : decisionHref(ids, thresholds),
    'http://localhost',
  );
  if (returnTo)
    hereUrl.searchParams.set('returnTo', safeReturnHref(returnTo, '/library'));
  if (mode === 'coordinates' && imported)
    hereUrl.searchParams.set('resume', '1');
  ids.forEach((id, index) => { if (annotationRefs[id] && (index === 0 || mode !== 'coordinates')) hereUrl.searchParams.set(index ? 'annotation_b' : 'annotation_a', annotationRefs[id]); });
  if (restoredRecord && job?.key === restoredRecord && result) hereUrl.searchParams.delete('resume');
  const here = hereUrl.pathname + hereUrl.search;
  useEffect(() => {
    if (mode !== 'coordinates' || !imported) return;
    try {
      sessionStorage.setItem(
        'eeg-coordinate-tab-draft',
        JSON.stringify({ design: imported, seed, radius_mm: radius, action, noise_model_id: noiseModelId, conductivity_scenario: scenarioId, robustness,
          ...(dataPrior ? { data_prior: dataPrior, data_prior_source: dataPriorSource } : {}),
          ...(spacingFields.diameter || spacingFields.gap ? { spacing_fields: spacingFields } : {}),
          // The plugins chosen, as the form holds them (plan 0006, slice 9).
          ...(choosesPlugins(plugins) ? { plugins } : {}) }),
      );
    } catch {
      void Promise.resolve().then(() =>
        setDraftNotice('当前标签页无法暂存坐标；离开前请保留原始文件。'),
      );
    }
  }, [mode, imported, seed, radius, action, noiseModelId, scenarioId, robustness, dataPrior, dataPriorSource, spacingFields, plugins]);
  useEffect(() => {
    if (ready) window.history.replaceState(null, '', here);
  }, [ready, here]);
  const jobSnapshot = useRef(job);
  useEffect(() => { jobSnapshot.current = job; }, [job]);
  // An evaluation runs for up to ten minutes; a visitor who leaves and comes back gets it back.
  useEffect(() => {
    if (mode !== 'coordinates') return;
    const controller = new AbortController();
    apiFetch('/api/design-evaluation/health', { signal: controller.signal, cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((health: { active_job?: DesignJob | null } | null) => {
        const active = health?.active_job, request = active?.request;
        if (controller.signal.aborted || !active || !request || !isTaskRunning(active) || jobSnapshot.current) return;
        // Only the page's own kind of job: an Ernie evaluation or offset test, not a job on another head.
        if (!restorableCoordinateRequest(request)) return;
        let restored: ElectrodeDesign, prior: DataPrior | undefined;
        try { restored = validateDesign(request.design); prior = normalizeDataPrior(request.data_prior) as DataPrior | undefined; } catch { return; }
        // The request has no names; a K design gets back the names it was submitted with, when the job carries them.
        if (restored.xyz_mm.length < DESIGN_ELECTRODES) {
          try { restored = validateDesign({ ...restored, electrode_names: active.electrode_annotation?.electrode_names }); } catch { /* default names below */ }
          restored = namedDesign(restored);
        }
        // A plugin's job comes back with the plugins it selected (plan 0006, slice 9), shown unavailable when they are
        // no longer offered, never as `iid` (design 0006, H2); one whose plugins cannot be read is not taken over.
        const chosen = selectsPlugin(request) ? pluginChoiceOfRequest(request) : NO_PLUGINS;
        if (!chosen) { setDraftNotice(PLUGIN_RESTORE_UNAVAILABLE); return; }
        const preset = chosen.noise ? undefined : NOISE_MODEL_PRESETS.find((item) => JSON.stringify(item.value ?? null) === JSON.stringify(request.noise_model ?? null));
        // A model this page does not offer cannot be shown with its conditions.
        if (!chosen.noise && !preset) return;
        // A noise plugin replaces the preset, which stays independent noise underneath.
        const noise = preset?.id ?? 'iid';
        const scenario = request.action === 'evaluate' ? (request.conductivity_scenario ?? '') : '';
        // A job whose scenario this page does not offer cannot be shown with its conditions.
        if (scenario !== '' && !isConductivityScenario(scenario)) return;
        const jobSpacing = requestSpacingMm(request);
        if (request.min_spacing_mm !== undefined && request.min_spacing_mm !== jobSpacing) return;
        setImported(restored); setTestTarget('import');
        if (isPerturbationRadius(request.radius_mm)) setRadius(request.radius_mm);
        if (typeof request.seed === 'number') setSeed(request.seed);
        const robust = request.action === 'evaluate' && request.robustness === robustnessProtocol(restored.xyz_mm.length);
        setAction(request.action); setNoiseModelId(noise); setScenarioId(scenario); setRobustness(robust); setDataPrior(prior ?? null); setDataPriorSource('');
        setSpacingFields(fieldsForSpacing(jobSpacing)); setPlugins(chosen);
        // The request's options are canonical, so its identity is the form's whether or not the plugins are offered yet.
        setJobIdentity(evaluationIdentity({ action: request.action, design: restored, radius_mm: request.radius_mm, seed: request.seed, noise: noiseKey(noise, chosen),
          scenario, robustness: robust, prior: prior ?? null, spacing: jobSpacing, plugins: pluginIdentity(chosen, LOADING_OFFER) }));
        setJob(active); setPollRevision((value) => value + 1);
        setDraftNotice('已恢复离开前提交的坐标评价，正在继续查询进度。');
      })
      .catch(() => { /* Without the service, the page works as before. */ });
    return () => controller.abort();
  }, [mode]);
  /** After repeated failed polls, the visitor can ask again instead of reloading the page. */
  const reconnect = () => { setConnection('connected'); setComputeError(''); setPollRevision((value) => value + 1); };
  const jobId = job?.id,
    jobStatus = job?.status;
  useEffect(() => {
    const initial = jobSnapshot.current;
    if (!initial || !isTaskRunning(initial)) return;
    const controller = new AbortController();
    void followTask({
      service: 'design-evaluation', initial, signal: controller.signal,
      onJob(value) { setJob((current) => current?.id === jobId ? value : current); },
      onConnection(state, failure) {
        setConnection(state);
        setComputeError(failure?.message ?? '');
      },
    }).catch(() => { /* Connection errors are separate from backend task status. */ });
    return () => controller.abort();
  }, [jobId, jobStatus, pollRevision]);
  const computing = busy || (isTaskRunning(job) && connection !== 'blocked');
  async function runEvaluation(action: 'evaluate' | 'perturb') {
    if (!design || computing || spacing === null || spacingProblem) return;
    // The plugins chosen go only with an evaluation they may be used for; the reason is shown at the run button.
    const chosen = pluginRequest(plugins, offer, pluginContext(action));
    if (!chosen.ok) return;
    const submittedIdentity = evaluationIdentity({ action, design, radius_mm: radius, seed, noise: noiseKey(noiseModelId, plugins), scenario: scenarioId, robustness: robust, prior: dataPrior, spacing, plugins: pluginKey });
    setAction(action);
    setBusy(true);
    setComputeError('');
    try {
      const controller = new AbortController();
      requestController.current = controller;
      const data = await submitTask<{ job: DesignJob }>('design-evaluation',
        designSubmission(design, action, radius, seed, chosen.members.noise_model ? undefined : noiseModel, scenarioId || undefined, robust, dataPrior ?? undefined, spacing,
          chosen.members), { signal: controller.signal, errorMessage: '计算未启动' });
      if (!alive.current) return;
      setConnection('connected');
      setPollRevision(value => value + 1);
      setJobIdentity(submittedIdentity);
      setJob(data.job);
    } catch (e) {
      if (alive.current) setComputeError(e instanceof Error ? e.message : '计算未启动');
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  async function cancel() {
    if (!job) return;
    try {
      const id = job.id;
      const data = await cancelTask<{ job: DesignJob }>('design-evaluation', id);
      if (alive.current) setJob(current => current?.id === id ? data.job : current);
    } catch (e) {
      if (alive.current) setComputeError(e instanceof Error ? e.message : '停止请求失败');
    }
  }
  const referenceXyzMm =
    shown[0]?.layout?.referenceXyzMm ?? STANDARD64_REFERENCE_XYZ_MM;
  const preview =
    design
      ? {
          id: design.name,
          xyzMm:
            showEvaluated && result ? result.evaluated_xyz_mm : design.xyz_mm,
          regionIndices: design.region_indices,
          referenceXyzMm,
        }
      : undefined;
  return {
    tx,
    locale,
    ids,
    imported,
    setIds: (next: React.SetStateAction<string[]>) => {
      setSelectionError('');
      setIds(next);
    },
    records,
    error: selectionError || error,
    draftNotice,
    thresholds,
    setThresholds,
    setImported: (value: ElectrodeDesign | null) => {
      setDraftNotice('');
      if (value) setSelectionError('');
      setImported(value);
    },
    importError,
    setImportError,
    job,
    computeError,
    connection,
    testTarget,
    setTestTarget,
    radius,
    setRadius,
    seed,
    setSeed,
    noiseModelId,
    scenarioId,
    setScenarioId,
    robustness,
    setRobustness,
    setNoiseModelId,
    dataPrior,
    dataPriorSource,
    setDataPrior: (value: DataPrior | null, source = '') => { setDataPrior(value); setDataPriorSource(value ? source : ''); },
    offer,
    reloadOffer: () => { setOffer(LOADING_OFFER); setFormats(LOADING_FORMATS); setOfferReading((value) => value + 1); },
    formats,
    plugins,
    setPlugins,
    pluginSubmission,
    spacingFields,
    setSpacingFields,
    spacingChoice,
    spacing,
    spacingProblem,
    action,
    showEvaluated,
    setShowEvaluated,
    here,
    coordinateNames,
    shown,
    loaded,
    choices,
    notes,
    design,
    requestIdentity,
    jobIdentity,
    result,
    resultQualification,
    computing,
    reconnect,
    runEvaluation,
    cancel,
    preview,
  };
}
