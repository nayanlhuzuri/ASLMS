"""The API of cases entered by hand (design `manual-case-entry`, round 3, "API"): lookup and save through the
routes, the `unavailable` answer with the court switched off, the entry and its versions, Edit Entry, Update After
Hearing, the chain, uploaded court orders (and their refusal on a court case), the additive case fields and the
function checks."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
import sqlalchemy as sa

from aslms.domain.courts import CaseType, CaseTypeSource, Court, CourtLevel, NapixFamily
from aslms.domain.documents import Order, OrderSource
from aslms.services import ownership
from aslms.services.workflow_common import today_ist
from tests import samplefiles as sf
from tests.db import docs_support as ds
from tests.db.world import make_case


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


@pytest.fixture()
def forum(world):
    with world.Session() as s:
        court = Court(name="Assam Administrative Tribunal", court_level=CourtLevel.TRIBUNAL, ref_code="AATG")
        s.add(court)
        s.flush()
        ct = CaseType(
            court_id=court.id, type_name="Original Application", short_name="OA", source=CaseTypeSource.ADMIN
        )
        s.add(ct)
        s.commit()
        return court.id, ct.id


def _enter(api, headers, court_id, ct_id, number, **values):
    body = {"court_id": str(court_id), "case_type_id": str(ct_id), "number": number, "year": 2026}
    r = api.post("/case-entries/lookup", json=body, headers=headers)
    assert r.status_code == 200, r.text
    lookup = r.json()
    assert lookup["outcome"] == "not_covered" and lookup["calls"] == 0
    r = api.post(
        "/case-entries",
        json={
            "lookup_id": lookup["lookup_id"],
            "confirm": False,
            "values": {
                "court_id": str(court_id),
                "case_type_id": str(ct_id),
                "number": number,
                "year": 2026,
                "parties": {
                    "petitioners": [{"name": "Anil Bora"}],
                    "respondents": [{"name": "State of Assam"}],
                },
                **values,
            },
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _held_elsewhere(api, headers, court_id, ct_id, number):
    """A lookup by another department's officer that finds the case held elsewhere: the summary only."""
    body = {"court_id": str(court_id), "case_type_id": str(ct_id), "number": number, "year": 2026}
    r = api.post("/case-entries/lookup", json=body, headers=headers)
    assert r.status_code == 200, r.text
    lookup = r.json()
    assert lookup["outcome"] == "held_elsewhere" and lookup["holder"]["case_id"] is None
    return lookup


