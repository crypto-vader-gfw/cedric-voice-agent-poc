"""Browser actions the conversation calls. Each acts, reads back, updates CallState and
returns facts plus a fresh state summary, so the model never has to guess.
"""

from __future__ import annotations

import asyncio

from agent.dates import iso_to_ui, spoken_date, ui_to_iso
from agent.speech_text import written_phone
import time
from collections.abc import Awaitable, Callable
from typing import Any

from loguru import logger

from agent.browser.espocrm import BrowserActionError, EspoCRM
from agent.state import ESPO_TEXT_FIELDS, FIELD_LABELS, PHONE_TYPES, TITLE_OPTIONS, CallState, FieldStatus

Notify = Callable[[str, dict[str, Any]], Awaitable[None]]
Speak = Callable[[str], Awaitable[None]]


async def _no_notify(_type: str, _data: dict[str, Any]) -> None:
    return None


async def _no_speak(_text: str) -> None:
    return None


def _digits(value: str) -> str:
    return "".join(c for c in value if c.isdigit())


def _spoken_phone(value: str) -> str:
    """Read a phone number in groups, e.g. "plus 1, 4 1 5, 5 5 5, 0 1 3 4"."""
    plus = value.startswith("+")
    d = "".join(c for c in value if c.isdigit())
    if plus and d.startswith("1") and len(d) == 11:
        groups = [d[0], d[1:4], d[4:7], d[7:]]
    elif len(d) == 10:
        groups = [d[:3], d[3:6], d[6:]]
    else:
        groups = [d[i:i + 3] for i in range(0, len(d), 3)]
    head = "plus " if plus else ""
    return head + ", ".join(" ".join(g) for g in groups)


def spoken(field: str, value: str) -> str:
    """How a value is written in the narration line. The TTS text transform turns emails,
    phone numbers and postal codes into speech ("dot", "at", digit groups); the visitor's
    transcript keeps the written form."""
    if field in ("phone", "phone_2"):
        return written_phone(value)
    if field == "birthday":
        return spoken_date(value)
    return value


