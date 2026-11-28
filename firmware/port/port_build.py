#!/usr/bin/env python3
"""Make fm1_open's sdk/Build.ps1 run on Linux with JieLi's Linux toolchain.

Writes sdk/Build.linux.ps1 next to the original (which stays untouched, so the
SDK manifest's hash of it still matches) and prints the tool paths it found.

Every edit must match the upstream text exactly the expected number of times;
if fm1_open changes, this fails loudly instead of building something odd.

The upstream script pins the *Windows* toolchain by SHA-256. That check is
replaced by a lock file for the Linux toolchain: the first build records the
hashes, later builds must match them (FM1_ACCEPT_TOOLCHAIN=1 to re-record).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

SEP = "[IO.Path]::DirectorySeparatorChar"

EDITS = [
    # (old, new, expected count)
    ("(Join-Path $bin 'clang.exe')", "$tcClang", 4),
    ("(Join-Path $bin 'pi32v2-ld.exe')", "$tcLd", 1),
    ("(Join-Path $bin 'llvm-nm.exe')", "$tcNm", 1),
    ("(Join-Path $bin 'llvm-objcopy.exe')", "$tcObjcopy", 1),
    ("(Join-Path $bin 'LLVMgold.dll')", "$tcGold", 1),
    ("$bin = Join-Path $Toolchain 'bin'\n",
     "$bin = Join-Path $Toolchain 'bin'\n"
     "# fm1 Linux port: tools come from port_build.py\n"
     "$tcClang = $env:FM1_TC_CLANG; $tcLd = $env:FM1_TC_LD; $tcNm = $env:FM1_TC_NM\n"
     "$tcObjcopy = $env:FM1_TC_OBJCOPY; $tcGold = $env:FM1_TC_GOLD\n"
     "foreach ($t in @($tcClang,$tcLd,$tcNm,$tcObjcopy,$tcGold)) { if (!$t -or !(Test-Path -LiteralPath $t)) { throw \"Linux toolchain tool missing: $t\" } }\n",
     1),
    # Windows toolchain pin -> replaced by linux-toolchain.lock (checked in port_build.py)
    ("if ($manifest.external_toolchain) {", "if ($false -and $manifest.external_toolchain) {", 1),
    # Windows path separators
    ("$full.StartsWith($sdk + '\\', ", f"$full.StartsWith($sdk + {SEP}, ", 1),
    ("'app/synth'))+'\\')", f"'app/synth'))+{SEP})", 1),
    ("$objectDirectory.StartsWith($root + '\\build\\', ",
     f"$objectDirectory.StartsWith((Join-Path $root 'build') + {SEP}, ", 1),
    # our own script lives in sdk/ (it must: $PSScriptRoot is the SDK root)
    ("$relative -ne 'sdk/manifest.json'",
     "$relative -ne 'sdk/manifest.json' -and $relative -ne 'sdk/Build.linux.ps1'", 1),
]

CANDIDATES = {
    "CLANG": ["pi32v2/bin/clang"],
    "LD": ["pi32v2/bin/pi32v2-ld", "pi32v2/bin/ld", "pi32v2/bin/ld.lld", "common/bin/ld"],
    "NM": ["pi32v2/bin/llvm-nm", "common/bin/llvm-nm", "pi32v2/bin/nm", "common/bin/nm"],
    "OBJCOPY": ["pi32v2/bin/llvm-objcopy", "common/bin/llvm-objcopy", "common/bin/objcopy", "pi32v2/bin/objcopy"],
    "GOLD": ["pi32v2/bin/LLVMgold.so", "pi32v2/lib/LLVMgold.so", "lib/LLVMgold.so", "common/lib/LLVMgold.so"],
}


def find_tools(tc: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for key, rels in CANDIDATES.items():
        for rel in rels:
            if (tc / rel).is_file():
                found[key] = tc / rel
                break
        else:
            if key == "GOLD":  # anywhere in the toolchain
                hits = sorted(tc.rglob("LLVMgold*.so"))
                if hits:
                    found[key] = hits[0]
    missing = [k for k in CANDIDATES if k not in found]
    if missing:
        listing = "\n".join(f"  {p.relative_to(tc)}" for d in ("pi32v2/bin", "pi32v2/lib", "common/bin")
                            if (tc / d).is_dir() for p in sorted((tc / d).iterdir()))
        sys.exit(f"port_build: toolchain at {tc} lacks {', '.join(missing)}.\nWhat is there:\n{listing}\n"
                 "Paste this to Claude to extend CANDIDATES.")
    return found


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_lock(tools: dict[str, Path], tc: Path, lock: Path) -> dict:
    version = subprocess.run([str(tools["CLANG"]), "--version"], capture_output=True, text=True).stdout.strip()
    current = {"clang_version": version,
               "files": {str(p.relative_to(tc)): sha(p) for p in tools.values()}}
    if lock.exists() and not os.environ.get("FM1_ACCEPT_TOOLCHAIN"):
        pinned = json.loads(lock.read_text())
        if pinned["files"] != current["files"]:
            sys.exit(f"port_build: Linux toolchain differs from {lock}.\n"
                     f"pinned:  {json.dumps(pinned['files'], indent=1)}\n"
                     f"current: {json.dumps(current['files'], indent=1)}\n"
                     "If the change is intended: FM1_ACCEPT_TOOLCHAIN=1")
        print(f"port_build: toolchain matches {lock.name}")
    else:
        lock.write_text(json.dumps(current, indent=2) + "\n")
        print(f"port_build: recorded toolchain in {lock} — commit it")
    if "4.0.1" not in version:
        print(f"port_build: WARNING upstream expects clang 4.0.1, got: {version.splitlines()[0] if version else '?'}")
    return current


def port_script(tree: Path) -> Path:
    src = (tree / "sdk" / "Build.ps1").read_text()
    out = src
    for old, new, n in EDITS:
        got = out.count(old)
        if got != n:
            sys.exit(f"port_build: expected {n}x {old!r} in Build.ps1, found {got}. Upstream changed; update EDITS.")
        out = out.replace(old, new)
    import re
    leftovers = re.findall(r"Join-Path \$bin '[^']*\.(?:exe|dll)'", out)
    if leftovers:
        sys.exit(f"port_build: Windows tool paths remain in Build.linux.ps1: {leftovers}")
    dest = tree / "sdk" / "Build.linux.ps1"
    dest.write_text(out)
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("tree", type=Path, help="copy of fm1_open to build in")
    ap.add_argument("--toolchain", type=Path, help="JieLi Linux toolchain root (has pi32v2/bin/clang)")
    ap.add_argument("--lock", type=Path)
    ap.add_argument("--env-file", type=Path, help="write FM1_TC_* exports here")
    ap.add_argument("--script-only", action="store_true", help="only write Build.linux.ps1 (for tests)")
    a = ap.parse_args()
    dest = port_script(a.tree)
    print(f"port_build: wrote {dest}")
    if a.script_only:
        return
    tools = find_tools(a.toolchain)
    for k, p in tools.items():
        print(f"  {k:8} {p.relative_to(a.toolchain)}")
    report = check_lock(tools, a.toolchain, a.lock)
    if a.env_file:
        a.env_file.write_text("".join(f"export FM1_TC_{k}='{p}'\n" for k, p in tools.items()))
    (a.tree / "toolchain-report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
