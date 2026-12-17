"""Unit tests of similar cases and case summaries (design `similar-and-summaries`, "Tests", unit; no database, no model).

The checks of the cited writing, the passages and their budget, the Case Details text, the model gate, the constants
and the source scans that keep the writer to court information and away from the case records."""

from __future__ import annotations

import ast
import asyncio
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from aslms.core.config import Settings
from aslms.services import case_vectors, model_gate, similar_cases
from aslms.services import cited_writing as cw
from aslms.services import summaries as sm
from aslms.services import summary_sources as ss
from aslms.services.assistant_ollama import OllamaConnector
from tests.redis_stub import RedisStub

ASLMS = Path(__file__).resolve().parents[2] / "aslms"
SERVICES = ASLMS / "services"

BODY = (
    "1.      Heard learned counsel for the parties.\n"
    "2.      The respondents are directed to release the retiral benefits of the petitioner within 60 (sixty) "
    "days.\n"
    "3.      The petition stands disposed of.\n"
)


def _paras(body: str) -> list[dict]:
    out, pos = [], 0
    for i, line in enumerate(body.splitlines(keepends=True), start=1):
        out.append(
            {"i": i, "txt": [pos, pos + len(line.rstrip())], "page": i, "src": [100 + pos, 100 + pos + 10]}
        )
        pos += len(line)
    return out


def _metas() -> list[cw.SourceMeta]:
    p = cw.interim_passage(BODY, _paras(BODY))
    details = cw.SourceMeta(
        kind="case_details",
        header="Case Details",
        text="Case number: WP(C)/1/2025; Court: Gauhati High Court",
    )
    order = cw.SourceMeta(
        kind="court_order", header="Court Order (Court Record): 12-03-2025", text=p.text, passage=p
    )
    return cw.number_sources([details, order])


# ------------------------------------------------------------------------------------------------ case vectors


def test_case_vector_recipe_sql_text():
    sql = " ".join(case_vectors.SYNC_SQL.split())
    assert case_vectors.CASE_VECTOR_RECIPE == 1
    assert "ARRAY(SELECT DISTINCT e.id FROM orders o" in sql  # distinct order vectors
    assert "AND NOT s.procedural" in sql and "s.replaced_at IS NULL" in sql  # current, substantive readings
    assert sql.count("e.retired_at IS NULL") >= 2 and "e.model_key = :key" in sql  # live key only
    assert "SELECT avg(e.embedding) AS avgv" in sql
    assert "ELSE l2_normalize(se.embedding + l2_normalize(ov.avgv))" in sql
    assert "WHEN cardinality(t.order_ids) = 0 THEN l2_normalize(se.embedding)" in sql  # sheet only
    assert "WHEN t.sheet_id IS NULL THEN l2_normalize(ov.avgv)" in sql  # orders only
    assert "WHERE sheet_id IS NOT NULL OR cardinality(order_ids) > 0" in sql  # neither: no row
    assert "IS DISTINCT FROM EXCLUDED.inputs_sha256" in sql  # an unchanged fingerprint writes nothing
    assert "DELETE" not in case_vectors.SYNC_SQL.upper() and "DELETE" not in case_vectors.EMPTY_SQL.upper()


def test_uuid7_floor_orders_ids_by_time():
    at = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
    lo = case_vectors.uuid7_floor(at)
    assert lo.hex[12] == "7"  # the version nibble; the rest zero, below every real id of that millisecond
    assert (
        case_vectors.uuid7_floor(at - timedelta(milliseconds=1))
        < lo
        < case_vectors.uuid7_floor(at + timedelta(milliseconds=1))
    )
    assert int(lo.hex[:12], 16) == int(at.timestamp() * 1000)


def test_similar_constants():
    assert similar_cases.CANDIDATES == 50 and similar_cases.RRF_K == 60
    assert Settings(_env_file=None).similar_cases_top == 10


# ------------------------------------------------------------------------------------------------ Case Details


