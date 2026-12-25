import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { Sidebar } from "@/components/shell/PortalShell";
import type { Me, Permission, Report, ReportCatalogue, ReportSection } from "@/lib/api/types";
import { istDay } from "@/lib/format";
import { nav, resetNav } from "@/test/nav";
import { browserApi, json, labels, makeMe, primaryActions, renderWithClient } from "@/test/render";

import { ReportPage } from "./ReportPage";
import { ReportsFrame, ReportsIndex } from "./ReportsFrame";

const ALL = ["pending-cases", "hearings-disposals", "pending-actions", "data-health"];

function catalogue(state: boolean, codes: string[] = ["EDU"]): ReportCatalogue {
  const departments = state
    ? [
        { code: "EDU", name: "Education", is_active: true },
        { code: "FIN", name: "Finance", is_active: false },
        { code: "HEALTH", name: "Health", is_active: true },
      ]
    : codes.map((code) => ({ code, name: code === "EDU" ? "Education" : "Health", is_active: true }));
  const list = departments.map((d) => d.code);
  return {
    reports: ALL.filter((k) => state || k !== "data-health").map((key) => ({
      key,
      title: key,
      params: [],
      scopes: state ? (key === "data-health" ? ["state"] : ["state", "department"]) : ["department"],
      departments: key === "data-health" ? [] : list,
    })),
    departments,
  };
}

function section(extra: Partial<ReportSection> = {}): ReportSection {
  return {
    key: "by_group",
    title: "By department",
    columns: [
      { key: "group_code", label: "Department Code", kind: "text", screen: false },
      { key: "group", label: "Department", kind: "text", screen: true },
      { key: "total", label: "Active Cases", kind: "int", screen: true },
      { key: "oldest", label: "Oldest Listing", kind: "date", screen: true },
      { key: "age", label: "Days Pending", kind: "days", screen: true },
      { key: "brand_new", label: "A Column the Portal Does Not Know", kind: "text", screen: true },
    ],
    rows: [
      { group_code: "EDU", group: "Education", total: 128400, oldest: "2026-10-01", age: 12, brand_new: "server-only" },
      { group_code: "HEALTH", group: null, total: 3, oldest: null, age: null, brand_new: "" },
    ],
    totals: { group_code: null, group: "Total", total: 128403, oldest: null, age: null, brand_new: null },
    note: "Counted for the current owner.",
    total_rows: 2,
    truncated: false,
    ...extra,
  };
}

function report(key: string, extra: Partial<Report> = {}): Report {
  return {
    key,
    title: "Pending cases by department, court and age",
    scope: "state",
    department_code: null,
    params: { department: null },
    generated_at: "2026-10-14T05:00:00Z",
    generated_by: { name: "Anita Sharma", designation: "Under Secretary", office_code: "GOA", office_name: "Government of Assam" },
    as_of_note: "Counts as they stand today.",
    sections: [section()],
    ...extra,
  };
}

function stateMe(extra: Partial<Me> = {}): Me {
  return makeMe(["reports.state", "cases.view_all"], "state_oversight", extra);
}

const deptMe = () => makeMe(["reports.department", "cases.view_scope"], "dept_admin");

function reportCalls(api: { calls: { path: string }[] }) {
  return api.calls.filter((c) => c.path.startsWith("/reports/"));
}

beforeEach(() => {
  resetNav("/reports/pending-cases");
});

describe("navigation", () => {
  it("the Reports entry shows with reports.department or reports.state and not without", () => {
    for (const fns of [["reports.department"], ["reports.state"]] as Permission[][]) {
      browserApi({ "GET /reference/labels": labels() });
      const { unmount } = renderWithClient(<Sidebar me={makeMe(fns)} />);
      const main = screen.getByRole("navigation", { name: "Main Navigation" });
      expect(within(main).getByRole("treeitem", { name: "Reports" })).toHaveAttribute("href", "/reports");
      unmount();
    }
    browserApi({ "GET /reference/labels": labels() });
    renderWithClient(<Sidebar me={makeMe(["cases.view_scope"])} />);
    const main = screen.getByRole("navigation", { name: "Main Navigation" });
    expect(within(main).queryByRole("treeitem", { name: "Reports" })).toBeNull();
  });
});

