"""What a summary is written from (design `similar-and-summaries`, decisions 2, 12, 13 and 17). Court tables only:
`cases`, `courts`, `case_parties`, `case_acts`, `orders`, `order_sections`, `documents` and `document_text` (a unit test
scans this module's SQL and imports). Never filings, notes, file movement, remarks, department documents, drafts, the
owner, custody, stage, the next hearing or a `ref_no`.

- `case_details_text`: the stable court-public facts (decision 12), with the SHA-256 that is one part of the
  fingerprint. The next and last hearing, purpose, bench, coram, listings, advocates and the CNR are left out on
  purpose: they change without an order, and a summary must never state a next date.
- `case_sources`: S1 Case Details, then every order oldest first within the budget (decision 13): an interim order or
  an off-template reading as one passage, a judgment's or final order's passages by part; left out one at a time when
  the whole does not fit (procedural orders oldest first, then the parts of judgments beyond their conclusion and
  issues, then substantive interim orders oldest first; the latest order never), each left-out order recorded with its
  reason (`procedural_left_out`, `did_not_fit`, `no_text`, `text_changed`, or `not_read_yet` for an order with no
  reading that arrived within `SUMMARY_WAIT_HOURS` and whose PDF, text or reading is still coming: design
  `summaries-no-court-wait`, decision 4, by `model_gate.ORDER_WAITING_SQL`).
- `order_sources`: S1 Case Details and one judgment's or final order's passages with the whole budget.
- `fingerprint`: decision 17's `orders_sha256`, `details_sha256` and `sources_sha256`, one indexed query."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from aslms.services import cited_writing as cw
from aslms.services import research_search as rsearch
from aslms.services.model_gate import ORDER_WAITING_SQL

PARTIES_PER_SIDE = 20
CHARS_PER_TOKEN = 3  # the assistant's ratio
CONTEXT_MARGIN_TOKENS = 600
SOURCE_OVERHEAD = 8  # "[Sn] " and the line breaks around each source


class NotSummarised(LookupError):
    """Only a judgment or a final order with a current reading gets an order summary (404 `not_summarised`)."""


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _date(d: date | None) -> str | None:
    return d.strftime("%d.%m.%Y") if d else None


# ------------------------------------------------------------------------------------------------ Case Details

_CASE_SQL = """
    SELECT c.id, c.case_no_text, c.case_type_text, coalesce(c.reg_year, c.filing_year) AS year,
           coalesce(c.court_est_name, ct.name) AS court, c.filing_no_text, c.filing_date, c.registration_date,
           c.category, c.sub_category, c.status::text AS status, c.disposal_date, c.disposal_nature,
           c.date_judgement_pronounced, c.date_judgement_reserved, c.petitioner_summary, c.respondent_summary
    FROM cases c JOIN courts ct ON ct.id = c.court_id
    WHERE c.id = :id
