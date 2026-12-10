// Writes the corpus that tests/schema_parity_support.py compares with eeglayoutlab.schemas. Deterministic.
//
//   node tests/schema_parity/generate.mjs --reference <output.json>
//       The reference corpora of V8 and the Node runtime (reference.mjs: number texts, hypot, precision, key order,
//       paths). Nothing of the Node host is loaded.
//   node tests/schema_parity/generate.mjs --formats <output.json>
//       The host's own normalizers over the generated request texts of every format in formats/: what
//       tests/schema_parity/formats.json.gz records (tests/schema_parity/record_formats.py writes it). Needs the
//       host, webapp/server; this mode leaves the repository with it (phase 4 plan, slices 1 and 2).
//
// A format module exports `name` (the key in eeglayoutlab.schemas.registry.REQUEST_FORMATS), `normalize`
// (Node's own functions: returns the canonical value, or a promise of it, or throws or rejects) and `variants`
// ({name, text} or {name, bytes}, optionally with `expect` for a shared fixture), and optionally `options`: Node's
// lists of allowed values.
import { writeFileSync } from 'node:fs';
import { referenceCorpora } from './reference.mjs';

const [mode, output] = process.argv.slice(2);
if (!output || !['--reference', '--formats'].includes(mode))
  throw new Error('usage: generate.mjs --reference|--formats <output.json>');
if (mode === '--reference') {
  writeFileSync(output, JSON.stringify({ node: process.version, ...referenceCorpora() }));
  process.exit(0);
}

const FORMAT_MODULES = ['coordinate-source', 'design-evaluation', 'electrode-editor', 'project-create', 'project-entry',
  'project-entry-delete', 'project-entry-patch', 'project-patch', 'radius-search', 'robustness-study', 'source-reception'];
const FORMATS = [];
for (const name of FORMAT_MODULES) FORMATS.push(await import(`./formats/${name}.mjs`));
const { internalFault } = await import('../../webapp/server/http/public-errors.mjs');

// Request bodies are decoded as Node's services decode them: UTF-8 with replacement, then JSON.parse.
const decode = variant => (variant.bytes !== undefined ? Buffer.from(variant.bytes, 'base64').toString() : variant.text);
// A TypeError, RangeError or ReferenceError is a fault of the normalizer, which the host answers with 500, not a
// rejected request; it stops generation instead of being recorded as a rejection.
const outcome = async (text, normalize, where) => {
  let parsed;
  try { parsed = JSON.parse(text); } catch { return { parsed: false, accepted: false, canonical: null }; }
  try { return { parsed: true, accepted: true, canonical: JSON.stringify(await normalize(parsed)) }; }
  catch (error) {
    if (internalFault(error)) throw new Error(`the Node normalizer failed on ${where}: ${error.stack}`);
    return { parsed: true, accepted: false, canonical: null, error: error.message };
  }
};

const formats = {};
for (const format of FORMATS) {
  if (formats[format.name]) throw new Error(`duplicate format ${format.name}`);
  const names = new Set();
  const variants = [];
  for (const variant of format.variants) {
    if (names.has(variant.name)) throw new Error(`duplicate variant ${format.name}/${variant.name}`);
    names.add(variant.name);
    const { expect, ...input } = variant;
    const result = { ...input, ...await outcome(decode(variant), format.normalize, `${format.name}/${variant.name}`) };
    if (expect && (result.accepted !== expect.accepted || result.canonical !== expect.canonical))
      throw new Error(`fixture ${format.name}/${variant.name} disagrees with Node`);
    variants.push(result);
  }
  const accepted = variants.filter(variant => variant.accepted).length;
  if (!accepted || accepted === variants.length) throw new Error(`format ${format.name} needs accepted and rejected variants`);
  formats[format.name] = { variants, ...(format.options ? { options: format.options } : {}) };
}

writeFileSync(output, JSON.stringify({ node: process.version, formats }));
