/**
 * A plugin's declarations, checked, and the canonical form of its options: the checks of
 * src/eeglayoutlab/adapters/extensions/options.py, the service's, in TypeScript (design 0006, section 4; plan 0006,
 * slice 2). That module's docstring states the rules, the limits and the reason codes; this one gives the same answer
 * for every input, which the corpus contracts/fixtures/plugin-options.json holds (scripts/check-plugin-options.mjs).
 * No page uses it yet.
 *
 * - `checkDeclaration(group, name, document)`: a declaration document (the JSON form of a plugin's declarations, as
 *   the service reads them from its class) checked, or a refusal with a reason code and where (`at`, member names and
 *   list positions joined by dots).
 * - `canonicalOptions(declaration, input)`: the canonical options, every declared option with its default where none
 *   was given, by name in ASCII order, as a frozen object and its canonical JSON (`JSON.stringify`, so `-0` is `0`);
 *   or a refusal. `checkOptionValue(spec, value)` checks one value.
 *
 * Strings are measured and compared in UTF-16 code units, as JavaScript holds them. Nothing here throws on any input.
 * The exported tables are frozen all the way down.
 */

/** `value`, frozen, and every object and array within it. */
function deepFrozen<T>(value: T): T {
  if (typeof value === 'object' && value !== null) {
    for (const item of Object.values(value)) deepFrozen(item);
    Object.freeze(value);
  }
  return value;
}

export const PLUGIN_API_VERSION = '0.1.0';
export const PLUGIN_GROUPS = deepFrozen(['noise_models', 'metrics', 'coordinate_formats'] as const);
export type PluginGroup = (typeof PLUGIN_GROUPS)[number];
export const OPTION_TYPES = deepFrozen(['number', 'integer', 'string', 'boolean'] as const);
export type OptionType = (typeof OPTION_TYPES)[number];
export const CALIBRATIONS = deepFrozen(['marginal', 'contrast_power', 'changes_power'] as const);
export const DIRECTIONS = deepFrozen(['max', 'min', 'none'] as const);
export const LANGUAGES = deepFrozen(['en', 'zh-CN'] as const);

export const PLUGIN_OPTION_LIMITS = deepFrozen({
  api_characters: 128,
  declaration_units: 32768,
  decimals: [0, 12],
  /** The rule of `x-decimals` is exact while |value| * 10**d is at most this, so the bounds keep within it. */
  decimals_range: 2 ** 51,
  description_units: 500,
  enum_text_units: 64,
  enum_values: 32,
  label_units: 80,
  name_characters: 64,
  options: 16,
  outputs: 16,
  suffix_characters: 32,
  suffixes: 16,
  unit_units: 32,
} as const);

/**
 * Where a plugin of each group may be used at most (design 0006, section 1); `capabilities` may only narrow it.
 * `heads: ['ernie']` is the head of a request without `head_id`.
 */
const EVALUATION_BOUNDS = { actions: ['evaluate'], electrodes: { maximum: 64, minimum: 8 }, heads: ['ernie'] } as const;
export const CAPABILITY_BOUNDS = deepFrozen({
  coordinate_formats: {},
  metrics: EVALUATION_BOUNDS,
  noise_models: EVALUATION_BOUNDS,
} as const);

export const DECLARATION_REASONS = deepFrozen([
  'group', 'name', 'declaration', 'method', 'member', 'missing', 'api', 'api_incompatible',
  'language', 'english', 'text', 'text_length',
  'schema', 'options_count', 'option_name', 'option_type', 'keyword', 'bound', 'decimals', 'unit', 'enum',
  'enum_labels', 'default',
  'capabilities', 'capability_widens',
  'calibration', 'outputs', 'output_name', 'output', 'direction', 'suffixes', 'reader_or_writer',
  'size',
] as const);
export type DeclarationReason = (typeof DECLARATION_REASONS)[number];
export const OPTION_REASONS = deepFrozen([
  'options', 'unknown', 'type', 'not_finite', 'not_integer', 'unsafe_integer', 'minimum', 'maximum', 'decimals', 'enum',
] as const);
export type OptionReason = (typeof OPTION_REASONS)[number];

