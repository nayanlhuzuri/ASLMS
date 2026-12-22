"""The precedent note runner (design `precedent-notes`, decisions 14 to 17 and 26): an asyncio task in the api process
that writes queued note versions one at a time, people's questions first.

- **Claim:** the oldest `queued` version (`FOR UPDATE SKIP LOCKED`), set `searching` with its start and heartbeat.
- **Search:** the issue's vector through the connector (words only on failure), then `research_search.ranked_orders`
  in one read-only transaction with `ASSISTANT_PREVIEW_SQL_MS` per statement; `failed` (`search`) when it fails.
- **Write:** per chosen order, the text check (`stale` when the stored text is no longer the reading's), the sources
  of `precedent_sources.order_sources`, a background slot (`admission_background`, granted only when no question
  waits; 1 s steps, the wait not counted), one `CitedWriter.write` call within `PRECEDENT_CALL_SECONDS`, one retry on
  a reply that is not the JSON asked for, the checks of `precedent_notes.check_entry`, the entry inserted in its own
  short transaction with the heartbeat. A failed call makes that entry `failed` and the runner goes on.
- **End:** `written` (an entry written), `no_match`, or `failed` with its family; `cut_short` with the reason when the
  working time (`time_limit`), the wall-clock ceiling of 3 x the setting (`wall_limit`), the model going away
  (`model_unavailable`) or a stop (`interrupted`) ended it early; `precedent_note.written` audited with the officer as
  actor and `via: "precedent_runner"`, counts only.
- **Sweep:** at start and every 60 s, a version `searching` or `writing` whose heartbeat is older than
  `PRECEDENT_CALL_SECONDS` + 60 s is ended (`written` + `cut_short` `interrupted` when it holds a written entry, else
  `failed` `interrupted`). It never resumes on its own.

No transaction stays open across a model call; database work runs in threads (`asyncio.to_thread`). No row in
the court fetch queue, no court gate (design `summaries-no-court-wait`, decision 6), no NAPIX call, no Celery task. Log lines carry ids, states, counts and milliseconds, never the issue or a text."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from aslms.domain.documents import DocumentText, OrderKind, OrderOutcome
from aslms.domain.org import User
from aslms.domain.precedent import (
    PrecedentEntryState,
    PrecedentNote,
    PrecedentNoteEntry,
    PrecedentNoteVersion,
    PrecedentVersionState,
)
from aslms.integration.sourcetrace.connector import (
    SourceTraceError,
    SourceTraceProtocolError,
    SourceTraceUnavailable,
    WriteRequest,
    WriteSource,
)
from aslms.services import answer_check_rules as K
from aslms.services import model_gate
from aslms.services import precedent_notes as pn
from aslms.services import precedent_sources as ps
from aslms.services import research_search as rsearch
from aslms.services.audit import write_audit

log = logging.getLogger(__name__)

VIA = "precedent_runner"
SWEEP_SECONDS = 60
IDLE_SECONDS = 2.0
SLOT_STEP_SECONDS = 1.0
MODEL_WAIT_SECONDS = 120  # decision 17: the chat model not ready within 120 s
WALL_FACTOR = 3  # decision 7
SEARCH_SECONDS = 60
STALE_GRACE_SECONDS = 60


@dataclass
class VersionTask:
    version_id: uuid.UUID
    note_id: uuid.UUID
    user_id: uuid.UUID
    issue: str
    filters: rsearch.Filters
    cases: int
    version: int


@dataclass
class Progress:
    started: float
    work_ms: int = 0
    planned: int = 0
    done: int = 0
    states: dict[str, int] = field(default_factory=lambda: {s.value: 0 for s in PrecedentEntryState})
    checks: list[dict[str, Any] | None] = field(default_factory=list)
    stop_reason: str | None = None


# ------------------------------------------------------------------------------------------------ database steps


def claim_next(Session: sessionmaker) -> VersionTask | None:
    """The oldest queued version, set `searching` (FOR UPDATE SKIP LOCKED), or None."""
    with Session() as s, s.begin():
        v = s.scalar(
            select(PrecedentNoteVersion)
            .where(PrecedentNoteVersion.state == PrecedentVersionState.QUEUED)
            .order_by(PrecedentNoteVersion.queued_at, PrecedentNoteVersion.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if v is None:
            return None
        note = s.get(PrecedentNote, v.note_id)
        now = s.scalar(select(text("now()")))
        v.state = PrecedentVersionState.SEARCHING
        v.started_at = now
        v.heartbeat_at = now
        v.prompt_version = pn.PRECEDENT_PROMPT_VERSION
        v.checks_version = K.CHECKS_VERSION
        return VersionTask(
            version_id=v.id,
            note_id=note.id,
            user_id=note.user_id,
            issue=note.issue,
            filters=pn.filters_of(note),
            cases=int(v.cases),
            version=int(v.version),
        )


STALE_SQL = """
    SELECT v.id FROM precedent_note_versions v
    WHERE v.state IN ('searching', 'writing')
      AND coalesce(v.heartbeat_at, v.started_at, v.queued_at) < now() - make_interval(secs => :secs)
    ORDER BY v.queued_at
