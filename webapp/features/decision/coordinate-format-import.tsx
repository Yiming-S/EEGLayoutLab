'use client';
import { useId, useState } from 'react';
import { ExtensionOptions } from '@/components/extension-options';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { FilePicker } from '@/components/ui/file-picker';
import { readWithFormat } from '@/client/coordinate-formats';
import { declaredText } from '@/lib/extension-records';
import { validateDesign, type ElectrodeDesign } from '@/lib/design-decision';
import {
  FORMAT_FILE_BYTES, FORMAT_FILES_LIMIT, attempts, formatChoice, formatLabel, formatOptions, inputProblem, isolatedFormatLabel, offeredFormat,
  suggestedFormats, type FormatInputFile, type FormatOffer,
} from '@/lib/coordinate-plugins';
import type { OptionInput } from '@/lib/plugin-conditions';

/** Shown while the format plugins could not be listed and a reader is chosen. */
export const FORMATS_UNLISTED = '无法读取格式插件列表；重新读取成功后才能用所选插件读取。';

/**
 * Coordinate files read by a format plugin (plan 0006, slice 10; design 0006, section 4): offered only when the
 * service lists a ready reader; the person chooses the plugin, its options and the files, and reads. A file's suffix
 * only suggests a reader. The service reads the files' exact bytes in the evaluation interpreter and gives a design
 * whose `source_metadata` records the plugin, its options and each file's SHA-256; the page checks it as every import.
 * `begin` starts a load of the import page and answers whether it is still the latest when it ends; a file pick read
 * after a later pick is dropped. A read that fails calls `onImportError`, which keeps the current design.
 */
