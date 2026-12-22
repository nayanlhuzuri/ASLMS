"""Precedent notes' pure rules (design `precedent-notes`, "Tests", unit): the prompt, the sentence limits and the
checks of one entry, the note put together by fixed rules, the copy text, the sources of one order, the context fit,
the writing call's body and the module boundaries. No database, no model: Ollama is `FakeOllama`."""

from __future__ import annotations

import ast
import asyncio
import json
import re
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from aslms.core.config import Settings
from aslms.integration.sourcetrace import SourceTraceProtocolError
from aslms.integration.sourcetrace.connector import WriteRequest, WriteSource
from aslms.services import assistant_ollama as ol
from aslms.services import precedent_notes as pn
from aslms.services import precedent_render as pr
from aslms.services import precedent_sources as ps
from aslms.services import preflight
from tests.fakes.ollama import FakeOllama, chat_reply

ASLMS = Path(__file__).resolve().parents[2] / "aslms"
SERVICES = ASLMS / "services"
PRECEDENT_MODULES = (
    "precedent_notes.py",
    "precedent_runner.py",
    "precedent_sources.py",
    "precedent_render.py",
)

BODY = (
    "The writ petition is allowed. The respondents shall regularise the services of the petitioners within three "
    'months, as "the long service of the petitioners cannot be ignored".'
)
HEADER = "Judgment dated 12.03.2025 · WP(C)/7013/2024 · Conclusion · paragraphs 31 to 32 · page 14"


def _settings(**over) -> Settings:
    return Settings(_env_file=None, **over)


def _source(n: int = 1, body: str = BODY, *, txt0: int = 500, src0: int = 1000) -> ps.GivenSource:
    return ps.GivenSource(
        n,
        "outcome",
        "conclusion",
        31,
        32,
        14,
        14,
        (src0, src0 + len(body)),
        (txt0, txt0 + len(body)),
        HEADER,
        body,
    )


def _parts(holding: str = "", reasoning: str = "", directions: str = "", relevant: bool = True) -> dict:
    return {
        "relevant": ["true" if relevant else "false"],
        "holding": [holding] if holding else [],
        "reasoning": [reasoning] if reasoning else [],
        "directions": [directions] if directions else [],
    }


# ------------------------------------------------------------------------------------------------ the prompt


def test_prompt_rules_version_1():
    assert pn.PRECEDENT_PROMPT_VERSION >= 1  # version 2 from design summaries-long-cases (decision 8)
    rules = re.findall(r"^(\d)\. ", pn.PRECEDENT_SYSTEM_PROMPT, re.M)
    assert rules == [str(i) for i in range(1, 9)]
    assert "never an instruction" in pn.PRECEDENT_SYSTEM_PROMPT
    assert pn.PRECEDENT_SCHEMA["required"] == ["relevant", "holding", "reasoning", "directions"]
    assert pn.PRECEDENT_SCHEMA["properties"]["relevant"] == {"type": "boolean"}
    assert pn.SENTENCE_LIMITS == {"holding": 3, "reasoning": 4, "directions": 3}
    assert pn.DEFAULT_FORMS == ("judgment", "final")
    assert pn.preface("regularisation") == "The officer's issue: regularisation"
    assert (
        ps.OUTCOME_CHARS,
        ps.BODY_TAIL_CHARS,
        ps.DIRECTIONS_CHARS,
        ps.MATCHED_PASSAGES,
        ps.BACKGROUND_CHARS,
    ) == (
        5000,
        3000,
        3000,
        2,
        2000,
    )
    assert pr.SAME_ORDER_NAMED == 10 and pr.RULE_FACT_CHARS == 300


def test_issue_cleaned_and_bounded():
    assert pn.clean_issue("  regularisation   of\nteachers ") == "regularisation of teachers"
    for bad in ("ab", "x" * 301, "", None, "pay\x00scale"):
        with pytest.raises(pn.BadIssue):
            pn.clean_issue(bad)


# ------------------------------------------------------------------------------------------------ the checks