describe("tabs follow the catalogue", () => {
  it("a State reader gets four tabs, a department reader three", async () => {
    browserApi({ "GET /reports": catalogue(true) });
    const { unmount } = renderWithClient(<ReportsFrame>body</ReportsFrame>);
    const tabs = await screen.findByRole("navigation", { name: "Reports Sections" });
    expect(within(tabs).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Pending Cases",
      "Hearings and Disposals",
      "Pending Actions",
      "Data Collection Health",
    ]);
    expect(within(tabs).getByRole("link", { name: "Pending Cases" })).toHaveAttribute("aria-current", "page");
    unmount();
    browserApi({ "GET /reports": catalogue(false) });
    renderWithClient(<ReportsFrame>body</ReportsFrame>);
    const three = await screen.findByRole("navigation", { name: "Reports Sections" });
    expect(within(three).getAllByRole("link")).toHaveLength(3);
    expect(within(three).queryByRole("link", { name: "Data Collection Health" })).toBeNull();
  });

  it("/reports opens the first tab", async () => {
    resetNav("/reports");
    browserApi({ "GET /reports": catalogue(false) });
    renderWithClient(<ReportsIndex />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/reports/pending-cases"));
  });

  it("a path not in the catalogue says it is not available and makes no report request", async () => {
    resetNav("/reports/data-health");
    const api = browserApi({ "GET /me": deptMe(), "GET /reports": catalogue(false) });
    renderWithClient(<ReportPage reportKey="data-health" params={{}} />);
    expect(await screen.findByText("This report is not available to you.")).toBeInTheDocument();
    expect(reportCalls(api)).toHaveLength(0);
  });

  it("without a reports function the frame says so and renders nothing else", async () => {
    resetNav("/reports");
    const api = browserApi({ "GET /reports": json(403, { detail: { code: "forbidden", message: "no" } }) });
    renderWithClient(<ReportsFrame>body</ReportsFrame>);
    expect(await screen.findByText("This report is not available to you.")).toBeInTheDocument();
    expect(screen.queryByText("body")).toBeNull();
    expect(reportCalls(api)).toHaveLength(0);
  });
});

describe("scope", () => {
  it("a department-only reader gets their first department written to the URL", async () => {
    const api = browserApi({ "GET /me": deptMe(), "GET /reports": catalogue(false, ["EDU", "HEALTH"]) });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{}} />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/reports/pending-cases?department=EDU"));
    expect(reportCalls(api)).toHaveLength(0);
  });

  it("a single department shows as text", async () => {
    browserApi({
      "GET /me": deptMe(),
      "GET /reports": catalogue(false),
      "GET /reports/pending-cases": report("pending-cases", { scope: "department", department_code: "EDU" }),
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{ department: "EDU" }} />);
    expect(await screen.findByText("Department: Education (EDU)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Department")).toBeNull();
    // the scope line in the report header and in the Filter Card's summary strip (portal-ui-polish-2, decision 23)
    expect(await screen.findAllByText("Scope: Education (EDU)")).toHaveLength(2);
  });

  it("a State reader's Scope is an Office Picker: empty reads Whole State and sends no department; an inactive department by name", async () => {
    // design portal-screen-fixes-oversight, decision 4
    const api = browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/pending-cases": report("pending-cases"),
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{}} />);
    const scope = await screen.findByRole("combobox", { name: "Scope" });
    expect(scope).toHaveValue("");
    expect(scope).toHaveAttribute("placeholder", "Whole State");
    expect(scope).not.toHaveAttribute("aria-required");
    expect(await screen.findAllByText("Scope: Whole State")).toHaveLength(2);
    expect(reportCalls(api).map((c) => c.path)).toEqual(["/reports/pending-cases"]);
    await userEvent.click(scope);
    const options = within(await screen.findByRole("listbox")).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["EducationEDU", "Finance — inactiveFIN", "HealthHEALTH"]);
    await userEvent.click(options[1]!);
    expect(scope).toHaveValue("Finance — inactive");
    await userEvent.click(screen.getByRole("button", { name: "Show Report" }));
    expect(nav.push).toHaveBeenCalledWith("/reports/pending-cases?department=FIN");
    // cleared is the whole State again: no department is sent
    await userEvent.click(screen.getByRole("button", { name: "Clear office" }));
    expect(scope).toHaveValue("");
    await userEvent.click(screen.getByRole("button", { name: "Show Report" }));
    expect(nav.push).toHaveBeenLastCalledWith("/reports/pending-cases");
  });

  it("a reader of two departments gets a required picker that cannot be cleared", async () => {
    browserApi({
      "GET /me": deptMe(),
      "GET /reports": catalogue(false, ["EDU", "HEALTH"]),
      "GET /reports/pending-cases": report("pending-cases", { scope: "department", department_code: "EDU" }),
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{ department: "EDU" }} />);
    const picker = await screen.findByRole("combobox", { name: "Department" });
    expect(picker).toHaveAttribute("aria-required", "true");
    expect(picker).toHaveValue("Education");
    expect(screen.queryByRole("button", { name: "Clear office" })).toBeNull();
  });

  it("a long department name is the option's full text and the closed box's title", async () => {
    const long = "Department of School Education and Literacy, Elementary and Secondary";
    const cat = catalogue(true);
    cat.departments = cat.departments.map((d) => (d.code === "EDU" ? { ...d, name: long } : d));
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": cat,
      "GET /reports/pending-cases": report("pending-cases", { scope: "department", department_code: "EDU" }),
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{ department: "EDU" }} />);
    const scope = await screen.findByRole("combobox", { name: "Scope" });
    await waitFor(() => expect(scope).toHaveValue(long));
    expect(scope).toHaveAttribute("title", long);
    await userEvent.click(scope);
    const option = within(await screen.findByRole("listbox")).getAllByRole("option")[0]!;
    expect(option).toHaveTextContent(long);
  });
});

