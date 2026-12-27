import { describe, expect, it } from "vitest";

import type { OfficeNameMap } from "./api/types";
import { timelineDetail } from "./timeline";
import { nb } from "@/test/dates";

describe("timeline lines", () => {
  it("formats the common types from their payload keys", () => {
    expect(timelineDetail("next_date_changed", { next_hearing_date: ["2026-10-01", "2026-10-15"] })).toBe(
      nb("1 Oct 2026 → 15 Oct 2026"),
    );
    expect(timelineDetail("order_stored", { order_no: "3", order_date: "2026-09-25" })).toBe(nb("Order 3 · 25 Sep 2026"));
    expect(timelineDetail("status_changed", { status: ["pending", "disposed"] })).toBe("pending → disposed");
    expect(timelineDetail("claimed", { office_code: "EDU", role: "primary" })).toBe("EDU · primary");
    expect(timelineDetail("transfer_requested", { from_office_code: "EDU", to_office_code: "HEALTH", ref_no: "T/1" })).toBe(
      "EDU → HEALTH · T/1",
    );
    expect(timelineDetail("suggested_elsewhere", { from_office_code: null, to_office_code: "FIN" })).toBe("— → FIN");
    expect(timelineDetail("case_taken_over", { from_user_name: "A", to_user_name: "B", office_code: "EDU" })).toBe(
      "A → B · EDU",
    );
    expect(timelineDetail("case_merged", { merged_ref_no: "ASLMS/GHC/CASE/2026/000009" })).toBe(
      "Provisional ASLMS/GHC/CASE/2026/000009 merged into this case",
    );
  });

  it("formats the workflow types (portal-workflow, decision 19) with the given labels", () => {
    const labels = {
      reasons: { sent: "Sent", recalled: "Recalled" },
      actions: { parawise_comments: "Parawise comments" },
      kinds: { opinion: "Opinion" },
      alertKinds: { file_received: "File received" },
    };
    expect(
      timelineDetail(
        "custody_moved",
        {
          reason: "sent",
          office_code: "HEALTH",
          user_name: "Health Off",
          holder_designation: "Under Secretary",
          pending_action: "parawise_comments",
          due_date: "2026-10-20",
          remark: "must never show",
        },
        labels,
      ),
    ).toBe(nb("Sent · HEALTH · Health Off, Under Secretary · Parawise comments · due 20 Oct 2026"));
    expect(timelineDetail("custody_moved", { reason: "recalled", office_code: "EDU", pending_action: "examine" }, labels)).toBe(
      "Recalled · EDU · Examine",
    );
    expect(timelineDetail("stage_set", { stage: "reply_due", label: "Reply due", office_code: "EDU" })).toBe("Reply Due · EDU");
    expect(timelineDetail("note_added", { kind: "opinion", ref_no: "ASLMS/EDU/NOTE/2026/000003", finalised: true }, labels)).toBe(
      "Opinion · ASLMS/EDU/NOTE/2026/000003 · from a draft",
    );
    expect(timelineDetail("note_added", { kind: "opinion", ref_no: "N/1", finalised: false }, labels)).toBe("Opinion · N/1");
    expect(timelineDetail("document_uploaded", { doc_type: "counter_affidavit", office_code: "EDU" })).toBe(
      "Counter Affidavit · EDU",
    );
    expect(timelineDetail("alert_raised", { kind: "file_received", title: "x" }, labels)).toBe("File received");
  });

  it("never shows a remark, and never raw JSON from workflow payloads", () => {
    const line = timelineDetail("custody_moved", { reason: "sent", remark: "secret remark", office_code: { x: 1 } });
    expect(line).toBe("Sent");
    expect(line).not.toContain("secret");
    expect(timelineDetail("note_added", { kind: ["x"], ref_no: { y: 1 } })).toBeNull();
  });

  it("an unknown type gives no detail", () => {
    expect(timelineDetail("config_changed", { key: "x" })).toBeNull();
  });

  it("never prints raw JSON", () => {
    expect(timelineDetail("claimed", { office_code: { nested: true } })).toBeNull();
    expect(timelineDetail("status_changed", { status: "odd" })).toBeNull();
    expect(timelineDetail("claimed", "text")).toBeNull();
  });

  it("the next-date lines read payload keys only and never print a note (portal-next-dates, decision 15)", () => {
    const extracted = {
      order_no: "4",
      order_date: "2026-10-12",
      next_date: "2026-10-26",
      review: true,
      status: "period",
      rule: "list_after_period",
    };
    expect(timelineDetail("next_date_extracted", extracted)).toBe(nb("Order 4 of 12 Oct 2026 · 26 Oct 2026 · to be confirmed"));
    expect(timelineDetail("next_date_extracted", { ...extracted, next_date: "2026-11-15", review: false })).toBe(
      nb("Order 4 of 12 Oct 2026 · 15 Nov 2026"),
    );
    expect(timelineDetail("next_date_extracted", { order_no: "5", order_date: "2026-10-13", next_date: null, review: true })).toBe(
      nb("Order 5 of 13 Oct 2026 · no date read"),
    );
    expect(timelineDetail("next_date_reviewed", { action: "confirm", next_date: "2026-10-26", office_code: "EDU" })).toBe(
      nb("Confirmed · 26 Oct 2026 · EDU"),
    );
    expect(timelineDetail("next_date_reviewed", { action: "reject", next_date: "2026-10-26", office_code: "EDU" })).toBe(
      nb("Not accepted · 26 Oct 2026 · EDU"),
    );
    const entered = { next_date: "2026-11-02", office_code: "EDU", ref_no: "ASLMS-EDU-NXT-2026-000001", note: "a private remark" };
    expect(timelineDetail("next_date_entered", entered)).toBe(nb("2 Nov 2026 · EDU · ASLMS-EDU-NXT-2026-000001"));
    for (const type of ["next_date_extracted", "next_date_reviewed", "next_date_entered"]) {
      expect(timelineDetail(type, { ...entered, review: true }) ?? "").not.toContain("private");
    }
  });
});

