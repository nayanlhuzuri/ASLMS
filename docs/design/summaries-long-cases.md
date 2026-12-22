# Design: summaries of long cases (shorter sentences, length counted on what is kept, the history shortened to fit) and row 329's source corrections for precedent notes

```
slug: summaries-long-cases
status: approved
author: architect
date: 2026-12-21
approved_by: owner on 2026-12-21 (the design as written, with the history shortening)
```

## Context
Backlog row 330 was found live after row 329's deploy (21 Dec 2026, 08:13). The case summary of
ASLMS/GHC/CASE/2026/017702, a claimed case, fails as `too_long` on every attempt, so it stays withheld at prompt
version 2. Raising `SUMMARY_NUM_PREDICT` to 1500 in `.env` (owner, 21 Dec 2026) did not change it. The owner placed
this row after row 324 and before row 325. The owner also put a second item in this row: precedent notes get the same
source corrections that summaries got in row 329 (`supplement`, `tidy_marks`; never for an uncited sentence; the check
not relaxed). Reason: the live model check of 21 Dec (owner checklist B2) withheld an entry's reasoning because a party
name was cited to the wrong source. The owner switches precedent notes on (B4) after this row is deployed.

**The plan.** The plan has no rule on summary length. Summaries and precedent notes are written by the local model ahead
of SourceTrace. Both are deviations already recorded (row 252, decision 1; row 253). **Nothing here departs from the
plan.** Summaries and precedent notes are still written from court information only, and the sentence checks are not
relaxed.

**What the code does today (`main` at 06d0bd0, read 21 Dec 2026).**
1. **The length rule.** `cited_writing.check_parts` counts the words of the model's reply *before* the checks. When the
   count is over the limit by more than a quarter (`TOO_LONG_RATIO` 1.25, so 312 for a case and 187 for an order), it
   raises `TooLong`. `ai_writer` then records a `source_failures` row (`ai_summary`, family `too_long`) and tries again
   after 10 minutes, 1 hour, 6 hours and then daily. The model runs at `temperature` 0, so each attempt gives the same
   reply. The failure therefore lasts until the case's sources change, and each retry costs a model call of about 17 s.
   The case's open failure row shows 3 attempts, all "more than 312 words".
2. **The measurement on the case.** The architect measured it on 21 Dec 2026 without storing anything: a read-only
   gather and the same request sent to the model, from a scratch script inside `ai-writer`. No version, audit row or
   failure row was written.
   - `aslms summaries write --case ASLMS/GHC/CASE/2026/017702 --dry-run` gives 16 sources: S1, Case Details; the 12
     orders, all given; the final order of 15.10.2026 as 4 passages. That is about 14,000 characters, well inside the
     36,000 budget.
   - The reply was 985 tokens with `done_reason` **`stop`**, under a limit of 1500. It was **not** cut at the limit. The
     decisions-log entry of 21 Dec ("the reply reached the `SUMMARY_NUM_PREDICT` cap of 1000 tokens (985)") misread
     this. The 985 tokens are mostly the JSON of 13 `{text, sources}` objects.
   - The reply has 13 sentences and **341 words**: about 2 sentences (53 words), history 7 (176), position 2 (47),
     directions 2 (65). That is **26 words a sentence**. With supplementing, the unchanged checks would keep every
     sentence.
   - So the excess comes from long sentences, not from the number of orders. The schema allows 2 + 8 + 2 + 10 = 22
     sentences, and 22 sentences of 26 words is 572 words. A limit of 250 cannot hold that whatever the case.