export function CoordinateFormatImport({ formats, regionCount, begin, onImported, onImportError, onReload }: {
  formats: FormatOffer;
  /** Balanced regions for points without their own (the page's choice), or 0. */
  regionCount: number;
  begin: () => () => boolean;
  onImported: (design: ElectrodeDesign) => void;
  onImportError: (message: string) => void;
  onReload?: () => void;
}) {
  const { tx, locale } = useLanguage();
  const id = useId();
  const [readerName, setReaderName] = useState('');
  const [inputs, setInputs] = useState<Record<string, OptionInput>>({});
  const [files, setFiles] = useState<FormatInputFile[]>([]);
  const [fileProblem, setFileProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [beginPick] = useState(attempts);
  if (!formats.readers.length && !readerName) return null;
  const reader = offeredFormat(formats.readers, readerName);
  const options = reader ? formatOptions(reader, inputs) : null;
  const names = files.map((file) => file.name);
  const suggested = readerName ? [] : suggestedFormats(formats.readers, names);
  const unmatched = reader && files.length > 0 && !suggestedFormats([reader], names).length;
  const ready = !!reader && !!options?.ok && files.length > 0 && !fileProblem && !busy;
  const choose = (name: string) => { setReaderName(name); setInputs({}); };

  const pick = async (picked: File[]) => {
    if (!picked.length) return;
    const latest = beginPick();
    setFiles([]);
    if (picked.length > FORMAT_FILES_LIMIT) { setFileProblem(`格式插件一次读取1–${FORMAT_FILES_LIMIT}个文件。`); return; }
    const large = picked.find((file) => file.size > FORMAT_FILE_BYTES);
    if (large) { setFileProblem(`${large.name}超过${FORMAT_FILE_BYTES / 1024} KB。`); return; }
    const read = await Promise.all(picked.map(async (file) => ({ name: file.name, bytes: new Uint8Array(await file.arrayBuffer()) })));
    if (!latest()) return;
    setFileProblem(inputProblem(read));
    setFiles(read);
  };
  const run = async () => {
    if (!reader || !options?.ok) return;
    const current = begin();
    setBusy(true);
    try {
      const design = validateDesign(await readWithFormat(reader.name, options.options, files, regionCount || undefined));
      if (current()) onImported(design);
    } catch (caught) {
      if (current()) onImportError(caught instanceof Error ? caught.message : '格式插件读取失败');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="lab-subpanel space-y-2.5" data-format-import>
      <label className="lab-label">
        {tx('用格式插件导入')}
        <select className="lab-select mt-2" value={readerName} disabled={busy} onChange={(event) => choose(event.target.value)}>
          <option value="">{tx('选择格式插件')}</option>
          {formats.readers.map((format) => <option key={format.name} value={format.name}>{formatChoice(format, locale)}</option>)}
          {readerName && !reader && <option value={readerName} disabled>{readerName}</option>}
        </select>
      </label>
      {readerName && !reader && (
        <div className="flex flex-wrap items-center gap-2 text-xs leading-5 text-muted-foreground" data-formats-unlisted>
          <output>{tx(formats.status === 'failed' ? FORMATS_UNLISTED : formats.status === 'loading' ? '正在读取格式插件列表…' : '所选格式插件当前不可用；请重新选择。')}</output>
          {formats.status === 'failed' && onReload && <Button type="button" size="xs" variant="outline" onClick={onReload}>{tx('重新读取插件列表')}</Button>}
        </div>
      )}
      {reader && declaredText(reader.description, locale) && (
        <p id={`${id}-description`} className="whitespace-pre-line text-xs leading-5 text-muted-foreground [overflow-wrap:anywhere]">
          <bdi>{declaredText(reader.description, locale)}</bdi>
        </p>
      )}
      {reader && (
        <ExtensionOptions name={reader.name} labelledBy={`${id}-reader`} options={reader.declaration.options} values={inputs} disabled={busy}
          onChange={(option, value) => setInputs((before) => ({ ...before, [option]: value }))} />
      )}
      <span id={`${id}-reader`} className="sr-only">{reader ? formatLabel(reader, locale) : ''}</span>
      <label className="lab-label">
        {tx('格式插件读取的文件')}
        <FilePicker multiple showName={false} disabled={busy} onChange={(event) => {
          const picked = Array.from(event.target.files ?? []);
          event.target.value = '';
          void pick(picked);
        }} />
      </label>
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground" aria-label={tx('已选择的文件')}>
          {files.map((file) => <li key={file.name} className="min-w-0 [overflow-wrap:anywhere]"><bdi>{file.name}</bdi></li>)}
        </ul>
      )}
      {fileProblem && <p role="alert" className="text-xs text-danger">{tx(fileProblem)}</p>}
      {suggested.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs leading-5 text-muted-foreground" data-format-suggestion>
          <span>{tx('按文件后缀，可用以下格式插件读取：')}</span>
          {suggested.map((format) => (
            <Button key={format.name} type="button" size="xs" variant="outline" onClick={() => choose(format.name)}>
              {formatChoice(format, locale)}
            </Button>
          ))}
        </div>
      )}
      {reader && unmatched && <p className="text-xs leading-5 text-muted-foreground">{tx(`${isolatedFormatLabel(reader, locale)}未声明这些文件的后缀；仍按所选插件读取。`)}</p>}
      <Button type="button" size="sm" variant="outline" disabled={!ready} onClick={() => void run()}>
        {tx(busy ? '正在用格式插件读取…' : '用所选格式插件读取')}
      </Button>
      <p className="text-xs leading-5 text-muted-foreground">
        {tx('格式插件是本机安装并启用的Python插件，在评价用的解释器中读取文件。文件后缀只用于建议，读取前须明确选择插件。一次最多16个文件，每个不超过64 KB，须为UTF-8文本。读出的坐标换算为毫米；头坐标按NAS、LPA、RPA基准点对齐后拟合到Ernie头皮并投影。插件名、选项和每个文件的SHA-256记录在坐标来源中，不进入计算键。')}
      </p>
      <p className="text-xs leading-5 text-muted-foreground">
        {tx('格式插件读出的坐标若不带分区，按上方CSV/JSON卡片中“没有region列时的区域数”的选择均衡分区；未选择区域数时读取会被拒绝。')}
      </p>
    </div>
  );
}
