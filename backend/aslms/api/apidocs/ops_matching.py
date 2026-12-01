"""Department Mapping and Scoring (`matching`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, Op, fn

RULE_SCOPE = "Only rules of offices inside the caller's offices are visible and may be changed; any other rule answers 404."
CODE_SCOPE = (
    RULE_SCOPE[:-1] + ", except the generic State codes, which every holder of the function may read."
)
RESCORE = (
    " Each save starts one rescore of the recommendations; nothing is ever assigned to a department by it."
)
WRITE_ERRORS = {400: PLAIN, 403: PLAIN, 404: PLAIN, 409: PLAIN}
TOGGLE_ERRORS = {403: PLAIN, 404: PLAIN, 409: PLAIN}


def _rule_ops(
    path: str, noun: str, plural: str, function: str, explain: str, scope: str, extra_list: str = ""
):
    """The list, add, change, turn off and turn on operations every mapping rule has."""
    return {
        f"GET {path}": Op(
            f"List the {plural}",
            f"The {plural.lower()} of the offices in the caller's scope. {explain} `office` narrows the list to one "
            f"office; `include_inactive` adds turned-off rules.{extra_list}",
            fn(function),
            rule=scope,
            errors={400: f"bad_q {PLAIN}"} if "`q`" in extra_list else {400: PLAIN},
        ),
        f"POST {path}": Op(
            f"Add a {noun}",
            f"Adds a {noun.lower()} for an office in the caller's scope. Audited.{RESCORE}",
            fn(function),
            rule=scope,
            errors={
                400: f"not_discoverable {PLAIN}" if function == "admin.keywords" else PLAIN,
                403: PLAIN,
                409: PLAIN,
            },
        ),
        f"PATCH {path}/{{rule_id}}": Op(
            f"Change a {noun}",
            f"Changes a {noun.lower()}. Only the fields sent change. Audited.{RESCORE}",
            fn(function),
            rule=scope,
            errors={
                **WRITE_ERRORS,
                400: f"not_discoverable {PLAIN}" if function == "admin.keywords" else PLAIN,
            },
        ),
        f"POST {path}/{{rule_id}}/deactivate": Op(
            f"Turn a {noun} Off",
            f"Turns a {noun.lower()} off; it stays on record and can be turned on again. Audited.{RESCORE}",
            fn(function),
            rule=scope,
            errors=TOGGLE_ERRORS,
        ),
        f"POST {path}/{{rule_id}}/reactivate": Op(
            f"Turn a {noun} On Again",
            f"Turns a turned-off {noun.lower()} on again. Audited.{RESCORE}",
            fn(function),
            rule=scope,
            errors=TOGGLE_ERRORS,
        ),
    }


OPS: dict[str, Op] = {
    "GET /admin/scoring-settings": Op(
        "Read the Scoring Settings",
        "The current State-wide scoring settings: the weight of each matching signal, the strong and possible "
        "recommendation bands, and the version. Read-only for callers without Scoring Weights and Bands (`admin.scoring`).",
        fn("admin.scoring", "admin.counsel_codes", "admin.keywords"),
        errors={403: PLAIN},
    ),
    "PUT /admin/scoring-settings": Op(
        "Save New Scoring Settings",
        "Saves a new version of the weights and bands. The version read must be sent back; a newer save in "
        "between answers 409. Audited. After the save one rescore of every case not yet claimed starts; the "
        "recommendation bands change, but no case is ever assigned to a department automatically.",
        fn("admin.scoring"),
        errors={400: PLAIN, 403: PLAIN, 409: PLAIN},
    ),
    "GET /admin/scoring-settings/history": Op(
        "List Earlier Scoring Settings",
        "Every saved version of the scoring settings, newest first, with who saved it and when.",
        fn("admin.scoring"),
    ),
    "GET /admin/counsel-codes/unmapped": Op(
        "List Unmapped Counsel Codes (Short List)",
        "Counsel codes printed in cause lists and case records that no mapping names, most frequent first, each "
        "with the mappings in the caller's scope it partly matches. Nothing is mapped automatically. Kept for "
        "the command line and older clients; `GET /admin/counsel-codes/unmapped/page` is the paged list.",
        fn("admin.counsel_codes"),
    ),
    "GET /admin/counsel-codes/unmapped/page": Op(
        "List Unmapped Counsel Codes",
        "Every unmapped printed counsel code, a page at a time: `q` matches the code ignoring spaces and "
        "punctuation; `sort` is `entries`, `code` or `last_seen`; `next_cursor` continues the list with the same "
        "sort. Each code carries an example case number and the mappings in the caller's scope it partly "
        "matches. Nothing is mapped automatically.",
        fn("admin.counsel_codes"),
        rule="Every holder of the function sees every unmapped code; partial matches are only those inside the "
        "caller's offices.",
        errors={400: "bad_q bad_sort bad_cursor"},
    ),
    "GET /admin/matching/cases/{ref}/scores": Op(
        "Read Every Department's Score for a Case",
        "For one case (by ASLMS reference number or CNR): every department's matching score with the signals "
        "behind it.",
        fn("cases.view_all"),
        errors={404: PLAIN},
    ),
    "GET /admin/title-names/unmapped": Op(
        "List Unmapped Names in Cause Titles",
        "Phrases read from cause titles and respondent names that no mapping and no automatic match on a "
        "department's name covers, most cases first, counted over the cases the caller may see (100 a page). "
        "Nothing is mapped automatically.",
        fn("admin.keywords"),
        errors={400: "bad_q bad_sort"},
    ),
    "GET /admin/title-names": Op(
        "List Names in Cause Titles",
        "The mappings from a department name as printed in cause titles to an office, in the caller's scope. `q` "
        "searches the phrase; `sort` is `phrase` (default), `office` or `cases`; `active` is true (default), "
        "false or empty for both.",
        fn("admin.keywords"),
        rule=RULE_SCOPE,
        errors={400: "bad_q bad_sort"},
    ),
    "POST /admin/title-names": Op(
        "Map a Name in Cause Titles",
        "Maps a department name as printed in cause titles (the server normalises it) to an office in the "
        "caller's scope. A phrase already mapped answers 409 `phrase_taken`; one that cannot be used 400 "
        "`bad_phrase`. Audited." + RESCORE,
        fn("admin.keywords"),
        rule=RULE_SCOPE,
        errors={400: f"bad_phrase {PLAIN}", 403: PLAIN, 409: f"phrase_taken {PLAIN}"},
    ),
    "PATCH /admin/title-names/{rule_id}": Op(
        "Change a Name in Cause Titles",
        "Changes a mapped phrase or its office. Only the fields sent change. Audited." + RESCORE,
        fn("admin.keywords"),
        rule=RULE_SCOPE,
        errors={400: f"bad_phrase {PLAIN}", 403: PLAIN, 404: PLAIN, 409: f"phrase_taken {PLAIN}"},
    ),
    "POST /admin/title-names/{rule_id}/deactivate": Op(
        "Turn a Name in Cause Titles Off",
        "Turns a mapping off; it stays on record and can be turned on again. Audited." + RESCORE,
        fn("admin.keywords"),
        rule=RULE_SCOPE,
        errors=TOGGLE_ERRORS,
    ),
    "POST /admin/title-names/{rule_id}/reactivate": Op(
        "Turn a Name in Cause Titles On Again",
        "Turns a turned-off mapping on again. Audited." + RESCORE,
        fn("admin.keywords"),
        rule=RULE_SCOPE,
        errors=TOGGLE_ERRORS,
    ),
}

OPS.update(
    _rule_ops(
        "/admin/counsel-codes",
        "Counsel Code",
        "Counsel Codes",
        "admin.counsel_codes",
        "A counsel code is the code a government advocate's name is printed with in cause lists; a case listing "
        "a department's code is a strong sign the case is the department's.",
        CODE_SCOPE,
        " `q` (2 to 100 characters) searches the codes; the answer then also counts all codes without the search.",
    )
)
OPS.update(
    _rule_ops(
        "/admin/keywords",
        "Keyword",
        "Keywords",
        "admin.keywords",
        "A keyword is a word or phrase that, found in a case's parties or cause title, points to a department. "
        "`discover` narrows to keywords used by department discovery.",
        RULE_SCOPE,
    )
)
OPS.update(
    _rule_ops(
        "/admin/name-patterns",
        "Name Pattern",
        "Name Patterns",
        "admin.keywords",
        "A name pattern matches a party name (for example a respondent's title) that points to a department.",
        RULE_SCOPE,
    )
)
OPS.update(
    _rule_ops(
        "/admin/watchlist",
        "Watched Case",
        "Watched Cases",
        "admin.watchlist",
        "A watched case is a CNR a department asks to follow; it is recommended to that department.",
        RULE_SCOPE,
    )
)
OPS["POST /admin/watchlist"] = Op(
    "Watch a Case",
    "Adds a CNR to an office's watchlist. A CNR not held yet is queued for fetching from the court in the "
    "background (`dossier_queued`); a held case is scored at once. Audited." + RESCORE,
    fn("admin.watchlist"),
    rule=RULE_SCOPE,
    errors={400: PLAIN, 403: PLAIN, 409: PLAIN},
)
