"""Similar Cases and Find Cases Like This (design `similar-and-summaries`, decisions 6 to 9). Court tables only (and
the Insights case-type families for the interlocutory applications); a unit test scans this module's SQL and imports.

- **For a case** (decision 6): the focus case's vector against the live key's current case vectors (HNSW with
  `hnsw.ef_search = 100` and `hnsw.iterative_scan = relaxed_order`, read-only), 50 candidates, then the exclusions
  (the focus case, merged cases, every case linked to it either way), interlocutory applications shown as their held
  main case (two of one main case once), then the top `SIMILAR_CASES_TOP`.
- **The matching passage** (decision 7): the similar case's current substantive-order chunk nearest the focus vector
  (an exact scan of its few vectors), with row 251's citation fields; `matched_on` `case_details` and no passage when
  it has none.
- **From a description** (decision 8): (a) the description's vector against the case vectors and (b) row 251's hybrid
  chunk search grouped by case, fused per case by reciprocal rank fusion (k = 60); with filters only (b); words only
  when the description cannot be embedded.
- **Each item** carries court-public facts only, never an owner, department, custody, stage, recommendation or next
  hearing; `ref_no` only when the reader may open the case (decision 9).

No vector is read back into Python: the focus vector stays in SQL (an uncorrelated sub-select the index can use)."""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aslms.domain.cases import Case
from aslms.services import research_search as rsearch
from aslms.services import visibility

log = logging.getLogger(__name__)

CANDIDATES = 50
FIND_CANDIDATES = 100
RRF_K = 60
EF_SEARCH = 100
EXCERPT_MAX = 600
SUBSTANTIVE_FORMS = ("judgment", "final", "interim")

_FOCUS_SQL = """
    SELECT id, dims FROM research_case_vectors
    WHERE case_id = :id AND model_key = :key AND retired_at IS NULL
"""

_NEAREST_SQL = """
    SELECT v.case_id,
           1 - ((v.embedding::halfvec({d})) <=> (SELECT f.embedding::halfvec({d}) FROM research_case_vectors f
                                                   WHERE f.id = :fv)) AS similarity
    FROM research_case_vectors v
    WHERE v.dims = {d} AND v.retired_at IS NULL AND v.model_key = :key
    ORDER BY (v.embedding::halfvec({d})) <=> (SELECT f.embedding::halfvec({d}) FROM research_case_vectors f
                                               WHERE f.id = :fv)
    LIMIT :n
"""

_NEAREST_TO_VECTOR_SQL = """
    SELECT v.case_id, 1 - ((v.embedding::halfvec({d})) <=> CAST(:v AS halfvec({d}))) AS similarity
    FROM research_case_vectors v
    WHERE v.dims = {d} AND v.retired_at IS NULL AND v.model_key = :key
    ORDER BY (v.embedding::halfvec({d})) <=> CAST(:v AS halfvec({d}))
    LIMIT :n
"""

_LINKED_SQL = """
    SELECT to_case_id FROM case_links WHERE from_case_id = :id AND to_case_id IS NOT NULL
    UNION SELECT from_case_id FROM case_links WHERE to_case_id = :id
"""

# each candidate: merged or not, an interlocutory application or not, and its held main case
_SHAPE_SQL = """
    SELECT k.id, k.merged_into_case_id IS NOT NULL AS merged,
           EXISTS (SELECT 1 FROM insight_case_type_groups t JOIN insight_groups g ON g.id = t.group_id
                   WHERE t.case_type_id = k.case_type_id AND g.kind = 'family' AND g.code = 'ia') AS is_ia,
           coalesce(
               (SELECT l.to_case_id FROM case_links l JOIN cases m ON m.id = l.to_case_id
                WHERE l.from_case_id = k.id AND l.kind IN ('main_matter', 'ia_in') AND m.merged_into_case_id IS NULL
                ORDER BY l.kind, l.to_case_id LIMIT 1),
               (SELECT l.from_case_id FROM case_links l JOIN cases m ON m.id = l.from_case_id
                WHERE l.to_case_id = k.id AND l.kind = 'ia_in' AND m.merged_into_case_id IS NULL
                ORDER BY l.from_case_id LIMIT 1)
           ) AS main_id
    FROM cases k WHERE k.id = ANY(:ids)
"""

