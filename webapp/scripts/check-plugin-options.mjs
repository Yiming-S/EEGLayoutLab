/**
 * lib/plugin-options.ts gives every expectation of contracts/fixtures/plugin-options.json, the corpus the Python
 * canonicalizer writes (src/eeglayoutlab/adapters/extensions/options.py, plan 0006 slice 2): each declaration's
 * canonical text or reason code and place, and each option input's canonical text or refusal. Its limits, capability
 * bounds, reason codes and interface version are the corpus's.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  CALIBRATIONS, CAPABILITY_BOUNDS, DECLARATION_REASONS, DIRECTIONS, LANGUAGES, OPTION_REASONS, OPTION_TYPES,
  PLUGIN_API_VERSION, PLUGIN_GROUPS, PLUGIN_OPTION_LIMITS, canonicalOptions, checkDeclaration, checkOptionValue,
} from '../lib/plugin-options.ts';

const corpus = JSON.parse(readFileSync(resolve(import.meta.dirname, '../../contracts/fixtures/plugin-options.json'), 'utf8'));
/** A case's input: the JSON value, or the JSON text of `<member>_json` for numbers a value cannot keep. */
const input = (entry, member) => (Object.hasOwn(entry, `${member}_json`) ? JSON.parse(entry[`${member}_json`]) : entry[member]);
const outcome = result => (result.ok ? { canonical: result.declaration?.text ?? result.text } : { refused: result.code, at: result.at });

const declared = new Map();
for (const entry of corpus.declarations) {
  const result = checkDeclaration(entry.group, entry.name, input(entry, 'declaration'));
  if (result.ok) declared.set(entry.case, result.declaration);
}

void test('the limits, capability bounds, reason codes and interface version are those the corpus was written with', () => {
  assert.equal(corpus.version, 'eeglayoutlab-plugin-options/1');
  assert.equal(PLUGIN_API_VERSION, corpus.api_version);
  assert.deepEqual(PLUGIN_OPTION_LIMITS, corpus.limits);
  assert.deepEqual(JSON.parse(JSON.stringify(CAPABILITY_BOUNDS)), corpus.bounds);
  assert.deepEqual([...DECLARATION_REASONS], corpus.reasons.declaration);
  assert.deepEqual([...OPTION_REASONS], corpus.reasons.options);
});

void test('each declaration gives its expectation', () => {
  assert.ok(corpus.declarations.length > 150);
  for (const entry of corpus.declarations) {
    assert.deepEqual(outcome(checkDeclaration(entry.group, entry.name, input(entry, 'declaration'))), entry.expect, entry.case);
  }
});

void test('each option input gives its expectation', () => {
  assert.ok(corpus.options.length > 80);
  for (const entry of corpus.options) {
    const declaration = declared.get(entry.plugin);
    assert.ok(declaration, `${entry.case}: ${entry.plugin} is an accepted declaration`);
    assert.deepEqual(outcome(canonicalOptions(declaration, input(entry, 'options'))), entry.expect, entry.case);
  }
});

void test('every reason code has a case, but the size of a declaration and the methods of a class', () => {
  const refused = new Set([...corpus.declarations, ...corpus.options].map(entry => entry.expect.refused));
  assert.deepEqual(DECLARATION_REASONS.filter(code => !refused.has(code)), ['method', 'size']);
  assert.deepEqual(OPTION_REASONS.filter(code => !refused.has(code)), []);
});

/** Whether `value` and every object and array within it are frozen. */
function deeplyFrozen(value) {
  if (typeof value !== 'object' || value === null) return true;
  return Object.isFrozen(value) && Object.values(value).every(deeplyFrozen);
}

