"""Request and response shapes of the auth, user, access, office, designation, inbox, ownership and case
endpoints."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from aslms.domain.reference import OfficeKind, Permission, Role


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)
    device_token: str | None = Field(None, max_length=200)
    device_label: str | None = Field(None, max_length=200)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=400)


class OfficeOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    kind: str
    path: str
    is_active: bool = True

    @classmethod
    def from_office(cls, office: Any) -> OfficeOut:
        return cls(
            id=office.id,
            code=office.code,
            name=office.name,
            kind=str(office.kind.value),
            path=office.path,
            is_active=office.is_active,
        )


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role | None = Field(
        description="the primary membership's type (display); null only for a login with no office yet "
        "(office-head-picker)"
    )
    office: OfficeOut | None = Field(
        description="the primary membership's office (display); null only for a login with no office yet "
        "(office-head-picker)"
    )
    designation: str | None
    mobile: str | None
    is_active: bool
    must_confirm_profile: bool
    must_change_password: bool = False
    profile_confirmed_at: datetime | None = None
    last_login_at: datetime | None
    created_at: datetime
    memberships: list[MembershipOut] = Field(default_factory=list)
    authenticator_enabled: bool = Field(
        False, description="the login has the authenticator app switched on (design totp-authenticator)"
    )


class MeOut(BaseModel):
    user: UserOut
    memberships: list[MembershipOut] = Field(default_factory=list)
    functions: list[Permission]
    assistant_mode: Literal["off", "preview", "sourcetrace", "ollama"] = Field(
        "off",
        description="the Case Assistant's state for the portal (design assistant): off (also while SourceTrace is "
        "chosen but not implemented), preview, sourcetrace or ollama (a local model, design assistant-ollama)",
    )


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    session_expires_in: int = Field(
        description="seconds to the session's hard limit (design session-timeout); the refresh token dies with it"
    )
    user: UserOut
    next_step: Literal["ready", "change_password", "confirm_profile"] = "ready"
    device_token: str | None = Field(None, description="issued once, when the device is new; keep it")


class ActivityOut(BaseModel):
    """`POST /me/activity` (design session-timeout, decision 14): the limits and the seconds left, all in seconds."""

    idle_seconds: int
    warning_seconds: int
    idle_ends_in: int = Field(description="equals idle_seconds just after the touch")
    session_ends_in: int
    max_hours: int = Field(description="SESSION_MAX_HOURS: the hard limit's length, for the portal's wording")


class UserCreateIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    role: Role | None = Field(
        None,
        description="with `office_code`; both null create a login with no office yet (Super Administrator)",
    )
    office_code: str | None = Field(None, min_length=1, max_length=40)
    designation: str | None = Field(None, max_length=200)
    designation_id: uuid.UUID | None = None
    mobile: str | None = Field(None, max_length=20)
    functions: list[Permission] = Field(
        default_factory=list, description="extra functions granted at creation"
    )


class UserPatchIn(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=200)
    designation: str | None = Field(None, max_length=200)
    designation_id: uuid.UUID | None = None
    mobile: str | None = Field(None, max_length=20)
    email: EmailStr | None = None


class TypeIn(BaseModel):
    role: Role


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=200, description="the policy answers 422 weak_password")


class OverrideIn(BaseModel):
    effect: str | None = Field(None, pattern="^(grant|deny)$", description="grant, deny, or null to reset")
    reason: str | None = Field(None, max_length=500)


class OverrideOut(BaseModel):
    permission: Permission
    effect: str
    is_active: bool
    granted_by_user_id: uuid.UUID | None
    reason: str | None
    valid_to: datetime | None = None


class UserFunctionsOut(BaseModel):
    user_id: uuid.UUID
    role: Role | None
    functions: list[Permission]
    overrides: list[OverrideOut]


class PermissionOut(BaseModel):
    code: Permission
    module: str
    label: str
    description: str | None
    is_active: bool
    group: str | None = Field(
        None,
        description="the plain-language group of the user-type page (design case-workspace-admin, decision 26)",
    )
    group_label: str | None = None
    sort_in_group: int | None = Field(
        None, description="1-based place in the group; null for a retired function"
    )


class MatrixEntryIn(BaseModel):
    enabled: bool


class MatrixChangeIn(BaseModel):
    permission: Permission
    enabled: bool


class MatrixBatchIn(BaseModel):
    """Design case-workspace-admin, decision 27: 1 to 60 changes of one user type, no permission twice."""

    changes: list[MatrixChangeIn] = Field(min_length=1, max_length=60)

    @field_validator("changes")
    @classmethod
    def _no_duplicates(cls, value: list[MatrixChangeIn]) -> list[MatrixChangeIn]:
        seen = [c.permission for c in value]
        if len(seen) != len(set(seen)):
            raise ValueError("a function appears more than once")
        return value


class UserTypeCardOut(BaseModel):
    """Design case-workspace-admin, decisions 24 and 27: a user type's card; labels come from `/reference/labels`."""

    code: str
    users: int = Field(description="logins with an active membership of the type in the caller's scope")
    functions_on: int
    functions_total: int
    changed_from_default: int


class UserTypeNameIn(BaseModel):
    """Edit Name (design portal-ui-polish-2, decision 12). The service trims and checks: the label 1 to 80 characters
    after trimming and collapsing white space, unique without regard to case; the description at most 200 characters,
    empty = none. The raw limits here only bound the request."""

    label: str = Field(max_length=400)
    description: str | None = Field(default=None, max_length=1000)


class UserTypeNameOut(BaseModel):
    code: str
    label: str
    description: str | None = None
    changed: bool = Field(
        description="false when neither the name nor the description changed (no audit row)"
    )


class UserTypeLabelOut(BaseModel):
    code: str
    label: str
    description: str | None = None
    assignable: bool


class LabelOut(BaseModel):
    code: str
    label: str


class OfficeKindLabelOut(LabelOut):
    """An office kind (design offices-import, decision 5): its "What It Covers" text and the kinds its parent may
    have, from the placement rule."""

    description: str | None = None
    parents: list[str] = Field(default_factory=list)


class CaseTypeOut(BaseModel):
    """An active case type of the High Court master (court-public)."""

    case_type_code: int
    short_name: str | None
    full_name: str | None
    type_name: str


class ReferenceLabelsOut(BaseModel):
    """Design `portal-shell`, decision 16a: the database's labels; `assignable` is the caller's."""

    user_types: list[UserTypeLabelOut]
    office_kinds: list[OfficeKindLabelOut]
    ticket_kinds: list[LabelOut]
    alert_kinds: list[LabelOut]  # design portal-workflow, decision 20f: active `ref_alert_kind` rows
    court_levels: list[LabelOut] = Field(
        default_factory=list,
        description="the levels of courts and forums (design manual-case-entry, round 2)",
    )


class OfficeNameOut(BaseModel):
    """Design `portal-names-and-labels`, decision 1: an office's display name, nothing else."""

    code: str
    name: str
    kind: OfficeKind
    tier: Literal["state", "department", "directorate"]
    department_code: str | None
    is_active: bool


class OfficeNamesOut(BaseModel):
    """`GET /reference/offices`: every office, active and inactive, ordered by path."""

    items: list[OfficeNameOut]


class CourtNumberOut(BaseModel):
    """A court number printed in the cause lists of the window (trimmed)."""

    court_no: str
    last_listed: date
    entries: int


class BenchTextOut(BaseModel):
    """A bench (judge names) printed in the cause lists of the window, upper-cased with white space collapsed."""

    text: str
    last_listed: date
    entries: int


class BenchesOut(BaseModel):
    """Design `portal-filters`, decision 12: the court and bench pickers' choices (court-public)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date
    court_numbers: list[CourtNumberOut]
    benches: list[BenchTextOut]


# ------------------------------------------------------------------------------------------------ offices


class OfficeCountsOut(BaseModel):
    children: int
    users: int
    ownership: int
    custody: int


class OfficeNodeOut(OfficeOut):
    tier: str
    depth: int
    users_active: int
    no_head: bool = Field(
        False, description="an active department with no active head (design offices-import, decision 23)"
    )
    children: list[OfficeNodeOut] = Field(default_factory=list)


class OfficeChoiceOut(BaseModel):
    """One office an Office Picker may offer (design `portal-ui-polish-2`, decision 29)."""

    code: str
    name: str
    kind: str
    tier: str
    depth: int
    parent_code: str | None
    ancestors: list[str]
    is_active: bool


class OfficeChoicesOut(BaseModel):
    purpose: Literal[
        "users", "membership", "office_parent", "counsel_codes", "keywords", "watchlist", "audit"
    ]
    items: list[OfficeChoiceOut]


class OfficeDetailOut(OfficeOut):
    tier: str
    depth: int
    parent_code: str | None
    notes: str | None
    deactivated_at: datetime | None
    valid_from: date
    valid_to: date | None
    created_at: datetime
    updated_at: datetime
    counts: OfficeCountsOut
    no_head: bool = Field(
        False, description="an active department with no active head (design offices-import, decision 23)"
    )


class OfficeCreateIn(BaseModel):
    code: str = Field(
        min_length=2,
        max_length=17,
        description=(
            "the Secretariat's code, upper-cased, immutable, 2 to 17 characters (part of every reference number the "
            "office issues); `<PARENT>-<CHILD>` is the convention"
        ),
    )
    name: str = Field(min_length=1, max_length=200)
    kind: OfficeKind
    parent_code: str = Field(min_length=1, max_length=40)
    notes: str | None = Field(None, max_length=4000)
    valid_from: date | None = None
    head: HeadIn | None = Field(None, description="required for a Department-tier kind (user-memberships)")


class OfficePatchIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    notes: str | None = Field(None, max_length=4000)
    valid_from: date | None = None


class DepartmentAdminIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    designation: str | None = Field(None, max_length=200)
    designation_id: uuid.UUID | None = None
    mobile: str | None = Field(None, max_length=20)


class DesignationOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    sort_order: int
    is_active: bool


class DesignationCreateIn(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    sort_order: int | None = Field(None, ge=0, le=100000)


class DesignationPatchIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    sort_order: int | None = Field(None, ge=0, le=100000)


# ------------------------------------------------------------------------------------------------ matching rules


class OfficeRefOut(BaseModel):
    code: str
    name: str


class UserRefOut(BaseModel):
    id: uuid.UUID
    full_name: str


class ScoringWeightsIn(BaseModel):
    counsel_code: float = Field(gt=0, le=1)
    name_pattern: float = Field(gt=0, le=1)
    watchlist: float = Field(gt=0, le=1)
    linked_case: float = Field(gt=0, le=1)
    keyword: float = Field(gt=0, le=1)
    # design partial-code-match, decisions 10 to 12: required; the service keeps it inside the possible band
    counsel_code_partial: float = Field(gt=0, le=1)
    # design state-insights, decisions 37 and 38: required; the service keeps it inside the possible band
    named_in_title: float = Field(gt=0, le=1)


class ScoringThresholdsIn(BaseModel):
    strong: float = Field(gt=0, le=1)
    possible: float = Field(gt=0, le=1)


class ScoringSettingsIn(BaseModel):
    weights: ScoringWeightsIn
    thresholds: ScoringThresholdsIn
    reason: str = Field(min_length=1, max_length=2000)
    expected_version: int = Field(ge=0)


class ScoringSettingsOut(BaseModel):
    version: int
    weights: dict[str, float]
    thresholds: dict[str, float]
    reason: str | None
    valid_from: datetime | None
    valid_to: datetime | None = None
    updated_by: UserRefOut | None = None
    engine_version: str


class ScoringSettingsSavedOut(ScoringSettingsOut):
    changed: bool
    rescore_dispatched: bool
    applies_within_minutes: int = 15


class ScoringSettingsHistoryOut(BaseModel):
    items: list[ScoringSettingsOut]
    total: int


class CounselCodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    office_code: str = Field(min_length=1, max_length=40)
    weight: float | None = None
    is_generic_state: bool = False
    notes: str | None = Field(None, max_length=4000)


class CounselCodePatchIn(BaseModel):
    office_code: str | None = Field(None, min_length=1, max_length=40)
    weight: float | None = None
    notes: str | None = Field(None, max_length=4000)


class CounselCodeOut(BaseModel):
    id: uuid.UUID
    code: str
    office: OfficeRefOut
    weight_override: float | None
    effective_weight: float
    is_generic_state: bool
    notes: str | None
    is_active: bool
    updated_at: datetime
    applies_within_minutes: int | None = None
    rescore_dispatched: bool | None = Field(
        None, description="a save: the rescore was started at once (else the 15-minute beat picks it up)"
    )


class CounselCodeListOut(BaseModel):
    items: list[CounselCodeOut]
    total: int
    total_all: int | None = Field(None, description="with `q`: the count without it (same office and status)")


class PartialMatchOut(BaseModel):
    """A mapped code (in the caller's office subtree) that an unmapped printed code partly matches (design
    partial-code-match, decision 16)."""

    code: str
    office_code: str
    relation: Literal["contained", "contains", "same_parts"]


class UnmappedCodeOut(BaseModel):
    code: str
    entries: int
    last_listed: date | None
    example_case_ref: str | None
    partial_matches: list[PartialMatchOut] = []
    # the example case's printed number, court-public (design portal-screen-fixes-oversight, decision 12)
    example_case_no: str | None = None


class UnmappedCodePageOut(BaseModel):
    """One page of every unmapped code (design list-search, decision 9): `total` counts every unmapped code,
    `matched` those matching `q`; `next_cursor` is null on the last page."""

    items: list[UnmappedCodeOut]
    total: int
    matched: int
    next_cursor: str | None


class KeywordIn(BaseModel):
    keyword: str = Field(min_length=1, max_length=200)
    office_code: str = Field(min_length=1, max_length=40)
    weight: float | None = None
    discover: bool | None = Field(
        None,
        description="Search the court (department discovery); left out = on when the text is discoverable",
    )


class RuleWeightPatchIn(BaseModel):
    weight: float | None = None


class DiscoverRulePatchIn(RuleWeightPatchIn):
    """A keyword or name pattern: the weight override and/or `discover` (left out = unchanged)."""

    discover: bool | None = None


class RuleDiscoveryOut(BaseModel):
    """The rule's discovery term (design `department-discovery`): when it was last searched and the cases found."""

    term_id: uuid.UUID
    last_searched_at: datetime | None
    cases_found: int


class KeywordOut(BaseModel):
    id: uuid.UUID
    keyword: str
    office: OfficeRefOut
    weight_override: float | None
    effective_weight: float
    is_active: bool
    updated_at: datetime
    discover: bool
    discoverable: bool
    discovery: RuleDiscoveryOut | None = None
    applies_within_minutes: int | None = None
    rescore_dispatched: bool | None = Field(
        None, description="a save: the rescore was started at once (else the 15-minute beat picks it up)"
    )


class KeywordListOut(BaseModel):
    items: list[KeywordOut]
    total: int


class NamePatternIn(BaseModel):
    pattern: str = Field(min_length=1, max_length=300)
    kind: str = Field(pattern="^(exact|prefix|regex)$")
    office_code: str = Field(min_length=1, max_length=40)
    weight: float | None = None
    discover: bool | None = Field(
        None,
        description="Search the court (department discovery); never for a regex; left out = when discoverable",
    )


class NamePatternOut(BaseModel):
    id: uuid.UUID
    pattern: str
    kind: str
    office: OfficeRefOut
    weight_override: float | None
    effective_weight: float
    is_active: bool
    updated_at: datetime
    discover: bool
    discoverable: bool
    discovery: RuleDiscoveryOut | None = None
    applies_within_minutes: int | None = None
    rescore_dispatched: bool | None = Field(
        None, description="a save: the rescore was started at once (else the 15-minute beat picks it up)"
    )


class NamePatternListOut(BaseModel):
    items: list[NamePatternOut]
    total: int


class WatchIn(BaseModel):
    cnr: str = Field(min_length=16, max_length=16)
    office_code: str | None = Field(None, min_length=1, max_length=40)
    reason: str | None = Field(None, max_length=2000)
    weight: float | None = None


class WatchPatchIn(BaseModel):
    reason: str | None = Field(None, max_length=2000)
    weight: float | None = None


class WatchOut(BaseModel):
    id: uuid.UUID
    cnr: str
    case_ref: str | None
    office: OfficeRefOut
    reason: str | None
    weight_override: float | None
    effective_weight: float
    is_active: bool
    updated_at: datetime
    dossier_queued: bool | None = None
    rescore_dispatched: bool | None = Field(
        None, description="a save: the rescore was started at once (else the 15-minute beat picks it up)"
    )


class WatchListOut(BaseModel):
    items: list[WatchOut]
    total: int


class CaseScoreOut(BaseModel):
    office: OfficeRefOut
    score: float
    band: str | None
    signals: list[dict[str, Any]]
    computed_at: datetime
    engine_version: str


# ------------------------------------------------------------------------------------------------ inbox


class CaseLastListingOut(BaseModel):
    """The latest cause-list entry of a case (latest date, then the lowest item number)."""

    list_date: date
    list_type: str
    court_no: str | None
    sr_no: int


class NextHearingOrderOut(BaseModel):
    id: uuid.UUID
    order_no: str | None = Field(
        None, description="null for a court order uploaded on a case entered by hand"
    )
    order_date: date
    document_id: uuid.UUID | None


class NextHearingDiffersOut(BaseModel):
    """An exact date read from the latest order that differs from the court's record (the court's record is used)."""

    date: date
    order: NextHearingOrderOut | None


class NextHearingOut(BaseModel):
    """The case's one next hearing (design `next-date-direct`, decisions 4, 5 and 8), made on the server and read by
    every screen: the court's record (`court`), a date read from the latest order (`order`, exact; `around`, a period,
    qualified or returnable date counted from the order; `confirmed`, a reading a person confirmed earlier), or a
    date entered by hand where the court gave none (`manual`). Court information: shown to every reader of the
    case."""

    date: date
    basis: Literal["court", "order", "around", "confirmed", "manual"]
    approximate: bool = Field(description="true exactly when basis is `around`")
    basis_words: str | None = Field(
        description="the words of an around date as the order puts them: `after 3 weeks`, `after 15.12.2026`"
    )
    order: NextHearingOrderOut | None
    rule: str | None
    differs: NextHearingDiffersOut | None
    corrected: bool = Field(
        default=False,
        description=(
            "true for a `manual` date that corrects a misread order: its order has a reading marked wrong; false for "
            "a plain entry where the court gave no date and for every other basis"
        ),
    )


class NextHearingDetailOut(NextHearingOut):
    """The case page's form: the court's sentence, the court's own date (for the discrepancy sentence) and the time
    of an open report of a wrong reading."""

    phrase: str | None = None
    court_date: date | None = None
    reported_at: datetime | None = None


class CaseSummaryOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    cnr: str | None
    case_no_text: str | None
    is_provisional: bool
    petitioner_summary: str | None
    respondent_summary: str | None
    status: str
    next_hearing: NextHearingOut | None
    last_listed_on: date | None
    last_listing: CaseLastListingOut | None
    closed: bool | None = Field(
        None,
        description="the department closed the case (design close-case); null when the caller cannot open the case",
    )
    manual_entry: bool = Field(
        False,
        description="the case was entered by hand and is not linked to a court record (design manual-case-entry, "
        "decision 35): its number is as entered",
    )
    court_family: Literal["hc", "dc"] | None = Field(
        None, description="the court's NAPIX family; null for a court or forum ASLMS cannot check"
    )


class RecommendationOut(BaseModel):
    id: uuid.UUID
    case: CaseSummaryOut
    office_code: str | None
    score: float
    band: str
    status: str
    origin: str
    signals: list[dict[str, Any]]
    suggested_by_office_code: str | None
    reason: str | None
    created_at: datetime
    acted_at: datetime | None
    current_owner_code: str | None


class RecommendationListOut(BaseModel):
    items: list[RecommendationOut]
    total: int


class StageBriefOut(BaseModel):
    """The case's current stage (its latest `case_stages` row)."""

    stage: str
    label: str
    phase: str | None


class CustodyHolderBriefOut(BaseModel):
    full_name: str
    designation: str | None = None


class CustodySentByOut(BaseModel):
    name: str | None
    designation: str | None
    office_code: str | None


class CustodyBriefOut(BaseModel):
    """Where the file is, for a list row (design portal-ui-redesign, A1): no remark (custody-workflow decision 25
    keeps it on the case's custody card). `with_me` is relative to the caller."""

    holder_office: OfficeRefOut | None
    holder_user: CustodyHolderBriefOut | None
    with_me: bool
    pending_action: str
    pending_action_label: str
    since: datetime
    due_date: date | None
    overdue: bool
    overdue_days: int
    due_soon: bool = Field(
        False,
        description="not overdue and due within `request_due_soon_days` (IST), the custody card's window "
        "(design case-inbox-merge, decision 2)",
    )
    sent_by: CustodySentByOut | None = Field(
        None, description="the current leg's actor snapshot: who sent the file (design case-inbox-merge)"
    )


class AllotmentOut(BaseModel):
    unit: OfficeRefOut | None
    officer: UserRefOut | None


class OwnershipOut(BaseModel):
    id: uuid.UUID
    case: CaseSummaryOut
    office_code: str | None
    role: str
    status: str
    unit: OfficeRefOut | None
    officer: UserRefOut | None
    claimed_at: datetime
    allotted_at: datetime | None
    released_at: datetime | None
    release_reason: str | None
    # design portal-ui-redesign, A3: on the Claimed list's items (null elsewhere)
    stage: StageBriefOut | None = None
    custody: CustodyBriefOut | None = None


class MyCaseOut(BaseModel):
    """One row of the caller's own cases (design portal-ui-redesign, A1). `reasons`: which of `allotted`,
    `file` and `claimed` put the row here."""

    case: CaseSummaryOut
    owner_code: str | None
    stage: StageBriefOut | None
    custody: CustodyBriefOut | None
    allotment: AllotmentOut | None
    reasons: list[str]


class MyCaseListOut(BaseModel):
    items: list[MyCaseOut]
    total: int


class MyCaseCountsOut(BaseModel):
    working: int
    files: int
    all: int
    claimed: int
    disposed: int
    all_open: int = Field(0, description="`all` without the closed cases (design close-case)")
    all_closed: int = Field(0, description="the closed cases of `all` (design close-case)")


class OwnershipListOut(BaseModel):
    items: list[OwnershipOut]
    total: int


class PoolCaseOut(BaseModel):
    case: CaseSummaryOut
    best_score: float | None
    best_office_code: str | None
    # The best score's band on the current thresholds (design portal-screen-fixes-work, decision 20).
    best_band: Literal["high", "medium"] | None = None
    dismissed_by: list[str]


class PoolListOut(BaseModel):
    items: list[PoolCaseOut]
    total: int


class TransferOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    case: CaseSummaryOut
    from_office_code: str | None
    to_office_code: str | None
    status: str
    reason: str | None
    stay_as_watcher: bool
    decision_note: str | None
    requested_by: UserRefOut | None
    requested_at: datetime
    decided_by: UserRefOut | None
    decided_at: datetime | None
    withdrawn_at: datetime | None


class TransferListOut(BaseModel):
    items: list[TransferOut]
    total: int


class InboxCountsOut(BaseModel):
    office_code: str | None = None
    recommended_high: int | None
    recommended_medium: int | None
    claimed_active: int | None
    claimed_disposed: int | None
    # design close-case, decision 17: claimed_open + claimed_closed = claimed_active + claimed_disposed
    claimed_open: int | None = None
    claimed_closed: int | None = None
    transfers_in_open: int | None
    pool_with_hearing_7d: int | None
    # design portal-ui-redesign, A4: the caller reads this department whole (cases.claim or cases.allot in their
    # membership there, or cases.view_all)
    whole_department: bool = False


class InboxCountsListOut(BaseModel):
    departments: list[InboxCountsOut]


# ------------------------------------------------------------------------------------------------ ownership


class OwnershipActionsOut(BaseModel):
    """Which ownership actions the caller may take on the case now (computed by the actions' own checks; the
    API still decides on every call). `claim_departments`: the caller's departments that may claim; for the
    super admin null ("any active department") only while the case is in the pool, else the recommended
    departments that do not hold it. Each `*_departments` list names the caller's departments for which that
    action passes with the department named; `transfer_from` is the department a transfer would come from."""

    claim: bool
    claim_departments: list[str] | None
    dismiss: bool
    dismiss_departments: list[str]
    suggest: bool
    suggest_departments: list[str]
    allot: bool
    allot_departments: list[str]
    take_over: bool
    take_over_departments: list[str]
    stop_watching: bool
    stop_watching_departments: list[str]
    request_transfer: bool
    transfer_from: str | None
    withdraw_transfer: bool
    decide_transfer: bool


class CaseOwnershipViewOut(BaseModel):
    primary: OwnershipOut | None
    watchers: list[OwnershipOut]
    recommendations: list[RecommendationOut]
    open_transfer: TransferOut | None
    actions: OwnershipActionsOut


