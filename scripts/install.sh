#!/bin/sh
# Installs EEGLayoutLab into a folder of its own: no conda, no administrator rights, no change to an existing
# conda or to your shell's files.
#
#   curl -fsSL https://eeglayout.org/install.sh | sh
#   curl -fsSL https://eeglayout.org/install.sh | sh -s -- --help
#
# It downloads micromamba (checked against the SHA-256 below) and has it install the same Conda packages that
# `conda create -c https://eeglayout.org/conda` installs. Run it again to update.
set -eu

MICROMAMBA_VERSION=2.10.0-1
MICROMAMBA_SHA256_OSX_ARM64=488515013ecdeb3756bb81439a58d612866abecd0b3f3bbbc69de5e31a04efff
MICROMAMBA_SHA256_LINUX_64=73ffc9f5294c552c6abf3c647a014e3076a19e6dccd01286302e923a1cba9d1d
CHANNEL=${EEGLAYOUTLAB_CHANNEL:-https://eeglayout.org/conda}
GUIDE=https://eeglayout.org/docs/latest/installation/
NEEDED_MB=2000

usage() {
    cat <<'EOF'
Install, update or remove EEGLayoutLab (macOS 14+ on Apple Silicon, Linux x86_64).

  curl -fsSL https://eeglayout.org/install.sh | sh -s -- [OPTIONS]

  --version X.Y.Z    install this version instead of the newest
  --data full        also download all the default model data (1.80 GB)
  --data base        also download the base model data only (0.41 GB; layout search)
  --data none        do not download model data, and do not ask
  --prefix DIR       install here (default: ~/.local/opt/eeglayoutlab)
  --bin-dir DIR      put the `eeglayoutlab` command here (default: ~/.local/bin)
  --uninstall        remove the application; your model data and workspaces are kept
  --help             show this text

Without --data the installer asks when it runs in a terminal; otherwise it installs the application only.

Environment: EEGLAYOUTLAB_CHANNEL (another address of the Conda channel), EEGLAYOUTLAB_MICROMAMBA (a micromamba
already on this machine, used instead of downloading one).
EOF
}

say() { printf '%s\n' "$*"; }
step() { printf '\n==> %s\n' "$*"; }
die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

fetch() { # URL FILE
    if have curl; then
        curl -fsSL --retry 3 -o "$2" "$1"
    elif have wget; then
        wget -q -O "$2" "$1"
    else
        die 'curl or wget is needed.'
    fi
}

sha256() {
    if have sha256sum; then
        sha256sum "$1" | cut -d' ' -f1
    elif have shasum; then
        shasum -a 256 "$1" | cut -d' ' -f1
    else
        die 'sha256sum or shasum is needed to check the download.'
    fi
}

platform() {
    case "$(uname -s)" in
        Darwin)
            # A terminal under Rosetta reports x86_64 on Apple Silicon.
            [ "$(uname -m)" = arm64 ] || [ "$(sysctl -n hw.optional.arm64 2>/dev/null || :)" = 1 ] ||
                die "Intel Macs run the Linux version in Docker: $GUIDE"
            macos=$(sw_vers -productVersion)
            [ "${macos%%.*}" -ge 14 ] || die "macOS 14 or newer is needed; this is macOS $macos."
            PLATFORM=osx-arm64 ;;
        Linux)
            [ "$(uname -m)" = x86_64 ] || die "Linux on $(uname -m) is not supported, only x86_64."
            glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | cut -d' ' -f2 || :)
            [ -n "$glibc" ] || die 'a Linux with glibc 2.28 or newer is needed (Alpine and other musl systems have none).'
            minor=${glibc#*.}
            [ "${glibc%%.*}" -eq 2 ] && [ "${minor%%.*}" -ge 28 ] ||
                die "glibc 2.28 or newer is needed; this system has $glibc."
            PLATFORM=linux-64 ;;
        *) die "$(uname -s) is not supported. On Windows, use WSL2: $GUIDE" ;;
    esac
}

# Deletes only what this installer writes.
discard() {
    case "$1" in
        "$PREFIX"/envs/?*|"$PREFIX/work") rm -rf "$1" ;;
        *) die "refusing to delete $1" ;;
    esac
}

