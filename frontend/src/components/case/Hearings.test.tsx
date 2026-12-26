/**
 * Design show-business-new-hearings, decision 11: the Hearings tab's Business column shows the court's text and short
 * order, and with no text where ASLMS's asking stands ("Not Recorded by the Court Yet" with the next ask date while
 * waiting, "Not Recorded by the Court" once ended, "—" for a hearing never asked). The texts are in Title Case.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Hearing } from "@/lib/api/types";
import { titleCase } from "@/lib/titleCase";
import { T } from "@/lib/messages";
import { nb } from "@/test/dates";

import { BusinessCell } from "./Hearings";

function hearing(over: Partial<Hearing>): Hearing {
  return {
    business_date: "2026-12-23",
    hearing_date: null,
    purpose: "HEARING",
    bench_text: null,
    judge_designation: null,
    causelist_type: null,
    next_date: null,
    business_text: null,
    short_order_text: null,
    case_number_text: null,
    source: "dossier",
    business_state: null,
    business_next_ask_on: null,
    ...over,
  };
}

describe("the Business column (show-business-new-hearings, decision 11)", () => {
  it("shows the court's text and its short order", () => {
    render(
      <BusinessCell
        h={hearing({
          business_text: "issue notice returnable on 17.8.2026,",
          short_order_text: "1-Order Passed",
          business_state: "given",
        })}
      />,
    );
    expect(screen.getByText("issue notice returnable on 17.8.2026,")).toBeInTheDocument();
    expect(screen.getByText("Order: 1-Order Passed")).toBeInTheDocument();
  });

  it("says the court has not recorded it yet, with the next ask date", () => {
    const { container } = render(
      <BusinessCell h={hearing({ business_state: "waiting", business_next_ask_on: "2027-01-02" })} />,
    );
    expect(screen.getByText("Not Recorded by the Court Yet")).toBeInTheDocument();
    expect(container.querySelector(".muted")?.textContent).toBe(nb("ASLMS Asks Again on 2 Jan 2027"));
  });

  it("says the court did not record it once the asking ended", () => {
    const { container } = render(<BusinessCell h={hearing({ business_state: "not_given" })} />);
    expect(container.textContent).toBe("Not Recorded by the Court");
  });

  it("shows a dash for a hearing never asked", () => {
    const { container } = render(<BusinessCell h={hearing({})} />);
    expect(container.textContent).toBe("—");
  });

  it("keeps the texts in Title Case", () => {
    for (const text of [T.case.businessWaiting, T.case.businessNotGiven, T.case.businessAsksAgain("2 Jan 2027")]) {
      expect(titleCase(text)).toBe(text);
    }
  });
});