3. **The proposed prompt, measured on the same model.** Proposed prompt version 4 (decision 1) against version 3. Each
   subject got one call per prompt; nothing was stored. "Kept" is the word count after the unchanged checks (with
   supplementing and the summaries' first-sentence rule).

   | Subject | Orders | v3 words (sentences) | v3 kept, removed | v4 words (sentences) | v4 kept, removed |
   |---|---|---|---|---|---|
   | case 017702 | 12 | **341** (13), over 312 | 341, none | **166** (12) | 166, none |
   | case 022205 | 13 | 269 (14) | 210; date, case number, name | 222 (18) | 222, none |
   | case 017703 | 9 | 180 (7) | 158; outcome | 150 (12) | 150, none |
   | case 000633 | 3 | 301 (11) | 301, none | 138 (9) | 138, none |
   | case 010084 | 2 | 169 (9) | 130; name | 89 (8) | 77; name |
   | order, case 000633 | 1 | 173 (6), close to 187 | 173, none | 102 (7) | 102, none |
   | order, case 017702 | 1 | 116 (5) | withheld `no_decision` (outcome) | 37 (4) | 37, none |
   | order, case 017703 | 1 | 109 (5) | 109, none | 52 (5) | 52, none |

   Version 4 halves the length and brings every summary well inside its limit. It also lowers the removals (4
   sentences against 7): shorter sentences carry fewer unsupported facts. Replies run from 200 to 954 tokens; case
   022205, with 8 directions, needed 954. **The default `SUMMARY_NUM_PREDICT` of 1000 is therefore too tight** (decision 2).
   The model still writes history sentences for orders that only listed the case, despite the new instruction. The
   per-sentence limit is what works.
4. **Precedent notes.** `precedent_notes.check_field` runs `limit_sentences`, `check_citations`, then
   `answer_checks.check` with the defaults: no `tidy_marks`, no supplement, and the first-sentence rule. Every given
   source of an entry is a passage of the same one court order (`precedent_sources.order_sources`). The fields are
   strings with inline `[Sn]` marks (`PRECEDENT_SCHEMA`); they are not `{text, sources}` objects. Precedent notes are
   deployed and switched off (`PRECEDENT_NOTES_ENABLED` false).

**Not covered.**
- The Case Assistant's answers and their checks. These are unchanged.
- The withheld rules: more than half removed, none cited, `no_decision`; and the summaries' first-sentence rule (owner,
  20 Dec 2026). These are unchanged.
- Written summaries are not rewritten by the prompt change (row 252, decision 17). Verification 5 names the owner's
  optional command.
- An observation, not designed here. In both measured replies of case 017702, a "position" sentence says the
  application is not yet disposed, citing S1, whose status reads Disposed. The checks cannot catch a wrong reading
  ("rules cannot catch a wrong reading of correctly quoted text"; the label "AI Summary: Check Against the Orders"
  stays).
- The portal's AI and Search tab (row 325) and the Word guides. The scribe adds the guides to the next guides row.

## Decisions

### A. Shorter sentences at the source

1. **Prompt version 4: short sentences, history of decisive orders, at most 6.**
   - `SUMMARY_PROMPT_VERSION = 4`.
   - **Case instructions, three lines change** (the measured text):
     - the history line becomes `"history": oldest first, one short sentence for each order that decided something
       or directed someone to act, at most 6; leave out orders that only listed, adjourned or heard the case;`
     - the directions line becomes `"directions": each direction to the State or its officers, with any time limit; a
       listing or a hearing date is not a direction; empty when there are none.`
     - rule 10 becomes `10. Write at most 250 words in all, and at most 25 words in a sentence.`
   - **Order instructions:** only rule 10 changes, to `10. Write at most 150 words in all, and at most 25 words in a
     sentence.` Their directions line stays as measured.
   - **Case schema:** `CASE_PART_ITEMS["history"]` goes from `(0, 8)` to `(0, 6)`, so the schema enforces what the
     prompt says. At version 3 the model wrote 8 history items under a prompt that asked for 6. `about`, `position`,
     `directions` (0 to 10) and the order schema are unchanged.
   - **Effect, by decision 12 of row 326.** Withheld versions under prompt versions 1 to 3 count as out of date and
     are rewritten in the background for claimed cases. These are case 017702's summary (withheld at version 2) and
     its order summary (withheld `no_decision` at version 3); both measured written at version 4. Written summaries are
     untouched.
   - *Alternatives:*
     - **scale the word limit by the number of orders given** (rejected): the measurement shows the length comes from
       sentence length, not from the orders, and the schema already caps the sentences. A scaled limit would give a
       long case a long summary, which defeats the purpose;
     - **`maxLength` on each sentence in the JSON schema** (rejected): Ollama's grammar would cut a sentence at a
       character count, mid-word, and the cut sentence would then be checked. Support for it in Ollama's grammar is
       also not verified;
     - **directions capped at 5** (rejected): it shortened only one of the eight subjects measured (022205, 8
       directions), and it would drop directions to the State, the facts an officer acts on;
     - **a prompt change alone** (rejected as the only means): at temperature 0, a case whose reply still overflows
       would fail on every attempt. Decisions 3 to 5 give the fallback.

