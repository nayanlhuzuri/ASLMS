"""One verbatim copy per NAPIX answer: the data step of design `storage-tidy-up` (decisions 1, 5 and 6), run by the
operator as `aslms ops storage-tidy` after migration 0049.

- `report(session)` is read-only: how many snapshot payloads a stored answer holds (matchable) and how many stay
  (kept), how many `cases.raw` and `orders.raw` values a stored answer of the case holds (verifiable), and the sizes.
- `apply(session_factory, …)` moves the existing rows in batches, each selected `FOR UPDATE SKIP LOCKED` and committed
  on its own, so it is resumable, idempotent and safe while the worker runs. Only verified rows change; the others are
  counted as `kept` and left untouched:
  - **snapshots, `cnr`:** the answer of a CNR API (High Court `CNR` and its alternative path, District Court `cnr`)
    whose `payload_sha256` is the snapshot's and whose payload equals the snapshot's; the earliest `fetched_at` wins.
    `response_id` is set and `payload` cleared.
  - **snapshots, `current_status`:** the block (`jsonb_each`) of a Current Status answer (High Court or District
    Court) with the same `cino` and an equal value, or a whole answer that is the block; the earliest answer wins.
    `response_id` and `payload_key` are set and `payload` cleared.
  - **cases_raw:** NULL where a CNR answer named by one of the case's snapshots equals `cases.raw`.
  - **orders_raw:** NULL where an element of `interimorder` or `finalorder` (object values or array elements) of a CNR
    answer named by one of the case's snapshots equals `orders.raw`. Runs after the snapshots step.
  One `job_runs` row (job `storage-tidy`) per applying run and, when rows changed, one `audit_log` row
  `system.storage_tidied` with the counts per step and the table sizes before and after.

Emptying a verified copy is not the deletion of a legal record: the row and every typed column stay, and the verbatim
content stays in `napix_responses`, which never changes (trigger `napix_responses_frozen`) and is never purged. The
migration's downgrade restores every emptied value. No NAPIX call. Plain statements (no session feature: PgBouncer).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from aslms.core.clock import today_ist
from aslms.domain.ops import JobRun, JobStatus
from aslms.integration.napix import dc as napix_dc
from aslms.integration.napix import hc as napix_hc
from aslms.services.audit import Actor, write_audit

JOB = "storage-tidy"
ACTION = "system.storage_tidied"
ACTOR_NAME = "aslms ops storage-tidy"
STEPS = ("snapshots", "cases_raw", "orders_raw")
TABLES = ("case_snapshots", "cases", "orders", "napix_responses")

# the APIs whose answers are a whole dossier, and those whose answers hold Current Status blocks
CNR_APIS = [napix_hc.API["cnr"], napix_hc.API["cnr_alt"], napix_dc.API["cnr"][0]]
STATUS_APIS = [napix_hc.API["current_status"], napix_dc.API["current_status"][0]]


def _order_elements(p: str) -> str:
    """The elements of `interimorder` and `finalorder` of the jsonb expression `p`, in object or array form."""
    parts = []
    for block in ("interimorder", "finalorder"):
        b = f"{p} -> '{block}'"
        parts.append(
            f"SELECT x.value AS elem FROM jsonb_each("
            f"CASE WHEN jsonb_typeof({b}) = 'object' THEN {b} ELSE '{{}}'::jsonb END) x"
        )
        parts.append(
            f"SELECT x.value FROM jsonb_array_elements("
            f"CASE WHEN jsonb_typeof({b}) = 'array' THEN {b} ELSE '[]'::jsonb END) x"
        )
    return " UNION ALL ".join(parts)


AFTER = "(CAST(:after AS uuid) IS NULL OR {col} > CAST(:after AS uuid))"
TAIL = """
SELECT (SELECT id FROM b ORDER BY id DESC LIMIT 1) AS last_id,
       (SELECT count(*) FROM b) AS seen,
       (SELECT count(*) FROM u) AS changed