class ClaimIn(BaseModel):
    office_code: str | None = Field(
        None,
        min_length=1,
        max_length=40,
        description="the department to act for: one the caller has a membership in (the super admin: any)",
    )
    unit_code: str | None = Field(None, min_length=1, max_length=40)
    officer_user_id: uuid.UUID | None = None
    note: str | None = Field(None, max_length=500)


class DismissIn(BaseModel):
    office_code: str | None = Field(
        None,
        min_length=1,
        max_length=40,
        description="the department to act for: one the caller has a membership in (default: decision 6)",
    )
    reason: str | None = Field(None, max_length=500)


class SuggestIn(BaseModel):
    office_code: str = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=1, max_length=500)
    from_office_code: str | None = Field(
        None,
        min_length=1,
        max_length=40,
        description="the department the suggestion comes from: one the caller has a membership in "
        "(default: decision 6)",
    )


class SuggestOut(BaseModel):
    own: RecommendationOut | None
    target: RecommendationOut
    target_already_recommended: bool


class AllotIn(BaseModel):
    """Fields left out are not changed; null clears."""

    office_code: str | None = Field(
        None,
        min_length=1,
        max_length=40,
        description="the department to act for: one the caller has a membership in (default: decision 6)",
    )
    unit_code: str | None = Field(None, min_length=1, max_length=40)
    officer_user_id: uuid.UUID | None = None


class TakeOverIn(BaseModel):
    office_code: str | None = Field(
        None,
        min_length=1,
        max_length=40,
        description="the department to act for: one the caller has a membership in (default: decision 6)",
    )
    expected_officer_user_id: uuid.UUID | None = None
    reason: str | None = Field(None, max_length=500)


class TakeOverOut(OwnershipOut):
    taken_from: UserRefOut | None


class StopWatchingIn(BaseModel):
    office_code: str | None = Field(
        None,
        min_length=1,
        max_length=40,
        description="the department to act for: one the caller has a membership in (default: decision 6)",
    )
    reason: str = Field(min_length=1, max_length=500)


class TransferRequestIn(BaseModel):
    to_office_code: str = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=1, max_length=500)
    stay_as_watcher: bool = False


class TransferDecisionIn(BaseModel):
    note: str | None = Field(None, max_length=500)


# ------------------------------------------------------------------------------------------------ cases (cases-api)


class CaseSearchItemOut(BaseModel):
    """A row of `/cases` and `/cases/search`: court-public summary data of any case, plus what the caller may
    do with it. `visible` says whether the detail endpoints will answer."""

    case: CaseSummaryOut
    visible: bool
    owner_office_code: str | None
    in_pool: bool
    claimable: bool
    match: str | None = None
    dossier_status: str
    dossier_fetched_at: datetime | None = None


class CaseSearchListOut(BaseModel):
    items: list[CaseSearchItemOut]
    total: int
    total_capped: bool = False


class CaseIdentityOut(BaseModel):
    cnr: str | None
    court_est_name: str | None
    case_type_id: uuid.UUID | None
    case_type_text: str | None
    reg_no: int | None
    reg_year: int | None
    case_no_text: str | None
    filing_case_type_id: uuid.UUID | None
    filing_case_type_text: str | None
    filing_no: int | None
    filing_year: int | None
    filing_no_text: str | None
    filing_date: date | None
    registration_date: date | None
    date_first_list: date | None


class CaseStatusOut(BaseModel):
    status: str
    disposal_date: date | None
    disposal_nature: str | None
    disposal_type: str | None
    short_order: str | None
    date_filing_disp: date | None
    reason_for_rej: str | None
    date_judgement_pronounced: date | None
    date_judgement_reserved: date | None
    goshwara_no: str | None
    next_hearing_date: date | None
    next_purpose: str | None
    last_hearing_date: date | None


class CaseClassificationOut(BaseModel):
    bench_id: uuid.UUID | None
    napix_bench_id: int | None
    bench_name: str | None
    bench_type_code: int | None
    coram: str | None
    coram_designation: str | None
    judicial_branch: str | None
    category: str | None
    category_code: int | None
    sub_category: str | None
    # the District Court paths (design manual-case-entry, round 2; addendum §F.2); null for a High Court case
    ci_cri: int | None = Field(None, description="the District Court's civil (2) or criminal (3) code")
    court_no: str | None = Field(None, description="the District Court's court number")


class CasePlaceOut(BaseModel):
    state_id: uuid.UUID | None
    district_id: uuid.UUID | None
    state_name_as_listed: str | None
    district_name_as_listed: str | None
    filing_state_code: int | None
    filing_district_code: int | None
    fir_no: str | None
    fir_year: int | None
    police_station: str | None
    police_st_code: str | None
    uniform_code: str | None
    main_matter_text: str | None


class CasePartiesAsPrintedOut(BaseModel):
    petitioner_summary: str | None
    respondent_summary: str | None
    pet_advocate: str | None
    res_advocate: str | None
    # the District Court's masking flags, kept as given (addendum §F.2); null for a High Court case
    hide_pet_name: bool | None = None
    hide_res_name: bool | None = None
    hide_party_names: bool | None = None


class CasePortalOut(BaseModel):
    is_provisional: bool
    is_tracked: bool
    first_seen_source: str
    last_full_refresh_at: datetime | None
    last_status_refresh_at: datetime | None
    dossier_stale: bool
    merged_into_case_id: uuid.UUID | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None


class CourtRefOut(BaseModel):
    est_code: str | None = Field(None, description="null for a court or forum without a NAPIX family")
    name: str


class BenchRefOut(BaseModel):
    bench_id: int
    judge_names: str | None
    bench_name: str | None


class PartyOut(BaseModel):
    role: str
    party_no: int
    name: str
    address: str | None
    has_legal_heir: bool | None
    is_current: bool


class AdvocateOut(BaseModel):
    side: str
    name_as_listed: str
    counsel_code: str | None
    bar_reg_no: str | None
    is_current: bool


class PartiesOut(BaseModel):
    parties: list[PartyOut]
    advocates: list[AdvocateOut]


class ActOut(BaseModel):
    act_name_as_listed: str
    national_act_code: str | None
    section: str | None


class LowerCourtOut(BaseModel):
    level: str
    court_name: str | None
    case_no_text: str | None
    decision_date: date | None


class ApplicationOut(BaseModel):
    ia_number: str
    party_name: str | None
    status: str | None
    filing_date: date | None


class ObjectionOut(BaseModel):
    seq: int
    objection: str | None
    scrutiny_date: date
    compliance_by_date: date | None
    receipt_date: date | None


class CourtTransferOut(BaseModel):
    transfer_date: date | None
    from_court_text: str | None
    to_court_text: str | None


class WritInfoOut(BaseModel):
    appellate_case_number: str
    appellate_authority: str | None


class PrimaryOwnerOut(BaseModel):
    office_code: str | None
    office_name: str | None
    unit: OfficeRefOut | None
    officer: UserRefOut | None
    claimed_at: datetime


class CaseOwnershipCompactOut(BaseModel):
    primary: PrimaryOwnerOut | None
    watchers: list[str]


class CustodyHolderOut(BaseModel):
    id: uuid.UUID
    full_name: str
    designation: str | None = None


class CustodyCardOut(BaseModel):
    """Design custody-workflow, decision 25: the remark only for a working basis or a State-wide reader holding
    `cases.view_private_all` (design alerts-visibility-roles, decision 16)."""

    holder_office: OfficeRefOut | None
    holder_user: CustodyHolderOut | None
    pending_action: str
    pending_action_label: str
    since: datetime
    due_date: date | None
    overdue: bool
    overdue_days: int
    due_soon: bool = Field(
        False,
        description="not overdue and due within `request_due_soon_days` (IST), the window of `/custody/summary` "
        "(design case-workspace-admin, decision 19)",
    )
    sent_by: CustodySentByOut | None
    reason: str | None
    remark: str | None
    leg_seq_no: int | None
    can_send: bool
    can_recall: bool
    closed: bool = Field(
        False,
        description="the case is closed: nothing moves, so `can_send` and `can_recall` are false (close-case)",
    )


class StageBlockOut(BaseModel):
    stage: str
    label: str
    phase: str | None
    response_mode: str
    set_at: datetime
    office_code: str | None


class CourtDataOut(BaseModel):
    """Design data-collection-redesign, decision 55: what the case's court record lacks, counted from rows held, for
    every reader of the case; `update_running` is the id of an Update From the Court still running, or null."""

    orders_total: int
    orders_missing: int = Field(
        description="orders with no stored PDF that the court has not marked not available"
    )
    orders_not_available: int
    update_running: uuid.UUID | None = None


class CaseCountsOut(BaseModel):
    hearings: int
    orders: int
    listings: int
    documents: int
    links: int
    timeline: int
    notes: int
    my_drafts: int


class NextDateTargetOrderOut(BaseModel):
    id: uuid.UUID
    order_no: str | None = Field(
        None, description="null for a court order uploaded on a case entered by hand"
    )
    order_date: date


class NextDateTargetOut(BaseModel):
    """Design next-date-direct-followups-2, decision 3: the next date Report Wrong Next Date and Correct It act on:
    the latest order's reading, or a correction of it (`corrected` true), dated today or later."""

    id: uuid.UUID
    next_date: date
    corrected: bool = Field(description="true when the date in use was corrected by hand from the order")
    order: NextDateTargetOrderOut | None


class CaseWorkflowActionsOut(BaseModel):
    """Design portal-workflow, decision 20a: what the caller may do, from the checks the writes run. `note_mode`
    is `draft` when the caller's acting membership holds the file, `permanent` when they may write a note
    otherwise, `null` when they may not write one. `next_dates` (design portal-next-dates, decision 3): the caller
    may enter next dates on the case; false with `next_dates_blocked = "court_date_fixed"` while the court has given
    the next date (design next-date-direct, decision 6), or `"correction_stands"` while a correction of the latest
    order's reading is the case's next hearing (design next-date-direct-followups-2, decision 2).
    `next_date_report` / `next_date_correct` (decisions 17 to 19): the caller holds the function, may see the case and
    a reading of the latest order, or a standing correction of it, can be reported or corrected; `next_date_target`
    is that row when either is true (followups-2, decision 3), else null."""

    note_mode: Literal["draft", "permanent"] | None
    upload: bool
    set_stage: bool
    next_dates: bool
    next_dates_blocked: Literal["court_date_fixed", "correction_stands"] | None = None
    next_date_report: bool = False
    next_date_correct: bool = False
    next_date_target: NextDateTargetOut | None = None
    # design close-case, decision 20
    close: bool = False
    close_as: Literal["holder", "head", "super_admin"] | None = None
    close_blocked: Literal["not_disposed", "transfer_open"] | None = None
    reopen: bool = False
    reopen_blocked: Literal["not_own_department"] | None = None


class CaseClosedByOut(BaseModel):
    name: str | None
    designation: str | None
    office_code: str | None


class CaseClosureOut(BaseModel):
    """Design close-case, decision 20: the latest closure of the case. A remark's `ref_no` only when the caller may
    read that note."""

    closed_at: datetime
    closed_as: Literal["holder", "head", "super_admin"]
    closed_by: CaseClosedByOut
    office_code: str | None
    note_ref_no: str | None
    disposal_date: date | None
    reopened_at: datetime | None
    reopen_kind: Literal["automatic", "manual"] | None
    reopened_status: str | None
    reopened_by: CaseClosedByOut | None
    reopen_note_ref_no: str | None


class CaseCloseIn(BaseModel):
    remark: str = Field(max_length=2000)


class CaseReopenIn(BaseModel):
    reason: str = Field(max_length=2000)


# ------------------------------------------------------------------------------------------------ next dates


class NextDateOrderOut(BaseModel):
    id: uuid.UUID
    order_no: str | None = Field(
        None, description="null for a court order uploaded on a case entered by hand"
    )
    order_date: date
    document_id: uuid.UUID | None
    phrase: str | None = None
    rule: str | None = None


class NextDatePersonOut(BaseModel):
    name: str | None


class NextDateOut(BaseModel):
    """A next date (design `next-date-extraction`): read from an order, entered by hand (`NXT`), or from the court's
    current status. The note is shown to every reader of the case."""

    id: uuid.UUID
    ref_no: str | None
    next_date: date
    source: str
    confidence: float
    needs_review: bool
    review_status: str
    order: NextDateOrderOut | None
    note: str | None
    reviewed_by: NextDatePersonOut | None
    reviewed_at: datetime | None
    created_by: NextDatePersonOut | None
    created_at: datetime


class CaseNextDateOut(NextDateOut):
    effective: bool


class CaseNextDateListOut(BaseModel):
    items: list[CaseNextDateOut]
    total: int


class NextDateReviewOrderOut(BaseModel):
    id: uuid.UUID
    order_no: str | None = Field(
        None, description="null for a court order uploaded on a case entered by hand"
    )
    order_date: date
    document_id: uuid.UUID | None


class NextDateCaseOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    cnr: str | None
    case_no_text: str | None


class NextDateReviewItemOut(BaseModel):
    kind: Literal["confirm", "enter"]
    id: uuid.UUID = Field(description="the next date id for `confirm`, the order id for `enter`")
    case: NextDateCaseOut
    order: NextDateReviewOrderOut | None
    phrase: str | None
    rule: str | None
    next_date: date | None
    act_by: date
    reason: Literal["unclear", "none", "no_text", "marked_wrong"] | None = Field(
        None, description="why the order asks a person for the date (design next-date-direct, decision 9)"
    )
    alert_ref_no: str | None
    departments: list[str]


class NextDateReviewListOut(BaseModel):
    items: list[NextDateReviewItemOut]
    total: int


class NextDateConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NextDateRejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(None, max_length=300)
    next_date: date | None = Field(None, description="the correct date, entered as a manual next date (NXT)")


class NextDateRejectOut(BaseModel):
    rejected: NextDateOut
    entered: NextDateOut | None


class NextDateReportIn(BaseModel):
    """Design next-date-direct, decision 17: the reason is shown to the people who can correct the date."""

    model_config = ConfigDict(extra="forbid")
    reason: str = Field(..., max_length=300)


class NextDateReportOut(BaseModel):
    reported: bool
    alert_ref_no: str


class NextDateCorrectIn(BaseModel):
    """Design next-date-direct, decision 18: the reason, and the right date when the order shows it."""

    model_config = ConfigDict(extra="forbid")
    reason: str = Field(..., max_length=300)
    next_date: date | None = Field(None, description="the right date, entered as a manual next date (NXT)")


class NextDateCorrectOut(BaseModel):
    rejected: NextDateOut
    entered: NextDateOut | None
    next_hearing: NextHearingOut | None


class NextDateKeepIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(None, max_length=300)


class NextDateKeepOut(BaseModel):
    kept: bool


class NextDateEnterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    next_date: date
    note: str | None = Field(
        None, max_length=300, description="shown to everyone who can see the case: no internal remarks"
    )
    order: uuid.UUID | None = Field(None, description="an order of the case the date answers")


class CaseDetailOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    identity: CaseIdentityOut
    status: CaseStatusOut
    classification: CaseClassificationOut
    place: CasePlaceOut
    parties_as_printed: CasePartiesAsPrintedOut
    portal: CasePortalOut
    court: CourtRefOut | None
    bench: BenchRefOut | None
    parties: list[PartyOut]
    advocates: list[AdvocateOut]
    acts: list[ActOut]
    lower_courts: list[LowerCourtOut]
    applications: list[ApplicationOut]
    objections: list[ObjectionOut]
    court_transfers: list[CourtTransferOut]
    writ_info: list[WritInfoOut]
    ownership: CaseOwnershipCompactOut
    custody: CustodyCardOut | None
    stage: StageBlockOut | None
    access_basis: list[str]
    claimable: bool
    dossier_status: str
    merged_into_ref_no: str | None
    counts: CaseCountsOut
    workflow: CaseWorkflowActionsOut
    next_hearing: NextHearingDetailOut | None = None
    next_date_from_orders: NextDateOut | None = None
    next_dates_to_review: int = 0
    closure: CaseClosureOut | None = None
    manual_entry: bool = Field(
        False,
        description="the case was entered by hand and is not linked to a court record (design manual-case-entry, "
        "decision 35); the entry is at `GET /cases/{id}/entry`",
    )
    court_family: Literal["hc", "dc"] | None = Field(
        None, description="the court's NAPIX family; null for a court or forum ASLMS cannot check"
    )
    court_data: CourtDataOut | None = None


class CaseUpdateOut(BaseModel):
    """Design data-collection-redesign, decisions 52-53: the request queued (202), or the one already running (200,
    `already_running`). When the court's hourly limit is used up the work still waits in the queue and
    `resumes_at` says when it runs."""

    request_id: uuid.UUID
    already_running: bool
    window_remaining: int | None
    limit_used_up: bool = False
    resumes_at: datetime | None = None
    family: Literal["hc", "dc"] = "hc"


class CaseUpdateOrdersStepOut(BaseModel):
    stored: int
    total: int
    not_available: int
    waiting: int = 0
    failed: int = 0


class CaseUpdateStepsOut(BaseModel):
    details: str | None = Field(
        None,
        description="the case-details step: `waiting`, `waiting_retry`, `fetching`, `done`, `failed` or `not_found`; "
        "null when the request holds no case details (Fetch Order) or there is no request",
    )
    orders: CaseUpdateOrdersStepOut


class CaseUpdateWindowOut(BaseModel):
    remaining: int | None
    next_reset_at: datetime | None
    limit_used_up: bool
    resumes_at: datetime | None
    family: Literal["hc", "dc"]


class CaseUpdateStateOut(BaseModel):
    """Design data-collection-redesign, decision 56: the case's latest Update From the Court of the last hour, or the
    case-page request asked for; `request_id` null when there is none."""

    request_id: uuid.UUID | None
    kind: Literal["case", "order"] | None
    asked_at: datetime | None
    states: dict[str, int]
    finished: bool
    steps: CaseUpdateStepsOut
    details_fetched_at: datetime | None
    window: CaseUpdateWindowOut


class HearingOut(BaseModel):
    business_date: date | None
    hearing_date: date | None
    purpose: str | None
    bench_text: str | None
    judge_designation: str | None
    causelist_type: str | None
    next_date: date | None
    business_text: str | None
    short_order_text: str | None
    case_number_text: str | None
    source: str
    # design show-business-new-hearings, decision 11: the Show Business check of the row's (case, date); null when
    # never asked (an older hearing, a forum case, the feature off)
    business_state: Literal["given", "waiting", "not_given"] | None = None
    business_next_ask_on: date | None = None  # only while `waiting`


class HearingListOut(BaseModel):
    items: list[HearingOut]
    total: int
    total_all: int | None = Field(
        None, description="with `q`: the count without it; null when no `q` was sent"
    )


class OrderReadingBrief(BaseModel):
    """Design order-sections, "API": the tags of an order's current reading for the Orders list."""

    layout: Literal["template", "whole"]
    form: Literal["interim", "final", "judgment"]
    procedural: bool
    registrar: bool
    outcome: Literal["allowed", "partly_allowed", "dismissed", "disposed_of", "withdrawn", "closed"] | None
    body_chars: int
    parts: list[str] = Field(description="the parts found, in order; empty when the body is one part")
    has_compliance_directions: bool
    common_order: bool
    printed_case_no: str | None = Field(None, description="the case number printed on a common order")


class SpanTxt(BaseModel):
    """Shared by the reading's items: the PDF page and the `[start, end)` span in `body_text`."""

    page: int | None = None
    txt: list[int] | None = None


class OrderOutcomeOut(SpanTxt):
    value: Literal["allowed", "partly_allowed", "dismissed", "disposed_of", "withdrawn", "closed"]
    text: str


class OrderParagraphOut(SpanTxt):
    label: str | None = None
    part: str


class OrderPartOut(SpanTxt):
    part: str


class OrderPeriodOut(BaseModel):
    n: int
    unit: Literal["days", "weeks", "months"]
    from_: Literal["order_date", "receipt_of_copy", "other", "none"] = Field(alias="from")
    phrase: str

    model_config = ConfigDict(populate_by_name=True)


class OrderDirectionOut(SpanTxt):
    kind: Literal["compliance", "procedural"]
    text: str
    addressee: str | None = None
    period: OrderPeriodOut | None = None
    due_on: date | None = None


class OrderActOut(SpanTxt):
    act: str
    provisions: list[str]
    kind: Literal["section", "article", "rule", "order"]
    count: int


class OrderJudgmentCitedOut(SpanTxt):
    citation: str
    reporter: str
    year: int | None = None
    case_name: str | None = None
    count: int


class OrderNextDateSpanOut(BaseModel):
    txt: list[int] | None = Field(
        None, description="the next-date sentence's span in `body_text`, when found"
    )
    phrase: str | None = Field(None, description="the stored next-date sentence")


class OrderCommonOut(BaseModel):
    printed_case_no: str | None = None


class OrderMadeFromOut(BaseModel):
    document_id: uuid.UUID
    pdf_sha256: str
    parser_version: int
    parsed_at: datetime


class OrderSectionsOut(BaseModel):
    """`GET /cases/{ref}/orders/{order_id}/sections` (design order-sections, decision 19): "What the Order Says",
    read by rules from the stored text, every item with its PDF page and its span in `body_text`."""

    order_id: uuid.UUID
    layout: Literal["template", "whole"]
    form: Literal["interim", "final", "judgment"]
    heading: str | None = None
    oral: bool
    cav: bool
    printed_date: date | None = None
    author: str | None = None
    neutral_citation: str | None = None
    registrar: bool
    procedural: bool
    flags: list[str]
    outcome: OrderOutcomeOut | None = None
    body_text: str
    paragraphs: list[OrderParagraphOut]
    parts: list[OrderPartOut]
    directions: list[OrderDirectionOut]
    acts: list[OrderActOut]
    judgments: list[OrderJudgmentCitedOut]
    next_date: OrderNextDateSpanOut
    common_order: OrderCommonOut | None = None
    made_from: OrderMadeFromOut


class OrderOut(BaseModel):
    id: uuid.UUID
    order_no: str | None = Field(
        None,
        description="the court's order number; null for a court order uploaded to a case entered by hand",
    )
    order_date: date
    kind: str
    order_details: str | None
    order_judge_name: str | None
    date_judgement_pronounced: date | None
    date_judgement_reserved: date | None
    is_reportable: bool | None
    download_status: str
    document_id: uuid.UUID | None
    text_status: str | None = None
    page_count: int | None = None
    next_date_status: str | None = None
    next_date_found: date | None = None
    next_date_rule: str | None = None
    next_date_phrase: str | None = None
    reading: OrderReadingBrief | None = Field(
        None,
        description="the order's reading by rules (design order-sections, decision 20); null unless `reading_state` "
        "is `read`",
    )
    reading_state: (
        Literal["read", "not_read_yet", "scanned", "text_failed", "reading_failed", "withheld"] | None
    ) = Field(
        None,
        description="the reading's state as the caller may know it (design order-sections-review-advisories, "
        "decision 15): `withheld` when the caller may not open the order's PDF (decided first); null when the "
        "order has no stored PDF",
    )
    source: Literal["napix", "upload"] = Field(
        "napix",
        description="`upload` for a court order an officer uploaded to a case entered by hand (design "
        "manual-case-entry, decision 44)",
    )
    uploaded_by_office: OfficeRefOut | None = Field(
        None,
        description='the office that uploaded the order (shown as "Uploaded by <office name>"); null otherwise',
    )


class OrderListOut(BaseModel):
    items: list[OrderOut]
    total: int
    total_all: int | None = Field(
        None, description="with `q`: the count without it; null when no `q` was sent"
    )


class ListingOut(BaseModel):
    list_date: date
    list_type: str
    bench_label: str | None
    bench_id: int | None
    court_no: str | None
    sr_no: int
    printed_sr: str | None
    section: str | None
    is_connected: bool
    counsel_codes: list[str]
    remarks: str | None
    source: str
    # design court-data-freshness, decision 17: a row of a list replaced by a corrected list
    superseded: bool = False
    list_version: int = 1


class ListingListOut(BaseModel):
    items: list[ListingOut]
    total: int
    total_all: int | None = Field(
        None, description="with `q`: the count without it; null when no `q` was sent"
    )


class LinkOut(BaseModel):
    direction: str
    kind: str
    case_no_text: str | None
    cnr: str | None
    filing_number_text: str | None
    source: str
    case: CaseSummaryOut | None
    visible: bool


class LinkListOut(BaseModel):
    items: list[LinkOut]


class GraphNodeOut(BaseModel):
    key: str
    case: CaseSummaryOut | None
    case_no_text: str | None
    visible: bool


class GraphEdgeOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    kind: str


class LinkGraphOut(BaseModel):
    nodes: list[GraphNodeOut]
    edges: list[GraphEdgeOut]
    truncated: bool


class TimelineOut(BaseModel):
    type: str
    label: str
    icon_key: str | None
    occurred_at: datetime
    actor_name: str | None
    payload: dict[str, Any]


class TimelineListOut(BaseModel):
    items: list[TimelineOut]
    total: int
    total_all: int | None = Field(
        None, description="with `q`: the count without it; null when no `q` was sent"
    )


