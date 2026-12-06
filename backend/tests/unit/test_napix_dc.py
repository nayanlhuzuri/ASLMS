"""The District Court client (design `manual-case-entry`, round 1): documented paths and input strings, the HTTP 400
encrypted status, the kept token mismatch, the status names, and the live probe's plan (notes §10)."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import httpx
import pytest

from aslms.core.errors import NapixInputError, NapixNotFound, NapixProtocolError
from aslms.integration.napix import dc as dc_module
from aslms.integration.napix.client import (
    HTTP_ERROR_INPUT_CODES,
    NAPIX_STATUS,
    NapixClient,
)
from aslms.integration.napix.dc import MAX_STATUS_CNRS, NapixDistrictCourt, status_rows
from aslms.integration.napix.families import napix_family
from tests.unit.conftest import Gateway

BACKEND = Path(__file__).resolve().parents[2]
STUBS = BACKEND.parent / "docs" / "specs" / "napix" / "dc"


def _http400_status(gateway: Gateway, code: int | str, name: str = "X") -> httpx.Response:
    """The District Court's "no record" form, as seen live on 3 Nov 2026 (notes §10.3): HTTP 400 with an encrypted
    `{"status": …}` body that decrypts to `{"status_code": "628", "status": "RECORD_NOT_FOUND"}`."""
    text = json.dumps({"status_code": str(code), "status": name})
    return httpx.Response(400, json={"status": gateway.crypto.encrypt(text)})


def _stub_paths() -> dict[str, str]:
    """basePath (after /nic/ecourts/) + path -> method, from the gateway stubs."""
    out: dict[str, str] = {}
    for f in STUBS.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        base = d["basePath"].split("/nic/ecourts/", 1)[1]
        for path, methods in d["paths"].items():
            if path != "/":
                for m in methods:
                    if m != "parameters":
                        out[f"{base}{path}"] = m.upper()
    return out


def test_dc_api_paths_are_the_stubs() -> None:
    stubs = _stub_paths()
    for key, (path, method) in dc_module.API.items():
        assert stubs.get(path) == method, f"{key}: {path} {method} not in docs/specs/napix/dc/"
        assert napix_family(path) == "dc"


async def test_dc_client_paths_and_inputs(client: NapixClient, gateway: Gateway) -> None:
    dc = NapixDistrictCourt(client, "18")
    async with client:
        await dc.state_master()
        await dc.district_master()
        await dc.court_complexes(322)
        await dc.court_list("ASKM01")
        await dc.case_type_master("ASKM01")
        await dc.case_by_cnr(" askm010024792023 ")
        await dc.current_status(["askm010024792023", "ASKM010028022019"])
        await dc.show_business("ASKM010024792023", date(2026, 11, 3))
        await dc.show_order("ASKM010028022019", 6, date(2026, 10, 1))
        await dc.search_case_number("ASKM01", 44, 49, 2023)
        await dc.search_filing("ASKM01", 46, 524, 2019)
    assert [(s["path"], s["plain"], s["method"]) for s in gateway.seen] == [
        ("dc-state-api/state", "", "GET"),
        ("dc-district-api/district", "state_code=18", "GET"),
        ("dc-court-complex-api/courtComplex", "state_code=18|dist_code=322", "GET"),
        ("dc-court-list-api/courtList", "est_code=ASKM01", "GET"),
        ("dc-casetype-master-api/casetypeMaster", "est_code=ASKM01", "GET"),
        ("dc-cnr-api/cnr", "cino=ASKM010024792023", "GET"),
        ("dc-current-status-api/currentStatus", "cino=ASKM010024792023,ASKM010028022019", "POST"),
        ("dc-show-business-api/showBusiness", "cino=ASKM010024792023|business_date=2026-11-03", "GET"),
        ("dc-oreder-api/order", "cino=ASKM010028022019|order_no=6|order_date=2026-10-01", "GET"),
        ("dc-case-number-api/caseSearch", "est_code=ASKM01|case_type=44|reg_no=49|reg_year=2023", "GET"),
        ("dc-filing-number-api/filingNumber", "est_code=ASKM01|case_type=46|fil_no=524|fil_year=2019", "GET"),
    ]


async def test_dc_answers_read_as_observed(client: NapixClient, gateway: Gateway) -> None:
    """Wrapper keys as seen live: `court`, `cases1`, `casenos`, numbered `casetype{n}` (notes §10.3, spec §10.2)."""
    dc = NapixDistrictCourt(client, "18")
    gateway.responses += [
        lambda p, q, r: gateway.envelope(
            {"court": {"court1": {"court_no": "1"}, "court2": {"court_no": "2"}}}
        ),
        lambda p, q, r: gateway.envelope({"casetype1": {"case_type": "46", "type_name": "Title Appeal"}}),
        lambda p, q, r: gateway.envelope({"cases1": {"cino": "A"}, "cases2": {"cino": "B"}}),
        lambda p, q, r: gateway.envelope(
            {"establishment_name": "X", "casenos": {"case1": {"cino": "ASKM010024792023"}}}
        ),
    ]
    async with client:
        courts = await dc.court_list("ASKM01")
        types = await dc.case_type_master("ASKM01")
        status = await dc.current_status(["A", "B"])
        found = await dc.search_case_number("ASKM01", 44, 49, 2023)
    assert [c["court_no"] for c in courts] == ["1", "2"]
    assert types == [{"case_type": "46", "type_name": "Title Appeal"}]
    assert [s["cino"] for s in status] == ["A", "B"]
    assert found == [{"cino": "ASKM010024792023"}]


def test_status_rows_and_batch_bounds() -> None:
    assert status_rows({"cases1": {"cino": "A"}}) == [{"cino": "A"}]
    assert status_rows({"cino": "A", "pend_disp": "P"}) == [{"cino": "A", "pend_disp": "P"}]
    assert status_rows(None) == [] and status_rows({}) == []
    assert MAX_STATUS_CNRS == 300


async def test_current_status_refuses_an_empty_or_oversized_batch(
    client: NapixClient, gateway: Gateway
) -> None:
    dc = NapixDistrictCourt(client, "18")
    async with client:
        with pytest.raises(ValueError):
            await dc.current_status([])
        with pytest.raises(ValueError):
            await dc.current_status(["A"] * (MAX_STATUS_CNRS + 1))
    assert gateway.seen == []


async def test_dc_http400_status_decrypted(client: NapixClient, gateway: Gateway, calls) -> None:
    gateway.responses += [
        lambda p, q, r: _http400_status(gateway, 628, "RECORD_NOT_FOUND"),
        lambda p, q, r: _http400_status(gateway, 606, "INVALID_REG_YEAR"),
        lambda p, q, r: _http400_status(gateway, 604, "INVALID_CASE_TYPE"),
        lambda p, q, r: _http400_status(gateway, 699, "SOMETHING_NEW"),
        lambda p, q, r: httpx.Response(400, text="required API parameters are missing"),
    ]
    dc = NapixDistrictCourt(client, "18")
    async with client:
        with pytest.raises(NapixNotFound) as nf:
            await dc.search_case_number("ASKM01", 44, 9999999, 2023)
        with pytest.raises(NapixInputError) as bad:
            await dc.search_case_number("ASKM01", 44, 49, 0)
        with pytest.raises(NapixInputError):
            await dc.search_case_number("ASKM01", 0, 49, 2023)
        with pytest.raises(NapixProtocolError) as unknown:
            await dc.search_filing("ASKM01", 44, 1, 2023)
        with pytest.raises(NapixProtocolError) as plain:
            await dc.case_type_master("ASKM01")
    assert nf.value.napix_status == 628 and bad.value.napix_status == 606
    assert unknown.value.napix_status == 699 and "699" in unknown.value.message
    assert plain.value.napix_status is None and "required API parameters" in plain.value.message
    # one attempt each (nothing retried), each recorded with its HTTP and decrypted eCourts status
    assert len(calls) == 5
    assert [(c.http_status, c.napix_status, c.error_family) for c in calls] == [
        (400, 628, "NapixNotFound"),
        (400, 606, "NapixInputError"),
        (400, 604, "NapixInputError"),
        (400, 699, "NapixProtocolError"),
        (400, None, "NapixProtocolError"),
    ]
    assert json.loads(calls[0].raw_text) == {"status_code": "628", "status": "RECORD_NOT_FOUND"}
    assert not any(c.ok for c in calls)


async def test_http400_undecryptable_status_is_a_protocol_error(
    client: NapixClient, gateway: Gateway
) -> None:
    gateway.responses.append(lambda p, q, r: httpx.Response(400, json={"status": "not-base64-at-all"}))
    async with client:
        with pytest.raises(NapixProtocolError, match="cannot decrypt"):
            await NapixDistrictCourt(client, "18").case_by_cnr("ASKM010024792023")


async def test_dc_token_mismatch_kept(client: NapixClient, gateway: Gateway, calls, monkeypatch) -> None:
    """Every District Court answer of row 222 had a `response_token` that did not match: the answer is kept, the call
    is ok, `token_verified` is false and the warning names the family (as for Show Order, notes §4)."""
    import aslms.integration.napix.client as client_module

    warned: list[dict] = []
    client_module._mismatch_seen.clear()
    monkeypatch.setattr(client_module.log, "warning", lambda msg, **kw: warned.append({"msg": msg, **kw}))
    env = gateway.envelope({"cases1": {"cino": "ASKM010024792023", "pend_disp": "P"}})
    tampered = env.text.replace('"response_token": "', '"response_token": "0000')
    gateway.responses.append(lambda p, q, r: httpx.Response(200, text=tampered))
    async with client:
        rows = await NapixDistrictCourt(client, "18").current_status(["ASKM010024792023"])
    assert rows == [{"cino": "ASKM010024792023", "pend_disp": "P"}]
    assert calls[0].ok is True and calls[0].token_verified is False
    assert warned and warned[0]["msg"] == "napix response_token mismatch" and warned[0]["family"] == "dc"


def test_napix_status_names() -> None:
    assert {604, 605, 606, 619, 620, 623} <= set(NAPIX_STATUS)
    assert NAPIX_STATUS[604] == "INVALID_CASE_TYPE"
    assert NAPIX_STATUS[605] == "INVALID_REG_NO"
    assert NAPIX_STATUS[606] == "INVALID_REG_YEAR"
    assert NAPIX_STATUS[619] == "INVALID_CAVEAT_PARTY_NAME"
    assert NAPIX_STATUS[620] == "INVALID_SEARCH_TYPE"
    assert NAPIX_STATUS[623] == "INVALID_CAVEAT_CODE"
    assert {603, 604, 605, 606, 619, 620, 623} <= HTTP_ERROR_INPUT_CODES
    assert 628 not in HTTP_ERROR_INPUT_CODES


def test_dc_settings_defaults() -> None:
    from aslms.core.config import Settings

    s = Settings(_env_file=None, app_env="test")
    assert s.napix_dc_state_code == "18"
    assert 1 <= s.napix_dc_status_batch <= MAX_STATUS_CNRS


# ---------------------------------------------------------------------- the live probe (backend/tools/dc_probe.py)
def _probe():
    spec = importlib.util.spec_from_file_location("aslms_tools_dc_probe", BACKEND / "tools" / "dc_probe.py")
    assert spec and spec.loader
    if spec.name in sys.modules:
        return sys.modules[spec.name]
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def test_probe_round1_plan_is_decision_56() -> None:
    probe = _probe()
    plan = probe.PLANS["round1"]
    assert len(plan) == 11  # decision 56's ten calls and row 224 decision 2's Overview call
    methods = [s.method for s in plan]
    assert methods.count("overview") == 1
    i = methods.index("overview")
    assert 0 < i < len(plan) - 1 and methods[i - 1] != "overview" and methods[i + 1] != "overview"
    assert methods.count("case_type_master") == 2 and methods.count("current_status") == 1
    assert methods.count("search_case_number") == 4 and methods.count("search_filing") == 3
    assert {s.args[0] for s in plan if s.method == "case_type_master"} == {"ASKM01", "ASJR06"}
    (batch,) = [s for s in plan if s.method == "current_status"]
    assert len(batch.args[0]) == 3
    assert len({s.label for s in plan}) == len(plan)


async def test_probe_plan_calls_the_documented_paths(client: NapixClient, gateway: Gateway) -> None:
    probe = _probe()
    dc = NapixDistrictCourt(client, "18")
    async with client:
        for step in probe.PLANS["round1"]:
            await probe.run_step(dc, step)
    paths = [s["path"] for s in gateway.seen]
    assert len(paths) == 11 and paths[2] == "overview/overview"
    assert all(p.startswith("dc-") for i, p in enumerate(paths) if i != 2)
    assert gateway.seen[9]["plain"] == "cino=ASKM010024792023,ASKM010028022019,ASKM010028262019"
    assert gateway.seen[9]["method"] == "POST"


def test_probe_select_steps_and_dry_run(capsys) -> None:
    probe = _probe()
    assert [s.label for s in probe.select_steps("round1", "overview,casetype_ASJR06")] == [
        "overview",
        "casetype_ASJR06",
    ]
    with pytest.raises(SystemExit):
        probe.select_steps("round1", "nope")
    probe.main(["--out", "unused", "--tag", "t", "--max-calls", "11", "--dry-run"])
    out = capsys.readouterr().out
    assert "11 calls planned" in out


def test_probe_refuses_without_the_switch(monkeypatch) -> None:
    probe = _probe()
    monkeypatch.setattr(probe, "get_settings", lambda: type("S", (), {"napix_enabled": False})())
    with pytest.raises(SystemExit, match="switch is off"):
        probe.main(["--out", "unused", "--tag", "t", "--max-calls", "11"])


@pytest.mark.parametrize(
    ("before", "after", "verdict"),
    [
        (990, 988, "dc: Overview took one District Court call"),
        (990, 989, "not dc: Overview took no District Court call"),
        (5, 998, "not settled: the District Court count moved -993 across it"),
    ],
)
def test_probe_overview_reading(before: int, after: int, verdict: str) -> None:
    probe = _probe()

    def fact(api: str, remaining: int | None) -> dict:
        return {"api": api, "rate_limit_parsed": [1000, remaining]}

    facts = [
        fact("dc-casetype-master-api/casetypeMaster", 991),
        fact("dc-case-number-api/caseSearch", before),
        fact("overview/overview", 997),
        fact("dc-case-number-api/caseSearch", after),
    ]
    got = probe.overview_reading(facts)
    assert got["verdict"] == verdict and got["overview_remaining"] == 997
    assert probe.overview_reading(facts[:2]) is None


@pytest.mark.parametrize("code,exc", [(600, NapixNotFound), (607, NapixInputError), (608, NapixInputError)])
async def test_dc_http400_extra_codes_from_deviations(
    client: NapixClient, gateway: Gateway, calls, code: int, exc: type
) -> None:
    """Design Deviations, round 1: 600 reads as not found, 607 and 608 (filing-number inputs) as input errors."""
    gateway.responses.append(lambda p, q, r: _http400_status(gateway, code, "X"))
    async with client:
        with pytest.raises(exc) as e:
            await NapixDistrictCourt(client, "18").search_filing("ASKM01", 44, 1, 2023)
    assert e.value.napix_status == code
    assert len(calls) == 1 and calls[0].http_status == 400 and calls[0].napix_status == code
