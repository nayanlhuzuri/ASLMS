"""Cases entered by hand (design `manual-case-entry`, round 3; backlog row 295): the lookup's local checks and court
search (District Court through the scripted gateway), the `unavailable` and `not_covered` outcomes, save and claim
(`via_entry`), the duplicate stop, Ask the Holding Department, Edit Entry and Update After Hearing."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from aslms.core.config import Settings
from aslms.domain.alerts import Alert, NextDate, NextDateSource
from aslms.domain.cases import Case, CaseHearing, CaseParty, CaseStatus, FirstSeenSource, HearingSource
from aslms.domain.courts import CaseType, CaseTypeSource, Court, CourtLevel, NapixFamily
from aslms.domain.entries import CaseEntry, CaseEntryLookup, CaseEntryVersion
from aslms.domain.events import AuditLog, Event
from aslms.domain.ownership import CaseOwnership, OwnershipRole, OwnershipStatus
from aslms.domain.workflow import Custody
from aslms.services import case_entry, ownership
from aslms.services.napix_store import NapixRecorder
from aslms.services.workflow_common import WorkflowError, today_ist
from tests.db.world import make_case

DC_CNR = "ASKM010024792023"


@pytest.fixture()
def settings():
    return Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        redis_url=None,
    )


@pytest.fixture()
def on(monkeypatch):
    """The court reported as configured for the test (the setting itself is never written), and District Court
    lookups live as round 4 makes them (`case_entry.DC_LOOKUPS_LIVE`)."""
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    monkeypatch.setattr(case_entry, "DC_LOOKUPS_LIVE", True)


def _forum(s) -> tuple[Court, CaseType]:
    court = Court(
        name="Central Administrative Tribunal, Guwahati", court_level=CourtLevel.TRIBUNAL, ref_code="CATG"
    )
    s.add(court)
    s.flush()
    ct = CaseType(
        court_id=court.id,
        case_type_code=None,
        type_name="Original Application",
        short_name="OA",
        source=CaseTypeSource.ADMIN,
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


def _hc_type(s) -> tuple[Court, CaseType]:
    court = s.scalar(sa.select(Court).where(Court.est_code == "GAHC01"))
    ct = CaseType(court_id=court.id, case_type_code=111, type_name="WP(C)", short_name="WP(C)")
    s.add(ct)
    s.flush()
    return court, ct


def _lookup(s, world, key, body, settings, napix=None):
    actor, user = world.actor(s, key)
    if napix is None:
        return asyncio.run(case_entry.lookup(s, actor, user, body, settings))
    gw, client, hc = napix
    recorder = NapixRecorder(user_id=user.id)
    client.on_call = recorder.on_call

    async def go():
        async with client:
            return await case_entry.lookup(
                s, actor, user, body, settings, client=client, hc=hc, recorder=recorder
            )

    return asyncio.run(go())


def _values(court, ct, number=12, year=2026, **extra):
    return {
        "court_id": str(court.id),
        "case_type_id": str(ct.id),
        "number": number,
        "year": year,
        "parties": {"petitioners": [{"name": "Ram Das"}], "respondents": [{"name": "State of Assam"}]},
        "our_side": "respondent",
        "advocates": {"ours": [{"name": "A. Government Advocate", "counsel_code": "GA-1"}], "other": []},
        **extra,
    }


def _save(s, world, key, row, values, settings, **kw):
    actor, user = world.actor(s, key)
    return case_entry.save(s, actor, user, lookup_id=row.id, values=values, settings=settings, **kw)


def _audits(s, action):
    return list(s.scalars(sa.select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at)))


def _err(fn, *a, **kw) -> WorkflowError:
    with pytest.raises(WorkflowError) as exc:
        fn(*a, **kw)
    return exc.value


# ------------------------------------------------------------------------------------------------ a forum


def test_forum_lookup_is_not_covered_and_save_makes_a_manual_case_claimed_by_the_officer(world, settings):
    with world.Session() as s:
        court, ct = _forum(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 12, "year": 2026}
        row = _lookup(s, world, "edu_off1", body, settings)
        assert row.outcome.value == "not_covered" and row.calls == 0
        assert _audits(s, "case.search_court") == []  # nothing asked of a court
        out = case_entry.lookup_out(s, row)
        assert out["found"] is None and out["holder"] is None

        values = _values(
            court, ct, next_hearing_date=(today_ist() + timedelta(days=9)).isoformat(), next_purpose="Hearing"
        )
        result = _save(s, world, "edu_off1", row, values, settings, confirm=False)
        case, entry = result.case, result.entry
        assert case.cnr is None and case.first_seen_source == FirstSeenSource.MANUAL and case.is_provisional
        assert case.ref_no.startswith("ASLMS/CATG/CASE/")
        assert case.case_no_text == "OA/12/2026" and case.reg_no == 12 and case.reg_year == 2026
        assert case.petitioner_summary == "Ram Das" and case.respondent_summary == "State of Assam"
        assert case.next_hearing_on == today_ist() + timedelta(days=9)
        assert entry.state.value == "manual" and entry.lookup_outcome.value == "not_covered"
        assert entry.recheck_next_at is None  # a forum is never re-checked
        assert s.scalar(sa.select(CaseEntryVersion.version).where(CaseEntryVersion.entry_id == entry.id)) == 1
        assert s.get(CaseEntryLookup, row.id).used_at is not None

        own = s.scalar(sa.select(CaseOwnership).where(CaseOwnership.case_id == case.id))
        assert own.role == OwnershipRole.PRIMARY and own.office_id == world.office(s, "EDU").id
        claim = _audits(s, "ownership.claim")[-1]
        assert claim.after["via"] == "entry"
        custody = s.get(Custody, case.id)
        assert custody.holder_membership_id == world.membership(s, "edu_off1").id  # decision 29
        assert _audits(s, "case_entry.created")[-1].after["state"] == "manual"
        assert s.scalar(sa.select(Event.id).where(Event.case_id == case.id, Event.type == "case_entered"))

        # the lookup is used once
        assert _err(_save, s, world, "edu_off1", row, values, settings, confirm=False).code == "lookup_used"
        # the same number again: already held by the department
        again = _lookup(s, world, "edu_off2", body, settings)
        assert again.outcome.value == "already_held" and again.found_case_id == case.id
        s.rollback()


def test_held_elsewhere_shows_only_a_summary_and_save_is_refused_ask_holder_alerts(world, settings):
    with world.Session() as s:
        court, ct = _forum(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 7, "year": 2025}
        row = _lookup(s, world, "edu_off1", body, settings)
        case = _save(s, world, "edu_off1", row, _values(court, ct, 7, 2025), settings, confirm=False).case

        other = _lookup(s, world, "health_off", body, settings)
        assert (
            other.outcome.value == "held_elsewhere" and other.held_by_office_id == world.office(s, "EDU").id
        )
        out = case_entry.lookup_out(s, other)
        assert out["found"] is None
        assert out["holder"]["department"]["code"] == "EDU" and out["holder"]["ref_no"] == case.ref_no
        assert out["holder"]["case_id"] is None  # no link into another department's case
        assert _err(
            _save, s, world, "health_off", other, _values(court, ct, 7, 2025), settings, confirm=False
        ).code == ("held_elsewhere")

        actor, user = world.actor(s, "health_off")
        with pytest.raises(WorkflowError) as exc:
            case_entry.ask_holder(s, actor, user, lookup_id=other.id, remark="short")
        assert exc.value.code == "bad_field"
        case_entry.ask_holder(
            s, actor, user, lookup_id=other.id, remark="This land case concerns our hospital site."
        )
        alert = s.scalar(sa.select(Alert).where(Alert.case_id == case.id, Alert.kind == "ownership"))
        assert (
            alert is not None
            and alert.data["event"] == "ask_holder"
            and alert.office_id == world.office(s, "EDU").id
        )
        assert _audits(s, "case_entry.ask_holder")[-1].after["holding_office_code"] == "EDU"
        assert (
            s.scalar(
                sa.select(CaseOwnership.id).where(
                    CaseOwnership.case_id == case.id, CaseOwnership.office_id == world.office(s, "HEALTH").id
                )
            )
            is None
        )
        assert _audits(s, "case_entry.ask_holder")[-1].after["lookup_id"] == str(other.id)
        # the department that holds it cannot ask itself: its own lookup is `already_held`, and another officer's
        # lookup is refused the same way
        actor, user = world.actor(s, "edu_off2")
        own = _lookup(s, world, "edu_off2", body, settings)
        assert own.outcome.value == "already_held"
        for lookup_id in (own.id, other.id):
            with pytest.raises(WorkflowError) as exc:
                case_entry.ask_holder(
                    s, actor, user, lookup_id=lookup_id, remark="Asking ourselves about it."
                )
            assert exc.value.code == "lookup_expired"
        s.rollback()


def test_lookup_validation(world, settings):
    with world.Session() as s:
        court, ct = _dc(s)
        hc_court = s.scalar(sa.select(Court).where(Court.est_code == "GAHC01"))
        actor, user = world.actor(s, "edu_off1")
        with pytest.raises(WorkflowError) as exc:
            case_entry.plan_lookup(s, user, {"court_id": str(court.id), "cnr": "GAHC010000012025"}, settings)
        assert exc.value.code == "cnr_court_mismatch"
        forum, _ = _forum(s)
        with pytest.raises(WorkflowError) as exc:
            case_entry.plan_lookup(s, user, {"court_id": str(forum.id), "cnr": "GAHC010000012025"}, settings)
        assert exc.value.code == "bad_field"
        with pytest.raises(
            WorkflowError
        ) as exc:  # no case types loaded for the High Court seat in this world
            case_entry.plan_lookup(
                s, user, {"court_id": str(hc_court.id), "number": 1, "year": 2026}, settings
            )
        assert exc.value.code == "no_case_types"
        with pytest.raises(WorkflowError) as exc:
            case_entry.plan_lookup(
                s,
                user,
                {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 0, "year": 2026},
                settings,
            )
        assert exc.value.code == "bad_field"
        s.rollback()


def test_entry_function_is_needed(world, settings):
    from aslms.services import access

    with world.Session() as s:
        court, ct = _forum(s)
        actor, user = world.actor(s, "dse_user")  # a directorate user does not hold cases.enter by default
        with pytest.raises(access.Forbidden):
            case_entry.plan_lookup(
                s,
                user,
                {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 1, "year": 2026},
                settings,
            )
        s.rollback()


# ------------------------------------------------------------------------------------------------ the court


def test_switched_off_court_is_unavailable_and_the_recheck_starts_in_an_hour(world, settings):
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 3, "year": 2024}
        row = _lookup(s, world, "edu_off1", body, settings)
        assert row.outcome.value == "unavailable" and row.reason == "napix_off" and row.calls == 0
        before = datetime.now(UTC)
        entry = _save(s, world, "edu_off1", row, _values(court, ct, 3, 2024), settings, confirm=False).entry
        assert entry.lookup_outcome.value == "unavailable"
        assert timedelta(minutes=55) < entry.recheck_next_at - before < timedelta(minutes=65)
        assert entry.recheck_daily_until == today_ist() + timedelta(days=settings.entry_recheck_daily_days)
        s.rollback()


def test_dc_search_by_number_finds_the_court_record_and_confirm_claims_it(world, settings, napix, on):
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 49, "year": 2023}
        row = _lookup(s, world, "edu_off1", body, settings, napix)
        assert row.outcome.value == "found" and row.calls >= 1
        found = s.get(Case, row.found_case_id)
        assert found.cnr == DC_CNR and found.court_id == court.id
        out = case_entry.lookup_out(s, row)
        assert out["found"]["cnr"] == DC_CNR and out["holder"] is None
        audit = _audits(s, "case.search_court")[-1]
        assert audit.after["via"] == "entry" and audit.after["calls"] == row.calls

        result = _save(s, world, "edu_off1", row, _values(court, ct, 49, 2023), settings, confirm=True)
        assert result.case.id == found.id and result.entry.state.value == "court"
        assert result.entry.recheck_next_at is None
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(Case)
                .where(Case.first_seen_source == FirstSeenSource.MANUAL)
            )
            == 0
        )
        own = s.scalar(
            sa.select(CaseOwnership).where(
                CaseOwnership.case_id == found.id, CaseOwnership.status == OwnershipStatus.ACTIVE
            )
        )
        assert own.office_id == world.office(s, "EDU").id

        # saving a found record as a manual case is refused
        row2 = _lookup(s, world, "health_off", body, settings, napix)
        assert row2.outcome.value == "held_elsewhere"  # answered from ASLMS, no second court call
        assert row2.calls == 0
        s.rollback()


def test_dc_search_not_found_then_manual_save_and_reuse_of_the_search(world, settings, napix, on):
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 9999999, "year": 2023}
        row = _lookup(s, world, "edu_off1", body, settings, napix)
        assert row.outcome.value == "not_found"
        assert _audits(s, "case.search_court")[-1].after["outcome"] == "not_found"
        again = _lookup(s, world, "edu_off1", body, settings, napix)
        assert again.outcome.value == "not_found" and again.calls == 0  # the same person's search is reused
        entry = _save(
            s, world, "edu_off1", again, _values(court, ct, 9999999, 2023), settings, confirm=False
        ).entry
        assert entry.state.value == "manual" and entry.lookup_outcome.value == "not_found"
        assert timedelta(hours=23) < entry.recheck_next_at - datetime.now(UTC) < timedelta(hours=25)
        s.rollback()


def test_dc_found_record_cannot_be_saved_as_manual(world, settings, napix, on):
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 49, "year": 2023}
        row = _lookup(s, world, "edu_off1", body, settings, napix)
        assert _err(
            _save, s, world, "edu_off1", row, _values(court, ct, 49, 2023), settings, confirm=False
        ).code == ("bad_values")
        # the identity must equal the lookup's
        assert _err(
            _save, s, world, "edu_off1", row, _values(court, ct, 50, 2023), settings, confirm=True
        ).code == ("bad_values")
        s.rollback()


def test_expired_lookup_is_refused(world, settings):
    with world.Session() as s:
        court, ct = _forum(s)
        row = _lookup(
            s,
            world,
            "edu_off1",
            {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 5, "year": 2026},
            settings,
        )
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        s.flush()
        assert _err(
            _save, s, world, "edu_off1", row, _values(court, ct, 5, 2026), settings, confirm=False
        ).code == ("lookup_expired")
        # another person's lookup is not theirs
        row.expires_at = datetime.now(UTC) + timedelta(minutes=5)
        s.flush()
        assert _err(
            _save, s, world, "edu_off2", row, _values(court, ct, 5, 2026), settings, confirm=False
        ).code == ("lookup_expired")
        s.rollback()


def test_manual_case_is_left_out_of_the_provisional_merge(world, settings):
    from aslms.services import case_dedupe

    with world.Session() as s:
        court, ct = _forum(s)
        row = _lookup(
            s,
            world,
            "edu_off1",
            {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 8, "year": 2026},
            settings,
        )
        case = _save(s, world, "edu_off1", row, _values(court, ct, 8, 2026), settings, confirm=False).case
        assert case_dedupe.is_manual(case)
        key = case_dedupe.number_key(court_id=court.id, case_no_text=case.case_no_text)
        assert case_dedupe.find_provisional(s, court.id, key) is None
        s.rollback()


def _hc_manual(s, world, settings, number=4321, year=2026):
    """A manual case at the High Court seat: the court switched off answers `unavailable`, so the officer saves it."""
    court, ct = _hc_type(s)
    body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": number, "year": year}
    row = _lookup(s, world, "edu_off1", body, settings)
    assert row.outcome.value == "unavailable" and row.calls == 0
    case = _save(s, world, "edu_off1", row, _values(court, ct, number, year), settings, confirm=False).case
    from aslms.services import case_dedupe

    assert case_dedupe.is_manual(case) and case.case_no_text == f"WP(C)/{number}/{year}"
    return court, case


def _case_count(s) -> int:
    return s.scalar(sa.select(sa.func.count()).select_from(Case))


def _still_manual(s, case_id):
    s.expire_all()
    case = s.get(Case, case_id)
    assert case.cnr is None and case.first_seen_source == FirstSeenSource.MANUAL
    assert case.merged_into_case_id is None
    return case


def test_manual_case_not_adopted_by_pipeline_causelist_row(world, settings):
    """A cause-list row with a manual case's number (no CNR) creates its own provisional case."""
    from aslms.domain.causelists import Causelist, ListSource, ListType
    from aslms.services.causelists import DayReport, apply_entries
    from tests.db.test_court_data_freshness import _entry, parsed

    with world.Session() as s:
        court, manual = _hc_manual(s, world, settings)
        before = _case_count(s)
        day = today_ist()
        listing = Causelist(
            court_id=court.id, list_date=day, list_type=ListType.DAILY, source=ListSource.NAPIX
        )
        s.add(listing)
        s.flush()
        report = DayReport(list_date=day)
        entry = _entry(1, None, court_no="3", case_no=manual.case_no_text, cnr=None)
        apply_entries(s, court, listing, parsed(day, [entry]), report=report)
        assert report.cases_new == 1 and _case_count(s) == before + 1
        new = s.scalar(sa.select(Case).where(Case.id != manual.id, Case.case_no_text == manual.case_no_text))
        assert new.first_seen_source == FirstSeenSource.CAUSELIST and new.cnr is None
        _still_manual(s, manual.id)
        s.rollback()


