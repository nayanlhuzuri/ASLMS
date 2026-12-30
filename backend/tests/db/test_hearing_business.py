"""Design `show-business-new-hearings` (row 221, database): new hearings registered from the court's own record (a
moved `last_hearing_date`, a dossier hearing row) and nothing else; the 21:30 job queueing the due asks at 52 in the
daily lane, oldest hearing first and capped, with its `job_runs` row and no audit row; one ask filling the hearing and
writing one event, an empty answer following the ladder to `not_given`, a gateway fault leaving the check alone; the row
choice of `apply_show_business` and the adoption by a later full record; the District Court routing; the Hearings tab's
two fields and its unchanged visibility; the Assistant's Case Details and the research sheet; the schedule entry.
Every gateway is scripted; no test sets the master switch."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from aslms.api.main import create_app
from aslms.core.clock import today_ist
from aslms.core.config import Settings
from aslms.core.errors import NapixInputError, NapixNotFound, NapixUnavailable
from aslms.domain.cases import (
    Case,
    CaseHearing,
    HearingBusinessAnswer,
    HearingBusinessCheck,
    HearingBusinessFoundBy,
    HearingBusinessState,
    HearingSource,
)
from aslms.domain.courts import Court, CourtLevel
from aslms.domain.events import AuditLog, Event
from aslms.domain.ops import (
    FetchKind,
    FetchLane,
    FetchQueueItem,
    FetchStatus,
    JobRun,
    JobStatus,
    NapixCallLog,
    SourceFailure,
)
from aslms.domain.reference import EventType
from aslms.integration.napix.dc import NapixDistrictCourt
from aslms.services import answer_checks, hearing_business, queue, research_index, schedules
from aslms.services import assistant_ollama as ollama
from aslms.services import assistant_sources as src
from aslms.services import ownership as own
from aslms.services.cases import _sync_hearings, apply_dossier, apply_show_business
from aslms.services.napix_store import NapixRecorder
from aslms.services.runner import QueueRunner, RunReport
from tests.db import research_support as rs
from tests.db.auth_support import bearer
from tests.db.conftest import router, sample
from tests.db.test_case_entry import DC_CNR, _dc
from tests.db.world import PW, USERS, make_case

D = today_ist()
PENDING_DATE = date(
    2026, 7, 13
)  # the business date of show_business_pending.json and of cnr_pending's first hearing


def _cfg(start: date | None = D - timedelta(days=60), cap: int = 3000) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        redis_url=None,
        hearing_business_from=start,
        hearing_business_daily_max=cap,
    )


def _hearing(
    s,
    case: Case,
    day: date,
    *,
    source=HearingSource.DOSSIER,
    purpose="HEARING",
    text=None,
    short_order=None,
) -> CaseHearing:
    h = CaseHearing(
        case_id=case.id,
        business_date=day,
        purpose=purpose,
        source=source,
        business_text=text,
        short_order_text=short_order,
    )
    s.add(h)
    s.flush()
    return h


def _check(s, case: Case, day: date, *, next_ask: date | None = None) -> HearingBusinessCheck:
    c = HearingBusinessCheck(
        case_id=case.id,
        business_date=day,
        found_by=HearingBusinessFoundBy.COURT_STATUS,
        state=HearingBusinessState.WAITING,
        next_ask_on=next_ask or (day + timedelta(days=1)),
    )
    s.add(c)
    s.flush()
    return c


def _checks(s) -> dict[tuple[uuid.UUID, date], HearingBusinessCheck]:
    rows = s.scalars(sa.select(HearingBusinessCheck).execution_options(populate_existing=True)).all()
    return {(r.case_id, r.business_date): r for r in rows}


class FakeSource:
    """A scripted Show Business client: each call pops the next answer (a dict, or an exception to raise)."""

    def __init__(self, *answers: Any):
        self.answers = list(answers)
        self.calls: list[tuple[str, date]] = []
        self.last = None

    async def show_business(self, cnr: str, business_date: date) -> dict:
        self.calls.append((cnr, business_date))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def _ask(s, source, ref, **kw):
    return asyncio.run(hearing_business.ask(s, source, ref, **kw))


# ------------------------------------------------------------------------------------------------ registration


def test_register_from_status_and_history(world):
    with world.Session() as s:
        s.execute(sa.delete(HearingBusinessCheck))
        status = make_case(s)
        status.last_hearing_date = D - timedelta(days=1)
        history = make_case(s)
        _hearing(s, history, D - timedelta(days=2))
        both = make_case(s)
        both.last_hearing_date = D - timedelta(days=3)
        _hearing(s, both, D - timedelta(days=3))
        listed = make_case(s)  # a cause-list listing alone
        _hearing(s, listed, D - timedelta(days=1), source=HearingSource.CAUSELIST)
        manual = make_case(s)
        _hearing(s, manual, D - timedelta(days=1), source=HearingSource.MANUAL)
        no_cnr = make_case(s)
        no_cnr.cnr, no_cnr.is_provisional = None, True
        no_cnr.last_hearing_date = D - timedelta(days=1)
        old = make_case(s)
        old.last_hearing_date = D - timedelta(days=15)
        before_start = make_case(s)
        before_start.last_hearing_date = D - timedelta(days=11)
        held = make_case(s)
        held.last_hearing_date = D - timedelta(days=1)
        _hearing(s, held, D - timedelta(days=1), text="Disposed of")
        forum_court = Court(
            name="A Test Forum", court_level=CourtLevel.TRIBUNAL, ref_code="TSTFRM", napix_family=None
        )
        s.add(forum_court)
        s.flush()
        forum = make_case(s)
        forum.court_id = forum_court.id
        forum.last_hearing_date = D - timedelta(days=1)
        s.flush()

        out = hearing_business.register_new(s, D, D - timedelta(days=10))
        assert out == {"court_status": 2, "case_history": 1}
        checks = _checks(s)
        assert set(checks) == {
            (status.id, D - timedelta(days=1)),
            (history.id, D - timedelta(days=2)),
            (both.id, D - timedelta(days=3)),
        }
        assert checks[(both.id, D - timedelta(days=3))].found_by == HearingBusinessFoundBy.COURT_STATUS
        assert checks[(history.id, D - timedelta(days=2))].found_by == HearingBusinessFoundBy.CASE_HISTORY
        # found today: the first ask is today for a hearing of yesterday or before
        assert {c.next_ask_on for c in checks.values()} == {D}
        assert all(c.state == HearingBusinessState.WAITING and c.asks == 0 for c in checks.values())
        # a second run adds nothing
        assert hearing_business.register_new(s, D, D - timedelta(days=10)) == {
            "court_status": 0,
            "case_history": 0,
        }
        # a hearing today is first asked tomorrow
        today = make_case(s)
        today.last_hearing_date = D
        s.flush()
        hearing_business.register_new(s, D, D - timedelta(days=10))
        assert _checks(s)[(today.id, D)].next_ask_on == D + timedelta(days=1)
        # empty HEARING_BUSINESS_FROM: nothing registered or queued
        s.execute(sa.delete(HearingBusinessCheck))
        s.execute(sa.delete(FetchQueueItem))
        out = hearing_business.run_daily(s, _cfg(start=None), today=D)
        assert out["off"] is True and out["queued"] == 0 and out["registered_court_status"] == 0
        assert _checks(s) == {} and s.scalar(sa.select(sa.func.count()).select_from(FetchQueueItem)) == 0
        s.rollback()


def test_daily_job_queues_due_checks(world):
    with world.Session() as s:
        s.execute(sa.delete(FetchQueueItem))
        cases = []
        for days in (1, 3, 2):
            c = make_case(s)
            c.last_hearing_date = D - timedelta(days=days)
            cases.append(c)
        s.flush()
        audits = s.scalar(sa.select(sa.func.count()).select_from(AuditLog))
        # the dry run counts and writes nothing
        dry = schedules.run_hearing_business(s, _cfg(cap=2), today=D, dry_run=True)
        assert (
            dry["registered_court_status"] == 3
            and dry["due"] == 3
            and dry["queued"] == 0
            and dry["capped"] == 1
        )
        assert _checks(s) == {} and s.scalar(sa.select(sa.func.count()).select_from(FetchQueueItem)) == 0
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(JobRun).where(JobRun.job == "hearing-business"))
            == 0
        )

        out = schedules.run_hearing_business(s, _cfg(cap=2), today=D)
        assert out["registered_court_status"] == 3 and out["due"] == 3
        assert out["queued"] == 2 and out["capped"] == 1 and out["off"] is False
        rows = s.scalars(
            sa.select(FetchQueueItem).where(FetchQueueItem.kind == FetchKind.SHOW_BUSINESS)
        ).all()
        refs = {r.ref for r in rows}
        # oldest hearing first: the hearings of 3 and 2 days ago
        assert refs == {
            hearing_business.make_ref(cases[1].cnr, D - timedelta(days=3)),
            hearing_business.make_ref(cases[2].cnr, D - timedelta(days=2)),
        }
        assert all(r.priority == 52 and r.lane == FetchLane.DAILY and r.requested_by is None for r in rows)
        (run,) = s.scalars(sa.select(JobRun).where(JobRun.job == "hearing-business")).all()
        assert run.status == JobStatus.SUCCEEDED and run.counters["queued"] == 2
        assert s.scalar(sa.select(sa.func.count()).select_from(AuditLog)) == audits
        # the rest stay due: the next run queues the third; a finished row is revived as new at 52
        first = next(r for r in rows if r.ref.endswith((D - timedelta(days=3)).isoformat()))
        first.status, first.priority = FetchStatus.DONE, 80
        s.flush()
        again = hearing_business.run_daily(s, _cfg(cap=10), today=D)
        assert again["queued"] == 3 and again["capped"] == 0
        first = queue.get_state(s, FetchKind.SHOW_BUSINESS, first.ref)
        assert first.status == FetchStatus.PENDING and first.priority == 52
        # cap 0 queues nothing
        assert hearing_business.run_daily(s, _cfg(cap=0), today=D)["queued"] == 0
        s.rollback()


# ------------------------------------------------------------------------------------------------ one ask


def _show_business_gateway(gw, answers: dict[str, Any]):
    """The conftest router, with Show Business answered from `answers` by `<path>` (a dict or an HTTP status)."""
    base = router(gw)

    def handle(path, q, request):
        if path in answers:
            a = answers[path]
            return gw.encrypted_status(a) if isinstance(a, int) else gw.envelope(a)
        return base(path, q, request)

    gw.responses = [handle] * 1000


def test_ask_given_fills_hearing_and_event(world, napix):
    gw, client, hc = napix
    _show_business_gateway(gw, {"hc-show-business-api/showBusiness": sample("show_business_pending.json")})
    with world.Session() as s:
        case = make_case(s, cnr="GAHC010129772026")
        apply_dossier(s, case, sample("cnr_pending.json"))
        check = _check(s, case, PENDING_DATE)
        ref = hearing_business.make_ref(case.cnr, PENDING_DATE)
        recorder = NapixRecorder()
        client.on_call = recorder.on_call

        async def go():
            async with client:
                return await hearing_business.ask(s, hc, ref, recorder=recorder)

        result, skipped = asyncio.run(go())
        recorder.flush(s)
        assert skipped is False and result["answer"] == "given" and result["state"] == "given"
        (h,) = s.scalars(
            sa.select(CaseHearing).where(
                CaseHearing.case_id == case.id, CaseHearing.business_date == PENDING_DATE
            )
        ).all()
        assert h.source == HearingSource.DOSSIER and h.purpose == "MOTION"
        assert h.business_text == "issue notice returnable on 17.8.2026,"
        assert h.short_order_text == "1-Order Passed" and h.judge_designation == "JUDGE"
        assert h.case_number_text == "WP(C)/0003600/2026"
        s.refresh(check)
        assert check.state == HearingBusinessState.GIVEN and check.given_at is not None and check.asks == 1
        assert check.next_ask_on is None and check.response_id is not None
        assert check.last_answer == HearingBusinessAnswer.GIVEN
        (ev,) = s.scalars(
            sa.select(Event).where(
                Event.case_id == case.id, Event.type == EventType.HEARING_BUSINESS_RECORDED
            )
        ).all()
        assert ev.dedupe_key == f"hearing_business:{case.cnr}:{PENDING_DATE.isoformat()}"
        assert ev.payload["business"] == "issue notice returnable on 17.8.2026," and ev.payload["short_order"]
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(NapixCallLog)
                .where(NapixCallLog.api == "hc-show-business-api/showBusiness")
            )
            == 1
        )
        # a second ask makes no call
        calls = len(gw.seen)
        result, skipped = asyncio.run(go())
        assert skipped is True and result["reason"] == "already_given" and len(gw.seen) == calls
        s.rollback()


def test_ask_empty_follows_ladder_then_not_given(world):
    with world.Session() as s:
        case = make_case(s)
        heard = D - timedelta(days=1)
        _hearing(s, case, heard)
        check = _check(s, case, heard, next_ask=D)
        ref = hearing_business.make_ref(case.cnr, heard)
        empty = {"business_date": heard.isoformat(), "business": "", "short_order_det": None}
        other = {"business_date": (heard - timedelta(days=1)).isoformat(), "business": "Adjourned"}
        source = FakeSource(empty, NapixNotFound("628"), other, empty)
        steps = [
            (heard + timedelta(days=1), HearingBusinessAnswer.EMPTY, heard + timedelta(days=3)),
            (heard + timedelta(days=3), HearingBusinessAnswer.NOT_FOUND, heard + timedelta(days=7)),
            (heard + timedelta(days=7), HearingBusinessAnswer.DATE_MISMATCH, heard + timedelta(days=14)),
        ]
        for n, (day, answer, nxt) in enumerate(steps, start=1):
            result, skipped = _ask(s, source, ref, today=day)
            s.refresh(check)
            assert not skipped and check.asks == n and check.last_answer == answer
            assert check.state == HearingBusinessState.WAITING and check.next_ask_on == nxt
        _ask(s, source, ref, today=heard + timedelta(days=14))
        s.refresh(check)
        assert check.state == HearingBusinessState.NOT_GIVEN and check.next_ask_on is None and check.asks == 4
        assert check.response_id is None  # no recorder: nothing stored here
        # nothing written to the hearing, no event
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(CaseHearing)
                .where(CaseHearing.case_id == case.id, CaseHearing.business_text.is_not(None))
            )
            == 0
        )
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(Event)
                .where(Event.case_id == case.id, Event.type == EventType.HEARING_BUSINESS_RECORDED)
            )
            == 0
        )
        # an ended check makes no call
        result, skipped = _ask(s, FakeSource(), ref)
        assert skipped and result["reason"] == "ended"
        # the court refused the CNR or date: ended at once
        refused = make_case(s)
        rc = _check(s, refused, heard, next_ask=D)
        _ask(
            s, FakeSource(NapixInputError("bad cino")), hearing_business.make_ref(refused.cnr, heard), today=D
        )
        s.refresh(rc)
        assert (
            rc.state == HearingBusinessState.NOT_GIVEN
            and rc.last_answer == HearingBusinessAnswer.INPUT_REFUSED
        )
        s.rollback()


def test_gateway_fault_leaves_the_check_and_takes_the_failure_ladder(world):
    with world.Session() as s:
        s.execute(sa.delete(FetchQueueItem))
        case = make_case(s)
        heard = D - timedelta(days=1)
        _check(s, case, heard, next_ask=D)
        ref = hearing_business.make_ref(case.cnr, heard)
        queue.enqueue(s, FetchKind.SHOW_BUSINESS, ref, 52)
        item = queue.claim(s, [FetchKind.SHOW_BUSINESS])
        s.commit()
        item_id, case_id = item.id, case.id
    fake = FakeSource(NapixUnavailable("empty 200"))
    runner = QueueRunner(world.Session, fake, settings=_cfg(), dc=fake)
    report = RunReport()
    error = asyncio.run(runner._process(item_id, FetchKind.SHOW_BUSINESS, ref, report))
    assert isinstance(error, NapixUnavailable) and report.failed == 1 and fake.calls == [(case.cnr, heard)]
    with world.Session() as s:
        row = s.get(FetchQueueItem, item_id)
        assert row.status == FetchStatus.PENDING and row.not_before is not None and row.attempts == 1
        check = s.scalar(sa.select(HearingBusinessCheck).where(HearingBusinessCheck.case_id == case_id))
        assert check.state == HearingBusinessState.WAITING and check.asks == 0 and check.next_ask_on == D


# ------------------------------------------------------------------------------------------------ row choice


def test_apply_show_business_row_choice(world):
    with world.Session() as s:
        case = make_case(s)
        x, y, z = D - timedelta(days=9), D - timedelta(days=8), D - timedelta(days=7)
        # an earlier show_business row and a later dossier row of the same date: the dossier row is filled
        sb = _hearing(s, case, x, source=HearingSource.SHOW_BUSINESS, purpose="")
        dossier = _hearing(s, case, x, purpose="ORDERS")
        h = apply_show_business(s, case, {"business_date": x.isoformat(), "business": "Adjourned"})
        assert h.id == dossier.id and dossier.business_text == "Adjourned" and sb.business_text is None
        # a manual row (an officer's text) is never written: a court row is added beside it
        manual = _hearing(
            s, case, y, source=HearingSource.MANUAL, purpose="", text="Officer's note of the day"
        )
        h = apply_show_business(s, case, {"business_date": y.isoformat(), "business": "Heard"})
        assert h.id != manual.id and h.source == HearingSource.SHOW_BUSINESS and h.business_text == "Heard"
        s.refresh(manual)
        assert manual.business_text == "Officer's note of the day"
        # no row: a show_business row, adopted by a later full record (one row, source dossier, the text kept)
        h = apply_show_business(
            s, case, {"business_date": z.isoformat(), "business": "Notice issued", "short_order_det": "0"}
        )
        assert h.source == HearingSource.SHOW_BUSINESS and h.purpose == "" and h.short_order_text is None
        _sync_hearings(
            s,
            case,
            {
                "historyofcasehearing": {
                    "sr_no1": {"business_date": z.isoformat(), "purpose_of_listing": "MOTION"}
                }
            },
            {},
        )
        s.flush()
        rows = s.scalars(
            sa.select(CaseHearing).where(CaseHearing.case_id == case.id, CaseHearing.business_date == z)
        ).all()
        assert len(rows) == 1 and rows[0].id == h.id
        assert rows[0].source == HearingSource.DOSSIER and rows[0].purpose == "MOTION"
        assert rows[0].business_text == "Notice issued"
        s.rollback()


# ------------------------------------------------------------------------------------------------ family routing


def test_show_business_routes_by_family(world, napix):
    gw, client, hc = napix
    with world.Session() as s:
        s.execute(sa.delete(FetchQueueItem))
        court, _ct = _dc(s)
        dc_case = make_case(s, cnr=DC_CNR)
        dc_case.court_id = court.id
        hc_case = make_case(s, cnr="GAHC010000012026")
        heard = D - timedelta(days=1)
        for c in (dc_case, hc_case):
            _check(s, c, heard, next_ask=D)
        s.flush()
        dc_ref = hearing_business.make_ref(DC_CNR, heard)
        hc_ref = hearing_business.make_ref(hc_case.cnr, heard)
        for ref in (dc_ref, hc_ref):
            queue.enqueue(s, FetchKind.SHOW_BUSINESS, ref, 52)
        # the District Court row waits on the District Court window
        item = queue.claim(s, [FetchKind.SHOW_BUSINESS], exclude_dc=True)
        assert item.ref == hc_ref and queue.claim(s, [FetchKind.SHOW_BUSINESS], exclude_dc=True) is None
        answer = {"business_date": heard.isoformat(), "business": "Heard in part", "short_order_det": None}
        _show_business_gateway(
            gw, {"hc-show-business-api/showBusiness": answer, "dc-show-business-api/showBusiness": answer}
        )
        recorder = NapixRecorder()
        client.on_call = recorder.on_call
        runner = QueueRunner(
            world.Session, hc, settings=_cfg(), recorder=recorder, dc=NapixDistrictCourt(client, "18")
        )

        async def go():
            async with client:
                for ref in (dc_ref, hc_ref):
                    await runner.dispatch(s, FetchKind.SHOW_BUSINESS, ref)

        gw.seen.clear()
        asyncio.run(go())
        recorder.flush(s)
        assert [c["path"] for c in gw.seen] == [
            "dc-show-business-api/showBusiness",
            "hc-show-business-api/showBusiness",
        ]
        apis = sorted(
            s.scalars(sa.select(NapixCallLog.api).where(NapixCallLog.api.like("%show-business%"))).all()
        )
        assert apis == ["dc-show-business-api/showBusiness", "hc-show-business-api/showBusiness"]
        assert all(c.state == HearingBusinessState.GIVEN for c in _checks(s).values())
        s.rollback()


# ------------------------------------------------------------------------------------------------ Hearings tab


@pytest.fixture()
def api(world):
    settings = Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        aslms_access_token_minutes=5,
    )
    app = create_app(settings, world.Session)
    with TestClient(app) as client:
        yield client


def test_hearings_tab_business_state(api, world):
    with world.Session() as s:
        case = make_case(s, cnr="GAHC010129772026", case_no="WP(C)/3600/2026")
        apply_dossier(s, case, sample("cnr_pending.json"))
        actor, admin = world.actor(s, "edu_admin")
        own.claim(s, actor, admin, case)
        waiting = _check(s, case, date(2026, 8, 17), next_ask=date(2026, 8, 20))
        given = _check(s, case, PENDING_DATE)
        given.state, given.given_at, given.next_ask_on = HearingBusinessState.GIVEN, sa.func.now(), None
        s.flush()
        assert waiting.state == HearingBusinessState.WAITING
        s.commit()
        case_id = case.id
    headers = bearer(api, USERS["edu_admin"][0], PW)
    body = api.get(f"/cases/{case_id}/hearings?limit=50", headers=headers).json()
    by = {(i["business_date"], i["purpose"]): i for i in body["items"]}
    assert by[("2026-08-17", "ORDERS")]["business_state"] == "waiting"
    assert by[("2026-08-17", "ORDERS")]["business_next_ask_on"] == "2026-08-20"
    assert by[("2026-07-13", "MOTION")]["business_state"] == "given"
    assert by[("2026-07-13", "MOTION")]["business_next_ask_on"] is None
    assert by[("2026-09-23", "ORDERS")]["business_state"] is None
    assert by[("2026-09-23", "ORDERS")]["business_next_ask_on"] is None
    # the visibility rule is unchanged
    other = bearer(api, USERS["health_off"][0], PW)
    assert api.get(f"/cases/{case_id}/hearings", headers=other).status_code == 404


# ------------------------------------------------------------------------------------------------ Assistant and sheet


def test_assistant_case_details_hearing_business(world):
    with world.Session() as s:
        case = make_case(s, cnr="GAHC010129772026", case_no="WP(C)/3600/2026")
        apply_dossier(s, case, sample("cnr_pending.json"))
        apply_show_business(s, case, sample("show_business_pending.json"))
        (row,) = src.case_details(s, [case.id], hearings=5, listings=0)
        text = ollama.details_text(row, compact=False)
        assert "what happened: issue notice returnable on 17.8.2026,; order: 1-Order Passed" in text
        header = "[S1] Case Details (Court Record)\n"
        checked = answer_checks.check(
            "At the hearing of 13 Jul 2026 the court ordered to issue notice returnable on 17.8.2026 [S1].",
            {1: header + text},
        )
        assert checked.removed == [] and checked.withheld is None
        s.rollback()


def test_case_sheet_reads_business_text(world):
    with world.Session() as s:
        case = make_case(s, cnr="GAHC010129772026", case_no="WP(C)/3600/2026")
        apply_dossier(s, case, sample("cnr_pending.json"))
        other = make_case(s)
        _hearing(s, other, D - timedelta(days=5))
        before = research_index.sheet_inputs(s, [case.id, other.id])
        assert "Hearings:" not in before[case.id]
        apply_show_business(s, case, sample("show_business_pending.json"))
        after = research_index.sheet_inputs(s, [case.id, other.id])
        assert "Hearings: issue notice returnable on 17.8.2026,; 1-Order Passed" in after[case.id]
        assert after[other.id] == before[other.id]
        s.rollback()


def test_manual_hearing_text_never_in_sheet_or_case_details(world):
    """Review finding: a case entered by hand and then linked to its CNR keeps its `manual` hearing rows, whose
    `business_text` is the officer's Update After Hearing record (manual-case-entry, decision 45). Neither the
    State-wide case sheet nor Case Details reads it; the court's own rows still are."""
    with world.Session() as s:
        case = make_case(s, cnr="GAHC010129772026", case_no="WP(C)/3600/2026")
        typed = "Officer typed: counsel to file reply, department to send records"
        _hearing(s, case, D - timedelta(days=20), source=HearingSource.MANUAL, text=typed)
        sheet = research_index.sheet_inputs(s, [case.id])[case.id]
        assert typed not in sheet and "counsel to file reply" not in sheet
        (row,) = src.case_details(s, [case.id], hearings=5, listings=0)
        assert [h["business"] for h in row["hearings"]] == [None]
        assert typed not in ollama.details_text(row, compact=False)
        # the court's rows on the same case are still read
        _hearing(s, case, D - timedelta(days=3), source=HearingSource.SHOW_BUSINESS, text="issue notice")
        _hearing(s, case, D - timedelta(days=10), source=HearingSource.DOSSIER, text="list after two weeks")
        sheet = research_index.sheet_inputs(s, [case.id])[case.id]
        assert "issue notice" in sheet and "list after two weeks" in sheet and typed not in sheet
        (row,) = src.case_details(s, [case.id], hearings=5, listings=0)
        assert [h["business"] for h in row["hearings"]] == ["issue notice", "list after two weeks", None]
        # row 345, decision 8: a `manual` row's short order ("Pending", "Disposed: …") is the officer's record too
        disposed = make_case(s)
        _hearing(
            s, disposed, D - timedelta(days=2), source=HearingSource.MANUAL, short_order="Disposed: withdrawn"
        )
        assert "Disposed: withdrawn" not in research_index.sheet_inputs(s, [disposed.id])[disposed.id]
        (row,) = src.case_details(s, [disposed.id], hearings=5, listings=0)
        assert [(h["business"], h["short_order"]) for h in row["hearings"]] == [(None, None)]
        assert "withdrawn" not in ollama.details_text(row, compact=False)
        # with six court rows and one newer manual row, the sheet's hearing places hold the five newest court rows
        for n in range(1, 7):
            _hearing(s, disposed, D - timedelta(days=30 - n), text=f"court {n}")
        sheet = research_index.sheet_inputs(s, [disposed.id])[disposed.id]
        assert "Hearings: court 6 | court 5 | court 4 | court 3 | court 2" in sheet
        s.rollback()


