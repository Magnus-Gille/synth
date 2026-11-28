"""fm1 command line."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from . import __version__, factory
from .dx7 import Voice, bank_sysex
from .loader import load_voice

PATCH_DIR = Path("patches")


def load(path: str) -> Voice:
    return load_voice(path)


def save(voice: Voice, stem: str, extra: dict | None = None) -> Path:
    PATCH_DIR.mkdir(exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:40] or "patch"
    path = PATCH_DIR / f"{slug}.json"
    n = 2
    while path.exists():
        path = PATCH_DIR / f"{slug}-{n}.json"; n += 1
    data = voice.to_dict()
    if extra:
        data["_meta"] = extra
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    path.with_suffix(".syx").write_bytes(voice.to_sysex())
    return path


def push(voice: Voice, args) -> None:
    if args.dry_run:
        print(f"  (dry run) {len(voice.to_sysex())}-byte SysEx for '{voice.name}' on channel {args.channel}")
        return
    from . import midi
    port = midi.send_sysex(voice.to_sysex(args.channel), args.port)
    print(f"  sent '{voice.name}' to {port}, channel {args.channel}")
    if args.play:
        midi.audition(args.port, args.channel)


def summary(v: Voice) -> str:
    ops = []
    for i, op in enumerate(v.ops, 1):
        role = "C" if i in v.carriers() else "m"
        freq = f"fixed {op.coarse}/{op.fine}" if op.fixed else f"x{op.ratio:g}"
        ops.append(f"OP{i}{role} L{op.level:<2} {freq}")
    return f"'{v.name}'  alg {v.algorithm}  fb {v.feedback}\n  " + "\n  ".join(ops)


def _speak(args, ap) -> None:
    try:
        from . import speak
    except ImportError as e:
        raise SystemExit(f"error: {e}")
    if not args.wav and not args.text:
        ap.error("speak: give TEXT or --wav FILE")
    if not 1 <= args.channel <= 16:
        ap.error("speak: --channel must be 1-16")
    tmp = None
    try:
        if args.wav:
            wav = Path(args.wav)
        else:
            wav = tmp = speak.tts(args.text, args.tts_voice, args.rate)
        x, sr = speak.read_wav(wav)
        if args.save_wav:
            if tmp is not None:
                shutil.copyfile(tmp, args.save_wav)
                print(f"saved {args.save_wav}")
            else:
                print("note: --save-wav ignored with --wav", file=sys.stderr)
    except (RuntimeError, ValueError, OSError) as e:
        raise SystemExit(f"error: {e}")
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    frames = speak.analyse(x, sr, hop=args.hop, notes=args.notes)
    events = speak.schedule(frames, args.hop, args.threshold)
    n_on = sum(1 for e in events if e[1] == "on")
    active = sum(1 for f in frames if f)
    print(f"{len(x) / sr:.2f} s audio, {len(frames)} frames ({active} non-empty), hop {args.hop} s, "
          f"up to {args.notes} notes/frame, threshold {args.threshold} dB")
    print(f"{len(events)} note events ({n_on} on), duration {len(frames) * args.hop:.2f} s, channel {args.channel}")
    if args.dry_run:
        for k, f in enumerate(frames[:5]):
            print(f"  frame {k} t={k * args.hop:.2f}s: " + " ".join(f"{n}@{speak.velocity(a)}" for n, a in f))
        return
    speak.play(events, args.port, args.channel, send_voice=not args.no_voice)
    print("done")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="fm1", description="Describe a sound, get a DX7 patch on the M-VAVE FM-1.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def midi_args(p):
        p.add_argument("--port", help="MIDI output name fragment (default: first containing 'FM')")
        p.add_argument("-c", "--channel", type=int, default=1, help="FM-1 track input channel (default 1 = track 1)")
        p.add_argument("--play", action="store_true", help="play a short audition after sending")
        p.add_argument("-n", "--dry-run", action="store_true", help="build the SysEx but do not send")

    sub.add_parser("ports", help="list MIDI outputs")

    p = sub.add_parser("factory", help="list or show factory voices")
    p.add_argument("voice", nargs="?", help="number 1-128 or name")

    p = sub.add_parser("say", help="text description -> patch (via local LLM) -> FM-1")
    p.add_argument("description", help="the sound, in any language; '-' reads stdin (e.g. from Sagascript)")
    p.add_argument("--model"); p.add_argument("--base-url")
    p.add_argument("--show-prompt", action="store_true", help="print the prompt and exit")
    midi_args(p)

    p = sub.add_parser("send", help="send a .json/.syx patch, or a factory voice by number/name")
    p.add_argument("patch"); midi_args(p)

    p = sub.add_parser("mutate", help="random variation of a patch")
    p.add_argument("patch"); p.add_argument("-a", "--amount", type=float, default=0.3)
    p.add_argument("--seed", type=int); midi_args(p)

    p = sub.add_parser("play", help="play a multi-track song (.json) on the FM-1")
    p.add_argument("song")
    p.add_argument("--port", help="MIDI output name fragment (default: first containing 'FM')")
    p.add_argument("--bpm", type=float, help="override the song tempo")
    p.add_argument("--loop", type=int, help="play the whole song N times")
    p.add_argument("--no-voices", action="store_true", help="do not send the tracks' voices first")
    p.add_argument("-n", "--dry-run", action="store_true", help="print the summary but open no MIDI port")

    p = sub.add_parser("speak", help="make the synth 'speak' (speaking-piano method: text -> say -> sine notes)")
    p.add_argument("text", nargs="?", help="text to speak (macOS `say`); optional with --wav")
    p.add_argument("--wav", help="analyse this WAV instead of running text-to-speech")
    p.add_argument("--tts-voice", default="Alva", help="macOS voice (default Alva, Swedish)")
    p.add_argument("--rate", type=int, help="speech rate in words per minute")
    p.add_argument("--notes", type=int, default=8, help="strongest semitone bins per frame (default 8)")
    p.add_argument("--hop", type=float, default=0.03, help="frame step in seconds (default 0.03)")
    p.add_argument("--threshold", type=float, default=0.0,
                   help="keep a held note unless its level moves more than this many dB (0 = retrigger every frame)")
    p.add_argument("-c", "--channel", type=int, default=1, help="FM-1 track input channel (default 1)")
    p.add_argument("--port", help="MIDI output name fragment (default: first containing 'FM')")
    p.add_argument("--no-voice", action="store_true", help="do not send the sine voice first")
    p.add_argument("--save-wav", help="keep the text-to-speech WAV at this path")
    p.add_argument("-n", "--dry-run", action="store_true", help="print frames/events/duration, open no MIDI port")

    p = sub.add_parser("bank", help="bundle up to 32 patches into one DX7 bank .syx")
    p.add_argument("out"); p.add_argument("patches", nargs="+")

    args = ap.parse_args(argv)

    if args.cmd == "ports":
        from . import midi
        for n in midi.outputs():
            print(n)
    elif args.cmd == "factory":
        if args.voice:
            v = factory.find(args.voice)
            print(json.dumps(v.to_dict(), indent=2))
        else:
            for i, v in enumerate(factory.voices(), 1):
                print(f"{i:3}  {v.name:<10}  alg {v.algorithm}")
    elif args.cmd == "say":
        from . import llm
        text = sys.stdin.read().strip() if args.description == "-" else args.description
        if args.show_prompt:
            for m in llm.build_messages(text):
                print(f"--- {m['role']} ---\n{m['content']}")
            return
        print(f"designing: {text!r}")
        voice, warnings, raw = llm.design(text, args.model, args.base_url)
        for w in warnings:
            print(f"  warning: {w}", file=sys.stderr)
        path = save(voice, text, {"description": text, "model": args.model or "env/default"})
        print(summary(voice)); print(f"  saved {path} (+ .syx)")
        push(voice, args)
    elif args.cmd == "send":
        v = load(args.patch); print(summary(v)); push(v, args)
    elif args.cmd == "mutate":
        from .mutate import mutate
        v = mutate(load(args.patch), args.amount, args.seed)
        path = save(v, Path(args.patch).stem + "-mut")
        print(summary(v)); print(f"  saved {path}"); push(v, args)
    elif args.cmd == "play":
        from . import song as songmod
        try:
            sg = songmod.load_song(args.song)
            if args.bpm is not None:
                sg = songmod.with_bpm(sg, args.bpm)
        except songmod.SongError as e:
            raise SystemExit(f"error: {e}")
        print(songmod.describe(sg, args.loop))
        if not args.dry_run:
            songmod.play(sg, args.port, send_voices=not args.no_voices, loops=args.loop)
    elif args.cmd == "speak":
        _speak(args, ap)
    elif args.cmd == "bank":
        voices = [load(p) for p in args.patches]
        Path(args.out).write_bytes(bank_sysex(voices))
        print(f"wrote {args.out} with {len(voices)} voices")


if __name__ == "__main__":
    main()
