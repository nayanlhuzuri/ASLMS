/** Names for the API types generated from `openapi.json` (`npm run gen:api`). */
import type { components } from "./schema";

type S = components["schemas"];

export type Permission = S["Permission"];
export type Role = S["Role"];
export type Me = S["MeOut"];
export type UserOut = S["UserOut"];
/** A person in the User Picker (design office-head-picker, decision 2): a row of `GET /admin/users`. */
export type UserChoice = Pick<UserOut, "id" | "email" | "full_name" | "is_active" | "office" | "memberships">;
export type MembershipOut = S["MembershipOut"];
export type ProfileOut = S["ProfileOut"];
export type NotificationPreferences = S["NotificationPreferencesOut"];
export type DeviceOut = S["DeviceOut"];
export type DashboardIndex = S["DashboardIndexOut"];
export type DashboardDepartment = S["DashboardDepartmentOut"];
export type DashboardMe = S["DashboardMeOut"];
export type DashboardState = S["DashboardStateOut"];
export type DashboardHearings = S["DashboardHearingsOut"];
export type DashboardFile = S["DashboardFileOut"];
export type DashboardAlert = S["DashboardAlertOut"];
export type DashboardHeadline = S["DashboardHeadlineOut"];
export type DashboardUpcoming = S["DashboardUpcomingOut"];
export type DashboardMeAttention = S["DashboardMeAttentionOut"];
export type AlertCase = S["AlertCaseOut"];
export type AlertCounts = S["AlertCountsOut"];
export type ReferenceLabels = S["ReferenceLabelsOut"];
export type UserTypeLabel = S["UserTypeLabelOut"];
export type UserLookup = S["UserLookupOut"];
export type ExitPreview = S["ExitPreviewOut"];
export type ExitItem = S["ExitItemOut"];
export type ExitAssignment = S["ExitAssignmentIn"];
export type MembershipFunctions = S["MembershipFunctionsOut"];
export type MembershipDocument = S["MembershipDocumentOut"];
export type PermissionInfo = S["PermissionOut"];
export type OfficeNode = S["OfficeNodeOut"];
export type OfficeDetail = S["OfficeDetailOut"];
export type OfficeKind = S["OfficeKind"];
export type Designation = S["DesignationOut"];
export type TicketList = S["TicketListOut"];
export type TicketItem = S["TicketItemOut"];
export type TicketCounts = S["TicketCountsOut"];
export type TicketDetail = S["TicketDetailOut"];
export type TicketDocument = S["TicketDocumentOut"];
// general requests (design general-requests, decisions 25 and 27)
export type GeneralRequestKind = S["GeneralRequestKindOut"];
export type GeneralRequestKinds = S["GeneralRequestKindsOut"];
export type GeneralRequestRouting = S["GeneralRequestRoutingOut"];
export type GeneralRequestItem = S["GeneralRequestItemOut"];
export type GeneralRequestList = S["GeneralRequestListOut"];
export type GeneralRequestDetail = S["GeneralRequestDetailOut"];
export type GeneralRequestStep = S["GeneralRequestStepOut"];
export type GeneralRequestAttachment = S["GeneralRequestAttachmentOut"];
export type GeneralRequestMineCounts = S["GeneralRequestMineCountsOut"];
export type GeneralRequestCounts = S["GeneralRequestCountsOut"];
export type LoginStep = Omit<S["LoginStepOut"], "challenge_id">;
export type ResetStep = Omit<S["ResetStepOut"], "challenge_id">;
export type NextStep = NonNullable<S["TokenOut"]["next_step"]>;
export type DataLoad = S["DataLoadOut"];
export type DataLoadSettings = S["DataLoadSettingsOut"];
export type LoadEstimate = S["EstimateOut"];
export type LoadAllowance = S["AllowanceOut"];
export type WorkLeft = S["WorkLeftOut"];
export type Coverage = S["CoverageOut"];
export type MonthCoverage = S["MonthCoverageOut"];
export type LoadPreview = S["LoadPreviewOut"];
export type LoadStart = S["LoadStartOut"];
export type LoadOrderOut = S["LoadOrderOut"];
export type CourtSearchOut = S["CourtSearchOut"];
export type CaseSearchItem = S["CaseSearchItemOut"];
/** A case of the 409 `already_held` answer of `POST /admin/data-load/fetch` (`HeldCaseOut` on the server). */
export type HeldCase = S["CaseSearchItemOut"] & { dossier_fetched_at: string | null; dossier_stale: boolean };
export type FetchDetails = S["FetchDetailsOut"];
export type Duplicates = S["DuplicatesOut"];
export type DuplicateItem = S["DuplicateItemOut"];
export type DedupeScan = S["DedupeScanOut"];
export type DataHealth = S["DataHealthOut"];
export type NapixHealth = S["NapixHealthOut"];
export type QueueList = S["QueueListOut"];
export type QueueRow = S["QueueRowOut"];
export type QueueState = S["QueueStateOut"];
export type CallList = S["CallListOut"];
export type CallRow = S["CallRowOut"];
export type HealthCheck = S["HealthCheckOut"];
export type SystemHealth = S["SystemHealthOut"];
/** The District Court quota window (design napix-window-per-family). */
export type NapixDcWindow = S["NapixDcWindowOut"];
export type ApiCard = S["ApiCardOut"];
export type ApiDetail = S["ApiDetailOut"];
export type ApiTest = S["ApiTestOut"];
export type ApiCall = S["CallOut"];
export type HealthStatus = S["ApiCardOut"]["status"];
export type ServicesHealth = S["ServicesOut"];
// the System health request console (design system-health-inspector)
export type ApiConsole = S["ConsoleOut"];
export type ConsoleRequest = S["ConsoleRequestOut"];
export type ConsoleField = S["ConsoleFieldOut"];
export type LastSend = S["LastSendOut"];
export type LatestAnswer = S["LatestAnswerOut"];
export type StoredResponse = S["StoredResponseOut"];
export type NapixReference = S["ReferenceOut"];
export type NapixToken = S["NapixTokenOut"];
export type NapixTokenCheck = S["NapixTokenCheckOut"];
export type NapixDoc = S["NapixDocOut"];
export type AnswerStructure = S["StructureOut"];
export type InventoryDiff = S["InventoryDiffOut"];
export type ServiceCheck = S["ServiceCheckOut"];
export type RetryFailed = S["RetryFailedOut"];
// portal-cases: inbox, search, case page
export type CaseSummary = S["CaseSummaryOut"];
export type CaseLastListing = S["CaseLastListingOut"];
export type CaseSearchList = S["CaseSearchListOut"];
export type CaseDetail = S["CaseDetailOut"];
export type CaseCounts = S["CaseCountsOut"];
export type CustodyCard = S["CustodyCardOut"];
export type Parties = S["PartiesOut"];
export type Party = S["PartyOut"];
export type Advocate = S["AdvocateOut"];
export type HearingList = S["HearingListOut"];
export type Hearing = S["HearingOut"];
export type OrderList = S["OrderListOut"];
export type Order = S["OrderOut"];
/** Design order-sections: an order's reading by rules (the list's brief and "What the Order Says"). */
export type OrderReadingBrief = S["OrderReadingBrief"];
export type OrderSections = S["OrderSectionsOut"];
/** Design order-sections-review-advisories, decision 15: the reading state the server names for each order. */
export type OrderReadingState = NonNullable<Order["reading_state"]>;
export type ListingList = S["ListingListOut"];
export type Listing = S["ListingOut"];
export type LinkList = S["LinkListOut"];
export type CaseLink = S["LinkOut"];
export type LinkGraph = S["LinkGraphOut"];
export type GraphNode = S["GraphNodeOut"];
export type GraphEdge = S["GraphEdgeOut"];
export type TimelineList = S["TimelineListOut"];
export type TimelineItem = S["TimelineOut"];
export type DocumentList = S["DocumentListOut"];
export type DocumentItem = S["DocumentOut"];
export type DocumentSearch = S["DocumentSearchOut"];
export type DocumentSearchItem = S["DocumentSearchItemOut"];
export type NoteList = S["NoteListOut"];
export type Note = S["NoteOut"];
export type Recommendation = S["RecommendationOut"];
export type RecommendationList = S["RecommendationListOut"];
export type Ownership = S["OwnershipOut"];
export type OwnershipList = S["OwnershipListOut"];
export type Transfer = S["TransferOut"];
export type TransferList = S["TransferListOut"];
export type PoolCase = S["PoolCaseOut"];
export type PoolList = S["PoolListOut"];
export type InboxCounts = S["InboxCountsOut"];
export type InboxCountsList = S["InboxCountsListOut"];
// portal-ui-redesign, round 2: the caller's own cases (A1, A2) and the row facts
export type MyCase = S["MyCaseOut"];
export type MyCaseList = S["MyCaseListOut"];
export type MyCaseCounts = S["MyCaseCountsOut"];
export type StageBrief = S["StageBriefOut"];
export type CustodyBrief = S["CustodyBriefOut"];
export type CaseOwnershipView = S["CaseOwnershipViewOut"];
export type OwnershipActions = S["OwnershipActionsOut"];
export type RecipientList = S["RecipientListOut"];
export type Recipient = S["RecipientOut"];
export type DepartmentRef = S["DepartmentRefOut"];
export type CaseType = S["CaseTypeOut"];
export type Benches = S["BenchesOut"];
export type UnmatchedRow = S["UnmatchedRowOut"];
// portal-mapping: counsel codes, keywords, name patterns, watchlist, scoring settings
export type OfficeOut = S["OfficeOut"];
export type OfficeRef = S["OfficeRefOut"];
// portal-ui-polish-2, decision 29: the offices one Office Picker may offer
export type OfficeChoice = S["OfficeChoiceOut"];
export type OfficeChoices = S["OfficeChoicesOut"];
export type OfficePurpose = OfficeChoices["purpose"];
export type CounselCode = S["CounselCodeOut"];
export type CounselCodeList = S["CounselCodeListOut"];
export type UnmappedCode = S["UnmappedCodeOut"];
export type UnmappedCodePage = S["UnmappedCodePageOut"];
export type Keyword = S["KeywordOut"];
export type KeywordList = S["KeywordListOut"];
export type NamePattern = S["NamePatternOut"];
export type NamePatternList = S["NamePatternListOut"];
export type Watch = S["WatchOut"];
export type WatchList = S["WatchListOut"];
export type ScoringSettings = S["ScoringSettingsOut"];
export type ScoringSettingsSaved = S["ScoringSettingsSavedOut"];
export type ScoringSettingsHistory = S["ScoringSettingsHistoryOut"];
// department-discovery: the Court search tab and the Discovery data tab
export type DiscoveryTerm = S["DiscoveryTermOut"];
export type DiscoveryTermList = S["DiscoveryTermListOut"];
export type DiscoveryCase = S["DiscoveryCaseOut"];
export type DiscoveryCaseList = S["DiscoveryCaseListOut"];
export type DiscoverySearch = S["DiscoverySearchOut"];
export type DiscoverySweep = S["DiscoverySweepOut"];
export type DiscoverySummary = S["DiscoverySummaryOut"];
// portal-workflow: custody, stages, notes and drafts, uploads, case alerts
export type CaseWorkflowActions = S["CaseWorkflowActionsOut"];
export type WorkflowCodes = S["WorkflowCodesOut"];
// design portal-names-and-labels, decisions 1-5: every office's name, by code
export type OfficeNames = S["OfficeNamesOut"];
export type OfficeNameItem = S["OfficeNameOut"];
export type OfficeNameMap = Map<string, OfficeNameItem>;
export type WorkflowLimits = S["WorkflowLimitsOut"];
export type CodeLabel = S["CodeLabelOut"];
export type StageCode = S["StageCodeOut"];
export type CustodyHistory = S["CustodyHistoryOut"];
export type CustodyLeg = S["CustodyLegOut"];
export type CustodyMove = S["CustodyMoveOut"];
export type CaseClosure = S["CaseClosureOut"];
export type CaseCloseResult = S["CaseCloseOut"];
export type CaseReopenResult = S["CaseReopenOut"];
export type CustodySend = S["CustodySendIn"];
export type StageHistory = S["StageHistoryOut"];
export type StageItem = S["StageOut"];
export type Draft = S["DraftOut"];
export type DraftList = S["DraftListOut"];
export type DraftDocument = S["DraftDocumentOut"];
export type DraftUpdate = S["DraftUpdateIn"];
export type DocumentTypes = S["DocumentTypesOut"];
export type DocumentType = S["DocumentTypeOut"];
export type UploadLimitsOut = S["UploadLimitsOut"];
export type AlertItem = S["AlertItemOut"];
export type AlertList = S["AlertListOut"];
export type AlertDetail = S["AlertDetailOut"];
// portal-files-alerts: files lists, tracking summary, hearing calendar
export type HeldList = S["HeldListOut"];
export type HeldItem = S["HeldItemOut"];
export type SentList = S["SentListOut"];
export type SentItem = S["SentItemOut"];
export type CustodySummary = S["CustodySummaryOut"];
export type DepartmentCustodySummary = S["DepartmentCustodySummaryOut"];
export type CalendarList = S["CalendarOut"];
export type CalendarItem = S["CalendarItemOut"];
// portal-ui-redesign, A6: My calendar
export type MyCalendarList = S["MyCalendarOut"];
export type MyCalendarItem = S["MyCalendarItemOut"];
// portal-causelist: the Cause list screen
export type CauselistDates = S["CauselistDatesOut"];
export type CauselistDate = S["CauselistDateOut"];
export type CauselistDay = S["CauselistDayOut"];
export type CauselistBench = S["CauselistBenchOut"];
export type Causelist = S["CauselistOut"];
export type CauselistEntries = S["CauselistEntriesOut"];
export type CauselistEntry = S["CauselistEntryOut"];
export type CauselistCounts = S["CauselistCountsOut"];
export type EntryRecommendation = S["EntryRecommendationOut"];
// portal-reports: the Reports screen
export type ReportCatalogue = S["ReportCatalogueOut"];
export type ReportCatalogueItem = S["ReportCatalogueItemOut"];
export type ReportDepartment = S["ReportDepartmentOut"];
export type Report = S["ReportOut"];
export type ReportSection = S["ReportSectionOut"];
export type ReportColumn = S["ReportColumnOut"];
// portal-audit-health: the Audit log screen
export type AuditRow = S["AuditRowOut"];
export type AuditPage = S["AuditPageOut"];
export type AuditActions = S["AuditActionsOut"];

