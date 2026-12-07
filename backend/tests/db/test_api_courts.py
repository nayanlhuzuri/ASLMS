"""`/reference/courts*`, `/admin/courts*` and `/admin/case-types*` end to end (design `manual-case-entry`, round 2,
row 294 `courts-and-forums`, "Tests", API): one test per endpoint for its function (403 without `admin.courts`; Load
Case Types also with `admin.masters_sync`), the shapes and error codes, the court levels on `/reference/labels`."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from aslms.api.main import create_app
from aslms.core.config import Settings
from aslms.domain.courts import Court, CourtLevel, NapixFamily
from aslms.domain.events import AuditLog
from tests.db.workflow_support import login


@pytest.fixture()
def api(world):
    settings = Settings(
        _env_file=None,
        aslms_jwt_secret="test-secret-of-at-least-thirty-two-characters",
        aslms_access_token_minutes=5,
    )
    with TestClient(create_app(settings, world.Session)) as client:
        yield client


def _dc(world) -> str:
    with world.Session() as s:
        c = Court(
            est_code="ASKM01",
            name="Dist Judge and Addl Dist Judges",
            court_level=CourtLevel.DC,
            napix_family=NapixFamily.DC,
            ref_code="ASKM01",
            dc_dist_code=322,
            dc_dist_name="Kamrup Metro",
        )
        s.add(c)
        s.commit()
        return str(c.id)


def _sci(world) -> str:
    with world.Session() as s:
        return str(s.scalar(sa.select(Court.id).where(Court.ref_code == "SCI")))


def test_reference_courts_for_every_signed_in_login(api, world):
    dc = _dc(world)
    assert api.get("/reference/courts").status_code == 401
    officer = login(api, "edu_off1")
    r = api.get("/reference/courts", headers=officer)
    assert r.status_code == 200
    items = r.json()["items"]
    assert {"SCI", "ASKM01", "GHC"} <= {i["ref_code"] for i in items}
    one = next(i for i in items if i["ref_code"] == "ASKM01")
    assert one == {
        "id": dc,
        "name": "Dist Judge and Addl Dist Judges",
        "short_name": None,
        "level": "dc",
        "family": "dc",
        "est_code": "ASKM01",
        "ref_code": "ASKM01",
        "district": "Kamrup Metro",
        "complex": None,
        "place": None,
    }
    assert [
        i["ref_code"] for i in api.get("/reference/courts?level=sc", headers=officer).json()["items"]
    ] == ["SCI"]
    r = api.get("/reference/courts?family=bad", headers=officer)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_filter"
    types = api.get(f"/reference/courts/{dc}/case-types", headers=officer).json()
    assert types == {"items": [], "loaded": False}
    assert api.get(f"/reference/courts/{_sci(world)}/case-types", headers=officer).json()["loaded"] is True
    r = api.get("/reference/courts/00000000-0000-7000-8000-000000000000/case-types", headers=officer)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_found"
    labels = api.get("/reference/labels", headers=officer).json()["court_levels"]
    assert [lv["code"] for lv in labels] == ["hc", "dc", "sc", "tribunal", "other"]


def test_admin_courts_need_the_function(api, world):
    sci = _sci(world)
    for key in ("edu_admin", "oversight", "central_op"):
        h = login(api, key)
        assert api.get("/admin/courts", headers=h).status_code == 403, key
        assert (
            api.post(
                "/admin/courts", headers=h, json={"name": "X", "level": "other", "ref_code": "XX"}
            ).status_code
            == 403
        )
        assert api.patch(f"/admin/courts/{sci}", headers=h, json={"short_name": "SC"}).status_code == 403
        assert api.post(f"/admin/courts/{sci}/deactivate", headers=h, json={"reason": "x"}).status_code == 403
        assert api.post(f"/admin/courts/{sci}/reactivate", headers=h, json={"reason": "x"}).status_code == 403
        assert api.get(f"/admin/courts/{sci}/case-types", headers=h).status_code == 403
        assert (
            api.post(f"/admin/courts/{sci}/case-types", headers=h, json={"short_name": "SLP"}).status_code
            == 403
        )


def test_admin_forum_lifecycle(api, world):
    root = login(api, "root")
    r = api.post(
        "/admin/courts",
        headers=root,
        json={
            "name": "Central Administrative Tribunal",
            "level": "tribunal",
            "ref_code": "CAT",
            "place": "Guwahati",
        },
    )
    assert r.status_code == 201
    cat = r.json()
    assert (
        cat["ref_code"] == "CAT" and cat["editable"] is True and cat["family"] is None and cat["cases"] == 0
    )
    r = api.post("/admin/courts", headers=root, json={"name": "X", "level": "dc", "ref_code": "XDC"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "bad_level"
    r = api.post("/admin/courts", headers=root, json={"name": "Y", "level": "other", "ref_code": "CAT"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "code_taken"
    r = api.patch(f"/admin/courts/{cat['id']}", headers=root, json={"short_name": "CAT Guwahati"})
    assert r.status_code == 200 and r.json()["short_name"] == "CAT Guwahati"
    dc = _dc(world)
    r = api.patch(f"/admin/courts/{dc}", headers=root, json={"name": "X"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_forum"
    page = api.get("/admin/courts?family=none&limit=10", headers=root).json()
    assert page["total"] == 2 and {i["ref_code"] for i in page["items"]} == {"SCI", "CAT"}
    r = api.post(f"/admin/courts/{cat['id']}/deactivate", headers=root, json={"reason": "merged"})
    assert r.status_code == 200 and r.json()["is_active"] is False
    r = api.post(f"/admin/courts/{cat['id']}/reactivate", headers=root, json={"reason": "back"})
    assert r.status_code == 200 and r.json()["is_active"] is True
    # forum case types
    r = api.post(
        f"/admin/courts/{cat['id']}/case-types",
        headers=root,
        json={"short_name": "OA", "full_name": "Original Application"},
    )
    assert r.status_code == 201
    oa = r.json()
    assert (
        oa["source"] == "admin"
        and oa["type_name"] == "OA : Original Application"
        and oa["case_type_code"] is None
    )
    r = api.post(f"/admin/courts/{cat['id']}/case-types", headers=root, json={"short_name": "oa"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "name_taken"
    r = api.patch(
        f"/admin/case-types/{oa['id']}", headers=root, json={"full_name": "Original Application (CAT)"}
    )
    assert r.status_code == 200 and r.json()["full_name"] == "Original Application (CAT)"
    r = api.post(f"/admin/case-types/{oa['id']}/deactivate", headers=root)
    assert r.status_code == 200 and r.json()["is_active"] is False
    r = api.post(f"/admin/case-types/{oa['id']}/reactivate", headers=root, json={"reason": "in use"})
    assert r.status_code == 200 and r.json()["is_active"] is True
    listed = api.get(f"/admin/courts/{cat['id']}/case-types", headers=root).json()
    assert [t["short_name"] for t in listed["items"]] == ["OA"]
    h = login(api, "edu_admin")
    for path in (f"/admin/case-types/{oa['id']}/deactivate", f"/admin/case-types/{oa['id']}/reactivate"):
        assert api.post(path, headers=h).status_code == 403
    assert api.patch(f"/admin/case-types/{oa['id']}", headers=h, json={"short_name": "X"}).status_code == 403
    with world.Session() as s:
        actions = s.scalars(
            sa.select(AuditLog.action).where(
                AuditLog.action.like("court%") | AuditLog.action.like("case_type.%")
            )
        ).all()
    assert sorted(actions) == sorted(
        [
            "court.created",
            "court.updated",
            "court.deactivated",
            "court.reactivated",
            "case_type.created",
            "case_type.updated",
            "case_type.deactivated",
            "case_type.reactivated",
        ]
    )


def test_load_case_types_only_enqueues(api, world):
    dc = _dc(world)
    for key in ("edu_admin", "oversight"):
        assert api.post(f"/admin/courts/{dc}/load-case-types", headers=login(api, key)).status_code == 403
    operator = login(api, "central_op")  # admin.masters_sync
    r = api.post(f"/admin/courts/{dc}/load-case-types", headers=operator)
    assert r.status_code == 200 and r.json() == {"queued": True, "ref": "dc_case_types:ASKM01"}
    root = login(api, "root")
    r = api.post(f"/admin/courts/{_sci(world)}/load-case-types", headers=root)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_napix"
