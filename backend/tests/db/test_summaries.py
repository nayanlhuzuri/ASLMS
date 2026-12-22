"""Case and order summaries against the database (design `similar-and-summaries`, "Tests", database; decisions 11 to
22). The chat model is `FakeOllama` answering scripted JSON parts through `httpx.MockTransport`; never a real model."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import date, timedelta

import pytest
import sqlalchemy as sa

from aslms.core.clock import today_ist
from aslms.domain.cases import Case, NextHearingBasis
from aslms.domain.documents import DocumentText, OrderKind
from aslms.domain.events import AuditLog
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, FetchStatus, SourceFailure
from aslms.domain.summaries import AiRequest, CaseSummary
from aslms.services import ai_writer, model_gate, source_failures, summary_queue
from aslms.services import summaries as sm
from aslms.services import summary_sources as ss
from tests.db import research_support as rs
from tests.db import summary_support as su
from tests.db import workflow_support as w
from tests.db.world import make_case
from tests.fakes.ollama import Delay, chat_reply
from tests.redis_stub import RedisStub


def _rows(world, case_id) -> list[CaseSummary]:
    with world.Session() as s:
        rows = s.scalars(
            sa.select(CaseSummary).where(CaseSummary.case_id == case_id).order_by(CaseSummary.version)
        ).all()
        for r in rows:
            s.expunge(r)
        return list(rows)


def _audit(world, action: str) -> list[AuditLog]:
    with world.Session() as s:
        rows = s.scalars(sa.select(AuditLog).where(AuditLog.action == action)).all()
        for r in rows:
            s.expunge(r)
        return list(rows)


def _case(world, case_id) -> Case:
    with world.Session() as s:
        c = s.get(Case, case_id)
        s.expunge(c)
        return c


@pytest.fixture()
def judged(world):
    with world.Session() as s:
        case, order = su.judged_case(s, world, case_no="WP(C)/601/2025")
        s.commit()
        return case.id, order.id


def test_summary_written_versioned_and_audited(world, judged):
    case_id, _order_id = judged
    f = su.fake()
    conn = su.connector(world, f)
    r1 = su.write(world, conn, sm.Subject("case", case_id))
    assert r1.status == "written" and r1.version == 1
    body = f.chats[0]
    assert body["format"] == sm.case_schema([c["label"] for c in _rows(world, case_id)[0].citations])
    assert body["think"] is False
    assert (
        body["options"]["temperature"] == 0
        and body["options"]["num_ctx"] == conn.settings.assistant_ollama_num_ctx
    )
    assert body["options"]["num_predict"] == 1500 and body["keep_alive"] == conn.keep_alive()
    sent = json.dumps(body)
    assert "Case Details (Court Record)" in sent and "retiral benefits" in sent
    with world.Session() as s:
        case = s.get(Case, case_id)
        rs.court_order(s, case, body=rs.PENSION_BODY.replace("60 (sixty)", "30 (thirty)"),
                       day=date(2025, 6, 1))  # fmt: skip
        rs.read_orders(s)
        s.commit()
    r2 = su.write(world, conn, sm.Subject("case", case_id))
    assert r2.status == "written" and r2.version == 2
    v1, v2 = _rows(world, case_id)
    assert v1.superseded_by_id == v2.id and v1.superseded_at is not None and v2.superseded_at is None
    assert str(v2.trigger.value) == "new_order" and str(v1.trigger.value) == "claimed"
    assert v2.sections and v2.text and "[S" in v2.text
    assert v2.sources["orders_total"] == 2 and v2.sources["orders_given"] == 2
    audits = _audit(world, "summary.written")
    assert len(audits) == 2
    for a in audits:
        assert a.actor_name == "ai-writer"
        dumped = json.dumps(a.after)
        assert "retiral" not in dumped and "text" not in a.after
        assert a.after["prompt_version"] == sm.SUMMARY_PROMPT_VERSION


def test_summary_skip_when_unchanged(world, judged):
    case_id, _ = judged
    f = su.fake()
    conn = su.connector(world, f)
    assert su.write(world, conn, sm.Subject("case", case_id)).status == "written"
    r = su.write(world, conn, sm.Subject("case", case_id))
    assert r.status == "skipped" and len(f.chats) == 1
    assert len(_rows(world, case_id)) == 1
    # a rewrite is never skipped
    r = su.write(world, conn, sm.Subject("case", case_id, trigger="rewrite"))
    assert r.status == "written" and r.version == 2


def test_supersede_once_trigger(world, judged):
    case_id, _ = judged
    conn = su.connector(world, su.fake())
    su.write(world, conn, sm.Subject("case", case_id))
    su.write(world, conn, sm.Subject("case", case_id, trigger="rewrite"))
    v1, v2 = _rows(world, case_id)
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("UPDATE case_summaries SET superseded_at = now() WHERE id = :id"), {"id": v1.id})
        s.flush()
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("UPDATE case_summaries SET text = 'changed' WHERE id = :id"), {"id": v2.id})
        s.flush()


def test_state_machine(world):
    f = su.fake()
    conn = su.connector(world, f)
    cfg = su.settings()
    with world.Session() as s:
        case, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/602/2025")
        s.commit()
        case_id = case.id
    with world.Session() as s:
        case = s.get(Case, case_id)
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "none"
        actor, user = world.actor(s, "edu_admin")
        out = sm.request(s, actor, user, cfg, case)
        s.commit()
        assert out["state"] == "writing" and out["request"]["state"] == "waiting"
    subj = summary_queue.next_subject(world.Session(), cfg)
    assert subj is not None and subj.request_id is not None
    assert su.write_one(world, conn, subj) == "written"
    with world.Session() as s:
        got = sm.body(s, cfg, sm.Subject("case", case_id))
        assert got["state"] == "current" and got["summary"]["version"] == 1 and got["request"] is None
        assert [p["heading"] for p in got["summary"]["parts"]][0] == "What the Case Is About"
        rs.court_order(s, s.get(Case, case_id), body=rs.PENSION_BODY, day=date(2025, 7, 1))
        s.commit()
    with (
        world.Session() as s
    ):  # a new order, before its reading: out of date at once (unclaimed: nothing waits)
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "out_of_date"
        actor, admin = world.actor(s, "edu_admin")
        from aslms.services import ownership as own

        own.claim(s, actor, admin, s.get(Case, case_id))
        s.commit()
    with world.Session() as s:
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "refreshing"
        paused = sm.body(s, su.settings(summaries_enabled=False), sm.Subject("case", case_id))
        assert paused["state"] == "paused" and paused["summary"]["version"] == 1


def test_request_limit_and_single_open_request(world):
    cfg = su.settings(summary_requests_per_hour=2)
    with world.Session() as s:
        cases = [su.judged_case(s, world, claimed=False, case_no=f"WP(C)/61{i}/2025")[0] for i in range(3)]
        s.commit()
        ids = [c.id for c in cases]
    with world.Session() as s:
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, s.get(Case, ids[0]))
        sm.request(s, actor, user, cfg, s.get(Case, ids[0]))  # the open request is returned
        _a2, other = world.actor(s, "health_admin")
        sm.request(s, _a2, other, cfg, s.get(Case, ids[0]))  # another person's: still one open request
        sm.request(s, actor, user, cfg, s.get(Case, ids[1]))
        with pytest.raises(sm.TooManyRequests) as exc:
            sm.request(s, actor, user, cfg, s.get(Case, ids[2]))
        assert exc.value.retry_after >= 1
        s.commit()
        assert s.scalar(sa.select(sa.func.count()).select_from(AiRequest)) == 2
    assert len(_audit(world, "summary.requested")) == 2
    with world.Session() as s, pytest.raises(sm.SummariesOff):
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, su.settings(summaries_enabled=False), s.get(Case, ids[2]))


def test_request_on_current_returns_version_without_queue(world, judged):
    case_id, _ = judged
    conn = su.connector(world, su.fake())
    su.write(world, conn, sm.Subject("case", case_id))
    with world.Session() as s:
        actor, user = world.actor(s, "edu_admin")
        out = sm.request(s, actor, user, su.settings(), s.get(Case, case_id))
        s.commit()
        assert out["state"] == "current" and out["summary"]["version"] == 1
        assert s.scalar(sa.select(sa.func.count()).select_from(AiRequest)) == 0


def test_queue_order_requests_first(world):
    cfg = su.settings()
    with world.Session() as s:
        later = w.claimed_case(s, world, case_no="WP(C)/620/2025")
        later.next_hearing_on = today_ist() + timedelta(days=20)
        later.next_hearing_basis = NextHearingBasis.COURT
        sooner = w.claimed_case(s, world, case_no="WP(C)/621/2025")
        sooner.next_hearing_on = today_ist() + timedelta(days=2)
        sooner.next_hearing_basis = NextHearingBasis.COURT
        asked, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/622/2025")
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, asked)
        su.clear_court_work(s)
        s.commit()
        ids = (asked.id, sooner.id, later.id)
    with world.Session() as s:
        got = summary_queue.next_subjects(s, cfg, limit=10)
    cases = [g.case_id for g in got if g.subject == "case"]
    assert cases[:3] == list(ids)
    assert got[0].request_id is not None


def test_writer_yields_when_question_asked(world, judged):
    case_id, _ = judged
    f = su.fake()
    f.replies.append(Delay(2.0, su.json_reply(su.CASE_REPLY)))
    conn = su.connector(world, f)
    r = RedisStub()
    counters = ai_writer.Counters()

    async def go():
        task = asyncio.ensure_future(
            ai_writer.write_one(
                su.settings(), world.Session, conn, sm.Subject("case", case_id), counters, redis=r, poll=0.05
            )  # fmt: skip
        )
        await asyncio.sleep(0.3)
        model_gate.take(r)
        return await task

    assert asyncio.run(go()) == "yielded"
    assert counters.yielded == 1 and counters.failed == 0
    assert _rows(world, case_id) == []
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(SourceFailure)) == 0


def _court_busy(s, case_id) -> None:
    """A running court request and a due daily item at priority 10: what held the writer before row 326."""
    s.add(
        FetchQueueItem(
            kind=FetchKind.DOSSIER,
            ref=f"case:{case_id}",
            lane=FetchLane.REQUEST,
            priority=10,
            status=FetchStatus.RUNNING,
        )
    )
    s.add(
        FetchQueueItem(
            kind=FetchKind.CAUSELIST_DAY, ref="causelist:2026-12-19", lane=FetchLane.DAILY, priority=10
        )
    )


def test_writer_runs_while_court_busy(world, judged):
    """Design summaries-no-court-wait, decision 1: the court work never holds the writer back."""
    case_id, _ = judged
    cfg = su.settings()
    with world.Session() as s:
        _court_busy(s, case_id)
        s.commit()
    assert ai_writer.pick(cfg, world.Session).case_id == case_id
    counters = ai_writer.Counters()
    out = asyncio.run(
        ai_writer.step(
            cfg, world.Session, su.connector(world, su.fake()), counters, redis=None, token="t", poll=0.05
        )
    )
    assert out == ("written", 0.0) and counters.written == 1 and counters.case_waiting == 0
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(FetchQueueItem)) == 2  # untouched


def test_loop_writes_beside_court_work_and_counts_case_waiting(world, judged, monkeypatch):
    """Verification 2 in the test database: the service's loop with court rows running writes one version with its
    sentences marked, and its `job_runs` rows carry `written` and `case_waiting`."""
    case_id, _ = judged
    cfg = su.settings(summary_order_background=False)
    with world.Session() as s:
        _court_busy(s, case_id)
        other = w.claimed_case(s, world, case_no="WP(C)/670/2025")
        rs.court_order(s, other, body=rs.PENSION_BODY, day=date(2025, 8, 1))  # text, no reading yet
        s.commit()
    monkeypatch.setattr(ai_writer, "RUN_EVERY_SECONDS", 0)
    ai_writer.run(
        cfg,
        world.Session,
        writer=su.connector(world, su.fake()),
        redis=None,
        max_steps=3,
        sleep=lambda _s: None,
    )
    with world.Session() as s:
        rows = [
            r for (r,) in s.execute(sa.text("SELECT counters FROM job_runs WHERE job = 'ai_writer'")).all()
        ]
    assert rows and all("case_waiting" in r for r in rows)
    assert sum(r["written"] for r in rows) == 1 and sum(r["case_waiting"] for r in rows) >= 2
    (row,) = _rows(world, case_id)
    assert row.outcome.value == "written" and all("[S" in i["text"] for p in row.sections for i in p["items"])


def test_write_now_ignores_court_queue(world, judged):
    """Decision 5: `aslms summaries write` is a request: no court gate, no per-case wait."""
    case_id, _ = judged
    cfg = su.settings()
    with world.Session() as s:
        _court_busy(s, case_id)
        rs.court_order(s, s.get(Case, case_id), body=rs.PENSION_BODY, day=date(2025, 8, 1))  # not read yet
        s.commit()
    conn = su.connector(world, su.fake())
    assert (
        asyncio.run(ai_writer.write_now(cfg, world.Session, conn, sm.Subject("case", case_id))) == "written"
    )
    (row,) = _rows(world, case_id)
    assert [o["left_out"] for o in row.sources["orders"]] == [None, "not_read_yet"]
    from pathlib import Path

    cli = Path(ai_writer.__file__).resolve().parents[1] / "cli" / "summaries.py"
    assert "court_busy" not in cli.read_text("utf-8")


def test_waiting_order_put_aside_not_spun(world, judged):
    """A judgment whose text was extracted again (stale reading) answers `waiting`: the request's `not_before` moves
    on and the writer passes over the subject, so the queue moves on and then sleeps instead of spinning."""
    case_id, order_id = judged
    cfg = su.settings()
    conn = su.connector(
        world, su.fake()
    )  # the case summary is written; the order summary never reaches the model
    with world.Session() as s:
        doc = s.scalar(sa.text("SELECT document_id FROM orders WHERE id = :id"), {"id": order_id})
        s.execute(
            sa.update(DocumentText)
            .where(DocumentText.document_id == doc)
            .values(full_text=DocumentText.full_text + " extracted again")
        )
        actor, user = world.actor(s, "edu_admin")
        out = sm.request(s, actor, user, cfg, s.get(Case, case_id), order_id)
        s.commit()
        assert out["request"]["state"] == "waiting"
    deferred: dict[str, float] = {}
    counters = ai_writer.Counters()

    def turn():
        return asyncio.run(
            ai_writer.step(
                cfg, world.Session, conn, counters, redis=None, token="t", poll=0.05, deferred=deferred
            )
        )

    assert turn() == ("waiting", 0.0)
    ref = f"order:{order_id}"
    with world.Session() as s:
        req = s.scalars(sa.select(AiRequest)).one()
        assert req.state.value == "waiting" and req.attempts == 0
        ahead = s.scalar(sa.text("SELECT not_before - now() FROM ai_requests WHERE id = :id"), {"id": req.id})
        assert ahead > timedelta(minutes=9)
        assert summary_queue.next_subjects(s, cfg, limit=5)[0].request_id is None  # no longer due
    assert ref in deferred and counters.waiting == 1
    what, _ = turn()  # the queue moves on: the case's own summary (claimed, none yet)
    assert what in ("written", "withheld")
    assert turn() == ("nothing", ai_writer.EMPTY_SLEEP)  # the order is put aside, not gathered again
    assert counters.waiting == 1
    deferred.clear()  # the in-memory pause over: the background subject answers waiting once and is put aside again
    assert turn() == ("waiting", 0.0)
    assert counters.waiting == 2
    assert deferred[ref] - time.monotonic() > ai_writer.WAITING_REQUEST_SECONDS
    assert turn() == ("nothing", ai_writer.EMPTY_SLEEP)
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(SourceFailure)) == 0
        assert s.scalar(sa.text("SELECT count(*) FROM case_summaries WHERE subject = 'order'")) == 0


def test_order_no_longer_summarised_leaves_queue_not_spun(world, judged):
    """Review of row 252 (blocking): an order summary that failed once, whose reading is then retired (as the
    text-gone check does), answers `not_summarised` once: its failure is resolved and the queue moves on instead of
    handing it back every turn; a rewrite never offers an order summary whose order no longer has a current
    judgment or final-order reading."""
    case_id, order_id = judged
    cfg = su.settings(summary_wait_hours=0)  # the order is fresh; its case is not held back for a reading
    ref = f"order:{order_id}"
    assert (
        su.write(
            world, su.connector(world, su.fake(su.ORDER_REPLY)), sm.Subject("order", case_id, order_id)
        ).status
        == "written"
    )
    with world.Session() as s:
        source_failures.record(s, sm.FAILURE_KIND, ref, "TimeoutError: slow", "timeout")
        s.execute(sa.text("UPDATE source_failures SET last_seen = now() - interval '2 days'"))
        s.execute(
            sa.text(
                "UPDATE order_sections SET replaced_at = now(), replace_reason = 'text_gone' "
                "WHERE order_id = :id AND replaced_at IS NULL"
            ),
            {"id": order_id},
        )
        actor, _ = world.actor(s, "edu_admin")
        sm.rewrite(s, actor, "all")
        s.commit()
    deferred: dict[str, float] = {}
    counters = ai_writer.Counters()
    conn = su.connector(world, su.fake())

    def turn():
        return asyncio.run(
            ai_writer.step(
                cfg, world.Session, conn, counters, redis=None, token="t", poll=0.05, deferred=deferred
            )
        )

    assert turn() == ("not_summarised", 0.0)
    assert ref not in deferred and counters.skipped == 1  # left out by the queue itself, not put aside
    with world.Session() as s:
        fail = s.scalar(sa.select(SourceFailure).where(SourceFailure.ref == ref))
        assert fail.resolved_at is not None
    with world.Session() as s:
        assert all(subj.ref != ref for subj in summary_queue.next_subjects(s, cfg, limit=50))
    what, _ = turn()  # the queue moves on: the case's own summary (claimed, none yet)
    assert what in ("written", "withheld")
    assert turn() == ("nothing", ai_writer.EMPTY_SLEEP)


def test_background_subject_waits_for_its_case_new_order(world, judged):
    """Decision 3: a background subject is passed over while its case's own new order is being read (left out by the
    queue's query since row 329, counted by `held_count`), picked once it is read, and written with `no_text` after
    `SUMMARY_WAIT_HOURS`."""
    case_id, _ = judged
    cfg = su.settings(summary_order_background=False)
    with world.Session() as s:
        rs.court_order(
            s, s.get(Case, case_id), body=rs.PENSION_BODY, day=date(2025, 8, 1)
        )  # text, no reading
        s.commit()
    with world.Session() as s:
        assert model_gate.case_waiting(s, case_id, wait_hours=24) is True
    counters = ai_writer.Counters()
    assert ai_writer.pick(cfg, world.Session, counters=counters) is None  # left out by the queue's query
    with world.Session() as s:
        assert summary_queue.next_subjects(s, cfg, limit=20) == []
        assert summary_queue.held_count(s, 24) == 1
    out = asyncio.run(
        ai_writer.step(cfg, world.Session, su.connector(world, su.fake()), counters, redis=None, token="t")
    )
    assert out == ("nothing", ai_writer.EMPTY_SLEEP)
    with world.Session() as s:
        rs.read_orders(s)
        s.commit()
    with world.Session() as s:
        assert model_gate.case_waiting(s, case_id, wait_hours=24) is False
    assert ai_writer.pick(cfg, world.Session).case_id == case_id
    # a later order with no document and no text: waited for at most SUMMARY_WAIT_HOURS, then left out as no_text
    with world.Session() as s:
        o = rs.court_order(s, s.get(Case, case_id), body=rs.PENSION_BODY, day=date(2025, 9, 1))
        s.execute(
            sa.update(DocumentText).where(DocumentText.document_id == o.document_id).values(full_text="   ")
        )
        s.execute(sa.text("UPDATE orders SET document_id = NULL WHERE id = :id"), {"id": o.id})
        s.commit()
        oid = o.id
    with world.Session() as s:
        assert model_gate.case_waiting(s, case_id, wait_hours=24) is True
        s.execute(
            sa.text("UPDATE orders SET created_at = now() - interval '30 hours' WHERE id = :id"), {"id": oid}
        )
        s.commit()
    with world.Session() as s:
        assert model_gate.case_waiting(s, case_id, wait_hours=24) is False
        srcs = ss.case_sources(s, case_id, 36_000, wait_hours=24)
    reasons = {o["order_id"]: o["left_out"] for o in srcs.sources["orders"]}
    assert reasons[str(oid)] == "no_text"
    subj = ai_writer.pick(cfg, world.Session)
    assert subj is not None and subj.case_id == case_id
    assert su.write_one(world, su.connector(world, su.fake()), subj) == "written"
    (row,) = _rows(world, case_id)
    assert {o["order_id"]: o["left_out"] for o in row.sources["orders"]}[str(oid)] == "no_text"


@pytest.mark.parametrize("claimed", [True, False])
def test_request_not_held_by_case_wait(world, claimed):
    """Decision 3: a person's request is written at once from the orders already read; the order still being read is
    listed as `not_read_yet`; once read, a claimed case shows Refreshing and the background writes it again, an
    unclaimed one shows Out of Date."""
    cfg = su.settings()
    with world.Session() as s:
        case, _ = su.judged_case(s, world, claimed=claimed, case_no=f"WP(C)/65{int(claimed)}/2025")
        new = rs.court_order(s, case, body=rs.PENSION_BODY, day=date(2025, 8, 1))  # text, no reading yet
        su.clear_court_work(s)
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, case)
        s.commit()
        case_id, new_id = case.id, new.id
    counters = ai_writer.Counters()
    subj = ai_writer.pick(cfg, world.Session, counters=counters)
    assert subj is not None and subj.request_id is not None and subj.case_id == case_id
    assert counters.case_waiting == 0
    assert su.write_one(world, su.connector(world, su.fake()), subj) == "written"
    (v1,) = _rows(world, case_id)
    assert {o["order_id"]: o["left_out"] for o in v1.sources["orders"]}[str(new_id)] == "not_read_yet"
    assert str(v1.trigger.value) == "requested"
    with world.Session() as s:
        out = sm.body(s, cfg, sm.Subject("case", case_id))
        assert [o["reason"] for o in out["summary"]["left_out"]] == ["not_read_yet"]
        rs.read_orders(s)
        s.commit()
    with world.Session() as s:
        state = sm.body(s, cfg, sm.Subject("case", case_id))["state"]
    if not claimed:
        assert state == "out_of_date"
        return
    assert state == "refreshing"
    subj = ai_writer.pick(cfg, world.Session)
    assert subj is not None and subj.request_id is None and subj.subject == "case" and subj.case_id == case_id
    assert su.write_one(world, su.connector(world, su.fake()), subj) == "written"
    v1, v2 = _rows(world, case_id)
    assert str(v2.trigger.value) == "new_order" and all(o["given"] for o in v2.sources["orders"])


PROMPT_NOW = sm.SUMMARY_PROMPT_VERSION
PROMPT_BEFORE = PROMPT_NOW - 1


def _write_v1(world, monkeypatch, conn, subj) -> sm.WriteResult:
    """A version written under the previous prompt version (3 since row 330, as on 21 Dec 2026)."""
    monkeypatch.setattr(sm, "SUMMARY_PROMPT_VERSION", PROMPT_BEFORE)
    try:
        return su.write(world, conn, subj)
    finally:
        monkeypatch.setattr(sm, "SUMMARY_PROMPT_VERSION", PROMPT_NOW)


# withheld by "more than half removed": since row 329 (open question 1 (b)) a summary's first sentence alone no longer
# withholds it
BAD_REPLY = su.BAD_CASE_REPLY


def test_withheld_v3_requeued_under_v4(world, judged, monkeypatch):
    """Decision 12 of row 326, with version 3 in place of 1 (row 330, design summaries-long-cases, decision 1; case
    017702's withheld summaries are rewritten this way): a withheld version under an older
    prompt version is out of date: Refreshing and offered for a claimed case (as a rewrite), Out of Date and a request
    accepted for an unclaimed one; withheld again under the current prompt, it stays withheld and nothing is
    queued."""
    case_id, _ = judged
    cfg = su.settings(summary_order_background=False)
    assert (
        _write_v1(
            world, monkeypatch, su.connector(world, su.fake(BAD_REPLY)), sm.Subject("case", case_id)
        ).status
        == "withheld"
    )
    (v1,) = _rows(world, case_id)
    assert v1.prompt_version == PROMPT_BEFORE
    with world.Session() as s:
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "refreshing"
        got = summary_queue.next_subjects(s, cfg, limit=10)
    assert [(g.case_id, g.trigger) for g in got if g.subject == "case"] == [(case_id, "rewrite")]
    out = asyncio.run(
        ai_writer.step(
            cfg,
            world.Session,
            su.connector(world, su.fake(BAD_REPLY)),
            ai_writer.Counters(),
            redis=None,
            token="t",
        )
    )
    assert out[0] == "withheld"
    _v1, v2 = _rows(world, case_id)
    assert v2.prompt_version == PROMPT_NOW and str(v2.trigger.value) == "rewrite"
    with world.Session() as s:
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "withheld"
        assert all(g.case_id != case_id for g in summary_queue.next_subjects(s, cfg, limit=10))
    # an unclaimed case: Out of Date, and a person's request is accepted and queued
    with world.Session() as s:
        other, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/660/2025")
        s.commit()
        other_id = other.id
    _write_v1(world, monkeypatch, su.connector(world, su.fake(BAD_REPLY)), sm.Subject("case", other_id))
    with world.Session() as s:
        assert sm.body(s, cfg, sm.Subject("case", other_id))["state"] == "out_of_date"
        assert all(g.case_id != other_id for g in summary_queue.next_subjects(s, cfg, limit=10))
        actor, user = world.actor(s, "edu_admin")
        out = sm.request(s, actor, user, cfg, s.get(Case, other_id))
        s.commit()
        assert out["state"] == "refreshing" and out["request"]["state"] == "waiting"
        assert s.scalar(sa.select(sa.func.count()).select_from(AiRequest)) == 1
    subj = summary_queue.next_subject(world.Session(), cfg)
    assert subj.request_id is not None and subj.case_id == other_id
    assert su.write_one(world, su.connector(world, su.fake()), subj) == "written"
    with world.Session() as s:
        assert sm.body(s, cfg, sm.Subject("case", other_id))["state"] == "current"
    assert str(_rows(world, other_id)[-1].trigger.value) == "requested"


def test_withheld_older_prompt_order_summary_offered(world, judged, monkeypatch):
    """Decision 12 for an order summary: the queue's order step offers a stale withheld version as a rewrite."""
    case_id, order_id = judged
    cfg = su.settings()
    bad = {**su.ORDER_REPLY, "decided": ['The court "quashed the termination order" on 01.01.1999 [S2].']}
    got = _write_v1(
        world, monkeypatch, su.connector(world, su.fake(bad)), sm.Subject("order", case_id, order_id)
    )
    assert got.status == "withheld"
    with world.Session() as s:
        offered = [g for g in summary_queue.next_subjects(s, cfg, limit=10) if g.subject == "order"]
    assert [(g.order_id, g.trigger) for g in offered] == [(order_id, "rewrite")]


def test_written_older_prompt_not_requeued(world, judged, monkeypatch):
    """Decision 12: a written version under an older prompt stays current and is not offered."""
    case_id, _ = judged
    cfg = su.settings(summary_order_background=False)
    assert (
        _write_v1(world, monkeypatch, su.connector(world, su.fake()), sm.Subject("case", case_id)).status
        == "written"
    )
    with world.Session() as s:
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "current"
        assert all(g.case_id != case_id for g in summary_queue.next_subjects(s, cfg, limit=10))
        assert summary_queue.due_counts(s)["claimed_current"] == 1


def test_due_counts_include_stale_withheld(world, monkeypatch):
    """Decision 12: `COUNTS_SQL` counts a stale withheld version as out of date, a current-prompt one as current."""
    with world.Session() as s:
        a, _ = su.judged_case(s, world, case_no="WP(C)/661/2025")
        b, _ = su.judged_case(s, world, case_no="WP(C)/662/2025")
        s.commit()
        a_id, b_id = a.id, b.id
    _write_v1(world, monkeypatch, su.connector(world, su.fake(BAD_REPLY)), sm.Subject("case", a_id))
    su.write(world, su.connector(world, su.fake(BAD_REPLY)), sm.Subject("case", b_id))
    with world.Session() as s:
        got = summary_queue.due_counts(s)
    assert got["claimed_out_of_date"] == 1 and got["claimed_current"] == 1 and got["claimed_none"] == 0


def test_summary_written_from_object_reply(world, judged):
    """Decisions 7, 8 and 10: the `format` is the request's schema, the marks are placed from each sentence's
    sources, the reply is kept verbatim and the version is prompt version 2."""
    case_id, _ = judged
    f = su.fake()
    assert su.write(world, su.connector(world, f), sm.Subject("case", case_id)).status == "written"
    (row,) = _rows(world, case_id)
    labels = [c["label"] for c in row.citations]
    assert f.chats[0]["format"] == sm.case_schema(labels)
    assert row.prompt_version == sm.SUMMARY_PROMPT_VERSION and row.outcome.value == "written"
    items = [i for p in row.sections for i in p["items"]]
    assert len(items) == 4
    for item in items:
        assert item["labels"] == ["S2"] and item["refs"] and item["text"].endswith("[S2].")
    assert "withheld[S2]." in row.text
    assert json.loads(row.response["message"]["content"]) == su.CASE_REPLY
    assert row.model_info["labels_dropped"] == 0 and row.checks["invalid_markers"] == 0


def test_summary_written_from_string_reply_fallback(world, judged):
    """Decision 8: a model that ignores `format` and writes plain strings with inline marks is still read."""
    case_id, _ = judged
    r = su.write(world, su.connector(world, su.fake(su.STRING_CASE_REPLY)), sm.Subject("case", case_id))
    assert r.status == "written"
    (row,) = _rows(world, case_id)
    assert all(i["labels"] == ["S2"] for p in row.sections for i in p["items"])


def test_writer_lock_one_at_a_time(world, judged):
    r = RedisStub()
    assert ai_writer.take_lock(r, "a") and not ai_writer.take_lock(r, "b") and ai_writer.take_lock(r, "a")
    ai_writer.release_lock(r, "b")
    assert not ai_writer.take_lock(r, "b")
    ai_writer.release_lock(r, "a")
    assert ai_writer.take_lock(r, "b")
    case_id, _ = judged
    out = asyncio.run(
        ai_writer.step(
            su.settings(),
            world.Session,
            su.connector(world, su.fake()),
            ai_writer.Counters(),
            redis=r,
            token="a",
        )  # fmt: skip
    )
    assert out[0] == "locked"
    del case_id


def test_request_left_running_by_a_stopped_writer_is_put_back(world):
    """Review finding (5 Dec 2026): a writer killed partway through a writing leaves its request `running`; the next
    process to take the lock fresh puts it back, so the request is written and never lost."""
    cfg = su.settings()
    with world.Session() as s:
        case, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/629/2025")
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, case)
        su.clear_court_work(s)
        s.execute(sa.text("UPDATE ai_requests SET state = 'running'"))  # the killed writer's mark
        s.commit()
        case_id = case.id
    assert summary_queue.next_subject(world.Session(), cfg) is None  # the stuck request is in no list
    r = RedisStub()
    r.set(ai_writer.LOCK_KEY, "dead-writer", ex=ai_writer.LOCK_SECONDS)  # its lock has not yet run out
    conn = su.connector(world, su.fake())
    out = asyncio.run(ai_writer.step(cfg, world.Session, conn, ai_writer.Counters(), redis=r, token="new"))
    assert out[0] == "locked"
    with world.Session() as s:
        assert s.scalar(sa.select(AiRequest.state)).value == "running"  # never put back under a live lock
    r.delete(ai_writer.LOCK_KEY)  # the dead writer's lock runs out
    out = asyncio.run(ai_writer.step(cfg, world.Session, conn, ai_writer.Counters(), redis=r, token="new"))
    assert out[0] == "written"
    with world.Session() as s:
        req = s.scalar(sa.select(AiRequest))
        assert req.state.value == "done" and req.attempts == 1 and req.last_error == "interrupted"
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "current"
    # a writing that kills its process every time ends failed after REQUEST_ATTEMPTS, never looping
    with world.Session() as s:
        other, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/628/2025")
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, other)
        s.commit()
        other_id = other.id
    for _ in range(sm.REQUEST_ATTEMPTS):
        with world.Session() as s:
            s.execute(sa.text("UPDATE ai_requests SET state = 'running' WHERE state = 'waiting'"))
            s.commit()
        assert ai_writer.recover_running(world.Session) == 1
    with world.Session() as s:
        req = s.scalar(sa.select(AiRequest).where(AiRequest.case_id == other_id))
        assert req.state.value == "failed" and req.attempts == 3 and req.done_at is not None
    # without Redis the service puts the rows back at its start
    with world.Session() as s:
        third, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/627/2025")
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, third)
        s.execute(sa.text("UPDATE ai_requests SET state = 'running' WHERE state = 'waiting'"))
        s.commit()
        third_id = third.id
    ai_writer.run(su.settings(summaries_enabled=False), world.Session, redis=None, max_steps=1)
    with world.Session() as s:
        req = s.scalar(sa.select(AiRequest).where(AiRequest.case_id == third_id))
        assert req.state.value == "waiting" and req.last_error == "interrupted"


