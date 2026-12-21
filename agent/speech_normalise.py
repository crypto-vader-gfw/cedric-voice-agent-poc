"""Turn spoken forms into field values: "jane at acme dot com" -> "jane@acme.com".

Each normaliser returns (value, needs_confirmation). needs_confirmation is True when the
result doesn't look valid, so the agent asks rather than guesses.
"""

from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_SPOKEN = [
    (r"\s+at\s+", "@"),
    (r"\s*\bdot\b\s*", "."),
    (r"\s*\bunderscore\b\s*", "_"),
    (r"\s*\b(dash|hyphen)\b\s*", "-"),
    (r"\s*\bplus\b\s*", "+"),
]
_NUMBER_WORDS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}


def normalise_email(spoken: str) -> tuple[str, bool]:
    s = spoken.strip().strip(".").lower()
    if "@" not in s:
        for pattern, repl in _SPOKEN:
            s = re.sub(pattern, repl, s)
    else:
        s = re.sub(r"\s*\bdot\b\s*", ".", s)
    s = re.sub(r"\s+", "", s)
    return s, not bool(_EMAIL_RE.match(s))


def normalise_phone(spoken: str) -> tuple[str, bool]:
    s = spoken.strip().lower()
    words = re.split(r"(\s+)", s)
    out = []
    for w in words:
        out.append(_NUMBER_WORDS.get(w.strip(",."), w))
    s = "".join(out)
    s = re.sub(r"\b(double)\s*(\d)", lambda m: m.group(2) * 2, s)
    s = re.sub(r"\b(triple)\s*(\d)", lambda m: m.group(2) * 3, s)
    s = s.replace("plus", "+")
    plus = s.strip().startswith("+")
    digits = re.sub(r"\D", "", s)
    value = ("+" if plus else "") + digits
    return value, not (7 <= len(digits) <= 15)


def normalise_name(spoken: str) -> tuple[str, bool]:
    """Join spelled letters ("P R I Y A" or "p-r-i-y-a") and capitalise."""
    s = spoken.strip().strip(".")
    tokens = re.split(r"[\s\-]+", s)
    if len(tokens) > 2 and all(len(t) == 1 and t.isalpha() for t in tokens):
        s = "".join(tokens).lower()
    s = " ".join(w[:1].upper() + w[1:] for w in s.split())
    return s, not bool(re.match(r"^[A-Za-zÀ-ÿ' \-]+$", s))


_TITLES = {"mr": "Mr.", "mister": "Mr.", "ms": "Ms.", "miz": "Ms.", "miss": "Ms.", "mrs": "Mrs.",
           "missus": "Mrs.", "misses": "Mrs.", "dr": "Dr.", "doctor": "Dr."}


def normalise_title(spoken: str) -> tuple[str, bool]:
    """EspoCRM offers Mr., Ms., Mrs. and Dr. only."""
    key = re.sub(r"[^a-z]", "", spoken.lower())
    return (_TITLES[key], False) if key in _TITLES else (spoken.strip(), True)


_PHONE_TYPES = {"mobile": "Mobile", "cell": "Mobile", "cellphone": "Mobile", "cell phone": "Mobile",
                "office": "Office", "work": "Office", "business": "Office", "home": "Home", "landline": "Home",
                "fax": "Fax", "other": "Other"}


def normalise_phone_type(spoken: str) -> tuple[str, bool]:
    """EspoCRM phone types: Mobile, Office, Home, Fax, Other ("work" -> Office, "cell" -> Mobile)."""
    key = re.sub(r"[^a-z ]", "", spoken.lower()).strip()
    key = re.sub(r"\s*(phone|number)$", "", key) or key
    return (_PHONE_TYPES[key], False) if key in _PHONE_TYPES else (spoken.strip(), True)


def normalise(field: str, spoken: str) -> tuple[str, bool]:
    if field in ("phone_type", "phone_2_type"):
        return normalise_phone_type(spoken)
    if field == "title":
        return normalise_title(spoken)
    if field in ("email", "email_2"):
        return normalise_email(spoken)
    if field in ("phone", "phone_2"):
        return normalise_phone(spoken)
    if field in ("first_name", "last_name"):
        return normalise_name(spoken)
    if field == "birthday":
        from agent.dates import normalise_date
        return normalise_date(spoken)
    if field == "postal_code":
        return re.sub(r"\s+", "", spoken.strip().strip(".")).upper(), False
    return spoken.strip(), False
