"""What happened at each new hearing, from NAPIX Show Business (design `show-business-new-hearings`, row 221).

A hearing is new when the court's own record names it (decision 2): the case's `last_hearing_date` (written by the
status check and every full record: `court_status`) or a `dossier` hearing row of that business date (`case_history`);
never a cause-list listing, never a `manual` hearing. Only hearings on or after `HEARING_BUSINESS_FROM` and at most 14
days old on the run's IST date are registered (decision 3), for a case with a CNR, not merged, whose court has a NAPIX
family, High Court or District Court (decision 4). Each (case, date) has one `hearing_business_checks` row, asked on
days 1, 3, 7 and 14 after the hearing by IST date while the answer is empty (decision 5), then `not_given`; never asked
again once `given`.

The 21:30 IST job (`run_daily`, decision 6) registers the new hearings and queues the due asks (`show_business`, ref
`<CNR>|<YYYY-MM-DD>`, daily lane, priority 52, `as_new`), oldest hearing first, capped by
`HEARING_BUSINESS_DAILY_MAX`. The worker runs each ask (`ask`, decision 7) through the case's family client: the answer
is stored verbatim (`napix_responses`), a given text fills the hearing (`cases.apply_show_business`, decision 9) and
writes one `hearing_business_recorded` event (decision 10). No audit row: system work, no person acts.

The only writer of `hearing_business_checks`."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from aslms.core.clock import today_ist
from aslms.core.errors import NapixInputError, NapixNotFound
from aslms.domain.cases import (
    Case,
    HearingBusinessAnswer,
    HearingBusinessCheck,
    HearingBusinessState,
)
from aslms.domain.ops import FetchKind, FetchLane
from aslms.domain.reference import EventType
from aslms.services import queue
from aslms.services.napix_values import as_date, as_text

STEPS = (1, 3, 7, 14)
WINDOW_DAYS = 14
# a text the court sends for "nothing" reads as absent (decision 7)
SENTINEL_TEXTS = frozenset({"0", "-", "null", "none", "na", "n/a"})
EVENT_BUSINESS_MAX = 300
EVENT_SHORT_ORDER_MAX = 120


# ------------------------------------------------------------------------------------------------ pure rules


def first_ask_on(heard: date, today: date) -> date:
    """Decision 5: the day after the hearing, or at once when the hearing is found later."""
    return max(heard + timedelta(days=1), today)


def next_ask_on(heard: date, asked_on: date) -> date | None:
    """Decision 5: after an empty answer on `asked_on`, the hearing's next step day after it (days 1, 3, 7, 14), or None
    when the ladder has ended."""
    for step in STEPS:
        day = heard + timedelta(days=step)
        if day > asked_on:
            return day
    return None


def court_text(v: Any, limit: int | None = None) -> str | None:
    """A Show Business text as the court gave it, white space folded; `""`, spaces and the sentinels are None."""
    t = as_text(v, limit)
    if t is None or t.strip().lower() in SENTINEL_TEXTS:
        return None
    return t


def classify(data: Any, asked: date) -> HearingBusinessAnswer:
    """Decision 7, pure: `given` when the answer is of the date asked and carries a business or short-order text;
    `date_mismatch` for another date; `empty` otherwise (no date, no text, not a JSON object)."""
    if not isinstance(data, dict) or not data:
        return HearingBusinessAnswer.EMPTY
    bd = as_date(data.get("business_date"))
    if bd is None:
        return HearingBusinessAnswer.EMPTY
    if bd != asked:
        return HearingBusinessAnswer.DATE_MISMATCH
    if court_text(data.get("business")) or court_text(data.get("short_order_det")):
        return HearingBusinessAnswer.GIVEN
    return HearingBusinessAnswer.EMPTY


def parse_ref(ref: str) -> tuple[str, date]:
    """`<CNR>|<YYYY-MM-DD>` → (CNR, date)."""
    cnr, _, day = ref.partition("|")
    return cnr.strip().upper(), date.fromisoformat(day.strip())


def make_ref(cnr: str, business_date: date) -> str:
    return f"{cnr}|{business_date.isoformat()}"


# ------------------------------------------------------------------------------------------------ registration

# decision 4 over `cases c` joined to `courts ct`
CASE_CONDITIONS = "c.cnr IS NOT NULL AND c.merged_into_case_id IS NULL AND ct.napix_family IN ('hc', 'dc')"
# a date whose court hearing row already holds the court's text is not asked (an officer's `manual` text is not the
# court's; decision 9 never writes it)
NO_TEXT_HELD = (
    "NOT EXISTS (SELECT 1 FROM case_hearings th WHERE th.case_id = c.id AND th.business_date = {date} "
    "AND th.business_text IS NOT NULL AND th.source <> 'manual')"
)


def case_conditions() -> str:
    """Decision 4 as SQL over `cases c JOIN courts ct ON ct.id = c.court_id`."""
    return CASE_CONDITIONS


def _window(d: date, start: date) -> tuple[date, date]:
    return max(start, d - timedelta(days=WINDOW_DAYS)), d


def register_new(session: Session, d: date, start: date) -> dict[str, int]:
    """Decisions 2 and 3: the new hearings of the window (on or after `start`, 0 to 14 days before `d`) registered as
    waiting checks, first ask on `max(H + 1, d)`. `court_status` first, so a date both sources name is recorded as it.
    `INSERT … ON CONFLICT DO NOTHING`: a second run adds nothing."""
    lo, hi = _window(d, start)
    if lo > hi:
        return {"court_status": 0, "case_history": 0}
    params = {"lo": lo, "hi": hi, "d": d}
    court_status = session.execute(
        text(
            f"""
            INSERT INTO hearing_business_checks (case_id, business_date, found_by, state, next_ask_on)
            SELECT c.id, c.last_hearing_date, 'court_status'::hearing_business_found_by,
                   'waiting'::hearing_business_state,
                   GREATEST(c.last_hearing_date + 1, CAST(:d AS date))
            FROM cases c JOIN courts ct ON ct.id = c.court_id
            WHERE {CASE_CONDITIONS}
              AND c.last_hearing_date BETWEEN :lo AND :hi
              AND {NO_TEXT_HELD.format(date="c.last_hearing_date")}
            ON CONFLICT (case_id, business_date) DO NOTHING
            """
        ),
        params,
    ).rowcount
    case_history = session.execute(
        text(
            f"""
            INSERT INTO hearing_business_checks (case_id, business_date, found_by, state, next_ask_on)
            SELECT DISTINCT c.id, h.business_date, 'case_history'::hearing_business_found_by,
                   'waiting'::hearing_business_state, GREATEST(h.business_date + 1, CAST(:d AS date))
            FROM case_hearings h
            JOIN cases c ON c.id = h.case_id
            JOIN courts ct ON ct.id = c.court_id
            WHERE h.source = 'dossier' AND h.business_date BETWEEN :lo AND :hi
              AND {CASE_CONDITIONS}
              AND {NO_TEXT_HELD.format(date="h.business_date")}
            ON CONFLICT (case_id, business_date) DO NOTHING
            """
        ),
        params,
    ).rowcount
    return {"court_status": int(court_status or 0), "case_history": int(case_history or 0)}


DUE_SQL = f"""
    FROM hearing_business_checks b
    JOIN cases c ON c.id = b.case_id
    JOIN courts ct ON ct.id = c.court_id
    WHERE b.state = 'waiting' AND b.next_ask_on <= :d AND {CASE_CONDITIONS}