def test_details_text_stable_fields():
    case = {
        "case_no_text": "WP(C)/1/2025",
        "case_type_text": "WP(C)",
        "year": 2025,
        "filing_no_text": "WP(C)/100/2025",
        "filing_date": date(2025, 1, 3),
        "category": "Service",
        "status": "pending",
        # never part of the text, though present
        "cnr": "ASHC010000012025",
        "ref_no": "ASLMS/GHC/CASE/2025/000001",
        "next_hearing_on": date(2026, 12, 1),
        "last_hearing_on": date(2026, 11, 1),
        "coram": "HON'BLE MR. JUSTICE X",
        "bench": "Court No. 5",
        "advocates": "Mr. Y",
    }
    pets = [f"PETITIONER {n}" for n in range(25)]
    out = ss.details_text(
        case, {"petitioner": pets, "respondent": ["THE STATE OF ASSAM"]}, ["Constitution, Art 226"]
    )
    assert "Case number: WP(C)/1/2025" in out and "Filing number: WP(C)/100/2025" in out
    assert "PETITIONER 19" in out and "PETITIONER 20" not in out and "and 5 more" in out
    for word in (
        "ASHC010000012025",
        "ASLMS/",
        "2026",
        "JUSTICE",
        "Court No.",
        "Mr. Y",
        "Next",
        "Coram",
        "CNR",
    ):
        assert word not in out, word
    assert ss.details_text(case, {}, []) == ss.details_text(
        dict(case, next_hearing_on=date(2027, 1, 1)), {}, []
    )


# ------------------------------------------------------------------------------------------------ passages


def test_interim_over_4000_cut_marked():
    lines = [
        f"{n}.      " + ("The respondents shall consider the representation in accordance with law. " * 3)
        for n in range(1, 41)
    ]
    body = "\n".join(lines) + "\n"
    assert len(body) > cw.INTERIM_MAX
    p = cw.interim_passage(body, _paras(body))
    assert cw.CUT_MARK in p.text and len(p.segments) == 2
    assert p.chars <= cw.INTERIM_MAX + len(cw.CUT_MARK) + 2
    assert p.text.startswith("1.") and p.text.rstrip().endswith(lines[-1].rstrip())
    assert p.segments[0][1] <= p.segments[1][0]
    short = cw.interim_passage(BODY, _paras(BODY))
    assert cw.CUT_MARK not in short.text and short.text == BODY.strip()


def _order(kind: str, chars: int, *, core: bool = True, extra: int = 0) -> ss._Order:
    row = SimpleNamespace(order_id=uuid.uuid4())
    passages = [cw.OrderPassage("body", [(0, chars)], "x" * chars, [], core=core)]
    passages += [cw.OrderPassage("facts", [(0, chars)], "y" * chars, [], core=False) for _ in range(extra)]
    return ss._Order(row, kind, passages)


def test_passages_budget_and_order():
    assert [p for p, _how in cw.PART_ORDER] == [
        "conclusion",
        "issues",
        "facts",
        "reasoning",
        "petitioner_submissions",
        "respondent_submissions",
    ]
    assert cw.CORE_PARTS == ("conclusion", "issues")
    proc = _order("procedural", 1000)
    judg = _order("judgment", 1000, extra=2)
    interim = _order("interim", 1000)
    latest = _order("procedural", 1000)
    orders = [proc, judg, interim, latest]
    one = proc.chars
    # room for everything but one procedural order and the judgment's two extra passages
    ss._fit(orders, room=sum(o.chars for o in orders) - one - 2 * one)
    assert proc.left_out == "procedural_left_out"  # procedural first
    assert len(judg.passages) == 1 and judg.passages[0].core  # then the judgment's non-core passages
    assert interim.left_out is None and latest.left_out is None
    # a tiny room: everything but the latest order goes, and the latest is never left out
    orders = [
        _order("procedural", 1000),
        _order("judgment", 1000),
        _order("interim", 1000),
        _order("procedural", 1000),
    ]
    ss._fit(orders, room=10)
    assert [o.left_out for o in orders] == ["procedural_left_out", "did_not_fit", "did_not_fit", None]


def test_budget_chars_bounds():
    cfg = SimpleNamespace(
        summary_source_chars=36_000, assistant_ollama_num_ctx=16384, summary_num_predict=700
    )
    got = ss.budget_chars(cfg, 3000)
    assert 2_000 <= got <= 36_000
    assert (
        ss.budget_chars(SimpleNamespace(summary_source_chars=10, assistant_ollama_num_ctx=16384), 0) == 2_000
    )


# ------------------------------------------------------------------------------------------------ prompt and options