def test_enter_read_edit_and_update_through_the_api(api, forum):
    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    nxt = (today_ist() + timedelta(days=5)).isoformat()
    created = _enter(api, h, court_id, ct_id, 14, next_hearing_date=nxt, next_purpose="Admission")
    assert created["state"] == "manual" and created["ref_no"].startswith("ASLMS/AATG/CASE/")
    ref = created["case_id"]

    detail = api.get(f"/cases/{ref}", headers=h).json()
    assert detail["manual_entry"] is True and detail["court_family"] is None
    assert detail["court"]["est_code"] is None

    entry = api.get(f"/cases/{ref}/entry", headers=h)
    assert entry.status_code == 200, entry.text
    body = entry.json()
    assert body["state"] == "manual" and body["lookup_outcome"] == "not_covered"
    assert body["current"]["number"] == 14 and [v["kind"] for v in body["versions"]] == ["entered"]

    r = api.patch(
        f"/cases/{ref}/entry",
        json={"values": {"subject": "Service matter: seniority"}, "reason": "Subject added"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["current_version"] == 2

    r = api.post(
        f"/cases/{ref}/hearing-update",
        json={
            "hearing_date": today_ist().isoformat(),
            "what_happened": "Heard in part",
            "outcome": "heard",
            "next_date": (today_ist() + timedelta(days=12)).isoformat(),
            "next_purpose": "Further hearing",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["manual_entry"] is True

    # another department cannot read the entry
    other = ds.login(api, "health_off")
    assert api.get(f"/cases/{ref}/entry", headers=other).status_code == 404
    held = _held_elsewhere(api, other, court_id, ct_id, 14)
    assert (
        api.post(
            "/case-entries/ask-holder",
            json={"lookup_id": held["lookup_id"], "remark": "Our hospital land matter"},
            headers=other,
        ).status_code
        == 204
    )


def test_lookup_answers_unavailable_when_the_court_is_switched_off(api, world):
    with world.Session() as s:
        court = Court(
            est_code="ASKM01",
            name="District Judge and Addl. Dist. Judges",
            court_level=CourtLevel.DC,
            napix_family=NapixFamily.DC,
            ref_code="ASKM01",
        )
        s.add(court)
        s.flush()
        ct = CaseType(
            court_id=court.id, case_type_code=44, type_name="L A Reference Case", short_name="LA Ref"
        )
        s.add(ct)
        s.commit()
        court_id, ct_id = court.id, ct.id
    h = ds.login(api, "edu_off1")
    r = api.post(
        "/case-entries/lookup",
        json={"court_id": str(court_id), "case_type_id": str(ct_id), "number": 49, "year": 2023},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "unavailable" and r.json()["reason"] == "napix_off"
    r = api.post(
        "/case-entries/lookup", json={"court_id": str(court_id), "cnr": "GAHC010000012025"}, headers=h
    )
    assert r.status_code == 400 and r.json()["detail"]["code"] == "cnr_court_mismatch"


def test_entry_routes_check_the_function(api, forum):
    court_id, ct_id = forum
    h = ds.login(api, "dse_user")
    r = api.post(
        "/case-entries/lookup",
        json={"court_id": str(court_id), "case_type_id": str(ct_id), "number": 1, "year": 2026},
        headers=h,
    )
    assert r.status_code == 403


def test_chain_through_the_api(api, world, forum):
    court_id, ct_id = forum
    h = ds.login(api, "edu_admin")
    manual = _enter(api, h, court_id, ct_id, 40)["case_id"]
    with world.Session() as s:
        case = make_case(s)
        actor, user = world.actor(s, "edu_admin")
        ownership.claim(s, actor, user, case, office_code="EDU")
        s.commit()
        hc_id = str(case.id)
    r = api.post(
        f"/cases/{hc_id}/chain",
        json={"other_case": manual, "relation": "writ", "position": "earlier"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    link = r.json()
    assert link["lower_case_id"] == manual and link["higher_case_id"] == hc_id
    r = api.post(
        f"/cases/{manual}/chain",
        json={"other_case": hc_id, "relation": "appeal", "position": "earlier"},
        headers=h,
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "cycle"
    chain = api.get(f"/cases/{hc_id}/chain", headers=h).json()
    assert [i["case_id"] for i in chain["earlier"]] == [manual] and chain["later"] == []
    assert api.get(f"/cases/{hc_id}/chain/suggestions", headers=h).json() == {"items": []}
    r = api.post(f"/cases/{hc_id}/chain/{link['id']}/end", json={"reason": "Linked by mistake"}, headers=h)
    assert r.status_code == 200 and r.json()["ended_at"] is not None


def test_uploaded_court_order_only_on_a_manual_case(api, world, forum):
    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    manual = _enter(api, h, court_id, ct_id, 55)["case_id"]
    pdf = sf.text_pdf(["Order dated today. List after two weeks."])
    r = ds.upload(
        api,
        h,
        manual,
        pdf,
        "order.pdf",
        doc_type="uploaded_order",
        description="Order of the Tribunal",
        doc_date=today_ist().isoformat(),
        visibility="case_scope",
    )
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_field"  # kind and confirmation needed
    r = api.post(
        f"/cases/{manual}/documents",
        headers=h,
        files={"file": ("order.pdf", pdf)},
        data={
            "doc_type": "uploaded_order",
            "doc_date": today_ist().isoformat(),
            "description": "Order of the Tribunal",
            "visibility": "case_scope",
            "order_kind": "interim",
            "court_order_confirmed": "true",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["visibility"] == "counsel_shared"
    with world.Session() as s:
        order = s.scalar(sa.select(Order).where(Order.case_id == uuid.UUID(manual)))
        assert order.source == OrderSource.UPLOAD and order.order_no is None
    orders = api.get(f"/cases/{manual}/orders", headers=h).json()
    item = orders["items"][0] if isinstance(orders, dict) else orders[0]
    assert item["source"] == "upload" and item["uploaded_by_office"]["code"] == "EDU"

    with world.Session() as s:
        case = make_case(s)
        actor, user = world.actor(s, "edu_admin")
        ownership.claim(s, actor, user, case, office_code="EDU")
        s.commit()
        court_case = str(case.id)
    admin = ds.login(api, "edu_admin")
    r = api.post(
        f"/cases/{court_case}/documents",
        headers=admin,
        files={"file": ("order.pdf", pdf)},
        data={
            "doc_type": "uploaded_order",
            "doc_date": today_ist().isoformat(),
            "description": "Order of the court",
            "visibility": "case_scope",
            "order_kind": "interim",
            "court_order_confirmed": "true",
        },
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "court_orders_from_court"


def _upload_order(api, headers, case_id, pdf, **extra):
    return api.post(
        f"/cases/{case_id}/documents",
        headers=headers,
        files={"file": ("order.pdf", pdf)},
        data={
            "doc_type": "uploaded_order",
            "doc_date": today_ist().isoformat(),
            "description": "Order of the Tribunal",
            "visibility": "case_scope",
            "order_kind": "interim",
            "court_order_confirmed": "true",
            **extra,
        },
    )


def test_uploaded_order_creates_order_row(api, world, forum):
    """Design "Uploaded orders": the order row with source upload, the document shared with counsel and pending
    for SourceTrace, its text extracted and its sections read, and "Uploaded by" in the order brief."""
    from aslms.domain.documents import Document, DocumentText, SourcetraceStatus, TextStatus
    from aslms.services import order_sections
    from aslms.services.text_extract import extract_pending

    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    manual = _enter(api, h, court_id, ct_id, 61)["case_id"]
    pdf = sf.text_pdf(["Order dated today. Heard the counsel. List after two weeks for hearing."])
    r = _upload_order(api, h, manual, pdf)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["visibility"] == "counsel_shared" and body["sourcetrace_status"] == "pending"
    doc_id = uuid.UUID(body["id"])
    with world.Session() as s:
        order = s.scalar(sa.select(Order).where(Order.case_id == uuid.UUID(manual)))
        doc = s.get(Document, doc_id)
        assert order.source == OrderSource.UPLOAD and order.document_id == doc_id
        assert order.order_no is None and order.order_date == today_ist()
        assert order.kind.value == "interim" and order.download_status.value == "stored"
        assert order.uploaded_office_id == world.office(s, "EDU").id
        assert doc.sourcetrace_status == SourcetraceStatus.PENDING and doc.doc_group.value == "court_filing"
        assert doc.text_status == TextStatus.PENDING

        assert extract_pending(s, api.store, document_id=doc_id)["extracted"] == 1
        assert s.get(Document, doc_id).text_status == TextStatus.EXTRACTED
        assert "List after two weeks" in s.scalar(
            sa.select(DocumentText.full_text).where(DocumentText.document_id == doc_id)
        )
        assert order_sections.read_batch(s, batch=10, order_id=order.id)["claimed"] == 1
        assert order_sections.current_for(s, order.id) is not None
        s.commit()
        order_id = order.id

    orders = api.get(f"/cases/{manual}/orders", headers=h).json()
    items = orders["items"] if isinstance(orders, dict) else orders
    (item,) = [i for i in items if i["id"] == str(order_id)]
    assert item["source"] == "upload"
    assert item["uploaded_by_office"]["code"] == "EDU" and item["uploaded_by_office"]["name"]


def test_internal_documents_still_not_sent(api, world, forum):
    """An internal document on a case entered by hand stays out of SourceTrace; the uploaded court order next to it
    is of a kind that may be sent (it waits only for a CNR)."""
    from aslms.domain.documents import Document, SourcetraceStatus
    from aslms.services import sourcetrace_ingest as st

    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    manual = _enter(api, h, court_id, ct_id, 62)["case_id"]
    internal = ds.upload(
        api, h, manual, sf.text_pdf(["internal memo on the case"]), doc_type="correspondence"
    )
    assert internal.status_code == 201, internal.text
    assert internal.json()["doc_group"] == "internal"
    assert internal.json()["sourcetrace_status"] == "not_applicable"
    order = _upload_order(api, h, manual, sf.text_pdf(["Order of the Tribunal, list next week."]))
    assert order.status_code == 201, order.text
    with world.Session() as s:
        sendable = set(
            s.scalars(
                sa.select(Document.id).where(Document.case_id == uuid.UUID(manual), st.nature_condition())
            ).all()
        )
        assert sendable == {uuid.UUID(order.json()["id"])}
        doc = s.get(Document, uuid.UUID(internal.json()["id"]))
        assert doc.sourcetrace_status == SourcetraceStatus.NOT_APPLICABLE
        # nothing of the manual case is claimed for SourceTrace (no CNR; the internal one never)
        assert st.claim_due(s, document_id=doc.id) is None
        assert st.claim_due(s, document_id=uuid.UUID(order.json()["id"])) is None
        s.rollback()


def test_lookup_answers_unavailable_when_every_court_slot_is_busy(world, napix, monkeypatch, tmp_path):
    import threading

    from aslms.core.config import Settings
    from aslms.services import case_entry

    gw, client, hc = napix
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    monkeypatch.setattr(case_entry, "DC_LOOKUPS_LIVE", True)  # as round 4 makes them
    api = ds.make_api(world, tmp_path, napix_request_wait_seconds=0)
    try:
        api.app.state.napix_factory = lambda: (client, hc)
        slots = threading.BoundedSemaphore(1)
        slots.acquire()  # the only slot is in use
        api.app.state.napix_slots = slots
        with world.Session() as s:
            court = Court(
                est_code="ASKM01",
                name="District Judge and Addl. Dist. Judges",
                court_level=CourtLevel.DC,
                napix_family=NapixFamily.DC,
                ref_code="ASKM01",
            )
            s.add(court)
            s.flush()
            ct = CaseType(
                court_id=court.id, case_type_code=44, type_name="L A Reference Case", short_name="LA Ref"
            )
            s.add(ct)
            s.commit()
            court_id, ct_id = court.id, ct.id
        r = api.post(
            "/case-entries/lookup",
            json={"court_id": str(court_id), "case_type_id": str(ct_id), "number": 49, "year": 2023},
            headers=ds.login(api, "edu_off1"),
        )
        assert r.status_code == 200, r.text
        assert r.json()["outcome"] == "unavailable" and r.json()["reason"] == "napix_busy"
        assert r.json()["calls"] == 0
    finally:
        api.__exit__(None, None, None)


def test_entry_routes_hide_the_case_from_another_department_and_need_a_login(api, world, forum):
    """Visibility on the server: a user outside the owning department gets 404 on every case-bound entry route,
    and no token is 401."""
    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    ref = _enter(api, h, court_id, ct_id, 71)["case_id"]
    other = ds.login(api, "health_off")
    nxt = (today_ist() + timedelta(days=3)).isoformat()
    probes = [
        ("get", f"/cases/{ref}/entry", None),
        ("patch", f"/cases/{ref}/entry", {"values": {"subject": "x"}, "reason": "A reason"}),
        (
            "post",
            f"/cases/{ref}/hearing-update",
            {
                "hearing_date": today_ist().isoformat(),
                "what_happened": "Heard",
                "outcome": "heard",
                "next_date": nxt,
                "next_purpose": "Hearing",
            },
        ),
        ("get", f"/cases/{ref}/chain", None),
        ("get", f"/cases/{ref}/chain/suggestions", None),
    ]
    for method, url, body in probes:
        r = getattr(api, method)(url, headers=other, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        r = getattr(api, method)(url, **({"json": body} if body is not None else {}))
        assert r.status_code == 401, (method, url, r.status_code)
    assert api.post("/case-entries/lookup", json={}).status_code == 401
    with world.Session() as s:  # nothing was written by the refused calls
        n = s.scalar(
            sa.text(
                "select count(*) from audit_log where action in ('case_entry.corrected','case_entry.hearing_updated')"
            )
        )
        assert n == 0


def test_hearing_update_writes_the_events_and_the_audit_row(api, world, forum):
    from aslms.domain.events import AuditLog, Event

    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    ref = _enter(api, h, court_id, ct_id, 72)["case_id"]
    r = api.post(
        f"/cases/{ref}/hearing-update",
        json={
            "hearing_date": today_ist().isoformat(),
            "what_happened": "Adjourned at request",
            "outcome": "adjourned",
            "next_date": (today_ist() + timedelta(days=9)).isoformat(),
            "next_purpose": "Hearing",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    with world.Session() as s:
        types = {e.type.value for e in s.scalars(sa.select(Event).where(Event.case_id == uuid.UUID(ref)))}
        assert {"hearing_recorded", "next_date_entered"} <= types
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "case_entry.hearing_updated", AuditLog.case_id == uuid.UUID(ref))
            )
            == 1
        )


def test_uploaded_order_audit_flag_and_archive_ends_its_reading(api, world, forum):
    from aslms.domain.documents import Document
    from aslms.domain.events import AuditLog
    from aslms.services import order_sections
    from aslms.services.text_extract import extract_pending

    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    manual = _enter(api, h, court_id, ct_id, 73)["case_id"]
    pdf = sf.text_pdf(["Order dated today. List after two weeks for hearing."])
    r = _upload_order(api, h, manual, pdf)
    assert r.status_code == 201, r.text
    doc_id = uuid.UUID(r.json()["id"])
    with world.Session() as s:
        audit = s.scalar(
            sa.select(AuditLog).where(
                AuditLog.action == "document.uploaded", AuditLog.case_id == uuid.UUID(manual)
            )
        )
        assert audit.after.get("as_court_order") is True or audit.meta.get("as_court_order") is True
        extract_pending(s, api.store, document_id=doc_id)
        s.commit()
    r = api.post(f"/documents/{doc_id}/archive", json={"reason": "Wrong file uploaded"}, headers=h)
    assert r.status_code == 200, r.text
    with world.Session() as s:
        doc = s.get(Document, doc_id)
        assert doc.archived_at is not None and doc.sourcetrace_status.value == "not_applicable"
        order = s.scalar(sa.select(Order).where(Order.document_id == doc_id))
        assert order is not None  # never deleted
        assert (
            order_sections.read_batch(s, batch=10, order_id=order.id)["claimed"] == 0
        )  # readers join live documents
        s.rollback()


def _read_uploaded(api, world, case_id, pdf):
    """Upload a court order on the case, extract its text and read its sections; the order's id and document id."""
    from aslms.services import order_sections
    from aslms.services.text_extract import extract_pending

    h = ds.login(api, "edu_off1")
    r = _upload_order(api, h, case_id, pdf)
    assert r.status_code == 201, r.text
    doc_id = uuid.UUID(r.json()["id"])
    with world.Session() as s:
        order = s.scalar(sa.select(Order).where(Order.document_id == doc_id))
        assert extract_pending(s, api.store, document_id=doc_id)["extracted"] == 1
        assert order_sections.read_batch(s, batch=10, order_id=order.id)["claimed"] == 1
        s.commit()
        return order.id, doc_id


def test_uploaded_order_in_the_assistant_court_orders_with_uploaded_by(world, forum, tmp_path):
    """Decisions 44 and 45 (review finding 3): an uploaded court order of a case entered by hand is in the court-order
    corpus (never twice as a filing), cited with "Uploaded by <office>"; the court-record view names the uploader and
    gives the typed details only to those who may open the case. SourceTrace keeps it pending until the case has a
    CNR, as every uploaded filing (sourcetrace-connector, decision 8)."""
    from aslms.domain.documents import Document, SourcetraceStatus
    from aslms.services import assistant_sources as src
    from aslms.services import sourcetrace_ingest
    from tests.db import assistant_support as sup

    api = ds.make_api(world, tmp_path, assistant_mode="preview")
    api.app.state.assistant_config = sup.CONFIG
    try:
        court_id, ct_id = forum
        h = ds.login(api, "edu_off1")
        manual = _enter(api, h, court_id, ct_id, 71)["case_id"]
        pdf = sf.text_pdf(["The tribunal heard the axolotl reclamation dispute. List after two weeks."])
        order_id, doc_id = _read_uploaded(api, world, manual, pdf)
        with world.Session() as s:
            in_orders = s.scalar(
                sa.select(sa.func.count()).where(Document.id == doc_id, src.court_order_condition())
            )
            in_filings = s.scalar(
                sa.select(sa.func.count()).where(Document.id == doc_id, src.filing_base_condition())
            )
            assert (in_orders, in_filings) == (1, 0)
            assert s.get(Document, doc_id).sourcetrace_status == SourcetraceStatus.PENDING
            assert sourcetrace_ingest.claim_due(s, document_id=doc_id) is None  # waits for the CNR
            s.rollback()

        other = ds.login(api, "health_off")  # another department: may not open the manual case
        r = api.post(
            "/assistant/ask", headers=other, json={"question": "axolotl reclamation", "scope": "research"}
        )
        assert r.status_code == 200, r.text
        answer = r.json()["answer"]
        (cit,) = [c for c in answer["citations"] if c["document_id"] == str(doc_id)]
        assert cit["source_kind"] == "court_order" and cit["order_id"] == str(order_id)
        assert cit["uploaded_by"]["code"] == "EDU" and cit["uploaded_by"]["name"]
        assert cit["order_no"] is None and cit["case"]["visible"] is False and cit["case"]["id"] is None
        assert cit["open"]["kind"] == "court_order"

        view = api.get(f"/assistant/court-orders/{order_id}", headers=other, params={"message": answer["id"]})
        assert view.status_code == 200, view.text
        body = view.json()
        assert body["order"]["uploaded_by"]["code"] == "EDU" and body["case_visible"] is False
        assert body["case"]["parties"] == [] and body["case"]["advocates"] == []
        assert body["case"]["case_no_text"] == "OA/71/2026"
        assert "Anil Bora" not in view.text

        r = api.post(
            "/assistant/ask", headers=h, json={"question": "axolotl reclamation", "scope": "research"}
        )
        answer = r.json()["answer"]
        own = api.get(
            f"/assistant/court-orders/{order_id}", headers=h, params={"message": answer["id"]}
        ).json()
        assert own["case_visible"] is True and "Anil Bora" in own["case"]["parties"]
    finally:
        api.__exit__(None, None, None)


def test_order_checks_list_an_uploaded_order_without_a_number(api, world, forum):
    """Review finding 4: an uploaded order (no `order_no`) whose printed date differs from the date entered shows on
    Order Reading Checks."""
    from tests.db import order_sections_support as o

    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    manual = _enter(api, h, court_id, ct_id, 81)["case_id"]
    lines = o.order_text(cnr=None, case_no="OA/81/2026", day="02.01.2020").replace("\f", "").splitlines()
    order_id, _doc = _read_uploaded(api, world, manual, sf.text_pdf(lines))
    r = api.get("/admin/data-load/gaps", headers=ds.login(api, "root"), params={"kind": "order_checks"})
    assert r.status_code == 200, r.text
    (item,) = [i for i in r.json()["items"] if i["order_id"] == str(order_id)]
    assert item["order_no"] is None and "date_differs" in item["checks"]


def _uploaded_with_reading(api, world, case_id, order_day, listed, read_on):
    """Upload a court order dated `order_day` whose text lists the case on `listed`, extract its text and read its
    next date as on `read_on`; the order's id and its document id."""
    from datetime import UTC, datetime, time

    from aslms.services import next_dates
    from aslms.services.text_extract import extract_pending

    h = ds.login(api, "edu_off1")
    pdf = sf.text_pdf([f"Order dated {order_day:%d.%m.%Y}.", f"List on {listed:%d.%m.%Y}."])
    r = _upload_order(api, h, case_id, pdf, doc_date=order_day.isoformat())
    assert r.status_code == 201, r.text
    doc_id = uuid.UUID(r.json()["id"])
    with world.Session() as s:
        order = s.scalar(sa.select(Order).where(Order.document_id == doc_id))
        assert extract_pending(s, api.store, document_id=doc_id)["extracted"] == 1
        next_dates.read_pending(s, order_id=order.id, now=datetime.combine(read_on, time(6, 0), tzinfo=UTC))
        s.commit()
        return order.id, doc_id


def _next_hearing(world, case_id):
    from aslms.domain.cases import Case
    from aslms.services import next_hearing

    with world.Session() as s:
        next_hearing.refresh(s, [uuid.UUID(case_id)])
        s.commit()
        case = s.get(Case, uuid.UUID(case_id))
        return case.next_hearing_on, case.next_hearing_basis.value if case.next_hearing_basis else None


def test_hearing_update_date_wins_over_a_passed_date_read_from_an_uploaded_order(api, world, forum):
    """Review finding 2 (decision 42): on a case entered by hand, the next date the holder enters with Update After
    Hearing is the case's next hearing, not a passed date read from an earlier uploaded order."""
    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    manual = _enter(api, h, court_id, ct_id, 81)["case_id"]
    t = today_ist()
    order_day, listed = t - timedelta(days=10), t - timedelta(days=3)
    _uploaded_with_reading(api, world, manual, order_day, listed, order_day + timedelta(days=1))
    assert _next_hearing(world, manual) == (listed, "order")  # Date Passed, from the uploaded order
    later = t + timedelta(days=20)
    r = api.post(
        f"/cases/{manual}/hearing-update",
        json={
            "hearing_date": listed.isoformat(),
            "what_happened": "Adjourned at the request of the respondent",
            "outcome": "adjourned",
            "next_date": later.isoformat(),
            "next_purpose": "Reply",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert _next_hearing(world, manual) == (later, "manual")


def test_archiving_a_wrong_uploaded_order_ends_its_next_date(api, world, forum):
    """Review finding 3 (decision 44): archiving a wrong uploaded order ends its reading - its next date stops, the
    holder's date it had replaced is open again, and the right order dated earlier becomes current and is read."""
    from aslms.domain.alerts import NextDate
    from aslms.domain.documents import OrderNextDateStatus
    from aslms.domain.events import AuditLog
    from aslms.services import next_dates

    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    t = today_ist()
    entered = t + timedelta(days=3)
    manual = _enter(
        api, h, court_id, ct_id, 83, next_hearing_date=entered.isoformat(), next_purpose="Hearing"
    )["case_id"]
    wrong_id, wrong_doc = _uploaded_with_reading(
        api, world, manual, t - timedelta(days=1), t + timedelta(days=40), t
    )
    assert _next_hearing(world, manual) == (t + timedelta(days=40), "order")
    right_id, _ = _uploaded_with_reading(api, world, manual, t - timedelta(days=2), t + timedelta(days=30), t)
    assert _next_hearing(world, manual) == (t + timedelta(days=40), "order")  # not current while the wrong is

    r = api.post(f"/documents/{wrong_doc}/archive", json={"reason": "Wrong file uploaded"}, headers=h)
    assert r.status_code == 200, r.text
    with world.Session() as s:
        wrong_rows = s.scalars(sa.select(NextDate.review_status).where(NextDate.order_id == wrong_id)).all()
        assert wrong_rows and all(st.value == "superseded" for st in wrong_rows)
        right = s.get(Order, right_id)
        assert right.next_date_status == OrderNextDateStatus.PENDING and next_dates.is_current(s, right)
        assert not next_dates.is_current(s, s.get(Order, wrong_id))
        audit = s.scalar(
            sa.select(AuditLog).where(
                AuditLog.action == "document.archived", AuditLog.case_id == uuid.UUID(manual)
            )
        )
        assert audit.after["order_reading_ended"]["reread"] == 1
        assert audit.after["order_reading_ended"]["reopened"] == 1  # the holder's date the wrong one replaced
        assert s.scalar(
            sa.select(AuditLog.id).where(
                AuditLog.action == "next_date.reopened", AuditLog.case_id == uuid.UUID(manual)
            )
        )
    assert _next_hearing(world, manual) == (entered, "manual")
    with world.Session() as s:
        next_dates.read_pending(s, order_id=right_id)
        s.commit()
    assert _next_hearing(world, manual) == (t + timedelta(days=30), "order")


def _reopened(world, case_id):
    from aslms.domain.events import AuditLog

    with world.Session() as s:
        return s.scalars(
            sa.select(AuditLog.id).where(
                AuditLog.action == "next_date.reopened", AuditLog.case_id == uuid.UUID(case_id)
            )
        ).all()


def test_edit_entry_of_other_fields_keeps_a_later_order_reading(api, world, forum):
    """Review blocker 1, round 3: an Edit Entry that leaves the entry's next hearing as it was (here the subject only)
    does not reopen the holder's date that a later uploaded-order reading closed; the order's date stays the next
    hearing and no `next_date.reopened` row is written."""
    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    t = today_ist()
    manual = _enter(
        api,
        h,
        court_id,
        ct_id,
        85,
        next_hearing_date=(t + timedelta(days=3)).isoformat(),
        next_purpose="Hearing",
    )["case_id"]
    _uploaded_with_reading(api, world, manual, t - timedelta(days=1), t + timedelta(days=40), t)
    assert _next_hearing(world, manual) == (t + timedelta(days=40), "order")

    r = api.patch(
        f"/cases/{manual}/entry",
        json={"values": {"subject": "Service matter: seniority"}, "reason": "Subject added"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert _next_hearing(world, manual) == (t + timedelta(days=40), "order")
    r = api.patch(
        f"/cases/{manual}/entry",
        json={"values": {"next_purpose": "Final hearing"}, "reason": "Purpose corrected"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert _next_hearing(world, manual) == (t + timedelta(days=40), "order")
    assert _reopened(world, manual) == []


def test_edit_entry_that_changes_the_next_hearing_is_the_newer_word(api, world, forum):
    """Review blocker 1, round 3: an Edit Entry that changes the entry's next hearing is projected again - the new
    date entered after the order was read is the case's next hearing (decision 42)."""
    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    t = today_ist()
    manual = _enter(
        api,
        h,
        court_id,
        ct_id,
        86,
        next_hearing_date=(t + timedelta(days=3)).isoformat(),
        next_purpose="Hearing",
    )["case_id"]
    _uploaded_with_reading(api, world, manual, t - timedelta(days=1), t + timedelta(days=40), t)
    assert _next_hearing(world, manual) == (t + timedelta(days=40), "order")

    corrected = t + timedelta(days=9)
    r = api.patch(
        f"/cases/{manual}/entry",
        json={"values": {"next_hearing_date": corrected.isoformat()}, "reason": "Date typed wrongly"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert _next_hearing(world, manual) == (corrected, "manual")
    assert _reopened(world, manual) == []


def _ask(api, headers, lookup_id, remark="Our hospital stands on this land"):
    return api.post(
        "/case-entries/ask-holder", json={"lookup_id": str(lookup_id), "remark": remark}, headers=headers
    )


def test_ask_holder_from_a_held_elsewhere_lookup(api, world, forum):
    """Review blocker 2, round 3 (decision 33): Ask the Holding Department works from the duplicate screen's own
    lookup - the asker never needs the case id - and writes the alert to the holding department and the audit row."""
    from aslms.domain.alerts import Alert
    from aslms.domain.events import AuditLog

    court_id, ct_id = forum
    manual = _enter(api, ds.login(api, "edu_off1"), court_id, ct_id, 91)["case_id"]
    h = ds.login(api, "health_off")
    held = _held_elsewhere(api, h, court_id, ct_id, 91)
    assert held["holder"]["department"]["code"] == "EDU"

    r = _ask(api, h, held["lookup_id"])
    assert r.status_code == 204, r.text
    with world.Session() as s:
        alert = s.scalar(
            sa.select(Alert).where(Alert.case_id == uuid.UUID(manual), Alert.kind == "ownership")
        )
        assert alert is not None and alert.data["event"] == "ask_holder"
        assert alert.office_id == world.office(s, "EDU").id and alert.data["from_office_code"] == "HEALTH"
        audit = s.scalar(
            sa.select(AuditLog).where(
                AuditLog.action == "case_entry.ask_holder", AuditLog.case_id == uuid.UUID(manual)
            )
        )
        assert audit.after["lookup_id"] == held["lookup_id"] and audit.after["holding_office_code"] == "EDU"


def test_ask_holder_refuses_alike_another_officers_expired_or_other_lookups_and_a_case_id(api, world, forum):
    """Review blocker 2, round 3: one refusal (409 `lookup_expired`) for another officer's lookup, an expired lookup,
    a lookup that did not find the case held elsewhere and a case id given as a lookup id; the raw `case_id` body
    is no longer accepted. No alert is raised by any of them."""
    from aslms.domain.alerts import Alert
    from aslms.domain.entries import CaseEntryLookup

    court_id, ct_id = forum
    edu = ds.login(api, "edu_off1")
    manual = _enter(api, edu, court_id, ct_id, 92)["case_id"]
    held = _held_elsewhere(api, ds.login(api, "health_off"), court_id, ct_id, 92)
    refusals = []

    # another officer (another HEALTH login with the function) cannot use the lookup
    refusals.append(_ask(api, ds.login(api, "health_admin"), held["lookup_id"]))
    # the holding department's own officer cannot use it either
    refusals.append(_ask(api, ds.login(api, "edu_off2"), held["lookup_id"]))
    # a case id in place of a lookup id
    h = ds.login(api, "health_off")
    refusals.append(_ask(api, h, manual))
    # a lookup that is not `held_elsewhere` (nothing held under that number)
    r = api.post(
        "/case-entries/lookup",
        json={"court_id": str(court_id), "case_type_id": str(ct_id), "number": 93, "year": 2026},
        headers=h,
    )
    assert r.json()["outcome"] == "not_covered"
    refusals.append(_ask(api, h, r.json()["lookup_id"]))
    # the lookup once expired
    with world.Session() as s:
        row = s.get(CaseEntryLookup, uuid.UUID(held["lookup_id"]))
        row.expires_at = row.created_at - timedelta(minutes=1)
        s.commit()
    refusals.append(_ask(api, h, held["lookup_id"]))

    bodies = [(r.status_code, r.json()["detail"]) for r in refusals]
    assert all(b == bodies[0] for b in bodies), bodies
    assert bodies[0][0] == 409 and bodies[0][1]["code"] == "lookup_expired"

    r = api.post(
        "/case-entries/ask-holder", json={"case_id": manual, "remark": "Our hospital land matter"}, headers=h
    )
    assert r.status_code == 422, r.text
    with world.Session() as s:
        data = s.scalars(sa.select(Alert.data).where(Alert.case_id == uuid.UUID(manual))).all()
        assert not [d for d in data if (d or {}).get("event") == "ask_holder"]


def test_edit_entry_disposal_with_no_typed_date_closes_the_open_manual_date(api, world, forum):
    """Review regression of the third pass (decisions 36 and 38): a disposal entered by Edit Entry closes the case's
    open manual next date even when the entry holds no typed next hearing (the date entered through Next Dates)."""
    court_id, ct_id = forum
    h = ds.login(api, "edu_off1")
    t = today_ist()
    manual = _enter(api, h, court_id, ct_id, 87)["case_id"]
    r = api.post(f"/cases/{manual}/next-dates", headers=h, json={"next_date": str(t + timedelta(days=20))})
    assert r.status_code == 201, r.text
    assert _next_hearing(world, manual) == (t + timedelta(days=20), "manual")

    r = api.patch(
        f"/cases/{manual}/entry",
        json={
            "values": {
                "status": "disposed",
                "decision_date": t.isoformat(),
                "disposal_nature": "Disposed of as infructuous",
            },
            "reason": "Disposed by the Tribunal",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert _next_hearing(world, manual) == (None, None)
