/**
 * The example plugins in the browser tier (plan 0006, slice 12): what `build-browser-fixtures.mjs --plugins` asks a
 * writable service to compute, and what `check-plugins-browser.mjs` then submits from the page under `--cache-only`.
 *
 * - The three examples of `examples/plugins` must be offered as the page offers plugins (`pluginOffer`,
 *   `formatOffer` of `GET /api/extensions`): the noise model and the metric to a coordinate evaluation, the format as
 *   a reader and a writer (`examplesOffered`).
 * - The conversion reads the bvef example's own cap (`CAP_FILES`, a head frame in cm with its fiducials apart) as the
 *   import page sends it (`readBody`), and writes the design back as the export panel does (`exportBody`).
 * - The two evaluations are the bodies the coordinate page sends for the converted design with the example noise
 *   model, or with independent noise and the example metric, each with its defaults (`pluginSubmissions`): the page's
 *   own `pluginRequest` and `designSubmission`, so the cached record is the one the page asks for.
 */
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { exportBody, formatOffer, readBody } from '../../lib/coordinate-plugins.ts';
import { designSubmission } from '../../lib/design-decision.ts';
import { pluginOffer, pluginRequest } from '../../lib/plugin-conditions.ts';

export const PLUGIN_NOISE = 'example.distance_noise';
export const PLUGIN_METRIC = 'example.nearest_spacing';
export const PLUGIN_FORMAT = 'example.bvef';
export const CAP_DIRECTORY = 'examples/plugins/bvef-format/tests/fixtures';
export const CAP_FILES = Object.freeze(['cap16.bvef', 'cap16_fiducials.bvef']);

/**
 * The page's offers of `document` (a `GET /api/extensions` answer), when it offers the three examples; else an error
 * naming what is missing.
 * @param {unknown} document
 */
export function examplesOffered(document) {
  const plugins = pluginOffer(document), formats = formatOffer(document);
  const missing = [
    ...(plugins.noise.some(plugin => plugin.name === PLUGIN_NOISE) ? [] : [`noise model ${PLUGIN_NOISE}`]),
    ...(plugins.metrics.some(plugin => plugin.name === PLUGIN_METRIC) ? [] : [`metric ${PLUGIN_METRIC}`]),
    ...(formats.readers.some(format => format.name === PLUGIN_FORMAT) ? [] : [`reader ${PLUGIN_FORMAT}`]),
    ...(formats.writers.some(format => format.name === PLUGIN_FORMAT) ? [] : [`writer ${PLUGIN_FORMAT}`]),
  ];
  if (missing.length) {
    throw new Error(`The service does not offer the example plugins (${missing.join(', ')}): install them into the computing `
      + "interpreter and enable them in the service's data directory (EEGLAYOUTLAB_DATA_DIR=<its data directory> python "
      + 'scripts/plugin_examples.py install --python <interpreter> --wheels <dir> --enable).');
  }
  return { plugins, formats };
}

/**
 * The bvef example's cap, as the import page reads files: each name with its exact bytes.
 * @param {string} root The checkout or scientific root holding `examples/plugins`.
 */
export async function capFiles(root) {
  return Promise.all(CAP_FILES.map(async name => ({ name, bytes: new Uint8Array(await readFile(join(root, CAP_DIRECTORY, name))) })));
}

/** `POST /api/coordinates/read`'s body for the cap, with the reader's defaults. */
export const capReadBody = files => readBody(PLUGIN_FORMAT, {}, files);

/** `POST /api/coordinates/export`'s body for `design`, with the writer's defaults. */
export const designExportBody = design => exportBody(PLUGIN_FORMAT, {}, design);

/**
 * The bodies the coordinate page sends to evaluate `design` at its defaults (radius 6 mm, seed 42, minimum spacing
 * 4 mm): `noise` with the example noise model, `metric` with independent noise and the example metric, each plugin
 * with its declared defaults.
 * @param {{ xyz_mm: number[][] }} design
 * @param {ReturnType<typeof pluginOffer>} offer
 */
export function pluginSubmissions(design, offer) {
  const context = { action: 'evaluate', electrodes: design.xyz_mm.length, scenario: false, robustness: false, dataPrior: false };
  const noise = pluginRequest({ noise: { id: PLUGIN_NOISE, options: {} }, metrics: [] }, offer, context);
  const metric = pluginRequest({ noise: null, metrics: [{ id: PLUGIN_METRIC, options: {} }] }, offer, context);
  if (!noise.ok) throw new Error(`The noise plugin cannot be sent: ${noise.reason}`);
  if (!metric.ok) throw new Error(`The metric plugin cannot be sent: ${metric.reason}`);
  return {
    noise: designSubmission(design, 'evaluate', 6, 42, undefined, undefined, false, undefined, undefined, noise.members),
    metric: designSubmission(design, 'evaluate', 6, 42, undefined, undefined, false, undefined, undefined, metric.members),
  };
}
