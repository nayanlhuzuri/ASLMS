"""The case chain: the lower and higher stages of one dispute (design `manual-case-entry`, decision 46, round 3).

- `link`: `cases.enter` in the acting membership, sight of both cases, the acting department holding at least one of
  them (an active ownership row), no self-link, no cycle and no second active link of the same pair; both case rows
  locked in id order; audited `case_chain.linked` with a `chain_linked` event on both cases.
- `end`: once (the trigger `case_chain_links_end_once` refuses a second end), with a reason, by the same rule as
  linking; audited `case_chain.ended`. Nothing is deleted.
- `chain`: the stages before and after a case through active links, in court order, with sight checked per case; a
  linked case the viewer may not open is a summary (court, number, ASLMS number) with no case id.
- `suggestions`: the court's lower-court fields (`case_lower_courts`) of the case matched against the cases the
  viewer's departments hold, by number and court name. A match gets **Link**; when none is held and the named court
  is a High Court seat or an Assam district court, **Enter This Case** with the court and number filled in.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aslms.domain.cases import Case, CaseLowerCourt
from aslms.domain.courts import Court, CourtLevel
from aslms.domain.entries import CaseChainLink, ChainLinkSource, ChainRelation
from aslms.domain.org import Office, User
from aslms.domain.ownership import CaseOwnership, OwnershipStatus
from aslms.domain.reference import EventType, Permission
from aslms.services import access, ownership
from aslms.services.access import Member
from aslms.services.audit import Actor, snapshot, write_audit
from aslms.services.cases import emit_event
from aslms.services.visibility import NotVisibleCase, can_view_case, require_visible
from aslms.services.workflow_common import bad, conflict, forbidden

MAX_NOTE = 300
MIN_REASON, MAX_REASON = 5, 300
MAX_DEPTH = 20
# the court order of a chain: a district court, then a tribunal or other forum, the High Court, the Supreme Court
LEVEL_ORDER = {
    CourtLevel.DC: 0,
    CourtLevel.TRIBUNAL: 1,
    CourtLevel.OTHER: 1,
    CourtLevel.HC: 2,
    CourtLevel.SC: 3,
}


def _now() -> datetime:
    return datetime.now(UTC)


def _compact(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9/]", "", (value or "").upper())


def _case(session: Session, case_id: Any) -> Case:
    try:
        cid = case_id if isinstance(case_id, uuid.UUID) else uuid.UUID(str(case_id))
    except (TypeError, ValueError) as exc:
        raise NotVisibleCase("no such case") from exc
    case = session.get(Case, cid)
    if case is None or case.merged_into_case_id is not None:
        raise NotVisibleCase("no such case")
    return case


def _holds(session: Session, dept: Office, case_ids: list[uuid.UUID]) -> bool:
    return (
        session.scalar(
            select(CaseOwnership.id)
            .where(
                CaseOwnership.case_id.in_(case_ids),
                CaseOwnership.office_id == dept.id,
                CaseOwnership.status == OwnershipStatus.ACTIVE,
            )
            .limit(1)
        )
        is not None
    )


def _higher_of(session: Session, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    return set(
        session.scalars(
            select(CaseChainLink.higher_case_id).where(
                CaseChainLink.lower_case_id.in_(ids), CaseChainLink.ended_at.is_(None)
            )
        ).all()
    )


def _lower_of(session: Session, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    return set(
        session.scalars(
            select(CaseChainLink.lower_case_id).where(
                CaseChainLink.higher_case_id.in_(ids), CaseChainLink.ended_at.is_(None)
            )
        ).all()
    )


def _reachable(session: Session, start: uuid.UUID, step) -> dict[uuid.UUID, int]:
    """Every case reachable from `start` by `step` (higher or lower) through active links, with its distance."""
    seen: dict[uuid.UUID, int] = {}
    frontier = {start}
    for depth in range(1, MAX_DEPTH + 1):
        nxt = {c for c in step(session, frontier) if c != start and c not in seen}
        if not nxt:
            break
        for c in nxt:
            seen[c] = depth
        frontier = nxt
    return seen


def _acting(session: Session, user: User | Member, office_code: str | None) -> tuple[Member, Office]:
    access.require(session, user, Permission.CASES_ENTER)
    return ownership.acting_member(session, user, office_code, Permission.CASES_ENTER)


def _lock_both(session: Session, a: Case, b: Case) -> None:
    for cid in sorted([a.id, b.id]):
        session.execute(select(Case.id).where(Case.id == cid).with_for_update())


def link(
    session: Session,
    actor: Actor,
    user: User | Member,
    case: Case,
    *,
    other_case_id: Any,
    relation: str,
    position: str,
    note: str | None = None,
    office_code: str | None = None,
    lower_court_row_id: Any = None,
) -> CaseChainLink:
    """`position` says where the other case stands: `earlier` (the other case is the lower stage) or `later`."""
    require_visible(session, user, case)
    member, dept = _acting(session, user, office_code)
    other = _case(session, other_case_id)
    require_visible(session, user, other)
    try:
        rel = ChainRelation(str(relation or "").strip().lower())
    except ValueError as exc:
        raise bad(
            "relation is appeal, revision, review, writ, transfer, execution or other", "bad_field"
        ) from exc
    if position not in ("earlier", "later"):
        raise bad("position is earlier or later", "bad_field")
    text_ = (note or "").strip() or None
    if text_ is not None and len(text_) > MAX_NOTE:
        raise bad(f"note is at most {MAX_NOTE} characters", "bad_field")
    if other.id == case.id:
        raise bad("a case cannot be linked to itself", "bad_field")
    if not _holds(session, dept, [case.id, other.id]):
        raise forbidden("not_holder", f"{dept.code} holds neither case")
    lower, higher = (other, case) if position == "earlier" else (case, other)
    row_id = None
    if lower_court_row_id is not None:
        try:
            row_id = uuid.UUID(str(lower_court_row_id))
        except (TypeError, ValueError) as exc:
            raise bad("lower_court_row_id is not a lower-court row of the higher case", "bad_field") from exc
        row = session.get(CaseLowerCourt, row_id)
        if row is None or row.case_id != higher.id:
            raise bad("lower_court_row_id is not a lower-court row of the higher case", "bad_field")
    _lock_both(session, lower, higher)
    exists = session.scalar(
        select(CaseChainLink.id).where(
            CaseChainLink.lower_case_id == lower.id,
            CaseChainLink.higher_case_id == higher.id,
            CaseChainLink.ended_at.is_(None),
        )
    )
    if exists is not None:
        raise conflict("exists", "these two cases are already linked")
    if lower.id in _reachable(session, higher.id, _higher_of):
        raise conflict("cycle", "this link would make the chain go round in a circle")
    act = access.actor_as(actor, member)
    row = CaseChainLink(
        lower_case_id=lower.id,
        higher_case_id=higher.id,
        relation=rel,
        note=text_,
        source=ChainLinkSource.SUGGESTION if row_id else ChainLinkSource.OFFICER,
        lower_court_row_id=row_id,
        acting_membership_id=member.membership_id,
        **snapshot(act),
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError as exc:
        raise conflict("exists", "these two cases are already linked") from exc
    write_audit(
        session,
        act,
        "case_chain.linked",
        "case_chain_link",
        row.id,
        case_id=case.id,
        after={
            "lower_case_id": str(lower.id),
            "lower_ref_no": lower.ref_no,
            "higher_case_id": str(higher.id),
            "higher_ref_no": higher.ref_no,
            "relation": rel.value,
            "source": ChainLinkSource(row.source).value,
            "note": text_,
            "office_code": dept.code,
        },
    )
    for c in (lower, higher):
        emit_event(
            session,
            EventType.CHAIN_LINKED,
            c,
            {
                "link_id": str(row.id),
                "lower_ref_no": lower.ref_no,
                "higher_ref_no": higher.ref_no,
                "relation": rel.value,
            },
            dedupe=f"chain_linked:{row.id}:{c.id}",
            actor_user_id=act.user_id,
        )
    session.flush()
    return row


def end(
    session: Session,
    actor: Actor,
    user: User | Member,
    case: Case,
    link_id: Any,
    *,
    reason: str | None,
    office_code: str | None = None,
) -> CaseChainLink:
    require_visible(session, user, case)
    member, dept = _acting(session, user, office_code)
    try:
        lid = link_id if isinstance(link_id, uuid.UUID) else uuid.UUID(str(link_id))
    except (TypeError, ValueError) as exc:
        raise NotVisibleCase("no such link") from exc
    row = session.get(CaseChainLink, lid)
    if row is None or case.id not in (row.lower_case_id, row.higher_case_id):
        raise NotVisibleCase("no such link")
    text_ = (reason or "").strip()
    if not MIN_REASON <= len(text_) <= MAX_REASON:
        raise bad(f"reason must be {MIN_REASON} to {MAX_REASON} characters", "bad_field")
    lower, higher = session.get(Case, row.lower_case_id), session.get(Case, row.higher_case_id)
    if not _holds(session, dept, [lower.id, higher.id]):
        raise forbidden("not_holder", f"{dept.code} holds neither case")
    _lock_both(session, lower, higher)
    session.refresh(row)
    if row.ended_at is not None:
        raise conflict("already_ended", "this link was already ended")
    act = access.actor_as(actor, member)
    row.ended_at, row.end_reason = _now(), text_
    row.ended_by_user_id = act.user_id
    row.ended_by_name, row.ended_by_designation, row.ended_by_office_code = (
        act.name,
        act.designation,
        act.office_code,
    )
    session.flush()
    write_audit(
        session,
        act,
        "case_chain.ended",
        "case_chain_link",
        row.id,
        case_id=case.id,
        before={"ended_at": None},
        after={
            "lower_ref_no": lower.ref_no,
            "higher_ref_no": higher.ref_no,
            "reason": text_,
            "office_code": dept.code,
        },
    )
    for c in (lower, higher):
        emit_event(
            session,
            EventType.CHAIN_ENDED,
            c,
            {"link_id": str(row.id), "lower_ref_no": lower.ref_no, "higher_ref_no": higher.ref_no},
            dedupe=f"chain_ended:{row.id}:{c.id}",
            actor_user_id=act.user_id,
        )
    session.flush()
    return row


def _brief(
    session: Session, viewer: User | Member, case: Case, courts: dict[uuid.UUID, Court]
) -> dict[str, Any]:
    court = courts.get(case.court_id) or session.get(Court, case.court_id)
    if court is not None:
        courts[court.id] = court
    visible = can_view_case(session, viewer, case)
    return {
        "case_id": case.id if visible else None,
        "visible": visible,
        "ref_no": case.ref_no,
        "case_no_text": case.case_no_text,
        "court": {
            "id": court.id,
            "name": court.name,
            "level": CourtLevel(court.court_level).value if court.court_level else None,
        }
        if court
        else None,
        "petitioner_summary": case.petitioner_summary if visible else None,
        "respondent_summary": case.respondent_summary if visible else None,
    }


def _links_between(session: Session, ids: set[uuid.UUID]) -> list[CaseChainLink]:
    return list(
        session.scalars(
            select(CaseChainLink).where(
                CaseChainLink.ended_at.is_(None),
                (CaseChainLink.lower_case_id.in_(ids)) | (CaseChainLink.higher_case_id.in_(ids)),
            )
        ).all()
    )


def chain(session: Session, viewer: User | Member, case: Case) -> dict[str, Any]:
    """`earlier` from the first stage up to the case, `later` from the next stage up; each item with its direct link
    (the one to the next item towards the case) and whether the viewer may open it."""
    require_visible(session, viewer, case)
    down = _reachable(session, case.id, _lower_of)
    up = _reachable(session, case.id, _higher_of)
    ids = set(down) | set(up) | {case.id}
    links = _links_between(session, ids)
    cases = {c.id: c for c in session.scalars(select(Case).where(Case.id.in_(ids))).all()}
    courts = {
        c.id: c
        for c in session.scalars(
            select(Court).where(Court.id.in_({x.court_id for x in cases.values()}))
        ).all()
    }

    def level(cid: uuid.UUID) -> int:
        court = courts.get(cases[cid].court_id)
        return LEVEL_ORDER.get(CourtLevel(court.court_level), 1) if court and court.court_level else 1

    def item(cid: uuid.UUID, towards: str) -> dict[str, Any]:
        own = [
            lk
            for lk in links
            if (
                towards == "up"
                and lk.lower_case_id == cid
                and (lk.higher_case_id in up or lk.higher_case_id == case.id)
            )
            or (
                towards == "down"
                and lk.higher_case_id == cid
                and (lk.lower_case_id in down or lk.lower_case_id == case.id)
            )
        ]
        lk = own[0] if own else None
        return {
            **_brief(session, viewer, cases[cid], courts),
            "link": {
                "id": lk.id,
                "relation": ChainRelation(lk.relation).value,
                "note": lk.note,
                "source": ChainLinkSource(lk.source).value,
                "linked_by": lk.actor_name,
                "linked_at": lk.created_at,
            }
            if lk is not None
            else None,
        }

    earlier = sorted(down, key=lambda c: (-down[c], level(c), cases[c].created_at))
    later = sorted(up, key=lambda c: (up[c], level(c), cases[c].created_at))
    return {
        "case": _brief(session, viewer, case, courts),
        "earlier": [item(c, "up") for c in earlier],
        "later": [item(c, "down") for c in later],
    }


def _held_case_ids(session: Session, viewer: User | Member) -> list[uuid.UUID]:
    depts = {m.department.id for m in access.members(session, viewer) if m.department is not None}
    if not depts:
        return []
    return list(
        session.scalars(
            select(CaseOwnership.case_id).where(
                CaseOwnership.office_id.in_(depts), CaseOwnership.status == OwnershipStatus.ACTIVE
            )
        ).all()
    )


def _court_by_name(session: Session, name: str | None) -> Court | None:
    key = re.sub(r"\s+", " ", (name or "").strip()).lower()
    if not key:
        return None
    for court in session.scalars(select(Court).where(Court.is_active)).all():
        names = {re.sub(r"\s+", " ", n.strip()).lower() for n in (court.name, court.short_name) if n}
        if key in names:
            return court
    return None


def suggestions(session: Session, viewer: User | Member, case: Case) -> dict[str, Any]:
    require_visible(session, viewer, case)
    rows = list(
        session.scalars(
            select(CaseLowerCourt).where(CaseLowerCourt.case_id == case.id).order_by(CaseLowerCourt.level)
        ).all()
    )
    linked_rows = set(
        session.scalars(
            select(CaseChainLink.lower_court_row_id).where(
                CaseChainLink.higher_case_id == case.id,
                CaseChainLink.ended_at.is_(None),
                CaseChainLink.lower_court_row_id.is_not(None),
            )
        ).all()
    )
    linked_cases = _lower_of(session, {case.id})
    held = set(_held_case_ids(session, viewer)) - {case.id}
    courts: dict[uuid.UUID, Court] = {}
    items: list[dict[str, Any]] = []
    for row in rows:
        if row.id in linked_rows:
            continue
        number = _compact(row.case_no_text)
        court = _court_by_name(session, row.court_name)
        match = None
        if number and held:
            stmt = select(Case).where(Case.id.in_(held), Case.merged_into_case_id.is_(None))
            if court is not None:
                stmt = stmt.where(Case.court_id == court.id)
            match = next(
                (
                    c
                    for c in session.scalars(stmt.order_by(Case.created_at)).all()
                    if _compact(c.case_no_text) == number and c.id not in linked_cases
                ),
                None,
            )
        base = {
            "lower_court_row_id": row.id,
            "level": row.level.value if hasattr(row.level, "value") else row.level,
            "court_name": row.court_name,
            "case_no_text": row.case_no_text,
            "decision_date": row.decision_date,
        }
        if match is not None:
            items.append(
                {**base, "action": "link", "case": _brief(session, viewer, match, courts), "enter": None}
            )
        elif court is not None and court.napix_family:
            items.append(
                {
                    **base,
                    "action": "enter",
                    "case": None,
                    "enter": {
                        "court_id": court.id,
                        "court_name": court.name,
                        "number_as_printed": row.case_no_text,
                    },
                }
            )
        else:
            items.append({**base, "action": "none", "case": None, "enter": None})
    return {"items": items}


__all__ = ["chain", "end", "link", "suggestions"]
