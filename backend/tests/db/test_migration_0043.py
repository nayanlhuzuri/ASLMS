"""Migration 0043 (design `general-requests`, "Data"): the five tables with their CHECKs, indexes, triggers, grants and
class comments, the four enum types, `ck_alerts_case` widened to the two case-less kinds and the four reference rows;
up, down, up; the downgrade refuses while a general request exists and restores the old check when empty."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

TABLES = (
    "ref_general_request_kind",
    "general_requests",
    "general_request_steps",
    "general_request_head_alerts",
    "general_request_documents",
)
ENUMS = (
    "general_request_status",
    "general_request_level",
    "general_request_step_kind",
    "general_request_outcome",
)


def _state(conn) -> dict:
    q = lambda sql: conn.execute(sa.text(sql)).scalar()  # noqa: E731
    return {
        "tables": sorted(t for t in TABLES if q(f"SELECT to_regclass('public.{t}') IS NOT NULL")),
        "enums": q(f"SELECT count(*) FROM pg_type WHERE typname IN {ENUMS!r}"),
        "case_check": q(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'ck_alerts_case'"
        ),
        "record_type": q("SELECT count(*) FROM ref_record_type WHERE code = 'GRQ'"),
        "alert_kind": q("SELECT count(*) FROM ref_alert_kind WHERE code = 'general_request'"),
        "doc_type": q("SELECT count(*) FROM ref_doc_type WHERE code = 'request_attachment'"),
        "function": q("SELECT count(*) FROM pg_proc WHERE proname = 'aslms_general_request_final_frozen'"),
    }


def test_migration_0043_up_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0042")
        with engine.connect() as conn:
            before = _state(conn)
            assert before["tables"] == [] and before["enums"] == 0 and before["function"] == 0
            assert "general_request" not in before["case_check"]
            assert (before["record_type"], before["alert_kind"], before["doc_type"]) == (0, 0, 0)
        command.upgrade(cfg, "0043")
        with engine.connect() as conn:
            after = _state(conn)
            assert after["tables"] == sorted(TABLES) and after["enums"] == 4 and after["function"] == 1
            assert "'general_request'" in after["case_check"] and "'admin_ticket'" in after["case_check"]
            assert (after["record_type"], after["alert_kind"], after["doc_type"]) == (1, 1, 1)
            kinds = conn.execute(
                sa.text("SELECT code, label FROM ref_general_request_kind ORDER BY sort_order")
            ).all()
            assert [tuple(k) for k in kinds] == [
                ("new_user", "New User"),
                ("access_change", "Change to My Access"),
                ("case_data", "Correct Case Data"),
                ("portal_problem", "Problem With the Portal"),
                ("other", "Other"),
            ]
            names = set(
                conn.execute(
                    sa.text("SELECT conname FROM pg_constraint WHERE conrelid = 'general_requests'::regclass")
                ).scalars()
            )
            assert {
                "ck_general_requests_level_dept",
                "ck_general_requests_outcome",
                "ck_general_requests_resolved_at",
                "ck_general_requests_closed",
                "ck_general_requests_withdrawn",
                "ck_general_requests_case_kind",
                "ck_general_requests_subject",
                "ck_general_requests_description",
                "uq_general_requests_ref_no",
            } <= names
            indexes = set(
                conn.execute(
                    sa.text("SELECT indexname FROM pg_indexes WHERE tablename = 'general_requests'")
                ).scalars()
            )
            assert {
                "ix_general_requests_queue",
                "ix_general_requests_requester",
                "ix_general_requests_resolved",
                "ix_general_requests_head_due",
            } <= indexes
            triggers = set(
                conn.execute(
                    sa.text(
                        "SELECT tgrelid::regclass::text || ':' || tgname FROM pg_trigger "
                        "WHERE NOT tgisinternal AND tgname LIKE 'general_request%'"
                    )
                ).scalars()
            )
            assert triggers == {
                "general_requests:general_requests_final_frozen",
                "general_requests:general_requests_updated_at",
                "general_request_steps:general_request_steps_append_only",
                "general_request_head_alerts:general_request_head_alerts_append_only",
                "general_request_documents:general_request_documents_append_only",
            }
            privilege = lambda role, t, p: conn.execute(  # noqa: E731
                sa.text("SELECT has_table_privilege(:r, :t, :p)"), {"r": role, "t": t, "p": p}
            ).scalar()
            for t in TABLES:
                assert privilege("aslms_readonly", t, "SELECT") and not privilege(
                    "aslms_readonly", t, "INSERT"
                )
                assert privilege("aslms_app", t, "INSERT") and not privilege("aslms_app", t, "DELETE")
                assert privilege("aslms_app", t, "UPDATE") == (
                    t in ("ref_general_request_kind", "general_requests")
                )
                comment = conn.execute(sa.text(f"SELECT obj_description('{t}'::regclass)")).scalar()
                assert comment in ("class=reference", "class=transaction")
        # a request is a record: the downgrade refuses while one exists
        with engine.begin() as conn:
            conn.execute(sa.text("SET session_replication_role = replica"))  # no user rows here
            conn.execute(
                sa.text(
                    "INSERT INTO general_requests (ref_no, kind, subject, description, level, requested_by_user_id, "
                    "last_seq, waiting_since, period_started_at) VALUES ('ASLMS/GOA/GRQ/2026/000001', 'other', "
                    "'A subject', 'A description of it', 'state', gen_random_uuid(), 1, now(), now())"
                )
            )
        with pytest.raises(RuntimeError, match="general request"):
            command.downgrade(cfg, "0042")
        with engine.begin() as conn:
            conn.execute(sa.text("SET session_replication_role = replica"))
            conn.execute(sa.text("DELETE FROM general_requests"))
        command.downgrade(cfg, "0042")
        with engine.connect() as conn:
            down = _state(conn)
            assert down["tables"] == [] and down["enums"] == 0 and down["function"] == 0
            assert down["case_check"] == before["case_check"]
            assert (down["record_type"], down["alert_kind"], down["doc_type"]) == (0, 0, 0)
    finally:
        command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert _state(conn)["tables"] == sorted(TABLES)