2. **`SUMMARY_NUM_PREDICT` default 1000 → 1500.**
   - At version 4 a reply of 18 sentences took 954 tokens (Context 3). The schema allows 20, so the next case with
     many directions would be cut. A cut reply is not valid JSON and fails as `invalid_reply`.
   - The owner's `.env` already says 1500, so there is no `.env` step. `.env.example`, the `Settings` default, the two
     `getattr` fallbacks (`summaries.gather`, `summary_sources.budget_chars`) and the runbook say 1500.
   - **The budget still holds.** At `num_ctx` 16,384 with the version 4 prompt, the context cap is about 40,700
     characters, above `SUMMARY_SOURCE_CHARS` 36,000. The existing budget test pins it.
   - `ASSISTANT_OLLAMA_NUM_CTX` is unchanged, so the model is never reloaded.

### B. The length counted on what the reader sees, the history shortened to fit

3. **The length test moves after the checks and counts the kept words.**
   - `check_parts` no longer counts the raw reply. It runs the checks, maps the removed sentences back to items, and
     applies the withheld rules and the `no_decision` guard, all as today.
   - Only for a summary that is not withheld does it count the words of the kept items. Marks are stripped, as
     `words_in` does.
   - The ceiling is unchanged: `word_limit × TOO_LONG_RATIO`, 312 for a case and 187 for an order.
   - **What changes.** A reply whose removed sentences bring it under the ceiling is written. The reader never sees the
     removed words, and the sentence check is the same.
   - **What does not change.** A reply that passes today passes, with the same text.

4. **When the kept text is over the ceiling, a case summary leaves out history sentences.** This is pure, in
   `cited_writing.fit_history`.
   - **Which sentences may go.** Only items of the parts passed as `shorten`. `summaries.write` passes `("history",)`
     for a case summary and nothing for an order summary. "What the Case Is About", "Where It Stands" and "Directions
     to the State" are never shortened, and neither is the **last** history item: the latest order's sentence.
   - **In what order, one item at a time until the kept words are at or under the ceiling:**
     1. history items whose cited court orders are all procedural. This is the reading's `procedural` flag of row
        250, carried on `SourceMeta.procedural`;
     2. then items whose cited court orders are all interim, or that cite no court order (S1 only);
     3. then the rest: items citing a judgment or a final order.

     Within each class, oldest first, which is the item's place in the history. So the latest and the decisive orders
     are kept longest, as the backlog asks.
   - **What is recorded.** `checks.shortened` is the number of items left out, and `checks.words` the kept words after
     the fit. The labels of left-out items are not counted as cited, so `citations[].cited` stays true to the text
     shown.
   - **Why this does not relax the check.** Every sentence shown passed the unchanged check. Leaving out a sentence that
     passed is what "orders left out" already does for sources. The reader is told (decision 5).
   - **The withheld rules count only removals by the checks.** A summary withheld today is still withheld; a left-out
     sentence is not "removed".
   - *Alternatives:*
     - **cut at the limit in part order** (rejected): it would drop "Directions to the State" first, the part an
       officer most needs;
     - **shorten order summaries' reasons too** (rejected for now): every measured order summary is far under 187 at
       version 4, and every source of an order summary has the same form, so the class order says nothing;
     - **drop the whole history part** (rejected): one sentence at a time loses least.

