"""Migration 0046 (design `manual-case-entry`, round 3, "Migration 0046 manual_case_entry", `test_migration_0046`):
the five tables with their enum types, checks, triggers, grants and class comments, the `orders` and Insights
columns, the reference rows and enum values; up, down, up; the downgrade refuses while an entry, a chain link, a lookup
or an uploaded order exists; the chain link is ended once and only by its ending columns; the seed and the migration
agree on the reference rows."""

from __future__ import annotations

import importlib.util
import re

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.orm import sessionmaker

from aslms.services.seed import seed_all
from tests.db.conftest import BACKEND, alembic_config, head_revision, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

TABLES = (
    "case_entry_lookups",
    "case_chain_links",
    "case_entries",
    "case_entry_matches",
    "case_entry_versions",
)


def _q(conn, sql: str, **kw):
    return conn.execute(sa.text(sql), kw).scalar()


def _columns(conn, table: str) -> set[str]:
    return set(
        conn.execute(
            sa.text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table}
        ).scalars()
    )


def _ghc(conn) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO courts (est_code, name, court_level, ref_code, napix_family) "
            "VALUES ('GAHC01', 'Gauhati High Court', 'hc', 'GHC', 'hc')"
        )
    )


def test_migration_0046_up_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0045")
        with engine.connect() as conn:
            for t in TABLES:
                assert _q(conn, f"SELECT to_regclass('public.{t}') IS NULL"), t
            assert "source" not in _columns(conn, "orders")
            assert "entry_group_id" not in _columns(conn, "insight_case_facts")
        command.upgrade(cfg, "0046")
        with engine.connect() as conn:
            for t in TABLES:
                assert _q(conn, f"SELECT obj_description('public.{t}'::regclass)") == "class=transaction", t
            assert {"source", "uploaded_office_id"} <= _columns(conn, "orders")
            assert (
                _q(
                    conn,
                    "SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'orders' AND column_name = 'order_no'",
                )
                == "YES"
            )
            assert {"entry_group_id", "entry_group_kind"} <= _columns(conn, "insight_case_facts")
            types = set(
                conn.execute(
                    sa.text(
                        "SELECT typname FROM pg_type WHERE typname IN ('case_entry_origin', 'case_entry_state', "
                        "'case_entry_lookup_outcome', 'case_entry_lookup_result', 'our_side', "
                        "'case_entry_version_kind', 'entry_match_source', 'entry_match_status', 'chain_relation', "
                        "'chain_link_source', 'order_source')"
                    )
                ).scalars()
            )
            assert len(types) == 11
            assert "manual" in set(
                conn.execute(sa.text("SELECT unnest(enum_range(NULL::hearing_source))::text")).scalars()
            )
            assert "entry_recheck" in set(
                conn.execute(sa.text("SELECT unnest(enum_range(NULL::fetch_kind))::text")).scalars()
            )
            for code in ("case_entered", "chain_linked", "hearing_recorded"):
                assert _q(conn, "SELECT count(*) FROM ref_event_type WHERE code = :c", c=code) == 1
            assert (
                _q(
                    conn,
                    "SELECT count(*) FROM ref_alert_kind WHERE code IN ('entry_match', 'hearing_update_due')",
                )
                == 2
            )
            assert _q(conn, "SELECT count(*) FROM ref_doc_type WHERE code = 'uploaded_order'") == 1
            assert _q(conn, "SELECT count(*) FROM ref_general_request_kind WHERE code = 'case_type'") == 1
            checks = set(
                conn.execute(
                    sa.text("SELECT conname FROM pg_constraint WHERE contype = 'c' AND conname LIKE 'ck_%'")
                ).scalars()
            )
            assert {
                "ck_case_chain_links_not_self",
                "ck_case_chain_links_ended",
                "ck_orders_source",
                "ck_insight_case_facts_entry_group_kind",
            } <= checks
            for t in ("case_entry_lookups", "case_chain_links", "case_entries", "case_entry_matches"):
                assert (
                    _q(conn, "SELECT count(*) FROM pg_trigger WHERE tgname = :n", n=f"{t}_updated_at") == 1
                ), t
            assert (
                _q(conn, "SELECT count(*) FROM pg_trigger WHERE tgname = 'case_entry_versions_append_only'")
                == 1
            )
            assert _q(conn, "SELECT count(*) FROM pg_trigger WHERE tgname = 'case_chain_links_end_once'") == 1

            def priv(role, table, p):
                return _q(conn, "SELECT has_table_privilege(:r, :t, :p)", r=role, t=table, p=p)

            for t in TABLES:
                assert priv("aslms_readonly", t, "SELECT") and not priv("aslms_readonly", t, "INSERT"), t
                assert priv("aslms_app", t, "INSERT") and not priv("aslms_app", t, "DELETE"), t
            assert priv("aslms_app", "case_entries", "UPDATE")
            assert not priv("aslms_app", "case_entry_versions", "UPDATE")

        # an upload order needs its document and office; a court order keeps its number
        with engine.connect() as conn:
            _ghc(conn)
            conn.execute(
                sa.text(
                    "INSERT INTO cases (court_id, ref_no, first_seen_source) "
                    "SELECT id, 'ASLMS/GHC/CASE/2026/000001', 'manual' FROM courts"
                )
            )
            with pytest.raises(sa.exc.IntegrityError, match="ck_orders_source"):
                conn.execute(
                    sa.text(
                        "INSERT INTO orders (case_id, order_no, order_date, source, kind) "
                        "SELECT id, NULL, current_date, 'napix', 'interim' FROM cases"
                    )
                )
            conn.rollback()

        # the chain link: ended once, only by its ending columns
        with engine.begin() as conn:
            # the fixture rows only (the reference tables are empty after the wipe): no foreign-key checks
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            _ghc(conn)
            conn.execute(
                sa.text(
                    "INSERT INTO cases (court_id, ref_no, first_seen_source) "
                    "SELECT id, 'ASLMS/GHC/CASE/2026/00000' || n, 'manual' FROM courts, generate_series(1, 2) n"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO offices (code, name, kind, path) VALUES ('GOA', 'Government of Assam', 'state', 'GOA')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO users (email, password_hash, full_name) VALUES ('a@example.org', 'x', 'A')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO user_memberships (user_id, office_id, role, is_primary) "
                    "SELECT u.id, o.id, 'dept_officer', true FROM users u, offices o"
                )
            )
        with engine.connect() as conn:
            ids = conn.execute(sa.text("SELECT id FROM cases ORDER BY ref_no")).scalars().all()
            membership = _q(conn, "SELECT id FROM user_memberships")
            link = _q(
                conn,
                "INSERT INTO case_chain_links (lower_case_id, higher_case_id, relation, source, acting_membership_id) "
                "VALUES (:a, :b, 'appeal', 'officer', :m) RETURNING id",
                a=ids[0],
                b=ids[1],
                m=membership,
            )
            with pytest.raises(sa.exc.DBAPIError):
                conn.execute(sa.text("UPDATE case_chain_links SET note = 'x' WHERE id = :i"), {"i": link})
            conn.rollback()
        with engine.begin() as conn:
            link = _q(
                conn,
                "INSERT INTO case_chain_links (lower_case_id, higher_case_id, relation, source, acting_membership_id) "
                "VALUES (:a, :b, 'appeal', 'officer', :m) RETURNING id",
                a=ids[0],
                b=ids[1],
                m=membership,
            )
            conn.execute(
                sa.text("UPDATE case_chain_links SET ended_at = now(), end_reason = 'mistake' WHERE id = :i"),
                {"i": link},
            )
        with engine.connect() as conn:
            with pytest.raises(sa.exc.DBAPIError):
                conn.execute(
                    sa.text(
                        "UPDATE case_chain_links SET ended_at = now(), end_reason = 'again' WHERE id = :i"
                    ),
                    {"i": link},
                )
            conn.rollback()
        with pytest.raises(Exception, match="cannot downgrade 0046"):
            command.downgrade(cfg, "0045")
        with engine.begin() as conn:
            conn.execute(sa.text("SET session_replication_role = replica"))
            conn.execute(sa.text("DELETE FROM case_chain_links"))
            conn.execute(sa.text("SET session_replication_role = DEFAULT"))
            conn.execute(
                sa.text(
                    "INSERT INTO case_entry_lookups (court_id, request, outcome, expires_at) "
                    "SELECT id, '{}', 'not_covered', now() FROM courts"
                )
            )
        with pytest.raises(Exception, match="case entry lookup"):
            command.downgrade(cfg, "0045")
        wipe_if_migrated(db_url)
        command.downgrade(cfg, "0045")
        with engine.connect() as conn:
            for t in TABLES:
                assert _q(conn, f"SELECT to_regclass('public.{t}') IS NULL"), t
            assert (
                _q(conn, "SELECT count(*) FROM pg_type WHERE typname IN ('order_source', 'chain_relation')")
                == 0
            )
            assert (
                _q(
                    conn,
                    "SELECT is_nullable FROM information_schema.columns "
                    "WHERE table_name = 'orders' AND column_name = 'order_no'",
                )
                == "NO"
            )
    finally:
        wipe_if_migrated(db_url)
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert _q(conn, "SELECT to_regclass('public.case_entries') IS NOT NULL")


