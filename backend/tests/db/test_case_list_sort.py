"""Sorting on the case lists (design list-search, round 2: decisions 31, 32, 36 and 37).

For every case-list endpoint, each allowed key in both directions: walking small pages yields every row once and the
same set as the default order, `total` does not move, and another department's case never appears. Case numbers sort
by type, then number, then year, with a case lacking a registration number last in both directions; a key outside a
list's allow-list is 400 `bad_sort` with the allowed keys; `relevance` is offered only with words."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa

from aslms.domain.alerts import AlertKind, NextDate, NextDateSource, ReviewStatus, Severity
from aslms.domain.cases import Case, NextHearingBasis
from aslms.domain.documents import DocumentText
from aslms.domain.ownership import CaseOfficeScore, ScoreBand
from aslms.services import alerts, next_hearing
from aslms.services import ownership as own
from aslms.services.cases import refresh_search_vector
from tests.db import docs_support as ds
from tests.db import next_dates_support as nd
from tests.db import workflow_support as w
from tests.db.alerts_support import recommend
from tests.db.world import make_case

UNCLEAR = "On the prayer of the parties, list the matter after the ensuing vacation."

# (user, path, keys): each case list with the keys of the design's API table
ENDPOINTS: list[tuple[str, str, tuple[str, ...]]] = [
    ("edu_off1", "/inbox/mine?view=all", ("due", "next_hearing", "case_no", "claimed")),
    ("edu_off1", "/inbox/mine?view=working", ("due", "next_hearing", "case_no", "claimed")),
    ("edu_admin", "/inbox/claimed?case_state=all", ("next_hearing", "case_no", "claimed")),
    ("edu_admin", "/inbox/recommended", ("score", "next_hearing", "case_no")),
    ("edu_admin", "/inbox/pool", ("next_hearing", "best_score", "case_no")),
    ("edu_admin", "/inbox/transfers", ("requested", "case_no")),
    ("edu_off2", "/custody/held?scope=me", ("due", "since", "case_no", "next_hearing")),
    ("edu_admin", "/custody/held?scope=owned", ("due", "since", "case_no")),
    ("edu_off1", "/custody/sent", ("sent", "case_no", "due")),
    ("edu_off1", "/custody/sent?still_out=true", ("sent", "case_no", "due")),
    ("edu_off1", "/alerts", ("raised", "due")),
    ("edu_admin", "/next-dates/review", ("act_by", "order_date", "case_no")),
    ("edu_admin", "/cases", ("next_hearing", "case_no", "year")),
    (
        "edu_admin",
        "/cases/search?q=zebra&visible_only=true",
        ("relevance", "next_hearing", "case_no", "year"),
    ),
    ("edu_admin", "/documents/search?q=vacation", ("relevance", "date")),
]

# case numbers of the Department list: decision 37's examples, with ties on the type and a case with no number
NUMBERS = [
    ("WP(C)", 10, 2025),
    ("WP(C)", 9, 2025),
    ("WA", 1, 2024),
    ("WP(C)", 1, 2024),
    ("WP(C)", 9, 2024),
    (None, None, None),
]


@pytest.fixture()
def api(world, tmp_path):
    w.widen(world)
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


def _number(case, spec) -> None:
    kind, no, year = spec
    case.case_type_text, case.reg_no, case.reg_year = kind, no, year
    case.case_no_text = f"{kind}/{no}/{year}" if kind else None


@pytest.fixture()
def scene(world) -> dict[str, Any]:
    """EDU's lists, each with several rows and ties (same next hearing, same due date, blanks), and HEALTH's case
    (ZEBRA HEALTH, WP(C) 4321/2025), claimed and recommended there, which no EDU list may show."""
    today = nd.days(0)
    with world.Session() as s:
        edu = world.office(s, "EDU")
        off1 = world.user(s, "edu_off1")
        # cases needing a next date entered (claimed by EDU, no court date), each with an unclear order
        for i, spec in enumerate(NUMBERS):
            case = nd.claimed(s, world)
            _number(case, spec)
            case.petitioner_summary = f"ZEBRA REVIEW {i}"
            nd.order_with_text(s, case, UNCLEAR, order_date=nd.days(-1 - i % 3))
        nd.read(s)
        # files: assigned to edu_off1 (who holds them), sent on to edu_off2 with due dates (ties and a blank)
        hearings = [today + timedelta(days=d) for d in (3, 3, 10, 1)] + [None]
        dues = [w.in_days(5), w.in_days(5), None, w.in_days(2), w.in_days(9)]
        for i, (hearing, due) in enumerate(zip(hearings, dues, strict=True)):
            case = w.claimed_case(s, world)
            _number(case, ("WP(C)", 100 + i % 3, 2023 + i % 2))
            case.next_hearing_date = hearing
            next_hearing.refresh(s, [case.id])
            case.petitioner_summary = f"ZEBRA FILE {i}"
            w.send(s, world, "edu_off1", case, "edu_off2", due_date=due)
            alerts.raise_alert(
                s,
                case=case,
                kind=AlertKind.NEW_ORDER,
                key=f"test:sort:{case.id}",
                office=edu,
                severity=Severity.NORMAL,
                due_at=None if i == 2 else datetime.now(UTC) + timedelta(days=i % 2),
                data={"order_no": "1", "order_date": today.isoformat()},
                recipients=[off1],
            )
        # the pool: recommended to EDU with scores (ties and a blank best score)
        for i, score in enumerate((0.9, 0.9, 0.6, 0.55, 0.95)):
            case = make_case(s, pet=f"ZEBRA POOL {i}", next_hearing=today + timedelta(days=i % 2))
            recommend(
                s, world, case, "EDU", score=score, band=ScoreBand.HIGH if score > 0.85 else ScoreBand.MEDIUM
            )
            if i != 3:
                s.add(
                    CaseOfficeScore(
                        case_id=case.id, office_id=edu.id, score=score, signals=[], engine_version="1.1"
                    )
                )
        # transfers out of EDU
        actor, admin = world.actor(s, "edu_admin")
        for _ in range(3):
            case = nd.claimed(s, world)
            own.request_transfer(s, actor, admin, case, to_office_code="HEALTH", reason="theirs")
        # HEALTH's case
        health = make_case(s, pet="ZEBRA HEALTH", case_no="WP(C)/4321/2025")
        health.case_type_text, health.reg_no, health.reg_year = "WP(C)", 4321, 2025
        recommend(s, world, health, "HEALTH", score=0.9)
        h_actor, h_admin = world.actor(s, "health_admin")
        own.claim(s, h_actor, h_admin, health)
        nd.order_with_text(s, health, UNCLEAR)
        s.flush()
        refresh_search_vector(s, list(s.scalars(sa.select(Case.id)).all()))
        # the extraction job's word index of each order's text
        s.execute(
            sa.update(DocumentText).values(
                search_vector=sa.func.to_tsvector("english", DocumentText.full_text)
            )
        )
        s.commit()
        return {"health_ref": health.ref_no}


def _refs(node: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "ref_no" and isinstance(v, str):
                out.add(v)
            else:
                out |= _refs(v)
    elif isinstance(node, list):
        for v in node:
            out |= _refs(v)
    return out


def _key(item: dict[str, Any]) -> str:
    """A row's own identity: its id, the leg's, the document's, or the case's reference."""
    for nested in ("leg", "document"):
        if isinstance(item.get(nested), dict) and item[nested].get("id"):
            return f"{nested}:{item[nested]['id']}"
    if item.get("id"):
        return f"{item.get('kind', 'row')}:{item['id']}"
    return f"case:{item['case']['ref_no']}"


def _get(api, headers, path: str, **params) -> dict[str, Any]:
    join = "&" if "?" in path else "?"
    query = "&".join(f"{k}={v}" for k, v in params.items() if v is not None)
    r = api.get(f"{path}{join}{query}" if query else path, headers=headers)
    assert r.status_code == 200, (path, params, r.text)
    return r.json()


def _walk(
    api, headers, path: str, *, limit: int = 2, **params
) -> tuple[list[str], int, list[dict[str, Any]]]:
    keys: list[str] = []
    items: list[dict[str, Any]] = []
    offset = 0
    total = None
    while True:
        page = _get(api, headers, path, limit=limit, offset=offset, **params)
        total = page["total"] if total is None else total
        assert page["total"] == total, (path, params)
        items += page["items"]
        keys += [_key(i) for i in page["items"]]
        offset += limit
        if offset >= total or not page["items"]:
            return keys, total, items


@pytest.mark.parametrize(("user", "path", "keys"), ENDPOINTS, ids=[p for _, p, _ in ENDPOINTS])
def test_pages_never_repeat_or_skip_and_scope_is_unchanged(api, scene, user, path, keys):
    headers = w.login(api, user)
    whole = _get(api, headers, path, limit=200)
    expected = {_key(i) for i in whole["items"]}
    assert len(expected) >= 3, (path, whole["total"])
    assert scene["health_ref"] not in _refs(whole["items"])
    default, total, _ = _walk(api, headers, path)
    assert len(default) == len(set(default)) and set(default) == expected and total == whole["total"]
    for key in keys:
        for direction in ("asc", "desc"):
            walked, total, items = _walk(api, headers, path, sort=key, dir=direction)
            assert len(walked) == len(set(walked)), (path, key, direction, walked)
            assert set(walked) == expected, (path, key, direction)
            assert total == whole["total"], (path, key, direction)
            assert scene["health_ref"] not in _refs(items), (path, key, direction)
        # without `dir` the key's first direction
        _get(api, headers, path, sort=key, limit=200)


def _numbers(items: list[dict[str, Any]]) -> list[str | None]:
    return [i["case"]["case_no_text"] for i in items]


@pytest.mark.parametrize(
    ("user", "path"),
    [
        ("edu_admin", "/inbox/claimed?case_state=all"),
        ("edu_admin", "/cases"),
        ("edu_admin", "/next-dates/review"),
    ],
)
def test_case_no_order(api, scene, user, path):
    headers = w.login(api, user)
    _, _, items = _walk(api, headers, path, limit=3, sort="case_no", dir="asc")
    numbers = _numbers(items)
    assert numbers.index("WP(C)/9/2025") < numbers.index("WP(C)/10/2025")
    assert numbers.index("WA/1/2024") < numbers.index("WP(C)/1/2024")
    # same type and number: the earlier year first
    assert numbers.index("WP(C)/9/2024") < numbers.index("WP(C)/9/2025")
    _numbered_first(numbers)
    _, _, items = _walk(api, headers, path, limit=3, sort="case_no", dir="desc")
    numbers = _numbers(items)
    assert numbers.index("WP(C)/10/2025") < numbers.index("WP(C)/9/2025")
    assert numbers.index("WP(C)/1/2024") < numbers.index("WA/1/2024")
    _numbered_first(numbers)


def _numbered_first(numbers: list[str | None]) -> None:
    """Every case with a registration number (those numbered by the scene) before every case without one (the
    scene's blank case and the cases whose number is only text), in both directions."""
    numbered = {f"{k}/{n}/{y}" for k, n, y in NUMBERS if k} | {
        f"WP(C)/{100 + i % 3}/{2023 + i % 2}" for i in range(5)
    }
    positions = [i for i, n in enumerate(numbers) if n in numbered]
    others = [i for i, n in enumerate(numbers) if n not in numbered]
    assert positions and others and max(positions) < min(others), numbers


def test_dates_and_scores_order(api, scene):
    """The chosen key is the order: next hearing earliest first with blanks last, the best score highest first."""
    headers = w.login(api, "edu_off1")
    _, _, items = _walk(api, headers, "/inbox/mine?view=all", sort="next_hearing", dir="asc")
    dates = [i["case"]["next_hearing"] for i in items]
    present = [d for d in dates if d]
    assert dates[: len(present)] == present and present == sorted(present, key=str)
    headers = w.login(api, "edu_admin")
    _, _, items = _walk(api, headers, "/inbox/pool", sort="best_score", dir="desc")
    scores = [i["best_score"] for i in items]
    present = [x for x in scores if x is not None]
    assert scores[: len(present)] == present and present == sorted(present, reverse=True)
    _, _, items = _walk(api, headers, "/inbox/recommended", sort="score", dir="asc")
    scores = [i["score"] for i in items]
    assert scores == sorted(scores)


BAD = [
    ("edu_off1", "/inbox/mine?view=all", "disposed"),
    ("edu_admin", "/inbox/claimed", "score"),
    ("edu_admin", "/inbox/recommended", "cases.ref_no"),
    ("edu_admin", "/inbox/pool", "id; drop table cases"),
    ("edu_admin", "/inbox/transfers", "due"),
    ("edu_off2", "/custody/held", "sent"),
    ("edu_off1", "/custody/sent", "since"),
    ("edu_off1", "/alerts", "case_no"),
    ("edu_admin", "/next-dates/review", "found"),
    ("edu_admin", "/cases", "relevance"),
    ("edu_admin", "/cases/search?q=WP(C) 4321/2025", "relevance"),
    ("edu_admin", "/documents/search?q=vacation", "case_no"),
]


@pytest.mark.parametrize(("user", "path", "sort"), BAD, ids=[f"{p} {k}" for _, p, k in BAD])
def test_bad_sort_400(api, scene, user, path, sort):
    headers = w.login(api, user)
    join = "&" if "?" in path else "?"
    r = api.get(f"{path}{join}sort={sort}", headers=headers)
    assert r.status_code == 400, (path, sort, r.text)
    body = r.json()["detail"]
    assert body["code"] == "bad_sort" and sort not in body["allowed"] and body["allowed"]
    # a direction with no key, and a direction that is neither asc nor desc
    r = api.get(f"{path}{join}dir=asc", headers=headers)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_sort"
    first = body["allowed"][0]
    r = api.get(f"{path}{join}sort={first}&dir=up", headers=headers)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_sort"


def test_relevance_only_with_words(api, scene):
    headers = w.login(api, "edu_admin")
    r = api.get("/cases/search?q=zebra&sort=relevance", headers=headers)
    assert r.status_code == 200 and r.json()["items"]
    r = api.get("/cases?q=zebra&sort=relevance&dir=asc", headers=headers)
    assert r.status_code == 200
    for path in ("/cases?sort=relevance", "/cases/search?q=WP(C) 9/2025&sort=relevance"):
        r = api.get(path, headers=headers)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_sort", path
        assert "relevance" not in r.json()["detail"]["allowed"]


@pytest.mark.parametrize("path", [p for _, p, _ in ENDPOINTS], ids=[p for _, p, _ in ENDPOINTS])
def test_sort_needs_sign_in(api, scene, path):
    """A sorted request without a token gets nothing: 401, never a bad_sort answer or a list."""
    join = "&" if "?" in path else "?"
    r = api.get(f"{path}{join}sort=case_no&dir=asc")
    assert r.status_code == 401, (path, r.status_code)


def test_search_orders_a_hidden_case_by_the_date_it_shows(api, world):
    """Decision 36: on `/cases/search` with `visible_only=false`, a case the caller cannot open whose next hearing is
    a department's own date (`manual`) shows No Date Yet, so it sorts with the blanks, never between the dated rows,
    for the chosen key in both directions and for the default order (equal word ranks, then the next hearing)."""
    with world.Session() as s:
        dated = []
        for d in (11, 13):
            case = nd.claimed(s, world, next_hearing=nd.days(d))
            case.petitioner_summary = "QUOKKA PETITIONER"
            dated.append(case)
        blank = nd.claimed(s, world)
        blank.petitioner_summary = "QUOKKA PETITIONER"
        health = nd.claimed(s, world, key="health_admin")
        health.petitioner_summary = "QUOKKA PETITIONER"
        s.add(
            NextDate(
                ref_no=f"T/NXT/{uuid.uuid4().hex[:10]}",
                case_id=health.id,
                next_date=nd.days(12),
                source=NextDateSource.MANUAL,
                review_status=ReviewStatus.NOT_NEEDED,
            )
        )
        s.flush()
        ids = [c.id for c in (*dated, blank, health)]
        next_hearing.refresh(s, ids)
        refresh_search_vector(s, ids)
        s.commit()
        s.refresh(health)
        assert (health.next_hearing_on, health.next_hearing_basis) == (nd.days(12), NextHearingBasis.MANUAL)
        health_ref = health.ref_no
    headers = w.login(api, "edu_admin")
    path = "/cases/search?q=quokka&visible_only=false"
    for params in ({"sort": "next_hearing", "dir": "asc"}, {"sort": "next_hearing", "dir": "desc"}, {}):
        _, total, items = _walk(api, headers, path, **params)
        assert total == 4, params
        refs = [i["case"]["ref_no"] for i in items]
        hidden = next(i for i in items if i["case"]["ref_no"] == health_ref)
        assert hidden["visible"] is False and hidden["case"]["next_hearing"] is None
        shown = [i["case"]["next_hearing"] is not None for i in items]
        assert shown == [True, True, False, False], (params, refs)
