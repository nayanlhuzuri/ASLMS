"""Celery application: beat enqueues the daily and weekly work into `fetch_queue` (services/schedules.py);
the fetching itself is done by `aslms queue-worker`, so the broker only carries a few messages a day. The
`rescore-dirty` entry (every 15 minutes) rescores every case when a matching rule, an office or the scoring
settings changed since the last rescore (design recommend-and-claim, decision 4); a scoring-settings save
and every mapping save (counsel codes, keywords, name patterns, watchlist) also dispatch it at once, one run at a
time (design list-search, decision 41). `extract-text` (every 5 minutes) extracts the text of pending documents
(orders, uploads) in batches of `TEXT_EXTRACT_BATCH`; an upload also dispatches `extract_document_text` at
once (design documents-uploads, decision 10). The alert jobs (design alerts-notifications, "Jobs"):
`alerts-scan-events` every 5 minutes, `alerts-sweep-dates` hourly at minute 10, `notifications-send` every
2 minutes (also dispatched after a scan or sweep that queued e-mail) and `digests-build` daily at 08:00 IST;
each writes a `job_runs` row with its counters; nothing here calls NAPIX. `sourcetrace-ingest` (every 5 minutes)
sends due court orders and court filings to SourceTrace (design sourcetrace-connector, decisions 14-15): while
the connector is `disabled` or `not_implemented` it returns at once, sends nothing and writes no `job_runs` row.
`dedupe-sweep` (03:00 IST) runs the duplicate rules over every case (design data-load-console, decision 16) and
writes a `job_runs` row with `{merged, needs_review, court_linked}`; it makes no NAPIX call. `next-dates-read` (every 5
minutes, two minutes after `extract-text`) reads the next-date direction of newly stored orders by rule, in batches
of `NEXT_DATE_BATCH`, and writes a `job_runs` row `next_dates_read` (design next-date-extraction); no NAPIX or
SourceTrace call. `order-sections` (every 5 minutes at minute 3) reads newly extracted court orders into their parts by
rule, in batches of `ORDER_SECTIONS_BATCH`, and writes a `job_runs` row `order_sections` (design order-sections); no
NAPIX, SourceTrace or model call. `store-search-rows` (every 2 minutes, also dispatched by the API after a capped advocate search)
stores the remaining rows of those searches from the responses kept in `napix_responses` (queue kind `search_rows`,
design safety-fixes, decision 13); no NAPIX call. Design court-data-freshness: the 06:30 and 18:30 list runs also queue
the rechecks of held lists (`enqueue_morning_lists`, `enqueue_evening_lists`); `disposed-refresh` (02:30 IST) queues the
monthly dossiers of cases disposed within a year (`job_runs` `disposed-refresh`); `napix-log-purge` (03:45 IST) deletes
call-log rows older than `NAPIX_CALL_LOG_KEEP_DAYS` (`job_runs` `napix-log-purge`, audit `napix.call_log_purged`).
`sessions-sweep` (every 5 minutes) ends idle and expired sign-in sessions with one audit row each (design
session-timeout, decision 12). Design causelist-day-gap-sweep: `causelist-gap-sweep` (04:15 IST) queues every day of
the collection period to yesterday that has no cause-list row (`job_runs` `causelist-gap-sweep`, decision 4); at every
scheduler start `aslms.lists_catchup` queues the missing days from today − `CAUSELIST_CATCHUP_DAYS` to tomorrow
(`job_runs` `lists-catchup` when it queued a day, decision 5); neither calls NAPIX. Design rolling-case-refresh:
`nightly-refresh` (22:00 IST) queues the hearing follow-ups, then every case not disposed whose last full record is 7
days old, claimed cases first (`job_runs` `nightly-refresh`); `weekly-sweep` (Sunday 02:00) queues only the cases never
fully fetched and the order PDFs the court had not published; neither calls NAPIX. Design state-insights:
`insights-refresh` (every 10 minutes at minute 4, also dispatched after a counsel-code or cause-title-name save)
rebuilds the readings of dirty cases and the department attribution, one run at a time; `insights-rebuild` (04:45 IST)
rebuilds every row; both write `job_runs` and never call NAPIX, SourceTrace or a model. Design general-requests:
`general-requests-daily` (05:20 IST) closes resolved requests past the reopen window, then sends the 30-day alerts to
the Head of Department (`job_runs` `general-requests-daily`); no NAPIX call. Design manual-case-entry, round 4:
`entry-recheck` (05:40 IST) queues the due re-checks of cases entered by hand within the daily caps per court family
(`job_runs` `entry-recheck`; the worker makes the searches); `hearing-update-reminders` (07:30 IST) raises "Enter What
Happened" for a case entered by hand whose hearing date passed with nothing entered (`job_runs`
`hearing-update-reminders`); neither calls NAPIX. Round 6: `case-imports-abandon` (03:50 IST) closes as abandoned
a sheet of cases not applied within 7 days (`job_runs` `case-imports-abandon`); no NAPIX call. Design
show-business-new-hearings: `hearing-business` (21:30 IST) registers the new hearings and queues their due Show Business
asks (`job_runs` `hearing-business`); the worker makes the calls.
Run: `celery -A aslms.jobs.celery_app worker -B --concurrency 1` (the Compose `scheduler` service)."""

