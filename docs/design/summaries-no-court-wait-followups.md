# Design: summary writer follow-ups (the queue past held cases, a lasting "not read yet", unreadable marks, the rewrite trigger, sources that hold the facts)

```
slug: summaries-no-court-wait-followups
status: approved
author: architect
date: 2026-12-19
approved_by: owner on 2026-12-20 (open question 1 answered (b))
```

## Context
Backlog row 329 holds the four review advisories of rows 326 and 327 (`docs/design/summaries-no-court-wait.md`,
merged as 4e8d3a0 and deployed 19 Dec 2026 at 22:07), none blocking. It also holds point 5, which was found live after
that deploy. The owner put this row next, before row 324 (decisions log, 19 Dec 2026).

**The plan.** The plan has no rule on how the AI writer orders its queue or how a summary's sources are chosen.
Summaries are written locally ahead of SourceTrace, the deviation already recorded in row 252, decision 1. **Nothing
here departs from the plan**, and no summary is ever written from anything other than court information.

**What the code does today (`main` at 7fdc186, read 19 Dec 2026).**
1. **The queue stalls behind held cases (advisory 1).** `ai_writer.pick` asks `summary_queue.next_subjects` for
   `CANDIDATES` (20) subjects, plus those put aside. It then calls `model_gate.case_waiting` on each background
   subject. `OUT_OF_DATE_SQL` sorts by the newest order first, so the cases whose orders arrived most recently come
   first, and those are the cases still waiting for their new orders' PDF, text or reading. After the 22:00 IST nightly
   refresh, 20 or more such cases fill the whole window. `pick` then returns None ("nothing"), and every later subject
   waits up to `SUMMARY_WAIT_HOURS` (24): other out-of-date cases, claimed cases with no summary, order summaries and
   rewrites. People's requests are not affected, because they come first and are never held.
2. **"Not read yet" stays for good (advisory 2).** `summary_sources.case_sources` stores `not_read_yet` in
   `sources.orders[].left_out` for an order still arriving (row 326, decision 4). The fingerprint
   (`orders_digest`, `ORDERS_DIGEST_SQL`) holds `none` for any order with no current reading. So if the order's PDF
   never arrives, or its text cannot be read, the fingerprint never changes and the version is never rewritten. The
   portal then goes on saying "Its text has not been read yet" after the 24 hours, when the true reason is `no_text`
   ("No text could be read from the order"). The summary's content would be the same either way: the order is left out
   in both cases. If the reading does arrive later, the fingerprint changes and the summary is rewritten, as designed.
3. **Unreadable inline marks (advisory 3).** `answer_checks.place_markers` decides that a sentence "has its own mark"
   with `_OWN_MARK` (`\[\s*S\s*\d+`, case-insensitive). It then places none of the item's listed sources on that
   sentence. Afterwards `check_parts` runs `check_citations`, which rewrites every group that `_MARKERS` can read
   (`[s2]`, `[S 2]`, `[S2, S3]`, `[S1; S3]`) into valid `[Sn]` marks and removes numbers outside `1..n`. Read
   precisely, the three forms named in the advisory are already repaired. Two cases are really lost:
   - a mark that `_OWN_MARK` matches but `_MARKERS` cannot read, such as `[S2-S3]`, `[S2 and S3]`, `[S2: p. 4]` or
     `[S2 p.4]`. It stays in the text, `K.MARKER` does not read it, and the sentence is removed as `uncited`;
   - a mark whose numbers are all outside `1..n`. `check_citations` removes it, which leaves no mark, so the sentence
     is removed as `uncited`.

   In both cases the sentence's own valid `sources` list was never placed.
4. **The CLI's trigger (advisory 4).** `aslms summaries write` builds a `Subject` with no request and no trigger.
   `summaries._trigger` then gives `source_changed` to a writing whose sources are unchanged. `gather` lets such a
   writing through only when the model or the prompt version changed, so the truthful trigger is `rewrite`. The
   `next_subjects` docstring still says "the writer takes the first whose case's court work is idle", which decision 1
   of row 326 removed.
