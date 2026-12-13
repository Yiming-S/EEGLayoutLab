'use client';
import { useEffect, useMemo, useRef, useState } from 'react';
import { apiJson } from '@/client/task-client';
import { readLibraryRecord, saveRecordLabel } from '@/client/record-labels';
import { exactScenarioPreset } from '@/lib/scenario-presets';
import { headField, inCatalogOrder, jobDeadlineReached, parseHeadParam, parseSeedParam, requestKey, requestSeedIndex, seedField, SEED_INDICES, type ComputeRequest, type ComputeResult, type ComputeJob, type DataPrior, type SearchNoiseModel } from '@/lib/local-compute';
import { dataPriorParam, parseDataPriorParam } from '@/lib/data-prior';
import { ELECTRODE_COUNTS, MIN_ADAPTIVE_REGION_ELECTRODES, NOISE_MODEL_PRESETS, noiseModelId as presetIdFor, normalizeDataPrior } from '../../contracts/scientific-options.mjs';
import { comparisonLink, parseAR, REGION_COUNTS } from '@/lib/lab-workflow';
import { layoutHref } from '@/lib/layout-page';
import type { SavedRecord } from '@/lib/local-library';
import { MASK_NAMES } from '@/lib/ui-language';
import { DEFAULT_DESIGN_ELECTRODE_COUNT, placementChoices, choiceFromSlots, type PlacementChoice as Choice, type PlacementProtocol as Protocol } from '@/lib/placement-options';
import { DEFAULT_SPACING_FIELDS, fieldsForSpacing, parseSpacingParam, requestSpacingMm, spacingField, spacingFromFields, type SpacingFields } from '@/lib/spacing';

const MASKS = MASK_NAMES;
const choicesFor = (protocol: Protocol | null, count: number) => placementChoices(protocol, count, MASKS);
const DEFAULT_DESIGN_SITES = ['AL', 'AR'];
/** Noise presets usable by layout search (brain background is localization-only). */
export const SEARCH_NOISE_PRESETS = NOISE_MODEL_PRESETS.filter((preset) => preset.search);
const searchNoise = (id: string) => SEARCH_NOISE_PRESETS.find((preset) => preset.id === id)?.value as SearchNoiseModel | undefined;
export const minElectrodesFor = (regionCount: number, allocationMode: 'balanced' | 'adaptive') =>
  allocationMode === 'adaptive' ? regionCount * MIN_ADAPTIVE_REGION_ELECTRODES : regionCount * 2;
// The sweep the page shows (plan 0005 slice 11): `sweep=<id>` in the address, a lowercase UUID; anything else is none.
const SWEEP_PARAM = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
type ObjectiveMode = 'min' | NonNullable<ComputeRequest['objective_mode']>;
const coerceElectrodeCount = (current: number, regionCount: number, allocationMode: 'balanced' | 'adaptive') => {
  const minReq = minElectrodesFor(regionCount, allocationMode);
  return current >= minReq ? current : (ELECTRODE_COUNTS.find((k) => k >= minReq) ?? 64);
};

