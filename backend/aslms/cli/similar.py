"""`aslms similar` (design `similar-and-summaries`, decision 29; Verifications 2 and 9): Similar Cases of a case, or
Find Cases Like This for a description. Read-only: no audit row, not counted in any limit, no chat-model call (a
description is embedded through the research index's model). `--login` decides which cases print their ASLMS number
(the cases that login may open); without it, the super administrator's view. No NAPIX call."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import typer
from rich import print as rprint
from sqlalchemy import select, text

from aslms.core.config import get_settings
from aslms.db.session import get_sessionmaker
from aslms.domain.org import User
from aslms.services import memberships, similar_cases
from aslms.services import research_search as rsearch
from aslms.services.cases import CaseNotFound, resolve_case_ref


def _user(s, login: str | None) -> User:
    if login:
        user = s.scalar(select(User).where(User.email == login.strip().lower()))
        if user is None:
            raise typer.BadParameter("--login names no login")
        return user
    m = memberships.super_admin_membership(s)
    if m is None:
        raise typer.BadParameter("there is no super administrator; give --login")
    return s.get(User, m.user_id)


def _rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "case_no": i["case_no"],
            "case_id": i["case_id"],
            "similarity": i.get("similarity"),
            "status": i["status"],
            "outcome": i["outcome"],
            "matched_on": i["matched_on"],
            "passage_page": (i.get("passage") or {}).get("page"),
            "can_open": i["can_open"],
        }
        for i in items
    ]


def similar_cmd(
    case: str | None = typer.Option(None, "--case", help="the focus case's reference number or CNR"),
    describe: str | None = typer.Option(None, "--describe", help="a description, 10 to 2,000 characters"),
    login: str | None = typer.Option(None, "--login", help="whose view decides which ASLMS numbers print"),
) -> None:
    """Similar Cases (`--case`) or Find Cases Like This (`--describe`), with their scores."""
    if (case is None) == (describe is None):
        raise typer.BadParameter("give one of --case and --describe")
    cfg = get_settings()
    if not similar_cases.available(cfg):
        rprint("[red]Similar Cases is off (ASSISTANT_MODE not ollama or RESEARCH_INDEX_ENABLED false)[/red]")
        raise typer.Exit(2)
    from aslms.services.assistant_ollama import OllamaConnector

    Session = get_sessionmaker()
    conn = OllamaConnector(Session, cfg)
    key, reason = conn.embed_key()
    started = time.monotonic()
    if case is not None:
        with Session() as s:
            try:
                focus = resolve_case_ref(s, case)
            except CaseNotFound as exc:
                raise typer.BadParameter("--case names no case") from exc
            user = _user(s, login)
            s.rollback()
            s.execute(text("SET TRANSACTION READ ONLY"))
            out = similar_cases.for_case(s, user, focus, cfg, key)
            s.rollback()
        rprint(
            json.dumps(
                {
                    "state": out["state"],
                    "ms": round((time.monotonic() - started) * 1000),
                    "items": _rows(out["items"]),
                },
                default=str,
                indent=2,
            )
        )
        return
    q = describe.strip()
    if len(q) < 10 or len(q) > 2000:
        raise typer.BadParameter("a description is 10 to 2,000 characters")
    query = (
        asyncio.run(rsearch.embed_question(conn.client, cfg, q, key))
        if key
        else rsearch.QueryVector(None, reason)
    )
    from aslms.services import research_chunks
    from aslms.services.assistant_preview import Budget

    profile = research_chunks.profile_for(cfg.research_embed_model)
    with Session() as s:
        user = _user(s, login)
        s.rollback()
        s.execute(text("SET TRANSACTION READ ONLY"))
        budget = Budget(float(cfg.assistant_timeout_seconds), int(cfg.assistant_preview_sql_ms))
        out = similar_cases.like_description(
            s, user, q, rsearch.Filters(), query, cfg, budget, dims=int(profile.dims) if profile else 768
        )
        s.rollback()
    rprint(
        json.dumps(
            {
                "retrieval": out["retrieval"],
                "ms": round((time.monotonic() - started) * 1000),
                "items": _rows(out["items"]),
            },
            default=str,
            indent=2,
        )
    )