5. **Withheld for a name the cited source does not hold (point 5, live).** The 8 version-1 summaries were rewritten at
   prompt version 2 on 19 Dec 2026, at 22:07 and just after. No sentence was removed as `uncited`, so row 327 worked:
   4 were written and 4 withheld as `first_sentence`. The architect replayed the 8 stored version-2 replies, read only,
   against the dev database's sources of today, with the unchanged check (`answer_checks._reason`). The removed
   sentences:

   | Summary | Removed sentence | Reason | Another given source holds it? |
   |---|---|---|---|
   | case A (withheld) | 1st, "about": a school's full name, citing S1 | name | yes, S8 alone |
   | case A | 2nd, "about": a respondent's name misspelt by one letter | name | no source |
   | case B (withheld) | 1st, "about": the petitioner's name misspelt by one letter | name | no source |
   | case C (withheld) | 1st, "about": a school's name, citing S1 | name | yes, S4 alone |
   | case C | 2nd, "about": a rule number, citing S1 | number | yes, S5 alone |
   | case C | 3rd, "history": a date, citing S5 | date | yes, S2 alone |
   | order D (withheld) | 1st, "decided": "dismissed", citing S2 and S5 | outcome | no source, not even any two |
   | order D | 2nd, "reasons": a school's initials, citing S4 | name | yes, S3 alone |
   | case E (written) | a case number, citing S13 | case_no | yes, S2 alone |
   | case E | "granted", citing S14 | outcome | another order holds the word |
   | case F (written) | "has not yet granted or vacated", citing S13 | outcome | another order holds the word |

   Two causes show:
   - **The model cites too few sources.** Under the prompt-version-2 line "The about sentences may cite S1, the Case
     Details", it cites S1 alone for a sentence that also names something only an order holds.
   - **The model makes real errors.** A name is misspelt in two summaries, and one order summary states an outcome
     ("dismissed") that no source supports.

   The check is right on both. The second cause must stay removed. The first can be repaired without relaxing
   anything.

**Not covered.**
- The withheld rules themselves: the first sentence, more than half removed, none cited. Open question 1 asks the
  owner about the first-sentence rule for summaries. Until the owner answers, nothing changes.
- The Case Assistant's answers and precedent notes: their checks and citations are unchanged.
- The portal: no screen changes.
- Row 324 (the guides) describes the result after this row.

## Decisions

### A. The queue passes over held cases in the query (advisory 1)

1. **The per-case wait moves into the queue's SQL, before `LIMIT`.**
   - **The shared fragment.** `model_gate` gains `case_held_sql(case_expr) -> str`, the fragment
     `EXISTS (SELECT 1 FROM orders o WHERE o.case_id = {case_expr} AND ({ORDER_WAITING_SQL}))`. `CASE_WAITING_SQL` is
     built from it, with the same meaning, so there is still one definition.
   - **Where it applies.** The background steps of `next_subjects` add `AND NOT {case_held_sql(...)}`, bound to
     `:wait_hours` = `cfg.summary_wait_hours`:
     - step 2, failures, with the case found from the `ref`: `case:<id>`, or the order's `case_id` for `order:<id>`.
       A guarded cast, so a malformed ref is simply not matched;
     - step 3, out of date: `OUT_OF_DATE_SQL`;
     - step 4, no summary: `NONE_SQL`;
     - step 5, order summaries: `ORDERS_SQL`, held on the order's case as today;
     - step 6, rewrites: `REWRITE_SQL`.

     People's requests (`REQUESTS_SQL`) are never filtered.
   - **`pick`** no longer calls `case_waiting`. It only skips subjects put aside after a `waiting` answer. A held case
     can therefore never fill the 20-subject window, and the next eligible subject is always reached.
   - **Each probe** uses `ix_orders_case_id`. No index or migration is needed. Verification 6 measures the queries.
   - *Alternatives:*
     - page past the window in Python with `OFFSET` (rejected: one `case_waiting` query per held case on every turn,
       thousands after the nightly refresh);
     - a larger `CANDIDATES` (rejected: it moves the stall, it does not remove it);
     - sort held cases last (rejected: the `LIMIT` still cuts at a held case when every one of the first n is held).

2. **`case_waiting` becomes a gauge on the 15-minute `job_runs` row.**
   - Passed-over subjects can no longer be counted per turn, because the query never returns them.
   - So `_job_row` writes `case_waiting` = the number of claimed cases held now by the per-case wait. This is one query,
     `summary_queue.held_count(session, wait_hours)`, made in the same `try` as `queue`.
   - The key and its type are unchanged. Its meaning changes from "passed over this quarter hour" to "held at the end of
     this quarter hour". The runbook says so.
   - `held_count` is kept out of `due_counts`, so `queue` is not inflated.

### B. "Not read yet" turns into "no text" when it is read (advisory 2)

