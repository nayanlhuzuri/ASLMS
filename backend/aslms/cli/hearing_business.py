"""`aslms hearing-business status`: the Show Business asks of new hearings (design `show-business-new-hearings`,
decision 13): the checks waiting, the hearings the court recorded and those it did not in the last 7 and 30 days, and
the asks per ended check. Reads only; no audit row. The 21:30 job itself is `aslms daily-cycle hearing-business`."""

from __future__ import annotations

import typer
from rich import print as rprint

from aslms.core.config import get_settings
from aslms.db.session import session_scope
from aslms.services import hearing_business

hearing_business_app = typer.Typer(no_args_is_help=True, help="What happened at each new hearing: status")


@hearing_business_app.command("status")
def status() -> None:
    """Waiting, recorded and not-recorded counts of the last 7 and 30 days, and the asks per check."""
    settings = get_settings()
    with session_scope() as s:
        c = hearing_business.counts(s)
        s.rollback()
    start = settings.hearing_business_from
    rprint(f"asking from: {start.isoformat() if start else 'off (HEARING_BUSINESS_FROM is empty)'}")
    rprint(f"waiting: {c['waiting']}")
    rprint(f"last 7 days: {c['given_7d']} recorded by the court, {c['not_given_7d']} not recorded")
    rprint(f"last 30 days: {c['given_30d']} recorded by the court, {c['not_given_30d']} not recorded")
    asks = c["asks_per_check"]
    rprint(f"asks per ended check (30 days): {asks if asks is not None else '-'}")