# ------------------------------------------------------------------------------------------------ schedule


def test_schedule_view_hearing_business(world):
    with world.Session() as s:
        s.execute(sa.delete(HearingBusinessCheck))
        a, b = make_case(s), make_case(s)
        _check(s, a, D - timedelta(days=1), next_ask=D)
        done = _check(s, b, D - timedelta(days=2))
        done.state, done.given_at, done.next_ask_on, done.asks = (
            HearingBusinessState.GIVEN,
            sa.func.now(),
            None,
            1,
        )
        done.last_asked_at = sa.func.now()
        s.flush()
        view = schedules.schedule_view(s, _cfg())
        entry = next(e for e in view["entries"] if e["key"] == "hearing-business")
        assert entry["when"] == "21:30" and "what happened at each new hearing" in entry["what"]
        assert entry["facts"] == {"waiting": 1, "given_7d": 1, "not_given_7d": 0}
        s.rollback()


# ------------------------------------------------------------------------------------------------ row 345 advisories
# design show-business-new-hearings-advisories: the 14-day end, the out-of-scope skip, the status rule, the counts, the
# case lock between the two writers of a case's hearings, the adoption beside an officer's row, the sheet pass


def _forum_case(s, code: str = "TSTFRM") -> Case:
    """A case whose court has no NAPIX family (a forum)."""
    court = Court(
        name=f"A Test Forum {code}", court_level=CourtLevel.TRIBUNAL, ref_code=code, napix_family=None
    )
    s.add(court)
    s.flush()
    case = make_case(s)
    case.court_id = court.id
    s.flush()
    return case


