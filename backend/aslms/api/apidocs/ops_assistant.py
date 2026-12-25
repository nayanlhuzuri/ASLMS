"""Case Assistant (`assistant`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn
from aslms.api.apidocs import examples as ex

USE = fn("assistant.use")
OWN = "Conversations are private: no operation reads another person's conversations, whoever asks."
NOT_FOUND = "An unknown item and one the caller may not see both answer 404 `not_found`."
PRECEDENT_OWN = (
    "Precedent notes are private: only the officer who asked reads a note; anyone else, the Super Administrator "
    "included, gets 404 `not_found`."
)

OPS: dict[str, Op] = {
    "GET /assistant/status": Op(
        "Read the Case Assistant's State",
        "The answering mode (`preview`, `sourcetrace` or `ollama`), its state (`not_implemented` while "
        "SourceTrace is chosen and no connector exists), the banner, the limits with the caller's questions in "
        "the last hour, the scopes, and in local-model mode the model's readiness (reading it may start loading "
        "the model) and the internal-records switch, and the precedent notes' state, cap, queue and the caller's own "
        "count for today.",
        USE,
    ),
    "GET /assistant/filter-choices": Op(
        "List the Assistant's Filter Choices",
        "The acts and cited judgments the filters of My Cases and All Court Orders pick from: court-public "
        "values read from court orders, the same for every Case Assistant user; never notes, remarks, internal "
        "documents or drafts. For an act `value` is the key the filter takes and `label` its most common printed "
        "name; for a citation `value` is the citation as stored and `detail` its most common printed case name. "
        "Matched on `q`, most named first. `ready` is false, with no items, while the list is being built. Not "
        "audited.",
        USE,
    ),
    "POST /assistant/ask": Op(
        "Ask the Case Assistant",
        "Asks a question in one of four scopes: `case` (one case the caller may open; court orders of linked "
        "cases too with `include_related`), `my_cases` (the caller's own cases), `research` (every court order, "
        "and the court filings the caller may see) or `my_work` (the caller's own work from the existing "
        "screens' lists, the count and rows written by the server, the local model only choosing the list). "
        "`filters` (acts, judgments, dates and others) apply to `my_cases` and `research` only. Each answer cites "
        "its sources by page and excerpt; sentences the server cannot match to a source are removed. Court orders "
        "are court-public; court filings follow the document visibility; case notes and internal documents are "
        "never sent to SourceTrace, and the local model reads one case's internal records only after the switch "
        "is turned on for that conversation. A failure of the answering service is still a 200, with "
        "`answer.outcome` `failed` and `answer.error`. Refused before anything is stored: 503 `assistant_off`; "
        "422 `scope_mismatch`, `scope_unavailable` or `bad_question`; 404 for a case or conversation the caller "
        "may not see; 409 `question_in_flight` (one unanswered question per person) or `conversation_full`; 429 "
        "`assistant_limit`. In local-model mode also 503 `assistant_loading`, `assistant_unavailable` or "
        "`assistant_busy` (with `Retry-After`), none stored or counted. Audited without the text.",
        USE,
        rule=OWN + " " + NOT_FOUND,
        errors={
            400: "filters_not_allowed filters_unavailable bad_filter",
            404: "not_found",
            409: "question_in_flight conversation_full",
            422: "scope_mismatch scope_unavailable bad_question",
            429: "assistant_limit",
            503: "assistant_off assistant_loading assistant_unavailable assistant_busy",
        },
        request_example={
            "question": "What did the court direct the respondents to file, and by when?",
            "scope": "case",
            "case": ex.REF_NO,
            "conversation_id": None,
            "include_related": True,
            "filters": None,
        },
        response_example={
            "conversation": {
                "id": "0190f7a2-0000-7000-8000-0000000000f1",
                "scope": "case",
                "case": {"id": ex.CASE_ID, "ref_no": ex.REF_NO, "case_no_text": ex.CASE_NO},
                "title": "What did the court direct the respondents to file",
                "created_at": "2026-11-21T10:00:00+05:30",
                "message_count": 2,
            },
            "question": {
                "id": "0190f7a2-0000-7000-8000-0000000000f2",
                "role": "user",
                "created_at": "2026-11-21T10:00:00+05:30",
                "content": "What did the court direct the respondents to file, and by when?",
                "citations": [],
            },
            "answer": {
                "id": "0190f7a2-0000-7000-8000-0000000000f3",
                "role": "assistant",
                "created_at": "2026-11-21T10:00:08+05:30",
                "content": "The court directed the respondents to file their affidavit within three weeks [S1].",
                "mode": "ollama",
                "outcome": "answered",
                "citations": [],
            },
        },
    ),
    "POST /assistant/internal-records": Op(
        "Include a Case's Internal Records",
        "Turns on Include This Case's Internal Records for the caller's own case conversation (`case` and "
        "`conversation_id`), or for a new empty one. From then on that conversation's questions also read the "
        "case's notes, movement record with remarks, pending actions and department documents the caller may "
        "open on the case page (never drafts, never another case's). It cannot be turned off: a court-only "
        "conversation is a new conversation. Repeating it changes nothing. No model call. Audited (ids only).",
        USE,
        rule="Local-model mode only (422 `internal_unavailable`); needs See the Office's Cases (`cases.view_scope`) or View "
        "All Cases (403 `internal_not_permitted`); 422 `no_internal_records` when the caller can open none. "
        + OWN
        + " "
        + NOT_FOUND,
        errors={
            403: "internal_not_permitted",
            404: "not_found",
            422: "internal_unavailable scope_mismatch no_internal_records",
        },
    ),
    "GET /assistant/conversations": Op(
        "List My Assistant Conversations",
        "The caller's own conversations, newest first, narrowed by `scope` and `case`; case conversations of "
        "cases the caller can no longer open are left out. `q` (2 to 100 characters) keeps those whose title or "
        "case number or CNR holds every word, or whose latest message is on a date given as one; `total_all` is "
        "the count without `q`. `sort` (`last_message`, `started`, `title`) with `dir` orders them (another key "
        "400 `bad_sort`). Paging with `limit` and `offset`.",
        USE,
        rule=OWN,
        errors={400: "bad_q bad_sort", 404: "not_found"},
    ),
    "GET /assistant/conversations/{conversation_id}": Op(
        "Read an Assistant Conversation",
        "One of the caller's conversations with its messages, oldest first (the latest `limit` before the "
        "message `before`). Court-filing citations are checked again against the caller's current document "
        "visibility: one that no longer passes shows as unavailable and hides its answer's text. Writes nothing.",
        USE,
        rule=OWN + " A case conversation whose case the caller can no longer open answers 404.",
        errors={404: "not_found"},
    ),
    "GET /assistant/messages/{message_id}/sources/{label}/passage": Op(
        "Read the Passage Behind a Source",
        "For a court-order source of the caller's own answer: the stored text of its page with the passage and "
        "the matched quotes marked by position, and `text_changed` when the order's text has changed since. "
        "Court-public text; not audited.",
        USE,
        rule=OWN + " 404 for another person's message, a source that is not a court order, or an order no "
        "longer held.",
        errors={404: "not_found"},
    ),
    "POST /assistant/similar-cases": Op(
        "Find Cases Like This",
        "Up to ten cases matching a description (10 to 2,000 characters), found by meaning against every case and "
        "by words and meaning against every court order, the two lists merged per case; with the All Court Orders "
        "filters only the order search is used. Each item gives court-public facts, the best matching order "
        "passage and whether the caller may open the case (the ASLMS reference number only then). When the "
        "description cannot be read by meaning, words alone are used (`retrieval.kind` `words_only`). Counted in "
        "the hourly question limit (429 `assistant_limit`). No AI writes anything. Audited without the "
        "description's text; `search_id` lets the caller open the listed orders through the court-order view.",
        USE,
        errors={
            400: "filters_not_allowed filters_unavailable bad_filter",
            422: "bad_question",
            429: "assistant_limit",
            503: "similar_unavailable",
        },
    ),
    "GET /assistant/court-orders/{order_id}": Op(
        "Read a Cited Court Order",
        "The court's public record of a cited order: the order (number, date, kind, judge) and the case's "
        "court-public facts, whoever owns the case. Never the owner, movement record, stage, notes, documents or "
        "the ASLMS reference number. Audited.",
        USE,
        rule="404 unless the order is a court record the Case Assistant reads and the caller's own answer "
        "(`message`) cites it, the order's case is in the current Similar Cases of a case the caller may open "
        "(`similar_of`), the caller's own Find Cases Like This (`search`) lists the order, or a version of the "
        "caller's own precedent note (`precedent_version`) cites it. `precedent_version` is given in place of "
        "`message`, never with it (400 `bad_anchor`).",
        errors={400: "bad_anchor", 404: "not_found"},
    ),
    "GET /assistant/court-orders/{order_id}/file": Op(
        "Download a Cited Court Order's PDF",
        "The cited order's PDF from ASLMS's store, with the same rule as the court-order view (`inline` for "
        "PDF only). Audited.",
        USE,
        rule="404 unless the caller's own answer (`message`) cites the order, the `similar_of` or `search` "
        "anchor of the court-order view lists it, or a version of the caller's own precedent note "
        "(`precedent_version`) cites it.",
        errors={400: "bad_request inline_not_supported bad_anchor", 404: "not_found", 500: "file_missing"},
    ),
    # design precedent-notes, "API"
    "POST /assistant/precedent-notes": Op(
        "Ask for a Precedent Note",
        "Stores the officer's issue (3 to 300 characters) with its filters (judgments and final orders by "
        "default, interim orders only when asked; substantive orders only, always) and the number of cases (1 to "
        "`PRECEDENT_NOTE_CASES`), and queues its first version. The local model then writes one entry per court "
        "order found, in the background, from that order's own text; every sentence is checked against the "
        "order and ASLMS puts the note together by year and outcome. The portal reads the note while it is "
        "written. Court information only: never notes, remarks, internal documents or drafts. Audited without "
        "the issue's text.",
        USE,
        rule=PRECEDENT_OWN,
        errors={
            400: "bad_issue bad_filter",
            409: "precedent_in_progress",
            429: "precedent_limit",
            503: "precedent_off precedent_busy",
        },
        request_example={
            "issue": "regularisation of contractual teachers after ten years of service",
            "filters": {"forms": ["judgment", "final"], "against_state": True},
            "cases": 12,
        },
    ),
    "GET /assistant/precedent-notes": Op(
        "List My Precedent Notes",
        "The caller's own precedent notes, newest activity first, with the latest version's state, whether it "
        "stopped early and how many entries were written. Paged by `cursor`. Not audited.",
        USE,
        rule=PRECEDENT_OWN,
        errors={400: "precedent_error"},
    ),
    "GET /assistant/precedent-notes/{note_id}": Op(
        "Read a Precedent Note",
        "One of the caller's notes: the version asked for (`version`; default the latest finished, else the "
        "latest) with its id (the court-record view's `precedent_version`), state, queue position and progress, "
        "and the note put together by ASLMS: the AI label "
        "and heading, the entries grouped by year then outcome (each heading from held data, the checked holding, "
        "reasoning and directions with note-wide citation numbers, and the outcome and directions read by rule), "
        "the orders read and left out, the citations with page and passage, `text_changed` when an order's text "
        "has changed since, the versions, and the copy texts for Copy to Note. Not audited.",
        USE,
        rule=PRECEDENT_OWN,
        errors={404: "not_found"},
    ),
    "POST /assistant/precedent-notes/{note_id}/versions": Op(
        "Write a Precedent Note Again",
        "Queues the next version of one of the caller's notes with the same issue, filters and number of cases, "
        "the current settings, model and prompt. Every earlier version is kept. Audited without the issue's "
        "text.",
        USE,
        rule=PRECEDENT_OWN,
        errors={
            404: "not_found",
            409: "precedent_in_progress",
            429: "precedent_limit",
            503: "precedent_off precedent_busy",
        },
    ),
    "GET /assistant/precedent-notes/{note_id}/versions/{version}/citations/{k}/passage": Op(
        "Read the Passage Behind a Precedent Citation",
        "For citation `k` of a version of the caller's own note: the stored text of the cited page with the "
        "passage and the matched quotes marked by position, and `text_changed` when the order's text has changed "
        "since. Court-public text; not audited.",
        USE,
        rule=PRECEDENT_OWN,
        errors={404: "not_found"},
    ),
}
