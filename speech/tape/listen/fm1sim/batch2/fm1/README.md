# CASS-35 round 2 — FM-1 device vs fm1sim (batch2)

Recorded 2026-11-29 on the real FM-1 (FM1 Community fw, USB-Audio 48 kHz mono, sounddevice), with sine_vel SysEx on ch1.
The wavs were converted to m4a (AAC 128k). `wer.json` = device and `sim_wer.json` = the fm1sim references in `..`, both scored with `wer_dir.py` (kb-large-q5_0, sv).
`fm1play.json` (late_sends) is missing: the first run crashed when writing JSON (float32, now fixed), and the rerun was stopped because USB-Audio disappeared.

| file | WER device | WER sim | RMS dev/sim dBFS | centroid dev/sim Hz |
|---|---|---|---|---|
| piano8 | 36.8 | 36.8 | -40.2 / -23.4 | 711 / 715 |
| harm8 | 27.9 | 19.1 | -41.2 / -24.1 | 686 / 688 |
| piano16x2 | 52.9 | 36.8 | -39.0 / -24.5 | 758 / 802 |

piano8 and harm8: band shares (0–8 kHz, 6 bands) match within 0.6 dB. piano16x2 differs because ch2 does not take the SysEx (it plays a DX7 non-sine voice).

Bend diagnostic (`fm1_bend_diag.m4a`, C4/G4/C5): fitting a simulated delay+1-pole lag model gives tau ≈ 0–2 ms (effectively immediate) and the 20 ms toggles reach the full +0.5 st. The 0.25 st steps measure +0.25 ±0.01 st up to +1.75 (range ±2 st). There is a constant offset of about +7–9 cent.
