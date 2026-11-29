# Talking cassette

The goal is a cassette that holds a text plus the engine to speak it, played back on the FM-1 or in a
browser sine bank.

- **`live/`** is the shipping path: Swedish-only eSpeak-ng (WASM) plus live speaking-piano analysis plus a
  player in one HTML file of ~312 KB xz. See [live/README.md](live/README.md).
- `tpiano.py` is the offline research tool. It runs text → TTS (`--source espeak|say`, `--espeak-args`) →
  speaking-piano frames → sine-bank WAV + `.mid`, with KB/min stats. It was used for the sweeps.
- `text.txt` is the reference text (68 words) for all word-error-rate (WER) measurements.
- `listen/` holds the sweep results (CSV) and listening samples (m4a).

What we learned along the way (2026-11-28):
- 8 notes per frame is too few. With macOS Alva as the source, 8 → 12 → 16 notes takes WER 34–56 % → 7–12 % → 1.5 %.
- Pre-rendered frames cost ~14–29 KB per minute of speech. We dropped that approach: the tape carries text plus engine instead.
- The FM-1 and the sine bank give the same intelligibility (59–72 % vs 63 % in the first 8-note test),
  so the sine bank is a valid proxy.
