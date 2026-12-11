"""What the dashboards and the reports share (design `reports-dashboards`): today in IST, the configuration from
the settings, the statement timeout every builder sets first (decision 2), the Department-tier rows of the State
views, the current primary owner of a case (decision 4) and the NJDG age bands (decision 6). Nothing here
writes."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, TypeVar

from sqlalchemy import ColumnElement, Date, and_, case, exists, func, literal, or_, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from aslms.core import clock
from aslms.core.config import Settings, get_settings
from aslms.domain.cases import Case
from aslms.domain.causelists import CURRENT_LIST, Causelist
from aslms.domain.causelists import ParseStatus as CauselistParseStatus
from aslms.domain.ops import FetchKind, FetchQueueItem
from aslms.domain.org import Office
from aslms.domain.ownership import CaseOwnership, OwnershipRole, OwnershipStatus
from aslms.services import access
from aslms.services.alert_rules import IST

IST_ZONE = IST
log = logging.getLogger(__name__)
T = TypeVar("T")

# decision 6: the national judicial data grid bands, [low, high) in whole years; exactly N years is the next band
AGE_BANDS: tuple[tuple[str, str, int, int | None], ...] = (
    ("age_lt_1", "Up to 1 Year", 0, 1),
    ("age_1_3", "1 to 3 Years", 1, 3),
    ("age_3_5", "3 to 5 Years", 3, 5),
    ("age_5_10", "5 to 10 Years", 5, 10),
    ("age_10_20", "10 to 20 Years", 10, 20),
    ("age_20_30", "20 to 30 Years", 20, 30),
    ("age_gt_30", "Over 30 Years", 30, None),
)
AGE_UNKNOWN = ("age_unknown", "Age Not Known")
AGE_KEYS: tuple[str, ...] = tuple(b[0] for b in AGE_BANDS) + (AGE_UNKNOWN[0],)


class ReportError(ValueError):
    """A refused dashboard or report request. `code` is machine-readable; `http_status` 400 or 422; `extra`
    goes into the error body (the candidates of `department_required`)."""

    def __init__(self, code: str, message: str, http_status: int = 400, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.extra = extra


class DepartmentRequired(ReportError):
    """No `department` named and the caller may read several (or, State-wide, none of their own)."""

    def __init__(self, candidates: list[str]) -> None:
        msg = "department is required"
        if candidates:
            msg += ": you may read " + ", ".join(candidates)
        super().__init__("department_required", msg, 400, candidates=candidates)


class BadDepartment(ReportError):
    def __init__(self, code: str) -> None:
        super().__init__("bad_department", f"{code!r} is not a department", 400)


@dataclass(frozen=True)
class ReportConfig:
    max_range_days: int = 366
    health_max_days: int = 92
    xlsx_max_rows: int = 5000
    pdf_max_rows: int = 1000
    statement_timeout_seconds: int = 30
    list_size: int = 10
    due_soon_days: int = 2
    critical_hours: int = 48
    sitting_time: str = "10:30"

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> ReportConfig:
        s = settings or get_settings()
        return cls(
            max_range_days=s.report_max_range_days,
            health_max_days=s.report_health_max_days,
            xlsx_max_rows=s.report_xlsx_max_rows,
            pdf_max_rows=s.report_pdf_max_rows,
            statement_timeout_seconds=s.report_statement_timeout_seconds,
            list_size=s.dashboard_list_size,
            due_soon_days=s.request_due_soon_days,
            critical_hours=s.alert_critical_hours,
            sitting_time=s.court_sitting_time,
        )


def now_utc() -> datetime:
    return datetime.now(UTC)


def today_ist(now: datetime | None = None) -> date:
    return clock.today_ist(now)


def ist_date(value: datetime | None) -> date | None:
    return value.astimezone(IST).date() if value is not None else None


def with_timeout(session: Session, seconds: int) -> None:
    """Decision 2: `SET LOCAL statement_timeout` for the rest of the transaction."""
    session.execute(text(f"SET LOCAL statement_timeout = {max(1, int(seconds)) * 1000}"))


QUERY_CANCELED = "57014"


def isolated(
    session: Session, seconds: int, restore_seconds: int, fn: Callable[[], T], *, part: str | None = None
) -> tuple[T | None, bool]:
    """Design `order-sections-review-advisories`, decision 12: `fn` inside a savepoint under its own
    `SET LOCAL statement_timeout` of `seconds`. A cancelled statement (`57014`) rolls back to the savepoint (which also
    undoes its `SET LOCAL`) and gives `(None, True)`; any other error is raised. The outer timeout is set back to
    `restore_seconds` afterwards either way (a released savepoint keeps its `SET LOCAL`). Savepoints and `SET LOCAL`
    are safe under PgBouncer transaction mode. `part` names the part in the log."""
    timed_out = False
    value: T | None = None
    try:
        with session.begin_nested():
            with_timeout(session, seconds)
            value = fn()
    except OperationalError as exc:
        if getattr(getattr(exc, "orig", None), "sqlstate", None) != QUERY_CANCELED:
            raise
        timed_out = True
        log.warning("%s took longer than %s s and is left out", part or "a part", seconds)
    with_timeout(session, restore_seconds)
    return value, timed_out


def department_rows(session: Session) -> list[Office]:
    """The active Department-tier offices and any inactive one that still owns a case (active primary row),
    ordered by name."""
    owns = exists().where(
        CaseOwnership.office_id == Office.id,
        CaseOwnership.status == OwnershipStatus.ACTIVE,
        CaseOwnership.role == OwnershipRole.PRIMARY,
    )
    rows = session.scalars(
        select(Office)
        .where(
            Office.parent_id.is_not(None),
            Office.kind.in_(list(access.DEPARTMENT_TIER_KINDS)),
            or_(Office.is_active.is_(True), owns),
        )
        .order_by(Office.name, Office.code)
    ).all()
    return [o for o in rows if access.is_department(o)]


def primary_owner_subquery():
    """(case_id, office_id, unit_office_id, officer_user_id) of the active primary ownership rows."""
    return (
        select(
            CaseOwnership.case_id,
            CaseOwnership.office_id,
            CaseOwnership.unit_office_id,
            CaseOwnership.officer_user_id,
        )
        .where(CaseOwnership.status == OwnershipStatus.ACTIVE, CaseOwnership.role == OwnershipRole.PRIMARY)
        .subquery("primary_owner")
    )


def primary_owned_condition(department: Office | None = None, case_id=None) -> ColumnElement[bool]:
    """Over `cases` (or the given case-id column): the case has an active primary owner (in `department`)."""
    conds = [
        CaseOwnership.case_id == (case_id if case_id is not None else Case.id),
        CaseOwnership.status == OwnershipStatus.ACTIVE,
        CaseOwnership.role == OwnershipRole.PRIMARY,
    ]
    if department is not None:
        conds.append(CaseOwnership.office_id == department.id)
    return exists().where(and_(*conds))


def years_before(today: date, years: int) -> date:
    """The same day `years` earlier (29 February becomes the 28th)."""
    try:
        return today.replace(year=today.year - years)
    except ValueError:
        return today.replace(year=today.year - years, day=28)


def age_start(case_row: Any) -> date | None:
    return case_row.registration_date or case_row.filing_date or case_row.date_first_list


def age_band(start: date | None, today: date) -> str:
    """Decision 6 in Python (the twin of `age_band_expr`): the band key of a case first dated `start`."""
    if start is None:
        return AGE_UNKNOWN[0]
    for key, _label, _low, high in AGE_BANDS:
        if high is None or start > years_before(today, high):
            return key
    return AGE_BANDS[-1][0]  # pragma: no cover - the last band has no upper bound


def age_band_expr(today: date) -> ColumnElement[str]:
    """Decision 6 in SQL: the band key over `coalesce(registration_date, filing_date, date_first_list)`; the
    thresholds are computed once in Python so the SQL and `age_band` agree to the day."""
    start = func.coalesce(Case.registration_date, Case.filing_date, Case.date_first_list)
    whens = [(start.is_(None), literal(AGE_UNKNOWN[0]))]
    for key, _label, _low, high in AGE_BANDS:
        if high is None:
            break
        whens.append((start > literal(years_before(today, high), Date), literal(key)))
    return case(*whens, else_=literal(AGE_BANDS[-1][0]))


def age_label(key: str) -> str:
    if key == AGE_UNKNOWN[0]:
        return AGE_UNKNOWN[1]
    return next(label for k, label, _l, _h in AGE_BANDS if k == key)


def _enum_value(v: Any) -> Any:
    return v.value if hasattr(v, "value") else v


def batch_day_of(ref_col: Any, family: str = "hc") -> tuple[Any, Any]:
    """Over `fetch_queue.ref` of `status_batch` rows: `(day, family condition)` for one court family. High Court refs
    are `<date>:<n>`, District Court refs `dc:<date>:<n>` (design manual-case-entry, decision 48), so the day is the
    first part of a High Court ref and the second of a District Court one."""
    from aslms.services.tracking import DC, DC_BATCH_PREFIX

    is_dc = ref_col.startswith(DC_BATCH_PREFIX, autoescape=True)
    if family == DC:
        return func.split_part(ref_col, ":", 2), is_dc
    return func.split_part(ref_col, ":", 1), ~is_dc


def causelist_day_rows(session: Session, days: list[date]) -> dict[date, dict[str, Any]]:
    """The daily cycle's `causelist_day` queue row of each date (shared by the `data-health` report and the live
    data-health screen, design `audit-screens`): status, attempts, finished_at and last_error. Dates without a
    row are absent."""
    refs = {d.isoformat(): d for d in days}
    if not refs:
        return {}
    out: dict[date, dict[str, Any]] = {}
    for ref, status, attempts, finished_at, last_error in session.execute(
        select(
            FetchQueueItem.ref,
            FetchQueueItem.status,
            FetchQueueItem.attempts,
            FetchQueueItem.finished_at,
            FetchQueueItem.last_error,
        ).where(FetchQueueItem.kind == FetchKind.CAUSELIST_DAY, FetchQueueItem.ref.in_(list(refs)))
    ).all():
        out[refs[ref]] = {
            "status": _enum_value(status),
            "attempts": attempts,
            "finished_at": finished_at,
            "last_error": last_error,
        }
    return out


def causelist_counts(session: Session, from_: date, to: date) -> dict[date, dict[str, int]]:
    """Per list date in [from_, to]: the cause lists stored, the entries parsed and the lists that failed to
    parse (shared by the report and the live screen). Dates without a list are absent."""
    out: dict[date, dict[str, int]] = {}
    for d, n, entries, failed in session.execute(
        select(
            Causelist.list_date,
            func.count(),
            func.coalesce(func.sum(Causelist.entry_count), 0),
            func.count().filter(Causelist.parse_status == CauselistParseStatus.FAILED),
        )
        .where(Causelist.list_date.between(from_, to), CURRENT_LIST)
        .group_by(Causelist.list_date)
    ).all():
        out[d] = {"lists_stored": int(n), "entries_parsed": int(entries), "lists_parse_failed": int(failed)}
    return out


def office_ref(o: Office | None) -> dict[str, Any] | None:
    return {"code": o.code, "name": o.name} if o is not None else None
