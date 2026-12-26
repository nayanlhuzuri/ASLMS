/**
 * The answers to the portal's API calls during the browser check (design portal-ui-polish, decisions 18 and 20). Every
 * `/api/backend/**` request is answered in the browser: a `GET` from a typed override below, else from the synthetic
 * answer built from the API's OpenAPI document (`synth.ts`); a `GET` the API does not have is answered 404 and is a
 * finding, and any other method is answered 405 and is a finding too (the check never acts), apart from the session
 * watch's ping `POST /me/activity`, which records nothing and is answered with the default limits (design
 * session-timeout, "Tests"), the Start dialog's check `POST /admin/data-load/preview` and Several Cases' check
 * `POST /admin/data-load/collect/list/check`, which write nothing and call no court. The overrides are typed
 * against the generated `schema.d.ts`, so a fixture that no longer matches the API breaks the image build.
 */
import type { components } from "@/lib/api/schema";
import type {
  AlertList,
  AssistantThread,
  AuditPage,
  CounselCodeList,
  CustodyBrief,
  CustodyHistory,
  CustodyLeg,
  DashboardIndex,
  DashboardMe,
  HeldList,
  InboxCounts,
  Me,
  MembershipOut,
  MyCaseList,
  Note,
  OwnershipList,
  NoteList,
  OfficeChoices,
  OfficeDetail,
  Permission,
  PermissionInfo,
  Report,
  ReportCatalogue,
  SentList,
  SystemHealth,
  UnmappedCode,
  UserOut,
} from "@/lib/api/types";

import { caseTabsAnswer } from "./caseTabs";
import { courtUpdateAnswer } from "./courtUpdate";
import { entriesAnswer } from "./entries";
import { importsAnswer } from "./imports";
import { precedentAnswer } from "./precedent";
import { requestAlert, requestsAnswer } from "./requests";
import { researchAnswer } from "./research";
import { summariesAnswer } from "./summaries";
import { SAMPLE, STRESS, synth, synthFor } from "./synth";
import {
  insightCaseTypes,
  insightCategories,
  insightGroups,
  insightsCases,
  insightsFields,
  insightsOverview,
  insightsScopes,
  insightsViewerAnswer,
  titleNames,
  unmappedTitleNames,
} from "./insights";

type S = components["schemas"];

export { SAMPLE } from "./synth";

/**
 * The cases of the Close Case states (design close-case, "Tests"): one the court has disposed of that the caller may close
 * (Ready to Close), and one the department closed that the caller may reopen. Each answers with its own `ref_no`, so the
 * case page does not move to the sample's address.
 */
export const CLOSE_CASES = {
  ready: { ref: "ASLMS/GHC/CASE/2026/000071", path: "ASLMS-GHC-CASE-2026-000071" },
  closed: { ref: "ASLMS/GHC/CASE/2026/000072", path: "ASLMS-GHC-CASE-2026-000072" },
};

export interface Answer {
  status: number;
  body: unknown;
  /** A finding: the request had no fixture, or was not a `GET`. */
  problem?: string;
}

function schemaEnum(name: string): string[] {
  // the Permission enum, read through the synthesiser so the login holds every function the API knows
  const values = new Set<string>();
  for (let i = 0; i < 400; i += 1) {
    const v = synth({ $ref: `#/components/schemas/${name}` }, "", "", i) as string;
    if (values.has(v)) break;
    values.add(v);
  }
  return [...values];
}

const ALL_FUNCTIONS = schemaEnum("Permission") as Permission[];

const MEMBERSHIPS: MembershipOut[] = [
  {
    id: "0192a3b4-0000-7000-8000-0000000000m1",
    office: { code: "EDU", name: "Department of School Education, Government of Assam, Dispur", kind: "department" },
    department_code: "EDU",
    designation: STRESS.designation,
    role: "super_admin",
    is_primary: true,
    is_active: true,
    functions: ALL_FUNCTIONS,
  },
  {
    id: "0192a3b4-0000-7000-8000-0000000000m2",
    office: { code: "EDU-DSE", name: STRESS.office, kind: "directorate" },
    department_code: "EDU",
    designation: "Deputy Director (Administration and Law)",
    role: "directorate_user",
    is_primary: false,
    is_active: true,
    functions: ALL_FUNCTIONS,
  },
];

function me(): Me {
  const base = synth({ $ref: "#/components/schemas/MeOut" }) as Me;
  return {
    ...base,
    user: { ...base.user, id: SAMPLE.userId, full_name: "Anita Sharma Baruah", role: "super_admin", is_active: true, must_change_password: false, must_confirm_profile: false, memberships: MEMBERSHIPS },
    functions: ALL_FUNCTIONS,
    memberships: MEMBERSHIPS,
    // the Case Assistant shows only while it is on (design assistant, decision 14); the local model's state, its
    // banner, scope notes and the case tab's switch (design assistant-ollama, decision 14)
    assistant_mode: "ollama",
  };
}

const DASHBOARD: DashboardIndex = {
  me: true,
  state: true,
  departments: [
    { code: "EDU", name: "Department of School Education, Government of Assam, Dispur" },
    { code: "HEALTH", name: "Health and Family Welfare" },
  ],
};

/**
 * The fixtures' "now" (design portal-navy-cream, decision 16): the run's pinned instant in boxes mode, so both runs of a
 * comparison answer the same times as the page's pinned clock; the real time otherwise, exactly as before.
 */
function fixtureNow(): number {
  return process.env.UICHECK_BOXES === "1" && process.env.UICHECK_CLOCK ? Date.parse(process.env.UICHECK_CLOCK) : Date.now();
}

/**
 * The run's IST day plus `days`, as `YYYY-MM-DD` (design next-hearing-highlight): the hearing bands are counted from
 * the IST day, so dates relative to it draw the same bands whenever the check runs. A copy of `istDay` and `addDays`
 * (lib/format.ts), since the fixtures import only types from the portal's source.
 */
