"""One stored case vector per case and model key (design `similar-and-summaries`, decisions 4, 26 and 31), made in SQL
from vectors already held: no model call and no Python vector code; the backend never reads a vector back.

- **The recipe** (`CASE_VECTOR_RECIPE = 1`): `l2_normalize(sheet + l2_normalize(avg(order vectors)))`, the order
  vectors being the distinct live-key vectors of the chunks of the case's current, non-procedural readings; only the
  sheet when there is no such vector; only the orders when there is no sheet; no row when it has neither.
- **The fingerprint** `inputs_sha256`: the SHA-256 of the recipe version, the sheet's vector id and the sorted order
  vector ids. An unchanged fingerprint writes nothing.
- **Kept current in place** while the key is live (DB_STANDARD §13 as amended in v1.5); retired, never deleted, when
  the key changes (`model_changed`), the case is merged (`case_merged`) or it has no input left (`rebuilt`).

`sync` takes the cases dirty since a watermark (a new sheet chunk, a new reading, a new vector of one of its chunks:
uuid v7 ids are time-ordered, so the primary keys answer "since" with no new index) or every case (`reconcile`)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

CASE_VECTOR_RECIPE = 1

# the inputs of each case in `ids` (NULL: every live case) under `:key`
INPUTS_SQL = """
    SELECT k.id AS case_id,
           (SELECT e.id FROM research_chunks c
            JOIN research_embeddings e ON e.input_sha256 = c.embed_sha256 AND e.model_key = :key
                 AND e.retired_at IS NULL
            WHERE c.kind = 'case_sheet' AND c.case_id = k.id AND c.retired_at IS NULL
            ORDER BY c.created_at DESC, c.id DESC LIMIT 1) AS sheet_id,
           ARRAY(SELECT DISTINCT e.id FROM orders o
                 JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL AND NOT s.procedural
                 JOIN research_chunks c ON c.kind = 'order_body' AND c.retired_at IS NULL
                      AND c.body_sha256 = s.body_sha256 AND c.form = s.form AND c.parser_version = s.parser_version
                 JOIN research_embeddings e ON e.input_sha256 = c.embed_sha256 AND e.model_key = :key
                      AND e.retired_at IS NULL
                 WHERE o.case_id = k.id ORDER BY e.id) AS order_ids
    FROM cases k
    WHERE k.merged_into_case_id IS NULL AND (CAST(:ids AS uuid[]) IS NULL OR k.id = ANY(CAST(:ids AS uuid[])))
"""

# decision 4 in one statement: compute, then insert or update in place only when the fingerprint differs
SYNC_SQL = f"""
    WITH inp AS ({INPUTS_SQL}),
    fp AS (
        SELECT case_id, sheet_id, order_ids,
               encode(sha256(convert_to(:recipe || '|' || coalesce(sheet_id::text, '') || '|'
                      || array_to_string(order_ids, ','), 'UTF8')), 'hex') AS inputs
        FROM inp WHERE sheet_id IS NOT NULL OR cardinality(order_ids) > 0
    ),
    todo AS (
        SELECT fp.* FROM fp
        LEFT JOIN research_case_vectors v ON v.case_id = fp.case_id AND v.model_key = :key AND v.retired_at IS NULL
        WHERE v.id IS NULL OR v.inputs_sha256 <> fp.inputs
    ),
    vec AS (
        SELECT t.case_id, t.sheet_id, cardinality(t.order_ids) AS n, t.inputs,
               CASE WHEN cardinality(t.order_ids) = 0 THEN l2_normalize(se.embedding)
                    WHEN t.sheet_id IS NULL THEN l2_normalize(ov.avgv)
                    ELSE l2_normalize(se.embedding + l2_normalize(ov.avgv)) END AS embedding
        FROM todo t
        LEFT JOIN research_embeddings se ON se.id = t.sheet_id
        LEFT JOIN LATERAL (
            SELECT avg(e.embedding) AS avgv FROM research_embeddings e WHERE e.id = ANY(t.order_ids)
        ) ov ON true
    )
    INSERT INTO research_case_vectors (case_id, model_key, dims, embedding, recipe_version, sheet_embedding_id,
                                       order_vectors, inputs_sha256, computed_at)
    SELECT case_id, :key, vector_dims(embedding), embedding, :recipe_n, sheet_id, n, inputs, now() FROM vec
    ON CONFLICT (case_id, model_key) WHERE retired_at IS NULL DO UPDATE SET
        embedding = EXCLUDED.embedding, recipe_version = EXCLUDED.recipe_version,
        sheet_embedding_id = EXCLUDED.sheet_embedding_id, order_vectors = EXCLUDED.order_vectors,
        inputs_sha256 = EXCLUDED.inputs_sha256, computed_at = EXCLUDED.computed_at
    WHERE research_case_vectors.inputs_sha256 IS DISTINCT FROM EXCLUDED.inputs_sha256
"""

# cases whose current row lost every input (no sheet vector and no substantive order vector under the key)
EMPTY_SQL = f"""
    WITH inp AS ({INPUTS_SQL})
    UPDATE research_case_vectors v SET retired_at = now(), retire_reason = 'rebuilt'
    FROM inp
    WHERE v.case_id = inp.case_id AND v.model_key = :key AND v.retired_at IS NULL
      AND inp.sheet_id IS NULL AND cardinality(inp.order_ids) = 0
