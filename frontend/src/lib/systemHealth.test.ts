import { describe, expect, it } from "vitest";

import type { ApiCard } from "./api/types";
import { courtServiceName } from "./dataCollection";
import {
  allowanceLine,
  courtTotals,
  groupDefault,
  mailLate,
  markOf,
  percent,
  ringTone,
  secondsUntil,
  servicesLine,
  signatureWord,
  tabLines,
  testBlock,
  toneOf,
  typicalMs,
} from "./systemHealth";
import { summary } from "@/test/systemFixtures";

function card(extra: Partial<ApiCard> = {}): ApiCard {
  return {
    key: "state",
    label: "High Courts List",
    label_key: "high_courts",
    group: "masters",
    status: "ok",
    status_word: "Working",
    last_call: null,
    h24: { calls: 10, answered: 9, failed: 1, rate: 0.9, p50_ms: 500, p95_ms: 900 },
    d7: { calls: 10, answered: 9, failed: 1, rate: 0.9 },
    hours: [],
    test: { available: true, reason: null, cost: 1, next_allowed_at: null },
    last_test: null,
    ...extra,
  };
}

describe("the System health helpers", () => {
  it("tones, percents and the ring", () => {
    expect([toneOf("ok"), toneOf("warn"), toneOf("down"), toneOf("unknown")]).toEqual(["success", "warning", "danger", undefined]);
    expect(percent(0.9833)).toBe("98 %");
    expect(percent(null)).toBe("—");
    expect([ringTone(null), ringTone(0.95), ringTone(0.7), ringTone(0.2)]).toEqual(["unknown", "ok", "warn", "down"]);
  });

  it("totals and the typical response across cards", () => {
    const cards = [card(), card({ h24: { calls: 0, answered: 0, failed: 0, rate: null, p50_ms: null, p95_ms: null } }), card({ h24: { calls: 30, answered: 15, failed: 15, rate: 0.5, p50_ms: 1500, p95_ms: 2000 } })];
    expect(courtTotals(cards)).toEqual({ calls: 40, answered: 24, rate: 0.6 });
    expect(typicalMs(cards)).toBe(1000);
    expect(typicalMs([])).toBeNull();
    expect(courtTotals([]).rate).toBeNull();
  });

  it("why Test now is disabled", () => {
    const now = Date.parse("2026-10-21T09:00:00Z");
    expect(testBlock(card(), true, now)).toBeNull();
    expect(testBlock(card({ test: { available: false, reason: "off", cost: 1, next_allowed_at: null } }), false, now)).toBe("off");
    expect(testBlock(card({ test: { available: false, reason: "No stored order PDF yet", cost: 1, next_allowed_at: null } }), true, now)).toBe(
      "No stored order PDF yet",
    );
    const soon = card({ test: { available: false, reason: "wait", cost: 1, next_allowed_at: "2026-10-21T09:00:40Z" } });
    expect(testBlock(soon, true, now)).toBe("Next test possible in 40 s");
    expect(testBlock(soon, true, now + 41_000)).toBeNull();
    expect(secondsUntil(null, now)).toBe(0);
    expect(secondsUntil("2026-10-21T09:00:00.500Z", now)).toBe(1);
  });
});