export type OptionValue = boolean | number | string;
export type Texts = Readonly<{ en: string; 'zh-CN'?: string }>;
/** One declared option, checked; `enum` holds canonical values, `enumLabels` a label for each of a string's. */
export type OptionSpec = Readonly<{
  name: string;
  type: OptionType;
  default: OptionValue;
  label: Texts;
  description?: Texts;
  unit?: string;
  minimum?: number;
  maximum?: number;
  decimals?: number;
  enum?: readonly OptionValue[];
  enumLabels?: Readonly<Record<string, Texts>>;
}>;
/** A checked declaration: its options in name order, the normalized document (frozen) and its canonical JSON. */
export type PluginDeclaration = Readonly<{
  group: PluginGroup;
  name: string;
  options: readonly OptionSpec[];
  document: Readonly<Record<string, unknown>>;
  text: string;
}>;
export type CanonicalOptions = Readonly<Record<string, OptionValue>>;
export type Refusal<Reason extends string> = { ok: false; code: Reason; at: string };
export type DeclarationResult = { ok: true; declaration: PluginDeclaration } | Refusal<DeclarationReason>;
export type OptionValueResult = { ok: true; value: OptionValue } | Refusal<OptionReason>;
export type CanonicalOptionsResult = { ok: true; options: CanonicalOptions; text: string } | Refusal<OptionReason>;

const MAX_SAFE_INTEGER = Number.MAX_SAFE_INTEGER;
const LIMITS = PLUGIN_OPTION_LIMITS;
const MEMBERS: Record<PluginGroup, readonly string[]> = {
  noise_models: ['api', 'label', 'description', 'option_schema', 'capabilities', 'calibration'],
  metrics: ['api', 'label', 'description', 'option_schema', 'capabilities', 'outputs'],
  coordinate_formats: ['api', 'label', 'description', 'option_schema', 'capabilities', 'suffixes', 'read', 'write'],
};
const COMMON_KEYWORDS = ['default', 'type', 'x-description', 'x-label'];
const KEYWORDS: Record<OptionType, readonly string[]> = {
  number: [...COMMON_KEYWORDS, 'enum', 'maximum', 'minimum', 'x-decimals', 'x-unit'],
  integer: [...COMMON_KEYWORDS, 'enum', 'maximum', 'minimum', 'x-unit'],
  string: [...COMMON_KEYWORDS, 'enum', 'x-enum-labels'],
  boolean: COMMON_KEYWORDS,
};
const SCHEMA_KEYWORDS = ['type', 'additionalProperties', 'properties'];
const OUTPUT_MEMBERS = ['label', 'unit', 'direction'];
const NAME = /^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$/;
const OPTION_NAME = /^[a-z][a-z0-9_]*$/;
const SUFFIX = /^[._-][a-z0-9]+(?:[._-][a-z0-9]+)*$/;
const API = /^[ 0-9.,<>=]+$/;
const CLAUSE = /^\s*(>=|<=|==|>|<)\s*([0-9.]+)\s*$/;
const VERSION = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/;

type Path = readonly (string | number)[];
type JsonObject = Record<string, unknown>;

class Refused extends Error {
  code: string;
  at: string;
  constructor(code: string, path: Path) {
    super(code);
    this.code = code;
    this.at = path.join('.');
  }
}

/** A refused value of an option, before the caller says where. */
class ValueRefused extends Error {
  code: OptionReason;
  constructor(code: OptionReason) {
    super(code);
    this.code = code;
  }
}

const isObject = (value: unknown): value is JsonObject =>
  typeof value === 'object' && value !== null && !Array.isArray(value);
const has = (value: JsonObject, key: string) => Object.hasOwn(value, key);
/** An object's keys in UTF-16 code-unit order. */
const keysOf = (value: JsonObject) => Object.keys(value).sort();
const includes = (list: readonly unknown[], value: unknown) => list.includes(value);

/** Well-formed UTF-16 without a control character (U+0000–U+001F, U+007F–U+009F); `multiline` allows a line feed. */
function wellWritten(text: string, multiline = false): boolean {
  for (let index = 0; index < text.length; index++) {
    const unit = text.charCodeAt(index);
    if (unit >= 0xd800 && unit <= 0xdbff) {
      const next = text.charCodeAt(index + 1);
      if (!(next >= 0xdc00 && next <= 0xdfff)) return false;
      index++;
    } else if (unit >= 0xdc00 && unit <= 0xdfff) return false;
    else if ((unit < 0x20 && !(multiline && unit === 0x0a)) || (unit >= 0x7f && unit <= 0x9f)) return false;
  }
  return true;
}

