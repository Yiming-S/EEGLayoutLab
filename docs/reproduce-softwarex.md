# Reproduce the SoftwareX examples

The SoftwareX draft uses EEGLayoutLab 0.3.0 at commit `bdabbff9539c46e352b65ac1282cc6c8a0e502d4`. The examples use the versioned base data, the nominal Ernie scalp-node table and the eleven head packages listed in the code's data index. The recorded-EEG studies have separate protocols and inputs.

## Start on Apple Silicon macOS

Install the [source setup prerequisites](source-installation.md#requirements), including Apple Silicon Miniforge and Node.js 22.18 or newer. Open a Terminal and run:

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
git checkout --detach bdabbff9539c46e352b65ac1282cc6c8a0e502d4
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

Setup downloads the [public base bundle](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0), checks its 21 files against the pinned base manifest, builds the locked runtime and web interface, and runs Examples 1, 2 and 4. The v0.2.0 release supplies the **data asset** in this procedure. The checkout command above selects the code used in the manuscript. Quickstart opens the browser on a loopback address. Stop the service with Ctrl+C before continuing in the same Terminal.

## Run all four examples with the matching model packages

The complete data set is about 15.1 GB. It contains the named `base` and `scalp-node-table` packages, `head-ernie_xh` and ten IXI heads. Keep the package manifests and their matching `.tar` archives together in one directory. The public legacy base bundle and the named `base` archive contain the same manifest-checked base files and use different archive formats.

The full mirror is staged locally for release. A reader with the mirror directory can verify and install the packages against `data/packages.json` in the pinned checkout:

```sh
eeglayoutlab_packages=/absolute/path/to/model-mirror
(cd "$eeglayoutlab_packages" && shasum -a 256 -c SHA256SUMS.txt)
.venv/bin/eeglayoutlab data install --examples --from "$eeglayoutlab_packages" --compose
.venv/bin/eeglayoutlab data verify
.venv/bin/eeglayoutlab examples run --out-dir examples/outputs
```

On Linux x86_64, use the [Linux setup prerequisites](source-installation.md#linux-x86_64), `sha256sum -c SHA256SUMS.txt` to check the mirror, and run `python3 scripts/setup_local.py --install-table --from "$eeglayoutlab_packages" --smoke` before the three `eeglayoutlab` commands. Linux needs the nominal table before the smoke check because its runtime evaluates coordinates from the table.

Accept a complete replay when the last command reports that **4 of 4 examples** match `examples/expected.json` within `0.000001`. The cross-head output at `examples/outputs/03-cross-head/study.json` must report eleven completed cases. Three examples are enough for the base installation check on macOS.

See [data packages](data-packages.md) for the package format, checksums and source licenses.
