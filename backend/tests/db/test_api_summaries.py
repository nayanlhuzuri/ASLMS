"""The summary and Similar Cases API (design `similar-and-summaries`, "API"): the read guard and `assistant.use`, a
request audited and answered with the state, the versions and the passage of a written summary, an interim order's
404 `not_summarised`, 409 `summaries_off`, Similar Cases `off` and Find Cases Like This 503 while the index is off."""

from __future__ import annotations

import pytest
import sqlalchemy as sa

from aslms.domain.events import AuditLog
from aslms.services import summaries as sm
from tests.db import docs_support as ds
from tests.db import research_support as rs
from tests.db import summary_support as su
from tests.db.world import make_case


@pytest.fixture()
def api(world, tmp_path):
    client = ds.make_api(
        world,
        tmp_path,
        assistant_mode="ollama",
        summaries_enabled=True,
        assistant_ollama_url="http://127.0.0.1:9",
    )
    fake = su.fake()
    client.app.state.assistant_connector = su.connector(world, fake)
    client.fake = fake
    yield client
    client.__exit__(None, None, None)


@pytest.fixture()
def judged(world):
    with world.Session() as s:
        case, order = su.judged_case(s, world, case_no="WP(C)/801/2025")
        interim = rs.court_order(s, case, body=rs.PENSION_BODY)
        rs.read_orders(s)
        s.commit()
        return {
            "case": case.id,
            "ref": case.ref_no.replace("/", "-"),
            "order": order.id,
            "interim": interim.id,
        }


def test_summary_routes_need_assistant_use_and_the_case(world, api, judged):
    ref = judged["ref"]
    urls = [f"/cases/{ref}/summary", f"/cases/{ref}/summary/versions", f"/cases/{ref}/similar"]
    hdr = ds.login(api, "edu_auditor")  # the Auditor holds no assistant.use
    for url in urls:
        assert api.get(url, headers=hdr).status_code == 403, url
    hdr = ds.login(api, "health_off")  # another department's officer may not open the case
    for url in urls:
        r = api.get(url, headers=hdr)
        assert r.status_code == 404 and r.json()["detail"] == "no such case", url


def test_request_write_and_read_back(world, api, judged):
    ref = judged["ref"]
    hdr = ds.login(api, "edu_off1")
    got = api.get(f"/cases/{ref}/summary", headers=hdr).json()
    assert (
        got["state"] == "writing" and got["summary"] is None and got["label"] == sm.CASE_LABEL
    )  # claimed: queued
    r = api.post(f"/cases/{ref}/summary/request", headers=hdr)
    assert r.status_code == 200 and r.json()["request"]["state"] == "waiting"
    with world.Session() as s:
        assert (
            s.scalar(
                sa.select(sa.func.count()).select_from(AuditLog).where(AuditLog.action == "summary.requested")
            )
            == 1
        )
    su.write_one(world, api.app.state.assistant_connector, sm.Subject("case", judged["case"]))
    got = api.get(f"/cases/{ref}/summary", headers=hdr).json()
    assert got["state"] == "current" and got["versions"] == 1
    summary = got["summary"]
    assert summary["parts"][0]["heading"] == "What the Case Is About" and summary["outcome"] == "written"
    versions = api.get(f"/cases/{ref}/summary/versions", headers=hdr).json()["items"]
    assert len(versions) == 1 and versions[0]["current"] is True
    one = api.get(f"/cases/{ref}/summary/versions/{summary['id']}", headers=hdr).json()
    assert one["id"] == summary["id"]
    label = next(c["label"] for c in summary["citations"] if c["kind"] == "court_order")
    p = api.get(f"/cases/{ref}/summary/versions/{summary['id']}/sources/{label}/passage?ref=0", headers=hdr)
    assert p.status_code == 200 and p.json()["page_text"]
    assert (
        api.get(f"/cases/{ref}/summary/versions/{summary['id']}/sources/S1/passage", headers=hdr).status_code
        == 404
    )


