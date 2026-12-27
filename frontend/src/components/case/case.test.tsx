import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CaseDetail, CaseOwnershipView, DocumentItem, Note, Ownership, OwnershipActions, Permission } from "@/lib/api/types";
import { caseDetail as detail } from "@/test/caseDetail";
import { resetNav } from "@/test/nav";
import { browserApi, expectDataTable, json, makeMe, PRIMARY_SELECTOR, renderWithClient, type BrowserCall, toastStatus } from "@/test/render";
import { CustodyTab } from "@/components/workflow/CustodyTab";

import { CaseFrame } from "./CaseFrame";
import { Details } from "./Details";
import { Documents } from "./Documents";
import { Hearings } from "./Hearings";
import { Links } from "./Links";
import { Notes } from "./Notes";
import { Orders } from "./Orders";
import { courtNext, orderNext } from "@/test/nextHearing";
import { Rail } from "./Rail";

import { Overview } from "./Overview";
import { Parties } from "./Parties";
import { Timeline } from "./Timeline";

const REF = "ASLMS-GHC-CASE-2026-000001";
const BASE = `/cases/${REF}`;
const READ: Permission[] = ["cases.view_scope", "documents.view", "documents.download"];

function actions(extra: Partial<OwnershipActions> = {}): OwnershipActions {
  return {
    claim: false,
    claim_departments: [],
    dismiss: false,
    dismiss_departments: [],
    suggest: false,
    suggest_departments: [],
    allot: false,
    allot_departments: [],
    take_over: false,
    take_over_departments: [],
    stop_watching: false,
    stop_watching_departments: [],
    request_transfer: false,
    transfer_from: null,
    withdraw_transfer: false,
    decide_transfer: false,
    ...extra,
  };
}

function ownership(a: OwnershipActions, extra: Partial<CaseOwnershipView> = {}): CaseOwnershipView {
  return {
    primary: {
      id: "o-1",
      case: {} as CaseOwnershipView["watchers"][number]["case"],
      office_code: "EDU",
      role: "primary",
      status: "active",
      unit: { code: "EDU-DSE", name: "Secondary Education" },
      officer: { id: "u-8", full_name: "Officer Two" },
      claimed_at: "2026-09-01T10:00:00Z",
      allotted_at: null,
      released_at: null,
      release_reason: null,
    },
    watchers: [],
    recommendations: [],
    open_transfer: null,
    actions: a,
    ...extra,
  };
}

function me(functions: Permission[] = READ) {
  return makeMe(functions, "dept_admin", {
    memberships: [
      {
        id: "m-1",
        office: { code: "EDU", name: "Education", kind: "department" },
        department_code: "EDU",
        designation: null,
        role: "dept_admin",
        is_primary: true,
        is_active: true,
        functions,
      },
    ],
  });
}

function overviewRoutes(c: CaseDetail, own: CaseOwnershipView | Response, functions: Permission[] = READ) {
  return {
    "GET /me": me(functions),
    [`GET ${BASE}`]: c,
    [`GET ${BASE}/ownership`]: own,
    [`GET ${BASE}/listings`]: { items: [], total: 0 },
    [`GET ${BASE}/hearings`]: { items: [], total: 0 },
    [`GET ${BASE}/orders`]: { items: [], total: 0 },
  };
}

beforeEach(() => {
  resetNav(BASE);
});

// a test that fixes the clock for the hearing bands (design next-hearing-highlight) never leaks it into the next
afterEach(() => {
  vi.useRealTimers();
});

/** The Overview folds today's Ownership card under "Ownership and recommendations" (portal-ui-redesign, decision 24). */
async function openOwnership() {
  await userEvent.click(await screen.findByRole("button", { name: "Ownership and Recommendations" }));
}

describe("the frame", () => {
  it("a 404 shows one neutral message", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: json(404, { detail: "no such case" }) });
    renderWithClient(
      <CaseFrame caseRef={REF}>
        <p>body</p>
      </CaseFrame>,
    );
    expect(await screen.findByText("No such case, or you do not have access to it.")).toBeInTheDocument();
    expect(screen.queryByText("body")).toBeNull();
  });

  it("a provisional case says so and shows no CNR", async () => {
    const c = detail({
      identity: { ...detail().identity, cnr: null },
      portal: { ...detail().portal, is_provisional: true },
    });
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: c });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    expect(await screen.findByText("Provisional — No CNR Yet")).toBeInTheDocument();
    expect(screen.queryByText(/ASHC01/)).toBeNull();
  });

  it("a merged case links to the surviving case instead of tabs", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ merged_into_ref_no: "ASLMS/GHC/CASE/2026/000009" }) });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    expect(await screen.findByRole("link", { name: "Open ASLMS/GHC/CASE/2026/000009" })).toHaveAttribute(
      "href",
      "/cases/ASLMS-GHC-CASE-2026-000009",
    );
    expect(screen.queryByRole("navigation", { name: "Case Sections" })).toBeNull();
  });

  it("Fetch from the court shows only when not fetched and with cases.search_court", async () => {
    const api = browserApi({
      "GET /me": me([...READ, "cases.search_court"]),
      [`GET ${BASE}`]: detail({ dossier_status: "not_fetched" }),
      [`POST ${BASE}/fetch-court`]: {},
    });
    const { unmount } = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    await userEvent.click(await screen.findByRole("button", { name: "Fetch From the Court" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path === `${BASE}/fetch-court`)).toBe(true));
    unmount();
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ dossier_status: "not_fetched" }) });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    expect(await screen.findByText("Court details not yet fetched.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Fetch From the Court" })).toBeNull();
  });

  it("six tabs with counts and More (Parties, Linked cases, Journey and stage, Alerts, Details); no Case Assistant", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail() });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const tabs = await screen.findByRole("navigation", { name: "Case Sections" });
    expect(within(tabs).getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
    expect(within(tabs).getByRole("link", { name: "Hearings (7)" })).toHaveAttribute("href", `${BASE}/hearings`);
    expect(within(tabs).getByRole("link", { name: "Orders (5)" })).toBeInTheDocument();
    expect(within(tabs).getByRole("link", { name: "Documents (2)" })).toBeInTheDocument();
    expect(within(tabs).getByRole("link", { name: "Notes (4)" })).toBeInTheDocument();
    expect(within(tabs).getByRole("link", { name: "Timeline (12)" })).toBeInTheDocument();
    expect(within(tabs).queryByRole("link", { name: "Journey and Stage" })).toBeNull();
    await userEvent.click(within(tabs).getByRole("button", { name: "More" }));
    // design case-inbox-simplify, decision 23: the list mounts outside the scrolling tab bar
    const more = screen.getByRole("menu");
    expect(tabs.contains(more)).toBe(false);
    expect(within(more).getAllByRole("menuitem").map((m) => m.textContent)).toEqual([
      "Parties",
      "Linked Cases",
      "Journey and Stage",
      "Alerts",
      "Details",
    ]);
    expect(within(more).getByRole("menuitem", { name: "Journey and Stage" })).toHaveAttribute("href", `${BASE}/custody`);
    expect(within(more).getByRole("menuitem", { name: "Alerts" })).toHaveAttribute("href", `${BASE}/alerts`);
    expect(within(tabs).queryByRole("link", { name: /Assistant/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Hand over|Assistant/ })).toBeNull();
    expect(screen.getByRole("heading", { name: "WP(C)/1234/2026", level: 1 })).toBeInTheDocument();
  });

  it("the More menu shows the current tab's label when one of its tabs is open", async () => {
    resetNav(`${BASE}/custody`);
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail() });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const tabs = await screen.findByRole("navigation", { name: "Case Sections" });
    expect(within(tabs).getByRole("button", { name: "Journey and Stage" })).toHaveAttribute("aria-haspopup", "menu");
    expect(within(tabs).getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");
  });

  it("the summary header shows the five facts and the badges (case-workspace-admin, decision 9)", async () => {
    // 12:00 IST on Thursday 19 Nov 2026: the 20th is tomorrow (design next-hearing-highlight)
    vi.useFakeTimers({ now: new Date("2026-11-19T06:30:00Z"), toFake: ["Date"] });
    const c = detail({
      custody: { ...detail().custody!, holder_user: { id: "u-1", full_name: "Anita Sharma", designation: "Under Secretary" } },
      status: { ...detail().status, next_hearing_date: "2026-11-20" },
    });
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: c,
      [`GET ${BASE}/listings`]: {
        items: [{ list_date: "2026-11-20", court_no: "3", sr_no: 14, list_type: "daily", source: "causelist" }],
        total: 1,
      },
    });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const header = await screen.findByRole("region", { name: "Case Summary" });
    // the status label is the badge and the Status fact (hidden on phones)
    // design portal-screen-fixes-work, decision 6: the status shows once, as the badge beside the title
    expect(within(header).getAllByText("Pending")).toHaveLength(1);
    expect(await within(header).findByText("Your Department")).toBeInTheDocument();
    // the case is with the caller and overdue: "Overdue since <date>" in danger
    expect(await within(header).findByText("Overdue since 10 Oct 2026")).toBeInTheDocument();
    expect(within(header).getByText(/RAM KUMAR/)).toBeInTheDocument();
    const fact = (label: string) => within(header).getByText(label, { selector: "dt" }).nextElementSibling as HTMLElement;
    // the word first, then the weekday and date (owner, 23 Oct 2026), then the court and item of that day's listing
    const badge = () => fact("Next Hearing").querySelector("[data-band]");
    expect(badge()).toHaveAttribute("data-band", "tomorrow");
    expect(badge()).toHaveTextContent(/^Tomorrow · Fri, 20 Nov 2026$/);
    await waitFor(() => expect(within(fact("Next Hearing")).getByText("Court 3 · Item 14")).toHaveClass("muted"));
    expect(fact("With")).toHaveTextContent("Under Secretary, Secondary Education (you)");
    expect(fact("Stage")).toHaveTextContent("Reply Due");
    expect(fact("Owner Department")).toHaveTextContent("Education");
    expect(within(header).queryByText("Status", { selector: "dt" })).toBeNull();
    expect(within(header).getAllByRole("term").map((t) => t.textContent)).toEqual(["Next Hearing", "With", "Stage", "Owner Department"]);
    expect(within(header).queryByText("File is with")).toBeNull();
  });

  it("Action due shows only when the case is with the caller and has a due date (decision 9)", async () => {
    const mine = { ...detail().custody!, holder_user: { id: "u-1", full_name: "Anita Sharma", designation: "Under Secretary" } };
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ custody: { ...mine, overdue: false, overdue_days: 0, due_date: "2099-01-05" } }) });
    let view = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    let header = await screen.findByRole("region", { name: "Case Summary" });
    expect(await within(header).findByText("Action due 5 Jan 2099")).toBeInTheDocument();
    view.unmount();
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ custody: { ...mine, due_date: null, overdue: false } }) });
    view = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    header = await screen.findByRole("region", { name: "Case Summary" });
    expect(within(header).queryByText(/Action due|Overdue since/)).toBeNull();
    view.unmount();
    // with a colleague: no badge
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail() });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    header = await screen.findByRole("region", { name: "Case Summary" });
    expect(within(header).queryByText(/Action due|Overdue since/)).toBeNull();
  });

  it("another department's owner shows its name; the case is with a colleague; no owner says Not claimed", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail({
        ownership: { primary: { office_code: "HEALTH", office_name: "Health", unit: null, officer: null, claimed_at: "2026-09-01T10:00:00Z" }, watchers: [] },
      }),
    });
    const { unmount } = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const header = await screen.findByRole("region", { name: "Case Summary" });
    expect(within(header).getAllByText("Health")[0]).toHaveAttribute("title", "HEALTH");
    expect(within(header).queryByText("Your Department")).toBeNull();
    const fact = (label: string) => within(header).getByText(label, { selector: "dt" }).nextElementSibling as HTMLElement;
    expect(fact("With")).toHaveTextContent("SO, Secondary Education");
    expect(fact("With").firstElementChild).toHaveAttribute("title", "Officer One");
    unmount();
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ ownership: { primary: null, watchers: [] }, custody: null, stage: null }) });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const bare = await screen.findByRole("region", { name: "Case Summary" });
    const fact2 = (label: string) => within(bare).getByText(label, { selector: "dt" }).nextElementSibling as HTMLElement;
    expect(fact2("Owner Department")).toHaveTextContent("Not Claimed");
    expect(fact2("Stage")).toHaveTextContent("No stage set.");
    expect(fact2("With")).toHaveTextContent("—");
  });

  it("one primary action, picked from the flags: Send case, else Claim, else Accept transfer", async () => {
    const primaries = () => document.querySelectorAll("[data-variant='primary']");
    // Send case by custody.can_send; Recall case in More actions by can_recall
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail(), [`GET ${BASE}/ownership`]: ownership(actions({ claim: true, claim_departments: ["EDU"] })) });
    let view = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    let group = await screen.findByRole("group", { name: "Case Actions" });
    expect(within(group).getByRole("button", { name: "Send Case" })).toBeInTheDocument();
    expect(within(group).queryByRole("button", { name: "Claim" })).toBeNull();
    await waitFor(() => expect(within(group).getByRole("button", { name: "More Actions" })).toBeInTheDocument());
    await userEvent.click(within(group).getByRole("button", { name: "More Actions" }));
    expect(screen.getByRole("menuitem", { name: "Recall Case" })).toBeInTheDocument();
    // the claim that is not primary waits in the menu
    await waitFor(() => expect(screen.getByRole("menuitem", { name: "Claim" })).toBeInTheDocument());
    expect(primaries()).toHaveLength(1);
    view.unmount();
    // nothing to send: Claim is the primary
    const noSend = { ...detail().custody!, can_send: false, can_recall: false };
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail({ custody: noSend }),
      [`GET ${BASE}/ownership`]: ownership(actions({ claim: true, claim_departments: ["EDU"] }), { primary: null }),
    });
    view = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    group = await screen.findByRole("group", { name: "Case Actions" });
    expect(await within(group).findByRole("button", { name: "Claim" })).toBeInTheDocument();
    expect(within(group).queryByRole("button", { name: "Send Case" })).toBeNull();
    view.unmount();
    // nothing else: Accept transfer by decide_transfer
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail({ custody: noSend }),
      [`GET ${BASE}/ownership`]: ownership(actions({ decide_transfer: true }), {
        open_transfer: { id: "t-1", ref_no: "ASLMS-EDU-TRF-2026-000001", from_office_code: "HEALTH", to_office_code: "EDU", status: "requested", reason: "ours", requested_at: "2026-10-01T10:00:00Z" } as CaseOwnershipView["open_transfer"],
      }),
    });
    view = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    group = await screen.findByRole("group", { name: "Case Actions" });
    expect(await within(group).findByRole("button", { name: "Accept Transfer" })).toBeInTheDocument();
    view.unmount();
    // a reader with no action sees no button at all
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ custody: noSend }), [`GET ${BASE}/ownership`]: json(404, { detail: "no" }) });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    group = await screen.findByRole("group", { name: "Case Actions" });
    await new Promise((r) => setTimeout(r, 20));
    expect(within(group).queryAllByRole("button")).toHaveLength(0);
  });

  it("Add note, Upload and Set stage are the rail's Quick actions only; Enter next date sits in More actions (case-workspace-admin, decisions 9 and 12)", async () => {
    const noSend = { ...detail().custody!, can_send: false, can_recall: false };
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail({ custody: noSend, workflow: { note_mode: "permanent", upload: true, set_stage: true, next_dates: true, next_date_report: false, next_date_correct: false, close: false, reopen: false } }),
      "GET /workflow/codes": { note_kinds: [], pending_actions: [], stages: [], response_modes: [], custody_reasons: [], limits: { note_max_chars: 100, attachments_max_files: 2, note_drafts_max: 5 } },
    });
    const view = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const group = await screen.findByRole("group", { name: "Case Actions" });
    expect(within(group).queryByRole("button", { name: "Add Note" })).toBeNull();
    await userEvent.click(within(group).getByRole("button", { name: "More Actions" }));
    expect(screen.getAllByRole("menuitem").map((m) => m.textContent)).toEqual(["Enter Next Date"]);
    await userEvent.keyboard("{Escape}");
    // below 1100 px the Quick actions card is closed, its title line saying how many actions it holds
    const quick = screen.getByRole("region", { name: "Quick Actions" });
    await userEvent.click(within(quick).getByRole("button", { name: /Quick Actions\s*3 actions/ }));
    expect(within(quick).getAllByRole("button").slice(1).map((b) => b.textContent)).toEqual(["Add Note", "Upload a Document", "Set Stage"]);
    await userEvent.click(within(quick).getByRole("button", { name: "Add Note" }));
    const dialog = screen.getByRole("dialog", { name: "Add a Note" });
    expect(within(dialog).getByText("WP(C)/1234/2026")).toBeInTheDocument();
    expect(within(dialog).getByText(/becomes part of the case record at once/)).toBeInTheDocument();
    view.unmount();
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ custody: noSend }) });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const none = await screen.findByRole("group", { name: "Case Actions" });
    expect(screen.queryByRole("button", { name: "Add Note" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Quick Actions" })).toBeNull();
    expect(within(none).queryByRole("button", { name: "More Actions" })).toBeNull();
  });
});

