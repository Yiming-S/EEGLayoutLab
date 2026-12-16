/**
 * Coordinate-format plugins on the coordinate page (plan 0006, slice 10; design 0006, sections 4 and 8, P11).
 *
 * - **What is offered** (`formatOffer`): the ready `coordinate_formats` plugins of `GET /api/extensions` in the
 *   interpreter that runs evaluations (the one the format routes use), as `pluginOffer` (`lib/plugin-conditions.ts`)
 *   reads noise models and metrics: a declaration this module's checks accept, a name listed once, `builtin: false`.
 *   A reader (`read: true`) is offered on the import page, a writer (`write: true`) with the exports. The built-in
 *   formats stay in the browser (H5) and are not listed here.
 * - **Chosen explicitly.** A file's suffix only suggests a reader (`suggestedFormats`); the page reads with the plugin
 *   the person chose, whatever the suffixes.
 * - **What is sent** (`readBody`, `exportBody`): each file as `{name, bytes_base64}`, its exact bytes, checked first
 *   as the service checks them (`inputProblem`, `layout_files.decoded_files`): 1 to 16 files of at most 64 KiB each,
 *   UTF-8 text, distinct names without a directory of at most 200 UTF-16 units. Options are the declaration's
 *   canonical options (`formatOptions`).
 * - **What comes back** (`writerFiles`): a writer's files are checked again here (`layout_files.checked_writer_files`)
 *   before any is offered for download; a name is a plain basename (no separator, no `..`, no leading dot, no
 *   control or direction character; refused in the words of the first rule it breaks, `writerNameProblem`), names
 *   distinct as a case-insensitive file system that ignores normalization (APFS) compares them (`writerNameKey`: full
 *   case folding of the canonical decomposition, then NFC).
 * - **Requests that end late** (review of slice 10, L10): a file pick read after a later pick, or a write that ends
 *   after the writer, its options or the layout changed, is dropped (`attempts`, `writeOutcome`); no write starts
 *   while one runs (`writeView`).
 * - **A failed read keeps the design** (review of slice 10, B2): a format plugin's read that fails only shows its
 *   message; a built-in import's failure clears the design, as before (`importFailures`).
 *
 * A plugin's label and description are its own text: never translation keys; isolated (`isolateText`) in a sentence of
 * the catalogs.
 */
import { declaredText, type DeclaredText } from './extension-records.ts';
import { isolateText, type Locale } from './i18n/core.ts';
import { EVALUATION_ROLE, EXTENSIONS_SCHEMA, optionValue, type OfferStatus, type OptionInput } from './plugin-conditions.ts';
import { PLUGIN_API_VERSION, canonicalOptions, checkDeclaration, type CanonicalOptionsResult, type PluginDeclaration } from './plugin-options.ts';

export const FORMAT_GROUP = 'coordinate_formats';
export const FORMAT_READ_PATH = '/api/coordinates/read';
export const FORMAT_EXPORT_PATH = '/api/coordinates/export';
/** At most this many files in a read or from a writer (`layout_files.PLUGIN_FILES`). */
export const FORMAT_FILES_LIMIT = 16;
/** At most this many bytes in one file (`layout_files.PLUGIN_FILE_BYTES`). */
export const FORMAT_FILE_BYTES = 65536;
/** An input file's name: at most this many UTF-16 units, as `source_metadata` records one. */
export const FORMAT_INPUT_NAME_UNITS = 200;
/** A writer's file name: at most this many bytes of UTF-8 (`layout_files.PLUGIN_NAME_BYTES`). */
export const FORMAT_WRITER_NAME_BYTES = 255;
/** The page waits for a conversion this long: the worker's own 30 s (`jobs.formats.SECONDS`), with room for the
 * request itself. */
export const FORMAT_TIMEOUT_MS = 45_000;

export type OfferedFormat = Readonly<{
  name: string;
  distribution: string;
  version: string | null;
  declaration: PluginDeclaration;
  label: DeclaredText;
  description: DeclaredText;
  suffixes: readonly string[];
  read: boolean;
  write: boolean;
}>;
export type FormatOffer = Readonly<{ status: OfferStatus; readers: readonly OfferedFormat[]; writers: readonly OfferedFormat[] }>;

const offerOf = (status: OfferStatus, formats: OfferedFormat[] = []): FormatOffer => Object.freeze({
  status,
  readers: Object.freeze(formats.filter(format => format.read)),
  writers: Object.freeze(formats.filter(format => format.write)),
});
export const LOADING_FORMATS = offerOf('loading');
export const FAILED_FORMATS = offerOf('failed');

