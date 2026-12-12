"""Bulk entry from an Excel sheet (design `manual-case-entry`, round 6, decision 49; backlog row 298): Check with no
court call, the sheet never stored and scanned first, Check the Court Records queued within the hourly caps and run
through the scripted gateway as the import's membership, Apply with the fingerprint, each row its own claim, a row
held elsewhere never claimed, the visibility of an import, and the 7-day abandon job."""

from __future__ import annotations

import asyncio
import io
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from aslms.core.config import Settings
from aslms.domain.cases import Case, FirstSeenSource
from aslms.domain.courts import CaseType, CaseTypeSource, Court, CourtLevel, NapixFamily
from aslms.domain.documents import Document
from aslms.domain.entries import (
    CaseEntry,
    CaseEntryImport,
    CaseEntryImportRow,
    CaseImportRowState,
    CaseImportStatus,
)
from aslms.domain.events import AuditLog
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, FetchStatus, JobRun, NapixCallLog
from aslms.domain.ownership import CaseOwnership, OwnershipStatus
from aslms.services import access, case_entry, case_import, court_search, queue
from aslms.services.napix_store import NapixRecorder
from aslms.services.scanner import FakeScanner
from aslms.services.workflow_common import WorkflowError, today_ist

DC_CNR = "ASKM010024792023"
HEADER = [
    "Court",
    "Case Type",
    "Number",
    "Year",
    "Filing Number?",
    "CNR",
    "Petitioners",
    "Respondents",
    "Our Side",
    "Next Hearing Date",
    "Subject",
]


def sheet(rows: list[list], header: list[str] = HEADER) -> bytes:
    import openpyxl

    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Cases"
    ws.append(header)
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture()
def settings():
    return Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        redis_url=None,
    )


@pytest.fixture()
def on(monkeypatch):
    """The court reported as configured for the test (the setting itself is never written)."""
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    monkeypatch.setattr(case_entry, "DC_LOOKUPS_LIVE", True)


def _forum(s) -> tuple[Court, CaseType]:
    court = Court(name="Assam Administrative Tribunal", court_level=CourtLevel.TRIBUNAL, ref_code="AATG")
    s.add(court)
    s.flush()
    ct = CaseType(
        court_id=court.id, type_name="Original Application", short_name="OA", source=CaseTypeSource.ADMIN
    )
    s.add(ct)
    s.flush()
    return court, ct


def _dc(s) -> tuple[Court, CaseType]:
    court = Court(
        est_code="ASKM01",
        name="District Judge and Addl. Dist. Judges",
        court_level=CourtLevel.DC,
        napix_family=NapixFamily.DC,
        ref_code="ASKM01",
        dc_dist_code=322,
        dc_dist_name="Kamrup Metro",
    )
    s.add(court)
    s.flush()
    ct = CaseType(court_id=court.id, case_type_code=44, type_name="L A Reference Case", short_name="LA Ref")
    s.add(ct)
    s.flush()
    return court, ct


def _check(s, world, key, data, settings, scanner=None, name="register.xlsx"):
    actor, user = world.actor(s, key)
    return case_import.check(
        s, actor, user, data=data, file_name=name, settings=settings, scanner=scanner or FakeScanner()
    )


def _rows(s, imp) -> dict[int, CaseEntryImportRow]:
    return {r.row_no: r for r in case_import._rows(s, imp)}


def _audits(s, action):
    return list(s.scalars(sa.select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at)))


def _run_queued(s, napix, imp, settings):
    """The worker's part: every queued `entry_lookup` row of the import run through the scripted gateway."""
    gw, client, hc = napix
    recorder = NapixRecorder()
    client.on_call = recorder.on_call
    refs = s.scalars(
        sa.select(FetchQueueItem.ref).where(
            FetchQueueItem.kind == FetchKind.ENTRY_LOOKUP, FetchQueueItem.ref.like(f"{imp.id}:%")
        )
    ).all()

    async def go():
        out = []
        async with client:
            for ref in refs:
                out.append(await case_import.run_lookup(s, hc, ref, settings, recorder=recorder))
        return out

    results = asyncio.run(go())
    recorder.flush(s)
    return results


# ------------------------------------------------------------------------------------------------ check


