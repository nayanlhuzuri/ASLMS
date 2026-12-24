/**
 * Design similar-and-summaries-portal, "Tests" (frontend): the Similar Cases tab (its columns with no office or hearing
 * of another case, its states in words, Show the Passage, Ask About Similar Cases), Find Cases Like This on All Court
 * Orders (shown by the similar state, its dialog, Ask About These Cases), the chosen cases on All Court Orders (the
 * chip with its numbers, Clear All, the examples, the `bad_filter` sentence, a new conversation), the court-record
 * anchors, and the AI Summaries section and case-vectors line of Data Collection.
 */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { AssistantPage } from "@/components/assistant/Assistant";
import { courtOrderAnchor } from "@/components/assistant/CourtOrderView";
import { caseVectorsText } from "@/components/data/ResearchIndexSection";
import { AiSearch } from "@/components/data/AiSearch";
import { SummariesBody } from "@/components/data/SummariesSection";
import type { AssistantStatus, Me, Permission, SimilarCase, SimilarSearch, SummariesHealth } from "@/lib/api/types";
import { CHOSEN_KEY, chosenCasesHref, readChosen } from "@/lib/chosenCases";
import { labelFor } from "@/lib/displayLabels";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { NO_FILTERS } from "@/lib/research";
import { nav, resetNav } from "@/test/nav";
import { browserApi, json, makeMe, renderWithClient } from "@/test/render";

import { FindCasesDialog, NO_SEARCH, searchBody } from "./FindCasesDialog";
import { SimilarTab } from "./SimilarTab";
import { courtRecordHref, similarName } from "./SimilarTable";

const REF = "ASLMS-GHC-CASE-2026-000001";
const BASE = `/cases/${REF}/similar`;
const FNS: Permission[] = ["cases.view_scope", "documents.view", "assistant.use"];
const ID1 = "0192a3b4-0000-7000-8000-000000000001";
const ID2 = "0192a3b4-0000-7000-8000-000000000002";

function me(functions: Permission[] = FNS, mode: Me["assistant_mode"] = "ollama"): Me {
  return makeMe(functions, "dept_officer", { assistant_mode: mode });
}

function item(n: number, extra: Partial<SimilarCase> = {}): SimilarCase {
  return {
    case_id: n === 1 ? ID1 : ID2,
    case_no: `WP(C)/${n}/2024`,
    case_type: "WP(C)",
    category: "Service",
    year: 2024,
    ref_no: n === 1 ? "ASLMS/GHC/CASE/2024/000101" : null,
    can_open: n === 1,
    status: n === 1 ? "disposed" : "pending",
    disposal_date: n === 1 ? "2025-06-02" : null,
    disposal_nature: n === 1 ? "Allowed" : null,
    outcome: n === 1 ? "allowed" : null,
    outcome_against_state: n === 1,
    similarity: n === 1 ? 0.8312 : 0.7,
    matched_on: "passage",
    passage: {
      order_id: `o-${n}`,
      order_date: "2025-06-02",
      form: "final",
      part: "conclusion",
      page: 4,
      excerpt: "The petitioners engaged on contract are entitled to be considered for regularisation.",
      citation: {},
    },
    ...extra,
  };
}

const PASSAGE = {
  order_id: "o-1",
  document_id: "d-1",
  page: 4,
  page_count: 6,
  page_text: "7. The petitioners engaged on contract are entitled to be considered for regularisation.",
  highlights: [{ start: 3, end: 88, kind: "passage", exact: true }],
  text_changed: false,
};

beforeEach(() => {
  resetNav(`/cases/${REF}/similar`);
  window.sessionStorage.clear();
});

// ------------------------------------------------------------------------------------------------ the tab

