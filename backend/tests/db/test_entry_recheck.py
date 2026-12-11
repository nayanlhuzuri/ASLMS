"""Cases entered by hand, round 4 (design `manual-case-entry`, backlog row 296 `manual-case-recheck`): the re-check
ladder through the entry's court family (one search, a link candidate and its alert, never a case row), the family
caps, the pipeline's candidate and the hold-back (out of the pool, no engine recommendation, claim refused), This Is
Our Case (the CNR adopted and the dossier overwriting the typed values; an unowned court row merged in reverse; an
owned one listed for review), Not Our Case (the CNR never proposed again), Edit Entry resetting the ladder, the 07:30
"Enter What Happened" reminder, and the District Court routing of dossier, status and re-check rows to the District
Court client and window (never the High Court's). Every gateway is scripted; no test sets the master switch."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa

from aslms.core import clock
from aslms.core.config import Settings
from aslms.domain.alerts import Alert, NextDate, NextDateSource
from aslms.domain.cases import Case, CaseStatus, FirstSeenSource
from aslms.domain.entries import (
    CaseEntry,
    CaseEntryMatch,
    CaseEntryState,
    CaseEntryVersion,
    EntryMatchSource,
    EntryMatchStatus,
)
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, JobRun, NapixCallLog
from aslms.domain.ownership import (
    CaseOwnership,
    OwnershipRole,
    OwnershipStatus,
    Recommendation,
    RecommendationStatus,
    ScoreBand,
)
from aslms.domain.reference import AlertKind
from aslms.integration.napix.dc import NapixDistrictCourt
from aslms.services import (
    case_dedupe,
    case_entry,
    court_search,
    entry_recheck,
    hearing_reminders,
    matching,
    ownership,
    queue,
    tracking,
)
from aslms.services.napix_store import NapixRecorder
from aslms.services.runner import QueueRunner
from aslms.services.storage import LocalStore
from aslms.services.visibility import in_pool
from aslms.services.workflow_common import WorkflowError, primary_owner, today_ist
from tests.db.test_case_entry import DC_CNR, _audits, _dc, _hc_type, _lookup, _save, _values
from tests.db.world import make_case

HC_CNR = "GAHC010043222026"


@pytest.fixture()
def settings():
    return Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        redis_url=None,
    )


def _dc_manual(s, world, settings, number=49, year=2023, court=None, ct=None):
    """A District Court case saved by hand while the court is switched off (the lookup answers `unavailable`)."""
    if court is None:
        court, ct = _dc(s)
    body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": number, "year": year}
    row = _lookup(s, world, "edu_off1", body, settings)
    assert row.outcome.value == "unavailable"
    result = _save(s, world, "edu_off1", row, _values(court, ct, number, year), settings, confirm=False)
    return court, ct, result.entry, result.case


def _hc_manual(s, world, settings, number=4322, year=2026):
    court, ct = _hc_type(s)
    body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": number, "year": year}
    row = _lookup(s, world, "edu_off1", body, settings)
    assert row.outcome.value == "unavailable"
    result = _save(s, world, "edu_off1", row, _values(court, ct, number, year), settings, confirm=False)
    return court, ct, result.entry, result.case


def _recheck(s, napix, entry, settings, now=None):
    gw, client, hc = napix

    async def go():
        async with client:
            dc = NapixDistrictCourt(client, "18")
            return await entry_recheck.recheck(s, hc, dc, str(entry.id), settings, now=now)

    return asyncio.run(go())


def _court_row(s, court, number=4322, year=2026, cnr=HC_CNR) -> Case:
    """A court row the pipeline stores from a search answer (its duplicate rules run inline)."""
    report = court_search.store_search_rows(
        s,
        court,
        [{"cino": cnr, "type_name": "WP(C)", "reg_no": number, "reg_year": year, "case_type_id": 111}],
    )
    (found,) = report.cases
    return found


def _matches(s, entry) -> list[CaseEntryMatch]:
    return list(
        s.scalars(
            sa.select(CaseEntryMatch)
            .where(CaseEntryMatch.entry_id == entry.id)
            .order_by(CaseEntryMatch.created_at)
            .execution_options(populate_existing=True)
        ).all()
    )


def _count(s, model) -> int:
    return int(s.scalar(sa.select(sa.func.count()).select_from(model)) or 0)


# ------------------------------------------------------------------------------------------------ the ladder


def test_recheck_finds_and_alerts_no_case_row_created(world, settings, napix):
    gw = napix[0]
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        cases_before = _count(s, Case)
        now = datetime.now(UTC)
        out, skipped = _recheck(s, napix, entry, settings, now=now)
        assert not skipped and out["outcome"] == "found" and out["cnr"] == DC_CNR and out["calls"] == 1
        assert [c["path"] for c in gw.seen] == ["dc-case-number-api/caseSearch"]
        assert _count(s, Case) == cases_before  # a candidate, never a case row
        (match,) = _matches(s, entry)
        assert match.status == EntryMatchStatus.OPEN and match.found_by == EntryMatchSource.RECHECK
        assert match.court_case_id is None and match.summary["pet_name"] == "Elu Phukan"
        alert = s.get(Alert, match.alert_id)
        assert alert.kind == AlertKind.ENTRY_MATCH and alert.case_id == case.id
        audit = _audits(s, "case.search_court")[-1]
        assert audit.after["via"] == "recheck" and audit.after["outcome"] == "ok"
        assert audit.after["request"]["est_code"] == "ASKM01"
        s.refresh(entry)
        assert entry.state == CaseEntryState.MANUAL and entry.recheck_count == 1
        assert entry.last_recheck_outcome == "found" and entry.recheck_next_at == now + timedelta(days=1)
        assert case.cnr is None  # nothing adopted until the holder confirms

        # while the candidate is open the ladder waits: no call, and the entry is not due
        out, skipped = _recheck(s, napix, entry, settings)
        assert skipped and out["skipped"] == "candidate open" and len(gw.seen) == 1
        due = entry_recheck.due_counts(s, now + timedelta(days=30))
        assert due == {"hc": 0, "dc": 0}
        s.rollback()


def test_next_rung_daily_then_weekly():
    now = datetime(2026, 12, 9, 6, 0, tzinfo=UTC)
    today = clock.today_ist(now)
    assert entry_recheck.next_rung(today + timedelta(days=2), now, 7) == now + timedelta(days=1)
    assert entry_recheck.next_rung(today, now, 7) == now + timedelta(days=7)
    assert entry_recheck.next_rung(None, now, 7) == now + timedelta(days=7)


def test_recheck_respects_family_window_and_caps(world, settings):
    with world.Session() as s:
        court, ct, dc1, _ = _dc_manual(s, world, settings, number=49)
        _court, _ct, dc2, _ = _dc_manual(s, world, settings, number=50, court=court, ct=ct)
        _hc_court, _hc_ct, hc1, _ = _hc_manual(s, world, settings)
        past = datetime.now(UTC) - timedelta(hours=1)
        for e in (dc1, dc2, hc1):
            e.recheck_next_at = past
        s.flush()
        s.execute(sa.delete(FetchQueueItem).where(FetchQueueItem.kind == FetchKind.ENTRY_RECHECK))
        cfg = Settings(
            _env_file=None,
            redis_url=None,
            entry_recheck_daily_max_hc=0,
            entry_recheck_daily_max_dc=1,
        )
        dry = entry_recheck.enqueue_due(s, cfg, dry_run=True)
        assert dry["dc"]["due"] == 2 and dry["dc"]["queued"] == 1 and len(dry["dc"]["entries"]) == 1
        assert dry["hc"]["due"] == 1 and dry["hc"]["queued"] == 0
        assert _count(s, FetchQueueItem) == 0  # the dry run writes nothing

        counters = entry_recheck.run_job(s, cfg)
        assert counters == {
            "hc_due": 1,
            "hc_cap": 0,
            "hc_queued": 0,
            "dc_due": 2,
            "dc_cap": 1,
            "dc_queued": 1,
        }
        run = s.scalar(sa.select(JobRun).where(JobRun.job == "entry-recheck"))
        assert run is not None and run.counters == counters
        (item,) = s.scalars(sa.select(FetchQueueItem).where(FetchQueueItem.kind == FetchKind.ENTRY_RECHECK))
        assert item.ref == str(dc1.id)  # the oldest due first
        assert item.priority == queue.PRIORITY["entry_recheck"] and item.lane == FetchLane.DAILY
        # a District Court re-check waits while the District Court window is low; a High Court one does not
        assert queue.claim(s, [FetchKind.ENTRY_RECHECK], exclude_dc=True) is None
        entry_recheck.queue_one(s, hc1)
        claimed = queue.claim(s, [FetchKind.ENTRY_RECHECK], exclude_dc=True)
        assert claimed is not None and claimed.ref == str(hc1.id)
        s.rollback()


def test_recheck_ladder_pauses_while_closed(world, settings, napix):
    """Decision 41: the ladder pauses while the case is Closed (no call, not due) and resumes on reopening."""
    from tests.db import closure_support as cs

    gw = napix[0]
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        entry.recheck_next_at = datetime.now(UTC) - timedelta(minutes=5)
        case.status = CaseStatus.DISPOSED
        s.flush()
        assert entry_recheck.due_counts(s, datetime.now(UTC))["dc"] == 1
        cs.close(s, world, "root", case)
        assert entry_recheck.due_counts(s, datetime.now(UTC))["dc"] == 0
        out, skipped = _recheck(s, napix, entry, settings)
        assert skipped and out["skipped"] == "closed" and gw.seen == []
        s.refresh(entry)
        assert entry.recheck_count == 0  # the rung is kept for the reopening
        cs.reopen(s, world, "root", case)
        assert entry_recheck.due_counts(s, datetime.now(UTC))["dc"] == 1
        # an entry with no rung (a forum's, or one linked) is never due
        entry.recheck_next_at = None
        s.flush()
        assert entry_recheck.due_counts(s, datetime.now(UTC)) == {"hc": 0, "dc": 0}
        s.rollback()


# ------------------------------------------------------------------------------------------------ the hold-back


def test_pipeline_court_row_raises_candidate_and_is_held_back(world, settings):
    with world.Session() as s:
        court, ct, entry, manual = _hc_manual(s, world, settings)
        found = _court_row(s, court)
        (match,) = _matches(s, entry)
        assert match.found_by == EntryMatchSource.PIPELINE and match.court_case_id == found.id
        assert match.cnr == HC_CNR and match.status == EntryMatchStatus.OPEN
        assert manual.cnr is None and found.merged_into_case_id is None
        assert entry_recheck.is_held_back(s, found) and entry_recheck.holding_case(s, found).id == manual.id

        # out of the pool
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(Case).where(Case.id == found.id, in_pool())) == 0
        )
        # the engine recommends nothing for it: an open recommendation expires with the reason
        rec = Recommendation(
            case_id=found.id,
            office_id=world.office(s, "HEALTH").id,
            score=0.9,
            band=ScoreBand.HIGH,
        )
        s.add(rec)
        s.flush()
        entry_recheck._rescore(s, [found.id])
        s.refresh(rec)
        assert rec.status == RecommendationStatus.EXPIRED and rec.reason == matching.HELD_BACK_REASON
        # and no department claims it while the candidate is open
        actor, user = world.actor(s, "health_admin")
        with pytest.raises(ownership.OwnershipConflict) as exc:
            ownership.claim(s, actor, user, found, office_code="HEALTH")
        assert exc.value.code == "held_back"
        assert (
            s.scalar(
                sa.select(sa.func.count()).select_from(CaseOwnership).where(CaseOwnership.case_id == found.id)
            )
            == 0
        )
        # the same court row seen again raises nothing more
        assert entry_recheck.candidates_for_court_row(s, found) == 0
        s.rollback()


def test_held_back_court_row_not_offered_for_claim(world, settings):
    """Extra fix round of row 296: the case page's `claimable`, Search's `in_pool` / `claimable`, the cause list's
    pool facts and the dashboard's not-claimed counts follow the pool (`in_pool`), so a held-back court row is not
    offered for a Claim the server then refuses with 409 `held_back`."""
    from aslms.services import case_detail, case_search

    with world.Session() as s:
        court, _ct, entry, _manual = _hc_manual(s, world, settings)
        found = _court_row(s, court)
        assert entry_recheck.is_held_back(s, found)
        user = world.user(s, "health_admin")
        assert case_detail._claimable(s, user, found) is False
        item = case_search.item_for(s, user, found)
        assert (item["in_pool"], item["claimable"]) == (False, False)
        assert [i["in_pool"] for i in case_search.items_for(s, user, [found])] == [False]

        # the candidate no longer open (here superseded): the row is back in the pool and offered again
        assert entry_recheck.supersede_open(s, entry, "test: the entry's number was corrected") == 1
        assert case_detail._claimable(s, user, found) is True
        assert case_search.item_for(s, user, found)["in_pool"] is True
        s.rollback()


# ------------------------------------------------------------------------------------------------ This Is Our Case


def test_confirm_adopts_cnr_and_dossier_overwrites(world, settings, napix):
    gw, client, hc = napix
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        ref_no = case.ref_no
        owner_before = primary_owner(s, case)
        _recheck(s, napix, entry, settings)
        (match,) = _matches(s, entry)
        actor, user = world.actor(s, "health_off")
        from aslms.services.visibility import NotVisibleCase

        with pytest.raises(NotVisibleCase):
            entry_recheck.confirm(s, actor, user, case, match.id)
        actor, user = world.actor(s, "edu_off1")
        decided = entry_recheck.confirm(s, actor, user, case, match.id)
        assert decided.status == EntryMatchStatus.CONFIRMED and decided.result == entry_recheck.LINKED
        assert case.cnr == DC_CNR and case.ref_no == ref_no and case.is_provisional
        s.refresh(entry)
        assert entry.recheck_next_at is None and entry.state == CaseEntryState.MANUAL
        item = s.scalar(
            sa.select(FetchQueueItem).where(
                FetchQueueItem.kind == FetchKind.DOSSIER, FetchQueueItem.ref == DC_CNR
            )
        )
        assert item is not None and item.lane == FetchLane.REQUEST and item.requested_by == user.id
        assert s.get(Alert, match.alert_id).status.value == "done"
        audit = _audits(s, "case_entry.match_confirmed")[-1]
        assert audit.after["result"] == "linked" and audit.after["dossier_queued"] is True
        with pytest.raises(WorkflowError) as exc:
            entry_recheck.confirm(s, actor, user, case, match.id)
        assert exc.value.code == "decided"

        # the dossier arrives through the District Court client: the court's values overwrite the typed ones
        async def go():
            async with client:
                dc = NapixDistrictCourt(client, "18")
                return await court_search.fetch_dossier(s, dc, court, DC_CNR, source=FirstSeenSource.SEARCH)

        fetched = asyncio.run(go())
        assert fetched.case.id == case.id and gw.seen[-1]["path"] == "dc-cnr-api/cnr"
        s.refresh(case)
        s.refresh(entry)
        assert case.ref_no == ref_no and not case.is_provisional
        assert "Elu Phukan" in (case.petitioner_summary or "")
        assert entry.state == CaseEntryState.COURT and entry.linked_by_user_id == user.id
        last = s.scalar(
            sa.select(CaseEntryVersion)
            .where(CaseEntryVersion.entry_id == entry.id)
            .order_by(CaseEntryVersion.version.desc())
            .limit(1)
        )
        assert last.kind.value == "court_linked" and last.values["number"] == 49
        assert _audits(s, "case_entry.linked")[-1].after["cnr"] == DC_CNR
        assert primary_owner(s, case).office_id == owner_before.office_id == world.office(s, "EDU").id
        # the link completes once
        assert entry_recheck.on_dossier_applied(s, case) is False
        s.rollback()


def test_confirm_merges_unowned_court_row(world, settings):
    with world.Session() as s:
        court, ct, entry, manual = _hc_manual(s, world, settings)
        found = _court_row(s, court)
        (match,) = _matches(s, entry)
        actor, user = world.actor(s, "edu_off1")
        decided = entry_recheck.confirm(s, actor, user, manual, match.id)
        assert decided.result == entry_recheck.MERGED
        s.refresh(found)
        s.refresh(manual)
        assert found.merged_into_case_id == manual.id and found.cnr is None
        assert manual.cnr == HC_CNR and manual.first_seen_source == FirstSeenSource.MANUAL
        assert not entry_recheck.is_held_back(s, found) and not entry_recheck.is_held_back(s, manual)
        assert s.scalar(
            sa.select(FetchQueueItem.id).where(
                FetchQueueItem.kind == FetchKind.DOSSIER, FetchQueueItem.ref == HC_CNR
            )
        )
        merged = _audits(s, "case.merged")[-1]
        assert merged.case_id in (manual.id, found.id)
        assert _audits(s, "case_entry.match_confirmed")[-1].after["court_case_ref_no"] == found.ref_no
        s.rollback()


def test_confirm_owned_court_row_lists_duplicate(world, settings):
    with world.Session() as s:
        court, ct, entry, manual = _hc_manual(s, world, settings)
        found = make_case(s, cnr=HC_CNR, case_no="WP(C)/4322/2026")
        s.add(
            CaseOwnership(
                case_id=found.id,
                office_id=world.office(s, "HEALTH").id,
                role=OwnershipRole.PRIMARY,
                status=OwnershipStatus.ACTIVE,
            )
        )
        s.flush()
        match = entry_recheck.raise_candidate(
            s,
            entry,
            manual,
            cnr=HC_CNR,
            found_by=EntryMatchSource.PIPELINE,
            summary={"cino": HC_CNR},
            court_case=found,
        )
        actor, user = world.actor(s, "edu_off1")
        decided = entry_recheck.confirm(s, actor, user, manual, match.id)
        assert decided.result == entry_recheck.HELD_ELSEWHERE
        s.refresh(found)
        s.refresh(manual)
        assert found.cnr == HC_CNR and found.merged_into_case_id is None  # nothing moved
        assert manual.cnr is None
        after = _audits(s, "case_entry.match_confirmed")[-1].after
        assert after["holder"]["code"] == "HEALTH" and after["court_case_ref_no"] == found.ref_no
        assert s.scalar(
            sa.text("SELECT 1 FROM source_failures WHERE kind = :k AND ref = :r AND resolved_at IS NULL"),
            {"k": case_dedupe.FAILURE_KIND, "r": f"{manual.id}|{found.id}"},
        )
        assert not s.scalar(
            sa.select(FetchQueueItem.id).where(
                FetchQueueItem.kind == FetchKind.DOSSIER, FetchQueueItem.ref == HC_CNR
            )
        )
        s.rollback()


# ------------------------------------------------------------------------------------------------ Not Our Case


def test_reject_never_reproposes_cnr(world, settings, napix):
    gw = napix[0]
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        _recheck(s, napix, entry, settings)
        (match,) = _matches(s, entry)
        actor, user = world.actor(s, "edu_off1")
        with pytest.raises(WorkflowError) as exc:
            entry_recheck.reject(s, actor, user, case, match.id, remark="no")
        assert exc.value.code == "bad_field"
        decided = entry_recheck.reject(s, actor, user, case, match.id, remark="Different parties")
        assert decided.status == EntryMatchStatus.REJECTED and decided.decision_remark == "Different parties"
        assert s.get(Alert, match.alert_id).status.value == "done"
        assert _audits(s, "case_entry.match_rejected")[-1].after == {
            "cnr": DC_CNR,
            "remark": "Different parties",
        }
        # the ladder goes on; the court answers the same CNR, which is never proposed again
        out, skipped = _recheck(s, napix, entry, settings)
        assert not skipped and out["outcome"] == "not_found" and len(gw.seen) == 2
        assert (
            entry_recheck.raise_candidate(
                s, entry, case, cnr=DC_CNR, found_by=EntryMatchSource.PIPELINE, summary={}
            )
            is None
        )
        assert len(_matches(s, entry)) == 1
        s.refresh(entry)
        assert entry.recheck_count == 2 and entry.state == CaseEntryState.MANUAL
        s.rollback()


def test_edit_entry_number_resets_the_ladder_and_supersedes_the_candidate(world, settings, napix):
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        _recheck(s, napix, entry, settings)
        (match,) = _matches(s, entry)
        actor, user = world.actor(s, "edu_off1")
        before = datetime.now(UTC)
        case_entry.correct(s, actor, user, case, changes={"number": 50}, reason="Wrong number typed")
        (match,) = _matches(s, entry)
        assert match.status == EntryMatchStatus.SUPERSEDED
        assert s.get(Alert, match.alert_id).status.value == "expired"
        s.refresh(entry)
        assert timedelta(hours=23) < entry.recheck_next_at - before < timedelta(hours=25)
        assert entry.recheck_daily_until == today_ist() + timedelta(days=settings.entry_recheck_daily_days)
        s.rollback()


# ------------------------------------------------------------------------------------------------ the reminder


def test_hearing_update_due_raised_and_closed(world, settings):
    from tests.db.test_case_entry import _manual

    with world.Session() as s:
        court, ct, result = _manual(s, world, settings, number=41)
        case = result.case
        passed = today_ist() - timedelta(days=2)
        assert hearing_reminders.raise_due(s)["due"] == 0  # the entered date is still ahead
        s.execute(
            sa.update(NextDate)
            .where(NextDate.case_id == case.id, NextDate.source == NextDateSource.MANUAL)
            .values(next_date=passed)
        )
        case.next_hearing_on = passed
        s.flush()
        counters = hearing_reminders.raise_due(s)
        assert counters["due"] == 1 and counters["raised"] == 1
        alert = s.scalar(
            sa.select(Alert).where(Alert.case_id == case.id, Alert.kind == AlertKind.HEARING_UPDATE_DUE)
        )
        assert alert.dedupe_key == hearing_reminders.key_of(case.id, passed)
        assert alert.data == {"hearing_date": passed.isoformat()}
        assert hearing_reminders.raise_due(s)["raised"] == 0  # one alert per case and date

        actor, user = world.actor(s, "edu_off1")
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": passed,
                "what_happened": "Adjourned",
                "outcome": "adjourned",
                "next_date": today_ist() + timedelta(days=14),
                "next_purpose": "Hearing",
            },
        )
        s.refresh(alert)
        assert alert.status.value == "done"
        assert hearing_reminders.raise_due(s)["due"] == 0
        counters = hearing_reminders.run_job(s)
        assert counters["due"] == 0
        assert s.scalar(sa.select(JobRun).where(JobRun.job == "hearing-update-reminders")) is not None
        s.rollback()


# ------------------------------------------------------------------------------------------------ District Court routing


def test_dc_refs_routed_to_dc_client(world, settings):
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        held = make_case(s, cnr="GAHC010000012026")
        assert QueueRunner.family_of(s, DC_CNR) == "dc"
        assert QueueRunner.family_of(s, f"{DC_CNR}|1|2026-11-03") == "dc"
        assert QueueRunner.family_of(s, held.cnr) == "hc"
        assert QueueRunner.family_of(s, "GAHC01|WP(C)/1/2026") == "hc"
        s.execute(sa.delete(FetchQueueItem))
        queue.enqueue(s, FetchKind.DOSSIER, DC_CNR, 60)
        queue.enqueue(s, FetchKind.ORDER_PDF, f"{DC_CNR}|1|2026-11-03", 60)
        queue.enqueue(s, FetchKind.STATUS_BATCH, f"dc:{today_ist().isoformat()}:0", 60)
        entry_recheck.queue_one(s, entry)
        queue.enqueue(s, FetchKind.DOSSIER, held.cnr, 70)
        queue.enqueue(s, FetchKind.STATUS_BATCH, f"{today_ist().isoformat()}:0", 70)
        kinds = [FetchKind.DOSSIER, FetchKind.ORDER_PDF, FetchKind.STATUS_BATCH, FetchKind.ENTRY_RECHECK]
        claimed = []
        while (item := queue.claim(s, kinds, exclude_dc=True)) is not None:
            claimed.append(item.ref)
        assert sorted(claimed) == sorted([held.cnr, f"{today_ist().isoformat()}:0"])
        assert tracking.batch_family(f"dc:{today_ist().isoformat()}:0") == "dc"
        assert tracking.batch_family(f"{today_ist().isoformat()}:0") == "hc"
        s.rollback()


def test_rolling_refresh_dc_branch_cap(world, settings):
    from aslms.domain.courts import Court

    with world.Session() as s:
        court, _ct = _dc(s)
        old = datetime.now(UTC) - timedelta(days=20)
        dc_cases = []
        for i in range(3):
            c = make_case(s, cnr=f"ASKM01{i:06d}2023")
            c.court_id = court.id
            c.last_full_refresh_at = old
            dc_cases.append(c)
        hc_case = make_case(s)
        hc_case.last_full_refresh_at = old
        s.flush()
        s.execute(sa.delete(FetchQueueItem))
        cfg = Settings(
            _env_file=None,
            redis_url=None,
            rolling_refresh_daily_max=100,
            rolling_refresh_daily_max_dc=1,
        )
        out = tracking.enqueue_nightly_refresh(s, settings=cfg)
        assert out["eligible"] == 1 and out["queued"] == 1
        assert out["dc"]["eligible"] == 3 and out["dc"]["cap"] == 1 and out["dc"]["queued"] == 1
        refs = set(s.scalars(sa.select(FetchQueueItem.ref).where(FetchQueueItem.kind == FetchKind.DOSSIER)))
        assert hc_case.cnr in refs and len(refs) == 2
        assert len(refs & {c.cnr for c in dc_cases}) == 1
        # the District Court rows wait on the District Court window, the High Court row does not
        item = queue.claim(s, [FetchKind.DOSSIER], exclude_dc=True)
        assert item.ref == hc_case.cnr and queue.claim(s, [FetchKind.DOSSIER], exclude_dc=True) is None
        assert s.get(Court, court.id).napix_family.value == "dc"
        # the status batches: one per family
        s.execute(sa.delete(FetchQueueItem))
        assert tracking.enqueue_status_batches(s) == 2
        assert tracking.non_disposed_cnrs(s, family="dc") == sorted(c.cnr for c in dc_cases)
        assert hc_case.cnr in tracking.non_disposed_cnrs(s)
        s.rollback()


def test_dc_call_never_moves_hc_window(world, settings, napix, tmp_path):
    """The re-check, the dossier and the status batch of a District Court case go through the runner to the District
    Court client: every call is a `dc-` call, and only the District Court allowance moves."""
    gw, client, hc = napix
    from tests.db.conftest import router

    base = router(gw)

    def handle(path, q, request):
        resp = base(path, q, request)
        if path.startswith("dc-"):
            resp.headers.update({"X-RateLimit-Limit": "1000", "X-RateLimit-Remaining": "777"})
        return resp

    gw.responses = [handle] * 1000
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        entry_id, case_id = entry.id, case.id
        s.execute(sa.delete(FetchQueueItem))
        entry_recheck.queue_one(s, entry)
        s.commit()
    recorder = NapixRecorder()
    client.on_call = recorder.on_call
    cfg = Settings(
        _env_file=None,
        redis_url=None,
        storage_dir=str(tmp_path / "store"),
        causelist_dir=str(tmp_path / "lists"),
        napix_rate_reserve=0,
        napix_live_reserve=0,
        napix_search_floor=0,
    )

    def run(kinds):
        async def go():
            async with client:
                runner = QueueRunner(
                    world.Session,
                    hc,
                    settings=cfg,
                    store=LocalStore(cfg.storage_dir),
                    causelist_dir=tmp_path / "lists",
                    recorder=recorder,
                    reserve=0,
                )
                return await runner.run(kinds=kinds)

        return asyncio.run(go())

    rep = run([FetchKind.ENTRY_RECHECK])
    assert rep.failed == 0, rep.items
    with world.Session() as s:
        entry = s.get(CaseEntry, entry_id)
        (match,) = _matches(s, entry)
        actor, user = world.actor(s, "edu_off1")
        entry_recheck.confirm(s, actor, user, s.get(Case, case_id), match.id)
        s.commit()
    rep = run([FetchKind.DOSSIER])
    assert rep.failed == 0, rep.items
    with world.Session() as s:
        assert s.get(CaseEntry, entry_id).state == CaseEntryState.COURT
        s.execute(sa.delete(FetchQueueItem))
        assert tracking.enqueue_status_batches(s) == 1
        s.commit()
    rep = run([FetchKind.STATUS_BATCH])
    assert rep.failed == 0, rep.items

    paths = [c["path"] for c in gw.seen]
    court_paths = [p for p in paths if p != "hc-bench-master-api/bench"]  # the High Court window probe
    assert court_paths == [
        "dc-case-number-api/caseSearch",
        "dc-cnr-api/cnr",
        "dc-current-status-api/currentStatus",
    ]
    assert recorder.remaining_of("dc") == 777
    assert recorder.remaining_of("hc") != 777
    with world.Session() as s:
        logged = s.execute(sa.select(NapixCallLog.api, NapixCallLog.rate_limit_remaining)).all()
        assert {api for api, rem in logged if rem == 777} == {
            "dc-case-number-api/caseSearch",
            "dc-cnr-api/cnr",
            "dc-current-status-api/currentStatus",
        }
        assert all(not api.startswith("hc-") for api, rem in logged if rem == 777)


# ------------------------------------------------------------------------------------------------ the API


def test_confirm_and_reject_through_the_api(world, settings, tmp_path):
    from tests.db import docs_support as ds

    with world.Session() as s:
        court, ct, entry, manual = _hc_manual(s, world, settings)
        found = _court_row(s, court)
        (first,) = _matches(s, entry)
        ref, first_id = str(manual.id), first.id
        s.commit()
    api = ds.make_api(world, tmp_path)
    try:
        h = ds.login(api, "edu_off1")
        r = api.get(f"/cases/{ref}/entry", headers=h)
        assert r.status_code == 200, r.text
        (item,) = r.json()["matches"]
        assert item["id"] == str(first_id) and item["status"] == "open" and item["found_by"] == "pipeline"
        assert item["court_case_ref_no"] == found.ref_no and item["cnr"] == HC_CNR

        other = ds.login(api, "health_off")
        for url, body in (
            (f"/cases/{ref}/entry/matches/{first_id}/confirm", {}),
            (f"/cases/{ref}/entry/matches/{first_id}/reject", {"remark": "Not this one"}),
        ):
            assert api.post(url, json=body, headers=other).status_code == 404
            assert api.post(url, json=body).status_code == 401
        r = api.post(f"/cases/{ref}/entry/matches/{uuid4()}/confirm", json={}, headers=h)
        assert r.status_code == 404
        auditor = ds.login(api, "edu_auditor")  # no `cases.enter`
        r = api.post(f"/cases/{ref}/entry/matches/{first_id}/confirm", json={}, headers=auditor)
        assert r.status_code == 403

        r = api.post(f"/cases/{ref}/entry/matches/{first_id}/reject", json={"remark": "x"}, headers=h)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_field"
        r = api.post(
            f"/cases/{ref}/entry/matches/{first_id}/reject", json={"remark": "Different parties"}, headers=h
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "rejected" and r.json()["decision_remark"] == "Different parties"
        r = api.post(f"/cases/{ref}/entry/matches/{first_id}/confirm", json={}, headers=h)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "decided"
    finally:
        api.__exit__(None, None, None)
    with world.Session() as s:
        assert not entry_recheck.is_held_back(s, found.id)
        assert len(_audits(s, "case_entry.match_rejected")) == 1


# ------------------------------------------------------------------------------------------------ the CLI


def test_cli_status_and_recheck(world, settings, monkeypatch):
    """`aslms case-entries status`, `recheck --dry-run` (nothing written), `recheck` and `recheck --entry REF`."""
    from contextlib import contextmanager

    import typer
    from typer.testing import CliRunner

    from aslms.cli import case_entries as cli

    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        entry.recheck_next_at = datetime.now(UTC) - timedelta(minutes=5)
        s.execute(sa.delete(FetchQueueItem))
        entry_id, ref_no = entry.id, case.ref_no
        s.commit()

    @contextmanager
    def scope():
        s = world.Session()
        try:
            yield s
            s.commit()
        finally:
            s.close()

    monkeypatch.setattr(cli, "session_scope", scope)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    app = typer.Typer()
    app.add_typer(cli.case_entries_app, name="case-entries")
    runner = CliRunner()

    r = runner.invoke(app, ["case-entries", "status"])
    assert r.exit_code == 0, r.output
    assert "District Court 1" in r.output and "re-checks due now" in r.output
    r = runner.invoke(app, ["case-entries", "recheck", "--dry-run"])
    assert r.exit_code == 0, r.output
    assert "District Court: due 1, cap 500 a day, would queue 1" in r.output and ref_no in r.output
    with world.Session() as s:
        assert _count(s, FetchQueueItem) == 0
    r = runner.invoke(app, ["case-entries", "recheck"])
    assert r.exit_code == 0 and "District Court: due 1, cap 500 a day, queued 1" in r.output
    r = runner.invoke(app, ["case-entries", "recheck", "--entry", ref_no])
    assert r.exit_code == 0 and f"re-check of entry {entry_id}" in r.output
    with world.Session() as s:
        (item,) = s.scalars(sa.select(FetchQueueItem).where(FetchQueueItem.kind == FetchKind.ENTRY_RECHECK))
        assert item.ref == str(entry_id) and item.priority == queue.PRIORITY["request"]
    r = runner.invoke(app, ["case-entries", "recheck", "--entry", "ASLMS/NONE/CASE/2026/000001"])
    assert r.exit_code == 2


# ------------------------------------------------------------------------------------------------ tester additions


def test_unavailable_save_queues_first_recheck_one_hour_later(world, settings):
    """Decision 21 / round 4: an `unavailable` save is queued as an `entry_recheck` row not before +1 h."""
    with world.Session() as s:
        _court, _ct, entry, _case = _dc_manual(s, world, settings)
        (item,) = s.scalars(
            sa.select(FetchQueueItem).where(
                FetchQueueItem.kind == FetchKind.ENTRY_RECHECK, FetchQueueItem.ref == str(entry.id)
            )
        )
        assert item.lane == FetchLane.DAILY and item.not_before is not None
        delta = item.not_before - datetime.now(UTC)
        assert timedelta(minutes=50) < delta <= timedelta(hours=1, minutes=1)
        s.rollback()


def test_enqueue_due_is_idempotent(world, settings):
    with world.Session() as s:
        _court, _ct, entry, _case = _dc_manual(s, world, settings)
        entry.recheck_next_at = datetime.now(UTC) - timedelta(hours=1)
        s.flush()
        entry_recheck.enqueue_due(s, settings)
        entry_recheck.enqueue_due(s, settings)
        rows = s.scalars(
            sa.select(FetchQueueItem).where(
                FetchQueueItem.kind == FetchKind.ENTRY_RECHECK, FetchQueueItem.ref == str(entry.id)
            )
        ).all()
        assert len(rows) == 1
        s.rollback()


class _EmptyHighCourt:
    """A scripted High Court source that finds nothing (one call per search)."""

    est_code = "GAHC01"

    def __init__(self):
        self.calls = 0

    async def search_case_number(self, code, number, year):
        self.calls += 1
        return []


def test_ladder_daily_by_ist_day_then_weekly(world, settings):
    """Decision 41 (owner decision 8), extra fix round: the 05:40 IST job queues an entry whose rung falls before the
    start of tomorrow IST, so a re-check made at 05:47 is due again at the next day's 05:40 run. The +1 h re-check of
    an `unavailable` save, then 30 consecutive daily runs give 30 checks, then one every 7 days."""
    caps = {"hc": 10, "dc": 10}
    with world.Session() as s:
        _court, _ct, entry, _case = _hc_manual(s, world, settings)
        day0 = clock.today_ist() + timedelta(days=3)
        saved = clock.ist_midnight(day0) + timedelta(hours=10)
        entry.recheck_next_at = saved + timedelta(hours=1)  # the +1 h re-check queued at save
        entry.recheck_daily_until = day0 + timedelta(days=settings.entry_recheck_daily_days)
        s.flush()
        source = _EmptyHighCourt()

        def run(at):
            async def go():
                return await entry_recheck.recheck(s, source, None, str(entry.id), settings, now=at)

            out, skipped = asyncio.run(go())
            assert not skipped and out["outcome"] == "not_found", out

        run(saved + timedelta(hours=1))
        checked: list[int] = []
        for k in range(1, 61):
            job = clock.ist_midnight(day0 + timedelta(days=k)) + timedelta(hours=5, minutes=40)
            if entry.id in {e.id for e, _est, _ref in entry_recheck.due(s, job, caps)["hc"]}:
                run(job + timedelta(minutes=7))
                checked.append(k)
        assert checked[:30] == list(range(1, 31))  # daily for 30 days, no day skipped
        assert checked[30:] == [37, 44, 51, 58]  # then every 7 days
        assert source.calls == 1 + len(checked)
        s.rollback()


def test_recheck_found_held_makes_no_court_call(world, settings, napix):
    """A court row already held raises the candidate from the database: outcome `found_held`, no gateway call."""
    gw = napix[0]
    with world.Session() as s:
        court, _ct, entry, _case = _hc_manual(s, world, settings)
        _court_row(s, court)
        # the pipeline already raised the candidate; reject it would re-propose nothing, so clear and re-run
        for m in _matches(s, entry):
            s.delete(m)
        s.flush()
        out, skipped = _recheck(s, napix, entry, settings)
        assert not skipped and out["outcome"] == "found_held" and out["calls"] == 0
        assert gw.seen == []
        (match,) = _matches(s, entry)
        assert match.found_by == EntryMatchSource.PIPELINE and match.status == EntryMatchStatus.OPEN
        s.refresh(entry)
        assert entry.last_recheck_outcome == "found_held"
        s.rollback()


# ------------------------------------------------------------------------------------------------ no link without the holder


def test_fetch_court_never_resolves_a_manual_entry(world, settings, napix):
    """Review finding (row 296): Fetch From Court on a case entered by hand neither resolves its typed number to a CNR
    nor fetches a dossier into it, whoever presses it; only This Is Our Case links (decisions 37 and 40)."""
    gw, client, hc = napix
    with world.Session() as s:
        court, _ct, entry, case = _hc_manual(s, world, settings, number=435, year=2024)
        assert court_search.refuses_fetch(s, case)
        for key in ("health_off", "edu_off1"):
            actor, user = world.actor(s, key)

            async def go(actor=actor, user=user):
                async with client:
                    return await court_search.fetch_court(
                        s, actor, user, case, hc=hc, recorder=NapixRecorder(), settings=settings
                    )

            with pytest.raises(court_search.ManualEntryCase):
                asyncio.run(go())
        assert gw.seen == []
        s.refresh(case)
        s.refresh(entry)
        assert case.cnr is None and case.last_full_refresh_at is None
        assert entry.state == CaseEntryState.MANUAL and _audits(s, "case.fetch_court") == []
        s.rollback()


def test_dossier_without_a_confirmed_match_never_links(world, settings):
    """A manual case that holds a CNR and a full record without its holder's This Is Our Case for that CNR stays
    `manual`: no `court_linked` version, no `case_entry.linked` audit row."""
    with world.Session() as s:
        _court, _ct, entry, case = _hc_manual(s, world, settings)
        case.cnr = HC_CNR
        case.last_full_refresh_at = datetime.now(UTC)
        s.flush()
        assert entry_recheck.on_dossier_applied(s, case) is False
        s.refresh(entry)
        assert entry.state == CaseEntryState.MANUAL and entry.linked_at is None
        assert _audits(s, "case_entry.linked") == []
        assert court_search.refuses_fetch(s, case)  # a CNR without a confirmed match is no link either
        s.rollback()


def test_fetch_court_after_confirm_completes_the_link(world, settings):
    """Once This Is Our Case gave the case the CNR, Fetch From Court may fetch that very dossier (the queued one
    would do the same)."""
    with world.Session() as s:
        court, _ct, entry, case = _hc_manual(s, world, settings)
        _court_row(s, court)
        (match,) = _matches(s, entry)
        # the court row the pipeline stored is never owned and holds no portal record: confirm merges it in
        actor, user = world.actor(s, "edu_off1")
        entry_recheck.confirm(s, actor, user, case, match.id)
        s.refresh(case)
        assert case.cnr == HC_CNR
        assert entry_recheck.confirmed_match(s, entry, HC_CNR) is not None
        assert not court_search.refuses_fetch(s, case)
        s.rollback()


def test_fetch_court_api_answers_409_manual_entry_before_any_guard(world, settings, tmp_path):
    from tests.db import docs_support as ds

    with world.Session() as s:
        _court, _ct, _entry, manual = _hc_manual(s, world, settings, number=435, year=2024)
        ref = str(manual.id)
        s.commit()
    api = ds.make_api(world, tmp_path)
    try:
        for key in ("health_off", "edu_off1"):
            r = api.post(f"/cases/{ref}/fetch-court", headers=ds.login(api, key))
            assert r.status_code == 409, r.text
            assert r.json()["detail"]["code"] == "manual_entry"
    finally:
        api.__exit__(None, None, None)
    with world.Session() as s:
        case = s.get(Case, manual.id)
        assert case.cnr is None and case.last_full_refresh_at is None
        assert _audits(s, "case.fetch_court") == [] and _count(s, NapixCallLog) == 0


# ------------------------------------------------------------------------------------------------ review fixes (round 4, second review)


def test_number_as_printed_correction_keeps_the_candidate_and_the_ladder(world, settings, napix):
    """Second review, finding 1: a correction of how the number reads on paper changes neither what the re-check
    searches nor the open candidate."""
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        _recheck(s, napix, entry, settings)
        (match,) = _matches(s, entry)
        s.refresh(entry)
        next_at, until = entry.recheck_next_at, entry.recheck_daily_until
        actor, user = world.actor(s, "edu_off1")
        case_entry.correct(
            s, actor, user, case, changes={"number_as_printed": "Misc. 49 of 2023"}, reason="As on the paper"
        )
        (match,) = _matches(s, entry)
        assert match.status == EntryMatchStatus.OPEN
        assert s.get(Alert, match.alert_id).status.value == "open"
        s.refresh(entry)
        assert (entry.recheck_next_at, entry.recheck_daily_until) == (next_at, until)
        s.rollback()


def test_superseded_candidate_is_proposed_again(world, settings, napix):
    """Second review, finding 1: a candidate superseded by a correction is no decision. When the entry fits that
    court record again, the re-check and the pipeline may propose the same CNR again (one row per CNR, reopened with
    a fresh alert and event), and Not Our Case still bars it for good."""
    gw = napix[0]
    with world.Session() as s:
        court, ct, entry, case = _dc_manual(s, world, settings)
        _recheck(s, napix, entry, settings)
        (first,) = _matches(s, entry)
        first_alert = first.alert_id
        actor, user = world.actor(s, "edu_off1")
        case_entry.correct(s, actor, user, case, changes={"number": 50}, reason="Wrong number typed")
        assert _matches(s, entry)[0].status == EntryMatchStatus.SUPERSEDED
        case_entry.correct(s, actor, user, case, changes={"number": 49}, reason="The first number was right")

        out, skipped = _recheck(s, napix, entry, settings)
        assert not skipped and out["outcome"] == "found" and out["cnr"] == DC_CNR
        (match,) = _matches(s, entry)
        assert match.id == first.id and out["match_id"] == str(match.id)
        assert match.status == EntryMatchStatus.OPEN and match.decided_at is None
        assert match.decision_remark is None and match.found_by == EntryMatchSource.RECHECK
        assert match.alert_id is not None and match.alert_id != first_alert
        assert s.get(Alert, first_alert).status.value == "expired"
        assert s.get(Alert, match.alert_id).status.value == "open"
        from aslms.domain.events import Event, EventType

        events = s.scalars(
            sa.select(Event).where(Event.case_id == case.id, Event.type == EventType.COURT_RECORD_FOUND)
        ).all()
        assert len(events) == 2

        # superseded again, then the pipeline names the same CNR: proposed again as well
        case_entry.correct(s, actor, user, case, changes={"number": 51}, reason="Another wrong number")
        again = entry_recheck.raise_candidate(
            s, entry, case, cnr=DC_CNR, found_by=EntryMatchSource.PIPELINE, summary={}
        )
        assert again is not None and again.id == first.id and again.status == EntryMatchStatus.OPEN

        # Not Our Case bars it for good
        entry_recheck.reject(s, actor, user, case, again.id, remark="Different parties")
        assert (
            entry_recheck.raise_candidate(
                s, entry, case, cnr=DC_CNR, found_by=EntryMatchSource.PIPELINE, summary={}
            )
            is None
        )
        case_entry.correct(s, actor, user, case, changes={"number": 49}, reason="Back to the first number")
        out, _ = _recheck(s, napix, entry, settings)
        assert out["outcome"] == "not_found" and len(gw.seen) == 3  # the court answers it; never proposed
        assert len(_matches(s, entry)) == 1
        s.rollback()


def _dc_confirmed(s, world, settings, napix):
    """A District Court manual case its holder confirmed with This Is Our Case (no court row: the CNR adopted)."""
    court, ct, entry, case = _dc_manual(s, world, settings)
    _recheck(s, napix, entry, settings)
    (match,) = _matches(s, entry)
    actor, user = world.actor(s, "edu_off1")
    entry_recheck.confirm(s, actor, user, case, match.id)
    s.refresh(case)
    assert case.cnr == DC_CNR and not court_search.refuses_fetch(s, case)
    return court, entry, case


def test_fetch_court_routes_a_district_court_case_to_the_dc_client(world, settings, napix):
    """Second review, finding 2 (decision 48): Fetch From Court of a District Court case calls the District Court
    CNR API through the District Court client, never the High Court's."""
    gw, client, hc = napix
    with world.Session() as s:
        court, entry, case = _dc_confirmed(s, world, settings, napix)
        assert court_search.fetch_family(s, case) == "dc"
        gw.seen.clear()
        actor, user = world.actor(s, "edu_off1")

        async def go(dc):
            async with client:
                return await court_search.fetch_court(
                    s, actor, user, case, hc=hc, dc=dc, recorder=NapixRecorder(), settings=settings
                )

        with pytest.raises(court_search.CourtSearchUnavailable):
            asyncio.run(go(None))  # no District Court client: refused, never sent to the High Court
        assert gw.seen == []
        fetched = asyncio.run(go(NapixDistrictCourt(client, "18")))
        assert fetched.id == case.id
        assert [c["path"] for c in gw.seen] == ["dc-cnr-api/cnr"]
        s.refresh(entry)
        assert entry.state == CaseEntryState.COURT
        audit = _audits(s, "case.fetch_court")[-1]
        assert audit.after["outcome"] == "ok" and audit.after["family"] == "dc"
        s.rollback()


