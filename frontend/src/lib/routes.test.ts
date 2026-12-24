import { existsSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import type { Permission, Role } from "./api/types";
import { readsAudit, tracksDepartment } from "./can";
import {
  ADMIN_FUNCTIONS,
  ADMIN_TABS,
  adminTabsFor,
  alertsTabsFor,
  AUDIT_ENTRY_CRUMB,
  CASE_TABS,
  BOTTOM_BAR_KEYS,
  CASES_LIST_SEGMENTS,
  CRUMB_PATHS,
  crumbLabel,
  CRUMBS,
  CRUMBS_WITHOUT_PAGE,
  DATA_TABS,
  HEALTH_READERS,
  OLD_DATA_ANCHORS,
  OLD_DATA_REDIRECTS,
  OLD_SYSTEM_REDIRECTS,
  systemRedirect,
  systemTabsFor,
  dataTabsFor,
  inboxTabsFor,
  MAPPING_FUNCTIONS,
  MAPPING_TABS,
  mappingTabsFor,
  NAV,
  navFor,
  OLD_CASES_REDIRECTS,
  OLD_FILES_REDIRECTS,
  OLD_INBOX_REDIRECTS,
  OLD_TAB_REDIRECTS,
  myCasesTarget,
  oldInboxTarget,
  PEOPLE_ADMIN_FUNCTIONS,
  REQUEST_HANDLER_FUNCTIONS,
} from "./routes";

const only = (fn: Permission) => ({ functions: [fn] });
const keys = (tabs: { key: string }[]) => tabs.map((t) => t.key);

describe("department mapping navigation", () => {
  it("Administration shows with any of the four mapping functions", () => {
    for (const fn of ["admin.counsel_codes", "admin.keywords", "admin.watchlist", "admin.scoring"] as const) {
      expect(ADMIN_FUNCTIONS).toContain(fn);
    }
    // design state-insights, decision 34: Insights Groups is the Super Administrator's own group of Administration
    // design general-requests, decision 25: and General Requests, for a queue's holder; design manual-case-entry,
    // decision 55: and Courts and Forums
    expect(ADMIN_FUNCTIONS).toEqual([
      ...PEOPLE_ADMIN_FUNCTIONS,
      ...MAPPING_FUNCTIONS,
      "admin.insights_groups",
      "admin.courts",
      ...REQUEST_HANDLER_FUNCTIONS,
    ]);
  });

  it("Designations keeps exactly the people and offices functions", () => {
    const designations = ADMIN_TABS.find((t) => t.key === "designations")!;
    expect(designations.functions).toEqual(PEOPLE_ADMIN_FUNCTIONS);
    expect(PEOPLE_ADMIN_FUNCTIONS).toHaveLength(6);
    expect(keys(adminTabsFor(only("admin.watchlist")))).toEqual(["mapping"]);
  });

  it("the mapping tab follows the mapping functions", () => {
    const mapping = ADMIN_TABS.find((t) => t.key === "mapping")!;
    expect(mapping.href).toBe("/admin/mapping");
    expect(mapping.functions).toEqual(MAPPING_FUNCTIONS);
    expect(keys(adminTabsFor(only("users.view")))).not.toContain("mapping");
  });

  it("each mapping function alone opens its tabs (Scoring by the API's read rule)", () => {
    expect(keys(mappingTabsFor(only("admin.counsel_codes")))).toEqual(["codes", "scoring"]);
    expect(keys(mappingTabsFor(only("admin.keywords")))).toEqual(["keywords", "discovery", "title-names", "scoring"]);
    expect(keys(mappingTabsFor(only("admin.watchlist")))).toEqual(["watchlist"]);
    expect(keys(mappingTabsFor(only("admin.scoring")))).toEqual(["scoring"]);
    expect(mappingTabsFor(only("users.view"))).toEqual([]);
    expect(mappingTabsFor(null)).toEqual([]);
  });
});

describe("department discovery navigation", () => {
  it("the Court search tab follows admin.keywords and the Discovery data tab the data readers", () => {
    const court = MAPPING_TABS.find((t) => t.key === "discovery")!;
    expect(court.href).toBe("/admin/mapping/discovery");
    expect(court.functions).toEqual(["admin.keywords"]);
    expect(keys(mappingTabsFor(only("admin.counsel_codes")))).not.toContain("discovery");
    // design data-collection-redesign, decision 2: the Discovery data tab became Automatic Collection's
    // Search by Department Names, and its old address redirects there
    expect(DATA_TABS.find((t) => t.key === "discovery")).toBeUndefined();
    expect(OLD_DATA_REDIRECTS["/data/discovery"]).toBe("/data/automatic#department-names");
    for (const fn of ["admin.data_load", "reports.state", "admin.napix_refetch", "admin.masters_sync"] as const) {
      expect(keys(dataTabsFor(only(fn)))).toContain("automatic");
    }
    expect(keys(dataTabsFor(only("admin.keywords")))).toEqual([]);
    expect(crumbLabel("/admin/mapping/discovery")).toBe("Court Search");
  });
});

describe("the case page tabs (portal-workflow)", () => {
  it("six tabs and the Assistant, then Parties, Linked cases, Journey and stage, Alerts and Details under More (portal-ui-redesign, 10.9; assistant, 14; case-workspace-admin, open question 3)", () => {
    expect(CASE_TABS.filter((t) => !t.more).map((t) => t.label)).toEqual([
      "Overview",
      "AI Summary", // design similar-and-summaries-portal, decision 3: second; shown by the Assistant's rule
      "Hearings",
      "Orders",
      "Documents",
      "Notes",
      "Timeline",
      "Assistant", // shown only with assistant.use while the assistant is on (CaseFrame)
    ]);
    // design similar-and-summaries-portal, decision 11: Similar Cases after Linked Cases
    expect(CASE_TABS.filter((t) => t.more).map((t) => t.key)).toEqual(["parties", "links", "similar", "custody", "alerts", "details"]);
    expect(CASE_TABS.find((t) => t.key === "custody")!.label).toBe("Journey and Stage");
    expect(CASE_TABS.find((t) => t.key === "alerts")!.count).toBeNull();
    expect(CRUMBS.custody).toBe("Journey and Stage");
    expect(CRUMBS.alerts).toBe("Alerts");
    expect(CRUMBS.summary).toBe("AI Summary");
    expect(CRUMBS.similar).toBe("Similar Cases");
  });

});

const membership = (department_code: string | null, functions: Permission[], role: Role = "dept_admin") => ({
  id: `m-${department_code ?? "state"}`,
  office: { code: department_code ?? "GOA", name: department_code ?? "Assam", kind: department_code ? "department" : "state" },
  department_code,
  designation: null,
  role,
  is_primary: true,
  is_active: true,
  functions,
});

describe("Files, My calendar and Alerts navigation (portal-files-alerts; portal-ui-redesign, decision 8)", () => {
  it("Alerts and My calendar show for case readers", () => {
    expect(navFor({ functions: ["cases.view_scope"] }).find((e) => e.key === "alerts")!.label).toBe("Alerts");
    expect(navFor({ functions: ["cases.view_scope"] }).find((e) => e.key === "calendar")!.href).toBe("/calendar");
    expect(navFor({ functions: ["users.view"] }).map((e) => e.key)).not.toContain("calendar");
    expect(navFor({ functions: ["cases.view_scope"] }).map((e) => e.key)).toContain("alerts");
    expect(navFor({ functions: ["cases.view_all"] }).map((e) => e.key)).toContain("alerts");
    expect(navFor({ functions: ["users.view"] }).map((e) => e.key)).not.toContain("alerts");
  });

  it("one Case inbox entry and no Cases entry; it shows for a standing counsel without a department (case-inbox-merge, decision 6)", () => {
    expect(NAV.map((e) => e.key)).not.toContain("files");
    const reader = navFor({ functions: ["cases.view_scope"], memberships: [] });
    expect(reader.map((e) => e.key)).not.toContain("files");
    const counsel = navFor({
      functions: ["cases.view_scope"],
      memberships: [{ ...membership(null, ["cases.view_scope"], "standing_counsel"), office: { code: "AG", name: "Advocate General", kind: "office" } }],
    });
    const inbox = counsel.find((e) => e.key === "inbox")!;
    expect(inbox.label).toBe("Case Inbox");
    expect(inbox.href).toBe("/inbox");
    expect(inbox.count).toBe("inbox");
    expect(counsel.map((e) => e.key)).not.toContain("claim");
    expect(navFor({ functions: ["users.view"] }).map((e) => e.key)).not.toContain("inbox");
  });

  it("the phone bottom bar is Dashboard, Case inbox and Alerts (case-inbox-merge, decision 14)", () => {
    expect(BOTTOM_BAR_KEYS).toEqual(["dashboard", "inbox", "alerts"]);
  });

  it("the Case inbox tabs per login (case-inbox-simplify, decisions 1 and 8)", () => {
    const officer = { functions: ["cases.view_scope"] as Permission[], memberships: [membership("EDU", ["cases.view_scope"], "dept_officer")] };
    expect(keys(inboxTabsFor(officer))).toEqual(["with-me", "mine", "sent"]);
    // a claim no longer adds a tab: Claimed by Me is a badge in My Cases
    const claimer = {
      functions: ["cases.view_scope", "cases.claim"] as Permission[],
      memberships: [membership("EDU", ["cases.view_scope", "cases.claim"], "dept_officer")],
    };
    expect(keys(inboxTabsFor(claimer))).toEqual(["with-me", "mine", "sent"]);
    const headFns: Permission[] = ["cases.view_scope", "cases.claim", "cases.allot", "custody.track"];
    const head = { functions: headFns, memberships: [membership("EDU", headFns)] };
    for (const whole of [true, false]) {
      const all = inboxTabsFor(head, { whole });
      expect(keys(all)).toEqual(["with-me", "mine", "sent", "department"]);
      expect(all.map((t) => t.label)).toEqual(["With Me", "My Cases", "Sent by Me", "Department"]);
      expect(all.map((t) => t.href)).toEqual(["/inbox/with-me", "/inbox/my-cases", "/inbox/sent", "/inbox/department"]);
    }
    expect(tracksDepartment(head)).toBe(true);
    // State oversight (cases.view_all without cases.view_scope): no My Cases
    const oversight = { functions: ["cases.view_all"] as Permission[], memberships: [membership(null, ["cases.view_all"], "state_oversight")] };
    expect(keys(inboxTabsFor(oversight))).toEqual(["with-me", "sent", "department"]);
    const state = {
      functions: ["cases.view_scope", "cases.view_all", "custody.track"] as Permission[],
      memberships: [membership(null, ["cases.view_scope", "cases.view_all", "custody.track"], "state_oversight")],
    };
    expect(keys(inboxTabsFor(state))).toEqual(["with-me", "mine", "sent", "department"]);
    // a tracker by override without whole sight keeps Department (decision 11)
    const trackerFns: Permission[] = ["cases.view_scope", "custody.track"];
    const tracker = { functions: trackerFns, memberships: [membership("EDU", trackerFns, "dept_officer")] };
    expect(keys(inboxTabsFor(tracker, { whole: false }))).toEqual(["with-me", "mine", "sent", "department"]);
    expect(inboxTabsFor(null)).toEqual([]);
  });

  it("no case reference can equal a Cases list segment (decision 3)", () => {
    expect(CASES_LIST_SEGMENTS).toEqual(["with-me", "sent", "pending"]);
    // a ref_no in the dash form starts with letters and a year (CASE-2026-000001), a CNR is 16 characters of letters
    // and digits, an id is a UUID: none is a lower-case word with a dash and no digit
    const refs = ["CASE-2026-000001", "ASGH010012342026", "0192f0e4-5b7a-7c3d-9e1f-123456789abc"];
    for (const seg of CASES_LIST_SEGMENTS) {
      expect(/[0-9]/.test(seg)).toBe(false);
      expect(refs).not.toContain(seg);
      expect(seg).toMatch(/^[a-z]+(-[a-z]+)?$/);
    }
  });

  it("the old Files and Cases list addresses lead to the Case inbox tabs (case-inbox-simplify, decision 15)", () => {
    expect(OLD_FILES_REDIRECTS).toEqual({
      "/files": "/inbox/with-me",
      "/files/mine": "/inbox/with-me",
      "/files/offices": "/inbox/with-me?held=offices",
      "/files/department": "/inbox/department",
      "/files/sent": "/inbox/sent",
      "/inbox/files": "/inbox/with-me",
    });
    expect(OLD_CASES_REDIRECTS).toEqual({
      "/cases/with-me": "/inbox/with-me",
      "/cases/sent": "/inbox/sent",
      "/cases/pending": "/inbox/department",
    });
    expect(OLD_TAB_REDIRECTS).toEqual({
      "/inbox/working": "/inbox/my-cases",
      "/inbox/claimed-by-me": "/inbox/my-cases",
      "/inbox/disposed": "/inbox/my-cases",
      "/inbox/pending": "/inbox/department",
    });
  });

  it("oldInboxTarget lands every old address in one hop, translating the query (decision 15)", () => {
    const cases: [string, Record<string, string>, string][] = [
      ["/inbox/working", { held: "offices" }, "/inbox/with-me?held=offices"],
      ["/inbox/working", { held: "me" }, "/inbox/with-me"],
      ["/inbox/working", { overdue: "true" }, "/inbox/with-me?overdue=true"],
      ["/inbox/working", { action: "overdue", q: "ram" }, "/inbox/with-me?q=ram&overdue=true"],
      ["/inbox/working", { held: "offices", overdue: "true" }, "/inbox/with-me?held=offices&overdue=true"],
      ["/inbox/working", { q: "ram", next: "n7", stage: "none", year: "2025", action: "due_week" }, "/inbox/my-cases?q=ram&next=n7&stage=none&year=2025"],
      ["/inbox/working", {}, "/inbox/my-cases"],
      ["/inbox/claimed-by-me", { q: "x" }, "/inbox/my-cases?q=x"],
      ["/inbox/disposed", { case_state: "disposed" }, "/inbox/my-cases?case_state=disposed"],
      // design case-inbox-simplify-followups, decision 3: an overdue filter lands on With Me's overdue list
      ["/inbox/claimed-by-me", { action: "overdue", q: "ram" }, "/inbox/with-me?q=ram&overdue=true"],
      ["/inbox/disposed", { overdue: "true" }, "/inbox/with-me?overdue=true"],
      ["/inbox/claimed-by-me", { action: "due_week", q: "x" }, "/inbox/my-cases?q=x"],
      ["/inbox/pending", { overdue: "true", owner: "EDU" }, "/inbox/department?action=overdue&department=EDU"],
      ["/inbox/pending", { owner: "EDU", department: "FIN" }, "/inbox/department?owner=EDU&department=FIN"],
      ["/inbox/pending", { holder_department: "HEALTH" }, "/inbox/department?holder_department=HEALTH"],
      ["/files/department", { overdue: "true" }, "/inbox/department?action=overdue"],
      ["/cases/pending", { owner: "EDU" }, "/inbox/department?department=EDU"],
      ["/inbox/files", {}, "/inbox/with-me"],
      ["/files", { q: "ram" }, "/inbox/with-me?q=ram"],
      ["/files/mine", {}, "/inbox/with-me"],
      ["/files/offices", { overdue: "true" }, "/inbox/with-me?overdue=true&held=offices"],
      ["/cases/with-me", {}, "/inbox/with-me"],
      ["/files/sent", {}, "/inbox/sent"],
      ["/cases/sent", { q: "a" }, "/inbox/sent?q=a"],
      ["/inbox/recommended", {}, "/claim/recommended"],
      ["/inbox/pool", {}, "/claim/pool"],
      ["/inbox/transfers", {}, "/claim/transfers"],
    ];
    for (const [from, params, to] of cases) expect(oldInboxTarget(from, params), `${from} ${JSON.stringify(params)}`).toBe(to);
  });

  it("myCasesTarget sends an overdue filter to With Me's overdue list (case-inbox-simplify-followups, decision 3)", () => {
    expect(myCasesTarget({})).toBe("/inbox/my-cases");
    expect(myCasesTarget({ action: "overdue" })).toBe("/inbox/with-me?overdue=true");
  });

  it("no redirect target is itself a redirect source", () => {
    const sources = new Set([
      ...Object.keys(OLD_FILES_REDIRECTS),
      ...Object.keys(OLD_CASES_REDIRECTS),
      ...Object.keys(OLD_TAB_REDIRECTS),
      ...Object.keys(OLD_INBOX_REDIRECTS),
      "/inbox/claimed",
      "/cases",
      "/inbox",
    ]);
    const targets = [
      ...Object.values(OLD_FILES_REDIRECTS),
      ...Object.values(OLD_CASES_REDIRECTS),
      ...Object.values(OLD_TAB_REDIRECTS),
      ...Object.values(OLD_INBOX_REDIRECTS),
      ...[...Object.keys(OLD_FILES_REDIRECTS), ...Object.keys(OLD_CASES_REDIRECTS), ...Object.keys(OLD_TAB_REDIRECTS)].map((src) =>
        oldInboxTarget(src, { held: "offices", overdue: "true", owner: "EDU" }),
      ),
    ];
    for (const target of targets) expect(sources.has(target.split("?")[0]!), target).toBe(false);
  });

  it("the Data Collection tabs and the round 1 redirects (data-collection-redesign, decisions 1 and 2)", () => {
    expect(DATA_TABS.slice(0, 3).map((t) => [t.key, t.href])).toEqual([
      ["overview", "/data/overview"],
      ["collect", "/data/collect"],
      ["automatic", "/data/automatic"],
    ]);
    expect(DATA_TABS.map((t) => t.label).slice(0, 3)).toEqual(["Overview", "Collect Now", "Automatic Collection"]);
    // Collect Now shows for any function with a card on it; the State Oversight Officer reads the others only
    for (const fn of ["admin.data_load", "admin.napix_refetch", "admin.masters_sync"] as const) {
      expect(keys(dataTabsFor({ functions: [fn] }))).toContain("collect");
    }
    expect(keys(dataTabsFor({ functions: ["reports.state"] }))).not.toContain("collect");
    expect(NAV.find((e) => e.key === "data")!.href).toBe("/data/overview");
    expect(OLD_DATA_REDIRECTS).toEqual({
      "/data/load": "/data/automatic",
      "/data/discovery": "/data/automatic#department-names",
      "/data/fetch": "/data/collect",
      // round 2 (decisions 2 and 3): the old Health, Queue and Calls and Duplicates tabs
      "/data/health": "/data/overview",
      "/data/queue": "/data/problems",
      "/data/duplicates": "/data/problems#duplicates",
    });
    expect(DATA_TABS.map((t) => t.key)).toEqual(["overview", "collect", "automatic", "problems", "ai-search"]);
    expect(DATA_TABS[3]!.label).toBe("Problems and Fixes");
    // design system-health-tabs, decisions 23 and 24: AI and Search for the health readers; the old anchors move
    expect(DATA_TABS[4]).toMatchObject({ label: "AI and Search", href: "/data/ai-search", functions: HEALTH_READERS });
    expect(keys(dataTabsFor({ functions: ["admin.data_load"] }))).not.toContain("ai-search");
    expect(keys(dataTabsFor({ functions: ["admin.masters_sync"] }))).toContain("ai-search");
    expect(OLD_DATA_ANCHORS).toEqual({
      "#research-index": "/data/ai-search#research-index",
      "#ai-summaries": "/data/ai-search#ai-summaries",
      "#precedent-notes": "/data/ai-search#precedent-notes",
    });
    expect(crumbLabel("/data/ai-search")).toBe("AI and Search");
    // every target is a final address, never itself redirected
    for (const target of Object.values(OLD_DATA_REDIRECTS)) expect(OLD_DATA_REDIRECTS[target.split("#")[0]!]).toBeUndefined();
    expect(crumbLabel("/data/overview")).toBe("Overview");
    expect(crumbLabel("/data/collect")).toBe("Collect Now");
    expect(crumbLabel("/data/automatic")).toBe("Automatic Collection");
    expect(crumbLabel("/data/problems")).toBe("Problems and Fixes");
  });

  it("the Alerts frame has the alerts tab for case readers (the calendar moved to My calendar)", () => {
    expect(keys(alertsTabsFor({ functions: ["cases.view_scope"] }))).toEqual(["list"]);
    expect(alertsTabsFor({ functions: ["users.view"] })).toEqual([]);
  });

  it("the Next Dates to Enter tab shows only with next_dates.review (portal-next-dates, decision 1)", () => {
    const both = alertsTabsFor({ functions: ["cases.view_scope", "next_dates.review"] });
    expect(keys(both)).toEqual(["list", "next-dates"]);
    expect(both[1]!.label).toBe("Next Dates to Enter");
    expect(both[1]!.href).toBe("/alerts/next-dates");
    expect(keys(alertsTabsFor({ functions: ["cases.view_scope"] }))).not.toContain("next-dates");
    expect(crumbLabel("/alerts/next-dates")).toBe("Next Dates to Enter");
  });

  it("CRUMB_PATHS names the screens by path, while the segments keep their meaning", () => {
    expect(crumbLabel("/inbox/sent")).toBe("Sent by Me");
    expect(crumbLabel("/inbox/with-me")).toBe("With Me");
    expect(crumbLabel("/inbox/my-cases")).toBe("My Cases");
    expect(crumbLabel("/inbox/department")).toBe("Department");
    for (const gone of ["/inbox/working", "/inbox/claimed-by-me", "/inbox/disposed", "/inbox/pending"]) {
      expect(CRUMB_PATHS[gone], gone).toBeUndefined();
    }
    expect(CRUMB_PATHS["/cases/with-me"]).toBeUndefined();
    expect(crumbLabel("/admin/offices")).toBe("Offices");
    expect(crumbLabel("/alerts")).toBe("Alerts");
    expect(crumbLabel("/calendar")).toBe("My Calendar");
    expect(crumbLabel("/cases/x/alerts")).toBe("Alerts");
    expect(crumbLabel("/alerts/calendar")).toBe("Hearing Calendar");
    // the crumb above a case page leads to the Case inbox (case-inbox-merge, decision 12)
    expect(CRUMB_PATHS["/cases"]).toBe("Case Inbox");
    expect(crumbLabel("/cases")).toBe("Case Inbox");
  });
});

/** The portal's static paths (route groups left out) and whether each has a page, read from `src/app/(portal)`. */
function portalPaths(dir = join(process.cwd(), "src", "app", "(portal)"), parts: string[] = [], out = new Map<string, boolean>()) {
  const path = "/" + parts.join("/");
  out.set(path, (out.get(path) ?? false) || existsSync(join(dir, "page.tsx")));
  for (const name of readdirSync(dir)) {
    if (!statSync(join(dir, name)).isDirectory() || name.startsWith("[")) continue;
    const group = name.startsWith("(") && name.endsWith(")");
    portalPaths(join(dir, name), group ? parts : [...parts, name], out);
  }
  return out;
}

describe("the breadcrumb levels without a page", () => {
  it("are exactly the portal paths with no page.tsx, so every other crumb links to a page", () => {
    const missing = [...portalPaths()].filter(([, has]) => !has).map(([path]) => path);
    expect([...CRUMBS_WITHOUT_PAGE].sort()).toEqual(missing.sort());
    expect(CRUMBS_WITHOUT_PAGE).toContain("/assistant/orders");
  });
});

describe("the Cause list navigation (portal-causelist)", () => {
  it("shows for cases.view_scope and for cases.view_all, in Work before Search, and not without them", () => {
    // portal-ui-redesign, decision 4: Dashboard, Case inbox, Case claim, Cause list, Files, My calendar, Alerts, Search
    for (const fn of ["cases.view_scope", "cases.view_all"] as const) {
      const keys = navFor({ functions: [fn], memberships: [] }).map((e) => e.key);
      expect(keys).toContain("causelist");
      expect(keys.indexOf("causelist")).toBeLessThan(keys.indexOf("search"));
      expect(NAV.find((e) => e.key === "causelist")!.group).toBe("work");
    }
    expect(navFor({ functions: ["users.view"] }).map((e) => e.key)).not.toContain("causelist");
    expect(navFor({ functions: [] }).map((e) => e.key)).not.toContain("causelist");
    const entry = navFor({ functions: ["cases.view_scope"] }).find((e) => e.key === "causelist")!;
    expect(entry.label).toBe("Cause List");
    expect(entry.href).toBe("/causelist");
  });
});

describe("Reports navigation (portal-reports)", () => {
  it("the entry is built and shows with either reports function", () => {
    expect(navFor(only("reports.department")).map((e) => e.key)).toContain("reports");
    expect(navFor(only("reports.state")).map((e) => e.key)).toContain("reports");
    expect(navFor(only("cases.view_scope")).map((e) => e.key)).not.toContain("reports");
  });

  it("names the four tabs in the breadcrumb", () => {
    expect(CRUMBS.reports).toBe("Reports");
    expect(crumbLabel("/reports")).toBe("Reports");
    expect(CRUMB_PATHS["/reports/hearings-disposals"]).toBe("Hearings and Disposals");
    expect(crumbLabel("/reports/pending-actions")).toBe("Pending Actions");
  });
});

describe("Audit log navigation (portal-audit-health)", () => {
  type M = { role: Role; functions: Permission[]; is_active?: boolean; department_code?: string | null };
  const me = (memberships: M[]) => {
    const all = [...new Set(memberships.filter((m) => m.is_active !== false).flatMap((m) => m.functions))];
    return {
      functions: all,
      memberships: memberships.map((m, i) => ({
        id: `m-${i}`,
        office: { code: "X", name: "X", kind: "department" },
        department_code: m.department_code ?? null,
        designation: null,
        is_primary: i === 0,
        is_active: m.is_active ?? true,
        role: m.role,
        functions: m.functions,
      })),
    } as unknown as Parameters<typeof readsAudit>[0];
  };
  const superAdmin = me([{ role: "super_admin", functions: ["audit.view", "cases.view_all", "users.view"] }]);
  const auditor = me([{ role: "auditor", functions: ["audit.view", "cases.view_all"] }]);
  const deptOnly = me([{ role: "dept_admin", functions: ["audit.view", "cases.view_scope"], department_code: "EDU" }]);
  const split = me([
    { role: "dept_admin", functions: ["audit.view"], department_code: "EDU" },
    { role: "state_oversight", functions: ["cases.view_all"] },
  ]);
  const inactive = me([
    { role: "auditor", functions: ["audit.view", "cases.view_all"], is_active: false },
    { role: "dept_officer", functions: ["cases.view_scope"], department_code: "EDU" },
  ]);

  it("readsAudit: the super admin and the Auditor only", () => {
    expect(readsAudit(superAdmin)).toBe(true);
    expect(readsAudit(auditor)).toBe(true);
    expect(readsAudit(deptOnly)).toBe(false);
    expect(readsAudit(split)).toBe(false);
    expect(readsAudit(inactive)).toBe(false);
    expect(readsAudit(null)).toBe(false);
  });

  it("the entry is built and shows only where the API serves the log", () => {
    const keys = (m: Parameters<typeof navFor>[0]) => navFor(m).map((e) => e.key);
    expect(keys(superAdmin as Parameters<typeof navFor>[0])).toContain("audit");
    expect(keys(auditor as Parameters<typeof navFor>[0])).toContain("audit");
    expect(keys(deptOnly as Parameters<typeof navFor>[0])).not.toContain("audit");
    expect(keys(split as Parameters<typeof navFor>[0])).not.toContain("audit");
    const order = NAV.map((e) => e.key);
    expect(order.indexOf("audit")).toBe(order.indexOf("reports") + 1);
    expect(order.indexOf("data")).toBe(order.indexOf("audit") + 1);
  });

  it("names the screen and an entry in the breadcrumb", () => {
    expect(CRUMBS.audit).toBe("Audit Log");
    expect(crumbLabel("/audit")).toBe("Audit Log");
    expect(crumbLabel("/audit/0192a3b4-5c6d-7e8f-9a0b-1c2d3e4f5a6b")).toBe(AUDIT_ENTRY_CRUMB);
    expect(AUDIT_ENTRY_CRUMB).toBe("Entry");
  });
});

describe("System health navigation (api-health-checker, decision 2)", () => {
  it("the entry shows only with admin.service_health, in Settings after Data collection", () => {
    const entry = NAV.find((e) => e.key === "system")!;
    expect(entry).toMatchObject({ href: "/system/overview", group: "settings", label: "System Health", functions: ["admin.service_health"] });
    // My Requests is for every signed-in login but the Super Administrator (design general-requests, decision 25)
    expect(navFor({ functions: ["admin.service_health"] }).map((e) => e.key)).toEqual(["dashboard", "requests", "system"]);
    for (const fn of ["admin.napix_refetch", "admin.masters_sync", "reports.state", "admin.data_load"] as const) {
      expect(navFor(only(fn)).map((e) => e.key)).not.toContain("system");
    }
    const keys = NAV.map((e) => e.key);
    expect(keys.indexOf("system")).toBe(keys.indexOf("data") + 1);
    expect(keys.indexOf("admin")).toBe(keys.indexOf("system") + 1);
    expect(crumbLabel("/system")).toBe("System Health");
    expect(crumbLabel("/system/district-court")).toBe("District Court APIs");
  });

  it("the page tabs and the old addresses (design system-health-tabs, decisions 1 and 2)", () => {
    expect(systemTabsFor({ functions: ["admin.service_health"] }).map((t) => t.key)).toEqual([
      "overview",
      "high-court",
      "district-court",
      "services",
    ]);
    expect(systemTabsFor({ functions: ["admin.service_health", "admin.masters_sync"] }).map((t) => t.key)).toContain("calls");
    expect(systemTabsFor({ functions: ["reports.state"] })).toEqual([]);
    const plain = { functions: ["admin.service_health"] as Permission[] };
    const reader = { functions: ["admin.service_health", "reports.state"] as Permission[] };
    expect(systemRedirect("", {}, plain)).toBe("/system/overview");
    expect(systemRedirect("#court", {}, plain)).toBe("/system/high-court");
    expect(systemRedirect("#services", {}, plain)).toBe("/system/services");
    expect(systemRedirect("#calls", {}, plain)).toBe("/system/overview");
    expect(systemRedirect("#calls", {}, reader)).toBe("/system/calls");
    expect(systemRedirect("", { api: "cnr", tab: "request" }, plain)).toBe("/system/high-court?api=cnr&tab=request");
    expect(systemRedirect("#court", { api: "token", tab: "token" }, plain)).toBe("/system/high-court?api=token&tab=token");
    expect(systemRedirect("", { api: "dc_cnr", tab: "docs" }, plain)).toBe("/system/district-court?api=dc_cnr&tab=docs");
    expect(OLD_SYSTEM_REDIRECTS).toEqual({
      "": "/system/overview",
      "#court": "/system/high-court",
      "#services": "/system/services",
      "#calls": "/system/calls",
    });
  });
});

describe("the one-level menu (design portal-ui-polish-2, decisions 14 and 15)", () => {
  const entry = (functions: Permission[], key: string) => navFor({ functions }).find((e) => e.key === key);
  const keys = (functions: Permission[], key: string) => entry(functions, key)?.children?.map((c) => c.key);

  it("four entries expand, each to its own pages; every other entry is a plain link", () => {
    const all = NAV.filter((e) => e.children).map((e) => e.key);
    expect(all).toEqual(["reports", "data", "system", "admin"]);
    expect(keys(["users.view", "access.manage_types", "offices.manage", "admin.designations", "admin.keywords", "admin.tickets"], "admin")).toEqual(
      ["users", "access", "offices", "designations", "mapping", "tickets"],
    );
    expect(keys(["admin.data_load"], "data")).toEqual(["overview", "collect", "automatic", "problems"]);
    expect(keys(["reports.state"], "data")).toEqual(["overview", "automatic", "problems", "ai-search"]);
    expect(keys(["reports.state"], "reports")).toEqual(["pending-cases", "hearings-disposals", "pending-actions", "data-health"]);
    // design system-health-tabs, decision 3: the children follow the page tabs, and Access Token
    expect(keys(["admin.service_health"], "system")).toEqual(["overview", "high-court", "district-court", "services", "token"]);
    // design data-collection-redesign, decision 3: Court Calls needs a health-reader function as well
    expect(keys(["admin.service_health", "reports.state"], "system")).toEqual([
      "overview",
      "high-court",
      "district-court",
      "services",
      "calls",
      "token",
    ]);
    expect(keys(["admin.service_health", "admin.data_load"], "system")).not.toContain("calls");
    for (const e of navFor({ functions: ["cases.view_scope", "cases.view_all", "cases.claim", "audit.view"] })) {
      if (!["reports", "data", "system", "admin"].includes(e.key)) expect(e.children, e.key).toBeUndefined();
    }
  });

  it("Data Health shows only with reports.state", () => {
    expect(keys(["reports.department"], "reports")).toEqual(["pending-cases", "hearings-disposals", "pending-actions"]);
    expect(keys(["reports.state"], "reports")).toContain("data-health");
  });

  it("Administration's children follow ADMIN_TABS' functions", () => {
    expect(keys(["admin.watchlist"], "admin")).toEqual(["mapping"]);
    expect(keys(["users.propose_head"], "admin")).toEqual(["designations", "tickets"]);
    const children = NAV.find((e) => e.key === "admin")!.children!;
    expect(children.map((c) => [c.key, c.href, c.functions])).toEqual(ADMIN_TABS.map((t) => [t.key, t.href, t.functions]));
  });

  it("an entry whose children are all hidden is a plain link", async () => {
    const { filterNav } = await import("./routes");
    const parent = {
      key: "x",
      label: "X",
      href: "/x",
      group: "settings" as const,
      functions: ["users.view"] as Permission[],
      built: true,
      children: [{ key: "a", label: "A", href: "/x/a", functions: ["offices.manage"] as Permission[] }],
    };
    const [plain] = filterNav([parent], { functions: ["users.view"] });
    expect(plain).toBeDefined();
    expect(plain!.children).toBeUndefined();
    expect(plain!.href).toBe("/x");
    const [full] = filterNav([parent], { functions: ["users.view", "offices.manage"] });
    expect(full!.children?.map((c) => c.key)).toEqual(["a"]);
  });

  it("no child has children (one level)", () => {
    for (const e of NAV) for (const c of e.children ?? []) expect("children" in c, `${e.key}/${c.key}`).toBe(false);
  });

  it("the /system children match by path, and Access Token by the api key", async () => {
    const { childActive, SYSTEM_SECTIONS } = await import("./routes");
    const by = Object.fromEntries(SYSTEM_SECTIONS.map((c) => [c.key, c]));
    expect(childActive(by.overview!, { pathname: "/system/overview" })).toBe(true);
    expect(childActive(by["high-court"]!, { pathname: "/system/high-court" })).toBe(true);
    expect(childActive(by["high-court"]!, { pathname: "/system/high-court", search: "?api=cnr&tab=request" })).toBe(true);
    expect(childActive(by["high-court"]!, { pathname: "/system/high-court", search: "?api=token&tab=token" })).toBe(false);
    expect(childActive(by.token!, { pathname: "/system/high-court", search: "?api=token&tab=token" })).toBe(true);
    expect(childActive(by.token!, { pathname: "/system/high-court" })).toBe(false);
    expect(childActive(by["district-court"]!, { pathname: "/system/district-court", search: "?api=dc_cnr" })).toBe(true);
    expect(childActive(by.calls!, { pathname: "/system/calls" })).toBe(true);
    expect(childActive(by.services!, { pathname: "/system/calls" })).toBe(false);
    expect(by.token!.href).toBe("/system/high-court?api=token&tab=token");
  });

  it("a child is active when the path starts with its href; its parent is then on the path", async () => {
    const { activeChild, onPath } = await import("./routes");
    const admin = entry(["users.view", "offices.manage"], "admin")!;
    expect(activeChild(admin, { pathname: "/admin/offices/EDU" })).toBe("offices");
    expect(onPath(admin, { pathname: "/admin/offices/EDU" })).toBe(true);
    expect(onPath(admin, { pathname: "/inbox" })).toBe(false);
  });
});

describe("the Insights entry (design state-insights, decisions 32, 34 and 35)", () => {
  const groupOf = (me: { functions: Permission[] }) =>
    navFor(me)
      .filter((e) => e.group === "oversight")
      .map((e) => e.key);

  it("is the first Oversight entry and shows with either Insights function", () => {
    expect(groupOf({ functions: ["insights.state", "reports.state", "audit.view"] })[0]).toBe("insights");
    expect(groupOf({ functions: ["insights.department"] })).toEqual(["insights"]);
    expect(groupOf({ functions: ["reports.state"] })).not.toContain("insights");
    expect(NAV.find((e) => e.key === "insights")!.href).toBe("/insights");
  });

  it("Insights Groups is in Administration for its reserved function alone; Names in Cause Titles with Keywords", () => {
    expect(keys(adminTabsFor(only("admin.insights_groups")))).toEqual(["insights-groups"]);
    expect(keys(adminTabsFor(only("admin.keywords")))).not.toContain("insights-groups");
    expect(MAPPING_TABS.find((t) => t.key === "title-names")!.functions).toEqual(["admin.keywords"]);
    expect(crumbLabel("/insights")).toBe("Insights");
    expect(crumbLabel("/admin/insights-groups")).toBe("Insights Groups");
    expect(crumbLabel("/admin/mapping/title-names")).toBe("Names in Cause Titles");
  });
});