class CourtSearchCnrIn(BaseModel):
    kind: Literal["cnr"]
    cnr: str = Field(min_length=16, max_length=16, pattern=r"^[A-Za-z]{4}\d{12}$")


class CourtSearchCaseNumberIn(BaseModel):
    kind: Literal["case_number"]
    case_type: str = Field(min_length=1, max_length=60, description="short name (WP(C)) or the master's code")
    reg_no: int = Field(ge=1, le=9_999_999)
    reg_year: int = Field(ge=1950, le=2100)


class CourtSearchPartyIn(BaseModel):
    kind: Literal["party"]
    name: str = Field(
        min_length=3,
        max_length=200,
        pattern=r"^[A-Za-z0-9 .,'&()/-]+$",
        description="letters, digits, spaces and . , ' & ( ) / - (never | or =, the gateway's separators)",
    )
    reg_year: int = Field(ge=1950, le=2100)
    pend_disp: Literal["P", "D", "both"] = "P"


class CourtSearchAdvocateIn(BaseModel):
    """Search by Advocate Name (design `search-court-advocate-filing`, decision 6): the court matches part of a
    name and ignores the honorific (probe P3, P4); the year is required (P2: 606)."""

    kind: Literal["advocate"]
    name: str = Field(
        min_length=3,
        max_length=99,
        pattern=r"^[A-Za-z0-9 .,'&()/-]+$",
        description="letters, digits, spaces and . , ' & ( ) / - (never | or =, the gateway's separators)",
    )
    reg_year: int = Field(ge=1950, le=2100)
    pend_disp: Literal["P", "D", "both"] = "P"


class CourtSearchFilingIn(BaseModel):
    """Search by Filing Number (design `search-court-advocate-filing`, decision 5)."""

    kind: Literal["filing"]
    case_type: str = Field(min_length=1, max_length=60, description="short name (WP(C)) or the master's code")
    fil_no: int = Field(ge=1, le=9_999_999)
    fil_year: int = Field(ge=1950, le=2100)


CourtSearchIn = Annotated[
    CourtSearchCnrIn
    | CourtSearchCaseNumberIn
    | CourtSearchFilingIn
    | CourtSearchPartyIn
    | CourtSearchAdvocateIn,
    Field(discriminator="kind"),
]


class UnmatchedRowOut(BaseModel):
    type_name: str | None = None
    reg_no: str | None = None
    reg_year: str | None = None
    pet_name: str | None = None
    res_name: str | None = None


class CourtSearchOut(BaseModel):
    source: str
    calls: int
    created: int
    items: list[CaseSearchItemOut]
    unmatched: list[UnmatchedRowOut]
    # an advocate search (design safety-fixes, decision 14): distinct CNRs the court returned, new cases being added
    # in the background, new cases beyond the cap that were not stored; 0 for the other kinds
    court_cases: int = 0
    queued: int = 0
    not_stored: int = 0


class ErrorOut(BaseModel):
    code: str
    message: str
    retry_after: int | None = None


# ------------------------------------------------------------------------------------------------ documents


class DocumentOfficeOut(BaseModel):
    code: str
    name: str


class DocumentUploaderOut(BaseModel):
    name: str
    designation: str | None = None
    office_code: str | None = None


class DocumentOrderOut(BaseModel):
    id: uuid.UUID
    order_no: str | None = Field(
        None, description="null for a court order uploaded on a case entered by hand"
    )
    order_date: date
    kind: str


class DocumentCaseOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    cnr: str | None
    case_no_text: str | None


class DocumentOut(BaseModel):
    id: uuid.UUID
    ref_no: str | None
    kind: str
    doc_type: str
    doc_type_label: str
    doc_group: str
    doc_date: date | None
    description: str | None
    original_filename: str | None
    mime: str
    size_bytes: int
    visibility: str
    office: DocumentOfficeOut | None
    uploaded_by: DocumentUploaderOut | None
    uploaded_at: datetime
    virus_scan_status: str
    text_status: str
    page_count: int | None
    text_extracted_at: datetime | None
    sourcetrace_status: str
    sourcetrace_ingested_at: datetime | None = None
    assistant_available: bool
    archived_at: datetime | None
    archive_reason: str | None
    order: DocumentOrderOut | None
    case: DocumentCaseOut | None
    can_manage: bool


class DocumentListOut(BaseModel):
    items: list[DocumentOut]
    total: int
    total_all: int | None = Field(
        None, description="with `q`: the count without it; null when no `q` was sent"
    )


class DocumentTypeOut(BaseModel):
    code: str
    label: str
    doc_group: str
    group_choosable: bool


class UploadLimitsOut(BaseModel):
    """Design portal-workflow, decision 20e: `UPLOAD_MAX_BYTES` and the permitted extensions, for the portal's
    pre-checks (the API still decides by content)."""

    max_bytes: int
    extensions: list[str]


class DocumentTypesOut(BaseModel):
    items: list[DocumentTypeOut]
    upload: UploadLimitsOut


class DocumentSearchItemOut(BaseModel):
    document: DocumentOut
    case: CaseSummaryOut | None
    snippet: str | None
    rank: float


class DocumentSearchOut(BaseModel):
    items: list[DocumentSearchItemOut]
    total: int


class DocumentVisibilityIn(BaseModel):
    visibility: str = Field(..., pattern="^(case_scope|counsel_shared|private_to_office)$")


class DocumentArchiveIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


# ------------------------------------------------------------------------------------------------ alerts


class AlertCaseOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    cnr: str | None
    case_no_text: str | None


class AlertItemOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    kind: str
    kind_label: str
    severity: str
    status: str
    title: str
    summary: str  # the title without its case number (design portal-screen-fixes-work, decision 19)
    body: str | None
    due_at: datetime | None
    case: AlertCaseOut | None
    ticket_ref: str | None = None
    request_ref: str | None = None  # a general_request alert's request (design general-requests, decision 25)
    data: dict[str, Any]
    notified_at: datetime | None
    read_at: datetime | None
    acknowledged_by: UserRefOut | None
    acknowledged_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    can_act: bool  # design portal-workflow, decision 20d: Acknowledge / Done may be offered
    case_visible: bool  # design portal-files-alerts, decision 6: the caller can open the case now


class AlertDetailOut(AlertItemOut):
    recipients_count: int


class AlertListOut(BaseModel):
    items: list[AlertItemOut]
    total: int


class AlertOpenCountsOut(BaseModel):
    critical: int
    high: int
    normal: int


class AlertCountsOut(BaseModel):
    unread: int
    open: AlertOpenCountsOut


class AlertNoteIn(BaseModel):
    note: Annotated[str | None, Field(max_length=500)] = None


class AlertsReadIn(BaseModel):
    alert_ids: list[uuid.UUID] | None = None
    all: bool = False


class AlertsReadOut(BaseModel):
    marked: int


class CalendarItemOut(BaseModel):
    date: date
    case: AlertCaseOut
    source: str
    court_no: str | None
    item_no: str | None
    purpose: str | None
    critical: bool
    this_week: bool
    # design next-date-direct, decision 10: where the date comes from
    basis: str | None = None
    approximate: bool = False
    basis_words: str | None = None
    order_date: date | None = None


class CalendarOut(BaseModel):
    items: list[CalendarItemOut]


class MyCalendarItemOut(BaseModel):
    """One of the caller's dates (design `portal-ui-redesign`, A6): a hearing of their case, a due date of a file
    they hold, or a next date waiting for their confirmation; the fields of the other kinds are null."""

    date: date
    kind: Literal["hearing", "action_due", "confirm"]
    case: AlertCaseOut
    critical: bool
    court_no: str | None = None
    item_no: str | None = None
    purpose: str | None = None
    source: str | None = None
    this_week: bool | None = None
    pending_action: str | None = None
    pending_action_label: str | None = None
    overdue: bool | None = None
    next_date_id: uuid.UUID | None = None
    # design next-date-direct, decision 10 (hearings only)
    basis: str | None = None
    approximate: bool = False
    basis_words: str | None = None
    order_date: date | None = None


class MyCalendarOut(BaseModel):
    items: list[MyCalendarItemOut]


class InAppPrefOut(BaseModel):
    enabled: bool


class EmailPrefOut(BaseModel):
    enabled: bool
    digest: str
    critical_only: bool


class SmsPrefOut(BaseModel):
    available: bool


class NotificationPreferencesOut(BaseModel):
    in_app: InAppPrefOut
    email: EmailPrefOut
    sms: SmsPrefOut


class EmailPrefIn(BaseModel):
    enabled: bool | None = None
    digest: str | None = None
    critical_only: bool | None = None


class InAppPrefIn(BaseModel):
    enabled: bool | None = None


class NotificationPreferencesIn(BaseModel):
    email: EmailPrefIn | None = None
    in_app: InAppPrefIn | None = None
    sms: dict[str, Any] | None = None


# ------------------------------------------------------------------------------------------------ memberships


class MembershipOfficeOut(BaseModel):
    code: str
    name: str
    kind: str


class MembershipOut(BaseModel):
    """One office a person serves in, with its designation and user type (design `user-memberships`)."""

    id: uuid.UUID
    office: MembershipOfficeOut
    department_code: str | None
    designation: str | None
    designation_id: uuid.UUID | None = None
    role: Role
    is_primary: bool
    is_active: bool = True
    valid_from: date | None = None
    valid_to: date | None = None
    end_reason: str | None = None
    functions: list[Permission] | None = None


class MembershipIn(BaseModel):
    office: str = Field(min_length=1, max_length=40, description="the office code")
    role: Role
    designation: str | None = Field(None, max_length=200)
    designation_id: uuid.UUID | None = None


class MembershipPatchIn(BaseModel):
    designation: str | None = Field(None, max_length=200)
    designation_id: uuid.UUID | None = None
    role: Role | None = None


class ExitAssignmentIn(BaseModel):
    key: str = Field(min_length=1, max_length=200)
    to_membership: uuid.UUID
    pending_action: str | None = None
    due_date: date | None = None
    remark: str | None = Field(None, max_length=2000)


class MembershipEndIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    items_fingerprint: str | None = Field(None, max_length=64)
    assignments: list[ExitAssignmentIn] = Field(default_factory=list)


class ExitCaseOut(BaseModel):
    ref_no: str
    case_no: str | None
    cnr: str | None
    court: str | None
    owning_department: str | None
    visible: bool


class ExitItemOut(BaseModel):
    key: str
    kind: str
    case: ExitCaseOut
    ownership_role: str | None = None
    pending_action: str | None = None
    due_date: date | None = None
    since: datetime | None = None
    leg_seq_no: int | None = None
    open_alerts: int


class ExitCountsOut(BaseModel):
    allotments: int
    files: int
    drafts: int
    open_alerts: int


class ExitTargetOut(BaseModel):
    membership: uuid.UUID
    name: str
    designation: str | None
    office_code: str
    role: Role


class ExitPreviewOut(BaseModel):
    items: list[ExitItemOut]
    counts: ExitCountsOut
    items_fingerprint: str
    targets: list[ExitTargetOut]
    primary_after: uuid.UUID | None


class ReassignedOut(BaseModel):
    key: str
    kind: str
    case_ref: str
    to_membership: uuid.UUID


class ExitResultCountsOut(BaseModel):
    allotments: int
    files: int
    notes_finalised: int
    alerts: int


class MembershipEndOut(BaseModel):
    membership: MembershipOut
    reassigned: list[ReassignedOut]
    counts: ExitResultCountsOut


class PrimaryMembershipIn(BaseModel):
    membership: uuid.UUID


class LookupMembershipOut(BaseModel):
    office_code: str
    designation: str | None
    role: Role


class UserLookupOut(BaseModel):
    id: uuid.UUID
    full_name: str
    memberships: list[LookupMembershipOut]


class MembershipFunctionsOut(BaseModel):
    membership_id: uuid.UUID
    role: Role
    type_functions: list[Permission]
    overrides: list[OverrideOut]
    effective: list[Permission]


class MembershipDocumentOut(BaseModel):
    id: uuid.UUID
    ref_no: str | None
    doc_type: str
    doc_date: date | None
    description: str | None
    ticket_ref: str | None
    archived: bool
    attached_by: str | None
    attached_at: datetime


