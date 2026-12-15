"""What the local model is given for one order of a precedent note (design `precedent-notes`, decision 9): numbered
sources from that order's current reading only, best parts first, each a run of whole paragraphs of one part, never
repeated in two sources, within `PRECEDENT_ORDER_CHARS`.

The order of filling:
1. **outcome**: the `conclusion` part's last paragraphs (up to 5,000 characters); for a reading without a conclusion
   (one `body` part, or no conclusion marker), its last paragraphs up to 3,000 and the paragraph holding the rule-read
   outcome;
2. **directions**: the paragraphs holding row 250's `facts.directions`, not already given (up to 3,000);
3. **matched**: the order's matched chunks from the search, read small-to-big inside their part (at most 2 passages of
   `ASSISTANT_OLLAMA_SOURCE_CHARS`);
4. **reasoning**: the last paragraphs of `reasoning` not already given;
5. **background**: the first paragraphs of `facts`, at most 2,000.

Each source's header is row 251's full context line plus the part, paragraphs and pages. The text given comes from the
reading's `body_text` (the cleaned text the chunks were cut from); a source keeps its part, paragraphs, pages, `src`
and `txt` offsets and the SHA-256 of the exact text given (`given_sha256`), never the text, so the text can be rebuilt
from the reading (never deleted) and proved equal (`given_text`). A single paragraph longer than what is left of its
step is cut at that length; its `txt` span says where.

Reads only court information: `order_sections`, `orders`, `cases` and `research_chunks` (a unit test scans this
module's SQL)."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from aslms.services import research_search as rsearch

OUTCOME_CHARS = 5_000
BODY_TAIL_CHARS = 3_000
DIRECTIONS_CHARS = 3_000
MATCHED_PASSAGES = 2
BACKGROUND_CHARS = 2_000
KINDS = ("outcome", "directions", "matched", "reasoning", "background")
ONE_PART = ("body",)


@dataclass
class GivenSource:
    """One numbered source: its step (`kind`), its part, its paragraphs, pages, offsets, the exact text and header given
    to the model, and their hash. `n` is the 1-based number (`S1`..)."""

    n: int
    kind: str
    part: str
    para_first: int
    para_last: int
    page: int | None
    page_to: int | None
    src: tuple[int, int] | None
    txt: tuple[int, int]
    header: str
    text: str
    labels: list[str | None] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"S{self.n}"

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def given_sha256(self) -> str:
        return sha256(self.text)

    @property
    def checked_text(self) -> str:
        """Exactly what the checks read: the header and the text, as the model was given them."""
        return f"{self.header}\n{self.text}"

    def stored(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "label": self.label,
            "kind": self.kind,
            "part": self.part,
            "para_first": self.para_first,
            "para_last": self.para_last,
            "page": self.page,
            "page_to": self.page_to,
            "src": list(self.src) if self.src else None,
            "txt": list(self.txt),
            "chars": self.chars,
            "given_sha256": self.given_sha256,
        }


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------------------------ the reading


READING_SQL = """
    SELECT s.id, s.order_id, s.document_id, s.body_text, s.paragraphs, s.facts, s.form::text AS form, s.procedural,
           s.outcome::text AS outcome, s.pdf_sha256, s.text_sha256, s.parser_version, s.replaced_at,
           o.order_date, o.order_no, o.order_judge_name, o.case_id, k.case_no_text, k.cnr, k.coram, k.case_type_text,
           k.category, k.sub_category, k.merged_into_case_id
    FROM order_sections s JOIN orders o ON o.id = s.order_id JOIN cases k ON k.id = o.case_id
    WHERE s.id = :id
"""


def reading_row(session: Session, reading_id: uuid.UUID) -> Any:
    """The reading with its order's and case's court-public fields (None when gone)."""
    return session.execute(text(READING_SQL), {"id": reading_id}).first()


def chunk_spans(session: Session, chunk_ids: list[uuid.UUID]) -> list[tuple[str, int, int]]:
    """The matched chunks' `(part, para_first, para_last)`, in the order given (the fused order)."""
    if not chunk_ids:
        return []
    rows = {
        r.id: r
        for r in session.execute(
            text(
                "SELECT id, part, para_first, para_last FROM research_chunks "
                "WHERE id = ANY(:ids) AND kind = 'order_body'"
            ),
            {"ids": list(chunk_ids)},
        ).all()
    }
    return [(rows[c].part, int(rows[c].para_first), int(rows[c].para_last)) for c in chunk_ids if c in rows]


# ------------------------------------------------------------------------------------------------ filling


def _txt(p: dict[str, Any]) -> tuple[int, int]:
    t = p.get("txt") or [0, 0]
    return int(t[0]), int(t[1])


def _part(p: dict[str, Any]) -> str:
    return str(p.get("part") or "body")


