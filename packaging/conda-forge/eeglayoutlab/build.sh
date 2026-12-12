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

# 2. The package. The workers take the scientific root from where the eeglayoutlab they import is and identities
#    hash the files at root-relative paths, so the root tree below holds a copy of what the workers import.
"${PYTHON}" -m pip install . -vv --no-deps --no-build-isolation
# The recipe's entry point replaces the script that pip writes.
rm -f "${PREFIX}/bin/eeglayoutlab"

# 3. The scientific root: the checkout's files at their relative paths, nothing renamed.
root="${PREFIX}/share/eeglayoutlab/root"
mkdir -p "${root}/src" "${root}/data" "${root}/webapp/dist"
# The workers are modules of eeglayoutlab (phase 4 plan, slice 3). They run from R/src, which the service puts first
# on their import path, and their keys hash them there: R holds that package's own file, its workers and the
# science modules that the workers import (core, forward, adapters, workflows), nothing of the task system. The
# service itself runs from site-packages.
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
# A maintainer tool that builds configs/radius_capacity.json in a checkout: the module it runs is in no worker's
# closure, so the root does not hold it (phase 4, slice 7), and the copy could not run there.
rm -f "${root}/scripts/build_radius_capacity.py"
find "${root}" \( -name __pycache__ -o -name '*.pyc' -o -name .DS_Store \) -prune -exec rm -rf {} +