class HeadIn(BaseModel):
    """The head of a department being created or reactivated (design `office-head-picker`, decision 6): an existing
    login, by `user_id` (the portal) or by exact `email` (the CLI), exactly one of the two, including a login with
    no office yet. The new-login fields (`full_name`, `password`, `mobile`) are retired and answer 422."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID | None = None
    email: EmailStr | None = None
    designation: str | None = Field(None, max_length=200)
    designation_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one_person(self) -> HeadIn:
        if (self.user_id is None) == (self.email is None):
            raise ValueError("name the head by exactly one of user_id or email")
        return self


class OfficeReactivateIn(BaseModel):
    head: HeadIn | None = None


class AdminSwapIn(BaseModel):
    incoming: dict[str, Any] = Field(
        description="{membership} | {user, designation?} | {email, password, full_name, designation?, mobile?}"
    )
    outgoing: Literal["dept_officer", "end"] = "dept_officer"
    reason: str = Field(min_length=3, max_length=500)
    items_fingerprint: str | None = Field(None, max_length=64)
    assignments: list[ExitAssignmentIn] | None = None


class AdminSwapOutgoingOut(BaseModel):
    membership: uuid.UUID | None
    reassigned: list[ReassignedOut] | None = None


class AdminSwapOut(BaseModel):
    admin: MembershipOut
    outgoing: AdminSwapOutgoingOut


# ------------------------------------------------------------------------------------------------ admin tickets


class TicketTargetOut(BaseModel):
    user_name: str | None
    designation: str | None
    role_from: str | None
    role_to: str | None


class TicketPersonOut(BaseModel):
    name: str | None
    designation: str | None
    office_code: str | None


class TicketItemOut(BaseModel):
    ref_no: str
    kind: str
    status: str
    department_code: str | None
    operation: str | None
    target: TicketTargetOut
    requested_by: TicketPersonOut
    created_at: datetime
    age_days: int
    documents_count: int
    decided_at: datetime | None


class TicketCountsOut(BaseModel):
    open: int
    open_by_kind: dict[str, int]
    open_by_department: dict[str, int]
    oldest_open_at: datetime | None
    departments_without_head: int | None = None


class TicketListOut(BaseModel):
    items: list[TicketItemOut]
    total: int
    total_all: int | None = None
    counts: TicketCountsOut


class TicketDocumentOut(BaseModel):
    id: uuid.UUID
    ref_no: str | None
    doc_type: str
    doc_date: date | None
    description: str | None
    original_filename: str | None
    mime: str
    size_bytes: int
    archived: bool
    archive_reason: str | None
    attached_by: str | None
    attached_at: datetime


class TicketDetailOut(TicketItemOut):
    payload: dict[str, Any]
    request_remark: str | None
    decision_remark: str | None
    result: dict[str, Any] | None
    decided_by: TicketPersonOut | None
    documents: list[TicketDocumentOut]
    outgoing_detail: dict[str, Any] | None
    can_approve: bool
    can_withdraw: bool
    can_attach: bool


class TicketRemarkIn(BaseModel):
    remark: str | None = Field(None, max_length=2000)


class TicketRejectIn(BaseModel):
    remark: str = Field(min_length=3, max_length=2000)


class TicketArchiveIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


# ------------------------------------------------------------------------------------------------ otp and profile


class LoginStepOut(BaseModel):
    step: Literal["otp"] = "otp"
    challenge_id: uuid.UUID
    purpose: str
    method: Literal["email", "totp"] = Field(
        "email",
        description="how the second step is proved (design totp-authenticator): totp for a login with the "
        "authenticator app switched on, else email",
    )
    recovery_allowed: bool = Field(
        False, description="a totp step with a live recovery code: the portal may offer Use a Recovery Code"
    )
    sent_to: str | None = Field(description="the masked address the code was e-mailed to; null for totp")
    expires_in: int
    resend_after: int


class OtpVerifyIn(BaseModel):
    challenge_id: uuid.UUID
    code: str = Field(pattern=r"^[0-9]{6}$")
    device_token: str | None = Field(None, max_length=200)
    device_label: str | None = Field(None, max_length=200)


class OtpResendIn(BaseModel):
    challenge_id: uuid.UUID


class ResetRequestIn(BaseModel):
    email: str = Field(min_length=1, max_length=254)


class ResetStepOut(BaseModel):
    challenge_id: uuid.UUID
    expires_in: int
    resend_after: int


class ResetConfirmIn(BaseModel):
    challenge_id: uuid.UUID
    code: str = Field(pattern=r"^[0-9]{6}$")
    new_password: str = Field(min_length=1, max_length=200)
    authenticator_code: str | None = Field(
        None,
        pattern=r"^[0-9]{6}$",
        description="the code from the authenticator app, required for a login with the app (design "
        "totp-authenticator, decision 16); without it 409 authenticator_code_required",
    )


# ------------------------------------------------------------------------------------------------ authenticator app


class RecoveryVerifyIn(BaseModel):
    challenge_id: uuid.UUID
    recovery_code: str = Field(
        min_length=1, max_length=40, description="XXXXX-XXXXX-XXXXX-XXXXX; case, spaces and dashes ignored"
    )
    device_token: str | None = Field(None, max_length=200)
    device_label: str | None = Field(None, max_length=200)


class RecoveryTokenOut(TokenOut):
    recovery_code: str = Field(description="the new recovery code, shown once; the used one has ended")


class AuthenticatorStateOut(BaseModel):
    available: bool = Field(description="the method is on for new set-ups and the server's key is usable")
    state: Literal["none", "pending", "active"]
    confirmed_at: datetime | None
    last_used_at: datetime | None
    has_recovery_code: bool
    can_replace_without_code: bool = Field(
        description="this session was opened with a recovery code, so a replacement needs no current code"
    )


class AuthenticatorSetupIn(BaseModel):
    current_code: str | None = Field(
        None, pattern=r"^[0-9]{6}$", description="a code from the current app, for a replacement"
    )


class AuthenticatorSetupOut(BaseModel):
    setup_id: uuid.UUID
    otpauth_uri: str = Field(description="the otpauth:// address of the new key; shown once, never again")
    key_text: str = Field(description="the key in groups of four letters, for typing into the app")
    qr_data_uri: str = Field(description="an SVG QR code of otpauth_uri as a data: address")
    issuer: str
    account: str
    expires_in: int
    attempts: int


class AuthenticatorConfirmIn(BaseModel):
    setup_id: uuid.UUID
    code: str = Field(pattern=r"^[0-9]{6}$")


class AuthenticatorConfirmOut(BaseModel):
    recovery_code: str = Field(description="shown once")
    authenticator: AuthenticatorStateOut


class AuthenticatorCodeIn(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


class RecoveryCodeOut(BaseModel):
    recovery_code: str = Field(description="shown once; the earlier recovery code has ended")


class AuthenticatorResetRequestIn(BaseModel):
    reason: str = Field(min_length=10, max_length=500)


class AuthenticatorResetIn(BaseModel):
    user_id: uuid.UUID
    reason: str = Field(min_length=10, max_length=500)


class UserAuthenticatorOut(BaseModel):
    enabled: bool
    confirmed_at: datetime | None
    last_used_at: datetime | None
    open_reset_ticket: str | None = Field(
        description="the reference of an open Authenticator App Reset ticket"
    )


class UserDetailOut(UserOut):
    """`GET /admin/users/{id}`: the login with its authenticator line (design totp-authenticator)."""

    authenticator: UserAuthenticatorOut


class SignInSecurityCurrentOut(BaseModel):
    version: int
    methods_enabled: list[str]
    reason: str
    changed_by: str | None
    valid_from: datetime | None


class SignInMethodOut(BaseModel):
    code: str
    label: str
    available: bool
    enabled: bool
    always_on: bool
    needs: list[str] | None = Field(None, description="what a planned method needs before it can be built")
    logins_using: int


class SignInSecurityVersionOut(BaseModel):
    version: int
    methods_enabled: list[str]
    reason: str
    changed_by: str | None
    valid_from: datetime | None
    valid_to: datetime | None


class SignInSecurityOut(BaseModel):
    current: SignInSecurityCurrentOut
    methods: list[SignInMethodOut]
    history: list[SignInSecurityVersionOut]


class SignInSecurityIn(BaseModel):
    methods_enabled: list[str] = Field(
        max_length=10,
        description="the optional methods people may switch on; email is always on and not listed",
    )
    reason: str | None = Field(
        None, max_length=2000, description="3 to 500 characters; checked by the server (422 bad_field)"
    )


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)
    device_token: str | None = Field(None, max_length=200)


class ProfileMembershipOut(BaseModel):
    office: MembershipOfficeOut
    designation: str | None
    role: Role
    is_primary: bool


class ProfileOut(BaseModel):
    email: str
    full_name: str
    mobile: str | None
    memberships: list[ProfileMembershipOut]
    must_change_password: bool
    must_confirm_profile: bool
    profile_confirmed_at: datetime | None
    notification_preferences: NotificationPreferencesOut


class ProfileConfirmIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    mobile: str | None = Field(None, max_length=20, description="mandatory: an Indian 10-digit number")
    notification_preferences: NotificationPreferencesIn | None = None


class ProfilePatchIn(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=200)
    mobile: str | None = Field(None, max_length=20)


class DeviceOut(BaseModel):
    id: uuid.UUID
    label: str | None
    user_agent: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    verified_at: datetime | None
    revoked_at: datetime | None
    current: bool


UserOut.model_rebuild()
MeOut.model_rebuild()
TokenOut.model_rebuild()
OfficeCreateIn.model_rebuild()


# ------------------------------------------------------------------------------------------------ workflow
# design custody-workflow: custody, send and recall, stages, notes and drafts


class CodeLabelOut(BaseModel):
    code: str
    label: str


class NoteKindOut(CodeLabelOut):
    selectable: bool


class PendingActionOut(CodeLabelOut):
    sendable: bool


class StageCodeOut(CodeLabelOut):
    phase: str
    sort_order: int


class WorkflowLimitsOut(BaseModel):
    """Design portal-workflow, decision 20e: the settings the note composer follows."""

    note_max_chars: int
    attachments_max_files: int
    note_drafts_max: int


class WorkflowCodesOut(BaseModel):
    note_kinds: list[NoteKindOut]
    pending_actions: list[PendingActionOut]
    stages: list[StageCodeOut]
    response_modes: list[CodeLabelOut]
    custody_reasons: list[CodeLabelOut]
    limits: WorkflowLimitsOut


class CustodyLegOut(BaseModel):
    seq_no: int
    holder_office: OfficeRefOut
    holder_user: UserRefOut | None
    holder_designation: str | None
    reason: str
    reason_label: str
    pending_action: str
    pending_action_label: str
    due_date: date | None
    remark: str | None
    started_at: datetime
    actor_name: str | None
    actor_designation: str | None
    actor_office_code: str | None


class CustodyHistoryOut(BaseModel):
    card: CustodyCardOut | None
    legs: list[CustodyLegOut]
    total: int
    total_all: int | None = Field(
        None, description="with `q`: the count without it; null when no `q` was sent"
    )
    remarks_shown: bool = Field(
        False,
        description="whether the legs carry their remark for this caller (a working basis, or a State-wide reader "
        "holding `cases.view_private_all`); design case-workspace-admin, decision 16",
    )


class DepartmentRefOut(BaseModel):
    code: str
    name: str


class RecipientOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    designation: str | None
    office_code: str
    office_name: str
    role_label: str


class RecipientListOut(BaseModel):
    departments: list[DepartmentRefOut] = []
    items: list[RecipientOut] = []
    units: list[DepartmentRefOut] = Field(
        default=[], description="with `department`: the active offices inside it (code and name), by path"
    )
    total: int


class CustodySendIn(BaseModel):
    to_membership: uuid.UUID
    pending_action: str = Field(min_length=1, max_length=40)
    due_date: date | None = None
    remark: str = Field(max_length=2000)
    stage: str | None = Field(None, max_length=40)


class CustodyRecallIn(BaseModel):
    remark: str = Field(max_length=2000)


class CustodyMoveOut(BaseModel):
    card: CustodyCardOut | None
    leg: CustodyLegOut
    finalised_notes: list[str]


class CaseCloseOut(BaseModel):
    """Design close-case: `visible` false when the closer can no longer open the case (then `card` is null)."""

    closure: CaseClosureOut
    note_ref_no: str
    finalised_notes: list[str]
    card: CustodyCardOut | None
    visible: bool


class CaseReopenOut(BaseModel):
    closure: CaseClosureOut
    note_ref_no: str
    card: CustodyCardOut | None
    visible: bool


class HeldItemOut(BaseModel):
    case: CaseSummaryOut
    card: CustodyCardOut | None


class HeldListOut(BaseModel):
    items: list[HeldItemOut]
    total: int


class SentItemOut(BaseModel):
    case: CaseSummaryOut
    leg: CustodyLegOut
    visible: bool  # design portal-workflow, decision 20g: the caller can open the case now
    current: bool | None = Field(
        None,
        description="the leg is the case's current leg; null when `visible` is false (design case-workspace-admin, "
        "decision 20)",
    )


class SentListOut(BaseModel):
    items: list[SentItemOut]
    total: int


class CustodyCountsOut(BaseModel):
    held: int
    due_soon: int
    overdue: int


class HolderDepartmentCountsOut(CustodyCountsOut):
    code: str


class HolderCountsOut(CustodyCountsOut):
    office_code: str
    user_name: str | None
    designation: str | None


class DepartmentCustodySummaryOut(CustodyCountsOut):
    code: str
    by_holder_department: list[HolderDepartmentCountsOut]
    by_holder: list[HolderCountsOut]


class CustodySummaryOut(BaseModel):
    departments: list[DepartmentCustodySummaryOut]


class StageOut(BaseModel):
    id: uuid.UUID
    stage: str
    label: str
    phase: str | None
    response_mode: str
    response_mode_label: str | None
    note: str | None
    office_code: str | None
    set_by: str | None
    set_at: datetime


class StageHistoryOut(BaseModel):
    current: StageOut | None
    history: list[StageOut]
    gaps: list[str]


class StageSetIn(BaseModel):
    stage: str = Field(min_length=1, max_length=40)
    response_mode: str | None = Field(None, max_length=20)
    note: str | None = Field(None, max_length=2000)


class StageSetOut(BaseModel):
    current: StageOut


class NoteAuthorOut(BaseModel):
    name: str | None
    designation: str | None
    office_code: str | None
    role: str


class NoteRefOut(BaseModel):
    ref_no: str
    seq_no: int
    # When the caller may read the referenced note (design portal-screen-fixes-work, decision 14); else null.
    created_at: datetime | None = None


class NoteAttachmentOut(BaseModel):
    id: uuid.UUID
    ref_no: str | None
    original_filename: str | None
    doc_type: str
    mime: str
    size_bytes: int
    linked: bool


class NoteOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    seq_no: int
    kind: str
    kind_label: str
    body: str
    visibility: str
    author: NoteAuthorOut
    created_at: datetime
    drafted_at: datetime | None
    custody_leg_seq_no: int | None
    supersedes: NoteRefOut | None
    superseded_by: NoteRefOut | None
    attachments: list[NoteAttachmentOut]
    can_correct: bool  # design portal-workflow, decision 20b
    draft: Literal[False] = False


class NoteListOut(BaseModel):
    items: list[NoteOut]
    total: int
    total_all: int | None = Field(
        None, description="with `q`: the count without it; null when no `q` was sent"
    )


class DraftDocumentOut(BaseModel):
    id: uuid.UUID  # design portal-workflow, decision 20c: an order PDF has no `ref_no`
    ref_no: str | None
    original_filename: str | None
    doc_type: str
    mime: str


class DraftOut(BaseModel):
    id: uuid.UUID
    kind: str
    body: str
    visibility: str
    supersedes: NoteRefOut | None
    documents: list[DraftDocumentOut]
    created_at: datetime
    updated_at: datetime
    draft: Literal[True] = True


class DraftListOut(BaseModel):
    items: list[DraftOut]


class DraftUpdateIn(BaseModel):
    """Fields left out are unchanged; `supersedes: null` turns a correction into a plain draft."""

    kind: str | None = Field(None, max_length=40)
    body: str | None = Field(None, max_length=20_000)
    visibility: str | None = Field(None, max_length=40)
    supersedes: str | None = Field(None, max_length=60)
    document_refs: list[str] | None = None


# ------------------------------------------------------------------------------------------------ SourceTrace


class SourcetraceCountsOut(BaseModel):
    pending: int
    ingested: int
    failed: int
    not_applicable: int


class SourcetraceRunOut(BaseModel):
    started_at: datetime
    finished_at: datetime | None
    status: str
    counters: dict[str, Any]


class SourcetraceStatusOut(BaseModel):
    state: Literal["disabled", "not_implemented", "ready"]
    connector: str | None
    counts: SourcetraceCountsOut
    waiting_cnr: int
    due_now: int
    oldest_pending_at: datetime | None
    last_run: SourcetraceRunOut | None


class SourcetraceCaseOut(BaseModel):
    id: uuid.UUID
    ref_no: str | None
    cnr: str | None = None
    case_no_text: str | None = None


class SourcetraceFailedItemOut(BaseModel):
    document_id: uuid.UUID
    ref_no: str | None = None
    kind: str
    doc_type: str
    doc_date: date | None
    case: SourcetraceCaseOut | None
    attempts: int
    last_error: str | None
    error_family: str | None
    last_attempt_at: datetime | None


class SourcetraceFailedOut(BaseModel):
    total: int
    items: list[SourcetraceFailedItemOut]


class SourcetraceRetryOut(BaseModel):
    document_id: uuid.UUID
    sourcetrace_status: str
    sourcetrace_attempts: int


# ------------------------------------------------------------------ dashboards and reports (reports-dashboards)


class DashboardDepartmentRefOut(BaseModel):
    code: str
    name: str


class DashboardIndexOut(BaseModel):
    me: bool
    departments: list[DashboardDepartmentRefOut]
    state: bool


class DashboardFileOut(BaseModel):
    case: AlertCaseOut
    pending_action: str
    pending_action_label: str  # design dashboard-my-work-polish, decision 9
    since: datetime
    due_date: date | None
    overdue_days: int
    holder_office_code: str | None


class DashboardHearingOut(BaseModel):
    date: date
    case: AlertCaseOut
    court_no: str | None
    item_no: str | None
    critical: bool
    # design next-date-direct, decision 10
    basis: str | None = None
    approximate: bool = False
    basis_words: str | None = None
    order_date: date | None = None


class DashboardHearingsOut(BaseModel):
    total: int
    critical: int
    items: list[DashboardHearingOut]


class DashboardOwnCasesOut(BaseModel):
    department_code: str
    department_name: str  # design dashboard-my-work-polish, decision 11
    allotted_active: int
    allotted_disposed: int
    counsel_active: int | None = None


class DashboardFilesOut(BaseModel):
    held: int
    with_pending_action: int
    overdue: int
    items: list[DashboardFileOut]


class DashboardAlertOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    kind: str
    kind_label: str
    severity: str
    status: str
    title: str
    due_at: datetime | None
    case: AlertCaseOut | None
    case_visible: bool  # design portal-files-alerts, decision 6
    created_at: datetime
    # design dashboard-my-work-polish, decisions 5, 6, 8 and 12
    summary: str
    notified_at: datetime | None
    hearing_date: date | None = None
    band: Literal["high", "medium"] | None = None


class DashboardAlertsOut(BaseModel):
    unread: int
    open: AlertOpenCountsOut
    items: list[DashboardAlertOut]


class DashboardClaimCountsOut(BaseModel):
    high: int
    medium: int


class DashboardWeekHearingsOut(BaseModel):
    total: int
    within_48h: int


class DashboardFilesWithMeOut(BaseModel):
    total: int
    due_today: int


class DashboardOverdueOut(BaseModel):
    total: int
    oldest_days: int | None


class DashboardHeadlineOut(BaseModel):
    """Design `portal-ui-redesign`, A7: the five headline figures; a null one is not shown (its gate fails)."""

    to_claim: DashboardClaimCountsOut | None
    hearings_week: DashboardWeekHearingsOut
    files_with_me: DashboardFilesWithMeOut
    overdue_actions: DashboardOverdueOut
    next_dates_to_confirm: int | None


class DashboardUpcomingOut(BaseModel):
    date: date
    case: AlertCaseOut
    court_no: str | None
    item_no: str | None
    critical: bool
    this_week: bool
    # design next-date-direct, decision 10
    basis: str | None = None
    approximate: bool = False
    basis_words: str | None = None
    order_date: date | None = None


class DashboardMeAttentionOut(BaseModel):
    """One item that needs the caller (A7): an overdue file, a next date to confirm, a case entered by hand whose
    hearing passed with nothing recorded or that has no next date (design manual-case-entry, decision 55), a file
    due soon, a disposed case ready to close (design close-case, decision 21) or a file received lately."""

    kind: Literal[
        "overdue_action",
        "confirm_next_date",
        "hearing_update_due",
        "manual_no_next_date",
        "due_soon",
        "ready_to_close",
        "file_received",
    ]
    case: AlertCaseOut
    title: str
    date: date | None
    detail: str | None
    pending_action: str | None
    overdue_days: int
    next_date_id: uuid.UUID | None


class DashboardMeOut(BaseModel):
    generated_at: datetime
    cases: list[DashboardOwnCasesOut]
    files: DashboardFilesOut
    alerts: DashboardAlertsOut
    hearings: DashboardHearingsOut
    drafts: int
    headline: DashboardHeadlineOut
    upcoming: list[DashboardUpcomingOut]
    attention: list[DashboardMeAttentionOut]


class DashboardRecommendationsOut(BaseModel):
    high: int
    medium: int
    transfers_in_open: int


class DashboardCasesOut(BaseModel):
    claimed_active: int
    claimed_disposed: int
    watching_active: int
    not_allotted_active: int
    to_close: int = Field(
        0, description="primary-owned, disposed by the court and still open (design close-case)"
    )
    closed: int = Field(0, description="primary-owned and closed by the department (design close-case)")


class DashboardPendingActionsOut(BaseModel):
    held: int
    due_soon: int
    overdue: int
    no_due_date: int
    items: list[DashboardFileOut] | None = None


class DashboardCustodyOfficeOut(BaseModel):
    holder_department_code: str
    office_code: str
    office_name: str
    held: int
    with_pending_action: int
    overdue: int


class DashboardOrderNextDateOut(BaseModel):
    case: AlertCaseOut
    next_date: date
    source: str
    review_status: str


class DashboardAttentionOut(BaseModel):
    next_dates_to_review: int | None
    recent_order_next_dates: list[DashboardOrderNextDateOut]
    compliance_due_soon: int
    compliance_overdue: int
    next_dates_differ: int | None = Field(
        None,
        description="the department's claimed cases whose latest order gives a date other than the court's record "
        "(design next-date-direct, decision 5)",
    )
    to_close: int = Field(
        0, description="Ready to Close: disposed and still open (design close-case, decision 22)"
    )


class DashboardDepartmentOut(BaseModel):
    generated_at: datetime
    department: DashboardDepartmentRefOut
    recommendations: DashboardRecommendationsOut | None
    cases: DashboardCasesOut
    hearings: DashboardHearingsOut
    pending_actions: DashboardPendingActionsOut | None
    custody_by_office: list[DashboardCustodyOfficeOut] | None
    attention: DashboardAttentionOut


class DashboardStateRowOut(BaseModel):
    code: str
    name: str
    is_active: bool
    claimed_active: int
    claimed_disposed: int
    recommended_high: int
    recommended_medium: int
    hearings_7d: int
    pending_actions: int
    overdue_actions: int
    compliance_due_soon: int
    compliance_overdue: int


class DashboardNotClaimedOut(BaseModel):
    active: int
    recommended: int
    hearing_7d: int


class DashboardCodeCountOut(BaseModel):
    code: str
    overdue: int


class DashboardOverdueActionsOut(BaseModel):
    total: int
    by_owner: list[DashboardCodeCountOut]
    by_holder: list[DashboardCodeCountOut]


class DashboardComplianceOut(BaseModel):
    due_soon: int
    overdue: int


class DashboardStateOut(BaseModel):
    generated_at: datetime
    by_department: list[DashboardStateRowOut]
    not_claimed: DashboardNotClaimedOut
    hearings: DashboardHearingsOut
    overdue_actions: DashboardOverdueActionsOut
    compliance: DashboardComplianceOut


class ReportCatalogueItemOut(BaseModel):
    key: str
    title: str
    params: list[str]
    scopes: list[str]
    departments: list[str]


class ReportDepartmentOut(BaseModel):
    code: str
    name: str
    is_active: bool


class ReportCatalogueOut(BaseModel):
    reports: list[ReportCatalogueItemOut]
    departments: list[ReportDepartmentOut]


class ReportColumnOut(BaseModel):
    key: str
    label: str
    kind: str
    # design portal-names-and-labels, decision 26: false for the code columns, which only Excel shows
    screen: bool = True


class ReportSectionOut(BaseModel):
    key: str
    title: str
    columns: list[ReportColumnOut]
    rows: list[dict[str, Any]]
    totals: dict[str, Any] | None
    note: str | None
    total_rows: int
    truncated: bool


class ReportGeneratedByOut(BaseModel):
    name: str
    designation: str | None
    office_code: str | None
    office_name: str | None = None  # design portal-names-and-labels, decision 9


class ReportOut(BaseModel):
    key: str
    title: str
    scope: str
    department_code: str | None
    params: dict[str, Any]
    generated_at: datetime
    generated_by: ReportGeneratedByOut
    as_of_note: str
    sections: list[ReportSectionOut]
    # data-health: `calls_kept_from` and `calls_kept_days` (design court-data-freshness, decision 20)
    meta: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------ audit log and data health (audit-screens)


class AuditCaseOut(BaseModel):
    id: uuid.UUID
    ref_no: str | None
    cnr: str | None = None
    case_no_text: str | None = None


class AuditActorOut(BaseModel):
    user_id: uuid.UUID | None
    name: str | None
    designation: str | None
    office_code: str | None


class AuditRowOut(BaseModel):
    id: uuid.UUID
    at: datetime
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    case: AuditCaseOut | None
    actor: AuditActorOut
    ip: str | None
    user_agent: str | None
    before: Any = None
    after: Any = None


class AuditPageOut(BaseModel):
    items: list[AuditRowOut]
    next_cursor: str | None


class AuditActionsOut(BaseModel):
    actions: list[str]


class NapixResetOut(BaseModel):
    observed_at: datetime
    previous_at: datetime
    previous_remaining: int
    remaining: int
    precise: bool


class NapixWindowFieldsOut(BaseModel):
    """The fields every court family's detected window has (design `napix-window-per-family`, decision 8)."""

    status: Literal["current", "reset_due", "overdue", "unknown"]
    started_at: datetime | None
    observed_at: datetime | None
    next_reset_at: datetime | None
    seconds_to_next_reset: int | None = Field(None, description="negative while due or overdue")
    anchor_at: datetime | None
    calls: int = Field(description="since observed_at; 0 while the reset is due")
    failed: int
    remaining: int | None
    last_reading_at: datetime | None
    recent_resets: list[NapixResetOut] = Field(description="last 6 h, newest first")
    window_seconds: int
    margin_seconds: int
    probe_seconds: int
    search_floor: int


class NapixWindowOut(NapixWindowFieldsOut):
    """The detected High Court quota window (design `napix-window`, decisions 1-6): the reset is seen in the call log,
    never assumed to be the clock hour. It reads the High Court APIs (`hc-…`) only; Overview is in neither window
    (design `napix-window-per-family`, decision 1)."""

    family: Literal["hc"] = "hc"
    reserve: int
    live_reserve: int


class NapixDcWindowOut(NapixWindowFieldsOut):
    """The District Court quota window (`dc-…` APIs, a separate allowance; design `napix-window-per-family`): the High
    Court window's fields without the reserves, which come with the runner's District Court branch. `search_floor` is
    `NAPIX_DC_SEARCH_FLOOR`. `unknown` until a precise District Court reset is seen."""

    family: Literal["dc"] = "dc"


class UserCallsOut(BaseModel):
    user_id: uuid.UUID
    name: str
    calls: int
    failed: int


class NapixByUserOut(BaseModel):
    window: list[UserCallsOut] = Field(
        description="High Court calls since the High Court window's observed reset"
    )
    today: list[UserCallsOut] = Field(description="High Court calls today (IST)")
    dc_window: list[UserCallsOut] = Field(
        default_factory=list,
        description="District Court calls since the District Court window's observed reset",
    )


class NapixByCourtOut(BaseModel):
    """Calls split by court family (design `napix-window-per-family`, decision 8); the three add up to `calls`."""

    hc: int
    dc: int
    none: int = Field(description="Any path outside both families (Overview is in `dc` since row 302)")


class NapixTodayOut(BaseModel):
    calls: int = Field(description="every court call today (IST), whatever the family")
    failed: int
    by_family: dict[str, int] = Field(description="failures by error family")
    by_court: NapixByCourtOut
    token_unverified: int


class NapixLastFailureOut(BaseModel):
    called_at: datetime
    api: str
    http_status: int | None
    napix_status: int | None
    error_family: str | None


class NapixLastCheckOut(BaseModel):
    called_at: datetime
    ok: bool
    duration_ms: int
    token_verified: bool | None
    error_family: str | None


class NapixHealthOut(BaseModel):
    enabled: bool
    est_code: str
    window: NapixWindowOut
    dc_window: NapixDcWindowOut
    today: NapixTodayOut
    last_call_at: datetime | None
    last_ok_at: datetime | None
    last_failure: NapixLastFailureOut | None
    last_check: NapixLastCheckOut | None
    by_user: NapixByUserOut | None = Field(
        None, description="NAPIX operators only (admin.napix_refetch or admin.masters_sync); null otherwise"
    )


class LaneCountsOut(BaseModel):
    request: int
    daily: int
    discovery: int  # design department-discovery, decision 13 (e)
    load: int


class QueueKindOut(BaseModel):
    kind: str
    pending: int
    runnable: int
    waiting: int
    running: int
    stale: int
    failed: int
    skipped: int
    done: int
    by_lane: LaneCountsOut


class QueueDepthsOut(BaseModel):
    by_kind: list[QueueKindOut]
    oldest_runnable_at: datetime | None
    failed_total: int


class CauselistDayRowOut(BaseModel):
    status: str
    attempts: int
    finished_at: datetime | None
    last_error: str | None


class RecheckRowOut(BaseModel):
    """The date's `causelist_recheck` row (design court-data-freshness, decision 17)."""

    status: str
    attempts: int
    finished_at: datetime | None
    last_error: str | None
    called: int | None = None
    versions_new: int | None = None
    unparsed: int | None = None


class DailyCycleDayOut(BaseModel):
    date: date
    label: str
    causelist_day: CauselistDayRowOut | None
    lists_stored: int
    entries_parsed: int
    lists_parse_failed: int
    lists_corrected: int = 0
    recheck: RecheckRowOut | None = None


class StatusBatchesOut(BaseModel):
    date: date | str
    done: int
    failed: int
    pending: int
    running: int


class MasterSyncOut(BaseModel):
    master: str
    fetched_at: datetime
    row_count: int


class JobRunOut(BaseModel):
    job: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    counters: dict[str, Any]


class MailOutboxOut(BaseModel):
    email_queued: int
    email_failed: int
    email_oldest_queued_at: datetime | None
    digests_queued: int
    digests_failed: int


class FailureKindOut(BaseModel):
    kind: str
    open: int
    oldest_first_seen: datetime | None


class DocumentsTextNoneOut(BaseModel):
    scanned_pdf: int = Field(description="PDFs without a text layer: scanned, not read")
    image: int = Field(description="JPEG and PNG images: not read")
    doc: int = Field(description="old Word (.doc) files: not read")
    other: int = Field(description="other files with no text in them (an empty Word .docx)")


class DocumentsTextKindOut(BaseModel):
    pending: int
    extracted: int
    failed: int
    none: DocumentsTextNoneOut


class DocumentsTextOut(BaseModel):
    """Design `document-ocr`, decision 4: documents by text status (totals only)."""

    order: DocumentsTextKindOut
    upload: DocumentsTextKindOut
    attachment: DocumentsTextKindOut


class DisposedRefreshOut(BaseModel):
    eligible: int
    due_now: int
    queued_last_run: int | None
    last_run_at: datetime | None


class RetentionOut(BaseModel):
    """Design court-data-freshness, decisions 6, 19 and 21: the call-log rule, its last purge, the two tables'
    sizes and the monthly refresh of disposed cases."""

    call_log_keep_days: int
    call_log_oldest_at: datetime | None
    last_purge_at: datetime | None
    last_purge_deleted: int | None
    last_purge_status: str | None
    call_log_bytes: int
    responses_bytes: int
    disposed_refresh: DisposedRefreshOut


class OrderSectionsRunOut(BaseModel):
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    counters: dict[str, int]


class OrderSectionsFullCheckOut(BaseModel):
    """The job's daily full check (design order-sections-review-advisories, decisions 6 and 7)."""

    last_on: date | None = None
    found: int | None = None


class OrderSectionsStatusOut(BaseModel):
    """Design order-sections, decision 21: the readings of court orders by rules, counts only. The `counts` fields
    and `checks` are null when their part ran out of time, named in `timed_out` (design
    order-sections-review-advisories, decision 12); `waiting` counts new orders and readings below the parser
    version."""

    parser_version: int
    orders_with_text: int | None = None
    read: int | None = None
    waiting: int | None = None
    failed: int
    by_layout: dict[str, int] | None = None
    by_form: dict[str, int] | None = None
    procedural: int | None = None
    registrar: int | None = None
    with_outcome: int | None = None
    with_directions: int | None = None
    distinct_bodies: int | None = None
    flags: dict[str, int] | None = None
    checks: dict[str, int] | None = None
    timed_out: list[Literal["counts", "checks"]] = Field(default_factory=list)
    full_check: OrderSectionsFullCheckOut = Field(default_factory=OrderSectionsFullCheckOut)
    last_run: OrderSectionsRunOut | None = None


class ResearchChunkCountsOut(BaseModel):
    order_body: int = 0
    case_sheet: int = 0
    total: int = 0


class ResearchRunOut(BaseModel):
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    counters: dict[str, Any] = Field(default_factory=dict)


class ResearchIndexStatusOut(BaseModel):
    """Design research-index, decision 32: the research index, counts only. `readiness` `off`, `ready` (held and
    loaded), `held` (held, not loaded) or `unavailable`; a part that ran out of time is named in `timed_out` and its
    fields are null."""

    enabled: bool
    live_model_key: str | None = None
    readiness: Literal["off", "ready", "held", "unavailable"]
    chunks: ResearchChunkCountsOut | None = None
    vectors_live: int | None = None
    waiting: int | None = None
    coverage: float | None = None
    other_keys: dict[str, int] | None = None
    failures_open: int = 0
    last_run: ResearchRunOut | None = None
    last_reconcile: ResearchRunOut | None = None
    table_sizes: dict[str, int] | None = None
    timed_out: list[Literal["counts", "sizes", "case_vectors"]] = Field(default_factory=list)
    # design similar-and-summaries, decision 27
    case_vectors: CaseVectorCountsOut | None = None


class CaseVectorCountsOut(BaseModel):
    current: int
    live_key: str | None = None
    coverage: float | None = None


class SummariesRunOut(BaseModel):
    started_at: datetime | None = None
    finished_at: datetime | None = None
    status: str | None = None
    counters: dict[str, Any] = Field(default_factory=dict)


class SummariesHealthOut(BaseModel):
    """Design similar-and-summaries, decision 27: the AI summaries, counts only; a part that ran out of time is named
    in `timed_out` and its fields are null."""

    enabled: bool
    claimed_current: int | None = None
    claimed_out_of_date: int | None = None
    claimed_none: int | None = None
    requests_waiting: int | None = None
    written_24h: int | None = None
    withheld_24h: int | None = None
    median_seconds: float | None = None
    failures_open: int | None = None
    last_heartbeat: datetime | None = None
    last_run: SummariesRunOut | None = None
    table_size: int | None = None
    timed_out: list[Literal["queue", "recent", "size"]] = Field(default_factory=list)


class PrecedentNotesHealthOut(BaseModel):
    """Design precedent-notes, decision 25: precedent notes, counts only; a part that ran out of time is named in
    `timed_out` and its fields are null."""

    enabled: bool
    queued: int | None = None
    writing: int | None = None
    versions_7d: dict[str, int] | None = None
    cut_short_7d: dict[str, int] | None = None
    median_seconds: float | None = None
    median_entries: float | None = None
    entries_7d: dict[str, int] | None = None
    timed_out: list[Literal["queue", "recent", "cut_short", "medians", "entries"]] = Field(
        default_factory=list
    )


class ManualEntriesFamilyOut(BaseModel):
    hc: int = 0
    dc: int = 0
    none: int = Field(0, description="courts and forums ASLMS cannot check (no NAPIX family)")


class ManualEntriesHealthOut(BaseModel):
    """Design manual-case-entry, decision 47: cases entered by hand, counted apart from the provisional rows."""

    manual: int = Field(..., description="entries not yet linked to a court record")
    by_family: ManualEntriesFamilyOut
    waiting_recheck: int = Field(..., description="manual entries whose next re-check is due now")
    linked: int = Field(..., description="entries linked to the court record")


