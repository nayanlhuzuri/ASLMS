"""Unit tests of similar cases and case summaries (design `similar-and-summaries`, "Tests", unit; no database, no model).

The checks of the cited writing, the passages and their budget, the Case Details text, the model gate, the constants
and the source scans that keep the writer to court information and away from the case records."""

from __future__ import annotations

import ast
import asyncio
import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from aslms.core.config import Settings
from aslms.services import answer_checks, case_vectors, model_gate, similar_cases
from aslms.services import cited_writing as cw
from aslms.services import summaries as sm
from aslms.services import summary_sources as ss
from aslms.services.assistant_ollama import OllamaConnector, parse_parts, parse_parts_counted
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


def test_prompt_version_3_lines():
    """Design summaries-no-court-wait, decision 10, and summaries-no-court-wait-followups, decision 9: version 3 asks for
    names as the source spells them, every source a name, date, number or case number comes from, and the order a
    named school or office comes from beside S1."""
    assert sm.SUMMARY_PROMPT_VERSION == 3
    assert (sm.CASE_WORDS, sm.ORDER_WORDS) == (250, 150)
    assert sm.CASE_PARTS == ("about", "history", "position", "directions")
    assert sm.ORDER_PARTS == ("decided", "reasons", "directions")
    assert set(sm.HEADINGS["case"]) == set(sm.CASE_PARTS) and set(sm.HEADINGS["order"]) == set(sm.ORDER_PARTS)
    assert sm.CASE_LABEL == "AI Summary: Check Against the Orders"
    for words in (sm.CASE_INSTRUCTIONS, sm.ORDER_INSTRUCTIONS):
        rule1 = next(line for line in words.splitlines() if line.startswith("1. "))
        assert '"sources" list' in rule1 and "Do not write source numbers in the text." in rule1
        rule2 = next(line for line in words.splitlines() if line.startswith("2. "))
        assert 'List in "sources" every source that a name, date, number or case number' in rule2
        rule3 = next(line for line in words.splitlines() if line.startswith("3. "))
        assert "Do not guess names, numbers or dates." in rule3
        assert "Write every name exactly as the source spells it." in rule3
        reply = next(line for line in words.splitlines() if line.startswith("9. "))
        assert '"text"' in reply and '"sources"' in reply and "at least one" in reply
        assert any(line.startswith("10. Write at most") for line in words.splitlines())
        assert (
            "ending with its [Sn] markers" not in words and "End every sentence with the number" not in words
        )
    assert 'The "about" sentences may cite S1, the Case Details' in sm.CASE_INSTRUCTIONS
    assert (
        "when they name anything else (a school, an office, a post, a scheme), cite the order it comes from too."
        in sm.CASE_INSTRUCTIONS
    )
    assert "S1, the Case Details" not in sm.ORDER_INSTRUCTIONS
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


def test_schema_items_are_objects_with_required_sources():
    """Design summaries-no-court-wait, decision 7: every part's items are objects requiring `text` and `sources`, the
    sources an enum of the labels given, at least one and at most four; the parts' bounds as before."""
    labels = ["S1", "S2", "S3"]
    bounds = {
        "case": {"about": (1, 2), "history": (0, 8), "position": (1, 2), "directions": (0, 10)},
        "order": {"decided": (1, 2), "reasons": (0, 3), "directions": (0, 10)},
    }
    for kind, schema, parts in (
        ("case", sm.case_schema(labels), sm.CASE_PARTS),
        ("order", sm.order_schema(labels), sm.ORDER_PARTS),
    ):
        assert schema["type"] == "object" and tuple(schema["properties"]) == parts
        assert schema["required"] == list(parts)
        for name, spec in schema["properties"].items():
            assert spec["type"] == "array"
            assert (spec["minItems"], spec["maxItems"]) == bounds[kind][name]
            item = spec["items"]
            assert item["type"] == "object" and item["required"] == ["text", "sources"]
            assert list(item["properties"]) == [
                "text",
                "sources",
            ]  # text first: the model cites what it wrote
            assert item["properties"]["text"] == {"type": "string"}
            src = item["properties"]["sources"]
            assert src["type"] == "array" and src["minItems"] == 1 and src["maxItems"] == 4
            assert src["items"] == {"type": "string", "enum": labels}
    assert not hasattr(sm, "CASE_SCHEMA") and not hasattr(sm, "ORDER_SCHEMA")
    assert sm.case_schema(["S1"])["properties"]["about"]["items"]["properties"]["sources"]["items"][
        "enum"
    ] == ["S1"]