def test_manual_case_not_adopted_by_pipeline_search_row(world, settings):
    """A court search row with the manual case's number and a CNR creates its own case; the CNR never lands on the
    manual case, and the duplicate check leaves it alone."""
    from aslms.services import case_dedupe
    from aslms.services.court_search import store_search_rows

    with world.Session() as s:
        court, manual = _hc_manual(s, world, settings, number=4322)
        before = _case_count(s)
        cnr = "GAHC010043222026"
        report = store_search_rows(
            s,
            court,
            [{"cino": cnr, "type_name": "WP(C)", "reg_no": 4322, "reg_year": 2026, "case_type_id": 111}],
        )
        assert report.created == 1 and _case_count(s) == before + 1
        (found,) = report.cases
        assert found.id != manual.id and found.cnr == cnr
        assert found.first_seen_source == FirstSeenSource.SEARCH
        _still_manual(s, manual.id)
        key = case_dedupe.number_key(court_id=court.id, case_no_text=manual.case_no_text)
        assert case_dedupe.find_provisional(s, court.id, key) is None
        s.rollback()


# ------------------------------------------------------------------------------------------------ edit and update


def _manual(s, world, settings, number=21):
    court, ct = _forum(s)
    row = _lookup(
        s,
        world,
        "edu_off1",
        {"court_id": str(court.id), "case_type_id": str(ct.id), "number": number, "year": 2026},
        settings,
    )
    nxt = (today_ist() + timedelta(days=3)).isoformat()
    return (
        court,
        ct,
        _save(
            s,
            world,
            "edu_off1",
            row,
            _values(court, ct, number, 2026, next_hearing_date=nxt, next_purpose="Hearing"),
            settings,
            confirm=False,
        ),
    )


