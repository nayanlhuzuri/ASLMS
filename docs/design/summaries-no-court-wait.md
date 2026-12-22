# Design: AI summaries run beside the court work, and every summary sentence carries its sources

```
slug: summaries-no-court-wait
status: approved
author: architect
date: 2026-12-19
approved_by: owner on 2026-12-19 (rows 326 and 327 as one cycle)
```

## Context
This cycle covers two backlog rows. The owner folded row 327 into row 326 on 19 Dec 2026, so there is one design and
one cycle under this slug.

- **Row 326 `summaries-no-court-wait`.** The owner decided on 18 Dec 2026 (decisions log, "AI summaries no longer wait
  for the court work") that AI summaries run beside the court work and never wait for it. They are written locally
  and read by many officers. This replaces the owner's answer (a) to open question 1 of
  `docs/design/similar-and-summaries.md` (decision 20). The question came up the same day. The court gateway stopped
  answering from 12:51 to about 14:22 IST, so the urgent queue stayed long. The first summaries after
  `SUMMARIES_ENABLED` was switched on (14:23) then waited behind that queue. The owner asked the architect two
  questions: does the per-case wait for a case's own new orders stay, and do precedent notes (row 253) share the gate?
- **Row 327 `summaries-citations`.** The owner switched summaries on on 18 Dec 2026. Since then, all 8 summaries
  written (5 case, 3 order; model `qwen3.5:4b`, prompt version 1) were withheld, and none was shown. The model writes
  sound sentences but drops the `[Sn]` marks:
  - the case summaries cite only the history part;
  - the order summaries cite nothing (0 of 19 sentences).

  The sentence check removed every unmarked sentence as `uncited`. Seven of the 8 lost their first sentence
  (`withheld: first_sentence`); the eighth was withheld by `majority`. The likely cause: the JSON `format` schema asks
  for plain strings, so a mark that rule 8 asks for in the text is easy to drop. **The check is never relaxed**: an
  uncited sentence is still removed.

**The plan.** The plan (`docs/Legal_Case_Monitoring_Portal_Plan.docx`) has no rule about when the AI writer runs
or about the shape of the model's reply. Summaries are made locally, ahead of SourceTrace. That is the deviation
already recorded and approved in row 252, decision 1. **Nothing here departs from the plan.**

**The code today (checked on `main` at 5d2c423, 19 Dec 2026).**
1. **The court gate.** It is `backend/aslms/services/model_gate.py` lines 167 to 200:
   - `COURT_BUSY_SQL`: any `fetch_queue` row running or due in the `request` lane, or in the `daily` lane at priority
     `DAILY_PRIORITY_MAX` (50) or ahead;
   - `CASE_WAITING_SQL`: an order of the case that arrived in the last `SUMMARY_WAIT_HOURS` (24) and still has no
     document, a `pending` text, or a non-empty text with no current `order_sections` reading;
   - `court_idle(session, case_id, wait_hours)`, which ANDs the two.

   Two callers:
   - `ai_writer.pick` (`services/ai_writer.py` 362 to 383) returns None while `COURT_BUSY_SQL` is true. It then
     takes the first queue candidate whose case is not waiting, **for a person's request and a background subject
     alike**.
   - `ai_writer.write_now` (491 to 511, used by `aslms summaries write`) answers `court_busy`. The CLI exits 1 on
     it (`cli/summaries.py` 102).

   Nothing else calls `court_idle`.
2. **Precedent notes never used the court gate.** `services/precedent_runner.py` runs in the api process. It takes
   the Assistant slot through `OllamaConnector.admission_background()` and sets `aslms:research:person_writing`
   (`model_gate.set_person_writing`). Precedent-notes decision 15 says "The court work is untouched".
3. **The people-first rules.** They are `model_gate.assistant_idle`, `run_yielding` (0.5 s poll, `POLL_SECONDS`) and
   `person_writing`, with `SUMMARY_IDLE_SECONDS` (60). The Redis writer lock `aslms:ai:writer` keeps writing to one
   subject at a time. The out-of-date rule is the orders' fingerprint: `summary_queue.OUT_OF_DATE_SQL`,
   `summaries.compute_state`.
4. **The reply shape.** `services/summaries.py` 90 to 108:
   - `CASE_SCHEMA` and `ORDER_SCHEMA` make each part an array of `{"type": "string"}`;
   - rule 1 of `_RULES` and rule 8 of the instructions ask for "[Sn] markers" at each sentence's end;
   - `SUMMARY_PROMPT_VERSION = 1`.

   `assistant_ollama.parse_parts` (489 to 525) reads string items (a boolean part is read as `["true"]` or
   `["false"]` for precedent notes). `cited_writing.check_parts` then runs `check_citations` and
   `answer_checks.check`, which removes an unmarked sentence that has a date, number, name or quote, or more than
   `UNCITED_MAX_WORDS` words, as `uncited`.
5. **An order with no reading yet.** `summary_sources.case_sources` (339 to 375) leaves out an order that has no
   current reading as `no_text`. The portal shows that as "No text could be read from the order" (`messages.ts`
   5215).
6. **Withheld summaries.** `compute_state` shows `withheld` while the fingerprint is unchanged. The portal requests a
   summary only in the states `none`, `out_of_date` and `refreshing`. A prompt change does not make a summary out of
   date (row 252, decision 17). So the 8 withheld versions would stay withheld until someone runs `aslms summaries
   rewrite`.

**Not covered.**
- The Word guides and the Process Workflows section on summaries. They are row 324, which already covers summaries
  and folds in row 308. Row 324 describes the behaviour decided here.
- The precedent-note reply shape (decision 9).
- Any change to the checks themselves.
- Turning summaries off or on. That is the owner's switch.

## Decisions

### A. The court gate goes (row 326)

1. **The court-busy condition is removed from the writer, for people's requests and background writing alike.**
   - `COURT_BUSY_SQL`, `DAILY_PRIORITY_MAX` and `court_idle` are deleted from `model_gate.py`.
   - `ai_writer.pick` no longer reads `fetch_queue`.
   - `ai_writer.write_now` no longer answers `court_busy`.
   - A test checks that `model_gate.py`, `ai_writer.py` and `summary_queue.py` hold no `fetch_queue` text.
   - *Alternative:* keep the gate for background writing only (rejected: the owner's decision covers both, and the
     writer uses no court resource).
   - **Why this is safe.** The writer makes no NAPIX call and no `fetch_queue` row, and holds no scheduler or worker
     slot. Its only shared resources are:
     - the database: one read-only gathering and one short store per subject, through PgBouncer;
     - the host's GPU and CPU, through Ollama. The court workers do not use the GPU.

     Verification 5 measures the court work's throughput with the writer running.

2. **Kept unchanged.**
   - A person comes first: `assistant_idle` (no slot held, no question in `SUMMARY_IDLE_SECONDS`, no precedent note
     being written) before each subject, and `run_yielding` cancelling a writing within 0.5 s when a question or a
     precedent note starts.
   - One subject at a time: the `aslms:ai:writer` lock.
   - The queue's order (row 252, decision 19).
   - Out of date and rewritten when the case changes: the orders' fingerprint.
   - An order summary still answers `waiting` while its own order's present text has no reading. That text is the
     material of the summary, not court work.

3. **The per-case wait for the case's own new orders stays for background writing and goes for a person's request.**
   - **Background (claimed cases, claimed cases' judgments and final orders, rewrites).** The subject is passed over
     while `CASE_WAITING_SQL` is true, at most `SUMMARY_WAIT_HOURS` (24) from the order's arrival, as today. Without
     the wait:
     - the summary would be written the moment the order row arrives, before its PDF, text and reading;
     - it would go out of date minutes or hours later when the reading arrives (the fingerprint holds `none` for an
       unread order);
     - it would then be written again: two model calls for one change, and a "Where It Stands" from the previous
       order in between.
   - **A person's request (`ai_requests`) and `aslms summaries write`.** These are written at once from the orders
     already read. An order still waiting is listed as left out with the new reason `not_read_yet` (decision 4).
     When its reading arrives, the summary's fingerprint differs:
     - for a claimed case, the background refreshes it under the per-case wait, now met;
     - for an unclaimed case, it shows Out of Date and is refreshed when it is next opened (row 252, open question 3
       (a)).

     The person waits seconds, not up to 24 hours, which is what "never wait for the court work" means to them.
   - *Alternatives:*
     - keep the wait for requests too (rejected: the order's PDF download is court work, at priorities 60 and 80
       after the nightly refresh, so a person could wait hours);
     - drop it for background too (rejected: the double writing above).
   - **The code.** `model_gate` keeps the SQL as `CASE_WAITING_SQL` with one function,
     `case_waiting(session, case_id, *, wait_hours) -> bool`.
     - `pick` applies it only when `subj.request_id is None`.
     - `write_now` does not apply it.
     - `pick` counts each background subject it passes over in a new counter `case_waiting` on the writer's `job_runs`
       row. It is additive JSON, so no migration.
     - With every candidate waiting, the turn answers `nothing` and sleeps 30 s, as today.
   - **Changed by row 329 (20 Dec 2026, design `summaries-no-court-wait-followups`), decision 1:** the wait is applied in the queue's SQL (`case_held_sql`,
     steps 2 to 6, before `LIMIT`); `pick` no longer calls `case_waiting`, so held cases can never fill the 20-subject
     window.
   - **Changed by row 329 (20 Dec 2026, design `summaries-no-court-wait-followups`), decision 2:** `case_waiting` on the writer's `job_runs` row is now a
     gauge: the claimed cases held at the row's time (`summary_queue.held_count`), not the subjects passed over.

4. **A new left-out reason, `not_read_yet`.**
   - **When it applies.** `case_sources` gives it to an order that has no current reading and still meets the per-order
     test of `CASE_WAITING_SQL`: arrived in the last `SUMMARY_WAIT_HOURS`, and no document, a pending text, or a
     non-empty text not yet read. Otherwise the reason stays `no_text`.
   - **One definition.** The per-order predicate is one SQL fragment, `ORDER_WAITING_SQL`, in `model_gate`. It is used
     by `CASE_WAITING_SQL` and by the sources query (`summary_sources._ORDERS_SQL` gains a `waiting` column), so the
     two can never disagree.
   - `case_sources` takes `wait_hours`; its callers pass `cfg.summary_wait_hours`.
   - **The portal** gains one label, `not_read_yet`: "Its text has not been read yet" in `T.summaries.leftOut`. The
     field `left_out[].reason` is already a free string (`SummaryLeftOutOut.reason`), so there is no API change.
   - *Alternative:* reuse `no_text` (rejected: the portal would tell the officer that no text could be read from an
     order that is simply still arriving).
   - **Changed by row 329 (20 Dec 2026, design `summaries-no-court-wait-followups`), decision 3:** a stored `not_read_yet` is answered `no_text` on read once
     the order no longer meets `ORDER_WAITING_SQL` and still has no current reading; the stored version is not changed.

5. **`aslms summaries write`** is the operator's deliberate one-subject write and is treated as a request: no court
   gate and no per-case wait. It exits 1 on `locked`, `assistant_busy` or `failed`. The `court_busy` outcome and its
   help text go.

6. **Precedent notes do not share any court gate, and never did.** They stay as built:
   - the Assistant slot through `admission_background`;
   - the `person_writing` flag, which background summaries still pause and yield for;
   - no `fetch_queue` row, no NAPIX call.

   With `court_idle` deleted, nothing can add the court gate back by accident. A source-scan test pins that
   `precedent_runner.py` and `precedent_notes.py` hold no `fetch_queue` text.

### B. Every summary sentence carries its sources (row 327)

7. **Each sentence is an object with its text and a required, non-empty list of source labels. ASLMS builds the marks
   from that list.**
   - **The schemas become functions of the request's sources:** `sm.case_schema(labels)` and `sm.order_schema(labels)`.
     They replace the constants `CASE_SCHEMA` and `ORDER_SCHEMA`. Every part is an array of:

     ```json
     {"type": "object",
      "properties": {"text": {"type": "string"},
                     "sources": {"type": "array", "items": {"type": "string", "enum": ["S1", "S2", "..."]},
                                 "minItems": 1, "maxItems": 4}},
      "required": ["text", "sources"]}
     ```

     The enum holds the labels actually given (`S1..Sn`). Each part keeps today's `minItems` and `maxItems`. `gather`
     builds the schema after `number_sources`. Under Ollama's `format`, a sentence cannot then be written without at
     least one real label.
   - **`text` comes before `sources`**, so the model cites what it has just written.
   - **`maxItems` 4.** A summary sentence rests on one order, or at most a few.
   - *Alternatives:*
     - a stronger prompt alone (rejected: the 8 live replies show the prompt is not enough at 4B);
     - integer source numbers with `minimum` and `maximum` (rejected: the enum of the exact labels the model sees in
       the source headers is the narrowest grammar and the most widely supported);
     - ASLMS guessing the source of an unmarked sentence by matching text (rejected: that relaxes the check).

8. **`parse_parts` reads object items and places the marks; the check stays exactly as it is.**
   - **An item `{"text", "sources"}`.** Each label is normalised: `"S4"`, `"4"` and `4` all become `[S4]`. A value
     that is not a source label is dropped and counted as `labels_dropped` in `Writing.info`. The marks are then
     placed by a new pure helper, `answer_checks.place_markers(text, labels)`:
     - the item text is split with `split_sentences`;
     - every sentence that carries no `[Sn]` mark of its own gets the item's marks, just before its closing
       punctuation and closing quotes (at its end when it has none);
     - a sentence that already carries marks keeps its own.

     So an item of two sentences cites both, and nothing is widened for a sentence the model cited itself.
   - **A plain string item** is read as today: its text with any inline marks. This keeps precedent notes (decision 9)
     and the fallback for a model that ignores `format`.
   - **What comes out.** `Writing.parts` stays `dict[str, list[str]]` of marked sentences, the contract of row 252,
     decision 15. `check_parts`, `check_citations` (a label beyond `n` is still removed and counted as
     `invalid_markers`), `answer_checks.check`, the withheld rules and `pinpoint` are unchanged.
   - **The check is not relaxed.** A list left empty after normalising gives a sentence with no mark, which is removed
     as `uncited` as today. A label whose source does not hold the sentence's dates, numbers, case numbers, names,
     quotes or outcome is removed by the same rules as before.
   - **`response`** keeps the model's reply verbatim (object items), unseen, as today.
   - **The limit, stated as row 251 states it.** A label that the grammar forces on a sentence with nothing checkable
     in it can still be the wrong source; the rules cannot catch that. The label beside every summary and the sources
     stay.
   - **Changed by row 329 (20 Dec 2026, design `summaries-no-court-wait-followups`), decisions 4 and 5:** the mark grammar lives in `answer_check_rules`
     (`MARKER_GROUP`, `MARKER_LIKE`); `place_markers(text, labels, *, valid=None)` first rewrites readable groups as
     `[Sn]` marks and removes unreadable brackets (counted in `labels_dropped`), and a sentence has its own mark only
     when it holds an `[Sn]` whose label is among the request's sources.

9. **Precedent notes keep their own schema in this cycle.** Their schema and prompt live in
   `services/precedent_notes.py`, and they are not live (`PRECEDENT_NOTES_ENABLED` false). Row 317's live check
   measures their marks. If it finds the same dropping, adopting object items there is a small change of their schema,
   since `parse_parts` already reads object items. That would be a later row; nothing is added to the backlog here.

10. **Prompt version 2.**
    - `SUMMARY_PROMPT_VERSION = 2`.
    - **Rule 1 becomes:** "Put the sources of every sentence in its "sources" list, for example ["S2"]. Cite only the
      sources given in the last message. Do not write source numbers in the text."
    - **Rule 8 becomes:** "Reply with JSON holding these parts. Each part is a list of sentences; each sentence is an
      object with "text" (one sentence) and "sources" (the labels of the sources it rests on, at least one):",
      followed by the same part lines.
    - **The case instructions gain:** "The "about" sentences may cite S1, the Case Details, for the parties and what
      the case is about." S1 was always citable. The live case summaries lost their first sentence because the model
      did not see that the about part can rest on the Case Details.
    - The other rules, the headings, the word limits (250 and 150) and the model options are unchanged.
    - **Changed by row 329 (20 Dec 2026, design `summaries-no-court-wait-followups`), decision 9:** prompt version 3: a new rule 2 lists in "sources" every
      source a name, date, number or case number comes from; the old rule 2 (now 3) adds "Write every name exactly as
      the source spells it."; the S1 line asks for the order too when an about sentence names a school, an office, a
      post or a scheme.

11. **`SUMMARY_NUM_PREDICT` default 700 → 1,000.**
    - **Why.** An object item costs about 15 tokens of JSON, against about 4 for an inline mark. A case summary of 22
      items at the word limit is about 330 words of text plus about 400 tokens of structure, so about 760 tokens, more
      than 700. A reply cut at the limit is invalid JSON (`invalid_reply`). At temperature 0 it would fail the same way
      three times.
    - **Context is unaffected.** `num_ctx` is unchanged, so Ollama does not reload and the live Assistant is not
      evicted.
    - **The budget still holds.** `budget_chars` at `num_ctx` 16,384: (16,384 − 600 − 1,000 − about 1,100 prompt tokens)
      × 3 ≈ 41,000. That is still above `SUMMARY_SOURCE_CHARS` 36,000. A test pins it.
    - **Changed:** `core/config.py` (bounds unchanged, 100 to 4,000) and `.env.example`.
    - **The owner's step.** If the owner's `.env` sets `SUMMARY_NUM_PREDICT=700`, they change it to 1000 before the
      deploy (runbook). Agents never read or edit `.env`.
    - Verification 4 records the largest `eval_count` and any `done_reason` of `length`.
    - **Changed by row 330 (22 Dec 2026, design `summaries-long-cases`), decision 2:** the default is 1,500 (a reply of
      18 sentences at prompt version 4 took 954 tokens); the budget still holds 36,000 at `num_ctx` 16,384.

12. **A withheld version written under an older prompt version counts as out of date.**
    - **The rule.** It applies when the current version's `outcome = 'withheld'` and its `prompt_version` is below
      `SUMMARY_PROMPT_VERSION`. Its subject is then treated as if its fingerprint differed:
      - `compute_state` answers `refreshing` (claimed, or a request waiting) or `out_of_date`;
      - `summary_queue.OUT_OF_DATE_SQL` (case) and `ORDERS_SQL` (order) offer it;
      - `COUNTS_SQL` counts it as out of date.
    - **So the 8 withheld version-1 summaries are written again.** Those of claimed cases are rewritten in the
      background. An unclaimed one is rewritten when it is next opened, because the portal's request already follows
      `out_of_date`. No hand step is needed. A version-2 version that is withheld again is not re-queued (its prompt
      version is current), so nothing loops.
    - **A written version under an older prompt is not touched.** As row 252, decision 17 says, a model or prompt change
      alone does not make a written summary out of date; `aslms summaries rewrite` stays the way to rewrite those.
    - *Alternative:* run `aslms summaries rewrite --all --yes` once (rejected as the only means: the rewrite step comes
      last in the queue, behind every claimed case still without a summary, and the same gap would recur at the next
      prompt change).

### C. Records

13. **Records, and no migration.**
    - **The decisions log** gets an entry.
    - **`docs/design/similar-and-summaries.md`** gets dated "Changed by row 326 (19 Dec 2026)" lines, added and never
      rewritten:
      - under decision 20: the court condition is removed; the per-case wait is kept for background writing only;
      - under the answer to open question 1;
      - under decision 14: object items, prompt version 2;
      - under decision 17: a withheld version under an older prompt is out of date;
      - under decision 19: requests not held by the per-case wait;
      - under decision 28: `SUMMARY_NUM_PREDICT` 1,000;
      - under decision 33: `court_idle` gone, `case_waiting` and `place_markers` shared;
      - on the Jobs row and the test `test_court_idle_query_text`.
    - **`docs/operations.md`** gets a new section 33, "The summary writer (`ai-writer`)". Row 324 extends it with row
      308's switching-on and first-run text. It covers:
      - what the writer waits for (a person's question or precedent note; one subject at a time; a background subject
        whose case has a new order still being read, at most 24 hours) and what it does not wait for (the court
        queues);
      - the counters on its `job_runs` row, including `case_waiting`;
      - `SUMMARY_NUM_PREDICT` and the `.env` step;
      - the prompt-version rule for withheld summaries;
      - the `up` line with `--no-deps --force-recreate` and the court-data switch.
    - **`.env.example`** comments for `SUMMARY_IDLE_SECONDS`, `SUMMARY_WAIT_HOURS` (background writing only) and
      `SUMMARY_NUM_PREDICT=1000`.
    - **`docs/schema/schema.md`:** the clause on `case_summaries` (decision "Data").
    - **`CLAUDE.md`'s current-focus line** is the scribe's.
    - **No table, column, enum, endpoint, error code, function or Compose change.**

## Data
No table, column, type or reference code is added or changed, and there is **no migration**. `docs/schema/schema.md`,
the `case_summaries` paragraph, gains one clause after `sources (jsonb NOT NULL; …)`:

> `orders[].left_out` is NULL when the order was given, else one of `procedural_left_out`, `did_not_fit`, `no_text`,
> `text_changed` or `not_read_yet` (an order that arrived within `SUMMARY_WAIT_HOURS` and whose text or reading is
> still coming; row 326). From `prompt_version` 2 the model's `response` holds each sentence as `{text, sources}`, and
> the `[Sn]` marks in `text` and `sections` are placed by ASLMS from that list (row 326, decision 8).

`job_runs.counters` of job `ai_writer` gains the key `case_waiting` (integer). This is JSON, so no schema change.

## Services
- **`services/model_gate.py`**
  - Delete `COURT_BUSY_SQL`, `DAILY_PRIORITY_MAX` and `court_idle`. Remove them from `__all__` and the module
    docstring.
  - Add `ORDER_WAITING_SQL`, the per-order predicate over `o`, `d` and `t` with `:wait_hours`. `CASE_WAITING_SQL` is
    rebuilt from it with the same meaning.
  - Add `case_waiting(session, case_id, *, wait_hours: int) -> bool`.
  - `assistant_idle`, `run_yielding`, the registry and `person_writing` are unchanged.
- **`services/ai_writer.py`**
  - `pick(cfg, session_factory, deferred=None, counters=None)`:
    - no `fetch_queue` read;
    - per candidate: skip it if it is put aside;
    - if `subj.request_id is None` and `case_waiting(…)`, add 1 to `counters.case_waiting` and skip it;
    - else return it.
  - `Counters.case_waiting`.
  - `step` passes `counters`.
  - `write_now`: the lock, `assistant_idle(redis, 0)`, then `write_one`. No court or case wait.
  - The module docstring and `pick`'s docstring are updated: "only when the Case Assistant is idle; never waits for the
    court work".
- **`services/summary_sources.py`**
  - `_ORDERS_SQL` gains `({ORDER_WAITING_SQL}) AS waiting`. It needs `make_interval(hours => :wait_hours)` and the
    `document_text` of the order's own document. Add `LEFT JOIN document_text t2 ON t2.document_id = o.document_id`,
    or reuse the fragment's own aliases, as the developer finds cleanest.
  - `case_sources(session, case_id, budget, *, wait_hours, cap=…)`: an order with `kind == 'none'` is left out as
    `not_read_yet` when `row.waiting`, else `no_text`.
  - `order_sources` is unchanged.
- **`services/summaries.py`**
  - `SUMMARY_PROMPT_VERSION = 2`.
  - The rules and instructions of decision 10.
  - `case_schema(labels)` and `order_schema(labels)` (decision 7) replace `CASE_SCHEMA` and `ORDER_SCHEMA`.
  - `gather` builds the schema from `[m.label for m in srcs.metas]` and passes `wait_hours` to `case_sources`.
  - `compute_state` applies decision 12 (`_stale_withheld(row)`).
  - `__all__` is updated.
- **`services/summary_queue.py`**
  - `OUT_OF_DATE_SQL`: `(x.digest <> cs.orders_sha256 OR (cs.outcome = 'withheld' AND cs.prompt_version <
    :prompt_version))`.
  - `ORDERS_SQL`: the same OR on the order's fingerprint test.
  - `COUNTS_SQL`: the same in its `current` / `out_of_date` split.
  - `:prompt_version` is bound to `summaries.SUMMARY_PROMPT_VERSION`.
  - Docstring step 3 names it.
- **`services/assistant_ollama.py`**
  - `parse_parts` reads object items as decision 8 says. This means the schema's item type is `object` with `text`
    and `sources`, or the reply's item is a dict holding them.
  - String and boolean parts are unchanged.
  - Labels not matching `^S?\d+$` are dropped. `OllamaConnector.write` puts their count in `Writing.info` as
    `labels_dropped`.
  - `parse_parts` stays pure.
- **`services/answer_checks.py`**
  - `place_markers(text: str, labels: Sequence[str]) -> str`. It is pure, uses `split_sentences` and `K.MARKER`, and
    places the marks as decision 8 says.
- **`cli/summaries.py`**
  - Remove `court_busy` from the exit-1 set and the help text (line 6).
  - **`cli/ai_writer.py`**: the docstring (line 2).
- **`core/config.py`**: `summary_num_predict` default 1,000. **`.env.example`** as decision 13 says.
- **`frontend/src/lib/messages.ts`**: `T.summaries.leftOut.not_read_yet = "Its text has not been read yet"`.
- **Audit.**
  - `summary.written` is unchanged; its `after` already carries `prompt_version`.
  - No new audit action: a version-2 writing caused by decision 12 is audited as every writing is.
  - **Its trigger.**
    - When the queue offers a stale withheld subject whose fingerprint is unchanged, it gives the `Subject`
      `trigger="rewrite"`. That is the existing `summary_trigger` value for a writing caused by a prompt or model
      change, so no enum value is added.
    - A person's request for such a subject keeps `requested`, as `_trigger` already gives.
    - A subject whose fingerprint also differs keeps `new_order` / `source_changed`.

## API
**No endpoint, field, permission or error code is added or changed.**
- **`GET /cases/{ref}/summary`** and **`GET /cases/{ref}/orders/{order_id}/summary`**: case read guard, then
  `assistant.use`, unchanged.
  - `left_out[].reason` may now be `not_read_yet`.
  - `state` may be `out_of_date` / `refreshing` for a version-1 withheld summary (decision 12). Both are existing
    values.
- **`POST` on the same paths** (the request): `assistant.use` after the case read guard, unchanged. A request for a
  version-1 withheld summary is now accepted and queued, where before it answered the withheld version. Same shapes.
- **The API reference** (`backend/aslms/api/apidocs/`) needs no change unless an entry names the left-out reasons or
  the states' meaning. The developer checks and regenerates only if one does.

## Jobs
- **The `ai-writer` service's loop** (`aslms ai-writer run`). No schedule change, no new job.
  - It no longer sleeps while court work runs.
  - Per turn: summaries on, then `assistant_idle`, then the lock, then `pick` (requests first, with no per-case wait;
    background subjects passed over while their case's own new order is being read, at most `SUMMARY_WAIT_HOURS`),
    then write.
  - The `job_runs` row `ai_writer` every 15 minutes gains `case_waiting`.
- **No `fetch_queue` kind, lane or priority changes.**

## Tests
Unit (`tests/unit/test_similar_and_summaries.py` and new tests beside it):
- `test_model_gate_has_no_court_gate`: `COURT_BUSY_SQL`, `DAILY_PRIORITY_MAX` and `court_idle` are gone. The source of
  `model_gate.py`, `ai_writer.py` and `summary_queue.py` holds no `fetch_queue`.
- `test_precedent_notes_hold_no_court_gate`: the same scan on `precedent_runner.py` and `precedent_notes.py`.
- `test_case_waiting_query_text`. It replaces `test_court_idle_query_text`. `ORDER_WAITING_SQL` has `o.document_id IS
  NULL`, `text_status::text = 'pending'`, `order_sections` and `make_interval(hours => :wait_hours)`.
  `CASE_WAITING_SQL` embeds it.
- `test_prompt_version_2_and_rules`:
  - the version is 2;
  - rule 1 names the "sources" list and forbids numbers in the text;
  - the case instructions let the about part cite S1;
  - the old "ending with its [Sn] markers" wording is gone.
- `test_schema_items_are_objects_with_required_sources`, for `case_schema` and `order_schema`:
  - every part's items are objects requiring `text` and `sources`;
  - `sources.minItems == 1`, `maxItems == 4`;
  - the enum equals the labels given;
  - the parts' `minItems` and `maxItems` are as before.
- `test_parse_parts_object_items_place_markers`:
  - `{"text": "A happened on 2.3.2024. B followed.", "sources": ["S2", "S4"]}` gives both sentences `[S2][S4]` before
    their full stops;
  - `"4"` and `4` read as `S4`;
  - a sentence with its own `[S3]` keeps only `[S3]`;
  - a label `"Case Details"` is dropped and counted;
  - an empty list after dropping leaves no mark.
- `test_parse_parts_string_and_boolean_items_unchanged`: the precedent-note shape and the old fixtures.
- `test_place_markers_sentence_ends`: closing quotes, a "W.P.(C)" case number, an abbreviation and an initial are not
  split, and `split_sentences` assigns each placed mark to its sentence.
- `test_check_not_relaxed_for_object_items`, through `check_parts`:
  - an item whose sources normalise to nothing and that holds a date is removed as `uncited`;
  - an item citing a source that lacks its date is removed as `date`;
  - a first `about` item removed still withholds as `first_sentence`.
- `test_num_predict_default_and_budget`: the default is 1,000, and `budget_chars` at `num_ctx` 16,384 with the real
  prompt is 36,000.

Database (`tests/db/test_summaries.py`, `summary_support.py`):
- **The fixture replies** `CASE_REPLY` and `ORDER_REPLY` become object items. One string-item fixture stays, to prove
  the fallback.
- `test_summary_written_from_object_reply`:
  - the chat body's `format` equals `sm.case_schema(labels)`;
  - the version's `sections` items carry `labels` and `refs`;
  - `text` has the placed marks;
  - `response` holds the reply verbatim;
  - `prompt_version` is 2.
- `test_writer_runs_while_court_busy`. It replaces `test_writer_waits_for_court_work`. With a running `request`-lane
  dossier row and a due `daily` row at priority 10, `pick` returns the subject and `step` answers `written`.
- `test_write_now_ignores_court_queue`: the same rows present, and `write_now` writes. The CLI never prints
  `court_busy`.
- `test_background_subject_waits_for_its_case_new_order`:
  - a claimed case with a new order whose text is pending is passed over, and `counters.case_waiting == 1`;
  - once read, it is picked;
  - after `SUMMARY_WAIT_HOURS` it is written with `no_text`. This adapts
    `test_claimed_new_order_waits_for_text_then_no_text_after_wait`.
- `test_request_not_held_by_case_wait`:
  - for the same case, a person's request is picked at once;
  - the version lists the order with `not_read_yet`;
  - after the reading is added, the state is `refreshing` for a claimed case and `out_of_date` for an unclaimed one,
    and the claimed case's background turn writes the new version.
- `test_order_summary_request_still_waits_for_its_own_reading`. The existing `waiting` test is kept as it is.
- `test_withheld_older_prompt_is_out_of_date`:
  - a current withheld version at prompt version 1 gives `refreshing` for a claimed case, and the queue offers it;
  - for an unclaimed case it gives `out_of_date`, and a `POST` request is accepted and queued;
  - after a version-2 writing that is withheld again, the state is `withheld` and nothing is queued.
- `test_written_older_prompt_not_requeued`: a written version-1 summary stays `current` and is not offered.
- `test_due_counts_include_stale_withheld`.
- **Kept and passing:**
  - `test_writer_yields_when_question_asked`;
  - the precedent-note pause tests;
  - `test_no_napix_no_fetch_queue`;
  - `test_summary_sources_never_include_filings_or_internal`;
  - the lock, recovery and failure tests.

Frontend (`frontend/src/components/summaries/summaries.test.tsx`):
- `not_read_yet` shows "Its text has not been read yet", and an unknown reason still goes through the Title Case
  helper.

`ruff check` is clean, and `pytest -q` and the frontend suite are green.

## Verification
1. **Suites.** On a clean worktree of `main` after the merge: `ruff check`, `pytest -q`, `npm test`. A rebuild only, no
   migration.
2. **Scripted end to end (test database, never the live stack).** In the scripted gateway world:
   - insert a running `request`-lane row and a due `daily` row at priority 10;
   - run `aslms ai-writer run --max-steps 3` against `FakeOllama` with an object reply.

   Expected:
   - one version written while the court rows run;
   - its sentences marked;
   - `job_runs` counters `written` 1 and `case_waiting` as arranged.
3. **Deploy.**
   - First the owner's `.env` step: `SUMMARY_NUM_PREDICT=1000` if it is set to 700.
   - Then `docker compose build` from a clean worktree of `main`, and `api worker worker2 scheduler web ai-writer`
     recreated with `--no-deps --force-recreate` and the court-data switch on.
   - Check `NAPIX_ENABLED` true in api, worker and worker2, and the web build ID.
   - Check that `aslms-backup-1` is up.
4. **The same 8 subjects (row 327).**
   - List the current withheld versions at prompt version 1 written from 18 Dec 2026 (`SELECT subject, case_id,
     order_id, checks, model_info FROM case_summaries WHERE superseded_at IS NULL AND outcome = 'withheld' AND
     prompt_version = 1`). Record the count; it may be more than 8 by then.
   - Run `aslms summaries write --case <ref> [--order <id>]` for the original 8.
   - **Record for each:** the outcome, the withheld reason, the removed counts by reason, `invalid_markers`,
     `labels_dropped`, `eval_count`, `done_reason` and the seconds.
   - **Expected:**
     - every reply parsed (no `invalid_reply`);
     - no `done_reason` of `length`;
     - no sentence removed as `uncited`;
     - **at most 2 of the 8 withheld.**
   - **If more than 2 are withheld,** the integrator names each one's reason (date, number, name, quote or outcome
     not found in the cited source) and adds a follow-up row. The owner decides whether summaries stay on meanwhile.
     The check is not relaxed.
5. **Beside the court work.** During the 22:00 IST nightly refresh, or with `request` / `daily` ≤ 50 rows running:
   - the `ai_writer` `job_runs` rows show `written` or `withheld` above 0;
   - the `fetch_queue` items finished per hour stay within the range of the same hour on the day before;
   - the writer adds no `napix_call_log` row.

   Record both figures.
6. **People first.** While the writer is writing, ask one Case Assistant question. The answer starts within about 1 s
   of the usual time, and the next `ai_writer` row counts `yielded` ≥ 1.
7. **The version-1 withheld summaries clear.** Within a day of the deploy, the count of step 4's query restricted to
   claimed cases falls to 0, or to the subjects still listed under `case_waiting` or failures. Opening an unclaimed one
   on the case page shows "Out of Date, Refreshing", then the version-2 summary.
8. **The queue's cost.** `EXPLAIN (ANALYZE, BUFFERS)` of `OUT_OF_DATE_SQL` and `COUNTS_SQL` on the dev database: each
   under 500 ms, recorded. The writer now runs them after every writing instead of only when the court work is idle.
   If either is over 500 ms, add a follow-up row.
9. **The owner's browser check.** Open a claimed case's AI Summary tab. It shows a version-2 summary with a source
   chip on every sentence, including "What the Case Is About". A case with an order still being read lists it under
   "Orders Not Read for This Summary" as "Its text has not been read yet".

## Open questions
None. The owner decided the court gate (18 Dec 2026) and folded row 327 in (19 Dec 2026). Decisions 3 and 6 answer
the two questions the backlog row left to the architect. Decisions 11 and 12 are the architect's and are set out for
the owner's approval with their reasons.

## Deviations
Written by the developer, 19 Dec 2026. None changes a rule, a field or an endpoint.

1. **`ORDER_WAITING_SQL` is self-contained over `o`.** It reads `documents` and `document_text` through its own
   `EXISTS` subqueries on `o.document_id` (aliases `wd`, `wt`, `ws`) rather than over outer aliases `d` and `t`. The
   sources query joins `document_text` on the reading's document, so a fragment over `t` would have needed a second
   join; the self-contained form is embedded unchanged in `CASE_WAITING_SQL` and in `summary_sources._ORDERS_SQL`
   (the design's "or reuse the fragment's own aliases"). Same meaning as the old `CASE_WAITING_SQL`. `order_sources`
   binds the shared query's `waiting` column as `NULL` (an order summary does not use it; `order_sources` is otherwise
   unchanged).
2. **Where a placed mark goes when a sentence ends inside a quotation.** `place_markers` puts the marks just before
   the closing `.`, `?` or `!`; when the sentence's closing run holds a closing quote, the marks go right after the last
   quote (`… "disposed of."[S2]`, `… "disposed of"[S2].`). A mark inside the quotation would become part of the quoted
   words the quote check looks for and the sentence would be removed as `quote`. `split_sentences` already gives a mark
   after closing quotes to its sentence (tested).
3. **`parse_parts_counted`.** `labels_dropped` is counted by a second pure function, `parse_parts_counted(content,
   schema, json_in_text)` returning `(parts, dropped)`; `parse_parts` returns its first value, so `parse_parts` stays
   pure with its old signature. `OllamaConnector.write` puts the count in `Writing.info` (every writing, precedent notes
   included, where it is 0 for string items), and it reaches `case_summaries.model_info`. A lone object as a part's value
   is read as one item, as a lone string already is. An object item without a string `text` makes the reply
   `invalid_reply`.
4. **The `rewrite` trigger of a stale withheld subject** is decided by the queue's own fingerprint (`orders_sha256` of a
   case, the order fingerprint of an order summary): equal gives `trigger="rewrite"`, different keeps `new_order` /
   `source_changed` as before.
