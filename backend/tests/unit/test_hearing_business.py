"""Design `show-business-new-hearings` (unit): the ask ladder (days 1, 3, 7 and 14 after the hearing by IST date, a
hearing found late asked at once, a late night following the remaining steps) and the reading of an answer (the live
samples, an empty District Court answer, spaces and sentinels, another date, an empty object)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from aslms.domain.cases import HearingBusinessAnswer as A
from aslms.services import hearing_business as hb

SAMPLES = Path(__file__).resolve().parents[3] / "docs" / "specs" / "samples"
H = date(2026, 12, 23)


def _sample(name: str) -> dict:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def _walk(heard: date, found: date) -> list[int]:
    """The days after the hearing on which a check registered on `found` is asked while every answer is empty."""
    day: date | None = hb.first_ask_on(heard, found)
    out = []
    while day is not None:
        out.append((day - heard).days)
        day = hb.next_ask_on(heard, day)
    return out


def test_ladder_days_1_3_7_14_then_none():
    assert _walk(H, H) == [1, 3, 7, 14]
    assert hb.first_ask_on(H, H) == H + timedelta(days=1)
    assert hb.next_ask_on(H, H + timedelta(days=14)) is None


def test_ladder_hearing_found_on_day_5_is_asked_on_5_7_14():
    assert _walk(H, H + timedelta(days=5)) == [5, 7, 14]
    assert _walk(H, H + timedelta(days=14)) == [14]


def test_ladder_late_night_asks_once_then_follows_the_remaining_steps():
    # due on day 3, the host was off until day 9: asked on 9, then 14
    assert hb.next_ask_on(H, H + timedelta(days=9)) == H + timedelta(days=14)
    # asked on day 2 (a manual run) after day 1: the next step is day 3
    assert hb.next_ask_on(H, H + timedelta(days=2)) == H + timedelta(days=3)
    assert hb.STEPS == (1, 3, 7, 14) and hb.WINDOW_DAYS == 14


@pytest.mark.parametrize(
    "name", ["show_business_pending.json", "show_business_2026-09-03.json", "show_business_2026-10-01.json"]
)
def test_classify_live_samples_are_given(name):
    data = _sample(name)
    assert hb.classify(data, date.fromisoformat(data["business_date"])) == A.GIVEN


def test_classify_disposed_of_with_null_short_order_is_given():
    data = _sample("show_business_2026-09-03.json")
    assert data["short_order_det"] is None and data["business"] == "Disposed of"
    assert hb.classify(data, date(2024, 12, 23)) == A.GIVEN


def test_classify_district_court_same_day_sample_is_empty():
    data = _sample("dc/dc_show_business_2026-11-03.json")
    assert hb.classify(data, date(2026, 11, 3)) == A.EMPTY


@pytest.mark.parametrize("business", ["", "   ", "0", "-", "null", None])
def test_classify_spaces_and_sentinels_are_empty(business):
    data = {"business_date": "2026-12-23", "business": business, "short_order_det": " "}
    assert hb.classify(data, H) == A.EMPTY


def test_classify_short_order_alone_is_given():
    assert hb.classify(
        {"business_date": "2026-12-23", "business": "", "short_order_det": "1-Order Passed"}, H
    ) == (A.GIVEN)


def test_classify_other_date_no_date_and_empty_object():
    assert hb.classify({"business_date": "2026-12-22", "business": "Adjourned"}, H) == A.DATE_MISMATCH
    assert hb.classify({"business": "Adjourned"}, H) == A.EMPTY
    assert hb.classify({}, H) == A.EMPTY
    assert hb.classify(None, H) == A.EMPTY
    assert hb.classify([], H) == A.EMPTY


def test_ref_round_trip_and_court_text():
    assert hb.parse_ref(hb.make_ref("GAHC010153612024", H)) == ("GAHC010153612024", H)
    assert hb.court_text("  issue   notice ") == "issue notice"
    assert hb.court_text("NULL") is None and hb.court_text(None) is None
    assert hb.court_text("x" * 400, 300) == "x" * 300


def test_hearing_business_ends_at_once():
    """Design show-business-new-hearings-advisories, decision 5: only the input-refusal statuses, or a request ASLMS
    refused before any call (no status), end a check at once; any other status reads as one empty answer."""
    from aslms.core.errors import NapixInputError
    from aslms.integration.napix.client import HTTP_ERROR_INPUT_CODES

    assert hb.ends_at_once(NapixInputError("bad cino"))
    assert HTTP_ERROR_INPUT_CODES == {603, 604, 605, 606, 607, 608, 619, 620, 623}
    for status in HTTP_ERROR_INPUT_CODES:
        assert hb.ends_at_once(NapixInputError("refused", napix_status=status)), status
    for status in (601, 602, 609, 616, 624, 632, 633, 634, 699):
        assert not hb.ends_at_once(NapixInputError("other", napix_status=status)), status


def test_hearing_business_answer_for_error():
    """Design show-business-row-fixes, decision 6: a status is read alike on HTTP 200 (NapixInputError for an "other"
    status) and on any other HTTP answer (NapixProtocolError naming it); faults and unreadable bodies are None."""
    from aslms.core.errors import (
        NapixAuthError,
        NapixEmptyResponse,
        NapixGatewayError,
        NapixInputError,
        NapixNotFound,
        NapixProtocolError,
        NapixUnavailable,
    )

    assert hb.answer_for_error(NapixNotFound("628", napix_status=628)) == A.NOT_FOUND
    assert hb.answer_for_error(NapixNotFound("no status")) == A.NOT_FOUND
    assert hb.answer_for_error(NapixInputError("refused before the call")) == A.INPUT_REFUSED
    assert hb.answer_for_error(NapixInputError("605", napix_status=605)) == A.INPUT_REFUSED
    for status in (601, 699):
        assert hb.answer_for_error(NapixInputError("other", napix_status=status)) == A.EMPTY, status
    for status in (601, 609, 616, 632, 699):
        assert hb.answer_for_error(NapixProtocolError("other", napix_status=status)) == A.EMPTY, status
    for status in (605, 623):
        assert hb.answer_for_error(NapixProtocolError("input", napix_status=status)) == A.INPUT_REFUSED, (
            status
        )
    for status in (629, 626, 627, 631):
        assert hb.answer_for_error(NapixProtocolError("fault", napix_status=status)) is None, status
    assert hb.answer_for_error(NapixProtocolError("cannot decrypt")) is None
    for exc in (
        NapixUnavailable("629", napix_status=629),
        NapixEmptyResponse("empty 200"),
        NapixAuthError("626", napix_status=626),
        NapixGatewayError("631", napix_status=631),
        ValueError("anything else"),
    ):
        assert hb.answer_for_error(exc) is None, exc
