"""The quota window per court family (design `napix-window-per-family`) against the test database: the SQL family
condition agrees with `napix_family`; a District Court reading never moves the High Court window, nor the reverse; an
Overview reading is a District Court reading (row 302); calls, calls by person and the hourly limit are counted per family; the court-search
guard reads its own family's window and floor while the per-person limit is one count; the runner's probe is the High
Court Bench Master and `probes_since` counts only queue-pass probes; the console figures keep the High Court meaning
with the District Court beside them; the operations metric carries a `family` label. Every gateway is scripted; no
test sets the master switch."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from aslms.core.clock import ist_midnight, today_ist
from aslms.core.config import Settings
from aslms.domain.ops import FetchKind, FetchLane, JobRun, NapixCallLog
from aslms.integration.napix.families import napix_family
from aslms.integration.napix.hc import API
from aslms.services import court_search, data_load, napix_window, ops_metrics, queue
from aslms.services.audit import write_audit
from aslms.services.napix_store import NapixRecorder
from aslms.services.runner import QueueRunner
from aslms.services.storage import LocalStore
from tests.db import docs_support as ds

SETTINGS = Settings(_env_file=None, app_env="test", redis_url=None)
HC = "hc-cnr-api/CNR"
DC = "dc-cnr-api/cnr"
OVERVIEW = API["overview"]
PROBE = API["bench_master"]
KNOWN_PATHS = [*API.values(), DC, "dc-oreder-api/order", "dc-state-api/state", "made-up-api/thing"]


def _row(s, api: str, at: datetime, remaining: int | None = None, **kw) -> NapixCallLog:
    row = NapixCallLog(
        api=api,
        params_sha256="f" * 64,
        ok=kw.pop("ok", True),
        rate_limit_remaining=remaining,
        called_at=at,
        **kw,
    )
    s.add(row)
    return row


def _hc_sequence(s, now: datetime) -> datetime:
    """A High Court window with a precise anchor 50 minutes ago and readings falling since; returns the anchor."""
    anchor = now - timedelta(minutes=50)
    _row(s, HC, anchor - timedelta(seconds=10), 300)
    _row(s, HC, anchor, 999)
    _row(s, HC, now - timedelta(minutes=20), 700)
    _row(s, HC, now - timedelta(minutes=2), 640)
    return anchor


def _comparable(state: napix_window.WindowState) -> tuple:
    return (
        state.status,
        state.anchor_at,
        state.next_reset_at,
        state.remaining,
        state.started_at,
        state.last_reading_at,
        state.recent_resets,
    )


# ------------------------------------------------------------------------------------------------ decision 1


def test_family_condition_matches_python(session):
    now = datetime.now(UTC)
    for i, path in enumerate(KNOWN_PATHS):
        _row(session, path, now - timedelta(seconds=i), 500)
    session.flush()
    for family in ("hc", "dc"):
        selected = set(
            session.scalars(
                sa.select(NapixCallLog.api).where(
                    napix_window.family_condition(family), NapixCallLog.params_sha256 == "f" * 64
                )
            ).all()
        )
        assert selected == {p for p in KNOWN_PATHS if napix_family(p) == family}, family
    assert OVERVIEW not in {
        a for a in session.scalars(sa.select(NapixCallLog.api).where(napix_window.family_condition("hc")))
    }
    # row 302: Overview is read in the District Court window
    assert OVERVIEW in {
        a for a in session.scalars(sa.select(NapixCallLog.api).where(napix_window.family_condition("dc")))
    }
    with pytest.raises(ValueError):
        napix_window.family_condition("overview")


# ------------------------------------------------------------------------------------------------ decision 4


def test_dc_reading_never_moves_hc_window(session):
    """Also named `test_dc_call_never_moves_hc_window` for manual-case-entry (decision 53)."""
    now = datetime.now(UTC)
    _hc_sequence(session, now)
    session.flush()
    before = napix_window.current(session, SETTINGS, now, family="hc")
    assert before.status == "current" and before.remaining == 640
    # District Court readings at 999 and 998 between the High Court readings
    _row(session, DC, now - timedelta(minutes=21), 999)
    _row(session, DC, now - timedelta(minutes=19), 998)
    _row(session, DC, now - timedelta(minutes=1), 999)
    session.flush()
    after = napix_window.current(session, SETTINGS, now, family="hc")
    assert _comparable(after) == _comparable(before)


test_dc_call_never_moves_hc_window = test_dc_reading_never_moves_hc_window


def test_hc_reading_never_moves_dc_window(session):
    now = datetime.now(UTC)
    _row(session, DC, now - timedelta(seconds=90), 998)
    _row(session, DC, now - timedelta(seconds=60), 997)
    session.flush()
    before = napix_window.current(session, SETTINGS, now, family="dc")
    assert before.status == "unknown" and before.remaining == 997  # fresh: younger than the probe interval
    _hc_sequence(session, now)
    _row(session, HC, now - timedelta(seconds=30), 5)
    session.flush()
    after = napix_window.current(session, SETTINGS, now, family="dc")
    assert _comparable(after) == _comparable(before)
    assert after.status == "unknown" and after.remaining == 997 and after.recent_resets == ()


def test_overview_reading_in_dc_window(session):
    """Row 302 (6 Dec 2026): an Overview reading is a District Court reading and never a High Court one."""
    now = datetime.now(UTC)
    _row(session, HC, now - timedelta(minutes=4), 99)
    _row(session, OVERVIEW, now - timedelta(minutes=2), 998)
    _row(session, HC, now - timedelta(minutes=2) + timedelta(seconds=1), 98)
    session.flush()
    hc = napix_window.current(session, SETTINGS, now, family="hc")
    assert hc.recent_resets == () and hc.anchor_at is None and hc.status == "unknown"
    assert hc.remaining == 98
    assert [r.remaining for r in napix_window.readings(session, now, family="hc")] == [99, 98]
    dc = napix_window.current(session, SETTINGS, now, family="dc")
    assert dc.remaining == 998 and dc.last_reading_at == now - timedelta(minutes=2)
    assert [r.remaining for r in napix_window.readings(session, now, family="dc")] == [998]


def test_calls_since_and_by_user_per_family(world):
    now = datetime.now(UTC)
    start = now - timedelta(minutes=30)
    with world.Session() as s:
        edu = world.user(s, "edu_admin")
        op = world.user(s, "central_op")
        _row(s, HC, now - timedelta(minutes=5), 500, user_id=edu.id)
        _row(
            s, HC, now - timedelta(minutes=4), None, user_id=edu.id, ok=False, error_family="NapixUnavailable"
        )
        _row(s, DC, now - timedelta(minutes=3), 990, user_id=edu.id)
        _row(s, DC, now - timedelta(minutes=2), 989, user_id=op.id, lane=FetchLane.DAILY)
        _row(s, DC, now - timedelta(minutes=2), 988, user_id=op.id)
        _row(s, OVERVIEW, now - timedelta(minutes=1), 999, user_id=op.id)
        _row(s, HC, now - timedelta(hours=2), 700, user_id=op.id)  # before `start`
        s.flush()
        hc = napix_window.calls_since(s, start, family="hc", lane_split=True)
        dc = napix_window.calls_since(s, start, family="dc", lane_split=True)
        assert (hc["calls"], hc["failed"]) == (2, 1)
        assert (dc["calls"], dc["failed"]) == (4, 0)  # the Overview call included (row 302)
        assert hc["by_lane"]["outside_queue"] == 2 and dc["by_lane"]["outside_queue"] == 3
        assert dc["by_lane"]["daily"] == 1 and hc["by_lane"]["daily"] == 0
        assert napix_window.by_user(s, start, family="hc") == [
            {"user_id": edu.id, "name": edu.full_name, "calls": 2, "failed": 1}
        ]
        assert napix_window.by_user(s, start, family="dc") == [
            {"user_id": op.id, "name": op.full_name, "calls": 3, "failed": 0},
            {"user_id": edu.id, "name": edu.full_name, "calls": 1, "failed": 0},
        ]
        assert napix_window.calls_since(s, None, family="dc") == {"calls": 0, "failed": 0}
        s.rollback()


def test_hourly_limit_per_family(session):
    now = datetime.now(UTC)
    assert data_load.hourly_limit(session, now, family="hc") is None
    assert data_load.hourly_limit(session, now, family="dc") is None
    _row(session, HC, now - timedelta(hours=3), 99)
    _row(session, HC, now - timedelta(hours=2), 899)
    _row(session, DC, now - timedelta(hours=1), 998)
    _row(session, OVERVIEW, now - timedelta(minutes=5), 999)
    session.flush()
    assert data_load.hourly_limit(session, now, family="hc") == 900
    assert data_load.hourly_limit(session, now, family="dc") == 1000  # the Overview reading 999 (row 302)
    with pytest.raises(TypeError):
        data_load.hourly_limit(session, now)  # every caller names its family


# ------------------------------------------------------------------------------------------------ decision 5


def test_guard_per_family(world, monkeypatch):
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    now = datetime.now(UTC)
    cfg = Settings(_env_file=None, app_env="test", redis_url=None, napix_dc_search_floor=50)
    with world.Session() as s:
        user = world.user(s, "edu_admin")
        _row(s, HC, now - timedelta(seconds=30), 10)  # High Court remaining 10, no reset seen: fresh
        s.flush()
        with pytest.raises(court_search.CourtSearchUnavailable) as e:
            court_search.guard(s, user, cfg, now, family="hc")
        assert e.value.code == "napix_budget" and e.value.retry_after == cfg.napix_window_probe_seconds
        court_search.guard(s, user, cfg, now, family="dc")  # the District Court window is untouched
        s.rollback()
    with world.Session() as s:
        user = world.user(s, "edu_admin")
        _row(s, DC, now - timedelta(seconds=30), 10)  # District Court remaining 10
        s.flush()
        with pytest.raises(court_search.CourtSearchUnavailable) as e:
            court_search.guard(s, user, cfg, now, family="dc")
        assert e.value.code == "napix_budget" and "District Court" in str(e.value.message)
        court_search.guard(s, user, cfg, now, family="hc")
        # the District Court floor is its own setting
        court_search.guard(
            s, user, Settings(_env_file=None, redis_url=None, napix_dc_search_floor=5), now, family="dc"
        )
        s.rollback()
    with world.Session() as s:  # the per-person hourly limit is one count across both families
        actor, user = world.actor(s, "edu_admin")
        for _ in range(cfg.napix_search_per_user_hour):
            write_audit(s, actor, "case.search_court", "napix_search", None, after={"outcome": "ok"})
        s.flush()
        for family in ("hc", "dc"):
            with pytest.raises(court_search.SearchLimit):
                court_search.guard(s, user, cfg, family=family)
        s.rollback()


# ------------------------------------------------------------------------------------------------ decision 3


def test_runner_probe_is_hc_bench_master(world, napix, tmp_path):
    gw, client, hc = napix
    gw.rate_headers = {"X-RateLimit-Limit": "1000", "X-RateLimit-Remaining": "640"}
    started = datetime.now(UTC) - timedelta(seconds=1)
    with world.Session() as s:
        queue.enqueue(s, FetchKind.DOSSIER, "GAHC010000000003", 44, lane=FetchLane.LOAD)
        s.commit()
    recorder = NapixRecorder()
    client.on_call = recorder.on_call
    settings = Settings(
        _env_file=None,
        storage_dir=str(tmp_path / "store"),
        causelist_dir=str(tmp_path / "lists"),
        redis_url=None,
    )
    runner = QueueRunner(
        world.Session,
        hc,
        settings=settings,
        store=LocalStore(settings.storage_dir),
        causelist_dir=tmp_path / "lists",
        recorder=recorder,
    )

    async def go():
        async with client:
            return await runner.run(max_items=1)

    rep = asyncio.run(go())
    assert rep.probes == 1 and gw.seen[0]["path"] == PROBE and gw.seen[0]["plain"] == "state_code=18"
    assert OVERVIEW not in {x["path"] for x in gw.seen}
    with world.Session() as s:
        probe = s.scalars(sa.select(NapixCallLog).where(NapixCallLog.api == PROBE)).one()
        assert (probe.lane, probe.user_id, probe.job_run_id) == (None, None, rep.job_run_id)
        assert napix_window.probes_since(s, started) == 1
        # neither a masters-sync Bench Master call nor a connectivity-check Overview is a probe
        masters = JobRun(job="masters-sync")
        old_pass = JobRun(job="queue-run-second")
        s.add_all([masters, old_pass])
        s.flush()
        now = datetime.now(UTC)
        _row(s, PROBE, now, 500, job_run_id=masters.id)
        _row(s, PROBE, now, 500, lane=FetchLane.DAILY, job_run_id=rep.job_run_id)
        _row(s, OVERVIEW, now, 999)  # the connectivity check: no job
        assert napix_window.probes_since(s, started) == 1
        _row(
            s, OVERVIEW, now, 999, job_run_id=old_pass.id
        )  # an Overview probe of before the change still counts
        assert napix_window.probes_since(s, started) == 2
        s.rollback()


# ------------------------------------------------------------------------------------------------ decision 8


def _drop_clock(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in {"seconds_to_next_reset", "dc"}}


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


def test_allowance_pulse_health_figures_per_family(api, world):
    now = datetime.now(UTC)
    with world.Session() as s:
        _hc_sequence(s, now)
        s.commit()
    h = ds.login(api, "root")

    def read() -> dict:
        out = {}
        for path in (
            "/admin/data-load",
            "/admin/data-load/pulse",
            "/admin/napix/health",
            "/admin/system-health",
        ):
            r = api.get(path, headers=h)
            assert r.status_code == 200, (path, r.text)
            out[path] = r.json()
        return out

    before = read()
    assert before["/admin/napix/health"]["window"]["family"] == "hc"
    assert before["/admin/napix/health"]["dc_window"]["status"] == "unknown"
    assert before["/admin/data-load"]["allowance"]["dc"]["window_status"] == "unknown"
    assert before["/admin/data-load"]["allowance"]["dc"]["hourly_limit"] is None
    with (
        world.Session() as s
    ):  # District Court rows with a precise reset of their own, and an Overview reading (a District Court one)
        dc_anchor = now - timedelta(minutes=20)
        _row(s, DC, dc_anchor - timedelta(seconds=10), 5)
        _row(s, DC, dc_anchor, 999)
        _row(s, DC, now - timedelta(minutes=1), 998)
        _row(s, OVERVIEW, now - timedelta(seconds=40), 999)
        s.commit()
    after = read()
    # the High Court figures are equal with and without District Court rows
    assert _drop_clock(after["/admin/data-load"]["allowance"]) == _drop_clock(
        before["/admin/data-load"]["allowance"]
    )
    assert _drop_clock(after["/admin/data-load/pulse"]["window"]) == _drop_clock(
        before["/admin/data-load/pulse"]["window"]
    )
    for path in ("/admin/napix/health", "/admin/system-health"):
        assert _drop_clock(after[path]["window"]) == _drop_clock(before[path]["window"]), path
    assert after["/admin/napix/health"]["window"]["remaining"] == 640
    # the District Court block counts its own
    dc = after["/admin/data-load"]["allowance"]["dc"]
    assert (dc["window_status"], dc["remaining"], dc["used"], dc["hourly_limit"]) == ("current", 999, 3, 1000)
    assert dc["search_floor"] == api.settings.napix_dc_search_floor
    pulse_dc = after["/admin/data-load/pulse"]["dc_window"]
    assert (pulse_dc["family"], pulse_dc["remaining"], pulse_dc["used"]) == ("dc", 999, 3)
    for path in ("/admin/napix/health", "/admin/system-health"):
        w = after[path]["dc_window"]
        assert (w["family"], w["status"], w["remaining"], w["calls"]) == ("dc", "current", 999, 3), path
        assert "reserve" not in w and "live_reserve" not in w
        assert [(r["previous_remaining"], r["remaining"]) for r in w["recent_resets"]] == [(5, 999)]
    # today's calls are every call; `by_court` adds up to them
    today = after["/admin/napix/health"]["today"]
    assert today["calls"] == sum(today["by_court"].values())
    day_start = ist_midnight(today_ist(now))  # rows before the IST midnight are not today's
    dc_times = (
        dc_anchor - timedelta(seconds=10),
        dc_anchor,
        now - timedelta(minutes=1),
        now - timedelta(seconds=40),  # the Overview call (row 302)
    )
    assert today["by_court"]["dc"] == sum(1 for t in dc_times if t >= day_start)
    assert today["by_court"]["none"] == 0
    assert after["/admin/napix/health"]["by_user"]["dc_window"] == []


# ------------------------------------------------------------------------------------------------ the metric


def test_ops_metrics_window_remaining_family_label(session):
    now = datetime.now(UTC)
    _row(session, HC, now - timedelta(seconds=30), 640)
    _row(session, OVERVIEW, now - timedelta(seconds=20), 999)
    session.flush()
    samples, _ = ops_metrics.collect_database(session, SETTINGS, now)
    by_family = {s.labels.get("family"): s.value for s in samples if s.name == "aslms_napix_window_remaining"}
    assert set(by_family) == {"hc", "dc"}
    assert by_family["hc"] == 640
    assert by_family["dc"] == 999  # the Overview reading is a District Court reading (row 302)