def test_failure_recorded_and_retried(world):
    cfg = su.settings()
    with world.Session() as s:
        case, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/630/2025")
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, case)
        s.commit()
        case_id = case.id
    f = su.fake()
    f.replies.extend([chat_reply("not json"), chat_reply("still not json"), chat_reply("{}")])
    conn = su.connector(world, f)
    for n in range(3):
        with world.Session() as s:
            s.execute(sa.text("UPDATE ai_requests SET not_before = now()"))
            s.execute(sa.text("UPDATE source_failures SET last_seen = now() - interval '2 days'"))
            s.commit()
        subj = summary_queue.next_subject(world.Session(), cfg)
        assert subj is not None and subj.case_id == case_id
        assert su.write_one(world, conn, subj) == "failed", n
    with world.Session() as s:
        req = s.scalar(sa.select(AiRequest))
        assert req.state.value == "failed" and req.attempts == 3 and req.last_error == "invalid_reply"
        fail = s.scalar(sa.select(SourceFailure).where(SourceFailure.kind == "ai_summary"))
        assert fail.ref == f"case:{case_id}" and fail.attempts == 3 and fail.resolved_at is None
        got = sm.body(s, cfg, sm.Subject("case", case_id))
        assert got["request"]["state"] == "failed" and got["request"]["message"] == sm.FAILED_TEXT
        s.execute(sa.text("UPDATE source_failures SET last_seen = now() - interval '2 days'"))
        s.commit()
    subj = summary_queue.next_subject(world.Session(), cfg)  # the background retry carries on
    assert subj is not None and subj.request_id is None
    assert su.write_one(world, conn, subj) == "written"
    with world.Session() as s:
        assert (
            s.scalar(sa.select(SourceFailure.resolved_at).where(SourceFailure.kind == "ai_summary"))
            is not None
        )


