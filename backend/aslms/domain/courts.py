"""Group 2 — court masters synced from NAPIX, and places (states, districts). Masters with a NAPIX family are synced,
never typed; rows absent upstream are deactivated, never deleted. Courts and case types without a family (the Supreme
Court, tribunals and other forums) are kept by the Super Administrator (DB_STANDARD v1.6, §0 rule 2; design
`manual-case-entry`, decisions 23 to 26, migration 0045)."""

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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aslms.db.base import (
    Base,
    CreatedByMixin,
    DeactivateMixin,
    TableClass,
    TimestampMixin,
    pg_enum,
    uuid_fk,
    uuid_pk,
)


class HighCourt(TimestampMixin, DeactivateMixin, Base):
    """The NAPIX state master lists High Courts (18 = Gauhati)."""

    __tablename__ = "high_courts"
    __table_class__ = TableClass.MASTER
    id: Mapped[uuid.UUID] = uuid_pk()
    napix_state_code: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)


class CourtLevel(enum.StrEnum):
    HC = "hc"
    DC = "dc"
    SC = "sc"  # the Supreme Court of India (`SCI`; manual-case-entry, decision 24)
    TRIBUNAL = "tribunal"  # CAT, the Assam Administrative Tribunal, NGT, consumer commissions and the like
    OTHER = "other"


class NapixFamily(enum.StrEnum):
    """The NAPIX court family a court is synced from (`integration/napix/families.py`); NULL for a forum."""

    HC = "hc"
    DC = "dc"