describe("sections render from columns", () => {
  it("caption, headers, number and date formatting, null as a dash, totals in tfoot, note, truncated and empty", async () => {
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/pending-cases": report("pending-cases", {
        sections: [
          section({ truncated: true, total_rows: 9 }),
          section({ key: "empty", title: "By court", rows: [], totals: null, note: null }),
        ],
      }),
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{}} />);
    const table = await screen.findByRole("table", { name: "By department" });
    const headers = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    // design portal-names-and-labels, decision 26: the code column (screen: false) is for Excel only
    expect(headers).toEqual(["Department", "Active Cases", "Oldest Listing", "Days Pending", "A Column the Portal Does Not Know"]);
    expect(within(table).queryByText("EDU")).not.toBeInTheDocument();
    // design portal-screen-fixes-oversight, decision 5: text columns carry a minimum width, number columns do not
    const head = within(table).getAllByRole("columnheader");
    expect(head[0]!.className).toMatch(/textCell/);
    expect(head[1]!.className).not.toMatch(/textCell/);
    expect(head[4]!.className).toMatch(/textCell/);
    const firstRow = within(table).getAllByRole("row")[1]!;
    const cells = within(firstRow).getAllByRole("cell");
    expect(cells[0]!.className).toMatch(/textCell/);
    expect(cells[1]!.className).not.toMatch(/textCell/);
    expect(cells[2]!.className).not.toMatch(/textCell/);
    expect(within(table).getByText("1,28,400")).toBeInTheDocument();
    expect(within(table).getByText("1 Oct 2026")).toBeInTheDocument();
    expect(within(table).getByText("server-only")).toBeInTheDocument();
    expect(within(table).getAllByText("—").length).toBeGreaterThanOrEqual(3);
    const foot = table.querySelector("tfoot")!;
    expect(within(foot).getByText("Total")).toBeInTheDocument();
    expect(within(foot).getByText("1,28,403")).toBeInTheDocument();
    expect(screen.getByText("Counted for the current owner.")).toBeInTheDocument();
    expect(screen.getByText("First 2 of 9 rows; narrow the report to see the rest.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "By department" })).toHaveAttribute("tabindex", "0");
    expect(screen.getByRole("heading", { name: "By court" })).toBeInTheDocument();
    expect(screen.getByText("Nothing to report for these parameters.")).toBeInTheDocument();
    expect(screen.getByText("Counts as they stand today.")).toBeInTheDocument();
    expect(screen.getByText("Generated by Anita Sharma, Under Secretary, Government of Assam")).toBeInTheDocument();
  });

  it("case rows link to the case page and are paged by 50", async () => {
    resetNav("/reports/pending-actions", "include_cases=true");
    const rows = Array.from({ length: 60 }, (_, i) => ({
      case_no: `WP(C)/${i + 1}/2026`,
      cnr: null,
      ref_no: `EDU/2026/${String(i + 1).padStart(4, "0")}`,
      holder_office_code: "EDU",
      due_date: null,
      overdue_days: 0,
    }));
    const api = browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /custody/recipients": { departments: [], items: [], total: 0 },
      "GET /reports/pending-actions": report("pending-actions", {
        params: { department: null, holder_department: null, include_cases: true },
        sections: [
          {
            key: "files",
            title: "Cases with a pending action",
            columns: [
              { key: "case_no", label: "Case Number", kind: "text", screen: true },
              { key: "holder_office", label: "Holder Office", kind: "text", screen: true },
              { key: "holder_office_code", label: "Holder Office Code", kind: "text", screen: false },
              { key: "due_date", label: "Due", kind: "date", screen: true },
              { key: "overdue_days", label: "Days Overdue", kind: "days", screen: true },
            ],
            rows,
            totals: null,
            note: "Only cases you may open are listed.",
            total_rows: 60,
            truncated: false,
          },
        ],
      }),
    });
    renderWithClient(<ReportPage reportKey="pending-actions" params={{ include_cases: "true" }} />);
    const table = await screen.findByRole("table", { name: "Cases with a pending action" });
    expect(within(table).getByRole("link", { name: "WP(C)/1/2026" })).toHaveAttribute("href", "/cases/EDU-2026-0001");
    expect(within(table).getAllByRole("link")).toHaveLength(50);
    expect(screen.getByText("with the case list")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(within(table).getAllByRole("link")).toHaveLength(10);
    expect(within(table).getByRole("link", { name: "WP(C)/60/2026" })).toBeInTheDocument();
    expect(reportCalls(api).map((c) => c.path)).toEqual(["/reports/pending-actions?include_cases=true"]);
  });
});

