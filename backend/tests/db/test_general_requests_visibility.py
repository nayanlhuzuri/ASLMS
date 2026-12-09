"""General requests: who sees what (decision 20), the documents (decision 16) and the API (design `general-requests`,
"API"). Visibility is decided in SQL; anyone outside it gets 404 on every read, list, count and download."""

from __future__ import annotations

import json

import pytest
import sqlalchemy as sa

from aslms.domain.documents import DocKind, Document
from aslms.domain.events import AuditLog
from aslms.domain.general_requests import GeneralRequest, GeneralRequestDocument
from aslms.domain.org import Office
from aslms.domain.reference import Role
from aslms.services import general_requests as gr
from tests import samplefiles as sf
from tests.db import docs_support as ds
from tests.db import requests_support as h
from tests.db.docs_support import login, make_api
from tests.db.world import add_membership, make_case


def _sees(s, world, key: str, req: GeneralRequest) -> bool:
    try:
        gr.get(s, world.user(s, key), req.ref_no)
        return True
    except gr.RequestNotFound:
        return False


# ------------------------------------------------------------------------------------------------ visibility


def test_requester_sees_own_full_track_after_leaving_office(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        h.act(s, world, "edu_admin", gr.add_remark, req, remark="Which office is it for?")
        off1 = world.user(s, "edu_off1")
        # the officer moves to HEALTH: the EDU membership ends, the request stays theirs by login
        add_membership(s, off1, world.office(s, "HEALTH"), Role.DEPT_OFFICER, "Officer")
        old = world.membership(s, "edu_off1", "EDU")
        old.is_active, old.is_primary, old.deactivated_at = False, False, sa.func.now()
        s.flush()
        assert _sees(s, world, "edu_off1", req)
        detail = gr.detail(s, world.user(s, "edu_off1"), req)
        assert [t["kind"] for t in detail["steps"]] == ["raised", "remark"]
        assert detail["steps"][1]["remark"] == "Which office is it for?"
        assert detail["actions"] == ["remark", "withdraw"]
        assert [i["ref_no"] for i in gr.list_mine(s, world.user(s, "edu_off1"))["items"]] == [req.ref_no]
        h.act(
            s, world, "edu_off1", gr.add_remark, req, remark="For the Secondary directorate"
        )  # acts from HEALTH


def test_department_handler_sees_department_requests_at_both_levels(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        h.act(s, world, "edu_admin", gr.forward, req, remark="To the State")
        assert _sees(s, world, "edu_admin", req)
        assert gr.allowed_actions(s, world.user(s, "edu_admin"), req) == []
        h.act(s, world, "root", gr.resolve_request, req, outcome="done", remark="Done")
        h.act(s, world, "edu_off1", gr.close, req)
        assert _sees(s, world, "edu_admin", req)
        assert [i["ref_no"] for i in gr.queue(s, world.user(s, "edu_admin"), tab="done")["items"]] == [
            req.ref_no
        ]


def test_other_department_admin_gets_404(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        assert not _sees(s, world, "health_admin", req)
        assert gr.queue(s, world.user(s, "health_admin"), tab="waiting")["total"] == 0


def test_department_head_and_auditor_get_404(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        for key in ("edu_head", "edu_auditor", "oversight", "edu_off2", "dse_user"):
            assert not _sees(s, world, key, req), key


def test_super_admin_sees_all_acts_only_at_state(world):
    with world.Session() as s:
        dept = h.raise_as(s, world, "edu_off1")
        state = h.raise_as(s, world, "oversight")
        root = world.user(s, "root")
        assert _sees(s, world, "root", dept) and _sees(s, world, "root", state)
        assert gr.allowed_actions(s, root, dept) == []
        assert gr.allowed_actions(s, root, state) == ["remark", "resolve"]


def test_lists_counts_and_downloads_apply_visibility(world, tmp_path):
    api = make_api(world, tmp_path)
    off1, admin, health, root = (login(api, k) for k in ("edu_off1", "edu_admin", "health_admin", "root"))
    order = sf.text_pdf(["The officer's joining report"])
    r = api.post(
        "/requests",
        data={
            "request": json.dumps({"kind": "new_user", "subject": h.SUBJECT, "description": h.DESCRIPTION})
        },
        files=[("files", ("joining.pdf", order, "application/pdf"))],
        headers=off1,
    )
    assert r.status_code == 201, r.text
    detail = r.json()
    ref = detail["ref_no"].replace("/", "-")
    doc = detail["attachments"][0]["ref_no"].replace("/", "-")
    assert detail["status_label"] == "With Department Administrator" and detail["expected_seq"] == 1
    assert api.get(f"/requests/{ref}", headers=admin).status_code == 200
    assert api.get(f"/requests/{ref}", headers=health).status_code == 404
    assert api.get(f"/requests/{ref}/attachments/{doc}/file", headers=admin).content == order
    assert api.get(f"/requests/{ref}/attachments/{doc}/file", headers=health).status_code == 404
    assert api.get(f"/requests/{ref}/attachments/{doc}/file", headers=root).status_code == 200
    assert api.get("/requests/mine", headers=health).json()["total"] == 0
    assert api.get("/requests/mine", headers=off1).json()["total"] == 1
    assert api.get("/requests/mine/counts", headers=off1).json() == {"open": 1, "resolved_waiting": 0}
    assert api.get("/admin/requests", headers=health).json()["total"] == 0
    assert api.get("/admin/requests", headers=admin).json()["total"] == 1
    assert api.get("/admin/requests/counts", headers=admin).json()["waiting"] == 1
    assert api.get("/admin/requests", headers=off1).status_code == 403  # no handler function
    assert api.get("/admin/requests?tab=departments", headers=root).json()["total"] == 1
    assert api.get("/admin/requests?sort=nope", headers=root).json()["detail"]["code"] == "bad_sort"


def test_linked_case_hidden_for_reader_without_access(world):
    from aslms.services import ownership as own

    with world.Session() as s:
        actor, admin = world.actor(s, "edu_admin")
        case = make_case(s)
        own.claim(s, actor, admin, case)
        req = h.raise_as(s, world, "edu_admin", kind="case_data", case_ref=case.ref_no)
        mine = gr.detail(s, world.user(s, "edu_admin"), req)["case"]
        assert mine["hidden"] is False and mine["ref_no"] == case.ref_no
        assert gr.detail(s, world.user(s, "root"), req)["case"]["hidden"] is False
        # the head of HEALTH alerted about it would not see the EDU case: the reader's own visibility decides
        other = gr._case_out(s, world.user(s, "health_admin"), req)
        assert other == {"hidden": True, "ref_no": None, "case_no_text": None, "title": None}


# ------------------------------------------------------------------------------------------------ documents


def test_upload_rules_type_size_scan_before_storage(world, tmp_path):
    api = make_api(world, tmp_path)
    off1 = login(api, "edu_off1")
    body = {"request": json.dumps({"kind": "other", "subject": h.SUBJECT, "description": h.DESCRIPTION})}
    r = api.post("/requests", data=body, files=[("files", ("x.exe", sf.exe()))], headers=off1)
    assert r.status_code == 415 and r.json()["detail"]["code"] == "type_not_allowed"
    big = api.settings.upload_max_bytes + 1
    r = api.post("/requests", data=body, files=[("files", ("big.pdf", b"%PDF" + b"0" * big))], headers=off1)
    assert r.status_code == 413
    six = [("files", (f"p{i}.pdf", sf.text_pdf([f"page {i}"]))) for i in range(6)]
    r = api.post("/requests", data=body, files=six, headers=off1)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "too_many_files"
    api.scanner.fail = True
    r = api.post("/requests", data=body, files=[("files", ("a.pdf", sf.text_pdf(["fine"])))], headers=off1)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "scanner_unavailable"
    api.scanner.fail = False
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(GeneralRequest)) == 0
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(Document).where(Document.kind == DocKind.ADMIN))
            == 0
        )
    r = api.post("/requests", data=body, files=[("files", ("p.png", sf.png()))], headers=off1)
    assert r.status_code == 201, r.text
    with world.Session() as s:
        doc = s.scalar(sa.select(Document).where(Document.kind == DocKind.ADMIN))
        assert doc.doc_type.value == "request_attachment" and doc.case_id is None
        assert doc.visibility.value == "private_to_office" and doc.doc_group.value == "internal"


def test_one_infected_file_refuses_whole_step(world, tmp_path):
    api = make_api(world, tmp_path)
    off1, admin = login(api, "edu_off1"), login(api, "edu_admin")
    body = {"request": json.dumps({"kind": "other", "subject": h.SUBJECT, "description": h.DESCRIPTION})}
    infected = sf.text_pdf(["order"]) + b"__ASLMS_INFECTED__"
    r = api.post(
        "/requests",
        data=body,
        files=[("files", ("a.pdf", sf.text_pdf(["fine"]))), ("files", ("b.pdf", infected))],
        headers=off1,
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "infected"
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(GeneralRequest)) == 0
        assert ds.audit_rows(s, "document.upload_rejected")[0].after["reason"] == "infected"
    r = api.post("/requests", data=body, headers=off1)
    ref, seq = r.json()["ref_no"].replace("/", "-"), r.json()["expected_seq"]
    r = api.post(
        f"/requests/{ref}/forward",
        data={"expected_seq": seq, "remark": "To the State"},
        files=[("files", ("a.pdf", sf.text_pdf(["fine"]))), ("files", ("b.pdf", infected))],
        headers=admin,
    )
    assert r.status_code == 422
    detail = api.get(f"/requests/{ref}", headers=off1).json()
    assert detail["level"] == "department" and [t["kind"] for t in detail["steps"]] == ["raised"]


def test_duplicate_file_refused(world, tmp_path):
    with world.Session() as s:
        paper = h.pdf("the same paper")
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.raise_as(s, world, "edu_off1", uploads=h.uploads(tmp_path, paper, paper))
        assert exc.value.code == "duplicate"
        req = h.raise_as(s, world, "edu_off1", uploads=h.uploads(tmp_path, paper))
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.act(
                s,
                world,
                "edu_admin",
                gr.add_remark,
                req,
                remark="Attached again",
                uploads=h.uploads(tmp_path, paper),
            )
        assert exc.value.code == "duplicate" and exc.value.http_status == 409


def test_twenty_documents_per_request(world, tmp_path):
    with world.Session() as s:
        req = h.raise_as(
            s,
            world,
            "edu_off1",
            uploads=h.uploads(tmp_path, *[h.pdf(f"paper {i} of five") for i in range(5)]),
        )
        for batch in range(3):
            papers = [h.pdf(f"batch {batch} paper {i}") for i in range(5)]
            h.act(
                s,
                world,
                "edu_off1",
                gr.add_remark,
                req,
                remark=f"Batch {batch}",
                uploads=h.uploads(tmp_path, *papers),
            )
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.act(
                s,
                world,
                "edu_off1",
                gr.add_remark,
                req,
                remark="One more",
                uploads=h.uploads(tmp_path, h.pdf("extra")),
            )
        assert exc.value.code == "too_many_files"
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(GeneralRequestDocument)
                .where(GeneralRequestDocument.request_id == req.id)
            )
            == 20
        )