// next dates from orders (design portal-next-dates)
export type NextDate = S["NextDateOut"];
// design next-date-direct, decisions 4, 8, 11, 17 and 18
export type NextHearingOut = S["NextHearingOut"];
export type NextHearingDetail = S["NextHearingDetailOut"];
export type NextDateReportOut = S["NextDateReportOut"];
export type NextDateCorrectOut = S["NextDateCorrectOut"];
export type CaseNextDate = S["CaseNextDateOut"];
export type CaseNextDateList = S["CaseNextDateListOut"];
export type NextDateReviewItem = S["NextDateReviewItemOut"];
export type NextDateReviewList = S["NextDateReviewListOut"];
export type NextDateRejectOut = S["NextDateRejectOut"];

// the Case Assistant (design assistant)
export type AssistantStatus = S["AssistantStatusOut"];
export type AssistantAskIn = S["AssistantAskIn"];
export type AssistantAsk = S["AssistantAskOut"];
export type AssistantConversation = S["AssistantConversationOut"];
export type AssistantConversationList = S["AssistantConversationListOut"];
export type AssistantThread = S["AssistantThreadOut"];
export type AssistantMessage = S["AssistantMessageOut"];
export type AssistantCitation = S["AssistantCitationOut"];
export type AssistantCourtOrderView = S["AssistantCourtOrderViewOut"];
export type AssistantScope = AssistantAskIn["scope"];
export type AssistantInternal = S["AssistantInternalOut"];
// design assistant-ollama-work: My Work
export type AssistantWork = S["AssistantWorkOut"];
export type AssistantWorkQuestion = S["AssistantWorkQuestionOut"];
// design research-index-portal: the filters, their choices, the passage view and the Research Index section
export type AssistantFilters = S["AssistantFiltersOut"];
export type AssistantChecks = S["AssistantChecksOut"];
export type AssistantFiltersBody = S["AssistantFiltersIn"];
export type AssistantFilterChoices = S["AssistantFilterChoicesOut"];
export type AssistantPassage = S["AssistantPassageOut"];
export type ResearchIndexStatus = S["ResearchIndexStatusOut"];

