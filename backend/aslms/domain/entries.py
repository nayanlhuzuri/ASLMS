"""Manual case entry (design `manual-case-entry`, round 3, row 295, migration 0046; docs/schema/schema.md, "Manual case
entry"): cases entered by hand for any court, looked up in ASLMS and NAPIX first.

- `case_entries` (transaction): one row per case entered by hand, with its state (`manual` until linked to the court
  record, `court` once confirmed or linked), the typed CNR (never written to `cases.cnr`), the current entry-only
  values and the re-check ladder (round 4). Written only by `services/case_entry.py` and `services/entry_recheck.py`.
- `case_entry_versions` (transaction, append-only): every version of the typed record (entered, corrected, hearing
  update, court linked), with the changed keys and the reason.
- `case_entry_lookups` (transaction): one row per lookup a person asked for; a save names an unexpired, unused one.
- `case_entry_matches` (transaction): link candidates found later (written from round 4).
- `case_chain_links` (transaction): the earlier and later stages of one dispute, ended once, never deleted.
- `case_entry_imports` and `case_entry_import_rows` (transaction; round 6, row 298, migration 0047): a department's
  sheet of cases, checked, looked up in the court records and applied; the workbook itself is never stored.
  Written only by `services/case_import.py`."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from aslms.db.base import (
    ActorSnapshotMixin,
    Base,
    CreatedAtMixin,
    TableClass,
    TimestampMixin,
    pg_enum,
    uuid_fk,
    uuid_pk,
)
from aslms.domain.courts import NapixFamily


class CaseEntryOrigin(enum.StrEnum):
    FORM = "form"  # Enter a Case on Case Inbox
    SEARCH = "search"  # "Not Found? Enter This Case" on Search
    IMPORT = "import"  # a row of a department's sheet (round 6)


class CaseEntryState(enum.StrEnum):
    MANUAL = "manual"  # no court record linked: the case is a Manual Entry
    COURT = "court"  # the court's record was confirmed at entry or linked later


class CaseEntryLookupOutcome(enum.StrEnum):
    """What the lookup a save named answered (the duplicate outcomes never reach a save)."""

    FOUND = "found"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"
    NOT_COVERED = "not_covered"


class CaseEntryLookupResult(enum.StrEnum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"
    NOT_COVERED = "not_covered"
    HELD_ELSEWHERE = "held_elsewhere"
    ALREADY_HELD = "already_held"


class OurSide(enum.StrEnum):
    PETITIONER = "petitioner"
    RESPONDENT = "respondent"
    PROFORMA = "proforma"


class CaseEntryVersionKind(enum.StrEnum):
    ENTERED = "entered"
    CORRECTED = "corrected"
    HEARING_UPDATE = "hearing_update"
    COURT_LINKED = "court_linked"


class EntryMatchSource(enum.StrEnum):
    RECHECK = "recheck"
    PIPELINE = "pipeline"


class EntryMatchStatus(enum.StrEnum):
    OPEN = "open"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class ChainRelation(enum.StrEnum):
    APPEAL = "appeal"
    REVISION = "revision"
    REVIEW = "review"
    WRIT = "writ"  # a writ against the lower order
    TRANSFER = "transfer"
    EXECUTION = "execution"
    OTHER = "other"


class ChainLinkSource(enum.StrEnum):
    OFFICER = "officer"
    SUGGESTION = "suggestion"  # accepted from the court's lower-court fields


class CaseEntry(TimestampMixin, ActorSnapshotMixin, Base):
    """One case entered by hand. The actor snapshot is the enterer. Never deleted."""

    __tablename__ = "case_entries"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        CheckConstraint("(state = 'court') = (linked_at IS NOT NULL)", name="linked"),
        CheckConstraint("recheck_next_at IS NULL OR state = 'manual'", name="recheck"),
        CheckConstraint("entry_group_kind = 'subject'", name="group_kind"),
        ForeignKeyConstraint(
            ["entry_group_id", "entry_group_kind"],
            ["insight_groups.id", "insight_groups.kind"],
            ondelete="RESTRICT",
            name="fk_case_entries_entry_group_id_insight_groups",
        ),
        Index(
            "ix_case_entries_recheck_due",
            "recheck_next_at",
            postgresql_where=text("state = 'manual' AND recheck_next_at IS NOT NULL"),
        ),
        Index(
            "ix_case_entries_typed_cnr",
            "typed_cnr",
            unique=True,
            postgresql_where=text("state = 'manual' AND typed_cnr IS NOT NULL"),
        ),
        Index("ix_case_entries_department_created", "department_id", "created_at"),
        Index("ix_case_entries_entry_group_id", "entry_group_id"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    court_id: Mapped[uuid.UUID] = uuid_fk("courts.id")
    department_id: Mapped[uuid.UUID] = uuid_fk("offices.id", index=False)
    membership_id: Mapped[uuid.UUID] = uuid_fk("user_memberships.id")
    origin: Mapped[CaseEntryOrigin] = mapped_column(
        pg_enum(CaseEntryOrigin, "case_entry_origin"), nullable=False
    )
    # the sheet row it came from (round 6; the foreign key is added by migration 0047, `use_alter` because the rows
    # point back at their entry)
    import_row_id: Mapped[uuid.UUID | None] = uuid_fk(
        "case_entry_import_rows.id", nullable=True, use_alter=True
    )
    lookup_id: Mapped[uuid.UUID | None] = uuid_fk("case_entry_lookups.id", nullable=True)
    lookup_outcome: Mapped[CaseEntryLookupOutcome] = mapped_column(
        pg_enum(CaseEntryLookupOutcome, "case_entry_lookup_outcome"), nullable=False
    )
    state: Mapped[CaseEntryState] = mapped_column(pg_enum(CaseEntryState, "case_entry_state"), nullable=False)
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    linked_by_user_id: Mapped[uuid.UUID | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL", index=False
    )
    typed_cnr: Mapped[str | None] = mapped_column(String(16))
    current_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    our_side: Mapped[OurSide | None] = mapped_column(pg_enum(OurSide, "our_side"))
    subject: Mapped[str | None] = mapped_column(String(500))
    entry_group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    entry_group_kind: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=text("'subject'")
    )
    recheck_next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recheck_daily_until: Mapped[date | None] = mapped_column(Date)
    recheck_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_recheck_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_recheck_outcome: Mapped[str | None] = mapped_column(String(20))


class CaseEntryVersion(CreatedAtMixin, ActorSnapshotMixin, Base):
    """One version of the typed record: `values` is the whole record after this version. Append-only."""

    __tablename__ = "case_entry_versions"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        UniqueConstraint("entry_id", "version"),
        CheckConstraint("kind <> 'corrected' OR char_length(reason) BETWEEN 5 AND 500", name="reason"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    entry_id: Mapped[uuid.UUID] = uuid_fk("case_entries.id")
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    kind: Mapped[CaseEntryVersionKind] = mapped_column(
        pg_enum(CaseEntryVersionKind, "case_entry_version_kind"), nullable=False
    )
    values: Mapped[dict] = mapped_column(JSONB, nullable=False)
    changed: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False, server_default=text("'{}'"))
    reason: Mapped[str | None] = mapped_column(String(500))
    acting_membership_id: Mapped[uuid.UUID | None] = uuid_fk("user_memberships.id", nullable=True)


class CaseEntryLookup(TimestampMixin, Base):
    """One lookup a person asked for (decision 30). Never deleted."""

    __tablename__ = "case_entry_lookups"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        CheckConstraint(
            "outcome NOT IN ('found', 'held_elsewhere', 'already_held') OR found_case_id IS NOT NULL "
            "OR candidates <> '[]'::jsonb",
            name="found",
        ),
        Index("ix_case_entry_lookups_user_created", "user_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True, index=False)
    membership_id: Mapped[uuid.UUID | None] = uuid_fk("user_memberships.id", nullable=True)
    court_id: Mapped[uuid.UUID] = uuid_fk("courts.id")
    request: Mapped[dict] = mapped_column(JSONB, nullable=False)
    family: Mapped[NapixFamily | None] = mapped_column(pg_enum(NapixFamily, "napix_family"))
    outcome: Mapped[CaseEntryLookupResult] = mapped_column(
        pg_enum(CaseEntryLookupResult, "case_entry_lookup_result"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(40))
    found_case_id: Mapped[uuid.UUID | None] = uuid_fk("cases.id", nullable=True)
    held_by_office_id: Mapped[uuid.UUID | None] = uuid_fk("offices.id", nullable=True)
    candidates: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    calls: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CaseEntryMatch(TimestampMixin, Base):
    """A link candidate: a court record found later for an open manual entry (decision 39; written from round 4)."""

    __tablename__ = "case_entry_matches"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        UniqueConstraint("entry_id", "cnr"),
        Index(
            "ix_case_entry_matches_open", "entry_id", unique=True, postgresql_where=text("status = 'open'")
        ),
        Index("ix_case_entry_matches_court_case", "court_case_id", postgresql_where=text("status = 'open'")),
        CheckConstraint("(status = 'open') = (decided_at IS NULL)", name="decided"),
        CheckConstraint("status <> 'rejected' OR char_length(decision_remark) >= 3", name="reject"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    entry_id: Mapped[uuid.UUID] = uuid_fk("case_entries.id", index=False)
    cnr: Mapped[str] = mapped_column(String(16), nullable=False)
    court_case_id: Mapped[uuid.UUID | None] = uuid_fk("cases.id", nullable=True, index=False)
    found_by: Mapped[EntryMatchSource] = mapped_column(
        pg_enum(EntryMatchSource, "entry_match_source"), nullable=False
    )
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False)
    napix_response_id: Mapped[uuid.UUID | None] = uuid_fk("napix_responses.id", nullable=True)
    status: Mapped[EntryMatchStatus] = mapped_column(
        pg_enum(EntryMatchStatus, "entry_match_status"), nullable=False, server_default="open"
    )
    result: Mapped[str | None] = mapped_column(String(30))
    alert_id: Mapped[uuid.UUID | None] = uuid_fk("alerts.id", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_remark: Mapped[str | None] = mapped_column(String(500))
    decided_by_user_id: Mapped[uuid.UUID | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL", index=False
    )
    decided_by_name: Mapped[str | None] = mapped_column(String(200))
    decided_by_designation: Mapped[str | None] = mapped_column(String(200))
    decided_by_office_code: Mapped[str | None] = mapped_column(String(40))


class CaseChainLink(TimestampMixin, ActorSnapshotMixin, Base):
    """A lower and a higher stage of one dispute (decision 46). The actor snapshot is the linker; the link is ended
    once (trigger `case_chain_links_end_once`) and never deleted."""

    __tablename__ = "case_chain_links"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        CheckConstraint("lower_case_id <> higher_case_id", name="not_self"),
        CheckConstraint("(ended_at IS NULL) = (end_reason IS NULL)", name="ended"),
        Index(
            "ix_case_chain_links_active",
            "lower_case_id",
            "higher_case_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    lower_case_id: Mapped[uuid.UUID] = uuid_fk("cases.id")
    higher_case_id: Mapped[uuid.UUID] = uuid_fk("cases.id")
    relation: Mapped[ChainRelation] = mapped_column(pg_enum(ChainRelation, "chain_relation"), nullable=False)
    note: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[ChainLinkSource] = mapped_column(
        pg_enum(ChainLinkSource, "chain_link_source"), nullable=False
    )
    lower_court_row_id: Mapped[uuid.UUID | None] = uuid_fk("case_lower_courts.id", nullable=True)
    acting_membership_id: Mapped[uuid.UUID] = uuid_fk("user_memberships.id")
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(300))
    ended_by_user_id: Mapped[uuid.UUID | None] = uuid_fk(
        "users.id", nullable=True, ondelete="SET NULL", index=False
    )
    ended_by_name: Mapped[str | None] = mapped_column(String(200))
    ended_by_designation: Mapped[str | None] = mapped_column(String(200))
    ended_by_office_code: Mapped[str | None] = mapped_column(String(40))


class CaseImportStatus(enum.StrEnum):
    CHECKED = "checked"  # the sheet read and every row checked, with no court call
    LOOKING_UP = "looking_up"  # Check the Court Records queued: rows wait for their court lookup
    READY = "ready"  # every queued lookup has answered
    APPLIED = "applied"  # the one audited apply ran
    ABANDONED = "abandoned"  # not applied within 7 days (the 03:50 IST job)


class CaseImportRowState(enum.StrEnum):
    ERROR = "error"  # a problem in the row: it is never applied
    READY = "ready"  # checked, nothing held: waits for its court lookup
    LOOKING_UP = "looking_up"  # its court lookup is queued
    FOUND = "found"  # an unclaimed court record: applied only when ticked
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"  # the court could not be checked: saved as a manual entry, re-checked later
    NOT_COVERED = "not_covered"  # a forum ASLMS cannot check: saved as a manual entry
    HELD_ELSEWHERE = "held_elsewhere"  # another department holds it: never claimed from the sheet
    ALREADY_HELD = "already_held"  # the department already holds it
    REPEAT_IN_SHEET = "repeat_in_sheet"  # the same case on an earlier row of the sheet
    APPLIED = "applied"
    SKIPPED = "skipped"  # left out at apply (not ticked, or held by then)


class CaseEntryImport(TimestampMixin, ActorSnapshotMixin, Base):
    """One sheet checked for a department (decision 49). The actor snapshot is who checked it. Never deleted."""

    __tablename__ = "case_entry_imports"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        CheckConstraint("(status = 'applied') = (applied_at IS NOT NULL)", name="applied"),
        CheckConstraint("(status = 'abandoned') = (abandoned_at IS NOT NULL)", name="abandoned"),
        Index("ix_case_entry_imports_department_created", "department_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    department_id: Mapped[uuid.UUID] = uuid_fk("offices.id", index=False)
    membership_id: Mapped[uuid.UUID] = uuid_fk("user_memberships.id")
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    file_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[CaseImportStatus] = mapped_column(
        pg_enum(CaseImportStatus, "case_import_status"), nullable=False
    )
    plan_fingerprint: Mapped[str | None] = mapped_column(String(12))
    counts: Mapped[dict] = mapped_column(JSONB, nullable=False)
    lookups_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    abandoned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CaseEntryImportRow(TimestampMixin, Base):
    """One data row of a sheet, parsed into the entry `values` shape, with its problems and state. Never deleted."""

    __tablename__ = "case_entry_import_rows"
    __table_class__ = TableClass.TRANSACTION
    __table_args__ = (
        UniqueConstraint("import_id", "row_no"),
        CheckConstraint("(state = 'applied') = (entry_id IS NOT NULL)", name="applied"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    import_id: Mapped[uuid.UUID] = uuid_fk("case_entry_imports.id", index=False)
    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    values: Mapped[dict] = mapped_column(JSONB, nullable=False)
    problems: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    state: Mapped[CaseImportRowState] = mapped_column(
        pg_enum(CaseImportRowState, "case_import_row_state"), nullable=False
    )
    lookup_id: Mapped[uuid.UUID | None] = uuid_fk("case_entry_lookups.id", nullable=True)
    found_case_id: Mapped[uuid.UUID | None] = uuid_fk("cases.id", nullable=True)
    confirm: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    entry_id: Mapped[uuid.UUID | None] = uuid_fk("case_entries.id", nullable=True)
