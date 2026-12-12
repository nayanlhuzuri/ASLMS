"use client";

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";

import { serverLabel } from "../displayLabels";
import { apiCasePath, refPath } from "../refs";
import { api, ApiError } from "./client";
import type {
  AlertCounts,
  CaseImportDetail,
  CaseImportList,
  AuditActions,
  Benches,
  CaseChain,
  CaseDetail,
  CaseEntry,
  CaseOwnershipView,
  CaseType,
  CauselistDates,
  CauselistDay,
  CauselistEntries,
  CourtCaseTypes,
  Courts,
  CustodyHistory,
  DocumentTypes,
  DraftList,
  GeneralRequestCounts,
  GeneralRequestMineCounts,
  InboxCountsList,
  EntrySubjectGroups,
  ListingList,
  Me,
  OfficeChoices,
  OfficeNameMap,
  OfficeNames,
  OfficePurpose,
  MyCaseCounts,
  RecipientList,
  ReferenceLabels,
  ReportCatalogue,
  ScoringSettings,
  StageHistory,
  WorkflowCodes,
} from "./types";

export const ME_KEY = ["me"] as const;

/** The signed-in login, its memberships and the union of its functions (`GET /me`). */
export function useMe() {
  return useQuery({ queryKey: ME_KEY, queryFn: () => api<Me>("/me"), staleTime: 60_000 });
}

/** A server list's labels in Title Case (design portal-names-and-labels, decision 10), each item otherwise as sent. */
function withServerLabels<I extends { label: string }>(items: readonly I[]): I[] {
  return items.map((item) => ({ ...item, label: serverLabel(item.label) }));
}

/**
 * The database's labels of user types, office kinds, ticket kinds and alert kinds (`GET /reference/labels`). The kind
 * lists arrive in Title Case (decision 10); user type names are kept as stored, because administrators edit them, and
 * are Title-Cased where shown through `labelOf`.
 */
export function useLabels() {
  return useQuery({
    queryKey: ["reference", "labels"],
    queryFn: () => api<ReferenceLabels>("/reference/labels"),
    staleTime: 10 * 60_000,
    select: (data: ReferenceLabels): ReferenceLabels => ({
      ...data,
      office_kinds: withServerLabels(data.office_kinds),
      ticket_kinds: withServerLabels(data.ticket_kinds),
      alert_kinds: withServerLabels(data.alert_kinds),
    }),
  });
}

/** Every office's name (`GET /reference/offices`, decisions 1-5), as a map from code; refreshed after office edits. */
export const OFFICE_NAMES_KEY = ["reference", "offices"] as const;

export function useOfficeNames() {
  return useQuery({
    queryKey: OFFICE_NAMES_KEY,
    queryFn: () => api<OfficeNames>("/reference/offices"),
    staleTime: 10 * 60_000,
    gcTime: 60 * 60_000,
    retry: (count, error) => !(error instanceof ApiError && error.status === 403) && count < 2,
    // after a refusal (403) or a failure every OfficeName shows codes; a name mounting later does not ask again
    retryOnMount: false,
    select: (data: OfficeNames): OfficeNameMap => new Map(data.items.map((o) => [o.code, o])),
  });
}

/** The active departments (`GET /custody/recipients` without a department), for department pickers. */
export function useDepartments(enabled = true) {
  return useQuery({
    queryKey: ["departments"],
    queryFn: () => api<RecipientList>("/custody/recipients"),
    staleTime: 10 * 60_000,
    enabled,
  });
}

/** The officers and units of one department (`GET /custody/recipients?department=`), for the allot fields. */
export function useDepartmentPeople(department: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: ["departments", department, "people"],
    queryFn: () => api<RecipientList>("/custody/recipients", { query: { department, limit: 200 } }),
    staleTime: 5 * 60_000,
    enabled: enabled && !!department,
  });
}

/** The High Court's active case types (`GET /reference/case-types`). */
export function useCaseTypes(enabled = true) {
  return useQuery({
    queryKey: ["reference", "case-types"],
    queryFn: () => api<CaseType[]>("/reference/case-types"),
    staleTime: 60 * 60_000,
    enabled,
  });
}