describe("similar cases tab (decisions 11 to 13)", () => {
  it("the table in the server's order: case, status, outcome, closeness, passage; no office, owner or hearing", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: { state: "ready", items: [item(1), item(2)] } });
    renderWithClient(<SimilarTab caseRef={REF} />);
    const table = await screen.findByRole("table", { name: "Similar Cases" });
    const heads = within(table)
      .getAllByRole("columnheader")
      .map((h) => h.textContent?.trim());
    expect(heads).toEqual(["Case", "Status", "Outcome", "Closeness", "Matching Passage"]);
    expect(table.textContent).not.toMatch(/Office|Owner|Next Hearing|Custody|Stage|Recommend/);
    const rows = within(table).getAllByRole("row").slice(1);
    expect(within(rows[0]!).getByRole("link", { name: "WP(C)/1/2024" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2024-000101");
    expect(within(rows[0]!).getByText(`Disposed ${formatDate("2025-06-02")}`.replace(/\s/g, " "), { normalizer: (t) => t.replace(/\s+/g, " ") })).toBeInTheDocument();
    expect(within(rows[0]!).getByText("Against the State (Read by Rule)")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("0.83")).toBeInTheDocument();
    expect(within(rows[1]!).queryByRole("link", { name: "WP(C)/2/2024" })).toBeNull();
    expect(within(rows[1]!).getByText("Court Record Only")).toBeInTheDocument();
    expect(screen.getByText("2 cases")).toBeInTheDocument();
    expect(screen.getByText(/1\.00 would be the same text/)).toBeInTheDocument();
  });

  it("states in words: off, building, nothing to compare, none found", async () => {
    for (const [state, words] of [
      ["off", "Similar Cases Are Not Available"],
      ["building", "Similar Cases are still being prepared. Try again later."],
      ["no_vector", "Nothing to Compare Yet"],
      ["ready", "No Similar Cases Found"],
    ] as const) {
      browserApi({ "GET /me": me(), [`GET ${BASE}`]: { state, items: [] } });
      const { unmount } = renderWithClient(<SimilarTab caseRef={REF} />);
      expect(await screen.findByText(words)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Ask About Similar Cases" })).toBeNull();
      unmount();
    }
  });

  it("not read without the assistant", async () => {
    const api = browserApi({ "GET /me": me(["cases.view_scope"]) });
    renderWithClient(<SimilarTab caseRef={REF} />);
    expect(await screen.findByText("The Case Assistant is not switched on.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.path === BASE)).toBe(false);
  });

  it("Show the Passage: the passage read once; an openable case gives Open the Case and Open the Order", async () => {
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: { state: "ready", items: [item(1), item(2)] },
      [`GET ${BASE}/${ID1}/passage`]: PASSAGE,
      [`GET ${BASE}/${ID2}/passage`]: { ...PASSAGE, order_id: "o-2" },
    });
    const user = userEvent.setup();
    renderWithClient(<SimilarTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: "Show the Passage: WP(C)/1/2024" }));
    const dialog = await screen.findByRole("dialog", { name: "Matching Passage: WP(C)/1/2024" });
    expect(await within(dialog).findByText("Page 4 of 6, as ASLMS stored the order's text")).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open the Case" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2024-000101");
    expect(within(dialog).getByRole("link", { name: "Open the Order" })).toHaveAttribute(
      "href",
      "/api/backend/cases/ASLMS-GHC-CASE-2024-000101/orders/o-1/file?disposition=inline#page=4",
    );
    expect(api.calls.filter((c) => c.path === `${BASE}/${ID1}/passage`)).toHaveLength(1);
  });

  it("a case the reader may not open gives View the Court Record anchored on this case", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: { state: "ready", items: [item(1), item(2)] },
      [`GET ${BASE}/${ID2}/passage`]: { ...PASSAGE, order_id: "o-2" },
    });
    const user = userEvent.setup();
    renderWithClient(<SimilarTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: "Show the Passage: WP(C)/2/2024" }));
    const dialog = await screen.findByRole("dialog", { name: "Matching Passage: WP(C)/2/2024" });
    expect(within(dialog).queryByRole("link", { name: "Open the Case" })).toBeNull();
    expect(within(dialog).getByRole("link", { name: "View the Court Record" })).toHaveAttribute(
      "href",
      `/assistant/orders/o-2?similar_of=${REF}`,
    );
  });

  it("Ask About Similar Cases: the numbers kept in the tab, All Court Orders opened with the ids", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: { state: "ready", items: [item(1), item(2)] } });
    const user = userEvent.setup();
    renderWithClient(<SimilarTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: "Ask About Similar Cases" }));
    expect(nav.push).toHaveBeenCalledWith(chosenCasesHref([ID1, ID2]));
    expect(chosenCasesHref([ID1, ID2])).toContain(`cases=${encodeURIComponent(`${ID1},${ID2}`)}`);
    expect(readChosen()).toEqual({ [ID1]: { case_no: "WP(C)/1/2024", year: 2024 }, [ID2]: { case_no: "WP(C)/2/2024", year: 2024 } });
    expect(Object.keys(JSON.parse(window.sessionStorage.getItem(CHOSEN_KEY)!)[ID1])).toEqual(["case_no", "year"]);
  });

  it("an error with Try Again", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: json(500, { detail: { code: "internal", message: "x" } }) });
    renderWithClient(<SimilarTab caseRef={REF} />);
    expect(await screen.findByRole("button", { name: "Try Again" })).toBeInTheDocument();
  });

  it("Ask About Similar Cases keeps at most 10 cases in the list's order", async () => {
    const many = Array.from({ length: 12 }, (_, i) => item(2, { case_id: `0192a3b4-0000-7000-8000-0000000001${String(i).padStart(2, "0")}`, case_no: `WP(C)/${i}/2024` }));
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: { state: "ready", items: many } });
    const user = userEvent.setup();
    renderWithClient(<SimilarTab caseRef={REF} />);
    await user.click(await screen.findByRole("button", { name: "Ask About Similar Cases" }));
    const href = String(nav.push.mock.calls[0]![0]);
    const ids = new URLSearchParams(href.split("?")[1]).get("cases")!.split(",");
    expect(ids).toEqual(many.slice(0, 10).map((c) => c.case_id));
  });

  it("names: the number, else the type and year", () => {
    expect(similarName({ case_no: null, case_type: "WA", year: 2023 })).toBe("WA of 2023");
    expect(similarName({ case_no: null, case_type: null, year: null })).toBe("—");
  });
});