describe("the overview and the ownership card", () => {
  it("Latest order and Recent activity, the folded parties and the basis line (portal-ui-redesign, decision 24)", async () => {
    const events = Array.from({ length: 5 }, (_, i) => ({
      type: "custody_moved",
      label: `Event ${i + 1}`,
      occurred_at: `2026-10-1${i}T10:00:00Z`,
      actor_name: "Edu Admin",
      payload: {},
    }));
    browserApi({
      ...overviewRoutes(detail(), ownership(actions())),
      [`GET ${BASE}/timeline`]: { items: events, total: 12 },
      [`GET ${BASE}/orders`]: {
        items: [
          { id: "o-1", order_no: "3", order_date: "2026-09-25", kind: "interim", order_judge_name: "X", download_status: "stored", document_id: "d-1", order_details: "Affidavit within four weeks.", is_reportable: null, date_judgement_pronounced: null, date_judgement_reserved: null },
        ],
        total: 1,
      },
    });
    renderWithClient(<Overview caseRef={REF} />);
    const latest = await screen.findByRole("region", { name: "Latest Order" });
    expect(await within(latest).findByText("Affidavit within four weeks.")).toBeInTheDocument();
    // design portal-names-and-labels, decision 28 (P4): the order kind by name
    expect(within(latest).getByText("Interim Order", { exact: false })).toBeInTheDocument();
    expect(within(latest).queryByText(/· interim$/)).toBeNull();
    // design portal-ui-kit-fixes, decision 22: the kit HeadLink, "View All" with the target named for screen readers
    expect(within(latest).getByRole("link", { name: "View All Orders" })).toHaveAttribute("href", `${BASE}/orders`);
    const recent = await screen.findByRole("region", { name: "Recent Activity" });
    const list = await within(recent).findByRole("list", { name: "Recent Activity" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(5);
    expect(within(recent).getByRole("link", { name: "View All Activity" })).toHaveAttribute("href", `${BASE}/timeline`);
    expect(within(recent).getByRole("link", { name: "View All Activity" })).toHaveTextContent("View All →");
    // the parties, advocates and acts are folded away until asked for
    const fold = within(latest).getByRole("button", { name: "Show Parties, Advocates and Acts" });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(fold);
    expect(fold).toHaveAttribute("aria-expanded", "true");
    expect(within(latest).getByText("A. Das")).toBeInTheDocument();
    expect(within(latest).getByText("SC,EDU")).toBeInTheDocument();
    expect(within(latest).getByText("Constitution of India, 226")).toBeInTheDocument();
    expect(within(latest).getByRole("link", { name: "+ 1 more" })).toHaveAttribute("href", `${BASE}/parties`);
    expect(screen.getByText("You see this case as: owning department")).toBeInTheDocument();
    // no custody or stage card on the Overview any more: those facts are in the summary header
    expect(screen.queryByRole("region", { name: "Custody" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Stage" })).toBeNull();
  });

  it("shows exactly the buttons whose actions flag is true, never a release", async () => {
    browserApi(
      overviewRoutes(
        detail(),
        ownership(actions({ allot: true, allot_departments: ["EDU"], request_transfer: true, transfer_from: "EDU" })),
      ),
    );
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    const card = await screen.findByRole("region", { name: "Ownership" });
    await within(card).findByRole("button", { name: "Assign" });
    const buttons = within(card).getAllByRole("button").map((b) => b.textContent);
    expect(buttons).toEqual(["Assign", "Request Transfer"]);
    expect(within(card).queryByRole("button", { name: /release|return|pool/i })).toBeNull();
  });

  it("OwnershipCard labels: Responsible unit and Dealing officer; an empty part is omitted (claim-assign-wording, decision 4)", async () => {
    const view = ownership(actions(), {
      watchers: [{ ...ownership(actions()).primary!, id: "o-2", role: "watcher", office_code: "HEALTH", unit: null, officer: null }],
    });
    browserApi(overviewRoutes(detail(), view));
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    const card = await screen.findByRole("region", { name: "Ownership" });
    const primary = (await within(card).findByText("Officer Two", { exact: false })).closest("li, p, div")!;
    expect(primary.textContent).toContain("Responsible unit Secondary Education");
    expect(primary.textContent).toContain("Dealing officer Officer Two");
    expect(card.textContent).not.toMatch(/allot/i);
    // the HEALTH watcher has neither: no label shows for it
    const labels = card.textContent!.match(/Responsible unit|Dealing officer/g) ?? [];
    expect(labels).toEqual(["Responsible unit", "Dealing officer"]);
  });

  it("claim with two departments asks which one", async () => {
    const api = browserApi({
      ...overviewRoutes(detail({ ownership: { primary: null, watchers: [] } }), ownership(actions({ claim: true, claim_departments: ["EDU", "HEALTH"] }), { primary: null })),
      [`POST ${BASE}/claim`]: json(201, {}),
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Claim" }));
    const dialog = screen.getByRole("dialog", { name: "Claim This Case" });
    const pick = within(dialog).getByLabelText("Claim For");
    expect(within(pick).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose a Department", "EDU", "HEALTH"]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Claim" }));
    expect(within(dialog).getByText("Choose a department.")).toBeInTheDocument();
    await userEvent.selectOptions(pick, "HEALTH");
    await userEvent.click(within(dialog).getByRole("button", { name: "Claim" }));
    await waitFor(() => expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({ office_code: "HEALTH" }));
  });

  it("claim by the super admin lists every department", async () => {
    browserApi({
      ...overviewRoutes(detail(), ownership(actions({ claim: true, claim_departments: null }), { primary: null })),
      "GET /custody/recipients": { departments: [{ code: "EDU", name: "Education" }, { code: "FIN", name: "Finance" }], items: [], units: [], total: 2 },
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Claim" }));
    const dialog = screen.getByRole("dialog", { name: "Claim This Case" });
    await waitFor(() => expect(within(dialog).getByRole("option", { name: "Finance" })).toBeInTheDocument());
    expect(within(dialog).getByRole("option", { name: "Education" })).toBeInTheDocument();
  });

  it("take over sends the department and the officer the screen showed", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ take_over: true, take_over_departments: ["EDU"] }))),
      [`POST ${BASE}/take-over`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Take Over" }));
    const dialog = screen.getByRole("dialog", { name: "Take Over This Case" });
    expect(within(dialog).getByText(/Officer Two is the dealing officer\. Take the case over\?/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Take Over" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({ office_code: "EDU", expected_officer_user_id: "u-8" }),
    );
  });

  it("stop watching needs a reason", async () => {
    const view = ownership(actions({ stop_watching: true, stop_watching_departments: ["EDU"] }), {
      primary: { ...ownership(actions()).primary!, office_code: "HEALTH" },
      watchers: [{ ...ownership(actions()).primary!, id: "o-2", role: "watcher", office_code: "EDU", officer: null, unit: null }],
    });
    const api = browserApi({ ...overviewRoutes(detail(), view), [`POST ${BASE}/stop-watching`]: {} });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Stop Watching" }));
    const dialog = screen.getByRole("dialog", { name: "Stop Watching This Case" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop Watching" }));
    expect(within(dialog).getByText("A reason is required.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.type(within(dialog).getByLabelText("Reason (Required)"), "no longer ours");
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop Watching" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({ office_code: "EDU", reason: "no longer ours" }),
    );
  });

  it("a transfer request sends stay_as_watcher and never offers the department it comes from", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ request_transfer: true, transfer_from: "EDU" }))),
      "GET /custody/recipients": { departments: [{ code: "EDU", name: "Education" }, { code: "HEALTH", name: "Health" }], items: [], units: [], total: 2 },
      [`POST ${BASE}/transfers`]: json(201, {}),
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Request Transfer" }));
    const dialog = screen.getByRole("dialog", { name: "Request a Transfer" });
    await waitFor(() => expect(within(dialog).getByRole("option", { name: "Health" })).toBeInTheDocument());
    expect(within(dialog).queryByRole("option", { name: "Education" })).toBeNull();
    await userEvent.selectOptions(within(dialog).getByLabelText("Department"), "HEALTH");
    await userEvent.type(within(dialog).getByLabelText("Reason (Required)"), "health matter");
    await userEvent.click(within(dialog).getByLabelText("Stay as a watcher after the transfer"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Request Transfer" }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({
        to_office_code: "HEALTH",
        reason: "health matter",
        stay_as_watcher: true,
      }),
    );
  });
});

describe("tabs", () => {
  it("orders are collapsible rows: Print and Download PDF by function, the PDF inline once, and the file state", async () => {
    browserApi({
      "GET /me": me(["cases.view_scope", "documents.view"]),
      [`GET ${BASE}/orders`]: {
        items: [
          { id: "o-1", order_no: "3", order_date: "2026-09-25", kind: "interim", order_judge_name: "X", download_status: "stored", document_id: "d-1", order_details: null, is_reportable: null, date_judgement_pronounced: null, date_judgement_reserved: null },
          { id: "o-2", order_no: "2", order_date: "2026-09-01", kind: "interim", order_judge_name: null, download_status: "pending", document_id: null, order_details: null, is_reportable: null, date_judgement_pronounced: null, date_judgement_reserved: null },
          { id: "o-3", order_no: "1", order_date: "2026-08-01", kind: "interim", order_judge_name: null, download_status: "not_available", document_id: null, order_details: null, is_reportable: null, date_judgement_pronounced: null, date_judgement_reserved: null },
        ],
        total: 3,
      },
    });
    renderWithClient(<Orders caseRef={REF} />);
    const rows = await screen.findAllByRole("button", { name: /interim/ });
    expect(rows).toHaveLength(3);
    // the date leads each row in the fixed column
    expect(within(rows[0]!).getByText("25 Sep 2026")).toBeInTheDocument();
    expect(screen.getByText("Judge: X")).toBeInTheDocument();
    expect(document.querySelector("iframe")).toBeNull();
    await userEvent.click(rows[0]!);
    const print = screen.getByRole("link", { name: "Print" });
    expect(print).toHaveAttribute("href", `/api/backend${BASE}/orders/o-1/file?disposition=inline`);
    expect(print).toHaveAttribute("target", "_blank");
    expect(screen.queryByRole("link", { name: "Download PDF" })).toBeNull(); // no documents.download
    expect(document.querySelectorAll("iframe")).toHaveLength(1);
    await userEvent.click(rows[1]!);
    expect(screen.getByText("fetch pending")).toBeInTheDocument();
    await userEvent.click(rows[2]!);
    expect(screen.getByText("not yet published")).toBeInTheDocument();
  });

  it("documents are grouped with the assistant and visibility badges", async () => {
    const doc = (id: string, group: string, extra: Partial<DocumentItem> = {}): DocumentItem =>
      ({
        id,
        doc_group: group,
        doc_type: "affidavit",
        doc_type_label: group === "court_record" ? "Order" : "Affidavit",
        doc_date: "2026-09-01",
        description: `${id} description`,
        original_filename: `${id}.pdf`,
        mime: "application/pdf",
        size_bytes: 2048,
        page_count: 3,
        uploaded_by: { name: "Edu Admin", office_code: "EDU", designation: null },
        office: null,
        visibility: "case_scope",
        assistant_available: group !== "internal",
        sourcetrace_status: group === "internal" ? "not_applicable" : "ingested",
        text_status: "extracted",
        archived_at: null,
        ...extra,
      }) as DocumentItem;
    const byGroup: Record<string, DocumentItem[]> = {
      court_record: [doc("d-1", "court_record")],
      court_filing: [],
      internal: [doc("d-2", "internal", { visibility: "private_to_office", mime: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" })],
    };
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/documents`]: (call: { url: string }) => {
        const g = new URL(call.url, "http://x").searchParams.get("group") ?? "";
        return { items: byGroup[g] ?? [], total: (byGroup[g] ?? []).length };
      },
    });
    renderWithClient(<Documents caseRef={REF} />);
    const orders = await screen.findByRole("region", { name: "Court Orders" });
    expect(within(orders).getByText("In Case Assistant")).toBeInTheDocument();
    const internal = screen.getByRole("region", { name: "Internal Documents" });
    expect(within(internal).getByText("Not Sent to SourceTrace")).toBeInTheDocument();
    expect(within(internal).getByText("Private to the Office")).toBeInTheDocument();
    expect(within(internal).queryByRole("link", { name: "View" })).toBeNull(); // Word: download only
    expect(within(internal).getByRole("link", { name: "Download" })).toHaveAttribute(
      "href",
      "/api/backend/documents/d-2/file?disposition=attachment",
    );
    expect(screen.queryByRole("region", { name: "Court Filings" })).toBeNull();
  });

  it("notes link corrections both ways and hide corrected notes on request", async () => {
    const note = (seq: number, extra: Partial<Note> = {}): Note =>
      ({
        id: `n-${seq}`,
        ref_no: `ASLMS/EDU/NOTE/2026/00000${seq}`,
        seq_no: seq,
        kind: "remark",
        kind_label: "Remark",
        body: `body ${seq}`,
        author: { name: "Edu Admin", designation: "Under Secretary", office_code: "EDU", role: "dept_admin" },
        created_at: "2026-10-01T10:00:00Z",
        visibility: "case_scope",
        attachments: [],
        supersedes: null,
        superseded_by: null,
        custody_leg_seq_no: null,
        drafted_at: null,
        ...extra,
      }) as Note;
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}/notes`]: (call: { url: string }) =>
        call.url.includes("include_superseded=false")
          ? { items: [note(2, { supersedes: { ref_no: "ASLMS/EDU/NOTE/2026/000001", seq_no: 1, created_at: "2026-10-20T11:00:00Z" } })], total: 1 }
          : {
              items: [
                note(1, { created_at: "2026-10-20T11:00:00Z", superseded_by: { ref_no: "ASLMS/EDU/NOTE/2026/000002", seq_no: 2, created_at: "2026-10-21T05:30:00Z" } }),
                note(2, { created_at: "2026-10-21T05:30:00Z", supersedes: { ref_no: "ASLMS/EDU/NOTE/2026/000001", seq_no: 1, created_at: "2026-10-20T11:00:00Z" } }),
                note(3, { supersedes: { ref_no: "ASLMS/EDU/NOTE/2026/000009", seq_no: 9, created_at: null } }),
              ],
              total: 3,
            },
    });
    renderWithClient(<Notes caseRef={REF} />);
    // design portal-screen-fixes-work, decision 14: a correction is named by its date (IST), as a link
    expect(await screen.findByRole("link", { name: /^Corrected by the note of 21\s+Oct\s+2026, 11:00$/ })).toHaveAttribute("href", "#note-2");
    // design portal-ui-kit-fixes, decision 14: the kind first as a <strong>, the visibility badge in the badges slot
    const head = document.querySelector("#note-1 [data-ui='item-head']") as HTMLElement;
    expect(head.firstElementChild!.firstElementChild!.tagName).toBe("STRONG");
    expect(head.firstElementChild!.firstElementChild!.textContent).toBe("Remark");
    expect(head.lastElementChild!.textContent).toBe("Everyone with the Case");
    expect(head.querySelector("[data-lead]")).toBeNull();
    expect(screen.getByRole("link", { name: /^Corrects the note of 20\s+Oct\s+2026, 16:30$/ })).toHaveAttribute("href", "#note-1");
    // an original the reader may not read: no date and no link
    const earlier = screen.getByText("Corrects an earlier note");
    expect(earlier.closest("a")).toBeNull();
    // no internal number in sight, the anchors stay
    expect(document.body.textContent).not.toMatch(/ASLMS\/EDU\/NOTE/);
    expect(document.getElementById("note-ASLMS-EDU-NOTE-2026-000001") ?? document.querySelector("[id*='NOTE-2026-000001']")).not.toBeNull();
    // the list sits in a card headed Notes, with the check in its head
    const card = screen.getByRole("heading", { name: "Notes" }).closest("section")!;
    expect(within(card).getByLabelText("Hide Corrected Notes")).toBeInTheDocument();
    expect(within(card).getByRole("list", { name: "Notes" })).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Hide Corrected Notes"));
    await waitFor(() => expect(screen.queryByText("body 1")).toBeNull());
    expect(api.calls.some((c) => c.url.includes("include_superseded=false"))).toBe(true);
  });

  it("the Details tab renders every block of the overview", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail() });
    renderWithClient(<Details caseRef={REF} />);
    for (const title of [
      "Identity",
      "Status",
      "Classification",
      "Place",
      "As Printed",
      "Acts and Sections",
      "Lower Courts",
      "Applications",
      "Objections",
      "Court Transfers",
      "Writ Information",
      "In the Portal",
    ]) {
      expect(await screen.findByRole("region", { name: title })).toBeInTheDocument();
    }
    expect(screen.getByText("G-17")).toBeInTheDocument(); // goshwara
    expect(screen.getByText("WA/5/2026")).toBeInTheDocument(); // writ information
    expect(screen.getByText("Index missing")).toBeInTheDocument(); // objections
    // design portal-names-and-labels, decisions 17-19 (P9): plain labels, coded values named, ids hidden by name
    for (const label of ["CNR", "Registration Number", "Filing Disposal Date", "Goshwara Number", "First Seen From"]) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    }
    expect(screen.queryByText("Reg no")).toBeNull();
    expect(screen.queryByText("Date filing disp")).toBeNull();
    expect(screen.queryByText("Case type id")).toBeNull();
    expect(screen.queryByText("Is tracked")).toBeNull();
    const status = screen.getByRole("region", { name: "Status" });
    expect(within(status).getByText("Pending")).toBeInTheDocument();
  });

  it("linked cases: hidden ones are text, the graph draws nodes and edges and says when truncated", async () => {
    const visibleCase = { id: "c-2", ref_no: "ASLMS/GHC/CASE/2026/000002", cnr: "ASHC010000022026", case_no_text: "WA/2/2026", is_provisional: false, petitioner_summary: null, respondent_summary: null, status: "pending", next_hearing_date: null, last_listed_on: null, last_listing: null };
    const hiddenCase = { ...visibleCase, id: "c-3", ref_no: "ASLMS/GHC/CASE/2026/000003", case_no_text: "WP(C)/3/2026" };
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail(),
      [`GET ${BASE}/links`]: {
        items: [
          { direction: "out", kind: "appeal", case: visibleCase, case_no_text: "WA/2/2026", cnr: visibleCase.cnr, filing_number_text: null, source: "dossier", visible: true },
          { direction: "in", kind: "connected", case: hiddenCase, case_no_text: "WP(C)/3/2026", cnr: null, filing_number_text: null, source: "causelist", visible: false },
        ],
      },
      [`GET ${BASE}/links/graph`]: {
        nodes: [
          { key: "c-1", case: { ...visibleCase, id: "c-1", ref_no: "ASLMS/GHC/CASE/2026/000001", case_no_text: "WP(C)/1234/2026" }, case_no_text: "WP(C)/1234/2026", visible: true },
          { key: "c-2", case: visibleCase, case_no_text: "WA/2/2026", visible: true },
          { key: "c-3", case: hiddenCase, case_no_text: "WP(C)/3/2026", visible: false },
        ],
        edges: [
          { from: "c-1", to: "c-2", kind: "appeal" },
          { from: "c-3", to: "c-1", kind: "connected" },
        ],
        truncated: true,
      },
    });
    const { container } = renderWithClient(<Links caseRef={REF} />);
    const table = await screen.findByRole("table", { name: "Linked Cases" });
    expect(within(table).getByRole("link", { name: "WA/2/2026" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2026-000002");
    expect(within(table).getByText("WP(C)/3/2026").closest("a")).toBeNull();
    await screen.findByText("The graph is cut short; not every connected case is drawn.");
    expect(container.querySelectorAll("[data-node]")).toHaveLength(3);
    expect(container.querySelectorAll("[data-edge]")).toHaveLength(2);
    const svg = screen.getByRole("img", { name: "Relationship Graph" });
    expect(within(svg).getByRole("link", { name: "WA/2/2026" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2026-000002");
    expect(within(svg).queryByRole("link", { name: "WP(C)/3/2026" })).toBeNull();
    expect(api.calls.some((c) => c.url.includes("/links/graph?depth=2"))).toBe(true);
  });
});

// ------------------------------------------------------------------------------------------------ portal-cases-followups

const DEPTS = {
  departments: [
    { code: "EDU", name: "Education" },
    { code: "HEALTH", name: "Health" },
    { code: "FIN", name: "Finance" },
    { code: "REV", name: "Revenue" },
  ],
  items: [],
  units: [],
  total: 4,
};

function primaryRow(extra: Partial<Ownership> = {}): Ownership {
  return { ...ownership(actions()).primary!, ...extra };
}

/** EDU primary (unit EDU-DSE, Officer Two) and HEALTH watcher (no unit, Health Officer). */
function twoRows(a: OwnershipActions): CaseOwnershipView {
  return ownership(a, {
    watchers: [
      primaryRow({ id: "o-2", role: "watcher", office_code: "HEALTH", unit: null, officer: { id: "u-9", full_name: "Health Officer" } }),
    ],
  });
}

function posted(api: ReturnType<typeof browserApi>, path: string): unknown[] {
  return api.calls.filter((c) => c.method === "POST" && c.path === path).map((c) => c.body);
}

describe("the department that acts (portal-cases-followups)", () => {
  it("dismiss with one department names it and sends it without asking", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ dismiss: true, dismiss_departments: ["EDU"] }))),
      [`POST ${BASE}/dismiss`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss" }));
    const dialog = screen.getByRole("dialog", { name: "Dismiss This Recommendation" });
    expect(within(dialog).getByText("EDU")).toBeInTheDocument();
    expect(within(dialog).queryByRole("combobox")).toBeNull();
    await userEvent.click(within(dialog).getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(posted(api, `${BASE}/dismiss`)).toEqual([{ office_code: "EDU" }]));
  });

  it("dismiss with two departments asks, with nothing pre-selected, and sends the chosen one", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ dismiss: true, dismiss_departments: ["EDU", "HEALTH"] }))),
      [`POST ${BASE}/dismiss`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss" }));
    const dialog = screen.getByRole("dialog", { name: "Dismiss This Recommendation" });
    const pick = within(dialog).getByLabelText("For");
    expect(pick).toHaveValue("");
    expect(within(pick).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose a Department", "EDU", "HEALTH"]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Dismiss" }));
    expect(within(dialog).getByText("Choose a department.")).toBeInTheDocument();
    expect(posted(api, `${BASE}/dismiss`)).toEqual([]);
    await userEvent.selectOptions(pick, "HEALTH");
    await userEvent.click(within(dialog).getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(posted(api, `${BASE}/dismiss`)).toEqual([{ office_code: "HEALTH" }]));
  });

  it("an office_required answer opens the department choice instead of failing", async () => {
    let n = 0;
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ stop_watching: true, stop_watching_departments: ["EDU"] }))),
      [`POST ${BASE}/stop-watching`]: () =>
        n++ === 0
          ? json(400, { detail: { code: "office_required", message: "office_code is required", candidates: ["EDU", "HEALTH"] } })
          : {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Stop Watching" }));
    const dialog = screen.getByRole("dialog", { name: "Stop Watching This Case" });
    await userEvent.type(within(dialog).getByLabelText("Reason (Required)"), "not ours");
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop Watching" }));
    const pick = await within(dialog).findByLabelText("For");
    expect(pick).toHaveValue("");
    await userEvent.selectOptions(pick, "HEALTH");
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop Watching" }));
    await waitFor(() =>
      expect(posted(api, `${BASE}/stop-watching`)).toEqual([
        { office_code: "EDU", reason: "not ours" },
        { office_code: "HEALTH", reason: "not ours" },
      ]),
    );
  });

  it("stop watching with two departments asks which one", async () => {
    const view = ownership(actions({ stop_watching: true, stop_watching_departments: ["EDU", "HEALTH"] }), {
      primary: primaryRow({ office_code: "FIN" }),
      watchers: [
        primaryRow({ id: "o-2", role: "watcher", office_code: "EDU" }),
        primaryRow({ id: "o-3", role: "watcher", office_code: "HEALTH" }),
      ],
    });
    const api = browserApi({ ...overviewRoutes(detail(), view), [`POST ${BASE}/stop-watching`]: {} });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Stop Watching" }));
    const dialog = screen.getByRole("dialog", { name: "Stop Watching This Case" });
    await userEvent.type(within(dialog).getByLabelText("Reason (Required)"), "done");
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop Watching" }));
    expect(within(dialog).getByText("Choose a department.")).toBeInTheDocument();
    await userEvent.selectOptions(within(dialog).getByLabelText("For"), "EDU");
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop Watching" }));
    await waitFor(() => expect(posted(api, `${BASE}/stop-watching`)).toEqual([{ office_code: "EDU", reason: "done" }]));
  });

  it("suggest leaves out the from department and the holders, and sends from_office_code", async () => {
    const view = ownership(actions({ suggest: true, suggest_departments: ["EDU", "HEALTH"] }), {
      primary: primaryRow({ office_code: "FIN" }),
    });
    const api = browserApi({
      ...overviewRoutes(detail(), view),
      "GET /custody/recipients": DEPTS,
      [`POST ${BASE}/suggest`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Suggest Department" }));
    const dialog = screen.getByRole("dialog", { name: "Suggest Another Department" });
    await userEvent.selectOptions(within(dialog).getByLabelText("Suggest From"), "HEALTH");
    const target = within(dialog).getByLabelText("Department");
    await waitFor(() => expect(within(target).getByRole("option", { name: "Education" })).toBeInTheDocument());
    expect(within(target).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Choose a Department",
      "Education",
      "Revenue",
    ]);
    await userEvent.selectOptions(target, "EDU");
    await userEvent.type(within(dialog).getByLabelText("Reason (Required)"), "education matter");
    await userEvent.click(within(dialog).getByRole("button", { name: "Suggest Department" }));
    await waitFor(() =>
      expect(posted(api, `${BASE}/suggest`)).toEqual([
        { office_code: "EDU", reason: "education matter", from_office_code: "HEALTH" },
      ]),
    );
  });

  it("suggest with no department of the caller (the central operator) sends none", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ suggest: true, suggest_departments: [] }), { primary: null })),
      "GET /custody/recipients": DEPTS,
      [`POST ${BASE}/suggest`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Suggest Department" }));
    const dialog = screen.getByRole("dialog", { name: "Suggest Another Department" });
    expect(within(dialog).queryByLabelText("Suggest From")).toBeNull();
    await waitFor(() => expect(within(dialog).getByRole("option", { name: "Finance" })).toBeInTheDocument());
    await userEvent.selectOptions(within(dialog).getByLabelText("Department"), "FIN");
    await userEvent.type(within(dialog).getByLabelText("Reason (Required)"), "theirs");
    await userEvent.click(within(dialog).getByRole("button", { name: "Suggest Department" }));
    await waitFor(() => expect(posted(api, `${BASE}/suggest`)).toEqual([{ office_code: "FIN", reason: "theirs" }]));
  });

  it("assign (allot) with two departments shows the chosen department's unit and officer and sends its code", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), twoRows(actions({ allot: true, allot_departments: ["EDU", "HEALTH"] }))),
      "GET /custody/recipients": (call: { url: string }) =>
        call.url.includes("department=HEALTH")
          ? { departments: [], units: [], total: 1, items: [{ user_id: "u-10", full_name: "New Officer", designation: null, office_code: "HEALTH", office_name: "Health" }] }
          : DEPTS,
      [`POST ${BASE}/allot`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Assign" }));
    const dialog = screen.getByRole("dialog", { name: "Assign This Case" });
    expect(within(dialog).queryByLabelText("Dealing Officer")).toBeNull(); // nothing until the department is chosen
    await userEvent.selectOptions(within(dialog).getByLabelText("For"), "EDU");
    expect(within(dialog).getByRole("option", { name: "Keep As Is (EDU-DSE)" })).toBeInTheDocument();
    expect(within(dialog).getByRole("option", { name: "Keep As Is (Officer Two)" })).toBeInTheDocument();
    await userEvent.selectOptions(within(dialog).getByLabelText("For"), "HEALTH");
    expect(within(dialog).getByRole("option", { name: "Keep As Is (Health Officer)" })).toBeInTheDocument();
    expect(within(dialog).queryByRole("option", { name: "Keep As Is (Officer Two)" })).toBeNull();
    await waitFor(() => expect(within(dialog).getByRole("option", { name: "New Officer, Health" })).toBeInTheDocument());
    await userEvent.selectOptions(within(dialog).getByLabelText("Dealing Officer"), "u-10");
    await userEvent.click(within(dialog).getByRole("button", { name: "Assign" }));
    await waitFor(() => expect(posted(api, `${BASE}/allot`)).toEqual([{ office_code: "HEALTH", officer_user_id: "u-10" }]));
  });

  it("AllotDialog wording: Assign This Case, Keep As Is, Whole Department and No Dealing Officer (claim-assign-wording, decision 3)", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ allot: true, allot_departments: ["EDU"] }))),
      "GET /custody/recipients": { departments: [], units: [{ code: "EDU-DSE", name: "Secondary Education" }], total: 0, items: [] },
      [`POST ${BASE}/allot`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Assign" }));
    const dialog = screen.getByRole("dialog", { name: "Assign This Case" });
    expect(within(dialog).getByText(/Choose who in the department handles this case\./)).toBeInTheDocument();
    const unit = within(dialog).getByLabelText("Responsible Unit");
    const officer = within(dialog).getByLabelText("Dealing Officer");
    expect(unit.closest(".row")).toBe(officer.closest(".row"));
    expect(within(unit).getAllByRole("option").map((o) => o.textContent).slice(0, 2)).toEqual(["Keep As Is (EDU-DSE)", "Whole Department"]);
    expect(within(officer).getAllByRole("option").map((o) => o.textContent).slice(0, 2)).toEqual(["Keep As Is (Officer Two)", "No Dealing Officer"]);
    expect(within(dialog).getByRole("button", { name: "Assign" })).toBeDisabled(); // both Keep As Is
    await userEvent.selectOptions(unit, within(unit).getByRole("option", { name: "Whole Department" }));
    await userEvent.selectOptions(officer, within(officer).getByRole("option", { name: "No Dealing Officer" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Assign" }));
    await waitFor(() =>
      expect(posted(api, `${BASE}/allot`)).toEqual([{ office_code: "EDU", unit_code: null, officer_user_id: null }]),
    );
  });

  it("take over with two departments sends the chosen code and that row's officer", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), twoRows(actions({ take_over: true, take_over_departments: ["EDU", "HEALTH"] }))),
      [`POST ${BASE}/take-over`]: {},
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Take Over" }));
    const dialog = screen.getByRole("dialog", { name: "Take Over This Case" });
    expect(within(dialog).queryByText(/is the dealing officer/)).toBeNull();
    await userEvent.selectOptions(within(dialog).getByLabelText("For"), "HEALTH");
    expect(within(dialog).getByText(/Health Officer is the dealing officer/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Take Over" }));
    await waitFor(() =>
      expect(posted(api, `${BASE}/take-over`)).toEqual([{ office_code: "HEALTH", expected_officer_user_id: "u-9" }]),
    );
  });

  it("no Assign or Take over button without a department list", async () => {
    browserApi(overviewRoutes(detail(), ownership(actions({ request_transfer: true, transfer_from: "EDU" }))));
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    const card = await screen.findByRole("region", { name: "Ownership" });
    await within(card).findByRole("button", { name: "Request Transfer" });
    expect(within(card).queryByRole("button", { name: "Assign" })).toBeNull();
    expect(within(card).queryByRole("button", { name: "Take Over" })).toBeNull();
  });

  it("the super admin's claim with a list offers only those departments", async () => {
    const api = browserApi({
      ...overviewRoutes(detail(), ownership(actions({ claim: true, claim_departments: ["HEALTH", "REV"] }))),
      "GET /custody/recipients": DEPTS,
      [`POST ${BASE}/claim`]: json(201, {}),
    });
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    await userEvent.click(await screen.findByRole("button", { name: "Claim" }));
    const dialog = screen.getByRole("dialog", { name: "Claim This Case" });
    const pick = within(dialog).getByLabelText("Claim For");
    expect(within(pick).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose a Department", "HEALTH", "REV"]);
    await userEvent.selectOptions(pick, "REV");
    await userEvent.click(within(dialog).getByRole("button", { name: "Claim" }));
    await waitFor(() => expect(posted(api, `${BASE}/claim`)).toEqual([{ office_code: "REV" }]));
    expect(api.calls.some((c) => c.path === "/custody/recipients")).toBe(false);
  });
});