class DataHealthOut(BaseModel):
    as_of: datetime
    napix: NapixHealthOut
    queue: QueueDepthsOut
    daily_cycle: list[DailyCycleDayOut]
    status_batches: StatusBatchesOut | None = Field(
        ..., description="the High Court's Current Status batches (refs `<date>:<n>`) of the latest date"
    )
    status_batches_dc: StatusBatchesOut | None = Field(
        None,
        description="the District Court's Current Status batches (refs `dc:<date>:<n>`) of the latest date",
    )
    masters: list[MasterSyncOut]
    jobs: list[JobRunOut]
    mail: MailOutboxOut
    sourcetrace: SourcetraceStatusOut
    failures: list[FailureKindOut]
    documents_text: DocumentsTextOut
    order_sections: OrderSectionsStatusOut | None = None
    insights: InsightsStatusOut | None = None
    research_index: ResearchIndexStatusOut | None = None
    summaries: SummariesHealthOut | None = None
    precedent_notes: PrecedentNotesHealthOut | None = None
    retention: RetentionOut | None = None
    manual_entries: ManualEntriesHealthOut | None = None


class QueueRowOut(BaseModel):
    id: uuid.UUID
    kind: str
    ref: str
    priority: int
    status: str
    attempts: int
    not_before: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    last_error: str | None
    result: Any = None
    updated_at: datetime | None
    lane: str
    list_date: date | None


class QueueListOut(BaseModel):
    total: int
    items: list[QueueRowOut]


class CallRowOut(BaseModel):
    id: uuid.UUID
    called_at: datetime
    api: str
    http_status: int | None
    napix_status: int | None
    ok: bool
    error_family: str | None
    error: str | None
    duration_ms: int
    token_verified: bool | None
    rate_limit_remaining: int | None
    job_run_id: uuid.UUID | None
    lane: str | None = None
    user_id: uuid.UUID | None = Field(None, description="NAPIX operators only")
    user_name: str | None = Field(None, description="NAPIX operators only")


class CallListOut(BaseModel):
    items: list[CallRowOut]
    next_cursor: str | None


class FailureRowOut(BaseModel):
    id: uuid.UUID
    kind: str
    ref: str
    error: str | None
    error_family: str | None
    first_seen: datetime
    last_seen: datetime
    attempts: int
    resolved_at: datetime | None


class FailureListOut(BaseModel):
    total: int
    items: list[FailureRowOut]


class HealthCheckOut(BaseModel):
    ok: bool
    called_at: datetime
    http_status: int | None
    napix_status: int | None
    error_family: str | None
    duration_ms: int
    token_verified: bool | None
    remaining: int | None


class QueueStateOut(BaseModel):
    kind: str
    ref: str
    queue_id: uuid.UUID | None
    status: str | None
    priority: int | None
    attempts: int
    not_before: datetime | None
    lane: str | None = None
    napix_enabled: bool
    request_id: uuid.UUID | None = Field(
        None, description="the audit row recording the request (Collect Now's progress panel)"
    )


class RefetchDayIn(BaseModel):
    date: date
    force: bool = Field(False, description="queue a day already held (done with lists, or skipped) anyway")


class RefetchCaseIn(BaseModel):
    case: str = Field(min_length=1, max_length=200)
    force: bool = Field(False, description="queue a case whose details are already held anyway")


class RefetchOrderIn(BaseModel):
    case: str = Field(min_length=1, max_length=200)
    order_id: uuid.UUID


class RetryFailedIn(BaseModel):
    kind: Literal[
        "masters",
        "causelist_day",
        "dossier",
        "status_batch",
        "order_pdf",
        "party_search",
        "search_rows",
        "causelist_recheck",
    ]
    lane: Literal["request", "daily", "discovery", "load"] | None = None


class RetryFailedOut(BaseModel):
    kind: str
    retried: int


# ------------------------------------------------------------------------------------------------ the data-load console


class DataLoadSettingsOut(BaseModel):
    version: int
    paused: bool
    load_order: str
    first_from: date | None
    first_to: date | None
    reason: str | None
    changed_at: datetime | None
    changed_by: str | None


class LoadPeriodOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date


class DayTotalsOut(BaseModel):
    calendar: int
    with_lists: int
    no_list: int
    waiting: int
    failed: int
    not_queued: int


class CaseTotalsOut(BaseModel):
    listed: int
    with_details: int
    provisional: int
    # design data-collection-redesign, decision 20: without details, of which queued (a pending or running dossier
    # row in any lane) and failed
    without_details: int = 0
    queued: int = 0
    failed: int = 0


class OrderTotalsOut(BaseModel):
    referenced: int
    stored: int
    not_available: int
    waiting: int
    failed: int = 0  # design data-collection-redesign, decision 14


class LoadTotalsOut(BaseModel):
    days: DayTotalsOut
    cases: CaseTotalsOut
    orders: OrderTotalsOut


class WorkLeftOut(BaseModel):
    kind: str
    pending: int
    runnable: int
    waiting: int
    running: int
    failed: int


class LoadFailureKindOut(BaseModel):
    kind: str
    failed: int


class LoadFailureRowOut(BaseModel):
    id: uuid.UUID
    kind: str
    ref: str
    attempts: int
    last_error: str | None
    finished_at: datetime | None


class LoadFailuresOut(BaseModel):
    by_kind: list[LoadFailureKindOut]
    latest: list[LoadFailureRowOut]


class AllowanceUsedOut(BaseModel):
    load: int
    discovery: int  # design department-discovery, decision 13 (e)
    daily: int
    request: int
    outside_queue: int


class AllowanceDcOut(BaseModel):
    """The District Court allowance beside the High Court one (design `napix-window-per-family`, decision 8)."""

    window_status: Literal["current", "reset_due", "overdue", "unknown"]
    remaining: int | None
    used: int = Field(description="District Court calls since the observed reset")
    next_reset_at: datetime | None
    seconds_to_next_reset: int | None
    hourly_limit: int | None = Field(description="as the District Court readings report it; null without one")
    search_floor: int


class AllowanceOut(BaseModel):
    """The detected High Court quota window (design `napix-window`, decision 6); `used` counts from the observed reset.
    The District Court window is `dc` (design `napix-window-per-family`)."""

    window_started_at: datetime | None
    next_reset_at: datetime | None
    seconds_to_next_reset: int | None
    window_status: Literal["current", "reset_due", "overdue", "unknown"]
    used: AllowanceUsedOut
    remaining: int | None
    rate_reserve: int
    live_reserve: int
    search_floor: int
    family: Literal["hc"] = "hc"
    dc: AllowanceDcOut


class EstimateOut(BaseModel):
    finish_at: datetime | None
    hours: float | None
    calls_needed: float | None
    reason: str | None = Field(None, description="paused | not_enough_history | no_recent_calls")
    basis: dict[str, Any]


class DataLoadOut(BaseModel):
    as_of: datetime
    napix_enabled: bool
    settings: DataLoadSettingsOut
    period: LoadPeriodOut | None
    totals: LoadTotalsOut | None
    work_left: list[WorkLeftOut]
    failures: LoadFailuresOut
    allowance: AllowanceOut
    estimate: EstimateOut
    collection: Literal["running", "paused", "finished", "not_started"] = Field(
        description="the collection's state, the same as the Overview's (design data-collection-redesign-advisories)"
    )


class KindCountsOut(BaseModel):
    causelist_day: int
    dossier: int
    order_pdf: int


class MonthLeftOut(BaseModel):
    """Still to fetch in the month by each column's own date, every lane (design data-collection-redesign, decision
    20): days up to today not collected, cases listed without details with a waiting dossier, orders dated in the
    month waiting."""

    days: int
    cases: int
    order_pdfs: int


class LoadPositionOut(BaseModel):
    working_on: date | None
    working_on_month: str | None


class MonthCoverageOut(BaseModel):
    month: str
    days: DayTotalsOut
    lists: int
    entries: int
    lists_parse_failed: int
    cases: CaseTotalsOut
    orders: OrderTotalsOut
    work_left: KindCountsOut
    failed: KindCountsOut
    days_covered_pct: float
    details_pct: float | None
    left: MonthLeftOut | None = None
    state: Literal["done", "in_progress", "not_reached", "failed_days", "not_in_load"] | None = None


class CoverageOut(BaseModel):
    """Design data-collection-redesign, decisions 19-20: the months (to this month by default), the orders dated
    before the first month (so the rows add up to every order known) and where the past-months collection is."""

    months: list[MonthCoverageOut]
    earlier_orders: OrderTotalsOut | None = None
    position: LoadPositionOut | None = None


# ------------------------------------------------------------------------------------------------ data collection
# design data-collection-redesign (round 1): the Overview tab, the pulse and the plain schedule


class DataLoadDaysOut(DayTotalsOut):
    collected: int
    to: date


class DataLoadCasesOut(BaseModel):
    found: int
    with_details: int
    without_details: int
    provisional: int


class DataLoadOrdersOut(OrderTotalsOut):
    in_period: OrderTotalsOut | None


class StillToFetchOut(BaseModel):
    causelist_days: int
    case_details: int
    order_pdfs: int
    other: int
    total: int


class WaitingWorkOut(BaseModel):
    kind: str
    total: int
    by_lane: LaneCountsOut
    running: int
    failed: int


class DataProblemsOut(BaseModel):
    failed: int
    duplicates_review: int
    cases_without_details: int
    orders_not_available: int
    orders_failed: int


class EstimateLineOut(BaseModel):
    finish_at: datetime | None
    hours: float | None
    calls_needed: float | None
    reason: str | None = Field(
        None, description="connection_off | paused | not_enough_history | no_recent_calls"
    )


class EstimateAllBasisOut(BaseModel):
    window_days: int
    calls_per_item: dict[str, float | None]
    finished: dict[str, int]
    calls: dict[str, int]
    dossiers_per_day: float | None
    pdfs_per_dossier: float | None
    calls_per_hour: float
    pending: dict[str, int]
    history_hours: float
    calls_last_hour: int
    hourly_limit: int | None
    recheck_calls: int = Field(
        description="Show Cause List calls of the corrected-list rechecks in the window, left out of the cause-list "
        "day's calls"
    )


class EstimateAllOut(BaseModel):
    details: EstimateLineOut
    all: EstimateLineOut
    basis: EstimateAllBasisOut


class DayRangeOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date
    days: int


class DaysNotAskedOut(BaseModel):
    """Design causelist-day-gap-sweep, decision 6: the days of the collection period (the earliest load or daily-cycle
    day to yesterday) with no cause-list row in any lane; ranges oldest first, at most 20."""

    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date
    count: int
    ranges: list[DayRangeOut]
    more_ranges: int = Field(description="ranges past the 20 shown")


class DataLoadOverviewOut(BaseModel):
    as_of: datetime
    napix_enabled: bool
    settings: DataLoadSettingsOut
    collection: Literal["running", "paused", "finished", "not_started"]
    period: LoadPeriodOut | None
    position: LoadPositionOut
    days: DataLoadDaysOut | None
    cases: DataLoadCasesOut
    orders: DataLoadOrdersOut
    left: StillToFetchOut
    waiting_work: list[WaitingWorkOut]
    problems: DataProblemsOut
    estimate: EstimateAllOut
    bulk: CollectRequestSummaryOut | None = Field(
        None, description="the bulk request using the whole allowance (round 3), or null"
    )
    not_asked: DaysNotAskedOut | None = Field(
        None, description="days of the collection period no collection has asked for; null without a period"
    )


class PulseWindowOut(BaseModel):
    status: Literal["current", "reset_due", "overdue", "unknown"]
    remaining: int | None
    used: int
    hourly_limit: int | None
    next_reset_at: datetime | None
    seconds_to_next_reset: int | None
    family: Literal["hc", "dc"] = "hc"


class PulseQueueOut(BaseModel):
    kind: str
    pending: int
    running: int


class PulseRunningOut(BaseModel):
    kind: str
    lane: str
    started_at: datetime | None


class DataLoadPulseOut(BaseModel):
    as_of: datetime
    napix_enabled: bool
    window: PulseWindowOut = Field(description="the High Court window")
    dc_window: PulseWindowOut = Field(
        description="the District Court window (design napix-window-per-family)"
    )
    queue: list[PulseQueueOut]
    running: list[PulseRunningOut]
    calls_last_5_min: int
    last_call_at: datetime | None
    requests_active: int


class ScheduleEntryOut(BaseModel):
    key: str
    when: str
    what: str
    last_run_at: datetime | None
    result: str | None
    facts: dict[str, Any]


class DataLoadScheduleOut(BaseModel):
    entries: list[ScheduleEntryOut]
    daily_cycle: list[DailyCycleDayOut]


class LoadRangeIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date


class LoadStartIn(LoadRangeIn):
    held: Literal["skip", "refetch"] | None = Field(
        None, description="what to do with days already held; required when the range has any"
    )


class LoadPreviewOut(BaseModel):
    days: int
    held_with_lists: int
    held_no_list: int
    waiting: int
    failed: int
    not_queued: int
    calls_estimate: float | None
    masters_stale: bool


class LoadStartOut(BaseModel):
    days: int
    queued: int
    held_skipped: int
    held_requeued: int
    revived: int
    masters_queued: bool


class LoadPauseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class LoadResumeIn(BaseModel):
    reason: str | None = Field(None, max_length=500)


class LoadOrderIn(BaseModel):
    load_order: Literal["cases_first", "lists_first", "cases_with_orders"]
    first_from: date | None = None
    first_to: date | None = None
    reason: str = Field(min_length=3, max_length=500)


class LoadOrderOut(BaseModel):
    settings: DataLoadSettingsOut
    reprioritised: int


class LoadFetchCnrIn(CourtSearchCnrIn):
    force: bool = False


class LoadFetchCaseNumberIn(CourtSearchCaseNumberIn):
    force: bool = False


class LoadFetchPartyIn(CourtSearchPartyIn):
    force: bool = False


LoadFetchIn = Annotated[
    LoadFetchCnrIn | LoadFetchCaseNumberIn | LoadFetchPartyIn, Field(discriminator="kind")
]


class HeldCaseOut(CaseSearchItemOut):
    dossier_fetched_at: datetime | None
    dossier_stale: bool


class FetchDetailsIn(BaseModel):
    cases: list[str] = Field(min_length=1, max_length=200)
    force: bool = False


class FetchDetailItemOut(BaseModel):
    ref: str
    case: CaseSearchItemOut | None
    state: Literal["queued", "already_held", "merged", "no_reference", "not_found"]
    queue: QueueStateOut | None = None
    merged_into_ref_no: str | None = None


class FetchDetailsOut(BaseModel):
    items: list[FetchDetailItemOut]


class DuplicateCaseOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    cnr: str | None
    case_no_text: str | None


class DuplicateItemOut(BaseModel):
    kind: str
    case: DuplicateCaseOut | None
    other: DuplicateCaseOut | None
    at: datetime | None
    reasons: str | None = None


class DuplicatesOut(BaseModel):
    total: int
    total_all: int | None = None
    items: list[DuplicateItemOut]


class DedupeScanOut(BaseModel):
    merged: int
    needs_review: int
    court_linked: int


class GapCaseOut(BaseModel):
    """A case held without details and the state of its dossier row (design data-collection-redesign, decision
    45)."""

    case: DuplicateCaseOut
    first_seen_at: datetime | None
    state: Literal["being_fetched", "not_found", "failed", "not_queued"]
    attempts: int | None = None
    problem: str | None = None


class GapOrderOut(BaseModel):
    """An order whose PDF the court marked not available, or whose fetch failed."""

    case: DuplicateCaseOut
    order_id: uuid.UUID
    order_no: str
    order_date: date
    state: Literal["not_available", "failed"]
    attempts: int
    problem: str | None = None


class GapPrintedOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    cnr: str | None = None
    case_no: str | None = None
    on: date | None = Field(None, alias="date")
    reserved_on: date | None = None
    pronounced_on: date | None = None


class GapOrderCheckOut(BaseModel):
    """An order whose reading differs from what is held, or carries a flag about its text (design order-sections,
    decision 21): identifiers and printed values only, never body or title text."""

    case: DuplicateCaseOut
    order_id: uuid.UUID
    order_no: str | None = Field(
        None,
        description="null for a court order uploaded on a case entered by hand (design manual-case-entry, 44)",
    )
    order_date: date
    kind: str
    form: str
    checks: list[str]
    flags: list[str]
    printed: GapPrintedOut
    held: GapPrintedOut


class DataGapsOut(BaseModel):
    """`GET /admin/data-load/gaps`: one page of `cases`, `orders` or `order_checks` (`items` of `GapCaseOut`,
    `GapOrderOut` or `GapOrderCheckOut`), `total` and `counts` by state (by check for `order_checks`), the documents
    without searchable text and the order readings' block."""

    kind: Literal["cases", "orders", "order_checks"]
    total: int
    counts: dict[str, int]
    items: list[GapCaseOut] | list[GapOrderOut] | list[GapOrderCheckOut]
    documents_text: DocumentsTextOut
    order_sections: OrderSectionsStatusOut | None = None


# ------------------------------------------------------------------------------------------------ collect now
# design data-collection-redesign, round 3 (decisions 22-33): manual requests carried out at once by the worker


class CaseBriefOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    cnr: str | None
    case_no_text: str | None


# ------------------------------------------------------------------------------------------------ AI and Search lists
# design system-health-tabs, decisions 26 to 30: read-only lists of the Data Collection tab "AI and Search"


class AiSummaryRowOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    subject: Literal["case", "order"]
    case: CaseBriefOut
    order_id: uuid.UUID | None
    order_date: date | None
    outcome: Literal["written", "withheld"]
    withheld_reason: str | None = Field(
        description="the checks' code: first_sentence, majority, none_cited, no_decision, too_long or another"
    )
    shortened: int = Field(description="earlier orders left out of a written case summary")
    trigger: str
    seconds: float | None
    prompt_version: int


class AiSummaryListOut(BaseModel):
    """`GET /admin/data-health/ai/summaries`: the latest AI summaries of cases the caller may see."""

    items: list[AiSummaryRowOut]
    next_offset: int | None


class AiSummaryFailureOut(BaseModel):
    id: uuid.UUID
    subject: Literal["case", "order"]
    case: CaseBriefOut
    order_id: uuid.UUID | None
    order_date: date | None
    family: str | None = Field(
        description="the failure family (timeout, unavailable, invalid_reply, error, …)"
    )
    attempts: int
    first_seen: datetime
    last_seen: datetime


class AiSummaryFailureListOut(BaseModel):
    """`GET /admin/data-health/ai/summary-failures`: the open summary failures of cases the caller may see."""

    total: int = Field(description="the open failures of cases the caller may see")
    items: list[AiSummaryFailureOut]
    next_offset: int | None


class PrecedentVersionRowOut(BaseModel):
    """A precedent-note version's own record: never the issue, the filters, the cases, the orders or the officer."""

    id: uuid.UUID
    version: int
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    state: Literal["queued", "searching", "writing", "written", "no_match", "failed"]
    orders_planned: int | None
    orders_done: int
    entries: dict[str, int] = Field(description="entries by state")
    cut_short: bool
    stop_reason: str | None
    error_family: str | None
    duration_ms: int | None
    retrieval_kind: str | None


class PrecedentVersionListOut(BaseModel):
    """`GET /admin/data-health/ai/precedent-versions`: the latest precedent-note versions (records only)."""

    items: list[PrecedentVersionRowOut]
    next_offset: int | None


class UnindexedChunkOut(BaseModel):
    chunk_id: uuid.UUID
    kind: Literal["order_body", "case_sheet"]
    created_at: datetime
    case: CaseBriefOut
    order_id: uuid.UUID | None
    order_date: date | None
    state: Literal["waiting", "refused"]
    family: str | None = Field(description="why the model refused it: too_long, rejected, protocol, …")
    attempts: int


class UnindexedChunkListOut(BaseModel):
    """`GET /admin/data-health/ai/research-unindexed`: research chunks not yet indexed, of cases the caller may
    see."""

    items: list[UnindexedChunkOut]
    next_offset: int | None


class CollectPlanOut(BaseModel):
    """The "use everything" panel (decision 30): the calls, how many fit in this hour and how many after the next
    reset, and when it should finish; `finish_at` is null when the court's limit or the remaining count is unknown."""

    calls: int
    remaining: int | None
    this_hour: int | None
    after_reset: int | None
    next_reset_at: datetime | None
    finish_at: datetime | None
    hourly_limit: int | None
    search_floor: int
    rate_reserve: int
    live_reserve: int


ItemState = Literal["waiting", "waiting_retry", "fetching", "done", "not_found", "failed"]


class CollectRequestSummaryOut(BaseModel):
    """One request (decision 32): its record is its audit row (`request_id`). `kind`: `cases`, `list`, `day`
    (Collect Now), `refetch_day`, `recheck_day`, `refetch_case`, `refetch_order`, `masters` (the existing buttons) or
    `details` (Fetch Details). `counts` are its items by state; `finished` when none waits ready or is fetching."""

    request_id: uuid.UUID
    action: str
    kind: str
    bulk: bool
    asked_by: str | None
    asked_by_office: str | None
    asked_at: datetime
    date: str | None = None
    scope: str | None = None
    cases: int | None = None
    ref: str | None = None
    priority: int | None = None
    counts: dict[str, int]
    by_kind: dict[str, dict[str, int]]
    total: int
    finished: bool
    stopped: bool
    stopped_at: datetime | None = None
    stopped_by: str | None = None
    using_everything: bool
    retry_at: datetime | None = None
    eta_seconds: int | None = None
    expected_end: datetime | None = None


class CollectorOut(BaseModel):
    last_active_at: datetime | None
    now_waiting: bool
    not_running: bool = Field(
        description="'now' rows wait and the worker shows no sign of work for 2 minutes"
    )


class CollectWindowOut(BaseModel):
    remaining: int | None
    next_reset_at: datetime | None
    limit_used_up: bool
    resumes_at: datetime | None
    family: Literal["hc"] = "hc"


class CollectRequestsOut(BaseModel):
    as_of: datetime
    items: list[CollectRequestSummaryOut]
    active: int
    bulk: CollectRequestSummaryOut | None
    collector: CollectorOut
    window: CollectWindowOut


class CollectItemOut(BaseModel):
    kind: str
    ref: str
    state: ItemState
    attempts: int
    not_before: datetime | None
    problem: str | None
    priority: int | None


class CollectCaseOrdersOut(BaseModel):
    total: int
    stored: int
    not_available: int
    failed: int
    waiting: int
    retry_at: datetime | None = None


class CollectCaseResultOut(BaseModel):
    case: CaseBriefOut
    status: str | None
    details_fetched_at: datetime | None
    details: ItemState
    orders: CollectCaseOrdersOut


class CollectStepOrdersOut(BaseModel):
    total: int
    stored: int
    not_available: int
    failed: int
    waiting: int


class CollectStepsOut(BaseModel):
    details: dict[str, int]
    orders: CollectStepOrdersOut


class CollectLeftOutOut(BaseModel):
    ref: str | None = None
    reason: str
    merged_into_ref_no: str | None = None
    count: int | None = None


class CollectRequestOut(CollectRequestSummaryOut):
    """`GET /admin/data-load/requests/{id}`: the summary, one page of items, the per-case result of a request of at
    most 20 cases, the steps for the progress panel, the collector and the court's limit."""

    items: list[CollectItemOut]
    items_total: int = Field(0, description="the items listed: every item, or those matching `q`")
    total_all: int | None = Field(None, description="the items without `q`; null when no `q` was sent")
    limit: int
    offset: int
    results: list[CollectCaseResultOut]
    steps: CollectStepsOut
    collector: CollectorOut
    window: CollectWindowOut
    left_out: list[CollectLeftOutOut]


_Date = date  # the type, for fields named `date`


class CollectIn(BaseModel):
    """`{kind: "cases", refs}` (1-20 cases), `{kind: "list", lines, force}` (1-200 lines) or `{kind: "day", date,
    scope}`."""

    kind: Literal["cases", "list", "day"]
    refs: list[str] | None = Field(None, description="1-20 cases (more: 400 `too_many`)")
    lines: list[str] | None = Field(
        None, max_length=200, description="1-200 lines (more: 422, before any line is read)"
    )
    force: bool = False
    date: _Date | None = None
    scope: Literal["never", "all"] = "never"


class CollectOut(BaseModel):
    request_id: uuid.UUID
    kind: str
    to_fetch: int
    queued: int
    already_waiting: int
    left_out: list[CollectLeftOutOut]
    priority: int
    expected_end: datetime | None


class CollectListCheckIn(BaseModel):
    lines: list[str] = Field(
        min_length=1, max_length=200, description="1-200 lines (more: 422, before any line is read)"
    )
    force: bool = False


class CollectLineOut(BaseModel):
    line: str
    state: Literal[
        "will_fetch",
        "already_has_details",
        "not_held",
        "several_match",
        "not_a_reference",
        "merged",
        "no_reference",
    ]
    case: CaseBriefOut | None
    cnr: str | None
    details_fetched_at: datetime | None
    merged_into_ref_no: str | None
    matches: int


class CollectListCheckOut(BaseModel):
    items: list[CollectLineOut]
    counts: dict[str, int]
    force: bool
    to_fetch: int
    plan: CollectPlanOut
    bulk: CollectRequestSummaryOut | None


class CollectDayCheckOut(BaseModel):
    date: date
    scope: Literal["never", "all"]
    lists: int
    cases_listed: int
    with_details: int
    details_from: datetime | None
    details_to: datetime | None
    never_fetched: int
    refreshed_recently: int
    no_reference: int
    to_fetch: int
    plan: CollectPlanOut
    bulk: CollectRequestSummaryOut | None


