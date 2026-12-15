"""A precedent note put together by fixed rules (design `precedent-notes`, decisions 18 to 20 and 24). Pure: no database,
no model. The model writes only the entries; everything else here is written by ASLMS from held data.

- **Heading:** the AI label, the issue, the filters in words, the model and the date, and a count line.
- **Groups, the owner's "by year and outcome":** years ascending; inside a year the outcomes in the fixed order
  Allowed, Partly Allowed, Dismissed, Disposed Of, Withdrawn, Closed, Outcome Not Read (row 250's rule-read outcome);
  inside an outcome, by order date then case number. So the note reads in time order.
- **One entry:** its heading from held data only (case number, case type, form and date, judge, the rule-read outcome
  and Against the State), the common-judgment line, the checked Holding, Reasoning in Brief and Directions to the
  State, and the outcome and directions read by rule (each at most 300 characters, with its page).
- **Citations:** each `[Sn]` of an entry becomes a note-wide `[k]` in reading order; citation k names the order, the
  page of the cited source and its `src` span, and the matched quotes.
- **Copy text:** the label first, the issue, the date and model, the groups and entries with `[k]` markers, then the
  references in words; `copy_text_brief` drops the reasoning, for a note longer than a case note may be."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

LABEL = "AI Precedent Note: Check Against the Orders"
OUTCOME_ORDER = (
    "allowed",
    "partly_allowed",
    "dismissed",
    "disposed_of",
    "withdrawn",
    "closed",
    None,
)
OUTCOME_LABELS = {
    "allowed": "Allowed",
    "partly_allowed": "Partly Allowed",
    "dismissed": "Dismissed",
    "disposed_of": "Disposed Of",
    "withdrawn": "Withdrawn",
    "closed": "Closed",
    None: "Outcome Not Read",
}
FORM_LABELS = {"judgment": "Judgment", "final": "Final Order", "interim": "Interim Order"}
SAME_ORDER_NAMED = 10  # decision 19
RULE_FACT_CHARS = 300  # decision 19: each rule-read direction and the outcome text as printed
NOTE_MAX = 20_000  # notes.DEFAULT_NOTE_MAX: a case note's body
WITHHELD_LINE = "No statement supported by the order was written. Open the order to read it."
LEFT_OUT_LINE = "Left out by ASLMS: not supported by the order's text."
NO_DIRECTIONS_LINE = "The model wrote no directions; the directions read by rule are listed below."
NOT_RELEVANT_LINE = "The order was read and found not to decide this issue (the model's reading)."
NO_MATCH_LINE = "No precedent supported by the records was found for this issue."
CHANGED_LINE = "Some orders have changed since this note was written."
LEFT_OUT_REASONS = {
    "not_relevant": NOT_RELEVANT_LINE,
    "failed": "The order could not be written up (the local model did not answer in time or in the form asked).",
    "stale": "The order's text changed after the search, so it was not given to the model.",
}
STOP_REASONS = {
    "time_limit": "the time limit for one note was reached",
    "wall_limit": "the time limit for one note was reached",
    "interrupted": "the service was restarted",
    "model_unavailable": "the local model stopped answering",
}
MARKER = re.compile(r"\[S(\d+)\]")


@dataclass
class EntryFacts:
    """What ASLMS holds about one entry's order, never from the model: the case, the order and the rule-read facts.
    `ref_no` only when the reader may open the case."""

    case_id: uuid.UUID
    case_no: str | None
    case_type: str | None
    ref_no: str | None
    judge: str | None
    outcome_text: str | None = None
    outcome_page: int | None = None
    directions: list[dict[str, Any]] = field(default_factory=list)
    same_case_nos: list[str] = field(default_factory=list)


def _v(x: Any) -> Any:
    return getattr(x, "value", x)


def date_words(d: date | datetime | None) -> str | None:
    if d is None:
        return None
    return f"{d.day} {d.strftime('%b %Y')}"


def clip(text_: str | None, n: int = RULE_FACT_CHARS) -> str | None:
    if not text_:
        return None
    t = re.sub(r"\s+", " ", text_).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def filters_words(filters: dict[str, Any] | None) -> str:
    """The note's filters in words (decision 18)."""
    f = filters or {}
    forms = f.get("forms") or ["judgment", "final"]
    bits = [" and ".join(FORM_LABELS.get(x, x) + "s" for x in forms)]
    if f.get("outcomes"):
        bits.append("outcome " + " or ".join(OUTCOME_LABELS.get(o, o) for o in f["outcomes"]))
    if f.get("against_state"):
        bits.append("against the State")
    if f.get("cites"):
        bits.append(f"citing {f['cites']}")
    if f.get("act"):
        bits.append(f"under the act {f['act']}")
    if f.get("from") and f.get("to"):
        bits.append(f"dated {f['from']} to {f['to']}")
    elif f.get("from"):
        bits.append(f"dated from {f['from']}")
    elif f.get("to"):
        bits.append(f"dated up to {f['to']}")
    return "Substantive " + ", ".join(bits) + "."


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {many or one + 's'}"