def test_import_check_no_calls_and_file_never_stored(world, settings):
    with world.Session() as s:
        court, ct = _forum(s)
        future = (today_ist() + timedelta(days=10)).isoformat()
        data = sheet(
            [
                ["AATG", "OA", 12, 2026, "", "", "Ram Das", "State of Assam", "Respondent", future, "Land"],
                ["Assam Administrative Tribunal", "oa", 13, 2026, "No", "", "", "", "", "", ""],
                ["AATG", "OA", 12, 2026, "", "", "", "", "", "", ""],  # the same case as row 2
                ["NOPE", "OA", 14, 2026, "", "", "", "", "", "", ""],  # an unknown court
                ["AATG", "XYZ", 15, 2026, "", "", "", "", "", "", ""],  # an unknown case type
                ["AATG", "OA", "abc", 2026, "", "", "", "", "", "", ""],  # not a number
                ["AATG", "OA", 16, 2026, "", "", "", "", "Plaintiff", "", ""],  # a bad side
                [None, None, None, None, None, None, None, None, None, None, None],  # an empty row is skipped
            ]
        )
        scanner = FakeScanner()
        imp = _check(s, world, "edu_admin", data, settings, scanner)
        assert scanner.seen == [len(data)]  # scanned before it is read
        assert imp.status == CaseImportStatus.CHECKED and imp.row_count == 7
        assert imp.file_bytes == len(data) and len(imp.file_sha256) == 64 and len(imp.plan_fingerprint) == 12
        rows = _rows(s, imp)
        assert (
            rows[2].state == CaseImportRowState.NOT_COVERED
            and rows[3].state == CaseImportRowState.NOT_COVERED
        )
        assert rows[2].values["parties"]["petitioners"] == [{"name": "Ram Das"}]
        assert rows[2].values["next_hearing_date"] == future
        assert (
            rows[4].state == CaseImportRowState.REPEAT_IN_SHEET and "row 2" in rows[4].problems[0]["message"]
        )
        assert rows[5].state == CaseImportRowState.ERROR and rows[5].problems[0]["code"] == "unknown_court"
        assert (
            rows[6].state == CaseImportRowState.ERROR and rows[6].problems[0]["code"] == "unknown_case_type"
        )
        assert rows[7].state == CaseImportRowState.ERROR and rows[7].problems[0]["column"] == "Number"
        assert rows[8].state == CaseImportRowState.ERROR and rows[8].problems[0]["column"] == "Our Side"
        assert 9 not in rows
        # no court call, no case, no document: only the sha256 and the parsed rows
        assert s.scalar(sa.select(sa.func.count()).select_from(NapixCallLog)) == 0
        assert s.scalar(sa.select(sa.func.count()).select_from(Document)) == 0
        assert s.scalar(sa.select(sa.func.count()).select_from(Case)) == 0
        audit = _audits(s, "case_import.checked")[-1]
        assert audit.after["rows"] == 7 and audit.after["fingerprint"] == imp.plan_fingerprint
        assert audit.after["states"]["error"] == 4 and audit.actor_office_code == "EDU"
        s.rollback()


def test_import_infected_refused_and_audited(world, settings):
    with world.Session() as s:
        _forum(s)
        data = sheet([["AATG", "OA", 1, 2026] + [""] * 7]) + b"__ASLMS_INFECTED__"
        with pytest.raises(case_import.ImportRefused) as exc:
            _check(s, world, "edu_admin", data, settings)
        assert exc.value.code == "infected" and exc.value.http_status == 422
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseEntryImport)) == 0
        refused = _audits(s, "case_import.refused")[-1]
        assert refused.after["signature"] == "Aslms-Test-Signature" and refused.after["reason"] == "infected"
        with pytest.raises(case_import.ImportRefused) as exc:
            _check(s, world, "edu_admin", data, settings, FakeScanner(fail=True))
        assert exc.value.code == "scanner_unavailable" and exc.value.http_status == 503
        s.rollback()


def test_import_needs_the_function_and_cases_enter(world, settings):
    with world.Session() as s:
        _forum(s)
        data = sheet([["AATG", "OA", 1, 2026] + [""] * 7])
        with pytest.raises(access.Forbidden):
            _check(s, world, "edu_off1", data, settings)  # a dealing officer: cases.enter only
        imp = _check(s, world, "edu_admin", data, settings)
        _, health = world.actor(s, "health_admin")
        with pytest.raises(case_import.NoSuchImport):
            case_import.get_import(s, health, imp.id)  # another department's sheet
        _, root = world.actor(s, "root")
        assert case_import.get_import(s, root, imp.id).id == imp.id
        items, total = case_import.list_imports(s, health)
        assert total == 0 and items == []
        items, total = case_import.list_imports(s, world.actor(s, "edu_admin")[1])
        assert total == 1
        s.rollback()


