# Copyright and third-party notices

© 2026 Yiming Shen for original EEG Layout Lab code and documentation.

EEG Layout Lab is a community-oriented research software project supporting EEG research, education, and scientific collaboration.

The project's original source code and accompanying documentation are licensed under the [GNU General Public License version 3 only (GPL-3.0-only)](LICENSE). Third-party software and materials, including Ernie data and its derived scientific and display assets, retain their respective licenses below.

## SimNIBS

The native computation environment uses **SimNIBS 4.6.0**, published by the SimNIBS developers. Its package declares **GPL-3.0-only**. The runtime setup obtains upstream software; the source checkout does not contain a copied installation.

- [SimNIBS 4.6.0 source](https://github.com/simnibs/simnibs/tree/v4.6.0)
- [Upstream GPL version 3 license text](https://raw.githubusercontent.com/simnibs/simnibs/v4.6.0/LICENSE.txt)
- [SimNIBS releases](https://github.com/simnibs/simnibs/releases/tag/v4.6.0)

The table-mode and installed conda environments use **cortech 0.1** (`simnibs/cortech`), published by the SimNIBS developers under **GPL-3.0-only**, for surface triangle projection (`cortech.Surface.project_points`); see [`packaging/conda-forge/cortech/README.md`](packaging/conda-forge/cortech/README.md). Compiled builds link CGAL, GMP, MPFR, Eigen, and Boost headers, each governed by its upstream license.

Preserve upstream copyright and license files with redistributed SimNIBS and cortech material. Distribution of runtime binaries and any corresponding-source obligations are governed by the upstream licenses.

## Ernie head model and derived data

The Ernie inputs originate from **SimNIBS example dataset v4.1**. The release states **© SimNIBS developers 2024**, under **Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)**. The dataset's release-specific license is distinct from the SimNIBS software license.

- [Official dataset release and attribution](https://github.com/simnibs/example-dataset/releases/tag/v4.1)
- [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)
- [Dataset documentation](https://simnibs.github.io/simnibs/build/html/dataset.html)

The separately supplied numerical bundle includes selected Ernie inputs and derived arrays, with exact identities in [`data/manifest.json`](data/manifest.json) and provenance in [`data/SOURCES.md`](data/SOURCES.md). Derived files include candidate geometry, surface-admission information, scalp mappings, source arrays, lead fields, and model-dependent result records. Preserve the dataset attribution, license link, noncommercial condition, and description of modifications when sharing those materials.

The anatomical display under `webapp/public/models/ernie/` contains selected scalp and gray-matter surface components. Coordinates are converted from millimetres to metres and rounded into display buffers. These buffers are for visualization; they do not replace the original scientific mesh. Their [`manifest`](webapp/public/models/ernie/manifest.json) and [`asset notice`](webapp/public/models/ernie/README.md) document the transformations and source identity.

`webapp/public/data/ernie-scalp-mni.bin` and [`ernie-mni-mapping.json`](webapp/public/data/ernie-mni-mapping.json) are also derived from the Ernie example dataset and keep its CC BY-NC 4.0 terms. They contain the SimNIBS nonlinear Ernie-to-MNI warp sampled at the display scalp vertices, Ernie's charm-placed `EEG10-20_extended_SPM12` cap positions and fiducials, and the MNI fiducials from the SimNIBS 4.6.0 `ElectrodeCaps_MNI` resources (GPL-3.0-only). [`scripts/build_ernie_mni_mapping.py`](scripts/build_ernie_mni_mapping.py) records every input hash.

`webapp/public/data/single_head_optimization.json`, `fixed64_results.json` and `retention-example.json` are numerical results computed on the Ernie head model, from the frozen source arrays and forward bank described in [`data/SOURCES.md`](data/SOURCES.md). They are derived data and keep the CC BY-NC 4.0 terms. `webapp/public/data/biosemi64_reference.json` is not Ernie data: its positions come from MNE-Python 1.11.0's built-in `biosemi64` montage (BSD-3-Clause). A `NOTICE.md` in [`webapp/public/models/ernie/`](webapp/public/models/ernie/NOTICE.md) and in [`webapp/public/data/`](webapp/public/data/NOTICE.md) lists every file in that directory with its terms.

The added `source-roi-cortex.bin` displays the original left/right **central cortical surfaces** used for the frozen source geometry. Its vertices are converted to float32 metres, normals are packed as int8, and triangles are reordered into atlas-defined material groups; geometry is not deformed or simplified. `source-roi.json` records source checksums and the exact mapping. The Ernie data attribution and CC BY-NC 4.0 terms above apply to these derived surfaces.

The six research ROIs merge Desikan–Killiany labels from the `aparc_DK40` annotations distributed with SimNIBS. Existing registered-sphere label transfer to Ernie is reproduced and checked against the frozen source archive; these are project-defined ROI groupings of atlas parcels, not a new atlas or manual individual segmentation. Atlas material retains its upstream notices. See [Desikan et al. (2006)](https://doi.org/10.1016/j.neuroimage.2006.01.021), [FreeSurfer cortical parcellation documentation](https://www.freesurfer.net/fswiki/CorticalParcellation), and [SimNIBS surface ROI analysis](https://simnibs.github.io/simnibs/build/html/tutorial/analysis.html#roi-analysis-using-surfaces).

## IXI Dataset head models (optional cross-head packages)

Optional cross-head validation packages (`head-ixi002`, `head-ixi012`, `head-ixi013`, `head-ixi015`, `head-ixi017`, `head-ixi019`, `head-ixi020`, `head-ixi035`, `head-ixi230`, `head-ixi231`) derive individual head segmentations, scalp surfaces, cortical source spaces, surface-admissibility masks, and scalp-node forward tables from MRI scans in the [IXI Dataset](https://brain-development.org/ixi-dataset/) (Information eXtraction from Images; Imperial College London, Hammersmith Hospital, Guy's Hospital, and Institute of Psychiatry), licensed under **Creative Commons Attribution-ShareAlike 3.0 Unported (CC BY-SA 3.0)**. No IXI data is tracked in the Git repository or included in the software package. Within each `head-ixi*` data package manifest, subject-derived arrays carry CC BY-SA 3.0 while `mapping.npz` (mapping Ernie scalp positions onto the individual head) carries Ernie's CC BY-NC 4.0 terms; see [`docs/data-packages.md`](docs/data-packages.md#licences).

## Web interface assets and bundled npm packages

The stylesheet [`webapp/styles/vendor/shadcn/tailwind.css`](webapp/styles/vendor/shadcn/tailwind.css) is copied without modification from **shadcn 4.18.0**, © 2023 shadcn, under the MIT License. Its [complete license](webapp/styles/vendor/shadcn/LICENSE.md) is retained beside the file. The application uses this local stylesheet; the component-generator CLI is not required at runtime.

The interface fonts in [`webapp/public/fonts/geist/`](webapp/public/fonts/geist/) are the Latin and Latin Extended subsets of **Geist** and **Geist Mono** (variable weight 100–900; Geist 1.800, Geist Mono 1.701), © 2024 The Geist Project Authors, under the **SIL Open Font License 1.1**. The files are unmodified WOFF2 subsets as served by Google Fonts; the [license text](webapp/public/fonts/geist/OFL.txt) is retained beside them. They are served from the application itself, so builds do not download fonts.

The web dependencies are pinned in [`webapp/package-lock.json`](webapp/package-lock.json). Runtime browser packages bundled into `webapp/dist/client` (under MIT, ISC, BSD-3-Clause, and Apache-2.0 licenses) have their exact version inventory and full upstream license texts generated at package build time by [`webapp/scripts/third-party-licenses.mjs`](webapp/scripts/third-party-licenses.mjs) into `THIRD_PARTY_WEB_LICENSES.txt` (shipped in conda packages via `license_file` and alongside `webapp/dist/client`). Build-only dependencies in `package-lock.json` (such as `@img/sharp-libvips-*` and `caniuse-lite`) are never bundled into `webapp/dist/client`.

Python project dependencies are recorded in [`pyproject.toml`](pyproject.toml); the native runtime setup uses [`configs/runtime/manifest.json`](configs/runtime/manifest.json), the accompanying environment specifications, and upstream package metadata. Each dependency retains its own copyright and license.