from __future__ import annotations

import logging
import os
import uuid
from datetime import UTC, datetime

from celery import Celery
from celery.schedules import crontab
from celery.signals import worker_ready

from aslms.core.clock import today_ist
from aslms.core.config import get_settings
from aslms.db.session import get_sessionmaker, session_scope
from aslms.domain.ops import JobRun, JobStatus
from aslms.integration.sourcetrace import connector_state, get_connector
from aslms.services import (
    alerts,
    case_dedupe,
    matching,
    next_dates,
    notifications,
    order_sections,
    schedules,
    sourcetrace_ingest,
    text_extract,
)
from aslms.services.mailer import get_mailer
from aslms.services.storage import LocalStore

log = logging.getLogger(__name__)
settings = get_settings()
app = Celery("aslms", broker=settings.redis_url or "redis://localhost:6379/0")
app.conf.update(
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_default_queue="aslms",
    worker_hijack_root_logger=False,
    beat_schedule={
        "masters-daily": {"task": "aslms.enqueue_masters", "schedule": crontab(hour=6, minute=0)},
        # design manual-case-entry, decision 27: the District Court masters and the other High Court seats' case types
        "masters-dc-weekly": {
            "task": "aslms.enqueue_dc_masters",
            "schedule": crontab(day_of_week="sunday", hour=4, minute=45),
        },
        # design court-data-freshness, decisions 8 and 14: the day rows plus the rechecks of held lists
        "lists-daily": {"task": "aslms.enqueue_morning_lists", "schedule": crontab(hour=6, minute=30)},
        "lists-evening": {"task": "aslms.enqueue_evening_lists", "schedule": crontab(hour=18, minute=30)},
        # decision 1: the monthly refresh of cases disposed within a year, a daily slice; decision 19: call-log purge
        "disposed-refresh": {
            "task": "aslms.enqueue_disposed_refresh",
            "schedule": crontab(hour=2, minute=30),
        },
        "napix-log-purge": {"task": "aslms.napix_log_purge", "schedule": crontab(hour=3, minute=45)},
        # design causelist-day-gap-sweep, decision 4: past days no collection has asked for; only enqueues
        "causelist-gap-sweep": {"task": "aslms.causelist_gap_sweep", "schedule": crontab(hour=4, minute=15)},
        "status-daily": {"task": "aslms.enqueue_daily_status", "schedule": crontab(hour=20, minute=0)},
        # design rolling-case-refresh, decision 8: follow-ups, then the 7-day refresh, claimed cases first
        "nightly-refresh": {"task": "aslms.enqueue_nightly_refresh", "schedule": crontab(hour=22, minute=0)},
        # design show-business-new-hearings, decision 6: the new hearings registered and their due asks queued (52);
        # the worker asks the court
        "hearing-business": {"task": "aslms.hearing_business", "schedule": crontab(hour=21, minute=30)},
        "weekly-sweep": {
            "task": "aslms.enqueue_weekly",
            "schedule": crontab(day_of_week="sunday", hour=2, minute=0),
        },
        "rescore-dirty": {"task": "aslms.rescore_if_dirty", "schedule": crontab(minute="*/15")},
        "extract-text": {"task": "aslms.extract_pending_text", "schedule": crontab(minute="*/5")},
        "next-dates-read": {"task": "aslms.next_dates_read", "schedule": crontab(minute="2-59/5")},
        # court orders read into their parts by rules (design order-sections, decision 23); no NAPIX call
        "order-sections": {"task": "aslms.order_sections_read", "schedule": crontab(minute="3-59/5")},
        # the readings of State Insights by rules (design state-insights, decisions 12 and 30); no NAPIX call
        "insights-refresh": {"task": "aslms.insights_refresh", "schedule": crontab(minute="4-59/10")},
        "insights-rebuild": {"task": "aslms.insights_rebuild", "schedule": crontab(hour=4, minute=45)},
        # the research index (design research-index, decision 30): new chunk sets, sheets and vectors after
        # `order-sections`; the daily reconcile after its 01:30 full check. No NAPIX call; nothing queued
        "research-index": {"task": "aslms.research_index", "schedule": crontab(minute="4-59/5")},
        "research-index-reconcile": {
            "task": "aslms.research_index_reconcile",
            "schedule": crontab(hour=1, minute=45),
        },
        "alerts-scan-events": {"task": "aslms.alerts_scan_events", "schedule": crontab(minute="*/5")},
        "alerts-sweep-dates": {"task": "aslms.alerts_sweep_dates", "schedule": crontab(minute=10)},
        "notifications-send": {"task": "aslms.notifications_send", "schedule": crontab(minute="*/2")},
        "digests-build": {"task": "aslms.digests_build", "schedule": crontab(hour=8, minute=0)},
        "sourcetrace-ingest": {"task": "aslms.sourcetrace_ingest", "schedule": crontab(minute="*/5")},
        "dedupe-sweep": {"task": "aslms.dedupe_sweep", "schedule": crontab(hour=3, minute=0)},
        # the background storing of capped advocate searches (design safety-fixes, decision 13); no NAPIX call
        "store-search-rows": {"task": "aslms.store_search_rows", "schedule": crontab(minute="*/2")},
        # department discovery (design department-discovery, decision 5): only enqueues; the worker fetches
        "discovery-weekly": {
            "task": "aslms.enqueue_discovery",
            "schedule": crontab(day_of_week="saturday", hour=2, minute=0),
        },
        # sign-in sessions (design session-timeout, decision 12): idle and limit ends with one audit row each
        "sessions-sweep": {"task": "aslms.sessions_sweep", "schedule": crontab(minute="1-59/5")},
        # general requests (design general-requests, decisions 23 and 27): the auto-close after the reopen window,
        # then the 30-day alerts to the Head of Department; no NAPIX call, nothing queued
        "general-requests-daily": {
            "task": "aslms.general_requests_daily",
            "schedule": crontab(hour=5, minute=20),
        },
        # cases entered by hand (design manual-case-entry, decisions 41 and 43): the due re-checks queued (the worker
        # searches), then the reminder to enter what happened at a passed hearing; neither calls NAPIX itself
        "entry-recheck": {"task": "aslms.entry_recheck", "schedule": crontab(hour=5, minute=40)},
        "hearing-update-reminders": {
            "task": "aslms.hearing_update_reminders",
            "schedule": crontab(hour=7, minute=30),
        },
        # bulk entry from a sheet (design manual-case-entry, decision 49): a sheet not applied in 7 days is abandoned
        "case-imports-abandon": {
            "task": "aslms.case_imports_abandon",
            "schedule": crontab(hour=3, minute=50),
        },
    },
)