3. **A stored `not_read_yet` is shown as `no_text` once the order is past its wait and still has no reading.** The
   stored version is never edited.
   - **Where.** `summaries.summary_out` already re-checks each citation's `text_changed` on read. In the same way, for
     the orders a version lists as `not_read_yet`, it reads in one query (`o.id = ANY(:ids)`):
     - whether the order still meets `ORDER_WAITING_SQL`;
     - whether it has a current `order_sections` row.
   - **The rule.**
     - Still waiting: the reason stays `not_read_yet`.
     - No longer waiting and still no reading: the reason is answered as `no_text`.
     - A reading now present: the reason stays `not_read_yet`. That is true of the version, and the summary's state is
       already `out_of_date` / `refreshing`, because the fingerprint changed.
   - **Arguments.** `summary_out` gains `wait_hours`. Its callers pass `cfg.summary_wait_hours`; the version list and
     the version page both reach it through `body` or the version read.
   - *Alternatives:*
     - put the waiting state into the fingerprint, so the version goes out of date after 24 hours (rejected: one model
       call per such case to write the same summary again, since the order is left out either way);
     - a sweep that rewrites old `not_read_yet` versions (rejected for the same reason, and it is one more job).
   - **No API change.** `left_out[].reason` is already a free string, and both values are already known to the portal.

### C. Marks the checker cannot read do not stop the listed sources (advisory 3)

4. **The mark grammar lives in one place.**
   - `_MARKERS`, the readable group, and `_ANY_MARKER`, anything that opens like a mark, move from `assistant_ollama.py`
     to `answer_check_rules.py` as `K.MARKER_GROUP` and `K.MARKER_LIKE`.
   - `assistant_ollama` imports them under its old names, so `check_citations` is unchanged.
   - `answer_checks` stays pure: standard library and rule modules only.

