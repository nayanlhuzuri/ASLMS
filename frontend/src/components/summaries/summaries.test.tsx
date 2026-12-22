/**
 * Design similar-and-summaries-portal, "Tests" (frontend): the AI Summary and Similar Cases tabs shown by the Assistant
 * rule; the AI Summary tab's request (once per visit, by its rule), its polling, every state in words, the request's
 * refusals, the label strip, the citation buttons, the Source dialog with its passage, the removal block, the orders
 * left out, the versions history and an older version; the order block under "What the Order Says".
 */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { OrderSaysView } from "@/components/case/OrderSays";
import type { AiSummary, AiSummaryVersion, AiSummaryVersionBrief, Me, Order, OrderSections, Permission } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { CASE_TABS, caseTabsFor } from "@/lib/routes";
import { nav, resetNav } from "@/test/nav";
import { browserApi, json, makeMe, renderWithClient } from "@/test/render";

import { OrderSummary } from "./OrderSummary";
import { SummaryTab } from "./SummaryTab";

const REF = "ASLMS-GHC-CASE-2026-000001";
const BASE = `/cases/${REF}/summary`;
const FNS: Permission[] = ["cases.view_scope", "documents.view", "assistant.use"];
const LABEL = "AI Summary: Check Against the Orders";
const REMOVED =
  "[Removed by ASLMS: 2 sentences whose quotes, dates, numbers, case numbers, names or outcomes were not found in the orders they cite.]";
const FIXED = "Written by the local model from the court's orders and case details only. Each sentence names its source; check them against the orders.";

function me(functions: Permission[] = FNS, mode: Me["assistant_mode"] = "ollama"): Me {
  return makeMe(functions, "dept_officer", { assistant_mode: mode });
}

function version(extra: Partial<AiSummaryVersion> = {}): AiSummaryVersion {
  return {
    id: "v-3",
    version: 3,
    written_at: "2026-12-10T09:30:00Z",
    model: "qwen3.5:4b",
    outcome: "written",
    trigger: "new_order",
    parts: [
      {
        key: "about",
        heading: "What the Case Is About",
        items: [
          { text: "The petitioners seek regularisation as teachers [S1].", labels: ["S1"], refs: [] },
          { text: "They were engaged on contract in 2012 [S2].", labels: ["S2"], refs: [{ label: "S2", page: 3, src: [10, 20], exact: true }] },
        ],
      },
      {
        key: "history",
        heading: "What the Court Has Ordered",
        items: [
          { text: "The court called for a reply [S3].", labels: ["S3"], refs: [] },
          { text: "It then listed the case [S9].", labels: ["S9"], refs: [] },
        ],
      },
    ],
    removed_note: REMOVED,
    shortened: 0,
    withheld_text: null,
    citations: [
      { label: "S1", kind: "case_details", cited: true },
      {
        label: "S2",
        kind: "court_order",
        order_id: "o-1",
        order_date: "2026-03-12",
        form: "interim",
        part: "body",
        paragraphs: [2, 3],
        page: 2,
        page_to: 3,
        src: [10, 20],
        text_changed: false,
      },
      {
        label: "S3",
        kind: "court_order",
        order_id: "o-2",
        order_date: "2026-04-01",
        form: "final",
        part: "conclusion",
        paragraphs: [5, 5],
        page: 4,
        page_to: null,
        src: [1, 2],
        text_changed: true,
      },
    ],
    orders_given: 3,
    orders_total: 5,
    left_out: [
      { order_id: "o-4", order_date: "2025-01-02", reason: "procedural_left_out" },
      { order_id: "o-5", order_date: null, reason: "too_old_to_read" },
    ],
    ...extra,
  };
}

function summary(state: AiSummary["state"], extra: Partial<AiSummary> = {}): AiSummary {
  const held = !["none", "writing"].includes(state);
  return { state, label: LABEL, summary: held ? version() : null, versions: held ? 3 : 0, request: null, ...extra };
}

const PASSAGE = {
  order_id: "o-1",
  document_id: "d-1",
  page: 3,
  page_count: 5,
  page_text: "1. Heard.\n2. The petitioners were engaged on contract in 2012.\n3. List after four weeks.",
  highlights: [{ start: 10, end: 60, kind: "passage", exact: true }],
  text_changed: false,
};

