import test from 'node:test';
import assert from 'node:assert/strict';
import { brotliDecompressSync, gunzipSync } from 'node:zlib';
import { mkdtemp, mkdir, readFile, writeFile, rm, symlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { precompressAssets, precompressModels } from './precompress-models.mjs';


void test('build variants preserve binary models and replace stale sidecars on rebuild', async t => {
  const root = await mkdtemp(join(tmpdir(), 'eeg-model-compression-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const directory = join(root, 'ernie'); await mkdir(directory);
  const path = join(directory, 'model.bin'), bytes = Buffer.alloc(32768);
  for (let i = 0; i < bytes.length; i++) bytes[i] = i % 251;
  await writeFile(path, bytes); await writeFile(join(directory, 'index.json'), '{"version":1}');
  const outputs = await precompressModels(root);
  assert.equal(outputs.length, 2); assert.deepEqual(await readFile(path), bytes);
  assert.deepEqual(brotliDecompressSync(await readFile(`${path}.br`)), bytes);
  assert.deepEqual(gunzipSync(await readFile(`${path}.gz`)), bytes);
  const changed = Buffer.from(bytes); changed[17] ^= 255;
  await writeFile(path, changed); await precompressModels(root);
  assert.deepEqual(brotliDecompressSync(await readFile(`${path}.br`)), changed);
  assert.deepEqual(gunzipSync(await readFile(`${path}.gz`)), changed);
  assert.equal(await readFile(join(directory, 'index.json'), 'utf8'), '{"version":1}');
  await symlink(path, join(directory, 'alias.bin'));
  await assert.rejects(() => precompressModels(root), /symlink/);
});

void test('client build text assets get sidecars; fonts and model binaries are left to their own rules', async t => {
  const root = await mkdtemp(join(tmpdir(), 'eeg-asset-compression-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  await mkdir(join(root, '_next/static'), { recursive: true }); await mkdir(join(root, 'models/ernie'), { recursive: true });
  const script = Buffer.from('export const value = ' + JSON.stringify('x'.repeat(4096)) + ';\n');
  await writeFile(join(root, '_next/static/app.js'), script);
  await writeFile(join(root, '_next/static/font.woff2'), Buffer.alloc(4096, 7));
  await writeFile(join(root, 'models/ernie/index.json'), JSON.stringify({ rows: 'y'.repeat(4096) }));
  const outputs = await precompressAssets(root);
  assert.deepEqual(outputs.map(entry => entry.file.slice(root.length)).sort((a, b) => a.localeCompare(b)), ['/_next/static/app.js', '/_next/static/app.js']);
  assert.deepEqual(brotliDecompressSync(await readFile(join(root, '_next/static/app.js.br'))), script);
  assert.deepEqual(gunzipSync(await readFile(join(root, '_next/static/app.js.gz'))), script);
  await assert.rejects(readFile(join(root, '_next/static/font.woff2.br')), { code: 'ENOENT' });
  await assert.rejects(readFile(join(root, 'models/ernie/index.json.br')), { code: 'ENOENT' });
});