# ------------------------------------------------------------------------------------------------ court lookups


def test_import_lookups_capped_per_hour(world, monkeypatch):
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    capped = Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        redis_url=None,
        case_import_lookups_per_hour_dc=2,
    )
    with world.Session() as s:
        court, ct = _dc(s)
        data = sheet([["ASKM01", "LA Ref", n, 2023] + [""] * 7 for n in range(101, 106)])
        imp = _check(s, world, "edu_admin", data, capped)
        assert {r.state for r in _rows(s, imp).values()} == {CaseImportRowState.READY}
        actor, user = world.actor(s, "edu_admin")
        now = datetime.now(UTC)
        out = case_import.start_lookups(s, actor, user, imp.id, settings=capped, now=now)
        assert out["queued"] == 5 and out["by_family"] == {"hc": 0, "dc": 5} and out["hours"] == 3
        items = s.scalars(
            sa.select(FetchQueueItem)
            .where(FetchQueueItem.kind == FetchKind.ENTRY_LOOKUP)
            .order_by(FetchQueueItem.ref)
        ).all()
        assert len(items) == 5
        assert all(
            i.lane == FetchLane.REQUEST and i.priority == 40 and i.requested_by == user.id for i in items
        )
        waits = sorted(((i.not_before or now) - now).total_seconds() // 3600 for i in items)
        assert waits == [0, 0, 1, 1, 2]
        assert imp.status == CaseImportStatus.LOOKING_UP
        assert _audits(s, "case_import.lookups_started")[-1].after["queued"] == {"hc": 0, "dc": 5}
        with pytest.raises(WorkflowError) as exc:
            case_import.start_lookups(s, actor, user, imp.id, settings=capped)
        assert exc.value.code == "not_checked"
        # the District Court rows wait while the District Court window is below its reserve
        s.flush()
        assert queue.claim(s, [FetchKind.ENTRY_LOOKUP], exclude_dc=True) is None
        assert queue.claim(s, [FetchKind.ENTRY_LOOKUP]) is not None
        s.rollback()


def test_import_lookups_with_the_switch_off_answer_unavailable(world, settings):
    with world.Session() as s:
        _dc(s)
        imp = _check(s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 49, 2023] + [""] * 7]), settings)
        actor, user = world.actor(s, "edu_admin")
        out = case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        assert out == {"queued": 0, "by_family": {"hc": 0, "dc": 0}, "unavailable": 1, "hours": 0}
        row = _rows(s, imp)[2]
        assert row.state == CaseImportRowState.UNAVAILABLE and row.lookup_id is not None
        assert imp.status == CaseImportStatus.READY
        assert s.scalar(sa.select(sa.func.count()).select_from(FetchQueueItem)) == 0
        s.rollback()


