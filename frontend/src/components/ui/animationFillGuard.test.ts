import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

import { COMPONENTS } from "@/test/sourceScan";

/*
 * The held-transform guard (hotfix, 3 Dec 2026). An element whose animation moves it with `transform` and holds the end
 * state (`both` or `forwards`) stays a containing block for `position: fixed` in Chrome, and a stacking context. A kit
 * Dialog rendered inside it is then boxed into that element, under the next card: the Already in the Database dialog
 * on Collect Now was cut off this way. An entrance on a card that can hold a dialog uses `backwards` (the stagger still
 * applies, nothing is held afterwards). The few held movements below are on elements that never hold a dialog.
 */

const ALLOWED = new Set([
  // public sign-in and home pages: the rising card, the emblem and the sample pictures hold no dialog
  "auth/auth.module.css auth-rise",
  "home/home.module.css step-in-forward",
  "home/home.module.css step-out-forward",
  "home/home.module.css chat-rise",
  // kit pieces with no children that could be a dialog: chart bars and the progress bar
  "ui/charts.module.css bar-grow",
  "ui/feedback.module.css progress-grow",
  // the closing dialog, modal and side panel themselves, unmounted when the movement ends
  "ui/overlays.module.css scale-out",
  "ui/overlays.module.css slide-out",
]);

function cssModules(): { path: string; text: string }[] {
  const out: { path: string; text: string }[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const full = join(dir, name);
      if (statSync(full).isDirectory()) walk(full);
      else if (name.endsWith(".css")) out.push({ path: relative(COMPONENTS, full).replace(/\\/g, "/"), text: readFileSync(full, "utf-8") });
    }
  };
  walk(COMPONENTS);
  return out;
}

/** The names of the keyframes in a file that set `transform` (blocks are flat enough to match to the closing brace pair). */
function movingKeyframes(text: string): Set<string> {
  const names = new Set<string>();
  const re = /@keyframes\s+([\w-]+)\s*\{((?:[^{}]*\{[^{}]*\})*[^{}]*)\}/g;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    const [, name, body] = m;
    if (name && body && /transform\s*:\s*(?!none\b)/.test(body)) names.add(name);
  }
  return names;
}

describe("no held transform on a card that can hold a dialog (hotfix, 3 Dec 2026)", () => {
  it("animations that move with transform do not hold their end state outside the allowed list", () => {
    const found: string[] = [];
    for (const css of cssModules()) {
      const moving = movingKeyframes(css.text);
      for (const m of css.text.matchAll(/animation\s*:\s*([^;]+);/g)) {
        const value = m[1] ?? "";
        if (!/\b(both|forwards)\b/.test(value)) continue;
        const name = value.split(/\s+/).find((w) => moving.has(w));
        if (name && !ALLOWED.has(`${css.path} ${name}`)) found.push(`${css.path} ${name}`);
      }
    }
    expect(found, `use \`backwards\` (or no fill) so the element stops holding a transform:\n${found.join("\n")}`).toEqual([]);
  });

  it("the Data Collection cards enter with backwards", () => {
    const css = readFileSync(join(COMPONENTS, "data", "data.module.css"), "utf-8");
    expect(css).toMatch(/animation:\s*dc-in\s+var\(--slow\)\s+var\(--ease\)\s+backwards;/);
  });
});
