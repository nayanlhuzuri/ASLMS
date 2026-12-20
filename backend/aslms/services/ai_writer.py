"""The `ai-writer` service (design `similar-and-summaries`, decisions 19 to 22 and 25; design
`summaries-no-court-wait`, decisions 1 to 3): one subject at a time, only when the Case Assistant is idle, never ahead
of a person's question; it never waits for the court work.

The loop: with summaries switched off or not in ollama mode, sleep 60 s; otherwise wait for the Assistant to be idle
(no question holds a slot, none was asked in `SUMMARY_IDLE_SECONDS`, no precedent note is being written), take the
next subject (`summary_queue`; a background subject whose case has a new order still being read, at most
`SUMMARY_WAIT_HOURS`, is left out by the queue's own queries; a person's request never is), gather, write through
the connector, check, store and audit, then repeat; with nothing to do, sleep 30 s. A Redis lock `aslms:ai:writer`
(5 minutes, renewed) keeps a second process or the CLI from writing at the same moment; a heartbeat
`aslms:ai:writer:alive` feeds System Health; one `job_runs` row `ai_writer` every 15 minutes with the counters
`written`, `withheld`, `skipped`, `yielded`, `failed`, `waiting`, `waiting_idle_s`, `model_s`, `model_unready`,
`queue` and the gauge `case_waiting`: the claimed cases held by the per-case wait at the row's time (design
`summaries-no-court-wait-followups`, decision 2).

A subject that answers `waiting` (an order summary whose order's present text has no current reading yet) is put
aside so the writer never spins on it: a person's request gets `not_before` 10 minutes on (the 5-minute reading job
takes new orders; changed texts are read again from 01:30), and the writer itself passes over that subject for 10
minutes (a request) or 1 hour (a background subject) before trying it again.

An order summary that answers `not_summarised` (its order no longer has a current judgment or final-order reading:
read again as interim, or its reading retired) leaves the queue for good: its `source_failures` row is resolved, a
request is `failed`, and the queue's order and rewrite steps offer only orders with such a reading, so it is never
handed back (counted under `skipped`).

A request left `running` by a writer stopped partway through a writing (a deploy's SIGKILL, a crash) is put back to
`waiting` by the next process that takes the lock fresh (`recover_running`), counting as an attempt.

A failed writing (`timeout`, `unavailable`, `invalid_reply`, `too_long`, `prompt_too_long`) goes to `source_failures`
(kind `ai_summary`) and is retried after 10 minutes, 1 hour, 6 hours, then daily; a request failing three times is
`failed`. An unreachable or loading model is not a failure. No NAPIX call and no row in the court fetch queue."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from aslms.domain.ops import JobRun, JobStatus
from aslms.integration.sourcetrace.connector import (
    SourceTraceError,
    SourceTraceProtocolError,
    SourceTraceUnavailable,
)
from aslms.services import cited_writing as cw
from aslms.services import model_gate, source_failures, summary_queue
from aslms.services import summaries as sm

log = logging.getLogger(__name__)

JOB = "ai_writer"
LOCK_KEY = "aslms:ai:writer"
LOCK_SECONDS = 300
ALIVE_KEY = "aslms:ai:writer:alive"
ALIVE_SECONDS = 3_600
RUN_EVERY_SECONDS = 900
OFF_SLEEP = 60.0
EMPTY_SLEEP = 30.0
BUSY_SLEEP = 5.0
UNREADY_SLEEP = 30.0
CANDIDATES = 20
WAITING_REQUEST_SECONDS = 600
WAITING_DEFER_SECONDS = 3_600


@dataclass
class Counters:
    written: int = 0
    withheld: int = 0
    skipped: int = 0
    yielded: int = 0
    failed: int = 0
    waiting: int = 0
    case_waiting: int = (
        0  # design summaries-no-court-wait-followups, decision 2: claimed cases held at the row's time
    )
    model_unready: int = 0
    waiting_idle_s: float = 0.0
    model_s: float = 0.0
    queue: int = 0

    def out(self) -> dict[str, Any]:
        d = asdict(self)
        d["waiting_idle_s"] = round(self.waiting_idle_s, 1)
        d["model_s"] = round(self.model_s, 1)
        return d


# ------------------------------------------------------------------------------------------------ Redis


def heartbeat(r: Any | None) -> None:
    if r is None:
        return
    try:
        r.set(ALIVE_KEY, datetime.now(UTC).isoformat(), ex=ALIVE_SECONDS)
    except Exception:  # noqa: BLE001
        log.debug("the writer's heartbeat could not be set")


def last_heartbeat(r: Any | None) -> datetime | None:
    if r is None:
        return None
    try:
        raw = r.get(ALIVE_KEY)
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.decode() if isinstance(raw, bytes) else raw)
    except ValueError:
        return None


def lock(r: Any | None, token: str) -> str | None:
    """Takes or renews the writer's lock: `fresh` when this call took it, `renewed` when the token already held it,
    `unkept` without Redis or when Redis fails (the version's unique index still allows one current row, and the
    writing goes ahead), None when another process holds it."""
    if r is None:
        return "unkept"
    try:
        if r.set(LOCK_KEY, token, nx=True, ex=LOCK_SECONDS):
            return "fresh"
        held = r.get(LOCK_KEY)
        held = held.decode() if isinstance(held, bytes) else held
        if held == token:
            r.expire(LOCK_KEY, LOCK_SECONDS)
            return "renewed"
        return None
    except Exception:  # noqa: BLE001
        log.warning("the writer's lock could not be checked; going ahead")
        return "unkept"


def take_lock(r: Any | None, token: str) -> bool:
    """Takes or renews the writer's lock (see `lock`)."""
    return lock(r, token) is not None


