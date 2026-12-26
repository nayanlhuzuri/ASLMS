"""Migrations 0049 and 0050 (design `storage-tidy-up`, "Data"; 0050 renames the two CHECKs, Deviations): the snapshot columns and CHECKs, the frozen answer table, the two
dropped indexes and the column comments; up, tidy, down restores every emptied value, up again and a second tidy
changes the same rows. Runs on this run's test database, never `aslms`."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from aslms.services import storage_tidy
from tests.db.conftest import alembic_config, head_revision, wipe_if_migrated
from tests.db.test_storage_tidy import _legacy_world

pytestmark = pytest.mark.migration_cycle

INDEXES = ("ix_case_snapshots_case_id", "ix_case_parties_name_normalised")


def _schema(conn) -> dict:
    q = lambda sql: conn.execute(sa.text(sql)).scalar()  # noqa: E731
    return {
        "columns": sorted(
            conn.execute(
                sa.text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'case_snapshots' "
                    "AND column_name IN ('response_id', 'payload_key')"
                )
            ).scalars()
        ),
        "payload_nullable": q(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_name = 'case_snapshots' AND column_name = 'payload'"
        ),
        "checks": sorted(
            conn.execute(
                sa.text(
                    "SELECT conname FROM pg_constraint WHERE conrelid = 'case_snapshots'::regclass AND contype = 'c'"
                )
            ).scalars()
        ),
        "fk": q(
            "SELECT count(*) FROM pg_constraint WHERE conname = 'fk_case_snapshots_response_id_napix_responses'"
        ),
        "trigger": q("SELECT count(*) FROM pg_trigger WHERE tgname = 'napix_responses_frozen'"),
        "indexes": sorted(
            conn.execute(
                sa.text("SELECT indexname FROM pg_indexes WHERE indexname = ANY(:i)"), {"i": list(INDEXES)}
            )
            .scalars()
            .all()
        ),
        "unique": q(
            "SELECT count(*) FROM pg_indexes WHERE indexname = 'uq_case_snapshots_case_id_payload_sha256'"
        ),
        "raw_comment": q(
            "SELECT col_description('cases'::regclass, "
            "(SELECT attnum FROM pg_attribute WHERE attrelid = 'cases'::regclass AND attname = 'raw'))"
        ),
        # no compression change (owner, 25 Oct 2026)
        "full_text_compression": q(
            "SELECT attcompression FROM pg_attribute WHERE attrelid = 'document_text'::regclass "
            "AND attname = 'full_text'"
        ),
    }


UP = {
    "columns": ["payload_key", "response_id"],
    "payload_nullable": "YES",
    "checks": ["ck_case_snapshots_payload_home", "ck_case_snapshots_payload_key"],
    "fk": 1,
    "trigger": 1,
    "indexes": [],
    "unique": 1,
    "full_text_compression": "",
}
DOWN = {
    "columns": [],
    "payload_nullable": "NO",
    "checks": [],
    "fk": 0,
    "trigger": 0,
    "indexes": sorted(INDEXES),
    "unique": 1,
    "raw_comment": None,
    "full_text_compression": "",
}


def test_0049_schema(engine):
    with engine.connect() as conn:
        state = _schema(conn)
    assert state.pop("raw_comment").startswith("Not written since migration 0049")
    assert state == UP


def _values(conn) -> dict:
    snaps = {
        str(r[0]): r[1]
        for r in conn.execute(
            sa.text(
                "SELECT s.id, COALESCE(s.payload, CASE WHEN s.payload_key IS NULL THEN r.payload "
                "ELSE r.payload -> s.payload_key END) FROM case_snapshots s "
                "LEFT JOIN napix_responses r ON r.id = s.response_id"
            )
        )
    }
    cases = {str(r[0]): r[1] for r in conn.execute(sa.text("SELECT id, raw FROM cases"))}
    orders = {str(r[0]): r[1] for r in conn.execute(sa.text("SELECT id, raw FROM orders"))}
    return {"snapshots": snaps, "cases": cases, "orders": orders}


def test_0049_up_down_up_restores_every_value(db_url, engine, clean_db):
    cfg = alembic_config(db_url)
    try:
        _legacy_world(clean_db)
        with engine.connect() as conn:
            original = _values(conn)
        assert all(v is not None for v in original["cases"].values())
        first = storage_tidy.apply(clean_db)
        assert first["changed"] > 0
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT count(*) FROM cases WHERE raw IS NOT NULL")).scalar() == 0
            assert _values(conn)["snapshots"] == original["snapshots"]
        command.downgrade(cfg, "0048")
        with engine.connect() as conn:
            assert _schema(conn) == DOWN
            restored = _values_0048(conn)
        assert restored == original
        command.upgrade(cfg, "0049")
        with engine.connect() as conn:
            # 0049 alone: the convention prefixed the names it passed; 0050 renames them (design Deviations)
            assert _schema(conn)["checks"] == [
                "ck_case_snapshots_ck_case_snapshots_payload_home",
                "ck_case_snapshots_ck_case_snapshots_payload_key",
            ]
        command.upgrade(cfg, "0050")
        with engine.connect() as conn:
            state = _schema(conn)
            state.pop("raw_comment")
            assert state == UP
        second = storage_tidy.apply(clean_db)
        assert {k: v["changed"] for k, v in second["steps"].items()} == {
            k: v["changed"] for k, v in first["steps"].items()
        }
    finally:
        command.upgrade(cfg, "head")
        wipe_if_migrated(db_url)
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()


def _values_0048(conn) -> dict:
    """The same values at 0048, where every snapshot holds its payload again."""
    snaps = {str(r[0]): r[1] for r in conn.execute(sa.text("SELECT id, payload FROM case_snapshots"))}
    cases = {str(r[0]): r[1] for r in conn.execute(sa.text("SELECT id, raw FROM cases"))}
    orders = {str(r[0]): r[1] for r in conn.execute(sa.text("SELECT id, raw FROM orders"))}
    return {"snapshots": snaps, "cases": cases, "orders": orders}