5. **`place_markers(text, labels, *, valid=None)` first tidies the item's inline marks, then decides "own mark".**
   - **First, the tidying:**
     - each group that `K.MARKER_GROUP` reads is rewritten as separate `[Sn]` marks, as `check_citations` would;
     - every other `K.MARKER_LIKE` bracket, the unreadable ones, is removed, and the number removed is returned for the
       count.
   - **Then, own marks.** A sentence has its own mark only when it holds an `[Sn]` whose label is in `valid` (any label
     when `valid` is None). Otherwise it gets the item's listed marks, as decision 8 of row 326 says.
   - **Out-of-range marks.** An own mark outside `valid` is left in place for `check_citations` to remove and count as
     `invalid_markers`, as today.
   - **Where `valid` comes from.** `parse_parts_counted` passes the labels of the schema's `sources.items.enum`, the
     request's own `S1..Sn`. A string item, used by precedent notes and the fallback, is unchanged.
   - **The count.** The unreadable brackets removed are added to `labels_dropped`. Its meaning in the runbook becomes:
     "listed labels and inline marks that name no source".
   - **The check is not relaxed.** A sentence with no valid listed label and no valid own mark is still removed as
     `uncited`. A placed label whose source lacks a fact still fails as before.
   - *Alternative:* expand ranges such as `[S2-S4]` into S2, S3 and S4 (rejected: that guesses at what the model meant;
     the listed `sources` are the model's own statement of its sources).

### D. The trigger names what caused the writing (advisory 4)

6. **`_trigger` gives `rewrite` when nothing in the sources changed and no person asked.** The order of the tests:
   1. a forced trigger;
   2. no current version: `requested` or `claimed`;
   3. a case whose orders changed: `new_order`;
   4. sources unchanged: `requested` with a request, else **`rewrite`**;
   5. otherwise: `source_changed`.

   `gather` lets an unchanged-source writing through only after a model or prompt change, which is what `rewrite`
   means (`SummaryTrigger.REWRITE`). So `aslms summaries write` on an unchanged subject is audited as `rewrite`. A CLI
   write after new orders or changed Case Details still says `new_order` or `source_changed`.
   - No enum value is added and nothing is migrated.
   - *Alternative:* pass `trigger="rewrite"` from the CLI (rejected: it would mislabel a CLI write that follows a real
     source change).

7. **The `next_subjects` docstring** says the writer takes the first subject not put aside. Held cases are left out by
   the queries themselves (decision 1), and the court work is never waited for.

### E. The cited sources come to hold the sentence's facts (point 5)

8. **For summaries only, ASLMS adds sources that hold the facts the model's citations lack.** This is done only when
   the sentence cites at least one source itself, at most two are added, and outcome words are never supplemented.
   - **The rule** (pure, in `answer_checks`). A sentence that cites at least one valid source and would be removed for
     `quote`, `date`, `number`, `case_no` or `name` is checked again with added sources, taken only from the sources
     given in that request:
     - first, the single source with the lowest label that, together with the sentence's own sources, holds every
       quote, date, number, case number and name in it;
     - else the lowest pair that does.

     The outcome words are still checked against **the model's own cited sources only**.
   - **Accepted.** The added labels are placed after the sentence's own marks, and the sentence is kept.
   - **Not accepted.** No single source or pair works, or the outcome fails on the sentence's own sources: the
     sentence is removed with the reason it had, as today.
   - **Never supplemented:**
     - an uncited sentence: the model gave no source, and inventing one would relax the check that row 327 kept;
     - an outcome: "dismissed" or "granted" found in another order may belong to another application. In the replay,
       two outcome sentences of written summaries would have been "rescued" by an unrelated order holding the word.
   - **Why this does not relax the check.** Every quote, date, number, case number and name of a kept sentence is still
     found in the text of a source the sentence cites, and the reader sees that source as a chip. What changes is who
     picked one of the chips. The model's own citations are never removed.
   - **Cost.** Each source's facts are indexed once per check: dates, numbers, words, compacted case numbers, CNRs and
     normalised text for quotes. Only the facts a sentence lacks are looked up, so the pair search is over small sets.
     A test bounds a 40-source check with 20 failing sentences to under 200 ms.
   - **Where it runs.**
     - `answer_checks.check(..., supplement=0)` keeps today's behaviour for the Case Assistant and precedent notes.
     - `cited_writing.check_parts(..., supplement=0)` and `write_checked(..., supplement=0)` pass the value through.
     - `summaries.write` passes `SUPPLEMENT_MAX = 2`, a constant in `summaries.py`, not a setting.
   - **What is recorded.**
     - `Checked` gains `added: dict[int, list[int]]`, by sentence index.
     - `check_parts` stores each item's added labels as `added: ["S8"]` in `sections[].items[]`. It is stored for the
       trace and not returned by the API: `SummaryItemOut` has no such field.
     - Two counts go into `checks`: `supplemented` (sentences given added sources) and `sources_added` (labels added).
     - `K.CHECKS_VERSION` stays 1, because the checks themselves are unchanged, and the Assistant shares it.
   - **The replay** (Context 5), with the check unchanged:
     - the first sentences of cases A and C, the other two sentences of C, the reasons sentence of D and the case
       number of E are kept;
     - the misspelt names (A's second sentence, B's first) are still removed;
     - D's unsupported "dismissed" is still removed;
     - the two outcome sentences of E and F are still removed.

     On those replies, A and C would be written, and B and D still withheld, for real model errors.
   - **The portal** shows an added source as an ordinary source chip. A chip promises "this source holds what the
     sentence states", and the server has checked exactly that. The stored `added` keeps the record of who chose it.
   - *Alternatives:*
     - add any number of sources (rejected: a sentence could be "covered" piecemeal by many unrelated orders);
     - supplement outcome words too (rejected above);
     - a prompt change alone (rejected as the only means: at 4B the model followed the prompt-version-2 line on S1
       literally);
     - give Case Details the school or office names (rejected: those come from the orders, not from the court's case
       fields, and Case Details must stay the stable court-public facts, row 252, decision 12).

9. **Prompt version 3: name the sources a name comes from, and spell names as the source does.**
   - `SUMMARY_PROMPT_VERSION = 3`.
   - **Rule 2 becomes:** "Do not use outside knowledge. Do not guess names, numbers or dates. Write every name exactly
     as the source spells it."
   - **A new rule after rule 1:** "List in "sources" every source that a name, date, number or case number in the
     sentence comes from."
   - **The case instructions' S1 line becomes:** "The "about" sentences may cite S1, the Case Details, for the parties
     and the case type; when they name anything else (a school, an office, a post, a scheme), cite the order it comes
     from too."
   - **Budget.** The prompt grows by about 60 tokens, and `budget_chars` stays above `SUMMARY_SOURCE_CHARS` 36,000. The
     existing budget test pins it.
   - **The effect of decision 12 of row 326.** The 4 summaries withheld at prompt version 2 count as out of date, and
     the claimed ones are rewritten in the background. Written version-2 summaries are not touched (row 252, decision
     17). A version withheld again at version 3 stays withheld; nothing loops.

### F. Records

10. **Records, and no migration.**
    - **The decisions log** gets an entry.
    - **`docs/design/summaries-no-court-wait.md`** gets dated "Changed by row 329 (date)" lines, appended and never
      rewritten, under:
      - decision 3: the wait is applied in the queue's SQL;
      - decision 3's `case_waiting` counter: now a gauge;
      - decision 4: `not_read_yet` is answered as `no_text` after the wait;
      - decision 8: unreadable marks removed, and the "own mark" test;
      - decision 10: prompt version 3.
    - **`docs/design/similar-and-summaries.md`** gets one dated line under decision 14 (supplemented sources) and one
      under decision 19 (held cases left out in the query).
    - **`docs/operations.md` section 33:**
      - the `case_waiting` gauge;
      - `labels_dropped`;
      - the checks counts `supplemented` and `sources_added`;
      - prompt version 3 and the rewrite of the version-2 withheld summaries;
      - `aslms summaries write` audited `rewrite` when the sources are unchanged.
    - **`docs/schema/schema.md`**: the clause under "Data".
    - **The API reference** entry `SUMMARY_STATE` in `api/apidocs/ops_cases.py` says when `not_read_yet` becomes
      `no_text`. The reference is regenerated (`backend/tools/export_openapi.py`, `npm run gen:api`); no field changes.
    - **`CLAUDE.md`'s current-focus line** is the scribe's.
    - **No table, column, enum, endpoint, field, permission, error code, setting, job or Compose change.**

## Data
No table, column, type or reference code is added or changed, and there is **no migration**.

`docs/schema/schema.md`, the `case_summaries` paragraph, gains this clause after the row 326 clause on `sources`:

> From row 329, an item in `sections[].items[]` may carry `added: ["S8", …]`: the sources ASLMS added because they hold
> a quote, date, number, case number or name that the model's own cited sources lacked (at most two, never for an
> uncited sentence or an outcome word; `checks.supplemented` and `checks.sources_added` count them). A stored
> `orders[].left_out` of `not_read_yet` is answered as `no_text` once the order is no longer waiting
> (`ORDER_WAITING_SQL`) and still has no current reading; the stored row is not changed.