RECOVER_SQL = """
    UPDATE ai_requests SET attempts = attempts + 1, last_error = 'interrupted',
        state = CASE WHEN attempts + 1 >= :max THEN 'failed'::ai_request_state ELSE 'waiting'::ai_request_state END,
        done_at = CASE WHEN attempts + 1 >= :max THEN now() END,
        not_before = now()
    WHERE state = 'running'
"""


def recover_running(session_factory: sessionmaker) -> int:
    """Puts back every request left `running` by a writer that stopped partway through a writing (a deploy's
    SIGKILL, a crash), so no person's request is lost (review finding, 5 Dec 2026). Called only by the process that
    has just taken the writer's lock fresh, or by the service at its start without Redis: no writing is then under
    way anywhere. The interruption counts as an attempt, so a writing that kills its process every time ends
    `failed` after `REQUEST_ATTEMPTS` instead of looping; otherwise the request waits again at once."""
    with session_factory() as s, s.begin():
        n = s.execute(text(RECOVER_SQL), {"max": sm.REQUEST_ATTEMPTS}).rowcount or 0
    if n:
        log.warning("put back %d summary request(s) left running by a stopped writer", n)
    return n


async def _lock_and_recover(session_factory: sessionmaker, r: Any | None, token: str) -> bool:
    got = await asyncio.to_thread(lock, r, token)
    if got is None:
        return False
    if got == "fresh":
        await asyncio.to_thread(recover_running, session_factory)
    return True


def release_lock(r: Any | None, token: str) -> None:
    if r is None:
        return
    try:
        held = r.get(LOCK_KEY)
        held = held.decode() if isinstance(held, bytes) else held
        if held == token:
            r.delete(LOCK_KEY)
    except Exception:  # noqa: BLE001
        log.debug("the writer's lock could not be released")


# ------------------------------------------------------------------------------------------------ one subject


Handler = Callable[..., Awaitable[sm.WriteResult]]


async def _write_case(session_factory, writer, cfg, subj, *, model, digest, redis, poll) -> sm.WriteResult:
    return await sm.write(
        session_factory, writer, cfg, subj, model=model, model_digest=digest, redis=redis, poll=poll
    )


async def _write_order(session_factory, writer, cfg, subj, *, model, digest, redis, poll) -> sm.WriteResult:
    return await sm.write(
        session_factory, writer, cfg, subj, model=model, model_digest=digest, redis=redis, poll=poll
    )


# row 253 may add its kind and handler here (decision 33)
HANDLERS: dict[str, Handler] = {"case_summary": _write_case, "order_summary": _write_order}