5. **A reply still over the ceiling after the fit is stored as a withheld version (`too_long`), not as a failure.**
   - `check_parts` sets `withheld = "too_long"`. The version is stored like any withheld one: empty text, the model's
     reply kept unseen in `response`, `checks.withheld` and `model_info.withheld` `too_long`, audited `summary.written`
     with outcome `withheld`.
   - **Why.** At temperature 0 a retry returns the same reply. A withheld version stops the retries until the case's
     sources, the model or the prompt version change, which is exactly when a new reply could differ: `gather` skips an
     unchanged subject, and a person's request on it is answered at once. The portal shows the existing withheld text.
   - **Retired.** `cited_writing.TooLong`, the `too_long` branch of `ai_writer.family_of` and the family's mention in
     the `ai_writer` docstring. Case 017702's open `source_failures` row is resolved by the next store
     (`summaries.write` already calls `source_failures.resolve` after storing).
   - Data health's `withheld_24h` counts these.
   - *Alternative:* keep the failure and its back-off (rejected: a daily model call that gives the same answer, and a
     "will try again" message that is not true).

6. **The reader is told when the history was shortened.**
   - `summary_out` returns `shortened: int`, read from `checks.shortened`; it is 0 for versions without the key.
   - `SummaryVersionOut` gains `shortened: int = 0`.
   - **The portal** (`SummaryBlock.tsx`, `VersionBody`) shows a note under the parts, before the removal block, when
     `shortened > 0`. It uses the removal block's look, with `role="note"` and `data-ui="summary-shortened"`.
     - title: `ASLMS Left Out ${num(n)} ${n === 1 ? "Sentence" : "Sentences"} on Earlier Orders`;
     - text: "The summary is kept to its length. Every order is on the Orders tab.";
     - on the case tab, a link to the Orders tab, as the withheld version has.
     - The strings go in `lib/messages.ts`, beside `removedTitle`.
   - *Alternative:* put the line into `removed_note` (rejected: the portal reads a count from that line, and it says the
     sentences failed the checks, which these did not).

### C. Precedent notes get row 329's source corrections

7. **`precedent_notes.check_field` tidies marks first, then supplements, with the same limits as summaries.**
   - **The order:**
     1. `answer_checks.tidy_marks(value)`. Readable groups (`[s2]`, `[S2, S3]`) become `[S2][S3]`. Unreadable brackets
        (`[S2-S3]`, `[S2: p. 4]`) are removed, and their own words are kept in the sentence;
     2. `limit_sentences`;
     3. `check_citations`;
     4. `answer_checks.check(..., supplement=K.SUPPLEMENT_MAX)`.
   - **Which sources can be added.** Every source of an entry comes from the same order, so an added source is always "a
     given source of the same order", as the owner asked.
   - **What stays as it is:**
     - **`withhold_first` stays true.** The holding's first sentence is the direct holding (decision 10 of
       `precedent-notes`), and the owner changed the rule for summaries only;
     - **never for an uncited sentence, and never for an outcome word.** The outcome stays on the model's own sources,
       and every source carries the reading's one rule-read outcome;
     - a misspelt name that no source holds is still removed.
   - **Recorded per field** in the entry's `checks`:
     - `marks_removed`: unreadable brackets removed;
     - `supplemented`;
     - `sources_added`;
     - `added`: the distinct labels added in that field, for the trace.
   - `sum_checks` adds the three counts to the version's totals. The added marks are in the field's text (`with_added`),
     so `precedent_render` shows them as ordinary source chips, and quotes found in an added source are highlighted as
     today.
   - **One constant.** `answer_check_rules.SUPPLEMENT_MAX = 2`; `summaries.SUPPLEMENT_MAX` refers to it.
     `K.CHECKS_VERSION` stays 1.

8. **Precedent prompt version 2: name every source a name, date or number comes from; spell names as the source does.**
   - `PRECEDENT_PROMPT_VERSION = 2`.
   - **Rule 6 becomes:** "End every sentence with the markers of every source it uses, such as [S2] or [S2][S5],
     including each source that a name, date or number in it comes from. Write each marker as S and one number in
     square brackets, never a range or a page."
   - **Rule 8 becomes:** "No fact from outside the sources; write every name exactly as the source spells it; no advice
     and no opinion."
   - This mirrors decision 9 of row 329. The second sentence of rule 6 aims at the marks `tidy_marks` must otherwise
     remove.
   - **Effect.** No stored note changes; notes are written only on request and are switched off. Verification 7 measures
     the change before the owner's B4.

### D. Records

