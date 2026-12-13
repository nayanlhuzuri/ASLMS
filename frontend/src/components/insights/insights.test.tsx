import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { nav, resetNav } from "@/test/nav";
import { caseItem, casesPage, FIELDS, overview, SCOPES_ONE, SCOPES_STATE } from "@/test/insightsFixtures";
import { resetRecharts } from "@/test/rechartsMock";
import { browserApi, json, renderWithClient, type BrowserCall } from "@/test/render";

import { CaseList, stateWords } from "./CaseList";
import { InsightsPage } from "./InsightsPage";

vi.mock("recharts", async () => (await import("@/test/rechartsMock")).rechartsModule);

const overviewCalls = (calls: BrowserCall[]) => calls.filter((c) => c.method === "GET" && /^\/insights(\?|$)/.test(c.path));
const queryOf = (call: BrowserCall) => new URL(call.path, "http://x").searchParams;

function routes(extra: Record<string, unknown> = {}) {
  return browserApi({
    "GET /insights/scopes": SCOPES_STATE,
    "GET /insights": overview(),
    "GET /insights/cases": casesPage([caseItem(1)]),
    "GET /insights/fields": FIELDS,
    "GET /reference/offices": { items: [] },
    ...extra,
  });
}

beforeEach(() => {
  resetNav("/insights");
  resetRecharts();
});

