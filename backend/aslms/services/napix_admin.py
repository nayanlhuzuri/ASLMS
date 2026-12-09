"""The data-health buttons (design `audit-screens`, decisions 8-11): masters sync, re-fetch a cause-list day, a case
or an order PDF, retry a failed queue row or every failed row of a kind, and the one live connectivity check.

- **The buttons enqueue; the API never fetches** (decision 8). Each writes or revives a `fetch_queue` row through
  `queue.enqueue` and returns its state; the worker does the calls within its budget and reserve. Enqueuing while
  the switch is off is allowed (the row waits; nothing is lost).
- **Functions**: masters (sync, retry of `masters` rows) need `admin.masters_sync`; the other kinds
  `admin.napix_refetch`; the check either of them. A re-fetch of a case or an order needs the case visible.
- **Never a made-up identifier**: a case with neither a CNR nor a printed number answers `no_reference`.
- **Lanes and the warning** (design `data-load-console`, decision 12): every button queues in the `request` lane, at
  the "now" priority `NOW_ONE` (design `data-collection-redesign`, decisions 28-29: carried out at once, outside the
  reserve bands); the answer carries `request_id`, the audit row that is the request's record.
  Re-fetching a day already held (done with lists stored, or skipped) or a case with details answers 409
  `already_held` unless `force`; a stored order PDF keeps answering `already_stored` (no `force`).
- **Audit** (decision 11): one row per button (`napix.masters_sync_requested`, `napix.refetch_requested`,
  `napix.queue_retry`, `napix.queue_retry_failed`, `napix.health_checked`); no event, no alert.
- **The check** (decision 10) is the only NAPIX call here, through the integration layer with a `NapixRecorder`:
  one Overview call, refused without a call when the switch is off, a check ran within
  `NAPIX_HEALTH_CHECK_MIN_SECONDS`, or the detected District Court window's remaining quota is below
  `NAPIX_DC_SEARCH_FLOOR` (design `napix-window`, decision 6; Overview counts against the District Court allowance
  since row 302). Only Overview calls without a `job_run_id` count as checks: the runner's window
  probes carry their pass's id. The payload is never returned or stored in the audit row. The check takes the
  Connection test's advisory lock `napix-api-test:overview` (409 `check_running`) and looks at the guard once more;
  its call rows and its audit row are committed in sessions of their own as soon as each is known (design
  `api-health-checker-followups`, decisions 3 and 7).
- **Who** (design `napix-window`, decision 9): the check's calls carry the caller's id; the rows a button queues
  carry the acting person as `requested_by` (NULL for the `system` actor); `retry-failed` sets none."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker
from uuid6 import uuid7

from aslms.core.config import Settings
from aslms.core.errors import IntegrationError
from aslms.domain.cases import Case, FirstSeenSource
from aslms.domain.courts import Court
from aslms.domain.documents import DownloadStatus, Order
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, FetchStatus, NapixCallLog
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.integration.napix.client import NapixClient
from aslms.integration.napix.hc import NapixHighCourt
from aslms.services import access, audit, napix_window, queue
from aslms.services.access import Forbidden, Member
from aslms.services.audit import Actor, write_audit
from aslms.services.audit_search import to_ist
from aslms.services.data_health import OVERVIEW_API
from aslms.services.load_policy import NOW_BULK, NOW_ONE
from aslms.services.napix_store import NapixRecorder
from aslms.services.orders import order_ref
from aslms.services.reporting_common import today_ist
from aslms.services.visibility import require_visible

# decision 9: a person's request runs ahead of new dossiers (40), sweeps (50) and history (60), behind today's lists
REQUEST_PRIORITY = 30
RETRYABLE = (FetchStatus.FAILED, FetchStatus.SKIPPED)


class AdminInputError(ValueError):
    """Bad input (HTTP 400), e.g. `date_in_future`."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class AdminConflict(Exception):
    """The state does not allow the button (HTTP 409); `extra` goes into the error body."""

    code = "conflict"

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.extra = extra


