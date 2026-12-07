"""The District Court masters (design `manual-case-entry`, round 2, row 294 `courts-and-forums`, "Tests",
`test_dc_master_sync_scripted`): the state and district masters by exact name, one `courts` row per establishment with
`ref_code = est_code`, a code collision reported and skipped, an establishment listed under two districts kept where it
was first listed, deactivation of one no longer listed, the case-type masters, the runner's queue chain through the
scripted gateway (District Court paths only, no High Court window change) and the weekly enqueue. No live call."""

from __future__ import annotations

import asyncio

import sqlalchemy as sa

from aslms.core.config import Settings
from aslms.domain.courts import (
    CaseType,
    CaseTypeSource,
    Court,
    District,
    MasterKind,
    MasterSyncRun,
    NapixFamily,
)
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, FetchStatus
from aslms.domain.org import Office
from aslms.domain.reference import OfficeKind
from aslms.integration.napix.hc import rows_of
from aslms.services import masters, queue, schedules
from aslms.services.napix_store import NapixRecorder
from aslms.services.runner import QueueRunner
from aslms.services.storage import LocalStore
from tests.db.conftest import router, sample

KAMRUP_METRO = "dc/dc_court_complex_kamrup_metro_2026-11-03.json"
MAJULI = "dc/dc_court_complex_majuli_2026-11-03.json"


def _office(s, code: str) -> Office:
    goa = s.scalar(sa.select(Office).where(Office.code == "GOA"))
    o = Office(
        code=code, name=f"Office {code}", kind=OfficeKind.DEPARTMENT, parent_id=goa.id, path=f"GOA/{code}"
    )
    s.add(o)
    s.flush()
    return o


def _places(s, rep):
    state = masters.assam(s)
    assert masters.sync_dc_state_master(s, rows_of(sample("dc/dc_state_2026-11-03.json")), state, rep) == 18
    districts = masters.sync_dc_district_master(
        s, rows_of(sample("dc/dc_district_2026-11-03.json")), state, rep
    )
    return state, districts


def test_ref_code_for_dc_is_est_code_and_collisions_skipped(clean_db):
    with clean_db() as s:
        rep = masters.MasterReport()
        state, districts = _places(s, rep)
        assert state.dc_state_code == 18 and len(districts) == 34
        # exact names only: Majuli matches, "Kamrup Metro" is not "Kamrup Metropolitan" / "Kamrup(M)"
        majuli = s.scalar(sa.select(District).where(District.name == "Majuli"))
        metro = s.scalar(sa.select(District).where(District.name == "Kamrup Metropolitan"))
        assert (majuli.dc_dist_code, majuli.dc_dist_name) == (706, "Majuli")
        assert metro.dc_dist_code is None
        assert any("Kamrup Metro (322)" in e and "South Salmara (707)" in e for e in rep.errors)
        _office(s, "ASKM07")  # an office holding an establishment's code
        ests = masters.sync_dc_court_complexes(s, sample(KAMRUP_METRO), 322, "Kamrup Metro", rep)
        assert len(ests) == 11 and "ASKM07" not in ests
        assert any(e.startswith("establishment ASKM07") and "office code" in e for e in rep.errors)
        courts = s.scalars(sa.select(Court).where(Court.napix_family == NapixFamily.DC)).all()
        assert len(courts) == 11
        for c in courts:
            assert c.ref_code == c.est_code and c.court_level.value == "dc" and c.dc_dist_code == 322
            assert (
                c.district_id is None and c.dc_dist_name == "Kamrup Metro"
            )  # unmatched: kept on the court only
        askm01 = s.scalar(sa.select(Court).where(Court.est_code == "ASKM01"))
        assert askm01.court_complex_name and askm01.name
        mj = masters.sync_dc_court_complexes(s, sample(MAJULI), 706, "Majuli", rep)
        assert mj == ["ASJR06", "ASMJ01", "ASMJ02", "ASMJ03", "ASMJ04"]
        assert s.scalar(sa.select(Court).where(Court.est_code == "ASMJ01")).district_id == majuli.id
        assert rep.counts["dc_court_complex"]["collisions"] == 1
        s.rollback()