`job_runs.counters` of job `ai_writer`: the key `case_waiting` stays an integer, now the claimed cases held at the
row's time. This is JSON, so there is no schema change.

## Services
- **`services/model_gate.py`**
  - `case_held_sql(case_expr: str) -> str`. `CASE_WAITING_SQL` is built from it.
  - `case_waiting` is kept, used by tests and the single-case path.
  - The module docstring is updated.
- **`services/summary_queue.py`**
  - The background steps 2 to 6 filter held cases in SQL (decision 1), with `:wait_hours` bound to
    `int(getattr(cfg, "summary_wait_hours", 24))`.
  - `held_count(session, wait_hours) -> int`: claimed cases whose `case_held_sql` holds.
  - The `next_subjects` docstring (decision 7) and the module docstring are updated.
  - `__all__` gains `held_count`.
- **`services/ai_writer.py`**
  - `pick`: the aside check only, no per-candidate query, and the `counters` argument is kept for the signature.
  - `_job_row`: `counters.case_waiting = summary_queue.held_count(...)`, inside the existing `try` (−1 on failure, as
    `queue`).
  - The module docstring's counter line is updated.
- **`services/summaries.py`**
  - `SUMMARY_PROMPT_VERSION = 3` and the prompt lines of decision 9.
  - `_trigger` as decision 6 says.
  - `summary_out(session, row, *, wait_hours)` with the read-time reason of decision 3.
  - `SUPPLEMENT_MAX = 2`, passed by `write` to `cw.write_checked`.
- **`services/cited_writing.py`**
  - `check_parts(..., supplement: int = 0)` and `write_checked(..., supplement: int = 0)`.
  - Each item's `added` labels and the two counts are stored (decision 8).
  - The Assistant and precedent-note paths pass nothing, so nothing changes for them.
- **`services/answer_checks.py`**
  - `place_markers(text, labels, *, valid=None) -> tuple[str, int]`, returning the text and the unreadable marks
    removed. Its one caller, `assistant_ollama._sentence_item`, is updated.
  - `check(..., supplement: int = 0)`, with the per-source fact index and the outcome kept to the model's own sources
    (decision 8).
  - `Checked.added`.
- **`services/answer_check_rules.py`**: `MARKER_GROUP` and `MARKER_LIKE` (decision 4).
- **`services/assistant_ollama.py`**
  - It imports the two patterns under its old names.
  - `parse_parts_counted` passes `valid` from the schema's enum and adds the removed marks to `dropped`.
- **Audit.** Nothing new.
  - `summary.written` already carries `trigger` and `checks`, so the `rewrite` trigger and the two new counts reach the
    audit row.
  - No new action.

## API
**No endpoint, field, permission or error code is added or changed.**
- `GET /cases/{ref}/summary`, `GET /cases/{ref}/orders/{order_id}/summary` and their version reads are unchanged:
  the case read guard, then `assistant.use`.
  - `left_out[].reason` of a stored `not_read_yet` may now be answered `no_text` (decision 3). Both are existing
    values.
  - An item's stored `added` is not returned, because `SummaryItemOut` has no such field.