class _Filler:
    """Takes paragraphs into sources in the decision's steps, never one paragraph twice, within the budget."""

    def __init__(self, row: Any, budget: int):
        self.row = row
        self.body: str = row.body_text or ""
        self.paras: list[dict[str, Any]] = sorted(
            (p for p in (row.paragraphs or []) if _txt(p)[1] > _txt(p)[0]), key=lambda p: int(p["i"])
        )
        self.by_i = {int(p["i"]): p for p in self.paras}
        self.taken: set[int] = set()
        self.left = int(budget)
        self.out: list[GivenSource] = []

    def part_paras(self, part: str) -> list[dict[str, Any]]:
        return [p for p in self.paras if _part(p) == part]

    def has_part(self, part: str) -> bool:
        return any(_part(p) == part for p in self.paras)

    def para_at(self, offset: int) -> dict[str, Any] | None:
        for p in self.paras:
            s, e = _txt(p)
            if s <= offset < e:
                return p
        return None

    def _run_chars(self, first: int, last: int) -> int:
        return _txt(self.by_i[last])[1] - _txt(self.by_i[first])[0]

    def pick(self, indices: list[int], limit: int) -> list[int]:
        """`indices` in the order to take them (each not yet taken), stopping before `limit` characters or the
        budget; a first paragraph longer than what is left is still taken (cut when added)."""
        got: list[int] = []
        used = 0
        cap = min(limit, self.left)
        for i in indices:
            if i in self.taken or i not in self.by_i:
                continue
            s, e = _txt(self.by_i[i])
            n = e - s
            if got and used + n > cap:
                break
            if not got and n > cap and cap <= 0:
                break
            got.append(i)
            used += n
            if used >= cap:
                break
        return got

    def add(self, kind: str, indices: list[int], limit: int) -> None:
        """Adds the paragraphs as sources: contiguous runs of one part, each its own source, in text order."""
        cap = min(limit, self.left)
        if not indices or cap <= 0:
            return
        runs: list[list[int]] = []
        for i in sorted(set(indices)):
            if runs and i == runs[-1][-1] + 1 and _part(self.by_i[i]) == _part(self.by_i[runs[-1][-1]]):
                runs[-1].append(i)
            else:
                runs.append([i])
        for run in runs:
            if cap <= 0:
                break
            first, last = self.by_i[run[0]], self.by_i[run[-1]]
            a, b = _txt(first)[0], _txt(last)[1]
            if b - a > cap:
                b = a + cap  # one over-long paragraph (or run) cut at what is left
                run = [i for i in run if _txt(self.by_i[i])[0] < b]
                last = self.by_i[run[-1]]
            piece = self.body[a:b]
            pages = [int(p.get("page") or 0) for p in (first, last) if p.get("page")]
            page_to = int(last.get("page_to") or last.get("page") or 0) or None
            src = (
                (int(first["src"][0]), int(last["src"][1])) if first.get("src") and last.get("src") else None
            )
            labels = [self.by_i[i].get("label") for i in run]
            part = _part(first)
            self.out.append(
                GivenSource(
                    n=0,
                    kind=kind,
                    part=part,
                    para_first=run[0],
                    para_last=run[-1],
                    page=pages[0] if pages else None,
                    page_to=page_to,
                    src=src,
                    txt=(a, b),
                    header=rsearch.full_context_line(
                        self.row, part, labels, (pages[0] if pages else None, page_to)
                    ),
                    text=piece,
                    labels=labels,
                )
            )
            self.taken.update(run)
            self.left -= b - a
            cap -= b - a


def order_sources(
    session: Session,
    reading_id: uuid.UUID,
    matched_chunks: list[uuid.UUID],
    *,
    budget_chars: int,
    passage_chars: int,
    row: Any = None,
) -> list[GivenSource]:
    """Decision 9 for one current reading: the numbered sources (`S1`..), best parts first."""
    row = row if row is not None else reading_row(session, reading_id)
    if row is None or not (row.body_text or "").strip():
        return []
    f = _Filler(row, budget_chars)
    if not f.paras:
        return []
    # 1. the outcome
    if f.has_part("conclusion"):
        conclusion = [int(p["i"]) for p in f.part_paras("conclusion")]
        f.add("outcome", sorted(f.pick(list(reversed(conclusion)), OUTCOME_CHARS)), OUTCOME_CHARS)
    else:
        tail = f.pick([int(p["i"]) for p in reversed(f.paras)], BODY_TAIL_CHARS)
        held = (row.facts or {}).get("outcome") or {}
        at = f.para_at(int(held["txt"][0])) if held.get("txt") else None
        extra = [int(at["i"])] if at is not None and int(at["i"]) not in tail else []
        f.add("outcome", tail + extra, BODY_TAIL_CHARS + (_txt(at)[1] - _txt(at)[0] if extra else 0))
    # 2. the directions read by rule
    wanted: list[int] = []
    for d in (row.facts or {}).get("directions") or []:
        if not d.get("txt"):
            continue
        p = f.para_at(int(d["txt"][0]))
        if p is not None and int(p["i"]) not in wanted:
            wanted.append(int(p["i"]))
    f.add("directions", f.pick(wanted, DIRECTIONS_CHARS), DIRECTIONS_CHARS)
    # 3. the matched passages, small to big inside their part
    for part, first, last in chunk_spans(session, matched_chunks)[:MATCHED_PASSAGES]:
        _text, lo, hi = rsearch.small_to_big(f.paras, f.body, first, last, part, passage_chars)
        f.add("matched", f.pick(list(range(lo, hi + 1)), passage_chars), passage_chars)
    # 4. the reasoning, its last paragraphs
    reasoning = [int(p["i"]) for p in reversed(f.part_paras("reasoning"))]
    f.add("reasoning", f.pick(reasoning, f.left), f.left)
    # 5. the background, the first paragraphs of the facts
    facts = [int(p["i"]) for p in f.part_paras("facts")]
    f.add("background", f.pick(facts, BACKGROUND_CHARS), BACKGROUND_CHARS)
    for n, src in enumerate(f.out, start=1):
        src.n = n
    return f.out


def given_text(row: Any, source: dict[str, Any]) -> tuple[str, bool]:
    """Rebuilds a stored source's text from the reading's `body_text` and says whether it is the text given (its
    SHA-256 equals `given_sha256`)."""
    a, b = (int(x) for x in source["txt"])
    piece = (row.body_text or "")[a:b]
    return piece, sha256(piece) == source.get("given_sha256")


__all__ = [
    "GivenSource",
    "KINDS",
    "given_text",
    "order_sources",
    "reading_row",
    "sha256",
]