"""


def _side(names: list[str]) -> str:
    names = [n.strip() for n in names if n and n.strip()]
    if len(names) <= PARTIES_PER_SIDE:
        return "; ".join(names)
    return "; ".join(names[:PARTIES_PER_SIDE]) + f" and {len(names) - PARTIES_PER_SIDE} more"


def details_text(case: dict[str, Any], parties: dict[str, list[str]], acts: list[str]) -> str:
    """Decision 12, in this order (pure): the case number, type and year, and the court; the filing number and date
    and the registration date; the court's category; the acts and sections as listed; the parties by role (at most 20
    a side, then "and N more"; else the summaries); the status, disposal date and nature, and the judgment's
    pronounced and reserved dates."""
    lines: list[str] = []
    head = [f"Case number: {case.get('case_no_text') or '-'}"]
    if case.get("case_type_text"):
        head.append(f"Case type: {case['case_type_text']}")
    if case.get("year"):
        head.append(f"Year: {case['year']}")
    head.append(f"Court: {case.get('court') or 'Gauhati High Court'}")
    lines.append("; ".join(head))
    filing = []
    if case.get("filing_no_text"):
        filing.append(f"Filing number: {case['filing_no_text']}")
    if case.get("filing_date"):
        filing.append(f"Filed on: {_date(case['filing_date'])}")
    if case.get("registration_date"):
        filing.append(f"Registered on: {_date(case['registration_date'])}")
    if filing:
        lines.append("; ".join(filing))
    category = " / ".join(str(case[k]).strip() for k in ("category", "sub_category") if case.get(k))
    if category:
        lines.append(f"Category: {category}")
    acts = [a.strip() for a in acts if a and a.strip()]
    if acts:
        lines.append("Acts: " + "; ".join(dict.fromkeys(acts)))
    pets = parties.get("petitioner") or (
        [case["petitioner_summary"]] if case.get("petitioner_summary") else []
    )
    ress = parties.get("respondent") or (
        [case["respondent_summary"]] if case.get("respondent_summary") else []
    )
    if pets:
        lines.append("Petitioners: " + _side(pets))
    if ress:
        lines.append("Respondents: " + _side(ress))
    status = [f"Status: {str(case.get('status') or 'unknown').replace('_', ' ').title()}"]
    if case.get("disposal_date"):
        status.append(f"Disposed on: {_date(case['disposal_date'])}")
    if case.get("disposal_nature"):
        status.append(f"Disposal: {case['disposal_nature']}")
    if case.get("date_judgement_reserved"):
        status.append(f"Judgment reserved on: {_date(case['date_judgement_reserved'])}")
    if case.get("date_judgement_pronounced"):
        status.append(f"Judgment pronounced on: {_date(case['date_judgement_pronounced'])}")
    lines.append("; ".join(status))
    return "\n".join(lines)


def case_details_text(session: Session, case_id: uuid.UUID) -> tuple[str, str]:
    """The Case Details text of one case and its SHA-256 (`details_sha256`)."""
    row = session.execute(text(_CASE_SQL), {"id": case_id}).mappings().first()
    if row is None:
        raise LookupError("no such case")
    parties: dict[str, list[str]] = {"petitioner": [], "respondent": []}
    for role, name in session.execute(
        text(
            "SELECT role::text, name FROM case_parties WHERE case_id = :id AND is_current ORDER BY role, party_no, id"
        ),
        {"id": case_id},
    ).all():
        parties["petitioner" if role == "petitioner" else "respondent"].append(name)
    acts = [
        f"{name} {section}".strip()
        for name, section in session.execute(
            text(
                "SELECT act_name_as_listed, section FROM case_acts WHERE case_id = :id ORDER BY created_at, id"
            ),
            {"id": case_id},
        ).all()
    ]
    body = details_text(dict(row), parties, acts)
    return body, sha256(body)


def details_meta(session: Session, case_id: uuid.UUID) -> tuple[cw.SourceMeta, str]:
    body, digest = case_details_text(session, case_id)
    number = session.scalar(
        text("SELECT coalesce(case_no_text, cnr) FROM cases WHERE id = :id"), {"id": case_id}
    )
    meta = cw.SourceMeta(
        kind="case_details",
        header=f"Case Details (Court Record), {number or 'case'}",
        text=body,
        case_id=case_id,
    )
    return meta, digest


# ------------------------------------------------------------------------------------------------ orders

_ORDERS_SQL = """
    SELECT o.id AS order_id, o.order_date, o.order_no, o.kind::text AS kind, o.document_id, o.created_at,
           o.order_judge_name, d.text_status::text AS text_status,
           s.id AS reading_id, s.form::text AS form, s.procedural, s.layout::text AS layout,
           ('off_template' = ANY(s.flags::text[])) AS off_template, s.body_text, s.paragraphs, s.pdf_sha256,
           s.text_sha256, s.parser_version, s.outcome::text AS outcome,
           (t.document_id IS NOT NULL AND encode(sha256(convert_to(t.full_text, 'UTF8')), 'hex') = s.text_sha256)
               AS fresh,
           k.case_no_text, k.cnr, k.coram, k.case_type_text, k.category, k.sub_category,
           ({waiting}) AS waiting
    FROM orders o
    JOIN cases k ON k.id = o.case_id
    LEFT JOIN documents d ON d.id = o.document_id
    LEFT JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL
    LEFT JOIN document_text t ON t.document_id = s.document_id
    WHERE {where}
    ORDER BY o.order_date, o.order_no, o.id
"""

_FINGERPRINT_SQL = """
    SELECT o.id, s.id AS reading_id, s.text_sha256, s.pdf_sha256
    FROM orders o LEFT JOIN order_sections s ON s.order_id = o.id AND s.replaced_at IS NULL
    WHERE o.case_id = :case_id
    ORDER BY o.id