describe("documents paging and inline viewing (portal-cases-followups)", () => {
  const doc = (id: string, group: string, extra: Partial<DocumentItem> = {}): DocumentItem =>
    ({
      id,
      doc_group: group,
      doc_type: "affidavit",
      doc_type_label: "Affidavit",
      doc_date: "2026-09-01",
      description: `${id} description`,
      original_filename: `${id}.pdf`,
      mime: "application/pdf",
      size_bytes: 2048,
      page_count: 1,
      uploaded_by: null,
      office: null,
      visibility: "case_scope",
      assistant_available: false,
      sourcetrace_status: "not_applicable",
      text_status: "extracted",
      archived_at: null,
      ...extra,
    }) as DocumentItem;

  it("the text line is in plain words: scanned, old Word, searchable; never the raw value (document-ocr)", async () => {
    const filings = [
      doc("f-pdf", "court_filing", { text_status: "none", mime: "application/pdf" }),
      doc("f-png", "court_filing", { text_status: "none", mime: "image/png" }),
      doc("f-doc", "court_filing", { text_status: "none", mime: "application/msword" }),
      doc("f-ok", "court_filing", { text_status: "extracted" }),
      doc("f-wait", "court_filing", { text_status: "pending" }),
      doc("f-bad", "court_filing", { text_status: "failed" }),
    ];
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/documents`]: (call: { url: string }) => {
        const g = new URL(call.url, "http://x").searchParams.get("group");
        return g === "court_filing" ? { items: filings, total: filings.length } : { items: [], total: 0 };
      },
    });
    renderWithClient(<Documents caseRef={REF} />);
    const region = await screen.findByRole("region", { name: "Court Filings" });
    const row = (id: string) => within(region).getByText(`${id} description`).closest("tr")! as HTMLElement;
    expect(within(row("f-pdf")).getByText("Text: Scanned, Not Read")).toBeInTheDocument();
    expect(within(row("f-png")).getByText("Text: Scanned, Not Read")).toBeInTheDocument();
    expect(within(row("f-doc")).getByText("Text: Old Word Format, Not Read")).toBeInTheDocument();
    expect(within(row("f-ok")).getByText("Text: Searchable")).toBeInTheDocument();
    expect(within(row("f-wait")).getByText("Text: Being Read")).toBeInTheDocument();
    expect(within(row("f-bad")).getByText("Text: Text Could Not Be Read")).toBeInTheDocument();
    expect(within(region).queryByText(/\bnone\b/)).toBeNull();
  });

  it("each group is its own query with its own pager; empty groups are hidden", async () => {
    const records = Array.from({ length: 51 }, (_, i) => doc(`r-${i}`, "court_record"));
    const api = browserApi({
      "GET /me": me(),
      [`GET ${BASE}/documents`]: (call: { url: string }) => {
        const q = new URL(call.url, "http://x").searchParams;
        const g = q.get("group");
        const offset = Number(q.get("offset") ?? 0);
        const limit = Number(q.get("limit") ?? 50);
        if (g === "court_record") return { items: records.slice(offset, offset + limit), total: records.length };
        if (g === "internal") return { items: [doc("i-1", "internal")], total: 1 };
        return { items: [], total: 0 };
      },
    });
    renderWithClient(<Documents caseRef={REF} />);
    const orders = await screen.findByRole("region", { name: "Court Orders" });
    expect(within(orders).getByText("51 in this group")).toBeInTheDocument();
    expect(within(orders).getByText("1–50 of 51")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Internal Documents" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Court Filings" })).toBeNull();
    const groups = api.calls.filter((c) => c.path.startsWith(`${BASE}/documents`)).map((c) => new URL(c.url, "http://x").searchParams.get("group"));
    expect(new Set(groups)).toEqual(new Set(["court_record", "court_filing", "internal"]));
    expect(api.calls.every((c) => !c.url.includes("limit=200"))).toBe(true);
    await userEvent.click(within(orders).getByRole("button", { name: "Next" }));
    expect(await within(orders).findByText("51–51 of 51")).toBeInTheDocument();
    expect(api.calls.some((c) => c.url.includes("group=court_record") && c.url.includes("offset=50"))).toBe(true);
  });

  it("says No documents when all three groups are empty", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}/documents`]: { items: [], total: 0 } });
    renderWithClient(<Documents caseRef={REF} />);
    expect(await screen.findByText("No documents.")).toBeInTheDocument();
  });

  it("note attachments: Word downloads only, a PDF and an image can be viewed", async () => {
    const att = (id: string, mime: string) => ({ id, ref_no: null, doc_type: "other", original_filename: `${id}`, mime, size_bytes: 10 });
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/notes`]: {
        items: [
          {
            id: "n-1",
            ref_no: "ASLMS/EDU/NOTE/2026/000001",
            seq_no: 1,
            kind: "remark",
            kind_label: "Remark",
            body: "with files",
            author: { name: "Edu Admin", designation: null, office_code: "EDU", role: "dept_admin" },
            created_at: "2026-10-01T10:00:00Z",
            visibility: "case_scope",
            attachments: [
              att("a-word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
              att("a-pdf", "application/pdf"),
              att("a-img", "image/png"),
            ],
            supersedes: null,
            superseded_by: null,
            custody_leg_seq_no: null,
            drafted_at: null,
          } as unknown as Note,
        ],
        total: 1,
      },
    });
    renderWithClient(<Notes caseRef={REF} />);
    const item = (name: string) => screen.getByText(name, { exact: false }).closest("li")!;
    await screen.findByText("with files");
    expect(await within(item("a-word")).findByRole("link", { name: "Download" })).toBeInTheDocument();
    expect(within(item("a-word")).queryByRole("link", { name: "View" })).toBeNull();
    expect(within(item("a-pdf")).getByRole("link", { name: "View" })).toHaveAttribute("href", "/api/backend/documents/a-pdf/file?disposition=inline");
    expect(within(item("a-img")).getByRole("link", { name: "View" })).toBeInTheDocument();
  });
});

describe("the Hearings tab (portal-causelist, decision 12)", () => {
  it("each listing links to that day's cause list for its bench (date only without a bench id)", async () => {
    const listing = {
      list_type: "daily",
      bench_label: "HONOURABLE THE CHIEF JUSTICE",
      court_no: "10",
      sr_no: 4,
      printed_sr: "4",
      section: "ORDERS",
      is_connected: false,
      counsel_codes: [],
      remarks: null,
      source: "pdf_parse",
    };
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/hearings`]: { items: [], total: 0 },
      [`GET ${BASE}/listings`]: {
        items: [
          { ...listing, list_date: "2026-10-13", bench_id: 1854 },
          { ...listing, list_date: "2026-10-20", bench_id: null, bench_label: null },
        ],
        total: 2,
      },
    });
    renderWithClient(<Hearings caseRef={REF} />);
    const links = await screen.findAllByRole("link", { name: "Open the Cause List" });
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/causelist?date=2026-10-13&bench_id=1854",
      "/causelist?date=2026-10-20",
    ]);
  });

  it("a row of a replaced list is greyed out and says so (court-data-freshness, decision 17)", async () => {
    const listing = {
      list_type: "daily",
      bench_label: "HONOURABLE THE CHIEF JUSTICE",
      court_no: "10",
      sr_no: 4,
      printed_sr: "4",
      section: "ORDERS",
      is_connected: false,
      counsel_codes: [],
      remarks: null,
      source: "pdf_parse",
      list_date: "2026-10-13",
      bench_id: 1854,
    };
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/hearings`]: { items: [], total: 0 },
      [`GET ${BASE}/listings`]: {
        items: [
          { ...listing, court_no: "11", superseded: false, list_version: 2 },
          { ...listing, superseded: true, list_version: 1 },
        ],
        total: 2,
      },
    });
    renderWithClient(<Hearings caseRef={REF} />);
    const label = await screen.findByText("Replaced by a Corrected List");
    expect(screen.getAllByText("Replaced by a Corrected List")).toHaveLength(1);
    expect(label.closest("tr") ?? label.closest("li") ?? label.parentElement).toBeTruthy();
  });
});

describe("the Audit trail link (portal-audit-health, decision 7)", () => {
  function auditMe(role: "auditor" | "dept_admin", functions: Permission[]) {
    return makeMe(functions, role, {
      memberships: [
        {
          id: "m-1",
          office: { code: "GOA", name: "Government of Assam", kind: "department" },
          department_code: role === "auditor" ? null : "EDU",
          designation: null,
          role,
          is_primary: true,
          is_active: true,
          functions,
        },
      ],
    });
  }

  it("shows for an audit reader with the case's reference", async () => {
    browserApi({ "GET /me": auditMe("auditor", ["audit.view", "cases.view_all", ...READ]), [`GET ${BASE}`]: detail() });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    // portal-ui-redesign, decision 24: in the header's "More actions" menu
    await userEvent.click(await screen.findByRole("button", { name: "More Actions" }));
    expect(await screen.findByRole("menuitem", { name: "Audit Trail" })).toHaveAttribute(
      "href",
      "/audit?case=ASLMS%2FGHC%2FCASE%2F2026%2F000001",
    );
  });

  it("does not show without readsAudit", async () => {
    browserApi({ "GET /me": auditMe("dept_admin", ["audit.view", ...READ]), [`GET ${BASE}`]: detail() });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    await screen.findByRole("navigation", { name: "Case Sections" });
    const more = screen.queryByRole("button", { name: "More Actions" });
    if (more) await userEvent.click(more);
    expect(screen.queryByRole("menuitem", { name: "Audit Trail" })).toBeNull();
  });
});

describe("next dates from orders on the case page (portal-next-dates, decisions 8, 10, 11)", () => {
  const ORDER = { id: "o-4", order_no: "4", order_date: "2026-10-12", document_id: "d-4", phrase: "List on 20.11.2026.", rule: "list_on_date" };
  function nd(extra: Partial<NonNullable<CaseDetail["next_date_from_orders"]>> = {}) {
    return {
      id: "nd-1",
      ref_no: null,
      next_date: "2026-11-20",
      source: "order_specific",
      confidence: 0.95,
      needs_review: false,
      review_status: "not_needed",
      order: ORDER,
      note: null,
      reviewed_by: null,
      reviewed_at: null,
      created_by: null,
      created_at: "2026-10-12T10:00:00Z",
      ...extra,
    };
  }
  const REVIEW_ITEM = {
    kind: "enter",
    id: "o-5",
    case: { id: "c-1", ref_no: "ASLMS/GHC/CASE/2026/000001", cnr: "ASHC010012342026", case_no_text: "WP(C)/1234/2026" },
    order: { id: "o-5", order_no: "5", order_date: "2026-10-14", document_id: null },
    phrase: "List after the vacation.",
    rule: "no_countable_date",
    next_date: null,
    act_by: "2026-10-22",
    reason: "unclear",
    alert_ref_no: null,
    departments: ["EDU"],
  };

  async function card(c: CaseDetail, extra: Record<string, unknown> = {}) {
    const api = browserApi({ ...overviewRoutes(c, ownership(actions())), ...extra });
    const view = renderWithClient(<Overview caseRef={REF} />);
    const region = await screen.findByRole("region", { name: "Next Date From Orders" });
    return { api, region, ...view };
  }

  it("shows a fixed, a confirmed and an entered date, and says when there is none", async () => {
    // 12:00 IST on 17 Nov 2026: the 20th is in 3 days (design next-hearing-highlight, decision 5)
    vi.useFakeTimers({ now: new Date("2026-11-17T06:30:00Z"), toFake: ["Date"] });
    let r = await card(detail({ next_date_from_orders: nd() }));
    // design portal-screen-fixes-work, decision 10: the date in use is one plain line, not a third badge
    const line = () => r.region.querySelector("[data-reading-line]") as HTMLElement;
    expect(r.region.querySelector("[data-band]")).toBeNull();
    expect(line()).toHaveTextContent(/^20 Nov 2026 · Fixed in the order of 12 Oct 2026$/);
    expect(within(r.region).getByText("What the Order Says")).toBeInTheDocument();
    expect(within(r.region).getByText("“List on 20.11.2026.”")).toBeInTheDocument();
    expect(within(r.region).queryByRole("link", { name: "All Next Dates" })).toBeNull();
    expect(within(r.region).getByRole("link", { name: "View All Next Dates" })).toHaveAttribute("href", `${BASE}/hearings#next-dates`);
    r.unmount();
    r = await card(
      detail({
        next_date_from_orders: nd({
          source: "order_period",
          review_status: "confirmed",
          reviewed_by: { name: "Edu Admin" },
          reviewed_at: "2026-10-14T05:00:00Z",
        }),
      }),
    );
    expect(line()).toHaveTextContent(/^20 Nov 2026 · Counted from the order of 12 Oct 2026 · confirmed by Edu Admin on 14 Oct 2026$/);
    r.unmount();
    // design next-date-direct, decision 8: a period read from the latest order is shown directly, around
    r = await card(
      detail({
        next_date_from_orders: nd({ source: "order_period", review_status: "pending", needs_review: true }),
        next_hearing: orderNext("2026-11-20", { basis: "around", approximate: true, basis_words: "after 5 weeks", rule: "list_after_period" }),
      }),
    );
    expect(line()).toHaveTextContent(/^Around 20 Nov 2026 · Counted from the order of 12 Oct 2026$/);
    r.unmount();
    r = await card(
      detail({
        next_date_from_orders: nd({
          source: "manual",
          ref_no: "ASLMS-EDU-NXT-2026-000001",
          order: null,
          note: "Fixed by the court orally",
          created_by: { name: "Officer One" },
          created_at: "2026-10-15T05:00:00Z",
        }),
      }),
    );
    expect(line()).toHaveTextContent(/^20 Nov 2026 · Entered by Officer One on 15 Oct 2026$/);
    expect(within(r.region).getByText(/Fixed by the court orally/)).toBeInTheDocument();
    r.unmount();
    r = await card(detail({ next_date_from_orders: null }));
    expect(within(r.region).getByText("No next date from the orders yet.")).toBeInTheDocument();
  });

  it("Waiting for you asks the queue for this case only when it has items; Enter next date only by the flag", async () => {
    let r = await card(detail({ next_dates_to_review: 0 }));
    expect(r.api.calls.some((c) => c.path.startsWith("/next-dates/review"))).toBe(false);
    expect(within(r.region).queryByRole("group", { name: "Waiting for You" })).toBeNull();
    expect(within(r.region).queryByRole("button", { name: "Enter Next Date" })).toBeNull();
    r.unmount();
    r = await card(
      detail({ next_dates_to_review: 1, workflow: { note_mode: "permanent", upload: true, set_stage: true, next_dates: true, next_date_report: false, next_date_correct: false, close: false, reopen: false } }),
      { "GET /next-dates/review": { items: [REVIEW_ITEM], total: 1 } },
    );
    const panel = await within(r.region).findByRole("group", { name: "Waiting for You" });
    await within(panel).findByRole("button", { name: "Enter date for WP(C)/1234/2026" });
    expect(within(panel).queryByRole("button", { name: /Confirm/ })).toBeNull();
    const call = r.api.calls.find((c) => c.path.startsWith("/next-dates/review"))!;
    expect(new URLSearchParams(call.path.split("?")[1]).get("q")).toBe("c-1");
    expect(within(panel).queryByRole("columnheader", { name: "Case" })).toBeNull();
    expect(within(r.region).getByRole("button", { name: "Enter Next Date" })).toBeInTheDocument();
  });

  it("Enter next date from the case page posts no order", async () => {
    const { api, region } = await card(
      detail({ workflow: { note_mode: "permanent", upload: true, set_stage: true, next_dates: true, next_date_report: false, next_date_correct: false, close: false, reopen: false } }),
      { [`POST ${BASE}/next-dates`]: json(201, nd({ source: "manual", next_date: "2026-12-01" })) },
    );
    await userEvent.click(within(region).getByRole("button", { name: "Enter Next Date" }));
    const dialog = screen.getByRole("dialog");
    const day = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10);
    await userEvent.type(within(dialog).getByLabelText("Next Date"), day);
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    expect(api.calls.find((c) => c.method === "POST")!.body).toEqual({ next_date: day });
    expect(await within(toastStatus()).findByText("Saved. 1 Dec 2026 is the next date of WP(C)/1234/2026.")).toBeInTheDocument();
  });

  it("the Latest order card carries the order's reading", async () => {
    const order = {
      id: "o-4",
      order_no: "4",
      order_date: "2026-10-12",
      kind: "interim",
      order_judge_name: null,
      download_status: "stored",
      document_id: "d-4",
      order_details: null,
      is_reportable: null,
      date_judgement_pronounced: null,
      date_judgement_reserved: null,
      next_date_status: "specific",
      next_date_found: "2026-11-20",
      next_date_rule: "list_on_date",
      next_date_phrase: "List on 20.11.2026.",
    };
    browserApi({ ...overviewRoutes(detail(), ownership(actions())), [`GET ${BASE}/orders`]: { items: [order], total: 1 } });
    renderWithClient(<Overview caseRef={REF} />);
    const latest = await screen.findByRole("region", { name: "Latest Order" });
    expect(await within(latest).findByText("Next date found in the order: 20 Nov 2026")).toBeInTheDocument();
  });

  it("the Orders tab reads each order in plain words, never the rule code", async () => {
    const base = {
      kind: "interim",
      order_judge_name: null,
      download_status: "pending",
      document_id: null,
      order_details: null,
      is_reportable: null,
      date_judgement_pronounced: null,
      date_judgement_reserved: null,
      next_date_found: null,
      next_date_rule: null,
      next_date_phrase: null,
    };
    const statuses: [string, Record<string, unknown>][] = [
      ["specific", { next_date_found: "2026-11-20", next_date_rule: "list_on_date", next_date_phrase: "List on 20.11.2026." }],
      ["period", { next_date_found: "2026-10-26", next_date_rule: "list_after_period", next_date_phrase: "List after two weeks." }],
      ["unclear", { next_date_rule: "conflicting_dates", next_date_phrase: "List with WP(C)/9/2026." }],
      ["none", {}],
      ["no_text", {}],
      ["pending", {}],
    ];
    browserApi({
      "GET /me": me(["cases.view_scope"]),
      [`GET ${BASE}/orders`]: {
        items: statuses.map(([status, extra], i) => ({
          ...base,
          id: `o-${i}`,
          order_no: String(i + 1),
          order_date: "2026-10-12",
          next_date_status: status,
          ...extra,
        })),
        total: statuses.length,
      },
    });
    renderWithClient(<Orders caseRef={REF} />);
    expect((await screen.findAllByText("Next Date Read:")).length).toBe(statuses.length);
    expect(screen.getByText("20 Nov 2026")).toBeInTheDocument();
    expect(screen.getByText("Date in the Order")).toBeInTheDocument();
    expect(screen.getByText("26 Oct 2026")).toBeInTheDocument();
    expect(screen.getByText("counted from the order")).toBeInTheDocument();
    expect(screen.getByText("No Clear Date")).toBeInTheDocument();
    expect(screen.getByText("No next date given")).toBeInTheDocument();
    expect(screen.getByText("Could not be read (scanned copy)")).toBeInTheDocument();
    expect(screen.getByText("Not Read Yet")).toBeInTheDocument();
    expect(screen.getAllByText("What the Order Says")).toHaveLength(3);
    expect(screen.getByText("“List after two weeks.”")).toBeInTheDocument();
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/list_on_date|list_after_period|conflicting_dates/);
  });

  it("the Hearings tab lists every next date with the one used for the calendar and the NXT reference", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail(),
      [`GET ${BASE}/hearings`]: { items: [], total: 0 },
      [`GET ${BASE}/listings`]: { items: [], total: 0 },
      [`GET ${BASE}/next-dates`]: {
        items: [
          {
            ...nd({
              id: "nd-9",
              source: "manual",
              ref_no: "ASLMS-EDU-NXT-2026-000001",
              order: null,
              next_date: "2026-12-01",
              note: "Fixed orally",
              created_by: { name: "Officer One" },
              created_at: "2026-10-15T05:00:00Z",
            }),
            effective: true,
          },
          { ...nd({ id: "nd-8", source: "order_period", review_status: "superseded" }), effective: false },
          { ...nd({ id: "nd-7", source: "order_period", review_status: "pending" }), effective: false },
        ],
        total: 3,
      },
    });
    renderWithClient(<Hearings caseRef={REF} />);
    const section = await screen.findByRole("region", { name: "Next Dates" });
    expect(section).toHaveAttribute("id", "next-dates");
    const table = await within(section).findByRole("table", { name: "Next Dates" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    expect(within(rows[0]!).getByText("Used for the Calendar")).toBeInTheDocument();
    // design portal-screen-fixes-work, decision 12: the internal number is the date cell's title, never in sight
    expect(within(rows[0]!).queryByText("ASLMS-EDU-NXT-2026-000001")).toBeNull();
    expect(table.querySelector(".mono")).toBeNull();
    expect(within(rows[0]!).getByText("1 Dec 2026")).toHaveAttribute("title", "ASLMS-EDU-NXT-2026-000001");
    // the order cell reads "Order of …" with "No. 4" muted under it
    expect(within(rows[1]!).getByText("Order of 12 Oct 2026")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("No. 4")).toHaveClass("muted");
    expect(within(rows[0]!).getByText("Entered by Hand")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("Officer One, 15 Oct 2026")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("Fixed orally")).toBeInTheDocument();
    expect(within(rows[1]!).queryByText("Used for the Calendar")).toBeNull();
    expect(within(rows[1]!).getByText("Replaced by a Later Date")).toBeInTheDocument();
    // design next-date-direct: an old pending reading is shown directly, so it reads In Use like the others
    expect(within(rows[2]!).getByText("In Use")).toBeInTheDocument();
  });

  // design next-date-direct, decisions 6, 17 to 19
  const FLAGS = { note_mode: "permanent" as const, upload: true, set_stage: true, next_dates: false };
  // design next-date-direct-followups-2, decision 10: the row Report and Correct act on comes from the server
  const TARGET = { id: "nd-1", next_date: "2026-11-20", corrected: false, order: { id: "o-4", order_no: "4", order_date: "2026-10-12" } };

  it("a court-given date: no Enter Next Date, the plain reason, and no Report or Correct without the flags", async () => {
    const r = await card(
      detail({
        next_date_from_orders: nd(),
        workflow: { ...FLAGS, next_dates_blocked: "court_date_fixed", next_date_report: false, next_date_correct: false, close: false, reopen: false },
      }),
    );
    expect(within(r.region).getByText("The court has given the next date, so it cannot be changed here.")).toBeInTheDocument();
    expect(within(r.region).queryByRole("button", { name: "Enter Next Date" })).toBeNull();
    expect(within(r.region).queryByRole("button", { name: "Report Wrong Next Date" })).toBeNull();
    expect(within(r.region).queryByRole("button", { name: "Correct It" })).toBeNull();
  });

  it("Report Wrong Next Date needs a reason of 10 characters and posts it; the date stays", async () => {
    const { api, region } = await card(
      detail({
        next_date_from_orders: nd(),
        next_hearing: { ...orderNext("2026-11-20"), phrase: "List on 20.11.2026." } as CaseDetail["next_hearing"],
        workflow: { ...FLAGS, next_dates_blocked: "court_date_fixed", next_date_report: true, next_date_correct: false, next_date_target: TARGET, close: false, reopen: false },
      }),
      { "POST /next-dates/nd-1/report": json(201, { reported: true, alert_ref_no: "ASLMS/GOA/ALR/2026/000001" }) },
    );
    expect(within(region).queryByRole("button", { name: "Correct It" })).toBeNull();
    await userEvent.click(within(region).getByRole("button", { name: "Report Wrong Next Date" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("“List on 20.11.2026.”")).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Why the Date Looks Wrong"), "too short");
    await userEvent.click(within(dialog).getByRole("button", { name: "Report" }));
    expect(within(dialog).getByText("Write at least 10 characters.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.type(within(dialog).getByLabelText("Why the Date Looks Wrong"), " — the order says 27th");
    await userEvent.click(within(dialog).getByRole("button", { name: "Report" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    const post = api.calls.find((c) => c.method === "POST")!;
    expect(post.path).toBe("/next-dates/nd-1/report");
    expect(post.body).toEqual({ reason: "too short — the order says 27th" });
    expect(await within(toastStatus()).findByText("Reported. The people who correct dates have been told.")).toBeInTheDocument();
  });

  it("Correct posts the right date only when filled; Reading Is Right while a report is open", async () => {
    const { api, region } = await card(
      detail({
        next_date_from_orders: nd(),
        next_hearing: { ...orderNext("2026-11-20"), reported_at: "2026-10-20T05:00:00Z" } as CaseDetail["next_hearing"],
        workflow: { ...FLAGS, next_dates_blocked: "court_date_fixed", next_date_report: false, next_date_correct: true, next_date_target: TARGET, close: false, reopen: false },
      }),
      {
        "POST /next-dates/nd-1/correct": (c: BrowserCall) =>
          (c.body as { next_date?: string }).next_date
            ? { rejected: nd({ review_status: "rejected" }), entered: nd({ source: "manual", next_date: "2026-11-27" }), next_hearing: null }
            : { rejected: nd({ review_status: "rejected" }), entered: null, next_hearing: null },
        "POST /next-dates/nd-1/keep": { kept: true },
      },
    );
    expect(within(region).getByText("Reported as possibly wrong on 20 Oct 2026; waiting for correction")).toBeInTheDocument();
    await userEvent.click(within(region).getByRole("button", { name: "Correct It" }));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("The court's own records cannot be changed.")).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Reason"), "The order clearly says 27.11.2026");
    await userEvent.click(within(dialog).getByRole("button", { name: "Correct" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST")).toBe(true));
    expect(api.calls.filter((c) => c.method === "POST").at(-1)!.body).toEqual({ reason: "The order clearly says 27.11.2026" });
    expect(await within(toastStatus()).findByText("Corrected. The case now asks for the next date to be entered.")).toBeInTheDocument();
    await userEvent.click(within(region).getByRole("button", { name: "Correct It" }));
    dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Reading Is Right" }));
    await waitFor(() => expect(api.calls.some((c) => c.path === "/next-dates/nd-1/keep")).toBe(true));
    expect(await within(toastStatus()).findByText("Saved. The date read from the order stays.")).toBeInTheDocument();
  });
});

describe("a standing correction (next-date-direct-followups-2, decisions 2, 3 and 10)", () => {
  const ORDER = { id: "o-4", order_no: "4", order_date: "2026-10-12", document_id: "d-4", phrase: "List on 20.11.2026.", rule: "list_on_date" };
  const CORRECTION = {
    id: "nd-7",
    ref_no: "ASLMS-EDU-NXT-2026-000007",
    next_date: "2026-11-25",
    source: "manual",
    confidence: 1,
    needs_review: false,
    review_status: "not_needed",
    order: ORDER,
    note: null,
    reviewed_by: null,
    reviewed_at: null,
    created_by: { name: "Super Administrator" },
    created_at: "2026-10-14T10:00:00Z",
  };
  // the card shows the latest open reading (an older order's can be it): the buttons follow the server's target
  const OLDER_READING = { ...CORRECTION, id: "nd-3", ref_no: null, source: "order_specific", next_date: "2026-11-18", created_by: null };
  const TARGET = { id: "nd-7", next_date: "2026-11-25", corrected: true, order: { id: "o-4", order_no: "4", order_date: "2026-10-12" } };
  const FLAGS = {
    note_mode: "permanent" as const,
    upload: true,
    set_stage: true,
    next_dates: false,
    next_dates_blocked: "correction_stands" as const,
    next_date_report: true,
    next_date_correct: true,
    next_date_target: TARGET,
    close: false,
    reopen: false,
  };

  async function correctionCard(extra: Record<string, unknown> = {}) {
    const c = detail({ next_date_from_orders: OLDER_READING, workflow: FLAGS } as Partial<CaseDetail>);
    const api = browserApi({ ...overviewRoutes(c, ownership(actions())), ...extra });
    renderWithClient(<Overview caseRef={REF} />);
    await screen.findByRole("region", { name: "Next Date From Orders" });
    return api;
  }

  it("shows why no date can be entered, in place of Enter Next Date", async () => {
    await correctionCard();
    expect(
      await screen.findByText(
        "A correction of the next date stands for the latest order, so no other date can be entered here. If the order gives a different date, correct the reading again.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Enter Next Date" })).toBeNull();
    expect(screen.queryByText("The court has given the next date, so it cannot be changed here.")).toBeNull();
  });

  it("Correct It and Report Wrong Next Date act on the correction, in the corrected wording", async () => {
    const api = await correctionCard({
      "POST /next-dates/nd-7/correct": {
        rejected: { ...CORRECTION, review_status: "rejected" },
        entered: { ...CORRECTION, id: "nd-8", next_date: "2026-11-27" },
        next_hearing: null,
      },
      "POST /next-dates/nd-7/report": json(201, { reported: true, alert_ref_no: "ASLMS/GOA/ALR/2026/000002" }),
    });
    const inUse = "The date in use, 25 Nov 2026, was corrected by hand from the order of 12 Oct 2026.";
    await userEvent.click(await screen.findByRole("button", { name: "Correct It" }));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(inUse)).toBeInTheDocument();
    expect(within(dialog).queryByText(/Date Read From the Order/)).toBeNull();
    await userEvent.type(within(dialog).getByLabelText("Reason"), "The order clearly says 27.11.2026");
    await userEvent.click(within(dialog).getByRole("button", { name: "Correct" }));
    await waitFor(() => expect(api.calls.some((c) => c.path === "/next-dates/nd-7/correct")).toBe(true));
    expect(await within(toastStatus()).findByText("Corrected. The next date is now 27 Nov 2026.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Report Wrong Next Date" }));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(inUse)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Why the Date Looks Wrong"), "The order says the 29th, not the 25th.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Report" }));
    await waitFor(() => expect(api.calls.some((c) => c.path === "/next-dates/nd-7/report")).toBe(true));
    expect(api.calls.some((c) => c.path.startsWith("/next-dates/nd-3"))).toBe(false);
  });

  it("Correct It to the date already in use is said in words", async () => {
    await correctionCard({
      "POST /next-dates/nd-7/correct": json(409, { detail: { code: "already_entered", message: "This is already the corrected date in use." } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Correct It" }));
    const dialog = screen.getByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("Reason"), "The order clearly says 25.11.2026");
    await userEvent.click(within(dialog).getByRole("button", { name: "Correct" }));
    expect(await within(dialog).findByText("This is already the corrected date in use.")).toBeInTheDocument();
  });
});

describe("the Timeline tab (portal-ui-redesign, decision 15)", () => {
  it("each row leads with its date in the fixed date column", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/timeline`]: {
        items: [
          { type: "custody_moved", label: "File sent", occurred_at: "2026-10-12T05:00:00Z", actor_name: "Edu Admin", payload: {} },
          { type: "case_claimed", label: "Claimed", occurred_at: "2026-10-01T05:00:00Z", actor_name: null, payload: {} },
        ],
        total: 2,
      },
    });
    renderWithClient(<Timeline caseRef={REF} />);
    const list = await screen.findByRole("list", { name: "Timeline" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    for (const row of rows) expect(row.firstElementChild).toHaveAttribute("data-lead", "date");
    expect(within(rows[0]!).getByText("File Sent")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("12")).toBeInTheDocument();
  });
});

describe("round 1 and round 3 advisories (design portal-ui-polish, decisions 2, 11 and 12)", () => {
  it("header h1 is monospace for a bare ref_no", async () => {
    const bare = detail({ identity: { ...detail().identity, case_no_text: null } });
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: bare });
    const { unmount } = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const h1 = await screen.findByRole("heading", { level: 1, name: "ASLMS/GHC/CASE/2026/000001" });
    expect(h1).toHaveClass("mono");
    expect(h1).not.toHaveClass("cno");
    unmount();
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail() });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const numbered = await screen.findByRole("heading", { level: 1, name: "WP(C)/1234/2026" });
    expect(numbered).toHaveClass("cno");
    expect(numbered).not.toHaveClass("mono");
  });

  it("header next hearing shows printed_sr", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail(),
      [`GET ${BASE}/listings`]: {
        items: [{ list_date: "2026-11-20", court_no: "3", sr_no: 14, printed_sr: "14A", list_type: "daily", source: "causelist" }],
        total: 1,
      },
    });
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const header = await screen.findByRole("region", { name: "Case Summary" });
    const fact = () => within(header).getByText("Next Hearing", { selector: "dt" }).nextElementSibling as HTMLElement;
    await waitFor(() => expect(fact()).toHaveTextContent(/20 Nov 2026\s*Court 3 · Item 14A$/));
  });

  describe("the header's next hearing badge (design next-hearing-highlight, decisions 9-11)", () => {
    async function headerBadge(status: Partial<CaseDetail["status"]>) {
      vi.useFakeTimers({ now: new Date("2026-11-19T06:30:00Z"), toFake: ["Date"] });
      browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail({ status: { ...detail().status, ...status } }) });
      const view = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
      const header = await screen.findByRole("region", { name: "Case Summary" });
      const fact = within(header).getByText("Next Hearing", { selector: "dt" }).nextElementSibling as HTMLElement;
      return { badge: fact.querySelector("[data-band]") as HTMLElement, view };
    }

    it("a past court date reads Date Passed with the date", async () => {
      const { badge } = await headerBadge({ next_hearing_date: "2026-11-14" });
      expect(badge).toHaveAttribute("data-band", "passed");
      expect(badge).toHaveTextContent(/^Date Passed · Sat, 14 Nov 2026$/);
      expect(badge).toHaveAttribute("title", "The court's next date has passed and no newer date is held yet.");
    });

    it("no court date reads No Date Yet, greyed", async () => {
      const { badge } = await headerBadge({ next_hearing_date: null });
      expect(badge).toHaveAttribute("data-band", "none");
      expect(badge).toHaveTextContent(/^No Date Yet$/);
    });

    it("a disposed case reads Disposed in place of any held date", async () => {
      const { badge } = await headerBadge({ status: "disposed", next_hearing_date: "2026-11-20" });
      expect(badge).toHaveAttribute("data-band", "disposed");
      expect(badge).toHaveTextContent(/^Disposed$/);
      expect(badge.querySelector("time")).toBeNull();
    });

    it("a later date shows its countdown in the header", async () => {
      const { badge } = await headerBadge({ next_hearing_date: "2026-12-09" });
      expect(badge).toHaveAttribute("data-band", "later");
      expect(badge).toHaveTextContent(/^In 20 Days · Wed, 9 Dec 2026$/);
    });
  });

  it("custody tab has one primary", async () => {
    resetNav(`${BASE}/custody`);
    const d = detail();
    browserApi({
      ...overviewRoutes(d, ownership(actions())),
      "GET /workflow/codes": { note_kinds: [], pending_actions: [], stages: [], response_modes: [], custody_reasons: [], limits: { note_max_chars: 200, attachments_max_files: 2, note_drafts_max: 20 } },
      [`GET ${BASE}/custody`]: { card: d.custody, legs: [], total: 0 },
      [`GET ${BASE}/stages`]: { current: null, history: [], gaps: [] },
    });
    const { container } = renderWithClient(
      <CaseFrame caseRef={REF}>
        <CustodyTab caseRef={REF} />
      </CaseFrame>,
    );
    const card = await screen.findByRole("region", { name: "Journey" });
    const send = await within(card).findByRole("button", { name: "Send Case" });
    expect(send).toHaveAttribute("data-variant", "secondary");
    await screen.findByRole("region", { name: "Case Summary" });
    expect(container.querySelectorAll(PRIMARY_SELECTOR).length).toBe(1);
  });
});

describe("lists are DataTables, cards on phones (design portal-ui-polish, decision 15)", () => {
  it("Details renders a DataTable with a primary cell", async () => {
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: detail() });
    renderWithClient(<Details caseRef={REF} />);
    expectDataTable(await screen.findByRole("table", { name: "Acts and Sections" }));
    expectDataTable(screen.getByRole("table", { name: "Objections" }));
  });

  it("Documents renders a DataTable with a primary cell", async () => {
    const doc = {
      id: "d-1",
      doc_group: "court_record",
      doc_type: "order",
      doc_type_label: "Order",
      doc_date: "2026-09-01",
      description: "Order of 1 September",
      original_filename: "d-1.pdf",
      mime: "application/pdf",
      size_bytes: 2048,
      page_count: 3,
      uploaded_by: null,
      office: null,
      visibility: "case_scope",
      assistant_available: true,
      sourcetrace_status: "ingested",
      text_status: "extracted",
      archived_at: null,
    } as unknown as DocumentItem;
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/documents`]: (call: { url: string }) =>
        new URL(call.url, "http://x").searchParams.get("group") === "court_record" ? { items: [doc], total: 1 } : { items: [], total: 0 },
    });
    renderWithClient(<Documents caseRef={REF} />);
    expectDataTable(await screen.findByRole("table", { name: "Court Orders" }));
  });

  it("Hearings renders a DataTable with a primary cell", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/hearings`]: {
        items: [{ business_date: "2026-09-25", hearing_date: "2026-09-25", purpose: "For orders", bench_text: "Single Bench", judge_designation: null, next_date: "2026-11-20", business_text: "Heard", short_order_text: null }],
        total: 1,
      },
      [`GET ${BASE}/listings`]: {
        items: [{ list_date: "2026-11-20", list_type: "daily", bench_id: 1854, bench_label: "Court 3", court_no: "3", sr_no: 14, printed_sr: "14A", section: null, is_connected: false, counsel_codes: ["SC,EDU"], remarks: null, source: "pdf_parse" }],
        total: 1,
      },
    });
    renderWithClient(<Hearings caseRef={REF} />);
    expectDataTable(await screen.findByRole("table", { name: "Hearings" }));
    expectDataTable(await screen.findByRole("table", { name: "Cause-list Appearances" }));
  });

  it("Links renders a DataTable with a primary cell", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail(),
      [`GET ${BASE}/links`]: {
        items: [{ direction: "out", kind: "appeal", case: null, case_no_text: "WA/2/2026", cnr: null, filing_number_text: null, source: "dossier", visible: false }],
      },
      [`GET ${BASE}/links/graph`]: { nodes: [], edges: [], truncated: false },
    });
    renderWithClient(<Links caseRef={REF} />);
    expectDataTable(await screen.findByRole("table", { name: "Linked Cases" }));
  });

  it("Parties renders a DataTable with a primary cell", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/parties`]: {
        parties: [{ name: "RAM KUMAR", party_no: 1, role: "petitioner", address: null, has_legal_heir: null, is_current: true }],
        advocates: [{ name_as_listed: "A. Das", side: "petitioner", counsel_code: null, bar_reg_no: null, is_current: true }],
      },
    });
    renderWithClient(<Parties caseRef={REF} />);
    expectDataTable(await screen.findByRole("table", { name: "Parties" }));
    expectDataTable(screen.getByRole("table", { name: "Advocates" }));
  });
});

