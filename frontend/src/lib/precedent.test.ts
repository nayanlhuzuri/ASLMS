/**
 * Design precedent-notes-portal, "Tests" (frontend, pure helpers): the filters body the note route takes, the chips
 * with the note's three differences, the markers, the count line, the removal lines, the copy text choice, the poll
 * rules and the words of a state, a stop reason and a failure.
 */
import { describe, expect, it } from "vitest";

import type { PrecedentCitation, PrecedentEntry, PrecedentNoteView } from "./api/types";
import {
  anyInProgress,
  contents,
  copyChoice,
  countLine,
  countParts,
  entryText,
  failedWords,
  listPollInterval,
  markerAria,
  markerWords,
  newerInProgress,
  noteMarkers,
  notePollInterval,
  progressWords,
  stateWords,
  stopWords,
  yearAnchor,
} from "./precedent";
import { NO_FILTERS, precedentChips, precedentFiltersBody, type ResearchFilters } from "./research";

const REMOVED =
  "[Removed by ASLMS: 2 sentences whose quotes, dates, numbers, case numbers, names or outcomes were not found in the records they cite.]";

function f(extra: Partial<ResearchFilters>): ResearchFilters {
  return { ...NO_FILTERS, ...extra };
}

function cite(k: number, seq: number, extra: Partial<PrecedentCitation> = {}): PrecedentCitation {
  return {
    k,
    seq,
    n: 1,
    order_id: `o-${seq}`,
    document_id: `d-${seq}`,
    case_no: `WP(C)/${seq}/2025`,
    order_date: "2025-03-12",
    form: "judgment",
    page: 3,
    page_to: null,
    src: [10, 40],
    quotes: [],
    text_changed: false,
    ...extra,
  };
}

