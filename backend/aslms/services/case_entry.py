"""Cases entered by hand for any court, looked up in ASLMS and NAPIX first (design `manual-case-entry`, round 3,
decisions 28 to 38, 42 and 45; backlog row 295).

- **Lookup** (decisions 30 to 32 and 53): the local checks first, with no guard and no call (a case holding the CNR or
  the number key in that court, an open manual entry with the typed CNR, the same person's identical court search of
  the last `ENTRY_LOOKUP_TTL_MINUTES` that found nothing); then, only for a court with a NAPIX family, one court search
  through the court's family client (`integration/napix/`), stored through `court_search.store_search_rows` and
  `fetch_dossier` like any court search, with one `case.search_court` audit row (`via: "entry"`). A refusal or a
  failure is the `unavailable` outcome with its reason, never an error. Every lookup writes one `case_entry_lookups`
  row; it never creates a manual case. `plan_lookup` reads only, so the router can take a NAPIX slot after it.
- **Save** (decisions 28, 29, 32, 34 to 36): the lookup is checked again (same person, unexpired, unused), the case
  number lock is taken and the duplicate check runs again. A confirmed court record is claimed with
  `ownership.claim(via_entry=True)`; otherwise a new manual case is made (`first_seen_source = manual`, no CNR, the
  typed number in the number fields, `ref_no` on the court's code), the typed details are projected into the case
  tables and the case is claimed the same way. The claim is the officer's own act for their department, never an
  automatic assignment.
- **Edit Entry** (decision 38), **Update After Hearing** (decision 42) and **Ask the Holding Department** (decision
  33). Every action writes its audit row; nothing is deleted.

`project` is the one writer of the projected columns and is never called on a case in state `court`."""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aslms.core.config import Settings
from aslms.core.errors import IntegrationError, NapixNotFound
from aslms.domain.alerts import Severity
from aslms.domain.cases import (
    AdvocateSide,
    Case,
    CaseAdvocate,
    CaseHearing,
    CaseParty,
    CaseStatus,
    FirstSeenSource,
    HearingSource,
    PartyRole,
)
from aslms.domain.courts import CaseType, Court, NapixFamily
from aslms.domain.entries import (
    CaseEntry,
    CaseEntryLookup,
    CaseEntryLookupOutcome,
    CaseEntryLookupResult,
    CaseEntryOrigin,
    CaseEntryState,
    CaseEntryVersion,
    CaseEntryVersionKind,
    OurSide,
)
from aslms.domain.events import AuditLog
from aslms.domain.insights import InsightGroup
from aslms.domain.org import Office, User
from aslms.domain.ownership import Recommendation, RecommendationStatus, ScoreBand
from aslms.domain.reference import AlertKind, EventType, Permission
from aslms.domain.workflow import Custody
from aslms.services import access, case_dedupe, court_search, next_hearing, ownership
from aslms.services.access import Member
from aslms.services.audit import Actor, snapshot, write_audit
from aslms.services.cases import emit_event, normalise_name, refresh_search_vector
from aslms.services.napix_store import NapixRecorder
from aslms.services.refno import allocate_case_ref_no
from aslms.services.visibility import NotVisibleCase, basis_by_member, require_visible
from aslms.services.workflow_common import (
    WorkflowError,
    bad,
    conflict,
    digest,
    forbidden,
    lock_case,
    primary_owner,
    today_ist,
)

VALUES_VERSION = 1
MAX_NAME = 300
MAX_PURPOSE = 200
MAX_NATURE = 200
MAX_SUBJECT = 500
MAX_PARTIES = 50
MAX_ADVOCATES = 20
MAX_NUMBER = 9_999_999
MIN_YEAR = 1950
MIN_REASON, MAX_REASON = 5, 500
MIN_REMARK, MAX_REMARK = 10, 500
MIN_HAPPENED, MAX_HAPPENED = 3, 2000
# decision 53: the reasons of an `unavailable` lookup
UNAVAILABLE_REASONS = ("napix_off", "napix_budget", "napix_busy", "search_limit", "timeout", "gateway")
# Round 3 (review finding 4) held District Court lookups (`unavailable`, reason `napix_off`, no court call) until the
# queue runner routed District Court dossier, order and status work through the District Court client. Round 4
# (`manual-case-recheck`, decision 48) does, so District Court lookups are live. False holds them again.
DC_LOOKUPS_LIVE = True
ENTRY_ONLY = ("our_side", "subject", "insight_group_id")
IDENTITY = ("court_id", "case_type_id", "number_kind", "number", "year", "number_as_printed", "cnr")
# the identity fields the re-check searches by (decision 41): a correction of one of them restarts the ladder and
# supersedes an open link candidate; `number_as_printed` is how the number reads on paper and changes neither
SEARCH_KEY = ("court_id", "case_type_id", "number_kind", "number", "year", "cnr")
HEARING_OUTCOMES = ("adjourned", "heard", "reserved", "disposed", "other")
FIRST_RECHECK_AFTER_UNAVAILABLE = timedelta(hours=1)  # owner decision 21


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d is not None else None


def _now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------------------------------------ the values


def _strip(v: Any) -> Any:
    return v.strip() if isinstance(v, str) else v


def _blank_none(v: Any) -> Any:
    v = _strip(v)
    return None if v == "" else v


class PartyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=MAX_NAME)

    _s = field_validator("name", mode="before")(_strip)


class PartiesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    petitioners: list[PartyIn] = Field(default_factory=list, max_length=MAX_PARTIES)
    respondents: list[PartyIn] = Field(default_factory=list, max_length=MAX_PARTIES)


class AdvocateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=MAX_NAME)
    counsel_code: str | None = Field(None, max_length=60)
    bar_reg_no: str | None = Field(None, max_length=40)

    _s = field_validator("name", mode="before")(_strip)
    _b = field_validator("counsel_code", "bar_reg_no", mode="before")(_blank_none)


class AdvocatesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ours: list[AdvocateIn] = Field(default_factory=list, max_length=MAX_ADVOCATES)
    other: list[AdvocateIn] = Field(default_factory=list, max_length=MAX_ADVOCATES)


class LastHearingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: date
    what_happened: str = Field(..., min_length=MIN_HAPPENED, max_length=MAX_HAPPENED)
    outcome: Literal["adjourned", "heard", "reserved", "disposed", "other"]
    no_date_reason: str | None = Field(None, max_length=300)


class EntryValues(BaseModel):
    """The typed record (`case_entry_versions.values`, `values_version` 1): identity, parties and our side, dates,
    subject and grouping, advocates, and the last hearing on a `hearing_update` version. The minimum is a CNR, or a
    case type, number and year."""

    model_config = ConfigDict(extra="forbid")
    values_version: Literal[1] = VALUES_VERSION
    court_id: uuid.UUID
    case_type_id: uuid.UUID | None = None
    number_kind: Literal["registration", "filing"] = "registration"
    number: int | None = Field(None, ge=1, le=MAX_NUMBER)
    year: int | None = Field(None, ge=MIN_YEAR, le=2100)
    number_as_printed: str | None = Field(None, max_length=80)
    cnr: str | None = None
    parties: PartiesIn = Field(default_factory=PartiesIn)
    our_side: OurSide | None = None
    filing_date: date | None = None
    status: Literal["pending", "disposed"] = "pending"
    next_hearing_date: date | None = None
    next_purpose: str | None = Field(None, max_length=MAX_PURPOSE)
    decision_date: date | None = None
    disposal_nature: str | None = Field(None, max_length=MAX_NATURE)
    subject: str | None = Field(None, max_length=MAX_SUBJECT)
    insight_group_id: uuid.UUID | None = None
    advocates: AdvocatesIn = Field(default_factory=AdvocatesIn)
    last_hearing: LastHearingIn | None = None

    _b = field_validator(
        "number_as_printed", "cnr", "next_purpose", "disposal_nature", "subject", mode="before"
    )(_blank_none)

    @field_validator("cnr")
    @classmethod
    def _cnr(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.upper()
        if not court_search.CNR_RE.match(v):
            raise ValueError("cnr is four letters and twelve digits")
        return v

    @model_validator(mode="after")
    def _minimum(self) -> EntryValues:
        has_number = self.case_type_id is not None and self.number is not None and self.year is not None
        if not (self.cnr or has_number):
            raise ValueError("give the CNR, or the case type, number and year")
        if (self.number is None) != (self.year is None):
            raise ValueError("number and year go together")
        if self.year is not None and self.year > today_ist().year + 1:
            raise ValueError("year cannot be after next year")
        if self.status == "pending" and (self.decision_date or self.disposal_nature):
            raise ValueError("decision_date and disposal_nature are for a disposed case")
        if self.status == "disposed" and self.next_hearing_date is not None:
            raise ValueError("a disposed case has no next hearing")
        return self


def parse_values(raw: dict[str, Any] | EntryValues) -> EntryValues:
    if isinstance(raw, EntryValues):
        return raw
    try:
        return EntryValues.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()))
        message = str(first.get("msg") or exc).removeprefix("Value error, ")
        raise bad(f"{where}: {message}" if where else message, "bad_values") from exc


def values_json(v: EntryValues) -> dict[str, Any]:
    return v.model_dump(mode="json")


# ------------------------------------------------------------------------------------------------ lookup