_FACTS_SQL = f"""
    SELECT k.id, k.case_no_text, coalesce(k.reg_year, k.filing_year) AS year, k.case_type_text, k.category,
           k.status::text AS status, k.disposal_date, k.disposal_nature, k.ref_no,
           (SELECT s.outcome::text FROM orders o JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL
            WHERE o.case_id = k.id AND s.form IN ('judgment', 'final')
            ORDER BY o.order_date DESC, o.id DESC LIMIT 1) AS outcome,
           EXISTS (SELECT 1 FROM case_parties p WHERE p.case_id = k.id AND p.is_current AND p.role::text = 'respondent'
                   AND p.name ~* '{rsearch.STATE_PARTY_SQL}') AS state_respondent,
           EXISTS (SELECT 1 FROM case_parties p WHERE p.case_id = k.id AND p.is_current AND p.role::text = 'petitioner'
                   AND p.name ~* '{rsearch.STATE_PARTY_SQL}') AS state_petitioner
    FROM cases k WHERE k.id = ANY(:ids)
"""

# the case's current substantive-order chunks, nearest first to `{target}` (an exact scan of its few vectors)
_PASSAGE_SQL = """
    SELECT c.id AS chunk_id, c.part, c.para_first, c.para_last, c.text, s.id AS reading_id, s.order_id,
           s.document_id, s.form::text AS form, s.paragraphs, s.pdf_sha256, s.text_sha256, s.parser_version,
           o.order_date
    FROM orders o
    JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL AND NOT s.procedural
    JOIN research_chunks c ON c.kind = 'order_body' AND c.retired_at IS NULL AND c.body_sha256 = s.body_sha256
         AND c.form = s.form AND c.parser_version = s.parser_version
    JOIN research_embeddings e ON e.input_sha256 = c.embed_sha256 AND e.model_key = :key AND e.retired_at IS NULL
    JOIN documents d ON d.id = s.document_id AND d.archived_at IS NULL
    JOIN document_text t ON t.document_id = s.document_id
         AND encode(sha256(convert_to(t.full_text, 'UTF8')), 'hex') = s.text_sha256
    WHERE o.case_id = :case_id {extra}
    ORDER BY e.embedding <=> {target}, o.order_date DESC, c.id
    LIMIT 1
"""

_CHUNK_PASSAGE_SQL = """
    SELECT c.id AS chunk_id, c.part, c.para_first, c.para_last, c.text, s.id AS reading_id, s.order_id,
           s.document_id, s.form::text AS form, s.paragraphs, s.pdf_sha256, s.text_sha256, s.parser_version,
           o.order_date
    FROM research_chunks c
    JOIN order_sections s ON s.body_sha256 = c.body_sha256 AND s.form = c.form AND s.parser_version = c.parser_version
         AND s.replaced_at IS NULL
    JOIN orders o ON o.id = s.order_id
    JOIN documents d ON d.id = s.document_id AND d.archived_at IS NULL
    JOIN document_text t ON t.document_id = s.document_id
         AND encode(sha256(convert_to(t.full_text, 'UTF8')), 'hex') = s.text_sha256
    WHERE c.id = :chunk_id AND o.case_id = :case_id
    ORDER BY o.order_date DESC, o.id
    LIMIT 1
"""


@dataclass
class Found:
    case_id: uuid.UUID
    score: float
    chunk_id: uuid.UUID | None = None
    folded: list[uuid.UUID] = field(default_factory=list)


def available(settings: Any) -> bool:
    return getattr(settings, "assistant_mode", "") == "ollama" and bool(
        getattr(settings, "research_index_enabled", False)
    )


def _read_only(s: Session) -> None:
    s.execute(text("SET TRANSACTION READ ONLY"))


