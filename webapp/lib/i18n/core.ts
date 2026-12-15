import catalog from './catalog.json' with { type: 'json' };
import editorCatalog from './editor-catalog.json' with { type: 'json' };
import simulationCatalog from './simulation-catalog.json' with { type: 'json' };
import documentationCatalog from './documentation-catalog.json' with { type: 'json' };
import workspaceCatalog from './workspace-catalog.json' with { type: 'json' };
import exportsCatalog from './exports-catalog.json' with { type: 'json' };
import projectsCatalog from './projects-catalog.json' with { type: 'json' };
import researchWorkflowCatalog from './research-workflow-catalog.json' with { type: 'json' };
import layoutRecommendationCatalog from './layout-recommendation-catalog.json' with { type: 'json' };

export type Locale = 'en' | 'zh-CN';
export const LANGUAGE_COOKIE = 'eeg-layout-language';
export const LANGUAGE_STORAGE_KEY = 'eeg-layout-language';
export const normalizeText = (text: string) => text.replace(/\s+/g, ' ').trim();

export function resolveLocale(saved?: string | null, acceptLanguage = ''): Locale {
  if (saved === 'en' || saved === 'zh-CN') return saved;
  const preferred = acceptLanguage.split(',').map((entry, index) => {
    const [tag, ...parameters] = entry.trim().split(';');
    const quality = parameters.find((p) => p.trim().startsWith('q='));
    return { tag: tag.toLowerCase(), q: quality ? Number(quality.trim().slice(2)) : 1, index };
  }).filter((v) => v.q > 0).sort((a, b) => b.q - a.q || a.index - b.index)[0];
  return preferred?.tag.startsWith('zh') ? 'zh-CN' : 'en';
}

/**
 * The language a page opens in: the visitor's saved choice, else the browser's. The public
 * showcase opens in English whatever the browser language, until the visitor chooses.
 */
export function startupLocale(saved: string | null | undefined, browserLanguages: string, showcase: boolean): Locale {
  return resolveLocale(saved, showcase ? '' : browserLanguages);
}

/** Display terminology only. AR remains an immutable URL/protocol field. */
export function retentionTerminology(text: string): string {
  if (/^(?:PL|PR|AL|AR|FL|FM|FR|OL|OR)$/.test(text)) return text;
  // Region-code groups also occur inside stored record descriptions. Keep
  // their AR token separate from the historical threshold abbreviation.
  const regions: string[] = [];
  const protectedText = text.replace(/\b(?:PL|PR|AL|AR|FL|FM|FR|OL|OR)(?:\s*[,+]\s*(?:PL|PR|AL|AR|FL|FM|FR|OL|OR))+\b/g, (codes) => {
    regions.push(codes);
    return `\uE010${regions.length - 1}\uE011`;
  }).replace(/\b(?:PL|PR|AL|AR|FL|FM|FR|OL|OR)(?=\s*区)/g, (code) => {
    // A single code before 区 ("AR区", "AR 区") names a region, as in the service's capacity and head-search refusals.
    regions.push(code);
    return `\uE010${regions.length - 1}\uE011`;
  });
  // "AR/VR" (augmented reality) is not the threshold abbreviation.
  const threshold = /(?<!VR\s*\/\s*)\bAR\b(?!\s*\/\s*VR)/g;
  const result = /Pass|â|G\s*[≥=]|≥\s*AR/.test(protectedText)
    ? protectedText.replace(threshold, 'τ')
    : protectedText
    .replace(/(?:接受阈值|接受率|接受条件)\s*AR/g, '最低保留要求')
    .replace(/AR\s*(?:接受阈值|阈值|接受率)/g, '最低保留要求')
    .replace(/接受阈值|接受率/g, '最低保留要求')
    .replace(threshold, '最低保留要求')
    .replace(/信号重建保留率|(?<!模型)场重建保留率/g, '模型场重建保留率')
    .replace(/相对定位评分/g, '定位效用保留率');
  return result.replace(/\uE010(\d+)\uE011/g, (_, index) => regions[Number(index)]);
}

type Entry = { source: string; en: string; zh?: string };
const entries = [...Object.values(catalog), ...Object.values(editorCatalog), ...Object.values(simulationCatalog), ...Object.values(documentationCatalog), ...Object.values(workspaceCatalog), ...Object.values(exportsCatalog), ...Object.values(projectsCatalog), ...Object.values(researchWorkflowCatalog), ...Object.values(layoutRecommendationCatalog)] as Entry[];
const exact = new Map(entries.map((entry) => [normalizeText(entry.source), entry]));
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const templateToken = /\{\{(\d+)\}\}/g;
const templates = entries.filter((e) => /\{\{\d+\}\}/.test(e.source)).map((entry) => {
  const tokens: number[] = [];
  const pieces = entry.source.split(/(\{\{\d+\}\})/g).map((piece) => {
    const token = /^\{\{(\d+)\}\}$/.exec(piece);
    if (token) { tokens.push(Number(token[1])); return '([\\s\\S]*?)'; }
    return escape(piece);
  });
  return { entry, tokens, regex: new RegExp('^' + pieces.join('') + '$'), weight: entry.source.replace(templateToken, '').length };
}).filter((template) => template.weight >= 4).sort((a, b) => b.weight - a.weight);
// Legacy records assemble labels from stored metadata. Translate only known
// source phrases, longest first; never mutate records or inspect/change the DOM.
const phrases = [...exact.keys()].filter((s) => /[\u3400-\u9fff]/.test(s) && !/\{\{\d+\}\}/.test(s))
  .sort((a, b) => b.length - a.length);
