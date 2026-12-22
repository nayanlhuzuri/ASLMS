"""Precedent notes against the database (design `precedent-notes`, "Tests", database). The chat and embedding models
are `FakeOllama` (never a real model): the tables' guards, the request rules (switches, limits, filters), the search
ranked by order then by case, the runner's end states, time limit, entry timeout and restart sweep, people's questions
first, the chain recorded on every entry, the reading side (own notes only, versions, text changed, passage, the
court-record view), the audit rows without text, the status and data-health blocks."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date

import pytest
import sqlalchemy as sa

from aslms.domain.cases import CaseParty, PartyRole
from aslms.domain.documents import DocumentText, OrderKind
from aslms.domain.events import AuditLog
from aslms.domain.precedent import PrecedentNote, PrecedentNoteEntry, PrecedentNoteVersion
from aslms.services import assistant as svc
from aslms.services import data_health
from aslms.services import precedent_notes as pn
from aslms.services import precedent_runner as runner_mod
from aslms.services import precedent_sources as ps
from aslms.services import research_embed as remb
from aslms.services.assistant_ollama import OllamaConnector
from aslms.services.assistant_preview import PreviewConnector
from tests.db import research_support as rs
from tests.db import workflow_support as w
from tests.db.world import make_case
from tests.fakes.ollama import Delay

ISSUE = "release of retiral benefits withheld for want of vigilance clearance"
ENTRY = {
    "relevant": True,
    "holding": "The respondents are directed to release the retiral benefits of the petitioner [S1].",
    "reasoning": "",
    "directions": "",
}


def _settings(**over):
    base = {"precedent_notes_enabled": True}
    base.update(over)
    return rs.settings(**base)


def _connector(world, fake, **over) -> OllamaConnector:
    conn = OllamaConnector(world.Session, _settings(**over), client=fake.client())
    conn.fake = fake  # type: ignore[attr-defined]
    return conn


def _reply(fake, entry=None):
    fake.default = json.dumps(entry or ENTRY)


def _index(world, fake):
    with world.Session() as s:
        rs.read_orders(s)
        s.execute(
            sa.update(DocumentText).values(
                search_vector=sa.func.to_tsvector("english", DocumentText.full_text)
            )
        )
        s.commit()
    remb.backfill(world.Session, fake.client(), rs.settings(), pause_ms=0, sleep=lambda _x: None)


@pytest.fixture()
def scene(world):
    """Case A (EDU, edu_off1's) with a judgment and a final order on retiral benefits; case B (another department's,
    the State a respondent) with a judgment on the same; case C with an interim order on the same. All indexed."""
    fake = rs.fake()
    _reply(fake)
    with world.Session() as s:
        a = w.claimed_case(s, world, officer="edu_off1", case_no="WP(C)/501/2025")
        b = make_case(s, case_no="WP(C)/777/2025")
        c = make_case(s, case_no="WP(C)/888/2025")
        s.add(CaseParty(case_id=b.id, role=PartyRole.RESPONDENT, party_no=1, name="THE STATE OF ASSAM",
                        name_normalised="the state of assam"))  # fmt: skip
        oa = rs.court_order(s, a, body=rs.PENSION_BODY, heading="JUDGMENT", kind=OrderKind.JUDGMENT,
                            day=date(2025, 3, 12))  # fmt: skip
        oa2 = rs.court_order(s, a, body=rs.PENSION_BODY.replace("60 (sixty)", "90 (ninety)"), heading="ORDER",
                             kind=OrderKind.FINAL, day=date(2025, 6, 2))  # fmt: skip
        ob = rs.court_order(s, b, body=rs.PENSION_BODY.replace("teacher", "headmaster"), heading="JUDGMENT",
                            kind=OrderKind.JUDGMENT, day=date(2024, 8, 5))  # fmt: skip
        oc = rs.court_order(s, c, body=rs.PENSION_BODY.replace("teacher", "lecturer"), heading="ORDER",
                            kind=OrderKind.INTERIM, day=date(2025, 1, 9))  # fmt: skip
        s.commit()
        ids = {"a": a.id, "b": b.id, "c": c.id, "oa": oa.id, "oa2": oa2.id, "ob": ob.id, "oc": oc.id}
    _index(world, fake)
    return {**ids, "fake": fake}


def _request(world, conn, key="edu_off1", *, issue=ISSUE, filters=None, cases=None):
    with world.Session() as s:
        actor, user = world.actor(s, key)
        note, version = pn.request(
            s, actor, user, issue=issue, filters=filters, cases=cases, settings=conn.settings, connector=conn
        )
        s.commit()
        return note.id, version.id


def _run(world, conn, **kw):
    r = runner_mod.Runner(world.Session, conn, conn.settings, **kw)
    return asyncio.run(r.run_once())


def _version(world, version_id) -> PrecedentNoteVersion:
    with world.Session() as s:
        return s.get(PrecedentNoteVersion, version_id)


def _entries(world, version_id) -> list[PrecedentNoteEntry]:
    with world.Session() as s:
        return list(
            s.scalars(
                sa.select(PrecedentNoteEntry)
                .where(PrecedentNoteEntry.version_id == version_id)
                .order_by(PrecedentNoteEntry.seq)
            ).all()
        )


def _audits(world, action):
    with world.Session() as s:
        return list(
            s.scalars(
                sa.select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at)
            ).all()
        )


# ------------------------------------------------------------------------------------------------ the tables


def _written_note(world, scene):
    conn = _connector(world, scene["fake"])
    note_id, vid = _request(world, conn)
    assert _run(world, conn)
    return conn, note_id, vid


def test_entries_append_only_and_version_frozen(world, scene):
    _conn, note_id, vid = _written_note(world, scene)
    assert _version(world, vid).state.value == "written"
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(
            sa.text("UPDATE precedent_note_entries SET holding = 'x' WHERE version_id = :v"), {"v": vid}
        )
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("DELETE FROM precedent_note_entries WHERE version_id = :v"), {"v": vid})
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("UPDATE precedent_note_versions SET orders_done = 9 WHERE id = :v"), {"v": vid})
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("DELETE FROM precedent_note_versions WHERE id = :v"), {"v": vid})


def test_note_touch_only_listed_columns(world, scene):
    conn = _connector(world, scene["fake"])
    note_id, _vid = _request(world, conn)
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("UPDATE precedent_notes SET issue = 'another issue' WHERE id = :n"), {"n": note_id})
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("UPDATE precedent_notes SET last_version = 0 WHERE id = :n"), {"n": note_id})
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("DELETE FROM precedent_notes WHERE id = :n"), {"n": note_id})
    with world.Session() as s:
        s.execute(
            sa.text("UPDATE precedent_notes SET last_activity_at = now() WHERE id = :n"), {"n": note_id}
        )
        s.commit()


# ------------------------------------------------------------------------------------------------ requesting


def test_request_switches_and_mode(world, scene):
    fake = scene["fake"]
    for over in (
        {"precedent_notes_enabled": False},
        {"research_index_enabled": False},
    ):
        conn = _connector(world, fake, **over)
        with pytest.raises(pn.PrecedentOff):
            _request(world, conn)
    preview = PreviewConnector(world.Session, _settings(assistant_mode="preview"))
    with world.Session() as s:
        actor, user = world.actor(s, "edu_off1")
        with pytest.raises(pn.PrecedentOff):
            pn.request(
                s, actor, user, issue=ISSUE, filters=None, cases=None, settings=_settings(), connector=preview
            )
        assert pn.status(s, _settings(assistant_mode="preview"), preview, user)["state"] == "off"


def test_preview_mode_no_notes(world, scene):
    preview = PreviewConnector(world.Session, _settings(assistant_mode="preview"))
    with world.Session() as s:
        _actor, user = world.actor(s, "edu_off1")
        assert (
            svc.status(s, user, _settings(assistant_mode="preview"), connector=preview)["precedent"]["state"]
            == "off"
        )


def test_one_in_progress_daily_limit_and_queue(world, scene):
    conn = _connector(world, scene["fake"], precedent_notes_per_day=2, precedent_queue_max=2)
    _request(world, conn)
    with pytest.raises(pn.PrecedentInProgress):
        _request(world, conn)
    _request(world, conn, "edu_off2")
    with pytest.raises(pn.PrecedentBusy):  # two waiting in all
        _request(world, conn, "edu_admin")
    assert _run(world, conn) and _run(world, conn)
    _request(world, conn)
    assert _run(world, conn)
    with pytest.raises(pn.PrecedentLimit) as err:
        _request(world, conn)
    assert err.value.extra["resets_at"].endswith("+00:00") or "T" in err.value.extra["resets_at"]


def test_bad_issue_and_filter(world, scene):
    conn = _connector(world, scene["fake"])
    with pytest.raises(pn.BadIssue):
        _request(world, conn, issue="ab")
    for bad in ({"forms": ["weekly"]}, {"act": "no-such-act"}, {"cases": [str(uuid.uuid4())]}):
        with pytest.raises(pn.BadFilter):
            _request(world, conn, filters=bad)


def test_default_forms_and_substantive_forced(world, scene):
    conn = _connector(world, scene["fake"])
    note_id, vid = _request(world, conn)
    with world.Session() as s:
        note = s.get(PrecedentNote, note_id)
        assert "substantive_only" not in note.filters
        f = pn.filters_of(note)
        assert f.forms == ("judgment", "final") and f.substantive_only
    assert _run(world, conn)
    orders = {e.order_id for e in _entries(world, vid)}
    assert scene["oc"] not in orders  # interim: only when asked
    _run_all(world, conn)
    with world.Session() as s:
        actor, user = world.actor(s, "edu_off1")
        _n, v2 = pn.request(s, actor, user, issue=ISSUE, filters={"forms": ["interim"]}, cases=None,
                            settings=conn.settings, connector=conn)  # fmt: skip
        s.commit()
        v2 = v2.id
    assert _run(world, conn)
    assert {e.order_id for e in _entries(world, v2)} == {scene["oc"]}


def _run_all(world, conn):
    while _run(world, conn):
        pass


# ------------------------------------------------------------------------------------------------ the search


def test_ranked_orders_one_per_case_and_cap(world, scene):
    conn = _connector(world, scene["fake"])
    _note, vid = _request(world, conn)
    assert _run(world, conn)
    es = _entries(world, vid)
    cases = [e.case_id for e in es]
    assert len(cases) == len(set(cases)) and scene["a"] in cases and scene["b"] in cases
    assert len([o for o in (scene["oa"], scene["oa2"]) if o in {e.order_id for e in es}]) == 1
    v = _version(world, vid)
    assert v.orders_planned == len(es) and v.candidates and any(c["chosen"] is False for c in v.candidates)
    _note2, vid2 = _request(world, conn, "edu_off2", cases=1)
    assert _run(world, conn)
    assert len(_entries(world, vid2)) == 1


def test_shared_body_one_entry_with_same_order_cases(world):
    fake = rs.fake()
    _reply(fake)
    with world.Session() as s:
        a = make_case(s, case_no="WP(C)/601/2025")
        b = make_case(s, case_no="WP(C)/602/2025")
        rs.court_order(
            s, a, body=rs.PENSION_BODY, heading="JUDGMENT", kind=OrderKind.JUDGMENT, day=date(2025, 3, 12)
        )
        rs.court_order(
            s, b, body=rs.PENSION_BODY, heading="JUDGMENT", kind=OrderKind.JUDGMENT, day=date(2025, 3, 12)
        )
        s.commit()
        a_id, b_id = a.id, b.id
    _index(world, fake)
    conn = _connector(world, fake)
    _note, vid = _request(world, conn)
    assert _run(world, conn)
    es = _entries(world, vid)
    # one body held by two cases: one entry, naming the other case
    assert len(es) == 1 and es[0].same_words_in == 1 and len(es[0].same_order_cases) == 1
    assert {es[0].case_id, *es[0].same_order_cases} == {a_id, b_id}
    with world.Session() as s:
        missing = s.scalar(
            sa.text(
                "SELECT count(*) FROM precedent_note_entries e, unnest(e.same_order_cases) c(id) "
                "WHERE NOT EXISTS (SELECT 1 FROM cases k WHERE k.id = c.id)"
            )
        )
        assert missing == 0


def test_words_only_when_query_embed_fails(world, scene):
    fake = scene["fake"]
    fake.embed_loaded = False  # the embedding model is not loaded: words only, a load started
    conn = _connector(world, fake)
    _note, vid = _request(world, conn)
    assert _run(world, conn)
    v = _version(world, vid)
    assert v.retrieval["kind"] == "words_only" and v.embed_model_key is None
    assert v.state.value == "written"


def test_stale_text_dropped_never_cited(world, scene):
    conn = _connector(world, scene["fake"])
    with world.Session() as s:
        s.execute(
            sa.update(DocumentText)
            .where(DocumentText.document_id == sa.select(rs.Order.document_id).where(rs.Order.id == scene["ob"]).scalar_subquery())
            .values(full_text=DocumentText.full_text + " ")
        )  # fmt: skip
        s.commit()
    _note, vid = _request(world, conn)
    assert _run(world, conn)
    es = _entries(world, vid)
    assert scene["ob"] not in {e.order_id for e in es if e.state.value == "written"}
    assert all(e.state.value == "stale" for e in es if e.order_id == scene["ob"])
    assert _version(world, vid).retrieval["stale_dropped"] >= 1 or scene["ob"] in {e.order_id for e in es}
    assert all("headmaster" not in json.dumps(c) for c in scene["fake"].chats)


# ------------------------------------------------------------------------------------------------ the runner


def test_runner_end_states_and_the_chain(world, scene):
    conn, note_id, vid = _written_note(world, scene)
    v = _version(world, vid)
    assert v.state.value == "written" and not v.cut_short and v.finished_at is not None
    assert v.model and v.prompt_version == pn.PRECEDENT_PROMPT_VERSION and v.checks_version == 1
    assert v.retrieval["kind"] == "hybrid"
    assert v.embed_model_key == rs.KEY and v.checks["sentences"] >= 1
    es = _entries(world, vid)
    e = next(x for x in es if x.state.value == "written")
    assert e.holding.endswith("[S1].") and e.pdf_sha256 and e.text_sha256 and e.parser_version >= 1
    assert e.chunk_ids and e.chunker_version is not None and e.engine["retried"] is False
    with world.Session() as s:
        row = ps.reading_row(s, e.reading_id)
        for src in e.sources:
            text_, equal = ps.given_text(row, src)
            assert equal and src["given_sha256"]
    body = conn.fake.chats[-1]
    assert body["format"] == pn.PRECEDENT_SCHEMA and body["options"]["num_predict"] == 600
    assert body["messages"][1]["content"].startswith("The officer's issue: " + ISSUE)
    # no_match: every entry not relevant
    _reply(conn.fake, {**ENTRY, "relevant": False})
    _n, vid2 = _request(world, conn, "edu_off2")
    assert _run(world, conn)
    assert _version(world, vid2).state.value == "no_match"
    assert {e.state.value for e in _entries(world, vid2)} == {"not_relevant"}
    # nothing found (words only: the meaning list always has a nearest order)
    conn.fake.embed_loaded = False
    conn._embed_cache = None
    _n, vid3 = _request(world, conn, "edu_admin", issue="zebra crossing kangaroo trampoline")
    assert _run(world, conn)
    v3 = _version(world, vid3)
    assert v3.state.value == "no_match" and v3.orders_planned == 0


def test_runner_failed_model_unavailable_and_search(world, scene, monkeypatch):
    fake = scene["fake"]
    conn = _connector(world, fake)
    _n, vid = _request(world, conn)
    fake.loaded = False
    fake.held = False  # missing: never ready
    clock = iter(range(0, 100000, 30))
    r = runner_mod.Runner(world.Session, conn, conn.settings, clock=lambda: next(clock), sleep=_nosleep)
    assert asyncio.run(r.run_once())
    v = _version(world, vid)
    assert v.state.value == "failed" and v.error_family == "model_unavailable"
    fake.loaded = fake.held = True
    conn._cache = None
    monkeypatch.setattr(runner_mod.rsearch, "ranked_orders", _boom)
    _n, vid2 = _request(world, conn)
    assert _run(world, conn)
    v2 = _version(world, vid2)
    assert v2.state.value == "failed" and v2.error_family == "search"


async def _nosleep(_x):
    return None


def _boom(*_a, **_k):
    raise sa.exc.OperationalError("SELECT", {}, Exception("canceling statement due to statement timeout"))


def test_time_limit_cut_short_keeps_entries(world, scene):
    conn = _connector(world, scene["fake"], precedent_note_seconds=60)
    _n, vid = _request(world, conn)
    ticks = iter([0, 0] + [i * 40 for i in range(1, 1000)])
    r = runner_mod.Runner(world.Session, conn, conn.settings, clock=lambda: next(ticks), sleep=_nosleep)
    assert asyncio.run(r.run_once())
    v = _version(world, vid)
    assert v.cut_short and v.stop_reason in ("time_limit", "wall_limit")
    assert v.state.value == "written" and 1 <= v.orders_done < v.orders_planned


def test_entry_timeout_failed_and_continues(world, scene):
    fake = scene["fake"]
    conn = _connector(world, fake, precedent_call_seconds=10)
    fake.replies.append(Delay(30))
    _n, vid = _request(world, conn)
    r = runner_mod.Runner(world.Session, conn, conn.settings)
    r.cfg  # noqa: B018
    asyncio.run(_with_short_call(r))
    es = _entries(world, vid)
    assert es[0].state.value == "failed" and es[0].error_family in ("timeout", "unavailable")
    assert any(e.state.value == "written" for e in es[1:])
    assert _version(world, vid).state.value == "written"


async def _with_short_call(r):
    real = r.connector.write

    async def short(request, *, timeout=None):
        return await asyncio.wait_for(real(request, timeout=0.2), timeout=0.2)

    r.connector.write = short
    return await r.run_once()


def test_invalid_json_retried_once_then_failed(world, scene):
    fake = scene["fake"]
    conn = _connector(world, fake)
    from tests.fakes.ollama import chat_reply

    fake.replies.extend([chat_reply("not json"), chat_reply("still not json")])
    _n, vid = _request(world, conn)
    assert _run(world, conn)
    es = _entries(world, vid)
    assert (
        es[0].state.value == "failed" and es[0].error_family == "format" and es[0].engine["retried"] is True
    )


def test_stale_sweep_interrupted(world, scene):
    conn, _note, _vid = _written_note(world, scene)
    _n, vid = _request(world, conn, "edu_off2")
    claimed = runner_mod.claim_next(world.Session)
    assert claimed.version_id == vid
    with world.Session() as s:
        s.execute(
            sa.text(
                "UPDATE precedent_note_versions SET heartbeat_at = now() - interval '1 hour' WHERE id = :v"
            ),
            {"v": vid},
        )
        s.commit()
    assert runner_mod.sweep_stale(world.Session, conn.settings) == 1
    v = _version(world, vid)
    assert v.state.value == "failed" and v.error_family == "interrupted"


def test_question_goes_before_next_entry(world, scene):
    conn = _connector(world, scene["fake"])
    _n, vid = _request(world, conn)
    conn._waiting = 1  # a question waits for the slot
    assert conn.admission_background() is None
    seen = {"asked": 0}
    real = conn.admission_background

    def gate():
        seen["asked"] += 1
        if seen["asked"] >= 3:
            conn._waiting = 0
        return real()

    conn.admission_background = gate
    assert _run(world, conn, sleep=_nosleep)
    assert seen["asked"] >= 3 and _version(world, vid).state.value == "written"


def test_runner_never_touches_fetch_queue_or_napix(world, scene):
    with world.Session() as s:
        before = s.scalar(sa.text("SELECT count(*) FROM fetch_queue"))
        calls = s.scalar(sa.text("SELECT count(*) FROM napix_call_log"))
    _written_note(world, scene)
    with world.Session() as s:
        assert s.scalar(sa.text("SELECT count(*) FROM fetch_queue")) == before
        assert s.scalar(sa.text("SELECT count(*) FROM napix_call_log")) == calls


# ------------------------------------------------------------------------------------------------ reading


def test_own_notes_only(world, scene):
    conn, note_id, vid = _written_note(world, scene)
    for key in ("edu_off2", "root"):
        with world.Session() as s:
            actor, user = world.actor(s, key)
            assert pn.notes(s, user)["items"] == []
            with pytest.raises(pn.PrecedentNoteNotFound):
                pn.note(s, user, note_id)
            with pytest.raises(pn.PrecedentNoteNotFound):
                pn.passage(s, user, note_id, 1, 1)
            with pytest.raises(pn.PrecedentNoteNotFound):
                pn.write_again(s, actor, user, note_id, settings=conn.settings, connector=conn)
            order = _entries(world, vid)[0].order_id
            with pytest.raises(svc.CourtOrderNotFound):
                svc.court_order_view(s, actor, user, order, None, svc.Anchor(precedent_version_id=vid))


def test_write_again_new_version_old_kept(world, scene):
    conn, note_id, vid = _written_note(world, scene)
    with world.Session() as s:
        actor, user = world.actor(s, "edu_off1")
        _note, v2 = pn.write_again(s, actor, user, note_id, settings=conn.settings, connector=conn)
        s.commit()
        assert v2.version == 2
    assert _run(world, conn)
    with world.Session() as s:
        _a, user = world.actor(s, "edu_off1")
        got = pn.note(s, user, note_id)
        assert got["version"]["version"] == 2 and [x["version"] for x in got["versions"]] == [2, 1]
        assert pn.note(s, user, note_id, version=1)["version"]["state"] == "written"
        listed = pn.notes(s, user)["items"]
        assert listed[0]["last_version"] == 2 and listed[0]["entries_written"] >= 1
    assert len(_audits(world, pn.REQUESTED)) == 2


def test_text_changed_flag_on_read_and_passage(world, scene):
    _conn, note_id, vid = _written_note(world, scene)
    with world.Session() as s:
        _a, user = world.actor(s, "edu_off1")
        view = pn.note(s, user, note_id)
        assert view["text_changed"] is False and view["citations"]
        c = view["citations"][0]
        got = pn.passage(s, user, note_id, 1, c["k"])
        assert got["text_changed"] is False and got["highlights"][0]["kind"] == "passage"
        h = got["highlights"][0]
        assert 0 <= h["start"] < h["end"] <= len(got["page_text"])
        with pytest.raises(pn.PrecedentNoteNotFound):
            pn.passage(s, user, note_id, 1, 999)
        s.execute(
            sa.update(DocumentText)
            .where(DocumentText.document_id == c["document_id"])
            .values(full_text=DocumentText.full_text + " changed")
        )
        s.commit()
    with world.Session() as s:
        _a, user = world.actor(s, "edu_off1")
        view = pn.note(s, user, note_id)
        assert view["text_changed"] and pn.render_.CHANGED_LINE in view["heading_lines"]
        assert pn.passage(s, user, note_id, 1, c["k"])["text_changed"] is True


def test_court_order_view_by_precedent_version_audited(world, scene):
    _conn, note_id, vid = _written_note(world, scene)
    cited = {e.order_id for e in _entries(world, vid) if e.state.value == "written"}
    order = next(iter(cited))
    with world.Session() as s:
        actor, user = world.actor(s, "edu_off1")
        got = svc.court_order_view(s, actor, user, order, None, svc.Anchor(precedent_version_id=vid))
        s.commit()
        assert got["order"]["id"] == order and "ref_no" not in got["case"]
        with pytest.raises(svc.CourtOrderNotFound):
            svc.court_order_view(s, actor, user, scene["oc"], None, svc.Anchor(precedent_version_id=vid))
    row = _audits(world, "assistant.court_order_opened")[-1]
    assert row.after["precedent_version_id"] == str(vid) and row.after["message_id"] is None


def test_audit_rows_counts_no_text(world, scene):
    _conn, note_id, _vid = _written_note(world, scene)
    req = _audits(world, pn.REQUESTED)[-1]
    done = _audits(world, pn.WRITTEN)[-1]
    assert req.entity_id == note_id and req.after["issue_chars"] == len(ISSUE)
    assert done.after["state"] == "written" and done.after["via"] == "precedent_runner"
    assert done.after["entries"]["written"] >= 1 and "removed" in done.after["checks"]
    for row in (req, done):
        text_ = json.dumps(row.after)
        assert "retiral" not in text_ and "vigilance" not in text_


def test_data_health_and_status(world, scene, monkeypatch):
    conn, _note, _vid = _written_note(world, scene)
    with world.Session() as s:
        _a, user = world.actor(s, "edu_off1")
        block = data_health.precedent_block(s, conn.settings)
        assert block["enabled"] and block["versions_7d"]["written"] == 1 and block["timed_out"] == []
        assert block["entries_7d"]["written"] >= 1 and block["queued"] == 0
        st = svc.status(s, user, conn.settings, connector=conn)["precedent"]
        assert st == {
            "state": "ready",
            "cases_max": 12,
            "queue": 0,
            "mine": {"in_progress": False, "left_today": 9},
        }
        from aslms.services import reporting_common

        monkeypatch.setattr(reporting_common, "isolated", lambda *_a, part=None, **_k: (None, True))
        late = pn.health(s, conn.settings, timeout_s=1, restore_s=30)
        assert late["queued"] is None and set(late["timed_out"]) == {
            "queue",
            "recent",
            "cut_short",
            "medians",
            "entries",
        }
        assert pn.check(s, conn.settings) == {
            "same_order_cases_missing": 0,
            "versions_stuck": 0,
            "entries_not_court_order": 0,
        }


# ------------------------------------------------------------------------------------------------ design summaries-long-cases

NAMED_BODY = rs.PENSION_BODY.replace("The petitioner retired", "The petitioner Ramen Kalita retired")


def _one_source_per_paragraph(real):
    """The real sources of the reading, re-cut one paragraph to a source, so a name sits in a source of its own."""

    def cut(session, reading_id, matched_chunks, *, budget_chars, passage_chars, row=None):
        row = row if row is not None else ps.reading_row(session, reading_id)
        if not real(session, reading_id, matched_chunks, budget_chars=budget_chars, passage_chars=passage_chars,
                    row=row):  # fmt: skip
            return []
        f = ps._Filler(row, 10**6)
        for p in f.paras:
            f.add("outcome", [int(p["i"])], 10**6)
        for n, src in enumerate(f.out, start=1):
            src.n = n
        return f.out

    return cut


def test_entry_written_with_supplemented_source(world, monkeypatch):
    """Decision 7: a reply whose reasoning cites the wrong source for a party name gives an entry `written` with the
    reasoning kept, the added mark in the stored text and the counts on the field and the version."""
    fake = rs.fake()
    _reply(
        fake,
        {
            "relevant": True,
            "holding": "The respondents are directed to release the retiral benefits of the petitioner [S3].",
            "reasoning": "The petitioner Ramen Kalita retired as a teacher [S3].",
            "directions": "",
        },
    )
    with world.Session() as s:
        case = w.claimed_case(s, world, officer="edu_off1", case_no="WP(C)/502/2025")
        rs.court_order(s, case, body=NAMED_BODY, heading="JUDGMENT", kind=OrderKind.JUDGMENT,
                       day=date(2025, 3, 12))  # fmt: skip
        s.commit()
    _index(world, fake)
    monkeypatch.setattr(runner_mod.ps, "order_sources", _one_source_per_paragraph(ps.order_sources))
    conn = _connector(world, fake)
    _note_id, vid = _request(world, conn)
    assert _run(world, conn)
    (entry,) = [e for e in _entries(world, vid) if e.state.value == "written"]
    assert len(entry.sources) == 3
    assert entry.reasoning == "The petitioner Ramen Kalita retired as a teacher [S3][S2]."
    c = entry.checks["reasoning"]
    assert (c["supplemented"], c["sources_added"], c["added"], c["marks_removed"]) == (1, 1, ["S2"], 0)
    assert entry.checks["holding"]["supplemented"] == 0
    version = _version(world, vid)
    assert version.prompt_version == pn.PRECEDENT_PROMPT_VERSION == 2
    assert version.checks["supplemented"] == 1 and version.checks["sources_added"] == 1
    assert _audits(world, pn.WRITTEN)[-1].after["checks"]["supplemented"] == 1