def _hnsw(s: Session) -> None:
    s.execute(text(f"SET LOCAL hnsw.ef_search = {EF_SEARCH}"))
    s.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))


def excluded(s: Session, focus_id: uuid.UUID) -> set[uuid.UUID]:
    """The focus case and every case linked to it in `case_links`, either way (decision 6)."""
    out = {r[0] for r in s.execute(text(_LINKED_SQL), {"id": focus_id}).all() if r[0] is not None}
    out.add(focus_id)
    return out


def fold_ia(s: Session, found: list[Found], skip: set[uuid.UUID]) -> list[Found]:
    """Merged cases dropped; an interlocutory application shown as its held main case; one row per case, at its best
    rank (decision 6)."""
    if not found:
        return []
    shapes = {r.id: r for r in s.execute(text(_SHAPE_SQL), {"ids": [f.case_id for f in found]}).all()}
    out: dict[uuid.UUID, Found] = {}
    for f in found:
        sh = shapes.get(f.case_id)
        if sh is None or sh.merged:
            continue
        target = sh.main_id if sh.is_ia and sh.main_id is not None else f.case_id
        if target in skip:
            continue
        if target in out:
            if target != f.case_id:
                out[target].folded.append(f.case_id)
            continue
        item = Found(target, f.score, f.chunk_id if target == f.case_id else None)
        if target != f.case_id:
            item.folded.append(f.case_id)
        out[target] = item
    return list(out.values())


def _excerpt(body: str) -> str:
    body = re.sub(r"\s+", " ", body or "").strip()
    if len(body) <= EXCERPT_MAX:
        return body
    cut = body[:EXCERPT_MAX]
    end = max(cut.rfind(". "), cut.rfind("; "))
    return cut[: end + 1] if end > EXCERPT_MAX // 3 else cut.rstrip() + " …"


def _passage_out(r: Any) -> dict[str, Any]:
    paras = {int(p["i"]): p for p in (r.paragraphs or []) if "i" in p}
    first, last = paras.get(int(r.para_first)), paras.get(int(r.para_last))
    page = int(first.get("page") or 1) if first else None
    page_to = int(last.get("page_to") or last.get("page") or page) if last else page
    src = (
        [int(first["src"][0]), int(last["src"][1])]
        if first and last and first.get("src") and last.get("src")
        else None
    )
    return {
        "order_id": r.order_id,
        "order_date": r.order_date,
        "form": r.form,
        "part": r.part,
        "page": page,
        "excerpt": _excerpt(r.text),
        "citation": {
            "kind": "court_order",
            "order_id": str(r.order_id),
            "reading_id": str(r.reading_id),
            "document_id": str(r.document_id),
            "order_date": r.order_date.isoformat() if r.order_date else None,
            "form": r.form,
            "part": r.part,
            "paragraphs": [int(r.para_first), int(r.para_last)],
            "page": page,
            "page_to": page_to,
            "src": src,
            "pdf_sha256": r.pdf_sha256,
            "text_sha256": r.text_sha256,
            "parser_version": r.parser_version,
        },
    }


def _nearest_passage(
    s: Session,
    case_id: uuid.UUID,
    key: str,
    *,
    focus_vector_id: uuid.UUID | None = None,
    vector: str | None = None,
) -> dict[str, Any] | None:
    if focus_vector_id is not None:
        target = "(SELECT f.embedding FROM research_case_vectors f WHERE f.id = :fv)"
        params: dict[str, Any] = {"fv": focus_vector_id}
    elif vector is not None:
        target = "CAST(:v AS halfvec)"
        params = {"v": vector}
    else:
        return None
    r = s.execute(
        text(_PASSAGE_SQL.format(target=target, extra="")), {"case_id": case_id, "key": key, **params}
    ).first()
    return _passage_out(r) if r is not None else None


def _chunk_passage(s: Session, case_id: uuid.UUID, chunk_id: uuid.UUID) -> dict[str, Any] | None:
    r = s.execute(text(_CHUNK_PASSAGE_SQL), {"case_id": case_id, "chunk_id": chunk_id}).first()
    return _passage_out(r) if r is not None else None