running() { # whether a process runs a program under the folder $1
    ps -A -o command= 2>/dev/null | grep -F -- "$1/" | grep -v -F 'grep -F' >/dev/null
}

starts() { "$1/bin/eeglayoutlab" --version >/dev/null 2>&1; }

# micromamba may report success after an interruption, so the libraries are loaded once before an environment counts.
loads() { "$1/bin/python" -I -c 'import cortech, fastapi, matplotlib, nibabel, numba, pip, scipy, uvicorn'; }

# An environment is marked once it is whole: one that an interruption left may start and lack a library.
complete() { [ -f "$1/.eeglayoutlab-complete" ] && starts "$1"; }

# The command is a link into PREFIX; a file or link of another origin is left alone.
is_ours() { [ -L "$COMMAND" ] && case "$(readlink "$COMMAND")" in "$PREFIX"/envs/*) true ;; *) false ;; esac; }

data_directory() {
    if [ -n "${EEGLAYOUTLAB_DATA_DIR:-}" ]; then
        say "$EEGLAYOUTLAB_DATA_DIR"
    elif [ "$(uname -s)" = Darwin ]; then
        say "$HOME/Library/Application Support/EEGLayoutLab"
    else
        say "${XDG_DATA_HOME:-$HOME/.local/share}/eeglayoutlab"
    fi
}

uninstall() {
    [ -f "$MARKER" ] || die "$PREFIX holds no EEGLayoutLab installed by this script."
    if running "$PREFIX/envs"; then
        die 'EEGLayoutLab is running. Stop it (Control + C in its terminal), then run this again.'
    fi
    if is_ours; then rm -f "$COMMAND"; fi
    for environment in "$PREFIX"/envs/*; do
        if [ -e "$environment" ]; then discard "$environment"; fi
    done
    discard "$PREFIX/work"
    rm -f "$PREFIX/micromamba" "$MARKER"
    rmdir "$PREFIX/envs" "$PREFIX" 2>/dev/null || say "Other files in $PREFIX were kept."
    say 'EEGLayoutLab was removed. These are kept; delete them yourself if you no longer need them:'
    say "  model data and calculation records: $(data_directory)"
    say "  your workspaces, by default:        $HOME/eeglayoutlab-workspace"
}

get_micromamba() {
    if [ -n "${EEGLAYOUTLAB_MICROMAMBA:-}" ]; then
        [ -x "$EEGLAYOUTLAB_MICROMAMBA" ] || die "EEGLAYOUTLAB_MICROMAMBA is not a program: $EEGLAYOUTLAB_MICROMAMBA"
        MICROMAMBA=$EEGLAYOUTLAB_MICROMAMBA
        return
    fi
    MICROMAMBA=$PREFIX/micromamba
    case "$PLATFORM" in
        osx-arm64) expected=$MICROMAMBA_SHA256_OSX_ARM64 ;;
        *) expected=$MICROMAMBA_SHA256_LINUX_64 ;;
    esac
    if [ -f "$MICROMAMBA" ] && [ "$(sha256 "$MICROMAMBA")" = "$expected" ]; then return; fi
    say "Downloading micromamba $MICROMAMBA_VERSION..."
    fetch "https://github.com/mamba-org/micromamba-releases/releases/download/$MICROMAMBA_VERSION/micromamba-$PLATFORM" \
        "$PREFIX/work/micromamba" || die 'micromamba could not be downloaded from github.com.'
    [ "$(sha256 "$PREFIX/work/micromamba")" = "$expected" ] ||
        die 'the downloaded micromamba does not match its SHA-256; nothing was installed.'
    chmod +x "$PREFIX/work/micromamba"
    mv -f "$PREFIX/work/micromamba" "$MICROMAMBA"
}

create_environment() { # DIR
    # Neither the settings of an existing conda nor its folders are read or written: no configuration files, none of
    # its variables, and a home of micromamba's own for its caches and its list of environments. pip is named because
    # micromamba, asked for the application alone, adds none, and a plugin is installed with the environment's own
    # pip (docs/user-manual.md, Plugins).
    (
        for name in $(env | sed -n -e 's/^\(CONDA_[A-Za-z0-9_]*\)=.*/\1/p' -e 's/^\(MAMBA_[A-Za-z0-9_]*\)=.*/\1/p'); do
            unset "$name"
        done
        mkdir -p "$PREFIX/work/home"
        HOME=$PREFIX/work/home "$MICROMAMBA" create -y --no-rc -r "$PREFIX/work/root" -p "$1" --override-channels \
            --strict-channel-priority -c "$CHANNEL" -c conda-forge "eeglayoutlab==$VERSION" pip </dev/null
    )
}

