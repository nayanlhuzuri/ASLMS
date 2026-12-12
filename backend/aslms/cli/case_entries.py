"""`aslms case-entries`: cases entered by hand (design `manual-case-entry`, round 4).

- `status`: the entries by state and court family, the re-checks due now per family against the daily caps and the
  open court records found later (read-only).
- `recheck [--dry-run]`: the 05:40 IST job by hand: the due re-checks of each family within its cap queued (the worker
  makes the searches); `--dry-run` lists them and writes nothing.
- `recheck --entry REF`: one case's re-check queued now (its ASLMS number, id or entry id), whatever its date; a case
  linked to the court record, Closed, or with a court record found and not yet decided is refused.
- `import FILE --as EMAIL [--office CODE]` (round 6, decision 49): a department's sheet of cases. The first run checks
  it (scanned, read, never stored; `case_import.checked`); a later run with the same file shows the open import as it
  stands. `--lookups` queues Check the Court Records (the worker makes the searches); `--apply --expect FINGERPRINT`
  applies it as that login (`--confirm all_exact`, the default, ticks every row with one court record; `none`, or
  row numbers `3,7,12`). Exit 1 when the step is refused (lookups still waiting, not checked), 2 for a bad file or
  login, 3 when the fingerprint changed, 4 when the login may not enter cases from a sheet there.
No court call is made by these commands."""

from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

import typer
from rich import print as rprint
from rich.markup import escape
from sqlalchemy import func, select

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


EXIT_REFUSED, EXIT_INPUT, EXIT_FINGERPRINT, EXIT_FORBIDDEN = 1, 2, 3, 4


def _sheet_bytes(file: str, limit: int) -> tuple[bytes, str]:
    if file == "-":
        return sys.stdin.buffer.read(limit + 1), "sheet.xlsx"
    path = Path(file)
    if not path.is_file():
        rprint(f"[red]no file {escape(file)}[/red]")
        raise typer.Exit(EXIT_INPUT)
    with path.open("rb") as fh:
        return fh.read(limit + 1), path.name


def _confirm_arg(value: str) -> object:
    v = value.strip().lower()
    if v == "all_exact":
        return "all_exact"
    if v == "none":
        return []
    try:
        return [int(x) for x in v.split(",") if x.strip()]
    except ValueError as exc:
        raise typer.BadParameter("--confirm is all_exact, none or row numbers such as 3,7,12") from exc


def _print_import(s, imp) -> None:
    from aslms.services import case_import

    brief = case_import.import_brief(s, imp)
    rprint(
        f"import {imp.id} of {escape(brief['file_name'])} for {brief['department']['code']}: "
        f"{brief['status']}, {imp.row_count} rows"
    )
    counts = {k: v for k, v in brief["counts"].items() if v}
    rprint("  rows: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in counts.items()))
    for row in case_import._rows(s, imp):
        for p in row.problems or []:
            column = f" ({p['column']})" if p.get("column") else ""
            rprint(f"  row {row.row_no}{escape(column)}: {escape(p['message'])}")
    if brief.get("applied"):
        rprint("  applied: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in brief["applied"].items()))
    rprint(f"[bold]Fingerprint: {brief['fingerprint']}[/bold]")


@case_entries_app.command("import")
def import_cmd(
    file: str = typer.Argument(..., help="the sheet (.xlsx), or - to read it from standard input"),
    as_email: str = typer.Option(..., "--as", help="the login acting: each row applied is its claim"),
    office: str | None = typer.Option(
        None, "--office", help="the department's code, when the login has several"
    ),
    lookups: bool = typer.Option(False, "--lookups", help="queue Check the Court Records"),
    apply: bool = typer.Option(False, "--apply", help="apply; needs --expect with the fingerprint shown"),
    expect: str | None = typer.Option(None, "--expect", help="the fingerprint of the plan reviewed"),
    confirm: str = typer.Option("all_exact", "--confirm", help="all_exact, none, or row numbers 3,7,12"),
) -> None:
    """Enter cases from a sheet: check it, queue its court lookups, apply it with the fingerprint."""
    from aslms.domain.entries import CaseEntryImport
    from aslms.domain.org import User
    from aslms.services import access, case_import
    from aslms.services import ownership as own
    from aslms.services.scanner import get_scanner
    from aslms.services.workflow_common import WorkflowError

    if apply and not expect:
        raise typer.BadParameter("--apply needs --expect with the fingerprint shown by the check")
    settings = get_settings()
    picked = _confirm_arg(confirm)
    data, name = _sheet_bytes(file, settings.case_import_max_bytes)
    code = 0
    with session_scope() as s:
        user = s.scalar(select(User).where(func.lower(User.email) == as_email.strip().lower()))
        if user is None or not user.is_active:
            rprint(f"[red]no active login {escape(as_email)}[/red]")
            raise typer.Exit(EXIT_INPUT)
        actor = access.actor_for(user, user_agent="aslms case-entries import")
        try:
            _, dept = case_import._member(s, user, office)
            imp = s.scalar(
                select(CaseEntryImport)
                .where(
                    CaseEntryImport.department_id == dept.id,
                    CaseEntryImport.file_sha256 == hashlib.sha256(data).hexdigest(),
                    CaseEntryImport.status.in_(case_import.OPEN_STATUSES),
                )
                .order_by(CaseEntryImport.created_at.desc())
                .limit(1)
            )
            if imp is None:
                if apply:
                    rprint(
                        "[red]this sheet has no open check for the department: run without --apply first[/red]"
                    )
                    raise typer.Exit(EXIT_REFUSED)
                imp = case_import.check(
                    s,
                    actor,
                    user,
                    data=data,
                    file_name=name,
                    settings=settings,
                    scanner=get_scanner(settings),
                    office_code=dept.code,
                )
            elif not apply:
                case_import.refresh(s, user, imp, settings)
            if lookups:
                out = case_import.start_lookups(s, actor, user, imp.id, settings=settings)
                rprint(
                    f"court lookups queued: High Court {out['by_family']['hc']}, District Court "
                    f"{out['by_family']['dc']} (about {out['hours']} hour(s)); unavailable now {out['unavailable']}"
                )
            if apply:
                result = case_import.apply(
                    s, actor, user, imp.id, expect=expect or "", confirm=picked, settings=settings
                )
                imp = result.imp
            _print_import(s, imp)
        except case_import.FingerprintChanged as exc:
            rprint(f"[red]{escape(str(exc))}[/red]")
            code = EXIT_FINGERPRINT  # the refreshed plan is kept (committed) for the next review
        except case_import.LookupsPending as exc:
            rprint(f"[red]{exc.code}: {escape(str(exc))}[/red] (run again with --lookups)")
            code = EXIT_REFUSED  # the refreshed rows (some waiting again) are kept for --lookups
        except case_import.ImportRefused as exc:
            if getattr(exc, "audited", False):
                s.commit()
            rprint(f"[red]{exc.code}: {escape(str(exc))}[/red]")
            raise typer.Exit(EXIT_INPUT) from exc
        except (access.Forbidden, own.OwnershipError) as exc:
            rprint(f"[red]{escape(str(exc))}[/red]")
            raise typer.Exit(EXIT_FORBIDDEN) from exc
        except WorkflowError as exc:
            rprint(f"[red]{exc.code}: {escape(str(exc))}[/red]")
            raise typer.Exit(EXIT_REFUSED) from exc
    if code:
        raise typer.Exit(code)
    if not apply:
        rprint("nothing was applied. To apply, run again with --apply --expect <fingerprint>.")