def test_parse_parts_object_items_place_markers():
    """Decision 8: object items read as their text with the marks placed from `sources`."""
    schema = sm.case_schema(["S1", "S2", "S3", "S4"])
    reply = {
        "about": [{"text": "A happened on 2.3.2024. B followed.", "sources": ["S2", "S4"]}],
        "history": [
            {"text": "The order of 12.03.2025 was passed.", "sources": ["4", 4]},
            {"text": "The court heard counsel [S3].", "sources": ["S2"]},
        ],
        "position": [{"text": "It stands disposed of.", "sources": ["Case Details", "S1"]}],
        "directions": [{"text": "Release the benefits on 2.3.2024.", "sources": ["Case Details"]}],
    }
    got, dropped = parse_parts_counted(json.dumps(reply), schema)
    assert got["about"] == ["A happened on 2.3.2024[S2][S4]. B followed[S2][S4]."]
    assert got["history"][0] == "The order of 12.03.2025 was passed[S4]."  # "4" and 4 both read as S4, once
    assert got["history"][1] == "The court heard counsel [S3]."  # its own mark kept, nothing widened
    assert got["position"] == ["It stands disposed of[S1]."]
    assert got["directions"] == ["Release the benefits on 2.3.2024."]  # an empty list after dropping: no mark
    assert dropped == 2
    assert parse_parts(json.dumps(reply), schema) == got
    # an object item without a string text is not the parts asked for
    assert parse_parts(json.dumps({**reply, "about": [{"sources": ["S2"]}]}), schema) is None


def test_parse_parts_string_and_boolean_items_unchanged():
    """Decision 8: string items as today (old fixtures, a model that ignores `format`); a boolean part (precedent
    notes) as `["true"]` / `["false"]`."""
    old = {
        "type": "object",
        "properties": {"a": {"type": "array", "items": {"type": "string"}}},
        "required": ["a"],
    }
    assert parse_parts(json.dumps({"a": ["One [S2].", " ", "Two."]}), old) == {"a": ["One [S2].", "Two."]}
    assert parse_parts(json.dumps({"a": "Lone [S1]."}), old) == {"a": ["Lone [S1]."]}
    assert parse_parts(json.dumps({"a": [1]}), old) is None
    assert parse_parts("not json", old) is None
    assert parse_parts(json.dumps({"b": []}), old) is None
    boolean = {"type": "object", "properties": {"helps": {"type": "boolean"}, "a": {"type": "array"}}}
    assert parse_parts(json.dumps({"helps": True, "a": ["x [S1]."]}), boolean) == {
        "helps": ["true"],
        "a": ["x [S1]."],
    }
    assert parse_parts(json.dumps({"helps": "yes", "a": []}), boolean) is None
    wrapped = 'Here it is: {"a": ["Inside [S1]."]} done'
    assert parse_parts(wrapped, old) is None and parse_parts(wrapped, old, json_in_text=True) == {
        "a": ["Inside [S1]."]
    }
    assert parse_parts_counted(json.dumps({"a": ["x"]}), old) == ({"a": ["x"]}, 0)


