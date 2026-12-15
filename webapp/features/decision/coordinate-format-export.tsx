'use client';
import { useEffect, useId, useRef, useState } from 'react';
import { ExtensionOptions } from '@/components/extension-options';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { exportWithFormat } from '@/client/coordinate-formats';
import { declaredText } from '@/lib/extension-records';
import type { ElectrodeDesign } from '@/lib/design-decision';
import {
  attempts, formatChoice, formatLabel, formatOptions, offeredFormat, writeOutcome, writeView, type FormatOffer, type WriteState, type WrittenFile,
} from '@/lib/coordinate-plugins';
import type { OptionInput } from '@/lib/plugin-conditions';
import { FORMATS_UNLISTED } from './coordinate-format-import';

/**
 * The layout written by a format plugin (plan 0006, slice 10; design 0006, sections 4 and 8): offered only when the
 * service lists a ready writer, chosen explicitly. The service runs the writer in the evaluation interpreter and
 * checks its files' names; the page checks them again (`writerFiles`) and offers each file for download under its
 * name, as the plugin wrote it. The files are of the design they were written from, and are no longer shown once the
 * design, the writer or its options change. While a write runs, nothing else is written and the writer and its options
 * cannot change; a write that ends after the layout changed is dropped (`writeView`, `writeOutcome`).
 */
export function CoordinateFormatExport({ design, formats, onReload, save }: {
  design: ElectrodeDesign;
  formats: FormatOffer;
  onReload?: () => void;
  /** Offers one file for download. */
  save: (file: WrittenFile) => void;
}) {
  const { tx, locale } = useLanguage();
  const id = useId();
  const [writerName, setWriterName] = useState('');
  const [inputs, setInputs] = useState<Record<string, OptionInput>>({});
  const [written, setWritten] = useState<WriteState | null>(null);
  const [beginWrite] = useState(attempts);
  const offered = formats.writers.length > 0 || !!writerName;
  const writer = offeredFormat(formats.writers, writerName);
  const options = writer ? formatOptions(writer, inputs) : null;
  const key = offered ? JSON.stringify([writerName, options?.ok ? options.options : null, design]) : '';
  const latestKey = useRef(key);
  useEffect(() => { latestKey.current = key; }, [key]);
  if (!offered) return null;
  const { busy, shown: current } = writeView(written, key);
  const choose = (name: string) => { setWriterName(name); setInputs({}); };
  const run = async () => {
    if (!writer || !options?.ok || busy) return;
    const latest = beginWrite();
    setWritten({ key, busy: true });
    let outcome: WriteState;
    try { outcome = { key, files: await exportWithFormat(writer.name, options.options, design) }; }
    catch (caught) { outcome = { key, error: caught instanceof Error ? caught.message : '格式插件导出失败' }; }
    if (latest()) setWritten(writeOutcome(outcome, latestKey.current));
  };

  return (
    <div className="mt-4 space-y-2.5" data-format-export>
      <label className="block text-xs text-muted-foreground">
        {tx('用格式插件导出')}
        <select className="lab-select mt-1" value={writerName} disabled={busy} onChange={(event) => choose(event.target.value)}>
          <option value="">{tx('选择格式插件')}</option>
          {formats.writers.map((format) => <option key={format.name} value={format.name}>{formatChoice(format, locale)}</option>)}
          {writerName && !writer && <option value={writerName} disabled>{writerName}</option>}
        </select>
      </label>
      {writerName && !writer && (
        <div className="flex flex-wrap items-center gap-2 text-xs leading-5 text-muted-foreground" data-formats-unlisted>
          <output>{tx(formats.status === 'failed' ? FORMATS_UNLISTED : formats.status === 'loading' ? '正在读取格式插件列表…' : '所选格式插件当前不可用；请重新选择。')}</output>
          {formats.status === 'failed' && onReload && <Button type="button" size="xs" variant="outline" onClick={onReload}>{tx('重新读取插件列表')}</Button>}
        </div>
      )}
      {writer && declaredText(writer.description, locale) && (
        <p className="whitespace-pre-line text-xs leading-5 text-muted-foreground [overflow-wrap:anywhere]"><bdi>{declaredText(writer.description, locale)}</bdi></p>
      )}
      <span id={`${id}-writer`} className="sr-only">{writer ? formatLabel(writer, locale) : ''}</span>
      {writer && (
        <ExtensionOptions name={writer.name} labelledBy={`${id}-writer`} options={writer.declaration.options} values={inputs} disabled={busy}
          onChange={(option, value) => setInputs((before) => ({ ...before, [option]: value }))} />
      )}
      {current?.files
        ? <div className="flex flex-wrap gap-2">{current.files.map((file) => (
          <Button key={file.name} variant="outline" size="sm" onClick={() => save(file)}>{tx('下载')} <bdi>{file.name}</bdi></Button>
        ))}</div>
        : <Button variant="outline" size="sm" disabled={!writer || !options?.ok || busy} onClick={() => void run()}>
          {tx(busy ? '正在用格式插件写出…' : '用所选格式插件写出文件')}
        </Button>}
      {current?.error && <p role="alert" className="text-sm text-danger">{tx(current.error)}</p>}
      <p className="text-xs text-muted-foreground">
        {tx('格式插件把当前布局写成它的文件格式。文件名经服务和本页检查（不含目录、不以点开头、不含“..”，至多16个文件，每个不超过64 KB）后才可下载；文件内容按插件写出的原样保存。')}
      </p>
    </div>
  );
}
