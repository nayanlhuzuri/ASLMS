import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CourtSearch } from "@/components/search/CourtSearch";
import type { CaseDetail } from "@/lib/api/types";
import { caseDetail } from "@/test/caseDetail";
import { chain, COURTS, enterer, entry, FOUND, HC, HC_TYPES, HELD, lookup, MATCH, SCI, SCI_TYPES } from "@/test/caseEntry";
import { nav, resetNav } from "@/test/nav";
import { browserApi, makeMe, primaryActions, renderWithClient, toastStatus } from "@/test/render";

import { CourtOrderDialog, EntryRail, EntryRecord, FoundLaterNotice, HearingUpdateDialog, orderForm } from "./CaseEntry";
import { CaseChain } from "./Chain";
import { EnterCase } from "./EnterCase";

const REF = "ASLMS-SCI-CASE-2026-000001";
const API = `/cases/${REF}`;

function manualCase(extra: Partial<CaseDetail> = {}): CaseDetail {
  return caseDetail({
    ref_no: "ASLMS/SCI/CASE/2026/000001",
    manual_entry: true,
    court_family: null,
    workflow: { note_mode: "draft", upload: true, set_stage: true, next_dates: true, next_date_report: false, next_date_correct: false, close: false, reopen: false },
    ...extra,
  } as Partial<CaseDetail>);
}

function enterRoutes(extra: Record<string, unknown> = {}) {
  return {
    "GET /me": enterer(),
    "GET /reference/courts": { items: COURTS },
    [`GET /reference/courts/${HC.id}/case-types`]: HC_TYPES,
    [`GET /reference/courts/${SCI.id}/case-types`]: SCI_TYPES,
    ...extra,
  };
}

async function chooseCourt(id: string) {
  await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Court" }), id);
}

beforeEach(() => resetNav("/case-entries/new"));