def test_place_markers_sentence_ends():
    """Decision 8: the marks just before a sentence's closing punctuation, never inside a quotation; a case number,
    an abbreviation and an initial are not split; `split_sentences` assigns each placed mark to its sentence."""

    def pm(text, labels):
        return answer_checks.place_markers(text, labels)[0]

    assert pm("It ended.", ["S2"]) == "It ended[S2]."
    assert pm("It ended", ["S2"]) == "It ended[S2]"
    assert pm("Is it over?", ["S2"]) == "Is it over[S2]?"
    assert pm('The court said "the petition stands disposed of."', ["S2"]) == (
        'The court said "the petition stands disposed of."[S2]'
    )
    assert pm('The court said "disposed of".', ["S2"]) == 'The court said "disposed of"[S2].'
    text = (
        "W.P.(C) No. 7013/2024 was filed by A. K. Das against the Govt. of Assam etc. on 2.3.2024. "
        'It was "disposed of." The rest followed'
    )
    out = pm(text, ["S2", "3"])
    sents = answer_checks.split_sentences(out)
    assert [s.text for s in sents] == [
        "W.P.(C) No. 7013/2024 was filed by A. K. Das against the Govt. of Assam etc. on 2.3.2024[S2][S3].",
        'It was "disposed of."[S2][S3]',
        "The rest followed[S2][S3]",
    ]
    assert pm("Mine [S4]. Not mine.", ["S2"]) == "Mine [S4]. Not mine[S2]."
    assert pm("Nothing to place.", []) == "Nothing to place."
    assert pm("", ["S2"]) == ""


def test_check_not_relaxed_for_object_items():
    """Decision 8: object items go through the same checks: no mark and a date is `uncited`, a cited source without
    the date is `date`, and a first `about` sentence removed still withholds."""
    metas = _metas()
    schema = sm.case_schema([m.label for m in metas])

    def run(reply: dict) -> cw.CheckedWriting:
        parts = parse_parts(json.dumps(reply), schema)
        assert parts is not None
        return cw.check_parts(parts, sm.CASE_PARTS, metas, word_limit=250)

    good = {"text": "The respondents are directed to release the retiral benefits within 60 (sixty) days.",
            "sources": ["S2"]}  # fmt: skip
    out = run(
        {
            "about": [good],
            "history": [
                {"text": "Heard learned counsel for the parties.", "sources": ["S2"]},
                {"text": "The petition was filed on 2.3.2024.", "sources": ["Case Details"]},
            ],
            "position": [{"text": "The benefits were due on 5.6.2023.", "sources": ["S2"]}],
            "directions": [],
        }
    )
    assert out.withheld is None
    removed = {k: v for k, v in out.checks["removed"].items() if v}
    assert removed == {"uncited": 1, "date": 1}
    assert out.parts[0]["items"][0]["text"].endswith("(sixty) days[S2].")
    assert out.parts[0]["items"][0]["labels"] == ["S2"]
    first = run(
        {
            "about": [{"text": "The benefits were due on 5.6.2023.", "sources": ["S2"]}],
            "history": [good],
            "position": [],
            "directions": [],
        }
    )
    assert first.withheld == "first_sentence"


def test_num_predict_default_and_budget():
    """Decision 11: `SUMMARY_NUM_PREDICT` 1,000 by default; the budget at num_ctx 16,384 with the real prompt still
    holds `SUMMARY_SOURCE_CHARS` 36,000."""
    cfg = Settings(_env_file=None)
    assert cfg.summary_num_predict == 1000
    assert Settings.model_fields["summary_num_predict"].default == 1000
    assert cfg.assistant_ollama_num_ctx == 16384 and cfg.summary_source_chars == 36_000
    for instructions, task in ((sm.CASE_INSTRUCTIONS, sm.CASE_TASK), (sm.ORDER_INSTRUCTIONS, sm.ORDER_TASK)):
        assert ss.budget_chars(cfg, len(instructions) + len(task)) == 36_000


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


