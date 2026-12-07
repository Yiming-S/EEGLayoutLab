# Model and metrics

EEG Layout Lab compares electrode layouts under a specified volume-conductor model, cortical source model, and measurement-noise model. The reference layout has 64 BioSemi positions. Its relative scores equal 1 by normalization; its absolute reconstruction and localization errors remain nonzero.

## Head model, sources, and observations

The current data use the SimNIBS example subject Ernie. Sensor candidates occupy a qualified exterior scalp surface. Sources use a cortical surface with fixed normal orientations and cortical-area weights. Anatomical region names describe coordinate-based proxy masks; they are not reviewed hair-distribution maps or atlas parcellations.

For a layout X, the clean observation is the forward matrix multiplied by the source activity:

```text
y_X = H_X j + epsilon_X
z_64 = H_64 j
```

`H_X` contains the electric potential at each sensor per unit source moment; its units are V/(A m). `j` contains source moments. `epsilon_X` is measurement noise. `z_64` is the clean target field at the reference sensors. SimNIBS FEM and reciprocity provide the forward fields. The comparisons remove a common voltage reference; changing reference does not create additional spatial information.

The model assumes a fixed conductivity distribution. The application does not acquire EEG from an amplifier or infer a participant's anatomy. Its display meshes are visualization buffers; scientific solves use the original mesh and verified numerical inputs.

The current production bank contains 5,387 sensor candidates, a 4,096-source dictionary, and 256 separate generation sources for the associated localization evaluations. Layout reconstruction uses the prescribed source covariance and noise covariance to calculate expected error. It is not scored from the short waveform preview shown by the reception workspace.

Both layouts are compared under the same source specification and the same physical noise scale, in the reference-free space. The same source produces a different potential distribution at different electrode positions, so the spatial information depends on the number of electrodes and their distribution. The FEM solution, source sampling, waveforms, noise calibration and default parameters are described in [method details](method-details.md).

## Layout constraints

The default layout-design comparison holds the physical measurement count at 64 (reference and ground/bias electrodes do not count toward those measurement points). Supported region counts are 1, 2, 3, 4, and 6, with default balanced allocations of 64; 32+32; 22+21+21; 16+16+16+16; and 11+11+11+11+10+10. Local radius search also supports optional reduced electrode counts (`8, 12, 16, 24, 32, 48`, requiring at least 2 electrodes per region in balanced mode) and cross-region `adaptive` channel allocation (`R >= 2`, preserving at least 4 electrodes per region); every layout is still scored against the same 63-dimensional reference-free `standard64` target field.

The local radius search uses ROI-constrained paths on the surface edge graph, checks region separation, and enforces a 4 mm minimum straight-line sensor spacing by default, or the request's `min_spacing_mm` of 6, 8, 10 or 12 mm (electrode diameter plus edge gap rounded up to an available spacing; plan 0005 slice 9). The graph radius approximates continuous surface distance. At a wider spacing a region holds fewer electrodes. A stored capacity table bounds that number per region site, radius and spacing, and the service refuses a request that exceeds the upper bound ([method details](method-details.md#minimum-spacing-and-region-capacity)). Area uses the original surface's vertex-area weights.

Geometric construction and performance evaluation are separate steps. A layout is geometrically feasible when it has its requested number of distinct electrodes (8 to 64) with the required allocation per region, keeps the minimum spacing, lies inside the allowed regions and radius, and its regions meet the separation rule. It is accepted when the required metrics reach AR. A search that returns no layout leaves feasibility open unless its result sets `diagnostics.infeasibility_certified`. That certificate applies to the finite candidate grid.

The production fixed-area collection has 30 conditions: five region counts, two placement domains, and three total-area caps (60, 120, and 180 cm²). An area cap and a radius cap define different design problems. Their scores and search results should retain the protocol attached to each record.

Electrode-editor evaluations that change the active sensor count form a separate comparison. They do not inherit the fixed-64 scope merely because they started from a 64-point parent layout; the parent may also be a searched layout of 8 to 63 electrodes, whose edits are scored under the same protocol.

## Placement sites and terms

A **placement region** is an area of the scalp where electrodes may go; a **source position** is a cortical location of simulated activity. A **layout** is a set of electrode coordinates: 64 by default (or `8, 12, 16, 24, 32, 48` when a reduced `electrode_count` is chosen in regional search, or fewer after electrode removal in the editor). A **configuration** gives the region count, the placement constraints and the size. A **record** is a saved result or search state.