def test_also_listed_kept_and_unlisted_deactivated(clean_db):
    with clean_db() as s:
        rep = masters.MasterReport()
        _places(s, rep)
        masters.sync_dc_court_complexes(s, sample(MAJULI), 706, "Majuli", rep)
        jorhat = {
            "complex1": {
                "court_complex_name": "X",
                "establishment1": {"est_code": "ASJR06", "court_est_name": "CJM"},
            }
        }
        assert masters.sync_dc_court_complexes(s, jorhat, 312, "Jorhat", rep) == []
        asjr06 = s.scalar(sa.select(Court).where(Court.est_code == "ASJR06"))
        assert asjr06.dc_dist_code == 706 and asjr06.is_active
        assert any("ASJR06 is also listed under district 312" in e for e in rep.errors)
        fewer = sample(MAJULI)
        del fewer["complex1"]["establishment5"]  # ASMJ04 no longer listed
        masters.sync_dc_court_complexes(s, fewer, 706, "Majuli", rep)
        gone = s.scalar(sa.select(Court).where(Court.est_code == "ASMJ04"))
        assert not gone.is_active and gone.deactivated_at is not None  # deactivated, never deleted
        masters.sync_dc_court_complexes(s, sample(MAJULI), 706, "Majuli", rep)
        assert gone.is_active and gone.deactivated_at is None
        runs = s.scalars(sa.select(MasterSyncRun.master)).all()
        assert runs.count(MasterKind.DC_COURT_COMPLEX) == 4 and MasterKind.DC_STATE in runs
        s.rollback()


def test_dc_case_type_master(clean_db):
    with clean_db() as s:
        rep = masters.MasterReport()
        _places(s, rep)
        masters.sync_dc_court_complexes(s, sample(KAMRUP_METRO), 322, "Kamrup Metro", rep)
        court = s.scalar(sa.select(Court).where(Court.est_code == "ASKM01"))
        rows = rows_of(sample("dc/dc_casetype_ASKM01_2026-12-06.json"))
        masters.sync_case_type_master(s, rows, court, rep, master=MasterKind.DC_CASE_TYPE)
        types = s.scalars(sa.select(CaseType).where(CaseType.court_id == court.id)).all()
        assert len(types) == len(rows) and {t.source for t in types} == {CaseTypeSource.NAPIX}
        assert all(t.case_type_code is not None for t in types)
        assert rep.counts["dc_case_type"]["inserted"] == len(rows)
        # a second read changes nothing; a type that leaves the master is deactivated
        masters.sync_case_type_master(s, rows[1:], court, rep, master=MasterKind.DC_CASE_TYPE)
        first = s.scalar(
            sa.select(CaseType).where(
                CaseType.court_id == court.id, CaseType.case_type_code == int(rows[0]["case_type"])
            )
        )
        assert not first.is_active
        s.rollback()


# ------------------------------------------------------------------------------------------------ the runner chain


def _dc_router(gw):
    fallback = router(gw)
    small_districts = {"district": {"district1": {"dist_code": 706, "dist_name": "Majuli"}}}

    def handle(path, q, request):
        if path == "dc-state-api/state":
            return gw.envelope(sample("dc/dc_state_2026-11-03.json"))
        if path == "dc-district-api/district":
            return gw.envelope(small_districts)
        if path == "dc-court-complex-api/courtComplex":
            return gw.envelope(sample(MAJULI))
        if path == "dc-casetype-master-api/casetypeMaster":
            return gw.envelope(sample("dc/dc_casetype_ASJR06_2026-12-06.json"))
        return fallback(path, q, request)

    return handle