function istDayPlus(days: number): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(
    new Date(fixtureNow()),
  );
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  const d = new Date(`${get("year")}-${get("month")}-${get("day")}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/**
 * My Work's Upcoming Hearings (design next-hearing-highlight): rows today, tomorrow and in 4 days. More About My Work
 * (design dashboard-my-work-polish, uicheck): two own-case rows with names, three files (overdue, no due date, due in 5
 * days) and six alerts (hearings today and in 4 days, a strong and a possible recommendation, a new order and a
 * case-less ticket).
 */
function dashboardMe(): DashboardMe {
  const base = synthFor("/dashboard/me")!.body as DashboardMe;
  const first = base.upcoming[0]!;
  const upcoming = [0, 1, 4].map((days, i) => ({
    ...first,
    case: { ...first.case, id: `0192a3b4-0000-7000-8000-00000000060${i}` },
    date: istDayPlus(days),
    critical: days <= 1,
    this_week: true,
  }));
  const caseAt = (i: number, caseNo: string) => ({ ...first.case, id: `0192a3b4-0000-7000-8000-00000000070${i}`, case_no_text: caseNo });
  type File = DashboardMe["files"]["items"][number];
  type Alert = DashboardMe["alerts"]["items"][number];
  const file = (i: number, extra: Partial<File>): File => ({
    case: caseAt(i, `WP(C)/${2690 + i}/2025`),
    pending_action: "parawise_comments",
    pending_action_label: "Parawise comments",
    since: "2026-10-01T05:30:00Z",
    due_date: null,
    overdue_days: 0,
    holder_office_code: "SEC-EDU",
    ...extra,
  });
  const notified = (hoursAgo: number) => new Date(fixtureNow() - hoursAgo * 3_600_000).toISOString();
  const alert = (i: number, caseNo: string | null, extra: Partial<Alert>): Alert => {
    const summary = extra.summary ?? "New order of 3 Nov 2026";
    return {
      id: `0192a3b4-0000-7000-8000-00000000080${i}`,
      ref_no: `ASLMS/GOA/ALR/2026/00000${i}`,
      kind: "new_order",
      kind_label: "New order",
      severity: "normal",
      status: "open",
      title: caseNo ? `${summary}: ${caseNo}` : summary,
      summary,
      due_at: null,
      created_at: notified(i * 6),
      notified_at: notified(i * 6),
      case: caseNo ? caseAt(i + 5, caseNo) : null,
      case_visible: caseNo !== null,
      hearing_date: null,
      band: null,
      ...extra,
    };
  };
  const printed = (day: string) => new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
  const today = istDayPlus(0);
  const inFour = istDayPlus(4);
  return {
    ...base,
    upcoming,
    cases: [
      { department_code: "SEC-EDU", department_name: "Secondary Education Department", allotted_active: 1284, allotted_disposed: 96, counsel_active: null },
      { department_code: "HEALTH", department_name: "Health and Family Welfare Department", allotted_active: 3, allotted_disposed: 0, counsel_active: null },
    ],
    files: {
      held: 3,
      with_pending_action: 3,
      overdue: 1,
      items: [
        file(1, { due_date: istDayPlus(-12), overdue_days: 12 }),
        file(2, { due_date: istDayPlus(5), pending_action: "documents", pending_action_label: "Furnish documents" }),
        file(3, { pending_action: "other", pending_action_label: "Other - see remark" }),
      ],
    },
    alerts: {
      ...base.alerts,
      items: [
        alert(1, "WP(C)/2695/2025", { kind: "hearing_due", kind_label: "Hearing due", severity: "critical", summary: `Hearing on ${printed(today)}`, hearing_date: today }),
        alert(2, "WA/123/2026", { kind: "hearing_due", kind_label: "Hearing due", severity: "high", summary: `Hearing on ${printed(inFour)}`, hearing_date: inFour }),
        alert(3, "WP(C)/4120/2026", { kind: "recommendation", kind_label: "Recommendation", severity: "high", summary: "Strong match for SEC-EDU", band: "high" }),
        alert(4, "CRL.A/77/2026", { kind: "recommendation", kind_label: "Recommendation", summary: "Suggested for SEC-EDU", band: "medium" }),
        alert(5, "Cont.Cas(C)/1450/2025", { summary: "New order of 3 Nov 2026" }),
        alert(6, null, { kind: "admin_ticket", kind_label: "Admin ticket", summary: "Admin ticket ASLMS/GOA/TKT/2026/000004 awaits your decision: Head change, SEC-EDU" }),
      ],
    },
    // cases entered by hand (design manual-case-entry, decision 55): Enter What Happened and No Next Date
    attention: [
      ...base.attention,
      {
        kind: "hearing_update_due",
        case: { ...caseAt(8, "SLP(C)/451/2026"), ref_no: "ASLMS/SCI/CASE/2026/000451" },
        title: "Hearing passed, nothing recorded",
        date: istDayPlus(-3),
        detail: `Hearing of ${printed(istDayPlus(-3))}, 3 days ago`,
        pending_action: null,
        overdue_days: 0,
        next_date_id: null,
      },
      {
        kind: "manual_no_next_date",
        case: { ...caseAt(9, "OA/1187/2026"), ref_no: "ASLMS/CATGH/CASE/2026/001187" },
        title: "Give the next hearing date",
        date: null,
        detail: `Entered by hand on ${printed(istDayPlus(-9))}`,
        pending_action: null,
        overdue_days: 0,
        next_date_id: null,
      },
    ],
  };
}

function inboxCounts(): S["InboxCountsListOut"] {
  const block = (code: string): InboxCounts => ({
    office_code: code,
    recommended_high: STRESS.count,
    recommended_medium: 48,
    claimed_active: STRESS.count + 1,
    claimed_disposed: 310,
    claimed_open: STRESS.count + 300,
    claimed_closed: 11,
    transfers_in_open: 3,
    pool_with_hearing_7d: 27,
    whole_department: true,
  });
  const base = synth({ $ref: "#/components/schemas/InboxCountsListOut" }) as S["InboxCountsListOut"];
  return { ...base, departments: [block("EDU"), block("HEALTH")] } as S["InboxCountsListOut"];
}

const SYSTEM_GROUPS: [string, string[]][] = [
  ["masters", ["overview", "state", "district", "bench_master", "case_type", "act"]],
  ["causelists", ["causelist_bench", "causelist_details", "show_causelist"]],
  ["cases", ["cnr", "current_status", "order", "show_business"]],
  ["searches", ["case_search", "filing", "party_name", "advocate_name"]],
];

/** District Court cards by group (design system-health-tabs, decision 13): the 11 `dc_` keys the server names. */
const DC_SYSTEM_GROUPS: [string, string[]][] = [
  ["masters", ["dc_state", "dc_district", "dc_court_complex", "dc_court_list", "dc_case_type"]],
  ["cases", ["dc_cnr", "dc_current_status", "dc_show_business", "dc_order"]],
  ["searches", ["dc_case_number", "dc_filing_number"]],
];

const STATUS_RANK = { unknown: 0, ok: 1, warn: 2, down: 3 } as const;

/** The groups' cards with each group's `working`, `total` and worst known `status`, as the server builds them. */
function systemGroups(groups: [string, string[]][], card: SystemHealth["groups"][number]["cards"][number], prefix: string, quiet: boolean): SystemHealth["groups"] {
  return groups.map(([key, keys]) => {
    const cards = keys.map((k, i) => ({
      ...card,
      key: k,
      label_key: k,
      label: `${prefix}${k.replace(/^dc_/, "").replace(/_/g, " ")}`,
      group: key,
      status: quiet ? ("unknown" as const) : (["ok", "warn", "down", "unknown"] as const)[i % 4]!,
    }));
    const known = cards.map((c) => c.status).filter((st) => st !== "unknown");
    const status = known.length ? known.reduce((a, b) => (STATUS_RANK[b] > STATUS_RANK[a] ? b : a)) : ("unknown" as const);
    return { key, label: key, cards, working: cards.filter((c) => c.status === "ok").length, total: cards.length, status };
  });
}

function systemHealth(dcQuiet = true, enabled = false): SystemHealth {
  const base = synth({ $ref: "#/components/schemas/SystemHealthOut" }) as SystemHealth;
  const card = base.groups[0]!.cards[0]!;
  const groups = systemGroups(SYSTEM_GROUPS, card, "Court API: ", false);
  // design system-health-tabs, decision 34: by default no District Court call yet, so every card is No Recent Calls;
  // `dc-figures` gives the cards statuses
  const dcGroups = systemGroups(DC_SYSTEM_GROUPS, card, "District Court API: ", dcQuiet);
  const counts = (gs: SystemHealth["groups"]) => {
    const all = gs.flatMap((g) => g.cards);
    const n = (st: string) => all.filter((c) => c.status === st).length;
    return { total: all.length, working: n("ok"), unsteady: n("warn"), failing: n("down"), no_recent: n("unknown") };
  };
  return { ...base, napix_enabled: enabled, groups, dc_groups: dcGroups, summary: { ...base.summary, ...counts(groups) }, dc_summary: counts(dcGroups) };
}

/**
 * The ASLMS services (design system-health-tabs, decisions 16 and 17): the server's four groups with the virus scanner
 * down, so the Services tab opens on Documents and Backups with its mark.
 */
function systemServices(): S["ServicesOut"] {
  const base = synth({ $ref: "#/components/schemas/ServicesOut" }) as S["ServicesOut"];
  const check = (key: string, label: string, group: string, status: "ok" | "warn" | "down" | "unknown", headline: string) => ({
    key,
    label,
    group,
    status,
    headline,
    facts: status === "ok" ? [{ label: "Checked In", value: "5 ms" }] : [],
    duration_ms: 5,
  });
  const services = [
    check("api", "ASLMS API", "core", "ok", "Answering"),
    check("web", "Portal", "core", "ok", "Answering"),
    check("db_pool", "Database Through the Pool", "core", "ok", "Answering"),
    check("redis", "Queue Store", "core", "ok", "Answering"),
    check("worker", "Court Data Worker", "background", "warn", "Waiting for the court allowance to reset"),
    check("scheduler", "Scheduler", "background", "ok", "Jobs on time"),
    check("store", "Document Store", "documents", "ok", "Writable"),
    check("clamav", "Virus Scanner", "documents", "down", "The virus scanner does not answer"),
    check("backups", "Backups", "documents", "ok", "Last backup 2 hours ago"),
    check("assistant_model", "Case Assistant Model", "ai", "unknown", "Not checked"),
  ];
  const groups = [
    ["core", "Portal and Database"],
    ["background", "Background Work"],
    ["documents", "Documents and Backups"],
    ["ai", "AI Services"],
  ].map(([key, label]) => {
    const mine = services.filter((c) => c.group === key);
    const known = mine.map((c) => c.status).filter((st) => st !== "unknown");
    const status = known.length ? known.reduce((a, b) => (STATUS_RANK[b] > STATUS_RANK[a] ? b : a)) : ("unknown" as const);
    return { key: key!, label: label!, working: mine.filter((c) => c.status === "ok").length, total: mine.length, status };
  });
  return { ...base, services, groups };
}

/**
 * The District Court allowance (design napix-window-per-family, decision 9): `dc-figures` a District Court window with
 * a reset seen and calls left, `dc-none` no District Court reading in 6 hours (System Health's empty state, Automatic
 * Collection's Not Known Yet line). Synthetic counts only; no court is called.
 */
function dcWindowOf(known: boolean): S["NapixDcWindowOut"] {
  const at = (hhmm: string) => `${istDayPlus(0)}T${hhmm}:00+05:30`;
  return {
    status: known ? "current" : "unknown",
    started_at: known ? at("14:02") : null,
    observed_at: known ? at("14:02") : null,
    next_reset_at: known ? at("15:02") : null,
    seconds_to_next_reset: known ? 1200 : null,
    anchor_at: known ? at("14:02") : null,
    calls: known ? 17 : 0,
    failed: known ? 1 : 0,
    remaining: known ? 982 : null,
    last_reading_at: known ? at("14:04") : null,
    recent_resets: known
      ? [{ observed_at: at("14:02"), previous_at: at("14:01"), previous_remaining: 120, remaining: 999, precise: true }]
      : [],
    window_seconds: 3600,
    margin_seconds: 60,
    probe_seconds: 180,
    search_floor: 50,
    family: "dc",
  };
}

/**
 * System Health's own states (design system-health-tabs, decision 34): `system-on` the court-data switch on, so the
 * Overview has no switched-off notice. Synthetic counts only; no court is called.
 */
function systemAnswer(variant: string, apiPath: string): unknown {
  if (variant === "system-on" && apiPath === "/admin/system-health") return systemHealth(true, true);
  if (variant === "system-on" && apiPath === "/admin/system-health/token") return { ...napixToken(), napix_enabled: true };
  return undefined;
}

/**
 * Data Collection's AI and Search tab (design system-health-tabs, decision 34): `ai-all-on` the three features on with
 * figures, `ai-all-off` all three switched off, `ai-lists-empty` every list empty, `ai-list-timeout` the summaries list
 * answering 503 `search_timeout` (the rest of the tab stays). The readings reuse the summaries and precedent fixtures.
 */
const AI_VARIANTS = ["ai-all-on", "ai-all-off", "ai-lists-empty", "ai-list-timeout"] as const;
const AI_LISTS = /^\/admin\/data-health\/ai\/(summaries|summary-failures|precedent-versions|research-unindexed)$/;

function aiHealth(on: boolean): Record<string, unknown> {
  const url = new URL("http://uicheck/admin/data-health");
  const summaries = summariesAnswer("GET", "/admin/data-health", on ? "summaries-on" : "summaries-off")!.body as Record<string, unknown>;
  const precedent = precedentAnswer("GET", "/admin/data-health", url, on ? "precedent-on" : "precedent-off")!.body as Record<string, unknown>;
  const research = summaries.research_index as Record<string, unknown>;
  return {
    ...summaries,
    precedent_notes: precedent.precedent_notes,
    research_index: on ? research : { ...research, enabled: false },
  };
}

function aiAnswer(variant: string, apiPath: string): Answer | undefined {
  if (!(AI_VARIANTS as readonly string[]).includes(variant)) return undefined;
  if (apiPath === "/admin/data-health") return { status: 200, body: aiHealth(variant !== "ai-all-off") };
  const list = AI_LISTS.exec(apiPath);
  if (!list) return undefined;
  if (variant === "ai-list-timeout" && list[1] === "summaries") {
    return { status: 503, body: { detail: { code: "search_timeout", message: "the browser check's slow list" } } };
  }
  if (variant === "ai-lists-empty") {
    return { status: 200, body: list[1] === "summary-failures" ? { items: [], next_offset: null, total: 0 } : { items: [], next_offset: null } };
  }
  return undefined;
}

function dcAnswer(variant: string, apiPath: string): unknown {
  if (variant !== "dc-figures" && variant !== "dc-none") return undefined;
  const known = variant === "dc-figures";
  if (apiPath === "/admin/system-health") return { ...systemHealth(!known), dc_window: dcWindowOf(known) };
  if (apiPath === "/admin/data-load") {
    const base = synthFor("/admin/data-load")!.body as S["DataLoadOut"];
    const w = dcWindowOf(known);
    return {
      ...base,
      allowance: {
        ...base.allowance,
        dc: {
          window_status: w.status,
          remaining: w.remaining,
          used: w.calls,
          next_reset_at: w.next_reset_at,
          seconds_to_next_reset: w.seconds_to_next_reset,
          hourly_limit: known ? 1000 : null,
          search_floor: 50,
        },
      },
    };
  }
  return undefined;
}

/**
 * System health's Access token card and the request console of Case details by CNR (design followups-oct, decision
 * 13): typed from `openapi.json`, synthetic and non-secret values only (no token, a CNR in the synthesiser's made-up
 * pattern, never a real one).
 */
const SYNTH_CNR = `ASHC01${String(12345).padStart(6, "0")}2025`;
const NAPIX_URL = "https://delhigw.napix.gov.in/nic/ecourts";

function napixToken(): S["NapixTokenOut"] {
  return {
    status: "ok",
    napix_enabled: false,
    shared_store: true,
    held: true,
    ttl_seconds: 2520,
    renewing_soon: false,
    valid_until: "2026-10-21T15:20:00+05:30",
    expires_at: "2026-10-21T15:20:00+05:30",
    obtained_at: "2026-10-21T14:25:00+05:30",
    token_type: "Bearer",
    scope: "napix",
    accepted_since: { at: "2026-10-21T14:31:00+05:30", api_label: "Case Details by CNR", http_status: 200 },
    rejected_since: 0,
    last_request: { at: "2026-10-21T14:25:00+05:30", ok: true, outcome: "obtained", http_status: 200, duration_ms: 310, rate_limit: { limit: null, remaining: null } },
    last_failure: null,
    requests_today: 3,
    endpoint: {
      method: "POST",
      url: `${NAPIX_URL.replace("/nic/ecourts", "")}/token`,
      body: "grant_type=client_credentials&scope=napix",
      content_type: "application/x-www-form-urlencoded",
      auth_note: "Basic authentication with the client key and secret from .env, not shown",
    },
    curl_token: `curl -X POST '${NAPIX_URL.replace("/nic/ecourts", "")}/token' -u '<CLIENT_KEY>:<CLIENT_SECRET>' -d 'grant_type=client_credentials&scope=napix'`,
    check: { allowed: false, reason: "Court calls are switched off on this server", next_allowed_at: null },
  };
}

/**
 * The District Court console (design system-health-tabs, decision 14): `dc_case_type` filled from a held
 * court-complex master, `dc_cnr` with no held District Court case (empty field with the hint). No answer is held, as no
 * District Court Send has been made; the paths are those of `integration/napix/dc.py`.
 */
function dcConsole(api: string, hc: S["ConsoleOut"]): S["ConsoleOut"] {
  const caseType = api === "dc_case_type";
  const path = caseType ? "dc-casetype-master-api/casetypeMaster" : "dc-cnr-api/cnr";
  const url = `${NAPIX_URL}/${path}`;
  const field = hc.fields[0]!;
  const plain = caseType ? "est_code=ASKM01" : "";
  return {
    ...hc,
    api,
    family: "dc",
    label: caseType ? "Case Types List (District Court)" : "Case Details by CNR (District Court)",
    url,
    plain,
    plain_complete: caseType,
    templates: { curl: `# plain string: ${plain}\ncurl -G '${url}' -H 'Authorization: Bearer <ACCESS_TOKEN>'`, note: "These do not run as they are." },
    fields: [
      caseType
        ? {
            ...field,
            name: "est_code",
            value: "ASKM01",
            source: "held",
            format: "6 characters, letters and digits (e.g. ASKM01)",
            meaning: "The establishment code, from the Court Complex API.",
            hint: "One of the District Court establishment codes ASLMS holds from the court-complex master.",
          }
        : {
            ...field,
            value: "",
            prefilled: false,
            source: "empty",
            hint: "ASLMS holds no District Court case yet: type a CNR.",
          },
    ],
    sample: caseType
      ? { available: true, label: "Establishment ASKM01", reason: null }
      : { available: false, label: null, reason: "No District Court case is held yet" },
    send: { available: false, reason: "Court calls are switched off on this server", cost: 1, next_allowed_at: null },
    last_send: null,
    latest_answer: null,
    doc: caseType
      ? { doc: "ecourts_spec", page: 85, section: "10.2 Case Type Master API", available: true }
      : { doc: "ecourts_spec", page: 14, section: "5.2 Search by CNR API", available: true },
  };
}

function napixConsole(api: string): S["ConsoleOut"] {
  const hc = hcConsole(api);
  return api.startsWith("dc_") ? dcConsole(api, hc) : hc;
}

