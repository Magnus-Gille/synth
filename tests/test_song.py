import json
from pathlib import Path

import pytest

from fm1 import cli
from fm1.song import SongError, load_song, parse_pitch, parse_song, schedule

SONGS = Path(__file__).resolve().parent.parent / "songs"


def song(notes, bpm=120, **kw):
    d = {"bpm": bpm, "tracks": [{"name": "t", "channel": 1, "notes": notes}], **kw}
    return parse_song(d, "x.json")


def test_parse_pitch():
    assert parse_pitch("C4") == 60 and parse_pitch("C#4") == 61 and parse_pitch("Eb3") == 51
    assert parse_pitch("C-1") == 0 and parse_pitch("G9") == 127 and parse_pitch(64) == 64
    for bad in (128, -1, "G#9", "H4", "C", 1.5, True):
        with pytest.raises(SongError):
            parse_pitch(bad)


@pytest.mark.parametrize("track,msg", [
    ({"channel": 0, "notes": []}, "channel"),
    ({"channel": 17, "notes": []}, "channel"),
    ({"channel": 1, "notes": [[0, "C4", 0]]}, "length"),
    ({"channel": 1, "notes": [[-1, "C4", 1]]}, "step"),
    ({"channel": 1, "notes": [[0, "C4", 1, 0]]}, "velocity"),
    ({"channel": 1, "notes": [[0, "C10", 1]]}, "note #0"),
    ({"channel": 1, "velocity": 200, "notes": []}, "velocity"),
])
def test_validation(track, msg):
    with pytest.raises(SongError, match=msg) as e:
        parse_song({"bpm": 120, "tracks": [{"name": "lead", **track}]}, "f.json")
    assert "f.json" in str(e.value) and "lead" in str(e.value)


def test_bad_bpm_and_unknown_keys():
    for bpm in (19, 401):
        with pytest.raises(SongError, match="bpm"):
            song([[0, 60, 1]], bpm=bpm)
    song([[0, 60, 1]], extra="ok")


def test_timing_and_ordering():
    s = song([[0, 60, 2], [2, 62, 2]], bpm=120)  # step = 0.125 s
    ev = schedule(s)
    assert [(e.time, e.kind, e.note) for e in ev] == [
        (0, "on", 60), (0.25, "off", 60), (0.25, "on", 62), (0.5, "off", 62)]


def test_chord_velocity_and_channel():
    s = song([[0, ["C4", "E4", "G4"], 1, 77]])
    on = [e for e in schedule(s) if e.kind == "on"]
    assert sorted(e.note for e in on) == [60, 64, 67]
    assert all(e.velocity == 77 and e.channel == 1 for e in on)


def test_length_rounding_and_loops():
    s = song([[0, 60, 5]])
    assert s.length_steps == 16
    assert song([[0, 60, 5]], length_steps=6).length_steps == 6
    ev = schedule(s, loops=2)
    ons = [e.time for e in ev if e.kind == "on"]
    assert ons == [0, 16 * 0.125]
    assert len(ev) == 4


def test_retrigger_off_before_on():
    s = song([[0, 60, 4], [2, 60, 2]])
    ev = [(e.time, e.kind) for e in schedule(s)]
    assert ev == [(0, "on"), (0.25, "off"), (0.25, "on"), (0.5, "off")]
    # no stuck/double notes: ons and offs alternate
    assert [k for _, k in ev] == ["on", "off", "on", "off"]


@pytest.mark.parametrize("name", ["chip-action.json", "demo-pad-bass.json"])
def test_bundled_songs(name):
    from fm1.loader import load_voice
    s = load_song(SONGS / name)
    for t in s.tracks:
        assert t.voice and load_voice(t.voice, s.base_dir).to_sysex(t.channel)
    ev = schedule(s)
    assert ev and sum(e.kind == "on" for e in ev) == sum(e.kind == "off" for e in ev)


def test_chip_action_duration():
    assert 23 <= load_song(SONGS / "chip-action.json").duration <= 25


def test_cli_dry_run(capsys):
    cli.main(["play", str(SONGS / "chip-action.json"), "-n", "--loop", "2"])
    out = capsys.readouterr().out
    assert "Chip Action" in out and "168" in out and "lead" in out and "bass" in out and "2 loops" in out
