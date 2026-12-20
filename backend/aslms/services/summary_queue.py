"""Which subject the writer takes next (design `similar-and-summaries`, decision 19). Reads `ai_requests`,
`case_ownership`, `case_summaries`, `orders`, `order_sections`, `source_failures` and `job_runs`; never gathers text
and never passes any to the model (a unit test checks it).

The writer's order, one at a time:
1. people's requests (`ai_requests` waiting and due), oldest first;
2. subjects whose writing failed and whose back-off (10 minutes, 1 hour, 6 hours, then daily) has passed;
3. claimed cases whose summary is out of date (the orders' fingerprint differs, or the current version was withheld
   under an older prompt version: design `summaries-no-court-wait`, decision 12, offered as a `rewrite` when the
   fingerprint is unchanged), newest order first;
4. claimed cases with no summary, next hearing soonest first (none last), then the latest claim first;
5. with `SUMMARY_ORDER_BACKGROUND`, the judgments, then final orders, of claimed cases with no current order summary
   (or one whose order's reading changed, or one withheld under an older prompt version), newest first;
6. after `aslms summaries rewrite`, the current versions written before its cut-off, in its scope.

Steps 2 to 6 leave out, in their own queries and so before `LIMIT`, a subject whose case has a new order still being
read (`model_gate.case_held_sql`, at most `SUMMARY_WAIT_HOURS`; design `summaries-no-court-wait-followups`, decision
1): a held case never fills the writer's window. People's requests are never held. `held_count` is the number of
claimed cases held now, the `case_waiting` gauge of the writer's `job_runs` row (decision 2).

A change in Case Details alone is refreshed when someone opens the summary (the portal's request; Deviations)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from aslms.services.model_gate import case_held_sql
from aslms.services.summaries import FAILURE_KIND, REWRITE_JOB, SUMMARY_PROMPT_VERSION, Subject

ORDERS_DIGEST_SQL = (
    "encode(sha256(convert_to(coalesce(string_agg(o.id::text || ':' || coalesce(s.text_sha256, 'none'), '|' "
    "ORDER BY o.id), ''), 'UTF8')), 'hex')"
)
ORDER_FP_SQL = (
    "encode(sha256(convert_to(o.id::text || ':' || s.id::text || ':' || s.text_sha256 || ':' || s.pdf_sha256, "
    "'UTF8')), 'hex')"
)
BACKOFF_SQL = (
    "CASE WHEN f.attempts <= 1 THEN interval '10 minutes' WHEN f.attempts = 2 THEN interval '1 hour' "
    "WHEN f.attempts = 3 THEN interval '6 hours' ELSE interval '1 day' END"
)
# decision 12 of `summaries-no-court-wait`: a withheld current version written under an older prompt version
STALE_WITHHELD_SQL = "(cs.outcome = 'withheld' AND cs.prompt_version < :prompt_version)"
CLAIMED_CTE = (
    "claimed AS (SELECT k.case_id, k.claimed_at FROM case_ownership k WHERE k.status = 'active' "
    "AND k.role = 'primary')"
)


def _no_pending_failure(ref_sql: str) -> str:
    return (
        f"NOT EXISTS (SELECT 1 FROM source_failures f WHERE f.kind = '{FAILURE_KIND}' AND f.ref = {ref_sql} "
        f"AND f.resolved_at IS NULL AND f.last_seen > now() - ({BACKOFF_SQL}))"
    )


REQUESTS_SQL = """
    SELECT r.id, r.kind::text AS kind, r.case_id, r.order_id FROM ai_requests r
    WHERE r.state = 'waiting' AND r.not_before <= now()
    ORDER BY r.created_at LIMIT :n
"""
# decision 1 of `summaries-no-court-wait-followups`: the case of a failure's ref (`case:<id>`, or the order's case for
# `order:<id>`), by a guarded cast so a malformed ref is simply not matched
_UUID_RX = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
FAILURE_CASE_SQL = (
    f"CASE WHEN f.ref ~ '^case:{_UUID_RX}$' THEN CAST(substr(f.ref, 6) AS uuid) "
    f"WHEN f.ref ~ '^order:{_UUID_RX}$' THEN (SELECT fo.case_id FROM orders fo "
    "WHERE fo.id = CAST(substr(f.ref, 7) AS uuid)) END"
)
FAILURES_SQL = f"""
    SELECT f.ref FROM source_failures f
    CROSS JOIN LATERAL (SELECT {FAILURE_CASE_SQL} AS case_id) fc
    WHERE f.kind = '{FAILURE_KIND}' AND f.resolved_at IS NULL AND f.last_seen <= now() - ({BACKOFF_SQL})
      AND NOT {case_held_sql("fc.case_id")}
    ORDER BY f.last_seen LIMIT :n
