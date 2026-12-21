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
