"""CASS-35 FM-1 lab: render speaking-piano schemes through the REAL FM-1 DX7 engine, offline.

The engine is the DX7 voice code from m-vave/fm1_open (web/synth/*.c, the same C the device and its
browser simulator run), compiled natively by `fm1sim_build.sh` into a tiny renderer (`_work/fm1sim`).
It reproduces the device's voice allocation (8 voices per track, release tails first, then the oldest
held key), envelopes, key sync and pitch bend, so schemes can be compared without the hardware.
Multi-track schemes use one engine instance per MIDI channel (FM1 Open: input channels 1-7 = tracks 1-7).

  python3 fm1lab.py text.txt outdir --schemes piano8,harm8,harmx4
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
from scipy.signal import resample_poly

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
sys.path.insert(0, str(HERE))
from fm1.speak import analyse, velocity  # noqa: E402
from voicelab import espeak, f0_track, stft_mag, noise_env, SR  # noqa: E402

SIM = HERE / "_work" / "fm1sim"
SYX = HERE.parents[1] / "src" / "fm1" / "voices"  # sine_vel.json -> syx via fm1.dx7
FS = 44100
LO, HI = 36, 108


def sine_vced() -> bytes:
    import json as _j
    from fm1.dx7 import Voice
    v = Voice.from_dict(_j.loads((SYX / "sine_vel.json").read_text()))
    return bytes(v.to_sysex(1))[6:161]


# ------------------------------------------------------------------ frame schemes
# A frame is a list of (channel, note, amp); bends: {channel: semitones} per frame.

def piano(x, hop, notes):
    fr = analyse(x, SR, hop=hop, notes=notes)
    return [([(0, n, a) for n, a in f], {}) for f in fr]


def harm(x, hop, notes, channels=1, per_ch=8, max_hz=4186, floor_db=-40):
    """Harmonics of F0. channels>1: each harmonic goes to the channel whose bend puts it closest to
    k*F0 (bends spread over the semitone), so every partial lands within ~50/channels cents of true."""
    base = analyse(x, SR, hop=hop, notes=notes)
    f0, _ = f0_track(x, hop_s=hop)
    S, f = stft_mag(x, hop_s=hop)
    n = min(len(base), len(f0), len(S))
    top = S.max() + 1e-12
    out = []
    for i in range(n):
        if f0[i] <= 0:
            out.append(([(0, nn, a) for nn, a in base[i][:per_ch * channels]], {}))
            continue
        s0 = 69 + 12 * np.log2(f0[i] / 440)
        offs = [(-0.5 + (c + 0.5) / channels) for c in range(channels)] if channels > 1 else [s0 - np.round(s0)]
        hs = []
        for k in range(1, int(max_hz / f0[i]) + 1):
            sk = s0 + 12 * np.log2(k)
            b = int(round(k * f0[i] / f[1]))
            a = S[i, max(0, b - 2):b + 3].max() / top
            if 20 * np.log10(a + 1e-12) <= floor_db:
                continue
            if channels > 1:
                c = int(np.argmin([abs(((sk - o) - np.round(sk - o))) for o in offs]))
                note = int(np.round(sk - offs[c]))
            else:
                c, note = 0, int(np.round(sk - offs[0]))  # legacy: round then shift by the one bend
            if LO <= note <= HI:
                hs.append((c, note, a))
        hs.sort(key=lambda t: -t[2])
        seen = set(); hs = [h for h in hs if not ((h[0], h[1]) in seen or seen.add((h[0], h[1])))]  # one note per key
        per_ch = notes if channels == 1 else per_ch
        used = {c: 0 for c in range(channels)}
        keep = []
        for c, note, a in hs:
            if used[c] < per_ch and len(keep) < notes:
                keep.append((c, note, a)); used[c] += 1
        out.append((keep, {c: offs[c] for c in range(channels)}))
    return out


# ------------------------------------------------------------------ MIDI scheduling (as the player)
def events(frames, hop, order="strong_first", hold_db=0.0, reverse_on=False):
    """-> [(sample, channel, b0, b1, b2)]. Per frame: offs, bend (if changed), ons."""
    ev = []
    sounding: dict[tuple[int, int], float] = {}
    bend = {}
    for k, (fr, bends) in enumerate(frames):
        t = int(round(k * hop * FS))
        want = {(c, n): a for c, n, a in fr}
        for key in list(sounding):
            keep = hold_db > 0 and key in want and abs(20 * np.log10(want[key] + 1e-9) - sounding[key]) <= hold_db
            if not keep:
                ev.append((t, key[0], 0x80 | key[0], key[1], 0)); del sounding[key]
        for c in set(bends) | set(bend):
            v = bends.get(c, 0.0)
            if bend.get(c, 0.0) != v or c not in bend:
                pw = int(max(0, min(16383, round(8192 + v / 2 * 8192))))
                ev.append((t, c, 0xE0 | c, pw & 127, pw >> 7)); bend[c] = v
        items = list(fr)
        if reverse_on:
            items = items[::-1]   # weakest first: with oldest-stealing the strongest survive
        for c, n, a in items:
            if (c, n) in sounding:
                continue
            ev.append((t, c, 0x90 | c, n, velocity(a))); sounding[(c, n)] = 20 * np.log10(a + 1e-9)
    end = int(round(len(frames) * hop * FS))
    for c, n in sounding:
        ev.append((end, c, 0x80 | c, n, 0))
    return ev, end + FS // 5


def events_legato(frames, hop, hold_db=12.0, expr=True):
    """Legato: a note that stays in the frame keeps sounding (no retrigger, phase-continuous; the bend
    glides it), unless its level drifts more than hold_db from its note-on. With expr, the per-frame
    loudness rides on CC11 (track expression, per channel) and velocities are relative to the frame."""
    ev = []
    sounding: dict[tuple[int, int], float] = {}   # key -> dB re frame level at note-on
    bend, ex = {}, {}
    chans = sorted({c for fr, b in frames for c, _, _ in fr} | {c for _, b in frames for c in b})
    for k, (fr, bends) in enumerate(frames):
        t = int(round(k * hop * FS))
        lvl = max([a for _, _, a in fr], default=0.0)
        want = {(c, n): a for c, n, a in fr}
        rel = (lambda a: a / lvl) if (expr and lvl > 0) else (lambda a: a)
        for key in list(sounding):
            if key in want and abs(20 * np.log10(rel(want[key]) + 1e-9) - sounding[key]) <= hold_db:
                continue
            ev.append((t, key[0], 0x80 | key[0], key[1], 0)); del sounding[key]
        for c in chans:
            v = bends.get(c, bend.get(c, 0.0)) if not fr or c in bends else 0.0
            if c not in bend or bend[c] != v:
                pw = int(max(0, min(16383, round(8192 + v / 2 * 8192))))
                ev.append((t, c, 0xE0 | c, pw & 127, pw >> 7)); bend[c] = v
            if expr:
                e = int(np.clip(round(127 * lvl), 1, 127)) if lvl > 0 else ex.get(c, 127)
                if ex.get(c) != e:
                    ev.append((t, c, 0xB0 | c, 11, e)); ex[c] = e
        for c, n, a in fr:
            if (c, n) in sounding:
                continue
            ev.append((t, c, 0x90 | c, n, velocity(rel(a)))); sounding[(c, n)] = 20 * np.log10(rel(a) + 1e-9)
    end = int(round(len(frames) * hop * FS))
    for c, n in sounding:
        ev.append((end, c, 0x80 | c, n, 0))
    return ev, end + FS // 5


def noise_events(x, hop, ch, gain, n_frames):
    """PSG track in NOISE mode (one held note; loudness = CC11 per frame from the 4.2-9 kHz envelope)."""
    env, _ = noise_env(x)
    env = env[:n_frames]
    ev = [(0, ch, 0xB0 | ch, 11, 0), (0, ch, 0x90 | ch, 60, 127)]
    last = 0
    for k, e in enumerate(env):
        v = int(np.clip(round(127 * min(1.0, gain * e)), 0, 127))
        if v != last:
            ev.append((int(round(k * hop * FS)), ch, 0xB0 | ch, 11, v)); last = v
    ev.append((int(round(len(env) * hop * FS)), ch, 0x80 | ch, 60, 0))
    return ev


def render(ev, n_samples, n_tracks, vced: bytes, voices=8, types="DDDDDDDD"):
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d)
        (p / "v.bin").write_bytes(vced)
        inp = "".join(f"{t} {c} {b0} {b1} {b2}\n" for t, c, b0, b1, b2 in sorted(ev, key=lambda e: e[0]))
        subprocess.run([str(SIM), str(n_tracks), str(p / "v.bin"), str(p / "o.f32"), str(n_samples), str(voices), types, "1"],
                       input=inp.encode(), check=True)
        return np.fromfile(p / "o.f32", dtype="<f4").astype(float)


def write(path, y, sr):
    y = y / (np.abs(y).max() + 1e-9) * 0.8
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


# ------------------------------------------------------------------ objective proxy (cloud has no ASR)
def logmel(y, sr):
    from scipy.signal import stft
    y16 = resample_poly(y, 16000, sr)
    _, _, Z = stft(y16, 16000, nperseg=400, noverlap=240, nfft=512)
    P = np.abs(Z) ** 2
    fb = mel_fb(80, 512, 16000)
    return np.log10(fb @ P + 1e-8)


def mel_fb(n, nfft, sr):
    m = lambda f: 2595 * np.log10(1 + f / 700)
    im = lambda m_: 700 * (10 ** (m_ / 2595) - 1)
    pts = im(np.linspace(m(60), m(7600), n + 2))
    bins = np.fft.rfftfreq(nfft, 1 / sr)
    fb = np.zeros((n, len(bins)))
    for i in range(n):
        l, c, r = pts[i:i + 3]
        fb[i] = np.clip(np.minimum((bins - l) / (c - l), (r - bins) / (r - c)), 0, None)
    return fb


def proxy(ref, y, sr_ref, sr_y):
    """Mean per-frame Pearson correlation of log-mel spectra (speech-active frames), after best lag."""
    A, B = logmel(ref, sr_ref), logmel(y, sr_y)
    n = min(A.shape[1], B.shape[1])
    act = A[:, :n].max(0) > A.max() - 4
    best = -1
    for lag in range(0, 12):
        a, b = A[:, :n - lag], B[:, lag:n]
        m = act[:n - lag]
        a = a[:, m] - a[:, m].mean(0); b = b[:, m] - b[:, m].mean(0)
        r = (a * b).sum(0) / (np.sqrt((a * a).sum(0) * (b * b).sum(0)) + 1e-9)
        best = max(best, float(r.mean()))
    return best


SCHEMES = {
    "piano8": dict(kind="piano", notes=8),
    "piano16": dict(kind="piano", notes=16),
    "harm8": dict(kind="harm", notes=8),
    "harm16": dict(kind="harm", notes=16),
    "piano16x2": dict(kind="piano2", notes=16, channels=2),
    "harmx2": dict(kind="harm", notes=16, channels=2),
    "harmx4": dict(kind="harm", notes=32, channels=4),
    "harmx4_16": dict(kind="harm", notes=16, channels=4),
    "piano24x3": dict(kind="piano2", notes=24, channels=3),
    "piano32x4": dict(kind="piano2", notes=32, channels=4),
}


def frames_for(x, hop, s):
    if s["kind"] == "piano":
        return piano(x, hop, s["notes"])
    if s["kind"] == "piano2":
        fr = analyse(x, SR, hop=hop, notes=s["notes"])
        return [([(i % s["channels"], n, a) for i, (n, a) in enumerate(f)], {}) for f in fr]
    return harm(x, hop, s["notes"], channels=s.get("channels", 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text"); ap.add_argument("outdir")
    ap.add_argument("--schemes", default="piano8,harm8")
    ap.add_argument("--espeak-args", default="-v sv+m1 -s 120 -p 35 -g 3")
    ap.add_argument("--hop", type=float, default=0.02)
    ap.add_argument("--voices", type=int, default=8, help="voices per track (device: 8)")
    ap.add_argument("--reverse-on", action="store_true")
    ap.add_argument("--hold-db", type=float, default=0.0)
    ap.add_argument("--legato", type=float, default=0.0, help="legato hold window in dB (0 = retrigger as the player)")
    ap.add_argument("--no-expr", action="store_true")
    ap.add_argument("--tag", default="")
    ap.add_argument("--emit-midi", action="store_true", help="also write midi_<scheme>.json for fm1play.py (real FM-1)")
    ap.add_argument("--noise", type=float, default=0.0, help="add a PSG noise track at this gain (0 = off)")
    a = ap.parse_args()
    out = pathlib.Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    vced = sine_vced()
    text = pathlib.Path(a.text).read_text().replace("\n", " ")
    sents = [s.strip() + ("" if s.strip().endswith((".", "!", "?")) else ".") for s in text.split(". ") if s.strip()]
    xs = [espeak(s, a.espeak_args.split()) for s in sents]
    gap = np.zeros(int(0.15 * SR))
    raw = np.concatenate([np.concatenate([x, gap]) for x in xs])
    write(out / "raw.wav", raw, SR)
    res = {}
    for name in a.schemes.split(","):
        spec = dict(SCHEMES[name])
        parts = []
        midi, t0, chans = [], 0, set()
        for x in xs:
            fr = frames_for(x, a.hop, spec)
            nt = max([c for f, _ in fr for c, _, _ in f] + [0]) + 1
            if a.legato > 0:
                ev, ns = events_legato(fr, a.hop, hold_db=a.legato, expr=not a.no_expr)
            else:
                ev, ns = events(fr, a.hop, hold_db=a.hold_db, reverse_on=a.reverse_on)
            types = "D" * nt
            if a.noise > 0:
                # noise lives on MIDI channel 5 (track 5 set to PSG/NOISE on the panel)
                ev += noise_events(x, a.hop, 4, a.noise, len(fr)); types = (types + "DDDD")[:4] + "P"; nt = 5
            y = render(ev, ns, nt, vced, a.voices, types)
            midi += [[(t0 + t) / FS, b0, b1, b2] for t, c, b0, b1, b2 in sorted(ev, key=lambda e: e[0])]
            chans |= {(c, types[c]) for _, c, _, _, _ in ev}
            t0 += int(round(len(x) / SR * FS)) + int(0.15 * FS)
            y = y[:int(round((len(x)) / SR * FS))]
            y = np.pad(y, (0, int(round(len(x) / SR * FS)) - len(y)))
            parts += [y, np.zeros(int(0.15 * FS))]
        y = np.concatenate(parts)
        write(out / f"fm1sim_{name}{a.tag}.wav", y, FS)
        if a.emit_midi:
            (out / f"midi_{name}{a.tag}.json").write_text(json.dumps(
                {"channels": sorted([c + 1, k] for c, k in chans), "events": midi, "seconds": t0 / FS}))
        res[name + a.tag] = round(proxy(raw, y, SR, FS), 4)
        print(name + a.tag, res[name + a.tag], flush=True)
    (out / f"fm1lab{a.tag}.json").write_text(json.dumps({"proxy_logmel_corr": res, **vars(a)}, indent=1))


if __name__ == "__main__":
    main()
