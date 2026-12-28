# Reproduce the SoftwareX examples

Use [commit `72eb035`](https://github.com/Yiming-S/EEGLayoutLab/tree/72eb035717cc4881adf722dc62a53d9c8d599f84) for Figure 2 and Table 1. The application reports 1.1.0, but the `v1.1.0` tag predates the search correction. The corrected search keeps all eight positions in A and replaces two right-ear positions in B compared with v1.0.0.

On Apple Silicon macOS, the repository and the public Ernie base are enough to run both searches and check Table 1. The article’s reproduction archive lets you compare the coordinates with the saved layouts and redraw the figure.

## Install the version used for Figure 2 and Table 1

Check the [Apple Silicon prerequisites](source-installation.md#requirements), including Node.js 22.18 or later and npm. Keep this page open. The guide inside the calculation checkout describes an earlier version. Start in an empty directory.

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
git checkout --detach 72eb035717cc4881adf722dc62a53d9c8d599f84
git rev-parse HEAD
```

Check that Git prints `72eb035717cc4881adf722dc62a53d9c8d599f84`. Run the remaining commands from this checkout in the same terminal. Use fresh output directories for each run.

```sh
python3 scripts/setup_local.py --rebuild-webapp --smoke
.venv/bin/python scripts/data_bundle.py verify
```

Setup builds the interface, installs the scientific runtime and runs examples 1, 2 and 4. The data check should report 21 verified files from the [Ernie base archive](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0).

## Check Table 1 and search for layout A

Save the outputs of the three examples. The command checks 30 values against [the reference scores](../examples/expected.json) with an absolute tolerance of `1e-6`.

```sh
.venv/bin/eeglayoutlab examples run --skip-cross-head --out-dir "$PWD/example-outputs"
```

Read `result.nominal` in `request.result.json` under `example-outputs/01-standard64` and `example-outputs/02-compact-search`. Table 1 uses the fixed coordinates evaluated with seed 42. The compact layout has a localization utility of **0.3101** in this evaluation. The search uses a different noise seed and reports 0.3111.

| Layout | Field reconstruction | Lower-tail sensitivity | Localization utility | Median error (mm) | 90th percentile (mm) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard 64 | 1.0000 | 1.0000 | 1.0000 | 10.75 | 20.80 |
| Compact 64 | 0.7278 | 0.2085 | 0.3101 | 19.77 | 44.63 |

## Compare the two eight-electrode layouts

[Example 4](../examples/04-eight-channel/search.json) searches for layout A. It places four electrodes around each ear (AL and AR) within a 35 mm radius and requires at least 4 mm between centers. For B, change only the objective to `composite`. Both searches use the default 135-second limit.

```sh
printf '%s\n' '{"region_count":2,"radius_mm":35,"mode":"preset","mask_codes":["AL","AR"],"electrode_count":8,"objective_mode":"composite"}' > example-outputs/search-B.json
.venv/bin/eeglayoutlab search example-outputs/search-B.json --out-dir figure2-search
.venv/bin/eeglayoutlab design figure2-search/search-B.result.json --out figure2-search/B.json
.venv/bin/eeglayoutlab export figure2-search/B.json --format bids --out-dir figure2-search/files
.venv/bin/eeglayoutlab evaluate --design figure2-search/B.json --action evaluate \
  --radius 6 --seed 42 --min-spacing 4 --out-dir figure2-search/evaluation
```

Compare `result.nominal` in the two `request.result.json` files under `example-outputs/04-eight-channel` and `figure2-search/evaluation`. The 6 mm offset radius is inactive during fixed-coordinate evaluation. The shortest distance between centers is `result.geometry.minimum_chord_distance_mm` in the respective `search.result.json` and `search-B.result.json` files.

| Figure 2 | Minimum spacing | Field reconstruction | Lower-tail sensitivity |
| --- | ---: | ---: | ---: |
| A, default | 17.44 mm | 0.6286 | 0.1911 |
| B, composite | 27.97 mm | 0.6394 | 0.1895 |

The layouts share five positions. B scores 1.08 percentage points higher on field reconstruction. A scores 0.16 percentage points higher on lower-tail sensitivity.

## Check the saved coordinates with the article’s archive

Extract `EEGLayoutLab-reproduction-72eb035.zip` outside the checkout. Replace the path below with the extracted `examples` directory. Keep the two attachment folders together.

```sh
review_dir="/absolute/path/to/EEGLayoutLab-reproduction-72eb035/examples"
(cd "$review_dir" && shasum -a 256 -c SHA256SUMS.txt)
figure2_case="$review_dir/attachments/bilateral-ear-8-layouts"
.venv/bin/python "$review_dir/attachments/table1/check_table1.py" \
  --out-dir "$PWD/table1-replay"
.venv/bin/python "$figure2_case/replay_figure2.py" \
  --checkout "$PWD" --out-dir "$PWD/figure2-outputs"
cmp example-outputs/04-eight-channel/files/electrodes.tsv figure2-outputs/A/bids/electrodes.tsv
cmp figure2-search/files/electrodes.tsv figure2-outputs/B/bids/electrodes.tsv
```

The first script checks all ten values in Table 1 and the coordinates of A. The second scores both saved layouts in the CLI and Python API and checks the coordinate exports. Each `cmp` prints nothing when the exported electrode names, positions and region assignments match. If a search hits its time limit, check the saved-coordinate scores separately. See the attachment’s README for the figure drawing command.

## Save, reopen and export in the browser

```sh
.venv/bin/eeglayoutlab serve "$PWD/figure2-workspace"
```

1. Create a project. Under **Layout → Coordinate Import**, load `layout-A.csv` from the folder named by `figure2_case`. Use Ernie, 4 mm minimum spacing, seed 42 and a 6 mm offset radius with perturbation off. Choose **Evaluate current coordinates**, export the coordinates and save the layout. Repeat for `layout-B.csv`.
2. Under **Analysis → Compare Layouts**, select both evaluations. Save the comparison settings, reopen the project and choose **Open saved comparison**.
3. Export the comparison report and JSON. Check the distances and scores above and re-import each CSV to verify all eight electrodes.

The CSVs specify the electrodes and their regions but omit the region boundaries. The browser therefore displays “Not provided” for region area. The replay script uses the saved region vertices and Ernie surface to recover 41.78 cm² for each layout.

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