def family_of(exc: BaseException) -> str | None:
    """The failure family of a writing error, or None when it is not a failure (yield, a loading model)."""
    from aslms.services.assistant_ollama import ModelLoading, ModelUnavailable

    if isinstance(exc, model_gate.Yielded | ModelLoading | ModelUnavailable):
        return None
    if isinstance(exc, cw.TooLong):
        return "too_long"
    if isinstance(exc, TimeoutError | asyncio.TimeoutError):
        return "timeout"
    if isinstance(exc, SourceTraceProtocolError):
        return str(exc.details.get("family") or "invalid_reply")
    if isinstance(exc, SourceTraceUnavailable):
        return "unavailable"
    if isinstance(exc, SourceTraceError):
        return "invalid_reply"
    return "error"


def _set_request(
    session_factory: sessionmaker, request_id: uuid.UUID | None, sql: str, **params: Any
) -> None:
    if request_id is None:
        return
    with session_factory() as s, s.begin():
        s.execute(text(sql), {"id": request_id, **params})


def _record_failure(session_factory: sessionmaker, subj: sm.Subject, family: str, exc: BaseException) -> None:
    with session_factory() as s, s.begin():
        source_failures.record(s, sm.FAILURE_KIND, subj.ref, f"{type(exc).__name__}: {exc}"[:500], family)
        if subj.request_id is not None:
            s.execute(
                text(
                    """
                    UPDATE ai_requests SET attempts = attempts + 1, last_error = :family,
                        state = CASE WHEN attempts + 1 >= :max THEN 'failed'::ai_request_state
                                     ELSE 'waiting'::ai_request_state END,
                        done_at = CASE WHEN attempts + 1 >= :max THEN now() END,
                        not_before = now() + make_interval(secs => CASE attempts + 1 WHEN 1 THEN 600
                                     WHEN 2 THEN 3600 WHEN 3 THEN 21600 ELSE 86400 END)
                    WHERE id = :id AND state IN ('waiting', 'running')
                    """
                ),
                {"id": subj.request_id, "family": family[:40], "max": sm.REQUEST_ATTEMPTS},
            )


def _model_name(writer: Any) -> tuple[str, str | None]:
    model = str(getattr(writer, "model", "unknown"))
    digest = None
    state = getattr(writer, "model_state", None)
    if callable(state):
        try:
            digest = getattr(state(), "digest", None)
        except Exception:  # noqa: BLE001
            digest = None
    return model, digest


async def write_one(
    cfg: Any,
    session_factory: sessionmaker,
    writer: Any,
    subj: sm.Subject,
    counters: Counters,
    *,
    redis: Any | None = None,
    poll: float = model_gate.POLL_SECONDS,
) -> str:
    """One subject through its handler, with the request's state, the counters and the failure record. Returns
    what happened: written, withheld, skipped, not_summarised, waiting, superseded, yielded, model_unready or
    failed. On `waiting` a
    request's `not_before` moves on `WAITING_REQUEST_SECONDS`."""
    _set_request(session_factory, subj.request_id, "UPDATE ai_requests SET state = 'running' WHERE id = :id "
                 "AND state = 'waiting'")  # fmt: skip
    model, digest = await asyncio.to_thread(_model_name, writer)
    started = time.monotonic()
    back_to_waiting = "UPDATE ai_requests SET state = 'waiting' WHERE id = :id AND state = 'running'"
    try:
        result = await HANDLERS[subj.kind](
            session_factory, writer, cfg, subj, model=model, digest=digest, redis=redis, poll=poll
        )
    except sm.NotSummarised:
        # the order is no longer a judgment or final order (read again as interim, or its reading retired): it leaves
        # the queue for good. Its failure record is resolved so the failures step stops handing it back, and the
        # queue's order and rewrite steps offer only orders with a current judgment or final-order reading, so the
        # writer never spins on it (not put aside in memory: that would hold back a person's later request for it).
        counters.skipped += 1
        with session_factory() as s, s.begin():
            source_failures.resolve(s, sm.FAILURE_KIND, subj.ref)
        _set_request(session_factory, subj.request_id, "UPDATE ai_requests SET state = 'failed', done_at = now(), "
                     "last_error = 'not_summarised' WHERE id = :id AND state IN ('waiting', 'running')")  # fmt: skip
        return "not_summarised"
    except sm.Superseded:
        # another writing changed the current version meanwhile: the next turn sees it (skipped or written again)
        _set_request(session_factory, subj.request_id, back_to_waiting)
        return "superseded"
    except Exception as exc:  # noqa: BLE001 - every writing error is classified; none is lost
        counters.model_s += time.monotonic() - started
        family = family_of(exc)
        _set_request(session_factory, subj.request_id, back_to_waiting)
        if isinstance(exc, model_gate.Yielded):
            counters.yielded += 1
            log.info("summary writing yielded to a person's question (%s)", subj.kind)
            return "yielded"
        if family is None:
            counters.model_unready += 1
            return "model_unready"
        counters.failed += 1
        log.warning("summary writing failed (%s): %s", subj.kind, family)
        _record_failure(session_factory, subj, family, exc)
        return "failed"
    counters.model_s += time.monotonic() - started
    if result.status == "skipped":
        counters.skipped += 1
        with session_factory() as s, s.begin():
            source_failures.resolve(s, sm.FAILURE_KIND, subj.ref)
            if subj.request_id is not None:
                s.execute(
                    text(
                        "UPDATE ai_requests SET state = 'done', done_at = now(), summary_id = :sid "
                        "WHERE id = :id AND state IN ('waiting', 'running')"
                    ),
                    {"id": subj.request_id, "sid": result.summary_id},
                )
        return "skipped"
    if result.status == "waiting":
        counters.waiting += 1
        _set_request(
            session_factory,
            subj.request_id,
            "UPDATE ai_requests SET state = 'waiting', not_before = now() + make_interval(secs => :secs) "
            "WHERE id = :id AND state = 'running'",
            secs=WAITING_REQUEST_SECONDS,
        )
        return "waiting"
    if result.status == "withheld":
        counters.withheld += 1
    else:
        counters.written += 1
    return result.status


