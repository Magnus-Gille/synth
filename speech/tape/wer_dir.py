"""Score every audio file in a directory with KB-Whisper (whisper-cli, on the Mac) against text.txt.

  python3 wer_dir.py DIR [--model ~/ane-bench/models/kb-large-q5_0.bin] [--ref text.txt]
Writes DIR/wer.json: {file: {"wer": %, "hyp": "..."}} (lowercased, no punctuation, 30->trettio).
"""
import argparse, json, pathlib, re, subprocess, tempfile


def norm(s):
    s = s.lower().replace("30", "trettio")
    return re.sub(r"[^\wåäöé ]+", " ", s).split()


def wer(ref, hyp):
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return 100.0 * d[len(hyp)] / max(1, len(ref))


ap = argparse.ArgumentParser()
ap.add_argument("dir")
ap.add_argument("--model", default=str(pathlib.Path.home() / "ane-bench/models/kb-large-q5_0.bin"))
ap.add_argument("--ref", default=str(pathlib.Path(__file__).with_name("text.txt")))
a = ap.parse_args()
ref = norm(pathlib.Path(a.ref).read_text())
out = {}
for f in sorted(pathlib.Path(a.dir).iterdir()):
    if f.suffix not in (".wav", ".m4a"):
        continue
    with tempfile.TemporaryDirectory() as d:
        w = pathlib.Path(d) / "a.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(f), "-ac", "1", "-ar", "16000", str(w)], check=True)
        r = subprocess.run(["whisper-cli", "-m", a.model, "-l", "sv", "-nt", "-f", str(w)], capture_output=True, text=True)
    hyp = " ".join(r.stdout.split())
    out[f.name] = {"wer": round(wer(ref, norm(hyp)), 1), "hyp": hyp}
    print(f"{out[f.name]['wer']:6.1f}  {f.name}", flush=True)
(pathlib.Path(a.dir) / "wer.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
