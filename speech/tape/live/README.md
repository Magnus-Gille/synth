# Talking cassette: text + Swedish TTS → speaking piano (FM-1 / sine bank)

The tape carries **only the text and a speech engine**. At playback, the engine turns each sentence into
speech, and the speech is turned into "speaking piano" frames (as in `fm1 speak`): each frame's strongest
semitone bins become sine notes. The notes are played either by a sine bank in the browser or on the FM-1
over Web MIDI. Nothing is pre-rendered.

```
TEXT=book.txt OUT=book.html ./build.sh      # -> one self-contained HTML (no network), ~312 KB xz + text
```

Needs git, cmake, a C compiler, emsdk **7.0.1** (`emcc` on PATH), node, and a python3 with `lzma`.
Output is reproducible: a clean build with emcc 7.0.1 gives a file byte-identical to the committed
`talande_kassett_live.html`. Other emcc versions produce a working file whose JS glue differs, and the
script warns about this.

## What's inside

| part | size (xz) | notes |
|---|---|---|
| eSpeak-ng WASM, Swedish only | ~300 KB | pinned rev `ee9fa7c`; phoneme tables trimmed to base/base1/sv (phondata 599 → 182 KB), `sv_dict` recompiled against them; output byte-identical to the full build |
| player (`player_live_template.html`) | ~10 KB | JS port of `fm1.speak.analyse` (matches Python on 87/87 frames), sine bank, Web MIDI, sentence highlight, piano roll |
| text | ~0.3 B/char | in a `<script type="text/plain">` block |

`build.sh` fails if engine + player exceed `BUDGET_XZ` (default 330 000 B). It also runs a node
smoke test that checks the `sv+m1` voice produces non-silent 22 050 Hz audio. At 4910 bps,
~312 KB is about 8.5 minutes of tape.

## Voice

Defaults are `sv+m1`, rate 120, pitch 35 and word gap 3 (`espeak-ng -v sv+m1 -s 120 -p 35 -g 3`),
analysed with 20 ms frames and 16 notes. All of them can be changed in the player.

KB-Whisper large (q5_0) word error rate on `../text.txt` (68 words), sine bank:

| eSpeak args | raw | speaking piano (20 ms, 16 notes) |
|---|---|---|
| `-v sv -s 150` (eSpeak default) | 0 % | 32.4 % |
| `-v sv+m1 -s 120 -p 50` | 4.4 % | 27.9 % |
| **`-v sv+m1 -s 120 -p 35 -g 3`** | 0 % | **7.4 %** |

Word gap (`-g 3`) is the knob that matters most, and klatt variants are worse. The full sweep (61
configs) is in `../listen/espeak/espeak_sweep.csv`, and listening samples are next to it. These are
single Whisper passes, so differences under ~10 points are noise.

## Modes (CASS-35)

- **övertoner** (default): on voiced frames, F0 is tracked (autocorrelation) and notes are placed on its
  harmonics, with ONE pitch bend per frame (FM-1 bend range ±2 st; the bend is the fractional part of F0
  in semitones). Unvoiced frames fall back to the piano bins. The JS port matches `../voicelab.py` on
  83/83 voiced frames. KB-Whisper WER in the voice lab: piano 19.1 % → harmonics **7.4 %** (+ a quiet noise
  voice 5.9 %, not in the player yet).
- **talande piano**: the original `fm1 speak` scheme.

## FM-1

"Läs upp på FM-1" sends `src/fm1/voices/sine_vel.json` as a DX7 SysEx to channel 1, sets CC11=127,
and retriggers every note every frame, the same scheme as `fm1 speak`. With 16 notes at 20 ms that is
~1250 MIDI events per second. Run it in Chrome/Edge (Web MIDI with SysEx permission).

## Licence

eSpeak-ng is GPL-3.0-or-later, so its source must ship alongside the tape (same pattern as the cassette-ai
Great Library reader). The rest of this repo is GPL-3.0-only.
