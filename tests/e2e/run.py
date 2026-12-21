"""Layer 4: a full voice call through our page, with Chrome using a WAV file as the microphone.

Prereqs (two terminals):  uv run bot.py -t daily      and      cd web && npx vite
Usage:  uv run python tests/e2e/run.py happy|correction [--url http://localhost:5173/] [--headed]

The scenario WAV is stitched from tests/e2e/audio/*.wav with silences timed so lines land
while the agent is working (a barge-in for "correction"). Chrome loops the file, so the
stitched audio ends with a long silence. Pass/fail: transcript on the page + record in EspoCRM.
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
import time
import wave
from pathlib import Path

from playwright.async_api import async_playwright

from agent.browser.chromium import ChromiumBackend
from agent.browser.espocrm import EspoCRM
from agent.config import load_settings

AUDIO = Path(__file__).parent / "audio"
RATE = 16000

# (wav name or None for silence, seconds of silence after)
SCENARIOS = {
    "happy": {"script": [(None, 50), ("go_ahead", 115), ("save", 30), ("goodbye", 60)],
              "expect_first": "Jane", "expect_last": "Doe"},
    "status": {"script": [(None, 50), ("go_ahead", 1), ("status", 35), ("save", 30), ("goodbye", 60)],
               "expect_first": "Jane", "expect_last": "Doe"},
    "correction": {"script": [(None, 50), ("go_ahead", 6), ("janet", 40), ("save", 30), ("goodbye", 60)],
                   "expect_first": "Janet", "expect_last": "Doe"},
}


def stitch(script: list[tuple[str | None, float]]) -> Path:
    frames = b""
    for name, silence in script:
        if name:
            with wave.open(str(AUDIO / f"{name}.wav"), "rb") as w:
                frames += w.readframes(w.getnframes())
        frames += b"\x00\x00" * int(RATE * silence)
    out = Path(tempfile.gettempdir()) / f"cedric_e2e_{int(time.time())}.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(frames)
    return out


async def main(name: str, url: str, headed: bool):
    sc = SCENARIOS[name]
    wav = stitch(sc["script"])
    total = sum(s for _, s in sc["script"]) + 20
    started = time.time()
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=not headed, args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={wav}", "--autoplay-policy=no-user-gesture-required",
        ])
        page = await browser.new_page(viewport={"width": 1440, "height": 860})
        await page.goto(url)
        await page.click("#start-btn")
        await page.wait_for_selector("#bot-video.live", timeout=150_000)
        print(f"video live after {time.time() - started:.1f}s")
        deadline = time.time() + total
        sound = {"tracks": 0, "playing": False}
        while time.time() < deadline:
            await asyncio.sleep(5)
            if not sound["playing"]:
                sound = await page.evaluate("""() => { const a = document.getElementById('bot-audio');
                    return {tracks: a.srcObject ? a.srcObject.getAudioTracks().length : 0, playing: !!a.srcObject && !a.paused}; }""")
            if await page.locator("#ended:not([hidden])").count():
                break
        print("bot audio heard:", sound)
        lines = await page.locator("#transcript .line").all_inner_texts()
        await page.screenshot(path=str(Path(tempfile.gettempdir()) / f"cedric_e2e_{name}.png"))
        await browser.close()
    print("\n".join(lines))

    # Check EspoCRM for a contact created since the run started.
    s = load_settings()
    backend = ChromiumBackend(s)
    crm = EspoCRM(await backend.start(), s.espo_url, point_delay=0)
    await crm.login()
    status, body = await crm.api(
        "Contact?orderBy=createdAt&order=desc&maxSize=10&select=id,firstName,lastName,createdAt,accountName")
    await backend.close()
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(started))  # EspoCRM createdAt is UTC
    recent = [c for c in body.get("list", []) if c["firstName"] == sc["expect_first"]
              and c["lastName"] == sc["expect_last"] and c["createdAt"] >= since]
    ok = bool(recent)
    print(f"\nRESULT {name}: {'PASS' if ok else 'FAIL'}  record={recent[0]['id'] if recent else None}")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=SCENARIOS)
    ap.add_argument("--url", default="http://localhost:5173/")
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    asyncio.run(main(a.scenario, a.url, a.headed))