def test_attachment_never_sourcetrace_and_not_in_case_search(world, tmp_path):
    api = make_api(world, tmp_path)
    off1, root = login(api, "edu_off1"), login(api, "root")
    body = {"request": json.dumps({"kind": "other", "subject": h.SUBJECT, "description": h.DESCRIPTION})}
    r = api.post(
        "/requests",
        data=body,
        files=[("files", ("a.pdf", sf.text_pdf(["zebra crossing note"])))],
        headers=off1,
    )
    assert r.status_code == 201
    with world.Session() as s:
        doc = s.scalar(sa.select(Document).where(Document.kind == DocKind.ADMIN))
        assert doc.sourcetrace_status.value == "not_applicable"
        doc_id = doc.id
    assert api.get(f"/documents/{doc_id}", headers=root).status_code == 404
    assert api.get(f"/documents/{doc_id}", headers=off1).status_code == 404
    types = [t["code"] for t in api.get("/documents/types", headers=off1).json()["items"]]
    assert "request_attachment" not in types
    with world.Session() as s:
        actor, admin_u = world.actor(s, "edu_admin")
        from aslms.services import ownership as own

        case = make_case(s)
        own.claim(s, actor, admin_u, case)
        s.commit()
        case_ref = case.ref_no.replace("/", "-")
    r = ds.upload(api, login(api, "edu_admin"), case_ref, sf.text_pdf(["x"]), doc_type="request_attachment")
    assert r.status_code == 400


