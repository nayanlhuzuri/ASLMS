"""Courts and Forums (design `manual-case-entry`, round 2, row 294 `courts-and-forums`).

- **One list:** every court and forum is a `courts` row. The High Court seats (`napix_family = hc`) and the District
  Court establishments (`napix_family = dc`) are written only by the masters sync (`services/masters.py`); the rows
  without a family, the forums (the Supreme Court `SCI` from the seed, tribunals, commissions and other High Courts),
  are written only here and by the seed.
- **Who:** the Super Administrator, through the reserved function `admin.courts`; loading a NAPIX court's case types
  also with `admin.masters_sync`. Every change writes an audit row (`court.*`, `case_type.*`).
- **Never deleted:** a forum or a forum case type is deactivated with a reason and can be reactivated. A forum's code
  (`ref_code`, the court part of its cases' numbers) changes only while no case uses it.
- **No NAPIX call here:** `queue_case_types` only enqueues the masters row; the runner makes the call in the court's
  own quota window.
- **Readers:** `reference_courts` and `court_case_types` serve the pickers of every signed-in person (court master
  data is court-public); `list_courts` serves Administration with inactive rows and case counts."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from aslms.domain.cases import Case, FirstSeenSource
from aslms.domain.courts import CaseType, CaseTypeSource, Court, CourtLevel, District, NapixFamily
from aslms.domain.ops import FetchKind, FetchLane
from aslms.domain.org import Office
from aslms.services import masters, queue
from aslms.services.audit import Actor, write_audit
from aslms.services.case_closure import closed_condition

FORUM_LEVELS: tuple[CourtLevel, ...] = (CourtLevel.HC, CourtLevel.SC, CourtLevel.TRIBUNAL, CourtLevel.OTHER)
FAMILY_FILTERS = ("hc", "dc", "none")
CODE_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}$")
RESERVED_CODES = frozenset(
    {"GOA"}
)  # the retired court part of the old case numbers (design case-ref-court-prefix)
NAME_MAX = 200
SHORT_NAME_MAX = 60
PLACE_MAX = 200
TYPE_SHORT_MAX = 60
TYPE_FULL_MAX = 300
REASON_MAX = 500
PAGE_DEFAULT = 50
PAGE_MAX = 200


class CourtsError(ValueError):
    """A refused Courts and Forums change: `code` is machine-readable (`bad_level`, `bad_code`, `bad_name`,
    `bad_reason`, `bad_filter`, `code_taken`, `code_in_use`, `name_taken`, `open_cases`, `not_forum`, `not_napix`,
    `not_found`), `http_status` 400, 404 or 409."""

    def __init__(self, code: str, message: str, http_status: int = 400, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.extra = extra


# ------------------------------------------------------------------------------------------------ reading


def _family(court: Court) -> str | None:
    return court.napix_family.value if court.napix_family is not None else None


def _district_names(session: Session, courts: list[Court]) -> dict[uuid.UUID, str]:
    ids = {c.district_id for c in courts if c.district_id is not None}
    if not ids:
        return {}
    return dict(session.execute(select(District.id, District.name).where(District.id.in_(ids))).all())


def court_brief(court: Court, district_name: str | None = None) -> dict[str, Any]:
    """One court as the pickers show it."""
    return {
        "id": court.id,
        "name": court.name,
        "short_name": court.short_name,
        "level": court.court_level.value,
        "family": _family(court),
        "est_code": court.est_code,
        "ref_code": court.ref_code,
        "district": district_name or court.dc_dist_name,
        "complex": court.court_complex_name,
        "place": court.bench_location,
    }


def _filtered(
    *,
    level: str | None,
    family: str | None,
    district_id: uuid.UUID | None,
    q: str | None,
    active: bool | None,
):
    stmt = select(Court)
    if level:
        try:
            stmt = stmt.where(Court.court_level == CourtLevel(level))
        except ValueError as exc:
            raise CourtsError("bad_filter", f"unknown court level {level!r}") from exc
    if family:
        if family not in FAMILY_FILTERS:
            raise CourtsError("bad_filter", f"family is one of {', '.join(FAMILY_FILTERS)}")
        stmt = stmt.where(
            Court.napix_family.is_(None) if family == "none" else Court.napix_family == NapixFamily(family)
        )
    if district_id is not None:
        stmt = stmt.where(Court.district_id == district_id)
    if active is not None:
        stmt = stmt.where(Court.is_active.is_(active))
    words = (q or "").strip()
    if words:
        like = f"%{words}%"
        stmt = stmt.where(
            or_(
                Court.name.ilike(like),
                Court.short_name.ilike(like),
                Court.ref_code.ilike(like),
                Court.est_code.ilike(like),
                Court.court_complex_name.ilike(like),
                Court.dc_dist_name.ilike(like),
                Court.bench_location.ilike(like),
            )
        )
    return stmt


def reference_courts(
    session: Session,
    *,
    level: str | None = None,
    family: str | None = None,
    district_id: uuid.UUID | None = None,
    q: str | None = None,
    active: bool | None = True,
) -> list[dict[str, Any]]:
    """The courts for pickers (active rows by default), by level then name; no NAPIX call."""
    rows = list(
        session.scalars(
            _filtered(level=level, family=family, district_id=district_id, q=q, active=active).order_by(
                Court.court_level, Court.name, Court.id
            )
        ).all()
    )
    names = _district_names(session, rows)
    return [court_brief(c, names.get(c.district_id) if c.district_id else None) for c in rows]


def _case_counts(session: Session, court_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not court_ids:
        return {}
    return dict(
        session.execute(
            select(Case.court_id, func.count()).where(Case.court_id.in_(court_ids)).group_by(Case.court_id)
        ).all()
    )


def _type_counts(session: Session, court_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not court_ids:
        return {}
    return dict(
        session.execute(
            select(CaseType.court_id, func.count())
            .where(CaseType.court_id.in_(court_ids), CaseType.is_active.is_(True))
            .group_by(CaseType.court_id)
        ).all()
    )


def admin_row(court: Court, district_name: str | None, cases: int, case_types: int) -> dict[str, Any]:
    return {
        **court_brief(court, district_name),
        "is_active": court.is_active,
        "deactivated_at": court.deactivated_at,
        "editable": court.napix_family is None,
        "cases": cases,
        "case_types": case_types,
        "dc_dist_code": court.dc_dist_code,
    }


def list_courts(
    session: Session,
    *,
    level: str | None = None,
    family: str | None = None,
    district_id: uuid.UUID | None = None,
    q: str | None = None,
    active: bool | None = None,
    limit: int = PAGE_DEFAULT,
    offset: int = 0,
) -> dict[str, Any]:
    """Administration's list: inactive rows too unless `active` is given, with the count of cases and of active case
    types of each row; paged."""
    if not (1 <= limit <= PAGE_MAX) or offset < 0:
        raise CourtsError("bad_filter", f"limit is 1 to {PAGE_MAX} and offset 0 or more")
    stmt = _filtered(level=level, family=family, district_id=district_id, q=q, active=active)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        session.scalars(
            stmt.order_by(Court.is_active.desc(), Court.court_level, Court.name, Court.id)
            .limit(limit)
            .offset(offset)
        ).all()
    )
    ids = [c.id for c in rows]
    cases, types, names = (
        _case_counts(session, ids),
        _type_counts(session, ids),
        _district_names(session, rows),
    )
    return {
        "items": [
            admin_row(
                c, names.get(c.district_id) if c.district_id else None, cases.get(c.id, 0), types.get(c.id, 0)
            )
            for c in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def get_court(session: Session, court_id: uuid.UUID, *, lock: bool = False) -> Court:
    stmt = select(Court).where(Court.id == court_id)
    if lock:
        stmt = stmt.with_for_update()
    court = session.scalar(stmt)
    if court is None:
        raise CourtsError("not_found", "no such court", 404)
    return court


def court_row(session: Session, court: Court) -> dict[str, Any]:
    names = _district_names(session, [court])
    return admin_row(
        court,
        names.get(court.district_id) if court.district_id else None,
        _case_counts(session, [court.id]).get(court.id, 0),
        _type_counts(session, [court.id]).get(court.id, 0),
    )


def type_row(ct: CaseType) -> dict[str, Any]:
    return {
        "id": ct.id,
        "court_id": ct.court_id,
        "case_type_code": ct.case_type_code,
        "type_name": ct.type_name,
        "short_name": ct.short_name,
        "full_name": ct.full_name,
        "source": ct.source.value,
        "is_active": ct.is_active,
    }


def court_case_types(session: Session, court: Court, *, active_only: bool = True) -> dict[str, Any]:
    """A court's case types by short name; `loaded` is false for a NAPIX court whose master has not been read yet."""
    stmt = select(CaseType).where(CaseType.court_id == court.id)
    if active_only:
        stmt = stmt.where(CaseType.is_active.is_(True))
    rows = session.scalars(
        stmt.order_by(CaseType.short_name.asc().nulls_last(), CaseType.case_type_code, CaseType.id)
    ).all()
    loaded = True
    if court.napix_family is not None:
        loaded = (
            session.scalar(
                select(CaseType.id)
                .where(CaseType.court_id == court.id, CaseType.source == CaseTypeSource.NAPIX)
                .limit(1)
            )
            is not None
        )
    return {"items": [type_row(ct) for ct in rows], "loaded": loaded}


