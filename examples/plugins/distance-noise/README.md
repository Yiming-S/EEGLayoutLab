# Distance-dependent noise (example plugin)

A noise model for EEGLayoutLab's localization scores. Each electrode keeps the calibrated variance σ². Two electrodes `d` mm apart share a fraction `rho * exp(-d / L)` of it:

C = σ² ((1 − ρ) I + ρ exp(−D / L))

The diagonal is exactly σ², so the model declares `calibration = 'marginal'`. Because exp(−d / L) is a positive definite kernel and 1 − ρ ≥ 0.05, C remains positive definite after the host removes the common reference.

| Option | Type | Range | Default |
| --- | --- | --- | --- |
| `rho` | number, 2 decimals | 0 to 0.95 | 0.5 |
| `length_mm` | number, 1 decimal, mm | 1 to 200 | 40 |

## Files

- `LICENSE`: MIT, so the example can be copied freely (the rest of the repository is GPL-3.0-only).
- `pyproject.toml`: the distribution `eeglayoutlab-example-distance-noise` and its entry point `example.distance_noise` in `eeglayoutlab.noise_models`.
- `src/eeglayoutlab_example_distance_noise/__init__.py`: the class `DistanceNoise`.
- `tests/fixtures/standard64.tsv`: the 64 standard positions on Ernie. `tests/fixtures/cases.json`: three layouts (including the reference's own scene) and four option sets.
- `tests/expected.json`: for each layout and option set, the covariance's SHA-256 (float64, little-endian), its sum, its trace and its first row.
- `tests/test_distance_noise.py`: the conformance kit and the expected results.
- `tests/expected-real-data.json`: what the data CI tier (`scripts/plugin_examples.py run`) must find on real data ([In CI](../README.md#in-ci)): the scores of a 16-electrode design at Ernie's cap positions under this noise model with its defaults.

## Use

Install, enable and check it as [the overview](../README.md) shows, then evaluate a design under it:

```bash
eeglayoutlab evaluate --design design.json --noise-plugin example.distance_noise \
  --noise-options '{"rho": 0.3, "length_mm": 25}'
```

Options left out take their defaults. The record names the plugin, its options and the `describe()` it returns.

## Tests

```bash
"$PYTHON" -m pytest -q examples/plugins/distance-noise/tests
cd examples/plugins/distance-noise && "$PYTHON" tests/test_distance_noise.py --record   # only after an intended change
```

On the recorded platform with the recorded numpy, each covariance must match bit for bit. Elsewhere, the sum, the trace and each element of the first row must each be within a relative 1e-12 of its own recorded value, give or take 1e-300 of the trace, since `numpy.exp` may differ in the last bit (the small allowance is for an element too small to be a normal double, which has no relative precision).
