/** Bounded coordinate-file declarations, independent of scientific identities. */
const common = ['schema', 'format', 'electrodes_file', 'coordsystem_file', 'coordinate_system', 'unit', 'coordinate_system_description', 'region_index_base', 'region_description'];
const conversionFields = ['method', 'mapping_id', 'input_coordinate_system', 'input_unit', 'max_surface_distance_mm'];
/** BIDS template coordinate systems accepted as MNI input. All are mapped with the SimNIBS MNI152NLin6Asym warp. */
export const MNI_COORDINATE_SYSTEMS = Object.freeze(['MNI152NLin6Asym', 'MNI152NLin6Sym', 'MNI152Lin', 'MNI152NLin2009aAsym', 'MNI152NLin2009aSym',
  'MNI152NLin2009bAsym', 'MNI152NLin2009bSym', 'MNI152NLin2009cAsym', 'MNI152NLin2009cSym', 'MNI305', 'MNIColin27', 'IXI549Space', 'ICBM452AirSpace', 'ICBM452Warp5Space']);
export const LABEL_CAP = 'EEG10-20_extended_SPM12';
export const MNI_IMPORT_LIMIT_MM = 10;
/** Head-frame coordinates registered onto Ernie's scalp by their landmarks (see webapp/lib/head-registration.ts). */
export const HEAD_REGISTRATION_METHOD = 'head-landmarks-surface/1';
export const HEAD_REGISTRATION_LIMIT_MM = 10;
export const MONTAGE_FORMATS = Object.freeze(['mne-elc/1', 'eeglab-sfp/1']);
const headConversionFields = ['method', 'mapping_id', 'input_coordinate_system', 'input_unit', 'landmark_source', 'scale', 'rotation_deg',
  'max_landmark_residual_mm', 'max_surface_distance_mm', 'iterations'];
const text = (value, max, multiline = false) => typeof value === 'string' && value.length <= max && value.trim() && !Array.from({ length: value.length }, (_, index) => value.charCodeAt(index)).some(code => (code < 32 && !(multiline && [9, 10, 13].includes(code))) || code === 127);
const fileName = name => text(name, 200) && !/[\\/]/.test(name) && !['.', '..'].includes(name);
const plain = value => Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const byCode = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const keys = (value, expected) => Object.keys(value).sort(byCode).join(',') === [...expected].sort(byCode).join(',');

function conversionValid(value, format) {
  if (!plain(value) || !keys(value, conversionFields) || typeof value.mapping_id !== 'string' || !/^[0-9a-f]{64}$/.test(value.mapping_id)) return false;
  if (format === 'bids-electrodes/1')
    return value.method === 'ernie-mni-scalp/1' && MNI_COORDINATE_SYSTEMS.includes(value.input_coordinate_system) && value.input_unit === 'mm' &&
      Number.isFinite(value.max_surface_distance_mm) && value.max_surface_distance_mm >= 0 && value.max_surface_distance_mm <= MNI_IMPORT_LIMIT_MM;
  return value.method === 'cap-labels/1' && value.input_coordinate_system === LABEL_CAP && value.input_unit === null && value.max_surface_distance_mm === null;
}

const finite = (value, low, high) => Number.isFinite(value) && value >= low && value <= high;

function headConversionValid(value) {
  return plain(value) && keys(value, headConversionFields) && value.method === HEAD_REGISTRATION_METHOD &&
    typeof value.mapping_id === 'string' && /^[0-9a-f]{64}$/.test(value.mapping_id) && text(value.input_coordinate_system, 64) &&
    ['mm', 'cm', 'm'].includes(value.input_unit) && ['coordsystem', 'file'].includes(value.landmark_source) &&
    finite(value.scale, 0.5, 2) && finite(value.rotation_deg, 0, 180) && finite(value.max_landmark_residual_mm, 0, 1000) &&
    finite(value.max_surface_distance_mm, 0, HEAD_REGISTRATION_LIMIT_MM) && Number.isInteger(value.iterations) && value.iterations >= 0 && value.iterations <= 1000;
}

function regionAssignmentValid(value) {
  if (!plain(value)) return false;
  if (value.method === 'file') return keys(value, ['method']);
  return value.method === 'balanced-spatial/1' && keys(value, ['method', 'region_count']) && [1, 2, 3, 4, 6].includes(value.region_count);
}