"""


def sweep_stale(Session: sessionmaker, settings: Any) -> int:
    """Decision 14: versions left `searching` or `writing` by a restart are ended. The number ended."""
    secs = int(getattr(settings, "precedent_call_seconds", 60)) + STALE_GRACE_SECONDS
    with Session() as s:
        ids = [r[0] for r in s.execute(text(STALE_SQL), {"secs": secs}).all()]
    ended = 0
    for vid in ids:
        if finish(Session, vid, reason="interrupted", heartbeat_before=secs):
            ended += 1
    if ended:
        log.info("precedent runner: %d interrupted note versions ended", ended)
    return ended


def heartbeat(Session: sessionmaker, version_id: uuid.UUID, **values: Any) -> None:
    with Session() as s, s.begin():
        s.execute(
            update(PrecedentNoteVersion)
            .where(
                PrecedentNoteVersion.id == version_id,
                PrecedentNoteVersion.state.in_(
                    (PrecedentVersionState.SEARCHING, PrecedentVersionState.WRITING)
                ),
            )
            .values(heartbeat_at=text("now()"), **values)
        )


def _entry_counts(
    s: Session, version_id: uuid.UUID
) -> tuple[dict[str, int], list[dict[str, Any] | None], int]:
    rows = s.execute(
        select(PrecedentNoteEntry.state, PrecedentNoteEntry.checks).where(
            PrecedentNoteEntry.version_id == version_id
        )
    ).all()
    states = {x.value: 0 for x in PrecedentEntryState}
    for st, _c in rows:
        states[getattr(st, "value", st)] += 1
    return states, [c for _s, c in rows], len(rows)


def finish(
    Session: sessionmaker,
    version_id: uuid.UUID,
    *,
    reason: str | None = None,
    family: str | None = None,
    work_ms: int | None = None,
    heartbeat_before: int | None = None,
) -> str | None:
    """Ends a version (decision 17) from its stored entries and writes `precedent_note.written`. `reason` a stop reason
    (`cut_short`); `family` a failure family before any entry. Returns the end state, or None when the version had
    already ended (or, with `heartbeat_before`, has a fresh heartbeat again)."""
    with Session() as s, s.begin():
        v = s.scalar(
            select(PrecedentNoteVersion).where(PrecedentNoteVersion.id == version_id).with_for_update()
        )
        if v is None or v.state not in (PrecedentVersionState.SEARCHING, PrecedentVersionState.WRITING):
            return None
        if heartbeat_before is not None:
            fresh = s.scalar(
                text(
                    "SELECT coalesce(heartbeat_at, started_at, queued_at) >= now() - make_interval(secs => :secs) "
                    "FROM precedent_note_versions WHERE id = :id"
                ),
                {"id": version_id, "secs": heartbeat_before},
            )
            if fresh:
                return None
        states, checks, n = _entry_counts(s, version_id)
        now = s.scalar(select(text("now()")))
        if family is not None and n:
            # an unexpected error after some entries: what was written is kept, the version stopped early
            reason, family = "interrupted", None
        if states["written"]:
            state = PrecedentVersionState.WRITTEN
        elif family is not None:
            state = PrecedentVersionState.FAILED
        elif reason in ("interrupted", "model_unavailable") and n == 0:
            state = PrecedentVersionState.FAILED
            family = reason
        else:
            state = PrecedentVersionState.NO_MATCH
        cut = state != PrecedentVersionState.FAILED and reason is not None
        v.state = state
        v.finished_at = now
        v.orders_done = n
        v.cut_short = cut
        v.stop_reason = reason if cut else None
        v.error_family = family if state == PrecedentVersionState.FAILED else None
        v.checks = pn.sum_checks(checks)
        if work_ms is not None:
            v.work_ms = int(work_ms)
        if v.started_at is not None:
            v.duration_ms = int((now - v.started_at).total_seconds() * 1000)
        note = s.get(PrecedentNote, v.note_id)
        note.last_activity_at = now
        user = s.get(User, note.user_id)
        from aslms.services.access import actor_for

        retrieval = dict(v.retrieval or {})
        write_audit(
            s,
            actor_for(user),
            pn.WRITTEN,
            pn.ENTITY,
            note.id,
            after={
                "version": v.version,
                "state": state.value,
                "cut_short": cut,
                "stop_reason": v.stop_reason,
                "error_family": v.error_family,
                "orders_planned": v.orders_planned,
                "entries": {
                    k: states.get(k, 0) for k in ("written", "withheld", "not_relevant", "failed", "stale")
                },
                "checks": {
                    "sentences": v.checks["sentences"],
                    "kept": v.checks["kept"],
                    "removed": v.checks["removed"],
                    "over_limit": v.checks["over_limit"],
                    # design summaries-long-cases, decision 7
                    "marks_removed": v.checks.get("marks_removed", 0),
                    "supplemented": v.checks.get("supplemented", 0),
                    "sources_added": v.checks.get("sources_added", 0),
                },
                "retrieval": {
                    k: retrieval.get(k)
                    for k in ("kind", "words", "meaning", "fused", "stale_dropped")
                    if k in retrieval
                },
                "model": v.model,
                "prompt_version": v.prompt_version,
                "checks_version": v.checks_version,
                "duration_ms": v.duration_ms,
                "via": VIA,
            },
        )
        log.info(
            "precedent note version %s: %s, cut_short %s %s, entries %s",
            version_id,
            state.value,
            cut,
            v.stop_reason or v.error_family or "",
            {k: c for k, c in states.items() if c},
        )
        return state.value


# ------------------------------------------------------------------------------------------------ search


def search(
    Session: sessionmaker, task: VersionTask, query: rsearch.QueryVector, settings: Any, *, dims: int = 768
) -> rsearch.OrderRanking:
    """`ranked_orders` in one read-only transaction (decision 6)."""
    from aslms.services.assistant_preview import Budget

    cfg = pn.PrecedentConfig.from_settings(settings)
    with Session() as s, s.begin():
        s.execute(text("SET TRANSACTION READ ONLY"))
        budget = Budget(SEARCH_SECONDS, cfg.sql_ms)
        return rsearch.ranked_orders(
            s,
            budget,
            task.issue,
            query=query,
            filters=task.filters,
            limit_cases=task.cases,
            candidates=cfg.candidates,
            exact_max=cfg.exact_max,
            ef_search=cfg.ef_search,
            dims=dims,
        )


def start_writing(
    Session: sessionmaker, task: VersionTask, ranking: rsearch.OrderRanking, model: dict
) -> None:
    with Session() as s, s.begin():
        s.execute(
            update(PrecedentNoteVersion)
            .where(PrecedentNoteVersion.id == task.version_id)
            .values(
                state=PrecedentVersionState.WRITING,
                heartbeat_at=text("now()"),
                orders_planned=len(ranking.chosen),
                retrieval=ranking.retrieval(),
                candidates=ranking.candidates,
                embed_model_key=ranking.model_key,
                model=model.get("model"),
                model_digest=model.get("digest"),
            )
        )


@dataclass
class OrderInput:
    row: Any
    full_text: str | None
    stale: bool
    against_state: bool
    sources: list[ps.GivenSource]


def order_input(Session: sessionmaker, r: rsearch.RankedOrder, settings: Any) -> OrderInput:
    """The current reading, the text check, the rule's Against the State and the sources (read-only)."""
    from aslms.services.assistant_preview import Budget
    from aslms.services.order_sections import text_matches

    cfg = pn.PrecedentConfig.from_settings(settings)
    with Session() as s, s.begin():
        s.execute(text("SET TRANSACTION READ ONLY"))
        row = ps.reading_row(s, r.holder.reading_id)
        full = s.scalar(
            select(DocumentText.full_text).where(DocumentText.document_id == r.holder.document_id)
        )
        stale = (
            row is None
            or row.replaced_at is not None
            or row.merged_into_case_id is not None
            or not text_matches(row, full)
        )
        if stale:
            return OrderInput(row, full, True, False, [])
        against = rsearch.against_state_ok(s, Budget(SEARCH_SECONDS, cfg.sql_ms), r.holder)
        sources = ps.order_sources(
            s,
            r.holder.reading_id,
            r.chunk_ids,
            budget_chars=cfg.order_chars,
            passage_chars=cfg.source_chars,
            row=row,
        )
        return OrderInput(row, full, False, against, sources)


