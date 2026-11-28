"""Extract the M-VAVE V15 factory DX7 bank from an fm1_open checkout.

    python tools/extract_factory.py /path/to/fm1_open

Writes src/fm1/data/factory_v15.vmem (128 voices x 128 bytes). The bank is
Apache-2.0 per fm1_open's THIRD_PARTY.md; see NOTICE.
"""
import hashlib
import re
import sys
from pathlib import Path

EXPECTED = "ecad0b8620f9d784d46c8da1e3c5de02c40214649ed8dec218026431046aad25"


def decode(packed: list[int]) -> bytes:
    out = bytearray()
    i = 0
    while i < len(packed):
        tok = packed[i]; i += 1
        if tok < 128:
            out.append(tok)
            continue
        low = packed[i]; i += 1
        dist = low & 127
        if low & 128:
            dist |= packed[i] << 7; i += 1
        for _ in range(tok - 128 + 3):
            out.append(out[-dist])
    return bytes(out)


def main() -> None:
    src = Path(sys.argv[1]) / "app" / "fm_factory.inc"
    body = src.read_text().split("{", 1)[1].split("}", 1)[0]
    raw = decode([int(x) for x in re.findall(r"\d+", body)])
    digest = hashlib.sha256(raw).hexdigest()
    if digest != EXPECTED or len(raw) != 128 * 128:
        sys.exit(f"unexpected bank: {len(raw)} bytes, sha256 {digest}")
    dest = Path(__file__).resolve().parents[1] / "src" / "fm1" / "data" / "factory_v15.vmem"
    dest.write_bytes(raw)
    print(f"wrote {dest} ({len(raw)} bytes, sha256 ok)")


if __name__ == "__main__":
    main()