def test_edit_entry_makes_a_version_and_projects_it(world, settings):
    with world.Session() as s:
        court, ct, result = _manual(s, world, settings)
        actor, user = world.actor(s, "edu_admin")  # an officer of the owning department with its whole sight
        changes = {
            "parties": {
                "petitioners": [{"name": "Ram Das"}, {"name": "Shyam Das"}],
                "respondents": [{"name": "State of Assam"}],
            }
        }
        with pytest.raises(WorkflowError) as exc:
            case_entry.correct(s, actor, user, result.case, changes=changes, reason="typo")
        assert exc.value.code == "bad_field"
        entry = case_entry.correct(
            s, actor, user, result.case, changes=changes, reason="Second petitioner added"
        )
        assert entry.current_version == 2
        assert result.case.petitioner_summary == "Ram Das and 1 other"
        names = s.scalars(
            sa.select(CaseParty.name).where(CaseParty.case_id == result.case.id, CaseParty.is_current)
        ).all()
        assert set(names) == {"Ram Das", "Shyam Das", "State of Assam"}
        audit = _audits(s, "case_entry.corrected")[-1]
        assert audit.before == {
            "parties": {"petitioners": [{"name": "Ram Das"}], "respondents": [{"name": "State of Assam"}]}
        }
        assert audit.after["reason"] == "Second petitioner added"
        with pytest.raises(WorkflowError) as exc:
            case_entry.correct(s, actor, user, result.case, changes=changes, reason="Nothing new here")
        assert exc.value.code == "bad_values"

        detail = case_entry.entry_for_case(s, user, result.case)
        assert [v["kind"] for v in detail["versions"]] == ["entered", "corrected"]
        assert detail["versions"][1]["changed"] == ["parties"]

        # a person of another department may not see it
        actor, user = world.actor(s, "health_off")
        from aslms.services.visibility import NotVisibleCase

        with pytest.raises(NotVisibleCase):
            case_entry.correct(
                s, actor, user, result.case, changes={"subject": "x"}, reason="Not mine at all"
            )
        s.rollback()