def count_line(states: list[str], kind: str | None) -> str:
    """Decision 18: the count line, written by ASLMS."""
    n = len(states)
    parts = [f"{states.count('written')} written up"]
    if states.count("not_relevant"):
        parts.append(f"{states.count('not_relevant')} found not to decide this issue")
    if states.count("withheld"):
        parts.append(f"{states.count('withheld')} withheld by the checks")
    if states.count("failed"):
        parts.append(f"{states.count('failed')} could not be written up")
    if states.count("stale"):
        parts.append(f"{states.count('stale')} changed since the search")
    found = (
        "Found by meaning and word search."
        if kind == "hybrid"
        else "Found by word search only (the meaning search was not available)."
    )
    return f"{_plural(n, 'order')} read: {', '.join(parts)}. {found}"


def _heading(e: Any, f: EntryFacts) -> str:
    bits = [f.case_no or "Case number not known"]
    if f.case_type:
        bits.append(f.case_type)
    form = FORM_LABELS.get(str(_v(e.form)), "Order")
    when = date_words(e.order_date)
    bits.append(f"{form} of {when}" if when else form)
    if f.judge:
        bits.append(f.judge)
    bits.append(f"Outcome: {OUTCOME_LABELS.get(_v(e.outcome), 'Outcome Not Read')} (Read by Rule)")
    if e.against_state:
        bits.append("Against the State (Read by Rule)")
    return " · ".join(bits)


def _year(e: Any) -> int | None:
    return e.order_date.year if e.order_date else None


def _sort_key(e: Any, f: EntryFacts) -> tuple:
    return (
        _year(e) is None,
        _year(e) or 0,
        OUTCOME_ORDER.index(_v(e.outcome)) if _v(e.outcome) in OUTCOME_ORDER else len(OUTCOME_ORDER),
        e.order_date or date.max,
        f.case_no or "",
        e.seq,
    )