9. **Records, and no migration.**
   - **The decisions log** gets an entry. It includes the correction to the 21 Dec deploy entry: the reply stopped
     at 985 tokens under the limit, 341 words in 13 sentences. History is not edited.
   - **Dated "Changed by row 330 (date)" lines, appended:**
     - `docs/design/similar-and-summaries.md`, decision 14: prompt version 4, the length counted after the checks, the
       history fit, `too_long` withheld;
     - `docs/design/similar-and-summaries.md`, decision 16: `too_long` as a withheld reason;
     - `docs/design/summaries-no-court-wait.md`, decision 11: default 1500;
     - `docs/design/precedent-notes.md`, decisions 10 and 11: prompt version 2, `tidy_marks`, supplement.
   - **`docs/operations.md`:**
     - section 33: `shortened`, `words`, `too_long` withheld and no longer retried, prompt version 4, the 1500 default
       and the deploy;
     - section 32: the precedent checks' new counts and prompt version 2.
   - **`docs/schema/schema.md`:** the clauses under "Data".
   - **The API reference:** the `shortened` field on the summary version, regenerated with
     `backend/tools/export_openapi.py` and `npm run gen:api`.
   - **The Word guides** (Software Documentation 6.5 and 6.11, Hosting Guide 6.10 and 6.11): the scribe adds them to a
     guides backlog row.
   - `CLAUDE.md`'s current-focus line is the scribe's.
   - **No** table, column, enum, endpoint, permission, error code, job or Compose change. No new setting; one default
     changes (decision 2).

## Data
No table, column, type or reference code is added or changed, and there is **no migration**.

`docs/schema/schema.md`, the `case_summaries` paragraph, gains this clause after the row 329 clause:

> From row 330 (prompt version 4), the length is counted on the kept sentences after the checks. When they are over the
> word limit by more than a quarter, a case summary leaves out history items (never the last; procedural orders first,
> then interim, then the rest, oldest first in each); `checks.shortened` counts them and `checks.words` holds the kept
> words. A reply still over is stored as a withheld version with `checks.withheld` `too_long` (it is no longer a
> `source_failures` row).

The `precedent_note_entries` paragraph's `checks` description becomes: "per field `answer_checks` counts plus
`over_limit`; from row 330 also `marks_removed`, `supplemented`, `sources_added` and `added` (the labels ASLMS added
because they hold a quoted name, date or number the cited sources lacked; at most two a sentence, never for an
uncited sentence or an outcome word)". The version's summed `checks` gain the three counts. This is JSON, so there is
no schema change.

## Services
- **`services/summaries.py`**
  - `SUMMARY_PROMPT_VERSION = 4` and the prompt lines of decision 1.
  - `CASE_PART_ITEMS["history"] = (0, 6)`.
  - `SUPPLEMENT_MAX = K.SUPPLEMENT_MAX`.
  - The `getattr` fallback of `summary_num_predict` is 1500.
  - `write` passes `shorten=("history",)` for a case summary.
  - `summary_out` returns `shortened`.
  - The docstring names `too_long` as a withheld reason.
- **`services/cited_writing.py`**
  - `check_parts(..., shorten: tuple[str, ...] = ())` and `write_checked(..., shorten=())`. The raw-reply count and
    `TooLong` are removed.
  - The kept-word count after the checks.
  - `fit_history(kept_items, items, metas, ceiling, shorten) -> (kept_items, shortened)`, pure (decision 4).
  - `withheld = "too_long"` when still over (decision 5).
  - `checks.shortened` and `checks.words`.
  - `SourceMeta.procedural: bool | None = None`.
  - `TooLong` is dropped from `__all__`.
- **`services/summary_sources.py`**
  - `_meta` sets `procedural=bool(row.procedural)` for a court order.
  - The `budget_chars` fallback is 1500.
  - Nothing else changes; citations do not carry the flag.
- **`services/ai_writer.py`**: `family_of` loses the `TooLong` branch, and the docstring's failure list loses
  `too_long`.
- **`core/config.py`**: `summary_num_predict` default 1500, with the comment naming this design. `.env.example` says
  1500.
- **`services/answer_check_rules.py`**: `SUPPLEMENT_MAX = 2`.
- **`services/precedent_notes.py`**
  - `PRECEDENT_PROMPT_VERSION = 2` and rules 6 and 8 (decision 8).
  - `check_field` as decision 7.
  - `sum_checks` with the three counts.
  - The module docstring.
