# Speech from the FM-1

`fm1 speak` makes the FM-1 say words using the **speaking piano** method (Peter Ablinger):
a speech signal is analysed every `hop` seconds, and the N strongest semitone bins are
played as notes of a pure-sine voice on ONE polyphonic track; loudness comes from note velocity.

Pipeline: `say -v Alva` (macOS Swedish voice) -> 16 kHz mono WAV -> 50 ms Hann window every
30 ms -> energy per semitone bin (notes 36..108) -> top 8 bins within 40 dB of the global
maximum -> note-on (velocity from the measured curve) each frame -> `src/fm1/voices/sine_vel.json`
on channel 1.

Result (FM1 Open V14, identity `FM-1_8000014`, recorded over USB audio and transcribed with KB-Whisper): the input
"Jag tror att jag använder synten på fel sätt" came back as
"Jag tror att jag använder styrmedel på fel sätt." Best settings: hop 0.03 s, 8 notes,
threshold 0 (retrigger every held note every frame). Takes vary: other runs of `fm1 speak`
came back as "och till att få använda styrmedel på fel sätt." Listen:
[samples/fel-satt-fm1.m4a](samples/fel-satt-fm1.m4a) (recorded straight from the synth).

```
uv sync --extra speech
uv run fm1 speak "Hej, jag är en synt" -n      # dry run, no MIDI
uv run fm1 speak "Hej, jag är en synt"
uv run fm1 speak --wav speech.wav --notes 8 --hop 0.03
```

Code: `src/fm1/speak.py`. `speech/sws.py` is the earlier formant (sine-wave speech) experiment.

## What we learned

Earlier attempt: sine-wave speech (Remez/Rubin), three or four tones following the formants
(Praat tracks via parselmouth, 100 frames/s on channels 1-3). Whisper could not transcribe it.
Hardware measurements along the way (FM1 Open, USB audio):

- Pitch bend is +/-2.00 semitones, linear; RPN 0 (bend range) is ignored.
- CC11 is a linear gain, 0 = silence. Send CC11=127 before playing. CC7 only goes to about -10 dB, not silence.
- In the default project only tracks 1-4 have the FM engine, with unequal levels, so use one
  channel polyphonically rather than spreading partials over channels.
- Velocity to level on the sine voice (operator velocity sensitivity 7), dB relative to velocity 127:

  | velocity | 16 | 32 | 48 | 64 | 80 | 96 | 112 | 127 |
  |---|---|---|---|---|---|---|---|---|
  | dB | -38.8 | -28.6 | -21.5 | -15.8 | -10.9 | -6.8 | -3.0 | 0 |

  `fm1 speak` maps amplitude (dB) to velocity by interpolating this table.
