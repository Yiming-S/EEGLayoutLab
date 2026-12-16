/**
 * The example plugins' fixtures of the browser tier (plan 0006, slice 12; `helpers/plugin-fixtures.mjs`): the three
 * examples must be offered as the page offers plugins, the bvef cap is read and written back with the bodies the
 * coordinate page sends, and the two evaluations are the page's own bodies for the converted design, with each
 * plugin's declared defaults, so the records the builder computes are the ones the page asks for under `--cache-only`.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { PLUGIN_API_VERSION } from '../lib/plugin-options.ts';
import { base64Bytes } from '../lib/coordinate-plugins.ts';
import {
  CAP_DIRECTORY, CAP_FILES, PLUGIN_FORMAT, PLUGIN_METRIC, PLUGIN_NOISE, capFiles, capReadBody, designExportBody, examplesOffered,
  pluginSubmissions,
} from './helpers/plugin-fixtures.mjs';

const checkout = resolve(import.meta.dirname, '../..');
const text = en => ({ en });
const capabilities = { actions: ['evaluate'], electrodes: { minimum: 8, maximum: 64 }, heads: ['ernie'] };
// The examples' declarations as `GET /api/extensions` lists them (1.0.0), their texts in English only.
const DECLARATIONS = {
  [PLUGIN_NOISE]: { api: '>=1.0.0,<2.0.0', calibration: 'marginal', capabilities, label: text('Distance-dependent noise (example)'),
    description: text('Electrodes d mm apart share a fraction rho exp(-d / L) of the variance.'), option_schema: {
      additionalProperties: false, type: 'object', properties: {
        length_mm: { type: 'number', minimum: 1, maximum: 200, default: 40, 'x-decimals': 1, 'x-label': text('Decay length'), 'x-unit': 'mm' },
        rho: { type: 'number', minimum: 0, maximum: 0.95, default: 0.5, 'x-decimals': 2, 'x-label': text('Shared fraction') } } } },
  [PLUGIN_METRIC]: { api: '>=1.0.0,<2.0.0', capabilities, label: text('Nearest-neighbour spacing (example)'),
    description: text('The distance from each electrode to its nearest neighbour.'), option_schema: {
      additionalProperties: false, type: 'object', properties: {
        scope: { type: 'string', enum: ['layout', 'region'], default: 'layout', 'x-label': text('Neighbours among') } } },
    outputs: { nearest_median_mm: { direction: 'none', label: text('Median'), unit: 'mm' },
      nearest_min_mm: { direction: 'max', label: text('Smallest'), unit: 'mm' } } },
  [PLUGIN_FORMAT]: { api: '>=1.0.0,<2.0.0', capabilities: {}, label: text('BrainVision-style electrodes (example)'),
    description: text('Cartesian electrodes and fiducials.'), read: true, write: true, suffixes: ['.bvef'], option_schema: {
      additionalProperties: false, type: 'object', properties: {
        fiducials: { type: 'string', enum: ['separate', 'inline'], default: 'separate', 'x-label': text('Fiducials written') },
        unit: { type: 'string', enum: ['mm', 'cm', 'm'], default: 'mm', 'x-label': text('Unit written') } } } },
};
const GROUPS = { [PLUGIN_NOISE]: 'noise_models', [PLUGIN_METRIC]: 'metrics', [PLUGIN_FORMAT]: 'coordinate_formats' };
const entry = (name, extra = {}) => ({ group: GROUPS[name], name, builtin: false, distribution: `eeglayoutlab-${name.replace('.', '-')}`,
  version: '1.0.0', status: 'ready', declaration: DECLARATIONS[name], ...extra });
const listing = plugins => ({ schema: 'eeglayoutlab-extensions/1', api_version: PLUGIN_API_VERSION, plugins: true, builtins: [],
  environments: [{ roles: ['evaluation', 'search'], plugins }] });
const ALL = listing(Object.keys(DECLARATIONS).map(name => entry(name)));

// A design as the service's read gives it: names and an electrode-coordinate-source/4 naming the format.
const design = {
  schema: 'eeg-electrode-design/1', coordinate_system: 'ernie_native_mm', unit: 'mm', name: 'cap16',
  xyz_mm: Array.from({ length: 16 }, (_, index) => [index - 8, 60 - index, 40 + index / 4]),
  region_indices: Array.from({ length: 16 }, (_, index) => (index < 8 ? 0 : 1)),
  electrode_names: Array.from({ length: 16 }, (_, index) => `E${index + 1}`),
  source_metadata: {
    schema: 'electrode-coordinate-source/4', format: 'extension/1',
    files: CAP_FILES.map(name => ({ name, sha256: '0'.repeat(64) })),
    coordinate_system: 'ernie_native_mm', unit: 'mm', coordinate_system_description: 'Registered onto Ernie.',
    region_index_base: 0, region_description: 'Zero-based regions, as the format plugin read them.', conversion: null,
    region_assignment: { method: 'file' },
    extension: {
      id: PLUGIN_FORMAT, code_sha256: 'e'.repeat(64), identity_sha256: 'f'.repeat(64), options: { fiducials: 'separate', unit: 'mm' },
      entry: { distribution: 'eeglayoutlab-example-bvef', version: '1.0.0', entry_point: 'eeglayoutlab_example_bvef:BrainVisionElectrodes',
        code: { eeglayoutlab_example_bvef: 'c'.repeat(64) }, distributions: {}, declaration_sha256: 'd'.repeat(64) },
    },
  },
};

void test('the three examples must be offered as the page offers plugins, each missing one named', () => {
  const { plugins, formats } = examplesOffered(ALL);
  assert.deepEqual(plugins.noise.map(plugin => plugin.name), [PLUGIN_NOISE]);
  assert.deepEqual(plugins.metrics.map(plugin => plugin.name), [PLUGIN_METRIC]);
  assert.deepEqual([formats.readers, formats.writers].map(list => list.map(format => format.name)), [[PLUGIN_FORMAT], [PLUGIN_FORMAT]]);
  assert.throws(() => examplesOffered(listing([entry(PLUGIN_NOISE), entry(PLUGIN_FORMAT)])), /\(metric example\.nearest_spacing\)/);
  assert.throws(() => examplesOffered(listing([entry(PLUGIN_NOISE), entry(PLUGIN_METRIC), entry(PLUGIN_FORMAT, { status: 'disabled', reason: 'not_enabled' })])),
    /\(reader example\.bvef, writer example\.bvef\)/);
  assert.throws(() => examplesOffered({ ...ALL, plugins: false }), /noise model example\.distance_noise, metric/);
  // In the service's own data directory, never the default one by accident (the review of slice 12, L1).
  assert.throws(() => examplesOffered(undefined),
    /install them into the computing interpreter and enable them in the service's data directory \(EEGLAYOUTLAB_DATA_DIR=/);
});

void test('the cap is read with its exact bytes and the design written back, each with the format\'s defaults', async () => {
  const files = await capFiles(checkout);
  assert.deepEqual(files.map(file => file.name), ['cap16.bvef', 'cap16_fiducials.bvef']);
  const body = capReadBody(files);
  assert.deepEqual(Object.keys(body), ['reader', 'options', 'files']);
  assert.equal(body.reader, PLUGIN_FORMAT); assert.deepEqual(body.options, {});
  for (const [index, file] of body.files.entries()) {
    assert.equal(file.name, CAP_FILES[index]);
    assert.equal(Buffer.from(file.bytes_base64, 'base64').toString('utf8'), Buffer.from(files[index].bytes).toString('utf8'));
  }
  assert.match(Buffer.from(body.files[0].bytes_base64, 'base64').toString('utf8'), /<BrainVisionElectrodes Version="1.0" Unit="cm">/);
  // Bytes as they are, a BOM and CR LF line ends included.
  const directory = await mkdtemp(join(tmpdir(), 'plugin-fixtures-'));
  try {
    await mkdir(join(directory, CAP_DIRECTORY), { recursive: true });
    const odd = Uint8Array.from([0xef, 0xbb, 0xbf, 0x3c, 0x61, 0x3e, 0x0d, 0x0a]);
    for (const name of CAP_FILES) await writeFile(join(directory, CAP_DIRECTORY, name), odd);
    const read = await capFiles(directory);
    assert.deepEqual(read.map(file => [...file.bytes]), [[...odd], [...odd]]);
    assert.equal(capReadBody(read).files[1].bytes_base64, base64Bytes(odd));
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
  assert.deepEqual(designExportBody(design), { writer: PLUGIN_FORMAT, options: {}, design });
});

void test('the two evaluations are the page\'s bodies for the converted design, with each plugin\'s defaults', () => {
  const { plugins } = examplesOffered(ALL);
  const { noise, metric } = pluginSubmissions(design, plugins);
  for (const body of [noise, metric]) {
    // The page sends a design with names and a source as a submission: the names and the source are kept.
    assert.equal(body.schema, 'design-submission/1');
    assert.deepEqual(body.electrode_names, design.electrode_names);
    assert.deepEqual(body.source_metadata, design.source_metadata);
    assert.deepEqual(Object.keys(body.request.design), ['schema', 'coordinate_system', 'unit', 'name', 'xyz_mm', 'region_indices']);
    assert.equal(body.request.action, 'evaluate'); assert.equal(body.request.radius_mm, 6); assert.equal(body.request.seed, 42);
    for (const left of ['conductivity_scenario', 'robustness', 'data_prior', 'min_spacing_mm']) assert.equal(left in body.request, false, left);
  }
  assert.deepEqual(noise.request.noise_model, { kind: 'plugin', id: PLUGIN_NOISE, options: { length_mm: 40, rho: 0.5 } });
  assert.equal('extension_metrics' in noise.request, false);
  assert.equal('noise_model' in metric.request, false);
  assert.deepEqual(metric.request.extension_metrics, [{ id: PLUGIN_METRIC, options: { scope: 'layout' } }]);
  // A design outside a plugin's electrode bounds cannot be sent, and says which.
  const small = { ...design, xyz_mm: design.xyz_mm.slice(0, 4), region_indices: design.region_indices.slice(0, 4), electrode_names: design.electrode_names.slice(0, 4) };
  assert.throws(() => pluginSubmissions(small, plugins), /The noise plugin cannot be sent: electrodes/);
});
