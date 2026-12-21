from agent.state import FIELD_ORDER, SAMPLE_CONTACT, CallState, FieldStatus


def test_sample_loaded_as_heard():
    s = CallState.with_sample()
    assert s.fields["first_name"].value == "Jane"
    assert s.fields["account"].value == "Stratabiz"
    assert s.to_type() == [n for n in FIELD_ORDER if n in SAMPLE_CONTACT]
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
    bad = dict(SAMPLE_CONTACT, account="")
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


def test_changing_a_saved_field_withdraws_the_saved_claim():
    s = CallState.with_sample()
    for n in s.to_type():
        s.mark_typed(n, s.fields[n].value)
    assert s.mark_saved("abc", dict(SAMPLE_CONTACT)) == []
    assert s.may_claim_saved()
    s.set_value("first_name", "Janet")  # a change after saving has not reached the record
    assert s.fields["first_name"].status == FieldStatus.HEARD
    assert not s.may_claim_saved()


def test_form_cleared_retypes_only_what_was_on_screen():
    s = CallState.with_sample()
    s.mark_typed("first_name", "Jane")
    s.mark_typed("email", "wrong@x.com")
    s.form_cleared()
    assert s.fields["first_name"].status == FieldStatus.HEARD
    assert s.fields["email"].status == FieldStatus.HEARD
    assert s.fields["email_2"].status == FieldStatus.EMPTY
