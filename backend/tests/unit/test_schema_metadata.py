"""The models obey DB_STANDARD v1.2 without a database: UUID v7 keys, RESTRICT by default, class comments,
updated_at on mutable tables, ref_* code sets, no deletion paths into legal records."""

from __future__ import annotations

import sqlalchemy as sa

import aslms.domain  # noqa: F401
from aslms.db.base import APPEND_ONLY_TABLES, CASCADE_TABLES, MUTABLE_TABLES, Base
from aslms.domain.reference import REF_TABLES

TABLES = Base.metadata.tables


def test_every_table_declares_its_class():
    for name, table in TABLES.items():
        assert table.comment and table.comment.startswith("class="), name
        assert table.comment.split("=")[1] in {"reference", "master", "transaction", "derived"}, name


def test_uuid_v7_primary_keys():
    for name, table in TABLES.items():
        if name == "ref_sequences" or name.startswith("ref_"):
            continue
        pk = list(table.primary_key.columns)
        assert len(pk) == 1, name
        col = pk[0]
        assert isinstance(col.type, sa.UUID | sa.dialects.postgresql.UUID), name
        if col.name == "id":
            assert str(col.server_default.arg) == "uuid_generate_v7()", name


def test_cascade_only_where_the_standard_allows():
    for name, table in TABLES.items():
        for fk in table.foreign_key_constraints:
            if fk.ondelete and fk.ondelete.upper() == "CASCADE":
                assert name in CASCADE_TABLES, f"{name}.{list(fk.columns)[0].name} cascades"
            elif fk.ondelete and fk.ondelete.upper() == "SET NULL":
                assert fk.referred_table.name == "users", f"{name}: SET NULL only for user links"
            else:
                assert (fk.ondelete or "RESTRICT").upper() == "RESTRICT", name


def test_cases_is_never_a_cascade_parent():
    for name, table in TABLES.items():
        for fk in table.foreign_key_constraints:
            if fk.referred_table.name == "cases":
                assert (fk.ondelete or "RESTRICT").upper() in {"RESTRICT", "CASCADE"} and (
                    (fk.ondelete or "RESTRICT").upper() == "RESTRICT" or name == "case_office_scores"
                ), name


def test_mutable_tables_have_updated_at_and_append_only_do_not():
    for name in MUTABLE_TABLES:
        assert "updated_at" in TABLES[name].c, name
    for name in APPEND_ONLY_TABLES:
        assert "updated_at" not in TABLES[name].c, name
        assert name in TABLES


def test_ref_tables_match_the_enums():
    # ref_request_kind dropped by custody-workflow (0009); ref_general_request_kind added by general-requests (0043);
    # ref_second_factor added by totp-authenticator (0053)
    assert len(REF_TABLES) == 12
    assert "ref_request_kind" not in TABLES and "requests" not in TABLES
    for table, (model, enum_cls) in REF_TABLES.items():
        assert model.__tablename__ == table
        assert TABLES[table].comment == "class=reference"
        assert len(enum_cls) > 0
    # every ref_code column points at a ref_* table with a 40-char code
    for name, table in TABLES.items():
        for fk in table.foreign_key_constraints:
            if name != "ref_sequences" and fk.referred_table.name.startswith("ref_"):
                col = list(fk.columns)[0]
                assert isinstance(col.type, sa.Enum) and not col.type.native_enum and col.type.length == 40, (
                    f"{name}.{col.name}"
                )


def test_ref_no_columns_are_unique():
    for name, table in TABLES.items():
        if "ref_no" in table.c:
            assert table.c.ref_no.unique or any(
                set(c.columns.keys()) == {"ref_no"}
                for c in table.constraints
                if isinstance(c, sa.UniqueConstraint)
            ), name


def test_napix_verbatim_stores_exist():
    assert {"napix_responses", "case_snapshots", "documents", "napix_call_log", "fetch_queue"} <= set(TABLES)
    assert TABLES["napix_responses"].c.payload.type.__class__.__name__ == "JSONB"