function entry(seq: number, state: "written" | "withheld" = "written", extra: Partial<PrecedentEntry> = {}): PrecedentEntry {
  return {
    seq,
    state,
    heading: "ignored",
    case: { id: `c-${seq}`, ref_no: null, case_no: `WP(C)/${seq}/2025`, case_type: "WP(C)" },
    order: { id: `o-${seq}`, date: "2025-03-12", form: "judgment", judge: null, outcome: "allowed", outcome_label: "Allowed", against_state: false },
    same_order: { count: 0, case_nos: [] },
    holding: state === "written" ? `Held [${seq}].` : null,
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

describe("precedent filters body (decision 7)", () => {
  it.each([
    ["nothing set", f({}), undefined],
    ["substantive only is never sent", f({ substantive: true }), undefined],
    ["chosen cases are never sent", f({ cases: ["c-1"] }), undefined],
    ["forms in the panel's order", f({ forms: ["interim", "judgment"] }), { forms: ["judgment", "interim"] }],
    ["outcomes and against the State", f({ outcomes: ["dismissed"], againstState: true }), { outcomes: ["dismissed"], against_state: true }],
    ["cites collapsed, act", f({ cites: "  1994   Supp  ", act: "rti act" }), { cites: "1994 Supp", act: "rti act" }],
    ["one date", f({ dateMode: "date", from: "2025-01-02" }), { from: "2025-01-02", to: "2025-01-02" }],
    ["a range", f({ dateMode: "range", from: "2024-01-01", to: "2025-01-01" }), { from: "2024-01-01", to: "2025-01-01" }],
  ])("%s", (_name, filters, body) => {
    const out = precedentFiltersBody(filters);
    expect(out).toEqual(body);
    if (out) {
      expect(out).not.toHaveProperty("substantive_only");
      expect(out).not.toHaveProperty("cases");
    }
  });
});

describe("precedent chips (decision 7)", () => {
  it("the fixed Substantive chip and the default order kinds with their lines", () => {
    const { chips, notes } = precedentChips(f({}));
    expect(chips.map((c) => c.label)).toEqual(["Judgment", "Final Order", "Substantive Orders Only"]);
    expect(notes).toEqual([
      "A note always reads substantive orders only.",
      "Judgments and final orders unless you choose order kinds in Search Filters.",
    ]);
  });

  it("chosen order kinds replace the default; chosen cases give a line and no chip", () => {
    const { chips, notes } = precedentChips(f({ forms: ["interim"], substantive: true, cases: ["c-1", "c-2"], outcomes: ["allowed"] }));
    expect(chips.map((c) => c.label)).toEqual(["Interim Order", "Substantive Orders Only", "Allowed"]);
    expect(chips.some((c) => /Chosen/.test(c.label))).toBe(false);
    expect(notes).toContain("Chosen cases are not used: a note searches every court order.");
    expect(notes).not.toContain("Judgments and final orders unless you choose order kinds in Search Filters.");
  });
});

describe("markers (decision 13)", () => {
  it("[k] is a citation only when the note holds k for this entry; a quoted [12] stays text", () => {
    const cs = [cite(1, 1), cite(2, 1, { page: 4, page_to: 6 }), cite(3, 2)];
    const segs = noteMarkers("A [1] and [12] and [3] then [2].", 1, cs);
    expect(segs.filter((x) => x.citation).map((x) => x.citation!.k)).toEqual([1, 2]);
    expect(segs.map((x) => x.text).join("")).toBe("A [1] and [12] and [3] then [2].");
    expect(markerWords(cs[0]!)).toBe("Page 3");
    expect(markerWords(cs[1]!)).toBe("Pages 4 to 6");
    expect(markerAria(cs[0]!)).toBe("Source 1: WP(C)/1/2025, Page 3");
    expect(markerAria(cite(5, 1, { text_changed: true }))).toBe("Source 5: WP(C)/1/2025, Page 3, Text Has Changed");
  });
});

describe("count line (decision 10)", () => {
  it("only the parts above 0, with plurals", () => {
    const view = {
      groups: [{ year: 2025, outcomes: [{ outcome: "allowed", label: "Allowed", entries: [entry(1), entry(2), entry(3, "withheld")] }] }],
      left_out: [
        { seq: 4, state: "not_relevant" as const, case_no: null, order_id: "o-4", order_date: null, form: "final", reason: "x" },
        { seq: 5, state: "stale" as const, case_no: null, order_id: "o-5", order_date: null, form: "final", reason: "x" },
      ],
    };
    const parts = countParts(view);
    expect(parts).toMatchObject({ read: 5, written: 2, withheld: 1, not_relevant: 1, failed: 0, stale: 1 });
    expect(countLine(parts)).toBe(
      "5 Orders Read: 2 written up, 1 found not to decide this issue, 1 withheld by the checks, 1 changed since the search.",
    );
    expect(countLine(countParts({ groups: [{ year: 2025, outcomes: [{ outcome: null, label: "x", entries: [entry(1)] }] }], left_out: [] }))).toBe(
      "1 Order Read: 1 written up.",
    );
    expect(countLine(countParts({ groups: [], left_out: [] }))).toBeNull();
  });

  it("contents and anchors", () => {
    const view = {
      groups: [
        { year: 2024, outcomes: [{ outcome: "allowed", label: "Allowed", entries: [entry(1), entry(2)] }] },
        { year: null, outcomes: [{ outcome: null, label: "Outcome Not Read", entries: [entry(3)] }] },
      ],
    };
    expect(contents(view)).toEqual([
      { anchor: "year-2024", label: "2024", count: 2 },
      { anchor: "year-unknown", label: "Date Not Known", count: 1 },
    ]);
    expect(yearAnchor(2025)).toBe("year-2025");
  });
});

describe("removal lines (decision 12)", () => {
  it("the server's exact line is cut off each field; look-alike text is left alone", () => {
    const t = entryText({
      holding: `The petitioners succeed [1].\n${REMOVED}`,
      reasoning: "[Removed by ASLMS: something else.]",
      directions: `Release the dues [2].\n${REMOVED.replace("2 sentences", "1 sentence")}`,
    });
    expect(t.fields.holding).toBe("The petitioners succeed [1].");
    expect(t.fields.reasoning).toBe("[Removed by ASLMS: something else.]");
    expect(t.removed.map((r) => [r.field, r.count])).toEqual([
      ["holding", 2],
      ["directions", 1],
    ]);
    expect(t.total).toBe(3);
  });
});

describe("copy text choice (decision 17)", () => {
  it("the full copy within the limit; the brief with its warning above; the second warning when both are long", () => {
    const view = { copy_text: "Full copy text", copy_text_brief: "Brief" };
    expect(copyChoice(view, 100)).toEqual({ text: "Full copy text", warning: null });
    expect(copyChoice(view, 10)).toEqual({
      text: "Brief",
      warning: "The full note is longer than a case note may be. This brief copy leaves out the reasoning of each order.",
    });
    expect(copyChoice(view, 3).warning).toBe("Even the brief copy is longer than a case note may be. Shorten it before saving.");
  });
});

describe("states, polls and words (decisions 8 to 10)", () => {
  it("the short state words, never the code", () => {
    expect(["queued", "searching", "writing", "written", "no_match", "failed"].map(stateWords)).toEqual([
      "Waiting",
      "Finding the Orders",
      "Being Written",
      "Written",
      "Nothing Found",
      "Could Not Be Written",
    ]);
  });

  it("the list polls every 15 s only while an item is in progress; the note every 5 s while the version shown is", () => {
    expect(listPollInterval([{ state: "written" }, { state: "writing" }])).toBe(15_000);
    expect(listPollInterval([{ state: "written" }, { state: "failed" }])).toBe(false);
    const v = (state: string) => ({ version: { state } }) as unknown as PrecedentNoteView;
    expect(notePollInterval(v("queued"))).toBe(5_000);
    expect(notePollInterval(v("written"))).toBe(false);
  });

  it("a newer version in progress, and its words", () => {
    const view = {
      version: { version: 1, state: "written" },
      versions: [
        { version: 2, state: "writing", finished_at: null },
        { version: 1, state: "written", finished_at: "2026-12-10T10:00:00Z" },
      ],
    } as unknown as PrecedentNoteView;
    expect(newerInProgress(view)?.version).toBe(2);
    expect(anyInProgress(view)).toBe(true);
    expect(progressWords({ state: "writing", position: null, progress: { done: 4, planned: 12 } })).toBe("reading 4 of 12 orders");
    expect(progressWords({ state: "queued", position: 2, progress: { done: 0, planned: null } })).toBe("waiting, number 2 in the queue");
  });

  it("every failure family and stop reason in words; an unknown one as the general sentence", () => {
    expect(failedWords("model_unavailable")).toBe("The local model did not start, so nothing was written. You can write it again.");
    expect(failedWords("search")).toMatch(/^The search for court orders did not finish/);
    expect(failedWords("interrupted")).toMatch(/^ASLMS was restarted before anything was written\./);
    expect(failedWords("internal")).toBe("The note could not be written. You can write it again.");
    expect(failedWords("weird_code")).toBe("The note could not be written. You can write it again.");
    expect(stopWords("wall_limit")).toBe("the time allowed for one note ran out");
    expect(stopWords("interrupted")).toBe("ASLMS was restarted");
    expect(stopWords("model_unavailable")).toBe("the local model stopped answering");
    expect(stopWords("nope")).toBe("it was stopped");
  });
});
