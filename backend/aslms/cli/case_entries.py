"""`aslms case-entries`: cases entered by hand (design `manual-case-entry`, round 4).

- `status`: the entries by state and court family, the re-checks due now per family against the daily caps and the
  open court records found later (read-only).
- `recheck [--dry-run]`: the 05:40 IST job by hand: the due re-checks of each family within its cap queued (the worker
  makes the searches); `--dry-run` lists them and writes nothing.
- `recheck --entry REF`: one case's re-check queued now (its ASLMS number, id or entry id), whatever its date; a case
  linked to the court record, Closed, or with a court record found and not yet decided is refused.
No court call is made by these commands."""

from __future__ import annotations

import uuid

import typer
from rich import print as rprint
from sqlalchemy import select

from aslms.core.config import get_settings
from aslms.db.session import session_scope
from aslms.domain.entries import CaseEntry, CaseEntryState
from aslms.services import entry_recheck, queue
from aslms.services.cases import CaseNotFound, resolve_case_ref

case_entries_app = typer.Typer(no_args_is_help=True, help="Cases entered by hand: status and re-checks")


@case_entries_app.command("status")
def status_cmd() -> None:
    """Print the entries by state and family, the re-checks due and the open court records found later."""
    with session_scope() as s:
        out = entry_recheck.status(s, get_settings())
        s.rollback()
    fam = out["by_family"]
    rprint(
        f"manual {out['manual']} (High Court {fam['hc']}, District Court {fam['dc']}, other courts {fam['none']}); "
        f"linked {out['linked']}"
    )
    due, caps = out["due_now"], out["caps"]
    rprint(
        f"re-checks due now: High Court {due['hc']} (cap {caps['hc']} a day), "
        f"District Court {due['dc']} (cap {caps['dc']} a day)"
    )
    rprint(f"court records found and waiting for the holder: {out['open_candidates']}")


def _entry_of(s, ref: str) -> CaseEntry | None:
    try:
        entry = s.get(CaseEntry, uuid.UUID(ref))
        if entry is not None:
            return entry
    except ValueError:
        pass
    try:
        case = resolve_case_ref(s, ref)
    except CaseNotFound:
        return None
    return s.scalar(select(CaseEntry).where(CaseEntry.case_id == case.id))


@case_entries_app.command("recheck")
def recheck_cmd(
    dry_run: bool = typer.Option(False, "--dry-run", help="list the due re-checks; write nothing"),
    entry_ref: str | None = typer.Option(None, "--entry", help="one case: its ASLMS number, id or entry id"),
) -> None:
    """Queue the due re-checks (the 05:40 IST job), or one case's re-check now."""
    settings = get_settings()
    if entry_ref:
        with session_scope() as s:
            entry = _entry_of(s, entry_ref)
            if entry is None:
                rprint(f"[red]no case entered by hand for {entry_ref}[/red]")
                raise typer.Exit(2)
            if CaseEntryState(entry.state) != CaseEntryState.MANUAL:
                rprint("[yellow]the case is linked to the court record; nothing to re-check[/yellow]")
                raise typer.Exit(1)
            from aslms.domain.cases import Case
            from aslms.domain.courts import Court
            from aslms.services.case_closure import is_closed

            court = s.get(Court, entry.court_id)
            if court is None or court.napix_family is None:
                rprint("[yellow]ASLMS cannot check this court automatically[/yellow]")
                raise typer.Exit(1)
            if is_closed(s, s.get(Case, entry.case_id)) or s.scalar(
                select(entry_recheck.open_match_exists(entry.id))
            ):
                rprint(
                    "[yellow]the case is Closed, or a court record found for it waits for its holder[/yellow]"
                )
                raise typer.Exit(1)
            if dry_run:
                rprint(f"would queue the re-check of entry {entry.id}")
                s.rollback()
                return
            pending = entry_recheck.queue_one(s, entry, priority=queue.PRIORITY["request"])
        rprint(f"re-check of entry {entry.id} {'queued' if pending else 'already running'}")
        return
    with session_scope() as s:
        out = entry_recheck.enqueue_due(s, settings, dry_run=dry_run)
        if dry_run:
            s.rollback()
    for family, label in (("hc", "High Court"), ("dc", "District Court")):
        f = out[family]
        verb = "would queue" if dry_run else "queued"
        rprint(f"{label}: due {f['due']}, cap {f['cap']} a day, {verb} {f['queued']}")
        if dry_run and f["entries"]:
            rprint("  " + ", ".join(f["entries"]))
