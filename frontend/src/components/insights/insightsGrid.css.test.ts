// @vitest-environment node
/**
 * The chart grid's phone layout, read statically (design state-insights-followups, decision 9): the Insights charts are
 * in one column whenever the shell is in its phone layout, so the grid's media rule and the shell's drawer breakpoint
 * stay the same number (819 px), and the container rules for the sidebar layout stay.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = join(process.cwd(), "src");
const uncommented = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "");
const insights = uncommented(readFileSync(join(SRC, "components", "insights", "insights.module.css"), "utf-8"));
const shell = uncommented(readFileSync(join(SRC, "components", "shell", "shell.module.css"), "utf-8"));

const phoneWidths = (css: string) => [...css.matchAll(/@media\s*\(max-width:\s*(\d+)px\)/g)].map((m) => Number(m[1]));

/** The body of the first `@media (max-width: …px)` block that holds `selector`. */
function phoneBlock(css: string, selector: string): { width: number; body: string } {
  const re = /@media\s*\(max-width:\s*(\d+)px\)\s*\{/g;
  for (let m = re.exec(css); m; m = re.exec(css)) {
    let depth = 0;
    const open = m.index + m[0].length - 1;
    for (let i = open; i < css.length; i += 1) {
      if (css[i] === "{") depth += 1;
      else if (css[i] === "}" && --depth === 0) {
        const body = css.slice(open + 1, i);
        if (body.includes(selector)) return { width: Number(m[1]), body };
        break;
      }
    }
  }
  throw new Error(`no phone block holding ${selector}`);
}

describe("the Insights chart grid (design state-insights-followups, decision 9)", () => {
  it("the shell's phone layout starts below 820 px", () => {
    expect(phoneWidths(shell)).toContain(819);
  });

  it("is one column in the shell's phone layout, at the shell's own breakpoint", () => {
    const { width, body } = phoneBlock(insights, ".gridInner");
    expect(phoneWidths(shell)).toContain(width);
    expect(width).toBe(819);
    expect(body.replace(/\s+/g, " ")).toMatch(/\.gridInner \{ grid-template-columns: minmax\(0, 1fr\); \}/);
  });

  it("keeps the container rules of the sidebar layout (two columns from 680 px, three from 1,100 px)", () => {
    expect(insights).toMatch(/@container \(min-width: 680px\) \{\s*\.gridInner \{\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);/);
    expect(insights).toMatch(/@container \(min-width: 1100px\) \{\s*\.gridInner \{\s*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);/);
  });
});