function hcConsole(api: string): S["ConsoleOut"] {
  const url = `${NAPIX_URL}/hc-cnr-api/CNR`;
  const plain = `cino=${SYNTH_CNR}`;
  const structure: S["StructureOut"] = {
    paths: [
      { path: "cino", type: "string", count: 1 },
      { path: "case_no", type: "string", count: 1 },
      { path: "pet_name", type: "string", count: 1 },
      { path: "date_next_list", type: "string", count: 1 },
    ],
    total: 4,
    more: 0,
    depth_limited: false,
  };
  return {
    api,
    family: "hc",
    label: "Case Details by CNR",
    method: "GET",
    method_note: null,
    url,
    plain,
    plain_sha256: "a".repeat(64),
    plain_complete: true,
    no_input_note: null,
    envelope: [
      { name: "dept_id", shown: "AS…", note: "Department ID from .env (NAPIX_DEPT_ID), masked", length: null },
      { name: "request_str", shown: "encrypted, 44 characters, not shown", note: "AES-128-CBC of the plain string", length: 44 },
      { name: "request_token", shown: "f".repeat(64), note: "HMAC-SHA256 of the plain string", length: null },
      { name: "version", shown: "v1.0", note: "from NAPIX_VERSION", length: null },
    ],
    headers: [
      { name: "Authorization", shown: "Bearer ‹access token, not shown›" },
      { name: "Accept", shown: "application/json, application/pdf" },
    ],
    request_token: "f".repeat(64),
    templates: { curl: `# plain string: ${plain}\ncurl -G '${url}' -H 'Authorization: Bearer <ACCESS_TOKEN>'`, note: "These do not run as they are." },
    fields: [
      {
        name: "cino",
        value: SYNTH_CNR,
        prefilled: true,
        source: "held",
        editable: true,
        mandatory: true,
        required: true,
        format: "16 letters and digits",
        meaning: "The case's CNR.",
        hint: null,
      },
    ],
    sample: { available: true, label: `${STRESS.caseNo} (CNR ${SYNTH_CNR})`, reason: null },
    send: { available: false, reason: "Court calls are switched off on this server", cost: 1, next_allowed_at: null },
    last_send: {
      at: "2026-10-21T14:33:00+05:30",
      by: "person",
      recorded: true,
      edited: false,
      ok: true,
      answered: true,
      status: "ok",
      reason: "The court answered",
      method: "GET",
      url,
      plain,
      params_sha256: "a".repeat(64),
      http_status: 200,
      http_meaning: "Everything is normal",
      napix_status: null,
      napix_meaning: null,
      error_family: null,
      duration_ms: 800,
      attempts: 1,
      remaining: 800,
      rate_limit: { limit: 1000, remaining: 800 },
      window_reset_at: "2026-10-21T14:34:00+05:30",
      token_verified: true,
      summary: null,
      structure,
      inventory_diff: null,
      response_id: "0192a3b4-0000-7000-8000-0000000000r1",
      response_available: true,
      same_plain_as_form: true,
    },
    latest_answer: {
      at: "2026-10-21T14:33:00+05:30",
      by: "background",
      structure,
      inventory_diff: null,
      response_id: "0192a3b4-0000-7000-8000-0000000000r1",
      response_available: true,
      response_too_large: false,
    },
    doc: { doc: "hc_spec", page: 12, section: "6.1 Search by CNR API", available: true },
    full_answer_allowed: true,
    not_saved_note: "Shown, not saved to cases. Use Search to add a case.",
    full_answer_note: null,
  };
}

const REPORT_KEYS = ["pending-cases", "hearings-disposals", "pending-actions", "data-health"] as const;

function catalogue(): ReportCatalogue {
  const base = synth({ $ref: "#/components/schemas/ReportCatalogueOut" }) as ReportCatalogue;
  const item = base.reports[0]!;
  return {
    reports: REPORT_KEYS.map((key) => ({ ...item, key, title: key.replace(/-/g, " "), departments: key === "data-health" ? [] : ["EDU", "HEALTH"] })),
    departments: [
      { code: "EDU", name: "Department of School Education, Government of Assam, Dispur", is_active: true },
      { code: "HEALTH", name: "Health and Family Welfare", is_active: true },
    ],
  } as ReportCatalogue;
}

function report(key: string): Report {
  // design portal-names-and-labels, decisions 13 and 26: Title Case headers; the code column is for Excel only
  const columns = [
    { key: "case", label: "Case", kind: "text", screen: true },
    { key: "ref_no", label: "Reference", kind: "text", screen: true },
    { key: "petitioner", label: "Petitioner", kind: "text", screen: true },
    { key: "department_code", label: "Holding Department Code", kind: "text", screen: false },
    { key: "department", label: "Holding Department", kind: "text", screen: true },
    { key: "filed", label: "Filed", kind: "date", screen: true },
    { key: "next", label: "Next Hearing", kind: "date", screen: true },
    { key: "stage", label: "Stage", kind: "text", screen: true },
    { key: "held", label: "Cases Held", kind: "int", screen: true },
    { key: "pending", label: "Days Pending", kind: "days", screen: true },
  ];
  const row = (i: number) => ({
    case: i === 0 ? STRESS.caseNo : `WA/${55 + i}/2026`,
    ref_no: i === 0 ? SAMPLE.caseRef : `ASLMS/GHC/CASE/2026/00000${2 + i}`,
    petitioner: i === 0 ? STRESS.party : "RAM KUMAR DAS",
    department_code: "EDU",
    department: i === 0 ? STRESS.office : "Education",
    filed: "2025-01-10",
    next: "2026-10-23",
    stage: "Reply due",
    held: STRESS.count + i,
    pending: 400 + i,
  });
  return {
    key,
    title: key.replace(/-/g, " "),
    scope: "state",
    department_code: null,
    params: {},
    generated_at: "2026-10-21T05:30:00Z",
    generated_by: { name: "Anita Sharma Baruah", designation: STRESS.designation, office_code: "GOA", office_name: "Government of Assam" },
    as_of_note: "As it stands today.",
    sections: [
      { key: "main", title: "Pending cases by department", columns, rows: [row(0), row(1), row(2)], totals: { held: STRESS.count * 3 }, note: null, total_rows: 3, truncated: false },
    ],
  } as Report;
}

/**
 * The ten user types (decision 20's stress for the type x function matrix: one column per type, as in the database),
 * with the full names of design portal-ui-polish-2 (decision 7); the sample type carries an 80-character custom name
 * (Edit Name's limit), so badges, cards and the page title are measured at their longest.
 */
export const LONG_TYPE_NAME = "Department Officers for Litigation, Contempt Proceedings and Compliance Tracking";
const USER_TYPES: [string, string][] = [
  ["super_admin", "Super Administrator"],
  ["state_oversight", "State Oversight Officer"],
  ["dept_head", "Head of Department"],
  ["dept_admin", "Department Administrator"],
  ["dept_officer", LONG_TYPE_NAME],
  ["directorate_user", "Directorate Officer"],
  ["referral_reviewer", "Referral Reviewer"],
  ["standing_counsel", "Standing Counsel"],
  ["central_operator", "Central Operator"],
  ["auditor", "Auditor"],
];

function labels(): S["ReferenceLabelsOut"] {
  const base = synth({ $ref: "#/components/schemas/ReferenceLabelsOut" }) as S["ReferenceLabelsOut"];
  return {
    ...base,
    user_types: USER_TYPES.map(([code, label]) => ({ code, label, description: `${label}: functions by module`, assignable: code !== "super_admin" })),
    // design office-head-picker: the kinds New Office offers, so the Department head section can be drawn
    office_kinds: [
      { code: "state", label: "State" },
      { code: "department", label: "Department" },
      { code: "central", label: "Central Agency" },
      { code: "advocate_general", label: "Advocate General" },
      { code: "directorate", label: "Directorate" },
      { code: "unit", label: "Unit" },
    ],
  };
}

/**
 * The functions with their plain-language groups (design case-workspace-admin, decision 26), as `GET /admin/permissions`
 * answers: every function the API knows, grouped as the server's `PERMISSION_GROUPS` does, the retired requests
 * functions without a group; the first description is a long one (the stress row).
 */
const GROUPS: [string, string, RegExp][] = [
  ["people", "People and access", /^(users|access|offices)\.|^admin\.designations$/],
  ["cases", "Cases and ownership", /^cases\./],
  ["case_work", "Case Work", /^(custody|stages|notes|assistant)\./],
  ["documents", "Documents", /^documents\./],
  ["alerts", "Alerts", /^(alerts|next_dates)\./],
  ["reports", "Reports", /^(reports|dashboard|audit)\./],
  ["administration", "Administration", /^admin\./],
];

function permissions(): PermissionInfo[] {
  const counters = new Map<string, number>();
  return ALL_FUNCTIONS.map((code, i) => {
    const group = code.startsWith("requests.") ? null : (GROUPS.find(([, , re]) => re.test(code)) ?? null);
    const sort = group ? (counters.get(group[0]) ?? 0) + 1 : null;
    if (group) counters.set(group[0], sort!);
    const words = code.split(".")[1]!.replace(/_/g, " ");
    return {
      code,
      module: code.split(".")[0]!,
      label: words.charAt(0).toUpperCase() + words.slice(1),
      description: i === 0 ? "See the people of the offices you look after, with their posts, user types and sign-in state." : "Switch this on for the type.",
      is_active: group !== null,
      group: group ? group[0] : null,
      group_label: group ? group[1] : null,
      sort_in_group: sort,
    } as PermissionInfo;
  });
}

function accessMatrix(): Record<string, Record<string, boolean>> {
  const perms = permissions().filter((p) => p.is_active);
  return Object.fromEntries(
    USER_TYPES.map(([code], i) => [code, Object.fromEntries(perms.map((p, j) => [p.code, code === "super_admin" || (i + j) % 2 === 0]))]),
  );
}

/** The seed's defaults: the matrix with a few functions flipped, so "Changed from default" shows. */
function accessDefaults(): Record<string, Record<string, boolean>> {
  const m = accessMatrix();
  return Object.fromEntries(
    Object.entries(m).map(([role, row]) => [
      role,
      Object.fromEntries(Object.entries(row).map(([code, on], j) => [code, role !== "super_admin" && j % 7 === 0 ? !on : on])),
    ]),
  );
}

function accessOverview(): S["UserTypeCardOut"][] {
  const m = accessMatrix();
  const d = accessDefaults();
  return USER_TYPES.map(([code], i) => {
    const row = m[code]!;
    const codes = Object.keys(row);
    return {
      code,
      users: i === 4 ? STRESS.count : i + 1,
      functions_on: codes.filter((c) => row[c]).length,
      functions_total: codes.length,
      changed_from_default: codes.filter((c) => row[c] !== d[code]![c]).length,
    };
  });
}

/** The Users list with each status (design case-workspace-admin, decision 23): active, not signed in yet, off. */
function users(): UserOut[] {
  const base = (synthFor("/admin/users")!.body as UserOut[])[0]!;
  const membership = MEMBERSHIPS[0]!;
  const row = (i: number, extra: Partial<UserOut>): UserOut => ({
    ...base,
    id: i === 0 ? SAMPLE.userId : `0192a3b4-0000-7000-8000-00000000010${i}`,
    full_name: i === 0 ? "Anita Sharma Baruah" : `Rina Das ${i}`,
    email: `officer${i}@assam.gov.in`,
    memberships: i === 0 ? MEMBERSHIPS : [{ ...membership, id: `m-${i}`, role: "dept_officer", designation: "Section Officer" }],
    ...extra,
  });
  return [
    row(0, { is_active: true, last_login_at: "2026-10-21T05:30:00Z" }),
    row(1, { is_active: true, last_login_at: null }),
    row(2, { is_active: false, last_login_at: "2026-09-01T05:30:00Z" }),
    // design office-head-picker, decisions 15-17: a login with no office yet (the User Picker's No Office Yet option)
    row(3, { is_active: true, last_login_at: null, office: null, role: null, designation: null, memberships: [], full_name: "Rupam Jyoti Kalita" }),
  ];
}

/**
 * The Office Picker's offices (design portal-ui-polish-2, decisions 28-29): the tree to depth 3 with long names, and one
 * inactive office (shown with its badge where the purpose allows it).
 */
function officeChoices(url: URL): OfficeChoices {
  const purpose = (url.searchParams.get("purpose") ?? "users") as OfficeChoices["purpose"];
  const goa = "Government of Assam";
  const edu = "Department of School Education, Government of Assam, Dispur";
  const items: OfficeChoices["items"] = [
    { code: "GOA", name: goa, kind: "state", tier: "state", depth: 0, parent_code: null, ancestors: [], is_active: true },
    { code: "EDU", name: edu, kind: "department", tier: "department", depth: 1, parent_code: "GOA", ancestors: [goa], is_active: true },
    { code: "EDU-DSE", name: STRESS.office, kind: "directorate", tier: "directorate", depth: 2, parent_code: "EDU", ancestors: [goa, edu], is_active: true },
    {
      code: "EDU-DSE-LEGAL-CELL",
      name: "Legal Cell of the Directorate of Secondary Education, Kahilipara",
      kind: "unit",
      tier: "directorate",
      depth: 3,
      parent_code: "EDU-DSE",
      ancestors: [goa, edu, STRESS.office],
      is_active: true,
    },
    { code: "EDU-OLD", name: "Old Examination Cell (merged)", kind: "unit", tier: "directorate", depth: 2, parent_code: "EDU", ancestors: [goa, edu], is_active: false },
    { code: "HEALTH", name: "Health and Family Welfare", kind: "department", tier: "department", depth: 1, parent_code: "GOA", ancestors: [goa], is_active: true },
  ];
  return { purpose, items: items.filter((o) => o.is_active || purpose === "audit") };
}