"""

# ------------------------------------------------------------------------------------------------ batch statements

_SNAPSHOTS_CNR = text(
    f"""
    WITH b AS (
        SELECT s.id, s.payload_sha256, s.payload FROM case_snapshots s
        WHERE s.source = 'cnr' AND s.payload IS NOT NULL AND s.response_id IS NULL AND {AFTER.format(col="s.id")}
        ORDER BY s.id LIMIT :batch
        FOR UPDATE SKIP LOCKED
    ), m AS (
        SELECT DISTINCT ON (b.id) b.id, r.id AS rid
        FROM b JOIN napix_responses r ON r.payload_sha256 = b.payload_sha256 AND r.api = ANY(:apis)
        WHERE r.payload = b.payload
        ORDER BY b.id, r.fetched_at, r.id
    ), u AS (
        UPDATE case_snapshots s SET response_id = m.rid, payload_key = NULL, payload = NULL
        FROM m WHERE s.id = m.id
        RETURNING s.id
    )
    {TAIL}
    """
)

_STATUS_BLOCKS = """
    SELECT r.id AS rid, r.fetched_at, e.key, e.value
    FROM napix_responses r
    CROSS JOIN LATERAL jsonb_each(CASE WHEN jsonb_typeof(r.payload) = 'object' THEN r.payload ELSE '{}'::jsonb END) e
    WHERE r.api = ANY(:apis) AND jsonb_typeof(e.value) = 'object' AND e.value ->> 'cino' IN (SELECT cino FROM b)
      AND char_length(e.key) <= 40
    UNION ALL
    SELECT r.id, r.fetched_at, NULL, r.payload
    FROM napix_responses r
    WHERE r.api = ANY(:apis) AND jsonb_typeof(r.payload) = 'object' AND r.payload ->> 'cino' IN (SELECT cino FROM b)
"""

_SNAPSHOTS_STATUS = text(
    f"""
    WITH b AS (
        SELECT s.id, s.payload, s.payload ->> 'cino' AS cino FROM case_snapshots s
        WHERE s.source = 'current_status' AND s.payload IS NOT NULL AND s.response_id IS NULL
          AND {AFTER.format(col="s.id")}
        ORDER BY s.id LIMIT :batch
        FOR UPDATE SKIP LOCKED
    ), blocks AS ({_STATUS_BLOCKS}), m AS (
        SELECT DISTINCT ON (b.id) b.id, blocks.rid, blocks.key
        FROM b JOIN blocks ON blocks.value ->> 'cino' = b.cino AND blocks.value = b.payload
        ORDER BY b.id, blocks.fetched_at, blocks.rid, blocks.key
    ), u AS (
        UPDATE case_snapshots s SET response_id = m.rid, payload_key = m.key, payload = NULL
        FROM m WHERE s.id = m.id
        RETURNING s.id
    )
    {TAIL}
    """
)

_CASES_RAW = text(
    f"""
    WITH b AS (
        SELECT c.id, c.raw FROM cases c
        WHERE c.raw IS NOT NULL AND {AFTER.format(col="c.id")}
        ORDER BY c.id LIMIT :batch
        FOR UPDATE SKIP LOCKED
    ), v AS (
        SELECT b.id FROM b WHERE EXISTS (
            SELECT 1 FROM case_snapshots s JOIN napix_responses r ON r.id = s.response_id
            WHERE s.case_id = b.id AND s.source = 'cnr' AND s.payload_key IS NULL AND r.payload = b.raw)
    ), u AS (
        UPDATE cases c SET raw = NULL FROM v WHERE c.id = v.id RETURNING c.id
    )
    {TAIL}
    """
)

_ORDERS_RAW = text(
    f"""
    WITH b AS (
        SELECT o.id, o.case_id, o.raw FROM orders o
        WHERE o.raw IS NOT NULL AND {AFTER.format(col="o.id")}
        ORDER BY o.id LIMIT :batch
        FOR UPDATE SKIP LOCKED
    ), el AS (
        SELECT s.case_id, e.elem
        FROM (SELECT DISTINCT case_id FROM b) bc
        JOIN case_snapshots s ON s.case_id = bc.case_id AND s.source = 'cnr' AND s.payload_key IS NULL
        JOIN napix_responses r ON r.id = s.response_id
        CROSS JOIN LATERAL ({_order_elements("r.payload")}) e
    ), v AS (
        SELECT DISTINCT b.id FROM b JOIN el ON el.case_id = b.case_id AND el.elem = b.raw
    ), u AS (
        UPDATE orders o SET raw = NULL FROM v WHERE o.id = v.id RETURNING o.id
    )
    {TAIL}
    """
)

# ------------------------------------------------------------------------------------------------ report statements

_REPORT_SNAPSHOTS = text(
    f"""
    WITH c AS (
        SELECT s.id, s.payload_sha256, s.payload FROM case_snapshots s
        WHERE s.source = 'cnr' AND s.payload IS NOT NULL AND s.response_id IS NULL
    )
    SELECT
        (SELECT count(*) FROM case_snapshots WHERE source = 'cnr' AND payload IS NOT NULL),
        (SELECT count(*) FROM c WHERE EXISTS (
            SELECT 1 FROM napix_responses r
            WHERE r.payload_sha256 = c.payload_sha256 AND r.api = ANY(:cnr_apis) AND r.payload = c.payload)),
        (SELECT count(*) FROM case_snapshots WHERE source = 'current_status' AND payload IS NOT NULL),
        (SELECT count(*) FROM (
            WITH b AS (
                SELECT s.id, s.payload, s.payload ->> 'cino' AS cino FROM case_snapshots s
                WHERE s.source = 'current_status' AND s.payload IS NOT NULL AND s.response_id IS NULL
            ), blocks AS ({_STATUS_BLOCKS.replace(":apis", ":status_apis")})
            SELECT DISTINCT b.id FROM b JOIN blocks ON blocks.value ->> 'cino' = b.cino AND blocks.value = b.payload
        ) m),
        (SELECT count(*) FROM case_snapshots WHERE response_id IS NOT NULL)
    """
)

# a case's dossier versions are its CNR snapshots' hashes; a stored CNR answer with one of them holds the dossier
_CASE_ANSWERS = """
    SELECT s.case_id, r.payload
    FROM case_snapshots s
    JOIN napix_responses r ON r.payload_sha256 = s.payload_sha256 AND r.api = ANY(:cnr_apis)
    WHERE s.source = 'cnr'