def test_model_unready_not_a_failure(world, judged):
    case_id, _ = judged
    conn = su.connector(world, su.fake(reachable=False))
    counters = ai_writer.Counters()
    assert su.write_one(world, conn, sm.Subject("case", case_id), counters=counters) == "model_unready"
    assert counters.model_unready == 1 and counters.failed == 0
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(SourceFailure)) == 0


def _words(n: int) -> str:
    """A sentence of exactly `n` words with no checkable fact."""
    return "The " + " ".join(["matter"] * (n - 1)) + "."


def test_too_long_stored_as_withheld_version(world):
    """Design summaries-long-cases, decision 5: a reply over the ceiling with no history to leave out is a withheld
    version (`too_long`), not a failure; the request is done, the writer skips the subject and a person's request is
    answered at once."""
    cfg = su.settings(summary_order_background=False)
    with world.Session() as s:
        case, _ = su.judged_case(s, world, claimed=False, case_no="WP(C)/692/2025")
        s.commit()
        case_id = case.id
    with world.Session() as s:
        actor, user = world.actor(s, "edu_admin")
        assert sm.request(s, actor, user, cfg, s.get(Case, case_id))["request"]["state"] == "waiting"
        s.commit()
    long = {**su.CASE_REPLY, "about": [su.item(_words(400))]}
    conn = su.connector(world, su.fake(long))
    counters = ai_writer.Counters()
    subj = summary_queue.next_subject(world.Session(), cfg)
    assert subj is not None and subj.case_id == case_id and subj.request_id is not None
    assert su.write_one(world, conn, subj, counters=counters) == "withheld"
    assert counters.withheld == 1 and counters.failed == 0
    (row,) = _rows(world, case_id)
    assert row.outcome.value == "withheld" and row.text is None and row.sections == []
    assert row.checks["withheld"] == "too_long" and row.model_info["withheld"] == "too_long"
    assert row.checks["shortened"] == 0 and row.checks["words"] > 312 and row.response is not None
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(SourceFailure)) == 0
        assert {r.state.value for r in s.scalars(sa.select(AiRequest))} == {"done"}
        assert all(g.case_id != case_id for g in summary_queue.next_subjects(s, cfg, limit=10))
        actor, user = world.actor(s, "edu_admin")
        out = sm.request(s, actor, user, cfg, s.get(Case, case_id))
        s.commit()
        assert out["state"] == "withheld" and out["summary"]["withheld_text"] == sm.WITHHELD_TEXT
        assert out["summary"]["shortened"] == 0
        assert s.scalar(sa.select(sa.func.count()).select_from(AiRequest)) == 1
    audit = _audit(world, "summary.written")[-1]
    assert audit.after["outcome"] == "withheld" and audit.after["checks"]["withheld"] == "too_long"


