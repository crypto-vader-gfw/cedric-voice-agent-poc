import pytest

from agent.dates import iso_to_ui, normalise_date, spoken_date, ui_to_iso


@pytest.mark.parametrize("text", ["April 12th 1990", "12 April 1990", "1990-04-12", "4/12/1990", "the 12th of April, 1990"])
def test_dates_normalise_to_iso(text):
    assert normalise_date(text) == ("1990-04-12", False)


def test_unclear_date_needs_confirmation():
    assert normalise_date("sometime in spring")[1] is True


def test_round_trip_and_speech():
    assert iso_to_ui("1990-04-12") == "04/12/1990"
    assert ui_to_iso("04/12/1990") == "1990-04-12"
    assert spoken_date("1990-04-12") == "April 12, 1990"
