"""Generate the visitor's lines for layer-4 runs as 16 kHz mono WAVs (run once; files are committed).

Each file starts with silence so the line lands while the agent is talking (barge-in).
Usage: uv run python tests/e2e/make_audio.py
"""

import json
import os
import urllib.error
import urllib.request
import wave
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
OUT = Path(__file__).parent / "audio"
RATE = 16000
# A different voice from the agent's, so transcripts are easy to tell apart.
VISITOR_VOICE = os.environ.get("E2E_VISITOR_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")  # ElevenLabs premade "Rachel"

LINES = {
    "go_ahead": (1.0, "Sounds good, go ahead."),
    "janet": (6.0, "Wait, actually make the first name Janet, not Jane."),
    "save": (1.0, "Yes, save it."),
    "status": (5.0, "Hang on, what have you done so far? Is it saved?"),
    "goodbye": (1.0, "That's all, thanks. Goodbye."),
}


def synth(text: str) -> bytes:
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{VISITOR_VOICE}?output_format=pcm_{RATE}"
    body = json.dumps({"text": text, "model_id": "eleven_flash_v2_5"}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (lead_silence, text) in LINES.items():
        path = OUT / f"{name}.wav"
        if path.exists():
            print("exists", path.name)
            continue
        try:
            pcm = synth(text)
        except urllib.error.HTTPError as e:
            print("FAILED", name, e.code, e.read()[:200])
            return
        silence = b"\x00\x00" * int(RATE * lead_silence)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(silence + pcm + b"\x00\x00" * RATE)
        print("wrote", path.name, f"{len(pcm) / 2 / RATE:.1f}s speech")


if __name__ == "__main__":
    main()
