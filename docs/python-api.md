# Python API

`eeglayoutlab.api` gives the calculations of the [command line](command-line.md), and the fMRI import of the web app, as Python functions. A call computes in your own process while you wait and returns a dictionary: the result a command-line run file holds under `result`, the design `eeglayoutlab design` writes, the files `eeglayoutlab export` writes. Use it from a script or a notebook when you want the numbers in Python rather than in files.

```python
from eeglayoutlab import api

design = api.read_coordinates('examples/01-standard64/standard64-labels.tsv', name='standard64')
result = api.evaluate_design(design)
print(result['schema'], result['nominal']['field_relative'])
```

The examples on this page run from the top directory of a source checkout, whose `examples/` they read.

## What it is for, and what it is not

- **In your process, synchronously.** A call starts no process and no worker, and returns when the calculation has ended. It gives the numbers that the command line's worker gives for the same request on the same interpreter.
- **No records and no cached results.** A call forms no request key, writes no record and looks up no stored result: the same call computes again. Keep a result by saving its dictionary, or use the command line, whose run files carry the request key and identity, or the web app, which keeps a record of each result.
- **No FEM.** A calculation that would need FEM is refused before anything is computed (`NeedsFEM`): new coordinates when the scalp-node table is not installed. `eeglayoutlab evaluate` computes them with FEM in the managed interpreter. A call never starts SimNIBS.
- **Not every workflow.** A study (`eeglayoutlab study`) is a loop over `evaluate_design` and is left to you. Signal simulation, the electrode editor and the head builders (personal heads from MRI) stay in the web app (`eeglayoutlab serve`) and on the command line. The API does not talk to a running service.

## What it needs

**The installed package.** `import eeglayoutlab.api` works in the Python that has EEGLayoutLab installed: the Conda environment of an [installation](installation.md), or `.venv/bin/python` in a source checkout. The calculations run in that Python, with its NumPy, SciPy and BLAS. The command line runs its workers in the managed interpreter when there is one ([command line](command-line.md)), so the two can differ in the last digits, as two machines do; on the same interpreter the numbers are equal.

**The data packages.** A call reads the [data packages](data-packages.md) where the application reads them: a package the scientific root holds is read there, every other one in the data directory (`EEGLAYOUTLAB_DATA_DIR`, else `~/Library/Application Support/EEGLayoutLab` on macOS and `~/.local/share/eeglayoutlab` on Linux). Set `EEGLAYOUTLAB_DATA_DIR` before the call when the packages are elsewhere. `eeglayoutlab data install` installs the default set, `base` and `scalp-node-table`.

| Call | Data packages |
| --- | --- |
| `evaluate_design` | `base` (else `MissingDataPackage('base')`). On Ernie, coordinates that are neither candidates of the forward bank nor the `standard64` reference also need `scalp-node-table` (else `NeedsFEM`); `conductivity_scenario` needs `scalp-node-table-<scenario>` and `scalp-node-table`; `head_id` needs `head-<id>`. With `robustness`, the cap re-placement trials need `scalp-node-table`; without it `robustness.replacement` has `status: "unavailable"`. |
| `search_layout` | `base`; `head_id`, and each head of `design_head_ids`, need `head-<id>`; a joint search needs at least two installed heads |
| `fit_data_prior` | `base` and `scalp-node-table` |
| `read_coordinates`, `place_on_ernie`, `export_coordinates`, `summarize_recording`, `project_fmri_peaks`, `project_fmri_volume` | None: they read the package's own resources (the Ernie–MNI mapping, the scalp surfaces, the atlas) |
| `rank_results`, `select_channels` | None |

`evaluate_design`, `search_layout` and `fit_data_prior` check for the forward bank (`base`) and the packages their request names before they load anything.

**The scientific root.** Every function that reads data or resources takes `root`. `None` (the default) is the command line's root: `EEG_REPOSITORY_ROOT` (an absolute path), else the checkout that holds the package; an installation without a checkout computes on the package and its resources. An empty `root` (`''`) is the same as `None`, as an empty `--root` and an empty `EEG_REPOSITORY_ROOT` are: never the working directory. A relative `root` is made absolute. A root that does not exist or is not a directory is refused with a `ValueError`. A root that holds another copy of the code, such as a second checkout, is refused with a `ValueError`, also when `EEG_REPOSITORY_ROOT` names it: the calculation runs the package you imported, and its result would name the code of the root. Name a root that holds no code, or the checkout of the package you imported.

## What a call does to your process

