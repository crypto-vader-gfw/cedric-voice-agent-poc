import pytest

from agent.speech_normalise import normalise


@pytest.mark.parametrize("spoken,expected", [
    ("priya at example dot com", "priya@example.com"),
    ("jane dot doe at acme dot co dot uk", "jane.doe@acme.co.uk"),
    ("j underscore smith at mail dot com", "j_smith@mail.com"),
    ("Jane.Doe@Acme.com", "jane.doe@acme.com"),
])
def test_emails(spoken, expected):
    value, unsure = normalise("email", spoken)
    assert value == expected and not unsure


def test_bad_email_flagged():
    assert normalise("email", "priya at example")[1] is True


@pytest.mark.parametrize("spoken,expected", [
    ("+1 555 010 0100", "+15550100100"),
    ("five five five, oh one double two, three four", "555012234"),
    ("plus 44 20 7946 0958", "+442079460958"),
])
def test_phones(spoken, expected):
    value, unsure = normalise("phone", spoken)
    assert value == expected and not unsure


def test_short_phone_flagged():
    assert normalise("phone", "12 34")[1] is True


@pytest.mark.parametrize("spoken,expected", [("P R I Y A", "Priya"), ("p-r-i-y-a", "Priya"), ("mary ann", "Mary Ann"), ("O'Brien", "O'Brien")])
def test_names(spoken, expected):
    assert normalise("first_name", spoken) == (expected, False)


@pytest.mark.parametrize("spoken,expected", [("doctor", "Dr."), ("Dr", "Dr."), ("missus", "Mrs."), ("Ms", "Ms."), ("mister", "Mr.")])
def test_titles(spoken, expected):
    assert normalise("title", spoken) == (expected, False)


def test_unknown_title_needs_confirmation():
    assert normalise("title", "Professor")[1] is True



def test_phone_types():
    from agent.speech_normalise import normalise
    assert normalise("phone_type", "work") == ("Office", False)
    assert normalise("phone_type", "cell phone") == ("Mobile", False)
    assert normalise("phone_2_type", "Home") == ("Home", False)
    assert normalise("phone_type", "pager")[1] is True