/** The sample office's page (design office-head-picker-followups, decision 7): an inactive Department-tier office. */
function officeDetail(): OfficeDetail {
  const base = synth({ $ref: "#/components/schemas/OfficeDetailOut" }) as OfficeDetail;
  return { ...base, code: SAMPLE.officeCode, kind: "department", tier: "department", parent_code: "GOA", is_active: false };
}

/** A person with two active offices and one ended (decision 34), as `GET /admin/users/{id}/memberships` answers. */
function userMemberships(): MembershipOut[] {
  return [
    { ...MEMBERSHIPS[0]!, role: "dept_officer", valid_from: "2026-01-05" },
    { ...MEMBERSHIPS[1]!, valid_from: "2026-03-01" },
    {
      id: "0192a3b4-0000-7000-8000-0000000000m3",
      office: { code: "HEALTH", name: "Health and Family Welfare", kind: "department" },
      department_code: "HEALTH",
      designation: "Section Officer",
      role: "dept_officer",
      is_primary: false,
      is_active: false,
      valid_from: "2025-01-01",
      valid_to: "2025-12-31",
    },
  ];
}

/** One membership's functions with one function given and one taken (decision 35). */
function membershipFunctions(url: URL): S["MembershipFunctionsOut"] {
  const active = permissions().filter((p) => p.is_active).map((p) => p.code);
  const typeFns = active.filter((_, i) => i % 2 === 0);
  const given = active.find((c) => !typeFns.includes(c))!;
  const taken = typeFns[1]!;
  const at = (permission: Permission, effect: "grant" | "deny") => ({
    permission,
    effect,
    granted_by_user_id: null,
    is_active: true,
    reason: effect === "grant" ? "Covers the legal cell while the post is vacant" : null,
    valid_to: null,
  });
  return {
    membership_id: url.pathname.split("/").at(-2)!,
    role: "dept_officer",
    type_functions: typeFns,
    overrides: [at(given, "grant"), at(taken, "deny")],
    effective: [...typeFns.filter((c) => c !== taken), given],
  };
}

/**
 * One cause-list day (design portal-ui-polish-2, decisions 23-25): a held day with a bench of two lists (daily with its
 * PDF, supplementary without), a bench with the longest label and a court-wide file, so the date navigator, the More
 * Filters panel (two list types, three courts) and the View Cause List modal on `SAMPLE.benchId` are drawn. The
 * entries come from the synthetic answer.
 */
function causelistDay(url: URL): S["CauselistDayOut"] {
  const date = url.pathname.split("/").pop()!;
  const list = (id: string, list_type: string, has_pdf: boolean, entries: number): S["CauselistOut"] => ({
    id,
    list_type,
    list_type_text: list_type.toUpperCase(),
    label: null,
    napix_causelist_id: 11,
    source: "napix",
    entry_count: entries,
    entries_stored: entries,
    fetch_status: has_pdf ? "fetched" : "not_available",
    parse_status: "parsed",
    has_pdf,
    version: 1,
    superseded: false,
  });
  const benches: S["CauselistBenchOut"][] = [
    {
      bench_id: Number(SAMPLE.benchId),
      label: "HONOURABLE THE CHIEF JUSTICE, HONOURABLE MR. JUSTICE SOUMITRA SAIKIA",
      court_nos: ["1"],
      source: "napix",
      entries: 58,
      lists: [list(SAMPLE.causelistId, "daily", true, 51), list("0192a3b4-0000-7000-8000-0000000000c2", "supplementary", false, 7)],
    },
    {
      bench_id: 777,
      label: "HONOURABLE MRS. JUSTICE MALASRI NANDI",
      court_nos: ["3"],
      source: "napix",
      entries: STRESS.count,
      lists: [list("0192a3b4-0000-7000-8000-0000000000c3", "daily", true, 40)],
    },
    { bench_id: null, label: null, court_nos: ["5"], source: "ghc_website", entries: 2, lists: [list("0192a3b4-0000-7000-8000-0000000000c4", "daily", false, 2)] },
  ];
  return {
    date,
    state: "held",
    queue_status: "done",
    queue_finished_at: null,
    previous_date: "2026-10-22",
    next_date: "2026-10-26",
    totals: { benches: benches.length, lists: 4, entries: 58 + STRESS.count + 2 },
    benches,
  };
}

/** The person's latest audit entries (decision 36). */
function auditPage(): AuditPage {
  const base = synthFor("/audit")!.body as AuditPage;
  const row = base.items[0]!;
  const actions = ["ownership.claim", "custody.sent", "notes.added"];
  const items = actions.map((action, i) => ({ ...row, id: `0192a3b4-0000-7000-8000-00000000060${i}`, action }));
  return { ...base, items, next_cursor: null };
}

/**
 * One audit entry (design portal-screen-fixes-oversight, decision 9): a case note whose after values hold its `ref_no`,
 * so Record reads "Case Note ASLMS/EDU/NOTE/2026/000003" and the raw record id stays out of sight.
 */
function auditEntry(): S["AuditRowOut"] {
  const base = synthFor(`/audit/${SAMPLE.auditId}`)!.body as S["AuditRowOut"];
  return {
    ...base,
    id: SAMPLE.auditId,
    action: "notes.added",
    entity_type: "case_note",
    after: { ...(base.after ?? {}), ref_no: "ASLMS/EDU/NOTE/2026/000003" },
  };
}

/** Three codes seen in cause lists with no mapping (decision 42). */
function unmapped(): UnmappedCode[] {
  return [
    {
      code: "SC, SEBA, SECONDARY EDUCATION AND MADRASSA BOARD, ASSAM",
      entries: STRESS.count,
      last_listed: "2026-10-23",
      example_case_ref: SAMPLE.caseRef,
      // design portal-screen-fixes-oversight, decision 12: the example case shows its printed number
      example_case_no: STRESS.caseNo,
      // design partial-code-match (`partial_relation` in services/matching.py): the department's code `SC, SEBA` has
      // parts {SC, SEBA}, all inside the printed code's parts, so the printed code partly matches it as "contained"
      partial_matches: [{ code: "SC, SEBA", office_code: "EDU", relation: "contained" }],
    },
    { code: "SC, PWD", entries: 48, last_listed: "2026-10-20", example_case_ref: null, partial_matches: [] },
    { code: "GA, ASSAM", entries: 3, last_listed: "2026-09-30", example_case_ref: SAMPLE.caseRef, partial_matches: [] },
  ];
}

/**
 * Every unmapped code (design list-search, decisions 9-12 and 39): the three codes above, then 1,063 synthetic ones,
 * 1,066 in all, paged by 100 with the cursor as the index of the next page; `q` keeps the codes whose compact form
 * holds the compact query; `sort=code` orders them A to Z (Z to A with `dir=desc`).
 */
const UNMAPPED_ALL: UnmappedCode[] = [
  ...unmapped(),
  ...Array.from({ length: 1063 }, (_, i) => ({
    code: `SC, DEPT ${String(i + 1).padStart(4, "0")}`,
    entries: Math.max(1, 40 - Math.floor(i / 30)),
    last_listed: i % 9 === 0 ? null : "2026-10-15",
    example_case_ref: null,
    partial_matches: [],
  })),
];

function compactCode(text: string): string {
  return text.toUpperCase().replace(/[^0-9A-Z]/g, "");
}

function unmappedPage(url: URL): S["UnmappedCodePageOut"] {
  const q = compactCode(url.searchParams.get("q") ?? "");
  const kept = q ? UNMAPPED_ALL.filter((c) => compactCode(c.code).includes(q)) : UNMAPPED_ALL;
  const sort = url.searchParams.get("sort");
  const desc = url.searchParams.get("dir") === "desc";
  const ordered = sort === "code" ? [...kept].sort((a, b) => (a.code < b.code ? -1 : 1) * (desc ? -1 : 1)) : kept;
  const start = Number(url.searchParams.get("cursor") ?? 0) || 0;
  const limit = Number(url.searchParams.get("limit") ?? 100) || 100;
  return {
    items: ordered.slice(start, start + limit),
    total: UNMAPPED_ALL.length,
    matched: kept.length,
    next_cursor: start + limit < ordered.length ? String(start + limit) : null,
  };
}

/** The counsel codes with one rule carrying its own weight (decision 40). */
function counselCodes(): CounselCodeList {
  const base = synthFor("/admin/counsel-codes")!.body as CounselCodeList;
  const row = base.items[0]!;
  const items = [
    { ...row, weight_override: 0.7, effective_weight: 0.7 },
    { ...row, id: "0192a3b4-0000-7000-8000-000000000701", code: "SC, HEALTH", weight_override: null },
  ];
  return { ...base, items, total: items.length };
}

/**
 * With Me and the tracker's Department list (design case-workspace-admin, decision 19): one row per lead badge, and
 * (design case-inbox-simplify, decision 5) a disposed case still with me, read "Disposed" in the Next Hearing column.
 */
function held(): HeldList {
  const base = synthFor("/custody/held")!.body as HeldList;
  const first = base.items[0]!;
  const card = first.card!;
  const recent = new Date(fixtureNow() - 2 * 3600 * 1000).toISOString();
  // design portal-screen-fixes-work, decision 5: an overdue card with a due date in the past and one due soon
  const variants: Partial<NonNullable<typeof card>>[] = [
    { overdue: true, overdue_days: 12, due_soon: false, due_date: istDayPlus(-12) },
    { overdue: false, overdue_days: 0, due_soon: true, due_date: istDayPlus(1) },
    { overdue: false, overdue_days: 0, due_soon: false, since: recent },
    { overdue: false, overdue_days: 0, due_soon: false, due_date: null },
  ];
  const items = variants.map((v, i) => {
    const item = base.items[i % base.items.length]!;
    return {
      ...item,
      case: {
        ...item.case,
        id: `0192a3b4-0000-7000-8000-00000000020${i}`,
        status: i === variants.length - 1 ? "disposed" : "pending",
        closed: false,
      },
      card: { ...card, ...v, closed: false },
    };
  });
  return { ...base, items, total: items.length };
}

/**
 * Working on (design case-inbox-merge, decision 8): one row per lead badge on a case with me (Overdue, Due soon, New),
 * then a case allotted to me but with someone else (no badge, "—" for action, due and From). The Next Hearing column
 * draws every band (design next-hearing-highlight): today, tomorrow, in 3 days and in 20 days on those four rows, then
 * three cases allotted to me with no custody: a date 5 days past, no date, and a disposed case; then (design
 * next-date-direct, decisions 5 and 8) a date counted from an order ("Around") and a court date whose order differs
 * ("Order Differs").
 */
function courtNext(date: string | null): S["NextHearingOut"] | null {
  if (!date) return null;
  return { date, basis: "court", approximate: false, basis_words: null, order: null, rule: null, differs: null, corrected: false };
}

const ORDER_REF = { id: "0192a3b4-0000-7000-8000-000000000901", order_no: "4", order_date: "2026-10-12", document_id: null };

/** The Reason badges of My Cases (design case-inbox-simplify, decision 4), one set per row of `working()`. */
const MINE_REASONS: string[][] = [
  ["allotted", "file"],
  ["file"],
  ["claimed", "file"],
  ["allotted"],
  ["claimed"],
  ["allotted", "claimed"],
  ["allotted", "claimed", "file"],
  ["claimed"],
  ["allotted"],
];

/**
 * My Cases (`view=all`, design case-inbox-simplify, decision 4): the rows of `working()` with every reason, one row with
 * two badges and one with three, active first and the disposed case last, as the API orders them; every band of the
 * Next Hearing column shows.
 */
function mineAll(closure: string | null = null): MyCaseList {
  const base = working();
  if (closure === "closed") {
    // design close-case, decision 16: closed cases, newest closure first, no one holding them
    const items = base.items.slice(0, 3).map((row, i) => ({
      ...row,
      reasons: i === 0 ? ["claimed"] : ["allotted"],
      custody: null,
      case: { ...row.case, status: "disposed", closed: true, next_hearing: null },
    }));
    return { ...base, items, total: items.length };
  }
  const items = base.items.map((row, i) => ({ ...row, reasons: MINE_REASONS[i % MINE_REASONS.length]! }));
  const ordered = [...items.filter((r) => r.case.status !== "disposed"), ...items.filter((r) => r.case.status === "disposed")];
  return { ...base, items: ordered, total: ordered.length };
}

/**
 * The Department tab (`/inbox/claimed?case_state=all`, design case-inbox-simplify, decisions 9 and 13): two active cases,
 * one of them overdue with another office, then a disposed case.
 */