class CollectStopOut(BaseModel):
    request_id: uuid.UUID
    moved: int


# ------------------------------------------------------------------------------------------------ cause lists


class CauselistDateOut(BaseModel):
    date: date
    state: Literal["held", "loading", "no_list", "failed", "not_loaded"]
    lists: int
    benches: int
    entries: int


class CauselistDatesOut(BaseModel):
    """Design `portal-causelist`, decision 4: the dates of a range with lists or a queue row, and the date the
    screen opens on (court-public, the same for every reader)."""

    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date
    today: date
    default_date: date
    items: list[CauselistDateOut]


class CauselistOut(BaseModel):
    id: uuid.UUID
    list_type: str
    list_type_text: str | None
    label: str | None
    napix_causelist_id: int | None
    source: str
    entry_count: int
    entries_stored: int
    fetch_status: str
    parse_status: str
    has_pdf: bool
    # design court-data-freshness, decision 17: a corrected list (version > 1) and its earlier version
    version: int = 1
    supersedes_id: uuid.UUID | None = None
    superseded_at: datetime | None = None
    superseded: bool = False
    corrected_at: datetime | None = None
    last_checked_at: datetime | None = None


class CauselistBenchOut(BaseModel):
    bench_id: int | None
    label: str | None
    court_nos: list[str]
    source: str
    entries: int
    lists: list[CauselistOut]


class CauselistDayTotalsOut(BaseModel):
    benches: int
    lists: int
    entries: int


class CauselistDayOut(BaseModel):
    """Decision 2: one day's benches in court order with their lists (court-public)."""

    date: date
    state: Literal["held", "loading", "no_list", "failed", "not_loaded"]
    queue_status: str | None
    queue_finished_at: datetime | None
    previous_date: date | None
    next_date: date | None
    totals: CauselistDayTotalsOut
    benches: list[CauselistBenchOut]


class EntryRecommendationOut(BaseModel):
    office_code: str
    band: str
    score: float


class CauselistCountsOut(BaseModel):
    entries: int
    recommended: int
    mine: int
    claimable: int
    claimed: int
    unclaimed: int


class CauselistEntryOut(BaseModel):
    id: uuid.UUID
    causelist_id: uuid.UUID
    list_type: str
    bench_id: int | None
    bench_label: str | None
    court_no: str | None
    sr_no: int
    printed_sr_no: str | None
    section: str | None
    is_connected: bool
    with_text: str | None
    case_no_text: str | None
    cnr: str | None
    petitioner_text: str | None
    respondent_text: str | None
    pet_advocate_text: str | None
    res_advocate_text: str | None
    counsel_codes: list[str]
    remarks: str | None
    source: str
    resolution_status: str
    case: CaseSummaryOut | None
    visible: bool
    owner_office_code: str | None
    held_by_you: Literal["primary", "watcher"] | None
    in_pool: bool
    recommendations: list[EntryRecommendationOut]
    claimable: bool


class CauselistEntriesOut(BaseModel):
    """Decisions 1, 3, 6-8: every stored row of the place in court order, with the portal's facts scoped to the
    caller; `counts` are for the place before `q` and `only`."""

    date: date
    total: int
    counts: CauselistCountsOut
    items: list[CauselistEntryOut]
    # the list named by `list_id`, a superseded version included (`list.superseded`; court-data-freshness)
    list_: CauselistOut | None = Field(None, alias="list")


# ------------------------------------------------------------------------------------------------ department discovery


class DiscoveryRuleOut(BaseModel):
    kind: str  # keyword | exact | prefix
    rule_id: uuid.UUID
    office_code: str
    is_active: bool


class DiscoveryYearsOut(BaseModel):
    done: int
    waiting: int
    failed: int


class DiscoveryTermOut(BaseModel):
    id: uuid.UUID
    term: str
    active: bool
    departments: list[str]
    rules: list[DiscoveryRuleOut]
    years: DiscoveryYearsOut
    last_searched_at: datetime | None
    cases_found: int
    found_last_7_days: int
    full_sweep_queued_at: datetime | None
    recent_sweep_queued_at: datetime | None


class DiscoveryTermListOut(BaseModel):
    items: list[DiscoveryTermOut]
    total: int
    total_all: int | None = Field(None, description="with `q`: the count without it")


class DiscoveryRecommendationOut(BaseModel):
    office_code: str
    band: str
    score: float
    status: str


class DiscoveryCaseOut(BaseModel):
    case: CaseSummaryOut
    reg_year: int
    first_found_at: datetime
    last_found_at: datetime
    owner_office_code: str | None
    recommendation: DiscoveryRecommendationOut | None
    claimable: bool


class DiscoveryCaseListOut(BaseModel):
    items: list[DiscoveryCaseOut]
    total: int
    total_all: int | None = Field(None, description="with `q`: the count without it")


class DiscoverySearchIn(BaseModel):
    """A user's request on the Court search tab: a name (one of the department's terms) and the years to search."""

    name: str = Field(min_length=1, max_length=200)
    years: list[int] = Field(min_length=1, max_length=30)
    force: bool = Field(False, description="search again a name and year searched before")


class DiscoverySearchOut(BaseModel):
    term_id: uuid.UUID
    term: str
    years: list[int]
    queued: bool


class DiscoverySweepIn(BaseModel):
    term_id: uuid.UUID | None = None


class DiscoverySweepOut(BaseModel):
    terms: int
    rows_queued: int


class DiscoverySettingsOut(BaseModel):
    share: int
    from_year: int


class DiscoveryWindowOut(BaseModel):
    status: str
    started_at: datetime | None
    next_reset_at: datetime | None
    discovery_calls: int
    share_left: int
    family: Literal["hc"] = "hc"


class DiscoveryQueueCountsOut(BaseModel):
    pending: int
    waiting: int
    running: int
    failed: int


class DiscoveryQueueByKindOut(BaseModel):
    party_search: DiscoveryQueueCountsOut
    dossier: DiscoveryQueueCountsOut
    order_pdf: DiscoveryQueueCountsOut


class DiscoveryQueueOut(BaseModel):
    by_kind: DiscoveryQueueByKindOut


class DiscoveryTermCountsOut(BaseModel):
    active: int
    inactive: int


class DiscoveryCaseCountsOut(BaseModel):
    found: int
    created_by_discovery: int
    recommended_from_discovery: int


class DiscoveryFailureOut(BaseModel):
    kind: str
    ref: str
    last_error: str | None
    finished_at: datetime | None


class DiscoverySummaryOut(BaseModel):
    """`GET /admin/discovery`: system figures only, for the Data collection screens."""

    settings: DiscoverySettingsOut
    window: DiscoveryWindowOut
    queue: DiscoveryQueueOut
    terms: DiscoveryTermCountsOut
    cases: DiscoveryCaseCountsOut
    last_searched_at: datetime | None
    latest_failures: list[DiscoveryFailureOut]


# ------------------------------------------------------------------------------------------------ system health

HealthStatus = Literal["ok", "warn", "down", "unknown"]


class FactOut(BaseModel):
    label: str
    value: str


class CallOut(BaseModel):
    """One `napix_call_log` row as the System health screen shows it: who made it is never a name."""

    called_at: datetime
    answered: bool
    ok: bool
    duration_ms: int
    http_status: int | None
    napix_status: int | None
    error_family: str | None
    reason: str
    by: Literal["background", "person", "you"]


class Rate24Out(BaseModel):
    calls: int
    answered: int
    failed: int
    rate: float | None = Field(description="answered / calls; null without calls")
    p50_ms: int | None
    p95_ms: int | None


class Rate7Out(BaseModel):
    calls: int
    answered: int
    failed: int
    rate: float | None


class HourBucketOut(BaseModel):
    hour: datetime = Field(description="the IST hour's start")
    answered: int
    failed: int
    avg_ms: int | None


class ApiTestStateOut(BaseModel):
    available: bool
    reason: str | None
    cost: int = Field(description="court calls one test makes")
    next_allowed_at: datetime | None


class LastTestOut(BaseModel):
    at: datetime
    ok: bool | None
    by_you: bool


class ApiCardOut(BaseModel):
    key: str
    label: str
    label_key: str
    group: str
    status: HealthStatus
    status_word: str
    last_call: CallOut | None
    h24: Rate24Out
    d7: Rate7Out
    hours: list[HourBucketOut] = Field(description="24 IST hours, oldest first")
    test: ApiTestStateOut
    last_test: LastTestOut | None


class ApiGroupOut(BaseModel):
    key: str
    label: str
    cards: list[ApiCardOut]
    working: int = Field(description="cards Working")
    total: int
    status: HealthStatus = Field(description="the worst known card status; unknown when none is known")


class CourtSummaryOut(BaseModel):
    working: int
    unsteady: int
    failing: int
    no_recent: int
    total: int


class SystemHealthOut(BaseModel):
    """`GET /admin/system-health` (design `api-health-checker`): the court cards from the call log. Never calls
    NAPIX, never probes services."""

    as_of: datetime
    napix_enabled: bool
    window: NapixWindowOut
    dc_window: NapixDcWindowOut
    groups: list[ApiGroupOut] = Field(description="the 17 High Court cards in four groups")
    summary: CourtSummaryOut
    dc_groups: list[ApiGroupOut] = Field(
        description="the 11 District Court cards (keys `dc_…`) in three groups (design system-health-tabs)"
    )
    dc_summary: CourtSummaryOut


class DayBucketOut(BaseModel):
    date: date
    calls: int
    answered: int
    failed: int
    avg_ms: int | None


class SampleOut(BaseModel):
    available: bool
    label: str | None
    values: dict[str, Any] = Field(description="non-personal values only; never a name")
    reason: str | None


class TechnicalOut(BaseModel):
    name: str
    path: str
    method: str
    input_fields: list[str]
    family: Literal["hc", "dc"] = Field(description="the court family of the API's client")


class ApiDetailOut(BaseModel):
    card: ApiCardOut
    days: list[DayBucketOut] = Field(description="7 IST days, oldest first")
    recent: list[CallOut] = Field(description="the last 10 calls, newest first")
    sample: SampleOut
    technical: TechnicalOut


class ApiTestInputOut(BaseModel):
    label: str
    values: dict[str, Any]


class ApiTestSummaryOut(BaseModel):
    kind: Literal["rows", "record", "pdf"]
    row_count: int | None
    field_names: list[str]
    facts: list[FactOut]


class EnvelopeItemOut(BaseModel):
    name: str
    shown: str = Field(description="the value as shown: dept_id masked, request_str never")
    note: str
    length: int | None = None


class HeaderOut(BaseModel):
    name: str
    shown: str


class SentRequestOut(BaseModel):
    method: str
    url: str
    plain: str
    envelope: list[EnvelopeItemOut]


class RateLimitOut(BaseModel):
    limit: int | None = None
    remaining: int | None = None


class StructurePathOut(BaseModel):
    path: str
    type: str
    count: int


class StructureOut(BaseModel):
    """An answer's field paths, types and counts; never a value (design `system-health-inspector`, decision 5)."""

    paths: list[StructurePathOut]
    total: int
    more: int
    depth_limited: bool


class InventoryDiffOut(BaseModel):
    checked: bool
    new: list[str] = Field(description="paths not in the field inventory: a field without a home, report it")
    absent: list[str] = Field(description="inventory paths not in this answer (information)")


class ApiTestOut(BaseModel):
    """One court call's outcome, summarised; the payload is never returned. A court failure is `ok: false`."""

    api: str
    ok: bool
    answered: bool
    status: HealthStatus
    reason: str
    http_status: int | None
    napix_status: int | None
    error_family: str | None
    duration_ms: int
    attempts: int
    called_at: datetime
    token_verified: bool | None
    remaining: int | None
    input: ApiTestInputOut
    summary: ApiTestSummaryOut
    request: SentRequestOut
    edited: bool
    rate_limit: RateLimitOut
    structure: StructureOut | None
    inventory_diff: InventoryDiffOut | None
    response_id: uuid.UUID | None
    response_available: bool
    http_meaning: str | None
    napix_meaning: str | None


class ConsoleValuesIn(BaseModel):
    """The console's form: NAPIX parameter name -> value (design `system-health-inspector`, decision 8)."""

    values: dict[str, str | int | None] = Field(default_factory=dict)


class ConsoleFieldOut(BaseModel):
    name: str
    value: str
    prefilled: bool
    source: Literal["settings", "held", "empty"]
    editable: bool
    mandatory: bool = Field(description="as the specification says")
    required: bool = Field(description="the console needs a value")
    format: str
    meaning: str
    hint: str | None


class TemplatesOut(BaseModel):
    curl: str
    note: str


class ConsoleRequestOut(BaseModel):
    """`POST /admin/system-health/napix/{api}/preview`: the request for the form's values. No call."""

    api: str
    label: str
    method: str
    method_note: str | None
    url: str
    plain: str
    plain_sha256: str
    plain_complete: bool
    no_input_note: str | None
    envelope: list[EnvelopeItemOut]
    headers: list[HeaderOut]
    request_token: str | None = Field(description="HMAC-SHA256 under the published hash key; not secret")
    templates: TemplatesOut


class ConsoleSampleOut(BaseModel):
    available: bool
    label: str | None
    reason: str | None


class LastSendOut(BaseModel):
    at: datetime
    by: Literal["you", "person"]
    recorded: bool = Field(description="false for tests before this version: the new facts are null")
    edited: bool | None
    ok: bool
    answered: bool
    status: HealthStatus
    reason: str
    method: str
    url: str
    plain: str | None
    params_sha256: str | None
    http_status: int | None
    http_meaning: str | None
    napix_status: int | None
    napix_meaning: str | None
    error_family: str | None
    duration_ms: int
    attempts: int
    remaining: int | None
    rate_limit: RateLimitOut | None
    window_reset_at: datetime | None
    token_verified: bool | None
    summary: ApiTestSummaryOut | None
    structure: StructureOut | None
    inventory_diff: InventoryDiffOut | None
    response_id: uuid.UUID | None
    response_available: bool
    same_plain_as_form: bool | None


class LatestAnswerOut(BaseModel):
    at: datetime
    by: Literal["you", "person", "background"]
    structure: StructureOut | None
    inventory_diff: InventoryDiffOut | None
    response_id: uuid.UUID | None
    response_available: bool
    # the stored answer is over HEALTH_RAW_MAX_BYTES: no structure is read (design followups-oct, decision 9)
    response_too_large: bool = False


class DocLinkOut(BaseModel):
    doc: str
    page: int
    section: str
    available: bool = True


class ConsoleOut(ConsoleRequestOut):
    """`GET /admin/system-health/napix/{api}/console`: the request console of one court API. Never calls NAPIX."""

    family: Literal["hc", "dc"] = Field(description="the court family of the API (design system-health-tabs)")
    fields: list[ConsoleFieldOut]
    sample: ConsoleSampleOut
    send: ApiTestStateOut
    last_send: LastSendOut | None
    latest_answer: LatestAnswerOut | None
    doc: DocLinkOut
    full_answer_allowed: bool
    not_saved_note: str
    full_answer_note: str | None


class StoredResponseOut(BaseModel):
    """The verbatim decrypted answer (State-wide viewers only; audited `napix.response_viewed`)."""

    api: str
    source: Literal["send", "latest"]
    response_id: uuid.UUID
    fetched_at: datetime
    last_seen_at: datetime
    token_verified: bool | None
    bytes: int
    payload: Any


class ReferenceInputOut(BaseModel):
    name: str
    mandatory: bool
    required: bool
    format: str
    meaning: str
    note: str | None


class ReferencePathOut(BaseModel):
    path: str
    type: str


class ReferenceOutputsOut(BaseModel):
    kind: Literal["json", "pdf"]
    note: str | None
    paths: list[ReferencePathOut]


class ReferenceStatusOut(BaseModel):
    code: str
    name: str | None
    meaning: str
    listed: bool = Field(description="listed for this API in the specification")


class ReferenceLinkOut(BaseModel):
    doc: str
    page: int
    label: str


class ReferenceOut(BaseModel):
    """`GET /admin/system-health/napix/{api}/reference`: the in-app NAPIX reference. Static."""

    api: str
    inputs: list[ReferenceInputOut]
    outputs: ReferenceOutputsOut
    statuses: list[ReferenceStatusOut]
    build_steps: list[str]
    read_steps: list[str]
    doc: DocLinkOut
    general_links: list[ReferenceLinkOut]
    family: Literal["hc", "dc"] = "hc"
    family_note: str | None = Field(None, description="what differs for this API's court family")


class NapixDocOut(BaseModel):
    doc: str
    title: str
    pages: int
    available: bool


class AcceptedOut(BaseModel):
    at: datetime
    api_label: str
    http_status: int


class TokenRequestOut(BaseModel):
    at: datetime | None
    ok: bool
    outcome: str | None
    http_status: int | None
    duration_ms: int | None
    rate_limit: RateLimitOut


class TokenFailureOut(BaseModel):
    at: datetime | None
    family: str | None


class TokenEndpointOut(BaseModel):
    method: str
    url: str
    body: str
    content_type: str
    auth_note: str


class TokenCheckStateOut(BaseModel):
    allowed: bool
    reason: str | None
    next_allowed_at: datetime | None


class NapixTokenOut(BaseModel):
    """`GET /admin/system-health/token`: the access token's state, read with no call; never the token."""

    status: HealthStatus
    napix_enabled: bool
    shared_store: bool
    held: bool
    ttl_seconds: int | None
    renewing_soon: bool
    valid_until: datetime | None
    expires_at: datetime | None
    obtained_at: datetime | None
    token_type: str | None
    scope: str | None
    accepted_since: AcceptedOut | None
    rejected_since: int
    last_request: TokenRequestOut | None
    last_failure: TokenFailureOut | None
    requests_today: int
    endpoint: TokenEndpointOut
    curl_token: str
    check: TokenCheckStateOut


class NapixTokenCheckOut(BaseModel):
    """`POST /admin/system-health/token/check`: one token request's outcome; never the token."""

    ok: bool
    http_status: int | None
    outcome: str | None
    duration_ms: int
    expires_in: int | None
    rate_limit: RateLimitOut
    token: NapixTokenOut


class ServiceCheckOut(BaseModel):
    key: str
    label: str
    group: str = Field(description="the group key (design system-health-tabs, decision 16)")
    status: HealthStatus
    headline: str
    facts: list[FactOut]
    duration_ms: int


class OverallCountsOut(BaseModel):
    court_working: int = Field(description="High Court cards Working (of the 17)")
    court_total: int
    dc_working: int = Field(description="District Court cards Working (of the 11)")
    dc_total: int
    services_working: int
    services_total: int
    attention: int
    not_working: int


class OverallOut(BaseModel):
    status: HealthStatus
    sentence_key: Literal["everything_working", "need_attention", "not_working", "not_known"]
    counts: OverallCountsOut


class ServiceGroupOut(BaseModel):
    key: str
    label: str
    working: int
    total: int
    status: HealthStatus = Field(description="the worst known check status; unknown when none is known")


class ServicesOut(BaseModel):
    """`GET /admin/system-health/services`: the ASLMS service checks, their groups and the overall line. Never calls
    NAPIX."""

    checked_at: datetime
    overall: OverallOut
    services: list[ServiceCheckOut]
    groups: list[ServiceGroupOut]


# ------------------------------------------------------------------------------------------------ the Case Assistant


class AssistantLimitsOut(BaseModel):
    questions_per_hour: int
    used_last_hour: int
    question_max_chars: int
    messages_per_conversation: int


class AssistantEngineOut(BaseModel):
    """The local model's readiness (design assistant-ollama, decision 13); `reason` when not ready: `not_loaded`,
    `unreachable`, `missing`, `not_local` or `cloud`."""

    kind: Literal["ollama", "case_record"]
    model: str
    readiness: Literal["ready", "loading", "unavailable"]
    reason: str | None = None


class AssistantWorkQuestionOut(BaseModel):
    """One My Work question the caller may ask (design assistant-ollama-work, decision 3): its key, label and example
    chip."""

    key: str
    label: str
    example: str


class AssistantResearchStateOut(BaseModel):
    """`off` (switched off or not the local model), `building` (under 99% of current chunks embedded under the live
    model key), `ready`, or `unavailable` (the embedding model is not ready)."""

    state: Literal["off", "building", "ready", "unavailable"]
    coverage: float | None = None


class AssistantSummariesStateOut(BaseModel):
    state: Literal["off", "ready", "unavailable"]


class AssistantSimilarStateOut(BaseModel):
    state: Literal["off", "building", "ready"]


class AssistantPrecedentMineOut(BaseModel):
    in_progress: bool = False
    left_today: int = 0


class AssistantPrecedentStateOut(BaseModel):
    state: Literal["off", "ready", "unavailable"]
    cases_max: int = 0
    queue: int = 0
    mine: AssistantPrecedentMineOut = Field(default_factory=AssistantPrecedentMineOut)


class AssistantStatusOut(BaseModel):
    """`GET /assistant/status` (design assistant, decision 2): `state` `not_implemented` while `sourcetrace` is
    chosen and no connector exists (row 36); `banner` the notice every Assistant screen shows. Design
    assistant-ollama: `engine` the local model's readiness (reading it may start a load), `internal_records` `switch`
    in ollama mode (the case tab's "Include This Case's Internal Records") and `never` otherwise."""

    mode: Literal["off", "preview", "sourcetrace", "ollama"]
    state: Literal["off", "preview", "not_implemented", "ready"]
    banner: str | None
    limits: AssistantLimitsOut
    scopes: list[Literal["case", "my_cases", "research", "my_work"]]
    engine: AssistantEngineOut | None = None
    internal_records: Literal["switch", "never"] = "never"
    work_questions: list[AssistantWorkQuestionOut] = Field(
        default_factory=list,
        description="design assistant-ollama-work: the My Work questions the caller may ask, in ollama and preview modes "
        "only (empty otherwise)",
    )
    research: AssistantResearchStateOut = Field(
        default_factory=lambda: AssistantResearchStateOut(state="off"),
        description="design research-index, decision 32: the meaning search's state and coverage",
    )
    summaries: AssistantSummariesStateOut = Field(
        default_factory=lambda: AssistantSummariesStateOut(state="off"),
        description="design similar-and-summaries, decision 27: off, ready or unavailable",
    )
    similar: AssistantSimilarStateOut = Field(
        default_factory=lambda: AssistantSimilarStateOut(state="off"),
        description="design similar-and-summaries, decision 27: off, building or ready",
    )
    precedent: AssistantPrecedentStateOut = Field(
        default_factory=lambda: AssistantPrecedentStateOut(state="off"),
        description="design precedent-notes, decision 25: off, ready or unavailable, the cap, the queue and the "
        "caller's own count",
    )


class AssistantFiltersIn(BaseModel):
    """Design research-index, decision 20: court-public filters for My Cases and All Court Orders, applied on the
    server (400 `filters_not_allowed` for another scope, 400 `filters_unavailable` when the research index does not
    serve the question (switch off or preview mode), 400 `bad_filter` for an unknown outcome or act key or `from` after
    `to`). `against_state` is read by rule: allowed or partly allowed with the State as a current respondent, or
    dismissed with the State as a current petitioner."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    forms: list[Literal["judgment", "final", "interim"]] | None = None
    substantive_only: bool | None = None
    outcomes: list[str] | None = Field(None, max_length=10)
    against_state: bool | None = None
    cites: str | None = Field(None, max_length=200)
    act: str | None = Field(None, max_length=200)
    date_from: date | None = Field(None, alias="from")
    date_to: date | None = Field(None, alias="to")
    # design similar-and-summaries, decision 10: at most 10 case ids, All Court Orders only (400 `bad_filter` above 10,
    # for an unknown or merged case)
    cases: list[uuid.UUID] | None = Field(None, max_length=100)

    def as_dict(self) -> dict[str, Any]:
        return {
            "cases": [str(c) for c in self.cases] if self.cases else None,
            "forms": self.forms,
            "substantive_only": self.substantive_only,
            "outcomes": self.outcomes,
            "against_state": self.against_state,
            "cites": self.cites,
            "act": self.act,
            "from": self.date_from,
            "to": self.date_to,
        }


class AssistantFiltersOut(BaseModel):
    """Design research-index-portal, decision 9: the filters a question was asked with, as stored in
    `scope_info.filters` (only the keys that were set; dates as `YYYY-MM-DD`)."""

    model_config = ConfigDict(populate_by_name=True)

    cases: list[str] | None = None
    forms: list[Literal["judgment", "final", "interim"]] | None = None
    substantive_only: bool | None = None
    outcomes: list[str] | None = None
    against_state: bool | None = None
    cites: str | None = None
    act: str | None = None
    date_from: date | None = Field(None, alias="from", serialization_alias="from")
    date_to: date | None = Field(None, alias="to", serialization_alias="to")


class AssistantFilterChoiceOut(BaseModel):
    value: str = Field(description="the act key, or the citation as stored")
    label: str = Field(description="the act's most common printed name, or the citation")
    detail: str | None = Field(None, description="a citation's most common printed case name")
    orders: int = Field(description="current court-order readings that name the value")


class AssistantFilterChoicesOut(BaseModel):
    """`GET /assistant/filter-choices` (design research-index-portal, decision 10): court-public values from current
    court-order readings; `ready` false (no items) while the list is being built or after it ran out of time."""

    kind: Literal["act", "cites"]
    ready: bool
    items: list[AssistantFilterChoiceOut]


class AssistantAskIn(BaseModel):
    """Extra fields are refused (422): no client flag can ask for internal records (design assistant-ollama,
    decision 4); the server decides from the stored conversation alone."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=4000)
    scope: Literal["case", "my_cases", "research", "my_work"] = Field(
        description="my_work (design assistant-ollama-work): ollama and preview modes only, never with a case; the server "
        "chooses the question"
    )
    case: str | None = Field(None, max_length=100, description="case id, ref_no or CNR; only for scope case")
    conversation_id: uuid.UUID | None = None
    include_related: bool = True
    filters: AssistantFiltersIn | None = Field(
        None, description="design research-index: only for my_cases and research"
    )


class AssistantCaseBriefOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    case_no_text: str | None


class AssistantConversationOut(BaseModel):
    id: uuid.UUID
    scope: Literal["case", "my_cases", "research", "my_work"]
    case: AssistantCaseBriefOut | None
    title: str | None
    last_message_at: datetime | None
    created_at: datetime
    message_count: int
    internal_included_at: datetime | None = Field(
        None,
        description="when the asker switched on this case's internal records (design assistant-ollama); null when "
        "court-only",
    )


class AssistantConversationListOut(BaseModel):
    total: int
    total_all: int | None = None
    items: list[AssistantConversationOut]


class AssistantCitationCaseOut(BaseModel):
    """`id` only when the reader can open the case; CNR and case number are court-public."""

    id: uuid.UUID | None
    case_no_text: str | None
    cnr: str | None
    visible: bool


class AssistantOpenOut(BaseModel):
    """`document`: an API file route (the portal adds its relay prefix and `#page=`); `court_order`: the court-record
    view of a cited order of a case the reader cannot open (`/assistant/court-orders/{id}?message=`); `case_tab`: a
    portal path of the case page (the notes tab for a note, the custody tab for the file movement, the details tab for
    Case Details)."""

    kind: Literal["document", "court_order", "case_tab", "claim"]
    href: str


class AssistantCitedNoteOut(BaseModel):
    id: uuid.UUID
    seq_no: int
    kind_label: str
    corrected_by_seq_no: int | None = None


class AssistantWorkRowOut(BaseModel):
    """A My Work row (design assistant-ollama-work, decisions 9 and 10): the list it came from, when it was read, and
    the question's allow-listed fields (re-filtered at every read; empty when the reader can no longer open the
    case)."""

    list_label: str | None = None
    as_of: datetime | None = None
    fields: dict[str, Any] = Field(default_factory=dict)


class AssistantQuoteOut(BaseModel):
    """A quote of the answer matched in the stored text: `src` offsets, the page, and whether the words were found
    exactly (`exact` false: the whole passage is marked)."""

    src: list[int]
    page: int | None = None
    exact: bool


class AssistantCitationOut(BaseModel):
    """Design assistant-ollama, decisions 8 and 9: `label` (`S1`..) and `cited` on local-model answers (every source
    given is listed; `cited` false under "Other Sources Given"); `context` the text given to the model (court kinds as
    stored; Case Details and internal kinds re-rendered at read time; null when unavailable); `internal` for the
    department's own records."""

    document_id: uuid.UUID | None
    order_id: uuid.UUID | None = None
    case: AssistantCitationCaseOut
    source_kind: Literal[
        "court_order",
        "court_filing",
        "case_details",
        "note",
        "file_movement",
        "department_document",
        "work_row",
    ]
    doc_type_label: str | None
    doc_date: date | None
    order_no: str | None = None
    uploaded_by: OfficeRefOut | None = Field(
        None,
        description='a court order uploaded on a case entered by hand: the office that uploaded it (shown as "Uploaded '
        'by <office name>"; design manual-case-entry, decision 44); null otherwise',
    )
    page: int | None = None
    passage: str | None
    related: bool
    available: bool
    unavailable_reason: str | None = Field(
        None,
        description="set when the source is no longer available to the reader; every field naming it is then null",
    )
    open: AssistantOpenOut | None
    label: str | None = None
    cited: bool = True
    context: str | None = None
    note: AssistantCitedNoteOut | None = None
    internal: bool = False
    what: Literal["note_attachment"] | None = None
    visibility: Literal["case_scope", "counsel_shared", "private_to_office"] | None = Field(
        None,
        description="an internal record's own setting (a file movement with remarks counts as private_to_office); "
        "the portal presets Copy to note to the narrowest of the cited records",
    )
    work: AssistantWorkRowOut | None = Field(None, description="a My Work row (`work_row`) only")
    # design research-index, decisions 13 and 29: a court-order citation found through the research index
    chunk_id: uuid.UUID | None = None
    reading_id: uuid.UUID | None = None
    paragraphs: list[int] | None = None
    src: list[int] | None = Field(None, description="the passage's offsets in the order's stored text")
    pdf_sha256: str | None = None
    text_sha256: str | None = None
    parser_version: int | None = None
    chunker_version: int | None = None
    model_key: str | None = None
    match: Literal["words", "meaning", "both"] | None = None
    same_words_in: int | None = Field(None, description="other orders in scope holding the same words")
    quotes: list[AssistantQuoteOut] = Field(default_factory=list)
    text_changed: bool = Field(False, description="the order's stored text has changed since the answer")


class AssistantEngineBriefOut(BaseModel):
    kind: Literal["ollama", "case_record"]  # case_record: a quick fact (design assistant-polish)
    model: str | None = None


class AssistantChecksOut(BaseModel):
    """Design research-index, decision 29: the sentence checks, counts only (absent on answers before them)."""

    invalid_markers: int = 0
    cut_short: bool = False
    sentences: int | None = None
    kept: int | None = None
    removed: dict[str, int] | None = None
    withheld: Literal["first_sentence", "majority", "none_cited"] | None = None


class AssistantRetrievalOut(BaseModel):
    """Design research-index, decision 29: how the sources were found, counts only. `kind` `hybrid` (words and
    meaning), `words_only` (the index without the question's vector; `reason`) or `words` (today's word search)."""

    kind: Literal["hybrid", "words_only", "words"]
    reason: str | None = None
    model_key: str | None = None
    embed_ms: int | None = None
    lists: dict[str, int] | None = None
    fused: int | None = None
    stale_dropped: int | None = None


class AssistantErrorOut(BaseModel):
    family: str | None
    message: str


class AssistantWorkOut(BaseModel):
    """A My Work answer (design assistant-ollama-work, decision 4): the question chosen, how it was chosen (`model`,
    `keyword` or `none`), the total and the rows shown, the list and its full-list link. The text is the server's."""

    question: str | None
    label: str | None
    chosen_by: Literal["model", "keyword", "none"]
    total: int
    shown: int
    list_label: str | None
    full_list_href: str | None
    scan_capped: bool = False


class AssistantMessageOut(BaseModel):
    """`content` null when hidden (`hidden_reason`: an answer that drew on a court filing the reader can no longer
    see). A failed answer carries `error` in words."""

    id: uuid.UUID
    role: Literal["user", "assistant", "system"]
    created_at: datetime
    content: str | None
    hidden_reason: str | None = None
    engine: AssistantEngineBriefOut | None = None
    checks: AssistantChecksOut | None = None
    retrieval: AssistantRetrievalOut | None = None
    internal_used: bool = False
    suggest_internal: bool = False
    suggest_work: bool = Field(
        False, description="a My Cases or All Court Orders answer whose question looks like one for My Work"
    )
    work: AssistantWorkOut | None = None
    mode: Literal["preview", "sourcetrace", "ollama"] | None = None
    outcome: Literal["answered", "no_match", "failed"] | None = None
    error: AssistantErrorOut | None = None
    reply_to_id: uuid.UUID | None = None
    citations: list[AssistantCitationOut]
    filters: AssistantFiltersOut | None = Field(
        None,
        description="design research-index-portal: the filters a question was asked with (question messages only; "
        "null otherwise and when none was set)",
    )


class AssistantAskOut(BaseModel):
    conversation: AssistantConversationOut
    question: AssistantMessageOut
    answer: AssistantMessageOut


class AssistantInternalIn(BaseModel):
    """`POST /assistant/internal-records` (design assistant-ollama, decision 4)."""

    model_config = ConfigDict(extra="forbid")

    case: str = Field(max_length=100, description="case id, ref_no or CNR")
    conversation_id: uuid.UUID | None = None


class AssistantInternalOut(BaseModel):
    conversation_id: uuid.UUID
    case_id: uuid.UUID
    internal_included_at: datetime
    new_conversation: bool


class AssistantThreadOut(BaseModel):
    conversation: AssistantConversationOut
    messages: list[AssistantMessageOut]
    has_more: bool


class AssistantCourtOrderOut(BaseModel):
    id: uuid.UUID
    order_no: str | None = Field(
        None, description="null for a court order uploaded on a case entered by hand"
    )
    order_date: date
    kind: str
    judge: str | None
    uploaded_by: OfficeRefOut | None = Field(
        None,
        description='the office that uploaded a court order on a case entered by hand (shown as "Uploaded by <office '
        'name>"); null for an order of the court record',
    )


class AssistantCourtCaseOut(BaseModel):
    """The court-public facts of the case only: never the owner, recommendations, custody, stage, notes, documents,
    alerts or `ref_no`."""

    cnr: str | None
    case_no_text: str | None
    filing_no_text: str | None
    court: str | None
    bench: str | None
    case_type: str | None
    year: int | None
    status: str | None
    parties: list[str]
    advocates: list[str]
    acts: list[str]
    last_hearing_date: date | None
    next_hearing_date: date | None
    next_hearing: NextHearingOut | None = None


class AssistantCourtOrderViewOut(BaseModel):
    order: AssistantCourtOrderOut
    case: AssistantCourtCaseOut
    case_visible: bool


class AssistantHighlightOut(BaseModel):
    start: int
    end: int
    kind: Literal["passage", "quote"]
    exact: bool


class AssistantPassageOut(BaseModel):
    """Design research-index, API: the stored text of a cited order's page, with the passage and quotes as offsets
    relative to the page (none when `text_changed`)."""

    order_id: uuid.UUID
    document_id: uuid.UUID
    page: int
    page_count: int
    page_text: str
    highlights: list[AssistantHighlightOut]
    text_changed: bool


# ------------------------------------------------------------------------------------------------ similar cases and
# case summaries (design similar-and-summaries, "API")


class SimilarPassageOut(BaseModel):
    """The matching order passage of a similar case (decision 7): court text, never AI text; `citation` holds row 251's
    citation fields so the passage view highlights it."""

    order_id: uuid.UUID
    order_date: date | None = None
    form: str | None = None
    part: str | None = None
    page: int | None = None
    excerpt: str
    citation: dict[str, Any]


class SimilarCaseOut(BaseModel):
    """One similar case: court-public facts only (never an owner, department, custody, stage, recommendation or next
    hearing); `ref_no` only when `can_open`."""

    case_id: uuid.UUID
    case_no: str | None = None
    year: int | None = None
    case_type: str | None = None
    category: str | None = None
    status: str | None = None
    disposal_date: date | None = None
    disposal_nature: str | None = None
    outcome: str | None = None
    outcome_against_state: bool = False
    similarity: float | None = None
    matched_on: Literal["passage", "case_details"]
    passage: SimilarPassageOut | None = None
    can_open: bool
    ref_no: str | None = None


class SimilarCasesOut(BaseModel):
    """`GET /cases/{ref}/similar` (decision 6)."""

    state: Literal["ready", "off", "building", "no_vector"]
    items: list[SimilarCaseOut]


class SimilarSearchIn(BaseModel):
    """`POST /assistant/similar-cases` (decision 8): a description of 10 to 2,000 characters and the All Court Orders
    filters."""

    model_config = ConfigDict(extra="forbid")

    description: str = Field(..., min_length=10, max_length=2000)
    filters: AssistantFiltersIn | None = None


class SimilarRetrievalOut(BaseModel):
    kind: Literal["hybrid", "words_only"]
    reason: str | None = None
    lists: dict[str, int]
    fused: int


class SimilarSearchOut(BaseModel):
    items: list[SimilarCaseOut]
    retrieval: SimilarRetrievalOut
    search_id: uuid.UUID


class SummaryRefOut(BaseModel):
    label: str
    page: int | None = None
    src: list[int] | None = None
    exact: bool = False


class SummaryItemOut(BaseModel):
    text: str
    labels: list[str]
    refs: list[SummaryRefOut] = Field(default_factory=list)


class SummaryPartOut(BaseModel):
    key: str
    heading: str
    items: list[SummaryItemOut]


class SummaryLeftOutOut(BaseModel):
    order_id: uuid.UUID | None = None
    order_date: date | None = None
    reason: str | None = None


class SummaryVersionOut(BaseModel):
    """One version of a summary (decisions 16 to 18): the checked parts under ASLMS's headings, the removed-sentences
    line, the citations (`text_changed` re-checked on read) and what was given and left out."""

    id: uuid.UUID
    version: int
    written_at: datetime
    model: str
    outcome: Literal["written", "withheld"]
    trigger: str
    parts: list[SummaryPartOut]
    removed_note: str | None = None
    shortened: int = Field(
        0,
        description="the earlier-order sentences of the history ASLMS left out to keep a case summary to its length "
        "(design summaries-long-cases, decision 6); 0 for an order summary, a withheld version and versions before "
        "row 330",
    )
    withheld_text: str | None = None
    citations: list[dict[str, Any]]
    orders_given: int
    orders_total: int
    left_out: list[SummaryLeftOutOut]


class SummaryRequestStateOut(BaseModel):
    state: Literal["waiting", "running", "done", "failed"]
    created_at: datetime
    message: str | None = None


class SummaryOut(BaseModel):
    """`GET /cases/{ref}/summary` and its order form (decision 17)."""

    state: Literal["none", "writing", "current", "refreshing", "out_of_date", "withheld", "paused"]
    label: str
    summary: SummaryVersionOut | None = None
    versions: int
    request: SummaryRequestStateOut | None = None


class SummaryVersionBriefOut(BaseModel):
    id: uuid.UUID
    version: int
    written_at: datetime
    outcome: Literal["written", "withheld"]
    trigger: str
    model: str
    prompt_version: int
    orders_given: int
    orders_total: int
    checks: dict[str, Any]
    current: bool


class SummaryVersionListOut(BaseModel):
    items: list[SummaryVersionBriefOut]


# ------------------------------------------------------------------------------------------------ State Insights
# design state-insights (row 258): the scopes, the cross-filtered overview, the case list, the export fields, the
# groupings administration and the cause-title names


class InsightsScopeDefaultOut(BaseModel):
    scope: str | None = None
    department: str | None = None


class InsightsScopesOut(BaseModel):
    """`GET /insights/scopes`: whether the State view is open, the departments of the switch and the default view."""

    state: bool
    departments: list[OfficeRefOut]
    default: InsightsScopeDefaultOut


class InsightsScopeOut(BaseModel):
    kind: str
    department: OfficeRefOut | None = None


class InsightsCoverageOut(BaseModel):
    """Decision 4: what the counts cover; `facts_waiting` cases are counted with empty readings."""

    court: str
    listed_since: date | None = None
    facts_waiting: int
    facts_built_at: datetime | None = None
    line: str


class InsightsChipOut(BaseModel):
    param: str
    value: str
    label: str


class InsightsHeadlineOut(BaseModel):
    cases: int
    state_cases: int
    contempt: int
    over_5_years: int
    hearing_7_days: int
    not_claimed: int
    applications_inside: int
    applications_main_not_held: int


class InsightsBucketOut(BaseModel):
    key: str
    label: str
    count: int


class InsightsBandOut(BaseModel):
    key: str
    label: str


class InsightsKindRowOut(BaseModel):
    key: str
    label: str
    total: int
    by_age: dict[str, int]


class InsightsKindByAgeOut(BaseModel):
    bands: list[InsightsBandOut]
    rows: list[InsightsKindRowOut]


class InsightsDepartmentOut(BaseModel):
    """Decision 21: three bands side by side, never added together."""

    code: str
    name: str
    claimed: int
    likely: int
    named: int


class InsightsUnitOut(BaseModel):
    code: str
    name: str
    claimed: int


class InsightsBandsOut(BaseModel):
    claimed: int
    likely: int
    named: int


class InsightsTrendOut(BaseModel):
    month: str
    registered: int
    disposed: int


class InsightsComplianceOut(BaseModel):
    code: str
    name: str
    overdue: int
    due_soon: int


class InsightsHolderOut(BaseModel):
    code: str
    name: str
    overdue: int


class InsightsScorecardOut(BaseModel):
    code: str
    name: str
    claimed: int
    likely: int
    named_only: int
    contempt_claimed: int
    hearing_7_days: int
    overdue_actions: int
    compliance_overdue: int
    median_days_to_claim: float | None = None


class InsightsAccountabilityOut(BaseModel):
    action: list[InsightsBucketOut]
    compliance: list[InsightsComplianceOut]
    holders: list[InsightsHolderOut]
    scorecard: list[InsightsScorecardOut] | None = None


class InsightsOut(BaseModel):
    """`GET /insights`: every chart counts with every filter except its own dimension (decision 22)."""

    scope: InsightsScopeOut
    generated_at: datetime
    coverage: InsightsCoverageOut
    chips: list[InsightsChipOut]
    headline: InsightsHeadlineOut
    kind_by_age: InsightsKindByAgeOut
    next_hearing: list[InsightsBucketOut]
    age: list[InsightsBucketOut]
    filed: list[InsightsBucketOut]
    subjects: list[InsightsBucketOut]
    posts: list[InsightsBucketOut]
    counsel: list[InsightsBucketOut]
    outcomes: list[InsightsBucketOut]
    departments: list[InsightsDepartmentOut] | None = None
    units: list[InsightsUnitOut] | None = None
    department_bands: InsightsBandsOut | None = None
    unmapped_named: int
    trend: list[InsightsTrendOut]
    accountability: InsightsAccountabilityOut


class InsightsCaseRefOut(BaseModel):
    id: uuid.UUID
    ref_no: str
    case_no: str | None = None
    cnr: str | None = None


class InsightsKindOut(BaseModel):
    code: str
    label: str


class InsightsWhoOut(BaseModel):
    """Decision 26: who has the case, with the parts the portal names through `OfficeName`."""

    kind: str
    text: str
    officer_name: str | None = None
    designation: str | None = None
    office_code: str | None = None
    department_code: str | None = None
    recommended_to: str | None = None
    more: int = 0


class InsightsNextHearingOut(BaseModel):
    on: date | None = None
    basis: str | None = None


class InsightsCaseItemOut(BaseModel):
    case: InsightsCaseRefOut
    kind: InsightsKindOut
    status: str
    who: InsightsWhoOut
    next_hearing: InsightsNextHearingOut
    disposal_date: date | None = None
    departments_named: list[OfficeRefOut]
    phrases_unmapped: list[str]
    applications_pending: int | None = None
    state_case: bool
    state_basis: list[str]


class InsightsCasesOut(BaseModel):
    items: list[InsightsCaseItemOut]
    total: int
    page: int
    page_size: int
    sort: str


class InsightsFieldOut(BaseModel):
    key: str
    number: int | None = None
    label: str
    group: str
    default: bool
    excel_only: bool


class InsightGroupOut(BaseModel):
    id: uuid.UUID
    kind: str
    code: str
    label: str
    description: str | None = None
    sort_order: int
    is_reserved: bool
    is_active: bool
    members: int = 0
    cases: int = 0
    pending: int = 0


class InsightGroupIn(BaseModel):
    kind: str = Field(min_length=1, max_length=10)
    code: str = Field(min_length=2, max_length=40)
    label: str = Field(min_length=1, max_length=120)
    sort_order: int | None = None
    description: str | None = Field(None, max_length=1000)


class InsightGroupPatchIn(BaseModel):
    label: str | None = Field(None, min_length=1, max_length=120)
    sort_order: int | None = None
    is_active: bool | None = None
    description: str | None = Field(None, max_length=1000)


class InsightCategoryOut(BaseModel):
    code: int
    label: str
    group: str | None = None
    cases: int = 0
    pending: int = 0


class InsightCategoryChangeIn(BaseModel):
    code: int = Field(ge=1, le=99999)
    group: str | None = Field(None, max_length=40)


class InsightCategoriesIn(BaseModel):
    changes: list[InsightCategoryChangeIn] = Field(max_length=1000)


class InsightCaseTypeOut(BaseModel):
    id: uuid.UUID
    code: int
    name: str
    full_name: str | None = None
    group: str
    cases: int = 0
    pending: int = 0


class InsightCaseTypeChangeIn(BaseModel):
    case_type_id: uuid.UUID
    group: str | None = Field(None, max_length=40)


class InsightCaseTypesIn(BaseModel):
    changes: list[InsightCaseTypeChangeIn] = Field(max_length=1000)


class TitleNameOut(BaseModel):
    id: uuid.UUID
    phrase: str
    office_code: str
    office_name: str
    department_code: str | None = None
    is_active: bool
    cases: int = 0
    insights_refresh_dispatched: bool | None = None


class TitleNameListOut(BaseModel):
    items: list[TitleNameOut]
    total: int


class TitleNameIn(BaseModel):
    office_code: str = Field(min_length=1, max_length=40)
    phrase: str = Field(min_length=1, max_length=300)


class TitleNamePatchIn(BaseModel):
    office_code: str = Field(min_length=1, max_length=40)


class UnmappedTitleNameOut(BaseModel):
    phrase: str
    cases: int
    example_case_no: str | None = None


class UnmappedTitleNamePageOut(BaseModel):
    items: list[UnmappedTitleNameOut]
    total: int


class InsightsRunOut(BaseModel):
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    counters: dict[str, Any]


class InsightsStatusOut(BaseModel):
    """Decision 29, the data-health block `insights` (counts only)."""

    live_cases: int
    facts_built: int
    waiting: int
    oldest_waiting_since: datetime | None = None
    reader_version: str
    state_bases: dict[str, int]
    categories_not_grouped: int
    unmapped_phrases: int
    unmapped_phrase_cases: int
    # design cause-title-signal-review-advisories, decision 12: cases waiting for the drain (back to 0 after a run)
    named_rescore_waiting: int
    last_refresh: InsightsRunOut | None = None
    last_rebuild: InsightsRunOut | None = None


# ------------------------------------------------------------------------------------------------ general requests
# design general-requests ("API"): the requester's own requests, the handlers' queue and the request page


class GeneralRequestKindOut(BaseModel):
    code: str
    label: str
    description: str | None = None
    fields: dict[str, Any] | None = None  # the JSON schema of the kind's extra fields, or null
    links_case: bool = False


class GeneralRequestKindsOut(BaseModel):
    items: list[GeneralRequestKindOut]


class GeneralRequestDepartmentOut(BaseModel):
    code: str
    name: str


class GeneralRequestRoutingOut(BaseModel):
    level: str  # department | state
    department: GeneralRequestDepartmentOut | None = None
    # null (to the department), raised_by_admin, no_department, no_office or no_handler
    reason: str | None = None


class GeneralRequestPersonOut(BaseModel):
    name: str | None = None
    designation: str | None = None
    office_code: str | None = None


class GeneralRequestLastStepOut(BaseModel):
    kind: str
    kind_label: str
    at: datetime
    actor_name: str | None = None


class GeneralRequestItemOut(BaseModel):
    ref_no: str
    kind: str
    kind_label: str
    subject: str
    status: str
    level: str
    status_label: str
    department: GeneralRequestDepartmentOut | None = None
    requester: GeneralRequestPersonOut
    created_at: datetime
    waiting_since: datetime
    waiting_days: int | None = None
    last_step: GeneralRequestLastStepOut | None = None
    send_back_count: int
    outcome: str | None = None
    attachments: int


class GeneralRequestListOut(BaseModel):
    items: list[GeneralRequestItemOut]
    total: int
    page: int


class GeneralRequestAttachmentOut(BaseModel):
    ref_no: str | None
    filename: str | None = None
    mime: str
    size_bytes: int
    step_seq: int | None = None
    uploaded_by: str | None = None
    at: datetime


class GeneralRequestStepActorOut(BaseModel):
    system: bool = False
    name: str | None = None
    designation: str | None = None
    office_code: str | None = None


class GeneralRequestStepOut(BaseModel):
    seq: int
    kind: str
    kind_label: str
    from_level: str | None = None
    to_level: str | None = None
    status_after: str
    outcome: str | None = None
    remark: str | None = None
    note: str | None = (
        None  # a fixed line under a `raised` step that went straight to the Super Administrator
    )
    actor: GeneralRequestStepActorOut
    at: datetime
    attachments: list[GeneralRequestAttachmentOut] = []


