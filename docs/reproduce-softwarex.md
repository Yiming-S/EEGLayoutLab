# Reproduce the SoftwareX examples

The SoftwareX manuscript uses EEGLayoutLab `0.3.0` at commit `bdabbff9539c46e352b65ac1282cc6c8a0e502d4` with the `base` package, nominal Ernie `scalp-node-table`, and eleven head packages.

## Start on Apple Silicon macOS

Install the [source prerequisites](source-installation.md#requirements) (Apple Silicon Miniforge and Node.js 22.18+), then run:

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
git checkout --detach bdabbff9539c46e352b65ac1282cc6c8a0e502d4
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

Setup downloads and verifies the [public v0.2.0 base bundle](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0), builds the pinned runtime and frontend, and runs Examples 1, 2, and 4. Quickstart opens the app in your browser; press **Ctrl+C** to stop before continuing in the same terminal.

## Run all four examples with the matching model packages

The full mirror is ~15.1 GB (`base`, `scalp-node-table`, `head-ernie_xh`, and 10 IXI heads; keep manifests and `.tar` archives in one directory). The ten IXI heads are not published yet, so the maintainers supply this mirror. Verify and run:

```sh
eeglayoutlab_packages=/absolute/path/to/model-mirror
(cd "$eeglayoutlab_packages" && shasum -a 256 -c SHA256SUMS.txt)
.venv/bin/eeglayoutlab data install --examples --from "$eeglayoutlab_packages"
.venv/bin/eeglayoutlab data verify
.venv/bin/eeglayoutlab examples run --out-dir examples/outputs
```

On Linux x86_64, follow the [Linux prerequisites](source-installation.md#linux-x86_64), verify with `sha256sum -c SHA256SUMS.txt`, and run `python3 scripts/setup_local.py --install-table --from "$eeglayoutlab_packages" --smoke` before the three `eeglayoutlab` commands.

The replay passes when `examples run` reports **4 of 4 examples** matching `examples/expected.json` within `1e-6`, and `examples/outputs/03-cross-head/study.json` shows all 11 completed heads. See [data packages](data-packages.md) for package formats and licenses.
