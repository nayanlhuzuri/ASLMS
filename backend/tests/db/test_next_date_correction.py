"""A misread order (design `next-date-direct`, decisions 17 to 19, owner's answer 5): Report Wrong Next Date
(`next_dates.report_wrong`) tells the holders of Correct Misread Next Date (`next_dates.correct`, the Super
Administrator by default) who may see the case; Correct marks the reading wrong, with an optional right date entered
by hand; Reading Is Right keeps it. The court's own record is never changed; the seed carries both functions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from aslms.domain.alerts import Alert, AlertStatus, NextDate, NextDateSource, Notification, ReviewStatus
from aslms.domain.cases import Case
from aslms.domain.causelists import CauselistEntry
from aslms.domain.documents import Order
from aslms.domain.events import AuditLog, Event
from aslms.domain.org import PermissionEffect, RolePermission
from aslms.domain.reference import AlertKind, EventType, Permission, RefPermission, Role
from aslms.services import access, access_seed, alerts, next_dates
from aslms.services.seed import seed_all
from aslms.services.workflow_common import WorkflowError
from tests.db import docs_support as ds
from tests.db import next_dates_support as h
from tests.db import workflow_support as w
from tests.db.report_support import override

REASON = "The order says four weeks, not three; please check page 2."
PERIOD = "Heard. List the matter after 3 weeks."


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


def _read_case(s, world, text=PERIOD, **kw):
    off1 = world.user(s, "edu_off1")
    kw.setdefault("officer_user_id", off1.id)
    case = h.claimed(s, world, **kw)
    order = h.order_with_text(s, case, text, order_date=h.days(-2))
    h.read(s)
    (row,) = h.rows(s, case)
    return case, order, row


def _report_alerts(s, row):
    return list(
        s.scalars(
            sa.select(Alert)
            .where(
                Alert.kind == AlertKind.NEXT_DATE_REPORTED,
                sa.func.split_part(Alert.dedupe_key, ":", 2) == str(row.id),
            )
            .order_by(Alert.created_at, Alert.id)
            .execution_options(populate_existing=True)
        ).all()
    )


def _court_untouched(s, case_id, before):
    case = s.get(Case, case_id)
    s.refresh(case)
    assert case.next_hearing_date == before
    assert not s.scalar(
        sa.select(sa.func.count()).select_from(CauselistEntry).where(CauselistEntry.case_id == case_id)
    )


# ------------------------------------------------------------------------------------------------ report


def test_report_tells_the_correctors_who_may_see_the_case(api, world):
    with world.Session() as s:
        case, order, row = _read_case(s, world)
        override(
            s, world, "health_admin", Permission.NEXT_DATES_CORRECT, PermissionEffect.GRANT
        )  # cannot see it
        override(s, world, "edu_head", Permission.NEXT_DATES_CORRECT, PermissionEffect.GRANT)  # sees it
        s.commit()
    r = api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "edu_off1"), json={"reason": REASON})
    assert r.status_code == 201, r.text
    assert r.json()["reported"] is True and r.json()["alert_ref_no"].startswith("ASLMS/GOA/ALR/")
    with world.Session() as s:
        (alert,) = _report_alerts(s, row)
        assert alert.status == AlertStatus.OPEN and alert.severity.value == "normal"
        assert alert.office_id == world.office(s, "EDU").id
        assert alert.data["reason"] == REASON and alert.data["reporter_office_code"] == "EDU"
        assert alert.data["next_date_id"] == str(row.id) and alert.data["order_id"] == str(order.id)
        assert alert.title.startswith("Next date reported as wrong:")
        notified = set(
            s.scalars(sa.select(Notification.user_id).where(Notification.alert_id == alert.id)).all()
        )
        assert world.user(s, "root").id in notified and world.user(s, "edu_head").id in notified
        assert world.user(s, "health_admin").id not in notified
        assert world.user(s, "edu_off1").id not in notified  # the reporter holds no correct function
        (audit,) = s.scalars(sa.select(AuditLog).where(AuditLog.action == "next_date.report_wrong")).all()
        assert audit.entity_id == row.id and audit.case_id == case.id
        assert REASON not in str(audit.after) and audit.after["reason"]["length"] == len(REASON)
        assert s.get(NextDate, row.id).review_status == ReviewStatus.NOT_NEEDED  # the date never changes
        _court_untouched(s, case.id, None)
    # every reader of the case sees "reported" (no name, no reason); only the recipients read the alert
    detail = api.get(f"/cases/{case.id}", headers=w.login(api, "edu_admin")).json()
    assert detail["next_hearing"]["reported_at"] is not None
    assert "reporter" not in str(detail["next_hearing"])
    ids = [
        a["id"]
        for a in api.get(f"/cases/{case.id}/alerts", headers=w.login(api, "edu_admin")).json()["items"]
    ]
    assert str(alert.id) not in ids
    root_alerts = api.get("/alerts", headers=w.login(api, "root")).json()["items"]
    assert any(a["id"] == str(alert.id) for a in root_alerts)
    # a second report waits for the correction
    r = api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "edu_admin"), json={"reason": REASON})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "already_reported")


def test_report_refusals(api, world):
    with world.Session() as s:
        case, order, row = _read_case(s, world)
        court_case = h.claimed(s, world, next_hearing=h.days(9))
        h.order_with_text(s, court_case, "Issue notice.", order_date=h.days(-1))
        h.read(s)
        manual = NextDate(
            ref_no=f"T/NXT/{uuid.uuid4().hex[:10]}",
            case_id=case.id,
            next_date=h.days(50),
            source=NextDateSource.MANUAL,
        )
        s.add(manual)
        override(s, world, "edu_off2", Permission.NEXT_DATES_REPORT_WRONG, PermissionEffect.DENY)
        s.commit()
    body = {"reason": REASON}
    for key in ("edu_off2", "edu_auditor", "oversight"):  # without the function
        r = api.post(f"/next-dates/{row.id}/report", headers=w.login(api, key), json=body)
        assert r.status_code == 403, key
    r = api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "health_off"), json=body)
    assert r.status_code == 404  # the function, but not the case
    headers = w.login(api, "edu_off1")
    for short in ("too short", "x" * 301):
        r = api.post(f"/next-dates/{row.id}/report", headers=headers, json={"reason": short})
        assert r.status_code in (400, 422), short
    r = api.post(f"/next-dates/{manual.id}/report", headers=headers, json=body)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "not_reportable")
    wf = api.get(f"/cases/{court_case.id}", headers=w.login(api, "edu_admin")).json()["workflow"]
    assert wf["next_date_report"] is False  # the court's record has no reading to report
    wf = api.get(f"/cases/{case.id}", headers=headers).json()["workflow"]
    assert (wf["next_date_report"], wf["next_date_correct"]) == (True, False)
    with world.Session() as s:
        assert not s.scalar(
            sa.select(sa.func.count()).select_from(AuditLog).where(AuditLog.action.like("next_date.%"))
        )


# ------------------------------------------------------------------------------------------------ correct


def test_correct_without_the_function_is_403_for_every_default_type(api, world):
    with world.Session() as s:
        _, _, row = _read_case(s, world)
        s.commit()
    for key in (
        "edu_head",
        "edu_admin",
        "edu_off1",
        "dse_user",
        "oversight",
        "central_op",
        "edu_auditor",
        "edu_counsel",
        "edu_reviewer",
    ):
        r = api.post(f"/next-dates/{row.id}/correct", headers=w.login(api, key), json={"reason": REASON})
        assert r.status_code == 403, key
        r = api.post(f"/next-dates/{row.id}/keep", headers=w.login(api, key), json={})
        assert r.status_code == 403, key


def test_correct_with_a_date(api, world):
    with world.Session() as s:
        case, order, row = _read_case(s, world)
        s.commit()
    api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "edu_off1"), json={"reason": REASON})
    root = w.login(api, "root")
    assert api.get(f"/cases/{case.id}", headers=root).json()["workflow"]["next_date_correct"] is True
    r = api.post(
        f"/next-dates/{row.id}/correct", headers=root, json={"reason": REASON, "next_date": str(h.days(-1))}
    )
    assert r.status_code == 400  # the date is today or later
    r = api.post(
        f"/next-dates/{row.id}/correct", headers=root, json={"reason": REASON, "next_date": str(h.days(26))}
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["rejected"]["review_status"] == "rejected" and out["rejected"]["note"] == REASON
    assert out["rejected"]["reviewed_by"]["name"] and out["rejected"]["reviewed_at"]
    assert out["entered"]["source"] == "manual" and out["entered"]["order"]["id"] == str(order.id)
    assert out["entered"]["ref_no"].startswith("ASLMS/GOA/NXT/")
    assert out["next_hearing"]["date"] == str(h.days(26)) and out["next_hearing"]["basis"] == "manual"
    # the header and the Case Inbox read it at once
    off1 = w.login(api, "edu_off1")
    assert api.get(f"/cases/{case.id}", headers=off1).json()["next_hearing"]["basis"] == "manual"
    items = api.get("/inbox/mine", headers=off1, params={"view": "working"}).json()["items"]
    (mine,) = [i for i in items if i["case"]["id"] == str(case.id)]
    assert mine["case"]["next_hearing"]["date"] == str(h.days(26))
    with world.Session() as s:
        o = s.get(Order, order.id)
        assert (o.next_date_rule, o.next_date_found) == ("list_after_period", row.next_date)  # never changed
        assert "List the matter after 3 weeks" in o.next_date_phrase
        (alert,) = _report_alerts(s, row)
        assert alert.status == AlertStatus.DONE and alert.data["closed_reason"] == "corrected"
        (audit,) = s.scalars(sa.select(AuditLog).where(AuditLog.action == "next_date.correct")).all()
        assert audit.before["review_status"] == "not_needed" and audit.after["review_status"] == "rejected"
        assert "List the matter after 3 weeks" in audit.before["phrase"]
        assert REASON not in str(audit.after) and audit.after["entered_ref_no"] == out["entered"]["ref_no"]
        (ev,) = s.scalars(
            sa.select(Event).where(Event.case_id == case.id, Event.type == EventType.NEXT_DATE_REVIEWED)
        ).all()
        assert ev.payload["action"] == "corrected"
        _court_untouched(s, case.id, None)
    # followups-2, decision 2 (owner, 3 Nov 2026, option A, in place of owner check J): while the correction stands a
    # date entered by hand would not be used, so it is refused
    r = api.post(
        f"/cases/{case.id}/next-dates", headers=w.login(api, "edu_admin"), json={"next_date": str(h.days(27))}
    )
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "correction_stands"), r.text
    # keep with no report open
    r = api.post(f"/next-dates/{row.id}/keep", headers=root, json={})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "not_reported")


def test_correct_without_a_date_asks_for_one_and_a_matrix_type_may_correct(api, world):
    with world.Session() as s:
        case, order, row = _read_case(s, world)
        s.execute(
            sa.update(RolePermission)
            .where(
                RolePermission.role == Role.DEPT_HEAD,
                RolePermission.permission == Permission.NEXT_DATES_CORRECT,
            )
            .values(is_enabled=True)
        )
        s.commit()
    r = api.post(f"/next-dates/{row.id}/correct", headers=w.login(api, "edu_head"), json={"reason": REASON})
    assert r.status_code == 200, r.text
    assert r.json()["entered"] is None and r.json()["next_hearing"] is None
    with world.Session() as s:
        _, admin = world.actor(s, "edu_admin")
        items = next_dates.review_items(s, admin).items
        assert [(i["id"], i["reason"]) for i in items] == [(order.id, "marked_wrong")]
        assert (
            s.scalar(sa.select(AuditLog.actor_office_code).where(AuditLog.action == "next_date.correct"))
            == "EDU"
        )
    # the reading is gone: nothing left to correct
    r = api.post(f"/next-dates/{row.id}/correct", headers=w.login(api, "root"), json={"reason": REASON})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "not_order_reading")


def test_correct_on_a_case_the_court_has_listed_changes_only_the_order_tier(api, world):
    with world.Session() as s:
        case, order, row = _read_case(
            s, world, text=f"List this matter on {h.dmy(h.days(10))}.", next_hearing=h.days(12)
        )
        s.refresh(case)
        assert (case.next_hearing_on, case.next_hearing_differs_on) == (h.days(12), h.days(10))
        s.commit()
    r = api.post(
        f"/next-dates/{row.id}/correct",
        headers=w.login(api, "root"),
        json={"reason": REASON, "next_date": str(h.days(12))},
    )
    assert r.status_code == 200, r.text
    nh = r.json()["next_hearing"]
    assert (nh["date"], nh["basis"], nh["differs"]) == (str(h.days(12)), "court", None)
    with world.Session() as s:
        entered = s.get(NextDate, uuid.UUID(r.json()["entered"]["id"]))
        assert entered.review_status == ReviewStatus.SUPERSEDED  # the court's record outranks it at once
        _court_untouched(s, case.id, h.days(12))


def test_corrected_flag_only_for_corrections(world):
    """Design `next-date-direct-followups`, decision 1: a manual date is a correction only when its order has a reading
    marked wrong; a plain entry for an unclear order is not."""
    from aslms.services import assistant_facts, next_hearing

    with world.Session() as s:
        root_actor, root = world.actor(s, "root")
        actor, admin = world.actor(s, "edu_admin")
        # Correct Misread Next Date with a date
        case, order, row = _read_case(s, world)
        next_dates.correct(s, root_actor, root, row.id, reason=REASON, next_date=h.days(26))
        out = next_hearing.next_hearing_out(s, case)
        assert (out["basis"], out["corrected"]) == ("manual", True)
        (line,) = assistant_facts.next_hearing(s, case).lines
        assert f"(corrected by hand: the date read from the order of {h.days(-2):%d %b %Y} was wrong)" in line
        assert next_hearing.words(out).endswith(
            f"(corrected by hand; the order of {h.days(-2):%d %b %Y} was misread)"
        )
        # an entry from Next Dates to Enter for an unclear order
        unclear = h.claimed(s, world)
        unclear_order = h.order_with_text(
            s, unclear, "List the matter after the ensuing vacation.", order_date=h.days(-2)
        )
        h.read(s)
        assert h.rows(s, unclear) == []
        next_dates.enter(s, actor, admin, unclear, next_date=h.days(20), order_id=unclear_order.id)
        out = next_hearing.next_hearing_out(s, unclear)
        assert (out["basis"], out["corrected"], out["order"]["id"]) == ("manual", False, unclear_order.id)
        assert (
            "entered by hand; the court has given no date"
            in assistant_facts.next_hearing(s, unclear).lines[0]
        )
        # marked wrong without a date, then entered
        later, later_order, later_row = _read_case(s, world)
        next_dates.correct(s, root_actor, root, later_row.id, reason=REASON)
        assert next_hearing.next_hearing_out(s, later) is None
        next_dates.enter(s, actor, admin, later, next_date=h.days(22), order_id=later_order.id)
        out = next_hearing.next_hearing_out(s, later)
        assert (out["date"], out["basis"], out["corrected"]) == (h.days(22), "manual", True)
        # every other basis says false
        court = h.claimed(s, world, next_hearing=h.days(9))
        assert next_hearing.next_hearing_out(s, court)["corrected"] is False
        s.rollback()


def test_keep_closes_the_report(api, world):
    with world.Session() as s:
        case, order, row = _read_case(s, world)
        s.commit()
    api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "edu_off1"), json={"reason": REASON})
    r = api.post(
        f"/next-dates/{row.id}/keep", headers=w.login(api, "root"), json={"note": "the order says three"}
    )
    assert r.status_code == 200 and r.json() == {"kept": True}
    with world.Session() as s:
        (alert,) = _report_alerts(s, row)
        assert alert.status == AlertStatus.DONE and alert.data["closed_reason"] == "kept"
        (audit,) = s.scalars(sa.select(AuditLog).where(AuditLog.action == "next_date.report_kept")).all()
        assert "the order says three" not in str(audit.after)
        assert s.get(NextDate, row.id).review_status == ReviewStatus.NOT_NEEDED
    assert api.post(f"/next-dates/{row.id}/keep", headers=w.login(api, "root"), json={}).status_code == 409


def test_a_report_after_a_closed_one_raises_a_new_alert(api, world):
    """Review finding: `alerts.dedupe_key` is unique across every status, so a second report on the same reading
    after Reading Is Right must take a new key and reach the correctors again (decision 17, Deviation 16)."""
    with world.Session() as s:
        case, order, row = _read_case(s, world)
        s.commit()
    api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "edu_off1"), json={"reason": REASON})
    api.post(f"/next-dates/{row.id}/keep", headers=w.login(api, "root"), json={})
    again = "Page 3 says four weeks; the reading still looks wrong to me."
    r = api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "edu_admin"), json={"reason": again})
    assert r.status_code == 201, r.text
    with world.Session() as s:
        first, second = _report_alerts(s, row)
        assert first.status == AlertStatus.DONE and second.status == AlertStatus.OPEN
        assert second.dedupe_key == f"next_date_reported:{row.id}:2"
        assert r.json()["alert_ref_no"] == second.ref_no != first.ref_no
        assert second.data["reason"] == again
        notified = set(
            s.scalars(sa.select(Notification.user_id).where(Notification.alert_id == second.id)).all()
        )
        assert world.user(s, "root").id in notified
    detail = api.get(f"/cases/{case.id}", headers=w.login(api, "edu_admin")).json()
    assert detail["next_hearing"]["reported_at"] is not None
    r = api.post(f"/next-dates/{row.id}/report", headers=w.login(api, "edu_off1"), json={"reason": REASON})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "already_reported")
    # Reading Is Right finds the numbered alert too
    assert api.post(f"/next-dates/{row.id}/keep", headers=w.login(api, "root"), json={}).status_code == 200
    with world.Session() as s:
        assert {a.status for a in _report_alerts(s, row)} == {AlertStatus.DONE}


def test_the_sweep_closes_a_report_after_a_newer_order(world):
    with world.Session() as s:
        case, order, row = _read_case(s, world)
        actor, off1 = world.actor(s, "edu_off1")
        next_dates.report_wrong(s, actor, off1, row.id, reason=REASON)
        h.order_with_text(s, case, "List the matter after 2 weeks.", order_date=h.days(-1))
        h.read(s)
        c = alerts.sweep_dates(s, now=datetime.now(UTC))
        assert c["closed_next_date_report"] == 1
        (alert,) = _report_alerts(s, row)
        assert alert.status == AlertStatus.EXPIRED and alert.data["closed_reason"] == "no_longer_used"
        s.rollback()


# ------------------------------------------------------------------------------------------------ the seed


def test_the_seed_carries_both_functions(world):
    with world.Session() as s:
        labels = {
            r.code: (r.label, r.description, r.module)
            for r in s.scalars(sa.select(RefPermission).where(RefPermission.code.like("next_dates.%"))).all()
        }
        assert labels["next_dates.report_wrong"][0] == "Report Wrong Next Date"
        assert labels["next_dates.correct"] == (
            "Correct Misread Next Date",
            "Mark a next date read from an order as wrong and enter the right date if the order shows it. "
            "Court records never change.",
            "next_dates",
        )
        assert labels["next_dates.review"][:2] == (
            "Enter Next Dates",
            "Enter the next date when the court's order gives none.",
        )
        enabled = {
            (r.role.value if hasattr(r.role, "value") else r.role): r.is_enabled
            for r in s.scalars(
                sa.select(RolePermission).where(
                    RolePermission.permission == Permission.NEXT_DATES_REPORT_WRONG
                )
            ).all()
        }
        assert {k for k, v in enabled.items() if v} == {
            "dept_head",
            "dept_admin",
            "dept_officer",
            "directorate_user",
        }
        correct = s.scalars(
            sa.select(RolePermission.is_enabled).where(
                RolePermission.permission == Permission.NEXT_DATES_CORRECT
            )
        ).all()
        assert correct and not any(correct)
        assert access.has(s, world.user(s, "root"), Permission.NEXT_DATES_CORRECT)
        group = access_seed.permission_group(Permission.NEXT_DATES_CORRECT)
        assert group[:2] == ("alerts", "Alerts")
        assert access_seed.permission_group(Permission.NEXT_DATES_REPORT_WRONG)[2] == 3
        before = s.scalar(sa.select(sa.func.count()).select_from(RolePermission))
        report = seed_all(s)
        assert s.scalar(sa.select(sa.func.count()).select_from(RolePermission)) == before
        assert not report.inserted.get("ref_permission_relabelled")
        s.rollback()


def test_overrides_and_delegation(world):
    with world.Session() as s:
        override(s, world, "edu_off1", Permission.NEXT_DATES_REPORT_WRONG, PermissionEffect.DENY)
        assert not access.has(s, world.user(s, "edu_off1"), Permission.NEXT_DATES_REPORT_WRONG)
        override(s, world, "edu_off1", Permission.NEXT_DATES_CORRECT, PermissionEffect.GRANT)
        assert access.has(s, world.user(s, "edu_off1"), Permission.NEXT_DATES_CORRECT)
        # the department admin cannot give a function they do not hold
        actor, admin = world.actor(s, "edu_admin")
        with pytest.raises(access.Forbidden, match="do not hold"):
            access.set_override(
                s,
                actor,
                admin,
                world.membership(s, "edu_off2"),
                Permission.NEXT_DATES_CORRECT,
                PermissionEffect.GRANT,
            )
        s.rollback()


# ------------------------------------------------------------------------------------------------ followups-2
# design next-date-direct-followups-2, decisions 1 to 3: no date entered behind a standing correction; a correction
# can be reported and corrected again


def _listed_text(n: int) -> str:
    return f"List this matter on {h.dmy(h.days(n))}."


def _corrected_case(s, world, *, on=15, to=20):
    """Order O read `on` days ahead, corrected by the Super Administrator to `to` days ahead."""
    case, order, row = _read_case(s, world, text=_listed_text(on))
    root_actor, root = world.actor(s, "root")
    _, corr = next_dates.correct(s, root_actor, root, row.id, reason=REASON, next_date=h.days(to))
    return case, order, row, corr


def _counts(s) -> tuple[int, int, int]:
    return tuple(
        s.scalar(sa.select(sa.func.count()).select_from(model)) for model in (NextDate, Event, AuditLog)
    )


def _refused(fn, *a, **kw) -> WorkflowError:
    with pytest.raises(WorkflowError) as exc:
        fn(*a, **kw)
    return exc.value


def _value(s, case):
    from aslms.services import next_hearing

    return next_hearing.compute(s, [case.id])[case.id]


def test_enter_refused_while_a_correction_stands(api, world):
    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        s.commit()
    admin = w.login(api, "edu_admin")
    with world.Session() as s:
        before = _counts(s)
    r = api.post(f"/cases/{case.id}/next-dates", headers=admin, json={"next_date": str(h.days(25))})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "correction_stands", "message": next_dates.CORRECTION_STANDS}
    with world.Session() as s:
        assert _counts(s) == before  # no row, no event, no audit row
        stored = s.get(Case, case.id)
        assert (stored.next_hearing_on, stored.next_hearing_next_date_id) == (h.days(20), corr.id)
    detail = api.get(f"/cases/{case.id}", headers=admin).json()
    assert (detail["next_hearing"]["date"], detail["next_hearing"]["corrected"]) == (str(h.days(20)), True)
    wf = detail["workflow"]
    assert (wf["next_dates"], wf["next_dates_blocked"]) == (False, "correction_stands")
    assert wf["next_date_report"] is True
    target = wf["next_date_target"]
    assert (target["id"], target["next_date"], target["corrected"]) == (str(corr.id), str(h.days(20)), True)
    assert target["order"] == {
        "id": str(order.id),
        "order_no": order.order_no,
        "order_date": str(order.order_date),
    }


def test_confirm_and_reject_refused_while_a_correction_stands(world):
    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        older = h.order_with_text(s, case, "Issue notice.", order_date=h.days(-10))
        pending = NextDate(
            case_id=case.id,
            next_date=h.days(12),
            source=NextDateSource.ORDER_SPECIFIC,
            order_id=older.id,
            needs_review=True,
            review_status=ReviewStatus.PENDING,
        )
        s.add(pending)
        s.flush()
        actor, admin = world.actor(s, "edu_admin")
        before = _counts(s)
        e = _refused(next_dates.confirm, s, actor, admin, pending.id)
        assert (e.code, e.http_status) == ("correction_stands", 409)
        for replacement in (None, h.days(30)):
            e = _refused(
                next_dates.reject, s, actor, admin, pending.id, note="wrong", replacement=replacement
            )
            assert e.code == "correction_stands"
        assert _counts(s) == before
        assert h.refreshed(s, pending).review_status == ReviewStatus.PENDING
        s.rollback()


def test_entry_allowed_once_the_correction_has_passed(world):
    from aslms.services import next_hearing

    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        assert next_hearing.entry_block(s, case) == "correction_stands"
        assert next_hearing.entry_block(s, case, today=h.days(21)) is None  # passed: it no longer stands
        # the correction's date passes (written directly: the clock cannot move inside a test)
        s.execute(sa.update(NextDate).where(NextDate.id == corr.id).values(next_date=h.days(-1)))
        s.flush()
        assert next_hearing.entry_block(s, case) is None
        actor, admin = world.actor(s, "edu_admin")
        entered = next_dates.enter(s, actor, admin, case, next_date=h.days(25))
        v = _value(s, case)
        assert (v.date, v.next_date_id, v.corrected) == (h.days(25), entered.id, False)
        s.rollback()


def test_court_date_ahead_answers_court_date_fixed(world):
    from aslms.services import next_hearing

    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        case.next_hearing_date = h.days(9)  # after the order: the court's record outranks the correction
        s.flush()
        assert next_hearing.entry_block(s, case) == "court_date_fixed"
        actor, admin = world.actor(s, "edu_admin")
        assert (
            _refused(next_dates.enter, s, actor, admin, case, next_date=h.days(25)).code == "court_date_fixed"
        )
        s.rollback()


def test_case_entered_by_hand_is_not_refused(world):
    """Decision 1, last bullet: on a case entered by hand the holder's newer entered date already wins over a
    correction made before it, so entering is not refused there."""
    from aslms.core.config import Settings
    from aslms.services import next_hearing
    from tests.db.test_case_entry import _manual

    settings = Settings(
        _env_file=None, aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters", redis_url=None
    )
    with world.Session() as s:
        _court, _ct, result = _manual(s, world, settings, number=77)
        case_id = result.case.id
        s.commit()
    with world.Session() as s:
        case = s.get(Case, case_id)
        order = h.order_with_text(s, case, _listed_text(15), order_date=h.days(-1))
        h.read(s)
        assert _value(s, case).basis.value == "order"
        reading = s.scalar(
            sa.select(NextDate).where(
                NextDate.order_id == order.id, NextDate.source == NextDateSource.ORDER_SPECIFIC
            )
        )
        root_actor, root = world.actor(s, "root")
        _, corr = next_dates.correct(s, root_actor, root, reading.id, reason=REASON, next_date=h.days(20))
        s.commit()
    with world.Session() as s:
        case = s.get(Case, case_id)
        v = _value(s, case)
        assert (v.next_date_id, v.corrected) == (corr.id, True)
        assert next_hearing.entry_block(s, case) is None  # not refused on a case entered by hand
        actor, admin = world.actor(s, "edu_admin")
        entered = next_dates.enter(s, actor, admin, case, next_date=h.days(25))
        s.commit()
    with world.Session() as s:
        case = s.get(Case, case_id)
        assert (case.next_hearing_on, case.next_hearing_next_date_id) == (h.days(25), entered.id)


def test_correct_a_correction_with_a_new_date(world):
    from aslms.services import next_hearing

    other = "The order says twenty-five days; the first correction took the wrong line."
    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        root_actor, root = world.actor(s, "root")
        rejected, again = next_dates.correct(s, root_actor, root, corr.id, reason=other, next_date=h.days(25))
        assert rejected.id == corr.id
        corr = h.refreshed(s, corr)
        assert (corr.review_status, corr.note) == (ReviewStatus.REJECTED, other)
        assert corr.reviewed_by_user_id == world.user(s, "root").id and corr.reviewed_at is not None
        assert again.order_id == order.id and again.id != corr.id
        out = next_hearing.next_hearing_out(s, case)
        assert (out["date"], out["basis"], out["corrected"]) == (h.days(25), "manual", True)
        reviewed = [
            e.payload
            for e in h.events(s, case, EventType.NEXT_DATE_REVIEWED)
            if e.payload["next_date_id"] == str(corr.id)
        ]
        assert len(reviewed) == 1
        assert reviewed[0]["action"] == "corrected" and reviewed[0]["was_correction"] is True
        assert (reviewed[0]["next_date"], reviewed[0]["corrected_to"]) == (str(h.days(20)), str(h.days(25)))
        audits = s.scalars(
            sa.select(AuditLog).where(AuditLog.action == "next_date.correct", AuditLog.entity_id == corr.id)
        ).all()
        assert len(audits) == 1 and other not in str(audits[0].after)
        s.rollback()


def test_correct_a_correction_without_a_date(world):
    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        root_actor, root = world.actor(s, "root")
        _, entered = next_dates.correct(s, root_actor, root, corr.id, reason=REASON)
        assert entered is None and h.refreshed(s, corr).review_status == ReviewStatus.REJECTED
        assert _value(s, case) is None and h.refreshed(s, case).next_hearing_on is None
        actor, admin = world.actor(s, "edu_admin")
        # the order is an enter item again (its reading marked wrong): the withdrawn correction answers nothing
        items = next_dates.review_items(s, admin).items
        assert [(i["id"], i["reason"]) for i in items] == [(order.id, "marked_wrong")]
        entered = next_dates.enter(s, actor, admin, case, next_date=h.days(22), order_id=order.id)
        v = _value(s, case)
        assert (v.date, v.next_date_id) == (h.days(22), entered.id)
        s.rollback()


def test_correct_back_to_an_earlier_corrected_date_reopens_it(world):
    with world.Session() as s:
        case, order, row, first = _corrected_case(s, world, to=20)
        root_actor, root = world.actor(s, "root")
        _, second = next_dates.correct(s, root_actor, root, first.id, reason=REASON, next_date=h.days(25))
        _, back = next_dates.correct(s, root_actor, root, second.id, reason=REASON, next_date=h.days(20))
        assert back.id == first.id  # reopened, not inserted: no integrity error
        back = h.refreshed(s, back)
        assert back.review_status == ReviewStatus.NOT_NEEDED
        assert (back.reviewed_at, back.reviewed_by_user_id, back.note) == (None, None, None)
        assert back.updated_by == world.user(s, "root").id
        per_date = s.execute(
            sa.select(NextDate.next_date, sa.func.count())
            .where(NextDate.case_id == case.id, NextDate.source == NextDateSource.MANUAL)
            .group_by(NextDate.next_date)
        ).all()
        assert dict(per_date) == {h.days(20): 1, h.days(25): 1}
        (audit,) = s.scalars(
            sa.select(AuditLog).where(AuditLog.action == "next_date.reopened", AuditLog.entity_id == first.id)
        ).all()
        assert audit.after["reason"] == {"basis": "correction", "corrects": str(second.id)}
        assert _value(s, case).next_date_id == first.id
        # and corrected once more: its second review keeps an event of its own
        next_dates.correct(s, root_actor, root, first.id, reason=REASON, next_date=h.days(25))
        assert (
            len(
                [
                    e
                    for e in h.events(s, case, EventType.NEXT_DATE_REVIEWED)
                    if e.payload["next_date_id"] == str(first.id)
                ]
            )
            == 2
        )
        assert _value(s, case).next_date_id == second.id
        s.rollback()


def test_first_correction_to_a_date_with_a_closed_manual_row_reopens_it(world):
    with world.Session() as s:
        case, order, row = _read_case(s, world, text=_listed_text(15))
        closed = NextDate(
            ref_no=f"T/NXT/{uuid.uuid4().hex[:10]}",
            case_id=case.id,
            next_date=h.days(20),
            source=NextDateSource.MANUAL,
            order_id=order.id,
            review_status=ReviewStatus.SUPERSEDED,
        )
        s.add(closed)
        s.flush()
        root_actor, root = world.actor(s, "root")
        _, entered = next_dates.correct(s, root_actor, root, row.id, reason=REASON, next_date=h.days(20))
        assert entered.id == closed.id and h.refreshed(s, closed).review_status == ReviewStatus.NOT_NEEDED
        assert _value(s, case).next_date_id == closed.id
        assert (
            s.scalar(
                sa.select(sa.func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "next_date.reopened", AuditLog.entity_id == closed.id)
            )
            == 1
        )
        s.rollback()


def test_correct_to_the_date_in_use_is_refused(api, world):
    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        s.commit()
    r = api.post(
        f"/next-dates/{corr.id}/correct",
        headers=w.login(api, "root"),
        json={"reason": REASON, "next_date": str(h.days(20))},
    )
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "already_entered"), r.text
    assert r.json()["detail"]["message"] == next_dates.ALREADY_CORRECTED
    with world.Session() as s:
        assert s.get(NextDate, corr.id).review_status == ReviewStatus.NOT_NEEDED


def test_report_and_keep_on_a_correction(world):
    from aslms.services import next_hearing

    with world.Session() as s:
        case, order, row, corr = _corrected_case(s, world)
        actor, off1 = world.actor(s, "edu_off1")
        root_actor, root = world.actor(s, "root")
        alert = next_dates.report_wrong(s, actor, off1, corr.id, reason=REASON)
        assert alert.dedupe_key == f"next_date_reported:{corr.id}"
        assert next_dates.keep(s, root_actor, root, corr.id) == 1
        assert h.refreshed(s, alert).status == AlertStatus.DONE
        assert h.refreshed(s, corr).review_status == ReviewStatus.NOT_NEEDED  # the correction is kept
        second = next_dates.report_wrong(s, actor, off1, corr.id, reason=REASON)
        assert second.dedupe_key == f"next_date_reported:{corr.id}:2"
        c = alerts.sweep_dates(s, now=datetime.now(UTC))
        assert c["closed_next_date_report"] == 0  # open while the correction stands
        assert h.refreshed(s, second).status == AlertStatus.OPEN
        case.next_hearing_date = h.days(9)  # the court gives a date ahead
        s.flush()
        next_hearing.refresh(s, [case.id])
        assert h.refreshed(s, corr).review_status == ReviewStatus.SUPERSEDED
        c = alerts.sweep_dates(s, now=datetime.now(UTC))
        assert c["closed_next_date_report"] == 1
        assert h.refreshed(s, second).status == AlertStatus.EXPIRED
        s.rollback()