def test_order_summary_rules(world, api, judged):
    ref = judged["ref"]
    hdr = ds.login(api, "edu_off1")
    r = api.get(f"/cases/{ref}/orders/{judged['interim']}/summary", headers=hdr)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_summarised"
    r = api.get(f"/cases/{ref}/orders/{judged['order']}/summary", headers=hdr)
    assert r.status_code == 200 and r.json()["label"] == sm.ORDER_LABEL


def test_summaries_off_and_similar_off(world, tmp_path, judged):
    client = ds.make_api(world, tmp_path, assistant_mode="ollama", summaries_enabled=False,
                         assistant_ollama_url="http://127.0.0.1:9")  # fmt: skip
    client.app.state.assistant_connector = su.connector(world, su.fake(), summaries_enabled=False)
    try:
        hdr = ds.login(client, "edu_off1")
        ref = judged["ref"]
        r = client.post(f"/cases/{ref}/summary/request", headers=hdr)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "summaries_off"
        assert client.get(f"/cases/{ref}/summary", headers=hdr).json()["state"] == "paused"
        assert client.get(f"/cases/{ref}/similar", headers=hdr).json() == {"state": "off", "items": []}
        r = client.post(
            "/assistant/similar-cases", headers=hdr, json={"description": "retiral benefits withheld"}
        )
        assert r.status_code == 503 and r.json()["detail"]["code"] == "similar_unavailable"
        st = client.get("/assistant/status", headers=hdr).json()
        assert st["summaries"] == {"state": "off"} and st["similar"] == {"state": "off"}
    finally:
        client.__exit__(None, None, None)


def test_request_limit_answers_429(world, tmp_path):
    client = ds.make_api(world, tmp_path, assistant_mode="ollama", summaries_enabled=True,
                         summary_requests_per_hour=1, assistant_ollama_url="http://127.0.0.1:9")  # fmt: skip
    client.app.state.assistant_connector = su.connector(world, su.fake())
    try:
        with world.Session() as s:
            refs = [make_case(s, case_no=f"WP(C)/81{i}/2025").ref_no.replace("/", "-") for i in range(2)]
            s.commit()
        hdr = ds.login(client, "edu_admin")
        assert client.post(f"/cases/{refs[0]}/summary/request", headers=hdr).status_code == 200
        r = client.post(f"/cases/{refs[1]}/summary/request", headers=hdr)
        assert r.status_code == 429 and r.json()["detail"]["code"] == "too_many_requests"
        assert int(r.headers["Retry-After"]) >= 1
    finally:
        client.__exit__(None, None, None)


def test_shortened_on_case_and_order_bodies(world, api, judged):
    """Design summaries-long-cases, decision 6: `shortened` on the case and order GET bodies and the version read, 0
    by default, and named by the published API document."""
    import json
    from pathlib import Path

    ref = judged["ref"]
    hdr = ds.login(api, "edu_off1")
    conn = api.app.state.assistant_connector
    su.write_one(world, conn, sm.Subject("case", judged["case"]))
    case = api.get(f"/cases/{ref}/summary", headers=hdr).json()["summary"]
    assert case["outcome"] == "written" and case["shortened"] == 0
    one = api.get(f"/cases/{ref}/summary/versions/{case['id']}", headers=hdr).json()
    assert one["shortened"] == 0
    conn.fake.default = json.dumps(su.ORDER_REPLY)
    su.write_one(world, conn, sm.Subject("order", judged["case"], judged["order"]), summary_wait_hours=0)
    order = api.get(f"/cases/{ref}/orders/{judged['order']}/summary", headers=hdr).json()["summary"]
    assert order["shortened"] == 0
    v = api.get(f"/cases/{ref}/orders/{judged['order']}/summary/versions/{order['id']}", headers=hdr).json()
    assert v["shortened"] == 0
    for doc in (api.app.openapi(), json.loads((Path(__file__).resolve().parents[3] / "docs/api/openapi.json")
                                               .read_text("utf-8"))):  # fmt: skip
        props = doc["components"]["schemas"]["SummaryVersionOut"]["properties"]
        assert props["shortened"]["type"] == "integer" and props["shortened"]["default"] == 0
