"""`aslms precedent-notes` (design `precedent-notes`, "Services"): precedent notes from the command line.

- `status`: the data-health block `precedent_notes` (counts only).
- `search "issue" [--cases N] [--forms judgment,final] [--explain]`: read-only; the orders a note would use, ranked
  (case number, date, form, outcome, score, match) and, with `--explain`, the sources each would be given (part,
  paragraphs, pages, characters). The issue is embedded as a question is (the embedding model only); nothing is sent
  to the chat model and nothing is stored.
- `check`: entries whose document is no longer a court order, `same_order_cases` ids that do not exist, versions stuck
  past the runner's sweep (all should be 0).

No NAPIX call and no `fetch_queue` row."""

from __future__ import annotations

import asyncio
import json

import typer
from rich import print as rprint
from sqlalchemy import text

from aslms.core.config import get_settings
from aslms.db.session import get_sessionmaker
from aslms.services import precedent_notes as pn
from aslms.services import precedent_sources as ps
from aslms.services import research_search as rsearch

precedent_app = typer.Typer(no_args_is_help=True, help="Precedent notes: status, search, check")


@precedent_app.command("status")
def status() -> None:
    """The precedent notes' state (counts only)."""
    cfg = get_settings()
    with get_sessionmaker()() as s:
        block = pn.health(s, cfg, timeout_s=cfg.order_sections_status_timeout_seconds, restore_s=60)
        s.rollback()
    rprint(json.dumps(block, default=str, indent=2))


def _query(cfg, Session, issue: str) -> tuple[rsearch.QueryVector, int]:
    from aslms.services import assistant as assistant_svc

    connector = assistant_svc.assistant_connector(cfg, Session)
    query_vector = getattr(connector, "query_vector", None)
    if query_vector is None:
        return rsearch.QueryVector(None, "index_off"), 768
    profile = rsearch.rc.profile_for(getattr(connector, "embed_model", "") or "")
    return asyncio.run(query_vector(issue)), int(profile.dims) if profile else 768


@precedent_app.command("search")
def search(
    issue: str = typer.Argument(..., help="the issue, 3 to 300 characters"),
    cases: int | None = typer.Option(None, "--cases", help="the most cases (default PRECEDENT_NOTE_CASES)"),
    forms: str | None = typer.Option(None, "--forms", help="judgment, final and interim, comma separated"),
    explain: bool = typer.Option(False, "--explain", help="also print the sources each order would be given"),
) -> None:
    """The orders a note would use, ranked; read-only, no chat model."""
    from aslms.services.assistant_preview import Budget

    cfg = get_settings()
    p = pn.PrecedentConfig.from_settings(cfg)
    Session = get_sessionmaker()
    try:
        value = pn.clean_issue(issue)
    except pn.BadIssue as exc:
        raise typer.BadParameter(str(exc)) from exc
    n = p.cases_max if cases is None else cases
    if not 1 <= n <= p.cases_max:
        raise typer.BadParameter(f"--cases is 1 to {p.cases_max}")
    query, dims = _query(cfg, Session, value)
    with Session() as s:
        s.execute(text("SET TRANSACTION READ ONLY"))
        try:
            filters = pn.note_filters(s, {"forms": [f.strip() for f in forms.split(",")] if forms else None})
        except pn.BadFilter as exc:
            raise typer.BadParameter(str(exc)) from exc
        ranking = rsearch.ranked_orders(
            s,
            Budget(60, p.sql_ms),
            value,
            query=query,
            filters=filters,
            limit_cases=n,
            candidates=p.candidates,
            exact_max=p.exact_max,
            ef_search=p.ef_search,
            dims=dims,
        )
        out = {"retrieval": ranking.retrieval(), "orders": []}
        for r in ranking.chosen:
            row = ps.reading_row(s, r.holder.reading_id)
            item = {
                "rank": r.rank,
                "case_no": (row.case_no_text or row.cnr) if row else None,
                "order_date": row.order_date if row else None,
                "form": r.holder.form,
                "outcome": r.holder.outcome,
                "score": round(r.score, 6),
                "match": r.match,
                "same_words_in": r.holder.same_words_in,
            }
            if explain and row is not None:
                sources = ps.order_sources(
                    s,
                    r.holder.reading_id,
                    r.chunk_ids,
                    budget_chars=p.order_chars,
                    passage_chars=p.source_chars,
                    row=row,
                )
                item["sources"] = [
                    {
                        "label": x.label,
                        "kind": x.kind,
                        "part": x.part,
                        "paragraphs": [x.para_first, x.para_last],
                        "pages": [x.page, x.page_to],
                        "chars": x.chars,
                    }
                    for x in sources
                ]
            out["orders"].append(item)
        s.rollback()
    rprint(json.dumps(out, default=str, indent=2))


@precedent_app.command("check")
def check() -> None:
    """Counts that should all be 0; exits 1 when one is not."""
    cfg = get_settings()
    with get_sessionmaker()() as s:
        got = pn.check(s, cfg)
        s.rollback()
    rprint(json.dumps(got, indent=2))
    if any(got.values()):
        raise typer.Exit(1)