# ------------------------------------------------------------------------------------------------ checks


def _forum(court: Court) -> Court:
    if court.napix_family is not None:
        raise CourtsError(
            "not_forum", "a court read from the court's masters is kept by the masters sync, not by hand", 409
        )
    return court


def _text(value: str | None, field: str, limit: int, *, required: bool = False) -> str | None:
    text = " ".join((value or "").split())
    if not text:
        if required:
            raise CourtsError("bad_name", f"{field} is required")
        return None
    if len(text) > limit:
        raise CourtsError("bad_name", f"{field} is at most {limit} characters")
    return text


def _check_code(session: Session, code: str, *, court_id: uuid.UUID | None = None) -> str:
    code = (code or "").strip().upper()
    if not CODE_RE.match(code) or code in RESERVED_CODES:
        raise CourtsError(
            "bad_code", "a court code is 2 to 10 capital letters or digits, starting with a letter"
        )
    taken = select(Court.id).where(Court.ref_code == code)
    if court_id is not None:
        taken = taken.where(Court.id != court_id)
    if session.scalar(taken.limit(1)) is not None:
        raise CourtsError("code_taken", f"{code} is already another court's code", 409)
    if session.scalar(select(Office.id).where(func.upper(Office.code) == code).limit(1)) is not None:
        raise CourtsError("code_taken", f"{code} is an office code and cannot be a court's code", 409)
    return code