def test_import_lookups_apply_claims_each_row_audited(world, settings, napix, on):
    with world.Session() as s:
        court, ct = _dc(s)
        forum, oa = _forum(s)
        data = sheet(
            [
                ["ASKM01", "LA Ref", 49, 2023] + [""] * 7,  # the court has it
                ["ASKM01", "LA Ref", 9999999, 2023] + [""] * 7,  # the court answers no record
                ["AATG", "OA", 3, 2026, "", "", "Ram Das", "State of Assam", "Respondent", "", ""],
            ]
        )
        imp = _check(s, world, "edu_admin", data, settings)
        actor, user = world.actor(s, "edu_admin")
        case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        results = _run_queued(s, napix, imp, settings)
        assert sorted(r[0]["outcome"] for r in results) == ["found", "not_found"]
        rows = _rows(s, imp)
        assert rows[2].state == CaseImportRowState.FOUND and rows[3].state == CaseImportRowState.NOT_FOUND
        found = s.get(Case, rows[2].found_case_id)
        assert found.cnr == DC_CNR
        assert imp.status == CaseImportStatus.READY
        searches = [a for a in _audits(s, "case.search_court") if a.after.get("via") == "import"]
        assert len(searches) == 2 and all(a.after["import_id"] == str(imp.id) for a in searches)
        # queue work in the family's window, not the person's hourly searches (decision 53)
        assert court_search.user_searches_last_hour(s, user)[0] == 0
        detail = case_import.import_detail(s, imp)
        assert detail["waiting"] == 0 and detail["exact_matches"] == 1
        found_row = next(r for r in detail["rows"] if r["row_no"] == 2)
        assert found_row["exact"] and found_row["court_record"]["cnr"] == DC_CNR

        # a wrong fingerprint is refused and nothing is saved
        with pytest.raises(case_import.FingerprintChanged):
            case_import.apply(
                s, actor, user, imp.id, expect="000000000000", confirm="all_exact", settings=settings
            )
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseEntry)) == 0

        result = case_import.apply(
            s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm="all_exact", settings=settings
        )
        assert result.counts == {"claimed_court_record": 1, "entered_by_hand": 2}
        assert imp.status == CaseImportStatus.APPLIED and imp.applied_at is not None
        entries = s.scalars(sa.select(CaseEntry).order_by(CaseEntry.created_at)).all()
        assert len(entries) == 3 and all(e.origin.value == "import" and e.import_row_id for e in entries)
        assert {e.state.value for e in entries} == {"court", "manual"}
        claims = [a for a in _audits(s, "ownership.claim") if a.after.get("via") == "entry"]
        assert len(claims) == 3 and {a.actor_user_id for a in claims} == {user.id}  # the officer applying
        created = _audits(s, "case_entry.created")
        assert len(created) == 3 and all(a.after["origin"] == "import" for a in created)
        assert len(_audits(s, "case_import.applied")) == 1
        for e in entries:
            own = s.scalar(
                sa.select(CaseOwnership).where(
                    CaseOwnership.case_id == e.case_id, CaseOwnership.status == OwnershipStatus.ACTIVE
                )
            )
            assert own.office_id == world.office(s, "EDU").id
        manual = s.scalars(sa.select(Case).where(Case.first_seen_source == FirstSeenSource.MANUAL)).all()
        assert len(manual) == 2 and all(c.cnr is None and c.is_provisional for c in manual)  # no CNR invented
        rows = _rows(s, imp)
        assert all(r.state == CaseImportRowState.APPLIED and r.entry_id for r in rows.values())
        with pytest.raises(WorkflowError) as exc:
            case_import.apply(
                s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm="all_exact", settings=settings
            )
        assert exc.value.code == "already_applied"
        s.rollback()


def test_import_apply_fingerprint_changed_and_held_elsewhere_not_claimed(world, settings):
    with world.Session() as s:
        court, ct = _forum(s)
        data = sheet([["AATG", "OA", n, 2026] + [""] * 7 for n in (1, 2)])
        imp = _check(s, world, "edu_admin", data, settings)
        reviewed = imp.plan_fingerprint
        # meanwhile another department enters the same case by hand
        h_actor, h_user = world.actor(s, "health_off")
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 2, "year": 2026}
        lookup = asyncio.run(case_entry.lookup(s, h_actor, h_user, body, settings))
        case_entry.save(
            s, h_actor, h_user, lookup_id=lookup.id, values=body, confirm=False, settings=settings
        )
        actor, user = world.actor(s, "edu_admin")
        with pytest.raises(case_import.FingerprintChanged) as exc:
            case_import.apply(s, actor, user, imp.id, expect=reviewed, confirm="all_exact", settings=settings)
        assert exc.value.fingerprint != reviewed and exc.value.fingerprint == imp.plan_fingerprint
        assert _rows(s, imp)[3].state == CaseImportRowState.HELD_ELSEWHERE
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseEntry)) == 1  # only HEALTH's own
        result = case_import.apply(
            s, actor, user, imp.id, expect=exc.value.fingerprint, confirm="all_exact", settings=settings
        )
        assert result.counts == {"entered_by_hand": 1, "left_held_elsewhere": 1}
        held_row = case_import.row_out(s, imp, _rows(s, imp)[3])
        assert held_row["holder"]["department"]["code"] == "HEALTH" and held_row["holder"]["case_id"] is None
        assert held_row["court_record"] is None
        s.rollback()


