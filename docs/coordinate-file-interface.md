# Coordinate file interface

EEGLayoutLab imports and exports 8–64 electrode layouts (64 in balanced regions, or 8–63 in 1, 2, 3, 4, or 6 regions of ≥ 2 electrodes each), evaluated in the Ernie native coordinate frame. Coordinates can enter in five ways:

- an Ernie-native BIDS pair (`electrodes.tsv` + `coordsystem.json`), read directly;
- an MNI BIDS pair, mapped onto Ernie's scalp;
- a 10-05 electrode name list, looked up on Ernie's template cap;
- a digitized head-frame BIDS pair (e.g., `CapTrak`) with `NAS`, `LPA`, and `RPA` landmarks, registered onto Ernie;
- an MNE `.elc` or EEGLAB `.sfp` montage (read directly if carrying Ernie's template landmarks, else registered).

A coordinate-format [plugin](plugins.md) adds a reader or a writer of its own, used only when chosen ([format plugins](#format-plugins)).

Units are never guessed: Ernie-native and MNI BIDS require `mm`; digitized BIDS and `.elc` accept `mm`, `cm`, or `m`; `.sfp` uses the unit you pick; 10-05 name lists carry no coordinates. See the [BIDS EEG specification](https://bids-specification.readthedocs.io/en/stable/modality-specific-files/electroencephalography.html#electrodes-description-_electrodestsv) for standard column rules.

![Coordinate import, landmark ICP registration, scalp-node-table evaluation, export formats, and recorded EEG prior/subset pipelines](images/coordinate-and-eeg-pipeline.svg)

## Ernie-native files

Upload `electrodes.tsv` and `coordsystem.json` together (≤ 64 KiB each; matching BIDS prefixes allowed). TSV columns are `name`, `x`, `y`, `z`, and `region`.

Required declarations in `coordsystem.json`:

```json
{
  "EEGCoordinateSystem": "Other",
  "EEGCoordinateUnits": "mm",
  "EEGCoordinateSystemDescription": "Ernie native coordinate frame used by EEGLayoutLab, in millimetres.",
  "EEGLayoutLabCoordinateSystem": "ernie_native_mm",
  "EEGLayoutLabRegionIndexBase": 0,
  "EEGLayoutLabRegionDescription": "EEGLayoutLab region index, numbered continuously from zero."
}
```

`region` is numbered continuously from `0` across 1, 2, 3, 4, or 6 regions (balanced for 64 channels; ≥ 2/region for 8–63). Describe `region` via `EEGLayoutLabRegionDescription` or a matching `electrodes.json`. Files without a `region` column require picking a region count ([region assignment](#region-assignment-on-import)).

## MNI files

Accepted when `EEGCoordinateSystem` names an MNI space (`MNI152NLin6Asym`, other `MNI152*`, `MNI305`, `MNIColin27`, `IXI549Space`, or `ICBM452*`), `EEGLayoutLabCoordinateSystem` is absent, and units are `mm`.

Each point projects onto Ernie's scalp warped to MNI (`subject2mni_coords` via `toMNI/Conform2MNI_nonl.nii.gz`, target `MNI152NLin6Asym`), and its triangle's barycentric weights transfer it to Ernie's native scalp. Stretched triangles on the lower face, ears, and neck (> 3× stretch, ~4,800 of 104,864 triangles) are excluded, and points > 10 mm from the warped scalp are rejected. Mapped Ernie coordinates then face the standard evaluation checks (≤ 2 mm projection, admissible triangles, minimum spacing).

## 10-05 electrode names

A `.tsv`, `.csv`, or `.txt` file with columns `name,region` (or `name` alone plus a chosen region count) and 8–64 rows looks up positions on SimNIBS's 343-channel `EEG10-20_extended_SPM12` cap on Ernie (matching `standard64` within `1.5e-14 mm`). Matching is case-insensitive; legacy `T3/T4/T5/T6` map to `T7/T8/P7/P8`. Unknown or duplicate names are rejected.

## Digitized head-frame coordinates

A BIDS pair in another coordinate system (`CapTrak`, `ElektaNeuromag`, `EEGLAB`, `ACPC`, etc.) with `AnatomicalLandmarkCoordinates` for `NAS` (`Nasion`/`NZ`), `LPA`, and `RPA` is registered onto Ernie (`head-landmarks-surface/1`, `webapp/lib/head-registration.ts`). Optional `type` rows other than `EEG` (ground, reference, EOG) and all-`n/a` rows are skipped; remaining rows must give 8–64 uniquely named EEG electrodes.

Registration runs in three steps:

1. Build the Neuromag fiducial frame from `NAS`, `LPA`, and `RPA` in both spaces and align them with an isotropic starting scale.
2. Refine via weighted Horn ICP (up to 500 iterations, stopping below `1e-4 mm` movement), weighting the three landmarks 8× per electrode.
3. Project onto Ernie's scalp. Points > 10 mm from the scalp or scales outside `0.5–2` are rejected (usually indicating a wrong unit, frame, or landmark).

Verification checks (`webapp/scripts/check-head-registration.mjs`):

| Check | Median | Maximum |
| --- | --- | --- |
| Ernie's own positions after scaling (×1.07), rotation (25°, 8°), and shift | < 1e-4 mm | < 1e-4 mm |
| Same with 1.5 mm electrode and 3 mm landmark noise | ~3 mm | < 10 mm |
| MNE `standard_1005` on `fsaverage` vs. Ernie's 10-05 positions (64 names) | 10.0 mm | 22.9 mm |

The last row reflects inter-head anatomy (`fsaverage` occipital sites sit ~2 cm higher relative to `NAS/LPA/RPA` than Ernie's). Spherical template montages like MNE `biosemi64` are rejected—import their 10-05 names instead.

## MNE and EEGLAB montage files

Accepts `.elc` (ASA, `UnitPosition` required: `mm`, `cm`, or `m`) and `.sfp` (BESA/EGI, unit selected manually or via `--unit`), up to 64 KiB. Labels `Nz/NAS/Nasion/FidNz`, `LPA/FidT9`, and `RPA/FidT10` are read as landmarks; `CMS`, `DRL`, ground, head-shape, and HPI entries are skipped. Files in `mm` whose landmarks match Ernie's template within `1e-6 mm` load unchanged; all others go through landmark ICP registration and region assignment.

## Region assignment on import

Files without a `region` column assign 1, 2, 3, 4, or 6 balanced regions (`balanced-spatial/1`) via deterministic size-constrained k-means on Ernie coordinates (farthest-point initialization, exact linear-assignment updates, ordered anterior → posterior then left → right). Existing file regions are never overwritten.

## Electrode names

Names read from coordinate files (BIDS `electrodes.tsv`, `.elc`, `.sfp`, a format plugin's files) are kept as written. A 10-05 name list's names are written in the cap's spelling: `T3` → `T7`, `T4` → `T8`, `T5` → `P7`, `T6` → `P8`, and `fp1` or `FP1` → `Fp1`. In the browser, unnamed 8–63 channel layouts (e.g., search results) get the nearest unused 10-05 labels on Ernie (`defaultElectrodeNames` in `webapp/lib/design-decision.ts`, mirrored in `eeglayoutlab.workflows.coordinates.default_electrode_names`), while unnamed 64-channel layouts keep `E1`–`E64`. On the CLI, `eeglayoutlab export` writes `E1`…`EK` for unnamed layouts. On `/coordinates`, names for 8–63 channel layouts can be edited before evaluation and are stored as annotations outside the scientific cache key.

## Export

**Ernie native.** Writes `electrodes.tsv`, `coordsystem.json`, and `electrodes.json` with template landmarks (`NAS`, `LPA`, `RPA` from SimNIBS `eeg_positions/Fiducials.csv`) and `EEGLayoutLabPositionProvenance`.

**MNI.** Writes `space-MNI152NLin6Asym_electrodes.tsv`, `coordsystem.json`, and `electrodes.json` with MNI template landmarks (`ElectrodeCaps_MNI/Fiducials.csv`). Electrodes > 2 mm from the usable scalp are refused.

**MNE-Python and EEGLAB.**

- `electrodes.elc` (ASA, `UnitPosition mm`, landmarks `Nz/LPA/RPA`): load in MNE with `mne.channels.read_custom_montage("electrodes.elc", head_size=None)` (default `head_size` rescales to a 95 mm sphere), then `raw.set_montage(montage)`.
- `electrodes.sfp` (BESA/EGI, landmarks `FidNz/FidT9/FidT10`): load in EEGLAB with `pop_chanedit(EEG, 'load', {'electrodes.sfp', 'filetype', 'sfp'})`. Use `.elc` for MNE, since `.sfp` has no unit header.

Export refuses electrode names containing spaces or reserved landmark names (`Nz`, `LPA`, `FidT9`, `CMS`, etc.). Saved-layout exports prefix files with `eeg-<first 12 chars of record id>_`.

**Geometric head fit.** On `/coordinates`, the three-axis personalizer exports `eeg-personalized-montage/1` JSON and CSV in subject millimetres once spacing checks pass ([Three-axis geometric fit](model-and-metrics.md#three-axis-geometric-fit)).

**Layout figure.** Exports 2D azimuthal-equidistant SVG and 3× PNG figures centered on the `NAS–LPA–RPA` plane, colored and shaped by region, hiding overlapping labels by default.

## Format plugins

An enabled plugin of the `eeglayoutlab.coordinate_formats` group ([plugins](plugins.md)) reads or writes a format the built-ins do not, by explicit choice: `eeglayoutlab design FILE... --reader NAME` and `eeglayoutlab export DESIGN --writer NAME`, `read_coordinates(reader=)` and `export_coordinates(writer=)` in the [Python API](python-api.md), and the import page and its exports (through `POST /api/coordinates/read` and `/export`). A file's suffix only suggests a reader; the built-in formats are never replaced.

- **Input.** 1–16 files of at most 64 KiB, each hashed (SHA-256) as it is, then decoded as strict UTF-8 with one leading BOM removed and line endings kept. The plugin runs in the evaluation interpreter, within 30 s.
- **Points.** A reader gives named points in `mm`, `cm` or `m`, in Ernie's native frame or in a head frame with `NAS`, `LPA` and `RPA`. They are converted to millimetres, a head frame registered onto Ernie's scalp by its landmarks and projected, and checked as the built-in imports are (8–64 electrodes, the design's name rules, distinct points within the coordinate range, regions; the minimum spacing is the evaluation's `min_spacing_mm`, checked when the design is evaluated); points without regions need a region count (`--regions`, `region_count`), which assigns balanced regions as above.
- **Output.** A writer gives 1–16 files of at most 64 KiB of UTF-8. Every name is checked before any file is written or offered: a plain file name of at most 255 UTF-8 bytes, with no directory, no `..`, no leading dot and no control or direction character, names distinct as a case-insensitive file system compares them.
- **Provenance.** A design read by a plugin has an `electrode-coordinate-source/4` `source_metadata` (below), outside every computation key: equal canonical requests share one evaluation however their coordinates were read.

## Mapping data and checks

`scripts/build_ernie_mni_mapping.py` builds `webapp/public/data/ernie-scalp-mni.bin` and `ernie-mni-mapping.json` (SHA-256 verified by the browser):

| Check | Median | Maximum |
| --- | --- | --- |
| SimNIBS MNI cap → distance from warped Ernie scalp | 0.32 mm | 6.95 mm |
| Mapped to Ernie vs. charm's Ernie cap | 0.03 mm | 2.24 mm |
| Barycentric surface mapping vs. direct SimNIBS warp | 0.009 mm | 0.11 mm |
| Ernie → MNI → Ernie round trip (browser) | | < 0.001 mm |

Browser and Python mappings agree within `1e-4 mm` (`tests/test_ernie_mni_mapping.py`, `webapp/scripts/check-coordinate-interop.mjs`).

## Source metadata

Imports record bounded `source_metadata` on the electrode annotation (`electrode-coordinate-source/1` for Ernie native, `/2` for MNI/10-05 conversions, `/3` for head-frame registration, `.elc`/`.sfp`, and assigned regions, `/4` for a format plugin's conversion: the plugin's identity entry, its canonical options and each input file's name and SHA-256; [API formats](../contracts/api-formats.md)). Metadata travels into project snapshots and deliveries without changing request keys. After evaluation, the coordinate review computes per-electrode projection distances against the 2 mm Ernie limit using full-precision coordinates.
