"""Cases entered by hand, round 5 (design `manual-case-entry`, decision 55, backlog row 297): the two read-only
server additions the portal needs. The Dashboard's attention items "Enter What Happened" (`hearing_update_due`, the
07:30 reminder's rule) and "Manual Cases Without a Next Date" (`manual_no_next_date`) on `GET /dashboard/me`, scoped as
the next-date item (`next_dates.review` with a working basis, visible, not merged), a case listed once; and the subject
groups an officer may name on the entry form (`GET /case-entries/subject-groups`, behind `cases.enter`, id and label of
the active groups only). Nothing is written; no court call; no test sets the master switch."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa

from aslms.core.config import Settings
from aslms.domain.alerts import NextDate, NextDateSource
from aslms.domain.insights import InsightGroup
from aslms.domain.org import PermissionEffect
from aslms.domain.reference import Permission
from aslms.services import case_entry, dashboard, hearing_reminders
from aslms.services.reporting_common import ReportConfig
from aslms.services.workflow_common import today_ist
from tests.db.report_support import override, row_counts
from tests.db.test_case_entry import _forum, _lookup, _save, _values

MANUAL = {"hearing_update_due", "manual_no_next_date"}


@pytest.fixture()
def settings():
    return Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        redis_url=None,
    )


def _entered(s, world, settings, number: int, *, next_in: int | None):
    """A forum case entered by hand by edu_off1 (who holds it), with its next hearing `next_in` days from today (None:
    no date given). The forum is made once per test."""
    from aslms.domain.courts import CaseType, Court

    court = s.scalar(sa.select(Court).where(Court.ref_code == "CATG"))
    if court is None:
        court, ct = _forum(s)
    else:
        ct = s.scalar(sa.select(CaseType).where(CaseType.court_id == court.id))
    row = _lookup(
        s,
        world,
        "edu_off1",
        {"court_id": str(court.id), "case_type_id": str(ct.id), "number": number, "year": 2026},
        settings,
    )
    extra = {}
    if next_in is not None:
        extra = {
            "next_hearing_date": (today_ist() + timedelta(days=max(next_in, 1))).isoformat(),
            "next_purpose": "Hearing",
        }
    case = _save(
        s, world, "edu_off1", row, _values(court, ct, number, 2026, **extra), settings, confirm=False
    ).case
    if next_in is not None and next_in <= 0:
        passed = today_ist() + timedelta(days=next_in)
        s.execute(
            sa.update(NextDate)
            .where(NextDate.case_id == case.id, NextDate.source == NextDateSource.MANUAL)
            .values(next_date=passed)
        )
        case.next_hearing_on = passed
        s.flush()
    return case


def _att(s, world, key: str, **kw) -> list[tuple[str, object]]:
    return [
        (i["kind"], i["case"]["id"]) for i in dashboard.me_block(s, world.user(s, key), **kw)["attention"]
    ]


def _items(s, world, key: str) -> list[dict]:
    return dashboard.me_block(s, world.user(s, key))["attention"]


# ------------------------------------------------------------------------------------------------ the Dashboard


def test_manual_attention_items_order_and_words(world, settings):
    with world.Session() as s:
        ahead = _entered(s, world, settings, 31, next_in=5)  # a date to come: no item
        late = _entered(s, world, settings, 32, next_in=-3)
        later = _entered(s, world, settings, 33, next_in=-1)
        none = _entered(s, world, settings, 34, next_in=None)
        items = _items(s, world, "edu_off1")
        kinds = [(i["kind"], i["case"]["id"]) for i in items]
        assert kinds == [
            ("hearing_update_due", late.id),
            ("hearing_update_due", later.id),
            ("manual_no_next_date", none.id),
        ]
        assert ahead.id not in {c for _, c in kinds}
        t = today_ist()
        first, _, last = items
        assert first["title"] == dashboard.HEARING_UPDATE_TITLE == "Hearing passed, nothing recorded"
        assert first["date"] == t - timedelta(days=3)
        assert first["detail"] == f"Hearing of {dashboard._day(t - timedelta(days=3))}, 3 days ago"
        assert (
            first["pending_action"] is None and first["overdue_days"] == 0 and first["next_date_id"] is None
        )
        assert last["title"] == dashboard.NO_NEXT_DATE_TITLE == "Give the next hearing date"
        assert last["date"] is None and last["detail"] == f"Entered by hand on {dashboard._day(t)}"
        # the badges ("Enter What Happened", "No Next Date") are never repeated by the title or the detail
        for i in items:
            for word in ("enter what happened", "no next date"):
                assert not i["title"].lower().startswith(word) and not i["detail"].lower().startswith(word)
        # the list size holds across the kinds
        cut = _att(s, world, "edu_off1", config=ReportConfig(list_size=2))
        assert cut == kinds[:2]
        s.rollback()


def test_due_case_is_listed_once_and_leaves_after_the_update(world, settings):
    with world.Session() as s:
        case = _entered(s, world, settings, 41, next_in=-2)
        assert _att(s, world, "edu_off1") == [("hearing_update_due", case.id)]
        # "Enter What Happened" with "No Date Given": nothing is due, and the case has no date to come
        actor, user = world.actor(s, "edu_off1")
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": today_ist() - timedelta(days=2),
                "what_happened": "The bench did not sit",
                "outcome": "other",
                "no_date_reason": "No date was announced",
            },
        )
        assert _att(s, world, "edu_off1") == [("manual_no_next_date", case.id)]
        # a next date given by Update After Hearing clears it
        case_entry.hearing_update(
            s,
            actor,
            user,
            case,
            {
                "hearing_date": today_ist() - timedelta(days=1),
                "what_happened": "Adjourned at the request of the petitioner",
                "outcome": "adjourned",
                "next_date": today_ist() + timedelta(days=10),
                "next_purpose": "Hearing",
            },
        )
        assert _att(s, world, "edu_off1") == []
        s.rollback()


def test_manual_attention_follows_the_reminder_rule(world, settings):
    """The dashboard's "Enter What Happened" is the 07:30 reminder's set narrowed to the caller's own work."""
    with world.Session() as s:
        late = _entered(s, world, settings, 51, next_in=-4)
        _entered(s, world, settings, 52, next_in=3)
        due = {c.id for c, _ in hearing_reminders.due_rows(s, today_ist())}
        assert due == {late.id}
        assert {c for k, c in _att(s, world, "edu_off1") if k == "hearing_update_due"} == due
        s.rollback()