beforeEach(() => {
  resetNav(`/cases/${REF}/summary`);
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
});

function posts(calls: { method: string; path: string }[]) {
  return calls.filter((c) => c.method === "POST" && c.path === `${BASE}/request`);
}

describe("summary tab shown by the assistant rule (decisions 2, 3 and 11)", () => {
  it("AI Summary and Similar Cases with assistant.use and a mode not off; none otherwise", () => {
    const keys = (m: Me) => caseTabsFor(m).map((t) => t.key);
    expect(keys(me())).toEqual(expect.arrayContaining(["summary", "similar", "assistant"]));
    expect(keys(me(["cases.view_scope", "documents.view"]))).not.toEqual(expect.arrayContaining(["summary"]));
    expect(keys(me(FNS, "off"))).not.toContain("similar");
    expect(keys(me(FNS, "off"))).not.toContain("summary");
  });

  it("AI Summary second; Similar Cases under More after Linked Cases", () => {
    const main = CASE_TABS.filter((t) => !t.more).map((t) => t.key);
    const more = CASE_TABS.filter((t) => t.more).map((t) => t.key);
    expect(main.indexOf("summary")).toBe(1);
    expect(more.indexOf("similar")).toBe(more.indexOf("links") + 1);
  });
});

describe("summary request on opening the tab (decision 4)", () => {
  it("a summary not yet written is asked for once per visit; the POST's answer replaces the GET's", async () => {
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("none"),
      [`POST ${BASE}/request`]: summary("writing", { request: { state: "waiting", created_at: "2026-12-15T10:00:00Z" } }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText(/ASLMS is writing this case's summary/)).toBeInTheDocument();
    await waitFor(() => expect(posts(api.calls)).toHaveLength(1));
    expect(screen.getAllByRole("status").length).toBeGreaterThan(0);
    expect(posts(api.calls)).toHaveLength(1);
  });

  it("a current, withheld or switched-off summary asks nothing; a waiting request asks nothing", async () => {
    for (const data of [
      summary("current"),
      summary("withheld", { summary: version({ outcome: "withheld", withheld_text: "No summary supported by the orders could be written. Open the orders to read them." }) }),
      summary("paused", { summary: null, versions: 0 }),
      summary("writing", { request: { state: "waiting", created_at: "2026-12-15T10:00:00Z" } }),
    ]) {
      const api = browserApi({ "GET /me": me(), [`GET ${BASE}`]: data });
      const { unmount } = renderWithClient(<SummaryTab caseRef={REF} />);
      await waitFor(() => expect(api.calls.some((c) => c.path === BASE)).toBe(true));
      await act(async () => {
        await new Promise((r) => setTimeout(r, 20));
      });
      expect(posts(api.calls)).toHaveLength(0);
      unmount();
    }
  });

  it("not after a request that failed since the current version; its notice shows above the state", async () => {
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("out_of_date", {
        request: { state: "failed", created_at: "2026-12-12T00:00:00Z", message: "The summary could not be written. ASLMS will try again." },
      }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText("The summary could not be written. ASLMS will try again.")).toBeInTheDocument();
    expect(screen.getByText("Out of Date")).toBeInTheDocument();
    expect(posts(api.calls)).toHaveLength(0);
  });
});

describe("summary polling (decision 4)", () => {
  it("reads again every 15 s while writing, and stops once the summary is current", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: () => {
        n += 1;
        return n < 3 ? summary("writing", { request: { state: "running", created_at: "2026-12-15T10:00:00Z" } }) : summary("current");
      },
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    await screen.findByText(/ASLMS is writing this case's summary/);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    expect(await screen.findByText("What the Case Is About")).toBeInTheDocument();
    const reads = api.calls.filter((c) => c.path === BASE).length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(45_000);
    });
    expect(api.calls.filter((c) => c.path === BASE).length).toBe(reads);
    expect(posts(api.calls)).toHaveLength(0);
  });
});