/** Python's white space, as `str.split()` splits words (JavaScript's `\s` also holds U+FEFF and lacks U+001C–U+001F, U+0085). */
function isPythonSpace(unit: number): boolean {
  return (unit >= 0x09 && unit <= 0x0d) || (unit >= 0x1c && unit <= 0x20) || unit === 0x85 || unit === 0xa0 ||
    unit === 0x1680 || (unit >= 0x2000 && unit <= 0x200a) || unit === 0x2028 || unit === 0x2029 || unit === 0x202f ||
    unit === 0x205f || unit === 0x3000;
}

/** The words of `text`, split as Python's `str.split()` splits them. */
function pythonWords(text: string): string[] {
  const words: string[] = [];
  let word = '';
  for (let index = 0; index < text.length; index++) {
    if (isPythonSpace(text.charCodeAt(index))) {
      if (word) words.push(word);
      word = '';
    } else word += text[index];
  }
  if (word) words.push(word);
  return words;
}

/**
 * Whether `text` could name a file, the declaration's "no path" (`adapters/extensions/options.py`, `_path_like`, the
 * rule of `describe()`): a backslash, or a word that begins with `/` and more, `~` (not `~` and a digit), `./`, `../`,
 * `file:` or a drive letter and a separator, or that holds two or more `/`, a web address (`http://`, `https://`)
 * aside. The host also refuses its home directory; this check has none.
 */
function pathLike(text: string): boolean {
  if (text.includes('\\')) return true;
  return pythonWords(text).some(word => {
    const lowered = word.toLowerCase();
    if (lowered.startsWith('http://') || lowered.startsWith('https://')) return false;
    return (word.startsWith('~') && !/^~[0-9]/.test(word)) || word.startsWith('./') || word.startsWith('../') ||
      (word.startsWith('/') && word.length > 1) || lowered.startsWith('file:') || word.split('/').length > 2 ||
      /^[A-Za-z]:[/\\]/.test(word);
  });
}

/** 10 to the `decimals`, exact as a double. */
const decimalsFactor = (decimals: number) => Number(`1e${decimals}`);

/**
 * At most `decimals` decimals, by the rule of the minimum spacing: `Math.round(value * f) / f === value`; exact while
 * |value| * f is at most `decimals_range`, as the bounds of an option with `x-decimals` hold every value of it.
 */
function hasDecimals(value: number, decimals: number): boolean {
  const factor = decimalsFactor(decimals);
  return Math.round(value * factor) / factor === value;
}

/** A sorted, frozen copy of a JSON value (each key an own property, `__proto__` too). */
function sortedValue(value: unknown): unknown {
  if (Array.isArray(value)) return Object.freeze(value.map(sortedValue));
  if (isObject(value)) return Object.freeze(Object.fromEntries(keysOf(value).map(key => [key, sortedValue(value[key])])));
  return value;
}

function typed(kind: OptionType, value: unknown, minimum?: number, maximum?: number, decimals?: number,
  values?: readonly OptionValue[]): OptionValue {
  if (kind === 'boolean') {
    if (value === true || value === false) return value;
    throw new ValueRefused('type');
  }
  if (kind === 'string') {
    if (typeof value !== 'string') throw new ValueRefused('type');
    if (values !== undefined && !includes(values, value)) throw new ValueRefused('enum');
    return value;
  }
  if (typeof value !== 'number') throw new ValueRefused('type');
  if (!Number.isFinite(value)) throw new ValueRefused('not_finite');
  if (kind === 'integer') {
    if (!Number.isInteger(value)) throw new ValueRefused('not_integer');
    if (Math.abs(value) > MAX_SAFE_INTEGER) throw new ValueRefused('unsafe_integer');
  }
  const result = value + 0; // -0 is 0
  if (values !== undefined) {
    if (!includes(values, result)) throw new ValueRefused('enum');
    return result;
  }
  if (minimum !== undefined && result < minimum) throw new ValueRefused('minimum');
  if (maximum !== undefined && result > maximum) throw new ValueRefused('maximum');
  if (decimals !== undefined && !hasDecimals(result, decimals)) throw new ValueRefused('decimals');
  return result;
}

function checkName(name: unknown): string {
  if (typeof name !== 'string' || !NAME.test(name) || name.length > LIMITS.name_characters) throw new Refused('name', ['name']);
  return name;
}

