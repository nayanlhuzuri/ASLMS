import { describe, expect, it } from "vitest";

import { SCOPES_ONE, SCOPES_STATE } from "@/test/insightsFixtures";

import {
  bandToggled,
  chartSummary,
  chipRemoved,
  clearedAll,
  complianceSelected,
  complianceToggled,
  datesOutOfOrder,
  datesSet,
  exportHref,
  filterQuery,
  fittedToViewer,
  HEADLINE_FILTERS,
  HEADLINE_ORDER,
  headlineClicked,
  headlineSelected,
  holderToggled,
  insightsHref,
  insightsParams,
  monthRange,
  quickDated,
  saveFields,
  savedFields,
  shortLabel,
  tickLabel,
  toggled,
  trendClicked,
  viewSet,
} from "./insights";

describe("the Insights address (design state-insights, decisions 24 and 32)", () => {
  it("keeps only the API's parameters, in a stable order, and drops empty ones", () => {
    expect(insightsParams({ junk: "x", kind: "contempt", scope: "state", page: "2", next: "" })).toEqual({
      scope: "state",
      kind: "contempt",
      page: "2",
    });
    expect(insightsHref({ kind: "contempt", next: "within_7" })).toBe("/insights?kind=contempt&next=within_7");
    expect(filterQuery({ kind: "wp", page: "3", sort: "registered", from: "2026-01-01" })).toEqual({ kind: "wp", from: "2026-01-01" });
  });

  it("a click sets a dimension and a second click on the same value removes it; any change goes back to page 1", () => {
    const once = toggled({ page: "4" }, "kind", "contempt");
    expect(once).toEqual({ kind: "contempt" });
    expect(toggled(once, "kind", "contempt")).toEqual({});
    expect(toggled(once, "kind", "wp")).toEqual({ kind: "wp" });
  });

  it("a department band sets dept and band together, the same pair again removes both", () => {
    const set = bandToggled({}, "EDU", "likely");
    expect(set).toEqual({ dept: "EDU", band: "likely" });
    expect(bandToggled(set, "EDU", "likely")).toEqual({});
    expect(bandToggled(set, "EDU", "claimed")).toEqual({ dept: "EDU", band: "claimed" });
    expect(bandToggled(set, "EDU", null)).toEqual({ dept: "EDU" });
    expect(toggled(set, "dept", "HEALTH")).toEqual({ dept: "HEALTH" });
  });

  it("a holder sets holder and action=overdue as two filters; the same holder again removes the holder only", () => {
    const set = holderToggled({}, "EDU-DSE");
    expect(set).toEqual({ holder: "EDU-DSE", action: "overdue" });
    expect(holderToggled(set, "EDU-DSE")).toEqual({ action: "overdue" });
  });

  it("removing a chip takes its companions; Clear All keeps the view, the switch and the toggles", () => {
    const p = { scope: "state", status: "all", state_only: "false", kind: "wp", dept: "EDU", band: "named", date_of: "registration", from: "2026-01-01", to: "2026-02-01" };
    expect(chipRemoved(p, "dept")).not.toHaveProperty("band");
    const noDates = chipRemoved(p, "date_of");
    for (const k of ["date_of", "from", "to"]) expect(noDates).not.toHaveProperty(k);
    expect(clearedAll(p)).toEqual({ scope: "state", status: "all", state_only: "false" });
  });

  it("a view change drops filters that belong to the other scope", () => {
    expect(viewSet({ scope: "state", dept: "EDU", band: "likely", unit: "X" }, "scope", "department")).toEqual({ scope: "department" });
    expect(viewSet({ status: "all" }, "status", null)).toEqual({});
  });

  it("the headline figures set their filters, and Cases sets none", () => {
    expect(headlineClicked({}, "contempt")).toEqual({ kind: "contempt" });
    expect(headlineClicked({ kind: "contempt" }, "contempt")).toEqual({});
    expect(headlineClicked({}, "over_5_years")).toEqual({ age: "over_5" });
    expect(headlineClicked({}, "hearing_7_days")).toEqual({ next: "within_7" });
    expect(headlineClicked({}, "not_claimed")).toEqual({ action: "not_claimed" });
    expect(headlineClicked({}, "cases")).toBeNull();
    expect(headlineSelected({ next: "within_7" }, "hearing_7_days")).toBe(true);
  });

  it("the headline has five figures, State Cases left out (design filter-loading, decision 4)", () => {
    expect(HEADLINE_ORDER).toEqual(["cases", "contempt", "over_5_years", "hearing_7_days", "not_claimed"]);
    expect(HEADLINE_FILTERS.state_cases).toBeUndefined();
    expect(headlineClicked({ state_only: "false" }, "state_cases")).toBeNull();
    expect(headlineSelected({}, "state_cases")).toBe(false);
  });

  it("a month of the trend sets Date Of to that month; the same month again clears the dates", () => {
    expect(monthRange("2026-02")).toEqual({ from: "2026-02-01", to: "2026-02-28" });
    const set = trendClicked({}, "2026-10", "registration");
    expect(set).toEqual({ date_of: "registration", from: "2026-10-01", to: "2026-10-31" });
    expect(trendClicked(set, "2026-10", "registration")).toEqual({});
    expect(trendClicked(set, "2026-10", "disposal")).toMatchObject({ date_of: "disposal" });
  });

  it("the quick dates fill Date Of, From and To", () => {
    const today = "2026-11-19";
    expect(quickDated({}, "last_30", today)).toEqual({ date_of: "registration", from: "2026-10-20", to: today });
    expect(quickDated({ date_of: "disposal" }, "this_year", today)).toEqual({ date_of: "disposal", from: "2026-01-01", to: today });
    expect(quickDated({}, "next_7", today)).toEqual({ date_of: "next_hearing", from: today, to: "2026-11-26" });
    expect(quickDated({}, "next_30", today)).toEqual({ date_of: "next_hearing", from: today, to: "2026-12-19" });
    expect(quickDated({ date_of: "registration", from: "a", to: "b", kind: "wp" }, "clear", today)).toEqual({ kind: "wp" });
  });

  it("the date bar applies the three together and refuses From after To", () => {
    expect(datesSet({}, "latest_order", "2026-01-01", "")).toEqual({ date_of: "latest_order", from: "2026-01-01" });
    expect(datesSet({ date_of: "registration", from: "x" }, "registration", "", "")).toEqual({});
    expect(datesOutOfOrder("2026-02-01", "2026-01-01")).toBe(true);
    expect(datesOutOfOrder("2026-01-01", "")).toBe(false);
  });
});

