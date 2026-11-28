"""Sine-wave speech on the FM-1 (experiment).

wav -> formant tracks (Praat via parselmouth) -> MIDI on channels 1..3:
note + pitch bend (FM1 Open bends +-2 semitones, RPN 0 is ignored) + CC11 for
amplitude (CC11 reaches silence, CC7 only ~-10 dB). The synth's own USB audio
input is recorded alongside.

  uv run --with praat-parselmouth --with numpy --with scipy python speech/sws.py in.wav out.wav

Load speech/voices/sine.json on channels 1-3 first (fm1 send ... -c N).
"""
import sys, time, subprocess, numpy as np, parselmouth, mido
wav, out_wav = sys.argv[1], sys.argv[2]
NF, DT = 3, 0.01
snd = parselmouth.Sound(wav)
fm = snd.to_formant_burg(time_step=DT, max_number_of_formants=5, maximum_formant=5500)
spec = snd.to_spectrogram(window_length=0.025, time_step=DT)
inten = snd.to_intensity(time_step=DT)
T = np.arange(0.02, snd.duration - 0.02, DT)
F = np.array([[fm.get_value_at_time(i + 1, t) or np.nan for i in range(NF)] for t in T])
# fill gaps, smooth (~5-frame median then moving average)
for i in range(NF):
    c = F[:, i]; ok = ~np.isnan(c)
    F[:, i] = np.interp(np.arange(len(c)), np.flatnonzero(ok), c[ok])
from scipy.ndimage import median_filter, uniform_filter1d
F = uniform_filter1d(median_filter(F, size=(5, 1)), 3, axis=0)
# amplitude: spectrogram power near each formant (+-1 bin band), gated by intensity
A = np.zeros_like(F)
for k, t in enumerate(T):
    for i in range(NF):
        A[k, i] = spec.get_power_at(t, F[k, i])
A = np.sqrt(np.nan_to_num(A).clip(0))
I = np.nan_to_num(np.array([inten.get_value(t) or 0 for t in T], dtype=float))
A[I < I.max() - 35] = 0
A = uniform_filter1d(A, 3, axis=0)
A = A / A.max(axis=0, keepdims=True).clip(1e-12)
A = np.nan_to_num(A.clip(0) ** 0.6)
S_ = 69 + 12 * np.log2(F / 440)    # MIDI float
print(f"{len(T)} frames, F ranges:", [(int(F[:, i].min()), int(F[:, i].max())) for i in range(NF)])

rec = subprocess.Popen(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","avfoundation","-i",":0",
                        "-t", f"{snd.duration + 2.5:.2f}", out_wav])
time.sleep(1.0)
o = mido.open_output("FM1 Community")
cur = [None] * NF
for ch in range(NF):
    o.send(mido.Message("control_change", control=11, value=0, channel=ch))
t0 = time.perf_counter(); nmsg = 0
for k in range(len(T)):
    while time.perf_counter() < t0 + k * DT: pass
    for ch in range(NF):
        s = S_[k, ch]
        if cur[ch] is None or abs(s - cur[ch]) > 1.8:
            new = int(round(s))
            bend = int(np.clip((s - new) / 2 * 8192, -8192, 8191))
            o.send(mido.Message("pitchwheel", pitch=bend, channel=ch))
            o.send(mido.Message("note_on", note=new, velocity=127, channel=ch))
            if cur[ch] is not None and cur[ch] != new:
                o.send(mido.Message("note_off", note=cur[ch], channel=ch))
            cur[ch] = new; nmsg += 3
        bend = int(np.clip((s - cur[ch]) / 2 * 8192, -8192, 8191))
        o.send(mido.Message("pitchwheel", pitch=bend, channel=ch))
        o.send(mido.Message("control_change", control=11, value=int(127 * A[k, ch]), channel=ch))
        nmsg += 2
for ch in range(NF):
    o.send(mido.Message("control_change", control=123, value=0, channel=ch))
    o.send(mido.Message("control_change", control=11, value=127, channel=ch))
    o.send(mido.Message("pitchwheel", pitch=0, channel=ch))
print(f"sent {nmsg} msgs in {time.perf_counter()-t0:.2f}s")
rec.wait()