5. **The API reference.** `SUMMARY_STATE` in `api/apidocs/ops_cases.py` names the states' meaning, so it now says that
   a version withheld under an earlier prompt version is `refreshing` / `out_of_date` and names `not_read_yet`;
   `docs/api/openapi.json`, the HTML and Word copies, `frontend/openapi.json` and `src/lib/api/schema.d.ts` were
   regenerated (`export_openapi.py`, `npm run gen:api`).
6. **Tests beyond the list.** `test_withheld_older_prompt_order_summary_offered` (decision 12 for an order summary),
   `test_summary_written_from_string_reply_fallback` (the string-item fixture `STRING_CASE_REPLY`) and
   `test_loop_writes_beside_court_work_and_counts_case_waiting` (Verification 2 in the test database through
   `ai_writer.run`, with the 15-minute row interval set to 0). `test_request_not_held_by_case_wait` is parametrised for a
   claimed and an unclaimed case. The frontend label is tested in `src/lib/summaries.test.ts` and in
   `summaries.test.tsx`. `test_order_summary_request_still_waits_for_its_own_reading` is the existing
   `test_waiting_order_put_aside_not_spun`, kept as it is.
7. **Docstrings.** `ai_writer.py`, `cli/summaries.py` and `precedent_runner.py` said "no `fetch_queue` row"; the words
   are now "no row in the court fetch queue", so the source scans of decisions 1 and 6 hold on the whole file.