"""
OUT_OF_DATE_SQL = f"""
    WITH {CLAIMED_CTE}
    SELECT cs.case_id, (x.digest = cs.orders_sha256) AS same_orders FROM case_summaries cs
    JOIN claimed c ON c.case_id = cs.case_id
    JOIN LATERAL (
        SELECT {ORDERS_DIGEST_SQL} AS digest, max(o.created_at) AS newest
        FROM orders o LEFT JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL
        WHERE o.case_id = cs.case_id
    ) x ON true
    WHERE cs.subject = 'case' AND cs.superseded_at IS NULL
      AND (x.digest <> cs.orders_sha256 OR {STALE_WITHHELD_SQL})
      AND {_no_pending_failure("'case:' || cs.case_id::text")}
      AND NOT {case_held_sql("cs.case_id")}
    ORDER BY x.newest DESC NULLS LAST LIMIT :n
"""
NONE_SQL = f"""
    WITH {CLAIMED_CTE}
    SELECT c.case_id FROM claimed c JOIN cases k ON k.id = c.case_id
    WHERE k.merged_into_case_id IS NULL
      AND NOT EXISTS (SELECT 1 FROM case_summaries cs WHERE cs.subject = 'case' AND cs.case_id = c.case_id)
      AND {_no_pending_failure("'case:' || c.case_id::text")}
      AND NOT {case_held_sql("c.case_id")}
    ORDER BY (CASE WHEN k.next_hearing_on >= current_date THEN k.next_hearing_on END) ASC NULLS LAST,
             c.claimed_at DESC
    LIMIT :n
"""
ORDERS_SQL = f"""
    WITH {CLAIMED_CTE}
    SELECT o.id AS order_id, o.case_id, (cs.id IS NOT NULL AND cs.orders_sha256 = {ORDER_FP_SQL}) AS same_order
    FROM claimed c
    JOIN orders o ON o.case_id = c.case_id
    JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL
    LEFT JOIN case_summaries cs ON cs.subject = 'order' AND cs.order_id = o.id AND cs.superseded_at IS NULL
    WHERE s.form IN ('judgment', 'final')
      AND (cs.id IS NULL OR cs.orders_sha256 <> {ORDER_FP_SQL} OR {STALE_WITHHELD_SQL})
      AND {_no_pending_failure("'order:' || o.id::text")}
      AND NOT {case_held_sql("c.case_id")}
    ORDER BY (s.form = 'judgment') DESC, o.order_date DESC, o.id
    LIMIT :n
"""
REWRITE_SQL = f"""
    SELECT cs.subject::text AS subject, cs.case_id, cs.order_id FROM case_summaries cs
    WHERE cs.superseded_at IS NULL AND cs.created_at < :cutoff
      AND (:scope = 'all' OR EXISTS (SELECT 1 FROM case_ownership k WHERE k.case_id = cs.case_id
                                     AND k.status = 'active' AND k.role = 'primary'))
      AND (cs.subject = 'case' OR EXISTS (SELECT 1 FROM order_sections s WHERE s.order_id = cs.order_id
                                          AND s.replaced_at IS NULL AND s.form IN ('judgment', 'final')))
      AND {_no_pending_failure("cs.subject::text || ':' || coalesce(cs.order_id, cs.case_id)::text")}
      AND NOT {case_held_sql("cs.case_id")}
    ORDER BY cs.created_at LIMIT :n
