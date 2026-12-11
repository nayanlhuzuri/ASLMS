"""Cases entered by hand, found later in the court's records (design `manual-case-entry`, round 4, decisions 39 to 41;
backlog row 296).

- **The re-check ladder** (decision 41): an entry still `manual` whose court has a NAPIX family is re-checked daily
  while it is younger than `ENTRY_RECHECK_DAILY_DAYS` (`recheck_daily_until`), then every
  `ENTRY_RECHECK_WEEKLY_DAYS`. The 05:40 IST job queues the due entries (`entry_recheck` rows, lane daily, priority
  90), the oldest due first, at most `ENTRY_RECHECK_DAILY_MAX_HC` / `_DC` a day per family. The ladder pauses while
  the case is Closed or a link candidate is open (the row keeps its date and is due again once reopened or decided)
  and stops when the entry is linked.
- **One re-check** (`recheck`, the queue handler): first the database (a court row holding the typed CNR, or the
  entry's number key in its court; no call), then one court search through the court's family client: Search by
  CNR when a CNR was typed, otherwise Search by Case Number (or Filing Number) with the case type's court code.
  "Found" is a returned row whose CNR the entry has not rejected and whose number and year are the entry's. The
  answer is kept verbatim by the recorder like every answer; no case row is made from it. One system
  `case.search_court` audit row (`via: "recheck"`).
- **Link candidates** (`case_entry_matches`, decision 39) come from a re-check or from the pipeline: a court row that
  a dossier apply or a search store creates or resolves with the CNR typed for an open entry, or the entry's number
  key in its court (`candidates_for_court_row`, called from `case_dedupe.check_case`). One `entry_match` alert
  ("Court Record Found") to the custody holder and the owning department's `cases.enter` holders, and the event
  `court_record_found`. While a candidate is open its court row is held back: the engine does not recommend it, the
  pool leaves it out and no claim of it is taken (`held_back_condition`).
- **This Is Our Case** (`confirm`, decision 40) by the holder rule, in one transaction under the case locks: with no
  court row the manual case takes the CNR; with a court row never owned and holding no portal record, that row is
  merged into the manual case (`case_dedupe.merge_court_row`); otherwise nothing moves, the result is
  `held_elsewhere` and the pair is listed in Possible Duplicates. The dossier is queued in the request lane. When it
  applies (`on_dossier_applied`) the entry becomes `court`, the version `court_linked` keeps the typed values, the
  ladder stops, and `case_entry.linked` and `court_record_linked` are written. **Not Our Case** (`reject`) needs a
  remark; a rejected CNR is never proposed again for that entry. A candidate superseded by an Edit Entry correction
  of the court or the searched number is not a decision: the same CNR may be found and proposed again.

Ownership never moves here: the holder's confirmation links the court record to a case their department already
holds; the engine never assigns. Every court call goes through `integration/napix/` (the runner's clients)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from aslms.core.clock import ist_midnight, today_ist
from aslms.core.config import Settings
from aslms.core.errors import NapixInputError, NapixNotFound
from aslms.domain.alerts import Alert, AlertStatus, Severity
from aslms.domain.cases import Case, CaseStatus
from aslms.domain.courts import CaseType, Court, NapixFamily
from aslms.domain.entries import (
    CaseEntry,
    CaseEntryMatch,
    CaseEntryState,
    CaseEntryVersion,
    CaseEntryVersionKind,
    EntryMatchSource,
    EntryMatchStatus,
)
from aslms.domain.ops import FetchKind, FetchLane, JobRun, JobStatus
from aslms.domain.org import Office, User
from aslms.domain.reference import AlertKind, EventType, Permission
from aslms.services import access, case_dedupe, queue
from aslms.services.audit import Actor, snapshot, write_audit
from aslms.services.napix_values import as_int, as_text
from aslms.services.workflow_common import bad, conflict, lock_case, primary_owner

log = structlog.get_logger(__name__)

SYSTEM = Actor.system("entry-recheck")
JOB = "entry-recheck"
FAMILIES = ("hc", "dc")
MIN_REMARK, MAX_REMARK = 3, 500
OPEN = EntryMatchStatus.OPEN

# re-check outcomes kept in `case_entries.last_recheck_outcome`
FOUND, FOUND_HELD, NOT_FOUND, INPUT_ERROR = "found", "found_held", "not_found", "input_error"

# match results (decision 40)
LINKED, MERGED, HELD_ELSEWHERE = "linked", "merged_court_row", "held_elsewhere"


def _now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------------------------------------ the ladder


def next_rung(daily_until: date | None, now: datetime, weekly_days: int) -> datetime:
    """Decision 41, pure: the next re-check after one made at `now`: a day later while today (IST) is before
    `daily_until`, otherwise `weekly_days` later."""
    if daily_until is not None and today_ist(now) < daily_until:
        return now + timedelta(days=1)
    return now + timedelta(days=weekly_days)


def due_before(now: datetime) -> datetime:
    """The end of the IST day of `now` (00:00 IST tomorrow): an entry whose rung falls before it is due today. Rungs
    keep the exact time of the last re-check plus a day (or a week), but the 05:40 IST job runs once a day, so a strict
    `rung <= now` would let a re-check made after 05:40 miss the next day's run and the ladder skip every other day
    (extra fix round of row 296)."""
    return ist_midnight(today_ist(now) + timedelta(days=1))


def reset_ladder(
    entry: CaseEntry, court: Court, settings: Settings, now: datetime | None = None
) -> tuple[datetime | None, date | None]:
    """The ladder of an entry whose court or number changed (Edit Entry, round 3 advisory folded into round 4): set
    afresh from the next day for a court with a NAPIX family, cleared for one without."""
    now = now or _now()
    if not court.napix_family:
        entry.recheck_next_at = entry.recheck_daily_until = None
    else:
        entry.recheck_next_at = now + timedelta(days=1)
        entry.recheck_daily_until = today_ist(now) + timedelta(days=settings.entry_recheck_daily_days)
    return entry.recheck_next_at, entry.recheck_daily_until


def _family(court: Court | None) -> str | None:
    if court is None or court.napix_family is None:
        return None
    return NapixFamily(court.napix_family).value


def open_match_exists(entry_id_col: Any):
    m = aliased(CaseEntryMatch)
    return exists().where(m.entry_id == entry_id_col, m.status == OPEN)


def due_condition(now: datetime) -> list:
    """The entries due a re-check at `now` (decision 41): still `manual`, the rung on or before today (IST, see
    `due_before`), the court in a NAPIX family, the case not merged and not Closed, and no link candidate open."""
    from aslms.services.case_closure import closed_condition

    return [
        CaseEntry.state == CaseEntryState.MANUAL,
        CaseEntry.recheck_next_at.is_not(None),
        CaseEntry.recheck_next_at < due_before(now),
        Court.napix_family.is_not(None),
        Case.merged_into_case_id.is_(None),
        ~closed_condition(CaseEntry.case_id),
        ~open_match_exists(CaseEntry.id),
    ]


def _due_select(now: datetime, family: str):
    return (
        select(CaseEntry, Court.est_code, Case.ref_no)
        .join(Court, Court.id == CaseEntry.court_id)
        .join(Case, Case.id == CaseEntry.case_id)
        .where(*due_condition(now), Court.napix_family == NapixFamily(family))
    )


def caps_of(settings: Settings) -> dict[str, int]:
    return {"hc": int(settings.entry_recheck_daily_max_hc), "dc": int(settings.entry_recheck_daily_max_dc)}


def due(
    session: Session, now: datetime, caps: dict[str, int]
) -> dict[str, list[tuple[CaseEntry, str | None, str]]]:
    """Per family, the due entries within the family's cap, the oldest due first: `(entry, est_code, ref_no)`."""
    out: dict[str, list[tuple[CaseEntry, str | None, str]]] = {}
    for family in FAMILIES:
        cap = max(0, int(caps.get(family, 0)))
        if cap == 0:
            out[family] = []
            continue
        rows = session.execute(
            _due_select(now, family).order_by(CaseEntry.recheck_next_at, CaseEntry.id).limit(cap)
        ).all()
        out[family] = [(e, est, ref) for e, est, ref in rows]
    return out