def _quotes(
    inp: OrderInput, spans: dict[str, list[tuple[int, int]]]
) -> dict[str, list[dict[str, Any]]] | None:
    """Each matched quote as `{txt, src, page, exact}`: `txt` in the reading's `body_text`, `src` found in the stored
    text inside the source's own span (decision 20)."""
    from aslms.services.assistant import _locate_quote

    by = {s.label: s for s in inp.sources}
    out: dict[str, list[dict[str, Any]]] = {}
    for label, items in spans.items():
        src = by.get(label)
        if src is None:
            continue
        for a, b in items:
            quote = src.text[a:b]
            span = list(src.src) if src.src else None
            found = (
                _locate_quote(inp.full_text or "", quote, span, src.page)
                if span
                else {"src": None, "page": src.page, "exact": False}
            )
            out.setdefault(label, []).append({"txt": [src.txt[0] + a, src.txt[0] + b], **found})
    return out or None


def insert_entry(
    Session: sessionmaker,
    task: VersionTask,
    seq: int,
    r: rsearch.RankedOrder,
    inp: OrderInput,
    *,
    state: str,
    checked: pn.CheckedEntry | None = None,
    response: dict | None = None,
    engine: dict | None = None,
    family: str | None = None,
    duration_ms: int | None = None,
) -> None:
    """One entry in its own short transaction, with the heartbeat and `orders_done` (decision 14)."""
    row = inp.row
    h = r.holder
    with Session() as s, s.begin():
        s.add(
            PrecedentNoteEntry(
                version_id=task.version_id,
                seq=seq,
                state=PrecedentEntryState(state),
                order_id=h.order_id,
                case_id=h.case_id,
                reading_id=h.reading_id,
                document_id=h.document_id,
                pdf_sha256=row.pdf_sha256,
                text_sha256=row.text_sha256,
                parser_version=int(row.parser_version),
                chunker_version=r.chunker_version,
                chunk_ids=list(r.chunk_ids),
                order_date=row.order_date,
                form=OrderKind(row.form or h.form),
                outcome=OrderOutcome(row.outcome) if row.outcome else None,
                against_state=inp.against_state,
                score=float(r.score),
                match=r.match,
                same_order_cases=list(r.same_cases),
                same_words_in=int(h.same_words_in or 0),
                sources=[x.stored() for x in inp.sources],
                holding=checked.holding if checked and state == "written" else None,
                reasoning=checked.reasoning if checked and state == "written" else None,
                directions=checked.directions if checked and state == "written" else None,
                fields_withheld=list(checked.fields_withheld) if checked else [],
                quotes=_quotes(inp, checked.quotes) if checked and state == "written" else None,
                checks=checked.checks if checked else None,
                response=response,
                engine=engine,
                error_family=family if state == "failed" else None,
                duration_ms=duration_ms,
            )
        )
        s.execute(
            update(PrecedentNoteVersion)
            .where(PrecedentNoteVersion.id == task.version_id)
            .values(heartbeat_at=text("now()"), orders_done=seq)
        )


