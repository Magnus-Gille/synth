"""Compare our VMEM<->VCED with the real C code from fm1_open (app/fm_library.c).

Set FM1_OPEN_DIR to a checkout of https://github.com/m-vave/fm1_open; skipped otherwise.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from fm1 import factory
from fm1.dx7 import vced_to_vmem, vmem_to_vced

FM1_OPEN = os.environ.get("FM1_OPEN_DIR")
pytestmark = pytest.mark.skipif(not FM1_OPEN or not shutil.which("cc"), reason="needs FM1_OPEN_DIR and a C compiler")


def _extract(src: str, start: str) -> str:
    i = src.index(start)
    depth, j = 0, src.index("{", i)
    while True:
        depth += {"{": 1, "}": -1}.get(src[j], 0)
        j += 1
        if depth == 0:
            return src[i:j]


@pytest.fixture(scope="module")
def ref(tmp_path_factory):
    src = (Path(FM1_OPEN) / "app" / "fm_library.c").read_text()
    tables = "\n".join(re.findall(r"static FM1_DSP_DATA const uint8_t (?:op|global)_max\[\d+\]=\{[^}]*\};", src))
    code = "\n".join([
        "#include <stdint.h>\n#include <stdio.h>\n#include <string.h>",
        "#define FM1_DSP_CODE\n#define FM1_DSP_DATA",
        tables,
        _extract(src, "FM1_DSP_CODE void groove_fm_unpack"),
        _extract(src, "void groove_fm_pack"),
        """int main(void){uint8_t b[128],p[156],o[128];
        while(fread(b,1,128,stdin)==128){groove_fm_unpack(p,b);groove_fm_pack(o,p);
        fwrite(p,1,156,stdout);fwrite(o,1,128,stdout);}return 0;}""",
    ])
    d = tmp_path_factory.mktemp("ref")
    (d / "ref.c").write_text(code)
    subprocess.run(["cc", "-O1", "-o", str(d / "ref"), str(d / "ref.c")], check=True)
    return d / "ref"


def test_unpack_and_pack_match_firmware(ref):
    raw = (Path(factory.__file__).parent / "data" / "factory_v15.vmem").read_bytes()
    out = subprocess.run([str(ref)], input=raw, capture_output=True, check=True).stdout
    assert len(out) == 128 * (156 + 128)
    for i in range(128):
        chunk = out[i * 284:(i + 1) * 284]
        c_vced, c_vmem = chunk[:155], chunk[156:284]
        assert chunk[155] == 63
        ours = vmem_to_vced(raw[i * 128:(i + 1) * 128])
        assert ours == c_vced, f"voice {i + 1} unpack differs"
        assert vced_to_vmem(ours) == c_vmem, f"voice {i + 1} pack differs"
