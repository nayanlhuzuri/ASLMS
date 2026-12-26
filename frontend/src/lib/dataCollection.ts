/**
 * Data Collection redesign, round 1 (design data-collection-redesign): the polling rhythm, the query keys and the
 * plain words built from the API's figures, kept apart from the screens so they can be tested alone. Nothing here
 * computes a figure the API did not send; it only words it.
 */
import type { components } from "./api/schema";
import { dayMonth, formatDate, formatDayLongYear, formatMonthYear, formatNumber } from "./format";
import { T } from "./messages";
import { labelFor } from "./displayLabels";

type S = components["schemas"];
export type DataOverview = S["DataLoadOverviewOut"];
export type DaysNotAsked = S["DaysNotAskedOut"];
export type DataPulse = S["DataLoadPulseOut"];
export type DataSchedule = S["DataLoadScheduleOut"];
export type EstimateLine = S["EstimateLineOut"];
export type MonthRow = S["MonthCoverageOut"];
export type DataGaps = S["DataGapsOut"];
export type GapCase = S["GapCaseOut"];
export type GapOrder = S["GapOrderOut"];
/** Design order-sections, decision 21: an order reading that differs from what is held, and the readings' block. */
export type GapOrderCheck = S["GapOrderCheckOut"];
export type OrderSectionsStatus = S["OrderSectionsStatusOut"];
export type CollectRequests = S["CollectRequestsOut"];
export type CollectRequest = S["CollectRequestOut"];
export type CollectSummary = S["CollectRequestSummaryOut"];
export type CollectPlan = S["CollectPlanOut"];
export type CollectOut = S["CollectOut"];
export type CollectListCheck = S["CollectListCheckOut"];
export type CollectDayCheck = S["CollectDayCheckOut"];
export type CollectItem = S["CollectItemOut"];

/**
 * Decision 17: the pulse every 5 s, the overview every 30 s (and at once after any action), the month table every
 * 120 s (and on Refresh). Only while the tab is visible: React Query stops interval polling in a hidden tab
 * (`refetchIntervalInBackground: false`) and fetches once when the tab is shown again.
 */
export const POLL = { pulse: 5_000, overview: 30_000, months: 120_000 } as const;

export const DC_KEYS = {
  all: ["data-load"] as const,
  overview: ["data-load", "overview"] as const,
  pulse: ["data-load", "pulse"] as const,
  months: ["data-load", "coverage"] as const,
  schedule: ["data-load", "schedule"] as const,
  progress: ["data-load", "progress"] as const,
  gaps: ["data-load", "gaps"] as const,
  failed: ["data-load", "failed"] as const,
  duplicates: ["data-load", "duplicates"] as const,
  requests: ["data-load", "requests"] as const,
  request: (id: string) => ["data-load", "requests", id] as const,
};

/**
 * Decision 32: a watched request every 2 s until it has finished, the list every 5 s while any request runs and every
 * 30 s otherwise. Only while the tab is visible.
 */
export const REQUEST_POLL = { watched: 2_000, active: 5_000, idle: 30_000 } as const;

/** What a request asked for, in words (decision 32). */
export function requestWhat(r: Pick<CollectSummary, "kind" | "cases" | "date" | "ref" | "total">): string {
  const w = T.dc.requestWhat;
  const count = r.cases ?? r.total ?? 0;
  const day = r.date ?? r.ref ?? "";
  switch (r.kind) {
    case "cases":
      return w.cases(count);
    case "list":
      return w.list(count);
    case "day":
      return w.day(formatDate(day));
    case "refetch_day":
      return w.refetchDay(formatDate(day));
    case "recheck_day":
      return w.recheckDay(formatDate(day));
    case "refetch_case":
      return w.refetchCase;
    case "refetch_order":
      return w.refetchOrder;
    case "masters":
      return w.masters;
    case "details":
      return w.details(count);
    case "update":
      return w.update;
    default:
      return r.kind;
  }
}

/** A request's bar: done, fetching (pulsing), waiting (ready or for a retry), failed (not found counts as done). */
export function requestSegments(c: Record<string, number>): { tone: "done" | "active" | "waiting" | "failed"; value: number }[] {
  return [
    { tone: "done", value: (c.done ?? 0) + (c.not_found ?? 0) },
    { tone: "active", value: c.fetching ?? 0 },
    { tone: "waiting", value: (c.waiting ?? 0) + (c.waiting_retry ?? 0) },
    { tone: "failed", value: c.failed ?? 0 },
  ];
}

