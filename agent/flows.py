"""Pipecat Flows graph for the Create Contact demo (spec §7).

greet → collect → navigate → fill → review → done (→ collect for another contact)
Global functions in every node: get_status, read_screen, cancel_contact, out_of_scope, end_call.

Deviation from spec §7.1: save_contact saves *and* verifies by record ID in one call (one
model round-trip less); verify_record stays available for status questions.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pipecat.flows import FlowManager, FlowsFunctionSchema, NodeConfig

from agent import prompts

CHIPS: dict[str, list[str]] = {
    "greet": ["Go ahead", "Use my own details", "What fields are there?"],
    "collect": ["Go ahead"],
    "fill": ["Wait", "What have you done so far?"],
    "review": ["Save it", "Change the email", "Cancel"],
    "done": ["Add another contact", "That's all, thanks"],
    "cancelled": ["Use the sample", "Finish"],
    "end": [],
}
from agent.browser.tools import BrowserTools
from agent.speech_normalise import normalise
from agent.state import FIELD_LABELS, FIELD_ORDER, SAMPLE_CONTACT, CallState, FieldStatus

FIELD_ENUM = list(FIELD_ORDER)


class CedricFlow:
    def __init__(self, state: CallState, tools: BrowserTools):
        self.state = state
        self.tools = tools
        self.out_of_scope_requests: list[str] = []

    # ---- node builders -------------------------------------------------
    def _node(self, name: str, task: str, functions: list[FlowsFunctionSchema], **extra: Any) -> NodeConfig:
        self.state.step = name
        # Quick replies the page shows as tappable chips for this step.
        try:
            asyncio.get_running_loop().create_task(self.tools.notify("chips", {"chips": CHIPS.get(name, [])}))
        except RuntimeError:
            pass  # no running loop (unit tests)
        content = f"{task}\n\nCurrent state: {self.state.summary()}"
        return NodeConfig(
            name=name,
            role_message=prompts.ROLE,
            task_messages=[{"role": "developer", "content": content}],
            functions=functions + self._globals(),
            **extra,
        )

    def greet_node(self) -> NodeConfig:
        sample = f"{SAMPLE_CONTACT['first_name']} {SAMPLE_CONTACT['last_name']} from {SAMPLE_CONTACT['account']}"
        return self._node("greet", prompts.GREET.format(sample=sample), [self._use_sample(), self._set_field()])

    def collect_node(self) -> NodeConfig:
        return self._node("collect", prompts.COLLECT, [self._set_field(), self._start_demo()])

    def fill_node(self) -> NodeConfig:
        order = ", ".join(FIELD_LABELS[n] for n in self.state.to_type()) or "nothing left"
        return self._node("fill", prompts.FILL.format(order=order), [self._fill_form(), self._set_field(), self._read_form()])

    def review_node(self) -> NodeConfig:
        return self._node("review", prompts.REVIEW, [self._save_contact(), self._set_field(), self._read_form()])

    def done_node(self) -> NodeConfig:
        return self._node("done", prompts.DONE.format(record_id=self.state.record_id), [self._start_over()])

    def another_node(self) -> NodeConfig:
        return self._node("cancelled", prompts.ANOTHER, [self._use_sample(), self._set_field()])

    def cancelled_node(self) -> NodeConfig:
        return self._node("cancelled", prompts.CANCELLED, [self._use_sample(), self._set_field()])

    def end_node(self) -> NodeConfig:
        node = self._node("end", prompts.END, [])
        node["functions"] = []
        node["post_actions"] = [{"type": "end_conversation"}]
        return node

    def _after_change(self) -> NodeConfig | None:
        """Where to go after set_field.

        On the form: retype. Before starting: as soon as a first and last name exist, go
        straight to filling, so starting never depends on the model remembering to call
        start_demo after saying it will.
        """
        if self.state.step in ("fill", "review") and self.state.to_type():
            return self.fill_node()
        if self.state.step in ("greet", "collect", "cancelled"):
            if not self.state.missing_required():
                return self.fill_node()
            if self.state.step != "collect":
                return self.collect_node()
        return None

    # ---- node functions -----------------------------------------------
    def _use_sample(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            if not args.get("visitor_agreed"):
                return {"ok": False, "started": False,
                        "note": "Not started: the visitor hasn't agreed yet. Answer what they said, then ask if you should start."}, None
            return {"ok": True, "using": self.state.values(), "state": self.state.summary()}, self.fill_node()
        return FlowsFunctionSchema(
            name="use_sample",
            description="The visitor is happy with the sample contact: start the demo with it.",
            properties={"visitor_agreed": {"type": "boolean", "description":
                        "True only if the visitor's latest message says to start or accepts the sample (yes, go ahead, use her). False if it was a question."}},
            required=["visitor_agreed"], handler=handler,
        )

    def _set_field(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            field = args.get("field", "")
            if field not in self.state.fields:
                return {"ok": False, "error": f"unknown field {field}"}, None
            raw = (args.get("value") or "").strip()
            value, unsure = normalise(field, raw) if raw else ("", False)
            was_typed = self.state.fields[field].status in (FieldStatus.TYPED, FieldStatus.MISMATCH)
            self.state.set_value(field, value or None)
            if field in ("first_name", "last_name"):
                self._refresh_sample_email()
                title = self.state.fields["title"]
                if title.source == "sample" and title.value:
                    self.state.set_value("title", None, source="sample")  # don't assume a new person's title
            self.tools.state.record("set_field", {"field": field, "value": raw}, {"ok": True, "value": value})
            result = {
                "ok": True, "field": field, "value": value or None,
                "needs_confirmation": unsure,
                "will_retype": was_typed and bool(value),
                "state": self.state.summary(),
            }
            if unsure:
                result["note"] = "This doesn't look valid. Read it back and ask the visitor to confirm or spell it."
            return result, self._after_change()
        return FlowsFunctionSchema(
            name="set_field",
            description="Record a contact detail the visitor gave or changed. Use an empty value to clear a field.",
            properties={
                "field": {"type": "string", "enum": FIELD_ENUM},
                "value": {"type": "string", "description": "The value as said; emails and phones may be spoken forms. Birthday as YYYY-MM-DD. Title is one of Mr., Ms., Mrs., Dr. Use email_2 / phone_2 for an additional email or phone; never overwrite the first one unless asked. phone_type / phone_2_type is one of Mobile, Office, Home, Fax, Other (work = Office, cell = Mobile). Each address part goes in its own field (street, city, state, postal_code, country); never put an address, phone or birthday in description."},
            },
            required=["field", "value"], handler=handler,
        )

    def _refresh_sample_email(self) -> None:
        """The sample email is built from the name; keep it in step when the name changes."""
        email = self.state.fields["email"]
        if email.source != "sample" or not email.value:
            return
        first = (self.state.fields["first_name"].value or "").lower().replace(" ", "")
        last = (self.state.fields["last_name"].value or "").lower().replace(" ", "")
        new = ".".join(x for x in (first, last) if x) + "@" + email.value.split("@")[-1]
        if new != email.value:
            self.state.set_value("email", new, source="sample")

    def _start_demo(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            if missing := self.state.missing_required():
                return {"ok": False, "missing": missing, "note": "Ask for these first.", "state": self.state.summary()}, None
            return {"ok": True, "state": self.state.summary()}, self.fill_node()
        return FlowsFunctionSchema(
            name="start_demo", description="Details are settled: start doing it on screen.",
            properties={}, required=[], handler=handler,
        )

    def _fill_form(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            res = await self.tools.fill_form()
            if res.get("ok") and self.state.all_typed():
                return res, self.review_node()
            return res, None
        return FlowsFunctionSchema(
            name="fill_form",
            description="Open Create Contact if needed and type every field still to type, narrating each one aloud. "
                        "Stops early if the visitor speaks.",
            properties={}, required=[], handler=handler,
        )

    def _read_form(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            return await self.tools.read_form(), None
        return FlowsFunctionSchema(
            name="read_form", description="Read what the form on screen currently shows.",
            properties={}, required=[], handler=handler,
        )

    def _save_contact(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            if not args.get("visitor_confirmed"):
                return {"ok": False, "error": "Ask the visitor to confirm saving first."}, None
            res = await self.tools.save_contact()
            if res.get("ok") and self.state.may_claim_saved():
                return res, self.done_node()
            if self.state.to_type():
                return res, self.fill_node()
            return res, None
        return FlowsFunctionSchema(
            name="save_contact",
            description="Click Save, then verify the saved record. Only after the visitor agreed to save.",
            properties={"visitor_confirmed": {"type": "boolean", "description": "True only if the visitor said to save."}},
            required=["visitor_confirmed"], handler=handler,
        )

    def _start_over(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            self.state.reset_for_new_contact()
            return {"ok": True, "note": "Ready for another contact; sample loaded again.", "state": self.state.summary()}, self.another_node()
        return FlowsFunctionSchema(
            name="start_over", description="Add another contact.", properties={}, required=[], handler=handler,
        )

    # ---- global functions ---------------------------------------------
    def _globals(self) -> list[FlowsFunctionSchema]:
        async def get_status(args: dict, fm: FlowManager):
            facts: dict[str, Any] = {"ok": True, "state": self.state.summary(),
                                     "done_actions": [f"{h.action}({h.args}) -> {'ok' if h.ok else 'failed'}" for h in self.state.history[-8:]]}
            if self.tools.crm.on_create_form():
                facts["form_on_screen"] = (await self.tools.read_form()).get("page")
            if self.state.saved_contacts:
                facts["saved_earlier_this_call"] = self.state.saved_contacts
            return facts, None

        async def read_screen(args: dict, fm: FlowManager):
            return await self.tools.read_screen(), None

        async def cancel_contact(args: dict, fm: FlowManager):
            res = await self.tools.cancel_contact()
            return res, self.cancelled_node()

        async def out_of_scope(args: dict, fm: FlowManager):
            self.out_of_scope_requests.append(args.get("request", ""))
            return {"ok": True, "guidance": prompts.OUT_OF_SCOPE, "state": self.state.summary()}, None

        async def end_call(args: dict, fm: FlowManager):
            return {"ok": True}, self.end_node()

        return [
            FlowsFunctionSchema(name="get_status", description="What has been done so far and what the screen shows. Use when asked what you did.",
                                properties={}, required=[], handler=get_status),
            FlowsFunctionSchema(name="read_screen", description="Look at what is on screen now.",
                                properties={}, required=[], handler=read_screen),
            FlowsFunctionSchema(name="cancel_contact", description="Stop adding this contact without saving.",
                                properties={}, required=[], handler=cancel_contact),
            FlowsFunctionSchema(name="out_of_scope", description="The visitor asked you to DO a different task (not adding this contact) or asked about something unrelated to EspoCRM. Not for questions about the contact form, its fields or what you're doing: answer those yourself.",
                                properties={"request": {"type": "string"}}, required=["request"], handler=out_of_scope),
            FlowsFunctionSchema(name="end_call", description="The visitor wants to end the call.",
                                properties={}, required=[], handler=end_call),
        ]