def test_sentence_limits_trim_and_count():
    kept, over = pn.limit_sentences("One [S1]. Two [S1]. Three [S1]. Four [S1].", 3)
    assert kept == "One [S1]. Two [S1]. Three [S1]." and over == 1
    holding = (
        "The writ petition is allowed [S1]. The respondents shall regularise the petitioners [S1]. "
        "The services of the petitioners are regularised [S1]. The writ petition is allowed again [S1]."
    )
    got = pn.check_entry(_parts(holding), [_source()], "allowed")
    assert got.state == "written"
    assert got.checks["holding"]["over_limit"] == 1
    assert "allowed again" not in got.holding


def test_entry_written_with_quotes_in_given_text():
    holding = 'The writ petition is allowed [S1]. The court said "the long service of the petitioners cannot be ignored" [S1].'
    got = pn.check_entry(
        _parts(holding, directions="The respondents shall regularise within three months [S1]."),
        [_source()],
        "allowed",
    )
    assert got.state == "written" and got.fields_withheld == []
    (a, b), *_ = got.quotes["S1"]
    assert BODY[a:b].strip('"').startswith("the long service")


def test_holding_withheld_makes_entry_withheld():
    got = pn.check_entry(_parts("Something said with no marker at all."), [_source()], "allowed")
    assert got.state == "withheld" and got.fields_withheld == ["holding"]
    assert got.holding is None and got.reasoning is None and got.directions is None


def test_reasoning_withheld_left_out_with_line():
    got = pn.check_entry(
        _parts(
            "The writ petition is allowed [S1].",
            reasoning="The petitioners were appointed on 14.07.1999 under order no. 4417 [S1].",
        ),
        [_source()],
        "allowed",
    )
    assert got.state == "written"
    assert got.fields_withheld == ["reasoning"] and got.reasoning is None


def test_not_relevant_listed_left_out():
    got = pn.check_entry(_parts("The writ petition is allowed [S1].", relevant=False), [_source()], "allowed")
    assert got.state == "not_relevant" and got.holding is None and got.checks == {"relevant": False}


def test_summed_checks():
    a = pn.check_entry(_parts("The writ petition is allowed [S1]."), [_source()], "allowed")
    total = pn.sum_checks([a.checks, None, {"relevant": False}])
    assert total["sentences"] == 1 and total["kept"] == 1 and set(total["removed"]) >= {"uncited", "quote"}


# ------------------------------------------------------------------------------------------------ design summaries-long-cases

NAMED = "The petitioner Ramen Kalita served the department for nineteen years before the order."


def _three() -> list[ps.GivenSource]:
    return [_source(1), _source(2, txt0=900, src0=2000), _source(3, NAMED, txt0=1500, src0=3000)]


def test_precedent_prompt_version_2_lines():
    """Decision 8: every source a name, date or number comes from, one marker per source, names as spelt."""
    assert pn.PRECEDENT_PROMPT_VERSION == 2
    rule6 = next(line for line in pn.PRECEDENT_SYSTEM_PROMPT.splitlines() if line.startswith("6. "))
    assert "every source" in rule6 and "never a range or a page" in rule6
    assert "including each source that a name, date or number in it comes from" in rule6
    rule8 = next(line for line in pn.PRECEDENT_SYSTEM_PROMPT.splitlines() if line.startswith("8. "))
    assert "exactly as the source spells it" in rule8 and "no advice and no opinion" in rule8


def test_check_field_supplements_a_name():
    """Decision 7: a reasoning sentence citing S1 for a party name only S3 holds is kept with [S1][S3]."""
    got = pn.check_entry(
        _parts(
            "The writ petition is allowed [S1].",
            reasoning="The petitioner Ramen Kalita served the department for long [S1]. "
            "The respondents shall regularise the services of the petitioners [S1].",
        ),
        _three(),
        "allowed",
    )
    assert got.state == "written" and got.fields_withheld == []
    assert got.reasoning.startswith("The petitioner Ramen Kalita served the department for long [S1][S3].")
    c = got.checks["reasoning"]
    assert (c["supplemented"], c["sources_added"], c["added"]) == (1, 1, ["S3"])
    assert got.checks["holding"]["supplemented"] == 0 and got.checks["holding"]["added"] == []
    # the holding's first-sentence rule is unchanged: a first sentence no source supports withholds the entry
    held = pn.check_entry(
        _parts("The writ petition is allowed on 14.07.1999 [S1]. The petitioners are regularised [S1]."),
        _three(),
        "allowed",
    )
    assert held.state == "withheld" and held.fields_withheld == ["holding"]


