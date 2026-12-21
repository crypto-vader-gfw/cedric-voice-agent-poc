"""Backstop between the LLM and TTS: no "saved"/"created"/"done" claims before verification.

The prompt and function results should already prevent false claims; any block here is
logged and traced as a bug to fix.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from loguru import logger
from pipecat.frames.frames import Frame, LLMFullResponseEndFrame, LLMTextFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from agent.state import CallState

REPLACEMENT = "It isn't saved yet."

# Claims that the contact exists. Negations and future/conditional forms are allowed.
_CLAIM = re.compile(
    r"\b(saved|created|added|done|complete|completed|all set|is in (the )?crm|has been (saved|created|added))\b",
    re.IGNORECASE,
)
_ALLOWED = re.compile(
    r"\b(not|nothing|no|never|without|cancel(l)?ed|didn't|didn’t|wasn't|wasn’t|isn't|isn’t|hasn't|hasn’t|haven't|haven’t|before|once|after|when|until|will|i'll|i’ll|"
    r"shall|should|going to|about to|ready to|want|would|can|could|if|yet)\b",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def is_false_claim(sentence: str, state: CallState) -> bool:
    if state.may_claim_saved():
        return False
    if not _CLAIM.search(sentence):
        return False
    return not _ALLOWED.search(sentence)


def guard_text(text: str, state: CallState) -> tuple[str, list[str]]:
    """Return text with false-claim sentences replaced, plus the blocked sentences."""
    blocked = []
    out = []
    for sentence in _SENTENCE_END.split(text):
        if sentence and is_false_claim(sentence, state):
            blocked.append(sentence)
            out.append(REPLACEMENT)
        else:
            out.append(sentence)
    return " ".join(s for s in out if s), blocked


_MACHINE = re.compile(r'[{}\[\]]|"\w+"\s*:|async_tool|tool_call|function_call|\b[a-z]+_[a-z_]+\s*\(|\b(?:set_field|fill_form|save_contact|use_sample|start_demo|get_status|read_screen|cancel_contact|out_of_scope|end_call)\b')


def is_machine_text(text: str) -> bool:
    """Tool output or code the model sometimes echoes; never say it or show it."""
    return bool(_MACHINE.search(text))


class ClaimGuard(FrameProcessor):
    """Buffers LLM text per sentence and rewrites false claims before TTS hears them."""

    def __init__(self, state: CallState, on_block: Callable[[str], None] | None = None):
        super().__init__()
        self.state = state
        self.on_block = on_block
        self._buf = ""
        self.blocked: list[str] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame) and direction == FrameDirection.DOWNSTREAM:
            self._buf += frame.text
            parts = _SENTENCE_END.split(self._buf)
            self._buf = parts.pop()  # last part may be incomplete
            for sentence in parts:
                await self._emit(sentence + " ")
            return
        if isinstance(frame, LLMFullResponseEndFrame):
            if self._buf.strip():
                await self._emit(self._buf)
            self._buf = ""
        await self.push_frame(frame, direction)

    async def _emit(self, sentence: str):
        if is_machine_text(sentence):
            logger.warning(f"claim_guard.dropped_machine_text: {sentence.strip()[:120]!r}")
            return
        text, blocked = guard_text(sentence.strip(), self.state)
        for b in blocked:
            self.blocked.append(b)
            logger.warning(f"claim_guard.blocked: {b!r}")
            if self.on_block:
                self.on_block(b)
        if text:
            await self.push_frame(LLMTextFrame(text=text + " "))
