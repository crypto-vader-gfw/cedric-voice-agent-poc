import pytest

from agent.claim_guard import REPLACEMENT, guard_text
from agent.state import CallState


@pytest.fixture
def unsaved():
    return CallState.with_sample()


@pytest.fixture
def saved():
    s = CallState.with_sample()
    s.mark_saved("x1", {"first_name": "Jane", "last_name": "Doe", "account": "Stratabiz", "email": "jane.doe@stratabiz.com"})
    return s


@pytest.mark.parametrize("text", [
    "Jane Doe has been saved.",
    "Done! The contact is created.",
    "All set, she's in the CRM.",
    "I've added Jane to your contacts.",
])
def test_blocks_false_claims(unsaved, text):
    out, blocked = guard_text(text, unsaved)
    assert blocked and REPLACEMENT in out


@pytest.mark.parametrize("text", [
    "It isn't saved yet.",
    "I'll save it once you confirm.",
    "Shall I save the contact?",
    "Before we save, let me read it back.",
    "The contact creation was cancelled and nothing was saved.",
    "No contact was added.",
    "Now typing the first name, Jane.",
    "When you're ready I'll click Save.",
])
def test_allows_honest_text(unsaved, text):
    assert guard_text(text, unsaved) == (text, [])


def test_allows_claim_after_verified_save(saved):
    assert guard_text("Jane Doe has been saved.", saved)[1] == []


def test_only_offending_sentence_replaced(unsaved):
    out, blocked = guard_text("Typing the email now. The contact is saved.", unsaved)
    assert out == f"Typing the email now. {REPLACEMENT}"