def _merged_case(s) -> Case:
    into = make_case(s)
    case = make_case(s)
    case.merged_into_case_id = into.id
    s.flush()
    return case


def _failure(s, case: Case, day: date) -> SourceFailure:
    f = SourceFailure(
        kind="fetch_show_business", ref=hearing_business.make_ref(case.cnr, day), error="NapixUnavailable"
    )
    s.add(f)
    s.flush()
    return f


def test_ask_other_status_counts_as_empty(world):
    with world.Session() as s:
        s.execute(sa.delete(FetchQueueItem))
        case = make_case(s)
        heard = D - timedelta(days=1)
        _hearing(s, case, heard)
        check = _check(s, case, heard, next_ask=D)
        ref = hearing_business.make_ref(case.cnr, heard)
        result, skipped = _ask(s, FakeSource(NapixInputError("NAPIX 601", napix_status=601)), ref, today=D)
        s.refresh(check)
        assert not skipped and result["answer"] == "empty"
        assert check.asks == 1 and check.last_answer == HearingBusinessAnswer.EMPTY
        assert check.state == HearingBusinessState.WAITING and check.next_ask_on == heard + timedelta(days=3)
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(CaseHearing)
                .where(CaseHearing.case_id == case.id, CaseHearing.business_text.is_not(None))
            )
            == 0
        )
        # an input-refusal status, or ASLMS's own refusal before the call, ends the check at once
        for status in (605, None):
            other = make_case(s)
            oc = _check(s, other, heard, next_ask=D)
            exc = NapixInputError("refused", napix_status=status)
            _ask(s, FakeSource(exc), hearing_business.make_ref(other.cnr, heard), today=D)
            s.refresh(oc)
            assert oc.state == HearingBusinessState.NOT_GIVEN, status
            assert oc.last_answer == HearingBusinessAnswer.INPUT_REFUSED and oc.next_ask_on is None
        # through the runner, a 601 answer ends the queue row done, not skipped
        queued = make_case(s)
        _check(s, queued, heard, next_ask=D)
        qref = hearing_business.make_ref(queued.cnr, heard)
        queue.enqueue(s, FetchKind.SHOW_BUSINESS, qref, 52)
        item = queue.claim(s, [FetchKind.SHOW_BUSINESS])
        assert item.ref == qref
        s.commit()
        item_id, queued_id = item.id, queued.id
    fake = FakeSource(NapixInputError("NAPIX 601", napix_status=601))
    runner = QueueRunner(world.Session, fake, settings=_cfg(), dc=fake)
    report = RunReport()
    error = asyncio.run(runner._process(item_id, FetchKind.SHOW_BUSINESS, qref, report))
    assert error is None and len(fake.calls) == 1
    with world.Session() as s:
        assert s.get(FetchQueueItem, item_id).status == FetchStatus.DONE
        check = s.scalar(sa.select(HearingBusinessCheck).where(HearingBusinessCheck.case_id == queued_id))
        assert (
            check.state == HearingBusinessState.WAITING and check.last_answer == HearingBusinessAnswer.EMPTY
        )