def test_edit_entry_of_a_linked_case_changes_only_entry_fields(world, settings, napix, on):
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 49, "year": 2023}
        row = _lookup(s, world, "edu_off1", body, settings, napix)
        result = _save(s, world, "edu_off1", row, _values(court, ct, 49, 2023), settings, confirm=True)
        actor, user = world.actor(s, "edu_off1")
        with pytest.raises(WorkflowError) as exc:
            case_entry.correct(
                s, actor, user, result.case, changes={"number": 50}, reason="Wrong number typed"
            )
        assert exc.value.code == "court_field"
        entry = case_entry.correct(
            s, actor, user, result.case, changes={"subject": "Land acquisition"}, reason="Subject added"
        )
        assert entry.subject == "Land acquisition" and entry.current_version == 2
        s.rollback()


def test_update_after_hearing(world, settings):
    with world.Session() as s:
        court, ct, result = _manual(s, world, settings, number=31)
        case = result.case
        actor, user = world.actor(s, "edu_off1")
        hearing = today_ist() - timedelta(days=1)
        nxt = today_ist() + timedelta(days=20)
        with pytest.raises(WorkflowError) as exc:  # a next date needs its purpose
            case_entry.hearing_update(
                s,
                actor,
                user,
                case,
                {
                    "hearing_date": hearing,
                    "what_happened": "Adjourned",
                    "outcome": "adjourned",
                    "next_date": nxt,
                },
            )
        assert exc.value.code == "bad_field"
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": hearing,
                "what_happened": "Adjourned at request",
                "outcome": "adjourned",
                "next_date": nxt,
                "next_purpose": "Reply",
            },
        )
        row = s.scalar(sa.select(CaseHearing).where(CaseHearing.case_id == case.id))
        assert row.source == HearingSource.MANUAL and row.business_date == hearing and row.hearing_date == nxt
        assert case.next_hearing_on == nxt and case.last_hearing_date == hearing
        dates = s.scalars(sa.select(NextDate.next_date).where(NextDate.case_id == case.id)).all()
        assert nxt in dates
        entry = s.scalar(sa.select(CaseEntry).where(CaseEntry.case_id == case.id))
        assert entry.current_version == 2
        assert _audits(s, "case_entry.hearing_updated")[-1].after["next_date"] == nxt.isoformat()
        with pytest.raises(WorkflowError) as exc:
            case_entry.hearing_update(
                s,
                actor,
                user,
                case,
                {
                    "hearing_date": hearing,
                    "what_happened": "Again",
                    "outcome": "heard",
                    "no_date_reason": "Reserved",
                },
            )
        assert exc.value.code == "already_recorded"

        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": today_ist(),
                "what_happened": "Allowed",
                "outcome": "disposed",
                "decision_date": today_ist(),
                "disposal_nature": "Allowed",
            },
        )
        assert case.status == CaseStatus.DISPOSED and case.disposal_nature == "Allowed"
        assert case.next_hearing_on is None  # the disposal ends the date it was adjourned to (decision 42)
        assert s.scalar(sa.select(Event.id).where(Event.case_id == case.id, Event.type == "status_changed"))
        s.rollback()