The placement range is chosen directly. Besides the whole-scalp and low-hair candidate areas, 19 preset combinations come from the anatomical preset matrix of the [retained protocol file](validation.md#retained-protocol-file), with mirror variants listed separately. In layout design, each region can take any of nine sites, beyond the presets:

| Code | Site |
| --- | --- |
| PL, PR | Left, right near-postauricular region |
| AL, AR | Left, right expanded periauricular region |
| FL, FM, FR | Left, middle, right forehead |
| OL, OR | Left, right superolateral periorbital region |

The order of the sites follows the electrode allocation of the regions. A site may be chosen more than once, as long as the layout is complete and its regions stay separate. Choosing a site does not start a computation unless automatic computation is on.

These sites and the low-hair area are coordinate masks on the model surface; hair distribution has not been reviewed anatomically. The near-postauricular region covers the outer area close behind the ear, the expanded periauricular region a larger area around the ear, and the superolateral periorbital region approximates the area above and lateral to the orbit.

**Exposure screen.** The candidate surface passes a geometric line-of-sight screen with three fixed direction sets: 128 directions, 256 directions and 128 rotated directions. A scalp vertex is admitted when it has at least one unobstructed ray in each set. The screen applies to region centres, electrodes, surface paths and area patches, and removes inner points hidden by the outer surface. It admits 40,041 of the 52,410 scalp vertices and 4,847 of the 5,387 bank candidates. It is not an anatomical annotation or a check of electrode attachment.

**Patches and area.** The coloured 3D patches are the native vertex sets saved by the computation. Each vertex carries one third of the area of every adjacent triangle, which is the same area integral as the reported area. Results on the original coordinate domain, before the exposure screen, stay in the historical area experiments; new searches do not reuse their scores.

**Metric names.** The interface calls the three metrics field reconstruction retention, amplitude retention (worst 10%) and relative localization utility. G is their minimum and is compared with the minimum required retention, AR.

## Three relative metrics

Each metric compares a layout with the standard whole-head 64-electrode layout and answers its own question:

| Metric | Question |
| --- | --- |
| [Field reconstruction retention](#noise-and-reconstruction), `R_field` | From this layout's observations, how well can the field that standard64 would record be reconstructed? |
| [Amplitude retention in the lower 10% tail](#amplitude-retention-in-the-lower-10-tail), `R_sens` | For the sources that lose the most, how large a potential difference can the layout still record? |
| [Relative localization score](#relative-localization-score), `R_loc` | After localization errors are scored by the prescribed rule, how does the layout compare with standard64? |

Standard64 is the reference. Its relative scores are 100% by normalization; its own noise, reconstruction error and localization error are reported as absolute values. Read each metric by its own definition. A [worked example](#worked-example) follows the three definitions.

## Noise and reconstruction

For local radius design, nominal reference SNR is 20 dB. The reference calibrates one physical independent electrode-noise scale, which is also applied to the candidate. The candidate's actual SNR can differ because its brain-signal amplitude differs. Localization noise realizations are generated for each layout under the recorded seed rules; equal noise scale does not mean identical draws.

The linear minimum mean-square error estimator reconstructs the same clean reference field from either layout's noisy measurements. Its explained-energy score is:

```text
E_X = 1 - expected(||z_64 - estimated_z_64(y_X)||²)
            / expected(||z_64||²)
R_field = E_X / E_64
```

The result is a ratio of explained-energy scores. It is not a voltage-amplitude ratio, waveform correlation, or classification accuracy. The reference and candidate absolute scores should accompany the ratio. The implementation is in [`layout_search_metrics.py`](../src/compact_eeg/layout_search_metrics.py) and [`metrics.py`](../src/compact_eeg/metrics.py).

### Optional noise models

The default noise is independent with equal variance at every electrode. Under that model, closely spaced electrodes average noise away, which favours dense clusters. Two optional models, implemented in [`noise_models.py`](../src/compact_eeg/noise_models.py), test that assumption:

- `spatial`: the physical noise covariance is `sigma² N` with `N = (1 - rho) I + rho exp(-d² / 2L²)` over electrode distance `d`, `rho = 0.5` and `L` of 10, 20 or 40 mm. The diagonal stays 1, so every electrode keeps the 20 dB noise power and only the correlations change. It applies to field reconstruction, the radius search and localization. Sensitivity has no noise term and is unchanged.
- `brain_background`: at the reference layout, half of the noise power is cortical background activity, `kappa H diag(area) Hᵀ` over the dictionary sources, and half is independent sensor noise. It applies to localization only: the field metric reconstructs the whole brain field, so background activity is already part of its target. The calibration matches only the total reference-free noise power at the reference to the 20 dB sensor noise. The background is `fraction × 10^(-SNR/10) = 0.005` times the same area-weighted source prior that defines the signal, so it is concentrated in a few directions. The scanner whitens with the full covariance, so most directions carry about half the independent noise level and the reference localizes better than under independent noise (Ernie standard64: median error about 8.6 mm against 10.75 mm). Absolute errors are therefore not comparable across noise models; compare reference-normalized ratios.

The noise scale is still calibrated once at the reference and kept in volts. The independent model reproduces the original scores bit for bit. The radius search seed is derived from the request without `noise_model`, so independent and spatial searches of the same request start from the same random stream. Under spatial noise, the reported effective rank is whitened by the correlated noise covariance. On the production data, spatial noise changed the reference-normalized field score of a compact layout only slightly (0.704 against 0.699, 0.709 and 0.715 for L = 10, 20 and 40 mm); localization changed more. Whether a given layout gains or loses is an empirical result of the model, not a fixed rule.

## Model mismatch and other heads

Production scores generate and invert data with the same head and the same conductivities. Two optional evaluation protocols relax that.

**Conductivity mismatch** (`conductivity_scenario`, Ernie only). The scenarios in [`configs/conductivity_scenarios.json`](../configs/conductivity_scenarios.json) scale compact and spongy bone (tetrahedron tags 7 and 8) by 0.5 or 2; all other tissues keep their SimNIBS 4.6 values. Each scenario has its own scalp-node table. The data come from the scenario head and the inversion keeps the nominal model:

- field: the nominal LMMSE estimator is applied to the scenario observations, scored against the scenario reference field and normalized by the reference layout under the same mismatch; the noise variance stays fixed in volts;
- sensitivity: scenario fields;
- localization: nominal dictionary, scenario generation fields, noise covariance from the scenario head.

The matched-model scores are kept in the result's provenance under `model_mismatch`.

**Other heads** (`head_id`). A head package under `results/v2/heads/<id>/` holds that head's exterior scalp, admissibility mask, cortical sources, mapping from the Ernie surface and its own scalp-node table. [`build_head_package.py`](../scripts/build_head_package.py) builds it from a SimNIBS `charm` segmentation with the same rules as Ernie:

- Exterior scalp: the largest connected skin component, with the same exposure screen. Both rules reproduce Ernie's frozen outputs exactly.
- Sources: deterministic farthest-point sampling of 4,096 dictionary and 256 generation sources on the charm central surfaces. Medial-wall vertices (no DK40 cortical label) are excluded. Area weights come from the labelled vertices nearest each source.
- Gauge: a deep white-matter node.
- Source QA: the same native interpolation checks; each package records its own exception list.

Coordinates and the standard64 reference are mapped from Ernie to MNI space and then into the head, and projected onto its scalp. Candidate and reference are treated identically. A head refuses a layout when any of these holds for a mapped electrode:

- it lies more than 10 mm from that head's scalp before projection;
- it lands on a non-admissible triangle, or on a vertex missing from the head's table;
- it comes closer than 3 mm to another electrode (0.75 of the layout's `min_spacing_mm` for a layout evaluated at 6–12 mm: 4.5, 6, 7.5 or 9 mm).

Both limits are tolerance conventions. The 10 mm limit bounds the mapping error that is accepted. Projection distances are continuous around it: beyond 10 mm lie the outer ear, the face and, on `ixi012`, the lowest occipital row of candidates (10.3–11.8 mm; the same points project 7–10 mm on `ixi002` and `ixi013`).

Layouts keep at least 4 mm on Ernie. The mapped layout is the anatomically corresponding one, so its spacing follows the local head size. The 3 mm limit is an absolute floor, the 4 mm minimum less 25%. It does not bound the relative loss, so a layout designed wider than 4 mm can lose more than 25% locally and still pass, unless its evaluation names that wider spacing (`min_spacing_mm`, plan 0005 slice 9): the floor is then the named spacing less 25%. The mapped standard64 reference keeps the 3 mm floor.

Measured on the 356 library layouts that pass the Ernie screen, mapped onto `ixi002`, `ixi012` and `ixi013`:
- at the 1st percentile, nearest-neighbour distances kept 0.75–0.83 of their Ernie value;
- 99% of electrodes projected less than 6 mm, the rest up to 43 mm.

A point on a vertex or an edge is judged by the vertices that carry it, not by a zero-weight corner of the triangle that projection picked. On `ernie_xh` this matches the production admission for all admitted candidates but one: candidate 4925, whose vertex has no admissible triangle and is therefore not in the head's table.

Each result records the mapped minimum spacing and projection distances under `native_qa.head` (`minimum_spacing_mm`, `mapping_projection_mm`) and the mapped coordinates (`head_xyz_mm`). The mapped standard64 reference must pass the same screen: a package whose reference fails it is not published, and evaluation refuses such a package. Conductivities keep their defaults. Head results report `forward_mode: head_scalp_node_table`. `independent_head_validation` is true only for a head whose mesh differs from the frozen Ernie mesh (`mapping.same_subject_as_ernie: false`).

Ernie itself is also packaged under this protocol (`ernie_xh`). Cross-head distributions therefore share one source-sampling rule, and they are a separate protocol from the production Ernie scores. Use `ernie_xh`, not the production score, as the Ernie baseline in cross-head comparisons; see [validation](validation.md#single-layout-readings).

### Searching on another head

A radius search with `head_id` (plan 0005 slice 15, Python service only) searches the layout on that head instead of evaluating an Ernie layout there. No new candidate set is built: Ernie's candidate bank is mapped onto the head exactly as evaluation maps a layout, and a candidate is kept when it passes Ernie's own admission and the three head screens above (projection within 10 mm, admissible supporting vertices, vertices in the head's table). Its lead field is the head's table superposed at the mapped point, bit for bit the rows a later evaluation of the same point reads. The sources, their area weights, the generation sources and the mapped standard64 reference are the head's; conductivities keep their defaults. This is the cross-head protocol of evaluation, so a head search compares with evaluations on that head and with a search on `ernie_xh`, not with production Ernie scores.

**Spacing cover.** The search keeps electrodes at least `min_spacing_mm` apart on Ernie, while evaluation on the head asks for three quarters of that spacing between the mapped points. Where the mapping compresses the scalp, two candidates far enough apart on Ernie can land too close on the head. Before the search, a greedy cover drops candidates until no kept pair is at least `s` apart on Ernie and closer than `0.75·s` on the head: the candidate in most such pairs goes first, ties to the larger projection distance, then the lower bank index. Every layout the search can return therefore passes the head's spacing screen. On `ixi002`, which keeps 4,834 of Ernie's 4,847 admissible candidates before the cover, the cover drops 131, 132, 122, 107 and 100 at 4, 6, 8, 10 and 12 mm.

**Quota.** A site (a preset mask or a free mode) can lose candidates to the screens. Before the search, each site of the request must keep at least the electrodes it holds (its balanced share, or 4 per region under adaptive allocation, or all electrodes for a free mode) and at least 80% of its Ernie candidates. Otherwise the request is refused on that head. The refusal names the first site in request order that cannot hold its electrodes, or, when every site can, the first that keeps less than 80%. A head whose mapped standard64 reference fails the screen is refused for every search. The 80% floor keeps a site's sampling close enough to Ernie's for the region geometry to mean the same thing; it is a convention, not a measured threshold. On `ixi002`, AL keeps 820 of 861 candidates and AR 764 of 835.

**What the result holds.** The layout is reported in Ernie coordinates (`layout.xyzMm` and the candidate indices are Ernie's, also those of the diagnostics' initial and final snapshots and of the search trace), so the library, the figure and the exports, including the initial layout of the reproducibility bundle, show it where it was searched. The scores are the head's. The search seed and the localization noise stream are those of the same request on Ernie. `provenance.head_search` records the head, the candidate counts, each site's share and the layout's minimum spacing and largest projection on the head. `provenance.head_model` names the head and the protocol, `source_prior` the head package's quadrature, and the limitations end with the cross-head protocol's; `candidate_count` stays the size of Ernie's bank, which the candidate indices index.

**Search and re-evaluation.** Re-evaluating a head search with design evaluation on the same head gives the same reference field and sensitivity exactly, and a field that differs by about one unit in the last place, as on Ernie (evaluation centres the layout's rows, the search the whole bank's). Localization differs because evaluation draws its own seeded noise stream, as it does on Ernie. For the K8 AL+AR 35 mm search on `ixi002`: field .6259, sensitivity .1936, localization .2170 in the search and .2316 on re-evaluation. Ernie's own K8 layout evaluated on `ixi002` gives .6042 / .1908 / .1725, so the head search gains 2.2 points of field and 5.9 of localization there.

Sweeps and data priors run on the Ernie template head only: a data prior describes Ernie's regions, and a request with both is refused.

## Head measurements and nearest heads

The personalizer fits a layout geometrically to a person's head circumference and cephalic index (CI): it scales the layout along three axes, and the fitted coordinates are not scored. Its nearest-heads panel shows instead how the layout itself scores on the head models closest to the person. It compares the person's circumference and CI with those of each head package and evaluates the layout on the three nearest (plan 0005, slice 13; the measurements are served by `GET /api/design-evaluation/head-measurements`, see [API formats](../contracts/api-formats.md)).

**Definition (`standard64-equator/1`).** Each head is measured on its mapped standard64 (`mapping.npz` `reference_xyz_mm`); Ernie is measured on the forward bank's `reference_xyz_mm`, which equals the interface's golden standard64. The 20 electrodes of the 10–10 equator, where a tape circumference is taken, form a ring in this order: Fpz, Fp2, AF8, F8, FT8, T8, TP8, P8, PO8, O2, Oz, O1, PO7, P7, TP7, T7, FT7, F7, AF7, Fp1.

- Circumference C: the perimeter of the closed 3D polygon through the ring.
- Length L = |Oz − Fpz| and breadth W = |T8 − T7|; CI = 100 W / L.

C is not projected onto "the Fpz–T8–Oz–T7 plane": the four points are not coplanar (they lie 6.7–10.1 mm from their mean plane), and projecting the ring onto that plane would shorten C by 3.8–7.0 mm, by a different amount on each head. The polygon is 0.52–0.61 % (3.1–3.4 mm) shorter than a periodic spline through the same 20 points; the shortfall is nearly constant, so the ranking is unaffected. A CI from the widest ring breadth differs by at most 0.84 units. A tape circumference and a caliper CI are close to these definitions but not the same.

| Head | C (mm) | CI | L, Fpz–Oz (mm) | W, T7–T8 (mm) |
| --- | --- | --- | --- | --- |
| Ernie (production; `ernie_xh` measures the same) | 600.7 | 74.72 | 211.3 | 157.9 |
| `ixi002` | 559.0 | 82.16 | 188.9 | 155.2 |
| `ixi012` | 595.4 | 78.02 | 209.0 | 163.0 |
| `ixi013` | 589.6 | 74.11 | 206.9 | 153.4 |
| `ixi015` | 584.6 | 73.95 | 205.4 | 151.9 |
| `ixi017` | 565.7 | 78.38 | 197.0 | 154.4 |
| `ixi019` | 608.4 | 76.12 | 210.3 | 160.1 |
| `ixi020` | 577.7 | 85.36 | 191.7 | 163.6 |
| `ixi035` | 582.6 | 78.98 | 201.2 | 158.9 |
| `ixi230` | 558.9 | 79.90 | 192.2 | 153.6 |
| `ixi231` | 563.3 | 78.78 | 194.1 | 152.9 |

Across the 10 IXI heads, C has mean 578.5 mm (SD 16.7, range 558.9–608.4) and CI mean 78.58 (SD 3.47, range 73.95–85.36); their correlation is −0.50. The personalizer accepts far more: its sliders run 500–635 mm and CI 70–89, and photo mode takes a tape circumference of 480–650 mm. The geometric fit scales against Ernie's measured equator (C 600.7 mm, CI 74.7), so a person with Ernie's circumference, CI and crown height keeps Ernie's coordinates to within 0.02 mm (0.04 mm with the personalizer's Ernie preset, whose values are rounded to 600.7 mm, CI 74.7 and crown height 130.5 mm).

**Distance and the nearest heads.** The distance between the person and a head is √((ΔC / 17 mm)² + (ΔCI / 3.5)²). The scales are the sample SDs of the 10 IXI heads, rounded; there is no published source. They pick the same nearest heads as the unrounded SDs (16.73 mm and 3.473) except near ties: on a grid over the sliders' range (500–635 mm by 1 mm, CI 70–89 by 0.2; 13,056 inputs) the set of three differs for 111 (0.85 %), their order for 290 (2.2 %); within the typical adult range below, for 39 and 92 of 4,941 inputs. Candidates are the heads with measurements that are not the same subject as Ernie (`mapping.same_subject_as_ernie: false`), so neither the production Ernie nor `ernie_xh` is a candidate; exact ties keep the listing order. Ernie is shown as a reference row with its distance, left out of the range of scores over the nearest heads. Its scores are those of `ernie_xh`, Ernie under the cross-head protocol, so that they compare with the other heads' rows (see [Model mismatch and other heads](#model-mismatch-and-other-heads)); the production Ernie score of the coordinate page samples other sources and differs, in localization especially (the 16-channel example at 4 mm: field 75.06 %, amplitude 25.78 %, localization 40.83 % in production; 74.88 %, 25.84 % and 36.13 % on `ernie_xh`). Without a measured head of Ernie's subject, the Ernie row is not scored. A head at a distance above 2 is marked far: about twice the typical spread between heads, a convention. Over the sliders' whole range, the nearest head lies beyond 2 for 32 % of inputs and the third nearest for 55 %; within a typical adult range (C 530–610 mm, CI 74–86), for 1 % and 10 %.

**What is scored.** The panel evaluates the source layout (the imported, library or example design), never the fitted coordinates. Each nearest head, and `ernie_xh` for the Ernie row, gets one design evaluation with `head_id`: the layout and the standard64 reference are mapped Ernie → MNI → head and screened as in [Model mismatch and other heads](#model-mismatch-and-other-heads), so a head can refuse a layout. All evaluations use independent noise, no data prior, default conductivities, perturbation radius 6 mm, seed 42 and the layout's own minimum spacing; the page's other settings are not used. Results are cached by request key, so a combination already computed is read at once.

**Photo-mode CI.** Photo mode computes CI as the tragus-to-tragus width on the front photo over the nasion–inion length on the side photo (each scaled by the head height in its photo). On the heads, that definition applied to the mapped fiducials differs from the equator CI by −4.6 to +2.9 (mean −1.2, SD 2.2; Ernie +2.86). The panel notes the difference and does not correct it: a correction fitted on 11 heads is not justified. The crown height is the subject's nasion–inion length over the side photo's length-to-height ratio. That length is taken as the tape ellipse's length times Ernie's own nasion–inion length over the length of the fit reference (201.85 / 217.73 = 0.927), so photos with Ernie's proportions scale the crown as the fit scales the length: photos with Ernie's equator CI and the tape value 600.7 mm keep Ernie's coordinates to within 0.04 mm, and Ernie's fiducial photos (photo CI 77.6) with that tape move them by up to 2.1 mm, through the CI difference alone. Photo calibration requires upright landmarks (the crown click strictly above the inter-tragus midpoint on the front photo and above the tragus on the side photo), a solved CI in 67–92, and a solved crown height in 104–152 mm (the 104 mm lower bound keeps valid tape circumferences down to about 486 mm accepted under the 0.927 fit-reference ratio).

### Three-axis geometric fit

![Camera-invariant front and side head-photo landmark calibration, dome-preserving three-axis geometric fit, and three nearest validation heads](images/head-fit-and-photo-calibration.svg)

Given a subject's horizontal circumference `C` (`460–680 mm`), cephalic index `CI = 100 W / L` (`65–95`) and superior crown height `H` (`mm` above the inter-auricular line), [`lib/head-personalization.ts`](../webapp/lib/head-personalization.ts) solves cranial length `L` and breadth `W` from Ramanujan's second ellipse-perimeter formula with semi-axes `a = L / 2` and `b = W / 2`:

```text
P(L, W) = pi (a + b) (1 + 3 h / (10 + sqrt(4 - 3 h))),   h = (a - b)² / (a + b)²
L = C / P(1, CI / 100),   W = L · (CI / 100)
```

Scaling is defined in Ernie's orthonormal fiducial frame (`ERNIE_CRANIAL_FRAME`): `ex` points from `LPA` to `RPA`, the origin is the point on the `LPA–RPA` line closest to `Nz`, `ey` is the unit vector from `Iz` toward `Nz` orthogonalized against `ex`, and `ez = ex × ey` points toward the crown (`H_0 = |(Cz − origin) · ez| ≈ 130.50 mm`). Horizontal axes scale against the ellipse of Ernie's measured 20-electrode equator (`ERNIE_FIT_REFERENCE`: `L_0 = 217.73 mm`, `W_0 = 162.69 mm` from `C_0 = 600.69 mm`, `CI_0 = 74.72`):

```text
sx = W / W_0,   sy = L / L_0,   sz = H / H_0
```

For each template electrode `p` with local coordinates `(lx, ly, lz)` in `(ex, ey, ez)`, horizontal offsets scale by `(sx, sy)`, while vertical offsets use a dome-preserving rule: `lz · sz` above the auricular plane (`lz >= 0`) and `lz · sqrt(sy · sz)` below it (`lz < 0`, such as lower peri-auricular and mastoid contacts). The result reports per-electrode 3D shifts, the morphed minimum chord spacing `subject_min_spacing_mm` checked against the source layout's `min_spacing_mm`, and exports as `eeg-personalized-montage/1` CSV or JSON. These coordinates are a three-axis geometric morph for cap or patch prototyping, not an MRI-based anatomical registration, and are never passed to the FEM forward solver.

### Wearable S/M/L sizing and plunger geometry

![Five adult head archetypes, outward normal radial plunger stroke versus tangential drift decomposition, one-size versus three-size S/M/L shell modes, and three-way mount classification bounds](images/hardware-sizing-tolerance-geometry.svg)

For mechanical enclosure design on `/robustness`, [`lib/hardware-sizing.ts`](../webapp/lib/hardware-sizing.ts) projects any `2–64` electrode layout onto five cranial archetypes: three shell tiers (`S`, `M`, `L`, by default `54.0 / 57.2 / 60.5 cm` tagged `P10 / P50 / P90`) and two head-shape extremes at the `M` circumference (`dolichoM` at `CI 72.8` and `brachyM` at `CI 84.0`). At each electrode's `M`-tier position `p_M`, the outward plunger axis `n` is the unit gradient normal of the cranial ellipsoid `grad((lx / (W_0/2))² + (ly / (L_0/2))² + (lz / H_0)²)`.

For each candidate head point `c` that a shell must accommodate—all five archetypes `{p_S, p_M, p_L, p_dol, p_bra}` under `one_size_universal`, or `{p_M, p_dol, p_bra, p_M + alpha (p_S − p_M), p_M + alpha (p_L − p_M)}` with tier coverage factor `alpha` (`0 < alpha <= 1`, default `0.34`) under `three_size_sml`—the displacement `Delta = c − p_M` decomposes into normal and tangential components:

```text
radial_stroke_mm    = max_c (Delta · n) - min_c (Delta · n)
tangential_drift_mm = max_c || Delta - (Delta · n) n ||
```

Each site is classified as `rigid_pod` when both stroke and drift lie within the rigid limits (example defaults `3.5 / 2.5 mm`), else `spring_plunger` when within the spring-plunger limits (`9.0 / 6.5 mm`), else `slotted_rail`. All 21 default parameters are explicitly marked `example_values_no_published_source` (or `partly_example_values_no_published_source` / `user_values` as groups are edited) in both the interface and `eeg-hardware-sizing-reference/1` CAD CSV/JSON exports.

## Cross-session robustness

Between recording sessions a cap loses channels, contacts differ in quality and the cap sits slightly differently. With `robustness: "standard/1"` an evaluation adds these three perturbations ([`design_robustness.py`](../src/compact_eeg/workflows/design_robustness.py)). Each is scored as LMMSE field retention at 20 dB, relative to the unperturbed standard64 reference, the same normalizer as `field_relative`. Standard64 receives the same draws, paired by list position and rotation, and is reported beside the layout.

| Perturbation | Model | Draws |
| --- | --- | --- |
| Electrode dropout | Bad channels removed; the rest re-referenced to their own average and the estimator retrained on them | Each single electrode (64 cases); 32 random sets of 2, 4 and 8 |
| Unequal electrode noise | The nominal noise is the floor of a good contact; a contact multiplies its noise SD by `max(1, exp(s z))`, `z ~ N(0, 1)`, so half the electrodes keep the nominal noise. The estimator knows each channel's noise, which can be measured | `s` = 0.5 and 1.0, 32 draws each |
| Cap re-placement | The whole cap is rotated about the head centre (the centre of the sphere fitted to standard64) around a uniformly random axis, by the angle that moves standard64 by 5 or 10 mm RMS. Each electrode also gets 2 mm (per axis) independent jitter and is projected onto the scalp. Fields come from the scalp-node table | 16 per level |

Re-placement is scored twice:
- `fixed_estimator`: the estimator of the nominal positions is applied to the moved cap, as when positions are not re-measured;
- `redigitized`: the estimator is retrained on the new positions.

A trial in which a layout electrode lands on a non-admissible triangle, or any electrode on a vertex outside the table, is not counted. Its count is reported. Without a published scalp-node table, re-placement is reported as unavailable. Each perturbation uses its own seeded stream of the request seed.

Rescaling a lognormal noise factor to unit mean, or leaving it without the floor, would let the estimator gain from the quieter channels. With that model, highly redundant compact layouts scored above their nominal value. The floor keeps every draw at or below nominal.

On the Ernie model (seed 42) the perturbations give these median retentions:

| Perturbation | standard64 | Compact 2-region 30 mm search layout |
| --- | --- | --- |
| None (nominal) | 100.00% | 66.06% |
| 4 electrodes dropped | 99.85% | 65.90% |
| Unequal noise, `s` = 1.0 | 99.36% | 65.04% |
| Re-placement 10 mm, original estimator | 97.10% | 64.14% |
| Re-placement 10 mm, re-measured positions | 99.84% | 66.52% |

With re-measured positions a compact layout can score above its nominal value, because the moved patches cover a different part of the head. The gap between the two re-placement scores is what re-digitizing each session recovers.

The robustness block does not change the nominal scores, and it is not part of the decision thresholds. Robustness applies to `evaluate` on the nominal Ernie head only, without a conductivity scenario or another head. Spatially correlated noise of the request enters every perturbation. Brain background applies to localization only, so it does not change these field scores.

### Layouts of 8 to 63 electrodes: `standard/2`

`standard/1` is the protocol of 64-electrode layouts. A layout of K = 8 to 63 electrodes takes `robustness: "standard/2"` under the same conditions (plan 0005, decision K5). The layout is scored with the evaluation's own K-row engine, the radius search's definitions (`LayoutSearchMetrics` with `count=K`), at the same 20 dB and with the same seeded streams and draw counts. Standard64 is scored as in `standard/1`:

| Perturbation | Layout of K electrodes | Standard64 reference |
| --- | --- | --- |
| Electrode dropout | Each of its K electrodes once; 32 random sets of `r1 = ceil(K/8)` and of `r2 = ceil(K/4)` | Its 64 single removals; for each level, 32 random sets of the same fraction, `m = floor(64 r / K + 1/2)` electrodes |
| Unequal electrode noise | The first K of the 64 noise factors of each draw | All 64, as in `standard/1` |
| Cap re-placement | The same rotations, with the first K of the 64 jitter rows of each trial; the original estimator with K rows and the K-row engine on the new positions | As in `standard/1` |

For each dropout level the stream draws the 32 layout sets, then the 32 reference sets. The reference's impedance and re-placement results therefore equal those of `standard/1` for the same seed, and so does its single-removal summary; its random dropout sets differ, since they remove `m` electrodes. For K = 8, 12, 16 and 63 the levels are (r, m) = (1, 8) and (2, 16); (2, 11) and (3, 16); (2, 8) and (4, 16); (8, 8) and (16, 16). The block keeps `standard/1`'s fields with `protocol: "standard/2"`: K single-removal values, and two random levels that each name `removed` and `reference_removed`. A layout of fewer than 64 electrodes that asks for `standard/1`, or a 64-electrode layout that asks for `standard/2`, is refused.

On the Ernie model (seed 42), the 8- and 16-electrode search layouts of the regression baseline (two regions, 35 mm, AL and AR masks) give these median retentions:

| Perturbation | standard64 | 8 electrodes | 16 electrodes |
| --- | --- | --- | --- |
| None (nominal) | 100.00% | 62.86% | 66.23% |
| One electrode removed (median over the electrodes) | 99.97% | 60.54% | 65.92% |
| `r1` removed (8 of the reference) | 99.69% / 99.67% | 61.42% (1) | 65.46% (2) |
| `r2` removed (16 of the reference) | 99.24% / 99.28% | 55.68% (2) | 64.19% (4) |
| Unequal noise, `s` = 1.0 | 99.36% | 60.45% | 64.47% |
| Re-placement 10 mm, original estimator | 97.10% | 61.17% | 64.27% |
| Re-placement 10 mm, re-measured positions | 99.84% | 62.52% | 66.28% |

The two standard64 values of a dropout row belong to the 8- and the 16-electrode run: the reference's random sets follow the layout's sets in the stream, so they differ between runs. The other standard64 values are those of `standard/1`.

## Multi-objective comparison

The result library ranks completed layouts by Pareto dominance ([`lib/pareto.ts`](../webapp/lib/pareto.ts)). One layout dominates another when it is at least as good on every chosen objective and better on one; differences within 1e-12 are ties. Rank 1 is the front; rank *k* is the front once ranks below *k* are removed. The available objectives are:
- maximized: field, amplitude and localization retention, and the robustness medians (4 electrodes dropped, ceil(K/8) electrodes dropped, unequal noise at `s` = 1.0, 10 mm re-placement with the original estimator);
- minimized: localization P90, the search's total patch area and the electrode count (plan 0005 slice 12), so one comparison spans layouts of different K.

A record is compared only with records of the same evaluation condition (noise model, conductivity scenario, head) and of a current protocol. Historical experiments are interpreted under their own protocols. Records missing a chosen objective are listed as excluded. Area exists only for searches, and robustness only for evaluations that requested it. The fixed 4-electrode dropout has a value only at K = 13–16, 25–32 and 64 (the levels of the K-electrode protocol are ceil(K/8) and ceil(K/4)); the ceil(K/8) dropout exists for every K evaluated with robustness. Searches that differ only in their [seed index](method-details.md#search-seed-index) are one point: the mean over their seeds, with the min–max range. A standard64 evaluation (64 electrodes, field and amplitude retention 1) is the reference of every relative score: the library draws it as reference lines at 100 % and 64 electrodes and never ranks it. The command line ranks result files the same way (`pareto`), merging seed runs into one row; it does not set standard64 apart.

### Geometric coverage baseline

The comparison page can rank one pool of saved layouts twice: by field retention, and by a geometric rule that uses no head model. The **coverage distance** of a layout is the mean, over the 64 `standard64` positions, of the straight-line distance to the layout's nearest electrode, in Ernie native millimetres. The shorter distance ranks first. Both rankings use the same pool, exact ties are ordered by record ID, and identical positions count once. The rule measures how evenly the electrodes cover the reference positions, not how well the layout reconstructs a field.

The rule is defined once for the interface ([`lib/layout-geometry-ranking.ts`](../webapp/lib/layout-geometry-ranking.ts)) and once for Python ([`eeglayoutlab.core.geometry_ranking`](../src/eeglayoutlab/core/geometry_ranking.py): `coverage_distance_mm` and `rank_layouts`). A test runs both on the same pools and requires the same distances to the last bit, the same ranks and the same exclusions ([`tests/cli/test_geometry_ranking.py`](../tests/cli/test_geometry_ranking.py)).

### Reading a score difference

The comparison page states a difference between two records only when both were scored with matching evaluation settings. Even then, a small gap does not separate two layouts. The page's conclusion therefore reads each gap against a resolution ([`lib/score-resolution.ts`](../webapp/lib/score-resolution.ts)):

| Score | Resolution | A smaller gap is reported as |
| --- | --- | --- |
| Field retention | 1 percentage point | too small to separate the two layouts |
| Relative localization | 3 percentage points | within the variation of one layout's own score |

- **Field retention** is exact for fixed coordinates and settings: the search, a re-evaluation and a direct recomputation from the forward bank agree to about 1e-15. The limit is the model, not the arithmetic. A different noise assumption moves one compact layout's own score by 0.5 to 1.1 points (0.704 against 0.699, 0.709 and 0.715 in [Optional noise models](#optional-noise-models)), so a gap below one point depends on that choice.
- **Relative localization** is a Monte Carlo estimate with 16 noise repetitions. For the 8-electrode layout of Example 4, five localization-noise seeds gave 0.186 to 0.216, and the same electrodes listed in another order gave a score 0.024 away, because the seeded noise draws are assigned to the electrodes in list order. A gap below three points is inside that variation. To compare two layouts on localization, run a [`noise_seeds` study](robustness-studies.md) for each and compare the summaries.

The resolutions are display rules. They change no saved score, no request key and no Pareto rank: the Pareto ranking still treats only differences within 1e-12 as ties, so two layouts of adjacent rank can be closer than either resolution.

## Data-derived source prior

The area prior gives every cortical source power in proportion to its area. Recorded EEG does not have that distribution. A data prior fits regional source power and electrode-noise structure to recordings. Evaluation and search then use it in place of the area prior and the noise model.

**Covariance summaries.** `eeg-summary` ([`eeg_recording.py`](../src/compact_eeg/workflows/eeg_recording.py)) reads EDF/EDF+C, BDF, BrainVision (`.vhdr`, 16- or 32-bit integer or 32-bit float) and EEGLAB `.set` (with or without `.fdt`; boundary events split the recording into segments). Discontinuous EDF+D/BDF+D and MATLAB v7.3 files are rejected.

Channels are matched to the SimNIBS 10-05 cap on Ernie, the same positions as the standard 64-channel reference. An `EEG` prefix and a reference suffix such as `-REF` are removed, and T3, T4, T5 and T6 are read as T7, T8, P7 and P8. Bipolar, auxiliary and unknown names are skipped, and each skipped channel is listed with its reason. Units V, mV, µV and nV are converted to µV. A `?V` unit, a micro sign lost in some BDF headers, is read as µV. A channel whose physical or digital range is blank or malformed is skipped as `invalid_header_range`; the rest of the file is still read.

The data are processed as follows:
- band-pass with a 4th-order Butterworth filter (default 1–40 Hz), plus 50 and 60 Hz notches (Q 30) below the Nyquist frequency;
- filtering is causal and chunked, starting from the steady state at the first sample, and the first epoch of each segment is discarded;
- 2 s epochs;
- a channel is excluded when it is flat (median epoch variance below 10⁻⁶ of the channel median), or when its log variance has a robust z beyond 5 and its variance is more than 4 times or less than a quarter of the channel median (the ratio keeps near-median channels when channels are so alike that the median absolute deviation is tiny);
- after average reference, an epoch is rejected when its log total power has a robust z above 3 or below −4;
- the summary is the mean covariance of the kept epochs, re-referenced to the average (µV²).

The summary records exclusions and the name, size and SHA-256 of every recording file read, including external sample files. It includes a recording digest and contains no samples. On four public datasets the readers match MNE-Python to a maximum relative difference of 2 × 10⁻¹⁶ (EDF and BDF). The test suite compares all four formats with MNE on written files.

**Model.** At the recorded channels' cap positions, a trace-normalized summary covariance is modelled as

```text
C ≈ P [ Σ_r a_r H_r diag(w_r) H_rᵀ + c G_L + diag(d) ] P
```

Here `H_r` are the scalp-node-table fields of the dictionary sources in region `r` and `w_r` their area weights. The regions are the six atlas ROIs plus the unassigned sources, "other" ([source regions](SOURCE_ROI_VALIDATION.md)). `G_L = exp(-d² / 2L²)` is a correlated-noise term, `d` is one nonnegative noise variance per channel, and `P` is the average-reference projector.

The per-channel term absorbs contact noise and local artefacts, which differ several-fold between channels of real recordings. The region coefficients therefore follow the covariance shared between channels. The fit minimizes the Frobenius residual by bounded least squares, for `L` in 5, 10, 15, 20, 30 and 40 mm and without the correlated term. Longer lengths are left out because a smooth correlation that wide competes with the brain signal itself. First one common signal scale `s₀` is fitted (the area prior). Then the seven coefficients are fitted, bounded to [0.1, 10] `s₀`.

The prior's region gains are the coefficients divided by their area-weighted mean. Its noise is the evaluation's unit-diagonal model `(1 − ρ) I + ρ G_L`, with `ρ = c / (c + mean d)`, rounded to 0.01 and at most 0.95. When `ρ` rounds to 0, the noise is independent.

**Channels and shrinkage.** A fit uses the channels present in at least 90% of the summaries and leaves out summaries missing one of them, listing them. Region gains from a few dozen channels are noisy, so they are shrunk toward the area prior: `g_t = 1 + t (g − 1)`. With three or more summaries, `t ∈ {0, 0.25, 0.5, 0.75, 1}` is chosen by leave-one-out:
1. each summary is held out in turn and the prior is fitted to the others;
2. with the region pattern and `L` fixed, the signal scale, correlated noise and per-channel noise are refitted to the held-out covariance;
3. the `t` with the smallest mean held-out residual is used.

`t = 0` means the data do not support regional differences, and the prior keeps the area weights. With fewer than three summaries `t = 1`, and the file says the fit was not cross-validated.

**Use.** `data_prior` in an evaluation or search request multiplies the dictionary and generation-source weights by their region's gain and replaces `noise_model` by the fitted correlation. The prior is defined on the Ernie head only. The 20 dB reference-calibrated noise level is kept, so scores stay normalized to standard64 under the same prior. The data's own signal-to-noise ratio is reported but not used. The search seed excludes the prior, so a search with and without it starts from the same random stream. Records under a prior are compared only with records under the same prior. They do not enter signal simulation or the electrode editor.

**Validation.** Summaries were made with the default settings (1–40 Hz) and with an 8–30 Hz band. The table shows one pooled prior per dataset, with the leave-one-out comparison against the area prior:

| Dataset | Band (Hz) | Summaries used | Channels | Held-out summaries fitted better than the area prior | Mean held-out residual, prior / area prior | Fitted noise |
| --- | --- | --- | --- | --- | --- | --- |
| Ma2022 (figshare 19228725 v1) | 1–40 | 102 | 32 | 62 | 0.584 / 0.588 | ρ = 0.36, L = 20 mm |
| | 8–30 | 96 | 32 | 61 | 0.543 / 0.550 | ρ = 0.39, L = 30 mm |
| Yang2025 (BDF) | 1–40 | 134 | 58 | 127 | 0.682 / 0.711 | independent |
| | 8–30 | 128 | 56 | 118 | 0.483 / 0.529 | independent |
| PhysioNet eegmmidb 1.0.0, runs 4, 8, 12 | 1–40 | 61 | 61 | 54 | 0.642 / 0.666 | independent |
| | 8–30 | 55 | 63 | 48 | 0.499 / 0.533 | ρ = 0.23, L = 40 mm |
| High-Gamma Dataset (Schirrmeister et al. 2017) | 1–40 | 25 | 121 | 25 | 0.609 / 0.630 | independent |
| | 8–30 | 26 | 122 | 24 | 0.499 / 0.546 | ρ = 0.28, L = 40 mm |

Leave-one-out selected `t = 1` in every case. The mean held-out residual decreased monotonically with `t`. Across datasets the central (sensorimotor) gain was 1.8–3.5. At 8–30 Hz the occipital gain was 2.8–5.2, as expected from the alpha rhythm.

The parietal and "other" gains were at the lower bound in every fit. That means the recorded channels do not separate those regions' fields from their neighbours'. It does not mean those regions are silent. The bounds keep them in the prior at 0.1 of the area scale instead of removing them.

The residuals are large (0.28–0.66 in sample). A 7-region source model with smooth noise explains about half of the recorded covariance structure, and the prior should be read as a coarse reweighting. Residuals are lower at 8–30 Hz, where the structured rhythms dominate.

### Cognitive scenario presets and fMRI priors

![Seven-ROI gain profiles for the four cognitive scenario presets and the closed-form MNI152 / 3D NIfTI projection pipeline into eeg-data-prior/1](images/fmri-scenario-prior-pipeline.svg)

When empirical EEG recordings are not available yet, the browser's functional-prior builder ([`lib/fmri-prior.ts`](../webapp/lib/fmri-prior.ts) and [`lib/scenario-presets.ts`](../webapp/lib/scenario-presets.ts)) constructs canonical `data_prior` objects over the same seven `dk40-six-roi-v1` cortical groups (`frontal`, `central`, `parietal`, `occipital`, `temporal_left`, `temporal_right`, `other`) in three ways:

1. **Cognitive paradigm presets (`SCENARIO_PRIOR_PRESETS`)**: Four built-in task templates precomputed with baseline floor `0.18`:

   | Preset ID | Target paradigm | `region_gain` (`[F, C, P, O, TL, TR, Other]`) | Noise (`rho`, `L`) |
   | --- | --- | --- | --- |
   | `ssvep_occipital` | Occipital SSVEP / visual BCI | `[0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804]` | `0.25`, `20 mm` |
   | `motor_imagery_smr` | Sensorimotor rhythm (SMR) / motor imagery | `[0.9251, 2.259, 1.11, 0.5547, 0.5918, 0.5918, 0.5177]` | `0.25`, `20 mm` |
   | `frontal_cognitive` | Prefrontal working memory / attention | `[1.893, 0.6513, 0.6203, 0.465, 0.729, 0.729, 0.5737]` | `0.30`, `20 mm` |
   | `auditory_sleep_ear` | Bilateral auditory / ear-EEG sleep monitoring | `[0.699, 0.8314, 0.699, 0.6044, 2.307, 2.307, 0.6423]` | `0.20`, `15 mm` |

2. **MNI152 activation peak tables (`projectMniPeaksToDataPrior`)**: Accepts CSV, TSV, whitespace-delimited lines or JSON arrays of MNI coordinates `(x, y, z[, stat, fwhm_mm])` (default `|stat| = 5.0`, `FWHM = 20 mm`, accepted `1 < FWHM <= 120 mm`). The `256` DK40 cortical generation anchors are mapped to MNI152 millimetres via a closed-form 3D affine transform fitted to Ernie's 4 anatomical fiducials and 10 verified scalp-cap anchors in `ernie-mni-mapping.json`. Each peak contributes `|stat| · exp(−d² / 2 sigma²)` with `sigma = FWHM / 2.35482` at every cortical anchor, and each region's raw score is the mean activation across its anchors.
3. **3D NIfTI-1 statistical volumes (`niftiVolumeToDataPrior`)**: Parses uncompressed `.nii` or browser-decompressed `.nii.gz` 3D `t` / `Z` maps directly in memory (upload limit `64 MiB`, streaming gzip decompression ceiling `128 MiB`; 4D time series with `nt > 1` are rejected). Using the header's `sform` (`sform_code > 0`) or quaternion `qform` (`qform_code > 0`) affine inverse, each cortical anchor queries the maximum `|scl_slope · raw + scl_inter|` in its `3 × 3 × 3` voxel neighbourhood; magnitudes below `statThreshold` (default `1.5`, adjustable live in the browser) are zeroed before averaging per region.

In all three paths, nonnegative regional scores `r_1, ..., r_7` are mapped to floored weights `f_i = b + (1 − b) (r_i / max r)` (`b = 0.20` for MNI peaks and NIfTI volumes), normalized by the 4,096-source dictionary ROI shares so their dictionary-weighted mean is `1`, and rounded to 4 significant figures within `[0.1, 10]`. Exporting a browser-built prior writes a valid `eeg-data-prior/1` JSON file with `origin: "scenario_or_fmri"` and `fit: {kind: "scenario_or_fmri", fitted_region_gain}`—accepted directly by `eeglayoutlab search --data-prior` and `evaluate --data-prior` without fabricating recorded-EEG covariance residuals.

## Channel subsets from recordings

`channels` and **Analysis → Channel Subsets (`/channels`)** choose subsets of recorded channels from covariance summaries ([`lib/channel-subset.ts`](../webapp/lib/channel-subset.ts)). A subset `S` is recorded against one of its own channels, so it measures the `|S| − 1` differences `x_c − x_s0`. Their span does not depend on which channel is the reference. The target is the average-referenced signal of every channel shared by the training summaries.

A linear minimum mean-square error reconstructor `W = C Dᵀ (D C Dᵀ)⁻¹` is fitted on the pooled trace-normalized training covariance `C`. The error on a covariance `C'` is the unexplained variance fraction:

```text
error = tr((I − W D) C' (I − W D)ᵀ) / tr(C')
```

Here `C'` is the training covariance itself, or a held-out summary. Errors are linear in a trace-normalized `C'`, so the mean over held-out summaries equals the error on their mean.

Selection is greedy: first the best pair, then the channel that explains the most residual variance. Each step is a rank-one update of the residual covariance. The methods differ only in the covariance used for selection; all of them use the same training-data reconstructor:
- the training data;
- the data prior's model covariance at the same channels (`--prior`);
- the area prior's model covariance (`--prior`);
- for comparison, the 10-20 channels present and seeded random subsets of each size (200 draws, mulberry32).

The training and test inputs cannot share a recording. The check uses the full recording hash when both summaries have it and the entry file hash when either summary is older. Use a subject-level split when testing on new participants, since different recordings of the same participant can have different hashes. The universe and the left-out summaries follow the same 90% presence rule as the prior fit. Requested sizes must be smaller than the universe. Default sizes that do not fit are dropped. The data-greedy order is also evaluated at the size of the 10-20 subset, so the two can be compared at equal channel counts. The tests check the error against an explicit projection, its independence from the reference channel, and each greedy step against exhaustive search.

The Channel Subsets page (`/channels`) and `channels --figure` draw the error against subset size ([`lib/channel-subset-figure.ts`](../webapp/lib/channel-subset-figure.ts)). With held-out summaries the curves are the mean held-out error; without them, the training error, which is optimistic for greedy selection on the data. Each selection method is a line. The random subsets are their median with the P10–P90 band over draws, and the 10-20 subset is a single labelled point. The data-greedy curve includes the 10-20 size. Each method keeps its colour and marker shape whether or not a prior is loaded. The page offers the figure as SVG and as a PNG at three times the resolution.

**Validation.** Each dataset (1–40 Hz) was split by subject into two halves of its sorted summaries. Selection, the reconstructor and the prior were fitted on the first half; the table gives the mean error on the second:

| Dataset | Channels | Summaries, training / held-out | 16 channels: data | data-prior model | area-prior model | random, median (P10–P90) | 10-20 subset (size) | data greedy at that size |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ma2022 | 32 | 47 / 55 | 0.394 | 0.403 | 0.403 | 0.445 (0.392–0.498) | 0.304 (19) | 0.318 |
| Yang2025 | 58 | 64 / 70 | 0.144 | 0.168 | 0.156 | 0.196 (0.174–0.231) | 0.134 (18) | 0.130 |
| eegmmidb | 62 | 30 / 29 | 0.187 | 0.200 | 0.190 | 0.258 (0.227–0.320) | 0.214 (18) | 0.164 |
| High-Gamma Dataset | 124 | 12 / 8 | 0.131 | 0.147 | 0.147 | 0.196 (0.163–0.256) | 0.126 (18) | 0.118 |

Greedy subsets were better than the median random subset of the same size for every dataset and size (8, 16, 24 and 32 channels). Selecting on the data was the best method in every case but one: on Ma2022 at 8 channels the data-prior model was lower by 0.010.

The data-prior model was better than the area-prior model in only 3 of 15 dataset–size pairs and equal in 4. For choosing channels, the recorded covariance is the useful input, and the regional reweighting adds nothing. The prior's purpose is the source weighting of evaluation and search.

At the 10-20 size, the data-greedy subset had a lower held-out error in three datasets; for Ma2022 the 10-20 subset was lower.

## Amplitude retention in the lower 10% tail

For each source q, the largest available bipolar amplitude is the difference between the largest and smallest sensor potentials:

```text
A_X(q) = max_i phi_i(q) - min_i phi_i(q)
r(q) = A_X(q) / A_64(q)
R_sens = cortical-area-weighted mean of the lowest 10% mass of r(q)
```

The sources are sorted by `r(q)`, and the cortical-area-weighted mean is taken over the worst sources that together hold 10% of the area weight. The final boundary source contributes only the weight required to reach exactly 10%. This is a tail average, not a guarantee for every source: sources inside the tail differ, and a single source can lie below the mean. Per-source results show the whole distribution.

Numerical handling excludes near-zero reference denominators. A source is excluded when its standard64 bipolar amplitude is at most 2 × 10⁻⁸ times the largest absolute standard64 potential, average referenced, over all electrodes and sources. The valid sources' weights are renormalized. When the excluded sources hold more than 0.1% of the source area weight, the score is unavailable. This tolerance is a numerical rule of the study, not a bound on the forward-solution error ([`layout_search_metrics.py`](../src/compact_eeg/layout_search_metrics.py)).

Field retention and amplitude retention can differ widely for the same layout: the first measures the expected reconstruction error over the whole field, the second the tail of sources with the largest relative loss.

## Relative localization score

Localization uses a fixed-normal discrete inverse dictionary and separate generation locations. The production comparison evaluates 256 generation sources with 16 noise repetitions per source against the 4,096-source dictionary. The generation and inverse calculations still share the same head model and forward assumptions.

Each localization error d in millimetres is mapped to a utility:

```text
u(d) = max(0, 1 - d / 50 mm)
```

First average utility over noise repetitions for each source. Then, separately for each layout, take the cortical-area-weighted lower 10% mean, U. Finally compute `R_loc = U_X / U_64`. The two lower tails need not contain the same sources. A zero or invalid reference utility cannot support a valid ratio. Report median and upper-quantile errors in millimetres alongside the relative score. The error quantiles are taken over all simulated trials; the lower-tail utility is weighted by cortical area.

| Localization error | Utility |
| --- | --- |
| 0 mm | 1.0 |
| 10 mm | 0.8 |
| 25 mm | 0.5 |
| 50 mm or more | 0 |

The 50 mm scale is a scoring choice, not a physiological constant. See [`prototype_localization.py`](../src/compact_eeg/prototype_localization.py) and [`inverse_pilot.py`](../src/compact_eeg/inverse_pilot.py).

## Thresholds and search objectives

For the standard three-metric comparison:

```text
G = min(R_field, R_sens, R_loc)
accepted at AR <=> each required metric >= AR
```

AR is a user-selected relative acceptance threshold; an interface value of 90% is 0.90 in the formula. Each required metric must reach AR, and G is shorthand for that rule. Decisions use unrounded values; displayed decimals are for reading only.

Changing AR reinterprets existing scores and does not change the head model, sensors, or computation, so existing results are reused. Changing the regions, the radius or the layout requires the result of that configuration, or a new computation when none matches. The default search objective uses the lower of reconstruction and amplitude sensitivity (`min(R_field, R_sens)`), while the optional `composite` objective adds reference-free mutual-information retention (`R_info`) and dictionary confusion-margin screening (`R_margin`, [method details](method-details.md#local-layout-search)); out-of-sample localization on the 256 generation sources is always evaluated after the layout coordinates are fixed. Neither establishes a joint global optimum.

Acceptance in the application uses model-conditional point estimates. It applies to the aggregated metrics; individual sources can fall below AR. It does not establish a population confidence bound, BCI task accuracy, or measured human performance.

## Worked example

This example uses one fixed record, independent of the current configuration: record `d474e3b2006437767104367a8860d792e0b942963d08594ced8c82d96a2d722d`, saved on 2026-09-08 by `strict-radius-local/2`, an earlier version of the radius search than the current `strict-radius-local/10-final-deadline-check`. It is a bilateral near-postauricular layout with 32 electrodes per side, a 25 mm radius cap per region and a 4 mm minimum straight-line spacing. It was scored on the single Ernie head at a nominal standard64 SNR of 20 dB. The numbers are excerpted in [`retention-example.json`](../webapp/public/data/retention-example.json).

| Quantity | Standard64 | Example layout |
| --- | --- | --- |
| Field explained energy `E` | 99.31% | 56.76% |
| Lower-tail localization utility `U` | 0.52111 | 0.09663 |
| Median localization error | 10.92 mm | 21.98 mm |
| P90 localization error | 20.59 mm | 58.83 mm |

```text
R_field = 56.76% / 99.31% ≈ 57.15%
R_sens  = 12.50%
R_loc   = 0.09663 / 0.52111 ≈ 18.54%
G       = min(57.15%, 12.50%, 18.54%) = 12.50%
```

- Field: with this prior, noise and linear reconstruction, the layout explains about 57% as much of the target field energy as standard64 does.
- Amplitude: for the worst 10% of source area, the layout's largest bipolar amplitude is on average 12.50% of the standard64 amplitude. No source was excluded by the numerical rule.
- Localization: under the 50 mm utility and the lower-tail rule, the layout scores 18.54% of standard64. The millimetre errors describe the same comparison directly.
- Acceptance: G = 12.50% is the lowest of the three. The layout fails at AR = 90%; it fails at AR = 50% although its field retention exceeds 50%; it passes the model's point-estimate rule at AR = 10%.

Other protocols and signal-simulation scenarios are read with their own records.

## Reading order

1. To judge how close acquisition comes to whole-head 64 electrodes, read field retention first, with the absolute explained energy of the layout and of standard64.
2. To judge whether some sources are missed, read amplitude retention in the lower 10% tail.
3. To judge how well source positions can be estimated, read the localization errors in millimetres and the relative localization score.
4. When several requirements must hold together, compare G with AR and note which metric limits the decision.

The results depend jointly on the head model, the source prior, the noise, the estimator and the scoring rules. Field, amplitude and localization performance are reported separately.

## Source reception

The reception workspace holds a layout fixed and selects source locations, waveforms, noise, and interference settings. It propagates those source moments through the matching forward field. ECG and EOG components use explicitly assumed spatial fields; these are scenario controls rather than validated physiological propagation models.

Reception outputs and layout-search scores have different inputs and evaluation scopes. A waveform demonstration is not an independent validation of all cortical sources. The [validation document](validation.md) separates production evaluation, independent source controls, mesh convergence, and independent-head evidence. The waveforms, interference fields and display rules are described in [method details](method-details.md#reception-simulation).

## Scope of the scores

The layout scores, including the [worked example](#worked-example), hold for:

- the single Ernie head model, with the prescribed cortical-normal sources and source weights;
- the prescribed forward model, noise, reconstruction and localization methods;
- a finite set of candidate positions and a bounded layout search;
- ear-adjacent and low-hair regions defined by coordinates, as model approximations.

Skin and hair distribution have not been reviewed anatomically. Generation and inversion share the head and the forward method, so off-dictionary sources still carry a shared-model bias. The source space contains the cortical-normal sources of this model; deep sources are not modelled. The search is bounded on a finite grid, and global optimality has not been verified.

| Workspace | Purpose |
| --- | --- |
| Layout design | Search for and evaluate electrode layouts under the prescribed source prior and measurement noise. |
| Signal simulation | Hold a layout fixed and observe reception and reconstruction for specified sources, waveforms and interference. |

ECG and EOG are set only in signal simulation, with assumed spatial fields. MI and P300 classification and human performance have not been validated. The total-area results, the [historical studies](historical-studies.md) and the reevaluation of frozen layouts with new sources each have their own protocol; each record names its generation sources, localization dictionary and other parameters. Earlier experiments that chose subsets of the BioSemi64 positions follow a different study definition from the fixed-64 spatial layouts and are archived separately. See [validation](validation.md#established-limits) for what the released evidence supports.

## Method references

The references below document the external modeling methods. They do not validate this application's layouts or implementation.

The [reference list](references.md) gives the full citation of every work the project draws on, grouped by topic, with what each supports and where it sets limits.

- Nielsen JD, Puonti O, Xue R, Thielscher A, Madsen KH (2023). [Evaluating the influence of anatomical accuracy and electrode positions on EEG forward solutions](https://doi.org/10.1016/j.neuroimage.2023.120259). *NeuroImage*, 277, 120259.
- Saturnino GB, Madsen KH, Thielscher A (2019). [Electric field simulations for transcranial brain stimulation using FEM: an efficient implementation and error analysis](https://doi.org/10.1088/1741-2552/ab41ba). *Journal of Neural Engineering*, 16, 066032.
- [SimNIBS coordinate conventions](https://simnibs.github.io/simnibs/build/html/documentation/coordinates.html) and [example dataset release](https://github.com/simnibs/example-dataset/releases/tag/v4.1).

Related studies of electrode coverage and ear-centred arrays. Each answers a narrower or different question than this application:

- Meiser A, Tadel F, Debener S, Bleichner MG (2020). [The sensitivity of ear-EEG: evaluating the source-sensor relationship using forward modeling](https://doi.org/10.1007/s10548-020-00793-2). *Brain Topography*, 33, 665–676. It studies how sensitive arrays around the ear are to source position and orientation. This project also examines fixed 64-electrode layouts, region size and field reconstruction.
- Song J, Davey C, Poulsen C, Luu P, Turovets S, Anderson E, Li K, Tucker D (2015). [EEG source localization: sensor density and head surface coverage](https://doi.org/10.1016/j.jneumeth.2015.08.015). *Journal of Neuroscience Methods*, 256, 9–21. It studies how electrode density and head-surface coverage affect localization, which supports comparing layouts by coverage.
- Meiser A, Knoll AL, Bleichner MG (2024). [High-density ear-EEG for understanding ear-centered EEG](https://doi.org/10.1088/1741-2552/ad1783). *Journal of Neural Engineering*, 21, 016001. It studies two-dimensional high-density sampling with 31 electrodes around one ear and shows the additional information that several contacts provide. Its array covers the area around the ear.
