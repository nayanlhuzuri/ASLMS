"""The API of bulk entry from a sheet (design `manual-case-entry`, round 6, "API"): the function `cases.enter_bulk`
on every route, an import read only within its department, the template, the multipart check with its refusals
(413, 400 `bad_file`, 422 `infected`), Check the Court Records with the court switch off, and Apply with the
fingerprint (409 `fingerprint_changed` naming the new one)."""

from __future__ import annotations

import io

import openpyxl
import pytest
import sqlalchemy as sa

from aslms.domain.courts import CaseType, CaseTypeSource, Court, CourtLevel
from aslms.domain.entries import CaseEntry
from aslms.services.case_import import read_sheet
from tests.db import docs_support as ds
from tests.db.test_case_import import sheet

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


@pytest.fixture()
def forum(world):
    with world.Session() as s:
        court = Court(name="Assam Administrative Tribunal", court_level=CourtLevel.TRIBUNAL, ref_code="AATG")
        s.add(court)
        s.flush()
        s.add(
            CaseType(
                court_id=court.id,
                type_name="Original Application",
                short_name="OA",
                source=CaseTypeSource.ADMIN,
            )
        )
        s.commit()
        return court.id


def _upload(api, headers, data, name="register.xlsx"):
    return api.post("/case-entries/imports", files={"file": (name, data, XLSX)}, headers=headers)


def test_function_and_visibility(api, world, forum):
    admin, officer, health = (
        ds.login(api, "edu_admin"),
        ds.login(api, "edu_off1"),
        ds.login(api, "health_admin"),
    )
    data = sheet([["AATG", "OA", 1, 2026] + [""] * 7])
    for method, path in (
        ("get", "/case-entries/imports"),
        ("get", "/case-entries/imports/template"),
    ):
        assert getattr(api, method)(path, headers=officer).status_code == 403
    assert _upload(api, officer, data).status_code == 403
    r = _upload(api, admin, data)
    assert r.status_code == 201, r.text
    body = r.json()
    iid = body["id"]
    assert (
        body["status"] == "checked" and body["counts"]["not_covered"] == 1 and len(body["fingerprint"]) == 12
    )
    assert body["department"]["code"] == "EDU"
    # another department's administrator: no such import
    for path in (f"/case-entries/imports/{iid}",):
        assert api.get(path, headers=health).status_code == 404
    assert api.post(f"/case-entries/imports/{iid}/lookups", headers=health).status_code == 404
    assert (
        api.post(
            f"/case-entries/imports/{iid}/apply",
            json={"expect": "0" * 12, "confirm": "all_exact"},
            headers=health,
        ).status_code
        == 404
    )
    assert api.get("/case-entries/imports", headers=health).json() == {"items": [], "total": 0}
    assert api.get("/case-entries/imports", headers=admin).json()["total"] == 1
    root = ds.login(api, "root")
    assert api.get(f"/case-entries/imports/{iid}", headers=root).status_code == 200
    assert api.get("/case-entries/imports/not-an-id", headers=admin).status_code == 422


def test_template_is_readable_and_holds_no_case(api, world, forum):
    admin = ds.login(api, "edu_admin")
    r = api.get("/case-entries/imports/template", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"] == XLSX
    book = openpyxl.load_workbook(io.BytesIO(r.content))
    assert book.sheetnames == ["Cases", "How to Fill", "Courts"]
    assert book["Cases"].max_row == 1  # the header only
    courts = [row[1] for row in book["Courts"].iter_rows(min_row=2, values_only=True)]
    assert "AATG" in courts and "GAHC01" in courts
    ws = book["Cases"]
    ws.append(["AATG", "OA", 5, 2026])
    out = io.BytesIO()
    book.save(out)
    assert len(read_sheet(out.getvalue(), max_bytes=5_000_000, max_rows=500).rows) == 1


def test_check_refusals(api, world, forum):
    admin = ds.login(api, "edu_admin")
    r = _upload(api, admin, b"%PDF-1.7 not a sheet", "x.pdf")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_file"
    r = _upload(api, admin, sheet([["AATG", "OA", 1, 2026] + [""] * 7]) + b"__ASLMS_INFECTED__")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "infected"
    with world.Session() as s:
        assert s.scalar(sa.text("SELECT count(*) FROM audit_log WHERE action = 'case_import.refused'")) == 1
        assert s.scalar(sa.text("SELECT count(*) FROM case_entry_imports")) == 0
    big = b"PK\x03\x04" + b"0" * (api.settings.case_import_max_bytes + 10)
    r = _upload(api, admin, big)
    assert r.status_code == 413 and r.json()["detail"]["code"] == "too_large"


def test_lookups_and_apply_through_the_api(api, world, forum):
    admin = ds.login(api, "edu_admin")
    iid = _upload(api, admin, sheet([["AATG", "OA", n, 2026] + [""] * 7 for n in (1, 2)])).json()["id"]
    r = api.post(f"/case-entries/imports/{iid}/lookups", headers=admin)
    assert r.status_code == 200 and r.json()["queued"] == 0  # a forum needs no court lookup
    assert (
        api.post(f"/case-entries/imports/{iid}/lookups", headers=admin).json()["detail"]["code"]
        == "not_checked"
    )
    detail = api.get(f"/case-entries/imports/{iid}", params={"state": ["not_covered"]}, headers=admin).json()
    assert detail["total"] == 2 and detail["rows"][0]["typed"]["court"] == "Assam Administrative Tribunal"
    assert (
        api.get(f"/case-entries/imports/{iid}", params={"state": ["nope"]}, headers=admin).status_code == 400
    )
    r = api.post(
        f"/case-entries/imports/{iid}/apply", json={"expect": "0" * 12, "confirm": "all_exact"}, headers=admin
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "fingerprint_changed"
    assert r.json()["detail"]["fingerprint"] == detail["fingerprint"]
    r = api.post(
        f"/case-entries/imports/{iid}/apply",
        json={"expect": detail["fingerprint"], "confirm": "all_exact"},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"import_id": iid, "status": "applied", "counts": {"entered_by_hand": 2}}
    with world.Session() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(CaseEntry)) == 2
    applied = api.get(f"/case-entries/imports/{iid}", headers=admin).json()
    assert {r["state"] for r in applied["rows"]} == {"applied"}
    assert all(r["case"]["ref_no"].startswith("ASLMS/AATG/CASE/") for r in applied["rows"])