/** The court numbers and bench texts of recent cause lists (`GET /reference/benches`, design portal-filters,
 * decision 12), for the filter bar's Court and Bench pickers. */
export function useBenches(enabled = true) {
  return useQuery({
    queryKey: ["reference", "benches"],
    queryFn: () => api<Benches>("/reference/benches"),
    staleTime: 30 * 60_000,
    enabled,
  });
}

export const INBOX_KEY = ["inbox"] as const;

/** The inbox counters, one block per department (`GET /inbox/counts`, or one department with `office`). `poll`: re-read
 * every two minutes (the navigation's Case claim count, design portal-ui-redesign, decision 4). */
export function useInboxCounts(office?: string | null, enabled = true, poll = false) {
  return useQuery({
    queryKey: [...INBOX_KEY, "counts", office ?? null],
    queryFn: () => api<InboxCountsList>("/inbox/counts", { query: { office: office ?? undefined } }),
    enabled,
    refetchInterval: poll ? NAV_POLL_MS : undefined,
  });
}

const NAV_POLL_MS = 2 * 60 * 1000;

/** The caller's own-case totals (`GET /inbox/mine/counts`, design portal-ui-redesign, A2): the Case inbox tabs and
 * the navigation's Case inbox and Files counts, re-read on window focus and every two minutes. */
export function useMyCounts(enabled = true) {
  return useQuery({
    queryKey: [...INBOX_KEY, "mine", "counts"],
    queryFn: () => api<MyCaseCounts>("/inbox/mine/counts"),
    enabled,
    refetchInterval: NAV_POLL_MS,
  });
}

// ------------------------------------------------------------------------------------------------ general requests

/** The key of everything read for general requests (design general-requests, decision 25). */
export const REQUESTS_KEY = ["requests"] as const;

/** The caller's own open and resolved-waiting requests (`GET /requests/mine/counts`): the sidebar's My Requests count,
 * re-read every two minutes like the other counts. */
export function useMyRequestCounts(enabled = true) {
  return useQuery({
    queryKey: [...REQUESTS_KEY, "mine", "counts"],
    queryFn: () => api<GeneralRequestMineCounts>("/requests/mine/counts"),
    enabled,
    refetchInterval: NAV_POLL_MS,
  });
}

/** The caller's queue counts (`GET /admin/requests/counts`): the tab's count, the queue's figures and the dashboard
 * line. */
export function useRequestQueueCounts(enabled = true) {
  return useQuery({
    queryKey: [...REQUESTS_KEY, "queue", "counts"],
    queryFn: () => api<GeneralRequestCounts>("/admin/requests/counts"),
    enabled,
    refetchInterval: NAV_POLL_MS,
  });
}

/** The key of everything read for one case page (overview, ownership, tabs). */
export function caseKey(ref: string) {
  return ["case", refPath(ref)] as const;
}

/** A case's overview (`GET /cases/{ref}`). */
export function useCase(ref: string) {
  return useQuery({
    queryKey: [...caseKey(ref), "overview"],
    queryFn: () => api<CaseDetail>(apiCasePath(ref)),
  });
}

/**
 * The case number for a workflow dialog's subtitle (the Action dialog template, design portal-ui-redesign, decision
 * 25): read from the case already loaded on the page, never a new request; undefined elsewhere (the claim modal shows
 * the number in its own header).
 */
export function useCaseTitle(ref: string | null | undefined): string | undefined {
  const queryClient = useQueryClient();
  if (!ref) return undefined;
  const c = queryClient.getQueryData<CaseDetail>([...caseKey(ref), "overview"]);
  return c ? c.identity?.case_no_text || c.ref_no : undefined;
}

/** A case's ownership and the actions the caller may take (`GET /cases/{ref}/ownership`); 404 when not visible. */
export function useOwnership(ref: string, enabled = true) {
  return useQuery({
    queryKey: [...caseKey(ref), "ownership"],
    queryFn: () => api<CaseOwnershipView>(apiCasePath(ref, "ownership")),
    enabled,
  });
}

