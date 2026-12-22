"""Cited AI writing, shared by the case and order summaries (design `similar-and-summaries`, decisions 13, 14, 16 and
23) and by row 253's precedent notes (decision 33). Pure except `passage_from_citation`.

- `order_passages(reading, share)`: the passages of one order given to the writer. An interim order or an off-template
  reading is one passage (its body, at most 4,000 characters; a longer body gives its first and last 2,000 cut at
  paragraph ends, the cut marked). A final order or a judgment is cut by `research_chunks.chunk_reading` (the stored
  chunks' boundaries, computed from the reading, so a summary does not depend on the index being on); adjacent chunks
  of one part are merged up to 3,000 characters into one passage, and the parts are taken in decision 13's order
  (conclusion whole, issues, the first passages of the facts, the last passages of the reasoning, the first passage of
  each side's submissions) until the order's share is used.
- `number_sources`: labels `S1..Sn` in the given order (S1 the Case Details).
- `write_checked(writer, request, metas)`: the JSON-parts call through the connector, `check_citations` per item,
  `answer_checks.check` once over the items joined in part order, the removed sentences mapped back to items (an item
  emptied is dropped), the withheld rules, the length counted on the kept words and, for a case summary, the history
  shortened to fit (design `summaries-long-cases`, decisions 3 to 5: `fit_history`; still over gives the withheld
  reason `too_long`), and the page of each kept sentence for each court order it cites
  (`pinpoint`: the paragraph holding a matched quote, else the one holding most of its dates, numbers, case numbers and
  names, else the source's first paragraph). Headings come from the caller and are never checked.
- `citation_record`: the stored citation of a source, with row 251's court-order fields.
- `passage_from_citation(session, citation)`: the cited page's stored text with page-relative highlights (decision 23;
  moved unchanged from `assistant.passage_for`).

Rules cannot catch a wrong reading of correctly quoted text: the label and the sources beside every summary stay."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from aslms.integration.sourcetrace.connector import CitedWriter, WriteRequest, WriteSource
from aslms.services import answer_check_rules as K
from aslms.services import answer_checks
from aslms.services import research_chunks as rc

INTERIM_MAX = 4_000
INTERIM_HALF = 2_000
MERGE_MAX = 3_000
ORDER_SHARE_MAX = 12_000
DEFAULT_CAP = rc.cap_chars(rc.EMBED_PROFILES["embeddinggemma"])
CUT_MARK = "[… the middle of the order is left out here …]"
# decision 13: the parts of a judgment or final order, in the order they are taken until the share is used
PART_ORDER = (
    ("conclusion", "all"),
    ("issues", "all"),
    ("facts", "first"),
    ("reasoning", "last"),
    ("petitioner_submissions", "first1"),
    ("respondent_submissions", "first1"),
)
CORE_PARTS = ("conclusion", "issues")
TOO_LONG_RATIO = 1.25
REMOVED_LINE = (
    "[Removed by ASLMS: {n} {sentences} whose quotes, dates, numbers, case numbers, names or outcomes were not found "
    "in the orders they cite.]"
)


# ------------------------------------------------------------------------------------------------ passages


@dataclass
class Para:
    """A paragraph of a reading, as placed in a passage's text: its offsets there, its page(s) and `src` span."""

    start: int
    end: int
    i: int
    page: int | None
    page_to: int | None
    src: tuple[int, int] | None
    label: str | None


