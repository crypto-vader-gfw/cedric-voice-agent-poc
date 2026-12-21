"""Knows when Cedric's voice is actually playing, so narrated steps can wait for it.

Sits after transport.output(), which emits BotStarted/StoppedSpeakingFrame as the audio is
really sent. `wait_until_quiet()` returns once the bot has finished everything queued so
far, so the screen never runs ahead of the voice and a narration line is never cut short
by the next one.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque

from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame, Frame, InterruptionFrame, TTSTextFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


class SpeechTracker(FrameProcessor):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.speaking = False
        self.last_change = time.monotonic()
        self.starts = 0
        self._changed = asyncio.Event()
        self._said: deque[tuple[float, str]] = deque(maxlen=200)

    def recent_text(self, window: float = 15.0) -> str:
        """What Cedric said in the last `window` seconds, in order (for echo detection)."""
        cutoff = time.monotonic() - window
        return " ".join(text for t, text in self._said if t >= cutoff)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStartedSpeakingFrame):
            self._set(True)
            self.starts += 1
        elif isinstance(frame, (BotStoppedSpeakingFrame, InterruptionFrame)):
            self._set(False)
        elif isinstance(frame, TTSTextFrame) and frame.text:
            self._said.append((time.monotonic(), frame.text))
        await self.push_frame(frame, direction)

    def _set(self, speaking: bool) -> None:
        if speaking != self.speaking:
            self.speaking = speaking
            self.last_change = time.monotonic()
        self._changed.set()

    async def _changed_within(self, timeout: float) -> None:
        self._changed.clear()
        try:
            await asyncio.wait_for(self._changed.wait(), timeout)
        except asyncio.TimeoutError:
            pass

    async def wait_until_quiet(self, starts_before: int, text: str = "", settle: float = 0.35) -> None:
        """Wait for speech queued after `starts_before` to start, then for the bot to fall quiet."""
        limit = time.monotonic() + 6 + len(text) / 10  # generous cap: ~10 chars/s plus slack
        # 1. Give TTS a moment to start speaking this line (skip if it is already talking).
        start_by = time.monotonic() + 3.0
        while self.starts == starts_before and not self.speaking and time.monotonic() < start_by:
            await self._changed_within(0.1)
        # 2. Wait for silence that lasts `settle` seconds (sentences in one line have short gaps).
        while time.monotonic() < limit:
            if not self.speaking and time.monotonic() - self.last_change >= settle:
                return
            await self._changed_within(0.1)
