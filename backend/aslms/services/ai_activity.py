"""The lists of the Data Collection tab "AI and Search" (design `system-health-tabs`, decisions 26 to 30): the latest
AI summaries, the summaries that could not be written, the latest precedent-note versions and the research chunks not
yet indexed. Read-only, never audited, never a court call; no action.

- **Each read runs isolated** (`reporting_common.isolated`) under the readings' status timeout
  (`ORDER_SECTIONS_STATUS_TIMEOUT_SECONDS`, as the data-health blocks); a cancelled read raises `ReadTimedOut`
  (HTTP 503 `search_timeout`).
- **Visibility on the server** (decision 29): a summary, failure or chunk row names a case only when the caller may
  see it (`visibility.visible_case_condition`); other rows are left out of the list and of its `total`.
- **Precedent notes stay private** (decision 28): a version's own record only (times, state, counts, stop reason,
  failure family), never the issue, the filters, the candidates, the cases, the orders or the officer.
- **No raw error text**: reasons are codes (`error_family`, `checks.withheld`), worded in the portal."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable
from typing import Any, TypeVar

from sqlalchemy import Select, Text, and_, case, cast, func, select, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Session, aliased

from aslms.core.config import Settings
from aslms.domain.cases import Case
from aslms.domain.documents import Order, OrderSection
from aslms.domain.ops import SourceFailure
from aslms.domain.org import User
from aslms.domain.precedent import PrecedentNoteEntry, PrecedentNoteVersion
from aslms.domain.research import ResearchChunk
from aslms.domain.summaries import CaseSummary
from aslms.services import collect
from aslms.services.access import Member
from aslms.services.audit_search import to_ist
from aslms.services.reporting_common import isolated
from aslms.services.visibility import visible_case_condition

T = TypeVar("T")
STATES = ("all", "waiting", "refused")


class ReadTimedOut(Exception):
    """A list's read was cancelled by the readings' timeout (HTTP 503 `search_timeout`)."""


def _run(session: Session, settings: Settings, part: str, fn: Callable[[], T]) -> T:
    value, late = isolated(
        session,
        settings.order_sections_status_timeout_seconds,
        settings.report_statement_timeout_seconds,
        fn,
        part=part,
    )
    if late:
        raise ReadTimedOut(f"the {part} took too long to read; try again")
    return value  # type: ignore[return-value]


def _v(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _page(rows: list[Any], limit: int, offset: int) -> tuple[list[Any], int | None]:
    """The page and the next offset (`limit + 1` rows are read to know whether more follow)."""
    if len(rows) > limit:
        return rows[:limit], offset + limit
    return rows, None


def _seconds(model_info: dict | None) -> float | None:
    try:
        value = (model_info or {}).get("seconds")
        return round(float(value), 1) if value is not None else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ summaries


def latest_summaries(
    session: Session, settings: Settings, user: User | Member, limit: int = 20, offset: int = 0
) -> dict[str, Any]:
    """`case_summaries` newest first (`created_at DESC, id DESC`, `ix_case_summaries_created_at`) of the cases the
    caller may see, with the order's date for an order summary: written or withheld, and why."""

    def read() -> list[Any]:
        return list(
            session.execute(
                select(CaseSummary, Case, Order.order_date)
                .join(Case, Case.id == CaseSummary.case_id)
                .outerjoin(Order, Order.id == CaseSummary.order_id)
                .where(visible_case_condition(session, user))
                .order_by(CaseSummary.created_at.desc(), CaseSummary.id.desc())
                .limit(limit + 1)
                .offset(offset)
            ).all()
        )

    rows, next_offset = _page(_run(session, settings, "summaries list", read), limit, offset)
    items = []
    for row, case_, order_date in rows:
        checks = row.checks or {}
        withheld = checks.get("withheld") if _v(row.outcome) == "withheld" else None
        items.append(
            {
                "id": row.id,
                "created_at": to_ist(row.created_at),
                "subject": _v(row.subject),
                "case": collect.brief(case_),
                "order_id": row.order_id,
                "order_date": order_date,
                "outcome": _v(row.outcome),
                "withheld_reason": str(withheld) if withheld else None,
                "shortened": int(checks.get("shortened") or 0) if _v(row.outcome) == "written" else 0,
                "trigger": _v(row.trigger),
                "seconds": _seconds(row.model_info),
                "prompt_version": int(row.prompt_version),
            }
        )
    return {"items": items, "next_offset": next_offset}


def _failure_ids():
    """(the ref's uuid, the case id) of a summary failure: `case:<uuid>` names the case, `order:<uuid>` its order."""
    ref_uuid = cast(
        func.substr(SourceFailure.ref, func.strpos(SourceFailure.ref, ":") + 1), UUID(as_uuid=True)
    )
    return ref_uuid


def summary_failures(
    session: Session, settings: Settings, user: User | Member, limit: int = 20, offset: int = 0
) -> dict[str, Any]:
    """The open `source_failures` of kind `ai_summary` of the cases the caller may see, newest first, with `total`
    over those rows. Never the error text: the failure family only."""
    from aslms.services.summaries import FAILURE_KIND

    ref_uuid = _failure_ids()
    is_order = SourceFailure.ref.like("order:%")
    case_id = case((is_order, Order.case_id), else_=ref_uuid)

    def base() -> Select:
        return (
            select(SourceFailure, Case, Order.id, Order.order_date)
            .outerjoin(Order, and_(is_order, Order.id == ref_uuid))
            .join(Case, Case.id == case_id)
            .where(
                SourceFailure.kind == FAILURE_KIND,
                SourceFailure.resolved_at.is_(None),
                visible_case_condition(session, user),
            )
        )

    def read() -> tuple[list[Any], int]:
        rows = list(
            session.execute(
                base()
                .order_by(SourceFailure.last_seen.desc(), SourceFailure.id.desc())
                .limit(limit + 1)
                .offset(offset)
            ).all()
        )
        total = session.scalar(select(func.count()).select_from(base().subquery()))
        return rows, int(total or 0)

    rows, total = _run(session, settings, "summary failures list", read)
    page, next_offset = _page(rows, limit, offset)
    items = [
        {
            "id": f.id,
            "subject": "order" if f.ref.startswith("order:") else "case",
            "case": collect.brief(case_),
            "order_id": order_id,
            "order_date": order_date,
            "family": f.error_family,
            "attempts": int(f.attempts),
            "first_seen": to_ist(f.first_seen),
            "last_seen": to_ist(f.last_seen),
        }
        for f, case_, order_id, order_date in page
    ]
    return {"total": total, "items": items, "next_offset": next_offset}