def test_update_after_hearing_beside_the_courts_row(world, settings):
    """Design show-business-row-fixes, decision 2: an officer records a hearing whose court row already holds the same
    (date, purpose); both rows are kept and the court's row is not written."""
    with world.Session() as s:
        _court, _ct, result = _manual(s, world, settings, number=33)
        case = result.case
        actor, user = world.actor(s, "edu_off1")
        hearing = today_ist() - timedelta(days=1)
        court_row = CaseHearing(
            case_id=case.id, business_date=hearing, purpose="Reply", source=HearingSource.DOSSIER
        )
        s.add(court_row)
        s.flush()
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": hearing,
                "what_happened": "Adjourned at request",
                "outcome": "adjourned",
                "next_date": today_ist() + timedelta(days=20),
                "next_purpose": "Reply",
            },
        )
        rows = s.scalars(
            sa.select(CaseHearing)
            .where(CaseHearing.case_id == case.id)
            .execution_options(populate_existing=True)
        ).all()
        assert sorted((r.source, r.purpose) for r in rows) == [
            (HearingSource.DOSSIER, "Reply"),
            (HearingSource.MANUAL, "Reply"),
        ]
        assert court_row.business_text is None and court_row.hearing_date is None
        s.rollback()


def test_update_after_hearing_records_entered_date(world, settings):
    """Design next-date-direct-followups-2, decision 5: the holder's new date from Update After Hearing is recorded in
    the case history as an entered date, with the person, the acting office and the purpose given."""
    from aslms.domain.reference import EventType

    with world.Session() as s:
        court, ct, result = _manual(s, world, settings, number=33)
        case = result.case
        first = case.next_hearing_on
        changes = lambda: list(  # noqa: E731
            s.scalars(
                sa.select(Event)
                .where(Event.case_id == case.id, Event.type == EventType.NEXT_HEARING_CHANGED)
                .order_by(Event.id)
            )
        )
        assert changes() == []  # the entry's first date is not a change
        actor, user = world.actor(s, "edu_off1")
        nxt = today_ist() + timedelta(days=20)
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": today_ist() - timedelta(days=1),
                "what_happened": "Adjourned at request",
                "outcome": "adjourned",
                "next_date": nxt,
                "next_purpose": "Reply",
            },
        )
        (event,) = changes()
        p = event.payload
        assert (p["source"], p["from_date"], p["to_date"]) == (
            "entered_date",
            first.isoformat(),
            nxt.isoformat(),
        )
        assert (p["from_basis"], p["to_basis"], p["to_corrected"]) == ("manual", "manual", False)
        assert p["office_code"] == "EDU" and p["reason"] == "Reply"
        assert event.actor_user_id == user.id
        s.rollback()


def test_update_after_hearing_is_for_manual_cases_only(world, settings):
    with world.Session() as s:
        case = make_case(s)
        actor, user = world.actor(s, "edu_admin")
        ownership.claim(s, actor, user, case, office_code="EDU")
        with pytest.raises(WorkflowError) as exc:
            case_entry.hearing_update(
                s,
                actor,
                user,
                case,
                {
                    "hearing_date": today_ist(),
                    "what_happened": "Heard",
                    "outcome": "heard",
                    "no_date_reason": "Reserved",
                },
            )
        assert exc.value.code == "not_manual"
        s.rollback()


def test_values_need_a_cnr_or_a_number():
    with pytest.raises(WorkflowError) as exc:
        case_entry.parse_values({"court_id": "0190a1b2-0000-7000-8000-000000000001"})
    assert exc.value.code == "bad_values"
    with pytest.raises(WorkflowError):
        case_entry.parse_values({"court_id": "0190a1b2-0000-7000-8000-000000000001", "cnr": "bad"})
    v = case_entry.parse_values(
        {"court_id": "0190a1b2-0000-7000-8000-000000000001", "cnr": "askm010024792023"}
    )
    assert v.cnr == DC_CNR


