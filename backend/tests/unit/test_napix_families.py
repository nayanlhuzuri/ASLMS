"""The NAPIX court families (design `napix-window-per-family`, decisions 1, 3 and 6): the path decides the family, the
client keeps its header state per family, the recorder keeps a remaining count per family, and the false reset of the
9 Nov 2026 evidence sequence disappears once the High Court window reads High Court rows only. No database, no live
call."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from aslms.integration.napix.client import NapixResult, RateLimiter
from aslms.integration.napix.families import FAMILIES, check_family, extra_paths, napix_family
from aslms.integration.napix.hc import API
from aslms.services import napix_window
from aslms.services.napix_store import NapixRecorder

ROOT = Path(__file__).resolve().parents[3]
DC_STUBS = ROOT / "docs" / "specs" / "napix" / "dc"
HEADERS_1000 = "name=default,1000;"


def _dc_stub_paths() -> list[str]:
    """Every `dc-*` path of the gateway stubs: the stub's basePath after `/nic/ecourts/` plus each path."""
    out: list[str] = []
    for f in sorted(DC_STUBS.glob("*.json")):
        stub = json.loads(f.read_text("utf-8"))
        base = stub["basePath"].split("/nic/ecourts/", 1)[1]
        if base == "overview":
            continue
        out += [f"{base}{p}" for p in stub["paths"] if p != "/"]
    return out


# ------------------------------------------------------------------------------------------------ decision 1


def test_napix_family_of_every_path():
    hc_paths = [path for key, path in API.items() if key != "overview"]
    assert hc_paths and all(napix_family(p) == "hc" for p in hc_paths)
    assert napix_family("/hc-cnr-api/CNR") == "hc"
    dc_paths = _dc_stub_paths()
    # notes §10.3: the order API really is spelt `oreder`, CNR is lower case
    assert {"dc-cnr-api/cnr", "dc-oreder-api/order", "dc-state-api/state"} <= set(dc_paths)
    assert len(dc_paths) == 25 and all(napix_family(p) == "dc" for p in dc_paths)
    assert napix_family("/dc-cnr-api/cnr") == "dc"
    # row 302 (6 Dec 2026): Overview counts against the District Court allowance (row 293's live check)
    for overview in ("overview/overview", "/overview/overview", API["overview"]):
        assert napix_family(overview) == "dc"
    assert extra_paths("dc") == ("overview/overview",) and extra_paths("hc") == ()
    for other in ("made-up-api/x", "overview/other", "", None):
        assert napix_family(other) is None
    assert FAMILIES == ("hc", "dc")
    assert check_family("dc") == "dc"
    with pytest.raises(ValueError):
        check_family("overview")


# ------------------------------------------------------------------------------------------------ decision 6


def test_rate_limiter_state_per_family():
    lim = RateLimiter(60, window_seconds=3600, zero_wait_seconds=180)
    lim.observe({"x-ratelimit-limit": HEADERS_1000, "x-ratelimit-remaining": "name=default,3;"}, "dc")
    assert lim._header_delay("dc") > 0  # the District Court count near zero slows District Court calls
    assert lim._header_delay("hc") == 0  # and never a High Court call
    lim.observe({"x-ratelimit-limit": HEADERS_1000, "x-ratelimit-remaining": "name=default,0;"}, "hc")
    assert lim._header_delay("hc") == 180
    lim.observe({"x-ratelimit-limit": HEADERS_1000, "x-ratelimit-remaining": "name=default,998;"}, "dc")
    assert (
        lim._header_delay("dc") == 0 and lim._header_delay("hc") == 180
    )  # a High Court 0 delays High Court only
    # an Overview answer has its own slot and changes neither family
    lim.observe({"x-ratelimit-limit": HEADERS_1000, "x-ratelimit-remaining": "name=default,999;"}, None)
    assert lim.state_of("hc") == (1000, 0) and lim.state_of("dc") == (1000, 998)
    assert lim._header_delay("hc") == 180 and lim._header_delay("dc") == 0
    assert (lim.limit, lim.remaining) == (1000, 999)  # the last values seen, whatever the API


