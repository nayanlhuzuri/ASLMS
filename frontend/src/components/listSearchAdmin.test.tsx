/**
 * Search and sort on Administration and the other pages (design list-search, round 3: decisions 19-24, 34; the
 * frontend tests of round 3). Each list narrows and orders where the design says, in the browser or on the server, and
 * a court answer is never asked for again.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  CaseSearchItem,
  CourtSearchOut,
  DashboardState,
  DepartmentCustodySummary,
  MembershipFunctions,
  OfficeNode,
  Permission,
  PermissionInfo,
  UserOut,
} from "@/lib/api/types";
import { nav, resetNav } from "@/test/nav";
import { browserApi, json, labels, makeMe, renderWithClient } from "@/test/render";

import { Designations } from "./admin/Designations";
import { filterTree } from "./admin/Offices";
import { TicketsList } from "./admin/Tickets";
import { MembershipFunctionsPanel } from "./admin/UserDetail";
import { UsersList } from "./admin/Users";
import { hearingTexts } from "./calendar/DepartmentHearings";
import { StateBlock } from "./dashboard/Blocks";
import { DepartmentSummary } from "./files/TrackingSummary";
import { CourtSearch, sortCourtItems } from "./search/CourtSearch";
import { CourtCalls } from "./system/CourtCalls";

beforeEach(() => {
  resetNav("/");
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function rowTexts(table: HTMLElement, column = 0): string[] {
  return within(table)
    .getAllByRole("row")
    .slice(1)
    .map((r) => (r.querySelectorAll("th, td")[column]?.textContent ?? "").trim());
}

describe("Designations in the browser (decision 23)", () => {
  const rows = Array.from({ length: 12 }, (_, i) => ({
    id: `d-${i}`,
    code: `C${String(i).padStart(2, "0")}`,
    name: i === 7 ? "Joint Secretary" : `Officer ${i}`,
    sort_order: 100 - i,
    is_active: true,
  }));

  it("searches above 10 rows, counts the matches and sorts by Code", async () => {
    browserApi({ "GET /me": makeMe(["users.view", "admin.designations"], "super_admin"), "GET /admin/designations": rows });
    renderWithClient(<Designations />);
    const table = await screen.findByRole("table", { name: "Designations" });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search Designations" }), "joint");
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(2));
    expect(screen.getByText("1 of 12 designations")).toBeInTheDocument();
    await userEvent.clear(screen.getByRole("searchbox", { name: "Search Designations" }));
    await userEvent.click(within(table).getByRole("button", { name: /Code/ }));
    await waitFor(() => expect(rowTexts(table)[0]).toContain("C00"));
  });
});

describe("Admin Tickets on the server (decisions 23 and A4)", () => {
  const routes = (calls: string[]) => ({
    "GET /me": makeMe(["admin.tickets"], "super_admin"),
    "GET /reference/labels": labels(),
    "GET /reference/offices": { items: [] },
    "GET /admin/tickets": (c: { path: string }) => {
      calls.push(c.path);
      return { items: [], total: 0, total_all: 4, counts: { open: 4, oldest_open_at: null, open_by_department: {}, open_by_kind: {} } };
    },
  });

  it("sends q and sort from the address, so a search survives a reload", async () => {
    resetNav("/admin/tickets", "status=all&q=TKT%2F0001&sort=department&dir=asc");
    const calls: string[] = [];
    browserApi(routes(calls));
    renderWithClient(<TicketsList status="all" params={{ status: "all", q: "TKT/0001", sort: "department", dir: "asc" }} />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    const sent = new URLSearchParams(calls[0]!.split("?")[1]);
    expect(sent.get("q")).toBe("TKT/0001");
    expect(sent.get("sort")).toBe("department");
    expect(sent.get("dir")).toBe("asc");
    expect(await screen.findByText("No matches for “TKT/0001”.")).toBeInTheDocument();
  });
});

describe("Admin Tickets: the Age column is the default order (decision 23, deviation 4)", () => {
  const item = (n: number, age: number) => ({
    ref_no: `TKT/EDU/2026/000${n}`,
    kind: "head_change",
    operation: "replace",
    status: "open",
    department_code: "EDU",
    age_days: age,
    created_at: "2026-12-20T05:00:00Z",
    requested_by: { name: "Edu Admin", designation: null, office_code: "EDU" },
    target: { user_name: `Person ${n}`, designation: null, role_from: null, role_to: null },
  });

  it("marks Oldest First on Age with aria-sort, and the first click asks for Newest First", async () => {
    resetNav("/admin/tickets");
    browserApi({
      "GET /me": makeMe(["admin.tickets"], "super_admin"),
      "GET /reference/labels": labels(),
      "GET /reference/offices": { items: [] },
      "GET /admin/tickets": {
        items: [item(1, 9), item(2, 3)],
        total: 2,
        counts: { open: 2, oldest_open_at: null, open_by_department: {}, open_by_kind: {} },
      },
    });
    renderWithClient(<TicketsList status="open" />);
    const table = await screen.findByRole("table", { name: "Tickets" });
    const age = within(table).getByRole("button", { name: /Age/ }).closest("th")!;
    expect(age).toHaveAttribute("aria-sort", "ascending");
    expect(within(table).getAllByRole("columnheader").filter((h) => h.hasAttribute("aria-sort"))).toHaveLength(1);
    expect(screen.getByText("Order: Oldest First")).toBeInTheDocument();
    await userEvent.click(within(age).getByRole("button"));
    expect(nav.replace).toHaveBeenCalledTimes(1);
    const sent = new URLSearchParams(nav.replace.mock.calls[0]![0].split("?")[1]);
    expect(sent.get("sort")).toBe("opened");
    expect(sent.get("dir")).toBe("desc");
  });
});

describe("Change Exceptions: the functions searched in the browser (A6)", () => {
  const PERMS = Array.from({ length: 12 }, (_, i) => ({
    code: i === 4 ? "notes.add" : `cases.f${i}`,
    module: "cases",
    label: i === 4 ? "Add Notes" : `Case Function ${i}`,
    description: null,
    is_active: true,
    group: "cases",
    group_label: "Cases",
    sort_in_group: i,
  })) as unknown as PermissionInfo[];
  const FUNCTIONS = {
    membership_id: "m-9",
    role: "directorate_user",
    type_functions: ["notes.add"],
    overrides: [],
    effective: ["notes.add"],
  } as unknown as MembershipFunctions;

  it("searches the name and the code above 10 functions, counts the matches and clears a no-match search", async () => {
    browserApi({
      "GET /admin/permissions": [...PERMS, { ...PERMS[0]!, code: "cases.off", label: "Turned Off", is_active: false }],
      "GET /admin/users/u-9/memberships/m-9/permissions": FUNCTIONS,
    });
    renderWithClient(<MembershipFunctionsPanel userId="u-9" membershipId="m-9" me={makeMe(["users.view", "users.grant"], "dept_admin")} />);
    const table = await screen.findByRole("table", { name: "Functions" });
    expect(within(table).getAllByRole("row")).toHaveLength(13);
    const box = screen.getByRole("searchbox", { name: "Search Functions" });
    // by the name
    await userEvent.type(box, "notes");
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(2));
    expect(screen.getByText("1 of 12 functions")).toBeInTheDocument();
    // by the code
    await userEvent.clear(box);
    await userEvent.type(box, "cases.f1");
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(4)); // f1, f10, f11
    // nothing matches: the kit's no-match state, and Clear Search brings every function back
    await userEvent.clear(box);
    await userEvent.type(box, "zzzz");
    expect(await screen.findByText("No matches for “zzzz”.")).toBeInTheDocument();
    const none = screen.getByText("No matches for “zzzz”.").closest("[data-ui='no-matches']") as HTMLElement;
    await userEvent.click(within(none).getByRole("button", { name: "Clear Search" }));
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(13));
    expect(screen.queryByText("Turned Off")).toBeNull();
  });

  it("offers no search at 10 functions or fewer", async () => {
    browserApi({ "GET /admin/permissions": PERMS.slice(0, 10), "GET /admin/users/u-9/memberships/m-9/permissions": FUNCTIONS });
    renderWithClient(<MembershipFunctionsPanel userId="u-9" membershipId="m-9" me={makeMe(["users.view"], "dept_admin")} />);
    await screen.findByRole("table", { name: "Functions" });
    expect(screen.queryByRole("searchbox", { name: "Search Functions" })).toBeNull();
  });
});

describe("the Users list (decision 19 and deviation 3)", () => {
  const person = (n: number, name: string): UserOut =>
    ({
      id: `u-${n}`,
      email: `p${n}@example.org`,
      full_name: name,
      role: "dept_officer",
      office: null,
      designation: null,
      mobile: null,
      is_active: true,
      must_confirm_profile: false,
      must_change_password: false,
      last_login_at: n === 1 ? "2026-12-20T05:00:00Z" : null,
      created_at: "2026-10-01T00:00:00Z",
      memberships: [],
    }) as unknown as UserOut;
  const ME = makeMe(["users.view", "users.create"] as Permission[], "dept_admin");

  function routes(answer: (path: string) => UserOut[], total: number) {
    const calls: string[] = [];
    browserApi({
      "GET /me": ME,
      "GET /reference/labels": labels(),
      "GET /admin/users": (c: { path: string }) => {
        calls.push(c.path);
        return json(200, answer(c.path), { "x-total-count": String(total) });
      },
    });
    return calls;
  }

  it("counts the logins with no filter set", async () => {
    routes(() => [person(1, "Ravi Das"), person(2, "Mira Bora")], 2);
    renderWithClient(<UsersList />);
    await screen.findByRole("table", { name: "Users" });
    expect(screen.getByText("2 users")).toBeInTheDocument();
  });

  it("a search counts the matches; Clear Search in the field applies the cleared search", async () => {
    resetNav("/admin/users", "q=ravi");
    routes(() => [person(1, "Ravi Das")], 1);
    renderWithClient(<UsersList params={{ q: "ravi" }} />);
    await screen.findByRole("table", { name: "Users" });
    expect(screen.getByText("1 user match")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Clear Search" }));
    expect(nav.push).toHaveBeenCalledWith("/admin/users");
  });

  it("no match for a search: the no-match state with Clear Search; for filters only: Clear All", async () => {
    resetNav("/admin/users", "q=nobody&status=active");
    routes(() => [], 0);
    const { unmount } = renderWithClient(<UsersList params={{ q: "nobody", status: "active" }} />);
    const none = (await screen.findByText("No matches for “nobody”.")).closest("[data-ui='no-matches']") as HTMLElement;
    await userEvent.click(within(none).getByRole("button", { name: "Clear Search" }));
    expect(nav.push).toHaveBeenCalledWith("/admin/users?status=active");
    unmount();
    resetNav("/admin/users", "status=active");
    routes(() => [], 0);
    renderWithClient(<UsersList params={{ status: "active" }} />);
    const filters = (await screen.findByText("No users match these filters.")).closest("[data-ui='no-matches']") as HTMLElement;
    await userEvent.click(within(filters).getByRole("button", { name: "Clear All" }));
    expect(nav.push).toHaveBeenCalledWith("/admin/users");
    expect(screen.queryByText("No Users")).toBeNull();
  });

  it("sends the order from the address as sort and dir, and a header click writes it there", async () => {
    resetNav("/admin/users", "sort=name&dir=desc");
    const calls = routes(() => [person(1, "Ravi Das"), person(2, "Mira Bora")], 2);
    renderWithClient(<UsersList params={{ sort: "name", dir: "desc" }} />);
    const table = await screen.findByRole("table", { name: "Users" });
    const sent = new URLSearchParams(calls[0]!.split("?")[1]);
    expect(sent.get("sort")).toBe("name");
    expect(sent.get("dir")).toBe("desc");
    expect(within(table).getByRole("button", { name: /Person/ }).closest("th")).toHaveAttribute("aria-sort", "descending");
    await userEvent.click(within(table).getByRole("button", { name: /Last Signed In/ }));
    const written = new URLSearchParams(nav.replace.mock.calls.at(-1)![0].split("?")[1]);
    expect(written.get("sort")).toBe("last_login");
    expect(written.get("dir")).not.toBeNull();
    // the default order is named on the toolbar
    expect(screen.getByLabelText("Sort By")).toHaveValue("name");
  });
});

describe("the Offices tree (decision 20)", () => {
  const node = (code: string, name: string, children: OfficeNode[] = []): OfficeNode =>
    ({ id: code, code, name, kind: "department", tier: "department", depth: 1, users_active: 0, is_active: true, children }) as unknown as OfficeNode;

  it("keeps each match with its parents and drops the branches with none", () => {
    const tree = [node("EDU", "Education", [node("EDU-DSE", "Secondary Education", [node("EDU-DSE-1", "Cell One")])]), node("HEALTH", "Health")];
    const shown = filterTree(tree, "cell");
    expect(shown.map((n) => n.code)).toEqual(["EDU"]);
    expect(shown[0]!.children!.map((n) => n.code)).toEqual(["EDU-DSE"]);
    expect(shown[0]!.children![0]!.children!.map((n) => n.code)).toEqual(["EDU-DSE-1"]);
    expect(filterTree(tree, "health").map((n) => n.code)).toEqual(["HEALTH"]);
  });
});

describe("the Department Hearings agenda (decision 23)", () => {
  it("is searched on the case, court, item, purpose and the day as shown", () => {
    const texts = hearingTexts({
      case: { case_no_text: "WP(C)/12/2026", cnr: "GAHC010000012026", ref_no: "ASLMS/GHC/CASE/2026/000012" },
      court_no: "5",
      item_no: "17",
      purpose: "Admission",
      source: "causelist",
      date: "2026-12-28",
    } as never);
    expect(texts).toContain("WP(C)/12/2026");
    expect(texts).toContain("Admission");
    expect(texts.some((t) => typeof t === "string" && t.includes("2026"))).toBe(true);
  });
});

describe("the tracking summary tables (A11, A12)", () => {
  const d = {
    code: "EDU",
    held: 3,
    due_soon: 1,
    overdue: 1,
    by_holder_department: [
      { code: "EDU", held: 1, due_soon: 0, overdue: 0 },
      { code: "HEALTH", held: 5, due_soon: 1, overdue: 1 },
    ],
    by_holder: [],
  } as unknown as DepartmentCustodySummary;

  it("sorts By Holder Department on a count column", async () => {
    browserApi({ "GET /reference/offices": { items: [] } });
    renderWithClient(<DepartmentSummary d={d} />);
    const table = screen.getByRole("table", { name: "By the Department It Is With" });
    expect(rowTexts(table, 1)).toEqual(["1", "5"]);
    await userEvent.click(within(table).getByRole("button", { name: /Held/ }));
    await waitFor(() => expect(rowTexts(table, 1)).toEqual(["5", "1"]));
  });
});

describe("By Department on the State dashboard (A13)", () => {
  const row = (code: string, name: string, claimed: number) => ({
    code,
    name,
    is_active: true,
    claimed_active: claimed,
    claimed_disposed: 0,
    recommended_high: 0,
    recommended_medium: 0,
    hearings_7d: 0,
    pending_actions: 0,
    overdue_actions: 0,
    compliance_due_soon: 0,
    compliance_overdue: 0,
  });
  const STATE: DashboardState = {
    generated_at: "2026-12-25T04:30:00Z",
    by_department: [row("EDU", "Education", 10), row("HEALTH", "Health", 30)],
    not_claimed: { active: 40, recommended: 12, hearing_7d: 6 },
    hearings: { total: 0, critical: 0, items: [] },
    overdue_actions: { total: 0, by_holder: [], by_owner: [] },
    compliance: { due_soon: 0, overdue: 0 },
  };

  it("sorts each count column and keeps Not Claimed the last row", async () => {
    browserApi({ "GET /me": makeMe(["dashboard.state"], "state_oversight"), "GET /reference/offices": { items: [] } });
    renderWithClient(<StateBlock data={STATE} />);
    const table = screen.getByRole("table", { name: "Cases by Department" });
    expect(rowTexts(table).at(-1)).toBe("Not Claimed");
    const claimed = within(table).getByRole("button", { name: /Claimed/ });
    await userEvent.click(claimed);
    await waitFor(() => expect(rowTexts(table, 1)).toEqual(["30", "10", "40"]));
    await userEvent.click(claimed);
    await waitFor(() => expect(rowTexts(table, 1)).toEqual(["10", "30", "40"]));
    expect(rowTexts(table).at(-1)).toBe("Not Claimed");
  });
});

describe("Search the Court's answer (decision 21)", () => {
  const item = (n: number, caseNo: string, year: number, next: string | null): CaseSearchItem =>
    ({
      case: {
        id: `c-${n}`,
        ref_no: `ASLMS/GHC/CASE/${year}/00000${n}`,
        cnr: `GAHC01000000${n}${year}`,
        case_no_text: caseNo,
        is_provisional: false,
        petitioner_summary: n === 2 ? "Rina Kalita" : "Someone Else",
        respondent_summary: "State of Assam",
        status: "pending",
        next_hearing: next ? { date: next, basis: "court", approximate: false } : null,
        last_listed_on: null,
        last_listing: null,
      },
      visible: true,
      owner_office_code: null,
      in_pool: true,
      claimable: false,
      dossier_status: "fetched",
    }) as unknown as CaseSearchItem;
  const ANSWER: CourtSearchOut = {
    source: "napix",
    calls: 1,
    created: 0,
    items: [item(1, "WP(C)/30/2024", 2024, "2027-01-10"), item(2, "WP(C)/4/2026", 2026, "2026-12-30"), item(3, "WA/9/2025", 2025, null)],
    unmatched: [],
    court_cases: 0,
    queued: 0,
    not_stored: 0,
  } as unknown as CourtSearchOut;

  it("sorts in the browser by case number, next hearing and year; the court's order is the default", () => {
    const items = ANSWER.items;
    expect(sortCourtItems(items, null).map((i) => i.case.id)).toEqual(["c-1", "c-2", "c-3"]);
    expect(sortCourtItems(items, { key: "next_hearing", dir: "asc" }).map((i) => i.case.id)).toEqual(["c-2", "c-1", "c-3"]);
    expect(sortCourtItems(items, { key: "year", dir: "desc" }).map((i) => i.case.id)).toEqual(["c-2", "c-3", "c-1"]);
  });

  it("narrows and sorts the answer with no second court request", async () => {
    // twelve cases, so the search is offered (above 10 rows, decision 3)
    const many = [...ANSWER.items, ...Array.from({ length: 9 }, (_, i) => item(4 + i, `WA/${100 + i}/2023`, 2023, null))];
    const api = browserApi({
      "GET /me": makeMe(["cases.search_court"]),
      "POST /cases/search-court": { ...ANSWER, items: many },
    });
    renderWithClient(<CourtSearch />);
    await userEvent.type(screen.getByLabelText("CNR (16 Characters)"), "GAHC010000012024");
    await userEvent.click(screen.getByRole("button", { name: "Search the Court" }));
    const table = await screen.findByRole("table", { name: /Results/ });
    expect(within(table).getAllByRole("row")).toHaveLength(13);
    await userEvent.selectOptions(screen.getByLabelText("Sort By"), "next_hearing");
    await userEvent.type(screen.getByRole("searchbox", { name: "Search These Results" }), "rina");
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(2));
    expect(api.calls.filter((c) => c.method === "POST" && c.path.startsWith("/cases/search-court"))).toHaveLength(1);
  });
});

describe("the Court Calls log (decisions 24 and 34)", () => {
  it("sends Court Service as api, Failed Only as ok=false and Oldest First as dir=asc", async () => {
    const api = browserApi({
      "GET /admin/napix/health": { window: { recent_resets: [] } },
      "GET /admin/data-health": { mail: { email_queued: 0, email_failed: 0 } },
      "GET /admin/napix/calls": {
        items: [
          { id: "k-1", called_at: "2026-12-25T04:00:00Z", api: "hc-cnr-api/CNR", lane: "daily", ok: true, rate_limit_remaining: 10 },
        ],
        next_cursor: null,
      },
    });
    renderWithClient(<CourtCalls />);
    const table = await screen.findByRole("table", { name: "Court Call Log" });
    await userEvent.selectOptions(screen.getByLabelText("Court Service"), "cnr");
    await userEvent.click(screen.getByLabelText("Failed Only"));
    await userEvent.click(within(table).getByRole("button", { name: /When/ }));
    await waitFor(() => {
      const last = api.calls.filter((c) => c.path.startsWith("/admin/napix/calls")).at(-1)!;
      const sent = new URLSearchParams(last.path.split("?")[1]);
      expect(sent.get("api")).toBe("cnr");
      expect(sent.get("ok")).toBe("false");
      expect(sent.get("dir")).toBe("asc");
    });
  });
});