class Merged(AdminConflict):
    code = "merged"


class NoReference(AdminConflict):
    code = "no_reference"


class ManualEntry(NoReference):
    """A case entered by hand and not yet linked to a court record (design manual-case-entry, decision 37): its typed
    number is never fetched as if the court had printed it, so nothing is queued for it."""

    code = "manual_entry"


def is_manual_entry(case: Case) -> bool:
    """A case entered by hand that holds no court CNR yet (design manual-case-entry, decisions 35 and 37)."""
    return case.first_seen_source == FirstSeenSource.MANUAL and case.cnr is None


class AlreadyStored(AdminConflict):
    code = "already_stored"


class AlreadyHeld(AdminConflict):
    """The data is already in the database; the caller may send `force` (design `data-load-console`, decision 12)."""

    code = "already_held"


class NotRetryable(AdminConflict):
    code = "not_retryable"


class AdminNotFound(LookupError):
    """No such queue row or order of that case (HTTP 404)."""


class CheckRefused(Exception):
    """The connectivity check was refused before any call: `napix_off` or `check_running` (409: a connectivity check
    or a test of the connection is running), `check_too_soon` or `napix_budget` (429 with `retry_after`)."""

    def __init__(self, code: str, message: str, http_status: int, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.code, self.http_status, self.retry_after = code, http_status, retry_after


@dataclass
class CheckOutcome:
    ok: bool
    called_at: datetime
    http_status: int | None
    napix_status: int | None
    error_family: str | None
    duration_ms: int
    token_verified: bool | None
    remaining: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "called_at": to_ist(self.called_at),
            "http_status": self.http_status,
            "napix_status": self.napix_status,
            "error_family": self.error_family,
            "duration_ms": self.duration_ms,
            "token_verified": self.token_verified,
            "remaining": self.remaining,
        }


# ------------------------------------------------------------------------------------------------ helpers


def _value(v: Any) -> Any:
    return v.value if hasattr(v, "value") else v


def acting_member(session: Session, user: User | Member | None, *permissions: Permission) -> Member | None:
    """The caller's membership holding one of the functions (the super admin's first); `None` for the CLI before a
    super admin exists (the `system` actor). Forbidden when a login holds none of them."""
    if user is None:
        return None
    holders = [m for m in access.members(session, user) if any(m.holds(p) for p in permissions)]
    if not holders:
        raise Forbidden(" or ".join(p.value for p in permissions) + " is not enabled for you")
    holders.sort(key=lambda m: not m.is_super_admin)
    return holders[0]


def state_of(
    session: Session, row: FetchQueueItem | None, kind: FetchKind, ref: str, settings: Settings
) -> dict:
    return {
        "kind": kind.value,
        "ref": ref,
        "queue_id": row.id if row is not None else None,
        "status": _value(row.status) if row is not None else None,
        "priority": row.priority if row is not None else None,
        "attempts": row.attempts if row is not None else 0,
        "not_before": to_ist(row.not_before) if row is not None else None,
        "lane": _value(row.lane) if row is not None else None,
        "napix_enabled": bool(settings.napix_configured),
    }