async def test_rate_limiter_wait_reads_its_own_family(monkeypatch):
    import asyncio

    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    lim = RateLimiter(60, window_seconds=3600, zero_wait_seconds=180)
    lim.observe({"x-ratelimit-limit": "1000", "x-ratelimit-remaining": "0"}, "dc")
    await lim.wait("hc")
    await lim.wait(None)
    assert slept == []
    await lim.wait("dc")
    assert slept == [180]


def _result(api: str, remaining: int | None) -> NapixResult:
    r = NapixResult(api=api, params_sha256="0" * 64, params={}, method="GET")
    r.rate_limit = (1000, remaining)
    return r


def test_recorder_remaining_per_family():
    rec = NapixRecorder()
    assert rec.remaining_of("hc") is None and rec.remaining_of("dc") is None
    rec.on_call(_result("hc-cnr-api/CNR", 97))
    rec.on_call(_result("dc-cnr-api/cnr", 998))
    assert rec.remaining_of("hc") == 97  # the District Court result left it as it was
    assert rec.remaining_of("dc") == 998
    assert rec.last_remaining == 998  # the latest of any API
    rec.on_call(_result("overview/overview", 997))  # Overview reads the District Court allowance (row 302)
    assert (rec.remaining_of("hc"), rec.remaining_of("dc"), rec.last_remaining) == (97, 997, 997)
    rec.on_call(_result("made-up-api/x", 999))  # a path of neither family moves neither count
    assert (rec.remaining_of("hc"), rec.remaining_of("dc"), rec.last_remaining) == (97, 997, 999)
    rec.on_call(_result("hc-order-api/order", None))  # no reading: nothing moves
    assert (rec.remaining_of("hc"), rec.last_remaining) == (97, 999)
    rec.set_remaining("hc", None)
    assert rec.remaining_of("hc") is None and rec.remaining_of("dc") == 997
    with pytest.raises(ValueError):
        rec.remaining_of("overview")


# ------------------------------------------------------------------------------------------------ the evidence


def _ist(hh: int, mm: int, ss: int) -> datetime:
    return datetime(2026, 11, 9, hh, mm, ss, tzinfo=UTC) - timedelta(hours=5, minutes=30)


# 9 Nov 2026, 15:46 to 15:52 IST, read from the dev call log: the High Court count falling to 99, the queue pass's
# Overview probe reading 998 three minutes later, the next High Court call reading 98
EVIDENCE = [
    ("hc-cnr-api/CNR", _ist(15, 46, 37), 102),
    ("hc-cnr-api/CNR", _ist(15, 46, 38), 101),
    ("hc-cnr-api/CNR", _ist(15, 46, 39), 100),
    ("hc-cnr-api/CNR", _ist(15, 46, 40), 99),
    ("overview/overview", _ist(15, 49, 40), 998),
    ("hc-cnr-api/CNR", _ist(15, 49, 41), 98),
]


def test_evidence_sequence_overview_after_3_nov():
    every = [napix_window.Reading(at, rem) for _, at, rem in EVIDENCE]
    # the old behaviour, kept as a record: every row read, the Overview reading is a false precise reset
    (false_reset,) = napix_window.detect(every, 50)
    assert false_reset.precise and (false_reset.previous_remaining, false_reset.remaining) == (99, 998)
    assert false_reset.observed_at == _ist(15, 49, 40)
    old = napix_window.assess(every, _ist(15, 52, 0))
    assert old.anchor_at == _ist(15, 49, 40)  # the false anchor that put the next reset at about 16:49
    # the High Court family's readings: no reset at all
    hc_only = [napix_window.Reading(at, rem) for api, at, rem in EVIDENCE if napix_family(api) == "hc"]
    assert napix_window.detect(hc_only, 50) == []
    state = napix_window.assess(hc_only, _ist(15, 52, 0))
    assert state.anchor_at is None and state.recent_resets == ()