@dataclass
class OrderPassage:
    """One passage of one order: its part, the body spans it joins, its text and its paragraphs."""

    part: str
    segments: list[tuple[int, int]]
    text: str
    paras: list[Para]
    core: bool = True  # conclusion, issues, an interim body: kept until the last step of decision 13

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def para_first(self) -> int | None:
        return self.paras[0].i if self.paras else None

    @property
    def para_last(self) -> int | None:
        return self.paras[-1].i if self.paras else None

    @property
    def page(self) -> int | None:
        pages = [p.page for p in self.paras if p.page]
        return pages[0] if pages else None

    @property
    def page_to(self) -> int | None:
        pages = [p.page_to or p.page for p in self.paras if (p.page_to or p.page)]
        return pages[-1] if pages else None

    @property
    def src(self) -> tuple[int, int] | None:
        spans = [p.src for p in self.paras if p.src]
        return (spans[0][0], spans[-1][1]) if spans else None

    @property
    def labels(self) -> list[str | None]:
        return [p.label for p in self.paras]


def _txt(p: dict[str, Any]) -> tuple[int, int]:
    t = p.get("txt") or [0, 0]
    return int(t[0]), int(t[1])


def _src(p: dict[str, Any]) -> tuple[int, int] | None:
    s = p.get("src")
    return (int(s[0]), int(s[1])) if s else None


def _build(
    body: str, paragraphs: list[dict[str, Any]], segments: list[tuple[int, int]], part: str
) -> OrderPassage:
    """A passage's text from body spans (joined by the cut mark) and the paragraphs that overlap each span."""
    pieces: list[str] = []
    paras: list[Para] = []
    offset = 0
    for n, (a, b) in enumerate(segments):
        if n:
            joint = f"\n{CUT_MARK}\n"
            pieces.append(joint)
            offset += len(joint)
        piece = body[a:b]
        pieces.append(piece)
        for p in paragraphs:
            s, e = _txt(p)
            if e <= a or s >= b:
                continue
            ps, pe = max(s, a) - a + offset, min(e, b) - a + offset
            paras.append(
                Para(
                    ps,
                    pe,
                    int(p.get("i") or 0),
                    int(p["page"]) if p.get("page") else None,
                    int(p["page_to"]) if p.get("page_to") else None,
                    _src(p),
                    p.get("label"),
                )
            )
        offset += len(piece)
    return OrderPassage(part, list(segments), "".join(pieces), paras)


def _para_end_before(paragraphs: list[dict[str, Any]], limit: int, lo: int) -> int:
    """The end of the last paragraph that ends at or before `limit` (and after `lo`), else `limit`."""
    ends = [e for _s, e in (_txt(p) for p in paragraphs) if lo < e <= limit]
    return max(ends) if ends else limit


def _para_start_after(paragraphs: list[dict[str, Any]], limit: int, hi: int) -> int:
    starts = [s for s, _e in (_txt(p) for p in paragraphs) if limit <= s < hi]
    return min(starts) if starts else limit


def interim_passage(body: str, paragraphs: list[dict[str, Any]]) -> OrderPassage:
    """Decision 13: an interim order's (or off-template reading's) body, at most 4,000 characters; a longer body gives
    its first and last 2,000 characters cut at paragraph ends, the cut marked in the text."""
    paras = sorted((p for p in paragraphs or [] if _txt(p)[1] > _txt(p)[0]), key=lambda p: _txt(p)[0])
    part = str(paras[0].get("part") or "body") if paras else "body"
    a, b = 0, len(body)
    while a < b and body[a].isspace():
        a += 1
    while b > a and body[b - 1].isspace():
        b -= 1
    if b - a <= INTERIM_MAX:
        return _build(body, paras, [(a, b)], part)
    first_end = _para_end_before(paras, a + INTERIM_HALF, a)
    last_start = _para_start_after(paras, b - INTERIM_HALF, b)
    if last_start <= first_end:
        last_start = max(first_end, b - INTERIM_HALF)
    return _build(body, paras, [(a, first_end), (last_start, b)], part)


def _merged_runs(chunks: list[rc.ChunkSpec]) -> list[tuple[str, int, int]]:
    """Adjacent chunks of one part merged up to `MERGE_MAX` characters: (part, txt_start, txt_end)."""
    runs: list[tuple[str, int, int]] = []
    for c in chunks:
        if runs:
            part, s, e = runs[-1]
            if part == c.part and c.txt_end - s <= MERGE_MAX:
                runs[-1] = (part, s, c.txt_end)
                continue
        runs.append((c.part, c.txt_start, c.txt_end))
    return runs