describe("downloads", () => {
  it("carry the shown parameters and appear only after the report loaded", async () => {
    let release: (v: unknown) => void = () => undefined;
    const pending = new Promise((r) => (release = r));
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/pending-cases": async () => {
        await pending;
        return report("pending-cases", { scope: "department", department_code: "EDU" });
      },
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{ department: "EDU" }} />);
    expect(await screen.findByText("Preparing the Report…")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Download Excel" })).toBeNull();
    release(undefined);
    const xlsx = await screen.findByRole("link", { name: "Download Excel" });
    expect(xlsx).toHaveAttribute("href", "/api/backend/reports/pending-cases?department=EDU&format=xlsx");
    expect(xlsx).toHaveAttribute("download");
    expect(screen.getByRole("link", { name: "Download PDF" })).toHaveAttribute(
      "href",
      "/api/backend/reports/pending-cases?department=EDU&format=pdf",
    );
    expect(screen.getByText(/Downloads are recorded in the audit log\./)).toBeInTheDocument();
  });

  it("a bad period shows the API message under the period fields and no download", async () => {
    resetNav("/reports/hearings-disposals", "from=2024-01-01&to=2026-01-01");
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/hearings-disposals": json(422, { detail: { code: "bad_period", message: "the period is at most 366 days" } }),
    });
    renderWithClient(<ReportPage reportKey="hearings-disposals" params={{ from: "2024-01-01", to: "2026-01-01" }} />);
    const message = await screen.findByText("the period is at most 366 days");
    expect(message).toHaveAttribute("role", "alert");
    expect(screen.getByLabelText("To")).toHaveAttribute("aria-describedby", expect.stringContaining(message.id));
    expect(screen.queryByRole("link", { name: "Download Excel" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Try Again" })).toBeNull();
  });

  it("a 503 shows the message with Try again and no download", async () => {
    let calls = 0;
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/pending-cases": () => {
        calls += 1;
        return calls === 1
          ? json(503, { detail: { code: "report_timeout", message: "the report took too long" } })
          : report("pending-cases");
      },
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{}} />);
    expect(
      await screen.findByText("The report took too long. Choose a shorter period or one department."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Download Excel" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Try Again" }));
    expect(await screen.findByRole("link", { name: "Download Excel" })).toBeInTheDocument();
  });
});

