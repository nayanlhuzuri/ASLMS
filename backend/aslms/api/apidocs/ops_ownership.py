"""Ownership: Claim, Assign and Transfer (`ownership`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, Op, fn
from aslms.api.apidocs import examples as ex

REF = " `{ref}` is the case's ASLMS reference number, id or CNR."
TRF = " `{trf}` is the transfer's id or reference number."
ACT_FOR = (
    " `office_code` names which of the caller's departments acts; a caller working in more than one must name one "
    "(400 `office_required`, with the `candidates`)."
)
NOT_VISIBLE = "A case the caller's department may not act on answers 404, never 403."
COMMON = {400: f"office_required {PLAIN}", 403: PLAIN, 404: PLAIN}

OPS: dict[str, Op] = {
    "GET /cases/{ref}/ownership": Op(
        "Read a Case's Ownership",
        "The owning (primary) department with its unit and dealing officer, the watching departments, the "
        "recommendations, the open transfer, and `actions`: which ownership actions the caller may take now and "
        "for which departments." + REF,
        fn("cases.view_scope"),
        rule="Visible when the caller's department owns, watches or is recommended the case, when the case is "
        "unclaimed and the caller holds Claim Cases (`cases.claim`), or with See All Cases (`cases.view_all`); "
        "other departments' recommendations only with See All Cases (`cases.view_all`). " + NOT_VISIBLE,
        errors={404: PLAIN},
    ),
    "POST /cases/{ref}/claim": Op(
        "Claim a Case",
        "Claims the case for the caller's department: as owner when no department owns it, otherwise as a "
        "watcher. A case belongs to a department only after it claims it, and once claimed it never returns to "
        "the unclaimed pool. An owning claim closes the other departments' recommendations as claimed elsewhere "
        "and queues a refresh of the court record. A court record found for a case that a department entered by "
        "hand is not claimable while that department decides whether it is their case (`held_back`). `unit_code` "
        "and `officer_user_id` assign the case in the same step (needs Assign Cases, `cases.allot`). Audited; "
        "joins the timeline." + ACT_FOR + REF,
        fn("cases.claim"),
        rule="The Super Administrator names `office_code` for any department. " + NOT_VISIBLE,
        errors={**COMMON, 409: "already_claimed claimed_elsewhere concurrent_change held_back"},
        request_example={"office_code": "DEPT-X", "unit_code": None, "officer_user_id": None, "note": None},
        response_example={
            "id": "0190f7a2-0000-7000-8000-0000000000e1",
            "case": ex.CASE_SUMMARY,
            "office_code": "DEPT-X",
            "role": "primary",
            "status": "active",
            "unit": None,
            "officer": None,
            "claimed_at": "2026-11-21T11:00:00+05:30",
            "allotted_at": None,
            "released_at": None,
            "release_reason": None,
        },
    ),
    "POST /cases/{ref}/dismiss": Op(
        "Dismiss a Recommendation",
        "Dismisses the caller's department's recommendation for the case, with an optional reason. The case "
        "stays unclaimed for other departments. Audited." + ACT_FOR + REF,
        fn("cases.dismiss"),
        rule=NOT_VISIBLE,
        errors={**COMMON, 409: "claimed_elsewhere concurrent_change"},
    ),
    "POST /cases/{ref}/suggest": Op(
        "Suggest Another Department",
        "Suggests the case to another department: the caller's recommendation (if any) closes as suggested "
        "elsewhere and the target department receives a suggestion and an alert. `from_office_code` names which "
        "of the caller's departments suggests. Audited." + REF,
        fn("cases.suggest_elsewhere"),
        rule=NOT_VISIBLE,
        errors={**COMMON, 409: "target_owns claimed_elsewhere concurrent_change"},
    ),
    "POST /cases/{ref}/allot": Op(
        "Assign a Case",
        "Assigns the department's case to a unit, a dealing officer or both; a field left out is unchanged and "
        "`null` clears it. A closed case cannot be assigned. Audited; the officer is alerted."
        + ACT_FOR
        + REF,
        fn("cases.allot"),
        rule="The caller's department must hold the case. " + NOT_VISIBLE,
        errors={**COMMON, 409: "case_closed concurrent_change"},
    ),
    "POST /cases/{ref}/take-over": Op(
        "Take Over a Case",
        "Takes over a case assigned to a colleague in the same department; the unit follows the person taking "
        "it. Audited; the colleague is alerted." + ACT_FOR + REF,
        fn("cases.take_over"),
        rule=NOT_VISIBLE,
        errors={**COMMON, 409: "case_closed not_allotted already_holder stale concurrent_change"},
    ),
    "POST /cases/{ref}/stop-watching": Op(
        "Stop Watching a Case",
        "Ends the department's watcher role on the case. The owning department cannot let go this way (409 "
        "`primary_cannot_release`); it transfers the case instead. Audited." + ACT_FOR + REF,
        fn("cases.release"),
        rule=NOT_VISIBLE,
        errors={**COMMON, 409: "primary_cannot_release concurrent_change"},
    ),
    "POST /cases/{ref}/transfers": Op(
        "Ask Another Department to Take a Case",
        "The owning department asks another department to take the case, with a reason; one open request per "
        "case. A caller with a membership in the owning department acts for it. Audited; the target department "
        "is alerted." + REF,
        fn("cases.transfer_request"),
        rule=NOT_VISIBLE,
        errors={**COMMON, 409: "not_primary transfer_open case_closed target_owns concurrent_change"},
    ),
    "POST /transfers/{trf}/accept": Op(
        "Accept a Transfer",
        "The target department accepts the case: it becomes the owner, the earlier owner's row ends, and a "
        "refresh of the court record is queued. Audited." + TRF,
        fn("cases.transfer_decide"),
        rule="A membership in the target department.",
        errors={**COMMON, 409: "not_open concurrent_change"},
    ),
    "POST /transfers/{trf}/decline": Op(
        "Decline a Transfer",
        "The target department declines the case, with an optional reason; the owner keeps it. Audited."
        + TRF,
        fn("cases.transfer_decide"),
        rule="A membership in the target department.",
        errors={**COMMON, 409: "not_open concurrent_change"},
    ),
    "POST /transfers/{trf}/withdraw": Op(
        "Withdraw a Transfer Request",
        "The requesting department withdraws its open request. Audited." + TRF,
        fn("cases.transfer_request"),
        rule="A membership in the requesting department.",
        errors={**COMMON, 409: "not_open concurrent_change"},
    ),
}