def judgment_passages(
    body: str, paragraphs: list[dict[str, Any]], share: int, *, cap: int = DEFAULT_CAP
) -> list[OrderPassage]:
    """Decision 13: a final order's or judgment's passages, in the parts' order, until `share` characters are used.
    A conclusion or issues passage is `core`; the rest may be left out first when the whole does not fit."""
    chunks = rc.chunk_reading("judgment", body, paragraphs, None, cap=cap)
    runs = _merged_runs(chunks)
    by_part: dict[str, list[tuple[str, int, int]]] = {}
    for run in runs:
        by_part.setdefault(run[0], []).append(run)
    order: list[tuple[str, int, int]] = []
    for part, how in PART_ORDER:
        got = by_part.get(part) or []
        if how == "last":
            got = list(reversed(got))
        elif how == "first1":
            got = got[:1]
        order.extend(got)
    if (
        not order
    ):  # no part was read (a reading with only a body): the body's runs from the end, the operative part
        order = list(reversed(runs))
    out: list[OrderPassage] = []
    used = 0
    for part, s, e in order:
        n = e - s
        if used + n > share:
            if part == "conclusion" and not out:  # the conclusion is taken whole
                pass
            else:
                continue
        p = _build(body, paragraphs, [(s, e)], part)
        p.core = part in CORE_PARTS
        out.append(p)
        used += n
    # within the order, keep the court's own order of the text
    out.sort(key=lambda p: p.segments[0][0])
    return out


def order_passages(
    form: str,
    body: str,
    paragraphs: list[dict[str, Any]],
    off_template: bool,
    share: int,
    *,
    cap: int = DEFAULT_CAP,
) -> list[OrderPassage]:
    """Decision 13 for one reading: an interim order or an off-template reading as one passage, else the judgment's
    passages within `share` (at most `ORDER_SHARE_MAX`)."""
    if not body or not body.strip():
        return []
    if str(form) == "interim" or off_template:
        return [interim_passage(body, paragraphs)]
    return judgment_passages(body, paragraphs, min(int(share), ORDER_SHARE_MAX), cap=cap)


# ------------------------------------------------------------------------------------------------ sources


@dataclass
class SourceMeta:
    """One numbered source and what ASLMS knows about it (never sent): its kind, header and text, and for a court
    order the order, reading, document, fingerprints and the passage (for the page of each sentence)."""

    kind: str  # case_details | court_order
    header: str
    text: str
    label: str = ""
    case_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    reading_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    order_date: Any = None
    form: str | None = None
    pdf_sha256: str | None = None
    text_sha256: str | None = None
    parser_version: int | None = None
    outcome: str | None = None
    passage: OrderPassage | None = None
    procedural: bool | None = None  # design summaries-long-cases, decision 4: the reading's `procedural` flag

    @property
    def checked_text(self) -> str:
        """Exactly what the checks read: the header and the text, as the model was given them."""
        return f"{self.header}\n{self.text}"

    def write_source(self) -> WriteSource:
        return WriteSource(label=self.label, kind=self.kind, header=self.header, text=self.text)  # type: ignore[arg-type]


def number_sources(metas: list[SourceMeta]) -> list[SourceMeta]:
    """Labels `S1..Sn` in the order given (S1 is the Case Details)."""
    for i, m in enumerate(metas, start=1):
        m.label = f"S{i}"
    return metas


