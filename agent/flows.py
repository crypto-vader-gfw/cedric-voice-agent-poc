"""Pipecat Flows graph for the Create Contact demo (spec §7).

greet → collect → navigate → fill → review → done (→ collect for another contact)
Global functions in every node: get_status, read_screen, cancel_contact, out_of_scope, end_call.

Deviation from spec §7.1: save_contact saves *and* verifies by record ID in one call (one
model round-trip less); verify_record stays available for status questions.
"""

from __future__ import annotations

from typing import Any

from pipecat.flows import FlowManager, FlowsFunctionSchema, NodeConfig

from agent import prompts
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

    def navigate_node(self) -> NodeConfig:
        return self._node("navigate", prompts.NAVIGATE, [self._open_create_form()])

    def fill_node(self) -> NodeConfig:
        order = ", ".join(FIELD_LABELS[n] for n in self.state.to_type()) or "nothing left"
        return self._node("fill", prompts.FILL.format(order=order), [self._fill_field(), self._set_field(), self._read_form()])

    def review_node(self) -> NodeConfig:
        return self._node("review", prompts.REVIEW, [self._save_contact(), self._set_field(), self._read_form()])

    def done_node(self) -> NodeConfig:
        return self._node("done", prompts.DONE.format(record_id=self.state.record_id), [self._start_over()])

    def end_node(self) -> NodeConfig:
        node = self._node("end", prompts.END, [])
        node["functions"] = []
        node["post_actions"] = [{"type": "end_conversation"}]
        return node

    def _after_change(self) -> NodeConfig | None:
        """Where to go after set_field: on the form, retype; elsewhere stay."""
        if self.state.step in ("fill", "review") and self.state.to_type():
            return self.fill_node()
        if self.state.step == "greet":
            return self.collect_node()
        return None

    # ---- node functions -----------------------------------------------
    def _use_sample(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            return {"ok": True, "using": self.state.values(), "state": self.state.summary()}, self.navigate_node()
        return FlowsFunctionSchema(
            name="use_sample",
            description="The visitor is happy with the sample contact: start the demo with it.",
            properties={}, required=[], handler=handler,
        )

    def _set_field(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            field = args.get("field", "")
            if field not in self.state.fields:
                return {"ok": False, "error": f"unknown field {field}"}, None
            raw = (args.get("value") or "").strip()
            if field in ("first_name", "last_name") and self.state.fields[field].source == "sample":
                # A visitor-supplied name replaces the whole sample person, not just one field.
                self._drop_sample_identity()
            value, unsure = normalise(field, raw) if raw else ("", False)
            was_typed = self.state.fields[field].status in (FieldStatus.TYPED, FieldStatus.MISMATCH)
            self.state.set_value(field, value or None)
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
                "value": {"type": "string", "description": "The value as said; emails and phones may be spoken forms."},
            },
            required=["field", "value"], handler=handler,
        )

    def _drop_sample_identity(self) -> None:
        for n, f in self.state.fields.items():
            if f.source == "sample" and n in ("first_name", "last_name", "email"):
                self.state.set_value(n, None, source="sample")

    def _start_demo(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            if missing := self.state.missing_required():
                return {"ok": False, "missing": missing, "note": "Ask for these first.", "state": self.state.summary()}, None
            return {"ok": True, "state": self.state.summary()}, self.navigate_node()
        return FlowsFunctionSchema(
            name="start_demo", description="Details are settled: start doing it on screen.",
            properties={}, required=[], handler=handler,
        )

    def _open_create_form(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            res = await self.tools.open_create_form()
            return res, (self.fill_node() if res["ok"] else None)
        return FlowsFunctionSchema(
            name="open_create_form", description="Open Contacts and then Create Contact on screen.",
            properties={}, required=[], handler=handler,
        )

    def _fill_field(self) -> FlowsFunctionSchema:
        async def handler(args: dict, fm: FlowManager):
            res = await self.tools.fill_field(args.get("field", ""))
            if res.get("ok") and self.state.all_typed():
                return res, self.review_node()
            return res, None
        return FlowsFunctionSchema(
            name="fill_field", description="Type one field's current value into the form and read it back.",
            properties={"field": {"type": "string", "enum": FIELD_ENUM}}, required=["field"], handler=handler,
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
            return {"ok": True, "note": "Ready for another contact; sample loaded again.", "state": self.state.summary()}, self.collect_node()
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
            return res, self.collect_node()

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
            FlowsFunctionSchema(name="out_of_scope", description="The visitor asked for something other than adding a contact.",
                                properties={"request": {"type": "string"}}, required=["request"], handler=out_of_scope),
            FlowsFunctionSchema(name="end_call", description="The visitor wants to end the call.",
                                properties={}, required=[], handler=end_call),
        ]
