"""General requests (design `general-requests`): a request any signed-in officer raises to the Department
Administrator, who resolves it or forwards it to the Super Administrator, who resolves it or sends it back; every step
is a row of the track the requester sees in full.

- `general_requests`: one request, its state (`open` / `resolved` / `closed` / `withdrawn`) and the level it is at
  (`department` / `state`). Closed and withdrawn are final (trigger `general_requests_final_frozen`).
- `general_request_steps`: the track, append-only.
- `general_request_head_alerts`: the 30-day alerts to the Head of Department (decision 27), append-only; the head's
  read-only sight of a request rests on these rows.
- `general_request_documents`: the supporting documents (kind `admin`, type `request_attachment`), each linked to the
  step it came with, append-only.
Written only by `services/general_requests.py`; never deleted."""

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

from aslms.db.base import (
    ActorSnapshotMixin,
    Base,
    CreatedAtMixin,
    RefNoMixin,
    TableClass,
    TimestampMixin,
    pg_enum,
    ref_code,
    uuid_fk,
    uuid_pk,
)
from aslms.domain.reference import GeneralRequestKind


class GeneralRequestStatus(enum.StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    CLOSED = "closed"
    WITHDRAWN = "withdrawn"


class GeneralRequestLevel(enum.StrEnum):
    DEPARTMENT = "department"
    STATE = "state"


class GeneralRequestOutcome(enum.StrEnum):
    DONE = "done"
    NOT_POSSIBLE = "not_possible"


class GeneralRequestStepKind(enum.StrEnum):
    RAISED = "raised"
    ROUTED = "routed"
    FORWARDED = "forwarded"
    SENT_BACK = "sent_back"
    TAKEN = "taken"
    REMARK = "remark"
    RESOLVED = "resolved"
    REOPENED = "reopened"
    CLOSED = "closed"
    AUTO_CLOSED = "auto_closed"
    WITHDRAWN = "withdrawn"
    HEAD_ALERTED = "head_alerted"


class GeneralRequest(TimestampMixin, RefNoMixin, ActorSnapshotMixin, Base):
    """One general request. The actor snapshot is the requester at the moment of raising. `last_seq` is the track's
    last step number; `waiting_since` when it entered its current queue; `period_started_at` the start of the current
    30-day count (the raise or the latest reopen) and `head_alerted_at` when the head was alerted in that period."""

    __tablename__ = "general_requests"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        CheckConstraint("level <> 'department' OR department_id IS NOT NULL", name="level_dept"),
        CheckConstraint("(outcome IS NOT NULL) = (status IN ('resolved', 'closed'))", name="outcome"),
        CheckConstraint("(resolved_at IS NOT NULL) = (status IN ('resolved', 'closed'))", name="resolved_at"),
        CheckConstraint("(status = 'closed') = (closed_at IS NOT NULL)", name="closed"),
        CheckConstraint("(status = 'withdrawn') = (withdrawn_at IS NOT NULL)", name="withdrawn"),
        CheckConstraint("case_id IS NULL OR kind = 'case_data'", name="case_kind"),
        CheckConstraint("char_length(subject) BETWEEN 5 AND 150", name="subject"),
        CheckConstraint("char_length(description) BETWEEN 10 AND 4000", name="description"),
        Index("ix_general_requests_queue", "status", "level", "department_id", "waiting_since"),
        Index("ix_general_requests_requester", "requested_by_user_id", text("created_at DESC")),
        Index(
            "ix_general_requests_resolved",
            "resolved_at",
            postgresql_where=text("status = 'resolved'"),
        ),
        Index(
            "ix_general_requests_head_due",
            "period_started_at",
            postgresql_where=text("status = 'open' AND head_alerted_at IS NULL"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[GeneralRequestKind] = ref_code(GeneralRequestKind, "ref_general_request_kind")
    subject: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict | None] = mapped_column(JSONB)
    case_id: Mapped[uuid.UUID | None] = uuid_fk("cases.id", nullable=True)
    status: Mapped[GeneralRequestStatus] = mapped_column(
        pg_enum(GeneralRequestStatus, "general_request_status"), nullable=False, server_default="open"
    )
    level: Mapped[GeneralRequestLevel] = mapped_column(
        pg_enum(GeneralRequestLevel, "general_request_level"), nullable=False
    )
    department_id: Mapped[uuid.UUID | None] = uuid_fk("offices.id", nullable=True)
    requested_by_user_id: Mapped[uuid.UUID] = uuid_fk("users.id", index=False)
    requested_by_membership_id: Mapped[uuid.UUID | None] = uuid_fk("user_memberships.id", nullable=True)
    last_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    waiting_since: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    send_back_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    reopen_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    period_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    head_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[GeneralRequestOutcome | None] = mapped_column(
        pg_enum(GeneralRequestOutcome, "general_request_outcome")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_user_id: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True, ondelete="SET NULL")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GeneralRequestStep(CreatedAtMixin, ActorSnapshotMixin, Base):
    """One step of the track. `from_level` / `to_level` are set only when the step moves the request; `status_after`
    is the request's status after the step. System steps (`routed`, `auto_closed`, `head_alerted`) have no actor
    login. Append-only."""

    __tablename__ = "general_request_steps"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        UniqueConstraint("request_id", "seq", name="uq_general_request_steps_seq"),
        CheckConstraint(
            "kind NOT IN ('forwarded', 'sent_back', 'taken', 'remark', 'resolved', 'reopened') "
            "OR char_length(remark) BETWEEN 3 AND 2000",
            name="remark",
        ),
        CheckConstraint("remark IS NULL OR char_length(remark) <= 2000", name="remark_length"),
        CheckConstraint("(kind = 'resolved') = (outcome IS NOT NULL)", name="outcome"),
        CheckConstraint(
            "kind NOT IN ('routed', 'auto_closed', 'head_alerted') OR actor_user_id IS NULL", name="system"
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    request_id: Mapped[uuid.UUID] = uuid_fk("general_requests.id", index=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[GeneralRequestStepKind] = mapped_column(
        pg_enum(GeneralRequestStepKind, "general_request_step_kind"), nullable=False
    )
    from_level: Mapped[GeneralRequestLevel | None] = mapped_column(
        pg_enum(GeneralRequestLevel, "general_request_level")
    )
    to_level: Mapped[GeneralRequestLevel | None] = mapped_column(
        pg_enum(GeneralRequestLevel, "general_request_level")
    )
    status_after: Mapped[GeneralRequestStatus] = mapped_column(
        pg_enum(GeneralRequestStatus, "general_request_status"), nullable=False
    )
    outcome: Mapped[GeneralRequestOutcome | None] = mapped_column(
        pg_enum(GeneralRequestOutcome, "general_request_outcome")
    )
    remark: Mapped[str | None] = mapped_column(Text)
    acting_membership_id: Mapped[uuid.UUID | None] = uuid_fk("user_memberships.id", nullable=True)


class GeneralRequestHeadAlert(CreatedAtMixin, Base):
    """The 30-day alert to the Head of Department (decision 27): one per request and open period (`period_seq`, the
    seq of the step that opened the period). The head may read the request while they still hold that department's
    head membership. Append-only."""

    __tablename__ = "general_request_head_alerts"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        UniqueConstraint("request_id", "period_seq", name="uq_general_request_head_alerts_period"),
        Index("ix_general_request_head_alerts_head", "head_user_id", "request_id"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    request_id: Mapped[uuid.UUID] = uuid_fk("general_requests.id", index=False)
    step_id: Mapped[uuid.UUID] = uuid_fk("general_request_steps.id")
    period_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    head_user_id: Mapped[uuid.UUID] = uuid_fk("users.id", index=False)
    head_membership_id: Mapped[uuid.UUID] = uuid_fk("user_memberships.id")
    alert_id: Mapped[uuid.UUID] = uuid_fk("alerts.id")


class GeneralRequestDocument(CreatedAtMixin, ActorSnapshotMixin, Base):
    """A supporting document of a request (kind `admin`, type `request_attachment`), linked to the step it came with.
    Append-only; never archived or deleted (a wrong file is answered by a remark)."""

    __tablename__ = "general_request_documents"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (UniqueConstraint("request_id", "document_id"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    request_id: Mapped[uuid.UUID] = uuid_fk("general_requests.id", index=False)
    step_id: Mapped[uuid.UUID] = uuid_fk("general_request_steps.id")
    document_id: Mapped[uuid.UUID] = uuid_fk("documents.id")
