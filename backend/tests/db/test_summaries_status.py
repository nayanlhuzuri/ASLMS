"""Status everywhere and the CLI (design `similar-and-summaries`, decisions 25, 27 and 29): the data-health block
`summaries` in isolated parts, the System Health check Summary Writer, `GET /assistant/status`'s `summaries` and
`similar`, and `aslms summaries`, `aslms similar` and `aslms ai-writer`. The chat and embedding models are
`FakeOllama`; never a real model; no NAPIX call."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from typer.testing import CliRunner

from aslms.cli import ai_writer as cli_writer
from aslms.cli import similar as cli_similar
from aslms.cli import summaries as cli_summaries
from aslms.core.config import Settings
from aslms.domain.events import AuditLog
from aslms.domain.ops import JobRun
from aslms.domain.summaries import CaseSummary
from aslms.services import ai_writer, data_health, service_checks
from aslms.services import assistant as svc
from aslms.services import summaries as sm
from tests.db import summary_support as su
from tests.redis_stub import RedisStub

NOW = datetime.now(UTC)


@pytest.fixture()
def judged(world):
    with world.Session() as s:
        case, order = su.judged_case(s, world, case_no="WP(C)/611/2025")
        s.commit()
        return case.id, order.id, case.ref_no


def _written(world, case_id) -> None:
    out = su.write(world, su.connector(world, su.fake()), sm.Subject("case", case_id))
    assert out.status == "written", out


# ------------------------------------------------------------------------------------------------ data-health


def test_data_health_summaries_block_timeout_parts(world, judged, monkeypatch):
    case_id, _order_id, _ref = judged
    _written(world, case_id)
    r = RedisStub()
    ai_writer.heartbeat(r)
    cfg = su.settings()
    with world.Session() as s:
        block = data_health.summaries_block(s, cfg, redis=r)
        s.rollback()
    assert block["enabled"] is True and block["timed_out"] == []
    assert block["claimed_current"] == 1 and block["claimed_none"] == 0 and block["claimed_out_of_date"] == 0
    assert block["written_24h"] == 1 and block["withheld_24h"] == 0 and block["failures_open"] == 0
    assert block["median_seconds"] is not None and block["table_size"] > 0
    assert block["last_heartbeat"] is not None and block["last_run"] is None
    assert "text" not in json.dumps(block, default=str).replace("timed_out", "")  # counts only, never text
    # a slow part is left out and named; the others still answer
    monkeypatch.setattr(
        sm, "RECENT_SQL", "SELECT pg_sleep(3) AS written, 0 AS withheld, NULL AS median_seconds"
    )
    with world.Session() as s:
        block = sm.health(s, cfg, timeout_s=1, restore_s=30, redis=None)
        s.rollback()
    assert block["timed_out"] == ["recent"]
    assert block["written_24h"] is None and block["claimed_current"] == 1 and block["last_heartbeat"] is None


def test_summaries_block_off_without_the_switch(world):
    with world.Session() as s:
        block = data_health.summaries_block(s, su.settings(summaries_enabled=False), redis=None)
        s.rollback()
    assert block["enabled"] is False and block["claimed_current"] == 0


# ------------------------------------------------------------------------------------------------ System Health


def _probes(**over) -> service_checks.Probes:
    usage = SimpleNamespace(free=500 * 1024**3, total=1000 * 1024**3)
    values = {
        "redis": lambda s: {"ping_ms": 1, "version": "7.4", "used": 1, "max": 0},
        "pg_direct": lambda h, p, t: "N",
        "clamav": lambda s: f"ClamAV 1.5.4/1/{datetime.now(UTC).strftime('%a %b %d %H:%M:%S %Y')}",
        "web": lambda u, t: True,
        "store": lambda p: None,
        "disk": lambda p: usage,
        "db_head": lambda s: None,
    }
    values.update(over)
    return service_checks.Probes(**values)


def test_system_health_ai_writer_check(world, tmp_path):
    check = service_checks.check_ai_writer
    assert check(NOW - timedelta(seconds=30), None, NOW, 1).status == "ok"
    assert check(NOW - timedelta(minutes=5), None, NOW, 1).status == "warn"
    assert check(NOW - timedelta(minutes=11), None, NOW, 1).status == "down"
    assert check(None, None, NOW, 1).status == "down"
    assert check(None, "boom", NOW, 1).status == "down"
    assert service_checks.LABELS["ai_writer"] == "Summary Writer"
    base = {"app_env": "test", "redis_url": None, "storage_dir": str(tmp_path)}
    with world.Session() as s:
        off = service_checks.run_all(
            s, Settings(_env_file=None, **base), NOW, _probes(ai_writer=lambda c: NOW)
        )
        on = service_checks.run_all(
            s,
            Settings(_env_file=None, summaries_enabled=True, assistant_mode="ollama", **base),
            NOW,
            _probes(ai_writer=lambda c: NOW - timedelta(minutes=3)),
        )
        s.rollback()
    assert "ai_writer" not in {c["key"] for c in off}  # shown only when summaries are enabled
    by = {c["key"]: c for c in on}
    assert by["ai_writer"]["status"] == "warn" and by["ai_writer"]["label"] == "Summary Writer"


# ------------------------------------------------------------------------------------------------ /assistant/status


def test_assistant_status_summaries_and_similar(world, judged, monkeypatch):
    f = su.fake()
    conn = su.connector(world, f)
    assert svc.summaries_status(su.settings(summaries_enabled=False), conn) == {"state": "off"}
    assert svc.summaries_status(su.settings(assistant_mode="preview"), None) == {"state": "off"}
    monkeypatch.setattr(conn, "readiness", lambda start_load=False: SimpleNamespace(state="ready"))
    assert svc.summaries_status(conn.settings, conn) == {"state": "ready"}
    monkeypatch.setattr(conn, "readiness", lambda start_load=False: SimpleNamespace(state="unavailable"))
    assert svc.summaries_status(conn.settings, conn) == {"state": "unavailable"}
    with world.Session() as s:
        # the research index off: Similar Cases is off
        assert svc.similar_status(s, su.settings(research_index_enabled=False), conn) == {"state": "off"}
        s.rollback()


# ------------------------------------------------------------------------------------------------ the CLI


def _cli(monkeypatch, world, module, cfg) -> None:
    monkeypatch.setattr(module, "get_sessionmaker", lambda: world.Session)
    monkeypatch.setattr(module, "get_settings", lambda: cfg)


def test_cli_summaries_status_dry_run_and_rewrite(world, judged, monkeypatch):
    case_id, _order_id, ref = judged
    cfg = su.settings(redis_url=None)
    _cli(monkeypatch, world, cli_summaries, cfg)
    runner = CliRunner()
    r = runner.invoke(cli_summaries.summaries_app, ["status"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["claimed_none"] == 1
    # --dry-run: the sources and the budget, no model call and nothing written
    r = runner.invoke(cli_summaries.summaries_app, ["write", "--case", ref.replace("/", "-"), "--dry-run"])
    assert r.exit_code == 0, r.output
    got = json.loads(r.output)
    assert got["subject"] == "case" and got["labels"] == ["S1", "S2"] and got["sources"]["orders_given"] == 1
    assert got["sources"]["budget_chars"] >= 2000
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseSummary)) == 0
    r = runner.invoke(cli_summaries.summaries_app, ["write", "--case", "NO-SUCH-CASE", "--dry-run"])
    assert r.exit_code != 0
    # rewrite: without --yes only the count; with it one job_runs row and one audit row
    _written(world, case_id)
    r = runner.invoke(cli_summaries.summaries_app, ["rewrite", "--claimed"])
    assert r.exit_code == 0 and "1 current summaries would be written again" in r.output
    with world.Session() as s:
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(JobRun).where(JobRun.job == sm.REWRITE_JOB)) == 0
        )
    r = runner.invoke(cli_summaries.summaries_app, ["rewrite", "--all", "--yes"])
    assert r.exit_code == 0 and "queued: 1" in r.output
    with world.Session() as s:
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(JobRun).where(JobRun.job == sm.REWRITE_JOB)) == 1
        )
        rows = s.scalars(sa.select(AuditLog).where(AuditLog.action == "summary.rewrite_requested")).all()
        assert len(rows) == 1 and rows[0].after["scope"] == "all"
    assert (
        runner.invoke(cli_summaries.summaries_app, ["rewrite"]).exit_code != 0
    )  # one of --all and --claimed


def test_cli_summaries_write_refused_when_off(world, judged, monkeypatch):
    _case_id, _order_id, ref = judged
    _cli(monkeypatch, world, cli_summaries, su.settings(summaries_enabled=False, redis_url=None))
    r = CliRunner().invoke(cli_summaries.summaries_app, ["write", "--case", ref.replace("/", "-")])
    assert r.exit_code == 2 and "summaries are off" in r.output


def test_cli_similar_refused_when_off_and_needs_one_option(world, monkeypatch):
    _cli(monkeypatch, world, cli_similar, su.settings(research_index_enabled=False))
    from aslms.cli.main import app

    runner = CliRunner()
    assert runner.invoke(app, ["similar"]).exit_code != 0
    r = runner.invoke(app, ["similar", "--describe", "a pension withheld for want of a vigilance clearance"])
    assert r.exit_code == 2 and "Similar Cases is off" in r.output


def test_cli_ai_writer_run_sleeps_while_off(world, monkeypatch):
    cfg = su.settings(summaries_enabled=False, redis_url=None)
    _cli(monkeypatch, world, cli_writer, cfg)
    monkeypatch.setattr(ai_writer, "OFF_SLEEP", 0)
    from aslms.cli.main import app

    r = CliRunner().invoke(app, ["ai-writer", "run", "--max-steps", "1"])
    assert r.exit_code == 0, r.output
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseSummary)) == 0
        assert s.scalar(sa.text("SELECT count(*) FROM napix_call_log")) == 0