function claimed(url: URL): OwnershipList {
  const base = synthFor("/inbox/claimed")!.body as OwnershipList;
  const row = base.items[0]!;
  const both = url.searchParams.get("case_state") === "all";
  const custody = row.custody ? { ...row.custody } : null;
  if (url.searchParams.get("closure") === "closed") {
    // design close-case, decision 17: the department's closed cases, resting at its office
    const closedRows: OwnershipList["items"] = [0, 1].map((i) => ({
      ...row,
      id: `0192a3b4-0000-7000-8000-000000000b0${i}`,
      case: { ...row.case, id: `0192a3b4-0000-7000-8000-000000000b1${i}`, status: "disposed", closed: true, next_hearing: null },
      custody: custody ? { ...custody, with_me: false, holder_user: null, pending_action: "none", pending_action_label: "No action pending", due_date: null, overdue: false, overdue_days: 0 } : null,
    }));
    return { ...base, items: closedRows, total: closedRows.length };
  }
  const rows: OwnershipList["items"] = [
    { ...row, id: "0192a3b4-0000-7000-8000-000000000a01", case: { ...row.case, id: "0192a3b4-0000-7000-8000-000000000a11", status: "pending", next_hearing: courtNext(istDayPlus(2)) } },
    {
      ...row,
      id: "0192a3b4-0000-7000-8000-000000000a02",
      case: { ...row.case, id: "0192a3b4-0000-7000-8000-000000000a12", status: "pending", next_hearing: courtNext(istDayPlus(9)) },
      custody: custody ? { ...custody, with_me: false, overdue: true, overdue_days: 6, due_date: istDayPlus(-6), holder_office: { code: "HEALTH", name: "Health" } } : null,
    },
  ];
  if (both) {
    rows.push({
      ...row,
      id: "0192a3b4-0000-7000-8000-000000000a03",
      case: { ...row.case, id: "0192a3b4-0000-7000-8000-000000000a13", status: "disposed", next_hearing: courtNext(istDayPlus(1)) },
    });
  }
  return { ...base, items: rows, total: rows.length };
}

function working(): MyCaseList {
  const base = synthFor("/inbox/mine")!.body as MyCaseList;
  const first = base.items[0]!;
  const recent = new Date(fixtureNow() - 2 * 3600 * 1000).toISOString();
  const brief: CustodyBrief = {
    holder_office: { code: "EDU-DSE", name: STRESS.office },
    holder_user: { full_name: "Anita Sharma Baruah", designation: STRESS.designation },
    with_me: true,
    pending_action: "parawise_comments",
    pending_action_label: "Parawise comments",
    since: "2026-10-01T05:30:00Z",
    due_date: "2026-10-12",
    overdue: false,
    overdue_days: 0,
    due_soon: false,
    sent_by: { name: "Rina Das", designation: "Joint Secretary", office_code: "EDU" },
  };
  const variants: Partial<CustodyBrief>[] = [
    { overdue: true, overdue_days: 12 },
    { due_date: "2099-01-01", due_soon: true },
    { due_date: null, since: recent },
    { with_me: false, holder_user: { full_name: "Rina Das 1", designation: "Section Officer" }, overdue: true, overdue_days: 3 },
  ];
  const dates = [0, 1, 3, 20];
  const items: MyCaseList["items"] = variants.map((v, i) => ({
    ...first,
    case: { ...first.case, id: `0192a3b4-0000-7000-8000-00000000050${i}`, status: "pending", next_hearing: courtNext(istDayPlus(dates[i]!)) },
    reasons: v.with_me === false ? ["allotted"] : ["allotted", "file"],
    custody: { ...brief, ...v },
  }));
  const bare: [string | null, string][] = [
    [istDayPlus(-5), "pending"],
    [null, "pending"],
    [istDayPlus(1), "disposed"],
  ];
  bare.forEach(([date, status], i) => {
    items.push({
      ...first,
      case: { ...first.case, id: `0192a3b4-0000-7000-8000-00000000050${4 + i}`, status, next_hearing: courtNext(date) },
      reasons: ["allotted"],
      custody: null,
    });
  });
  const extra: S["NextHearingOut"][] = [
    {
      date: istDayPlus(9),
      basis: "around",
      approximate: true,
      basis_words: "after 3 weeks",
      order: ORDER_REF,
      rule: "list_after_period",
      differs: null,
      corrected: false,
    },
    { ...courtNext(istDayPlus(12))!, differs: { date: istDayPlus(10), order: ORDER_REF } },
  ];
  extra.forEach((next, i) => {
    items.push({
      ...first,
      case: { ...first.case, id: `0192a3b4-0000-7000-8000-00000000060${i}`, status: "pending", next_hearing: next },
      reasons: ["allotted"],
      custody: null,
    });
  });
  return { ...base, items, total: items.length };
}

/**
 * Sent by me (decision 20): the current leg, a past leg (muted) and a case the sender can no longer open. With
 * `still_out` (design case-inbox-simplify, decision 6) only current sends on visible cases, overdue first.
 */
function sent(url: URL): SentList {
  const base = synthFor("/custody/sent")!.body as SentList;
  const item = base.items[0]!;
  if (url.searchParams.get("still_out") === "true") {
    const dues = [istDayPlus(-4), istDayPlus(1), null];
    const items = dues.map((due, i) => ({
      ...item,
      visible: true,
      current: true,
      leg: { ...item.leg, reason: "sent", reason_label: "Sent", due_date: due },
      case: { ...item.case, id: `0192a3b4-0000-7000-8000-00000000031${i}` },
    }));
    return { ...base, items, total: items.length };
  }
  const rows: Partial<typeof item>[] = [
    { visible: true, current: true },
    { visible: true, current: false, leg: { ...item.leg, reason: "recalled", reason_label: "Recalled" } },
    { visible: false, current: null },
  ];
  const items = rows.map((r, i) => ({ ...item, ...r, case: { ...item.case, id: `0192a3b4-0000-7000-8000-00000000030${i}` } }));
  return { ...base, items, total: items.length };
}

/** The journey and the remarks history (decisions 14 and 15): five movements, newest first, with remarks shown. */
function custodyHistory(url: URL): CustodyHistory {
  const base = synthFor(url.pathname.replace(/^\/api\/backend/, ""))!.body as CustodyHistory;
  const leg = base.legs[0]!;
  const reasons: [string, string][] = [
    ["sent", "Sent"],
    ["recalled", "Recalled"],
    ["sent", "Sent"],
    ["allotted", "Assigned"],
    ["claimed", "Claimed"],
  ];
  const legs: CustodyLeg[] = reasons.map(([reason, label], i) => ({
    ...leg,
    seq_no: 5 - i,
    reason,
    reason_label: label,
    remark: i === 0 ? `${STRESS.sentence}\n${STRESS.sentence}\n${STRESS.sentence}` : i === 3 ? null : "Seen; put up with the counsel's opinion.",
    started_at: new Date(Date.UTC(2026, 9, 21 - i * 3, 5, 30)).toISOString().replace(".000Z", "Z"),
  }));
  const limit = Number(url.searchParams.get("limit") ?? 50);
  return { ...base, legs: url.searchParams.get("order") === "desc" ? legs.slice(0, limit) : [...legs].reverse().slice(0, limit), total: legs.length, remarks_shown: true };
}

/** The notes trail with a correction and the note it corrects (decision 15). */
function notes(): NoteList {
  const base = synthFor("/cases/x/notes")!.body as NoteList;
  const n = base.items[0]!;
  const ref = (seq: number) => `ASLMS/EDU/NOTE/2026/00000${seq}`;
  const note = (seq: number, extra: Partial<Note>): Note => ({ ...n, id: `0192a3b4-0000-7000-8000-00000000040${seq}`, seq_no: seq, ref_no: ref(seq), draft: false, ...extra });
  const items = [
    // design portal-screen-fixes-work, decision 14: a correction is named by its date
    note(1, {
      body: STRESS.sentence,
      created_at: "2026-10-20T11:00:00Z",
      superseded_by: { ref_no: ref(3), seq_no: 3, created_at: "2026-10-21T05:30:00Z" },
      supersedes: null,
    }),
    note(2, { body: "Seen; put up with the counsel's opinion.", supersedes: null, superseded_by: null }),
    note(3, {
      body: `${STRESS.sentence} (corrected)`,
      created_at: "2026-10-21T05:30:00Z",
      supersedes: { ref_no: ref(1), seq_no: 1, created_at: "2026-10-20T11:00:00Z" },
      superseded_by: null,
    }),
  ];
  return { ...base, items, total: items.length };
}

/**
 * The unclaimed pool (design portal-screen-fixes-work, decision 20): a best score in the strong band, one below the
 * possible band (name and plain score, no badge), and a case with no score.
 */
function pool(): S["PoolListOut"] {
  const base = synthFor("/inbox/pool")!.body as S["PoolListOut"];
  const first = base.items[0]!;
  const rows: Partial<S["PoolCaseOut"]>[] = [
    { best_score: 0.912, best_office_code: "EDU", best_band: "high" },
    { best_score: 0.312, best_office_code: "HEALTH", best_band: null },
    { best_score: null, best_office_code: null, best_band: null },
  ];
  const items = rows.map((r, i) => ({ ...first, ...r, case: { ...first.case, id: `0192a3b4-0000-7000-8000-00000000050${i}` } }));
  return { ...base, items, total: items.length };
}

/** The alerts list (design portal-screen-fixes-work, decision 19): the title's summary, the case once as the link. */
function alertsList(): AlertList {
  const base = synthFor("/alerts")!.body as AlertList;
  const first = base.items[0]!;
  const caseNo = first.case?.case_no_text ?? STRESS.caseNo;
  const items = [
    { ...first, kind: "hearing_due", title: `Hearing in three days: ${caseNo}`, summary: "Hearing in three days", case_visible: true, read_at: null },
    { ...first, id: "0192a3b4-0000-7000-8000-000000000611", kind: "admin_ticket", case: null, ticket_ref: SAMPLE.ticketRef, request_ref: null, title: "Head change requested", summary: "Head change requested" },
    // design general-requests, decision 18: a case-less alert that links to its request
    requestAlert(first),
  ].map((a, i) => (i === 0 ? { ...a, request_ref: null, ticket_ref: null } : a));
  return { ...base, items, total: items.length };
}

/** Next Dates to Enter (design portal-screen-fixes-work, decision 18): one answer-by date passed, one still ahead. */
function nextDatesReview(): S["NextDateReviewListOut"] {
  const base = synthFor("/next-dates/review")!.body as S["NextDateReviewListOut"];
  const first = base.items[0]!;
  const items = [
    { ...first, kind: "enter" as const, act_by: istDayPlus(-18) },
    { ...first, kind: "enter" as const, id: "0192a3b4-0000-7000-8000-000000000621", act_by: istDayPlus(2) },
  ];
  return { ...base, items, total: items.length };
}

/** A documents page of court orders with no uploader (design portal-screen-fixes-work, decision 15): no Uploaded By. */
function documentsPage(url: URL): S["DocumentListOut"] {
  const base = synthFor("/cases/x/documents")!.body as S["DocumentListOut"];
  const first = base.items[0]!;
  if (url.searchParams.get("group") !== "court_record") return base;
  const items = [0, 1].map((i) => ({
    ...first,
    id: `0192a3b4-0000-7000-8000-00000000063${i}`,
    doc_group: "court_record",
    uploaded_by: null,
    office: null,
    page_count: 2,
  }));
  return { ...base, items, total: items.length };
}

/** Lists seen empty, so the empty states are checked too (decision 20). */
function emptyList<T extends { items: unknown[]; total?: number }>(schema: string): T {
  const base = synth({ $ref: `#/components/schemas/${schema}` }) as T;
  return { ...base, items: [], total: 0 } as T;
}

/**
 * A conversation's thread (design assistant-ollama, decision 8): each citation's `label` is its source number, `S1`,
 * `S2`, …, which the source list shows in its number badge; the synthetic sentence there made the badge 176 px wide.
 * Design assistant-polish, decisions 15 and 16: a local-model answer whose text holds its `[S#]` markers (each a button
 * opening its source), then a quick fact from the case record (engine `case_record`, one Case Details source `S1`).
 */
function assistantThread(): AssistantThread {
  const base = synthFor("/assistant/conversations/x")!.body as AssistantThread;
  // design assistant-ollama-work: the synthesiser fills every optional field, `work` included, which would make each
  // court answer a My Work answer; a court answer and its sources carry none, as the server sends them
  const labelled = base.messages.map((m) => ({
    ...m,
    work: null,
    suggest_work: false,
    citations: m.citations.map((c, i) => ({ ...c, label: `S${i + 1}`, work: null })),
  }));
  const asked = labelled.find((m) => m.role === "user") ?? labelled[0]!;
  const said = labelled.find((m) => m.role === "assistant") ?? labelled[0]!;
  const cites = said.citations.length ? said.citations : (labelled.find((m) => m.citations.length)?.citations ?? []);
  const local = {
    ...said,
    id: `${said.id.slice(0, -2)}a1`,
    role: "assistant" as const,
    mode: "ollama" as const,
    outcome: "answered" as const,
    error: null,
    hidden_reason: null,
    engine: { kind: "ollama" as const, model: "qwen3.5:4b" },
    checks: { invalid_markers: 0, cut_short: false },
    content: `${STRESS.sentence} [S1]. The respondents were given four weeks to file the affidavit [S2].`,
    citations: cites.map((c, i) => ({ ...c, label: `S${i + 1}`, cited: i < 2, available: true })),
  };
  const details = cites[0]
    ? {
        ...cites[0],
        source_kind: "case_details" as const,
        label: "S1",
        cited: true,
        available: true,
        passage: null,
        page: null,
        context: "Case number: WP(C)/12345/2025; Status: pending\nNext date (court): 23 Oct 2026",
      }
    : null;
  const fact = {
    ...local,
    id: `${said.id.slice(0, -2)}a2`,
    engine: { kind: "case_record" as const, model: null },
    checks: null,
    content: `${STRESS.party} [S1].`,
    citations: details ? [details] : [],
  };
  return {
    ...base,
    messages: [
      { ...asked, id: `${asked.id.slice(0, -2)}q1`, role: "user" as const, citations: [] },
      { ...local, reply_to_id: `${asked.id.slice(0, -2)}q1` },
      { ...asked, id: `${asked.id.slice(0, -2)}q2`, role: "user" as const, citations: [], content: "Who are the parties?" },
      { ...fact, reply_to_id: `${asked.id.slice(0, -2)}q2` },
    ],
  };
}

