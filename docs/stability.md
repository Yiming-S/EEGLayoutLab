# Stability and versions

This page says what of EEGLayoutLab is public, what a new version may change, and what stays readable. From 1.0.0 the public surface is frozen: a 1.x version may add to it, and only a major version breaks it (a 0.x minor version could change it) ([plan 0007](design/0007-one-zero-plan.md), decisions Q1 to Q6).

The surface's names are written down in [`contracts/public-surface.json`](../contracts/public-surface.json), made from the code by `scripts/public_surface.py`: the Python names and signatures, the plugin grammar, the reason codes, the commands with their options and exit codes, the environment variables and the format versions; a test fails when the file and the code differ. The members of the results (what a function returns, a command's error file) are not in it: the reference pages ([Python API](python-api.md), [command line](command-line.md), [API formats](../contracts/api-formats.md)) document them, and `tests/test_public_results.py` holds them. A change of the surface is made with the code that changes it and recorded in the [changelog](../CHANGELOG.md).

## What is public

- **The Python API:** `eeglayoutlab.api`, the names of its `__all__`, their parameters and the exceptions they raise, and `eeglayoutlab.api.__version__`. Its refusal classes are public by their names, their public bases and the attributes a caller reads (`reason`, `key`, `detail`, `package`, `geometry`, `event`), not by their modules or constructors ([Python API](python-api.md)).
- **The plugin API:** `eeglayoutlab.plugins` and `eeglayoutlab.plugins.testing` (the names of their `__all__`, the kit's `FINDING_CODES` and `CHECKS` among them); `python -m eeglayoutlab.plugins.testing` and its answer `eeglayoutlab-plugin-kit/1`; the entry-point groups `eeglayoutlab.noise_models`, `eeglayoutlab.metrics` and `eeglayoutlab.coordinate_formats`; the grammar of a plugin's declaration and its reason codes ([Plugins](plugins.md)).
- **The command line:** the commands, their arguments and options (named in full: an abbreviation is refused), their exit codes, the files they write, `eeglayoutlab doctor --json` and `eeglayoutlab --version` ([Command line](command-line.md)). Every command exits 0 when it is done, 1 when it failed once its work began, and 2 when it refused before beginning.
- **Reason codes:** the `reason` of a refusal, wherever a type, a result file or an answer carries one.
- **The environment variables:**

<!-- public-environment:start -->
| Variable | What it names |
| --- | --- |
| `EEGLAYOUTLAB_DATA_DIR` | The data directory: data packages, records and caches |
| `EEG_REPOSITORY_ROOT` | The scientific root, a source checkout (as `--root`) |
| `EEG_COMPUTE_PYTHON` | The interpreter that computes (as `--python`) |
<!-- public-environment:end -->

- **The formats a user keeps or exchanges,** named by their `schema` member (the last row by the value of another format's `format` member), with every version the code names. Where a format is an input, every version listed is read; the last of a family is the one written, unless the [API formats](../contracts/api-formats.md) say otherwise:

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
| Plugins | `eeglayoutlab-plugin-kit/1` |
| A value of a `format` member (no `schema`) | `extension/1`: the `format` of an `electrode-coordinate-source/4`, the source of a design a reader plugin read |
<!-- public-formats:end -->

## What is not public

- **The HTTP API** between the web app and the local service. It is documented ([API formats](../contracts/api-formats.md)) and versioned by the `X-EEG-API-Version` header, and the page asks for a reload when the version changes, but a minor version may change it (Q2).
- **Every other module of `eeglayoutlab`,** and every name of the public modules that `__all__` does not list.
- **The layouts of the data directory and of a workspace.** Read and change them with the commands, the app and the Python API.
- **Other environment variables,** such as those of the hosted edition, the web app's build and the tests.
- **`python -m eeglayoutlab.workers.*`,** the workers that the service and the command line start.
- **The maintainer's tools:** `eeglayoutlab data build` and the format it writes (`eeglayoutlab-data-catalog/1`), and `eeglayoutlab examples run --update-expected`. They are documented for the maintainer and may change in any version.
- **Text meant for people:** the wording and the language of messages, progress, help and reports, such as the lines of `eeglayoutlab plugins check` (Q6). Types, `reason` codes, exit codes and schema names are what programs rely on.
- **The addresses of the app's pages.** Old addresses are redirected through 1.x (0004, section 9).

## What a version may change

Versions are MAJOR.MINOR.PATCH.

- **A patch version** fixes defects. It changes no public name, parameter, option, exit code, reason code or format.
- **A minor version** may add: a function, a parameter with a default, a command, an option, a reason code, a format or a new version of one. It may also change what is not public, and keys and numbers (below).
- **A major version** may remove or change what is public.
- **Deprecation.** A public name, option or format to be removed is deprecated first, in a minor version, with a `DeprecationWarning` (or a message on the command line) and an entry in the changelog. It is removed only in the next major version.

**What may be added to what exists.** Through 1.x:

- A format the code writes (a result, a record, a report, an answer) may gain members without a new version of its schema. A program that reads it ignores the members it does not know.
- A format the code reads keeps refusing members it does not know. A minor version may add an optional member to an input; an earlier version refuses an input that holds it.
- A plugin protocol never gains a required method or attribute: a new capability is a new protocol, which a plugin may implement or not. A value class of `eeglayoutlab.plugins` gains only fields with defaults. `EvaluatedLayout.SCORES` stays as it is; a new score would go in a separate, optional member.
- A plugin's `capabilities: {}` keeps meaning the bounds of 1.0 (evaluation of 8 to 64 electrodes on Ernie): a plugin is used in more actions or heads that a 1.x version opens only when its `capabilities` name them ([Plugins](plugins.md)).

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
- `channels`, `pareto` and `design` check their input and compute in one step: a numerical failure there that Python raises as a `ValueError` (NumPy's `LinAlgError`) exits 2, as a refusal does, not 1.
- Four refusal classes of the Python API (`PluginRunError`, `FormatRunError`, `MappedLayoutRefusal`, `HeadSearchRefusal`) do not survive a pickle: their modules are in the workers' closures, which this version does not change.
