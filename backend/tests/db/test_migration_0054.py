"""Migration 0054 (design `show-business-row-fixes`, decision 2): the unique key of `case_hearings` over court rows only
(`ix_case_hearings_court_key`) and one officer's row per (case, date) (`ix_case_hearings_manual_date`), the old
constraint dropped; the upgrade stopping on two `manual` rows of one (case, date); the downgrade refused while a `manual`
row and a court row share a key, then restoring the constraint; up again."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

OLD = "uq_case_hearings_case_id_business_date_purpose"
NEW = {"ix_case_hearings_court_key", "ix_case_hearings_manual_date"}
D = "2026-12-23"


def _indexes(conn) -> set[str]:
    return set(
        conn.execute(sa.text("SELECT indexname FROM pg_indexes WHERE tablename = 'case_hearings'")).scalars()
    )


def _case(conn) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO courts (est_code, name, court_level, ref_code, napix_family) "
            "VALUES ('GAHC01', 'Gauhati High Court', 'hc', 'GHC', 'hc')"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO cases (court_id, ref_no, first_seen_source) "
            "SELECT id, 'ASLMS/GHC/CASE/2026/000001', 'manual' FROM courts"
        )
    )


def _hearing(conn, source: str, purpose: str = "HEARING") -> None:
    conn.execute(
        sa.text(
            "INSERT INTO case_hearings (case_id, business_date, purpose, source) "
            "SELECT id, CAST(:d AS date), :p, CAST(:s AS hearing_source) FROM cases"
        ),
        {"d": D, "p": purpose, "s": source},
    )


def test_migration_0054_up_refused_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0053")
        with engine.connect() as conn:
            idx = _indexes(conn)
            assert OLD in idx and not (NEW & idx)
        # the upgrade stops on two manual rows of one (case, date) (the old key allows them with two purposes)
        with engine.begin() as conn:
            _case(conn)
            _hearing(conn, "manual", "HEARING")
            _hearing(conn, "manual", "ORDERS")
        with pytest.raises(RuntimeError, match="cannot upgrade to 0054: 1 "):
            command.upgrade(cfg, "0054")
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM case_hearings WHERE purpose = 'ORDERS'"))
        command.upgrade(cfg, "0054")
        with engine.connect() as conn:
            idx = _indexes(conn)
            assert NEW <= idx and OLD not in idx
            assert (
                conn.execute(
                    sa.text("SELECT count(*) FROM pg_constraint WHERE conname = :n"), {"n": OLD}
                ).scalar()
                == 0
            )
        # an officer's row and a court row of one key live side by side
        with engine.begin() as conn:
            _hearing(conn, "dossier", "HEARING")
        # a second officer's row of the (case, date) is refused, whatever its purpose
        with pytest.raises(sa.exc.IntegrityError, match="ix_case_hearings_manual_date"):
            with engine.begin() as conn:
                _hearing(conn, "manual", "ORDERS")
        # two court rows of one key are refused, whatever their court source
        with pytest.raises(sa.exc.IntegrityError, match="ix_case_hearings_court_key"):
            with engine.begin() as conn:
                _hearing(conn, "show_business", "HEARING")
        # the downgrade refuses while the manual and the dossier row share (case, date, purpose)
        with pytest.raises(RuntimeError, match="cannot downgrade 0054: 1 "):
            command.downgrade(cfg, "0053")
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM case_hearings WHERE source = 'dossier'"))
        command.downgrade(cfg, "0053")
        with engine.connect() as conn:
            idx = _indexes(conn)
            assert OLD in idx and not (NEW & idx)
        with pytest.raises(sa.exc.IntegrityError, match=OLD):
            with engine.begin() as conn:
                _hearing(conn, "dossier", "HEARING")
        with engine.begin() as conn:
            wipe(conn)
    finally:
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        idx = _indexes(conn)
        assert NEW <= idx and OLD not in idx