"""


def _rewrite_cut(session: Session) -> tuple[Any, str] | None:
    row = session.execute(
        text("SELECT started_at, counters FROM job_runs WHERE job = :job ORDER BY started_at DESC LIMIT 1"),
        {"job": REWRITE_JOB},
    ).first()
    if row is None:
        return None
    return row.started_at, str((row.counters or {}).get("scope") or "claimed")


def _from_ref(session: Session, ref: str) -> Subject | None:
    kind, _, raw = ref.partition(":")
    try:
        ident = uuid.UUID(raw)
    except ValueError:
        return None
    if kind == "case":
        return Subject("case", ident)
    if kind == "order":
        case_id = session.scalar(text("SELECT case_id FROM orders WHERE id = :id"), {"id": ident})
        return Subject("order", case_id, ident) if case_id else None
    return None


def _wait_hours(cfg: Any) -> int:
    return int(getattr(cfg, "summary_wait_hours", 24))


def next_subjects(session: Session, cfg: Any, *, limit: int = 20) -> list[Subject]:
    """Up to `limit` subjects in decision 19's order; the writer takes the first not put aside after a `waiting`
    answer. A held case (a new order still being read) is left out of the background steps by the queries themselves
    (design `summaries-no-court-wait-followups`, decision 1), and the court work is never waited for."""
    out: list[Subject] = []
    seen: set[str] = set()

    def add(s: Subject | None) -> bool:
        if s is not None and s.ref not in seen:
            seen.add(s.ref)
            out.append(s)
        return len(out) >= limit

    for r in session.execute(text(REQUESTS_SQL), {"n": limit}).all():
        subject = "order" if r.kind == "order_summary" else "case"
        if add(Subject(subject, r.case_id, r.order_id, request_id=r.id)):
            return out
    wait = {"wait_hours": _wait_hours(cfg)}
    for (ref,) in session.execute(text(FAILURES_SQL), {"n": limit, **wait}).all():
        if add(_from_ref(session, ref)):
            return out
    pv = {"prompt_version": SUMMARY_PROMPT_VERSION, **wait}
    for r in session.execute(text(OUT_OF_DATE_SQL), {"n": limit, **pv}).all():
        # a stale withheld version whose orders are unchanged is written again as a `rewrite` (decision 12)
        if add(Subject("case", r.case_id, trigger="rewrite" if r.same_orders else None)):
            return out
    for (case_id,) in session.execute(text(NONE_SQL), {"n": limit, **wait}).all():
        if add(Subject("case", case_id)):
            return out
    if bool(getattr(cfg, "summary_order_background", True)):
        for r in session.execute(text(ORDERS_SQL), {"n": limit, **pv}).all():
            if add(Subject("order", r.case_id, r.order_id, trigger="rewrite" if r.same_order else None)):
                return out
    cut = _rewrite_cut(session)
    if cut is not None:
        for r in session.execute(
            text(REWRITE_SQL), {"cutoff": cut[0], "scope": cut[1], "n": limit, **wait}
        ).all():
            if add(Subject(r.subject, r.case_id, r.order_id, trigger="rewrite")):
                return out
    return out


def next_subject(session: Session, cfg: Any) -> Subject | None:
    got = next_subjects(session, cfg, limit=1)
    return got[0] if got else None


COUNTS_SQL = f"""
    WITH {CLAIMED_CTE},
    per AS (
        SELECT c.case_id, cs.orders_sha256 AS stored, coalesce({STALE_WITHHELD_SQL}, false) AS stale,
               (SELECT {ORDERS_DIGEST_SQL} FROM orders o
                LEFT JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL
                WHERE o.case_id = c.case_id) AS digest
        FROM claimed c
        LEFT JOIN case_summaries cs ON cs.subject = 'case' AND cs.case_id = c.case_id AND cs.superseded_at IS NULL
    )
    SELECT count(*) FILTER (WHERE stored IS NOT NULL AND stored = digest AND NOT stale) AS current,
           count(*) FILTER (WHERE stored IS NOT NULL AND (stored <> digest OR stale)) AS out_of_date,
           count(*) FILTER (WHERE stored IS NULL) AS none,
           (SELECT count(*) FROM ai_requests WHERE state = 'waiting') AS requests_waiting
    FROM per
"""


def due_counts(session: Session) -> dict[str, int]:
    """Claimed cases with a current summary, out of date and with none, and requests waiting (counts only)."""
    r = session.execute(text(COUNTS_SQL), {"prompt_version": SUMMARY_PROMPT_VERSION}).one()
    return {
        "claimed_current": int(r.current or 0),
        "claimed_out_of_date": int(r.out_of_date or 0),
        "claimed_none": int(r.none or 0),
        "requests_waiting": int(r.requests_waiting or 0),
    }


HELD_SQL = f"""
    WITH {CLAIMED_CTE}
    SELECT count(*) FROM claimed c WHERE {case_held_sql("c.case_id")}
"""


def held_count(session: Session, wait_hours: int) -> int:
    """Design `summaries-no-court-wait-followups`, decision 2: the claimed cases held now by the per-case wait (the
    `case_waiting` gauge). Kept out of `due_counts`, so the writer's `queue` is not inflated."""
    return int(session.scalar(text(HELD_SQL), {"wait_hours": int(wait_hours)}) or 0)


__all__ = ["due_counts", "held_count", "next_subject", "next_subjects"]
