# Stability and versions

This page says what of EEGLayoutLab is public, what a new version may change, and what stays readable. Until 1.0.0 a 0.x minor version may still change the public surface; from 1.0.0 it is frozen, and only a major version breaks it ([plan 0007](design/0007-one-zero-plan.md), decisions Q1 to Q6).

The surface is written down in [`contracts/public-surface.json`](../contracts/public-surface.json), made from the code by `scripts/public_surface.py`, and a test fails when the two differ. A change of the surface is made with the code that changes it and recorded in the [changelog](../CHANGELOG.md).

## What is public

- **The Python API:** `eeglayoutlab.api`, the names of its `__all__`, their parameters and the exceptions they raise ([Python API](python-api.md)).
- **The plugin API:** `eeglayoutlab.plugins` and `eeglayoutlab.plugins.testing` (the names of their `__all__`); `python -m eeglayoutlab.plugins.testing` and its answer `eeglayoutlab-plugin-kit/1`; the entry-point groups `eeglayoutlab.noise_models`, `eeglayoutlab.metrics` and `eeglayoutlab.coordinate_formats`; the grammar of a plugin's declaration and its reason codes ([Plugins](plugins.md)).
- **The command line:** the commands, their arguments and options, their exit codes, the files they write, `eeglayoutlab doctor --json` and `eeglayoutlab --version` ([Command line](command-line.md)).
- **Reason codes:** the `reason` of a refusal, wherever a type, a result file or an answer carries one.
- **The environment variables:**

<!-- public-environment:start -->
| Variable | What it names |
| --- | --- |
| `EEGLAYOUTLAB_DATA_DIR` | The data directory: data packages, records and caches |
| `EEG_REPOSITORY_ROOT` | The scientific root, a source checkout (as `--root`) |
| `EEG_COMPUTE_PYTHON` | The interpreter that computes (as `--python`) |
<!-- public-environment:end -->

- **The formats a user keeps or exchanges,** named by their `schema` member, with every version the code names. Where a format is an input, every version listed is read; the last of a family is the one written, unless the [API formats](../contracts/api-formats.md) say otherwise:

<!-- public-formats:start -->
| Kind | Formats and their versions |
| --- | --- |
| Designs and coordinates | `eeg-electrode-design/1`; `electrode-coordinate-source/1`, `electrode-coordinate-source/2`, `electrode-coordinate-source/3`, `electrode-coordinate-source/4`; `eeg-personalized-montage/1`; `eeg-hardware-sizing-reference/1` |
| Requests | `design-submission/1`; `eeg-robustness-study/1`, `eeg-robustness-study/2` |
| Results and records | `design-evaluation/1`, `design-evaluation/2`, `design-evaluation/3`; `electrode-editor/1`, `electrode-editor/2`; `source-reception/1`, `source-reception/2`; `source-reception-v1/2`; `source-reception-v2/2`; `eeglayoutlab-radius-sweep/1`, `eeglayoutlab-radius-sweep/2` |
| Studies and projects | `eeg-robustness-study-export/2`; `research-project/1`, `research-project/2`; `research-project-snapshot/1`, `research-project-snapshot/2` |
| Bundles and deliveries | `eeg-reproducibility-bundle/1`, `eeg-reproducibility-bundle/2`; `eeg-research-delivery/1`, `eeg-research-delivery/2` |
| Recordings and priors | `eeg-covariance-summary/1`; `eeg-data-prior/1`; `eeg-channel-subset/1` |
| Command line | `eeglayoutlab-cli-run/1`, `eeglayoutlab-cli-run/2`; `eeglayoutlab-cli-study/2`; `eeglayoutlab-cli-pareto/1`; `eeglayoutlab-doctor/2` |
| Data packages | `eeglayoutlab-data-package/1`; `eeglayoutlab-data-index/1` |
| Plugins | `eeglayoutlab-plugin-kit/1`; `extension/1` |
<!-- public-formats:end -->

## What is not public

- **The HTTP API** between the web app and the local service. It is documented ([API formats](../contracts/api-formats.md)) and versioned by the `X-EEG-API-Version` header, and the page asks for a reload when the version changes, but a minor version may change it (Q2).
- **Every other module of `eeglayoutlab`,** and every name of the public modules that `__all__` does not list.
- **The layouts of the data directory and of a workspace.** Read and change them with the commands, the app and the Python API.
- **Other environment variables,** such as those of the hosted edition, the web app's build and the tests.
- **`python -m eeglayoutlab.workers.*`,** the workers that the service and the command line start.
- **Text meant for people:** the wording and the language of messages, progress, help and reports, such as the lines of `eeglayoutlab plugins check` (Q6). Types, `reason` codes, exit codes and schema names are what programs rely on.
- **The addresses of the app's pages.** Old addresses are redirected through 1.x (0004, section 9).

## What a version may change

Versions are MAJOR.MINOR.PATCH.

- **A patch version** fixes defects. It changes no public name, parameter, option, exit code, reason code or format.
- **A minor version** may add: a function, a parameter with a default, a command, an option, a reason code, a format or a new version of one. It may also change what is not public, and keys and numbers (below).
- **A major version** may remove or change what is public.
- **Deprecation.** A public name, option or format to be removed is deprecated first, in a minor version, with a `DeprecationWarning` (or a message on the command line) and an entry in the changelog. It is removed only in the next major version.

The plugin interface has a version line of its own, `eeglayoutlab.plugins.API_VERSION`, with the same rules; a plugin declares the versions it accepts as `api`.

## Keys and numbers

A record's key names everything that made it: the request, the code, the data and the numerical libraries. Keys and numbers are not part of the public surface (Q5). A minor version may change a computation, or only its code, and so the keys of the results it computes. Each such change is listed in the changelog under "Scientific and identity changes". A stored result is never reused across such a change: it is computed again when it is asked for.

To compare across machines or versions, compare numbers, not keys (`eeglayoutlab examples run` checks within 1e-6).

## What stays readable

Every record, design, bundle, prior and project that a released version wrote stays readable by later versions, as the formats above list them (0001, section 8). A reader of an older version may also convert it: a sweep of 0.3 is saved as `/2` when it changes. `eeglayoutlab workspace import-legacy` copies the records of the Node host of 0.3 and earlier into a workspace.

## Platforms

- **Supported:** macOS on Apple silicon (arm64) and Linux on x86_64. Native Windows is not supported.
- **Python:** 3.11 to 3.13 for a source installation; the conda package uses Python 3.11.
- **Same numbers:** results are checked to be bit for bit the same between versions on macOS arm64; on Linux they are checked within the tolerances of their tests.

## Known limits

- A worker that dies while plugins are selected names all of them and its signal or exit status; it does not say which plugin was running.
- A file name a format plugin writes is refused when it holds a character that the Unicode of the running Python does not assign, even where it would be a file of its own: a newer Unicode could make it one file with another name. The web app's page checks with the browser's Unicode, so a browser older than the Python refuses some names the service would pass.
- A joint search's refusal is printed with its code; it does not name the head it concerns.
- Rebuilding a published head computes every stage again; it does not reuse a stage of the published build. The builder's list of earlier code (`SAME_STAGE_CODE`) lies in the builder's own closure, which this version does not change.
- The command line prints the service's refusals in English with the web app's catalogs; a text they do not know is printed as the service wrote it, in Chinese, and so are the progress lines of a calculation.