@dataclass
class LookupPlan:
    """What `plan_lookup` read: the acting membership and department, the court and identity, and the outcome when
    the local checks already decide it (no call needed)."""

    member: Member
    dept: Office
    court: Court
    family: str | None
    kind: str  # cnr | case_number | filing
    request: dict[str, Any]
    case_type: CaseType | None = None
    cnr: str | None = None
    number: int | None = None
    year: int | None = None
    outcome: str | None = None
    case: Case | None = None
    holder: Office | None = None
    reused: bool = False
    candidates: list[dict[str, Any]] = field(default_factory=list)
    # an `unavailable` outcome decided without a call (a held District Court lookup)
    reason: str | None = None


def _family(court: Court) -> str | None:
    return NapixFamily(court.napix_family).value if court.napix_family else None


def _court(session: Session, court_id: Any) -> Court:
    try:
        cid = court_id if isinstance(court_id, uuid.UUID) else uuid.UUID(str(court_id))
    except (TypeError, ValueError) as exc:
        raise bad("court_id is not a court", "bad_field") from exc
    court = session.get(Court, cid)
    if court is None or not court.is_active:
        raise bad("court_id is not an active court", "bad_field")
    return court


def _case_type(session: Session, court: Court, case_type_id: Any) -> CaseType:
    try:
        tid = case_type_id if isinstance(case_type_id, uuid.UUID) else uuid.UUID(str(case_type_id))
    except (TypeError, ValueError) as exc:
        raise bad("case_type_id is required", "bad_field") from exc
    ct = session.get(CaseType, tid)
    if ct is None or ct.court_id != court.id or not ct.is_active:
        raise bad("case_type_id is not an active case type of this court", "bad_field")
    if court.napix_family and ct.case_type_code is None:
        raise bad("the case type has no court code", "bad_field")
    return ct


def _int(v: Any, name: str, low: int, high: int) -> int:
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError) as exc:
        raise bad(f"{name} is required", "bad_field") from exc
    if not low <= n <= high:
        raise bad(f"{name} is {low} to {high}", "bad_field")
    return n


def check_typed_cnr(court: Court, cnr: Any) -> str:
    """Decision 34: the CNR pattern, offered only for High Court seats and Assam district courts, and the chosen
    court's `est_code` as its prefix (400 `cnr_court_mismatch`)."""
    value = str(cnr or "").strip().upper()
    if not court_search.CNR_RE.match(value):
        raise bad("not a CNR: four letters and twelve digits", "bad_field")
    if not court.napix_family or not court.est_code:
        raise bad("a CNR is entered only for High Court seats and district courts", "bad_field")
    if not value.startswith(court.est_code.upper()):
        raise bad(f"the CNR does not begin with the court's code {court.est_code}", "cnr_court_mismatch")
    return value


def _active_rows(session: Session, case: Case) -> list[Any]:
    from aslms.domain.ownership import CaseOwnership, OwnershipStatus

    return list(
        session.scalars(
            select(CaseOwnership).where(
                CaseOwnership.case_id == case.id, CaseOwnership.status == OwnershipStatus.ACTIVE
            )
        ).all()
    )


def classify(session: Session, case: Case, dept: Office) -> tuple[str, Office | None]:
    """Decision 32 for one case: `already_held` (the acting department holds it), `held_elsewhere` (another
    department is its primary owner) or `found` (unclaimed)."""
    rows = _active_rows(session, case)
    if any(r.office_id == dept.id for r in rows):
        return CaseEntryLookupResult.ALREADY_HELD.value, dept
    primary = primary_owner(session, case)
    if primary is not None:
        return CaseEntryLookupResult.HELD_ELSEWHERE.value, session.get(Office, primary.office_id)
    return CaseEntryLookupResult.FOUND.value, None


RANK = {"already_held": 0, "held_elsewhere": 1, "found": 2}


def _strongest(session: Session, cases: list[Case], dept: Office) -> tuple[str, Case, Office | None] | None:
    """The strongest outcome among the cases (decision 32). A court row held back for an open link candidate counts
    as the case entered by hand that holds it (round 4, decision 39), so no second department claims the dispute
    while the holder decides."""
    from aslms.services import entry_recheck

    best: tuple[str, Case, Office | None] | None = None
    for c in cases:
        c = entry_recheck.holding_case(session, c) or c
        outcome, holder = classify(session, c, dept)
        if best is None or RANK[outcome] < RANK[best[0]]:
            best = (outcome, c, holder)
    return best


def unclaimed_records(session: Session, cases: list[Case], dept: Office) -> list[Case]:
    """The distinct unclaimed court records among the cases (each read as `_strongest` reads it): more than one is
    several court records, never decided for the asker (design: several rows are candidates the officer picks from)."""
    from aslms.services import entry_recheck

    out: list[Case] = []
    for c in cases:
        c = entry_recheck.holding_case(session, c) or c
        if classify(session, c, dept)[0] == "found" and all(o.id != c.id for o in out):
            out.append(c)
    return out


def _live(stmt):
    return stmt.where(Case.merged_into_case_id.is_(None))


def _compact(value: str | None) -> str:
    return re.sub(r"\s+", "", (value or "").upper())


def local_cases(
    session: Session,
    court: Court,
    *,
    kind: str,
    cnr: str | None = None,
    case_type: CaseType | None = None,
    number: int | None = None,
    year: int | None = None,
    exclude: uuid.UUID | None = None,
) -> list[Case]:
    """Decision 32, the local half: the cases (court cases and manual entries alike) holding the CNR or the typed CNR
    of an open manual entry, or the number key (or filing key) in that court."""
    found: list[Case] = []
    if kind == "cnr" and cnr:
        held = session.scalar(_live(select(Case).where(Case.cnr == cnr)))
        if held is not None:
            found.append(held)
        typed = session.scalar(
            _live(
                select(Case)
                .join(CaseEntry, CaseEntry.case_id == Case.id)
                .where(CaseEntry.typed_cnr == cnr, CaseEntry.state == CaseEntryState.MANUAL)
            )
        )
        if typed is not None and all(t.id != typed.id for t in found):
            found.append(typed)
    elif kind == "case_number" and case_type is not None:
        key = case_dedupe.number_key(
            court_id=court.id,
            case_type_text=case_type.short_name or case_type.type_name,
            case_type_id=case_type.id,
            reg_no=number,
            reg_year=year,
        )
        conds = [case_dedupe.key_condition(key)]
        alt = _compact(case_type.short_name)
        if alt:
            conds.append(
                and_(
                    Case.court_id == court.id,
                    Case.reg_no == number,
                    Case.reg_year == year,
                    func.upper(func.regexp_replace(Case.case_type_text, r"\s", "", "g")) == alt,
                )
            )
        found = list(
            session.scalars(_live(select(Case).where(or_(*conds))).order_by(Case.created_at, Case.id)).all()
        )
    elif kind == "filing" and case_type is not None:
        types = [Case.filing_case_type_id == case_type.id]
        alt = _compact(case_type.short_name)
        if alt:
            types.append(func.upper(func.regexp_replace(Case.filing_case_type_text, r"\s", "", "g")) == alt)
        found = list(
            session.scalars(
                _live(
                    select(Case).where(
                        Case.court_id == court.id,
                        Case.filing_no == number,
                        Case.filing_year == year,
                        or_(*types),
                    )
                ).order_by(Case.created_at, Case.id)
            ).all()
        )
    return [c for c in found if exclude is None or c.id != exclude]


def _request_of(court: Court, kind: str, ct: CaseType | None, cnr, number, year) -> dict[str, Any]:
    if kind == "cnr":
        return {"court_id": str(court.id), "cnr": cnr}
    return {
        "court_id": str(court.id),
        "case_type_id": str(ct.id) if ct else None,
        "number": number,
        "year": year,
        "number_kind": "filing" if kind == "filing" else "registration",
    }


def _search_request(plan: LookupPlan) -> dict[str, Any]:
    """The court-search shape of the request (as Search writes it in `case.search_court`), for the audit row and the
    reuse of a recent identical search."""
    est = plan.court.est_code
    if plan.kind == "cnr":
        return {"cnr": plan.cnr, "est_code": est}
    code = str(plan.case_type.case_type_code) if plan.case_type and plan.case_type.case_type_code else None
    if plan.kind == "filing":
        return {"case_type": code, "fil_no": plan.number, "fil_year": plan.year, "est_code": est}
    return {"case_type": code, "reg_no": plan.number, "reg_year": plan.year, "est_code": est}


def _same_search(plan: LookupPlan, after: dict[str, Any], default_est: str) -> bool:
    """`default_est` is the configured High Court seat (`NAPIX_EST_CODE`): a Search row written before searches named
    their court searched that seat (row 306, round 3 advisory: no `GAHC01` literal)."""
    if after.get("kind") != plan.kind:
        return False
    req = after.get("request") or {}
    if (req.get("est_code") or default_est) != plan.court.est_code:
        return False
    if plan.kind == "cnr":
        return str(req.get("cnr") or "").strip().upper() == plan.cnr
    ct = plan.case_type
    names = {str(ct.case_type_code)} | ({_compact(ct.short_name)} if ct.short_name else set())
    asked = str(req.get("case_type") or "").strip()
    if asked not in names and _compact(asked) not in names:
        return False
    no_key, year_key = ("fil_no", "fil_year") if plan.kind == "filing" else ("reg_no", "reg_year")
    try:
        return int(req.get(no_key)) == plan.number and int(req.get(year_key)) == plan.year
    except (TypeError, ValueError):
        return False


