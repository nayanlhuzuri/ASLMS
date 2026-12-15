"""Migration 0048 (design `precedent-notes`, "Data"): `precedent_notes`, `precedent_note_versions` and
`precedent_note_entries` with their two enum types, indexes, the touch, freeze and append-only triggers,
`set_updated_at`, grants (no DELETE for `aslms_app` on any of the three) and class comments; up, down, up."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

TABLES = ("precedent_notes", "precedent_note_versions", "precedent_note_entries")
ENUMS = ("precedent_version_state", "precedent_entry_state")
FUNCTIONS = ("aslms_precedent_note_touch", "aslms_precedent_version_freeze")


def _state(conn) -> dict:
    q = lambda sql: conn.execute(sa.text(sql)).scalar()  # noqa: E731
    return {
        "tables": sorted(t for t in TABLES if q(f"SELECT to_regclass('public.{t}') IS NOT NULL")),
        "enums": q(f"SELECT count(*) FROM pg_type WHERE typname IN {ENUMS!r}"),
        "functions": q(f"SELECT count(*) FROM pg_proc WHERE proname IN {FUNCTIONS!r}"),
        # the reused types stay
        "reused": q("SELECT count(*) FROM pg_type WHERE typname IN ('order_kind', 'order_outcome')"),
    }


def test_migration_0048_up_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0047")
        with engine.connect() as conn:
            assert _state(conn) == {"tables": [], "enums": 0, "functions": 0, "reused": 2}
        command.upgrade(cfg, "0048")
        with engine.connect() as conn:
            assert _state(conn) == {"tables": sorted(TABLES), "enums": 2, "functions": 2, "reused": 2}
            indexes = set(
                conn.execute(
                    sa.text("SELECT indexname FROM pg_indexes WHERE tablename = ANY(:t)"), {"t": list(TABLES)}
                ).scalars()
            )
            assert {
                "ix_precedent_notes_user_activity",
                "ix_precedent_note_versions_queue",
                "ix_precedent_note_versions_active",
                "ix_precedent_note_versions_created",
                "uq_precedent_note_versions_note_version",
                "uq_precedent_note_entries_version_seq",
                "ix_precedent_note_entries_order_id",
                "ix_precedent_note_entries_case_id",
                "ix_precedent_note_entries_reading_id",
                "ix_precedent_note_entries_document_id",
            } <= indexes
            triggers = set(
                conn.execute(
                    sa.text(
                        "SELECT tgrelid::regclass::text || ':' || tgname FROM pg_trigger "
                        "WHERE NOT tgisinternal AND tgrelid::regclass::text = ANY(:t)"
                    ),
                    {"t": list(TABLES)},
                ).scalars()
            )
            assert triggers == {
                "precedent_notes:precedent_notes_touch",
                "precedent_notes:precedent_notes_updated_at",
                "precedent_note_versions:precedent_note_versions_freeze",
                "precedent_note_versions:precedent_note_versions_updated_at",
                "precedent_note_entries:precedent_note_entries_append_only",
            }
            privilege = lambda role, t, p: conn.execute(  # noqa: E731
                sa.text("SELECT has_table_privilege(:r, :t, :p)"), {"r": role, "t": t, "p": p}
            ).scalar()
            for t in TABLES:
                assert privilege("aslms_readonly", t, "SELECT") and not privilege(
                    "aslms_readonly", t, "INSERT"
                )
                assert privilege("aslms_app", t, "SELECT") and privilege("aslms_app", t, "INSERT")
                assert not privilege("aslms_app", t, "DELETE")
                assert privilege("aslms_owner", t, "DELETE")
                comment = conn.execute(sa.text(f"SELECT obj_description('{t}'::regclass)")).scalar()
                assert comment == "class=transaction"
            assert privilege("aslms_app", "precedent_notes", "UPDATE")
            assert privilege("aslms_app", "precedent_note_versions", "UPDATE")
            assert not privilege("aslms_app", "precedent_note_entries", "UPDATE")
        command.downgrade(cfg, "0047")
        with engine.connect() as conn:
            assert _state(conn) == {"tables": [], "enums": 0, "functions": 0, "reused": 2}
    finally:
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert _state(conn)["tables"] == sorted(TABLES)
