"""General requests: the alerts and e-mails (decisions 18 and 19), the two functions (decision 21), the 30-day alert to
the Head of Department (decision 27) and the daily job (decision 23). The alert data and every mail name the request,
the kind, the step and who took it, never the subject, description, remarks or documents."""

from __future__ import annotations

from datetime import timedelta

import pytest
import sqlalchemy as sa

from aslms.core.config import Settings
from aslms.domain.alerts import Alert, AlertStatus
from aslms.domain.general_requests import GeneralRequestHeadAlert, GeneralRequestStatus
from aslms.domain.ops import JobRun
from aslms.domain.org import PermissionEffect
from aslms.domain.reference import AlertKind, Permission, Role
from aslms.services import access, alerts, notifications
from aslms.services import general_requests as gr
from aslms.services.access import Forbidden, ReservedFunction
from aslms.services.mailer import RecordingMailer
from tests.db import requests_support as h
from tests.db.world import add_membership

SECRET_SUBJECT = "Confidential: my medical leave"
SECRET_TEXT = "My medical certificate number is 4471, please keep it private."
SECRET_REMARK = "The certificate is attached here"
T31 = h.T0 + timedelta(days=31)


def _open(alert: Alert) -> bool:
    return AlertStatus(alert.status) in (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)


# ------------------------------------------------------------------------------------------------ alerts