# ------------------------------------------------------------------------------------------------ more of the list


def test_lookup_several_rows_candidates_then_confirm_one(world, settings, napix, on, monkeypatch):
    from aslms.integration.napix.dc import NapixDistrictCourt

    rows = [
        {
            "cino": "ASKM010024792023",
            "type_name": "L A Reference Case",
            "reg_no": "49",
            "reg_year": "2023",
            "pet_name": "Elu Phukan",
            "res_name": "The Deputy Commissioner",
        },
        {
            "cino": "ASKM010099992023",
            "type_name": "L A Reference Case",
            "reg_no": "49",
            "reg_year": "2023",
            "pet_name": "Another Person",
            "res_name": "The Deputy Commissioner",
        },
    ]

    async def two(self, est_code, case_type, reg_no, reg_year):
        return rows

    monkeypatch.setattr(NapixDistrictCourt, "search_case_number", two)
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 49, "year": 2023}
        row = _lookup(s, world, "edu_off1", body, settings, napix)
        assert row.outcome.value == "found" and row.found_case_id is None
        assert {c["cnr"] for c in row.candidates} == {r["cino"] for r in rows}
        assert _err(
            _save, s, world, "edu_off1", row, _values(court, ct, 49, 2023), settings, confirm=True
        ).code == ("bad_values")  # a candidate must be chosen
        result = _save(
            s,
            world,
            "edu_off1",
            row,
            _values(court, ct, 49, 2023),
            settings,
            confirm=True,
            candidate_cnr="ASKM010099992023",
        )
        assert result.case.cnr == "ASKM010099992023" and result.entry.state.value == "court"
        s.rollback()


def test_lookup_unavailable_for_the_hourly_limit_and_a_timeout(world, napix, on, monkeypatch):
    from aslms.integration.napix.dc import NapixDistrictCourt

    limited = Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        redis_url=None,
        napix_search_per_user_hour=0,
    )
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 49, "year": 2023}
        row = _lookup(s, world, "edu_off1", body, limited, napix)
        assert row.outcome.value == "unavailable" and row.reason == "search_limit" and row.calls == 0

        async def slow(self, *args):
            await asyncio.sleep(5)
            return []

        monkeypatch.setattr(NapixDistrictCourt, "search_case_number", slow)
        quick = Settings(
            _env_file=None,
            aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
            redis_url=None,
            napix_search_timeout_seconds=1,
        )
        row = _lookup(s, world, "edu_off1", body, quick, napix)
        assert row.outcome.value == "unavailable" and row.reason == "timeout"
        s.rollback()


def test_typed_cnr_never_in_cases_cnr_and_found_again_by_it(world, settings):
    with world.Session() as s:
        court, ct = _dc(s)
        row = _lookup(s, world, "edu_off1", {"court_id": str(court.id), "cnr": DC_CNR}, settings)
        assert row.outcome.value == "unavailable"  # the court is switched off in tests
        values = {
            "court_id": str(court.id),
            "cnr": DC_CNR,
            "parties": {"petitioners": [{"name": "Elu Phukan"}]},
        }
        result = _save(s, world, "edu_off1", row, values, settings, confirm=False)
        assert result.case.cnr is None and result.entry.typed_cnr == DC_CNR
        again = _lookup(s, world, "health_off", {"court_id": str(court.id), "cnr": DC_CNR}, settings)
        assert again.outcome.value == "held_elsewhere" and again.found_case_id == result.case.id
        s.rollback()


def test_save_by_an_officer_without_cases_claim(world, settings):
    from aslms.services import access

    with world.Session() as s:
        court, ct = _forum(s)
        actor, user = world.actor(s, "edu_off1")
        assert not access.has(s, user, access.Permission.CASES_CLAIM)
        row = _lookup(
            s,
            world,
            "edu_off1",
            {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 61, "year": 2026},
            settings,
        )
        assert _save(s, world, "edu_off1", row, _values(court, ct, 61, 2026), settings, confirm=False).case
        with pytest.raises(access.Forbidden):  # cases.enter grants no claim of another case
            ownership.claim(s, actor, user, make_case(s), office_code="EDU")
        s.rollback()


def test_dossier_ref_refuses_a_manual_case_and_versions_are_append_only(world, settings):
    from aslms.services import napix_admin

    with world.Session() as s:
        court, ct, result = _manual(s, world, settings, number=71)
        with pytest.raises(napix_admin.ManualEntry):
            napix_admin.dossier_ref(s, result.case)
        with pytest.raises(sa.exc.DBAPIError):
            with s.begin_nested():
                s.execute(
                    sa.text("UPDATE case_entry_versions SET reason = 'x' WHERE entry_id = :e"),
                    {"e": result.entry.id},
                )
        with pytest.raises(sa.exc.DBAPIError):
            with s.begin_nested():
                s.execute(
                    sa.text("DELETE FROM case_entry_versions WHERE entry_id = :e"), {"e": result.entry.id}
                )
        s.rollback()