- `POST` on the same paths: unchanged.
- The API reference text for `SUMMARY_STATE` is updated and regenerated (decision 10).

## Jobs
- **The `ai-writer` loop.** No schedule, kind, lane or priority change. Held cases are left out by the queue's
  queries, so after the nightly refresh the writer goes on with every subject that is not held.
- **The 15-minute `job_runs` row `ai_writer`** writes `case_waiting` as a gauge (decision 2).

## Tests
Unit (`tests/unit/test_similar_and_summaries.py`, `tests/unit/test_answer_checks.py` and beside them):
- `test_case_held_fragment_embeds_order_waiting`: `case_held_sql("cs.case_id")` holds `ORDER_WAITING_SQL` and
  `o.case_id = cs.case_id`, and `CASE_WAITING_SQL` is built from it.
- `test_queue_background_steps_filter_held_cases`: `OUT_OF_DATE_SQL`, `NONE_SQL`, `ORDERS_SQL`, `REWRITE_SQL` and
  `FAILURES_SQL` contain the held fragment, and `REQUESTS_SQL` does not.
- `test_place_markers_unreadable_marks`:
  - `[S2-S3]`, `[S2 and S3]` and `[S2: p. 4]` are removed and counted, and the item's listed sources are placed;
  - `[s2]` and `[S2, S3]` become `[S2]` and `[S2][S3]` and count as own marks;
  - with `valid={"S1","S2"}`, an own `[S9]` alone does not stop the listed marks, and `[S9]` stays for
    `check_citations` to remove and count.
- `test_parse_parts_counts_unreadable_marks`: `labels_dropped` includes the removed brackets. String items are
  unchanged.
- `test_supplement_adds_one_source_for_a_name`: a sentence citing S1 that names something only S3 holds is kept with
  `[S1][S3]`, `added` = `{i: [3]}`. With `supplement=0` it is removed as `name`.
- `test_supplement_prefers_single_then_lowest_pair`, and `test_supplement_at_most_two`: a sentence needing three
  sources is removed with its original reason.
- `test_supplement_never_for_uncited`: an unmarked sentence with a name is removed as `uncited`, even when a source
  holds the name.
- `test_supplement_never_for_outcome`: "dismissed", with the model's sources lacking it and another source holding it,
  is removed as `outcome`. Its name facts may still be supplemented, but the sentence goes.
- `test_supplement_misspelt_name_still_removed`: a name that no source holds is removed as `name`.
- `test_supplement_off_for_assistant_and_precedent`: `check` with the default leaves today's results unchanged on the
  existing fixtures.
- `test_supplement_speed`: 40 sources of 1,000 characters and 20 failing sentences take under 200 ms.
- `test_trigger_rewrite_when_sources_unchanged`: no request with unchanged sources gives `rewrite`; with a request,
  `requested`; with changed details, `source_changed`; with new orders, `new_order`.
- `test_prompt_version_3_lines`: the version is 3, rule 2 asks for names spelt as in the source, the new rule names
  "every source that a name, date, number or case number" comes from, and the S1 line asks for the order too.
- `test_num_predict_default_and_budget`: kept, with the longer prompt, and still 36,000.
- `test_next_subjects_docstring_has_no_court_idle`: no "court work is idle" wording.

Database (`tests/db/test_summaries.py`, `summary_support.py`):
- `test_pick_reaches_past_twenty_held_cases`:
  - 25 claimed cases out of date, each with a new order whose text is pending (held), and one more out-of-date case
    not held, plus a claimed case with no summary;
  - `pick` returns the unheld one;
  - after `ai_writer.run --max-steps 2`, both unheld subjects are written.
- `test_failure_and_order_subjects_held_in_query`: a failure ref `order:<id>` and a judgment whose case is held are not
  offered. Once the order is read, both are.
- `test_job_row_case_waiting_is_held_gauge`: with 3 held claimed cases, the 15-minute row's `case_waiting` is 3 and
  `queue` is unchanged.
- `test_not_read_yet_answered_no_text_after_wait`:
  - a request-written version lists an order `not_read_yet`;
  - within the wait the GET says `not_read_yet`;
  - with the order's `created_at` moved past `SUMMARY_WAIT_HOURS` and no reading, the GET says `no_text`, and the
    stored row is unchanged;
  - with a reading added instead, it stays `not_read_yet` and the state is `refreshing` / `out_of_date`.
- `test_cli_write_unchanged_sources_audited_rewrite`: a withheld version at the previous prompt version with
  unchanged sources, then `write_now` stores trigger `rewrite`, and the `summary.written` audit `after.trigger` is
  `rewrite`.