def test_import_found_rows_not_ticked_are_skipped_and_lookups_pending_refused(world, settings, napix, on):
    with world.Session() as s:
        court, ct = _dc(s)
        imp = _check(s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 49, 2023] + [""] * 7]), settings)
        actor, user = world.actor(s, "edu_admin")
        with pytest.raises(WorkflowError) as exc:
            case_import.apply(
                s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm=[], settings=settings
            )
        assert exc.value.code == "lookups_pending"
        case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        _run_queued(s, napix, imp, settings)
        with pytest.raises(WorkflowError) as exc:
            case_import.apply(
                s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm=[7], settings=settings
            )
        assert exc.value.code == "bad_rows"
        result = case_import.apply(
            s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm=[], settings=settings
        )
        assert result.counts == {"skipped": 1}
        assert _rows(s, imp)[2].state == CaseImportRowState.SKIPPED
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseOwnership)) == 0  # nothing assigned
        s.rollback()


def test_import_abandoned_after_seven_days(world, settings):
    with world.Session() as s:
        _forum(s)
        imp = _check(s, world, "edu_admin", sheet([["AATG", "OA", 1, 2026] + [""] * 7]), settings)
        fresh = _check(s, world, "edu_admin", sheet([["AATG", "OA", 2, 2026] + [""] * 7]), settings)
        s.execute(
            sa.update(CaseEntryImport)
            .where(CaseEntryImport.id == imp.id)
            .values(created_at=datetime.now(UTC) - timedelta(days=8))
        )
        s.expire_all()
        counters = case_import.run_job(s)
        assert counters == {"abandoned": 1}
        assert s.get(CaseEntryImport, imp.id).status == CaseImportStatus.ABANDONED
        assert s.get(CaseEntryImport, fresh.id).status == CaseImportStatus.CHECKED
        assert s.scalar(sa.select(JobRun).where(JobRun.job == "case-imports-abandon")) is not None
        assert _audits(s, "case_import.abandoned")[-1].entity_id == imp.id
        actor, user = world.actor(s, "edu_admin")
        with pytest.raises(WorkflowError) as exc:
            case_import.apply(s, actor, user, imp.id, expect="x" * 12, confirm="all_exact", settings=settings)
        assert exc.value.code == "abandoned"
        s.rollback()


# ------------------------------------------------------------------------------------------------ review fixes


def _form_lookup(s, world, key, body, settings, napix):
    actor, user = world.actor(s, key)
    gw, client, hc = napix
    recorder = NapixRecorder(user_id=user.id)
    client.on_call = recorder.on_call

    async def go():
        async with client:
            return await case_entry.lookup(
                s, actor, user, body, settings, client=client, hc=hc, recorder=recorder
            )

    out = asyncio.run(go())
    recorder.flush(s)
    return out


def test_import_reused_not_found_waits_for_its_own_lookup(world, settings, napix, on):
    """A recent identical search of the importer's that found nothing is not the row's own lookup: the row waits,
    Check the Court Records queues it, and its queued lookup records the reuse with no court call; Apply then enters
    it by hand (review finding: the row was `not_found` with no lookup and the sheet stuck)."""
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 9999999, "year": 2023}
        form = _form_lookup(s, world, "edu_admin", body, settings, napix)
        assert form.outcome.value == "not_found" and form.calls >= 1
        imp = _check(s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 9999999, 2023] + [""] * 7]), settings)
        row = _rows(s, imp)[2]
        assert row.state == CaseImportRowState.READY and row.lookup_id is None
        actor, user = world.actor(s, "edu_admin")
        with pytest.raises(case_import.LookupsPending) as exc:
            case_import.apply(
                s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm=[], settings=settings
            )
        assert exc.value.code == "lookups_pending" and exc.value.http_status == 409
        out = case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        assert out["queued"] == 1
        calls = s.scalar(sa.select(sa.func.count()).select_from(NapixCallLog))
        results = _run_queued(s, napix, imp, settings)
        assert [r[0]["outcome"] for r in results] == ["not_found"]
        assert s.scalar(sa.select(sa.func.count()).select_from(NapixCallLog)) == calls  # reused: no call
        row = _rows(s, imp)[2]
        assert row.state == CaseImportRowState.NOT_FOUND and row.lookup_id is not None
        reused = [a for a in _audits(s, "case.search_court") if a.after.get("via") == "import"]
        assert len(reused) == 1 and reused[0].after["source"] == "reused" and reused[0].after["calls"] == 0
        result = case_import.apply(
            s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm=[], settings=settings
        )
        assert result.counts == {"entered_by_hand": 1}
        s.rollback()


