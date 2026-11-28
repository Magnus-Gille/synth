#!/usr/bin/env bash
# Build the Swedish-only eSpeak-ng WASM engine + the live "talking cassette" player.
# Needs: git, cmake, a C compiler, emsdk (emcc on PATH), python3.
# Result: talande_kassett_live.html (text + engine + player, one file, no network).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); W=${WORK:-$HERE/_work}; mkdir -p "$W"; cd "$W"
[ -d espeak-ng ] || git clone -q https://github.com/espeak-ng/espeak-ng.git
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
# 4. assemble: text + engine + player
python3 - "$HERE" <<'PY'
import base64, lzma, sys, json, pathlib
here=pathlib.Path(sys.argv[1]); root=here.parents[2]
sys.path.insert(0, str(root/'src')); from fm1.loader import load_voice
t=(here/'player_live_template.html').read_text()
syx=base64.b64encode(bytes(load_voice(str(root/'src/fm1/voices/sine_vel.json')).to_sysex(1))).decode()
for k,v in {'__VOICE__':'sv+m1','__RATE__':'120','__PITCH__':'35','__GAP__':'3','__TEXT__':(here.parent/'text.txt').read_text(),'__SYX_B64__':syx}.items(): t=t.replace(k,v)
t=t.replace('__ESPEAK_JS__', pathlib.Path('espeak_sv.js').read_text())
(here/'talande_kassett_live.html').write_text(t)
print('talande_kassett_live.html', len(t.encode()), 'B raw,', len(lzma.compress(t.encode(), preset=9|lzma.PRESET_EXTREME)), 'B xz')
PY
