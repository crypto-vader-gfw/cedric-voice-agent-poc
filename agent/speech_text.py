"""Written text -> what the voice should say. Applied only on the way into TTS, so the
transcript the visitor reads keeps the normal written form (jane.doe@stratabiz.com,
+1 415 555 0134) while Cedric says "jane dot doe at stratabiz dot com"."""

from __future__ import annotations

import re

_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PHONE = re.compile(r"(?<![\w])\+?\d[\d ()-]{6,}\d")
_POSTAL = re.compile(r"\b\d{5}\b")


def _email(m: re.Match) -> str:
    return m.group(0).replace("@", " at ").replace(".", " dot ").replace("_", " underscore ").replace("-", " dash ")


def _phone(m: re.Match) -> str:
    raw = m.group(0)
    plus = raw.startswith("+")
    d = re.sub(r"\D", "", raw)
    if plus and d.startswith("1") and len(d) == 11:
        groups = [d[0], d[1:4], d[4:7], d[7:]]
    elif len(d) == 10:
        groups = [d[:3], d[3:6], d[6:]]
    else:
        groups = [d[i:i + 3] for i in range(0, len(d), 3)]
    return ("plus " if plus else "") + ", ".join(" ".join(g) for g in groups)


def to_speech(text: str) -> str:
    text = _EMAIL.sub(_email, text)
    text = _PHONE.sub(_phone, text)
    text = _POSTAL.sub(lambda m: " ".join(m.group(0)), text)  # 94105 -> 9 4 1 0 5, not "ninety-four thousand"
    return text


def written_phone(value: str) -> str:
    """+14155550134 -> +1 415 555 0134 for the transcript."""
    d = re.sub(r"\D", "", value)
    if value.startswith("+") and d.startswith("1") and len(d) == 11:
        return f"+1 {d[1:4]} {d[4:7]} {d[7:]}"
    if len(d) == 10:
        return f"{d[:3]} {d[3:6]} {d[6:]}"
    return value


async def tts_transform(text: str, _text_type) -> str:
    return to_speech(text)
