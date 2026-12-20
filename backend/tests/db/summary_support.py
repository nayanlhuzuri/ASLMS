"""Helpers for the summary tests (design `similar-and-summaries`, "Tests", database): summary settings, a scripted chat
model answering the JSON parts (`FakeOllama`, never a real model), a claimed case with a judgment, and one writing."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import sqlalchemy as sa

from aslms.core.config import Settings
from aslms.domain.documents import OrderKind
from aslms.services import ai_writer
from aslms.services import summaries as sm
from aslms.services.assistant_ollama import OllamaConnector
from tests.db import research_support as rs
from tests.db import workflow_support as w
from tests.db.world import make_case
from tests.fakes.ollama import FakeOllama, chat_reply


def item(text: str, *sources) -> dict:
    """One sentence as the model now writes it (design `summaries-no-court-wait`, decision 7)."""
    return {"text": text, "sources": list(sources or ["S2"])}


CASE_REPLY = {
    "about": [item("The petitioner retired as a teacher and his retiral benefits were withheld.")],
    "history": [item("The court heard learned counsel for the parties.")],
    "position": [item("The respondents are directed to release the retiral benefits of the petitioner.")],
    "directions": [item("The retiral benefits are to be released within 60 (sixty) days.")],
}
ORDER_REPLY = {
    "decided": [item("The respondents are directed to release the retiral benefits of the petitioner.")],
    "reasons": [item("The retiral benefits were withheld for want of a vigilance clearance.")],
    "directions": [],
}
# withheld by "more than half removed" (three of four sentences state what no source holds); since row 329 a summary's
# first sentence alone no longer withholds it (design summaries-no-court-wait-followups, open question 1 (b))
BAD_CASE_REPLY = {
    "about": [item('The court "quashed the termination order" on 01.01.1999.')],
    "history": [item("The petition was filed on 02.02.1998.")],
    "position": [item("The respondents paid 98765 rupees.")],
    "directions": [item("The retiral benefits are to be released within 60 (sixty) days.")],
}
# the fallback of a model that ignores `format`: plain strings with inline marks (prompt version 1's shape)
STRING_CASE_REPLY = {
    "about": ["The petitioner retired as a teacher and his retiral benefits were withheld [S2]."],
    "history": ["The court heard learned counsel for the parties [S2]."],
    "position": ["The respondents are directed to release the retiral benefits of the petitioner [S2]."],
    "directions": ["The retiral benefits are to be released within 60 (sixty) days [S2]."],
}


def settings(**over) -> Settings:
    base = {
        "assistant_mode": "ollama",
        "assistant_timeout_seconds": 10.0,
        "assistant_ollama_timeout_seconds": 5.0,
        "assistant_ollama_url": "http://127.0.0.1:9",
        "summaries_enabled": True,
        "summary_idle_seconds": 0,
        "summary_timeout_seconds": 10,
    }
    base.update(over)
    return Settings(_env_file=None, **base)


def json_reply(parts: dict, **kw) -> dict:
    """A `/api/chat` reply whose content is the JSON parts (the `format` answer)."""
    return chat_reply(json.dumps(parts), **kw)


def fake(reply: dict | None = None, **kw) -> FakeOllama:
    f = FakeOllama(**kw)
    f.default = json.dumps(reply or CASE_REPLY)
    return f


def connector(world, f: FakeOllama, **over) -> OllamaConnector:
    conn = OllamaConnector(world.Session, settings(**over), client=f.client())
    conn.fake = f  # type: ignore[attr-defined]
    return conn


def judged_case(
    s, world, *, claimed: bool = True, body: str = rs.PENSION_BODY, kind: OrderKind = OrderKind.JUDGMENT, **kw
):
    """A case (claimed by EDU unless `claimed` is false) with one read judgment on retiral benefits."""
    case = w.claimed_case(s, world, **kw) if claimed else make_case(s, case_no=kw.get("case_no"))
    order = rs.court_order(s, case, body=body, heading="JUDGMENT", kind=kind, day=date(2025, 3, 12))
    rs.read_orders(s)
    clear_court_work(s)
    return case, order


def clear_court_work(s) -> None:
    """A claim queues a court refresh in the request lane (row 120). The writer no longer waits for it (design
    `summaries-no-court-wait`, decision 1); cleared so the tests start from an empty court queue."""
    s.execute(sa.text("DELETE FROM fetch_queue"))


def write(world, conn, subj: sm.Subject, *, redis=None, **over) -> sm.WriteResult:
    cfg = settings(**over)
    return asyncio.run(sm.write(world.Session, conn, cfg, subj, model=conn.model, redis=redis, poll=0.05))


def write_one(world, conn, subj: sm.Subject, *, redis=None, counters=None, **over) -> str:
    cfg = settings(**over)
    counters = counters if counters is not None else ai_writer.Counters()
    return asyncio.run(ai_writer.write_one(cfg, world.Session, conn, subj, counters, redis=redis, poll=0.05))
