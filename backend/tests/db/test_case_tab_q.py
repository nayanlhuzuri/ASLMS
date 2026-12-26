"""The case page's search and order (design list-search, round 4, decisions 25, 26, 30, 31 and 36): each paged tab's
`q` over the columns it shows and its dates, applied after the visibility rules (a hidden note, document or remark
never matches and is never counted), the timeline's payload never searched, `total_all` the visible count without
`q`, a `q` on a case the caller cannot open the same 404, and every order paging with no row repeated or skipped."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
import sqlalchemy as sa

from aslms.domain.cases import Case, CaseHearing, HearingSource
from aslms.domain.causelists import (
    Causelist,
    CauselistEntry,
    EntrySource,
    FetchStatus,
    ListSource,
    ListType,
    ParseStatus,
    ResolutionStatus,
)
from aslms.domain.courts import Court
from aslms.domain.events import Event
from aslms.domain.reference import EventType, RefEventType
from aslms.services import case_detail, custody, notes
from aslms.services import documents as docs_svc
from aslms.services.list_search import ListSearchError
from aslms.services.list_sort import ListSortError
from tests import samplefiles as sf
from tests.db import docs_support as ds
from tests.db import workflow_support as w

REMARK = "zulu hidden remark"
PAYLOAD_WORD = "papayasecret"


@pytest.fixture()
def api(world, tmp_path):
    w.widen(world)
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


@pytest.fixture()
def scene(api, world):
    """An EDU case allotted to off1 and sent to the EDU standing counsel with a remark; hearings, listings and orders
    from the court; notes of the three visibilities; uploads of two visibilities; a court event whose payload holds a
    word the screen never shows."""
    with world.Session() as s:
        case = w.claimed_case(s, world)
        w.send(s, world, "edu_off1", case, "edu_counsel", pending_action_="opinion", remark=REMARK)
        court = s.scalar(sa.select(Court).where(Court.est_code == "GAHC01"))
        purposes = [
            "ADMISSION",
            "FOR ORDERS",
            "HEARING",
            "MOTION",
            "AFTER NOTICE",
            "FINAL HEARING",
            "MENTION",
        ]
        for i, purpose in enumerate(purposes):
            s.add(
                CaseHearing(
                    case_id=case.id,
                    business_date=date(2025, 1, 10) + timedelta(days=7 * i),
                    hearing_date=date(2025, 1, 17) + timedelta(days=7 * i),
                    purpose=purpose,
                    bench_text="HON'BLE MR. JUSTICE KALYAN" if i == 2 else "HON'BLE MR. JUSTICE OTHER",
                    judge_designation="Chief Justice" if i == 3 else None,
                    causelist_type="Supplementary" if i == 4 else "Daily",
                    business_text="Heard learned counsel, quebec words" if i == 5 else None,
                    short_order_text="List after romeo weeks" if i == 6 else None,
                    source=HearingSource.DOSSIER,
                )
            )
        for i in range(7):
            cl = Causelist(
                court_id=court.id,
                list_date=date(2025, 2, 3) + timedelta(days=i),
                bench_id=900 + i,
                napix_causelist_id=7000 + i,
                list_type=ListType.SUPPLEMENTARY if i == 1 else ListType.DAILY,
                list_type_text="SUPPLEMENTARY" if i == 1 else "DAILY",
                bench_label="DIVISION BENCH SIERRA" if i == 2 else f"BENCH {i}",
                source=ListSource.NAPIX,
                fetch_status=FetchStatus.NOT_AVAILABLE,
                parse_status=ParseStatus.PENDING,
            )
            s.add(cl)
            s.flush()
            s.add(
                CauselistEntry(
                    causelist_id=cl.id,
                    sr_no=10 + i,
                    printed_sr_no=f"{10 + i}",
                    court_no="C-44" if i == 3 else f"{i + 1}",
                    section="FOR ADMISSION TANGO" if i == 4 else None,
                    remarks="uniform remark" if i == 5 else None,
                    cnr=case.cnr,
                    case_id=case.id,
                    case_no_text=case.case_no_text,
                    source=EntrySource.PDF_PARSE,
                    resolution_status=ResolutionStatus.RESOLVED,
                )
            )
        for i, no in enumerate(["1", "2", "3", "4", "10", "11", "12"]):
            o = ds.pending_order(s, case, order_no=no, order_date=date(2025, 3, 1) + timedelta(days=i))
            if i == 2:
                o.order_judge_name = "HON'BLE VICTOR"
            if i == 3:
                o.order_details = "JUDGEMENT"
        for vis in ("case_scope", "counsel_shared", "private_to_office"):
            w.note(s, world, "edu_admin", case, body=f"kilo {vis} note", visibility_=vis)
        for i in range(3):
            w.note(s, world, "edu_admin", case, body=f"plain note {i}")
        s.add(
            Event(
                case_id=case.id,
                type=EventType.CASE_UPDATED,
                payload={"changed": [PAYLOAD_WORD]},
                dedupe_key=f"test-tab-q-{case.id}",
            )
        )
        s.commit()
        case_id = case.id
    h = ds.login(api, "edu_admin")
    for i, (desc, vis) in enumerate(
        [
            ("Writ petition whiskey", "case_scope"),
            ("Legal opinion xray secret", "private_to_office"),
            ("Affidavit in reply", "case_scope"),
            ("Counter affidavit", "case_scope"),
            ("Rejoinder", "case_scope"),
        ]
    ):
        r = ds.upload(
            api,
            h,
            case_id,
            sf.text_pdf([f"Document {i} of the tab search test, {desc}."]),
            name=f"file{i}.pdf",
            description=desc,
            visibility=vis,
            doc_date=f"2025-04-0{i + 1}",
            doc_type="legal_opinion" if vis == "private_to_office" else "petition",
        )
        assert r.status_code == 201, r.text
    return case_id


def _get(api, key, path, **params):
    return api.get(path, headers=w.login(api, key), params=params)


def _total(api, key, path, **params) -> dict:
    r = _get(api, key, path, **params)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------------------------------------ each column


@pytest.mark.parametrize(
    ("q", "purpose"),
    [
        ("motion", "MOTION"),
        ("kalyan", "HEARING"),
        ("chief justice", "MOTION"),
        ("supplementary", "AFTER NOTICE"),
        ("quebec", "FINAL HEARING"),
        ("romeo", "MENTION"),
        ("24 Jan 2025", "HEARING"),  # business date of the third
        ("2025-01-24", "FOR ORDERS"),  # hearing (next) date of the second
    ],
)
def test_hearings_q_matches_each_column(api, scene, q, purpose):
    out = _total(api, "edu_admin", f"/cases/{scene}/hearings", q=q)
    assert purpose in {h["purpose"] for h in out["items"]}
    assert out["total"] == len(out["items"]) and out["total_all"] == 7


@pytest.mark.parametrize(
    ("q", "list_date"),
    [
        ("sierra", "2025-02-05"),
        ("supplementary", "2025-02-04"),
        ("C-44", "2025-02-06"),
        ("tango", "2025-02-07"),
        ("uniform", "2025-02-08"),
        ("16", "2025-02-09"),
        ("09-02-2025", "2025-02-09"),
    ],
)
def test_listings_q_matches_each_column(api, scene, q, list_date):
    out = _total(api, "edu_admin", f"/cases/{scene}/listings", q=q)
    assert [x["list_date"] for x in out["items"]] == [list_date]
    assert out["total_all"] == 7


@pytest.mark.parametrize(
    ("q", "order_no"),
    [("victor", "3"), ("judgement", "4"), ("10", "10"), ("interim", None), ("5 Mar 2025", "10")],
)
def test_orders_q_matches_each_column(api, scene, q, order_no):
    out = _total(api, "edu_admin", f"/cases/{scene}/orders", q=q)
    nos = {o["order_no"] for o in out["items"]}
    if order_no is None:
        assert len(nos) == 7  # the kind every order has
    else:
        assert order_no in nos and out["total"] < 7
    assert out["total_all"] == 7


def test_documents_q_matches_each_column(api, world, scene):
    def found(q):
        return {d["description"] for d in _total(api, "edu_admin", f"/cases/{scene}/documents", q=q)["items"]}

    assert found("whiskey") == {"Writ petition whiskey"}
    assert found("file2.pdf") == {"Affidavit in reply"}
    assert "Writ petition whiskey" in found("petition")  # the type's label
    assert found("2025-04-04") == {"Counter affidavit"}
    with world.Session() as s:
        ref = s.scalar(
            sa.select(docs_svc.Document.ref_no).where(docs_svc.Document.description == "Rejoinder")
        )
    assert found(ref) == {"Rejoinder"}
    out = _total(api, "edu_admin", f"/cases/{scene}/documents", q="affidavit")
    assert out["total"] == 2 and out["total_all"] == 5


def test_notes_q_matches_each_column(api, scene):
    def found(q, key="edu_admin"):
        return [n["body"] for n in _total(api, key, f"/cases/{scene}/notes", q=q)["items"]]

    assert found("kilo case_scope") == ["kilo case_scope note"]
    assert set(found("general")) >= {"plain note 0"}  # the kind's label
    assert len(found("Edu Admin")) == 6  # the author's name
    out = _total(api, "edu_admin", f"/cases/{scene}/notes")
    first_ref = out["items"][0]["ref_no"]
    assert found(first_ref) == [out["items"][0]["body"]]


def test_custody_q_matches_each_column(api, scene):
    def found(q, key="edu_admin"):
        return _total(api, key, f"/cases/{scene}/custody", q=q)

    counsel = found("Edu Counsel")
    assert [leg["holder_user"]["full_name"] for leg in counsel["legs"]] == ["Edu Counsel"]
    assert (
        counsel["total_all"]
        == found("Edu")["total_all"]
        == _total(api, "edu_admin", f"/cases/{scene}/custody")["total"]
    )
    assert found("opinion")["total"] == 1  # the pending action's label
    assert found("EDU-SC")["total"] == 1  # the holder office's code
    assert found("zulu")["total"] == 1  # the remark, shown to a working basis


def test_timeline_q_matches_label_and_date(api, world, scene):
    with world.Session() as s:
        ref = s.get(RefEventType, EventType.CASE_UPDATED.value)
        label = ref.timeline_label or ref.label
    out = _total(api, "edu_admin", f"/cases/{scene}/timeline", q=label)
    assert out["total"] >= 1 and all(e["label"] == label for e in out["items"])
    assert out["total_all"] >= out["total"]


# ------------------------------------------------------------------------------------------------ visibility


def test_hidden_note_never_matches(api, scene):
    out = _total(api, "oversight", f"/cases/{scene}/notes", q="kilo")
    assert {n["body"] for n in out["items"]} == {"kilo case_scope note", "kilo counsel_shared note"}
    assert out["total"] == 2
    every = _total(api, "oversight", f"/cases/{scene}/notes")
    assert out["total_all"] == every["total"] == 5  # the private note is not counted either
    assert _total(api, "oversight", f"/cases/{scene}/notes", q="private_to_office")["total"] == 0
    # the reader who may read it finds it
    assert _total(api, "edu_admin", f"/cases/{scene}/notes", q="private_to_office")["total"] == 1


def test_hidden_document_never_matches(api, scene):
    out = _total(api, "oversight", f"/cases/{scene}/documents", q="xray")
    assert out["items"] == [] and out["total"] == 0
    assert out["total_all"] == _total(api, "oversight", f"/cases/{scene}/documents")["total"] == 4
    assert _total(api, "edu_admin", f"/cases/{scene}/documents", q="xray")["total"] == 1


def test_hidden_remark_never_matches(api, scene):
    out = _total(api, "oversight", f"/cases/{scene}/custody", q="zulu")
    assert out["remarks_shown"] is False
    assert out["legs"] == [] and out["total"] == 0
    assert out["total_all"] == _total(api, "oversight", f"/cases/{scene}/custody")["total"] >= 2
    # the remark's other words do not match either, while the leg's own columns still do
    assert _total(api, "oversight", f"/cases/{scene}/custody", q="hidden remark")["total"] == 0
    assert _total(api, "oversight", f"/cases/{scene}/custody", q="Edu Counsel")["total"] == 1


def test_timeline_payload_not_searched(api, scene):
    out = _total(api, "edu_admin", f"/cases/{scene}/timeline", q=PAYLOAD_WORD)
    assert out["items"] == [] and out["total"] == 0
    assert out["total_all"] >= 1


TABS = ("hearings", "listings", "orders", "documents", "notes", "custody", "timeline")


@pytest.mark.parametrize("tab", TABS)
def test_q_on_invisible_case_is_404(api, scene, tab):
    for params in ({}, {"q": "kilo"}, {"q": "x"}):
        r = _get(api, "health_off", f"/cases/{scene}/{tab}", **params)
        assert r.status_code == 404, (tab, params, r.text)


@pytest.mark.parametrize("tab", TABS)
def test_bad_q_is_400(api, scene, tab):
    r = _get(api, "edu_admin", f"/cases/{scene}/{tab}", q="x")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_q", r.text
    r = _get(api, "edu_admin", f"/cases/{scene}/{tab}", q="y" * 101)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_q"


@pytest.mark.parametrize(
    ("tab", "params"),
    [
        ("hearings", {"dir": "up"}),
        ("listings", {"dir": "sideways"}),
        ("notes", {"dir": "newest"}),
        ("orders", {"sort": "order_details"}),
        ("orders", {"dir": "asc"}),
        ("documents", {"sort": "storage_key"}),
        ("documents", {"sort": "id; drop table documents"}),
    ],
)
def test_bad_sort_is_400(api, scene, tab, params):
    r = _get(api, "edu_admin", f"/cases/{scene}/{tab}", **params)
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "bad_sort" and r.json()["detail"]["allowed"]


@pytest.mark.parametrize("tab", ("hearings", "listings", "orders", "documents", "notes", "timeline"))
def test_total_all_is_the_visible_total(api, scene, tab):
    for key in ("edu_admin", "oversight", "edu_counsel"):
        r = _get(api, key, f"/cases/{scene}/{tab}")
        if r.status_code == 403:  # documents need `documents.view`
            continue
        plain = r.json()
        assert plain["total_all"] is None
        searched = _total(api, key, f"/cases/{scene}/{tab}", q="zz no such word zz")
        assert searched["total"] == 0 and searched["total_all"] == plain["total"], (tab, key)


def test_custody_total_all_is_the_visible_total(api, scene):
    plain = _total(api, "oversight", f"/cases/{scene}/custody")
    assert plain["total_all"] is None
    assert (
        _total(api, "oversight", f"/cases/{scene}/custody", q="nothing here")["total_all"] == plain["total"]
    )


def test_service_q_checked_after_visibility(world, scene):
    """The service raises the same 404 error for a case the caller cannot open, whatever the `q`; for one they can,
    a bad `q` or order is refused."""
    from aslms.services.visibility import NotVisibleCase

    with world.Session() as s:
        case = s.get(Case, scene)
        _, outsider = world.actor(s, "health_off")
        _, admin = world.actor(s, "edu_admin")
        for fn in (
            case_detail.hearings,
            case_detail.listings,
            case_detail.orders,
            case_detail.timeline,
            docs_svc.list_for_case,
            notes.list_for_case,
        ):
            with pytest.raises(NotVisibleCase):
                fn(s, outsider, case, q="x")
            with pytest.raises(ListSearchError):
                fn(s, admin, case, q="x")
        with pytest.raises(NotVisibleCase):
            custody.history(s, outsider, case, q="x")
        with pytest.raises(ListSortError):
            notes.list_for_case(s, admin, case, dir="sideways")


# ------------------------------------------------------------------------------------------------ order and paging


def _walk(api, key, path, rows_key, ident, **params) -> list:
    out, offset = [], 0
    while True:
        page = _total(api, key, path, limit=3, offset=offset, **params)
        rows = page[rows_key]
        out.extend(ident(r) for r in rows)
        offset += 3
        if offset >= page["total"]:
            return out


SORTS = [
    ("hearings", "items", lambda r: (r["business_date"], r["purpose"]), {}),
    ("hearings", "items", lambda r: (r["business_date"], r["purpose"]), {"dir": "asc"}),
    ("hearings", "items", lambda r: (r["business_date"], r["purpose"]), {"dir": "desc"}),
    ("listings", "items", lambda r: (r["list_date"], r["sr_no"]), {"dir": "asc"}),
    ("listings", "items", lambda r: (r["list_date"], r["sr_no"]), {"dir": "desc"}),
    ("orders", "items", lambda r: r["id"], {}),
    ("orders", "items", lambda r: r["id"], {"sort": "date", "dir": "asc"}),
    ("orders", "items", lambda r: r["id"], {"sort": "date", "dir": "desc"}),
    ("orders", "items", lambda r: r["id"], {"sort": "order_no", "dir": "asc"}),
    ("orders", "items", lambda r: r["id"], {"sort": "order_no", "dir": "desc"}),
    ("documents", "items", lambda r: r["id"], {}),
    ("documents", "items", lambda r: r["id"], {"sort": "name", "dir": "asc"}),
    ("documents", "items", lambda r: r["id"], {"sort": "name", "dir": "desc"}),
    ("documents", "items", lambda r: r["id"], {"sort": "type", "dir": "asc"}),
    ("documents", "items", lambda r: r["id"], {"sort": "uploaded", "dir": "desc"}),
    ("documents", "items", lambda r: r["id"], {"sort": "date", "dir": "asc"}),
    ("notes", "items", lambda r: r["seq_no"], {"dir": "asc"}),
    ("notes", "items", lambda r: r["seq_no"], {"dir": "desc"}),
]


@pytest.mark.parametrize(("tab", "rows_key", "ident", "params"), SORTS)
def test_case_tab_sorts_page_stably(api, scene, tab, rows_key, ident, params):
    path = f"/cases/{scene}/{tab}"
    walked = _walk(api, "edu_admin", path, rows_key, ident, **params)
    whole = [ident(r) for r in _total(api, "edu_admin", path, limit=200, **params)[rows_key]]
    assert walked == whole
    assert len(set(walked)) == len(walked)
    default = {ident(r) for r in _total(api, "edu_admin", path, limit=200)[rows_key]}
    assert set(walked) == default


def test_case_tab_orders_follow_the_direction(api, scene):
    base = f"/cases/{scene}"
    newest = [h["business_date"] for h in _total(api, "edu_admin", f"{base}/hearings")["items"]]
    assert newest == sorted(newest, reverse=True)
    assert [
        h["business_date"] for h in _total(api, "edu_admin", f"{base}/hearings", dir="asc")["items"]
    ] == sorted(newest)
    listed = [x["list_date"] for x in _total(api, "edu_admin", f"{base}/listings", dir="asc")["items"]]
    assert listed == sorted(listed)
    by_no = [
        o["order_no"] for o in _total(api, "edu_admin", f"{base}/orders", sort="order_no", dir="asc")["items"]
    ]
    assert by_no == ["1", "2", "3", "4", "10", "11", "12"]  # a number, not text
    by_date = [
        o["order_date"] for o in _total(api, "edu_admin", f"{base}/orders", sort="date", dir="asc")["items"]
    ]
    assert by_date == sorted(by_date)
    names = [
        d["description"]
        for d in _total(api, "edu_admin", f"{base}/documents", sort="name", dir="asc")["items"]
    ]
    assert names == sorted(names, key=str.lower)
    seqs = [n["seq_no"] for n in _total(api, "edu_admin", f"{base}/notes", dir="desc")["items"]]
    assert seqs == sorted(seqs, reverse=True)


def test_custody_order_still_accepted(api, scene):
    asc = [leg["seq_no"] for leg in _total(api, "edu_admin", f"/cases/{scene}/custody", order="asc")["legs"]]
    desc = [
        leg["seq_no"] for leg in _total(api, "edu_admin", f"/cases/{scene}/custody", order="desc")["legs"]
    ]
    assert asc == sorted(asc) and desc == list(reversed(asc))
    searched = _total(api, "edu_admin", f"/cases/{scene}/custody", order="desc", q="Edu")
    assert [leg["seq_no"] for leg in searched["legs"]] == sorted(
        (leg["seq_no"] for leg in searched["legs"]), reverse=True
    )
    r = _get(api, "edu_admin", f"/cases/{scene}/custody", order="sideways")
    assert r.status_code in (400, 422)