def _recent_not_found(session: Session, user: User, plan: LookupPlan, settings: Settings) -> bool:
    """Decision 30: the same person's identical court search of the last `ENTRY_LOOKUP_TTL_MINUTES` that the court
    answered with nothing is reused, so "Not Found? Enter This Case" costs no second call."""
    since = _now() - timedelta(minutes=settings.entry_lookup_ttl_minutes)
    rows = session.scalars(
        select(AuditLog.after).where(
            AuditLog.actor_user_id == user.id,
            AuditLog.action == "case.search_court",
            AuditLog.created_at >= since,
            AuditLog.after["outcome"].astext == "not_found",
            AuditLog.after["kind"].astext == plan.kind,
        )
    ).all()
    return any(_same_search(plan, after or {}, settings.napix_est_code) for after in rows)


def plan_lookup(
    session: Session, user: User | Member, body: dict[str, Any], settings: Settings
) -> LookupPlan:
    """Reads only (no write, no call): validates the request, picks the acting membership (`cases.enter`), runs the
    local checks and the reuse of a recent identical search. `plan.outcome` is set when no court call is needed."""
    access.require(session, user, Permission.CASES_ENTER)
    member, dept = ownership.acting_member(session, user, body.get("office_code"), Permission.CASES_ENTER)
    court = _court(session, body.get("court_id"))
    family = _family(court)
    if body.get("cnr"):
        if any(body.get(k) is not None for k in ("case_type_id", "number", "year")):
            raise bad("give the CNR or the case type, number and year, not both", "bad_field")
        cnr = check_typed_cnr(court, body.get("cnr"))
        plan = LookupPlan(
            member, dept, court, family, "cnr", _request_of(court, "cnr", None, cnr, None, None)
        )
        plan.cnr = cnr
    else:
        kind = "filing" if str(body.get("number_kind") or "registration") == "filing" else "case_number"
        if body.get("number_kind") not in (None, "registration", "filing"):
            raise bad("number_kind is registration or filing", "bad_field")
        if body.get("case_type_id") is None:
            types = session.scalar(
                select(func.count())
                .select_from(CaseType)
                .where(CaseType.court_id == court.id, CaseType.is_active)
            )
            if not types:
                raise bad("the court's case types are not loaded yet", "no_case_types")
        ct = _case_type(session, court, body.get("case_type_id"))
        number = _int(body.get("number"), "number", 1, MAX_NUMBER)
        year = _int(body.get("year"), "year", MIN_YEAR, today_ist().year + 1)
        plan = LookupPlan(
            member, dept, court, family, kind, _request_of(court, kind, ct, None, number, year), case_type=ct
        )
        plan.number, plan.year = number, year
    held = local_cases(
        session,
        court,
        kind=plan.kind,
        cnr=plan.cnr,
        case_type=plan.case_type,
        number=plan.number,
        year=plan.year,
    )
    best = _strongest(session, held, dept)
    if best is not None:
        plan.outcome, plan.case, plan.holder = best
        if best[0] == CaseEntryLookupResult.FOUND.value:
            several = unclaimed_records(session, held, dept)
            if (
                len(several) > 1
            ):  # several unclaimed court records: the officer picks one, as after a court search
                plan.case, plan.candidates = None, [_summary_row(c) for c in several]
        return plan
    if family is None:
        plan.outcome = CaseEntryLookupResult.NOT_COVERED.value
        return plan
    if family == NapixFamily.DC.value and not DC_LOOKUPS_LIVE:
        plan.outcome, plan.reason = CaseEntryLookupResult.UNAVAILABLE.value, "napix_off"
        return plan
    if isinstance(user, User) and _recent_not_found(session, user, plan, settings):
        plan.outcome, plan.reused = CaseEntryLookupResult.NOT_FOUND.value, True
    return plan


def _write_lookup(
    session: Session,
    user: User | Member,
    plan: LookupPlan,
    settings: Settings,
    *,
    outcome: str,
    calls: int = 0,
    reason: str | None = None,
    case: Case | None = None,
    holder: Office | None = None,
    candidates: list[dict[str, Any]] | None = None,
) -> CaseEntryLookup:
    now = _now()
    row = CaseEntryLookup(
        user_id=user.user.id if isinstance(user, Member) else user.id,
        membership_id=plan.member.membership_id,
        court_id=plan.court.id,
        request=plan.request,
        family=NapixFamily(plan.family) if plan.family else None,
        outcome=CaseEntryLookupResult(outcome),
        reason=reason,
        found_case_id=case.id if case is not None else None,
        held_by_office_id=holder.id if holder is not None and outcome == "held_elsewhere" else None,
        candidates=candidates or [],
        calls=calls,
        expires_at=now + timedelta(minutes=settings.entry_lookup_ttl_minutes),
    )
    session.add(row)
    session.flush()
    return row


def record(
    session: Session,
    actor: Actor,
    user: User | Member,
    plan: LookupPlan,
    settings: Settings,
    *,
    via: str = "entry",
    audit_extra: dict[str, Any] | None = None,
) -> CaseEntryLookup:
    """A lookup the local checks decided (no call): the lookup row, and for an answer from the database or a reused
    search one `case.search_court` audit row with `calls: 0` (not counted against the hourly searches). `via` is
    `entry`, or `import` for a row of a department's sheet (round 6, with `audit_extra` naming the import and row)."""
    if plan.outcome is None:
        raise ValueError("record() needs a decided plan")
    if plan.outcome == CaseEntryLookupResult.UNAVAILABLE.value:
        return record_unavailable(session, actor, user, plan, plan.reason or "gateway", settings)
    row = _write_lookup(
        session,
        user,
        plan,
        settings,
        outcome=plan.outcome,
        case=plan.case,
        holder=plan.holder,
        candidates=plan.candidates,
    )
    if plan.outcome != CaseEntryLookupResult.NOT_COVERED.value:
        write_audit(
            session,
            access.actor_as(actor, plan.member),
            "case.search_court",
            "napix_search",
            None,
            after={
                "kind": plan.kind,
                "request": _search_request(plan),
                "via": via,
                "calls": 0,
                "results": len(plan.candidates) or (1 if plan.case is not None else 0),
                "created": 0,
                "outcome": "not_found" if plan.outcome == "not_found" else "ok",
                "source": "reused" if plan.reused else "local",
                "lookup_id": str(row.id),
                **(audit_extra or {}),
            },
            case_id=plan.case.id if plan.case is not None else None,
        )
        session.flush()
    return row


def record_unavailable(
    session: Session, actor: Actor, user: User | Member, plan: LookupPlan, reason: str, settings: Settings
) -> CaseEntryLookup:
    """Decision 53: a refused lookup (switch off, the family's quota floor, the person's hourly limit, every NAPIX
    slot busy) is the `unavailable` outcome with its reason; nothing else is written, as for a refused search."""
    if reason not in UNAVAILABLE_REASONS:
        reason = "gateway"
    return _write_lookup(session, user, plan, settings, outcome="unavailable", reason=reason)


def reason_of(exc: BaseException) -> str:
    """The `unavailable` reason of a refusal or failure (decision 53)."""
    code = getattr(exc, "code", None)
    if code in ("napix_off", "napix_budget", "napix_busy", "search_limit"):
        return code
    if code == "napix_timeout" or isinstance(exc, TimeoutError):
        return "timeout"
    return "gateway"


def _summary_row(case: Case) -> dict[str, Any]:
    return {
        "case_id": str(case.id),
        "ref_no": case.ref_no,
        "cnr": case.cnr,
        "case_no_text": case.case_no_text,
        "petitioner_summary": case.petitioner_summary,
        "respondent_summary": case.respondent_summary,
    }


async def search(
    session: Session,
    actor: Actor,
    user: User,
    plan: LookupPlan,
    *,
    client: Any,
    hc: Any,
    recorder: NapixRecorder,
    settings: Settings,
    via: str = "entry",
    audit_extra: dict[str, Any] | None = None,
    origin: Any = None,
) -> CaseEntryLookup:
    """The court half of a lookup (the caller holds a NAPIX slot and has passed the guard): one Search by CNR, by
    Case Number or by Filing Number through the court's family client, stored as any court search; the found case's
    dossier fetched; the outcome classified (decision 32); one `case.search_court` audit row with `via: "entry"`.
    A sheet's queued lookup (round 6) passes `via="import"`, its import and row in `audit_extra`, and the queue row's
    origin (what the search spawns inherits the queue row's lane and person)."""
    from aslms.integration.napix.dc import NapixDistrictCourt

    court = plan.court
    if plan.family == NapixFamily.DC.value:
        source = NapixDistrictCourt(client, settings.napix_dc_state_code)
    else:
        source = hc.for_codes(court.est_code) if court.est_code and court.est_code != hc.est_code else hc
    origin = origin or court_search.request_origin(user)
    calls_before = recorder.calls
    outcome, case, holder, candidates, error = "not_found", None, None, [], None
    try:
        outcome, case, holder, candidates = await asyncio.wait_for(
            _court_search(session, plan, source, origin, recorder), settings.napix_search_timeout_seconds
        )
    except NapixNotFound:
        outcome = "not_found"
    except (IntegrationError, TimeoutError) as exc:
        outcome, error = "unavailable", exc
    calls = recorder.calls - calls_before
    row = _write_lookup(
        session,
        user,
        plan,
        settings,
        outcome=outcome,
        calls=calls,
        reason=reason_of(error) if error is not None else None,
        case=case,
        holder=holder,
        candidates=candidates,
    )
    after: dict[str, Any] = {
        "kind": plan.kind,
        "request": _search_request(plan),
        "via": via,
        "calls": calls,
        "results": len(candidates) or (1 if case is not None else 0),
        "created": 0,
        "outcome": f"failed:{court_search._failure_code(error)}"
        if error is not None
        else ("not_found" if outcome == "not_found" else "ok"),
        "source": "court",
        "lookup_id": str(row.id),
        **(audit_extra or {}),
    }
    if error is not None:
        after["error"] = str(error)[:300]
    court_search._finish(
        session,
        access.actor_as(actor, plan.member),
        recorder,
        action="case.search_court",
        entity_type="napix_search",
        entity_id=None,
        case_id=case.id if case is not None else None,
        after=after,
    )
    return row