/**
 * `/3` records inputs `/1` and `/2` cannot: digitized head-frame coordinates registered by their landmarks, MNE `.elc` and
 * EEGLAB `.sfp` montage files, and regions assigned by the importer. `conversion` is null for an Ernie-native input.
 */
function v3Valid(value) {
  if (!keys(value, [...common, 'conversion', 'region_assignment']) || !regionAssignmentValid(value.region_assignment)) return false;
  const montage = MONTAGE_FORMATS.includes(value.format);
  if (!(montage || ['bids-electrodes/1', 'electrode-labels/1'].includes(value.format))) return false;
  if (!(montage || value.format === 'electrode-labels/1' ? value.coordsystem_file === null : fileName(value.coordsystem_file))) return false;
  if (value.conversion === null) return value.format !== 'electrode-labels/1';
  if (plain(value.conversion) && value.conversion.method === HEAD_REGISTRATION_METHOD) return value.format !== 'electrode-labels/1' && headConversionValid(value.conversion);
  return !montage && conversionValid(value.conversion, value.format);
}

/** `/4` (plan 0006, slice 10): a conversion by a coordinate-format plugin, with at most this many input files. */
export const EXTENSION_FORMAT = 'extension/1';
export const SOURCE_FILES_LIMIT = 16;
const v4Fields = ['schema', 'format', 'files', 'coordinate_system', 'unit', 'coordinate_system_description', 'region_index_base',
  'region_description', 'conversion', 'region_assignment', 'extension'];
const hex = value => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
const PLUGIN_NAME = /^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$/;
const OPTION_NAME = /^[a-z][a-z0-9_]*$/;

/**
 * A plugin's identity entry by the entry's own rules (`adapters/extensions/identity.py`; the Python checkers the
 * same): a normalized distribution name, a nonempty well-formed version, an entry point `module:attribute`, one or more
 * modules or resources of that distribution with their SHA-256, other distributions by their normalized names with
 * nonempty well-formed values. No string of it has a length of its own; its names and values hold at most
 * `ENTRY_UNITS` UTF-16 units in all, more than an entry from a probe (an answer of at most 64 MiB of UTF-8) can hold.
 */
const ENTRY_UNITS = 64 * 1024 * 1024;
const IDENTIFIER = '[A-Za-z_][A-Za-z0-9_]*';
const MODULE = new RegExp(`^${IDENTIFIER}(?:\\.${IDENTIFIER})*$`);
const ENTRY_POINT = new RegExp(`^${IDENTIFIER}(?:\\.${IDENTIFIER})*:${IDENTIFIER}(?:\\.${IDENTIFIER})*$`);
const DISTRIBUTION = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
/** A resource's path below its distribution's name: printable ASCII without a backslash, parts neither empty nor `.` or `..`. */
const RESOURCE_PATH = /^[ -[\]-~]+$/;
const LONE_SURROGATE = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/;
const wellFormed = value => typeof value === 'string' && value.length > 0 && !LONE_SURROGATE.test(value);

function resource(name, distribution) {
  const at = name.indexOf('/');
  if (at < 0 || name.slice(0, at) !== distribution) return false;
  const path = name.slice(at + 1);
  return RESOURCE_PATH.test(path) && !path.split('/').some(part => ['', '.', '..'].includes(part));
}

function entryValid(value) {
  if (!plain(value) || !keys(value, ['distribution', 'version', 'entry_point', 'code', 'distributions', 'declaration_sha256'])) return false;
  const { distribution, version, entry_point: target, code, distributions } = value;
  if (!(typeof distribution === 'string' && DISTRIBUTION.test(distribution) && wellFormed(version) && typeof target === 'string' &&
    ENTRY_POINT.test(target) && hex(value.declaration_sha256) && plain(code) && Object.keys(code).length > 0 && plain(distributions))) return false;
  if (!Object.entries(code).every(([name, digest]) => (MODULE.test(name) || resource(name, distribution)) && hex(digest))) return false;
  if (!Object.entries(distributions).every(([name, given]) => DISTRIBUTION.test(name) && name !== distribution && wellFormed(given))) return false;
  let units = distribution.length + version.length + target.length + 64;
  for (const name of Object.keys(code)) units += name.length + 64;
  for (const [name, given] of Object.entries(distributions)) units += name.length + given.length;
  return units <= ENTRY_UNITS;
}

