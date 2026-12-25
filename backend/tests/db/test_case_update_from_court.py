"""Update From the Court on the case (design `data-collection-redesign`, section H, decisions 50-56; round 4): the
function `cases.update_from_court` (the Super Administrator's by default, grantable under the delegation rule), the case
update and Fetch Order on the immediate path at `NOW_ONE` with the person, the guards (function, visibility, merged, no
reference, already stored), the running request answered again, the audit rows, `court_data` on the case summary, the
progress read and the calls logged under the person."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
import sqlalchemy as sa

from aslms.domain.cases import Case
from aslms.domain.courts import Court
from aslms.domain.documents import DownloadStatus, Order, OrderKind
from aslms.domain.events import AuditLog, Event
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, FetchStatus, NapixCallLog
from aslms.domain.org import RolePermission
from aslms.domain.reference import Permission, Role
from aslms.services import case_dedupe, collect, queue
from aslms.services.audit import Actor
from aslms.services.load_policy import NOW_BULK, NOW_ONE
from aslms.services.napix_store import NapixRecorder
from aslms.services.refno import allocate_case_ref_no
from tests.db import docs_support as ds
from tests.db import report_support as rs
from tests.db.world import make_case

FN = Permission.CASES_UPDATE_FROM_COURT
CNR = "GAHC010129772026"  # the scripted gateway's dossier, with three orders


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


def _err(r) -> dict:
    return r.json()["detail"]


def _audits(world, action: str) -> list[AuditLog]:
    with world.Session() as s:
        return list(
            s.scalars(sa.select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at))
        )


def _now_rows(world) -> list[FetchQueueItem]:
    """The rows at a "now" priority (a claim queues its own court refresh at the normal turn)."""
    return [r for r in _rows(world) if r.priority <= NOW_BULK]


def _rows(world) -> list[FetchQueueItem]:
    with world.Session() as s:
        return list(
            s.scalars(sa.select(FetchQueueItem).order_by(FetchQueueItem.kind, FetchQueueItem.ref)).all()
        )


def _orders(s, case: Case, n: int, *, not_available: int = 0, failed: int = 0) -> list[Order]:
    """`n` court orders without a stored PDF: the first `not_available` not available at the court, the next `failed`
    failed."""
    out = []
    for i in range(n):
        status = DownloadStatus.PENDING
        if i < not_available:
            status = DownloadStatus.NOT_AVAILABLE
        elif i < not_available + failed:
            status = DownloadStatus.FAILED
        o = Order(
            case_id=case.id,
            order_no=str(i + 1),
            order_date=date(2025, 1, 6) + timedelta(days=i),
            kind=OrderKind.INTERIM,
            download_status=status,
        )
        s.add(o)
        out.append(o)
    s.flush()
    return out


def _held(s, cnr: str | None = None, **kw) -> Case:
    case = make_case(s, cnr=cnr, **kw)
    case.last_full_refresh_at = datetime.now(UTC) - timedelta(days=3)
    s.flush()
    return case


def _grant(world, key: str) -> None:
    with world.Session() as s:
        rs.override(s, world, key, FN, rs.PermissionEffect.GRANT)
        s.commit()


def _update(api, h, ref: str):
    return api.post(f"/cases/{ref}/update-from-court", headers=h)


# ------------------------------------------------------------------------------------------------ the function


def test_update_from_court_function_seeded_for_no_type_super_admin_holds_it(api, world):
    with world.Session() as s:
        label = s.execute(
            sa.text("SELECT label, is_active FROM ref_permission WHERE code = :c"), {"c": FN.value}
        ).one()
        assert label == ("Update Case From the Court", True)
        rows = s.scalars(sa.select(RolePermission).where(RolePermission.permission == FN)).all()
        assert {r.role for r in rows} == {r for r in Role if r != Role.SUPER_ADMIN}
        assert not any(r.is_enabled for r in rows)
    root = api.get("/me", headers=ds.login(api, "root")).json()
    assert FN.value in root["functions"]
    for key in ("central_op", "edu_admin", "edu_head", "edu_off1", "oversight"):
        assert FN.value not in api.get("/me", headers=ds.login(api, key)).json()["functions"], key


def test_update_from_court_grantable_by_override_under_the_delegation_rule(api, world):
    with world.Session() as s:
        officer_id = world.user(s, "edu_off1").id
    body = {"effect": "grant", "reason": "trusted to spend court calls"}
    # the department admin holds users.grant but not this function: only a holder may grant it
    admin = ds.login(api, "edu_admin")
    r = api.put(f"/admin/users/{officer_id}/permissions/{FN.value}", json=body, headers=admin)
    assert r.status_code == 403, r.text
    root = ds.login(api, "root")
    r = api.put(f"/admin/users/{officer_id}/permissions/{FN.value}", json=body, headers=root)
    assert r.status_code == 200, r.text and FN.value in r.json()["functions"]
    assert FN.value in api.get("/me", headers=ds.login(api, "edu_off1")).json()["functions"]
    assert FN.value not in api.get("/me", headers=ds.login(api, "edu_off2")).json()["functions"]
    # holding the operator's Fetch Court Data Again does not imply it, nor the reverse
    assert "admin.napix_refetch" not in api.get("/me", headers=ds.login(api, "edu_off1")).json()["functions"]


# ------------------------------------------------------------------------------------------------ the guards


def test_update_case_403_without_the_function(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001012025")
        rs.claim(s, world, case)
        (order,) = _orders(s, case, 1)
        ref, order_id = str(case.id), order.id
        s.commit()
    for key in ("central_op", "edu_admin", "edu_off1", "oversight"):
        h = ds.login(api, key)
        assert _update(api, h, ref).status_code == 403, key
        assert api.post(f"/cases/{ref}/orders/{order_id}/fetch", headers=h).status_code == 403, key
        assert api.get(f"/cases/{ref}/court-update", headers=h).status_code == 403, key
    assert _now_rows(world) == []
    assert (
        _audits(world, collect.CASE_UPDATE_ACTION) == [] and _audits(world, collect.ORDER_FETCH_ACTION) == []
    )
    assert _update(api, {}, ref).status_code == 401


def test_update_case_404_when_the_case_is_not_visible(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001022025")
        rs.claim(s, world, case)  # an Education case
        (order,) = _orders(s, case, 1)
        ref, order_id = str(case.id), order.id
        s.commit()
    _grant(world, "health_off")
    h = ds.login(api, "health_off")
    r = _update(api, h, ref)
    assert r.status_code == 404 and _err(r)["code"] == "not_found"
    assert api.post(f"/cases/{ref}/orders/{order_id}/fetch", headers=h).status_code == 404
    assert api.get(f"/cases/{ref}/court-update", headers=h).status_code == 404
    assert _update(api, h, str(uuid.uuid4())).status_code == 404
    assert _now_rows(world) == [] and _audits(world, collect.CASE_UPDATE_ACTION) == []
    # a member of the owning department granted the function may update it
    _grant(world, "edu_admin")
    assert _update(api, ds.login(api, "edu_admin"), ref).status_code == 202


def _merged(s, holder: Case) -> Case:
    court = s.scalar(sa.select(Court).where(Court.est_code == "GAHC01"))
    merged = Case(
        court_id=court.id,
        case_no_text=holder.case_no_text,
        ref_no=allocate_case_ref_no(s, court),
        is_provisional=True,
    )
    s.add(merged)
    s.flush()
    case_dedupe.merge_provisional(s, merged, holder, Actor.system("test"))
    return merged


def test_update_case_409_merged_and_no_reference(api, world):
    with world.Session() as s:
        holder = make_case(s, cnr="GAHC010001032025", case_no="WA/103/2025")
        merged = _merged(s, holder)
        bare = make_case(s, cnr="")
        bare.cnr, bare.case_no_text, bare.is_provisional = None, None, True
        s.flush()
        refs = {"merged": str(merged.id), "holder": holder.ref_no, "bare": str(bare.id)}
        s.commit()
    h = ds.login(api, "root")
    r = _update(api, h, refs["merged"])
    assert r.status_code == 409 and _err(r)["code"] == "merged" and _err(r)["ref_no"] == refs["holder"]
    r = _update(api, h, refs["bare"])
    assert r.status_code == 409 and _err(r)["code"] == "no_reference"
    assert _rows(world) == [] and _audits(world, collect.CASE_UPDATE_ACTION) == []


def test_update_case_409_manual_entry_without_cnr(api, world):
    from aslms.domain.cases import FirstSeenSource

    with world.Session() as s:
        manual = make_case(s, cnr="")
        manual.cnr, manual.first_seen_source = None, FirstSeenSource.MANUAL
        s.flush()
        ref = str(manual.id)
        s.commit()
    r = _update(api, ds.login(api, "root"), ref)
    assert r.status_code == 409 and _err(r)["code"] == "manual_entry"
    assert _rows(world) == [] and _audits(world, collect.CASE_UPDATE_ACTION) == []


# ------------------------------------------------------------------------------------------------ the update


def test_update_case_queues_dossier_at_now_one_in_the_request_lane_with_the_person(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001042025")
        ref = str(case.id)
        root_id = world.user(s, "root").id
        s.commit()
    r = _update(api, ds.login(api, "root"), ref)
    assert r.status_code == 202, r.text
    out = r.json()
    assert out["already_running"] is False and out["family"] == "hc" and out["limit_used_up"] is False
    (row,) = _rows(world)
    assert (row.kind, row.ref, row.priority, row.lane, row.requested_by, row.status) == (
        FetchKind.DOSSIER,
        "GAHC010001042025",
        NOW_ONE,
        FetchLane.REQUEST,
        root_id,
        FetchStatus.PENDING,
    )
    assert row.result["request_ids"] == [out["request_id"]]
    # a provisional case is fetched by its printed number on its court
    with world.Session() as s:
        prov = make_case(s, cnr="", case_no="WP(C)/77/2025")
        prov.cnr, prov.is_provisional = None, True
        s.commit()
        pref = str(prov.id)
    assert _update(api, ds.login(api, "root"), pref).status_code == 202
    assert any(r.ref == "GAHC01|WP(C)/77/2025" and r.priority == NOW_ONE for r in _rows(world))


def test_update_case_runs_before_daily_load_and_a_bulk_request(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001052025")
        ref = str(case.id)
        queue.enqueue(s, FetchKind.CAUSELIST_DAY, "2025-01-04", 40, lane=FetchLane.LOAD)
        queue.enqueue(s, FetchKind.CAUSELIST_DAY, "2025-01-05", 20, lane=FetchLane.DAILY)
        root_id = world.user(s, "root").id
        queue.enqueue(
            s, FetchKind.CAUSELIST_DAY, "2025-01-06", NOW_BULK, lane=FetchLane.REQUEST, requested_by=root_id
        )
        s.commit()
    assert _update(api, ds.login(api, "root"), ref).status_code == 202
    with world.Session() as s:
        order = [queue.claim(s) for _ in range(4)]
        assert [(c.ref, c.priority) for c in order] == [
            ("GAHC010001052025", NOW_ONE),
            ("2025-01-06", NOW_BULK),
            ("2025-01-05", 20),
            ("2025-01-04", 40),
        ]
        s.rollback()


def test_update_case_spawns_every_missing_order_pdf_at_now_one(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001062025")
        orders = _orders(s, case, 5, not_available=1, failed=1)
        ds.stored_order(s, api.store, case, b"%PDF-1.4 stored", order_no="99", order_date=date(2025, 2, 1))
        ref, failed_id = str(case.id), orders[1].id
        root_id = world.user(s, "root").id
        s.commit()
    r = _update(api, ds.login(api, "root"), ref)
    assert r.status_code == 202
    pdfs = [x for x in _rows(world) if x.kind == FetchKind.ORDER_PDF]
    # the four without a PDF the court has not marked not available; the stored one never again
    assert sorted(p.ref for p in pdfs) == [
        f"GAHC010001062025|{n}|2025-01-{6 + n - 1:02d}" for n in (2, 3, 4, 5)
    ]
    assert {(p.priority, p.lane, p.requested_by) for p in pdfs} == {(NOW_ONE, FetchLane.REQUEST, root_id)}
    assert {tuple(p.result["request_ids"]) for p in pdfs} == {(r.json()["request_id"],)}
    with world.Session() as s:
        assert s.get(Order, failed_id).download_status == DownloadStatus.PENDING
        # the request itself raises no event (the PDFs raise theirs when they arrive)
        assert s.scalar(sa.select(sa.func.count()).select_from(Event)) == 0
    (audit,) = _audits(world, collect.CASE_UPDATE_ACTION)
    assert audit.after["orders_missing"] == 4 and len(audit.after["refs"]) == 5


def test_update_case_twice_returns_the_running_request_no_second_audit(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001072025")
        _orders(s, case, 2)
        ref = str(case.id)
        s.commit()
    h = ds.login(api, "root")
    first = _update(api, h, ref)
    rows_before = [(x.kind, x.ref, x.priority, x.status) for x in _rows(world)]
    second = _update(api, h, ref)
    assert first.status_code == 202 and second.status_code == 200
    assert second.json()["already_running"] is True
    assert second.json()["request_id"] == first.json()["request_id"]
    assert len(_audits(world, collect.CASE_UPDATE_ACTION)) == 1
    assert [(x.kind, x.ref, x.priority, x.status) for x in _rows(world)] == rows_before
    # once its items have finished, a new click is a new request
    with world.Session() as s:
        s.execute(sa.text("UPDATE fetch_queue SET status = 'done', finished_at = now()"))
        s.commit()
    third = _update(api, h, ref)
    assert third.status_code == 202 and third.json()["request_id"] != first.json()["request_id"]
    assert len(_audits(world, collect.CASE_UPDATE_ACTION)) == 2


def test_update_case_writes_audit_with_case_id(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001082025")
        _orders(s, case, 1)
        case_id, ref, fetched = case.id, str(case.id), case.last_full_refresh_at
        s.commit()
    r = _update(api, ds.login(api, "root"), ref)
    (audit,) = _audits(world, collect.CASE_UPDATE_ACTION)
    assert str(audit.id) == r.json()["request_id"]
    assert (audit.case_id, audit.entity_type, audit.entity_id) == (case_id, "cases", case_id)
    assert audit.after["kind"] == "update" and audit.after["priority"] == NOW_ONE and audit.after["tagged"]
    assert audit.after["refs"][0] == {"kind": "dossier", "ref": "GAHC010001082025"}
    assert audit.after["orders_missing"] == 1
    assert datetime.fromisoformat(audit.after["details_fetched_at"]) == fetched
    # shown in Data Collection's Requests as Updated From the Case Page, one case
    items = api.get("/admin/data-load/requests", headers=ds.login(api, "root")).json()["items"]
    assert items[0]["kind"] == "update" and items[0]["cases"] == 1 and items[0]["asked_by"] == "Root"
    detail = api.get(f"/admin/data-load/requests/{audit.id}", headers=ds.login(api, "root")).json()
    assert detail["total"] == 2 and detail["results"][0]["case"]["cnr"] == "GAHC010001082025"


# ------------------------------------------------------------------------------------------------ Fetch Order


def test_fetch_order_queues_one_order_and_resets_not_available(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001092025")
        na, other = _orders(s, case, 2, not_available=1)
        ref, na_id = str(case.id), na.id
        root_id = world.user(s, "root").id
        s.commit()
    h = ds.login(api, "root")
    r = api.post(f"/cases/{ref}/orders/{na_id}/fetch", headers=h)
    assert r.status_code == 202, r.text
    (row,) = _rows(world)
    assert (row.kind, row.ref, row.priority, row.lane, row.requested_by) == (
        FetchKind.ORDER_PDF,
        "GAHC010001092025|1|2025-01-06",
        NOW_ONE,
        FetchLane.REQUEST,
        root_id,
    )
    with world.Session() as s:
        assert s.get(Order, na_id).download_status == DownloadStatus.PENDING
    (audit,) = _audits(world, collect.ORDER_FETCH_ACTION)
    assert str(audit.id) == r.json()["request_id"] and audit.case_id is not None
    assert audit.after["order_id"] == str(na_id) and audit.after["order_no"] == "1"
    assert audit.after["order_date"] == "2025-01-06" and audit.after["status_before"] == "not_available"
    # a second click while it waits answers the same request
    again = api.post(f"/cases/{ref}/orders/{na_id}/fetch", headers=h)
    assert again.status_code == 200 and again.json() == {**r.json(), "already_running": True}
    assert len(_audits(world, collect.ORDER_FETCH_ACTION)) == 1
    # an order already queued by a running case update answers that update
    up = _update(api, h, ref).json()
    with world.Session() as s:
        other_id = s.scalar(sa.select(Order.id).where(Order.case_id == other.case_id, Order.order_no == "2"))
    third = api.post(f"/cases/{ref}/orders/{other_id}/fetch", headers=h)
    assert third.status_code == 200 and third.json()["request_id"] == up["request_id"]


def test_fetch_order_409_already_stored(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001102025")
        stored, _doc = ds.stored_order(s, api.store, case, b"%PDF-1.4 x")
        ref, order_id = str(case.id), stored.id
        s.commit()
    r = api.post(f"/cases/{ref}/orders/{order_id}/fetch", headers=ds.login(api, "root"))
    assert r.status_code == 409 and _err(r)["code"] == "already_stored"
    assert _rows(world) == [] and _audits(world, collect.ORDER_FETCH_ACTION) == []


def test_fetch_order_403_and_404(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001112025")
        rs.claim(s, world, case)
        (order,) = _orders(s, case, 1)
        other = _held(s, "GAHC010001122025")
        (foreign,) = _orders(s, other, 1)
        ref, order_id, foreign_id = str(case.id), order.id, foreign.id
        s.commit()
    assert (
        api.post(f"/cases/{ref}/orders/{order_id}/fetch", headers=ds.login(api, "edu_off1")).status_code
        == 403
    )
    h = ds.login(api, "root")
    r = api.post(f"/cases/{ref}/orders/{foreign_id}/fetch", headers=h)
    assert r.status_code == 404 and _err(r)["code"] == "not_found"
    assert api.post(f"/cases/{ref}/orders/{uuid.uuid4()}/fetch", headers=h).status_code == 404
    _grant(world, "health_off")
    assert (
        api.post(f"/cases/{ref}/orders/{order_id}/fetch", headers=ds.login(api, "health_off")).status_code
        == 404
    )
    assert _now_rows(world) == []


# ------------------------------------------------------------------------------------------------ the reads


def test_case_summary_court_data_counts(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001132025")
        rs.claim(s, world, case)
        _orders(s, case, 4, not_available=1, failed=1)
        ds.stored_order(s, api.store, case, b"%PDF-1.4 y", order_no="99", order_date=date(2025, 2, 1))
        ref = str(case.id)
        s.commit()
    # every reader of the case sees the notice's facts, holder of the function or not
    officer = api.get(f"/cases/{ref}", headers=ds.login(api, "edu_admin")).json()
    assert officer["court_data"] == {
        "orders_total": 5,
        "orders_missing": 3,
        "orders_not_available": 1,
        "update_running": None,
    }
    h = ds.login(api, "root")
    req = _update(api, h, ref).json()["request_id"]
    data = api.get(f"/cases/{ref}", headers=h).json()["court_data"]
    assert data["update_running"] == req and data["orders_missing"] == 3
    with world.Session() as s:
        s.execute(sa.text("UPDATE fetch_queue SET status = 'done', finished_at = now()"))
        s.commit()
    assert api.get(f"/cases/{ref}", headers=h).json()["court_data"]["update_running"] is None


def test_court_update_progress_states(api, world):
    with world.Session() as s:
        case = _held(s, "GAHC010001142025")
        _orders(s, case, 3, not_available=1)
        ref = str(case.id)
        s.commit()
    h = ds.login(api, "root")
    none = api.get(f"/cases/{ref}/court-update", headers=h).json()
    assert none["request_id"] is None and none["finished"] is True and none["steps"]["details"] is None
    assert none["steps"]["orders"] == {"stored": 0, "total": 3, "not_available": 1, "waiting": 0, "failed": 0}
    assert none["window"]["family"] == "hc" and none["window"]["limit_used_up"] is False
    req = _update(api, h, ref).json()["request_id"]
    st = api.get(f"/cases/{ref}/court-update", headers=h).json()
    assert st["request_id"] == req and st["kind"] == "case" and st["finished"] is False
    assert st["states"]["waiting"] == 3 and st["steps"]["details"] == "waiting"
    assert st["steps"]["orders"]["waiting"] == 2
    with world.Session() as s:
        s.execute(sa.text("UPDATE fetch_queue SET status = 'running' WHERE kind = 'dossier'"))
        s.commit()
    assert api.get(f"/cases/{ref}/court-update", headers=h).json()["steps"]["details"] == "fetching"
    with world.Session() as s:
        s.execute(
            sa.text("UPDATE fetch_queue SET status = 'done', finished_at = now() WHERE kind = 'dossier'")
        )
        s.execute(
            sa.text(
                "UPDATE fetch_queue SET status = 'failed', finished_at = now() WHERE kind = 'order_pdf' AND ref LIKE '%|2|%'"
            )
        )
        s.execute(
            sa.text(
                "UPDATE fetch_queue SET status = 'done', finished_at = now() WHERE kind = 'order_pdf' AND ref LIKE '%|3|%'"
            )
        )
        s.commit()
    done = api.get(f"/cases/{ref}/court-update", headers=h).json()
    assert done["finished"] is True and done["steps"]["details"] == "done"
    assert done["states"]["done"] == 2 and done["states"]["failed"] == 1
    assert done["steps"]["orders"]["failed"] == 1 and done["steps"]["orders"]["waiting"] == 0
    # a Fetch Order is read by its id; another case's request is not this case's
    with world.Session() as s:
        na_id = s.scalar(sa.select(Order.id).where(Order.download_status == DownloadStatus.NOT_AVAILABLE))
    fo = api.post(f"/cases/{ref}/orders/{na_id}/fetch", headers=h).json()["request_id"]
    one = api.get(f"/cases/{ref}/court-update", params={"request_id": fo}, headers=h).json()
    assert one["kind"] == "order" and one["steps"]["details"] is None and one["states"]["waiting"] == 1
    with world.Session() as s:
        other = str(_held(s, "GAHC010001152025").id)
        s.commit()
    r = api.get(f"/cases/{other}/court-update", params={"request_id": fo}, headers=h)
    assert r.status_code == 404 and _err(r)["code"] == "not_found"


def test_court_update_says_when_the_limit_is_used_up(api, world):
    """Decision 53: with the window's remaining count known and 0, the update is still queued (202) and says when it
    runs."""
    with world.Session() as s:
        case = _held(s, "GAHC010001162025")
        ref = str(case.id)
        s.add(
            NapixCallLog(
                api="hc-cnr-api/CNR",
                params_sha256="x" * 64,
                ok=True,
                rate_limit_remaining=0,
                called_at=datetime.now(UTC),
            )
        )
        s.commit()
    r = _update(api, ds.login(api, "root"), ref)
    assert r.status_code == 202
    out = r.json()
    assert out["window_remaining"] == 0 and out["limit_used_up"] is True and out["resumes_at"] is not None
    assert len(_rows(world)) == 1


# ------------------------------------------------------------------------------------------------ the calls


def test_update_calls_log_user_id_of_the_person(api, world, napix, tmp_path):
    from aslms.core.config import Settings
    from aslms.services.runner import QueueRunner
    from aslms.services.storage import LocalStore

    with world.Session() as s:
        case = _held(s, CNR)
        ref = str(case.id)
        person = world.user(s, "root").id
        s.commit()
    assert _update(api, ds.login(api, "root"), ref).status_code == 202
    _gw, client, hc = napix
    recorder = NapixRecorder()
    client.on_call = recorder.on_call
    settings = Settings(
        _env_file=None, storage_dir=str(tmp_path / "rstore"), causelist_dir=str(tmp_path / "lists")
    )

    async def go():
        async with client:
            runner = QueueRunner(
                world.Session,
                hc,
                settings=settings,
                store=LocalStore(settings.storage_dir),
                causelist_dir=tmp_path / "lists",
                recorder=recorder,
            )
            return await runner.run(max_items=4)

    rep = asyncio.run(go())
    assert rep.processed == 4, rep.items  # the dossier, then the three order PDFs it found
    with world.Session() as s:
        calls = s.execute(sa.select(NapixCallLog.api, NapixCallLog.user_id, NapixCallLog.lane)).all()
        pdfs = s.scalars(sa.select(FetchQueueItem).where(FetchQueueItem.kind == FetchKind.ORDER_PDF)).all()
    queued = [(a, u, lane) for a, u, lane in calls if a != "hc-bench-master-api/bench"]
    assert queued and {(u, lane) for _, u, lane in queued} == {(person, FetchLane.REQUEST)}
    assert {(p.priority, p.requested_by) for p in pdfs} == {(NOW_ONE, person)}
    st = api.get(f"/cases/{ref}/court-update", headers=ds.login(api, "root")).json()
    assert st["finished"] is True and st["steps"]["details"] == "done"
    assert st["steps"]["orders"]["total"] == 3