# ------------------------------------------------------------------------------------------------ the runner


class ModelGone(Exception):
    """The chat model was not ready within 120 s (decision 17)."""


class Runner:
    """One runner per api process (decision 14). `connector` the Ollama connector (`admission_background`,
    `query_vector`, `write`, `readiness`); `redis` for the person-writing key; `clock` and `sleep` for tests."""

    def __init__(
        self,
        Session: sessionmaker,
        connector: Any,
        settings: Any,
        *,
        redis: Any = None,
        clock: Any = time.monotonic,
        sleep: Any = asyncio.sleep,
    ):
        self.Session = Session
        self.connector = connector
        self.settings = settings
        self.redis = redis if redis is not None else getattr(connector, "redis", None)
        self.clock = clock
        self.sleep = sleep
        self.stopping = False
        self.current: uuid.UUID | None = None

    @property
    def cfg(self) -> pn.PrecedentConfig:
        return pn.PrecedentConfig.from_settings(self.settings)

    async def run_forever(self) -> None:
        last_sweep = -1e9
        try:
            while not self.stopping:
                if self.clock() - last_sweep >= SWEEP_SECONDS:
                    try:
                        await asyncio.to_thread(sweep_stale, self.Session, self.settings)
                    except Exception as exc:  # noqa: BLE001 - logged by class, tried again a minute later
                        log.warning("precedent runner sweep failed: %s", type(exc).__name__)
                    last_sweep = self.clock()
                try:
                    ran = await self.run_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - one version's error never stops the runner
                    log.warning("precedent runner: %s", type(exc).__name__)
                    ran = False
                if not ran:
                    await self.sleep(IDLE_SECONDS)
        finally:
            model_gate.clear_person_writing(self.redis)

    async def run_once(self) -> bool:
        """Claims and writes one version. False when none waits."""
        task = await asyncio.to_thread(claim_next, self.Session)
        if task is None:
            return False
        self.current = task.version_id
        try:
            await self.write_version(task)
        except asyncio.CancelledError:
            # a stop (deploy): the version ends now, as the sweep would end it
            with contextlib.suppress(Exception):
                await asyncio.shield(
                    asyncio.to_thread(finish, self.Session, task.version_id, reason="interrupted")
                )
            raise
        except Exception as exc:  # noqa: BLE001 - recorded on the version, never lost
            log.warning("precedent note version %s failed: %s", task.version_id, type(exc).__name__)
            await asyncio.to_thread(finish, self.Session, task.version_id, family="internal")
        finally:
            self.current = None
            model_gate.clear_person_writing(self.redis)
        return True

    def _dims(self) -> int:
        profile = rsearch.rc.profile_for(getattr(self.connector, "embed_model", None) or "")
        return int(profile.dims) if profile else 768

    def _model_facts(self) -> dict[str, Any]:
        model = getattr(self.connector, "model", None)
        digest = None
        with contextlib.suppress(Exception):
            digest = self.connector.model_state().digest
        return {"model": model, "digest": digest}

    async def write_version(self, task: VersionTask) -> str | None:
        cfg = self.cfg
        p = Progress(started=self.clock())
        t0 = self.clock()
        query_vector = getattr(self.connector, "query_vector", None)
        query = (
            await query_vector(task.issue)
            if query_vector is not None
            else rsearch.QueryVector(None, "index_off")
        )
        try:
            ranking = await asyncio.to_thread(
                search, self.Session, task, query, self.settings, dims=self._dims()
            )
        except Exception as exc:  # noqa: BLE001 - a failed or slow search ends the version `search`
            log.info("precedent note version %s: search failed (%s)", task.version_id, type(exc).__name__)
            return await asyncio.to_thread(finish, self.Session, task.version_id, family="search")
        p.work_ms += int((self.clock() - t0) * 1000)
        p.planned = len(ranking.chosen)
        await asyncio.to_thread(start_writing, self.Session, task, ranking, self._model_facts())
        for seq, r in enumerate(ranking.chosen, start=1):
            reason = self._stop_reason(p, cfg)
            if reason:
                p.stop_reason = reason
                break
            try:
                await self.write_entry(task, seq, r, p)
            except ModelGone:
                p.stop_reason = "model_unavailable"
                break
        return await asyncio.to_thread(
            finish, self.Session, task.version_id, reason=p.stop_reason, work_ms=p.work_ms
        )

    def _stop_reason(self, p: Progress, cfg: pn.PrecedentConfig) -> str | None:
        if p.work_ms >= cfg.note_seconds * 1000:
            return "time_limit"
        if self.clock() - p.started >= WALL_FACTOR * cfg.note_seconds:
            return "wall_limit"
        return None

    async def _slot(self, task: VersionTask, p: Progress) -> Any:
        """A background slot (decision 15), asking again every second; the wait is not counted as working time.
        `ModelGone` after 120 s without a ready model."""
        from aslms.services.assistant_ollama import ModelLoading, ModelUnavailable

        not_ready_since: float | None = None
        last_beat = self.clock()
        while True:
            try:
                slot = await asyncio.to_thread(self.connector.admission_background)
                not_ready_since = None
            except (ModelLoading, ModelUnavailable):
                slot = None
                not_ready_since = not_ready_since if not_ready_since is not None else self.clock()
                if self.clock() - not_ready_since >= MODEL_WAIT_SECONDS:
                    raise ModelGone() from None
            if slot is not None:
                return slot
            if self.clock() - p.started >= WALL_FACTOR * self.cfg.note_seconds:
                return None
            if self.clock() - last_beat >= 15:
                await asyncio.to_thread(heartbeat, self.Session, task.version_id)
                model_gate.set_person_writing(self.redis)
                last_beat = self.clock()
            await self.sleep(SLOT_STEP_SECONDS)

    async def write_entry(self, task: VersionTask, seq: int, r: rsearch.RankedOrder, p: Progress) -> None:
        cfg = self.cfg
        t0 = self.clock()
        inp = await asyncio.to_thread(order_input, self.Session, r, self.settings)
        p.work_ms += int((self.clock() - t0) * 1000)
        if inp.stale or not inp.sources:
            await asyncio.to_thread(insert_entry, self.Session, task, seq, r, inp, state="stale")
            log.info("precedent entry %s/%d order %s: stale", task.version_id, seq, r.holder.order_id)
            return
        model_gate.set_person_writing(self.redis)
        request = WriteRequest(
            request_id=uuid.uuid4(),
            kind=pn.TASK_KIND,
            sources=tuple(WriteSource(x.label, "court_order", x.header, x.text) for x in inp.sources),
            instructions=pn.PRECEDENT_SYSTEM_PROMPT,
            task=pn.PRECEDENT_TASK,
            schema=pn.PRECEDENT_SCHEMA,
            limits={"num_predict": cfg.entry_tokens, "timeout": cfg.call_seconds, "json_in_text": True},
            preface=pn.preface(task.issue),
        )
        writing = None
        family: str | None = None
        retried = False
        raw: dict | None = None
        call_ms = 0
        attempts = 0
        while True:
            slot = await self._slot(task, p)
            if slot is None:  # the wall-clock ceiling passed while waiting
                p.stop_reason = "wall_limit"
                return
            started = self.clock()
            try:
                writing = await asyncio.wait_for(
                    self.connector.write(request, timeout=cfg.call_seconds), timeout=cfg.call_seconds
                )
                family = None
            except TimeoutError:
                family = "timeout"
            except SourceTraceProtocolError as exc:
                family = str(exc.details.get("family") or "invalid_reply")
                raw = exc.response if isinstance(exc.response, dict) else raw
            except SourceTraceUnavailable:
                family = "unavailable"
            except SourceTraceError:
                family = "invalid_reply"
            except Exception as exc:
                from aslms.services.assistant_ollama import ModelLoading, ModelUnavailable

                if not isinstance(exc, ModelLoading | ModelUnavailable):
                    raise
                family = "model_unready"
            finally:
                slot.release()
                spent = int((self.clock() - started) * 1000)
                call_ms += spent
                p.work_ms += spent
            attempts += 1
            if family == "model_unready" and attempts < 3:
                continue  # the model went away between the slot and the call: wait for it again (120 s)
            if family == "invalid_reply" and not retried:
                retried = True
                continue
            break
        if family == "invalid_reply":
            family = "format"
        if family == "model_unready":
            family = "unavailable"
        engine = {**(writing.info if writing is not None else {}), "retried": retried, "call_ms": call_ms}
        if writing is None:
            await asyncio.to_thread(
                insert_entry,
                self.Session,
                task,
                seq,
                r,
                inp,
                state="failed",
                engine=engine,
                response=raw,
                family=family,
                duration_ms=call_ms,
            )
            log.info(
                "precedent entry %s/%d order %s: failed (%s), %d ms",
                task.version_id,
                seq,
                r.holder.order_id,
                family,
                call_ms,
            )
            return
        checked = pn.check_entry(writing.parts, inp.sources, inp.row.outcome)
        await asyncio.to_thread(
            insert_entry,
            self.Session,
            task,
            seq,
            r,
            inp,
            state=checked.state,
            checked=checked,
            response=writing.raw,
            engine=engine,
            duration_ms=call_ms,
        )
        log.info(
            "precedent entry %s/%d order %s: %s, %d ms, %s tokens",
            task.version_id,
            seq,
            r.holder.order_id,
            checked.state,
            call_ms,
            (writing.info or {}).get("eval_count"),
        )


