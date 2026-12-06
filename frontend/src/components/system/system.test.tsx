import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Sidebar } from "@/components/shell/PortalShell";
import { resetNav } from "@/test/nav";
import { browserApi, labels, makeMe, renderWithClient } from "@/test/render";
import { dcWindow, routes, summary } from "@/test/systemFixtures";

import { SystemHealth } from "./SystemHealth";

beforeEach(() => {
  resetNav("/system");
});

afterEach(() => {
  vi.useRealTimers();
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
});

describe("the System health screen", () => {
  it("renders the 17 cards in four groups, each title first and its badge after (design portal-ui-kit-fixes, decision 12)", async () => {
    routes();
    renderWithClient(<SystemHealth params={{}} />);
    expect(await screen.findByRole("heading", { name: "Connection and Masters" })).toBeInTheDocument();
    for (const name of ["Cause Lists", "Case Details", "Searches"]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    const cards = screen.getAllByTestId(/^card-/);
    expect(cards).toHaveLength(17);
    for (const c of cards) {
      const head = c.querySelector("[data-ui='item-head']")!;
      expect(head).not.toBeNull();
      expect(head.querySelector("[data-lead]")).toBeNull();
      const title = head.querySelector("button")!;
      const badge = within(head as HTMLElement).getByText("Working");
      // the title button comes before the badge in DOM order
      expect(title.compareDocumentPosition(badge) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(within(screen.getByTestId("card-cnr")).getByRole("button", { name: "Case Details by CNR: Details" })).toBeInTheDocument();
    expect(screen.getByText("17 of 17 working")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Test now/ })).toBeNull();
  });

  it("a card with no recent calls shows its badge in full", async () => {
    routes(summary(true, { cnr: { status: "unknown" } }));
    renderWithClient(<SystemHealth params={{}} />);
    const card = await screen.findByTestId("card-cnr");
    const head = card.querySelector("[data-ui='item-head']") as HTMLElement;
    expect(within(head).getByText("No Recent Calls")).toBeInTheDocument();
    expect(head.querySelector("[data-lead]")).toBeNull();
  });

  it("shows the overview: ring, the server's sentence and the four figures", async () => {
    routes();
    renderWithClient(<SystemHealth params={{}} />);
    expect(await screen.findByRole("img", { name: "98 % Answered" })).toBeInTheDocument();
    expect(await screen.findByText("1 is not working")).toBeInTheDocument();
    expect(screen.getByText("Court Calls Answered (24 Hours)")).toBeInTheDocument();
    expect(screen.getByText("High Court Calls Left")).toBeInTheDocument(); // napix-window-per-family, decision 9
    expect(screen.getByText("resets about 14:34")).toBeInTheDocument();
    expect(screen.getByText("ASLMS Services Working")).toBeInTheDocument();
  });

  it("shows the District Court Allowance card with its figures and resets (napix-window-per-family, decision 9)", async () => {
    const data = summary();
    data.dc_window = dcWindow({
      status: "current",
      remaining: 982,
      calls: 17,
      observed_at: "2026-10-21T14:02:00+05:30",
      next_reset_at: "2026-10-21T15:02:00+05:30",
      last_reading_at: "2026-10-21T14:04:45+05:30",
      recent_resets: [
        {
          observed_at: "2026-10-21T14:02:00+05:30",
          previous_at: "2026-10-21T14:01:30+05:30",
          previous_remaining: 120,
          remaining: 999,
          precise: true,
        },
      ],
    });
    routes(data);
    renderWithClient(<SystemHealth params={{}} />);
    const card = (await screen.findByRole("heading", { name: "District Court Allowance" })).closest("section")!;
    expect(within(card).getByText("982")).toBeInTheDocument();
    expect(within(card).getByText("15:02")).toBeInTheDocument();
    expect(within(card).getByText("Calls Since the Last Reset")).toBeInTheDocument();
    expect(within(card).getByText("17")).toBeInTheDocument();
    const resets = within(card).getByRole("table", { name: "District Court Window Resets" });
    expect(within(resets).getByText("Seen Exactly")).toBeInTheDocument();
    // the headline's calls left stay the High Court window's
    expect(screen.getByText("High Court Calls Left")).toBeInTheDocument();
    expect(screen.getByText("812")).toBeInTheDocument();
  });

  it("the District Court Allowance card says when no District Court call was made in 6 hours", async () => {
    routes();
    renderWithClient(<SystemHealth params={{}} />);
    const card = (await screen.findByRole("heading", { name: "District Court Allowance" })).closest("section")!;
    expect(within(card).getByText("No District Court Calls in the Last 6 Hours")).toBeInTheDocument();
    expect(within(card).queryByRole("table")).toBeNull();
  });

  it("the District Court Allowance card reads Not Known Yet for an old reading with no reset seen", async () => {
    const data = summary();
    data.dc_window = dcWindow({ last_reading_at: "2026-10-21T12:00:00+05:30", calls: 0 });
    routes(data);
    renderWithClient(<SystemHealth params={{}} />);
    const card = (await screen.findByRole("heading", { name: "District Court Allowance" })).closest("section")!;
    expect(within(card).getAllByText("Not Known Yet")).toHaveLength(3);
  });

  it("the overview sentence stands alone with no badge before it; the Services Working figure carries the danger tone", async () => {
    // design portal-screen-fixes-oversight, decision 8
    routes();
    renderWithClient(<SystemHealth params={{}} />);
    const sentence = await screen.findByText("1 is not working");
    const line = sentence.closest("p")!;
    expect(line).toHaveTextContent(/^1 is not working$/);
    expect(line.querySelector("[data-ui='badge'], [class*='badge']")).toBeNull();
    const kpi = screen.getByText("ASLMS Services Working").parentElement!;
    expect(kpi.querySelector("[class*='kpiSub-danger']")).not.toBeNull();
  });

  it("lists the services with words, and Check services again is the only primary button", async () => {
    const api = routes();
    renderWithClient(<SystemHealth params={{}} />);
    const list = (await screen.findByText("Virus Scanner")).closest("ul")!;
    expect(list).not.toBeNull();
    expect(within(list).getByText("Not Working")).toBeInTheDocument();
    expect(within(list).getAllByText("Working").length).toBeGreaterThan(0);
    await screen.findAllByTestId(/^card-/);
    const primaries = document.querySelectorAll("button[data-variant='primary']");
    expect(primaries).toHaveLength(1);
    expect(primaries[0]).toHaveTextContent("Check Services Again");
    const before = api.calls.filter((c) => c.path === "/admin/system-health/services").length;
    await userEvent.click(screen.getByRole("button", { name: "Check Services Again" }));
    await waitFor(() =>
      expect(api.calls.filter((c) => c.path === "/admin/system-health/services").length).toBe(before + 1),
    );
  });

});
