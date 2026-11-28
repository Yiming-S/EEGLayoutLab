'use client';
import { useState } from 'react';
import { Pencil } from 'lucide-react';
import { useLanguage } from '@/components/language-provider';
import { RuntimeMessage } from '@/components/runtime-message';
import { Button } from '@/components/ui/button';
import { RECORD_NAME_UNITS, saveRecordLabel } from '@/client/record-labels';
import type { RecordLabel, SavedSummary } from '@/lib/local-library';

/** Names a saved record (plan 0005, slice 2). The name is workspace metadata: no key, layout or score changes. */
export function RecordNameEditor({ record, onSaved }: { record: SavedSummary; onSaved: (label: RecordLabel | null) => void }) {
  const { tx } = useLanguage();
  const [editing, setEditing] = useState(false), [value, setValue] = useState('');
  const [saving, setSaving] = useState(false), [error, setError] = useState('');
  const current = record.record_label?.name ?? '';
  const save = async (name: string | null) => {
    setSaving(true); setError('');
    try { onSaved(await saveRecordLabel(record.id, { name })); setEditing(false); }
    catch (reason) { setError(reason instanceof Error ? reason.message : '记录名称未保存'); }
    finally { setSaving(false); }
  };
  if (!editing) return <button type="button" className="lab-link-pill inline-flex items-center gap-1"
    onClick={() => { setValue(current); setError(''); setEditing(true); }}>
    <Pencil aria-hidden className="size-3.5" />{tx(current ? '重命名' : '命名此布局')}
  </button>;
  return <form className="flex max-w-2xl flex-wrap items-center gap-2" onSubmit={(event) => { event.preventDefault(); void save(value.trim() || null); }}>
    <input type="text" className="lab-select min-w-[16rem] flex-1" aria-label={tx('布局名称')} value={value} maxLength={RECORD_NAME_UNITS}
      placeholder={tx('例如：枕部 SSVEP 8 导')} onChange={(event) => setValue(event.target.value)} />
    <Button type="submit" size="sm" disabled={saving}>{tx('保存名称')}</Button>
    {current && <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => void save(null)}>{tx('清除名称')}</Button>}
    <Button type="button" size="sm" variant="ghost" disabled={saving} onClick={() => setEditing(false)}>{tx('取消')}</Button>
    <p className="w-full text-xs text-muted-foreground">{tx('名称只保存在此工作区，不改变布局、分数或缓存。')}</p>
    {error && <p role="alert" className="w-full text-xs text-danger"><RuntimeMessage message={error} /></p>}
  </form>;
}
