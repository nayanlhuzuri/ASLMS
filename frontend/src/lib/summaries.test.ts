/**
 * Design similar-and-summaries-portal, "Tests" (frontend, pure): the request rule of the AI Summary tab and of the order
 * block (decisions 4 and 10), the poll rule, the citation words and names (decision 7), the item index shared with the
 * backend unit test `test_summary_passage_ref_is_item_index_in_parts_order`, the removal count read only from the
 * server's exact line, the reasons an order was left out, the writer's badge thresholds (decision 21), the chosen-cases
 * store (decision 20) and the `cases` filter of All Court Orders (decision 19).
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { AiSummary } from "./api/types";
import { formatDate } from "./format";
import { CHOSEN_KEY, CHOSEN_MAX, chosenCasesHref, chosenNumbers, readCaseIds, readChosen, rememberChosen } from "./chosenCases";
import {
  addressHasFilters,
  filterChips,
  filtersBody,
  filtersCount,
  NO_FILTERS,
  readFilters,
  removeChip,
  storedFilters,
  writeFilters,
} from "./research";
import {
  citedPage,
  itemIndex,
  leftOutDate,
  leftOutReason,
  markerAria,
  markerWords,
  pollInterval,
  POLL_MS,
  removedCount,
  removedTotal,
  shouldRequest,
  writerTone,
  type SummaryCitation,
} from "./summaries";

const WRITTEN = "2026-12-10T09:30:00Z";
/** the date as the portal writes it (no-break spaces) */
const D = formatDate("2026-03-12");

function data(state: AiSummary["state"], request: AiSummary["request"] = null, written: string | null = WRITTEN): Pick<AiSummary, "state" | "request" | "summary"> {
  return {
    state,
    request,
    summary: written ? ({ written_at: written } as AiSummary["summary"]) : null,
  };
}

describe("summary request rule (decision 4: the AI Summary tab)", () => {
  it.each([
    ["none", true],
    ["out_of_date", true],
    ["refreshing", true],
    ["writing", true],
    ["paused", false],
    ["current", false],
    ["withheld", false],
  ] as const)("%s with no open request asks: %s", (state, asks) => {
    expect(shouldRequest(data(state), "case")).toBe(asks);
  });

  it("never with a waiting or running request", () => {
    expect(shouldRequest(data("none", { state: "waiting", created_at: WRITTEN }), "case")).toBe(false);
    expect(shouldRequest(data("refreshing", { state: "running", created_at: WRITTEN }), "case")).toBe(false);
  });

  it("never after a request that failed since the current version; a request older than the version starts afresh", () => {
    expect(shouldRequest(data("out_of_date", { state: "failed", created_at: "2026-12-11T00:00:00Z" }), "case")).toBe(false);
    expect(shouldRequest(data("none", { state: "failed", created_at: "2026-12-11T00:00:00Z" }, null), "case")).toBe(false);
    expect(shouldRequest(data("out_of_date", { state: "failed", created_at: "2026-12-01T00:00:00Z" }), "case")).toBe(true);
    expect(shouldRequest(data("out_of_date", { state: "done", created_at: "2026-12-11T00:00:00Z" }), "case")).toBe(true);
  });

  it("nothing before the summary is read", () => {
    expect(shouldRequest(undefined, "case")).toBe(false);
  });
});

describe("order block request rule (decision 10)", () => {
  it.each([
    ["none", true],
    ["out_of_date", true],
    ["writing", false],
    ["refreshing", false],
    ["current", false],
    ["paused", false],
    ["withheld", false],
  ] as const)("%s asks: %s", (state, asks) => {
    expect(shouldRequest(data(state), "order")).toBe(asks);
  });
});

describe("summary polling (decision 4)", () => {
  it("every 15 s for writing and refreshing; never otherwise", () => {
    expect(POLL_MS).toBe(15_000);
    expect(pollInterval({ state: "writing" })).toBe(15_000);
    expect(pollInterval({ state: "refreshing" })).toBe(15_000);
    for (const state of ["current", "none", "out_of_date", "withheld", "paused"] as const) expect(pollInterval({ state })).toBe(false);
    expect(pollInterval(undefined)).toBe(false);
  });
});