def _check_forum_name(session: Session, name: str, *, court_id: uuid.UUID | None = None) -> None:
    stmt = select(Court.id).where(
        Court.napix_family.is_(None), Court.is_active.is_(True), func.lower(Court.name) == name.lower()
    )
    if court_id is not None:
        stmt = stmt.where(Court.id != court_id)
    if session.scalar(stmt.limit(1)) is not None:
        raise CourtsError("name_taken", f"an active forum is already named {name}", 409)


def _level(level: str) -> CourtLevel:
    try:
        value = CourtLevel(level)
    except ValueError as exc:
        raise CourtsError("bad_level", f"unknown court level {level!r}") from exc
    if value not in FORUM_LEVELS:
        raise CourtsError(
            "bad_level",
            "a forum's level is hc, sc, tribunal or other; District Courts come from the court's masters",
        )
    return value


def _reason(reason: str | None) -> str:
    text = " ".join((reason or "").split())
    if not text:
        raise CourtsError("bad_reason", "a reason is required")
    if len(text) > REASON_MAX:
        raise CourtsError("bad_reason", f"the reason is at most {REASON_MAX} characters")
    return text


def _snapshot(court: Court) -> dict[str, Any]:
    return {
        "name": court.name,
        "short_name": court.short_name,
        "level": court.court_level.value,
        "ref_code": court.ref_code,
        "place": court.bench_location,
        "is_active": court.is_active,
    }


def _now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------------------------------------ forums


def create_forum(
    session: Session,
    actor: Actor,
    *,
    name: str,
    level: str,
    ref_code: str,
    short_name: str | None = None,
    place: str | None = None,
) -> Court:
    """A new forum (no NAPIX family); audited `court.created`."""
    lvl = _level(level)
    clean = _text(name, "name", NAME_MAX, required=True)
    assert clean is not None
    code = _check_code(session, ref_code)
    _check_forum_name(session, clean)
    court = Court(
        name=clean,
        court_level=lvl,
        ref_code=code,
        short_name=_text(short_name, "short name", SHORT_NAME_MAX),
        bench_location=_text(place, "place", PLACE_MAX),
        created_by=actor.user_id,
        updated_by=actor.user_id,
    )
    session.add(court)
    session.flush()
    write_audit(session, actor, "court.created", "court", court.id, after=_snapshot(court))
    return court


_UNSET: Any = object()