function versionKey(text: string): readonly bigint[] | null {
  const match = VERSION.exec(text);
  return match ? [BigInt(match[1]), BigInt(match[2]), BigInt(match[3])] : null;
}

function compare(a: readonly bigint[], b: readonly bigint[]): number {
  for (let index = 0; index < 3; index++) if (a[index] !== b[index]) return a[index] < b[index] ? -1 : 1;
  return 0;
}

function checkApi(value: unknown, path: Path): string {
  if (typeof value !== 'string' || value.length > LIMITS.api_characters || !API.test(value)) throw new Refused('api', path);
  const have = versionKey(PLUGIN_API_VERSION)!;
  const clauses = value.split(',').map(clause => {
    const match = CLAUSE.exec(clause);
    const want = match && versionKey(match[2]);
    if (!match || !want) throw new Refused('api', path);
    return { operator: match[1], want };
  });
  const accepted = clauses.every(({ operator, want }) => {
    const order = compare(have, want);
    return operator === '>=' ? order >= 0 : operator === '<=' ? order <= 0 : operator === '==' ? order === 0
      : operator === '>' ? order > 0 : order < 0;
  });
  if (!accepted) throw new Refused('api_incompatible', path);
  return value;
}

function checkTexts(value: unknown, path: Path, limit: number, multiline = false): Texts {
  if (!isObject(value)) throw new Refused('text', path);
  for (const language of keysOf(value)) if (!includes(LANGUAGES, language)) throw new Refused('language', [...path, language]);
  if (!has(value, 'en')) throw new Refused('english', path);
  const texts: Record<string, string> = {};
  for (const language of LANGUAGES) {
    if (!has(value, language)) continue;
    const text = value[language];
    if (typeof text !== 'string' || !wellWritten(text, multiline) || text.trim() === '') throw new Refused('text', [...path, language]);
    if (pathLike(text)) throw new Refused('text', [...path, language]);
    if (text.length > limit) throw new Refused('text_length', [...path, language]);
    texts[language] = text;
  }
  return texts as Texts;
}

function checkUnit(value: unknown, path: Path, empty: boolean): string {
  if (typeof value !== 'string' || !wellWritten(value) || value.trim() !== value || value.length > LIMITS.unit_units ||
    (value === '' && !empty) || pathLike(value)) throw new Refused('unit', path);
  return value;
}

function enumText(value: unknown): string {
  if (typeof value !== 'string' || !wellWritten(value) || value.trim() === '' || value.length > LIMITS.enum_text_units)
    throw new ValueRefused('enum');
  return value;
}

/**
 * `x-enum-labels`: a text map for each value of `values`, keyed by the values; first a key that is no value (in
 * code-unit order), then a value without a label (in the order of `enum`), then each label.
 */
function checkEnumLabels(value: unknown, values: readonly OptionValue[], path: Path): Readonly<Record<string, Texts>> {
  if (!isObject(value)) throw new Refused('enum_labels', path);
  const keys = keysOf(value);
  for (const key of keys) if (!values.includes(key)) throw new Refused('enum_labels', [...path, key]);
  for (const item of values) if (!has(value, String(item))) throw new Refused('enum_labels', [...path, String(item)]);
  return Object.freeze(Object.fromEntries(keys.map(key => [
    key, Object.freeze(checkTexts(value[key], [...path, key], LIMITS.label_units)),
  ])));
}