describe("summary states in words (decision 6)", () => {
  async function show(data: AiSummary, functions: Permission[] = FNS) {
    browserApi({ "GET /me": me(functions), [`GET ${BASE}`]: data, [`POST ${BASE}/request`]: data });
    renderWithClient(<SummaryTab caseRef={REF} />);
    await screen.findByRole("region", { name: "AI Summary" });
    await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
  }

  it("current: the label strip first, the facts line, the parts; the code never printed", async () => {
    await show(summary("current"));
    const strip = document.querySelector("[data-ui='ai-label-strip']")!;
    expect(strip).toBeInTheDocument();
    expect(within(strip as HTMLElement).getByText("AI")).toBeInTheDocument();
    expect(within(strip as HTMLElement).getByText(LABEL)).toBeInTheDocument();
    expect(within(strip as HTMLElement).getByText(FIXED)).toBeInTheDocument();
    const region = screen.getByRole("region", { name: "AI Summary" });
    expect(region.querySelector("[data-ui]")).toBe(strip.closest("[data-state]")?.querySelector("[data-ui]"));
    expect(screen.getByText("From 3 of 5 Orders")).toBeInTheDocument();
    expect(screen.getByText("qwen3.5:4b")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What the Case Is About" })).toBeInTheDocument();
    expect(region.textContent).not.toMatch(/\bcurrent\b|out_of_date/);
  });

  it("refreshing and out of date: the badge and the line, then the old version", async () => {
    await show(summary("refreshing", { request: { state: "running", created_at: "2026-12-15T10:00:00Z" } }));
    expect(screen.getByText("Out of Date, Refreshing")).toBeInTheDocument();
    expect(screen.getByText(/ASLMS is writing a new version; until it appears, this one may miss the latest order\./)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What the Case Is About" })).toBeInTheDocument();
  });

  it("withheld: the server's words and the link to the Orders tab", async () => {
    await show(
      summary("withheld", {
        summary: version({ outcome: "withheld", parts: [], withheld_text: "No summary supported by the orders could be written. Open the orders to read them." }),
      }),
    );
    expect(screen.getByText("No summary supported by the orders could be written. Open the orders to read them.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the Orders Tab" })).toHaveAttribute("href", `/cases/${REF}/orders`);
  });

  it("switched off: with a version, the badge and the line; with none, the empty state", async () => {
    await show(summary("paused"));
    expect(screen.getByText("Switched Off")).toBeInTheDocument();
    expect(screen.getByText(/AI summaries are switched off\. This is the last summary written/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What the Case Is About" })).toBeInTheDocument();
  });

  it("switched off with none: AI Summaries Are Switched Off", async () => {
    await show(summary("paused", { summary: null, versions: 0 }));
    expect(screen.getByText("AI Summaries Are Switched Off")).toBeInTheDocument();
  });

  it("the tab says the assistant is off without assistant.use", async () => {
    browserApi({ "GET /me": me(["cases.view_scope"]) });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText("The Case Assistant is not switched on.")).toBeInTheDocument();
  });
});

describe("summary request errors (decision 6)", () => {
  it("429: the hourly limit in words with the wait; the version stays", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("out_of_date"),
      [`POST ${BASE}/request`]: json(429, { detail: { code: "too_many_requests", message: "x", retry_after: 600 } }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText("You have asked for the most summaries allowed in an hour. Try again in 10 minutes.")).toBeInTheDocument();
    expect(screen.getByText("Out of Date")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What the Case Is About" })).toBeInTheDocument();
  });

  it("409 summaries_off: the summary is read again and shows Switched Off with its version", async () => {
    let n = 0;
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: () => (++n === 1 ? summary("out_of_date") : summary("paused")),
      [`POST ${BASE}/request`]: json(409, { detail: { code: "summaries_off", message: "x" } }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText("Switched Off")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("heading", { name: "What the Case Is About" })).toBeInTheDocument();
  });

  it("none whose request fails: the error and the line", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("none"),
      [`POST ${BASE}/request`]: json(429, { detail: { code: "too_many_requests", message: "x", retry_after: 30 } }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText("No summary has been written for this case yet.")).toBeInTheDocument();
    expect(screen.getByText(/Try again in 30 seconds\./)).toBeInTheDocument();
  });
});

describe("markers become citation buttons, the source dialog, the removal block and left out (decisions 5 and 7)", () => {
  function setup(functions: Permission[] = FNS) {
    return browserApi({
      "GET /me": me(functions),
      [`GET ${BASE}`]: summary("current"),
      [`GET ${BASE}/versions/v-3/sources/S2/passage?ref=1`]: PASSAGE,
    });
  }

  it("each [S#] a button or a link by its kind; an unknown label as muted text; never left as brackets", async () => {
    setup();
    renderWithClient(<SummaryTab caseRef={REF} />);
    const d = formatDate("2026-03-12");
    expect(await screen.findByRole("button", { name: `Source S2: ${d}, Page 3` })).toHaveTextContent(/, Page 3$/);
    expect(screen.getByRole("button", { name: `Source S3: ${formatDate("2026-04-01")}, Page 4, Text Has Changed` })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Source S1: Case Details" })).toHaveAttribute("href", `/cases/${REF}/details`);
    expect(screen.getByText("[S9]")).toBeInTheDocument();
    expect(screen.queryByText(/\[S2\]/)).toBeNull();
  });

  it("the source dialog: the facts, the passage read once with ref=n, Open the Order at its page", async () => {
    const api = setup();
    const user = userEvent.setup();
    renderWithClient(<SummaryTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: /^Source S2:/ }));
    const dialog = await screen.findByRole("dialog", { name: `Source S2: Order Dated ${formatDate("2026-03-12")}` });
    expect(within(dialog).getByText("Interim Order")).toBeInTheDocument();
    expect(within(dialog).getByText("The Order")).toBeInTheDocument();
    expect(within(dialog).getAllByText("2 to 3")).toHaveLength(2);
    expect(await within(dialog).findByRole("heading", { name: "The Passage This Sentence Cites" })).toBeInTheDocument();
    expect(await within(dialog).findByText("Page 3 of 5, as ASLMS stored the order's text")).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open the Order" })).toHaveAttribute(
      "href",
      `/api/backend/cases/${REF}/orders/o-1/file?disposition=inline#page=3`,
    );
    expect(api.calls.filter((c) => c.path.includes("/sources/S2/passage"))).toHaveLength(1);
    expect(api.calls.find((c) => c.path.includes("/sources/S2/passage"))!.path).toContain("ref=1");
  });

  it("Text Has Changed in place of the page; no Open the Order without documents.view", async () => {
    const api = setup(["cases.view_scope", "assistant.use"]);
    const user = userEvent.setup();
    renderWithClient(<SummaryTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: /^Source S3:/ }));
    const dialog = await screen.findByRole("dialog", { name: /^Source S3:/ });
    expect(within(dialog).getByText("Text Has Changed")).toBeInTheDocument();
    expect(within(dialog).queryByRole("link", { name: "Open the Order" })).toBeNull();
    expect(api.calls.some((c) => c.path.includes("/sources/S3/passage"))).toBe(false);
  });

  it("a 404 says the passage cannot be shown", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("current"),
      [`GET ${BASE}/versions/v-3/sources/S2/passage?ref=1`]: json(404, { detail: { code: "not_found", message: "x" } }),
    });
    const user = userEvent.setup();
    renderWithClient(<SummaryTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: /^Source S2:/ }));
    expect(await screen.findByText("The passage cannot be shown for this source.")).toBeInTheDocument();
  });

  it("the removal block: the count from the exact line, the line, the fixed line", async () => {
    setup();
    renderWithClient(<SummaryTab caseRef={REF} />);
    const block = (await screen.findByText("ASLMS Removed 2 Sentences")).closest("[data-ui='removed-sentences']") as HTMLElement;
    expect(within(block).getByText(REMOVED)).toBeInTheDocument();
    expect(within(block).getByText("These checks cannot catch a wrong reading of correctly quoted text: check the sources.")).toBeInTheDocument();
  });

  it("the shortened note (row 330): the title, the line and the Orders link, before the removal block", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: summary("current", { summary: version({ shortened: 2 }) }) });
    renderWithClient(<SummaryTab caseRef={REF} />);
    const note = (await screen.findByText("ASLMS Left Out 2 Sentences on Earlier Orders")).closest("[data-ui='summary-shortened']") as HTMLElement;
    expect(note).toHaveAttribute("role", "note");
    expect(within(note).getByText("The summary is kept to its length. Every order is on the Orders tab.")).toBeInTheDocument();
    expect(within(note).getByRole("link", { name: "Open the Orders Tab" })).toHaveAttribute("href", `/cases/${REF}/orders`);
    const removed = document.querySelector("[data-ui='removed-sentences']")!;
    expect(note.compareDocumentPosition(removed) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("the shortened note in the singular", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: summary("current", { summary: version({ shortened: 1 }) }) });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText("ASLMS Left Out 1 Sentence on Earlier Orders")).toBeInTheDocument();
  });

  it("no shortened note at 0 or on a withheld version", async () => {
    setup();
    const first = renderWithClient(<SummaryTab caseRef={REF} />);
    await screen.findByText("ASLMS Removed 2 Sentences");
    expect(document.querySelector("[data-ui='summary-shortened']")).toBeNull();
    first.unmount();
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("withheld", {
        summary: version({ outcome: "withheld", parts: [], shortened: 3, withheld_text: "No summary supported by the orders could be written. Open the orders to read them." }),
      }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    await screen.findByText("No summary supported by the orders could be written. Open the orders to read them.");
    expect(document.querySelector("[data-ui='summary-shortened']")).toBeNull();
  });

  it("orders left out: the disclosure only when fewer were read, the reasons in words", async () => {
    setup();
    renderWithClient(<SummaryTab caseRef={REF} />);
    const details = (await screen.findByText("Orders Not Read for This Summary (2)")).closest("details")!;
    expect(within(details).getByText(/A procedural order, left out to fit the rest/)).toBeInTheDocument();
    expect(within(details).getByText(/Date Not Known: Too Old to Read/)).toBeInTheDocument();
  });

  it("an order still being read: `not_read_yet` in words, an unknown reason still in Title Case (row 326)", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("current", {
        summary: version({
          orders_given: 3,
          orders_total: 5,
          left_out: [
            { order_id: "o-4", order_date: "2025-01-02", reason: "not_read_yet" },
            { order_id: "o-5", order_date: null, reason: "too_old_to_read" },
          ],
        }),
      }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    const details = (await screen.findByText("Orders Not Read for This Summary (2)")).closest("details")!;
    expect(within(details).getByText(/Its text has not been read yet/)).toBeInTheDocument();
    expect(within(details).getByText(/Date Not Known: Too Old to Read/)).toBeInTheDocument();
  });

  it("no disclosure when every order was read", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: summary("current", { summary: version({ orders_given: 5, left_out: [] }) }) });
    renderWithClient(<SummaryTab caseRef={REF} />);
    await screen.findByText("From 5 of 5 Orders");
    expect(screen.queryByText(/Orders Not Read for This Summary/)).toBeNull();
  });
});