def update_forum(
    session: Session,
    actor: Actor,
    court_id: uuid.UUID,
    *,
    name: str | None = None,
    short_name: Any = _UNSET,
    place: Any = _UNSET,
    ref_code: str | None = None,
) -> Court:
    """Name, short name, place; the code only while no case uses it (409 `code_in_use`). Audited `court.updated`
    when something changed."""
    court = _forum(get_court(session, court_id, lock=True))
    before = _snapshot(court)
    if name is not None:
        clean = _text(name, "name", NAME_MAX, required=True)
        assert clean is not None
        if court.is_active and clean.lower() != court.name.lower():
            _check_forum_name(session, clean, court_id=court.id)
        court.name = clean
    if short_name is not _UNSET:
        court.short_name = _text(short_name, "short name", SHORT_NAME_MAX)
    if place is not _UNSET:
        court.bench_location = _text(place, "place", PLACE_MAX)
    if ref_code is not None and ref_code.strip().upper() != court.ref_code:
        code = _check_code(session, ref_code, court_id=court.id)
        used = session.scalar(select(func.count()).select_from(Case).where(Case.court_id == court.id)) or 0
        if used:
            raise CourtsError(
                "code_in_use",
                f"{used} case(s) of this forum carry {court.ref_code} in their numbers",
                409,
                cases=used,
            )
        court.ref_code = code
    after = _snapshot(court)
    if after != before:
        court.updated_by = actor.user_id
        session.flush()
        write_audit(session, actor, "court.updated", "court", court.id, before=before, after=after)
    return court


def open_manual_cases(session: Session, court_id: uuid.UUID) -> int:
    """The forum's manual cases that are not Closed (design `close-case`)."""
    return (
        session.scalar(
            select(func.count())
            .select_from(Case)
            .where(
                Case.court_id == court_id,
                Case.first_seen_source == FirstSeenSource.MANUAL,
                ~closed_condition(Case.id),
            )
        )
        or 0
    )


def deactivate_forum(session: Session, actor: Actor, court_id: uuid.UUID, reason: str | None) -> Court:
    """Refused while a manual case of the forum is Open (409 `open_cases`, the count named). Audited."""
    why = _reason(reason)
    court = _forum(get_court(session, court_id, lock=True))
    if not court.is_active:
        return court
    count = open_manual_cases(session, court.id)
    if count:
        raise CourtsError(
            "open_cases",
            f"{count} case(s) entered for this forum are still Open; close them first",
            409,
            cases=count,
        )
    before = _snapshot(court)
    court.is_active = False
    court.deactivated_at = _now()
    court.updated_by = actor.user_id
    session.flush()
    write_audit(
        session,
        actor,
        "court.deactivated",
        "court",
        court.id,
        before=before,
        after={**_snapshot(court), "reason": why},
    )
    return court


def reactivate_forum(session: Session, actor: Actor, court_id: uuid.UUID, reason: str | None) -> Court:
    why = _reason(reason)
    court = _forum(get_court(session, court_id, lock=True))
    if court.is_active:
        return court
    _check_forum_name(session, court.name, court_id=court.id)
    before = _snapshot(court)
    court.is_active = True
    court.deactivated_at = None
    court.updated_by = actor.user_id
    session.flush()
    write_audit(
        session,
        actor,
        "court.reactivated",
        "court",
        court.id,
        before=before,
        after={**_snapshot(court), "reason": why},
    )
    return court


# ------------------------------------------------------------------------------------------------ forum case types


def _type_name(short: str, full: str | None) -> str:
    return f"{short} : {full}"[:300] if full else short


def _check_type_name(
    session: Session, court_id: uuid.UUID, short: str, *, type_id: uuid.UUID | None = None
) -> None:
    stmt = select(CaseType.id).where(
        CaseType.court_id == court_id,
        CaseType.source == CaseTypeSource.ADMIN,
        func.lower(CaseType.short_name) == short.lower(),
    )
    if type_id is not None:
        stmt = stmt.where(CaseType.id != type_id)
    if session.scalar(stmt.limit(1)) is not None:
        raise CourtsError("name_taken", f"this forum already has a case type {short}", 409)


def _type_snapshot(ct: CaseType) -> dict[str, Any]:
    return {"short_name": ct.short_name, "full_name": ct.full_name, "is_active": ct.is_active}


def get_case_type(session: Session, type_id: uuid.UUID, *, lock: bool = False) -> CaseType:
    stmt = select(CaseType).where(CaseType.id == type_id)
    if lock:
        stmt = stmt.with_for_update()
    ct = session.scalar(stmt)
    if ct is None:
        raise CourtsError("not_found", "no such case type", 404)
    return ct


