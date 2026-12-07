# Native calculation release check

`verify_native_release.py` runs a fresh native FEM solve in a clean workspace (copying declared source and frozen inputs without historical caches) and compares every output against a qualified reference manifest (`eeglayoutlab-native-release-reference/1`, kept outside Git).

```bash
python scripts/verify_native_release.py \
  --source-root /absolute/path/EEGLayoutLab \
  --reference-manifest /absolute/path/reference/reference.json \
  --workspace /absolute/path/EEGLayoutLab/artifacts/native-release-check \
  --python /absolute/path/qualified-python
```

Running without `--execute-new-fem` prints the plan; add `--execute-new-fem` with a fresh workspace path to run the solve.

The check verifies that a native FEM model was actually solved (cache hits fail the gate) and compares all nine reference artifacts: request, result, and full forward matrix across coordinate evaluation, single-source reception, and multi-source reception, plus evaluated coordinates, signal arrays, and non-timing quality fields. Reports are written to `<workspace>/native-release-report/`. Re-qualify separately for a different OS, CPU architecture, or numerical runtime.