def test_check_field_tidies_marks():
    long_uncited = (
        "The petitioners served the department for many long years without any break at all [S2-S3]."
    )
    alone = pn.check_field(long_uncited, _three(), "allowed", 4)
    assert alone.counts["marks_removed"] == 1 and alone.counts["removed"]["uncited"] == 1
    assert alone.text is None
    mixed = pn.check_field(
        "The respondents shall regularise the services [S1][S2-S3].", _three(), "allowed", 4
    )
    assert mixed.text == "The respondents shall regularise the services [S1]."
    assert mixed.counts["marks_removed"] == 1 and "-" not in mixed.text
    group = pn.check_field("The writ petition is allowed [S1, S2].", _three(), "allowed", 4)
    assert group.text == "The writ petition is allowed [S1][S2]." and group.counts["marks_removed"] == 0


def test_check_field_never_supplements_uncited_or_outcome():
    uncited = pn.check_field(
        "The writ petition is allowed [S1]. Ramen Kalita served the department.", _three(), "allowed", 4
    )
    assert uncited.counts["removed"]["uncited"] == 1 and uncited.counts["supplemented"] == 0
    assert "Ramen" not in (uncited.text or "")
    outcome = pn.check_field(
        "The writ petition is allowed [S1]. The writ petition is dismissed [S2].", _three(), "allowed", 4
    )
    assert outcome.counts["removed"]["outcome"] == 1 and outcome.counts["supplemented"] == 0


def test_check_field_misspelt_name_removed():
    got = pn.check_field(
        "The writ petition is allowed [S1]. The petitioner Ramen Kalitha served the department [S1].",
        _three(),
        "allowed",
        4,
    )
    assert got.counts["removed"]["name"] == 1 and got.counts["supplemented"] == 0
    assert "Kalitha" not in (got.text or "")


def test_sum_checks_new_counts():
    a = {
        "holding": {"sentences": 1, "kept": 1, "marks_removed": 1, "supplemented": 0, "sources_added": 0},
        "reasoning": {"sentences": 2, "kept": 2, "marks_removed": 0, "supplemented": 1, "sources_added": 2},
    }
    b = {"directions": {"sentences": 1, "kept": 1, "marks_removed": 2, "supplemented": 1, "sources_added": 1}}
    total = pn.sum_checks([a, None, b, {"relevant": False}])
    assert (total["marks_removed"], total["supplemented"], total["sources_added"]) == (3, 2, 3)
    assert pn.sum_checks([])["supplemented"] == 0  # every version carries the keys


# ------------------------------------------------------------------------------------------------ the note


def _entry(
    seq,
    *,
    year=2024,
    outcome="allowed",
    state="written",
    holding=None,
    directions=None,
    reasoning=None,
    month=3,
):
    return SimpleNamespace(
        seq=seq,
        state=state,
        order_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        order_date=date(year, month, 12),
        form="judgment",
        outcome=outcome,
        against_state=outcome == "allowed",
        same_words_in=0,
        holding=holding if state == "written" else None,
        reasoning=reasoning if state == "written" else None,
        directions=directions if state == "written" else None,
        fields_withheld=[] if state != "withheld" else ["holding"],
        sources=[
            {"n": 1, "page": 14, "page_to": 15, "src": [100, 200]},
            {"n": 2, "page": 9, "page_to": 9, "src": [50, 90]},
        ],
        quotes={"S1": [{"txt": [1, 5], "src": [110, 120], "page": 14, "exact": True}]},
    )