type JsonObject = Record<string, unknown>;
const isObject = (value: unknown): value is JsonObject => typeof value === 'object' && value !== null && !Array.isArray(value);

/** The format plugins `GET /api/extensions` offers to the coordinate page (the module's "What is offered"). */
export function formatOffer(document: unknown): FormatOffer {
  if (!isObject(document) || document.schema !== EXTENSIONS_SCHEMA || !Array.isArray(document.environments)) return FAILED_FORMATS;
  if (document.plugins !== true || document.api_version !== PLUGIN_API_VERSION) return offerOf('ready');
  const environment = document.environments.find(item => isObject(item) && Array.isArray(item.roles) && item.roles.includes(EVALUATION_ROLE));
  if (!isObject(environment)) return offerOf('ready');
  if (environment.error || !Array.isArray(environment.plugins)) return FAILED_FORMATS;
  const entries = environment.plugins.filter(isObject).filter(item => item.group === FORMAT_GROUP);
  const listed = new Map<string, number>();
  for (const item of entries) listed.set(String(item.name), (listed.get(String(item.name)) ?? 0) + 1);
  const found: OfferedFormat[] = [];
  for (const item of entries) {
    // Two entries of one name are both refused by the service; neither is offered.
    if (item.builtin !== false || item.status !== 'ready' || listed.get(String(item.name)) !== 1) continue;
    const checked = checkDeclaration(FORMAT_GROUP, item.name, item.declaration);
    if (!checked.ok) continue;
    const declaration = checked.declaration, declared = declaration.document;
    found.push(Object.freeze({
      name: declaration.name,
      distribution: typeof item.distribution === 'string' ? item.distribution : '',
      version: typeof item.version === 'string' ? item.version : null,
      declaration, label: declared.label as DeclaredText, description: declared.description as DeclaredText,
      suffixes: Object.freeze([...(declared.suffixes as string[])]),
      read: declared.read === true, write: declared.write === true,
    }));
  }
  found.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  return offerOf('ready', found);
}

/** The format `name` among `formats`, if offered. */
export const offeredFormat = (formats: readonly OfferedFormat[], name: string) => formats.find(format => format.name === name);

/** A format's label in `locale` (its name when it gave none), as an element shows it (in a `<bdi>` or `<option>`). */
export const formatLabel = (format: OfferedFormat, locale: Locale) => declaredText(format.label, locale) || format.name;

/** A format's label isolated, for a sentence of the catalogs. */
export const isolatedFormatLabel = (format: OfferedFormat, locale: Locale) => isolateText(formatLabel(format, locale));

/** A format as a choice shows it: its label isolated, with its name, since two plugins may share a label. */
export function formatChoice(format: OfferedFormat, locale: Locale): string {
  const label = formatLabel(format, locale);
  if (label === format.name) return format.name;
  return locale === 'en' ? `${isolateText(label)} (${format.name})` : `${isolateText(label)}（${format.name}）`;
}

/** The formats whose suffixes take every one of `names` (a suggestion only: the person still chooses). */
export function suggestedFormats(formats: readonly OfferedFormat[], names: readonly string[]): OfferedFormat[] {
  if (!names.length) return [];
  return formats.filter(format => names.every(name => {
    const lower = name.toLowerCase();
    return format.suffixes.some(suffix => lower.endsWith(suffix) && lower.length > suffix.length);
  }));
}

/** The canonical options of what the fields hold under the format's declaration (options it no longer declares are
 * left out), or the refusal of the first option refused. */
export function formatOptions(format: OfferedFormat, inputs: Readonly<Record<string, OptionInput>>): CanonicalOptionsResult {
  const given: Record<string, unknown> = {};
  for (const spec of format.declaration.options) if (inputs[spec.name] !== undefined) given[spec.name] = optionValue(spec, inputs[spec.name]);
  return canonicalOptions(format.declaration, given);
}

// --- Input files -------------------------------------------------------------------------------------------------

export type FormatInputFile = Readonly<{ name: string; bytes: Uint8Array }>;

/** A C0 control or DEL (`layout_files._control`). */
function hasControl(text: string): boolean {
  for (let index = 0; index < text.length; index++) if (text.charCodeAt(index) < 32 || text.charCodeAt(index) === 127) return true;
  return false;
}
const strictUtf8 = () => new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });

/** A file name as `source_metadata` records one (`layout_files._input_name`). */
export function inputName(name: string): boolean {
  return name.length > 0 && name.length <= FORMAT_INPUT_NAME_UNITS && name.trim().length > 0 && !hasControl(name)
    && !name.includes('/') && !name.includes('\\') && name !== '.' && name !== '..';
}