PROCESS_STARTED_AT = datetime.now(UTC)


@worker_ready.connect
def on_worker_ready(**_kwargs) -> None:
    """Design deployment-checklist, decisions 5 and 18: in production the scheduler refuses a superuser connection; then
    its own `job_runs` rows left `running` from before this start are marked failed (`interrupted`); then the daily
    cycle's catch-up is dispatched once (design causelist-day-gap-sweep, decision 5)."""
    from aslms.services.db_guard import refuse_superuser
    from aslms.services.job_repair import SCHEDULER_JOBS, repair_at_start

    try:
        refuse_superuser(settings.database_url_sync, is_prod=settings.is_prod)
    except SystemExit:
        # Celery's signal dispatch would swallow or delay the exit; the refusal is already logged
        os._exit(1)
    repair_at_start(get_sessionmaker(), SCHEDULER_JOBS, PROCESS_STARTED_AT, "scheduler")
    dispatch_catchup()


def dispatch_catchup() -> bool:
    """Best effort: a broker error is logged and the next 06:30 / 18:30 run catches up."""
    try:
        app.send_task("aslms.lists_catchup", retry=False)
        return True
    except Exception as exc:  # noqa: BLE001 — never fatal at start-up
        log.warning("lists catch-up not dispatched at scheduler start: %s", exc.__class__.__name__)
        return False