describe("the next dates list is a DataTable (design portal-ui-polish, decision 15)", () => {
  it("CaseNextDate renders a DataTable with a primary cell", async () => {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}`]: detail(),
      [`GET ${BASE}/hearings`]: { items: [], total: 0 },
      [`GET ${BASE}/listings`]: { items: [], total: 0 },
      [`GET ${BASE}/next-dates`]: {
        items: [
          {
            id: "nd-9",
            ref_no: "ASLMS-EDU-NXT-2026-000001",
            next_date: "2026-12-01",
            source: "manual",
            confidence: null,
            needs_review: false,
            review_status: "not_needed",
            order: null,
            note: "Fixed orally",
            reviewed_by: null,
            reviewed_at: null,
            created_by: { name: "Officer One" },
            created_at: "2026-10-15T05:00:00Z",
            effective: true,
          },
        ],
        total: 1,
      },
    });
    renderWithClient(<Hearings caseRef={REF} />);
    const section = await screen.findByRole("region", { name: "Next Dates" });
    expectDataTable(await within(section).findByRole("table", { name: "Next Dates" }));
  });
});

describe("recommendation statuses in words (ownership-refinements)", () => {
  it("another department's closed recommendation reads as claimed by another department", async () => {
    const closed = {
      id: "r-9",
      case: {} as CaseOwnershipView["recommendations"][number]["case"],
      office_code: "HEALTH",
      score: 0.6,
      band: "medium",
      status: "claimed_elsewhere",
      origin: "cause_list",
      reason: "claimed by EDU",
      signals: [],
      acted_at: "2026-10-21T10:00:00Z",
      created_at: "2026-10-20T10:00:00Z",
      current_owner_code: "EDU",
      suggested_by_office_code: null,
    } as CaseOwnershipView["recommendations"][number];
    browserApi(overviewRoutes(detail(), ownership(actions(), { recommendations: [closed] })));
    renderWithClient(<Overview caseRef={REF} />);
    await openOwnership();
    const card = await screen.findByRole("region", { name: "Ownership" });
    expect(await within(card).findByText("Closed: Claimed by Another Department")).toBeInTheDocument();
    expect(within(card).queryByText("claimed_elsewhere")).toBeNull();
  });
});

describe("the closure lines of the header (design close-case, decision 19)", () => {
  const closure = {
    closed_at: "2026-11-02T05:00:00Z",
    closed_as: "holder" as const,
    closed_by: { name: "Officer One", designation: "SO", office_code: "EDU" },
    office_code: "EDU",
    note_ref_no: "ASLMS/EDU/NOTE/2026/000009",
    disposal_date: "2026-10-20",
    reopened_at: null,
    reopen_kind: null,
    reopened_status: null,
    reopened_by: null,
    reopen_note_ref_no: null,
  };
  const closedCustody = { ...detail().custody!, closed: true, can_send: false, can_recall: false, holder_user: null, reason: "closed" };

  it("a closed case shows the Closed badge, the line and the remark link only with a ref_no", async () => {
    const c = detail({ status: { ...detail().status, status: "disposed" }, closure, custody: closedCustody });
    browserApi(overviewRoutes(c, ownership(actions())));
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const header = await screen.findByRole("region", { name: "Case Summary" });
    expect(within(header).getAllByText("Closed").length).toBeGreaterThan(0);
    expect(within(header).getByText(/Closed on 2 Nov 2026 by Officer One, SO/)).toBeInTheDocument();
    expect(within(header).getByRole("link", { name: "Read the Closing Remark" })).toHaveAttribute(
      "href",
      `${BASE}/notes#note-ASLMS-EDU-NOTE-2026-000009`,
    );
    expect(screen.queryByRole("button", { name: "Send Case" })).toBeNull();
  });

  it("no remark link when the API withholds the note", async () => {
    browserApi(overviewRoutes(detail({ closure: { ...closure, note_ref_no: null }, custody: closedCustody }), ownership(actions())));
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const header = await screen.findByRole("region", { name: "Case Summary" });
    expect(within(header).getByText(/Closed on 2 Nov 2026/)).toBeInTheDocument();
    expect(within(header).queryByRole("link", { name: "Read the Closing Remark" })).toBeNull();
  });

  it("the reopened lines: by the court, and by a person with the remark link, while the case rests on the reopen leg", async () => {
    const reopenedCustody = { ...detail().custody!, holder_user: null, reason: "reopened", pending_action: "examine" };
    const auto = { ...closure, reopened_at: "2026-11-05T05:00:00Z", reopen_kind: "automatic" as const, reopened_status: "pending" };
    browserApi(overviewRoutes(detail({ closure: auto, custody: reopenedCustody }), ownership(actions())));
    const { unmount } = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    expect(await screen.findByText("Reopened on 5 Nov 2026: the court's status changed.")).toBeInTheDocument();
    unmount();
    const manual = {
      ...auto,
      reopen_kind: "manual" as const,
      reopened_status: "disposed",
      reopened_by: { name: "Edu Head", designation: "Commissioner", office_code: "EDU" },
      reopen_note_ref_no: "ASLMS/EDU/NOTE/2026/000010",
    };
    browserApi(overviewRoutes(detail({ closure: manual, custody: reopenedCustody }), ownership(actions())));
    const second = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    expect(await screen.findByText(/Reopened on 5 Nov 2026 by Edu Head, Commissioner/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Read the Reopening Remark" })).toHaveAttribute(
      "href",
      `${BASE}/notes#note-ASLMS-EDU-NOTE-2026-000010`,
    );
    second.unmount();
    // once the case moves on, the line goes
    browserApi(overviewRoutes(detail({ closure: manual, custody: { ...reopenedCustody, reason: "sent" } }), ownership(actions())));
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    await screen.findByRole("region", { name: "Case Summary" });
    expect(screen.queryByText(/Reopened on/)).toBeNull();
  });

  it("with Ready to Close, Send Case moves to More Actions and the page keeps one primary", async () => {
    browserApi(
      overviewRoutes(
        detail({ workflow: { ...detail().workflow, close: true, close_as: "holder", reopen: false } }),
        ownership(actions()),
      ),
    );
    renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const header = await screen.findByRole("region", { name: "Case Summary" });
    expect(within(header).queryByRole("button", { name: "Send Case" })).toBeNull();
    await userEvent.click(within(header).getByRole("button", { name: "More Actions" }));
    expect(screen.getByRole("menuitem", { name: "Send Case" })).toBeInTheDocument();
  });
});