const phrasePattern = phrases.length ? new RegExp(phrases.map(escape).join('|'), 'g') : null;

function translated(text: string, locale: Locale, depth = 0): string {
  const clean = normalizeText(text);
  const direct = exact.get(clean);
  if (direct) return locale === 'en' ? direct.en : direct.zh ?? retentionTerminology(direct.source);
  if (locale === 'zh-CN') return retentionTerminology(text);
  if (depth < 3) for (const { entry, tokens, regex } of templates) {
    const match = regex.exec(clean);
    if (!match) continue;
    const values = new Map(tokens.map((token, i) => [token, translated(match[i + 1], locale, depth + 1)]));
    return entry.en.replace(templateToken, (_, token) => values.get(Number(token)) ?? '');
  }
  return phrasePattern ? text.replace(phrasePattern, (part) => exact.get(part)!.en) : text;
}

/**
 * Text that is data inside a sentence of the catalogs (a plugin's own label, option label, unit or enum label, plan
 * 0006): wrapped in Unicode isolates, FSI (U+2068) … PDI (U+2069). `translateText` leaves an isolated run as it is,
 * however often the sentence around it is translated, and the bidi algorithm keeps the run's direction controls
 * (U+202E among them) from reordering the sentence around it. The run is balanced: a PDI of `text` that closes nothing
 * gets an FSI of its own before the text, and an isolate `text` leaves open is closed after it, so the run ends at the
 * last PDI added. The visible text is `text` itself.
 */
export function isolateText(text: string): string {
  let open = 0, unmatched = 0;
  for (const character of text) {
    if (character === '⁦' || character === '⁧' || character === '⁨') open++;
    else if (character === '⁩') { if (open > 0) open--; else unmatched++; }
  }
  return '⁨'.repeat(1 + unmatched) + text + '⁩'.repeat(1 + open);
}

/** `text` without the isolates and embedding controls the host adds or a plugin wrote: for search and file names. */
export const withoutBidiControls = (text: string) => text.replace(/[‪-‮⁦-⁩]/g, '');

/**
 * `text` without the isolate controls U+2066–U+2069 that `isolateText` adds: for what is written into a file the user
 * downloads (a CSV, JSON label, SVG figure or Markdown report), where they would be invisible characters in the data.
 * Not for the page, where the isolates keep a plugin's text from being translated or reordering the host's words. The
 * rest of the plugin's text, its own direction controls (U+202A–U+202E) among it, stays as the plugin wrote it.
 */
export const plainText = (text: string) => text.replace(/[⁦-⁩]/g, '');

const PROTECTED_OPEN = '', PROTECTED_CLOSE = '', PROTECTED_INDEX = 0xe100;
const protectedRun = /([-])/g;
/** The isolated runs of `text` (outermost, balanced, an unclosed one to the end) replaced by placeholders that no
 * catalog source, template or terminology rule matches. */
function protectIsolates(text: string): { text: string; runs: string[] } {
  const runs: string[] = [];
  let out = '', last = 0, depth = 0, start = 0;
  for (let index = 0; index < text.length; index++) {
    const unit = text.charCodeAt(index);
    if (unit >= 0x2066 && unit <= 0x2068) { if (depth++ === 0) start = index; }
    else if (unit === 0x2069 && depth > 0 && --depth === 0) {
      out += text.slice(last, start) + PROTECTED_OPEN + String.fromCharCode(PROTECTED_INDEX + runs.length) + PROTECTED_CLOSE;
      runs.push(text.slice(start, index + 1));
      last = index + 1;
    }
  }
  if (depth > 0) {
    out += text.slice(last, start) + PROTECTED_OPEN + String.fromCharCode(PROTECTED_INDEX + runs.length) + PROTECTED_CLOSE;
    runs.push(text.slice(start));
    last = text.length;
  }
  return { text: out + text.slice(last), runs };
}

export function translateText(text: string, locale: Locale): string {
  if (!text.trim()) return text;
  // Isolated runs are data (`isolateText`): translated around, never inside.
  const { text: shown, runs } = /[⁦-⁨]/.test(text) ? protectIsolates(text) : { text, runs: [] as string[] };
  const leading = shown.match(/^\s*/)?.[0] ?? '';
  const trailing = shown.match(/\s*$/)?.[0] ?? '';
  const result = translated(shown.trim(), locale);
  // English joins listed items (Chinese 、) with commas, and a label (Chinese full-width colon, as in 头模：ixi002) with ': '.
  const done = leading + (locale === 'en' ? result.replace(/\b1 (regions|electrodes|sources|records|layouts|steps|points|trials)\b/g, (_, noun: string) => '1 ' + noun.slice(0, -1)).replace(/、/g, ', ').replace(/：\s*/g, ': ') : result) + trailing;
  return runs.length ? done.replace(protectedRun, (match, index: string) => runs[index.charCodeAt(0) - PROTECTED_INDEX] ?? match) : done;
}

/** Render-boundary adapter. Elements, callbacks, numbers and data objects keep identity. */
export function localize<T>(value: T, locale: Locale): T {
  if (typeof value === 'string') return translateText(value, locale) as T;
  if (Array.isArray(value)) return value.map((item) => localize(item, locale)) as T;
  return value;
}

export function formatDate(value: string | number | Date, locale: Locale, withTime = false) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return locale === 'en' ? 'Date unavailable' : '日期不可用';
  return new Intl.DateTimeFormat(locale, withTime
    ? { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' }
    : { year: 'numeric', month: 'short', day: 'numeric' }).format(date);
}