def test_import_ready_sheet_with_a_row_waiting_again_is_looked_up_again(world, settings):
    with world.Session() as s:
        _dc(s)
        imp = _check(s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 49, 2023] + [""] * 7]), settings)
        actor, user = world.actor(s, "edu_admin")
        imp.status = CaseImportStatus.READY  # as after lookups, with the row's answer gone since
        s.flush()
        out = case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        assert out["unavailable"] == 1  # the switch is off in tests: answered at once
        assert _rows(s, imp)[2].state == CaseImportRowState.UNAVAILABLE
        with pytest.raises(WorkflowError) as exc:  # nothing waits any more
            case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        assert exc.value.code == "not_checked"
        s.rollback()


def _listed_without_details(monkeypatch):
    """The court lists one record for LA Ref 49/2023 whose dossier answers not found: the stored row has no case
    type, so ASLMS's own records cannot find it again by the typed number."""
    from aslms.core.errors import NapixNotFound
    from aslms.integration.napix.dc import NapixDistrictCourt

    one = [{"cino": DC_CNR, "type_name": "L A Reference Case", "reg_no": "49", "reg_year": "2023"}]

    async def search(self, est_code, case_type, reg_no, reg_year):
        return one

    async def no_dossier(*args, **kwargs):
        raise NapixNotFound("no record")

    monkeypatch.setattr(NapixDistrictCourt, "search_case_number", search)
    monkeypatch.setattr(court_search, "fetch_dossier", no_dossier)


def test_import_found_record_without_details_keeps_its_own_lookup(world, settings, napix, on, monkeypatch):
    """Review finding (blocking): a row found by its court lookup whose record ASLMS cannot find again by the typed
    number (listed, no dossier, no case type) stays found from its own lookup at Apply, and is claimed."""
    _listed_without_details(monkeypatch)
    with world.Session() as s:
        _dc(s)
        imp = _check(s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 49, 2023] + [""] * 7]), settings)
        actor, user = world.actor(s, "edu_admin")
        case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        _run_queued(s, napix, imp, settings)
        row = _rows(s, imp)[2]
        case = s.get(Case, row.found_case_id)
        assert row.state == CaseImportRowState.FOUND and case.cnr == DC_CNR and case.case_type_id is None
        rows = case_import.refresh(s, user, imp, settings)
        assert rows[0].state == CaseImportRowState.FOUND and rows[0].found_case_id == case.id
        assert imp.status == CaseImportStatus.READY
        result = case_import.apply(
            s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm="all_exact", settings=settings
        )
        assert result.counts == {"claimed_court_record": 1}
        own = s.scalar(
            sa.select(CaseOwnership).where(
                CaseOwnership.case_id == case.id, CaseOwnership.status == OwnershipStatus.ACTIVE
            )
        )
        assert own.office_id == world.office(s, "EDU").id
        s.rollback()


def test_import_found_record_claimed_since_is_held_elsewhere(world, settings, napix, on, monkeypatch):
    """The row's own found lookup read as the record stands now: claimed by another department since, it is held
    elsewhere and never claimed at Apply."""
    _listed_without_details(monkeypatch)
    with world.Session() as s:
        _dc(s)
        imp = _check(s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 49, 2023] + [""] * 7]), settings)
        actor, user = world.actor(s, "edu_admin")
        case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        _run_queued(s, napix, imp, settings)
        case = s.get(Case, _rows(s, imp)[2].found_case_id)
        h_actor, h_user = world.actor(s, "health_admin")
        from aslms.services import ownership

        ownership.claim(s, h_actor, h_user, case, office_code="HEALTH")
        rows = case_import.refresh(s, user, imp, settings)
        assert rows[0].state == CaseImportRowState.HELD_ELSEWHERE and rows[0].found_case_id == case.id
        result = case_import.apply(
            s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm="all_exact", settings=settings
        )
        assert result.counts == {"left_held_elsewhere": 1}
        s.rollback()