/** The My Work conversation of the Assistant page (design assistant-ollama-work, "Tests"): its id names its thread. */
const WORK_CONVERSATION = "01a1d953-0000-7000-8000-00000000a0a1";

const WORK_QUESTIONS = [
  ["pending_actions", "Pending Actions With Me", "Which of my cases has a pending action due this week?"],
  ["cases_with_me", "Files With Me", "Which case files are with me?"],
  ["sent_by_me", "Files I Sent or Recalled", "Cases I sent in the last 7 days"],
  ["my_hearings", "Hearings of My Cases", "My hearings next week"],
  ["listed_tomorrow", "My Cases Listed Tomorrow", "Which of my cases are listed tomorrow?"],
  ["my_due_dates", "My Due Dates", "What are my due dates this week?"],
  ["unread_alerts", "My Unread Alerts", "Do I have unread alerts?"],
  ["new_orders", "New Orders in My Cases", "Any new orders in my cases this week?"],
  ["needs_attention", "What Needs My Attention", "What needs my attention today?"],
  ["claimed_by_me", "Cases I Claimed", "How many cases were claimed by me?"],
  ["department_claimed", "Cases My Department Claimed", "How many cases has my department claimed in the last 30 days?"],
  ["awaiting_claim", "Cases Waiting to Be Claimed", "Which cases are waiting to be claimed?"],
].map(([key, label, example]) => ({ key: key!, label: label!, example: example! }));

/** The conversation lists by tab: the My Work tab's one conversation opens the work thread. */
function assistantConversations(url: URL): unknown {
  const base = synthFor("/assistant/conversations")!.body as S["AssistantConversationListOut"];
  if (url.searchParams.get("scope") !== "my_work") return base;
  const first = base.items[0];
  if (!first) return base;
  return { total: 1, items: [{ ...first, id: WORK_CONVERSATION, scope: "my_work", case: null, title: "How many cases were claimed by me?" }] };
}

/**
 * A My Work thread (design assistant-ollama-work, decisions 4, 9 and 10): the question, then the server's answer with
 * the count first and its rows (long case numbers and office names), one row whose case the reader can no longer open.
 */
function workThread(): AssistantThread {
  const base = synthFor("/assistant/conversations/x")!.body as AssistantThread;
  const asked = base.messages.find((m) => m.role === "user") ?? base.messages[0]!;
  const said = base.messages.find((m) => m.role === "assistant") ?? base.messages[0]!;
  const cite = said.citations[0] ?? asked.citations[0];
  const row = (i: number, extra: Record<string, unknown> = {}) => ({
    ...(cite as object),
    document_id: null,
    order_id: null,
    source_kind: "work_row" as const,
    doc_type_label: null,
    doc_date: null,
    order_no: null,
    page: null,
    passage: null,
    related: false,
    available: true,
    unavailable_reason: null,
    label: `S${i}`,
    cited: true,
    context: null,
    note: null,
    internal: false,
    what: null,
    visibility: null,
    case: { id: SAMPLE.caseRefPath, case_no_text: STRESS.caseNo, cnr: "ASHC010012342025", visible: true },
    open: { kind: "case_tab" as const, href: `/cases/${SAMPLE.caseRefPath}` },
    work: {
      list_label: "Case Inbox · Department",
      as_of: "2026-11-14T05:00:00Z",
      fields: {
        case_no: STRESS.caseNo,
        claimed_on: "2026-11-10",
        department: "EDU",
        role: "Primary",
        assigned_to: { unit: STRESS.office, officer: "Ramesh Chandra Baruah" },
        status: "pending",
      },
    },
    ...extra,
  });
  const answer = {
    ...said,
    id: `${said.id.slice(0, -2)}w1`,
    role: "assistant" as const,
    mode: "ollama" as const,
    outcome: "answered" as const,
    error: null,
    hidden_reason: null,
    engine: null,
    checks: null,
    internal_used: false,
    suggest_internal: false,
    suggest_work: false,
    reply_to_id: `${asked.id.slice(0, -2)}w0`,
    content:
      "Education claimed 3 cases that you can see in the last 30 days.\nShowing all 3.",
    citations: [
      row(1),
      row(2, { case: { id: SAMPLE.caseRefPath, case_no_text: "WA/55/2026", cnr: "ASHC010000552026", visible: true } }),
      row(3, {
        available: false,
        unavailable_reason: "A case you can no longer open",
        case: { id: null, case_no_text: null, cnr: null, visible: false },
        open: null,
        work: { list_label: "Case Inbox · Department", as_of: "2026-11-14T05:00:00Z", fields: {} },
      }),
    ],
    work: {
      question: "department_claimed",
      label: "Cases My Department Claimed",
      chosen_by: "model" as const,
      total: 3,
      shown: 3,
      list_label: "Case Inbox · Department",
      full_list_href: "/inbox/department?department=EDU",
      scan_capped: false,
    },
  };
  return {
    ...base,
    conversation: { ...base.conversation, id: WORK_CONVERSATION, scope: "my_work", case: null },
    messages: [
      { ...asked, id: `${asked.id.slice(0, -2)}w0`, role: "user" as const, citations: [], content: "How many cases has my department claimed this month?" },
      answer,
    ],
  } as AssistantThread;
}

/**
 * Problems and Fixes' Data Gaps (design data-collection-redesign, decision 45): the answer follows `kind`, a case or an
 * order page, as the API's does (the synthetic answer of the union would give case rows to the orders table).
 */
function dataGaps(url: URL): unknown {
  const asked = url.searchParams.get("kind");
  const kind = asked === "orders" || asked === "order_checks" ? asked : "cases";
  const base = synthFor("/admin/data-load/gaps")!.body as S["DataGapsOut"];
  const schema = kind === "orders" ? "GapOrderOut" : kind === "order_checks" ? "GapOrderCheckOut" : "GapCaseOut";
  const items = [0, 1].map((i) => synth({ $ref: `#/components/schemas/${schema}` }, "", "", i));
  // design order-sections, decision 21: the Order Reading Checks with their counts by check
  if (kind === "order_checks") {
    const checks = [
      { ...(items[0] as S["GapOrderCheckOut"]), checks: ["cnr_differs"], flags: ["no_date"] },
      { ...(items[1] as S["GapOrderCheckOut"]), checks: ["common_order"], flags: [] },
    ];
    return { ...base, kind, total: checks.length, counts: { cnr_differs: 1, common_order: 1, no_date: 1 }, items: checks };
  }
  const counts =
    kind === "orders" ? { not_available: 1, failed: 1 } : { being_fetched: 1, not_found: 0, failed: 0, not_queued: 1 };
  return { ...base, kind, total: items.length, counts, items };
}

/** The Orders tab's two readings (design order-sections, decision 19): an interim order and a judgment; and an order
 * whose text could not be taken from its PDF (design order-sections-review-advisories, decision 15). */
const ORDER_INTERIM = "0192a3b4-0000-7000-8000-0000000006s1";
const ORDER_JUDGMENT = "0192a3b4-0000-7000-8000-0000000006s2";
const ORDER_TEXT_FAILED = "0192a3b4-0000-7000-8000-0000000006s3";
const READ_BRIEF = {
  layout: "template" as const,
  form: "interim" as const,
  procedural: true,
  registrar: false,
  outcome: null,
  body_chars: 180,
  parts: [] as string[],
  has_compliance_directions: false,
  common_order: false,
  printed_case_no: null,
};

function caseOrders(): S["OrderListOut"] {
  const base = synthFor("/cases/x/orders")!.body as S["OrderListOut"];
  const first = base.items[0]!;
  const stored = { download_status: "stored", text_status: "extracted", document_id: "0192a3b4-0000-7000-8000-0000000006d1" };
  const items = [
    {
      ...first,
      ...stored,
      id: ORDER_INTERIM,
      kind: "interim",
      next_date_phrase: "List this matter on 04.03.2026.",
      reading: READ_BRIEF,
      reading_state: "read" as const,
    },
    {
      ...first,
      ...stored,
      id: ORDER_JUDGMENT,
      kind: "judgment",
      order_details: "JUDGEMENT",
      next_date_phrase: null,
      reading: {
        ...READ_BRIEF,
        form: "judgment" as const,
        procedural: false,
        outcome: "partly_allowed" as const,
        parts: ["opening", "facts", "petitioner_submissions", "respondent_submissions", "reasoning", "conclusion"],
        has_compliance_directions: true,
      },
      reading_state: "read" as const,
    },
    {
      ...first,
      ...stored,
      id: ORDER_TEXT_FAILED,
      kind: "interim",
      text_status: "failed",
      next_date_phrase: "List after two weeks.",
      reading: null,
      reading_state: "text_failed" as const,
    },
  ];
  return { ...base, items, total: items.length };
}

function orderSections(url: URL): S["OrderSectionsOut"] {
  const made = {
    document_id: "0192a3b4-0000-7000-8000-0000000006d1",
    pdf_sha256: "a".repeat(64),
    parser_version: 1,
    parsed_at: "2026-11-15T10:00:00+05:30",
  };
  const common = { heading: "ORDER", oral: false, cav: false, printed_date: "2026-01-28", author: null, neutral_citation: null, flags: [], common_order: null, made_from: made };
  if (!url.pathname.includes(ORDER_JUDGMENT)) {
    const first = "Heard Mr. Advocate A, learned counsel for the petitioner. Also heard the learned Standing Counsel.";
    const second = "Issue notice. List this matter on 04.03.2026.";
    const body = `${first}\n\n${second}`;
    const mark = body.indexOf("List this matter");
    return {
      ...common,
      order_id: ORDER_INTERIM,
      layout: "template",
      form: "interim",
      registrar: false,
      procedural: true,
      outcome: null,
      body_text: body,
      paragraphs: [
        { label: null, page: 2, part: "body", txt: [0, first.length] },
        { label: null, page: 2, part: "body", txt: [first.length + 2, body.length] },
      ],
      parts: [],
      directions: [],
      acts: [],
      judgments: [],
      next_date: { txt: [mark, body.length - 1], phrase: "List this matter on 04.03.2026." },
    };
  }
  const paras = [
    "1. Heard Mr. Advocate K, learned Standing Counsel for the appellants and Mr. Advocate J for the respondent.",
    "2. The facts of the case, in brief, are that the respondent was appointed in 2009 and denied the revised pay under Section 3 of the Assam Services (Pay) Act, 2017.",
    "3. Learned counsel for the appellants submits that the claim is barred, relying on State of Assam v. Party K reported in (2015) 4 SCC 123.",
    "4. Learned Standing Counsel for the respondents submits that the claim is covered by Article 14 of the Constitution of India.",
    "5. We have considered the submissions and perused the record. ".repeat(12).trim(),
    "6. In view of the above, the appeal is partly allowed. The State appellants are directed to release the arrears of the revised pay to the respondent within 3 (three) months from the date of this order.",
  ];
  const parts = ["opening", "facts", "petitioner_submissions", "respondent_submissions", "reasoning", "conclusion"];
  let at = 0;
  const spans = paras.map((p) => {
    const span = [at, at + p.length];
    at += p.length + 2;
    return span;
  });
  const body = paras.join("\n\n");
  const last = spans[5]!;
  const said = "In view of the above, the appeal is partly allowed.";
  const outcome = body.indexOf(said);
  const direction = body.indexOf("The State appellants are directed");
  const pageOf = (i: number) => (i < 3 ? 2 : i < 5 ? 3 : 4);
  return {
    ...common,
    order_id: ORDER_JUDGMENT,
    heading: "JUDGMENT & ORDER",
    cav: true,
    layout: "template",
    form: "judgment",
    registrar: false,
    procedural: false,
    outcome: { value: "partly_allowed", text: said, page: 4, txt: [outcome, outcome + said.length] },
    body_text: body,
    paragraphs: paras.map((_, i) => ({ label: `${i + 1}.`, page: pageOf(i), part: parts[i]!, txt: spans[i]! })),
    parts: parts.map((part, i) => ({ part, page: pageOf(i), txt: spans[i]! })),
    directions: [
      {
        kind: "compliance",
        text: body.slice(direction, last[1]),
        addressee: "The State appellants",
        period: { n: 3, unit: "months", from: "order_date", phrase: "within 3 (three) months from the date of this order" },
        due_on: "2026-04-28",
        page: 4,
        txt: [direction, last[1]!],
      },
    ],
    acts: [
      { act: "Assam Services (Pay) Act, 2017", provisions: ["3"], kind: "section", count: 1, page: 2, txt: spans[1]! },
      { act: "Constitution of India", provisions: ["14"], kind: "article", count: 1, page: 3, txt: spans[3]! },
    ],
    judgments: [
      { citation: "(2015) 4 SCC 123", reporter: "SCC", year: 2015, case_name: "State of Assam v. Party K", count: 1, page: 2, txt: spans[2]! },
    ],
    next_date: { txt: null, phrase: null },
  };
}