"""


def orders_digest(rows: list[tuple[Any, Any]]) -> str:
    """Decision 17 (pure): the case's orders sorted by id, each `order_id:text_sha256`, `none` for an order with no
    current reading yet, so a new order changes it at once, before its PDF or text arrives."""
    parts = [f"{oid}:{sha or 'none'}" for oid, sha in sorted(rows, key=lambda r: str(r[0]))]
    return sha256("|".join(parts))


def sources_digest(subject: str, orders_sha256: str, details_sha256: str | None) -> str:
    return sha256(f"{subject}|{orders_sha256}|{details_sha256 or ''}")


@dataclass(frozen=True)
class Fingerprint:
    orders_sha256: str
    details_sha256: str | None
    sources_sha256: str


def fingerprint(
    session: Session, *, case_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None
) -> Fingerprint:
    """Decision 17: the current fingerprint of a case summary (`case_id`) or of an order summary (`order_id`: its
    reading, text and PDF fingerprints)."""
    if order_id is not None:
        row = session.execute(
            text(
                "SELECT s.id, s.text_sha256, s.pdf_sha256 FROM order_sections s "
                "WHERE s.order_id = :id AND s.replaced_at IS NULL"
            ),
            {"id": order_id},
        ).first()
        digest = sha256(f"{order_id}:{row[0]}:{row[1]}:{row[2]}" if row else f"{order_id}:none")
        return Fingerprint(digest, None, sources_digest("order", digest, None))
    assert case_id is not None
    rows = session.execute(text(_FINGERPRINT_SQL), {"case_id": case_id}).all()
    digest = orders_digest([(r.id, r.text_sha256) for r in rows])
    _body, details = case_details_text(session, case_id)
    return Fingerprint(digest, details, sources_digest("case", digest, details))


# ------------------------------------------------------------------------------------------------ the budget


def budget_chars(cfg: Any, prompt_chars: int) -> int:
    """Decision 13: `SUMMARY_SOURCE_CHARS`, capped by the context: (num_ctx − 600 − `SUMMARY_NUM_PREDICT` − the
    prompt's own tokens) × 3 characters a token."""
    num_ctx = int(getattr(cfg, "assistant_ollama_num_ctx", 16384))
    predict = int(getattr(cfg, "summary_num_predict", 1500))
    cap = (num_ctx - CONTEXT_MARGIN_TOKENS - predict - prompt_chars // CHARS_PER_TOKEN) * CHARS_PER_TOKEN
    return max(2_000, min(int(getattr(cfg, "summary_source_chars", 36_000)), cap))


@dataclass
class _Order:
    row: Any
    kind: str  # procedural | interim | judgment | none
    passages: list[cw.OrderPassage] = field(default_factory=list)
    left_out: str | None = None

    @property
    def chars(self) -> int:
        return sum(p.chars + SOURCE_OVERHEAD + 200 for p in self.passages)  # 200: a generous header


@dataclass
class SourceSet:
    """Numbered sources (S1 Case Details), what was given and left out, and the fingerprints."""

    metas: list[cw.SourceMeta]
    sources: dict[str, Any]
    orders_sha256: str
    details_sha256: str | None
    sources_sha256: str

    @property
    def orders_given(self) -> int:
        return int(self.sources.get("orders_given") or 0)

    @property
    def orders_total(self) -> int:
        return int(self.sources.get("orders_total") or 0)


def _classify(row: Any) -> str:
    if row.reading_id is None:
        return "none"
    if row.form == "interim" or row.off_template:
        return "procedural" if (row.procedural and row.form == "interim") else "interim"
    return "judgment"


def _meta(row: Any, p: cw.OrderPassage) -> cw.SourceMeta:
    line = rsearch.full_context_line(row, p.part, p.labels, (p.page, p.page_to))
    return cw.SourceMeta(
        kind="court_order",
        header=f"Court Order (Court Record): {line}",
        text=p.text,
        order_id=row.order_id,
        reading_id=row.reading_id,
        document_id=row.document_id,
        order_date=row.order_date,
        form=row.form,
        pdf_sha256=row.pdf_sha256,
        text_sha256=row.text_sha256,
        parser_version=row.parser_version,
        outcome=row.outcome if row.form in ("judgment", "final") else None,
        passage=p,
        procedural=bool(row.procedural),  # design summaries-long-cases, decision 4
    )


def _fit(orders: list[_Order], room: int) -> None:
    """Decision 13: leave out one at a time until the passages fit `room`; the latest order is never left out."""
    given = [o for o in orders if o.left_out is None]
    latest = given[-1] if given else None

    def total() -> int:
        return sum(o.chars for o in orders if o.left_out is None)

    for o in [o for o in given if o.kind == "procedural" and o is not latest]:
        if total() <= room:
            return
        o.left_out = "procedural_left_out"
    for o in [o for o in given if o.kind == "judgment"]:
        extra = [p for p in o.passages if not p.core]
        for p in reversed(extra):
            if total() <= room:
                return
            o.passages.remove(p)
    for o in [o for o in given if o.kind == "interim" and o is not latest]:
        if total() <= room:
            return
        o.left_out = "did_not_fit"
    for o in [o for o in given if o is not latest and o.left_out is None]:  # still over: older judgments too
        if total() <= room:
            return
        o.left_out = "did_not_fit"


def _record(o: _Order) -> dict[str, Any]:
    r = o.row
    return {
        "order_id": str(r.order_id),
        "order_date": r.order_date.isoformat() if r.order_date else None,
        "reading_id": str(r.reading_id) if r.reading_id else None,
        "text_sha256": r.text_sha256,
        "pdf_sha256": r.pdf_sha256,
        "given": o.left_out is None,
        "left_out": o.left_out,
        "passages": len(o.passages) if o.left_out is None else 0,
    }


def case_sources(
    session: Session, case_id: uuid.UUID, budget: int, *, wait_hours: int, cap: int = cw.DEFAULT_CAP
) -> SourceSet:
    """Decision 13 for one case: S1 Case Details, then the orders oldest first within `budget` characters. An order
    with no reading is left out as `not_read_yet` while it is still arriving (within `wait_hours`), else `no_text`."""
    details, details_sha = details_meta(session, case_id)
    rows = session.execute(
        text(_ORDERS_SQL.format(where="o.case_id = :case_id", waiting=ORDER_WAITING_SQL)),
        {"case_id": case_id, "wait_hours": int(wait_hours)},
    ).all()
    orders = [_Order(r, _classify(r)) for r in rows]
    for o in orders:
        if o.kind == "none":
            o.left_out = "not_read_yet" if o.row.waiting else "no_text"
        elif not o.row.fresh:
            o.left_out = "text_changed"
    judgments = [o for o in orders if o.left_out is None and o.kind == "judgment"]
    share = cw.ORDER_SHARE_MAX if len(judgments) < 2 else min(cw.ORDER_SHARE_MAX, budget // 2)
    for o in orders:
        if o.left_out is not None:
            continue
        r = o.row
        o.passages = cw.order_passages(r.form, r.body_text or "", r.paragraphs or [], bool(r.off_template), share,
                                       cap=cap)  # fmt: skip
        if not o.passages:
            o.left_out = "no_text"
    _fit(orders, max(0, budget - len(details.text) - 200))
    metas = [details]
    for o in orders:
        if o.left_out is None:
            metas.extend(_meta(o.row, p) for p in o.passages)
    cw.number_sources(metas)
    digest = orders_digest([(o.row.order_id, o.row.text_sha256) for o in orders])
    sources = {
        "details_sha256": details_sha,
        "orders": [_record(o) for o in orders],
        "orders_total": len(orders),
        "orders_given": sum(1 for o in orders if o.left_out is None),
        "budget_chars": budget,
    }
    return SourceSet(metas, sources, digest, details_sha, sources_digest("case", digest, details_sha))


def order_sources(
    session: Session, order_id: uuid.UUID, budget: int, *, cap: int = cw.DEFAULT_CAP
) -> SourceSet:
    """Decision 13 for one judgment or final order: S1 Case Details and the order's passages with the whole budget.
    `NotSummarised` for an interim order or an order with no current reading."""
    rows = session.execute(
        text(_ORDERS_SQL.format(where="o.id = :order_id", waiting="NULL::boolean")), {"order_id": order_id}
    ).all()
    if not rows or rows[0].reading_id is None or rows[0].form not in ("judgment", "final"):
        raise NotSummarised("only a judgment or a final order is summarised")
    r = rows[0]
    case_id = session.scalar(text("SELECT case_id FROM orders WHERE id = :id"), {"id": order_id})
    details, _details_sha = details_meta(session, case_id)
    room = max(2_000, budget - len(details.text) - 200)
    if r.off_template:
        passages = [cw.interim_passage(r.body_text or "", r.paragraphs or [])]
    else:
        passages = cw.judgment_passages(r.body_text or "", r.paragraphs or [], room, cap=cap)
    left_out = None if r.fresh and passages else ("text_changed" if not r.fresh else "no_text")
    metas = [details] + ([_meta(r, p) for p in passages] if left_out is None else [])
    cw.number_sources(metas)
    fp = fingerprint(session, order_id=order_id)
    o = _Order(r, "judgment", passages if left_out is None else [], left_out)
    sources = {
        "details_sha256": None,
        "orders": [_record(o)],
        "orders_total": 1,
        "orders_given": 0 if left_out else 1,
        "budget_chars": budget,
    }
    return SourceSet(metas, sources, fp.orders_sha256, None, fp.sources_sha256)


def order_form(session: Session, order_id: uuid.UUID) -> str | None:
    """The current reading's form of an order (None without a reading)."""
    return session.scalar(
        text("SELECT form::text FROM order_sections WHERE order_id = :id AND replaced_at IS NULL"),
        {"id": order_id},
    )


__all__ = [
    "Fingerprint",
    "NotSummarised",
    "SourceSet",
    "budget_chars",
    "case_details_text",
    "case_sources",
    "details_text",
    "fingerprint",
    "order_form",
    "order_sources",
    "orders_digest",
]