# ------------------------------------------------------------------------------------------------ precedent notes


def latest_precedent_versions(
    session: Session, settings: Settings, limit: int = 20, offset: int = 0
) -> dict[str, Any]:
    """`precedent_note_versions` newest first (`ix_precedent_note_versions_created`): each version's own record and
    its entries counted by state in one query for the page. No note id, issue, filters, candidates, user or case."""

    def read() -> tuple[list[Any], dict[uuid.UUID, dict[str, int]]]:
        rows = list(
            session.scalars(
                select(PrecedentNoteVersion)
                .order_by(PrecedentNoteVersion.created_at.desc(), PrecedentNoteVersion.id.desc())
                .limit(limit + 1)
                .offset(offset)
            ).all()
        )
        entries: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
        ids = [r.id for r in rows[:limit]]
        if ids:
            for version_id, state, n in session.execute(
                select(PrecedentNoteEntry.version_id, PrecedentNoteEntry.state, func.count())
                .where(PrecedentNoteEntry.version_id.in_(ids))
                .group_by(PrecedentNoteEntry.version_id, PrecedentNoteEntry.state)
            ).all():
                entries[version_id][str(_v(state))] = int(n)
        return rows, entries

    rows, entries = _run(session, settings, "precedent notes list", read)
    page, next_offset = _page(rows, limit, offset)
    items = [
        {
            "id": v.id,
            "version": int(v.version),
            "queued_at": to_ist(v.queued_at),
            "started_at": to_ist(v.started_at),
            "finished_at": to_ist(v.finished_at),
            "state": _v(v.state),
            "orders_planned": v.orders_planned,
            "orders_done": int(v.orders_done or 0),
            "entries": dict(entries.get(v.id, {})),
            "cut_short": bool(v.cut_short),
            "stop_reason": v.stop_reason,
            "error_family": v.error_family,
            "duration_ms": v.duration_ms,
            "retrieval_kind": (v.retrieval or {}).get("kind") if isinstance(v.retrieval, dict) else None,
        }
        for v in page
    ]
    return {"items": items, "next_offset": next_offset}


# ------------------------------------------------------------------------------------------------ research chunks


def unindexed_chunks(
    session: Session,
    settings: Settings,
    user: User | Member,
    state: str = "all",
    limit: int = 20,
    offset: int = 0,
    *,
    live_key: str | None = None,
) -> dict[str, Any]:
    """Current chunks with no current vector of the live model key, by the embedding job's own condition
    (`research_embed.unindexed_where`): `waiting` (no open `research_embed` failure), `refused` (an open one) or
    `all`, newest first. An order chunk names the case of the reading its set was cut from (`first_reading_id` →
    `order_sections` → `orders.case_id`), a case sheet its case; rows of cases the caller cannot see are left out.
    With no live key every current chunk is waiting, as the counts say."""
    from aslms.services import research_index as ri
    from aslms.services.research_embed import unindexed_where

    if state not in STATES:
        raise ValueError(f"state must be one of {', '.join(STATES)}")
    c = aliased(ResearchChunk, name="c")
    f = aliased(SourceFailure, name="fl")
    failure = {"waiting": "NOT EXISTS", "refused": "EXISTS", "all": None}[state]
    case_id = func.coalesce(c.case_id, Order.case_id)
    binds = {"key": live_key or ""} | ({"kind": ri.FAILURE_KIND} if failure else {})

    def read() -> list[Any]:
        return list(
            session.execute(
                select(c, Case, Order.id, Order.order_date, f.id, f.error_family, f.attempts)
                .outerjoin(OrderSection, OrderSection.id == c.first_reading_id)
                .outerjoin(Order, Order.id == OrderSection.order_id)
                .join(Case, Case.id == case_id)
                .outerjoin(
                    f,
                    and_(
                        f.kind == ri.FAILURE_KIND,
                        f.ref == cast(c.id, Text),
                        f.resolved_at.is_(None),
                    ),
                )
                .where(text(unindexed_where(failure)).bindparams(**binds))
                .where(visible_case_condition(session, user))
                .order_by(c.created_at.desc(), c.id)
                .limit(limit + 1)
                .offset(offset)
            ).all()
        )

    rows, next_offset = _page(_run(session, settings, "research chunks list", read), limit, offset)
    items = [
        {
            "chunk_id": chunk.id,
            "kind": _v(chunk.kind),
            "created_at": to_ist(chunk.created_at),
            "case": collect.brief(case_),
            "order_id": order_id if _v(chunk.kind) == "order_body" else None,
            "order_date": order_date if _v(chunk.kind) == "order_body" else None,
            "state": "refused" if failure_id is not None else "waiting",
            "family": family,
            "attempts": int(attempts) if attempts is not None else 0,
        }
        for chunk, case_, order_id, order_date, failure_id, family, attempts in rows
    ]
    return {"items": items, "next_offset": next_offset}
