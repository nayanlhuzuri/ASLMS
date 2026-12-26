"""Design `show-business-new-hearings` (row 221, database): new hearings registered from the court's own record (a
moved `last_hearing_date`, a dossier hearing row) and nothing else; the 21:30 job queueing the due asks at 52 in the
daily lane, oldest hearing first and capped, with its `job_runs` row and no audit row; one ask filling the hearing and
writing one event, an empty answer following the ladder to `not_given`, a gateway fault leaving the check alone; the row
choice of `apply_show_business` and the adoption by a later full record; the District Court routing; the Hearings tab's
two fields and its unchanged visibility; the Assistant's Case Details and the research sheet; the schedule entry.
Every gateway is scripted; no test sets the master switch."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date, timedelta
from typing import Any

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
    s, case: Case, day: date, *, source=HearingSource.DOSSIER, purpose="HEARING", text=None
) -> CaseHearing:
    h = CaseHearing(case_id=case.id, business_date=day, purpose=purpose, source=source, business_text=text)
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