def test_case_waiting_query_text():
    """Design summaries-no-court-wait, decisions 3 and 4: one per-order predicate, embedded in the case test."""
    one = " ".join(model_gate.ORDER_WAITING_SQL.split())
    assert "o.document_id IS NULL" in one and "text_status::text = 'pending'" in one
    assert "order_sections" in one and "make_interval(hours => :wait_hours)" in one
    waiting = " ".join(model_gate.CASE_WAITING_SQL.split())
    assert one in waiting and "o.case_id = :case_id" in waiting
    assert callable(model_gate.case_waiting)


def test_model_gate_has_no_court_gate():
    """Decision 1: the court-busy condition is gone from the writer, for requests and background writing alike."""
    for name in ("COURT_BUSY_SQL", "DAILY_PRIORITY_MAX", "court_idle"):
        assert not hasattr(model_gate, name), name
    for name in ("model_gate.py", "ai_writer.py", "summary_queue.py"):
        assert "fetch_queue" not in (SERVICES / name).read_text("utf-8"), name


def test_precedent_notes_hold_no_court_gate():
    """Decision 6: precedent notes never shared a court gate; nothing adds one back."""
    for name in ("precedent_runner.py", "precedent_notes.py"):
        src = (SERVICES / name).read_text("utf-8")
        assert "fetch_queue" not in src and "court_idle" not in src, name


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
        assert "fetch_queue" not in _code(SERVICES / name), name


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


# ------------------------------------------------------------------------------------------------ row 329
# design summaries-no-court-wait-followups


def test_case_held_fragment_embeds_order_waiting():
    """Decision 1: one fragment, `ORDER_WAITING_SQL` over the outer query's case; `CASE_WAITING_SQL` built from it."""
    frag = model_gate.case_held_sql("cs.case_id")
    assert model_gate.ORDER_WAITING_SQL in frag and "o.case_id = cs.case_id" in frag
    assert frag.startswith("EXISTS (SELECT 1 FROM orders o")
    assert model_gate.case_held_sql(":case_id") in model_gate.CASE_WAITING_SQL


def test_queue_background_steps_filter_held_cases():
    """Decision 1: steps 2 to 6 leave held cases out in SQL, before `LIMIT`; people's requests are never filtered."""
    from aslms.services import summary_queue as q

    for name in ("FAILURES_SQL", "OUT_OF_DATE_SQL", "NONE_SQL", "ORDERS_SQL", "REWRITE_SQL"):
        sql = getattr(q, name)
        assert model_gate.ORDER_WAITING_SQL in sql, name
        assert sql.index(model_gate.ORDER_WAITING_SQL) < sql.index("LIMIT :n"), name
    assert model_gate.ORDER_WAITING_SQL not in q.REQUESTS_SQL
    assert "case_held_sql" not in q.REQUESTS_SQL and "orders o" not in q.REQUESTS_SQL
    assert model_gate.ORDER_WAITING_SQL not in q.COUNTS_SQL  # held_count is kept out of due_counts
    assert model_gate.ORDER_WAITING_SQL in q.HELD_SQL
    src = (SERVICES / "ai_writer.py").read_text("utf-8")
    pick_src = src[src.index("def pick(") : src.index("async def step(")]
    assert "case_waiting(" not in pick_src  # no per-candidate query


def test_place_markers_unreadable_marks():
    """Decision 5: unreadable marks removed and counted, readable groups rewritten, own marks only when valid."""
    pm = answer_checks.place_markers
    for bad in ("[S2-S3]", "[S2 and S3]", "[S2: p. 4]", "[S2 p.4]"):
        got, removed = pm(f"The order was passed {bad}.", ["S4"])
        assert (got, removed) == ("The order was passed[S4].", 1), bad
    assert pm("It was heard [s2].", ["S4"]) == ("It was heard [S2].", 0)
    assert pm("It was heard [S2, S3].", ["S4"]) == ("It was heard [S2][S3].", 0)
    assert pm("It was heard [S 2; 3].", ["S4"]) == ("It was heard [S2][S3].", 0)
    # with valid labels, an own [S9] alone does not stop the listed marks, and stays for check_citations
    got, removed = pm("It was heard [S9].", ["S2"], valid={"S1", "S2"})
    assert (got, removed) == ("It was heard [S9][S2].", 0)
    from aslms.services.assistant_ollama import check_citations

    clean, cited, invalid = check_citations(got, 2)
    assert clean == "It was heard [S2]." and cited == {2} and invalid == 1
    assert pm("It was heard [S2].", ["S1"], valid={"S1", "S2"}) == ("It was heard [S2].", 0)
    assert pm("No marks here.", []) == ("No marks here.", 0)
    assert pm("Gone [S2 to S3].", []) == ("Gone.", 1)