"""

_REPORT_RAW = text(
    f"""
    WITH a AS ({_CASE_ANSWERS})
    SELECT
        (SELECT count(*) FROM cases WHERE raw IS NOT NULL),
        (SELECT count(*) FROM cases c WHERE c.raw IS NOT NULL
            AND EXISTS (SELECT 1 FROM a WHERE a.case_id = c.id AND a.payload = c.raw)),
        (SELECT count(*) FROM orders WHERE raw IS NOT NULL),
        (SELECT count(*) FROM (
            SELECT DISTINCT o.id FROM orders o
            JOIN (SELECT a.case_id, e.elem FROM a CROSS JOIN LATERAL ({_order_elements("a.payload")}) e) el
              ON el.case_id = o.case_id AND el.elem = o.raw
            WHERE o.raw IS NOT NULL
        ) v)
    """
)

_SIZES = text(
    """
    SELECT
        (SELECT coalesce(sum(pg_column_size(payload)), 0) FROM case_snapshots),
        (SELECT coalesce(sum(pg_column_size(raw)), 0) FROM cases),
        (SELECT coalesce(sum(pg_column_size(raw)), 0) FROM orders),
        (SELECT coalesce(sum(pg_column_size(payload)), 0) FROM napix_responses)
    """
)


def table_sizes(session: Session) -> dict[str, int]:
    """`pg_total_relation_size` of each table the step touches (bytes, indexes and TOAST included)."""
    return {
        t: int(
            session.execute(
                text("SELECT pg_total_relation_size(CAST(:t AS regclass))"), {"t": t}
            ).scalar_one()
        )
        for t in TABLES
    }


def report(session: Session) -> dict[str, Any]:
    """Read-only (decision 6): what an apply would change and what it would keep, with the sizes."""
    params = {"cnr_apis": CNR_APIS, "status_apis": STATUS_APIS}
    cnr_with, cnr_match, st_with, st_match, referencing = session.execute(_REPORT_SNAPSHOTS, params).one()
    cases_with, cases_ok, orders_with, orders_ok = session.execute(_REPORT_RAW, params).one()
    snap_bytes, cases_bytes, orders_bytes, resp_bytes = session.execute(_SIZES).one()
    return {
        "snapshots": {
            "cnr": {
                "with_payload": int(cnr_with),
                "matchable": int(cnr_match),
                "kept": int(cnr_with - cnr_match),
            },
            "current_status": {
                "with_payload": int(st_with),
                "matchable": int(st_match),
                "kept": int(st_with - st_match),
            },
            "pointing_to_answer": int(referencing),
        },
        "cases_raw": {
            "values": int(cases_with),
            "verifiable": int(cases_ok),
            "kept": int(cases_with - cases_ok),
        },
        "orders_raw": {
            "values": int(orders_with),
            "verifiable": int(orders_ok),
            "kept": int(orders_with - orders_ok),
        },
        "column_bytes": {
            "case_snapshots.payload": int(snap_bytes),
            "cases.raw": int(cases_bytes),
            "orders.raw": int(orders_bytes),
            "napix_responses.payload": int(resp_bytes),
        },
        "table_bytes": table_sizes(session),
    }


# ------------------------------------------------------------------------------------------------ apply


def _batches(
    session_factory: sessionmaker[Session],
    stmt,
    params: dict[str, Any],
    batch: int,
    out: dict[str, int],
    deadline: Callable[[], bool],
) -> bool:
    """Runs one batch statement until no row is left behind the cursor; True when the time limit stopped it."""
    after: uuid.UUID | None = None
    while True:
        if deadline():
            return True
        with session_factory() as s:
            last_id, seen, changed = s.execute(stmt, {**params, "after": after, "batch": batch}).one()
            s.commit()
        out["seen"] += int(seen)
        out["changed"] += int(changed)
        out["batches"] += 1 if seen else 0
        if not seen or int(seen) < batch:
            return False
        after = last_id


def apply(
    session_factory: sessionmaker[Session],
    *,
    steps: Iterable[str] = STEPS,
    batch: int = 5000,
    max_seconds: float = 1800,
    monotonic: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Decision 6: the verified rows of each step, in order, batch by batch; stops between batches after `max_seconds`
    with `more` true (run it again). Returns the counts per step (`seen`, `changed`, `kept`, `batches`)."""
    chosen = [s for s in STEPS if s in set(steps)]
    unknown = set(steps) - set(STEPS)
    if unknown:
        raise ValueError(f"unknown step(s): {', '.join(sorted(unknown))}; use {', '.join(STEPS)}")
    if batch < 1:
        raise ValueError("batch must be at least 1")
    started = monotonic()

    def deadline() -> bool:
        return monotonic() - started >= max_seconds

    with session_factory() as s:
        before = table_sizes(s)
        run = JobRun(job=JOB, run_date=today_ist())
        s.add(run)
        s.commit()
        run_id = run.id
    counts: dict[str, dict[str, int]] = {}
    more = False
    error: str | None = None
    try:
        for step in chosen:
            c = counts.setdefault(step, {"seen": 0, "changed": 0, "batches": 0})
            if step == "snapshots":
                more = _batches(session_factory, _SNAPSHOTS_CNR, {"apis": CNR_APIS}, batch, c, deadline)
                if not more:
                    more = _batches(
                        session_factory, _SNAPSHOTS_STATUS, {"apis": STATUS_APIS}, batch, c, deadline
                    )
            elif step == "cases_raw":
                more = _batches(session_factory, _CASES_RAW, {}, batch, c, deadline)
            else:
                more = _batches(session_factory, _ORDERS_RAW, {}, batch, c, deadline)
            c["kept"] = c["seen"] - c["changed"]
            if more:
                break
    except Exception as exc:  # noqa: BLE001 — recorded on the run, then re-raised for the operator
        error = f"{exc.__class__.__name__}: {exc}"[:2000]
        raise
    finally:
        changed = sum(c["changed"] for c in counts.values())
        status = JobStatus.FAILED if error else (JobStatus.PARTIAL if more else JobStatus.SUCCEEDED)
        with session_factory() as s:
            after = table_sizes(s)
            run = s.get(JobRun, run_id)
            if run is not None:
                run.counters = {"steps": counts, "more": more, "changed": changed}
                run.status = status
                run.error = error
                run.finished_at = datetime.now(UTC)
            if changed > 0:
                write_audit(
                    s,
                    Actor.system(ACTOR_NAME),
                    ACTION,
                    "storage",
                    None,
                    before={"table_bytes": before},
                    after={"steps": counts, "more": more, "table_bytes": after},
                )
            s.commit()
    return {
        "job_run_id": str(run_id),
        "steps": counts,
        "more": more,
        "changed": changed,
        "status": status.value,
        "seconds": round(monotonic() - started, 1),
        "table_bytes": {"before": before, "after": after},
    }


