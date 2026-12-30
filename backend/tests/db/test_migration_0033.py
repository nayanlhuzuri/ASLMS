"""Migration 0033 (the merge of 0031 `session_timeout` and 0032 `assistant_ollama`): one head, no schema change;
upgrade to head, down to 0032 (only the merge step is undone: 0031 stays applied), up again."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.script import ScriptDirectory

from tests.db.conftest import alembic_config, head_revision, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle


def _tables(conn) -> dict:
    q = lambda sql: conn.execute(sa.text(sql)).scalar()  # noqa: E731
    return {
        "sessions": q("SELECT to_regclass('user_sessions') IS NOT NULL"),
        "ollama_col": q(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'assistant_conversations' AND column_name = 'internal_included_at'"
        ),
    }


def test_single_head_is_the_merge(db_url):
    script = ScriptDirectory.from_config(alembic_config(db_url))
    # 0034 (next-date-direct), 0035 (close-case), 0036 (offices-import), 0037 (assistant-ollama-work), 0038
    # (order-sections), 0039 (state-insights), 0040 (cause-title-signal), 0041
    # (cause-title-signal-review-advisories), 0042 (research-index), 0043 (general-requests), 0044
    # (similar-and-summaries), 0045 (courts-and-forums), 0046 (manual-case-entry), 0047 (case-entry-import), 0048
    # (precedent-notes), 0049 and 0050 (storage-tidy-up), 0051 (show-business-new-hearings), 0052
    # (next-date-direct-followups-2), 0053 (totp-authenticator), 0054 (show-business-row-fixes) follow the merge: still
    # one head
    assert script.get_heads() == ["0054"] and script.get_revision("0034").down_revision == "0033"
    assert script.get_revision("0035").down_revision == "0034"
    assert script.get_revision("0036").down_revision == "0035"
    assert script.get_revision("0037").down_revision == "0036"
    assert script.get_revision("0038").down_revision == "0037"
    assert script.get_revision("0039").down_revision == "0038"
    assert script.get_revision("0040").down_revision == "0039"
    assert script.get_revision("0041").down_revision == "0040"
    assert script.get_revision("0042").down_revision == "0041"
    assert script.get_revision("0044").down_revision == "0043"
    assert script.get_revision("0045").down_revision == "0044"
    assert script.get_revision("0046").down_revision == "0045"
    assert script.get_revision("0047").down_revision == "0046"
    assert script.get_revision("0048").down_revision == "0047"
    assert script.get_revision("0049").down_revision == "0048"
    assert script.get_revision("0050").down_revision == "0049"
    assert script.get_revision("0051").down_revision == "0050"
    assert script.get_revision("0052").down_revision == "0051"
    assert script.get_revision("0053").down_revision == "0052"
    assert script.get_revision("0054").down_revision == "0053"
    assert set(script.get_revision("0033").down_revision) == {"0031", "0032"}


def test_migration_0033_cycles(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _tables(conn) == {"sessions": True, "ollama_col": 1}
            assert (
                conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
            )
        command.downgrade(cfg, "0032")
        with engine.connect() as conn:
            assert _tables(conn) == {"sessions": True, "ollama_col": 1}
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert _tables(conn) == {"sessions": True, "ollama_col": 1}
    finally:
        command.upgrade(cfg, "head")
