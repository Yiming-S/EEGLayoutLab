#!/bin/bash
# Build for Linux and macOS, laid out as design 0002 decides.
set -euxo pipefail

# 1. The interface, exported as static pages to webapp/dist/client (next.config.ts: output 'export'),
#    plus the bundled runtime npm package license inventory for recipe.yaml's license_file.
export npm_config_cache="${NPM_CACHE:-${SRC_DIR}/.npm-cache}"
pushd webapp
npm ci --no-audit --no-fund --prefer-offline
npm run build
node scripts/third-party-licenses.mjs --out "${SRC_DIR}/THIRD_PARTY_WEB_LICENSES.txt"
popd

# 2. The eeglayoutlab package only. compact_eeg is installed once, in the root tree below, because the workers
#    take the scientific root from where the compact_eeg they import is and identities hash the files at
#    root-relative paths.
"${PYTHON}" - <<'EOF'
import pathlib
pyproject = pathlib.Path('pyproject.toml')
text = pyproject.read_text()
old = '[tool.setuptools.packages.find]\nwhere = ["src"]\n'
assert old in text, 'pyproject.toml layout changed'
pyproject.write_text(text.replace(old, old + 'include = ["eeglayoutlab*"]\n'))
EOF
"${PYTHON}" -m pip install . -vv --no-deps --no-build-isolation
# The recipe's entry point replaces the script that pip writes.
rm -f "${PREFIX}/bin/eeglayoutlab"
test ! -e "${SP_DIR}/compact_eeg"

# 3. The scientific root: the checkout's files at their relative paths, nothing renamed.
root="${PREFIX}/share/eeglayoutlab/root"
mkdir -p "${root}/src" "${root}/data" "${root}/webapp/dist"
cp -R src/compact_eeg "${root}/src/"
# The workers are modules of eeglayoutlab (phase 4 plan, slice 3). They run from R/src, which the service puts first
# on their import path, and their keys hash them there: R holds that package's own file, its workers and the
# modules of the science core that the workers import, nothing else of it. The service itself runs from
# site-packages.
mkdir -p "${root}/src/eeglayoutlab"
cp src/eeglayoutlab/__init__.py "${root}/src/eeglayoutlab/"
cp -R src/eeglayoutlab/workers "${root}/src/eeglayoutlab/"
# What the workers import of the package is what the manifest of their import closures names (slices 5 and 6);
# the command is the one the tests build their installed root with.
"${PYTHON}" -m eeglayoutlab.workers.closure --source src --copy-to "${root}/src"
cp -R scripts configs examples "${root}/"
cp data/manifest.json data/packages.json data/SOURCES.md data/README.md "${root}/data/"
cp -R webapp/public "${root}/webapp/"
cp -R webapp/dist/client "${root}/webapp/dist/"
cp "${SRC_DIR}/THIRD_PARTY_WEB_LICENSES.txt" "${root}/webapp/dist/client/THIRD_PARTY_WEB_LICENSES.txt"
# The .br/.gz sidecars that npm run build writes (scripts/precompress-models.mjs, about 31 MB) are left out, as
# build-showcase.mjs leaves them out: the service sends the original bytes only and answers 404 for them (static.py).
find "${root}/webapp/dist/client" -type f \( -name '*.br' -o -name '*.gz' \) -delete
if command -v mkdocs >/dev/null 2>&1; then
  mkdocs build --strict --site-dir "${root}/site"
fi
rm -rf "${root}/examples/outputs"
find "${root}" \( -name __pycache__ -o -name '*.pyc' -o -name .DS_Store \) -prune -exec rm -rf {} +