async def _court_search(
    session: Session, plan: LookupPlan, source: Any, origin: Any, recorder: NapixRecorder | None = None
) -> tuple[str, Case | None, Office | None, list[dict[str, Any]]]:
    court = plan.court
    if plan.kind == "cnr":
        fetched = await court_search.fetch_dossier(
            session,
            source,
            court,
            plan.cnr,
            source=FirstSeenSource.SEARCH,
            origin=origin,
            recorder=recorder,
        )
        outcome, case, holder = _strongest(session, [fetched.case], plan.dept)
        return outcome, case, holder, []
    code = plan.case_type.case_type_code
    if plan.kind == "filing":
        if plan.family == NapixFamily.DC.value:
            rows = await source.search_filing(court.est_code, code, plan.number, plan.year)
        else:
            rows = await source.search_filing(code, plan.number, plan.year)
    elif plan.family == NapixFamily.DC.value:
        rows = await source.search_case_number(court.est_code, code, plan.number, plan.year)
    else:
        rows = await source.search_case_number(code, plan.number, plan.year)
    report = court_search.store_search_rows(session, court, rows)
    if plan.kind == "filing":
        exact = [c for c in report.cases if c.filing_no == plan.number and c.filing_year == plan.year]
    else:
        exact = [c for c in report.cases if c.reg_no == plan.number and c.reg_year == plan.year]
    if not exact:
        return "not_found", None, None, []
    best = _strongest(session, exact, plan.dept)
    if best is not None and best[0] != "found":
        return best[0], best[1], best[2], []
    if len(exact) > 1:
        return "found", None, None, [_summary_row(c) for c in exact]
    case = exact[0]
    if case.cnr and case.last_full_refresh_at is None:
        try:
            fetched = await court_search.fetch_dossier(
                session,
                source,
                court,
                case.cnr,
                source=FirstSeenSource.SEARCH,
                origin=origin,
                recorder=recorder,
            )
            case = fetched.case
        except NapixNotFound:
            pass  # the row the court listed stays a found court record without its details
    outcome, case, holder = _strongest(session, [case], plan.dept)
    return outcome, case, holder, []


def _band(session: Session, case: Case, dept: Office) -> str | None:
    band = session.scalar(
        select(Recommendation.band)
        .where(
            Recommendation.case_id == case.id,
            Recommendation.office_id == dept.id,
            Recommendation.status == RecommendationStatus.RECOMMENDED,
        )
        .order_by(Recommendation.created_at.desc())
        .limit(1)
    )
    return ScoreBand(band).value if band is not None else None


def _office_ref(office: Office | None) -> dict[str, str] | None:
    return {"code": office.code, "name": office.name} if office is not None else None


def _court_record(session: Session, case: Case) -> dict[str, Any]:
    """A found, unclaimed court record: court information, which the asker may see (decision 51)."""
    court = session.get(Court, case.court_id)
    return {
        "case_id": case.id,
        "ref_no": case.ref_no,
        "cnr": case.cnr,
        "court": court.name if court else None,
        "case_type": case.case_type_text,
        "case_no_text": case.case_no_text,
        "reg_no": case.reg_no,
        "reg_year": case.reg_year,
        "filing_no": case.filing_no,
        "filing_year": case.filing_year,
        "petitioner_summary": case.petitioner_summary,
        "respondent_summary": case.respondent_summary,
        "status": CaseStatus(case.status).value,
        "filing_date": case.filing_date,
        "registration_date": case.registration_date,
        "disposal_date": case.disposal_date,
        "next_hearing_on": case.next_hearing_on,
        "has_details": case.last_full_refresh_at is not None,
    }


def lookup_out(session: Session, row: CaseEntryLookup) -> dict[str, Any]:
    """The answer to the person who asked: the found court record only while it is unclaimed, and only a summary
    (department, ASLMS number, the holder's office) when another department holds it."""
    outcome = CaseEntryLookupResult(row.outcome).value
    out: dict[str, Any] = {
        "lookup_id": row.id,
        "outcome": outcome,
        "reason": row.reason,
        "calls": row.calls,
        "expires_at": row.expires_at,
        "found": None,
        "candidates": list(row.candidates or []),
        "band": None,
        "holder": None,
    }
    case = session.get(Case, row.found_case_id) if row.found_case_id else None
    member = session.get(access.UserMembership, row.membership_id) if row.membership_id else None
    dept = session.get(Office, member.department_id) if member is not None and member.department_id else None
    if case is not None and outcome == "found":
        out["found"] = _court_record(session, case)
        out["band"] = _band(session, case, dept) if dept is not None else None
    elif case is not None and outcome in ("held_elsewhere", "already_held"):
        primary = primary_owner(session, case)
        holding = session.get(Office, primary.office_id) if primary is not None else dept
        custody = session.get(Custody, case.id)
        out["holder"] = {
            "department": _office_ref(holding),
            "ref_no": case.ref_no,
            "office": _office_ref(session.get(Office, custody.holder_office_id))
            if custody is not None
            else None,
            "case_id": case.id if outcome == "already_held" else None,
        }
    return out


async def lookup(
    session: Session,
    actor: Actor,
    user: User,
    body: dict[str, Any],
    settings: Settings,
    *,
    client: Any = None,
    hc: Any = None,
    recorder: NapixRecorder | None = None,
) -> CaseEntryLookup:
    """The whole lookup in one call (the CLI and the service tests; the router splits it to take a NAPIX slot):
    `plan_lookup`, then the guard per family, then `search`."""
    plan = plan_lookup(session, user, body, settings)
    if plan.outcome is not None:
        return record(session, actor, user, plan, settings)
    try:
        court_search.guard(session, user, settings, family=plan.family)
    except court_search.CourtSearchFailure as exc:
        return record_unavailable(session, actor, user, plan, reason_of(exc), settings)
    if client is None or hc is None or recorder is None:
        return record_unavailable(session, actor, user, plan, "gateway", settings)
    return await search(
        session, actor, user, plan, client=client, hc=hc, recorder=recorder, settings=settings
    )


# ------------------------------------------------------------------------------------------------ save


@dataclass
class SaveResult:
    case: Case
    entry: CaseEntry


def _lock_identity(session: Session, court: Court, values: EntryValues, ct: CaseType | None) -> None:
    if values.cnr:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"case-cnr:{values.cnr}"}
        )
    if ct is not None and values.number is not None:
        if values.number_kind == "filing":
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                {"k": f"case-fil:{court.id}:{ct.id}:{values.number}:{values.year}"},
            )
        else:
            case_dedupe.lock_number(
                session,
                court.id,
                case_dedupe.number_key(
                    court_id=court.id,
                    case_type_text=ct.short_name or ct.type_name,
                    case_type_id=ct.id,
                    reg_no=values.number,
                    reg_year=values.year,
                ),
            )


def _duplicates(
    session: Session,
    court: Court,
    values: EntryValues,
    ct: CaseType | None,
    dept: Office,
    *,
    exclude: uuid.UUID | None = None,
) -> tuple[str, Case, Office | None] | None:
    cases: list[Case] = []
    if values.cnr:
        cases += local_cases(session, court, kind="cnr", cnr=values.cnr, exclude=exclude)
    if ct is not None and values.number is not None:
        kind = "filing" if values.number_kind == "filing" else "case_number"
        cases += local_cases(
            session, court, kind=kind, case_type=ct, number=values.number, year=values.year, exclude=exclude
        )
    return _strongest(session, cases, dept)


def _refuse_duplicate(
    best: tuple[str, Case, Office | None] | None, *, confirming: Case | None = None
) -> None:
    """Decision 32 under the lock: held by another department → 409 `held_elsewhere`; by the acting department → 409
    `already_held`; an unclaimed court record that is not the one being confirmed → 400 `bad_values`."""
    if best is None:
        return
    outcome, case, holder = best
    if outcome == "held_elsewhere":
        raise conflict(
            "held_elsewhere",
            f"{holder.name if holder else 'Another department'} holds this case as {case.ref_no}",
        )
    if outcome == "already_held":
        raise conflict("already_held", f"your department already holds this case as {case.ref_no}")
    if confirming is None or case.id != confirming.id:
        raise bad(
            "the court record of this case is held in ASLMS unclaimed: confirm and claim it instead",
            "bad_values",
        )


def _check_identity(lookup: CaseEntryLookup, values: EntryValues) -> None:
    req = lookup.request or {}
    if str(values.court_id) != str(lookup.court_id):
        raise bad("the court differs from the lookup: check the court record again", "bad_values")
    if req.get("cnr"):
        if values.cnr != req.get("cnr"):
            raise bad("the CNR differs from the lookup: check the court record again", "bad_values")
        return
    same = (
        str(values.case_type_id) == str(req.get("case_type_id"))
        and values.number == req.get("number")
        and values.year == req.get("year")
        and values.number_kind == (req.get("number_kind") or "registration")
    )
    if not same:
        raise bad("the case number differs from the lookup: check the court record again", "bad_values")