def citation_record(
    meta: SourceMeta, *, cited: bool, quotes: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """The stored citation of one source (decision 16): for a court order the same fields as row 251's court-order
    citations, so the passage view and `text_changed` work alike."""
    if meta.kind != "court_order":
        return {"label": meta.label, "kind": meta.kind, "case_id": str(meta.case_id) if meta.case_id else None,
                "cited": cited}  # fmt: skip
    p = meta.passage
    return {
        "label": meta.label,
        "kind": "court_order",
        "order_id": str(meta.order_id) if meta.order_id else None,
        "reading_id": str(meta.reading_id) if meta.reading_id else None,
        "document_id": str(meta.document_id) if meta.document_id else None,
        "order_date": meta.order_date.isoformat()
        if hasattr(meta.order_date, "isoformat")
        else meta.order_date,
        "form": meta.form,
        "part": p.part if p else None,
        "paragraphs": [p.para_first, p.para_last] if p else None,
        "page": p.page if p else None,
        "page_to": p.page_to if p else None,
        "src": list(p.src) if p and p.src else None,
        "pdf_sha256": meta.pdf_sha256,
        "text_sha256": meta.text_sha256,
        "parser_version": meta.parser_version,
        "cited": cited,
        "quotes": list(quotes or []),
    }


# ------------------------------------------------------------------------------------------------ the page of a sentence


def _norm_find(needle: str, hay: str) -> int:
    """Offset in `hay` of `needle` under the checks' normalisation, or -1."""
    q, _ = answer_checks.normalise(needle)
    q = q.strip()
    if not q:
        return -1
    norm, idx = answer_checks.normalise(hay)
    at = norm.find(q)
    return idx[at] if at >= 0 else -1


def _para_at(meta: SourceMeta, offset_in_text: int) -> Para | None:
    p = meta.passage
    if p is None:
        return None
    for para in p.paras:
        if para.start <= offset_in_text < para.end:
            return para
    return None


def pinpoint(sentence: str, meta: SourceMeta) -> dict[str, Any] | None:
    """Decision 16: the paragraph of a court-order source that backs `sentence`: the one holding a matched quote
    (`exact` true), else the one holding most of its dates, numbers, case numbers and names, else the first."""
    p = meta.passage
    if meta.kind != "court_order" or p is None or not p.paras:
        return None
    body = K.MARKER.sub(" ", sentence)
    for m in K.QUOTED.finditer(body):
        if len(K.WORD.findall(m.group(1))) < K.QUOTE_MIN_WORDS:
            continue
        at = _norm_find(m.group(1), meta.text)
        para = _para_at(meta, at) if at >= 0 else None
        if para is not None:
            return _ref(meta, para, exact=True)
    want_dates = answer_checks.dates(body)
    want_nums = set(answer_checks.numbers(body))
    want_cases = answer_checks.case_numbers(body)
    want_names = {w.lower() for run in answer_checks.names(body) for w in run}
    best, best_score = None, 0
    for para in p.paras:
        chunk = meta.text[para.start : para.end]
        score = len(want_dates & answer_checks.dates(chunk))
        score += len(want_nums & answer_checks.source_numbers(chunk))
        squashed = answer_checks.compact(chunk)
        score += sum(1 for c in want_cases if answer_checks.contains_compact(c, squashed))
        words = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", chunk)}
        score += len(want_names & words)
        if score > best_score:
            best, best_score = para, score
    return _ref(meta, best or p.paras[0], exact=False)


def _ref(meta: SourceMeta, para: Para, *, exact: bool) -> dict[str, Any]:
    return {
        "label": meta.label,
        "page": para.page,
        "src": list(para.src) if para.src else None,
        "exact": exact,
    }


# ------------------------------------------------------------------------------------------------ the checked writing


@dataclass
class CheckedWriting:
    """The checked parts (`[{key, items: [{text, labels, refs}]}]`), the kept text (one sentence per line, with markers;
    empty when withheld), the removed-sentences line, the cited labels, the checks counts, why it was withheld, the
    citations and the writer's reply and info."""

    parts: list[dict[str, Any]]
    text: str
    removed_note: str | None
    cited: set[str]
    checks: dict[str, Any]
    withheld: str | None
    citations: list[dict[str, Any]]
    raw: dict[str, Any] | None = None
    info: dict[str, Any] = field(default_factory=dict)
    invalid_markers: int = 0


def words_in(parts: dict[str, list[str]]) -> int:
    return sum(_words(item) for items in parts.values() for item in items)


def _words(text_: str) -> int:
    return len(K.WORD.findall(K.MARKER.sub(" ", text_)))


def kept_words(kept_items: dict[int, list[str]]) -> int:
    """The words of the kept sentences, marks stripped as `words_in` does (design `summaries-long-cases`,
    decision 3)."""
    return sum(_words(" ".join(sents)) for sents in kept_items.values())


def _fit_class(sentences: list[str], by_label: dict[str, SourceMeta]) -> int:
    """Decision 4's classes: 0 when every court order the item cites is procedural, 1 when every one is interim or it
    cites none (S1 only), 2 otherwise (a judgment or a final order)."""
    labels = {f"S{x}" for s in sentences for x in K.MARKER.findall(s)}
    orders = [m for lab in labels if (m := by_label.get(lab)) is not None and m.kind == "court_order"]
    if orders and all(m.procedural for m in orders):
        return 0
    if all(m.form == "interim" for m in orders):
        return 1
    return 2


def fit_history(
    kept_items: dict[int, list[str]],
    items: list[tuple[str, str]],
    metas: list[SourceMeta],
    ceiling: float,
    shorten: tuple[str, ...],
) -> tuple[dict[int, list[str]], int]:
    """Design `summaries-long-cases`, decision 4 (pure): while the kept words are over `ceiling`, leave out one kept
    item of the parts in `shorten`, never the last kept item of its part: first items whose cited court orders are all
    procedural, then those citing only interim orders or no court order, then the rest; oldest (first in the part)
    first within each class. Returns the kept items without those left out and how many were left out."""
    kept = dict(kept_items)
    if not shorten or kept_words(kept) <= ceiling:
        return kept, 0
    by_label = {m.label: m for m in metas}
    last_of: dict[str, int] = {}
    for k, (key, _item) in enumerate(items):
        if key in shorten and kept.get(k):
            last_of[key] = k
    eligible = [
        k for k, (key, _item) in enumerate(items) if key in shorten and kept.get(k) and k != last_of.get(key)
    ]
    eligible.sort(key=lambda k: (_fit_class(kept[k], by_label), k))
    shortened = 0
    for k in eligible:
        if kept_words(kept) <= ceiling:
            break
        del kept[k]
        shortened += 1
    return kept, shortened


DECIDED_PART = "decided"


def check_parts(
    parts: dict[str, list[str]],
    order: tuple[str, ...],
    metas: list[SourceMeta],
    *,
    word_limit: int,
    supplement: int = 0,
    withhold_first: bool = True,
    shorten: tuple[str, ...] = (),
) -> CheckedWriting:
    """Decision 16 on a reply's parts (pure; `write_checked` calls it after the writer).

    Design `summaries-long-cases`, decisions 3 to 5: the length is counted after the checks on the kept words; when a
    summary that is not withheld is over `word_limit × TOO_LONG_RATIO`, items of the parts in `shorten` are left out
    by `fit_history` (`checks.shortened`), and a summary still over is withheld `too_long`. `checks.words` holds the
    kept words (after the fit; for `too_long` the words that were over). The withheld rules count only removals by
    the checks.

    Design `summaries-no-court-wait-followups`: `supplement` is passed to `answer_checks.check` (decision 8); each
    kept item's added labels are stored as `added` and counted in `checks` as `supplemented` and `sources_added`.
    With `withhold_first` false (summaries; open question 1, the owner's answer (b)) the first sentence is removed
    like any other, and an order summary is still withheld (`no_decision`) when no sentence of its "decided" part
    remains."""
    from aslms.services.assistant_ollama import check_citations

    n = len(metas)
    invalid = 0
    items: list[tuple[str, str]] = []  # (part, cleaned item), in part order
    for key in order:
        for raw_item in parts.get(key) or []:
            clean, _cited, bad = check_citations(raw_item.replace("\n", " "), n)
            invalid += bad
            if clean:
                items.append((key, clean))
    joined_parts: list[str] = []
    spans: list[tuple[int, int]] = []
    pos = 0
    for _key, item in items:
        spans.append((pos, pos + len(item)))
        joined_parts.append(item)
        pos += len(item) + 1
    joined = "\n".join(joined_parts)
    texts = {i: m.checked_text for i, m in enumerate(metas, start=1)}
    outcomes = {i: m.outcome for i, m in enumerate(metas, start=1) if m.outcome}
    checked = answer_checks.check(
        joined, texts, rule_outcomes=outcomes, supplement=supplement, withhold_first=withhold_first
    )
    sentences = answer_checks.split_sentences(joined)
    removed = {i for i, _r in checked.removed}
    kept_by_item: dict[int, list[str]] = {}
    added_by_item: dict[int, list[str]] = {}
    for si, s in enumerate(sentences):
        if si in removed:
            continue
        owner = next((k for k, (a, b) in enumerate(spans) if a <= s.start < b + 1), None)
        if owner is not None:
            extra = checked.added.get(si)
            kept_by_item.setdefault(owner, []).append(
                answer_checks.with_added(s.text, extra) if extra else s.text
            )
            if extra:
                got = added_by_item.setdefault(owner, [])
                got.extend(f"S{k}" for k in extra if f"S{k}" not in got)
    withheld = checked.withheld
    if (
        withheld is None
        and DECIDED_PART in order
        and not any(kept_by_item.get(k) for k, (key, _item) in enumerate(items) if key == DECIDED_PART)
    ):
        withheld = "no_decision"
    ceiling = word_limit * TOO_LONG_RATIO
    shortened = 0
    words: int | None = None
    if withheld is None:
        words = kept_words(kept_by_item)
        if words > ceiling:
            fitted, shortened = fit_history(kept_by_item, items, metas, ceiling, shorten)
            if kept_words(fitted) > ceiling:
                withheld, shortened = "too_long", 0
            else:
                kept_by_item, words = fitted, kept_words(fitted)
    by_label = {m.label: m for m in metas}
    out_parts: list[dict[str, Any]] = []
    lines: list[str] = []
    cited: set[str] = set()
    quotes: dict[str, list[dict[str, Any]]] = {}
    if not withheld:
        for k, (key, _item) in enumerate(items):
            kept = kept_by_item.get(k)
            if not kept:
                continue  # an item left empty is dropped
            text_ = " ".join(kept)
            labels = list(dict.fromkeys(f"S{x}" for x in K.MARKER.findall(text_) if f"S{x}" in by_label))
            refs = []
            for label in labels:
                meta = by_label[label]
                ref = pinpoint(text_, meta)
                if ref is not None:
                    refs.append(ref)
                    if ref["exact"]:
                        quotes.setdefault(label, []).append(
                            {"src": ref["src"], "page": ref["page"], "exact": True}
                        )
            cited.update(labels)
            block = next((b for b in out_parts if b["key"] == key), None)
            if block is None:
                block = {"key": key, "items": []}
                out_parts.append(block)
            entry: dict[str, Any] = {"text": text_, "labels": labels, "refs": refs}
            if added_by_item.get(k):
                entry["added"] = added_by_item[k]  # stored for the trace, never returned by the API
            block["items"].append(entry)
            lines.append(text_)
    n_removed = len(checked.removed)
    note = (
        REMOVED_LINE.format(n=n_removed, sentences="sentence" if n_removed == 1 else "sentences")
        if n_removed and not withheld
        else None
    )
    citations = [citation_record(m, cited=m.label in cited, quotes=quotes.get(m.label)) for m in metas]
    return CheckedWriting(
        parts=out_parts,
        text="\n".join(lines),
        removed_note=note,
        cited=cited,
        checks={
            **checked.counts,
            "withheld": withheld,
            "invalid_markers": invalid,
            "supplemented": len(checked.added),
            "sources_added": sum(len(v) for v in checked.added.values()),
            "shortened": shortened,
            "words": words,
        },
        withheld=withheld,
        citations=citations,
        invalid_markers=invalid,
    )


async def write_checked(
    writer: CitedWriter,
    request: WriteRequest,
    metas: list[SourceMeta],
    *,
    order: tuple[str, ...],
    word_limit: int,
    supplement: int = 0,
    withhold_first: bool = True,
    shorten: tuple[str, ...] = (),
) -> CheckedWriting:
    """The writer's call (decision 15), then `check_parts` (with `supplement`, `withhold_first` and `shorten` passed
    through). Raises the connector's errors."""
    writing = await writer.write(request)
    out = check_parts(
        writing.parts,
        order,
        metas,
        word_limit=word_limit,
        supplement=supplement,
        withhold_first=withhold_first,
        shorten=shorten,
    )
    out.raw = writing.raw
    out.info = dict(writing.info or {})
    return out


# ------------------------------------------------------------------------------------------------ the passage view


def passage_from_citation(
    session: Any, citation: dict[str, Any], *, ref: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Decision 23 (moved unchanged from `assistant.passage_for`): the stored text of the cited page
    (`document_text.full_text` split at form feeds) with the passage and the matched quotes as offsets relative to
    that page; `text_changed` true (and no offset) when the order's text changed since. `ref` (a sentence's pinpointed
    paragraph, decision 16) is highlighted in place of the whole passage. The caller has checked the reader's right to
    the citation and that the document is a court order."""
    from sqlalchemy import select

    from aslms.domain.documents import DocumentText
    from aslms.services.assistant import current_text_hashes

    doc_id = uuid.UUID(str(citation["document_id"]))
    full = session.scalar(select(DocumentText.full_text).where(DocumentText.document_id == doc_id)) or ""
    current = current_text_hashes(session, {doc_id}).get(doc_id)
    changed = current != citation.get("text_sha256")
    pages = full.split("\f")
    span = (ref or {}).get("src") or citation["src"]
    s0, e0 = int(span[0]), int(span[1])
    fallback = (ref or {}).get("page") or citation.get("page") or 1
    page = full.count("\f", 0, s0) + 1 if not changed else int(fallback)
    page = max(1, min(page, len(pages)))
    start = sum(len(p) + 1 for p in pages[: page - 1])
    page_text = pages[page - 1]
    highlights: list[dict[str, Any]] = []
    if not changed:

        def clip(a: int, b: int) -> tuple[int, int] | None:
            a2, b2 = max(a, start) - start, min(b, start + len(page_text)) - start
            return (a2, b2) if b2 > a2 else None

        got = clip(s0, e0)
        if got:
            highlights.append({"start": got[0], "end": got[1], "kind": "passage", "exact": True})
        for q in citation.get("quotes") or []:
            if not q.get("src"):
                continue
            got = clip(int(q["src"][0]), int(q["src"][1]))
            if got:
                highlights.append(
                    {"start": got[0], "end": got[1], "kind": "quote", "exact": bool(q.get("exact"))}
                )
    return {
        "order_id": uuid.UUID(str(citation["order_id"])),
        "document_id": doc_id,
        "page": page,
        "page_count": len(pages),
        "page_text": page_text,
        "highlights": highlights,
        "text_changed": changed,
    }


__all__ = [
    "CUT_MARK",
    "CheckedWriting",
    "OrderPassage",
    "SourceMeta",
    "check_parts",
    "citation_record",
    "fit_history",
    "interim_passage",
    "judgment_passages",
    "number_sources",
    "order_passages",
    "passage_from_citation",
    "pinpoint",
    "write_checked",
]