def render(
    note: Any,
    version: Any,
    entries: list[Any],
    facts: dict[int, EntryFacts],
    *,
    changed: set[int] | None = None,
    versions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The note view of decisions 18 to 20 (`changed`: the seqs whose order's text has changed since)."""
    changed = changed or set()
    shown = [e for e in entries if _v(e.state) in ("written", "withheld")]
    left = [e for e in entries if _v(e.state) not in ("written", "withheld")]
    shown.sort(key=lambda e: _sort_key(e, facts[e.seq]))
    citations: list[dict[str, Any]] = []
    numbers: dict[tuple[int, int], int] = {}

    def renumber(e: Any, text_: str | None) -> str | None:
        if text_ is None:
            return None

        def one(m: re.Match) -> str:
            n = int(m.group(1))
            key = (e.seq, n)
            if key not in numbers:
                numbers[key] = len(numbers) + 1
                citations.append(_citation(e, n, numbers[key], facts[e.seq], e.seq in changed))
            return f"[{numbers[key]}]"

        return MARKER.sub(one, text_)

    groups: list[dict[str, Any]] = []
    for e in shown:
        f = facts[e.seq]
        year = _year(e)
        outcome = _v(e.outcome)
        if not groups or groups[-1]["year"] != year:
            groups.append({"year": year, "outcomes": []})
        outs = groups[-1]["outcomes"]
        if not outs or outs[-1]["outcome"] != outcome:
            outs.append(
                {"outcome": outcome, "label": OUTCOME_LABELS.get(outcome, "Outcome Not Read"), "entries": []}
            )
        written = _v(e.state) == "written"
        # citation numbers in reading order: the holding, then the reasoning, then the directions
        holding = renumber(e, e.holding) if written else None
        reasoning = renumber(e, e.reasoning) if written else None
        directions = renumber(e, e.directions) if written else None
        withheld = list(e.fields_withheld or [])
        note_line = None
        if written and not e.directions and "directions" not in withheld and f.directions:
            note_line = NO_DIRECTIONS_LINE
        outs[-1]["entries"].append(
            {
                "seq": e.seq,
                "state": _v(e.state),
                "heading": _heading(e, f),
                "case": {"id": f.case_id, "ref_no": f.ref_no, "case_no": f.case_no, "case_type": f.case_type},
                "order": {
                    "id": e.order_id,
                    "date": e.order_date,
                    "form": _v(e.form),
                    "judge": f.judge,
                    "outcome": outcome,
                    "outcome_label": OUTCOME_LABELS.get(outcome, "Outcome Not Read"),
                    "against_state": bool(e.against_state),
                },
                "same_order": {
                    "count": int(e.same_words_in or 0),
                    "case_nos": list(f.same_case_nos[:SAME_ORDER_NAMED]),
                },
                "holding": holding,
                "reasoning": reasoning,
                "directions": directions,
                "fields_withheld": withheld,
                "withheld_line": None if written else WITHHELD_LINE,
                "left_out_line": LEFT_OUT_LINE if withheld else None,
                "directions_line": note_line,
                "text_changed": e.seq in changed,
                "rule_facts": {
                    "outcome_text": clip(f.outcome_text),
                    "outcome_page": f.outcome_page,
                    "directions": [
                        {"text": clip(d.get("text")), "page": d.get("page")}
                        for d in f.directions
                        if d.get("text")
                    ],
                },
            }
        )
    left_out = [
        {
            "seq": e.seq,
            "state": _v(e.state),
            "case_no": facts[e.seq].case_no if e.seq in facts else None,
            "order_id": e.order_id,
            "order_date": e.order_date,
            "form": _v(e.form),
            "reason": LEFT_OUT_REASONS.get(_v(e.state), ""),
        }
        for e in sorted(left, key=lambda x: x.seq)
    ]
    states = [_v(e.state) for e in entries]
    retrieval = version.retrieval or {}
    heading_lines = [
        LABEL,
        f"Issue: {note.issue}",
        filters_words(note.filters),
    ]
    if version.model:
        when = date_words(version.finished_at or version.started_at or version.queued_at)
        heading_lines.append(f"Written by the local model {version.model} on {when}.")
    if entries:
        heading_lines.append(count_line(states, retrieval.get("kind")))
    state = _v(version.state)
    if state == "no_match":
        heading_lines.append(NO_MATCH_LINE)
    if version.cut_short:
        heading_lines.append(
            f"Stopped after {_plural(int(version.orders_done or 0), 'order')} of {int(version.orders_planned or 0)}: "
            f"{STOP_REASONS.get(version.stop_reason, 'it was stopped')}."
        )
    any_changed = bool(changed & {e.seq for e in shown})
    if any_changed:
        heading_lines.append(CHANGED_LINE)
    view = {
        "label": LABEL,
        "heading_lines": heading_lines,
        "groups": groups,
        "left_out": left_out,
        "citations": citations,
        "text_changed": any_changed,
        "versions": list(versions or []),
    }
    view["copy_text"] = copy_text(view, brief=False)
    view["copy_text_brief"] = copy_text(view, brief=True)
    return view


def _citation(e: Any, n: int, k: int, f: EntryFacts, changed: bool) -> dict[str, Any]:
    src = next((s for s in (e.sources or []) if int(s.get("n") or 0) == n), None) or {}
    quotes = [
        {"src": q.get("src"), "page": q.get("page"), "exact": bool(q.get("exact"))}
        for q in ((e.quotes or {}).get(f"S{n}") or [])
        if q.get("src")
    ]
    return {
        "k": k,
        "seq": e.seq,
        "n": n,
        "order_id": e.order_id,
        "document_id": e.document_id,
        "case_no": f.case_no,
        "order_date": e.order_date,
        "form": _v(e.form),
        "page": src.get("page"),
        "page_to": src.get("page_to"),
        "src": src.get("src"),
        "quotes": [] if changed else quotes,
        "text_changed": changed,
    }


def reference_words(c: dict[str, Any]) -> str:
    """ "[3] WP(C)/7013/2024, Judgment of 12 Mar 2025, page 14", as the Assistant's Copy to Note writes them."""
    form = FORM_LABELS.get(c.get("form") or "", "Order")
    when = date_words(c.get("order_date"))
    bits = [c.get("case_no") or "Case number not known", f"{form} of {when}" if when else form]
    if c.get("page"):
        bits.append(f"page {c['page']}")
    return f"[{c['k']}] " + ", ".join(bits)


def copy_text(view: dict[str, Any], *, brief: bool) -> str:
    """Decision 24: the AI label first, the heading, the groups and entries with `[k]` markers, then the references in
    words. `brief`: headings, holdings and directions, no reasoning."""
    lines: list[str] = list(view["heading_lines"])
    if brief:
        lines.append("Brief copy: the reasoning of each order is left out.")
    for g in view["groups"]:
        lines.append("")
        lines.append(str(g["year"]) if g["year"] is not None else "Date Not Known")
        for o in g["outcomes"]:
            lines.append(f"{o['label']} (Read by Rule)")
            for e in o["entries"]:
                lines.append("")
                lines.append(e["heading"])
                if e["same_order"]["count"]:
                    named = ", ".join(e["same_order"]["case_nos"])
                    lines.append(
                        f"The same order was passed in {_plural(e['same_order']['count'], 'other case')}"
                        + (f": {named}." if named else ".")
                    )
                if e["state"] != "written":
                    lines.append(e["withheld_line"])
                else:
                    lines.append(f"Holding: {e['holding']}")
                    if not brief:
                        if e["reasoning"]:
                            lines.append(f"Reasoning in Brief: {e['reasoning']}")
                        elif "reasoning" in e["fields_withheld"]:
                            lines.append(f"Reasoning in Brief: {LEFT_OUT_LINE}")
                    if e["directions"]:
                        lines.append(f"Directions to the State: {e['directions']}")
                    elif "directions" in e["fields_withheld"]:
                        lines.append(f"Directions to the State: {LEFT_OUT_LINE}")
                    elif e["directions_line"]:
                        lines.append(e["directions_line"])
                facts = e["rule_facts"]
                if facts["outcome_text"] or facts["directions"]:
                    lines.append("From the order, read by rule:")
                    if facts["outcome_text"]:
                        page = f" (page {facts['outcome_page']})" if facts["outcome_page"] else ""
                        lines.append(f"- Outcome: {facts['outcome_text']}{page}")
                    for d in facts["directions"]:
                        page = f" (page {d['page']})" if d.get("page") else ""
                        lines.append(f"- Direction: {d['text']}{page}")
    if view["left_out"]:
        lines.append("")
        lines.append("Read and Left Out")
        for x in view["left_out"]:
            form = FORM_LABELS.get(x.get("form") or "", "Order")
            when = date_words(x.get("order_date"))
            lines.append(f"- {x.get('case_no') or 'Case number not known'}, {form} of {when}: {x['reason']}")
    if view["citations"]:
        lines.append("")
        lines.append("References")
        lines.extend(reference_words(c) for c in view["citations"])
    return "\n".join(lines).strip() + "\n"


__all__ = [
    "LABEL",
    "NO_MATCH_LINE",
    "OUTCOME_LABELS",
    "OUTCOME_ORDER",
    "EntryFacts",
    "copy_text",
    "count_line",
    "render",
]
