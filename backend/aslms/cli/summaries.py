"""`aslms summaries` (design `similar-and-summaries`, decision 29): the AI summaries of cases and of their judgments
and final orders.

- `status`: the data-health block `summaries` (counts only).
- `write --case <ref> [--order <id>] [--dry-run]`: one subject now, through the writer's lock and with no question
  being answered; treated as a request, so it never waits for the court work or for the case's new orders (an order
  still being read is left out as `not_read_yet`; design `summaries-no-court-wait`, decision 5). Exits 1 on `locked`,
  `assistant_busy` or `failed`. `--dry-run` prints the sources and the budget and calls no model. A writing whose
  sources are unchanged (let through only after a model or prompt change) is stored and audited with the trigger
  `rewrite` (design `summaries-no-court-wait-followups`, decision 6).
- `rewrite --all|--claimed [--yes]`: queues a new version of every current summary (or the claimed cases' only) as the
  writer's last step; audited `summary.rewrite_requested`.

No NAPIX call and no row in the court fetch queue. Only court information is ever given to the model."""

from __future__ import annotations

import asyncio
import json
import uuid

import typer
from rich import print as rprint

from aslms.core.config import get_settings
from aslms.db.session import get_sessionmaker
from aslms.services import ai_writer
from aslms.services import research_embed as remb
from aslms.services import summaries as sm
from aslms.services.audit import Actor
from aslms.services.cases import CaseNotFound, resolve_case_ref

summaries_app = typer.Typer(no_args_is_help=True, help="The AI summaries: status, write, rewrite")


@summaries_app.command("status")
def status() -> None:
    """The summaries' state (counts only)."""
    cfg = get_settings()
    with get_sessionmaker()() as s:
        block = sm.health(
            s,
            cfg,
            timeout_s=cfg.order_sections_status_timeout_seconds,
            restore_s=60,
            redis=remb.redis_client(cfg),
        )
        s.rollback()
    rprint(json.dumps(block, default=str, indent=2))


def _subject(s, ref: str, order: uuid.UUID | None) -> sm.Subject:
    try:
        case = resolve_case_ref(s, ref)
    except CaseNotFound as exc:
        raise typer.BadParameter("--case names no case") from exc
    try:
        return sm.subject_for(s, case, order)
    except sm.NotSummarised as exc:
        raise typer.BadParameter(str(exc)) from exc


@summaries_app.command("write")
def write(
    case: str = typer.Option(..., "--case", help="the case's reference number or CNR"),
    order: uuid.UUID | None = typer.Option(None, "--order", help="a judgment's or final order's id"),
    dry_run: bool = typer.Option(False, "--dry-run", help="print the sources and the budget; call no model"),
) -> None:
    """One summary now (Verification 5)."""
    cfg = get_settings()
    Session = get_sessionmaker()
    with Session() as s:
        subj = _subject(s, case, order)
        if dry_run:
            got = sm.gather(s, cfg, subj, model=None)
            s.rollback()
            if isinstance(got, sm.WriteResult):
                rprint(json.dumps({"status": got.status, "version": got.version}, default=str, indent=2))
                return
            rprint(
                json.dumps(
                    {
                        "subject": subj.subject,
                        "case_id": subj.case_id,
                        "order_id": subj.order_id,
                        "trigger": got.trigger,
                        "current_version": got.current_version,
                        "sources": got.sources.sources,
                        "labels": [m.label for m in got.sources.metas],
                        "chars": sum(len(m.text) for m in got.sources.metas),
                    },
                    default=str,
                    indent=2,
                )
            )
            return
        s.rollback()
    if not sm.enabled(cfg):
        rprint("[red]summaries are off (SUMMARIES_ENABLED false or ASSISTANT_MODE not ollama)[/red]")
        raise typer.Exit(2)
    from aslms.services.assistant_ollama import OllamaConnector

    writer = OllamaConnector(Session, cfg)
    outcome = asyncio.run(ai_writer.write_now(cfg, Session, writer, subj, redis=remb.redis_client(cfg)))
    rprint(outcome)
    if outcome in ("locked", "assistant_busy", "failed"):
        raise typer.Exit(1)


@summaries_app.command("rewrite")
def rewrite(
    all_: bool = typer.Option(False, "--all", help="every current summary"),
    claimed: bool = typer.Option(False, "--claimed", help="the claimed cases' summaries only"),
    yes: bool = typer.Option(False, "--yes", help="queue them; without it only the count is printed"),
) -> None:
    """New versions after a model or prompt change (decision 18), written as the writer's last step."""
    if all_ == claimed:
        raise typer.BadParameter("give one of --all and --claimed")
    scope = "all" if all_ else "claimed"
    with get_sessionmaker()() as s:
        if not yes:
            n = sm.rewrite_count(s, scope)
            s.rollback()
            rprint(f"{n} current summaries would be written again; add --yes to queue them")
            return
        n = sm.rewrite(s, Actor.system("cli"), scope)
        s.commit()
    rprint(f"queued: {n} current summaries ({scope})")