/** The counts of a request in words: "12 of 40 done · 1 fetching · 27 waiting". */
export function requestCounts(c: Record<string, number>, total: number): string {
  return T.dc.reqCounts(
    (c.done ?? 0) + (c.not_found ?? 0),
    total,
    c.fetching ?? 0,
    (c.waiting ?? 0) + (c.waiting_retry ?? 0),
    c.failed ?? 0,
  );
}

/** The rows of a request still to run: waiting or fetching (the rows Stop moves to the normal turn and the finish). */
export function requestLeft(c: Record<string, number>): number {
  return (c.waiting ?? 0) + (c.fetching ?? 0);
}

const n = (value: number | null | undefined) => formatNumber(value ?? 0);

/** `2026-01` → `January 2026`. */
export function monthName(month: string | null | undefined): string {
  if (!month) return "—";
  return formatMonthYear(`${month}-15`);
}

/** The Cause Lists tile's line: where the past-months collection is (decision 14). */
export function causeListsLine(o: Pick<DataOverview, "collection" | "position">): string {
  const month = o.position.working_on_month;
  if (!month) return T.dc.upToDate;
  return o.collection === "paused" ? T.dc.pausedAt(monthName(month)) : T.dc.workingOn(monthName(month));
}

/** One range of days in words: `2 Oct 2026`, `2 Oct to 5 Oct 2026`, `30 Dec 2025 to 2 Jan 2026`. */
export function dayRangeText(r: { from: string; to: string; days: number }): string {
  if (r.days <= 1 || r.from === r.to) return formatDate(r.from);
  if (r.from.slice(0, 4) === r.to.slice(0, 4)) {
    const dm = dayMonth(r.from);
    if (dm) return T.dc.notAskedRange(`${dm.day} ${dm.month}`, formatDate(r.to));
  }
  return T.dc.notAskedRange(formatDate(r.from), formatDate(r.to));
}

/**
 * The Cause Lists tile's warning (design causelist-day-gap-sweep, decision 6): "Days Not Asked For: 4 · 2 Oct to 5 Oct
 * 2026", with "and n more ranges" past the 20 the API sends; null when no day is missing.
 */
export function notAskedLine(block: DaysNotAsked | null | undefined): string | null {
  if (!block || block.count <= 0) return null;
  const ranges = block.ranges.map(dayRangeText).join(", ");
  return T.dc.notAskedLine(n(block.count), ranges, block.more_ranges);
}

/** The parts of the Problems line with a count above 0 (decision 16). */
export function problemParts(p: DataOverview["problems"]): { key: string; text: string; count: number }[] {
  const counts: [string, number][] = [
    ["failed", p.failed],
    ["duplicates_review", p.duplicates_review],
    ["cases_without_details", p.cases_without_details],
    ["orders_not_available", p.orders_not_available],
  ];
  return counts.filter(([, c]) => c > 0).map(([key, c]) => ({ key, count: c, text: T.dc.problemParts[key]!(n(c)) }));
}

/** Where each part of the Problems line leads: its section of Problems and Fixes (decisions 16 and 42). */
export const PROBLEM_LINKS: Record<string, string | null> = {
  failed: "/data/problems#failed",
  duplicates_review: "/data/problems#duplicates",
  cases_without_details: "/data/problems#gaps",
  orders_not_available: "/data/problems#gaps",
};

/** One estimate line in words (decision 21), never JSON. */
export function estimateText(line: EstimateLine, which: "details" | "all"): string {
  const details = which === "details";
  if (line.reason) {
    const why = labelFor(T.dc.reasons, line.reason);
    return details ? T.dc.estimateDetailsNone(why) : T.dc.estimateAllNone(why);
  }
  if (!line.calls_needed) return details ? T.dc.estimateDetailsDone : T.dc.estimateAllDone;
  const at = formatDayLongYear(line.finish_at);
  return details ? T.dc.estimateDetails(at) : T.dc.estimateAll(at);
}