describe("versions (decision 8)", () => {
  const BRIEFS: AiSummaryVersionBrief[] = [
    { id: "v-3", version: 3, written_at: "2026-12-10T09:30:00Z", outcome: "written", trigger: "new_order", model: "qwen3.5:4b", prompt_version: 1, orders_given: 3, orders_total: 5, checks: { removed: { date: 2 } }, current: true },
    { id: "v-2", version: 2, written_at: "2026-12-01T09:30:00Z", outcome: "withheld", trigger: "requested", model: "qwen3.5:4b", prompt_version: 1, orders_given: 2, orders_total: 4, checks: {}, current: false },
    { id: "v-1", version: 1, written_at: "2026-11-20T09:30:00Z", outcome: "written", trigger: "claimed", model: "qwen3.5:4b", prompt_version: 1, orders_given: 1, orders_total: 1, checks: {}, current: false },
  ];

  it("the table in words with claimed read as First Written; Read sets ?version=", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: summary("current"), [`GET ${BASE}/versions`]: { items: BRIEFS } });
    const user = userEvent.setup();
    renderWithClient(<SummaryTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: "Versions (3)" }));
    const dialog = await screen.findByRole("dialog", { name: "Versions of This AI Summary" });
    const table = await within(dialog).findByRole("table", { name: "Versions" });
    expect(within(table).getByText("Current")).toBeInTheDocument();
    expect(within(table).getByText("First Written")).toBeInTheDocument();
    expect(within(table).getByText("Asked For")).toBeInTheDocument();
    expect(within(table).getByText("New Order")).toBeInTheDocument();
    expect(within(table).getByText("Withheld")).toBeInTheDocument();
    expect(within(table).getByText("2 of 4")).toBeInTheDocument();
    await user.click(within(table).getByRole("button", { name: "Read Version 1" }));
    expect(nav.push).toHaveBeenCalledWith(`/cases/${REF}/summary?version=v-1`);
  });

  it("no Versions button with one version", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: summary("current", { versions: 1 }) });
    renderWithClient(<SummaryTab caseRef={REF} />);
    await screen.findByText(LABEL);
    expect(screen.queryByRole("button", { name: /^Versions/ })).toBeNull();
  });

  it("an older version: the notice and Back to the Current Summary; nothing is requested", async () => {
    resetNav(`/cases/${REF}/summary`, "version=v-1");
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("out_of_date"),
      [`GET ${BASE}/versions/v-1`]: version({ id: "v-1", version: 1, written_at: "2026-11-20T09:30:00Z" }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(
      await screen.findByText(`You are reading version 1 of 3, written ${formatDate("2026-11-20")}. It is not the current summary.`.replace(/\s/g, " ")),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to the Current Summary" })).toHaveAttribute("href", `/cases/${REF}/summary`);
    expect(posts(api.calls)).toHaveLength(0);
  });

  it("an unknown version says so", async () => {
    resetNav(`/cases/${REF}/summary`, "version=v-x");
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: summary("current"),
      [`GET ${BASE}/versions/v-x`]: json(404, { detail: { code: "not_found", message: "x" } }),
    });
    renderWithClient(<SummaryTab caseRef={REF} />);
    expect(await screen.findByText("This version is not part of this case's summary.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to the Current Summary" })).toBeInTheDocument();
  });
});

