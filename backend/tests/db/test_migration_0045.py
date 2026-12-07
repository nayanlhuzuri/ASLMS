"""Migration 0045 (design `manual-case-entry`, round 2, "Migration 0045 courts_and_forums", `test_migration_0045`):
the High Court seats take `napix_family = 'hc'`, the new columns, checks, indexes, enum values and `case_processes`
with its trigger, grants and class comment; up, down, up; the downgrade refuses while District Courts, forums other
than the seeded `SCI`, Supreme Court cases, forum case types or case processes exist, and removes the unused `SCI`."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle


def _q(conn, sql: str, **kw):
    return conn.execute(sa.text(sql), kw).scalar()


def _columns(conn, table: str) -> set[str]:
    return set(
        conn.execute(
            sa.text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table}
        ).scalars()
    )


def _court(conn, code: str, level: str, family: str | None, est: str | None) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO courts (est_code, name, court_level, ref_code, napix_family) "
            "VALUES (:est, :name, CAST(:level AS court_level), :code, CAST(:family AS napix_family))"
        ),
        {"est": est, "name": f"Court {code}", "level": level, "code": code, "family": family},
    )


def test_migration_0045_up_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0044")
        with engine.connect() as conn:
            assert "napix_family" not in _columns(conn, "courts")
            assert _q(conn, "SELECT to_regclass('public.case_processes') IS NULL")
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO courts (est_code, name, court_level, ref_code) "
                    "VALUES ('GAHC01', 'Gauhati High Court', 'hc', 'GHC')"
                )
            )
        command.upgrade(cfg, "0045")
        with engine.connect() as conn:
            assert _q(conn, "SELECT napix_family::text FROM courts WHERE est_code = 'GAHC01'") == "hc"
            assert {
                "napix_family",
                "dc_dist_code",
                "dc_dist_name",
                "court_complex_name",
                "district_id",
                "short_name",
                "created_by",
                "updated_by",
            } <= _columns(conn, "courts")
            assert {"source", "created_by", "updated_by"} <= _columns(conn, "case_types")
            assert {"ci_cri", "court_no", "hide_pet_name", "hide_res_name", "hide_party_names"} <= _columns(
                conn, "cases"
            )
            assert "court_adv_code" in _columns(conn, "case_advocates")
            assert "dc_state_code" in _columns(conn, "states")
            assert {"dc_dist_code", "dc_dist_name"} <= _columns(conn, "districts")
            levels = set(
                conn.execute(sa.text("SELECT unnest(enum_range(NULL::court_level))::text")).scalars()
            )
            assert {"hc", "dc", "sc", "tribunal", "other"} == levels
            kinds = set(conn.execute(sa.text("SELECT unnest(enum_range(NULL::master_kind))::text")).scalars())
            assert {"dc_state", "dc_district", "dc_court_complex", "dc_case_type"} <= kinds
            assert "manual" in set(
                conn.execute(sa.text("SELECT unnest(enum_range(NULL::first_seen_source))::text")).scalars()
            )
            checks = set(
                conn.execute(
                    sa.text(
                        "SELECT conname FROM pg_constraint WHERE conrelid = 'courts'::regclass AND contype = 'c'"
                    )
                ).scalars()
            )
            assert {"ck_courts_napix_est", "ck_courts_family_level", "ck_courts_dc_napix"} <= checks
            indexes = set(
                conn.execute(
                    sa.text("SELECT indexname FROM pg_indexes WHERE tablename IN ('courts', 'case_types')")
                ).scalars()
            )
            assert {"ix_courts_level_active", "ix_courts_dc_dist", "ix_courts_district_id"} <= indexes
            assert "ix_case_types_admin_name" in indexes
            trigger = _q(
                conn,
                "SELECT count(*) FROM pg_trigger WHERE tgname = 'case_processes_updated_at' AND NOT tgisinternal",
            )
            assert trigger == 1
            priv = lambda role, p: _q(  # noqa: E731
                conn, "SELECT has_table_privilege(:r, 'case_processes', :p)", r=role, p=p
            )
            assert priv("aslms_readonly", "SELECT") and not priv("aslms_readonly", "INSERT")
            assert (
                priv("aslms_app", "INSERT")
                and priv("aslms_app", "UPDATE")
                and not priv("aslms_app", "DELETE")
            )
            assert _q(conn, "SELECT obj_description('case_processes'::regclass)") == "class=transaction"
        # the checks hold in the database
        with engine.connect() as conn:
            with pytest.raises(sa.exc.IntegrityError):
                _court(conn, "DCX", "dc", None, None)
            conn.rollback()
        # the downgrade refuses while what 0045 made possible is in use
        with engine.begin() as conn:
            _court(conn, "SCI", "sc", None, None)
            _court(conn, "ASKM01", "dc", "dc", "ASKM01")
        with pytest.raises(Exception, match="district court"):
            command.downgrade(cfg, "0044")
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM courts WHERE ref_code = 'ASKM01'"))
            _court(conn, "CAT", "tribunal", None, None)
        with pytest.raises(Exception, match="forum"):
            command.downgrade(cfg, "0044")
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM courts WHERE ref_code = 'CAT'"))
            conn.execute(
                sa.text(
                    "INSERT INTO case_types (court_id, type_name, short_name, source) "
                    "SELECT id, 'SLP', 'SLP', 'admin' FROM courts WHERE ref_code = 'SCI'"
                )
            )
        with pytest.raises(Exception, match="forum case type"):
            command.downgrade(cfg, "0044")
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM case_types"))
        command.downgrade(cfg, "0044")  # only the seeded, unused SCI: removed
        with engine.connect() as conn:
            assert _q(conn, "SELECT count(*) FROM courts") == 1
            assert (
                _q(
                    conn,
                    "SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'courts' AND column_name = 'est_code'",
                )
                == "NO"
            )
            assert (
                _q(conn, "SELECT count(*) FROM pg_type WHERE typname IN ('napix_family', 'case_type_source')")
                == 0
            )
    finally:
        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM courts"))
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert _q(conn, "SELECT to_regclass('public.case_processes') IS NOT NULL")
