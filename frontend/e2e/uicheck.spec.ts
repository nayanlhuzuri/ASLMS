/**
 * The browser check (design portal-ui-polish, decisions 18-22). Every page route read from `src/app` at run time (as
 * `backend/tools/portal_smoke.py` reads it), at 375, 768, 1024 and 1280 px (1024 since design control-spacing-sweep,
 * decision 13), against the real `web` service, with a dummy
 * session cookie that passes the page gate (the public pages go without it) and every `/api/backend/**` and
 * `/api/session/**` request answered in the browser from the fixtures. The interaction states as well. Each page
 * gets a full-page screenshot and the geometry checks of `checks.ts`; a page fails on any finding, a missing fixture,
 * a request other than `GET`, or a console or page error. With `UICHECK_BOXES=1` each page and state also writes its
 * element boxes for `boxdiff.ts` (design portal-navy-cream, decision 16, `boxes.ts`).
 */
import { expect, test, type Locator, type Page } from "@playwright/test";
import { mkdirSync, readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";

import { pinClock, writeBoxes } from "./boxes";
import { pageChecks, type PageFinding } from "./checks";
import { answer, CLOSE_CASES, SAMPLE, type ACTIVITY_DEFAULT } from "./fixtures";
import { ENTRY_SAMPLE } from "./fixtures/entries";
import { IMPORT_SAMPLE } from "./fixtures/imports";
import { OLD_CASE_REF_PATH } from "./fixtures/legacy";
import { PRECEDENT } from "./fixtures/precedent";
import { CHOSEN } from "./fixtures/summaries";
import { kept, runDir, slug, writeResult, type Finding } from "./results";

const APP = join(__dirname, "..", "src", "app");
const PUBLIC = new Set(["/login", "/login/code", "/forgot", "/forgot/code"]);

/** The page routes of `src/app` (route groups left out, dynamic segments filled from the fixtures' samples). */
function routes(dir = APP): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (name !== "api") out.push(...routes(path));
    } else if (name === "page.tsx") {
      const parts = relative(APP, dir)
        .split(sep)
        .filter((p) => p && !(p.startsWith("(") && p.endsWith(")")));
      const filled = parts.map((p, i) => {
        if (!p.startsWith("[")) return p;
        const parent = parts[i - 1];
        if (parent === "tickets") return SAMPLE.ticketRefPath;
        // design general-requests, round 2: one request's page
        if (parent === "requests") return SAMPLE.requestRefPath;
        if (parent === "users") return SAMPLE.userId;
        if (parent === "audit") return SAMPLE.auditId;
        if (parent === "offices") return SAMPLE.officeCode;
        if (parent === "orders") return SAMPLE.orderId;
        // design case-workspace-admin, decision 25: one user type's page
        if (parent === "access") return SAMPLE.userType;
        // design manual-case-entry, decision 55: a forum's Case Types page
        if (parent === "courts") return ENTRY_SAMPLE.courtId;
        // design manual-case-entry, round 6: one case sheet
        if (parent === "imports") return IMPORT_SAMPLE.id;
        return SAMPLE.caseRefPath;
      });
      out.push("/" + filled.join("/"));
    }
  }
  return out.sort();
}

/**
 * The old Files and Cases list addresses and where they lead (design case-workspace-admin, decision 3; case-inbox-merge,
 * decision 12; case-inbox-simplify, decision 15; `oldInboxTarget` in `src/lib/routes.ts`, pinned by `routes.test.ts`):
 * each is checked as a redirect that lands on its Case inbox tab.
 */
const OLD_FILES: Record<string, string> = {
  "/files": "/inbox/with-me",
  "/files/mine": "/inbox/with-me",
  "/files/offices": "/inbox/with-me?held=offices",
  "/files/department": "/inbox/department",
  "/files/sent": "/inbox/sent",
  "/inbox/files": "/inbox/with-me",
  "/cases/with-me": "/inbox/with-me",
  "/cases/sent": "/inbox/sent",
  "/cases/pending": "/inbox/department",
  // the six-tab Case inbox's addresses (design case-inbox-simplify, decision 15)
  "/inbox/working": "/inbox/my-cases",
  "/inbox/claimed-by-me": "/inbox/my-cases",
  "/inbox/disposed": "/inbox/my-cases",
  "/inbox/pending": "/inbox/department",
  // design data-collection-redesign, decision 2 (`OLD_DATA_REDIRECTS`): the anchor is not part of the landed path
  "/data/load": "/data/automatic",
  "/data/discovery": "/data/automatic",
  "/data/fetch": "/data/collect",
  // round 2 (decisions 2 and 3): the old Health, Queue and Calls and Duplicates tabs
  "/data/health": "/data/overview",
  "/data/queue": "/data/problems",
  "/data/duplicates": "/data/problems",
  // design home-page, decision 2: the old code-step address lands on the home page's code step
  "/login/code": "/login?step=code",
  // design system-health-tabs, decision 2: `/system` opens the Overview tab
  "/system": "/system/overview",
};

interface Visit {
  findings: Finding[];
  redirect: string | null;
}

/**
 * Answers the page's API calls and collects problems and errors while `run` drives the page. `activity` changes the
 * session ping's answer (the session states, design session-timeout).
 */
async function watch(
  page: Page,
  name: string,
  width: number,
  publicPage: boolean,
  activity?: Partial<typeof ACTIVITY_DEFAULT>,
  variant?: string,
): Promise<(extra: () => Promise<void>) => Promise<Visit>> {
  const findings: Finding[] = [];
  const add = (kind: string, element: string, detail: string) => findings.push({ route: name, width, kind, element, detail });
  if (!publicPage) {
    const base = test.info().project.use.baseURL ?? "http://web:3000";
    await page.context().addCookies([
      { name: "aslms_at", value: "uicheck", url: base },
      { name: "aslms_rt", value: "uicheck", url: base },
    ]);
  }
  await page.route(/\/api\/(backend|session)\//, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const session = url.pathname.startsWith("/api/session/");
    const apiPath = url.pathname.replace(/^\/api\/backend/, "");
    const reply = session
      ? { status: 405, body: { detail: "the browser check never signs in" }, problem: `${request.method()} ${url.pathname}` }
      : answer(request.method(), url, apiPath, request.postData(), activity, variant);
    if (reply.problem) add(reply.status === 404 ? "missing-fixture" : "not-get", reply.problem, `answered ${reply.status}`);
    await route.fulfill({ status: reply.status, contentType: "application/json", body: JSON.stringify(reply.body) });
  });
  page.on("console", (msg) => {
    if (msg.type() !== "error") return;
    const text = msg.text();
    // a 404 or 405 the fixtures gave is already a finding of its own
    if (/^Failed to load resource/.test(text) && /\/api\/(backend|session)\//.test(msg.location().url)) return;
    add("console-error", text.slice(0, 200), msg.location().url);
  });
  page.on("pageerror", (err) => add("page-error", err.message.slice(0, 200), err.stack?.split("\n")[1]?.trim() ?? ""));
  // boxes mode only (design portal-navy-cream, decision 16): one IST instant for the page's clock
  await pinClock(page);

  return async (drive) => {
    await drive();
    await settle(page);
    const checks: PageFinding[] = await page.evaluate(pageChecks, { width });
    for (const c of checks) add(c.kind, c.element, c.detail);
    return { findings, redirect: null };
  };
}

async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  await page.waitForTimeout(300);
}

async function shoot(page: Page, name: string, width: number): Promise<string> {
  const file = join(String(width), `${slug(name)}.png`);
  mkdirSync(join(runDir(), String(width)), { recursive: true });
  await page.screenshot({ path: join(runDir(), file), fullPage: true });
  return file.split(sep).join("/");
}

function widthOf(page: Page): number {
  return page.viewportSize()?.width ?? 0;
}

test.describe("every page", () => {
  for (const route of routes()) {
    test(route, async ({ page }) => {
      const width = widthOf(page);
      const run = await watch(page, route, width, PUBLIC.has(route));
      let redirect: string | null = null;
      const visit = await run(async () => {
        await page.goto(route);
      });
      await settle(page);
      const landed = new URL(page.url()).pathname;
      if (landed !== route) redirect = landed + new URL(page.url()).search;
      const findings = kept(visit.findings, redirect !== null);
      const screenshot = redirect ? null : await shoot(page, route, width);
      if (!redirect) await writeBoxes(page, route, width);
      writeResult({ name: route, width, screenshot, redirect, findings });
      expect(findings, JSON.stringify(findings, null, 2)).toEqual([]);
      if (OLD_FILES[route]) expect(redirect, `${route} leads to its new place`).toBe(OLD_FILES[route]);
    });
  }
});

/**
 * Design case-ref-court-prefix, decision 20: an old case number in the address (a mail link sent before the
 * renumbering) opens the case and the portal replaces the address with the current number, keeping the tab and the
 * query. The fixtures answer any case path with the sample case, whose `ref_no` is the current number.
 */
test("an old case number lands on the current address", async ({ page }) => {
  const width = widthOf(page);
  const name = `/cases/${OLD_CASE_REF_PATH}/orders (old case number)`;
  const run = await watch(page, name, width, false);
  const visit = await run(async () => {
    await page.goto(`/cases/${OLD_CASE_REF_PATH}/orders?page=1`);
    await page.waitForURL((u) => u.pathname === `/cases/${SAMPLE.caseRefPath}/orders`);
  });
  const landed = new URL(page.url());
  const redirect = landed.pathname + landed.search;
  const findings = kept(visit.findings, true);
  writeResult({ name, width, screenshot: null, redirect, findings });
  expect(redirect).toBe(`/cases/${SAMPLE.caseRefPath}/orders?page=1`);
  expect(findings, JSON.stringify(findings, null, 2)).toEqual([]);
});

interface State {
  name: string;
  path: string;
  /** Only at these widths (default: all four). */
  widths?: number[];
  /** The session ping's answer for this state (design session-timeout). */
  activity?: Partial<typeof ACTIVITY_DEFAULT>;
  /** The fixtures' own answers for this state (design research-index-portal, decision 22: `research-*`). */
  variant?: string;
  /** A public page: no session cookies (design signin-gold-emblem). */
  public?: boolean;
  /** Before the first navigation (design portal-motion, decision 15: a flash written into sessionStorage). */
  init?: (page: Page) => Promise<void>;
  open: (page: Page) => Promise<void>;
}

/**
 * Raises the confirmation toast without a writing request (design portal-motion, decision 15): the fixtures answer no
 * write, so the flash the next page shows is written into sessionStorage before the page loads, and the toast host
 * shows it. Hovering the toast pauses its timer before the screenshot.
 */
function withFlash(text: string): (page: Page) => Promise<void> {
  return async (page) => {
    await page.addInitScript((value) => {
      try {
        window.sessionStorage.setItem("aslms.flash", value);
      } catch {
        // storage unavailable: the state fails on its own wait
      }
    }, text);
  };
}

async function hoverToast(page: Page, text: string): Promise<void> {
  const toast = page.getByRole("group", { name: text });
  await toast.waitFor({ state: "visible" });
  await toast.hover();
}

const FLASH_SENT = "Case sent to Health Off. It is no longer with you.";
const FLASH_SAVED = "Saved. The change is in the audit log.";
const FLASH_CLAIMED = "Claimed for Education.";

/** The font files each page requested, recorded from before its first navigation (design signin-gold-emblem). */
const FONT_REQUESTS = new WeakMap<Page, string[]>();

async function recordFonts(page: Page): Promise<void> {
  const urls: string[] = [];
  FONT_REQUESTS.set(page, urls);
  page.on("request", (request) => {
    if (request.resourceType() === "font" || /\.woff2?(\?|$)/.test(request.url())) urls.push(request.url());
  });
}

function fontsOf(page: Page): string[] {
  return FONT_REQUESTS.get(page) ?? [];
}

const EMBLEM_ALT = "Emblem of the Government of Assam";

/** The home page's heading, which names its hero region (design home-page). */
const HOME_HEADING = "The State's Court Cases, Followed Day by Day";

/** Whether an element's box lies wholly within the first view of the page (scrolled to the top). */
async function inFirstView(page: Page, target: Locator): Promise<boolean> {
  const scrolled = await page.evaluate(() => window.scrollY);
  const box = await target.boundingBox();
  const height = page.viewportSize()?.height ?? 0;
  return !!box && scrolled === 0 && box.y >= 0 && box.y + box.height <= height;
}

/** Two boxes overlap when they share any area. */
function overlaps(a: { x: number; y: number; width: number; height: number }, b: typeof a): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/** The Enter a Case form after the court record was checked. */
async function checked(page: Page, heading: string): Promise<void> {
  await page.getByRole("button", { name: "Check the Court Record" }).click();
  await page.getByRole("heading", { name: heading }).waitFor();
}

const ENTRY_CNR = "/case-entries/new?cnr=GAHC010012342026";
const ENTRY_FORUM = `/case-entries/new?court=${ENTRY_SAMPLE.courtId}&type=0192a3b4-0000-7000-8000-0000000000t1&number=451&year=2026`;
const CASE = `/cases/${SAMPLE.caseRefPath}`;

const SHEET = `/case-entries/imports/${IMPORT_SAMPLE.id}`;