def due_counts(session: Session, now: datetime) -> dict[str, int]:
    """Per family, every entry due now (before the caps)."""
    out: dict[str, int] = {}
    for family in FAMILIES:
        sub = _due_select(now, family).subquery()
        out[family] = int(session.scalar(select(func.count()).select_from(sub)) or 0)
    return out


def queue_one(
    session: Session,
    entry: CaseEntry,
    *,
    not_before: datetime | None = None,
    priority: int | None = None,
) -> bool:
    """One `entry_recheck` row (lane daily, `requeue`, a finished row revived `as_new`). True when pending."""
    return queue.enqueue(
        session,
        FetchKind.ENTRY_RECHECK,
        str(entry.id),
        queue.PRIORITY["entry_recheck"] if priority is None else priority,
        not_before=not_before,
        requeue=True,
        lane=FetchLane.DAILY,
        as_new=True,
    )


def enqueue_due(
    session: Session, settings: Settings, *, now: datetime | None = None, dry_run: bool = False
) -> dict[str, Any]:
    """The 05:40 IST job's work: the due entries of each family within its cap queued (or, with `dry_run`, listed and
    nothing written). Returns `{family: {due, cap, queued, entries: [ref_no...]}}`."""
    now = now or _now()
    caps = caps_of(settings)
    counts = due_counts(session, now)
    picked = due(session, now, caps)
    out: dict[str, Any] = {}
    for family in FAMILIES:
        rows = picked[family]
        queued = 0
        if not dry_run:
            for entry, _est, _ref in rows:
                queued += int(queue_one(session, entry))
        out[family] = {
            "due": counts[family],
            "cap": caps[family],
            "queued": len(rows) if dry_run else queued,
            "entries": [ref for _e, _est, ref in rows][:50] if dry_run else [],
        }
    if dry_run:
        out["dry_run"] = True
    return out


