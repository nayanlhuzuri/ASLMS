import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DataHealth, PrecedentNotesHealth, ResearchIndexStatus, SummariesHealth } from "@/lib/api/types";
import { json } from "@/test/render";
import { nav, resetNav } from "@/test/nav";
import { browserApi, makeMe, renderWithClient } from "@/test/render";

import { AiSearch, summaryReason } from "./AiSearch";
import { Overview } from "./Overview";

/** Data Collection → AI and Search (design system-health-tabs, decisions 23 to 30). */

const AS_OF = "2026-12-23T10:05:00Z";
const BASE = "/admin/data-health/ai";

function research(extra: Partial<ResearchIndexStatus> = {}): ResearchIndexStatus {
  return {
    enabled: true,
    live_model_key: "embeddinggemma:300m@85462619ee72",
    readiness: "ready",
    chunks: { order_body: 300, case_sheet: 100, total: 400 },
    vectors_live: 396,
    waiting: 3,
    coverage: 0.99,
    other_keys: {},
    failures_open: 1,
    last_run: null,
    last_reconcile: null,
    table_sizes: { research_chunks: 1024, research_embeddings: 2048 },
    timed_out: [],
    ...extra,
  } as ResearchIndexStatus;
}

function summaries(extra: Partial<SummariesHealth> = {}): SummariesHealth {
  return {
    enabled: true,
    last_heartbeat: "2026-12-23T10:04:00Z",
    claimed_current: 60,
    claimed_out_of_date: 5,
    claimed_none: 35,
    requests_waiting: 0,
    written_24h: 12,
    withheld_24h: 2,
    median_seconds: 40,
    failures_open: 4,
    last_run: null,
    table_size: 1024,
    timed_out: [],
    ...extra,
  } as SummariesHealth;
}

function precedent(extra: Partial<PrecedentNotesHealth> = {}): PrecedentNotesHealth {
  return {
    enabled: true,
    queued: 2,
    writing: 1,
    versions_7d: { queued: 2, searching: 0, writing: 1, written: 7, no_match: 3, failed: 1 },
    cut_short_7d: {},
    median_seconds: 100,
    median_entries: 5,
    entries_7d: { written: 10, withheld: 1, not_relevant: 2, failed: 0, stale: 0 },
    timed_out: [],
    ...extra,
  } as PrecedentNotesHealth;
}

function snapshot(extra: Partial<DataHealth> = {}): DataHealth {
  return { as_of: AS_OF, research_index: research(), summaries: summaries(), precedent_notes: precedent(), ...extra } as unknown as DataHealth;
}

const CASE = { id: "c-1", ref_no: "ASLMS/GHC/CASE/2025/000123", case_no_text: "WP(C)/123/2025", cnr: "GAHC010001232025" };

const SUMMARY_ROWS = {
  items: [
    {
      id: "s-1",
      created_at: "2026-12-23T09:00:00+05:30",
      subject: "case",
      case: CASE,
      order_id: null,
      order_date: null,
      outcome: "written",
      withheld_reason: null,
      shortened: 2,
      trigger: "background",
      seconds: 41.2,
      prompt_version: 4,
    },
    {
      id: "s-2",
      created_at: "2026-12-23T08:00:00+05:30",
      subject: "order",
      case: CASE,
      order_id: "o-1",
      order_date: "2025-03-12",
      outcome: "withheld",
      withheld_reason: "majority",
      shortened: 0,
      trigger: "request",
      seconds: 30,
      prompt_version: 4,
    },
  ],
  next_offset: 20,
};

const FAILURES = {
  total: 2,
  items: [
    {
      id: "f-1",
      subject: "case",
      case: CASE,
      order_id: null,
      order_date: null,
      family: "timeout",
      attempts: 3,
      first_seen: "2026-12-22T09:00:00+05:30",
      last_seen: "2026-12-23T09:00:00+05:30",
    },
  ],
  next_offset: null,
};

const VERSIONS = {
  items: [
    {
      id: "v-1",
      version: 1,
      queued_at: "2026-12-23T09:00:00+05:30",
      started_at: "2026-12-23T09:00:05+05:30",
      finished_at: "2026-12-23T09:02:05+05:30",
      state: "written",
      orders_planned: 12,
      orders_done: 10,
      entries: { written: 8, withheld: 1 },
      cut_short: true,
      stop_reason: "wall_limit",
      error_family: null,
      duration_ms: 120000,
      retrieval_kind: "hybrid",
    },
  ],
  next_offset: null,
};