def test_overdue_checks_end_not_given(world):
    with world.Session() as s:
        s.execute(sa.delete(FetchQueueItem))
        s.execute(sa.delete(HearingBusinessCheck))
        old, edge = D - timedelta(days=15), D - timedelta(days=14)
        faulted = make_case(s)  # only ever met gateway faults: never answered
        fc = _check(s, faulted, old, next_ask=old + timedelta(days=1))
        failure = _failure(s, faulted, old)
        kept = make_case(s)  # its day-14 ask is today
        kc = _check(s, kept, edge, next_ask=D)
        merged = _merged_case(s)
        mc = _check(s, merged, old, next_ask=old + timedelta(days=1))
        forum = _forum_case(s)
        tc = _check(s, forum, old, next_ask=old + timedelta(days=1))
        # the dry run counts and writes nothing
        dry = schedules.run_hearing_business(s, _cfg(), today=D, dry_run=True)
        assert dry["expired"] == 3 and dry["queued"] == 0
        assert all(c.state == HearingBusinessState.WAITING for c in _checks(s).values())
        s.refresh(failure)
        assert failure.resolved_at is None

        out = schedules.run_hearing_business(s, _cfg(), today=D)
        assert out["expired"] == 3 and out["queued"] == 1
        checks = _checks(s)
        for c in (fc, mc, tc):
            row = checks[(c.case_id, c.business_date)]
            assert row.state == HearingBusinessState.NOT_GIVEN and row.next_ask_on is None
            assert row.asks == 0 and row.last_answer is None and row.given_at is None
        assert checks[(kc.case_id, edge)].state == HearingBusinessState.WAITING
        refs = set(
            s.scalars(
                sa.select(FetchQueueItem.ref).where(FetchQueueItem.kind == FetchKind.SHOW_BUSINESS)
            ).all()
        )
        assert refs == {hearing_business.make_ref(kept.cnr, edge)}
        s.refresh(failure)
        assert failure.resolved_at is not None
        (run,) = s.scalars(sa.select(JobRun).where(JobRun.job == "hearing-business")).all()
        assert run.counters["expired"] == 3
        # a pending row of an ended check runs skipped `ended`, with no call
        fake = FakeSource()
        result, skipped = _ask(s, fake, hearing_business.make_ref(faulted.cnr, old))
        assert skipped and result["reason"] == "ended" and fake.calls == []
        # the expiry runs when the job is off, and when the cap is 0
        for cfg in (_cfg(start=None), _cfg(cap=0)):
            late = make_case(s)
            _check(s, late, old, next_ask=old + timedelta(days=1))
            got = hearing_business.run_daily(s, cfg, today=D)
            assert got["expired"] == 1 and got["queued"] == 0
            assert _checks(s)[(late.id, old)].state == HearingBusinessState.NOT_GIVEN
        s.rollback()


