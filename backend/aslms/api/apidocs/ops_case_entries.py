"""Cases Entered by Hand (`case-entries`): the lookup, save and claim, Edit Entry, Update After Hearing, Ask the
Holding Department, the case chain (design `manual-case-entry`, round 3) and This Is Our Case / Not Our Case for a
court record found later (round 4), and bulk entry from an Excel sheet (round 6)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

ENTER = fn("cases.enter")
BULK = fn("cases.enter_bulk")
IMPORT_SIGHT = (
    "An import is read only by the holders of Enter Cases From a Sheet in its department and by the Super "
    "Administrator (404 otherwise)."
)
IMPORT_WRITE = (
    "The acting membership is in the import's department and holds both Enter Cases From a Sheet and Enter Cases "
    "(`cases.enter`): each row applied is a claim made as Enter a Case makes it."
)
READ = fn("cases.view_scope", "cases.view_all")
REF = " `{ref}` is the case's ASLMS reference number (slash or dash form), its id or its CNR."
HOLDER = (
    "The holder rule: the officer the case is with, or an officer of the department that holds the case "
    "(primary ownership), with the function in that membership."
)
SIGHT = "The case must be one the caller may open (404 otherwise)."

OPS: dict[str, Op] = {
    "POST /case-entries/lookup": Op(
        "Look Up a Case Before Entering It",
        "Checks whether a case is already known before it is entered by hand, by CNR (High Court seats and Assam "
        "district courts only; the CNR must begin with the court's code, 400 `cnr_court_mismatch`) or by case type, "
        "number and year (a registration or a filing number). ASLMS's own records are checked first: a case "
        "holding the CNR or the number in that court, or another open entry with the typed CNR, answers "
        "`already_held` (your department holds it), `held_elsewhere` (with the holding department, its ASLMS "
        "number and the office the case is with, never the record) or `found` (an unclaimed court record, shown "
        "with the department's recommendation band). A court ASLMS cannot check answers `not_covered`. Otherwise "
        "one court search is made: `found` (with `candidates` when the court lists several cases), `not_found`, or "
        "`unavailable` with its `reason` when the court could not be checked. The answer's `lookup_id` is used to "
        "save within `ENTRY_LOOKUP_TTL_MINUTES`. Never creates a case.",
        ENTER,
        court="ASLMS's own records answer first with no court call. The same person's identical court search of "
        "the last `ENTRY_LOOKUP_TTL_MINUTES` that found nothing is reused. A refusal (court collection switched "
        "off, the court family's hourly allowance below its floor, the person's hourly searches used, every court "
        "request slot busy) or a court failure is the `unavailable` outcome with `reason` napix_off, napix_budget, "
        "search_limit, napix_busy, timeout or gateway, never an error.",
        refusal_is_outcome=True,
        errors={400: "bad_field cnr_court_mismatch no_case_types office_required", 403: "forbidden"},
        request_example={
            "court_id": "0190a1b2-0000-7000-8000-000000000001",
            "case_type_id": "0190a1b2-0000-7000-8000-000000000044",
            "number": 49,
            "year": 2023,
            "number_kind": "registration",
        },
    ),
    "POST /case-entries": Op(
        "Enter a Case and Claim It",
        "Saves the case after a lookup by the same person that is not expired (409 `lookup_expired`) or used (409 "
        "`lookup_used`), with the same court and number. With `confirm` true the court record the lookup found "
        "(`candidate_cnr` when it found several) is claimed for the department; otherwise a case entered by hand "
        "is made, with no CNR, the number as typed and an ASLMS number on the court's code, and claimed. The "
        "duplicate check runs again under a lock: 409 `held_elsewhere` or `already_held`. The claim is the "
        "officer's own act for their department, and the case starts with them unless Assign Now names a unit or "
        "officer (which needs Assign Cases, `cases.allot`). Audited.",
        ENTER,
        errors={
            400: "bad_values bad_field office_required",
            403: "forbidden",
            409: "held_elsewhere already_held lookup_expired lookup_used already_claimed",
        },
    ),
    "GET /case-entries/subject-groups": Op(
        "List the Subject Groups for an Entry",
        "The active Insights subject groups a case entered by hand may be placed in, each with its id and label "
        "only, in the groups' own order, for the Subject and Grouping field of Enter a Case and Edit Entry. An "
        "empty list when no group is active. The codes, descriptions, counts and inactive groups stay with the "
        "Insights Groups administration.",
        ENTER,
        errors={403: "forbidden"},
    ),
    "POST /case-entries/ask-holder": Op(
        "Ask the Holding Department",
        "Sends an alert with the remark (10 to 500 characters) to the administrators of the department that holds "
        "the case and to the officer the case is with, asking them to suggest the case to the asker's department "
        "or to transfer it. Named by the `lookup_id` of the asker's own lookup that answered `held_elsewhere`, "
        "never by a case id. Moves nothing; once a day per case and department. Audited.",
        ENTER,
        rule="The lookup must be the caller's own, within `ENTRY_LOOKUP_TTL_MINUTES`, with the outcome "
        "`held_elsewhere` for the acting department (the lookup's, unless `office_code` names it), and the case "
        "still held by another department. Any other lookup, or an id that is not one, gets the same answer, 409 "
        "`lookup_expired`, so the route reveals nothing about a case.",
        errors={
            400: "bad_field office_required",
            403: "forbidden",
            409: "lookup_expired",
        },
    ),
    "GET /cases/{ref}/entry": Op(
        "Read a Case's Entry",
        "The record of a case entered by hand: its state (`manual`, or `court` once linked to the court record), "
        "how it was entered, by whom, the current values and every version with what changed and why. 404 when the "
        "case was not entered by hand." + REF,
        READ,
        rule=SIGHT,
        errors={404: "not_found"},
    ),
    "PATCH /cases/{ref}/entry": Op(
        "Edit a Case's Entry",
        "Changes the entry's values with a reason of 5 to 500 characters, as a new version; the case's details "
        "follow for a case entered by hand. On a case linked to the court record only our side, the subject and "
        "the Insights group change (409 `court_field`). Changing the court or number runs the duplicate check "
        "again (409 `held_elsewhere` or `already_held`); the ASLMS number never changes. Audited." + REF,
        ENTER,
        rule=HOLDER,
        errors={
            400: "bad_values bad_field",
            403: "not_holder forbidden",
            404: "not_found",
            409: "court_field held_elsewhere already_held",
        },
    ),
    "POST /cases/{ref}/hearing-update": Op(
        "Update After Hearing",
        "Records what happened at a hearing of a case entered by hand: the hearing date (by default the next "
        "hearing date once it has passed), what happened, the outcome, and the next date and purpose, or No Date "
        "Given with a reason, or for a disposal the decision date and nature. The next date replaces the earlier "
        "one and a disposal changes the case's status. Only for cases entered by hand (409 `not_manual`); the "
        "court's record updates the others. Answers the case brief. Audited." + REF,
        fn("next_dates.review"),
        rule=HOLDER,
        errors={
            400: "bad_field bad_values",
            403: "not_holder forbidden",
            404: "not_found",
            409: "not_manual already_recorded already_entered",
        },
    ),
    "POST /cases/{ref}/entry/matches/{match_id}/confirm": Op(
        "This Is Our Case",
        "Confirms that a court record found later (by the daily re-check or by the court data ASLMS collects) is "
        "this case entered by hand. With no court case held for that CNR the case takes the CNR; with one held "
        "that no department has ever claimed and that holds no portal record, that court case is merged into this "
        "one (`result` `merged_court_row`); in both the ASLMS number, notes, the movement trail and documents stay, and "
        "the court's record is fetched through the queue, after which the case is linked and the court's fields "
        "replace the typed ones (the typed values stay in the entry's versions). When another department holds the "
        "court case, or it holds portal records, nothing moves: `result` `held_elsewhere`, and the pair is listed "
        "in Possible Duplicates. Ownership never changes. No court call here: the queue fetches the record in the "
        "court family's allowance. Audited." + REF,
        ENTER,
        rule=HOLDER,
        errors={
            400: "bad_field office_required",
            403: "not_holder forbidden",
            404: "not_found",
            409: "decided not_manual",
        },
    ),
    "POST /cases/{ref}/entry/matches/{match_id}/reject": Op(
        "Not Our Case",
        "Marks a court record found later as not this case, with a remark of 3 to 500 characters. That CNR is never "
        "proposed again for this case, the court case it names returns to the pool (if no department holds it) and "
        "the daily re-check goes on. Audited." + REF,
        ENTER,
        rule=HOLDER,
        errors={
            400: "bad_field office_required",
            403: "not_holder forbidden",
            404: "not_found",
            409: "decided",
        },
        request_example={"remark": "A different land case of the same number in another year."},
    ),
    "GET /cases/{ref}/chain": Op(
        "Read a Case's Chain",
        "The earlier and later stages of the same dispute (an appeal, revision, review, writ, transfer or "
        "execution) through active links, in court order. A linked case the caller may not open is shown by its "
        "court, number and ASLMS number only, with no case id." + REF,
        READ,
        rule=SIGHT,
        errors={404: "not_found"},
    ),
    "GET /cases/{ref}/chain/suggestions": Op(
        "Suggest Earlier Stages of a Case",
        "The court's lower-court details of the case, each matched against the cases the caller's departments "
        "hold: `link` with the matching case, `enter` with the court and number filled in when the court is a High "
        "Court seat or an Assam district court and no held case matches, otherwise `none`." + REF,
        READ,
        rule=SIGHT,
        errors={404: "not_found"},
    ),
    "POST /cases/{ref}/chain": Op(
        "Link Two Stages of a Case",
        "Links the case to another case as its earlier or later stage, with a relation and an optional note. "
        "No case is linked to itself, the chain never goes round in a circle (409 `cycle`) and a pair is linked "
        "once (409 `exists`). Audited." + REF,
        ENTER,
        rule="The caller must be able to open both cases, and the acting department must hold at least one of "
        "them (403 `not_holder`).",
        errors={
            400: "bad_field office_required",
            403: "not_holder forbidden",
            404: "not_found",
            409: "cycle exists",
        },
    ),
    "POST /cases/{ref}/chain/{link_id}/end": Op(
        "End a Link Between Stages",
        "Ends a link with a reason of 5 to 300 characters; the link is kept and shown no more. A link is ended "
        "once (409 `already_ended`). Audited." + REF,
        ENTER,
        rule="As for linking: sight of the case, and the acting department holds one of the two cases.",
        errors={
            400: "bad_field office_required",
            403: "not_holder forbidden",
            404: "not_found",
            409: "already_ended",
        },
    ),
    "GET /case-entries/imports": Op(
        "List the Sheets of Cases",
        "The sheets of cases checked for the caller's departments, newest first, each with its file name, size and "
        "SHA-256 (the workbook itself is never kept), its status (`checked`, `looking_up`, `ready`, `applied` or "
        "`abandoned` after 7 days without an apply), the rows by state and the plan's fingerprint. Paged by `limit` "
        "(1 to 200) and `offset`.",
        BULK,
        rule="Every department's sheets for the Super Administrator; otherwise those of the departments where the "
        "caller holds the function.",
        errors={403: "forbidden"},
    ),
    "GET /case-entries/imports/template": Op(
        "Download the Case Sheet Template",
        "The Excel template for entering cases from a sheet: the Cases sheet with the header row (Court, Case Type, "
        "Number, Year, Filing Number?, Number as Printed, CNR, the parties and our side, the dates, the subject and "
        "Insights group, and the advocates), How to Fill with what each column takes, and the active courts with "
        "their codes. It holds no case.",
        BULK,
        errors={403: "forbidden"},
    ),
    "POST /case-entries/imports": Op(
        "Check a Sheet of Cases",
        "Step 1 of entering cases from a sheet (multipart, the `.xlsx` in `file`, optional `office_code`). The "
        "sheet must be `CASE_IMPORT_MAX_BYTES` or less (413 `too_large`) and is scanned by the virus scanner before "
        "it is read (422 `infected`, audited; 503 `scanner_unavailable`); it is read in memory and never stored. A "
        "file that is not a workbook, has no header row naming Court and Case Type, or holds more than "
        "`CASE_IMPORT_MAX_ROWS` rows is refused with 400 `bad_file`. Every row is checked with no court call: the "
        "minimum (a CNR, or the case type, number and year), the court and case type, repeats inside the sheet, "
        "and the cases ASLMS already holds (held by another department, by your own, or an unclaimed court "
        "record). Answers the import with its rows by state and fingerprint. Audited.",
        BULK,
        rule=IMPORT_WRITE,
        errors={
            400: "bad_file office_required bad_field",
            403: "forbidden",
            413: "too_large",
            422: "infected",
            503: "scanner_unavailable",
        },
    ),
    "GET /case-entries/imports/{import_id}": Op(
        "Review a Sheet of Cases",
        "The sheet's status, counts and fingerprint, how many court lookups still wait, how many rows have one "
        "court record found (`exact_matches`), and its rows, paged (`limit` 1 to 500, `offset`) and filtered by "
        "`state` (repeat the parameter). Each row shows what was typed and its problems; a found row shows the "
        "court record beside it only while no department holds it, or the court records found when there are "
        "several (enter those one by one); a held row shows only the holding department and its ASLMS number "
        "(and the case id when your own department holds it); an applied row names the case it became.",
        BULK,
        rule=IMPORT_SIGHT,
        errors={400: "bad_filter", 403: "forbidden", 404: "not_found"},
    ),
    "POST /case-entries/imports/{import_id}/lookups": Op(
        "Check the Court Records of a Sheet",
        "Step 2: queues one court lookup for every row that passed the check and needs one, as the person who "
        "checked the sheet, at most `CASE_IMPORT_LOOKUPS_PER_HOUR_HC` High Court and "
        "`CASE_IMPORT_LOOKUPS_PER_HOUR_DC` District Court lookups an hour (`hours` says how many hours they take); "
        "the worker runs them in each court family's own allowance, and they do not count against the person's "
        "hourly searches. With court collection switched off nothing is queued: those rows answer `unavailable` at "
        "once and are entered by hand at apply. Once per sheet, and again only while the sheet is ready with rows "
        "that wait again for a lookup (409 `not_checked` otherwise). No court call is made by this request. Audited.",
        BULK,
        rule=IMPORT_SIGHT + " " + IMPORT_WRITE,
        errors={400: "office_required bad_field", 403: "forbidden", 404: "not_found", 409: "not_checked"},
    ),
    "POST /case-entries/imports/{import_id}/apply": Op(
        "Apply a Sheet of Cases",
        "Step 3: the rows are read again against ASLMS's records and the plan's fingerprint must equal `expect` "
        "(409 `fingerprint_changed` with the new `fingerprint`, nothing saved; review the sheet again). Rows still "
        "waiting for their court lookup refuse the apply (409 `lookups_pending`, with the refreshed rows kept so "
        "Check the Court Records can queue them). Then, in one transaction, each "
        "row is entered as Enter a Case enters it: a found court record named in `confirm` (or every row with one "
        "court record for `all_exact`) is confirmed and claimed; a row not found, not checked or of a court ASLMS "
        "cannot check is entered by hand and claimed; a found record not ticked is skipped; a case held by another "
        "department is never claimed. Every claim is the caller's own for the department (an `ownership.claim` and "
        "a `case_entry.created` audit row per row); one `case_import.applied` row records the counts. A row refused "
        "at its save (held meanwhile) is skipped with its reason.",
        BULK,
        rule=IMPORT_SIGHT + " " + IMPORT_WRITE,
        errors={
            400: "bad_rows office_required bad_field",
            403: "forbidden",
            404: "not_found",
            409: "fingerprint_changed lookups_pending already_applied abandoned",
        },
        request_example={"expect": "3f9a1c0b7d2e", "confirm": "all_exact"},
    ),
}