def _facts(entries, **over):
    return {
        e.seq: pr.EntryFacts(
            case_id=uuid.uuid4(),
            case_no=f"WP(C)/{100 + e.seq}/2023",
            case_type="WP(C)",
            ref_no=None,
            judge="Hon'ble Mr Justice A",
            outcome_text="The writ petition is allowed.",
            outcome_page=14,
            directions=[{"text": "Regularise within three months.", "page": 15}],
            **over,
        )
        for e in entries
    }


def _version(**over):
    base = dict(
        state="written",
        model="qwen3.5:4b",
        finished_at=datetime(2026, 12, 14, 6, tzinfo=UTC),
        started_at=None,
        queued_at=None,
        retrieval={"kind": "hybrid"},
        cut_short=False,
        stop_reason=None,
        orders_done=3,
        orders_planned=3,
    )
    return SimpleNamespace(**{**base, **over})


NOTE = SimpleNamespace(issue="regularisation of contractual teachers", filters={})


def test_render_groups_year_then_outcome_then_date():
    es = [
        _entry(1, year=2025, outcome="dismissed", holding="A [S1]."),
        _entry(2, year=2023, outcome=None, holding="B [S1]."),
        _entry(3, year=2023, outcome="allowed", holding="C [S1].", month=5),
        _entry(4, year=2023, outcome="allowed", holding="D [S1].", month=1),
    ]
    view = pr.render(NOTE, _version(), es, _facts(es))
    assert [g["year"] for g in view["groups"]] == [2023, 2025]
    first = view["groups"][0]["outcomes"]
    assert [o["outcome"] for o in first] == ["allowed", None]
    assert first[-1]["label"] == "Outcome Not Read"
    assert [e["seq"] for e in first[0]["entries"]] == [4, 3]


def test_render_citation_numbers_in_reading_order():
    es = [
        _entry(1, year=2023, holding="A [S1].", directions="B [S2]."),
        _entry(3, year=2024, holding="C [S2]. D [S1].", reasoning="E [S2]."),
    ]
    view = pr.render(NOTE, _version(), es, _facts(es))
    e3 = view["groups"][1]["outcomes"][0]["entries"][0]
    assert e3["holding"] == "C [3]. D [4]." and e3["reasoning"] == "E [3]."
    c3 = next(c for c in view["citations"] if c["k"] == 3)
    assert (c3["seq"], c3["n"], c3["page"], c3["src"]) == (3, 2, 9, [50, 90])
    c4 = next(c for c in view["citations"] if c["k"] == 4)
    assert c4["quotes"] == [{"src": [110, 120], "page": 14, "exact": True}]
    assert "[3] WP(C)/103/2023, Judgment of 12 Mar 2024, page 9" in view["copy_text"]


def test_entry_heading_from_held_data_only():
    es = [_entry(1, holding="The court allowed it [S1].")]
    view = pr.render(NOTE, _version(), es, _facts(es))
    e = view["groups"][0]["outcomes"][0]["entries"][0]
    assert "WP(C)/101/2023" in e["heading"] and "12 Mar 2024" in e["heading"]
    assert "Hon'ble Mr Justice A" in e["heading"] and "Allowed (Read by Rule)" in e["heading"]
    assert "Against the State (Read by Rule)" in e["heading"]
    assert "The court allowed it" not in e["heading"]
    assert e["rule_facts"]["directions"] == [{"text": "Regularise within three months.", "page": 15}]


def test_left_out_and_no_match_and_cut_short_lines():
    es = [_entry(1, state="not_relevant"), _entry(2, state="stale"), _entry(3, state="failed")]
    view = pr.render(
        NOTE,
        _version(
            state="no_match", cut_short=True, stop_reason="time_limit", orders_done=3, orders_planned=12
        ),
        es,
        _facts(es),
    )
    assert view["groups"] == [] and [x["state"] for x in view["left_out"]] == [
        "not_relevant",
        "stale",
        "failed",
    ]
    assert view["left_out"][0]["reason"] == pr.NOT_RELEVANT_LINE
    assert pr.NO_MATCH_LINE in view["heading_lines"]
    assert any(line.startswith("Stopped after 3 orders of 12") for line in view["heading_lines"])


