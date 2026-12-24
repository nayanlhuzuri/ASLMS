import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Sidebar } from "@/components/shell/PortalShell";
import type { ApiCard } from "@/lib/api/types";
import { nav, resetNav } from "@/test/nav";
import { browserApi, labels, makeMe, renderWithClient } from "@/test/render";
import { SERVICES, dcWindow, routes, summary, tokenState } from "@/test/systemFixtures";

import { DistrictCourtTab, HighCourtTab, ServicesTab, SystemFrame, SystemIndex, SystemOverview } from "./SystemHealth";

const READER = ["admin.service_health", "reports.state"] as const;
const MAIL = { mail: { email_queued: 0, email_failed: 0, email_oldest_queued_at: null } };

function framed(path: string, body: ReactNode) {
  resetNav(path);
  return renderWithClient(<SystemFrame>{body}</SystemFrame>);
}

beforeEach(() => {
  resetNav("/system/overview");
});

afterEach(() => {
  vi.useRealTimers();
  window.history.replaceState(null, "", "/");
});

describe("the navigation entry", () => {
  it("shows only with admin.service_health, after Data collection", () => {
    const { unmount } = renderWithClient(<Sidebar me={makeMe(["admin.napix_refetch", "reports.state"], "central_operator")} />);
    expect(screen.queryByRole("treeitem", { name: "System Health" })).toBeNull();
    unmount();
    browserApi({ "GET /reference/labels": labels() });
    renderWithClient(<Sidebar me={makeMe(["admin.service_health", "admin.data_load", "users.view"], "super_admin")} />);
    const links = within(screen.getByRole("navigation", { name: "Main Navigation" }))
      .getAllByRole("treeitem")
      .map((a) => a.textContent);
    const at = links.findIndex((t) => t?.includes("System Health"));
    expect(at).toBeGreaterThan(links.findIndex((t) => t?.includes("Data Collection")));
    expect(at).toBeLessThan(links.findIndex((t) => t?.includes("Administration")));
  });

  it("the children follow the tabs, Court Calls only for a health reader, Access Token on High Court APIs", () => {
    resetNav("/system/high-court");
    browserApi({ "GET /reference/labels": labels() });
    renderWithClient(<Sidebar me={makeMe([...READER], "super_admin")} />);
    const menu = screen.getByRole("navigation", { name: "Main Navigation" });
    const hrefs = Object.fromEntries(
      ["Overview", "High Court APIs", "District Court APIs", "ASLMS Services", "Court Calls", "Access Token"].map((n) => [
        n,
        within(menu).getByRole("treeitem", { name: n }).getAttribute("href"),
      ]),
    );
    expect(hrefs).toEqual({
      Overview: "/system/overview",
      "High Court APIs": "/system/high-court",
      "District Court APIs": "/system/district-court",
      "ASLMS Services": "/system/services",
      "Court Calls": "/system/calls",
      "Access Token": "/system/high-court?api=token&tab=token",
    });
    expect(within(menu).getByRole("treeitem", { name: "High Court APIs" })).toHaveAttribute("aria-current", "page");
  });
});

