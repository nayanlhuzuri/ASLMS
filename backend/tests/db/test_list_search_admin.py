"""Search and sort on Administration and the other pages (design list-search, round 3: decisions 19-24, 31, 32, 34
and 36).

The head-change requests' `q` stays in the caller's scope and `total_all` is the count without it; every server sort
of the round pages stably (each row once, the same set as the default order) and changes neither the scope nor the
totals; the conversations' `q` never matches another person's conversation; the logins' sorts keep the scope; the
duplicates' `q` matches either case of a row; a request's items narrow and order; the audit log and the court call
log walk both directions with a cursor that carries its direction."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa

from aslms.core.clock import IST
from aslms.domain.assistant import AssistantConversation, AssistantScope
from aslms.domain.cases import Case, CaseLink, LinkKind
from aslms.domain.events import AuditLog
from aslms.domain.ops import FetchKind, FetchLane, FetchQueueItem, FetchStatus, NapixCallLog, SourceFailure
from aslms.domain.tickets import AdminTicket
from aslms.services import case_dedupe, tickets
from tests.db import docs_support as ds
from tests.db.world import make_case


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(world, tmp_path, assistant_mode="preview")
    yield client
    client.__exit__(None, None, None)


def _walk(api, path: str, headers: dict, params: dict[str, Any], *, size: int, key: str = "id") -> list[Any]:
    """Every row of an offset-paged list, page by page."""
    out: list[Any] = []
    offset = 0
    while True:
        r = api.get(path, headers=headers, params={**params, "limit": size, "offset": offset})
        assert r.status_code == 200, r.text
        body = r.json()
        rows = body if isinstance(body, list) else body["items"]
        out.extend(row[key] for row in rows)
        if len(rows) < size:
            return out
        offset += size


# ------------------------------------------------------------------------------------------------ tickets


def _replace(s, world, admin_key: str, dept: str, incoming_key: str):
    actor, admin = world.actor(s, admin_key)
    return tickets.request_head_change(
        s,
        actor,
        admin,
        {
            "operation": "replace" if dept == "EDU" else "set",
            "department_code": dept,
            "incoming": {"membership_id": str(world.membership(s, incoming_key).id)},
            **({"outgoing": {"mode": "retype"}} if dept == "EDU" else {}),
        },
        request_remark="the order of 1 Oct",
    )


@pytest.fixture()
def ticket_refs(world) -> dict[str, list[str]]:
    """Three EDU requests (two withdrawn, one open) and two HEALTH requests (one withdrawn, one open)."""
    out: dict[str, list[str]] = {"EDU": [], "HEALTH": []}
    with world.Session() as s:
        for dept, admin_key, incoming, times in (
            ("EDU", "edu_admin", "edu_off1", 3),
            ("HEALTH", "health_admin", "health_off", 2),
        ):
            for i in range(times):
                t = _replace(s, world, admin_key, dept, incoming)
                out[dept].append(t.ref_no)
                if i < times - 1:
                    actor, admin = world.actor(s, admin_key)
                    tickets.withdraw(s, actor, admin, t)
                s.flush()
        s.commit()
    return out


def test_tickets_q_stays_in_scope(api, world, ticket_refs):
    h = ds.login(api, "edu_admin")
    base = api.get("/admin/tickets", headers=h, params={"status": "all"}).json()
    assert base["total"] == 3 and base["total_all"] is None
    health_ref = ticket_refs["HEALTH"][0]
    # another department's reference finds nothing for a department administrator
    r = api.get("/admin/tickets", headers=h, params={"status": "all", "q": health_ref}).json()
    assert r["total"] == 0 and r["items"] == [] and r["total_all"] == base["total"]
    r = api.get("/admin/tickets", headers=h, params={"status": "all", "q": "health"}).json()
    assert r["total"] == 0 and r["total_all"] == 3
    # the super admin finds it, by reference, by department name words and by requester
    hr = ds.login(api, "root")
    r = api.get("/admin/tickets", headers=hr, params={"status": "all", "q": health_ref}).json()
    assert [i["ref_no"] for i in r["items"]] == [health_ref] and r["total_all"] == 5
    by_dept = api.get("/admin/tickets", headers=hr, params={"status": "all", "q": "HEALTH"}).json()
    assert {i["department_code"] for i in by_dept["items"]} == {"HEALTH"} and by_dept["total"] == 2
    own = ticket_refs["EDU"][0]
    r = api.get("/admin/tickets", headers=h, params={"status": "all", "q": own}).json()
    assert [i["ref_no"] for i in r["items"]] == [own]
    # a date query matches the day the requests were opened (IST)
    with world.Session() as s:
        opened = s.scalar(sa.select(sa.func.min(AdminTicket.created_at)))
    day = opened.astimezone(IST).date()
    r = api.get("/admin/tickets", headers=hr, params={"status": "all", "q": day.isoformat()}).json()
    assert r["total"] == 5
    # a search is a read: bad values answer 400 bad_q
    bad = api.get("/admin/tickets", headers=h, params={"q": "x"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_q"


@pytest.mark.parametrize("key", ["opened", "department", "kind"])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_tickets_sort_pages_stably(api, world, ticket_refs, key, direction):
    h = ds.login(api, "root")
    default = _walk(api, "/admin/tickets", h, {"status": "all"}, size=50, key="ref_no")
    walked = _walk(
        api, "/admin/tickets", h, {"status": "all", "sort": key, "dir": direction}, size=2, key="ref_no"
    )
    assert len(walked) == len(set(walked)) == 5 and set(walked) == set(default)
    if key == "department":
        body = api.get(
            "/admin/tickets", headers=h, params={"status": "all", "sort": key, "dir": direction}
        ).json()
        codes = [i["department_code"] for i in body["items"]]
        assert codes == sorted(codes, reverse=direction == "desc")
    # a department administrator's list is the same set under any sort
    he = ds.login(api, "edu_admin")
    mine = _walk(
        api, "/admin/tickets", he, {"status": "all", "sort": key, "dir": direction}, size=2, key="ref_no"
    )
    assert set(mine) == set(ticket_refs["EDU"])


def test_tickets_default_is_oldest_first_and_bad_sort(api, world, ticket_refs):
    h = ds.login(api, "root")
    body = api.get("/admin/tickets", headers=h, params={"status": "all"}).json()
    stamps = [i["created_at"] for i in body["items"]]
    assert stamps == sorted(stamps)
    newest = api.get("/admin/tickets", headers=h, params={"status": "all", "sort": "opened"}).json()
    assert [i["created_at"] for i in newest["items"]] == sorted(stamps, reverse=True)
    for params in ({"sort": "created_at"}, {"sort": "id; drop table"}, {"dir": "asc"}):
        r = api.get("/admin/tickets", headers=h, params=params)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_sort", params
        assert r.json()["detail"]["allowed"] == ["opened", "department", "kind"]


# ------------------------------------------------------------------------------------------------ users


@pytest.mark.parametrize("key", ["email", "name", "last_login"])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_users_sort_pages_stably(api, world, key, direction):
    with world.Session() as s:
        # a few logins signed in at different times, the rest never
        from aslms.domain.org import User

        for i, k in enumerate(("edu_off1", "edu_off2", "health_off")):
            s.execute(
                sa.update(User)
                .where(User.id == world.users[k].id)
                .values(last_login_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=i))
            )
        s.commit()
    for login in ("root", "edu_admin"):
        h = ds.login(api, login)
        default = _walk(api, "/admin/users", h, {}, size=200)
        walked = _walk(api, "/admin/users", h, {"sort": key, "dir": direction}, size=3)
        assert len(walked) == len(set(walked)) and set(walked) == set(default), login
        r = api.get("/admin/users", headers=h, params={"sort": key, "dir": direction, "limit": 1})
        assert r.headers["X-Total-Count"] == str(len(default))
    h = ds.login(api, "root")
    rows = api.get("/admin/users", headers=h, params={"sort": key, "dir": direction}).json()
    if key == "last_login":
        stamps = [u["last_login_at"] for u in rows]
        present = [t for t in stamps if t]
        assert present == sorted(present, reverse=direction == "desc")
        assert stamps[: len(present)] == present  # blanks last in both directions
    if key == "name":
        names = [u["full_name"].lower() for u in rows]
        assert names == sorted(names, reverse=direction == "desc")


def test_users_bad_sort(api, world):
    r = api.get("/admin/users", headers=ds.login(api, "root"), params={"sort": "password_hash"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_sort"
    assert r.json()["detail"]["allowed"] == ["email", "name", "last_login"]


# ------------------------------------------------------------------------------------------------ conversations


@pytest.fixture()
def conversations(world) -> dict[str, Any]:
    now = datetime.now(UTC)
    with world.Session() as s:
        case = make_case(s, case_no="WP(C)/77/2025")
        off1 = world.users["edu_admin"].id
        off2 = world.users["edu_off2"].id
        rows = [
            AssistantConversation(
                user_id=off1,
                scope=AssistantScope.RESEARCH,
                title=f"Pension delay {i}",
                last_message_at=now - timedelta(hours=i),
            )
            for i in range(4)
        ]
        rows.append(
            AssistantConversation(
                user_id=off1, scope=AssistantScope.RESEARCH, title="Land acquisition", last_message_at=None
            )
        )
        rows.append(
            AssistantConversation(
                user_id=off1,
                scope=AssistantScope.CASE,
                case_id=case.id,
                title="About the writ",
                last_message_at=now,
            )
        )
        # another person's conversation with the same words
        rows.append(
            AssistantConversation(
                user_id=off2, scope=AssistantScope.RESEARCH, title="Pension delay secret", last_message_at=now
            )
        )
        s.add_all(rows)
        s.commit()
        return {"cnr": case.cnr, "case_no": case.case_no_text}


def test_conversations_q_only_own(api, world, conversations):
    from aslms.services import ownership as own

    with world.Session() as s:
        case = s.scalar(sa.select(Case).where(Case.cnr == conversations["cnr"]))
        actor, admin = world.actor(s, "edu_admin")
        own.claim(s, actor, admin, case)
        s.commit()
    h = ds.login(api, "edu_admin")
    base = api.get("/assistant/conversations", headers=h).json()
    assert base["total"] == 6
    assert base["total_all"] is None
    for sort in (None, "last_message", "started", "title"):
        params = {"q": "pension secret", **({"sort": sort} if sort else {})}
        r = api.get("/assistant/conversations", headers=h, params=params).json()
        assert r["total"] == 0 and r["total_all"] == base["total"], sort
        r = api.get(
            "/assistant/conversations", headers=h, params={"q": "pension", **({"sort": sort} if sort else {})}
        )
        body = r.json()
        assert body["total"] == 4 and all(i["title"].startswith("Pension delay ") for i in body["items"]), (
            sort
        )
    by_case = api.get("/assistant/conversations", headers=h, params={"q": conversations["cnr"]}).json()
    assert [i["title"] for i in by_case["items"]] == ["About the writ"]
    by_no = api.get("/assistant/conversations", headers=h, params={"q": "77/2025"}).json()
    assert [i["title"] for i in by_no["items"]] == ["About the writ"]
    bad = api.get("/assistant/conversations", headers=h, params={"q": "p"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_q"


@pytest.mark.parametrize("key", ["last_message", "started", "title"])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_conversations_sort_pages_stably(api, world, conversations, key, direction):
    h = ds.login(api, "edu_admin")
    default = _walk(api, "/assistant/conversations", h, {"scope": "research"}, size=50)
    walked = _walk(
        api, "/assistant/conversations", h, {"scope": "research", "sort": key, "dir": direction}, size=2
    )
    assert len(walked) == len(set(walked)) == 5 and set(walked) == set(default)
    body = api.get(
        "/assistant/conversations", headers=h, params={"scope": "research", "sort": key, "dir": direction}
    )
    items = body.json()["items"]
    if key == "last_message":
        assert items[-1]["last_message_at"] is None  # blanks last in both directions
    if key == "title":
        titles = [i["title"].lower() for i in items]
        assert titles == sorted(titles, reverse=direction == "desc")


# ------------------------------------------------------------------------------------------------ queue


@pytest.mark.parametrize("key", ["priority", "created", "attempts", "not_before"])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_queue_sort_pages_stably(api, world, key, direction):
    now = datetime.now(UTC)
    with world.Session() as s:
        for i in range(7):
            s.add(
                FetchQueueItem(
                    kind=FetchKind.DOSSIER,
                    ref=f"GAHC01{i:06d}2025",
                    priority=40 + i % 3,
                    status=FetchStatus.FAILED,
                    attempts=i % 4,
                    not_before=now + timedelta(minutes=i) if i % 2 else None,
                    lane=FetchLane.LOAD,
                )
            )
        s.commit()
    h = ds.login(api, "central_op")
    default = _walk(api, "/admin/napix/queue", h, {"status": "failed"}, size=50)
    walked = _walk(api, "/admin/napix/queue", h, {"status": "failed", "sort": key, "dir": direction}, size=3)
    assert len(walked) == len(set(walked)) == 7 and set(walked) == set(default)
    r = api.get(
        "/admin/napix/queue", headers=h, params={"status": "failed", "sort": key, "dir": direction}
    ).json()
    assert r["total"] == 7
    if key == "attempts":
        tries = [i["attempts"] for i in r["items"]]
        assert tries == sorted(tries, reverse=direction == "desc")
    if key == "not_before":
        nb = [i["not_before"] for i in r["items"]]
        assert nb[-4:] == [None] * 4 and None not in nb[:3]  # blanks last in both directions
    bad = api.get("/admin/napix/queue", headers=h, params={"sort": "ref"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_sort"


# ------------------------------------------------------------------------------------------------ duplicates


def test_duplicates_q_matches_either_case(api, world):
    with world.Session() as s:
        a = make_case(s, cnr="GAHC010000712025", case_no="WP(C)/71/2025")
        b = make_case(s, cnr="GAHC010000722025", case_no="WA/72/2025")
        c = make_case(s, cnr="GAHC010000732025", case_no="WA/73/2025")
        d = make_case(s, cnr="GAHC010000742025", case_no="WA/74/2025")
        s.add(CaseLink(kind=LinkKind.COURT_DUPLICATE, from_case_id=a.id, to_case_id=b.id))
        s.add(CaseLink(kind=LinkKind.COURT_DUPLICATE, from_case_id=c.id, to_case_id=d.id))
        s.add(SourceFailure(kind=case_dedupe.FAILURE_KIND, ref=f"{c.id}|{d.id}", error="same number"))
        s.add(SourceFailure(kind=case_dedupe.FAILURE_KIND, ref=f"{a.id}|{b.id}", error="same number"))
        s.commit()
    h = ds.login(api, "oversight")
    path = "/admin/data-load/duplicates"
    for kind in ("court", "review"):
        base = api.get(path, headers=h, params={"kind": kind}).json()
        assert base["total"] == 2 and base["total_all"] is None
        # the first case of a row, then the second
        for q, cnr in (("GAHC010000712025", "GAHC010000712025"), ("WA/74/2025", "GAHC010000732025")):
            r = api.get(path, headers=h, params={"kind": kind, "q": q}).json()
            assert r["total"] == 1 and r["total_all"] == 2, (kind, q)
            assert r["items"][0]["case"]["cnr"] == cnr, (kind, q)
        none = api.get(path, headers=h, params={"kind": kind, "q": "GAHC019999992025"}).json()
        assert none == {"total": 0, "total_all": 2, "items": []}
        # oldest first is the exact reverse of newest first
        newest = [i["case"]["cnr"] for i in api.get(path, headers=h, params={"kind": kind}).json()["items"]]
        oldest = [
            i["case"]["cnr"]
            for i in api.get(path, headers=h, params={"kind": kind, "dir": "asc"}).json()["items"]
        ]
        assert oldest == list(reversed(newest))
    bad = api.get(path, headers=h, params={"q": "ab"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_q"
    bad = api.get(path, headers=h, params={"dir": "up"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_sort"


def test_duplicates_q_review_ref_not_a_uuid(api, world):
    """A review row whose `ref` parts are not uuids never raises: it matches no search and the others still do."""
    with world.Session() as s:
        a = make_case(s, cnr="GAHC010000752025", case_no="WP(C)/75/2025")
        b = make_case(s, cnr="GAHC010000762025", case_no="WA/76/2025")
        s.add(SourceFailure(kind=case_dedupe.FAILURE_KIND, ref=f"{a.id}|{b.id}", error="same number"))
        s.add(SourceFailure(kind=case_dedupe.FAILURE_KIND, ref="not-a-uuid|", error="garbled"))
        s.add(
            SourceFailure(kind=case_dedupe.FAILURE_KIND, ref=f"{a.id}x|{str(b.id).upper()}", error="garbled")
        )
        s.commit()
    h = ds.login(api, "oversight")
    path = "/admin/data-load/duplicates"
    for q, total in (("GAHC010000752025", 1), ("WA/76/2025", 2), ("GAHC019999992025", 0)):
        r = api.get(path, headers=h, params={"kind": "review", "q": q})
        assert r.status_code == 200, r.text
        assert r.json()["total"] == total and r.json()["total_all"] == 3, q


def test_duplicates_q_on_merged_rows(api, world):
    with world.Session() as s:
        holder = make_case(s, cnr="GAHC010000812025", case_no="WP(C)/81/2025")
        gone = make_case(s, cnr="GAHC010000822025", case_no="WP(C)/82/2025")
        gone.merged_into_case_id = holder.id
        s.commit()
    h = ds.login(api, "root")
    for q in ("GAHC010000812025", "GAHC010000822025"):
        r = api.get("/admin/data-load/duplicates", headers=h, params={"kind": "merged", "q": q}).json()
        assert r["total"] == 1 and r["items"][0]["case"]["cnr"] == "GAHC010000822025", q


# ------------------------------------------------------------------------------------------------ request items


def test_request_items_q_and_sort(api, world):
    from tests.db.test_collect_now import _held, _orders

    with world.Session() as s:
        one = _held(s, "GAHC010000912025", case_no="WP(C)/91/2025")
        two = _held(s, "GAHC010000922025", case_no="WA/92/2025")
        fresh = _held(s, "GAHC010000932025", case_no="WA/93/2025", age=timedelta(minutes=2))
        _orders(s, fresh, 3)
        refs = [one.ref_no, two.ref_no, fresh.ref_no]
        s.commit()
    h = ds.login(api, "root")
    r = api.post("/admin/data-load/collect", json={"kind": "cases", "refs": refs}, headers=h)
    assert r.status_code == 202, r.text
    path = f"/admin/data-load/requests/{r.json()['request_id']}"
    base = api.get(path, headers=h).json()
    assert base["items_total"] == len(base["items"]) == 5 and base["total_all"] is None
    queued = [i["ref"] for i in base["items"]]
    # by the reference's words, and by the case search on the item's case
    by_cnr = api.get(path, headers=h, params={"q": "GAHC010000932025"}).json()
    assert by_cnr["items_total"] == 3 and by_cnr["total_all"] == 5
    assert all(i["ref"].startswith("GAHC010000932025|") for i in by_cnr["items"])
    by_no = api.get(path, headers=h, params={"q": "WP(C)/91/2025"}).json()
    assert [i["ref"] for i in by_no["items"]] == ["GAHC010000912025"]
    assert by_no["total"] == base["total"]  # the request's own total (the progress) does not move
    # sorts: every item once, in the chosen order
    for key in ("ref", "state", "attempts"):
        for direction in ("asc", "desc"):
            seen: list[str] = []
            for offset in range(0, 5, 2):
                page = api.get(
                    path, headers=h, params={"sort": key, "dir": direction, "limit": 2, "offset": offset}
                )
                assert page.status_code == 200, page.text
                seen.extend(i["ref"] for i in page.json()["items"])
            assert sorted(seen) == sorted(queued) and len(seen) == 5, (key, direction)
            if key == "ref":
                assert seen == sorted(queued, reverse=direction == "desc")
    bad = api.get(path, headers=h, params={"sort": "priority"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_sort"
    bad = api.get(path, headers=h, params={"q": "G"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "bad_q"


def test_request_without_items_counts_total_all_with_q(api, world):
    """A request with no item rows (nothing of its own queued) answers `total_all` whenever `q` is sent, as the API
    reference says, and no item matches."""
    from aslms.services.audit import Actor, write_audit
    from aslms.services.collect import COLLECT_ACTION

    with world.Session() as s:
        row = write_audit(
            s,
            Actor.system("test"),
            COLLECT_ACTION,
            "data_load",
            None,
            after={"kind": "cases", "refs": [], "fresh": [], "bulk": False},
        )
        rid = row.id
        s.commit()
    h = ds.login(api, "root")
    path = f"/admin/data-load/requests/{rid}"
    base = api.get(path, headers=h)
    assert base.status_code == 200, base.text
    assert base.json()["items_total"] == 0 and base.json()["total_all"] is None
    searched = api.get(path, headers=h, params={"q": "GAHC010000912025"}).json()
    assert searched["items"] == [] and searched["items_total"] == 0 and searched["total_all"] == 0
    sorted_only = api.get(path, headers=h, params={"sort": "ref"}).json()
    assert sorted_only["total_all"] is None


# ------------------------------------------------------------------------------------------------ cursors


def _walk_cursor(api, path: str, headers: dict, params: dict[str, Any], key: str) -> list[Any]:
    out: list[Any] = []
    cursor = None
    while True:
        r = api.get(path, headers=headers, params={**params, **({"cursor": cursor} if cursor else {})})
        assert r.status_code == 200, r.text
        body = r.json()
        out.extend(i[key] for i in body["items"])
        cursor = body["next_cursor"]
        if not cursor:
            return out


def test_audit_cursor_both_directions(api, world):
    from aslms.services import ownership as own

    with world.Session() as s:
        actor, admin = world.actor(s, "edu_admin")
        for _ in range(3):
            own.claim(s, actor, admin, make_case(s))
        s.commit()
    h = ds.login(api, "edu_auditor")
    newest = _walk_cursor(api, "/audit", h, {"limit": 3}, "id")
    oldest = _walk_cursor(api, "/audit", h, {"limit": 3, "dir": "asc"}, "id")
    assert len(newest) >= 4 and len(oldest) == len(set(oldest)) == len(newest)
    assert oldest == list(reversed(newest))
    with world.Session() as s:
        first = s.scalar(sa.select(AuditLog.id).order_by(AuditLog.created_at, AuditLog.id).limit(1))
    assert oldest[0] == str(first)
    # a cursor made newest first, sent with oldest first, is refused
    cursor = api.get("/audit", headers=h, params={"limit": 2}).json()["next_cursor"]
    r = api.get("/audit", headers=h, params={"limit": 2, "dir": "asc", "cursor": cursor})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_cursor"
    r = api.get("/audit", headers=h, params={"dir": "sideways"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_sort"


def test_calls_cursor_both_directions(api, world):
    now = datetime.now(UTC)
    with world.Session() as s:
        for i in range(7):
            s.add(
                NapixCallLog(
                    api="hc-cnr-api/CNR",
                    params_sha256="0" * 64,
                    ok=i % 2 == 0,
                    called_at=now - timedelta(seconds=10 * (i + 1)),
                )
            )
        s.commit()
    h = ds.login(api, "central_op")
    newest = _walk_cursor(api, "/admin/napix/calls", h, {"limit": 3}, "id")
    oldest = _walk_cursor(api, "/admin/napix/calls", h, {"limit": 3, "dir": "asc"}, "id")
    assert len(newest) == 7 and oldest == list(reversed(newest))
    cursor = api.get("/admin/napix/calls", headers=h, params={"limit": 2, "dir": "asc"}).json()["next_cursor"]
    r = api.get("/admin/napix/calls", headers=h, params={"limit": 2, "cursor": cursor})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_cursor"
    # Failed Only and the court service filter still narrow, in either direction
    failed = _walk_cursor(api, "/admin/napix/calls", h, {"limit": 2, "dir": "asc", "ok": "false"}, "id")
    assert len(failed) == 3


def test_audit_old_two_part_cursor_reads_newest_first(api, world):
    import base64

    from aslms.services import ownership as own

    with world.Session() as s:
        actor, admin = world.actor(s, "edu_admin")
        for _ in range(3):
            own.claim(s, actor, admin, make_case(s))
        s.commit()
    h = ds.login(api, "edu_auditor")
    cursor = api.get("/audit", headers=h, params={"limit": 2}).json()["next_cursor"]
    padded = cursor + "=" * (-len(cursor) % 4)
    parts = base64.urlsafe_b64decode(padded).decode().split("|")
    old = base64.urlsafe_b64encode("|".join(parts[-2:]).encode()).decode().rstrip("=")
    assert len(parts) == 3
    mine = api.get("/audit", headers=h, params={"limit": 2, "cursor": cursor}).json()
    legacy = api.get("/audit", headers=h, params={"limit": 2, "cursor": old}).json()
    assert [i["id"] for i in legacy["items"]] == [i["id"] for i in mine["items"]]
    r = api.get("/audit", headers=h, params={"cursor": "!!not-a-cursor"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_cursor"