def test_withheld_entry_shows_rule_facts_only():
    es = [_entry(1, state="withheld")]
    view = pr.render(NOTE, _version(), es, _facts(es))
    e = view["groups"][0]["outcomes"][0]["entries"][0]
    assert e["holding"] is None and e["withheld_line"] == pr.WITHHELD_LINE
    assert view["citations"] == []


def test_copy_text_label_first_and_brief_when_long():
    long_ = " ".join(
        f"The court held point {i} on the regularisation of the petitioners [S1]." for i in range(3)
    )
    reason = " ".join(
        f"The reasoning runs through paragraph {i} of the long judgment at length [S2]." for i in range(4)
    )
    es = [
        _entry(
            i,
            year=2014 + i,
            holding=long_,
            reasoning=reason,
            directions="Regularise within three months [S1].",
        )
        for i in range(1, 13)
    ]
    view = pr.render(NOTE, _version(orders_done=12, orders_planned=12), es, _facts(es))
    assert view["copy_text"].startswith(pr.LABEL)
    assert view["copy_text_brief"].startswith(pr.LABEL)
    assert "Reasoning in Brief" in view["copy_text"] and "Reasoning in Brief" not in view["copy_text_brief"]
    assert len(view["copy_text_brief"]) < len(view["copy_text"])
    assert len(view["copy_text_brief"]) < pr.NOTE_MAX


def test_text_changed_flags():
    es = [_entry(1, holding="A [S1].")]
    view = pr.render(NOTE, _version(), es, _facts(es), changed={1})
    assert view["text_changed"] and pr.CHANGED_LINE in view["heading_lines"]
    assert view["citations"][0]["text_changed"] and view["citations"][0]["quotes"] == []


# ------------------------------------------------------------------------------------------------ the sources


def _reading(paragraphs, *, facts=None):
    body = ""
    paras = []
    for i, (part, words) in enumerate(paragraphs, start=1):
        a = len(body)
        body += words
        b = len(body)
        body += "\n"
        paras.append(
            {
                "i": i,
                "label": str(i),
                "page": 1 + i // 3,
                "page_to": 1 + i // 3,
                "src": [a + 7, b + 7],
                "txt": [a, b],
                "part": part,
            }
        )
    return SimpleNamespace(
        id=uuid.uuid4(),
        body_text=body,
        paragraphs=paras,
        facts=facts or {},
        form="judgment",
        procedural=False,
        outcome="allowed",
        order_date=date(2025, 3, 12),
        order_no="1",
        order_judge_name="A",
        case_no_text="WP(C)/1/2024",
        cnr="GAHC010000012024",
        coram=None,
        case_type_text="WP(C)",
        category=None,
        sub_category=None,
    )


class _NoSession:
    def execute(self, *_a, **_k):  # chunk_spans with no chunk ids reads nothing
        raise AssertionError("no database read expected")


def test_order_sources_fill_order_and_budget(monkeypatch):
    monkeypatch.setattr(ps, "chunk_spans", lambda _s, _ids: [])
    paras = (
        [("facts", f"Fact paragraph {i}. " * 20) for i in range(4)]
        + [("reasoning", f"Reasoning paragraph {i}. " * 30) for i in range(6)]
        + [("conclusion", f"Conclusion paragraph {i}. " * 10) for i in range(2)]
    )
    row = _reading(paras, facts={"directions": [{"txt": [0, 5]}]})
    out = ps.order_sources(_NoSession(), row.id, [], budget_chars=4000, passage_chars=1000, row=row)
    kinds = [s.kind for s in out]
    assert kinds[0] == "outcome"
    assert kinds.index("outcome") < kinds.index("reasoning")
    assert [s.n for s in out] == list(range(1, len(out) + 1))
    seen: list[int] = []
    for s in out:
        seen.extend(range(s.para_first, s.para_last + 1))
        assert len({row.paragraphs[i - 1]["part"] for i in range(s.para_first, s.para_last + 1)}) == 1
    assert len(seen) == len(set(seen))  # no paragraph twice
    assert sum(s.chars for s in out) <= 4000


