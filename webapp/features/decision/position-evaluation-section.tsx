'use client';

/* oxlint-disable next/no-html-link-for-pages -- preserve established vinext navigation */
import { lazy, Suspense, useId, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import {
  conductivityScenarioLabel,
  dataPriorLabel,
  noiseModelLabel,
  NOISE_MODEL_PRESETS,
} from '../../contracts/scientific-options.mjs';
import { NumberDraftInput } from '@/components/number-draft-input';
import { RuntimeMessage } from '@/components/runtime-message';
import { SpacingControl } from '@/components/spacing-control';
import { Button } from '@/components/ui/button';
import { useLanguage } from '@/components/language-provider';
import { ExtensionRecordPanel } from '@/components/extension-record-panel';
import { EvaluationConditions } from '@/features/conditions/evaluation-conditions';
import { SaveToProject } from '@/features/projects/project-context';
import { CoordinateStudyLink } from '@/features/robustness/coordinate-study-link';
import type { ConductivityScenarioId, PerturbationRadius } from '@/lib/api-types';
import {
  decisionCriteriaSummary,
  decisionHref,
  designCSV,
  isConductivityScenario,
  isPerturbationRadius,
  minimumDistance,
  mm,
  pct,
  PERTURBATION_RADII,
  positionEvaluationJSON,
  type DecisionThresholds,
  type DesignJob,
  type DesignResult,
  type ElectrodeDesign,
  type qualification,
} from '@/lib/design-decision';
import { standard2Levels } from '@/lib/design-robustness';
import { recordPluginNoiseLabel } from '@/lib/extension-records';
import {
  choosesPlugins, pluginBlockMessage, resultExtensionRecord, type PluginChoice, type PluginOffer, type PluginRequest,
} from '@/lib/plugin-conditions';
import { layoutHref } from '@/lib/layout-page';
import type { ComputedLayout, DataPrior } from '@/lib/local-compute';
import { isLegacyRecord, type SavedRecord } from '@/lib/local-library';
import { isNondefaultSpacingMm, spacingLabel, type SpacingChoice, type SpacingFields, type SpacingMm } from '@/lib/spacing';
import { CoordinateFileExports } from './coordinate-file-exports';
import { CoordinateImportFields } from './coordinate-import-fields';
import { importFailures, type FormatOffer } from '@/lib/coordinate-plugins';
import { CoordinateReviewPanel } from './coordinate-review-panel';
import { downloadTextFile } from './decision-download';
import { designNames, electrodeNameCheck, isPartialDesign } from './electrode-names';
import { evaluationPresentation } from './evaluation-presentation';
import { LayoutFigureExport } from './layout-figure-export';
import { OffsetTrialCoordinates } from './offset-trial-coordinates';
import { RobustnessPanel } from './robustness-panel';

// The comparison page's per-trial table, which robustness studies show too (plan 0005 slice 6).
export { OffsetTrialCoordinates };

const Head = lazy(() =>
  import('@/components/cluster-head-viewer').then((m) => ({
    default: m.ClusterHeadViewer,
  })),
);

/** What session robustness means for a design of 8 to 63 points: protocol standard/2 with its own removal counts. */
function standard2Note(count: number) {
  const [first, second] = standard2Levels(count);
  return `${count}个电极的布局按稳健性协议standard/2评价：逐个移除每个电极，并随机移除${first.removed}个和${second.removed}个电极（标准64在同一随机流中另行抽样，移除相同比例：${first.reference_removed}个和${second.reference_removed}个）；电极噪声不均与重新佩戴同64电极布局。`;
}

export function PositionEvaluationSection({
  mode,
  ids,
  shown,
  thresholds,
  testTarget,
  setTestTarget,
  selectedTargetRecord,
  draftNotice,
  importError,
  setImported,
  setImportError,
  design,
  radius,
  setRadius,
  seed,
  setSeed,
  noiseModelId,
  setNoiseModelId,
  scenarioId,
  setScenarioId,
  robustness,
  setRobustness,
  dataPrior,
  dataPriorSource,
  setDataPrior,
  action,
  showEvaluated,
  setShowEvaluated,
  here,
  coordinateNames,
  job,
  computeError,
  requestIdentity,
  jobIdentity,
  result,
  resultQualification,
  computing,
  connection,
  reconnect,
  runEvaluation,
  cancel,
  preview,
  savedEvaluation,
  simulationReady,
  spacingFields,
  setSpacingFields,
  spacingChoice,
  spacing = 4,
  spacingProblem = '',
  offer,
  plugins,
  setPlugins,
  pluginSubmission,
  reloadOffer,
  formats,
}: {
  mode: 'compare' | 'coordinates';
  ids: string[];
  shown: SavedRecord[];
  thresholds: DecisionThresholds;
  testTarget: string;
  setTestTarget: (target: string) => void;
  selectedTargetRecord?: SavedRecord;
  draftNotice: string;
  importError: string;
  setImported: (design: ElectrodeDesign | null) => void;
  setImportError: (message: string) => void;
  design: ElectrodeDesign | null;
  radius: PerturbationRadius;
  setRadius: (radius: PerturbationRadius) => void;
  seed: number;
  setSeed: (seed: number) => void;
  noiseModelId: string;
  setNoiseModelId: (id: string) => void;
  scenarioId: ConductivityScenarioId | '';
  setScenarioId: (id: ConductivityScenarioId | '') => void;
  robustness: boolean;
  setRobustness: (enabled: boolean) => void;
  dataPrior: DataPrior | null;
  dataPriorSource: string;
  setDataPrior: (prior: DataPrior | null, source?: string) => void;
  action: 'evaluate' | 'perturb';
  showEvaluated: boolean;
  setShowEvaluated: (show: boolean) => void;
  here: string;
  /** The electrode-name annotation the coordinate-page link carries for record A (8 to 63 electrodes only). */
  coordinateNames?: string;
  job: DesignJob | null;
  computeError: string;
  requestIdentity: string;
  jobIdentity: string;
  result: DesignResult | null;
  resultQualification: ReturnType<typeof qualification> | null;
  computing: boolean;
  connection?: string;
  reconnect?: () => void;
  runEvaluation: (action: 'evaluate' | 'perturb') => void;
  cancel: () => void;
  preview: ComputedLayout | undefined;
  savedEvaluation: boolean;
  simulationReady: boolean;
  /** The typed electrode diameter and edge gap of imported coordinates (plan 0005 slice 9). */
  spacingFields?: SpacingFields;
  setSpacingFields?: (fields: SpacingFields) => void;
  spacingChoice?: SpacingChoice;
  /** The minimum spacing the evaluation checks; null while the typed fields are invalid. */
  spacing?: SpacingMm | null;
  /** Why the coordinates cannot be evaluated at that spacing, if they cannot. */
  spacingProblem?: string;
  /** The plugins `GET /api/extensions` offers, the ones chosen, and whether they let the evaluation run (plan 0006,
   * slice 9). Without them the form offers no plugin. */
  offer?: PluginOffer;
  plugins?: PluginChoice;
  setPlugins?: (choice: PluginChoice) => void;
  pluginSubmission?: PluginRequest;
  /** Reads the plugins again after they could not be listed. */
  reloadOffer?: () => void;
  /** The coordinate-format plugins the import and the exports offer (plan 0006, slice 10). Without them neither
   * offers one. */
  formats?: FormatOffer;
}) {
  const { tx, locale } = useLanguage();
  const presentation = result ? evaluationPresentation(job, result) : null;
  // Plan 0005 slices 4 to 6: a design of 8 to 63 points is evaluated, offset-tested, robustness-evaluated (standard/2)
  // and studied with names the user may edit first on the coordinate page.
  const partial = isPartialDesign(design);
  const namesEditable = mode === 'coordinates' && partial;
  const names = design ? designNames(design) : [];
  // An edit that breaks a naming rule stays here, unsubmitted, until it is corrected; valid names go into the design.
  const namesBase = design ? JSON.stringify([design.xyz_mm, design.region_indices, names]) : '';
  const [nameDraft, setNameDraft] = useState<{ base: string; values: string[]; message: string; invalid: Set<number> } | null>(null);
  // False while the seed field shows text that is no seed: neither run starts on the last seed meanwhile.
  const [seedValid, setSeedValid] = useState(true);
  const pendingNames = nameDraft?.base === namesBase && namesEditable ? nameDraft : null;
  // Plan 0005 slice 9: imported coordinates take a typed spacing, a saved layout its own; nothing runs while the
  // typed fields are invalid or the points are closer than the spacing.
  const spacingInput = mode === 'coordinates' && testTarget === 'import' && spacingFields && setSpacingFields && spacingChoice;
  const spacingBlocked = spacing === null || !!spacingProblem;
  // Plan 0006, slice 9: the plugins chosen go with "评价当前坐标" only, as the form allows; while they cannot, the button
  // says why, and the offset test (which takes no plugin) waits until they are taken away.
  const managesPlugins = !!(offer && plugins && setPlugins);
  const pluginsChosen = managesPlugins && choosesPlugins(plugins);
  const pluginBlock = managesPlugins && design && pluginSubmission ? pluginBlockMessage(pluginSubmission, offer!, locale) : '';
  // The disabled buttons name their reasons (the paragraphs below them).
  const reasonId = useId(), pluginBlockId = `${reasonId}-plugin-block`, pluginPerturbId = `${reasonId}-plugin-perturb`;
  // A result of `design-evaluation/3` describes its plugins itself; its noise plugin is labelled from it.
  const resultPlugins = result ? resultExtensionRecord(result) : null;
  const resultPluginNoise = resultPlugins ? recordPluginNoiseLabel(resultPlugins, locale) : undefined;
  // Plan 0006, slice 10 (its review, B2): a built-in import that fails clears the design, as before; a format
  // plugin's read that fails keeps it and only shows its message.
  const failures = importFailures(() => setImported(null), setImportError);
  const renameElectrode = (index: number, value: string) => {
    if (!design) return;
    const values = (pendingNames?.values ?? names).map((name, i) => (i === index ? value : name));
    const check = electrodeNameCheck(design, values);
    if (check.message) setNameDraft({ base: namesBase, values, ...check });
    else {
      setNameDraft(null);
      setImported({ ...design, electrode_names: values });
      setTestTarget('import');
    }
  };

  return (
    <section className="lab-panel">
      <h2 className="text-lg font-semibold">
        {tx(mode === 'coordinates' ? '坐标文件与评价条件' : '位置偏移测试')}
      </h2>
      <p className="mt-1.5 text-sm leading-6 text-muted-foreground">
        {tx(
          mode === 'coordinates'
            ? '导入Ernie原生毫米坐标系中的8–64点设计。已在前向库中的点直接使用原FEM结果；新位置执行新的FEM计算。其他头模的数字化坐标须先配准。'
            : '固定所选布局，检查网格位置偏移前后的重建表现；外部坐标在布局设计的坐标导入中评价。',
        )}
      </p>
      <div className="mt-4 grid grid-cols-1 items-start gap-5 lg:grid-cols-2">
        <div className="space-y-3.5">
          {mode === 'compare' && (
            <label className="lab-label">
              {tx('测试对象')}
              <select
                className="lab-select mt-2"
                value={testTarget}
                onChange={(e) => setTestTarget(e.target.value)}
              >
                <option value="a">{tx('方案A')}</option>
                <option value="b">{tx('方案B')}</option>
              </select>
            </label>
          )}
          {mode === 'compare' && selectedTargetRecord && !design && (
            <p className="rounded-xl border border-border/75 bg-muted/35 px-3.5 py-2.5 text-xs leading-5 text-muted-foreground">
              {tx(isLegacyRecord(selectedTargetRecord)
                ? '当前所选方案是 0.3 及更早版本保存的记录；上方已完成并排性能与空间对比。它按原记录比较，本页不对它重新评价或做网格偏移。'
                : '当前所选方案是64导跨区自适应配额或不满足坐标设计规则的布局；上方已完成并排性能与空间对比。本页的跨条件重新评价与网格偏移适用于8–63导布局和均衡分配的64导布局。',
              )}
            </p>
          )}
          {mode === 'coordinates' ? (
            <CoordinateImportFields
              draftNotice={draftNotice}
              importError={importError}
              templateSourceRecord={shown[0]}
              onImported={(parsed) => {
                setImported(parsed);
                setImportError('');
                setTestTarget('import');
              }}
              onImportError={failures.builtin}
              onFormatImportError={failures.plugin}
              formats={formats}
              onReloadFormats={reloadOffer}
            />
          ) : (
            <a
              className="lab-link-pill text-sm"
              href={decisionHref([ids[0] ?? ''], thresholds).replace('/decision?', '/coordinates?') + (coordinateNames ? '&annotation_a=' + coordinateNames : '')}
            >
              {tx('导入外部电极坐标 →')}
            </a>
          )}
          {tx(
            design && (
              <p className="rounded-xl border border-primary/25 bg-primary/[0.04] px-3.5 py-2 font-mono text-xs font-medium text-foreground tabular-nums">
                {tx(`已载入${design.xyz_mm.length}点 · `)}
                {tx(new Set(design.region_indices).size)}
                {tx('区 · 最小直线点距 ')}
                {tx(minimumDistance(design).toFixed(2))} mm
                {isNondefaultSpacingMm(spacing) && <span data-evaluation-spacing> · {tx(spacingLabel(spacing))}</span>}
              </p>
            ),
          )}
          {!spacingInput && isNondefaultSpacingMm(spacing) && (
            <p className="text-xs leading-5 text-muted-foreground" data-layout-spacing>
              {tx(`按所选布局的最小电极间距${spacing} mm检查点距。`)}
            </p>
          )}
          {spacingProblem && (
            <p role="alert" className="text-sm text-danger" data-spacing-problem>
              <RuntimeMessage message={spacingProblem} />
            </p>
          )}
          <div className="lab-subpanel grid grid-cols-2 gap-3">
            {spacingInput && (
              <SpacingControl className="col-span-2" fields={spacingFields} choice={spacingChoice} onChange={setSpacingFields} disabled={computing} />
            )}
            {mode === 'compare' && (
              <label className="lab-label">
                {tx('网格偏移上限')}
                <select
                  className="lab-select mt-2"
                  value={radius}
                  onChange={(e) => {
                    const value = Number(e.target.value);
                    if (isPerturbationRadius(value)) setRadius(value);
                  }}
                >
                  {tx(
                    PERTURBATION_RADII.map((r) => (
                      <option key={r} value={r}>
                        {tx(r)} mm
                      </option>
                    )),
                  )}
                </select>
              </label>
            )}
            {/* One condition form for both buttons: the offset test ignores the scenario and robustness. */}
            <EvaluationConditions className="col-span-2" action="evaluate" disabled={computing}
              offer={managesPlugins ? offer : undefined} electrodes={design ? design.xyz_mm.length : null} onReloadOffer={reloadOffer}
              values={{
                noiseModelId,
                scenarioId,
                // Session robustness for every design: standard/1 at 64 points, standard/2 for 8 to 63 (plan 0005 slice 6).
                robustness,
                ...(mode === 'coordinates' ? { dataPrior, dataPriorSource } : {}),
                // Plugins for "评价当前坐标" (plan 0006, slice 9).
                ...(managesPlugins ? { plugins } : {}),
              }}
              hints={{
                scenario:
                  '只用于“评价当前坐标”。数据由改变颅骨电导率的头模生成，重建与定位仍使用名义模型。',
                robustness:
                  '只用于“评价当前坐标”；名义分数不变，另加约数秒计算。重新佩戴需要预计算头皮节点表。',
                robustnessBlocked:
                  '稳健性只在名义电导率下评价；请先把数据生成头模电导率设为默认。',
              }}
              onChange={(patch) => {
                if (patch.noiseModelId !== undefined) setNoiseModelId(patch.noiseModelId);
                if (
                  patch.scenarioId !== undefined &&
                  (patch.scenarioId === '' || isConductivityScenario(patch.scenarioId))
                )
                  setScenarioId(patch.scenarioId);
                if (patch.robustness !== undefined) setRobustness(patch.robustness);
                if ('dataPrior' in patch)
                  setDataPrior(patch.dataPrior ?? null, patch.dataPriorSource);
                if (patch.plugins && setPlugins) setPlugins(patch.plugins);
              }}
            />
            {partial && design && (
              <p className="col-span-2 text-xs leading-5 text-muted-foreground" data-partial-design-note>
                {tx(standard2Note(design.xyz_mm.length))}
              </p>
            )}
            <label className="lab-label">
              {tx('随机种子')}
              <NumberDraftInput
                className="lab-select mt-2 font-mono tabular-nums"
                min={0}
                max={9999}
                integer
                value={seed}
                onCommit={setSeed}
                onValidityChange={setSeedValid}
              />
            </label>
          </div>
          {mode === 'compare' && (
            <p className="text-xs leading-5 text-muted-foreground">
              {tx(
                '网格测试固定区域标签，对每区施加同方向目标偏移，再匹配邻近候选点。输出实际位移、目标匹配误差和未移动比例；这是离散网格敏感性检查。',
              )}
              {isNondefaultSpacingMm(spacing) && (
                <span data-offset-spacing>{locale === 'en' ? ' ' : ''}{tx(`偏移后的点距按最小间距${spacing} mm检查。`)}</span>
              )}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={!design || computing || !!pendingNames || spacingBlocked || !seedValid || !!pluginBlock}
              aria-describedby={pluginBlock ? pluginBlockId : undefined}
              onClick={() => runEvaluation('evaluate')}
            >
              {tx('评价当前坐标')}
            </Button>
            {mode === 'compare' && (
              <Button
                variant="outline"
                disabled={!design || computing || spacingBlocked || !seedValid || pluginsChosen}
                title={pluginsChosen ? tx('网格偏移不使用插件；请先取消插件噪声模型和插件指标。') : undefined}
                aria-describedby={pluginsChosen ? pluginPerturbId : undefined}
                onClick={() => runEvaluation('perturb')}
              >
                {tx('运行4次网格偏移')}
              </Button>
            )}
            {tx(
              computing && (
                <Button variant="outline" onClick={cancel}>
                  {tx('停止')}
                </Button>
              ),
            )}
          </div>
          {pluginBlock && (
            <p id={pluginBlockId} className="text-xs leading-5 text-danger [overflow-wrap:anywhere]" data-plugin-block>{tx(pluginBlock)}</p>
          )}
          {mode === 'compare' && pluginsChosen && (
            <p id={pluginPerturbId} className="text-xs leading-5 text-muted-foreground" data-plugin-perturb>
              {tx('网格偏移不使用插件；请先取消插件噪声模型和插件指标。')}
            </p>
          )}
          <p className="text-xs text-muted-foreground">
            {tx('每次一项任务，坐标评价使用单线程；结果保存为独立缓存。新位置FEM计算最多运行10分钟。')}
          </p>
          {tx(
            computeError && (
              <p role="alert" className="text-danger text-sm">
                <RuntimeMessage message={computeError} />
              </p>
            ),
          )}
          {connection === 'blocked' && job && reconnect && (
            <Button type="button" size="sm" variant="outline" onClick={reconnect}>
              {tx('重新查询任务')}
            </Button>
          )}
          {tx(
            job && (
              <p aria-live="polite" className="text-sm font-medium text-primary">
                <RuntimeMessage
                  message={job.message}
                  status={job.status}
                  queuePosition={job.queue_position}
                />
                {tx(computing && job.status !== 'queued' ? ` · ${Math.round(job.progress * 100)}%` : '')}
                {tx(job.cached ? ' · 已读取缓存' : '')}
                {tx(jobIdentity !== requestIdentity ? ' · 来自修改前的测试条件' : '')}
              </p>
            ),
          )}
        </div>
        <div>
          {tx(
            result && (
              <label className="mb-3 inline-flex cursor-pointer items-center gap-2 rounded-lg border border-border/75 bg-muted/40 px-3 py-1.5 text-xs font-medium">
                <input
                  type="checkbox"
                  className="accent-primary"
                  checked={showEvaluated}
                  onChange={(e) => setShowEvaluated(e.target.checked)}
                />
                {tx('显示实际评价坐标（取消后显示导入原坐标）')}
              </label>
            ),
          )}
          {tx(
            preview && (
              <Suspense fallback={<p className="lab-panel">{tx('加载三维布局…')}</p>}>
                <Head
                  regionCount={new Set(preview.regionIndices).size}
                  allocation={Array.from(new Set(preview.regionIndices))
                    .sort((a, b) => a - b)
                    .map((r) => preview.regionIndices.filter((v) => v === r).length)}
                  domainMode="whole_surface"
                  radiusCm={3.5}
                  recordedLayout={preview}
                />
              </Suspense>
            ),
          )}
          {design && (
            <details
              className="group/names mt-3 rounded-xl border border-border/75 bg-muted/25 p-3.5"
              data-electrode-names={namesEditable ? 'editable' : 'fixed'}
            >
              <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-medium select-none [&::-webkit-details-marker]:hidden">
                <span>{tx(namesEditable ? '查看并编辑电极名称与区域' : '查看电极名称与区域')}</span>
                <ChevronDown
                  aria-hidden
                  className="size-4 text-muted-foreground transition-transform group-open/names:rotate-180"
                />
              </summary>
              {namesEditable && (
                <p className="mt-2 text-xs leading-5 text-muted-foreground">
                  {tx(
                    '评价前可修改电极名称：名称须互不重复，每个最多128个字符，不含控制字符。文件未给出名称时，使用Ernie头上最近且未被占用的10-05电极帽标签。',
                  )}
                </p>
              )}
              {pendingNames && (
                <p role="alert" className="mt-2 text-xs text-danger">
                  {tx(pendingNames.message)}
                </p>
              )}
              <div className="lab-table-frame mt-3 max-h-64">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border/75 bg-muted/55 font-semibold text-ink-soft">
                      <th className="px-3 py-2">{tx('电极')}</th>
                      <th className="px-2.5 py-2">{tx('区域')}</th>
                      <th className="px-2.5 py-2">X (mm)</th>
                      <th className="px-2.5 py-2">Y (mm)</th>
                      <th className="px-3 py-2">Z (mm)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {design.xyz_mm.map((point, index) => (
                      <tr key={index} className="border-b border-border/60 last:border-0">
                        <td className="px-3 py-1.5 font-medium">
                          {namesEditable ? (
                            <input
                              className="lab-select mt-0 h-7 min-w-28 px-2 text-xs aria-invalid:border-danger"
                              value={pendingNames?.values[index] ?? names[index]}
                              disabled={computing}
                              aria-invalid={pendingNames?.invalid.has(index) || undefined}
                              aria-label={tx(`第${index + 1}个电极的名称`)}
                              onChange={(event) => renameElectrode(index, event.target.value)}
                            />
                          ) : (
                            (design.electrode_names?.[index] ?? `E${index + 1}`)
                          )}
                        </td>
                        <td className="px-2.5 py-1.5 font-mono tabular-nums">
                          {design.region_indices[index]}
                        </td>
                        {point.map((value, axis) => (
                          <td className="px-2.5 py-1.5 font-mono tabular-nums" key={axis}>
                            {value}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
          {design && <CoordinateReviewPanel design={design} record={mode === 'compare' ? selectedTargetRecord : undefined} result={result} />}
          {design && mode === 'coordinates' && <CoordinateStudyLink design={design} spacing={spacing} />}
          {mode === 'coordinates' && design && <CoordinateFileExports design={design} formats={formats} onReloadFormats={reloadOffer} />}
          {mode === 'coordinates' && design && <LayoutFigureExport design={design} />}
        </div>
      </div>
      {tx(
        result && (
          <div className="mt-5 border-t border-border/75 pt-5 space-y-3">
            <div>
              <h3 className="text-base font-semibold">{tx(presentation!.heading)}</h3>
              <p className="mt-1 text-xs text-muted-foreground">
                {tx('原结果来源')} · {tx(presentation!.origin)}
              </p>
              <p className="mt-0.5 text-xs text-muted-foreground [overflow-wrap:anywhere]" data-result-noise>
                {tx('噪声模型')} ·{' '}
                {/* A noise plugin's label comes from the result's own record, already in the page's language: the plugin's
                    text verbatim (isolated), the host's frame translated. */}
                {resultPluginNoise ?? tx(
                  dataPrior
                    ? dataPriorLabel(dataPrior)
                    : noiseModelLabel(
                        NOISE_MODEL_PRESETS.find((preset) => preset.id === noiseModelId)?.value,
                      ),
                )}
                {action === 'evaluate' && scenarioId && (
                  <>
                    {' '}
                    · {tx('数据生成头模电导率')} · {tx(conductivityScenarioLabel(scenarioId))}
                  </>
                )}
                {isNondefaultSpacingMm(spacing) && <span data-result-spacing> · {tx(spacingLabel(spacing))}</span>}
              </p>
            </div>
            <p className="rounded-xl border border-border/75 bg-muted/30 px-3.5 py-2.5 text-sm font-mono tabular-nums">
              {tx('重建保留率 ')}
              {tx(pct(result.nominal?.field_relative))} {tx(' · 幅度保留率')}
              {tx(' ')}
              {tx(pct(result.nominal?.sensitivity_tail))} {tx(' · 相对定位评分')}
              {tx(' ')}
              {tx(pct(result.nominal?.localization_relative))}
              {tx('。坐标最大调整距离')}
              {tx(' ')}
              {tx(mm(result.projection_max_mm))}{locale === 'en' ? '.' : '。'}
            </p>
            {result.robustness && (
              <RobustnessPanel block={result.robustness} names={design?.electrode_names} />
            )}
            {resultPlugins && <ExtensionRecordPanel record={resultPlugins} />}
            {action === 'evaluate' && job?.key && (
              <div className="flex flex-wrap items-center gap-2.5">
                {savedEvaluation && (
                  <>
                    <SaveToProject
                      kind="layout"
                      recordId={job.key}
                      annotationId={job.annotation_id}
                    />
                    <a
                      className="lab-link-pill"
                      href={
                        layoutHref({ id: job.key }, thresholds.field) +
                        (job.annotation_id ? '&annotation_id=' + job.annotation_id : '')
                      }
                    >
                      {tx('打开布局详情')}
                    </a>
                  </>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    design &&
                    downloadTextFile(
                      'eeg-evaluated-coordinates.csv',
                      designCSV({ ...design, xyz_mm: result.evaluated_xyz_mm }),
                      'text/csv;charset=utf-8',
                    )
                  }
                >
                  {tx('导出实际评价坐标')}
                </Button>
              </div>
            )}
            {action === 'evaluate' && job?.key && !simulationReady && (
              <p className="text-xs text-muted-foreground">
                {tx('此评价已按其噪声模型或电导率情景标注保存到结果库；信号仿真只接受默认协议下的布局。')}
              </p>
            )}
            {tx(
              action === 'evaluate' && job?.key && simulationReady && (
                <a
                  className="lab-link-pill text-sm"
                  href={
                    '/reception?record=' +
                    job.key +
                    (job.annotation_id ? '&annotation_id=' + job.annotation_id : '') +
                    '&ar=' +
                    thresholds.field +
                    '&returnTo=' +
                    encodeURIComponent(here)
                  }
                >
                  {tx('用实际评价坐标进行源—接收仿真 →')}
                </a>
              ),
            )}
            <div className="lab-table-frame">
              <table className="w-full min-w-[420px] text-left text-sm">
                <thead>
                  <tr className="border-b border-border/75 bg-muted/55 text-xs font-semibold tracking-wide text-ink-soft">
                    <th className="px-4 py-2.5">{tx('绝对指标')}</th>
                    <th className="px-3 py-2.5">{tx('当前坐标')}</th>
                    <th className="px-4 py-2.5">{tx('标准全头64')}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-b border-border/65">
                    <th className="px-4 py-2.5 font-normal">{tx('重建解释率')}</th>
                    <td className="px-3 font-mono tabular-nums">
                      {tx(pct(result.nominal.field_absolute))}
                    </td>
                    <td className="px-4 font-mono tabular-nums">
                      {tx(pct(result.nominal.reference_field_absolute))}
                    </td>
                  </tr>
                  <tr className="border-b border-border/65">
                    <th className="px-4 py-2.5 font-normal">{tx('定位误差中位数')}</th>
                    <td className="px-3 font-mono tabular-nums">
                      {tx(mm(result.nominal.median_mm))}
                    </td>
                    <td className="px-4 font-mono tabular-nums">
                      {tx(mm(result.nominal.reference_median_mm))}
                    </td>
                  </tr>
                  <tr>
                    <th className="px-4 py-2.5 font-normal">{tx('定位误差P90')}</th>
                    <td className="px-3 font-mono tabular-nums">
                      {tx(mm(result.nominal.p90_mm))}
                    </td>
                    <td className="px-4 font-mono tabular-nums">
                      {tx(mm(result.nominal.reference_p90_mm))}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p className="text-sm">
              <span className="mb-1.5 block text-xs text-muted-foreground">
                {tx(decisionCriteriaSummary(thresholds))}
              </span>
              <span className="font-medium">
                {tx('本次坐标评价：')}
                {(() => {
                  const text = tx(
                    resultQualification?.state === 'pass'
                      ? '均高于启用参考线'
                      : resultQualification?.state === 'missing'
                        ? '所选参考条件数据不完整'
                        : '低于参考线：' + resultQualification?.failed.join('、'),
                  );
                  // English ends with a full stop (translateText lists the metrics with commas).
                  return text + (locale === 'en' ? '.' : '。');
                })()}
              </span>
            </p>
            {tx(
              result.trials?.length > 0 && (
                <>
                  <div className="lab-table-frame">
                    <table className="w-full min-w-[700px] text-left text-sm">
                      <thead>
                        <tr className="border-b border-border/75 bg-muted/55 text-xs font-semibold tracking-wide text-ink-soft">
                          <th className="px-3.5 py-2.5">{tx('偏移试验')}</th>
                          <th className="px-3 py-2.5">{tx('实际位移（平均 / 最大）')}</th>
                          <th className="px-3 py-2.5">{tx('目标匹配误差（最大）')}</th>
                          <th className="px-3 py-2.5">{tx('未移动比例')}</th>
                          <th className="px-3 py-2.5">{tx('重标定后重建')}</th>
                          <th className="px-3 py-2.5">{tx('沿用原重建器')}</th>
                          <th className="px-3.5 py-2.5">{tx('几何状态')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {tx(
                          result.trials.map((t) => (
                            <tr
                              key={t.index}
                              className="border-b border-border/65 last:border-0"
                            >
                              <td className="px-3.5 py-2.5 font-mono tabular-nums">
                                {tx(t.index + 1)}
                              </td>
                              <td className="px-3 py-2.5 font-mono tabular-nums">
                                {tx(mm(t.actual_mean_mm))} / {tx(mm(t.actual_max_mm))}
                              </td>
                              <td className="px-3 py-2.5 font-mono tabular-nums">
                                {tx(mm(t.target_error_max_mm))}
                              </td>
                              <td className="px-3 py-2.5 font-mono tabular-nums">
                                {tx(pct(t.unchanged_fraction))}
                              </td>
                              <td className="px-3 py-2.5 font-mono tabular-nums">
                                {tx(pct(t.field_relative))}
                              </td>
                              <td className="px-3 py-2.5 font-mono tabular-nums">
                                {tx(pct(t.fixed_estimator_field_relative))}
                              </td>
                              <td className="px-3.5 py-2.5 text-xs">
                                {tx(
                                  // The trial's own point count: 64, or the 8 to 63 of a K design (plan 0005 slice 5).
                                  t.status === 'completed' ? `${t.xyz_mm?.length ?? design?.xyz_mm.length ?? 64}点互异，点距通过` : t.message,
                                )}
                              </td>
                            </tr>
                          )),
                        )}
                      </tbody>
                    </table>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {tx(
                      '参照64布局固定；偏移后重新标定与沿用原重建器分别计算。保留原区域标签，未重新验证贴片边界和区域分离。4次试验为检查样本，不表示人群分布。',
                    )}
                  </p>
                  {design && <OffsetTrialCoordinates design={design} trials={result.trials} />}
                </>
              ),
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                downloadTextFile(
                  'eeg-position-evaluation.json',
                  positionEvaluationJSON(result, design),
                  'application/json',
                )
              }
            >
              {tx('导出本次评价与偏移坐标')}
            </Button>
          </div>
        ),
      )}
    </section>
  );
}
