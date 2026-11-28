# synth — fm1

Describe a sound, get a DX7 patch on the M-VAVE FM-1.

```
uv run fm1 say "varm elpiano med lite glasklocka i attacken" --play
```

A local LLM turns the description into a DX7 voice, `fm1` validates it, saves it
to `patches/` as JSON + `.syx`, and pushes it to the synth as a standard DX7
single-voice SysEx dump. No custom firmware needed.

## Requirements

- A firmware that imports a DX7 single-voice dump (`F0 43 0n 00 01 1B …`, 163 bytes):
  - **Stock M-VAVE V15: verified working** (2026-11-28, on a unit that reports
    identity `FM-1_015`). The synth plays sent voices on channel 1 with no reflash.
  - **FM1 Open** (V14+, `m-vave/fm1_open`): its `app/transfer.c` imports the dump
    into every track whose input channel is *n* (default: channel 1 → track 1).
    Flash it from the official workbench (https://open.m-vave.com/fm1-workbench);
    back up first.
  - Stock V16 is untested.

  To check which firmware a unit runs, send the identity query used by Felucca's
  `fm1_install.py --info`, `F0 00 32 45 00 00 00 40 7F F7`. The reply is 7-bit
  packed; once unpacked, bytes 6–32 hold an ASCII identity such as `FM-1_015`.
  Stock firmware does not answer the universal MIDI identity request.
- USB-C to the Mac (`fm1 ports` should show it).
- An OpenAI-compatible endpoint. Defaults to Ollama:

| env | default |
|---|---|
| `FM1_LLM_BASE_URL` | `http://localhost:11434/v1` |
| `FM1_LLM_MODEL` | `qwen3:8b` |
| `FM1_LLM_API_KEY` | – (set if your endpoint needs a key) |

## Commands

```
fm1 ports                         list MIDI outputs
fm1 factory [N|name]              list / dump the 128 factory voices as JSON
fm1 say "<text>" [--play] [-c 2]  text → patch → synth  ('-' reads stdin)
fm1 say "<text>" --show-prompt    see exactly what the model gets
fm1 send patch.json|.syx|N        send a patch or factory voice
fm1 mutate patch.json [-a 0.3]    variation (modulators mostly; carrier levels kept)
fm1 bank out.syx p1.json p2.json  bundle ≤32 patches into a DX7 bank
fm1 play song.json [--loop N] [-n] play a multi-track song (see Songs)
fm1 speak "text" [--notes 8] [-n]  make the synth speak (see Speech)
```

Use `-n/--dry-run` anywhere to build without sending.

Sagascript into the synth: `sagascript … | uv run fm1 say - --play`.

## Songs

`fm1 play song.json` sends each track's voice, then plays all tracks in time.
MIDI channels 1–7 drive FM-1 tracks 1–7, channel 10 drives track 8. Under FM1 Open
the port is named "FM1 Community" (the default `--port` match "FM" finds it).
Options: `--port`, `--bpm N`, `--loop N`, `--no-voices`, `-n/--dry-run`.

```json
{ "title": "Demo", "bpm": 120, "steps_per_beat": 4, "loop": 1,
  "tracks": [ { "name": "bass", "channel": 2, "voice": 36, "velocity": 100,
                "notes": [ [0, "E2", 2], [2, ["E3","G3","B3"], 4, 90] ] } ] }
```

Notes are `[step, pitch, length_in_steps, (velocity)]`; pitch is a MIDI number, a name
(C4 = 60, `#`/`b`, C-1 = 0) or a list for a chord. `voice` is a factory number/name or a
.json/.syx path relative to the song file. Length is rounded up to a whole bar unless
`length_steps` is given. See `songs/`.

## Speech

`fm1 speak "Jag tror att jag använder synten på fel sätt"` makes the FM-1 talk with the
"speaking piano" method (Peter Ablinger): the text is rendered by macOS `say` (voice Alva),
and every 30 ms the 8 strongest semitone bins of the spectrum are played as notes of a
pure-sine voice on one polyphonic track, with amplitude carried by note velocity.
Text needs macOS `say`; elsewhere use `--wav FILE`. Needs numpy: `uv sync --extra speech`
(or `pip install 'fm1[speech]'`). Options: `--wav`, `--tts-voice`, `--rate`, `--notes`, `--hop`,
`--threshold`, `-c/--channel`, `--port`, `--no-voice`, `--save-wav`, `-n/--dry-run`.
Details and findings: [speech/README.md](speech/README.md).

## JSON patch format

Operators are listed OP1→OP6. Values are DX7-native (0–99 etc.); detune is
−7..+7, transpose in semitones. Out-of-range values are clamped with a warning.
See `fm1 factory 1` for a full example.

## Tests

```
uv run pytest
FM1_OPEN_DIR=~/path/to/fm1_open uv run pytest   # + parity against the firmware's C code
```

The parity test compiles `groove_fm_unpack`/`groove_fm_pack` straight from
`fm1_open/app/fm_library.c` and checks all 128 factory voices byte for byte.

See [docs/PLAN.md](docs/PLAN.md) for what's next.

## License

GPL-3.0-only (see [LICENSE](LICENSE)); parts are derived from
[m-vave/fm1_open](https://github.com/m-vave/fm1_open) (GPL-3.0). The bundled factory
bank is Apache-2.0; see [NOTICE](NOTICE).
