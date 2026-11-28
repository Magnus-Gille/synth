"""Text -> DX7 patch through any OpenAI-compatible endpoint (local by default).

Config via env:
  FM1_LLM_BASE_URL  default http://localhost:11434/v1   (Ollama; LM Studio: :1234/v1)
  FM1_LLM_MODEL     default qwen3:8b
  FM1_LLM_API_KEY   optional bearer token (for endpoints that require one)
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

from . import factory
from .dx7 import CARRIERS, FEEDBACK_OP, Voice

SYSTEM = """You are a Yamaha DX7 sound designer. Turn the user's description into ONE DX7 voice.
Reply with a single JSON object and nothing else, using exactly this shape:
{"name": "<=10 chars, uppercase",
 "algorithm": 1-32, "feedback": 0-7, "osc_key_sync": bool, "transpose": -24..24,
 "pitch_eg": {"rates":[4 x 0-99], "levels":[4 x 0-99, 50 = no pitch change]},
 "lfo": {"wave": "triangle|saw_down|saw_up|square|sine|sample_hold", "speed":0-99, "delay":0-99,
         "pmd":0-99, "amd":0-99, "sync": bool, "pms":0-7},
 "operators": [6 objects, OP1 first:
   {"level":0-99, "coarse":0-31, "fine":0-99, "detune":-7..7, "mode":"ratio|fixed",
    "eg":{"rates":[4 x 0-99], "levels":[4 x 0-99]}, "velocity":0-7, "rate_scaling":0-7, "ams":0-3,
    "scaling":{"break_point":0-99, "left_depth":0-99, "right_depth":0-99,
               "left_curve":"-lin|-exp|+exp|+lin", "right_curve":"-lin|-exp|+exp|+lin"}}]}

DX7 facts you must respect:
- Carriers are heard; modulators shape the timbre of what they feed. Carrier sets per algorithm:
{carriers}
- Feedback applies to one operator per algorithm: {feedback}
- EG: rates 99 = instant, low = slow. levels[0..2] are attack/decay/sustain targets, levels[3] is release target (usually 0).
  Percussive sounds: carrier levels like [99, 80, 0, 0] with fast rates; sustained: sustain level > 0.
- Modulator output level sets brightness: 0-50 subtle, 60-80 clear, 85-99 harsh/metallic.
- Integer coarse ratios (1,2,3,4) are harmonic; ratios like 3.5 (coarse 3, fine 50) or 14 are bell/metallic.
- Bright attack that mellows = modulator EG decaying faster than the carrier EG.
- Detune +-1..3 between paired carriers gives chorus/width.
- Keep at least one carrier at level 90-99 so the voice is audible.

Here are real factory voices from this instrument in the same JSON format, for calibration:
{examples}
"""


def _table() -> tuple[str, str]:
    car = "; ".join(f"{i + 1}:{','.join(map(str, c))}" for i, c in enumerate(CARRIERS))
    fb = "; ".join(f"{i + 1}:OP{op}" for i, op in enumerate(FEEDBACK_OP))
    return car, fb


def build_messages(description: str, n_examples: int = 3) -> list[dict]:
    car, fb = _table()
    examples = "\n".join(json.dumps(v.to_dict(), separators=(",", ":"))
                         for v in factory.nearest(description, n_examples))
    system = SYSTEM.replace("{carriers}", car).replace("{feedback}", fb).replace("{examples}", examples)
    return [{"role": "system", "content": system},
            {"role": "user", "content": f"Sound: {description}"}]


def _chat(messages: list[dict], model: str, base_url: str, api_key: str | None, timeout: float) -> str:
    body = {"model": model, "messages": messages, "temperature": 0.7,
            "response_format": {"type": "json_object"}}
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {api_key}"} if api_key else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)["choices"][0]["message"]["content"]


def extract_json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # reasoning models
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in model reply")
    return json.loads(text[start:end + 1])


def design(description: str, model: str | None = None, base_url: str | None = None,
           api_key: str | None = None, timeout: float = 180.0) -> tuple[Voice, list[str], dict]:
    model = model or os.environ.get("FM1_LLM_MODEL", "qwen3:8b")
    base_url = base_url or os.environ.get("FM1_LLM_BASE_URL", "http://localhost:11434/v1")
    api_key = api_key or os.environ.get("FM1_LLM_API_KEY")
    messages = build_messages(description)
    last_error: Exception | None = None
    for _ in range(2):
        reply = _chat(messages, model, base_url, api_key, timeout)
        try:
            raw = extract_json(reply)
            warnings: list[str] = []
            voice = Voice.from_dict(raw, warnings)
            if max(voice.ops[c - 1].level for c in voice.carriers()) < 60:
                warnings.append("all carriers were quiet; raised OP1 to 99")
                voice.ops[voice.carriers()[0] - 1].level = 99
            return voice, warnings, raw
        except (ValueError, json.JSONDecodeError) as e:
            last_error = e
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": f"That was not valid JSON ({e}). Reply with the JSON object only."}]
    raise RuntimeError(f"model did not return a usable patch: {last_error}")
