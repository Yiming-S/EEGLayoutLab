'use client';
import { useState, type Dispatch, type SetStateAction } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useLanguage } from '@/components/language-provider';
import biosemi from '@/lib/biosemi64-reference.json';
import type { SourceResult } from '@/lib/source-reception';
import type { fieldFrames } from '@/lib/source-field';
import { candidateChannelCount, namedChannelLabel } from '@/lib/reception-channels';
import type { receiverTraces, layoutPresentation } from './result-view-model';
import { DeferredHeadViewer } from './deferred-head-viewer';

const TOOLTIP_STYLE = {
  backgroundColor: 'var(--popover)',
  borderColor: 'var(--border)',
  color: 'var(--popover-foreground)',
  borderRadius: '0.5rem',
};

type Props = {
  result: SourceResult;
  channels: number[];
  setChannels: Dispatch<SetStateAction<number[]>>;
  targetChannel: number;
  setTargetChannel: (channel: number) => void;
  sourceIndex: number;
  setSourceIndex: (index: number) => void;
  sourceRegions: (string | null)[];
  time: number;
  traces: ReturnType<typeof receiverTraces>;
  amplitude: number;
  fields: ReturnType<typeof fieldFrames>;
  layouts: ReturnType<typeof layoutPresentation>;
  /** The candidate channels' names for a layout of 8 to 63 electrodes (`receptionChannelNames`); none for 64. */
  channelNames: string[] | null;
};

export function ReceiverComparison({
  result,
  channels,
  setChannels,
  targetChannel,
  setTargetChannel,
  sourceIndex,
  setSourceIndex,
  sourceRegions,
  time,
  traces,
  amplitude,
  fields,
  layouts,
  channelNames,
}: Props) {
  const { tx, locale } = useLanguage();
  const [showHead, setShowHead] = useState([true, true]);
  const times = result.waveforms.time_s;
  // The candidate's own channels: 64, or the 8 to 63 of a K layout (plan 0005 slice 8), named as its layout page names them.
  const count = candidateChannelCount(result);
  const names = count < 64 ? channelNames : null;
  const {
    counts,
    allocation,
    baselineAllocation,
    baselineLayout,
    candidateLayout,
  } = layouts;
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      {tx(
        (['baseline', 'candidate'] as const).map((side, i) => (
          <section className="lab-panel min-w-0" key={side}>
            <h2 className="text-lg font-semibold">
              {tx(i === 0 ? '标准全头64 · 接收' : `自定义${count} · 接收`)}
            </h2>
            <label className="mt-3 lab-label">
              {tx('查看电极')}
              <select
                className="lab-select"
                value={channels[i]}
                onChange={(e) =>
                  setChannels((old) =>
                    old.map((c, j) => (j === i ? Number(e.target.value) : c)),
                  )
                }
              >
                {tx(
                  Array.from({ length: i === 0 ? 64 : count }, (_, c) => (
                    <option key={c} value={c}>
                      {i === 1 && names
                        ? namedChannelLabel(names[c], result.layout.regionIndices[c], locale)
                        : tx(
                            i === 0
                              ? biosemi.channels[c].name
                              : `电极${c + 1} · 区域${result.layout.regionIndices[c] + 1}`,
                          )}
                    </option>
                  )),
                )}
              </select>
            </label>
            <p className="mt-2 text-sm text-muted-foreground">
              {tx('MRI坐标：')}
              {tx(
                (i === 0 ? result.layout.referenceXyzMm : result.layout.xyzMm)[
                  channels[i]
                ]
                  .map((v) => v.toFixed(1))
                  .join(', '),
              )}
              {tx(' ')}
              mm
            </p>
            <div className="mt-3 h-60">
              <ResponsiveContainer width="100%" height={240}>
                <LineChart data={traces[i]} syncId="source-receivers">
                  <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="time"
                    type="number"
                    domain={['dataMin', 'dataMax']}
                    tick={{ fontSize: 12 }}
                  />
                  <YAxis
                    domain={[-amplitude, amplitude]}
                    width={65}
                    tick={{ fontSize: 12 }}
                    tickFormatter={(v) => tx(Number(v).toPrecision(3))}
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <ReferenceLine x={times[time]} stroke="#a16716" />
                  <Line
                    dataKey="mixed"
                    name={tx('混合接收 μV')}
                    stroke="#718096"
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    dataKey="brain"
                    name={tx('脑贡献 μV')}
                    stroke="#128a80"
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    dataKey="artifact"
                    name={tx('模拟心眼伪迹 μV')}
                    stroke="#c04768"
                    dot={false}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <p className="text-sm">
              <span className="text-primary">{tx('脑贡献')}</span> ·{tx(' ')}
              <span className="text-[#c04768]">{tx('模拟心眼伪迹')}</span> ·
              {tx(' ')}
              <span className="text-ink-soft">
                {tx('混合接收（含电极噪声）')}
              </span>
            </p>
            <p className="mt-2 text-sm text-muted-foreground">
              {tx('两侧共享微伏刻度。电极位置不同，波形不要求逐点相同。')}
            </p>
            <details
              className="mt-4"
              open={showHead[i]}
              onToggle={(e) => {
                const open = e.currentTarget.open;
                setShowHead((old) =>
                  old[i] === open
                    ? old
                    : old.map((v, j) => (j === i ? open : v)),
                );
              }}
            >
              <summary className="cursor-pointer text-sm font-medium">
                {tx('三维电位与源位置 · ')}
                {tx(times[time].toFixed(2))} s
              </summary>
              {tx(
                showHead[i] && (
                  <div className="mt-3">
                    <DeferredHeadViewer
                      regionCount={i === 0 || fields.target ? 1 : counts}
                      allocation={
                        i === 0 || fields.target
                          ? baselineAllocation
                          : allocation
                      }
                      domainMode="whole_surface"
                      radiusCm={3.5}
                      recordedLayout={
                        i === 0 || fields.target
                          ? baselineLayout
                          : candidateLayout
                      }
                      electrodeNames={
                        i === 1 && !fields.target ? (names ?? undefined) : undefined
                      }
                      sourceXyzMm={result.source.xyz_mm}
                      sourceNormals={result.source.normals_mri}
                      sourceRegions={sourceRegions}
                      selectedSource={sourceIndex}
                      onSourceSelect={setSourceIndex}
                      electrodeValues={fields.sides[i].map((row) => row[time])}
                      potentialLimit={fields.limit}
                      selectedElectrode={
                        fields.target ? targetChannel : channels[i]
                      }
                      onElectrodeSelect={(c) =>
                        fields.target
                          ? setTargetChannel(c)
                          : setChannels((old) =>
                              old.map((v, j) => (j === i ? c : v)),
                            )
                      }
                    />
                  </div>
                ),
              )}
              <p className="mt-2 text-sm text-muted-foreground">
                {tx(
                  'S编号标记为实际源点，颜色与所属源区域一致；选中源的曲线使用同色。',
                )}
                {fields.target || i === 0 || !names
                  ? tx(
                      fields.target
                        ? `标准目标 ${biosemi.channels[targetChannel].name}`
                        : `接收电极 ${channels[i] + 1}`,
                    )
                  : `${locale === 'en' ? 'Receiving electrode' : '接收电极'} ${names[channels[i]]}`}
                {locale === 'en' ? ': ' : '：'}
                {tx(
                  fields.sides[i][fields.target ? targetChannel : channels[i]][
                    time
                  ].toPrecision(4),
                )}{' '}
                {locale === 'en' ? 'μV.' : 'μV。'}
              </p>
            </details>
          </section>
        )),
      )}
    </div>
  );
}