def run_job(session: Session, settings: Settings, *, now: datetime | None = None) -> dict[str, Any]:
    """The 05:40 IST job `entry-recheck`: `enqueue_due` recorded as one `job_runs` row. No court call (the worker
    makes the searches), no audit row (a system enqueue)."""
    now = now or _now()
    run = JobRun(job=JOB, run_date=today_ist(now))
    session.add(run)
    session.flush()
    try:
        out = enqueue_due(session, settings, now=now)
    except Exception as exc:  # noqa: BLE001 - recorded on the run, then re-raised for the worker log
        run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
        run.finished_at = _now()
        session.flush()
        raise
    run.counters = {f"{f}_{k}": out[f][k] for f in FAMILIES for k in ("due", "cap", "queued")}
    run.status = JobStatus.SUCCEEDED
    run.finished_at = _now()
    session.flush()
    return run.counters


# ------------------------------------------------------------------------------------------------ the hold-back


def held_back_condition(case=Case):
    """Over `cases` (or an alias): the court row of an open link candidate (decision 39)."""
    from aslms.services.visibility import held_back

    return held_back(case)


def is_held_back(session: Session, case: Case | uuid.UUID) -> bool:
    case_id = case if isinstance(case, uuid.UUID) else case.id
    return bool(
        session.scalar(
            select(exists().where(CaseEntryMatch.court_case_id == case_id, CaseEntryMatch.status == OPEN))
        )
    )


def holding_case(session: Session, case: Case) -> Case | None:
    """The manual case whose open link candidate holds this court row back, or None (the lookup and the save treat
    the court row as held by that case's department, so no second department claims the dispute meanwhile)."""
    entry_case_id = session.scalar(
        select(CaseEntry.case_id)
        .join(CaseEntryMatch, CaseEntryMatch.entry_id == CaseEntry.id)
        .where(CaseEntryMatch.court_case_id == case.id, CaseEntryMatch.status == OPEN)
        .limit(1)
    )
    return session.get(Case, entry_case_id) if entry_case_id is not None else None


def _rescore(session: Session, case_ids: list[uuid.UUID]) -> None:
    from aslms.domain.ownership import RecommendationOrigin
    from aslms.services import matching

    ids = [i for i in case_ids if i is not None]
    if ids:
        matching.score_cases(session, ids, origin=RecommendationOrigin.RESCORE)


# ------------------------------------------------------------------------------------------------ candidates


def _values(session: Session, entry: CaseEntry) -> dict[str, Any]:
    row = session.scalar(
        select(CaseEntryVersion)
        .where(CaseEntryVersion.entry_id == entry.id)
        .order_by(CaseEntryVersion.version.desc())
        .limit(1)
    )
    return dict(row.values) if row is not None else {}


def _summary_of_row(row: dict[str, Any]) -> dict[str, Any]:
    """The court's own words of a search or dossier row (court information)."""
    keys = (
        "cino",
        "type_name",
        "reg_no",
        "reg_year",
        "fil_no",
        "fil_year",
        "pet_name",
        "res_name",
        "pend_disp",
        "date_next_list",
        "establishment_name",
        "court_est_name",
    )
    return {k: row.get(k) for k in keys if row.get(k) not in (None, "")}


def _summary_of_case(case: Case) -> dict[str, Any]:
    return {
        "cino": case.cnr,
        "ref_no": case.ref_no,
        "type_name": case.case_type_text,
        "case_no_text": case.case_no_text,
        "reg_no": case.reg_no,
        "reg_year": case.reg_year,
        "fil_no": case.filing_no,
        "fil_year": case.filing_year,
        "pet_name": case.petitioner_summary,
        "res_name": case.respondent_summary,
        "status": CaseStatus(case.status).value if case.status is not None else None,
    }


def _owner_department(session: Session, case: Case, entry: CaseEntry) -> Office | None:
    primary = primary_owner(session, case)
    return session.get(Office, primary.office_id if primary is not None else entry.department_id)


def _alert(
    session: Session, match: CaseEntryMatch, entry: CaseEntry, case: Case, *, again: str | None = None
) -> None:
    """The `entry_match` alert of a candidate; `again` (the superseded row's decision time) keys a fresh alert for a
    candidate raised again after it was superseded, since the old one is closed."""
    from aslms.services import alerts
    from aslms.services.recipients import Resolver

    dept = _owner_department(session, case, entry)
    if dept is None:
        return
    resolver = Resolver(session)
    alert, _ = alerts.raise_alert(
        session,
        case=case,
        kind=AlertKind.ENTRY_MATCH,
        key=f"{AlertKind.ENTRY_MATCH.value}:{match.id}" + (f":{again}" if again else ""),
        office=dept,
        severity=Severity.HIGH,
        data={
            "cnr": match.cnr,
            "match_id": str(match.id),
            "found_by": EntryMatchSource(match.found_by).value,
        },
        recipients=lambda: resolver.finalise(
            resolver.custody_holders(case) + resolver.office_users(dept, Permission.CASES_ENTER), case
        ),
    )
    match.alert_id = alert.id