def test_import_ready_sheet_row_waiting_again_is_queued_again(world, settings, napix, on, monkeypatch):
    """Review finding (blocking): Check the Court Records on a ready sheet re-queues a row whose earlier queue row is
    done, so the row is looked up again and the sheet is never stuck `looking_up` until the 7-day close."""
    _listed_without_details(monkeypatch)
    with world.Session() as s:
        _dc(s)
        imp = _check(s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 49, 2023] + [""] * 7]), settings)
        actor, user = world.actor(s, "edu_admin")
        case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        _run_queued(s, napix, imp, settings)
        item = s.scalar(sa.select(FetchQueueItem).where(FetchQueueItem.ref == f"{imp.id}:2"))
        item.status = FetchStatus.DONE  # as the worker leaves it
        row = _rows(s, imp)[2]
        row.lookup_id, row.found_case_id, row.state = None, None, CaseImportRowState.READY  # its answer gone
        s.flush()
        out = case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        assert out["queued"] == 1 and imp.status == CaseImportStatus.LOOKING_UP
        s.refresh(item)
        assert item.status == FetchStatus.PENDING and item.lane == FetchLane.REQUEST
        assert item.requested_by == user.id
        results = _run_queued(s, napix, imp, settings)
        assert [r[0]["outcome"] for r in results] == ["found"]
        assert _rows(s, imp)[2].state == CaseImportRowState.FOUND and imp.status == CaseImportStatus.READY
        s.rollback()


def test_import_several_unclaimed_court_records_are_never_an_exact_match(
    world, settings, napix, on, monkeypatch
):
    """Two unclaimed court rows share the court, type, number and year: the row is found with no court record named
    (not tickable in bulk), after its court lookup and when ASLMS's own records decide it; the form's lookup offers
    both as candidates (review finding: the first one was named and claimed by Tick All Exact Matches)."""
    from aslms.integration.napix.dc import NapixDistrictCourt

    two = [
        {"cino": "ASKM010000772023", "type_name": "L A Reference Case", "reg_no": "77", "reg_year": "2023"},
        {"cino": "ASKM010000782023", "type_name": "L A Reference Case", "reg_no": "77", "reg_year": "2023"},
    ]

    async def search(self, est_code, case_type, reg_no, reg_year):
        return two

    monkeypatch.setattr(NapixDistrictCourt, "search_case_number", search)
    with world.Session() as s:
        court, ct = _dc(s)
        data = sheet([["ASKM01", "LA Ref", 77, 2023] + [""] * 7])
        imp = _check(s, world, "edu_admin", data, settings)
        actor, user = world.actor(s, "edu_admin")
        case_import.start_lookups(s, actor, user, imp.id, settings=settings)
        _run_queued(s, napix, imp, settings)
        row = _rows(s, imp)[2]
        assert row.state == CaseImportRowState.FOUND and row.found_case_id is None
        assert not case_import.exact(row)
        out = case_import.row_out(s, imp, row)
        assert {c["cnr"] for c in out["candidates"]} == {r["cino"] for r in two}
        # the refresh at Apply re-reads ASLMS's records, which now hold both rows: still no record named
        result = case_import.apply(
            s, actor, user, imp.id, expect=imp.plan_fingerprint, confirm="all_exact", settings=settings
        )
        assert result.counts == {"skipped": 1}
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseOwnership)) == 0  # nothing claimed

        # a second sheet decided from ASLMS's records alone, once both rows carry the case type (as a dossier sets it)
        s.execute(sa.update(Case).where(Case.cnr.in_([r["cino"] for r in two])).values(case_type_id=ct.id))
        s.expire_all()
        again = _check(
            s, world, "edu_admin", sheet([["ASKM01", "LA Ref", 77, 2023, "", "", "X"] + [""] * 4]), settings
        )
        row = _rows(s, again)[2]
        assert row.state == CaseImportRowState.FOUND and row.found_case_id is None and row.lookup_id is None
        assert len(case_import.row_out(s, again, row)["candidates"]) == 2
        assert case_import._confirmed(list(_rows(s, again).values()), "all_exact") == set()

        # the form's own lookup, answered from ASLMS's records, offers both
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 77, "year": 2023}
        form = asyncio.run(case_entry.lookup(s, *world.actor(s, "edu_off1"), body, settings))
        assert form.outcome.value == "found" and form.found_case_id is None and form.calls == 0
        assert {c["cnr"] for c in form.candidates} == {r["cino"] for r in two}
        s.rollback()
