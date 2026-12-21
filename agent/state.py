"""Workflow state for one call: what each field holds, what the page shows, what is verified.

The model never decides on its own that something happened: every claim it makes is
checked against this state (see claim_guard.py and CallState.may_claim_saved).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

# Our field names, in the order they are filled on screen.
FIELD_ORDER = ("title", "first_name", "last_name", "account", "email", "email_2", "phone", "phone_type", "phone_2", "phone_2_type", "street", "city", "state",
               "postal_code", "country", "birthday", "description")
FIELD_LABELS = {
    "title": "title",
    "first_name": "first name",
    "last_name": "last name",
    "account": "company",
    "email": "email",
    "email_2": "second email",
    "phone": "phone",
    "phone_type": "phone type",
    "phone_2": "second phone",
    "phone_2_type": "second phone type",
    "street": "street",
    "city": "city",
    "state": "state",
    "postal_code": "postal code",
    "country": "country",
    "birthday": "birthday",
    "description": "description",
}
# Our names -> EspoCRM text-field names (account is handled separately).
ESPO_TEXT_FIELDS = {
    "first_name": "firstName",
    "last_name": "lastName",
    "email": "emailAddress",
    "phone": "phoneNumber",
    "street": "addressStreet",
    "city": "addressCity",
    "state": "addressState",
    "postal_code": "addressPostalCode",
    "country": "addressCountry",
    "birthday": "birthday",
    "description": "description",
}
REQUIRED = ("first_name", "last_name")

TITLE_OPTIONS = ("Mr.", "Ms.", "Mrs.", "Dr.")
PHONE_TYPES = ("Mobile", "Office", "Home", "Fax", "Other")  # EspoCRM default is Mobile

SAMPLE_CONTACT = {
    "title": "Ms.",
    "first_name": "Jane",
    "last_name": "Doe",
    "account": "Stratabiz",
    "email": "jane.doe@stratabiz.com",
    "phone": "+14155550134",
    "street": "500 Market Street",
    "city": "San Francisco",
    "state": "California",
    "postal_code": "94105",
    "country": "United States",
    "birthday": "1990-04-12",
    "description": "Met at the Stratabiz product launch; interested in a demo.",
}


class FieldStatus(str, Enum):
    EMPTY = "empty"
    HEARD = "heard"  # known, not yet on screen
    TYPED = "typed"  # on screen and read back equal
    SAVED = "saved"  # in the saved record, verified by ID
    MISMATCH = "mismatch"  # page shows something else


@dataclass
class Field:
    value: str | None = None
    status: FieldStatus = FieldStatus.EMPTY
    source: Literal["sample", "visitor"] | None = None
    page_value: str | None = None


@dataclass
class ActionRecord:
    action: str
    args: dict[str, Any]
    result: dict[str, Any]
    ok: bool
    at: float = field(default_factory=time.time)


@dataclass
class CallState:
    step: str = "greet"
    fields: dict[str, Field] = field(default_factory=lambda: {n: Field() for n in FIELD_ORDER})
    ownership_explained: bool = False  # Assigned User / Teams shown once per call
    record_id: str | None = None
    paused: bool = False
    interrupted: bool = False  # set when the visitor starts speaking; browser loops stop between fields
    history: list[ActionRecord] = field(default_factory=list)
    saved_contacts: list[dict[str, str]] = field(default_factory=list)  # earlier contacts this call

    # ---- construction ------------------------------------------------
    @classmethod
    def with_sample(cls) -> CallState:
        s = cls()
        s.load_sample()
        return s

    def load_sample(self) -> None:
        for name in FIELD_ORDER:
            self.fields[name] = Field()
        for name, value in SAMPLE_CONTACT.items():
            self.fields[name] = Field(value=value, status=FieldStatus.HEARD, source="sample")

    # ---- updates -----------------------------------------------------
    def set_value(self, name: str, value: str | None, source: Literal["sample", "visitor"] = "visitor") -> Field:
        """Record a new value. A field already on screen goes back to HEARD so it is retyped."""
        f = self.fields[name]
        if not value:
            self.fields[name] = Field(status=FieldStatus.EMPTY, source=source, page_value=f.page_value)
            return self.fields[name]
        if f.status == FieldStatus.TYPED and f.value == value and f.page_value == value:
            f.source = source  # same value already on screen: nothing to retype
            return f
        f.value = value
        f.source = source
        # Any new value is unverified, whatever the field's status was, SAVED included:
        # otherwise may_claim_saved() could approve a value that never reached the record.
        f.status = FieldStatus.HEARD
        return f

    def form_cleared(self) -> None:
        """The form on screen is empty again (opened fresh or cancelled): retype what we know."""
        for f in self.fields.values():
            if f.status in (FieldStatus.TYPED, FieldStatus.MISMATCH):
                f.status = FieldStatus.HEARD

    def mark_typed(self, name: str, page_value: str) -> None:
        f = self.fields[name]
        f.page_value = page_value
        f.status = FieldStatus.TYPED if page_value == f.value else FieldStatus.MISMATCH

    def mark_saved(self, record_id: str, record: dict[str, str]) -> list[str]:
        """Compare the saved record with state. Returns names of fields that don't match."""
        mismatches = []
        for name, f in self.fields.items():
            if not f.value:
                continue
            if _same(record.get(name, ""), f.value):
                f.status = FieldStatus.SAVED
                f.page_value = record.get(name)
            else:
                f.status = FieldStatus.MISMATCH
                f.page_value = record.get(name)
                mismatches.append(name)
        if not mismatches:
            self.record_id = record_id
        return mismatches

    def reset_for_new_contact(self) -> None:
        if self.record_id:
            self.saved_contacts.append({"id": self.record_id, **self.values()})
        self.record_id = None
        self.load_sample()

    def record(self, action: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        self.history.append(ActionRecord(action, args, result, bool(result.get("ok"))))

    # ---- queries -----------------------------------------------------
    def values(self) -> dict[str, str]:
        return {n: f.value for n, f in self.fields.items() if f.value}

    def missing_required(self) -> list[str]:
        return [n for n in REQUIRED if not self.fields[n].value]

    def to_type(self) -> list[str]:
        """Fields with a value that is not yet correctly on screen, in screen order."""
        return [n for n in FIELD_ORDER if self.fields[n].value and self.fields[n].status in (FieldStatus.HEARD, FieldStatus.MISMATCH)]

    def all_typed(self) -> bool:
        return bool(self.values()) and not self.to_type()

    def may_claim_saved(self) -> bool:
        return self.record_id is not None and all(
            f.status == FieldStatus.SAVED for f in self.fields.values() if f.value
        )

    def field_statuses(self) -> dict[str, str]:
        return {n: f.status.value for n, f in self.fields.items()}

    def summary(self) -> str:
        parts = []
        for n in FIELD_ORDER:
            f = self.fields[n]
            if f.value or f.status != FieldStatus.EMPTY:
                extra = f" (page shows {f.page_value!r})" if f.status == FieldStatus.MISMATCH else ""
                parts.append(f"{n}={f.value!r} [{f.status.value}{', ' + f.source if f.source else ''}]{extra}")
        saved = f"saved as record {self.record_id}" if self.may_claim_saved() else "NOT saved"
        return f"step={self.step}; " + "; ".join(parts or ["no fields"]) + f"; contact {saved}"


def _same(a: str | None, b: str | None) -> bool:
    return (a or "").strip().casefold() == (b or "").strip().casefold()