def test_migration_0046_downgrade_refuses_an_entry_and_an_uploaded_order(db_url, engine):
    """Design "Downgrade of 0046": refused while a `case_entries` row or an uploaded `orders` row exists, each named
    with its count; once they are gone the downgrade runs."""
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        with engine.begin() as conn:
            # fixture rows only: no foreign-key checks (the parents are not what this test is about)
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(
                sa.text(
                    "INSERT INTO case_entries (case_id, court_id, department_id, membership_id, origin, "
                    "lookup_outcome, state, current_version) VALUES (gen_random_uuid(), gen_random_uuid(), "
                    "gen_random_uuid(), gen_random_uuid(), 'form', 'not_covered', 'manual', 1)"
                )
            )
        with pytest.raises(Exception, match=re.escape("1 case entr(ies)")):
            command.downgrade(cfg, "0045")
        with engine.begin() as conn:
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(
                sa.text(
                    "INSERT INTO orders (case_id, order_no, order_date, source, kind, uploaded_office_id, "
                    "document_id) VALUES (gen_random_uuid(), NULL, current_date, 'upload', 'interim', "
                    "gen_random_uuid(), gen_random_uuid())"
                )
            )
        with pytest.raises(Exception, match="cannot downgrade 0046") as exc:
            command.downgrade(cfg, "0045")
        assert "1 case entr(ies)" in str(exc.value) and "1 uploaded court order(s)" in str(exc.value)
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM case_entries"))
        with pytest.raises(Exception, match=re.escape("1 uploaded court order(s)")) as exc:
            command.downgrade(cfg, "0045")
        assert "case entr" not in str(exc.value)
        with engine.connect() as conn:
            assert (
                conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
            )
        with engine.begin() as conn:
            conn.execute(sa.text("SET LOCAL session_replication_role = replica"))
            conn.execute(sa.text("DELETE FROM orders"))
        command.downgrade(cfg, "0045")
        with engine.connect() as conn:
            assert _q(conn, "SELECT to_regclass('public.case_entries') IS NULL")
    finally:
        wipe_if_migrated(db_url)
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()


