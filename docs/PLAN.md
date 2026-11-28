# Plan

## Facts established (from m-vave/fm1_open, 2026-11-27)

- FM1 Open V14 accepts a DX7 single-voice SysEx (`F0 43 0n 00 01 1B`, 163 bytes,
  standard checksum) at runtime and imports it into every non-OFF track whose
  input channel is n (`app/transfer.c`). Op-enable is forced to all-on.
- 32-voice bank import/export goes through the workbench, not runtime MIDI.
- Upstream firmware builds target Windows + JieLi toolchain 2.5.3. JieLi also ships
  a Linux x86-64 toolchain (Felucca builds with it). `firmware/build.sh` ports the
  build: native on x86-64 Linux, Docker (linux/amd64) on the Mac.
- The web simulator (`tools/Build-Web.ps1`) compiles the same DSP C sources to
  WASI — usable for offline rendering without hardware.

## Step 1 — say the sound (done: v0.1)
- [x] DX7 VCED/VMEM/SysEx model, parity-tested against firmware C
- [x] factory bank as calibration examples
- [x] `fm1 say / send / mutate / bank` over an OpenAI-compatible endpoint
- [ ] first real run on the device (flash FM1 Open, `fm1 ports`, `fm1 send 1 --play`)
- [ ] check whether stock V15/V16 accepts the same dump
- [ ] pick default model after trying 2–3 on a local inference box
  - 2026-11-27, zero-shot (no factory examples): qwen35-122b-a10b and qwen3-30b-instruct
    both returned valid JSON but unusable voices (silent carriers, decay rate 0).
    Few-shot examples are not optional; re-test with the full prompt.

## Step 2 — firmware
- [x] Linux/Docker port of the build (`firmware/build.sh`), dry-run verified
- [ ] first real build with JieLi's Linux toolchain (Mac Docker or a Linux x86-64 box)
- [ ] reference: compare against a Windows-toolchain build of the same commit
- [ ] a "mutate" key on the device, reusing the same rules as `mutate.py`
- [ ] SysEx ack back to the host so `fm1 say` knows the import landed

## Step 3 — evaluate / fine-tune
- [ ] offline render: build the DSP from web/synth natively (gcc) → WAV per patch
- [ ] blind test: LLM patch vs. random patch vs. nearest factory voice
- [ ] dataset: named public DX7 banks → (name, params) pairs → small adapter