def test_manual_attention_scope(world, settings):
    """Another department's officer, an officer of the same department with no working basis on the case, a State
    reader and an officer without `next_dates.review` see neither item; a merged or disposed case leaves the list."""
    from aslms.domain.cases import CaseStatus

    with world.Session() as s:
        late = _entered(s, world, settings, 61, next_in=-2)
        none = _entered(s, world, settings, 62, next_in=None)
        for key in ("health_off", "oversight", "edu_auditor"):
            assert all(k not in MANUAL for k, _ in _att(s, world, key))
        assert _att(s, world, "edu_off2") == []  # the cases are with edu_off1, not allotted to edu_off2
        override(s, world, "edu_off1", Permission.NEXT_DATES_REVIEW, PermissionEffect.DENY)
        assert _att(s, world, "edu_off1") == []
        override(s, world, "edu_off1", Permission.NEXT_DATES_REVIEW, None)
        assert {c for _, c in _att(s, world, "edu_off1")} == {late.id, none.id}
        none.status = CaseStatus.DISPOSED
        late.merged_into_case_id = none.id
        s.flush()
        # the disposed case may now be Ready to Close; neither manual item stays
        assert [k for k, _ in _att(s, world, "edu_off1") if k in MANUAL] == []
        s.rollback()


def test_manual_attention_writes_nothing(world, settings):
    with world.Session() as s:
        _entered(s, world, settings, 71, next_in=-2)
        _entered(s, world, settings, 72, next_in=None)
        s.commit()
        before = row_counts(s)
        for key in ("edu_off1", "edu_off2", "health_off", "oversight"):
            dashboard.me_block(s, world.user(s, key))
        assert not s.new and not s.dirty and not s.deleted
        assert row_counts(s) == before


def test_the_api_answers_the_manual_items(world, settings, tmp_path):
    from tests.db import docs_support as ds

    with world.Session() as s:
        late = _entered(s, world, settings, 81, next_in=-2)
        none = _entered(s, world, settings, 82, next_in=None)
        s.commit()
        late_id, none_id = str(late.id), str(none.id)
    api = ds.make_api(world, tmp_path)
    try:
        body = api.get("/dashboard/me", headers=ds.login(api, "edu_off1")).json()
        assert [(i["kind"], i["case"]["id"]) for i in body["attention"]] == [
            ("hearing_update_due", late_id),
            ("manual_no_next_date", none_id),
        ]
        other = api.get("/dashboard/me", headers=ds.login(api, "health_off")).json()
        assert other["attention"] == []
    finally:
        api.__exit__(None, None, None)


# ------------------------------------------------------------------------------------------------ the subject groups


def _groups(s) -> tuple[InsightGroup, InsightGroup]:
    on = InsightGroup(kind="subject", code="entry_land", label="Entry Land", sort_order=1)
    off = InsightGroup(
        kind="subject",
        code="entry_old",
        label="Entry Old",
        sort_order=2,
        is_active=False,
        deactivated_at=datetime.now(UTC),
    )
    fam = InsightGroup(kind="family", code="entry_family", label="Entry Family", sort_order=3)
    s.add_all([on, off, fam])
    s.flush()
    return on, off


def test_subject_group_choices_are_the_active_subject_groups(world):
    with world.Session() as s:
        on, off = _groups(s)
        choices = case_entry.subject_group_choices(s)
        assert all(set(c) == {"id", "label"} for c in choices)
        ids = [c["id"] for c in choices]
        assert on.id in ids and off.id not in ids
        active = s.scalars(
            sa.select(InsightGroup)
            .where(InsightGroup.kind == "subject", InsightGroup.is_active.is_(True))
            .order_by(InsightGroup.sort_order, InsightGroup.code)
        ).all()
        assert ids == [g.id for g in active]
        # the empty case: no active subject group gives an empty list (fixture only, rolled back)
        s.execute(sa.text("SET LOCAL session_replication_role = replica"))
        s.execute(sa.delete(InsightGroup).where(InsightGroup.kind == "subject"))
        assert case_entry.subject_group_choices(s) == []
        s.rollback()


def test_subject_groups_api_is_behind_cases_enter(world, tmp_path):
    from tests.db import docs_support as ds

    with world.Session() as s:
        on, off = _groups(s)
        s.commit()
        on_id, off_id = str(on.id), str(off.id)
    api = ds.make_api(world, tmp_path)
    try:
        r = api.get("/case-entries/subject-groups", headers=ds.login(api, "edu_off1"))
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        assert {"id": on_id, "label": "Entry Land"} in items
        assert off_id not in {i["id"] for i in items}
        assert all(set(i) == {"id", "label"} for i in items)
        assert api.get("/case-entries/subject-groups").status_code == 401
        r = api.get("/case-entries/subject-groups", headers=ds.login(api, "edu_auditor"))  # no `cases.enter`
        assert r.status_code == 403
    finally:
        api.__exit__(None, None, None)