def test_open_too_long_failure_resolved(world, judged):
    """Decision 5: an open `ai_summary` failure of family `too_long` (from before row 330) is resolved when the
    subject is stored."""
    case_id, _ = judged
    subj = sm.Subject("case", case_id)
    with world.Session() as s:
        source_failures.record(s, sm.FAILURE_KIND, subj.ref, "ValueError: more than 312 words", "too_long")
        s.commit()
    assert su.write(world, su.connector(world, su.fake()), subj).status == "written"
    with world.Session() as s:
        row = s.scalar(sa.select(SourceFailure).where(SourceFailure.ref == subj.ref))
        assert row.error_family == "too_long" and row.resolved_at is not None


PROCEDURAL_BODY = "1.      Heard learned counsel for the parties.\n2.      List after two weeks.\n"


def test_shortened_summary_written_and_shown(world):
    """Decisions 4 and 6: a reply over the ceiling whose history cites procedural orders is written with the oldest
    procedural item left out; the GET and the audit row carry `shortened`."""
    from aslms.api import schemas

    cfg = su.settings()
    with world.Session() as s:
        case = w.claimed_case(s, world, case_no="WP(C)/693/2025")
        for day in (date(2025, 1, 10), date(2025, 1, 24), date(2025, 2, 7), date(2025, 2, 21)):
            rs.court_order(s, case, body=PROCEDURAL_BODY, day=day)
        rs.court_order(s, case, body=rs.PENSION_BODY, heading="JUDGMENT", kind=OrderKind.JUDGMENT,
                       day=date(2025, 3, 12))  # fmt: skip
        rs.read_orders(s)
        su.clear_court_work(s)
        s.commit()
        case_id = case.id
    subj = sm.Subject("case", case_id)
    with world.Session() as s:
        got = sm.gather(s, cfg, subj, model=None)
        metas = got.sources.metas
    procedural = [m.label for m in metas if m.kind == "court_order" and m.procedural]
    final = [m.label for m in metas if m.kind == "court_order" and m.form == "judgment"]
    assert len(procedural) == 4 and len(final) == 1
    assert all(m.procedural is False for m in metas if m.form == "judgment")
    reply = {
        "about": [su.item(_words(30), "S1")],
        "history": [su.item(_words(60), label) for label in procedural] + [su.item(_words(30), final[0])],
        "position": [su.item(_words(30), final[0])],
        "directions": [],
    }
    assert su.write(world, su.connector(world, su.fake(reply)), subj).status == "written"
    (row,) = _rows(world, case_id)
    assert row.checks["shortened"] == 1 and row.checks["words"] == 270
    history = next(p for p in row.sections if p["key"] == "history")
    assert [i["labels"] for i in history["items"]] == [[x] for x in procedural[1:]] + [final]
    cited = {c["label"]: c["cited"] for c in row.citations}
    assert cited[procedural[0]] is False and cited[procedural[1]] is True
    with world.Session() as s:
        out = schemas.SummaryOut(**sm.body(s, cfg, subj)).model_dump()
    assert out["summary"]["shortened"] == 1 and out["summary"]["removed_note"] is None
    audit = _audit(world, "summary.written")[-1]
    assert audit.after["checks"]["shortened"] == 1 and audit.after["outcome"] == "written"