describe("the export address and the kept fields (decisions 27 and 33)", () => {
  it("carries exactly the filters, the sort, the format and the fields", () => {
    expect(exportHref({ kind: "contempt", page: "3" }, "pdf", ["case_no", "cnr"], "registered")).toBe(
      "/api/backend/insights/export?kind=contempt&sort=registered&format=pdf&fields=case_no%2Ccnr",
    );
  });

  it("keeps the choice in the browser and ignores anything unreadable", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    expect(savedFields(storage)).toBeNull();
    saveFields(["case_no", "status"], storage);
    expect(savedFields(storage)).toEqual(["case_no", "status"]);
    store.set("aslms.insights.export", "{oops");
    expect(savedFields(storage)).toBeNull();
  });
});

describe("chart words (decision 31)", () => {
  it("the selected bar's label carries a tick; long labels are shortened", () => {
    expect(tickLabel("Contempt", true)).toBe("✓ Contempt");
    expect(tickLabel("Contempt", false)).toBe("Contempt");
    expect(shortLabel("Department of School Education, Government of Assam", 20)).toBe("Department of Schoo…");
  });

  it("the accessible summary names the buckets and their counts", () => {
    expect(chartSummary("Next Hearing", [{ label: "Today", count: 4 }, { label: "Tomorrow", count: 2 }], String)).toBe(
      "Next Hearing: Today 4, Tomorrow 2",
    );
    expect(chartSummary("Posts", [], String)).toBe("Posts: no cases");
  });
});

describe("the Compliance click (design state-insights-followups, decision 6)", () => {
  it("keeps a department and Claimed already selected and adds the compliance filter", () => {
    const params = { dept: "EDU", band: "claimed", kind: "contempt", page: "2" };
    expect(complianceToggled(params, "EDU", "overdue", true)).toEqual({
      dept: "EDU",
      band: "claimed",
      kind: "contempt",
      compliance: "overdue",
    });
  });

  it("a second click removes the compliance filter only", () => {
    const params = { dept: "EDU", band: "claimed", compliance: "overdue", page: "3" };
    expect(complianceSelected(params, "EDU", "overdue", true)).toBe(true);
    expect(complianceToggled(params, "EDU", "overdue", true)).toEqual({ dept: "EDU", band: "claimed" });
  });

  it("another department replaces the department and sets Claimed", () => {
    const params = { dept: "EDU", band: "claimed", compliance: "overdue" };
    expect(complianceSelected(params, "HEALTH", "overdue", true)).toBe(false);
    expect(complianceToggled(params, "HEALTH", "overdue", true)).toEqual({
      dept: "HEALTH",
      band: "claimed",
      compliance: "overdue",
    });
  });

  it("another band of the same department becomes Claimed, and is not shown as pressed", () => {
    const params = { dept: "EDU", band: "likely", compliance: "overdue" };
    expect(complianceSelected(params, "EDU", "overdue", true)).toBe(false);
    expect(complianceToggled(params, "EDU", "overdue", true)).toEqual({
      dept: "EDU",
      band: "claimed",
      compliance: "overdue",
    });
  });

  it("the department scope toggles the compliance filter only", () => {
    expect(complianceToggled({ unit: "EDU-DSE", page: "2" }, "EDU", "due_soon", false)).toEqual({
      unit: "EDU-DSE",
      compliance: "due_soon",
    });
    const on = { unit: "EDU-DSE", compliance: "due_soon", page: "4" };
    expect(complianceSelected(on, "EDU", "due_soon", false)).toBe(true);
    expect(complianceToggled(on, "EDU", "due_soon", false)).toEqual({ unit: "EDU-DSE" });
  });

  it("drops the page every time", () => {
    for (const state of [true, false]) {
      expect(complianceToggled({ page: "5" }, "EDU", "overdue", state).page).toBeUndefined();
      expect(complianceToggled({ page: "5", compliance: "overdue", dept: "EDU", band: "claimed" }, "EDU", "overdue", state).page).toBeUndefined();
    }
  });
});