describe("recommendation_closed (ownership-refinements, decision 10)", () => {
  it("names the closed department and the claimer", () => {
    expect(timelineDetail("recommendation_closed", { office_code: "HEALTH", claimed_by_office_code: "EDU" })).toBe(
      "HEALTH — claimed by EDU",
    );
    expect(timelineDetail("recommendation_closed", { office_code: "HEALTH" })).toBe("HEALTH");
    expect(timelineDetail("recommendation_closed", {})).toBeNull();
  });
});

describe("next_date_differs (design next-date-direct, decision 5)", () => {
  it("names the order's date and the court's", () => {
    expect(
      timelineDetail("next_date_differs", { court_date: "2026-11-25", order_next_date: "2026-11-20", order_date: "2026-10-12" }),
    ).toBe(nb("The order of 12 Oct 2026 gives 20 Nov 2026; the court's record gives 25 Nov 2026"));
    expect(timelineDetail("next_date_differs", { court_date: "2026-11-25" })).toBeNull();
  });

  it("names the offices of a payload when the names are given (design portal-names-and-labels, decision 6)", () => {
    const offices = new Map([
      ["EDU", { code: "EDU", name: "Education", kind: "department" as const, tier: "department" as const, department_code: "EDU", is_active: true }],
    ]);
    expect(timelineDetail("claimed", { office_code: "EDU", role: "primary" }, { offices })).toBe("Education · primary");
    expect(timelineDetail("transfer_requested", { from_office_code: "EDU", to_office_code: "HEALTH", ref_no: "T/1" }, { offices })).toBe(
      "Education → HEALTH · T/1",
    );
  });
});

describe("what happened at a hearing (show-business-new-hearings, decision 10)", () => {
  it("reads the date, the business and the short order, never JSON", () => {
    const line = timelineDetail("hearing_business_recorded", {
      cnr: "GAHC010153612024",
      business_date: "2026-12-23",
      business: "issue notice returnable on 17.8.2026,",
      short_order: "1-Order Passed",
    });
    expect(line).toBe(nb("Hearing of 23 Dec 2026 · issue notice returnable on 17.8.2026, · 1-Order Passed"));
    expect(line).not.toContain("{");
    expect(
      timelineDetail("hearing_business_recorded", { business_date: "2026-12-23", business: "Disposed of", short_order: null }),
    ).toBe(nb("Hearing of 23 Dec 2026 · Disposed of"));
  });
});

