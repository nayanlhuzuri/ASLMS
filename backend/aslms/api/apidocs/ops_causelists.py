"""Cause Lists (`causelists`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, Op, fn

READ = fn("cases.view_scope", "cases.view_all")

OPS: dict[str, Op] = {
    "GET /causelists/dates": Op(
        "List Cause-List Dates",
        "The dates between `from` and `to` (at most 400 days; by default 60 days back to 7 days ahead, in IST) "
        "that have cause lists or are waiting for them, each with its state, and `default_date`: the first date "
        "from today that has lists, otherwise the latest.",
        READ,
        errors={400: PLAIN},
    ),
    "GET /causelists/{list_date}": Op(
        "Read a Day's Benches and Lists",
        "The benches of one date in court-number order, each with its label, court numbers, number of entries and "
        "its lists. A date with nothing is an empty answer with its state, never 404.",
        READ,
    ),
    "GET /causelists/{list_date}/entries": Op(
        "List a Day's Cause-List Entries",
        "Every entry of the date as printed, in court order, narrowed by `bench_id`, `list_type` and `court_no`. "
        "Each row carries whether the caller may open the case (`visible`), the owning department, whether the "
        "case is with the caller, the recommendations the caller is shown and `claimable`. `q` (words of the "
        "printed row, or a CNR or case number) and `only` (`recommended`, `mine`, `claimable`, `unclaimed`, "
        "`claimed` or `visible`) narrow the page; `counts` are for the whole place. Paging with `limit` and "
        "`offset`.",
        READ,
        rule="Rows of cases the caller may not open carry the printed entry only.",
        errors={400: PLAIN},
    ),
    "GET /causelists/lists/{causelist_id}/file": Op(
        "Download a Cause List's PDF",
        "The court's original PDF of one cause list, shown in the browser (`disposition=inline`) or downloaded "
        "(`attachment`, the default). 404 `no_pdf` (with the list's `fetch_status`) when the court's PDF is not "
        "stored, 404 `file_missing` when the stored file is gone. Not audited.",
        READ,
        rule="Showing needs See Documents (`documents.view`), downloading Download Documents "
        "(`documents.download`).",
        errors={400: PLAIN, 403: PLAIN, 404: f"no_pdf file_missing {PLAIN}"},
    ),
}