def raise_candidate(
    session: Session,
    entry: CaseEntry,
    case: Case,
    *,
    cnr: str,
    found_by: EntryMatchSource,
    summary: dict[str, Any],
    court_case: Case | None = None,
) -> CaseEntryMatch | None:
    """One open link candidate for the entry (decision 39), with its alert and event; None when the entry already has
    another candidate open, or a rejected, confirmed or open candidate for that CNR (a rejected CNR is never proposed
    again). A candidate `superseded` by an Edit Entry correction is raised again on its own row (the unique
    `(entry_id, cnr)` of migration 0046 keeps one row per CNR), with a fresh alert and event: the correction made the
    old proposal stale, it did not reject the court record. A court row named later for an open candidate of the same
    CNR is attached to it (and so held back)."""
    cnr = cnr.strip().upper()
    existing = session.scalar(
        select(CaseEntryMatch).where(CaseEntryMatch.entry_id == entry.id, CaseEntryMatch.cnr == cnr)
    )
    again: str | None = None
    if existing is not None and EntryMatchStatus(existing.status) != EntryMatchStatus.SUPERSEDED:
        if (
            EntryMatchStatus(existing.status) == OPEN
            and existing.court_case_id is None
            and court_case is not None
        ):
            existing.court_case_id = court_case.id
            session.flush()
            _rescore(session, [court_case.id])
        return None
    if session.scalar(select(open_match_exists(entry.id))):
        return None
    if existing is not None:
        match = existing
        again = (existing.decided_at or _now()).strftime("%Y%m%dT%H%M%S%f")
        match.status = OPEN
        match.decided_at = None
        match.decision_remark = None
        match.decided_by_user_id = None
        match.decided_by_name = match.decided_by_designation = match.decided_by_office_code = None
        match.result = None
        match.found_by = found_by
        match.summary = summary
        match.court_case_id = court_case.id if court_case is not None else None
        match.alert_id = None
        try:
            with session.begin_nested():
                session.flush()
        except IntegrityError:
            session.refresh(match)
            return None  # another transaction opened a candidate first
    else:
        match = CaseEntryMatch(
            entry_id=entry.id,
            cnr=cnr,
            court_case_id=court_case.id if court_case is not None else None,
            found_by=found_by,
            summary=summary,
            status=OPEN,
        )
        try:
            with session.begin_nested():
                session.add(match)
                session.flush()
        except IntegrityError:
            return None  # another transaction raised it first
    _alert(session, match, entry, case, again=again)
    from aslms.services.cases import emit_event

    emit_event(
        session,
        EventType.COURT_RECORD_FOUND,
        case,
        {"match_id": str(match.id), "cnr": cnr, "found_by": EntryMatchSource(found_by).value},
        dedupe=f"court_record_found:{match.id}" + (f":{again}" if again else ""),
        scoped=True,
    )
    session.flush()
    if court_case is not None:
        _rescore(session, [court_case.id])  # the hold-back: open engine recommendations expire
    return match


def _manual_rows_for(session: Session, court_row: Case) -> list[tuple[CaseEntry, Case]]:
    """Open manual entries (no court CNR, not merged) that the court row may be: the typed CNR equals its CNR, or
    the entry's case shares its number key or filing key in the same court."""
    conds = [CaseEntry.typed_cnr == court_row.cnr]
    key = case_dedupe.case_key(court_row)
    if key.usable:
        conds.append(case_dedupe.key_condition(key))
    fc = case_dedupe.filing_condition(court_row)
    if fc is not None:
        conds.append(fc)
    rows = session.execute(
        select(CaseEntry, Case)
        .join(Case, Case.id == CaseEntry.case_id)
        .where(
            CaseEntry.state == CaseEntryState.MANUAL,
            Case.cnr.is_(None),
            Case.merged_into_case_id.is_(None),
            Case.id != court_row.id,
            or_(*conds),
        )
        .order_by(CaseEntry.created_at, CaseEntry.id)
    ).all()
    return [(e, c) for e, c in rows]


def candidates_for_court_row(session: Session, case: Case) -> int:
    """Decision 39, the pipeline's half (called from `case_dedupe.check_case` for a court row holding a CNR): a link
    candidate for every open manual entry the row may be. Returns the candidates raised."""
    if not case.cnr or case.merged_into_case_id is not None or case_dedupe.is_manual(case):
        return 0
    n = 0
    for entry, manual in _manual_rows_for(session, case):
        if raise_candidate(
            session,
            entry,
            manual,
            cnr=case.cnr,
            found_by=EntryMatchSource.PIPELINE,
            summary=_summary_of_case(case),
            court_case=case,
        ):
            n += 1
    return n


# ------------------------------------------------------------------------------------------------ one re-check


@dataclass
class RecheckReport:
    entry_id: str
    ref_no: str | None = None
    family: str | None = None
    search: str | None = None
    calls: int = 0
    outcome: str | None = None
    cnr: str | None = None
    match_id: str | None = None
    next_at: str | None = None
    skipped: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        out = {k: v for k, v in self.__dict__.items() if v not in (None, {}) and k != "extra"}
        out.update(self.extra)
        return out