def _enqueue(
    session: Session,
    actor: Actor,
    member: Member | None,
    action: str,
    kind: FetchKind,
    ref: str,
    priority: int,
    settings: Settings,
    *,
    case_id: uuid.UUID | None = None,
    extra: dict[str, Any] | None = None,
    list_date: date | None = None,
) -> dict[str, Any]:
    before = queue.get_state(session, kind, ref)
    status_before = _value(before.status) if before is not None else None
    # the request's id, chosen first: the row (and the order PDFs a dossier spawns) carry it (row 174 review)
    request_id = uuid7()
    queue.enqueue(
        session,
        kind,
        ref,
        priority,
        requeue=True,
        lane=FetchLane.REQUEST,
        list_date=list_date,
        requested_by=member.id if member is not None else None,
        request_ids=[str(request_id)],
    )
    row = queue.get_state(session, kind, ref)
    entry = write_audit(
        session,
        access.actor_as(actor, member),
        action,
        "fetch_queue",
        row.id if row is not None else None,
        after={
            "kind": kind.value,
            "ref": ref,
            "priority": row.priority if row is not None else priority,
            "status_before": status_before,
            "status_after": _value(row.status) if row is not None else None,
            "lane": _value(row.lane) if row is not None else FetchLane.REQUEST.value,
            "tagged": True,
            **(extra or {}),
        },
        case_id=case_id,
        row_id=request_id,
    )
    # the request record is its audit row (design data-collection-redesign, decision 32): Collect Now's progress panel
    return {**state_of(session, row, kind, ref, settings), "request_id": entry.id}


# ------------------------------------------------------------------------------------------------ buttons


def request_masters_sync(
    session: Session, actor: Actor, user: User | Member | None, settings: Settings
) -> dict[str, Any]:
    """`masters/all` at the "now" priority `NOW_ONE` (design data-collection-redesign, decision 29), re-queued even when
    done."""
    member = acting_member(session, user, Permission.ADMIN_MASTERS_SYNC)
    return _enqueue(
        session,
        actor,
        member,
        "napix.masters_sync_requested",
        FetchKind.MASTERS,
        "all",
        NOW_ONE,
        settings,
    )


def refetch_day(
    session: Session,
    actor: Actor,
    user: User | Member | None,
    list_date: date,
    settings: Settings,
    today: date | None = None,
    *,
    force: bool = False,
    recheck: bool = False,
) -> dict[str, Any]:
    """`causelist_day/<date>` at the "now" priority `NOW_ONE` in the request lane (design data-collection-redesign,
    decision 28: carried out at once; its new dossiers inherit the priority), as `aslms refetch-date`; not after tomorrow
    (IST). A day already held (done with lists stored, or skipped: the court published none) answers
    `already_held` without `force`, before anything is written.

    With `recheck` (design court-data-freshness, decision 16): `causelist_recheck/<date>` instead, request lane,
    `NOW_ONE`, for a date from yesterday to tomorrow (IST) only (`date_out_of_range`); the `already_held` guard does
    not apply (a recheck is for held lists). Audited `napix.refetch_requested` with `after.kind`."""
    member = acting_member(session, user, Permission.ADMIN_NAPIX_REFETCH)
    today = today or today_ist()
    if recheck:
        if not (today - timedelta(days=1) <= list_date <= today + timedelta(days=1)):
            raise AdminInputError(
                "date_out_of_range", "held cause lists can be rechecked from yesterday to tomorrow"
            )
        return _enqueue(
            session,
            actor,
            member,
            "napix.refetch_requested",
            FetchKind.CAUSELIST_RECHECK,
            list_date.isoformat(),
            NOW_ONE,
            settings,
            list_date=list_date,
        )
    if list_date > today + timedelta(days=1):
        raise AdminInputError("date_in_future", "a cause list can be fetched up to tomorrow")
    if not force:
        held = day_held(session, list_date)
        if held is not None:
            raise AlreadyHeld(f"the cause lists of {list_date} are already in the database", **held)
    extra = {"force": force} if force else None
    return _enqueue(
        session,
        actor,
        member,
        "napix.refetch_requested",
        FetchKind.CAUSELIST_DAY,
        list_date.isoformat(),
        NOW_ONE,
        settings,
        extra=extra,
        list_date=list_date,
    )