/** Enter From a Sheet (design manual-case-entry, round 6, decision 55): the dialogs open, nothing sent. */
const IMPORT_STATES: State[] = [
  {
    name: "/case-entries/imports (Check a Sheet)",
    path: "/case-entries/imports",
    open: async (page) => {
      await page.getByRole("button", { name: "Check a Sheet" }).click();
      await page.getByRole("dialog", { name: "Check a Sheet" }).waitFor();
    },
  },
  {
    name: "/case-entries/imports/[id] (checked)",
    path: SHEET,
    variant: "import-checked",
    open: async (page) => {
      await page.getByRole("button", { name: "Check the Court Records" }).click();
      await page.getByRole("dialog", { name: "Check the Court Records" }).waitFor();
    },
  },
  {
    name: "/case-entries/imports/[id] (looking up)",
    path: SHEET,
    variant: "import-looking-up",
    open: async (page) => {
      await page.getByRole("progressbar", { name: "Court Lookups" }).waitFor();
    },
  },
  {
    name: "/case-entries/imports/[id] (ticked, Apply)",
    path: SHEET,
    open: async (page) => {
      await page.getByRole("button", { name: "Tick All Exact Matches" }).click();
      await page.getByRole("button", { name: "Apply Sheet" }).click();
      await page.getByRole("dialog", { name: "Apply This Sheet" }).waitFor();
    },
  },
  {
    name: "/case-entries/imports/[id] (held rows)",
    path: `${SHEET}?state=held_elsewhere`,
    open: async (page) => {
      await page.getByRole("table", { name: /rows with what ASLMS found/ }).waitFor();
    },
  },
  {
    name: "/case-entries/imports/[id] (applied)",
    path: SHEET,
    variant: "import-applied",
    open: async (page) => {
      await page.getByRole("heading", { name: "What the Apply Did" }).waitFor();
    },
  },
];

const ENTRY_STATES: State[] = [
  {
    name: "/case-entries/new (a forum chosen)",
    path: ENTRY_FORUM,
    open: async (page) => {
      await page.getByRole("button", { name: "Missing Case Type? Ask for It" }).waitFor();
      await page.getByLabel("Number As Printed (Optional)").waitFor();
    },
  },
  {
    name: "/case-entries/new (a High Court seat by CNR)",
    path: ENTRY_CNR,
    open: async (page) => {
      await page.getByRole("radiogroup", { name: "Identify the Case By" }).waitFor();
      await page.getByLabel("CNR", { exact: true }).waitFor();
    },
  },
  {
    name: "/case-entries/new (found)",
    path: ENTRY_CNR,
    variant: "entry-found",
    open: async (page) => {
      await checked(page, "Court Record Found");
      await page.getByRole("table", { name: "Court Record Found" }).waitFor();
    },
  },
  {
    name: "/case-entries/new (found, details)",
    path: ENTRY_CNR,
    variant: "entry-found",
    open: async (page) => {
      await checked(page, "Court Record Found");
      await page.getByRole("button", { name: "Confirm and Claim" }).click();
      await page.getByRole("button", { name: "Save and Claim" }).waitFor();
    },
  },
  {
    name: "/case-entries/new (held elsewhere)",
    path: ENTRY_CNR,
    variant: "entry-held",
    open: async (page) => {
      await checked(page, "Held by Another Department");
      await page.getByRole("button", { name: "Ask the Holding Department" }).waitFor();
    },
  },
  {
    name: "/case-entries/new (already yours)",
    path: ENTRY_CNR,
    variant: "entry-yours",
    open: async (page) => {
      await checked(page, "Already with Your Department");
      await page.getByRole("button", { name: "Open Case" }).waitFor();
    },
  },
  {
    name: "/case-entries/new (not found)",
    path: ENTRY_CNR,
    open: async (page) => {
      await checked(page, "No Court Record Found");
    },
  },
  {
    name: "/case-entries/new (unavailable)",
    path: ENTRY_CNR,
    variant: "entry-unavailable",
    open: async (page) => {
      await checked(page, "The Court System Could Not Be Checked");
    },
  },
  {
    name: "/case-entries/new (not covered)",
    path: ENTRY_FORUM,
    variant: "entry-not-covered",
    open: async (page) => {
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByRole("heading", { name: "Not a Court ASLMS Can Check" }).waitFor();
    },
  },
  {
    name: "/case-entries/new (details)",
    path: ENTRY_FORUM,
    variant: "entry-not-covered",
    open: async (page) => {
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByRole("heading", { name: "Not a Court ASLMS Can Check" }).waitFor();
      await page.getByRole("button", { name: "Continue" }).click();
      await page.getByRole("button", { name: "Save and Claim" }).waitFor();
    },
  },
  {
    name: "/cases/[ref] (entered by hand)",
    path: CASE,
    variant: "manual-case",
    open: async (page) => {
      await page.getByRole("region", { name: "Entered by Hand" }).first().waitFor();
      await page.getByText("This case was entered by hand.", { exact: false }).first().waitFor();
    },
  },
  {
    name: "/cases/[ref] (court record found later)",
    path: CASE,
    variant: "manual-found",
    open: async (page) => {
      await page.getByRole("button", { name: "This Is Our Case" }).waitFor();
    },
  },
  {
    name: "/cases/[ref]/details (Entry Record)",
    path: `${CASE}/details`,
    variant: "manual-case",
    open: async (page) => {
      await page.getByRole("table", { name: "Versions" }).waitFor();
    },
  },
  {
    name: "/cases/[ref]/details (Edit Entry)",
    path: `${CASE}/details`,
    variant: "manual-case",
    open: async (page) => {
      await page.getByRole("table", { name: "Versions" }).waitFor();
      await page.getByRole("region", { name: "Entry Record" }).getByRole("button", { name: "Edit Entry" }).click();
      await page.getByRole("dialog", { name: "Edit Entry" }).waitFor();
    },
  },
  {
    name: "/cases/[ref] (Update After Hearing)",
    path: CASE,
    variant: "manual-case",
    open: async (page) => {
      await page.getByRole("button", { name: "Update After Hearing" }).first().click();
      await page.getByRole("dialog", { name: "Update After Hearing" }).waitFor();
    },
  },
  {
    name: "/cases/[ref]/orders (Upload a Court Order)",
    path: `${CASE}/orders`,
    variant: "manual-case",
    open: async (page) => {
      await page.getByRole("button", { name: "Upload a Court Order" }).click();
      await page.getByRole("dialog", { name: "Upload a Court Order" }).waitFor();
    },
  },
  {
    name: "/cases/[ref]/links (Case Chain)",
    path: `${CASE}/links`,
    variant: "manual-case",
    open: async (page) => {
      await page.getByRole("list", { name: "Case Chain" }).waitFor();
      await page.getByRole("link", { name: "Enter This Case" }).waitFor();
    },
  },
  {
    name: "/cases/[ref]/links (Link Another Stage)",
    path: `${CASE}/links`,
    variant: "manual-case",
    open: async (page) => {
      await page.getByRole("button", { name: "Link Another Stage" }).click();
      await page.getByRole("dialog", { name: "Link Another Stage" }).waitFor();
    },
  },
  {
    name: "/admin/courts (Add Forum)",
    path: "/admin/courts",
    open: async (page) => {
      await page.getByRole("table", { name: "Courts and Forums" }).waitFor();
      await page.getByRole("button", { name: "Add Forum" }).click();
      await page.getByRole("dialog", { name: "Add Forum" }).waitFor();
    },
  },
  {
    name: "/admin/courts/[id] (a NAPIX court, read-only)",
    path: `/admin/courts/${ENTRY_SAMPLE.hcId}`,
    open: async (page) => {
      await page.getByRole("button", { name: "Load Case Types" }).waitFor();
    },
  },
];

/** What the hydration state's init script keeps on `window`. */
interface HydrationWatch {
  __assistantChanges: number;
  __assistantWatched: boolean;
  __assistantHydratedEarly: boolean;
}

/**
 * The page as its server HTML with its CSS and nothing hydrated (design home-and-api-reference-followups, Tests): every
 * script of the build answers as an empty script, status 200, so no failed load reaches the console.
 */
async function serverHtmlOnly(page: Page): Promise<void> {
  await page.route(/\/_next\/static\/.*\.js(\?.*)?$/, (route) =>
    route.fulfill({ status: 200, contentType: "application/javascript", body: "" }),
  );
}