/**
 * Design portal-screen-fixes-work, decisions 8 to 10 and 15: the header's next hearing without its explanation (the
 * rail keeps it), the Latest Order card saying the date once, the Next Date From Orders card with one toolbar, and the
 * Documents tab's uploader column and visibility cell.
 */
describe("the case page after the screen fixes (portal-screen-fixes-work, decisions 8 to 10 and 15)", () => {
  const ORDER = {
    id: "o-4",
    order_no: "4",
    order_date: "2026-10-12",
    kind: "interim",
    order_details: "Issue notice",
    order_judge_name: "X",
    download_status: "stored",
    document_id: "d-4",
    next_date_status: "period",
    next_date_found: "2026-11-20",
  };
  const ND = {
    id: "nd-1",
    ref_no: null,
    next_date: "2026-11-20",
    source: "order_period",
    confidence: 0.95,
    needs_review: false,
    review_status: "not_needed",
    order: { id: "o-4", order_no: "4", order_date: "2026-10-12", document_id: "d-4", phrase: "List after five weeks.", rule: "list_after_period" },
    note: null,
    reviewed_by: null,
    reviewed_at: null,
    created_by: null,
    created_at: "2026-10-12T10:00:00Z",
  };
  const DIFFERS = courtNext("2026-11-20", { differs: { date: "2026-11-25", order: { id: "o-4", order_no: "4", order_date: "2026-10-12", document_id: "d-4" } } });

  it("the header's next hearing has no basis or differs line but keeps the Order Differs chip; the rail's card has both lines", async () => {
    const c = detail({ next_hearing: DIFFERS, status: { ...detail().status, next_hearing_date: "2026-11-20" } } as Partial<CaseDetail>);
    browserApi({ "GET /me": me(), [`GET ${BASE}`]: c, [`GET ${BASE}/listings`]: { items: [], total: 0 }, [`GET ${BASE}/custody`]: { card: null, legs: [], total: 0, remarks_shown: true } });
    const { unmount } = renderWithClient(<CaseFrame caseRef={REF}>body</CaseFrame>);
    const header = await screen.findByRole("region", { name: "Case Summary" });
    const fact = within(header).getByText("Next Hearing", { selector: "dt" }).nextElementSibling as HTMLElement;
    expect(fact.querySelector("[data-differs='true']")).not.toBeNull();
    expect(fact.textContent).not.toMatch(/court's record is used|From the court's records/);
    expect(fact.querySelector("[data-reported]")).toBeNull();
    unmount();
    renderWithClient(<Rail c={c} caseRef={REF} wide onAction={() => {}} onRemarks={() => {}} />);
    const rail = await screen.findByRole("region", { name: "Next Hearing" });
    expect(rail.querySelector("[data-differs='true']")).not.toBeNull();
    expect(rail.textContent).toMatch(/From the court's records/);
    expect(rail.textContent).toMatch(/The court's record is used\./);
  });

  it("Latest Order: Show the Order without the date; with the latest order's reading in use, no 'found in the order' line and 'Counted from this order'", async () => {
    const c = detail({ next_date_from_orders: ND } as Partial<CaseDetail>);
    browserApi({ ...overviewRoutes(c, ownership(actions())), [`GET ${BASE}/orders`]: { items: [ORDER], total: 1 } });
    renderWithClient(<Overview caseRef={REF} />);
    const latest = await screen.findByRole("region", { name: "Latest Order" });
    const summary = await within(latest).findByRole("button", { name: /Show the Order/ });
    expect(summary.textContent).toBe("Show the Order");
    expect(within(latest).queryByText(/Next date found in the order/)).toBeNull();
    const card = screen.getByRole("region", { name: "Next Date From Orders" });
    await waitFor(() => expect(card.querySelector("[data-reading-line]")).toHaveTextContent(/^20 Nov 2026 · Counted from this order$/));
  });

  it("an older reading in use keeps the 'found in the order' line on the Latest Order card", async () => {
    const c = detail({ next_date_from_orders: { ...ND, order: { ...ND.order, id: "o-3" } } } as Partial<CaseDetail>);
    browserApi({ ...overviewRoutes(c, ownership(actions())), [`GET ${BASE}/orders`]: { items: [ORDER], total: 1 } });
    renderWithClient(<Overview caseRef={REF} />);
    const latest = await screen.findByRole("region", { name: "Latest Order" });
    expect(await within(latest).findByText(/Next date found in the order: 20 Nov 2026/)).toBeInTheDocument();
  });

  it("Next Date From Orders is a card with View All to #next-dates, and its three buttons share one toolbar", async () => {
    const c = detail({
      next_date_from_orders: ND,
      workflow: {
        ...detail().workflow,
        next_dates: true,
        next_date_report: true,
        next_date_correct: true,
        next_date_target: { id: "nd-1", next_date: "2026-11-20", corrected: false, order: { id: "o-4", order_no: "4", order_date: "2026-10-12" } },
      },
    } as Partial<CaseDetail>);
    browserApi({ ...overviewRoutes(c, ownership(actions())), [`GET ${BASE}/orders`]: { items: [ORDER], total: 1 } });
    renderWithClient(<Overview caseRef={REF} />);
    const card = await screen.findByRole("region", { name: "Next Date From Orders" });
    expect(within(card).getByRole("heading", { name: "Next Date From Orders" })).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "View All Next Dates" })).toHaveAttribute("href", `${BASE}/hearings#next-dates`);
    const toolbar = within(card).getByRole("button", { name: "Report Wrong Next Date" }).parentElement!;
    expect(within(toolbar).getAllByRole("button").map((b) => b.textContent)).toEqual(["Report Wrong Next Date", "Correct It", "Enter Next Date"]);
  });

  const doc = (id: string, group: string, extra: Partial<DocumentItem> = {}): DocumentItem =>
    ({
      id,
      doc_group: group,
      doc_type: "order",
      doc_type_label: "Order",
      doc_date: "2026-09-01",
      description: `${id} description`,
      original_filename: `${id}.pdf`,
      mime: "application/pdf",
      size_bytes: 2048,
      page_count: 2,
      uploaded_by: null,
      office: null,
      visibility: "case_scope",
      assistant_available: true,
      sourcetrace_status: "ingested",
      text_status: "extracted",
      archived_at: null,
      ...extra,
    }) as DocumentItem;

  function documents(records: DocumentItem[]) {
    browserApi({
      "GET /me": me(),
      [`GET ${BASE}/documents`]: (call: { url: string }) => {
        const g = new URL(call.url, "http://x").searchParams.get("group");
        return g === "court_record" ? { items: records, total: records.length } : { items: [], total: 0 };
      },
    });
  }

  it("Documents: court orders with no uploader have no Uploaded By column; one uploaded document on the page brings it back", async () => {
    documents([doc("o-1", "court_record"), doc("o-2", "court_record")]);
    const { unmount } = renderWithClient(<Documents caseRef={REF} />);
    let orders = await screen.findByRole("region", { name: "Court Orders" });
    expect(within(orders).queryByRole("columnheader", { name: "Uploaded By" })).toBeNull();
    expect(within(orders).getAllByText("2 pages").length).toBeGreaterThan(0);
    unmount();
    documents([doc("o-1", "court_record"), doc("o-3", "court_record", { uploaded_by: { name: "Edu Admin", office_code: "EDU", designation: null } })]);
    renderWithClient(<Documents caseRef={REF} />);
    orders = await screen.findByRole("region", { name: "Court Orders" });
    expect(within(orders).getByRole("columnheader", { name: "Uploaded By" })).toBeInTheDocument();
  });

  it("Documents: the visibility cell's text state is its own line after the badges row", async () => {
    documents([doc("o-1", "court_record")]);
    renderWithClient(<Documents caseRef={REF} />);
    const orders = await screen.findByRole("region", { name: "Court Orders" });
    const state = within(orders).getByText("Text: Searchable");
    const badges = within(orders).getByText("In Case Assistant").closest("div")!;
    expect(badges.contains(state)).toBe(false);
    expect(badges.nextElementSibling).toBe(state);
  });
});