const optionValue = value => typeof value === 'boolean' || (typeof value === 'string' && value.length <= 256) || (typeof value === 'number' && Number.isFinite(value));

function extensionValid(value) {
  if (!plain(value) || !keys(value, ['id', 'entry', 'code_sha256', 'identity_sha256', 'options'])) return false;
  const { id, options } = value;
  return typeof id === 'string' && id.length <= 64 && PLUGIN_NAME.test(id) && entryValid(value.entry) && hex(value.code_sha256) &&
    hex(value.identity_sha256) && plain(options) && Object.keys(options).length <= 16 &&
    Object.entries(options).every(([name, item]) => name.length <= 64 && OPTION_NAME.test(name) && optionValue(item));
}

function filesValid(value) {
  return Array.isArray(value) && value.length > 0 && value.length <= SOURCE_FILES_LIMIT &&
    value.every(item => plain(item) && keys(item, ['name', 'sha256']) && fileName(item.name) && hex(item.sha256)) &&
    new Set(value.map(item => item.name)).size === value.length;
}

const v4Valid = value => keys(value, v4Fields) && value.format === EXTENSION_FORMAT && filesValid(value.files) &&
  (value.conversion === null || headConversionValid(value.conversion)) && regionAssignmentValid(value.region_assignment) && extensionValid(value.extension);

/**
 * `/1` records an Ernie-native coordinate file. `/2` records a converted input:
 * an MNI coordinate file or a list of 10-05 electrode names, with the mapping that produced the Ernie coordinates.
 * `/4` records a conversion by a coordinate-format plugin: the files' names and SHA-256, the frame and regions as `/3`
 * records them, and the plugin's name, identity entry and canonical options.
 */
export function validateCoordinateSource(value) {
  if (plain(value) && value.schema === 'electrode-coordinate-source/4') {
    if (value.coordinate_system !== 'ernie_native_mm' || value.unit !== 'mm' || value.region_index_base !== 0 ||
        !text(value.coordinate_system_description, 2048, true) || !text(value.region_description, 1024, true) || !v4Valid(value))
      throw new Error('坐标来源说明格式无效');
    return structuredClone(value);
  }
  if (plain(value) && value.schema === 'electrode-coordinate-source/3') {
    if (value.coordinate_system !== 'ernie_native_mm' || value.unit !== 'mm' || value.region_index_base !== 0 ||
        !text(value.coordinate_system_description, 2048, true) || !text(value.region_description, 1024, true) || !fileName(value.electrodes_file) || !v3Valid(value))
      throw new Error('坐标来源说明格式无效');
    return { ...value, conversion: value.conversion && { ...value.conversion }, region_assignment: { ...value.region_assignment } };
  }
  const v2 = plain(value) && value.schema === 'electrode-coordinate-source/2';
  if (!plain(value) || !(v2 || value.schema === 'electrode-coordinate-source/1') || !keys(value, v2 ? [...common, 'conversion'] : common) ||
      !(value.format === 'bids-electrodes/1' || (v2 && value.format === 'electrode-labels/1')) ||
      value.coordinate_system !== 'ernie_native_mm' || value.unit !== 'mm' || value.region_index_base !== 0 ||
      !text(value.coordinate_system_description, 2048, true) || !text(value.region_description, 1024, true) || !fileName(value.electrodes_file) ||
      !(value.format === 'electrode-labels/1' ? value.coordsystem_file === null : fileName(value.coordsystem_file)) ||
      (v2 && !conversionValid(value.conversion, value.format)))
    throw new Error('坐标来源说明格式无效');
  return v2 ? { ...value, conversion: { ...value.conversion } } : { ...value };
}

/** The input files a coordinate source names, for display. */
export function coordinateSourceFiles(source) {
  if (source.schema === 'electrode-coordinate-source/4') return `${source.files.map(item => item.name).join(' + ')} · ${source.extension.id}`;
  const files = [source.electrodes_file, source.coordsystem_file].filter(Boolean).join(' + ');
  return source.conversion ? `${files} · ${source.conversion.input_coordinate_system} → Ernie` : files;
}
