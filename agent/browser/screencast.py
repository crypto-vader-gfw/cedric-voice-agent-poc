"""Chrome screencast → raw RGB video frames for the Daily transport (spec §6.5).

Chrome sends a JPEG only when the page repaints; each must be acked before the next.
Decoding runs in a worker thread, only the newest frame is kept, and the rate is capped,
so a busy page can't starve the audio pipeline. With video_out_is_live=False the transport
repeats the last image, so a still page costs almost nothing.
"""

from __future__ import annotations

import asyncio
import base64
import io
import time
from collections.abc import Awaitable, Callable

from loguru import logger
from PIL import Image
from pipecat.frames.frames import OutputImageRawFrame
from playwright.async_api import CDPSession

FrameSink = Callable[[OutputImageRawFrame], Awaitable[None]]


class Screencast:
    def __init__(self, cdp: CDPSession, sink: FrameSink, *, width: int, height: int, fps: int, quality: int):
        self.cdp = cdp
        self.sink = sink
        self.width, self.height = width, height
        self.min_interval = 1.0 / max(1, fps)
        self.quality = quality
        self._latest: str | None = None
        self._new = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._running = False
        # Stats for CPU/fps checks.
        self.received = 0
        self.pushed = 0
        self.decode_seconds = 0.0

    async def start(self) -> None:
        self._running = True
        self.cdp.on("Page.screencastFrame", self._on_frame)
        await self.cdp.send("Page.startScreencast", {
            "format": "jpeg", "quality": self.quality,
            "maxWidth": self.width, "maxHeight": self.height, "everyNthFrame": 1,
        })
        self._task = asyncio.create_task(self._pump())

    def _on_frame(self, params: dict) -> None:
        self.received += 1
        self._latest = params["data"]
        self._new.set()
        # Ack at once so Chrome keeps sending; dropping happens on our side.
        asyncio.ensure_future(self._ack(params["sessionId"]))

    async def _ack(self, session_id: int) -> None:
        try:
            await self.cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
        except Exception:
            pass

    def _decode(self, b64: str) -> bytes:
        started = time.perf_counter()
        img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
        if img.size != (self.width, self.height):
            canvas = Image.new("RGB", (self.width, self.height), (255, 255, 255))
            canvas.paste(img, (0, 0))
            img = canvas
        data = img.tobytes()
        self.decode_seconds += time.perf_counter() - started
        return data

    async def _pump(self) -> None:
        last_push = 0.0
        while self._running:
            await self._new.wait()
            self._new.clear()
            wait = self.min_interval - (time.monotonic() - last_push)
            if wait > 0:
                await asyncio.sleep(wait)  # newer frames replace _latest meanwhile
            b64, self._latest = self._latest, None
            if not b64:
                continue
            try:
                rgb = await asyncio.to_thread(self._decode, b64)
                await self.sink(OutputImageRawFrame(image=rgb, size=(self.width, self.height), format="RGB"))
                self.pushed += 1
                last_push = time.monotonic()
            except Exception as e:
                logger.warning(f"screencast frame dropped: {e}")

    async def refresh(self) -> None:
        """Ask for a fresh frame (e.g. right after a client joins)."""
        try:
            await self.cdp.send("Page.stopScreencast")
            await self.cdp.send("Page.startScreencast", {
                "format": "jpeg", "quality": self.quality,
                "maxWidth": self.width, "maxHeight": self.height, "everyNthFrame": 1,
            })
        except Exception:
            pass

    async def stop(self) -> None:
        self._running = False
        self._new.set()
        try:
            await self.cdp.send("Page.stopScreencast")
        except Exception:
            pass
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