def test_withheld_version_stored_with_response_unshown(world, judged):
    case_id, _ = judged
    conn = su.connector(world, su.fake(su.BAD_CASE_REPLY))
    r = su.write(world, conn, sm.Subject("case", case_id))
    assert r.status == "withheld"
    (row,) = _rows(world, case_id)
    assert row.text is None and row.sections == [] and row.response is not None
    with world.Session() as s:
        got = sm.body(s, su.settings(), sm.Subject("case", case_id))
        assert got["state"] == "withheld" and got["summary"]["withheld_text"] == sm.WITHHELD_TEXT
        assert "response" not in got["summary"]


def test_summary_sources_never_include_filings_or_internal(world, judged):
    case_id, _ = judged
    with world.Session() as s:
        case = s.get(Case, case_id)
        w.note(s, world, "edu_off1", case, body="the wombat remark is internal")
        s.commit()
    f = su.fake()
    su.write(world, su.connector(world, f), sm.Subject("case", case_id))
    sent = f.sent_text()
    assert "wombat" not in sent
    assert "next hearing" not in sent.lower() and "Advocate" not in sent


def test_order_summary_only_judgment_or_final(world):
    cfg = su.settings()
    with world.Session() as s:
        case, judgment = su.judged_case(s, world, case_no="WP(C)/640/2025")
        interim = rs.court_order(s, case, body=rs.PENSION_BODY, day=date(2025, 9, 1))
        rs.read_orders(s)
        s.commit()
        ids = (case.id, judgment.id, interim.id)
    with world.Session() as s:
        with pytest.raises(sm.NotSummarised):
            sm.read(s, cfg, world.user(s, "edu_admin"), s.get(Case, ids[0]), ids[2])
        got = sm.read(s, cfg, world.user(s, "edu_admin"), s.get(Case, ids[0]), ids[1])
        assert (
            got["state"] == "writing" and got["label"] == sm.ORDER_LABEL
        )  # claimed: queued in the background
    f = su.fake(su.ORDER_REPLY)
    r = su.write(world, su.connector(world, f), sm.Subject("order", ids[0], ids[1]))
    assert r.status == "written"
    labels = [c["label"] for c in _rows(world, ids[0])[0].citations]
    assert f.chats[0]["format"] == sm.order_schema(labels) and labels == ["S1", "S2"]
    with world.Session() as s:
        got = sm.read(s, cfg, world.user(s, "edu_admin"), s.get(Case, ids[0]), ids[1])
        assert got["state"] == "current"
        assert [p["key"] for p in got["summary"]["parts"]] == ["decided", "reasons"]


