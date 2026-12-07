"""`aslms masters sync` and `aslms courts list` (design `manual-case-entry`, round 2, row 294 `courts-and-forums`).

`masters sync` without options reads the five High Court masters (as `sync-masters`); `--dc` reads the District Court
masters (state, districts, court complexes, the case types of every establishment listed: about 286 District Court
calls), `--dc --dry-run` prints what is held and the calls a run would cost without calling; `--hc-case-types
GAHC02,GAHC03,GAHC04` reads the case-type master of those High Court seats (one call each). Every call goes through
`integration/napix/` and is logged by the recorder in a session of its own; a call that fails is named and skipped
and the run goes on (exit 1 when any failed; exit 2 when an authentication error stopped it). Each run needs the
court-data switch on."""

from __future__ import annotations

import asyncio

import typer
from rich import print as rprint
from rich.table import Table

from aslms.core.config import get_settings
from aslms.core.errors import IntegrationError, NapixAuthError
from aslms.db.session import get_sessionmaker, session_scope
from aslms.services import courts_admin

masters_app = typer.Typer(no_args_is_help=True, help="Court masters read from NAPIX")
courts_app = typer.Typer(no_args_is_help=True, help="Courts and forums")


def _print_report(rep) -> None:
    for master, c in rep.counts.items():
        rprint(f"  {master:<28} rows {c['rows']:>5}  +{c['inserted']}  ~{c['updated']}  -{c['deactivated']}")
    for error in rep.errors:
        rprint(f"  [yellow]{error}[/yellow]")


@masters_app.command("sync")
def masters_sync(
    dc: bool = typer.Option(
        False, "--dc", help="the District Court masters (about 286 District Court calls)"
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="with --dc: print what is held and the cost; no call"
    ),
    hc_case_types: str | None = typer.Option(
        None, "--hc-case-types", help="comma-separated High Court seat codes, e.g. GAHC02,GAHC03,GAHC04"
    ),
) -> None:
    """Read court masters from NAPIX now and write them (never deleting; a court no longer listed is deactivated)."""
    from aslms.integration.napix.dc import NapixDistrictCourt
    from aslms.services import masters
    from aslms.services.napix_store import NapixRecorder
    from aslms.services.runner import open_hc

    if dry_run and not dc:
        raise typer.BadParameter("--dry-run goes with --dc")
    if dc and hc_case_types:
        raise typer.BadParameter("run --dc and --hc-case-types separately")
    if dry_run:
        with session_scope() as s:
            plan = masters.dc_plan(s)
        for key, value in plan.items():
            rprint(f"  {key:<36} {value}")
        return
    settings = get_settings()
    if not settings.napix_configured:
        raise typer.BadParameter("NAPIX is off or not configured")
    codes = [c.strip().upper() for c in (hc_case_types or "").split(",") if c.strip()]

    async def go() -> masters.MasterReport:
        client, hc = open_hc(settings)
        # every flush committed in a session of its own, so a failed call's row is written whatever happens to the
        # master writes (CLAUDE.md: every call is logged, failures recorded, never lost)
        rec = NapixRecorder(session_factory=get_sessionmaker())
        client.on_call = rec.on_call
        try:
            async with client:
                with session_scope() as s:

                    def commit() -> None:
                        rec.flush(s)
                        s.commit()

                    if dc:
                        rep = await masters.sync_dc_masters(
                            s, NapixDistrictCourt(client, settings.napix_dc_state_code), commit=commit
                        )
                    elif codes:
                        rep = masters.MasterReport()
                        for code in codes:
                            try:
                                await masters.sync_hc_case_types(s, hc, code, rep)
                            except NapixAuthError:
                                raise
                            except IntegrationError as exc:
                                rep.call_failed(f"{code} case types", exc)
                            commit()
                    else:
                        rep = await masters.sync_masters(s, hc)
        finally:
            rec.flush_apart(rec.session_factory)
        return rep

    try:
        rep = asyncio.run(go())
    except IntegrationError as exc:
        rprint(f"[red]stopped: {type(exc).__name__}: {str(exc)[:200]}[/red]")
        raise typer.Exit(2) from exc
    _print_report(rep)
    if rep.failed:
        rprint(f"[yellow]{rep.failed} call(s) failed and were skipped; run again to retry them[/yellow]")
        raise typer.Exit(1)


@courts_app.command("list")
def courts_list(
    level: str | None = typer.Option(None, "--level", help="hc, dc, sc, tribunal or other"),
    family: str | None = typer.Option(None, "--family", help="hc, dc or none"),
    q: str | None = typer.Option(None, "--q", help="words in the name, code or place"),
    inactive: bool = typer.Option(False, "--inactive", help="also inactive rows"),
) -> None:
    """Every court and forum held, with its code, family and counts of cases and case types."""
    with session_scope() as s:
        try:
            page = courts_admin.list_courts(
                s,
                level=level,
                family=family,
                q=q,
                active=None if inactive else True,
                limit=courts_admin.PAGE_MAX,
            )
            items, total = list(page["items"]), page["total"]
            while len(items) < total:
                more = courts_admin.list_courts(
                    s,
                    level=level,
                    family=family,
                    q=q,
                    active=None if inactive else True,
                    limit=courts_admin.PAGE_MAX,
                    offset=len(items),
                )["items"]
                if not more:
                    break
                items += more
        except courts_admin.CourtsError as exc:
            raise typer.BadParameter(f"{exc.code}: {exc}") from exc
    table = Table("code", "est_code", "level", "family", "name", "district", "active", "cases", "case types")
    for c in items:
        table.add_row(
            c["ref_code"],
            c["est_code"] or "",
            c["level"],
            c["family"] or "",
            c["name"],
            c["district"] or "",
            "yes" if c["is_active"] else "no",
            str(c["cases"]),
            str(c["case_types"]),
        )
    rprint(table)
    rprint(f"{len(items)} of {total}")
