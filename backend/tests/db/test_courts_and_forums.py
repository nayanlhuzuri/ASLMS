"""Courts and forums (design `manual-case-entry`, round 2, row 294 `courts-and-forums`, "Tests"): the family checks of
`courts` and `case_types`, the seeded Supreme Court and High Court families, the Courts and Forums service (forums
only, codes, names, open cases, audit rows), forum case types, the Load Case Types queueing and the picker readers."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from aslms.domain.cases import Case, FirstSeenSource
from aslms.domain.courts import CaseType, CaseTypeSource, Court, CourtLevel, NapixFamily
from aslms.domain.events import AuditLog
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem
from aslms.domain.org import PermissionEffect
from aslms.domain.reference import Permission
from aslms.services import access, courts_admin, queue
from aslms.services.access import ReservedFunction
from aslms.services.courts_admin import CourtsError
from aslms.services.refno import allocate_case_ref_no
from aslms.services.seed import seed_all


def _audit(s, action: str) -> list[AuditLog]:
    return list(s.scalars(sa.select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at)))


def _err(fn, *args, **kw) -> CourtsError:
    with pytest.raises(CourtsError) as exc:
        fn(*args, **kw)
    return exc.value


def _dc_court(s, est="ASKM01", dist=322) -> Court:
    c = Court(
        est_code=est,
        name="Dist Judge and Addl Dist Judges",
        court_level=CourtLevel.DC,
        napix_family=NapixFamily.DC,
        ref_code=est,
        dc_dist_code=dist,
        dc_dist_name="Kamrup Metro",
    )
    s.add(c)
    s.flush()
    return c


def _manual_case(s, court: Court, no: int) -> Case:
    case = Case(
        cnr=None,
        court_id=court.id,
        case_no_text=f"OA/{no}/2026",
        ref_no=allocate_case_ref_no(s, court),
        first_seen_source=FirstSeenSource.MANUAL,
        is_provisional=True,
    )
    s.add(case)
    s.flush()
    return case


# ------------------------------------------------------------------------------------------------ the table


def test_seed_supreme_court_and_high_court_families(clean_db):
    with clean_db() as s:
        sci = s.scalar(sa.select(Court).where(Court.ref_code == "SCI"))
        assert sci is not None and sci.court_level == CourtLevel.SC
        assert sci.napix_family is None and sci.est_code is None and sci.name == "Supreme Court of India"
        seats = s.scalars(sa.select(Court).where(Court.court_level == CourtLevel.HC)).all()
        assert len(seats) == 4 and {c.napix_family for c in seats} == {NapixFamily.HC}
        assert {c.ref_code for c in seats} == {"GHC"}
        seed_all(s)  # a second seed adds nothing
        assert s.scalar(sa.select(sa.func.count()).select_from(Court).where(Court.ref_code == "SCI")) == 1
        s.rollback()


def test_courts_family_checks(clean_db):
    with clean_db() as s:
        bad = [
            # a District Court without a family
            dict(est_code=None, napix_family=None, court_level=CourtLevel.DC, ref_code="DCX"),
            # a family without an establishment code
            dict(est_code=None, napix_family=NapixFamily.DC, court_level=CourtLevel.DC, ref_code="DCY"),
            # a District Court family on a High Court level
            dict(
                est_code="ASXX01", napix_family=NapixFamily.DC, court_level=CourtLevel.HC, ref_code="ASXX01"
            ),
            # an establishment code on a forum
            dict(est_code="ASXX02", napix_family=None, court_level=CourtLevel.TRIBUNAL, ref_code="ASXX02"),
        ]
        for kw in bad:
            with pytest.raises(IntegrityError):
                with s.begin_nested():
                    s.add(Court(name="Test", **kw))
                    s.flush()
        _dc_court(s)  # a well-formed District Court
        s.rollback()


def test_case_type_source_checks(clean_db):
    with clean_db() as s:
        sci = s.scalar(sa.select(Court).where(Court.ref_code == "SCI"))
        for kw in (
            dict(source=CaseTypeSource.ADMIN, case_type_code=5),  # an admin type carries no court code
            dict(source=CaseTypeSource.NAPIX, case_type_code=None),  # a master type always does
        ):
            with pytest.raises(IntegrityError):
                with s.begin_nested():
                    s.add(CaseType(court_id=sci.id, type_name="SLP", short_name="SLP", **kw))
                    s.flush()
        s.add(CaseType(court_id=sci.id, type_name="SLP", short_name="SLP", source=CaseTypeSource.ADMIN))
        s.flush()
        with pytest.raises(IntegrityError):  # one admin short name per court, whatever its case
            with s.begin_nested():
                s.add(
                    CaseType(court_id=sci.id, type_name="slp", short_name="slp", source=CaseTypeSource.ADMIN)
                )
                s.flush()
        s.rollback()


# ------------------------------------------------------------------------------------------------ the function


def test_admin_courts_reserved_for_no_type(world):
    with world.Session() as s:
        assert access.has(s, world.user(s, "root"), Permission.ADMIN_COURTS)
        for key in ("oversight", "edu_admin", "central_op", "edu_auditor", "edu_off1"):
            assert not access.has(s, world.user(s, key), Permission.ADMIN_COURTS), key
        actor, root = world.actor(s, "root")
        with pytest.raises(ReservedFunction):
            access.set_override(
                s,
                actor,
                root,
                world.membership(s, "central_op"),
                Permission.ADMIN_COURTS,
                PermissionEffect.GRANT,
            )
        s.rollback()


# ------------------------------------------------------------------------------------------------ forums


def test_forum_create_update_audited(world):
    with world.Session() as s:
        actor, _ = world.actor(s, "root")
        cat = courts_admin.create_forum(
            s,
            actor,
            name="  Central Administrative Tribunal,   Guwahati Bench ",
            level="tribunal",
            ref_code="cat",
        )
        assert cat.name == "Central Administrative Tribunal, Guwahati Bench" and cat.ref_code == "CAT"
        assert cat.napix_family is None and cat.est_code is None and cat.created_by == actor.user_id
        assert (
            _err(courts_admin.create_forum, s, actor, name="X", level="dc", ref_code="XDC").code
            == "bad_level"
        )
        assert (
            _err(courts_admin.create_forum, s, actor, name="X", level="nope", ref_code="XDC").code
            == "bad_level"
        )
        for code in ("GOA", "1AB", "A", "ABCDEFGHIJK", "A-B"):
            assert (
                _err(courts_admin.create_forum, s, actor, name="X", level="other", ref_code=code).code
                == "bad_code"
            )
        for code in ("CAT", "GHC", "SCI", "EDU"):  # another forum, the High Court, the seed, an office
            e = _err(courts_admin.create_forum, s, actor, name="X", level="other", ref_code=code)
            assert (e.code, e.http_status) == ("code_taken", 409), code
        e = _err(
            courts_admin.create_forum,
            s,
            actor,
            name="central administrative tribunal, guwahati bench",
            level="tribunal",
            ref_code="CAT2",
        )
        assert (e.code, e.http_status) == ("name_taken", 409)
        courts_admin.update_forum(s, actor, cat.id, short_name="CAT Guwahati", place="Guwahati")
        courts_admin.update_forum(
            s, actor, cat.id, short_name="CAT Guwahati"
        )  # nothing changed: nothing written
        courts_admin.update_forum(s, actor, cat.id, ref_code="CATG")
        assert cat.ref_code == "CATG" and cat.bench_location == "Guwahati"
        created, updated = _audit(s, "court.created"), _audit(s, "court.updated")
        assert len(created) == 1 and created[0].after["ref_code"] == "CAT" and created[0].entity_id == cat.id
        assert len(updated) == 2 and updated[0].after["short_name"] == "CAT Guwahati"
        assert updated[1].before["ref_code"] == "CAT" and updated[1].after["ref_code"] == "CATG"
        s.rollback()


def test_forum_code_locked_once_used_and_napix_courts_refused(world):
    with world.Session() as s:
        actor, _ = world.actor(s, "root")
        sci = s.scalar(sa.select(Court).where(Court.ref_code == "SCI"))
        _manual_case(s, sci, 1)
        e = _err(courts_admin.update_forum, s, actor, sci.id, ref_code="SCOI")
        assert (e.code, e.http_status, e.extra["cases"]) == ("code_in_use", 409, 1)
        courts_admin.update_forum(s, actor, sci.id, short_name="SC")  # other fields still change
        ghc = s.scalar(sa.select(Court).where(Court.est_code == "GAHC01"))
        dc = _dc_court(s)
        for court in (ghc, dc):
            assert _err(courts_admin.update_forum, s, actor, court.id, name="X").code == "not_forum"
            assert _err(courts_admin.deactivate_forum, s, actor, court.id, "why").code == "not_forum"
            assert _err(courts_admin.create_case_type, s, actor, court.id, short_name="X").code == "not_forum"
        import uuid

        assert _err(courts_admin.update_forum, s, actor, uuid.uuid4(), name="X").http_status == 404
        s.rollback()


def test_forum_deactivate_refused_with_open_manual_cases(world):
    with world.Session() as s:
        actor, _ = world.actor(s, "root")
        cat = courts_admin.create_forum(
            s, actor, name="Assam Administrative Tribunal", level="tribunal", ref_code="AAT"
        )
        _manual_case(s, cat, 7)
        _manual_case(s, cat, 8)
        assert _err(courts_admin.deactivate_forum, s, actor, cat.id, "").code == "bad_reason"
        e = _err(courts_admin.deactivate_forum, s, actor, cat.id, "merged")
        assert (e.code, e.http_status, e.extra["cases"]) == ("open_cases", 409, 2)
        other = courts_admin.create_forum(s, actor, name="Other Forum", level="other", ref_code="OTHF")
        courts_admin.deactivate_forum(s, actor, other.id, "entered by mistake")
        assert not other.is_active and other.deactivated_at is not None
        # a forum of the same name can be added while it is inactive, and then it cannot come back
        twin = courts_admin.create_forum(s, actor, name="OTHER FORUM", level="other", ref_code="OTHF2")
        assert _err(courts_admin.reactivate_forum, s, actor, other.id, "back").code == "name_taken"
        courts_admin.deactivate_forum(s, actor, twin.id, "duplicate")
        courts_admin.reactivate_forum(s, actor, other.id, "needed again")
        assert other.is_active and other.deactivated_at is None
        deact = _audit(s, "court.deactivated")
        assert [a.after["reason"] for a in deact] == ["entered by mistake", "duplicate"]
        assert _audit(s, "court.reactivated")[0].after["reason"] == "needed again"
        assert s.get(Court, other.id) is not None  # never deleted
        s.rollback()


# ------------------------------------------------------------------------------------------------ forum case types


def test_forum_case_types(world):
    with world.Session() as s:
        actor, _ = world.actor(s, "root")
        sci = s.scalar(sa.select(Court).where(Court.ref_code == "SCI"))
        slp = courts_admin.create_case_type(
            s, actor, sci.id, short_name="SLP(C)", full_name="Special Leave Petition"
        )
        assert slp.source == CaseTypeSource.ADMIN and slp.case_type_code is None
        assert slp.type_name == "SLP(C) : Special Leave Petition"
        e = _err(courts_admin.create_case_type, s, actor, sci.id, short_name="slp(c)")
        assert (e.code, e.http_status) == ("name_taken", 409)
        wp = courts_admin.create_case_type(s, actor, sci.id, short_name="WP(C)")
        assert wp.type_name == "WP(C)" and wp.full_name is None
        assert _err(courts_admin.update_case_type, s, actor, wp.id, short_name="SLP(C)").code == "name_taken"
        courts_admin.update_case_type(s, actor, wp.id, full_name="Writ Petition (Civil)")
        assert wp.type_name == "WP(C) : Writ Petition (Civil)"
        courts_admin.set_case_type_active(s, actor, wp.id, False, "not used")
        listed = courts_admin.court_case_types(s, sci)
        assert [t["short_name"] for t in listed["items"]] == ["SLP(C)"] and listed["loaded"] is True
        every = courts_admin.court_case_types(s, sci, active_only=False)
        assert len(every["items"]) == 2
        courts_admin.set_case_type_active(s, actor, wp.id, True)
        assert [
            len(_audit(s, f"case_type.{a}")) for a in ("created", "updated", "deactivated", "reactivated")
        ] == [
            2,
            1,
            1,
            1,
        ]
        assert _audit(s, "case_type.deactivated")[0].after["reason"] == "not used"
        # a master case type is kept by the masters sync
        ghc = s.scalar(sa.select(Court).where(Court.est_code == "GAHC01"))
        master = CaseType(court_id=ghc.id, case_type_code=999, type_name="ZZ", short_name="ZZ")
        s.add(master)
        s.flush()
        assert _err(courts_admin.update_case_type, s, actor, master.id, short_name="Y").code == "not_forum"
        assert _err(courts_admin.set_case_type_active, s, actor, master.id, False).code == "not_forum"
        s.rollback()


# ------------------------------------------------------------------------------------------------ load case types


def test_queue_case_types_only_enqueues(world):
    with world.Session() as s:
        actor, _ = world.actor(s, "root")
        dc = _dc_court(s)
        seat = s.scalar(sa.select(Court).where(Court.est_code == "GAHC03"))
        out = courts_admin.queue_case_types(s, actor, dc.id)
        assert out == {"queued": True, "ref": "dc_case_types:ASKM01"}
        assert courts_admin.queue_case_types(s, actor, seat.id)["ref"] == "hc_case_types:GAHC03"
        row = s.scalar(
            sa.select(FetchQueueItem).where(
                FetchQueueItem.kind == FetchKind.MASTERS, FetchQueueItem.ref == "dc_case_types:ASKM01"
            )
        )
        assert row.lane == FetchLane.DAILY and row.priority == queue.PRIORITY["masters_dc"]
        assert row.requested_by is None
        sci = s.scalar(sa.select(Court).where(Court.ref_code == "SCI"))
        assert _err(courts_admin.queue_case_types, s, actor, sci.id).code == "not_napix"
        audits = _audit(s, "court.case_types_requested")
        assert [a.after["ref"] for a in audits] == ["dc_case_types:ASKM01", "hc_case_types:GAHC03"]
        assert courts_admin.court_case_types(s, dc)["loaded"] is False
        s.rollback()


# ------------------------------------------------------------------------------------------------ readers


def test_reference_and_admin_lists(world):
    with world.Session() as s:
        actor, _ = world.actor(s, "root")
        dc = _dc_court(s)
        cat = courts_admin.create_forum(s, actor, name="Consumer Commission", level="other", ref_code="CDRC")
        courts_admin.deactivate_forum(s, actor, cat.id, "test")
        picks = courts_admin.reference_courts(s)
        codes = [c["ref_code"] for c in picks]
        assert "SCI" in codes and "ASKM01" in codes and "CDRC" not in codes and codes.count("GHC") == 4
        assert [c["est_code"] for c in courts_admin.reference_courts(s, family="dc")] == ["ASKM01"]
        assert [c["ref_code"] for c in courts_admin.reference_courts(s, family="none")] == ["SCI"]
        assert [c["ref_code"] for c in courts_admin.reference_courts(s, level="sc")] == ["SCI"]
        one = courts_admin.reference_courts(s, q="addl dist")[0]
        assert one["id"] == dc.id and one["district"] == "Kamrup Metro" and one["family"] == "dc"
        assert _err(courts_admin.reference_courts, s, family="xx").code == "bad_filter"
        page = courts_admin.list_courts(s, limit=2)
        assert page["total"] == 7 and len(page["items"]) == 2
        every = courts_admin.list_courts(s, limit=200)["items"]
        assert every[-1]["ref_code"] == "CDRC" and every[-1]["is_active"] is False  # inactive rows last
        assert {c["ref_code"]: c["editable"] for c in every}["SCI"] is True
        assert {c["ref_code"]: c["editable"] for c in every}["ASKM01"] is False
        s.rollback()