@app.task(name="aslms.enqueue_masters")
def enqueue_masters() -> bool:
    with session_scope() as s:
        return schedules.enqueue_masters(s)


@app.task(name="aslms.enqueue_dc_masters")
def enqueue_dc_masters() -> dict[str, int]:
    with session_scope() as s:
        return schedules.enqueue_dc_masters(s, settings)


@app.task(name="aslms.enqueue_daily_lists")
def enqueue_daily_lists() -> int:
    with session_scope() as s:
        return schedules.enqueue_daily_lists(s)


@app.task(name="aslms.enqueue_morning_lists")
def enqueue_morning_lists() -> dict[str, int]:
    """06:30 IST: the three list days, and today's recheck while CAUSELIST_RECHECK_MORNING is on."""
    with session_scope() as s:
        return schedules.enqueue_morning_lists(s, settings=settings)


@app.task(name="aslms.enqueue_evening_lists")
def enqueue_evening_lists() -> dict[str, int]:
    """18:30 IST: the three list days and the rechecks of today's and tomorrow's held lists."""
    with session_scope() as s:
        return schedules.enqueue_evening_lists(s, settings=settings)


@app.task(name="aslms.enqueue_disposed_refresh")
def enqueue_disposed_refresh() -> dict[str, int]:
    """02:30 IST: dossier rows for the disposed cases due their monthly refresh; a `job_runs` row `disposed-refresh`."""
    with session_scope() as s:
        return schedules.run_disposed_refresh(s, settings)


@app.task(name="aslms.causelist_gap_sweep")
def causelist_gap_sweep() -> dict:
    """04:15 IST: every missing cause-list day of the collection period to yesterday queued (recent days in the daily
    lane, older in the load lane); one `job_runs` row `causelist-gap-sweep`; no audit row, no NAPIX call."""
    from aslms.services import causelist_gaps

    with session_scope() as s:
        return causelist_gaps.run_sweep(s, settings, trigger="nightly")


@app.task(name="aslms.lists_catchup")
def lists_catchup() -> dict:
    """Dispatched once at each scheduler start: the missing days from today − CAUSELIST_CATCHUP_DAYS to tomorrow;
    `job_runs` `lists-catchup` when a day was queued. No NAPIX call."""
    from aslms.services import causelist_gaps

    with session_scope() as s:
        out = causelist_gaps.catch_up(s, settings, trigger="start")
    return {**out, "from": str(out["from"]), "to": str(out["to"]), "queued": [str(d) for d in out["queued"]]}


@app.task(name="aslms.napix_log_purge")
def napix_log_purge() -> dict:
    """03:45 IST: call-log rows older than NAPIX_CALL_LOG_KEEP_DAYS deleted in batches; `job_runs` `napix-log-purge`
    and, when rows were deleted, an `audit_log` row `napix.call_log_purged`. No NAPIX call."""
    from aslms.services import retention

    return retention.purge_call_log(get_sessionmaker(), settings).as_dict()


@app.task(name="aslms.sessions_sweep")
def sessions_sweep() -> dict[str, int]:
    """Every 5 minutes (minute 1, 6, 11 ...): sessions past their idle time or their hard limit end once each, at
    the moment they lapsed, with `auth.signed_out_idle` / `auth.session_limit` audit rows (design session-timeout,
    decision 12). Writes only `user_sessions` and `audit_log`; no queue item, no NAPIX call; idempotent."""
    from aslms.services import sessions

    with session_scope() as s:
        return sessions.sweep(s, settings)


@app.task(name="aslms.enqueue_daily_status")
def enqueue_daily_status() -> int:
    with session_scope() as s:
        return schedules.enqueue_daily_status(s)