"""


def due_count(session: Session, d: date) -> int:
    return int(session.scalar(text(f"SELECT count(*) {DUE_SQL}"), {"d": d}) or 0)


def due_refs(session: Session, d: date, limit: int) -> list[str]:
    """`<CNR>|<date>` of the waiting checks due on `d`, oldest hearing first."""
    if limit <= 0:
        return []
    rows = session.execute(
        text(f"SELECT c.cnr, b.business_date {DUE_SQL} ORDER BY b.business_date, c.cnr LIMIT :limit"),
        {"d": d, "limit": limit},
    ).all()
    return [make_ref(cnr, bd) for cnr, bd in rows]


def run_daily(
    session: Session, settings: Any, *, today: date | None = None, dry_run: bool = False
) -> dict[str, Any]:
    """Decision 6: register the new hearings, then queue the due asks (52, daily lane, `as_new`), oldest hearing first,
    at most `HEARING_BUSINESS_DAILY_MAX`. Empty `HEARING_BUSINESS_FROM`: nothing registered or queued (`off`).
    `dry_run`: the counts, nothing written (the registrations are rolled back and nothing is queued)."""
    d = today or today_ist()
    start = settings.hearing_business_from
    cap = int(settings.hearing_business_daily_max)
    out: dict[str, Any] = {
        "from": start.isoformat() if start else None,
        "registered_court_status": 0,
        "registered_case_history": 0,
        "due": 0,
        "queued": 0,
        "capped": 0,
        "off": start is None,
        "dry_run": dry_run,
    }
    if start is None:
        return out
    if dry_run:
        savepoint = session.begin_nested()
        try:
            reg = register_new(session, d, start)
            due = due_count(session, d)
        finally:
            savepoint.rollback()
        out.update(
            registered_court_status=reg["court_status"],
            registered_case_history=reg["case_history"],
            due=due,
            capped=max(0, due - cap),
        )
        return out
    reg = register_new(session, d, start)
    due = due_count(session, d)
    refs = due_refs(session, d, cap)
    queued = sum(
        int(
            queue.enqueue(
                session,
                FetchKind.SHOW_BUSINESS,
                ref,
                queue.PRIORITY["show_business"],
                requeue=True,
                lane=FetchLane.DAILY,
                as_new=True,
            )
        )
        for ref in refs
    )
    out.update(
        registered_court_status=reg["court_status"],
        registered_case_history=reg["case_history"],
        due=due,
        queued=queued,
        capped=max(0, due - len(refs)),
    )
    return out


# ------------------------------------------------------------------------------------------------ one ask


def _lock_check(session: Session, case_id: uuid.UUID, business_date: date) -> HearingBusinessCheck | None:
    return session.scalar(
        select(HearingBusinessCheck)
        .where(HearingBusinessCheck.case_id == case_id, HearingBusinessCheck.business_date == business_date)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def ask(
    session: Session,
    source: Any,
    ref: str,
    *,
    recorder: Any = None,
    today: date | None = None,
    now: datetime | None = None,
) -> tuple[dict[str, Any], bool]:
    """The runner's handler of one `show_business` row (decision 7). Locks the check; a check already `given` (or ended)
    makes no call (`skipped`). Calls `source.show_business`, stores the answer verbatim, classifies it, and on `given`
    fills the hearing and writes the event; otherwise moves the ladder. `NapixNotFound` (628) is an empty answer,
    `NapixInputError` ends the check `not_given`; every other error reaches the queue's failure ladder with the check
    unchanged (the caller rolls back)."""
    from aslms.services.cases import apply_show_business, emit_event

    cnr, business_date = parse_ref(ref)
    case = session.scalar(select(Case).where(Case.cnr == cnr))
    if case is None:
        return {"cnr": cnr, "business_date": business_date.isoformat(), "reason": "no_case"}, True
    check = _lock_check(session, case.id, business_date)
    if check is None:
        return {"cnr": cnr, "business_date": business_date.isoformat(), "reason": "no_check"}, True
    if check.state != HearingBusinessState.WAITING:
        reason = "already_given" if check.state == HearingBusinessState.GIVEN else "ended"
        return {"cnr": cnr, "business_date": business_date.isoformat(), "reason": reason}, True

    data: dict[str, Any] | None = None
    response_id: uuid.UUID | None = None
    try:
        data = await source.show_business(cnr, business_date)
        answer = classify(data, business_date)
    except NapixNotFound:
        answer = HearingBusinessAnswer.NOT_FOUND
    except NapixInputError:
        answer = HearingBusinessAnswer.INPUT_REFUSED
    if data is not None and recorder is not None:
        response_id = recorder.store_now(session, getattr(source, "last", None))

    now = now or datetime.now(UTC)
    asked_on = today or today_ist(now)
    check.asks = min(int(check.asks or 0) + 1, 10)
    check.last_asked_at = now
    check.last_answer = answer
    if response_id is not None:
        check.response_id = response_id
    if answer == HearingBusinessAnswer.GIVEN:
        assert data is not None
        apply_show_business(session, case, data)
        check.state = HearingBusinessState.GIVEN
        check.given_at = now
        check.next_ask_on = None
        emit_event(
            session,
            EventType.HEARING_BUSINESS_RECORDED,
            case,
            {
                "cnr": cnr,
                "business_date": business_date.isoformat(),
                "business": court_text(data.get("business"), EVENT_BUSINESS_MAX),
                "short_order": court_text(data.get("short_order_det"), EVENT_SHORT_ORDER_MAX),
            },
            dedupe=f"hearing_business:{cnr}:{business_date.isoformat()}",
        )
    else:
        nxt = None if answer == HearingBusinessAnswer.INPUT_REFUSED else next_ask_on(business_date, asked_on)
        if nxt is None:
            check.state = HearingBusinessState.NOT_GIVEN
            check.next_ask_on = None
        else:
            check.next_ask_on = nxt
    session.flush()
    return {
        "cnr": cnr,
        "business_date": business_date.isoformat(),
        "answer": answer.value,
        "state": check.state.value,
        "next_ask_on": check.next_ask_on.isoformat() if check.next_ask_on else None,
    }, False


# ------------------------------------------------------------------------------------------------ reads


def states_for(
    session: Session, case_id: uuid.UUID, dates: list[date] | set[date]
) -> dict[date, tuple[str, date | None]]:
    """The check of each date of one case: `{date: (state, next_ask_on)}` (one query; a date never checked is absent)."""
    wanted = sorted({d for d in dates if d is not None})
    if not wanted:
        return {}
    rows = session.execute(
        select(
            HearingBusinessCheck.business_date, HearingBusinessCheck.state, HearingBusinessCheck.next_ask_on
        ).where(HearingBusinessCheck.case_id == case_id, HearingBusinessCheck.business_date.in_(wanted))
    ).all()
    return {bd: (getattr(st, "value", st), nxt) for bd, st, nxt in rows}


def counts(session: Session, d: date | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Waiting checks; given and not given in the last 7 and 30 days (by `given_at`, and by the ending ask for a
    `not_given` check); the average asks of the checks that ended in the last 30 days."""
    now = now or datetime.now(UTC)
    since7, since30 = now - timedelta(days=7), now - timedelta(days=30)
    C = HearingBusinessCheck
    waiting = session.scalar(select(func.count()).where(C.state == HearingBusinessState.WAITING)) or 0

    def ended(state: HearingBusinessState, since: datetime) -> int:
        col = C.given_at if state == HearingBusinessState.GIVEN else C.last_asked_at
        return int(session.scalar(select(func.count()).where(C.state == state, col >= since)) or 0)

    avg = session.scalar(
        select(func.avg(C.asks)).where(C.state != HearingBusinessState.WAITING, C.last_asked_at >= since30)
    )
    return {
        "waiting": int(waiting),
        "given_7d": ended(HearingBusinessState.GIVEN, since7),
        "not_given_7d": ended(HearingBusinessState.NOT_GIVEN, since7),
        "given_30d": ended(HearingBusinessState.GIVEN, since30),
        "not_given_30d": ended(HearingBusinessState.NOT_GIVEN, since30),
        "asks_per_check": round(float(avg), 2) if avg is not None else None,
    }


__all__ = [
    "STEPS",
    "WINDOW_DAYS",
    "ask",
    "case_conditions",
    "classify",
    "counts",
    "court_text",
    "due_count",
    "due_refs",
    "first_ask_on",
    "make_ref",
    "next_ask_on",
    "parse_ref",
    "register_new",
    "run_daily",
    "states_for",
]
