"""The FM-1's 128 factory voices (M-VAVE V15 bank, Apache-2.0)."""
from __future__ import annotations

from functools import lru_cache
from importlib import resources

from .dx7 import Voice


@lru_cache(maxsize=1)
def voices() -> tuple[Voice, ...]:
    raw = resources.files("fm1").joinpath("data/factory_v15.vmem").read_bytes()
    return tuple(Voice.from_vmem(raw[i:i + 128]) for i in range(0, len(raw), 128))


def find(query: str) -> Voice:
    """By 1-based program number, or by (partial) name."""
    vs = voices()
    if query.isdigit():
        return vs[int(query) - 1]
    q = query.upper()
    for v in vs:
        if q in v.name.upper():
            return v
    raise KeyError(f"no factory voice matching {query!r}")


def nearest(description: str, k: int = 3) -> list[Voice]:
    """Crude keyword match between a description and factory names, for few-shot examples."""
    synonyms = {
        "PIANO": ("piano", "ep", "rhodes", "wurli", "keys", "elpiano"),
        "BASS": ("bass", "bas", "sub"),
        "BELL": ("bell", "klocka", "glass", "chime", "metal"),
        "BRASS": ("brass", "horn", "trumpet", "blås"),
        "STRING": ("string", "stråk", "violin", "pad"),
        "PAD": ("pad", "warm", "varm", "atmos", "dröm"),
        "ORGAN": ("organ", "orgel"),
        "LEAD": ("lead", "solo"),
        "PLUCK": ("pluck", "harp", "koto", "marimba", "kalimba"),
        "FLUTE": ("flute", "flöjt", "breath"),
    }
    text = description.lower()
    wanted = {key for key, words in synonyms.items() if any(w in text for w in words)}
    scored = []
    for v in voices():
        name = v.name.upper()
        score = sum(2 for key in wanted if key in name) + sum(1 for w in text.upper().split() if len(w) > 2 and w in name)
        scored.append((score, v))
    scored.sort(key=lambda t: -t[0])
    picks = [v for s, v in scored if s > 0][:k]
    if len(picks) < k:  # pad with tonally diverse defaults
        for v in voices():
            if v not in picks and len(picks) < k and len({x.algorithm for x in picks + [v]}) == len(picks) + 1:
                picks.append(v)
    return picks
