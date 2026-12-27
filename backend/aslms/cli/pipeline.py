"""Pipeline commands: `load`, `queue-run`, `queue-status`, `queue-retry-failed`, `sync-masters`, `refetch-date`,
`refetch-case`."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

import typer
from rich import print as rprint
from rich.table import Table

from aslms.core.config import get_settings
from aslms.db.session import get_sessionmaker, session_scope
from aslms.domain.ops import FetchKind, FetchLane
from aslms.services import queue
from aslms.services.napix_store import NapixRecorder
from aslms.services.runner import claim_kinds, enqueue_days, open_hc, run_queue


def _date(s: str) -> date:
    for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            return (
                date.fromisoformat(s) if fmt == "%Y-%m-%d" else date(int(s[6:10]), int(s[3:5]), int(s[0:2]))
            )
        except ValueError:
            continue
    raise typer.BadParameter(f"not a date: {s}")


def load(
    from_date: str = typer.Option(..., "--from", help="first list date (YYYY-MM-DD)"),
    to_date: str | None = typer.Option(None, "--to", help="last list date (default: today)"),
    requeue: bool = typer.Option(False, "--requeue", help="re-run days already done"),
) -> None:
    """Enqueue one cause-list day per calendar day; `queue-run` does the fetching. Days up to yesterday go through
    the data-load service as the backdated load (design `data-load-console`, decision 9: held days are skipped, or
    fetched again with `--requeue`; audited `data_load.started`); today and later belong to the daily cycle."""
    from aslms.services import data_load
    from aslms.services.reporting_common import today_ist

    start, end = _date(from_date), _date(to_date) if to_date else today_ist()
    today = today_ist()
    yesterday = today - timedelta(days=1)
    with session_scope() as s:
        actor, member = _cli_actor(s)
        loaded = None
        if start <= yesterday:
            try:
                loaded = data_load.start(
                    s,
                    actor,
                    member,
                    start,
                    min(end, yesterday),
                    "refetch" if requeue else "skip",
                    today=today,
                )
            except (data_load.LoadInputError, data_load.LoadConflict) as exc:
                raise typer.BadParameter(f"{exc.code}: {exc}") from exc
        daily = 0
        if end >= today:
            daily = enqueue_days(s, max(start, today), end, requeue=requeue, lane=FetchLane.DAILY)
        if loaded is None:
            queue.enqueue(s, FetchKind.MASTERS, "all", queue.PRIORITY["masters"], requeue=True)
    if loaded is not None:
        rprint(f"[green]backdated load {start} → {min(end, yesterday)}: {loaded.as_dict()}[/green]")
    if daily:
        rprint(f"[green]queued {daily} days of the daily cycle[/green]")


def queue_run(
    max_items: int | None = typer.Option(None, "--max-items", help="stop after this many rows"),
    kinds: list[str] | None = typer.Option(
        None, "--kind", help="only these kinds (masters, causelist_day, dossier, …)"
    ),
) -> None:
    """Pull queue rows in priority order until the queue is empty or the rate budget is spent."""
    ks = [FetchKind(k) for k in kinds] if kinds else None
    s = get_settings()
    if not s.napix_configured:
        rprint("[yellow]NAPIX_ENABLED is off: only website cause-list days can run[/yellow]")
    report = run_queue(get_sessionmaker(), max_items=max_items, kinds=ks, settings=s)
    rprint(
        f"processed {report.processed}: done {report.done}, skipped {report.skipped}, failed {report.failed}; "
        f"NAPIX calls {report.calls}; stopped: {report.stopped_reason}"
    )


def queue_status() -> None:
    """Rows per kind and status."""
    with session_scope() as s:
        rows = queue.status_counts(s)
    table = Table("kind", "status", "rows")
    for k, st, c in rows:
        table.add_row(k, st, str(c))
    rprint(table)


def queue_retry_failed(
    kind: str = typer.Option(..., "--kind", help="the queue kind: dossier, status_batch, order_pdf, …"),
    lane: str | None = typer.Option(None, "--lane", help="only this lane: request, daily, discovery or load"),
) -> None:
    """Every `failed` row of one kind (of one lane when given) back to `pending` with zero attempts; one audited
    `napix.queue_retry_failed` row with the count (design `safety-fixes`, decision 11)."""
    from aslms.services import napix_admin

    try:
        fk = FetchKind(kind)
        fl = FetchLane(lane) if lane else None
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    with session_scope() as s:
        actor, member = _cli_actor(s)
        n = napix_admin.retry_failed(s, actor, member, fk, fl)
    rprint(f"retried {n} failed {fk.value} row(s)" + (f" in lane {fl.value}" if fl else ""))


def sync_masters_cmd() -> None:
    """Fetch the five NAPIX masters now (about five calls)."""
    from aslms.services.masters import sync_masters

    settings = get_settings()
    if not settings.napix_configured:
        raise typer.BadParameter("NAPIX is off or not configured")

    async def go() -> None:
        client, hc = open_hc(settings)
        rec = NapixRecorder()
        client.on_call = rec.on_call
        async with client:
            with session_scope() as s:
                rep = await sync_masters(s, hc)
                rec.flush(s)
        for master, c in rep.counts.items():
            rprint(
                f"  {master:<10} rows {c['rows']:>5}  +{c['inserted']}  ~{c['updated']}  -{c['deactivated']}"
            )
        for error in rep.errors:
            rprint(f"  [red]{error}[/red]")

    asyncio.run(go())


def _cli_actor(session):
    """The single active super admin acting through its super-admin membership (design `audit-screens`, decision
    11), or the `system` actor before one exists."""
    from aslms.cli.users import _actor
    from aslms.services import access

    actor, user = _actor(session)
    member = access.super_admin_member(session, user) if user is not None else None
    return actor, member


def refetch_date(
    list_date: str = typer.Argument(..., help="YYYY-MM-DD"),
    force: bool = typer.Option(False, "--force", help="queue a day already held anyway"),
    recheck: bool = typer.Option(
        False,
        "--recheck",
        help="recheck the held NAPIX lists of the date (yesterday to tomorrow) for corrections",
    ),
) -> None:
    """Queue a cause-list day again at top priority (audited `napix.refetch_requested`); a day already held needs
    `--force`. With `--recheck`, queue a `causelist_recheck` of the date instead: Show Cause List again for its held
    lists, to pick up a corrected list (design court-data-freshness, decision 16)."""
    from aslms.services import napix_admin

    d = _date(list_date)
    with session_scope() as s:
        actor, member = _cli_actor(s)
        try:
            state = napix_admin.refetch_day(s, actor, member, d, get_settings(), force=force, recheck=recheck)
        except (napix_admin.AdminInputError, napix_admin.AdminConflict) as exc:
            raise typer.BadParameter(f"{exc.code}: {exc}") from exc
    rprint(f"queued {d} ({state['status']}, priority {state['priority']})")


def refetch_case(
    ref: str = typer.Argument(..., help="the case: CNR, ref_no or id"),
    force: bool = typer.Option(False, "--force", help="queue a case whose details are held anyway"),
) -> None:
    """Queue a dossier fetch for one case at the "now" priority 3, carried out at once (audited
    `napix.refetch_requested`); a case whose details are held needs `--force`."""
    from aslms.services import napix_admin
    from aslms.services.cases import CaseNotFound, resolve_case_ref

    with session_scope() as s:
        actor, member = _cli_actor(s)
        try:
            case = resolve_case_ref(s, ref)
            state = napix_admin.refetch_case(s, actor, member, case, get_settings(), force=force)
        except CaseNotFound as exc:
            raise typer.BadParameter(f"no such case {ref}; search the court for a new one") from exc
        except napix_admin.AdminConflict as exc:
            raise typer.BadParameter(f"{exc.code}: {exc}") from exc
    rprint(f"queued dossier {state['ref']} ({state['status']}, priority {state['priority']})")


def worker_wait(report, idle_seconds: int, now: datetime | None = None) -> tuple[float | None, str | None]:
    """How long the worker sleeps after a pass, and the line it prints (design `napix-window`, decision 4): until
    `resume_at` (at least 5 s) when the bands stopped the pass, capped by the idle time when only the load lane was
    blocked; the idle time when nothing ran; no sleep otherwise. A pass stopped on a run of gateway faults prints the
    fault line (design `safety-fixes`, decision 8). UTC-aware throughout, printed in IST."""
    from aslms.services.audit_search import to_ist

    now = now or datetime.now(UTC)
    if report.resume_at is not None:
        wait = max(5.0, (report.resume_at - now).total_seconds())
        if getattr(report, "fault_pause", False):
            return wait, (
                f"gateway fault: pausing until about {to_ist(report.resume_at):%H:%M:%S} IST ({int(wait)} s); "
                "the failed rows wait on the retry ladder"
            )
        if report.load_only:
            wait = min(wait, float(idle_seconds))
        window = report.window
        if window is not None and window.status == "current" and window.next_reset_at is not None:
            line = (
                f"waiting for the window reset at about {to_ist(window.next_reset_at):%H:%M:%S} IST "
                f"(+{window.margin} s)"
            )
        else:
            line = f"reset overdue: probing in {int(wait)} s"
        if report.load_only:
            line += f"; the daily cycle and requests may run meanwhile (next pass in {int(wait)} s)"
        return wait, line
    if report.processed == 0:
        return float(idle_seconds), None
    return None, None


NOW_POLL_SECONDS = 2


def nap(
    wait: float,
    wake=None,
    *,
    sleep=None,
    slice_seconds: float = NOW_POLL_SECONDS,
) -> float:
    """Sleep `wait` seconds in slices of `NOW_POLL_SECONDS`, returning early when `wake()` is true (design
    `data-collection-redesign`, decision 24: the worker wakes within 2 s for a "now" row). Without `wake` one sleep.
    Returns the seconds slept."""
    import time

    sleep = sleep or time.sleep
    if wake is None:
        sleep(wait)
        return wait
    slept = 0.0
    while slept < wait:
        step = min(slice_seconds, wait - slept)
        sleep(step)
        slept += step
        if slept < wait and wake():
            break
    return slept


def has_now_check(factory, kinds=None):
    """`queue.has_now` for `kinds` (those the pass can claim, `runner.claim_kinds`) in a session of its own; an error
    reads as false (the sleep goes on)."""

    def check() -> bool:
        try:
            with factory() as s:
                return queue.has_now(s, kinds)
        except Exception:  # noqa: BLE001 — a failed probe of the queue never ends the worker
            return False

    return check


def queue_worker(
    idle_seconds: int = typer.Option(60, "--idle", help="sleep this long when the queue is empty"),
    max_items: int | None = typer.Option(None, "--max-items", help="rows per pass (default: unlimited)"),
    slot: Annotated[
        str,
        typer.Option(
            "--slot",
            help="main (every kind; the `worker` service) or second (never a status batch; `worker2`)",
        ),
    ] = "main",
) -> None:
    """Run the queue continuously (the Compose `worker` and `worker2` services): pass after pass, sleeping when the
    queue is empty and, when the gateway budget is spent, until the detected window's expected reset plus the margin
    (or the next probe while the reset is late), never until a clock hour (design `napix-window`). `--slot second`
    claims every NAPIX kind except `status_batch` and writes `queue-run-second` passes (design `rolling-case-refresh`,
    decisions 16 and 18); any other slot than `main` or `second` exits 2."""
    import time

    from aslms.services.audit_search import to_ist
    from aslms.services.db_guard import refuse_superuser
    from aslms.services.job_repair import WORKER2_JOBS, WORKER_JOBS, repair_at_start
    from aslms.services.runner import SLOT_KINDS, slot_job

    if slot not in SLOT_KINDS:
        rprint(f"[red]unknown slot {slot!r}: use main or second[/red]")
        raise typer.Exit(2)
    job = slot_job(slot)
    settings = get_settings()
    kinds = claim_kinds(settings, SLOT_KINDS[slot]) if SLOT_KINDS[slot] is not None else None
    started = datetime.now(UTC)
    # design deployment-checklist, decisions 5 and 18: never as a superuser in production; this slot's own
    # `running` rows from before this start were interrupted (never the other slot's)
    refuse_superuser(settings.database_url_sync, is_prod=settings.is_prod)
    factory = get_sessionmaker()
    own = WORKER_JOBS if slot == "main" else WORKER2_JOBS
    repaired = repair_at_start(
        factory, own, started, "queue-worker" if slot == "main" else "queue-worker-second"
    )
    if repaired:
        rprint(f"[yellow]{repaired} interrupted {job} row(s) marked failed[/yellow]")
    rprint(f"queue worker started (slot {slot}, NAPIX {'on' if settings.napix_configured else 'off'})")
    while True:
        try:
            report = run_queue(factory, max_items=max_items, kinds=kinds, settings=settings, job=job)
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # noqa: BLE001 — logged, then the loop continues
            rprint(f"[red]pass failed: {exc.__class__.__name__}: {str(exc)[:300]}[/red]")
            time.sleep(idle_seconds)
            continue
        rprint(
            f"{to_ist(datetime.now(UTC)):%H:%M:%S} IST pass: {report.processed} rows (done {report.done}, skipped "
            f"{report.skipped}, failed {report.failed}), {report.calls} calls, {report.probes} probes; "
            f"{report.stopped_reason}"
        )
        wait, line = worker_wait(report, idle_seconds)
        if line:
            rprint(line)
        if wait:
            # a person's "now" request wakes the worker within 2 s, unless the court's limit, a fault pause or a
            # failed probe holds every row
            # only for the kinds a pass can claim: with the gateway off a "now" dossier must not wake it every 2 s
            wake = has_now_check(factory, claim_kinds(settings, kinds)) if report.now_may_wake() else None
            nap(wait, wake)


def daily_cycle(
    what: str = typer.Argument(
        "all", help="all | masters | lists | status | nightly | hearing-business | weekly | disposed"
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="nightly and hearing-business only: print the counts and write nothing"
    ),
) -> None:
    """Enqueue what the scheduler would (for a manual run or a test). `disposed` queues the monthly dossiers of the
    cases disposed within a year that are due (design court-data-freshness, decision 3; not part of `all`).
    `nightly` queues what the 22:00 job queues, with its `job_runs` row (design rolling-case-refresh, decision 21);
    `--dry-run` prints its counts and writes nothing. `hearing-business` does what the 21:30 job does (design
    show-business-new-hearings, decision 13): ends the checks more than 14 days past their hearing (`expired`, row 345),
    registers the new hearings and queues their due Show Business asks, with its `job_runs` row; `--dry-run` prints the
    counts and writes nothing. No audit row."""
    from aslms.services import schedules
    from aslms.services.tracking import enqueue_disposed_refresh, enqueue_nightly_refresh

    if dry_run and what not in ("nightly", "hearing-business"):
        raise typer.BadParameter("--dry-run is for nightly and hearing-business only")
    if what == "hearing-business":
        with session_scope() as s:
            out = schedules.run_hearing_business(s, dry_run=dry_run)
            if dry_run:
                s.rollback()
        rprint({"hearing_business": out})
        return
    if what == "nightly" and dry_run:
        with session_scope() as s:
            out = enqueue_nightly_refresh(s, dry_run=True)
            s.rollback()
        rprint({"nightly": out})
        return
    with session_scope() as s:
        out = {}
        if what in ("all", "masters"):
            out["masters"] = schedules.enqueue_masters(s)
        if what in ("all", "lists"):
            out["lists"] = schedules.enqueue_daily_lists(s)
        if what in ("all", "status"):
            out["status_batches"] = schedules.enqueue_daily_status(s)
        if what == "weekly":
            out["weekly"] = schedules.enqueue_weekly(s)
        if what == "disposed":
            out["disposed"] = enqueue_disposed_refresh(s)
        if what == "nightly":
            out["nightly"] = schedules.run_nightly_refresh(s)
    rprint(out)