function checkOption(name: string, value: unknown, path: Path): { spec: OptionSpec; document: JsonObject } {
  if (!isObject(value)) throw new Refused('schema', path);
  const kind = has(value, 'type') ? value.type : undefined;
  if (typeof kind !== 'string' || !includes(OPTION_TYPES, kind)) throw new Refused('option_type', [...path, 'type']);
  const type = kind as OptionType;
  const allowed = KEYWORDS[type];
  for (const keyword of keysOf(value)) if (!allowed.includes(keyword)) throw new Refused('keyword', [...path, keyword]);
  if (!has(value, 'x-label')) throw new Refused('missing', [...path, 'x-label']);
  const label = checkTexts(value['x-label'], [...path, 'x-label'], LIMITS.label_units);
  const document: JsonObject = { type, 'x-label': label };
  let description: Texts | undefined;
  if (has(value, 'x-description')) {
    description = checkTexts(value['x-description'], [...path, 'x-description'], LIMITS.description_units, true);
    document['x-description'] = description;
  }
  let unit: string | undefined;
  if (has(value, 'x-unit')) unit = document['x-unit'] = checkUnit(value['x-unit'], [...path, 'x-unit'], false);
  let decimals: number | undefined;
  if (has(value, 'x-decimals')) {
    const given = value['x-decimals'];
    if (typeof given !== 'number' || !Number.isInteger(given) || given < LIMITS.decimals[0] || given > LIMITS.decimals[1])
      throw new Refused('decimals', [...path, 'x-decimals']);
    decimals = document['x-decimals'] = given + 0;
  }
  const bounds: { minimum?: number; maximum?: number } = {};
  for (const keyword of ['minimum', 'maximum'] as const) {
    if (!has(value, keyword)) continue;
    let bound: OptionValue;
    try {
      bound = typed(type, value[keyword]);
    } catch (error) {
      if (error instanceof ValueRefused) throw new Refused('bound', [...path, keyword]);
      throw error;
    }
    bounds[keyword] = document[keyword] = bound as number;
  }
  if (decimals !== undefined) { // bounds that keep the rule of x-decimals exact
    const { minimum: low, maximum: high } = bounds;
    if (low === undefined) throw new Refused('missing', [...path, 'minimum']);
    if (high === undefined) throw new Refused('missing', [...path, 'maximum']);
    if (Math.max(Math.abs(low), Math.abs(high)) * decimalsFactor(decimals) > LIMITS.decimals_range)
      throw new Refused('decimals', [...path, 'x-decimals']);
    if (!hasDecimals(low, decimals)) throw new Refused('bound', [...path, 'minimum']);
    if (!hasDecimals(high, decimals)) throw new Refused('bound', [...path, 'maximum']);
  }
  const { minimum, maximum } = bounds;
  if (minimum !== undefined && maximum !== undefined && minimum > maximum) throw new Refused('bound', [...path, 'maximum']);
  if (type === 'string' && !has(value, 'enum')) throw new Refused('missing', [...path, 'enum']);
  let values: OptionValue[] | undefined;
  if (has(value, 'enum')) {
    const listed = value.enum;
    if (!Array.isArray(listed) || listed.length < 1 || listed.length > LIMITS.enum_values) throw new Refused('enum', [...path, 'enum']);
    values = [];
    for (const [index, item] of listed.entries()) {
      let canonical: OptionValue;
      try {
        canonical = type === 'string' ? enumText(item) : typed(type, item, minimum, maximum, decimals);
      } catch (error) {
        if (error instanceof ValueRefused) throw new Refused('enum', [...path, 'enum', index]);
        throw error;
      }
      if (type === 'string' && pathLike(canonical as string)) throw new Refused('enum', [...path, 'enum', index]);
      if (values.includes(canonical)) throw new Refused('enum', [...path, 'enum', index]);
      values.push(canonical);
    }
    Object.freeze(values);
    document.enum = values;
  }
  let enumLabels: Readonly<Record<string, Texts>> | undefined;
  if (has(value, 'x-enum-labels') && values !== undefined) { // a string's (KEYWORDS), whose enum is required
    enumLabels = checkEnumLabels(value['x-enum-labels'], values, [...path, 'x-enum-labels']);
    document['x-enum-labels'] = enumLabels;
  }
  if (!has(value, 'default')) throw new Refused('missing', [...path, 'default']);
  let fallback: OptionValue;
  try {
    fallback = typed(type, value.default, minimum, maximum, decimals, values);
  } catch (error) {
    if (error instanceof ValueRefused) throw new Refused('default', [...path, 'default']);
    throw error;
  }
  document.default = fallback;
  const spec: OptionSpec = Object.freeze({
    name, type, default: fallback, label: Object.freeze(label),
    ...(description === undefined ? {} : { description: Object.freeze(description) }),
    ...(unit === undefined ? {} : { unit }),
    ...(minimum === undefined ? {} : { minimum }),
    ...(maximum === undefined ? {} : { maximum }),
    ...(decimals === undefined ? {} : { decimals }),
    ...(values === undefined ? {} : { enum: values }),
    ...(enumLabels === undefined ? {} : { enumLabels }),
  });
  return { spec, document };
}

