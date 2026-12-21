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
