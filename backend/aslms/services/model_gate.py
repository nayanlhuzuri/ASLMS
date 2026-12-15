"""People first at the local model (design `similar-and-summaries`, decisions 20 and 33; shared with row 253).

- **The asking registry.** Every assistant slot in every api process sets its own member in the Redis sorted set
  `aslms:assistant:asking` (score: its expiry, renewed while it holds the slot) and removes only its own member on
  release, so one slot's release never clears another's (row 277, point 12). "Busy" means a member that has not
  expired. `aslms:assistant:recent` holds the time of the last slot taken or released.
- **`assistant_idle(redis, seconds)`**: no member holds a slot and none was taken or released in the last `seconds`.
- **`court_idle(session, case_id)`**: the owner's answer to open question 1 (26 Nov 2026, (a)): no person's court
  request is running or waiting (`request` lane), no time-critical daily work is running or due (`daily` lane at
  priority 50 or ahead), and the case's own orders have their text and their reading. The backdated load, the nightly
  routine refresh and the order PDF downloads do not hold it back.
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
DAILY_PRIORITY_MAX = (
    50  # cause lists, rechecks, status checks and hearing follow-ups run at 50 or ahead (lower)
)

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


# ------------------------------------------------------------------------------------------------ the court work

# open question 1, answer (a): one indexed query on `fetch_queue` and, for a case, its orders and readings
COURT_BUSY_SQL = """
    SELECT EXISTS (
        SELECT 1 FROM fetch_queue q
        WHERE (q.status = 'running' OR (q.status = 'pending' AND (q.not_before IS NULL OR q.not_before <= now())))
          AND (q.lane = 'request' OR (q.lane = 'daily' AND q.priority <= :daily_max))
    )
"""
CASE_WAITING_SQL = """
    SELECT EXISTS (
        SELECT 1 FROM orders o
        LEFT JOIN documents d ON d.id = o.document_id
        LEFT JOIN document_text t ON t.document_id = o.document_id
        WHERE o.case_id = :case_id
          AND (o.document_id IS NULL OR d.text_status::text = 'pending'
               OR (t.document_id IS NOT NULL AND btrim(coalesce(t.full_text, '')) <> ''
                   AND NOT EXISTS (SELECT 1 FROM order_sections s
                                   WHERE s.order_id = o.id AND s.replaced_at IS NULL)))
          AND o.created_at > now() - make_interval(hours => :wait_hours)
    )
"""


def court_idle(session: Session, case_id: uuid.UUID | None = None, *, wait_hours: int = 24) -> bool:
    """Decision 20 as the owner answered (open question 1 (a)). With `case_id`, also: none of the case's orders that
    arrived in the last `wait_hours` (`SUMMARY_WAIT_HOURS`) is still waiting for its PDF, its text or its reading."""
    if session.scalar(text(COURT_BUSY_SQL), {"daily_max": DAILY_PRIORITY_MAX}):
        return False
    if case_id is not None and session.scalar(
        text(CASE_WAITING_SQL), {"case_id": case_id, "wait_hours": int(wait_hours)}
    ):
        return False
    return True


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
    "PERSON_WRITING_KEY",
    "RECENT_KEY",
    "Yielded",
    "assistant_idle",
    "busy",
    "clear_person_writing",
    "court_idle",
    "person_writing",
    "recent",
    "release",
    "run_yielding",
    "set_person_writing",
    "take",
]
