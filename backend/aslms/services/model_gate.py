"""People first at the local model (design `similar-and-summaries`, decisions 20 and 33; shared with row 253).

- **The asking registry.** Every assistant slot in every api process sets its own member in the Redis sorted set
  `aslms:assistant:asking` (score: its expiry, renewed while it holds the slot) and removes only its own member on
  release, so one slot's release never clears another's (row 277, point 12). "Busy" means a member that has not
  expired. `aslms:assistant:recent` holds the time of the last slot taken or released.
- **`assistant_idle(redis, seconds)`**: no member holds a slot and none was taken or released in the last `seconds`.
- **`case_held_sql(case_expr)`**: the SQL fragment true while one of the case's own orders that arrived in the last
  `:wait_hours` (`SUMMARY_WAIT_HOURS`) still waits for its PDF, its text or its reading (`ORDER_WAITING_SQL`, shared
  with `summary_sources`). The queue's background steps leave such a case out in their own queries, before `LIMIT`
  (design `summaries-no-court-wait`, decision 3; design `summaries-no-court-wait-followups`, decision 1), so a held
  case never fills the writer's window; a person's request is never held by it. `case_waiting(session, case_id,
  wait_hours=...)` asks the same of one case. The court work itself (the fetch queue's lanes) never holds the writer
  back: summaries run beside it (row 326, owner 18 Dec 2026).
- **`run_yielding(coro, redis)`**: runs a background model call and cancels it (closing the HTTP request, so Ollama
  stops generating) as soon as a person's question holds a slot; raises `Yielded`.

Redis is a courtesy: when it is missing or down, nothing waits and nothing is refused. Every Redis call is short (2 s
socket timeout) and made off the event loop by the async callers (`asyncio.to_thread`)."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable
from typing import Any, TypeVar

from sqlalchemy import text
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

ASKING_KEY = "aslms:assistant:asking"
RECENT_KEY = "aslms:assistant:recent"
ASKING_SECONDS = 30
# design precedent-notes, decision 15: set (60 s, renewed) while a person's precedent note is being written; background
# summaries pause on it and a summary under way yields to it. The embedding job does not pause for it.
PERSON_WRITING_KEY = "aslms:research:person_writing"
PERSON_WRITING_SECONDS = 60
POLL_SECONDS = 0.5

T = TypeVar("T")


class Yielded(RuntimeError):
    """A person's question took an assistant slot while a background model call ran; the call was cancelled."""


# ------------------------------------------------------------------------------------------------ the registry


def _now() -> float:
    return time.time()


def _fix_type(r: Any) -> None:
    """A deploy may leave the old single string key behind for a moment: replace it with the registry."""
    try:
        if r.type(ASKING_KEY) not in (b"zset", "zset", b"none", "none"):
            r.delete(ASKING_KEY)
    except Exception:  # noqa: BLE001
        log.debug("the asking registry's type could not be checked")


def take(r: Any | None, token: str | None = None, *, seconds: int = ASKING_SECONDS) -> str | None:
    """Sets (or renews, with `token`) this slot's member, expiring in `seconds`; marks the time. Returns the token,
    or None without Redis."""
    if r is None:
        return token
    token = token or uuid.uuid4().hex
    now = _now()
    for attempt in (1, 2):
        try:
            r.zadd(ASKING_KEY, {token: now + seconds})
            r.expire(ASKING_KEY, seconds * 4)
            r.set(RECENT_KEY, repr(now), ex=3600)
            return token
        except Exception as exc:  # noqa: BLE001 - the flag is a courtesy, never a refusal
            if attempt == 1 and "WRONGTYPE" in str(exc).upper():
                _fix_type(r)
                continue
            log.debug("the asking registry could not be set")
            return token
    return token


def release(r: Any | None, token: str | None) -> None:
    """Removes only this slot's member and marks the time."""
    if r is None or not token:
        return
    try:
        r.zrem(ASKING_KEY, token)
        r.set(RECENT_KEY, repr(_now()), ex=3600)
    except Exception:  # noqa: BLE001
        log.debug("the asking registry could not be cleared")


def busy(r: Any | None) -> bool:
    """A member that has not expired holds a slot. False without Redis or when Redis cannot answer."""
    if r is None:
        return False
    try:
        now = _now()
        r.zremrangebyscore(ASKING_KEY, "-inf", now)
        return int(r.zcount(ASKING_KEY, now, "+inf") or 0) > 0
    except Exception as exc:  # noqa: BLE001
        if "WRONGTYPE" in str(exc).upper():  # the old single key: someone is asking
            return True
        return False


def recent(r: Any | None, seconds: float) -> bool:
    """A slot was taken or released in the last `seconds`."""
    if r is None:
        return False
    try:
        raw = r.get(RECENT_KEY)
    except Exception:  # noqa: BLE001
        return False
    if raw is None:
        return False
    try:
        last = float(raw.decode() if isinstance(raw, bytes) else raw)
    except ValueError:
        return False
    return _now() - last < float(seconds)