# ------------------------------------------------------------------------------------------------ the lifespan


def runner_for(app: Any) -> Runner | None:
    """The runner when notes are on (decision 22) and the connector writes; None otherwise."""
    from aslms.services import assistant as assistant_svc

    settings = app.state.settings
    if not pn.enabled(settings) or getattr(app.state, "precedent_runner_off", False):
        return None
    connector = getattr(app.state, "assistant_connector", None) or assistant_svc.assistant_connector(
        settings, app.state.session_factory
    )
    if connector is None or not pn.is_writer(connector):
        return None
    return Runner(app.state.session_factory, connector, settings)


def start(app: Any) -> asyncio.Task | None:
    """Started in the api's lifespan; stopped at shutdown by `stop`."""
    runner = runner_for(app)
    if runner is None:
        return None
    app.state.precedent_runner = runner
    task = asyncio.create_task(runner.run_forever(), name="precedent-runner")
    log.info("precedent runner started")
    return task


async def stop(task: asyncio.Task | None, app: Any = None) -> None:
    if task is None:
        return
    runner = getattr(getattr(app, "state", None), "precedent_runner", None) if app is not None else None
    if runner is not None:
        runner.stopping = True
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task


__all__ = [
    "Runner",
    "claim_next",
    "finish",
    "start",
    "stop",
    "sweep_stale",
]
