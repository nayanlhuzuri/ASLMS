"""The case chain (design `manual-case-entry`, decision 46): link with sight of both and a held case, no self-link,
no cycle, a pair once, end once and never delete, the chain in court order with hidden cases as summaries, and the
suggestions from the court's lower-court fields."""

from __future__ import annotations

import pytest
import sqlalchemy as sa

from aslms.domain.cases import CaseLowerCourt, LowerCourtLevel
from aslms.domain.courts import Court, CourtLevel, NapixFamily
from aslms.domain.entries import CaseChainLink
from aslms.domain.events import AuditLog
from aslms.services import access, case_chain, ownership
from aslms.services.visibility import NotVisibleCase
from aslms.services.workflow_common import WorkflowError
from tests.db.world import make_case


def _claimed(s, world, key="edu_admin", office="EDU", **kw):
    case = make_case(s, **kw)
    actor, user = world.actor(s, key)
    ownership.claim(s, actor, user, case, office_code=office)
    return case


def _link(s, world, key, case, other, relation="appeal", position="earlier", **kw):
    actor, user = world.actor(s, key)
    return case_chain.link(
        s, actor, user, case, other_case_id=other.id, relation=relation, position=position, **kw
    )


def test_link_end_and_the_rules(world):
    with world.Session() as s:
        hc_a = _claimed(s, world)
        hc_b = _claimed(s, world)
        hc_c = _claimed(s, world)
        row = _link(s, world, "edu_admin", hc_b, hc_a, note="First appeal")  # a is earlier than b
        assert (row.lower_case_id, row.higher_case_id) == (hc_a.id, hc_b.id) and row.source.value == "officer"
        assert (
            s.scalar(sa.select(AuditLog).where(AuditLog.action == "case_chain.linked")).after["relation"]
            == "appeal"
        )

        with pytest.raises(WorkflowError) as exc:
            _link(s, world, "edu_admin", hc_b, hc_a)
        assert exc.value.code == "exists"
        with pytest.raises(WorkflowError) as exc:  # b earlier than a closes a circle
            _link(s, world, "edu_admin", hc_a, hc_b)
        assert exc.value.code == "cycle"
        _link(s, world, "edu_admin", hc_c, hc_b, relation="review")  # a -> b -> c
        with pytest.raises(WorkflowError) as exc:  # c earlier than a closes a longer circle
            _link(s, world, "edu_admin", hc_a, hc_c)
        assert exc.value.code == "cycle"
        with pytest.raises(WorkflowError) as exc:
            _link(s, world, "edu_admin", hc_a, hc_a)
        assert exc.value.code == "bad_field"
        with pytest.raises(WorkflowError) as exc:
            _link(s, world, "edu_admin", hc_a, hc_c, relation="cousin")
        assert exc.value.code == "bad_field"

        view = case_chain.chain(s, world.user(s, "edu_admin"), hc_b)
        assert [i["case_id"] for i in view["earlier"]] == [hc_a.id]
        assert [i["case_id"] for i in view["later"]] == [hc_c.id]
        assert view["earlier"][0]["link"]["relation"] == "appeal"

        actor, user = world.actor(s, "edu_admin")
        with pytest.raises(WorkflowError) as exc:
            case_chain.end(s, actor, user, hc_b, row.id, reason="no")
        assert exc.value.code == "bad_field"
        ended = case_chain.end(s, actor, user, hc_b, row.id, reason="Linked by mistake")
        assert ended.ended_at is not None and ended.end_reason == "Linked by mistake"
        with pytest.raises(WorkflowError) as exc:
            case_chain.end(s, actor, user, hc_b, row.id, reason="Linked by mistake")
        assert exc.value.code == "already_ended"
        assert case_chain.chain(s, user, hc_b)["earlier"] == []
        assert s.get(CaseChainLink, row.id) is not None  # never deleted
        # after the end the pair may be linked again
        _link(s, world, "edu_admin", hc_b, hc_a)
        s.rollback()