/**
 * "What the Order Says" (design order-sections, decision 19): the reading loaded when the disclosure opens, the
 * next-date sentence marked, the badges, a judgment's facts with page links, the off-layout notice, the not-read states
 * with the old sentence, and no page links without the view right.
 */
describe("What the Order Says", () => {
  const ORDER = {
    kind: "interim",
    order_judge_name: null,
    download_status: "stored",
    document_id: "doc-1",
    text_status: "extracted",
    order_details: "ORDER",
    is_reportable: null,
    date_judgement_pronounced: null,
    date_judgement_reserved: null,
    next_date_status: "specific",
    next_date_found: "2026-03-04",
    next_date_rule: "list_on_date",
    next_date_phrase: "List this matter on 04.03.2026.",
    order_no: "1",
    order_date: "2026-01-28",
  };
  const BRIEF = {
    layout: "template",
    form: "interim",
    procedural: true,
    registrar: false,
    outcome: null,
    body_chars: 120,
    parts: [],
    has_compliance_directions: false,
    common_order: false,
    printed_case_no: null,
  };
  const BODY = "Heard Mr. Advocate A, learned counsel.\n\nIssue notice. List this matter on 04.03.2026.";
  const READING = {
    order_id: "o-1",
    layout: "template",
    form: "interim",
    heading: "ORDER",
    oral: false,
    cav: false,
    printed_date: "2026-01-28",
    author: null,
    neutral_citation: null,
    registrar: false,
    procedural: true,
    flags: [],
    outcome: null,
    body_text: BODY,
    paragraphs: [
      { label: null, page: 2, part: "body", txt: [0, 38] },
      { label: null, page: 2, part: "body", txt: [40, BODY.length] },
    ],
    parts: [],
    directions: [],
    acts: [],
    judgments: [],
    next_date: { txt: [54, BODY.length - 1], phrase: "List this matter on 04.03.2026." },
    common_order: null,
    made_from: { document_id: "doc-1", pdf_sha256: "a".repeat(64), parser_version: 1, parsed_at: "2026-11-15T10:00:00Z" },
  };
  const JUDGMENT_BODY = "1. Heard.\n\n2. The facts.\n\n3. The writ petition is allowed. The respondents are directed to pay.";
  const JUDGMENT = {
    ...READING,
    order_id: "o-2",
    form: "judgment",
    procedural: false,
    body_text: JUDGMENT_BODY,
    paragraphs: [
      { label: "1.", page: 2, part: "opening", txt: [0, 9] },
      { label: "2.", page: 2, part: "facts", txt: [11, 24] },
      { label: "3.", page: 3, part: "conclusion", txt: [26, JUDGMENT_BODY.length] },
    ],
    parts: [
      { part: "opening", page: 2, txt: [0, 9] },
      { part: "facts", page: 2, txt: [11, 24] },
      { part: "conclusion", page: 3, txt: [26, JUDGMENT_BODY.length] },
    ],
    outcome: { value: "allowed", text: "The writ petition is allowed.", page: 3, txt: [29, 58] },
    directions: [
      {
        kind: "compliance",
        text: "The respondents are directed to pay.",
        addressee: "The respondents",
        period: { n: 30, unit: "days", from: "order_date", phrase: "within 30 days from the date of this order" },
        due_on: "2026-02-27",
        page: 3,
        txt: [59, JUDGMENT_BODY.length],
      },
      {
        kind: "procedural",
        text: "The respondents shall file an affidavit.",
        addressee: "The respondents",
        period: null,
        due_on: null,
        page: 3,
        txt: [59, 60],
      },
    ],
    acts: [{ act: "Assam Services (Pay) Act, 2017", provisions: ["3"], kind: "section", count: 2, page: 2, txt: [11, 20] }],
    judgments: [
      { citation: "(2015) 4 SCC 123", reporter: "SCC", year: 2015, case_name: "State of Assam v. Party K", count: 1, page: 2, txt: [11, 20] },
    ],
    next_date: { txt: null, phrase: "List after four weeks." },
  };

  async function openSays(n = 0) {
    const summaries = await screen.findAllByText("What the Order Says", { selector: "summary" });
    await userEvent.click(summaries[n]!);
  }

  it("an interim order: the text with the next-date sentence marked and the Procedural badge, loaded on opening", async () => {
    const { calls } = browserApi({
      "GET /me": me(READ),
      [`GET ${BASE}/orders`]: { items: [{ ...ORDER, id: "o-1", reading: BRIEF, reading_state: "read" }], total: 1 },
      [`GET ${BASE}/orders/o-1/sections`]: READING,
    });
    renderWithClient(<Orders caseRef={REF} />);
    await screen.findByText("Next Date Read:");
    expect(calls.some((c) => c.path.endsWith("/sections"))).toBe(false);
    await openSays();
    const region = await screen.findByRole("region", { name: "What the Order Says" });
    expect(within(region).getByText("Procedural")).toBeInTheDocument();
    const mark = region.querySelector("mark");
    expect(mark?.textContent).toBe("List this matter on 04.03.2026");
    expect(within(region).getByText("The next-date sentence is marked in the text.")).toBeInTheDocument();
    expect(within(region).queryByText("Outcome")).not.toBeInTheDocument();
    expect(region.textContent).not.toMatch(/PETITIONER|body_text/);
  });

  it("a judgment: Outcome, Directions with the time limit and Due By, Acts, Judgments Cited and part links to the page", async () => {
    browserApi({
      "GET /me": me(READ),
      [`GET ${BASE}/orders`]: {
        items: [{ ...ORDER, id: "o-2", kind: "judgment", reading: { ...BRIEF, form: "judgment", procedural: false, outcome: "allowed" }, reading_state: "read" }],
        total: 1,
      },
      [`GET ${BASE}/orders/o-2/sections`]: JUDGMENT,
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays();
    const region = await screen.findByRole("region", { name: "What the Order Says" });
    expect(within(region).getByText("Judgment")).toBeInTheDocument();
    expect(within(region).getByText("Allowed")).toBeInTheDocument();
    expect(within(region).getByText("Directions to the State")).toBeInTheDocument();
    expect(within(region).getByText("The respondents are directed to pay.")).toBeInTheDocument();
    expect(within(region).queryByText("The respondents shall file an affidavit.")).not.toBeInTheDocument();
    expect(within(region).getByText("Within 30 days from the date of the order")).toBeInTheDocument();
    expect(within(region).getByText("Due By 27 Feb 2026")).toBeInTheDocument();
    expect(within(region).getByText(/Section 3 · Assam Services \(Pay\) Act, 2017/)).toBeInTheDocument();
    expect(within(region).getByText(/State of Assam v\. Party K, \(2015\) 4 SCC 123/)).toBeInTheDocument();
    const facts = within(region).getByRole("link", { name: "Facts: open the PDF at page 2" });
    expect(facts).toHaveAttribute("href", `/api/backend${BASE}/orders/o-2/file?disposition=inline#page=2`);
    expect(within(region).getByRole("link", { name: "Conclusion: open the PDF at page 3" })).toHaveAttribute(
      "href",
      expect.stringMatching(/#page=3$/),
    );
    // the sentence not found in the text follows it, as before
    expect(within(region).getByText("“List after four weeks.”")).toBeInTheDocument();
  });

  it("an off-layout order says so; a common order names the printed case number", async () => {
    browserApi({
      "GET /me": me(READ),
      [`GET ${BASE}/orders`]: { items: [{ ...ORDER, id: "o-1", reading: { ...BRIEF, layout: "whole" }, reading_state: "read" }], total: 1 },
      [`GET ${BASE}/orders/o-1/sections`]: { ...READING, layout: "whole", common_order: { printed_case_no: "WP(C)/7013/2024" } },
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays();
    const region = await screen.findByRole("region", { name: "What the Order Says" });
    expect(within(region).getByText("This order does not follow the usual layout; shown as printed.")).toBeInTheDocument();
    expect(within(region).getByText("Common Order Under WP(C)/7013/2024")).toBeInTheDocument();
  });

  it("each reading state shows its title and note, with the next-date sentence", async () => {
    const { calls } = browserApi({
      "GET /me": me(READ),
      [`GET ${BASE}/orders`]: {
        items: [
          { ...ORDER, id: "o-1", reading: null, reading_state: "not_read_yet" },
          { ...ORDER, id: "o-2", reading: null, reading_state: "scanned", text_status: "none", next_date_phrase: "List after two weeks." },
          { ...ORDER, id: "o-3", reading: null, reading_state: "text_failed", text_status: "failed", next_date_phrase: "List after three weeks." },
          { ...ORDER, id: "o-4", reading: null, reading_state: "reading_failed", next_date_phrase: "List after four weeks." },
        ],
        total: 4,
      },
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays(0);
    expect(await screen.findByText("Not Read Yet")).toBeInTheDocument();
    expect(screen.getByText("“List this matter on 04.03.2026.”")).toBeInTheDocument();
    await openSays(1);
    expect(await screen.findByText("Scanned, Not Read")).toBeInTheDocument();
    expect(screen.getByText("“List after two weeks.”")).toBeInTheDocument();
    await openSays(2);
    expect(await screen.findByText("Text Could Not Be Read")).toBeInTheDocument();
    expect(screen.getByText("The text of this order could not be taken from its PDF.")).toBeInTheDocument();
    expect(screen.getByText("“List after three weeks.”")).toBeInTheDocument();
    await openSays(3);
    expect(await screen.findByText("Not Read Into Parts")).toBeInTheDocument();
    expect(
      screen.getByText("This order's text could not be read into its parts; it is listed for the administrators."),
    ).toBeInTheDocument();
    expect(screen.getByText("“List after four weeks.”")).toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/sections"))).toBe(false);
  });

  it("withheld shows the court's sentence alone, and nothing about the text", async () => {
    browserApi({
      "GET /me": me(READ),
      [`GET ${BASE}/orders`]: {
        items: [{ ...ORDER, id: "o-1", reading: null, reading_state: "withheld", text_status: "failed" }],
        total: 1,
      },
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays();
    expect(await screen.findByText("“List this matter on 04.03.2026.”")).toBeInTheDocument();
    for (const t of ["Not Read Yet", "Text Could Not Be Read", "Not Read Into Parts", "Scanned, Not Read"]) {
      expect(screen.queryByText(t)).not.toBeInTheDocument();
    }
  });

  it("no client-side documents.view decision: the server's state alone decides", async () => {
    browserApi({
      "GET /me": me(["cases.view_scope"]),
      [`GET ${BASE}/orders`]: {
        items: [
          { ...ORDER, id: "o-1", reading: BRIEF, reading_state: "read" },
          { ...ORDER, id: "o-2", reading: null, reading_state: "text_failed", next_date_phrase: "List after two weeks." },
        ],
        total: 2,
      },
      [`GET ${BASE}/orders/o-1/sections`]: READING,
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays(0);
    expect(await screen.findByRole("region", { name: "What the Order Says" })).toBeInTheDocument();
    await openSays(1);
    expect(await screen.findByText("Text Could Not Be Read")).toBeInTheDocument();
  });

  it("a no_reading answer shows the state the server names", async () => {
    browserApi({
      "GET /me": me(READ),
      [`GET ${BASE}/orders`]: { items: [{ ...ORDER, id: "o-1", reading: BRIEF, reading_state: "read" }], total: 1 },
      [`GET ${BASE}/orders/o-1/sections`]: () =>
        json(404, {
          detail: { code: "no_reading", message: "this order has not been read yet", text_status: "extracted", reading_state: "reading_failed" },
        }),
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays();
    expect(await screen.findByText("Not Read Into Parts")).toBeInTheDocument();
  });

  it("an order read after the list was loaded answers no_reading: Not Read Yet", async () => {
    browserApi({
      "GET /me": me(READ),
      [`GET ${BASE}/orders`]: { items: [{ ...ORDER, id: "o-1", reading: BRIEF, reading_state: "read" }], total: 1 },
      [`GET ${BASE}/orders/o-1/sections`]: () =>
        json(404, { detail: { code: "no_reading", message: "this order has not been read yet", text_status: "extracted" } }),
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays();
    expect(await screen.findByText("Not Read Yet")).toBeInTheDocument();
  });

  it("no reading and no page links when the server withholds it", async () => {
    const { calls } = browserApi({
      "GET /me": me(["cases.view_scope"]),
      [`GET ${BASE}/orders`]: { items: [{ ...ORDER, id: "o-2", reading: null, reading_state: "withheld" }], total: 1 },
      [`GET ${BASE}/orders/o-2/sections`]: JUDGMENT,
    });
    renderWithClient(<Orders caseRef={REF} />);
    await openSays();
    expect(await screen.findByText("“List this matter on 04.03.2026.”")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "What the Order Says" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /open the PDF at page/ })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/sections"))).toBe(false);
  });
});
