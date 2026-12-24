"""The District Court on System Health (design `system-health-tabs`, decisions 13 to 16): the 11 cards read only
their own `dc-…` call-log rows, the status rules, the detail and the overall line; the request console filled from
held District Court data only, each family's held data kept apart (decision 14f), the District Court rules; one Send
per click through the integration layer, logged in the District Court window, audited with `family`, nothing
applied, and every guard refusing before any call; the service groups. The switch is never set: `napix_configured`
is patched as in `test_api_system_health.py`."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import sqlalchemy as sa

from aslms.domain.cases import Case, CaseHearing, FirstSeenSource, HearingSource
from aslms.domain.courts import CaseType, Court, CourtLevel, District, MasterSyncRun, NapixFamily, State
from aslms.domain.documents import (
    DocGroup,
    DocKind,
    Document,
    Order,
    OrderKind,
    OrderSource,
    ScanStatus,
    SourcetraceStatus,
    TextStatus,
    Visibility,
)
from aslms.domain.events import AuditLog
from aslms.domain.ops import FetchQueueItem, NapixResponse
from aslms.domain.reference import DocType
from aslms.services import napix_inspect, napix_samples, napix_window
from aslms.services.refno import allocate_case_ref_no
from tests.db import docs_support as ds
from tests.db.conftest import SAMPLES, sample

# ruff: noqa: F811 — the fixtures `api`, `gw`, `held` and `switch_on` are imported and requested by name
from tests.db.test_api_system_health import (  # noqa: F401
    CNR,
    _api_with,
    _calls,
    _count,
    _grant,
    _log,
    api,
    full_router,
    gw,
    held,
    switch_on,
)

BASE = "/admin/system-health"
DC_CNR = "ASKM010024792023"  # the 6 Dec 2026 live sample
DC_ORDER_PDF = (SAMPLES / "dc" / "dc_order_2026-11-03.pdf").read_bytes()
DC_KEYS = (
    "dc_state",
    "dc_district",
    "dc_court_complex",
    "dc_court_list",
    "dc_case_type",
    "dc_cnr",
    "dc_current_status",
    "dc_show_business",
    "dc_order",
    "dc_case_number",
    "dc_filing_number",
)
CASE_KEYS = (
    "dc_cnr",
    "dc_current_status",
    "dc_show_business",
    "dc_order",
    "dc_case_number",
    "dc_filing_number",
)


def dc_router(gw, status_400: bool = False):
    """The District Court masters, Hearing Business and Order PDF from the samples; the searches, Case Details and
    Case Status from the conftest router (the live check's answers)."""
    base = full_router(gw)

    def handle(path: str, q: dict, request: httpx.Request) -> httpx.Response:
        if status_400:  # the District Court's "no record": HTTP 400 with an encrypted 628 (notes §10.1)
            return httpx.Response(400, json={"status": gw.crypto.encrypt(json.dumps({"status": 628}))})
        if path == "dc-state-api/state":
            return gw.envelope(sample("dc/dc_state_2026-11-03.json"))
        if path == "dc-district-api/district":
            return gw.envelope(sample("dc/dc_district_2026-11-03.json"))
        if path == "dc-court-complex-api/courtComplex":
            return gw.envelope(sample("dc/dc_court_complex_kamrup_metro_2026-11-03.json"))
        if path == "dc-court-list-api/courtList":
            return gw.envelope(sample("dc/dc_court_list_ASKM01_2026-11-03.json"))
        if path == "dc-casetype-master-api/casetypeMaster":
            return gw.envelope(sample("dc/dc_casetype_ASKM01_2026-12-06.json"))
        if path == "dc-show-business-api/showBusiness":
            return gw.envelope(sample("dc/dc_show_business_2026-11-03.json"))
        if path == "dc-oreder-api/order":
            return httpx.Response(200, content=DC_ORDER_PDF, headers={"content-type": "application/pdf"})
        return base(path, q, request)

    return handle


@pytest.fixture()
def dcgw(gw):
    gw.responses = [dc_router(gw)] * 1000
    return gw


def _masters(s) -> Court:
    """Assam's District Court state code, one district and one establishment with case type 44 (as the weekly sync
    writes them)."""
    assam = s.scalar(sa.select(State).where(sa.func.lower(State.name) == "assam"))
    assam.dc_state_code = 18
    district = s.scalar(
        sa.select(District).where(District.state_id == assam.id).order_by(District.name).limit(1)
    )
    if district is None:
        district = District(state_id=assam.id, name="Kamrup Metro")
        s.add(district)
    district.dc_dist_code, district.dc_dist_name = 322, "Kamrup Metro"
    court = Court(
        est_code="ASKM01",
        name="District Judge and Addl. Dist. Judges",
        court_level=CourtLevel.DC,
        napix_family=NapixFamily.DC,
        ref_code="ASKM01",
        dc_dist_code=322,
        dc_dist_name="Kamrup Metro",
    )
    s.add(court)
    s.flush()
    s.add(CaseType(court_id=court.id, case_type_code=44, type_name="L A Reference Case"))
    s.flush()
    return court


@pytest.fixture()
def dc_masters(world):
    with world.Session() as s:
        _masters(s)
        s.commit()


def _document(s, store, pdf: bytes, case: Case) -> Document:
    stored = store.put(pdf, "application/pdf")
    doc = Document(
        sha256=stored.sha256,
        storage_key=stored.key,
        mime="application/pdf",
        size_bytes=stored.size,
        kind=DocKind.ORDER,
        doc_type=DocType.ORDER,
        doc_group=DocGroup.COURT_RECORD,
        case_id=case.id,
        doc_date=date(2026, 7, 13),
        description="Order",
        visibility=Visibility.CASE_SCOPE,
        virus_scan_status=ScanStatus.SKIPPED,
        text_status=TextStatus.NONE,
        sourcetrace_status=SourcetraceStatus.NOT_APPLICABLE,
    )
    s.add(doc)
    s.flush()
    return doc


@pytest.fixture()
def dc_case(world, api, dc_masters):
    """A fetched District Court case (not claimed): case type 44, 49/2023, filing 780/2023, a hearing, a stored court
    order and a later uploaded order."""
    with world.Session() as s:
        court = s.scalar(sa.select(Court).where(Court.est_code == "ASKM01"))
        ct = s.scalar(sa.select(CaseType).where(CaseType.court_id == court.id))
        case = Case(
            cnr=DC_CNR,
            court_id=court.id,
            case_no_text="L A Reference Case/49/2023",
            ref_no=allocate_case_ref_no(s, court),
            is_provisional=False,
            first_seen_source=FirstSeenSource.SEARCH,
        )
        case.case_type_id, case.reg_no, case.reg_year = ct.id, 49, 2023
        case.filing_no, case.filing_year = 780, 2023
        case.last_full_refresh_at = datetime.now(UTC) - timedelta(hours=1)
        s.add(case)
        s.flush()
        s.add(
            CaseHearing(case_id=case.id, business_date=date(2026, 7, 13), source=HearingSource.SHOW_BUSINESS)
        )
        ds.stored_order(s, api.store, case, DC_ORDER_PDF, order_no="1", order_date=date(2026, 7, 13))
        s.commit()
        return {"case_id": case.id, "ref_no": case.ref_no}


def _upload_order(world, api, case_id, when: date) -> None:
    """An uploaded order (`source = upload`, no `order_no`), later than every court order."""
    with world.Session() as s:
        case = s.get(Case, case_id)
        doc = _document(
            s, api.store, b"%PDF-1.4 uploaded " + when.isoformat().encode() + str(case_id).encode(), case
        )
        s.add(
            Order(
                case_id=case.id,
                order_no=None,
                order_date=when,
                kind=OrderKind.INTERIM,
                document_id=doc.id,
                source=OrderSource.UPLOAD,
                uploaded_office_id=world.offices["EDU"].id,
            )
        )
        s.commit()


def _console(api, key: str, h: dict) -> dict:
    r = api.get(f"{BASE}/napix/{key}/console", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _send(api, key: str, h: dict, values: dict | None = None):
    if values is None:
        return api.post(f"{BASE}/napix/{key}/test", headers=h)
    return api.post(f"{BASE}/napix/{key}/test", headers=h, json={"values": values})


def _form(console: dict) -> dict:
    return {f["name"]: f["value"] for f in console["fields"]}


def _audits(world) -> list[AuditLog]:
    with world.Session() as s:
        return list(
            s.scalars(
                sa.select(AuditLog).where(AuditLog.action == "napix.api_tested").order_by(AuditLog.created_at)
            ).all()
        )


def _windows(world) -> tuple:
    from aslms.core.config import Settings

    settings = Settings(_env_file=None)
    with world.Session() as s:
        now = datetime.now(UTC)
        hc = napix_window.current(s, settings, now, family="hc")
        dc = napix_window.current(s, settings, now, family="dc")
        return hc.remaining, dc.remaining


# ------------------------------------------------------------------------------------------------ the cards


def test_dc_cards_read_dc_rows_only(api, world):
    with world.Session() as s:
        _log(s, "dc-cnr-api/cnr", 5)
        _log(s, "dc-cnr-api/cnr", 4, ok=False, family="NapixNotFound")
        _log(s, "hc-cnr-api/CNR", 3)
        _log(s, "overview/overview", 2)
        s.commit()
    body = api.get(BASE, headers=ds.login(api, "root")).json()
    assert [g["key"] for g in body["dc_groups"]] == ["masters", "cases", "searches"]
    dc_cards = {c["key"]: c for g in body["dc_groups"] for c in g["cards"]}
    hc_cards = {c["key"]: c for g in body["groups"] for c in g["cards"]}
    assert list(dc_cards) == list(DC_KEYS) and len(hc_cards) == 17
    assert dc_cards["dc_cnr"]["h24"]["calls"] == 2 and dc_cards["dc_cnr"]["h24"]["answered"] == 2
    assert hc_cards["cnr"]["h24"]["calls"] == 1
    assert hc_cards["overview"]["h24"]["calls"] == 1  # Overview stays on the High Court tab's card
    assert dc_cards["dc_state"]["status"] == "unknown"
    assert body["dc_summary"] == {"working": 1, "unsteady": 0, "failing": 0, "no_recent": 10, "total": 11}
    cases = next(g for g in body["dc_groups"] if g["key"] == "cases")
    assert (cases["working"], cases["total"], cases["status"]) == (1, 4, "ok")
    masters = body["groups"][0]
    assert masters["total"] == 6 and masters["working"] == 1 and masters["status"] == "ok"


def test_dc_card_status_rules(api, world):
    with world.Session() as s:
        for m in (5, 4, 3):
            _log(s, "dc-state-api/state", m, ok=False, family="NapixUnavailable", http=503)
        _log(s, "dc-district-api/district", 3, ok=False, family="NapixUnavailable", http=503)
        _log(s, "dc-casetype-master-api/casetypeMaster", 3)
        # an HTTP 400 with the encrypted 628 is recorded as NapixNotFound: answered
        _log(s, "dc-case-number-api/caseSearch", 3, ok=False, family="NapixNotFound", http=400)
        s.commit()
    body = api.get(BASE, headers=ds.login(api, "root")).json()
    cards = {c["key"]: c for g in body["dc_groups"] for c in g["cards"]}
    assert cards["dc_state"]["status"] == "down" and cards["dc_district"]["status"] == "warn"
    assert cards["dc_case_type"]["status"] == "ok" and cards["dc_case_number"]["status"] == "ok"
    assert cards["dc_case_number"]["last_call"]["answered"] is True
    assert cards["dc_cnr"]["status"] == "unknown"
    masters = body["dc_groups"][0]
    assert (masters["working"], masters["total"], masters["status"]) == (1, 5, "down")


def test_dc_detail_history(api, world, dc_masters):
    with world.Session() as s:
        root_id = world.user(s, "root").id
        _log(s, "dc-casetype-master-api/casetypeMaster", 10, user_id=root_id)
        _log(s, "dc-casetype-master-api/casetypeMaster", 5)
        s.commit()
    r = api.get(f"{BASE}/napix/dc_case_type", headers=ds.login(api, "root"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["days"]) == 7 and [c["by"] for c in body["recent"]] == ["background", "you"]
    assert "root" not in json.dumps(body["recent"]).lower()
    assert body["sample"]["available"] is True and body["sample"]["values"] == {"est_code": "ASKM01"}
    assert body["technical"] == {
        "name": "dc_case_type",
        "path": "dc-casetype-master-api/casetypeMaster",
        "method": "GET",
        "input_fields": ["est_code"],
        "family": "dc",
    }
    assert api.get(f"{BASE}/napix/dc_caveat", headers=ds.login(api, "root")).status_code == 404


def test_overall_counts_dc_capped(api, world):
    with world.Session() as s:
        for m in (5, 4, 3):
            _log(s, "dc-state-api/state", m, ok=False, family="NapixUnavailable", http=503)
        _log(s, "dc-casetype-master-api/casetypeMaster", 3)
        s.commit()
    body = api.get(f"{BASE}/services", headers=ds.login(api, "root")).json()
    counts = body["overall"]["counts"]
    assert (counts["dc_working"], counts["dc_total"]) == (1, 11) and counts["court_total"] == 17
    # the Failing District Court card counts as attention, never as not working (capped at warn)
    assert counts["attention"] >= 1
    assert counts["not_working"] == sum(1 for x in body["services"] if x["status"] == "down")


def test_services_groups_answer(api, world):
    body = api.get(f"{BASE}/services", headers=ds.login(api, "root")).json()
    keys = [g["key"] for g in body["groups"]]
    assert keys == ["core", "background", "documents"]  # AI Services absent: the three AI checks are off
    assert sum(g["total"] for g in body["groups"]) == len(body["services"])
    assert {s["group"] for s in body["services"]} == set(keys)
    for g in body["groups"]:
        mine = [s for s in body["services"] if s["group"] == g["key"]]
        assert g["working"] == sum(1 for s in mine if s["status"] == "ok")


def test_services_groups_ai_when_switched_on(world, tmp_path):
    from tests.db.test_api_system_health import fake_probes

    client = ds.make_api(world, tmp_path, summaries_enabled=True)
    client.app.state.service_probes = fake_probes(ai_writer=lambda s: datetime.now(UTC))
    try:
        body = client.get(f"{BASE}/services", headers=ds.login(client, "root")).json()
        ai = next(g for g in body["groups"] if g["key"] == "ai")
        assert ai["total"] == 1 and [s["key"] for s in body["services"] if s["group"] == "ai"] == [
            "ai_writer"
        ]
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------------------------------------ the samples


def test_dc_samples(api, world, dc_case, held):
    with world.Session() as s:
        root = world.user(s, "root")
        from aslms.core.config import Settings

        settings = Settings(_env_file=None, napix_est_code="GAHC01", napix_state_code="18")
        for key in CASE_KEYS:
            chosen = napix_samples.choose(s, settings, key, root)
            assert isinstance(chosen, napix_samples.Sample), key
            assert chosen.source_case_id == dc_case["case_id"], key  # never the High Court case
        assert napix_samples.choose(s, settings, "dc_case_type", root).values == {"est_code": "ASKM01"}
        assert napix_samples.choose(s, settings, "dc_court_complex", root).values == {
            "state_code": "18",
            "dist_code": 322,
        }
        cn = napix_samples.choose(s, settings, "dc_case_number", root).values
        assert cn == {"est_code": "ASKM01", "case_type": 44, "reg_no": 49, "reg_year": 2023}
        # the High Court choosers keep the High Court case
        assert napix_samples.choose(s, settings, "cnr", root).values == {"cnr": CNR}
    c = _console(api, "dc_case_type", ds.login(api, "root"))
    assert c["family"] == "dc" and _form(c) == {"est_code": "ASKM01"}
    assert c["fields"][0]["source"] == "held"
    assert c["url"].endswith("/dc-casetype-master-api/casetypeMaster")
    c = _console(api, "dc_district", ds.login(api, "root"))
    assert _form(c) == {"state_code": "18"} and c["fields"][0]["source"] == "settings"


def test_dc_samples_with_nothing_held(api, world, dc_masters, held):
    h = ds.login(api, "root")
    with world.Session() as s:
        from aslms.core.config import Settings

        settings = Settings(_env_file=None)
        for key in CASE_KEYS:
            chosen = napix_samples.choose(s, settings, key, world.user(s, "root"))
            assert isinstance(chosen, napix_samples.NoSample), key
            assert chosen.reason == napix_samples.REASONS[key]
    for key in CASE_KEYS:
        c = _console(api, key, h)
        assert all(f["value"] == "" and f["source"] in ("empty",) for f in c["fields"]), (key, c["fields"])
        assert c["fields"][0]["hint"] == napix_samples.REASONS[key]
        assert "GAHC01" not in json.dumps(c["fields"])  # never the High Court's configured code
    cards = {c["key"]: c for g in api.get(BASE, headers=h).json()["dc_groups"] for c in g["cards"]}
    assert cards["dc_cnr"]["test"]["available"] is False
    for key in ("dc_state", "dc_district", "dc_court_complex", "dc_court_list", "dc_case_type"):
        assert "switched off" in cards[key]["test"]["reason"], key  # held: only the switch is off


def test_dc_masters_choosers_when_nothing_held(api, world):
    h = ds.login(api, "root")
    c = _console(api, "dc_case_type", h)
    assert _form(c) == {"est_code": ""} and "weekly masters sync" in c["fields"][0]["hint"]
    c = _console(api, "dc_court_complex", h)
    assert _form(c) == {"state_code": "18", "dist_code": ""}


def test_dc_form_hides_case_values(api, world, dc_case, switch_on, dcgw):
    _grant(world, "edu_off1")
    h = ds.login(api, "edu_off1")  # cannot see the unclaimed District Court case
    c = _console(api, "dc_cnr", h)
    assert _form(c) == {"cino": ""} and "cannot see" in c["fields"][0]["hint"]
    assert DC_CNR not in json.dumps(c)
    c = _console(api, "dc_case_number", h)
    form = _form(c)
    assert form["est_code"] == "ASKM01" and form["case_type"] == "44" and form["reg_year"] == "2023"
    assert form["reg_no"] == ""
    r = _send(api, "dc_cnr", h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "sample_hidden"
    assert dcgw.seen == []
    detail = api.get(f"{BASE}/napix/dc_cnr", headers=h).json()
    assert detail["sample"]["values"] == {} and DC_CNR not in json.dumps(detail)


def test_dc_validation(api, world, dc_masters, held):
    h = ds.login(api, "root")
    r = api.post(f"{BASE}/napix/dc_case_type/preview", headers=h, json={"values": {"est_code": "GAHC01"}})
    assert r.status_code == 422
    msg = r.json()["detail"]["errors"]["est_code"]
    assert msg == napix_inspect.DC_EST_UNKNOWN and "GAHC" not in msg
    r = api.post(f"{BASE}/napix/dc_district/preview", headers=h, json={"values": {"state_code": "6"}})
    assert r.status_code == 422 and "state_code" in r.json()["detail"]["errors"]
    r = api.post(
        f"{BASE}/napix/dc_court_complex/preview",
        headers=h,
        json={"values": {"state_code": "18", "dist_code": "301"}},
    )
    assert r.status_code == 422 and "dist_code" in r.json()["detail"]["errors"]
    ok = api.post(
        f"{BASE}/napix/dc_court_complex/preview",
        headers=h,
        json={"values": {"state_code": "18", "dist_code": "322"}},
    )
    assert ok.status_code == 200 and ok.json()["plain"] == "state_code=18|dist_code=322"
    values = {"est_code": "ASKM01", "case_type": "45", "reg_no": "49", "reg_year": "2023"}
    r = api.post(f"{BASE}/napix/dc_case_number/preview", headers=h, json={"values": values})
    assert (
        r.status_code == 422
        and r.json()["detail"]["errors"]["case_type"] == "Not a case type ASLMS holds for ASKM01"
    )
    r = api.post(
        f"{BASE}/napix/dc_current_status/preview", headers=h, json={"values": {"cino": f"{DC_CNR},{DC_CNR}"}}
    )
    assert r.status_code == 422


def test_family_held_data(api, world, dc_case, held):
    """Decision 14f: each family's held data stays its own."""
    h = ds.login(api, "root")
    r = api.post(f"{BASE}/napix/case_type/preview", headers=h, json={"values": {"est_code": "ASKM01"}})
    assert r.status_code == 422
    msg = r.json()["detail"]["errors"]["est_code"]
    assert msg.startswith("Not a court code ASLMS holds (GAHC01") and "ASKM01" not in msg
    # make the District Court case the most recently fetched: the High Court chooser still names the HC case
    with world.Session() as s:
        s.get(Case, dc_case["case_id"]).last_full_refresh_at = datetime.now(UTC)
        s.commit()
    assert _form(_console(api, "cnr", h)) == {"cino": CNR}
    # an uploaded order later than every court order is never chosen
    _upload_order(world, api, held["case_id"], date(2026, 12, 1))
    _upload_order(world, api, dc_case["case_id"], date(2026, 12, 1))
    assert _form(_console(api, "order", h))["order_date"] == "2026-07-13"
    dc_form = _form(_console(api, "dc_order", h))
    assert dc_form == {"cino": DC_CNR, "order_no": "1", "order_date": "2026-07-13"}


# ------------------------------------------------------------------------------------------------ Send


def test_dc_send_one_call_logged_and_audited(api, world, dc_case, dcgw, switch_on):
    with world.Session() as s:
        root_id = world.user(s, "root").id
        before = {m: _count(world, m) for m in (Case, Court, CaseType, MasterSyncRun, FetchQueueItem, Order)}
    hc_before, _dc = _windows(world)
    dcgw.rate_headers = {"X-RateLimit-Limit": "1000", "X-RateLimit-Remaining": "987"}
    r = _send(api, "dc_case_type", ds.login(api, "root"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["api"] == "dc_case_type"
    assert [x["path"] for x in dcgw.seen] == ["dc-casetype-master-api/casetypeMaster"]
    assert dcgw.seen[0]["plain"] == "est_code=ASKM01"
    facts = {f["label"]: f["value"] for f in out["summary"]["facts"]}
    assert out["summary"]["row_count"] == 93 and facts["ASLMS holds"] == "1"
    (call,) = _calls(world)
    assert call.api == "dc-casetype-master-api/casetypeMaster" and call.user_id == root_id
    assert call.rate_limit_remaining == 987
    hc_after, dc_after = _windows(world)
    assert dc_after == 987 and hc_after == hc_before  # read into the District Court window only
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(NapixResponse)) == 1
    (audit,) = _audits(world)
    assert audit.after["api"] == "dc_case_type" and audit.after["family"] == "dc"
    assert audit.after["params"] == {"est_code": "ASKM01"} and audit.after["path"].startswith("dc-casetype")
    after = {m: _count(world, m) for m in before}
    assert after == before  # no case, master, case-type, master-run, queue or order row


def test_hc_send_is_audited_with_its_family(api, world, held, gw, switch_on):
    assert _send(api, "state", ds.login(api, "root")).status_code == 200
    (audit,) = _audits(world)
    assert audit.after["family"] == "hc"


def test_dc_send_with_typed_values(api, world, dc_masters, dcgw, switch_on):
    values = {"est_code": "ASKM01", "case_type": "44", "reg_no": "49", "reg_year": "2023"}
    r = _send(api, "dc_case_number", ds.login(api, "root"), values)
    assert r.status_code == 200, r.text
    out = r.json()
    facts = {f["label"]: f["value"] for f in out["summary"]["facts"]}
    assert out["edited"] is True and facts["Distinct cases (CNR)"] == "1"
    assert facts["Of them held by ASLMS"] == "0"
    assert dcgw.seen[0]["plain"] == "est_code=ASKM01|case_type=44|reg_no=49|reg_year=2023"


def test_dc_send_guards(api, world, dc_case, held, dcgw, switch_on, monkeypatch):
    from aslms.core.config import Settings

    h = ds.login(api, "root")
    # napix_off, with the High Court's text
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: False))
    r = _send(api, "dc_state", h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "napix_off"
    assert "NAPIX_ENABLED is false" in r.json()["detail"]["message"]
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    # invalid_input
    r = _send(api, "dc_case_type", h, {"est_code": "GAHC01"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_input"
    # napix_budget on the District Court window while the High Court window is full ...
    with world.Session() as s:
        _log(s, "dc-state-api/state", 0.5, remaining=10)
        _log(s, "hc-cnr-api/CNR", 0.4, remaining=900)
        s.commit()
    r = _send(api, "dc_state", h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "napix_budget"
    assert dcgw.seen == [] and _audits(world) == []
    # ... and a High Court Send allowed while the District Court window is low
    assert _send(api, "state", h).status_code == 200
    with world.Session() as s:
        _log(s, "dc-state-api/state", 0.1, remaining=900)
        s.commit()
    # test_too_soon per key
    assert _send(api, "dc_state", h).status_code == 200
    r = _send(api, "dc_state", h)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "test_too_soon"
    assert _send(api, "dc_district", h).status_code == 200
    assert len(dcgw.seen) == 3 and len(_audits(world)) == 3


def test_dc_send_counts_against_the_shared_hourly_limit(world, tmp_path, dc_masters, switch_on):
    api, gateway = _api_with(world, tmp_path, health_test_per_user_hour=2)
    gateway.responses = [dc_router(gateway)] * 100
    try:
        h = ds.login(api, "root")
        assert _send(api, "state", h).status_code == 200
        assert _send(api, "dc_state", h).status_code == 200
        r = _send(api, "dc_district", h)
        assert r.status_code == 429 and r.json()["detail"]["code"] == "test_limit"
        assert len(gateway.seen) == 2
    finally:
        api.__exit__(None, None, None)


def test_dc_send_refused_while_a_high_court_test_runs(api, world, dc_masters, dcgw, switch_on, engine):
    with world.Session() as s:
        root_id = world.user(s, "root").id
    h = ds.login(api, "root")
    with engine.connect() as conn, conn.begin():
        conn.execute(
            sa.text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"napix-api-test-user:{root_id}"},
        )
        r = _send(api, "dc_state", h)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "user_test_running"
    with engine.connect() as conn, conn.begin():
        conn.execute(
            sa.text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": "napix-api-test:dc_state"}
        )
        r = _send(api, "dc_state", h)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "test_running"
    assert dcgw.seen == [] and _calls(world) == [] and _audits(world) == []


def test_dc_send_court_status_400(api, world, dc_case, gw, switch_on):
    gw.responses = [dc_router(gw, status_400=True)] * 10
    r = _send(api, "dc_cnr", ds.login(api, "root"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is False and out["answered"] is True and out["status"] == "warn"
    assert out["reason"] == "The court answered: no record found for this input"
    assert out["http_meaning"] is not None
    (call,) = _calls(world)
    assert call.http_status == 400 and call.error_family == "NapixNotFound"
    (audit,) = _audits(world)
    assert audit.after["family"] == "dc" and audit.after["ok"] is False


def test_dc_send_order_pdf(api, world, dc_case, dcgw, switch_on):
    r = _send(api, "dc_order", ds.login(api, "root"))
    assert r.status_code == 200, r.text
    out = r.json()
    facts = {f["label"]: f["value"] for f in out["summary"]["facts"]}
    assert out["summary"]["kind"] == "pdf" and facts["Same as the stored copy"] == "yes" and "Size" in facts
    assert dcgw.seen[0]["path"] == "dc-oreder-api/order"
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(NapixResponse)) == 0


def test_dc_console_reference(api, world, dc_masters):
    h = ds.login(api, "root")
    c = _console(api, "dc_cnr", h)
    assert c["family"] == "dc" and c["doc"] == {
        "doc": "ecourts_spec",
        "page": 14,
        "section": "5.2 Search by CNR API",
        "available": c["doc"]["available"],
    }
    assert c["url"].endswith("/dc-cnr-api/cnr")
    ref = api.get(f"{BASE}/napix/dc_cnr/reference", headers=h).json()
    assert ref["family"] == "dc" and "never matched their signature" in ref["family_note"]
    assert ref["outputs"]["paths"] and ref["general_links"][0]["doc"] == "ecourts_spec"
    hc_ref = api.get(f"{BASE}/napix/cnr/reference", headers=h).json()
    assert hc_ref["family"] == "hc" and hc_ref["family_note"] is None
    assert _console(api, "cnr", h)["family"] == "hc"
    r = api.post(f"{BASE}/napix/dc_state/postman", headers=h, json={"values": {}})
    assert r.status_code == 200 and r.json()["info"]["name"] == "ASLMS NAPIX: District Court: States list"
    assert api.get(f"{BASE}/napix/dc_caveat/reference", headers=h).status_code == 404


def test_dc_last_send_hides_values(api, world, dc_masters, dcgw, switch_on):
    _grant(world, "edu_off1")
    values = {"cino": DC_CNR}
    assert _send(api, "dc_cnr", ds.login(api, "root"), values).status_code == 200
    mine = _console(api, "dc_cnr", ds.login(api, "root"))["last_send"]
    assert mine["plain"] == f"cino={DC_CNR}"
    other = _console(api, "dc_cnr", ds.login(api, "edu_off1"))["last_send"]
    assert other["plain"] == "cino=‹not shown›" and other["params_sha256"] is None
