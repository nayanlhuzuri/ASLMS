/**
 * The case page's search and order (design list-search, round 4): Parties and Advocates filtered in the browser with
 * no request; Hearings, Listings, Orders, Documents, Notes, the Timeline, the remarks panel and the Movement record
 * send the server's `q` (after the pause) and their order; Search Inside These Orders; the modal's Orders share it.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { OrderRows } from "@/components/claim/OrderRow";
import { CustodyTab } from "@/components/workflow/CustodyTab";
import type { CaseDetail, CustodyHistory, CustodyLeg, Permission } from "@/lib/api/types";
import { caseDetail as detail } from "@/test/caseDetail";
import { resetNav } from "@/test/nav";
import { browserApi, makeMe, renderWithClient, type BrowserCall } from "@/test/render";

import { Documents } from "./Documents";
import { Hearings } from "./Hearings";
import { Notes } from "./Notes";
import { Orders } from "./Orders";
import { Parties } from "./Parties";
import { RemarksPanel } from "./Remarks";
import { Timeline } from "./Timeline";

const REF = "ASLMS-GHC-CASE-2026-000001";
const BASE = `/cases/${REF}`;
const READ: Permission[] = ["cases.view_scope", "documents.view", "documents.download"];

beforeEach(() => resetNav(BASE));

function params(call: BrowserCall): URLSearchParams {
  return new URL(call.url, "http://x").searchParams;
}

function callsTo(calls: BrowserCall[], path: string): URLSearchParams[] {
  return calls.filter((c) => c.method === "GET" && c.path.split("?")[0] === path).map(params);
}

function hearing(i: number) {
  return {
    business_date: `2026-0${(i % 9) + 1}-10`,
    hearing_date: null,
    purpose: i === 3 ? "MOTION" : "ADMISSION",
    bench_text: null,
    judge_designation: null,
    causelist_type: null,
    next_date: null,
    business_text: null,
    short_order_text: null,
    case_number_text: null,
    source: "dossier",
  };
}

function order(i: number) {
  return {
    id: `o-${i}`,
    order_no: String(i),
    order_date: `2026-03-${String(i).padStart(2, "0")}`,
    kind: "interim",
    order_details: "ORDER",
    order_judge_name: null,
    date_judgement_pronounced: null,
    date_judgement_reserved: null,
    is_reportable: null,
    download_status: "not_available",
    document_id: null,
    text_status: null,
    page_count: null,
    next_date_status: null,
    next_date_found: null,
    next_date_rule: null,
    next_date_phrase: null,
    reading: null,
    reading_state: null,
    source: "napix",
    uploaded_by_office: null,
  };
}

describe("Parties and Advocates (in the browser)", () => {
  it("one field filters both tables at once, with the count and no request", async () => {
    const parties = Array.from({ length: 12 }, (_, i) => ({
      role: i < 6 ? "petitioner" : "respondent",
      party_no: (i % 6) + 1,
      name: i === 4 ? "ANIMA BORAH" : `PERSON ${i}`,
      address: null,
      is_current: true,
    }));
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}/parties`]: {
        parties,
        advocates: [{ name_as_listed: "SC, EDU", side: "respondent", counsel_code: "SC,EDU", bar_reg_no: null, is_current: true }],
      },
    });
    renderWithClient(<Parties caseRef={REF} />);
    const field = await screen.findByRole("searchbox", { name: "Search Parties and Advocates" });
    expect(screen.getByText("13 names")).toBeInTheDocument();
    await userEvent.type(field, "borah");
    await waitFor(() => expect(screen.getByText("1 of 13 names")).toBeInTheDocument());
    const table = screen.getByRole("table", { name: "Parties" });
    expect(within(table).getByText("ANIMA BORAH")).toBeInTheDocument();
    expect(within(table).queryByText("PERSON 0")).toBeNull();
    await userEvent.clear(field);
    await userEvent.type(field, "sc,edu");
    await waitFor(() => expect(screen.getByText("1 of 13 names")).toBeInTheDocument());
    expect(within(screen.getByRole("table", { name: "Advocates" })).getByText("SC, EDU")).toBeInTheDocument();
    await userEvent.clear(field);
    await userEvent.type(field, "nobody here");
    expect(await screen.findByText("No matches for “nobody here”.")).toBeInTheDocument();
    // the no-match state's own Clear Search (the field has one too)
    await userEvent.click(screen.getAllByRole("button", { name: "Clear Search" }).at(-1)!);
    expect(await screen.findByText("13 names")).toBeInTheDocument();
    expect(callsTo(api.calls, `${BASE}/parties`)).toHaveLength(1);
  });

  it("a short list shows no search box", async () => {
    browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}/parties`]: { parties: [{ role: "petitioner", party_no: 1, name: "RAM", address: null, is_current: true }], advocates: [] },
    });
    renderWithClient(<Parties caseRef={REF} />);
    expect(await screen.findByText("RAM")).toBeInTheDocument();
    expect(screen.queryByRole("searchbox")).toBeNull();
  });
});

describe("Hearings and Listings", () => {
  it("send q after the pause and the date's direction from the header", async () => {
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}/hearings`]: (call: BrowserCall) =>
        params(call).get("q") === "motion"
          ? { items: [hearing(3)], total: 1, total_all: 12 }
          : { items: Array.from({ length: 12 }, (_, i) => hearing(i)), total: 12, total_all: null },
      [`GET ${BASE}/listings`]: { items: [], total: 0, total_all: null },
      [`GET ${BASE}/next-dates`]: { items: [], current: null },
    });
    renderWithClient(<Hearings caseRef={REF} />);
    const field = await screen.findByRole("searchbox", { name: "Search Hearings" });
    expect(screen.getByText("Order: Newest First")).toBeInTheDocument();
    await userEvent.type(field, "motion");
    expect(await screen.findByText("1 of 12 hearings")).toBeInTheDocument();
    expect(callsTo(api.calls, `${BASE}/hearings`).some((p) => p.get("q") === "motion")).toBe(true);
    expect(callsTo(api.calls, `${BASE}/hearings`).some((p) => p.get("q") === "m")).toBe(false);
    const table = screen.getByRole("table", { name: "Hearings" });
    await userEvent.click(within(table).getByRole("button", { name: /^Date/ }));
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/hearings`).at(-1)?.get("dir")).toBe("asc"));
    expect(callsTo(api.calls, `${BASE}/hearings`).at(-1)?.get("offset")).toBe("0");
    expect(callsTo(api.calls, `${BASE}/hearings`).every((p) => !p.has("sort"))).toBe(true);
    expect(document.querySelector("[data-ui=order-line]")).toHaveTextContent("Sorted by Date, Oldest First");
  });

  it("a search with nothing found shows the no-match state with Clear Search", async () => {
    browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}/hearings`]: { items: [], total: 0, total_all: null },
      [`GET ${BASE}/listings`]: (call: BrowserCall) =>
        params(call).get("q") ? { items: [], total: 0, total_all: 14 } : { items: [], total: 14, total_all: null },
      [`GET ${BASE}/next-dates`]: { items: [], current: null },
    });
    renderWithClient(<Hearings caseRef={REF} />);
    const field = await screen.findByRole("searchbox", { name: "Search Listings" });
    await userEvent.type(field, "zz{Enter}");
    expect(await screen.findByText("No matches for “zz”.")).toBeInTheDocument();
  });
});

describe("Orders", () => {
  it("Sort By shows at every width, sends sort and dir, q after the pause, and links the content search", async () => {
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}`]: detail(),
      [`GET ${BASE}/orders`]: { items: Array.from({ length: 12 }, (_, i) => order(i + 1)), total: 12, total_all: null },
    });
    renderWithClient(<Orders caseRef={REF} />);
    const sortBy = await screen.findByRole("combobox", { name: "Sort By" });
    expect(within(sortBy).getByRole("option", { name: "Default (Newest First)" })).toBeInTheDocument();
    await userEvent.selectOptions(sortBy, "order_no");
    await waitFor(() => {
      const last = callsTo(api.calls, `${BASE}/orders`).at(-1)!;
      expect([last.get("sort"), last.get("dir")]).toEqual(["order_no", "desc"]);
    });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search Orders" }), "judgement");
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/orders`).at(-1)?.get("q")).toBe("judgement"));
    expect(screen.getByRole("link", { name: "Search Inside These Orders" })).toHaveAttribute(
      "href",
      `/search?tab=text&case=${REF}&group=court_record`,
    );
  });

  it("the modal's Orders send the same search", async () => {
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}/orders`]: { items: Array.from({ length: 11 }, (_, i) => order(i + 1)), total: 11, total_all: null },
    });
    renderWithClient(<OrderRows caseRef={REF} />);
    await userEvent.type(await screen.findByRole("searchbox", { name: "Search Orders" }), "victor{Enter}");
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/orders`).at(-1)?.get("q")).toBe("victor"));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Sort By" }), "date");
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/orders`).at(-1)?.get("sort")).toBe("date"));
  });
});

describe("Documents", () => {
  it("one search and one order for the three groups; Sort By offers Uploaded On", async () => {
    const doc = (id: string, group: string) => ({
      id,
      ref_no: `DOC/${id}`,
      kind: "upload",
      doc_type: "petition",
      doc_type_label: "Petition",
      doc_group: group,
      doc_date: "2026-01-03",
      description: `Document ${id}`,
      original_filename: `${id}.pdf`,
      mime: "application/pdf",
      size_bytes: 1000,
      visibility: "case_scope",
      office: null,
      uploaded_by: null,
      uploaded_at: "2026-01-03T10:00:00Z",
      virus_scan_status: "clean",
      text_status: "extracted",
      page_count: 1,
      text_extracted_at: null,
      sourcetrace_status: "pending",
      sourcetrace_ingested_at: null,
      assistant_available: false,
      archived_at: null,
      archive_reason: null,
      order: null,
      can_manage: false,
    });
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}`]: detail({ workflow: { ...detail().workflow, upload: false } } as Partial<CaseDetail>),
      [`GET ${BASE}/documents`]: (call: BrowserCall) => {
        const p = params(call);
        const group = p.get("group")!;
        if (group !== "court_filing") return { items: [], total: 0, total_all: p.get("q") ? 0 : null };
        const items = Array.from({ length: 11 }, (_, i) => doc(`d${i}`, group));
        return p.get("q") ? { items: items.slice(0, 1), total: 1, total_all: 11 } : { items, total: 11, total_all: null };
      },
    });
    renderWithClient(<Documents caseRef={REF} />);
    const sortBy = await screen.findByRole("combobox", { name: "Sort By" });
    expect(within(sortBy).getByRole("option", { name: "Uploaded On" })).toBeInTheDocument();
    await userEvent.selectOptions(sortBy, "uploaded");
    await waitFor(() => {
      const last = callsTo(api.calls, `${BASE}/documents`).slice(-3);
      expect(last.every((p) => p.get("sort") === "uploaded" && p.get("dir") === "desc")).toBe(true);
    });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search Documents" }), "petition");
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/documents`).filter((p) => p.get("q") === "petition")).toHaveLength(3));
    expect(await screen.findAllByText("1 of 11 documents")).not.toHaveLength(0);
    expect(screen.getByRole("checkbox", { name: "Show Archived" })).toBeInTheDocument();
  });
});

describe("Notes", () => {
  it("a word from a note shows that note and 1 of n notes; Newest First sends dir=desc", async () => {
    const note = (seq: number) => ({
      id: `n-${seq}`,
      ref_no: `ASLMS/EDU/NOTE/2026/0000${seq}`,
      seq_no: seq,
      kind: "general",
      kind_label: "General",
      body: seq === 4 ? "kilo body" : `Body ${seq}`,
      visibility: "case_scope",
      author: { name: "Edu Admin", designation: null, office_code: "EDU", role: "dept_admin" },
      created_at: "2026-10-01T10:00:00Z",
      drafted_at: null,
      custody_leg_seq_no: null,
      supersedes: null,
      superseded_by: null,
      can_correct: false,
      attachments: [],
    });
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}`]: detail({ workflow: { ...detail().workflow, note_mode: null } } as Partial<CaseDetail>),
      [`GET ${BASE}/notes`]: (call: BrowserCall) =>
        params(call).get("q") === "kilo"
          ? { items: [note(4)], total: 1, total_all: 12 }
          : { items: Array.from({ length: 12 }, (_, i) => note(i + 1)), total: 12, total_all: null },
    });
    renderWithClient(<Notes caseRef={REF} />);
    await userEvent.type(await screen.findByRole("searchbox", { name: "Search Notes" }), "kilo");
    expect(await screen.findByText("1 of 12 notes")).toBeInTheDocument();
    expect(screen.getByText("kilo body")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Sort By" }), "written");
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/notes`).at(-1)?.get("dir")).toBe("desc"));
    expect(screen.getByText("Sorted by Date Written, Newest First")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Hide Corrected Notes" })).toBeInTheDocument();
  });
});

describe("Timeline", () => {
  it("sends q and offers no order", async () => {
    const event = (i: number) => ({ type: "case_updated", label: "Case Updated", icon_key: null, occurred_at: "2026-10-01T10:00:00Z", actor_name: null, payload: { i } });
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}/timeline`]: { items: Array.from({ length: 12 }, (_, i) => event(i)), total: 12, total_all: null },
    });
    renderWithClient(<Timeline caseRef={REF} />);
    await userEvent.type(await screen.findByRole("searchbox", { name: "Search the Timeline" }), "updated{Enter}");
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/timeline`).at(-1)?.get("q")).toBe("updated"));
    expect(screen.queryByRole("combobox", { name: "Sort By" })).toBeNull();
    expect(screen.queryByText(/^Order:/)).toBeNull();
  });
});

function leg(seq: number): CustodyLeg {
  return {
    seq_no: seq,
    holder_office: { code: "EDU-DSE", name: "Secondary Education" },
    holder_user: { id: `u-${seq}`, full_name: `Officer ${seq}` },
    holder_designation: "Section Officer",
    reason: "sent",
    reason_label: "Sent",
    pending_action: "examine",
    pending_action_label: "Examine",
    due_date: null,
    remark: null,
    started_at: "2026-10-20T10:00:00Z",
    actor_name: "Edu Head",
    actor_designation: null,
    actor_office_code: "EDU",
  } as CustodyLeg;
}

function history(n: number): CustodyHistory {
  return { card: null, legs: Array.from({ length: n }, (_, i) => leg(n - i)), total: n, total_all: null, remarks_shown: true };
}

describe("the remarks panel and the Movement record", () => {
  it("Remarks: a new direction starts the list again through `order`, and q is sent", async () => {
    const api = browserApi({ "GET /me": makeMe(["cases.view_scope"]), [`GET ${BASE}/custody`]: history(12) });
    renderWithClient(<RemarksPanel caseRef={REF} c={{ counts: { notes: 0 } } as unknown as CaseDetail} open onClose={() => {}} />);
    const panel = await screen.findByRole("dialog", { name: "Remarks and Notes" });
    await userEvent.selectOptions(await within(panel).findByRole("combobox", { name: "Sort By" }), "sent");
    await waitFor(() => {
      const last = callsTo(api.calls, `${BASE}/custody`).at(-1)!;
      expect([last.get("order"), last.get("offset")]).toEqual(["asc", "0"]);
    });
    await userEvent.type(within(panel).getByRole("searchbox", { name: "Search Remarks" }), "officer 3{Enter}");
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/custody`).at(-1)?.get("q")).toBe("officer 3"));
  });

  it("Movement: the Started header asks for Oldest First through `order`", async () => {
    const c = detail();
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}`]: c,
      [`GET ${BASE}/custody`]: history(12),
      [`GET ${BASE}/stages`]: { current: null, history: [], gaps: [] },
      "GET /workflow/codes": { note_kinds: [], pending_actions: [], stages: [], response_modes: [], custody_reasons: [], limits: {} },
    });
    renderWithClient(<CustodyTab caseRef={REF} />);
    const table = await screen.findByRole("table", { name: "Movement Record" });
    expect(callsTo(api.calls, `${BASE}/custody`).at(-1)?.get("order")).toBe("desc");
    await userEvent.click(within(table).getByRole("button", { name: /Started/ }));
    await waitFor(() => expect(callsTo(api.calls, `${BASE}/custody`).at(-1)?.get("order")).toBe("asc"));
    expect(screen.getByRole("searchbox", { name: "Search Movements" })).toBeInTheDocument();
  });
});

describe("Search Inside These Orders", () => {
  it("the content search sends the case and says it covers that case only", async () => {
    const { TextSearch } = await import("@/components/search/TextSearch");
    resetNav("/search");
    const api = browserApi({
      "GET /me": makeMe(READ),
      [`GET ${BASE}`]: detail(),
      "GET /documents/types": { items: [] },
      "GET /documents/search": { items: [], total: 0 },
    });
    renderWithClient(<TextSearch params={{ tab: "text", case: REF, group: "court_record", q: "foxtrot" }} />);
    expect(await screen.findByText(/^Searching inside the documents of/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Search All Documents" })).toBeInTheDocument();
    await waitFor(() => expect(callsTo(api.calls, "/documents/search").at(-1)?.get("case")).toBe(REF));
    expect(callsTo(api.calls, "/documents/search").at(-1)?.get("group")).toBe("court_record");
  });
});