def day_held(session: Session, list_date: date) -> dict[str, Any] | None:
    """The `already_held` body for a day whose row is done with lists stored, or skipped; None otherwise."""
    row = queue.get_state(session, FetchKind.CAUSELIST_DAY, list_date.isoformat())
    if row is None:
        return None
    status = FetchStatus(_value(row.status))
    stored = int(
        session.scalar(
            text(
                "SELECT count(*) FROM causelists cl "
                "WHERE cl.list_date = :d AND cl.document_id IS NOT NULL AND cl.superseded_at IS NULL"
            ),
            {"d": list_date},
        )
        or 0
    )
    if (status == FetchStatus.DONE and stored > 0) or status == FetchStatus.SKIPPED:
        return {"status": status.value, "lists_stored": stored, "finished_at": to_ist(row.finished_at)}
    return None


def dossier_ref(session: Session, case: Case) -> str:
    """The runner's ref: the CNR, or `<est_code>|<case number as printed>` for a provisional case. A manual entry
    without a CNR raises `ManualEntry` (a `NoReference`): its typed number is not the court's."""
    if is_manual_entry(case):
        raise ManualEntry(
            "the case was entered by hand and is not linked to a court record; it is not fetched"
        )
    if case.cnr:
        return case.cnr
    if case.case_no_text:
        court = session.get(Court, case.court_id)
        return f"{court.est_code}|{case.case_no_text}"
    raise NoReference("the case has neither a CNR nor a case number; it cannot be fetched")


def _visible(session: Session, user: User | Member | None, case: Case) -> None:
    if user is not None:
        require_visible(session, user, case)  # NotVisibleCase → 404