void test('the exported tables, declarations and their option specs are frozen all the way down', () => {
  const tables = { PLUGIN_GROUPS, OPTION_TYPES, CALIBRATIONS, DIRECTIONS, LANGUAGES, PLUGIN_OPTION_LIMITS,
    CAPABILITY_BOUNDS, DECLARATION_REASONS, OPTION_REASONS };
  for (const [name, table] of Object.entries(tables)) assert.ok(deeplyFrozen(table), name);
  assert.throws(() => { PLUGIN_OPTION_LIMITS.decimals[1] = 13; }, TypeError);
  assert.throws(() => { CAPABILITY_BOUNDS.metrics.electrodes.maximum = 128; }, TypeError);
  assert.throws(() => { CAPABILITY_BOUNDS.noise_models.heads.push('personal'); }, TypeError);
  assert.throws(() => { DECLARATION_REASONS.push('other'); }, TypeError);
  assert.equal(PLUGIN_OPTION_LIMITS.decimals[1], 12);
  for (const [name, declaration] of declared) assert.ok(deeplyFrozen(declaration), name);
  // A string option's labels of its values, in code-unit order; `__proto__` is a key of its own, not a prototype.
  const mode = declared.get('enum-labels').options.find(spec => spec.name === 'mode');
  assert.deepEqual(Object.keys(mode.enumLabels), ['chord', 'geodesic']);
  assert.equal(mode.enumLabels.geodesic['zh-CN'], '沿头皮');
  const [named] = declared.get('enum-labels-prototype-names').options;
  assert.deepEqual(Object.keys(named.enumLabels), ['__proto__', 'constructor', 'toString', '😀', '￿']);
  assert.equal(Object.getPrototypeOf(named.enumLabels), Object.prototype);
  assert.deepEqual(named.enumLabels.__proto__, { en: 'Value 4' });
});

/** The document of tests/plugins/test_declarations.py's declaration over the size limit: 16 string options of 32
 * values of 64 units, about 35,000 units of canonical text. */
function oversized(units) {
  const properties = {};
  for (let index = 0; index < 16; index++) {
    const values = Array.from({ length: 32 }, (_, value) => `${String(value).padStart(2, '0')}${'x'.repeat(units - 2)}`);
    properties[`option_${String(index).padStart(2, '0')}`] = { type: 'string', enum: values, default: values[0], 'x-label': { en: 'Option' } };
  }
  return {
    api: '>=1.0.0,<2.0.0', label: { en: 'Large' }, description: { en: 'Large.' },
    option_schema: { type: 'object', additionalProperties: false, properties }, capabilities: {}, calibration: 'marginal',
  };
}

void test('a declaration whose canonical text is over the limit is refused as such, one just under it is not', () => {
  assert.deepEqual(checkDeclaration('noise_models', 'example.large', oversized(64)), { ok: false, code: 'size', at: '' });
  const under = checkDeclaration('noise_models', 'example.large', oversized(56));
  assert.ok(under.ok && under.declaration.text.length <= PLUGIN_OPTION_LIMITS.declaration_units);
  assert.ok(under.declaration.text.length > PLUGIN_OPTION_LIMITS.declaration_units - 500);
});

void test('canonical options and declarations are frozen, and checks never throw', () => {
  const declaration = declared.get('noise-exponential');
  const result = canonicalOptions(declaration, { rho: 0.25 });
  assert.ok(result.ok && Object.isFrozen(result.options) && Object.isFrozen(declaration) && Object.isFrozen(declaration.options));
  assert.ok(Object.isFrozen(declaration.document) && Object.isFrozen(declaration.options[0]));
  assert.throws(() => { result.options.rho = 0.5; }, TypeError);
  assert.equal(result.options.rho, 0.25);
  // A value, one option at a time, as a form checks a field.
  const [length] = declaration.options;
  assert.deepEqual(checkOptionValue(length, 40), { ok: true, value: 40 });
  assert.deepEqual(checkOptionValue(length, 40.05), { ok: false, code: 'decimals', at: 'length_mm' });
  assert.deepEqual(checkOptionValue(length, Number.NaN), { ok: false, code: 'not_finite', at: 'length_mm' });
  assert.deepEqual(canonicalOptions(declaration, { rho: Number.NaN }), { ok: false, code: 'not_finite', at: 'rho' });
  assert.deepEqual(canonicalOptions(declaration, { rho: 1n }), { ok: false, code: 'type', at: 'rho' });
  for (const odd of [undefined, Symbol('x'), () => 1, new Map(), Object.create(null)]) {
    assert.doesNotThrow(() => checkDeclaration('noise_models', 'example.odd', odd));
    assert.doesNotThrow(() => canonicalOptions(declaration, odd));
  }
  // An input object with no prototype is read by its own keys, as any other.
  const bare = Object.assign(Object.create(null), { rho: 0.75 });
  assert.equal(canonicalOptions(declaration, bare).text, '{"length_mm":20,"rho":0.75}');
});