def _forum_type(session: Session, type_id: uuid.UUID) -> CaseType:
    ct = get_case_type(session, type_id, lock=True)
    if ct.source != CaseTypeSource.ADMIN:
        raise CourtsError(
            "not_forum", "a case type read from the court's masters is kept by the masters sync", 409
        )
    return ct


def create_case_type(
    session: Session, actor: Actor, court_id: uuid.UUID, *, short_name: str, full_name: str | None = None
) -> CaseType:
    court = _forum(get_court(session, court_id, lock=True))
    short = _text(short_name, "short name", TYPE_SHORT_MAX, required=True)
    assert short is not None
    full = _text(full_name, "full name", TYPE_FULL_MAX)
    _check_type_name(session, court.id, short)
    ct = CaseType(
        court_id=court.id,
        case_type_code=None,
        source=CaseTypeSource.ADMIN,
        short_name=short,
        full_name=full,
        type_name=_type_name(short, full),
        created_by=actor.user_id,
        updated_by=actor.user_id,
    )
    session.add(ct)
    session.flush()
    write_audit(
        session,
        actor,
        "case_type.created",
        "case_type",
        ct.id,
        after={**_type_snapshot(ct), "court": court.ref_code},
    )
    return ct


def update_case_type(
    session: Session,
    actor: Actor,
    type_id: uuid.UUID,
    *,
    short_name: str | None = None,
    full_name: Any = _UNSET,
) -> CaseType:
    ct = _forum_type(session, type_id)
    before = _type_snapshot(ct)
    if short_name is not None:
        short = _text(short_name, "short name", TYPE_SHORT_MAX, required=True)
        assert short is not None
        if short.lower() != (ct.short_name or "").lower():
            _check_type_name(session, ct.court_id, short, type_id=ct.id)
        ct.short_name = short
    if full_name is not _UNSET:
        ct.full_name = _text(full_name, "full name", TYPE_FULL_MAX)
    ct.type_name = _type_name(ct.short_name or "", ct.full_name)
    after = _type_snapshot(ct)
    if after != before:
        ct.updated_by = actor.user_id
        session.flush()
        write_audit(session, actor, "case_type.updated", "case_type", ct.id, before=before, after=after)
    return ct


def set_case_type_active(
    session: Session, actor: Actor, type_id: uuid.UUID, active: bool, reason: str | None = None
) -> CaseType:
    """Deactivate or reactivate a forum case type (cases already entered keep it). Audited."""
    ct = _forum_type(session, type_id)
    if ct.is_active == active:
        return ct
    before = _type_snapshot(ct)
    ct.is_active = active
    ct.deactivated_at = None if active else _now()
    ct.updated_by = actor.user_id
    session.flush()
    after: dict[str, Any] = _type_snapshot(ct)
    why = " ".join((reason or "").split())[:REASON_MAX]
    if why:
        after["reason"] = why
    write_audit(
        session,
        actor,
        "case_type.reactivated" if active else "case_type.deactivated",
        "case_type",
        ct.id,
        before=before,
        after=after,
    )
    return ct


# ------------------------------------------------------------------------------------------------ NAPIX case types


def case_types_ref(court: Court) -> str:
    if court.napix_family is None or not court.est_code:
        raise CourtsError(
            "not_napix", "a forum's case types are kept by hand; there is no court master to load", 409
        )
    prefix = masters.DC_CASE_TYPES if court.napix_family == NapixFamily.DC else masters.HC_CASE_TYPES
    return f"{prefix}{court.est_code}"


def queue_case_types(session: Session, actor: Actor, court_id: uuid.UUID) -> dict[str, Any]:
    """Enqueue the case-type master of one NAPIX court in the daily lane (the design's "Jobs" table; the person is on
    the audit row); no call here. Audited `court.case_types_requested`."""
    court = get_court(session, court_id)
    ref = case_types_ref(court)
    queued = queue.enqueue(
        session,
        FetchKind.MASTERS,
        ref,
        queue.PRIORITY["masters_dc"],
        requeue=True,
        lane=FetchLane.DAILY,
    )
    write_audit(
        session,
        actor,
        "court.case_types_requested",
        "court",
        court.id,
        after={"ref": ref, "queued": bool(queued), "family": _family(court)},
    )
    return {"queued": bool(queued), "ref": ref}
