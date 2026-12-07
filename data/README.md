# Application data bundle

`manifest.json` pins the 21 frozen input files (`406,226,293` bytes / `387.41 MiB`) needed by the app—Ernie FEM mesh, forward bank, candidate geometry, source arrays, pointers, supplied records, and `SOURCES.md`. Browser display assets live in the Git checkout under `webapp/public/`.

## Download and install

Download `eeglayoutlab-data-v1.tar.gz` and `eeglayoutlab-data-v1.tar.gz.sha256` from [Release v0.2.0](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0) into `releases/` (no GitHub sign-in needed):

```sh
mkdir -p releases
eeglayoutlab_release=https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz" -o releases/eeglayoutlab-data-v1.tar.gz
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz.sha256" -o releases/eeglayoutlab-data-v1.tar.gz.sha256
(cd releases && shasum -a 256 -c eeglayoutlab-data-v1.tar.gz.sha256)
python3 scripts/data_bundle.py install releases/eeglayoutlab-data-v1.tar.gz
python3 scripts/data_bundle.py verify
```

On Linux, use `sha256sum -c`. Then continue with the [source installation guide](../docs/source-installation.md).

## Local bundle tools

Run from the repository root (`--root` targets another checkout):

```sh
python3 scripts/data_bundle.py verify
python3 scripts/data_bundle.py install /path/to/eeglayoutlab-data-v1.tar.gz
python3 scripts/data_bundle.py export --output /path/to/eeglayoutlab-data-v1.tar.gz
```

`data_bundle.py` uses only the Python standard library and never accesses the network. `install` requires a byte-identical manifest match, rejects unexpected files, symlinks, or path traversal, and can be re-run safely if interrupted. `export` writes a deterministic archive without overwriting an existing file.

```sh
python3 -m unittest discover -s tests -p test_data_bundle.py
```