def test_citation_text_changed_and_passage_pinpoint(world, judged):
    case_id, order_id = judged
    su.write(world, su.connector(world, su.fake()), sm.Subject("case", case_id))
    with world.Session() as s:
        user = world.user(s, "edu_admin")
        case = s.get(Case, case_id)
        got = sm.read(s, su.settings(), user, case)
        vid = got["summary"]["id"]
        court = [c for c in got["summary"]["citations"] if c["kind"] == "court_order"]
        assert court and not court[0]["text_changed"]
        label = court[0]["label"]
        p = sm.passage(s, user, case, None, vid, label, ref=0)
        assert p["page_text"] and p["highlights"]
        with pytest.raises(sm.VersionNotFound):
            sm.passage(s, user, case, None, vid, "S1")
        doc = s.scalar(sa.text("SELECT document_id FROM orders WHERE id = :id"), {"id": order_id})
        s.execute(
            sa.update(DocumentText)
            .where(DocumentText.document_id == doc)
            .values(full_text=DocumentText.full_text + " changed")
        )
        s.commit()
    with world.Session() as s:
        got = sm.read(s, su.settings(), world.user(s, "edu_admin"), s.get(Case, case_id))
        court = [c for c in got["summary"]["citations"] if c["kind"] == "court_order"]
        assert court[0]["text_changed"] is True


