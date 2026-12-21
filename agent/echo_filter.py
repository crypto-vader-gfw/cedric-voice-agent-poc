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
from pipecat.processors.frameworks.rtvi.frames import RTVIServerMessageFrame

from agent.speech_text import to_speech
from agent.speech_tracker import SpeechTracker

_WORD = re.compile(r"[a-z0-9']+")


_DIGITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def words(text: str) -> list[str]:
    """Words as heard: the STT writes "plus one four one five", Cedric's text says "+1 415",
    so emails and numbers are put into spoken form and digits become words on both sides."""
    out: list[str] = []
    for w in _WORD.findall(to_speech(text).lower()):
        if w.isdigit():
            out.extend(_DIGITS[int(c)] for c in w)
        else:
            out.append(w)
    return out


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
        self._greeted = False

    def _bot_recently_spoke(self) -> bool:
        return self.voice.speaking or time.monotonic() - self.voice.last_change < self.tail

    def _greeting_done(self) -> bool:
        # Matches the mic mute in the user aggregator: nothing counts until the greeting ends.
        # Latches: checked on every frame (audio flows constantly), so it flips as the greeting ends.
        if not self._greeted and ((self.voice.starts >= 1 and not self.voice.speaking) or self.voice.starts >= 2):
            self._greeted = True
        return self._greeted

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        self._greeting_done()
        if not isinstance(frame, (TranscriptionFrame, InterimTranscriptionFrame)):
            await self.push_frame(frame, direction)
            return
        if not self._greeting_done():
            if isinstance(frame, TranscriptionFrame):
                self.dropped.append(frame.text)
                logger.info(f"ignored during greeting: {frame.text!r}")
            return
        if self._bot_recently_spoke():
            # Look back as far as this phrase took to say (~0.45 s a word) plus the echo delay.
            window = max(self.window, 0.45 * len(words(frame.text)) + 3.0)
            recent = self.voice.recent_text(window)
            # Once Cedric has stopped, only a near-exact repeat is echo: a quick "Yes, save it"
            # after "Shall I save it?" shares words but is a real answer.
            echo = (looks_like_echo(frame.text, recent) if self.voice.speaking
                    else echo_score(frame.text, recent) >= 0.9 and len(words(frame.text)) >= 2)
            if echo:
                if isinstance(frame, TranscriptionFrame):
                    self.dropped.append(frame.text)
                    logger.info(f"echo dropped: {frame.text!r}")
                return
        # The page shows the visitor's words from this message (not the raw STT feed),
        # so echoes and greeting-time noise never appear as "you said".
        await self.push_frame(RTVIServerMessageFrame(data={
            "type": "user_said", "text": frame.text, "final": isinstance(frame, TranscriptionFrame)}), direction)
        await self.push_frame(frame, direction)