def test_runner_dc_masters_chain(clean_db, napix, tmp_path):
    gw, client, hc = napix
    gw.responses = [_dc_router(gw)] * 1000
    with clean_db() as s:
        out = schedules.enqueue_dc_masters(s, Settings(_env_file=None))
        s.commit()
    assert out == {"dc_states": 1, "hc_case_types": 3}
    recorder = NapixRecorder()
    client.on_call = recorder.on_call
    settings = Settings(
        _env_file=None,
        storage_dir=str(tmp_path / "store"),
        causelist_dir=str(tmp_path / "lists"),
        napix_rate_reserve=0,
        napix_live_reserve=0,
        napix_search_floor=0,
    )

    async def go():
        async with client:
            runner = QueueRunner(
                clean_db,
                hc,
                settings=settings,
                store=LocalStore(settings.storage_dir),
                causelist_dir=tmp_path / "lists",
                recorder=recorder,
                reserve=0,
            )
            return await runner.run(kinds=[FetchKind.MASTERS])

    rep = asyncio.run(go())
    assert rep.failed == 0, rep.items
    paths = [c["path"] for c in gw.seen]
    dc_paths = [p for p in paths if p.startswith("dc-")]
    # state, district, one complex, five case-type masters; and three High Court case-type masters
    assert len(dc_paths) == 8 and dc_paths[:3] == [
        "dc-state-api/state",
        "dc-district-api/district",
        "dc-court-complex-api/courtComplex",
    ]
    assert paths.count("hc-case-type-master-api/casetypemaster") == 3
    with clean_db() as s:
        rows = s.scalars(sa.select(FetchQueueItem).where(FetchQueueItem.kind == FetchKind.MASTERS)).all()
        refs = {r.ref: r for r in rows}
        assert {r.status for r in rows} == {FetchStatus.DONE}
        assert (
            "dc_complexes:706" in refs and "dc_case_types:ASMJ01" in refs and "hc_case_types:GAHC04" in refs
        )
        spawned = refs["dc_case_types:ASMJ01"]
        assert spawned.priority == queue.PRIORITY["masters_dc"] and spawned.lane == FetchLane.DAILY
        assert spawned.requested_by is None
        courts = s.scalars(sa.select(Court).where(Court.napix_family == NapixFamily.DC)).all()
        assert sorted(c.est_code for c in courts) == ["ASJR06", "ASMJ01", "ASMJ02", "ASMJ03", "ASMJ04"]
        for c in courts:
            assert (
                s.scalar(sa.select(sa.func.count()).select_from(CaseType).where(CaseType.court_id == c.id))
                > 0
            )
        seat = s.scalar(sa.select(Court).where(Court.est_code == "GAHC03"))
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(CaseType).where(CaseType.court_id == seat.id)) > 0
        )


def test_dc_rows_wait_when_the_dc_window_is_low(clean_db):
    with clean_db() as s:
        queue.enqueue(s, FetchKind.MASTERS, masters.DC_STATES, queue.PRIORITY["masters_dc"])
        queue.enqueue(s, FetchKind.MASTERS, "all", queue.PRIORITY["masters"])
        s.commit()
        assert queue.has_runnable(s, exclude_dc=True)
        first = queue.claim(s, exclude_dc=True)
        assert first is not None and first.ref == "all"
        assert queue.claim(s, exclude_dc=True) is None  # the District Court row waits
        assert queue.claim(s).ref == masters.DC_STATES
        s.rollback()


def test_dc_dry_run_plan_makes_no_call(clean_db):
    with clean_db() as s:
        plan = masters.dc_plan(s)
        assert plan["districts_known"] == 0 and plan["establishments_known"] == 0
        assert plan["calls_if_known_lists_hold"] == 2
        rep = masters.MasterReport()
        _places(s, rep)
        masters.sync_dc_court_complexes(s, sample(MAJULI), 706, "Majuli", rep)
        plan = masters.dc_plan(s)
        assert plan["establishments_known"] == 5 and plan["establishments_without_case_types"] == 5
        s.rollback()
