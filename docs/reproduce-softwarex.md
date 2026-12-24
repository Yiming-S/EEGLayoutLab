# Reproduce the SoftwareX examples

Use EEGLayoutLab **v1.0.0** for Figure 2 and Table 1. On Apple Silicon macOS, the public Ernie base archive supplies all the model data for both. You can run the built-in examples from this repository. To check both layouts in Figure 2, you also need the coordinate files and scripts in the article's reproduction archive.

## Install the version used for Figure 2 and Table 1

Check the [Apple Silicon prerequisites](source-installation.md#requirements). Open a terminal in a new directory and run the following commands.

```sh
git clone --branch v1.0.0 --single-branch https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
git rev-parse HEAD
```

The article's scripts check for commit `628a9d8639ba593df9b3245a0e940f89c41fb677`. Stay in this checkout for the calculations. Follow the instructions on this page even if the copy of this guide at the original tag describes an older release.

```sh
python3 scripts/setup_local.py --smoke
```

Setup builds the web app, installs the scientific runtime and checks the 21 files in the [public Ernie base archive](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0). The smoke test runs examples 1, 2 and 4. To save their outputs, run the following command with a new output directory.

```sh
.venv/bin/eeglayoutlab examples run --skip-cross-head --out-dir "$PWD/example-outputs"
```

The three examples check 30 values against [the reference scores](../examples/expected.json) with an absolute tolerance of `1e-6`. Examples 1 and 2 give the standard and compact layouts in Table 1. Example 4 searches for layout A in Figure 2.

## Compare the two eight-electrode layouts

Extract the article's reproduction archive outside the source checkout. Set `review_dir` to its `examples` directory. Run the following commands from the v1.0.0 checkout. Choose fresh output directories on each run.

```sh
review_dir=/absolute/path/to/EEGLayoutLab-reproduction-v1.0.0/examples
.venv/bin/python "$review_dir/attachments/table1/check_table1.py" \
  --out-dir "$PWD/table1-replay"
.venv/bin/python "$review_dir/attachments/bilateral-ear-8-layouts/replay_figure2.py" \
  --checkout "$PWD" --out-dir "$PWD/figure2-outputs"
```

The first script checks the ten values in Table 1 and the coordinates of layout A. The second evaluates both sets of coordinates, checks the exported files and uses the archived search regions to recover the area in Figure 2.

To compare the layouts in the browser, start the app with a new workspace.

```sh
.venv/bin/eeglayoutlab serve "$PWD/figure2-workspace"
```

Create a project and import `layout-A.csv` and `layout-B.csv` from `attachments/bilateral-ear-8-layouts/` under **Layout → Coordinate Import**. Use Ernie, 4 mm minimum spacing and seed 42. Leave the offset radius at 6 mm with perturbation off. The 35 mm radius applies to the original search around each ear. Save both evaluations and open **Analysis → Compare Layouts**. The minimum distances between electrode centers should be 17.44 mm for A and 16.25 mm for B. The attachment's README covers saving, reopening and exporting the comparison.

## Recorded EEG studies

The article uses independent research scripts for the analyses of recorded EEG. See `tables/README.md` in the reproduction archive. The supplied inputs reproduce five rows of Tables 2 and S1 and the daily-score analysis in Table S2. For the sixth row, supply the original BETA files locally. The archive gives the source and the command to regenerate the inputs.

The model inputs for the original recording studies include the [Ernie base and scalp-node table](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0). The table replays use stored scores and do not need those models.

## Optional cross-head example

Example 3 uses 11 heads. The full set comprises `base`, `scalp-node-table`, `head-ernie_xh` and ten IXI packages (about 15.1 GB in total). The ten IXI packages remain unavailable for public download. If you have a local mirror, check that its manifests match the [package index](../data/packages.json) for your checkout. The 0.3.0 and 1.0.0 manifests differ even where the archives contain identical data.

For a matching mirror with a checksum list, run the following from the installed checkout. On Linux x86_64, use `sha256sum -c` in place of `shasum -a 256 -c`.

```sh
eeglayoutlab_packages=/absolute/path/to/model-mirror
(cd "$eeglayoutlab_packages" && shasum -a 256 -c SHA256SUMS.txt) &&
.venv/bin/eeglayoutlab data install --examples --from "$eeglayoutlab_packages" &&
.venv/bin/eeglayoutlab data verify &&
.venv/bin/eeglayoutlab examples run --out-dir "$PWD/four-examples"
```

Check for four completed examples, 39 scores within `1e-6` of the reference values and 11 completed heads in `four-examples/03-cross-head/study.json`. See [data packages](data-packages.md) for package formats and licenses.

### Archived four-example run

Section S9 describes an earlier run at [EEGLayoutLab 0.3.0](https://github.com/Yiming-S/EEGLayoutLab/tree/bdabbff9539c46e352b65ac1282cc6c8a0e502d4). In that check the maximum absolute difference across 39 reference values was 0 on Apple Silicon macOS and `2.69e-14` on Ubuntu 24.04.5 x86_64. To repeat that run, use a separate clone and the 0.3.0 mirror. From a fresh directory run the following commands.

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git EEGLayoutLab-legacy
cd EEGLayoutLab-legacy
git checkout --detach bdabbff9539c46e352b65ac1282cc6c8a0e502d4
```

On Apple Silicon macOS, run `python3 scripts/setup_local.py --smoke`. On Linux x86_64, follow the [Linux prerequisites](source-installation.md#linux-x86_64), set `eeglayoutlab_packages` to your 0.3.0 mirror and run `python3 scripts/setup_local.py --install-table --from "$eeglayoutlab_packages" --smoke`. Then run the optional cross-head commands above in the legacy checkout with the 0.3.0 mirror.
