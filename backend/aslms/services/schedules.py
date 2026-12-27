"""What the clock enqueues (the runner does the fetching). Times are IST.

- 06:00 masters sync
- 06:30 cause-list days: yesterday, today and tomorrow (the court publishes the next day's list the evening
        before, and corrects today's during the morning), plus a recheck of today's held lists while
        `CAUSELIST_RECHECK_MORNING` is on
- 18:30 the same three days, plus a recheck of today's and tomorrow's held lists (priority 21, lane daily): Show
        Cause List only, to catch a corrected list re-issued under the same number (design `court-data-freshness`,
        decisions 7, 8 and 14)
- 06:30 and 18:30 also catch up the window's older missing days (today − `CAUSELIST_CATCHUP_DAYS` to today − 2;
        design `causelist-day-gap-sweep`, decision 5); the scheduler's start catches up to tomorrow
- 04:15 the gap sweep: every day of the collection period to yesterday that no collection has asked for (decision 4)
- 02:30 a dossier refresh for each disposed case due its monthly refresh in the year after disposal (decision 1)
- 20:00 Current Status for every non-disposed case, in blocks of `NAPIX_STATUS_BATCH` (High Court) and
        `NAPIX_DC_STATUS_BATCH` (District Court, refs `dc:<date>:<n>`; design `manual-case-entry`, decision 48)
- 21:30 the Show Business asks of new hearings (design `show-business-new-hearings`, decision 6): the hearings the court's
        own record named since `HEARING_BUSINESS_FROM` registered, then the due asks queued at 52 (days 1, 3, 7 and 14
        after the hearing), capped by `HEARING_BUSINESS_DAILY_MAX`; one `job_runs` row `hearing-business`
- 22:00 the nightly refresh (design `rolling-case-refresh`): the hearing follow-ups (50), then every fetched case not
        disposed whose last full record is 7 days old, claimed cases first (56, 57), with a few cases refreshed early
        to level a clump (58, 59); one `job_runs` row `nightly-refresh`
- Sunday 02:00 a first fetch for every case never fully fetched, whatever its status (by CNR, or by
        `<est_code>|<case number>` without one; design `safety-fixes`, decision 9), and a retry at 60 of order PDFs
        the court had not published (design `rolling-case-refresh`, decision 14); fetched cases are the nightly
        refresh's
- 05:40 the due re-checks of cases entered by hand (design `manual-case-entry`, decision 41), within the daily caps
        per court family; each `entry_recheck` row is one search in its family's window
- Sunday 04:45 the District Court masters (design `manual-case-entry`, decision 27): `dc_states`, which chains the
        district, court-complex and case-type masters (about 286 District Court calls, in the District Court window),
        and the High Court case-type masters of the other seats (`GAHC02`-`GAHC04`, one call each)
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from aslms.core.clock import today_ist
from aslms.domain.documents import DownloadStatus, Order
from aslms.domain.ops import FetchKind, FetchLane, JobRun, JobStatus
from aslms.services import queue
from aslms.services.tracking import enqueue_first_fetches, enqueue_status_batches

log = logging.getLogger(__name__)


def enqueue_masters(session: Session) -> bool:
    return queue.enqueue(session, FetchKind.MASTERS, "all", queue.PRIORITY["masters"], requeue=True)


def enqueue_dc_masters(session: Session, settings: Any = None) -> dict[str, int]:
    """Sunday 04:45 IST: `dc_states` (the District Court chain) and `hc_case_types:<est>` for every active High Court
    seat other than the configured one, whose case types come with the daily `all`. Only enqueues."""
    from aslms.core.config import get_settings
    from aslms.domain.courts import Court, NapixFamily
    from aslms.services import masters

    cfg = settings or get_settings()
    dc = int(
        queue.enqueue(
            session, FetchKind.MASTERS, masters.DC_STATES, queue.PRIORITY["masters_dc"], requeue=True
        )
    )
    seats = session.scalars(
        select(Court.est_code).where(
            Court.napix_family == NapixFamily.HC,
            Court.is_active.is_(True),
            Court.est_code != cfg.napix_est_code,
        )
    ).all()
    hc = sum(
        int(
            queue.enqueue(
                session,
                FetchKind.MASTERS,
                f"{masters.HC_CASE_TYPES}{est}",
                queue.PRIORITY["masters_dc"],
                requeue=True,
            )
        )
        for est in sorted(seats)
    )
    return {"dc_states": dc, "hc_case_types": hc}


def enqueue_daily_lists(session: Session, today: date | None = None) -> int:
    today = today or today_ist()
    n = 0
    for d in (today - timedelta(days=1), today, today + timedelta(days=1)):
        if queue.enqueue(
            session,
            FetchKind.CAUSELIST_DAY,
            d.isoformat(),
            queue.PRIORITY["list_today"],
            requeue=True,
            lane=FetchLane.DAILY,
            list_date=d,
        ):
            n += 1
    return n


def enqueue_rechecks(
    session: Session,
    days: list[date],
    *,
    lane: FetchLane = FetchLane.DAILY,
    priority: int | None = None,
    requested_by=None,
) -> int:
    """One `causelist_recheck` row per date (decision 8), `requeue`: a done recheck of the morning runs again in the
    evening. Returns the count pending after the calls.

    A system call (no `requested_by`) revives a done, failed or skipped row `as_new`: an operator's earlier recheck
    (request lane, priority 20, a person) comes back as the system's (daily lane, priority 21, no person), never as a
    request-lane row with nobody behind it. A pending or running row is left as `enqueue` leaves it (an operator's
    pending request keeps its person, lane and priority)."""
    pr = queue.PRIORITY["list_recheck"] if priority is None else priority
    n = 0
    for d in days:
        if queue.enqueue(
            session,
            FetchKind.CAUSELIST_RECHECK,
            d.isoformat(),
            pr,
            requeue=True,
            lane=lane,
            list_date=d,
            requested_by=requested_by,
            as_new=requested_by is None,
        ):
            n += 1
    return n


def _catch_up(session: Session, cfg, trigger: str, today: date) -> int:
    """The window's older missing days after the three days (design `causelist-day-gap-sweep`, decision 5), in a
    savepoint: a catch-up error is logged and never loses the three days queued before it."""
    from aslms.services import causelist_gaps

    try:
        with session.begin_nested():
            return len(causelist_gaps.catch_up(session, cfg, trigger=trigger, today=today)["queued"])
    except Exception as exc:  # noqa: BLE001 — the next run and the nightly sweep catch up
        log.warning("lists catch-up (%s) failed: %s", trigger, exc.__class__.__name__)
        return 0


def enqueue_evening_lists(session: Session, today: date | None = None, settings=None) -> dict[str, int]:
    """18:30 IST: the three list days, then a recheck of today's and tomorrow's held lists (decision 8), then the
    catch-up of the window's older missing days (`caught_up`, design `causelist-day-gap-sweep`, decision 5)."""
    from aslms.core.config import get_settings

    cfg = settings or get_settings()
    today = today or today_ist()
    days = enqueue_daily_lists(session, today)
    rechecks = enqueue_rechecks(session, [today, today + timedelta(days=1)])
    return {"days": days, "rechecks": rechecks, "caught_up": _catch_up(session, cfg, "evening", today)}