def _items(
    s: Session,
    user: Any,
    found: list[Found],
    passages: dict[uuid.UUID, dict[str, Any] | None],
    *,
    scores: bool,
) -> list[dict[str, Any]]:
    ids = [f.case_id for f in found]
    if not ids:
        return []
    facts = {r.id: r for r in s.execute(text(_FACTS_SQL), {"ids": ids}).all()}
    openable = set(
        s.scalars(select(Case.id).where(Case.id.in_(ids), visibility.visible_case_condition(s, user)))
    )
    out = []
    for f in found:
        r = facts.get(f.case_id)
        if r is None:
            continue
        disposed = r.status == "disposed"
        outcome = r.outcome if disposed else None
        against = bool(
            outcome
            and (
                (outcome in ("allowed", "partly_allowed") and r.state_respondent)
                or (outcome == "dismissed" and r.state_petitioner)
            )
        )
        p = passages.get(f.case_id)
        item = {
            "case_id": f.case_id,
            "case_no": r.case_no_text,
            "year": r.year,
            "case_type": r.case_type_text,
            "category": r.category,
            "status": r.status,
            "disposal_date": r.disposal_date,
            "disposal_nature": r.disposal_nature,
            "outcome": outcome,
            "outcome_against_state": against,
            "matched_on": "passage" if p else "case_details",
            "passage": p,
            "can_open": f.case_id in openable,
            "ref_no": r.ref_no if f.case_id in openable else None,
        }
        if scores:
            item["similarity"] = round(float(f.score), 2)
        out.append(item)
    return out


def for_case(s: Session, user: Any, case: Case, settings: Any, key: str | None) -> dict[str, Any]:
    """Decision 6 for a focus case the caller may open (checked by the caller): `{state, items}` with `state` `off`,
    `building` (no live key, or no case vector under it yet), `no_vector` or `ready`. Run it in a read-only
    transaction of its own (the caller's session is rolled back after)."""
    if not available(settings):
        return {"state": "off", "items": []}
    if not key:
        return {"state": "building", "items": []}
    focus = s.execute(text(_FOCUS_SQL), {"id": case.id, "key": key}).first()
    if focus is None:
        any_row = s.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM research_case_vectors WHERE model_key = :key AND retired_at IS NULL)"
            ),
            {"key": key},
        )
        return {"state": "no_vector" if any_row else "building", "items": []}
    _hnsw(s)
    rows = s.execute(
        text(_NEAREST_SQL.format(d=int(focus.dims))), {"fv": focus.id, "key": key, "n": CANDIDATES}
    ).all()
    found = fold_ia(s, [Found(r.case_id, float(r.similarity)) for r in rows], excluded(s, case.id))
    top = found[: int(getattr(settings, "similar_cases_top", 10))]
    passages = {f.case_id: _nearest_passage(s, f.case_id, key, focus_vector_id=focus.id) for f in top}
    items = _items(s, user, top, passages, scores=True)
    log.info("similar cases: %d candidates, %d shown", len(rows), len(items))
    return {"state": "ready", "items": items}


def in_similar(
    s: Session, user: Any, focus: Case, settings: Any, key: str | None, case_id: uuid.UUID
) -> bool:
    """Decision 9's `similar_of` anchor: the case is in the focus case's current Similar Cases."""
    got = for_case(s, user, focus, settings, key)
    return any(i["case_id"] == case_id for i in got["items"])


def item_of(
    s: Session, user: Any, focus: Case, settings: Any, key: str | None, case_id: uuid.UUID
) -> dict[str, Any] | None:
    got = for_case(s, user, focus, settings, key)
    return next((i for i in got["items"] if i["case_id"] == case_id), None)


