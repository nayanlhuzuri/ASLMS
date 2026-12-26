"""0050 storage tidy-up, constraint names: the two CHECKs of 0049 get the names the design gives them

Design `storage-tidy-up` ("Data", Deviations). Migration 0049 passed the full names `ck_case_snapshots_payload_home` and
`ck_case_snapshots_payload_key` to `create_check_constraint`, and the naming convention (`ck_%(table_name)s_%(constraint_
name)s`) prefixed them again, so the database holds `ck_case_snapshots_ck_case_snapshots_payload_home` and `…_key`.
The repository guard refuses any edit of an existing migration file, so this migration renames them (catalog only,
instant). The downgrade renames them back, so 0049's downgrade finds the names it created.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-26
"""

from __future__ import annotations

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

RENAMES = (
    ("ck_case_snapshots_ck_case_snapshots_payload_home", "ck_case_snapshots_payload_home"),
    ("ck_case_snapshots_ck_case_snapshots_payload_key", "ck_case_snapshots_payload_key"),
)


def upgrade() -> None:
    for old, new in RENAMES:
        op.execute(f"ALTER TABLE case_snapshots RENAME CONSTRAINT {old} TO {new}")


def downgrade() -> None:
    for old, new in RENAMES:
        op.execute(f"ALTER TABLE case_snapshots RENAME CONSTRAINT {new} TO {old}")