- `test_summary_written_with_supplemented_source`:
  - a `FakeOllama` object reply whose first "about" sentence cites S1 for a name only S2 holds;
  - the version is `written`, the item's `labels` are `["S1","S2"]` and `added` is `["S2"]`;
  - `checks.supplemented` is 1 and `sources_added` is 1;
  - the GET's item has no `added`.
- `test_withheld_v2_requeued_under_v3`: decision 12 of row 326 with version 2 in place of 1.
- **Kept and passing:** the row 326 tests, including `test_request_not_held_by_case_wait`,
  `test_writer_runs_while_court_busy`, `test_no_napix_no_fetch_queue` and
  `test_summary_sources_never_include_filings_or_internal`, and every Assistant and precedent-note check test.

`ruff check` is clean, and `pytest -q` and the frontend suite are green. The frontend has no change; its suite runs
because the regenerated `schema.d.ts` is checked in.

## Verification
1. **Suites.** On a clean worktree of `main` after the merge: `ruff check`, `pytest -q`, `npm test`.
2. **Deploy.**
   - A rebuild only, with no migration and no `.env` step.
   - `docker compose build` from a clean worktree of `main`, then `api worker worker2 scheduler web ai-writer`
     recreated with `--no-deps --force-recreate` and the court-data switch on.
   - Check `NAPIX_ENABLED` true in api, worker and worker2, the web build ID, and `aslms-backup-1` up.
3. **The same 8 subjects (point 5).**
   - After the deploy, the background rewrites the claimed ones of the 4 withheld version-2 summaries at prompt
     version 3.
   - For each of the original 8 still without a prompt-version-3 version, run
     `aslms summaries write --case <ref> [--order <id>]`.
   - **Record for each:**
     - the outcome and the withheld reason;
     - the removed counts by reason;
     - `supplemented` and `sources_added`;
     - `labels_dropped` and `invalid_markers`;
     - `eval_count` and `done_reason`;
     - the trigger. It must be `rewrite` where the sources are unchanged.
   - **Expected:**
     - no `uncited` removal;
     - at most 2 of the 8 withheld;
     - every withheld one named with its reason. A misspelt name or an unsupported outcome is the check working, not
       a defect.
   - **If more than 2 are withheld for a name, date or number that one or two given sources hold,** add a follow-up
     row.
4. **The queue past held cases.** During or just after the 22:00 IST nightly refresh:
   - the `ai_writer` rows show `case_waiting` > 0 while `written` + `withheld` + `skipped` > 0 in the same quarter
     hours;
   - no quarter hour answers only "nothing" while `held_count` and the due counts are both above 0.

   Record both, and row 326's Verification 5 throughput figures with them.
5. **"Not read yet".** Find a version listing `not_read_yet` for an order more than 24 hours old with no reading
   (`SELECT … FROM case_summaries, jsonb_array_elements(sources->'orders') …`). Its GET answers `no_text`. Record the
   count. 0 is acceptable; then the database test stands as the proof.
6. **The queue's cost.** `EXPLAIN (ANALYZE, BUFFERS)` on the dev database of `OUT_OF_DATE_SQL`, `NONE_SQL`,
   `ORDERS_SQL` with the held filter, and `held_count`: each under 500 ms, recorded. If one is over, add a follow-up row
   (an index on `orders (case_id, created_at)` would be its own migration).
7. **The owner's browser check.**
   - A claimed case's AI Summary tab shows the version-3 summary with source chips on the "What the Case Is About"
     sentences, including an order chip where the sentence names a school or office.
   - An old "not read yet" order, if one exists, now reads "No text could be read from the order".