def test_ask_out_of_scope_case_makes_no_call(world):
    with world.Session() as s:
        heard = D - timedelta(days=1)
        for case in (_merged_case(s), _forum_case(s)):
            check = _check(s, case, heard, next_ask=D)
            fake = FakeSource()
            result, skipped = _ask(s, fake, hearing_business.make_ref(case.cnr, heard), today=D)
            assert skipped and result["reason"] == "out_of_scope" and fake.calls == []
            s.refresh(check)
            assert check.state == HearingBusinessState.WAITING and check.asks == 0 and check.next_ask_on == D
        s.rollback()


def test_counts_leave_out_dead_cases(world):
    with world.Session() as s:
        s.execute(sa.delete(HearingBusinessCheck))
        live = [make_case(s) for _ in range(3)]
        _check(s, live[0], D - timedelta(days=1), next_ask=D)
        given = _check(s, live[1], D - timedelta(days=2))
        given.state, given.given_at, given.next_ask_on, given.asks = (
            HearingBusinessState.GIVEN,
            sa.func.now(),
            None,
            1,
        )
        _check(s, live[2], D - timedelta(days=20))  # never answered, ended by the 14-day rule below
        merged, forum = _merged_case(s), _forum_case(s)
        for case in (merged, forum):
            _check(s, case, D - timedelta(days=1), next_ask=D)
            g = _check(s, case, D - timedelta(days=3))
            g.state, g.given_at, g.next_ask_on, g.asks = HearingBusinessState.GIVEN, sa.func.now(), None, 2
            _check(s, case, D - timedelta(days=25))
        s.flush()
        # the merged and forum cases' overdue checks end too; only the live one is counted
        assert hearing_business.expire_overdue(s, D) == 3
        c = hearing_business.counts(s)
        assert c == {
            "waiting": 1,
            "given_7d": 1,
            "not_given_7d": 1,
            "given_30d": 1,
            "not_given_30d": 1,
            "asks_per_check": 0.5,
        }
        s.rollback()