// State Insights (design state-insights, round 2 `state-insights-portal`)
export type InsightsScopes = S["InsightsScopesOut"];
export type InsightsOverview = S["InsightsOut"];
export type InsightsBucket = S["InsightsBucketOut"];
export type InsightsChip = S["InsightsChipOut"];
export type InsightsDepartment = S["InsightsDepartmentOut"];
export type InsightsUnit = S["InsightsUnitOut"];
export type InsightsTrend = S["InsightsTrendOut"];
export type InsightsCompliance = S["InsightsComplianceOut"];
export type InsightsHolder = S["InsightsHolderOut"];
export type InsightsScorecard = S["InsightsScorecardOut"];
export type InsightsCases = S["InsightsCasesOut"];
export type InsightsCaseItem = S["InsightsCaseItemOut"];
export type InsightsField = S["InsightsFieldOut"];
export type InsightGroup = S["InsightGroupOut"];
export type InsightCategory = S["InsightCategoryOut"];
export type InsightCaseType = S["InsightCaseTypeOut"];
export type TitleName = S["TitleNameOut"];
export type TitleNameList = S["TitleNameListOut"];
export type UnmappedTitleName = S["UnmappedTitleNameOut"];
export type UnmappedTitleNamePage = S["UnmappedTitleNamePageOut"];