def _check_refs(
    session: Session, court: Court, values: EntryValues, *, changed: Iterable[str] | None = None
) -> CaseType | None:
    """The references and dates of an entry. `changed` (Edit Entry): the fields the correction names; the subject group
    and the next hearing date are then checked only when named, so a stored next hearing that has since passed, or a
    group turned off since, never blocks the correction of another field (decision 38)."""
    named = None if changed is None else set(changed)
    ct = _case_type(session, court, values.case_type_id) if values.case_type_id is not None else None
    if values.cnr:
        check_typed_cnr(court, values.cnr)
    if values.insight_group_id is not None and (named is None or "insight_group_id" in named):
        group = session.get(InsightGroup, values.insight_group_id)
        if group is None or group.kind != "subject" or not group.is_active:
            raise bad("insight_group_id is not an active subject group", "bad_values")
    today = today_ist()
    for name in ("filing_date", "decision_date"):
        d = getattr(values, name)
        if d is not None and (d > today or d.year < MIN_YEAR):
            raise bad(f"{name} cannot be in the future or before {MIN_YEAR}", "bad_values")
    if (
        values.next_hearing_date is not None
        and values.next_hearing_date < today
        and (named is None or "next_hearing_date" in named)
    ):
        raise bad("next_hearing_date cannot be in the past", "bad_values")
    return ct


def _lookup_row(session: Session, user: User, lookup_id: Any) -> CaseEntryLookup:
    try:
        lid = lookup_id if isinstance(lookup_id, uuid.UUID) else uuid.UUID(str(lookup_id))
    except (TypeError, ValueError) as exc:
        raise conflict("lookup_expired", "check the court record again") from exc
    row = session.scalar(select(CaseEntryLookup).where(CaseEntryLookup.id == lid).with_for_update())
    if row is None or row.user_id != user.id:
        raise conflict("lookup_expired", "check the court record again")
    if row.used_at is not None:
        raise conflict("lookup_used", "this lookup was already used to save a case")
    if row.expires_at <= _now():
        raise conflict("lookup_expired", "the lookup is more than its time old: check the court record again")
    return row


def _ladder(
    court: Court, outcome: CaseEntryLookupOutcome, settings: Settings
) -> tuple[datetime | None, date | None]:
    """Decision 41, set at save (the job is round 4): only for a court with a family; daily while the entry is younger
    than `ENTRY_RECHECK_DAILY_DAYS`; the first one hour after an `unavailable` lookup, otherwise the next day."""
    if not court.napix_family:
        return None, None
    now = _now()
    first = now + (
        FIRST_RECHECK_AFTER_UNAVAILABLE
        if outcome == CaseEntryLookupOutcome.UNAVAILABLE
        else timedelta(days=1)
    )
    return first, today_ist() + timedelta(days=settings.entry_recheck_daily_days)


def _short(ct: CaseType | None) -> str:
    return (ct.short_name or ct.type_name)[:60] if ct is not None else ""


def _number_text(values: EntryValues, ct: CaseType | None) -> str | None:
    """Decision 35: `<short type>/<number>/<year>` or the optional Number as Printed. A filing number is marked so its
    key never meets a registration number."""
    if values.number_as_printed:
        return values.number_as_printed[:80]
    if ct is None or values.number is None:
        return None
    text_ = f"{_short(ct)}/{values.number}/{values.year}"
    return f"{text_} (Filing)" if values.number_kind == "filing" else text_


def save(
    session: Session,
    actor: Actor,
    user: User,
    *,
    lookup_id: Any,
    values: dict[str, Any] | EntryValues,
    confirm: bool,
    settings: Settings,
    candidate_cnr: str | None = None,
    office_code: str | None = None,
    unit_code: str | None = None,
    officer_user_id: uuid.UUID | None = None,
    origin: CaseEntryOrigin = CaseEntryOrigin.FORM,
    lookup_row: CaseEntryLookup | None = None,
    import_row_id: uuid.UUID | None = None,
) -> SaveResult:
    """`lookup_row` and `import_row_id` (round 6, `services/case_import.apply` only): the sheet row's own lookup,
    already checked by the apply (its department, unused, under the import's lock), so neither its asker nor its age
    is checked here; the duplicate check under the case number lock runs as for every save."""
    access.require(session, user, Permission.CASES_ENTER)
    member, dept = ownership.acting_member(session, user, office_code, Permission.CASES_ENTER)
    if lookup_row is not None:
        if lookup_row.used_at is not None:
            raise conflict("lookup_used", "this lookup was already used to save a case")
        lookup = lookup_row
    else:
        lookup = _lookup_row(session, user, lookup_id)
    v = parse_values(values)
    _check_identity(lookup, v)
    court = session.get(Court, lookup.court_id)
    ct = _check_refs(session, court, v)
    _lock_identity(session, court, v, ct)
    best = _duplicates(session, court, v, ct, dept)
    outcome = CaseEntryLookupResult(lookup.outcome)
    if confirm:
        if outcome != CaseEntryLookupResult.FOUND:
            raise bad("there is no court record to confirm: save as a manual entry", "bad_values")
        target = _confirm_target(session, lookup, candidate_cnr)
        _refuse_duplicate(best, confirming=target)
        _refuse_duplicate(_strongest(session, [target], dept), confirming=target)
        case = target
        ownership.claim(
            session,
            actor,
            user,
            case,
            office_code=dept.code,
            unit_code=unit_code,
            officer_user_id=officer_user_id,
            via_entry=True,
        )
        entry_outcome = CaseEntryLookupOutcome.FOUND
        state = CaseEntryState.COURT
    else:
        if outcome in (CaseEntryLookupResult.HELD_ELSEWHERE, CaseEntryLookupResult.ALREADY_HELD):
            raise conflict(outcome.value, "this case is already held in ASLMS")
        if outcome == CaseEntryLookupResult.FOUND:
            raise bad(
                "the court record was found: confirm and claim it, or change what you typed", "bad_values"
            )
        _refuse_duplicate(best)
        case = _new_manual_case(session, court, v, ct)
        entry_outcome = CaseEntryLookupOutcome(outcome.value)
        state = CaseEntryState.MANUAL
    act = access.actor_as(actor, member)
    now = _now()
    recheck_next, daily_until = (
        _ladder(court, entry_outcome, settings) if state == CaseEntryState.MANUAL else (None, None)
    )
    entry = CaseEntry(
        case_id=case.id,
        court_id=court.id,
        department_id=dept.id,
        membership_id=member.membership_id,
        origin=origin,
        import_row_id=import_row_id,
        lookup_id=lookup.id,
        lookup_outcome=entry_outcome,
        state=state,
        linked_at=now if state == CaseEntryState.COURT else None,
        linked_by_user_id=user.id if state == CaseEntryState.COURT else None,
        typed_cnr=v.cnr if state == CaseEntryState.MANUAL and v.cnr else None,
        current_version=1,
        our_side=v.our_side,
        subject=v.subject,
        entry_group_id=v.insight_group_id,
        recheck_next_at=recheck_next,
        recheck_daily_until=daily_until,
        **snapshot(act),
    )
    try:
        with session.begin_nested():
            session.add(entry)
            session.flush()
    except IntegrityError as exc:
        raise conflict("already_held", "this case was entered at the same time by someone else") from exc
    _version(session, act, member, entry, CaseEntryVersionKind.ENTERED, v, changed=[], reason=None)
    lookup.used_at = now
    if recheck_next is not None and entry_outcome == CaseEntryLookupOutcome.UNAVAILABLE:
        # owner decision 21: the court could not be checked now; the first re-check is queued for an hour later
        from aslms.services import entry_recheck

        entry_recheck.queue_one(session, entry, not_before=recheck_next)
    if state == CaseEntryState.MANUAL:
        project(session, act, member, case, v)
        ownership.claim(
            session,
            actor,
            user,
            case,
            office_code=dept.code,
            unit_code=unit_code,
            officer_user_id=officer_user_id,
            via_entry=True,
        )
        emit_event(
            session,
            EventType.CASE_ENTERED,
            case,
            {"entry_id": str(entry.id), "office_code": dept.code, "court_id": str(court.id)},
            dedupe=f"case_entered:{entry.id}",
            actor_user_id=user.id,
        )
    write_audit(
        session,
        act,
        "case_entry.created",
        "case_entry",
        entry.id,
        case_id=case.id,
        after={
            "ref_no": case.ref_no,
            "state": state.value,
            "origin": CaseEntryOrigin(origin).value,
            "lookup_outcome": entry_outcome.value,
            "lookup_id": str(lookup.id),
            "court_id": str(court.id),
            "office_code": dept.code,
            **({"import_row_id": str(import_row_id)} if import_row_id is not None else {}),
            "values": values_json(v),
        },
    )
    session.flush()
    return SaveResult(case, entry)


def _confirm_target(session: Session, lookup: CaseEntryLookup, candidate_cnr: str | None) -> Case:
    if lookup.found_case_id is not None and not lookup.candidates:
        return session.get(Case, lookup.found_case_id)
    cnr = (candidate_cnr or "").strip().upper()
    if not cnr:
        raise bad("candidate_cnr: choose one of the court records found", "bad_values")
    picked = next((c for c in lookup.candidates or [] if str(c.get("cnr") or "").upper() == cnr), None)
    if picked is None:
        raise bad("candidate_cnr is not one of the court records found", "bad_values")
    case = session.scalar(select(Case).where(Case.cnr == cnr, Case.merged_into_case_id.is_(None)))
    if case is None:
        raise bad("the court record is no longer held: check again", "bad_values")
    return case