def test_place_markers_keeps_words_inside_a_bracket():
    """Row 329 review advisory 1: a bracket's own words stay in the sentence for the check to read; an unclosed `[S2`
    never takes the words up to a later `]`; a bracket never spans more than 40 characters after its number."""
    pm = answer_checks.place_markers
    got, removed = pm("The writ petition was not [S2 allowed].", ["S2"])
    assert (got, removed) == ("The writ petition was not allowed[S2].", 1)
    got, _ = pm("The court [S2 held that the order stands [S3].", ["S3"])
    assert "held that the order stands" in got and got.endswith("[S3].")
    long = "[S2 " + "word " * 12 + "]"
    got, removed = pm(f"Kept {long}.", ["S2"])
    assert removed == 0 and "word word" in got


def test_parse_parts_counts_unreadable_marks():
    """Decision 5: `labels_dropped` includes the brackets removed; string items are unchanged."""
    schema = sm.case_schema(["S1", "S2", "S3"])
    reply = {
        "about": [{"text": "The school was named [S2-S3].", "sources": ["S2"]}],
        "history": [{"text": "It was heard [S9].", "sources": ["S3", "Case Details"]}],
        "position": [{"text": "It stands [S2 and S3].", "sources": ["S1"]}],
        "directions": [],
    }
    got, dropped = parse_parts_counted(json.dumps(reply), schema)
    assert got["about"] == ["The school was named[S2]."]
    assert got["history"] == ["It was heard [S9][S3]."]  # [S9] names no source given: the listed S3 placed
    assert got["position"] == ["It stands[S1]."]
    assert dropped == 3  # two unreadable brackets and one label that is not a source
    old = {
        "type": "object",
        "properties": {"a": {"type": "array", "items": {"type": "string"}}},
        "required": ["a"],
    }
    assert parse_parts_counted(json.dumps({"a": ["Kept [S2-S3]."]}), old) == ({"a": ["Kept [S2-S3]."]}, 0)


def test_trigger_rewrite_when_sources_unchanged():
    """Decision 6: no request with unchanged sources is a `rewrite`; with a request `requested`; changed details
    `source_changed`; new orders `new_order`; a forced trigger and a first version as before."""
    fp = ss.Fingerprint(orders_sha256="o1", details_sha256="d1", sources_sha256="s1")
    cur = SimpleNamespace(orders_sha256="o1", sources_sha256="s1")
    case = uuid.uuid4()
    req = uuid.uuid4()
    assert sm._trigger(sm.Subject("case", case), cur, fp) == "rewrite"
    assert sm._trigger(sm.Subject("case", case, request_id=req), cur, fp) == "requested"
    changed = ss.Fingerprint(orders_sha256="o1", details_sha256="d2", sources_sha256="s2")
    assert sm._trigger(sm.Subject("case", case), cur, changed) == "source_changed"
    new = ss.Fingerprint(orders_sha256="o2", details_sha256="d1", sources_sha256="s3")
    assert sm._trigger(sm.Subject("case", case), cur, new) == "new_order"
    assert sm._trigger(sm.Subject("case", case), None, fp) == "claimed"
    assert sm._trigger(sm.Subject("case", case, request_id=req), None, fp) == "requested"
    assert sm._trigger(sm.Subject("case", case, trigger="rewrite"), cur, new) == "rewrite"
    order = sm.Subject("order", case, uuid.uuid4())
    assert sm._trigger(order, cur, fp) == "rewrite"
    assert sm._trigger(order, cur, changed) == "source_changed"