export const OFFICE_CHOICES_KEY = ["offices", "choices"] as const;

/**
 * The offices one Office Picker may offer (`GET /admin/offices/choices?purpose=`, design portal-ui-polish-2, decision
 * 29): exactly those the screen's filter or write accepts, in tree order. Showing them is convenience only; every
 * write checks again.
 */
export function useOfficeChoices(purpose: OfficePurpose | undefined, includeInactive = false, enabled = true) {
  return useQuery({
    queryKey: [...OFFICE_CHOICES_KEY, purpose ?? "", includeInactive],
    queryFn: () =>
      api<OfficeChoices>("/admin/offices/choices", {
        query: { purpose, include_inactive: includeInactive || undefined },
      }),
    staleTime: 10 * 60_000,
    enabled: enabled && !!purpose,
  });
}

export const MAPPING_KEY = ["mapping"] as const;
export const SCORING_KEY = [...MAPPING_KEY, "scoring"] as const;

/** The current scoring settings (`GET /admin/scoring-settings`; State-wide, read-only without `admin.scoring`). */
export function useScoringSettings(enabled = true) {
  return useQuery({
    queryKey: [...SCORING_KEY, "current"],
    queryFn: () => api<ScoringSettings>("/admin/scoring-settings"),
    enabled,
  });
}

// ------------------------------------------------------------------------------------------------ portal-workflow

/** Note kinds, pending actions, stages, response modes, custody reasons and the note limits (`GET /workflow/codes`). */
export function useWorkflowCodes(enabled = true) {
  return useQuery({
    queryKey: ["workflow", "codes"],
    queryFn: () => api<WorkflowCodes>("/workflow/codes"),
    staleTime: 10 * 60_000,
    enabled,
    // decision 10: the option lists (Set Stage, Send Case's pending action, note kinds) in Title Case
    select: (data: WorkflowCodes): WorkflowCodes => ({
      ...data,
      note_kinds: withServerLabels(data.note_kinds),
      pending_actions: withServerLabels(data.pending_actions),
      stages: withServerLabels(data.stages),
      response_modes: withServerLabels(data.response_modes),
      custody_reasons: withServerLabels(data.custody_reasons),
    }),
  });
}

/** The uploadable document types and the upload limits (`GET /documents/types`). */
export function useDocumentTypes(enabled = true) {
  return useQuery({
    queryKey: ["documents", "types"],
    queryFn: () => api<DocumentTypes>("/documents/types"),
    staleTime: 10 * 60_000,
    enabled,
    select: (data: DocumentTypes): DocumentTypes => ({ ...data, items: withServerLabels(data.items) }),
  });
}

/** A case's current stage, its history and the gaps (`GET /cases/{ref}/stages`). */
export function useStages(ref: string, enabled = true) {
  return useQuery({
    queryKey: [...caseKey(ref), "stages"],
    queryFn: () => api<StageHistory>(apiCasePath(ref, "stages")),
    enabled,
  });
}

/**
 * The custody card and the latest movements of a case, newest first (`GET /cases/{ref}/custody?order=desc`; design
 * case-workspace-admin, decision 14): the rail's journey (4), the remarks history and the Custody tab's movement
 * record (pages of 50; design portal-screen-fixes-work, decision 13). `total` counts every movement and
 * `remarks_shown` says whether the legs carry their remark for the caller.
 */
export function useJourney(
  ref: string,
  limit = 4,
  offset = 0,
  enabled = true,
  { keepPrevious = false }: { keepPrevious?: boolean } = {},
) {
  return useQuery({
    queryKey: [...caseKey(ref), "custody", "desc", limit, offset],
    queryFn: () => api<CustodyHistory>(apiCasePath(ref, "custody"), { query: { order: "desc", limit, offset } }),
    enabled,
    // with `keepPrevious` the case's earlier page stays on screen while the next loads (design filter-loading)
    placeholderData: keepPrevious ? (previous, previousQuery) => (previousQuery?.queryKey[1] === caseKey(ref)[1] ? previous : undefined) : undefined,
  });
}

