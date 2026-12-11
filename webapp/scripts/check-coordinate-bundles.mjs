import test from 'node:test';
import assert from 'node:assert/strict';
import { translateText } from '../lib/i18n/core.ts';
import catalog from '../lib/i18n/exports-catalog.json' with { type: 'json' };


void test('coordinate history labels have complete English and Chinese translations', () => {
  for (const key of Object.keys(catalog).filter(key => key.startsWith('exports_coordinate_'))) {
    const entry = catalog[key];
    assert.equal(translateText(entry.source, 'en'), entry.en);
    assert.equal(translateText(entry.source, 'zh-CN'), entry.source);
    assert.doesNotMatch(entry.en, /[\u3400-\u9fff]/);
  }
});