describe("the period", () => {
  it("hearings and disposals open on this month; Last month writes its dates", async () => {
    resetNav("/reports/hearings-disposals");
    const today = istDay();
    const api = browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/hearings-disposals": report("hearings-disposals"),
    });
    renderWithClient(<ReportPage reportKey="hearings-disposals" params={{}} />);
    const period = await screen.findByLabelText("Period");
    expect(period).toHaveValue("this_month");
    await waitFor(() =>
      expect(reportCalls(api)[0]!.path).toBe(`/reports/hearings-disposals?from=${today.slice(0, 7)}-01&to=${today}`),
    );
    await userEvent.selectOptions(period, "last_month");
    await userEvent.click(screen.getByRole("button", { name: "Show Report" }));
    expect(nav.push.mock.calls[0]![0]).toMatch(/^\/reports\/hearings-disposals\?from=\d{4}-\d{2}-01&to=\d{4}-\d{2}-\d{2}$/);
  });

  it("Choose dates checks the order in the browser and sends nothing for a bad pair", async () => {
    resetNav("/reports/data-health");
    browserApi({ "GET /me": stateMe(), "GET /reports": catalogue(true), "GET /reports/data-health": report("data-health") });
    renderWithClient(<ReportPage reportKey="data-health" params={{}} />);
    const period = await screen.findByLabelText("Period");
    expect(period).toHaveValue("last_7");
    expect(screen.queryByLabelText("Scope")).toBeNull();
    await userEvent.selectOptions(period, "custom");
    await userEvent.type(screen.getByLabelText("From"), "2026-10-05");
    await userEvent.type(screen.getByLabelText("To"), "2026-10-01");
    await userEvent.click(screen.getByRole("button", { name: "Show Report" }));
    expect(await screen.findByText("The end date is before the start date.")).toBeInTheDocument();
    expect(nav.push).not.toHaveBeenCalled();
  });

  it("the data-health report links to Live health", async () => {
    resetNav("/reports/data-health");
    browserApi({ "GET /me": stateMe(), "GET /reports": catalogue(true), "GET /reports/data-health": report("data-health") });
    renderWithClient(<ReportPage reportKey="data-health" params={{}} />);
    expect(await screen.findByRole("link", { name: "Data Collection Overview" })).toHaveAttribute("href", "/data/overview");
  });
});

