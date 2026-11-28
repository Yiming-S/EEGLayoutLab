import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { assertScratchRoot, CHECKOUT, checkedRuntime, scriptServer, sharedRootReason } from './helpers/service-session.mjs';

const runtime = { schema: 'eeglayoutlab-runtime/1', port: 4411, token: 't', pid: 1 };

void test('runtime.json gives the root when it names one, and only a non-empty string', () => {
  assert.deepEqual(checkedRuntime(runtime, 'r.json'), { port: 4411, token: 't' });
  assert.deepEqual(checkedRuntime({ ...runtime, root: '/w/copy' }, 'r.json'), { port: 4411, token: 't', root: '/w/copy' });
  for (const root of ['', 3, null]) assert.throws(() => checkedRuntime({ ...runtime, root }, 'r.json'), /r\.json is not/);
});

void test('the checkout and installed roots are shared; a copy is not', (t) => {
  const scratch = mkdtempSync(join(tmpdir(), 'eeg-session-'));
  t.after(() => rmSync(scratch, { recursive: true, force: true }));
  symlinkSync(CHECKOUT, join(scratch, 'link'));
  mkdirSync(join(scratch, 'prefix/share/eeglayoutlab/root'), { recursive: true });
  assert.equal(sharedRootReason(CHECKOUT), 'it is this checkout');
  assert.equal(sharedRootReason(join(scratch, 'link')), 'it is this checkout');
  assert.equal(sharedRootReason(join(CHECKOUT, 'webapp/..')), 'it is this checkout');
  assert.equal(sharedRootReason(join(scratch, 'prefix/share/eeglayoutlab/root')), 'it is an installed root');
  assert.equal(sharedRootReason(join(scratch, 'prefix/share/eeglayoutlab/root-copy')), null);
  assert.equal(sharedRootReason(join(CHECKOUT, 'artifacts/qa-copy')), null);
});

void test('a computing check is refused on a shared or unknown root unless --shared-root is given', () => {
  const argv = ['node', 'check.mjs'];
  assert.throws(() => assertScratchRoot(CHECKOUT, { argv }), /writes records into .*results\/v2, and it is this checkout\..*--shared-root/s);
  assert.throws(() => assertScratchRoot(undefined, { argv }), /root of the server is unknown/);
  assert.doesNotThrow(() => assertScratchRoot(join(CHECKOUT, 'artifacts/qa-copy'), { argv }));
  assert.doesNotThrow(() => assertScratchRoot(CHECKOUT, { argv: [...argv, '--native', '--shared-root'] }));
  assert.doesNotThrow(() => assertScratchRoot(undefined, { argv: [...argv, '--shared-root'] }));
});

void test('scriptServer refuses before signing in when the runtime names a shared root', async (t) => {
  const scratch = mkdtempSync(join(tmpdir(), 'eeg-session-'));
  const saved = { ...process.env };
  t.after(() => {
    for (const key of ['EEG_SERVICE_RUNTIME', 'EEG_SERVICE_TOKEN', 'EEG_TEST_URL', 'EEG_REPOSITORY_ROOT']) {
      if (saved[key] === undefined) delete process.env[key]; else process.env[key] = saved[key];
    }
    rmSync(scratch, { recursive: true, force: true });
  });
  const path = join(scratch, 'runtime.json');
  // Port 9 (discard) is never signed in to: the refusal comes first.
  writeFileSync(path, JSON.stringify({ ...runtime, port: 9, root: CHECKOUT }));
  delete process.env.EEG_SERVICE_TOKEN; delete process.env.EEG_TEST_URL; delete process.env.EEG_REPOSITORY_ROOT;
  process.env.EEG_SERVICE_RUNTIME = path;
  await assert.rejects(scriptServer({ computes: true }), /it is this checkout/);
  delete process.env.EEG_SERVICE_RUNTIME;
  process.env.EEG_TEST_URL = 'http://127.0.0.1:9';
  await assert.rejects(scriptServer({ computes: true }), /it is this checkout/);
  assert.deepEqual(await scriptServer(), { base: 'http://127.0.0.1:9', service: null });
  process.env.EEG_REPOSITORY_ROOT = join(scratch, 'copy');
  assert.deepEqual(await scriptServer({ computes: true }), { base: 'http://127.0.0.1:9', service: null });
});