def _local_court_row(session: Session, entry: CaseEntry, case: Case) -> Case | None:
    """A held court row (a CNR, not merged, not entered by hand) the entry may be: its typed CNR, or its number key or
    filing key in the court. No call."""
    conds = []
    if entry.typed_cnr:
        conds.append(Case.cnr == entry.typed_cnr)
    key = case_dedupe.case_key(case)
    if key.usable:
        conds.append(case_dedupe.key_condition(key))
    if case.filing_no and case.filing_year:
        fil = []
        if case.filing_case_type_id is not None:
            fil.append(Case.filing_case_type_id == case.filing_case_type_id)
        if fil:
            conds.append(
                and_(
                    Case.court_id == case.court_id,
                    Case.filing_no == case.filing_no,
                    Case.filing_year == case.filing_year,
                    or_(*fil),
                )
            )
    if not conds:
        return None
    # a CNR the holder decided (rejected, or confirmed and held elsewhere) is not found again; a superseded one may be
    decided = select(CaseEntryMatch.cnr).where(
        CaseEntryMatch.entry_id == entry.id, CaseEntryMatch.status != EntryMatchStatus.SUPERSEDED
    )
    return session.scalar(
        select(Case)
        .where(
            or_(*conds),
            Case.cnr.is_not(None),
            Case.cnr.not_in(decided),
            Case.merged_into_case_id.is_(None),
            Case.id != case.id,
        )
        .order_by(Case.created_at, Case.id)
        .limit(1)
    )


def _source(hc: Any, dc: Any, court: Court) -> Any:
    if _family(court) == "dc":
        if dc is None:
            raise RuntimeError("NAPIX is off: District Court entries cannot be re-checked")
        return dc
    if court.est_code and court.est_code != getattr(hc, "est_code", None) and hasattr(hc, "for_codes"):
        return hc.for_codes(court.est_code)
    return hc


def _search_request(court: Court, kind: str, cnr: str | None, code: Any, number: Any, year: Any) -> dict:
    if kind == "cnr":
        return {"cnr": cnr, "est_code": court.est_code}
    if kind == "filing":
        return {"case_type": code, "fil_no": number, "fil_year": year, "est_code": court.est_code}
    return {"case_type": code, "reg_no": number, "reg_year": year, "est_code": court.est_code}


async def _court_rows(
    source: Any, court: Court, kind: str, cnr: str | None, code: Any, number: Any, year: Any
) -> list[dict[str, Any]]:
    dc = _family(court) == "dc"
    if kind == "cnr":
        data = await source.case_by_cnr(cnr)
        return [data] if isinstance(data, dict) and as_text(data.get("cino")) else []
    if kind == "filing":
        if dc:
            return await source.search_filing(court.est_code, code, number, year)
        return await source.search_filing(code, number, year)
    if dc:
        return await source.search_case_number(court.est_code, code, number, year)
    return await source.search_case_number(code, number, year)


def _pick(
    rows: list[dict[str, Any]], kind: str, cnr: str | None, number: Any, year: Any, rejected: set[str]
) -> dict[str, Any] | None:
    """Decision 41: a returned row whose CNR the entry has not rejected and whose registration (or filing) number and
    year equal the entry's (for a search by CNR, the row of that very CNR)."""
    for row in rows:
        cino = (as_text(row.get("cino"), 16) or "").upper()
        if not cino or cino in rejected:
            continue
        if kind == "cnr":
            if cino == cnr:
                return row
            continue
        no_key, year_key = ("fil_no", "fil_year") if kind == "filing" else ("reg_no", "reg_year")
        if as_int(row.get(no_key)) == number and as_int(row.get(year_key)) == year:
            return row
    return None


def _advance(entry: CaseEntry, outcome: str, settings: Settings, now: datetime) -> None:
    entry.recheck_count = (entry.recheck_count or 0) + 1
    entry.last_recheck_at = now
    entry.last_recheck_outcome = outcome[:20]
    entry.recheck_next_at = next_rung(entry.recheck_daily_until, now, settings.entry_recheck_weekly_days)


