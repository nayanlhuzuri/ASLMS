/** Design show-business-new-hearings, decision 14: the queue kind's plain name and a failed row's words. */
import { describe, expect, it } from "vitest";

import { failedWhat, retryFunction } from "./dataCollection";
import { T } from "./messages";
import { nb } from "@/test/dates";

describe("the Hearing Business kind", () => {
  it("has its plain name on Overview and Problems and Fixes", () => {
    expect(T.dc.kinds.show_business).toBe("Hearing Business");
  });

  it("names a failed row by its hearing date and CNR, and retries with the refetch function", () => {
    expect(failedWhat("show_business", "GAHC010153612024|2026-12-23")).toBe(
      nb("Hearing of 23 Dec 2026, GAHC010153612024"),
    );
    expect(failedWhat("show_business", "odd")).toBe("odd");
    expect(retryFunction("show_business")).toBe("admin.napix_refetch");
  });
});
