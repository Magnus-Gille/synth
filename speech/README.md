# Speech from the FM-1 (experiment)

Goal: intelligible Swedish from the synth alone, using **sine-wave speech**
(Remez/Rubin, Haskins Laboratories): three or four pure tones that follow the
speech formants.

Pipeline: `say -v Alva` (macOS Swedish voice) → formant tracks (Praat, via
parselmouth) → MIDI on channels 1–3 at 100 frames/s → FM-1 → recorded back over
the synth's USB audio input → scored with a local Swedish Whisper (KB-Whisper).

Measured on FM1 Open V14 (USB audio, 2026-11-28):

| control | result |
|---|---|
| pitch bend | ±2.00 semitones, linear; RPN 0 (bend range) ignored |
| CC11 | linear gain, 0 = silence |
| CC7 | 0 ≈ −10 dB, not silence |

Because the bend range is only ±2 semitones, each formant track retriggers a new
note when it moves further and fine-tunes with bend.

Status: first run plays and records, but Whisper cannot transcribe it yet.
