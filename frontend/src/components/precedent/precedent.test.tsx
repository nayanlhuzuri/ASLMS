/**
 * Design precedent-notes-portal, "Tests" (frontend, screens): the Write button's rule, the Write dialog (bounds, Cases at
 * Most, limits, 202, refusals, the issue kept), the Precedent Notes card, the note page's states and polling, a newer
 * version, the head, groups, entries, citations and source dialog, the court-record anchor, Read and Left Out, Write
 * Again, the versions, Copy to Note, privacy, the Data Collection section, the breadcrumb and the label strip's line.
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AssistantPage } from "@/components/assistant/Assistant";
import { CourtOrderView, courtOrderAnchor } from "@/components/assistant/CourtOrderView";
import { AiSearch } from "@/components/data/AiSearch";
import { PrecedentBody } from "@/components/data/PrecedentSection";
import { LabelStrip } from "@/components/summaries/SummaryBlock";
import type {
  AssistantStatus,
  Me,
  Permission,
  PrecedentEntry,
  PrecedentNoteItem,
  PrecedentNoteView,
  PrecedentNotesHealth,
} from "@/lib/api/types";
import { CRUMBS_WITHOUT_PAGE, crumbLabel } from "@/lib/routes";
import { nav, resetNav } from "@/test/nav";
import { browserApi, expectDataTable, json, makeMe, primaryActions, renderWithClient, toastStatus } from "@/test/render";

import { metadata } from "../../app/(portal)/assistant/precedent-notes/[id]/page";
import { PrecedentNotePage } from "./PrecedentNote";
import { requestBody } from "./WriteNoteDialog";

const FNS: Permission[] = ["cases.view_scope", "documents.view", "assistant.use"];
const ID = "n-1";
const VID = "0192a3b4-0000-7000-8000-000000000a01";
const BASE = `/assistant/precedent-notes/${ID}`;
const ISSUE = "regularisation of contractual teachers";
const LABEL = "AI Precedent Note: Check Against the Orders";
const REMOVED =
  "[Removed by ASLMS: 2 sentences whose quotes, dates, numbers, case numbers, names or outcomes were not found in the records they cite.]";
const STRIP_LINE =
  "Written by the local model from the court's orders only, one order at a time. Each sentence names the page it comes from; check them against the orders.";

function me(functions: Permission[] = FNS): Me {
  return makeMe(functions, "dept_officer", { assistant_mode: "ollama" });
}

type Precedent = NonNullable<AssistantStatus["precedent"]>;

function precedent(extra: Partial<Precedent> = {}): Precedent {
  return { state: "ready", cases_max: 12, queue: 0, mine: { in_progress: false, left_today: 7 }, ...extra };
}

function status(p: Precedent | null = precedent()): AssistantStatus {
  return {
    mode: "ollama",
    state: "ready",
    banner: null,
    limits: { questions_per_hour: 30, used_last_hour: 0, question_max_chars: 2000, messages_per_conversation: 200 },
    scopes: ["case", "my_cases", "research", "my_work"],
    engine: { kind: "ollama", model: "qwen3.5:4b", readiness: "ready", reason: null },
    internal_records: "switch",
    work_questions: [],
    research: { state: "ready", coverage: 1 },
    similar: { state: "ready" },
    ...(p ? { precedent: p } : {}),
  } as AssistantStatus;
}

function item(n: number, extra: Partial<PrecedentNoteItem> = {}): PrecedentNoteItem {
  return {
    id: `n-${n}`,
    issue: `issue number ${n}`,
    filters: { forms: ["judgment", "final"] },
    cases: 12,
    last_version: 1,
    state: "written",
    cut_short: false,
    entries_written: 9,
    written_at: "2026-12-15T10:00:00Z",
    last_activity_at: "2026-12-15T09:58:00Z",
    ...extra,
  };
}

function entry(seq: number, extra: Partial<PrecedentEntry> = {}): PrecedentEntry {
  return {
    seq,
    state: "written",
    heading: `SERVER HEADING ${seq}`,
    case: { id: `c-${seq}`, ref_no: null, case_no: `WP(C)/${seq}/2025`, case_type: "WP(C)" },
    order: { id: `o-${seq}`, date: "2025-03-12", form: "judgment", judge: "Hon'ble Justice A", outcome: "allowed", outcome_label: "Allowed", against_state: false },
    same_order: { count: 0, case_nos: [] },
    holding: null,
    reasoning: null,
    directions: null,
    fields_withheld: [],
    withheld_line: null,
    left_out_line: null,
    directions_line: null,
    text_changed: false,
    rule_facts: { outcome_text: null, outcome_page: null, directions: [] },
    ...extra,
  };
}

const E1 = entry(1, {
  case: { id: "c-1", ref_no: "ASLMS-GHC-CASE-2025-000001", case_no: "WP(C)/1/2025", case_type: "WP(C)" },
  order: { id: "o-1", date: "2025-03-12", form: "judgment", judge: "Hon'ble Justice A", outcome: "allowed", outcome_label: "Allowed", against_state: true },
  same_order: { count: 2, case_nos: ["WP(C)/11/2025", "WP(C)/12/2025"] },
  holding: `The teachers are to be regularised [1]. See footnote [12].\n${REMOVED}`,
  reasoning: "They served for ten years [2].",
  directions: null,
  directions_line: "The model wrote no directions; the directions read by rule are listed below.",
  rule_facts: { outcome_text: "The writ petition is allowed.", outcome_page: 7, directions: [{ text: "Regularise within three months.", page: 7 }] },
});
const E2 = entry(2, {
  state: "withheld",
  withheld_line: "No statement supported by the order was written. Open the order to read it.",
  rule_facts: { outcome_text: "Dismissed.", outcome_page: 2, directions: [] },
  order: { id: "o-2", date: "2025-06-01", form: "final", judge: null, outcome: "dismissed", outcome_label: "Dismissed", against_state: false },
});
const E3 = entry(3, {
  holding: "Relief granted [3].",
  reasoning: null,
  fields_withheld: ["directions"],
  left_out_line: "Left out by ASLMS: not supported by the order's text.",
  text_changed: true,
  order: { id: "o-3", date: "2024-02-02", form: "final", judge: null, outcome: "allowed", outcome_label: "Allowed", against_state: false },
});

function view(extra: Partial<PrecedentNoteView> = {}, version: Partial<PrecedentNoteView["version"]> = {}): PrecedentNoteView {
  return {
    note: { id: ID, issue: ISSUE, filters: { forms: ["judgment", "final"], outcomes: ["allowed"] }, cases: 12, last_version: 1, created_at: "2026-12-15T09:58:00Z", last_activity_at: "2026-12-15T10:00:00Z" },
    version: {
      id: VID,
      version: 1,
      state: "written",
      position: null,
      progress: { done: 5, planned: 5 },
      cut_short: false,
      stop_reason: null,
      error_family: null,
      model: "qwen3.5:4b",
      prompt_version: 1,
      checks_version: 1,
      retrieval: { kind: "hybrid" },
      checks: {},
      queued_at: "2026-12-15T09:58:00Z",
      started_at: "2026-12-15T09:58:05Z",
      finished_at: "2026-12-15T10:00:00Z",
      ...version,
    },
    label: LABEL,
    heading_lines: [LABEL, `Issue: ${ISSUE}`, "Substantive Judgments and Final Orders, outcome Allowed."],
    groups: [
      { year: 2024, outcomes: [{ outcome: "allowed", label: "Allowed", entries: [E3] }] },
      {
        year: 2025,
        outcomes: [
          { outcome: "allowed", label: "Allowed", entries: [E1] },
          { outcome: "dismissed", label: "Dismissed", entries: [E2] },
        ],
      },
    ],
    left_out: [
      { seq: 5, state: "not_relevant", case_no: "WP(C)/5/2025", order_id: "o-5", order_date: "2025-01-01", form: "judgment", reason: "The order was read and found not to decide this issue (the model's reading)." },
      { seq: 4, state: "failed", case_no: "WP(C)/4/2025", order_id: "o-4", order_date: null, form: "final", reason: "The order could not be written up." },
    ],
    citations: [
      { k: 1, seq: 1, n: 1, order_id: "o-1", document_id: "d-1", case_no: "WP(C)/1/2025", order_date: "2025-03-12", form: "judgment", page: 3, page_to: null, src: [1, 9], quotes: [], text_changed: false },
      { k: 2, seq: 1, n: 2, order_id: "o-1", document_id: "d-1", case_no: "WP(C)/1/2025", order_date: "2025-03-12", form: "judgment", page: 4, page_to: 5, src: [1, 9], quotes: [], text_changed: false },
      { k: 3, seq: 3, n: 1, order_id: "o-3", document_id: "d-3", case_no: "WP(C)/3/2025", order_date: "2024-02-02", form: "final", page: 2, page_to: null, src: [1, 9], quotes: [], text_changed: true },
    ],
    text_changed: true,
    versions: [{ version: 1, state: "written", finished_at: "2026-12-15T10:00:00Z" }],
    copy_text: `${LABEL}\nIssue: ${ISSUE}\nHolding: …`,
    copy_text_brief: `${LABEL}\nBrief`,
    ...extra,
  };
}

const PASSAGE = {
  order_id: "o-1",
  document_id: "d-1",
  page: 3,
  page_count: 9,
  page_text: "1. Heard. 2. The teachers are to be regularised forthwith.",
  highlights: [{ start: 10, end: 50, kind: "passage", exact: true }],
  text_changed: false,
};

function pageRoutes(v: PrecedentNoteView | unknown = view(), extra: Record<string, unknown> = {}) {
  return { "GET /me": me(), [`GET ${BASE}`]: v, ...extra };
}

async function openNote(routes: Record<string, unknown> = pageRoutes(), version: string | null = null, fns?: Permission[]) {
  const api = browserApi(fns ? { ...routes, "GET /me": me(fns) } : routes);
  const out = renderWithClient(<PrecedentNotePage id={ID} version={version} />);
  await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
  return { api, ...out };
}

function assistantRoutes(st: AssistantStatus = status(), extra: Record<string, unknown> = {}) {
  return {
    "GET /me": me(),
    "GET /assistant/status": st,
    "GET /assistant/conversations": { total: 0, items: [] },
    "GET /assistant/precedent-notes": { items: [], next_cursor: null },
    ...extra,
  };
}

beforeEach(() => {
  resetNav("/assistant", "tab=court-orders");
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
});

// ------------------------------------------------------------------------------------------------ the button

describe("write button rule (decisions 3 to 5)", () => {
  async function page(st: AssistantStatus, tab = "court-orders") {
    browserApi(assistantRoutes(st));
    const out = renderWithClient(<AssistantPage tab={tab} params={{ tab }} />);
    await screen.findByRole("log", { name: "Conversation" });
    await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
    return out;
  }

  it("shown on All Court Orders for ready, secondary, beside Find Cases Like This; Ask stays the one primary", async () => {
    const { container } = await page(status());
    const button = await screen.findByRole("button", { name: "Write a Precedent Note" });
    expect(button).toHaveAttribute("data-variant", "secondary");
    const row = screen.getByRole("group", { name: "Research Tools" });
    expect(within(row).getByRole("button", { name: "Find Cases Like This" })).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Write a Precedent Note" })).toBeInTheDocument();
    expect(primaryActions(container)).toEqual(["Ask"]);
    expect(screen.queryByText(/The local model is not ready right now/)).toBeNull();
  });

  it("unavailable: the button and its hint", async () => {
    await page(status(precedent({ state: "unavailable" })));
    expect(await screen.findByRole("button", { name: "Write a Precedent Note" })).toBeInTheDocument();
    expect(
      screen.getByText(/The local model is not ready right now\. A note asked for now waits for it, and stops if it does not start\./),
    ).toBeInTheDocument();
  });

  it("hidden when off, on My Cases and on My Work", async () => {
    const off = await page(status(precedent({ state: "off" })));
    expect(screen.queryByRole("button", { name: "Write a Precedent Note" })).toBeNull();
    off.unmount();
    resetNav("/assistant", "tab=my-cases");
    const mine = await page(status(), "my-cases");
    expect(screen.queryByRole("button", { name: "Write a Precedent Note" })).toBeNull();
    mine.unmount();
    resetNav("/assistant", "tab=my-work");
    await page(status(), "my-work");
    expect(screen.queryByRole("button", { name: "Write a Precedent Note" })).toBeNull();
  });
});

// ------------------------------------------------------------------------------------------------ the dialog

describe("write dialog (decisions 6 and 7)", { timeout: 20_000 }, () => {
  async function dialog(st: AssistantStatus = status(), extra: Record<string, unknown> = {}, params: Record<string, string> = { tab: "court-orders" }) {
    const api = browserApi(assistantRoutes(st, extra));
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={params} />);
    await user.click(await screen.findByRole("button", { name: "Write a Precedent Note" }));
    const d = await screen.findByRole("dialog", { name: "Write a Precedent Note" });
    return { api, user, d };
  }

  it("the bounds on the collapsed text and the counter; Cases at Most 1 to the most, sent only when lower", async () => {
    const { api, user, d } = await dialog(status(), { "POST /assistant/precedent-notes": json(202, { note: { id: ID }, version: { version: 1, state: "queued", position: 1 } }) });
    const write = within(d).getByRole("button", { name: "Write the Note" });
    expect(write).toBeDisabled();
    await user.type(within(d).getByLabelText("Issue"), "  ab   ");
    expect(write).toBeDisabled();
    expect(within(d).getByText(/^2 \/ 300/)).toBeInTheDocument();
    await user.type(within(d).getByLabelText("Issue"), "c");
    expect(write).toBeEnabled();
    const select = within(d).getByLabelText("Cases at Most") as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(Array.from({ length: 12 }, (_, i) => String(i + 1)));
    expect(select.value).toBe("12");
    expect(requestBody("x  y", { ...await import("@/lib/research").then((m) => m.NO_FILTERS) }, 12, 12)).toEqual({ issue: "x y", filters: undefined, cases: undefined });
    await user.selectOptions(select, "5");
    await user.click(write);
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    expect(api.calls.find((c) => c.method === "POST")!.body).toEqual({ issue: "ab c", cases: 5 });
  });

  it("the tab's filters as read-only chips with the fixed Substantive chip and the chosen-cases line; sent without them", async () => {
    const { api, user, d } = await dialog(
      status(),
      { "POST /assistant/precedent-notes": json(202, { note: { id: ID }, version: { version: 1, state: "queued", position: 1 } }) },
      { tab: "court-orders", outcomes: "allowed", substantive: "1", cases: "0192a3b4-0000-7000-8000-000000000001" },
    );
    const chips = within(d).getByRole("list", { name: "Filters of This Note" });
    expect(within(chips).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Judgment", "Final Order", "Substantive Orders Only", "Allowed"]);
    expect(within(d).queryByRole("button", { name: /^Remove/ })).toBeNull();
    expect(within(d).getByText("A note always reads substantive orders only.")).toBeInTheDocument();
    expect(within(d).getByText("Judgments and final orders unless you choose order kinds in Search Filters.")).toBeInTheDocument();
    expect(within(d).getByText("Chosen cases are not used: a note searches every court order.")).toBeInTheDocument();
    await user.click(within(d).getByLabelText("Issue"));
    await user.paste(ISSUE);
    await user.click(within(d).getByRole("button", { name: "Write the Note" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    expect(api.calls.find((c) => c.method === "POST")!.body).toEqual({ issue: ISSUE, filters: { outcomes: ["allowed"] } });
  });

  it("the limits from the status", async () => {
    const { d } = await dialog(status(precedent({ queue: 3, mine: { in_progress: false, left_today: 4 } })));
    expect(within(d).getByText("You can ask for 4 more precedent notes today.")).toBeInTheDocument();
    expect(within(d).getByText("3 notes are waiting to be written; yours will follow them.")).toBeInTheDocument();
  });

  it("a note in progress disables the primary and offers My Precedent Notes", async () => {
    const { d } = await dialog(status(precedent({ mine: { in_progress: true, left_today: 4 } })));
    expect(within(d).getByText("A precedent note of yours is being written. You can ask for another when it has finished.")).toBeInTheDocument();
    expect(within(d).getByRole("button", { name: "Open My Precedent Notes" })).toBeInTheDocument();
    fireEvent.change(within(d).getByLabelText("Issue"), { target: { value: ISSUE } });
    expect(within(d).getByRole("button", { name: "Write the Note" })).toBeDisabled();
  });

  it("at the day's limit the primary is disabled", async () => {
    const { d } = await dialog(status(precedent({ mine: { in_progress: false, left_today: 0 } })));
    expect(within(d).getByText("You have asked for the most precedent notes allowed today. The count starts again at midnight.")).toBeInTheDocument();
    fireEvent.change(within(d).getByLabelText("Issue"), { target: { value: ISSUE } });
    expect(within(d).getByRole("button", { name: "Write the Note" })).toBeDisabled();
  });

  it("on 202: the status and the list read again, the page goes to the note, the flash holds no word of the issue", async () => {
    let statusReads = 0;
    let listReads = 0;
    const { api, user, d } = await dialog(status(), {
      "GET /assistant/status": () => {
        statusReads += 1;
        return status();
      },
      "GET /assistant/precedent-notes": () => {
        listReads += 1;
        return { items: [], next_cursor: null };
      },
      "POST /assistant/precedent-notes": json(202, { note: { id: ID }, version: { version: 1, state: "queued", position: 1 } }),
    });
    const before = [statusReads, listReads];
    await user.click(within(d).getByLabelText("Issue"));
    await user.paste(ISSUE);
    await user.click(within(d).getByRole("button", { name: "Write the Note" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith(`/assistant/precedent-notes/${ID}`));
    expect(statusReads).toBeGreaterThan(before[0]!);
    expect(listReads).toBeGreaterThan(before[1]!);
    expect(window.sessionStorage.getItem("aslms.flash")).toBe("Your precedent note is waiting to be written.");
    for (let i = 0; i < window.sessionStorage.length; i += 1) {
      expect(window.sessionStorage.getItem(window.sessionStorage.key(i)!)).not.toContain("regularisation");
    }
    for (let i = 0; i < window.localStorage.length; i += 1) {
      expect(window.localStorage.getItem(window.localStorage.key(i)!)).not.toContain("regularisation");
    }
    expect(String(nav.push.mock.calls[0]![0])).not.toContain("regularisation");
    expect(api.calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it.each([
    [json(400, { detail: { code: "bad_issue", message: "x" } }), "Write the issue in 3 to 300 characters."],
    [json(400, { detail: { code: "bad_issue", message: "x", reason: "control_characters" } }), "The issue holds characters that cannot be used. Type it again in plain words."],
    [json(400, { detail: { code: "bad_filter", message: "x" } }), "One of the filters is not recognised. Choose the act from the list and keep From on or before To."],
    [json(409, { detail: { code: "precedent_in_progress", message: "x" } }), "A precedent note of yours is being written. You can ask for another when it has finished."],
    [json(429, { detail: { code: "precedent_limit", message: "x", resets_at: "2026-12-18T00:00:00+05:30", retry_after: 60 } }), /^You have asked for the most precedent notes allowed today\. You can ask again from .*18 Dec 2026/],
    [json(503, { detail: { code: "precedent_busy", message: "x", retry_after: 60 } }), "Many notes are being written now. Try again in a few minutes."],
    [json(503, { detail: { code: "precedent_off", message: "x" } }), "Precedent notes are switched off."],
    [json(400, { detail: { code: "precedent_error", message: "x" } }), "The note could not be asked for. Check the issue and the number of cases."],
    [json(422, { detail: [{ loc: ["body", "cases"], msg: "bad" }] }), "The note could not be asked for. Check the issue and the number of cases."],
  ])("a refusal in words, the issue kept (%#)", async (answer, words) => {
    const { user, d } = await dialog(status(), { "POST /assistant/precedent-notes": answer });
    await user.click(within(d).getByLabelText("Issue"));
    await user.paste(ISSUE);
    await user.click(within(d).getByRole("button", { name: "Write the Note" }));
    expect(await within(d).findByText(words)).toBeInTheDocument();
    expect(within(d).getByLabelText("Issue")).toHaveValue(ISSUE);
    expect(nav.push).not.toHaveBeenCalled();
  });

  it("precedent_off reads the status again; the issue is kept when the dialog opens again", async () => {
    let reads = 0;
    const { user, d } = await dialog(status(), {
      "GET /assistant/status": () => {
        reads += 1;
        return status();
      },
      "POST /assistant/precedent-notes": json(503, { detail: { code: "precedent_off", message: "x" } }),
    });
    const before = reads;
    await user.click(within(d).getByLabelText("Issue"));
    await user.paste(ISSUE);
    await user.click(within(d).getByRole("button", { name: "Write the Note" }));
    await within(d).findByText("Precedent notes are switched off.");
    await waitFor(() => expect(reads).toBeGreaterThan(before));
    await user.click(within(d).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Write a Precedent Note" })).toBeNull());
    await user.click(screen.getByRole("button", { name: "Write a Precedent Note" }));
    const again = await screen.findByRole("dialog", { name: "Write a Precedent Note" });
    expect(within(again).getByLabelText("Issue")).toHaveValue(ISSUE);
  });
});

// ------------------------------------------------------------------------------------------------ the card

describe("notes card (decision 8)", { timeout: 20_000 }, () => {
  async function card(st: AssistantStatus, list: unknown) {
    const api = browserApi(assistantRoutes(st, { "GET /assistant/precedent-notes": list }));
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders" }} />);
    await screen.findByRole("log", { name: "Conversation" });
    await waitFor(() => expect(api.calls.some((c) => c.path.startsWith("/assistant/precedent-notes"))).toBe(true));
    await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
    return api;
  }

  it("each item: the issue, the state in words, Stopped Early, the muted line, Version n above 1; the lock line", async () => {
    await card(status(), {
      items: [
        item(1, { state: "queued", written_at: null, entries_written: 0 }),
        item(2, { state: "writing", written_at: null }),
        item(3, { cut_short: true, last_version: 2, entries_written: 4 }),
        item(4, { state: "no_match", entries_written: 0 }),
        item(5, { state: "failed", written_at: null, entries_written: 0 }),
      ],
      next_cursor: null,
    });
    const region = document.querySelector("[data-ui='precedent-notes']") as HTMLElement;
    const links = within(region).getAllByRole("link");
    expect(links.map((l) => l.getAttribute("href"))).toEqual([1, 2, 3, 4, 5].map((n) => `/assistant/precedent-notes/n-${n}`));
    expect(links[0]).toHaveAccessibleName("Open the precedent note: issue number 1 (Waiting)");
    expect(within(links[1]!).getByText("Being Written")).toBeInTheDocument();
    expect(within(links[2]!).getByText("Written")).toBeInTheDocument();
    expect(within(links[2]!).getByText("Stopped Early")).toBeInTheDocument();
    expect(links[2]!.textContent).toMatch(/4 Orders Written Up · .*· Version 2$/);
    expect(within(links[3]!).getByText("Nothing Found")).toBeInTheDocument();
    expect(within(links[4]!).getByText("Could Not Be Written")).toBeInTheDocument();
    expect(links[0]!.textContent).toMatch(/Asked /);
    expect(region.textContent).not.toMatch(/no_match|queued|writing\b/);
    expect(within(region).getByText("Precedent notes are private to you and cannot be deleted.")).toBeInTheDocument();
  });

  it("Show More reads the next page by its cursor", async () => {
    const api = browserApi(
      assistantRoutes(status(), {
        "GET /assistant/precedent-notes": (c: { path: string }) =>
          c.path.includes("cursor=c2") ? { items: [item(3)], next_cursor: null } : { items: [item(1), item(2)], next_cursor: "c2" },
      }),
    );
    const user = userEvent.setup();
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders" }} />);
    await user.click(await screen.findByRole("button", { name: "Show More" }));
    await screen.findByRole("link", { name: /issue number 3/ });
    expect(api.calls.some((c) => c.path.includes("cursor=c2") && c.path.includes("limit=20"))).toBe(true);
    expect(screen.queryByRole("button", { name: "Show More" })).toBeNull();
  });

  it("shown with notes on and none (the empty state); with a note while off; not drawn while off with none", async () => {
    const on = await card(status(), { items: [], next_cursor: null });
    expect(screen.getByText("No Precedent Notes Yet")).toBeInTheDocument();
    expect(screen.getByText("Write one with Write a Precedent Note, above the question box.")).toBeInTheDocument();
    void on;
    document.body.innerHTML = "";
    await card(status(precedent({ state: "off" })), { items: [item(1)], next_cursor: null });
    expect(screen.getByRole("heading", { name: "Precedent Notes" })).toBeInTheDocument();
    document.body.innerHTML = "";
    await card(status(precedent({ state: "off" })), { items: [], next_cursor: null });
    expect(screen.queryByRole("heading", { name: "Precedent Notes" })).toBeNull();
  });

  it("an error with Try Again", async () => {
    await card(status(), json(500, { detail: { code: "internal", message: "x" } }));
    const region = document.querySelector("[data-ui='precedent-notes']") as HTMLElement;
    expect(within(region).getByRole("button", { name: "Try Again" })).toBeInTheDocument();
  });

  it("polls every 15 s only while an item is in progress", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const api = browserApi(
      assistantRoutes(status(), {
        "GET /assistant/precedent-notes": () => {
          n += 1;
          return { items: [item(1, { state: n < 3 ? "writing" : "written" })], next_cursor: null };
        },
      }),
    );
    renderWithClient(<AssistantPage tab="court-orders" params={{ tab: "court-orders" }} />);
    await screen.findByText("Being Written");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    await screen.findByText("Written");
    const reads = api.calls.filter((c) => c.path.startsWith("/assistant/precedent-notes")).length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(45_000);
    });
    expect(api.calls.filter((c) => c.path.startsWith("/assistant/precedent-notes")).length).toBe(reads);
  });
});

// ------------------------------------------------------------------------------------------------ the page

describe("note page states (decision 9)", () => {
  it("queued: the strip, the queue place and the leave line", async () => {
    await openNote(pageRoutes(view({ groups: [], left_out: [], citations: [], text_changed: false }, { state: "queued", position: 2, progress: { done: 0, planned: null }, finished_at: null, model: null })));
    expect(document.querySelector("[data-ui='ai-label-strip']")).toBeInTheDocument();
    expect(screen.getByText("This note is waiting to be written. It is number 2 in the queue.")).toBeInTheDocument();
    expect(screen.getByText("You can leave this page; the note is kept under Precedent Notes on All Court Orders.")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\bqueued\b/);
  });

  it("searching and writing", async () => {
    // the searching notice keeps its own one-line skeleton, so this render does not wait for "Loading…" to go
    browserApi(pageRoutes(view({ groups: [] }, { state: "searching", progress: { done: 0, planned: null } })));
    const s1 = renderWithClient(<PrecedentNotePage id={ID} version={null} />);
    expect(await screen.findByText("ASLMS is finding the court orders on this issue.")).toBeInTheDocument();
    s1.unmount();
    await openNote(pageRoutes(view({ groups: [] }, { state: "writing", progress: { done: 4, planned: 12 } })));
    expect(screen.getByRole("progressbar", { name: "Orders Read for This Note" })).toHaveAttribute("aria-valuetext", "Reading 4 of 12 Orders");
    expect(document.querySelector("[data-ui='precedent-entry']")).toBeNull();
  });

  it("no_match: the empty state with Read and Left Out open", async () => {
    await openNote(pageRoutes(view({ groups: [], citations: [], text_changed: false }, { state: "no_match" })));
    expect(screen.getByText("No Precedent Found")).toBeInTheDocument();
    expect(screen.getByText(/No court order supported by the records was found to decide this issue\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Read and Left Out (2)" })).toHaveAttribute("aria-expanded", "true");
  });

  it.each([
    ["model_unavailable", "The local model did not start, so nothing was written. You can write it again."],
    ["search", "The search for court orders did not finish, so nothing was written. You can write it again."],
    ["interrupted", "ASLMS was restarted before anything was written. You can write it again."],
    ["internal", "The note could not be written. You can write it again."],
    ["something_new", "The note could not be written. You can write it again."],
  ])("failed (%s): the reason in words, Write Again the primary", async (family, words) => {
    const { container } = await openNote(pageRoutes(view({ groups: [], left_out: [], citations: [] }, { state: "failed", error_family: family })));
    expect(screen.getByText(words)).toBeInTheDocument();
    expect(primaryActions(container)).toEqual(["Write Again"]);
    if (family.includes("_")) expect(container.textContent).not.toContain(family);
    expect(container.textContent).not.toMatch(/is ready\./);
  });

  it("a note not one of yours: the sentence and the back link", async () => {
    await openNote(pageRoutes(json(404, { detail: { code: "not_found", message: "x" } })));
    expect(screen.getByText("This precedent note is not one of yours, or it does not exist.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to All Court Orders" })).toHaveAttribute("href", "/assistant?tab=court-orders");
    expect(document.body.textContent).not.toContain(ISSUE);
  });

  it("an unknown or malformed version: the sentence and Back to the Latest Version", async () => {
    for (const answer of [json(404, { detail: { code: "not_found", message: "x" } }), json(422, { detail: [{ loc: ["query", "version"], msg: "x" }] })]) {
      const out = await openNote(pageRoutes(view(), { [`GET ${BASE}?version=x9`]: answer }), "x9");
      expect(screen.getByText("This version is not part of this note.")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Back to the Latest Version" })).toHaveAttribute("href", BASE);
      out.unmount();
    }
  });
});

describe("note polling (decision 9)", () => {
  it("every 5 s while the version shown is in progress; stops when it ends; the list and status read again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const { api } = await openNote(
      pageRoutes(() => {
        n += 1;
        return n < 3 ? view({ groups: [] }, { state: "writing", progress: { done: n, planned: 5 } }) : view();
      }),
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    await screen.findByRole("heading", { name: "2025" });
    const reads = api.calls.filter((c) => c.path === BASE).length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20_000);
    });
    expect(api.calls.filter((c) => c.path === BASE).length).toBe(reads);
  });

  it("a newer version's progress read by ?version= while the older is shown, then the default again and the ready toast", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let done = false;
    const v2written = view({ versions: [{ version: 2, state: "written", finished_at: "2026-12-16T10:00:00Z" }, { version: 1, state: "written", finished_at: "2026-12-15T10:00:00Z" }], note: { ...view().note, last_version: 2 } }, { version: 2, id: "v-2" });
    let reads2 = 0;
    const { api } = await openNote(
      pageRoutes(() =>
        done
          ? v2written
          : view({ versions: [{ version: 2, state: "writing", finished_at: null }, { version: 1, state: "written", finished_at: "2026-12-15T10:00:00Z" }], note: { ...view().note, last_version: 2 } }),
      {
        [`GET ${BASE}?version=2`]: () => {
          reads2 += 1;
          if (reads2 >= 2) done = true;
          return done ? v2written : view({ groups: [] }, { version: 2, id: "v-2", state: "writing", progress: { done: 3, planned: 12 } });
        },
      }),
    );
    expect(await screen.findByText("Version 2 is being written: reading 3 of 12 orders.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "2025" })).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    await waitFor(() => expect(toastStatus()).toHaveTextContent("Version 2 of this note is ready."));
    await waitFor(() => expect(screen.queryByText(/Version 2 is being written/)).toBeNull());
    expect(api.calls.some((c) => c.path === `${BASE}?version=2`)).toBe(true);
    expect(screen.getByText("Version 2 of 2")).toBeInTheDocument();
  });
});

describe("note head (decision 10)", () => {
  it("the strip first with the server's label and the note's line; the facts; the chips; the count; the notices", async () => {
    await openNote();
    const strip = document.querySelector("[data-ui='ai-label-strip']") as HTMLElement;
    expect(within(strip).getByText(LABEL)).toBeInTheDocument();
    expect(within(strip).getByText(STRIP_LINE)).toBeInTheDocument();
    const head = document.querySelector("[data-ui='precedent-head']") as HTMLElement;
    expect(head.firstElementChild).toBe(strip);
    expect(head.textContent).toMatch(/Written .*·Version 1 of 1·Model qwen3\.5:4b/);
    const chips = within(head).getByRole("list", { name: "Filters of This Note" });
    expect(within(chips).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Judgment", "Final Order", "Substantive Orders Only", "Allowed"]);
    expect(within(head).getByText("5 Orders Read: 2 written up, 1 found not to decide this issue, 1 withheld by the checks, 1 could not be written up.")).toBeInTheDocument();
    expect(within(head).getByText("Some orders have changed since this note was written. The changed ones are marked; Write Again reads them afresh.")).toBeInTheDocument();
  });

  it("words only, stopped early", async () => {
    await openNote(pageRoutes(view({}, { retrieval: { kind: "words_only" }, cut_short: true, stop_reason: "wall_limit", progress: { done: 5, planned: 12 } })));
    expect(screen.getByText(/Found by words only this time/)).toBeInTheDocument();
    expect(screen.getByText("Stopped after 5 of 12 orders: the time allowed for one note ran out. Write Again reads them all afresh.")).toBeInTheDocument();
  });

  it("every kind of the server's heading lines has its counterpart on the screen", async () => {
    // the server's kinds: the label, the issue, the filters, the model and date, the count, no match, stopped, changed
    const lines = {
      label: LABEL,
      issue: ISSUE,
      filters: "Substantive",
      model: "qwen3.5:4b",
      count: "Orders Read:",
      stopped: "Stopped after",
      changed: "Some orders have changed since this note was written.",
    };
    const out = await openNote(pageRoutes(view({}, { cut_short: true, stop_reason: "interrupted" })));
    for (const words of Object.values(lines)) expect(document.body.textContent).toContain(words);
    out.unmount();
    await openNote(pageRoutes(view({ groups: [] }, { state: "no_match" })));
    expect(screen.getByText("No Precedent Found")).toBeInTheDocument();
  });
});

describe("groups and contents (decision 11)", () => {
  it("years and outcome groups in the server's order, (Read by Rule), the contents links and anchors", async () => {
    await openNote(pageRoutes(view({ groups: [...view().groups, { year: null, outcomes: [{ outcome: null, label: "Outcome Not Read", entries: [entry(9)] }] }] })));
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["2024", "2025", "Date Not Known"]);
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
      "Allowed (Read by Rule)",
      "Allowed (Read by Rule)",
      "Dismissed (Read by Rule)",
      "Outcome Not Read (Read by Rule)",
    ]);
    const nav_ = screen.getByRole("navigation", { name: "Years in This Note" });
    expect(within(nav_).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["2024 (1)", "#year-2024"],
      ["2025 (2)", "#year-2025"],
      ["Date Not Known (1)", "#year-unknown"],
    ]);
    expect(document.getElementById("year-2025")).toBeInTheDocument();
    expect(document.getElementById("year-unknown")).toBeInTheDocument();
  });
});

describe("entry (decision 12)", () => {
  it("the heading from held data; the case link only with ref_no; Against the State; the server's heading not drawn", async () => {
    await openNote();
    const e1 = screen.getByRole("article", { name: "Precedent: WP(C)/1/2025" });
    expect(within(e1).getByRole("link", { name: "WP(C)/1/2025" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2025-000001");
    expect(within(e1).getByText("Against the State (Read by Rule)")).toBeInTheDocument();
    expect(e1.textContent).toMatch(/WP\(C\) · Judgment of .*2025 · Hon'ble Justice A/);
    expect(document.body.textContent).not.toContain("SERVER HEADING");
    const e2 = screen.getByRole("article", { name: "Precedent: WP(C)/2/2025" });
    expect(within(e2).queryByRole("link", { name: "WP(C)/2/2025" })).toBeNull();
    expect(within(e2).getByText("Court Record Only")).toBeInTheDocument();
  });

  it("the same-order line says orders with the case numbers; the fields; left-out and directions lines; empty reasoning left out", async () => {
    await openNote();
    const e1 = screen.getByRole("article", { name: "Precedent: WP(C)/1/2025" });
    expect(e1.textContent).toContain("The same order was also passed in 2 other orders: WP(C)/11/2025, WP(C)/12/2025");
    expect(within(e1).getByText("Holding")).toBeInTheDocument();
    expect(within(e1).getByText("Reasoning in Brief")).toBeInTheDocument();
    expect(within(e1).getByText("Directions to the State")).toBeInTheDocument();
    expect(within(e1).getByText("The model wrote no directions; the directions read by rule are listed below.")).toBeInTheDocument();
    const e3 = screen.getByRole("article", { name: "Precedent: WP(C)/3/2025" });
    expect(within(e3).queryByText("Reasoning in Brief")).toBeNull();
    expect(within(e3).getByText("Left out by ASLMS: not supported by the order's text.")).toBeInTheDocument();
  });

  it("a withheld entry: its line and rule facts, no fields; the rule facts with pages; the text-changed note", async () => {
    await openNote();
    const e2 = screen.getByRole("article", { name: "Precedent: WP(C)/2/2025" });
    expect(within(e2).getByText("No statement supported by the order was written. Open the order to read it.")).toBeInTheDocument();
    expect(within(e2).queryByText("Holding")).toBeNull();
    expect(within(e2).getByText("From the Order, Read by Rule")).toBeInTheDocument();
    const e1 = screen.getByRole("article", { name: "Precedent: WP(C)/1/2025" });
    expect(e1.textContent).toContain("Outcome: The writ petition is allowed. · Page 7");
    expect(e1.textContent).toContain("Regularise within three months. · Page 7");
    const e3 = screen.getByRole("article", { name: "Precedent: WP(C)/3/2025" });
    expect(within(e3).getByText("This order's text has changed since the note was written.")).toBeInTheDocument();
  });

  it("markers: buttons only for the entry's own citations; a quoted [12] stays text; the removal block", async () => {
    await openNote();
    const e1 = screen.getByRole("article", { name: "Precedent: WP(C)/1/2025" });
    expect(within(e1).getByRole("button", { name: "Source 1: WP(C)/1/2025, Page 3" })).toHaveTextContent("Page 3");
    expect(within(e1).getByRole("button", { name: "Source 2: WP(C)/1/2025, Pages 4 to 5" })).toHaveTextContent("Pages 4 to 5");
    expect(e1.textContent).toContain("See footnote [12].");
    const holding = within(e1).getByText("Holding").nextElementSibling as HTMLElement;
    expect(holding.textContent).not.toContain("[Removed by ASLMS");
    const block = within(e1).getByRole("note");
    expect(within(block).getByText("ASLMS Removed 2 Sentences")).toBeInTheDocument();
    expect(within(block).getByText(`Holding: ${REMOVED}`)).toBeInTheDocument();
    expect(within(block).getByText("These checks cannot catch a wrong reading of correctly quoted text: check the sources.")).toBeInTheDocument();
    const e3 = screen.getByRole("article", { name: "Precedent: WP(C)/3/2025" });
    expect(within(e3).getByRole("button", { name: "Source 3: WP(C)/3/2025, Page 2, Text Has Changed" })).toBeInTheDocument();
  });
});

describe("source dialog (decisions 13 and 14)", () => {
  it("own case: the facts, the passage read once with the version and k, Open the Order and Open the Case", async () => {
    const { api } = await openNote(pageRoutes(view(), { [`GET ${BASE}/versions/1/citations/1/passage`]: PASSAGE }));
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Source 1: WP(C)/1/2025, Page 3" }));
    const d = await screen.findByRole("dialog", { name: "Source 1: WP(C)/1/2025" });
    expect(d.textContent).toMatch(/KindJudgment/);
    expect(d.textContent).toMatch(/Order Dated12\sMar\s2025/);
    expect(await within(d).findByText("The Passage This Sentence Cites")).toBeInTheDocument();
    expect(d.querySelector("mark")).not.toBeNull();
    expect(within(d).getByRole("link", { name: "Open the Order" })).toHaveAttribute(
      "href",
      "/api/backend/cases/ASLMS-GHC-CASE-2025-000001/orders/o-1/file?disposition=inline#page=3",
    );
    expect(within(d).getByRole("link", { name: "Open the Case" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2025-000001");
    await user.click(within(d).getAllByRole("button", { name: "Close" }).at(-1)!);
    await user.click(screen.getByRole("button", { name: "Source 1: WP(C)/1/2025, Page 3" }));
    await screen.findByRole("dialog", { name: "Source 1: WP(C)/1/2025" });
    expect(api.calls.filter((c) => c.path.endsWith("/citations/1/passage"))).toHaveLength(1);
  });

  it("another department's case: View the Court Record with the version's id; text changed in place of the page; a 404 line", async () => {
    const other = view({
      citations: [...view().citations, { k: 4, seq: 2, n: 1, order_id: "o-2", document_id: "d-2", case_no: "WP(C)/2/2025", order_date: "2025-06-01", form: "final", page: 2, page_to: null, src: null, quotes: [], text_changed: false }],
    });
    other.groups[1]!.outcomes[1]!.entries = [{ ...E2, state: "written", holding: "Dismissed [4].", withheld_line: null }];
    const { api } = await openNote(pageRoutes(other, { [`GET ${BASE}/versions/1/citations/4/passage`]: json(404, { detail: { code: "not_found", message: "x" } }) }));
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Source 4: WP(C)/2/2025, Page 2" }));
    const d = await screen.findByRole("dialog", { name: "Source 4: WP(C)/2/2025" });
    expect(await within(d).findByText("The passage cannot be shown for this source.")).toBeInTheDocument();
    expect(within(d).getByRole("link", { name: "View the Court Record" })).toHaveAttribute("href", `/assistant/orders/o-2?precedent_version=${VID}`);
    expect(within(d).queryByRole("link", { name: "Open the Order" })).toBeNull();
    await user.click(within(d).getAllByRole("button", { name: "Close" }).at(-1)!);
    await user.click(screen.getByRole("button", { name: "Source 3: WP(C)/3/2025, Page 2, Text Has Changed" }));
    const d3 = await screen.findByRole("dialog", { name: "Source 3: WP(C)/3/2025" });
    expect(within(d3).getByText("Text Has Changed")).toBeInTheDocument();
    expect(api.calls.some((c) => c.path.endsWith("/citations/3/passage"))).toBe(false);
  });

  it("without documents.view an own case opens the court record", async () => {
    await openNote(pageRoutes(), null, ["cases.view_scope", "assistant.use"]);
    const e1 = screen.getByRole("article", { name: "Precedent: WP(C)/1/2025" });
    expect(within(e1).getByRole("link", { name: "View the Court Record" })).toHaveAttribute("href", `/assistant/orders/o-1?precedent_version=${VID}`);
  });
});

describe("court record anchor (decision 14)", () => {
  it("one anchor at a time in the order m, search, similar_of, precedent_version", () => {
    expect(courtOrderAnchor({ precedentVersion: VID })).toEqual({ precedent_version: VID });
    expect(courtOrderAnchor({ similarOf: "c-1", precedentVersion: VID })).toEqual({ similar_of: "c-1" });
    expect(courtOrderAnchor({ messageId: "m-1", search: "s", precedentVersion: VID })).toEqual({ message: "m-1" });
  });

  it("the view and its file links carry precedent_version; no passage card", async () => {
    const api = browserApi({
      "GET /me": me(),
      "GET /assistant/court-orders/o-2": {
        order: { id: "o-2", order_no: "3", order_date: "2025-06-01", kind: "final", judge: null },
        case: { case_no_text: "WP(C)/2/2025", cnr: "ASHC010000022025", filing_no_text: null, court: null, bench: null, case_type: "WP(C)", year: 2025, status: "disposed", parties: [], advocates: [], acts: [], last_hearing_date: null, next_hearing_date: null, next_hearing: null },
        case_visible: false,
      },
    });
    renderWithClient(<CourtOrderView orderId="o-2" messageId={null} precedentVersion={VID} />);
    const open = await screen.findByRole("link", { name: "Open the Order" });
    expect(open.getAttribute("href")).toContain(`precedent_version=${VID}`);
    expect(api.calls.find((c) => c.path.startsWith("/assistant/court-orders/o-2"))!.path).toContain(`precedent_version=${VID}`);
    expect(screen.queryByText("The Cited Passage")).toBeNull();
  });
});

describe("left out (decision 15)", () => {
  it("closed by default; the server's reason as written in seq order; no open link", async () => {
    const user = userEvent.setup();
    await openNote();
    const button = screen.getByRole("button", { name: "Read and Left Out (2)" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    await user.click(button);
    const table = expectDataTable(await screen.findByRole("table", { name: "Orders Read and Left Out" }));
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.querySelector("th, td")!.textContent)).toEqual(["WP(C)/4/2025", "WP(C)/5/2025"]);
    expect(within(table).getByText("The order was read and found not to decide this issue (the model's reading).")).toBeInTheDocument();
    expect(within(table).queryByRole("link")).toBeNull();
  });
});

describe("write again (decision 16)", { timeout: 20_000 }, () => {
  it("offered only when the version shown has ended and none is in progress; the status read when it opens", async () => {
    let statusReads = 0;
    const { api } = await openNote(
      pageRoutes(view(), {
        "GET /assistant/status": () => {
          statusReads += 1;
          return status(precedent({ queue: 1 }));
        },
        [`POST ${BASE}/versions`]: json(202, { note: { id: ID }, version: { version: 2, state: "queued", position: 1 } }),
      }),
    );
    expect(statusReads).toBe(0);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Write Again" }));
    const d = await screen.findByRole("dialog", { name: "Write This Note Again?" });
    await waitFor(() => expect(statusReads).toBe(1));
    expect(await within(d).findByText("You can ask for 7 more precedent notes today.")).toBeInTheDocument();
    expect(within(d).getByText("1 note is waiting to be written; yours will follow it.")).toBeInTheDocument();
    await user.click(within(d).getByRole("button", { name: "Write Again" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path === `${BASE}/versions`)).toBe(true));
  });

  it("not offered while a version is in progress; a refusal in words", async () => {
    const busy = await openNote(pageRoutes(view({ versions: [{ version: 2, state: "queued", finished_at: null }, ...view().versions] })));
    expect(screen.queryByRole("button", { name: "Write Again" })).toBeNull();
    busy.unmount();
    await openNote(
      pageRoutes(view(), {
        "GET /assistant/status": status(),
        [`POST ${BASE}/versions`]: json(503, { detail: { code: "precedent_busy", message: "x", retry_after: 60 } }),
      }),
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Write Again" }));
    const d = await screen.findByRole("dialog", { name: "Write This Note Again?" });
    await within(d).findByText("You can ask for 7 more precedent notes today.");
    await user.click(within(d).getByRole("button", { name: "Write Again" }));
    expect(await within(d).findByText("Many notes are being written now. Try again in a few minutes.")).toBeInTheDocument();
  });
});

describe("versions (decision 16)", () => {
  it("the modal's table, Read sets ?version=; an older version's notice and Back to the Latest Version", async () => {
    const two = view({
      versions: [
        { version: 2, state: "written", finished_at: "2026-12-16T10:00:00Z" },
        { version: 1, state: "written", finished_at: "2026-12-15T10:00:00Z" },
      ],
      note: { ...view().note, last_version: 2 },
    }, { version: 2 });
    const out = await openNote(pageRoutes(two));
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Versions (2)" }));
    const modal = await screen.findByRole("dialog", { name: "Versions of This Note" });
    const table = expectDataTable(within(modal).getByRole("table", { name: "Versions" }));
    expect(within(table).getAllByText("Written")).toHaveLength(2);
    expect(within(table).getByText("Shown")).toBeInTheDocument();
    await user.click(within(table).getByRole("button", { name: "Read Version 1" }));
    expect(nav.push).toHaveBeenCalledWith(`${BASE}?version=1`);
    out.unmount();
    await openNote(pageRoutes(two, { [`GET ${BASE}?version=1`]: view({ versions: two.versions, note: two.note }) }), "1");
    expect(screen.getByText("You are reading version 1 of 2. It is not the latest.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to the Latest Version" })).toHaveAttribute("href", BASE);
  });
});

describe("copy to note (decision 17)", { timeout: 20_000 }, () => {
  const SEARCH = {
    total: 1,
    total_capped: false,
    items: [
      {
        case: { id: "c-9", ref_no: "ASLMS-GHC-CASE-2025-000009", case_no_text: "WP(C)/9/2025", petitioner_summary: "A", respondent_summary: "State" },
        visible: true,
        claimable: false,
        in_pool: false,
        owner_office_code: "EDU",
        dossier_status: "fetched",
        match: null,
      },
    ],
  };
  const CODES = {
    note_kinds: [{ code: "general", label: "General", selectable: true }],
    pending_actions: [],
    stages: [],
    response_modes: [],
    custody_reasons: [],
    limits: { note_max_chars: 20000, attachments_max_files: 5 },
  };

  it("hidden without a case-reader function and for a version not written", async () => {
    const a = await openNote(pageRoutes(), null, ["documents.view", "assistant.use"]);
    expect(screen.queryByRole("button", { name: "Copy to Note" })).toBeNull();
    a.unmount();
    const b = await openNote(pageRoutes(view({ groups: [] }, { state: "no_match" })));
    expect(screen.queryByRole("button", { name: "Copy to Note" })).toBeNull();
    b.unmount();
    const { container } = await openNote();
    expect(primaryActions(container)).toEqual(["Copy to Note"]);
  });

  it("the search with visible_only, 3 characters at least, the results; Continue reads note_mode; null says so", async () => {
    const { api } = await openNote(
      pageRoutes(view(), {
        "GET /cases/search": SEARCH,
        "GET /workflow/codes": CODES,
        "GET /cases/ASLMS-GHC-CASE-2025-000009": { id: "c-9", ref_no: "ASLMS-GHC-CASE-2025-000009", identity: { case_no_text: "WP(C)/9/2025" }, workflow: { note_mode: null } },
      }),
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Copy to Note" }));
    const d = await screen.findByRole("dialog", { name: "Copy This Note to a Case" });
    const search = within(d).getByRole("button", { name: "Search" });
    await user.type(within(d).getByRole("textbox", { name: "Find the Case" }), "wp");
    expect(search).toBeDisabled();
    await user.type(within(d).getByRole("textbox", { name: "Find the Case" }), "(c)");
    await user.click(search);
    await user.click(await within(d).findByLabelText(/WP\(C\)\/9\/2025/));
    const call = api.calls.find((c) => c.path.startsWith("/cases/search"))!;
    expect(call.path).toContain("visible_only=true");
    expect(call.path).toContain("limit=10");
    await user.click(within(d).getByRole("button", { name: "Continue" }));
    expect(await within(d).findByText("You cannot write a note on this case.")).toBeInTheDocument();
  });

  it("no results: the line", async () => {
    await openNote(pageRoutes(view(), { "GET /cases/search": { total: 0, total_capped: false, items: [] }, "GET /workflow/codes": CODES }));
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Copy to Note" }));
    const d = await screen.findByRole("dialog", { name: "Copy This Note to a Case" });
    // the hint is under the row (so Search lines up with the box) and still describes the field
    expect(within(d).getByRole("textbox", { name: "Find the Case" })).toHaveAccessibleDescription(
      "A case number, a CNR or words from the parties. Only cases you can open are listed.",
    );
    await user.type(within(d).getByRole("textbox", { name: "Find the Case" }), "nothing{Enter}");
    expect(await within(d).findByText("No case you can open matches these words.")).toBeInTheDocument();
  });

  it("the note dialog: the full copy within the limit, the brief copy with its warning above it, no visibility preset", async () => {
    for (const [max, body, warning] of [
      [20000, view().copy_text, null],
      [60, view().copy_text_brief, "The full note is longer than a case note may be. This brief copy leaves out the reasoning of each order."],
    ] as const) {
      const out = await openNote(
        pageRoutes(view(), {
          "GET /cases/search": SEARCH,
          "GET /workflow/codes": { ...CODES, limits: { note_max_chars: max, attachments_max_files: 5 } },
          "GET /cases/ASLMS-GHC-CASE-2025-000009": { id: "c-9", ref_no: "ASLMS-GHC-CASE-2025-000009", identity: { case_no_text: "WP(C)/9/2025" }, workflow: { note_mode: "permanent" } },
          "GET /cases/ASLMS-GHC-CASE-2025-000009/documents/linkable": { items: [] },
          "GET /documents/types": { items: [], upload: null },
        }),
      );
      const user = userEvent.setup();
      await user.click(screen.getByRole("button", { name: "Copy to Note" }));
      const d = await screen.findByRole("dialog", { name: "Copy This Note to a Case" });
      await user.type(within(d).getByRole("textbox", { name: "Find the Case" }), "wp(c){Enter}");
      await user.click(await within(d).findByLabelText(/WP\(C\)\/9\/2025/));
      await user.click(within(d).getByRole("button", { name: "Continue" }));
      const note = await screen.findByRole("dialog", { name: /Note/ });
      const box = (await within(note).findAllByRole("textbox"))[0] as HTMLTextAreaElement;
      await waitFor(() => expect(box.value).toBe(body));
      if (warning) expect(within(note).getByText(warning)).toBeInTheDocument();
      else expect(within(note).queryByText(/brief copy/)).toBeNull();
      expect(within(note).queryByRole("radio", { checked: true })).toBeNull();
      out.unmount();
    }
  });
});

describe("privacy (decision 2)", () => {
  it("the tab's title is fixed and the issue is never in the breadcrumb", () => {
    expect(metadata.title).toBe("Precedent Note");
    expect(crumbLabel(`/assistant/precedent-notes/${ID}`)).toBe("Precedent Note");
  });

  it("the issue shows on the page as its subtitle only", async () => {
    await openNote();
    expect(screen.getByRole("heading", { level: 1, name: "Precedent Note" })).toBeInTheDocument();
    expect(screen.getAllByText(ISSUE)).toHaveLength(1);
    expect(screen.getByText("Precedent notes are private to you and cannot be deleted.")).toBeInTheDocument();
  });
});

describe("routes (decision 9)", () => {
  it("/assistant/precedent-notes has no page of its own; the crumb names the note", () => {
    expect(CRUMBS_WITHOUT_PAGE).toContain("/assistant/precedent-notes");
    expect(crumbLabel("/assistant/precedent-notes")).toBe("Precedent Notes");
  });
});

describe("label strip line (decision 10)", () => {
  it("the summaries' fixed line without `line`; the note's own with it", () => {
    const a = renderWithClient(<LabelStrip label="L" />);
    expect(a.container.textContent).toContain("Written by the local model from the court's orders and case details only.");
    a.unmount();
    const b = renderWithClient(<LabelStrip label="L" line={STRIP_LINE} />);
    expect(b.container.textContent).toContain(STRIP_LINE);
  });
});

// ------------------------------------------------------------------------------------------------ Data Collection

function health(extra: Partial<PrecedentNotesHealth> = {}): PrecedentNotesHealth {
  return {
    enabled: true,
    queued: 1,
    writing: 1,
    versions_7d: { queued: 1, searching: 0, writing: 1, written: 6, no_match: 1, failed: 1 },
    cut_short_7d: { wall_limit: 2, interrupted: 1 },
    median_seconds: 128.4,
    median_entries: 11,
    entries_7d: { written: 50, withheld: 4, not_relevant: 12, failed: 2, stale: 1 },
    timed_out: [],
    ...extra,
  };
}

describe("data collection precedent notes (decision 18)", () => {
  it("hidden without a health-reader function", async () => {
    const api = browserApi({ "GET /me": makeMe(["cases.view_scope"]) });
    renderWithClient(<AiSearch />);
    await waitFor(() => expect(api.calls.some((c) => c.path === "/me")).toBe(true));
    expect(screen.queryByRole("heading", { name: "Precedent Notes" })).toBeNull();
    expect(api.calls.some((c) => c.path === "/admin/data-health")).toBe(false);
  });

  it("On with the counts and words, from the shared data-health query", async () => {
    const api = browserApi({ "GET /me": makeMe(["reports.state"]), "GET /admin/data-health": { as_of: "2026-12-17T10:00:00Z", precedent_notes: health() } });
    renderWithClient(<AiSearch />);
    const section = await screen.findByRole("region", { name: "Precedent Notes" });
    await within(section).findByText("On");
    // the card's status line and tiles; the counts and words under Show Details
    expect(section.textContent).toContain("1 Queued, 1 Writing");
    await userEvent.click(within(section).getByRole("button", { name: "Show Details" }));
    expect(section.textContent).toMatch(/Waiting1/);
    expect(section.textContent).toMatch(/Being Written1/);
    expect(section.textContent).toMatch(/Nothing Found1/);
    expect(section.textContent).toContain("2: the time allowed for one note ran out");
    expect(section.textContent).toContain("1: ASLMS was restarted");
    expect(section.textContent).toMatch(/Median Time Per Note128 s/);
    expect(section.textContent).toMatch(/Found Not to Decide the Issue12/);
    expect(section.textContent).not.toMatch(/no_match|wall_limit|not_relevant/);
    expect(api.calls.filter((c) => c.path === "/admin/data-health")).toHaveLength(1);
    // decision 28: the list of versions names no issue and links to no note
    const list = await screen.findByRole("region", { name: "Latest Precedent Notes" });
    expect(within(list).queryByRole("link")).toBeNull();
  });

  it("Off with its line; Not Known Right Now for each part that took too long, never 0", () => {
    renderWithClient(
      <PrecedentBody
        h={health({ enabled: false, timed_out: ["queue", "recent", "cut_short", "medians", "entries"], queued: null, writing: null, versions_7d: null, cut_short_7d: null, median_seconds: null, median_entries: null, entries_7d: null })}
      />,
    );
    expect(screen.getByText("Off")).toBeInTheDocument();
    expect(screen.getByText("Precedent notes are switched off: none is written, and saved notes stay readable.")).toBeInTheDocument();
    const body = document.querySelector("[data-ui='precedent-health']")!;
    expect(body.textContent).not.toMatch(/\b0\b/);
    expect(screen.getAllByText("Not Known Right Now").length).toBeGreaterThanOrEqual(15);
    expect(screen.getByText(/Some counts took too long/)).toBeInTheDocument();
  });
});
