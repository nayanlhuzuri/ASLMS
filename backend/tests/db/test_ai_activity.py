"""The AI and Search tab's lists against the database (design `system-health-tabs`, decisions 26 to 30): the latest
summaries and the summaries not written only for the cases the caller may see and never with the error text, the
precedent-note versions without the issue or the officer, the research chunks not yet indexed by state, the health
reader guard, 503 `search_timeout` on a cancelled read, and no audit row."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
import sqlalchemy as sa

from aslms.domain.documents import OrderKind
from aslms.domain.events import AuditLog
from aslms.domain.precedent import PrecedentNote, PrecedentNoteVersion, PrecedentVersionState
from aslms.services import ai_activity, source_failures
from aslms.services import research_index as ri
from aslms.services import summaries as sm
from tests.db import docs_support as ds
from tests.db import research_support as rs
from tests.db import summary_support as su
from tests.db.world import make_case

URLS = (
    "/admin/data-health/ai/summaries",
    "/admin/data-health/ai/summary-failures",
    "/admin/data-health/ai/precedent-versions",
    "/admin/data-health/ai/research-unindexed",
)
SECRET = "connection refused at 10.0.0.9 with token abc"


@pytest.fixture()
def scene(world):
    """Case A (EDU's, claimed) with a written case summary; case B (in no department) with a withheld one; an open
    summary failure on each subject kind, one per case."""
    with world.Session() as s:
        a, order_a = su.judged_case(s, world, case_no="WP(C)/901/2025")
        b, order_b = su.judged_case(s, world, claimed=False, case_no="WP(C)/902/2025")
        s.commit()
        ids = {"a": a.id, "b": b.id, "order_a": order_a.id, "order_b": order_b.id}
    su.write_one(world, su.connector(world, su.fake()), sm.Subject("case", ids["a"]))
    su.write_one(world, su.connector(world, su.fake(su.BAD_CASE_REPLY)), sm.Subject("case", ids["b"]))
    with world.Session() as s:
        source_failures.record(s, sm.FAILURE_KIND, f"order:{ids['order_a']}", SECRET, "timeout")
        source_failures.record(s, sm.FAILURE_KIND, f"case:{ids['b']}", SECRET, "invalid_reply")
        s.commit()
    return ids


def _cfg():
    return rs.settings()


def test_latest_summaries_visible_only(world, scene):
    with world.Session() as s:
        everyone = ai_activity.latest_summaries(s, _cfg(), world.user(s, "root"))
        cases = {i["case"]["id"]: i for i in everyone["items"]}
        assert set(cases) == {scene["a"], scene["b"]}
        a, b = cases[scene["a"]], cases[scene["b"]]
        assert a["subject"] == "case" and a["outcome"] == "written" and a["withheld_reason"] is None
        assert b["outcome"] == "withheld" and b["withheld_reason"] and b["shortened"] == 0
        assert everyone["next_offset"] is None
        other = ai_activity.latest_summaries(s, _cfg(), world.user(s, "health_off"))
        assert scene["a"] not in {i["case"]["id"] for i in other["items"]}
        page = ai_activity.latest_summaries(s, _cfg(), world.user(s, "root"), limit=1)
        assert len(page["items"]) == 1 and page["next_offset"] == 1


def test_summary_failures_no_error_text(world, scene):
    with world.Session() as s:
        got = ai_activity.summary_failures(s, _cfg(), world.user(s, "root"))
        assert got["total"] == 2
        by_subject = {i["subject"]: i for i in got["items"]}
        assert by_subject["order"]["case"]["id"] == scene["a"]
        assert by_subject["order"]["order_id"] == scene["order_a"]
        assert by_subject["order"]["order_date"] == date(2025, 3, 12)
        assert by_subject["case"]["case"]["id"] == scene["b"] and by_subject["case"]["order_id"] is None
        assert {i["family"] for i in got["items"]} == {"timeout", "invalid_reply"}
        assert SECRET not in repr(got)
        other = ai_activity.summary_failures(s, _cfg(), world.user(s, "health_off"))
        assert scene["a"] not in {i["case"]["id"] for i in other["items"]}
        assert other["total"] == len(other["items"])


def _note(s, world, state: PrecedentVersionState, **kw) -> PrecedentNoteVersion:
    note = PrecedentNote(user_id=world.user(s, "edu_off1").id, issue="withheld retiral benefits", cases=10)
    s.add(note)
    s.flush()
    version = PrecedentNoteVersion(note_id=note.id, version=1, state=state, cases=10, mode="ollama", **kw)
    s.add(version)
    s.flush()
    return version


def test_precedent_versions_private(world):
    with world.Session() as s:
        queued = _note(s, world, PrecedentVersionState.QUEUED)
        failed = _note(
            s, world, PrecedentVersionState.FAILED, error_family="timeout", finished_at=datetime.now(UTC)
        )
        s.commit()
        got = ai_activity.latest_precedent_versions(s, _cfg())
    states = {i["id"]: i for i in got["items"]}
    assert states[queued.id]["state"] == "queued" and states[queued.id]["entries"] == {}
    assert states[failed.id]["state"] == "failed" and states[failed.id]["error_family"] == "timeout"
    assert "withheld retiral benefits" not in repr(got)
    for item in got["items"]:
        assert not {"note_id", "issue", "user_id", "filters", "candidates", "cases"} & set(item)


def test_unindexed_chunks_states(world):
    with world.Session() as s:
        for n in range(2):
            case = make_case(s, case_no=f"WP(C)/91{n}/2025")
            body = rs.PENSION_BODY.replace(
                "teacher", ("teacher", "headmaster")[n]
            )  # two sets: identical bodies share one
            rs.court_order(s, case, body=body, heading="JUDGMENT", kind=OrderKind.JUDGMENT)
        rs.read_orders(s)
        ri.sync_sets(s, profile=rs.PROFILE)
        s.commit()
        chunks = rs.chunks(s)
        assert len(chunks) >= 2
        refused = chunks[0]
        source_failures.record(s, ri.FAILURE_KIND, str(refused.id), SECRET, "too_long")
        s.commit()
        root = world.user(s, "root")
        every = ai_activity.unindexed_chunks(s, _cfg(), root, "all", 50, live_key=rs.KEY)
        assert len(every["items"]) == len(chunks)
        got = ai_activity.unindexed_chunks(s, _cfg(), root, "refused", 50, live_key=rs.KEY)
        assert [i["chunk_id"] for i in got["items"]] == [refused.id]
        assert got["items"][0]["state"] == "refused" and got["items"][0]["family"] == "too_long"
        assert got["items"][0]["attempts"] >= 1
        waiting = ai_activity.unindexed_chunks(s, _cfg(), root, "waiting", 50, live_key=rs.KEY)
        assert len(waiting["items"]) == len(chunks) - 1
        assert {i["state"] for i in waiting["items"]} == {"waiting"}
        for item in every["items"]:
            assert item["case"]["id"]
            if item["kind"] == "order_body":
                assert item["order_id"] and item["order_date"]
        assert SECRET not in repr(every)
        with pytest.raises(ValueError):
            ai_activity.unindexed_chunks(s, _cfg(), root, "bogus", live_key=rs.KEY)


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


def _audit_count(world) -> int:
    with world.Session() as s:
        return s.scalar(sa.select(sa.func.count()).select_from(AuditLog))


def test_ai_lists_need_health_reader_and_are_never_audited(world, api, scene):
    hdr = ds.login(api, "health_off")
    for url in URLS:
        assert api.get(url, headers=hdr).status_code == 403, url
    hdr = ds.login(api, "root")
    before = _audit_count(world)
    for url in URLS:
        r = api.get(url, headers=hdr)
        assert r.status_code == 200, (url, r.text)
        assert "items" in r.json()
    assert api.get(URLS[1], headers=hdr).json()["total"] == 2
    assert SECRET not in api.get(URLS[1], headers=hdr).text
    assert api.get(URLS[3] + "?state=refused", headers=hdr).status_code == 200
    assert api.get(URLS[3] + "?state=bogus", headers=hdr).status_code == 422
    assert api.get(URLS[0] + "?limit=51", headers=hdr).status_code == 422
    assert _audit_count(world) == before


def test_ai_lists_timeout_503(world, api, monkeypatch):
    monkeypatch.setattr(ai_activity, "isolated", lambda *a, **k: (None, True))
    hdr = ds.login(api, "root")
    for url in URLS:
        r = api.get(url, headers=hdr)
        assert r.status_code == 503, url
        assert r.json()["detail"]["code"] == "search_timeout", url