def _new_manual_case(session: Session, court: Court, values: EntryValues, ct: CaseType | None) -> Case:
    """Decision 35: no CNR (a typed CNR stays in `case_entries.typed_cnr`), the typed number in the number fields,
    `first_seen_source = manual`, provisional, `ref_no` on the court's code."""
    case = Case(
        cnr=None,
        court_id=court.id,
        ref_no=allocate_case_ref_no(session, court),
        first_seen_source=FirstSeenSource.MANUAL,
        is_provisional=True,
    )
    _identity_columns(case, values, ct)
    session.add(case)
    session.flush()
    emit_event(
        session,
        EventType.CASE_CREATED,
        case,
        {"cnr": None, "case_no": case.case_no_text, "source": FirstSeenSource.MANUAL.value},
    )
    return case


def _identity_columns(case: Case, values: EntryValues, ct: CaseType | None) -> None:
    case.court_id = values.court_id
    case.case_type_id = ct.id if ct is not None else None
    case.case_type_text = _short(ct) or None
    case.case_no_text = _number_text(values, ct)
    if values.number_kind == "filing" and values.number is not None:
        case.reg_no = case.reg_year = None
        case.filing_case_type_id = ct.id if ct is not None else None
        case.filing_case_type_text = _short(ct) or None
        case.filing_no, case.filing_year = values.number, values.year
        case.filing_no_text = f"{_short(ct)}/{values.number}/{values.year}" if ct is not None else None
    else:
        case.reg_no, case.reg_year = values.number, values.year
        case.filing_case_type_id = case.filing_case_type_text = None
        case.filing_no = case.filing_year = case.filing_no_text = None


def _version(
    session: Session,
    actor: Actor,
    member: Member | None,
    entry: CaseEntry,
    kind: CaseEntryVersionKind,
    values: EntryValues,
    *,
    changed: list[str],
    reason: str | None,
) -> CaseEntryVersion:
    row = CaseEntryVersion(
        entry_id=entry.id,
        version=entry.current_version,
        kind=kind,
        values=values_json(values),
        changed=changed,
        reason=reason,
        acting_membership_id=member.membership_id if member is not None else None,
        **snapshot(actor),
    )
    session.add(row)
    session.flush()
    return row


# ------------------------------------------------------------------------------------------------ projection


def _summary(names: list[str]) -> str | None:
    if not names:
        return None
    if len(names) == 1:
        return names[0]
    return f"{names[0]} and {len(names) - 1} other{'s' if len(names) > 2 else ''}"


def _project_parties(session: Session, case: Case, values: EntryValues) -> None:
    existing = {
        (p.role, p.party_no): p
        for p in session.scalars(select(CaseParty).where(CaseParty.case_id == case.id)).all()
    }
    seen: set[tuple[PartyRole, int]] = set()
    for role, names in (
        (PartyRole.PETITIONER, [p.name for p in values.parties.petitioners]),
        (PartyRole.RESPONDENT, [p.name for p in values.parties.respondents]),
    ):
        for n, name in enumerate(names, start=1):
            key = (role, n)
            seen.add(key)
            row = existing.get(key)
            if row is None:
                session.add(
                    CaseParty(
                        case_id=case.id,
                        role=role,
                        party_no=n,
                        name=name,
                        name_normalised=normalise_name(name),
                    )
                )
            else:
                if row.name != name:
                    row.name, row.name_normalised = name, normalise_name(name)
                row.is_current = True
    for key, row in existing.items():
        if key not in seen and row.is_current:
            row.is_current = False
    case.petitioner_summary = _summary([p.name for p in values.parties.petitioners])
    case.respondent_summary = _summary([p.name for p in values.parties.respondents])


def _project_advocates(session: Session, case: Case, values: EntryValues) -> None:
    """Our advocates on our side (`respondent` for a respondent or proforma party; `respondent` too while our side
    is not given, the side a department mostly stands on), the others on the other side."""
    ours_side = AdvocateSide.PETITIONER if values.our_side == OurSide.PETITIONER else AdvocateSide.RESPONDENT
    other_side = AdvocateSide.RESPONDENT if ours_side == AdvocateSide.PETITIONER else AdvocateSide.PETITIONER
    existing = {
        (a.side, a.name_as_listed): a
        for a in session.scalars(select(CaseAdvocate).where(CaseAdvocate.case_id == case.id)).all()
    }
    seen: set[tuple[AdvocateSide, str]] = set()
    for side, advocates in ((ours_side, values.advocates.ours), (other_side, values.advocates.other)):
        for a in advocates:
            key = (side, a.name[:300])
            if key in seen:
                continue
            seen.add(key)
            row = existing.get(key)
            if row is None:
                session.add(
                    CaseAdvocate(
                        case_id=case.id,
                        side=side,
                        name_as_listed=a.name[:300],
                        counsel_code=a.counsel_code,
                        bar_reg_no=a.bar_reg_no,
                    )
                )
            else:
                row.counsel_code, row.bar_reg_no, row.is_current = a.counsel_code, a.bar_reg_no, True
    for key, row in existing.items():
        if key not in seen and row.is_current:
            row.is_current = False


def _wanted_date(values: EntryValues) -> date | None:
    """The entry's next hearing as the projection reads it: the typed date while the case is pending, else none."""
    return values.next_hearing_date if values.status == "pending" else None


def _project_next_date(
    session: Session, actor: Actor, member: Member, case: Case, values: EntryValues, version: int | None
) -> None:
    """Decisions 36, 38 and 42: the entry's next hearing is the case's one open manual date; a cleared date or a
    disposal closes the open ones (`next_dates.project_entry_date`)."""
    from aslms.services import next_dates

    next_dates.project_entry_date(
        session, actor, member, case, wanted=_wanted_date(values), note=values.next_purpose, version=version
    )


def project(
    session: Session,
    actor: Actor,
    member: Member,
    case: Case,
    values: EntryValues,
    *,
    next_date: bool = True,
) -> None:
    """Decision 36, the one writer of the projected columns while the case is manual: identity, parties, advocates,
    status, filing and disposal dates, the next purpose and a manual `next_dates` row for the next hearing.

    `next_date=False` (Edit Entry that leaves the entry's next hearing as it was) keeps the `next_dates` rows
    untouched, so a manual row that a later uploaded-order reading has closed is never reopened by a correction of
    other fields (review finding, round 3)."""
    entry = session.scalar(select(CaseEntry).where(CaseEntry.case_id == case.id))
    if entry is not None and CaseEntryState(entry.state) != CaseEntryState.MANUAL:
        raise ValueError("project() is never called on a case linked to the court record")
    ct = session.get(CaseType, values.case_type_id) if values.case_type_id else None
    _identity_columns(case, values, ct)
    _project_parties(session, case, values)
    _project_advocates(session, case, values)
    case.status = CaseStatus.DISPOSED if values.status == "disposed" else CaseStatus.PENDING
    case.filing_date = values.filing_date
    case.disposal_date = values.decision_date if values.status == "disposed" else None
    case.disposal_nature = values.disposal_nature if values.status == "disposed" else None
    case.next_purpose = values.next_purpose if values.status == "pending" else None
    session.flush()
    if next_date:
        _project_next_date(
            session, actor, member, case, values, entry.current_version if entry is not None else None
        )
        session.flush()
    refresh_search_vector(session, [case.id])
    # design next-date-direct-followups-2, decision 5: the holder's entered date (Update After Hearing, Edit Entry)
    next_hearing.refresh(
        session,
        [case.id],
        change=next_hearing.HearingChange(
            "entered_date",
            actor.user_id,
            member.office.code,
            values.next_purpose if values.status == "pending" else None,
        ),
    )


# ------------------------------------------------------------------------------------------------ the holder rule


def entry_of(session: Session, case: Case) -> CaseEntry | None:
    return session.scalar(select(CaseEntry).where(CaseEntry.case_id == case.id))


def is_manual(session: Session, case: Case) -> bool:
    entry = entry_of(session, case)
    return entry is not None and CaseEntryState(entry.state) == CaseEntryState.MANUAL


def holder_member(
    session: Session, user: User | Member, case: Case, permission: Permission, office_code: str | None = None
) -> Member:
    """The holder rule (API): the custody holder membership, or an officer of the owning department (active primary
    ownership), holding `permission` in that membership. 404 when the case is not visible, 403 otherwise."""
    require_visible(session, user, case)
    primary = primary_owner(session, case)
    custody = session.get(Custody, case.id)
    ranked: list[tuple[int, Member]] = []
    for m, names in basis_by_member(session, user, case):
        if office_code and (m.department is None or m.department.code != office_code):
            continue
        holds_file = custody is not None and custody.holder_membership_id == m.membership_id
        in_owner = (
            primary is not None
            and m.department is not None
            and m.department.id == primary.office_id
            and m.role not in ownership.NOT_OFFICERS
            and "owner" in names
        )
        if not (holds_file or in_owner):
            continue
        if not m.holds(permission):
            continue
        ranked.append((0 if holds_file else 1, m))
    if ranked:
        ranked.sort(key=lambda t: t[0])
        return ranked[0][1]
    raise forbidden(
        "not_holder", "only the officer holding the file or an officer of the owning department can do this"
    )


def _current_values(session: Session, entry: CaseEntry) -> dict[str, Any]:
    row = session.scalar(
        select(CaseEntryVersion)
        .where(CaseEntryVersion.entry_id == entry.id)
        .order_by(CaseEntryVersion.version.desc())
        .limit(1)
    )
    return dict(row.values) if row is not None else {}


# ------------------------------------------------------------------------------------------------ correct