describe("order block (decisions 9 and 10)", () => {
  const OBASE = `/cases/${REF}/orders/o-2/summary`;
  const ORDER_LABEL = "AI Summary: Check Against the Order";
  function orderSummary(state: AiSummary["state"], extra: Partial<AiSummary> = {}): AiSummary {
    const v = version({
      parts: [{ key: "decided", heading: "What the Court Decided", items: [{ text: "The petition was allowed [S2].", labels: ["S2"], refs: [] }] }],
      removed_note: null,
      left_out: [],
    });
    return { ...summary(state, extra), label: ORDER_LABEL, summary: ["none", "writing"].includes(state) ? null : v, ...extra };
  }
  const opost = (calls: { method: string; path: string }[]) => calls.filter((c) => c.method === "POST" && c.path === `${OBASE}/request`);

  it("only for a judgment or a final order, and only by the assistant rule", async () => {
    const api = browserApi({ "GET /me": me(), [`GET ${OBASE}`]: orderSummary("current") });
    const { unmount } = renderWithClient(<OrderSummary caseRef={REF} orderId="o-2" form="interim" />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(api.calls.some((c) => c.path === OBASE)).toBe(false);
    unmount();
    renderWithClient(<OrderSummary caseRef={REF} orderId="o-2" form="judgment" />);
    expect(await screen.findByText(ORDER_LABEL)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What the Court Decided", level: 4 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: `Source S2: Page 2` })).toBeInTheDocument();
  });

  it("asks only for none and out of date; never for writing or refreshing", async () => {
    for (const [state, asks] of [
      ["none", 1],
      ["out_of_date", 1],
      ["writing", 0],
      ["refreshing", 0],
    ] as const) {
      const api = browserApi({ "GET /me": me(), [`GET ${OBASE}`]: orderSummary(state), [`POST ${OBASE}/request`]: orderSummary("writing") });
      const { unmount } = renderWithClient(<OrderSummary caseRef={REF} orderId="o-2" form="final" />);
      await screen.findByText(ORDER_LABEL);
      await act(async () => {
        await new Promise((r) => setTimeout(r, 20));
      });
      expect(opost(api.calls)).toHaveLength(asks);
      unmount();
    }
  });

  it("nothing on not_summarised, nor when switched off with no version", async () => {
    for (const answer of [json(404, { detail: { code: "not_summarised", message: "x" } }), orderSummary("paused", { summary: null })]) {
      const api = browserApi({ "GET /me": me(), [`GET ${OBASE}`]: answer });
      const { container, unmount } = renderWithClient(<OrderSummary caseRef={REF} orderId="o-2" form="judgment" />);
      await waitFor(() => expect(api.calls.some((c) => c.path === OBASE)).toBe(true));
      await act(async () => {
        await new Promise((r) => setTimeout(r, 20));
      });
      expect(container.querySelector("[data-ui='order-summary']")).toBeNull();
      expect(screen.queryByText(ORDER_LABEL)).toBeNull();
      unmount();
    }
  });

  it("order versions are read inside the modal", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${OBASE}`]: orderSummary("current", { versions: 2 }),
      [`GET ${OBASE}/versions`]: {
        items: [
          { id: "v-3", version: 2, written_at: "2026-12-10T09:30:00Z", outcome: "written", trigger: "source_changed", model: "m", prompt_version: 1, orders_given: 1, orders_total: 1, checks: {}, current: true },
          { id: "v-1", version: 1, written_at: "2026-11-10T09:30:00Z", outcome: "written", trigger: "claimed", model: "m", prompt_version: 1, orders_given: 1, orders_total: 1, checks: {}, current: false },
        ],
      },
      [`GET ${OBASE}/versions/v-1`]: version({ id: "v-1", version: 1, parts: [{ key: "decided", heading: "What the Court Decided", items: [{ text: "An older reading.", labels: [], refs: [] }] }] }),
    });
    const user = userEvent.setup();
    renderWithClient(<OrderSummary caseRef={REF} orderId="o-2" form="judgment" />);
    await user.click(await screen.findByRole("button", { name: "Versions (2)" }));
    const dialog = await screen.findByRole("dialog", { name: "Versions of This AI Summary" });
    expect(within(dialog).getByText("Order Text Changed")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Read Version 1" }));
    expect(await within(dialog).findByText("An older reading.")).toBeInTheDocument();
    expect(nav.push).not.toHaveBeenCalled();
  });

  it("sits after the facts and before the order's text", async () => {
    const body = "1. Heard.\n\n2. The writ petition is allowed.";
    const data = {
      order_id: "o-2",
      layout: "template",
      form: "judgment",
      heading: "JUDGMENT",
      oral: false,
      cav: false,
      printed_date: "2026-01-28",
      author: null,
      neutral_citation: null,
      registrar: false,
      procedural: false,
      flags: [],
      outcome: { value: "allowed", text: "The writ petition is allowed.", page: 3, txt: [12, body.length] },
      body_text: body,
      paragraphs: [{ label: "1.", page: 2, part: "opening", txt: [0, 9] }],
      parts: [],
      directions: [],
      acts: [],
      judgments: [],
      next_date: { txt: null, phrase: null },
      common_order: null,
      made_from: { document_id: "doc-1", pdf_sha256: "a".repeat(64), parser_version: 2, parsed_at: "2026-11-15T10:00:00Z" },
    } as unknown as OrderSections;
    browserApi({ "GET /me": me(), [`GET ${OBASE}`]: orderSummary("current") });
    renderWithClient(<OrderSaysView caseRef={REF} order={{ id: "o-2" } as Order} data={data} />);
    const block = (await screen.findByText(ORDER_LABEL)).closest("[data-ui='order-summary']")!;
    const region = screen.getByRole("region", { name: "What the Order Says" });
    const facts = region.querySelector("dl")!;
    expect(facts.compareDocumentPosition(block) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const text = screen.getByText("1. Heard.");
    expect(block.compareDocumentPosition(text) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
