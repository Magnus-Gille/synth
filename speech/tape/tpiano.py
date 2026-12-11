"""Spike: text + 'speaking piano' frames as a compact tape payload.

encode : text -> eSpeak-ng (sv) -> fm1.speak.analyse -> frames -> TPF1 binary (+ variants for size study)
render : TPF1 -> sine-bank WAV (what a browser player would do) and -> Standard MIDI File (FM-1 / any synth)
"""
import io, json, lzma, struct, subprocess, sys, tempfile, wave
from pathlib import Path
import numpy as np
import mido

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from fm1.speak import analyse, read_wav, velocity, schedule  # noqa: E402

LO, HI = 36, 108
NB = HI - LO + 1          # 73 semitone bins
FLOOR = 40.0              # dB below global max -> silence
LEVELS = 15               # 4-bit level, 0 = off, 1..15 = -40..0 dB


def tts_say(text: str) -> Path:
    from fm1.speak import tts
    return tts(text, "Alva")


ESPEAK_ARGS = ["-v", "sv", "-s", "150"]


def tts_espeak(text: str) -> Path:
    raw = Path(tempfile.mktemp(suffix=".wav")); out = Path(tempfile.mktemp(suffix=".wav"))
    subprocess.run(["espeak-ng", *ESPEAK_ARGS, "-w", str(raw), text], check=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-ac", "1", "-ar", "16000",
                    "-sample_fmt", "s16", str(out)], check=True)
    raw.unlink()
    return out


def quantise(frames):
    """frames [[(note, amp)]] -> uint8 matrix [F, NB] of 4-bit levels (0 = off)."""
    M = np.zeros((len(frames), NB), np.uint8)
    for k, fr in enumerate(frames):
        for n, a in fr:
            d = 20 * np.log10(max(a, 1e-6))
            q = int(np.clip(round((d + FLOOR) / FLOOR * (LEVELS - 1)) + 1, 1, LEVELS))
            M[k, n - LO] = q
    return M


def level_amp(q):
    return np.where(q > 0, 10 ** (((q - 1) / (LEVELS - 1) * FLOOR - FLOOR) / 20), 0.0)


# ---------------- TPF1 container ----------------
# header: b"TPF1" u8 hop_ms u8 lo u8 nb u8 maxnotes u32 nframes u32 nseg
# segments: nseg * (u32 start_frame, u32 nframes, u16 textlen, utf8 text)
# frames: per frame u8 count, then count * (u8 note-lo, u8 level)  [sparse list]
# the whole thing is then xz-compressed (as everything on the tape is)

def pack(segments, M, hop_ms=30, maxnotes=8) -> bytes:
    b = io.BytesIO()
    b.write(b"TPF1"); b.write(struct.pack("<BBBBII", hop_ms, LO, NB, maxnotes, len(M), len(segments)))
    for s in segments:
        t = s["text"].encode()
        b.write(struct.pack("<IIH", s["start"], s["n"], len(t))); b.write(t)
    for row in M:
        nz = np.flatnonzero(row)
        b.write(bytes([len(nz)]))
        for i in nz:
            b.write(bytes([int(i), int(row[i])]))
    return b.getvalue()


def unpack(blob: bytes):
    hop_ms, lo, nb, maxn, nf, nseg = struct.unpack_from("<BBBBII", blob, 4); p = 16
    segs = []
    for _ in range(nseg):
        st, n, tl = struct.unpack_from("<IIH", blob, p); p += 10
        segs.append({"start": st, "n": n, "text": blob[p:p + tl].decode()}); p += tl
    M = np.zeros((nf, nb), np.uint8)
    for k in range(nf):
        c = blob[p]; p += 1
        for _ in range(c):
            M[k, blob[p]] = blob[p + 1]; p += 2
    return hop_ms, lo, segs, M


def xz(b): return lzma.compress(b, preset=9 | lzma.PRESET_EXTREME)


# ---------------- players ----------------

def render_sines(M, hop_ms=30, sr=22050, lo=LO) -> np.ndarray:
    """Browser-style sine bank: one oscillator per semitone, amplitude linearly ramped frame to frame."""
    hop = int(round(hop_ms / 1000 * sr))
    A = level_amp(M.astype(float))                       # [F, NB]
    A = np.vstack([A, np.zeros((1, A.shape[1]))])
    t = np.arange(len(M) * hop)
    env = np.empty((len(t), A.shape[1]))
    for j in range(A.shape[1]):
        env[:, j] = np.interp(t / hop, np.arange(len(A)), A[:, j])
    f = 440 * 2 ** ((np.arange(lo, lo + A.shape[1]) - 69) / 12)
    y = (env * np.sin(2 * np.pi * f[None, :] * t[:, None] / sr)).sum(axis=1)
    return y / (np.abs(y).max() + 1e-9) * 0.8


