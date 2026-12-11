import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';


void test('stable routes delegate to feature workspaces and have no service imports', async () => {
  for (const name of ['reception', 'electrodes', 'decision']) {
    const route = await readFile(`app/${name}/page.tsx`, 'utf8');
    assert.match(route, new RegExp(`@/features/${name}/${name}-workspace`));
    assert.ok(route.split('\n').length < 10);
    for (const file of await readdir(`features/${name}`)) {
      const source = await readFile(`features/${name}/${file}`, 'utf8');
      assert.doesNotMatch(source, /from ['"][^'"]*(?:\/server\/|node:)/);
    }
  }
});