path_hint() {
    case ":$PATH:" in *":$BIN_DIR:"*) return ;; esac
    say ''
    say "$BIN_DIR is not on your PATH. To type just \`eeglayoutlab\`, run this once and open a new terminal:"
    # shellcheck disable=SC2016  # $PATH is for the user's shell file
    case "${SHELL:-}" in
        */fish) say "  fish_add_path $BIN_DIR" ;;
        */zsh) printf "  echo 'export PATH=\"%s:\$PATH\"' >> ~/.zshrc\n" "$BIN_DIR" ;;
        *) printf "  echo 'export PATH=\"%s:\$PATH\"' >> ~/.bashrc\n" "$BIN_DIR" ;;
    esac
}

no_desktop() {
    [ -n "${SSH_CONNECTION:-}" ] || { [ "$PLATFORM" = linux-64 ] && [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; }
}

remote_hint() {
    say 'No desktop session here, so no browser is opened. On your own computer, run'
    say '  ssh -L 8765:127.0.0.1:8765 you@this-server'
    say 'and open the http://127.0.0.1:8765/open?token=... address that the application prints.'
}

ask_data() { # sets DATA; the answer comes from the terminal, since standard input is this script
    say ''
    say 'EEGLayoutLab needs model data to calculate. What should be downloaded now?'
    say '  1) all default data, 1.80 GB: layout search, and scoring your own electrode coordinates'
    say '  2) base data only, 0.41 GB:   layout search'
    say '  3) nothing now'
    while :; do
        printf 'Choose 1, 2 or 3 [1]: '
        read -r answer </dev/tty || answer=3
        case "$answer" in
            ''|1) DATA=full; return ;;
            2) DATA=base; return ;;
            3) DATA=none; return ;;
        esac
    done
}