def test_prompt_version_and_rules():
    assert sm.SUMMARY_PROMPT_VERSION == 1
    assert (sm.CASE_WORDS, sm.ORDER_WORDS) == (250, 150)
    assert sm.CASE_PARTS == ("about", "history", "position", "directions")
    assert sm.ORDER_PARTS == ("decided", "reasons", "directions")
    assert set(sm.HEADINGS["case"]) == set(sm.CASE_PARTS) and set(sm.HEADINGS["order"]) == set(sm.ORDER_PARTS)
    assert sm.CASE_LABEL == "AI Summary: Check Against the Orders"
    for words in (sm.CASE_INSTRUCTIONS, sm.ORDER_INSTRUCTIONS):
        assert "[S" in words  # every sentence cites its source by label
    assert sm.SYSTEM_ACTOR == "ai-writer" and sm.FAILURE_KIND == "ai_summary"


def test_summary_options_match_assistant():
    cfg = Settings(_env_file=None, assistant_mode="ollama", assistant_ollama_keep_alive="30m")
    conn = OllamaConnector(None, cfg)  # type: ignore[arg-type]
    asked = conn.options()
    written = conn.write_options(700)
    assert written["num_ctx"] == asked["num_ctx"] and written["temperature"] == asked["temperature"] == 0
    assert written["num_predict"] == 700
    assert conn.keep_alive() == "30m"
    src = (SERVICES / "assistant_ollama.py").read_text("utf-8")
    write_src = src[src.index("    async def write(self, request: WriteRequest") :]
    write_src = write_src[
        : write_src.index("\n    async def ", 10) if "\n    async def " in write_src[10:] else None
    ]
    assert '"think": False' in write_src and '"format": request.schema' in write_src
    assert '"keep_alive": self.keep_alive()' in write_src


def test_json_schema_parts():
    for schema, parts in ((sm.CASE_SCHEMA, sm.CASE_PARTS), (sm.ORDER_SCHEMA, sm.ORDER_PARTS)):
        assert schema["type"] == "object" and tuple(schema["properties"]) == parts
        assert schema["required"] == list(parts)
        for spec in schema["properties"].values():
            assert spec["type"] == "array" and spec["items"] == {"type": "string"}
            assert 0 <= spec["minItems"] <= spec["maxItems"] <= 10
    assert sm.CASE_SCHEMA["properties"]["about"]["minItems"] == 1
    assert sm.ORDER_SCHEMA["properties"]["decided"]["minItems"] == 1


# ------------------------------------------------------------------------------------------------ the checks


GOOD = "The respondents are directed to release the retiral benefits within 60 (sixty) days [S2]."


def test_checked_items_map_back():
    parts = {
        "about": [GOOD],
        "history": ["Heard learned counsel for the parties [S2]. The benefits are due within 90 days [S2]."],
        "position": ["The petition stands disposed of within 75 days [S2]."],
        "directions": [],
    }
    out = cw.check_parts(parts, sm.CASE_PARTS, _metas(), word_limit=250)
    assert out.withheld is None
    keys = [b["key"] for b in out.parts]
    assert keys == ["about", "history"]  # the emptied item (and its part) is dropped
    history = out.parts[1]["items"][0]
    assert (
        history["text"] == "Heard learned counsel for the parties [S2]."
    )  # the removed sentence inside the item
    assert out.removed_note and "2 sentences" in out.removed_note
    assert out.text.splitlines() == [GOOD, "Heard learned counsel for the parties [S2]."]
    assert all(
        "What the Case" not in line for line in out.text.splitlines()
    )  # headings are never checked text


def test_withheld_first_about_sentence():
    parts = {
        "about": ["The benefits are due within 90 days [S2]."],
        "history": [GOOD],
        "position": [],
        "directions": [],
    }
    out = cw.check_parts(parts, sm.CASE_PARTS, _metas(), word_limit=250)
    assert out.withheld == "first_sentence" and out.text == "" and out.parts == []


def test_withheld_majority():
    parts = {
        "about": [GOOD],
        "history": [
            "The benefits are due within 90 days [S2].",
            "The petition was filed in 2019 [S2].",
            "The respondents paid 5000 rupees [S2].",
        ],
        "position": [],
        "directions": [],
    }
    out = cw.check_parts(parts, sm.CASE_PARTS, _metas(), word_limit=250)
    assert out.withheld == "majority"


def test_withheld_none_cited():
    parts = {"about": ["This is a service matter."], "history": [], "position": [], "directions": []}
    out = cw.check_parts(parts, sm.CASE_PARTS, _metas(), word_limit=250)
    assert out.withheld == "none_cited"


