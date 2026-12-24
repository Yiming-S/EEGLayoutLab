#!/usr/bin/env bash
# The documented one-line installation (docs/installation.md, section 3) from $SITE, run by
# .github/workflows/application.yml: install, run again, start the service, uninstall. With `container`, as root in a
# fresh container: installs curl if the distribution lacks it, then does the rest as an ordinary user.
set -Eeuo pipefail
trap 'printf "\nApplication install failed at line %s\n" "$LINENO" >&2' ERR
phase() { printf '\n==> %s\n' "$*"; }

if [ "${1:-}" = container ]; then
    . /etc/os-release
    phase "$PRETTY_NAME, $(uname -m)"
    if ! command -v curl >/dev/null; then
        apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends ca-certificates curl >/dev/null
    fi
    useradd --create-home --shell /bin/bash researcher
    exec setpriv --reuid=researcher --regid=researcher --clear-groups \
        env -i HOME=/home/researcher PATH=/usr/local/bin:/usr/bin:/bin SITE="$SITE" bash "$0"
fi

export EEGLAYOUTLAB_CHANNEL="$SITE/conda"
bin="$HOME/.local/bin/eeglayoutlab"
curl -fsS --retry 10 --retry-connrefused -o /dev/null "$SITE/install.sh"

phase "Install"
curl -fsSL "$SITE/install.sh" | sh -s -- --data none
test "$("$bin" --version)" = "eeglayoutlab $(curl -fsSL "$SITE/conda/latest")"
# A plugin is installed with the environment's own pip (docs/user-manual.md, Plugins); micromamba, asked for the
# application alone, adds none. -I: a pip in the user's own site-packages does not count.
"$(dirname "$(readlink "$bin")")/python" -I -m pip --version

phase "Run again"
curl -fsSL "$SITE/install.sh" | sh -s -- --data none | grep 'already installed'

phase "Start the service and open the interface"
workspace="$HOME/eeglayoutlab-workspace"
log="$(mktemp)"
"$bin" serve "$workspace" --no-browser >"$log" 2>&1 &
service=$!
for _ in $(seq 120); do
    url=$(grep -o 'http://127.0.0.1:[0-9]*/open?token=[0-9a-f]*' "$log" || true)
    [ -n "$url" ] && break
    sleep 1
done
[ -n "$url" ] || { cat "$log"; exit 1; }
page="$(mktemp)"
curl -fsSL -c "$(mktemp)" -o "$page" "$url"
grep -q '<title>EEG Layout Lab' "$page"
kill "$service"
wait "$service" || true

phase "Uninstall"
curl -fsSL "$SITE/install.sh" | sh -s -- --uninstall
test ! -e "$bin" && test ! -e "$HOME/.local/opt/eeglayoutlab" && test -d "$workspace"
phase "The one-line installation passed"