// ------------------------------------------------------------------------------------------------ the assistant page

const FIND_FNS = FNS;

function status(similar: "off" | "building" | "ready" | null = "ready", extra: Partial<AssistantStatus> = {}): AssistantStatus {
  return {
    mode: "ollama",
    state: "ready",
    banner: null,
    limits: { questions_per_hour: 30, used_last_hour: 4, question_max_chars: 2000, messages_per_conversation: 200 },
    scopes: ["case", "my_cases", "research", "my_work"],
    engine: { kind: "ollama", model: "qwen3.5:4b", readiness: "ready", reason: null },
    internal_records: "switch",
    work_questions: [],
    research: { state: "ready", coverage: 1 },
    ...(similar ? { similar: { state: similar } } : {}),
    ...extra,
  } as AssistantStatus;
}

function routes(st: AssistantStatus = status(), extra: Record<string, unknown> = {}) {
  return {
    "GET /me": me(FIND_FNS),
    "GET /assistant/status": st,
    "GET /assistant/conversations": { total: 0, items: [] },
    ...extra,
  };
}

const SEARCH: SimilarSearch = {
  search_id: "s-1",
  retrieval: { kind: "hybrid", fused: 20, lists: { words: 10, meaning: 10 } },
  items: [item(1), item(2)],
};

