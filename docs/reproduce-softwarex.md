# Reproduce the EEGLayoutLab examples and check the study results

Use [commit `72eb035`](https://github.com/Yiming-S/EEGLayoutLab/tree/72eb035717cc4881adf722dc62a53d9c8d599f84) for Figure 2 and Table 1. The application displays 1.1.0. The search correction came after the `v1.1.0` tag and changed two positions near the right ear in layout B. Keep this guide open when you switch to the calculation commit. Its bundled instructions refer to an earlier version.

Download `EEGLayoutLab-Zenodo-72eb035.zip` from [Zenodo](https://doi.org/10.5281/zenodo.25859526) (version `72eb035-group.2`). Extract it outside the software checkout. The archive’s top-level `REPRODUCE.md` gives the same commands. In the extracted directory, verify the files with `shasum -a 256 -c SHA256SUMS.txt` on macOS or `sha256sum -c SHA256SUMS.txt` on Linux.

| Goal | Required inputs |
| --- | --- |
| Repeat the searches in Figure 2 and check Table 1 | Apple Silicon Mac, macOS 14 or later, the software and the public Ernie base. Use the archive to verify coordinates and redraw the figure. |
| Check the recorded EEG results | [Group files and Python 3.11](#recorded-eeg-studies). R04 channel selection also uses Node.js 26.5.0. The group checks require no head model or recordings. |
| Refit reconstructors and repeat the bootstrap for BETA | [The 70 original Tsinghua files](#repeat-the-beta-analysis-from-recordings) and the fixed design in the archive. |

For the EEG tables alone, skip the software installation and go to [Recorded EEG studies](#recorded-eeg-studies).

## Install the version used for Figure 2 and Table 1

Check the [Apple Silicon prerequisites](source-installation.md#requirements), including Node.js 22.18 or later and npm. Use the commands in this guide throughout. Start in an empty directory.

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

Save the outputs of the three examples. The command checks 30 values against [the reference scores](https://github.com/Yiming-S/EEGLayoutLab/blob/72eb035717cc4881adf722dc62a53d9c8d599f84/examples/expected.json) with an absolute tolerance of `1e-6`.

```sh
.venv/bin/eeglayoutlab examples run --skip-cross-head --out-dir "$PWD/example-outputs"
```

Read `result.nominal` in `request.result.json` under `example-outputs/01-standard64` and `example-outputs/02-compact-search`. Table 1 uses the fixed coordinates evaluated with seed 42. The compact layout has a localization utility of **0.3101** in this evaluation. The search uses a different noise seed and reports 0.3111.

| Layout | Field reconstruction | Lower-tail sensitivity | Localization utility | Median error (mm) | 90th percentile (mm) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard 64 | 1.0000 | 1.0000 | 1.0000 | 10.75 | 20.80 |
| Compact 64 | 0.7278 | 0.2085 | 0.3101 | 19.77 | 44.63 |

## Compare the two eight-electrode layouts

[Example 4](https://github.com/Yiming-S/EEGLayoutLab/blob/72eb035717cc4881adf722dc62a53d9c8d599f84/examples/04-eight-channel/search.json) searches for layout A. It places four electrodes around each ear (AL and AR) within a 35 mm radius and requires at least 4 mm between centers. For B, change only the objective to `composite`. Both searches use the default 135-second limit.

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

The layouts share five positions. The search required 4 mm spacing. The 17 mm mount in the article is an example of checking clearance after the search. The maximum spacing setting at this revision is 12 mm. B scores 1.08 percentage points higher on field reconstruction. A scores 0.16 percentage points higher on lower-tail sensitivity.

## Check the saved coordinates with the article’s archive

Set `review_dir` to the extracted `examples` directory. Keep the two attachment folders together. Run the commands from the software checkout.

```sh
review_dir="/absolute/path/to/EEGLayoutLab-Zenodo-72eb035/examples"
(cd "$review_dir" && shasum -a 256 -c SHA256SUMS.txt)
figure2_case="$review_dir/attachments/bilateral-ear-8-layouts"
.venv/bin/python "$review_dir/attachments/table1/check_table1.py" \
  --out-dir "$PWD/table1-replay"
.venv/bin/python "$figure2_case/replay_figure2.py" \
  --checkout "$PWD" --out-dir "$PWD/figure2-outputs"
cmp example-outputs/04-eight-channel/files/electrodes.tsv figure2-outputs/A/bids/electrodes.tsv
cmp figure2-search/files/electrodes.tsv figure2-outputs/B/bids/electrodes.tsv
```

The first script checks all ten values in Table 1 and the coordinates of A. The second scores both saved layouts in the CLI and Python API and checks the coordinate exports. Each `cmp` prints nothing when the exported electrode names, positions and region assignments match. If a search hits its time limit, check the saved-coordinate scores separately. To redraw Figure 2 from the saved scores and coordinates, run the next command in the same shell.

```sh
.venv/bin/python "$figure2_case/draw_figure2.py" --out-svg "$PWD/figure2.svg"
cmp "$PWD/figure2.svg" "$review_dir/figures/bilateral-ear-8-comparison.en.svg"
```

## Save, reopen and export in the browser

Use the same terminal in the software checkout. This command creates a separate workspace and data directory for each run. Keep the service running while you reopen the saved project. To revisit it later, use the printed directory as `run_dir` and repeat only the final command. For the optional automated browser test, use the separate instructions in `examples/attachments/bilateral-ear-8-layouts/README.md` from the archive.

```sh
run_dir="$(mktemp -d "$PWD/figure2-manual.XXXXXXXX")" || exit 1
printf 'Manual replay directory: %s\n' "$run_dir"
EEGLAYOUTLAB_DATA_DIR="$run_dir/data" .venv/bin/eeglayoutlab serve "$run_dir/workspace"
```

1. Create a project. Under **Layout → Coordinate Import**, load `layout-A.csv` from the folder named by `figure2_case`. Use Ernie, 4 mm minimum spacing, seed 42 and a 6 mm offset radius with perturbation off. Choose **Evaluate current coordinates**, export the coordinates and save the layout. Repeat for `layout-B.csv`.
2. Under **Analysis → Compare Layouts**, select both evaluations. Save the comparison settings, reopen the project and choose **Open saved comparison**.
3. Export the comparison report and JSON. Check the distances and scores above and re-import each CSV to verify all eight electrodes.

The CSVs specify the electrodes and their regions but omit the region boundaries. The browser therefore displays “Not provided” for region area. The replay script uses the saved region vertices and Ernie surface to recover 41.78 cm² for each layout.

## Recorded EEG studies

Open a separate terminal in the extracted `EEGLayoutLab-Zenodo-72eb035` directory. The following commands use the group data in this archive. Choose fresh output directories for each run.

```sh
cd tables
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B verify_groups.py --out results-2
.venv/bin/python -B table-s2/replay_table.py --out results-s2
```

**Tables 2 and S1.** Open `results-2/table-2.md` and `results-2/table-s1.md`. For each of the six rows the script ranks the same candidate layouts by decreasing simulation score and increasing mean distance to the withheld targets. It compares the mean reconstruction errors at the first choice (D1) and across the top ten (D10). Positive differences favor simulation. The geometry rule here uses the withheld targets. The browser's standard comparison uses 64 reference sites. The script also checks the three comparisons in Section S4.

**Table S2.** Open `results-s2/table-s2.md`. Sample sizes, method means and standard deviations of paired differences give all four paired differences and their 95% t intervals. The complete-case estimates are −1.68 percentage points for balanced accuracy and +4.49 percentage points for the reduction in reconstruction error. The group files cannot reconstruct individual decisions or daily scores.

**Other checks.** Keep the same terminal in `tables`. Use Node.js 26.5.0 for the third command.

```sh
.venv/bin/python -B ../studies/ranks/check_ranks.py
.venv/bin/python -B ../studies/cho2017/check.py
node ../studies/r04/replay_group.mjs
```

The first script recomputes four rank correlations and displays their original intervals. The second checks four Cho2017 contrasts from 43 layout means. The third repeats channel selection and computes mean test errors from the R04 training and test group covariances. The frontal-pole analysis in `studies/frontal-pole.md` reports group contributions. Repeating the decomposition requires individual target errors.

**Bootstrap intervals.** For Table 2, Section S4, Cho2017 and the supplementary Stieger bootstrap checks, the archive stores two adjacent ordered values at each interval endpoint. The scripts check the interpolation between those values. New participant resamples require individual inputs. The t intervals in Table S2 can be computed directly from group statistics.

### Repeat the BETA analysis from recordings

BETA is the only Table 2 study with a script in this archive that starts from recordings. Get `S1.mat` through `S70.mat` from the [Tsinghua BETA Database](https://bci.med.tsinghua.edu.cn/download.html). Use the release specified in `tables/table2/BETA.md`. From the same `tables` directory, run the following command after setting the data path.

```sh
BETA_MAT=/absolute/path/to/extracted/mat
.venv/bin/python -B table2/replay_table.py --beta-mat "$BETA_MAT" --out results-beta
```

The script checks the recordings, applies the original screening rules, fits the reconstruction models and repeats 2,000 bootstrap draws with the supplied layout design. In `results-beta/beta.json`, D1 should round to +0.0057 and D10 to −0.0389. This check requires no additional model files.

The authors reran all six analyses from recordings using the original study scripts. Section S5 documents those runs. For the other five rows, repeating the analyses from scratch requires the source recordings, study-specific procedures and matching model inputs, including the [Ernie base and scalp-node table](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0). The group files omit participant records, training and test matrices and resampling indices. Checking the Stieger predictions requires trial data and fitted classifiers.

## Optional cross-head example

Example 3 uses 11 heads. The full set comprises `base`, `scalp-node-table`, `head-ernie_xh` and ten IXI packages (about 15.1 GB in total). The ten IXI packages remain unavailable for public download. If you have a local mirror, check that its manifests match the [package index](https://github.com/Yiming-S/EEGLayoutLab/blob/72eb035717cc4881adf722dc62a53d9c8d599f84/data/packages.json) for your checkout. The 0.3.0 and 1.0.0 manifests differ even where the archives contain identical data.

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

Section S9 reports measurements with [EEGLayoutLab 0.3.0](https://github.com/Yiming-S/EEGLayoutLab/tree/bdabbff9539c46e352b65ac1282cc6c8a0e502d4). In that check the maximum absolute difference across 39 reference values was 0 on Apple Silicon macOS and `2.69e-14` on Ubuntu 24.04.5 x86_64. To repeat that run, use a separate clone and the 0.3.0 mirror. From a fresh directory run the following commands.

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git EEGLayoutLab-legacy
cd EEGLayoutLab-legacy
git checkout --detach bdabbff9539c46e352b65ac1282cc6c8a0e502d4
```

On Apple Silicon macOS, run `python3 scripts/setup_local.py --smoke`. On Linux x86_64, follow the [Linux prerequisites](source-installation.md#linux-x86_64), set `eeglayoutlab_packages` to your 0.3.0 mirror and run `python3 scripts/setup_local.py --install-table --from "$eeglayoutlab_packages" --smoke`. Then run the optional cross-head commands above in the legacy checkout with the 0.3.0 mirror.
