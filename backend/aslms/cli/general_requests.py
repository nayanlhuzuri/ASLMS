"""`aslms general-requests`: the daily job's two steps by hand and the open queue (design `general-requests`,
decisions 23 and 27).

- `close-resolved [--dry-run]`: closes the requests resolved more than `GENERAL_REQUEST_REOPEN_DAYS` ago (a system
  step `auto_closed` and an audit row each); `--dry-run` counts and writes nothing.
- `head-alerts [--dry-run]`: alerts the Head of Department of each request still open
  `GENERAL_REQUEST_HEAD_ALERT_DAYS` after its raise or latest reopen, once per open period; the request does not move.
  `--dry-run` counts what would be alerted and writes nothing.
- `list --waiting [--department CODE]`: prints every open request with its age, oldest first (read-only).
The same code runs every day at 05:20 IST in the scheduler (`general-requests-daily`)."""

from __future__ import annotations

import typer
from rich import print as rprint

from aslms.core.config import get_settings
from aslms.db.session import session_scope
from aslms.services import general_requests as gr

general_requests_app = typer.Typer(no_args_is_help=True, help="General requests: close, head alerts, queue")


def _counters(counts: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in counts.items())


@general_requests_app.command("close-resolved")
def close_resolved(
    dry_run: bool = typer.Option(False, "--dry-run", help="count what would close; write nothing"),
) -> None:
    """Close resolved requests past the reopen window (audited by the system actor `general-requests`)."""
    with session_scope() as s:
        counts = gr.close_resolved(s, dry_run=dry_run, settings=get_settings())
        if dry_run:
            s.rollback()
    rprint(f"close-resolved{' (dry run)' if dry_run else ''}: {_counters(counts)}")


@general_requests_app.command("head-alerts")
def head_alerts(
    dry_run: bool = typer.Option(False, "--dry-run", help="count what would be alerted; write nothing"),
) -> None:
    """Alert the Head of Department of each request open past the head-alert days (once per open period)."""
    with session_scope() as s:
        counts = gr.alert_heads(s, dry_run=dry_run, settings=get_settings())
        if dry_run:
            s.rollback()
    rprint(f"head-alerts{' (dry run)' if dry_run else ''}: {_counters(counts)}")


@general_requests_app.command("list")
def list_waiting(
    waiting: bool = typer.Option(False, "--waiting", help="the open requests (the only list so far)"),
    department: str | None = typer.Option(None, "--department", help="one department's code"),
) -> None:
    """Print the open requests with their ages, oldest first; nothing is written."""
    if not waiting:
        rprint("[yellow]give --waiting[/yellow]")
        raise typer.Exit(2)
    with session_scope() as s:
        rows = gr.waiting_list(s, department=department)
        s.rollback()
    if not rows:
        rprint("no open general requests")
        return
    for r in rows:
        dept = (r["department"] or {}).get("code") or "-"
        rprint(
            f"{r['ref_no']}  {r['status_label']:<30}  {dept:<12}  waiting {r['waiting_days']} d  "
            f"sent back {r['send_back_count']}  {r['kind_label']}"
        )
    rprint(f"{len(rows)} open")
