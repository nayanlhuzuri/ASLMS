"""Design `show-business-new-hearings-advisories`, decision 1: a migration and the seed never disagree on a reference
row. On a database emptied of every row (no seed), the migrations from 0046 to head are run again; every
`ref_event_type` row they insert carries the sort order, label, timeline label and tracking-card flag the seed would
write (`seed_ref_tables`: the enum's position x 10 and `_extra_columns`). 0051 once carried 49 against the seed's 490
(row 221's review, fixed before it was applied)."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from aslms.domain.reference import EventType, RefEventType
from aslms.services import seed
from tests.db.conftest import alembic_config, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle

# the earliest revision whose `ref_event_type` inserts are run again here (0046 inserts seven rows, 0051 and 0052 one
# each); the downgrade below it runs on an empty database
FROM_REVISION = "0045"


def _seed_rows() -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    for order, member in enumerate(EventType, start=1):
        columns = {"label": seed._label(member.value), "sort_order": order * 10}
        columns.update(seed._extra_columns(RefEventType, member))
        out[member.value] = (
            columns["label"],
            columns["timeline_label"],
            columns["is_tracking_card"],
            columns["sort_order"],
        )
    return out


def test_reference_rows_match_seed(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, FROM_REVISION)
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM ref_event_type"))
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            rows = {
                code: tuple(rest)
                for code, *rest in conn.execute(
                    sa.text(
                        "SELECT code, label, timeline_label, is_tracking_card, sort_order FROM ref_event_type"
                    )
                ).all()
            }
    finally:
        command.upgrade(cfg, "head")
        wipe_if_migrated(db_url)
    assert {"hearing_business_recorded", "next_hearing_changed", "case_entered"} <= set(rows)
    expected = _seed_rows()
    assert rows == {code: expected[code] for code in rows}
    assert rows["hearing_business_recorded"][3] == 490 and rows["next_hearing_changed"][3] == 500
