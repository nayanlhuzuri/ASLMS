import { describe, expect, it } from "vitest";

import { NAV } from "@/lib/routes";

import { NAV_ICONS } from "./icons";

describe("navigation icons", () => {
  it("gives every side-menu entry an icon", () => {
    // Insights shipped without one (row 259); a new entry must add its icon to NAV_ICONS
    const missing = NAV.map((e) => e.key).filter((key) => !(key in NAV_ICONS));
    expect(missing).toEqual([]);
  });
});
