"""MIDI I/O via mido + python-rtmidi (imported lazily so the core works without them)."""
from __future__ import annotations

import time


def _mido():
    try:
        import mido
    except ImportError as e:  # pragma: no cover
        raise SystemExit("MIDI needs mido + python-rtmidi:  uv sync") from e
    return mido


def outputs() -> list[str]:
    return list(_mido().get_output_names())


def find_port(hint: str | None = None) -> str:
    names = outputs()
    if not names:
        raise SystemExit("no MIDI outputs found — is the FM-1 connected over USB-C?")
    wanted = (hint or "FM").lower()
    for n in names:
        if wanted in n.lower():
            return n
    raise SystemExit(f"no MIDI output matching {wanted!r}. Available: {', '.join(names)}")


def send_sysex(message: bytes, port: str | None = None) -> str:
    mido = _mido()
    name = find_port(port)
    if message[0] != 0xF0 or message[-1] != 0xF7:
        raise ValueError("not a SysEx message")
    with mido.open_output(name) as out:
        out.send(mido.Message("sysex", data=list(message[1:-1])))
    return name


def audition(port: str | None = None, channel: int = 1, notes=(48, 55, 60, 64, 67), velocity: int = 96,
             length: float = 0.35) -> None:
    """Play a short arpeggio and a chord so you hear the new patch."""
    mido = _mido()
    ch = channel - 1
    with mido.open_output(find_port(port)) as out:
        time.sleep(0.15)  # let the import settle
        for n in notes:
            out.send(mido.Message("note_on", note=n, velocity=velocity, channel=ch))
            time.sleep(length)
            out.send(mido.Message("note_off", note=n, channel=ch))
        for n in notes[1:4]:
            out.send(mido.Message("note_on", note=n, velocity=velocity, channel=ch))
        time.sleep(length * 4)
        for n in notes[1:4]:
            out.send(mido.Message("note_off", note=n, channel=ch))