describe("markers become citation buttons (decision 7)", () => {
  const order: SummaryCitation = { label: "S2", kind: "court_order", order_date: "2026-03-12", page: 2 };
  it("a court order: the date and the item's own page, else the citation's page; the order summary: the page alone", () => {
    expect(markerWords(order, { refs: [{ label: "S2", page: 3 }] }, "case")).toBe(`${D}, Page 3`);
    expect(markerWords(order, { refs: [{ label: "S4", page: 9 }] }, "case")).toBe(`${D}, Page 2`);
    expect(markerWords(order, { refs: [] }, "order")).toBe("Page 2");
    expect(citedPage({ refs: [{ label: "S2", page: null }] }, order)).toBe(2);
  });

  it("the Case Details by name; the accessible name with Text Has Changed", () => {
    expect(markerWords({ label: "S1", kind: "case_details" }, {}, "case")).toBe("Case Details");
    expect(markerAria(order, `${D}, Page 2`)).toBe(`Source S2: ${D}, Page 2`);
    expect(markerAria({ ...order, text_changed: true }, `${D}, Page 2`)).toBe(`Source S2: ${D}, Page 2, Text Has Changed`);
  });
});

describe("item index (decision 7; the same table as the backend unit test)", () => {
  it("counts the items across the parts in the API's order", () => {
    const parts = [{ items: [{}, {}] }, { items: [{}, {}] }] as never[];
    expect([itemIndex(parts, 0, 0), itemIndex(parts, 0, 1), itemIndex(parts, 1, 0), itemIndex(parts, 1, 1)]).toEqual([0, 1, 2, 3]);
    expect(itemIndex([{ items: [] }, { items: [{}] }] as never[], 1, 0)).toBe(0);
  });
});

describe("removal block (decision 5)", () => {
  const LINE =
    "[Removed by ASLMS: 2 sentences whose quotes, dates, numbers, case numbers, names or outcomes were not found in the orders they cite.]";
  it("the count from the server's exact line; text that only resembles it is left alone", () => {
    expect(removedCount(LINE)).toBe(2);
    expect(removedCount(LINE.replace("2 sentences", "1 sentence"))).toBe(1);
    expect(removedCount(LINE.replace("orders", "records"))).toBeNull();
    expect(removedCount("[Removed by ASLMS: some sentences.]")).toBeNull();
    expect(removedCount(null)).toBeNull();
  });

  it("the history's sentences removed from `checks.removed`", () => {
    expect(removedTotal({ removed: { date: 1, name: 2 } })).toBe(3);
    expect(removedTotal({})).toBe(0);
  });
});

describe("left out (decision 5)", () => {
  it("the reasons in words; an unknown reason through Title Case; a missing date in words", () => {
    expect(leftOutReason("procedural_left_out")).toBe("A procedural order, left out to fit the rest");
    expect(leftOutReason("did_not_fit")).toBe("Did not fit in what the model can read at once");
    expect(leftOutReason("no_text")).toBe("No text could be read from the order");
    expect(leftOutReason("text_changed")).toBe("Its text changed and has not been read again yet");
    expect(leftOutReason("not_read_yet")).toBe("Its text has not been read yet");
    expect(leftOutReason("too_old_to_read")).toBe("Too Old to Read");
    expect(leftOutDate(null)).toBe("Date Not Known");
  });
});

describe("the writer's badge (decision 21)", () => {
  const asOf = "2026-12-15T10:00:00Z";
  it("ok under 2 minutes, warn under 10, down after that, none without a heartbeat", () => {
    expect(writerTone("2026-12-15T09:59:00Z", asOf)).toBe("success");
    expect(writerTone("2026-12-15T09:55:00Z", asOf)).toBe("warning");
    expect(writerTone("2026-12-15T09:40:00Z", asOf)).toBe("danger");
    expect(writerTone(null, asOf)).toBeNull();
  });
});