def defer(deferred: dict[str, float] | None, subj: sm.Subject) -> None:
    """Puts a subject that answered `waiting` aside: 10 minutes for a person's request (its `not_before` moved on
    too), 1 hour for a background subject."""
    if deferred is None:
        return
    secs = WAITING_REQUEST_SECONDS if subj.request_id is not None else WAITING_DEFER_SECONDS
    deferred[subj.ref] = time.monotonic() + secs


def pick(
    cfg: Any,
    session_factory: sessionmaker,
    deferred: dict[str, float] | None = None,
    counters: Counters | None = None,
) -> sm.Subject | None:
    """The first subject in the queue's order that is not put aside after a `waiting` answer. A background subject
    whose case has a new order still being read is left out by the queue's own queries (design
    `summaries-no-court-wait-followups`, decision 1), so a held case never fills the window; a person's request is
    never held by that wait. Only when the Case Assistant is idle (the caller's check); never waits for the court
    work. None when nothing is due. `counters` is kept for the signature (`case_waiting` is now the job row's
    gauge)."""
    del counters
    aside: dict[str, float] = {}
    if deferred is not None:
        now = time.monotonic()
        for ref in [k for k, until in deferred.items() if until <= now]:
            del deferred[ref]
        aside = deferred
    with session_factory() as s:
        for subj in summary_queue.next_subjects(s, cfg, limit=CANDIDATES + len(aside)):
            if subj.ref in aside:
                continue
            return subj
    return None


async def step(
    cfg: Any,
    session_factory: sessionmaker,
    writer: Any,
    counters: Counters,
    *,
    redis: Any | None,
    token: str,
    poll: float = model_gate.POLL_SECONDS,
    deferred: dict[str, float] | None = None,
) -> tuple[str, float]:
    """One turn of the loop: what happened and how long to sleep. `deferred` holds the subjects put aside after a
    `waiting` answer (the loop keeps it between turns)."""
    if not sm.enabled(cfg) or writer is None:
        return "off", OFF_SLEEP
    if not await asyncio.to_thread(model_gate.assistant_idle, redis, float(cfg.summary_idle_seconds)):
        counters.waiting_idle_s += BUSY_SLEEP
        return "assistant_busy", BUSY_SLEEP
    if not await _lock_and_recover(session_factory, redis, token):
        return "locked", BUSY_SLEEP
    subj = await asyncio.to_thread(pick, cfg, session_factory, deferred, counters)
    if subj is None:
        return "nothing", EMPTY_SLEEP
    what = await write_one(cfg, session_factory, writer, subj, counters, redis=redis, poll=poll)
    if what == "waiting":
        defer(deferred, subj)
    if what == "model_unready":
        return what, UNREADY_SLEEP
    return what, 0.0