def test_preview_mode_off(world, judged):
    case_id, _ = judged
    cfg = su.settings(assistant_mode="preview")
    assert not sm.enabled(cfg)
    out = asyncio.run(ai_writer.step(cfg, world.Session, None, ai_writer.Counters(), redis=None, token="t"))
    assert out[0] == "off"
    with world.Session() as s:
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] == "paused"


def test_no_napix_no_fetch_queue(world, judged):
    case_id, _ = judged
    with world.Session() as s:
        before = s.scalar(sa.select(sa.func.count()).select_from(FetchQueueItem))
    su.write_one(world, su.connector(world, su.fake()), sm.Subject("case", case_id))
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(FetchQueueItem)) == before
        assert s.scalar(sa.text("SELECT count(*) FROM napix_call_log")) == 0


# ------------------------------------------------------------------------------------------------ row 329
# design summaries-no-court-wait-followups


def _held_order(s, case_id, day: date) -> None:
    """A new order of the case with its text and no reading yet: the case is held for `SUMMARY_WAIT_HOURS`."""
    rs.court_order(s, s.get(Case, case_id), body=rs.PENSION_BODY, day=day)


def test_pick_reaches_past_twenty_held_cases(world):
    """Decision 1: 25 held out-of-date cases, newest first, no longer fill the window: the writer reaches the unheld
    out-of-date case and the claimed case with no summary, and writes both."""
    cfg = su.settings()
    conn = su.connector(world, su.fake())
    with world.Session() as s:
        free, _ = su.judged_case(s, world, case_no="WP(C)/700/2025")
        s.commit()
        free_id = free.id
    assert su.write(world, conn, sm.Subject("case", free_id)).status == "written"
    with world.Session() as s:
        rs.court_order(s, s.get(Case, free_id), body=rs.PENSION_BODY, day=date(2025, 6, 1))
        rs.read_orders(s)  # read: out of date and not held
        s.commit()
    held: list = []
    for n in range(25):
        with world.Session() as s:
            case, _ = su.judged_case(s, world, case_no=f"WP(C)/{710 + n}/2025")
            s.commit()
            held.append(case.id)
        assert su.write(world, conn, sm.Subject("case", held[-1])).status == "written"
    with world.Session() as s:
        for n, case_id in enumerate(held):
            _held_order(s, case_id, date(2025, 9, 1) + timedelta(days=n))  # newer than the free case's order
        none = w.claimed_case(s, world, case_no="WP(C)/799/2025")
        su.clear_court_work(s)
        s.commit()
        none_id = none.id
    with world.Session() as s:
        assert summary_queue.held_count(s, 24) == 25
        got = summary_queue.next_subjects(s, cfg, limit=ai_writer.CANDIDATES)
    assert all(g.case_id not in held for g in got)
    assert [g.case_id for g in got[:2]] == [free_id, none_id]
    subj = ai_writer.pick(cfg, world.Session)
    assert subj is not None and subj.case_id == free_id
    ai_writer.run(cfg, world.Session, writer=conn, redis=None, max_steps=2, sleep=lambda _s: None)
    assert [r.version for r in _rows(world, free_id)] == [1, 2]
    assert str(_rows(world, free_id)[-1].trigger.value) == "new_order"
    assert len(_rows(world, none_id)) == 1
    assert all(len(_rows(world, c)) == 1 for c in held)


def test_failure_and_order_subjects_held_in_query(world, judged):
    """Decision 1: a failure ref `order:<id>` and a judgment whose case is held are not offered; once the new order
    is read, both are. A malformed failure ref is simply not matched."""
    case_id, order_id = judged
    cfg = su.settings()
    assert su.write(world, su.connector(world, su.fake()), sm.Subject("case", case_id)).status == "written"
    ref = f"order:{order_id}"
    with world.Session() as s:
        _held_order(s, case_id, date(2025, 8, 1))
        source_failures.record(s, sm.FAILURE_KIND, ref, "TimeoutError: slow", "timeout")
        source_failures.record(s, sm.FAILURE_KIND, "case:not-a-uuid", "bad", "timeout")
        s.execute(sa.text("UPDATE source_failures SET last_seen = now() - interval '2 days'"))
        s.commit()
    with world.Session() as s:
        got = summary_queue.next_subjects(s, cfg, limit=20)
        assert got == []
        assert s.execute(sa.text(summary_queue.FAILURES_SQL), {"n": 20, "wait_hours": 24}).all() == [
            ("case:not-a-uuid",)
        ]
    with world.Session() as s:
        rs.read_orders(s)
        s.commit()
    with world.Session() as s:
        got = summary_queue.next_subjects(s, cfg, limit=20)
    refs = [g.ref for g in got]
    assert ref in refs and f"case:{case_id}" in refs
    assert refs.index(ref) < refs.index(f"case:{case_id}")  # the failure step comes first


def test_job_row_case_waiting_is_held_gauge(world):
    """Decision 2: the 15-minute row's `case_waiting` is the number of claimed cases held now; `queue` is the due
    counts alone."""
    with world.Session() as s:
        for n in range(3):
            case = w.claimed_case(s, world, case_no=f"WP(C)/{680 + n}/2025")
            rs.court_order(s, case, body=rs.PENSION_BODY, day=date(2025, 8, 1))  # text, no reading
        unclaimed = make_case(s, case_no="WP(C)/689/2025")
        rs.court_order(s, unclaimed, body=rs.PENSION_BODY, day=date(2025, 8, 1))  # held, but not claimed
        s.commit()
        due = sum(summary_queue.due_counts(s).values())
    started = time.time()
    from datetime import UTC, datetime

    ai_writer._job_row(
        world.Session, datetime.fromtimestamp(started, UTC), ai_writer.Counters(), wait_hours=24
    )
    with world.Session() as s:
        (row,) = s.execute(sa.text("SELECT counters FROM job_runs WHERE job = 'ai_writer'")).all()
    assert row.counters["case_waiting"] == 3 and row.counters["queue"] == due


