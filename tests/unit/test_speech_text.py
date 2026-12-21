from agent.echo_filter import looks_like_echo
from agent.speech_text import to_speech, written_phone


def test_emails_spoken_not_written():
    assert to_speech("Email: jane.doe@stratabiz.com.") == "Email: jane dot doe at stratabiz dot com."


def test_phone_and_postal_spoken_in_groups():
    assert to_speech("Phone: +1 415 555 0134.") == "Phone: plus 1, 4 1 5, 5 5 5, 0 1 3 4."
    assert to_speech("Postal code: 94105.") == "Postal code: 9 4 1 0 5."
    assert written_phone("+14155550134") == "+1 415 555 0134"


def test_plain_text_unchanged():
    assert to_speech("Birthday: April 12, 1990.") == "Birthday: April 12, 1990."


GREETING = ("Hi, I'm Cedric, and I'll show you how to add a contact in EspoCRM by working on the left while I explain "
            "each step. I can use a sample contact, Jane Doe from Stratabiz, unless you'd like someone else. "
            "Title: Ms. First name: Jane. Last name: Doe. Company: Stratabiz.")


def test_long_misheard_greeting_echo_dropped():
    assert looks_like_echo("By working on the lab. While I explain each step. Think this is dental contact saying", GREETING)


def test_long_real_correction_kept():
    assert not looks_like_echo("Actually, make the first name Janet. Not Jane.", GREETING)
    assert not looks_like_echo("Use my own details, my colleague Priya Shah from National Lumber", GREETING)
