"""DX7 voice model: VCED (155 bytes), VMEM (128 bytes), SysEx, and a JSON form.

Layout follows the Yamaha DX7 spec as implemented by M-VAVE FM1 Open
(app/fm_library.c). Operators are stored OP6..OP1 in VCED/VMEM; the JSON
form lists them OP1..OP6, which is how humans (and LLMs) think about them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# --- Algorithm topology, derived from web/synth/dx7core.c in fm1_open -------
# carriers[alg-1] = operators that reach the audio output; FEEDBACK_OP = which
# operator carries the feedback loop.
CARRIERS: tuple[tuple[int, ...], ...] = (
    (1, 3), (1, 3), (1, 4), (1, 4), (1, 3, 5), (1, 3, 5), (1, 3), (1, 3),
    (1, 3), (1, 4), (1, 4), (1, 3), (1, 3), (1, 3), (1, 3), (1,),
    (1,), (1,), (1, 4, 5), (1, 2, 4), (1, 2, 4, 5), (1, 3, 4, 5), (1, 2, 4, 5), (1, 2, 3, 4, 5),
    (1, 2, 3, 4, 5), (1, 2, 4), (1, 2, 4), (1, 3, 6), (1, 2, 3, 5), (1, 2, 3, 6), (1, 2, 3, 4, 5),
    (1, 2, 3, 4, 5, 6),
)
FEEDBACK_OP: tuple[int, ...] = (
    6, 2, 6, 6, 6, 6, 6, 4, 2, 3, 6, 2, 6, 6, 2, 6,
    2, 3, 6, 3, 3, 6, 6, 6, 6, 6, 3, 5, 6, 5, 6, 6,
)

CURVES = ("-lin", "-exp", "+exp", "+lin")
WAVES = ("triangle", "saw_down", "saw_up", "square", "sine", "sample_hold")

# Max values per VCED byte (mirrors op_max/global_max in fm_library.c).
OP_MAX = (99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 99, 3, 3, 7, 3, 7, 99, 1, 31, 99, 14)
GLOBAL_MAX = (99, 99, 99, 99, 99, 99, 99, 99, 31, 7, 1, 99, 99, 99, 99, 1, 5, 7, 48)

VCED_SIZE = 155
VMEM_SIZE = 128
SINGLE_SYSEX_SIZE = 163
BANK_SYSEX_SIZE = 4104


def _clamp(v: Any, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(round(float(v)))))


@dataclass
class Operator:
    rates: list[int] = field(default_factory=lambda: [99, 99, 99, 99])
    levels: list[int] = field(default_factory=lambda: [99, 99, 99, 0])
    break_point: int = 39          # 0..99, 39 = C3
    left_depth: int = 0
    right_depth: int = 0
    left_curve: int = 0            # index into CURVES
    right_curve: int = 0
    rate_scaling: int = 0          # 0..7
    ams: int = 0                   # 0..3
    velocity: int = 0              # 0..7
    level: int = 0                 # output level 0..99
    fixed: bool = False
    coarse: int = 1                # 0..31 (ratio 0 means 0.5)
    fine: int = 0                  # 0..99
    detune: int = 0                # -7..+7

    @property
    def ratio(self) -> float:
        base = 0.5 if self.coarse == 0 else float(self.coarse)
        return base * (1 + self.fine / 100)

    def to_vced(self) -> bytes:
        return bytes([
            *self.rates, *self.levels, self.break_point, self.left_depth, self.right_depth,
            self.left_curve, self.right_curve, self.rate_scaling, self.ams, self.velocity,
            self.level, int(self.fixed), self.coarse, self.fine, self.detune + 7,
        ])

    @classmethod
    def from_vced(cls, b: bytes) -> "Operator":
        b = [min(v, OP_MAX[i]) for i, v in enumerate(b[:21])]
        return cls(list(b[0:4]), list(b[4:8]), b[8], b[9], b[10], b[11], b[12], b[13],
                   b[14], b[15], b[16], bool(b[17]), b[18], b[19], b[20] - 7)

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "coarse": self.coarse, "fine": self.fine, "detune": self.detune,
            "mode": "fixed" if self.fixed else "ratio",
            "eg": {"rates": list(self.rates), "levels": list(self.levels)},
            "velocity": self.velocity, "rate_scaling": self.rate_scaling, "ams": self.ams,
            "scaling": {
                "break_point": self.break_point,
                "left_depth": self.left_depth, "right_depth": self.right_depth,
                "left_curve": CURVES[self.left_curve], "right_curve": CURVES[self.right_curve],
            },
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any], warn: list[str], tag: str) -> "Operator":
        op = cls()
        eg = d.get("eg", {})
        op.rates = _four(eg.get("rates", op.rates), 0, 99, warn, f"{tag}.eg.rates")
        op.levels = _four(eg.get("levels", op.levels), 0, 99, warn, f"{tag}.eg.levels")
        op.level = _get(d, "level", 0, 0, 99, warn, tag)
        op.coarse = _get(d, "coarse", 1, 0, 31, warn, tag)
        op.fine = _get(d, "fine", 0, 0, 99, warn, tag)
        op.detune = _get(d, "detune", 0, -7, 7, warn, tag)
        op.fixed = str(d.get("mode", "ratio")).lower() == "fixed"
        op.velocity = _get(d, "velocity", 0, 0, 7, warn, tag)
        op.rate_scaling = _get(d, "rate_scaling", 0, 0, 7, warn, tag)
        op.ams = _get(d, "ams", 0, 0, 3, warn, tag)
        s = d.get("scaling", {})
        op.break_point = _get(s, "break_point", 39, 0, 99, warn, tag)
        op.left_depth = _get(s, "left_depth", 0, 0, 99, warn, tag)
        op.right_depth = _get(s, "right_depth", 0, 0, 99, warn, tag)
        op.left_curve = _enum(s.get("left_curve", "-lin"), CURVES, warn, f"{tag}.left_curve")
        op.right_curve = _enum(s.get("right_curve", "-lin"), CURVES, warn, f"{tag}.right_curve")
        return op


@dataclass
class Voice:
    ops: list[Operator] = field(default_factory=lambda: [Operator(level=99 if i == 0 else 0) for i in range(6)])
    # ops[0] is OP1 ... ops[5] is OP6
    pitch_rates: list[int] = field(default_factory=lambda: [99, 99, 99, 99])
    pitch_levels: list[int] = field(default_factory=lambda: [50, 50, 50, 50])
    algorithm: int = 1             # 1..32
    feedback: int = 0              # 0..7
    osc_key_sync: bool = True
    lfo_speed: int = 35
    lfo_delay: int = 0
    lfo_pmd: int = 0
    lfo_amd: int = 0
    lfo_sync: bool = True
    lfo_wave: int = 0
    pms: int = 3
    transpose: int = 0             # semitones, -24..+24 (stored +24)
    name: str = "INIT VOICE"

    # ---------------- binary forms ----------------
    def to_vced(self) -> bytes:
        out = bytearray()
        for op in reversed(self.ops):          # OP6 first
            out += op.to_vced()
        out += bytes([*self.pitch_rates, *self.pitch_levels, self.algorithm - 1, self.feedback,
                      int(self.osc_key_sync), self.lfo_speed, self.lfo_delay, self.lfo_pmd,
                      self.lfo_amd, int(self.lfo_sync), self.lfo_wave, self.pms,
                      self.transpose + 24])
        out += _name_bytes(self.name)
        assert len(out) == VCED_SIZE
        return bytes(out)

    @classmethod
    def from_vced(cls, b: bytes) -> "Voice":
        if len(b) < VCED_SIZE:
            raise ValueError(f"VCED needs {VCED_SIZE} bytes, got {len(b)}")
        ops = [Operator.from_vced(b[i * 21:(i + 1) * 21]) for i in range(6)]
        g = [min(v, GLOBAL_MAX[i]) for i, v in enumerate(b[126:145])]
        return cls(
            ops=list(reversed(ops)), pitch_rates=g[0:4], pitch_levels=g[4:8],
            algorithm=g[8] + 1, feedback=g[9], osc_key_sync=bool(g[10]), lfo_speed=g[11],
            lfo_delay=g[12], lfo_pmd=g[13], lfo_amd=g[14], lfo_sync=bool(g[15]),
            lfo_wave=g[16], pms=g[17], transpose=g[18] - 24,
            name=bytes(b[145:155]).decode("ascii", "replace").rstrip(),
        )

    @classmethod
    def from_vmem(cls, v: bytes) -> "Voice":
        return cls.from_vced(vmem_to_vced(v))

    def to_vmem(self) -> bytes:
        return vced_to_vmem(self.to_vced())

    def to_sysex(self, channel: int = 1) -> bytes:
        """Single-voice dump. `channel` is 1..16, matching the FM1 track input channel."""
        if not 1 <= channel <= 16:
            raise ValueError("channel must be 1..16")
        data = self.to_vced()
        return bytes([0xF0, 0x43, channel - 1, 0x00, 0x01, 0x1B, *data, checksum(data), 0xF7])

    # ---------------- JSON form ----------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "algorithm": self.algorithm,
            "feedback": self.feedback,
            "osc_key_sync": self.osc_key_sync,
            "transpose": self.transpose,
            "pitch_eg": {"rates": list(self.pitch_rates), "levels": list(self.pitch_levels)},
            "lfo": {"wave": WAVES[self.lfo_wave], "speed": self.lfo_speed, "delay": self.lfo_delay,
                    "pmd": self.lfo_pmd, "amd": self.lfo_amd, "sync": self.lfo_sync, "pms": self.pms},
            "operators": [op.to_dict() for op in self.ops],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any], warn: list[str] | None = None) -> "Voice":
        """Lenient parse: out-of-range values are clamped and reported in `warn`."""
        warn = [] if warn is None else warn
        v = cls()
        v.name = str(d.get("name", "LLM VOICE"))[:10]
        v.algorithm = _get(d, "algorithm", 1, 1, 32, warn, "voice")
        v.feedback = _get(d, "feedback", 0, 0, 7, warn, "voice")
        v.osc_key_sync = bool(d.get("osc_key_sync", True))
        v.transpose = _get(d, "transpose", 0, -24, 24, warn, "voice")
        pe = d.get("pitch_eg", {})
        v.pitch_rates = _four(pe.get("rates", v.pitch_rates), 0, 99, warn, "pitch_eg.rates")
        v.pitch_levels = _four(pe.get("levels", v.pitch_levels), 0, 99, warn, "pitch_eg.levels")
        lfo = d.get("lfo", {})
        v.lfo_wave = _enum(lfo.get("wave", "triangle"), WAVES, warn, "lfo.wave")
        v.lfo_speed = _get(lfo, "speed", 35, 0, 99, warn, "lfo")
        v.lfo_delay = _get(lfo, "delay", 0, 0, 99, warn, "lfo")
        v.lfo_pmd = _get(lfo, "pmd", 0, 0, 99, warn, "lfo")
        v.lfo_amd = _get(lfo, "amd", 0, 0, 99, warn, "lfo")
        v.lfo_sync = bool(lfo.get("sync", True))
        v.pms = _get(lfo, "pms", 3, 0, 7, warn, "lfo")
        ops = d.get("operators", [])
        if len(ops) != 6:
            warn.append(f"expected 6 operators, got {len(ops)}; missing ones are silent")
        v.ops = [Operator.from_dict(ops[i] if i < len(ops) else {"level": 0}, warn, f"op{i + 1}")
                 for i in range(6)]
        return v

    def carriers(self) -> tuple[int, ...]:
        return CARRIERS[self.algorithm - 1]


# ---------------- helpers ----------------
def checksum(data: bytes) -> int:
    return (-sum(data)) & 0x7F


def _name_bytes(name: str) -> bytes:
    raw = name.encode("ascii", "replace")[:10]
    return bytes(c if 32 <= c < 127 else 32 for c in raw).ljust(10, b" ")


def vmem_to_vced(b: bytes) -> bytes:
    """Port of groove_fm_unpack (without the op-enable byte)."""
    if len(b) < VMEM_SIZE:
        raise ValueError("VMEM needs 128 bytes")
    p = bytearray(VCED_SIZE)
    for op in range(6):
        v, q = b[op * 17:op * 17 + 17], op * 21
        p[q:q + 11] = v[0:11]
        p[q + 11] = v[11] & 3; p[q + 12] = (v[11] >> 2) & 3
        p[q + 13] = v[12] & 7; p[q + 20] = (v[12] >> 3) & 15
        p[q + 14] = v[13] & 3; p[q + 15] = (v[13] >> 2) & 7; p[q + 16] = v[14]
        p[q + 17] = v[15] & 1; p[q + 18] = (v[15] >> 1) & 31; p[q + 19] = v[16]
    p[126:134] = b[102:110]; p[134] = b[110] & 31
    p[135] = b[111] & 7; p[136] = (b[111] >> 3) & 1
    p[137:141] = b[112:116]; p[141] = b[116] & 1
    p[142] = (b[116] >> 1) & 7; p[143] = (b[116] >> 4) & 7
    p[144:155] = b[117:128]
    for i in range(145):
        lim = OP_MAX[i % 21] if i < 126 else GLOBAL_MAX[i - 126]
        p[i] = min(p[i], lim)
    return bytes(p)


def vced_to_vmem(p: bytes) -> bytes:
    """Port of groove_fm_pack."""
    b = bytearray(VMEM_SIZE)
    for op in range(6):
        q, v = p[op * 21:op * 21 + 21], op * 17
        b[v:v + 11] = q[0:11]
        b[v + 11] = q[11] | (q[12] << 2); b[v + 12] = q[13] | (q[20] << 3)
        b[v + 13] = q[14] | (q[15] << 2); b[v + 14] = q[16]
        b[v + 15] = q[17] | (q[18] << 1); b[v + 16] = q[19]
    b[102:110] = p[126:134]; b[110] = p[134]; b[111] = p[135] | (p[136] << 3)
    b[112:116] = p[137:141]; b[116] = p[141] | (p[142] << 1) | (p[143] << 4)
    b[117:128] = p[144:155]
    return bytes(b)


def parse_sysex(data: bytes) -> list[Voice]:
    """Accept a single-voice dump, a 32-voice bank, or a raw 4096-byte VMEM bank."""
    if len(data) == SINGLE_SYSEX_SIZE and data[:2] == b"\xF0\x43" and data[3:6] == b"\x00\x01\x1B":
        return [Voice.from_vced(data[6:161])]
    if len(data) == BANK_SYSEX_SIZE and data[:2] == b"\xF0\x43" and data[3:6] == b"\x09\x20\x00":
        data = data[6:4102]
    if len(data) % VMEM_SIZE == 0 and len(data) >= VMEM_SIZE:
        return [Voice.from_vmem(data[i:i + VMEM_SIZE]) for i in range(0, len(data), VMEM_SIZE)]
    raise ValueError(f"unrecognised DX7 data ({len(data)} bytes)")


def bank_sysex(voices: list[Voice], channel: int = 1) -> bytes:
    if len(voices) > 32:
        raise ValueError("a bank holds 32 voices")
    vs = list(voices) + [Voice() for _ in range(32 - len(voices))]
    data = b"".join(v.to_vmem() for v in vs)
    return bytes([0xF0, 0x43, channel - 1, 0x09, 0x20, 0x00]) + data + bytes([checksum(data), 0xF7])


def _get(d: dict, key: str, default: int, lo: int, hi: int, warn: list[str], tag: str) -> int:
    raw = d.get(key, default)
    try:
        v = _clamp(raw, lo, hi)
    except (TypeError, ValueError):
        warn.append(f"{tag}.{key}={raw!r} is not a number; using {default}")
        return default
    if float(raw) != v:
        warn.append(f"{tag}.{key}={raw} clamped to {v}")
    return v


def _four(seq: Any, lo: int, hi: int, warn: list[str], tag: str) -> list[int]:
    seq = list(seq) if isinstance(seq, (list, tuple)) else []
    if len(seq) != 4:
        warn.append(f"{tag} needs 4 values, got {len(seq)}")
        seq = (seq + [seq[-1] if seq else 99] * 4)[:4]
    out = []
    for i, x in enumerate(seq):
        out.append(_get({"v": x}, "v", 99, lo, hi, warn, f"{tag}[{i}]"))
    return out


def _enum(value: Any, names: tuple[str, ...], warn: list[str], tag: str) -> int:
    if isinstance(value, int) and 0 <= value < len(names):
        return value
    s = str(value).lower().replace(" ", "_").replace("-", "_").lstrip("_")
    for i, n in enumerate(names):
        if s == n.replace("-", "_").lstrip("_") or str(value).lower() == n:
            return i
    warn.append(f"{tag}={value!r} unknown; using {names[0]}")
    return 0