def test_download_audited(world, tmp_path):
    api = make_api(world, tmp_path)
    off1, admin = login(api, "edu_off1"), login(api, "edu_admin")
    body = {"request": json.dumps({"kind": "other", "subject": h.SUBJECT, "description": h.DESCRIPTION})}
    r = api.post("/requests", data=body, files=[("files", ("a.pdf", sf.text_pdf(["a paper"])))], headers=off1)
    ref = r.json()["ref_no"].replace("/", "-")
    doc = r.json()["attachments"][0]["ref_no"]
    assert (
        api.get(
            f"/requests/{ref}/attachments/{doc.replace('/', '-')}/file?disposition=inline", headers=admin
        ).status_code
        == 200
    )
    with world.Session() as s:
        rows = s.scalars(sa.select(AuditLog).where(AuditLog.action == "document.downloaded")).all()
        assert [(a.after["ref_no"], a.after["disposition"]) for a in rows] == [(doc, "inline")]
        assert rows[0].actor_office_code == "EDU"


def test_ticket_uploads_unchanged_after_helper_move(world, tmp_path):
    """The ticket documents still go through the moved helpers: checked first, one refusal refuses all, stored as
    `government_order` on the department admin's office."""
    api = make_api(world, tmp_path)
    admin = login(api, "edu_admin")
    with world.Session() as s:
        mid = str(world.membership(s, "edu_off1").id)
    body = {
        "request": json.dumps(
            {
                "department": "EDU",
                "operation": "replace",
                "incoming": {"membership_id": mid},
                "outgoing": {"mode": "retype"},
            }
        )
    }
    paper = sf.text_pdf(["Government order"])
    r = api.post(
        "/admin/tickets/head-change",
        data=body,
        files=[("files", ("a.pdf", paper)), ("files", ("b.pdf", paper))],
        headers=admin,
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate"
    r = api.post("/admin/tickets/head-change", data=body, files=[("files", ("a.pdf", paper))], headers=admin)
    assert r.status_code == 202, r.text
    assert r.json()["documents"][0]["doc_type"] == "government_order"


# ------------------------------------------------------------------------------------------------ the API


def test_api_flow_and_refusals(world, tmp_path):
    api = make_api(world, tmp_path)
    off1, admin, root = login(api, "edu_off1"), login(api, "edu_admin"), login(api, "root")
    kinds = api.get("/requests/kinds", headers=off1).json()["items"]
    assert [k["code"] for k in kinds] == [
        "new_user",
        "access_change",
        "case_data",
        "portal_problem",
        "other",
        "case_type",  # design manual-case-entry, decision 50 (migration 0046)
    ]
    assert kinds[0]["label"] == "New User" and "email" in kinds[0]["fields"]["properties"]
    assert api.get("/requests/routing", headers=off1).json() == {
        "level": "department",
        "department": {"code": "EDU", "name": "Education"},
        "reason": None,
    }
    assert api.get("/requests/routing", headers=root).json()["detail"]["code"] == "no_higher_level"
    bad = api.post("/requests", data={"request": json.dumps({"kind": "other", "secret": 1})}, headers=off1)
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_field"
    r = api.post(
        "/requests",
        data={"request": json.dumps({"kind": "other", "subject": h.SUBJECT, "description": h.DESCRIPTION})},
        headers=root,
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "no_higher_level"
    r = api.post(
        "/requests",
        data={"request": json.dumps({"kind": "other", "subject": h.SUBJECT, "description": h.DESCRIPTION})},
        headers=off1,
    )
    ref = r.json()["ref_no"].replace("/", "-")
    r = api.post(f"/requests/{ref}/forward", data={"expected_seq": 1, "remark": ""}, headers=admin)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_field"
    r = api.post(f"/requests/{ref}/forward", data={"expected_seq": 0, "remark": "Over"}, headers=admin)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "request_changed"
    assert r.json()["detail"]["expected_seq"] == 1
    r = api.post(f"/requests/{ref}/forward", data={"expected_seq": 1, "remark": "Over to you"}, headers=admin)
    assert r.status_code == 200 and r.json()["level"] == "state"
    r = api.post(
        f"/requests/{ref}/resolve",
        data={"expected_seq": 2, "outcome": "done", "remark": "x y z"},
        headers=admin,
    )
    assert r.status_code == 403
    r = api.post(f"/requests/{ref}/send-back", data={"expected_seq": 2, "remark": "Yours"}, headers=root)
    assert r.status_code == 200 and r.json()["send_back_count"] == 1
    r = api.post(f"/requests/{ref}/remarks", data={"expected_seq": 3, "remark": "Any news?"}, headers=off1)
    assert r.status_code == 200
    r = api.post(
        f"/requests/{ref}/resolve",
        data={"expected_seq": 4, "outcome": "done", "remark": "Done now"},
        headers=admin,
    )
    assert r.status_code == 200 and r.json()["actions"] == []
    r = api.post(f"/requests/{ref}/reopen", data={"expected_seq": 5, "remark": "Not working"}, headers=off1)
    assert r.status_code == 200 and r.json()["status"] == "open"
    r = api.post(f"/requests/{ref}/withdraw", json={"expected_seq": 6}, headers=off1)
    assert r.status_code == 200 and r.json()["status"] == "withdrawn"
    r = api.post(f"/requests/{ref}/close", json={"expected_seq": 7}, headers=off1)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "bad_transition"
    r = api.post(f"/requests/{ref}/take", json={"expected_seq": 7, "remark": "Mine"}, headers=root)
    assert r.status_code == 409
    assert api.get("/requests/ASLMS-EDU-GRQ-2026-999999", headers=off1).status_code == 404


def test_no_office_login_uses_the_api(world, tmp_path):
    from aslms.domain.org import User
    from aslms.services.users import hash_password

    with world.Session() as s:
        s.add(
            User(
                email="nobody@example.org",
                password_hash=hash_password("correct-horse-battery-7"),
                full_name="No Body",
            )
        )
        s.commit()
    api = make_api(world, tmp_path)
    from tests.db.auth_support import bearer

    who = bearer(api, "nobody@example.org", "correct-horse-battery-7")
    r = api.post(
        "/requests",
        data={
            "request": json.dumps(
                {"kind": "access_change", "subject": "Please add me", "description": h.DESCRIPTION}
            )
        },
        headers=who,
    )
    assert r.status_code == 201, r.text
    assert r.json()["level"] == "state" and r.json()["department"] is None
    with world.Session() as s:
        root_office = s.scalar(sa.select(Office).where(Office.code == "GOA"))
        assert r.json()["ref_no"].startswith(f"ASLMS/{root_office.code}/GRQ/")
