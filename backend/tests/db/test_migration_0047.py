"""Migration 0047 (design `manual-case-entry`, round 6, "Migration 0047 case_entry_import", `test_migration_0047`): the
two tables with their enum types, checks, triggers, grants and class comments, the foreign key of
`case_entries.import_row_id`, the `fetch_kind` value; up, down, up; the downgrade refuses while an import exists; the
function `cases.enter_bulk` comes from the seed only."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.orm import sessionmaker

from aslms.services.seed import seed_all
from tests.db.conftest import alembic_config, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

TABLES = ("case_entry_imports", "case_entry_import_rows")


def _q(conn, sql: str, **kw):
    return conn.execute(sa.text(sql), kw).scalar()


def test_migration_0047_up_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0046")
        with engine.connect() as conn:
            for t in TABLES:
                assert _q(conn, f"SELECT to_regclass('public.{t}') IS NULL"), t
            assert _q(conn, "SELECT count(*) FROM pg_type WHERE typname = 'case_import_status'") == 0
            assert (
                _q(
                    conn,
                    "SELECT count(*) FROM pg_constraint "
                    "WHERE conname = 'fk_case_entries_import_row_id_case_entry_import_rows'",
                )
                == 0
            )
        command.upgrade(cfg, "0047")
        with engine.connect() as conn:
            for t in TABLES:
                assert _q(conn, f"SELECT obj_description('public.{t}'::regclass)") == "class=transaction", t
                assert _q(conn, "SELECT count(*) FROM pg_trigger WHERE tgname = :n", n=f"{t}_updated_at") == 1
            assert (
                _q(
                    conn,
                    "SELECT count(*) FROM pg_type WHERE typname IN ('case_import_status', 'case_import_row_state')",
                )
                == 2
            )
            assert "entry_lookup" in set(
                conn.execute(sa.text("SELECT unnest(enum_range(NULL::fetch_kind))::text")).scalars()
            )
            checks = set(
                conn.execute(
                    sa.text(
                        "SELECT conname FROM pg_constraint WHERE contype = 'c' AND conname LIKE 'ck_case_entry_im%'"
                    )
                ).scalars()
            )
            assert checks == {
                "ck_case_entry_imports_applied",
                "ck_case_entry_imports_abandoned",
                "ck_case_entry_import_rows_applied",
            }
            assert (
                _q(
                    conn,
                    "SELECT confdeltype FROM pg_constraint "
                    "WHERE conname = 'fk_case_entries_import_row_id_case_entry_import_rows'",
                )
                == "r"
            )

            def priv(role, table, p):
                return _q(conn, "SELECT has_table_privilege(:r, :t, :p)", r=role, t=table, p=p)

            for t in TABLES:
                assert priv("aslms_readonly", t, "SELECT") and not priv("aslms_readonly", t, "INSERT"), t
                assert priv("aslms_app", t, "UPDATE") and not priv("aslms_app", t, "DELETE"), t

        # an import blocks the downgrade
        with engine.begin() as conn:
            conn.execute(
                sa.text("SET LOCAL session_replication_role = replica")
            )  # fixture rows, no FK checks
            conn.execute(
                sa.text(
                    "INSERT INTO case_entry_imports (department_id, membership_id, file_sha256, file_name, "
                    "file_bytes, row_count, status, counts) VALUES (uuid_generate_v7(), uuid_generate_v7(), "
                    "repeat('a', 64), 'x.xlsx', 10, 1, 'checked', '{}')"
                )
            )
        with pytest.raises(Exception, match="cannot downgrade 0047"):
            command.downgrade(cfg, "0046")
        with engine.begin() as conn:
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(sa.text("DELETE FROM case_entry_imports"))
            # applied without its time, or a row applied without its entry, is refused
            with pytest.raises(sa.exc.IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        sa.text(
                            "INSERT INTO case_entry_imports (department_id, membership_id, file_sha256, file_name, "
                            "file_bytes, row_count, status, counts) VALUES (uuid_generate_v7(), "
                            "uuid_generate_v7(), repeat('a', 64), 'x.xlsx', 10, 1, 'applied', '{}')"
                        )
                    )
        command.downgrade(cfg, "0046")
        with engine.connect() as conn:
            for t in TABLES:
                assert _q(conn, f"SELECT to_regclass('public.{t}') IS NULL"), t
        command.upgrade(cfg, "head")
        with sessionmaker(bind=engine)() as s:
            assert (
                s.scalar(sa.text("SELECT count(*) FROM ref_permission WHERE code = 'cases.enter_bulk'")) == 0
            )
            seed_all(s)
            s.commit()
            assert (
                s.scalar(sa.text("SELECT count(*) FROM ref_permission WHERE code = 'cases.enter_bulk'")) == 1
            )
            on = set(
                s.scalars(
                    sa.text(
                        "SELECT role::text FROM role_permissions WHERE permission = 'cases.enter_bulk' AND is_enabled"
                    )
                ).all()
            )
            assert on == {"dept_admin"}
    finally:
        wipe_if_migrated(db_url)
        command.upgrade(cfg, "head")
