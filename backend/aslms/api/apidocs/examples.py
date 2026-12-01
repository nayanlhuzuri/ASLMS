"""Sample data for the reference's examples (design `api-reference`, decision 7). It cannot be mistaken for a held
case: case numbers are masked (`WP(C)/XXXX/2026`), no CNR is given, names are generic and the ids are made-up
UUID v7 shapes with zero time."""

from __future__ import annotations

CASE_ID = "0190f7a2-0000-7000-8000-00000000ca5e"
OFFICE_ID = "0190f7a2-0000-7000-8000-0000000000a1"
USER_ID = "0190f7a2-0000-7000-8000-000000000001"
REF_NO = "ASLMS/GHC/CASE/2026/XXXXXX"
CASE_NO = "WP(C)/XXXX/2026"

CASE_SUMMARY = {
    "id": CASE_ID,
    "ref_no": REF_NO,
    "cnr": None,
    "case_no_text": CASE_NO,
    "is_provisional": False,
    "petitioner_summary": "Petitioner A",
    "respondent_summary": "The State of Assam and others",
    "status": "pending",
    "next_hearing": {"date": "2026-12-02", "basis": "court", "approximate": False, "basis_words": None},
    "last_listed_on": "2026-11-20",
    "last_listing": {"list_date": "2026-11-20", "list_type": "daily", "court_no": "3", "sr_no": 12},
    "closed": False,
}

CASE_SEARCH_ANSWER = {
    "items": [
        {
            "case": CASE_SUMMARY,
            "visible": True,
            "owner_office_code": "DEPT-X",
            "in_pool": False,
            "claimable": False,
            "match": "party",
            "dossier_status": "fetched",
            "dossier_fetched_at": "2026-11-20T21:05:00+05:30",
        }
    ],
    "total": 1,
    "total_capped": False,
}

COURT_SEARCH_ANSWER = {
    "source": "local",
    "calls": 0,
    "created": 0,
    "items": CASE_SEARCH_ANSWER["items"],
    "unmatched": [],
    "court_cases": 0,
    "queued": 0,
    "not_stored": 0,
}