/** Why the files cannot be read, as the service would say it (`layout_files.decoded_files`), or `''`. */
export function inputProblem(files: readonly FormatInputFile[]): string {
  if (files.length < 1 || files.length > FORMAT_FILES_LIMIT) return `格式插件一次读取1–${FORMAT_FILES_LIMIT}个文件。`;
  const seen = new Set<string>();
  for (const file of files) {
    if (!inputName(file.name)) return '文件名须为不含目录的文本（至多200个字符）。';
    if (seen.has(file.name)) return `文件名${file.name}重复。`;
    seen.add(file.name);
    if (file.bytes.length > FORMAT_FILE_BYTES) return `${file.name}超过${FORMAT_FILE_BYTES / 1024} KB。`;
    try { strictUtf8().decode(file.bytes); } catch { return `${file.name}不是UTF-8文本。`; }
  }
  return '';
}

/** `bytes` in standard base64 (with padding), as the routes take a file. */
export function base64Bytes(bytes: Uint8Array): string {
  let binary = '';
  for (let start = 0; start < bytes.length; start += 0x8000) binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
  return btoa(binary);
}

/** `POST /api/coordinates/read`'s body. */
export function readBody(reader: string, options: Readonly<Record<string, unknown>>, files: readonly FormatInputFile[],
  regionCount?: number): JsonObject {
  return {
    reader, options: { ...options },
    files: files.map(file => ({ name: file.name, bytes_base64: base64Bytes(file.bytes) })),
    ...(regionCount ? { region_count: regionCount } : {}),
  };
}

/** `POST /api/coordinates/export`'s body. */
export function exportBody(writer: string, options: Readonly<Record<string, unknown>>, design: unknown): JsonObject {
  return { writer, options: { ...options }, design };
}

// --- A writer's files --------------------------------------------------------------------------------------------

export type WrittenFile = Readonly<{ name: string; text: string }>;
/** A C1 control (`hasControl` finds C0 and DEL). */
const C1_CONTROL = /[\u0080-\u009f]/;
/** The direction marks, embeddings, overrides and isolates (`layout_files._DIRECTION`), with which a name would be
 * shown otherwise than saved. */