// design next-date-direct-followups-2, decisions 4 to 7
describe("next hearing changes and corrections read plainly", () => {
  const change = (extra: Record<string, unknown>) => ({
    from_date: "2026-11-15",
    to_date: "2026-11-20",
    from_basis: "order",
    to_basis: "manual",
    source: "correction",
    office_code: "EDU",
    reason: null,
    order_date: null,
    ...extra,
  });
  const offices = new Map([["EDU", { code: "EDU", name: "Education" }]]) as unknown as OfficeNameMap;

  it("names where each change came from", () => {
    const words: Record<string, string> = {
      court_record: "From the Court's Record",
      confirmation: "Confirmed",
      correction: "Corrected by Hand",
      entered_date: "Entered by Hand",
      order_archived: "Order Archived",
      date_passed: "Date Passed",
      repair: "Recalculated",
    };
    for (const [source, word] of Object.entries(words)) {
      expect(timelineDetail("next_hearing_changed", change({ source, office_code: null }))).toBe(nb(`15 Nov 2026 → 20 Nov 2026 · ${word}`));
    }
    expect(timelineDetail("next_hearing_changed", change({ source: "order_reading", order_date: "2026-10-12", office_code: null }))).toBe(
      nb("15 Nov 2026 → 20 Nov 2026 · Read From the Order of 12 Oct 2026"),
    );
  });

  it("says No date for a missing side and gives the office and the reason", () => {
    expect(timelineDetail("next_hearing_changed", change({ from_date: null, source: "court_record", office_code: null }))).toBe(
      nb("No date → 20 Nov 2026 · From the Court's Record"),
    );
    expect(timelineDetail("next_hearing_changed", change({ to_date: null, source: "date_passed", office_code: null }))).toBe(
      nb("15 Nov 2026 → No date · Date Passed"),
    );
    expect(timelineDetail("next_hearing_changed", change({ reason: "The order says the 20th." }), { offices })).toBe(
      nb("15 Nov 2026 → 20 Nov 2026 · Corrected by Hand · Education · Reason: The order says the 20th."),
    );
  });

  it("a correction reads as one, with and without a date, and when a correction is corrected again", () => {
    expect(
      timelineDetail("next_date_reviewed", { action: "corrected", next_date: "2026-11-15", corrected_to: "2026-11-20", office_code: "EDU" }, { offices }),
    ).toBe(nb("Corrected · 15 Nov 2026 → 20 Nov 2026 · Education"));
    expect(timelineDetail("next_date_reviewed", { action: "corrected", next_date: "2026-11-15", corrected_to: null, office_code: "EDU" }, { offices })).toBe(
      nb("Corrected · 15 Nov 2026 marked wrong, no date given · Education"),
    );
    expect(
      timelineDetail(
        "next_date_reviewed",
        { action: "corrected", next_date: "2026-11-20", corrected_to: "2026-11-25", office_code: "EDU", was_correction: true },
        { offices },
      ),
    ).toBe(nb("Correction corrected again · 20 Nov 2026 → 25 Nov 2026 · Education"));
  });

  it("an entered date that corrects a reading reads Corrected date; a plain one as before", () => {
    expect(
      timelineDetail("next_date_entered", { next_date: "2026-11-20", office_code: "EDU", ref_no: "ASLMS/EDU/NXT/2026/000007", corrects: "nd-1" }, { offices }),
    ).toBe(nb("Corrected date · 20 Nov 2026 · Education · ASLMS/EDU/NXT/2026/000007"));
    expect(timelineDetail("next_date_entered", { next_date: "2026-11-20", office_code: "EDU", ref_no: "ASLMS/EDU/NXT/2026/000008" }, { offices })).toBe(
      nb("20 Nov 2026 · Education · ASLMS/EDU/NXT/2026/000008"),
    );
  });
});
