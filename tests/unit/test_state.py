from agent.state import CallState, FieldStatus


def test_sample_loaded_as_heard():
    s = CallState.with_sample()
    assert s.fields["first_name"].value == "Jane"
    assert s.fields["account"].value == "Stratabiz"
    assert s.to_type() == ["first_name", "last_name", "account", "email"]
    assert not s.may_claim_saved()


def test_correction_after_typing_requires_retype():
    s = CallState.with_sample()
    s.mark_typed("first_name", "Jane")
    assert s.fields["first_name"].status == FieldStatus.TYPED
    s.set_value("first_name", "Janet")
    assert s.fields["first_name"].status == FieldStatus.HEARD
    assert s.fields["first_name"].source == "visitor"
    assert "first_name" in s.to_type()


def test_mismatch_on_readback():
    s = CallState.with_sample()
    s.mark_typed("email", "jane.doe@stratabiz.co")
    assert s.fields["email"].status == FieldStatus.MISMATCH
    assert "email" in s.to_type()


def test_may_claim_saved_only_after_full_match():
    s = CallState.with_sample()
    for n in s.to_type():
        s.mark_typed(n, s.fields[n].value)
    assert s.all_typed() and not s.may_claim_saved()
    bad = {"first_name": "Jane", "last_name": "Doe", "account": "", "email": "jane.doe@stratabiz.com"}
    assert s.mark_saved("abc", bad) == ["account"]
    assert not s.may_claim_saved()
    good = dict(bad, account="Stratabiz")
    assert s.mark_saved("abc", good) == []
    assert s.may_claim_saved() and s.record_id == "abc"
    assert "saved as record abc" in s.summary()


def test_new_contact_resets_but_remembers():
    s = CallState.with_sample()
    s.record_id = "abc"
    s.reset_for_new_contact()
    assert s.record_id is None and s.saved_contacts[0]["id"] == "abc"


def test_clearing_a_field():
    s = CallState.with_sample()
    s.set_value("email", None)
    assert s.fields["email"].status == FieldStatus.EMPTY
    assert "email" not in s.to_type()


def test_setting_same_value_on_screen_does_not_retype():
    st = CallState.with_sample()
    st.mark_typed("first_name", "Jane")
    st.set_value("first_name", "Jane")
    assert "first_name" not in st.to_type()
    st.set_value("first_name", "Janet")
    assert "first_name" in st.to_type()
