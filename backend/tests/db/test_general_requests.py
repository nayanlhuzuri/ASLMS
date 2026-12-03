"""General requests (design `general-requests`): raising and routing (decisions 3 to 5, 13 to 15), the states and
steps (decisions 7 to 12), the track and its audit rows (decisions 8 and 24). The world: GOA ─ EDU (EDU-DSE, EDU-DHE,
EDU-SC), HEALTH, CENTRAL (a department-tier office with no administrator)."""

from __future__ import annotations

from datetime import timedelta

import pytest
import sqlalchemy as sa

from aslms.domain.general_requests import (
    GeneralRequest,
    GeneralRequestLevel,
    GeneralRequestStatus,
    GeneralRequestStep,
)
from aslms.domain.org import PermissionEffect
from aslms.domain.reference import Permission, Role
from aslms.services import access
from aslms.services import general_requests as gr
from aslms.services.access import Conflict, Forbidden
from tests.db import requests_support as h
from tests.db.world import add_membership, make_case

L, S = GeneralRequestLevel, GeneralRequestStatus


# ------------------------------------------------------------------------------------------------ raising and routing


def test_officer_request_goes_to_department_admin(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        assert (req.status, req.level) == (S.OPEN, L.DEPARTMENT)
        assert req.department_id == world.office(s, "EDU").id
        assert req.ref_no.startswith("ASLMS/EDU/GRQ/")
        assert req.actor_office_code == "EDU" and req.requested_by_membership_id is not None
        assert h.steps(s, req) == ["raised"] and req.last_seq == 1
        (queue,) = h.alerts_of(s, req, "queue")
        assert h.recipients(s, queue) == {world.user(s, "edu_admin").id}


def test_directorate_officer_goes_to_parent_department(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "dse_user")
        assert req.level == L.DEPARTMENT and req.department_id == world.office(s, "EDU").id
        assert req.actor_office_code == "EDU-DSE"


def test_department_admin_request_goes_to_super_admin(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_admin")
        assert req.level == L.STATE and req.department_id == world.office(s, "EDU").id
        assert h.steps(s, req) == ["raised"]
        detail = gr.detail(s, world.user(s, "edu_admin"), req)
        assert detail["steps"][0]["note"] == gr.NOTES["raised_by_admin"]
        assert detail["steps"][0]["to_level"] == "state"
        (queue,) = h.alerts_of(s, req, "queue")
        assert h.recipients(s, queue) == {world.user(s, "root").id}


def test_holder_of_handle_goes_to_super_admin(world):
    with world.Session() as s:
        a_actor, admin = world.actor(s, "edu_admin")
        access.set_override(
            s,
            a_actor,
            admin,
            world.membership(s, "edu_off2"),
            Permission.REQUESTS_HANDLE,
            PermissionEffect.GRANT,
        )
        req = h.raise_as(s, world, "edu_off2")
        assert req.level == L.STATE and req.department_id == world.office(s, "EDU").id
        # the delegated holder is now a department handler too: an officer's request alerts both
        other = h.raise_as(s, world, "edu_off1")
        (queue,) = h.alerts_of(s, other, "queue")
        assert h.recipients(s, queue) == {world.user(s, "edu_admin").id, world.user(s, "edu_off2").id}


def test_state_level_officer_goes_to_super_admin(world):
    with world.Session() as s:
        for key in ("oversight", "edu_auditor"):
            req = h.raise_as(s, world, key)
            assert req.level == L.STATE and req.department_id is None
            assert req.ref_no.startswith("ASLMS/GOA/GRQ/")
            note = gr.detail(s, world.user(s, key), req)["steps"][0]["note"]
            assert note == gr.NOTES["no_department"]


def test_no_office_login_can_raise_to_super_admin(world, tmp_path):
    with world.Session() as s:
        u = h.no_office_login(s)
        req = gr.raise_request(
            s,
            access.actor_for(u),
            u,
            kind="access_change",
            subject="Please give me an office",
            description="I signed in but I see nothing; please add me to my office.",
            uploads=h.uploads(tmp_path, h.pdf("my posting order")),
        )
        assert req.level == L.STATE and req.department_id is None and req.requested_by_membership_id is None
        detail = gr.detail(s, u, req)
        assert detail["steps"][0]["note"] == gr.NOTES["no_office"]
        (doc,) = detail["attachments"]
        assert doc["ref_no"].startswith("ASLMS/GOA/DOC/")
        assert gr.routing(s, u) == {"level": "state", "department": None, "reason": "no_office"}


def test_department_without_handler_routed_with_system_step(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "central_op")
        assert req.level == L.STATE and req.department_id == world.office(s, "CENTRAL").id
        rows = s.scalars(
            sa.select(GeneralRequestStep)
            .where(GeneralRequestStep.request_id == req.id)
            .order_by(GeneralRequestStep.seq)
        ).all()
        assert [r.kind.value for r in rows] == ["raised", "routed"]
        assert rows[0].to_level == L.DEPARTMENT and rows[1].from_level == L.DEPARTMENT
        assert (
            rows[1].to_level == L.STATE and rows[1].actor_user_id is None and rows[1].remark == gr.ROUTED_TEXT
        )
        assert h.audit_actions(s, req) == ["general_request.raised", "general_request.routed"]
        (queue,) = h.alerts_of(s, req, "queue")
        assert h.recipients(s, queue) == {world.user(s, "root").id}
        (update,) = h.alerts_of(s, req, "update")
        assert h.recipients(s, update) == {world.user(s, "central_op").id}
        assert gr.routing(s, world.user(s, "central_op"))["reason"] == "no_handler"


def test_super_admin_cannot_raise(world):
    with world.Session() as s:
        with pytest.raises(Conflict) as exc:
            h.raise_as(s, world, "root")
        assert exc.value.code == "no_higher_level"
        with pytest.raises(Conflict):
            gr.routing(s, world.user(s, "root"))


def test_several_memberships_require_choice(world):
    with world.Session() as s:
        admin = world.user(s, "edu_admin")
        health = add_membership(s, admin, world.office(s, "HEALTH"), Role.DEPT_OFFICER, "Officer")
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.raise_as(s, world, "edu_admin")
        assert exc.value.code == "membership_required"
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.raise_as(s, world, "edu_admin", membership_id=world.membership(s, "edu_off1").id)
        assert exc.value.code == "bad_membership"
        req = h.raise_as(s, world, "edu_admin", membership_id=str(health.id))
        assert req.level == L.DEPARTMENT and req.department_id == world.office(s, "HEALTH").id
        assert req.ref_no.startswith("ASLMS/HEALTH/GRQ/")
        assert gr.routing(s, admin, str(health.id))["department"]["code"] == "HEALTH"


def test_too_many_open_refused(world):
    with world.Session() as s:
        for _ in range(gr.MAX_OPEN_PER_LOGIN):
            h.raise_as(s, world, "edu_off1")
        with pytest.raises(Conflict) as exc:
            h.raise_as(s, world, "edu_off1")
        assert exc.value.code == "too_many_open"
        last = s.scalar(sa.select(GeneralRequest).order_by(GeneralRequest.created_at.desc()).limit(1))
        h.act(s, world, "edu_off1", gr.withdraw, last)
        h.raise_as(s, world, "edu_off1")  # a withdrawn request no longer counts


def test_kind_details_validated_and_unknown_keys_refused(world):
    with world.Session() as s:
        designation = s.scalar(sa.text("select id from designations where code = 'SO'"))
        req = h.raise_as(
            s,
            world,
            "edu_off1",
            kind="new_user",
            details={
                "full_name": " Ritu Das ",
                "email": "Ritu.Das@Example.org",
                "office": "edu-dse",
                "designation_id": str(designation),
                "mobile": "",
            },
        )
        assert req.details == {
            "full_name": "Ritu Das",
            "email": "ritu.das@example.org",
            "office": "EDU-DSE",
            "designation_id": str(designation),
        }
        for kind, details in (
            ("new_user", {"surname": "x"}),
            ("new_user", {"email": "not-an-address"}),
            ("new_user", {"office": "NOWHERE"}),
            ("new_user", {"designation_id": "0190f7a2-0000-7000-8000-000000000000"}),
            ("other", {"full_name": "x"}),
            ("no_such_kind", None),
        ):
            with pytest.raises(gr.GeneralRequestError) as exc:
                h.raise_as(s, world, "edu_off1", kind=kind, details=details)
            assert exc.value.code == "bad_field", (kind, details)
        for subject, description in (
            ("Hi", h.DESCRIPTION),
            (h.SUBJECT, "too short"),
            ("x" * 151, h.DESCRIPTION),
        ):
            with pytest.raises(gr.GeneralRequestError):
                h.raise_as(s, world, "edu_off1", subject=subject, description=description)
        empty = h.raise_as(s, world, "edu_off1", kind="new_user", details={})
        assert empty.details is None


def test_case_link_only_if_visible(world):
    from aslms.services import ownership as own

    with world.Session() as s:
        actor, admin = world.actor(s, "edu_admin")
        case = make_case(s)
        own.claim(s, actor, admin, case)
        hidden = make_case(s)
        req = h.raise_as(s, world, "edu_admin", kind="case_data", case_ref=case.ref_no)
        assert req.case_id == case.id
        for ref in (hidden.ref_no, "ASLMS/GHC/CASE/2026/999999"):
            with pytest.raises(gr.GeneralRequestError) as exc:
                h.raise_as(s, world, "edu_off1", kind="case_data", case_ref=ref)
            assert exc.value.code == "bad_case"
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.raise_as(s, world, "edu_admin", kind="other", case_ref=case.ref_no)
        assert exc.value.code == "bad_field"


# ------------------------------------------------------------------------------------------------ transitions


def test_forward_requires_remark(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        for remark in (None, "", "ok"):
            with pytest.raises(gr.GeneralRequestError) as exc:
                h.act(s, world, "edu_admin", gr.forward, req, remark=remark)
            assert exc.value.code == "bad_field"
        h.act(s, world, "edu_admin", gr.forward, req, remark="We cannot create this user")
        assert req.level == L.STATE and h.steps(s, req) == ["raised", "forwarded"]


def test_send_back_requires_remark_and_department(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_admin")
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.act(s, world, "root", gr.send_back, req, remark=" ")
        assert exc.value.code == "bad_field"
        h.act(s, world, "root", gr.send_back, req, remark="You can do this yourself")
        assert req.level == L.DEPARTMENT and req.send_back_count == 1
        state = h.raise_as(s, world, "oversight")
        with pytest.raises(Conflict) as exc:
            h.act(s, world, "root", gr.send_back, state, remark="Back to whom?")
        assert exc.value.code == "no_department"


def test_send_back_to_department_without_handler_refused(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "central_op")
        with pytest.raises(Conflict) as exc:
            h.act(s, world, "root", gr.send_back, req, remark="Please handle it")
        assert exc.value.code == "no_department_handler"
        assert "send_back" not in gr.allowed_actions(s, world.user(s, "root"), req)


def test_take_only_when_no_handler(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        root = world.user(s, "root")
        assert "take" not in gr.allowed_actions(s, root, req)
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.act(s, world, "root", gr.take, req, remark="Taking it")
        assert exc.value.code == "bad_transition"
        # the administrator's login is turned off: the request is stranded, the Super Administrator takes it
        world.user(s, "edu_admin").is_active = False
        s.flush()
        assert "take" in gr.allowed_actions(s, root, req)
        with pytest.raises(Forbidden):
            h.act(s, world, "edu_off1", gr.take, req, remark="Taking it")
        h.act(s, world, "root", gr.take, req, remark="Your administrator has left; I will see to it")
        assert req.level == L.STATE and h.steps(s, req) == ["raised", "taken"]


def test_resolve_done_and_not_possible_require_remark(world):
    with world.Session() as s:
        for outcome in ("done", "not_possible"):
            req = h.raise_as(s, world, "edu_off1")
            with pytest.raises(gr.GeneralRequestError):
                h.act(s, world, "edu_admin", gr.resolve_request, req, outcome=outcome, remark="")
            with pytest.raises(gr.GeneralRequestError):
                h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="maybe", remark="Done it")
            h.act(s, world, "edu_admin", gr.resolve_request, req, outcome=outcome, remark="Login created")
            assert req.status == S.RESOLVED and req.outcome.value == outcome and req.resolved_at is not None
            assert gr.status_label(req) == (
                "Resolved: Done" if outcome == "done" else "Resolved: Not Possible"
            )


def test_reopen_within_window_returns_to_resolving_level(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.forward, req, remark="Needs the State", now=h.T0)
        h.act(
            s,
            world,
            "root",
            gr.resolve_request,
            req,
            outcome="done",
            remark="Done",
            now=h.T0 + timedelta(days=1),
        )
        later = h.T0 + timedelta(days=10)
        assert "reopen" in gr.allowed_actions(
            s, world.user(s, "edu_off1"), req, now=later, settings=h.SETTINGS
        )
        h.act(
            s,
            world,
            "edu_off1",
            gr.reopen,
            req,
            remark="It still does not work",
            now=later,
            settings=h.SETTINGS,
        )
        assert (req.status, req.level) == (S.OPEN, L.STATE)
        assert req.outcome is None and req.resolved_at is None and req.reopen_count == 1
        assert req.period_started_at == later and req.waiting_since == later
        (queue,) = [a for a in h.alerts_of(s, req, "queue") if a.status.value == "open"]
        assert h.recipients(s, queue) == {world.user(s, "root").id}


def test_reopen_after_window_refused(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done", now=h.T0)
        late = h.T0 + timedelta(days=15)
        assert gr.allowed_actions(s, world.user(s, "edu_off1"), req, now=late, settings=h.SETTINGS) == [
            "close"
        ]
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.act(s, world, "edu_off1", gr.reopen, req, remark="Again please", now=late, settings=h.SETTINGS)
        assert exc.value.code == "reopen_window_passed"
        with pytest.raises(Forbidden):
            h.act(s, world, "edu_admin", gr.reopen, req, remark="Again please", now=h.T0, settings=h.SETTINGS)


def test_reopen_department_without_handler_routes_to_state(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done", now=h.T0)
        world.user(s, "edu_admin").is_active = False
        s.flush()
        h.act(s, world, "edu_off1", gr.reopen, req, remark="Not done", now=h.T0 + timedelta(days=1))
        assert req.level == L.STATE
        assert h.steps(s, req) == ["raised", "resolved", "reopened", "routed"]


def test_close_and_withdraw_are_final_trigger_refuses_update(world):
    with world.Session() as s:
        closed = h.raise_as(s, world, "edu_off1")
        h.act(s, world, "edu_admin", gr.resolve_request, closed, outcome="done", remark="Done")
        h.act(s, world, "edu_off1", gr.close, closed, remark="Thank you")
        withdrawn = h.raise_as(s, world, "edu_off1")
        h.act(s, world, "edu_off1", gr.withdraw, withdrawn)
        assert closed.status == S.CLOSED and closed.closed_at is not None
        assert withdrawn.status == S.WITHDRAWN and withdrawn.withdrawn_at is not None
        for req in (closed, withdrawn):
            assert gr.allowed_actions(s, world.user(s, "edu_off1"), req) == []
            s.flush()
            with pytest.raises(sa.exc.DBAPIError, match="final"):
                with s.begin_nested():
                    s.execute(
                        sa.text("UPDATE general_requests SET subject = 'changed later' WHERE id = :id"),
                        {"id": req.id},
                    )


ACTIONS = {
    "remark": (gr.add_remark, {"remark": "A remark"}),
    "forward": (gr.forward, {"remark": "Over to you"}),
    "send_back": (gr.send_back, {"remark": "Back to you"}),
    "take": (gr.take, {"remark": "Taking it"}),
    "resolve": (gr.resolve_request, {"outcome": "done", "remark": "Done"}),
    "reopen": (gr.reopen, {"remark": "Not done"}),
    "close": (gr.close, {}),
    "withdraw": (gr.withdraw, {}),
}
# the person who would be entitled to the action in a legal state
ACTOR_FOR = {
    "remark": "edu_off1",
    "forward": "edu_admin",
    "send_back": "root",
    "take": "root",
    "resolve": "edu_admin",
    "reopen": "edu_off1",
    "close": "edu_off1",
    "withdraw": "edu_off1",
}
LEGAL = {
    ("open", "department"): {"remark", "forward", "resolve", "withdraw", "take"},
    ("open", "state"): {"remark", "send_back", "resolve", "withdraw"},
    ("resolved", "department"): {"reopen", "close"},
    ("resolved", "state"): {"reopen", "close"},
    ("closed", "department"): set(),
    ("withdrawn", "department"): set(),
}


def _state(s, world, status: str, level: str) -> GeneralRequest:
    req = h.raise_as(s, world, "edu_off1")
    if level == "state":
        h.act(s, world, "edu_admin", gr.forward, req, remark="To the State")
    resolver = "root" if level == "state" else "edu_admin"
    if status in ("resolved", "closed"):
        h.act(s, world, resolver, gr.resolve_request, req, outcome="done", remark="Done")
    if status == "closed":
        h.act(s, world, "edu_off1", gr.close, req)
    if status == "withdrawn":
        h.act(s, world, "edu_off1", gr.withdraw, req)
    return req


@pytest.mark.parametrize("state", sorted(LEGAL))
def test_every_illegal_transition_is_bad_transition(world, state):
    with world.Session() as s:
        for action, (fn, kw) in ACTIONS.items():
            if action in LEGAL[state]:
                continue
            req = _state(s, world, *state)
            key = ACTOR_FOR[action]
            if action == "resolve" and state[1] == "state":
                key = "root"
            with pytest.raises(gr.GeneralRequestError) as exc:
                h.act(s, world, key, fn, req, **dict(kw))
            assert exc.value.code == "bad_transition", (state, action)
            assert exc.value.extra["status"] == state[0] and exc.value.http_status == 409


def test_handler_of_the_other_level_is_refused(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        for key, fn, kw in (
            ("root", gr.resolve_request, {"outcome": "done", "remark": "Done"}),
            ("root", gr.add_remark, {"remark": "Hello"}),
            ("root", gr.forward, {"remark": "Forward"}),
            ("health_admin", gr.resolve_request, {"outcome": "done", "remark": "Done"}),
        ):
            with pytest.raises((Forbidden, gr.RequestNotFound)):
                h.act(s, world, key, fn, req, **kw)
        h.act(s, world, "edu_admin", gr.forward, req, remark="Over")
        with pytest.raises(Forbidden):
            h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done")
        with pytest.raises(gr.RequestNotFound):
            h.act(s, world, "edu_off2", gr.withdraw, req)  # neither requester nor handler: not visible


def test_expected_seq_mismatch_is_request_changed(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        seen = gr.track_seq(s, req)
        h.act(s, world, "edu_off1", gr.add_remark, req, remark="More detail")
        with pytest.raises(gr.GeneralRequestError) as exc:
            h.act(s, world, "edu_admin", gr.forward, req, remark="Forwarding", expected_seq=seen)
        assert exc.value.code == "request_changed" and exc.value.http_status == 409
        assert exc.value.extra["expected_seq"] == seen + 1


def test_owner_example_forward_send_back_resolve(world):
    """Decision 9: a New User request forwarded, sent back with a remark, resolved Done by the department, closed."""
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", kind="new_user", details={"full_name": "Ritu Das"})
        h.act(s, world, "edu_admin", gr.forward, req, remark="Please create this user")
        h.act(
            s,
            world,
            "root",
            gr.send_back,
            req,
            remark="You can create users of your department yourself: Administration, Users, New User",
        )
        assert gr.allowed_actions(s, world.user(s, "edu_admin"), req) == ["remark", "forward", "resolve"]
        h.act(
            s,
            world,
            "edu_admin",
            gr.resolve_request,
            req,
            outcome="done",
            remark="Login created; a welcome e-mail has gone to the officer",
        )
        detail = gr.detail(s, world.user(s, "edu_off1"), req)
        track = detail["steps"]
        assert [t["kind"] for t in track] == ["raised", "forwarded", "sent_back", "resolved"]
        assert [t["actor"]["name"] for t in track] == ["Edu Off1", "Edu Admin", "Root", "Edu Admin"]
        assert track[2]["remark"].startswith("You can create users")
        assert detail["send_back_count"] == 1 and detail["actions"] == ["reopen", "close"]
        h.act(s, world, "edu_off1", gr.close, req)
        assert h.steps(s, req) == ["raised", "forwarded", "sent_back", "resolved", "closed"]
        assert h.audit_actions(s, req) == [
            "general_request.raised",
            "general_request.forwarded",
            "general_request.sent_back",
            "general_request.resolved",
            "general_request.closed",
        ]


# ------------------------------------------------------------------------------------------------ track and audit


def test_steps_append_only_trigger(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        s.flush()
        for sql in (
            "UPDATE general_request_steps SET remark = 'x' WHERE request_id = :id",
            "DELETE FROM general_request_steps WHERE request_id = :id",
        ):
            with pytest.raises(sa.exc.DBAPIError, match="append-only"):
                with s.begin_nested():
                    s.execute(sa.text(sql), {"id": req.id})


def test_documents_append_only(world, tmp_path):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", uploads=h.uploads(tmp_path, h.pdf("the order")))
        s.flush()
        for sql in (
            "UPDATE general_request_documents SET actor_name = 'x' WHERE request_id = :id",
            "DELETE FROM general_request_documents WHERE request_id = :id",
        ):
            with pytest.raises(sa.exc.DBAPIError, match="append-only"):
                with s.begin_nested():
                    s.execute(sa.text(sql), {"id": req.id})


def test_every_step_writes_one_audit_row(world, tmp_path):
    from aslms.domain.events import AuditLog

    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", uploads=h.uploads(tmp_path, h.pdf("supporting paper")))
        h.act(s, world, "edu_off1", gr.add_remark, req, remark="More detail")
        h.act(s, world, "edu_admin", gr.add_remark, req, remark="Which office?")
        h.act(s, world, "edu_admin", gr.forward, req, remark="State please")
        h.act(s, world, "root", gr.resolve_request, req, outcome="not_possible", remark="Not possible now")
        h.act(s, world, "edu_off1", gr.reopen, req, remark="Please look again")
        h.act(s, world, "edu_off1", gr.withdraw, req, remark="No longer needed")
        assert h.audit_actions(s, req) == [
            "general_request.raised",
            "general_request.remark_added",
            "general_request.remark_added",
            "general_request.forwarded",
            "general_request.resolved",
            "general_request.reopened",
            "general_request.withdrawn",
        ]
        first = s.scalars(
            sa.select(AuditLog).where(
                AuditLog.entity_id == req.id, AuditLog.action == "general_request.raised"
            )
        ).one()
        assert first.after["request_ref"] == req.ref_no and first.after["seq"] == 1
        assert first.after["documents"][0].startswith("ASLMS/EDU/DOC/")
        resolved = s.scalars(
            sa.select(AuditLog).where(
                AuditLog.entity_id == req.id, AuditLog.action == "general_request.resolved"
            )
        ).one()
        assert resolved.after["outcome"] == "not_possible" and resolved.after["from_level"] is None
        assert resolved.actor_office_code == "GOA"


def test_auto_close_after_window_system_step_and_audit(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done", now=h.T0)
        fresh = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(
            s,
            world,
            "edu_admin",
            gr.resolve_request,
            fresh,
            outcome="done",
            remark="Done",
            now=h.T0 + timedelta(days=10),
        )
        counts = gr.close_resolved(s, h.T0 + timedelta(days=15), settings=h.SETTINGS)
        assert counts == {"candidates": 1, "closed": 1, "failed": 0}
        assert req.status == S.CLOSED and fresh.status == S.RESOLVED
        last = s.scalars(
            sa.select(GeneralRequestStep)
            .where(GeneralRequestStep.request_id == req.id)
            .order_by(GeneralRequestStep.seq.desc())
        ).first()
        assert last.kind.value == "auto_closed" and last.actor_user_id is None and "14 days" in last.remark
        assert h.audit_actions(s, req)[-1] == "general_request.auto_closed"
        assert all(a.status.value in ("done", "expired") for a in h.alerts_of(s, req))


def test_auto_close_dry_run_writes_nothing(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done", now=h.T0)
        before = h.steps(s, req)
        counts = gr.close_resolved(s, h.T0 + timedelta(days=15), dry_run=True, settings=h.SETTINGS)
        assert counts["candidates"] == 1 and counts["closed"] == 0
        assert req.status == S.RESOLVED and h.steps(s, req) == before


def test_auto_close_idempotent(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done", now=h.T0)
        when = h.T0 + timedelta(days=20)
        assert gr.close_resolved(s, when, settings=h.SETTINGS)["closed"] == 1
        assert gr.close_resolved(s, when, settings=h.SETTINGS) == {"candidates": 0, "closed": 0, "failed": 0}
        assert h.steps(s, req).count("auto_closed") == 1


def test_lists_and_counts_of_mine_and_queue(world):
    with world.Session() as s:
        a = h.raise_as(s, world, "edu_off1", subject="Change my designation please")
        b = h.raise_as(s, world, "edu_off1", kind="portal_problem")
        h.act(s, world, "edu_admin", gr.forward, b, remark="Portal is the State's")
        off1 = world.user(s, "edu_off1")
        mine = gr.list_mine(s, off1)
        assert [i["ref_no"] for i in mine["items"]] == [b.ref_no, a.ref_no] and mine["total"] == 2
        assert gr.list_mine(s, off1, q="designation")["total"] == 1
        assert gr.mine_counts(s, off1) == {"open": 2, "resolved_waiting": 0}
        admin = world.user(s, "edu_admin")
        assert [i["ref_no"] for i in gr.queue(s, admin, tab="waiting")["items"]] == [a.ref_no]
        assert [i["ref_no"] for i in gr.queue(s, admin, tab="forwarded")["items"]] == [b.ref_no]
        root = world.user(s, "root")
        assert [i["ref_no"] for i in gr.queue(s, root, tab="waiting")["items"]] == [b.ref_no]
        assert [i["ref_no"] for i in gr.queue(s, root, tab="departments")["items"]] == [a.ref_no]
        with pytest.raises(gr.GeneralRequestError):
            gr.queue(s, admin, tab="departments")
        counts = gr.counts(s, root)
        assert counts["waiting"] == 1 and counts["by_department"] == [
            {"code": "EDU", "name": "Education", "count": 1}
        ]
        assert gr.counts(s, admin)["by_kind"] == [{"code": "other", "label": "Other", "count": 1}]
        from aslms.services.list_sort import ListSortError

        with pytest.raises(ListSortError):
            gr.list_mine(s, off1, sort="secret")
        with pytest.raises(Forbidden):
            gr.queue(s, off1)


def test_allowed_actions_table(world):
    """The `actions` field per state and reader, by the same rules as the actions (decision 8)."""
    with world.Session() as s:
        expected = {
            ("open", "department"): {
                "edu_off1": ["remark", "withdraw"],
                "edu_admin": ["remark", "forward", "resolve"],
                "root": [],
                "health_admin": None,
            },
            ("open", "state"): {
                "edu_off1": ["remark", "withdraw"],
                "edu_admin": [],
                "root": ["remark", "send_back", "resolve"],
            },
            ("resolved", "state"): {"edu_off1": ["reopen", "close"], "edu_admin": [], "root": []},
            ("closed", "department"): {"edu_off1": [], "edu_admin": [], "root": []},
            ("withdrawn", "department"): {"edu_off1": [], "edu_admin": [], "root": []},
        }
        for state, readers in expected.items():
            req = _state(s, world, *state)
            for key, actions in readers.items():
                user = world.user(s, key)
                if actions is None:
                    with pytest.raises(gr.RequestNotFound):
                        gr.get(s, user, req.ref_no)
                    continue
                assert gr.allowed_actions(s, user, req) == actions, (state, key)
                assert gr.detail(s, user, req)["actions"] == actions