/** The inputs of the estimate as sentences ("How This Is Worked Out"). */
export function estimateInputs(e: DataOverview["estimate"]): string[] {
  const b = e.basis;
  const rate = (v: number | null | undefined) => (v === null || v === undefined ? T.dc.notMeasured : formatNumber(v));
  return [
    T.dc.howLines.perItem(rate(b.calls_per_item.causelist_day), rate(b.calls_per_item.dossier), rate(b.calls_per_item.order_pdf)),
    T.dc.howLines.spawn(rate(b.dossiers_per_day), rate(b.pdfs_per_dossier)),
    T.dc.howLines.waiting(n(b.pending.causelist_day), n(b.pending.dossier), n(b.pending.order_pdf)),
    T.dc.howLines.needed(
      e.details.calls_needed === null ? T.dc.notMeasured : n(e.details.calls_needed),
      e.all.calls_needed === null ? T.dc.notMeasured : n(e.all.calls_needed),
    ),
    T.dc.howLines.window(b.window_days),
    // the corrected-list rechecks, left out of a cause-list day's cost (design data-collection-redesign-advisories, decision 6)
    ...(b.recheck_calls > 0 ? [T.dc.howLines.rechecks(n(b.recheck_calls), b.window_days)] : []),
  ];
}

/** The badge tone of a month's state: Not Reached Yet is muted, never red (decision 19). */
export function monthTone(state: string | null | undefined): "success" | "info" | "warning" | undefined {
  if (state === "done") return "success";
  if (state === "in_progress") return "info";
  if (state === "failed_days") return "warning";
  return undefined;
}

/** A month's Still to Fetch in words, or "Nothing" (decision 20). */
export function monthLeft(m: MonthRow): string {
  const left = m.left;
  if (!left) return T.dc.nothingLeft;
  const parts = (["order_pdfs", "days", "cases"] as const)
    .filter((k) => left[k] > 0)
    .map((k) => T.dc.leftParts[k]!(n(left[k])));
  return parts.length ? parts.join(" · ") : T.dc.nothingLeft;
}

/** A month's problems in words: failed days, case details not fetched, failed order PDFs; empty when none. */
export function monthProblems(m: MonthRow): string[] {
  const out: string[] = [];
  if (m.days.failed > 0) out.push(T.dc.monthProblems.days!(n(m.days.failed)));
  if ((m.cases.failed ?? 0) > 0) out.push(T.dc.monthProblems.cases!(n(m.cases.failed)));
  if ((m.orders.failed ?? 0) > 0) out.push(T.dc.monthProblems.pdfs!(n(m.orders.failed)));
  return out;
}

/** The status of a day of the daily cycle (decision 40). */
export function dailyStatus(d: S["DailyCycleDayOut"]): string {
  const st = d.causelist_day?.status;
  if (st === "done") return d.lists_stored > 0 ? T.dc.dailyStatus.done! : T.dc.dailyStatus.none!;
  if (st === "skipped") return T.dc.dailyStatus.none!;
  if (st === "failed") return T.dc.dailyStatus.failed!;
  return T.dc.dailyStatus.waiting!;
}

/** Minutes to the next reset, counted down in the browser from the API's seconds at fetch time. */
export function minutesToReset(seconds: number | null | undefined, fetchedAt: number, now: number): number | null {
  if (seconds === null || seconds === undefined) return null;
  return Math.ceil((seconds - (now - fetchedAt) / 1000) / 60);
}

/** A NAPIX error family in plain words (decision 47); the family itself when it has no words. */
export function familyWords(family: string | null | undefined): string {
  if (!family) return T.pf.unknownReason;
  return labelFor(T.pf.families, family);
}

