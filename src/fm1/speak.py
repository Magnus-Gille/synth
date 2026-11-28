"""'Speaking piano' (Peter Ablinger): speech -> strongest semitone bins per frame -> sine notes on the FM-1.

Text is rendered with macOS `say`, analysed every `hop` seconds, and the N strongest semitone bins are
played as notes of a pure-sine voice on ONE polyphonic channel; amplitude is carried by note velocity.
numpy is imported only here, so the rest of fm1 works without it (`pip install 'fm1[speech]'`).
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path

try:
    import numpy as np
except ImportError as e:  # pragma: no cover
    raise ImportError("fm1 speak needs numpy:  pip install 'fm1[speech]'  (or: uv sync --extra speech)") from e

DEFAULT_VOICE = Path(__file__).resolve().parent / "voices" / "sine_vel.json"

# Measured on the sine voice (op velocity sensitivity 7): velocity -> level in dB relative to vel 127.
_VEL = np.array([16, 32, 48, 64, 80, 96, 112, 127], dtype=float)
_DB = np.array([-38.8, -28.6, -21.5, -15.8, -10.9, -6.8, -3.0, 0.0])

Frame = list  # list[tuple[int, float]]  (note, amplitude 0..1)


def tts(text: str, voice: str = "Alva", rate: int | None = None) -> Path:
    """Render `text` with macOS `say` to a 16 kHz mono 16-bit WAV (temp file; caller deletes)."""
    if shutil.which("say") is None:
        raise RuntimeError("macOS `say` not found (text-to-speech needs macOS); use --wav FILE instead")
    fd, name = tempfile.mkstemp(suffix=".wav", prefix="fm1-speak-")
    Path(name).unlink(missing_ok=True)
    import os
    os.close(fd)
    cmd = ["say", "-v", voice]
    if rate:
        cmd += ["-r", str(rate)]
    cmd += ["--file-format=WAVE", "--data-format=LEI16@16000", "-o", name, "--", text]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not Path(name).exists():
        raise RuntimeError(f"`say` failed (voice {voice!r}): {r.stderr.strip() or r.returncode}")
    return Path(name)


def read_wav(path) -> tuple["np.ndarray", int]:
    """16-bit PCM WAV -> (mono float array in -1..1, sample rate)."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError(f"{path}: need 16-bit PCM WAV, got {8 * w.getsampwidth()}-bit")
        ch, sr = w.getnchannels(), w.getframerate()
        raw = w.readframes(w.getnframes())
    x = np.frombuffer(raw, dtype="<i2").astype(float) / 32768.0
    if ch > 1:
        x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1)
    return x, sr


def analyse(x, sr, hop=0.03, notes=8, lo=36, hi=108, floor_db=40) -> list[Frame]:
    """Per hop: the `notes` strongest semitone bins (note, amp 0..1 vs global max), above -floor_db."""
    win, h = int(0.05 * sr), max(1, int(hop * sr))
    starts = np.arange(0, len(x) - win, h)
    if len(starts) == 0:
        return []
    midi = np.arange(lo, hi + 1)
    edges = 440 * 2 ** ((np.concatenate([midi - 0.5, [hi + 0.5]]) - 69) / 12)
    nfft = 1 << 14
    f = np.fft.rfftfreq(nfft, 1 / sr)
    # fft bin -> semitone bin index (-1 = outside), computed once
    which = np.searchsorted(edges, f, side="right") - 1
    which[(f < edges[0]) | (f >= edges[-1])] = -1
    sel = np.flatnonzero(which >= 0)
    onehot = np.zeros((len(sel), len(midi)))
    onehot[np.arange(len(sel)), which[sel]] = 1.0
    hann = np.hanning(win)
    E = np.empty((len(starts), len(midi)))
    chunk = 256
    for a in range(0, len(starts), chunk):
        idx = starts[a:a + chunk, None] + np.arange(win)[None, :]
        P = np.abs(np.fft.rfft(x[idx] * hann, nfft, axis=1)[:, sel]) ** 2
        E[a:a + chunk] = P @ onehot
    E = np.sqrt(E)
    top = E.max()
    if top <= 0:
        return [[] for _ in starts]
    out: list[Frame] = []
    k = min(notes, len(midi))
    for e in E:
        idx = np.argsort(e)[::-1][:k]
        out.append([(int(midi[i]), float(e[i] / top)) for i in idx
                    if 20 * np.log10(e[i] / top + 1e-12) > -floor_db])
    return out


def velocity(amp: float) -> int:
    """Amplitude 0..1 -> MIDI velocity via the measured velocity->level curve."""
    d = 20 * np.log10(max(float(amp), 1e-6))
    return int(np.clip(round(float(np.interp(d, _DB, _VEL))), 1, 127))


def schedule(frames, hop, threshold_db=0.0) -> list[tuple[float, str, int, int]]:
    """Frames -> [(time_s, 'on'|'off', note, velocity)].

    threshold 0 retriggers every held note each frame; >0 keeps a held note unless its level changes
    by more than threshold_db. Offs precede ons at equal time; everything is released at the end.
    """
    ev: list[tuple[float, str, int, int]] = []
    sounding: dict[int, float] = {}
    for k, sel in enumerate(frames):
        t = k * hop
        want = dict(sel)
        for n in [n for n in sounding if n not in want]:
            ev.append((t, "off", n, 0))
            del sounding[n]
        for n, a in want.items():
            d = 20 * np.log10(max(a, 1e-6))
            if n in sounding:
                if threshold_db > 0 and abs(d - sounding[n]) <= threshold_db:
                    continue
                ev.append((t, "off", n, 0))
            ev.append((t, "on", n, velocity(a)))
            sounding[n] = d
    end = len(frames) * hop
    for n in sorted(sounding):
        ev.append((end, "off", n, 0))
    return ev


def play(events, port=None, channel=1, voice_path=DEFAULT_VOICE, send_voice=True) -> None:
    from . import midi
    from .loader import load_voice

    voice = load_voice(str(voice_path)) if send_voice else None
    mido = midi._mido()
    name = midi.find_port(port)
    ch = channel - 1
    sounding: set[int] = set()
    with mido.open_output(name) as out:
        try:
            if voice is not None:
                out.send(mido.Message("sysex", data=list(voice.to_sysex(channel)[1:-1])))
            time.sleep(0.2)
            out.send(mido.Message("control_change", channel=ch, control=11, value=127))
            t0 = time.perf_counter()
            for t, kind, note, vel in events:
                target = t0 + t
                while True:
                    left = target - time.perf_counter()
                    if left <= 0:
                        break
                    if left > 0.002:
                        time.sleep(left - 0.002)
                if kind == "on":
                    out.send(mido.Message("note_on", channel=ch, note=note, velocity=vel))
                    sounding.add(note)
                else:
                    out.send(mido.Message("note_off", channel=ch, note=note))
                    sounding.discard(note)
        finally:
            for n in sorted(sounding):
                out.send(mido.Message("note_off", channel=ch, note=n))
            out.send(mido.Message("control_change", channel=ch, control=123, value=0))
