#!/usr/bin/env bash
# Build FM1 Open firmware without Windows.
#   firmware/build.sh            build upstream fm1_open at the pinned commit
#   FM1_OPEN_DIR=~/x firmware/build.sh   build your own checkout/fork instead
# x86-64 Linux: runs natively. Anything else (macOS, ARM): runs in Docker (linux/amd64).
# Output: firmware/out/
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REF="${FM1_OPEN_REF:-4c7496daac04a95ff10d1afdcc8f9ead2dbabc41}"
PWSH_VERSION=7.4.6
die() { echo "build.sh: $*" >&2; exit 1; }

if [[ "$(uname -s)/$(uname -m)" != Linux/x86_64 && -z "${FM1_IN_DOCKER:-}" ]]; then
    command -v docker >/dev/null || die "needs Docker on this machine (Docker Desktop, OrbStack or colima)."
    docker info >/dev/null 2>&1 || die "Docker is installed but not running."
    docker build -q --platform linux/amd64 -t fm1-build "$HERE/port" >/dev/null
    mounts=(-v "$HERE/..:/repo" -v fm1-cache:/cache)
    envs=(-e FM1_IN_DOCKER=1 -e FM1_CACHE=/cache -e FM1_OPEN_REF="$REF" -e FM1_ACCEPT_TOOLCHAIN="${FM1_ACCEPT_TOOLCHAIN:-}")
    if [[ -n "${FM1_OPEN_DIR:-}" ]]; then
        mounts+=(-v "$(cd "$FM1_OPEN_DIR" && pwd):/src:ro"); envs+=(-e FM1_OPEN_DIR=/src)
    fi
    exec docker run --rm --platform linux/amd64 "${mounts[@]}" "${envs[@]}" -w /repo fm1-build firmware/build.sh "$@"
fi

CACHE="${FM1_CACHE:-$HOME/.cache/fm1}"
mkdir -p "$CACHE"

# 1. JieLi Linux toolchain (same source as Felucca's tools/get_toolchain.sh)
if [[ -z "${JIELI_TOOLCHAIN:-}" ]]; then
    if ! ls -d "$CACHE"/jieli/jieli-linux-toolchains-* >/dev/null 2>&1; then
        echo "== downloading JieLi Linux toolchain"
        mkdir -p "$CACHE/jieli"
        curl -fL --retry 3 https://pkgman.jieliapp.com/s/linux-toolchain | tar -xJ -C "$CACHE/jieli"
    fi
    JIELI_TOOLCHAIN="$(ls -d "$CACHE"/jieli/jieli-linux-toolchains-* | sort | tail -1)"
fi
[[ -x "$JIELI_TOOLCHAIN/pi32v2/bin/clang" ]] || die "no pi32v2/bin/clang in $JIELI_TOOLCHAIN"

# 2. PowerShell 7 (upstream build logic is PowerShell; we run it as-is, minus Windows bits)
if ! command -v pwsh >/dev/null; then
    if [[ ! -x "$CACHE/pwsh/pwsh" ]]; then
        echo "== downloading PowerShell $PWSH_VERSION"
        mkdir -p "$CACHE/pwsh"
        curl -fsSL "https://github.com/PowerShell/PowerShell/releases/download/v$PWSH_VERSION/powershell-$PWSH_VERSION-linux-x64.tar.gz" | tar -xz -C "$CACHE/pwsh"
        chmod +x "$CACHE/pwsh/pwsh"
    fi
    PATH="$CACHE/pwsh:$PATH"
fi

# 3. Source: your checkout, or upstream at the pinned commit
if [[ -n "${FM1_OPEN_DIR:-}" ]]; then
    SRC="$FM1_OPEN_DIR"
else
    SRC="$CACHE/fm1_open"
    [[ -d "$SRC/.git" ]] || git clone -q https://github.com/m-vave/fm1_open "$SRC"
    git -C "$SRC" fetch -q origin "$REF" 2>/dev/null || git -C "$SRC" fetch -q origin
    git -C "$SRC" checkout -q --detach "$REF"
fi

# 4. Fresh build tree (never build inside the source)
TREE="$CACHE/tree"
rm -rf "$TREE"; mkdir -p "$TREE"
( cd "$SRC" && tar --exclude=.git --exclude=build -cf - . ) | ( cd "$TREE" && tar -xf - )

python3 "$HERE/port/port_build.py" "$TREE" --toolchain "$JIELI_TOOLCHAIN" \
    --lock "$HERE/linux-toolchain.lock" --env-file "$CACHE/tc.env"
# shellcheck disable=SC1091
source "$CACHE/tc.env"
export FM1_TC_CLANG FM1_TC_LD FM1_TC_NM FM1_TC_OBJCOPY FM1_TC_GOLD

echo "== building"
pwsh -NoProfile -NonInteractive -File "$TREE/sdk/Build.linux.ps1" -FirmwareOnly -Toolchain "$JIELI_TOOLCHAIN/pi32v2"

# 5. Collect
OUT="$HERE/out"; mkdir -p "$OUT"
B="$TREE/build/dx7"
cp "$B/generated/FM1_OFFICIAL_OPEN.fwsc" "$B"/{firmware-report.json,package-report.json,build-identity.json,sdk.map} \
   "$TREE/toolchain-report.json" "$OUT/"
( cd "$OUT" && sha256sum FM1_OFFICIAL_OPEN.fwsc | tee FM1_OFFICIAL_OPEN.fwsc.sha256 )
echo "== done: $OUT/FM1_OFFICIAL_OPEN.fwsc"