def test_job_row_written_when_a_count_fails(world, monkeypatch):
    """Row 329 review advisory 2: a count that fails inside the database rolls back only its savepoint, so the
    15-minute row is still written with -1 and the writer does not stop."""
    from datetime import UTC, datetime

    def failing(s, wait_hours):
        s.execute(sa.text("SELECT 1/0"))

    monkeypatch.setattr(summary_queue, "held_count", failing)
    ai_writer._job_row(world.Session, datetime.now(UTC), ai_writer.Counters(), wait_hours=24)
    with world.Session() as s:
        (row,) = s.execute(sa.text("SELECT counters FROM job_runs WHERE job = 'ai_writer'")).all()
    assert row.counters["case_waiting"] == -1 and row.counters["queue"] == -1


def test_not_read_yet_answered_no_text_after_wait(world):
    """Decision 3: a stored `not_read_yet` is answered `no_text` once the order is past the wait with no reading;
    the stored row is unchanged; with a reading instead it stays `not_read_yet` and the state moves on."""
    cfg = su.settings()
    with world.Session() as s:
        case, _ = su.judged_case(s, world, case_no="WP(C)/690/2025")
        new = rs.court_order(s, case, body=rs.PENSION_BODY, day=date(2025, 8, 1))  # text, no reading yet
        su.clear_court_work(s)
        actor, user = world.actor(s, "edu_admin")
        sm.request(s, actor, user, cfg, case)
        s.commit()
        case_id, new_id = case.id, new.id
    subj = ai_writer.pick(cfg, world.Session)
    assert subj is not None and subj.request_id is not None
    assert su.write_one(world, su.connector(world, su.fake()), subj) == "written"
    (v1,) = _rows(world, case_id)
    stored = json.dumps(v1.sources, sort_keys=True)

    def reasons(s) -> list[str]:
        return [o["reason"] for o in sm.body(s, cfg, sm.Subject("case", case_id))["summary"]["left_out"]]

    with world.Session() as s:
        assert reasons(s) == ["not_read_yet"]
        s.execute(
            sa.text("UPDATE orders SET created_at = now() - interval '30 hours' WHERE id = :id"),
            {"id": new_id},
        )
        s.commit()
    with world.Session() as s:
        assert reasons(s) == ["no_text"]
        _actor, user = world.actor(s, "edu_admin")
        got = sm.version(s, user, s.get(Case, case_id), None, v1.id, wait_hours=24)
        assert [o["reason"] for o in got["left_out"]] == ["no_text"]
        assert [o["reason"] for o in sm.version(s, user, s.get(Case, case_id), None, v1.id, wait_hours=48)[
            "left_out"]] == ["not_read_yet"]  # fmt: skip
    (again,) = _rows(world, case_id)
    assert json.dumps(again.sources, sort_keys=True) == stored  # never edited
    with world.Session() as s:
        rs.read_orders(s)
        s.commit()
    with world.Session() as s:
        assert reasons(s) == ["not_read_yet"]
        assert sm.body(s, cfg, sm.Subject("case", case_id))["state"] in ("refreshing", "out_of_date")


def test_cli_write_unchanged_sources_audited_rewrite(world, judged, monkeypatch):
    """Decision 6: `aslms summaries write` (`write_now`) on a withheld version of the previous prompt version with
    unchanged sources is stored and audited as `rewrite`."""
    case_id, _ = judged
    cfg = su.settings()
    old = _write_v1(world, monkeypatch, su.connector(world, su.fake(BAD_REPLY)), sm.Subject("case", case_id))
    assert old.status == "withheld"
    conn = su.connector(world, su.fake())
    assert (
        asyncio.run(ai_writer.write_now(cfg, world.Session, conn, sm.Subject("case", case_id))) == "written"
    )
    _v1, v2 = _rows(world, case_id)
    assert str(v2.trigger.value) == "rewrite" and v2.prompt_version == PROMPT_NOW
    audits = sorted(_audit(world, "summary.written"), key=lambda a: a.after["version"])
    assert audits[-1].after["trigger"] == "rewrite"


SCHOOL_BODY = rs.PENSION_BODY.replace(
    "retired as a teacher", "retired as a teacher of Dispur Higher Secondary School"
)


def test_summary_written_with_supplemented_source(world):
    """Decision 8: the first "about" sentence cites S1, the Case Details, for a school only the order (S2) holds: the
    version is written with S2 added, stored as `added` and counted; the GET's item has no `added`."""
    from aslms.api import schemas

    with world.Session() as s:
        case, _ = su.judged_case(s, world, case_no="WP(C)/691/2025", body=SCHOOL_BODY)
        s.commit()
        case_id = case.id
    reply = {
        **su.CASE_REPLY,
        "about": [su.item("The petitioner retired as a teacher of Dispur Higher Secondary School.", "S1")],
        "directions": [],
    }
    assert (
        su.write(world, su.connector(world, su.fake(reply)), sm.Subject("case", case_id)).status == "written"
    )
    (row,) = _rows(world, case_id)
    about = row.sections[0]
    assert about["key"] == "about"
    (first,) = about["items"]
    assert first["labels"] == ["S1", "S2"] and first["added"] == ["S2"]
    assert first["text"].endswith("School[S1][S2].")
    assert row.checks["supplemented"] == 1 and row.checks["sources_added"] == 1
    with world.Session() as s:
        out = schemas.SummaryOut(**sm.body(s, su.settings(), sm.Subject("case", case_id))).model_dump()
    item = out["summary"]["parts"][0]["items"][0]
    assert "added" not in item and item["labels"] == ["S1", "S2"]
    audit = _audit(world, "summary.written")[-1]
    assert audit.after["checks"]["supplemented"] == 1


def test_first_sentence_removed_alone_still_writes_case_summary(world, judged):
    """Row 329 open question 1 (b): a case summary whose only failing sentence is the first is written, with the note."""
    case_id, _ = judged
    reply = {k: list(v) for k, v in su.CASE_REPLY.items()}
    reply["about"] = [su.item('The court "quashed the termination order" on 01.01.1999.')]
    r = su.write(world, su.connector(world, su.fake(reply)), sm.Subject("case", case_id))
    assert r.status == "written"
    row = _rows(world, case_id)[-1]
    assert row.sections and (row.checks or {}).get("withheld") is None
    assert sum((row.checks or {}).get("removed", {}).values()) >= 1


def test_order_summary_without_decided_sentence_withheld(world, judged):
    """Row 329 (b): an order summary is still withheld when no 'decided' sentence is kept."""
    case_id, order_id = judged
    reply = {k: list(v) for k, v in su.ORDER_REPLY.items()}
    reply["decided"] = [su.item('The court "quashed the termination order" on 01.01.1999.')]
    r = su.write(
        world,
        su.connector(world, su.fake(reply), summary_wait_hours=0),
        sm.Subject("order", case_id, order_id),
    )
    assert r.status == "withheld"