async def recheck(
    session: Session, hc: Any, dc: Any, ref: str, settings: Settings, *, now: datetime | None = None
) -> tuple[dict[str, Any], bool]:
    """The queue handler for `entry_recheck` (decision 41). Returns `(result, skipped)`; a gateway failure raises, so
    the row goes on the queue's retry ladder and the entry's ladder is left as it was."""
    now = now or _now()
    report = RecheckReport(entry_id=ref)
    try:
        entry_id = uuid.UUID(str(ref))
    except ValueError:
        report.skipped = "not an entry id"
        return report.as_dict(), True
    entry = session.get(CaseEntry, entry_id)
    if entry is None:
        report.skipped = "no such entry"
        return report.as_dict(), True
    case = session.get(Case, entry.case_id)
    lock_case(session, case)
    session.refresh(entry)
    report.ref_no = case.ref_no
    court = session.get(Court, entry.court_id)
    report.family = _family(court)
    if CaseEntryState(entry.state) != CaseEntryState.MANUAL:
        report.skipped = "linked"
        return report.as_dict(), True
    if report.family is None or case.merged_into_case_id is not None:
        report.skipped = "not covered"
        return report.as_dict(), True
    if session.scalar(select(open_match_exists(entry.id))):
        report.skipped = "candidate open"
        return report.as_dict(), True
    from aslms.services.case_closure import is_closed

    if is_closed(session, case):
        report.skipped = "closed"
        return report.as_dict(), True

    local = _local_court_row(session, entry, case)
    if local is not None:
        match = raise_candidate(
            session,
            entry,
            case,
            cnr=local.cnr,
            found_by=EntryMatchSource.PIPELINE,
            summary=_summary_of_case(local),
            court_case=local,
        )
        report.search, report.outcome, report.cnr = "local", FOUND_HELD, local.cnr
        report.match_id = str(match.id) if match is not None else None
        _advance(entry, FOUND_HELD, settings, now)
        report.next_at = entry.recheck_next_at.isoformat()
        session.flush()
        return report.as_dict(), False

    values = _values(session, entry)
    # decision 41's "not rejected": every CNR the holder decided; a candidate superseded by a correction may be found
    rejected = set(
        session.scalars(
            select(CaseEntryMatch.cnr).where(
                CaseEntryMatch.entry_id == entry.id, CaseEntryMatch.status != EntryMatchStatus.SUPERSEDED
            )
        ).all()
    )
    cnr = entry.typed_cnr
    code = number = year = None
    if cnr:
        kind = "cnr"
    else:
        kind = "filing" if values.get("number_kind") == "filing" else "case_number"
        ct = (
            session.get(CaseType, uuid.UUID(str(values["case_type_id"])))
            if values.get("case_type_id")
            else None
        )
        number, year = as_int(values.get("number")), as_int(values.get("year"))
        if ct is None or ct.case_type_code is None or number is None or year is None:
            report.skipped = "no court code"
            _advance(entry, INPUT_ERROR, settings, now)
            session.flush()
            return report.as_dict(), True
        code = ct.case_type_code
    report.search = kind
    source = _source(hc, dc, court)
    rows: list[dict[str, Any]] = []
    outcome = NOT_FOUND
    error: Exception | None = None
    try:
        rows = await _court_rows(source, court, kind, cnr, code, number, year)
    except NapixNotFound:
        rows = []
    except NapixInputError as exc:
        outcome, error = INPUT_ERROR, exc
    report.calls = 1
    pick = _pick(rows, kind, cnr, number, year, rejected) if error is None else None
    match = None
    if pick is not None:
        outcome = FOUND
        found_cnr = (as_text(pick.get("cino"), 16) or "").upper()
        held = session.scalar(select(Case).where(Case.cnr == found_cnr, Case.merged_into_case_id.is_(None)))
        match = raise_candidate(
            session,
            entry,
            case,
            cnr=found_cnr,
            found_by=EntryMatchSource.RECHECK,
            summary=_summary_of_row(pick),
            court_case=held,
        )
        report.cnr = found_cnr
        report.match_id = str(match.id) if match is not None else None
    report.outcome = outcome
    write_audit(
        session,
        SYSTEM,
        "case.search_court",
        "napix_search",
        None,
        after={
            "kind": kind,
            "request": _search_request(court, kind, cnr, code, number, year),
            "via": "recheck",
            "calls": report.calls,
            "results": len(rows),
            "created": 0,
            "outcome": "not_found"
            if outcome == NOT_FOUND
            else ("ok" if outcome == FOUND else "failed:input"),
            "source": "court",
            "entry_id": str(entry.id),
            **({"error": str(error)[:300]} if error is not None else {}),
        },
        case_id=case.id,
    )
    _advance(entry, outcome, settings, now)
    report.next_at = entry.recheck_next_at.isoformat()
    session.flush()
    return report.as_dict(), False


# ------------------------------------------------------------------------------------------------ confirm and reject


def _match_of(session: Session, case: Case, match_id: Any) -> tuple[CaseEntry, CaseEntryMatch]:
    from aslms.services.visibility import NotVisibleCase

    entry = session.scalar(select(CaseEntry).where(CaseEntry.case_id == case.id))
    try:
        mid = match_id if isinstance(match_id, uuid.UUID) else uuid.UUID(str(match_id))
    except (TypeError, ValueError) as exc:
        raise NotVisibleCase("no such candidate") from exc
    match = session.get(CaseEntryMatch, mid) if entry is not None else None
    if entry is None or match is None or match.entry_id != entry.id:
        raise NotVisibleCase("no such candidate")
    return entry, match


def _decide(match: CaseEntryMatch, actor: Actor, status: EntryMatchStatus, remark: str | None) -> None:
    match.status = status
    match.decided_at = _now()
    match.decision_remark = remark
    match.decided_by_user_id = actor.user_id
    match.decided_by_name = actor.name
    match.decided_by_designation = actor.designation
    match.decided_by_office_code = actor.office_code


def _close_alert(
    session: Session, match: CaseEntryMatch, actor_user_id: uuid.UUID | None, reason: str
) -> None:
    from aslms.services import alerts

    if match.alert_id is None:
        return
    alert = session.get(Alert, match.alert_id)
    if alert is not None and AlertStatus(alert.status) in alerts.OPEN_STATUSES:
        alerts.close_alert(session, alert, AlertStatus.DONE, reason, actor_user_id=actor_user_id)


def _lock_pair(session: Session, a: Case, b: Case | None) -> None:
    """Both case rows, in id order (no deadlock with another pair)."""
    for c in sorted([x for x in (a, b) if x is not None], key=lambda x: str(x.id)):
        lock_case(session, c)


def _queue_dossier(session: Session, case: Case, user: User) -> bool:
    from aslms.services import napix_window

    return queue.enqueue(
        session,
        FetchKind.DOSSIER,
        case.cnr,
        queue.PRIORITY["request"],
        requeue=True,
        lane=FetchLane.REQUEST,
        requested_by=napix_window.user_id_of(user),
    )