def test_link_needs_sight_of_both_and_a_held_case(world):
    with world.Session() as s:
        ours = _claimed(s, world)
        theirs = _claimed(s, world, key="health_admin", office="HEALTH")
        with pytest.raises(NotVisibleCase):
            _link(s, world, "edu_admin", ours, theirs)
        free, other_free = make_case(s), make_case(s)  # unclaimed: in the pool the administrator sees
        with pytest.raises(WorkflowError) as exc:  # the department holds neither
            _link(s, world, "edu_admin", free, other_free)
        assert exc.value.code == "not_holder"
        assert _link(s, world, "edu_admin", ours, free).lower_case_id == free.id
        with pytest.raises((access.Forbidden, NotVisibleCase)):  # no cases.enter, no sight
            _link(s, world, "dse_user", ours, ours)
        s.rollback()


def test_a_hidden_case_in_the_chain_is_a_summary(world):
    with world.Session() as s:
        ours = _claimed(s, world)
        theirs = _claimed(s, world, key="health_admin", office="HEALTH")
        actor, user = world.actor(s, "root")
        if not access.has(s, user, access.Permission.CASES_ENTER):
            pytest.skip("the super admin does not hold cases.enter")
        case_chain.link(
            s,
            actor,
            user,
            ours,
            other_case_id=theirs.id,
            relation="writ",
            position="earlier",
            office_code="EDU",
        )
        view = case_chain.chain(s, world.user(s, "edu_admin"), ours)
        item = view["earlier"][0]
        assert item["case_id"] is None and item["visible"] is False
        assert item["ref_no"] == theirs.ref_no and item["petitioner_summary"] is None
        s.rollback()


def test_suggestions_from_the_lower_court_fields(world):
    with world.Session() as s:
        dc = Court(
            est_code="ASKM01",
            name="District Judge and Addl. Dist. Judges",
            court_level=CourtLevel.DC,
            napix_family=NapixFamily.DC,
            ref_code="ASKM01",
        )
        s.add(dc)
        s.flush()
        higher = _claimed(s, world)
        lower = _claimed(s, world, case_no="LA Ref/49/2023")
        lower.court_id = dc.id
        s.add(
            CaseLowerCourt(
                case_id=higher.id,
                level=list(LowerCourtLevel)[0],
                court_name="District Judge and Addl. Dist. Judges",
                case_no_text="LA Ref/49/2023",
            )
        )
        s.flush()
        items = case_chain.suggestions(s, world.user(s, "edu_admin"), higher)["items"]
        assert [i["action"] for i in items] == ["link"] and items[0]["case"]["case_id"] == lower.id

        lower.case_no_text = "LA Ref/50/2023"  # no held case matches: Enter This Case for a district court
        s.flush()
        items = case_chain.suggestions(s, world.user(s, "edu_admin"), higher)["items"]
        assert items[0]["action"] == "enter" and items[0]["enter"]["court_id"] == dc.id

        lower.case_no_text = "LA Ref/49/2023"
        s.flush()
        _link(s, world, "edu_admin", higher, lower, lower_court_row_id=items[0]["lower_court_row_id"])
        assert case_chain.suggestions(s, world.user(s, "edu_admin"), higher)["items"] == []
        s.rollback()


def test_end_writes_an_audit_row_and_a_second_end_changes_nothing(world):
    with world.Session() as s:
        a, b = _claimed(s, world), _claimed(s, world)
        row = _link(s, world, "edu_admin", b, a)
        actor, user = world.actor(s, "edu_admin")
        case_chain.end(s, actor, user, b, row.id, reason="Linked by mistake")
        rows = s.scalars(sa.select(AuditLog).where(AuditLog.action == "case_chain.ended")).all()
        assert len(rows) == 1 and rows[0].case_id in (a.id, b.id)
        with pytest.raises(WorkflowError):
            case_chain.end(s, actor, user, b, row.id, reason="Linked by mistake")
        assert len(s.scalars(sa.select(AuditLog).where(AuditLog.action == "case_chain.ended")).all()) == 1
        s.rollback()
