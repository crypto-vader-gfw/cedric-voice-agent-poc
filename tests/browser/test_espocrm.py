import pytest

pytestmark = [pytest.mark.browser, pytest.mark.asyncio(loop_scope="session")]


async def test_logged_in_and_overlay_loaded(espo):
    assert await espo.is_logged_in()
    assert await espo.page.evaluate("() => typeof window.__cedric?.pointAt") == "function"


async def test_open_create_form(espo):
    await espo.open_create_form()
    assert espo.hash().startswith("#Contact/create")
    form = await espo.read_form()
    assert form["firstName"] == "" and form["lastName"] == ""


async def test_text_fields_read_back(espo, last_name):
    await espo.open_create_form()
    assert await espo.set_text("firstName", "Jane") == "Jane"
    assert await espo.set_text("lastName", last_name) == last_name
    assert await espo.set_text("emailAddress", "jane.doe@example.com") == "jane.doe@example.com"
    assert await espo.set_text("phoneNumber", "+1 555 0100") == "+1 555 0100"
    form = await espo.read_form()
    assert (form["firstName"], form["lastName"], form["emailAddress"]) == ("Jane", last_name, "jane.doe@example.com")


async def test_correction_retypes_field(espo):
    assert espo.on_create_form()
    assert await espo.set_text("firstName", "Janet") == "Janet"
    assert (await espo.read_form())["firstName"] == "Janet"


async def test_account_exact_match(espo):
    assert await espo.set_account("Stratabiz") == {"status": "selected", "value": "Stratabiz"}
    assert await espo.read_accounts() == ["Stratabiz"]


async def test_account_correction_replaces(espo):
    res = await espo.set_account("National Lumber")
    assert res["status"] == "selected"
    assert await espo.read_accounts() == ["National Lumber"]


async def test_account_exact_beats_longer_name(espo):
    res = await espo.set_account("Irving's Sport Goods")
    assert res == {"status": "selected", "value": "Irving's Sport Goods"}


async def test_account_ambiguous(espo):
    res = await espo.set_account("Irving")
    assert res["status"] == "ambiguous"
    assert set(res["options"]) >= {"Irving's Sport Goods", "Irving's Sport Goods Branch"}


async def test_account_not_found(espo):
    assert (await espo.set_account("Zzqx Nonexistent Corp"))["status"] == "not_found"


# The save test must not look like an earlier record, or EspoCRM shows its duplicate warning:
# the all-fields tests already saved "Jane <run tag>", and the shared demo may hold any fixed email.
FIRST = "Jill"


def _email(last_name: str) -> str:
    """Unique per run."""
    return f"{last_name.lower()}@example.com"


async def test_save_and_verify_by_id(espo, last_name):
    await espo.open_create_form()  # leaves the dirty form (confirms the dialog)
    await espo.set_text("firstName", FIRST)
    await espo.set_text("lastName", last_name)
    await espo.set_text("emailAddress", _email(last_name))
    await espo.set_account("Stratabiz")
    result = await espo.save()
    assert result.status == "saved", result
    espo.created_ids.append(result.record_id)
    rec = await espo.read_record(result.record_id)
    assert rec["firstName"] == FIRST and rec["lastName"] == last_name
    assert rec["account"] == "Stratabiz" and rec["emailAddress"] == _email(last_name)


async def test_duplicate_dialog_then_cancel(espo, last_name):
    await espo.open_create_form()
    await espo.set_text("firstName", FIRST)
    await espo.set_text("lastName", last_name)
    await espo.set_text("emailAddress", _email(last_name))
    result = await espo.save()
    assert result.status == "duplicate", result
    assert "already exist" in result.dialog_text
    assert (await espo.resolve_duplicate(create_anyway=False)).status == "cancelled"
    assert espo.on_create_form()


async def test_cancel_leaves_dirty_form(espo):
    await espo.cancel()
    assert not espo.on_create_form()


async def test_missing_last_name_is_invalid(espo):
    await espo.open_create_form()
    await espo.set_text("firstName", "OnlyFirst")
    result = await espo.save()
    assert result.status == "invalid"
    assert any("Last Name" in m for m in result.messages), result.messages
    await espo.cancel()


async def test_read_screen(espo):
    await espo.open_create_form()
    screen = await espo.read_screen()
    assert screen["url_hash"].startswith("#Contact/create")
    assert screen["logged_in"] and "form" in screen
    await espo.cancel()