def test_insights_entry_group_and_the_data_health_block(world, settings):
    from aslms.domain.insights import InsightCaseFact, InsightGroup
    from aslms.services import data_health, insights_facts

    with world.Session() as s:
        group = s.scalar(
            sa.select(InsightGroup).where(InsightGroup.kind == "subject", InsightGroup.is_active)
        )
        if group is None:
            group = InsightGroup(kind="subject", code="land", label="Land")
            s.add(group)
            s.flush()
        court, ct = _forum(s)
        row = _lookup(
            s,
            world,
            "edu_off1",
            {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 81, "year": 2026},
            settings,
        )
        case = _save(
            s,
            world,
            "edu_off1",
            row,
            _values(court, ct, 81, 2026, insight_group_id=str(group.id)),
            settings,
            confirm=False,
        ).case
        insights_facts.refresh(s)
        fact = s.scalar(sa.select(InsightCaseFact).where(InsightCaseFact.case_id == case.id))
        assert fact is not None and fact.entry_group_id == group.id

        block = data_health.manual_entries(s, datetime.now(UTC))
        assert block["manual"] >= 1 and block["by_family"]["none"] >= 1
        s.rollback()


def test_lookup_found_by_cnr_at_a_high_court_seat(world, settings, napix, on):
    with world.Session() as s:
        seat = s.scalar(sa.select(Court).where(Court.est_code == "GAHC03"))  # seeded with the seats
        cnr = "GAHC030001232024"
        row = _lookup(s, world, "edu_off1", {"court_id": str(seat.id), "cnr": cnr}, settings, napix)
        assert row.outcome.value == "found" and row.calls >= 1
        found = s.get(Case, row.found_case_id)
        assert found.cnr == cnr
        assert _audits(s, "case.search_court")[-1].after["via"] == "entry"
        s.rollback()


# ------------------------------------------------------------------------------------------------ tester additions


def test_save_duplicate_rechecked_under_lock(world, settings):
    """Two saves of the same number at once: the advisory lock serialises them, one wins, the other gets 409."""
    import threading

    with world.Session() as s:
        court, ct = _forum(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 31, "year": 2026}
        row_a = _lookup(s, world, "edu_off1", body, settings)
        row_b = _lookup(s, world, "edu_off2", body, settings)
        assert row_a.outcome.value == row_b.outcome.value == "not_covered"
        values = _values(court, ct, 31, 2026)
        s.commit()
        ids = (row_a.id, row_b.id)

    results: dict[str, object] = {}
    first_saved = threading.Event()
    release = threading.Event()

    def first():
        with world.Session() as s1:
            actor, user = world.actor(s1, "edu_off1")
            r = case_entry.save(
                s1, actor, user, lookup_id=ids[0], values=values, settings=settings, confirm=False
            )
            results["first"] = r.case.id
            first_saved.set()
            release.wait(10)
            s1.commit()

    def second():
        first_saved.wait(10)
        with world.Session() as s2:
            actor, user = world.actor(s2, "edu_off2")
            try:
                case_entry.save(
                    s2, actor, user, lookup_id=ids[1], values=values, settings=settings, confirm=False
                )
                results["second"] = "saved"
            except WorkflowError as exc:
                results["second"] = exc.code
            s2.rollback()

    t1, t2 = threading.Thread(target=first), threading.Thread(target=second)
    t1.start()
    t2.start()
    import time

    time.sleep(1.0)  # the second is waiting on the lock, not finished
    assert "second" not in results
    release.set()
    t1.join(15)
    t2.join(15)
    assert "first" in results
    assert results["second"] == "already_held"
    with world.Session() as s:
        n = s.scalar(sa.select(sa.func.count()).select_from(Case).where(Case.ref_no.like("ASLMS/CATG/%")))
        assert n == 1


def test_entered_case_never_in_pool(world, settings):
    from aslms.services import inbox

    with world.Session() as s:
        court, ct = _forum(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 41, "year": 2026}
        row = _lookup(s, world, "edu_off1", body, settings)
        case = _save(s, world, "edu_off1", row, _values(court, ct, 41, 2026), settings, confirm=False).case
        s.flush()
        ids = s.scalars(inbox.pool_stmt(s).where(Case.id == case.id).with_only_columns(Case.id)).all()
        assert ids == []  # claimed by the entering department from the first moment
        s.rollback()


def test_correction_needs_a_reason(world, settings):
    with world.Session() as s:
        court, ct = _forum(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 51, "year": 2026}
        row = _lookup(s, world, "edu_off1", body, settings)
        result = _save(s, world, "edu_off1", row, _values(court, ct, 51, 2026), settings, confirm=False)
        actor, user = world.actor(s, "edu_off1")
        for reason in (None, "", "    ", "x" * 501):
            assert (
                _err(
                    case_entry.correct, s, actor, user, result.case, changes={"subject": "S"}, reason=reason
                ).code
                == "bad_field"
            )
        s.rollback()


# ------------------------------------------------------------------------------------------------ review fixes


def test_manual_cases_queue_no_first_fetch_and_are_no_data_gap(world, settings):
    """Decision 37 (review finding 1): the Sunday first-fetch sweep, Data Gaps and the load report leave out a case
    entered by hand with no court CNR; a court case never fetched is still queued."""
    from aslms.domain.ops import FetchKind, FetchQueueItem
    from aslms.services import data_load, load_report, tracking

    with world.Session() as s:
        _court, _ct, forum = _manual(s, world, settings, number=13)
        _hc_court, hc_case = _hc_manual(s, world, settings)
        court_case = make_case(s, case_no="WP(C)/77/2026")
        court_case.cnr, court_case.last_full_refresh_at = None, None
        s.flush()
        refs = tracking.never_fetched_refs(s)
        assert not any(forum.case.case_no_text in r for r in refs)
        assert not any(hc_case.case_no_text in r for r in refs)
        assert not any(r.startswith("None|") for r in refs)
        assert "GAHC01|WP(C)/77/2026" in refs
        tracking.enqueue_first_fetches(s)
        queued = set(s.scalars(sa.select(FetchQueueItem.ref).where(FetchQueueItem.kind == FetchKind.DOSSIER)))
        assert not any(hc_case.case_no_text in r or forum.case.case_no_text in r for r in queued)

        result = data_load.gaps(s, settings, "cases", limit=200)
        ids = {str(i["case"]["id"]) for i in result["items"]}
        assert str(forum.case.id) not in ids and str(hc_case.id) not in ids

        cases = load_report.report(s)["cases"]
        assert cases["entered_by_hand"] == 2
        assert cases["provisional_without_cnr"] == s.scalar(
            sa.select(sa.func.count())
            .select_from(Case)
            .where(
                Case.is_provisional,
                Case.cnr.is_(None),
                Case.first_seen_source != FirstSeenSource.MANUAL,
                Case.merged_into_case_id.is_(None),
            )
        )
        s.rollback()


