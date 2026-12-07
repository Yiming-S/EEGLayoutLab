# Historical studies

Two early Ernie batches are archived in the app under their own protocols: the radius batch and the two-region pilot. See [method details](method-details.md#local-layout-search) for current searches and [validation](validation.md#production-results) for the production fixed-area collection.

## Radius batch

Batch `stage4_ernie_single_head_multiregion_optimization` (`20260908T050222.497308Z`, stored in [`single_head_optimization.json`](../webapp/public/data/single_head_optimization.json)) compares 64-electrode spatial layouts whose regions may overlap.

### Conditions

Crosses 17 families—1, 2, 3, 4, or 6 regions (balanced: 64; 32+32; 22+21+21; 16×4; 11×4+10×2) with free whole-scalp, free low-hair, and 7 fixed ear/forehead/periorbital combinations—with 6 radius caps (20–80 mm) and 2 spacings (4 and 6 mm): 204 conditions total. 171 completed for both objectives (342 layouts); 33 failed to construct a full 64-electrode layout.

| Regions | Family |
| --- | --- |
| 2 | Left and right near-postauricular |
| 2 | Left near-postauricular and upper forehead |
| 2 | Right near-postauricular and upper forehead |
| 2 | Left and right expanded periauricular |
| 3 | Both near-postauricular and upper forehead |
| 4 | Both near-postauricular, left and right forehead |
| 6 | Both near-postauricular, left and right forehead, left and right superolateral periorbital |

### Forward fields

5,387 scalp candidates solved directly via Ernie volume FEM against 4,096 area-weighted cortical-normal sources and `standard64`.

### Search

Tested up to 24 centre tuples × 4 geometric starts, keeping 2 starts each for field retention and `min(R_field, R_sens)` at 20 dB, followed by 2 electrode-exchange rounds (≤ 16 candidates/step) and 1 centre-exchange round (≤ 4 proposals/region). Larger radii warm-started from smaller radii.

### Evaluation

Scored at 0, 10, and 20 dB (calibrated at `standard64`) with 256 off-dictionary generation sources × 16 independent noise draws (4,096 trials per layout/SNR). Reference `standard64` baseline:

| SNR | Field explained energy | Median error | P90 error |
| --- | --- | --- | --- |
| 0 dB | 84.00% | 19.64 mm | 46.20 mm |
| 10 dB | 96.26% | 11.35 mm | 22.34 mm |
| 20 dB | 99.31% | 10.75 mm | 20.80 mm |

### Threshold rule

```text
U = LCVaR_10%,w [ mean_noise( max(0, 1 - error_mm / 50) ) ]
R_loc = U(X) / U(B_64)
G(X; SNR) = min(R_field, R_sens, R_loc)
pass = [G >= AR]
```

## Two-region pilot

The earliest batch (`fixed64_results.json`) evaluated 28 unoptimized 32+32 configurations (26 distinct electrode sets) across four ear/forehead pairs (20–50 mm radius, 4 or 6 mm spacing).

### Forward computation

571 unique candidate points and 64 `standard64` points solved directly in the Ernie FEM with 63 Helmert contrasts.

### Source prior and noise

4,096 cortical-normal dictionary sources, area-weighted diagonal covariance (`a = 10 nA m`), nominal 0/10/20 dB SNR calibrated at `standard64`.

### Field reconstruction

```text
A* = Σ_zy Σ_yy⁻¹
F(X) = 1 - tr(Σ_z|y) / tr(Σ_zz)
R_field(X) = F(X) / F(B_64)
```

At 20 dB, `standard64` absolute explained energy is 99.31% (`R_field = 100%`).

### Sensitivity and localization

Sensitivity takes the area-weighted lower-10% mean of bipolar amplitude ratios. Localization was run on four frozen 30 mm / 6 mm layouts plus `standard64` (256 off-dictionary sources × 16 noise draws = 61,440 trials; noiseless `standard64` floor: 10.73 mm median, 20.57 mm P90).

### Reproducibility and approximations

Two independent runs produced byte-identical NPZ files. Of 4,352 sources, 108 fell outside gray-matter elements and used nearest gray-matter recovery (4 outside all brain/CSF elements).

## Early validation plan

Kept for historical reference; replaced by [validation](validation.md).

**Original targets:** 64 electrodes in 1, 2, 3, 4, or 6 balanced geodesic discs with lower 95% bootstrap confidence bounds across ≥ 100 independent test heads (`LCB95 >= AR`) and certified radius–performance curves.

```text
N = 64;  m(R) = (64), (32,32), (22,21,21), (16,16,16,16), (11,11,11,11,10,10)
Pass(X; AR) = 1[ LCB95(R_field) ≥ AR ∧ LCB95(R_sens) ≥ AR ∧ LCB95(R_loc) ≥ AR ]
```

**What was implemented instead:** graph-path patches with chord spacing, single-head point estimates (with optional 11-head, conductivity-mismatch, and data-prior protocols in [model and metrics](model-and-metrics.md#model-mismatch-and-other-heads)), and utility `u(d) = max(0, 1 - d / 50 mm)`.
