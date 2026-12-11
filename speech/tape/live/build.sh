#!/usr/bin/env bash
# Build the Swedish-only eSpeak-ng WASM engine + the live "talking cassette" player.
# Needs: git, cmake, a C compiler, emsdk (emcc on PATH), python3.
# Result: talande_kassett_live.html (text + engine + player, one file, no network).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); W=${WORK:-$HERE/_work}; mkdir -p "$W"
ESPEAK_REV=${ESPEAK_REV:-ee9fa7cc4704d683020526f47a9655f14c8d5f4c}   # pinned; output verified against this
BUDGET_XZ=${BUDGET_XZ:-330000}                                          # bytes, engine + player (text excluded)
TEXT=$(cd "$(dirname "${TEXT:-$HERE/../text.txt}")" && pwd)/$(basename "${TEXT:-$HERE/../text.txt}")   # UTF-8 text to put on tape
EMSDK_VERSION=${EMSDK_VERSION:-7.0.1}   # byte-identical output needs the same emcc (JS glue differs between versions)
have=$(emcc --version | head -1 | sed -E 's/.* ([0-9]+\.[0-9]+\.[0-9]+) .*/\1/')
if [ "$have" != "$EMSDK_VERSION" ]; then
  echo "WARNING: emcc $have != pinned $EMSDK_VERSION -> output works but is not byte-identical to the committed file" >&2
  echo "         (emsdk install $EMSDK_VERSION && emsdk activate $EMSDK_VERSION)" >&2