def test_next_subjects_docstring_has_no_court_idle():
    from aslms.services import summary_queue

    doc = summary_queue.next_subjects.__doc__ or ""
    assert "court work is idle" not in doc and "never waited for" in doc


def test_summary_first_sentence_removed_not_withheld():
    """Open question 1 (b): a summary whose only failing sentence is the first is shown without it, with the note;
    the Case Assistant's rule is unchanged."""
    parts = {
        "about": ["The benefits are due within 90 days [S2]."],
        "history": [GOOD, "Heard learned counsel for the parties [S2]."],
        "position": ["The petition stands disposed of [S2]."],
        "directions": [],
    }
    out = cw.check_parts(parts, sm.CASE_PARTS, _metas(), word_limit=250, withhold_first=False)
    assert out.withheld is None and out.checks["withheld"] is None
    assert [b["key"] for b in out.parts] == ["history", "position"]
    assert out.removed_note and "1 sentence" in out.removed_note
    assert cw.check_parts(parts, sm.CASE_PARTS, _metas(), word_limit=250).withheld == "first_sentence"
    assert answer_checks.check("Within 90 days [S2]. " + GOOD, {2: _metas()[1].checked_text}).withheld == (
        "first_sentence"
    )


def test_order_summary_without_decided_withheld():
    """Open question 1 (b): an order summary is still withheld when no sentence of "decided" remains."""
    parts = {
        "decided": ["The benefits are due within 90 days [S2]."],
        "reasons": [GOOD, "Heard learned counsel for the parties [S2]."],
        "directions": ["The petition stands disposed of [S2]."],
    }
    out = cw.check_parts(parts, sm.ORDER_PARTS, _metas(), word_limit=150, withhold_first=False)
    assert out.withheld == "no_decision" and out.checks["withheld"] == "no_decision"
    assert out.parts == [] and out.text == "" and out.removed_note is None
    kept = {**parts, "decided": [GOOD]}
    assert (
        cw.check_parts(kept, sm.ORDER_PARTS, _metas(), word_limit=150, withhold_first=False).withheld is None
    )


def test_check_parts_stores_added_labels():
    """Decision 8: a cited sentence whose source lacks a fact another given source holds keeps an added label, stored
    as `added` and counted; never with the default."""
    details = cw.SourceMeta(kind="case_details", header="Case Details", text="Petitioner: Ramen Kalita")
    p = cw.interim_passage(BODY, _paras(BODY))
    order = cw.SourceMeta(
        kind="court_order", header="Court Order (Court Record): 12-03-2025", text=p.text, passage=p
    )
    school = cw.SourceMeta(kind="court_order", header="Court Order (Court Record): 01-04-2025",
                           text="The petitioner taught at Dispur Higher Secondary School.")  # fmt: skip
    metas = cw.number_sources([details, order, school])
    parts = {
        "about": ["Ramen Kalita taught at Dispur Higher Secondary School[S1]."],
        "history": [GOOD],
        "position": [],
        "directions": [],
    }
    out = cw.check_parts(parts, sm.CASE_PARTS, metas, word_limit=250, supplement=2, withhold_first=False)
    item = out.parts[0]["items"][0]
    assert item["labels"] == ["S1", "S3"] and item["added"] == ["S3"]
    assert item["text"] == "Ramen Kalita taught at Dispur Higher Secondary School[S1][S3]."
    assert out.checks["supplemented"] == 1 and out.checks["sources_added"] == 1
    assert "added" not in out.parts[1]["items"][0]
    off = cw.check_parts(parts, sm.CASE_PARTS, metas, word_limit=250)
    assert off.withheld == "first_sentence" and off.checks["supplemented"] == 0