- **`services/answer_checks.py`**: no change. Its docstring's "summaries only" line for `supplement` becomes "summaries
  and precedent notes".
- **Audit.** No new action. `summary.written` already carries `checks` (now with `shortened`, `words` and a `too_long`
  withheld reason). `precedent_note.written` already carries the version's summed counts.

## API
- **One additive response field, `shortened: int` (default 0), on `SummaryVersionOut`.** It is returned by:
  - `GET /cases/{ref}/summary` and `POST /cases/{ref}/summary/request` (inside `summary`);
  - `GET /cases/{ref}/summary/versions/{version_id}`;
  - `GET /cases/{ref}/orders/{order_id}/summary`, `POST /cases/{ref}/orders/{order_id}/summary/request` and
    `GET /cases/{ref}/orders/{order_id}/summary/versions/{version_id}`. It is always 0 for an order summary.
- **Access is unchanged** on all of them:
  - the case page's read guard (`visibility.require_visible`, 404 otherwise);
  - for an order, also `Permission.DOCUMENTS_VIEW` and the order's PDF openable;
  - then `Permission.ASSISTANT_USE` (the router's `use`).
- `GET .../summary/versions` (`SummaryVersionBriefOut.checks`, a free dict) now shows `shortened`, `words` and a
  `too_long` withheld reason. There is no schema change.
- The precedent-note endpoints (`/assistant/precedent-notes*`, `Permission.ASSISTANT_USE`, the officer's own notes
  only) are unchanged. The new counts sit inside existing free `checks` dicts.
- The API reference entry for `SummaryVersionOut` (`api/apidocs/`) describes `shortened`. The published reference and
  `frontend/src/lib/api/schema.d.ts` are regenerated.
- No endpoint, permission or error code is added or changed.

## Jobs
- **The `ai-writer` loop:** no schedule, kind, lane or priority change.
  - A `too_long` reply is a withheld version and is counted `withheld`. It is no longer `failed` and is never put on
    the back-off.
  - The background rewrite of withheld versions under older prompt versions (decision 1) runs once and stops; nothing
    loops.
- **The precedent runner:** no change beyond the checks.

## Tests
Unit (`tests/unit/test_similar_and_summaries.py`):
- `test_prompt_version_4_lines`:
  - the version is 4;
  - the case history line holds "one short sentence for each order that decided something or directed someone to
    act, at most 6";
  - the directions line holds "a listing or a hearing date is not a direction";
  - rule 10 of both prompts holds "at most 25 words in a sentence";
  - the order prompt's directions line is unchanged.
- `test_case_schema_history_at_most_6`: `case_schema` gives history `maxItems` 6 and directions 10; the order schema
  is unchanged.
- `test_num_predict_default_and_budget` (updated):
  - the default is 1500, `.env.example` says 1500, and `budget_chars` is still 36,000 for both prompts;
  - a second case: with `SUMMARY_NUM_PREDICT=1000` the budget is also 36,000.
- `test_length_counted_after_checks`: a reply of 340 words whose removed sentences leave 290 is written, not withheld,
  with `checks.words` 290.
- `test_fit_order_procedural_interim_then_rest`:
  - sources S2 to S7 are procedural, interim and final in a known pattern, and the reply is 360 words;
  - the left-out items are exactly the procedural-only ones, oldest first, then the interim-only ones, oldest first;
  - the last history item stays, `shortened` equals the count, and `words` ≤ 312.
- `test_fit_never_touches_other_parts`: about, position and directions items stay whatever their sources, and so does
  the last history item.
- `test_fit_labels_not_cited_after_leaving_out`: a label cited only by a left-out item has `cited` false in the
  citations.
- `test_order_summary_not_shortened`: an order reply over 187 kept words is withheld `too_long`, with `shortened` 0.
- `test_too_long_after_fit_withheld`: still over after every eligible item is left out gives `withheld` `too_long` and
  empty parts. It replaces `test_too_long_reply_refused`.
- `test_withheld_by_checks_not_shortened`: a reply withheld by "more than half removed" keeps that reason, and the fit
  does not run.
- `test_measured_shape_017702_written`:
  - a masked fixture of the measured shape: 16 sources (one final order as 4 passages), 13 sentences, 341 words, every
    history item on an interim order;
  - the reply is written;
  - `shortened` is the smallest number that brings the words to ≤ 312, and the latest history item is kept.
- `test_family_of_has_no_too_long`: `cited_writing` has no `TooLong`, and `ai_writer.family_of` never answers
  `too_long`.
- `test_summary_out_shortened`: 0 for a version without the key, and n for `checks.shortened` n.

Unit (`tests/unit/test_precedent_notes.py`):
- `test_precedent_prompt_version_2_lines`: version 2; rule 6 holds "every source" and "never a range or a page"; rule
  8 holds "exactly as the source spells it".
- `test_check_field_supplements_a_name`:
  - a reasoning field whose first sentence cites S1 for a party name only S3 holds is kept with `[S1][S3]`;
  - the counts are `supplemented` 1, `sources_added` 1 and `added` `["S3"]`;
  - the holding's first-sentence rule is unchanged.
- `test_check_field_tidies_marks`:
  - `[S2-S3]` alone is removed and counted in `marks_removed`, and the sentence is removed as `uncited`;
  - `[S2][S3-S4]` keeps `[S2]` with no junk left in the text;
  - `[S2, S3]` reads as two marks.
- `test_check_field_never_supplements_uncited_or_outcome`: an unmarked sentence naming a party is removed as
  `uncited`; "dismissed", unsupported by its own sources, is removed as `outcome`.
- `test_check_field_misspelt_name_removed`.
- `test_sum_checks_new_counts`.

Unit (`tests/unit/test_answer_checks.py`): `test_supplement_max_shared`: `summaries.SUPPLEMENT_MAX` and the value
precedent notes use are both `K.SUPPLEMENT_MAX`. Every Case Assistant check test is kept, unchanged.

Database (`tests/db/test_summaries.py`, `summary_support.py`):
- `test_too_long_stored_as_withheld_version`:
  - a `FakeOllama` reply over the ceiling with no history to leave out is stored as a withheld version, with
    `checks.withheld` and `model_info.withheld` `too_long`;
  - no `source_failures` row; any request is `done`;
  - the writer's next turn skips the subject, and a person's POST answers `withheld` at once.
- `test_open_too_long_failure_resolved`: an open `ai_summary` row with family `too_long` is resolved when the subject is
  stored.
- `test_shortened_summary_written_and_shown`:
  - a reply over the ceiling whose history cites procedural orders is written;
  - the GET's `summary.shortened` is n;
  - the `summary.written` audit `after.checks.shortened` is n.
- `test_withheld_v3_requeued_under_v4`: decision 12 of row 326 with version 3 in place of version 2.
- **Kept and passing:** every row 326 and row 329 test (the supplement, the trigger, the held queue, sources never
  holding filings or internal records).

Database (`tests/db/test_precedent_notes.py`): `test_entry_written_with_supplemented_source`:
- a scripted connector reply whose reasoning cites the wrong source for a party name gives an entry `written` with
  the reasoning kept;
- the added mark is in the stored text;
- `checks.reasoning.supplemented` is 1, and the version's summed `supplemented` is 1.

API (`tests/db/test_api_summaries.py`): `shortened` is in the case and order GET bodies and the version read (0 by
default), and `docs/api/openapi.json` names it.

Frontend (`src/components/summaries/summaries.test.tsx`):
- the shortened note shows with the singular and plural titles and the Orders link on the case tab;
- it is absent at 0 and on a withheld version.

uicheck gains the state `summary-shortened` at 375, 768, 1024 and 1280 px.

`ruff check` is clean, and `pytest -q`, `npm test` and the uicheck run are green.

## Verification
1. **Suites.** On a clean worktree of `main` after the merge: `ruff check`, `pytest -q`, `npm test`, and the uicheck
   on a private network.
2. **Deploy.**
   - A rebuild only: no migration and no `.env` step (`.env` already says `SUMMARY_NUM_PREDICT=1500`).
   - `docker compose build` from a clean worktree of `main`, then `api worker worker2 scheduler web ai-writer`
     recreated with `--no-deps --force-recreate` and the court-data switch carried.
   - Check `NAPIX_ENABLED` true in api, worker and worker2, `SUMMARIES_ENABLED` true in api and ai-writer, the web
     build ID, and `aslms-backup-1` up.
3. **Case 017702.**
   - Within minutes the writer rewrites the withheld summary at prompt version 4. If it has not, run
     `docker compose exec ai-writer aslms summaries write --case ASLMS/GHC/CASE/2026/017702`.
   - **Record:**
     - the outcome;
     - `checks.words`, `shortened` and removed by reason;
     - `supplemented`;
     - `eval_count` and `done_reason`.
   - **Expected:**
     - written;
     - words ≤ 312 (measured 166);
     - `shortened` 0;
     - `done_reason` `stop`;
     - the `source_failures` row `case:01a11bc1-…` resolved.
4. **Its order summary** (order of 15.10.2026, withheld `no_decision` at version 3) is rewritten at version 4. Record
   the outcome; it measured written, 37 words.
5. **The other summaries** are unchanged (written at versions 2 and 3). At version 4 they measured 4 fewer removed
   sentences and about half the length. Rewriting them is the owner's choice:
   `aslms summaries rewrite --claimed --yes`, 8 subjects, about 2 minutes of model time. Record whether it was run.
6. **A week after the deploy:**
   - `SELECT count(*) FROM source_failures WHERE kind = 'ai_summary' AND error_family = 'too_long' AND resolved_at IS
     NULL` is 0;
   - count the versions with `checks->>'withheld' = 'too_long'` and with `(checks->>'shortened')::int > 0`.
   - Record both. If more than 2% of the week's case summaries are withheld `too_long`, add a follow-up row.
7. **Precedent notes, before the owner's B4.**
   - Repeat owner checklist B2: one entry call on the masked fixture `judgment_parts.txt` with the same issue, at
     precedent prompt version 2.
   - Record whether the reasoning is now kept, and its `supplemented`, `sources_added` and `marks_removed`.
   - A misspelt name or an unsupported outcome is the check working, not a defect.
   - Row 317's B4 (five live notes) then records the new counts with the rest.
8. **The owner's browser check.**
   - Case 017702's AI Summary tab shows a summary with source chips, and its order shows one under What the Order
     Says.
   - The shortened note is seen in the uicheck state `summary-shortened` (no live case is expected to need it).

## Open questions
None. The three choices this note makes are within the options the backlog row lists, or follow from the measurement:
- the prompt and the 1500 default;
- the history fit, never touching About, Where It Stands, Directions or the latest order;
- `too_long` stored as withheld rather than retried.

The owner approves or changes them with the note.

## Deviations
Choices the note left open, made by the developer on 22 Dec 2026 (the smallest option each time):
1. **`checks.words` and `checks.shortened` on withheld versions.** `words` is `null` for a version withheld by the
   checks' rules or `no_decision` (the fit does not run); for `too_long` it holds the kept words that were over (before
   any fit), and `shortened` is 0, since nothing is shown. `summary_out` answers `shortened` 0 for every withheld
   version, so the portal's note never appears on one.
2. **The "last history item"** is the last history item still kept after the checks (an item emptied by the checks is
   not the latest one shown).
3. **Precedent counts on a withheld field.** `supplemented`, `sources_added` and `added` are 0 and `[]` when the field
   is withheld, so they count only sentences that are shown; `marks_removed` is counted either way.
4. **The `precedent_note.written` audit row** lists its counts explicitly, so it gains `marks_removed`, `supplemented`
   and `sources_added` beside `sentences`, `kept`, `removed` and `over_limit` (the note says it "already carries" the
   summed counts).
5. **The portal's strings** sit in `T.assistant` beside `removedTitle` (`shortenedTitle`, `shortenedText`); the note is
   the component `SummaryShortened` in `SummaryBlock.tsx`, drawn before the removal block.
6. **The database test of a supplemented precedent entry** re-cuts the reading's real sources one paragraph to a
   source (a test helper around `precedent_sources.order_sources`), because the short fixture judgment gives one source
   only and a supplement needs a second source of the same order.
