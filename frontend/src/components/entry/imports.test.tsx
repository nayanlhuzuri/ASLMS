import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { InboxFrame } from "@/components/inbox/InboxFrame";
import { enterer } from "@/test/caseEntry";
import { bulkEnterer, detail, FOUND_ROW, HELD_ROW, IMPORT_ID, row, sheet } from "@/test/caseImport";
import { nav, resetNav } from "@/test/nav";
import { browserApi, makeMe, primaryActions, renderWithClient, toastStatus } from "@/test/render";

import { ImportReview } from "./ImportReview";
import { Imports } from "./Imports";

const ONE = `/case-entries/imports/${IMPORT_ID}`;

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

beforeEach(() => resetNav("/case-entries/imports"));

describe("Enter From a Sheet, the list (decision 55)", () => {
  it("shows the template, Check a Sheet as the one primary and the sheets checked", async () => {
    browserApi({ "GET /me": bulkEnterer(), "GET /case-entries/imports": { items: [sheet()], total: 1 } });
    renderWithClient(<Imports />);
    const table = await screen.findByRole("table", { name: /Sheets checked/ });
    expect(within(table).getByText("education-register.xlsx")).toBeInTheDocument();
    expect(within(table).getByText("Checked")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download Template" })).toHaveAttribute("href", "/api/backend/case-entries/imports/template");
    expect(primaryActions(document.body)).toEqual(["Check a Sheet"]);
  });

  it("checks a sheet: the file and the department sent, the toast carried to the sheet's page", async () => {
    const api = browserApi({
      "GET /me": bulkEnterer(),
      "GET /case-entries/imports": { items: [], total: 0 },
      "POST /case-entries/imports": sheet(),
    });
    renderWithClient(<Imports />);
    await userEvent.click(await screen.findByRole("button", { name: "Check a Sheet" }));
    const dialog = screen.getByRole("dialog", { name: "Check a Sheet" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Check Sheet" }));
    expect(within(dialog).getByText("Choose the Excel sheet to check.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.upload(within(dialog).getByLabelText("Excel Sheet"), new File(["x"], "register.xlsx"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Check Sheet" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith(ONE));
    const post = api.calls.find((c) => c.method === "POST")!;
    expect((post.body as FormData).get("office_code")).toBe("EDU");
    expect(((post.body as FormData).get("file") as File).name).toBe("register.xlsx");
  });

  it("says why the server could not read the sheet", async () => {
    browserApi({
      "GET /me": bulkEnterer(),
      "GET /case-entries/imports": { items: [], total: 0 },
      "POST /case-entries/imports": json(400, { detail: { code: "bad_file", message: 'the sheet has no column "CNR"' } }),
    });
    renderWithClient(<Imports />);
    await userEvent.click(await screen.findByRole("button", { name: "Check a Sheet" }));
    const dialog = screen.getByRole("dialog", { name: "Check a Sheet" });
    await userEvent.upload(within(dialog).getByLabelText("Excel Sheet"), new File(["x"], "register.xlsx"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Check Sheet" }));
    expect(await within(dialog).findByText('ASLMS could not read this sheet: the sheet has no column "CNR".')).toBeInTheDocument();
  });

  it("a login without Enter Cases From a Sheet is told so and reads nothing", async () => {
    const api = browserApi({ "GET /me": enterer() });
    renderWithClient(<Imports />);
    expect(await screen.findByText(/Entering cases from a sheet needs a membership/)).toBeInTheDocument();
    expect(api.calls.some((c) => c.path.startsWith("/case-entries/imports"))).toBe(false);
  });

  it("the Case Inbox offers Enter From a Sheet beside Enter a Case only to its holders", async () => {
    browserApi({ "GET /me": bulkEnterer(), "GET /inbox/mine/counts": { files: 0 } });
    renderWithClient(<InboxFrame tab="with-me" params={{}}>{null}</InboxFrame>);
    expect(await screen.findByRole("link", { name: "Enter From a Sheet" })).toHaveAttribute("href", "/case-entries/imports");
    expect(primaryActions(document.body)).toEqual(["Enter a Case"]);
  });

  it("no Enter From a Sheet for an officer with Enter Cases only", async () => {
    browserApi({ "GET /me": enterer(), "GET /inbox/mine/counts": { files: 0 } });
    renderWithClient(<InboxFrame tab="with-me" params={{}}>{null}</InboxFrame>);
    expect(await screen.findByRole("link", { name: "Enter a Case" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Enter From a Sheet" })).toBeNull();
  });
});

describe("One case sheet (decisions 49 and 55)", () => {
  beforeEach(() => resetNav(ONE));

  it("checked: the rows with their states and Check the Court Records as the primary", async () => {
    const api = browserApi({
      "GET /me": bulkEnterer(),
      [`GET ${ONE}`]: detail(),
      [`POST ${ONE}/lookups`]: { queued: 2, by_family: { hc: 2 }, unavailable: 0, hours: 1 },
    });
    renderWithClient(<ImportReview id={IMPORT_ID} state={null} />);
    const table = await screen.findByRole("table", { name: /rows with what ASLMS found/ });
    expect(within(table).getByText("Ready to Look Up")).toBeInTheDocument();
    expect(within(table).getByText("Year: the year is not a year")).toBeInTheDocument();
    expect(within(table).getByText(/Finance holds ASLMS\/GHC\/CASE\/2026\/000555/)).toBeInTheDocument();
    expect(primaryActions(document.body)).toEqual(["Check the Court Records"]);
    await userEvent.click(screen.getByRole("button", { name: "Check the Court Records" }));
    const dialog = screen.getByRole("dialog", { name: "Check the Court Records" });
    expect(within(dialog).getByText(/2 rows are looked up/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start Checking" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("2 lookups queued; about 1 hour to finish."));
    expect(api.calls.some((c) => c.method === "POST" && c.path === `${ONE}/lookups`)).toBe(true);
  });

  it("looking up: the progress and no primary", async () => {
    browserApi({
      "GET /me": bulkEnterer(),
      [`GET ${ONE}`]: detail({ status: "looking_up", counts: { looking_up: 2, error: 1, not_covered: 1 }, waiting: 2, lookups_started_at: "2026-12-10T05:10:00Z" }),
    });
    renderWithClient(<ImportReview id={IMPORT_ID} state={null} />);
    expect(await screen.findByRole("progressbar", { name: "Court Lookups" })).toBeInTheDocument();
    expect(screen.getAllByText("2 of 4 rows still wait for the court system.").length).toBeGreaterThan(0);
    expect(primaryActions(document.body)).toEqual([]);
  });

  it("ready: the ticks, Tick All Exact Matches and Apply with the fingerprint and the ticked rows", async () => {
    const counts = { found: 1, not_found: 1, held_elsewhere: 1, error: 1 };
    const notFound = row({ row_no: 2, state: "not_found" });
    const api = browserApi({
      "GET /me": bulkEnterer(),
      [`GET ${ONE}`]: (call: { path: string }) =>
        call.path.includes("state=found")
          ? detail({ status: "ready", counts, rows: [FOUND_ROW], total: 1 })
          : detail({ status: "ready", counts, rows: [notFound, FOUND_ROW, HELD_ROW] }),
      [`POST ${ONE}/apply`]: { import_id: IMPORT_ID, status: "applied", counts: { claimed_court_record: 1, entered_by_hand: 1 } },
    });
    renderWithClient(<ImportReview id={IMPORT_ID} state={null} />);
    expect(await screen.findByText("0 of 1 exact match ticked.")).toBeInTheDocument();
    expect(primaryActions(document.body)).toEqual(["Apply Sheet"]);
    await userEvent.click(screen.getByRole("button", { name: "Tick All Exact Matches" }));
    expect(screen.getByRole("checkbox", { name: "Confirm row 3" })).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Apply Sheet" }));
    const dialog = screen.getByRole("dialog", { name: "Apply This Sheet" });
    expect(within(dialog).getByText("1 case claimed with the court's record (rows you ticked)")).toBeInTheDocument();
    expect(within(dialog).getByText("1 case saved as manual entries")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Apply and Claim" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("Sheet applied: 2 cases claimed for your department."));
    const post = api.calls.find((c) => c.method === "POST" && c.path === `${ONE}/apply`)!;
    expect(post.body).toEqual({ expect: "0123456789ab", confirm: [3] });
  });

  it("a changed plan is refused and explained", async () => {
    browserApi({
      "GET /me": bulkEnterer(),
      [`GET ${ONE}`]: detail({ status: "ready", counts: { not_found: 1 }, rows: [row({ state: "not_found" })] }),
      [`POST ${ONE}/apply`]: json(409, { detail: { code: "fingerprint_changed", message: "changed", fingerprint: "ba9876543210" } }),
    });
    renderWithClient(<ImportReview id={IMPORT_ID} state={null} />);
    await userEvent.click(await screen.findByRole("button", { name: "Apply Sheet" }));
    const dialog = screen.getByRole("dialog", { name: "Apply This Sheet" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Apply and Claim" }));
    expect(await within(dialog).findByText(/Something changed since you reviewed this sheet/)).toBeInTheDocument();
  });

  it("filters the rows by state through the address", async () => {
    browserApi({ "GET /me": bulkEnterer(), [`GET ${ONE}`]: detail({ counts: { ready: 1, found: 1, held_elsewhere: 1, error: 1 } }) });
    renderWithClient(<ImportReview id={IMPORT_ID} state={null} />);
    await userEvent.click(await screen.findByRole("button", { name: /Held by Another Department \(1\)/ }));
    expect(nav.replace).toHaveBeenCalledWith(`${ONE}?state=held_elsewhere`);
  });

  it("applied: what the apply did, the case links and no primary", async () => {
    browserApi({
      "GET /me": bulkEnterer(),
      [`GET ${ONE}`]: detail({
        status: "applied",
        applied_at: "2026-12-10T06:00:00Z",
        counts: { applied: 1, held_elsewhere: 1 },
        applied: { claimed_court_record: 1, left_held_elsewhere: 1 },
        rows: [{ ...FOUND_ROW, state: "applied", court_record: null, case: { case_id: "c-77", ref_no: "ASLMS/GHC/CASE/2026/000777" } }, HELD_ROW],
      }),
    });
    renderWithClient(<ImportReview id={IMPORT_ID} state={null} />);
    expect(await screen.findByText("Claimed with the Court's Record")).toBeInTheDocument();
    expect(screen.getByText("Left: Held by Another Department")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "ASLMS/GHC/CASE/2026/000777" })).toHaveAttribute("href", "/cases/ASLMS-GHC-CASE-2026-000777");
    expect(primaryActions(document.body)).toEqual([]);
  });

  it("a reader of another department's sheet, or the Super Administrator, sees it with no write button", async () => {
    browserApi({ "GET /me": makeMe(["cases.enter_bulk"], "super_admin"), [`GET ${ONE}`]: detail() });
    renderWithClient(<ImportReview id={IMPORT_ID} state={null} />);
    expect(await screen.findByRole("table", { name: /rows with what ASLMS found/ })).toBeInTheDocument();
    expect(primaryActions(document.body)).toEqual([]);
  });
});