describe("pending actions", () => {
  it("holder department lists all active departments and says it does not narrow compliance", async () => {
    resetNav("/reports/pending-actions");
    const api = browserApi({
      "GET /me": deptMe(),
      "GET /reports": catalogue(false),
      "GET /custody/recipients": {
        departments: [
          { code: "EDU", name: "Education" },
          { code: "HEALTH", name: "Health" },
          { code: "PWD", name: "Public Works" },
        ],
        items: [],
        total: 0,
      },
      "GET /reports/pending-actions": report("pending-actions", { scope: "department", department_code: "EDU" }),
    });
    renderWithClient(<ReportPage reportKey="pending-actions" params={{ department: "EDU" }} />);
    // design portal-ui-polish-2, decision 30: an Office Picker fed by the departments the page holds, with no call of its own
    const holder = await screen.findByRole("combobox", { name: "Holder Department" });
    expect(holder).toHaveAttribute("placeholder", "All holders");
    await userEvent.click(holder);
    const list = await screen.findByRole("listbox");
    await waitFor(() => expect(within(list).getAllByRole("option")).toHaveLength(3));
    expect(within(list).getByRole("option", { name: /Public Works/ })).toHaveTextContent("PWD");
    expect(screen.getByText(/overdue compliance is always by the office addressed/)).toBeInTheDocument();
    await userEvent.click(within(list).getByText("Health"));
    expect(api.calls.some((c) => c.path.startsWith("/admin/offices/choices"))).toBe(false);
    await userEvent.click(screen.getByRole("checkbox", { name: "List the Cases" }));
    await userEvent.click(screen.getByRole("button", { name: "Show Report" }));
    expect(nav.push).toHaveBeenCalledWith(
      "/reports/pending-actions?department=EDU&holder_department=HEALTH&include_cases=true",
    );
  });

  it("the Pending action link to the Case inbox shows only to a tracker (case-inbox-merge, decision 13)", async () => {
    resetNav("/reports/pending-actions");
    const routes = {
      "GET /reports": catalogue(false),
      "GET /custody/recipients": { departments: [], items: [], total: 0 },
      "GET /reports/pending-actions": report("pending-actions", { scope: "department", department_code: "EDU" }),
    };
    browserApi({ ...routes, "GET /me": deptMe() });
    const { unmount } = renderWithClient(<ReportPage reportKey="pending-actions" params={{ department: "EDU" }} />);
    await screen.findByRole("link", { name: "Download Excel" });
    expect(screen.queryByRole("link", { name: "Department" })).toBeNull();
    unmount();
    const tracker = deptMe();
    tracker.memberships = (tracker.memberships ?? []).map((m) => ({ ...m, functions: ["custody.track", "reports.department"] }));
    browserApi({ ...routes, "GET /me": tracker });
    renderWithClient(<ReportPage reportKey="pending-actions" params={{ department: "EDU" }} />);
    // design case-inbox-simplify, decision 14
    expect(await screen.findByRole("link", { name: "Department" })).toHaveAttribute("href", "/inbox/department");
    expect(screen.getByText(/The live list of your department's cases is under Case Inbox:/)).toBeInTheDocument();
  });
});

describe("the Report template (design portal-ui-redesign, decision 26)", () => {
  it("the choices sit on top, the downloads in the header's secondary actions, disabled until the report loads", async () => {
    let release: (v: unknown) => void = () => undefined;
    const pending = new Promise((r) => (release = r));
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/pending-cases": async () => {
        await pending;
        return report("pending-cases");
      },
    });
    const { container } = renderWithClient(
      <ReportsFrame>
        <ReportPage reportKey="pending-cases" params={{}} />
      </ReportsFrame>,
    );
    const group = await screen.findByRole("group", { name: "Downloads" });
    const header = group.closest("header")!;
    expect(within(header).getByRole("heading", { level: 1, name: "Reports" })).toBeInTheDocument();
    // before the report: the two buttons are there but disabled, and no link is offered
    expect(within(group).getByRole("button", { name: "Download Excel" })).toBeDisabled();
    expect(within(group).getByRole("button", { name: "Download PDF" })).toBeDisabled();
    expect(screen.queryByRole("link", { name: "Download Excel" })).toBeNull();
    // the form comes before the results
    const form = screen.getByRole("search", { name: "Report Choices" });
    release(undefined);
    const xlsx = await within(group).findByRole("link", { name: "Download Excel" });
    expect(xlsx).toHaveAttribute("href", "/api/backend/reports/pending-cases?format=xlsx");
    expect(xlsx.className).not.toMatch(/primary/);
    expect(screen.getAllByRole("link", { name: "Download Excel" })).toHaveLength(1);
    const title = screen.getByRole("heading", { level: 2, name: "Pending cases by department, court and age" });
    expect(form.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // one primary on the page: Show report
    expect(primaryActions(container)).toEqual(["Show Report"]);
  });

  it("a reader without reports sees no download buttons", async () => {
    browserApi({ "GET /reports": json(403, { detail: { code: "forbidden", message: "no" } }) });
    renderWithClient(<ReportsFrame>body</ReportsFrame>);
    expect(await screen.findByText("This report is not available to you.")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Downloads" })).toBeNull();
  });
});

describe("the data-health call figures (court-data-freshness, decision 20)", () => {
  it("says calls are kept for 2 years when the period starts before the oldest kept day, and not otherwise", async () => {
    const { ReportView } = await import("./ReportView");
    const health = (from: string) =>
      report("data-health", {
        title: "Data Collection Health",
        params: { department: null, from, to: "2026-10-14" },
        meta: { calls_kept_from: "2024-10-14", calls_kept_days: 730 },
      });
    const { unmount } = renderWithClient(<ReportView report={health("2024-09-01")} departments={[]} />);
    expect(screen.getByText("Calls are kept for 2 years; earlier days show no call figures.")).toBeInTheDocument();
    unmount();
    renderWithClient(<ReportView report={health("2026-10-01")} departments={[]} />);
    expect(screen.queryByText(/Calls are kept for/)).toBeNull();
  });
});

describe("Layout B on Reports (portal-ui-polish-2, decision 23)", () => {
  it("a report with a period has Period as its hero; one without has As Of; the scope line is the strip", async () => {
    resetNav("/reports/hearings-disposals");
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/hearings-disposals": report("hearings-disposals"),
      "GET /reports/pending-cases": report("pending-cases"),
    });
    const { container, unmount } = renderWithClient(<ReportPage reportKey="hearings-disposals" params={{}} />);
    await screen.findByRole("search", { name: "Report Choices" });
    const hero = container.querySelector<HTMLElement>("[data-zone='hero']")!;
    expect(within(hero).getByLabelText("Period")).toBeInTheDocument();
    const fields = container.querySelector<HTMLElement>("[data-zone='fields']")!;
    expect(within(fields).getByLabelText("Scope")).toBeInTheDocument();
    expect(within(fields).getByRole("button", { name: "Show Report" })).toHaveAttribute("type", "submit");
    expect(within(fields).getByRole("button", { name: "Refresh" })).toBeInTheDocument();
    await waitFor(() =>
      expect(container.querySelector<HTMLElement>("[data-zone='summary']")).toHaveTextContent("Scope: Whole State"),
    );
    unmount();
    const second = renderWithClient(<ReportPage reportKey="pending-cases" params={{}} />);
    await screen.findByRole("search", { name: "Report Choices" });
    const asOf = second.container.querySelector<HTMLElement>("[data-zone='hero']")!;
    expect(within(asOf).getByText("As Of")).toBeInTheDocument();
    expect(within(asOf).queryByLabelText("Period")).toBeNull();
  });

  it("pending actions keeps Holding Department and List the Cases on the right with the same query keys", async () => {
    resetNav("/reports/pending-actions");
    browserApi({
      "GET /me": deptMe(),
      "GET /reports": catalogue(false),
      "GET /custody/recipients": { departments: [{ code: "EDU", name: "Education" }], items: [], total: 0 },
      "GET /reports/pending-actions": report("pending-actions", { scope: "department", department_code: "EDU" }),
    });
    const { container } = renderWithClient(<ReportPage reportKey="pending-actions" params={{ department: "EDU" }} />);
    await screen.findByRole("search", { name: "Report Choices" });
    const fields = container.querySelector<HTMLElement>("[data-zone='fields']")!;
    expect(within(fields).getByRole("combobox", { name: "Holder Department" })).toBeInTheDocument();
    // design control-spacing-sweep, decision 4: the hint is the checkbox's own description, under its check; no bare
    // muted span is left beside it
    const list = within(fields).getByRole("checkbox", { name: "List the Cases" });
    expect(list).toHaveAccessibleDescription("Adds one row per case you may open, 50 per page.");
    expect(list.closest("[data-inline]")!.parentElement!.lastElementChild!.className).toMatch(/hint/);
    expect(fields.querySelector(".muted")).toBeNull();
    await userEvent.click(list);
    await userEvent.click(screen.getByRole("button", { name: "Show Report" }));
    expect(nav.push).toHaveBeenCalledWith("/reports/pending-actions?department=EDU&include_cases=true");
  });
});

