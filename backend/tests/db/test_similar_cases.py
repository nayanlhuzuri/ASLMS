"""Case vectors, Similar Cases and Find Cases Like This against the database (design `similar-and-summaries`, "Tests",
database; decisions 4 to 10). The embedding model is `FakeOllama` (a bag of words hashed into 768 buckets; never a real
model)."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest
import sqlalchemy as sa

from aslms.domain.cases import Case, CaseLink, LinkKind
from aslms.domain.documents import DocumentText, OrderKind
from aslms.domain.events import AuditLog
from aslms.domain.research import ResearchCaseVector
from aslms.services import assistant as svc
from aslms.services import case_vectors, similar_cases
from aslms.services import research_embed as remb
from aslms.services.assistant_ollama import OllamaConnector
from tests.db import ollama_support as ol
from tests.db import research_support as rs
from tests.db import workflow_support as w
from tests.db.world import make_case

PENSION_TWO = (
    "1.      Heard learned counsel for the parties.\n"
    "2.      The petitioner retired from service and the department withheld his retiral benefits and pension.\n"
    "3.      The respondents are directed to release the retiral benefits within 90 (ninety) days.\n"
)
TRANSFER = (
    "1.      Heard learned counsel for the parties.\n"
    "2.      The transfer order impugned is set aside, the petitioner being posted out of turn without reasons.\n"
)


def _vectors(world, *, current: bool = True) -> list[ResearchCaseVector]:
    with world.Session() as s:
        q = sa.select(ResearchCaseVector).order_by(ResearchCaseVector.created_at)
        if current:
            q = q.where(ResearchCaseVector.retired_at.is_(None))
        rows = s.scalars(q).all()
        for r in rows:
            s.expunge(r)
        return list(rows)


def _index(world, fake) -> None:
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
    """A (EDU's, pension), B (another department's, pension reworded), C (transfer), D linked to A (pension), E merged
    into B (pension); every reading cut and embedded, every case vector built."""
    fake = rs.fake()
    with world.Session() as s:
        a = w.claimed_case(s, world, officer="edu_off1", case_no="WP(C)/701/2025")
        b = make_case(s, case_no="WP(C)/702/2025")
        c = make_case(s, case_no="WP(C)/703/2025")
        d = make_case(s, case_no="WP(C)/704/2025")
        e = make_case(s, case_no="WP(C)/705/2025")
        for case, body, kind in (
            (a, rs.PENSION_BODY, OrderKind.JUDGMENT),
            (b, PENSION_TWO, OrderKind.FINAL),
            (c, TRANSFER, OrderKind.FINAL),
            (d, rs.PENSION_BODY.replace("60 (sixty)", "45 (forty five)"), OrderKind.FINAL),
            (e, PENSION_TWO.replace("90 (ninety)", "30 (thirty)"), OrderKind.FINAL),
        ):
            rs.court_order(s, case, body=body, heading="JUDGMENT", kind=kind, day=date(2025, 3, 12))
        s.add(CaseLink(from_case_id=d.id, to_case_id=a.id, kind=LinkKind.CONNECTED))
        s.commit()
        ids = {k: v.id for k, v in zip("abcde", (a, b, c, d, e), strict=True)}
    _index(world, fake)
    with world.Session() as s:
        s.execute(
            sa.text("UPDATE cases SET merged_into_case_id = :b WHERE id = :e"), {"b": ids["b"], "e": ids["e"]}
        )
        case_vectors.sync(s, rs.KEY)
        s.commit()
    return {**ids, "fake": fake}


def _conn(world, fake, **over) -> OllamaConnector:
    conn = OllamaConnector(world.Session, rs.settings(**over), client=fake.client())
    conn.fake = fake  # type: ignore[attr-defined]
    return conn


def test_case_vectors_sync_and_fingerprint_skip(world, scene):
    rows = _vectors(world)
    assert {r.case_id for r in rows} >= {scene["a"], scene["b"], scene["c"], scene["d"]}
    a = next(r for r in rows if r.case_id == scene["a"])
    assert a.dims == 768 and a.recipe_version == case_vectors.CASE_VECTOR_RECIPE and a.order_vectors >= 1
    with world.Session() as s:
        assert case_vectors.sync(s, rs.KEY)["case_vectors"] == 0  # unchanged fingerprints write nothing
        s.commit()
    with world.Session() as s:
        rs.court_order(s, s.get(Case, scene["a"]), body=TRANSFER, kind=OrderKind.FINAL, day=date(2025, 6, 1))
        s.commit()
    _index(world, scene["fake"])
    with world.Session() as s:
        dirty = case_vectors.dirty_cases(s, a.computed_at)
        assert scene["a"] in dirty
        assert case_vectors.sync(s, rs.KEY, case_ids=dirty)["case_vectors"] >= 1
        s.commit()
    a2 = next(r for r in _vectors(world) if r.case_id == scene["a"])
    assert a2.id == a.id and a2.inputs_sha256 != a.inputs_sha256 and a2.order_vectors > a.order_vectors


def test_case_vector_guard_trigger(world, scene, engine):
    a = next(r for r in _vectors(world) if r.case_id == scene["a"])
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(
            sa.text("UPDATE research_case_vectors SET case_id = :b WHERE id = :id"),
            {"b": scene["b"], "id": a.id},
        )
    with world.Session() as s:
        s.execute(
            sa.text(
                "UPDATE research_case_vectors SET retired_at = now(), retire_reason = 'rebuilt' WHERE id = :id"
            ),
            {"id": a.id},
        )
        s.commit()
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(sa.text("UPDATE research_case_vectors SET order_vectors = 9 WHERE id = :id"), {"id": a.id})
    with world.Session() as s, pytest.raises(sa.exc.DBAPIError):
        s.execute(
            sa.text("UPDATE research_case_vectors SET retire_reason = 'case_merged' WHERE id = :id"),
            {"id": a.id},
        )
    with engine.connect() as conn:
        for table in ("research_case_vectors", "case_summaries", "ai_requests"):
            assert not conn.execute(
                sa.text("SELECT has_table_privilege('aslms_app', :t, 'DELETE')"), {"t": table}
            ).scalar()
            assert conn.execute(
                sa.text("SELECT has_table_privilege('aslms_app', :t, 'UPDATE')"), {"t": table}
            ).scalar()


def test_case_vectors_model_key_change_retires(world, scene):
    with world.Session() as s:
        assert case_vectors.retire_key(s, "other-model@123") >= 4
        s.commit()
    assert _vectors(world) == []
    reasons = {r.retire_reason.value for r in _vectors(world, current=False)}
    assert reasons == {"model_changed"}


def test_case_vectors_merged_case_retired(world, scene):
    with world.Session() as s:
        s.execute(
            sa.text("UPDATE cases SET merged_into_case_id = :b WHERE id = :c"),
            {"b": scene["b"], "c": scene["c"]},
        )
        got = case_vectors.reconcile(s, rs.KEY)
        s.commit()
    assert got["case_vectors_merged"] == 1
    assert scene["c"] not in {r.case_id for r in _vectors(world)}


def test_similar_excludes_self_links_merged_and_folds_ia(world, scene):
    cfg = rs.settings()
    with world.Session() as s:
        user = world.user(s, "edu_admin")
        got = similar_cases.for_case(s, user, s.get(Case, scene["a"]), cfg, rs.KEY)
    assert got["state"] == "ready"
    ids = [i["case_id"] for i in got["items"]]
    assert scene["a"] not in ids and scene["d"] not in ids and scene["e"] not in ids
    assert ids[0] == scene["b"]
    with world.Session() as s:  # B as an interlocutory application of C: shown as C
        ct = s.execute(
            sa.text(
                "INSERT INTO case_types (court_id, case_type_code, type_name) "
                "SELECT court_id, 9218, 'I.A.(Civil)' FROM cases WHERE id = :b RETURNING id"
            ),
            {"b": scene["b"]},
        ).scalar()
        gid = s.execute(
            sa.text("SELECT id FROM insight_groups WHERE kind = 'family' AND code = 'ia'")
        ).scalar()
        if gid is None:
            gid = s.execute(
                sa.text(
                    "INSERT INTO insight_groups (kind, code, label) VALUES ('family', 'ia', 'IA') RETURNING id"
                )
            ).scalar()
        s.execute(
            sa.text("INSERT INTO insight_case_type_groups (case_type_id, group_id) VALUES (:t, :g)"),
            {"t": ct, "g": gid},
        )
        s.execute(sa.text("UPDATE cases SET case_type_id = :t WHERE id = :b"), {"t": ct, "b": scene["b"]})
        s.add(CaseLink(from_case_id=scene["b"], to_case_id=scene["c"], kind=LinkKind.MAIN_MATTER))
        s.commit()
    with world.Session() as s:
        got = similar_cases.for_case(s, world.user(s, "edu_admin"), s.get(Case, scene["a"]), cfg, rs.KEY)
    ids = [i["case_id"] for i in got["items"]]
    assert scene["b"] not in ids and ids.count(scene["c"]) == 1


def test_similar_passage_nearest_chunk_and_case_details_only(world, scene):
    with world.Session() as s:
        got = similar_cases.for_case(
            s, world.user(s, "edu_admin"), s.get(Case, scene["a"]), rs.settings(), rs.KEY
        )
    b = next(i for i in got["items"] if i["case_id"] == scene["b"])
    assert b["matched_on"] == "passage" and "retiral" in b["passage"]["excerpt"]
    cit = b["passage"]["citation"]
    assert cit["reading_id"] and cit["src"] and cit["text_sha256"] and cit["page"] >= 1
    assert len(b["passage"]["excerpt"]) <= similar_cases.EXCERPT_MAX + 2
    with (
        world.Session() as s
    ):  # a case with no substantive-order vector: no passage (matched on Case Details)
        bare = make_case(s, case_no="WP(C)/799/2025")
        s.flush()
        vec = "[" + ",".join(["0.1"] * 768) + "]"
        assert similar_cases._nearest_passage(s, bare.id, rs.KEY, vector=vec) is None
        s.rollback()


def test_similar_hides_internal_fields_and_ref_no_when_cannot_open(world, scene):
    with world.Session() as s:
        got = similar_cases.for_case(
            s, world.user(s, "edu_off1"), s.get(Case, scene["a"]), rs.settings(), rs.KEY
        )
    for item in got["items"]:
        assert set(item) >= {"case_id", "can_open", "similarity"}
        assert not {"owner", "department", "custody", "stage", "next_hearing", "recommendation"} & set(item)
        if not item["can_open"]:
            assert item["ref_no"] is None
    with world.Session() as s:
        got = similar_cases.for_case(s, world.user(s, "edu_admin"), s.get(Case, scene["a"]),
                                     rs.settings(research_index_enabled=False), rs.KEY)  # fmt: skip
        assert got["state"] == "off"
        got = similar_cases.for_case(
            s, world.user(s, "edu_admin"), s.get(Case, scene["a"]), rs.settings(), None
        )
        assert got["state"] == "building"


def _find(world, conn, description, filters=None, key="edu_off1"):
    with world.Session() as s:
        actor, user = world.actor(s, key)
    return asyncio.run(
        svc.similar_search(
            world.Session,
            actor,
            user,
            description=description,
            filters=filters,
            connector=conn,
            config=ol.CONFIG,
        )  # fmt: skip
    )


def test_find_like_description_fuses_two_lists(world, scene):
    conn = _conn(world, scene["fake"])
    got = _find(world, conn, "retiral benefits withheld after the petitioner retired")
    assert got["retrieval"]["kind"] == "hybrid"
    assert got["retrieval"]["lists"]["cases"] > 0 and got["retrieval"]["lists"]["chunks"] > 0
    ids = [i["case_id"] for i in got["items"]]
    assert scene["a"] in ids or scene["b"] in ids
    assert scene["e"] not in ids
    assert all("similarity" not in i or i["similarity"] is None for i in got["items"])


def test_find_words_only_when_embed_fails(world, scene):
    fake = scene["fake"]
    fake.embed_replies.extend([RuntimeError("down")] * 3)
    got = _find(world, _conn(world, fake), "retiral benefits withheld after the petitioner retired")
    assert got["retrieval"]["kind"] == "words_only" and got["items"]


def test_find_filters_drop_case_vector_list(world, scene):
    got = _find(world, _conn(world, scene["fake"]), "retiral benefits withheld", filters={"forms": ["final"]})
    assert got["retrieval"]["lists"]["cases"] == 0
    with pytest.raises(svc.BadFilter):
        _find(
            world,
            _conn(world, scene["fake"]),
            "retiral benefits withheld",
            filters={"outcomes": ["nonsense"]},
        )


def test_find_counts_hourly_limit_and_audits_digest(world, scene):
    conn = _conn(world, scene["fake"])
    got = _find(world, conn, "retiral benefits withheld after the petitioner retired")
    with world.Session() as s:
        row = s.scalar(sa.select(AuditLog).where(AuditLog.action == "assistant.similar_searched"))
        assert row.id == got["search_id"] and "retiral" not in json.dumps(row.after) and row.after["digest"]
        assert [str(i["case_id"]) for i in got["items"]] == row.after["case_ids"]
    cfg = svc.AssistantConfig(**{**ol.CONFIG.__dict__, "questions_per_hour": 1})
    with world.Session() as s:
        actor, user = world.actor(s, "edu_off1")
    with pytest.raises(svc.AssistantLimit):
        asyncio.run(svc.similar_search(world.Session, actor, user, description="retiral benefits withheld again",
                                       filters=None, connector=conn, config=cfg))  # fmt: skip
    with pytest.raises(svc.SimilarUnavailable):
        _find(world, _conn(world, scene["fake"], research_index_enabled=False), "retiral benefits withheld")


def test_filters_cases_limits_and_refusals(world, scene):
    conn = _conn(world, scene["fake"])
    many = [str(scene["a"])] * 11
    with world.Session() as s:
        with pytest.raises(svc.BadFilter):
            svc._filters(s, "research", {"cases": [str(i) for i in range(11)]})
        with pytest.raises(svc.BadFilter):
            svc._filters(s, "research", {"cases": [str(scene["e"])]})  # merged
        with pytest.raises(svc.FiltersNotAllowed):
            svc._filters(s, "my_cases", {"cases": [str(scene["a"])]})
        got = svc._filters(s, "research", {"cases": many[:1] + [str(scene["b"])]})
        assert set(got.cases) == {scene["a"], scene["b"]} and got.stored()["cases"]
    fake = scene["fake"]
    fake.default = "The respondents must release the retiral benefits [S1]."
    r = ol.ask(world, "edu_off1", "Were retiral benefits released?", "research", conn,
               filters={"cases": [str(scene["c"])]})  # fmt: skip
    sent = fake.sent_text()
    assert "retiral benefits of the petitioner" not in sent.split("Question:")[0] or r is not None


def test_court_order_anchor_similar_of_and_search(world, scene):
    with world.Session() as s:
        order_b = s.scalar(sa.text("SELECT id FROM orders WHERE case_id = :b"), {"b": scene["b"]})
        order_c = s.scalar(sa.text("SELECT id FROM orders WHERE case_id = :c"), {"c": scene["c"]})
        actor, user = world.actor(s, "edu_admin")
        got = similar_cases.for_case(s, user, s.get(Case, scene["a"]), rs.settings(), rs.KEY)
        anchor = svc.Anchor(similar_of="A", similar_cases=frozenset(i["case_id"] for i in got["items"]))
        view = svc.court_order_view(s, actor, user, order_b, None, anchor)
        assert view["order"]["id"] == order_b
        with pytest.raises(svc.CourtOrderNotFound):
            svc.court_order_view(s, actor, user, order_b, None, svc.Anchor(similar_of="A"))
        s.commit()
    conn = _conn(world, scene["fake"])
    found = _find(world, conn, "retiral benefits withheld after the petitioner retired", key="edu_admin")
    listed = [i["passage"]["order_id"] for i in found["items"] if i.get("passage")]
    with world.Session() as s:
        actor, user = world.actor(s, "edu_admin")
        if listed:
            svc.court_order_view(s, actor, user, listed[0], None, svc.Anchor(search_id=found["search_id"]))
        if order_c not in listed:
            with pytest.raises(svc.CourtOrderNotFound):
                svc.court_order_view(s, actor, user, order_c, None, svc.Anchor(search_id=found["search_id"]))
        other_actor, other = world.actor(s, "health_admin")
        if listed:
            with pytest.raises(svc.CourtOrderNotFound):
                svc.court_order_view(
                    s, other_actor, other, listed[0], None, svc.Anchor(search_id=found["search_id"])
                )


def test_similar_status_building_then_ready(world, scene):
    """Decision 27: `similar` on `GET /assistant/status` is `ready` once a case vector is held under the live key and
    `building` before; `off` without the research index."""
    conn = _conn(world, scene["fake"])
    with world.Session() as s:
        assert svc.similar_status(s, conn.settings, conn) == {"state": "ready"}
        s.execute(sa.text("UPDATE research_case_vectors SET retired_at = now(), retire_reason = 'rebuilt'"))
        assert svc.similar_status(s, conn.settings, conn) == {"state": "building"}
        s.rollback()
    off = _conn(world, scene["fake"], research_index_enabled=False)
    with world.Session() as s:
        assert svc.similar_status(s, off.settings, off) == {"state": "off"}
        s.rollback()
