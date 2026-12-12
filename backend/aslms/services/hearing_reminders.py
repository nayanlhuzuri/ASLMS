"""The missing-next-date reminder for cases entered by hand (design `manual-case-entry`, decision 43; round 4).

A daily job (07:30 IST, `hearing-update-reminders`) raises one `hearing_update_due` alert ("Enter What Happened",
severity `high`, dedupe key `hearing_update_due:<case id>:<date>`) for a case entered by hand when all of these hold:
- the entry is still `manual` (not linked to the court record), the case is Open (no open closure), not merged and not
  disposed;
- its latest hearing date entered by hand (the latest open `manual` next date, which the entry's projection and Update
  After Hearing keep) is before today (IST), and no later date is held for it (no next hearing on or after today);
- no hearing update has been entered for that date or a later one (`case_hearings` of source `manual`).

The alert goes to the custody holder, or to the owning department's office when no officer holds the file. It is
closed as `done` when the update is entered (`close_for_update`, called by Update After Hearing), and the job closes
as `expired` an open one whose case was linked, disposed, Closed or given a later date meanwhile. The alert reaches the
08:00 digest like every alert. No court call; no audit row (a system alert, as the date sweep's)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from aslms.core.clock import today_ist
from aslms.domain.alerts import Alert, AlertStatus, NextDate, NextDateSource, ReviewStatus, Severity
from aslms.domain.cases import Case, CaseHearing, CaseStatus, HearingSource
from aslms.domain.entries import CaseEntry, CaseEntryState
from aslms.domain.ops import JobRun, JobStatus
from aslms.domain.org import Office
from aslms.domain.reference import AlertKind, Permission
from aslms.domain.workflow import Custody

JOB = "hearing-update-reminders"
OPEN_REVIEW = (ReviewStatus.NOT_NEEDED, ReviewStatus.PENDING, ReviewStatus.CONFIRMED)


def _now() -> datetime:
    return datetime.now(UTC)


def key_of(case_id: uuid.UUID, hearing_date: date) -> str:
    return f"{AlertKind.HEARING_UPDATE_DUE.value}:{case_id}:{hearing_date.isoformat()}"


def _open_manual_case(today: date) -> list[ColumnElement[bool]]:
    """Over `cases` joined to `case_entries`: still a Manual Entry, Open, not merged, not disposed, and no next hearing
    held on or after today (neither the case's nor an open manual date)."""
    from aslms.services.case_closure import closed_condition

    later = aliased(NextDate)
    return [
        CaseEntry.state == CaseEntryState.MANUAL,
        Case.merged_into_case_id.is_(None),
        Case.status != CaseStatus.DISPOSED,
        ~closed_condition(Case.id),
        or_(Case.next_hearing_on.is_(None), Case.next_hearing_on < today),
        ~exists().where(
            later.case_id == Case.id,
            later.source == NextDateSource.MANUAL,
            later.review_status.in_(OPEN_REVIEW),
            later.next_date >= today,
        ),
    ]


def due_stmt(today: date) -> Select:
    """`select(Case, hearing_date)` of the cases entered by hand whose entered hearing date passed with nothing
    entered since (decision 43), oldest date first. The dashboard narrows it to the caller's own work."""
    nd = aliased(NextDate)
    passed = (
        select(nd.case_id.label("case_id"), func.max(nd.next_date).label("heard"))
        .where(
            nd.source == NextDateSource.MANUAL,
            nd.review_status.in_(OPEN_REVIEW),
            nd.next_date < today,
        )
        .group_by(nd.case_id)
        .subquery()
    )
    return (
        select(Case, passed.c.heard)
        .join(passed, passed.c.case_id == Case.id)
        .join(CaseEntry, CaseEntry.case_id == Case.id)
        .where(
            *_open_manual_case(today),
            ~exists().where(
                and_(
                    CaseHearing.case_id == Case.id,
                    CaseHearing.source == HearingSource.MANUAL,
                    CaseHearing.business_date >= passed.c.heard,
                )
            ),
        )
        .order_by(passed.c.heard, Case.id)
    )


def due_rows(session: Session, today: date) -> list[tuple[Case, date]]:
    """The cases entered by hand whose entered hearing date passed with nothing entered since (decision 43), with that
    date: `(case, hearing_date)`, oldest date first."""
    return [(c, d) for c, d in session.execute(due_stmt(today)).all()]


def without_date_stmt(today: date) -> Select:
    """`select(Case, entered_at)` of the cases entered by hand with no next hearing date to come (decision 55, the
    dashboard's "Manual Cases Without a Next Date"), the oldest entry first. A case due for "Enter What Happened" is
    in it too; the dashboard lists such a case once, under that kind."""
    return (
        select(Case, CaseEntry.created_at)
        .join(CaseEntry, CaseEntry.case_id == Case.id)
        .where(*_open_manual_case(today))
        .order_by(CaseEntry.created_at, Case.id)
    )


def _office_and_recipients(session: Session, case: Case, resolver: Any) -> tuple[Office | None, list]:
    """The custody holder's office and the custody holders; with no file holder, the owning department's office and
    its officers who enter next dates."""
    from aslms.services.workflow_common import primary_owner

    custody = session.get(Custody, case.id)
    primary = primary_owner(session, case)
    dept = session.get(Office, primary.office_id) if primary is not None else None
    if custody is not None:
        office = session.get(Office, custody.holder_office_id) or dept
        users = resolver.custody_holders(case)
        if not users and dept is not None:
            users = resolver.office_users(dept, Permission.NEXT_DATES_REVIEW)
        return office, users
    if dept is None:
        return None, []
    return dept, resolver.office_users(dept, Permission.NEXT_DATES_REVIEW)


def raise_due(session: Session, today: date | None = None, *, now: datetime | None = None) -> dict[str, int]:
    """Decision 43: one alert per due case and date, then the stale ones closed. Returns the counters."""
    from aslms.services import alerts
    from aslms.services.recipients import Resolver

    now = now or _now()
    today = today or today_ist(now)
    counters: dict[str, int] = {"due": 0, "raised": 0, "closed": 0, "no_office": 0}
    resolver = Resolver(session)
    due = due_rows(session, today)
    wanted: set[str] = set()
    for case, heard in due:
        counters["due"] += 1
        key = key_of(case.id, heard)
        wanted.add(key)
        office, users = _office_and_recipients(session, case, resolver)
        if office is None:
            counters["no_office"] += 1
            continue
        _alert, changed = alerts.raise_alert(
            session,
            case=case,
            kind=AlertKind.HEARING_UPDATE_DUE,
            key=key,
            office=office,
            severity=Severity.HIGH,
            data={"hearing_date": heard.isoformat()},
            recipients=lambda users=users, case=case: resolver.finalise(users, case),
            now=now,
            counters=counters,
        )
        counters["raised"] += int(changed)
    for alert in session.scalars(
        select(Alert).where(
            Alert.kind == AlertKind.HEARING_UPDATE_DUE, Alert.status.in_(list(alerts.OPEN_STATUSES))
        )
    ).all():
        if alert.dedupe_key not in wanted:
            alerts.close_alert(session, alert, AlertStatus.EXPIRED, "no longer due", now=now)
            counters["closed"] += 1
    session.flush()
    return counters


def close_for_update(
    session: Session, case: Case, hearing_date: date, actor_user_id: uuid.UUID | None
) -> int:
    """Update After Hearing entered for `hearing_date`: the case's open reminders for that date or an earlier one are
    closed as `done`. Returns the count."""
    from aslms.services import alerts

    n = 0
    for alert in session.scalars(
        select(Alert).where(
            Alert.case_id == case.id,
            Alert.kind == AlertKind.HEARING_UPDATE_DUE,
            Alert.status.in_(list(alerts.OPEN_STATUSES)),
        )
    ).all():
        when = (alert.data or {}).get("hearing_date")
        try:
            on = date.fromisoformat(str(when)) if when else None
        except ValueError:
            on = None
        if on is None or on <= hearing_date:
            alerts.close_alert(
                session, alert, AlertStatus.DONE, "hearing update entered", actor_user_id=actor_user_id
            )
            n += 1
    return n


def run_job(session: Session, *, now: datetime | None = None) -> dict[str, int]:
    """The 07:30 IST job: `raise_due` recorded as one `job_runs` row `hearing-update-reminders`."""
    now = now or _now()
    run = JobRun(job=JOB, run_date=today_ist(now))
    session.add(run)
    session.flush()
    try:
        counters = raise_due(session, now=now)
    except Exception as exc:  # noqa: BLE001 - recorded on the run, then re-raised for the worker log
        run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
        run.finished_at = _now()
        session.flush()
        raise
    run.counters = counters
    run.status = JobStatus.SUCCEEDED
    run.finished_at = _now()
    session.flush()
    return counters
