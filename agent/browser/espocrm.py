"""EspoCRM page object: every action reads its result back from the page.

Selectors and behaviour observed on demo.us.espocrm.com (2026-12-20/21); see workflow §4.
Navigation goes through the UI (Contacts nav → Create), as a viewer would see it;
jumping by URL right after a save does not always render the form.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Any

from playwright.async_api import Page
from playwright.async_api import TimeoutError as PWTimeout

# Text fields: our field name -> input selector.
TEXT_FIELDS: dict[str, str] = {
    "firstName": "input[data-name=firstName]",
    "lastName": "input[data-name=lastName]",
    "emailAddress": ".cell[data-name=emailAddress] input.email-address",
    "phoneNumber": ".cell[data-name=phoneNumber] input.phone-number",
    "addressStreet": "textarea[data-name=addressStreet]",
    "addressCity": "input[data-name=addressCity]",
    "addressState": "input[data-name=addressState]",
    "addressPostalCode": "input[data-name=addressPostalCode]",
    "addressCountry": "input[data-name=addressCountry]",
    "birthday": "input[data-name=birthday]",
    "description": "textarea[data-name=description]",
}
ACCOUNT_INPUT = ".cell[data-name=accounts] input.main-element"
ACCOUNT_CELL = ".cell[data-name=accounts]"
NAV_CONTACTS = "a[href='#Contact']"
CREATE_BUTTON = "a[data-action=create]"
SAVE_BUTTON = "button[data-action=save]"
CANCEL_BUTTON = "button[data-action=cancel]"
MODAL = ".modal-dialog"
SUGGESTION = ".autocomplete-suggestion"

FIELD_LABELS = {
    "firstName": "First Name",
    "lastName": "Last Name",
    "account": "Account",
    "emailAddress": "Email",
    "phoneNumber": "Phone",
    "addressStreet": "Address: street",
    "addressCity": "Address: city",
    "addressState": "Address: state",
    "addressPostalCode": "Address: postal code",
    "addressCountry": "Address: country",
    "birthday": "Birthday",
    "description": "Description",
}

_VISIBLE_MODALS_JS = """() => [...document.querySelectorAll('.modal-dialog')]
  .filter(d => d.offsetParent)
  .map(d => ({
    body: (d.querySelector('.modal-body')?.innerText || '').trim(),
    buttons: [...d.querySelectorAll('.modal-footer button, button[data-name]')]
      .filter(b => b.offsetParent).map(b => b.dataset.name || b.dataset.action || b.innerText.trim()),
  }))"""

_READ_FORM_JS = """(fields) => {
  const val = s => { const e = document.querySelector(s); return e ? e.value : null; };
  const out = {};
  for (const [k, s] of Object.entries(fields)) out[k] = val(s);
  const cell = document.querySelector('.cell[data-name=accounts]');
  out.accounts = cell ? [...cell.querySelectorAll('.link-container .link-item, .link-container > div')]
      .map(e => e.innerText.replace(/\\u00a0/g, ' ').trim()).filter(Boolean) : [];
  out.salutationName = val('select[data-name=salutationName]');
  const all = s => [...document.querySelectorAll(s)].map(e => e.value);
  out.emails = all('.cell[data-name=emailAddress] input.email-address');
  out.phones = all('.cell[data-name=phoneNumber] input.phone-number');
  out.phoneTypes = all('.cell[data-name=phoneNumber] select[data-property-type=type]');
  out.errors = [...document.querySelectorAll('.cell.has-error')].map(c => c.dataset.name);
  out.messages = [...document.querySelectorAll('.popover')].filter(p => p.offsetParent)
      .map(p => p.innerText.trim()).filter(Boolean);
  return out;
}"""


class BrowserActionError(RuntimeError):
    """An action did not reach its expected page state."""


@dataclass
class SaveResult:
    status: str  # saved | duplicate | invalid | timeout
    record_id: str | None = None
    messages: list[str] = field(default_factory=list)
    dialog_text: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v not in (None, [])}


class EspoCRM:
    def __init__(
        self,
        page: Page,
        base_url: str,
        *,
        point_delay: float = 0.5,
        type_delay_ms: int = 35,
        timeout_ms: int = 10_000,
    ):
        self.page = page
        self.base_url = base_url.rstrip("/")
        self.point_delay = point_delay
        self.type_delay_ms = type_delay_ms
        self.timeout_ms = timeout_ms

    # ---- overlay -------------------------------------------------------
    async def point_at(self, selector: str, caption: str | None = None) -> None:
        """Move Cedric's cursor to the element and pause so viewers can follow."""
        try:
            await self.page.evaluate(
                "([s, c]) => window.__cedric && window.__cedric.pointAt(s, c)", [selector, caption]
            )
        except Exception:
            return
        if self.point_delay:
            await asyncio.sleep(self.point_delay)

    async def clear_pointer(self) -> None:
        try:
            await self.page.evaluate("() => window.__cedric && window.__cedric.clear()")
        except Exception:
            pass

    # ---- session -------------------------------------------------------
    async def is_logged_in(self) -> bool:
        return await self.page.locator(NAV_CONTACTS).first.is_visible()

    async def login(self) -> None:
        await self.page.goto(self.base_url, wait_until="domcontentloaded")
        login_btn = self.page.locator("#btn-login")
        nav = self.page.locator(NAV_CONTACTS).first
        await login_btn.or_(nav).first.wait_for(timeout=self.timeout_ms * 2)
        if await login_btn.is_visible():
            await self.point_at("#btn-login", "Logging in to the demo")
            await login_btn.click()
        await nav.wait_for(timeout=self.timeout_ms * 2)
        await self.clear_pointer()

    # ---- navigation ----------------------------------------------------
    async def _confirm_leave_if_asked(self) -> bool:
        """EspoCRM asks 'Are you sure you want to leave the form?' when leaving unsaved edits."""
        btn = self.page.locator(f"{MODAL} button[data-name=confirm]")
        try:
            await btn.wait_for(state="visible", timeout=800)
        except PWTimeout:
            return False
        await btn.click()
        return True

    async def open_contacts(self) -> None:
        await self.point_at(NAV_CONTACTS, "Contacts, in the left menu")
        await self.page.locator(NAV_CONTACTS).first.click()
        await self._confirm_leave_if_asked()
        await self.page.locator(CREATE_BUTTON).wait_for(timeout=self.timeout_ms)
        if not self.hash().startswith("#Contact"):
            raise BrowserActionError(f"expected Contacts list, at {self.hash()}")

    async def open_create_form(self) -> None:
        if not self.hash().startswith("#Contact") or "/" in self.hash():
            await self.open_contacts()
        await self.point_at(CREATE_BUTTON, "Create Contact, top right")
        await self.page.locator(CREATE_BUTTON).click()
        await self.page.locator(TEXT_FIELDS["firstName"]).wait_for(timeout=self.timeout_ms)
        await self.clear_pointer()
        if not self.hash().startswith("#Contact/create"):
            raise BrowserActionError(f"expected create form, at {self.hash()}")

    def hash(self) -> str:
        url = self.page.url
        return url[url.index("#"):] if "#" in url else ""

    def on_create_form(self) -> bool:
        return self.hash().startswith("#Contact/create")

    # ---- fields --------------------------------------------------------
    async def set_text(self, name: str, value: str, caption: str | None = None) -> str:
        """Type `value` into a text field and return what the page now shows."""
        selector = TEXT_FIELDS[name]
        await self.point_at(selector, caption or FIELD_LABELS.get(name))
        box = self.page.locator(selector)
        await box.click()
        await box.fill("")
        await box.press_sequentially(value, delay=self.type_delay_ms)
        # Close any suggestion list or date picker without Escape (Escape cancels the form).
        await box.evaluate("e => e.blur()")
        await self.page.wait_for_timeout(150)
        return await box.input_value()

    # Extra email / phone rows: EspoCRM adds a row with the "+" button under the first one.
    ROWS = {
        "email": (".cell[data-name=emailAddress] input.email-address", ".cell[data-name=emailAddress] button[data-action=addEmailAddress]"),
        "phone": (".cell[data-name=phoneNumber] input.phone-number", ".cell[data-name=phoneNumber] button[data-action=addPhoneNumber]"),
    }

    async def set_row_text(self, kind: str, index: int, value: str, caption: str) -> str:
        """Type into row `index` (0 = first) of the email or phone list, adding rows with "+"."""
        inputs, add = self.ROWS[kind]
        rows = self.page.locator(inputs)
        while await rows.count() <= index:
            await self.point_at(add, f"Add another {kind}")
            await self.page.locator(add).first.click()
            await self.page.wait_for_timeout(250)
        box = rows.nth(index)
        await box.scroll_into_view_if_needed()
        await self.point_at(f"{inputs} >> nth={index}", caption)
        await box.click()
        await box.fill("")
        await box.press_sequentially(value, delay=self.type_delay_ms)
        await box.evaluate("e => e.blur()")
        await self.page.wait_for_timeout(150)
        return await box.input_value()

    async def explain_ownership_fields(self) -> None:
        """Point at Assigned User and Teams (read-only in this demo)."""
        await self.point_at(".cell[data-name=assignedUser]", "Assigned User: who owns this contact")
        await self.page.wait_for_timeout(2500)
        await self.point_at(".cell[data-name=teams]", "Teams: which teams can see it")
        await self.page.wait_for_timeout(2500)

    async def set_phone_type(self, index: int, value: str) -> str:
        """Pick Mobile / Office / Home / Fax / Other for phone row `index`; return what it shows."""
        cell = f".cell[data-name=phoneNumber] .selectize-control >> nth={index}"
        await self.point_at(cell, f"Phone type: {value}")
        control = self.page.locator(".cell[data-name=phoneNumber] .selectize-control").nth(index)
        await control.locator(".selectize-input").click()
        option = control.locator(f".selectize-dropdown .option[data-value='{value}']")
        await option.wait_for(timeout=self.timeout_ms)
        await option.click()
        await self.page.wait_for_timeout(150)
        return await self.page.locator(".cell[data-name=phoneNumber] select[data-property-type=type]").nth(index).evaluate("e => e.value")

    async def set_salutation(self, value: str) -> str:
        """Pick a title (Mr., Ms., Mrs., Dr.) from the salutation dropdown; return what it shows."""
        cell = ".cell[data-name=name] .selectize-control"
        await self.point_at(cell, f"Title: {value}")
        await self.page.locator(f"{cell} .selectize-input").click()
        option = self.page.locator(f"{cell} .selectize-dropdown .option[data-value='{value}']")
        await option.wait_for(timeout=self.timeout_ms)
        await option.click()
        await self.page.wait_for_timeout(150)
        return await self.page.locator("select[data-name=salutationName]").evaluate("e => e.value")

    async def clear_accounts(self) -> None:
        cell = self.page.locator(ACCOUNT_CELL)
        for _ in range(5):
            remove = cell.locator("[data-action=clearLink], .link-container a.pull-right, .link-container .remove-link")
            if not await remove.count():
                return
            await remove.first.click()

    async def set_account(self, name: str) -> dict[str, Any]:
        """Pick an existing account by exact name (case-insensitive).

        Returns {"status": "selected", "value"} | {"status": "ambiguous", "options"} |
        {"status": "not_found"}.
        """
        await self.clear_accounts()
        await self.point_at(ACCOUNT_INPUT, "Accounts: the company")
        box = self.page.locator(ACCOUNT_INPUT)
        await box.click()
        await box.fill("")
        await box.press_sequentially(name, delay=self.type_delay_ms)
        options = await self._suggestions()
        exact = [o for o in options if o.casefold() == name.strip().casefold()]
        if len(exact) == 1 or (len(options) == 1 and not exact and options[0].casefold().startswith(name.strip().casefold())):
            choice = exact[0] if exact else options[0]
            # Exact-text match so "Irving's Sport Goods" never picks "... Branch".
            await self.page.locator(SUGGESTION).filter(
                has_text=re.compile(rf"^\s*{re.escape(choice)}\s*$")
            ).first.click()
            shown = await self.read_accounts()
            if choice in shown:
                return {"status": "selected", "value": choice}
            return {"status": "mismatch", "value": choice, "page": shown}
        await box.fill("")
        # Not Escape: in EspoCRM forms Escape means Cancel ("leave the form?").
        await box.evaluate("e => e.blur()")
        if options:
            return {"status": "ambiguous", "options": options}
        return {"status": "not_found"}

    async def _suggestions(self, wait_s: float = 3.0) -> list[str]:
        deadline = time.monotonic() + wait_s
        last: list[str] = []
        stable = 0
        while time.monotonic() < deadline:
            current = await self.page.evaluate(
                """() => [...document.querySelectorAll('.autocomplete-suggestion')]
                   .filter(e => e.offsetParent).map(e => e.textContent.trim())"""
            )
            if current and current == last:
                stable += 1
                if stable >= 2:
                    return current
            else:
                stable = 0
            last = current
            await asyncio.sleep(0.25)
        return last

    async def read_accounts(self) -> list[str]:
        return (await self.read_form())["accounts"]

    async def read_form(self) -> dict[str, Any]:
        return await self.page.evaluate(_READ_FORM_JS, TEXT_FIELDS)

    # ---- save / cancel -------------------------------------------------
    async def visible_modals(self) -> list[dict[str, Any]]:
        return await self.page.evaluate(_VISIBLE_MODALS_JS)

    async def save(self) -> SaveResult:
        await self.point_at(SAVE_BUTTON, "Save")
        await self.page.locator(SAVE_BUTTON).first.click()
        return await self._await_save_outcome()

    async def _await_save_outcome(self) -> SaveResult:
        deadline = time.monotonic() + self.timeout_ms / 1000
        while time.monotonic() < deadline:
            m = re.search(r"#Contact/view/([A-Za-z0-9]+)", self.page.url)
            if m:
                await self.clear_pointer()
                return SaveResult("saved", record_id=m.group(1))
            modals = await self.visible_modals()
            if modals and "already exist" in modals[0]["body"]:
                return SaveResult("duplicate", dialog_text=modals[0]["body"])
            form = await self.read_form()
            if form["errors"]:
                return SaveResult("invalid", messages=form["messages"] or [f"{e} is invalid" for e in form["errors"]])
            await asyncio.sleep(0.25)
        return SaveResult("timeout")

    async def resolve_duplicate(self, create_anyway: bool) -> SaveResult:
        """Answer the 'might already exist' dialog."""
        name = "save" if create_anyway else "cancel"
        await self.page.locator(f"{MODAL} button[data-name={name}]").click()
        if create_anyway:
            return await self._await_save_outcome()
        return SaveResult("cancelled")

    async def cancel(self) -> None:
        """Leave the create form without saving."""
        if not self.on_create_form():
            return
        await self.point_at(CANCEL_BUTTON, "Cancel: nothing is saved")
        await self.page.locator(CANCEL_BUTTON).first.click()
        await self._confirm_leave_if_asked()
        await self.clear_pointer()
        deadline = time.monotonic() + self.timeout_ms / 1000
        while self.on_create_form() and time.monotonic() < deadline:
            await asyncio.sleep(0.2)
        if self.on_create_form():
            raise BrowserActionError("still on the create form after Cancel")

    # ---- reading records ----------------------------------------------
    async def api(self, path: str, method: str = "GET") -> tuple[int, Any]:
        """Call the EspoCRM REST API from inside the page (uses the logged-in session)."""
        return await self.page.evaluate(
            """async ([path, method]) => {
                 const r = await fetch('api/v1/' + path, {method, headers: {Accept: 'application/json'}});
                 const t = await r.text();
                 let body = t; try { body = JSON.parse(t); } catch (e) {}
                 return [r.status, body];
               }""",
            [path, method],
        )

    async def read_record(self, record_id: str) -> dict[str, Any] | None:
        status, body = await self.api(f"Contact/{record_id}")
        if status != 200 or not isinstance(body, dict):
            return None
        return {
            "id": body.get("id"),
            "salutationName": body.get("salutationName") or "",
            "firstName": body.get("firstName") or "",
            "lastName": body.get("lastName") or "",
            "account": body.get("accountName") or "",
            "emailAddress": body.get("emailAddress") or "",
            "emailAddress2": next((e.get("emailAddress", "") for e in body.get("emailAddressData") or []
                                   if not e.get("primary")), ""),
            "phoneNumber": body.get("phoneNumber") or "",
            "phoneNumber2": next((p.get("phoneNumber", "") for p in body.get("phoneNumberData") or []
                                  if not p.get("primary")), ""),
            "phoneType": next((p.get("type", "") for p in body.get("phoneNumberData") or [] if p.get("primary")), ""),
            "phoneType2": next((p.get("type", "") for p in body.get("phoneNumberData") or []
                                if not p.get("primary")), ""),
            "addressStreet": body.get("addressStreet") or "",
            "addressCity": body.get("addressCity") or "",
            "addressState": body.get("addressState") or "",
            "addressPostalCode": body.get("addressPostalCode") or "",
            "addressCountry": body.get("addressCountry") or "",
            "birthday": body.get("birthday") or "",
            "description": body.get("description") or "",
        }

    async def read_screen(self) -> dict[str, Any]:
        info: dict[str, Any] = await self.page.evaluate(
            """() => ({
                 title: document.title,
                 heading: (document.querySelector('.page-header')?.innerText || '').trim().slice(0, 120),
               })"""
        )
        info["url_hash"] = self.hash()
        info["logged_in"] = await self.is_logged_in()
        info["dialogs"] = await self.visible_modals()
        if self.on_create_form():
            info["form"] = await self.read_form()
        return info