def enqueue_morning_lists(session: Session, today: date | None = None, settings=None) -> dict[str, int]:
    """06:30 IST: the three list days, plus a recheck of today's held lists while `CAUSELIST_RECHECK_MORNING` is on
    (decision 14, owner's answer (a)), then the catch-up of the window's older missing days (`caught_up`)."""
    from aslms.core.config import get_settings

    cfg = settings or get_settings()
    today = today or today_ist()
    days = enqueue_daily_lists(session, today)
    rechecks = enqueue_rechecks(session, [today]) if cfg.causelist_recheck_morning else 0
    return {"days": days, "rechecks": rechecks, "caught_up": _catch_up(session, cfg, "morning", today)}


def run_disposed_refresh(
    session: Session, settings=None, *, today: date | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """The 02:30 IST job (decisions 1-6): `enqueue_disposed_refresh` recorded as one `job_runs` row
    `disposed-refresh` with `{eligible, due, cap, queued}`. A system enqueue: no audit row."""
    from aslms.services.tracking import enqueue_disposed_refresh

    run = JobRun(job="disposed-refresh", run_date=today or today_ist())
    session.add(run)
    session.flush()
    try:
        counters = enqueue_disposed_refresh(session, today, settings, now=now)
    except Exception as exc:  # noqa: BLE001 — recorded on the run, then re-raised for the worker log
        run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
        run.finished_at = datetime.now(UTC)
        session.flush()
        raise
    run.counters = counters
    run.status = JobStatus.SUCCEEDED
    run.finished_at = datetime.now(UTC)
    session.flush()
    return counters


def run_nightly_refresh(
    session: Session, settings=None, *, today: date | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """The 22:00 IST job (design `rolling-case-refresh`, decision 8): `enqueue_nightly_refresh` recorded as one
    `job_runs` row `nightly-refresh` with its counters. A system enqueue: no audit row (decision 21)."""
    from aslms.services.tracking import enqueue_nightly_refresh

    run = JobRun(job="nightly-refresh", run_date=today or today_ist(now))
    session.add(run)
    session.flush()
    try:
        counters = enqueue_nightly_refresh(session, today, settings, now=now)
    except Exception as exc:  # noqa: BLE001 — recorded on the run, then re-raised for the worker log
        run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
        run.finished_at = datetime.now(UTC)
        session.flush()
        raise
    run.counters = counters
    run.status = JobStatus.SUCCEEDED
    run.finished_at = datetime.now(UTC)
    session.flush()
    return counters


def run_hearing_business(
    session: Session, settings=None, *, today: date | None = None, dry_run: bool = False
) -> dict[str, Any]:
    """The 21:30 IST job (design `show-business-new-hearings`, decision 6): `hearing_business.run_daily` recorded as one
    `job_runs` row `hearing-business` with its counters (`expired` among them: row 345, decision 2). A system enqueue:
    no audit row. `dry_run` writes nothing, no run row either."""
    from aslms.core.config import get_settings
    from aslms.services import hearing_business

    cfg = settings or get_settings()
    if dry_run:
        return hearing_business.run_daily(session, cfg, today=today, dry_run=True)
    run = JobRun(job="hearing-business", run_date=today or today_ist())
    session.add(run)
    session.flush()
    try:
        counters = hearing_business.run_daily(session, cfg, today=today)
    except Exception as exc:  # noqa: BLE001 — recorded on the run, then re-raised for the worker log
        run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
        run.finished_at = datetime.now(UTC)
        session.flush()
        raise
    run.counters = counters
    run.status = JobStatus.SUCCEEDED
    run.finished_at = datetime.now(UTC)
    session.flush()
    return counters


def enqueue_daily_status(session: Session, today: date | None = None) -> int:
    return enqueue_status_batches(session, today or today_ist())


def enqueue_weekly(session: Session) -> dict[str, int]:
    """Sunday 02:00 IST (design `rolling-case-refresh`, decision 14): the first fetches of the cases never fully fetched
    (50, `as_new`), and the order PDFs the court had not published (`not_available`, no document) back to pending and
    queued at 60. The case's other PDFs are left at their own priority (a disposed case's stay at 80)."""
    from aslms.domain.cases import Case
    from aslms.services.orders import enqueue_order_pdfs

    dossiers = enqueue_first_fetches(session)
    retried_rows = session.execute(
        update(Order)
        .where(Order.download_status == DownloadStatus.NOT_AVAILABLE, Order.document_id.is_(None))
        .values(download_status=DownloadStatus.PENDING)
        .returning(Order.id, Order.case_id)
    ).all()
    by_case: dict[Any, list[Any]] = {}
    for order_id, case_id in retried_rows:
        by_case.setdefault(case_id, []).append(order_id)
    orders = 0
    for case_id, order_ids in by_case.items():
        case = session.get(Case, case_id)
        if case is not None:
            orders += enqueue_order_pdfs(
                session, case, priority=queue.PRIORITY["order_pdf_live"], order_ids=order_ids
            )
    # as before: any other PDF still lacking (a failed row is revived) at its own priority (60 pending, 80 otherwise);
    # a retried one already pending keeps its 60
    retried_cases = set(by_case)
    for case in session.scalars(
        select(Case).where(
            Case.id.in_(
                select(Order.case_id).where(
                    Order.download_status == DownloadStatus.PENDING, Order.document_id.is_(None)
                )
            )
        )
    ).all():
        n = enqueue_order_pdfs(session, case)
        if case.id not in retried_cases:
            orders += n
    return {"dossiers": dossiers, "orders_retried": len(retried_rows), "orders_queued": orders}


# ------------------------------------------------------------------------------------------------ in plain words
# design data-collection-redesign, decision 40: the data-collection entries of `celery_app.beat_schedule` described
# for the Automatic Collection tab (a test keeps the two in step). `beat` is the beat entry, `job` the `job_runs` name
# its task writes (None: the task only queues rows and records no run).

PLAIN_SCHEDULE: tuple[dict[str, Any], ...] = (
    {
        "key": "masters",
        "beat": "masters-daily",
        "when": "06:00",
        "what": "Update the court's reference lists",
        "job": None,
    },
    {
        "key": "lists-morning",
        "beat": "lists-daily",
        "when": "06:30",
        "what": "Fetch yesterday's, today's and tomorrow's cause lists, and check today's again for corrections",
        "job": None,
    },
    {
        "key": "lists-evening",
        "beat": "lists-evening",
        "when": "18:30",
        "what": "Fetch the three days' cause lists again and check today's and tomorrow's for corrections",
        "job": None,
    },
    {
        "key": "status",
        "beat": "status-daily",
        "when": "20:00",
        "what": "Check the status of every case that is not disposed",
        "job": None,
    },
    {
        "key": "hearing-business",
        "beat": "hearing-business",
        "when": "21:30",
        "what": (
            "Ask the court what happened at each new hearing, the day after and again after 3, 7 and 14 days while it "
            "has not recorded it"
        ),
        "job": "hearing-business",
    },
    {
        "key": "nightly-refresh",
        "beat": "nightly-refresh",
        "when": "22:00",
        "what": (
            "Refresh cases heard recently until their order arrives, then every case not disposed whose details are "
            "7 days old, claimed cases first"
        ),
        "job": "nightly-refresh",
    },
    {
        "key": "day-gaps",
        "beat": "causelist-gap-sweep",
        "when": "04:15",
        "what": "Ask the court for past days' cause lists never asked for",
        "job": "causelist-gap-sweep",
    },
    {
        "key": "disposed-refresh",
        "beat": "disposed-refresh",
        "when": "02:30",
        "what": "Refresh cases disposed in the last year, monthly",
        "job": "disposed-refresh",
    },
    {
        "key": "dedupe",
        "beat": "dedupe-sweep",
        "when": "03:00",
        "what": "Look for duplicate cases",
        "job": "dedupe-sweep",
    },
    {
        "key": "purge",
        "beat": "napix-log-purge",
        "when": "03:45",
        "what": "Remove court call records older than 2 years",
        "job": "napix-log-purge",
    },
    {
        "key": "weekly",
        "beat": "weekly-sweep",
        "when": "Sundays 02:00",
        "what": "Fetch cases never fully fetched, and try again for orders the court had not published",
        "job": None,
    },
    {
        "key": "masters-dc",
        "beat": "masters-dc-weekly",
        "when": "Sundays 04:45",
        "what": "Update the District Courts' reference lists and the case types of the other High Court seats",
        "job": None,
    },
    {
        "key": "entry-recheck",
        "beat": "entry-recheck",
        "when": "05:40",
        "what": "Check the court again for cases entered by hand that it did not know yet",
        "job": "entry-recheck",
    },
    {
        "key": "discovery",
        "beat": "discovery-weekly",
        "when": "Saturdays 02:00",
        "what": "Search the court by department names",
        "job": None,
    },
    {
        "key": "load",
        "beat": None,
        "when": "Always",
        "what": "Past-months collection, in the calls left over",
        "job": None,
    },
)

# the beat entries that are not data collection (scoring, text, alerts, mail, the Case Assistant, search rows,
# the sign-in session sweep)
NOT_DATA_COLLECTION: frozenset[str] = frozenset(
    {
        "rescore-dirty",
        "extract-text",
        "next-dates-read",
        "order-sections",  # design order-sections: court orders read into their parts by rules
        "insights-refresh",  # design state-insights: the readings of Insights, by rules
        "insights-rebuild",
        "research-index",  # design research-index: the meaning search's chunks and vectors, no court call
        "research-index-reconcile",
        "alerts-scan-events",
        "alerts-sweep-dates",
        "notifications-send",
        "digests-build",
        "sourcetrace-ingest",
        "store-search-rows",
        "sessions-sweep",
        "general-requests-daily",  # design general-requests: the auto-close and the head alerts, no court call
        "hearing-update-reminders",  # design manual-case-entry: "Enter What Happened" alerts, no court call
        "case-imports-abandon",  # design manual-case-entry round 6: unapplied sheets closed, no court call
    }
)


def _last_run(session: Session, job: str) -> JobRun | None:
    return session.scalar(select(JobRun).where(JobRun.job == job).order_by(JobRun.started_at.desc()).limit(1))


def schedule_view(session: Session, settings=None, now: datetime | None = None) -> dict[str, Any]:
    """`GET /admin/data-load/schedule`: each plain entry with its last run where the task records one (`last_run_at`,
    `result` the run's status, else None: "Not Recorded"), its facts (the nightly refresh's cases not disposed, not
    refreshed in 7 days and heard awaiting their order; the disposed refresh's cases in their first year and due now;
    the purge's rows removed; the duplicate counts), and the daily cycle of the last 7 days. Reads
    only."""
    from aslms.core.config import get_settings
    from aslms.services import data_health, tracking
    from aslms.services.audit_search import to_ist

    cfg = settings or get_settings()
    now = now or datetime.now(UTC)
    today = today_ist(now)
    entries = []
    for item in PLAIN_SCHEDULE:
        run = _last_run(session, item["job"]) if item["job"] else None
        facts: dict[str, Any] = {}
        if item["key"] == "disposed-refresh":
            facts = {
                "eligible": tracking.disposed_eligible_count(
                    session, today, keep_days=cfg.disposed_refresh_days
                ),
                "due_now": tracking.disposed_due_count(
                    session,
                    today,
                    keep_days=cfg.disposed_refresh_days,
                    every_days=cfg.disposed_refresh_every_days,
                    now=now,
                ),
            }
        elif item["key"] == "nightly-refresh":
            # design rolling-case-refresh, decision 20
            facts = {
                "pending": tracking.pending_count(session),
                "not_refreshed_7d": tracking.not_refreshed_count(session, today),
                "heard_waiting": tracking.heard_waiting_count(session, today),
            }
        elif item["key"] == "hearing-business":
            # design show-business-new-hearings, decision 14
            from aslms.services import hearing_business

            c = hearing_business.counts(session, today, now=now)
            facts = {k: c[k] for k in ("waiting", "given_7d", "not_given_7d")}
        elif run is not None and item["key"] == "purge":
            facts = {"deleted": (run.counters or {}).get("deleted")}
        elif run is not None and item["key"] == "day-gaps":
            c = run.counters or {}
            facts = {
                "queued": int(c.get("queued_daily") or 0) + int(c.get("queued_load") or 0),
                "missing": c.get("missing"),
            }
        elif run is not None and item["key"] == "dedupe":
            facts = {k: v for k, v in (run.counters or {}).items() if isinstance(v, int)}
        entries.append(
            {
                "key": item["key"],
                "when": item["when"],
                "what": item["what"],
                "last_run_at": to_ist(run.started_at) if run is not None else None,
                "result": getattr(run.status, "value", run.status) if run is not None else None,
                "facts": facts,
            }
        )
    return {"entries": entries, "daily_cycle": data_health.daily_cycle(session, now, back=6, forward=0)}
