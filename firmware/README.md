# FM1 Open firmware — built without Windows

```
firmware/build.sh                       # upstream fm1_open @ pinned commit
FM1_OPEN_DIR=~/repos/fm1_open firmware/build.sh   # your own fork
```

- **Mac:** needs Docker (Docker Desktop, OrbStack or colima). The build runs in a
  `linux/amd64` Debian container under Rosetta; toolchain and sources are cached in
  the `fm1-cache` volume.
- **x86-64 Linux**: runs natively, caches in `~/.cache/fm1`.
- Output: `firmware/out/FM1_OFFICIAL_OPEN.fwsc` + build reports.

## How

JieLi only ships the PI32v2 compiler for Windows and Linux x86-64. Upstream's
`sdk/Build.ps1` is Windows-only in four ways, all patched by
`port/port_build.py` into `sdk/Build.linux.ps1` (the original stays untouched so
the SDK manifest still verifies):

1. tool names (`clang.exe`, `pi32v2-ld.exe`, `LLVMgold.dll`, …) → found in the Linux toolchain
2. the Windows-toolchain SHA-256 pin → replaced by `linux-toolchain.lock`
   (recorded on first build, enforced after; `FM1_ACCEPT_TOOLCHAIN=1` to re-record)
3. `\` path separators → `[IO.Path]::DirectorySeparatorChar`
4. the "unexpected SDK file" check → ignores `sdk/Build.linux.ps1`

Each edit must match upstream exactly; if fm1_open changes, the port fails
instead of guessing. Everything else — SDK/DSP contract checks, ELF checks,
C# packager — runs unmodified in PowerShell 7.

## Verified so far (2026-11-27, ARM Linux VM with a stub toolchain)
- all pre-compile checks pass on Linux (manifest, SDK payload hashes, DSP contracts)
- reaches the compiler with upstream's exact flags
- `Package.cs` compiles and packages under .NET on Linux

## Not yet verified
- the real JieLi Linux toolchain: binary names (the script prints what it finds
  and stops with a listing if something is missing), clang version vs. the
  Windows 2.5.3 the SDK was built with, LTO gold plugin compatibility with the
  prebuilt `libfm1_engine.a`
- that the image boots. Before flashing: compare with an official build if one
  is available, and keep the workbench's "return to original V15" in reach.