def test_show_business_write_waits_for_full_record(world):
    answer = {"business_date": PENDING_DATE.isoformat(), "business": "Heard in part", "short_order_det": None}
    with world.Session() as s0:
        x = make_case(s0, cnr="GAHC010129772026", case_no="WP(C)/3600/2026")
        _check(s0, x, PENDING_DATE, next_ask=D)
        z = D - timedelta(days=2)
        y = make_case(s0)
        _check(s0, y, z, next_ask=D)
        s0.commit()
        x_id, y_id, y_cnr = x.id, y.id, y.cnr
    x_ref = hearing_business.make_ref("GAHC010129772026", PENDING_DATE)
    y_ref = hearing_business.make_ref(y_cnr, z)

    def rows(s, case_id, day):
        return s.scalars(
            sa.select(CaseHearing)
            .where(CaseHearing.case_id == case_id, CaseHearing.business_date == day)
            .execution_options(populate_existing=True)
        ).all()

    # a full record of X not yet committed holds the case lock: the given write waits
    with world.Session() as full, world.Session() as asker:
        apply_dossier(full, full.get(Case, x_id), sample("cnr_pending.json"))
        asker.execute(sa.text("SET lock_timeout = '300ms'"))
        with pytest.raises(sa.exc.OperationalError):
            _ask(asker, FakeSource(answer), x_ref)
        asker.rollback()
        full.commit()
    with world.Session() as asker:
        result, _ = _ask(asker, FakeSource(answer), x_ref)
        assert result["state"] == "given"
        (h,) = rows(asker, x_id, PENDING_DATE)
        assert h.source == HearingSource.DOSSIER and h.business_text == "Heard in part"
        assert (
            asker.scalar(
                sa.select(sa.func.count())
                .select_from(CaseHearing)
                .where(CaseHearing.case_id == x_id, CaseHearing.source == HearingSource.SHOW_BUSINESS)
            )
            == 0
        )
        asker.commit()

    # the other way round: an ask's uncommitted show_business row holds the lock, the full record waits, then adopts it
    y_answer = {"business_date": z.isoformat(), "business": "Notice issued"}
    record = {
        "historyofcasehearing": {"sr_no1": {"business_date": z.isoformat(), "purpose_of_listing": "MOTION"}}
    }
    with world.Session() as asker, world.Session() as full:
        _ask(asker, FakeSource(y_answer), y_ref)
        (sb,) = rows(asker, y_id, z)
        assert sb.source == HearingSource.SHOW_BUSINESS
        full.execute(sa.text("SET lock_timeout = '300ms'"))
        with pytest.raises(sa.exc.OperationalError):
            _sync_hearings(full, full.get(Case, y_id), record, {})
        full.rollback()
        asker.commit()
    with world.Session() as full:
        _sync_hearings(full, full.get(Case, y_id), record, {})
        full.flush()
        (h,) = rows(full, y_id, z)
        assert (
            h.source == HearingSource.DOSSIER and h.purpose == "MOTION" and h.business_text == "Notice issued"
        )
        full.commit()


def test_sheet_rewritten_only_for_changed_case(world):
    heard = D - timedelta(days=2)
    with world.Session() as s:
        cases = [make_case(s, pet=f"PETITIONER {n}", res="THE STATE OF ASSAM") for n in "ABC"]
        for c in cases:
            _hearing(s, c, heard)
        a, b, c = cases
        _check(s, a, heard, next_ask=D)
        assert research_index.write_sheets(s, [x.id for x in cases], profile=rs.PROFILE)["sheets"] == 3
        s.commit()
        ids = {x.id: x for x in cases}
        a_id, b_id, c_id, a_cnr = a.id, b.id, c.id, a.cnr
    with world.Session() as s:
        before = {ch.case_id: ch.id for ch in rs.chunks(s, kind="case_sheet") if ch.case_id in ids}
        since = s.scalar(sa.select(sa.func.now()))
        answer = {"business_date": heard.isoformat(), "business": "Heard in part"}
        result, _ = _ask(s, FakeSource(answer), hearing_business.make_ref(a_cnr, heard))
        assert result["state"] == "given"
        c_case = s.get(Case, c_id)
        _hearing(
            s,
            c_case,
            D - timedelta(days=1),
            source=HearingSource.MANUAL,
            text="Officer: reply to be filed",
            short_order="Pending",
        )
        out = research_index.sync_sheets(s, profile=rs.PROFILE, since=since)
        assert out["sheets"] == 1 and out["sheet_candidates"] == 2
        now = {ch.case_id: ch for ch in rs.chunks(s, kind="case_sheet") if ch.case_id in ids}
        assert now[a_id].id != before[a_id] and "Hearings: Heard in part" in now[a_id].text
        assert now[b_id].id == before[b_id] and now[c_id].id == before[c_id]
        retired = [ch for ch in rs.chunks(s, current=False, kind="case_sheet") if ch.retired_at is not None]
        assert [(ch.case_id, str(ch.retire_reason)) for ch in retired if ch.case_id in ids] == [
            (a_id, "sheet_changed")
        ]
        s.commit()


# ------------------------------------------------------------------------------------------------ row 356


def _record(day: date, purpose: str, nxt: date, bench: str, list_type: str = "Daily List") -> dict:
    return {
        "historyofcasehearing": {
            "sr_no1": {
                "business_date": day.isoformat(),
                "purpose_of_listing": purpose,
                "hearing_date": nxt.isoformat(),
                "judge_name": bench,
                "causelist_type": list_type,
                "desgname": "JUDGE",
            }
        }
    }


def _officer_row(s, case: Case, day: date, purpose: str = "HEARING") -> CaseHearing:
    """An officer's Update After Hearing row: the next date, what happened and the outcome; never a bench or list."""
    m = _hearing(
        s,
        case,
        day,
        source=HearingSource.MANUAL,
        purpose=purpose,
        text="Officer's record",
        short_order="Pending",
    )
    m.hearing_date = D + timedelta(days=10)
    s.flush()
    return m


def _columns(h: CaseHearing) -> dict[str, Any]:
    return {c.key: getattr(h, c.key) for c in sa.inspect(CaseHearing).column_attrs}


def _rows_of(s, case: Case, day: date) -> list[CaseHearing]:
    return s.scalars(
        sa.select(CaseHearing)
        .where(CaseHearing.case_id == case.id, CaseHearing.business_date == day)
        .order_by(CaseHearing.source)
        .execution_options(populate_existing=True)
    ).all()