export function useDesignController() {
  const [protocol, setProtocol] = useState<Protocol | null>(null), [ready, setReady] = useState(false), [error, setError] = useState('');
  const [source, setSource] = useState<SavedRecord | null>(null), [originId, setOriginId] = useState(''), [originKind, setOriginKind] = useState('saved');
  const [editing, setEditing] = useState(true), [draft, setDraft] = useState(false);
  const [regions, setRegions] = useState(2), [choiceId, setChoiceId] = useState(DEFAULT_DESIGN_SITES.join(',')), [radius, setRadius] = useState(35), [ar, setAR] = useState(90);
  const [allocationMode, setAllocationMode] = useState<'balanced' | 'adaptive'>('balanced');
  const [objectiveMode, setObjectiveMode] = useState<ObjectiveMode>('min');
  const [electrodeCount, setElectrodeCount] = useState<number>(DEFAULT_DESIGN_ELECTRODE_COUNT);
  // Electrode diameter plus edge gap gives the minimum spacing (plan 0005 slice 9); empty fields are the default 4 mm.
  const [spacingFields, setSpacingFields] = useState<SpacingFields>(DEFAULT_SPACING_FIELDS);
  // The search seed index (plan 0005 slice 12): 0, the default, gives the results of before.
  const [seed, setSeed] = useState(0);
  // The head the search scores on (plan 0005 slice 15): '' is the Ernie template head, the default.
  const [head, setHead] = useState('');
  const [computed, setComputed] = useState<ComputeResult | null>(null), [status, setStatus] = useState<ComputeJob | null>(null);
  const [notice, setNotice] = useState('');
  const [routeParams, setRouteParams] = useState('');
  const [extraChoice, setExtraChoice] = useState<Choice | null>(null);
  const [customSlots, setCustomSlots] = useState<string[]>(DEFAULT_DESIGN_SITES);
  const [noiseModelId, setNoiseModelId] = useState('iid');
  const [dataPrior, setDataPrior] = useState<DataPrior | null>(null), [dataPriorSource, setDataPriorSource] = useState('');
  const [sweepId, selectSweep] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      const q = new URLSearchParams(window.location.search);
      setRouteParams(q.toString());
      setAR(parseAR(q.get('ar')));
      const sweep = q.get('sweep');
      if (sweep && SWEEP_PARAM.test(sweep)) selectSweep(sweep);
      const p = await apiJson<Protocol>('/data/experiment_protocol_v2.json', { signal: controller.signal, cache: 'default', errorMessage: '设计配置未载入' });
      setProtocol(p);
      const id = q.get('saved') ?? q.get('from');
      if (id) {
        if (!/^[a-f0-9]{64}$/.test(id)) throw new Error('方案编号无效，请从计算记录重新选择');
        const { record } = await readLibraryRecord(id, { signal: controller.signal, errorMessage: '所选方案无法读取，请从计算记录重新选择' });
        if (record.id !== id || (q.has('saved') ? !['cache', 'legacy_radius'].includes(record.dataset_id) || !record.request : record.dataset_id !== 'strict_area')) throw new Error('记录不兼容当前入口，请在计算记录中按原协议查看');
        if (record.request?.design_head_ids?.length) {
          if (!controller.signal.aborted) window.location.replace(layoutHref({ id }, parseAR(q.get('ar'))));
          return;
        }
        // Historical radius records restore constraints only. Current scores and
        // coordinates still come exclusively from the current-version lookup.
        if (q.has('saved') && !record.compatible) setNotice('已恢复旧记录的区域与半径条件。下方优先读取当前版本的匹配结果，也可手动启动搜索。原记录可单独查阅。');
        setSource(record); setOriginId(id); setOriginKind(q.has('saved') ? 'saved' : 'from');
        if (record.request) {
          const r = record.request; const ordered = r.mode === 'preset' ? inCatalogOrder(r.mask_codes!).join(',') : '';
          // A preset choice of the same masks in another order is the same request (plan 0005, decision K6).
          const known = choicesFor(p, r.region_count).find((c) => r.mode === 'preset' ? c.mode === 'preset' && !!c.maskCodes && inCatalogOrder(c.maskCodes).join(',') === ordered : c.id === r.mode);
          const key = known?.id ?? (r.mode === 'preset' ? ordered : r.mode);
          setRegions(r.region_count); setRadius(r.radius_mm); setChoiceId(key);
          setAllocationMode(r.allocation_mode === 'adaptive' && r.region_count > 1 ? 'adaptive' : 'balanced');
          setObjectiveMode(r.objective_mode ?? 'min');
          setElectrodeCount(r.electrode_count ?? 64);
          setSpacingFields(fieldsForSpacing(requestSpacingMm(r)));
          setSeed(requestSeedIndex(r));
          setHead(parseHeadParam(r.head_id ?? null) ?? '');
          setCustomSlots(r.mask_codes ? [...r.mask_codes] : []);
          setNoiseModelId(presetIdFor(r.noise_model));
          setDataPrior((normalizeDataPrior(r.data_prior) as DataPrior | undefined) ?? null);
          if (!known) setExtraChoice({ id: key, label: inCatalogOrder(r.mask_codes ?? []).map((m) => MASKS[m] ?? m).join(' + '), mode: r.mode, maskCodes: r.mask_codes && inCatalogOrder(r.mask_codes) });
        } else { setEditing(false); setRegions(record.region_count); setElectrodeCount(64); }
      }
      if (q.get('draft') === '1') {
        const r = Number(q.get('r')), a = Number(q.get('radius')), mode = q.get('mode');
        if (!REGION_COUNTS.includes(r) || !Number.isInteger(a) || a < 15 || a > 80 || a % 5 || !['whole_surface', 'low_hair', 'preset', 'choose'].includes(mode || '')) throw new Error('草稿参数无效');
        const masks = q.has('masks') ? q.get('masks')!.split(',') : [];
        if (mode === 'preset' && (masks.length !== r || masks.some((m) => !(m in MASKS)))) throw new Error('草稿位置组合无效');
        if (mode === 'choose' && (masks.length > r || masks.some((m) => m && !(m in MASKS)))) throw new Error('草稿区域部位无效');
        const alloc = q.get('allocation') ?? 'balanced';
        if (!['balanced', 'adaptive'].includes(alloc) || (alloc === 'adaptive' && r === 1)) throw new Error('草稿配额模式无效');
        const obj = q.get('objective') ?? 'min';
        if (obj !== 'min' && obj !== 'composite' && obj !== 'field') throw new Error('草稿优化目标无效');
        const ec = q.has('electrodes') ? Number(q.get('electrodes')) : 64;
        if (!Number.isInteger(ec) || !ELECTRODE_COUNTS.includes(ec) || ec < minElectrodesFor(r, alloc as 'balanced' | 'adaptive')) throw new Error('草稿电极总数无效');
        const sp = parseSpacingParam(q.get('spacing'));
        if (sp === null) throw new Error('草稿最小电极间距无效');
        setRegions(r); setRadius(a); setChoiceId(mode === 'choose' ? '' : mode === 'preset' ? masks.join(',') : mode!);
        setAllocationMode(alloc as 'balanced' | 'adaptive');
        setObjectiveMode(obj);
        setElectrodeCount(ec);
        setSpacingFields(fieldsForSpacing(sp));
        // An integer 0 to 9; anything else is ignored.
        setSeed(parseSeedParam(q.get('seed')));
        const headParam = parseHeadParam(q.get('head'));
        if (headParam === null) throw new Error('草稿头模无效');
        setHead(headParam);
        setCustomSlots(mode === 'preset' || mode === 'choose' ? masks : []);
        if (mode === 'preset') setExtraChoice({ id: masks.join(','), label: masks.map((m) => MASKS[m]).join(' + '), mode, maskCodes: masks });
        const noise = q.get('noise') ?? 'iid';
        if (!SEARCH_NOISE_PRESETS.some((preset) => preset.id === noise)) throw new Error('草稿噪声模型无效');
        setNoiseModelId(noise);
        if (q.has('prior')) {
          try { setDataPrior(parseDataPriorParam(q.get('prior')!)); } catch { throw new Error('草稿数据先验无效'); }
        }
        setEditing(true); setDraft(true);
      }
      setReady(true);
    };
    void load().catch((e) => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, []);
  const choices = useMemo(() => {
    const items = choicesFor(protocol, regions);
    if (extraChoice && extraChoice.maskCodes?.length === regions && !items.some((c) => c.id === extraChoice.id)) items.push(extraChoice);
    return items;
  }, [protocol, regions, extraChoice]);
  const choice = choices.find((c) => c.id === choiceId);
  const spacingChoice = useMemo(() => spacingFromFields(spacingFields), [spacingFields]);
  // An invalid diameter or gap (a sum above 12 mm) has no spacing, and so no request: nothing runs until it is corrected.
  const spacing = spacingChoice.ok ? spacingChoice.spacing : null;
  // Data priors apply to Ernie only (decision K12): a head with a data prior has no request, so nothing runs.
  const headPriorRefused = !!head && !!dataPrior;
  const request = useMemo<ComputeRequest | null>(() => {
    if (!choice || spacing === null || headPriorRefused) return null;
    const noise_model = searchNoise(noiseModelId);
    // A data prior carries its own noise and replaces the noise model.
    // The service keys and computes the masks in catalog order; the result's region indices follow it.
    return { region_count: regions, radius_mm: radius, mode: choice.mode, ...(choice.mode === 'preset' && choice.maskCodes ? { mask_codes: inCatalogOrder(choice.maskCodes) } : {}),
      ...(noise_model && !dataPrior ? { noise_model } : {}), ...(dataPrior ? { data_prior: dataPrior } : {}),
      ...(allocationMode === 'adaptive' && regions > 1 ? { allocation_mode: 'adaptive' as const } : {}),
      ...(objectiveMode !== 'min' ? { objective_mode: objectiveMode } : {}),
      ...(electrodeCount !== 64 ? { electrode_count: electrodeCount as ComputeRequest['electrode_count'] } : {}),
      // Last, and only when not 4 mm, seed 0 or Ernie, so a request at the defaults keeps its bytes (plan 0005 slices 9, 12, 15).
      ...spacingField(spacing), ...seedField(seed), ...headField(head) };
  }, [choice, regions, radius, noiseModelId, dataPrior, allocationMode, objectiveMode, electrodeCount, spacing, seed, head, headPriorRefused]);
  const result = editing && request && computed && requestKey(computed.request) === requestKey(request) ? computed : null;
  const currentStatus = request && status && requestKey(status.request) === requestKey(request) ? status : null;
  const layout = editing ? result?.layout : source?.layout;
  const count = editing ? regions : source?.region_count ?? regions;
  const geometry = editing ? result?.geometry : source?.geometry;
  const metrics = editing ? result?.metrics : source?.metrics;
  const here = useMemo(() => {
    const q = new URLSearchParams(routeParams);
    for (const key of ['saved', 'from', 'draft', 'r', 'radius', 'mode', 'masks', 'noise', 'prior', 'allocation', 'objective', 'electrodes', 'spacing', 'seed', 'head', 'sweep', 'layoutRecord', 'layoutState', 'layoutChannels', 'layoutRegions']) q.delete(key);
    q.set('ar', String(ar));
    if (originId) q.set(originKind, originId);
    if (draft) {
      q.set('draft', '1'); q.set('r', String(regions)); q.set('radius', String(radius)); q.set('mode', choice?.mode ?? 'choose');
      if (choice?.maskCodes) q.set('masks', choice.maskCodes.join(','));
      else if (!choice && customSlots.some(Boolean)) q.set('masks', customSlots.join(','));
      if (noiseModelId !== 'iid') q.set('noise', noiseModelId);
      if (dataPrior) q.set('prior', dataPriorParam(dataPrior));
      if (allocationMode === 'adaptive' && regions > 1) q.set('allocation', 'adaptive');
      if (objectiveMode !== 'min') q.set('objective', objectiveMode);
      if (electrodeCount !== 64) q.set('electrodes', String(electrodeCount));
      if (spacing !== null && spacing !== 4) q.set('spacing', String(spacing));
      if (seed) q.set('seed', String(seed));
      if (head) q.set('head', head);
    }
    if (sweepId) q.set('sweep', sweepId);
    return '/design?' + q.toString();
  }, [ar, originId, originKind, draft, regions, radius, choice, customSlots, noiseModelId, dataPrior, allocationMode, objectiveMode, electrodeCount, spacing, seed, head, sweepId, routeParams]);
  useEffect(() => { if (ready) window.history.replaceState(null, '', here); }, [ready, here]);
  const changeRegions = (n: number) => {
    if (n === regions) return;
    const nextAlloc = n === 1 ? 'balanced' : allocationMode;
    setDraft(true); setRegions(n);
    if (n === 1) setAllocationMode('balanced');
    setElectrodeCount((prev) => coerceElectrodeCount(prev, n, nextAlloc));
    setCustomSlots([]);
    if (choice?.mode === 'preset' && choice.maskCodes?.length !== n) { setChoiceId(''); setNotice('区域数量已改变，请重新选择各区域的部位。'); }
  };
  const selectChoice = (c: Choice) => {
    setChoiceId(c.id); setCustomSlots(c.maskCodes ? [...c.maskCodes] : []); setDraft(true); setNotice('');
  };
  const selectSlot = (index: number, value: string) => {
    const slots = Array.from({ length: regions }, (_, i) => i === index ? value : customSlots[i] ?? '');
    const selected = choiceFromSlots(slots, regions, MASKS);
    setCustomSlots(slots); setExtraChoice(selected); setChoiceId(selected?.id ?? ''); setDraft(true);
    setNotice(selected ? '' : `已选${slots.filter(Boolean).length}/${regions}个区域的部位。请补全每个区域后开始计算。`);
  };
  const selectNoiseModel = (id: string) => {
    if (!SEARCH_NOISE_PRESETS.some((preset) => preset.id === id)) return;
    setNoiseModelId(id); setDraft(true);
  };
  const selectDataPrior = (value: DataPrior | null, from = '') => {
    setDataPrior(value); setDataPriorSource(value ? from : ''); setDraft(true);
  };
  const selectAllocationMode = (mode: 'balanced' | 'adaptive') => {
    if (regions === 1 && mode === 'adaptive') return;
    setAllocationMode(mode);
    setElectrodeCount((prev) => coerceElectrodeCount(prev, regions, mode));
    setDraft(true);
  };
  const selectObjectiveMode = (mode: ObjectiveMode) => {
    setObjectiveMode(mode); setDraft(true);
  };
  const selectSpacingFields = (fields: SpacingFields) => {
    setSpacingFields({ diameter: fields.diameter, gap: fields.gap }); setDraft(true);
  };
  const selectSeed = (value: number) => {
    if (!(SEED_INDICES as readonly number[]).includes(value)) return;
    setSeed(value); setDraft(true);
  };
  const selectHead = (value: string) => {
    const next = parseHeadParam(value);
    if (next === null) return;
    setHead(next); setDraft(true);
  };
  const selectElectrodeCount = (total: number) => {
    if (!ELECTRODE_COUNTS.includes(total) || total < minElectrodesFor(regions, allocationMode)) return;
    setElectrodeCount(total); setDraft(true);
  };
  const startRadius = () => {
    if (!source) return;
    setRegions(source.region_count); setChoiceId(source.mode.includes('whole') ? 'whole_surface' : 'low_hair'); setRadius(35); setAllocationMode('balanced'); setObjectiveMode('min'); setElectrodeCount(64); setNoiseModelId('iid'); setDataPrior(null); setDataPriorSource('');
    setSpacingFields(DEFAULT_SPACING_FIELDS); setSeed(0); setHead('');
    setCustomSlots([]);
    setEditing(true); setDraft(true);
    setNotice('已新建每区半径约束方案：仅保留区域数和允许位置域，半径初始值为35 mm。区域中心、电极点位和场景效用指标将按新配置重新计算。');
  };
  const pendingText = currentStatus?.status === 'no_layout' ? '本次搜索未找到完整布局。可扩大半径、减少电极总数或调整位置范围后再次计算。' :
    currentStatus && ['failed', 'timeout', 'cancelled'].includes(currentStatus.status) ? currentStatus.message :
    currentStatus && ['queued', 'running', 'cancelling'].includes(currentStatus.status) ? '当前方案正在计算，完成后显示布局与指标。' :
    !choice ? '请先选择与区域数量兼容的位置组合。' : spacing === null ? '请先修正电极直径与边缘间隙。' : undefined;
  const comparison = comparisonLink(source, ar);
  // Signal simulation and the electrode editor keep independent noise and the area prior; both take layouts of 8 to
  // 64 electrodes (plan 0005 slices 7 and 8).
  const shown = editing ? request : source?.request;
  const correlatedNoise = Boolean(shown?.noise_model || shown?.data_prior);
  // A layout searched on another head scores on that head; the editor and signal simulation evaluate on Ernie (slice 15).
  const headSearch = Boolean(shown?.head_id);
  // A search the run's time limit cut (batch 3) is shown but not saved: no page of the result library opens it.
  const savedId = layout ? editing ? currentStatus?.status === 'completed' && !jobDeadlineReached(currentStatus) ? currentStatus.key : null : source?.id ?? null : null;
  const receptionId = correlatedNoise || headSearch ? null : savedId;
  const editorId = correlatedNoise || headSearch ? null : savedId;
  // A search submitted with a scenario preset is labelled with it (plan 0005, slice 2), so its record is named by
  // the scenario; the label is workspace metadata outside the key. Once per record and page.
  const labelled = useRef(new Set<string>());
  const presetKey = currentStatus?.key, submittedPrior = request?.data_prior;
  useEffect(() => {
    if (!presetKey || labelled.current.has(presetKey) || !exactScenarioPreset(submittedPrior, dataPriorSource)) return;
    labelled.current.add(presetKey);
    // Best effort: a service without labels (the frozen Node host) refuses, and the title falls back to the prior.
    void saveRecordLabel(presetKey, { preset_id: dataPriorSource }).catch(() => undefined);
  }, [presetKey, submittedPrior, dataPriorSource]);
  return { error, ready, ar, comparison, here, sweepId, selectSweep, savedId, receptionId, editorId, correlatedNoise, headSearch, head, selectHead, headPriorRefused, result, count, source, notice, editing, radius, regions, electrodeCount, selectElectrodeCount, spacingFields, spacingChoice, spacing, selectSpacingFields, seed, selectSeed, allocationMode, selectAllocationMode, objectiveMode, selectObjectiveMode, choices, choice, customSlots, selectChoice, selectSlot, changeRegions, startRadius, setRadius, noiseModelId, selectNoiseModel, dataPrior, dataPriorSource, selectDataPrior, setDraft, setAR, request, originId, setComputed, setStatus, metrics, layout, geometry, pendingText, currentStatus };
}