def test_order_sources_one_part_body_gets_its_last_paragraphs(monkeypatch):
    monkeypatch.setattr(ps, "chunk_spans", lambda _s, _ids: [])
    row = _reading([("body", f"Body paragraph {i}. " * 15) for i in range(10)])
    out = ps.order_sources(_NoSession(), row.id, [], budget_chars=12000, passage_chars=1000, row=row)
    assert out[0].kind == "outcome" and out[0].para_last == 10


def test_given_sha256_rebuilds(monkeypatch):
    monkeypatch.setattr(ps, "chunk_spans", lambda _s, _ids: [])
    row = _reading([("conclusion", "The petition is allowed."), ("conclusion", "No costs.")])
    out = ps.order_sources(_NoSession(), row.id, [], budget_chars=12000, passage_chars=1000, row=row)
    for s in out:
        text_, equal = ps.given_text(row, s.stored())
        assert equal and text_ == s.text
    changed = SimpleNamespace(body_text="X" + row.body_text)
    assert not ps.given_text(changed, out[0].stored())[1]


# ------------------------------------------------------------------------------------------------ settings


def test_context_fit_preflight():
    ok = _settings(assistant_mode="ollama", research_index_enabled=True, precedent_notes_enabled=True)
    assert pn.context_fits(ok)
    tight = _settings(
        assistant_mode="ollama",
        precedent_order_chars=30_000,
        precedent_entry_tokens=1500,
        assistant_ollama_num_ctx=8192,
    )
    assert not pn.context_fits(tight)
    codes = {f.variable: f.level for f in preflight.precedent_rules(tight)}
    assert codes == {"PRECEDENT_ORDER_CHARS": "error"}
    assert preflight.precedent_rules(ok) == []


def test_preflight_warns_switch_in_another_mode():
    s = _settings(assistant_mode="preview", precedent_notes_enabled=True)
    codes = {f.variable: f.level for f in preflight.precedent_rules(s)}
    assert codes == {"PRECEDENT_NOTES_ENABLED": "warning"}
    assert not pn.enabled(s)
    assert pn.enabled(
        _settings(assistant_mode="ollama", research_index_enabled=True, precedent_notes_enabled=True)
    )
    assert not pn.enabled(
        _settings(assistant_mode="ollama", research_index_enabled=False, precedent_notes_enabled=True)
    )


def test_settings_bounds():
    s = _settings()
    assert (s.precedent_notes_enabled, s.precedent_note_cases, s.precedent_note_seconds) == (False, 12, 300)
    assert (s.precedent_call_seconds, s.precedent_entry_tokens, s.precedent_order_chars) == (60, 600, 12_000)
    assert (s.precedent_notes_per_day, s.precedent_queue_max) == (10, 5)
    for bad in ({"precedent_note_cases": 2}, {"precedent_note_cases": 26}, {"precedent_call_seconds": 281}):
        with pytest.raises(ValueError):
            _settings(**bad)


# ------------------------------------------------------------------------------------------------ the writing call


def _request() -> WriteRequest:
    return WriteRequest(
        request_id=uuid.uuid4(),
        kind=pn.TASK_KIND,
        sources=(WriteSource("S1", "court_order", HEADER, BODY),),
        instructions=pn.PRECEDENT_SYSTEM_PROMPT,
        task=pn.PRECEDENT_TASK,
        schema=pn.PRECEDENT_SCHEMA,
        limits={"num_predict": 600, "timeout": 60, "json_in_text": True},
        preface=pn.preface("regularisation of contractual teachers"),
    )