def like_description(
    s: Session,
    user: Any,
    description: str,
    filters: rsearch.Filters,
    query: rsearch.QueryVector,
    settings: Any,
    budget: Any,
    *,
    dims: int = 768,
) -> dict[str, Any]:
    """Decision 8: list (a) the description's vector against the case vectors (no filters), list (b) the hybrid chunk
    search grouped by case at each case's best rank; fused per case (k = 60); exclusions and folding; the top
    `SIMILAR_CASES_TOP`. `retrieval.kind` is `words_only` when the description has no vector."""
    scope = rsearch.Scope("research", (), filters)
    candidates = FIND_CANDIDATES
    from aslms.db.base import vector_literal

    words = rsearch.ranked_words(s, budget, description, scope, candidates)
    meaning: list[uuid.UUID] = []
    vec_lit = vector_literal(query.vector) if query.vector is not None else None
    if vec_lit is not None and query.model_key:
        exact = filters.any and rsearch.scope_size(s, budget, scope, settings.research_exact_max) <= int(
            settings.research_exact_max
        )
        meaning = rsearch.ranked_meaning(
            s, budget, query.vector, query.model_key, dims, scope, candidates, exact=exact,
            ef_search=int(settings.research_ef_search),
        )  # fmt: skip
    chunk_ids = list(dict.fromkeys(words + meaning))
    chunks = (
        {
            r.id: r
            for r in s.execute(
                text("SELECT id, kind::text AS kind, case_id FROM research_chunks WHERE id = ANY(:ids)"),
                {"ids": chunk_ids},
            ).all()
        }
        if chunk_ids
        else {}
    )
    holders_, _stale = rsearch.holders(
        s, budget, [c for c, r in chunks.items() if r.kind == "order_body"], scope
    )

    def case_of(cid: uuid.UUID) -> uuid.UUID | None:
        c = chunks.get(cid)
        if c is None:
            return None
        if c.kind == "case_sheet":
            return c.case_id
        h = holders_.get(cid)
        return h.case_id if h else None

    fused_chunks = rsearch.fuse({"words": words, **({"meaning": meaning} if meaning else {})})
    list_b: list[uuid.UUID] = []
    best_chunk: dict[uuid.UUID, uuid.UUID] = {}
    for cid, _score, _lists in fused_chunks:
        case_id = case_of(cid)
        if case_id is None:
            continue
        if case_id not in best_chunk and chunks[cid].kind == "order_body":
            best_chunk[case_id] = cid
        if case_id not in list_b:
            list_b.append(case_id)
    list_b = list_b[:candidates]
    lists: dict[str, list[uuid.UUID]] = {"chunks": list_b}
    list_a: list[uuid.UUID] = []
    if vec_lit is not None and query.model_key and not filters.any:
        budget.arm(s)
        _hnsw(s)
        list_a = [
            r.case_id
            for r in s.execute(
                text(_NEAREST_TO_VECTOR_SQL.format(d=int(dims))),
                {"v": vec_lit, "key": query.model_key, "n": candidates},
            ).all()
        ]
        lists = {"cases": list_a, "chunks": list_b}
    fused = rsearch.fuse(lists, k=RRF_K)
    found = fold_ia(s, [Found(c, sc, best_chunk.get(c)) for c, sc, _ls in fused], set())
    top = found[: int(getattr(settings, "similar_cases_top", 10))]
    passages: dict[uuid.UUID, dict[str, Any] | None] = {}
    for f in top:
        p = _chunk_passage(s, f.case_id, f.chunk_id) if f.chunk_id else None
        if p is None and vec_lit is not None and query.model_key:
            p = _nearest_passage(s, f.case_id, query.model_key, vector=vec_lit)
        passages[f.case_id] = p
    items = _items(s, user, top, passages, scores=False)
    return {
        "items": items,
        "retrieval": {
            "kind": "hybrid" if meaning or list_a else "words_only",
            "reason": query.reason,
            "lists": {
                "cases": len(list_a),
                "chunks": len(list_b),
                "words": len(words),
                "meaning": len(meaning),
            },
            "fused": len(fused),
        },
    }


__all__ = [
    "available",
    "excluded",
    "fold_ia",
    "for_case",
    "in_similar",
    "item_of",
    "like_description",
]
