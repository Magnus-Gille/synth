"""Multi-track song files (JSON) -> timed MIDI events -> FM-1."""
from __future__ import annotations

import dataclasses
import json
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from .loader import load_voice

_NOTE = re.compile(r"^([A-Ga-g])([#b]?)(-?\d+)$")
_SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


class SongError(ValueError):
    pass


def parse_pitch(x) -> int:
    """MIDI int or note name (C4 = 60, '#'/'b', negative octaves) -> 0..127."""
    if isinstance(x, bool):
        raise SongError(f"bad pitch {x!r}")
    if isinstance(x, int):
        n = x
    elif isinstance(x, str):
        m = _NOTE.match(x.strip())
        if not m:
            raise SongError(f"bad pitch {x!r}")
        letter, acc, octave = m.groups()
        n = (int(octave) + 1) * 12 + _SEMI[letter.upper()] + {"#": 1, "b": -1, "": 0}[acc]
    else:
        raise SongError(f"bad pitch {x!r}")
    if not 0 <= n <= 127:
        raise SongError(f"pitch {x!r} = {n} outside 0-127")
    return n


@dataclass
class Note:
    step: float
    pitches: tuple[int, ...]
    length: float
    velocity: int


@dataclass
class Track:
    name: str
    channel: int
    voice: str | None = None
    velocity: int = 100
    notes: list[Note] = field(default_factory=list)


@dataclass
class Song:
    title: str
    bpm: float
    steps_per_beat: int
    loop: int
    tracks: list[Track]
    length_steps: int
    base_dir: Path = Path(".")
    path: str = "<song>"

    @property
    def step_seconds(self) -> float:
        return 60.0 / self.bpm / self.steps_per_beat

    @property
    def duration(self) -> float:
        return self.length_steps * self.step_seconds


class Event(NamedTuple):
    time: float
    kind: str  # "on" | "off"
    channel: int  # 1-16
    note: int
    velocity: int