describe("the page tabs' helpers (design system-health-tabs, decisions 4, 9, 14 and 17)", () => {
  it("markOf: down is danger, warn is warning, ok and unknown no mark", () => {
    expect(markOf(["ok", "down", "warn"])).toEqual({ tone: "danger", label: "Not Working" });
    expect(markOf(["ok", "warn", "unknown"])).toEqual({ tone: "warning", label: "Needs Attention" });
    expect(markOf(["ok", "unknown", null, undefined])).toBeNull();
    expect(markOf([])).toBeNull();
  });

  it("tabLines words each tab, with the District Court's quiet line and the token's note", () => {
    const quiet = tabLines({ data: summary() });
    expect(quiet.map((l) => [l.key, l.text, l.mark?.tone ?? null])).toEqual([
      ["high-court", "All 17 Working", null],
      ["district-court", "No District Court Calls in the Last 7 Days", null],
    ]);
    const busy = tabLines({
      data: summary(true, {
        cnr: { status: "down" },
        act: { status: "warn" },
        party_name: { status: "warn" },
        dc_cnr: { status: "down", d7: { calls: 4, answered: 0, failed: 4, rate: 0 } },
      }),
      token: { status: "down" },
      services: [
        { key: "api", label: "ASLMS API", status: "ok" },
        { key: "clamav", label: "Virus Scanner", status: "down" },
      ],
      calls: { mailLate: true },
    });
    expect(busy[0]).toEqual({
      key: "high-court",
      text: "1 Failing, 2 Unsteady, 14 Working · Access Token Needs Attention",
      mark: { tone: "danger", label: "Not Working" },
    });
    expect(busy[1]!.text).toBe("1 Failing, 10 No Recent Calls");
    expect(busy[1]!.mark?.tone).toBe("danger");
    expect(busy[2]).toEqual({ key: "services", text: "Virus Scanner", mark: { tone: "danger", label: "Not Working" } });
    expect(busy[3]).toEqual({
      key: "calls",
      text: "The Oldest E-mail Has Waited Over 30 Minutes",
      mark: { tone: "warning", label: "Needs Attention" },
    });
    expect(tabLines({ data: summary(), calls: { mailLate: false } })[2]).toEqual({ key: "calls", text: "Nothing Needs Attention", mark: null });
  });

  it("servicesLine: all working, worst first up to three then and n More, or the working count", () => {
    const check = (key: string, status: "ok" | "warn" | "down" | "unknown") => ({ key, label: key.toUpperCase(), status });
    expect(servicesLine([check("api", "ok"), check("web", "ok")])).toBe("All 2 Working");
    expect(
      servicesLine([check("a", "warn"), check("b", "down"), check("c", "warn"), check("d", "down"), check("e", "warn"), check("f", "ok")]),
    ).toBe("B, D, A and 2 More");
    expect(servicesLine([check("a", "ok"), check("b", "unknown")])).toBe("1 of 2 Working");
  });

  it("mailLate after 30 minutes only", () => {
    const now = Date.parse("2026-12-23T10:00:00Z");
    expect(mailLate("2026-12-23T09:29:00Z", now)).toBe(true);
    expect(mailLate("2026-12-23T09:31:00Z", now)).toBe(false);
    expect(mailLate(null, now)).toBe(false);
  });

  it("groupDefault: the address first, then danger, then warning, then the first", () => {
    const groups = [
      { key: "core", status: "ok" },
      { key: "background", status: "warn" },
      { key: "documents", status: "down" },
    ];
    expect(groupDefault(groups, "core")).toBe("core");
    expect(groupDefault(groups, "nope")).toBe("documents");
    expect(groupDefault(groups.slice(0, 2))).toBe("background");
    expect(groupDefault([{ key: "core", status: "unknown" }])).toBe("core");
    expect(groupDefault([])).toBeNull();
  });

  it("allowanceLine: the District Court for dc_ keys and the Connection Check, the High Court otherwise", () => {
    expect(allowanceLine("dc_cnr")).toBe("Counts against the District Court allowance");
    expect(allowanceLine("overview")).toBe("Counts against the District Court allowance");
    expect(allowanceLine("cnr")).toBe("Counts against the High Court allowance");
  });

  it("signatureWord with the District Court family", () => {
    expect(signatureWord(false, "dc")).toBe("Does Not Match (Expected for the District Court APIs)");
    expect(signatureWord(false)).toBe("did not match (expected for PDFs, notes §4)");
    expect(signatureWord(true, "dc")).toBe("verified");
  });

  it("the call log names the District Court services with their card names", () => {
    expect(courtServiceName("dc-cnr-api/cnr")).toBe("District Court: Case Details by CNR");
    expect(courtServiceName("dc-oreder-api/order")).toBe("District Court: Order PDF");
    expect(courtServiceName("dc-casetype-master-api/casetypeMaster")).toBe("District Court: Case Types List");
    expect(courtServiceName("hc-cnr-api/CNR")).toBe("Case Details by CNR");
  });
});