const DIRECTION = /[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/;
const LONE_SURROGATE = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/;
const utf8Bytes = (text: string) => new TextEncoder().encode(text).length;

/** Why a writer's file name is refused, each rule in its own words, in the order they are checked
 * (`layout_files._NAME_REFUSALS`). */
const NAME_REFUSALS = {
  empty: '格式插件写出的文件名无效：须为非空文本。',
  utf8: '格式插件写出的文件名无效：不是UTF-8文本。',
  long: `格式插件写出的文件名无效：超过${FORMAT_WRITER_NAME_BYTES}字节（UTF-8）。`,
  control: '格式插件写出的文件名无效：含控制字符。',
  direction: '格式插件写出的文件名无效：含方向标记、嵌入、覆盖或隔离字符。',
  unassigned: '格式插件写出的文件名无效：含本机 Unicode 版本尚未分配的字符。',
  separator: '格式插件写出的文件名无效：不能含斜杠或反斜杠。',
  dots: '格式插件写出的文件名无效：不能含“..”。',
  dot: '格式插件写出的文件名无效：不能以点开头。',
  space: '格式插件写出的文件名无效：不能以空白开头或结尾。',
} as const;

/** The Cherokee letters, which full case folding maps to upper case (CaseFolding.txt keeps their folding of
 * Unicode 8 stable). */
const CHEROKEE = /[\u13a0-\u13ff\uab70-\uabbf]/;

/** One character's full case folding (CaseFolding.txt, statuses C and F; Python's `str.casefold`): its upper case in
 * lower case, but for the Cherokee letters (upper case), the capital sharp s ("ss", as the small one folds) and the
 * dotless i (itself: only the Turkic folding makes it "i"). `tests/test_conversion_provenance.py` compares the keys
 * with the host's for every character both know. */
function foldCharacter(character: string): string {
  if (character === '\u0131') return character;
  if (character === '\u1e9e') return 'ss';
  if (CHEROKEE.test(character)) return character.toUpperCase();
  return character.toUpperCase().toLowerCase();
}

/** The key under which two writer names are one file on a case-insensitive file system that ignores normalization
 * (APFS): the full case folding of the name's canonical decomposition, recomposed (NFC), so that "ẞ", "ß" and "ss",
 * "ς" and "σ", or a Greek letter with its diacritics composed or not, fold together, and "ı" and "i" do not
 * (`layout_files.writer_name_key`). */
export function writerNameKey(name: string): string {
  let folded = '';
  for (const character of name.normalize('NFD')) folded += foldCharacter(character);
  return folded.normalize('NFC');
}

/** Why `name` is not a writer's file name, the first rule it breaks in `NAME_REFUSALS`' order; `''` if it is one
 * (`layout_files._writer_name_problem`). */
export function writerNameProblem(name: unknown): string {
  if (typeof name !== 'string' || !name) return NAME_REFUSALS.empty;
  if (LONE_SURROGATE.test(name)) return NAME_REFUSALS.utf8;
  if (utf8Bytes(name) > FORMAT_WRITER_NAME_BYTES) return NAME_REFUSALS.long;
  if (hasControl(name) || C1_CONTROL.test(name)) return NAME_REFUSALS.control;
  if (DIRECTION.test(name)) return NAME_REFUSALS.direction;
  // Unassigned in this browser's Unicode. The host refuses those of its own Python's (`layout_files`): where the
  // browser's Unicode is the newer, the host refuses more; where it is the older, this page refuses a name the host
  // would pass.
  if (/\p{Cn}/u.test(name)) return NAME_REFUSALS.unassigned;
  if (name.includes('/') || name.includes('\\')) return NAME_REFUSALS.separator;
  if (name.includes('..')) return NAME_REFUSALS.dots;
  if (name.startsWith('.')) return NAME_REFUSALS.dot;
  if (name !== name.trim()) return NAME_REFUSALS.space;
  return '';
}

/** A writer's file name: a plain basename (`writerNameProblem`). */
export const writerName = (name: unknown): name is string => writerNameProblem(name) === '';

export type WrittenFiles = { ok: true; files: WrittenFile[] } | { ok: false; message: string };

/** The files of `POST /api/coordinates/export`'s answer, checked again before any is offered for download. */
export function writerFiles(answer: unknown): WrittenFiles {
  const files = isObject(answer) ? answer.files : undefined;
  if (!Array.isArray(files) || files.length < 1 || files.length > FORMAT_FILES_LIMIT)
    return { ok: false, message: `格式插件须写出1–${FORMAT_FILES_LIMIT}个文件。` };
  const seen = new Set<string>();
  const out: WrittenFile[] = [];
  for (const item of files) {
    if (!isObject(item) || Object.keys(item).sort().join() !== 'name,text' || typeof item.text !== 'string')
      return { ok: false, message: '格式插件写出的文件无效。' };
    if (!writerName(item.name)) return { ok: false, message: writerNameProblem(item.name) };
    const folded = writerNameKey(item.name);
    if (seen.has(folded)) return { ok: false, message: '格式插件写出的文件名重复（不区分大小写）。' };
    seen.add(folded);
    if (LONE_SURROGATE.test(item.text)) return { ok: false, message: '格式插件写出的文件不是UTF-8文本。' };
    if (utf8Bytes(item.text) > FORMAT_FILE_BYTES) return { ok: false, message: `格式插件写出的文件超过${FORMAT_FILE_BYTES / 1024} KB。` };
    out.push(Object.freeze({ name: item.name, text: item.text }));
  }
  return { ok: true, files: out };
}

// --- Requests that end late, and a failed read ---------------------------------------------------------------------

/** Numbered attempts: `begin()` starts one and gives what answers whether it is still the latest when it ends. */
export function attempts(): () => () => boolean {
  let latest = 0;
  return () => {
    const mine = ++latest;
    return () => mine === latest;
  };
}

/** A write of the export panel: its `key` (the writer, its options and the layout it was started for), running or
 * ended with its files or an error. */
export type WriteState = Readonly<{ key: string; busy?: boolean; files?: readonly WrittenFile[]; error?: string }>;

/** What the export panel shows of `written` for the current `key`: `busy` while any write runs, whatever it was
 * started for, so that no other starts; its files or error only for the key they were written for. */
export function writeView(written: WriteState | null, key: string): { busy: boolean; shown: WriteState | null } {
  const busy = written?.busy === true;
  return { busy, shown: !busy && written?.key === key ? written : null };
}

/** The latest write, ended: kept when the writer, its options and the layout are those it started with (`now` is the
 * current key); else nothing, and the panel is ready to write again. An earlier write that ends later is dropped
 * before this (`attempts`). */
export function writeOutcome(outcome: WriteState, now: string): WriteState | null {
  return outcome.key === now ? outcome : null;
}

/** The import page's two failures: a built-in import's clears the design it was to replace (`clear`) and shows its
 * message, as before; a format plugin's read that failed keeps the current design and only shows its message. */
export function importFailures(clear: () => void, show: (message: string) => void) {
  return {
    builtin: (message: string) => { clear(); show(message); },
    plugin: (message: string) => { show(message); },
  } as const;
}
