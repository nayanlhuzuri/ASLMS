"""0052 next hearing changed: the `ref_event_type` row of every change of a case's next hearing date

Design `next-date-direct-followups-2` ("Data"; docs/schema/schema.md Group 0 notes). Reference data only: no table,
column, type, index or grant. Autogenerate against the dev database at 0051 (read only) found no schema difference.
1. The `ref_event_type` row `next_hearing_changed` (label "Next hearing changed", timeline label "Next hearing date
   changed", on the tracking card, sort order 500: the enum's 50th member x 10, the seed's values), `ON CONFLICT DO
   NOTHING`, so a database the seed reached first keeps its row.

The downgrade refuses while any `next_hearing_changed` event exists (the 0051 pattern: restore a backup instead,
runbook section 6), else deletes the row.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None

# code, label, timeline label, on the tracking card, sort order (the seed's values), frozen here
EVENT_TYPE = (
    "next_hearing_changed",
    "Next hearing changed",
    "Next hearing date changed",
    True,
    500,
)


def upgrade() -> None:
    code, label, timeline_label, tracking, sort_order = EVENT_TYPE
    op.get_bind().execute(
        sa.text(
            "INSERT INTO ref_event_type (code, label, timeline_label, is_tracking_card, sort_order, is_active) "
            "VALUES (:code, :label, :timeline_label, :tracking, :sort_order, true) ON CONFLICT (code) DO NOTHING"
        ),
        {
            "code": code,
            "label": label,
            "timeline_label": timeline_label,
            "tracking": tracking,
            "sort_order": sort_order,
        },
    )


def downgrade() -> None:
    bind = op.get_bind()
    events = int(
        bind.execute(
            sa.text("SELECT count(*) FROM events WHERE type::text = :code"), {"code": EVENT_TYPE[0]}
        ).scalar()
        or 0
    )
    if events:
        raise RuntimeError(
            f"cannot downgrade 0052: {events} next_hearing_changed event(s) exist; restore a backup instead "
            "(runbook section 6)"
        )
    bind.execute(sa.text("DELETE FROM ref_event_type WHERE code = :code"), {"code": EVENT_TYPE[0]})