main() {
    PREFIX=$HOME/.local/opt/eeglayoutlab
    BIN_DIR=$HOME/.local/bin
    VERSION=''
    DATA=''
    remove=no
    while [ $# -gt 0 ]; do
        case "$1" in
            --version|--data|--prefix|--bin-dir)
                [ $# -ge 2 ] || die "$1 needs a value; see --help."
                case "$1" in
                    --version) VERSION=${2#v} ;;
                    --data) DATA=$2 ;;
                    --prefix) PREFIX=$2 ;;
                    --bin-dir) BIN_DIR=$2 ;;
                esac
                shift 2 ;;
            --uninstall) remove=yes; shift ;;
            --help|-h) usage; exit 0 ;;
            *) die "unknown option $1; see --help." ;;
        esac
    done
    case "$DATA" in ''|full|base|none) ;; *) die "--data takes full, base or none, not $DATA." ;; esac
    PREFIX=${PREFIX%/}
    BIN_DIR=${BIN_DIR%/}
    case "$PREFIX" in
        *[[:space:]]*) die "Conda packages do not work under a path with spaces; choose another --prefix than $PREFIX." ;;
        "$HOME"|'') die '--prefix must be a folder of its own.' ;;
        /*) ;;
        *) PREFIX=$(pwd)/$PREFIX ;;
    esac
    case "$BIN_DIR" in /*) ;; *) BIN_DIR=$(pwd)/$BIN_DIR ;; esac
    MARKER=$PREFIX/.eeglayoutlab-install
    COMMAND=$BIN_DIR/eeglayoutlab

    if [ "$remove" = yes ]; then uninstall; return; fi

    platform
    if [ -d "$PREFIX" ] && [ ! -f "$MARKER" ] && [ -n "$(ls -A "$PREFIX")" ]; then
        die "$PREFIX holds other files; choose another --prefix."
    fi
    mkdir -p "$PREFIX/envs"
    : > "$MARKER"
    discard "$PREFIX/work"
    mkdir "$PREFIX/work"
    environment=''
    trap 'discard "$PREFIX/work"; if [ -n "$environment" ]; then discard "$environment"; fi' EXIT
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM

    if [ -z "$VERSION" ]; then
        fetch "$CHANNEL/latest" "$PREFIX/work/latest" || die "$CHANNEL could not be read. Check your connection."
        VERSION=$(cat "$PREFIX/work/latest")
    fi
    case "$VERSION" in
        *[!0-9.]*|.*|*.|*..*|'') die "not a version: $VERSION" ;;
    esac

    target=$PREFIX/envs/$VERSION
    if complete "$target"; then
        step "EEGLayoutLab $VERSION is already installed in $PREFIX"
    else
        available=$(df -Pk "$PREFIX" | awk 'NR == 2 { print int($4 / 1024) }')
        [ "$available" -ge "$NEEDED_MB" ] ||
            die "the installation needs $NEEDED_MB MB of free space; $PREFIX has $available MB."
        step "Installing EEGLayoutLab $VERSION in $PREFIX"
        if have conda || have mamba || [ -n "${CONDA_EXE:-}" ]; then
            say 'Your conda is not used or changed. To install into it instead, stop this and run:'
            say "  conda env create -f ${CHANNEL%/conda}/environment.yml"
        fi
        discard "$target" # what an interrupted installation left
        environment=$target
        get_micromamba
        create_environment "$target" || die "EEGLayoutLab $VERSION could not be installed; see the message above."
        { starts "$target" && loads "$target"; } || die 'the installation is not complete; run this again.'
        : > "$target/.eeglayoutlab-complete"
        environment=''
    fi

    mkdir -p "$BIN_DIR"
    if is_ours || { [ ! -e "$COMMAND" ] && [ ! -L "$COMMAND" ]; }; then
        ln -s "$target/bin/eeglayoutlab" "$PREFIX/work/eeglayoutlab"
        mv -f "$PREFIX/work/eeglayoutlab" "$COMMAND"
        run=$COMMAND
        if [ "$(command -v eeglayoutlab || :)" = "$COMMAND" ]; then run=eeglayoutlab; fi
    else
        say "$COMMAND is not from this installer and was left alone."
        run=$target/bin/eeglayoutlab
    fi

    updated=no
    for old in "$PREFIX"/envs/*; do
        if [ "$old" = "$target" ] || [ ! -e "$old" ]; then continue; fi
        updated=yes
        if running "$old"; then
            say "Version ${old##*/} is still running and was kept; run this again after you stop it to remove it."
        else
            discard "$old"
        fi
    done
    discard "$PREFIX/work"
    trap - EXIT HUP INT TERM

    say ''
    say "EEGLayoutLab $VERSION is ready."
    if [ "$run" = "$COMMAND" ]; then path_hint; fi

    terminal=no
    if [ -t 1 ] && (: </dev/tty) 2>/dev/null; then terminal=yes; fi
    start=no
    if [ -d "$(data_directory)/packages/base" ] && [ -d "$(data_directory)/packages/scalp-node-table" ]; then
        say "The default model data is already in $(data_directory)."
    elif [ -z "$DATA" ] && [ "$terminal" = yes ] && [ "$updated" = no ]; then
        ask_data
        if [ "$DATA" != none ]; then start=yes; fi
    fi
    if [ "$start" = yes ]; then
        set -- quickstart
        if [ "$DATA" = base ]; then set -- "$@" --base-only; fi
        if no_desktop; then
            say ''
            remote_hint
            set -- "$@" --no-browser --port 8765
        fi
        step "Starting: $run $*"
        exec "$target/bin/eeglayoutlab" "$@" </dev/tty
    fi
    case "$DATA" in
        full) step 'Downloading the default model data'; "$target/bin/eeglayoutlab" data install </dev/null ;;
        base) step 'Downloading the base model data'; "$target/bin/eeglayoutlab" data install base </dev/null ;;
    esac

    say ''
    say 'To start it (a first start downloads model data that is missing; add --base-only for the 0.41 GB base set):'
    if no_desktop; then
        say "  $run quickstart --no-browser --port 8765"
        say ''
        remote_hint
    else
        say "  $run quickstart"
    fi
}

# Last, and in braces: a download that was cut short runs nothing.
{ main "$@"; }