def test_full_record_leaves_manual_row_as_written(world):
    """Row 347 (design show-business-row-fixes, decision 1): the court's hearing is its own dossier row beside the
    officer's row of the same (date, purpose); the officer's row, its updated_at included, is never written."""
    with world.Session() as s:
        case = make_case(s)
        h = D - timedelta(days=4)
        manual = _officer_row(s, case, h)
        s.commit()
        before = _columns(manual)
        nxt = D + timedelta(days=20)
        counts: dict[str, int] = {}
        _sync_hearings(s, case, _record(h, "HEARING", nxt, "HON'BLE THE CHIEF JUSTICE"), counts)
        s.commit()
        assert counts == {"case_hearings": 1}
        rows = _rows_of(s, case, h)
        assert len(rows) == 2
        (court,) = [r for r in rows if r.source == HearingSource.DOSSIER]
        assert court.purpose == "HEARING" and court.hearing_date == nxt
        assert court.bench_text == "HON'BLE THE CHIEF JUSTICE" and court.causelist_type == "Daily List"
        assert court.judge_designation == "JUDGE" and court.business_text is None
        s.refresh(manual)
        assert _columns(manual) == before
        s.execute(sa.delete(CaseHearing).where(CaseHearing.case_id == case.id))
        s.commit()


def test_full_record_twice_updates_adopted_row(world):
    """Row 349 (decision 4): the Show Business row beside an officer's row is adopted with the record's purpose, and
    the next full record (a follow-up) writes onto it by the court's own key; the officer's row stays as written."""
    with world.Session() as s:
        case = make_case(s)
        h = D - timedelta(days=4)
        manual = _officer_row(s, case, h)
        sb = _hearing(s, case, h, source=HearingSource.SHOW_BUSINESS, purpose="", text="Heard")
        s.commit()
        before = _columns(manual)
        first, later = D + timedelta(days=20), D + timedelta(days=27)
        counts: dict[str, int] = {}
        _sync_hearings(s, case, _record(h, "HEARING", first, "HON'BLE THE CHIEF JUSTICE"), counts)
        s.commit()
        s.refresh(sb)
        assert counts == {}
        assert sb.source == HearingSource.DOSSIER and sb.purpose == "HEARING" and sb.business_text == "Heard"
        assert sb.hearing_date == first and sb.bench_text == "HON'BLE THE CHIEF JUSTICE"
        # the follow-up brings a later hearing date and another bench
        counts = {}
        _sync_hearings(
            s,
            case,
            _record(h, "HEARING", later, "HON'BLE MR JUSTICE A", list_type="Supplementary List"),
            counts,
        )
        s.commit()
        s.refresh(sb)
        assert counts == {}
        assert sb.source == HearingSource.DOSSIER and sb.purpose == "HEARING" and sb.business_text == "Heard"
        assert sb.hearing_date == later and sb.bench_text == "HON'BLE MR JUSTICE A"
        assert sb.causelist_type == "Supplementary List"
        s.refresh(manual)
        assert _columns(manual) == before
        assert {r.id for r in _rows_of(s, case, h)} == {manual.id, sb.id}
        s.execute(sa.delete(CaseHearing).where(CaseHearing.case_id == case.id))
        s.commit()


def test_full_record_twice_without_show_business(world):
    with world.Session() as s:
        case = make_case(s)
        h = D - timedelta(days=4)
        manual = _officer_row(s, case, h, purpose="ORDERS")
        s.commit()
        before = _columns(manual)
        first, later = D + timedelta(days=20), D + timedelta(days=27)
        counts: dict[str, int] = {}
        _sync_hearings(s, case, _record(h, "ORDERS", first, "BENCH ONE"), counts)
        s.commit()
        assert counts == {"case_hearings": 1}
        counts = {}
        _sync_hearings(s, case, _record(h, "ORDERS", later, "BENCH TWO"), counts)
        s.commit()
        assert counts == {}
        rows = _rows_of(s, case, h)
        assert len(rows) == 2
        (court,) = [r for r in rows if r.source == HearingSource.DOSSIER]
        assert court.purpose == "ORDERS" and court.hearing_date == later and court.bench_text == "BENCH TWO"
        s.refresh(manual)
        assert _columns(manual) == before
        s.execute(sa.delete(CaseHearing).where(CaseHearing.case_id == case.id))
        s.commit()


def test_show_business_beside_manual_empty_purpose(world):
    """Decision 5: beside an officer's row of purpose '' (a disposal) the court's Show Business row takes purpose '',
    and a later full record of (H, '') adopts it by key."""
    with world.Session() as s:
        case = make_case(s)
        h = D - timedelta(days=4)
        manual = _officer_row(s, case, h, purpose="")
        s.commit()
        before = _columns(manual)
        given = apply_show_business(s, case, {"business_date": h.isoformat(), "business": "Disposed of"})
        s.commit()
        assert given.source == HearingSource.SHOW_BUSINESS and given.purpose == ""
        counts: dict[str, int] = {}
        _sync_hearings(s, case, _record(h, "", D + timedelta(days=5), "BENCH ONE"), counts)
        s.commit()
        assert counts == {}
        s.refresh(given)
        assert given.source == HearingSource.DOSSIER and given.purpose == ""
        assert given.business_text == "Disposed of" and given.bench_text == "BENCH ONE"
        assert {r.id for r in _rows_of(s, case, h)} == {manual.id, given.id}
        s.refresh(manual)
        assert _columns(manual) == before
        s.execute(sa.delete(CaseHearing).where(CaseHearing.case_id == case.id))
        s.commit()


def _status_answer(gw, http: int, status: int | None) -> Any:
    """A Show Business answer of an encrypted status on HTTP `http`; None for a body the key cannot decrypt."""
    body = (
        {"status": gw.crypto.encrypt(json.dumps({"status": status}))} if status else {"status": "not-base64"}
    )
    return lambda p, q, r: httpx.Response(http, json=body)


def _run_ask(world, client, runner, item_id, ref) -> Exception | None:
    async def go():
        async with client:
            return await runner._process(item_id, FetchKind.SHOW_BUSINESS, ref, RunReport())

    return asyncio.run(go())


def _queue_check(s, case: Case, heard: date) -> tuple[uuid.UUID, str]:
    _check(s, case, heard, next_ask=D)
    ref = hearing_business.make_ref(case.cnr, heard)
    queue.enqueue(s, FetchKind.SHOW_BUSINESS, ref, 52)
    item = queue.claim(s, [FetchKind.SHOW_BUSINESS])
    assert item.ref == ref
    return item.id, ref


