# Nearest-neighbour spacing (example plugin)

A layout metric with two outputs. For each electrode, it takes the straight-line distance to the nearest other electrode, in mm:

| Output | Unit | Direction | Value |
| --- | --- | --- | --- |
| `nearest_median_mm` | mm | `none` | The median of those distances |
| `nearest_min_mm` | mm | `max` | The smallest, the closest pair (electrodes too close may bridge) |

The option `scope` (`layout` or `region`, default `layout`) picks where a neighbour is sought: anywhere in the layout, or only within the electrode's own region. An electrode alone in its region has no neighbour and is skipped. If no electrode has a neighbour, both outputs are `None`. Every distance is `math.sqrt` of a sum of three squares of Python floats, so the outputs are the same doubles on every platform. The metric uses only the standard library and `eeglayoutlab.plugins`.

## Files

- `LICENSE`: MIT, so the example can be copied freely (the rest of the repository is GPL-3.0-only).
- `pyproject.toml`: the distribution `eeglayoutlab-example-nearest-spacing` and its entry point `example.nearest_spacing` in `eeglayoutlab.metrics`.
- `src/eeglayoutlab_example_nearest_spacing/__init__.py`: the class `NearestSpacing`.
- `tests/fixtures/standard64.tsv`: the 64 standard positions on Ernie. `tests/fixtures/cases.json`: four layouts with their regions (one has every electrode alone in its region) and the two scopes.
- `tests/expected.json`: both outputs for each layout and scope.
- `tests/test_nearest_spacing.py`: the conformance kit and the expected results.
- `tests/expected-real-data.json`: what the data CI tier (`scripts/plugin_examples.py run`) must find on real data ([In CI](../README.md#in-ci)): both outputs and the scores of a 16-electrode design at Ernie's cap positions, scope `region`.

## Use

Install, enable and check it as [the overview](../README.md) shows, then add it to an evaluation:

```bash
eeglayoutlab evaluate --design design.json --metric example.nearest_spacing \
  --metric-options example.nearest_spacing '{"scope": "region"}'
```

Its outputs appear in the result next to the built-in scores. They are not part of the Pareto ranking.

## Tests

```bash
"$PYTHON" -m pytest -q examples/plugins/nearest-spacing/tests
cd examples/plugins/nearest-spacing && "$PYTHON" tests/test_nearest_spacing.py --record   # only after an intended change
```