describe("Enter a Case, step 1 by court family (decision 55)", () => {
  it("a High Court seat: CNR or number with a filing tick, and Check the Court Record", async () => {
    browserApi(enterRoutes());
    renderWithClient(<EnterCase params={{}} />);
    await chooseCourt(HC.id);
    expect(screen.getByRole("radiogroup", { name: "Identify the Case By" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "This Is a Filing Number" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /Number As Printed/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Check the Court Record" })).toBeInTheDocument();
    expect(primaryActions(document.body)).toEqual(["Check the Court Record"]);
  });

  it("a forum: its own case types, the number as printed, Ask for It, and Continue", async () => {
    browserApi(enterRoutes());
    renderWithClient(<EnterCase params={{}} />);
    await chooseCourt(SCI.id);
    expect(screen.queryByRole("radiogroup", { name: "Identify the Case By" })).toBeNull();
    expect(screen.getByRole("textbox", { name: /Number As Printed/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Missing Case Type? Ask for It" })).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: /SLP\(C\)/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeInTheDocument();
  });

  it("checks the minimum before any call", async () => {
    const api = browserApi(enterRoutes());
    renderWithClient(<EnterCase params={{}} />);
    await chooseCourt(HC.id);
    await userEvent.click(screen.getByRole("button", { name: "Check the Court Record" }));
    expect(screen.getAllByText("Required.").length).toBeGreaterThan(0);
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("a login without Enter Cases in a department is told so", async () => {
    browserApi({ ...enterRoutes(), "GET /me": makeMe(["cases.view_scope", "cases.enter"]) });
    renderWithClient(<EnterCase params={{}} />);
    expect(await screen.findByText(/needs a membership of a department/)).toBeInTheDocument();
  });

  it("fills the form from the address (Search's values)", async () => {
    browserApi(enterRoutes());
    renderWithClient(<EnterCase params={{ est: "GAHC01", type_name: "WP(C)", number: "1234", year: "2026" }} />);
    expect(await screen.findByRole("combobox", { name: "Court" })).toHaveValue(HC.id);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Case Type" })).toHaveValue("ct-wpc"));
    expect(screen.getByRole("textbox", { name: "Number" })).toHaveValue("1234");
  });
});

describe("Enter a Case, steps 2 and 3", () => {
  it("found: the comparison with the difference marked, the band, Confirm and Claim, then only Our Side and the subject", async () => {
    const api = browserApi(
      enterRoutes({
        "POST /case-entries/lookup": FOUND,
        "POST /case-entries": { case_id: "c-found", ref_no: "ASLMS/GHC/CASE/2026/000777", state: "court" },
      }),
    );
    renderWithClient(<EnterCase params={{ est: "GAHC01", type_name: "WP(C)", number: "1243", year: "2026" }} />);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Case Type" })).toHaveValue("ct-wpc"));
    await userEvent.click(screen.getByRole("button", { name: "Check the Court Record" }));
    const table = await screen.findByRole("table", { name: "Court Record Found" });
    const numberRow = within(table).getByRole("rowheader", { name: "Number" }).closest("tr")!;
    expect(within(numberRow).getByText("Differs")).toBeInTheDocument();
    expect(screen.getByText("Strong Match for Your Department")).toBeInTheDocument();
    expect(screen.getByText("Answered from the records ASLMS holds; no court call was made.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Not This Case: Edit What I Typed" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirm and Claim" }));
    expect(screen.queryByRole("button", { name: /Dates/ })).toBeNull();
    expect(screen.getByRole("radio", { name: "Petitioner" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add Petitioner" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Save and Claim" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith("/cases/ASLMS-GHC-CASE-2026-000777"));
    const save = api.calls.find((c) => c.method === "POST" && c.path === "/case-entries")!;
    expect(save.body).toMatchObject({ lookup_id: "lk-1", office_code: "EDU", confirm: true });
    expect(Object.keys((save.body as { values: object }).values)).toEqual(
      expect.arrayContaining(["court_id", "case_type_id", "number", "year", "our_side", "subject"]),
    );
    expect((save.body as { values: Record<string, unknown> }).values.parties).toBeUndefined();
  });

  it("not covered: saved as a Manual Entry with the details", async () => {
    const api = browserApi(
      enterRoutes({
        "POST /case-entries/lookup": lookup({ outcome: "not_covered", calls: 0 }),
        "POST /case-entries": { case_id: "c-9", ref_no: "ASLMS/SCI/CASE/2026/000001", state: "manual" },
      }),
    );
    renderWithClient(<EnterCase params={{}} />);
    await chooseCourt(SCI.id);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Case Type" }), "ct-slp");
    await userEvent.type(screen.getByRole("textbox", { name: "Number" }), "451");
    await userEvent.type(screen.getByRole("textbox", { name: "Year" }), "2026");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("ASLMS cannot check this court automatically. Save as a Manual Entry.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("button", { name: /Dates/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save and Claim" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith("/cases/ASLMS-SCI-CASE-2026-000001"));
    const save = api.calls.find((c) => c.method === "POST" && c.path === "/case-entries")!;
    expect(save.body).toMatchObject({ confirm: false, values: { court_id: SCI.id, case_type_id: "ct-slp", number: 451, year: 2026 } });
  });

  it("the Insights group is offered to every officer who may enter a case, from the server's active groups", async () => {
    const api = browserApi(
      enterRoutes({
        "GET /case-entries/subject-groups": { items: [{ id: "g-land", label: "Land and Revenue" }, { id: "g-svc", label: "Service" }] },
        "POST /case-entries/lookup": lookup({ outcome: "not_covered", calls: 0 }),
        "POST /case-entries": { case_id: "c-9", ref_no: "ASLMS/SCI/CASE/2026/000001", state: "manual" },
      }),
    );
    renderWithClient(<EnterCase params={{}} />);
    await chooseCourt(SCI.id);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Case Type" }), "ct-slp");
    await userEvent.type(screen.getByRole("textbox", { name: "Number" }), "452");
    await userEvent.type(screen.getByRole("textbox", { name: "Year" }), "2026");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByText("ASLMS cannot check this court automatically. Save as a Manual Entry.");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await userEvent.click(screen.getByRole("button", { name: /Subject and Grouping/ }));
    const group = await screen.findByRole("combobox", { name: "Insights Group" });
    expect(within(group).getAllByRole("option").map((o) => o.textContent)).toEqual(["No Group", "Land and Revenue", "Service"]);
    await userEvent.selectOptions(group, "g-svc");
    await userEvent.click(screen.getByRole("button", { name: "Save and Claim" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path === "/case-entries")).toBe(true));
    const save = api.calls.find((c) => c.method === "POST" && c.path === "/case-entries")!;
    expect((save.body as { values: Record<string, unknown> }).values.insight_group_id).toBe("g-svc");
    expect(api.calls.some((c) => c.path.startsWith("/admin/insights"))).toBe(false);
  });

  it("no Insights group field while the list is not open to the reader", async () => {
    browserApi(
      enterRoutes({
        "POST /case-entries/lookup": lookup({ outcome: "not_covered", calls: 0 }),
      }),
    );
    renderWithClient(<EnterCase params={{}} />);
    await chooseCourt(SCI.id);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Case Type" }), "ct-slp");
    await userEvent.type(screen.getByRole("textbox", { name: "Number" }), "453");
    await userEvent.type(screen.getByRole("textbox", { name: "Year" }), "2026");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByText("ASLMS cannot check this court automatically. Save as a Manual Entry.");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await userEvent.click(screen.getByRole("button", { name: /Subject and Grouping/ }));
    expect(await screen.findByRole("textbox", { name: "Subject" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Insights Group" })).toBeNull();
  });

  it("unavailable: the reason in words", async () => {
    browserApi(enterRoutes({ "POST /case-entries/lookup": lookup({ outcome: "unavailable", reason: "napix_busy" }) }));
    renderWithClient(<EnterCase params={{ cnr: "GAHC010012342026" }} />);
    await userEvent.click(await screen.findByRole("button", { name: "Check the Court Record" }));
    expect(await screen.findByText(/could not be checked now \(the court gateway is busy\)/)).toBeInTheDocument();
  });

  it("held by another department: the notice names it, Ask the Holding Department, and nothing to save", async () => {
    const api = browserApi(enterRoutes({ "POST /case-entries/lookup": HELD, "POST /case-entries/ask-holder": () => new Response(null, { status: 204 }) }));
    renderWithClient(<EnterCase params={{ cnr: "GAHC010012342026" }} />);
    await userEvent.click(await screen.findByRole("button", { name: "Check the Court Record" }));
    expect(await screen.findByText(/Health already holds this case as ASLMS\/GHC\/CASE\/2026\/000778/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Ask the Holding Department" }));
    const dialog = await screen.findByRole("dialog", { name: "Ask the Holding Department" });
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Your Remark" }), "Please suggest this case to Education.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("The holding department has been asked."));
    expect(api.calls.find((c) => c.path === "/case-entries/ask-holder")!.body).toMatchObject({ lookup_id: "lk-1" });
  });
});

describe("the case page of a manual case (decision 55)", () => {
  it("the rail: who entered it, the not-covered line, and both buttons by function", async () => {
    browserApi({ "GET /me": enterer(["next_dates.review"]), [`GET ${API}/entry`]: entry() });
    const onAction = vi.fn();
    renderWithClient(<EntryRail c={manualCase()} caseRef={REF} onAction={onAction} />);
    expect(await screen.findByText(/^Entered by Education on/)).toBeInTheDocument();
    expect(screen.getByText("ASLMS cannot check this court automatically.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Update After Hearing" }));
    await userEvent.click(screen.getByRole("button", { name: "Edit Entry" }));
    expect(onAction.mock.calls).toEqual([["hearing_update"], ["entry_edit"]]);
  });

  it("the rail without the functions shows no button", async () => {
    browserApi({ "GET /me": makeMe(["cases.view_scope"]), [`GET ${API}/entry`]: entry() });
    renderWithClient(<EntryRail c={manualCase()} caseRef={REF} onAction={() => {}} />);
    expect(await screen.findByText(/^Entered by Education on/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("Court Record Found: This Is Our Case confirms and says what happened", async () => {
    const api = browserApi({
      "GET /me": enterer(),
      [`GET ${API}/entry`]: entry({ matches: [MATCH] }),
      [`POST ${API}/entry/matches/m-1/confirm`]: { ...MATCH, status: "confirmed", result: "linked" },
    });
    renderWithClient(<FoundLaterNotice c={manualCase()} caseRef={REF} />);
    expect(await screen.findByText("Court Record Found")).toBeInTheDocument();
    expect(screen.getByText("WP(C) 9999/2026")).toBeInTheDocument();
    expect(screen.getByText("Found by the Court Check")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "This Is Our Case" }));
    const dialog = await screen.findByRole("dialog", { name: "This Is Our Case" });
    await userEvent.click(within(dialog).getByRole("button", { name: "This Is Our Case" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("Linked. The court's record is being fetched."));
    expect(api.calls.find((c) => c.path.endsWith("/confirm"))!.body).toEqual({ office_code: "EDU" });
  });

  it("Not Our Case needs a remark", async () => {
    const api = browserApi({
      "GET /me": enterer(),
      [`GET ${API}/entry`]: entry({ matches: [MATCH] }),
      [`POST ${API}/entry/matches/m-1/reject`]: { ...MATCH, status: "rejected" },
    });
    renderWithClient(<FoundLaterNotice c={manualCase()} caseRef={REF} />);
    await userEvent.click(await screen.findByRole("button", { name: "Not Our Case" }));
    const dialog = await screen.findByRole("dialog", { name: "Not Our Case" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Not Our Case" }));
    expect(api.calls.some((c) => c.path.endsWith("/reject"))).toBe(false);
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Remark" }), "Different parties.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Not Our Case" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("Marked as not your case."));
    expect(api.calls.find((c) => c.path.endsWith("/reject"))!.body).toEqual({ remark: "Different parties.", office_code: "EDU" });
  });

  it("the Entry Record lists every version and Edit Entry sends only what changed, with the reason", async () => {
    const api = browserApi({
      "GET /me": enterer(),
      [`GET ${API}/entry`]: entry(),
      "GET /reference/courts": { items: COURTS },
      [`GET /reference/courts/${SCI.id}/case-types`]: SCI_TYPES,
      [`PATCH ${API}/entry`]: entry({ current_version: 3 }),
    });
    renderWithClient(<EntryRecord c={manualCase()} caseRef={REF} />);
    const versions = await screen.findByRole("table", { name: "Versions" });
    expect(within(versions).getByText("Corrected")).toBeInTheDocument();
    expect(within(versions).getByText("The subject was missing.")).toBeInTheDocument();
    expect(await screen.findByText("SLP(C)")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Edit Entry" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit Entry" });
    const subject = within(dialog).getByRole("textbox", { name: "Subject" });
    await userEvent.clear(subject);
    await userEvent.type(subject, "Service matter: pay");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save Correction" }));
    expect(api.calls.some((c) => c.method === "PATCH")).toBe(false);
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Reason for the Correction" }), "Subject made exact.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save Correction" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(api.calls.find((c) => c.method === "PATCH")!.body).toEqual({
      values: { subject: "Service matter: pay" },
      reason: "Subject made exact.",
      office_code: "EDU",
    });
  });

  it("Edit Entry keeps a group turned off since as chosen, named in words, and never sends it unchanged", async () => {
    const api = browserApi({
      "GET /me": enterer(),
      [`GET ${API}/entry`]: entry({ current: { ...entry().current, insight_group_id: "g-old" } }),
      "GET /case-entries/subject-groups": { items: [{ id: "g-land", label: "Land and Revenue" }] },
      "GET /reference/courts": { items: COURTS },
      [`GET /reference/courts/${SCI.id}/case-types`]: SCI_TYPES,
      [`PATCH ${API}/entry`]: entry({ current_version: 3 }),
    });
    renderWithClient(<EntryRecord c={manualCase()} caseRef={REF} />);
    await userEvent.click(await screen.findByRole("button", { name: "Edit Entry" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit Entry" });
    const group = await within(dialog).findByRole("combobox", { name: "Insights Group" });
    expect(group).toHaveValue("g-old");
    expect(within(group).getByRole("option", { name: "A Group No Longer in Use" })).toBeInTheDocument();
    const subject = within(dialog).getByRole("textbox", { name: "Subject" });
    await userEvent.clear(subject);
    await userEvent.type(subject, "Service matter: arrears");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Reason for the Correction" }), "Subject made exact.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save Correction" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PATCH")).toBe(true));
    expect((api.calls.find((c) => c.method === "PATCH")!.body as { values: object }).values).toEqual({ subject: "Service matter: arrears" });
  });

  it("no Entry Record for a case not entered by hand (the API answers 404)", async () => {
    const api = browserApi({ "GET /me": enterer() });
    renderWithClient(<EntryRecord c={caseDetail()} caseRef={REF} />);
    await waitFor(() => expect(api.calls.some((c) => c.path === `${API}/entry`)).toBe(true));
    await waitFor(() => expect(screen.queryByRole("status", { busy: true })).toBeNull());
    expect(screen.queryByRole("heading", { name: "Entry Record" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("the Case Chain panel (decisions 45 to 47)", () => {
  it("shows the stages with their relation, End Link and Link Another Stage for the holder, and Enter This Case for a suggestion", async () => {
    browserApi({
      "GET /me": enterer(),
      [`GET ${API}`]: manualCase(),
      [`GET ${API}/chain`]: chain(),
      [`GET ${API}/chain/suggestions`]: {
        items: [
          {
            lower_court_row_id: "lc-1",
            level: "dc",
            court_name: "District Court, Kamrup",
            case_no_text: "Title Suit 12/2020",
            decision_date: "2021-03-01",
            action: "enter",
            case: null,
            enter: { court_id: "court-dc", court_name: "District Court, Kamrup", number_as_printed: "T.S. 12/2020" },
          },
        ],
      },
    });
    renderWithClient(<CaseChain caseRef={REF} />);
    const list = await screen.findByRole("list", { name: "Case Chain" });
    expect(within(list).getByText(/Appeal/)).toBeInTheDocument();
    expect(within(list).getByText("This Case")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "End Link" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Link Another Stage" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Enter This Case" })).toHaveAttribute(
      "href",
      "/case-entries/new?court=court-dc&printed=T.S.+12%2F2020",
    );
  });

  it("a reader who is not the holder sees the chain only", async () => {
    browserApi({
      "GET /me": makeMe(["cases.view_all"], "state_oversight", { memberships: [] }),
      [`GET ${API}`]: manualCase(),
      [`GET ${API}/chain`]: chain(),
      [`GET ${API}/chain/suggestions`]: { items: [] },
    });
    renderWithClient(<CaseChain caseRef={REF} />);
    expect(await screen.findByRole("list", { name: "Case Chain" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "End Link" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Link Another Stage" })).toBeNull();
  });
});

describe("Search: Not Found? Enter This Case", () => {
  it("offers the form with the CNR searched, for a holder of Enter Cases only", async () => {
    browserApi({
      "GET /me": enterer(["cases.search_court"]),
      "GET /reference/case-types": [],
      "POST /cases/search-court": { source: "court", calls: 1, created: 0, items: [], unmatched: [] },
    });
    renderWithClient(<CourtSearch />);
    await userEvent.type(await screen.findByLabelText("CNR (16 Characters)"), "GAHC010012342026");
    await userEvent.click(screen.getByRole("button", { name: "Search the Court" }));
    expect(await screen.findByRole("link", { name: "Not Found? Enter This Case" })).toHaveAttribute(
      "href",
      "/case-entries/new?cnr=GAHC010012342026",
    );
  });
});

describe("Update After Hearing and Upload a Court Order (decisions 42 and 44)", () => {
  const TYPES = { items: [], upload: { max_bytes: 20_000_000, extensions: ["pdf", "docx", "jpg"] } };

  it("records the hearing, then uploads the order of the hearing as a court order", async () => {
    const api = browserApi({
      "GET /me": enterer(["next_dates.review"]),
      "GET /documents/types": TYPES,
      [`POST ${API}/hearing-update`]: { id: "c-1" },
      [`POST ${API}/documents`]: { id: "d-1", ref_no: "DOC-1" },
    });
    const onDone = vi.fn();
    renderWithClient(<HearingUpdateDialog c={manualCase()} caseRef={REF} onClose={() => {}} onDone={onDone} />);
    const dialog = await screen.findByRole("dialog", { name: "Update After Hearing" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Save Update" }));
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.clear(within(dialog).getByLabelText("Hearing Date"));
    await userEvent.type(within(dialog).getByLabelText("Hearing Date"), "2026-12-10");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "What Happened" }), "Arguments heard in part.");
    await userEvent.selectOptions(within(dialog).getByRole("combobox", { name: "Outcome" }), "adjourned");
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "No Date Given" }));
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Why No Date Was Given" }), "Bench not sitting.");
    const file = new File(["%PDF-1.7"], "order.pdf", { type: "application/pdf" });
    await userEvent.upload(within(dialog).getByLabelText(/Order \(PDF, Word or Image\)/), file);
    await userEvent.selectOptions(within(dialog).getByRole("combobox", { name: "Kind of Order" }), "interim");
    // decision 44: an attached order needs the person's own tick; without it nothing is sent
    const tick = within(dialog).getByRole("checkbox", { name: "This is the court's order as issued." });
    expect(tick).not.toBeChecked();
    await userEvent.click(within(dialog).getByRole("button", { name: "Save Update" }));
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
    expect(tick).toHaveAttribute("aria-invalid", "true");
    await userEvent.click(tick);
    await userEvent.click(within(dialog).getByRole("button", { name: "Save Update" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledWith("The hearing update is saved."));
    expect(api.calls.find((c) => c.path.endsWith("/hearing-update"))!.body).toMatchObject({
      hearing_date: "2026-12-10",
      outcome: "adjourned",
      next_date: null,
      no_date_reason: "Bench not sitting.",
      office_code: "EDU",
    });
    const form = api.calls.find((c) => c.path.endsWith("/documents"))!.body as FormData;
    expect(form.get("doc_type")).toBe("uploaded_order");
    expect(form.get("order_kind")).toBe("interim");
    expect(form.get("doc_date")).toBe("2026-12-10");
    expect(form.get("court_order_confirmed")).toBe("true");
  });

  it("a hearing update without an order asks for no confirmation; choosing another file clears the tick", async () => {
    browserApi({ "GET /me": enterer(["next_dates.review"]), "GET /documents/types": TYPES });
    renderWithClient(<HearingUpdateDialog c={manualCase()} caseRef={REF} onClose={() => {}} onDone={() => {}} />);
    const dialog = await screen.findByRole("dialog", { name: "Update After Hearing" });
    expect(within(dialog).queryByRole("checkbox", { name: "This is the court's order as issued." })).toBeNull();
    const field = within(dialog).getByLabelText(/Order \(PDF, Word or Image\)/);
    await userEvent.upload(field, new File(["%PDF"], "a.pdf", { type: "application/pdf" }));
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "This is the court's order as issued." }));
    expect(within(dialog).getByRole("checkbox", { name: "This is the court's order as issued." })).toBeChecked();
    await userEvent.upload(field, new File(["%PDF"], "b.pdf", { type: "application/pdf" }));
    expect(within(dialog).getByRole("checkbox", { name: "This is the court's order as issued." })).not.toBeChecked();
  });

  it("orderForm sends the confirmation only as the person ticked it", () => {
    const file = new File(["%PDF"], "o.pdf", { type: "application/pdf" });
    const draft = { file, problem: null, kind: "final", date: "2026-12-01" };
    expect(orderForm({ ...draft, confirmed: false }, "2026-12-01").get("court_order_confirmed")).toBe("false");
    expect(orderForm({ ...draft, confirmed: true }, "2026-12-01").get("court_order_confirmed")).toBe("true");
  });

  it("Upload a Court Order needs the kind, the date and the confirmation", async () => {
    const api = browserApi({ "GET /me": enterer(), "GET /documents/types": TYPES, [`POST ${API}/documents`]: { id: "d-1" } });
    const onDone = vi.fn();
    renderWithClient(<CourtOrderDialog caseRef={REF} onClose={() => {}} onDone={onDone} />);
    const dialog = await screen.findByRole("dialog", { name: "Upload a Court Order" });
    await userEvent.upload(within(dialog).getByLabelText(/Order \(PDF, Word or Image\)/), new File(["%PDF"], "o.pdf", { type: "application/pdf" }));
    await userEvent.selectOptions(within(dialog).getByRole("combobox", { name: "Kind of Order" }), "final");
    await userEvent.type(within(dialog).getByLabelText("Order Date"), "2026-12-01");
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload Order" }));
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "This is the court's order as issued." }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Upload Order" }));
    await waitFor(() => expect(onDone).toHaveBeenCalledWith("The court order is uploaded. Its text is read in the background."));
    expect((api.calls.find((c) => c.method === "POST")!.body as FormData).get("order_kind")).toBe("final");
  });
});