/** The first letter in capitals: the family words are written lower-case for use inside sentences. */
function sentenceCase(text: string): string {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

/**
 * A failed fetch's problem in plain words (design portal-screen-fixes-oversight, decision 7), read from the queue row's
 * `last_error` (`"<ExceptionClass>: <message>"`, written by the runner): the words of the first known NAPIX family in
 * the text, with an HTTP status when one appears as a three-digit 4xx or 5xx ("The court did not answer (busy or down)
 * (502)"); "Another problem; see the details." with no known family; "No reason given" with no text. Every result
 * starts with a capital letter. Nothing is parsed on the server; the raw text stays behind Details.
 */
export function problemWords(error: string | null | undefined): string {
  const text = (error ?? "").trim();
  if (!text) return sentenceCase(T.pf.unknownReason);
  let found: { at: number; family: string } | null = null;
  for (const family of Object.keys(T.pf.families)) {
    const at = text.indexOf(family);
    // the earliest family wins; a longer name at the same place wins over its prefix
    if (at >= 0 && (!found || at < found.at || (at === found.at && family.length > found.family.length))) {
      found = { at, family };
    }
  }
  if (!found) return T.pf.otherProblem;
  const status = /(?<!\d)[45]\d{2}(?!\d)/.exec(text);
  const words = sentenceCase(T.pf.families[found.family]!);
  return status ? `${words} (${status[0]})` : words;
}

/**
 * What a failed queue row was fetching, in words (decision 44): a cause-list day by its date, an order PDF by its
 * number, date and CNR, a provisional case by its printed number; any other reference as it is.
 */
export function failedWhat(kind: string, ref: string): string {
  if (kind === "masters") return T.pf.what.masters;
  if ((kind === "causelist_day" || kind === "causelist_recheck") && /^\d{4}-\d{2}-\d{2}$/.test(ref)) {
    return T.pf.what.day(formatDayLongYear(ref));
  }
  if (kind === "order_pdf") {
    const [cnr, no, date] = ref.split("|");
    if (cnr && no && date && /^\d{4}-\d{2}-\d{2}$/.test(date)) return T.pf.what.order(cnr, no, formatDayLongYear(date));
  }
  if (kind === "show_business") {
    // design show-business-new-hearings, decision 14: `<CNR>|<YYYY-MM-DD>`
    const [cnr, date] = ref.split("|");
    if (cnr && date && /^\d{4}-\d{2}-\d{2}$/.test(date)) return T.pf.what.hearing(formatDate(date), cnr);
  }
  if (kind === "dossier" && ref.includes("|")) {
    const [court, ...rest] = ref.split("|");
    return T.pf.what.provisional(court ?? "", rest.join("|"));
  }
  return ref;
}

/** The function a Retry of a failed row of this kind needs (the API's rule: reference lists need `admin.masters_sync`). */
export function retryFunction(kind: string): "admin.masters_sync" | "admin.napix_refetch" {
  return kind === "masters" ? "admin.masters_sync" : "admin.napix_refetch";
}

/**
 * The court service of a call-log path in plain words (System Health's Court Calls, decision 3): the first segment of
 * the path names the API (`hc-cnr-api/CNR` → Case Details by CNR); an unknown path is shown as it is.
 */
const COURT_SERVICES: Record<string, string> = {
  overview: "overview",
  "hc-state-api": "state",
  "hc-district-api": "district",
  "hc-bench-master-api": "bench_master",
  "hc-case-type-master-api": "case_type",
  "hc-act-master-api": "act",
  "hc-causelist-bench-api": "causelist_bench",
  "hc-causelist-details-api": "causelist_details",
  "hc-show-causelist-api": "show_causelist",
  "hc-cnr-api": "cnr",
  "hc-current-status-api": "current_status",
  "hc-order-api": "order",
  "hc-show-business-api": "show_business",
  "hc-case-search-api": "case_search",
  "hc-filing-api": "filing",
  "hc-party-name-api": "party_name",
  "hc-advocate-name-api": "advocate_name",
  "hc-advocate-bar-reg-api": "advocate_bar_reg",
  "hc-act-details-api": "act_details",
  "hc-nuetral-citation-number-api": "neutral_citation",
  // design system-health-tabs, decision 20: the District Court services, named with their card names
  "dc-state-api": "dc_state",
  "dc-district-api": "dc_district",
  "dc-court-complex-api": "dc_court_complex",
  "dc-court-list-api": "dc_court_list",
  "dc-casetype-master-api": "dc_case_type",
  "dc-cnr-api": "dc_cnr",
  "dc-current-status-api": "dc_current_status",
  "dc-show-business-api": "dc_show_business",
  "dc-oreder-api": "dc_order",
  "dc-case-number-api": "dc_case_number",
  "dc-filing-number-api": "dc_filing_number",
};

/**
 * The High Court services the Court Calls log filters on (design list-search, decision 24): each sent as the call
 * log's `api` key, which the server reads as the service's path; in the order of the services list.
 */
export function courtServiceOptions(): { value: string; label: string }[] {
  return Object.values(COURT_SERVICES)
    .filter((key) => !key.startsWith("dc_"))
    .map((key) => ({ value: key, label: labelFor({ ...T.system.callsApis, ...T.system.apis }, key) }));
}

export function courtServiceName(path: string): string {
  const key = COURT_SERVICES[path.split("/")[0] ?? ""];
  if (!key) return path;
  if (key.startsWith("dc_")) return T.system.dcPrefixed(T.system.apis[key] ?? path);
  return T.system.apis[key] ?? T.system.callsApis[key] ?? path;
}