## Open questions
1. **Should a summary whose only failing sentence is the first still be withheld?** (Row 329 point 5 leaves this to
   the owner.)
   - **The rule today.** It comes from row 251, decision 28, shared with Case Assistant answers. A summary is withheld
     when its first sentence is removed, when more than half are removed, or when no cited sentence remains.
   - **The case for changing it.** After this row, the replay leaves one summary (case B) withheld only because its
     first sentence misspells the petitioner's name by one letter. Its other five sentences pass.
   - **The options:**
     - **(a) Keep as today**, for summaries and answers alike.
     - **(b) For summaries only, treat the first sentence like any other.** It is removed with the "sentences removed"
       note, and the summary is still withheld by "more than half" or "none cited". An order summary is also withheld
       when no sentence of "What Was Decided" remains, because the decision is the point of an order summary.
     - **(c) For summaries only, withhold when no sentence of the first part remains** ("What the Case Is About" or
       "What Was Decided"), plus the two other rules. Case B, with one "about" sentence, would still be withheld.
   - **The architect's recommendation: (b).**
   - **Owner's answer, 20 Dec 2026: (b).** For summaries only, the first sentence is removed like any other; the
     "more than half" and "none cited" rules stay, and an order summary is still withheld when no "What Was Decided"
     sentence remains. Case Assistant answers keep today's rule. The developer builds the change listed under (b) below.
     - In a case summary the first sentence describes the parties and the subject, which the case page's header already
       shows. In an answer, the first sentence is the answer itself, which is why the rule exists there.
     - An order summary keeps a guard on its decision.
     - Case Assistant answers keep (a).
   - **What each answer changes.**
     - **(a):** this note becomes `awaiting-approval` as written.
     - **(b):** the change is one argument, `withhold_first=False`, passed by `summaries.write` to `check_parts` and
       `answer_checks.check`, plus the "decided" guard in `check_parts`. Three tests: case B shown without its first
       sentence with the note; an order summary with no "decided" sentence withheld; answers unchanged. The schema
       clause and the runbook name the rule.
     - **(c):** the same shape with a first-part guard.

## Deviations
Recorded by the developer (20 Dec 2026) where the note was silent.

1. **Prompt rule numbers.** The new rule "List in "sources" every source …" is numbered 2, right after rule 1, so the
   old rule 2 (now carrying "Write every name exactly as the source spells it.") is rule 3, and the rules after it
   move up by one: the reply rule is 9 and the word limit 10. `test_prompt_version_3_lines` checks the lines by number.
2. **The "decided" guard (open question 1 (b)).** It lives in `cited_writing.check_parts` and applies whenever the
   parts include `decided` (order summaries only) and no `decided` sentence is kept. Its withheld reason is the new
   value `no_decision` in `checks.withheld` and `model_info.withheld` (JSON only; `SummaryVersionBriefOut.checks` is
   a free dict, and the portal reads only `checks.removed`). With `withhold_first` true it changes nothing that the
   first-sentence rule did not already withhold.
3. **An outcome that fails on the sentence's own sources.** No source is added and the sentence keeps the reason it
   had, as decision 8 says, so a sentence whose name is checked first is removed as `name`.
   `test_supplement_never_for_outcome` asserts `outcome` for a sentence whose only failing fact is the outcome word,
   and `name` for one that also lacks a name. The supplement search is skipped when the outcome already fails.
4. **The added sources are checked again** with today's `_reason` over the sentence's own and added sources (outcome
   words on its own sources only) before the sentence is kept, so a kept sentence passes exactly the same rules.
5. **`summary_out(session, row, *, wait_hours=24)` and `version(..., *, wait_hours=24)`** default to 24; `body` and
   the two version routes pass `SUMMARY_WAIT_HOURS` (the routes take the `Request` to read the settings; the OpenAPI
   document is unchanged by it).
6. **`ai_writer._job_row(..., *, wait_hours=24)`** reads the gauge in the same `try` as `queue`; on a failure both are
   -1. `pick` keeps its `counters` argument and no longer touches it.
7. **The failure step's case** is found by a `LATERAL` expression with a regular-expression guard on the UUID form
   before the cast (`case:<uuid>`, or the order's `case_id` for `order:<uuid>`); a malformed ref gives NULL, is never
   held, and `_from_ref` still drops it.
8. **Two small pure helpers** in `answer_checks`: `tidy_marks(text)` (the tidying step of `place_markers`) and
   `with_added(sentence, added)` (the added marks after the sentence's last own mark), used by `check` and
   `check_parts`. After an unreadable bracket is removed, doubled spaces and a space before `.,;:` are closed, as
   `check_citations` does.
9. **Test fixtures.** The withheld fixtures of the row 326 tests (`BAD_REPLY`, the withheld-version test) withheld a
   summary by its first sentence alone; under the owner's answer (b) they now use `summary_support.BAD_CASE_REPLY`,
   withheld by "more than half removed". `test_withheld_older_prompt_is_out_of_date` is renamed
   `test_withheld_v2_requeued_under_v3` and writes the old version at prompt version 2.

- Review advisories fixed before the merge (21 Dec 2026): (1) `MARKER_LIKE` bounded to 40 characters after the number and never across another bracket or a line, and a mark-like bracket's own words (`not [S2 allowed]`) kept in the sentence for the check to read, only the mark and its citation words (`MARKER_WORDS`) removed; (2) `ai_writer._job_row` runs its counts under a savepoint, so a failed count leaves the row written with -1 and the writer running. Tests `test_place_markers_keeps_words_inside_a_bracket` and `test_job_row_written_when_a_count_fails`.