/** The caller's own drafts on a case (`GET /cases/{ref}/notes/drafts`). */
export function useDrafts(ref: string, enabled = true) {
  return useQuery({
    queryKey: [...caseKey(ref), "drafts"],
    queryFn: () => api<DraftList>(apiCasePath(ref, "notes/drafts")),
    enabled,
  });
}

// ------------------------------------------------------------------------------------------------ portal-files-alerts

export const ALERT_POLL_MS = 2 * 60 * 1000;

/** The caller's alert counts (`GET /alerts/counts`), re-read every two minutes; the bell and the list share it. */
export function useAlertCounts(enabled = true) {
  return useQuery({
    queryKey: ["alerts", "counts"],
    queryFn: () => api<AlertCounts>("/alerts/counts"),
    enabled,
    refetchInterval: ALERT_POLL_MS,
  });
}

// ------------------------------------------------------------------------------------------------ portal-causelist

export const CAUSELISTS_KEY = ["causelists"] as const;

/** The dates of a range with what is known about each, and the date the screen opens on (`GET /causelists/dates`). */
export function useCauselistDates(from?: string, to?: string, enabled = true) {
  return useQuery({
    queryKey: [...CAUSELISTS_KEY, "dates", from ?? null, to ?? null],
    queryFn: () => api<CauselistDates>("/causelists/dates", { query: { from, to } }),
    staleTime: 60_000,
    enabled,
  });
}

/**
 * One day's benches in court order with their lists and the day's state (`GET /causelists/{date}`). With
 * `keepPrevious` the earlier day stays on screen while another loads (design filter-loading, decision 2).
 */
export function useCauselistDay(date: string | null | undefined, { keepPrevious = false }: { keepPrevious?: boolean } = {}) {
  return useQuery({
    queryKey: [...CAUSELISTS_KEY, "day", date],
    queryFn: () => api<CauselistDay>(`/causelists/${encodeURIComponent(date!)}`),
    enabled: !!date,
    placeholderData: keepPrevious ? keepPreviousData : undefined,
  });
}

/** One page of the day's entries with the portal's facts for the caller (`GET /causelists/{date}/entries`). */
export function useCauselistEntries(
  date: string | null | undefined,
  params: Record<string, string | number | undefined>,
  { keepPrevious = false }: { keepPrevious?: boolean } = {},
) {
  return useQuery({
    queryKey: [...CAUSELISTS_KEY, "entries", date, params],
    queryFn: () => api<CauselistEntries>(`/causelists/${encodeURIComponent(date!)}/entries`, { query: params }),
    enabled: !!date,
    placeholderData: keepPrevious ? keepPreviousData : undefined,
  });
}

// ------------------------------------------------------------------------------------------------ portal-reports

/** The reports the caller may run and the departments they may name (`GET /reports`); a 403 is not retried. */
export function useReportCatalogue(enabled = true) {
  return useQuery({
    queryKey: ["reports", "catalogue"],
    queryFn: () => api<ReportCatalogue>("/reports"),
    staleTime: 5 * 60_000,
    retry: (count, error) => !(error instanceof ApiError && error.status === 403) && count < 2,
    enabled,
  });
}

// ------------------------------------------------------------------------------------------------ portal-audit-health

/** The distinct audit action codes (`GET /audit/actions`), for the Action filter; a 403 is not retried. */
export function useAuditActions(enabled = true) {
  return useQuery({
    queryKey: ["audit", "actions"],
    queryFn: () => api<AuditActions>("/audit/actions"),
    staleTime: 10 * 60_000,
    retry: (count, error) => !(error instanceof ApiError && error.status === 403) && count < 2,
    enabled,
  });
}

/**
 * The case's latest listing (`GET /cases/{ref}/listings?limit=1`): the header's Next hearing fact and the rail's Next
 * hearing card place the case at its court and item when that listing is the next hearing day (one shared query).
 */
export function useLatestListing(ref: string) {
  return useQuery({
    queryKey: [...caseKey(ref), "listings", 1],
    queryFn: () => api<ListingList>(`${apiCasePath(ref)}/listings`, { query: { limit: 1 } }),
  });
}

// ------------------------------------------------------------------------------------------------ manual case entry

