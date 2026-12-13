#!/bin/bash
# Build for Linux and macOS. Since phase 4, slice 13, step 4 the installed form has no scientific root: the package
# holds its code and its resources, the interface and the documentation are installed beside it in
# $PREFIX/share/eeglayoutlab, and model data is installed in the data directory by `eeglayoutlab data`.
set -euxo pipefail

# 1. The interface, exported as static pages to webapp/dist/client (next.config.ts: output 'export'),
#    plus the bundled runtime npm package license inventory for recipe.yaml's license_file.
export npm_config_cache="${NPM_CACHE:-${SRC_DIR}/.npm-cache}"
pushd webapp
npm ci --no-audit --no-fund --prefer-offline
npm run build
node scripts/third-party-licenses.mjs --out "${SRC_DIR}/THIRD_PARTY_WEB_LICENSES.txt"
popd

# 2. The package, with its resources (pyproject.toml, package data eeglayoutlab/resources/**/*): the copies of the
#    checkout's configurations, model inputs, runtime locks, package index and examples that the service and the
#    workers read. The workers run from site-packages under the environment's interpreter.
"${PYTHON}" -m pip install . -vv --no-deps --no-build-isolation
# The recipe's entry point replaces the script that pip writes.
rm -f "${PREFIX}/bin/eeglayoutlab"

# 3. The interface and the documentation, where `eeglayoutlab serve` finds them without a checkout
#    (jobs.runtime.interface_dir and docs_dir).
shared="${PREFIX}/share/eeglayoutlab"
mkdir -p "${shared}"
cp -R webapp/dist/client "${shared}/web"
cp "${SRC_DIR}/THIRD_PARTY_WEB_LICENSES.txt" "${shared}/web/THIRD_PARTY_WEB_LICENSES.txt"
# The .br/.gz sidecars that npm run build writes (scripts/precompress-models.mjs, about 31 MB) are left out, as
# build-showcase.mjs leaves them out: the service sends the original bytes only and answers 404 for them (static.py).
find "${shared}/web" -type f \( -name '*.br' -o -name '*.gz' \) -delete
if command -v mkdocs >/dev/null 2>&1; then
  mkdocs build --strict --site-dir "${shared}/docs"
fi
find "${shared}" -name .DS_Store -delete