def test_pinpoint_quote_then_tokens_then_first():
    meta = _metas()[1]
    quoted = cw.pinpoint('The court said "The petition stands disposed of" [S2].', meta)
    assert quoted["exact"] is True and quoted["page"] == 3
    tokens = cw.pinpoint("The benefits are due within 60 days [S2].", meta)
    assert tokens["exact"] is False and tokens["page"] == 2
    first = cw.pinpoint("The court considered it [S2].", meta)
    assert first["exact"] is False and first["page"] == 1
    assert cw.pinpoint("anything", _metas()[0]) is None  # Case Details has no page


def test_too_long_reply_refused():
    long_item = " ".join(["word"] * 400) + " [S2]."
    with pytest.raises(cw.TooLong):
        cw.check_parts({"about": [long_item]}, sm.CASE_PARTS, _metas(), word_limit=250)


# ------------------------------------------------------------------------------------------------ fingerprints


def test_fingerprint_new_order_without_text_differs():
    a = uuid.uuid4()
    b = uuid.uuid4()
    one = ss.orders_digest([(a, "sha-a")])
    two = ss.orders_digest([(a, "sha-a"), (b, None)])  # a new order with no text yet
    assert one != two
    assert ss.orders_digest([(b, None), (a, "sha-a")]) == two  # the order of rows does not matter
    assert ss.sources_digest("case", one, "d") != ss.sources_digest("case", two, "d")
    assert ss.sources_digest("case", one, "d") != ss.sources_digest("case", one, "e")


# ------------------------------------------------------------------------------------------------ the model gate


def test_model_gate_registry_own_member_only():
    r = RedisStub()
    one = model_gate.take(r)
    two = model_gate.take(r)
    assert one != two and model_gate.busy(r)
    model_gate.release(r, one)
    assert model_gate.busy(r)  # the other slot's member stays
    model_gate.release(r, two)
    assert not model_gate.busy(r)
    assert model_gate.recent(r, 5) and not model_gate.assistant_idle(r, 5)
    assert model_gate.assistant_idle(r, 0)
    # without Redis nothing waits
    assert model_gate.assistant_idle(None, 60) and not model_gate.busy(None)


def test_run_yielding_cancels_on_question():
    r = RedisStub()
    cancelled = []

    async def long_call():
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return "done"

    async def scenario():
        async def ask_soon():
            await asyncio.sleep(0.1)
            model_gate.take(r)

        asker = asyncio.ensure_future(ask_soon())
        try:
            await model_gate.run_yielding(long_call(), r, poll=0.05)
        finally:
            await asker

    with pytest.raises(model_gate.Yielded):
        asyncio.run(scenario())
    assert cancelled == [True]

    async def quick():
        return "ok"

    assert asyncio.run(model_gate.run_yielding(quick(), r, poll=0.05)) == "ok"


def test_court_idle_query_text():
    busy_sql = " ".join(model_gate.COURT_BUSY_SQL.split())
    assert "q.lane = 'request'" in busy_sql
    assert "q.lane = 'daily' AND q.priority <= :daily_max" in busy_sql
    assert "'load'" not in busy_sql  # the backdated load never holds it back
    assert model_gate.DAILY_PRIORITY_MAX == 50
    waiting = " ".join(model_gate.CASE_WAITING_SQL.split())
    assert "o.document_id IS NULL" in waiting and "text_status::text = 'pending'" in waiting
    assert "order_sections" in waiting and "make_interval(hours => :wait_hours)" in waiting


# ------------------------------------------------------------------------------------------------ source scans

INTERNAL_TABLES = (
    "case_notes",
    "case_note_attachments",
    "case_note_drafts",
    "case_note_draft_documents",
    "custody",
    "custody_history",
    "case_stages",
    "general_request",
    "admin_ticket",
    "membership_documents",
    "assistant_messages",
)
INTERNAL_MODELS = ("CaseNote", "Custody", "CaseStage", "CaseNoteDraft", "GeneralRequest", "AssistantMessage")