def write_wav(path, y, sr):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


def to_midi(M, hop_ms=30, path="out.mid", lo=LO):
    """Same scheduling as `fm1 speak` (threshold 0 = retrigger every frame), as a .mid file."""
    frames = [[(lo + int(i), float(level_amp(np.array(r[i])))) for i in np.flatnonzero(r)] for r in M]
    ev = schedule(frames, hop_ms / 1000, 0.0)
    mf = mido.MidiFile(ticks_per_beat=1000)               # 120 bpm -> 1 tick = 0.5 ms
    tr = mido.MidiTrack(); mf.tracks.append(tr)
    tr.append(mido.MetaMessage("set_tempo", tempo=500000))
    tr.append(mido.Message("control_change", control=11, value=127, channel=0))
    last = 0
    for t, kind, n, v in ev:
        tick = int(round(t * 2000)); dt = tick - last; last = tick
        if kind == "on":
            tr.append(mido.Message("note_on", note=n, velocity=v, channel=0, time=dt))
        else:
            tr.append(mido.Message("note_off", note=n, velocity=0, channel=0, time=dt))
    mf.save(path)
    return len(ev)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("text"); ap.add_argument("outdir")
    ap.add_argument("hop_ms", nargs="?", type=int, default=30)
    ap.add_argument("notes", nargs="?", type=int, default=8)
    ap.add_argument("--levels", type=int, default=15, help="amplitude steps (15 = 4 bit, 127 = 7 bit)")
    ap.add_argument("--source", choices=["espeak", "say"], default="espeak")
    ap.add_argument("--espeak-args", default="-v sv -s 150", help="extra espeak-ng args, e.g. '-v sv+klatt3 -s 130 -p 40'")
    ap.add_argument("--tag", default="", help="suffix for output file names")
    a = ap.parse_args()
    LEVELS = a.levels
    ESPEAK_ARGS = a.espeak_args.split()
    src, outdir, hop_ms, maxn = Path(a.text), Path(a.outdir), a.hop_ms, a.notes
    outdir.mkdir(parents=True, exist_ok=True)
    synth_fn = tts_say if a.source == "say" else tts_espeak
    sents = [s.strip() for s in src.read_text().replace("\n", " ").split(". ") if s.strip()]
    sents = [s if s.endswith((".", "!", "?")) else s + "." for s in sents]
    segs, allM = [], []
    pos = 0
    for s in sents:
        wav = synth_fn(s); x, sr = read_wav(wav); wav.unlink()
        fr = analyse(x, sr, hop=hop_ms / 1000, notes=maxn)
        M = quantise(fr)
        segs.append({"start": pos, "n": len(M), "text": s}); pos += len(M); allM.append(M)
    M = np.vstack(allM)
    secs = len(M) * hop_ms / 1000
    blob = pack(segs, M, hop_ms, maxn)
    text_xz = len(xz(" ".join(sents).encode()))
    frames_only = pack([], M, hop_ms, maxn)
    # alternative layout for size study: dense 4-bit matrix, transposed (bin-major) -> xz likes long runs
    dense_T = M.T.copy().tobytes()
    r = {
        "source": a.source, "espeak_args": a.espeak_args, "levels": LEVELS, "hop_ms": hop_ms, "max_notes": maxn, "seconds": round(secs, 2), "frames": len(M),
        "text_chars": len(" ".join(sents)), "text_xz_B": text_xz,
        "tpf1_raw_B": len(blob), "tpf1_xz_B": len(xz(blob)),
        "frames_sparse_xz_B": len(xz(frames_only)), "frames_dense_binmajor_xz_B": len(xz(dense_T)),
    }
    r["KB_per_min_tpf1_xz"] = round(r["tpf1_xz_B"] / secs * 60 / 1024, 1)
    r["KB_per_min_best_frames_xz"] = round(min(r["frames_sparse_xz_B"], r["frames_dense_binmajor_xz_B"]) / secs * 60 / 1024, 1)
    tag = f"{a.source}{a.tag}_h{hop_ms}_n{maxn}_l{LEVELS}"
    (outdir / f"tal_{tag}.tpf1").write_bytes(blob)
    (outdir / f"tal_{tag}.tpf1.xz").write_bytes(xz(blob))
    # roundtrip check
    h2, lo2, segs2, M2 = unpack(blob); assert (M2 == M).all() and segs2 == segs
    write_wav(outdir / f"tal_{tag}_sinusbank.wav", render_sines(M, hop_ms), 22050)
    r["midi_events"] = to_midi(M, hop_ms, outdir / f"tal_{tag}_fm1.mid")
    print(json.dumps(r, ensure_ascii=False, indent=1))
    (outdir / f"tal_{tag}_stats.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