def correct(
    session: Session,
    actor: Actor,
    user: User,
    case: Case,
    *,
    changes: dict[str, Any],
    reason: str | None,
    office_code: str | None = None,
) -> CaseEntry:
    """Decision 38: a new version (kind `corrected`, the changed keys, a reason of 5 to 500 characters) and one
    `case_entry.corrected` audit row with before and after; the projection again for a manual case. On a linked case
    only the entry-only fields change (409 `court_field` otherwise). Correcting the court, type, number or year runs
    the duplicate check again; the ASLMS number does not change."""
    access.require(session, user, Permission.CASES_ENTER)
    entry = entry_of(session, case)
    if entry is None:
        raise NotVisibleCase("no entry")
    member = holder_member(session, user, case, Permission.CASES_ENTER, office_code)
    text_ = (reason or "").strip()
    if not MIN_REASON <= len(text_) <= MAX_REASON:
        raise bad(f"reason must be {MIN_REASON} to {MAX_REASON} characters", "bad_field")
    if not isinstance(changes, dict) or not changes:
        raise bad("values: name the fields that change", "bad_values")
    lock_case(session, case)
    session.refresh(entry)
    state = CaseEntryState(entry.state)
    if state == CaseEntryState.COURT:
        court_fields = sorted(k for k in changes if k not in ENTRY_ONLY)
        if court_fields:
            raise conflict(
                "court_field",
                f"the case is linked to the court record: {', '.join(court_fields)} come from the court",
            )
    current = _current_values(session, entry)
    merged = parse_values({**current, **changes})
    new_json = values_json(merged)
    changed = sorted(k for k in changes if new_json.get(k) != current.get(k))
    if not changed:
        raise bad("nothing changed", "bad_values")
    court = (
        _court(session, merged.court_id)
        if state == CaseEntryState.MANUAL
        else session.get(Court, entry.court_id)
    )
    ct = _check_refs(session, court, merged, changed=changed) if state == CaseEntryState.MANUAL else None
    if (
        state == CaseEntryState.COURT
        and merged.insight_group_id is not None
        and "insight_group_id" in changed
    ):
        group = session.get(InsightGroup, merged.insight_group_id)
        if group is None or group.kind != "subject" or not group.is_active:
            raise bad("insight_group_id is not an active subject group", "bad_values")
    dept = session.get(Office, entry.department_id)
    identity_changed = state == CaseEntryState.MANUAL and bool(set(changed) & set(IDENTITY))
    if identity_changed:
        _lock_identity(session, court, merged, ct)
        _refuse_duplicate(_duplicates(session, court, merged, ct, dept, exclude=case.id))
        if merged.cnr and court.napix_family:
            entry.typed_cnr = merged.cnr
        elif not merged.cnr:
            entry.typed_cnr = None
        entry.court_id = court.id
    if state == CaseEntryState.MANUAL and set(changed) & set(SEARCH_KEY):
        # row 306 (round 3 advisory) with round 4's ladder: a corrected court or searched number starts the re-check
        # ladder afresh for a court with a NAPIX family (cleared for one without), and an open link candidate found
        # for the old identity is superseded (the same CNR may be proposed again; a superseded candidate is no
        # decision); a change of `number_as_printed` alone keeps both
        from aslms.core.config import get_settings
        from aslms.services import entry_recheck

        entry_recheck.reset_ladder(entry, court, get_settings())
        entry_recheck.supersede_open(session, entry, "the entry's court or number was corrected")
    act = access.actor_as(actor, member)
    entry.current_version += 1
    entry.our_side, entry.subject, entry.entry_group_id = (
        merged.our_side,
        merged.subject,
        merged.insight_group_id,
    )
    try:
        with session.begin_nested():
            session.flush()
    except IntegrityError as exc:
        raise conflict("already_held", "another open entry holds that CNR") from exc
    _version(
        session, act, member, entry, CaseEntryVersionKind.CORRECTED, merged, changed=changed, reason=text_
    )
    if state == CaseEntryState.MANUAL:
        # the next hearing is projected again only when the correction changes it: the date, or the status (a
        # disposal closes the open manual dates even when no date was typed, decisions 36 and 38); a purpose-only
        # or entry-only correction leaves the next_dates rows
        was_status = current.get("status") or "pending"
        was = current.get("next_hearing_date") if was_status == "pending" else None
        project(
            session,
            act,
            member,
            case,
            merged,
            next_date=merged.status != was_status or _iso(_wanted_date(merged)) != (was or None),
        )
    write_audit(
        session,
        act,
        "case_entry.corrected",
        "case_entry",
        entry.id,
        case_id=case.id,
        before={k: current.get(k) for k in changed},
        after={**{k: new_json.get(k) for k in changed}, "reason": text_, "version": entry.current_version},
    )
    emit_event(
        session,
        EventType.ENTRY_CORRECTED,
        case,
        {"entry_id": str(entry.id), "version": entry.current_version, "changed": changed},
        dedupe=f"entry_corrected:{entry.id}:{entry.current_version}",
        actor_user_id=user.id,
    )
    session.flush()
    return entry


# ------------------------------------------------------------------------------------------------ hearing update


def hearing_update(
    session: Session,
    actor: Actor,
    user: User,
    case: Case,
    body: dict[str, Any],
    *,
    office_code: str | None = None,
) -> Case:
    """Decision 42, on manual cases only (409 `not_manual`), by the holder rule with `next_dates.review`: a
    `case_hearings` row (source `manual`), a manual next date (which supersedes the earlier one), the entry version
    `hearing_update` re-projected (the status change on disposal), the events `hearing_recorded`, `next_date_entered`
    and `status_changed`, and one `case_entry.hearing_updated` audit row."""
    access.require(session, user, Permission.NEXT_DATES_REVIEW)
    entry = entry_of(session, case)
    require_visible(session, user, case)
    if entry is None or CaseEntryState(entry.state) != CaseEntryState.MANUAL:
        raise conflict(
            "not_manual",
            "Update After Hearing is for cases entered by hand; the court's record updates others",
        )
    member = holder_member(session, user, case, Permission.NEXT_DATES_REVIEW, office_code)
    today = today_ist()
    hearing_date = body.get("hearing_date") or (
        case.next_hearing_on if case.next_hearing_on is not None and case.next_hearing_on <= today else None
    )
    if hearing_date is None:
        raise bad("hearing_date is required", "bad_field")
    if isinstance(hearing_date, str):
        hearing_date = date.fromisoformat(hearing_date)
    if hearing_date > today:
        raise bad("hearing_date cannot be in the future", "bad_field")
    happened = (body.get("what_happened") or "").strip()
    if not MIN_HAPPENED <= len(happened) <= MAX_HAPPENED:
        raise bad(f"what_happened must be {MIN_HAPPENED} to {MAX_HAPPENED} characters", "bad_field")
    outcome = str(body.get("outcome") or "").strip().lower()
    if outcome not in HEARING_OUTCOMES:
        raise bad("outcome is adjourned, heard, reserved, disposed or other", "bad_field")
    next_date = body.get("next_date")
    if isinstance(next_date, str):
        next_date = date.fromisoformat(next_date)
    purpose = (body.get("next_purpose") or "").strip() or None
    no_date_reason = (body.get("no_date_reason") or "").strip() or None
    decision_date = body.get("decision_date")
    if isinstance(decision_date, str):
        decision_date = date.fromisoformat(decision_date)
    nature = (body.get("disposal_nature") or "").strip() or None
    if outcome == "disposed":
        if next_date is not None:
            raise bad("a disposed case has no next date", "bad_field")
        if decision_date is None or not nature:
            raise bad("decision_date and disposal_nature are required for a disposal", "bad_field")
        if decision_date > today:
            raise bad("decision_date cannot be in the future", "bad_field")
        if nature and len(nature) > MAX_NATURE:
            raise bad(f"disposal_nature is at most {MAX_NATURE} characters", "bad_field")
    else:
        if decision_date is not None or nature:
            raise bad("decision_date and disposal_nature are for a disposal", "bad_field")
        if next_date is None:
            if not no_date_reason or len(no_date_reason) < MIN_HAPPENED:
                raise bad("next_date is required, or tick No Date Given with a reason", "bad_field")
        else:
            if next_date <= hearing_date or next_date < today:
                raise bad("next_date must be after the hearing and not in the past", "bad_field")
            if not purpose:
                raise bad("next_purpose is required with the next date", "bad_field")
    if purpose and len(purpose) > MAX_PURPOSE:
        raise bad(f"next_purpose is at most {MAX_PURPOSE} characters", "bad_field")
    if no_date_reason and len(no_date_reason) > 300:
        raise bad("no_date_reason is at most 300 characters", "bad_field")
    lock_case(session, case)
    session.refresh(entry)
    if session.scalar(
        select(CaseHearing.id).where(
            CaseHearing.case_id == case.id,
            CaseHearing.business_date == hearing_date,
            CaseHearing.source == HearingSource.MANUAL,
        )
    ):
        raise conflict("already_recorded", "what happened on that date was already entered")
    current = _current_values(session, entry)
    old_status = current.get("status") or "pending"
    new = dict(current)
    new["last_hearing"] = {
        "date": hearing_date.isoformat(),
        "what_happened": happened,
        "outcome": outcome,
        "no_date_reason": no_date_reason,
    }
    if outcome == "disposed":
        new.update(
            status="disposed",
            next_hearing_date=None,
            next_purpose=None,
            decision_date=decision_date.isoformat(),
            disposal_nature=nature,
        )
    else:
        new.update(next_hearing_date=next_date.isoformat() if next_date else None, next_purpose=purpose)
    values = parse_values(new)
    changed = sorted(k for k, val in values_json(values).items() if current.get(k) != val)
    act = access.actor_as(actor, member)
    session.add(
        CaseHearing(
            case_id=case.id,
            business_date=hearing_date,
            hearing_date=next_date,
            purpose=(purpose or "")[:200],
            business_text=happened,
            short_order_text=f"{outcome.title()}" + (f": {no_date_reason}" if no_date_reason else ""),
            source=HearingSource.MANUAL,
        )
    )
    entry.current_version += 1
    session.flush()
    _version(
        session, act, member, entry, CaseEntryVersionKind.HEARING_UPDATE, values, changed=changed, reason=None
    )
    project(session, act, member, case, values)
    case.last_hearing_date = hearing_date
    emit_event(
        session,
        EventType.HEARING_RECORDED,
        case,
        {
            "entry_id": str(entry.id),
            "hearing_date": hearing_date.isoformat(),
            "outcome": outcome,
            "next_date": _iso(next_date),
        },
        dedupe=f"hearing_recorded:{case.id}:{hearing_date}",
        actor_user_id=user.id,
    )
    if values.status != old_status:
        emit_event(
            session,
            EventType.STATUS_CHANGED,
            case,
            {"from": old_status, "to": values.status, "source": "manual", "disposal_nature": nature},
            dedupe=f"status_changed:{case.id}:{values.status}:{entry.current_version}",
            actor_user_id=user.id,
        )
    from aslms.services import hearing_reminders

    hearing_reminders.close_for_update(session, case, hearing_date, user.id)
    write_audit(
        session,
        act,
        "case_entry.hearing_updated",
        "case_entry",
        entry.id,
        case_id=case.id,
        after={
            "hearing_date": hearing_date.isoformat(),
            "outcome": outcome,
            "next_date": _iso(next_date),
            "next_purpose": purpose,
            "no_date_reason": no_date_reason,
            "decision_date": _iso(decision_date),
            "disposal_nature": nature,
            "what_happened": digest(happened),
            "version": entry.current_version,
        },
    )
    session.flush()
    return case