@app.task(name="aslms.enqueue_nightly_refresh")
def enqueue_nightly_refresh() -> dict:
    """22:00 IST: the hearing follow-ups, then the 7-day refresh of the cases not disposed, claimed cases first; one
    `job_runs` row `nightly-refresh`; no audit row, no NAPIX call (design rolling-case-refresh, decision 8)."""
    with session_scope() as s:
        return schedules.run_nightly_refresh(s, settings)


@app.task(name="aslms.hearing_business")
def hearing_business_job() -> dict:
    """21:30 IST (design show-business-new-hearings, decision 6): the new hearings registered and the due Show Business
    asks queued at 52, at most HEARING_BUSINESS_DAILY_MAX; one `job_runs` row `hearing-business`; no audit row, no
    NAPIX call here (the worker asks)."""
    with session_scope() as s:
        return schedules.run_hearing_business(s, settings)


@app.task(name="aslms.enqueue_weekly")
def enqueue_weekly() -> dict[str, int]:
    """Sunday 02:00 IST: the first fetches of cases never fully fetched and the retry of order PDFs not published."""
    with session_scope() as s:
        return schedules.enqueue_weekly(s)


@app.task(name="aslms.enqueue_discovery")
def enqueue_discovery() -> dict[str, int]:
    """The weekly discovery sweep: every active term, registration years 2025 to the current year (owner's decision
    of 14 Oct 2026). Only queues `party_search` rows in the discovery lane."""
    from aslms.services import discovery

    with session_scope() as s:
        return discovery.enqueue_weekly(s)


@app.task(name="aslms.rescore_if_dirty")
def rescore_if_dirty() -> dict | None:
    """Rescores every case when a rule, an office or the scoring settings changed since the last succeeded
    `rescore` run; None when nothing changed or a rescore is already running (design list-search, decision 41).
    A rule changed during the run dispatches this task once more."""
    report = matching.rescore_if_dirty(
        get_sessionmaker(), dispatch=lambda: app.send_task("aslms.rescore_if_dirty", retry=False)
    )
    return report.as_dict() if report is not None else None


@app.task(name="aslms.extract_pending_text")
def extract_pending_text() -> dict:
    """A batch of pending documents (`FOR UPDATE SKIP LOCKED`), recorded as a `job_runs` row."""
    store = LocalStore(settings.storage_dir)
    with session_scope() as s:
        run = JobRun(job="extract_text", run_date=today_ist())
        s.add(run)
        s.flush()
        try:
            counters = text_extract.extract_pending(s, store, batch=settings.text_extract_batch)
        except Exception as exc:  # noqa: BLE001 — recorded on the run, then re-raised for the worker log
            run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
            s.flush()
            raise
        run.counters = counters
        run.status = JobStatus.PARTIAL if counters.get("failed") else JobStatus.SUCCEEDED
        run.finished_at = datetime.now(UTC)
        return counters


@app.task(name="aslms.next_dates_read")
def next_dates_read() -> dict:
    """Next dates read from stored orders (design next-date-extraction, "Jobs"): one `job_runs` row, `partial` when an
    order failed (recorded in `source_failures`, kind `next_date_read`)."""
    with session_scope() as s:
        return next_dates.run_job(s, cfg=next_dates.NextDateConfig.from_settings(settings))


@app.task(name="aslms.order_sections_read")
def order_sections_read() -> dict:
    """Court orders read into their parts by rules (design order-sections, "Jobs"): one `job_runs` row
    `order_sections`, `partial` when an order failed (recorded in `source_failures`, kind `order_parse`). No NAPIX,
    SourceTrace or model call; no `fetch_queue` row."""
    with session_scope() as s:
        return order_sections.run_job(s, cfg=settings)


