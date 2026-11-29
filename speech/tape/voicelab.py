"""CASS-35 voice lab: better FM-1 speech than the plain speaking piano?

Renders the same text (eSpeak-ng sv, best args) through several playback schemes that the FM-1
can realise over MIDI, as WAVs for KB-Whisper scoring:

  base     speaking piano: 16 strongest semitone bins (36..108) per 20 ms frame (current player)
  noise    base + a noise voice for the band the piano cannot reach (> ~4.2 kHz: s, sj, f, t)
  harm     voiced frames: F0 tracked, notes on harmonics k*F0 with ONE pitch-bend per frame
           (channel bend = fractional part of F0 in semitones, +-2 st range), strongest 16 harmonics;
           unvoiced frames fall back to the piano bins
  harm+noise  both

The renderer is an idealised sine bank (what the FM-1 sine voice does), plus band-limited noise
for the noise voice (on the FM-1: an operator with max feedback, note number sets its colour).

  python3 voicelab.py text.txt outdir [--espeak-args "-v sv+m1 -s 120 -p 35 -g 3"]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
import wave

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "src"))
from fm1.speak import analyse, read_wav  # noqa: E402

SR = 22050
HOP = 0.02
NOTES = 16
LO, HI = 36, 108


def espeak(text: str, args: list[str]) -> np.ndarray:
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        subprocess.run(["espeak-ng", *args, "-w", f.name, text], check=True)
        x, sr = read_wav(f.name)
    assert sr == SR, sr
    return x


# ---------------------------------------------------------------- analysis helpers
def frames_of(x: np.ndarray, win: int, hop: int) -> np.ndarray:
    n = max(0, (len(x) - win) // hop)
    idx = np.arange(n)[:, None] * hop + np.arange(win)[None, :]
    return x[idx]


def f0_track(x: np.ndarray, hop_s=HOP, fmin=70, fmax=300) -> tuple[np.ndarray, np.ndarray]:
    """Autocorrelation F0 per frame (40 ms window). Returns (f0 Hz or 0, voicing strength 0..1)."""
    win, hop = int(0.04 * SR), int(hop_s * SR)
    w = np.hanning(win)
    F = frames_of(x, win, hop) * w
    wac = np.correlate(w, w, "full")[win - 1:]; wac /= wac[0]   # window bias, removed below
    f0 = np.zeros(len(F)); vs = np.zeros(len(F))
    lo, hi = int(SR / fmax), int(SR / fmin)
    for i, fr in enumerate(F):
        e = fr @ fr
        if e < 1e-6:
            continue
        ac = np.correlate(fr, fr, "full")[win - 1:]
        ac = ac / ac[0] / np.maximum(wac, 1e-3)
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.6:
            # parabolic refinement
            a, b, c = ac[k - 1], ac[k], ac[k + 1]
            d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
            f0[i] = SR / (k + d); vs[i] = ac[k]
    # remove octave jumps / isolated voiced frames
    for i in range(1, len(f0) - 1):
        if f0[i] and not f0[i - 1] and not f0[i + 1]:
            f0[i] = 0
    return f0, vs


def stft_mag(x: np.ndarray, hop_s=HOP, nfft=4096):
    win, hop = int(0.05 * SR), int(hop_s * SR)
    F = frames_of(x, win, hop) * np.hanning(win)
    return np.abs(np.fft.rfft(F, nfft, axis=1)), np.fft.rfftfreq(nfft, 1 / SR)


# ---------------------------------------------------------------- schemes -> event lists
# each frame: list of (freq_hz, amp)  + noise amp (0..1, band 4-9 kHz)

def scheme_base(x):
    fr = analyse(x, SR, hop=HOP, notes=NOTES)
    return [[(440 * 2 ** ((n - 69) / 12), a) for n, a in f] for f in fr]


def scheme_harm(x):
    base = scheme_base(x)
    f0, _ = f0_track(x)
    S, f = stft_mag(x)
    n = min(len(base), len(f0), len(S))
    top = S.max() + 1e-12
    out = []
    for i in range(n):
        if f0[i] <= 0:
            out.append(base[i]); continue
        s0 = 69 + 12 * np.log2(f0[i] / 440)
        bend = s0 - np.round(s0)                    # one channel bend per frame (|bend| <= 0.5 st)
        harms = []
        for k in range(1, int(4186 / f0[i]) + 1):
            hk = k * f0[i]
            note = np.round(s0 + 12 * np.log2(k))  # note on the grid, then shifted by the bend
            if not (LO <= note <= HI):
                continue
            fq = 440 * 2 ** ((note + bend - 69) / 12)
            b = int(round(hk / f[1]))
            a = S[i, max(0, b - 2):b + 3].max() / top
            harms.append((fq, a))
        harms.sort(key=lambda t: -t[1])
        seen = set(); harms = [h for h in harms if not (h[0] in seen or seen.add(h[0]))]  # one note per key
        keep = [(fq, a) for fq, a in harms[:NOTES] if 20 * np.log10(a + 1e-12) > -40]
        out.append(keep)
    return out


def noise_env(x):
    S, f = stft_mag(x)
    band = (f >= 4200) & (f <= 9000)
    low = (f >= 100) & (f < 4200)
    eb = np.sqrt((S[:, band] ** 2).sum(1)); el = np.sqrt((S[:, low] ** 2).sum(1))
    env = eb / (eb.max() + 1e-12)
    env[20 * np.log10(env + 1e-12) < -35] = 0
    return env, eb / (el + 1e-12)


# ---------------------------------------------------------------- renderer
def render(frames, noise=None, noise_gain=0.5):
    hop = int(HOP * SR); n = len(frames) * hop
    y = np.zeros(n + 2 * hop)
    t = np.arange(hop + hop) / SR
    phase = {}
    for i, fr in enumerate(frames):
        seg = np.zeros(2 * hop)
        ramp = np.concatenate([np.linspace(0, 1, hop), np.linspace(1, 0, hop)])  # 50% overlap-add
        for fq, a in fr:
            key = round(fq, 1); ph = phase.get(key, 0.0)
            seg += a * np.sin(2 * np.pi * fq * t + ph)
            phase[key] = ph + 2 * np.pi * fq * hop / SR
        y[i * hop:i * hop + 2 * hop] += seg * ramp
    if noise is not None:
        from scipy.signal import butter, sosfilt
        rng = np.random.default_rng(0)
        w = sosfilt(butter(4, [4200, 9000], "bandpass", fs=SR, output="sos"), rng.standard_normal(len(y)))
        w /= np.abs(w).max()
        env = np.interp(np.arange(len(y)) / hop, np.arange(len(noise)), noise)
        y += noise_gain * env * w * np.abs(y).max()
    return y / (np.abs(y).max() + 1e-9) * 0.8


def write(path, y):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text"); ap.add_argument("outdir")
    ap.add_argument("--espeak-args", default="-v sv+m1 -s 120 -p 35 -g 3")
    ap.add_argument("--noise-gain", type=float, default=0.5)
    a = ap.parse_args()
    out = pathlib.Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    text = pathlib.Path(a.text).read_text().replace("\n", " ")
    sents = [s.strip() + ("" if s.strip().endswith((".", "!", "?")) else ".") for s in text.split(". ") if s.strip()]
    parts = {k: [] for k in ("raw", "base", "noise", "harm", "harm_noise")}
    stats = {"voiced_frames": 0, "frames": 0}
    for s in sents:
        x = espeak(s, a.espeak_args.split())
        b = scheme_base(x); h = scheme_harm(x); env, _ = noise_env(x)
        m = min(len(b), len(h), len(env))
        b, h, env = b[:m], h[:m], env[:m]
        f0, _ = f0_track(x); stats["voiced_frames"] += int((f0[:m] > 0).sum()); stats["frames"] += m
        gap = np.zeros(int(0.15 * SR))
        parts["raw"] += [x / (np.abs(x).max() + 1e-9) * 0.8, gap]
        parts["base"] += [render(b), gap]
        parts["noise"] += [render(b, env, a.noise_gain), gap]
        parts["harm"] += [render(h), gap]
        parts["harm_noise"] += [render(h, env, a.noise_gain), gap]
    for k, v in parts.items():
        write(out / f"lab_{k}.wav", np.concatenate(v))
    (out / "lab_stats.json").write_text(json.dumps({**stats, "espeak_args": a.espeak_args,
                                                     "noise_gain": a.noise_gain}, indent=1))
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
