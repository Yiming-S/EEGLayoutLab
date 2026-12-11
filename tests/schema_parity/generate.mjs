// Writes the reference corpora that tests/schema_parity_support.py compares with eeglayoutlab.schemas. Deterministic.
//
//   node tests/schema_parity/generate.mjs --reference <output.json>
//       The reference corpora of V8 and the Node runtime (reference.mjs: number texts, hypot, precision, key order,
//       paths).
//
// What the Node host's request normalizers answered for every variant of every request format is not generated
// any more: the host left the repository (phase 4 plan, slice 2), and tests/schema_parity/formats.json.gz holds
// what it answered (10,342 variants of 11 formats, recorded in slice 1 from the format modules that were in
// formats/).
import { writeFileSync } from 'node:fs';
import { referenceCorpora } from './reference.mjs';

const [mode, output] = process.argv.slice(2);
if (!output || mode !== '--reference') throw new Error('usage: generate.mjs --reference <output.json>');
writeFileSync(output, JSON.stringify({ node: process.version, ...referenceCorpora() }));
