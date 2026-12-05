"""Migration 0044 (design `similar-and-summaries`, "Data"): `research_case_vectors`, `ai_requests` and `case_summaries`
with their five enum types, indexes, the guard and supersede-once triggers, `set_updated_at`, grants and class
comments; up, down, up; the downgrade refuses while a summary exists and passes when the table is empty."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

TABLES = ("research_case_vectors", "ai_requests", "case_summaries")
ENUMS = ("summary_subject", "summary_outcome", "summary_trigger", "ai_request_kind", "ai_request_state")
FUNCTIONS = ("aslms_case_vector_guard", "aslms_summary_supersede_once")


def _state(conn) -> dict:
    q = lambda sql: conn.execute(sa.text(sql)).scalar()  # noqa: E731
    return {
        "tables": sorted(t for t in TABLES if q(f"SELECT to_regclass('public.{t}') IS NOT NULL")),
        "enums": q(f"SELECT count(*) FROM pg_type WHERE typname IN {ENUMS!r}"),
        "functions": q(f"SELECT count(*) FROM pg_proc WHERE proname IN {FUNCTIONS!r}"),
    }


def _summary_row(conn) -> None:
    """One summary row with no real case behind it (foreign keys off for this session only)."""
    conn.execute(sa.text("SET session_replication_role = replica"))
    conn.execute(
        sa.text(
            "INSERT INTO case_summaries (id, subject, case_id, version, outcome, sections, text, citations, sources, "
            "orders_sha256, details_sha256, sources_sha256, model, prompt_version, checks_version, checks, "
            "model_info, trigger) VALUES (gen_random_uuid(), 'case', gen_random_uuid(), 1, 'written', '[]', "
            "'A sentence [S1].', '[]', '{}', repeat('a', 64), repeat('b', 64), repeat('c', 64), 'qwen3.5:4b', 1, 1, "
            "'{}', '{}', 'claimed')"
        )
    )


def test_migration_0044_up_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0043")
        with engine.connect() as conn:
            assert _state(conn) == {"tables": [], "enums": 0, "functions": 0}
        command.upgrade(cfg, "0044")
        with engine.connect() as conn:
            assert _state(conn) == {"tables": sorted(TABLES), "enums": 5, "functions": 2}
            indexes = set(
                conn.execute(
                    sa.text("SELECT indexname FROM pg_indexes WHERE tablename = ANY(:t)"), {"t": list(TABLES)}
                ).scalars()
            )
            assert {
                "ix_case_summaries_case_id",
                "ix_case_summaries_created_at",
                "ix_case_summaries_current",
                "ix_case_summaries_order_id",
                "ix_case_summaries_request_id",
                "ix_ai_requests_case_id",
            } <= indexes
            hnsw = conn.execute(
                sa.text(
                    "SELECT count(*) FROM pg_indexes WHERE tablename = 'research_case_vectors' "
                    "AND indexdef ILIKE '%USING hnsw%' AND indexdef ILIKE '%retired_at IS NULL%'"
                )
            ).scalar()
            assert hnsw == 1
            triggers = set(
                conn.execute(
                    sa.text(
                        "SELECT tgrelid::regclass::text || ':' || tgname FROM pg_trigger "
                        "WHERE NOT tgisinternal AND tgrelid::regclass::text = ANY(:t)"
                    ),
                    {"t": list(TABLES)},
                ).scalars()
            )
            assert {
                "case_summaries:case_summaries_supersede_once",
                "research_case_vectors:research_case_vectors_guard",
                "case_summaries:case_summaries_updated_at",
                "ai_requests:ai_requests_updated_at",
            } <= triggers
            privilege = lambda role, t, p: conn.execute(  # noqa: E731
                sa.text("SELECT has_table_privilege(:r, :t, :p)"), {"r": role, "t": t, "p": p}
            ).scalar()
            for t in TABLES:
                assert privilege("aslms_readonly", t, "SELECT") and not privilege(
                    "aslms_readonly", t, "INSERT"
                )
                assert privilege("aslms_app", t, "INSERT") and privilege("aslms_app", t, "UPDATE")
                assert not privilege("aslms_app", t, "DELETE")
                comment = conn.execute(sa.text(f"SELECT obj_description('{t}'::regclass)")).scalar()
                assert comment and comment.startswith("class=")
        # a summary is an AI output that is never deleted: the downgrade refuses while one exists
        with engine.begin() as conn:
            _summary_row(conn)
        with pytest.raises(Exception, match="never deleted"):
            command.downgrade(cfg, "0043")
        with engine.begin() as conn:
            conn.execute(sa.text("SET session_replication_role = replica"))
            conn.execute(sa.text("DELETE FROM case_summaries"))
        command.downgrade(cfg, "0043")
        with engine.connect() as conn:
            assert _state(conn) == {"tables": [], "enums": 0, "functions": 0}
    finally:
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert _state(conn)["tables"] == sorted(TABLES)