/**
 * Collect Now's requests (design data-collection-redesign, round 3, decisions 25 and 30-32): a bulk request using the
 * whole allowance (Stop and its dialog), a one-case request still collecting (the progress panel) and a finished one
 * (the result), each read through Show Items' `GET /admin/data-load/requests/{id}`.
 */
const COLLECT_STATES = { waiting: 0, waiting_retry: 0, fetching: 0, done: 0, not_found: 0, failed: 0 };
const COLLECT_CASE = { id: "0192a3b4-0000-7000-8000-0000000000c1", ref_no: SAMPLE.caseRef, cnr: "GAHC010129772026", case_no_text: STRESS.caseNo };

function collectSummary(id: string, over: Partial<S["CollectRequestSummaryOut"]>): S["CollectRequestSummaryOut"] {
  return {
    request_id: id,
    action: "data_load.collect_requested",
    kind: "cases",
    bulk: false,
    asked_by: "Anita Sharma Baruah",
    asked_by_office: "GOA",
    asked_at: `${istDayPlus(0)}T10:05:00+05:30`,
    date: null,
    scope: null,
    cases: 1,
    ref: null,
    priority: 3,
    counts: { ...COLLECT_STATES },
    by_kind: {},
    total: 0,
    finished: false,
    stopped: false,
    stopped_at: null,
    stopped_by: null,
    using_everything: false,
    retry_at: null,
    eta_seconds: null,
    expected_end: null,
    ...over,
  };
}

const COLLECT_REQUESTS: S["CollectRequestSummaryOut"][] = [
  collectSummary("collect-bulk", {
    kind: "day",
    bulk: true,
    date: istDayPlus(-1),
    cases: STRESS.count,
    priority: 5,
    using_everything: true,
    expected_end: `${istDayPlus(0)}T17:20:00+05:30`,
    counts: { ...COLLECT_STATES, done: 40_000, fetching: 1, waiting: 83_000, waiting_retry: 400, failed: 55 },
    total: STRESS.count,
  }),
  collectSummary("collect-one", {
    counts: { ...COLLECT_STATES, done: 13, fetching: 1, waiting: 27 },
    by_kind: { dossier: { ...COLLECT_STATES, done: 1 }, order_pdf: { ...COLLECT_STATES, done: 12, fetching: 1, waiting: 27 } },
    total: 41,
    eta_seconds: 130,
  }),
  collectSummary("collect-done", {
    finished: true,
    counts: { ...COLLECT_STATES, done: 40, not_found: 1, waiting_retry: 1 },
    by_kind: { dossier: { ...COLLECT_STATES, done: 1 }, order_pdf: { ...COLLECT_STATES, done: 39, not_found: 1, waiting_retry: 1 } },
    total: 42,
    retry_at: `${istDayPlus(0)}T16:40:00+05:30`,
  }),
];

function collectRequests(): S["CollectRequestsOut"] {
  return {
    as_of: `${istDayPlus(0)}T10:30:00+05:30`,
    items: COLLECT_REQUESTS,
    active: 2,
    bulk: COLLECT_REQUESTS[0]!,
    collector: { last_active_at: `${istDayPlus(0)}T10:29:00+05:30`, now_waiting: true, not_running: false },
    window: { remaining: 640, next_reset_at: `${istDayPlus(0)}T16:35:00+05:30`, limit_used_up: false, resumes_at: null, family: "hc" },
  };
}

function collectRequest(url: URL): S["CollectRequestOut"] {
  const id = url.pathname.split("/").pop() ?? "";
  const s = COLLECT_REQUESTS.find((r) => r.request_id === id) ?? COLLECT_REQUESTS[1]!;
  const done = s.finished;
  const item = (kind: string, ref: string, state: S["CollectItemOut"]["state"], over: Partial<S["CollectItemOut"]> = {}) => ({
    kind,
    ref,
    state,
    attempts: state === "waiting" ? 0 : 1,
    not_before: null,
    problem: null,
    priority: s.priority ?? 3,
    ...over,
  });
  return {
    ...s,
    items: [
      item("dossier", COLLECT_CASE.cnr, "done"),
      item("order_pdf", `${COLLECT_CASE.cnr}|1|${istDayPlus(-30)}`, done ? "done" : "fetching"),
      item("order_pdf", `${COLLECT_CASE.cnr}|2|${istDayPlus(-20)}`, "waiting_retry", {
        attempts: 2,
        not_before: `${istDayPlus(0)}T16:40:00+05:30`,
        problem: STRESS.error,
      }),
    ],
    items_total: 3,
    total_all: null,
    limit: 100,
    offset: 0,
    results: [
      {
        case: COLLECT_CASE,
        status: "pending",
        details_fetched_at: `${istDayPlus(0)}T10:06:00+05:30`,
        details: "done",
        orders: {
          total: 41,
          stored: done ? 39 : 12,
          not_available: 1,
          failed: 0,
          waiting: done ? 0 : 28,
          retry_at: done ? `${istDayPlus(0)}T16:40:00+05:30` : null,
        },
      },
    ],
    steps: {
      details: { ...COLLECT_STATES, done: 1 },
      orders: { total: 41, stored: done ? 39 : 12, not_available: 1, failed: 0, waiting: done ? 0 : 28 },
    },
    collector: { last_active_at: `${istDayPlus(0)}T10:29:00+05:30`, now_waiting: !done, not_running: false },
    window: { remaining: 640, next_reset_at: `${istDayPlus(0)}T16:35:00+05:30`, limit_used_up: false, resumes_at: null, family: "hc" },
    left_out: [],
  };
}

/** The "use everything" panel's figures for the checks (decision 30). */
const COLLECT_PLAN: S["CollectPlanOut"] = {
  calls: 1250,
  remaining: 640,
  this_hour: 640,
  after_reset: 610,
  next_reset_at: `${istDayPlus(0)}T16:35:00+05:30`,
  finish_at: `${istDayPlus(0)}T17:20:00+05:30`,
  hourly_limit: 1000,
  search_floor: 50,
  rate_reserve: 150,
  live_reserve: 100,
};

/** All Cases Listed on a Day's check (decision 27): something to fetch, with the panel. */
function collectDay(url: URL): S["CollectDayCheckOut"] {
  return {
    date: url.searchParams.get("date") ?? istDayPlus(-1),
    scope: url.searchParams.get("scope") === "all" ? "all" : "never",
    lists: 14,
    cases_listed: 1191,
    with_details: 1100,
    details_from: `${istDayPlus(-28)}T10:00:00+05:30`,
    details_to: `${istDayPlus(-1)}T10:00:00+05:30`,
    never_fetched: 91,
    refreshed_recently: 30,
    no_reference: 2,
    to_fetch: 89,
    plan: COLLECT_PLAN,
    bulk: null,
  };
}

/**
 * Several Cases' check (decision 26): `POST /admin/data-load/collect/list/check` writes nothing and calls no court, so
 * the checker answers it like the Start dialog's check; one line of each state, a long line among them.
 */
function collectListCheck(): S["CollectListCheckOut"] {
  const line = (text: string, state: S["CollectLineOut"]["state"], over: Partial<S["CollectLineOut"]> = {}) => ({
    line: text,
    state,
    case: null,
    cnr: null,
    details_fetched_at: null,
    merged_into_ref_no: null,
    matches: 0,
    ...over,
  });
  return {
    items: [
      line(COLLECT_CASE.cnr, "will_fetch", { case: COLLECT_CASE, cnr: COLLECT_CASE.cnr }),
      line("GAHC019999992025", "will_fetch", { cnr: "GAHC019999992025" }),
      line(STRESS.caseNo, "already_has_details", { case: COLLECT_CASE, details_fetched_at: `${istDayPlus(-3)}T10:00:00+05:30` }),
      line("WP(C) 999/2025", "not_held"),
      line("CRL.A/14/2025", "several_match", { matches: 2 }),
      line(STRESS.party, "not_a_reference"),
      line(SAMPLE.caseRef, "merged", { merged_into_ref_no: SAMPLE.caseRef }),
    ],
    counts: { will_fetch: 2, already_has_details: 1, not_held: 1, several_match: 1, not_a_reference: 1, merged: 1, no_reference: 0 },
    force: false,
    to_fetch: 2,
    plan: COLLECT_PLAN,
    bulk: null,
  };
}

type Override = (url: URL) => unknown;

/**
 * Every office's name (design portal-names-and-labels, decision 8): the codes the synthetic answers use (`synth.ts`
 * CODES) and the typed fixtures here, each with a name; the stress row's code (`EDU`, index 0) carries the 60-character
 * `STRESS.office`, so the screen check sees office names at full length wherever a code used to show.
 */
function officeNames(): S["OfficeNamesOut"] {
  const item = (
    code: string,
    name: string,
    tier: "state" | "department" | "directorate",
    department_code: string | null,
    is_active = true,
  ): S["OfficeNameOut"] => ({
    code,
    name,
    kind: tier === "state" ? "state" : tier === "department" ? "department" : "directorate",
    tier,
    department_code,
    is_active,
  });
  return {
    items: [
      item("GOA", "Government of Assam", "state", null),
      item("EDU", STRESS.office, "department", "EDU"),
      item("EDU-DSE", "Directorate of Secondary Education", "directorate", "EDU"),
      item("EDU-DSE-LEGAL-CELL", "Legal Cell, Directorate of Secondary Education", "directorate", "EDU"),
      item("EDU-OLD", "Old Education Cell", "directorate", "EDU", false),
      item("SEC-EDU", "Secondary Education Department", "department", "SEC-EDU"),
      item("FIN", "Finance Department", "department", "FIN"),
      item("HEALTH", "Health and Family Welfare Department", "department", "HEALTH"),
      item("HOME", "Home and Political Department", "department", "HOME"),
      item("PWD", "Public Works Roads Department", "department", "PWD"),
    ],
  };
}

