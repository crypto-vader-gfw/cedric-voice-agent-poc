"""Shared fixtures. `espo`: real EspoCRM demo in local headless Chrome, one browser per test session."""

import random

import pytest
import pytest_asyncio

from agent.browser.chromium import ChromiumBackend
from agent.browser.espocrm import EspoCRM
from agent.config import load_settings

RUN_TAG = f"Testcedric{random.randint(10000, 99999)}"


@pytest_asyncio.fixture(loop_scope="session", scope="session")
async def espo():
    settings = load_settings()
    backend = ChromiumBackend(settings)
    page = await backend.start()
    crm = EspoCRM(page, settings.espo_url, point_delay=0, type_delay_ms=5)
    await crm.login()
    crm.created_ids = []  # type: ignore[attr-defined]
    yield crm
    # Delete only records this run created (the shared demo holds other people's data).
    status, body = await crm.api(
        f"Contact?where[0][type]=equals&where[0][attribute]=lastName&where[0][value]={RUN_TAG}&select=id"
    )
    ids = set(crm.created_ids) | ({r["id"] for r in body.get("list", [])} if status == 200 else set())
    for rid in ids:
        await crm.api(f"Contact/{rid}", "DELETE")
    await backend.close()


@pytest.fixture
def last_name():
    return RUN_TAG
