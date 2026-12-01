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
        "10,000 (`total_capped`)." + PAGED,
        READ,
        rule="Returns only cases the caller may open.",
        errors={400: f"bad_q {PLAIN}"},
        response_example=ex.CASE_SEARCH_ANSWER,
    ),
    "GET /cases/search": Op(
        "Search All Cases",
        "One search box over every case held: a CNR, a case number (`WP(C) 4326/2025` or `WP(C)/4326/2025`), an "
        "ASLMS reference number, an id, or words from the parties and advocates. Every match comes back as a "
        "court-public summary with `visible` (whether the caller may open it), the owning department's code, "
        "`in_pool` and `claimable`. `visible_only=true` keeps only the cases the caller may open. The shared case "
        "filters narrow the list." + PAGED,
        READ,
        rule="Rows the caller may not open carry court-public summary data only.",
        errors={400: f"bad_q {PLAIN}"},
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
        "the business and short order texts." + REF + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB,
    ),
    "GET /cases/{ref}/orders": Op(
        "List a Case's Orders",
        "The court orders the court's record lists, newest first, each with its date, whether the PDF is stored "
        "(`download_status`), the document id for the file, and the state of its reading." + REF + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB,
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
        "as printed in the current version of each list." + REF + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB,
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
        "documents only for those who may see them." + REF + PAGED,
        READ,
        rule=VISIBLE,
        errors=TAB,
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
        "`already_fetched` before any guard. Audited." + REF,
        fn("cases.search_court"),
        court="Refused like a court search: 503 `napix_off` or `napix_budget`, 429 `search_limit`.",
        errors={**COURT_GUARD, 404: f"not_found_at_court {PLAIN}", 409: "already_fetched"},
    ),
}