def refetch_case(
    session: Session,
    actor: Actor,
    user: User | Member | None,
    case: Case,
    settings: Settings,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """`dossier/<ref>` at `NOW_ONE` in the request lane (decision 28), as `aslms refetch-case`; the case visible to the
    caller; its order PDFs inherit the priority.
    A case whose details are held answers `already_held` without `force`."""
    member = acting_member(session, user, Permission.ADMIN_NAPIX_REFETCH)
    _visible(session, user, case)
    if case.merged_into_case_id is not None:
        target = session.get(Case, case.merged_into_case_id)
        raise Merged(
            f"the case was merged into {target.ref_no if target else 'another case'}",
            ref_no=target.ref_no if target else None,
        )
    ref = dossier_ref(session, case)
    if not force and case.last_full_refresh_at is not None:
        raise AlreadyHeld(
            "the case's details are already in the database",
            dossier_fetched_at=to_ist(case.last_full_refresh_at),
            dossier_stale=bool(case.dossier_stale),
        )
    return _enqueue(
        session,
        actor,
        member,
        "napix.refetch_requested",
        FetchKind.DOSSIER,
        ref,
        NOW_ONE,
        settings,
        case_id=case.id,
        extra={"force": True} if force else None,
    )


def refetch_order(
    session: Session,
    actor: Actor,
    user: User | Member | None,
    case: Case,
    order_id: uuid.UUID,
    settings: Settings,
) -> dict[str, Any]:
    """The order of this case goes back to `pending` and `order_pdf/<CNR>|<order_no>|<date>` is queued at `NOW_ONE`."""
    member = acting_member(session, user, Permission.ADMIN_NAPIX_REFETCH)
    _visible(session, user, case)
    order = session.scalar(select(Order).where(Order.id == order_id, Order.case_id == case.id))
    if order is None:
        raise AdminNotFound("no such order of this case")
    if order.document_id is not None:
        raise AlreadyStored("the order's PDF is already stored")
    if not case.cnr:
        raise NoReference("the case has no CNR; its orders cannot be fetched")
    status_before = _value(order.download_status)
    order.download_status = DownloadStatus.PENDING
    session.flush()
    return _enqueue(
        session,
        actor,
        member,
        "napix.refetch_requested",
        FetchKind.ORDER_PDF,
        order_ref(case.cnr, order),
        NOW_ONE,
        settings,
        case_id=case.id,
        extra={"order_id": str(order.id), "download_status_before": status_before},
    )


def _kind_permission(kind: FetchKind) -> Permission:
    return Permission.ADMIN_MASTERS_SYNC if kind == FetchKind.MASTERS else Permission.ADMIN_NAPIX_REFETCH


def retry_item(
    session: Session, actor: Actor, user: User | Member, item_id: uuid.UUID, settings: Settings
) -> dict[str, Any]:
    """A `failed` or `skipped` row back to `pending` with no attempts, in its own lane, without its requests' ids; a
    row failed at a "now" priority at 30. Any other state is `not_retryable`."""
    row = session.scalar(
        select(FetchQueueItem)
        .where(FetchQueueItem.id == item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise AdminNotFound("no such queue row")
    kind = FetchKind(_value(row.kind))
    member = acting_member(session, user, _kind_permission(kind))
    status_before = _value(row.status)
    if FetchStatus(status_before) not in RETRYABLE:
        raise NotRetryable(
            f"the row is {status_before}; only failed or skipped rows are retried", status=status_before
        )
    ref, lane = row.ref, FetchLane(_value(row.lane))
    # a row failed at a "now" priority comes back at the request lane's normal priority (30), as Retry All does: the
    # request that set it has ended (decision 24, deviation 18); every row stays in its own lane
    priority = REQUEST_PRIORITY if row.priority <= NOW_BULK else row.priority
    queue.enqueue(session, kind, ref, priority, lane=lane)
    row = queue.get_state(session, kind, ref)
    write_audit(
        session,
        access.actor_as(actor, member),
        "napix.queue_retry",
        "fetch_queue",
        row.id,
        after={
            "kind": kind.value,
            "ref": ref,
            "priority": row.priority,
            "status_before": status_before,
            "status_after": _value(row.status),
        },
    )
    return state_of(session, row, kind, ref, settings)


def retry_failed(
    session: Session, actor: Actor, user: User | Member, kind: FetchKind, lane: FetchLane | None = None
) -> int:
    """Every `failed` row of one kind (of one lane when given: "retry the load's failed details" leaves the daily
    lane alone) back to `pending` in one statement; one audit row with the count. A row failed at a "now" priority
    comes back at the request lane's normal priority (30): the request that set it has ended (design
    `data-collection-redesign`, decision 24). The rows lose their requests' ids (`result.request_ids`, deviation 20):
    the retry is later work, so a finished request never reopens."""
    member = acting_member(session, user, _kind_permission(kind))
    lane_filter = "AND lane = CAST(:lane AS fetch_lane)" if lane is not None else ""
    n = (
        session.execute(
            text(
                f"""
                UPDATE fetch_queue SET status = 'pending', attempts = 0, not_before = NULL, last_error = NULL,
                    requested_by = NULL, result = result - 'request_ids',
                    priority = CASE WHEN priority <= :now_max THEN :normal ELSE priority END
                WHERE kind = CAST(:kind AS fetch_kind) AND status = 'failed' {lane_filter}
                """
            ),
            {
                "kind": kind.value,
                "lane": FetchLane(lane).value if lane is not None else None,
                "now_max": NOW_BULK,
                "normal": REQUEST_PRIORITY,
            },
        ).rowcount
        or 0
    )
    write_audit(
        session,
        access.actor_as(actor, member),
        "napix.queue_retry_failed",
        "fetch_queue",
        None,
        after={"kind": kind.value, "lane": FetchLane(lane).value if lane is not None else None, "retried": n},
    )
    return n


# ------------------------------------------------------------------------------------------------ the check


def check_guard(session: Session, settings: Settings, now: datetime | None = None) -> None:
    """Decision 10's refusals, before any call and writing nothing."""
    now = now or datetime.now(UTC)
    if not settings.napix_configured:
        raise CheckRefused("napix_off", "NAPIX is switched off on this server", 409)
    last = last_check_at(session)
    min_s = settings.napix_health_check_min_seconds
    if last is not None:
        elapsed = (now - last).total_seconds()
        if elapsed < min_s:
            raise CheckRefused(
                "check_too_soon",
                f"a connectivity check ran {int(max(elapsed, 0))} s ago; wait {min_s} s between checks",
                429,
                retry_after=max(1, int(min_s - elapsed + 0.999)),
            )
    # the check is one Overview call, which spends the District Court allowance (row 302, 6 Dec 2026)
    window = napix_window.current(session, settings, now, family="dc")
    remaining = window.remaining
    if remaining is not None and remaining < settings.napix_dc_search_floor:
        raise CheckRefused(
            "napix_budget",
            f"the court gateway's hourly quota is nearly spent ({remaining} calls left)",
            429,
            retry_after=window.retry_after(now),
        )


# the key a Connection "Test now" locks (napix_api_check.lock(session, "overview")): one Overview call at a time
CHECK_LOCK = "napix-api-test:overview"


def lock_check(session: Session) -> None:
    """409 `check_running` while a connectivity check or a Connection test is in flight (transaction-scoped:
    PgBouncer-safe; design `api-health-checker-followups`, decision 7)."""
    got = session.scalar(text("SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": CHECK_LOCK})
    if not got:
        raise CheckRefused(
            "check_running",
            "A connectivity check or a test of the connection is running; try again in a moment",
            409,
        )


def last_check_at(session: Session) -> datetime | None:
    """The latest connectivity check: an Overview call made outside a runner pass (probes carry a `job_run_id`)."""
    return session.scalar(
        select(func.max(NapixCallLog.called_at)).where(
            NapixCallLog.api == OVERVIEW_API, NapixCallLog.job_run_id.is_(None)
        )
    )


async def health_check(
    session: Session,
    session_factory: sessionmaker[Session],
    actor: Actor,
    user: User | Member,
    settings: Settings,
    client: NapixClient,
    hc: NapixHighCourt,
) -> CheckOutcome:
    """One Overview call with the recorder attached; the attempt(s) land in `napix_call_log` like any other call. An
    integration error is an outcome (`ok = false` with its family), not an exception. The call rows and the audit
    row are committed through `session_factory`, each in a session of its own (design
    `api-health-checker-followups`, decision 3); the request session only reads and holds the lock."""
    member = acting_member(session, user, Permission.ADMIN_NAPIX_REFETCH, Permission.ADMIN_MASTERS_SYNC)
    check_guard(session, settings)
    lock_check(session)
    check_guard(session, settings)  # a check or a Connection test committed while this request took the lock
    recorder = NapixRecorder(user_id=napix_window.user_id_of(user))
    client.on_call = recorder.on_call
    called_at = datetime.now(UTC)
    error_family: str | None = None
    ok = True
    attempts = []
    unexpected: Exception | None = None
    try:
        try:
            async with client:
                await hc.overview()
        except (IntegrationError, httpx.HTTPError) as exc:
            ok = False
            error_family = type(exc).__name__
        except (
            Exception
        ) as exc:  # ASLMS's own defect: recorded by its class in the audit row, then raised again
            ok = False
            unexpected = exc
    finally:
        attempts = list(recorder.pending)
        recorder.flush_apart(session_factory)
    last = attempts[-1] if attempts else None  # the client logs a renewal's 401 step first
    outcome = CheckOutcome(
        ok=ok and last is not None and last.ok,
        called_at=called_at,
        http_status=last.http_status if last else None,
        napix_status=last.napix_status if last else None,
        error_family=(last.error_family if last and last.error_family else error_family),
        duration_ms=sum(a.duration_ms for a in attempts),
        token_verified=last.token_verified if last else None,
        remaining=recorder.last_remaining,
    )
    after: dict[str, Any] = {**outcome.to_dict(), "attempts": len(attempts)}
    if unexpected is not None:
        after["unexpected"] = type(unexpected).__name__  # the class only, never the text (followups-oct, 6)
    audit.write_audit_apart(
        session_factory,
        access.actor_as(actor, member),
        "napix.health_checked",
        "napix",
        None,
        after=after,
    )
    if unexpected is not None:
        raise unexpected
    return outcome
