"""The precedent notes API (design `precedent-notes`, "API"): `assistant.use` on every route, 202 with the queue
position, the note read while queued and once written, own notes only (404 to another officer and to the Super
Administrator), Write Again, the passage of a citation, the court-record view by `precedent_version` (400
`bad_anchor` with `message`), the status block, 503 `precedent_off`, and the runner started in the lifespan only when
notes are on."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from aslms.api.main import create_app
from aslms.core.config import Settings
from aslms.domain.documents import DocumentText, OrderKind
from aslms.domain.events import AuditLog
from aslms.services import precedent_runner as runner_mod
from aslms.services import research_embed as remb
from aslms.services.assistant_ollama import OllamaConnector
from aslms.services.scanner import FakeScanner
from aslms.services.storage import LocalStore
from tests.db import docs_support as ds
from tests.db import research_support as rs
from tests.db import workflow_support as w

ISSUE = "release of retiral benefits withheld for want of vigilance clearance"
ENTRY = {
    "relevant": True,
    "holding": "The respondents are directed to release the retiral benefits of the petitioner [S1].",
    "reasoning": "",
    "directions": "",
}


def _app(world, tmp_path, **over) -> TestClient:
    settings = Settings(
        _env_file=None,
        aslms_jwt_secret=ds.JWT,
        aslms_access_token_minutes=5,
        storage_dir=str(tmp_path / "store"),
        redis_url=None,
        assistant_mode="ollama",
        assistant_ollama_url="http://127.0.0.1:9",
        research_index_enabled=True,
        research_embed_model=rs.settings().research_embed_model,
        **{"precedent_notes_enabled": True, **over},
    )
    app = create_app(settings, world.Session)
    app.state.scanner = FakeScanner()
    app.state.precedent_runner_off = True  # the tests run the runner themselves
    fake = rs.fake()
    fake.default = json.dumps(ENTRY)
    app.state.assistant_connector = OllamaConnector(world.Session, settings, client=fake.client())
    client = TestClient(app)
    client.__enter__()
    client.store = LocalStore(tmp_path / "store")
    client.fake = fake
    return client


@pytest.fixture()
def api(world, tmp_path):
    client = _app(world, tmp_path)
    yield client
    client.__exit__(None, None, None)


@pytest.fixture()
def indexed(world):
    fake = rs.fake()
    with world.Session() as s:
        a = w.claimed_case(s, world, officer="edu_off1", case_no="WP(C)/511/2025")
        order = rs.court_order(s, a, body=rs.PENSION_BODY, heading="JUDGMENT", kind=OrderKind.JUDGMENT,
                               day=date(2025, 3, 12))  # fmt: skip
        s.commit()
        oid = order.id
        rs.read_orders(s)
        s.execute(
            sa.update(DocumentText).values(
                search_vector=sa.func.to_tsvector("english", DocumentText.full_text)
            )
        )
        s.commit()
    remb.backfill(world.Session, fake.client(), rs.settings(), pause_ms=0, sleep=lambda _x: None)
    return {"order": oid}


def _write(world, api):
    conn = api.app.state.assistant_connector
    assert asyncio.run(runner_mod.Runner(world.Session, conn, conn.settings).run_once())


def test_routes_need_assistant_use(world, api):
    hdr = ds.login(api, "edu_auditor")  # the Auditor holds no assistant.use
    assert api.post("/assistant/precedent-notes", json={"issue": ISSUE}, headers=hdr).status_code == 403
    assert api.get("/assistant/precedent-notes", headers=hdr).status_code == 403


def test_request_read_write_again_and_passage(world, api, indexed):
    hdr = ds.login(api, "edu_off1")
    r = api.post("/assistant/precedent-notes", json={"issue": ISSUE, "cases": 5}, headers=hdr)
    assert r.status_code == 202, r.text
    got = r.json()
    note_id = got["note"]["id"]
    assert got["version"] == {"version": 1, "state": "queued", "position": 1}
    assert got["note"]["filters"] == {"forms": ["judgment", "final"]}
    again = api.post("/assistant/precedent-notes", json={"issue": ISSUE}, headers=hdr)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "precedent_in_progress"
    view = api.get(f"/assistant/precedent-notes/{note_id}", headers=hdr).json()
    assert view["version"]["state"] == "queued" and view["version"]["position"] == 1 and view["groups"] == []
    st = api.get("/assistant/status", headers=hdr).json()["precedent"]
    assert st["state"] == "ready" and st["queue"] == 1 and st["mine"]["in_progress"] is True
    _write(world, api)
    view = api.get(f"/assistant/precedent-notes/{note_id}", headers=hdr).json()
    assert view["version"]["state"] == "written" and view["label"].startswith("AI Precedent Note")
    entry = view["groups"][0]["outcomes"][0]["entries"][0]
    assert entry["holding"].endswith("[1].") and entry["case"]["ref_no"]  # the officer may open the case
    assert view["copy_text"].startswith(view["label"])
    k = view["citations"][0]["k"]
    p = api.get(f"/assistant/precedent-notes/{note_id}/versions/1/citations/{k}/passage", headers=hdr)
    assert p.status_code == 200 and p.json()["highlights"]
    assert (
        api.get(
            f"/assistant/precedent-notes/{note_id}/versions/1/citations/99/passage", headers=hdr
        ).status_code
        == 404
    )
    items = api.get("/assistant/precedent-notes", headers=hdr).json()["items"]
    assert [i["id"] for i in items] == [note_id] and items[0]["state"] == "written"
    r2 = api.post(f"/assistant/precedent-notes/{note_id}/versions", headers=hdr)
    assert r2.status_code == 202 and r2.json()["version"]["version"] == 2
    with world.Session() as s:
        rows = s.scalars(sa.select(AuditLog).where(AuditLog.action == "precedent_note.requested")).all()
        assert len(rows) == 2 and all("retiral" not in json.dumps(x.after) for x in rows)


def test_own_notes_only_and_court_order_view(world, api, indexed):
    hdr = ds.login(api, "edu_off1")
    note_id = api.post("/assistant/precedent-notes", json={"issue": ISSUE}, headers=hdr).json()["note"]["id"]
    _write(world, api)
    view = api.get(f"/assistant/precedent-notes/{note_id}", headers=hdr).json()
    with world.Session() as s:
        vid = s.scalar(sa.text("SELECT id FROM precedent_note_versions WHERE note_id = :n"), {"n": note_id})
    order = view["citations"][0]["order_id"]
    ok = api.get(f"/assistant/court-orders/{order}", params={"precedent_version": str(vid)}, headers=hdr)
    assert ok.status_code == 200, ok.text
    both = api.get(
        f"/assistant/court-orders/{order}",
        params={"precedent_version": str(vid), "message": str(vid)},
        headers=hdr,
    )
    assert both.status_code == 400 and both.json()["detail"]["code"] == "bad_anchor"
    for key in ("edu_off2", "root"):
        other = ds.login(api, key)
        assert api.get(f"/assistant/precedent-notes/{note_id}", headers=other).status_code == 404
        assert api.post(f"/assistant/precedent-notes/{note_id}/versions", headers=other).status_code == 404
        assert api.get("/assistant/precedent-notes", headers=other).json()["items"] == []
        assert (
            api.get(
                f"/assistant/precedent-notes/{note_id}/versions/1/citations/1/passage", headers=other
            ).status_code
            == 404
        )
        r = api.get(f"/assistant/court-orders/{order}", params={"precedent_version": str(vid)}, headers=other)
        assert r.status_code == 404


def test_off_answers_503_and_saved_notes_stay_readable(world, tmp_path):
    client = _app(world, tmp_path, precedent_notes_enabled=False)
    try:
        hdr = ds.login(client, "edu_off1")
        r = client.post("/assistant/precedent-notes", json={"issue": ISSUE}, headers=hdr)
        assert r.status_code == 503 and r.json()["detail"]["code"] == "precedent_off"
        bad = client.post("/assistant/precedent-notes", json={"issue": "ab"}, headers=hdr)
        assert bad.status_code == 503  # the switch is checked first
        assert client.get("/assistant/status", headers=hdr).json()["precedent"]["state"] == "off"
        assert client.get("/assistant/precedent-notes", headers=hdr).status_code == 200
    finally:
        client.__exit__(None, None, None)


def test_runner_started_only_when_notes_are_on(world):
    on = Settings(
        _env_file=None, assistant_mode="ollama", research_index_enabled=True, precedent_notes_enabled=True
    )
    off = Settings(_env_file=None, assistant_mode="ollama", research_index_enabled=True)

    async def go(settings, **state):
        conn = OllamaConnector(world.Session, settings, client=rs.fake().client())
        app = SimpleNamespace(
            state=SimpleNamespace(
                settings=settings, session_factory=world.Session, assistant_connector=conn, **state
            )
        )
        task = runner_mod.start(app)
        started = task is not None
        await runner_mod.stop(task, app)
        return started

    assert asyncio.run(go(on)) is True
    assert asyncio.run(go(off)) is False
    assert asyncio.run(go(on, precedent_runner_off=True)) is False


def test_note_view_carries_version_id(world, api, indexed):
    """Design `precedent-notes-portal` decision 1: `version.id` on the note view, for the default and for
    `?version=n`, is the stored version's id, and the court-record view opens a cited order with it."""
    hdr = ds.login(api, "edu_off1")
    note_id = api.post("/assistant/precedent-notes", json={"issue": ISSUE}, headers=hdr).json()["note"]["id"]
    queued = api.get(f"/assistant/precedent-notes/{note_id}", headers=hdr).json()
    _write(world, api)
    with world.Session() as s:
        vid = s.scalar(sa.text("SELECT id FROM precedent_note_versions WHERE note_id = :n"), {"n": note_id})
    assert queued["version"]["id"] == str(vid)
    view = api.get(f"/assistant/precedent-notes/{note_id}", headers=hdr).json()
    assert view["version"]["id"] == str(vid)
    assert api.get(f"/assistant/precedent-notes/{note_id}", params={"version": 1}, headers=hdr).json()[
        "version"
    ]["id"] == str(vid)
    order = view["citations"][0]["order_id"]
    r = api.get(
        f"/assistant/court-orders/{order}", params={"precedent_version": view["version"]["id"]}, headers=hdr
    )
    assert r.status_code == 200, r.text
    r2 = api.post(f"/assistant/precedent-notes/{note_id}/versions", headers=hdr)
    assert r2.status_code == 202
    with world.Session() as s:
        v2 = s.scalar(
            sa.text("SELECT id FROM precedent_note_versions WHERE note_id = :n AND version = 2"),
            {"n": note_id},
        )
    assert api.get(f"/assistant/precedent-notes/{note_id}", params={"version": 2}, headers=hdr).json()[
        "version"
    ]["id"] == str(v2)