def confirm(
    session: Session,
    actor: Actor,
    user: User,
    case: Case,
    match_id: Any,
    *,
    office_code: str | None = None,
) -> CaseEntryMatch:
    """This Is Our Case (decision 40), by the holder rule with `cases.enter`. The manual case takes the CNR (no court
    row), or absorbs a court row never owned and holding no portal record, or (otherwise) nothing moves and the result
    is `held_elsewhere`. The dossier is queued; the link completes when it applies (`on_dossier_applied`)."""
    from aslms.services import case_entry

    access.require(session, user, Permission.CASES_ENTER)
    entry, match = _match_of(session, case, match_id)
    member = case_entry.holder_member(session, user, case, Permission.CASES_ENTER, office_code)
    court_row = session.scalar(
        select(Case).where(Case.cnr == match.cnr, Case.merged_into_case_id.is_(None), Case.id != case.id)
    )
    _lock_pair(session, case, court_row)
    session.refresh(entry)
    session.refresh(match)
    session.refresh(case)
    if EntryMatchStatus(match.status) != OPEN:
        raise conflict("decided", "this court record was already decided")
    if CaseEntryState(entry.state) != CaseEntryState.MANUAL or case.cnr is not None:
        raise conflict("not_manual", "the case is already linked to a court record")
    act = access.actor_as(actor, member)
    if court_row is None:
        case_dedupe.adopt(session, case, match.cnr)
        result = LINKED
        detail: dict[str, Any] = {}
    else:
        out = case_dedupe.merge_court_row(session, court_row, case, act)
        if isinstance(out, case_dedupe.MergeResult):
            result = MERGED
            detail = {
                "court_case_ref_no": court_row.ref_no,
                "entries": out.entries,
                "links_moved": out.links_moved,
                "recommendations_expired": out.recommendations_expired,
            }
        else:
            result = HELD_ELSEWHERE
            primary = primary_owner(session, court_row)
            holder = session.get(Office, primary.office_id) if primary is not None else None
            detail = {
                "court_case_ref_no": court_row.ref_no,
                "holder": {"code": holder.code, "name": holder.name} if holder is not None else None,
                "records": out.records,
            }
    session.refresh(match)
    _decide(match, act, EntryMatchStatus.CONFIRMED, None)
    match.result = result
    if court_row is not None and match.court_case_id is None:
        match.court_case_id = court_row.id
    queued = False
    if result in (LINKED, MERGED):
        entry.recheck_next_at = None  # the dossier links it; no more re-checks
        session.flush()
        session.refresh(case)
        queued = _queue_dossier(session, case, user)
    _close_alert(session, match, user.id, "confirmed")
    write_audit(
        session,
        act,
        "case_entry.match_confirmed",
        "case_entry_match",
        match.id,
        case_id=case.id,
        after={"cnr": match.cnr, "result": result, "dossier_queued": queued, **detail},
    )
    session.flush()
    if result == HELD_ELSEWHERE and court_row is not None:
        _rescore(session, [court_row.id])  # the hold-back ends; the court row is someone else's to hold
    return match


def reject(
    session: Session,
    actor: Actor,
    user: User,
    case: Case,
    match_id: Any,
    *,
    remark: str | None,
    office_code: str | None = None,
) -> CaseEntryMatch:
    """Not Our Case (decision 40): a remark of 3 to 500 characters; the CNR is never proposed again for this entry;
    the hold-back of its court row ends; the re-check ladder goes on."""
    from aslms.services import case_entry

    access.require(session, user, Permission.CASES_ENTER)
    text_ = (remark or "").strip()
    if not MIN_REMARK <= len(text_) <= MAX_REMARK:
        raise bad(f"remark must be {MIN_REMARK} to {MAX_REMARK} characters", "bad_field")
    entry, match = _match_of(session, case, match_id)
    member = case_entry.holder_member(session, user, case, Permission.CASES_ENTER, office_code)
    lock_case(session, case)
    session.refresh(match)
    if EntryMatchStatus(match.status) != OPEN:
        raise conflict("decided", "this court record was already decided")
    act = access.actor_as(actor, member)
    _decide(match, act, EntryMatchStatus.REJECTED, text_)
    session.flush()
    _close_alert(session, match, user.id, "rejected")
    write_audit(
        session,
        act,
        "case_entry.match_rejected",
        "case_entry_match",
        match.id,
        case_id=case.id,
        after={"cnr": match.cnr, "remark": text_},
    )
    session.flush()
    if match.court_case_id is not None:
        _rescore(session, [match.court_case_id])
    return match


def supersede_open(session: Session, entry: CaseEntry, reason: str) -> int:
    """An open candidate the entry no longer fits (its court or number corrected): `superseded`, its alert closed
    `expired`, its court row's hold-back lifted. Returns the count."""
    from aslms.services import alerts

    rows = list(
        session.scalars(
            select(CaseEntryMatch).where(CaseEntryMatch.entry_id == entry.id, CaseEntryMatch.status == OPEN)
        ).all()
    )
    for m in rows:
        m.status = EntryMatchStatus.SUPERSEDED
        m.decided_at = _now()
        m.decision_remark = reason[:500]
        if m.alert_id is not None:
            alert = session.get(Alert, m.alert_id)
            if alert is not None and AlertStatus(alert.status) in alerts.OPEN_STATUSES:
                alerts.close_alert(session, alert, AlertStatus.EXPIRED, reason)
    session.flush()
    _rescore(session, [m.court_case_id for m in rows if m.court_case_id is not None])
    return len(rows)