describe("find cases like this (decisions 15 to 17)", () => {
  beforeEach(() => resetNav("/assistant", "tab=court-orders"));

  it("on All Court Orders while ready or being prepared; not when off nor on another tab", async () => {
    for (const [similar, shown] of [
      ["ready", true],
      ["building", true],
      ["off", false],
      [null, false],
    ] as const) {
      browserApi(routes(status(similar)));
      const { unmount } = renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders" }} />);
      await screen.findByRole("log", { name: "Conversation" });
      await waitFor(() => expect(!!screen.queryByRole("button", { name: "Find Cases Like This" })).toBe(shown));
      if (similar === "building") expect(screen.getByText("Similar cases are still being prepared; results may miss some cases.")).toBeInTheDocument();
      unmount();
    }
    resetNav("/assistant", "tab=my-cases");
    browserApi(routes());
    renderWithClient(<AssistantPage tab="my-cases" params={{ tab: "my-cases" }} />);
    await screen.findByRole("log", { name: "Conversation" });
    expect(screen.queryByRole("button", { name: "Find Cases Like This" })).toBeNull();
  });

  it("the dialog: the description and the filters in view are sent; the results; Ask About These Cases", async () => {
    const api = browserApi(routes(status(), { "POST /assistant/similar-cases": SEARCH }));
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders", forms: "judgment" }} />);
    await user.click(await screen.findByRole("button", { name: "Find Cases Like This" }));
    const dialog = await screen.findByRole("dialog", { name: "Find Cases Like This" });
    expect(within(dialog).getByText(/Counts as one of your questions this hour \(26 left\)\./)).toBeInTheDocument();
    expect(within(dialog).getByText("The Search Filters of this tab apply.")).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: /^Remove/ })).toBeNull();
    const find = within(dialog).getByRole("button", { name: "Find Cases" });
    expect(find).toBeDisabled();
    await user.type(within(dialog).getByLabelText("Describe the Issue"), "regularisation of contract teachers");
    await user.click(find);
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    expect(api.calls.find((c) => c.method === "POST")!.body).toEqual({
      description: "regularisation of contract teachers",
      filters: { forms: ["judgment"] },
    });
    const table = await within(dialog).findByRole("table", { name: "Similar Cases" });
    expect(within(table).queryByRole("columnheader", { name: "Closeness" })).toBeNull();
    expect(within(table).getByRole("link", { name: "WP(C)/1/2024" })).toHaveAttribute("target", "_blank");
    expect(within(table).getByRole("link", { name: "View the Court Record" })).toHaveAttribute("href", "/assistant/orders/o-2?search=s-1");
    expect(within(dialog).getByRole("button", { name: "Search Again" })).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Ask About These Cases" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Find Cases Like This" })).toBeNull());
    await waitFor(() => expect(nav.replace).toHaveBeenLastCalledWith(expect.stringContaining(`cases=${encodeURIComponent(`${ID1},${ID2}`)}`), { scroll: false }));
    expect(await screen.findByRole("button", { name: "2 Chosen Cases" })).toBeInTheDocument();
    expect(readChosen()[ID2]).toEqual({ case_no: "WP(C)/2/2024", year: 2024 });
  });

  it("refusals in words; similar_unavailable reads the status again", async () => {
    let reads = 0;
    browserApi(
      routes(status(), {
        "GET /assistant/status": () => {
          reads += 1;
          return status();
        },
        "POST /assistant/similar-cases": json(409, { detail: { code: "similar_unavailable", message: "x" } }),
      }),
    );
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders" }} />);
    await user.click(await screen.findByRole("button", { name: "Find Cases Like This" }));
    const dialog = await screen.findByRole("dialog", { name: "Find Cases Like This" });
    await user.type(within(dialog).getByLabelText("Describe the Issue"), "transfer of teachers");
    const before = reads;
    await user.click(within(dialog).getByRole("button", { name: "Find Cases" }));
    expect(await within(dialog).findByText("Find Cases Like This is not available right now: the meaning search is switched off.")).toBeInTheDocument();
    await waitFor(() => expect(reads).toBeGreaterThan(before));
  });

  it.each([
    ["bad_question", 400, /The description could not be searched/],
    ["assistant_limit", 429, /You have asked the hourly number of questions/],
    ["filters_unavailable", 409, /Filters cannot be used right now/],
  ] as const)("the refusal %s in words", async (code, http, words) => {
    browserApi(routes(status(), { "POST /assistant/similar-cases": json(http, { detail: { code, message: "x", retry_after: 60 } }) }));
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders" }} />);
    await user.click(await screen.findByRole("button", { name: "Find Cases Like This" }));
    const dialog = await screen.findByRole("dialog", { name: "Find Cases Like This" });
    await user.type(within(dialog).getByLabelText("Describe the Issue"), "transfer of teachers");
    await user.click(within(dialog).getByRole("button", { name: "Find Cases" }));
    expect(await within(dialog).findByText(words)).toBeInTheDocument();
  });

  it("the last results are kept while the page is open", async () => {
    browserApi(routes(status(), { "POST /assistant/similar-cases": SEARCH }));
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders" }} />);
    await user.click(await screen.findByRole("button", { name: "Find Cases Like This" }));
    let dialog = await screen.findByRole("dialog", { name: "Find Cases Like This" });
    await user.type(within(dialog).getByLabelText("Describe the Issue"), "transfer of teachers");
    await user.click(within(dialog).getByRole("button", { name: "Find Cases" }));
    await within(dialog).findByRole("table", { name: "Similar Cases" });
    await user.click(within(dialog).getAllByRole("button", { name: "Close" }).at(-1)!);
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Find Cases Like This" })).toBeNull());
    await user.click(screen.getByRole("button", { name: "Find Cases Like This" }));
    dialog = await screen.findByRole("dialog", { name: "Find Cases Like This" });
    expect(within(dialog).getByRole("table", { name: "Similar Cases" })).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Describe the Issue")).toHaveValue("transfer of teachers");
  });

  it("no results and the words-only hint", async () => {
    const onLast = () => undefined;
    renderWithClient(
      <FindCasesDialog
        open
        onClose={() => undefined}
        status={status()}
        statusKey={["assistant", "status"]}
        filters={{ ...searchFilters(), cases: [ID1] }}
        last={{ ...NO_SEARCH, description: "transfer of teachers", out: { ...SEARCH, items: [], retrieval: { kind: "words_only", fused: 0, lists: {} } } }}
        onLast={onLast}
        onAsk={() => undefined}
      />,
    );
    expect(screen.getByText("No Similar Cases Found")).toBeInTheDocument();
    expect(screen.getByText("Chosen cases are not used to find new ones.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask About These Cases" })).toBeNull();
    expect(searchBody(" x y ", { ...searchFilters(), cases: [ID1] })).toEqual({ description: "x y", filters: undefined });
  });
});

