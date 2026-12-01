import { describe, expect, it } from "vitest";

import { componentSources } from "@/test/sourceScan";

/*
 * The updating guard (design filter-loading, decision 2; Tests, "A guard test"): a component that keeps its earlier
 * content while a changed query loads (`placeholderData: keepPreviousData`) shows the kit's updating state, so a new
 * filtered screen cannot leave the person without a sign that the filter is being applied.
 */

const KEEPS = /placeholderData:\s*(?:keepPreviousData\b|keepPreviousWithin\()/;
const SHOWS = /<Updating\b[^>]*\bactive=/;

describe("every filtered screen shows the updating state (design filter-loading, decision 2)", () => {
  // the screens, not the kit that defines the state
  const sources = componentSources().filter((src) => !src.path.startsWith("ui/"));

  it("each component with keepPreviousData renders <Updating active=…>", () => {
    const missing = sources.filter((src) => KEEPS.test(src.text) && !SHOWS.test(src.text)).map((src) => src.path);
    expect(missing, `keeps its earlier content with no updating state; wrap it in the kit's <Updating>:\n${missing.join("\n")}`).toEqual([]);
  });

  it("each component that reads isUpdating keeps the earlier content", () => {
    // isUpdating is true only with placeholder data, so without keepPreviousData it would never show
    const idle = sources
      .filter((src) => /\bisUpdating\(/.test(src.text) && !KEEPS.test(src.text) && !/\bkeepPrevious/.test(src.text))
      .map((src) => src.path);
    expect(idle).toEqual([]);
  });

  it("the guard sees the screens it was written for", () => {
    const keepers = sources.filter((src) => KEEPS.test(src.text)).map((src) => src.path);
    for (const path of ["insights/InsightsPage.tsx", "insights/CaseList.tsx", "alerts/AlertList.tsx", "files/Held.tsx"]) {
      expect(keepers).toContain(path);
    }
  });
});