# ------------------------------------------------------------------------------------------------ ask the holder


ASK_REFUSED = "check the court record again: ask from a current lookup that found the case held elsewhere"


def ask_holder(
    session: Session,
    actor: Actor,
    user: User,
    *,
    lookup_id: Any,
    remark: str | None,
    office_code: str | None = None,
) -> None:
    """Decision 33: an `ownership` alert, with the asker's remark, to the holding department's administrators and
    to the custody holder, asking them to suggest the case to the asker's department or to transfer it. Moves
    nothing; audited as `case_entry.ask_holder`.

    Keyed on the asker's own lookup (review blocker 2, round 3), never on a case id: the lookup must be the asker's,
    not expired, with the outcome `held_elsewhere` for the acting department, and the case must still be held by
    another department. Every other case is one refusal, 409 `lookup_expired`, so the route tells nothing about a
    case the asker did not find held elsewhere. The acting department is the lookup's unless `office_code` names
    one; it must be the lookup's."""
    from aslms.services import alerts
    from aslms.services.recipients import Resolver

    access.require(session, user, Permission.CASES_ENTER)
    text_ = (remark or "").strip()
    if not MIN_REMARK <= len(text_) <= MAX_REMARK:
        raise bad(f"remark must be {MIN_REMARK} to {MAX_REMARK} characters", "bad_field")
    refused = conflict("lookup_expired", ASK_REFUSED)
    try:
        lid = lookup_id if isinstance(lookup_id, uuid.UUID) else uuid.UUID(str(lookup_id))
    except (TypeError, ValueError) as exc:
        raise refused from exc
    row = session.get(CaseEntryLookup, lid)
    if (
        row is None
        or row.user_id != user.id
        or row.expires_at <= _now()
        or CaseEntryLookupResult(row.outcome) != CaseEntryLookupResult.HELD_ELSEWHERE
        or row.found_case_id is None
        or row.membership_id is None
    ):
        raise refused
    asked_in = session.get(access.UserMembership, row.membership_id)
    asked_dept = session.get(Office, asked_in.department_id) if asked_in and asked_in.department_id else None
    if asked_dept is None:
        raise refused
    member, dept = ownership.acting_member(
        session, user, office_code or asked_dept.code, Permission.CASES_ENTER
    )
    if dept.id != asked_dept.id:
        raise refused
    case = session.get(Case, row.found_case_id)
    primary = primary_owner(session, case) if case is not None else None
    if (
        case is None
        or case.merged_into_case_id is not None
        or primary is None
        or primary.office_id == dept.id
    ):
        raise refused
    holding = session.get(Office, primary.office_id)
    act = access.actor_as(actor, member)
    resolver = Resolver(session)
    alerts.raise_alert(
        session,
        case=case,
        kind=AlertKind.OWNERSHIP,
        key=f"{AlertKind.OWNERSHIP.value}:ask_holder:{case.id}:{dept.id}:{today_ist().isoformat()}",
        office=holding,
        severity=Severity.NORMAL,
        data={
            "event": "ask_holder",
            "from_office_code": dept.code,
            "from_office_name": dept.name,
            "actor_name": act.name,
            "remark": text_,
        },
        recipients=lambda: resolver.finalise(
            resolver.office_users(holding, Permission.CASES_ALLOT) + resolver.custody_holders(case),
            case,
            exclude_user_id=user.id,
        ),
    )
    write_audit(
        session,
        act,
        "case_entry.ask_holder",
        "case",
        case.id,
        case_id=case.id,
        after={
            "from_office_code": dept.code,
            "holding_office_code": holding.code,
            "remark": digest(text_),
            "lookup_id": str(row.id),
        },
    )
    session.flush()


# ------------------------------------------------------------------------------------------------ reading


def _by(row: Any, session: Session) -> dict[str, Any]:
    office = (
        session.scalar(select(Office).where(Office.code == row.actor_office_code))
        if row.actor_office_code
        else None
    )
    return {
        "name": row.actor_name,
        "designation": row.actor_designation,
        "office_code": row.actor_office_code,
        "office_name": office.name if office is not None else None,
    }


def _matches_if_holder(
    session: Session, viewer: User | Member, case: Case, entry: CaseEntry
) -> list[dict[str, Any]]:
    """Link candidates are shown to the custody holder and the owning department's `cases.enter` holders (decision
    51); anyone else gets an empty list."""
    from aslms.services import entry_recheck

    try:
        holder_member(session, viewer, case, Permission.CASES_ENTER)
    except (WorkflowError, NotVisibleCase, access.Forbidden):
        return []
    return entry_recheck.matches_for(session, case, entry)


def entry_for_case(session: Session, viewer: User | Member, case: Case) -> dict[str, Any]:
    """The entry and its versions, read with the case by anyone who may see it (decision 51; case details, not
    private records). Link candidates are for the holder only (round 4)."""
    require_visible(session, viewer, case)
    entry = entry_of(session, case)
    if entry is None:
        raise NotVisibleCase("no entry")
    versions = list(
        session.scalars(
            select(CaseEntryVersion)
            .where(CaseEntryVersion.entry_id == entry.id)
            .order_by(CaseEntryVersion.version)
        ).all()
    )
    dept = session.get(Office, entry.department_id)
    court = session.get(Court, entry.court_id)
    current = dict(versions[-1].values) if versions else {}
    return {
        "id": entry.id,
        "case_id": case.id,
        "state": CaseEntryState(entry.state).value,
        "origin": CaseEntryOrigin(entry.origin).value,
        "lookup_outcome": CaseEntryLookupOutcome(entry.lookup_outcome).value,
        "court": {"id": court.id, "name": court.name, "family": _family(court)} if court else None,
        "department": _office_ref(dept),
        "entered_by": {**_by(entry, session), "at": entry.created_at},
        "linked_at": entry.linked_at,
        "typed_cnr": entry.typed_cnr,
        "current_version": entry.current_version,
        "current": current,
        "versions": [
            {
                "version": v.version,
                "kind": CaseEntryVersionKind(v.kind).value,
                "changed": list(v.changed or []),
                "reason": v.reason,
                "by": _by(v, session),
                "at": v.created_at,
                "values": dict(v.values),
            }
            for v in versions
        ],
        "matches": _matches_if_holder(session, viewer, case, entry),
        "recheck": {
            "next_at": entry.recheck_next_at,
            "count": entry.recheck_count,
            "last_at": entry.last_recheck_at,
            "last_outcome": entry.last_recheck_outcome,
        },
    }


__all__ = [
    "EntryValues",
    "LookupPlan",
    "SaveResult",
    "WorkflowError",
    "ask_holder",
    "correct",
    "entry_for_case",
    "hearing_update",
    "is_manual",
    "lookup",
    "lookup_out",
    "plan_lookup",
    "project",
    "record",
    "record_unavailable",
    "save",
    "search",
]


def subject_group_choices(session: Session) -> list[dict[str, Any]]:
    """`GET /case-entries/subject-groups` (decision 55, round 5): the active Insights subject groups an entry may name,
    as `{id, label}` in the groups' own order. Only what the choice needs: never the code, the description, the
    counts or an inactive group (the editing data stay behind `admin.insights_groups`)."""
    rows = session.execute(
        select(InsightGroup.id, InsightGroup.label)
        .where(InsightGroup.kind == "subject", InsightGroup.is_active.is_(True))
        .order_by(InsightGroup.sort_order, InsightGroup.code)
    ).all()
    return [{"id": gid, "label": label} for gid, label in rows]
