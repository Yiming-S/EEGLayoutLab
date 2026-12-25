# Plugins

A plugin adds a noise model, a layout metric or a coordinate format to EEGLayoutLab without changing its code. It is a Python distribution of its own, installed into the interpreter that computes and enabled there by you. The plugin interface first shipped, provisional, in 0.5.0, and is frozen from EEGLayoutLab 1.0.0; its version, `eeglayoutlab.plugins.API_VERSION`, is `1.0.0` (see [Versions](#versions)). The design and its reasons are in [design 0006](design/0006-plugin-api.md).

Plugins need macOS or Linux. Their discovery, enablement, workers and conformance kit use POSIX file locks, process groups and inherited descriptors, so native Windows is not supported (WSL2 follows the Linux steps, untested).

## The three groups

A distribution declares its plugins as entry points in one of three groups. The entry point's name is the plugin's name: lower-case words of `[a-z][a-z0-9_]*` joined by dots, at least two, at most 64 characters, such as `example.distance_noise`. Each entry point names a class.

| Group | Adds | Methods | Where it is used |
| --- | --- | --- | --- |
| `eeglayoutlab.noise_models` | A physical covariance of electrode noise, under which a layout is localized | `covariance(scene)`, `describe()` | A coordinate evaluation on Ernie (`action: "evaluate"`) |
| `eeglayoutlab.metrics` | Scalar outputs of its own, computed from an evaluated layout | `compute(layout)`, `describe()` | A coordinate evaluation on Ernie (`action: "evaluate"`) |
| `eeglayoutlab.coordinate_formats` | A reader of text files into head points, a writer of a design into text files, or both | `read(files)`, `write(design)` | `eeglayoutlab design --reader`, `eeglayoutlab export --writer`, the Python API, the coordinate import page |

**What a plugin changes.**

- A noise plugin is an input, as choosing `brain_background` is. It changes the localization scores alone (`localization_relative`, `median_mm`, `p90_mm` and their reference values). The field and sensitivity scores (`field_relative`, `field_absolute`, `reference_field_absolute`, `sensitivity_tail`) are those of the same request under independent noise.
- A metric adds its declared outputs to the result and changes nothing else. Its outputs are not Pareto objectives.
- No plugin replaces a scoring algorithm, a search objective or the search's pruning.
- A format is used only when you choose it; its suffixes only suggest it for a file. Its points go through the same unit conversion, registration onto Ernie, projection and checks as the built-in imports.

**Where noise and metric plugins may be used.** A layout of 8 to 64 electrodes on Ernie, with `action: "evaluate"` and none of `conductivity_scenario`, `head_id`, `robustness` or `data_prior`. The radius search, `perturb`, robustness studies, the electrode editor and signal simulation take no plugin. A plugin may narrow this further in its `capabilities` (for example, 32 to 64 electrodes), never widen it. One evaluation may select one noise plugin and up to 8 metric plugins, from one distribution or several.

## Writing a plugin

The public interface is the module `eeglayoutlab.plugins`, under its `__all__`; no other module of `eeglayoutlab` is public to a plugin.

- `API_VERSION`;
- the protocols `NoiseModel`, `LayoutMetric`, and `CoordinateFormat` (a reader is a `CoordinateReader`, a writer a `CoordinateWriter`);
- the values a plugin receives or returns: `NoiseScene`, `EvaluatedLayout`, `HeadPoints` and `TextFile`;
- the errors `PluginError` and `PluginOptionError` (a `ValueError`).

The module imports only the standard library and NumPy and sets nothing when it is imported. Its docstrings, and those of each protocol and value, are the reference for what each member holds.

**The class.** A plugin class matches its group's protocol by structure; it need not subclass it. Its declaration is plain class attributes:

- `api`: the range of interface versions it accepts, such as `'>=1.0.0,<2.0.0'`;
- `label` and `description`: `{'en': ..., 'zh-CN': ...}`, English required (at most 80 and 500 UTF-16 units);
- `option_schema`: its options (below);
- `capabilities`: `{}`, or a narrowing of `actions` (`["evaluate"]`), `heads` (`["ernie"]`) and `electrodes` (`{"minimum", "maximum"}` within 8–64). `{}` means these bounds of 1.0, not whatever a later host allows: if a 1.x version lets plugins into more actions or heads, a plugin is used there only when its `capabilities` name them. `"ernie"` is the head of the Python API's `head_id=None`, not `ernie_xh`;
- a noise model's `calibration`, a metric's `outputs`, a format's `suffixes`.

The host reads the distribution, its version and the entry point's target from the installed metadata; a plugin cannot state them. A module that reads files of its own lists them in `RESOURCES` and reads them through `importlib.resources`.

```python
import numpy as np
from eeglayoutlab.plugins import NoiseScene

class DistanceNoise:
    api = '>=1.0.0,<2.0.0'
    label = {'en': 'Distance-dependent noise', 'zh-CN': '随距离衰减的噪声'}
    description = {'en': 'Electrodes d mm apart share a fraction rho exp(-d / L) of the variance.'}
    option_schema = {'type': 'object', 'additionalProperties': False, 'properties': {
        'rho': {'type': 'number', 'minimum': 0, 'maximum': 0.95, 'x-decimals': 2, 'default': 0.5,
                'x-label': {'en': 'Shared fraction', 'zh-CN': '共享比例'}}}}
    capabilities = {}
    calibration = 'marginal'

    def __init__(self, options):
        self.rho = options['rho']

    def covariance(self, scene: NoiseScene) -> np.ndarray:
        ...  # K x K, in V^2, with every diagonal element exactly scene.variance_v2 ('marginal')

    def describe(self):
        return {'model': 'exponential distance decay', 'rho': self.rho}
```

The complete example is [`examples/plugins/distance-noise`](../examples/plugins/distance-noise/), with its `pyproject.toml`, whose entry point is:

```toml
[project.entry-points."eeglayoutlab.noise_models"]
"example.distance_noise" = "eeglayoutlab_example_distance_noise:DistanceNoise"
```

A plugin does not name `eeglayoutlab` as a pip dependency: it is installed into an interpreter that already runs EEGLayoutLab (the Conda environment's package, or in a checkout the checkout itself, which `scripts/bootstrap_runtime.py` installs editable into the managed runtime), and where that copy is not installed under the name `eeglayoutlab`, pip would try to install a second one.

**Options.** `option_schema` is a subset of JSON Schema: an object with `additionalProperties: false` and at most 16 scalar properties. Each property has a `type`, a `default` and an `x-label` (`{'en', 'zh-CN'}`), and may have an `x-description`.

| Type | Keywords | A value |
| --- | --- | --- |
| `number` | `minimum`, `maximum`, `enum`, `x-decimals` (0–12), `x-unit` | A finite number with at most `x-decimals` decimals |
| `integer` | `minimum`, `maximum`, `enum`, `x-unit` | A safe integer, \|n\| ≤ 2^53 − 1 (`3.0` is 3) |
| `string` | `enum` (1–32 values), `x-enum-labels` | One of the listed values; no free text |
| `boolean` | | `true` or `false` |

A declaration whose defaults or enum values break their own property is refused. Options are made canonical before anything runs: every declared option, defaults filled in, sorted by name, numbers as `JSON.stringify` writes them (`-0` is `0`). The plugin is constructed with these canonical values (`int` for an integer, `float` for a number), never with the values as submitted, so two submissions with one canonical form compute the same thing. The command line, the service, the web app and the Python API share this canonical form.

**Life in a job.** The host constructs the class once per job, as `Plugin(options)`, with a read-only mapping. A noise model's `covariance` is called for the standard64 reference (`scene.is_reference`), then for the candidate (one call serves both when the candidate is the reference). A metric's `compute` is called once, after the nominal scores, with `layout.seed` for any random draw it makes. An instance keeps nothing from one call to the next: every result depends only on the options and that call's inputs. `PluginOptionError` refuses the options; any other exception fails the job.

**What the host checks.**

- A covariance must be K × K, finite, symmetric (within 1e-9 σ²) and positive definite once the common reference is removed. Its declared `calibration` is checked: `marginal` keeps every electrode's variance at σ² on every call; `contrast_power` keeps the trace after the reference is removed at (K − 1)σ² at the reference; `changes_power` keeps neither, and the record says so.
- A metric gives exactly its declared outputs (1–16, each with a label, a unit and a direction `max`, `min` or `none`), each a finite number or `None`.
- `describe()` gives a small JSON mapping (at most 4 levels, 64 values, strings of at most 256 UTF-16 units) that names no path.
- A reader gives `HeadPoints` of 1 to 4096 named points in `mm`, `cm` or `m`, in Ernie's native frame or in a head frame with `NAS`, `LPA` and `RPA`; the design must then have 8 to 64 electrodes. A writer gives a list or tuple of 1 to 16 `TextFile`s of at most 64 KiB of UTF-8, each a plain file name (no directory, no `..`, no leading dot, no control or direction character, at most 255 UTF-8 bytes), names distinct as a case-insensitive file system (APFS) compares them: `ß`, `ẞ` and `ss` are one name.
- Values the plugin receives are read-only copies, never the host's arrays.

**The contract.** A plugin imports only the standard library, `eeglayoutlab.plugins`, its own distribution and other installed distributions (one that is itself a selected plugin's too: such plugins may be selected together); its own modules are pure Python; it reads files only through its declared resources, and uses no environment variable, network, process, clock or global random state. The resolver reports a plugin that does not keep it, the worker checks the origin of every module imported while the plugin runs, and the kit audits its calls. A module that a distribution the plugin depends on, or one of the runtime, imports of its own accord (an optional import inside a library) is not counted against the plugin and is not entered in its identity; what the plugin's own code imports is. These checks are diagnostics for plugins that cooperate, not enforcement (see [Safety](#safety)).

## Installing and enabling

A plugin runs in the interpreter that computes, never in the web service's own process. Install it with that interpreter's pip, then enable it:

```bash
eeglayoutlab plugins                       # each interpreter that computes, and the plugins it has
PYTHON=...                                 # the interpreter it names
"$PYTHON" -m pip install my-eeg-plugin
eeglayoutlab plugins enable my-eeg-plugin
eeglayoutlab plugins check my-eeg-plugin
```

- **The interpreters.** The service and the command line evaluate with the evaluation interpreter and search with the search interpreter ([command line](command-line.md)): in a checkout, the managed runtime (`.runtime/simnibs-4.6.0/bin/python`, else `.runtime/compute-linux-64/bin/python`) for both; in an installed Conda environment, its own `bin/python`. When the two are one executable they are one environment. Noise and metric plugins are offered from the evaluation interpreter, and coordinate formats run there too, so install a plugin that evaluations, readers or writers use into the evaluation interpreter that `eeglayoutlab plugins` lists. `--python PATH` on `evaluate`, `search`, `design` or `export` (like `EEG_COMPUTE_PYTHON`) replaces the search interpreter only: where the root has a managed runtime, evaluations, readers and writers keep running in it; in the installed Conda form, or a root without one, the evaluation interpreter is that same `--python` interpreter. On `plugins`, `--python PATH` names the one interpreter to list, enable or check, labelled with the roles it has for the root: `(search)` where the root has a managed runtime, which stays the evaluation interpreter, else `(evaluation, search)`.
- **`eeglayoutlab plugins [--refresh]`** lists every entry point of the three groups in each environment with its status, `ready`, `disabled` or `refused`, and a reason code. The answers are kept in a catalog in the data directory and read again where the environment changed; `--refresh` reads everything again.
- **`eeglayoutlab plugins enable DISTRIBUTION`** enables the distribution in each environment that has it, bound to its version, its installed location and the directory it was installed from. Enabling is your consent to run its code: an entry point of a distribution that is not enabled is listed from metadata and never imported. An upgrade or a reinstall elsewhere shows it `disabled` (`changed`) until you enable it again, and an environment where it was never enabled shows it `disabled` (`not_enabled`); an editable install stays enabled while its code changes.
- **`eeglayoutlab plugins disable DISTRIBUTION`** disables it in each environment.
- **`eeglayoutlab plugins check DISTRIBUTION [GROUP NAME]`** runs the conformance kit (below) in the plugin's environment. `GROUP` is `noise_models`, `metrics` or `coordinate_formats`, without the entry-point group's `eeglayoutlab.`.
- **`--data-dir D`** names the data directory (`EEGLAYOUTLAB_DATA_DIR`, else the platform's), where the enablement (`extensions/enabled.json`, per environment) and the catalog (`extensions/catalog.json`) are. Both are configuration, in no key.
- **`eeglayoutlab serve --no-plugins`** lists and offers no plugin, whatever is enabled.
- **`eeglayoutlab doctor`** reports the plugins of each interpreter, the plugins the interpreters disagree on, and the path files (`.pth`) whose `import` lines run code in every interpreter of an environment. Other startup hooks, such as `sitecustomize` and `usercustomize`, are not reported.

Exit status of `plugins`: 0; 1 when an environment cannot be probed, the enablement cannot be written, or a check fails; 2 for a usage error or a request that cannot be done, with its reason (`not_installed`, `no_entry_points`, `not_an_entry`, `metadata`, `not_enabled`, `changed`, `enablement_unreadable`).

**Statuses.** `disabled`: `not_enabled`, or `changed` since it was enabled. `refused`: `duplicate` (two entries of one group and name, both refused, enabled or not), `name`, `metadata`, `resolution` (the resolver refuses its imports), `load` (its import raised), `origin` (it loaded code it may not), `changed_during_probe`, `declaration` (with the code and where), `timeout` (30 s to load), `probe_failed`.

**The Python API** loads an enabled plugin in your own process, with the worker's checks, as long as the interpreter you run it in has the plugin installed and enabled for that interpreter's environment. In a checkout, `.venv` sees the managed runtime's packages but is an environment of its own: enable the plugin for it with `eeglayoutlab plugins enable --python .venv/bin/python DISTRIBUTION`.

## Using a plugin

**The web app.** On the coordinate page and `/decision`, the evaluation conditions offer the ready noise and metric plugins of the evaluation interpreter after the built-ins, with a form for their options (a number field with its range, step and unit, a select, a checkbox). A plugin's labels are shown in the page's language, else in English. The noise choice says "localization only". A plugin and a conductivity scenario, robustness or a data prior exclude each other. The import page offers reader plugins and the exports writer plugins, each by explicit choice.

**The command line.**

```bash
eeglayoutlab evaluate --design my-layout.json --radius 6 --seed 42 \
  --noise-plugin example.distance_noise --noise-options '{"rho": 0.3}' \
  --metric example.nearest_spacing --metric-options example.nearest_spacing '{"scope": "region"}' \
  --out-dir runs/
eeglayoutlab design cap.bvef cap_fiducials.bvef --reader example.bvef --out cap.json
eeglayoutlab export cap.json --writer example.bvef --writer-options '{"unit": "cm"}' --out-dir files/
```

`--metric` may be repeated, up to 8 metrics. `--reader` does not go with `--unit`, nor `--writer` with `--format` or `--labels`. A plugin that cannot be used fails its request before anything runs, and one that fails once it runs fails it too: the request's error file names the reason, and the command exits 1. A format plugin that cannot be used refuses `design` or `export` (exit 2).

**The Python API.**

```python
from eeglayoutlab import api

design = api.read_coordinates('examples/01-standard64/standard64-labels.tsv')
result = api.evaluate_design(design,
                             noise_model={'kind': 'plugin', 'id': 'example.distance_noise', 'options': {'rho': 0.3}},
                             extension_metrics=[{'id': 'example.nearest_spacing'}])
print(result['schema'], result['extension_metrics'])
```

See the [Python API](python-api.md) for `reader` and `writer` and for what each call raises.

**HTTP.** A request selects a noise plugin as `noise_model: {"kind": "plugin", "id": NAME, "options": {...}}` and metrics as `extension_metrics: [{"id": NAME, "options": {...}}]`. `GET /api/extensions` lists the built-ins and the plugins of each interpreter, and `POST /api/coordinates/read` and `/export` run a format ([API formats](../contracts/api-formats.md)).

## Records, identity and caching

**Records.** An evaluation that selects a plugin is a format of its own: its result is `design-evaluation/3` and its identity `design-evaluation-cache/3`. An evaluation that selects none stays `design-evaluation/2`, unchanged. EEGLayoutLab 0.5 reads `/1` to `/3`; 0.4 refuses a `/3` record by its schema. A `/3` result records, in `provenance.extensions`, each plugin's identity entry, its checked declaration and its `describe()`, and puts a metric's values in `extension_metrics`. A bundle names the plugins to install under `reproduction.plugins`. With the plugin absent, disabled or at another version, such a record is still listed, labelled from its stored declaration, opened, compared as saved, exported and cited, but never recomputed and never a cache hit.

**Identity.** For each selected plugin, the identity holds `{distribution, version, entry_point, code, distributions, declaration_sha256}`: the distribution's normalized name and version, the entry point's target, the SHA-256 of each of its own modules and declared resources, the versions and builds of the distributions its modules import (an editable or locally modified one by the digests of its files), and the SHA-256 of its declaration. The request holds its canonical options. So any of these changes the key: one byte of a plugin module or resource, its version, its entry point's target, a dependency's version or build, its declaration, an option value. Installing, removing, enabling, disabling or updating a plugin that a request does not select changes no key. The service reads a selected plugin's identity again from its files before each lookup and again before it publishes a result, so a plugin changed on disk is never served from an older record. One limit: a dependency installed from an index or a wheel is known by its version and its wheel tags (a Conda package by its version and build, one installed from an archive's address by the archive's digest), not by its files, so editing its installed files in place changes no key, and a result stored before the edit is still served. Reinstall a dependency you change, or install it editable or from a directory, which are known by their files.

**Formats are not in the evaluation key.** A design read by a plugin records the conversion in its `source_metadata` (`electrode-coordinate-source/4`: the plugin's identity entry, its canonical options and the SHA-256 of each input file), outside the request. Equal canonical requests share one result however their coordinates were read.

**The Python API** forms no key and keeps no record: each result names the identity it loaded. A plugin changed on disk after its import fails later calls in that process (`PluginRunError`, reason `changed`); a new process loads the code as it is then.

## Limits and refusals

| What | Limit |
| --- | --- |
| A plugin's name | `[a-z][a-z0-9_]*` parts joined by dots, at least two, ≤ 64 characters |
| Options | ≤ 16 properties; an enum 1–32 values; `x-decimals` 0–12; a unit ≤ 32 UTF-16 units |
| Texts | A label ≤ 80, a description ≤ 500 UTF-16 units; English required, Chinese optional; no text, unit or string enum value names a path (a backslash, or a word that begins with `/`, `~`, `./`, `../`, `file:` or a drive letter, or holds two `/`; a web address and `~` before a digit, as in `~1 µV`, are text), nor the home directory, else the plugin is refused (`declaration`: `text`, `unit`, `enum`) |
| Declaration | ≤ 32,768 UTF-16 units in all |
| Metrics | 1–16 outputs a metric; ≤ 8 metric plugins an evaluation |
| A probe's load | 30 s an entry |
| A format | 30 s in its worker; 1–16 input files of ≤ 64 KiB; 1–16 written files of ≤ 64 KiB; on HTTP, bodies of ≤ 1.5 MiB (read) and 1 MiB (export) |

**Before anything runs** (HTTP 400 `invalid_request`; on the command line, the request's failure with its error file, exit status 1; `PluginSelectionError`, a `ValueError`, in the API; the message names the reason, the plugin and the interpreter's role, never a path): `plugins_off` (`serve --no-plugins`), `host_mismatch` (the service's `eeglayoutlab.plugins` is not the code tree's), `unavailable` (the interpreter cannot be probed), `missing`, `duplicate`, `disabled`, `refused`, `bounds` (an action, head, electrode count or condition outside where it may be used), `options`; for a format also `not_a_reader` and `not_a_writer`.

**While it runs** (the job fails and writes no record; exit status 1; `PluginRunError` in the API): `not_enabled`, `changed`, `origin`, `load`, `invalid_options`, `plugin_failed`, `invalid_covariance`, `calibration`, `invalid_describe`, `invalid_outputs`; for a format also `invalid_points`, `invalid_files`, `timeout` and `worker_failed`. For a format nothing is stored either way: on HTTP its read or export answers 400, the command line exits 1; the Python API runs it in your process, so `timeout` and `worker_failed`, which come from its worker, arise only in the command line and the service, and the API raises what [the Python API](python-api.md) lists. A plugin's own message and traceback go only to the job's local diagnostics, since they may hold paths.

## The conformance kit

`eeglayoutlab.plugins.testing` holds plain functions that raise `AssertionError` naming the rule that failed, for a plugin's own tests:

- for a plugin class: `check_api_range`, `check_declaration`, `check_noise_model`, `check_metric` and `check_format` (the declaration; the values, with the host's own checks, on the layouts within the plugin's declared electrodes m–n: the standard64 layout when n is 64, and four random layouts of 8, 16, 37 and 64 electrodes, each size brought within the range, so that a plugin of 32 to 32 electrodes is computed on four random layouts of 32; a check computed on no layout fails; the same bytes when the calls are reversed or repeated; a format's file names, round trips and refusal of malformed input). Each, except `check_api_range`, takes the entry point's name by keyword only: `check_declaration(plugin, group, name='example.distance_noise')`, `check_metric(plugin, name=...)`;
- for an installed entry: `resolver_report`, `check_resolution`, `audit` (the calls under an audit hook), `check_fresh_processes` (the same bytes in fresh processes under three `PYTHONHASHSEED`s) and `check_distribution(distribution, group=None, name=None)` (all of it, in a fresh process; `group` and `name` together select one entry, as `GROUP NAME` does on the kit's command line, and half of them is a `TypeError`);
- `Finding`, what `audit` gives, and the tuples `FINDING_CODES` and `CHECKS`, the names it and the kit's answer use (below).

**The audit.** `with audit(DISTRIBUTION, GROUP, NAME) as found:` runs its block under an audit hook and raises `AssertionError` at its end when the plugin did anything its identity does not name. `found` is then a list of `Finding`s, each a frozen value of `code` and `message` (what it was: a module or a file and whose it is, or an event and its arguments). `FINDING_CODES` are the codes:

| Code | What the plugin did |
| --- | --- |
| `import` | Loaded a module of `eeglayoutlab` other than `eeglayoutlab.plugins`, a module of its own that its code does not import by a statement, or a module of a distribution its identity does not name |
| `open` | Opened a file that is not one of its modules or declared resources, nor of the standard library or a distribution its identity names |
| `process` | Started a process |
| `network` | Made or used a socket |
| `native` | Loaded a native library |
| `environment` | Changed the environment |

The audit is a diagnostic for plugins that cooperate, not enforcement: a plugin can hide from it, and a clock or the global random state leaves no event.

**The kit's process.** `eeglayoutlab plugins check DISTRIBUTION` runs the whole kit on each enabled entry, prints one `kit <check>: ok` or `FAIL` line per check and `PASS` or `FAIL` for the entry, and exits 1 when one fails. A format that reads and does not write is checked on malformed input only, and its `PASS` line says so: its own tests give `check_format` valid files. The same kit runs as `python -m eeglayoutlab.plugins.testing [--answer-fd N] [--seconds S] DISTRIBUTION [GROUP NAME]`, which prints the same lines:

- `--answer-fd N` also writes its answer (below), one JSON line, to the file descriptor `N`, which the process that starts it passes open. A negative descriptor, or one that is not open, is a usage error, refused before anything runs.
- `--seconds S`, a positive number, is the time the whole run may take. The kit keeps 30 s of it for its answer and gives each of its three fresh processes what is left, at most 300 s each; a fresh process not started for want of time fails `processes` and `hash_seed` with that reason, and an entry reached once the time is spent gets `processes` alone, failed. Without `--seconds`, each fresh process has 300 s and the run no limit of its own. `plugins check` gives each entry 1200 s.
- Options are taken only as written: a prefix of one, such as `--sec`, is refused.
- Exit status: 0 when every check of every entry passed, 1 when one failed or the kit stopped, 2 for a usage error or an entry that is not installed.

**The answer**, `eeglayoutlab-plugin-kit/1`:

```json
{"schema": "eeglayoutlab-plugin-kit/1",
 "entries": [{"group": "metrics", "name": "example.nearest_spacing", "distribution": "eeglayoutlab-example-nearest-spacing",
              "version": "1.0.0",
              "checks": [{"check": "resolver", "passed": true, "message": "its entry is formed, and no breach is found"},
                         {"check": "load", "passed": true, "message": "..."}]}]}
```

- `schema`;
- `entries`: one for each entry checked, by group (as in [the three groups](#the-three-groups)), then by name: its `group`, `name`, `distribution` and `version`, its `checks` in the order they ran, and, for a format that reads and does not write, a `note`, which its `PASS` line adds;
- each check: `check`, its name; `passed`, `true` or `false`; `message`, what held or what failed, which may run over several lines;
- `error`, only when the kit gave no verdict (an entry that is not installed, exit 2; the kit stopped, exit 1), with `entries` empty.

`CHECKS` are the checks' names, in the order they run:

| Check | What holds when it passes |
| --- | --- |
| `resolver` | The resolver forms the entry and finds no breach of the contract (`check_resolution`) |
| `load` | The host loads it, with the worker's checks, as the Python API loads a plugin |
| `declaration` | `check_declaration`, and the declaration reads the same after the plugin ran |
| `values` | The host takes every value it gives on the kit's layouts, with each option set |
| `calls` | The same bytes when the calls are reversed on a second instance and repeated on the first |
| `names` | The host takes every file name a writer gives (formats only) |
| `round_trip` | What a format writes reads back as written (formats only) |
| `malformed` | A reader refuses malformed input (formats only) |
| `audit` | Its calls, under `audit`, did nothing its identity does not name |
| `processes` | The same bytes in fresh processes as in the kit's |
| `hash_seed` | One declaration digest under `PYTHONHASHSEED` 0, 1 and 2 and in the kit's process |

An entry lists the checks that ran: one that cannot run without an earlier one is left out, so a refused `resolver` or a failed `load` ends the entry's list. A declaration the host refuses as it loads the plugin ends it as a failed `declaration`, with no `load` before it. **A reader of the answer takes a check whose name it does not know as it takes the others**, by `passed` and `message`, and ignores members it does not know: a 1.x version may add checks and members ([Stability](stability.md)). `eeglayoutlab plugins check` reads it so.

## Examples

[`examples/plugins/`](../examples/plugins/README.md) holds one example for each group, MIT-licensed so that you can copy one to start a plugin (the rest of the repository is GPL-3.0-only): `distance-noise` (`example.distance_noise`, a noise model calibrated `marginal`), `nearest-spacing` (`example.nearest_spacing`, a metric with two outputs) and `bvef-format` (`example.bvef`, a reader and writer of a BrainVision-style electrode file). Each has its tests, fixtures and expected results. None is installed with EEGLayoutLab.

## Safety

- A plugin is Python code that runs with your rights, in processes started from the interpreter that computes: the probes that list and load it, the workers that evaluate and convert, the kit, and, for the Python API, your own process. The service process never imports a plugin.
- A process isolates a plugin's failures and hangs, but it is no sandbox. The resolver, the origin checks and the audit hook find common breaches of the contract in plugins that cooperate; they do not contain a plugin that does not. Install and enable only plugins you trust.
- The service installs, downloads and accepts no code, import target or executable declaration. Its routes need the session cookie and the same-origin checks of every computing route; no route, record or key holds a path.
- Enabling governs what is loaded through entry points. Python's own startup files (a path file's `import` lines) run in every interpreter of the environment and are outside the plugin system; `eeglayoutlab plugins` and `doctor` name them.

## Versions

`eeglayoutlab.plugins.API_VERSION` is a version line of its own, beside the package's version and the HTTP interface's. It is `1.0.0` from EEGLayoutLab 1.0: a minor version adds and a major version breaks. (EEGLayoutLab 0.5 had the provisional `0.1.0`.) A plugin declares the versions it accepts as `api`: comma-separated `>=`, `>`, `<=`, `<` and `==` clauses on `MAJOR.MINOR.PATCH`, such as `>=1.0.0,<2.0.0`. A plugin whose range excludes the running interface is refused (`declaration`, `api_incompatible`), and the refusal names the range to declare: a request that selects it is refused with `declaration api_incompatible >=1.0.0,<2.0.0` in its detail (the service, the command line and the Python API), and `eeglayoutlab plugins check` and the kit print the whole message. A plugin written for 0.5, with `>=0.1.0,<0.2.0`, needs `>=1.0.0,<2.0.0` and a new version. A record that a plugin of 0.5 computed is still listed, opened, compared and exported, and, under the default noise, taken by signal simulation: the declaration it stored is read as stored, its range not checked against the running interface. Give a plugin a new version when an option's default or an output's meaning changes.
