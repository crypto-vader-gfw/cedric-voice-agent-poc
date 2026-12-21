"""Echo detection, using the transcripts from a real call where Cedric heard himself."""

import pytest

from agent.claim_guard import is_machine_text
from agent.echo_filter import looks_like_echo

BOT = ("Hi, I'm Cedric, and I'll show you how to add a contact in EspoCRM by completing the form on the left "
       "while I explain each step. I can use a sample person like Jane Doe from Stratabiz, unless you'd like "
       "someone else. Let's fill the form. Last name: Doe. Email: jane dot doe at stratabiz dot com.")


@pytest.mark.parametrize("heard", ["By completing the", "form on the", "person like Zango from Strep.",
                                   "Let's begin filling out the pool.", "Last name.", "Too."])
def test_echoes_dropped(heard):
    assert looks_like_echo(heard, BOT)


@pytest.mark.parametrize("heard", ["Wait, make it Janet", "Can you change the email?", "What fields are there?",
                                   "Yes, save it.", "Use my own details", "Hang on, what have you done so far?", "Go ahead."])
def test_real_requests_kept(heard):
    assert not looks_like_echo(heard, BOT)


def test_machine_text_detected():
    assert is_machine_text('{"type": "async_tool", "status":')
    assert is_machine_text("I'll call fill_form now.")
    assert not is_machine_text("Email: jane dot doe at stratabiz dot com.")
    assert not is_machine_text("Let's fill in the form.")


import asyncio
import time as _time

from pipecat.frames.frames import TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection

from agent.echo_filter import EchoFilter


class _Voice:
    def __init__(self, starts, speaking, said):
        self.starts, self.speaking, self.last_change, self._said = starts, speaking, _time.monotonic(), said

    def recent_text(self, window=5.0):
        return self._said


def _run(voice, text):
    f = EchoFilter(voice)
    out = []

    async def push(frame, direction=FrameDirection.DOWNSTREAM):
        out.append(frame)
    f.push_frame = push

    async def go():
        await EchoFilter.process_frame.__wrapped__(f, TranscriptionFrame(text, "u", "t"), FrameDirection.DOWNSTREAM) \
            if hasattr(EchoFilter.process_frame, "__wrapped__") else await _call(f, text)
    asyncio.run(go())
    return out


async def _call(f, text):
    from unittest import mock
    from pipecat.processors.frame_processor import FrameProcessor
    with mock.patch.object(FrameProcessor, "process_frame", new=mock.AsyncMock()):  # skip base bookkeeping
        await f.process_frame(TranscriptionFrame(text, "u", "t"), FrameDirection.DOWNSTREAM)


def test_greeting_speech_never_reaches_page_or_llm():
    assert _run(_Voice(1, True, "Hi, I'm Cedric"), "Hi. I'm Cedric.") == []


def test_echo_after_greeting_not_shown():
    assert _run(_Voice(2, True, "We can use a sample contact like Jane Doe from Stratabiz"), "contact like Chengdu from Satabiz") == []


def test_real_words_shown_and_passed_on():
    out = _run(_Voice(2, False, "Shall I save it?"), "Yes, save it.")
    assert out[0].data == {"type": "user_said", "text": "Yes, save it.", "final": True}
    assert isinstance(out[1], TranscriptionFrame)


def test_quick_answer_after_question_kept():
    assert _run(_Voice(2, False, "Shall I save it?"), "Yes, save it.")


def test_exact_repeat_after_stop_dropped():
    assert _run(_Voice(2, False, "Would you like to add another contact?"), "add another contact") == []


FILL = ("Company: Stratabiz. Email: jane.doe@stratabiz.com. Phone: +1 415 555 0134. Street: 500 Market Street. "
        "Postal code: 94105.")


@pytest.mark.parametrize("heard", ["Plus one. Four one five", "five five", "Dot o at Stratabiz dot com.",
                                   "Postal code nine", "Company,"])
def test_echoed_numbers_and_fragments_dropped(heard):
    assert _run(_Voice(3, True, FILL), heard) == []


def test_cancel_during_fill_kept():
    assert _run(_Voice(3, True, FILL), "Yeah. Just just cancel it. Cancel it.")


def test_interrupt_while_speaking_after_greeting_kept():
    assert _run(_Voice(2, True, "Title: Ms. First name: Jane."), "Wait, stop")
