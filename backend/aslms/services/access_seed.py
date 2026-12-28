"""Seed data for access control: the labels of the functions (`ref_permission`), the default type matrix
(`role_permissions`) from Table 1 of the plan, and the first super admin from `.env`.

Table 1 (plan, "Users and access"): State oversight — read-only view of all cases, State dashboards and
reports. Department head — all cases of the department and its directorates, approvals and oversight.
Department admin — manages the department's users, codes and keywords, reviews recommendations and claims.
Department officer — allotted cases, custody, notes and documents, alerts. Directorate user — own directorate's
cases. Standing counsel — cases they appear in, notes and documents shared with counsel. Central
operator — unclaimed cases and data quality. Auditor — read-only case records and the audit log. The referral
reviewer (in the approved role list, not in Table 1) gets the reviewing functions of a department officer
without ownership or custody."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from aslms.core.config import get_settings
from aslms.domain.org import Office, RolePermission, User
from aslms.domain.reference import RETIRED_PERMISSIONS, Role
from aslms.domain.reference import Permission as P

# design case-workspace-admin, decision 21: plain-language labels, the description one line under the switch
PERMISSION_LABELS: dict[P, tuple[str, str]] = {
    P.USERS_VIEW: ("See Users", "See the people of the offices you look after."),
    P.USERS_CREATE: (
        "Add Users",
        "Create a sign-in for a new officer, with a user type, in an office you look after.",
    ),
    P.USERS_EDIT: ("Edit User Details", "Change a person's name, designation and contact details."),
    P.USERS_SET_TYPE: ("Change a User's Type", "Move a person to another user type."),
    P.USERS_ENABLE_DISABLE: (
        "Turn Sign-in on or Off",
        "Stop or restore a person's access; nothing they did is deleted.",
    ),
    P.USERS_GRANT: (
        "Give or Take Single Functions",
        "Switch one function on or off for one person, within your own functions.",
    ),
    P.USERS_RESET_PASSWORD: ("Reset Passwords", "Set a new password for a person."),
    P.USERS_PROPOSE_HEAD: (
        "Propose a New Head",
        "Ask the Super Administrator to change the head of a department, and follow the ticket.",
    ),
    P.ACCESS_MANAGE_TYPES: ("Change User Types", "Switch functions on or off for a whole user type."),
    P.OFFICES_MANAGE: ("Manage Offices", "Add, rename, move and close departments and directorates."),
    P.ADMIN_DESIGNATIONS: ("Manage Designations", "Keep the State-wide list of posts up to date."),
    P.CASES_VIEW_SCOPE: (
        "See the Office's Cases",
        "Cases owned by, assigned to, or sent to the offices you belong to.",
    ),
    P.CASES_VIEW_ALL: ("See All Cases", "Every case in the State, in every department."),
    P.CASES_VIEW_PRIVATE_ALL: (
        "See Private Records Too",
        "With See All Cases: notes, documents and remarks kept private to an office.",
    ),
    P.CASES_SEARCH_COURT: (
        "Search the High Court",
        "Look up a case at the court by CNR, number, party, advocate or filing number.",
    ),
    P.CASES_CLAIM: ("Claim Cases", "Take a recommended or unclaimed case for the department."),
    P.CASES_DISMISS: ("Dismiss Recommendations", "Say a recommended case is not the department's."),
    P.CASES_SUGGEST_ELSEWHERE: (
        "Suggest Another Department",
        "Point a recommended case to the department it belongs to.",
    ),
    P.CASES_TRANSFER_REQUEST: ("Ask for a Transfer", "Ask another department to take over a claimed case."),
    P.CASES_TRANSFER_DECIDE: ("Decide Transfers", "Accept or refuse a transfer asked of the department."),
    P.CASES_ALLOT: (
        "Assign Cases",
        "Choose the responsible unit and the dealing officer for a case of the department.",
    ),
    P.CASES_RELEASE: ("Stop Watching", "End the department's watching role on a case."),
    P.CASES_TAKE_OVER: (
        "Take Over a Case",
        "Take over a case assigned to a colleague in the same department.",
    ),
    P.CUSTODY_MOVE: (
        "Send Cases Held by an Office",
        "Send on a case that is with an office rather than an officer; whoever has a case can always send it.",
    ),
    P.CUSTODY_RECALL: ("Recall Cases", "Call a case of the department back from whoever has it."),
    P.CUSTODY_TRACK: (
        "Track Pending Cases",
        "See every case of the department that is waiting on someone, with due and overdue alerts.",
    ),
    # design close-case, decision 2
    P.CASES_CLOSE: (
        "Close Cases",
        "Close a disposed case of your department with the reason why. Only the officer who has it or the head can "
        "close it.",
    ),
    P.CASES_REOPEN: (
        "Reopen Cases",
        "Reopen a closed case of your department, with the reason why. The Super Administrator can reopen any case.",
    ),
    P.REQUESTS_SEND: ("Send Requests (Retired)", "Retired: sending the case replaces requests"),
    P.REQUESTS_ANSWER: ("Answer Requests (Retired)", "Retired: sending the case replaces requests"),
    P.STAGES_SET: ("Set the Stage", "Record where the department's work on a case stands."),
    P.NOTES_ADD: ("Add Notes", "Write notes on a case; a note is never edited, a correction is a new note."),
    P.NOTES_VIEW_COUNSEL_SHARED: (
        "Read Notes Shared with Counsel",
        "See notes and documents marked for the Standing Counsel.",
    ),
    P.NOTES_VIEW_PRIVATE_OFFICE: ("Read Office-only Notes", "See notes kept private to your own office."),
    # the description row 14 (design assistant) set is kept
    P.ASSISTANT_USE: ("Use the Case Assistant", "Ask the Case Assistant about cases and court orders"),
    P.DOCUMENTS_VIEW: ("See Documents", "Open documents you are allowed to see."),
    P.DOCUMENTS_UPLOAD: (
        "Upload Documents",
        "Add court papers and internal documents (PDF, Word, images) to a case.",
    ),
    P.DOCUMENTS_DOWNLOAD: ("Download Documents", "Save a copy of a document you are allowed to see."),
    P.ALERTS_ACKNOWLEDGE: ("Acknowledge Alerts", "Mark an alert as seen and dealt with."),
    # design next-date-direct, decision 19
    P.NEXT_DATES_REVIEW: ("Enter Next Dates", "Enter the next date when the court's order gives none."),
    P.NEXT_DATES_REPORT_WRONG: (
        "Report Wrong Next Date",
        "Tell the people who correct dates that a next date read from an order looks wrong, with your reason.",
    ),
    P.NEXT_DATES_CORRECT: (
        "Correct Misread Next Date",
        # the design's text shortened to the 120-character rule of the user-type pages (Deviations)
        "Mark a next date read from an order as wrong and enter the right date if the order shows it. "
        "Court records never change.",
    ),
    P.REPORTS_DEPARTMENT: ("Department Reports", "Run and download the department's reports."),
    P.REPORTS_STATE: ("State Reports", "Run and download reports across all departments."),
    P.DASHBOARD_STATE: ("State Dashboard", "See the State-wide dashboard."),
    # design state-insights, decision 17
    P.INSIGHTS_STATE: (
        "View State Insights",
        "See the Insights page for the whole State: charts, the case list and exports.",
    ),
    P.INSIGHTS_DEPARTMENT: (
        "View Department Insights",
        "See the Insights page for your own department and its units.",
    ),
    P.AUDIT_VIEW: ("Read the Audit Log", "Search who did what, and when."),
    P.ADMIN_COUNSEL_CODES: ("Counsel Codes", "Link standing-counsel codes to departments."),
    P.ADMIN_KEYWORDS: ("Keywords and Name Patterns", "Words and names that point a case to a department."),
    P.ADMIN_WATCHLIST: ("Watchlist", "Cases a department always wants to follow."),
    P.ADMIN_SCORING: (
        "Scoring Weights and Bands",
        "How strongly each signal counts, and the strong and possible bands.",
    ),
    P.ADMIN_MASTERS_SYNC: (
        "Refresh Court Masters",
        "Reload case types and benches from the court, and run the connection check.",
    ),
    P.ADMIN_NAPIX_REFETCH: (
        "Fetch Court Data Again",
        "Fetch a cause list, a case or an order again from the court, and retry failed fetches.",
    ),
    P.ADMIN_CONFIG: ("System Settings", "Change system settings."),
    P.ADMIN_SOURCETRACE: (
        "Case Assistant Intake",
        "See which court orders and filings went to the Case Assistant, and retry failures.",
    ),
    P.ADMIN_DATA_LOAD: (
        "Data Collection",
        # design data-collection-redesign, decision 33 (a seed upsert)
        "Start, pause and order the automatic collection, collect cases from the court at once and check duplicates.",
    ),
    P.ADMIN_SERVICE_HEALTH: (
        "System Health",
        "See whether the court APIs and ASLMS services work, and test a court API with one call.",
    ),
    P.ADMIN_TICKETS: (
        "Decide Admin Tickets",
        "Decide the requests that need the Super Administrator (reserved to the Super Administrator).",
    ),
    P.ADMIN_INSIGHTS_GROUPS: (
        "Insights Groups",
        "Group the court's subject categories and case types for Insights.",
    ),
    # design general-requests, decision 21
    P.REQUESTS_HANDLE: (
        "Handle General Requests",
        "Read, remark on, forward and resolve the general requests of your department.",
    ),
    P.ADMIN_REQUESTS: (
        "General Requests at the State Level",
        "Read every general request; remark, send back, take and resolve at the State level (Super Administrator).",
    ),
    # design manual-case-entry, decision 50
    P.ADMIN_COURTS: (
        "Courts and Forums",
        "Keep the courts and forums list: add forums and their case types, and queue a court's case types "
        "(Super Administrator).",
    ),
    # design totp-authenticator, decision 3
    P.ADMIN_SIGN_IN_SECURITY: (
        "Sign-In Security",
        "Choose which sign-in methods people may switch on, such as the authenticator app (Super Administrator).",
    ),
    P.CASES_ENTER: (
        "Enter Cases",
        "Enter a case by hand for any court after ASLMS looks it up; saving it claims it for your department.",
    ),
    P.CASES_ENTER_BULK: (
        "Enter Cases From a Sheet",
        "Enter many cases from an Excel sheet: check, look up the court records, then apply; each row is a claim.",
    ),
    # design data-collection-redesign, decision 50: no user type holds it by default (the Super Administrator only);
    # the design's text shortened to the 120-character rule of the user-type pages (Deviations, round 4)
    P.CASES_UPDATE_FROM_COURT: (
        "Update Case From the Court",
        "Fetch a case's details and missing order PDFs from the court at once; each use spends calls from the hourly "
        "allowance.",
    ),
}

# design case-workspace-admin, decision 26: the plain-language groups of the user-type page, in order; every active
# function is in exactly one group (tests/unit/test_permission_groups.py). Data in code, returned by the API.
PERMISSION_GROUPS: tuple[tuple[str, str, tuple[P, ...]], ...] = (
    (
        "people",
        "People and Access",
        (
            P.USERS_VIEW,
            P.USERS_CREATE,
            P.USERS_EDIT,
            P.USERS_SET_TYPE,
            P.USERS_ENABLE_DISABLE,
            P.USERS_GRANT,
            P.USERS_RESET_PASSWORD,
            P.USERS_PROPOSE_HEAD,
            P.ACCESS_MANAGE_TYPES,
            P.OFFICES_MANAGE,
            P.ADMIN_DESIGNATIONS,
        ),
    ),
    (
        "cases",
        "Cases and Ownership",
        (
            P.CASES_VIEW_SCOPE,
            P.CASES_VIEW_ALL,
            P.CASES_VIEW_PRIVATE_ALL,
            P.CASES_SEARCH_COURT,
            P.CASES_CLAIM,
            P.CASES_DISMISS,
            P.CASES_SUGGEST_ELSEWHERE,
            P.CASES_TRANSFER_REQUEST,
            P.CASES_TRANSFER_DECIDE,
            P.CASES_ALLOT,
            P.CASES_RELEASE,
            P.CASES_TAKE_OVER,
            P.CASES_ENTER,  # design manual-case-entry, decision 50
            P.CASES_ENTER_BULK,  # design manual-case-entry, decisions 49 and 50 (round 6)
        ),
    ),
    (
        "case_work",
        "Case Work",
        (
            P.CUSTODY_MOVE,
            P.CUSTODY_RECALL,
            P.CUSTODY_TRACK,
            P.CASES_CLOSE,  # design close-case, decision 2
            P.CASES_REOPEN,
            P.STAGES_SET,
            P.NOTES_ADD,
            P.NOTES_VIEW_COUNSEL_SHARED,
            P.NOTES_VIEW_PRIVATE_OFFICE,
            P.ASSISTANT_USE,
            P.CASES_UPDATE_FROM_COURT,  # design data-collection-redesign, decision 50
        ),
    ),
    ("documents", "Documents", (P.DOCUMENTS_VIEW, P.DOCUMENTS_UPLOAD, P.DOCUMENTS_DOWNLOAD)),
    (
        "alerts",
        "Alerts",
        (P.ALERTS_ACKNOWLEDGE, P.NEXT_DATES_REVIEW, P.NEXT_DATES_REPORT_WRONG, P.NEXT_DATES_CORRECT),
    ),
    (
        "reports",
        "Reports",
        (
            P.REPORTS_DEPARTMENT,
            P.REPORTS_STATE,
            P.DASHBOARD_STATE,
            P.INSIGHTS_STATE,  # design state-insights, decision 17
            P.INSIGHTS_DEPARTMENT,
            P.AUDIT_VIEW,
        ),
    ),
    (
        "administration",
        "Administration",
        (
            P.ADMIN_COUNSEL_CODES,
            P.ADMIN_KEYWORDS,
            P.ADMIN_WATCHLIST,
            P.ADMIN_SCORING,
            P.ADMIN_MASTERS_SYNC,
            P.ADMIN_NAPIX_REFETCH,
            P.ADMIN_CONFIG,
            P.ADMIN_SOURCETRACE,
            P.ADMIN_DATA_LOAD,
            P.ADMIN_SERVICE_HEALTH,
            P.ADMIN_TICKETS,
            P.ADMIN_INSIGHTS_GROUPS,  # design state-insights, decision 14 (reserved)
            P.REQUESTS_HANDLE,  # design general-requests, decision 21
            P.ADMIN_REQUESTS,  # (reserved)
            P.ADMIN_COURTS,  # design manual-case-entry, decision 50 (reserved)
            P.ADMIN_SIGN_IN_SECURITY,  # design totp-authenticator, decision 3 (reserved)
        ),
    ),
)


def permission_group(permission: P) -> tuple[str, str, int] | None:
    """(group code, group label, 1-based place in the group) of a function; None for a retired one."""
    for code, label, members in PERMISSION_GROUPS:
        if permission in members:
            return code, label, members.index(permission) + 1
    return None


_READ_CASES = {P.CASES_VIEW_SCOPE, P.DOCUMENTS_VIEW, P.DOCUMENTS_DOWNLOAD, P.ASSISTANT_USE}
_CASE_WORK = _READ_CASES | {
    P.CASES_SEARCH_COURT,
    P.CUSTODY_MOVE,
    P.STAGES_SET,
    P.NOTES_ADD,
    P.NOTES_VIEW_PRIVATE_OFFICE,
    P.NOTES_VIEW_COUNSEL_SHARED,
    P.DOCUMENTS_UPLOAD,
    P.ALERTS_ACKNOWLEDGE,
    P.NEXT_DATES_REVIEW,
    P.NEXT_DATES_REPORT_WRONG,  # design next-date-direct, decision 19 (correct: no type, the super admin only)
    P.CASES_TAKE_OVER,
}
_OWNERSHIP = {
    P.CASES_CLAIM,
    P.CASES_DISMISS,
    P.CASES_SUGGEST_ELSEWHERE,
    P.CASES_TRANSFER_REQUEST,
    P.CASES_TRANSFER_DECIDE,
    P.CASES_ALLOT,
    P.CASES_RELEASE,
}
_DEPT_ADMIN = {
    P.USERS_VIEW,
    P.USERS_CREATE,
    P.USERS_EDIT,
    P.USERS_SET_TYPE,
    P.USERS_ENABLE_DISABLE,
    P.USERS_GRANT,
    P.USERS_RESET_PASSWORD,
    P.USERS_PROPOSE_HEAD,
    P.ADMIN_COUNSEL_CODES,
    P.ADMIN_KEYWORDS,
    P.ADMIN_WATCHLIST,
    P.REPORTS_DEPARTMENT,
}

DEFAULT_MATRIX: dict[Role, set[P]] = {
    # design state-insights, decision 17: View State Insights for State Oversight
    Role.STATE_OVERSIGHT: _READ_CASES
    | {
        P.CASES_VIEW_ALL,
        P.DASHBOARD_STATE,
        P.REPORTS_STATE,
        P.REPORTS_DEPARTMENT,
        P.USERS_VIEW,
        P.INSIGHTS_STATE,
    },
    # design alerts-visibility-roles, decision 17: the head recalls cases like the department admin
    # design close-case, decision 2: Close Cases for the head and the officer, Reopen Cases for the head and the admin
    Role.DEPT_HEAD: _CASE_WORK
    | _OWNERSHIP
    | {
        P.REPORTS_DEPARTMENT,
        P.USERS_VIEW,
        P.CUSTODY_TRACK,
        P.CUSTODY_RECALL,
        P.CASES_CLOSE,
        P.CASES_REOPEN,
        P.INSIGHTS_DEPARTMENT,  # design state-insights, decision 17
    },
    Role.DEPT_ADMIN: _CASE_WORK
    | _OWNERSHIP
    | _DEPT_ADMIN
    | {P.CUSTODY_RECALL, P.CUSTODY_TRACK, P.CASES_REOPEN, P.INSIGHTS_DEPARTMENT}
    | {P.REQUESTS_HANDLE}  # design general-requests, decision 21
    | {P.CASES_ENTER, P.CASES_ENTER_BULK},  # design manual-case-entry, decisions 49 and 50
    Role.DEPT_OFFICER: _CASE_WORK | {P.CASES_CLOSE, P.CASES_ENTER},
    Role.DIRECTORATE_USER: _CASE_WORK - {P.CASES_SEARCH_COURT},
    Role.REFERRAL_REVIEWER: _READ_CASES | {P.NOTES_ADD, P.STAGES_SET, P.ALERTS_ACKNOWLEDGE},
    Role.STANDING_COUNSEL: _READ_CASES | {P.NOTES_ADD, P.NOTES_VIEW_COUNSEL_SHARED, P.DOCUMENTS_UPLOAD},
    Role.CENTRAL_OPERATOR: _READ_CASES
    | {
        P.CASES_VIEW_ALL,
        P.CASES_SEARCH_COURT,
        P.CASES_SUGGEST_ELSEWHERE,
        P.ADMIN_MASTERS_SYNC,
        P.ADMIN_NAPIX_REFETCH,
        P.ADMIN_SOURCETRACE,
        P.ADMIN_WATCHLIST,
        P.REPORTS_STATE,
        P.USERS_VIEW,
    },
    # design alerts-visibility-roles, decision 17: no Case Assistant; private records State-wide (decision 13)
    Role.AUDITOR: (_READ_CASES - {P.ASSISTANT_USE})
    | {P.CASES_VIEW_ALL, P.AUDIT_VIEW, P.CASES_VIEW_PRIVATE_ALL},
}


def seed_matrix(session: Session, report) -> None:
    """One row per (type, function) for every type except super_admin (which always has everything). The rows of
    a retired function are switched off (design custody-workflow, decision 22)."""
    existing = {
        (
            str(r.role.value if isinstance(r.role, Role) else r.role),
            str(r.permission.value if isinstance(r.permission, P) else r.permission),
        )
        for r in session.scalars(select(RolePermission)).all()
    }
    for role, enabled in DEFAULT_MATRIX.items():
        for perm in P:
            if (role.value, perm.value) in existing:
                continue
            session.add(RolePermission(role=role, permission=perm, is_enabled=perm in enabled))
            report.add("role_permissions")
    for row in session.scalars(
        select(RolePermission).where(
            RolePermission.permission.in_(list(RETIRED_PERMISSIONS)), RolePermission.is_enabled.is_(True)
        )
    ).all():
        row.is_enabled = False
        report.add("role_permissions_retired")
    session.flush()


def seed_super_admin(session: Session, report, root_office: Office) -> User | None:
    """The first super admin, from ASLMS_SUPERADMIN_EMAIL / ASLMS_SUPERADMIN_PASSWORD; created only on a system
    with no active super admin (design `user-memberships`, decision 13: exactly one, replaced only from the CLI).
    The password is never changed on later runs and nothing secret is logged."""
    from aslms.services.memberships import super_admin_membership

    s = get_settings()
    if not s.aslms_superadmin_email or s.aslms_superadmin_password is None:
        return None
    email = s.aslms_superadmin_email.strip().lower()
    current = super_admin_membership(session)
    if current is not None:
        holder = session.get(User, current.user_id)
        if holder is not None and holder.email != email:
            report.notes.append(f"super admin exists ({holder.email}); .env not used")
        return holder
    user = session.scalar(select(User).where(User.email == email))
    if user is not None:
        return user
    from aslms.services.audit import Actor
    from aslms.services.users import create_user

    user = create_user(
        session,
        Actor.system("seed"),
        email=email,
        password=s.aslms_superadmin_password.get_secret_value(),
        full_name="Super Administrator",
        role=Role.SUPER_ADMIN,
        office=root_office,
        designation="Super Administrator",
        must_confirm_profile=True,
    )
    report.add("users")
    return user