function searchFilters() {
  return NO_FILTERS;
}

// ------------------------------------------------------------------------------------------------ chosen cases

describe("chosen cases on All Court Orders (decisions 19 and 20)", () => {
  beforeEach(() => resetNav("/assistant", `tab=court-orders&cases=${ID1},${ID2}`));

  it("one chip naming the numbers the tab holds; the examples about these cases; the line", async () => {
    window.sessionStorage.setItem(CHOSEN_KEY, JSON.stringify({ [ID1]: { case_no: "WP(C)/1/2024", year: 2024 } }));
    browserApi(routes());
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders", cases: `${ID1},${ID2}` }} />);
    const chip = await screen.findByRole("button", { name: "2 Chosen Cases" });
    expect(screen.getByText("Asking about these cases only.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "What did the court decide in these cases, and why?" })).toBeInTheDocument();
    await user.click(chip);
    expect(chip).toHaveAttribute("aria-expanded", "true");
    const list = screen.getByRole("list", { name: "2 Chosen Cases" });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["WP(C)/1/2024"]);
  });

  it("the question sends them as the cases filter; a bad_filter says so in its own words", async () => {
    const api = browserApi(routes(status(), { "POST /assistant/ask": json(400, { detail: { code: "bad_filter", message: "x" } }) }));
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders", cases: `${ID1},${ID2}` }} />);
    await screen.findByText("2 Chosen Cases");
    await user.type(screen.getByLabelText("Question"), "what was decided");
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    const body = api.calls.find((c) => c.method === "POST")!.body as Record<string, unknown>;
    expect(body.filters).toEqual({ cases: [ID1, ID2] });
    expect(body.conversation_id).toBeUndefined();
    expect(await screen.findByText(T.assistant.filters.badCases)).toBeInTheDocument();
  });

  it("Clear All removes them; the other tabs never read them", async () => {
    browserApi(routes());
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders", cases: `${ID1},${ID2}` }} />);
    await screen.findByText("2 Chosen Cases");
    expect(screen.queryByRole("button", { name: "2 Chosen Cases" })).toBeNull(); // no numbers held: the count alone
    await user.click(screen.getByRole("button", { name: "Clear All" }));
    expect(nav.replace).toHaveBeenLastCalledWith("/assistant?tab=court-orders", { scroll: false });
    await waitFor(() => expect(screen.queryByText("2 Chosen Cases")).toBeNull());
    expect(screen.queryByText("Asking about these cases only.")).toBeNull();
  });
});

// ------------------------------------------------------------------------------------------------ anchors

describe("court-record anchors (decisions 13 and 16)", () => {
  it("message first, then search, then similar_of; none without one", () => {
    expect(courtOrderAnchor({ messageId: "a-1", search: "s-1", similarOf: "x" })).toEqual({ message: "a-1" });
    expect(courtOrderAnchor({ search: "s-1", similarOf: "x" })).toEqual({ search: "s-1" });
    expect(courtOrderAnchor({ similarOf: "ASLMS/GHC/CASE/2026/000001" })).toEqual({ similar_of: "ASLMS/GHC/CASE/2026/000001" });
    expect(courtOrderAnchor({})).toBeNull();
    expect(courtRecordHref("o-9", { search: "s-1" })).toBe("/assistant/orders/o-9?search=s-1");
    expect(courtRecordHref("o-9", { similarOf: "A/B" })).toBe("/assistant/orders/o-9?similar_of=A%2FB");
  });
});

// ------------------------------------------------------------------------------------------------ data collection

function health(extra: Partial<SummariesHealth> = {}): SummariesHealth {
  return {
    enabled: true,
    last_heartbeat: "2026-12-15T10:04:00Z",
    claimed_current: 600,
    claimed_out_of_date: 50,
    claimed_none: 350,
    requests_waiting: 2,
    written_24h: 120,
    withheld_24h: 4,
    median_seconds: 41.6,
    failures_open: 3,
    last_run: { started_at: "2026-12-15T09:00:00Z", finished_at: "2026-12-15T10:00:00Z", status: "succeeded", counters: { written: 10, withheld: 1, yielded: 2, failed: 0 } },
    table_size: 12 * 1024 * 1024,
    timed_out: [],
    ...extra,
  };
}

describe("data collection: AI Summaries and case vectors (decisions 18 and 21)", () => {
  const AS_OF = "2026-12-15T10:05:00Z";

  it("the section for health readers only, from the shared data-health query", async () => {
    const api = browserApi({ "GET /me": makeMe(["admin.data_load"], "central_operator") });
    const { unmount } = renderWithClient(<AiSearch />);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(screen.queryByRole("heading", { name: "AI Summaries" })).toBeNull();
    expect(api.calls.some((c) => c.path === "/admin/data-health")).toBe(false);
    unmount();
    browserApi({ "GET /me": makeMe(["reports.state"], "state_oversight"), "GET /admin/data-health": { as_of: AS_OF, summaries: health() } });
    const { client } = renderWithClient(<AiSearch />);
    expect(await screen.findByRole("heading", { name: "AI Summaries" })).toBeInTheDocument();
    expect(await screen.findByText("Last Seen 1 Minute Ago")).toBeInTheDocument();
    expect(client.getQueryData(["data-health"])).toBeTruthy();
  });

  it("on: the bar, the last 24 hours, the failures link, the run and the space", () => {
    renderWithClient(<SummariesBody h={health()} asOf={AS_OF} />);
    const bar = screen.getByRole("progressbar", { name: "Claimed Cases with a Current Summary" });
    expect(bar.getAttribute("aria-valuetext")).toBe("600 current · 50 out of date · 350 not yet written");
    expect(screen.getByText("42 s")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "3 summaries could not be written" })).toHaveAttribute("href", "/data/problems#failed");
    expect(screen.getByText(/10 written, 1 withheld, 2 gave way to a question, 0 failed/)).toBeInTheDocument();
    expect(screen.getByText("12.0 MB")).toBeInTheDocument();
  });

  it("a writer not seen for a while turns to danger; none failed in words", () => {
    renderWithClient(<SummariesBody h={health({ last_heartbeat: "2026-12-15T09:00:00Z", failures_open: 0 })} asOf={AS_OF} />);
    const badge = screen.getByText("Last Seen 1 Hour Ago");
    expect(badge.closest("[data-ui='badge']")!.className).toMatch(/badge-danger/);
    expect(screen.getByText("None failed.")).toBeInTheDocument();
  });

  it("switched off: the line and the claimed counts only; timed out says Not Known Right Now, never 0", () => {
    const { unmount } = renderWithClient(<SummariesBody h={health({ enabled: false })} asOf={AS_OF} />);
    expect(screen.getByText(/AI summaries are switched off: nothing is written/)).toBeInTheDocument();
    expect(screen.queryByText("Last 24 Hours")).toBeNull();
    expect(screen.queryByText(/Last Seen/)).toBeNull();
    unmount();
    renderWithClient(<SummariesBody h={health({ timed_out: ["queue", "recent"], claimed_current: null, written_24h: null })} asOf={AS_OF} />);
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.getAllByText("Not Known Right Now").length).toBeGreaterThanOrEqual(4);
    expect(document.body.textContent).not.toMatch(/\b0 current/);
  });

  it("the case-vectors line of the Research Index", () => {
    expect(caseVectorsText({ case_vectors: { current: 84100, coverage: 0.993 }, timed_out: [] })).toMatch(/^84,100 \(99(\.3)?%\)$/);
    expect(caseVectorsText({ case_vectors: { current: 0, coverage: 0 }, timed_out: [] })).toBe("None Yet");
    expect(caseVectorsText({ case_vectors: null, timed_out: ["case_vectors"] })).toBe("Not Known Right Now");
  });

  it("the recorded kind of a summary not written", () => {
    expect(labelFor(T.pf.recordedKinds, "ai_summary")).toBe("AI Summary Writing");
  });
});