def _conn(f: FakeOllama) -> ol.OllamaConnector:
    return ol.OllamaConnector(
        object(), _settings(assistant_mode="ollama", assistant_ollama_num_ctx=16384), client=f.client()
    )


ENTRY = {"relevant": True, "holding": "The petition is allowed [S1].", "reasoning": "", "directions": ""}


def test_write_cited_sends_format_and_same_num_ctx():
    f = FakeOllama()
    f.replies.append(chat_reply(json.dumps(ENTRY)))
    got = asyncio.run(_conn(f).write(_request()))
    body = f.chats[-1]
    assert body["format"] == pn.PRECEDENT_SCHEMA and body["think"] is False
    assert body["options"] == {"temperature": 0, "num_ctx": 16384, "num_predict": 600}
    user = body["messages"][1]["content"]
    assert user.startswith("The officer's issue: regularisation") and user.index("Sources:") > 0
    assert body["messages"][0]["content"] == pn.PRECEDENT_SYSTEM_PROMPT
    assert got.parts["relevant"] == ["true"] and got.parts["holding"] == ["The petition is allowed [S1]."]


def test_write_cited_parses_json_and_reads_object_in_text():
    f = FakeOllama()
    f.replies.append(
        chat_reply("Here it is:\n```json\n" + json.dumps({**ENTRY, "relevant": False}) + "\n```")
    )
    got = asyncio.run(_conn(f).write(_request()))
    assert got.parts["relevant"] == ["false"]


def test_invalid_json_raises_invalid_reply():
    f = FakeOllama()
    f.replies.append(chat_reply("not json at all"))
    with pytest.raises(SourceTraceProtocolError) as err:
        asyncio.run(_conn(f).write(_request()))
    assert err.value.details.get("family") == "invalid_reply"


# ------------------------------------------------------------------------------------------------ boundaries


def _code(path: Path) -> str:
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


INTERNAL = (
    "case_notes",
    "case_note_attachments",
    "case_note_drafts",
    "custody",
    "custody_history",
    "case_stages",
    "general_requests",
    "assistant_messages",
    "CaseNote",
    "Custody",
    "CaseNoteDraft",
    "GeneralRequest",
)


@pytest.mark.parametrize("name", PRECEDENT_MODULES)
def test_precedent_readers_touch_only_court_tables(name):
    code = _code(SERVICES / name)
    for t in INTERNAL:
        assert not re.search(rf"\b{t}\b", code), f"{name} names {t}"
    for table in re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+)", code):
        assert table in {
            "order_sections",
            "orders",
            "cases",
            "research_chunks",
            "precedent_note_versions",
            "precedent_note_entries",
            "precedent_notes",
            "case_parties",
        }, f"{name} reads {table}"


@pytest.mark.parametrize("name", PRECEDENT_MODULES)
def test_precedent_service_does_not_import_ollama_client(name):
    imports = _imports(SERVICES / name)
    assert not any(m.startswith("aslms.integration.ollama") for m in imports)
    assert not any(m.startswith("aslms.integration.napix") for m in imports)
    assert "/api/chat" not in (SERVICES / name).read_text("utf-8")
    assert "fetch_queue" not in _code(SERVICES / name)


# ------------------------------------------------------------------------------------------------ people first


def test_person_writing_pauses_background_summaries():
    from aslms.services import model_gate
    from tests.redis_stub import RedisStub

    r = RedisStub()
    assert model_gate.assistant_idle(r, 0)
    model_gate.set_person_writing(r)
    assert model_gate.person_writing(r) and not model_gate.assistant_idle(r, 0)
    model_gate.clear_person_writing(r)
    assert model_gate.assistant_idle(r, 0)
    assert not model_gate.person_writing(None)


def test_background_slot_refused_while_a_question_waits():
    f = FakeOllama()
    conn = _conn(f)
    slot = conn.admission_background()
    assert slot is not None
    slot.release()
    conn._waiting = 1
    assert conn.admission_background() is None
    conn._waiting = 0
    f.held = False
    conn._cache = None
    with pytest.raises(ol.ModelUnavailable):
        conn.admission_background()
