"""Cases (`cases`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, Op, fn
from aslms.api.apidocs import examples as ex

READ = fn("cases.view_scope", "cases.view_all")
VISIBLE = (
    "Only a case the caller may open answers: one of the caller's department's cases, assigned to the caller or "
    "their unit, with the caller now, or any case for See All Cases (`cases.view_all`). An unknown case and a "
    "case the caller may not open both answer 404 with the same message."
)
REF = " `{ref}` is the case's ASLMS reference number (slash or dash form), its id or its CNR."
PAGED = " Paging with `limit` and `offset`; `total` counts every item."
TAB = {404: PLAIN}
# design list-search, round 4: a tab's search and order
TAB_SEARCH = {400: "bad_q bad_sort", 404: PLAIN}
TAB_Q = (
    " `q` (2 to 100 characters) keeps the rows where every word is in a column the tab shows, or dated on a day "
    "given as a date; it applies after the visibility rule, and `total_all` is the count without it (null "
    "without `q`)."
)
COURT_GUARD = {
    400: "bad_input",
    429: "search_limit",
    502: "napix_unavailable",
    503: "napix_off napix_budget napix_busy",
    504: "napix_timeout",
}

OPS: dict[str, Op] = {
    "GET /cases": Op(
        "List My Visible Cases",
        "The cases the caller may open: the work list of officers, directorate users, standing counsel and "
        "State-wide readers. `q` is optional (a CNR, a case number, an ASLMS reference number or words from the "
        "parties and advocates; `field` narrows what it is matched against); the shared case filters, "
        "`case_state` (`active`, `disposed` or `all`) and `owner` narrow the list. `total` is counted up to "
        "10,000 (`total_capped`). `sort` (`relevance` with words, `next_hearing`, `case_no`, `year`) with `dir` "
        "(`asc` or `desc`) orders the list; without it the best match first with words, else the next hearing. A "
        "key outside these (or `relevance` without words) answers 400 `bad_sort`." + PAGED,
        READ,
        rule="Returns only cases the caller may open.",
        errors={400: f"bad_q bad_sort {PLAIN}"},
        response_example=ex.CASE_SEARCH_ANSWER,
    ),
    "GET /cases/search": Op(
        "Search All Cases",
        "One search box over every case held: a CNR, a case number (`WP(C) 4326/2025` or `WP(C)/4326/2025`), an "
        "ASLMS reference number, an id, or words from the parties and advocates. Every match comes back as a "
        "court-public summary with `visible` (whether the caller may open it), the owning department's code, "
        "`in_pool` and `claimable`. `visible_only=true` keeps only the cases the caller may open. The shared case "
        "filters narrow the list. `sort` (`relevance` with words, `next_hearing`, `case_no`, `year`) with `dir` "
        "(`asc` or `desc`) orders it; without it the best match first with words, else the next hearing. A key "
        "outside these (or `relevance` without words) answers 400 `bad_sort`." + PAGED,
        READ,
        rule="Rows the caller may not open carry court-public summary data only.",
        errors={400: f"bad_q bad_sort {PLAIN}"},
        response_example=ex.CASE_SEARCH_ANSWER,
    ),
    "GET /cases/{ref}": Op(
        "Read a Case",
        "Everything held about the case: court identity and status, classification, place, the parties and "
        "advocates, acts, lower courts, applications and other court lists, the owning department and watchers, "
        "the current task (who has the case, the pending action and due date), the stage, `access_basis` (why the "
        "caller may open it), `claimable`, the record's fetch state, the counts of each tab, the actions the "
        "caller may take, the next hearing and the closure." + REF,
        READ,
        rule=VISIBLE,
        errors=TAB,
        response_example={
            "id": ex.CASE_ID,
            "ref_no": ex.REF_NO,
            "identity": {
                "cnr": None,
                "case_no_text": ex.CASE_NO,
                "reg_year": 2026,
                "filing_date": "2026-03-02",
            },
            "status": {"status": "pending", "next_hearing_date": "2026-12-02", "next_purpose": "For Orders"},
            "court": {"est_code": "GAHC01", "name": "Gauhati High Court"},
            "parties": [
                {
                    "role": "petitioner",
                    "party_no": 1,
                    "name": "Petitioner A",
                    "address": None,
                    "has_legal_heir": None,
                    "is_current": True,
                },
                {
                    "role": "respondent",
                    "party_no": 1,
                    "name": "The State of Assam",
                    "address": None,
                    "has_legal_heir": None,
                    "is_current": True,
                },
            ],
            "ownership": {"primary": None, "watchers": []},
            "access_basis": ["owner"],
            "claimable": False,
            "dossier_status": "fetched",
            "next_hearing": {"date": "2026-12-02", "basis": "court", "approximate": False},
        },
    ),
    "GET /cases/{ref}/parties": Op(
        "List a Case's Parties and Advocates",
        "The parties on each side, in court order, and the advocates with their counsel codes, current and "
        "earlier." + REF,
        READ,
        rule=VISIBLE,
        errors=TAB,
    ),
    "GET /cases/{ref}/hearings": Op(
        "List a Case's Hearings",
        "The case's hearing history from the court, newest first: business date, purpose, bench, next date and "
        "the business and short order texts. The business text comes from the court's Show Business record of a "
        "new hearing: `business_state` says where ASLMS's asking stands (`given`, `waiting` with the next ask on "
        "`business_next_ask_on`, `not_given` once the court recorded nothing by day 14, or null for a hearing never "
        "asked). `dir` is `desc` (newest first, the default) or `asc`. `q` matches "
        "the purpose, bench, judge designation, list type, business and short order texts, and the hearing, "
        "business and next dates." + TAB_Q + REF + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB_SEARCH,
    ),
    "GET /cases/{ref}/orders": Op(
        "List a Case's Orders",
        "The court orders the court's record lists, newest first, each with its date, whether the PDF is stored "
        "(`download_status`), the document id for the file, and the state of its reading. `sort` (`date`, the "
        "default, or `order_no`) with `dir` (`asc` or `desc`) orders the list. `q` matches the order number, kind, "
        "details, judge and order date, never the PDF's text." + TAB_Q + REF + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB_SEARCH,
    ),
    "GET /cases/{ref}/orders/{order_id}/sections": Op(
        "Read What an Order Says",
        "The parts of a court order as read from its stored text by rules (no AI and no court call), each with "
        "its page and position, the PDF's fingerprint and the reader's version. An order not read yet, or with no "
        "text layer, answers 404 `no_reading` with `text_status` and `reading_state`. Not audited." + REF,
        READ,
        rule="Also needs See Documents (`documents.view`) and leave to open the order's PDF; otherwise 404. "
        + VISIBLE,
        errors={403: PLAIN, 404: f"no_reading {PLAIN}"},
    ),
    "GET /cases/{ref}/listings": Op(
        "List a Case's Cause-List Entries",
        "Every cause-list entry of the case, newest first: date, list type, court number, bench and item number, "
        "as printed in the current version of each list. `dir` is `desc` (newest first, the default) or `asc`. "
        "`q` matches the bench, list type, court number, item number, section, remarks and list date."
        + TAB_Q
        + REF
        + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB_SEARCH,
    ),
    "GET /cases/{ref}/links": Op(
        "List a Case's Linked Cases",
        "Cases the court links to this one (connected, tagged or earlier cases) and the court duplicates and "
        "merges ASLMS recorded, with whether the caller may open each." + REF,
        READ,
        rule=VISIBLE,
        errors=TAB,
    ),
    "GET /cases/{ref}/links/graph": Op(
        "Read a Case's Link Graph",
        "The linked cases as a graph of nodes and edges, `depth` 1 to 3 steps from the case. Cases the caller may "
        "not open appear with court-public data only." + REF,
        READ,
        rule=VISIBLE,
        errors=TAB,
    ),
    "GET /cases/{ref}/timeline": Op(
        "Read a Case's Timeline",
        "Court and ownership events, newest first, with notes, documents, movements, stages and alerts as "
        "their own items. Other departments' recommendations appear only for See All Cases (`cases.view_all`); private notes and "
        "documents only for those who may see them. No other order. `q` matches the event's label and date only, "
        "never its details. Every change of the case's next hearing date is a `next_hearing_changed` item with the "
        "old and new date, where the change came from (`source`), the person (`actor_name`) and the reason given."
        + TAB_Q
        + REF
        + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB_SEARCH,
        response_example={
            "items": [
                {
                    "type": "next_hearing_changed",
                    "label": "Next hearing date changed",
                    "icon_key": None,
                    "occurred_at": "2026-11-21T11:40:00+05:30",
                    "actor_name": "Officer A",
                    "payload": {
                        "from_date": "2026-12-02",
                        "to_date": "2026-12-09",
                        "from_basis": "order",
                        "to_basis": "manual",
                        "from_corrected": False,
                        "to_corrected": True,
                        "source": "correction",
                        "next_date_id": "0190f7a2-0000-7000-8000-0000000000d1",
                        "ref_no": "ASLMS/DEPT-X/NXT/2026/000012",
                        "order_id": "0190f7a2-0000-7000-8000-0000000000d2",
                        "order_no": "4",
                        "order_date": "2026-11-18",
                        "office_code": "DEPT-X",
                        "reason": "The order says three weeks, not two.",
                    },
                }
            ],
            "total": 1,
            "total_all": None,
        },
    ),
    "POST /cases/search-court": Op(
        "Search the Court",
        "Searches the High Court's records through NAPIX by one of five kinds: `cnr` (the case record is fetched "
        "and stored), `case_number` or `filing` (every row is stored and the asked row's record fetched), `party` "
        "or `advocate` (rows stored, records fetched on demand with `POST /cases/{ref}/fetch-court`; an advocate "
        "search stores the first new cases now and the rest in the background, or none beyond a cap: "
        "`court_cases`, `queued`, `not_stored`). Rows the court gives that cannot be matched to a case type are "
        "in `unmatched`. Audited.",
        fn("cases.search_court"),
        court="A CNR, case-number or filing search that the ASLMS database answers is answered from held data "
        '(`source: "local"`, `calls: 0`) before any guard, and is not counted. Otherwise it is refused when '
        "court collection is switched off (503 `napix_off`), when the hourly allowance is below its floor (503 "
        "`napix_budget`) or when the caller has used their court searches for the hour (429 `search_limit`, with "
        "`retry_after`).",
        errors=COURT_GUARD,
        request_example={"kind": "case_number", "case_type": "WP(C)", "reg_no": 1234, "reg_year": 2026},
        response_example=ex.COURT_SEARCH_ANSWER,
    ),
    "POST /cases/{ref}/fetch-court": Op(
        "Fetch a Case's Record From the Court",
        "Fetches and stores the court record of a case that has none yet; a provisional case (no CNR yet) is "
        "first found at the court by its number, and the CNR always comes from the court. The caller need not be "
        "able to open the case: the call only fills court data. A case that already has its record answers 409 "
        "`already_fetched` before any guard. A case entered by hand and not yet linked by its holder with This Is "
        "Our Case answers 409 `manual_entry` before any guard: its typed number is never resolved to a court record "
        "by this call. A District Court case is fetched by its CNR through the District Court gateway; a court "
        "with no court gateway (a forum), or a District Court case without a CNR, answers 400 `bad_input` before "
        "any guard. Audited." + REF,
        fn("cases.search_court"),
        court="Refused like a court search, against the hourly allowance of the case's own court family (High "
        "Court or District Court): 503 `napix_off` or `napix_budget`, 429 `search_limit`.",
        errors={**COURT_GUARD, 404: f"not_found_at_court {PLAIN}", 409: "already_fetched manual_entry"},
    ),
    # design data-collection-redesign, round 4 (decisions 50-56): Update From the Court on the case
    "POST /cases/{ref}/update-from-court": Op(
        "Update a Case From the Court",
        "Queues the case's details, then every order PDF it lacks, at once and ahead of other work, with the caller "
        "as the person behind the calls; ASLMS's worker makes the calls, so the answer comes at once (202) with the "
        "request's id. A PDF already stored is never fetched again, and an order the court marked not available "
        "is asked again only through Fetch Order. A case whose update still runs answers 200 with that request and "
        "`already_running: true`, writing nothing. When the court's hourly allowance is used up the work still "
        "waits in the queue and `resumes_at` says when it runs. A merged case answers 409 `merged` with the "
        "surviving case's `ref_no`; a case with no court reference 409 `no_reference`, a case entered by hand and "
        "not linked to a court record 409 `manual_entry`. The request is shown in Data Collection's Requests as "
        "Updated From the Case Page. Audited." + REF,
        fn("cases.update_from_court"),
        rule=VISIBLE,
        errors={403: "forbidden", 404: "not_found", 409: "merged no_reference manual_entry"},
        response_example={
            "request_id": "01930c8e-4b7a-7c3e-9f00-2a1b3c4d5e6f",
            "already_running": False,
            "window_remaining": 812,
            "limit_used_up": False,
            "resumes_at": None,
            "family": "hc",
        },
    ),
    "POST /cases/{ref}/orders/{order_id}/fetch": Op(
        "Fetch One Order PDF of a Case",
        "Queues the PDF of one order of the case at once, ahead of other work, with the caller as the person "
        "behind the call (Fetch Order; Try Again for an order the court marked not available, which is first set "
        "back to waiting). An order still being fetched answers 200 with that request and `already_running: "
        "true`. An order that is not of this case answers 404 `not_found`; a stored PDF 409 `already_stored`; a "
        "case with no CNR 409 `no_reference`. Audited." + REF,
        fn("cases.update_from_court"),
        rule=VISIBLE,
        errors={403: "forbidden", 404: "not_found", 409: "already_stored no_reference"},
    ),
    "GET /cases/{ref}/court-update": Op(
        "Read the Progress of a Case Update",
        "The case's latest Update From the Court of the last hour, or the case-page request `request_id` (an "
        "update or a Fetch Order of this case): the items by state (`waiting`, `waiting_retry`, `fetching`, "
        "`done`, `not_found`, `failed`), whether it has finished (nothing waits ready or is being fetched), the "
        "case-details step, the order PDFs stored of the court's orders with those waiting, failed and not "
        "available, when the details were last fetched, and the court's hourly allowance of the case's court "
        "family. `request_id` is null when there is no update of the last hour. A `request_id` that is not a "
        "case-page request of this case answers 404 `not_found`." + REF,
        fn("cases.update_from_court"),
        rule=VISIBLE,
        errors={403: "forbidden", 404: "not_found"},
    ),
}

# design similar-and-summaries: Similar Cases and the AI summaries of a case and of its judgments and final orders
ASSIST = "Also needs Use the Case Assistant (`assistant.use`). "
ORDER_RULE = (
    ASSIST
    + "For an order, also See Documents (`documents.view`) and leave to open the order's PDF, as for What an "
    "Order Says; otherwise 404. "
)
SUMMARY_ERRORS = {403: PLAIN, 404: f"not_found not_summarised {PLAIN}"}
LABEL = (
    ' Every summary is labelled "AI Summary: Check Against the Orders" (an order\'s: "… the Order"); each sentence '
    "cites its source and the page it rests on, and sentences whose quotes, dates, numbers, case numbers, names or "
    "outcomes are not found in the cited orders are removed and counted. When a case summary is still too long, "
    "ASLMS leaves out sentences of its history on earlier orders (never the latest order's, and never what the case "
    "is about, where it stands or the directions) and counts them in `shortened`; a summary still too long is "
    "withheld."
)
SUMMARY_STATE = (
    " `state` is `none`, `writing` (queued: a request waits or the case is claimed), `current`, `refreshing` (the "
    "orders changed, or the version was withheld under an earlier prompt version, and a new version is being "
    "written), `out_of_date` (the same and nothing waits), `withheld` (no supported summary could be written under "
    "the current prompt version) or `paused` (summaries switched off; stored versions stay readable). An order "
    "still being read when a summary is written is listed as left out with the reason `not_read_yet`; once that "
    "order is past the wait (`SUMMARY_WAIT_HOURS`) and still has no reading, the same entry is answered `no_text` "
    "(the stored version is not changed)."
)
OPS.update(
    {
        "GET /cases/{ref}/similar": Op(
            "List Similar Cases",
            "Up to ten cases nearest to this case by meaning, from the court orders and case details ASLMS holds "
            "(no court call and no AI writing): the case itself, merged cases and every case linked to it are left "
            "out, and an interlocutory application is shown as its main case. Each item gives court-public facts "
            "(case number, type, category, status, disposal, the outcome read by rule), the similarity, the "
            "matching order passage and whether the caller may open the case; never an owner, department, "
            "movement record, stage, recommendation or next hearing, and the ASLMS reference number only when the "
            "caller may open the case. `state` is `ready`, `off`, `building` or `no_vector`. Not audited."
            + REF,
            READ,
            rule=ASSIST + VISIBLE,
            errors={403: PLAIN, 404: PLAIN},
        ),
        "GET /cases/{ref}/similar/{case_id}/passage": Op(
            "Read a Similar Case's Matching Passage",
            "The stored text of the page holding a Similar Cases item's matching order passage, with the passage "
            "as offsets on the page, and `text_changed` when the order's text changed since it was indexed. Court "
            "text, never AI text. Not audited." + REF,
            READ,
            rule=ASSIST + "404 unless `case_id` is in this case's current Similar Cases. " + VISIBLE,
            errors={403: PLAIN, 404: f"not_found {PLAIN}"},
        ),
        "GET /cases/{ref}/summary": Op(
            "Read a Case's AI Summary",
            "The case's AI summary written by the local model from its court record only (the case details and "
            "the court orders' text; never filings, notes, the movement record, remarks, department documents or drafts), "
            "under fixed headings, with its citations, what was left out and why, the number of versions and any "
            "request waiting." + SUMMARY_STATE + LABEL + " Not audited." + REF,
            READ,
            rule=ASSIST + VISIBLE,
            errors={403: PLAIN, 404: PLAIN},
        ),
        "POST /cases/{ref}/summary/request": Op(
            "Request a Case's AI Summary",
            "Asks for the case's summary to be written or refreshed, as the portal does when a person opens a "
            "summary that is not current. A current summary is answered at once and nothing is queued; an open "
            "request is returned as it is. Refused with 409 `summaries_off` while summaries are switched off and "
            "429 `too_many_requests` above the hourly limit per person. Audited when a request is made."
            + REF,
            READ,
            rule=ASSIST + VISIBLE,
            errors={403: PLAIN, 404: PLAIN, 409: "summaries_off", 429: "too_many_requests"},
        ),
        "GET /cases/{ref}/summary/versions": Op(
            "List a Case's AI Summary Versions",
            "Every version of the case's summary, newest first: when it was written, by which model and prompt "
            "version, why (`claimed`, `new_order`, `source_changed`, `requested`, `rewrite`), its outcome, the "
            "orders given and the checks' counts. Versions are never deleted. Not audited." + REF,
            READ,
            rule=ASSIST + VISIBLE,
            errors={403: PLAIN, 404: PLAIN},
        ),
        "GET /cases/{ref}/summary/versions/{version_id}": Op(
            "Read One Version of a Case's AI Summary",
            "One version of the case's summary in full, as the current one is shown."
            + LABEL
            + " Not audited."
            + REF,
            READ,
            rule=ASSIST + "404 unless the version is this case's. " + VISIBLE,
            errors={403: PLAIN, 404: f"not_found {PLAIN}"},
        ),
        "GET /cases/{ref}/summary/versions/{version_id}/sources/{label}/passage": Op(
            "Read the Passage Behind a Summary Citation",
            "The stored text of the page a court-order citation of a summary version rests on, with the passage "
            "as offsets on the page; with `ref` (a sentence's position in the version, from 0) the paragraph that "
            "backs that sentence is highlighted. `text_changed` when the order's text changed since. Not audited."
            + REF,
            READ,
            rule=ASSIST + "404 unless `label` is a court-order citation of that version. " + VISIBLE,
            errors={403: PLAIN, 404: f"not_found {PLAIN}"},
        ),
        "GET /cases/{ref}/orders/{order_id}/summary": Op(
            "Read an Order's AI Summary",
            "The short AI summary of a judgment or final order, for What an Order Says: what the court decided, "
            "the main reasons and the directions to the State, from the order's text and the case details only. "
            "An interim order answers 404 `not_summarised`." + SUMMARY_STATE + LABEL + " Not audited." + REF,
            READ,
            rule=ORDER_RULE + VISIBLE,
            errors=SUMMARY_ERRORS,
        ),
        "POST /cases/{ref}/orders/{order_id}/summary/request": Op(
            "Request an Order's AI Summary",
            "Asks for a judgment's or final order's summary to be written or refreshed. A current summary is "
            "answered at once; an open request is returned as it is. 409 `summaries_off` while switched off, 429 "
            "`too_many_requests` above the hourly limit, 404 `not_summarised` for an interim order. Audited when a "
            "request is made." + REF,
            READ,
            rule=ORDER_RULE + VISIBLE,
            errors={**SUMMARY_ERRORS, 409: "summaries_off", 429: "too_many_requests"},
        ),
        "GET /cases/{ref}/orders/{order_id}/summary/versions": Op(
            "List an Order's AI Summary Versions",
            "Every version of an order's summary, newest first, with its time, model, prompt version, reason, "
            "outcome and the checks' counts. Not audited." + REF,
            READ,
            rule=ORDER_RULE + VISIBLE,
            errors=SUMMARY_ERRORS,
        ),
        "GET /cases/{ref}/orders/{order_id}/summary/versions/{version_id}": Op(
            "Read One Version of an Order's AI Summary",
            "One version of an order's summary in full." + LABEL + " Not audited." + REF,
            READ,
            rule=ORDER_RULE + "404 unless the version is this order's. " + VISIBLE,
            errors=SUMMARY_ERRORS,
        ),
        "GET /cases/{ref}/orders/{order_id}/summary/versions/{version_id}/sources/{label}/passage": Op(
            "Read the Passage Behind an Order Summary Citation",
            "The stored text of the page a citation of an order summary's version rests on, with the passage as "
            "offsets; with `ref` the paragraph backing that sentence is highlighted. Not audited." + REF,
            READ,
            rule=ORDER_RULE + "404 unless `label` is a court-order citation of that version. " + VISIBLE,
            errors=SUMMARY_ERRORS,
        ),
    }
)