const CHUNKS = {
  items: [
    {
      chunk_id: "k-1",
      kind: "order_body",
      created_at: "2026-12-23T09:00:00+05:30",
      case: CASE,
      order_id: "o-1",
      order_date: "2025-03-12",
      state: "refused",
      family: "too_long",
      attempts: 2,
    },
    {
      chunk_id: "k-2",
      kind: "case_sheet",
      created_at: "2026-12-23T08:00:00+05:30",
      case: CASE,
      order_id: null,
      order_date: null,
      state: "waiting",
      family: null,
      attempts: 0,
    },
  ],
  next_offset: null,
};

function routes(data: DataHealth = snapshot(), extra: Record<string, unknown> = {}) {
  return browserApi({
    "GET /me": makeMe(["reports.state"], "state_oversight"),
    "GET /admin/data-health": data,
    [`GET ${BASE}/summaries`]: SUMMARY_ROWS,
    [`GET ${BASE}/summary-failures`]: FAILURES,
    [`GET ${BASE}/precedent-versions`]: VERSIONS,
    [`GET ${BASE}/research-unindexed`]: CHUNKS,
    ...extra,
  });
}

beforeEach(() => {
  resetNav("/data/ai-search");
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("the cards (decision 25)", () => {
  it("three cards with their status line, three tiles and the bar inside the card", async () => {
    routes();
    renderWithClient(<AiSearch />);
    const research = (await screen.findByRole("heading", { name: "Research Index" })).closest("section")!;
    expect(within(research).getByText("Ready")).toBeInTheDocument();
    expect(within(research).getByText("embeddinggemma:300m@85462619ee72")).toBeInTheDocument();
    const tiles = within(research).getByRole("group", { name: "Research Index Figures" });
    expect(within(tiles).getByText("Indexed").parentElement).toHaveTextContent("396");
    expect(within(tiles).getByText("Waiting").parentElement).toHaveTextContent("3");
    expect(within(tiles).getByText("Refused").parentElement).toHaveTextContent("1");
    // success from 99%
    expect(within(research).getByRole("progressbar", { name: "Coverage" }).querySelector("[data-tone='done']")).not.toBeNull();

    const ai = screen.getByRole("heading", { name: "AI Summaries" }).closest("section")!;
    expect(within(ai).getByText("Last Seen 1 Minute Ago")).toBeInTheDocument();
    const aiTiles = within(ai).getByRole("group", { name: "AI Summaries Figures" });
    expect(within(aiTiles).getByText("Written (24 Hours)").parentElement).toHaveTextContent("12");
    expect(within(aiTiles).getByText("Withheld (24 Hours)").parentElement).toHaveTextContent("2");
    expect(within(aiTiles).getByText("Not Written").parentElement).toHaveTextContent("4");
    expect(within(ai).getByRole("progressbar", { name: "Claimed Cases with a Current Summary" })).toBeInTheDocument();

    const notes = screen.getByRole("heading", { name: "Precedent Notes" }).closest("section")!;
    expect(within(notes).getByText("2 Queued, 1 Writing")).toBeInTheDocument();
    const noteTiles = within(notes).getByRole("group", { name: "Precedent Notes Figures" });
    expect(within(noteTiles).getByText("Written (7 Days)").parentElement).toHaveTextContent("7");
    expect(within(noteTiles).getByText("No Match (7 Days)").parentElement).toHaveTextContent("3");
    expect(within(noteTiles).getByText("Failed (7 Days)").parentElement).toHaveTextContent("1");
    expect(within(notes).queryByRole("progressbar")).toBeNull();
  });

  it("Show Details holds what the Overview sections showed", async () => {
    routes();
    renderWithClient(<AiSearch />);
    const research = (await screen.findByRole("heading", { name: "Research Index" })).closest("section")!;
    expect(within(research).queryByText("Space")).toBeNull();
    await userEvent.click(within(research).getByRole("button", { name: "Show Details" }));
    expect(within(research).getByText("Space")).toBeInTheDocument();
    expect(within(research).getByText("1 chunk could not be embedded")).toBeInTheDocument();
    // the status line and the bar are on the card once, not again in the details
    expect(within(research).getAllByRole("progressbar")).toHaveLength(1);
  });

  it("a switched-off card is its title, the Off badge and one line, with none of its lists", async () => {
    const api = routes(
      snapshot({
        research_index: research({ enabled: false, readiness: "off" }),
        summaries: summaries({ enabled: false }),
        precedent_notes: precedent({ enabled: false }),
      }),
    );
    renderWithClient(<AiSearch />);
    const research_ = (await screen.findByRole("heading", { name: "Research Index" })).closest("section")!;
    expect(within(research_).getByText("Off")).toBeInTheDocument();
    expect(within(research_).getByText("Meaning Search Is Switched Off on This Server")).toBeInTheDocument();
    expect(within(research_).queryByRole("group")).toBeNull();
    expect(within(research_).queryByRole("button", { name: "Show Details" })).toBeNull();
    expect(screen.getByText("AI Summaries Are Switched Off on This Server")).toBeInTheDocument();
    expect(screen.getByText("Precedent Notes Are Switched Off on This Server")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Latest AI Summaries" })).toBeNull();
    await waitFor(() => expect(api.calls.some((c) => c.path === "/admin/data-health")).toBe(true));
    expect(api.calls.some((c) => c.path.startsWith(BASE))).toBe(false);
  });

  it("a part that took too long reads Not Known Right Now, never 0", async () => {
    routes(
      snapshot({
        research_index: research({ timed_out: ["counts"], vectors_live: null, waiting: null, chunks: null }),
        summaries: summaries({ timed_out: ["recent", "queue"], written_24h: null, withheld_24h: null }),
      }),
    );
    renderWithClient(<AiSearch />);
    const research_ = (await screen.findByRole("heading", { name: "Research Index" })).closest("section")!;
    expect(within(research_).getAllByText("Not Known Right Now").length).toBeGreaterThanOrEqual(2);
    expect(within(research_).queryByRole("progressbar")).toBeNull();
    const ai = screen.getByRole("heading", { name: "AI Summaries" }).closest("section")!;
    expect(within(ai).getAllByText("Not Known Right Now").length).toBeGreaterThanOrEqual(3);
    expect(within(within(ai).getByRole("group")).queryByText("0")).toBeNull();
  });

  it("hidden without a health-reader function, asking for nothing", async () => {
    const api = browserApi({ "GET /me": makeMe(["admin.data_load"], "central_operator") });
    renderWithClient(<AiSearch />);
    await waitFor(() => expect(api.calls.some((c) => c.path === "/me")).toBe(true));
    expect(screen.queryByRole("heading", { name: "Research Index" })).toBeNull();
    expect(api.calls.some((c) => c.path.startsWith("/admin/data-health"))).toBe(false);
  });
});

describe("the lists (decisions 26 to 29)", () => {
  it("Latest AI Summaries: case links to the AI Summary tab or to Orders, the What words, the reasons and More", async () => {
    const api = routes();
    renderWithClient(<AiSearch />);
    const list = await screen.findByRole("region", { name: "Latest AI Summaries" });
    const table = await within(list).findByRole("table", { name: "Latest AI Summaries" });
    const links = within(table).getAllByRole("link", { name: "WP(C)/123/2025" });
    expect(links[0]).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2025-000123/summary");
    expect(links[1]).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2025-000123/orders");
    expect(within(table).getByText("Case Summary")).toBeInTheDocument();
    expect(within(table).getByText(/^Order Summary of /)).toBeInTheDocument();
    expect(within(table).getByText("2 Earlier Orders Left Out")).toBeInTheDocument();
    expect(within(table).getByText("Most Sentences Were Not Found in the Sources")).toBeInTheDocument();
    expect(within(table).getByText("Withheld")).toBeInTheDocument();
    await userEvent.click(within(list).getByRole("button", { name: "More" }));
    await waitFor(() => expect(api.calls.some((c) => c.path === `${BASE}/summaries?limit=20&offset=20`)).toBe(true));
  });

  it("Summaries Not Written: the family in words, attempts, and the visible-only line when the counts differ", async () => {
    routes();
    renderWithClient(<AiSearch />);
    const list = await screen.findByRole("region", { name: "Summaries Not Written" });
    expect(await within(list).findByText("The Model Took Too Long")).toBeInTheDocument();
    expect(within(list).getByText("2 rows")).toBeInTheDocument();
    expect(within(list).getByText("Only cases you can open are listed.")).toBeInTheDocument();
  });

  it("Latest Precedent Notes: the record only, no issue and no link", async () => {
    routes();
    renderWithClient(<AiSearch />);
    const list = await screen.findByRole("region", { name: "Latest Precedent Notes" });
    const table = await within(list).findByRole("table");
    expect(within(table).getByText("10 of 12")).toBeInTheDocument();
    expect(within(table).getByText("8 Written, 1 Withheld")).toBeInTheDocument();
    expect(within(table).getByText("120 s")).toBeInTheDocument();
    expect(within(list).queryByRole("link")).toBeNull();
  });

  it("Chunks Not Yet Indexed: From, the refused reason, and the state filter", async () => {
    const api = routes();
    renderWithClient(<AiSearch />);
    const list = await screen.findByRole("region", { name: "Research Index: Chunks Not Yet Indexed" });
    const table = await within(list).findByRole("table");
    expect(within(table).getByText("Refused: Too Long for the Model")).toBeInTheDocument();
    expect(within(table).getByText("Case Sheet")).toBeInTheDocument();
    expect(within(table).getByText(/^Order of /)).toBeInTheDocument();
    expect(within(list).getByText("Waiting: 3 · Refused: 1")).toBeInTheDocument();
    expect(api.calls.some((c) => c.path === `${BASE}/research-unindexed?state=all&limit=20&offset=0`)).toBe(true);
    await userEvent.click(within(list).getByRole("radio", { name: "Refused" }));
    await waitFor(() => expect(api.calls.some((c) => c.path === `${BASE}/research-unindexed?state=refused&limit=20&offset=0`)).toBe(true));
  });

  it("a list that timed out says Not Known Right Now with Try Again; the rest stays", async () => {
    routes(snapshot(), {
      [`GET ${BASE}/summaries`]: json(503, { detail: { code: "search_timeout", message: "slow" } }),
    });
    renderWithClient(<AiSearch />);
    const list = await screen.findByRole("region", { name: "Latest AI Summaries" });
    expect(await within(list).findByText("Not Known Right Now")).toBeInTheDocument();
    expect(within(list).getByRole("button", { name: "Try Again" })).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Summaries Not Written" })).toBeInTheDocument();
  });

  it("Refresh reads the snapshot and the lists again", async () => {
    const api = routes();
    renderWithClient(<AiSearch />);
    await screen.findByRole("table", { name: "Latest AI Summaries" });
    const count = (p: string) => api.calls.filter((c) => c.path.startsWith(p)).length;
    const before = [count("/admin/data-health?"), count("/admin/data-health"), count(`${BASE}/summaries`)];
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(count(`${BASE}/summaries`)).toBeGreaterThan(before[2]!));
    expect(count("/admin/data-health")).toBeGreaterThan(before[1]!);
    expect(api.calls.filter((c) => c.method !== "GET")).toHaveLength(0);
  });

  it("summaryReason: other withheld codes read Withheld by the Checks", () => {
    expect(summaryReason({ outcome: "withheld", withheld_reason: "something_new", shortened: 0 })).toBe("Withheld by the Checks");
    expect(summaryReason({ outcome: "written", withheld_reason: null, shortened: 1 })).toBe("1 Earlier Order Left Out");
    expect(summaryReason({ outcome: "written", withheld_reason: null, shortened: 0 })).toBe("—");
  });
});

describe("Overview without the three sections, and the old anchors (decisions 23 and 24)", () => {
  it("Overview no longer shows them, and replaces an old anchor with this tab's", async () => {
    browserApi({ "GET /me": makeMe(["reports.state"], "state_oversight"), "GET /admin/data-health": snapshot() });
    window.history.replaceState(null, "", "/data/overview#ai-summaries");
    resetNav("/data/overview");
    renderWithClient(<Overview />);
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/data/ai-search#ai-summaries"));
    expect(screen.queryByRole("heading", { name: "Research Index" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "AI Summaries" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Precedent Notes" })).toBeNull();
  });

  it("the cards keep their ids for the anchors", async () => {
    routes();
    renderWithClient(<AiSearch />);
    await screen.findByRole("heading", { name: "Research Index" });
    for (const id of ["research-index", "ai-summaries", "precedent-notes"]) expect(document.getElementById(id)).not.toBeNull();
  });
});
