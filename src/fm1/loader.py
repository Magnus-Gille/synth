"""Resolve a voice reference (factory number/name or .json/.syx path) to a Voice."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import factory
from .dx7 import Voice, parse_sysex


def load_voice(ref: str, base: Path | None = None) -> Voice:
    """Load a voice. Relative paths are tried against `base` first (e.g. a song's directory)."""
    p = Path(ref)
    if base is not None and not p.is_absolute() and (base / p).exists():
        p = base / p
    if not p.exists():
        return factory.find(ref)  # allow "fm1 send 5" / "fm1 send piano"
    if p.suffix.lower() == ".json":
        warn: list[str] = []
        v = Voice.from_dict(json.loads(p.read_text()), warn)
        for w in warn:
            print(f"  warning: {w}", file=sys.stderr)
        return v
    voices = parse_sysex(p.read_bytes())
    if len(voices) > 1:
        print(f"  {p.name} holds {len(voices)} voices; using the first", file=sys.stderr)
    return voices[0]
