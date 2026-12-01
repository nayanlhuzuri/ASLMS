"""Reference Lists (`reference`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, SIGNED_IN, Op, fn

OPS: dict[str, Op] = {
    "GET /reference/labels": Op(
        "Read the Display Labels",
        "The labels the portal shows for codes: user types (with their descriptions and, for each, whether the "
        "caller may give it), office kinds and request kinds.",
        SIGNED_IN,
        before_gate=True,
    ),
    "GET /reference/offices": Op(
        "List the Names of All Offices",
        "The name of every office, active and inactive, at every tier, in tree order, with its kind, tier, the "
        "code of its department and whether it is active, so a client can show names where answers carry office "
        "codes. Office names only; no case data.",
        fn("cases.view_scope", "cases.view_all", "users.view", "audit.view"),
    ),
    "GET /reference/case-types": Op(
        "List the High Court's Case Types",
        "The active case types of the High Court (code, short name, full name), for search filters and the court "
        "search form. The same for every reader.",
        fn("cases.view_scope", "cases.view_all"),
    ),
    "GET /reference/benches": Op(
        "List Recent Court Numbers and Benches",
        "The court numbers and bench texts printed in the cause lists of the last `days` days up to today, each "
        "with the last date it appeared and its number of entries, for the filter pickers. Court numbers are in "
        "numeric order, benches by text. Court-public data, the same for every reader.",
        fn("cases.view_scope", "cases.view_all"),
        errors={400: PLAIN},
    ),
}
