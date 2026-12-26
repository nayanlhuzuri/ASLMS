"""Storage tidy-up against the test database (design `storage-tidy-up`, Tests): one verbatim copy per dossier and status
answer through the runner and the API, no self-deadlock on the request path, a failed item keeping its answer and call
rows, the frozen answer table, the batched and audited tidy command with what it keeps, the order-event rule with the
alert it still raises, and the slim cause-list `raw` of new rows."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import itertools
import uuid
from datetime import date, timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from aslms.api.main import create_app
from aslms.core.clock import today_ist
from aslms.core.config import Settings
from aslms.domain.cases import Case, CaseAct, CaseHearing, CaseParty, CaseSnapshot, FirstSeenSource
from aslms.domain.causelists import CauselistEntry
from aslms.domain.courts import Court
from aslms.domain.documents import Order, OrderKind
from aslms.domain.events import AuditLog, Event
from aslms.domain.ops import FetchKind, FetchLane, JobRun, NapixCallLog, NapixResponse
from aslms.domain.reference import AlertKind, EventType
from aslms.integration.napix.client import NapixResult
from aslms.integration.napix.hc import API
from aslms.services import alerts, court_search, queue, storage_tidy
from aslms.services.cases import apply_dossier, get_or_create_case, snapshot_block
from aslms.services.load_policy import QueueOrigin
from aslms.services.napix_store import payload_sha256, store_response
from aslms.services.orders import enqueue_order_pdfs, fetch_order_pdf
from aslms.services.storage import LocalStore
from aslms.services.tracking import enqueue_status_batches
from tests.db import alerts_support as h
from tests.db.auth_support import bearer
from tests.db.conftest import SAMPLES, sample
from tests.db.test_matching import entry, load_list
from tests.db.test_tracking import run, runner_for
from tests.db.world import PW, USERS, make_case

CNR = "GAHC010129772026"  # the sample's own CNR
CNR2 = "GAHC010000012025"
CNR3 = "GAHC010000022025"
ORDER_PDF = (SAMPLES / "order_pending.pdf").read_bytes()


def dossier(cnr: str = CNR) -> dict:
    data = sample("cnr_pending.json")
    data["cino"] = cnr
    return data


def court(s):
    return s.scalar(sa.select(Court).where(Court.est_code == "GAHC01"))


def answer(api: str, data, cino: str = "x") -> NapixResult:
    return NapixResult(
        api=api, params_sha256=payload_sha256({"cino": cino}), ok=True, data=data, params={"cino": cino}
    )


def legacy_case(s, cnr: str, data: dict, *, store: bool = True) -> Case:
    """A case as it was before 0049: the snapshot holds the payload, `cases.raw` and `orders.raw` hold copies, and the
    answer is stored (unless `store` is false)."""
    case, _ = get_or_create_case(s, court(s), cnr=cnr, case_no=None, source=FirstSeenSource.SEARCH)
    apply_dossier(s, case, data)  # no ref: the snapshot keeps its payload
    if store:
        store_response(s, answer(API["cnr"], data, cnr))
    s.execute(
        sa.text("UPDATE cases SET raw = CAST(:d AS jsonb) WHERE id = :id"), {"d": _json(data), "id": case.id}
    )
    for block in ("interimorder", "finalorder"):
        v = data.get(block) or {}
        rows = v.values() if isinstance(v, dict) else v
        for row in rows:
            s.execute(
                sa.text("UPDATE orders SET raw = CAST(:r AS jsonb) WHERE case_id = :c AND order_no = :n"),
                {"r": _json(row), "c": case.id, "n": str(row["order_no"])},
            )
    s.flush()
    return case


def legacy_status(s, case: Case, block: dict, data: dict, *, store: bool = True) -> CaseSnapshot:
    snap = CaseSnapshot(
        case_id=case.id, source="current_status", payload_sha256=payload_sha256(block), payload=block
    )
    s.add(snap)
    if store:
        store_response(s, answer(API["current_status"], data, ",".join(b["cino"] for b in data.values())))
    s.flush()
    return snap


def _json(v) -> str:
    import json

    return json.dumps(v)


def blocks_of(s) -> dict[uuid.UUID, tuple[str, object, object]]:
    return {
        snap.id: (payload_sha256(snapshot_block(s, snap)), snap.fetched_at, snap.last_seen_at)
        for snap in s.scalars(sa.select(CaseSnapshot)).all()
    }


def sql_null_payloads(s) -> int:
    """Snapshots whose payload is SQL NULL (not the JSON value null, which would hide the answer from COALESCE)."""
    assert (
        s.execute(sa.text("SELECT count(*) FROM case_snapshots WHERE payload = 'null'::jsonb")).scalar() == 0
    )
    return int(s.execute(sa.text("SELECT count(*) FROM case_snapshots WHERE payload IS NULL")).scalar())


def count(s, model, *where) -> int:
    return int(s.scalar(sa.select(sa.func.count()).select_from(model).where(*where)))


# ------------------------------------------------------------------------------------------------ one copy


def test_dossier_fetch_keeps_one_verbatim_copy(clean_db, napix, tmp_path):
    gw, client, hc = napix
    Session = clean_db
    with Session() as s:
        queue.enqueue(s, FetchKind.DOSSIER, CNR, 40)
        twin = legacy_case(s, CNR2, dossier(CNR2), store=False)  # the old path, for the typed columns
        twin_id = twin.id
        s.commit()
    rep = run(client, runner_for(Session, client, hc, tmp_path), kinds=[FetchKind.DOSSIER])
    assert rep.done == 1 and rep.failed == 0, rep.items
    with Session() as s:
        (resp,) = s.scalars(sa.select(NapixResponse).where(NapixResponse.api == API["cnr"])).all()
        case = s.scalar(sa.select(Case).where(Case.cnr == CNR))
        (snap,) = s.scalars(sa.select(CaseSnapshot).where(CaseSnapshot.case_id == case.id)).all()
        assert snap.payload is None and snap.response_id == resp.id and snap.payload_key is None
        assert sql_null_payloads(s) == 1  # the twin's legacy snapshot keeps its payload
        block = snapshot_block(s, snap)
        assert payload_sha256(block) == snap.payload_sha256 and block == dossier(CNR)
        assert case.raw is None
        orders = s.scalars(sa.select(Order).where(Order.case_id == case.id).order_by(Order.order_date)).all()
        assert orders and all(o.raw is None for o in orders)
        # no NAPIX field lost: every typed column and child table as the old path fills them
        twin = s.get(Case, twin_id)
        twin_orders = s.scalars(
            sa.select(Order).where(Order.case_id == twin_id).order_by(Order.order_date)
        ).all()
        cols = (
            "order_no",
            "order_date",
            "kind",
            "order_details",
            "order_judge_name",
            "date_judgement_pronounced",
        )
        assert [tuple(getattr(o, c) for c in cols) for o in orders] == [
            tuple(getattr(o, c) for c in cols) for o in twin_orders
        ]
        for col in (
            "case_no_text",
            "status",
            "next_hearing_date",
            "petitioner_summary",
            "respondent_summary",
        ):
            assert getattr(case, col) == getattr(twin, col), col
        for model in (CaseParty, CaseAct, CaseHearing):
            assert count(s, model, model.case_id == case.id) == count(s, model, model.case_id == twin_id) > 0


def test_status_batch_snapshots_point_into_the_answer(clean_db, napix, tmp_path):
    gw, client, hc = napix
    Session = clean_db
    with Session() as s:
        for cnr in (CNR, CNR2):
            case, _ = get_or_create_case(s, court(s), cnr=cnr, case_no=None, source=FirstSeenSource.SEARCH)
            apply_dossier(s, case, dossier(cnr))
        assert enqueue_status_batches(s, date(2026, 10, 1)) == 1
        s.commit()
    rep = run(client, runner_for(Session, client, hc, tmp_path), kinds=[FetchKind.STATUS_BATCH])
    assert rep.done == 1 and rep.failed == 0, rep.items
    with Session() as s:
        (resp,) = s.scalars(sa.select(NapixResponse).where(NapixResponse.api == API["current_status"])).all()
        snaps = s.scalars(sa.select(CaseSnapshot).where(CaseSnapshot.source == "current_status")).all()
        assert len(snaps) == 2 and sql_null_payloads(s) == 2  # the two dossier snapshots keep theirs
        for snap in snaps:
            cnr = s.get(Case, snap.case_id).cnr
            assert snap.payload is None and snap.response_id == resp.id
            assert resp.payload[snap.payload_key]["cino"] == cnr
            block = snapshot_block(s, snap)
            assert block == resp.payload[snap.payload_key] and payload_sha256(block) == snap.payload_sha256
        assert {snap.payload_key for snap in snaps} == {"cases1", "cases2"}


@pytest.fixture()
def timed_api(world, napix, monkeypatch, migrated):
    """The app on a 10 s `statement_timeout`: a request session waiting on its own apart write would fail, not hang."""
    gw, client, hc = napix
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    eng = sa.create_engine(
        migrated, poolclass=sa.pool.NullPool, connect_args={"options": "-c statement_timeout=10000"}
    )
    settings = Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        aslms_access_token_minutes=5,
        redis_url=None,
    )
    app = create_app(settings, sessionmaker(bind=eng))
    app.state.napix_factory = lambda: (client, hc)
    try:
        with TestClient(app) as c:
            yield c
    finally:
        eng.dispose()


def test_request_path_references_an_answer_committed_apart(timed_api, world):
    headers = bearer(timed_api, USERS["edu_admin"][0], PW)
    r = timed_api.post("/cases/search-court", json={"kind": "cnr", "cnr": CNR}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "court"
    with world.Session() as s:
        case = s.scalar(sa.select(Case).where(Case.cnr == CNR))
        (snap,) = s.scalars(sa.select(CaseSnapshot).where(CaseSnapshot.case_id == case.id)).all()
        assert snap.payload is None and s.get(NapixResponse, snap.response_id) is not None
        assert sql_null_payloads(s) == 1
        assert count(s, NapixResponse, NapixResponse.api == API["cnr"]) == 1
        assert count(s, NapixCallLog, NapixCallLog.api == API["cnr"]) == 1


def test_failed_runner_item_keeps_its_answer_and_call_rows(clean_db, napix, tmp_path, monkeypatch):
    gw, client, hc = napix
    Session = clean_db

    def boom(*a, **kw):
        raise RuntimeError("after the answer was stored")

    monkeypatch.setattr(court_search, "enqueue_order_pdfs", boom)
    with Session() as s:
        queue.enqueue(s, FetchKind.DOSSIER, CNR, 40)
        s.commit()
    rep = run(client, runner_for(Session, client, hc, tmp_path), kinds=[FetchKind.DOSSIER])
    assert rep.failed == 1, rep.items
    with Session() as s:
        assert count(s, NapixResponse, NapixResponse.api == API["cnr"]) == 1
        assert count(s, NapixCallLog, NapixCallLog.api == API["cnr"]) == 1
        assert count(s, Case, Case.cnr == CNR) == 0 and count(s, CaseSnapshot) == 0  # the item rolled back


def test_snapshot_without_recorder_keeps_payload(clean_db):
    with clean_db() as s:
        case, _ = get_or_create_case(s, court(s), cnr=CNR, case_no=None, source=FirstSeenSource.SEARCH)
        apply_dossier(s, case, dossier())
        snap = s.scalar(sa.select(CaseSnapshot).where(CaseSnapshot.case_id == case.id))
        assert snap.payload == dossier() and snap.response_id is None and snap.payload_key is None
        assert snapshot_block(s, snap) == dossier()
        s.rollback()


def test_legacy_snapshot_heals_on_next_fetch(clean_db, napix, tmp_path):
    gw, client, hc = napix
    Session = clean_db
    with Session() as s:
        case = legacy_case(s, CNR, dossier(), store=False)
        case_id = case.id
        queue.enqueue(s, FetchKind.DOSSIER, CNR, 40)
        s.commit()
    rep = run(client, runner_for(Session, client, hc, tmp_path), kinds=[FetchKind.DOSSIER])
    assert rep.done == 1, rep.items
    with Session() as s:
        (snap,) = s.scalars(sa.select(CaseSnapshot).where(CaseSnapshot.case_id == case_id)).all()
        assert snap.payload is None and snap.response_id is not None and snap.payload_key is None
        assert sql_null_payloads(s) == 1  # healed to SQL NULL
        assert payload_sha256(snapshot_block(s, snap)) == snap.payload_sha256


def test_stored_answer_cannot_change(clean_db, engine):
    with clean_db() as s:
        rid = store_response(s, answer(API["cnr"], dossier(), CNR))
        s.commit()
    for sql in (
        "UPDATE napix_responses SET payload = '{}'::jsonb WHERE id = :id",
        "UPDATE napix_responses SET payload_sha256 = 'x' WHERE id = :id",
        "UPDATE napix_responses SET api = 'other' WHERE id = :id",
        "UPDATE napix_responses SET params = '{}'::jsonb WHERE id = :id",
        "UPDATE napix_responses SET fetched_at = now() WHERE id = :id",
    ):
        with engine.connect() as conn, pytest.raises(sa.exc.DBAPIError, match="append-only"):
            conn.execute(sa.text(sql), {"id": rid})
    with engine.begin() as conn:
        assert (
            conn.execute(
                sa.text("UPDATE napix_responses SET last_seen_at = now() WHERE id = :id"), {"id": rid}
            ).rowcount
            == 1
        )
        assert (
            conn.execute(
                sa.text("SELECT has_table_privilege('aslms_app', 'napix_responses', 'DELETE')")
            ).scalar()
            is False
        )
    # the recorder's upsert of the same answer still works and names the same row
    with clean_db() as s:
        assert store_response(s, answer(API["cnr"], dossier(), CNR)) == rid
        s.commit()


# ------------------------------------------------------------------------------------------------ the tidy command


def _legacy_world(Session) -> dict:
    """Three legacy cases (one with orders in array form), a status snapshot whose block is in a stored batch answer and
    one whose block is in none."""
    with Session() as s:
        a = legacy_case(s, CNR, dossier())
        b = legacy_case(s, CNR2, dossier(CNR2))
        data3 = dossier(CNR3)
        data3["interimorder"] = list(data3["interimorder"].values())  # the array form
        c = legacy_case(s, CNR3, data3)
        batch = {
            "cases1": {"cino": CNR, "date_next_list": "2026-10-20"},
            "cases2": {"cino": CNR2, "date_next_list": "2026-10-21"},
        }
        legacy_status(s, a, copy.deepcopy(batch["cases1"]), batch)
        # a block no stored answer holds (an older answer that was never kept): its snapshot keeps the payload
        legacy_status(s, b, {"cino": CNR2, "date_next_list": "2026-11-30"}, batch, store=False)
        s.commit()
        return {"a": a.id, "b": b.id, "c": c.id}


def test_tidy_dry_run_changes_nothing(clean_db):
    Session = clean_db
    _legacy_world(Session)
    with Session() as s:
        before = blocks_of(s)
        r = storage_tidy.report(s)
        s.rollback()
    assert r["snapshots"]["cnr"] == {"with_payload": 3, "matchable": 3, "kept": 0}
    assert r["snapshots"]["current_status"] == {"with_payload": 2, "matchable": 1, "kept": 1}
    assert r["cases_raw"] == {"values": 3, "verifiable": 3, "kept": 0}
    assert r["orders_raw"]["values"] == r["orders_raw"]["verifiable"] > 0
    assert set(r["table_bytes"]) == set(storage_tidy.TABLES)
    assert "Storage tidy-up" in storage_tidy.report_markdown(r)
    with Session() as s:
        assert blocks_of(s) == before
        assert count(s, CaseSnapshot, CaseSnapshot.payload.isnot(None)) == 5
        assert count(s, Case, Case.raw.isnot(None)) == 3
        assert count(s, JobRun, JobRun.job == storage_tidy.JOB) == 0
        assert count(s, AuditLog, AuditLog.action == storage_tidy.ACTION) == 0


def test_tidy_apply_is_batched_resumable_and_audited(clean_db):
    Session = clean_db
    ids = _legacy_world(Session)
    with Session() as s:
        before = blocks_of(s)
        orders_with_raw = count(s, Order, Order.raw.isnot(None))
    ticks = itertools.chain([0.0, 0.0], itertools.repeat(1000.0))
    first = storage_tidy.apply(Session, batch=2, max_seconds=10, monotonic=lambda: next(ticks))
    assert first["more"] is True and first["status"] == "partial"
    assert first["steps"]["snapshots"]["changed"] == 2 and "cases_raw" not in first["steps"]
    second = storage_tidy.apply(Session, batch=2)
    assert second["more"] is False and second["status"] == "succeeded"
    assert second["steps"]["snapshots"]["changed"] == 2  # the third CNR snapshot and the stored status block
    assert second["steps"]["snapshots"]["kept"] == 1
    assert second["steps"]["cases_raw"]["changed"] == 3
    assert second["steps"]["orders_raw"]["changed"] == orders_with_raw
    third = storage_tidy.apply(Session, batch=2)
    assert third["changed"] == 0 and third["status"] == "succeeded"
    with Session() as s:
        assert count(s, CaseSnapshot, CaseSnapshot.payload.isnot(None)) == 1  # status block without an answer
        assert count(s, Case, Case.raw.isnot(None)) == 0 and count(s, Order, Order.raw.isnot(None)) == 0
        assert blocks_of(s) == before
        audits = s.scalars(sa.select(AuditLog).where(AuditLog.action == storage_tidy.ACTION)).all()
        assert len(audits) == 2  # one per applying run that changed rows
        assert all(a.actor_user_id is None and a.actor_name == storage_tidy.ACTOR_NAME for a in audits)
        assert {"steps", "more", "table_bytes"} <= set(audits[0].after)
        runs = s.scalars(
            sa.select(JobRun).where(JobRun.job == storage_tidy.JOB).order_by(JobRun.started_at)
        ).all()
        assert [r.status.value for r in runs] == ["partial", "succeeded", "succeeded"]
        snap_c = s.scalar(sa.select(CaseSnapshot).where(CaseSnapshot.case_id == ids["c"]))
        assert snap_c.payload is None and snap_c.response_id is not None


def test_tidy_keeps_what_it_cannot_verify(clean_db):
    Session = clean_db
    with Session() as s:
        orphan = legacy_case(s, CNR, dossier(), store=False)  # its answer is not stored
        differs = legacy_case(s, CNR2, dossier(CNR2))
        s.execute(sa.text("""UPDATE cases SET raw = '{"x": 1}'::jsonb WHERE id = :id"""), {"id": differs.id})
        lone = Order(case_id=differs.id, order_no="99", order_date=date(2025, 1, 1), kind=OrderKind.INTERIM)
        s.add(lone)
        s.flush()
        s.execute(
            sa.text("""UPDATE orders SET raw = '{"order_no": 99}'::jsonb WHERE id = :id"""), {"id": lone.id}
        )
        data3 = dossier(CNR3)
        data3["interimorder"] = list(data3["interimorder"].values())
        arr = legacy_case(s, CNR3, data3)
        s.commit()
        ids = {"orphan": orphan.id, "differs": differs.id, "lone": lone.id, "arr": arr.id}
    out = storage_tidy.apply(Session)
    assert out["steps"]["snapshots"] == {"seen": 3, "changed": 2, "batches": 1, "kept": 1}
    with Session() as s:
        snap = s.scalar(sa.select(CaseSnapshot).where(CaseSnapshot.case_id == ids["orphan"]))
        assert snap.payload == dossier() and snap.response_id is None
        assert s.get(Case, ids["orphan"]).raw == dossier()  # no stored answer of the case: kept
        assert s.get(Case, ids["differs"]).raw == {"x": 1}
        assert s.get(Order, ids["lone"]).raw == {"order_no": 99}
        orphan_orders = s.scalars(sa.select(Order).where(Order.case_id == ids["orphan"])).all()
        assert orphan_orders and all(o.raw is not None for o in orphan_orders)
        others = s.scalars(
            sa.select(Order).where(Order.case_id == ids["differs"], Order.id != ids["lone"])
        ).all()
        assert others and all(o.raw is None for o in others)  # the object form
        arr_orders = s.scalars(sa.select(Order).where(Order.case_id == ids["arr"])).all()
        assert arr_orders and all(o.raw is None for o in arr_orders)  # the array form
        assert s.get(Case, ids["arr"]).raw is None


def test_case_history_intact_after_tidy(clean_db):
    Session = clean_db
    _legacy_world(Session)
    with Session() as s:
        before = blocks_of(s)
        order = [
            x.id
            for x in s.scalars(
                sa.select(CaseSnapshot).order_by(
                    CaseSnapshot.fetched_at, CaseSnapshot.last_seen_at, CaseSnapshot.id
                )
            )
        ]
    storage_tidy.apply(Session)
    with Session() as s:
        assert blocks_of(s) == before
        after = [
            x.id
            for x in s.scalars(
                sa.select(CaseSnapshot).order_by(
                    CaseSnapshot.fetched_at, CaseSnapshot.last_seen_at, CaseSnapshot.id
                )
            )
        ]
        assert after == order
        missing = s.execute(
            sa.text(
                "SELECT count(*) FROM case_snapshots s LEFT JOIN napix_responses r ON r.id = s.response_id "
                "WHERE s.payload IS NULL AND r.id IS NULL"
            )
        ).scalar()
        assert missing == 0


# ------------------------------------------------------------------------------------------------ order events


class _Court:
    async def show_order(self, cnr, order_no, order_date):
        return ORDER_PDF


def _events(s, case_id, kind) -> list[Event]:
    return list(s.scalars(sa.select(Event).where(Event.case_id == case_id, Event.type == kind)))


def test_order_events_live_and_request_only(clean_db, tmp_path):
    Session = clean_db
    store = LocalStore(tmp_path / "store")
    recent_day = today_ist() - timedelta(days=2)
    with Session() as s:
        case, _ = get_or_create_case(s, court(s), cnr=CNR, case_no=None, source=FirstSeenSource.SEARCH)
        apply_dossier(s, case, dossier())  # three orders of mid-2026: old
        old_orders = s.scalars(
            sa.select(Order).where(Order.case_id == case.id).order_by(Order.order_no)
        ).all()
        recent = Order(case_id=case.id, order_no="9", order_date=recent_day, kind=OrderKind.INTERIM)
        s.add(recent)
        s.flush()
        earlier = Event(
            case_id=case.id, type=EventType.ORDER_FOUND, payload={"cnr": CNR}, dedupe_key="test-earlier"
        )
        s.add(earlier)
        s.flush()
        earlier_id = earlier.id
        enqueue_order_pdfs(s, case)  # daily lane
        found = _events(s, case.id, EventType.ORDER_FOUND)
        assert {e.payload.get("order_no") for e in found} == {
            None,
            "9",
        }  # the earlier one and the recent order
        # an old order on the request lane raises both
        old = old_orders[0]
        s.execute(sa.text("DELETE FROM fetch_queue"))
        enqueue_order_pdfs(s, case, QueueOrigin(FetchLane.REQUEST), order_ids=[old.id])
        assert old.order_no in {e.payload.get("order_no") for e in _events(s, case.id, EventType.ORDER_FOUND)}
        # order PDFs: old on the daily lane → no `order_stored`; recent → one; old on the request lane → one
        older = old_orders[1]
        asyncio.run(fetch_order_pdf(s, _Court(), store, f"{CNR}|{older.order_no}|{older.order_date}"))
        assert _events(s, case.id, EventType.ORDER_STORED) == []
        asyncio.run(
            fetch_order_pdf(s, _Court(), store, f"{CNR}|9|{recent_day}", QueueOrigin(FetchLane.DAILY))
        )
        asyncio.run(
            fetch_order_pdf(
                s, _Court(), store, f"{CNR}|{old.order_no}|{old.order_date}", QueueOrigin(FetchLane.REQUEST)
            )
        )
        stored = {e.payload["order_no"] for e in _events(s, case.id, EventType.ORDER_STORED)}
        assert stored == {"9", old.order_no}
        # what existed before is untouched
        assert s.get(Event, earlier_id) is not None and s.get(Event, earlier_id).payload == {"cnr": CNR}
        s.rollback()


def test_new_order_alert_still_raised_for_a_recent_order(world, tmp_path):
    with world.Session() as s:
        case = make_case(s)
        h.claim(s, world, "edu_admin", case, officer_user_id=world.users["edu_off1"].id)
        day = today_ist() - timedelta(days=1)
        s.add(Order(case_id=case.id, order_no="1", order_date=day, kind=OrderKind.INTERIM))
        s.commit()
        asyncio.run(fetch_order_pdf(s, _Court(), LocalStore(tmp_path / "store"), f"{case.cnr}|1|{day}"))
        s.commit()
        alerts.scan_events(s, now=h.now_utc())
        s.commit()
        (a,) = h.alerts_of(s, case, AlertKind.NEW_ORDER)
        assert a.data["order_no"] == "1"


# ------------------------------------------------------------------------------------------------ cause-list raw


def test_new_causelist_entries_get_slim_raw(clean_db):
    Session = clean_db
    long_section = "ADMISSION " * 25  # 250 characters: the column keeps 200
    listed = [
        entry(1, CNR, "WP(C)/3600/2026"),
        dataclasses.replace(entry(2, None, "WP(C)/7/2026"), section=long_section),
    ]
    with Session() as s:
        load_list(s, listed)
        rows = s.scalars(sa.select(CauselistEntry).order_by(CauselistEntry.sr_no)).all()
        assert len(rows) == 2
        untyped = set(storage_tidy_untyped())
        assert set(rows[0].raw) == untyped
        assert set(rows[1].raw) == untyped | {"section"} and rows[1].raw["section"] == long_section
        assert rows[1].section == long_section[:200]
        s.commit()
        before = {r.id: dict(r.raw) for r in rows}
    # the same list read again: existing rows are not rewritten
    with Session() as s:
        load_list(s, listed)
        s.commit()
        rows = s.scalars(sa.select(CauselistEntry)).all()
        assert {r.id: r.raw for r in rows if r.id in before} == before


def storage_tidy_untyped():
    from aslms.services.causelists import UNTYPED_ENTRY_FIELDS

    return UNTYPED_ENTRY_FIELDS