class GeneralRequestCaseOut(BaseModel):
    hidden: bool  # true: "A Linked Case You Cannot Open", no number
    ref_no: str | None = None
    case_no_text: str | None = None
    title: str | None = None


class GeneralRequestDetailOut(BaseModel):
    ref_no: str
    kind: str
    kind_label: str
    subject: str
    status: str
    level: str
    status_label: str
    department: GeneralRequestDepartmentOut | None = None
    requester: GeneralRequestPersonOut
    created_at: datetime
    waiting_since: datetime
    waiting_days: int | None = None
    last_step: GeneralRequestLastStepOut | None = None
    send_back_count: int
    reopen_count: int = 0
    outcome: str | None = None
    description: str
    details: dict[str, Any] | None = None
    case: GeneralRequestCaseOut | None = None
    steps: list[GeneralRequestStepOut]
    attachments: list[GeneralRequestAttachmentOut]
    reopen_until: datetime | None = None
    expected_seq: int  # send this as `expected_seq` with the next action
    actions: list[str]  # remark, forward, send_back, take, resolve, reopen, close, withdraw
    head_view: bool = False  # read-only sight of an alerted Head of Department


class GeneralRequestMineCountsOut(BaseModel):
    open: int
    resolved_waiting: int


class GeneralRequestCountItemOut(BaseModel):
    code: str
    label: str | None = None
    name: str | None = None
    count: int


class GeneralRequestCountsOut(BaseModel):
    waiting: int
    waiting_over_3_days: int
    waiting_over_7_days: int
    by_kind: list[GeneralRequestCountItemOut]
    by_department: list[GeneralRequestCountItemOut] = []
    departments_without_handler: list[GeneralRequestCountItemOut] = []


class GeneralRequestStepIn(BaseModel):
    """The JSON body of Take, Close and Withdraw."""

    expected_seq: int
    remark: str | None = Field(None, max_length=2000)


# ------------------------------------------------------------------------------------------------ courts and forums
# design `manual-case-entry`, round 2 (row 294 `courts-and-forums`)


class CourtBriefOut(BaseModel):
    """One court or forum as the pickers show it."""

    id: uuid.UUID
    name: str
    short_name: str | None = None
    level: str = Field(description="hc, dc, sc, tribunal or other")
    family: str | None = Field(None, description="hc or dc for a court read from NAPIX; null for a forum")
    est_code: str | None = Field(None, description="the NAPIX establishment code; null for a forum")
    ref_code: str = Field(description="the court part of its cases' ASLMS numbers")
    district: str | None = None
    complex: str | None = Field(None, description="the District Court complex")
    place: str | None = None


class CourtsOut(BaseModel):
    items: list[CourtBriefOut]


class CourtCaseTypeOut(BaseModel):
    id: uuid.UUID
    court_id: uuid.UUID
    case_type_code: int | None = Field(
        None, description="the court master's code; null for a forum's own type"
    )
    type_name: str
    short_name: str | None = None
    full_name: str | None = None
    source: str = Field(description="napix (the court master) or admin (kept by the Super Administrator)")
    is_active: bool


class CourtCaseTypesOut(BaseModel):
    items: list[CourtCaseTypeOut]
    loaded: bool = Field(description="false for a NAPIX court whose case-type master has not been read yet")


class CourtAdminOut(CourtBriefOut):
    is_active: bool
    deactivated_at: datetime | None = None
    editable: bool = Field(description="true for a forum (kept here); false for a court read from NAPIX")
    cases: int = 0
    case_types: int = Field(0, description="active case types")
    dc_dist_code: int | None = None


class CourtsPageOut(BaseModel):
    items: list[CourtAdminOut]
    total: int
    limit: int
    offset: int


class ForumIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    level: str = Field(min_length=1, max_length=10, description="hc, sc, tribunal or other")
    ref_code: str = Field(min_length=2, max_length=10)
    short_name: str | None = Field(None, max_length=60)
    place: str | None = Field(None, max_length=200)


class ForumPatchIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    short_name: str | None = Field(None, max_length=60)
    place: str | None = Field(None, max_length=200)
    ref_code: str | None = Field(None, min_length=2, max_length=10)


class CourtReasonIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class CaseTypeReasonIn(BaseModel):
    reason: str | None = Field(None, max_length=500)


class ForumCaseTypeIn(BaseModel):
    short_name: str = Field(min_length=1, max_length=60)
    full_name: str | None = Field(None, max_length=300)


class ForumCaseTypePatchIn(BaseModel):
    short_name: str | None = Field(None, min_length=1, max_length=60)
    full_name: str | None = Field(None, max_length=300)


class LoadCaseTypesOut(BaseModel):
    queued: bool = Field(
        description="true when the masters row was queued or revived; the runner makes the call"
    )
    ref: str


# ------------------------------------------------------------------------------------------------ cases entered by hand
# design manual-case-entry, round 3 (decisions 28 to 46): lookup, save and claim, Edit Entry, Update After Hearing,
# Ask the Holding Department and the case chain


class CaseEntrySubjectGroupOut(BaseModel):
    """One Insights subject group an entry may name (design manual-case-entry, decision 55): its id and label only."""

    id: uuid.UUID
    label: str


class CaseEntrySubjectGroupsOut(BaseModel):
    items: list[CaseEntrySubjectGroupOut]


class CaseEntryLookupIn(BaseModel):
    office_code: str | None = Field(
        None, description="the department the officer acts for; optional with one"
    )
    court_id: uuid.UUID
    cnr: str | None = Field(None, description="for a High Court seat or an Assam district court only")
    case_type_id: uuid.UUID | None = None
    number: int | None = None
    year: int | None = None
    number_kind: Literal["registration", "filing"] = "registration"


class CaseEntryFoundOut(BaseModel):
    """The found court record (court information), shown only while it is unclaimed."""

    case_id: uuid.UUID
    ref_no: str
    cnr: str | None
    court: str | None
    case_type: str | None
    case_no_text: str | None
    reg_no: int | None
    reg_year: int | None
    filing_no: int | None
    filing_year: int | None
    petitioner_summary: str | None
    respondent_summary: str | None
    status: str
    filing_date: date | None
    registration_date: date | None
    disposal_date: date | None
    next_hearing_on: date | None
    has_details: bool = Field(description="the court's full record of the case is held")


class CaseEntryCandidateOut(BaseModel):
    case_id: uuid.UUID
    ref_no: str
    cnr: str | None
    case_no_text: str | None
    petitioner_summary: str | None
    respondent_summary: str | None


class CaseEntryHolderOut(BaseModel):
    department: OfficeRefOut | None
    ref_no: str
    office: OfficeRefOut | None = Field(description="the office holding the file")
    case_id: uuid.UUID | None = Field(description="only when the asker's own department holds the case")


class CaseEntryLookupOut(BaseModel):
    lookup_id: uuid.UUID
    outcome: Literal["found", "not_found", "unavailable", "not_covered", "held_elsewhere", "already_held"]
    reason: str | None = Field(
        description="why the court could not be checked: napix_off, napix_budget, napix_busy, search_limit, "
        "timeout or gateway"
    )
    calls: int
    expires_at: datetime
    found: CaseEntryFoundOut | None
    candidates: list[CaseEntryCandidateOut]
    band: Literal["high", "medium"] | None = Field(description="the acting department's recommendation band")
    holder: CaseEntryHolderOut | None


class CaseEntryPartyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=300)


class CaseEntryPartiesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    petitioners: list[CaseEntryPartyIn] = Field(default_factory=list, max_length=50)
    respondents: list[CaseEntryPartyIn] = Field(default_factory=list, max_length=50)


class CaseEntryAdvocateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=300)
    counsel_code: str | None = Field(None, max_length=60)
    bar_reg_no: str | None = Field(None, max_length=40)


class CaseEntryAdvocatesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ours: list[CaseEntryAdvocateIn] = Field(default_factory=list, max_length=20)
    other: list[CaseEntryAdvocateIn] = Field(default_factory=list, max_length=20)


class CaseEntryValuesIn(BaseModel):
    """The typed record. The minimum is a CNR, or a case type, number and year; the identity must equal the
    lookup's."""

    model_config = ConfigDict(extra="forbid")
    court_id: uuid.UUID
    case_type_id: uuid.UUID | None = None
    number_kind: Literal["registration", "filing"] = "registration"
    number: int | None = None
    year: int | None = None
    number_as_printed: str | None = Field(None, max_length=80)
    cnr: str | None = None
    parties: CaseEntryPartiesIn = Field(default_factory=CaseEntryPartiesIn)
    our_side: Literal["petitioner", "respondent", "proforma"] | None = None
    filing_date: date | None = None
    status: Literal["pending", "disposed"] = "pending"
    next_hearing_date: date | None = None
    next_purpose: str | None = Field(None, max_length=200)
    decision_date: date | None = None
    disposal_nature: str | None = Field(None, max_length=200)
    subject: str | None = Field(None, max_length=500)
    insight_group_id: uuid.UUID | None = Field(None, description="an active Insights subject group")
    advocates: CaseEntryAdvocatesIn = Field(default_factory=CaseEntryAdvocatesIn)


class CaseEntryCreateIn(BaseModel):
    lookup_id: uuid.UUID
    office_code: str | None = None
    confirm: bool = Field(False, description="true to claim the court record the lookup found")
    candidate_cnr: str | None = Field(
        None, description="the court record chosen when the lookup found several"
    )
    values: CaseEntryValuesIn
    unit_code: str | None = Field(None, description="Assign Now: the responsible unit (needs cases.allot)")
    officer_user_id: uuid.UUID | None = Field(
        None, description="Assign Now: the dealing officer (needs cases.allot)"
    )


class CaseEntryCreatedOut(BaseModel):
    case_id: uuid.UUID
    ref_no: str
    state: Literal["manual", "court"]


class CaseEntryAskHolderIn(BaseModel):
    lookup_id: uuid.UUID = Field(
        description="the asker's own unexpired lookup whose outcome is `held_elsewhere`; never a case id"
    )
    remark: str = Field(min_length=1, max_length=500)
    office_code: str | None = None


class CaseEntryPatchIn(BaseModel):
    values: dict[str, Any] = Field(
        description="only the fields that change, in the shape of the entry's values"
    )
    reason: str = Field(min_length=1, max_length=500)
    office_code: str | None = None


class CaseEntryByOut(BaseModel):
    name: str | None
    designation: str | None
    office_code: str | None
    office_name: str | None


class CaseEntryEnteredByOut(CaseEntryByOut):
    at: datetime


class CaseEntryVersionOut(BaseModel):
    version: int
    kind: Literal["entered", "corrected", "hearing_update", "court_linked"]
    changed: list[str]
    reason: str | None
    by: CaseEntryByOut
    at: datetime
    values: dict[str, Any]


class CaseEntryCourtOut(BaseModel):
    id: uuid.UUID
    name: str
    family: Literal["hc", "dc"] | None


class CaseEntryRecheckOut(BaseModel):
    next_at: datetime | None
    count: int
    last_at: datetime | None
    last_outcome: str | None


class CaseEntryMatchOut(BaseModel):
    """A court record found later for a case entered by hand (design `manual-case-entry`, decisions 39 and 40)."""

    id: uuid.UUID
    cnr: str
    found_by: Literal["recheck", "pipeline"]
    status: Literal["open", "confirmed", "rejected", "superseded"]
    result: str | None = Field(description="linked, merged_court_row or held_elsewhere once confirmed")
    summary: dict[str, Any] = Field(
        description="the court's type, number, year, parties and status as returned"
    )
    court_case_ref_no: str | None = Field(description="the ASLMS number of the court row held for it, if any")
    created_at: datetime
    decided_at: datetime | None
    decision_remark: str | None
    decided_by: str | None


class CaseEntryMatchRejectIn(BaseModel):
    remark: str = Field(min_length=1, max_length=500)
    office_code: str | None = None


class CaseEntryMatchConfirmIn(BaseModel):
    office_code: str | None = None


class CaseEntryOut(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    state: Literal["manual", "court"]
    origin: Literal["form", "search", "import"]
    lookup_outcome: Literal["found", "not_found", "unavailable", "not_covered"]
    court: CaseEntryCourtOut | None
    department: OfficeRefOut | None
    entered_by: CaseEntryEnteredByOut
    linked_at: datetime | None
    typed_cnr: str | None
    current_version: int
    current: dict[str, Any]
    versions: list[CaseEntryVersionOut]
    matches: list[CaseEntryMatchOut] = Field(
        description="court records found later (link candidates), for the holder only"
    )
    recheck: CaseEntryRecheckOut


CaseImportRowStateLiteral = Literal[
    "error",
    "ready",
    "looking_up",
    "found",
    "not_found",
    "unavailable",
    "not_covered",
    "held_elsewhere",
    "already_held",
    "repeat_in_sheet",
    "applied",
    "skipped",
]
CaseImportStatusLiteral = Literal["checked", "looking_up", "ready", "applied", "abandoned"]


class CaseImportOut(BaseModel):
    """One sheet of cases (design manual-case-entry, decision 49). The workbook itself is never stored."""

    id: uuid.UUID
    department: OfficeRefOut | None
    file_name: str
    file_bytes: int
    file_sha256: str
    row_count: int
    status: CaseImportStatusLiteral
    fingerprint: str | None = Field(description="the plan's 12-character fingerprint, sent back to apply it")
    counts: dict[str, int] = Field(description="the rows by state")
    applied: dict[str, int] | None = Field(description="what the apply did, once applied")
    checked_by: str | None
    created_at: datetime
    lookups_started_at: datetime | None
    applied_at: datetime | None
    abandoned_at: datetime | None


class CaseImportListOut(BaseModel):
    items: list[CaseImportOut]
    total: int


class CaseImportProblemOut(BaseModel):
    column: str = Field(description="the sheet column, empty for the row as a whole")
    code: str
    message: str


class CaseImportTypedOut(BaseModel):
    court: str | None
    case_type: str | None
    number: int | None
    year: int | None
    number_kind: Literal["registration", "filing"]
    cnr: str | None
    petitioners: list[str]
    respondents: list[str]
    our_side: str | None
    next_hearing_date: date | None
    status: Literal["pending", "disposed"]


class CaseImportHolderOut(BaseModel):
    department: OfficeRefOut | None
    ref_no: str
    case_id: uuid.UUID | None = Field(description="only when the importing department holds the case")


class CaseImportCaseOut(BaseModel):
    case_id: uuid.UUID
    ref_no: str


class CaseImportRowOut(BaseModel):
    row_no: int = Field(description="the row of the sheet")
    state: CaseImportRowStateLiteral
    typed: CaseImportTypedOut
    problems: list[CaseImportProblemOut]
    exact: bool = Field(description="one unclaimed court record found: ticked by Tick All Exact Matches")
    confirm: bool = Field(description="the court record was confirmed and claimed at apply")
    court_record: CaseEntryFoundOut | None = Field(description="the found court record, only while unclaimed")
    candidates: list[CaseEntryCandidateOut] = Field(
        description="several court records found: entered one by one"
    )
    holder: CaseImportHolderOut | None = Field(description="who holds the case, for a held row")
    case: CaseImportCaseOut | None = Field(description="the case the row became, once applied")


class CaseImportDetailOut(CaseImportOut):
    waiting: int = Field(description="rows whose court lookup is still queued")
    exact_matches: int
    total: int = Field(description="the rows matching the state filter")
    rows: list[CaseImportRowOut]


class CaseImportLookupsOut(BaseModel):
    queued: int
    by_family: dict[str, int] = Field(description="queued lookups by court family: hc and dc")
    unavailable: int = Field(description="rows answered unavailable at once (court collection switched off)")
    hours: int = Field(description="the hours the queued lookups take at the hourly limits")


class CaseImportApplyIn(BaseModel):
    expect: str = Field(min_length=12, max_length=12, description="the fingerprint of the plan reviewed")
    confirm: Literal["all_exact"] | list[int] = Field(
        description='"all_exact", or the sheet row numbers whose court record is confirmed and claimed'
    )


class CaseImportAppliedOut(BaseModel):
    import_id: uuid.UUID
    status: CaseImportStatusLiteral
    counts: dict[str, int]


class HearingUpdateIn(BaseModel):
    hearing_date: date | None = Field(
        None, description="defaults to the next hearing date when it has passed"
    )
    what_happened: str = Field(min_length=1, max_length=2000)
    outcome: Literal["adjourned", "heard", "reserved", "disposed", "other"]
    next_date: date | None = None
    next_purpose: str | None = Field(None, max_length=200)
    no_date_reason: str | None = Field(None, max_length=300)
    decision_date: date | None = None
    disposal_nature: str | None = Field(None, max_length=200)
    office_code: str | None = None


class ChainLinkIn(BaseModel):
    other_case: uuid.UUID
    relation: Literal["appeal", "revision", "review", "writ", "transfer", "execution", "other"]
    position: Literal["earlier", "later"] = Field(description="where the other case stands in the chain")
    note: str | None = Field(None, max_length=300)
    lower_court_row_id: uuid.UUID | None = Field(
        None, description="the court's lower-court row the link accepts"
    )
    office_code: str | None = None


class ChainEndIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)
    office_code: str | None = None


class ChainCourtOut(BaseModel):
    id: uuid.UUID
    name: str
    level: str | None


class ChainCaseOut(BaseModel):
    case_id: uuid.UUID | None = Field(description="null when the viewer may not open the case")
    visible: bool
    ref_no: str
    case_no_text: str | None
    court: ChainCourtOut | None
    petitioner_summary: str | None
    respondent_summary: str | None


class ChainLinkInfoOut(BaseModel):
    id: uuid.UUID
    relation: str
    note: str | None
    source: Literal["officer", "suggestion"]
    linked_by: str | None
    linked_at: datetime


class ChainItemOut(ChainCaseOut):
    link: ChainLinkInfoOut | None


class CaseChainOut(BaseModel):
    case: ChainCaseOut
    earlier: list[ChainItemOut]
    later: list[ChainItemOut]


class ChainLinkOut(BaseModel):
    id: uuid.UUID
    lower_case_id: uuid.UUID
    higher_case_id: uuid.UUID
    relation: str
    note: str | None
    source: Literal["officer", "suggestion"]
    ended_at: datetime | None
    end_reason: str | None


class ChainEnterOut(BaseModel):
    court_id: uuid.UUID
    court_name: str
    number_as_printed: str | None


class ChainSuggestionOut(BaseModel):
    lower_court_row_id: uuid.UUID
    level: str
    court_name: str | None
    case_no_text: str | None
    decision_date: date | None
    action: Literal["link", "enter", "none"]
    case: ChainCaseOut | None
    enter: ChainEnterOut | None


class ChainSuggestionsOut(BaseModel):
    items: list[ChainSuggestionOut]


# ------------------------------------------------------------------------------------------------ precedent notes
# (design precedent-notes, "API")


class PrecedentFiltersIn(BaseModel):
    """Row 251's court-public filters for a precedent note. `forms` default judgments and final orders (interim only
    when asked); substantive orders only, always (not a filter the officer can switch off). 400 `bad_filter` for an
    unknown outcome or act key or `from` after `to`."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    forms: list[Literal["judgment", "final", "interim"]] | None = None
    outcomes: list[str] | None = Field(None, max_length=10)
    against_state: bool | None = None
    cites: str | None = Field(None, max_length=200)
    act: str | None = Field(None, max_length=200)
    date_from: date | None = Field(None, alias="from")
    date_to: date | None = Field(None, alias="to")

    def as_dict(self) -> dict[str, Any]:
        return {
            "forms": self.forms,
            "outcomes": self.outcomes,
            "against_state": self.against_state,
            "cites": self.cites,
            "act": self.act,
            "from": self.date_from,
            "to": self.date_to,
        }


class PrecedentNoteIn(BaseModel):
    """`POST /assistant/precedent-notes`: the officer's issue (3 to 300 characters, whitespace collapsed), the filters
    and the cap (1 to `PRECEDENT_NOTE_CASES`; default the setting)."""

    model_config = ConfigDict(extra="forbid")

    issue: str = Field(..., max_length=2000)
    filters: PrecedentFiltersIn | None = None
    cases: int | None = Field(None, ge=1, le=50)


class PrecedentNoteOut(BaseModel):
    id: uuid.UUID
    issue: str
    filters: dict[str, Any]
    cases: int
    last_version: int
    created_at: datetime
    last_activity_at: datetime


class PrecedentQueuedOut(BaseModel):
    version: int
    state: Literal["queued"]
    position: int | None = None


class PrecedentRequestOut(BaseModel):
    """202: the note and its version, `queued`, with the queue position."""

    note: PrecedentNoteOut
    version: PrecedentQueuedOut


class PrecedentNoteItemOut(BaseModel):
    id: uuid.UUID
    issue: str
    filters: dict[str, Any]
    cases: int
    last_version: int
    state: str | None = Field(None, description="the latest version's state")
    cut_short: bool = False
    entries_written: int = 0
    written_at: datetime | None = None
    last_activity_at: datetime


class PrecedentNoteListOut(BaseModel):
    items: list[PrecedentNoteItemOut]
    next_cursor: str | None = None


class PrecedentProgressOut(BaseModel):
    done: int
    planned: int | None = None


class PrecedentVersionOut(BaseModel):
    """One version: its state (`queued`, `searching`, `writing`, `written`, `no_match`, `failed`), the queue position
    while it waits, the progress, how it ended, the model and prompt, and counts only (`retrieval`, `checks`)."""

    id: uuid.UUID = Field(description="the version's id: the court-record view's `precedent_version`")
    version: int
    state: str
    position: int | None = None
    progress: PrecedentProgressOut
    cut_short: bool
    stop_reason: str | None = None
    error_family: str | None = None
    model: str | None = None
    prompt_version: int | None = None
    checks_version: int | None = None
    retrieval: dict[str, Any] | None = None
    checks: dict[str, Any] | None = None
    queued_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class PrecedentVersionBriefOut(BaseModel):
    version: int
    state: str
    finished_at: datetime | None = None


class PrecedentEntryCaseOut(BaseModel):
    id: uuid.UUID
    ref_no: str | None = Field(None, description="only when the reader may open the case")
    case_no: str | None = None
    case_type: str | None = None


class PrecedentEntryOrderOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: uuid.UUID
    order_date: date | None = Field(None, alias="date")
    form: str
    judge: str | None = None
    outcome: str | None = None
    outcome_label: str
    against_state: bool


class PrecedentSameOrderOut(BaseModel):
    count: int
    case_nos: list[str]


class PrecedentRuleDirectionOut(BaseModel):
    text: str | None = None
    page: int | None = None


class PrecedentRuleFactsOut(BaseModel):
    outcome_text: str | None = None
    outcome_page: int | None = None
    directions: list[PrecedentRuleDirectionOut]


class PrecedentEntryOut(BaseModel):
    """One entry: its heading written by ASLMS from held data, the checked fields with note-wide `[k]` markers (the
    officer's own AI note), the fields left out by the checks and the order's facts read by rule."""

    seq: int
    state: Literal["written", "withheld"]
    heading: str
    case: PrecedentEntryCaseOut
    order: PrecedentEntryOrderOut
    same_order: PrecedentSameOrderOut
    holding: str | None = None
    reasoning: str | None = None
    directions: str | None = None
    fields_withheld: list[str]
    withheld_line: str | None = None
    left_out_line: str | None = None
    directions_line: str | None = None
    text_changed: bool
    rule_facts: PrecedentRuleFactsOut


class PrecedentOutcomeGroupOut(BaseModel):
    outcome: str | None = None
    label: str
    entries: list[PrecedentEntryOut]


class PrecedentYearGroupOut(BaseModel):
    year: int | None = None
    outcomes: list[PrecedentOutcomeGroupOut]


class PrecedentLeftOutOut(BaseModel):
    seq: int
    state: Literal["not_relevant", "failed", "stale"]
    case_no: str | None = None
    order_id: uuid.UUID
    order_date: date | None = None
    form: str
    reason: str


class PrecedentQuoteOut(BaseModel):
    src: list[int] | None = None
    page: int | None = None
    exact: bool


class PrecedentCitationOut(BaseModel):
    k: int
    seq: int
    n: int
    order_id: uuid.UUID
    document_id: uuid.UUID
    case_no: str | None = None
    order_date: date | None = None
    form: str
    page: int | None = None
    page_to: int | None = None
    src: list[int] | None = None
    quotes: list[PrecedentQuoteOut]
    text_changed: bool


class PrecedentNoteViewOut(BaseModel):
    """`GET /assistant/precedent-notes/{id}`: the note, the version shown, and the note put together by ASLMS (the AI
    label, heading lines, groups by year then outcome, the orders read and left out, the citations, the text-changed
    flag, the versions and the copy texts)."""

    note: PrecedentNoteOut
    version: PrecedentVersionOut
    label: str
    heading_lines: list[str]
    groups: list[PrecedentYearGroupOut]
    left_out: list[PrecedentLeftOutOut]
    citations: list[PrecedentCitationOut]
    text_changed: bool
    versions: list[PrecedentVersionBriefOut]
    copy_text: str
    copy_text_brief: str