/** Overrides by API path (exact) or pattern. */
const OVERRIDES: [RegExp, Override][] = [
  [/^\/me$/, () => me()],
  // design state-insights, round 2: the Insights page, the export fields, Insights Groups and Names in Cause Titles
  [/^\/insights\/scopes$/, () => insightsScopes()],
  [/^\/insights$/, (url) => insightsOverview(url)],
  [/^\/insights\/cases$/, (url) => insightsCases(url, SAMPLE.caseRef, istDayPlus)],
  [/^\/insights\/fields$/, () => insightsFields()],
  [/^\/admin\/insights\/groups$/, (url) => insightGroups(url)],
  [/^\/admin\/insights\/categories$/, () => insightCategories()],
  [/^\/admin\/insights\/case-types$/, () => insightCaseTypes()],
  [/^\/admin\/title-names$/, (url) => titleNames(url)],
  [/^\/admin\/title-names\/unmapped$/, () => unmappedTitleNames()],
  [/^\/reference\/offices$/, () => officeNames()],
  // design assistant-ollama, decision 14: the Assistant screens in the local model's state, the model ready
  [
    /^\/assistant\/status$/,
    () => ({
      ...(synthFor("/assistant/status")!.body as Record<string, unknown>),
      mode: "ollama",
      state: "ready",
      banner: null,
      internal_records: "switch",
      engine: { kind: "ollama", model: "qwen3.5:4b", readiness: "ready", reason: null },
      // design assistant-ollama-work: My Work offered, with the twelve example chips
      scopes: ["case", "my_cases", "research", "my_work"],
      work_questions: WORK_QUESTIONS,
    }),
  ],
  [/^\/assistant\/conversations$/, (url) => assistantConversations(url)],
  [
    /^\/assistant\/conversations\/[^/]+$/,
    (url) => (url.pathname.endsWith(WORK_CONVERSATION) ? workThread() : assistantThread()),
  ],
  // design data-collection-redesign, decision 41: no department name is registered yet (the dev database today)
  [
    /^\/admin\/discovery$/,
    () => ({ ...(synthFor("/admin/discovery")!.body as Record<string, unknown>), terms: { active: 0, inactive: 0 } }),
  ],
  [/^\/admin\/data-load\/gaps$/, (url) => dataGaps(url)],
  // design order-sections, decision 19: the Orders tab's readings
  [/^\/cases\/[^/]+\/orders$/, () => caseOrders()],
  [/^\/cases\/[^/]+\/orders\/[^/]+\/sections$/, (url) => orderSections(url)],
  // design causelist-day-gap-sweep, decision 6: four days no collection asked for, named on the Cause Lists tile
  [
    /^\/admin\/data-load\/overview$/,
    () => ({
      ...(synthFor("/admin/data-load/overview")!.body as Record<string, unknown>),
      not_asked: {
        from: "2025-01-01",
        to: "2026-10-27",
        count: 4,
        ranges: [{ from: "2026-10-02", to: "2026-10-05", days: 4 }],
        more_ranges: 0,
      },
    }),
  ],
  // design data-collection-redesign, round 3: Collect Now's requests and the day check
  [/^\/admin\/data-load\/requests$/, () => collectRequests()],
  [/^\/admin\/data-load\/requests\/[^/]+$/, (url) => collectRequest(url)],
  [/^\/admin\/data-load\/collect\/day$/, (url) => collectDay(url)],
  [/^\/dashboard$/, () => DASHBOARD],
  [/^\/dashboard\/me$/, () => dashboardMe()],
  [/^\/inbox\/counts$/, () => inboxCounts()],
  [/^\/admin\/system-health$/, () => systemHealth()],
  [/^\/admin\/system-health\/services$/, () => systemServices()],
  [/^\/admin\/system-health\/token$/, () => napixToken()],
  [/^\/admin\/system-health\/napix\/[^/]+\/console$/, (url) => napixConsole(url.pathname.split("/").at(-2)!)],
  [/^\/reference\/labels$/, () => labels()],
  [/^\/admin\/access\/types$/, () => accessMatrix()],
  [/^\/admin\/access\/types\/[^/]+$/, (url) => accessMatrix()[url.pathname.split("/").pop()!] ?? {}],
  [/^\/admin\/access\/defaults$/, () => accessDefaults()],
  [/^\/admin\/access\/overview$/, () => accessOverview()],
  [/^\/admin\/permissions$/, () => permissions()],
  [/^\/admin\/users$/, () => users()],
  // design portal-ui-polish-2, decisions 28-42: the Office Picker, the User Details modal and Department Mapping
  [/^\/admin\/offices\/choices$/, (url) => officeChoices(url)],
  // design office-head-picker-followups, decision 7: the sample office is an inactive department, so `?reactivate=1`
  // opens the Reactivate dialog for the Super Administrator
  [/^\/admin\/offices\/(?!tree$|choices$)[^/]+$/, () => officeDetail()],
  [/^\/admin\/users\/[^/]+$/, () => users()[0]],
  [/^\/admin\/users\/[^/]+\/memberships$/, () => userMemberships()],
  [/^\/admin\/users\/[^/]+\/memberships\/[^/]+\/permissions$/, (url) => membershipFunctions(url)],
  [/^\/audit$/, () => auditPage()],
  [/^\/audit\/[^/]+$/, () => auditEntry()],
  // design portal-ui-polish-2, decisions 23-25: the cause-list day and the list PDF the View Cause List modal shows
  [/^\/causelists\/\d{4}-\d{2}-\d{2}$/, (url) => causelistDay(url)],
  [/^\/causelists\/lists\/[^/]+\/file$/, () => ({ note: "the browser check stands in for the court's PDF" })],
  [/^\/admin\/counsel-codes\/unmapped$/, () => unmapped()],
  [/^\/admin\/counsel-codes\/unmapped\/page$/, (url) => unmappedPage(url)],
  [/^\/admin\/counsel-codes$/, () => counselCodes()],
  [/^\/custody\/held$/, () => held()],
  [/^\/cases\/[^/]+\/custody$/, (url) => custodyHistory(url)],
  [/^\/cases\/[^/]+\/notes$/, () => notes()],
  [/^\/reports$/, () => catalogue()],
  [/^\/reports\/[^/]+$/, (url) => report(url.pathname.split("/").pop()!)],
  [/^\/alerts$/, () => alertsList()],
  [/^\/inbox\/pool$/, () => pool()],
  [/^\/next-dates\/review$/, () => nextDatesReview()],
  [/^\/cases\/[^/]+\/documents$/, (url) => documentsPage(url)],
  [/^\/custody\/sent$/, (url) => sent(url)],
  // design case-inbox-simplify, decision 4: the matcher reads `view` (the API's parameter); the portal reads `all`
  [
    /^\/inbox\/mine$/,
    (url) => {
      const view = url.searchParams.get("view");
      if (view === "all") return mineAll(url.searchParams.get("closure"));
      if (view === "working") return working();
      return view === "disposed" ? emptyList<S["MyCaseListOut"]>("MyCaseListOut") : synthFor("/inbox/mine")!.body;
    },
  ],
  [/^\/inbox\/claimed$/, (url) => claimed(url)],
];

/** Fields that must be absent for the ordinary screen to show (a merged case shows a link instead of its tabs). */
function tidy(path: string, body: unknown): unknown {
  // design causelist-pdf-access, decision 4: the day's entries belong to the sample bench's daily list, so each list
  // heading of the entries table carries its View PDF and Download PDF
  if (/^\/causelists\/\d{4}-\d{2}-\d{2}\/entries$/.test(path) && body && typeof body === "object") {
    const page = body as S["CauselistEntriesOut"];
    return {
      ...page,
      items: page.items.map((e) => ({ ...e, causelist_id: SAMPLE.causelistId, list_type: "daily", bench_id: Number(SAMPLE.benchId) })),
    };
  }
  if (/^\/cases\/[^/]+$/.test(path) && body && typeof body === "object") {
    const c = body as S["CaseDetailOut"];
    // design next-hearing-highlight and next-date-direct: the court's date tomorrow (header and rail), with an exact order
    // date that differs ("Order Differs"), and a period read from the latest order in 3 days shown directly ("Around")
    // on the Overview card
    const suggestion = synth({ $ref: "#/components/schemas/NextDateOut" }) as S["NextDateOut"];
    return {
      ...c,
      merged_into_ref_no: null,
      // design manual-case-entry: the sample case came from the court; the manual variants make it one entered by hand
      manual_entry: false,
      ref_no: SAMPLE.caseRef,
      identity: { ...c.identity, case_no_text: STRESS.caseNo },
      portal: { ...c.portal, merged_into_case_id: null, is_provisional: false },
      status: { ...c.status, status: "pending", next_hearing_date: istDayPlus(1) },
      next_hearing: {
        ...courtNext(istDayPlus(1))!,
        differs: { date: istDayPlus(4), order: ORDER_REF },
        phrase: "List this matter on the date fixed.",
        court_date: istDayPlus(1),
        reported_at: null,
      },
      next_date_from_orders: { ...suggestion, next_date: istDayPlus(3), review_status: "not_needed", needs_review: false, source: "order_period" },
      // design data-collection-redesign, decision 55: a complete court record with no update running unless a state
      // says otherwise (fixtures/courtUpdate.ts)
      court_data: { orders_total: 3, orders_missing: 0, orders_not_available: 0, update_running: null },
      ...closeState(path, c),
    };
  }
  return body;
}

/** Design close-case, "Tests": the sample is open with no closure; the two Close Case cases answer their states. */
function closeState(path: string, c: S["CaseDetailOut"]): Partial<S["CaseDetailOut"]> {
  const workflow = { ...c.workflow, close: false, close_as: null, close_blocked: null, reopen: false, reopen_blocked: null };
  const custody = c.custody ? { ...c.custody, closed: false } : null;
  if (path.endsWith(CLOSE_CASES.ready.path)) {
    return {
      ref_no: CLOSE_CASES.ready.ref,
      status: { ...c.status, status: "disposed", next_hearing_date: null },
      next_hearing: null,
      custody,
      workflow: { ...workflow, close: true, close_as: "holder" },
      closure: null,
    };
  }
  if (path.endsWith(CLOSE_CASES.closed.path)) {
    return {
      ref_no: CLOSE_CASES.closed.ref,
      status: { ...c.status, status: "disposed", next_hearing_date: null },
      next_hearing: null,
      custody: custody
        ? { ...custody, closed: true, can_send: false, can_recall: false, holder_user: null, reason: "closed", pending_action: "none", pending_action_label: "No action pending", due_date: null, overdue: false, overdue_days: 0 }
        : null,
      workflow: { ...workflow, reopen: true },
      closure: {
        closed_at: "2026-11-02T05:30:00Z",
        closed_as: "holder",
        closed_by: { name: "Anita Sharma Baruah", designation: STRESS.designation, office_code: "EDU" },
        office_code: "EDU",
        note_ref_no: "ASLMS/EDU/NOTE/2026/000009",
        disposal_date: "2026-10-20",
        reopened_at: null,
        reopen_kind: null,
        reopened_status: null,
        reopened_by: null,
        reopen_note_ref_no: null,
      },
    };
  }
  return { custody, workflow, closure: null };
}

/** The answer to one request of the page to `/api/backend/…` (the API path after that prefix). */
/**
 * The Start dialog's check (design data-collection-redesign, decision 36): `POST /admin/data-load/preview` writes nothing
 * and calls no court (design data-load-console, decision 9), so it is the one POST the checker answers. Dates in January
 * 2025 are all held ("Nothing new to fetch"); any other dates have new days.
 */
function loadPreview(body: string | null): unknown {
  let from = "";
  try {
    from = String((JSON.parse(body ?? "{}") as { from?: string }).from ?? "");
  } catch {
    from = "";
  }
  const held = from.startsWith("2025-01");
  return {
    days: 5,
    held_with_lists: held ? 4 : 1,
    held_no_list: held ? 1 : 0,
    waiting: held ? 0 : 1,
    failed: 0,
    not_queued: held ? 0 : 3,
    calls_estimate: held ? 0 : STRESS.count,
    masters_stale: !held,
  };
}

type ActivityOut = components["schemas"]["ActivityOut"];

/** The ping's answer with the API's default limits: 30 min idle, a 2 min warning, 12 h left of a 12 h session. */
export const ACTIVITY_DEFAULT: ActivityOut = {
  idle_seconds: 1800,
  warning_seconds: 120,
  idle_ends_in: 1800,
  session_ends_in: 43_200,
  max_hours: 12,
};

export function answer(
  method: string,
  url: URL,
  apiPath: string,
  body: string | null = null,
  activity?: Partial<ActivityOut>,
  variant?: string,
): Answer {
  if (method === "POST" && apiPath === "/me/activity") return { status: 200, body: { ...ACTIVITY_DEFAULT, ...activity } };
  if (method === "POST" && apiPath === "/admin/data-load/preview") return { status: 200, body: loadPreview(body) };
  // Several Cases' check writes nothing and calls no court (design data-collection-redesign, decision 26)
  if (method === "POST" && apiPath === "/admin/data-load/collect/list/check") return { status: 200, body: collectListCheck() };
  // design data-collection-redesign, round 4: the Update From the Court states of the sample case (reads only)
  const court = courtUpdateAnswer(
    method,
    apiPath,
    variant,
    () => tidy(apiPath, synthFor(apiPath)!.body) as S["CaseDetailOut"],
    () => caseOrders(),
  );
  if (court !== undefined) return court;
  // design manual-case-entry, decision 55: the courts, the lookup (which writes only its own lookup row), the entry and
  // the chain; the sample case made one entered by hand for the manual variants
  const entries = entriesAnswer(method, apiPath, url, variant, () => tidy(apiPath, synthFor(apiPath)!.body) as S["CaseDetailOut"]);
  if (entries !== undefined) return entries;
  // design manual-case-entry, round 6: Enter From a Sheet (reads only; the check never sends a sheet or applies one)
  const imports = importsAnswer(method, apiPath, url, variant);
  if (imports !== undefined) return imports;
  // design similar-and-summaries-portal, decision 25: the AI summaries and similar cases (two POSTs answered as the API
  // would, without acting), every case-summary read and the variants' own status and data-health answers
  const summaries = summariesAnswer(method, apiPath, variant);
  if (summaries !== undefined) return summaries;
  // design precedent-notes-portal, decision 22: every precedent note and cited-passage read, and the variants' own
  // status, list, cases, note limit and data-health answers
  const precedent = precedentAnswer(method, apiPath, url, variant);
  if (precedent !== undefined) return precedent;
  if (method !== "GET") return { status: 405, body: { detail: "the browser check never acts" }, problem: `${method} ${apiPath}` };
  // design office-head-picker: New User's e-mail check for a new person answers 404, as the API does
  if (apiPath === "/admin/users/lookup" && (url.searchParams.get("email") ?? "").startsWith("new.")) {
    return { status: 404, body: { detail: "no such user" } };
  }
  // design office-head-picker-followups, decision 5: the User Picker's search for "fail" answers 500 (the error state)
  if (apiPath === "/admin/users" && url.searchParams.get("q") === "fail") {
    return { status: 500, body: { detail: { code: "internal", message: "the browser check's failed search" } } };
  }
  // design research-index-portal, decision 22: a state's own answers (the research index states)
  if (variant) {
    const ai = aiAnswer(variant, apiPath);
    if (ai) return ai;
    const own =
      caseTabsAnswer(variant, apiPath, url) ??
      researchAnswer(variant, apiPath, url) ??
      dcAnswer(variant, apiPath) ??
      systemAnswer(variant, apiPath) ??
      insightsViewerAnswer(variant, apiPath, url);
    if (own !== undefined) return { status: 200, body: own };
  }
  // design general-requests, round 2: the requests' lists, counts and page, and the variants' own logins
  const requests = requestsAnswer(apiPath, url, variant, me());
  if (requests !== undefined) return { status: 200, body: requests };
  for (const [pattern, make] of OVERRIDES) if (pattern.test(apiPath)) return { status: 200, body: make(url) };
  const synthetic = synthFor(apiPath);
  if (!synthetic) return { status: 404, body: { detail: "no fixture" }, problem: `GET ${apiPath}${url.search}` };
  return { status: 200, body: tidy(apiPath, synthetic.body) };
}
