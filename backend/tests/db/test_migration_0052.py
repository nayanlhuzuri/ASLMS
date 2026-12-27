"""Migration 0052 (design `next-date-direct-followups-2`, "Data"): the `ref_event_type` row `next_hearing_changed`
with the seed's values; up, a downgrade refused while a `next_hearing_changed` event exists, down, up."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

ROW = "SELECT label, timeline_label, is_tracking_card, sort_order, is_active FROM ref_event_type WHERE code = :c"
CODE = "next_hearing_changed"


def _row(conn):
    return conn.execute(sa.text(ROW), {"c": CODE}).one_or_none()


def test_migration_0052_up_refused_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0051")
        with engine.connect() as conn:
            assert _row(conn) is None
        command.upgrade(cfg, "0052")
        with engine.connect() as conn:
            assert tuple(_row(conn)) == ("Next hearing changed", "Next hearing date changed", True, 500, True)
        # refused while an event of the type exists
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO events (type, payload, dedupe_key, visibility) "
                    "VALUES (:c, '{}'::jsonb, 'test-0052', 'tracking_card')"
                ),
                {"c": CODE},
            )
        with pytest.raises(RuntimeError, match="cannot downgrade 0052"):
            command.downgrade(cfg, "0051")
        with engine.begin() as conn:
            wipe(conn)  # `events` is append-only: emptied as the suite empties it
        command.downgrade(cfg, "0051")
        with engine.connect() as conn:
            assert _row(conn) is None
        # a row the seed wrote first is kept by the upgrade (ON CONFLICT DO NOTHING)
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO ref_event_type (code, label, timeline_label, is_tracking_card, sort_order, "
                    "is_active) VALUES (:c, 'Next hearing changed', 'Seeded first', true, 500, true)"
                ),
                {"c": CODE},
            )
        command.upgrade(cfg, "0052")
        with engine.connect() as conn:
            assert _row(conn)[1] == "Seeded first"
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM ref_event_type WHERE code = :c"), {"c": CODE})
    finally:
        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO ref_event_type (code, label, timeline_label, is_tracking_card, sort_order, "
                    "is_active) VALUES (:c, 'Next hearing changed', 'Next hearing date changed', true, 500, true) "
                    "ON CONFLICT (code) DO NOTHING"
                ),
                {"c": CODE},
            )
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
        assert tuple(_row(conn)) == ("Next hearing changed", "Next hearing date changed", True, 500, True)