@app.task(name="aslms.insights_refresh")
def insights_refresh() -> dict | None:
    """The readings of State Insights (design state-insights, decision 12): at most INSIGHTS_REFRESH_BATCH dirty cases,
    then the department attribution again when a mapping or an office changed; one run at a time (None when another
    holds the lock); one `job_runs` row `insights-refresh`. Also dispatched after a counsel-code or cause-title-name
    save. No NAPIX, SourceTrace or model call; no audit row. After the commit, and whether or not the refresh ran (a
    run holding the lock leaves its marks), the drain scores every case whose fact row carries a rescore mark (design
    cause-title-signal-review-advisories, decision 12); `rescored` is its case count. The seed case-type lines are placed
    in a short committed transaction before the build (`run_refresh`, design state-insights-followups, decision 2)."""
    from aslms.services import insights_facts

    report = insights_facts.run_refresh(get_sessionmaker(), batch=settings.insights_refresh_batch)
    rescored = insights_facts.rescore_marked(get_sessionmaker()).cases
    if report is None:
        return None
    report.rescored = rescored
    return report.as_dict()


@app.task(name="aslms.research_index")
def research_index_job() -> dict:
    """The research index (design research-index, "Jobs"): chunk sets for new readings, orphan sets retired, changed
    case sheets, then embedding newest first through the local model within RESEARCH_JOB_SECONDS; returns at once when
    RESEARCH_INDEX_ENABLED is false. One `job_runs` row `research_index`. No NAPIX call, no `fetch_queue` row, no audit
    row."""
    from aslms.services import research_embed

    return research_embed.scheduled_run(settings, get_sessionmaker())


@app.task(name="aslms.research_index_reconcile")
def research_index_reconcile() -> dict:
    """01:45 IST: every current key and case sheet compared, vectors no chunk uses retired, and the open
    `research_embed` failures retried (design research-index, decisions 30 and 34). One `job_runs` row
    `research_index_reconcile`."""
    from aslms.services import research_embed

    return research_embed.scheduled_reconcile(settings, get_sessionmaker())


@app.task(name="aslms.insights_rebuild")
def insights_rebuild() -> dict:
    """04:45 IST: every fact row rebuilt in batches of INSIGHTS_REFRESH_BATCH, each its own transaction, then the
    categories discovered; one `job_runs` row `insights-rebuild` (design state-insights, decision 12)."""
    from aslms.services import insights_facts

    return insights_facts.rebuild(get_sessionmaker(), batch=settings.insights_refresh_batch).as_dict()


@app.task(name="aslms.extract_document_text")
def extract_document_text(document_id: str) -> dict:
    """One document, dispatched after an upload commits (best effort; the sweep is the safety net)."""
    store = LocalStore(settings.storage_dir)
    with session_scope() as s:
        return text_extract.extract_pending(s, store, batch=1, document_id=uuid.UUID(document_id))


@app.task(name="aslms.store_search_rows")
def store_search_rows() -> dict:
    """Claims `search_rows` queue rows (at most 50 per run, one transaction each) and stores the advocate-search rows
    of each kept response that are not held yet; failures go on the queue's retry ladder."""
    from aslms.services import court_search

    return court_search.run_store_search_rows(get_sessionmaker(), limit=50)


@app.task(name="aslms.dedupe_sweep")
def dedupe_sweep() -> dict:
    """Decision 16: merge provisional rows into the row holding their CNR, link the court's duplicates, list the
    rest for review; one `job_runs` row with the counters and one `data_load.dedupe_scan` audit row (system)."""
    from aslms.services.audit import Actor, write_audit

    with session_scope() as s:
        run = JobRun(job="dedupe-sweep", run_date=today_ist())
        s.add(run)
        s.flush()
        try:
            report = case_dedupe.sweep(s, actor=Actor.system("dedupe-sweep"))
        except Exception as exc:  # noqa: BLE001 — recorded on the run, then re-raised for the worker log
            run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
            s.flush()
            raise
        counters = report.counts()
        write_audit(
            s,
            Actor.system("dedupe-sweep"),
            "data_load.dedupe_scan",
            "cases",
            None,
            after={**counters, "dry_run": False},
        )
        run.counters = counters
        run.status = JobStatus.SUCCEEDED
        run.finished_at = datetime.now(UTC)
        return counters


# ------------------------------------------------------------------------------------------------ alerts


def _dispatch_sender(counters: dict) -> None:
    """After a scan or sweep that queued e-mail, send at once (best effort; the 2-minute beat is the net)."""
    if counters.get("notifications"):
        try:
            notifications_send.delay()
        except Exception:  # noqa: BLE001 — no broker reachable: the beat entry sends later
            pass