def report_markdown(r: dict[str, Any]) -> str:
    """The report as the operator reads it."""
    snaps = r["snapshots"]
    mb = 1024 * 1024
    lines = [
        "# Storage tidy-up (dry run)",
        "",
        "| Copy | Values | Matchable / verifiable | Kept |",
        "|---|---|---|---|",
        f"| case_snapshots.payload, cnr | {snaps['cnr']['with_payload']} | {snaps['cnr']['matchable']} | "
        f"{snaps['cnr']['kept']} |",
        f"| case_snapshots.payload, current_status | {snaps['current_status']['with_payload']} | "
        f"{snaps['current_status']['matchable']} | {snaps['current_status']['kept']} |",
        f"| cases.raw | {r['cases_raw']['values']} | {r['cases_raw']['verifiable']} | {r['cases_raw']['kept']} |",
        f"| orders.raw | {r['orders_raw']['values']} | {r['orders_raw']['verifiable']} | "
        f"{r['orders_raw']['kept']} |",
        "",
        f"Snapshots already pointing to their answer: {snaps['pointing_to_answer']}.",
        "",
        "| Column | Stored MB |",
        "|---|---|",
        *[f"| {k} | {v / mb:.1f} |" for k, v in r["column_bytes"].items()],
        "",
        "| Table | Total MB |",
        "|---|---|",
        *[f"| {k} | {v / mb:.1f} |" for k, v in r["table_bytes"].items()],
        "",
        "Run `aslms ops storage-tidy --apply` to act; the report counts `cases.raw` and `orders.raw` against the "
        "stored answers the snapshots step will name.",
    ]
    return "\n".join(lines)
