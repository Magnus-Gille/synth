"""Small, musical random edits: mostly modulators, never the overall loudness."""
from __future__ import annotations

import copy
import random

from .dx7 import Voice


def mutate(voice: Voice, amount: float = 0.3, seed: int | None = None) -> Voice:
    rng = random.Random(seed)
    v = copy.deepcopy(voice)
    carriers = set(v.carriers())
    for i, op in enumerate(v.ops, start=1):
        if i in carriers:
            # carriers: only nudge envelope times, keep level and pitch
            op.rates = [_nudge(rng, r, 8 * amount) for r in op.rates]
            continue
        op.level = _nudge(rng, op.level, 14 * amount)
        op.rates = [_nudge(rng, r, 12 * amount) for r in op.rates]
        op.levels = [_nudge(rng, x, 10 * amount) for x in op.levels]
        if not op.fixed and rng.random() < amount * 0.5:
            op.coarse = max(0, min(31, op.coarse + rng.choice((-1, 1))))
        if rng.random() < amount * 0.5:
            op.detune = max(-7, min(7, op.detune + rng.choice((-1, 1))))
    if rng.random() < amount * 0.4:
        v.feedback = max(0, min(7, v.feedback + rng.choice((-1, 1))))
    v.name = (v.name[:8].rstrip() + " ~")[:10]
    return v


def _nudge(rng: random.Random, value: int, spread: float, lo: int = 0, hi: int = 99) -> int:
    return max(lo, min(hi, int(round(value + rng.gauss(0, spread)))))