const STATES: State[] = [
  {
    // design signin-gold-emblem, decisions 7, 8 and 11: the motion on, the Pause button beside the emblem, icon only on
    // phones and tablets; after Pause the spinner has no animation, so the screenshot shows the still front face.
    // Design home-page: the emblem is in the home page's hero, the region named by the page's heading
    name: "/login (motion on)",
    path: "/login",
    public: true,
    init: async (page) => {
      await page.emulateMedia({ reducedMotion: "no-preference" });
      await recordFonts(page);
    },
    open: async (page) => {
      const width = widthOf(page);
      const panel = page.getByRole("region", { name: HOME_HEADING });
      const pause = panel.getByRole("button", { name: "Pause the Emblem's Movement" });
      await pause.waitFor({ state: "visible" });
      const button = (await pause.boundingBox())!;
      const emblem = (await panel.getByRole("img", { name: EMBLEM_ALT }).boundingBox())!;
      const title = (await panel.getByText("Assam State Litigation Management System", { exact: true }).boundingBox())!;
      expect(overlaps(button, emblem), "the Pause button overlaps the emblem").toBe(false);
      expect(overlaps(button, title), "the Pause button overlaps the title").toBe(false);
      if (width < 820) await expect(pause.getByText("Pause", { exact: true })).toBeHidden();
      else await expect(pause.getByText("Pause", { exact: true })).toBeVisible();
      await pause.click();
      await panel.getByRole("button", { name: "Play the Emblem's Movement" }).waitFor();
      const spinner = panel.locator("[class*='spinner']");
      expect(await spinner.evaluate((e) => getComputedStyle(e).animationName)).toBe("none");
      const origin = new URL(page.url()).origin;
      for (const url of fontsOf(page)) expect(new URL(url).origin, url).toBe(origin);
      expect(fontsOf(page).some((u) => /noto-serif/.test(u)) || width < 820, "the Noto fonts load on the sign-in page").toBe(true);
    },
  },
  {
    // design home-page, decision 2: the code step in place, read from the address; on a laptop the card is in the
    // first view
    name: "/login?step=code",
    path: "/login?step=code",
    public: true,
    open: async (page) => {
      const card = page.locator("#sign-in");
      await card.getByRole("heading", { name: "Enter the Code" }).waitFor();
      await expect(card.getByLabel("Code", { exact: true })).toBeVisible();
      if (widthOf(page) >= 1024) expect(await inFirstView(page, card), "the card is in the first view").toBe(true);
    },
  },
  {
    // design home-page, decisions 7 and 8: from 1024 px the whole form is in the first view; on phones and tablets the
    // e-mail field is
    name: "/login (first view)",
    path: "/login",
    public: true,
    open: async (page) => {
      const card = page.locator("#sign-in");
      const email = card.getByLabel("E-mail", { exact: true });
      await email.waitFor();
      expect(await inFirstView(page, email), "the e-mail field is in the first view").toBe(true);
      if (widthOf(page) >= 1024) {
        expect(await inFirstView(page, card.getByLabel("Password", { exact: true })), "the password field is in the first view").toBe(true);
        expect(await inFirstView(page, card.getByRole("button", { name: "Sign In" })), "the submit is in the first view").toBe(true);
      }
    },
  },
  {
    // design home-page-refinements, decisions 1 and 5: the hero is the whole first screen, so the sample pictures start
    // below it; from 1024 px the two pictures sit side by side with their bottoms level; no Sign In outside the card
    name: "/login (first screen and pictures)",
    path: "/login",
    public: true,
    widths: [1024, 1280],
    open: async (page) => {
      const hero = page.getByRole("region", { name: HOME_HEADING });
      await hero.waitFor();
      const height = page.viewportSize()!.height;
      const heroBox = (await hero.boundingBox())!;
      expect(heroBox.y + heroBox.height >= height - 0.5, "the hero reaches the foot of the first screen").toBe(true);
      const inbox = (await page.locator("[data-shot='inbox']").boundingBox())!;
      const assistant = (await page.locator("[data-shot='assistant']").boundingBox())!;
      expect(inbox.y >= height - 0.5 && assistant.y >= height - 0.5, "the pictures start below the first screen").toBe(true);
      expect(Math.abs(inbox.y + inbox.height - (assistant.y + assistant.height)) <= 1, "the pictures' bottoms are level").toBe(true);
      expect(Math.abs(inbox.y - assistant.y) <= 1, "the pictures' tops are level").toBe(true);
      await expect(page.getByRole("link", { name: "Sign In" })).toHaveCount(0);
      await expect(page.locator("header")).toHaveCount(0);
    },
  },
  {
    // design home-and-api-reference-followups, decisions 2 and 3: with no script run, the server HTML under reduced
    // motion already shows the still copy of the Assistant picture, hides the live copy, and hides both Pause buttons
    // (the conversation's and, the precedent, the emblem's) by CSS
    name: "/login (reduced motion, server HTML)",
    path: "/login",
    public: true,
    init: serverHtmlOnly,
    open: async (page) => {
      const shot = page.locator("[data-shot='assistant']");
      await shot.waitFor();
      const still = shot.locator("[data-copy='still']");
      await expect(still).toBeVisible();
      await expect(still.locator("[data-chat]")).toHaveCount(4);
      await expect(still.locator("[data-chat-sources]")).toHaveCount(2);
      await expect(shot.locator("[data-copy='live']")).toBeHidden();
      const pause = page.locator("button[aria-label='Pause the Sample Conversation']");
      await expect(pause).toHaveCount(1);
      await expect(pause).toBeHidden();
      await expect(page.locator("button[aria-label=\"Pause the Emblem's Movement\"]")).toBeHidden();
    },
  },
  {
    // the same server HTML with motion on: the live copy at its first frame, the still copy hidden, the button shown
    name: "/login (motion on, server HTML)",
    path: "/login",
    public: true,
    widths: [375, 1280],
    init: async (page) => {
      await page.emulateMedia({ reducedMotion: "no-preference" });
      await serverHtmlOnly(page);
    },
    open: async (page) => {
      const shot = page.locator("[data-shot='assistant']");
      await shot.waitFor();
      const live = shot.locator("[data-copy='live']");
      await expect(live).toBeVisible();
      await expect(live.locator("[data-chat]")).toHaveCount(0);
      await expect(shot.locator("[data-copy='still']")).toBeHidden();
      await expect(page.locator("button[aria-label='Pause the Sample Conversation']")).toBeVisible();
    },
  },
  {
    // decision 2: under reduced motion nothing in the Assistant picture changes at hydration or after the first
    // frame's 400 ms (the regression of the flash, row 282 point 2). The watch starts once the parser has passed the
    // picture (an element after it exists), so the parser's own insertions are not counted, and the state checks that
    // React had not yet hydrated the picture at that moment.
    name: "/login (reduced motion, no change at hydration)",
    path: "/login",
    public: true,
    widths: [375, 1280],
    init: async (page) => {
      await page.addInitScript(() => {
        const w = window as unknown as HydrationWatch;
        w.__assistantChanges = 0;
        w.__assistantWatched = false;
        w.__assistantHydratedEarly = false;
        const hydrated = (el: Element) => Object.keys(el).some((k) => k.startsWith("__reactFiber$"));
        const parsedPast = (el: Element) => {
          for (let n: Element | null = el; n && n !== document.documentElement; n = n.parentElement) {
            if (n.nextElementSibling) return true;
          }
          return false;
        };
        const doc = new MutationObserver(() => {
          const picture = document.querySelector("[data-shot='assistant']");
          if (!picture || !parsedPast(picture)) return;
          doc.disconnect();
          w.__assistantWatched = true;
          w.__assistantHydratedEarly = hydrated(picture);
          new MutationObserver((records) => {
            w.__assistantChanges += records.length;
          }).observe(picture, { childList: true, attributes: true, characterData: true, subtree: true });
        });
        doc.observe(document, { childList: true, subtree: true });
      });
    },
    open: async (page) => {
      const shot = page.locator("[data-shot='assistant']");
      await shot.waitFor();
      await page.waitForFunction(() => {
        const el = document.querySelector("[data-shot='assistant']");
        return !!el && Object.keys(el).some((k) => k.startsWith("__reactFiber$"));
      });
      await page.waitForTimeout(1_000);
      const watch = await page.evaluate(() => {
        const w = window as unknown as HydrationWatch;
        return { watched: w.__assistantWatched, early: w.__assistantHydratedEarly, changes: w.__assistantChanges };
      });
      expect(watch).toEqual({ watched: true, early: false, changes: 0 });
      await expect(shot.locator("[data-copy='still']")).toBeVisible();
    },
  },
  {
    // design signin-gold-emblem, decision 15: a portal page never downloads the sign-in frame's Noto fonts
    name: "/ (no sign-in fonts)",
    path: "/",
    widths: [1280],
    init: recordFonts,
    open: async (page) => {
      await page.getByRole("main").waitFor();
      expect(fontsOf(page).filter((u) => /noto-serif/.test(u))).toEqual([]);
    },
  },
  {
    // design session-timeout, decision 17: idle 125 s with a 120 s warning, so the warning opens about 5 s after the load
    name: "/ (Session Warning)",
    path: "/",
    activity: { idle_seconds: 125, warning_seconds: 120, idle_ends_in: 125 },
    open: async (page) => {
      await page.getByRole("dialog", { name: "Are You Still There?" }).waitFor({ timeout: 15_000 });
    },
  },
  {
    // decision 18: the hard limit 125 s away, so the notice opens about 5 s after the load
    name: "/ (Session Ending Soon)",
    path: "/",
    activity: { session_ends_in: 125 },
    open: async (page) => {
      await page.getByRole("dialog", { name: "Session Ending Soon" }).waitFor({ timeout: 15_000 });
    },
  },
  {
    name: "/ (phone drawer open)",
    path: "/",
    widths: [375],
    open: async (page) => {
      await page.getByRole("button", { name: "Open Menu" }).click();
      await page.getByRole("dialog").first().waitFor();
    },
  },
  {
    // design portal-ui-polish-2, decision 14: the one-level side menu with Administration open
    name: "/ (side menu: Administration open)",
    path: "/",
    widths: [1280],
    open: async (page) => {
      const admin = page.getByRole("treeitem", { name: "Administration" });
      await admin.waitFor();
      await admin.focus();
      await page.keyboard.press("ArrowRight");
      await page.getByRole("group", { name: "Administration" }).getByRole("treeitem", { name: "Users" }).waitFor();
    },
  },
  {
    // design dashboard-my-work-polish: the three cards of More About My Work (phones stack the tables as cards)
    name: "/ (More About My Work open)",
    path: "/",
    open: async (page) => {
      await page.getByRole("button", { name: "More About My Work" }).click();
      await page.getByRole("table", { name: "My Alerts" }).waitFor();
    },
  },
  {
    // decision 19: the phone drawer holds the same tree
    name: "/ (phone drawer: Administration open)",
    path: "/",
    widths: [375],
    open: async (page) => {
      await page.getByRole("button", { name: "Open Menu" }).click();
      await page.getByRole("dialog").first().waitFor();
      const admin = page.getByRole("treeitem", { name: "Administration" });
      await admin.focus();
      await page.keyboard.press("ArrowRight");
      await page.getByRole("group", { name: "Administration" }).getByRole("treeitem", { name: "Users" }).waitFor();
    },
  },
  {
    name: "/claim/recommended (case claim modal)",
    path: `/claim/recommended?case=${SAMPLE.caseRefPath}`,
    open: async (page) => {
      await page.getByRole("dialog").first().waitFor();
    },
  },
  {
    // design claim-assign-wording, decision 2: Claim pressed, so the claim step and its Assign Now row show (one line
    // at 1280 px, stacked at 375 px)
    name: "/claim/recommended (case claim modal, Assign Now)",
    path: `/claim/recommended?case=${SAMPLE.caseRefPath}`,
    open: async (page) => {
      const dialog = page.getByRole("dialog").first();
      await dialog.waitFor();
      await dialog.getByRole("button", { name: /^Claim( for .+)?$/ }).first().click();
      const pick = dialog.locator("select").filter({ has: page.locator("option", { hasText: "Choose a Department" }) });
      if ((await pick.count()) > 0) {
        const value = await pick.first().locator("option").nth(1).getAttribute("value");
        if (value) await pick.first().selectOption(value);
      }
      await dialog.getByRole("heading", { name: "Assign Now (Optional)" }).waitFor();
      await dialog.getByLabel("Dealing Officer").waitFor();
    },
  },
  // design system-health-tabs, decision 34: System Health's page tabs, the High Court and District Court consoles and
  // the service groups (the states after a typed value or a Send need a POST the checker never makes)
  {
    name: "/system/overview (switch on)",
    path: "/system/overview",
    variant: "system-on",
    open: async (page) => {
      await page.getByRole("heading", { name: "What Needs Attention" }).waitFor();
      await expect(page.getByText("Court calls are switched off", { exact: false })).toHaveCount(0);
    },
  },
  {
    name: "/system/high-court?api=cnr (API card)",
    path: "/system/high-court?api=cnr",
    open: async (page) => {
      await page.getByRole("dialog").first().waitFor();
    },
  },
  {
    name: "/system/high-court?api=token&tab=token",
    path: "/system/high-court?api=token&tab=token",
    open: async (page) => {
      await page.getByRole("dialog").first().waitFor();
    },
  },
  {
    name: "/system/district-court?api=dc_case_type&tab=request (held masters)",
    path: "/system/district-court?api=dc_case_type&tab=request",
    open: async (page) => {
      const dialog = page.getByRole("dialog").first();
      await dialog.getByLabel("est_code", { exact: false }).first().waitFor();
    },
  },
  {
    name: "/system/district-court?api=dc_cnr&tab=request (no held case)",
    path: "/system/district-court?api=dc_cnr&tab=request",
    open: async (page) => {
      const dialog = page.getByRole("dialog").first();
      await dialog.getByText("ASLMS holds no District Court case yet", { exact: false }).first().waitFor();
    },
  },
  {
    name: "/system/district-court?api=dc_cnr&tab=history",
    path: "/system/district-court?api=dc_cnr&tab=history",
    open: async (page) => {
      await page.getByRole("dialog").first().getByRole("tabpanel").first().waitFor();
    },
  },
  {
    name: "/system/district-court?api=dc_cnr&tab=docs",
    path: "/system/district-court?api=dc_cnr&tab=docs",
    open: async (page) => {
      await page.getByRole("dialog").first().getByRole("tabpanel").first().waitFor();
    },
  },
  ...(["core", "background", "documents", "ai"] as const).map((group) => ({
    name: `/system/services?group=${group}`,
    path: `/system/services?group=${group}`,
    open: async (page: Page) => {
      await page.getByRole("tabpanel").first().waitFor();
    },
  })),
  {
    // no `group`: the tab opens on the group with the check down (decision 17)
    name: "/system/services (a check down)",
    path: "/system/services",
    open: async (page) => {
      await page.getByRole("tab", { name: /Documents and Backups/, selected: true }).waitFor();
    },
  },
  {
    // design case-inbox-simplify, decision 2: With Me's side panel with the card's remark
    name: "/inbox/with-me (side panel)",
    path: "/inbox/with-me",
    open: async (page) => {
      await page.locator("tbody tr").first().click();
      await page.getByRole("dialog").first().waitFor();
    },
  },
  {
    // decision 2: Show "With My Offices"
    name: "/inbox/with-me?held=offices",
    path: "/inbox/with-me?held=offices",
    open: async (page) => {
      await page.getByRole("radiogroup", { name: "Show" }).waitFor();
      await page.locator("tbody tr").first().waitFor();
    },
  },
  {
    // decision 4: a row with each badge, rows with two and three, and the disposed row after the active rows
    name: "/inbox/my-cases (badges)",
    path: "/inbox/my-cases",
    open: async (page) => {
      for (const word of ["Assigned to Me", "Claimed by Me", "With Me"]) await page.getByText(word, { exact: true }).first().waitFor();
      const bands = await page.locator("[data-band]").evaluateAll((els) => els.map((e) => e.getAttribute("data-band")));
      const first = bands.indexOf("disposed");
      expect(first, "a disposed row").toBeGreaterThanOrEqual(0);
      expect(bands.slice(first).every((b) => b === "disposed"), "disposed rows come after the active rows").toBe(true);
    },
  },
  {
    // design close-case, decision 16: My Cases under Closed
    name: "/inbox/my-cases?closure=closed",
    path: "/inbox/my-cases?closure=closed",
    open: async (page) => {
      await page.getByRole("radiogroup", { name: "Open or Closed" }).waitFor();
      await page.getByText("Closed", { exact: true }).nth(1).waitFor();
    },
  },
  {
    // design close-case, decision 17: Department under Closed, its chips hidden
    name: "/inbox/department?closure=closed",
    path: "/inbox/department?closure=closed",
    open: async (page) => {
      await page.getByRole("radiogroup", { name: "Open or Closed" }).waitFor();
      await page.locator("tbody tr").first().waitFor();
      await expect(page.getByRole("button", { name: "Overdue" })).toHaveCount(0);
    },
  },
  {
    // design close-case, decision 15: With Me's Ready to Close chip and the badge beside "Disposed"
    name: "/inbox/with-me (Ready to Close chip)",
    path: "/inbox/with-me",
    open: async (page) => {
      await page.getByRole("button", { name: "Ready to Close" }).waitFor();
      await page.getByText("Ready to Close", { exact: true }).nth(1).waitFor();
    },
  },
  {
    // decision 6: the files still out, overdue first
    name: "/inbox/sent (still out)",
    path: "/inbox/sent",
    open: async (page) => {
      await page.locator("tbody tr").first().waitFor();
      await expect(page.getByRole("checkbox", { name: "Show Earlier" })).not.toBeChecked();
    },
  },
  {
    // decision 6: Show Earlier, every send and recall with the legs that moved on muted
    name: "/inbox/sent?earlier=true",
    path: "/inbox/sent?earlier=true",
    open: async (page) => {
      await page.locator("tbody tr").first().waitFor();
      await expect(page.getByRole("checkbox", { name: "Show Earlier" })).toBeChecked();
    },
  },
  {
    // decisions 9 and 10: no status switch, active and disposed rows, the Quick Filters
    name: "/inbox/department (quick filters)",
    path: "/inbox/department",
    open: async (page) => {
      const quick = page.getByRole("group", { name: "Quick Filters" });
      await quick.getByRole("button", { name: "Overdue" }).waitFor();
      await quick.getByRole("button", { name: "With Another Office" }).waitFor();
      await page.locator('[data-band="disposed"]').first().waitFor();
      await expect(page.getByRole("radio", { name: "Disposed" })).toHaveCount(0);
    },
  },
  {
    name: "/inbox/department?action=overdue&holder=elsewhere",
    path: "/inbox/department?action=overdue&holder=elsewhere",
    open: async (page) => {
      const quick = page.getByRole("group", { name: "Quick Filters" });
      await expect(quick.getByRole("button", { name: "Overdue" })).toHaveAttribute("aria-pressed", "true");
      await expect(quick.getByRole("button", { name: "With Another Office" })).toHaveAttribute("aria-pressed", "true");
    },
  },
  {
    // design case-inbox-simplify, decisions 22 and 23: More in the case page's tab bar opens a list showing every item,
    // over the page (the menu-clipped check measures each item)
    name: `/cases/${SAMPLE.caseRefPath} (More menu open)`,
    path: `/cases/${SAMPLE.caseRefPath}`,
    open: async (page) => {
      const bar = page.getByRole("navigation", { name: "Case Sections" });
      await bar.getByRole("button", { name: "More" }).click();
      const menu = page.getByRole("menu");
      await menu.waitFor();
      // the tab bar's late scroll (bringing More into view as it is pressed) must not close the list
      await page.waitForTimeout(300);
      const names = await menu.getByRole("menuitem").allTextContents();
      // design portal-screen-fixes-work, decision 16: tabs that do not fit come first, each with its count; the fixed
      // items keep their plain labels, in order, at the end. Similar Cases is under More after Linked Cases for a login
      // the Assistant's rule allows (design similar-and-summaries-portal, decision 11), as the sample login is.
      const fixed = ["Parties", "Linked Cases", "Similar Cases", "Journey and Stage", "Alerts", "Details"];
      expect(names.slice(-fixed.length)).toEqual(fixed);
      for (const moved of names.slice(0, -fixed.length)) expect(moved).toMatch(/^\S.*\S$/);
    },
  },
  {
    // decision 24: the focus ring of More sits inside the tab, so the bar does not cut it
    name: `/cases/${SAMPLE.caseRefPath} (More button focused)`,
    path: `/cases/${SAMPLE.caseRefPath}`,
    open: async (page) => {
      const bar = page.getByRole("navigation", { name: "Case Sections" });
      const more = bar.getByRole("button", { name: "More" });
      await more.focus();
      await page.keyboard.press("ArrowDown");
      await page.getByRole("menu").waitFor();
      await page.keyboard.press("Escape");
      await expect(more).toBeFocused();
      const fit = await more.evaluate((el) => {
        const nav = el.closest("nav")!;
        const b = el.getBoundingClientRect();
        const n = nav.getBoundingClientRect();
        const style = getComputedStyle(el);
        return {
          inside: b.top >= n.top + nav.clientTop - 0.5 && b.bottom <= n.top + nav.clientTop + nav.clientHeight + 0.5,
          offset: parseFloat(style.outlineOffset),
          width: parseFloat(style.outlineWidth),
        };
      });
      expect(fit.inside, "the focused More lies inside the bar").toBe(true);
      expect(fit.offset, "the ring is drawn inside the box").toBeLessThanOrEqual(-fit.width);
    },
  },
  {
    // design assistant, decision 11: the court-record view as opened from a citation of the reader's own answer
    name: `/assistant/orders/${SAMPLE.orderId} (court record from a citation)`,
    path: `/assistant/orders/${SAMPLE.orderId}?m=${SAMPLE.messageId}`,
    open: async (page) => {
      await page.getByRole("link", { name: "Open the Order" }).waitFor();
    },
  },
  // design assistant-polish, decision 16: an answer holding its markers (no inline list, no side panel), one source
  // opened from its marker, and every source of the answer from "Sources (n)"; decision 15: a quick fact
  {
    name: `/cases/${SAMPLE.caseRefPath}/assistant (answer with references)`,
    path: `/cases/${SAMPLE.caseRefPath}/assistant`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Source S1:/ }).first().waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/assistant (source dialog)`,
    path: `/cases/${SAMPLE.caseRefPath}/assistant`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Source S1:/ }).first().click();
      await page.getByRole("dialog", { name: "Source S1" }).waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/assistant (sources of this answer)`,
    path: `/cases/${SAMPLE.caseRefPath}/assistant`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Sources \(\d+\)$/ }).first().click();
      await page.getByRole("dialog", { name: "Sources of This Answer" }).waitFor();
    },
  },
  {
    // design assistant-ollama-work: the court answers moved to the My Cases tab (My Work opens by default)
    name: "/assistant?tab=my-cases (quick fact from the case record)",
    path: "/assistant?tab=my-cases",
    open: async (page) => {
      await page.getByText("From the Case Record").first().waitFor();
    },
  },
  {
    // design assistant-ollama-work, decisions 2 and 4: the three tabs and an answered My Work question (the count first,
    // the rows in a table with case links, a row out of sight, as of and Open the Full List)
    name: "/assistant?tab=my-work (answered work question)",
    path: "/assistant?tab=my-work",
    open: async (page) => {
      await page.getByText("From Your Lists").first().waitFor();
      await page.getByRole("link", { name: "Open the Full List" }).first().waitFor();
    },
  },
  {
    // design assistant-ollama-work, decision 1: the case tab without its scope switch, the line and Open the Assistant
    name: `/cases/${SAMPLE.caseRefPath}/assistant (Open the Assistant)`,
    path: `/cases/${SAMPLE.caseRefPath}/assistant`,
    open: async (page) => {
      await page.getByRole("link", { name: "Open the Assistant" }).waitFor();
    },
  },
  // design research-index-portal, decision 22: the Research Index section, the Search Filters, the act suggestions, an
  // answer with removed sentences, the cited passage, a withheld answer, the meaning search unavailable and the
  // court-record view with its passage
  {
    // design system-health-tabs, decision 24: the section moved to AI and Search, its details behind Show Details
    name: "/data/ai-search (research index building)",
    path: "/data/ai-search#research-index",
    variant: "research-building",
    open: async (page) => {
      const section = page.getByRole("region", { name: "Research Index", exact: true });
      await section.getByRole("progressbar", { name: "Coverage" }).waitFor();
      await section.getByText("Show Details").click();
      await section.getByRole("table", { name: "Earlier Models" }).waitFor();
      await section.scrollIntoViewIfNeeded();
    },
  },
  {
    name: "/data/ai-search (research index counts timed out)",
    path: "/data/ai-search#research-index",
    variant: "research-timed-out",
    open: async (page) => {
      const section = page.getByRole("region", { name: "Research Index", exact: true });
      await section.getByText("Show Details").click();
      await section.getByText("Some counts took too long to read and are left out; press Refresh to try again.").waitFor();
      await expect(section.getByRole("progressbar")).toHaveCount(0);
    },
  },
  {
    name: "/assistant?tab=court-orders (search filters open)",
    path: "/assistant?tab=court-orders&forms=judgment,final&against_state=1&cites=(2006)%204%20SCC%201&from=2024-01-01&to=2025-12-31",
    variant: "research-filters",
    open: async (page) => {
      await page.getByRole("button", { name: "Search Filters (4)" }).click();
      await page.getByRole("group", { name: "Search Filters" }).getByRole("checkbox", { name: "Judgment" }).waitFor();
      await page.getByRole("button", { name: "Clear All" }).waitFor();
    },
  },
  {
    name: "/assistant?tab=court-orders (act suggestions open)",
    path: "/assistant?tab=court-orders",
    variant: "research-filters",
    open: async (page) => {
      await page.getByRole("button", { name: "Search Filters" }).click();
      const act = page.getByRole("combobox", { name: "Act" });
      await act.click();
      await act.fill("assam");
      await page.getByRole("option", { name: /Assam Land Revenue Regulation, 1886/ }).waitFor();
    },
  },
  {
    name: "/assistant?tab=court-orders (answer with removed sentences)",
    path: "/assistant?tab=court-orders",
    variant: "research-answer",
    open: async (page) => {
      await page.getByText("ASLMS Removed 2 Sentences").waitFor();
      await page.getByText("Found by words only this time: the meaning search did not answer in time.").waitFor();
      await page.getByRole("list", { name: "Asked with These Filters" }).waitFor();
      await page.getByRole("button", { name: /^Sources \(\d+\)$/ }).first().click();
      const list = page.getByRole("dialog", { name: "Sources of This Answer" });
      await list.getByText("Text Has Changed").first().waitFor();
      await list.getByText("The same words are in 3 other orders.").waitFor();
    },
  },
  {
    name: "/assistant?tab=court-orders (source dialog with passage)",
    path: "/assistant?tab=court-orders",
    variant: "research-answer",
    open: async (page) => {
      await page.getByRole("button", { name: /^Source S1:/ }).first().click();
      const dialog = page.getByRole("dialog", { name: "Source S1" });
      await dialog.getByText("Underlined: words the answer quotes.").waitFor();
      await dialog.locator("mark[data-kind=quote]").first().waitFor();
    },
  },
  {
    name: "/assistant?tab=my-cases (withheld answer)",
    path: "/assistant?tab=my-cases",
    variant: "research-withheld",
    open: async (page) => {
      await page.getByText("ASLMS held back the model's answer: most of its sentences were not found in the records they cite.").waitFor();
      await page.getByText(/How much of it is built could not be read just now/).waitFor();
    },
  },
  {
    name: "/assistant?tab=my-cases (meaning search unavailable)",
    path: "/assistant?tab=my-cases",
    variant: "research-unavailable",
    open: async (page) => {
      await page.getByText(/The meaning search is not available right now/).waitFor();
      await page.getByRole("button", { name: "Search Filters" }).waitFor();
    },
  },
  {
    name: `/assistant/orders/${SAMPLE.orderId} (court record with passage)`,
    path: `/assistant/orders/${SAMPLE.orderId}?m=${SAMPLE.messageId}&s=S1`,
    variant: "research-answer",
    open: async (page) => {
      await page.getByRole("heading", { name: "The Cited Passage" }).waitFor();
      await page.locator("mark[data-kind=passage]").first().waitFor();
    },
  },
  // design similar-and-summaries-portal, decision 25: the AI Summary tab, the order block, Similar Cases, Find Cases Like
  // This, the chosen cases, the court record from similar cases and the AI Summaries section of Data Collection
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (current)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    open: async (page) => {
      await page.getByRole("heading", { name: "Directions to the State" }).waitFor();
      await page.getByText("ASLMS Removed 2 Sentences").waitFor();
      await page.getByRole("button", { name: "Versions (3)" }).waitFor();
      await page.locator("summary", { hasText: "Orders Not Read for This Summary (2)" }).click();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (out of date, refreshing)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    variant: "summary-refreshing",
    open: async (page) => {
      await page.getByText("Out of Date, Refreshing").waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (writing)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    variant: "summary-writing",
    open: async (page) => {
      await page.getByText(/ASLMS is writing this case's summary/).waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (switched off, none)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    variant: "summary-off-none",
    open: async (page) => {
      await page.getByText("AI Summaries Are Switched Off").waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (switched off, version held)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    variant: "summary-off-held",
    open: async (page) => {
      await page.getByText("Switched Off", { exact: true }).waitFor();
      await page.getByRole("heading", { name: "What the Case Is About" }).waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (withheld)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    variant: "summary-withheld",
    open: async (page) => {
      await page.getByText("The summary could not be written. ASLMS will try again.").waitFor();
      await page.getByRole("link", { name: "Open the Orders Tab" }).waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (history shortened)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    variant: "summary-shortened",
    open: async (page) => {
      await page.getByText("ASLMS Left Out 2 Sentences on Earlier Orders").waitFor();
      await page.getByText("ASLMS Removed 2 Sentences").waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (source dialog with passage)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Source S2:/ }).first().click();
      const dialog = page.getByRole("dialog", { name: /^Source S2:/ });
      await dialog.getByRole("heading", { name: "The Passage This Sentence Cites" }).waitFor();
      await dialog.locator("mark[data-kind=passage]").first().waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary (versions open)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary`,
    open: async (page) => {
      await page.getByRole("button", { name: "Versions (3)" }).click();
      await page.getByRole("dialog", { name: "Versions of This AI Summary" }).getByRole("table", { name: "Versions" }).waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/summary?version= (older version)`,
    path: `/cases/${SAMPLE.caseRefPath}/summary?version=0192a3b4-0000-7000-8000-000000000501`,
    open: async (page) => {
      await page.getByText(/You are reading version 1 of 3/).waitFor();
      await page.getByRole("link", { name: "Back to the Current Summary" }).waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/orders (AI summary under What the Order Says)`,
    path: `/cases/${SAMPLE.caseRefPath}/orders`,
    open: async (page) => {
      await page.locator("summary", { hasText: "What the Order Says" }).nth(1).click();
      const block = page.getByRole("region", { name: "AI Summary of This Order" }).first();
      await block.getByText("AI Summary: Check Against the Order", { exact: true }).waitFor();
      await block.scrollIntoViewIfNeeded();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/similar (ready)`,
    path: `/cases/${SAMPLE.caseRefPath}/similar`,
    open: async (page) => {
      const table = page.getByRole("table", { name: "Similar Cases" });
      await table.getByText("Court Record Only").first().waitFor();
      await table.getByText("Matched on Case Details").waitFor();
      await table.getByText("Against the State (Read by Rule)").first().waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/similar (passage dialog)`,
    path: `/cases/${SAMPLE.caseRefPath}/similar`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Show the Passage: / }).first().click();
      const dialog = page.getByRole("dialog", { name: /^Matching Passage: / });
      await dialog.locator("mark[data-kind=passage]").first().waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/similar (nothing to compare)`,
    path: `/cases/${SAMPLE.caseRefPath}/similar`,
    variant: "similar-no-vector",
    open: async (page) => {
      await page.getByText("Nothing to Compare Yet").waitFor();
    },
  },
  {
    name: "/assistant?tab=court-orders (find cases like this results)",
    path: "/assistant?tab=court-orders&forms=judgment",
    variant: "find-results",
    open: async (page) => {
      await page.getByRole("button", { name: "Find Cases Like This" }).click();
      const dialog = page.getByRole("dialog", { name: "Find Cases Like This" });
      await dialog.getByLabel("Describe the Issue").fill("Regularisation of contractual teachers engaged under a State scheme");
      await dialog.getByRole("button", { name: "Find Cases", exact: true }).click();
      await dialog.getByRole("table", { name: "Similar Cases" }).waitFor();
      await dialog.getByText("Found by words only this time: the meaning search did not answer in time.").waitFor();
    },
  },
  {
    name: "/assistant?tab=court-orders&cases= (asking about chosen cases)",
    path: `/assistant?tab=court-orders&cases=${CHOSEN.one},${CHOSEN.two}`,
    variant: "chosen-cases",
    init: async (page) => {
      await page.addInitScript((store) => {
        try {
          window.sessionStorage.setItem("aslms:chosen-cases", store);
        } catch {
          // storage unavailable: the chip shows the count alone and the state fails on its own wait
        }
      }, JSON.stringify({ [CHOSEN.one]: { case_no: "WP(C)/12345/2025", year: 2025 }, [CHOSEN.two]: { case_no: "WP(C)/4101/2024", year: 2024 } }));
    },
    open: async (page) => {
      // exact: the chip's × is named "Remove filter 2 Chosen Cases" (decision 19: removable)
      await page.getByRole("button", { name: "2 Chosen Cases", exact: true }).click();
      await page.getByRole("list", { name: "2 Chosen Cases" }).waitFor();
      await page.getByRole("button", { name: "What did the court decide in these cases, and why?" }).waitFor();
    },
  },
  {
    name: `/assistant/orders/${SAMPLE.orderId}?similar_of= (court record from similar cases)`,
    path: `/assistant/orders/${SAMPLE.orderId}?similar_of=${SAMPLE.caseRefPath}`,
    open: async (page) => {
      await page.getByRole("link", { name: "Open the Order" }).first().waitFor();
    },
  },
  {
    name: "/data/ai-search#ai-summaries (ai summaries)",
    path: "/data/ai-search#ai-summaries",
    variant: "summaries-on",
    open: async (page) => {
      const section = page.getByRole("region", { name: "AI Summaries", exact: true });
      await section.getByRole("progressbar", { name: "Claimed Cases with a Current Summary" }).waitFor();
      await section.scrollIntoViewIfNeeded();
    },
  },
  {
    name: "/data/ai-search#ai-summaries (switched off)",
    path: "/data/ai-search#ai-summaries",
    variant: "summaries-off",
    open: async (page) => {
      const section = page.getByRole("region", { name: "AI Summaries", exact: true });
      await section.getByText("AI Summaries Are Switched Off on This Server").waitFor();
      await section.scrollIntoViewIfNeeded();
    },
  },
  // design precedent-notes-portal, decision 22: the Precedent Notes card, the Write dialog, the note page in each state,
  // its dialogs, Copy to Note, the court record from a precedent note and the Precedent Notes section of Data Collection
  {
    name: "/assistant?tab=court-orders (precedent notes list)",
    path: "/assistant?tab=court-orders",
    variant: "precedent-list",
    open: async (page) => {
      await page.getByRole("button", { name: "Write a Precedent Note" }).waitFor();
      await page.getByRole("button", { name: "Find Cases Like This" }).waitFor();
      // below 900 px the conversations column, and the card under it, show in place of the thread
      const back = page.getByRole("button", { name: "All Conversations" });
      if (await back.isVisible()) await back.click();
      const card = page.locator("[data-ui=precedent-notes]");
      await card.getByRole("button", { name: "Show More" }).waitFor();
      await card.getByText("Stopped Early").waitFor();
    },
  },
  {
    name: "/assistant?tab=court-orders (write a precedent note)",
    path: `/assistant?tab=court-orders&forms=judgment&outcomes=allowed&from=2024-01-01&cases=${CHOSEN.one}`,
    variant: "precedent-write",
    open: async (page) => {
      await page.getByRole("button", { name: "Write a Precedent Note" }).click();
      const dialog = page.getByRole("dialog", { name: "Write a Precedent Note" });
      await dialog.getByLabel("Issue").fill("Regularisation of contractual teachers engaged under a State scheme");
      await dialog.getByLabel("Cases at Most").selectOption("8");
      await dialog.getByText("Substantive Orders Only", { exact: true }).waitFor();
      await dialog.getByText("Chosen cases are not used: a note searches every court order.").waitFor();
      await dialog.getByText("You can ask for 4 more precedent notes today.").waitFor();
    },
  },
  {
    name: "/assistant?tab=court-orders (write a precedent note, one in progress)",
    path: "/assistant?tab=court-orders",
    variant: "precedent-busy",
    open: async (page) => {
      await page.getByRole("button", { name: "Write a Precedent Note" }).click();
      const dialog = page.getByRole("dialog", { name: "Write a Precedent Note" });
      await dialog.getByText("A precedent note of yours is being written. You can ask for another when it has finished.").waitFor();
      await expect(dialog.getByRole("button", { name: "Write the Note" })).toBeDisabled();
    },
  },
  {
    name: "/assistant?tab=court-orders (precedent notes, model not ready)",
    path: "/assistant?tab=court-orders",
    variant: "precedent-unavailable",
    open: async (page) => {
      await page.getByText(/The local model is not ready right now/).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (waiting)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-queued",
    open: async (page) => {
      await page.getByText("This note is waiting to be written. It is number 2 in the queue.").waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (not yours)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-not-yours",
    open: async (page) => {
      await page.getByText("This precedent note is not one of yours, or it does not exist.").waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (being written)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-writing",
    open: async (page) => {
      await page.getByRole("progressbar", { name: "Orders Read for This Note" }).waitFor();
      await page.getByText("Reading 4 of 12 Orders").first().waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (written)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    open: async (page) => {
      await page.getByRole("navigation", { name: "Years in This Note" }).waitFor();
      await page.getByText("ASLMS Removed 2 Sentences").first().waitFor();
      await page.getByText("This order's text has changed since the note was written.").waitFor();
      await page.getByRole("button", { name: "Read and Left Out (3)" }).click();
      await page.getByRole("table", { name: "Orders Read and Left Out" }).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (written, stopped early, words only)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-cut-short",
    open: async (page) => {
      await page.getByText(/^Stopped after 10 of 13 orders/).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (nothing found)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-no-match",
    open: async (page) => {
      await page.getByText("No Precedent Found").waitFor();
      await page.getByRole("table", { name: "Orders Read and Left Out" }).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (could not be written)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-failed",
    open: async (page) => {
      await page.getByText(/The local model did not start, so nothing was written\./).waitFor();
      await page.getByRole("button", { name: "Write Again" }).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (source dialog, own case)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Source 1: / }).first().click();
      const dialog = page.getByRole("dialog", { name: /^Source 1: / });
      await dialog.locator("mark[data-kind=passage]").first().waitFor();
      await dialog.getByRole("link", { name: "Open the Case" }).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (source dialog, court record only)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Source 4: / }).first().click();
      const dialog = page.getByRole("dialog", { name: /^Source 4: / });
      await dialog.getByRole("link", { name: "View the Court Record" }).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (versions open)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    open: async (page) => {
      await page.getByRole("button", { name: "Versions (2)" }).click();
      await page.getByRole("dialog", { name: "Versions of This Note" }).getByRole("table", { name: "Versions" }).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note}?version=1 (older version, newer being written)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}?version=1`,
    variant: "precedent-older",
    open: async (page) => {
      await page.getByText(/You are reading version 1 of 2/).waitFor();
      await page.getByText(/^Version 2 is being written/).waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (copy to note, choose a case)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-copy",
    open: async (page) => {
      await page.getByRole("button", { name: "Copy to Note" }).click();
      const dialog = page.getByRole("dialog", { name: "Copy This Note to a Case" });
      await dialog.getByRole("textbox", { name: "Find the Case" }).fill("wp(c)");
      await dialog.getByRole("button", { name: "Search", exact: true }).click();
      await dialog.getByRole("radio").first().waitFor();
    },
  },
  {
    name: `/assistant/precedent-notes/${PRECEDENT.note} (copy to note, brief copy)`,
    path: `/assistant/precedent-notes/${PRECEDENT.note}`,
    variant: "precedent-copy-brief",
    open: async (page) => {
      await page.getByRole("button", { name: "Copy to Note" }).click();
      const dialog = page.getByRole("dialog", { name: "Copy This Note to a Case" });
      await dialog.getByRole("textbox", { name: "Find the Case" }).fill("wp(c)");
      await dialog.getByRole("button", { name: "Search", exact: true }).click();
      await dialog.getByRole("radio").first().check();
      await dialog.getByRole("button", { name: "Continue" }).click();
      await page.getByText("The full note is longer than a case note may be. This brief copy leaves out the reasoning of each order.").waitFor();
    },
  },
  {
    name: `/assistant/orders/${SAMPLE.orderId}?precedent_version= (court record from a precedent note)`,
    path: `/assistant/orders/${SAMPLE.orderId}?precedent_version=${PRECEDENT.version}`,
    open: async (page) => {
      await page.getByRole("link", { name: "Open the Order" }).first().waitFor();
    },
  },
  {
    name: "/data/ai-search#precedent-notes (precedent notes)",
    path: "/data/ai-search#precedent-notes",
    variant: "precedent-on",
    open: async (page) => {
      const section = page.getByRole("region", { name: "Precedent Notes", exact: true });
      await section.getByText("Show Details").click();
      await section.getByText("Median Time Per Note").waitFor();
      await section.scrollIntoViewIfNeeded();
    },
  },
  {
    name: "/data/ai-search#precedent-notes (switched off)",
    path: "/data/ai-search#precedent-notes",
    variant: "precedent-off",
    open: async (page) => {
      const section = page.getByRole("region", { name: "Precedent Notes", exact: true });
      await section.getByText("Precedent Notes Are Switched Off on This Server").waitFor();
      await section.scrollIntoViewIfNeeded();
    },
  },
  // design system-health-tabs, decision 34: AI and Search all on, all off, the lists empty and a list timed out
  {
    name: "/data/ai-search (all on)",
    path: "/data/ai-search",
    variant: "ai-all-on",
    open: async (page) => {
      await page.getByRole("heading", { name: "Latest AI Summaries" }).waitFor();
      await page.getByRole("heading", { name: "Latest Precedent Notes" }).waitFor();
    },
  },
  {
    name: "/data/ai-search (all off)",
    path: "/data/ai-search",
    variant: "ai-all-off",
    open: async (page) => {
      await page.getByText("Meaning Search Is Switched Off on This Server").waitFor();
      await expect(page.getByRole("heading", { name: "Latest AI Summaries" })).toHaveCount(0);
    },
  },
  {
    name: "/data/ai-search (lists empty)",
    path: "/data/ai-search",
    variant: "ai-lists-empty",
    open: async (page) => {
      await page.getByText("No AI summary written yet.").waitFor();
      await page.getByText("Every chunk is indexed.").waitFor();
    },
  },
  {
    name: "/data/ai-search (a list timed out)",
    path: "/data/ai-search",
    variant: "ai-list-timeout",
    open: async (page) => {
      const list = page.getByRole("region", { name: "Latest AI Summaries" });
      await list.getByRole("button", { name: "Try Again" }).waitFor();
    },
  },
  {
    // design close-case, decision 19: Ready to Close on Your Task, the page's one primary
    name: `/cases/${CLOSE_CASES.ready.path} (Ready to Close)`,
    path: `/cases/${CLOSE_CASES.ready.path}`,
    open: async (page) => {
      await page.getByRole("button", { name: "Close Case" }).first().waitFor();
    },
  },
  {
    name: `/cases/${CLOSE_CASES.ready.path} (Close dialog open)`,
    path: `/cases/${CLOSE_CASES.ready.path}`,
    open: async (page) => {
      await page.getByRole("button", { name: "Close Case" }).first().click();
      await page.getByRole("dialog", { name: "Close This Case" }).waitFor();
    },
  },
  {
    name: `/cases/${CLOSE_CASES.closed.path} (closed, Reopen Case)`,
    path: `/cases/${CLOSE_CASES.closed.path}`,
    open: async (page) => {
      await page.getByText("Read the Closing Remark").first().waitFor();
      await page.getByRole("button", { name: "Reopen Case" }).first().waitFor();
    },
  },
  {
    name: `/cases/${CLOSE_CASES.closed.path} (Reopen dialog open)`,
    path: `/cases/${CLOSE_CASES.closed.path}`,
    open: async (page) => {
      await page.getByRole("button", { name: "Reopen Case" }).first().click();
      await page.getByRole("dialog", { name: "Reopen This Case" }).waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath} (send case, step 1)`,
    path: `/cases/${SAMPLE.caseRefPath}`,
    open: async (page) => {
      await page.getByRole("button", { name: "Send Case" }).first().click();
      await page.getByRole("dialog").first().waitFor();
    },
  },
  {
    // design claim-assign-wording, decision 3: the Assign dialog (from More Actions, present at every width), with a
    // department chosen so the Responsible Unit and Dealing Officer row shows
    name: `/cases/${SAMPLE.caseRefPath} (Assign dialog)`,
    path: `/cases/${SAMPLE.caseRefPath}`,
    open: async (page) => {
      await page.getByRole("button", { name: "More Actions" }).first().click();
      await page.getByRole("menuitem", { name: "Assign" }).click();
      const dialog = page.getByRole("dialog", { name: "Assign This Case" });
      await dialog.waitFor();
      const pick = dialog.getByLabel("For", { exact: true });
      if ((await pick.count()) > 0) {
        const value = await pick.locator("option").nth(1).getAttribute("value");
        if (value) await pick.selectOption(value);
      }
      await dialog.getByLabel("Dealing Officer").waitFor();
    },
  },
  {
    // design case-workspace-admin, decision 15: the remarks history on its own address
    name: `/cases/${SAMPLE.caseRefPath}?remarks=all (remarks panel)`,
    path: `/cases/${SAMPLE.caseRefPath}?remarks=all`,
    open: async (page) => {
      await page.getByRole("dialog", { name: "Remarks and Notes" }).waitFor();
      await page.getByText("Sent By", { exact: false }).first().waitFor();
    },
  },
  {
    // decision 8: below 1100 px the rail's cards sit under the header as collapsibles; every one opened
    name: `/cases/${SAMPLE.caseRefPath} (rail cards open)`,
    path: `/cases/${SAMPLE.caseRefPath}`,
    widths: [375, 768],
    open: async (page) => {
      const closed = page.locator("[data-rail='stacked'] button[aria-expanded='false']");
      await page.locator("[data-rail='stacked']").waitFor();
      for (let i = 0; i < 6 && (await closed.count()) > 0; i += 1) await closed.first().click();
    },
  },
  {
    // design portal-ui-polish-2, decision 28: the Office Picker open in the Users toolbar
    name: "/admin/users (Office Picker open)",
    path: "/admin/users",
    open: async (page) => {
      await page.getByRole("combobox", { name: "Office" }).click();
      await page.getByRole("listbox", { name: "Offices" }).waitFor();
    },
  },
  {
    // decision 27: More Filters open, with Include Logins Without an Active Office
    name: "/admin/users (More Filters open)",
    path: "/admin/users",
    open: async (page) => {
      await page.getByRole("button", { name: /^More Filters/ }).click();
      await page.getByLabel("Include Logins Without an Active Office").waitFor();
    },
  },
  {
    // decisions 31 and 34: the User Details modal on its own address, the Offices tab
    name: "/admin/users/<id> (User Details, Offices tab)",
    path: `/admin/users/${SAMPLE.userId}?tab=offices`,
    open: async (page) => {
      await page.getByRole("dialog").first().waitFor();
      await page.getByRole("list", { name: "Offices" }).waitFor();
    },
  },
  {
    // decision 34: an office card's Actions menu, End Membership last and in red
    name: "/admin/users/<id> (Actions menu open)",
    path: `/admin/users/${SAMPLE.userId}?tab=offices`,
    open: async (page) => {
      await page.getByRole("button", { name: /^Actions for / }).first().click();
      await page.getByRole("menuitem", { name: "End Membership" }).waitFor();
    },
  },
  {
    // decision 42: Recommended From Cause Lists beside the codes, each code with its picker and Map
    name: "/admin/mapping/codes (Recommended From Cause Lists)",
    path: "/admin/mapping/codes",
    open: async (page) => {
      await page.getByRole("complementary", { name: "Recommended From Cause Lists" }).waitFor();
      await page.getByRole("button", { name: /^Map / }).first().waitFor();
    },
  },
  {
    // design list-search, decisions 9-11: every unmapped code, three pages of 100 loaded inside the panel's box
    name: "/admin/mapping/codes (Recommended From Cause Lists: 300 of 1,066 loaded)",
    path: "/admin/mapping/codes",
    open: async (page) => {
      const panel = page.getByRole("complementary", { name: "Recommended From Cause Lists" });
      await panel.getByText("1,066 codes not mapped").waitFor();
      for (const shown of ["Showing 200 of 1,066", "Showing 300 of 1,066"]) {
        await panel.getByRole("button", { name: "Show 100 More" }).click();
        await panel.getByText(shown).waitFor();
      }
    },
  },
  {
    // design list-search, decision 39: Sort By Code, the toolbar naming the order
    name: "/admin/mapping/codes (Recommended: sorted by Code)",
    path: "/admin/mapping/codes",
    open: async (page) => {
      const panel = page.getByRole("complementary", { name: "Recommended From Cause Lists" });
      await panel.getByText("1,066 codes not mapped").waitFor();
      await panel.getByRole("combobox", { name: "Sort By" }).selectOption("code");
      await panel.getByText(/Sorted by Code, A to Z/).waitFor();
    },
  },
  {
    // design list-search, decision 11: a search with no match, with Clear Search
    name: "/admin/mapping/codes (Recommended: no matches)",
    path: "/admin/mapping/codes",
    open: async (page) => {
      const panel = page.getByRole("complementary", { name: "Recommended From Cause Lists" });
      await panel.getByText("1,066 codes not mapped").waitFor();
      await panel.getByRole("searchbox", { name: "Search Recommended Codes" }).fill("zzzz nothing");
      await panel.getByText("No matches for “zzzz nothing”.").waitFor();
    },
  },
  {
    // design list-search, decisions 13 and 33: the Counsel Codes sorted by Office (the Sort By select at 375 px)
    name: "/admin/mapping/codes (Counsel Codes sorted by Office)",
    path: "/admin/mapping/codes",
    open: async (page) => {
      const table = page.getByRole("table", { name: "Counsel Codes" });
      await table.waitFor();
      // the codes' own toolbar is the section's first; the Recommended panel below has a Sort By of its own
      const select = page.locator("section[aria-label='Counsel Codes'] [data-ui='list-toolbar']").first().getByRole("combobox", { name: "Sort By" });
      if ((await select.count()) > 0) await select.selectOption("office");
      else await table.getByRole("button", { name: "Office" }).click();
      await page.getByText(/Sorted by Office, A to Z/).first().waitFor();
    },
  },
  {
    // design case-inbox-simplify, decision 25: the row menu of the table's last row shows in full, over the page, not cut
    // at the table's bottom edge (the menu-clipped check measures each item)
    name: "/admin/mapping/codes (row menu on the last row)",
    path: "/admin/mapping/codes",
    open: async (page) => {
      const table = page.getByRole("table", { name: "Counsel Codes" });
      await table.waitFor();
      const buttons = table.getByRole("button", { name: /^More actions for / });
      await buttons.last().scrollIntoViewIfNeeded();
      await buttons.last().click();
      await page.getByRole("menu").waitFor();
    },
  },
  {
    // design list-search, decision 14: the keywords searched in the browser
    name: "/admin/mapping/keywords (search typed)",
    path: "/admin/mapping/keywords",
    open: async (page) => {
      await page.getByRole("table", { name: "Keywords and Name Patterns" }).or(page.getByText("Nothing here yet.")).first().waitFor();
      const box = page.getByRole("searchbox", { name: "Search Words" });
      if (await box.isVisible().catch(() => false)) await box.fill("education");
    },
  },
  {
    // design list-search, decision 17: Search Words on the first row of My Cases
    name: "/inbox/my-cases (Search Words on the first row)",
    path: "/inbox/my-cases",
    open: async (page) => {
      await page.getByLabel(/^Words/).first().waitFor();
    },
  },
  {
    // design list-search, round 2: Department sorted by Case Number, the header marked and the order line naming it
    name: "/inbox/department (sorted by Case Number)",
    path: "/inbox/department?sort=case_no&dir=asc",
    open: async (page) => {
      await page.locator("tbody tr").first().waitFor();
      await page.getByText("Sorted by Case Number, In Number Order").first().waitFor();
    },
  },
  {
    // design list-search, round 2: the pool sorted by Best Score (the Sort By select where the table is cards)
    name: "/claim/pool (sorted by Best Score)",
    path: "/claim/pool?sort=best_score&dir=desc",
    open: async (page) => {
      await page.getByRole("table", { name: "Unclaimed Pool" }).or(page.getByText("Nothing waiting")).first().waitFor();
      await page.getByRole("group", { name: "List Order" }).or(page.getByText("Nothing waiting")).first().waitFor();
    },
  },
  {
    // design list-search, round 2: a word search sorted by Next Hearing; Sort By always shows (the hearing is in the cell)
    name: "/search?q=… (sorted by Next Hearing)",
    path: "/search?q=kumar&sort=next_hearing&dir=asc",
    open: async (page) => {
      const order = page.getByRole("group", { name: "List Order" });
      await order.or(page.getByText(/No case matches|No cases match/)).first().waitFor();
    },
  },
  {
    // design list-search, round 3: Admin Tickets searched on the server and sorted by Department, both in the address
    name: "/admin/tickets (search and sort)",
    path: "/admin/tickets?status=all&q=TKT&sort=department&dir=asc",
    open: async (page) => {
      await page.getByRole("table", { name: "Tickets" }).or(page.getByText(/No matches for/)).first().waitFor();
    },
  },
  {
    // design list-search, decision 20: the Offices tree filtered in the browser, each match with its parents and marked
    name: "/admin/offices (tree search)",
    path: "/admin/offices",
    open: async (page) => {
      await page.getByRole("navigation", { name: "Office Tree" }).or(page.getByText("Nothing here yet.")).first().waitFor();
      const box = page.getByRole("searchbox", { name: "Search Offices" });
      if (await box.isVisible().catch(() => false)) await box.fill("education");
    },
  },
  {
    // design list-search, decision 34: the Audit Log at Oldest First, the order line naming it
    name: "/audit (Oldest First)",
    path: "/audit?dir=asc",
    open: async (page) => {
      await page.getByText("Sorted by When, Oldest First").first().or(page.getByText("No entries match these filters.")).first().waitFor();
    },
  },
  {
    // design list-search, decision 22: Find in This Report with the totals line, and a section sorted by a header
    name: "/reports/pending-cases (find and a sorted section)",
    path: "/reports/pending-cases?find=court",
    open: async (page) => {
      await page.getByRole("searchbox", { name: "Find in This Report" }).waitFor();
      const header = page.locator("table thead button").nth(1);
      if (await header.isVisible().catch(() => false)) await header.click();
    },
  },
  {
    // design list-search, round 4: Search Parties and Advocates filters both tables in the browser
    name: "/cases/[ref]/parties (search)",
    path: `${CASE}/parties`,
    variant: "case-tab-search",
    open: async (page) => {
      const box = page.getByRole("searchbox", { name: "Search Parties and Advocates" });
      await box.waitFor();
      await box.fill("party number");
      await page.getByText(/ of \d+ names/).first().waitFor();
    },
  },
  {
    // design list-search, round 4: the Documents tab sorted by Name from Sort By (always shown: Uploaded On has no column)
    name: "/cases/[ref]/documents (sorted by Name)",
    path: `${CASE}/documents`,
    open: async (page) => {
      const sortBy = page.getByRole("combobox", { name: "Sort By" });
      await sortBy.or(page.getByText("No Documents Yet")).first().waitFor();
      if (await sortBy.isVisible().catch(() => false)) {
        await sortBy.selectOption("name");
        await page.getByText("Sorted by Name, A to Z").first().waitFor();
      }
    },
  },
  {
    // design list-search, round 4: a notes search with nothing found, the no-match state with Clear Search
    name: "/cases/[ref]/notes (no matches)",
    path: `${CASE}/notes`,
    variant: "case-tab-search",
    open: async (page) => {
      const box = page.getByRole("searchbox", { name: "Search Notes" });
      await box.waitFor();
      await box.fill("no such words");
      await page.getByText("No matches for “no such words”.").waitFor();
    },
  },
  {
    // decision 25: two switches changed, so the Save bar counts them
    name: `/admin/access/${SAMPLE.userType} (two switches changed, Save bar)`,
    path: `/admin/access/${SAMPLE.userType}`,
    open: async (page) => {
      const switches = page.locator("button[role='switch']:not([disabled])");
      await switches.first().waitFor();
      await switches.nth(0).click();
      await switches.nth(1).click();
      await page.getByText("2 unsaved changes").waitFor();
    },
  },
  {
    // design portal-motion, decision 15: the confirmation toast at the bottom right, above the bottom bar on phones
    name: "/ (confirmation toast)",
    path: "/",
    init: withFlash(FLASH_SENT),
    open: async (page) => {
      await hoverToast(page, FLASH_SENT);
    },
  },
  {
    // design control-spacing-sweep, decisions 17 and 19: a toast showing over the list closes when a person opens a row's
    // case modal (only the query string changes); the overlap kind skips fixed layers, so the state asserts it itself
    name: "/claim/recommended (toast closed by the case modal)",
    path: "/claim/recommended",
    init: withFlash(FLASH_CLAIMED),
    open: async (page) => {
      await hoverToast(page, FLASH_CLAIMED);
      await page.getByRole("row", { name: /^Open details of / }).first().click();
      await page.getByRole("dialog").first().waitFor();
      await expect(page.getByRole("group", { name: FLASH_CLAIMED })).toBeHidden();
    },
  },
  {
    // design portal-motion, decisions 7 and 15: the Save bar state with the toast risen above the bar
    name: `/admin/access/${SAMPLE.userType} (toast above the Save bar)`,
    path: `/admin/access/${SAMPLE.userType}`,
    init: withFlash(FLASH_SAVED),
    open: async (page) => {
      // held first, so the 6 s timer cannot run out while the switches load; leaving it starts the 6 s again
      await hoverToast(page, FLASH_SAVED);
      const switches = page.locator("button[role='switch']:not([disabled])");
      await switches.first().waitFor();
      await switches.nth(0).click();
      await switches.nth(1).click();
      await page.getByText("2 unsaved changes").waitFor();
      await hoverToast(page, FLASH_SAVED);
    },
  },
  {
    // design portal-ui-polish-2, decisions 21-24: Layout B on the Cause List with More Filters open (List Type, Court)
    name: "/causelist (More Filters open)",
    path: `/causelist?date=${SAMPLE.causelistDate}&bench_id=${SAMPLE.benchId}`,
    open: async (page) => {
      await page.getByRole("button", { name: /^More Filters/ }).click();
      await page.getByLabel("List Type").waitFor();
    },
  },
  {
    // decision 25: the View Cause List modal on its own address, the Printed Entries tab
    name: "/causelist (View Cause List modal, Printed Entries)",
    path: `/causelist?date=${SAMPLE.causelistDate}&bench_id=${SAMPLE.benchId}&view=${SAMPLE.benchId}&vtab=entries`,
    open: async (page) => {
      await page.getByRole("dialog").first().waitFor();
      await page.getByRole("dialog").getByRole("table").first().waitFor();
    },
  },
  {
    // decision 25: the same modal on the Original PDF tab (the list chooser, Download and the browser's viewer)
    name: "/causelist (View Cause List modal, Original PDF)",
    path: `/causelist?date=${SAMPLE.causelistDate}&bench_id=${SAMPLE.benchId}&view=${SAMPLE.benchId}&vtab=pdf`,
    open: async (page) => {
      await page.getByRole("dialog").first().waitFor();
      await page.getByRole("dialog").locator("iframe").waitFor();
    },
  },
  {
    // design causelist-pdf-access, decisions 3 and 4: All Benches with the note and View PDF / Download PDF on each list
    // heading of the entries
    name: "/causelist (All Benches, note and heading PDF links)",
    path: `/causelist?date=${SAMPLE.causelistDate}`,
    open: async (page) => {
      await page.getByText(/publishes a separate cause list for each bench, each with its own original PDF/).waitFor();
      await page.getByRole("link", { name: /^View the Original PDF of / }).first().waitFor();
    },
  },
  {
    // decisions 1 and 2: View Cause List with All Benches opens Choose a Bench
    name: "/causelist (Choose a Bench open)",
    path: `/causelist?date=${SAMPLE.causelistDate}`,
    open: async (page) => {
      await page.getByRole("button", { name: "View Cause List" }).click();
      await page.getByRole("dialog", { name: /^Choose a Bench · / }).getByRole("table").waitFor();
    },
  },
  {
    // decision 2: Original PDF in the chooser opens the View Cause List modal on its Original PDF tab
    name: "/causelist (Choose a Bench, Original PDF)",
    path: `/causelist?date=${SAMPLE.causelistDate}`,
    open: async (page) => {
      await page.getByRole("button", { name: "View Cause List" }).click();
      const chooser = page.getByRole("dialog", { name: /^Choose a Bench · / });
      await chooser.getByRole("button", { name: /^Open the Original PDF of / }).first().click();
      await page.waitForURL((u) => u.searchParams.get("view") === SAMPLE.benchId && u.searchParams.get("vtab") === "pdf");
      await page.getByRole("dialog").locator("iframe").waitFor();
    },
  },
  {
    // decisions 21-23: Search on Layout B (Search For as the hero)
    name: "/search (Layout B)",
    path: "/search",
    open: async (page) => {
      await page.getByRole("search", { name: "Filters" }).waitFor();
      await page.getByLabel("Search For").waitFor();
    },
  },
  {
    // decisions 23 and 28: the Audit Log on Layout B with the Office Picker open
    name: "/audit (Layout B with the Office Picker open)",
    path: "/audit",
    open: async (page) => {
      await page.getByRole("combobox", { name: "Office" }).click();
      await page.getByRole("listbox", { name: "Offices" }).waitFor();
    },
  },
  {
    // design portal-ui-polish-2, decision 13: Edit Name on the user-type page (the sample type has the 80-character name)
    name: `/admin/access/${SAMPLE.userType} (Edit Name dialog)`,
    path: `/admin/access/${SAMPLE.userType}`,
    open: async (page) => {
      await page.getByRole("button", { name: "Edit Name" }).click();
      await page.getByRole("dialog", { name: "Edit Name" }).waitFor();
    },
  },
  {
    // design office-head-picker, decision 11: New Office with a Department kind, the head section (a heading and a row)
    name: "/admin/offices/new (Department, head section)",
    path: "/admin/offices/new",
    open: async (page) => {
      await page.getByLabel("Kind").selectOption("department");
      await page.getByRole("region", { name: "Head of the Department" }).waitFor();
    },
  },
  {
    // decision 2: the User Picker open, with an offices line, a No Office Yet option and a greyed option
    name: "/admin/offices/new (User Picker open)",
    path: "/admin/offices/new",
    open: async (page) => {
      await page.getByLabel("Kind").selectOption("department");
      await page.getByRole("combobox", { name: "Person" }).fill("ri");
      await page.getByRole("listbox", { name: "People" }).getByRole("option").first().waitFor();
    },
  },
  {
    // design office-head-picker-followups, decision 5: the search failed (the fixture answers 500), so the list says
    // so with Try Again under it, never "No person matches"; the note and the button fit the list at 375 px
    name: "/admin/offices/new (User Picker search failed)",
    path: "/admin/offices/new",
    open: async (page) => {
      await page.getByLabel("Kind").selectOption("department");
      await page.getByRole("combobox", { name: "Person" }).fill("fail");
      await page.getByRole("listbox", { name: "People" }).getByText("The search did not work.").waitFor({ timeout: 15_000 });
      await page.getByRole("button", { name: "Try Again" }).waitFor();
    },
  },
  {
    // decision 10: the Reactivate dialog with the same head section (`?reactivate=1` opens it)
    name: `/admin/offices/${SAMPLE.officeCode} (Reactivate dialog)`,
    path: `/admin/offices/${SAMPLE.officeCode}?reactivate=1`,
    open: async (page) => {
      await page.getByRole("dialog", { name: "Reactivate" }).waitFor();
      await page.getByRole("dialog").getByRole("combobox", { name: "Person" }).waitFor();
    },
  },
  {
    // decision 9: the head-change request with the Incoming Head picker
    name: "/admin/tickets/new (Incoming Head)",
    path: `/admin/tickets/new?department=${SAMPLE.officeCode}&operation=set`,
    open: async (page) => {
      await page.getByRole("combobox", { name: "Incoming Head" }).waitFor();
    },
  },
  {
    // decision 15: New User for a new e-mail with No Office Yet ticked (`?no_office=1`)
    name: "/admin/users/new (No Office Yet ticked)",
    path: "/admin/users/new?no_office=1&return=%2Fadmin%2Foffices%2Fnew",
    open: async (page) => {
      await page.getByLabel("E-mail").fill("new.head@assam.gov.in");
      await page.getByRole("button", { name: "Check E-mail" }).click();
      await page.getByLabel("No Office Yet").waitFor();
    },
  },
  {
    // decision 17: the Users list with More Filters' No Office Yet on
    name: "/admin/users (No Office Yet filter)",
    path: "/admin/users?no_office=true",
    open: async (page) => {
      // a filter set under More Filters opens the panel on arrival (design portal-ui-polish-2-admin, `Users.tsx`), so
      // the button is pressed only while the panel is closed; pressing it again would close it
      const more = page.getByRole("button", { name: /^More Filters/ });
      await more.waitFor();
      if ((await more.getAttribute("aria-expanded")) !== "true") await more.click();
      await page.getByLabel("No Office Yet").waitFor();
    },
  },
  // design data-collection-redesign, round 1: the Overview live and Automatic Collection's dialogs and forms
  {
    name: "data-overview-running",
    path: "/data/overview",
    open: async (page) => {
      await page.getByRole("heading", { name: "Right Now" }).waitFor();
      await page.getByRole("table", { name: "Month by Month" }).waitFor();
    },
  },
  {
    name: "data-automatic-start-new",
    path: "/data/automatic",
    open: async (page) => {
      await page.getByRole("button", { name: "Start a Load" }).click();
      const dialog = page.getByRole("dialog", { name: "Start a Load" });
      await dialog.getByLabel("From").fill("2025-02-01");
      await dialog.getByLabel("To").fill("2025-02-05");
      await dialog.getByRole("button", { name: "Check These Dates" }).click();
      await dialog.getByRole("button", { name: "Start Load" }).waitFor();
    },
  },
  {
    name: "data-automatic-start-nothing-new",
    path: "/data/automatic",
    open: async (page) => {
      await page.getByRole("button", { name: "Start a Load" }).click();
      const dialog = page.getByRole("dialog", { name: "Start a Load" });
      await dialog.getByLabel("From").fill("2025-01-01");
      await dialog.getByLabel("To").fill("2025-01-05");
      await dialog.getByRole("button", { name: "Check These Dates" }).click();
      await dialog.getByText(/Nothing new to fetch/).waitFor();
    },
  },
  {
    name: "data-automatic-pause-dialog",
    path: "/data/automatic",
    open: async (page) => {
      await page.getByRole("button", { name: "Pause" }).click();
      await page.getByRole("dialog", { name: "Pause the Past-Months Collection" }).getByLabel(/Why Pause It/).fill("quota for searches");
    },
  },
  {
    name: "data-automatic-priority",
    path: "/data/automatic",
    open: async (page) => {
      const form = page.getByRole("form", { name: "What Goes First" });
      await form.scrollIntoViewIfNeeded();
      await form.getByLabel(/^Reason/).fill("verification of the order");
    },
  },
  {
    name: "data-automatic-no-department-names",
    path: "/data/automatic#department-names",
    open: async (page) => {
      await page.getByText(/No department names are registered yet/).waitFor();
    },
  },
  // design data-collection-redesign, round 2: Problems and Fixes with every section, and System Health's Court Calls
  {
    name: "data-problems-all-sections",
    path: "/data/problems",
    open: async (page) => {
      await page.getByRole("heading", { name: /^Failed Fetches/ }).waitFor();
      await page.getByRole("table", { name: "Failed Fetches" }).waitFor();
      await page.getByRole("table", { name: "Cases Without Details" }).waitFor();
      await page.getByRole("table", { name: "Orders Not Available or Failed" }).waitFor();
      await page.getByRole("table", { name: "Documents Without Searchable Text" }).waitFor();
      await page.getByRole("table", { name: "Order Reading Checks" }).waitFor();
    },
  },
  // design order-sections, decision 19: What the Order Says opened on an interim order and on a judgment
  {
    name: `/cases/${SAMPLE.caseRefPath}/orders (What the Order Says, interim order)`,
    path: `/cases/${SAMPLE.caseRefPath}/orders`,
    open: async (page) => {
      await page.locator("summary", { hasText: "What the Order Says" }).first().click();
      const region = page.getByRole("region", { name: "What the Order Says" }).first();
      await region.locator("mark").first().waitFor();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath}/orders (What the Order Says, judgment)`,
    path: `/cases/${SAMPLE.caseRefPath}/orders`,
    open: async (page) => {
      await page.locator("summary", { hasText: "What the Order Says" }).nth(1).click();
      const region = page.getByRole("region", { name: "What the Order Says" }).first();
      // the reading's own term: the AI summary block under it (design similar-and-summaries-portal, decision 9) has a
      // part heading of the same words
      await region.getByRole("term").filter({ hasText: "Directions to the State" }).waitFor();
      await region.scrollIntoViewIfNeeded();
    },
  },
  // design order-sections-review-advisories, decision 15: an order whose text could not be taken from its PDF
  {
    name: `/cases/${SAMPLE.caseRefPath}/orders (What the Order Says, text could not be read)`,
    path: `/cases/${SAMPLE.caseRefPath}/orders`,
    open: async (page) => {
      await page.locator("summary", { hasText: "What the Order Says" }).nth(2).click();
      await page.getByText("Text Could Not Be Read", { exact: true }).waitFor();
    },
  },
  // design napix-window-per-family, decision 9: System Health's District Court Allowance card and Automatic
  // Collection's District Court line, with figures and with no District Court reading
  {
    name: "system-dc-allowance (figures)",
    path: "/system/district-court",
    variant: "dc-figures",
    open: async (page) => {
      // design system-health-tabs, decision 13: the card leads the District Court APIs tab
      const card = page.locator("section", { has: page.getByRole("heading", { name: "District Court Allowance" }) }).last();
      await card.getByRole("table", { name: "District Court Window Resets" }).waitFor();
      await card.scrollIntoViewIfNeeded();
    },
  },
  {
    name: "system-dc-allowance (no calls)",
    path: "/system/district-court",
    variant: "dc-none",
    open: async (page) => {
      // design system-health-tabs, decision 13: the card leads the District Court APIs tab
      const card = page.locator("section", { has: page.getByRole("heading", { name: "District Court Allowance" }) }).last();
      await card.getByText("No District Court Calls in the Last 6 Hours").waitFor();
      await card.scrollIntoViewIfNeeded();
    },
  },
  {
    name: "data-automatic-dc-line (known)",
    path: "/data/automatic",
    variant: "dc-figures",
    open: async (page) => {
      await page.getByText("District Court: 982 calls left, resets about 15:02").waitFor();
    },
  },
  {
    name: "data-automatic-dc-line (not known yet)",
    path: "/data/automatic",
    variant: "dc-none",
    open: async (page) => {
      await page.getByText("District Court: Not Known Yet").waitFor();
    },
  },
  {
    name: "system-court-calls",
    path: "/system/calls",
    open: async (page) => {
      const section = page.getByRole("region", { name: "Court Calls" });
      await section.getByRole("table", { name: "Court Call Log" }).waitFor();
      await section.scrollIntoViewIfNeeded();
    },
  },
  // design data-collection-redesign, round 3: Collect Now's progress and result (through Show Items, as the checker never
  // acts), the two checks, the bulk request using the allowance and Stop's dialog
  {
    name: "data-collect-one-case-progress",
    path: "/data/collect",
    open: async (page) => {
      const card = page.getByRole("region", { name: "Requests" });
      await card.getByRole("button", { name: "Show Items" }).nth(1).click();
      await page.getByRole("dialog").getByRole("region", { name: "Collection Progress" }).waitFor();
    },
  },
  {
    name: "data-collect-one-case-result",
    path: "/data/collect",
    open: async (page) => {
      const card = page.getByRole("region", { name: "Requests" });
      await card.getByRole("button", { name: "Show Items" }).nth(2).click();
      await page.getByRole("dialog").getByRole("list", { name: "Result" }).waitFor();
    },
  },
  {
    name: "data-collect-day-check",
    path: "/data/collect",
    open: async (page) => {
      const form = page.getByRole("form", { name: "All Cases Listed on a Day" });
      await form.scrollIntoViewIfNeeded();
      await form.getByLabel("Date").fill("2025-01-06");
      await form.getByRole("button", { name: "Check This Day" }).click();
      await page.getByText("Lists on That Day").waitFor();
    },
  },
  {
    name: "data-collect-list-check",
    path: "/data/collect",
    open: async (page) => {
      const form = page.getByRole("form", { name: "Several Cases" });
      await form.scrollIntoViewIfNeeded();
      await form.getByLabel(/Cases, One Per Line/).fill("GAHC010129772026\nGAHC019999992025\nWP(C) 999/2025");
      await form.getByRole("button", { name: "Check List" }).click();
      await page.getByRole("table", { name: "Several Cases" }).waitFor();
    },
  },
  {
    name: "data-collect-bulk-running",
    path: "/data/collect",
    open: async (page) => {
      const card = page.getByRole("region", { name: "Requests" });
      await card.getByText("Using the Whole Allowance").waitFor();
      await card.getByRole("button", { name: "Stop Using Everything" }).waitFor();
    },
  },
  {
    name: "data-collect-stop-dialog",
    path: "/data/collect",
    open: async (page) => {
      await page.getByRole("region", { name: "Requests" }).getByRole("button", { name: "Stop Using Everything" }).click();
      await page.getByRole("dialog", { name: "Stop Using the Whole Allowance" }).waitFor();
    },
  },
  // design data-collection-redesign, round 4: Update From the Court on the case page and in the claim modal (the check
  // never presses it; a running update comes from the case's own `court_data`)
  {
    name: "case-update-button",
    path: CASE,
    variant: "case-complete",
    open: async (page) => {
      const card = page.getByRole("region", { name: "Court Record" }).first();
      await card.waitFor();
      // below 1100 px the rail's cards are collapsibles, this one closed while no update runs
      const summary = card.locator("button[aria-expanded='false']");
      if ((await summary.count()) > 0) await summary.first().click();
      await card.getByRole("button", { name: "Update From the Court" }).waitFor();
      await card.getByText(/Last updated from the court/).waitFor();
    },
  },
  {
    name: "case-incomplete",
    path: `${CASE}/orders`,
    variant: "case-incomplete",
    open: async (page) => {
      await page.locator("[data-court-incomplete]").first().waitFor();
      await expect(page.getByRole("button", { name: "Fetch Order" })).toHaveCount(2);
      await page.getByRole("button", { name: "Try Again" }).waitFor();
    },
  },
  {
    name: "case-update-running",
    path: CASE,
    variant: "case-update-running",
    open: async (page) => {
      const panel = page.getByRole("region", { name: "Updating From the Court" }).first();
      await panel.waitFor();
      await panel.getByText(/12 of 40 stored/).waitFor();
      await page.getByText(/hourly limit is used up/).first().waitFor();
    },
  },
  {
    name: "claim-modal-incomplete",
    path: `/claim/recommended?case=${SAMPLE.caseRefPath}`,
    variant: "claim-incomplete",
    open: async (page) => {
      const dialog = page.getByRole("dialog").first();
      await dialog.waitFor();
      await dialog.locator("[data-court-incomplete]").waitFor();
      await dialog.getByRole("button", { name: "Update From the Court" }).waitFor();
    },
  },
  // design next-hearing-highlight: the next hearing badge in every band, as a table at 1280 px and as cards below
  {
    name: "/inbox/my-cases (next hearing bands)",
    path: "/inbox/my-cases",
    open: async (page) => {
      for (const band of ["today", "tomorrow", "week", "later", "passed", "none", "disposed"]) {
        await page.locator(`[data-band="${band}"]`).first().waitFor();
      }
      await expect(page.locator('[data-band="today"]').first()).toBeVisible();
      await expect(page.locator('[data-band="passed"]').first()).toBeVisible();
      // design next-date-direct: an around row and a row whose order differs from the court
      await expect(page.locator('[data-kind="around"]').first()).toBeVisible();
      await expect(page.locator('[data-differs="true"]').first()).toBeVisible();
    },
  },
  {
    name: "/ (upcoming hearings bands)",
    path: "/",
    open: async (page) => {
      const list = page.getByRole("list", { name: "Upcoming Hearings" });
      await list.waitFor();
      await expect(list.locator('[data-band="today"]').first()).toBeVisible();
      await expect(list.locator('[data-band="tomorrow"]').first()).toBeVisible();
    },
  },
  {
    name: `/cases/${SAMPLE.caseRefPath} (next hearing header and next date from orders)`,
    path: `/cases/${SAMPLE.caseRefPath}`,
    open: async (page) => {
      await expect(page.getByRole("region", { name: "Case Summary" }).locator('[data-band="tomorrow"]').first()).toBeVisible();
      await expect(page.getByRole("region", { name: "Case Summary" }).locator('[data-differs="true"]').first()).toBeVisible();
      const card = page.getByRole("region", { name: "Next Date From Orders" });
      await card.scrollIntoViewIfNeeded();
      // design portal-screen-fixes-work, decision 10: the date in use is a plain line in the card, not a badge
      await expect(card.locator("[data-reading-line]").first()).toBeVisible();
      await expect(card.locator("[data-band]")).toHaveCount(0);
    },
  },
  // design state-insights, round 2 (decisions 31 to 35): the Insights page, its export dialog and View As Table, the
  // department view, an empty selection, Insights Groups and Names in Cause Titles (no loading state: the check waits
  // for the network to go quiet, so a request that never answers cannot be photographed)
  {
    name: "/insights (State, default)",
    path: "/insights",
    open: async (page) => {
      const width = page.viewportSize()?.width ?? 0;
      await page.getByRole("button", { name: /Contempt Cases/ }).waitFor();
      await page.getByRole("heading", { name: "What Kind of Cases, and How Old" }).waitFor();
      await page.getByRole("table", { name: "Cases in This Selection" }).waitFor();
      // design state-insights-followups, decision 9: one chart column in the shell's phone layout (375 and 768 px), two
      // with the sidebar (1,024 and 1,280 px), counted by the distinct left edges of the chart grid's children
      const grid = page.locator('[data-insights-grid="charts"]');
      await grid.waitFor();
      const edges = await grid.evaluate((el) => {
        const lefts = [...el.children].map((c) => Math.round(c.getBoundingClientRect().left));
        return [...new Set(lefts)].length;
      });
      expect(edges, `chart columns at ${width} px`).toBe(width < 820 ? 1 : 2);
    },
  },
  {
    name: "/insights?kind=contempt&next=within_7 (two chips)",
    path: "/insights?kind=contempt&next=within_7",
    open: async (page) => {
      await page.getByRole("button", { name: "Remove filter Kind: Contempt" }).waitFor();
      await page.getByRole("button", { name: "Remove filter Next Hearing: In the Next 7 Days" }).waitFor();
      await expect(page.getByRole("button", { name: /Contempt Cases/ })).toHaveAttribute("aria-pressed", "true");
    },
  },
  {
    name: "/insights (department view)",
    path: "/insights?scope=department&department=EDU",
    open: async (page) => {
      await page.getByRole("heading", { name: "By Unit" }).waitFor();
      await expect(page.getByRole("heading", { name: "Department Scorecard" })).toHaveCount(0);
    },
  },
  {
    name: "/insights (empty selection)",
    path: "/insights?counsel=NOTHING",
    open: async (page) => {
      await page.getByText("No case matches this selection.").first().waitFor();
    },
  },
  {
    name: "/insights (export dialog)",
    path: "/insights",
    open: async (page) => {
      await page.getByRole("button", { name: "Export PDF" }).click();
      const dialog = page.getByRole("dialog", { name: "Export the Case List" });
      await dialog.getByText(/The PDF holds the first 2,000 of 18,830 cases/).waitFor();
    },
  },
  {
    name: "/insights (View As Table)",
    path: "/insights",
    open: async (page) => {
      // the innermost section holding the heading is the card (the page's sections hold every card)
      const card = page.locator("section", { has: page.getByRole("heading", { name: "By Department", exact: true }) }).last();
      await card.getByRole("button", { name: "View As Table" }).click();
      await card.getByRole("table", { name: "By Department" }).waitFor();
    },
  },
  // design state-insights-followups (row 315): a shared link fitted to a department-only viewer (decision 7) and the
  // Compliance cell that keeps the department and Claimed (decision 6)
  {
    name: "/insights?scope=state&kind=contempt (department viewer, link fitted)",
    path: "/insights?scope=state&kind=contempt",
    variant: "insights-department-viewer",
    open: async (page) => {
      await page.getByText("The view in this link is not open to you, so your own view is shown: Department of School Education, Government of Assam, Dispur.").waitFor();
      await page.getByRole("button", { name: "Clear Filters" }).waitFor();
      await page.getByRole("button", { name: "Remove filter Kind: Contempt" }).waitFor();
      await page.getByRole("heading", { name: "By Unit" }).waitFor();
    },
  },
  {
    name: "/insights?dept=HEALTH&band=claimed (department viewer, filters left out)",
    path: "/insights?dept=HEALTH&band=claimed",
    variant: "insights-department-viewer",
    open: async (page) => {
      await page.getByText("Filters in this link that do not apply to this view were left out.").waitFor();
      await page.getByRole("button", { name: "Clear Filters" }).waitFor();
      await page.getByRole("heading", { name: "By Unit" }).waitFor();
    },
  },
  {
    name: "/insights?dept=EDU&band=claimed&compliance=overdue (Compliance cell pressed)",
    path: "/insights?dept=EDU&band=claimed&compliance=overdue",
    open: async (page) => {
      await page.getByRole("button", { name: "Remove filter Compliance: Overdue" }).waitFor();
      await page.getByRole("button", { name: /^Remove filter .* · Claimed$/ }).waitFor();
      const card = page.locator("section", { has: page.getByRole("heading", { name: "Compliance with Court Directions", exact: true }) }).last();
      await card.scrollIntoViewIfNeeded();
      await card.getByRole("button", { name: "View As Table" }).click();
      const cell = card.getByRole("button", { name: /^Remove the filter .* · Overdue$/ });
      await expect(cell).toHaveAttribute("aria-pressed", "true");
    },
  },
  {
    name: "/admin/insights-groups?tab=family (Kinds of Case)",
    path: "/admin/insights-groups?tab=family",
    open: async (page) => {
      await page.getByRole("combobox", { name: "Group for MC" }).waitFor();
    },
  },
  {
    name: "/admin/mapping/title-names (Map fills the form)",
    path: "/admin/mapping/title-names",
    open: async (page) => {
      const panel = page.getByRole("complementary", { name: "Unmapped Names" });
      await panel.getByRole("button", { name: "Map FINANCE (TAXATION)" }).click();
      await expect(page.getByRole("form", { name: "Add a Name" }).getByRole("textbox", { name: "Printed Name" })).toHaveValue("FINANCE (TAXATION)");
    },
  },
  // design general-requests, round 2 (decisions 25 and 27): My Requests and Raise a Request as an officer, the request
  // page for each reader (the Super Administrator, the department's handler, the requester with a resolution and the
  // Head of Department alerted after 30 days), an action dialog, and both queues of Administration's General Requests
  {
    name: "/requests (officer, Open)",
    path: "/requests",
    variant: "requests-officer",
    open: async (page) => {
      await page.getByRole("table", { name: "Requests" }).waitFor();
      await page.getByRole("navigation", { name: "Request Sections" }).getByRole("link", { name: /^Resolved/ }).waitFor();
    },
  },
  {
    name: "/requests (Raise a Request, New User)",
    path: "/requests",
    variant: "requests-officer",
    open: async (page) => {
      await page.getByRole("button", { name: "Raise a Request" }).click();
      const dialog = page.getByRole("dialog", { name: "Raise a Request" });
      await dialog.getByRole("option", { name: "New User" }).waitFor({ state: "attached" });
      await dialog.getByLabel(/Kind of Request/).selectOption("new_user");
      await dialog.getByText("The Person to Be Added (Optional)").waitFor();
      await dialog.getByText(/It will go to the Department Administrator of/).waitFor();
    },
  },
  {
    name: `/requests/${SAMPLE.requestRefPath} (Super Administrator, track)`,
    path: `/requests/${SAMPLE.requestRefPath}`,
    open: async (page) => {
      await page.getByRole("list", { name: "Track" }).waitFor();
      await page.getByRole("button", { name: "Send Back to Department Administrator" }).waitFor();
    },
  },
  {
    name: `/requests/${SAMPLE.requestRefPath} (department handler, Forward dialog)`,
    path: `/requests/${SAMPLE.requestRefPath}`,
    variant: "requests-dept-admin",
    open: async (page) => {
      await page.getByRole("link", { name: "Open New User Form" }).waitFor();
      await page.getByRole("button", { name: "Forward to Super Administrator" }).click();
      const dialog = page.getByRole("dialog", { name: "Forward to Super Administrator" });
      await dialog.getByText("The person who raised this request will see this remark.").waitFor();
    },
  },
  {
    name: `/requests/${SAMPLE.requestRefPath} (requester, resolved)`,
    path: `/requests/${SAMPLE.requestRefPath}`,
    variant: "requests-resolved",
    open: async (page) => {
      await page.getByRole("button", { name: "Close Request" }).waitFor();
      await page.getByRole("button", { name: "Reopen" }).waitFor();
    },
  },
  {
    name: `/requests/${SAMPLE.requestRefPath} (Head of Department, read-only)`,
    path: `/requests/${SAMPLE.requestRefPath}`,
    variant: "requests-head",
    open: async (page) => {
      await page.getByText("You Were Alerted Because This Request Has Been Open For 30 Days.").waitFor();
      await page.getByRole("list", { name: "Track" }).waitFor();
      await expect(page.getByRole("region", { name: "Actions" })).toHaveCount(0);
    },
  },
  {
    name: "/admin/requests (State level)",
    path: "/admin/requests",
    open: async (page) => {
      await page.getByRole("table", { name: "Waiting by Department" }).waitFor();
      await page.getByRole("table", { name: "Waiting with Me" }).waitFor();
    },
  },
  {
    name: "/admin/requests?tab=done (department, Resolved and Closed)",
    path: "/admin/requests?tab=done",
    variant: "requests-dept-admin",
    open: async (page) => {
      await page.getByRole("table", { name: "Resolved and Closed" }).waitFor();
      await page.getByLabel("Status").waitFor();
    },
  },
  // design manual-case-entry, decision 55 (round 5): Enter a Case at each step and outcome, a manual case page with its
  // rail, Entry Record, dialogs and a court record found later, the Case Chain, and Courts and Forums
  ...ENTRY_STATES,
  ...IMPORT_STATES,
];

test.describe("interaction states", () => {
  for (const state of STATES) {
    test(state.name, async ({ page }) => {
      const width = widthOf(page);
      test.skip(!!state.widths && !state.widths.includes(width), "not at this width");
      const run = await watch(page, state.name, width, !!state.public, state.activity, state.variant);
      await state.init?.(page);
      const visit = await run(async () => {
        await page.goto(state.path);
        await settle(page);
        await state.open(page);
      });
      const screenshot = await shoot(page, state.name, width);
      await writeBoxes(page, state.name, width);
      writeResult({ name: state.name, width, screenshot, redirect: null, findings: visit.findings });
      expect(visit.findings, JSON.stringify(visit.findings, null, 2)).toEqual([]);
    });
  }
});