class BrowserTools:
    def __init__(self, crm: EspoCRM, state: CallState, notify: Notify | None = None, tracer=None,
                 speak: Speak | None = None):
        self.crm = crm
        self.state = state
        self.notify = notify or _no_notify
        self.speak = speak or _no_speak  # narration lines, spoken just before each step
        self.tracer = tracer  # agent.tracing.ToolTracer or None
        self._busy_with: str | None = None
        self._lock = asyncio.Lock()  # one browser action at a time (the model may call tools in parallel)

    # ---- helpers -------------------------------------------------------
    def _result(self, ok: bool, **facts: Any) -> dict[str, Any]:
        return {"ok": ok, **facts, "state": self.state.summary()}

    async def _run(self, name: str, args: dict[str, Any], fn) -> dict[str, Any]:
        if self.state.paused:
            return self._result(False, paused=True, note="The visitor paused the demo. Wait for them to resume.")
        await self.notify("status", {"status": "working", "action": name})
        started = time.monotonic()
        try:
            async with self._lock:
                self._busy_with = name
                result = await fn()
        except BrowserActionError as e:
            result = self._result(False, error=str(e), screen=await self._safe_screen())
        except Exception as e:  # Playwright timeouts, crashes
            logger.exception(f"tool {name} failed")
            result = self._result(False, error=f"{type(e).__name__}: {str(e)[:200]}", screen=await self._safe_screen())
        result["duration_ms"] = int((time.monotonic() - started) * 1000)
        self.state.record(name, args, result)
        if self.tracer:
            self.tracer.tool_span(name, args, result)
        await self.notify("step", {"node": self.state.step, "fields": self.state.field_statuses()})
        await self.notify("status", {"status": "idle"})
        return result

    async def _safe_screen(self) -> dict[str, Any] | None:
        try:
            screen = await self.crm.read_screen()
            if not screen.get("logged_in"):
                await self.crm.login()
                screen["note"] = "Session had expired; logged in again. Typed fields must be re-entered."
                for f in self.state.fields.values():
                    if f.status == FieldStatus.TYPED:
                        f.status = FieldStatus.HEARD
            return screen
        except Exception:
            return None

    # ---- actions -------------------------------------------------------
    async def open_create_form(self) -> dict[str, Any]:
        async def go():
            await self.crm.open_create_form()
            for f in self.state.fields.values():  # a fresh form is empty
                if f.status in (FieldStatus.TYPED, FieldStatus.MISMATCH):
                    f.status = FieldStatus.HEARD
            return self._result(True, screen="Create Contact form is open", next_field=self._next())
        return await self._run("open_create_form", {}, go)

    async def fill_form(self) -> dict[str, Any]:
        """Open the form if needed, then type every field still to type, narrating each.

        If a fill is already running (the model sometimes calls it twice at once), this call
        returns at once instead of queueing a second pass.

        Stops after the current field if the visitor starts speaking; the result says
        exactly what is on screen so the agent can answer truthfully.
        """
        if self._lock.locked() and self._busy_with == "fill_form":
            return self._result(True, note="Already filling the form; it continues on its own. Don't call fill_form again.")
        async def go():
            self.state.interrupted = False
            typed: list[str] = []
            if self.crm.on_create_form() and not self.state.to_type():
                return self._result(True, typed_now=[], all_typed=self.state.all_typed(), note="Nothing left to type.")
            if not self.crm.on_create_form():
                await self._say_while("Contacts live under Contacts in the left menu. I'm opening it and clicking Create Contact.",
                                      self.crm.open_create_form())
                for f in self.state.fields.values():  # a fresh form is empty
                    if f.status in (FieldStatus.TYPED, FieldStatus.MISMATCH):
                        f.status = FieldStatus.HEARD
            for field in list(self.state.to_type()):
                if self.state.interrupted:
                    return self._result(True, stopped_because="the visitor spoke", typed_now=typed,
                                        still_to_type=self.state.to_type())
                value = self.state.fields[field].value or ""
                res = await self._say_while(f"{FIELD_LABELS[field].capitalize()}: {spoken(field, value).rstrip('.!? ')}.",
                                            self._fill_one(field))
                if not res.get("ok"):
                    res["typed_now"] = typed
                    return res
                typed.append(field)
            if self.state.all_typed() and not self.state.ownership_explained:
                # Show (not change) the two fields on the right that the demo leaves alone.
                self.state.ownership_explained = True
                await self._say_while(
                    "On the right, Assigned User sets who owns this contact, and Teams sets which teams can see it. "
                    "In this demo we leave those two as they are.",
                    self.crm.explain_ownership_fields())
            return self._result(True, typed_now=typed, all_typed=self.state.all_typed())
        return await self._run("fill_form", {}, go)

    async def _say_while(self, text: str, action):
        """Say a line while doing the matching action; return when both are done.

        The voice and the screen move together, and the next step can't start (or talk over
        this line) until the line has been heard.
        """
        speech = asyncio.create_task(self.speak(text))
        try:
            return await action
        finally:
            await speech

    async def _fill_one(self, field: str) -> dict[str, Any]:
        f = self.state.fields[field]
        label = FIELD_LABELS[field]
        if field in ("email_2", "phone_2"):
            if not self.state.fields[field[:-2]].value:
                return self._result(False, field=field, note=f"Add the first {field[:-2]} before a second one.")
            kind = field[:-2]
            shown = await self.crm.set_row_text(kind, 1, f.value or "", caption=f"{label.capitalize()}: {f.value}")
            if kind == "phone":  # the page may format the number; compare digits
                shown = f.value if _digits(shown) == _digits(f.value or "") else shown
            self.state.mark_typed(field, shown)
            if self.state.fields[field].status == FieldStatus.TYPED:
                return {"ok": True}
            return self._result(False, field=field, page_shows=shown, note="The page shows something different.")
        if field in ("phone_type", "phone_2_type"):
            row = 0 if field == "phone_type" else 1
            if f.value not in PHONE_TYPES:
                return self._result(False, field=field, note=f"EspoCRM phone types are {', '.join(PHONE_TYPES)}. Ask which one.")
            if not self.state.fields["phone" if row == 0 else "phone_2"].value:
                return self._result(False, field=field, note="Add that phone number first.")
            self.state.mark_typed(field, await self.crm.set_phone_type(row, f.value))
            if self.state.fields[field].status == FieldStatus.TYPED:
                return {"ok": True}
            return self._result(False, field=field, note="The phone type didn't take.")
        if field == "title":
            if f.value not in TITLE_OPTIONS:
                return self._result(False, field=field, note=f"EspoCRM only offers {', '.join(TITLE_OPTIONS)}. Ask which one.")
            self.state.mark_typed(field, await self.crm.set_salutation(f.value))
            if self.state.fields[field].status == FieldStatus.TYPED:
                return {"ok": True}
            return self._result(False, field=field, note="The title didn't take.")
        if field == "account":
            res = await self.crm.set_account(f.value or "")
            if res["status"] == "selected":
                self.state.mark_typed(field, res["value"])
                return {"ok": True}
            if res["status"] == "ambiguous":
                return self._result(False, field=field, ambiguous=res["options"],
                                    note="Several companies match. Ask which one; then set_field.")
            if res["status"] == "not_found":
                return self._result(False, field=field, not_found=f.value,
                                    note="No company with that name exists in this demo CRM. Tell the visitor and ask for another, or leave it empty.")
            return self._result(False, field=field, mismatch=res)
        espo = ESPO_TEXT_FIELDS[field]
        # Birthdays are kept as YYYY-MM-DD but typed in the demo's MM/DD/YYYY format.
        to_page = iso_to_ui if field == "birthday" else (lambda v: v)
        from_page = ui_to_iso if field == "birthday" else (lambda v: v)
        typed = to_page(f.value or "")
        caption = f"{label.capitalize()}: {typed}"
        shown = from_page(await self.crm.set_text(espo, typed, caption=caption))
        if shown != f.value:
            shown = from_page(await self.crm.set_text(espo, typed, caption=caption))
        self.state.mark_typed(field, shown)
        if self.state.fields[field].status == FieldStatus.TYPED:
            return {"ok": True}
        return self._result(False, field=field, page_shows=shown, note="The page shows something different.")

    def _next(self) -> str | None:
        todo = self.state.to_type()
        return todo[0] if todo else None

    async def fill_field(self, field: str) -> dict[str, Any]:
        async def go():
            f = self.state.fields.get(field)
            if f is None:
                return self._result(False, error=f"unknown field {field}")
            if not self.crm.on_create_form():
                await self.crm.open_create_form()
            label = FIELD_LABELS[field]
            if not f.value:
                return self._result(False, error=f"no value for {label}; ask the visitor or skip it")
            if field == "account":
                res = await self.crm.set_account(f.value)
                if res["status"] == "selected":
                    self.state.mark_typed(field, res["value"])
                    return self._result(True, field=field, typed=res["value"], next_field=self._next())
                if res["status"] == "ambiguous":
                    return self._result(False, field=field, ambiguous=res["options"],
                                        note="Several companies match. Ask which one; then set_field and fill again.")
                if res["status"] == "not_found":
                    return self._result(False, field=field, not_found=f.value,
                                        note="No company with that name exists in the demo. Ask for another, or leave the company empty.")
                return self._result(False, field=field, mismatch=res)
            espo = ESPO_TEXT_FIELDS[field]
            shown = await self.crm.set_text(espo, f.value, caption=f"{label.capitalize()}: {f.value}")
            if shown != f.value:  # retry once
                shown = await self.crm.set_text(espo, f.value, caption=f"{label.capitalize()}: {f.value}")
            self.state.mark_typed(field, shown)
            if self.state.fields[field].status == FieldStatus.TYPED:
                return self._result(True, field=field, typed=shown, next_field=self._next())
            return self._result(False, field=field, page_shows=shown, note="The page shows something different.")
        return await self._run("fill_field", {"field": field}, go)

    async def read_form(self) -> dict[str, Any]:
        async def go():
            if not self.crm.on_create_form():
                return self._result(False, error="The create form is not open", screen=await self.crm.read_screen())
            form = await self.crm.read_form()
            page = {
                "first_name": form.get("firstName"), "last_name": form.get("lastName"),
                "account": ", ".join(form.get("accounts") or []), "email": form.get("emailAddress"),
                "phone": form.get("phoneNumber"), "description": form.get("description"),
            }
            return self._result(True, page={k: v for k, v in page.items() if v}, errors=form.get("messages"))
        return await self._run("read_form", {}, go)

    async def save_contact(self) -> dict[str, Any]:
        """Click Save, handle the duplicate warning, then verify the record by ID."""
        async def go():
            if missing := self.state.missing_required():
                return self._result(False, error=f"missing required: {', '.join(missing)}")
            if self.state.to_type():
                return self._result(False, error=f"not yet typed: {', '.join(self.state.to_type())}")
            res = await self.crm.save()
            duplicate_note = None
            if res.status == "duplicate":
                duplicate_note = "EspoCRM warned that a similar contact might already exist (this is a shared demo); clicked Create anyway."
                await self.crm.point_at(".modal-dialog button[data-name=save]", "Similar contact exists: create anyway")
                res = await self.crm.resolve_duplicate(create_anyway=True)
            if res.status != "saved" or not res.record_id:
                return self._result(False, save_status=res.status, messages=res.messages)
            return await self._verify(res.record_id, duplicate_note)
        return await self._run("save_contact", {}, go)

    async def _verify(self, record_id: str, note: str | None = None) -> dict[str, Any]:
        rec = await self.crm.read_record(record_id)
        if rec is None:
            return self._result(False, error="Saved, but the record could not be read back", record_id=record_id)
        ours = {"account": rec["account"], "title": rec["salutationName"],
                "email_2": rec["emailAddress2"], "phone_2": rec["phoneNumber2"],
                "phone_type": rec["phoneType"], "phone_2_type": rec["phoneType2"],
                **{ours_name: rec.get(espo, "") for ours_name, espo in ESPO_TEXT_FIELDS.items()}}
        mismatches = self.state.mark_saved(record_id, ours)
        facts: dict[str, Any] = {"record_id": record_id, "record": {k: v for k, v in ours.items() if v}}
        if note:
            facts["note"] = note
        if mismatches:
            return self._result(False, verified=False, mismatches=mismatches, **facts)
        return self._result(True, verified=True, **facts)

    async def verify_record(self) -> dict[str, Any]:
        async def go():
            if not self.state.record_id:
                return self._result(False, error="Nothing has been saved yet in this contact.")
            return await self._verify(self.state.record_id)
        return await self._run("verify_record", {}, go)

    async def cancel_contact(self) -> dict[str, Any]:
        async def go():
            was_on_form = self.crm.on_create_form()
            await self.crm.cancel()
            for f in self.state.fields.values():
                if f.status in (FieldStatus.TYPED, FieldStatus.MISMATCH):
                    f.status = FieldStatus.HEARD
            return self._result(True, cancelled=was_on_form, saved=False, note="Nothing was saved.")
        return await self._run("cancel_contact", {}, go)

    async def read_screen(self) -> dict[str, Any]:
        async def go():
            return self._result(True, screen=await self.crm.read_screen())
        return await self._run("read_screen", {}, go)