"""

DIRTY_SQL = """
    SELECT c.case_id FROM research_chunks c WHERE c.kind = 'case_sheet' AND c.id > :lo
    UNION
    SELECT o.case_id FROM order_sections s JOIN orders o ON o.id = s.order_id WHERE s.id > :lo
    UNION
    SELECT c.case_id FROM research_embeddings e
    JOIN research_chunks c ON c.embed_sha256 = e.input_sha256 AND c.kind = 'case_sheet' AND c.retired_at IS NULL
    WHERE e.id > :lo
    UNION
    SELECT o.case_id FROM research_embeddings e
    JOIN research_chunks c ON c.embed_sha256 = e.input_sha256 AND c.kind = 'order_body' AND c.retired_at IS NULL
    JOIN order_sections s ON s.body_sha256 = c.body_sha256 AND s.form = c.form AND s.parser_version = c.parser_version
         AND s.replaced_at IS NULL
    JOIN orders o ON o.id = s.order_id
    WHERE e.id > :lo
"""


def uuid7_floor(at: datetime) -> uuid.UUID:
    """The smallest uuid v7 of the millisecond `at` (its first 48 bits are the Unix time in ms)."""
    ms = int(at.timestamp() * 1000)
    return uuid.UUID(int=(ms << 80) | (0x7 << 76))


def dirty_cases(session: Session, since: datetime) -> list[uuid.UUID]:
    """Decision 26: the cases whose sheet chunk was cut, a reading of whose orders was created, or a vector of one of
    whose chunks was created, since `since`."""
    lo = uuid7_floor(since)
    return [r[0] for r in session.execute(text(DIRTY_SQL), {"lo": lo}).all() if r[0] is not None]


def sync(session: Session, key: str, *, case_ids: list[uuid.UUID] | None = None) -> dict[str, int]:
    """Decision 4 for `case_ids` (None: every live case): rows written or updated, and rows retired for want of any
    input. The caller commits."""
    params: dict[str, Any] = {
        "key": key,
        "ids": None if case_ids is None else [str(c) for c in case_ids],
        "recipe": str(CASE_VECTOR_RECIPE),
        "recipe_n": CASE_VECTOR_RECIPE,
    }
    if case_ids is not None and not case_ids:
        return {"case_vectors": 0, "case_vectors_retired": 0}
    written = session.execute(text(SYNC_SQL), params).rowcount or 0
    retired = session.execute(text(EMPTY_SQL), params).rowcount or 0
    return {"case_vectors": int(written), "case_vectors_retired": int(retired)}


def retire_key(session: Session, live_key: str) -> int:
    """Rows of any key other than the live one, retired `model_changed`."""
    return int(
        session.execute(
            text(
                "UPDATE research_case_vectors SET retired_at = now(), retire_reason = 'model_changed' "
                "WHERE retired_at IS NULL AND model_key <> :key"
            ),
            {"key": live_key},
        ).rowcount
        or 0
    )


def retire_merged(session: Session) -> int:
    """Rows of merged cases, retired `case_merged`."""
    return int(
        session.execute(
            text(
                "UPDATE research_case_vectors v SET retired_at = now(), retire_reason = 'case_merged' FROM cases k "
                "WHERE k.id = v.case_id AND v.retired_at IS NULL AND k.merged_into_case_id IS NOT NULL"
            )
        ).rowcount
        or 0
    )


def reconcile(session: Session, live_key: str) -> dict[str, int]:
    """The 01:45 full pass (decision 26): other keys and merged cases retired, every case's fingerprint compared."""
    out = {
        "case_vectors_key_retired": retire_key(session, live_key),
        "case_vectors_merged": retire_merged(session),
    }
    out.update(sync(session, live_key))
    return out


def counts(session: Session, live_key: str | None) -> dict[str, Any]:
    """`case_vectors` of the data-health block: current rows under the live key, the key and the share of live cases
    holding one."""
    if not live_key:
        current = int(
            session.scalar(text("SELECT count(*) FROM research_case_vectors WHERE retired_at IS NULL")) or 0
        )
        return {"current": current, "live_key": None, "coverage": None}
    current = int(
        session.scalar(
            text("SELECT count(*) FROM research_case_vectors WHERE retired_at IS NULL AND model_key = :key"),
            {"key": live_key},
        )
        or 0
    )
    live = int(session.scalar(text("SELECT count(*) FROM cases WHERE merged_into_case_id IS NULL")) or 0)
    return {"current": current, "live_key": live_key, "coverage": round(current / live, 4) if live else None}


def has_vector(session: Session, case_id: uuid.UUID, key: str) -> bool:
    return bool(
        session.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM research_case_vectors WHERE case_id = :id AND model_key = :key "
                "AND retired_at IS NULL)"
            ),
            {"id": case_id, "key": key},
        )
    )


__all__ = [
    "CASE_VECTOR_RECIPE",
    "counts",
    "dirty_cases",
    "has_vector",
    "reconcile",
    "retire_key",
    "retire_merged",
    "sync",
    "uuid7_floor",
]