class Court(TimestampMixin, DeactivateMixin, CreatedByMixin, Base):
    """An establishment (`est_code`), e.g. GAHC01 Principal Seat at Guwahati, or a forum without a NAPIX family (the
    Supreme Court, a tribunal; no `est_code`). `ref_code` is the court's short code in case reference numbers (`GHC`
    on all four Gauhati High Court establishments, design `case-ref-court-prefix`; a district court's `est_code`;
    `SCI`; the code the Super Administrator gives a forum): establishments of one High Court share it, two different
    courts never do. Rows with a family are written only by the masters sync, rows without one only by
    `services/courts_admin.py` and the seed (design `manual-case-entry`, decisions 23 to 25)."""

    __tablename__ = "courts"
    __table_class__ = TableClass.MASTER
    __table_args__ = (
        CheckConstraint("ref_code ~ '^[A-Z][A-Z0-9]{1,9}$' AND ref_code <> 'GOA'", name="ref_code_format"),
        ExcludeConstraint(
            ("ref_code", "="),
            (func.coalesce(text("high_court_id"), text("id")), "<>"),
            name="ex_courts_ref_code_one_court",
            using="gist",
        ),
        CheckConstraint("(napix_family IS NULL) = (est_code IS NULL)", name="napix_est"),
        CheckConstraint(
            "napix_family IS NULL OR (napix_family = 'hc' AND court_level = 'hc') "
            "OR (napix_family = 'dc' AND court_level = 'dc')",
            name="family_level",
        ),
        CheckConstraint("court_level <> 'dc' OR napix_family IS NOT NULL", name="dc_napix"),  # NULL-safe
        Index("ix_courts_level_active", "court_level", "is_active"),
        Index("ix_courts_dc_dist", "dc_dist_code", postgresql_where=text("napix_family = 'dc'")),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    est_code: Mapped[str | None] = mapped_column(String(10), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    high_court_id: Mapped[uuid.UUID | None] = uuid_fk("high_courts.id", nullable=True)
    napix_bench_no: Mapped[int | None] = mapped_column(Integer)  # the bench master's bench_id (1–4)
    bench_location: Mapped[str | None] = mapped_column(String(200))
    court_level: Mapped[CourtLevel] = mapped_column(
        pg_enum(CourtLevel, "court_level"), nullable=False, server_default="hc"
    )
    ref_code: Mapped[str] = mapped_column(String(10), nullable=False)
    napix_family: Mapped[NapixFamily | None] = mapped_column(pg_enum(NapixFamily, "napix_family"))
    # the District Court district master (300-739) and the court-complex master, as given (coverage addendum §F.1)
    dc_dist_code: Mapped[int | None] = mapped_column(SmallInteger)
    dc_dist_name: Mapped[str | None] = mapped_column(String(100))
    court_complex_name: Mapped[str | None] = mapped_column(String(200))
    district_id: Mapped[uuid.UUID | None] = uuid_fk("districts.id", nullable=True)  # exact-name match only
    short_name: Mapped[str | None] = mapped_column(String(60))


class Bench(TimestampMixin, DeactivateMixin, Base):
    """A sitting bench as the cause lists and dossiers identify it (bench_id 2048, 2068 …)."""

    __tablename__ = "benches"
    __table_class__ = TableClass.MASTER
    __table_args__ = (UniqueConstraint("court_id", "bench_id"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    court_id: Mapped[uuid.UUID] = uuid_fk("courts.id")
    bench_id: Mapped[int] = mapped_column(Integer, nullable=False)
    judge_names: Mapped[str | None] = mapped_column(Text)
    bench_name: Mapped[str | None] = mapped_column(String(100))  # "Division Bench", from the dossier
    bench_type_code: Mapped[int | None] = mapped_column(Integer)
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CaseTypeSource(enum.StrEnum):
    NAPIX = "napix"  # the court's case-type master (sync only)
    ADMIN = "admin"  # a forum's list, kept by the Super Administrator (manual-case-entry, decision 26)


class CaseType(TimestampMixin, DeactivateMixin, CreatedByMixin, Base):
    """A court's case type: from the NAPIX master (`source = napix`, with its code) or, on a court without a NAPIX
    family, typed by the Super Administrator (`source = admin`, no code; unique by short name in the court)."""

    __tablename__ = "case_types"
    __table_class__ = TableClass.MASTER
    __table_args__ = (
        UniqueConstraint("court_id", "case_type_code"),
        CheckConstraint("(source = 'napix') = (case_type_code IS NOT NULL)", name="source_code"),
        Index(
            "ix_case_types_admin_name",
            "court_id",
            text("lower(short_name)"),
            unique=True,
            postgresql_where=text("source = 'admin'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    court_id: Mapped[uuid.UUID] = uuid_fk("courts.id")
    case_type_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    type_name: Mapped[str] = mapped_column(String(300), nullable=False)  # as the master gives it
    short_name: Mapped[str | None] = mapped_column(String(60), index=True)  # "WA"
    full_name: Mapped[str | None] = mapped_column(String(300))  # "Writ Appeal"
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String(60)), nullable=False, server_default="{}")
    source: Mapped[CaseTypeSource] = mapped_column(
        pg_enum(CaseTypeSource, "case_type_source"), nullable=False, server_default="napix"
    )


class State(TimestampMixin, DeactivateMixin, Base):
    __tablename__ = "states"
    __table_class__ = TableClass.MASTER
    id: Mapped[uuid.UUID] = uuid_pk()
    lgd_code: Mapped[int | None] = mapped_column(Integer, unique=True)
    ecourts_code: Mapped[int | None] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    dc_state_code: Mapped[int | None] = mapped_column(Integer, unique=True)  # the District Court state master


class DistrictKind(enum.StrEnum):
    DISTRICT = "district"
    AGENCY = "agency"  # CBI, NIA, C/O 99 APO in the eCourts list


class District(TimestampMixin, DeactivateMixin, Base):
    __tablename__ = "districts"
    __table_class__ = TableClass.MASTER
    __table_args__ = (
        UniqueConstraint("state_id", "name"),
        UniqueConstraint("high_court_id", "ecourts_code"),
        UniqueConstraint("state_id", "dc_dist_code"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    state_id: Mapped[uuid.UUID] = uuid_fk("states.id")
    high_court_id: Mapped[uuid.UUID | None] = uuid_fk("high_courts.id", nullable=True)
    lgd_code: Mapped[int | None] = mapped_column(Integer, unique=True)
    ecourts_code: Mapped[int | None] = mapped_column(Integer)
    ecourts_name: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[DistrictKind] = mapped_column(
        pg_enum(DistrictKind, "district_kind"), nullable=False, server_default="district"
    )
    # the District Court district master, filled only on an exact-name match (coverage addendum §F.1)
    dc_dist_code: Mapped[int | None] = mapped_column(SmallInteger)
    dc_dist_name: Mapped[str | None] = mapped_column(String(100))


class Act(TimestampMixin, DeactivateMixin, Base):
    """The NAPIX act master repeats a national act code for several acts (375 codes carry two to four names)
    and a name under several codes, so the natural key is the pair (migration 0002)."""

    __tablename__ = "acts"
    __table_class__ = TableClass.MASTER
    __table_args__ = (UniqueConstraint("national_act_code", "name"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    national_act_code: Mapped[str | None] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)


class Advocate(TimestampMixin, DeactivateMixin, Base):
    __tablename__ = "advocates"
    __table_class__ = TableClass.MASTER
    id: Mapped[uuid.UUID] = uuid_pk()
    bar_reg_no: Mapped[str | None] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    name_normalised: Mapped[str] = mapped_column(String(200), nullable=False, index=True)


class MasterKind(enum.StrEnum):
    STATE = "state"
    DISTRICT = "district"
    BENCH = "bench"
    CASE_TYPE = "case_type"
    ACT = "act"
    # the District Court masters (manual-case-entry, decision 27; migration 0045)
    DC_STATE = "dc_state"
    DC_DISTRICT = "dc_district"
    DC_COURT_COMPLEX = "dc_court_complex"
    DC_CASE_TYPE = "dc_case_type"


class MasterSyncRun(Base):
    __tablename__ = "master_sync_runs"
    __table_class__ = TableClass.DERIVED
    id: Mapped[uuid.UUID] = uuid_pk()
    master: Mapped[MasterKind] = mapped_column(pg_enum(MasterKind, "master_kind"), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    inserted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    deactivated: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    sha256: Mapped[str | None] = mapped_column(String(64))