/** The key of the court list and the case types of each court (design manual-case-entry, decision 55). */
export const COURTS_KEY = ["reference", "courts"] as const;

/** The active courts and forums for the pickers (`GET /reference/courts`); `active: false` reads the inactive ones. */
export function useCourts(active = true, enabled = true) {
  return useQuery({
    queryKey: [...COURTS_KEY, active],
    queryFn: () => api<Courts>("/reference/courts", { query: { active } }),
    staleTime: 10 * 60_000,
    enabled,
  });
}

/** One court's active case types and whether its master is loaded (`GET /reference/courts/{id}/case-types`). */
export function useCourtCaseTypes(courtId: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: [...COURTS_KEY, courtId, "case-types"],
    queryFn: () => api<CourtCaseTypes>(`/reference/courts/${encodeURIComponent(courtId!)}/case-types`),
    staleTime: 10 * 60_000,
    enabled: enabled && !!courtId,
  });
}

/** A case's entry, its versions and (for the holder) the court records found later (`GET /cases/{ref}/entry`); 404
 * when the case was not entered by hand. */
export function useCaseEntry(ref: string, enabled = true) {
  return useQuery({
    queryKey: [...caseKey(ref), "entry"],
    queryFn: () => api<CaseEntry>(apiCasePath(ref, "entry")),
    enabled,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
}

/** The case chain (`GET /cases/{ref}/chain`): the earlier and later stages, a hidden case by its summary. */
export function useCaseChain(ref: string) {
  return useQuery({
    queryKey: [...caseKey(ref), "chain"],
    queryFn: () => api<CaseChain>(apiCasePath(ref, "chain")),
  });
}

/** The query key of every case sheet read (design manual-case-entry, round 6). */
export const CASE_IMPORTS_KEY = ["case-entries", "imports"] as const;

/** One sheet's address with its row states as repeated `state` parameters (the API's list filter) and its page. */
export function caseImportPath(id: string, states: readonly string[] = [], page?: { offset: number; limit: number }): string {
  const qs = new URLSearchParams();
  for (const st of states) qs.append("state", st);
  if (page) {
    qs.set("offset", String(page.offset));
    qs.set("limit", String(page.limit));
  }
  const tail = qs.toString();
  return `/case-entries/imports/${encodeURIComponent(id)}${tail ? `?${tail}` : ""}`;
}

/** The sheets of the reader's departments (`GET /case-entries/imports`, behind `cases.enter_bulk`), newest first. */
export function useCaseImports(offset: number, limit: number, enabled = true) {
  return useQuery({
    queryKey: [...CASE_IMPORTS_KEY, "list", offset, limit],
    queryFn: () => api<CaseImportList>("/case-entries/imports", { query: { offset, limit } }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/**
 * One sheet with its rows (`GET /case-entries/imports/{id}`), filtered by row state. While its court lookups wait the
 * page reads it again every 15 seconds, so the progress moves without a reload; the server refreshes the rows on read.
 */
export function useCaseImport(id: string, states: readonly string[], offset: number, limit: number, enabled = true) {
  return useQuery({
    queryKey: [...CASE_IMPORTS_KEY, "one", id, [...states], offset, limit],
    queryFn: () => api<CaseImportDetail>(caseImportPath(id, states, { offset, limit })),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.status === "looking_up" ? 15_000 : false),
    enabled,
    retry: (count, error) => !(error instanceof ApiError && (error.status === 404 || error.status === 403)) && count < 2,
  });
}

/**
 * The Insights subject groups an entry may name (`GET /case-entries/subject-groups`, behind `cases.enter`; design
 * manual-case-entry, decision 55): the active groups' id and label only, so every officer who may enter a case can
 * choose one.
 */
export function useEntrySubjectGroups(enabled = true) {
  return useQuery({
    queryKey: ["case-entries", "subject-groups"],
    queryFn: () => api<EntrySubjectGroups>("/case-entries/subject-groups"),
    staleTime: 10 * 60_000,
    enabled,
    retry: (count, error) => !(error instanceof ApiError && error.status === 403) && count < 2,
  });
}