function checkOptionSchema(value: unknown, path: Path): { options: OptionSpec[]; document: JsonObject } {
  if (!isObject(value)) throw new Refused('schema', path);
  for (const keyword of keysOf(value)) if (!SCHEMA_KEYWORDS.includes(keyword)) throw new Refused('schema', [...path, keyword]);
  for (const keyword of SCHEMA_KEYWORDS) if (!has(value, keyword)) throw new Refused('missing', [...path, keyword]);
  if (value.type !== 'object') throw new Refused('schema', [...path, 'type']);
  if (value.additionalProperties !== false) throw new Refused('schema', [...path, 'additionalProperties']);
  const properties = value.properties;
  const at = [...path, 'properties'];
  if (!isObject(properties)) throw new Refused('schema', at);
  const names = keysOf(properties);
  if (names.length > LIMITS.options) throw new Refused('options_count', at);
  for (const name of names) {
    if (!OPTION_NAME.test(name) || name.length > LIMITS.name_characters) throw new Refused('option_name', [...at, name]);
  }
  const options: OptionSpec[] = [];
  const documents: JsonObject = {};
  for (const name of names) {
    const { spec, document } = checkOption(name, properties[name], [...at, name]);
    options.push(spec);
    documents[name] = document;
  }
  return { options, document: { additionalProperties: false, properties: documents, type: 'object' } };
}

function safeInteger(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) ? value + 0 : null;
}

function checkCapabilities(group: PluginGroup, value: unknown, path: Path): JsonObject {
  if (!isObject(value)) throw new Refused('capabilities', path);
  const bounds: Readonly<Record<string, unknown>> = CAPABILITY_BOUNDS[group];
  for (const member of keysOf(value)) if (!has(bounds, member)) throw new Refused('capabilities', [...path, member]);
  const capabilities: JsonObject = {};
  for (const member of Object.keys(bounds).sort()) {
    const bound = bounds[member];
    const at = [...path, member];
    if (!has(value, member)) {
      capabilities[member] = bound;
    } else if (isObject(bound)) { // a range
      const range = bound as { minimum: number; maximum: number };
      const given = value[member];
      if (!isObject(given)) throw new Refused('capabilities', at);
      for (const key of keysOf(given)) if (!has(range, key)) throw new Refused('capabilities', [...at, key]);
      const ranged = { minimum: range.minimum, maximum: range.maximum };
      for (const key of ['minimum', 'maximum'] as const) {
        if (!has(given, key)) continue;
        const number = safeInteger(given[key]);
        if (number === null) throw new Refused('capabilities', [...at, key]);
        if (number < range.minimum || number > range.maximum) throw new Refused('capability_widens', [...at, key]);
        ranged[key] = number;
      }
      if (ranged.minimum > ranged.maximum) throw new Refused('capabilities', at);
      capabilities[member] = ranged;
    } else { // a set
      const set = bound as readonly string[];
      const given = value[member];
      if (!Array.isArray(given) || given.length === 0) throw new Refused('capabilities', at);
      const seen: string[] = [];
      for (const [index, item] of given.entries()) {
        if (typeof item !== 'string' || seen.includes(item)) throw new Refused('capabilities', [...at, index]);
        if (!set.includes(item)) throw new Refused('capability_widens', [...at, index]);
        seen.push(item);
      }
      capabilities[member] = set.filter(item => seen.includes(item));
    }
  }
  return capabilities;
}

function checkOutputs(value: unknown, path: Path): JsonObject {
  if (!isObject(value)) throw new Refused('outputs', path);
  const names = keysOf(value);
  if (names.length < 1 || names.length > LIMITS.outputs) throw new Refused('outputs', path);
  for (const name of names) {
    if (!OPTION_NAME.test(name) || name.length > LIMITS.name_characters) throw new Refused('output_name', [...path, name]);
  }
  const outputs: JsonObject = {};
  for (const name of names) {
    const output = value[name];
    const at = [...path, name];
    if (!isObject(output)) throw new Refused('output', at);
    for (const member of keysOf(output)) if (!OUTPUT_MEMBERS.includes(member)) throw new Refused('output', [...at, member]);
    for (const member of OUTPUT_MEMBERS) if (!has(output, member)) throw new Refused('missing', [...at, member]);
    const label = checkTexts(output.label, [...at, 'label'], LIMITS.label_units);
    const unit = checkUnit(output.unit, [...at, 'unit'], true);
    const direction = output.direction;
    if (typeof direction !== 'string' || !includes(DIRECTIONS, direction)) throw new Refused('direction', [...at, 'direction']);
    outputs[name] = { direction, label, unit };
  }
  return outputs;
}

