"""Migration 0051 (design `show-business-new-hearings`, "Data"): `hearing_business_checks` with its three enum types,
CHECKs, indexes, `set_updated_at`, grants (no DELETE for `aslms_app`) and class comment, the `ref_event_type` row and
the `fetch_kind` value; up, a downgrade refused while a `show_business` queue row exists, down on an empty table, up."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

TABLE = "hearing_business_checks"
ENUMS = ("hearing_business_found_by", "hearing_business_state", "hearing_business_answer")


def _state(conn) -> dict:
    q = lambda sql: conn.execute(sa.text(sql)).scalar()  # noqa: E731
    return {
        "table": bool(q(f"SELECT to_regclass('public.{TABLE}') IS NOT NULL")),
        "enums": q(f"SELECT count(*) FROM pg_type WHERE typname IN {ENUMS!r}"),
        "event": q("SELECT count(*) FROM ref_event_type WHERE code = 'hearing_business_recorded'"),
        # PostgreSQL cannot drop an enum value: it stays after the downgrade
        "kind": q(
            "SELECT count(*) FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "WHERE t.typname = 'fetch_kind' AND e.enumlabel = 'show_business'"
        ),
    }


def test_migration_0051_up_refused_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0050")
        with engine.connect() as conn:
            assert {k: v for k, v in _state(conn).items() if k != "kind"} == {
                "table": False,
                "enums": 0,
                "event": 0,
            }
        command.upgrade(cfg, "0051")
        with engine.connect() as conn:
            assert _state(conn) == {"table": True, "enums": 3, "event": 1, "kind": 1}
            row = conn.execute(
                sa.text(
                    "SELECT label, timeline_label, is_tracking_card, sort_order FROM ref_event_type "
                    "WHERE code = 'hearing_business_recorded'"
                )
            ).one()
            # the seed's sort order, the enum's 49th member x 10 (design show-business-new-hearings-advisories, 1)
            assert tuple(row) == ("Hearing business recorded", "What happened at a hearing", False, 490)
            indexes = set(
                conn.execute(
                    sa.text("SELECT indexname FROM pg_indexes WHERE tablename = :t"), {"t": TABLE}
                ).scalars()
            )
            assert {
                "pk_hearing_business_checks",
                "uq_hearing_business_checks_case_id_business_date",
                "ix_hearing_business_checks_due",
                "ix_hearing_business_checks_response_id",
            } == indexes
            checks = set(
                conn.execute(
                    sa.text(
                        "SELECT conname FROM pg_constraint WHERE conrelid = CAST(:t AS regclass) AND contype = 'c'"
                    ),
                    {"t": TABLE},
                ).scalars()
            )
            assert checks == {
                "ck_hearing_business_checks_waiting",
                "ck_hearing_business_checks_given",
                "ck_hearing_business_checks_asks",
            }
            triggers = set(
                conn.execute(
                    sa.text(
                        "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal AND tgrelid = CAST(:t AS regclass)"
                    ),
                    {"t": TABLE},
                ).scalars()
            )
            assert triggers == {"hearing_business_checks_updated_at"}
            privilege = lambda role, p: conn.execute(  # noqa: E731
                sa.text("SELECT has_table_privilege(:r, :t, :p)"), {"r": role, "t": TABLE, "p": p}
            ).scalar()
            assert privilege("aslms_readonly", "SELECT") and not privilege("aslms_readonly", "INSERT")
            assert all(privilege("aslms_app", p) for p in ("SELECT", "INSERT", "UPDATE"))
            assert not privilege("aslms_app", "DELETE")
            assert privilege("aslms_owner", "DELETE")
            comment = conn.execute(sa.text(f"SELECT obj_description('{TABLE}'::regclass)")).scalar()
            assert comment == "class=transaction"
        # refused while a show_business queue row exists
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO fetch_queue (kind, ref, priority) VALUES ('show_business', 'GAHC010000012026|2026-12-01', 52)"
                )
            )
        with pytest.raises(RuntimeError, match="cannot downgrade 0051"):
            command.downgrade(cfg, "0050")
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM fetch_queue WHERE kind = 'show_business'"))
        command.downgrade(cfg, "0050")
        with engine.connect() as conn:
            assert _state(conn) == {"table": False, "enums": 0, "event": 0, "kind": 1}
    finally:
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert _state(conn)["table"] is True