def _num(v, what, where, lo=None, hi=None, integer=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise SongError(f"{where}: {what} must be a number, got {v!r}")
    if integer and v != int(v):
        raise SongError(f"{where}: {what} must be an integer, got {v!r}")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise SongError(f"{where}: {what} {v!r} out of range ({lo}..{hi})")
    return v


def parse_song(data: dict, path: str = "<song>", base_dir: Path = Path(".")) -> Song:
    if not isinstance(data, dict):
        raise SongError(f"{path}: top level must be an object")
    bpm = _num(data.get("bpm", 120), "bpm", path, 20, 400)
    spb = int(_num(data.get("steps_per_beat", 4), "steps_per_beat", path, 1, integer=True))
    loop = int(_num(data.get("loop", 1), "loop", path, 1, integer=True))
    raw_tracks = data.get("tracks")
    if not isinstance(raw_tracks, list) or not raw_tracks:
        raise SongError(f"{path}: 'tracks' must be a non-empty list")
    tracks: list[Track] = []
    for ti, rt in enumerate(raw_tracks):
        if not isinstance(rt, dict):
            raise SongError(f"{path}: track #{ti} must be an object")
        name = str(rt.get("name", f"track{ti + 1}"))
        w = f"{path}: track '{name}'"
        ch = int(_num(rt.get("channel"), "channel", w, 1, 16, integer=True)) if "channel" in rt else None
        if ch is None:
            raise SongError(f"{w}: missing 'channel'")
        vel = int(_num(rt.get("velocity", 100), "velocity", w, 1, 127, integer=True))
        voice = rt.get("voice")
        if voice is not None:
            voice = str(voice)
        t = Track(name, ch, voice, vel)
        notes = rt.get("notes", [])
        if not isinstance(notes, list):
            raise SongError(f"{w}: 'notes' must be a list")
        for ni, n in enumerate(notes):
            nw = f"{w}, note #{ni}"
            if not isinstance(n, list) or len(n) not in (3, 4):
                raise SongError(f"{nw}: expected [step, pitch, length(, velocity)], got {n!r}")
            step = _num(n[0], "step", nw, 0)
            length = _num(n[2], "length", nw)
            if length <= 0:
                raise SongError(f"{nw}: length must be > 0, got {length!r}")
            nv = int(_num(n[3], "velocity", nw, 1, 127, integer=True)) if len(n) == 4 else vel
            raw_p = n[1] if isinstance(n[1], list) else [n[1]]
            if not raw_p:
                raise SongError(f"{nw}: empty chord")
            try:
                pitches = tuple(parse_pitch(p) for p in raw_p)
            except SongError as e:
                raise SongError(f"{nw}: {e}") from None
            t.notes.append(Note(step, pitches, length, nv))
        tracks.append(t)
    end = max((n.step + n.length for t in tracks for n in t.notes), default=0)
    bar = 4 * spb
    if "length_steps" in data:
        length_steps = int(_num(data["length_steps"], "length_steps", path, 1, integer=True))
    else:
        length_steps = max(bar, math.ceil(end / bar) * bar)
    return Song(str(data.get("title", Path(path).stem)), float(bpm), spb, loop, tracks, length_steps,
                base_dir, path)


def load_song(path) -> Song:
    p = Path(path)
    try:
        data = json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise SongError(f"{p}: invalid JSON: {e}") from None
    except OSError as e:
        raise SongError(f"{p}: {e}") from None
    return parse_song(data, str(p), p.resolve().parent)


def with_bpm(song: Song, bpm: float) -> Song:
    _num(bpm, "bpm", song.path, 20, 400)
    return dataclasses.replace(song, bpm=float(bpm))


def schedule(song: Song, loops: int | None = None) -> list[Event]:
    loops = song.loop if loops is None else loops
    raw = []  # (time, order, id, channel, note, velocity); order 0 = off, 1 = on
    nid = 0
    for k in range(loops):
        base = k * song.length_steps
        for tr in song.tracks:
            for n in tr.notes:
                for p in n.pitches:
                    t_on = (base + n.step) * song.step_seconds
                    t_off = (base + n.step + n.length) * song.step_seconds
                    raw.append((t_on, 1, nid, tr.channel, p, n.velocity))
                    raw.append((t_off, 0, nid, tr.channel, p, 0))
                    nid += 1
    raw.sort(key=lambda r: (r[0], r[1], r[2]))
    out: list[Event] = []
    sounding: dict[tuple[int, int], int] = {}  # (channel, note) -> id of the sounding note
    for t, order, i, ch, p, vel in raw:
        key = (ch, p)
        if order == 1:
            if key in sounding:
                out.append(Event(t, "off", ch, p, 0))
            sounding[key] = i
            out.append(Event(t, "on", ch, p, vel))
        elif sounding.get(key) == i:
            del sounding[key]
            out.append(Event(t, "off", ch, p, 0))
    return out


def describe(song: Song, loops: int | None = None) -> str:
    loops = song.loop if loops is None else loops
    lines = [f"{song.title}  {song.bpm:g} BPM, {song.length_steps} steps/loop"]
    for tr in song.tracks:
        vname = "(no voice)"
        if tr.voice is not None:
            try:
                vname = f"'{load_voice(tr.voice, song.base_dir).name}'"
            except Exception as e:
                vname = f"(voice {tr.voice!r}: {e})"
        lines.append(f"  {tr.name:<10} ch {tr.channel:<2} voice {vname:<14} {sum(len(n.pitches) for n in tr.notes)} notes")
    total = song.duration * loops
    lines.append(f"  duration {total:.1f} s" + (f" ({loops} loops)" if loops > 1 else ""))
    return "\n".join(lines)


def play(song: Song, port: str | None = None, send_voices: bool = True, loops: int | None = None) -> None:
    from . import midi

    events = schedule(song, loops)
    voices = []
    if send_voices:
        for tr in song.tracks:
            if tr.voice is not None:
                voices.append((tr.channel, load_voice(tr.voice, song.base_dir)))
    mido = midi._mido()
    name = midi.find_port(port)
    sounding: set[tuple[int, int]] = set()
    channels = sorted({t.channel for t in song.tracks})
    with mido.open_output(name) as out:
        try:
            for ch, v in voices:
                out.send(mido.Message("sysex", data=list(v.to_sysex(ch)[1:-1])))
                time.sleep(0.05)  # give the firmware time to import each voice
            if voices:
                time.sleep(0.2)
            t0 = time.perf_counter()
            for ev in events:
                target = t0 + ev.time
                while True:
                    left = target - time.perf_counter()
                    if left <= 0:
                        break
                    if left > 0.002:
                        time.sleep(left - 0.002)
                if ev.kind == "on":
                    out.send(mido.Message("note_on", channel=ev.channel - 1, note=ev.note, velocity=ev.velocity))
                    sounding.add((ev.channel, ev.note))
                else:
                    out.send(mido.Message("note_off", channel=ev.channel - 1, note=ev.note))
                    sounding.discard((ev.channel, ev.note))
            # let the final bar ring out to the end of the song
            end = t0 + song.duration * (song.loop if loops is None else loops)
            while time.perf_counter() < end:
                time.sleep(0.005)
        finally:
            for ch, n in sorted(sounding):
                out.send(mido.Message("note_off", channel=ch - 1, note=n))
            for ch in channels:
                out.send(mido.Message("control_change", channel=ch - 1, control=123, value=0))
    print("done")