describe("the page tabs (decisions 1 to 4)", () => {
  it("five tabs with Court Calls only for a health reader, and one Check Again", async () => {
    routes();
    const { unmount } = framed("/system/overview", <p>body</p>);
    let tabs = await screen.findByRole("navigation", { name: "System Health Sections" });
    expect(within(tabs).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual([
      "/system/overview",
      "/system/high-court",
      "/system/district-court",
      "/system/services",
    ]);
    expect(screen.getAllByRole("button", { name: "Check Again" })).toHaveLength(1);
    unmount();
    routes(summary(), { "GET /me": makeMe([...READER], "super_admin"), "GET /admin/data-health": MAIL });
    framed("/system/overview", <p>body</p>);
    tabs = await screen.findByRole("navigation", { name: "System Health Sections" });
    expect(within(tabs).getAllByRole("link")).toHaveLength(5);
    expect(within(tabs).getByRole("link", { name: "Court Calls" })).toHaveAttribute("href", "/system/calls");
  });

  it("each tab's mark from the statuses, with its words for a screen reader; Overview has none", async () => {
    const late = new Date(Date.now() - 45 * 60 * 1000).toISOString();
    routes(summary(true, { cnr: { status: "down" }, dc_order: { status: "warn" } }), {
      "GET /me": makeMe([...READER], "super_admin"),
      "GET /admin/data-health": { mail: { email_queued: 2, email_failed: 0, email_oldest_queued_at: late } },
    });
    framed("/system/overview", <p>body</p>);
    const tabs = await screen.findByRole("navigation", { name: "System Health Sections" });
    await waitFor(() => expect(within(tabs).getByRole("link", { name: /High Court APIs/ })).toHaveTextContent("(Not Working)"));
    expect(within(tabs).getByRole("link", { name: /District Court APIs/ })).toHaveTextContent("(Needs Attention)");
    // the services fixture has the virus scanner down
    await waitFor(() => expect(within(tabs).getByRole("link", { name: /ASLMS Services/ })).toHaveTextContent("(Not Working)"));
    await waitFor(() => expect(within(tabs).getByRole("link", { name: /Court Calls/ })).toHaveTextContent("(Needs Attention)"));
    expect(within(tabs).getByRole("link", { name: "Overview" }).querySelector("[data-testid='status-dot']")).toBeNull();
  });

  it("an unknown status never marks, and the token marks High Court APIs", async () => {
    routes(summary(true, { cnr: { status: "unknown" } }), { "GET /admin/system-health/token": tokenState(true, { status: "warn" }) });
    framed("/system/overview", <p>body</p>);
    const tabs = await screen.findByRole("navigation", { name: "System Health Sections" });
    await waitFor(() => expect(within(tabs).getByRole("link", { name: /High Court APIs/ })).toHaveTextContent("(Needs Attention)"));
    expect(within(tabs).getByRole("link", { name: /District Court APIs/ }).querySelector("[data-testid='status-dot']")).toBeNull();
  });

  it("the switched-off notice is one notice above the tab row", async () => {
    routes(summary(false));
    framed("/system/services", <p>body</p>);
    const notice = await screen.findByText(/Court calls are switched off on this server/);
    const tabs = screen.getByRole("navigation", { name: "System Health Sections" });
    expect(notice.compareDocumentPosition(tabs) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("Check Again re-reads the summary, the token and the services, and the Court Calls reads for a reader", async () => {
    const api = routes(summary(), {
      "GET /me": makeMe([...READER], "super_admin"),
      "GET /admin/data-health": MAIL,
      "GET /admin/napix/health": { window: { recent_resets: [] } },
    });
    framed("/system/overview", <p>body</p>);
    const button = await screen.findByRole("button", { name: "Check Again" });
    await waitFor(() => expect(api.calls.some((c) => c.path === "/admin/data-health")).toBe(true));
    const count = (path: string) => api.calls.filter((c) => c.path === path).length;
    const paths = ["/admin/system-health", "/admin/system-health/token", "/admin/system-health/services", "/admin/data-health"];
    await waitFor(() => paths.forEach((p) => expect(count(p)).toBeGreaterThan(0)));
    const before = Object.fromEntries(paths.map((p) => [p, count(p)]));
    await userEvent.click(button);
    await waitFor(() => paths.forEach((p) => expect(count(p)).toBe(before[p]! + 1)));
    expect(api.calls.filter((c) => c.method !== "GET")).toHaveLength(0);
  });

  it("Check Again on another tab leaves the Court Calls figures stale, so opening Court Calls reads them afresh", async () => {
    routes(summary(), {
      "GET /me": makeMe([...READER], "super_admin"),
      "GET /admin/data-health": MAIL,
      "GET /admin/napix/health": { window: { recent_resets: [] } },
    });
    const { client } = framed("/system/overview", <p>body</p>);
    // read earlier on the Court Calls tab (the test client never goes stale by itself)
    client.setQueryData(["data-health", "napix"], { window: { recent_resets: [] } });
    expect(client.getQueryState(["data-health", "napix"])?.isInvalidated).toBe(false);
    await userEvent.click(await screen.findByRole("button", { name: "Check Again" }));
    await waitFor(() => expect(client.getQueryState(["data-health", "napix"])?.isInvalidated).toBe(true));
  });
});

describe("the old addresses (decision 2)", () => {
  it.each([
    ["", {}, "/system/overview"],
    ["#court", {}, "/system/high-court"],
    ["#services", {}, "/system/services"],
    ["#calls", {}, "/system/overview"],
    ["", { api: "cnr", tab: "request" }, "/system/high-court?api=cnr&tab=request"],
    ["", { api: "token", tab: "token" }, "/system/high-court?api=token&tab=token"],
    ["", { api: "dc_cnr", tab: "request" }, "/system/district-court?api=dc_cnr&tab=request"],
  ])("%s %o goes to %s", async (hash, params, target) => {
    routes();
    window.history.replaceState(null, "", "/system" + hash);
    resetNav("/system");
    renderWithClient(<SystemIndex params={params} />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith(target));
  });

  it("#calls goes to Court Calls for a health reader", async () => {
    routes(summary(), { "GET /me": makeMe([...READER], "super_admin") });
    window.history.replaceState(null, "", "/system#calls");
    resetNav("/system");
    renderWithClient(<SystemIndex params={{}} />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/system/calls"));
  });
});

describe("Overview (decisions 8 and 9)", () => {
  it("the ring of both families, the server's sentence and the five figures", async () => {
    const data = summary();
    data.dc_window = dcWindow({ remaining: 982, next_reset_at: "2026-10-21T15:02:00+05:30", last_reading_at: "2026-10-21T14:04:45+05:30" });
    routes(data);
    renderWithClient(<SystemOverview />);
    expect(await screen.findByRole("img", { name: "98 % of Court Calls Answered" })).toBeInTheDocument();
    expect(await screen.findByText("1 is not working")).toBeInTheDocument();
    for (const label of [
      "Court Calls Answered (24 Hours)",
      "Typical Court Response (Median, 24 Hours)",
      "High Court Calls Left",
      "District Court Calls Left",
      "ASLMS Services Working",
    ]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
    expect(screen.getByText("812")).toBeInTheDocument();
    expect(screen.getByText("982")).toBeInTheDocument();
    expect(screen.getByText("resets about 15:02")).toBeInTheDocument();
    const kpi = screen.getByText("ASLMS Services Working").parentElement!;
    expect(kpi.querySelector("[class*='kpiSub-danger']")).not.toBeNull();
  });

  it("District Court Calls Left reads Not Known Yet without a reading", async () => {
    routes();
    renderWithClient(<SystemOverview />);
    const kpi = (await screen.findByText("District Court Calls Left")).parentElement!;
    expect(within(kpi).getByText("Not Known Yet")).toBeInTheDocument();
  });

  it("What Needs Attention: one line per other tab, each linking to it", async () => {
    routes(summary(true, { cnr: { status: "down" }, act: { status: "warn" }, dc_cnr: { status: "ok", d7: { calls: 3, answered: 3, failed: 0, rate: 1 } } }));
    renderWithClient(<SystemOverview />);
    const card = (await screen.findByRole("heading", { name: "What Needs Attention" })).closest("section")!;
    const line = (name: string) => within(card).getByRole("link", { name }).closest("li")!;
    expect(line("High Court APIs")).toHaveTextContent("1 Failing, 1 Unsteady, 15 Working");
    expect(line("High Court APIs")).toHaveTextContent("Not Working:");
    expect(within(card).getByRole("link", { name: "High Court APIs" })).toHaveAttribute("href", "/system/high-court");
    expect(line("District Court APIs")).toHaveTextContent("1 Working, 10 No Recent Calls");
    await waitFor(() => expect(line("ASLMS Services")).toHaveTextContent("Virus Scanner"));
    expect(within(card).queryByRole("link", { name: "Court Calls" })).toBeNull();
  });

  it("with no District Court call in 7 days the District Court line says so, unmarked", async () => {
    routes();
    renderWithClient(<SystemOverview />);
    const card = (await screen.findByRole("heading", { name: "What Needs Attention" })).closest("section")!;
    const line = within(card).getByRole("link", { name: "District Court APIs" }).closest("li")!;
    expect(line).toHaveTextContent("No District Court Calls in the Last 7 Days");
    expect(line.querySelector("[data-testid='status-dot']")).toBeNull();
    expect(within(card).getByRole("link", { name: "High Court APIs" }).closest("li")!).toHaveTextContent("All 17 Working");
  });
});

describe("High Court APIs (decisions 10 to 12)", () => {
  it("the token card, then the 17 cards in four groups, each heading with its count, title first and badge after", async () => {
    routes(summary(true, { cnr: { status: "down" } }));
    resetNav("/system/high-court");
    renderWithClient(<HighCourtTab params={{}} />);
    expect(await screen.findByRole("heading", { name: "Connection and Masters" })).toBeInTheDocument();
    for (const name of ["Cause Lists", "Case Details", "Searches"]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    const cards = screen.getAllByTestId(/^card-/);
    expect(cards).toHaveLength(17);
    for (const c of cards) {
      const head = c.querySelector("[data-ui='item-head']")!;
      expect(head.querySelector("[data-lead]")).toBeNull();
      const title = head.querySelector("button")!;
      const badge = head.lastElementChild!;
      expect(title.compareDocumentPosition(badge) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    const cases = screen.getByRole("heading", { name: "Case Details" }).closest("section")!;
    expect(within(cases).getByText(/3 of 4 Working/)).toBeInTheDocument();
    expect(within(cases).getByText(/Not Working:/)).toBeInTheDocument();
    expect(screen.getByTestId("token-card")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "High Court APIs" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Test now/ })).toBeNull();
  });

  it("the Connection Check card names the District Court allowance", async () => {
    routes();
    renderWithClient(<HighCourtTab params={{}} />);
    const card = await screen.findByTestId("card-overview");
    expect(within(card).getByText("Its calls count against the District Court allowance.")).toBeInTheDocument();
    expect(within(screen.getByTestId("card-cnr")).queryByText(/District Court allowance/)).toBeNull();
  });

  it("a card with no recent calls shows its badge in full", async () => {
    routes(summary(true, { cnr: { status: "unknown" } }));
    renderWithClient(<HighCourtTab params={{}} />);
    const card = await screen.findByTestId("card-cnr");
    const head = card.querySelector("[data-ui='item-head']") as HTMLElement;
    expect(within(head).getByText("No Recent Calls")).toBeInTheDocument();
  });
});

describe("District Court APIs (decision 13)", () => {
  it("the allowance card with its help line, then the 11 cards in three groups", async () => {
    routes();
    renderWithClient(<DistrictCourtTab params={{}} />);
    const allowance = (await screen.findByRole("heading", { name: "District Court Allowance" })).closest("section")!;
    expect(within(allowance).getByText("No District Court Calls in the Last 6 Hours")).toBeInTheDocument();
    expect(within(allowance).getByText(/Connection Check on the High Court APIs tab/)).toBeInTheDocument();
    for (const name of ["Masters", "Case Details", "Searches"]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    expect(screen.getAllByTestId(/^card-dc_/)).toHaveLength(11);
    expect(within(screen.getByTestId("card-dc_cnr")).getByRole("button", { name: "Case Details by CNR: Details" })).toBeInTheDocument();
    expect(screen.queryByTestId("card-cnr")).toBeNull();
  });

  it("the allowance card's figures and resets", async () => {
    const data = summary();
    data.dc_window = dcWindow({
      status: "current",
      remaining: 982,
      calls: 17,
      observed_at: "2026-10-21T14:02:00+05:30",
      next_reset_at: "2026-10-21T15:02:00+05:30",
      last_reading_at: "2026-10-21T14:04:45+05:30",
      recent_resets: [
        { observed_at: "2026-10-21T14:02:00+05:30", previous_at: "2026-10-21T14:01:30+05:30", previous_remaining: 120, remaining: 999, precise: true },
      ],
    });
    routes(data);
    renderWithClient(<DistrictCourtTab params={{}} />);
    const card = (await screen.findByRole("heading", { name: "District Court Allowance" })).closest("section")!;
    expect(within(card).getByText("982")).toBeInTheDocument();
    expect(within(card).getByText("15:02")).toBeInTheDocument();
    expect(within(card).getByText("17")).toBeInTheDocument();
    expect(within(within(card).getByRole("table", { name: "District Court Window Resets" })).getByText("Seen Exactly")).toBeInTheDocument();
  });

  it("an old reading with no reset seen reads Not Known Yet", async () => {
    const data = summary();
    data.dc_window = dcWindow({ last_reading_at: "2026-10-21T12:00:00+05:30", calls: 0 });
    routes(data);
    renderWithClient(<DistrictCourtTab params={{}} />);
    const card = (await screen.findByRole("heading", { name: "District Court Allowance" })).closest("section")!;
    expect(within(card).getAllByText("Not Known Yet")).toHaveLength(3);
  });
});

describe("ASLMS Services (decisions 16 to 18)", () => {
  const GROUPED = {
    ...SERVICES,
    services: [
      ...SERVICES.services,
      { key: "redis", label: "Redis", group: "core", status: "warn" as const, headline: "Slow", facts: [], duration_ms: 9 },
    ],
    groups: [
      { key: "core", label: "Portal and Database", working: 1, total: 2, status: "warn" as const },
      { key: "documents", label: "Documents and Backups", working: 0, total: 1, status: "down" as const },
    ],
  };

  it("the groups are inner tabs with counts and marks, opening on the first group marked danger", async () => {
    routes(summary(), { "GET /admin/system-health/services": GROUPED });
    resetNav("/system/services");
    renderWithClient(<ServicesTab params={{}} />);
    const list = await screen.findByRole("tablist", { name: "Service Groups" });
    const tabs = within(list).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual([
      "Portal and Database1/2 (1 of 2 Working) (Needs Attention)",
      "Documents and Backups0/1 (0 of 1 Working) (Not Working)",
    ]);
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    const card = screen.getByTestId("service-clamav");
    expect(within(card).getByText("Not Working")).toBeInTheDocument();
    expect(within(card).getByText("The virus scanner does not answer")).toBeInTheDocument();
    expect(screen.queryByTestId("service-api")).toBeNull();
  });

  it("arrow keys move between groups and the group is written to the address", async () => {
    routes(summary(), { "GET /admin/system-health/services": GROUPED });
    resetNav("/system/services");
    renderWithClient(<ServicesTab params={{ group: "core" }} />);
    const first = await screen.findByRole("tab", { name: /Portal and Database/ });
    expect(first).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("service-redis")).toBeInTheDocument();
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowRight" });
    const second = screen.getByRole("tab", { name: /Documents and Backups/ });
    expect(second).toHaveAttribute("aria-selected", "true");
    expect(second).toHaveFocus();
    expect(window.location.pathname + window.location.search).toBe("/system/services?group=documents");
  });

  it("each check opens its facts under Show Details", async () => {
    routes();
    renderWithClient(<ServicesTab params={{ group: "core" }} />);
    const card = await screen.findByTestId("service-api");
    await userEvent.click(within(card).getByRole("button", { name: "Show Details" }));
    expect(within(card).getByText("3.0.0")).toBeInTheDocument();
  });
});

describe("the console through the tabs", () => {
  it("still opens the High Court console from a card", async () => {
    routes();
    resetNav("/system/high-court");
    renderWithClient(<HighCourtTab params={{}} />);
    fireEvent.click(await screen.findByTestId("card-cnr"));
    expect(nav.push).toHaveBeenCalledWith("/system/high-court?api=cnr&tab=request");
  });

  it("the Overview figures read both families' cards", async () => {
    const extra: Record<string, Partial<ApiCard>> = {
      dc_cnr: { h24: { calls: 100, answered: 0, failed: 100, rate: 0, p50_ms: null, p95_ms: null } },
    };
    routes(summary(true, extra));
    renderWithClient(<SystemOverview />);
    // 17 × 118 answered of 17 × 120 + 100 calls: 2,006 of 2,140
    expect(await screen.findByRole("img", { name: "94 % of Court Calls Answered" })).toBeInTheDocument();
  });
});
