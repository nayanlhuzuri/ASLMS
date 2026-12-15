"""Precedent notes (design `precedent-notes`, row 253; docs/schema/schema.md Group 6; migration 0048).

- `precedent_notes` (transaction): an officer's private note on an issue, its filters and its cap. Only
  `last_version`, `last_activity_at` and `updated_at` change (trigger `precedent_notes_touch`); never deleted.
- `precedent_note_versions` (transaction): one writing of the note (the first request and every Write Again), its
  state, the search's counts and the model, prompt and checks versions. Frozen once finished (trigger
  `precedent_note_versions_freeze`); never deleted. Holds no text written by the model or the officer.
- `precedent_note_entries` (transaction, append-only): one court order read for a version, with the checked fields the
  local model wrote from that order's current reading only, the chain of fingerprints and the sources given.

Court information only: never notes, file remarks, internal documents or drafts. Written only by
`services/precedent_notes.py` and `services/precedent_runner.py`."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    REAL,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from aslms.db.base import Base, CreatedAtMixin, TableClass, TimestampMixin, pg_enum, uuid_fk, uuid_pk
from aslms.domain.documents import OrderKind, OrderOutcome


class PrecedentVersionState(enum.StrEnum):
    QUEUED = "queued"
    SEARCHING = "searching"
    WRITING = "writing"
    WRITTEN = "written"  # at least one entry written
    NO_MATCH = "no_match"  # nothing to write: no order found, or none written
    FAILED = "failed"  # stopped before any entry, with an error family


class PrecedentEntryState(enum.StrEnum):
    WRITTEN = "written"
    WITHHELD = "withheld"  # the holding did not pass the checks
    NOT_RELEVANT = "not_relevant"  # the model's reading: the order does not decide the issue
    FAILED = "failed"  # the entry's own call failed
    STALE = "stale"  # the order's text changed after the search


FINISHED_STATES = (
    PrecedentVersionState.WRITTEN,
    PrecedentVersionState.NO_MATCH,
    PrecedentVersionState.FAILED,
)
ACTIVE_STATES = (
    PrecedentVersionState.QUEUED,
    PrecedentVersionState.SEARCHING,
    PrecedentVersionState.WRITING,
)


class PrecedentNote(TimestampMixin, Base):
    """The officer's note: the issue in their words, the filters and the cap. Private to `user_id`."""

    __tablename__ = "precedent_notes"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        CheckConstraint("char_length(issue) BETWEEN 3 AND 300", name="issue"),
        CheckConstraint("cases BETWEEN 1 AND 50", name="cases"),
        CheckConstraint("last_version >= 1", name="version"),
        Index("ix_precedent_notes_user_activity", "user_id", text("last_activity_at DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id", index=False)
    issue: Mapped[str] = mapped_column(String(300), nullable=False)
    filters: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    cases: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    last_version: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class PrecedentNoteVersion(TimestampMixin, Base):
    """One writing of a note (decision 23). No text: the fields are on the entries, the issue on the note."""

    __tablename__ = "precedent_note_versions"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        UniqueConstraint("note_id", "version", name="uq_precedent_note_versions_note_version"),
        CheckConstraint("(state = 'failed') = (error_family IS NOT NULL)", name="failed"),
        CheckConstraint(
            "cut_short = (stop_reason IS NOT NULL) AND (NOT cut_short OR state IN ('written', 'no_match'))",
            name="cut",
        ),
        CheckConstraint(
            "(state IN ('written', 'no_match', 'failed')) = (finished_at IS NOT NULL)", name="finished"
        ),
        Index("ix_precedent_note_versions_queue", "queued_at", postgresql_where=text("state = 'queued'")),
        Index(
            "ix_precedent_note_versions_active",
            "heartbeat_at",
            postgresql_where=text("state IN ('searching', 'writing')"),
        ),
        Index("ix_precedent_note_versions_created", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    note_id: Mapped[uuid.UUID] = uuid_fk("precedent_notes.id", index=False)
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    state: Mapped[PrecedentVersionState] = mapped_column(
        pg_enum(PrecedentVersionState, "precedent_version_state"),
        nullable=False,
        server_default=text("'queued'"),
    )
    cases: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str | None] = mapped_column(String(160))
    model_digest: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[int | None] = mapped_column(SmallInteger)
    checks_version: Mapped[int | None] = mapped_column(SmallInteger)
    embed_model_key: Mapped[str | None] = mapped_column(String(180))
    retrieval: Mapped[dict | None] = mapped_column(JSONB)
    candidates: Mapped[list | None] = mapped_column(JSONB)
    orders_planned: Mapped[int | None] = mapped_column(SmallInteger)
    orders_done: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    cut_short: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    stop_reason: Mapped[str | None] = mapped_column(String(30))
    error_family: Mapped[str | None] = mapped_column(String(40))
    checks: Mapped[dict | None] = mapped_column(JSONB)
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    work_ms: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class PrecedentNoteEntry(CreatedAtMixin, Base):
    """One court order read for a version (decisions 8 to 11, 19 and 20). Append-only."""

    __tablename__ = "precedent_note_entries"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        UniqueConstraint("version_id", "seq", name="uq_precedent_note_entries_version_seq"),
        CheckConstraint("(state = 'failed') = (error_family IS NOT NULL)", name="failed"),
        CheckConstraint("state <> 'written' OR holding IS NOT NULL", name="written"),
        CheckConstraint(
            "state = 'written' OR (holding IS NULL AND reasoning IS NULL AND directions IS NULL)",
            name="silent",
        ),
        CheckConstraint("match IN ('words', 'meaning', 'both')", name="match"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    version_id: Mapped[uuid.UUID] = uuid_fk("precedent_note_versions.id", index=False)
    seq: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    state: Mapped[PrecedentEntryState] = mapped_column(
        pg_enum(PrecedentEntryState, "precedent_entry_state"), nullable=False
    )
    order_id: Mapped[uuid.UUID] = uuid_fk("orders.id")
    case_id: Mapped[uuid.UUID] = uuid_fk("cases.id")
    reading_id: Mapped[uuid.UUID] = uuid_fk("order_sections.id")
    document_id: Mapped[uuid.UUID] = uuid_fk("documents.id")
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    text_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    chunker_version: Mapped[int | None] = mapped_column(SmallInteger)
    chunk_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'")
    )
    order_date: Mapped[date | None] = mapped_column(Date)
    form: Mapped[OrderKind] = mapped_column(pg_enum(OrderKind, "order_kind"), nullable=False)
    outcome: Mapped[OrderOutcome | None] = mapped_column(pg_enum(OrderOutcome, "order_outcome"))
    against_state: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    score: Mapped[float] = mapped_column(REAL, nullable=False)
    match: Mapped[str] = mapped_column(String(10), nullable=False)
    same_order_cases: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'")
    )
    same_words_in: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    sources: Mapped[list] = mapped_column(JSONB, nullable=False)
    holding: Mapped[str | None] = mapped_column(Text)
    reasoning: Mapped[str | None] = mapped_column(Text)
    directions: Mapped[str | None] = mapped_column(Text)
    fields_withheld: Mapped[list[str]] = mapped_column(
        ARRAY(String(12)), nullable=False, server_default=text("'{}'")
    )
    quotes: Mapped[dict | None] = mapped_column(JSONB)
    checks: Mapped[dict | None] = mapped_column(JSONB)
    response: Mapped[dict | None] = mapped_column(JSONB)
    engine: Mapped[dict | None] = mapped_column(JSONB)
    error_family: Mapped[str | None] = mapped_column(String(40))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