describe("the Insights page (design state-insights, decisions 31 and 32)", () => {
  it("reads the filters from the URL and writes every change back with router.replace", async () => {
    const api = routes();
    const { rerender } = renderWithClient(<InsightsPage params={{ kind: "contempt", junk: "x" }} />);
    await screen.findByRole("button", { name: /Over 5 Years/ });
    expect(queryOf(overviewCalls(api.calls)[0]!).get("kind")).toBe("contempt");
    expect(queryOf(overviewCalls(api.calls)[0]!).has("junk")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: /Over 5 Years/ }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?kind=contempt&age=over_5", { scroll: false });
    // Back: the address changes under the page, and the page follows it
    rerender(<InsightsPage params={{}} />);
    await waitFor(() => expect(queryOf(overviewCalls(api.calls).at(-1)!).toString()).toBe(""));
  });

  it("a headline figure sets its filter and a second click removes it", async () => {
    routes();
    renderWithClient(<InsightsPage params={{}} />);
    const contempt = await screen.findByRole("button", { name: /Contempt Cases/ });
    expect(contempt).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(contempt);
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?kind=contempt", { scroll: false });
    expect(screen.getByRole("button", { name: /Contempt Cases/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: /Contempt Cases/ }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights", { scroll: false });
  });

  it("each headline figure sets its own filter; Cases sets none", async () => {
    routes();
    renderWithClient(<InsightsPage params={{}} />);
    await userEvent.click(await screen.findByRole("button", { name: /Hearing in Next 7 Days/ }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?next=within_7", { scroll: false });
    await userEvent.click(screen.getByRole("button", { name: /Not Claimed by Any Department/ }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?next=within_7&action=not_claimed", { scroll: false });
    expect(screen.getByRole("button", { name: /^Cases/ })).toBeDisabled();
  });

  it("a chip's removal and Clear All", async () => {
    routes({
      "GET /insights": overview({
        chips: [
          { param: "kind", value: "contempt", label: "Kind: Contempt" },
          { param: "dept", value: "EDU", label: "School Education · Likely" },
        ],
      }),
    });
    renderWithClient(<InsightsPage params={{ status: "all", kind: "contempt", dept: "EDU", band: "likely" }} />);
    await userEvent.click(await screen.findByRole("button", { name: "Remove filter School Education · Likely" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?status=all&kind=contempt", { scroll: false });
    await userEvent.click(screen.getByRole("button", { name: "Clear All" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?status=all", { scroll: false });
  });

  it("shows the view switch only when there is more than one choice", async () => {
    routes({ "GET /insights/scopes": SCOPES_ONE });
    const first = renderWithClient(<InsightsPage params={{}} />);
    await screen.findByRole("button", { name: /Contempt Cases/ });
    expect(screen.queryByRole("combobox", { name: "View" })).toBeNull();
    first.unmount();
    routes();
    renderWithClient(<InsightsPage params={{}} />);
    const view = await screen.findByRole("combobox", { name: "View" });
    expect(within(view).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Whole State",
      "School Education",
      "Health and Family Welfare",
    ]);
    await userEvent.selectOptions(view, "department:HEALTH");
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?scope=department&department=HEALTH", { scroll: false });
  });

  it("asks once after the changes settle and cancels the earlier request", async () => {
    let first: AbortSignal | undefined;
    const api = browserApi({
      "GET /insights/scopes": SCOPES_STATE,
      "GET /insights/cases": casesPage([]),
      "GET /reference/offices": { items: [] },
    });
    // the first overview never answers; later ones do
    api.fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      api.calls.push({ method: (init?.method ?? "GET").toUpperCase(), url, path: url.replace("/api/backend", ""), body: undefined });
      if (/\/insights\/scopes/.test(url)) return json(200, SCOPES_STATE);
      if (/\/insights\/cases/.test(url)) return json(200, casesPage([]));
      if (/\/insights(\?|$)/.test(url)) {
        if (!first) {
          first = init?.signal ?? undefined;
          return new Promise<Response>(() => undefined);
        }
        return json(200, overview());
      }
      return json(404, {});
    });
    renderWithClient(<InsightsPage params={{}} />);
    await waitFor(() => expect(overviewCalls(api.calls)).toHaveLength(1));
    const group = screen.getByRole("radiogroup", { name: "Cases" });
    await userEvent.click(within(group).getByRole("radio", { name: "Disposed" }));
    await userEvent.click(within(group).getByRole("radio", { name: "All" }));
    await screen.findByRole("button", { name: /Contempt Cases/ });
    const asked = overviewCalls(api.calls);
    expect(asked).toHaveLength(2);
    expect(queryOf(asked[1]!).get("status")).toBe("all");
    expect(first?.aborted).toBe(true);
  });

  it("says so when no case matches", async () => {
    routes({
      "GET /insights": overview({ headline: { ...overview().headline, cases: 0 } }),
      "GET /insights/cases": casesPage([]),
    });
    renderWithClient(<InsightsPage params={{ kind: "contempt" }} />);
    expect((await screen.findAllByText("No case matches this selection.")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("heading", { name: "Next Hearing" })).toBeNull();
  });

  it("a slow selection says to narrow it, with Try Again", async () => {
    const api = routes({
      "GET /insights": json(503, { detail: { code: "insights_timeout", message: "the statement timed out" } }),
    });
    renderWithClient(<InsightsPage params={{}} />);
    expect(await screen.findByText("This selection took too long. Narrow it and try again.")).toBeInTheDocument();
    const before = overviewCalls(api.calls).length;
    await act(async () => {
      await userEvent.click(screen.getByRole("button", { name: "Try Again" }));
    });
    expect(overviewCalls(api.calls).length).toBe(before + 1);
  });

  it("the toggles and the status switch keep their defaults out of the URL", async () => {
    routes();
    renderWithClient(<InsightsPage params={{}} />);
    await screen.findByRole("button", { name: /Contempt Cases/ });
    await userEvent.click(screen.getByRole("checkbox", { name: "State Cases Only" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?state_only=false", { scroll: false });
    await userEvent.click(screen.getByRole("checkbox", { name: "Include Interlocutory Applications" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?state_only=false&include_ia=true", { scroll: false });
  });

  it("the quick dates fill Date Of, From and To", async () => {
    routes();
    renderWithClient(<InsightsPage params={{}} />);
    await userEvent.click(screen.getByRole("button", { name: "Next 7 Days (Hearing)" }));
    const last = nav.replace.mock.calls.at(-1)![0] as string;
    expect(last).toMatch(/^\/insights\?date_of=next_hearing&from=\d{4}-\d\d-\d\d&to=\d{4}-\d\d-\d\d$/);
  });

  it("prints the coverage and the applications counted inside their main case", async () => {
    routes();
    renderWithClient(<InsightsPage params={{}} />);
    expect(await screen.findByText(/^14 pending interlocutory applications are counted inside their main case \(2 whose/)).toBeInTheDocument();
  });
});

/** A headline figure's button by its label (the figure's number is part of its name). */
const figureButtons = () => screen.getAllByRole("button").filter((b) => b.hasAttribute("data-figure"));

describe("the headline and the updating state (design filter-loading, decisions 1 to 4)", () => {
  it("shows five figures in order, no State Cases, and Cases says what it counts", async () => {
    routes();
    const { rerender } = renderWithClient(<InsightsPage params={{}} />);
    await screen.findByRole("button", { name: /Contempt Cases/ });
    expect(figureButtons().map((b) => b.getAttribute("data-figure"))).toEqual([
      "cases",
      "contempt",
      "over_5_years",
      "hearing_7_days",
      "not_claimed",
    ]);
    expect(screen.queryByText("State Cases")).toBeNull();
    expect(screen.getByRole("button", { name: /^Cases \(State Cases Only\)/ })).toBeDisabled();
    expect(screen.getByText(/A selected figure shows the same number as Cases/)).toBeInTheDocument();
    rerender(<InsightsPage params={{ state_only: "false" }} />);
    expect(await screen.findByRole("button", { name: /^Cases \(All Cases\)/ })).toBeInTheDocument();
  });

  it("clicking a figure still sets and clears its filter", async () => {
    routes();
    renderWithClient(<InsightsPage params={{}} />);
    await userEvent.click(await screen.findByRole("button", { name: /Over 5 Years/ }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?age=over_5", { scroll: false });
    await userEvent.click(screen.getByRole("button", { name: /Over 5 Years/ }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights", { scroll: false });
  });

  it("a filter change keeps the earlier figures and rows, shows the updating state from the click, then the new ones", async () => {
    let release: (() => void) | null = null;
    routes({
      "GET /insights": (call: BrowserCall) =>
        queryOf(call).get("kind") === "contempt"
          ? new Promise((resolve) => {
              release = () => resolve(overview({ headline: { ...overview().headline, cases: 12 } }));
            })
          : overview(),
      "GET /insights/cases": (call: BrowserCall) =>
        queryOf(call).get("kind") === "contempt" ? casesPage([caseItem(7)]) : casesPage([caseItem(1)]),
    });
    renderWithClient(<InsightsPage params={{}} />);
    const table = await screen.findByRole("table", { name: "Cases in This Selection" });
    expect(within(table).getByRole("link", { name: "WP(C)/1/2026" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Contempt Cases/ }));
    // the debounce has not sent the request yet, and the state already shows (decision 3)
    await waitFor(() => expect(document.querySelectorAll("[data-updating-bar]").length).toBeGreaterThanOrEqual(3));
    expect(screen.queryByText("Loading…")).toBeNull();
    expect(screen.getByRole("button", { name: /^Cases/ })).toHaveTextContent("120");
    expect(within(screen.getByRole("table", { name: "Cases in This Selection" })).getByRole("link", { name: "WP(C)/1/2026" })).toBeInTheDocument();
    // the figures and bars are filters, so they stay clickable; the case list does not
    expect(screen.getByRole("button", { name: /Contempt Cases/ }).closest("[data-stale]")).toHaveAttribute("data-stale", "interactive");
    expect(screen.getByRole("table", { name: "Cases in This Selection" }).closest("[data-stale]")).toHaveAttribute("data-stale", "");
    await waitFor(() => expect(release).not.toBeNull());
    await act(async () => release!());
    expect(await screen.findByRole("button", { name: /^Cases.*12/ })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("link", { name: "WP(C)/7/2026" })).toBeInTheDocument());
    await waitFor(() => expect(document.querySelector("[data-updating-bar]")).toBeNull());
    expect(document.querySelector("[aria-busy]")).toBeNull();
  });
});

/** The overview a department scope answers: By Unit, no By Department and no scorecard (as the server answers it). */
function departmentOverview(extra: Parameters<typeof overview>[0] = {}) {
  return overview({
    scope: { kind: "department", department: { code: "EDU", name: "School Education" } },
    departments: null,
    units: [{ code: "none", name: "Not Yet Assigned to a Unit", claimed: 5 }],
    department_bands: { claimed: 5, likely: 40, named: 20 },
    accountability: { ...overview().accountability, scorecard: null },
    ...extra,
  });
}

const VIEW_NOTE = "The view in this link is not open to you, so your own view is shown: School Education.";
const FILTERS_NOTE = "Filters in this link that do not apply to this view were left out.";

describe("a shared link fitted to the viewer (design state-insights-followups, decision 7)", () => {
  it("a department-only viewer opening a State link sees their own view, the note and Clear Filters", async () => {
    const api = routes({ "GET /insights/scopes": SCOPES_ONE, "GET /insights": departmentOverview() });
    renderWithClient(<InsightsPage params={{ scope: "state", kind: "contempt" }} />);
    expect(await screen.findByText(VIEW_NOTE)).toBeInTheDocument();
    expect(screen.queryByText(FILTERS_NOTE)).toBeNull();
    await screen.findByRole("button", { name: /Contempt Cases/ });
    expect(nav.replace).toHaveBeenCalledWith("/insights?kind=contempt", { scroll: false });
    const asked = overviewCalls(api.calls);
    expect(asked.length).toBeGreaterThan(0);
    expect(asked.every((c) => queryOf(c).toString() === "kind=contempt")).toBe(true);
    // no request of any kind ever carried the State view
    expect(api.calls.some((c) => queryOf(c).get("scope") === "state")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Clear Filters" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/insights", { scroll: false });
    expect(screen.queryByText(VIEW_NOTE)).toBeNull();
  });

  it("State filters in a link opened in a department view: the filters sentence only", async () => {
    const api = routes({ "GET /insights/scopes": SCOPES_ONE, "GET /insights": departmentOverview() });
    renderWithClient(<InsightsPage params={{ dept: "HEALTH", band: "claimed" }} />);
    expect(await screen.findByText(FILTERS_NOTE)).toBeInTheDocument();
    expect(screen.queryByText(VIEW_NOTE)).toBeNull();
    await screen.findByRole("button", { name: /Contempt Cases/ });
    expect(nav.replace).toHaveBeenCalledWith("/insights", { scroll: false });
    expect(api.calls.some((c) => queryOf(c).has("dept") || queryOf(c).has("band"))).toBe(false);
  });

  it("a refused view when scopes is out of date: one refit to the default view, then the banner, with no loop", async () => {
    let refusals = 0;
    const refuse = () => {
      refusals += 1;
      return json(403, { detail: { code: "department_not_yours", message: "not yours" } });
    };
    const api = routes({ "GET /insights": refuse });
    renderWithClient(<InsightsPage params={{ scope: "department", department: "NOPE" }} />);
    expect(await screen.findByText(/The view in this link is not open to you, so your own view is shown: Whole State\./)).toBeInTheDocument();
    expect(await screen.findByText("That department's Insights are not open to you.")).toBeInTheDocument();
    expect(nav.replace).toHaveBeenCalledWith("/insights", { scroll: false });
    const asked = overviewCalls(api.calls).map((c) => queryOf(c).toString());
    expect(asked).toEqual(["scope=department&department=NOPE", ""]);
    // no further request after the second refusal
    await new Promise((r) => setTimeout(r, 400));
    expect(overviewCalls(api.calls)).toHaveLength(2);
    expect(refusals).toBe(2);
  });

  it("an own-view link shows no note and asks as it is", async () => {
    const api = routes();
    renderWithClient(<InsightsPage params={{ scope: "state", dept: "EDU", band: "claimed" }} />);
    await screen.findByRole("button", { name: /Contempt Cases/ });
    expect(screen.queryByRole("button", { name: "Clear Filters" })).toBeNull();
    expect(queryOf(overviewCalls(api.calls)[0]!).toString()).toBe("scope=state&dept=EDU&band=claimed");
  });
});

describe("the Compliance click (design state-insights-followups, decision 6)", () => {
  it("View As Table in the State scope: EDU Overdue keeps the department and Claimed already selected", async () => {
    const api = routes();
    renderWithClient(<InsightsPage params={{ dept: "EDU", band: "claimed" }} />);
    const card = (await screen.findByRole("heading", { name: "Compliance with Court Directions" })).closest("section")!;
    await userEvent.click(within(card).getByRole("button", { name: "View As Table" }));
    const cell = within(card).getByRole("button", { name: "Show only School Education · Overdue" });
    expect(cell).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(cell);
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?dept=EDU&band=claimed&compliance=overdue", { scroll: false });
    await waitFor(() =>
      expect(queryOf(overviewCalls(api.calls).at(-1)!).toString()).toBe("dept=EDU&band=claimed&compliance=overdue"),
    );
    const pressed = within(card).getByRole("button", { name: "Remove the filter School Education · Overdue" });
    expect(pressed).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(pressed);
    expect(nav.replace).toHaveBeenLastCalledWith("/insights?dept=EDU&band=claimed", { scroll: false });
  });
});

describe("the case list (decision 26)", () => {
  it("shows who has each case, the state-case words and the applications, 20 a page", async () => {
    const api = routes({
      "GET /insights/cases": casesPage(
        [
          caseItem(1, {
            who: { kind: "recommended", text: "Not Claimed · Recommended to School Education and 2 more", recommended_to: "EDU", more: 2 },
            applications_pending: 3,
          }),
          caseItem(2, { phrases_unmapped: ["FINANCE"], state_case: false, state_basis: [] }),
        ],
        45,
      ),
    });
    const onChange = vi.fn();
    renderWithClient(<CaseList params={{ kind: "wp" }} settledFilters="?kind=wp" onChange={onChange} />);
    const table = await screen.findByRole("table", { name: "Cases in This Selection" });
    expect(within(table).getByRole("link", { name: "WP(C)/1/2026" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2026-000001");
    expect(within(table).getByText("State Case: Yes (Parties, Counsel Code)")).toBeInTheDocument();
    expect(within(table).getByText("Applications Pending: 3")).toBeInTheDocument();
    expect(within(table).getByText(/Recommended to/)).toHaveTextContent("and 2 more");
    expect(within(table).getByText("As read: FINANCE")).toBeInTheDocument();
    expect(screen.getByText("45 cases")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(onChange).toHaveBeenLastCalledWith({ kind: "wp", page: "2" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Sort By" }), "registered");
    expect(onChange).toHaveBeenLastCalledWith({ kind: "wp", sort: "registered" });
    expect(api.calls.find((c) => c.path.startsWith("/insights/cases"))!.path).toBe("/insights/cases?kind=wp");
  });

  it("names the bases in words", () => {
    expect(stateWords({ state_case: true, state_basis: ["officer", "title", "claimed"] })).toBe("Yes (Officer Named, Cause Title, Claimed)");
    expect(stateWords({ state_case: false, state_basis: [] })).toBe("No");
  });
});