@app.task(name="aslms.general_requests_daily")
def general_requests_daily() -> dict:
    """Design general-requests, decisions 23 and 27 (05:20 IST): resolved requests past the reopen window close
    themselves, then requests open past the head-alert days alert their Head of Department once; one `job_runs` row
    `general-requests-daily` with both counter sets. Each request is committed on its own."""
    from aslms.services import general_requests

    with session_scope() as s:
        counters = general_requests.run_daily(s, settings=settings, commit=s.commit)
    _dispatch_sender({"notifications": counters["head_alerts"].get("alerted", 0)})
    return counters


@app.task(name="aslms.entry_recheck")
def entry_recheck_job() -> dict:
    """05:40 IST (design manual-case-entry, decision 41): the due re-checks queued, the oldest first, at most
    ENTRY_RECHECK_DAILY_MAX_HC / _DC per family; one `job_runs` row `entry-recheck`. No NAPIX call here."""
    from aslms.services import entry_recheck

    with session_scope() as s:
        return entry_recheck.run_job(s, settings)


@app.task(name="aslms.hearing_update_reminders")
def hearing_update_reminders() -> dict:
    """07:30 IST (design manual-case-entry, decision 43): "Enter What Happened" for a case entered by hand whose
    hearing date passed with no update; one `job_runs` row `hearing-update-reminders`. No NAPIX call."""
    from aslms.services import hearing_reminders

    with session_scope() as s:
        counters = hearing_reminders.run_job(s)
    _dispatch_sender(counters)
    return counters


@app.task(name="aslms.case_imports_abandon")
def case_imports_abandon() -> dict:
    """03:50 IST (design manual-case-entry, decision 49): a sheet of cases not applied within 7 days becomes
    abandoned; one `job_runs` row `case-imports-abandon`. No NAPIX call."""
    from aslms.services import case_import

    with session_scope() as s:
        return case_import.run_job(s)


@app.task(name="aslms.alerts_scan_events")
def alerts_scan_events() -> dict:
    """The event scan (design alerts-notifications, decision 2): new events in the window become alerts."""
    with session_scope() as s:
        counters = alerts.scan_events(s, config=alerts.AlertConfig.from_settings(settings))
    _dispatch_sender(counters)
    return counters


@app.task(name="aslms.alerts_sweep_dates")
def alerts_sweep_dates() -> dict:
    """The date sweep (decisions 6, 10, 11): hearing, compliance and request alerts, and the closures."""
    with session_scope() as s:
        counters = alerts.sweep_dates(s, config=alerts.AlertConfig.from_settings(settings))
    _dispatch_sender(counters)
    return counters


@app.task(name="aslms.notifications_send")
def notifications_send() -> dict:
    """Queued and due-for-retry e-mail notifications and digests through the configured mailer."""
    mailer = get_mailer(settings)
    with session_scope() as s:
        return notifications.send_pending(
            s,
            mailer,
            batch=settings.notify_batch,
            max_attempts=settings.notify_max_attempts,
            portal_base_url=settings.portal_base_url,
        )


@app.task(name="aslms.digests_build")
def digests_build() -> dict:
    """The 08:00 IST digest rows, then the sender."""
    with session_scope() as s:
        counters = notifications.build_digests(s, portal_base_url=settings.portal_base_url)
    if counters.get("built"):
        try:
            notifications_send.delay()
        except Exception:  # noqa: BLE001
            pass
    return counters


# ------------------------------------------------------------------------------------------------ SourceTrace


@app.task(name="aslms.sourcetrace_ingest")
def sourcetrace_ingest_task() -> dict:
    """Decision 15: nothing runs until a real connector exists (`{"state": ...}`, no `job_runs` row); then at most
    `SOURCETRACE_BATCH` documents within `SOURCETRACE_RUN_SECONDS`, recorded as a `job_runs` row."""
    state = connector_state(settings)
    if state != "ready":
        if state == "not_implemented":
            log.warning(
                "sourcetrace-ingest: SOURCETRACE_ENABLED is set but no connector exists; nothing sent"
            )
        return {"state": state}
    connector = get_connector(settings)
    if connector is None:
        return {"state": state}
    return sourcetrace_ingest.run(
        get_sessionmaker(),
        connector,
        LocalStore(settings.storage_dir),
        sourcetrace_ingest.IngestConfig.from_settings(settings),
    )
