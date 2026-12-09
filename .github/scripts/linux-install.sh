#!/usr/bin/env bash
# The documented Linux source route (docs/source-installation.md, "Linux x86_64" and "Intel Mac"), run as root in a
# fresh container of one distribution by .github/workflows/install.yml: prerequisites from the distribution,
# Miniforge and Node.js from upstream, a clone of the commit under test (mounted read-only at /src) and
# `setup_local.py --smoke` with the public base data. Needs NODE_VERSION.
set -Eeuo pipefail
phase() { printf '\n==> %s\n' "$*"; }
trap 'printf "\nLinux install failed at line %s\n" "$LINENO" >&2' ERR

phase "Distribution"
. /etc/os-release
printf '%s, %s, %s\n' "$PRETTY_NAME" "$(uname -m)" "$(ldd --version 2>&1 | sed -n 1p)"

phase "Prerequisites from the distribution"
python=python3
if command -v apt-get >/dev/null; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends ca-certificates curl git python3 xz-utils socat hostname >/dev/null
else
    packages=(git tar xz socat hostname findutils)
    # RHEL 8 and its clones ship Python 3.6 as python3; setup_local.py needs 3.9 or newer.
    case "$VERSION_ID" in
        8*) packages+=(python39); python=python3.9 ;;
        *) packages+=(python3) ;;
    esac
    dnf install -y -q "${packages[@]}"
fi
"$python" --version

phase "Miniforge and Node.js $NODE_VERSION, as the Intel Mac steps install them"
curl -fsSLo /tmp/miniforge.sh https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash /tmp/miniforge.sh -b -p /opt/miniforge3 >/dev/null
curl -fsSL "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION-linux-x64.tar.xz" | tar -xJ -C /opt
export PATH="/opt/miniforge3/bin:/opt/node-v$NODE_VERSION-linux-x64/bin:$PATH"
printf 'conda %s, node %s\n' "$(conda --version | cut -d' ' -f2)" "$(node --version)"

phase "Clone the commit under test"
git config --global --add safe.directory '*'
git clone -q /src /work/EEGLayoutLab
cd /work/EEGLayoutLab
git log -1 --format='%h %s'

phase "Linux source setup with the public base data"
"$python" scripts/setup_local.py --smoke

phase "The Linux source route passed"
