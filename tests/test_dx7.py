import json

import pytest

from fm1 import factory
from fm1.dx7 import (BANK_SYSEX_SIZE, CARRIERS, SINGLE_SYSEX_SIZE, Voice, bank_sysex, parse_sysex,
                     vced_to_vmem, vmem_to_vced)
from fm1.mutate import mutate


def firmware_accepts(m: bytes) -> bool:
    """Mirror of fm1_app_sysex + groove_transfer_poll's DX7 branch in fm1_open app/transfer.c."""
    n = len(m)
    if n != 163 or m[0] != 0xF0 or m[-1] != 0xF7:
        return False
    if not (m[1] == 0x43 and m[2] < 16 and m[3] == 0 and m[4] == 1 and m[5] == 27):
        return False
    if any(b >= 128 for b in m[1:-1]):
        return False
    return sum(m[6:162]) & 127 == 0


def test_factory_has_128_voices():
    vs = factory.voices()
    assert len(vs) == 128 and vs[0].name == "PIANO 1"


@pytest.mark.parametrize("i", range(128))
def test_factory_roundtrip(i):
    v = factory.voices()[i]
    assert Voice.from_vced(v.to_vced()).to_vced() == v.to_vced()
    assert Voice.from_dict(json.loads(json.dumps(v.to_dict()))).to_vced() == v.to_vced()
    assert vmem_to_vced(vced_to_vmem(v.to_vced())) == v.to_vced()


@pytest.mark.parametrize("ch", [1, 2, 10, 16])
def test_single_sysex_is_accepted(ch):
    m = factory.voices()[4].to_sysex(ch)
    assert len(m) == SINGLE_SYSEX_SIZE and m[2] == ch - 1
    assert firmware_accepts(m)
    assert parse_sysex(m)[0].to_vced() == factory.voices()[4].to_vced()


def test_corrupt_checksum_rejected():
    m = bytearray(Voice().to_sysex())
    m[-2] ^= 1
    assert not firmware_accepts(bytes(m))


def test_bank_roundtrip():
    vs = list(factory.voices()[:32])
    b = bank_sysex(vs)
    assert len(b) == BANK_SYSEX_SIZE
    assert [v.name for v in parse_sysex(b)] == [v.name for v in vs]


def test_lenient_dict_clamps_and_warns():
    warn = []
    v = Voice.from_dict({"name": "too long a name", "algorithm": 40, "operators": [{"level": 150, "detune": 9}]}, warn)
    assert v.algorithm == 32 and v.ops[0].level == 99 and v.ops[0].detune == 7 and len(v.name) == 10
    assert len(warn) >= 3
    assert firmware_accepts(v.to_sysex())


def test_carrier_table_shape():
    assert len(CARRIERS) == 32 and CARRIERS[31] == (1, 2, 3, 4, 5, 6)


def test_mutate_keeps_carrier_levels_and_validity():
    v = factory.find("PIANO 1")
    m = mutate(v, 0.6, seed=1)
    for c in v.carriers():
        assert m.ops[c - 1].level == v.ops[c - 1].level
    assert m.to_vced() != v.to_vced()
    assert firmware_accepts(m.to_sysex())
