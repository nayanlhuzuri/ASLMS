"""0049 storage tidy-up: one verbatim copy per NAPIX answer, two unused indexes dropped, a frozen answer table

Design `storage-tidy-up` ("Data"; docs/schema/schema.md, the `case_snapshots` row and the as-built note). The design
expected 0028; 0028 to 0048 went to other rows, so it is 0049 (Deviations). Hand-written, schema only (the existing rows
are moved by the batched command `aslms ops storage-tidy`, decision 6):
1. `case_snapshots` gains `response_id` (→ `napix_responses` RESTRICT, no index: answers are never deleted and reads go
   from snapshot to answer by primary key) and `payload_key` (the block's key inside a Current Status answer);
   `payload` becomes nullable; CHECKs `ck_case_snapshots_payload_home` and `ck_case_snapshots_payload_key` (valid at
   once: every row has a payload).
2. `ix_case_snapshots_case_id` and `ix_case_parties_name_normalised` are dropped (never scanned; the unique
   (case_id, payload_sha256) index serves every lookup by case_id, and the only query on the name is a leading-wildcard
   LIKE). Every unique and primary key stays.
3. No compression or toast change (owner, 25 Oct 2026).
4. Trigger `napix_responses_frozen`: `aslms_forbid_change()` before an UPDATE of api, params_sha256, params,
   payload_sha256, payload or fetched_at; the recorder's `ON CONFLICT … DO UPDATE SET last_seen_at` still works.
5. Column comments on `cases.raw`, `orders.raw` (no longer written) and `case_snapshots.payload`.
No new grant (`aslms_app` already has UPDATE on the three tables and no DELETE on `napix_responses`), no `ref_*` code.

The downgrade restores data first: every snapshot payload from its answer, `cases.raw` from the case's newest CNR
snapshot, `orders.raw` from the element of `interimorder` / `finalorder` with the same order number and date in the
newest CNR snapshot that holds it; then it drops the trigger, recreates the two indexes, drops the CHECKs and the
columns and sets `payload` NOT NULL again.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

# frozen here so the applied migration does not follow later model changes
RAW_COMMENT = (
    "Not written since migration 0049 (design storage-tidy-up); the verbatim answer is in napix_responses."
)
PAYLOAD_COMMENT = (
    "The block only when no stored answer holds it; otherwise NULL and the block is napix_responses.payload "
    "(response_id, payload_key). Design storage-tidy-up."
)
FROZEN_COLUMNS = "api, params_sha256, params, payload_sha256, payload, fetched_at"

# the block of a snapshot, rebuilt from its answer (decision 2)
BLOCK = "CASE WHEN s.payload_key IS NULL THEN r.payload ELSE r.payload -> s.payload_key END"


def upgrade() -> None:
    op.add_column("case_snapshots", sa.Column("response_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_case_snapshots_response_id_napix_responses",
        "case_snapshots",
        "napix_responses",
        ["response_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column("case_snapshots", sa.Column("payload_key", sa.String(length=40), nullable=True))
    op.alter_column(
        "case_snapshots",
        "payload",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=True,
        comment=PAYLOAD_COMMENT,
    )
    op.create_check_constraint(
        "ck_case_snapshots_payload_home", "case_snapshots", "payload IS NOT NULL OR response_id IS NOT NULL"
    )
    op.create_check_constraint(
        "ck_case_snapshots_payload_key", "case_snapshots", "payload_key IS NULL OR response_id IS NOT NULL"
    )
    op.drop_index("ix_case_snapshots_case_id", table_name="case_snapshots")
    op.drop_index("ix_case_parties_name_normalised", table_name="case_parties")
    op.execute(
        f"CREATE TRIGGER napix_responses_frozen BEFORE UPDATE OF {FROZEN_COLUMNS} ON napix_responses "
        "FOR EACH ROW EXECUTE FUNCTION aslms_forbid_change()"
    )
    op.alter_column(
        "cases", "raw", existing_type=postgresql.JSONB(astext_type=sa.Text()), comment=RAW_COMMENT
    )
    op.alter_column(
        "orders", "raw", existing_type=postgresql.JSONB(astext_type=sa.Text()), comment=RAW_COMMENT
    )


def downgrade() -> None:
    # 1. every snapshot payload back from its answer
    op.execute(
        f"""
        UPDATE case_snapshots s SET payload = {BLOCK}
        FROM napix_responses r
        WHERE r.id = s.response_id AND s.payload IS NULL
        """
    )
    # 2. cases.raw: the block of the case's newest CNR snapshot (the last dossier applied)
    op.execute(
        """
        UPDATE cases c SET raw = n.block
        FROM (
            SELECT DISTINCT ON (s.case_id) s.case_id, s.payload AS block
            FROM case_snapshots s
            WHERE s.source = 'cnr'
            ORDER BY s.case_id, s.last_seen_at DESC, s.fetched_at DESC, s.id DESC
        ) n
        WHERE n.case_id = c.id AND c.raw IS NULL
        """
    )
    # 3. orders.raw: the element with the same number and date in the newest CNR snapshot that holds it
    op.execute(
        """
        UPDATE orders o SET raw = m.elem
        FROM (
            SELECT DISTINCT ON (o2.id) o2.id AS order_id, e.elem
            FROM orders o2
            JOIN case_snapshots s ON s.case_id = o2.case_id AND s.source = 'cnr'
            CROSS JOIN LATERAL (
                SELECT x.value AS elem
                FROM jsonb_each(
                    CASE WHEN jsonb_typeof(s.payload -> 'interimorder') = 'object'
                         THEN s.payload -> 'interimorder' ELSE '{}'::jsonb END
                ) x
                UNION ALL
                SELECT x.value
                FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(s.payload -> 'interimorder') = 'array'
                         THEN s.payload -> 'interimorder' ELSE '[]'::jsonb END
                ) x
                UNION ALL
                SELECT x.value
                FROM jsonb_each(
                    CASE WHEN jsonb_typeof(s.payload -> 'finalorder') = 'object'
                         THEN s.payload -> 'finalorder' ELSE '{}'::jsonb END
                ) x
                UNION ALL
                SELECT x.value
                FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(s.payload -> 'finalorder') = 'array'
                         THEN s.payload -> 'finalorder' ELSE '[]'::jsonb END
                ) x
            ) e
            WHERE o2.raw IS NULL
              AND jsonb_typeof(e.elem) = 'object'
              AND btrim(e.elem ->> 'order_no') = o2.order_no
              AND left(e.elem ->> 'order_date', 10) = to_char(o2.order_date, 'YYYY-MM-DD')
            ORDER BY o2.id, s.last_seen_at DESC, s.fetched_at DESC, s.id DESC
        ) m
        WHERE m.order_id = o.id
        """
    )
    # 4. the schema back
    op.alter_column("orders", "raw", existing_type=postgresql.JSONB(astext_type=sa.Text()), comment=None)
    op.alter_column("cases", "raw", existing_type=postgresql.JSONB(astext_type=sa.Text()), comment=None)
    op.execute("DROP TRIGGER IF EXISTS napix_responses_frozen ON napix_responses")
    op.create_index("ix_case_parties_name_normalised", "case_parties", ["name_normalised"])
    op.create_index("ix_case_snapshots_case_id", "case_snapshots", ["case_id"])
    op.drop_constraint("ck_case_snapshots_payload_key", "case_snapshots", type_="check")
    op.drop_constraint("ck_case_snapshots_payload_home", "case_snapshots", type_="check")
    op.drop_constraint("fk_case_snapshots_response_id_napix_responses", "case_snapshots", type_="foreignkey")
    op.drop_column("case_snapshots", "payload_key")
    op.drop_column("case_snapshots", "response_id")
    # fails loudly if step 1 left a NULL; it cannot, by the CHECK
    op.alter_column(
        "case_snapshots",
        "payload",
        existing_type=postgresql.JSONB(astext_type=sa.Text()),
        nullable=False,
        comment=None,
    )
