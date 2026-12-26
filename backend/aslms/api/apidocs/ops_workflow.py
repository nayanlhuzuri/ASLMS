"""Case Movement, Stages and Notes (`workflow`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

READ = fn("cases.view_scope", "cases.view_all")
VISIBLE = (
    "The caller must be able to open the case; an unknown case and one the caller may not open answer 404."
)
REF = " `{ref}` is the case's ASLMS reference number (dash form), id or CNR."
CASE_ERRORS = {400: "bad_field", 404: "not_found"}
FILE_ERRORS = {
    413: "too_large",
    415: "type_not_allowed",
    422: "infected",
    503: "scanner_unavailable",
}

OPS: dict[str, Op] = {
    "GET /workflow/codes": Op(
        "List the Workflow Codes",
        "The codes the workflow screens use, with their labels: note kinds (with whether a person may choose "
        "each), pending actions, stages with their phase, response modes, reasons a case moves, and the note "
        "limits (`note_max_chars`, `attachments_max_files`, `note_drafts_max`).",
        READ,
    ),
    "GET /cases/{ref}/custody": Op(
        "Read a Case's Movement Record",
        "The current task (who has the case now, the pending action, the due date) and every movement in "
        "order, oldest first or newest first with `order=desc`. Remarks are shown only to callers working on the "
        "case and to State-wide readers holding See Private Records Too (`cases.view_private_all`); `remarks_shown` "
        "says which. `q` (2 to 100 characters) keeps the movements whose holder office, holder, designation, reason "
        "or pending action holds every word, or whose start or due date is the day given; the remark is searched "
        "only when `remarks_shown` is true, so a hidden remark never matches. `total_all` is the count without `q` "
        "(null without it)." + REF,
        READ,
        rule=VISIBLE,
        errors={400: "bad_field bad_q", 404: "not_found"},
    ),
    "GET /custody/recipients": Op(
        "List Where a Case May Be Sent",
        "Without `department`: the departments a case may be sent to. With it: that department's officers (one "
        "row per membership, with the person's `user_id`; State-wide user types left out) and `units`, the "
        "active offices inside the department.",
        fn("cases.view_scope"),
        errors={400: "bad_field"},
    ),
    "POST /cases/{ref}/custody/send": Op(
        "Send a Case",
        "Sends the case to an officer of any department (`to_membership`) with a remark, a pending action "
        "and an optional due date, and optionally records a stage (needs Set the Stage, `stages.set`). The sender's "
        "drafts become permanent notes (`finalised_notes`). The receiver is alerted. Audited; joins the timeline."
        + REF,
        fn("cases.view_scope"),
        rule="Only the officer who has the case sends it, needing no function; a case with an office alone "
        "is sent by a holder of Send Cases Held by an Office (`custody.move`) who controls that office (403 `not_in_control`). "
        + VISIBLE,
        errors={
            400: "bad_field bad_target bad_due_date",
            403: "not_in_control forbidden",
            404: "not_found",
            409: "case_closed not_owned unchanged",
        },
        request_example={
            "to_membership": "0190f7a2-0000-7000-8000-0000000000b2",
            "pending_action": "parawise_comments",
            "due_date": "2026-12-01",
            "remark": "Please send the parawise comments before the next date.",
            "stage": None,
        },
    ),
    "POST /cases/{ref}/custody/recall": Op(
        "Recall a Case",
        "Calls the case back from whoever has it, with a remark; the caller then has it with "
        "Examine pending. The person who had it is told. Audited; joins the timeline." + REF,
        fn("cases.view_scope", "cases.view_all"),
        rule="Needs Recall Cases (`custody.recall`, 403 `function_missing`) in a membership of the owning "
        "department (403 `not_owner_department`). " + VISIBLE,
        errors={
            400: "bad_field",
            403: "function_missing not_owner_department",
            404: "not_found",
            409: "case_closed not_owned unchanged",
        },
    ),
    "POST /cases/{ref}/close": Op(
        "Close a Case",
        "Closes a claimed case the court has disposed of, with the reason. The case comes to rest with the "
        "owning department's office with nothing pending, the remark becomes a note everyone who can open the "
        "case can read, and the drafts of the person who had it become permanent. Nothing is deleted. `visible` is false when "
        "the caller can no longer open the case. Audited." + REF,
        fn("cases.close"),
        rule="The officer of the owning department who has the case, the department's head wherever the case "
        "is, or the Super Administrator (403 `not_closer`). " + VISIBLE,
        errors={
            400: "bad_field",
            403: "function_missing not_closer",
            404: "not_found",
            409: "not_owned already_closed not_disposed transfer_open concurrent_change",
        },
    ),
    "POST /cases/{ref}/reopen": Op(
        "Reopen a Closed Case",
        "Reopens a closed case with the reason. The case goes to the department's office with Examine pending "
        "and the department is alerted. Audited." + REF,
        fn("cases.reopen"),
        rule="A membership of the owning department holding the function, or the Super Administrator for any "
        "case (403 `not_reopener`). " + VISIBLE,
        errors={400: "bad_field", 403: "function_missing not_reopener", 404: "not_found", 409: "not_closed"},
    ),
    "GET /custody/summary": Op(
        "Summarise Who Has the Cases",
        "Counts only, for each department the caller tracks: cases with someone, due soon and overdue, by the department of the person who has them "
        "department and by holding office or officer.",
        fn("custody.track"),
        rule="Only departments where the caller holds the function (403 `forbidden`).",
        errors={403: "forbidden"},
    ),
    "GET /custody/held": Op(
        "List Cases With Me",
        "Cases with the caller (`scope=me`, the default), with the caller's offices (`office`), or owned by "
        "a department the caller tracks (`owned`), ordered by due date then by how long they have been there. "
        "Only cases the caller may open. `sort` (`due`, `since`, `case_no`, `next_hearing`) with `dir` (`asc` or `desc`) orders the "
        "list; a key outside these answers 400 `bad_sort`. Paging with `limit` and `offset`.",
        READ,
        rule="`scope=owned` needs Track Pending Cases (`custody.track`) in the department (403 `forbidden`).",
        errors={400: "bad_field bad_sort", 403: "forbidden"},
    ),
    "GET /custody/sent": Op(
        "List Cases I Sent",
        "The movements the caller made (sends and recalls), newest first, each with the case summary and "
        "`visible` (whether the caller can still open the case; the sender usually loses sight of a case sent "
        "on). `still_out` keeps only cases not yet back. The shared case filters narrow the list. `sort` (`sent`, "
        "`case_no`, `due`) with `dir` (`asc` or `desc`) orders it; a key outside these answers 400 `bad_sort`. "
        "Paging with `limit` and `offset`.",
        READ,
        errors={400: "bad_field bad_sort"},
    ),
    "GET /cases/{ref}/stages": Op(
        "Read a Case's Stages",
        "The current stage, the history newest first, and the gaps (main-phase stages never recorded)." + REF,
        READ,
        rule=VISIBLE,
        errors=CASE_ERRORS,
    ),
    "POST /cases/{ref}/stages": Op(
        "Set a Case's Stage",
        "Records the stage of a claimed case the caller works on, with the response mode and an optional "
        "remark. Any stage may be chosen; the order is guided, not enforced. Audited; joins the timeline."
        + REF,
        fn("stages.set"),
        rule="The caller must work on the case (403 `not_working_on_case`). " + VISIBLE,
        errors={
            400: "bad_field",
            403: "not_working_on_case forbidden",
            404: "not_found",
            409: "not_owned unchanged case_closed",
        },
    ),
    "GET /cases/{ref}/notes": Op(
        "List a Case's Notes",
        "The case's notes in order, each passed through the note visibility rule (case-wide, shared with "
        "counsel, or private to an office), with their attachments, links and corrections. Notes are never "
        "edited or deleted; a correction is a new note that supersedes the earlier one. Drafts are never listed "
        "here. `dir` is `asc` (oldest first, the default) or `desc`. `q` (2 to 100 characters) keeps the notes "
        "whose body, kind, author or reference holds every word, or written on the day given; only notes the "
        "caller may read are searched or counted, and `total_all` is the count without `q` (null without it)."
        + REF,
        READ,
        rule=VISIBLE,
        errors={400: "bad_field bad_q bad_sort", 404: "not_found"},
    ),
    "POST /cases/{ref}/notes": Op(
        "Add a Note",
        "Writes a note on the case as `multipart/form-data`: `kind`, `body`, `visibility` (`case_scope`, "
        "`counsel_shared` or `private_to_office`, chosen every time), optionally `supersedes` (the note it "
        "corrects, keeping its kind and visibility), `files` with their `file_doc_types`, and `document_refs` "
        "linking existing documents. The person who has the case writes a draft, which becomes permanent when the case "
        "moves (links to case documents only, no attached files); anyone else working on the case writes a permanent "
        "note. Attached files are checked and scanned before anything is written. Notes are never sent to SourceTrace. "
        "Audited; joins the timeline." + REF,
        fn("notes.add"),
        rule="The caller must work on the case (403 `not_working_on_case`); only the author or the department's "
        "nodal officer may correct a note (403 `not_author`). " + VISIBLE,
        errors={
            400: "bad_field",
            403: "not_working_on_case not_author forbidden",
            404: "not_found",
            409: "already_superseded too_many_drafts concurrent_change duplicate",
            **FILE_ERRORS,
        },
        request_example={
            "kind": "general",
            "body": "Parawise comments received from the district office; draft reply under preparation.",
            "visibility": "case_scope",
            "supersedes": None,
            "document_refs": [],
        },
    ),
    "GET /cases/{ref}/notes/drafts": Op(
        "List My Drafts on a Case",
        "The caller's own drafts on the case. Nobody else sees them, State-wide readers included." + REF,
        fn("notes.add"),
        rule=VISIBLE,
        errors=CASE_ERRORS,
    ),
    "PATCH /notes/drafts/{draft}": Op(
        "Edit My Draft",
        "Changes the caller's own draft while the case is with the caller's membership. Once the case has moved "
        "the draft is a permanent note (409 `draft_finalised`). Anyone else's draft answers 404.",
        fn("notes.add"),
        errors={400: "bad_field", 404: "not_found", 409: "draft_finalised"},
    ),
    "DELETE /notes/drafts/{draft}": Op(
        "Delete My Draft",
        "Deletes the caller's own draft while the case is with the caller's membership: the only deletion in a "
        "case's records. Anyone else's draft answers 404.",
        fn("notes.add"),
        errors={404: "not_found", 409: "draft_finalised"},
    ),
    "GET /notes/{note}": Op(
        "Read a Note",
        "One note by id or reference number (dash form), with its attachments, links and corrections.",
        READ,
        rule="A note the caller may not see answers 404.",
        errors={404: "not_found"},
    ),
}