def test_edit_entry_after_the_stored_next_hearing_has_passed(world, settings, monkeypatch):
    """Decision 38 (review finding 2): a next hearing stored earlier that has since passed does not block correcting
    another field; a new next hearing in the past is still refused."""
    with world.Session() as s:
        _court, _ct, result = _manual(s, world, settings, number=31)  # next hearing 3 days ahead
        later = today_ist() + timedelta(days=5)
        monkeypatch.setattr(case_entry, "today_ist", lambda: later)  # the date has gone by
        actor, user = world.actor(s, "edu_off1")
        entry = case_entry.correct(
            s, actor, user, result.case, changes={"subject": "Land acquisition"}, reason="fixing subject"
        )
        assert entry.subject == "Land acquisition" and entry.current_version == 2
        err = _err(
            case_entry.correct,
            s,
            actor,
            user,
            result.case,
            changes={"next_hearing_date": (later - timedelta(days=1)).isoformat()},
            reason="moving the date",
        )
        assert err.code == "bad_values" and "past" in str(err)
        s.rollback()


def _open_manual(s, case):
    return s.scalars(
        sa.select(NextDate.next_date).where(
            NextDate.case_id == case.id,
            NextDate.source == NextDateSource.MANUAL,
            NextDate.review_status.in_(["not_needed", "pending", "confirmed"]),
        )
    ).all()


def test_clearing_the_next_hearing_or_a_disposal_ends_the_manual_date(world, settings):
    """Review finding 1 (decisions 36, 38 and 42): the projection closes the open manual date when the entry no
    longer has a next hearing (the date cleared, or the case disposed); the same date entered again reopens its row."""
    with world.Session() as s:
        _court, _ct, result = _manual(s, world, settings, number=41)  # next hearing 3 days ahead
        case = result.case
        first = today_ist() + timedelta(days=3)
        assert case.next_hearing_on == first
        actor, user = world.actor(s, "edu_off1")
        case_entry.correct(
            s, actor, user, case, changes={"next_hearing_date": None}, reason="No date was given"
        )
        assert case.next_hearing_on is None and _open_manual(s, case) == []
        closed = _audits(s, "next_date.superseded_by_entry")[-1]
        assert closed.case_id == case.id and closed.after["replaced_by"]["basis"] == "entry"

        case_entry.correct(
            s, actor, user, case, changes={"next_hearing_date": first.isoformat()}, reason="The date stands"
        )
        assert case.next_hearing_on == first and _open_manual(s, case) == [first]
        assert _audits(s, "next_date.reopened")[-1].case_id == case.id

        later = today_ist() + timedelta(days=20)
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": today_ist() - timedelta(days=1),
                "what_happened": "Adjourned at request",
                "outcome": "adjourned",
                "next_date": later,
                "next_purpose": "Reply",
            },
        )
        assert case.next_hearing_on == later and _open_manual(s, case) == [later]
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": today_ist(),
                "what_happened": "Allowed",
                "outcome": "disposed",
                "decision_date": today_ist(),
                "disposal_nature": "Allowed",
            },
        )
        assert case.status == CaseStatus.DISPOSED and case.next_hearing_on is None
        assert _open_manual(s, case) == []
        s.rollback()


def test_dc_lookup_is_held_while_the_switch_is_off(world, settings, napix, monkeypatch):
    """Review finding 4 of round 3: with `DC_LOOKUPS_LIVE` off (round 4 turns it on) a District Court lookup makes no
    court call; it is `unavailable` (`napix_off`), and the save starts the re-check ladder with its first re-check
    queued an hour later (owner decision 21)."""
    from aslms.domain.ops import FetchKind, FetchQueueItem

    assert case_entry.DC_LOOKUPS_LIVE is True  # round 4: District Court lookups are live
    monkeypatch.setattr(Settings, "napix_configured", property(lambda self: True))
    monkeypatch.setattr(case_entry, "DC_LOOKUPS_LIVE", False)
    gw = napix[0]
    with world.Session() as s:
        court, ct = _dc(s)
        body = {"court_id": str(court.id), "case_type_id": str(ct.id), "number": 49, "year": 2023}
        row = _lookup(s, world, "edu_off1", body, settings, napix)
        assert row.outcome.value == "unavailable" and row.reason == "napix_off" and row.calls == 0
        assert gw.seen == [] and _audits(s, "case.search_court") == []
        result = _save(s, world, "edu_off1", row, _values(court, ct, 49, 2023), settings, confirm=False)
        entry = s.scalar(sa.select(CaseEntry).where(CaseEntry.case_id == result.case.id))
        assert entry.recheck_next_at is not None
        item = s.scalar(
            sa.select(FetchQueueItem).where(
                FetchQueueItem.kind == FetchKind.ENTRY_RECHECK, FetchQueueItem.ref == str(entry.id)
            )
        )
        assert item is not None and item.not_before == entry.recheck_next_at and item.priority == 90
        s.rollback()