# ------------------------------------------------------------------------------------------------ the link completes


def confirmed_match(session: Session, entry: CaseEntry, cnr: str) -> CaseEntryMatch | None:
    """The entry's match for this CNR that its holder confirmed with This Is Our Case, if any."""
    return session.scalar(
        select(CaseEntryMatch)
        .where(
            CaseEntryMatch.entry_id == entry.id,
            CaseEntryMatch.cnr == cnr,
            CaseEntryMatch.status == EntryMatchStatus.CONFIRMED,
        )
        .order_by(CaseEntryMatch.decided_at.desc())
        .limit(1)
    )


def on_dossier_applied(session: Session, case: Case) -> bool:
    """Called after a dossier applies to a case: an entry still `manual` whose case now holds the court's CNR and a
    full record becomes `court` only when its holder confirmed that very CNR with This Is Our Case (decisions 37 and
    40; owner decision 9). Then the version `court_linked` holds the typed values as they stood, the ladder stops,
    one `case_entry.linked` audit row and the event `court_record_linked` are written. Ownership and custody do not
    change. Without a confirmed match nothing links (a warning is logged). True when it linked."""
    if not case.cnr or case.last_full_refresh_at is None:
        return False
    entry = session.scalar(
        select(CaseEntry).where(CaseEntry.case_id == case.id, CaseEntry.state == CaseEntryState.MANUAL)
    )
    if entry is None:
        return False
    match = confirmed_match(session, entry, case.cnr)
    if match is None:
        log.warning("manual entry not linked: no confirmed match", case_id=str(case.id), cnr=case.cnr)
        return False
    now = _now()
    values = _values(session, entry)
    entry.state = CaseEntryState.COURT
    entry.linked_at = now
    entry.linked_by_user_id = match.decided_by_user_id
    entry.recheck_next_at = None
    entry.current_version += 1
    session.flush()
    session.add(
        CaseEntryVersion(
            entry_id=entry.id,
            version=entry.current_version,
            kind=CaseEntryVersionKind.COURT_LINKED,
            values=values,
            changed=[],
            reason=None,
            acting_membership_id=None,
            **snapshot(SYSTEM),
        )
    )
    session.flush()
    if match.result is None:
        match.result = LINKED
    write_audit(
        session,
        SYSTEM,
        "case_entry.linked",
        "case_entry",
        entry.id,
        case_id=case.id,
        after={
            "cnr": case.cnr,
            "ref_no": case.ref_no,
            "match_id": str(match.id),
            "version": entry.current_version,
        },
    )
    from aslms.services.cases import emit_event

    emit_event(
        session,
        EventType.COURT_RECORD_LINKED,
        case,
        {"entry_id": str(entry.id), "cnr": case.cnr, "ref_no": case.ref_no},
        dedupe=f"court_record_linked:{entry.id}",
    )
    session.flush()
    return True


# ------------------------------------------------------------------------------------------------ reading


def matches_for(session: Session, case: Case, entry: CaseEntry) -> list[dict[str, Any]]:
    """The entry's link candidates, newest first (the holder's view): the court's summary, how it was found, the
    decision; a court row is named by its ASLMS number."""
    rows = list(
        session.scalars(
            select(CaseEntryMatch)
            .where(CaseEntryMatch.entry_id == entry.id)
            .order_by(CaseEntryMatch.created_at.desc(), CaseEntryMatch.id)
        ).all()
    )
    out: list[dict[str, Any]] = []
    for m in rows:
        court_row = session.get(Case, m.court_case_id) if m.court_case_id else None
        out.append(
            {
                "id": m.id,
                "cnr": m.cnr,
                "found_by": EntryMatchSource(m.found_by).value,
                "status": EntryMatchStatus(m.status).value,
                "result": m.result,
                "summary": dict(m.summary or {}),
                "court_case_ref_no": court_row.ref_no if court_row is not None else None,
                "created_at": m.created_at,
                "decided_at": m.decided_at,
                "decision_remark": m.decision_remark,
                "decided_by": m.decided_by_name,
            }
        )
    return out


def status(session: Session, settings: Settings, now: datetime | None = None) -> dict[str, Any]:
    """`aslms case-entries status`: the entries by state and family, the re-checks due now and the open candidates."""
    from aslms.services import data_health

    now = now or _now()
    block = data_health.manual_entries(session, now)
    block["due_now"] = due_counts(session, now)
    block["caps"] = caps_of(settings)
    block["open_candidates"] = int(
        session.scalar(select(func.count()).select_from(CaseEntryMatch).where(CaseEntryMatch.status == OPEN))
        or 0
    )
    return block


__all__ = [
    "candidates_for_court_row",
    "confirm",
    "due",
    "enqueue_due",
    "held_back_condition",
    "holding_case",
    "is_held_back",
    "next_rung",
    "confirmed_match",
    "on_dossier_applied",
    "recheck",
    "reject",
    "run_job",
]