fi
python3 -c 'import lzma' 2>/dev/null || { echo "python3 has no lzma module (pyenv build?) - use a python3 with lzma" >&2; exit 1; }
OUT=${OUT:-$HERE/talande_kassett_live.html}; case "$OUT" in /*) ;; *) OUT=$PWD/$OUT;; esac
cd "$W"
[ -d espeak-ng ] || git clone -q https://github.com/espeak-ng/espeak-ng.git
git -C espeak-ng fetch -q origin "$ESPEAK_REV" 2>/dev/null || true
git -C espeak-ng checkout -q "$ESPEAK_REV"
E=$W/espeak-ng
# 1. native build (the compiler for phoneme tables + dictionaries)
cmake -S "$E" -B "$E/build-native" -DCMAKE_BUILD_TYPE=Release -DUSE_MBROLA=OFF -DUSE_LIBSONIC=OFF -DUSE_LIBPCAUDIO=OFF -DUSE_ASYNC=OFF >/dev/null
cmake --build "$E/build-native" -j8 >/dev/null
B=$E/build-native/src/espeak-ng
# 2. Swedish-only data: phoneme tables base + base1 + sv (599 KB -> 182 KB phondata), sv_dict recompiled against them
R=$W/svmin; rm -rf "$R"; mkdir -p "$R/espeak-ng-data" "$R/dict"
cp -r "$E/build-native/phsource" "$R/phsource"
cp -r "$E/build-native/espeak-ng-data/lang" "$E/build-native/espeak-ng-data/voices" "$R/espeak-ng-data/"
python3 - "$R/phsource/phonemes" <<'PY'
import sys; p=sys.argv[1]; L=open(p).read().split('\n')
i=next(k for k,l in enumerate(L) if l.startswith('phonemetable consonants'))
j=next(k for k,l in enumerate(L) if l.startswith('phonemetable sv '))
open(p,'w').write('\n'.join(L[:i]+L[j:j+2])+'\n')
PY
(cd "$R/phsource" && ESPEAK_DATA_PATH=$R "$B" --compile-intonations >/dev/null && ESPEAK_DATA_PATH=$R "$B" --compile-phonemes >/dev/null)
cp "$E"/dictsource/sv_* "$R/dict/"; (cd "$R/dict" && ESPEAK_DATA_PATH=$R "$B" --compile=sv >/dev/null)
D=$W/data/espeak-ng-data; rm -rf "$W/data"; mkdir -p "$D/lang/gmq" "$D/voices"
cp "$R"/espeak-ng-data/{phondata,phonindex,phontab,intonations,sv_dict} "$D/"; cp "$R/espeak-ng-data/lang/gmq/sv" "$D/lang/gmq/"
cp -r "$R/espeak-ng-data/voices/!v" "$D/voices/"
# 3. WASM library + link (data embedded, single file)
emcmake cmake -S "$E" -B "$E/build-wasm" -DCMAKE_BUILD_TYPE=MinSizeRel -DUSE_MBROLA=OFF -DUSE_LIBSONIC=OFF -DUSE_LIBPCAUDIO=OFF -DUSE_ASYNC=OFF -DUSE_KLATT=ON -DUSE_SPEECHPLAYER=OFF -DCOMPILE_INTONATIONS=OFF >/dev/null
cmake --build "$E/build-wasm" -j8 --target espeak-ng >/dev/null
emcc -Oz -flto "$HERE/espeak_wrapper.c" -I"$E/src/include" "$E/build-wasm/src/libespeak-ng/libespeak-ng.a" "$E/build-wasm/src/ucd-tools/libucd.a" \
  -o espeak_sv.js -sMODULARIZE=1 -sEXPORT_NAME=espeakng -sENVIRONMENT=web,worker,node -sALLOW_MEMORY_GROWTH=1 \
  -sEXPORTED_FUNCTIONS=_malloc,_free -sEXPORTED_RUNTIME_METHODS=HEAPU8,HEAP16 -sSINGLE_FILE=1 --embed-file data/espeak-ng-data@/espeak-ng-data
# 4. smoke test: the engine speaks Swedish with the default voice
node - <<'JS'
const m = require(process.cwd() + '/espeak_sv.js');
m().then(M => {
  const sr = M._espeak_init();
  const c = s => { const b = new TextEncoder().encode(s + "\0"); const p = M._malloc(b.length); M.HEAPU8.set(b, p); return p; };
  if (M._espeak_set_voice(c("sv+m1")) !== 0) throw new Error("voice sv+m1 missing");
  const n = M._espeak_synth_text(c("Det här är en kassett som kan tala."));
  const pcm = new Int16Array(M.HEAP16.buffer, M._espeak_get_pcm_buf(), n);
  const peak = pcm.reduce((a, v) => Math.max(a, Math.abs(v)), 0);
  if (sr !== 22050 || n < 10000 || peak < 5000) throw new Error(`bad synth: sr=${sr} n=${n} peak=${peak}`);
  console.log(`smoke ok: ${n} samples, peak ${peak}`);
});
JS
# 5. assemble: text + engine + player
python3 - "$HERE" "$BUDGET_XZ" "$TEXT" "$OUT" <<'PY'
import base64, lzma, sys, json, pathlib
here=pathlib.Path(sys.argv[1]); root=here.parents[2]
sys.path.insert(0, str(root/'src')); from fm1.loader import load_voice
t=(here/'player_live_template.html').read_text()
syx=base64.b64encode(bytes(load_voice(str(root/'src/fm1/voices/sine_vel.json')).to_sysex(1))).decode()
import html
for k,v in {'__VOICE__':'sv+m1','__RATE__':'120','__PITCH__':'35','__GAP__':'3','__NOTES__':'16','__SYX_B64__':syx}.items(): t=t.replace(k,v)
t=t.replace('__ESPEAK_JS__', pathlib.Path('espeak_sv.js').read_text())
xz = lambda s: len(lzma.compress(s.encode(), preset=9|lzma.PRESET_EXTREME))
engine = xz(t.replace('__TEXT__', ''))
text = pathlib.Path(sys.argv[3]).read_text(encoding='utf-8')
assert '</script' not in text.lower(), 'text must not contain </script'
t = t.replace('__TEXT__', text)
pathlib.Path(sys.argv[4]).write_text(t, encoding='utf-8')
print(f'{sys.argv[4]}: {len(t.encode())} B raw, {xz(t)} B xz; engine+player {engine} B xz (budget {sys.argv[2]})')
if engine > int(sys.argv[2]): sys.exit(f'OVER BUDGET: engine+player {engine} > {sys.argv[2]} B xz')
PY
