# Example plugins

Three small plugins, one per plugin group. Each is a pure-Python distribution of its own, with an entry point, a README, fixtures, its own tests and the expected results of those fixtures. Copy one to start a plugin.

| Directory | Distribution | Group and entry point | What it adds |
| --- | --- | --- | --- |
| [`distance-noise`](distance-noise/) | `eeglayoutlab-example-distance-noise` | `eeglayoutlab.noise_models`: `example.distance_noise` | Noise covariance σ²((1 − ρ) I + ρ exp(−d / L)), calibrated `marginal` |
| [`nearest-spacing`](nearest-spacing/) | `eeglayoutlab-example-nearest-spacing` | `eeglayoutlab.metrics`: `example.nearest_spacing` | Two outputs: the median and the smallest nearest-neighbour distance |
| [`bvef-format`](bvef-format/) | `eeglayoutlab-example-bvef` | `eeglayoutlab.coordinate_formats`: `example.bvef` | A reader and writer of a minimal BrainVision-style electrode file with its fiducials, in one file or two |

They are examples, not part of EEGLayoutLab: none is installed with it, packaged with it, or run by `eeglayoutlab examples`. Unlike the rest of the repository (GPL-3.0-only), these templates are MIT-licensed (each directory's `LICENSE`), so authors can copy them freely.

## Install, enable and check

A plugin runs in the interpreter that computes. `eeglayoutlab plugins` names it (or them); install with that interpreter's own pip, then enable and check:

```bash
PYTHON=...   # the interpreter `eeglayoutlab plugins` lists
"$PYTHON" -m pip install --no-deps examples/plugins/distance-noise
eeglayoutlab plugins enable eeglayoutlab-example-distance-noise
eeglayoutlab plugins check eeglayoutlab-example-distance-noise
```

`--no-deps` keeps pip from installing the examples' dependencies: they need nothing that interpreter lacks (the noise model needs numpy, which EEGLayoutLab already uses), and none of them names EEGLayoutLab as a dependency. Building an example still needs setuptools 77 or later, which pip fetches from the package index into an isolated build environment. Offline, install setuptools 77 or later into that interpreter and add `--no-build-isolation --no-index`.

`plugins check` runs the conformance kit (`eeglayoutlab.plugins.testing`) on each entry point: the resolver's report, the host's load, the declaration, the values on the standard64 layout and on random layouts, the same bytes when calls are reversed or repeated, a format's file names, round trips and refusal of malformed input, the audit of what the plugin's calls do, the same bytes in three fresh processes, and a declaration digest independent of `PYTHONHASHSEED`. It prints one line per check and exits 0 when all pass, 1 when one fails.

## Tests and expected results

Each example's `tests/` runs the same kit from Python and compares the plugin's results on its fixtures with `tests/expected.json`. Run them in the interpreter where the example is installed:

```bash
"$PYTHON" -m pytest -q examples/plugins/distance-noise/tests
```

The expected results were recorded on macOS arm64 (`recorded_on`). There, with the recorded numpy, results must match bit for bit. On another platform, each number recorded of the noise model's covariances (which use `numpy.exp`) and each of the metric's outputs must be within a relative 1e-12 of its own value (for a covariance, give or take 1e-300 of its trace). The format's files and points are exact everywhere: floats are read from text and written as their shortest text. After an intended change, re-record with `python tests/test_<name>.py --record` from the example's directory.

## In CI

`scripts/plugin_examples.py` runs the examples in each CI tier (plan 0006, slice 12):

- **Fast** (`checks.yml`): the plugin tests that need no data (on written fixture distributions and real installs in scratch environments; those that compute on the real bank run in the data tier), then the web bundle built with and without the examples installed and enabled (in a scratch environment made from the job's interpreter), compared byte for byte.
- **Package** (`package.yml`): the three wheels, installed with `--no-index --no-deps` into the installed package's environment after the checkout is removed; `plugins enable`, `plugins check`, and a noise evaluation, a metric evaluation and a conversion through the command line, the Python API and the service.
- **Data** (`data.yml`): the plugin tests that compute on the real bank (`REAL_BANK`, marked `data_bundle` and `real_bank`), in a virtual environment over the table environment with the dev and service extras, where a missing bank fails them. Then the same three examples on real data, against each example's `tests/expected-real-data.json`: a 16-electrode design at Ernie's cap positions, its scores under `example.distance_noise` and with `example.nearest_spacing`, and the files `example.bvef` writes and reads (and the reads of its fixtures, registered to Ernie's scalp). The record is from macOS arm64 (`recorded_on`). What the plugins give follows the rule above: the metric's outputs bit for bit there with the recorded numpy and within a relative 1e-12 elsewhere, the files written exact everywhere. The host's numbers computed with them (scores, points read) are within 1e-6 everywhere, as for `examples/expected.json`. Re-record on the Mac after an intended change: `EEGLAYOUTLAB_DATA_DIR=<empty directory> python scripts/plugin_examples.py run --root . --python .runtime/simnibs-4.6.0/bin/python --work <directory> --record`, with the examples installed in that interpreter from wheels of their present source (the run refuses an install that is not that source).
- **Browser** (`browser.yml`): the examples installed and enabled before the precompute (in the runner's default data directory, which `install --enable --default-data-dir` names); `build-browser-fixtures.mjs --plugins` adds a conversion of the bvef fixtures and the two evaluations, and `check-plugins-browser.mjs` opens them in Chrome under `serve --cache-only`.

## What a plugin may import

A plugin may import the standard library, `eeglayoutlab.plugins` (and no other EEGLayoutLab module), its own package, and other installed distributions. It uses only the public interface in `eeglayoutlab.plugins`. Its tests may also use `eeglayoutlab.plugins.testing`.