def set_person_writing(r: Any | None, *, seconds: int = PERSON_WRITING_SECONDS) -> None:
    """Design `precedent-notes`, decision 15: a person's precedent note is being written (renewed by the runner)."""
    if r is None:
        return
    try:
        r.set(PERSON_WRITING_KEY, repr(_now()), ex=int(seconds))
    except Exception:  # noqa: BLE001 - the flag is a courtesy, never a refusal
        log.debug("the person-writing flag could not be set")


def clear_person_writing(r: Any | None) -> None:
    if r is None:
        return
    try:
        r.delete(PERSON_WRITING_KEY)
    except Exception:  # noqa: BLE001
        log.debug("the person-writing flag could not be cleared")


def person_writing(r: Any | None) -> bool:
    """A person's precedent note is being written. False without Redis or when Redis cannot answer."""
    if r is None:
        return False
    try:
        return r.get(PERSON_WRITING_KEY) is not None
    except Exception:  # noqa: BLE001
        return False


def assistant_idle(r: Any | None, seconds: float) -> bool:
    """Decision 20: no question holds a slot in any api process and none was taken or released in `seconds`; and
    (design `precedent-notes`, decision 15) no person's precedent note is being written."""
    return not busy(r) and not recent(r, seconds) and not person_writing(r)


# ------------------------------------------------------------------------------------------------ a case's new orders

# design `summaries-no-court-wait`, decisions 3 and 4: one order (alias `o`) that arrived in the last `:wait_hours` and
# still has no document, a pending text, or a non-empty text with no current reading. Self-contained over `o`, so the
# writer's case test and the sources query (`summary_sources`, reason `not_read_yet`) read the same definition.
ORDER_WAITING_SQL = """
    o.created_at > now() - make_interval(hours => :wait_hours)
    AND (o.document_id IS NULL
         OR EXISTS (SELECT 1 FROM documents wd WHERE wd.id = o.document_id AND wd.text_status::text = 'pending')
         OR EXISTS (SELECT 1 FROM document_text wt
                    WHERE wt.document_id = o.document_id AND btrim(coalesce(wt.full_text, '')) <> ''
                      AND NOT EXISTS (SELECT 1 FROM order_sections ws
                                      WHERE ws.order_id = o.id AND ws.replaced_at IS NULL)))
"""


def case_held_sql(case_expr: str) -> str:
    """Design `summaries-no-court-wait-followups`, decision 1: true while the case `case_expr` (an SQL expression of
    the outer query, never one over an alias `o`) has an order still waiting (`ORDER_WAITING_SQL`, bound to
    `:wait_hours`). Uses `ix_orders_case_id`."""
    return f"EXISTS (SELECT 1 FROM orders o WHERE o.case_id = {case_expr} AND ({ORDER_WAITING_SQL}))"


CASE_WAITING_SQL = f"SELECT {case_held_sql(':case_id')}"


def case_waiting(session: Session, case_id: uuid.UUID, *, wait_hours: int) -> bool:
    """Decision 3: one of the case's orders that arrived in the last `wait_hours` (`SUMMARY_WAIT_HOURS`) is still
    waiting for its PDF, its text or its reading (`case_held_sql` for one case; the queue applies the same fragment in
    its own queries)."""
    return bool(session.scalar(text(CASE_WAITING_SQL), {"case_id": case_id, "wait_hours": int(wait_hours)}))


# ------------------------------------------------------------------------------------------------ yielding


def _people_first(r: Any | None) -> bool:
    return busy(r) or person_writing(r)


async def run_yielding(coro: Awaitable[T], r: Any | None, *, poll: float = POLL_SECONDS) -> T:
    """Runs `coro`; every `poll` seconds checks the registry, and when a question holds a slot or a person's precedent
    note is being written (design `precedent-notes`, decision 15) cancels the call (an httpx request closed mid-way
    makes Ollama stop generating) and raises `Yielded`."""
    task = asyncio.ensure_future(coro)
    try:
        while True:
            done, _pending = await asyncio.wait({task}, timeout=poll)
            if done:
                return task.result()
            if await asyncio.to_thread(_people_first, r):
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001 - the cancelled call's end is not used
                    pass
                raise Yielded("a person's question took the model")
    finally:
        if not task.done():
            task.cancel()


__all__ = [
    "ASKING_KEY",
    "CASE_WAITING_SQL",
    "ORDER_WAITING_SQL",
    "PERSON_WRITING_KEY",
    "RECENT_KEY",
    "Yielded",
    "assistant_idle",
    "busy",
    "case_held_sql",
    "case_waiting",
    "clear_person_writing",
    "person_writing",
    "recent",
    "release",
    "run_yielding",
    "set_person_writing",
    "take",
]