function checkSuffixes(value: unknown, path: Path): string[] {
  if (!Array.isArray(value) || value.length < 1 || value.length > LIMITS.suffixes) throw new Refused('suffixes', path);
  const seen: string[] = [];
  for (const [index, suffix] of value.entries()) {
    if (typeof suffix !== 'string' || !SUFFIX.test(suffix) || suffix.length > LIMITS.suffix_characters || seen.includes(suffix))
      throw new Refused('suffixes', [...path, index]);
    seen.push(suffix);
  }
  return seen;
}

function declaration(group: unknown, name: unknown, document: unknown): PluginDeclaration {
  if (typeof group !== 'string' || !includes(PLUGIN_GROUPS, group)) throw new Refused('group', ['group']);
  const plugin = group as PluginGroup;
  const checkedName = checkName(name);
  if (!isObject(document)) throw new Refused('declaration', []);
  const members = MEMBERS[plugin];
  for (const member of keysOf(document)) if (!members.includes(member)) throw new Refused('member', [member]);
  for (const member of members) if (!has(document, member)) throw new Refused('missing', [member]);
  const normalized: JsonObject = {
    api: checkApi(document.api, ['api']),
    label: checkTexts(document.label, ['label'], LIMITS.label_units),
    description: checkTexts(document.description, ['description'], LIMITS.description_units, true),
  };
  const schema = checkOptionSchema(document.option_schema, ['option_schema']);
  normalized.option_schema = schema.document;
  normalized.capabilities = checkCapabilities(plugin, document.capabilities, ['capabilities']);
  if (plugin === 'noise_models') {
    const calibration = document.calibration;
    if (typeof calibration !== 'string' || !includes(CALIBRATIONS, calibration)) throw new Refused('calibration', ['calibration']);
    normalized.calibration = calibration;
  } else if (plugin === 'metrics') {
    normalized.outputs = checkOutputs(document.outputs, ['outputs']);
  } else {
    normalized.suffixes = checkSuffixes(document.suffixes, ['suffixes']);
    for (const member of ['read', 'write']) {
      if (document[member] !== true && document[member] !== false) throw new Refused('reader_or_writer', [member]);
      normalized[member] = document[member];
    }
    if (!normalized.read && !normalized.write) throw new Refused('reader_or_writer', []);
  }
  const canonical = sortedValue(normalized) as Readonly<Record<string, unknown>>;
  const text = JSON.stringify(canonical);
  if (text.length > LIMITS.declaration_units) throw new Refused('size', []);
  return Object.freeze({ group: plugin, name: checkedName, options: Object.freeze(schema.options), document: canonical, text });
}

/** The checked declaration of the plugin `name` of `group`, from its declaration document, or a refusal. */
export function checkDeclaration(group: unknown, name: unknown, document: unknown): DeclarationResult {
  try {
    return { ok: true, declaration: declaration(group, name, document) };
  } catch (error) {
    if (error instanceof Refused) return { ok: false, code: error.code as DeclarationReason, at: error.at };
    throw error;
  }
}

/** `value` as the canonical value of the option `spec`, or a refusal at the option's name. */
export function checkOptionValue(spec: OptionSpec, value: unknown): OptionValueResult {
  try {
    return { ok: true, value: typed(spec.type, value, spec.minimum, spec.maximum, spec.decimals, spec.enum) };
  } catch (error) {
    if (error instanceof ValueRefused) return { ok: false, code: error.code, at: spec.name };
    throw error;
  }
}

/**
 * The canonical form of `input` (option names to values as submitted, `{}` for the defaults) under `declaration`: the
 * first unknown name in code-unit order is refused, then each declared option is checked in name order.
 */
export function canonicalOptions(declaration: PluginDeclaration, input: unknown): CanonicalOptionsResult {
  if (!isObject(input)) return { ok: false, code: 'options', at: '' };
  const declared = new Set(declaration.options.map(spec => spec.name));
  for (const name of keysOf(input)) if (!declared.has(name)) return { ok: false, code: 'unknown', at: name };
  const options: Record<string, OptionValue> = {};
  for (const spec of declaration.options) {
    if (!has(input, spec.name)) {
      options[spec.name] = spec.default;
      continue;
    }
    const checked = checkOptionValue(spec, input[spec.name]);
    if (!checked.ok) return checked;
    options[spec.name] = checked.value;
  }
  return { ok: true, options: Object.freeze(options), text: JSON.stringify(options) };
}
