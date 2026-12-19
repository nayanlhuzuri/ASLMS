"""`aslms ai-writer run` (design `similar-and-summaries`, decision 25): the Compose service `ai-writer`'s loop. One
subject at a time, only while no question is being answered; it never waits for the court work (design
`summaries-no-court-wait`, decision 1) and sleeps while summaries are off. No NAPIX call."""

from __future__ import annotations

import signal
import threading

import typer
from rich import print as rprint

from aslms.core.config import get_settings
from aslms.db.session import get_sessionmaker
from aslms.services import ai_writer
from aslms.services import research_embed as remb

ai_writer_app = typer.Typer(no_args_is_help=True, help="The summary writer's loop")


@ai_writer_app.command("run")
def run(
    max_steps: int | None = typer.Option(None, "--max-steps", min=1, help="stop after this many turns"),
) -> None:
    """Run the writer until stopped (SIGTERM or SIGINT)."""
    cfg = get_settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except (ValueError, OSError):  # not the main thread, or a signal the platform lacks
            pass
    counters = ai_writer.run(
        cfg, get_sessionmaker(), redis=remb.redis_client(cfg), stop=stop, max_steps=max_steps
    )
    rprint(counters.out())
