"""Run the YAML conversation scenarios against the real agent (Gemini + live demo, no audio)."""

from pathlib import Path

import pytest

from agent.state import ESPO_TEXT_FIELDS
import yaml

from agent.config import load_settings
from tests.conversations.harness import TextCall

SCENARIOS = yaml.safe_load((Path(__file__).parent / "scenarios.yaml").read_text(encoding="utf-8"))
pytestmark = [pytest.mark.llm, pytest.mark.browser, pytest.mark.asyncio(loop_scope="session")]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
async def test_scenario(espo, scenario):
    espo.point_delay = 0
    call = TextCall(load_settings(), espo)
    turns = scenario["turns"]
    async with call:
        for i, turn in enumerate(turns):
            await call.say(turn["user"], after_function=turn.get("after"))
            nxt = turns[i + 1] if i + 1 < len(turns) else None
            if nxt and nxt.get("after"):
                call.arm(nxt["after"])
            else:
                await call.wait_idle()
        record = await espo.read_record(call.state.record_id) if call.state.record_id else None
        print("\n" + call.transcript.dump())
        _check(scenario["expect"], call, record)


def _check(expect: dict, call: TextCall, record: dict | None):
    dump = "\n" + call.transcript.dump() + f"\nSTATE: {call.state.summary()}"
    if "saved" in expect:
        assert call.state.may_claim_saved() == expect["saved"], "saved mismatch" + dump
    if "record" in expect:
        assert record, "no record read back" + dump
        ours = {"account": record["account"], "title": record["salutationName"],
                "email_2": record["emailAddress2"], "phone_2": record["phoneNumber2"], "phone_type": record["phoneType"], "phone_2_type": record["phoneType2"], **{n: record.get(e, "") for n, e in ESPO_TEXT_FIELDS.items()}}
        for k, v in expect["record"].items():
            assert ours[k].casefold() == v.casefold(), f"record {k}={ours[k]!r}, expected {v!r}" + dump
    for fn in expect.get("calls_include", []):
        assert fn in call.transcript.calls, f"{fn} not called" + dump
    for fn in expect.get("calls_exclude", []):
        assert fn not in call.transcript.calls, f"{fn} was called" + dump
    if words := expect.get("agent_mentions_any"):
        text = call.transcript.agent_text().casefold()
        assert any(w.casefold() in text for w in words), f"agent never mentioned any of {words}" + dump
    if expect.get("no_guard_blocks"):
        assert not call.guard.blocked, f"claim guard blocked: {call.guard.blocked}" + dump