def _job_row(
    session_factory: sessionmaker, started: datetime, counters: Counters, *, wait_hours: int = 24
) -> None:
    """The 15-minute `job_runs` row: the turn counters, `queue` (the due counts) and the gauge `case_waiting` (the
    claimed cases held now by the per-case wait; design `summaries-no-court-wait-followups`, decision 2)."""
    with session_factory() as s, s.begin():
        try:
            # a savepoint (row 329 review advisory 2): a count that fails (a statement timeout during the nightly
            # refresh) rolls back only itself, so the row below is still written and the writer keeps running
            with s.begin_nested():
                counters.queue = sum(summary_queue.due_counts(s).values())
                counters.case_waiting = summary_queue.held_count(s, wait_hours)
        except Exception:  # noqa: BLE001
            counters.queue = -1
            counters.case_waiting = -1
        s.add(
            JobRun(
                job=JOB,
                started_at=started,
                finished_at=datetime.now(UTC),
                status=JobStatus.PARTIAL if counters.failed else JobStatus.SUCCEEDED,
                counters=counters.out(),
            )
        )


def run(
    cfg: Any,
    session_factory: sessionmaker,
    *,
    writer: Any | None = None,
    redis: Any | None = None,
    stop: threading.Event | None = None,
    max_steps: int | None = None,
    sleep: Callable[[float], None] | None = None,
) -> Counters:
    """The service's loop (`aslms ai-writer run`)."""
    from aslms.services.assistant_ollama import get_connector

    stop = stop or threading.Event()
    token = uuid.uuid4().hex
    counters = Counters()
    deferred: dict[str, float] = {}
    started = datetime.now(UTC)
    last_row = time.monotonic()
    steps = 0
    wait = sleep or (lambda s: stop.wait(s))
    loop = asyncio.new_event_loop()
    if redis is None:
        # without Redis no lock is kept, so the start is the one moment no writing of this service is under way
        try:
            recover_running(session_factory)
        except Exception:  # noqa: BLE001
            log.exception("the requests left running could not be put back")
    try:
        while not stop.is_set():
            heartbeat(redis)
            conn = writer
            if conn is None and sm.enabled(cfg):
                conn = get_connector(cfg, session_factory)
            try:
                what, pause = loop.run_until_complete(
                    step(cfg, session_factory, conn, counters, redis=redis, token=token, deferred=deferred)
                )
            except Exception:  # noqa: BLE001 - the loop never stops on one error
                log.exception("the summary writer's turn failed")
                what, pause = "error", EMPTY_SLEEP
            if what in ("nothing", "off"):
                release_lock(redis, token)
            steps += 1
            if time.monotonic() - last_row >= RUN_EVERY_SECONDS:
                _job_row(
                    session_factory, started, counters, wait_hours=int(getattr(cfg, "summary_wait_hours", 24))
                )
                counters, started, last_row = Counters(), datetime.now(UTC), time.monotonic()
            if max_steps is not None and steps >= max_steps:
                break
            if pause:
                wait(pause)
    finally:
        release_lock(redis, token)
        loop.close()
    return counters


async def write_now(
    cfg: Any,
    session_factory: sessionmaker,
    writer: Any,
    subj: sm.Subject,
    *,
    redis: Any | None = None,
) -> str:
    """`aslms summaries write`: one subject now, through the same lock as the writer and the Assistant idle check,
    without yielding the queue's order. Treated as a request (design `summaries-no-court-wait`, decision 5): no court
    gate and no per-case wait; an order still being read is left out as `not_read_yet`."""
    token = uuid.uuid4().hex
    if not await _lock_and_recover(session_factory, redis, token):
        return "locked"
    try:
        if not await asyncio.to_thread(model_gate.assistant_idle, redis, 0):
            return "assistant_busy"
        return await write_one(cfg, session_factory, writer, subj, Counters(), redis=redis)
    finally:
        release_lock(redis, token)


__all__ = [
    "HANDLERS",
    "Counters",
    "defer",
    "family_of",
    "last_heartbeat",
    "lock",
    "pick",
    "recover_running",
    "run",
    "step",
    "write_now",
    "write_one",
]