def _reference_rows(engine) -> dict[str, list[tuple]]:
    """The 0046 reference rows, in the columns the migration writes."""
    m = _migration()
    queries = {
        "ref_event_type": (
            "SELECT code, label, timeline_label, is_tracking_card, sort_order, is_active FROM ref_event_type "
            "WHERE code = ANY(:c) ORDER BY code",
            [code for code, *_ in m.EVENT_TYPES],
        ),
        "ref_alert_kind": (
            "SELECT code, label, default_severity::text, sort_order, is_active FROM ref_alert_kind "
            "WHERE code = ANY(:c) ORDER BY code",
            [code for code, *_ in m.ALERT_KINDS],
        ),
        "ref_doc_type": (
            "SELECT code, label, doc_group::text, sort_order, is_active FROM ref_doc_type WHERE code = ANY(:c)",
            [m.DOC_TYPE[0]],
        ),
        "ref_general_request_kind": (
            "SELECT code, label, description, sort_order, is_active FROM ref_general_request_kind "
            "WHERE code = ANY(:c)",
            [m.REQUEST_KIND[0]],
        ),
    }
    with engine.connect() as conn:
        return {
            table: [tuple(r) for r in conn.execute(sa.text(sql), {"c": codes}).all()]
            for table, (sql, codes) in queries.items()
        }


def _migration():
    path = BACKEND / "migrations" / "versions" / "0046_manual_case_entry.py"
    spec = importlib.util.spec_from_file_location("m0046_db", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _seed(engine) -> None:
    with sessionmaker(bind=engine)() as s:
        seed_all(s)
        s.commit()


def test_seed_and_migration_agree_on_reference_rows(db_url, engine):
    """The migration alone, the migration then the seed, and the seed alone on a wiped database give the same
    reference rows (event types, alert kinds, the uploaded-order document type, the case-type request kind)."""
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0045")
        command.upgrade(cfg, "0046")
        migrated = _reference_rows(engine)
        assert [len(v) for v in migrated.values()] == [7, 2, 1, 1]
        command.upgrade(cfg, "head")
        _seed(engine)
        assert _reference_rows(engine) == migrated  # the seed keeps the migration's rows as they are
    finally:
        wipe_if_migrated(db_url)
        command.upgrade(cfg, "head")
    _seed(engine)
    assert _reference_rows(engine) == migrated
    m = _migration()
    assert migrated["ref_event_type"] == sorted(
        (code, label, label, card, order, True) for code, label, order, card in m.EVENT_TYPES
    )
    assert migrated["ref_alert_kind"] == sorted(
        (code, label, "high", order, True) for code, label, order in m.ALERT_KINDS
    )
    with engine.connect() as conn:
        assert _q(conn, "SELECT count(*) FROM ref_permission WHERE code = 'cases.enter'") == 1  # seed only
    wipe_if_migrated(db_url)
