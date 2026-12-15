# BrainVision-style electrodes with fiducials (example plugin)

A coordinate format that reads and writes. It reads one or more XML files that belong together: the electrodes in Cartesian coordinates, and the three fiducials `Nasion`, `LPA` and `RPA`. It gives the points in the head frame those fiducials define, which EEGLayoutLab registers onto Ernie as it does its own imports.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<BrainVisionElectrodes Version="1.0" Unit="cm">
  <Electrode>
    <Name>F7</Name>
    <X>-6.657</X>
    <Y>7.104</Y>
    <Z>3.201</Z>
    <Region>0</Region>
  </Electrode>
  ...
  <Fiducial>
    <Name>Nasion</Name>
    <X>0.072</X>
    <Y>10.798</Y>
    <Z>0.000</Z>
  </Fiducial>
  ...
</BrainVisionElectrodes>
```

- `Unit` is `mm`, `cm` or `m` (`mm` when left out), and must be the same in every file.
- `Region` (zero-based) is optional: every electrode has one, or none does.
- An electrode's name is its `Name` exactly, spaces included, and no two electrodes share one.
- The fiducials are `Fiducial` elements named `Nasion`, `LPA` and `RPA` (any case), so an electrode may have any name, `LPA` too. They may be in the same file as the electrodes or in a file of their own, and each must appear exactly once.
- A document type or entity declaration is refused before parsing.

**This format is a subset.** It is shaped like BrainVision's electrode file (`.bvef`) but is not that format. BrainVision's own `.bvef` files give spherical `Theta`, `Phi` and `Radius` and no fiducials. This reader refuses them and asks for X, Y and Z.

The writer writes a design's electrodes in Ernie's native frame (mm) with Ernie's own fiducials, so its output reads back to the same points and names. It refuses a name that XML 1.0 cannot hold (U+FFFE, U+FFFF or a lone surrogate). Each coordinate is the shortest text that reads back to the same double, so the files are identical on every platform.

| Option | Values | Default |
| --- | --- | --- |
| `unit` | `mm`, `cm`, `m` | `mm` |
| `fiducials` | `separate` (`<name>.bvef` and `<name>_fiducials.bvef`), `inline` (one file) | `separate` |

The file name comes from the design's name: letters, digits, `_` and `-` are kept, and every other run of characters becomes one `-`.

## Files

- `LICENSE`: MIT, so the example can be copied freely (the rest of the repository is GPL-3.0-only).
- `pyproject.toml`: the distribution `eeglayoutlab-example-bvef` and its entry point `example.bvef` in `eeglayoutlab.coordinate_formats`.
- `src/eeglayoutlab_example_bvef/__init__.py`: the class `BrainVisionElectrodes`.
- `tests/fixtures/`: a 16-electrode cap in cm with its fiducials in a separate file (`cap16.bvef`, `cap16_fiducials.bvef`); an 8-electrode cap in mm with its fiducials inline (`cap8_inline.bvef`); a design for the writer (`design.json`); and `malformed/`: a spherical `.bvef`, entity declarations, no fiducials, and a fiducial given twice.
- `tests/expected.json`: what the reader gives for each fixture, and the names and SHA-256 of the files the writer writes for each option set.
- `tests/test_bvef.py`: the conformance kit, the refusals, the round trip (names such as `LPA` and ` F7 ` included) and the expected results.
- `tests/expected-real-data.json`: what the data CI tier (`scripts/plugin_examples.py run`) must find on real data ([In CI](../README.md#in-ci)): the files written for a 16-electrode design at Ernie's cap positions with two option sets, the points read back from them, and the points read from `cap16.bvef` registered to Ernie's scalp.

## Use

Install, enable and check it as [the overview](../README.md) shows, then:

```bash
eeglayoutlab design cap16.bvef cap16_fiducials.bvef --reader example.bvef --out design.json
eeglayoutlab export design.json --writer example.bvef --writer-options '{"unit": "cm", "fiducials": "inline"}' \
  --out-dir exported
```

## Tests

```bash
"$PYTHON" -m pytest -q examples/plugins/bvef-format/tests
cd examples/plugins/bvef-format && "$PYTHON" tests/test_bvef.py --record   # only after an intended change
```
