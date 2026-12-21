"""Drops transcripts that are Cedric's own voice coming back into the visitor's microphone.

If the bot's audio reaches the mic (speakers, an open headset, a second tab), the STT
"hears" Cedric, often slightly wrong ("Jane Doe from Stratabiz" -> "Zango from Strep").
Those fake visitor turns interrupt the bot and can even change the contact.

A transcript counts as echo when it arrives while Cedric is speaking (or within a couple of
seconds after) and closely matches a stretch of what he just said. Matching is fuzzy on
whole phrases, not single words, so real requests that share common words ("can you
change the email?") still get through. Scores measured on a real echoed call: echoes
0.61-1.00, genuine requests 0.49-0.57.
"""

from __future__ import annotations

import re
import time
from difflib import SequenceMatcher

from loguru import logger
from pipecat.frames.frames import Frame, InterimTranscriptionFrame, TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from agent.speech_tracker import SpeechTracker

_WORD = re.compile(r"[a-z0-9']+")


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def echo_score(heard: str, bot_text: str) -> float:
    """Best fuzzy match between `heard` and any stretch of `bot_text` of similar length."""
    h, b = words(heard), words(bot_text)
    if not h or not b:
        return 0.0
    hs = " ".join(h)
    best = 0.0
    for n in range(max(1, len(h) - 1), len(h) + 3):
        for i in range(0, max(1, len(b) - n + 1)):
            best = max(best, SequenceMatcher(None, hs, " ".join(b[i:i + n])).ratio())
            if best >= 0.99:
                return best
    return best


def chunk_score(heard: str, bot_text: str, size: int = 4) -> float:
    """Share of the heard phrase's 4-word chunks that closely match something Cedric said.

    Long echoes are often half misheard ("...dental contact saying"), which drags a
    whole-phrase score down; chunks still line up.
    """
    h = words(heard)
    chunks = [h[i:i + size] for i in range(0, len(h), size)]
    chunks = [c for c in chunks if len(c) >= 2] or [h]
    hits = sum(1 for c in chunks if echo_score(" ".join(c), bot_text) >= 0.7)
    return hits / len(chunks)


def looks_like_echo(heard: str, bot_text: str) -> bool:
    n = len(words(heard))
    if n > 6:
        return chunk_score(heard, bot_text) >= 0.6
    return echo_score(heard, bot_text) >= (0.6 if n >= 5 else 0.68)


class EchoFilter(FrameProcessor):
    def __init__(self, voice: SpeechTracker, tail_seconds: float = 1.5, window_seconds: float = 5.0, **kwargs):
        super().__init__(**kwargs)
        self.voice = voice
        self.tail = tail_seconds
        # Only what Cedric said in the last few seconds: an echo comes back within ~1-2 s,
        # whereas a correction ("make the first name Janet") refers to something said earlier.
        self.window = window_seconds
        self.dropped: list[str] = []

    def _bot_recently_spoke(self) -> bool:
        return self.voice.speaking or time.monotonic() - self.voice.last_change < self.tail

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, (TranscriptionFrame, InterimTranscriptionFrame)) and self._bot_recently_spoke():
            # Look back as far as this phrase took to say (~0.45 s a word) plus the echo delay.
            window = max(self.window, 0.45 * len(words(frame.text)) + 3.0)
            if looks_like_echo(frame.text, self.voice.recent_text(window)):
                if isinstance(frame, TranscriptionFrame):
                    self.dropped.append(frame.text)
                    logger.info(f"echo dropped: {frame.text!r}")
                return
        await self.push_frame(frame, direction)