- **Importing sets nothing.** `import eeglayoutlab.api` imports only the standard library. It sets no environment variable, no flag of `sys`, no import path, logging or signal handler, and loads nothing of the service (pydantic, FastAPI, Starlette, uvicorn, `eeglayoutlab.server`).
- **The first calculation of each kind imports what its worker imports** (NumPy, SciPy and the modules of that calculation), so it takes longer. The modules stay imported.
- **Threads.** `evaluate_design`, `search_layout`, `summarize_recording` and `fit_data_prior` compute inside a thread limit (`threadpoolctl.threadpool_limits`), the thread count the command line's worker computes with: one for the evaluation and the EEG summary, two for a search, four for the data-prior fit. The limit is restored when the call returns or raises. While the call runs, the limit holds for the whole process, other threads included. threadpoolctl limits OpenBLAS, MKL and OpenMP; it does not see Apple's Accelerate, which numpy's pip wheels for macOS use, and a numpy built on it computes with Accelerate's own threads, as the command line's workers then do too.
- **Environment.** threadpoolctl sets `KMP_DUPLICATE_LIB_OK=True` when it is first imported, so that two OpenMP runtimes can start. The API has it set only while a calculation runs, as a worker has it, and after the call the environment is the one you had.
- **One calculation at a time.** Because the limit and that variable belong to the process, the four calculations are serialized by a lock of the module: a call from another thread waits until the running calculation has ended. The lock is re-entrant, so a progress callback may call the API itself; it must not wait for a call made in another thread, which would wait for it in turn. For parallel work, use separate processes. The other functions take no lock.
- **Plugins.** A call that selects a [plugin](plugins.md) loads it in your process, once, and keeps it there: its files are read and hashed before its first import, each of its modules is checked against its digest as it is imported, and its files are hashed again at each later call. A plugin's code runs in one thread at a time, and the state of `random`, NumPy's global stream, `np.seterr` and the warnings filters is restored after it. The plugin must be installed in this interpreter and enabled for its environment (`eeglayoutlab plugins enable`).
- **Files.** A call writes the performance caches of the data directory (`<data dir>/cache`, for example the bank's mapped copy in `cache/bank-mmap/`), as a worker does, and nothing else of its own: no record, nothing under the root and nothing in the working directory. The caches' formats are not part of the API: as with keys and numbers ([stability](stability.md#keys-and-numbers)), a minor version may change them. Apart from them, Python's import system may write the bytecode (`.pyc`) of the modules a first call imports, as for any import, unless you have turned that off (for example with `PYTHONDONTWRITEBYTECODE=1` or `python -B`).

**Progress.** The four functions above take `progress`, a callable `progress(fraction, message)`: a float from 0 to 1 and the calculation's message, often in Chinese (`本地计算完成` ends a search). It is called in the thread that made the call; `None` (the default) reports nothing.

```python
def show(fraction, message):
    print(f'{fraction:4.0%} {message}')

compact = api.search_layout(region_count=2, radius_mm=30, mode='whole_surface', progress=show)  # example 2
```

## What `None` stands for

A parameter whose default is `None` takes the value below; passing that value instead asks for the same calculation.

| Function | Parameter | `None` stands for |
| --- | --- | --- |
| `evaluate_design` | `region_indices` | One region |
| | `name` | The design's name, else `导入布局` |
| | `noise_model` | Independent noise (`'iid'`) |
| | `min_spacing_mm` | 4 mm |
| | `data_prior`, `conductivity_scenario`, `head_id`, `robustness`, `extension_metrics` | None of them: Ernie at its nominal conductivity, without a prior, robustness trials or metric plugins |
| `search_layout` | `electrode_count` | 64 electrodes |
| | `allocation_mode`, `objective_mode` | `'balanced'`, `'min'` |
| | `noise_model` | Independent noise (`'iid'`) |
| | `min_spacing_mm` | 4 mm |
| | `seed_index` | 0 |
| | `time_limit_seconds` | 135 s |
| `project_fmri_peaks`, `project_fmri_volume` | `rho`, `length_mm` | 0.25 at 20 mm (also their defaults); a `rho` of 0 has no length |
| `project_fmri_peaks` | `baseline_floor` | 0.2 |
| `project_fmri_volume` | `stat_threshold` | 1.5 |
| `rank_results` | `objectives` | `field`, `sensitivity` and `localization` |
| `select_channels` | `counts` | 8, 16, 24 and 32, those below the number of common channels |
| | `draws`, `seed` | 200 random draws, seed 1 |
| Every function that takes it | `root` | The command line's root (above) |

## Errors

Every class below is a public name of `eeglayoutlab.api`: catch it by that name and read its attributes. Where a class is defined, and how it is constructed, are not part of the API.

- **`api.MissingDataPackage`** (a `RuntimeError`): the calculation needs a data package that is not installed; nothing was computed. `package` names it (`base`, `scalp-node-table`, `scalp-node-table-<scenario>` or `head-<id>`), and the message gives the command that installs it (`eeglayoutlab data install <package>`). `packages` names every package the calculation lacks, `package` first: a joint search (`design_head_ids`) names each head package that is not installed, with `--from` a mirror for one that is not published, and, when fewer than two heads are installed, says how many are and what to add. It survives a pickle with its class, `package`, `packages` and message, so a refusal in a worker process (`concurrent.futures.ProcessPoolExecutor`) reaches the caller as itself. So do `CapacityRefusal`, `PluginSelectionError` and `FormatPluginError`, with their attributes. `PluginRunError`, `FormatRunError`, `MappedLayoutRefusal` and `HeadSearchRefusal` do not survive a pickle yet, so in a worker process catch them and return their type and `reason`.
- **`api.NeedsFEM`** (a `MissingDataPackage` whose `package` is `scalp-node-table`): new coordinates whose fields only FEM could compute in this installation. Install `scalp-node-table`, or run `eeglayoutlab evaluate`, which solves FEM in the managed interpreter.
- **`ValueError`**: a `root` that does not exist, is not a directory or holds another copy of the code (see the root above), or a request that the use case's validation refuses.
- **`TypeError`**: arguments of the wrong kind, for example both `design` and `xyz_mm`, or a `progress` that is not callable.
- Reading a file that does not exist raises what Python raises (`FileNotFoundError`).

The refusals with more to read are `ValueError`s of their own classes (`FormatRunError` is a `PluginRunError`):

| Class | Raised by | Attributes | Reasons |
| --- | --- | --- | --- |
| `api.PluginSelectionError` | `evaluate_design` (`noise_model`, `extension_metrics`), `read_coordinates` (`reader`), `export_coordinates` (`writer`): a plugin that cannot be used | `reason`, `key` (`<group>:<name>`), `detail` | `missing`, `duplicate`, `disabled`, `refused`, `bounds` (an evaluation's plugins only), `options`. The command line and the service also give `plugins_off`, `host_mismatch` and `unavailable`. |
| `api.PluginRunError` | `evaluate_design`: a plugin that fails while it computes; `read_coordinates` and `export_coordinates`: a format plugin whose files changed (`changed`) | `reason`, `key`, `detail` | `changed` (its installed files changed since this process loaded it), `not_enabled`, `origin`, `load`, `invalid_options`, `plugin_failed`, `invalid_describe`; a noise model's `invalid_covariance` and `calibration`; a metric's `invalid_outputs` |
| `api.FormatPluginError` | `read_coordinates` (`reader`), `export_coordinates` (`writer`): a format plugin that does not read, or does not write | `reason`, `key` | `not_a_reader`, `not_a_writer`. The command line also gives `timeout` and `worker_failed`. |
| `api.FormatRunError` | `read_coordinates`, `export_coordinates`: a format plugin that fails in its call or in the checks after it | `reason`, `key`, `detail` | `PluginRunError`'s, and `invalid_points` (a reader's), `invalid_files` (a writer's) |
| `api.MappedLayoutRefusal` | `evaluate_design` with `head_id`: a layout that head cannot carry | `geometry`: `{head_id, head_xyz_mm}`, the layout as it was mapped | None |
| `api.HeadSearchRefusal` | `search_layout` with `head_id`: a head that cannot hold the request's regions | `event`: `code`, and for a region `site`, `kept`, `needed`, `candidates` and `share` (numbers and a site code, never text) | `event['code']`: `head_region_capacity`, `head_region_share`, `head_reference_screen` |
| `api.CapacityRefusal` | `search_layout` at a spacing other than 4 mm: a search the capacity table proves impossible | `reason` | `CapacityRefusal.REASONS`: `region_capacity` (one region of a preset mask holds fewer electrodes than it needs), `each_region_capacity` (each region of a free mode does), `total_capacity` (an adaptive allocation's regions together do) |

`PluginSelectionError` and `PluginRunError` are those of the [plugins](plugins.md#limits-and-refusals) page, which tells what each reason means.

**Booleans are not numbers.** Python takes `True` and `False` for 1 and 0; the API refuses a boolean wherever it asks for a number, as for a value of the wrong type there: a `TypeError` for `xyz_mm` and `region_indices` given as arguments and for `place_on_ernie`'s points and landmarks, a `ValueError` everywhere else (`seed_index=False`, `epoch_s=True`, a boolean in a design mapping or file, a peak or an fMRI option). NumPy's booleans (`numpy.True_`, or an array of no dimension that holds one) are refused alike. A coordinate given as text (`'12'`) is no number either: a `ValueError` in `xyz_mm`, in a design's mapping or file and among `place_on_ernie`'s points and landmarks, as the command line refuses it in a file. An integer too large for a double (`10**400`) is a `ValueError` naming its argument.

**Messages.** The wording and the language of a message are not part of the API ([stability](stability.md#what-is-not-public)): some are in Chinese (`训练与检验摘要须使用同一频带` from `select_channels`), others in English (`region_count must be one of 1, 2, 3, 4, 6` from `search_layout`), and any may change in any version. A program goes by the type, `reason` (`event['code']` for `HeadSearchRefusal`) and `package`. A plugin's refusal names the plugin and its reason and holds no path.

```python
design = api.read_coordinates('examples/01-standard64/standard64-labels.tsv')
moved = [[x + 0.5, y, z] for x, y, z in design['xyz_mm']]  # no longer the standard64 reference
try:
    result = api.evaluate_design(xyz_mm=moved, region_indices=design['region_indices'])
except api.NeedsFEM as error:
    print(error)  # scalp-node-table is not installed: install it, or use eeglayoutlab evaluate
except api.MissingDataPackage as error:
    print('missing', error.package)
except ValueError as error:
    print('refused:', error)
```

## Design evaluation

```python
api.evaluate_design(design=None, *, xyz_mm=None, region_indices=None, name=None, action='evaluate',
                    radius_mm=6, seed=42, noise_model=None, data_prior=None, conductivity_scenario=None,
                    head_id=None, robustness=None, min_spacing_mm=None, extension_metrics=None, root=None,
                    progress=None) -> dict
```

Evaluates fixed coordinates, as `eeglayoutlab evaluate` does ([model and metrics](model-and-metrics.md)).

| Parameter | Meaning |
| --- | --- |
| `design` | An `eeg-electrode-design/1` mapping (what `read_coordinates` returns) or the path of its JSON file. Electrode names and source metadata are not part of the request. |
| `xyz_mm`, `region_indices` | Instead of `design`: 8 to 64 points in Ernie native millimetres, and their zero-based regions (1, 2, 3, 4 or 6 regions; `None`: one region). |
| `name` | The layout's name (`None`: the design's, else `导入布局`); its first 100 UTF-16 units are kept. |
| `action` | `'evaluate'` (default) or `'perturb'`, the displacement trials within the forward bank, which takes bank candidates only. |
| `radius_mm`, `seed` | The displacement radius of `'perturb'`, 3, 6 or 10 mm (default 6): how far the trials move each electrode within the forward bank; `'evaluate'` records it in the request and does not use it. It is not the search's `radius_mm`, the size of a region. `seed` is the seed of the localization noise and the displacements, 0 to 9999 (default 42). |
| `noise_model` | `None` or `'iid'` (independent noise), `'spatial_10'`, `'spatial_20'`, `'spatial_40'`, `'brain_background'`, or a model mapping (`{'kind': 'spatial', 'rho': 0.5, 'length_mm': 20}`), in any key order: the request is the command line's. Or a noise-model [plugin](plugins.md), `{'kind': 'plugin', 'id': NAME, 'options': {...}}` (`options` may be left out for the defaults), for `'evaluate'` on Ernie alone; its options are made canonical by its declaration. |
| `data_prior` | `None`, an `eeg-data-prior/1` document or its path, or a prior `{region_gain, rho, length_mm}`. It takes the place of the noise model (leave `noise_model` at `None` or `'iid'`) and applies to Ernie only (not with `head_id`). |
| `conductivity_scenario` | `'skull_x0.5'` or `'skull_x2'`: the evaluation under that skull conductivity. |
| `head_id` | An installed head (`'ernie_xh'`, `'ixi002'`, ...): the evaluation on that head. Not with `conductivity_scenario`. |
| `robustness` | `None` (none), `True` (`'standard/1'` for 64 electrodes, `'standard/2'` for fewer), or the protocol's name ([session robustness](model-and-metrics.md#cross-session-robustness)). Not with `conductivity_scenario`, `head_id` or `'perturb'`. |
| `min_spacing_mm` | The layout's minimum spacing, 0.01 to 12 mm in hundredths (`None`: 4 mm). |
| `extension_metrics` | Metric [plugins](plugins.md), `[{'id': NAME, 'options': {...}}, ...]` (`options` may be left out for the defaults; `None` or `[]`: none): at most 8, each once, in any order, for `'evaluate'` on Ernie alone. Each adds its declared outputs and changes no score. |

**Returns** the `design-evaluation/2` result when no plugin is selected ([API formats](../contracts/api-formats.md#results-and-task-state)): the request it computed (`request`), the nominal scores (`nominal`: `field_relative`, `sensitivity_tail`, `localization_relative`, `p90_mm`, ...), `forward_mode` and `provenance`, the displacement trials of `perturb`, and with `robustness` the `robustness` block (`dropout`, `impedance`, `replacement`). A request that selects a plugin (a `noise_model` of kind `'plugin'`, or any `extension_metrics`) returns `design-evaluation/3` instead ([plugin records](../contracts/api-formats.md#plugin-records-design-evaluation3-and-design-evaluation-cache3)): `provenance.extensions` names each plugin's identity, declaration and `describe()`, and `extension_metrics` holds the metrics' outputs (`{id: {output: number or None}}`).

```python
design = api.read_coordinates('examples/01-standard64/standard64-labels.tsv', name='standard64')
nominal = api.evaluate_design(design)
correlated = api.evaluate_design(design, noise_model='spatial_20', robustness=True)
print(nominal['nominal']['field_relative'], sorted(correlated['robustness']))
```

## Layout search

```python
api.search_layout(*, region_count, radius_mm, mode, mask_codes=None, electrode_count=None,
                  allocation_mode=None, objective_mode=None, noise_model=None, data_prior=None,
                  min_spacing_mm=None, seed_index=None, head_id=None, design_head_ids=None,
                  time_limit_seconds=None, root=None, progress=None) -> dict
```

Searches a layout, as `eeglayoutlab search` does ([method details](method-details.md#local-layout-search)). All arguments are keywords.

| Parameter | Meaning |
| --- | --- |
| `region_count` | 1, 2, 3, 4 or 6 (required). |
| `radius_mm` | The radius of each region's cap on the scalp, 15 to 80 mm in steps of 5 (required): the size of a region, not the evaluation's displacement radius. |
| `mode` | `'whole_surface'`, `'low_hair'` or `'preset'` (required). |
| `mask_codes` | For `'preset'`: one code a region of `PL PR AL AR FL FM FR OL OR` ([region codes](user-manual.md#placement-domains-and-anatomical-region-codes)). The search takes them in that catalog order, so `['AR', 'AL']` is `['AL', 'AR']`. |
| `electrode_count` | 8, 12, 16, 24, 32, 48 or 64 (`None`: 64). |
| `allocation_mode` | `'balanced'` (`None`) or `'adaptive'`. |
| `objective_mode` | `'min'` (`None`), `'composite'` or `'field'`. |
| `noise_model` | `None`, `'iid'`, `'spatial_10'`, `'spatial_20'`, `'spatial_40'` or a model mapping in any key order (not `'brain_background'`). |
| `data_prior` | As for `evaluate_design`; Ernie only. |
| `min_spacing_mm` | 0.01 to 12 mm in hundredths (`None`: 4 mm). |
| `seed_index` | 0 to 9 (`None`: 0). |
| `head_id` | Search on that installed head. |
| `design_head_ids` | At least two installed heads that one layout must serve: a joint search, whose objective is the field. Not with `head_id` or `data_prior`. |
| `time_limit_seconds` | The run's wall-clock limit, a whole number of seconds from 30 to 900 (`None`: 135). A search stops at a fixed work budget; the limit stops only a slow run, which returns what it found by then, with `diagnostics.search_stop.deadline_reached` true. |

**Returns** the worker's result, a radius search result ([API formats](../contracts/api-formats.md#results-and-task-state)): `status` `'completed'` with `layout`, `metrics` and `geometry`, or `'no_layout'` with `message`; the request it computed (`request`), `diagnostics` and `provenance`; and `total_elapsed_seconds`. Before it computes, it refuses a request at a spacing other than 4 mm that the capacity table proves impossible, as the command line does (`api.CapacityRefusal`).

`layout` keeps the camelCase names of the record that the command line, the web app and the service share, unlike the rest of the API. Its ten members are `id` (the layout's identity), `xyzMm` and `regionIndices` (the electrodes in Ernie native millimetres and their zero-based regions: what `evaluate_design` takes as `xyz_mm` and `region_indices`), `referenceXyzMm` (the standard64 reference), `regionAreasCm2`, `regionPatchVertexIndices`, `candidateBankIndices`, `electrodeVertexIndices`, `centerVertexIndices` and `centerXyzMm`. A search on another head gives them in Ernie's terms too. The scores are under `metrics`, where an evaluation has them under `nominal`; the scores the two share have the same names (`field_relative`, `sensitivity_tail`, `localization_relative`, `p90_mm`, ...).

```python
ear = api.search_layout(region_count=2, radius_mm=35, mode='preset', mask_codes=['AL', 'AR'],
                        electrode_count=8)  # example 4
if ear['status'] == 'completed':
    print(ear['metrics']['field_relative'])
    checked = api.evaluate_design(xyz_mm=ear['layout']['xyzMm'], region_indices=ear['layout']['regionIndices'],
                                  name='ear 8', robustness=True)
```

## Coordinates

```python
api.read_coordinates(files, *, name=None, region_count=None, unit=None, reader=None, reader_options=None, root=None) -> dict
api.place_on_ernie(xyz, landmarks, *, unit='mm', names=None, coordinate_system='head frame',
                   landmark_source='file', root=None) -> dict
api.export_coordinates(layout, format=None, *, labels=None, writer=None, writer_options=None, root=None) -> list[dict]
```

The formats are those of the [coordinate file interface](coordinate-file-interface.md).

**`read_coordinates`** reads a layout, as `eeglayoutlab design` does. `files` is one path or a sequence of paths:

- one `.elc` (MNE/ASA) or `.sfp` (EEGLAB/BESA) montage with its landmarks, placed on Ernie;
- one JSON file: a design, or a completed search run of the command line;
- one design table (text that starts with `#`) or one list of electrode names (one a line, or a table with a `name` and a `region` column), placed at the cap positions of Ernie;
- the BIDS files of one recording (`*_electrodes.tsv` and `*_coordsystem.json`, with `electrodes.json` when it has one), in Ernie native coordinates or MNI.

`name` replaces the design's name; `region_count` (1, 2, 3, 4 or 6) gives balanced regions to an import that has none of its own; `unit` (`'mm'`, `'cm'` or `'m'`) is the unit of a `.sfp` file that names none. It **returns** the `eeg-electrode-design/1` that `eeglayoutlab design` writes, with the import's `electrode_names` and `source_metadata` when it has them.

**`place_on_ernie`** places head-frame points on the Ernie template head, as the montage and BIDS imports do. `xyz` are the points and `landmarks` the `NAS`, `LPA` and `RPA` of the same frame, each exactly three finite numbers (else a `ValueError` naming it), in `unit` (`'mm'`, `'cm'` or `'m'`). Points that already carry Ernie's landmarks, in millimetres, are kept; others are registered onto the scalp (landmark alignment refined by an isotropic similarity fit) and projected onto it. `names` (`None`: `E1`, `E2`, ...) name a point in a refusal; `coordinate_system` and `landmark_source` (`'file'` or `'coordsystem'`) are recorded. It **returns** `{xyz, conversion, description}`: the points in Ernie native millimetres; the registration, `None` when the points were kept, else `{method, mapping_id, input_coordinate_system, input_unit, landmark_source, scale, rotation_deg, max_landmark_residual_mm, max_surface_distance_mm, iterations}` (`method` is `head-landmarks-surface/1`); and `description`, a sentence for people, which is open: its wording and language may change in any version. It refuses a registration that leaves a point more than 10 mm from the scalp or scales outside 0.5 to 2.

**`export_coordinates`** gives the files `eeglayoutlab export` writes, as a list of `{name, text}`: each a file name and its text, to be written as UTF-8. The files follow their formats; the figure `layout.svg` is open, a drawing that may change in any version. `layout` is an `eeg-electrode-design/1` mapping of 8 to 64 points, a completed `search_layout` result (8 to 64 channels), a search run of the command line, or the path of a file that holds one of these. A mapping or file that names a `schema` is read by it: one of an unknown version, a run's (`eeglayoutlab-cli-run/999`) or any other, is refused with a `ValueError`, as `eeglayoutlab export` refuses its file (a `search_layout` result has no `schema`). `format` is:

- `'bids'`: `electrodes.tsv`, `coordsystem.json` and `electrodes.json` in Ernie native coordinates;
- `'mni'`: the same three in MNI152 coordinates (`space-MNI152NLin6Asym_electrodes.tsv`, ...), through the verified Ernie–MNI surface;
- `'mne'`: `electrodes.elc`; `'eeglab'`: `electrodes.sfp`;
- `'svg'`: `layout.svg`, the layout on the template head, with electrode names when `labels` is true (`None`: when the electrodes are far enough apart to read them).

```python
from pathlib import Path

design = api.read_coordinates('examples/01-standard64/standard64-labels.tsv', name='standard64')
out = Path('standard64-files')
out.mkdir(exist_ok=True)
for fmt in ('bids', 'mne', 'svg'):
    for item in api.export_coordinates(design, fmt):
        (out / item['name']).write_text(item['text'], encoding='utf-8')

# Nine digitized electrodes in a head frame of their own, in centimetres
names = ['Fp1', 'Fp2', 'C3', 'Cz', 'C4', 'O1', 'O2', 'T7', 'T8']
points = [[-2.9, 11.7, 4.0], [3.2, 11.9, 3.7], [-6.7, 1.4, 10.5], [0.2, 1.3, 13.6], [7.1, 1.2, 9.8],
          [-3.4, -9.2, 3.4], [2.7, -9.2, 3.1], [-8.3, 0.8, 2.8], [8.3, 0.7, 2.2]]
landmarks = {'NAS': [0.0, 11.3, 0.0], 'LPA': [-8.2, 0.0, 0.0], 'RPA': [8.2, 0.0, 0.0]}
placed = api.place_on_ernie(points, landmarks, unit='cm', names=names)
print(placed['description'])
```

**Format plugins.** `reader` names an enabled plugin of the `eeglayoutlab.coordinate_formats` group ([plugins](plugins.md)) that reads `files` instead of the built-in readers, with `reader_options` (a mapping, made canonical by its declaration); `unit` does not go with it, since a reader gives its own unit. The files are read as bytes: at most 16 files of at most 64 KiB, each hashed (SHA-256) as it is and decoded as strict UTF-8, one leading BOM removed and its line endings kept. The plugin's points are placed as the built-in imports place theirs (the unit converted to millimetres; a head frame registered by its `NAS`, `LPA` and `RPA` and projected onto Ernie's scalp), and the design's `source_metadata` is an `electrode-coordinate-source/4` that records the plugin's identity entry, its canonical options and each file's name and SHA-256, outside every computation key. `writer` names a plugin that writes `layout` instead of `format` and `labels`, with `writer_options`; its files are checked before they are returned (1 to 16 files of at most 64 KiB of UTF-8; each name a plain file name of at most 255 bytes, with no directory, no `..`, no leading dot and no control or direction character; names distinct as a case-insensitive file system compares them: full case folding of the canonical decomposition, then NFC, so `ß`, `ẞ` and `ss` are one name and `ı` and `i` two), so they may be written into a directory as above. A writer receives the design's coordinates as floats (`-0.0` as `0.0`), its region indices as integers and its names as strings, as the command line's and the service's worker gives them. Both run in this process, with the checks `evaluate_design` gives a noise or metric plugin: the plugin is identified again from its installed files and loaded by the verifying loader. One that is not installed, not enabled or refused as the catalog's probe would refuse it raises `api.PluginSelectionError`; one that is no reader (writer) `api.FormatPluginError`; one whose installed files changed since this process loaded it `api.PluginRunError` (reason `changed`); and one that fails in its call or in the checks after it `api.FormatRunError` (a `PluginRunError`); their reasons are listed under [Errors](#errors). The input files and the host's checks of what the plugin gave raise `ValueError` with the built-in imports' messages, and so does `reader_options` without `reader` (`writer_options` without `writer`). All of these are `ValueError`s; a program goes by their type and `reason`, since the wording and language of a message are not part of the API. Each input file is read at most 64 KiB and one byte, so an endless one (a pipe, a device) is refused, not read.

```python
# The example plugin examples/plugins/bvef-format, installed and enabled, and the files of its tests/fixtures
design = api.read_coordinates(['cap16.bvef', 'cap16_fiducials.bvef'], reader='example.bvef')
files = api.export_coordinates(design, writer='example.bvef', writer_options={'unit': 'cm'})
```

## Recorded EEG and priors

```python
api.summarize_recording(path, *, band_hz=(1, 40), epoch_s=2, label=None, root=None, progress=None) -> dict
api.fit_data_prior(summaries, *, root=None, progress=None) -> dict
api.project_fmri_peaks(peaks, *, rho=0.25, length_mm=20, baseline_floor=0.2, title=None, root=None) -> dict
api.project_fmri_volume(volume, *, stat_threshold=1.5, rho=0.25, length_mm=20, title=None, root=None) -> dict
```

The user manual describes the workflow ([using recorded EEG](user-manual.md#9-using-recorded-eeg-priors-and-channel-subsets); [fMRI priors](user-manual.md#cognitive-scenario-presets-and-fmri-cortical-priors)).

**`summarize_recording`** computes the covariance summary of one recording, as `eeglayoutlab eeg-summary` does: the 10-05 channels are read, band-pass filtered and averaged over clean epochs. `path` is an EDF, BDF, BrainVision (`.vhdr`) or EEGLAB (`.set`) recording; `band_hz` the pass band (default 1–40 Hz); `epoch_s` the epoch length, 0.5 to 10 s (default 2); `label` names the summary (at most 200 characters; `None`: the file's). It **returns** `eeg-covariance-summary/1`.

**`fit_data_prior`** fits a data prior to covariance summaries of one band, as `eeglayoutlab prior` does: regional source power and noise structure, with a held-out check from three summaries on. `summaries` are 1 to 2000 summaries, given as mappings (`summarize_recording`'s results), files, or directories whose summary files are read in name order. It **returns** `eeg-data-prior/1` (`id`, `request`, `regions`, `atlas`, `fit`). Its `request` is the prior `{region_gain, rho, length_mm}`; `evaluate_design` and `search_layout` take the document or its `request` as `data_prior`.

**`project_fmri_peaks`** makes a data prior from fMRI activation peaks in MNI152 millimetres, as the web app's fMRI import does. `peaks` is a sequence of mappings `{mni_mm: [x, y, z], stat, fwhm_mm}` (`stat` 5 and `fwhm_mm` 20 when left out), the text of a peak table (CSV, TSV, JSON or whitespace-separated), or a `pathlib.Path` of one: a `str` is read as the table's text, not as a path. Anything else, `bytes`, a single mapping or a sequence that holds something other than mappings, is refused with a `ValueError`. Mappings are held to a table's limits: coordinates and `stat` must be finite, and `fwhm_mm` (20 mm when left out or `None`) above 1 and at most 120 mm. `rho` and `length_mm` are the prior's noise correlation and its length (default 0.25 at 20 mm; `None` is the default too, and a `rho` of 0 has no length), `baseline_floor` the gain of regions without activation, a finite number from 0 to 1 (default 0.2, as for `None`; any other value, text included, is a `ValueError`; at 0 such a region keeps no gain of its own and gets the gains' lower limit, 0.1), `title` the summary's title.

**`project_fmri_volume`** does the same from a 3D statistical map in MNI152 space (NIfTI-1, `.nii` or `.nii.gz`). `volume` is the file's path or its bytes (gzip is undone); `stat_threshold` is the statistic above which a voxel counts (default 1.5, as for `None`); `rho`, `length_mm` and `title` as above. It refuses several frames, an unsupported voxel type and a truncated file.

Both fMRI functions **return** `{prior, summary}`: `prior` is `{region_gain, rho, length_mm}`, what `evaluate_design` and `search_layout` take as `data_prior`, and `summary` describes the projection: `source_kind` (`'mni_peaks'` or `'nifti_volume'`), `title`, `active_sources`, `total_sources`, `threshold`, `raw_region_scores`, and `peak_count` (peaks) or `dimensions` (a volume). The summary is descriptive and open: `title` (`None` gives a title in Chinese) is text whose wording may change, and its numbers may change as numbers may ([stability](stability.md#keys-and-numbers)).

```python
fmri = api.project_fmri_peaks([{'mni_mm': [40, -20, 50], 'stat': 6, 'fwhm_mm': 12}, {'mni_mm': [-30, 20, 40]}])
print(fmri['prior'])  # {'region_gain': [7 gains], 'rho': 0.25, 'length_mm': 20}
targeted = api.search_layout(region_count=2, radius_mm=30, mode='whole_surface', data_prior=fmri['prior'])

# From your own recordings (here BrainVision files in recordings/), in the alpha band
from pathlib import Path

summaries = [api.summarize_recording(path, band_hz=(8, 13)) for path in sorted(Path('recordings').glob('*.vhdr'))]
alpha = api.fit_data_prior(summaries)
```

## Comparisons

```python
api.rank_results(results, *, labels=None, objectives=None) -> dict
api.select_channels(training, *, test=None, prior=None, counts=None, draws=None, seed=None) -> dict
```

**`rank_results`** ranks results of one condition by Pareto dominance, as `eeglayoutlab pareto` does. `results` are at least two results of `evaluate_design` (action `'evaluate'`) or `search_layout` (completed), runs of the command line, or paths of run files, all of one noise model, data prior, conductivity scenario and head; under a plugin noise model, also of one plugin code (the `identity_sha256` the result keeps in `provenance.extensions`). Searches that differ only in `seed_index` are merged into one row. `labels` name the results in the report (`None`: `result 1`, `result 2`, ..., and a file its path). `objectives` are objective ids, as a sequence or a comma-separated text (`None`: `field`, `sensitivity` and `localization`); the ids are `field`, `sensitivity`, `localization`, `p90`, `area`, `electrode_count`, `dropout`, `dropout_eighth`, `impedance` and `replacement`. It **returns** `eeglayoutlab-cli-pareto/1`: `objectives`, `condition` (with `noise_identity_sha256` after `noise` under a plugin noise model), `rows` (each with `file`, `rank`, `dominated_by` and `values`) and `excluded`. It refuses results of several conditions (results under different plugin code, or one without an identity beside one with, included) and unknown objectives, a result or run whose `schema` is not a version read (`design-evaluation/1` to `/3`, `eeglayoutlab-cli-run/1` and `/2`; a `search_layout` result has none), and a run of another shape than a result's (`ValueError`), as `eeglayoutlab pareto` refuses its file.

**`select_channels`** compares channel subsets of recorded EEG, as `eeglayoutlab channels` does: the reconstruction error of greedy subsets (on the data, on the data prior's model and on the area prior's), of random subsets and of the 10-20 subset, on the training summaries and, with `test`, on held-out ones. A recording in both `training` and `test`, or a `prior` fitted on a test recording, is refused (`ValueError`; recordings are matched by their SHA-256, not their file names): fit the prior on the training summaries. `training` and `test` are covariance summaries, given as for `fit_data_prior`; `prior` is an `eeg-data-prior/1` document (what `fit_data_prior` returns) or its path; `counts` are the subset sizes (`None`: those of 8, 16, 24 and 32 below the number of common channels), `draws` the random draws (`None`: 200) and `seed` their seed (`None`: 1). It **returns** `eeg-channel-subset/1`; with a `prior` and `test`, its `prior.independent_of_test` is `True`, or `None` when the prior lists no fitted summaries.

```python
report = api.rank_results([compact, ear], labels=['compact 64', 'ear 8'],
                          objectives=['field', 'localization', 'electrode_count'])
for row in report['rows']:
    print(row['rank'], row['file'], row['values'])

subsets = api.select_channels(summaries, prior=alpha, counts=[8, 16])
```

Here `compact`, `ear`, `summaries` and `alpha` are the results of the examples above.

## Stability

The public Python interface is what `eeglayoutlab.api.__all__` names: the eleven functions on this page, with their parameters and defaults, and the nine refusal classes (`MissingDataPackage`, `NeedsFEM` and the seven of [Errors](#errors)), with their attributes and reason codes. The seven are defined in other modules and imported only when first asked for, so that `import eeglayoutlab.api` still loads nothing beyond the standard library; only their names in `eeglayoutlab.api` are public. `api.__version__`, which `__all__` does not list, is the version `eeglayoutlab --version` prints.

Their results are the application's wire formats, named by their `schema` and documented in [API formats](../contracts/api-formats.md): `design-evaluation/2` (`/3` when a plugin is selected), the radius search's `completed` and `no_layout` results, `eeg-electrode-design/1` (its `source_metadata` an `electrode-coordinate-source` whose version depends on the import, `/4` with a `reader`), `eeg-covariance-summary/1`, `eeg-data-prior/1` and `eeg-channel-subset/1`; the Pareto report, `eeglayoutlab-cli-pareto/1`, is described with the [command line](command-line.md). The fMRI functions' `{prior, summary}`, the placement's `{xyz, conversion, description}` and the export's `{name, text}` files have no schema name; their members are those listed above, and the ones marked open describe rather than compute.

The interface first shipped in 0.4.0 and is frozen from 1.0.0: a 1.x release may add to it, and only a major release changes or removes what it holds ([stability and versions](stability.md)). Changes to the interface are listed in the [changelog](../CHANGELOG.md). The interface a plugin implements, `eeglayoutlab.plugins`, has a version of its own, `API_VERSION` (1.0.0 from EEGLayoutLab 1.0, the provisional 0.1.0 in 0.5.0; [plugins](plugins.md#versions)).

Names that start with `_`, and the other modules of `eeglayoutlab` (`workflows`, `core`, `forward`, `adapters`, `jobs`, `layout_files`, the workers), are not part of it and can change in any release. The version in the service's HTTP header (`X-EEG-API-Version`) is the web service's, not this module's.
