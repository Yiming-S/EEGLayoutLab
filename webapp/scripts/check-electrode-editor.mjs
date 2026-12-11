import test from 'node:test';
import assert from 'node:assert/strict';
import { initialSlots, draftError, editHistory, slotKey, editorLink } from '../lib/electrode-editor.ts';
import { translateText } from '../lib/i18n/core.ts';
import catalog from '../lib/i18n/editor-catalog.json' with { type: 'json' };

const parent = 'a'.repeat(64);
const xyz = Array.from({length:64},(_,i)=>[i*5,0,0]);
const labels = Array.from({length:64},(_,i)=>Number(i>=32));
const domain = { parent:{id:parent,region_count:2,layout:{regionIndices:labels}},original_indices:Array.from({length:64},(_,i)=>i),
  regions:[0,1].map(r=>({bank_indices:Array.from({length:32},(_,i)=>i+r*32),xyz_mm:xyz.slice(r*32,r*32+32)})) };
void test('deactivation preserves all stable identities and undo/redo restores exact state',()=>{
  const initial=initialSlots(domain), changed=initial.map((s,i)=>({...s,enabled:i>=8}));
  let h=editHistory({past:[],present:initial,future:[]},changed);
  assert.equal(h.present.filter(s=>s.enabled).length,56);assert.equal(draftError(h.present,domain),null);
  h=editHistory(h,'undo');assert.equal(slotKey(h.present),slotKey(initial));
  h=editHistory(h,'redo');assert.equal(slotKey(h.present),slotKey(changed));
  assert.equal(initial.filter(s=>s.enabled).length,64);
});
void test('whole-region deletion updates allocation without redistributing remaining slots',()=>{
  const s=initialSlots(domain).map((v,i)=>({...v,enabled:i>=32}));assert.equal(draftError(s,domain),null);
  assert.equal(s.filter(v=>v.enabled).length,32);assert.equal(s[32].bank_index,32);
});
void test('geometry rejects cross-region movement and restore collisions',()=>{
  const s=initialSlots(domain);s[0].bank_index=40;assert.equal(draftError(s,domain),'region');
  s[0]={bank_index:1,enabled:false};assert.equal(draftError(s,domain),null);
  s[0].enabled=true;assert.equal(draftError(s,domain),'spacing');
  assert.equal(draftError(null,domain),'count');
});
void test('editor dictionary and new navigation render in English',()=>{
  for(const entry of Object.values(catalog)){assert.ok(entry.en);assert.doesNotMatch(entry.en,/[\u3400-\u9fff]/);assert.doesNotMatch(translateText(entry.source,'en'),/[\u3400-\u9fff]/);}
  assert.equal(translateText('启用电极：63','en'),'Active electrodes: 63');
  assert.equal(editorLink(parent,32),`/electrodes?parent=${parent}&ar=32`);
});