def test_queue_alert_to_handlers_closed_when_request_leaves(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        (dept_queue,) = h.alerts_of(s, req, "queue")
        assert dept_queue.case_id is None and dept_queue.office_id == world.office(s, "EDU").id
        assert dept_queue.kind == AlertKind.GENERAL_REQUEST and dept_queue.severity.value == "normal"
        h.act(s, world, "edu_admin", gr.forward, req, remark="To the State")
        s.refresh(dept_queue)
        assert dept_queue.status == AlertStatus.DONE
        state_queue = h.alerts_of(s, req, "queue")[1]
        assert h.recipients(s, state_queue) == {world.user(s, "root").id}
        assert state_queue.office_id == world.office(s, "GOA").id and _open(state_queue)
        h.act(s, world, "root", gr.send_back, req, remark="Back to you")
        s.refresh(state_queue)
        assert not _open(state_queue)
        back = h.alerts_of(s, req, "queue")[2]
        assert h.recipients(s, back) == {world.user(s, "edu_admin").id}
        # the recipient reads it as any alert; nobody else does
        page = alerts.list_for_user(s, world.user(s, "edu_admin"))
        assert req.ref_no in {i["request_ref"] for i in page.items}
        assert alerts.get_for_user(s, world.user(s, "edu_admin"), back.ref_no).id == back.id
        for key in ("edu_off2", "health_admin", "oversight"):
            with pytest.raises(alerts.AlertNotFound):
                alerts.get_for_user(s, world.user(s, key), back.ref_no)
        h.act(s, world, "edu_off1", gr.withdraw, req)
        assert not any(_open(a) for a in h.alerts_of(s, req))


def test_update_alert_to_requester_supersedes_previous(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        assert h.alerts_of(s, req, "update") == []
        h.act(s, world, "edu_admin", gr.add_remark, req, remark="Which office?")
        h.act(s, world, "edu_admin", gr.forward, req, remark="To the State")
        h.act(s, world, "root", gr.resolve_request, req, outcome="done", remark="Done")
        updates = h.alerts_of(s, req, "update")
        assert [u.data["step"] for u in updates] == ["remark", "forwarded", "resolved"]
        assert [_open(u) for u in updates] == [False, False, True]
        assert all(h.recipients(s, u) == {world.user(s, "edu_off1").id} for u in updates)
        h.act(s, world, "edu_off1", gr.close, req)
        assert not any(_open(a) for a in h.alerts_of(s, req))


def test_reply_alert_on_requester_remark(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        h.act(s, world, "edu_off1", gr.add_remark, req, remark="One more detail")
        (reply,) = h.alerts_of(s, req, "reply")
        assert h.recipients(s, reply) == {world.user(s, "edu_admin").id}
        assert reply.dedupe_key == f"general_request:{req.id}:remark:2"
        h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done")
        s.refresh(reply)
        assert not _open(reply)


def test_ck_alerts_case_allows_only_two_caseless_kinds(world):
    with world.Session() as s:
        for n, kind in enumerate((AlertKind.ADMIN_TICKET, AlertKind.GENERAL_REQUEST)):
            s.add(
                Alert(
                    case_id=None,
                    kind=kind,
                    office_id=world.office(s, "EDU").id,
                    title="x",
                    data={},
                    dedupe_key=f"test:caseless:{n}",
                    ref_no=f"ASLMS/GOA/ALR/2026/99999{n}",
                )
            )
        s.flush()
        s.add(
            Alert(
                case_id=None,
                kind=AlertKind.NEW_ORDER,
                office_id=world.office(s, "EDU").id,
                title="x",
                data={},
                dedupe_key="test:caseless:bad",
                ref_no="ASLMS/GOA/ALR/2026/999997",
            )
        )
        with pytest.raises(sa.exc.IntegrityError, match="ck_alerts_case"):
            s.flush()
    with world.Session() as s, pytest.raises(alerts.AlertError):
        alerts.raise_alert(
            s, case=None, kind=AlertKind.NEW_ORDER, key="k", office=world.office(s, "EDU"), severity="normal"
        )


def _secret_request(s, world, tmp_path, key="edu_off1"):
    return h.raise_as(
        s,
        world,
        key,
        subject=SECRET_SUBJECT,
        description=SECRET_TEXT,
        uploads=h.uploads(tmp_path, ("certificate-4471.pdf", h.pdf("certificate")[1])),
        now=h.T0,
    )


def _texts(alert: Alert) -> str:
    return " ".join([alert.title, alert.body or "", str(alert.data)])


def test_alert_data_and_mail_never_carry_text(world, tmp_path):
    with world.Session() as s:
        for key in ("edu_admin", "edu_off1", "root"):
            a, u = world.actor(s, key)
            notifications.set_preferences(s, a, u, {"email": {"digest": "none"}})
        req = _secret_request(s, world, tmp_path)
        h.act(s, world, "edu_off1", gr.add_remark, req, remark=SECRET_REMARK)
        h.act(s, world, "edu_admin", gr.forward, req, remark=SECRET_REMARK + " (forwarded)")
        h.act(s, world, "root", gr.resolve_request, req, outcome="done", remark=SECRET_REMARK + " (done)")
        made = h.alerts_of(s, req)
        assert {a.data["event"] for a in made} == {"queue", "reply", "update"}
        for a in made:
            assert set(a.data) >= {"request_id", "request_ref", "kind", "kind_label", "step", "level"}
            for secret in ("4471", "Confidential", "certificate", "medical"):
                assert secret not in _texts(a), (a.data, secret)
        mailer = RecordingMailer()
        counters = notifications.send_pending(s, mailer, record_run=False)
        assert counters["sent"] >= 3
        for mail in mailer.sent:
            assert req.ref_no in mail.text and f"/requests/{req.ref_no.replace('/', '-')}" in mail.text
            for secret in ("4471", "Confidential", "certificate", "medical"):
                assert secret not in mail.text and secret not in mail.subject
        digests = notifications.build_digests(s, record_run=False)
        assert digests is not None


def test_the_digest_links_the_request(world):
    from aslms.domain.alerts import Digest

    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1")
        notifications.build_digests(s, record_run=False)
        digest = s.scalars(sa.select(Digest).where(Digest.user_id == world.user(s, "edu_admin").id)).one()
        assert req.ref_no in digest.body and f"/requests/{req.ref_no.replace('/', '-')}" in digest.body


# ------------------------------------------------------------------------------------------------ functions


def test_admin_requests_reserved_refused_by_matrix_and_override(world):
    with world.Session() as s:
        r_actor, root = world.actor(s, "root")
        with pytest.raises(ReservedFunction):
            access.set_matrix(s, r_actor, root, Role.DEPT_ADMIN, Permission.ADMIN_REQUESTS, True)
        with pytest.raises(ReservedFunction):
            access.set_override(
                s,
                r_actor,
                root,
                world.membership(s, "edu_admin"),
                Permission.ADMIN_REQUESTS,
                PermissionEffect.GRANT,
            )
        assert access.has(s, root, Permission.ADMIN_REQUESTS)
        assert not access.has(s, world.user(s, "edu_admin"), Permission.ADMIN_REQUESTS)
        assert not access.has(s, world.user(s, "oversight"), Permission.ADMIN_REQUESTS)


def test_requests_handle_default_dept_admin_and_delegable(world):
    with world.Session() as s:
        holders = {
            r.value if hasattr(r, "value") else r
            for r in s.scalars(
                sa.text(
                    "select role from role_permissions where permission = 'requests.handle' and is_enabled"
                )
            )
        }
        assert holders == {"dept_admin"}
        a_actor, admin = world.actor(s, "edu_admin")
        access.set_override(
            s,
            a_actor,
            admin,
            world.membership(s, "edu_off2"),
            Permission.REQUESTS_HANDLE,
            PermissionEffect.GRANT,
        )
        assert access.has(s, world.user(s, "edu_off2"), Permission.REQUESTS_HANDLE)
        req = h.raise_as(s, world, "dse_user")
        h.act(s, world, "edu_off2", gr.resolve_request, req, outcome="done", remark="Done by the deputy")
        with pytest.raises(Forbidden):  # not into another department
            h_actor, h_admin = world.actor(s, "health_admin")
            access.set_override(
                s,
                h_actor,
                h_admin,
                world.membership(s, "edu_off1"),
                Permission.REQUESTS_HANDLE,
                PermissionEffect.GRANT,
            )


# ------------------------------------------------------------------------------------------------ the head alert


def _head_alerts(s, req) -> list[GeneralRequestHeadAlert]:
    return list(
        s.scalars(sa.select(GeneralRequestHeadAlert).where(GeneralRequestHeadAlert.request_id == req.id))
    )


def test_head_alert_after_30_days_open_once(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        assert gr.alert_heads(s, h.T0 + timedelta(days=29), settings=h.SETTINGS)["alerted"] == 0
        counts = gr.alert_heads(s, T31, settings=h.SETTINGS)
        assert counts["alerted"] == 1 and counts["candidates"] == 1
        (head,) = h.alerts_of(s, req, "head")
        assert h.recipients(s, head) == {world.user(s, "edu_head").id}
        assert (
            head.dedupe_key == f"general_request:{req.id}:head:1"
            and head.office_id == world.office(s, "EDU").id
        )
        assert head.data["days_open"] == 31 and head.data["requester_name"] == "Edu Off1"
        (row,) = _head_alerts(s, req)
        assert row.period_seq == 1 and row.head_user_id == world.user(s, "edu_head").id
        assert row.head_membership_id == world.membership(s, "edu_head").id and row.alert_id == head.id
        assert req.head_alerted_at == T31


def test_head_alert_not_repeated_on_next_run(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        again = gr.alert_heads(s, T31 + timedelta(days=40), settings=h.SETTINGS)
        assert again["alerted"] == 0 and again["candidates"] == 0
        assert len(h.alerts_of(s, req, "head")) == 1 and h.steps(s, req).count("head_alerted") == 1


def test_head_alert_forward_and_send_back_do_not_restart_count(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.forward, req, remark="State", now=h.T0 + timedelta(days=20))
        h.act(s, world, "root", gr.send_back, req, remark="Yours", now=h.T0 + timedelta(days=25))
        assert req.period_started_at == h.T0
        assert gr.alert_heads(s, T31, settings=h.SETTINGS)["alerted"] == 1


def test_head_alert_new_count_after_reopen(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        h.act(s, world, "edu_admin", gr.resolve_request, req, outcome="done", remark="Done", now=T31)
        (first,) = h.alerts_of(s, req, "head")
        assert not _open(first)  # closed on resolution
        reopened = T31 + timedelta(days=2)
        h.act(s, world, "edu_off1", gr.reopen, req, remark="Still broken", now=reopened, settings=h.SETTINGS)
        assert req.head_alerted_at is None and req.period_started_at == reopened
        assert gr.alert_heads(s, reopened + timedelta(days=29), settings=h.SETTINGS)["alerted"] == 0
        assert gr.alert_heads(s, reopened + timedelta(days=31), settings=h.SETTINGS)["alerted"] == 1
        rows = _head_alerts(s, req)
        assert sorted(r.period_seq for r in rows) == [
            1,
            4,
        ]  # raised (1), head_alerted (2), resolved (3), reopened (4)


def test_no_head_alert_when_resolved_closed_or_withdrawn(world):
    with world.Session() as s:
        resolved = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, resolved, outcome="done", remark="Done", now=h.T0)
        withdrawn = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_off1", gr.withdraw, withdrawn)
        closed = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, closed, outcome="done", remark="Done", now=h.T0)
        h.act(s, world, "edu_off1", gr.close, closed)
        counts = gr.alert_heads(s, T31, settings=h.SETTINGS)
        assert counts["candidates"] == 0 and counts["alerted"] == 0


def test_no_department_and_no_head_counted_not_alerted(world):
    with world.Session() as s:
        h.raise_as(s, world, "oversight", now=h.T0)  # no department
        u = h.no_office_login(s)
        gr.raise_request(
            s, access.actor_for(u), u, kind="other", subject=h.SUBJECT, description=h.DESCRIPTION, now=h.T0
        )
        h.raise_as(s, world, "health_off", now=h.T0)  # HEALTH has no head
        counts = gr.alert_heads(s, T31, settings=h.SETTINGS)
        assert counts == {
            "candidates": 3,
            "alerted": 0,
            "no_department": 2,
            "no_head": 1,
            "requester_is_head": 0,
            "failed": 0,
        }
        assert s.scalar(sa.select(sa.func.count()).select_from(GeneralRequestHeadAlert)) == 0
        # a head whose login is off is no head
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        world.user(s, "edu_head").is_active = False
        s.flush()
        assert gr.alert_heads(s, T31, settings=h.SETTINGS)["no_head"] == 2
        assert h.alerts_of(s, req, "head") == []


def test_requester_is_head_counted_not_alerted(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_head", now=h.T0)
        assert req.level.value == "department"
        counts = gr.alert_heads(s, T31, settings=h.SETTINGS)
        assert counts["requester_is_head"] == 1 and counts["alerted"] == 0


def test_head_named_later_alerted_once_if_still_open(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "health_off", now=h.T0)
        assert gr.alert_heads(s, T31, settings=h.SETTINGS)["no_head"] == 1
        head = add_membership(
            s, world.user(s, "edu_off2"), world.office(s, "HEALTH"), Role.DEPT_HEAD, "Secretary"
        )
        later = T31 + timedelta(days=1)
        assert gr.alert_heads(s, later, settings=h.SETTINGS)["alerted"] == 1
        (row,) = _head_alerts(s, req)
        assert row.head_membership_id == head.id
        assert gr.alert_heads(s, later + timedelta(days=1), settings=h.SETTINGS)["alerted"] == 0


def test_head_alert_request_does_not_move(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        before = (req.status, req.level, req.waiting_since, req.send_back_count)
        handler_alerts = len(h.alerts_of(s, req, "queue"))
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        assert (req.status, req.level, req.waiting_since, req.send_back_count) == before
        assert len(h.alerts_of(s, req, "queue")) == handler_alerts
        assert h.alerts_of(s, req, "update") == [] and h.alerts_of(s, req, "reply") == []
        assert all(
            world.user(s, "edu_off1").id not in h.recipients(s, a) for a in h.alerts_of(s, req, "head")
        )


def test_head_alerted_step_on_requester_track_and_audited(world):
    from aslms.domain.events import AuditLog

    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        detail = gr.detail(s, world.user(s, "edu_off1"), req)
        step = detail["steps"][-1]
        assert step["kind"] == "head_alerted" and step["actor"]["system"] is True
        assert step["remark"] == "Open for 30 days: the Head of Department has been alerted."
        row = s.scalars(
            sa.select(AuditLog).where(
                AuditLog.entity_id == req.id, AuditLog.action == "general_request.head_alerted"
            )
        ).one()
        assert row.actor_user_id is None and row.after["days_open"] == 31
        assert row.after["head_membership_id"] == str(world.membership(s, "edu_head").id)


def test_head_alerted_step_does_not_stale_expected_seq(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        seen = gr.track_seq(s, req)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        assert gr.track_seq(s, req) == seen and req.last_seq == seen + 1
        h.act(s, world, "edu_admin", gr.forward, req, remark="At last", expected_seq=seen)
        assert h.steps(s, req) == ["raised", "head_alerted", "forwarded"]


def test_head_alert_data_and_mail_never_carry_text(world, tmp_path):
    with world.Session() as s:
        a, head = world.actor(s, "edu_head")
        notifications.set_preferences(s, a, head, {"email": {"digest": "none"}})
        req = _secret_request(s, world, tmp_path)
        h.act(s, world, "edu_admin", gr.add_remark, req, remark=SECRET_REMARK)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        (alert,) = h.alerts_of(s, req, "head")
        for secret in ("4471", "Confidential", "certificate", "medical"):
            assert secret not in _texts(alert)
        assert req.ref_no in alert.title and "31 days" in alert.title
        mailer = RecordingMailer()
        notifications.send_pending(s, mailer, record_run=False, now=T31 + timedelta(hours=1))
        mails = [m for m in mailer.sent if m.to == "head.edu@example.org"]
        assert len(mails) == 1 and req.ref_no in mails[0].text
        for secret in ("4471", "Confidential", "certificate", "medical"):
            assert secret not in mails[0].text


def test_head_reads_alerted_request_read_only(world, tmp_path):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0, uploads=h.uploads(tmp_path, h.pdf("a paper")))
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        head = world.user(s, "edu_head")
        detail = gr.detail(s, head, req)
        assert detail["actions"] == [] and detail["head_view"] is True and len(detail["attachments"]) == 1
        for fn, kw in (
            (gr.forward, {"remark": "Over"}),
            (gr.add_remark, {"remark": "Hello"}),
            (gr.resolve_request, {"outcome": "done", "remark": "Done"}),
            (gr.withdraw, {}),
        ):
            with pytest.raises(Forbidden):
                h.act(s, world, "edu_head", fn, req, **kw)
        assert gr.list_mine(s, head)["total"] == 0
        with pytest.raises(Forbidden):
            gr.queue(s, head)  # the head has no list of the department's requests
        doc = detail["attachments"][0]["ref_no"]
        served = gr.open_document(
            s, access.actor_for(head), head, req.ref_no, doc, store=h.uploads(tmp_path).store
        )
        assert served.mime == "application/pdf"


def test_head_without_alert_gets_404(world):
    with world.Session() as s:
        alerted = h.raise_as(s, world, "edu_off1", now=h.T0)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        other = h.raise_as(s, world, "edu_off2", now=T31)
        head = world.user(s, "edu_head")
        assert gr.get(s, head, alerted.ref_no).id == alerted.id
        with pytest.raises(gr.RequestNotFound):
            gr.get(s, head, other.ref_no)


def test_head_sight_ends_with_head_membership_and_not_inherited(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        old = world.membership(s, "edu_head")
        old.is_active, old.is_primary, old.deactivated_at = False, False, sa.func.now()
        s.flush()
        new_head = add_membership(
            s, world.user(s, "central_op"), world.office(s, "EDU"), Role.DEPT_HEAD, "Secretary"
        )
        assert new_head.is_active
        for key in ("edu_head", "central_op"):
            with pytest.raises(gr.RequestNotFound):
                gr.get(s, world.user(s, key), req.ref_no)


def test_head_alert_days_setting_respected(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        five = Settings(_env_file=None, general_request_head_alert_days=5)
        assert gr.alert_heads(s, h.T0 + timedelta(days=4), settings=five)["alerted"] == 0
        assert gr.alert_heads(s, h.T0 + timedelta(days=6), settings=five)["alerted"] == 1
        assert h.steps(s, req)[-1] == "head_alerted"
        assert "Open for 5 days" in gr.detail(s, world.user(s, "edu_off1"), req)["steps"][-1]["remark"]


def test_head_alerts_dry_run_writes_nothing(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        counts = gr.alert_heads(s, T31, dry_run=True, settings=h.SETTINGS)
        assert counts["alerted"] == 1
        assert h.steps(s, req) == ["raised"] and req.head_alerted_at is None
        assert h.alerts_of(s, req, "head") == [] and _head_alerts(s, req) == []


def test_head_alerts_table_append_only(world):
    with world.Session() as s:
        req = h.raise_as(s, world, "edu_off1", now=h.T0)
        gr.alert_heads(s, T31, settings=h.SETTINGS)
        s.flush()
        with pytest.raises(sa.exc.DBAPIError, match="append-only"):
            with s.begin_nested():
                s.execute(
                    sa.text("UPDATE general_request_head_alerts SET period_seq = 9 WHERE request_id = :id"),
                    {"id": req.id},
                )


# ------------------------------------------------------------------------------------------------ the daily job


def test_daily_job_closes_then_alerts_with_one_job_run(world):
    with world.Session() as s:
        resolved = h.raise_as(s, world, "edu_off1", now=h.T0)
        h.act(s, world, "edu_admin", gr.resolve_request, resolved, outcome="done", remark="Done", now=h.T0)
        waiting = h.raise_as(s, world, "edu_off2", now=h.T0)
        counters = gr.run_daily(s, T31, settings=h.SETTINGS)
        assert counters["close_resolved"]["closed"] == 1 and counters["head_alerts"]["alerted"] == 1
        assert resolved.status == GeneralRequestStatus.CLOSED and waiting.head_alerted_at == T31
        run = s.scalars(sa.select(JobRun).where(JobRun.job == "general-requests-daily")).one()
        assert run.status.value == "succeeded" and run.counters["head_alerts"]["alerted"] == 1
        from aslms.jobs import celery_app
        from aslms.services import job_repair, schedules

        entry = celery_app.app.conf.beat_schedule["general-requests-daily"]
        assert entry["task"] == "aslms.general_requests_daily"
        assert entry["schedule"].hour == {5} and entry["schedule"].minute == {20}
        assert "general-requests-daily" in job_repair.SCHEDULER_JOBS
        assert "general-requests-daily" in schedules.NOT_DATA_COLLECTION