def test_fetch_family_refuses_a_dc_case_without_cnr(world, settings):
    with world.Session() as s:
        court, ct = _dc(s)
        row = make_case(s)
        row.court_id, row.cnr = (
            court.id,
            None,
        )  # a provisional District Court row (make_case always gives a CNR)
        s.flush()
        with pytest.raises(court_search.CourtSearchError):
            court_search.fetch_family(s, row)
        s.rollback()


def test_fetch_court_api_uses_the_dc_guard_and_client(world, settings, napix, monkeypatch):
    from fastapi.testclient import TestClient

    from aslms.api.main import create_app
    from tests.db import docs_support as ds

    gw, client, hc = napix
    with world.Session() as s:
        _court, entry, case = _dc_confirmed(s, world, settings, napix)
        ref, entry_id = str(case.id), entry.id
        s.commit()
    gw.seen.clear()
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    cfg = Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        aslms_access_token_minutes=5,
        redis_url=None,
    )
    app = create_app(cfg, world.Session)
    app.state.napix_factory = lambda: (client, hc)
    seen_families = []
    real_guard = court_search.guard

    def guard(session, user, settings, now=None, *, family):
        seen_families.append(family)
        return real_guard(session, user, settings, now, family=family)

    monkeypatch.setattr(court_search, "guard", guard)
    with TestClient(app) as api:
        r = api.post(f"/cases/{ref}/fetch-court", headers=ds.login(api, "edu_admin"))
        assert r.status_code == 200, r.text
    assert seen_families == ["dc", "dc"]
    assert [c["path"] for c in gw.seen] == ["dc-cnr-api/cnr"]
    with world.Session() as s:
        assert s.get(CaseEntry, entry_id).state == CaseEntryState.COURT