def test_ask_dc_http_400_status_follows_decision_5(world, napix):
    """Row 350 (decision 6): a District Court status on HTTP 400 is read as on HTTP 200: 601 one empty answer and the
    queue row done, 628 not found, 605 refused at once; 629 and an undecryptable body stay faults on the ladder."""
    gw, client, hc = napix
    heard = D - timedelta(days=1)
    with world.Session() as s:
        s.execute(sa.delete(FetchQueueItem))
        s.execute(sa.delete(SourceFailure))
        court, _ct = _dc(s)
        case = make_case(s, cnr=DC_CNR)
        case.court_id = court.id
        s.commit()
        case_id = case.id
    recorder = NapixRecorder()
    client.on_call = recorder.on_call
    runner = QueueRunner(
        world.Session, hc, settings=_cfg(), recorder=recorder, dc=NapixDistrictCourt(client, "18")
    )
    cases = [
        (601, FetchStatus.DONE, HearingBusinessAnswer.EMPTY, HearingBusinessState.WAITING),
        (628, FetchStatus.DONE, HearingBusinessAnswer.NOT_FOUND, HearingBusinessState.WAITING),
        (605, FetchStatus.DONE, HearingBusinessAnswer.INPUT_REFUSED, HearingBusinessState.NOT_GIVEN),
        (629, FetchStatus.PENDING, None, HearingBusinessState.WAITING),
        (None, FetchStatus.PENDING, None, HearingBusinessState.WAITING),
    ]
    for status, row_status, answer, state in cases:
        with world.Session() as s:
            s.execute(sa.delete(HearingBusinessCheck).where(HearingBusinessCheck.case_id == case_id))
            s.execute(sa.delete(FetchQueueItem))
            s.execute(sa.delete(NapixCallLog))
            item_id, ref = _queue_check(s, s.get(Case, case_id), heard)
            s.commit()
        gw.responses = [_status_answer(gw, 400, status)] * 5
        error = _run_ask(world, client, runner, item_id, ref)
        with world.Session() as s:
            row = s.get(FetchQueueItem, item_id)
            check = s.scalar(sa.select(HearingBusinessCheck).where(HearingBusinessCheck.case_id == case_id))
            assert row.status == row_status, status
            if answer is None:
                # the queue's failure ladder: retried later, the check left as it was
                assert error is not None and row.attempts == 1 and row.not_before is not None, status
                assert row.last_error.startswith("NapixProtocolError"), status
                assert check.asks == 0 and check.last_answer is None and check.next_ask_on == D, status
            else:
                assert error is None, status
                assert check.asks == 1 and check.last_answer == answer and check.state == state, status
                nxt = None if state == HearingBusinessState.NOT_GIVEN else heard + timedelta(days=3)
                assert check.next_ask_on == nxt, status
                assert s.scalar(sa.select(sa.func.count()).select_from(SourceFailure)) == 0, status
            (log,) = s.scalars(
                sa.select(NapixCallLog).where(NapixCallLog.api == "dc-show-business-api/showBusiness")
            ).all()
            assert log.http_status == 400 and log.napix_status == status, status
            assert (
                s.scalar(
                    sa.select(sa.func.count()).select_from(CaseHearing).where(CaseHearing.case_id == case_id)
                )
                == 0
            ), status


def test_ask_hc_and_dc_read_a_status_alike(world, napix):
    """Decision 6: status 609 on HTTP 200 to a High Court case and on HTTP 400 to a District Court case end alike."""
    gw, client, hc = napix
    heard = D - timedelta(days=1)
    with world.Session() as s:
        s.execute(sa.delete(FetchQueueItem))
        court, _ct = _dc(s)
        dc_case = make_case(s, cnr=DC_CNR)
        dc_case.court_id = court.id
        hc_case = make_case(s, cnr="GAHC010000012026")
        dc_item, dc_ref = _queue_check(s, dc_case, heard)
        s.commit()
        hc_item, hc_ref = _queue_check(s, hc_case, heard)
        s.commit()
        ids = (dc_case.id, hc_case.id)
    recorder = NapixRecorder()
    client.on_call = recorder.on_call
    runner = QueueRunner(
        world.Session, hc, settings=_cfg(), recorder=recorder, dc=NapixDistrictCourt(client, "18")
    )
    gw.responses = [_status_answer(gw, 400, 609)]
    assert _run_ask(world, client, runner, dc_item, dc_ref) is None
    gw.responses = [_status_answer(gw, 200, 609)]
    assert _run_ask(world, client, runner, hc_item, hc_ref) is None
    with world.Session() as s:
        got = [
            s.scalar(sa.select(HearingBusinessCheck).where(HearingBusinessCheck.case_id == cid))
            for cid in ids
        ]
        seen = [(c.state, c.last_answer, c.asks, c.next_ask_on) for c in got]
        assert (
            seen[0]
            == seen[1]
            == (
                HearingBusinessState.WAITING,
                HearingBusinessAnswer.EMPTY,
                1,
                heard + timedelta(days=3),
            )
        )
        assert {s.get(FetchQueueItem, i).status for i in (dc_item, hc_item)} == {FetchStatus.DONE}


def test_dossier_beside_officer_row_shows_both_registers_the_date_and_is_idempotent(api, world):
    """Row 356, decisions 1, 7 and 9: a whole full record (`apply_dossier`) applied twice leaves the officer's row as
    written and adds the court's row once; the Hearings tab returns both with their sources to a reader in scope only;
    the officer's text does not count as court text, so the date is registered from the court's row."""
    with world.Session() as s:
        s.execute(sa.delete(HearingBusinessCheck))
        case = make_case(s, cnr="GAHC010129772026", case_no="WP(C)/3600/2026")
        actor, admin = world.actor(s, "edu_admin")
        own.claim(s, actor, admin, case)
        heard = date(2026, 8, 17)
        manual = _officer_row(s, case, heard, purpose="ORDERS")
        s.commit()
        before = _columns(manual)
        apply_dossier(s, case, sample("cnr_pending.json"))
        s.commit()
        first = [r.id for r in _rows_of(s, case, heard)]
        apply_dossier(s, case, sample("cnr_pending.json"))
        s.commit()
        rows = _rows_of(s, case, heard)
        assert sorted(r.id for r in rows) == sorted(first) and len(rows) == 2
        assert {(r.source, r.purpose) for r in rows} == {
            (HearingSource.MANUAL, "ORDERS"),
            (HearingSource.DOSSIER, "ORDERS"),
        }
        s.refresh(manual)
        assert _columns(manual) == before
        out = hearing_business.register_new(s, heard + timedelta(days=1), heard)
        assert (case.id, heard) in _checks(s), out
        s.commit()
        case_id = case.id
    headers = bearer(api, USERS["edu_admin"][0], PW)
    body = api.get(f"/cases/{case_id}/hearings?limit=50", headers=headers).json()
    of_day = [i for i in body["items"] if i["business_date"] == heard.isoformat()]
    assert sorted(i["source"] for i in of_day) == ["dossier", "manual"]
    other = bearer(api, USERS["health_off"][0], PW)
    assert api.get(f"/cases/{case_id}/hearings", headers=other).status_code == 404
    with world.Session() as s:
        s.execute(sa.delete(HearingBusinessCheck))
        s.commit()


def test_show_business_names_its_row_apart_only_for_a_causelist_row(world):
    """Decision 5: an officer's row of purpose '' does not rename the court's row, a cause-list row of purpose '' still
    does; a repeated answer writes the same row."""
    with world.Session() as s:
        case = make_case(s)
        h = D - timedelta(days=4)
        manual = _officer_row(s, case, h, purpose="")
        listed = _hearing(s, case, h, source=HearingSource.CAUSELIST, purpose="")
        data = {"business_date": h.isoformat(), "business": "Heard"}
        row = apply_show_business(s, case, data)
        assert row.purpose == "Show Business" and row.source == HearingSource.SHOW_BUSINESS
        assert apply_show_business(s, case, data).id == row.id
        assert {r.id for r in _rows_of(s, case, h)} == {manual.id, listed.id, row.id}
        s.rollback()