describe("chosen cases store (decision 20)", () => {
  beforeEach(() => window.sessionStorage.clear());
  afterEach(() => window.sessionStorage.clear());

  it("keeps court-public numbers only, at most 200 entries, the oldest dropped", () => {
    rememberChosen(Array.from({ length: CHOSEN_MAX + 5 }, (_, i) => ({ case_id: `id-${i}`, case_no: `WP(C)/${i}/2025`, year: 2025 })));
    const store = readChosen();
    expect(Object.keys(store)).toHaveLength(CHOSEN_MAX);
    expect(store["id-0"]).toBeUndefined();
    expect(store[`id-${CHOSEN_MAX + 4}`]).toEqual({ case_no: `WP(C)/${CHOSEN_MAX + 4}/2025`, year: 2025 });
    rememberChosen([{ case_id: "id-9", case_no: "WP(C)/9/2025", year: 2025, ...({ office: "EDU", parties: "X" } as object) }]);
    expect(JSON.parse(window.sessionStorage.getItem(CHOSEN_KEY)!)["id-9"]).toEqual({ case_no: "WP(C)/9/2025", year: 2025 });
  });

  it("names the cases it holds in order, none otherwise; a missing or broken store reads as empty", () => {
    rememberChosen([{ case_id: "a", case_no: "WP(C)/1/2025" }, { case_id: "b", case_no: "WA/2/2026" }]);
    expect(chosenNumbers(["b", "a", "zzz"])).toEqual(["WA/2/2026", "WP(C)/1/2025"]);
    expect(chosenNumbers(["zzz"])).toBeNull();
    window.sessionStorage.setItem(CHOSEN_KEY, "{not json");
    expect(readChosen()).toEqual({});
    expect(chosenNumbers(["a"])).toBeNull();
    window.sessionStorage.setItem(CHOSEN_KEY, JSON.stringify([1, 2]));
    expect(readChosen()).toEqual({});
  });
});

describe("cases filter (decision 19)", () => {
  const ids = Array.from({ length: 12 }, (_, i) => `0192a3b4-0000-7000-8000-${String(i).padStart(12, "0")}`);

  it("read only on tab=court-orders: non-UUIDs dropped, duplicates once, the first 10 kept", () => {
    const raw = ["junk", ids[0], ids[0], ...ids.slice(1)].join(",");
    expect(readCaseIds(raw)).toEqual(ids.slice(0, 10));
    expect(readFilters(new URLSearchParams({ tab: "court-orders", cases: raw })).cases).toEqual(ids.slice(0, 10));
    expect(readFilters(new URLSearchParams({ tab: "my-cases", cases: raw })).cases).toEqual([]);
    expect(readFilters({ cases: raw }).cases).toEqual([]);
  });

  it("written to the address, sent in the body, counted as one field; the hidden-filters notice covers it", () => {
    const f = { ...NO_FILTERS, cases: ids.slice(0, 3) };
    expect(writeFilters(f)).toEqual({ cases: ids.slice(0, 3).join(",") });
    expect(filtersBody(f)).toEqual({ cases: ids.slice(0, 3) });
    expect(filtersCount(f)).toBe(1);
    expect(filtersBody(NO_FILTERS)).toBeUndefined();
    expect(addressHasFilters(new URLSearchParams({ tab: "court-orders", cases: ids[0]! }))).toBe(true);
    expect(chosenCasesHref(ids)).toBe(`/assistant?tab=court-orders&cases=${encodeURIComponent(ids.slice(0, 10).join(","))}`);
  });

  it("one chip, with the numbers when the store holds them, removed with its key", () => {
    const f = { ...NO_FILTERS, cases: ids.slice(0, 2) };
    expect(filterChips(f)).toEqual([{ keys: ["cases"], label: "2 Chosen Cases" }]);
    expect(filterChips(f, undefined, () => ["WP(C)/1/2025", "WA/2/2026"])).toEqual([
      { keys: ["cases"], label: "2 Chosen Cases", list: ["WP(C)/1/2025", "WA/2/2026"] },
    ]);
    expect(filterChips({ ...f, cases: [ids[0]!] })[0]!.label).toBe("1 Chosen Case");
    expect(removeChip(f, ["cases"]).cases).toEqual([]);
  });

  it("a question's stored cases give its chip after a reload", () => {
    const stored = storedFilters({ cases: ids.slice(0, 4) });
    expect(stored?.cases).toEqual(ids.slice(0, 4));
    expect(filterChips(stored!)[0]!.label).toBe("4 Chosen Cases");
  });
});
