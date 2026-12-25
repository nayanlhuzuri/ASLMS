/**
 * Update From the Court and Fetch Order on the case (design data-collection-redesign, decisions 50-56, round 4): the
 * buttons by `cases.update_from_court` on the rail, the claim modal's and the side panel's Court Record and every order
 * row; the incomplete notice for every reader; "Last updated from the court"; the progress panel in place of the
 * button, one request for a double click, re-attaching to a running update; on finish the case read again and the
 * toast; the used-up limit; Fetch Order's "Fetching…" and Try Again.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { FilePanel } from "@/components/files/FilePanel";
import { OrderRow } from "@/components/claim/OrderRow";
import { caseKey } from "@/lib/api/hooks";
import type { CaseDetail, CaseUpdateState, Order, Permission } from "@/lib/api/types";
import { resetNav } from "@/test/nav";
import { withNextHearing } from "@/test/nextHearing";
import { browserApi, json, makeMe, renderWithClient, toastStatus } from "@/test/render";

import { CaseHeader } from "./CaseFrame";
import { CourtRecord, incompleteParts, IncompleteNotice } from "./CourtUpdate";
import { Rail } from "./Rail";

const REF = "ASLMS-GHC-CASE-2026-000001";
const BASE = `/cases/${REF}`;
const FN: Permission = "cases.update_from_court";

function detail(extra: Partial<CaseDetail> = {}): CaseDetail {
  return withNextHearing(
    {
      id: "c-1",
      ref_no: "ASLMS/GHC/CASE/2026/000001",
      identity: { case_no_text: "WP(C)/1234/2026" },
      custody: null,
      ownership: { primary: null, watchers: [] },
      parties_as_printed: { petitioner_summary: "A", respondent_summary: "State of Assam" },
      workflow: { note_mode: null, upload: false, set_stage: false, next_dates: false, close: false, reopen: false },
      status: { status: "pending", next_hearing_date: null },
      portal: { last_full_refresh_at: "2026-10-21T08:35:00Z", is_provisional: false },
      dossier_status: "fetched",
      manual_entry: false,
      merged_into_ref_no: null,
      court_data: { orders_total: 40, orders_missing: 3, orders_not_available: 1, update_running: null },
      counts: { documents: 0, hearings: 0, links: 0, listings: 0, my_drafts: 0, notes: 0, orders: 40, timeline: 0 },
      ...extra,
    } as unknown as CaseDetail,
    extra,
  );
}

function order(extra: Partial<Order> = {}): Order {
  return {
    id: "o-7",
    order_no: "7",
    order_date: "2026-10-12",
    order_details: "Daily Order",
    kind: "order",
    download_status: "pending",
    document_id: null,
    source: "napix",
    ...extra,
  } as unknown as Order;
}

function state(extra: Partial<CaseUpdateState> = {}): CaseUpdateState {
  return {
    request_id: "r-1",
    kind: "case",
    asked_at: "2026-10-26T09:00:00Z",
    states: { waiting: 0, waiting_retry: 0, fetching: 1, done: 1, not_found: 0, failed: 0 },
    finished: false,
    steps: { details: "done", orders: { stored: 12, total: 40, not_available: 1, waiting: 27, failed: 0 } },
    details_fetched_at: "2026-10-21T08:35:00Z",
    window: { remaining: 500, next_reset_at: null, limit_used_up: false, resumes_at: null, family: "hc" },
    ...extra,
  };
}

function routes(functions: Permission[], more: Record<string, unknown> = {}) {
  return {
    "GET /me": makeMe(functions),
    [`GET ${BASE}/custody`]: { card: null, legs: [], total: 0, remarks_shown: false },
    [`GET ${BASE}/listings`]: { items: [], total: 0 },
    [`GET ${BASE}/ownership`]: { primary: null, watchers: [], recommendations: [], actions: {}, open_transfer: null },
    ...more,
  };
}

const posts = (calls: { method: string; path: string }[], tail: string) =>
  calls.filter((c) => c.method === "POST" && c.path.endsWith(tail)).length;

beforeEach(() => resetNav(BASE));

describe("the incomplete notice (decisions 51 and 55)", () => {
  it("names the missing details and orders in a fixed order, and nothing for a complete record", () => {
    expect(incompleteParts(detail({ dossier_status: "pending" }))).toEqual([
      "Case details not fetched yet",
      "3 orders not fetched",
      "1 order not available at the court",
    ]);
    const complete = detail({ court_data: { orders_total: 4, orders_missing: 0, orders_not_available: 0, update_running: null } });
    expect(incompleteParts(complete)).toEqual([]);
    expect(incompleteParts(detail({ dossier_status: "pending", manual_entry: true, court_data: null }))).toEqual([]);
  });

  it("is shown to every reader of the case, without the button", async () => {
    browserApi(routes(["cases.view_scope"]));
    renderWithClient(<CourtRecord caseRef={REF} c={detail({ dossier_status: "pending" })} />);
    const record = await screen.findByRole("region", { name: "Court Record" });
    expect(within(record).getByText(/Case details not fetched yet · 3 orders not fetched/)).toBeInTheDocument();
    expect(within(record).queryByRole("button", { name: "Update From the Court" })).toBeNull();
  });

  it("sits in the case page's header for a reader with no function", async () => {
    browserApi(routes(["cases.view_scope"]));
    renderWithClient(<CaseHeader c={detail()} caseRef={REF} onOpen={() => {}} />);
    expect(await screen.findByText(/3 orders not fetched · 1 order not available at the court/)).toBeInTheDocument();
  });

  it("says nothing on a complete record", () => {
    renderWithClient(
      <IncompleteNotice c={detail({ court_data: { orders_total: 1, orders_missing: 0, orders_not_available: 0, update_running: null } })} />,
    );
    expect(document.querySelector("[data-court-incomplete]")).toBeNull();
  });
});

describe("Update From the Court (decisions 51-53)", () => {
  it("is hidden on the rail without cases.update_from_court", async () => {
    browserApi(routes(["cases.view_scope", "admin.napix_refetch"]));
    renderWithClient(<Rail c={detail()} caseRef={REF} wide onAction={() => {}} onRemarks={() => {}} />);
    await screen.findByRole("region", { name: "Next Hearing" });
    expect(screen.queryByRole("button", { name: "Update From the Court" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Court Record" })).toBeNull();
  });

  it("shows on the rail for a holder with Last updated from the court under it", async () => {
    browserApi(routes([FN]));
    renderWithClient(<Rail c={detail()} caseRef={REF} wide onAction={() => {}} onRemarks={() => {}} />);
    const card = await screen.findByRole("region", { name: "Court Record" });
    const button = await within(card).findByRole("button", { name: "Update From the Court" });
    expect(button).toHaveAttribute("data-variant", "secondary");
    expect(button.getAttribute("title")).toMatch(/never fetched again/);
    expect(within(card).getByText(/Last updated from the court: 21 Oct 2026/)).toBeInTheDocument();
  });

  it("turns into the progress panel; a double click sends one request", async () => {
    const api = browserApi(
      routes([FN], {
        [`POST ${BASE}/update-from-court`]: () =>
          json(202, { request_id: "r-1", already_running: false, window_remaining: 500, limit_used_up: false, resumes_at: null, family: "hc" }),
        [`GET ${BASE}/court-update`]: state(),
      }),
    );
    renderWithClient(<CourtRecord caseRef={REF} c={detail()} />);
    const button = await screen.findByRole("button", { name: "Update From the Court" });
    await userEvent.dblClick(button);
    const panel = await screen.findByRole("region", { name: "Updating From the Court" });
    expect(await within(panel).findByText("12 of 40 stored · 1 not available at the court")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Update From the Court" })).toBeNull();
    expect(posts(api.calls, "/update-from-court")).toBe(1);
    expect(api.calls.some((c) => c.path === `${BASE}/court-update?request_id=r-1`)).toBe(true);
  });

  it("re-attaches to the running request on an already_running answer and says when a used-up limit lets it run", async () => {
    const api = browserApi(
      routes([FN], {
        [`POST ${BASE}/update-from-court`]: {
          request_id: "r-9",
          already_running: true,
          window_remaining: 0,
          limit_used_up: true,
          resumes_at: "2026-10-26T11:05:00Z",
          family: "hc",
        },
        [`GET ${BASE}/court-update`]: state({
          request_id: "r-9",
          steps: { details: "waiting", orders: { stored: 0, total: 0, not_available: 0, waiting: 0, failed: 0 } },
          window: { remaining: 0, next_reset_at: null, limit_used_up: true, resumes_at: "2026-10-26T11:05:00Z", family: "hc" },
        }),
      }),
    );
    renderWithClient(<CourtRecord caseRef={REF} c={detail()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Update From the Court" }));
    expect(await screen.findByText("The court's hourly limit is used up; this update will run at about 16:35.")).toBeInTheDocument();
    await waitFor(() => expect(api.calls.some((c) => c.path === `${BASE}/court-update?request_id=r-9`)).toBe(true));
  });

  it("shows the panel at once for an update already running on the case", async () => {
    browserApi(routes([FN], { [`GET ${BASE}/court-update`]: state({ request_id: "r-5" }) }));
    const running = detail({ court_data: { orders_total: 40, orders_missing: 3, orders_not_available: 1, update_running: "r-5" } });
    renderWithClient(<CourtRecord caseRef={REF} c={running} />);
    expect(await screen.findByRole("region", { name: "Updating From the Court" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Update From the Court" })).toBeNull();
  });

  it("on finish reads the case again and shows the toast", async () => {
    let reads = 0;
    const api = browserApi(
      routes([FN], {
        [`POST ${BASE}/update-from-court`]: () =>
          json(202, { request_id: "r-1", already_running: false, window_remaining: 500, limit_used_up: false, resumes_at: null, family: "hc" }),
        [`GET ${BASE}/court-update`]: () => {
          reads += 1;
          return reads === 1 ? state() : state({ finished: true, steps: { details: "done", orders: { stored: 39, total: 40, not_available: 1, waiting: 0, failed: 0 } } });
        },
        [`GET ${BASE}`]: detail(),
      }),
    );
    const { client } = renderWithClient(<CourtRecord caseRef={REF} c={detail()} />);
    client.setQueryData([...caseKey(REF), "overview"], detail());
    await userEvent.click(await screen.findByRole("button", { name: "Update From the Court" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("Case updated from the court."), { timeout: 5000 });
    // every query of the case (summary, details, orders, documents, hearings, timeline) is read again
    expect(client.getQueryState([...caseKey(REF), "overview"])?.isInvalidated).toBe(true);
    expect(api.calls.filter((c) => c.path.startsWith(`${BASE}/court-update`)).length).toBeGreaterThanOrEqual(2);
    expect(await screen.findByRole("button", { name: "Update From the Court" })).toBeInTheDocument();
  });

  it("is not offered on a case entered by hand or a merged case", async () => {
    browserApi(routes([FN]));
    renderWithClient(<CourtRecord caseRef={REF} c={detail({ manual_entry: true })} />);
    renderWithClient(<CourtRecord caseRef={REF} c={detail({ merged_into_ref_no: "ASLMS/GHC/CASE/2026/000002" })} />);
    await screen.findAllByRole("region", { name: "Court Record" });
    expect(screen.queryByRole("button", { name: "Update From the Court" })).toBeNull();
  });
});

describe("the inbox side panel (decision 51)", () => {
  const caseRef = { id: "c-1", ref_no: "ASLMS/GHC/CASE/2026/000001", cnr: null, case_no_text: "WP(C)/1234/2026" };

  it("shows the notice to every reader and the button to holders", async () => {
    browserApi(routes(["cases.view_scope"], { [`GET ${BASE}`]: detail() }));
    const { unmount } = renderWithClient(<FilePanel caseRef={caseRef} facts={[]} remark={null} onClose={() => {}} />);
    const panel = await screen.findByRole("dialog", { name: "Case Details" });
    expect(await within(panel).findByText(/3 orders not fetched/)).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Update From the Court" })).toBeNull();
    unmount();
    browserApi(routes([FN], { [`GET ${BASE}`]: detail() }));
    renderWithClient(<FilePanel caseRef={caseRef} facts={[]} remark={null} onClose={() => {}} />);
    const again = await screen.findByRole("dialog", { name: "Case Details" });
    expect(await within(again).findByRole("button", { name: "Update From the Court" })).toBeInTheDocument();
  });
});

describe("Fetch Order (decisions 51-52)", () => {
  it("says the state to every reader and offers no button without the function", async () => {
    browserApi(routes(["documents.view"]));
    renderWithClient(
      <>
        <OrderRow caseRef={REF} order={order()} />
        <OrderRow caseRef={REF} order={order({ id: "o-8", download_status: "not_available" })} />
        <OrderRow caseRef={REF} order={order({ id: "o-9", download_status: "stored", document_id: "d-9" })} />
      </>,
    );
    expect(await screen.findByText("Not fetched yet")).toBeInTheDocument();
    expect(screen.getByText("Not available at the court")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Fetch Order|Try Again/ })).toBeNull();
    expect(document.querySelectorAll("[data-order-fetch]")).toHaveLength(2);
  });

  it("is Fetch Order for a holder, Try Again for an order not available, and the row reads Fetching… while it runs", async () => {
    const api = browserApi(
      routes([FN], {
        [`POST ${BASE}/orders/o-8/fetch`]: () =>
          json(202, { request_id: "r-3", already_running: false, window_remaining: 500, limit_used_up: false, resumes_at: null, family: "hc" }),
        [`GET ${BASE}/court-update`]: state({ request_id: "r-3", kind: "order", steps: { details: null, orders: { stored: 0, total: 2, not_available: 1, waiting: 1, failed: 0 } } }),
      }),
    );
    renderWithClient(
      <>
        <OrderRow caseRef={REF} order={order()} />
        <OrderRow caseRef={REF} order={order({ id: "o-8", download_status: "not_available" })} />
      </>,
    );
    expect(await screen.findByRole("button", { name: "Fetch Order" })).toHaveAttribute("data-size", "sm");
    await userEvent.click(screen.getByRole("button", { name: "Try Again" }));
    expect(await screen.findByText("Fetching…")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try Again" })).toBeNull();
    expect(posts(api.calls, "/orders/o-8/fetch")).toBe(1);
  });

  it("leaves an uploaded order alone", async () => {
    browserApi(routes([FN]));
    renderWithClient(<OrderRow caseRef={REF} order={order({ source: "upload" })} />);
    await screen.findByText("Daily Order");
    expect(document.querySelector("[data-order-fetch]")).toBeNull();
  });
});