describe("a shared link fitted to the viewer (design state-insights-followups, decision 7)", () => {
  it("drops the State view for a viewer who is not State-wide", () => {
    const fit = fittedToViewer({ scope: "state", kind: "contempt" }, SCOPES_ONE);
    expect(fit).toEqual({ params: { kind: "contempt" }, viewReplaced: true, filtersDropped: false });
  });

  it("drops another department for a department-only viewer, keeps it for a State-wide viewer", () => {
    const link = { scope: "department", department: "HEALTH", age: "over_5" };
    expect(fittedToViewer(link, SCOPES_ONE)).toEqual({ params: { age: "over_5" }, viewReplaced: true, filtersDropped: false });
    expect(fittedToViewer({ department: "HEALTH", age: "over_5" }, SCOPES_ONE).viewReplaced).toBe(true);
    const wide = { ...SCOPES_STATE, departments: [{ code: "EDU", name: "School Education" }] };
    const kept = fittedToViewer(link, wide);
    expect(kept.params).toBe(link);
    expect(kept.viewReplaced || kept.filtersDropped).toBe(false);
  });

  it("drops dept and band in a department view, whether the scope is given or the default", () => {
    expect(fittedToViewer({ dept: "HEALTH", band: "claimed", kind: "wp" }, SCOPES_ONE)).toEqual({
      params: { kind: "wp" },
      viewReplaced: false,
      filtersDropped: true,
    });
    expect(fittedToViewer({ scope: "department", department: "EDU", dept: "HEALTH" }, SCOPES_ONE)).toEqual({
      params: { scope: "department", department: "EDU" },
      viewReplaced: false,
      filtersDropped: true,
    });
    expect(fittedToViewer({ scope: "state", dept: "EDU", band: "likely" }, SCOPES_ONE)).toEqual({
      params: {},
      viewReplaced: true,
      filtersDropped: true,
    });
  });

  it("drops the unit in the State view", () => {
    expect(fittedToViewer({ unit: "EDU-DSE", kind: "wp" }, SCOPES_STATE)).toEqual({
      params: { kind: "wp" },
      viewReplaced: false,
      filtersDropped: true,
    });
    expect(fittedToViewer({ scope: "state", unit: "EDU-DSE" }, SCOPES_STATE).params).toEqual({ scope: "state" });
    // a State-wide viewer opening a department view keeps its unit
    const dept = { scope: "department", department: "EDU", unit: "EDU-DSE" };
    expect(fittedToViewer(dept, SCOPES_STATE).params).toBe(dept);
  });

  it("keeps every other filter", () => {
    const link = {
      scope: "state",
      status: "all",
      state_only: "false",
      include_ia: "true",
      kind: "contempt",
      age: "over_5",
      next: "within_7",
      filed: "2025",
      post: "secretary",
      subject: "service_state",
      counsel: "GA, ASSAM",
      outcome: "dismissed",
      action: "overdue",
      compliance: "overdue",
      holder: "EDU-DSE",
      date_of: "registration",
      from: "2026-01-01",
      to: "2026-06-30",
      sort: "registered",
      page: "2",
    };
    const fit = fittedToViewer(link, SCOPES_ONE);
    const expected: Record<string, string> = { ...link };
    delete expected.scope;
    expect(fit.params).toEqual(expected);
    expect(fit.viewReplaced).toBe(true);
  });

  it("an own-view link comes back unchanged with both flags false", () => {
    for (const [link, scopes] of [
      [{ kind: "contempt" }, SCOPES_ONE],
      [{ scope: "department", department: "EDU", unit: "EDU-DSE" }, SCOPES_ONE],
      [{ scope: "state", dept: "EDU", band: "claimed" }, SCOPES_STATE],
      [{ dept: "EDU" }, SCOPES_STATE],
    ] as const) {
      const fit = fittedToViewer(link, scopes);
      expect(fit.params).toBe(link);
      expect(fit.viewReplaced).toBe(false);
      expect(fit.filtersDropped).toBe(false);
    }
  });

  it("changes nothing with a scopes default of null, or before scopes has answered", () => {
    const none = { state: false, departments: [], default: { scope: null, department: null } };
    const link = { scope: "state", dept: "EDU", unit: "X" };
    expect(fittedToViewer(link, none).params).toBe(link);
    expect(fittedToViewer(link, undefined)).toEqual({ params: link, viewReplaced: false, filtersDropped: false });
  });
});
