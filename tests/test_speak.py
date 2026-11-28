import wave

import numpy as np
import pytest

from fm1 import cli, speak

SR = 16000


def sine(freqs, dur=0.5):
    t = np.arange(int(dur * SR)) / SR
    return sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)


def test_sine_top_note():
    fr = speak.analyse(sine([440]), SR, notes=3)
    assert fr and all(f[0][0] == 69 and f[0][1] == pytest.approx(1.0, abs=0.05) for f in fr)


def test_two_tones():
    fr = speak.analyse(sine([440, 880]), SR, notes=2)
    assert all({n for n, _ in f} == {69, 81} for f in fr)


def test_silence():
    assert all(f == [] for f in speak.analyse(np.zeros(SR), SR))
    assert speak.analyse(np.zeros(100), SR) == []


def test_velocity():
    amps = [10 ** (d / 20) for d in range(-60, 1, 3)]
    v = [speak.velocity(a) for a in amps]
    assert v == sorted(v) and speak.velocity(1.0) == 127 and speak.velocity(1e-9) >= 1


FR = [[(60, 1.0), (64, 0.5)], [(60, 1.0), (67, 0.5)], []]


def test_schedule_retrigger():
    ev = speak.schedule(FR, 0.1, 0.0)
    t1 = [e for e in ev if e[0] == pytest.approx(0.1)]
    kinds = [(e[1], e[2]) for e in t1]
    assert kinds.index(("off", 60)) < kinds.index(("on", 60))
    assert ("off", 64) in kinds and ("on", 67) in kinds
    assert [e[1] for e in ev if e[0] >= 0.2 - 1e-9] == ["off", "off"]  # all released
    assert sum(e[1] == "on" for e in ev) == 4


def test_schedule_threshold_holds():
    ev = speak.schedule(FR, 0.1, 6.0)
    assert sum(1 for e in ev if e[1] == "on" and e[2] == 60) == 1
    assert max(e[0] for e in ev) == pytest.approx(0.3 - 0.1)  # 60/67 released when frame 2 is empty
    assert {e[2] for e in ev if e[1] == "on"} == {60, 64, 67}
    on, off = (sum(e[1] == k for e in ev) for k in ("on", "off"))
    assert on == off


def test_schedule_final_offs():
    ev = speak.schedule([[(60, 1.0)], [(60, 1.0)]], 0.1, 6.0)
    assert ev[-1] == (pytest.approx(0.2), "off", 60, 0)


def write_wav(path, x, channels=1):
    d = (np.clip(x, -1, 1) * 32767).astype("<i2")
    if channels == 2:
        d = np.stack([d, d // 2], axis=1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(d.tobytes())


def test_read_wav_stereo(tmp_path):
    p = tmp_path / "s.wav"
    write_wav(p, np.full(1000, 0.5), channels=2)
    x, sr = speak.read_wav(p)
    assert sr == SR and x.shape == (1000,) and x.mean() == pytest.approx(0.375, abs=1e-3)


def test_read_wav_rejects_8bit(tmp_path):
    p = tmp_path / "b.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(1); w.setframerate(SR); w.writeframes(b"\x80" * 100)
    with pytest.raises(ValueError):
        speak.read_wav(p)


def test_cli_dry_run(tmp_path, capsys):
    p = tmp_path / "t.wav"
    write_wav(p, sine([440, 660]))
    cli.main(["speak", "--wav", str(p), "-n"])
    out = capsys.readouterr().out
    assert "frames" in out and "note events" in out and "69@" in out


def test_default_voice_exists():
    assert speak.DEFAULT_VOICE.exists()
