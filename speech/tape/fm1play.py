"""Play fm1lab midi_*.json on the real FM-1 and record its USB audio (Mac). CASS-35.

  python3 fm1play.py OUTDIR midi_a.json [midi_b.json ...] [--port "FM1 Community"] [--device USB-Audio]
  python3 fm1play.py OUTDIR --bend-diag

For every DX7 channel used it sends the sine_vel voice (SysEx), CC7=100, CC11=127, CC91=0 (reverb send
off), bend centre; PSG channels ('P') get CC11=0 and CC74=0 (NOISE period 1) — the track itself must be set
to the PSG source on the panel (program change 2 then selects NOISE mode). Events are sent with perf_counter busy-wait scheduling (late sends counted).
Writes OUTDIR/fm1_<name>.wav (48 kHz mono) + OUTDIR/fm1play.json.
"""
import argparse, json, pathlib, sys, threading, time
import numpy as np
import mido
import sounddevice as sd
import soundfile as sf

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from fm1.dx7 import Voice  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("outdir"); ap.add_argument("files", nargs="*")
ap.add_argument("--port", default="FM1 Community"); ap.add_argument("--device", default="USB-Audio")
ap.add_argument("--bend-diag", action="store_true")
a = ap.parse_args()
out_dir = pathlib.Path(a.outdir); out_dir.mkdir(parents=True, exist_ok=True)
port = next(n for n in mido.get_output_names() if a.port in n)
out = mido.open_output(port)
voice = Voice.from_dict(json.loads((HERE.parents[1] / "src/fm1/voices/sine_vel.json").read_text()))


def setup(channels):
    for ch, kind in channels:
        c = ch - 1
        if kind == "D":
            out.send(mido.Message("sysex", data=list(bytes(voice.to_sysex(ch))[1:-1]))); time.sleep(0.15)
            out.send(mido.Message("control_change", channel=c, control=11, value=127))
        else:
            out.send(mido.Message("program_change", channel=c, program=2))   # PSG MODE = NOISE
            out.send(mido.Message("control_change", channel=c, control=11, value=0))
            out.send(mido.Message("control_change", channel=c, control=74, value=0))
        out.send(mido.Message("control_change", channel=c, control=7, value=100))
        out.send(mido.Message("control_change", channel=c, control=91, value=0))
        out.send(mido.Message("pitchwheel", channel=c, pitch=0))
    time.sleep(0.3)


def take(name, events, seconds, channels):
    setup(channels)
    sr = 48000; n = int((seconds + 2.0) * sr)
    rec = sd.rec(n, samplerate=sr, channels=1, device=a.device, dtype="float32")
    time.sleep(0.5)
    t0 = time.perf_counter(); late = 0
    for t, *b in events:
        while time.perf_counter() - t0 < t:
            pass
        if time.perf_counter() - t0 > t + 0.005:
            late += 1
        out.send(mido.Message.from_bytes(b[:2] if (b[0] & 0xF0) in (0xC0, 0xD0) else b))
    for ch, _ in channels:
        out.send(mido.Message("control_change", channel=ch - 1, control=123, value=0))
        out.send(mido.Message("pitchwheel", channel=ch - 1, pitch=0))
    sd.wait()
    y = rec[:, 0]
    sf.write(out_dir / f"fm1_{name}.wav", y, sr)
    return {"late_sends": late, "events": len(events), "peak_dbfs": round(float(20 * np.log10(np.abs(y).max() + 1e-12)), 1)}


res = {}
if a.bend_diag:
    # held C4+G4+C5; bend alternates 0 / +0.5 st every 20 ms for 1 s, then steps of 0.25 st every 200 ms
    ev = [[0.0, 0x90, 60, 100], [0.0, 0x90, 67, 100], [0.0, 0x90, 72, 100]]
    for k in range(50):
        v = 8192 + (2048 if k % 2 else 0)
        ev.append([0.5 + 0.02 * k, 0xE0, v & 127, v >> 7])
    for k in range(9):
        v = 8192 + int(k * 0.25 / 2 * 8192) if k < 8 else 8192
        ev.append([1.6 + 0.2 * k, 0xE0, min(v, 16383) & 127, min(v, 16383) >> 7])
    ev += [[3.6, 0x80, 60, 0], [3.6, 0x80, 67, 0], [3.6, 0x80, 72, 0]]
    res["bend_diag"] = take("bend_diag", ev, 3.8, [(1, "D")])
for f in a.files:
    d = json.loads(pathlib.Path(f).read_text())
    name = pathlib.Path(f).stem.removeprefix("midi_")
    res[name] = take(name, d["events"], d["seconds"], [tuple(c) for c in d["channels"]])
    print(name, res[name], flush=True)
(out_dir / "fm1play.json").write_text(json.dumps(res, indent=1))
