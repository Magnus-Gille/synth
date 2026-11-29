#!/usr/bin/env bash
# Build _work/fm1sim: the FM-1's own DX7 voice engine (m-vave/fm1_open web/synth, GPL-3.0 w/ linking
# exception) as an offline MIDI->audio renderer for fm1lab.py. Pinned to the fm1_open commit below.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; W="$HERE/_work"; mkdir -p "$W"
REV="${FM1_OPEN_REV:-main}"
R="${FM1_OPEN_DIR:-$W/fm1_open}"
[[ -d "$R/.git" ]] || git clone -q https://github.com/m-vave/fm1_open "$R"
[[ "$REV" == main ]] || git -C "$R" checkout -q "$REV"
echo "fm1_open @ $(git -C "$R" rev-parse HEAD)"
gcc -O2 -std=c11 -fwrapv -DFM1_HOST_TEST -DFM1_OPEN_WEB \
  -I"$R/web/engine" -I"$R/web/synth" -I"$R/third_party/synth" -I"$R/sdk/include" -I"$R/app/synth" -I"$R/app" \
  "$HERE/fm1sim.c" "$R"/web/synth/dx7*.c "$R/web/synth/fixed.c" "$R/web/synth/adsr.c" "$R/web/synth/psg.c" "$R/third_party/synth/emu2149.c" -lm -o "$W/fm1sim"
echo "built $W/fm1sim"
