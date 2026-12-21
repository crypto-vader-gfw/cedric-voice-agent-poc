"""Every field Cedric can fill lands in the saved record (read back by ID)."""

import pytest

from agent.browser.tools import BrowserTools
from agent.state import SAMPLE_CONTACT, CallState

pytestmark = [pytest.mark.browser, pytest.mark.asyncio(loop_scope="session")]


async def test_full_sample_saved_and_verified(espo, last_name):
    state = CallState.with_sample()
    state.set_value("last_name", last_name)  # tagged test name, cleaned up by the fixture
    tools = BrowserTools(espo, state)
    res = await tools.fill_form()
    assert res["ok"] and res.get("all_typed"), res
    res = await tools.save_contact()
    assert res.get("verified") is True, res
    rec = res["record"]
    for field in SAMPLE_CONTACT:
        expected = last_name if field == "last_name" else SAMPLE_CONTACT[field]
        assert rec.get(field, "").casefold() == expected.casefold(), (field, rec.get(field))


async def test_second_email_and_phone_saved(espo, last_name):
    state = CallState.with_sample()
    state.set_value("last_name", last_name)
    state.set_value("email_2", "jane@janedoe.dev")
    state.set_value("phone_2", "+14155550199")
    state.set_value("phone_type", "Office")
    state.set_value("phone_2_type", "Home")
    tools = BrowserTools(espo, state)
    res = await tools.fill_form()
    assert res["ok"] and res.get("all_typed"), res
    assert state.ownership_explained
    page = (await tools.read_form())["page"]  # what "what have you done so far?" sees
    assert page["title"] == "Ms." and page["city"] == "San Francisco", page
    assert page["email_2"] == "jane@janedoe.dev", page
    assert page["phone_type"] == "Office" and page["phone_2_type"] == "Home", page
    res = await tools.save_contact()
    assert res.get("verified") is True, res
    assert res["record"]["email_2"] == "jane@janedoe.dev"
    assert res["record"]["phone_2"].replace(" ", "") == "+14155550199"
    assert res["record"]["phone_type"] == "Office" and res["record"]["phone_2_type"] == "Home"
