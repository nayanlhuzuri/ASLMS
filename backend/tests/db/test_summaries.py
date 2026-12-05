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
from aslms.domain.documents import DocumentText
from aslms.domain.events import AuditLog
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, SourceFailure
from aslms.domain.summaries import AiRequest, CaseSummary
from aslms.services import ai_writer, model_gate, source_failures, summary_queue
from aslms.services import summaries as sm
from aslms.services import summary_sources as ss
from tests.db import research_support as rs
from tests.db import summary_support as su
from tests.db import workflow_support as w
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
    assert body["format"] == sm.CASE_SCHEMA and body["think"] is False
    assert (
        body["options"]["temperature"] == 0
        and body["options"]["num_ctx"] == conn.settings.assistant_ollama_num_ctx
    )
    assert body["options"]["num_predict"] == 700 and body["keep_alive"] == conn.keep_alive()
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


def test_writer_waits_for_court_work(world, judged):
    case_id, _ = judged
    cfg = su.settings()
    with world.Session() as s:
        assert ai_writer.pick(cfg, world.Session).case_id == case_id
        s.add(
            FetchQueueItem(kind=FetchKind.DOSSIER, ref=f"case:{case_id}", lane=FetchLane.REQUEST, priority=10)
        )
        s.commit()
    assert ai_writer.pick(cfg, world.Session) is None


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


def test_claimed_new_order_waits_for_text_then_no_text_after_wait(world, judged):
    case_id, _ = judged
    cfg = su.settings()
    with world.Session() as s:
        case = s.get(Case, case_id)
        o = rs.court_order(s, case, body=rs.PENSION_BODY, day=date(2025, 8, 1))
        s.execute(
            sa.update(DocumentText).where(DocumentText.document_id == o.document_id).values(full_text="   ")
        )
        s.execute(sa.text("UPDATE orders SET document_id = NULL WHERE id = :id"), {"id": o.id})
        s.commit()
        oid = o.id
    with world.Session() as s:
        assert model_gate.court_idle(s, case_id, wait_hours=24) is False
        s.execute(
            sa.text("UPDATE orders SET created_at = now() - interval '30 hours' WHERE id = :id"), {"id": oid}
        )
        s.commit()
    with world.Session() as s:
        assert model_gate.court_idle(s, case_id, wait_hours=24) is True
        srcs = ss.case_sources(s, case_id, 36_000)
    reasons = {o["order_id"]: o["left_out"] for o in srcs.sources["orders"]}
    assert reasons[str(oid)] == "no_text"
    assert su.write_one(world, su.connector(world, su.fake()), sm.Subject("case", case_id)) == "written"
    del cfg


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


def test_too_long_reply_refused(world, judged):
    case_id, _ = judged
    long = {
        **su.CASE_REPLY,
        "history": [("The court heard learned counsel for the parties " * 12) + "[S2]."] * 8,
    }
    conn = su.connector(world, su.fake(long))
    counters = ai_writer.Counters()
    assert su.write_one(world, conn, sm.Subject("case", case_id), counters=counters) == "failed"
    with world.Session() as s:
        assert s.scalar(sa.select(SourceFailure.error_family)) == "too_long"


def test_withheld_version_stored_with_response_unshown(world, judged):
    case_id, _ = judged
    bad = {**su.CASE_REPLY, "about": ['The court "quashed the termination order" on 01.01.1999 [S2].']}
    conn = su.connector(world, su.fake(bad))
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
    assert f.chats[0]["format"] == sm.ORDER_SCHEMA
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