describe("Find in This Report and the section sorts (design list-search, decision 22)", () => {
  it("find filters the rows, hides the totals with a line and leaves the downloads whole", async () => {
    resetNav("/reports/pending-cases", "find=educ");
    const api = browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/pending-cases": report("pending-cases"),
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{ find: "educ" }} />);
    const table = await screen.findByRole("table", { name: "By department" });
    expect(screen.getByRole("searchbox", { name: "Find in This Report" })).toHaveValue("educ");
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(table.querySelector("tfoot")).toBeNull();
    expect(screen.getByText("Totals cover the whole report. Clear the search to see them.")).toBeInTheDocument();
    expect(screen.getByText("1 of 2 rows")).toBeInTheDocument();
    // never sent to the API, nor to the downloads
    expect(reportCalls(api).every((c) => !c.path.includes("find"))).toBe(true);
    expect(await screen.findByRole("link", { name: "Download Excel" })).toHaveAttribute(
      "href",
      "/api/backend/reports/pending-cases?format=xlsx",
    );
  });

  it("each header sorts its section in the browser; the totals stay", async () => {
    browserApi({
      "GET /me": stateMe(),
      "GET /reports": catalogue(true),
      "GET /reports/pending-cases": report("pending-cases"),
    });
    renderWithClient(<ReportPage reportKey="pending-cases" params={{}} />);
    const table = await screen.findByRole("table", { name: "By department" });
    const first = () => within(within(table).getAllByRole("row")[1]!).getAllByRole("cell")[1]!.textContent;
    expect(first()).toBe("1,28,400");
    const header = within(table).getByRole("button", { name: /Active Cases/ });
    await userEvent.click(header);
    await userEvent.click(header);
    await waitFor(() => expect(first()).toBe("3"));
    expect(within(table).getByRole("columnheader", { name: /Active Cases/ })).toHaveAttribute("aria-sort", "ascending");
    expect(table.querySelector("tfoot")).not.toBeNull();
  });
});
