"""Case summaries and the AI request queue (design `similar-and-summaries`, decisions 11 to 22; docs/schema/schema.md
Group 6; migration 0044).

- `case_summaries` (derived; an AI output, versioned, never deleted): one row per writing of a case summary or an order
  summary, written only by `services/summaries.py` from court information only (the stable court-public case fields
  and current `order_sections` bodies; never filings, notes, remarks, internal documents or drafts). The previous
  current row gets `superseded_at` and `superseded_by_id` once (trigger `case_summaries_supersede_once`); at most one
  current row per subject. Every version is audited `summary.written`.
- `ai_requests` (transaction): a person's request for a summary (an opened Summary with no version, or out of date),
  one open request per subject, taken by the `ai-writer` service before any background work. Never deleted."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aslms.db.base import Base, TableClass, TimestampMixin, pg_enum, uuid_fk, uuid_pk


class SummarySubject(enum.StrEnum):
    CASE = "case"  # the whole case
    ORDER = "order"  # one judgment or final order ("What the Order Says")


class SummaryOutcome(enum.StrEnum):
    WRITTEN = "written"
    WITHHELD = "withheld"  # the checks left no summary the orders support; the reply is kept, unseen


class SummaryTrigger(enum.StrEnum):
    CLAIMED = "claimed"  # a claimed case with no summary
    NEW_ORDER = "new_order"  # a claimed case whose orders changed
    SOURCE_CHANGED = "source_changed"  # a claimed case whose Case Details or an order's text changed
    REQUESTED = "requested"  # a person opened the Summary
    REWRITE = "rewrite"  # `aslms summaries rewrite`


class AiRequestKind(enum.StrEnum):
    CASE_SUMMARY = "case_summary"
    ORDER_SUMMARY = "order_summary"


class AiRequestState(enum.StrEnum):
    WAITING = "waiting"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class AiRequest(TimestampMixin, Base):
    """A person's request for a summary (decision 19), taken first by the writer. One open request per subject
    (`ix_ai_requests_open`); a second person's request returns the open one."""

    __tablename__ = "ai_requests"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        CheckConstraint("(kind = 'order_summary') = (order_id IS NOT NULL)", name="shape"),
        CheckConstraint("(state IN ('done', 'failed')) = (done_at IS NOT NULL)", name="done"),
        Index(
            "ix_ai_requests_open",
            "kind",
            "case_id",
            text("COALESCE(order_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            unique=True,
            postgresql_where=text("state IN ('waiting', 'running')"),
        ),
        Index(
            "ix_ai_requests_waiting", "not_before", "created_at", postgresql_where=text("state = 'waiting'")
        ),
        Index("ix_ai_requests_requested_by_created", "requested_by", "created_at"),
        Index("ix_ai_requests_summary_id", "summary_id", postgresql_where=text("summary_id IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[AiRequestKind] = mapped_column(pg_enum(AiRequestKind, "ai_request_kind"), nullable=False)
    case_id: Mapped[uuid.UUID] = uuid_fk("cases.id")
    order_id: Mapped[uuid.UUID | None] = uuid_fk("orders.id", nullable=True, index=False)
    requested_by: Mapped[uuid.UUID] = uuid_fk("users.id", index=False)
    state: Mapped[AiRequestState] = mapped_column(
        pg_enum(AiRequestState, "ai_request_state"), nullable=False, server_default=text("'waiting'")
    )
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    not_before: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_error: Mapped[str | None] = mapped_column(String(40))
    summary_id: Mapped[uuid.UUID | None] = uuid_fk(
        "case_summaries.id", nullable=True, index=False, use_alter=True
    )
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CaseSummary(TimestampMixin, Base):
    """One version of a case summary (`subject` `case`) or of an order summary (`order`), decisions 11 to 18. `text`
    holds the kept sentences with their `[Sn]` markers (NULL when withheld); `sections` the checked parts with the
    page of each sentence; `citations` and `sources` the exact orders, readings and PDF fingerprints it was written
    from; `response` the model's own reply, never shown."""

    __tablename__ = "case_summaries"
    __table_class__ = TableClass.DERIVED
    __table_args__ = (
        CheckConstraint(
            "(subject = 'case' AND order_id IS NULL AND reading_id IS NULL AND details_sha256 IS NOT NULL) "
            "OR (subject = 'order' AND order_id IS NOT NULL AND reading_id IS NOT NULL)",
            name="shape",
        ),
        CheckConstraint("(outcome = 'written') = (text IS NOT NULL)", name="outcome"),
        CheckConstraint("(superseded_at IS NULL) = (superseded_by_id IS NULL)", name="superseded"),
        UniqueConstraint(
            "subject",
            "case_id",
            "order_id",
            "version",
            name="uq_case_summaries_version",
            postgresql_nulls_not_distinct=True,
        ),
        Index(
            "ix_case_summaries_current",
            "subject",
            "case_id",
            "order_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("superseded_at IS NULL"),
        ),
        Index("ix_case_summaries_order_id", "order_id", postgresql_where=text("order_id IS NOT NULL")),
        Index("ix_case_summaries_request_id", "request_id", postgresql_where=text("request_id IS NOT NULL")),
        Index("ix_case_summaries_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    subject: Mapped[SummarySubject] = mapped_column(
        pg_enum(SummarySubject, "summary_subject"), nullable=False
    )
    case_id: Mapped[uuid.UUID] = uuid_fk("cases.id")
    order_id: Mapped[uuid.UUID | None] = uuid_fk("orders.id", nullable=True, index=False)
    reading_id: Mapped[uuid.UUID | None] = uuid_fk("order_sections.id", nullable=True, index=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[SummaryOutcome] = mapped_column(
        pg_enum(SummaryOutcome, "summary_outcome"), nullable=False
    )
    sections: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    text: Mapped[str | None] = mapped_column(Text)
    removed_note: Mapped[str | None] = mapped_column(String(300))
    citations: Mapped[list] = mapped_column(JSONB, nullable=False)
    sources: Mapped[dict] = mapped_column(JSONB, nullable=False)
    orders_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    details_sha256: Mapped[str | None] = mapped_column(String(64))
    sources_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    model_digest: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    checks_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    checks: Mapped[dict] = mapped_column(JSONB, nullable=False)
    model_info: Mapped[dict] = mapped_column(JSONB, nullable=False)
    response: Mapped[dict | None] = mapped_column(JSONB)
    trigger: Mapped[SummaryTrigger] = mapped_column(
        pg_enum(SummaryTrigger, "summary_trigger"), nullable=False
    )
    request_id: Mapped[uuid.UUID | None] = uuid_fk("ai_requests.id", nullable=True, index=False)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_by_id: Mapped[uuid.UUID | None] = uuid_fk("case_summaries.id", nullable=True, index=False)