def test_alert_tables_carry_the_design_columns_and_checks():
    """Design alerts-notifications, "Data": the columns migration 0007 adds and the three CHECKs."""
    alerts = TABLES["alerts"]
    assert {"office_id", "data", "closed_at", "closed_by_user_id"} <= set(alerts.c.keys())
    assert alerts.c.office_id.foreign_keys and not alerts.c.office_id.nullable
    checks = {c.name for c in alerts.constraints if isinstance(c, sa.CheckConstraint)}
    assert {"ck_alerts_closed", "ck_alerts_acknowledged"} <= checks
    assert {i.name for i in alerts.indexes} >= {
        "ix_alerts_case_status",
        "ix_alerts_open_kind",
        "ix_alerts_office_id",
    }
    notifications = TABLES["notifications"]
    assert {"severity", "attempts", "next_attempt_at"} <= set(notifications.c.keys())
    assert {c.name for c in notifications.constraints if isinstance(c, sa.CheckConstraint)} >= {
        "ck_notifications_read"
    }
    assert {i.name for i in notifications.indexes} >= {
        "ix_notifications_user_inbox",
        "ix_notifications_outbox",
    }
    digests = TABLES["digests"]
    assert {"status", "item_count", "attempts", "next_attempt_at", "error", "body", "alert_ids"} <= set(
        digests.c.keys()
    )


def test_case_closures_table_class_and_keys():
    """Design close-case, "Data": a transaction table with `updated_at` (mutable, not append-only, not cascading),
    RESTRICT foreign keys except the snapshot user keys (SET NULL), the CHECKs and the two indexes."""
    t = TABLES["case_closures"]
    assert t.comment == "class=transaction"
    assert "case_closures" in MUTABLE_TABLES
    assert "case_closures" not in APPEND_ONLY_TABLES and "case_closures" not in CASCADE_TABLES
    for fk in t.foreign_key_constraints:
        col = list(fk.columns)[0].name
        if col in {"actor_user_id", "reopened_by_user_id"}:
            assert fk.ondelete == "SET NULL" and fk.referred_table.name == "users", col
        else:
            assert (fk.ondelete or "RESTRICT").upper() == "RESTRICT", col
    checks = {c.name for c in t.constraints if isinstance(c, sa.CheckConstraint)}
    assert {
        "ck_case_closures_closed_as",
        "ck_case_closures_reopen_kind",
        "ck_case_closures_reopened",
        "ck_case_closures_reopen_manual",
    } <= checks
    assert {"ix_case_closures_open", "ix_case_closures_case_closed"} <= {i.name for i in t.indexes}
    assert t.c.note_id.unique and t.c.close_leg_id.unique and not t.c.note_id.nullable


def test_order_sections_table_class_and_keys():
    """Design order-sections, "Data": a derived table with `updated_at` (mutable for the replacement only, not
    append-only, not cascading), RESTRICT foreign keys with the deferred self-reference, the CHECKs and the indexes."""
    t = TABLES["order_sections"]
    assert t.comment == "class=derived"
    assert "order_sections" in MUTABLE_TABLES
    assert "order_sections" not in APPEND_ONLY_TABLES and "order_sections" not in CASCADE_TABLES
    for fk in t.foreign_key_constraints:
        col = list(fk.columns)[0].name
        assert (fk.ondelete or "RESTRICT").upper() == "RESTRICT", col
        if col == "replaced_by_id":
            assert fk.deferrable and fk.initially == "DEFERRED"
    checks = {c.name for c in t.constraints if isinstance(c, sa.CheckConstraint)}
    assert {
        "ck_order_sections_replaced",
        "ck_order_sections_successor",
        "ck_order_sections_whole",
        "ck_order_sections_registrar",
        "ck_order_sections_outcome",
    } <= checks
    assert {
        "ix_order_sections_current",
        "ix_order_sections_order_created",
        "ix_order_sections_document_id",
        "ix_order_sections_replaced_by_id",
        "ix_order_sections_body_sha256",
    } <= {i.name for i in t.indexes}