def _code(path: Path) -> str:
    """The module's code without its docstrings and comments."""
    tree = ast.parse(path.read_text("utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                node.body = node.body[1:] or [ast.Pass()]
    return ast.unparse(tree)


def _imports(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
            out.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
    return out


@pytest.mark.parametrize("name", ["summary_sources.py", "summaries.py", "cited_writing.py"])
def test_summary_readers_touch_only_court_tables(name):
    code = _code(SERVICES / name)
    for t in INTERNAL_TABLES:
        assert not re.search(rf"\b{t}\b", code), f"{name} names {t}"
    for m in INTERNAL_MODELS:
        assert not re.search(rf"\b{m}\b", code), f"{name} names {m}"
    # filings and department uploads are documents too: the sources read only order PDFs through `orders`
    if name == "summary_sources.py":
        assert "JOIN documents" not in code.replace("LEFT JOIN documents d ON d.id = o.document_id", "")


def test_similar_readers_touch_only_court_tables():
    code = _code(SERVICES / "similar_cases.py") + _code(SERVICES / "case_vectors.py")
    for t in INTERNAL_TABLES:
        assert not re.search(rf"\b{t}\b", code), t
    for m in INTERNAL_MODELS:
        assert not re.search(rf"\b{m}\b", code), m


def test_summary_queue_passes_no_text():
    code = _code(SERVICES / "summary_queue.py")
    assert (
        "full_text" not in code and "document_text" not in code and "body" not in code.lower().split("sha")[0]
    )
    assert "INSERT" not in code.upper() and "UPDATE " not in code.upper() and "DELETE" not in code.upper()


WRITER_MODULES = (
    "summaries.py",
    "summary_sources.py",
    "summary_queue.py",
    "ai_writer.py",
    "cited_writing.py",
    "model_gate.py",
    "case_vectors.py",
    "similar_cases.py",
)
RECORD_MODULES = (
    "aslms.services.next_dates",
    "aslms.services.ownership",
    "aslms.services.matching",
    "aslms.services.custody",
    "aslms.services.notes",
    "aslms.services.stages",
    "aslms.domain.custody",
    "aslms.domain.notes",
    "aslms.domain.ownership",
)
RECORD_TABLES = (
    "cases",
    "next_dates",
    "case_ownership",
    "recommendations",
    "case_office_scores",
    "case_stages",
    "custody",
    "case_notes",
)


@pytest.mark.parametrize("name", WRITER_MODULES)
def test_no_summary_module_writes_records(name):
    path = SERVICES / name
    imports = _imports(path)
    for mod in RECORD_MODULES:
        assert not any(i == mod or i.startswith(mod + ".") for i in imports), f"{name} imports {mod}"
    code = _code(path).upper()
    for t in RECORD_TABLES:
        for verb in (f"UPDATE {t.upper()} ", f"INSERT INTO {t.upper()} ", f"DELETE FROM {t.upper()}"):
            assert verb not in code, f"{name}: {verb}"


def test_no_napix_in_writer_modules():
    for name in WRITER_MODULES:
        imports = _imports(SERVICES / name)
        assert not any("napix" in i for i in imports), name
        assert (
            "fetch_queue" not in _code(SERVICES / name).replace("FROM fetch_queue q", "")
            or name == "model_gate.py"
        )


def test_summary_passage_ref_is_item_index_in_parts_order(monkeypatch):
    """Design similar-and-summaries-portal, Tests (backend): the portal counts a sentence's `ref` over the parts in the
    order `summary_out` returns them; the passage route reads `ref` over the stored sections. The writer stores the
    sections in CASE_PARTS order, so `ref=3` pinpoints the fourth item the API returns."""
    doc = str(uuid.uuid4())

    def item(text: str, page: int) -> dict:
        return {
            "text": text,
            "labels": ["S1"],
            "refs": [{"label": "S1", "page": page, "src": [page, page + 1]}],
        }

    row = SimpleNamespace(
        id=uuid.uuid4(),
        version=1,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        model="m",
        subject="case",
        outcome="written",
        trigger="claimed",
        sections=[
            {"key": "about", "items": [item("a [S1].", 1), item("b [S1].", 2)]},
            {"key": "history", "items": [item("c [S1].", 3), item("d [S1].", 4)]},
        ],
        citations=[{"label": "S1", "kind": "court_order", "document_id": doc, "src": [0, 10]}],
        removed_note=None,
        sources={"orders_given": 1, "orders_total": 1},
    )
    assert [p["key"] for p in row.sections] == list(sm.CASE_PARTS[:2])
    monkeypatch.setattr(sm, "_version_row", lambda *a, **k: row)
    monkeypatch.setattr(sm, "_changed_docs", lambda *a, **k: set())
    monkeypatch.setattr(cw, "passage_from_citation", lambda session, cit, *, ref=None: {"pin": ref})

    shown = [i for p in sm.summary_out(None, row)["parts"] for i in p["items"]]
    for n, expected in enumerate(shown):
        got = sm.passage(None, None, None, None, row.id, "S1", ref=n)
        assert got["pin"] == expected["refs"][0]
    assert shown[3]["text"] == "d [S1]."
    with pytest.raises(sm.VersionNotFound):
        sm.passage(None, None, None, None, row.id, "S1", ref=4)
