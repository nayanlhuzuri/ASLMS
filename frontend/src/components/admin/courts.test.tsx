import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { courtAdmin, COURTS, HC, HC_TYPES, SCI, SCI_TYPES } from "@/test/caseEntry";
import { nav, resetNav } from "@/test/nav";
import { browserApi, expectDataTable, makeMe, primaryActions, renderWithClient, toastStatus } from "@/test/render";

import { CourtCaseTypes } from "./CourtCaseTypes";
import { courtFilters, Courts, forumBody } from "./Courts";

const PAGE = { items: [courtAdmin(HC, { cases: 5400, case_types: 2 }), courtAdmin(SCI, { cases: 3 })], total: 2, limit: 50, offset: 0 };

beforeEach(() => resetNav("/admin/courts"));

describe("Courts and Forums (design manual-case-entry, decision 55)", () => {
  it("lists every court and forum; a NAPIX court offers Load Case Types, a forum Edit and Deactivate; one primary", async () => {
    const api = browserApi({
      "GET /me": makeMe(["admin.courts"], "super_admin"),
      "GET /admin/courts": PAGE,
      [`POST /admin/courts/${HC.id}/load-case-types`]: { queued: true, ref: "masters:case_types:GAHC01" },
    });
    renderWithClient(<Courts params={{}} />);
    const table = await screen.findByRole("table", { name: "Courts and Forums" });
    expectDataTable(table);
    const hcRow = within(table).getByRole("rowheader", { name: /Principal Seat/ }).closest("tr")!;
    expect(within(hcRow).getByText("NAPIX")).toBeInTheDocument();
    expect(within(hcRow).queryByRole("button", { name: "Edit" })).toBeNull();
    const sciRow = within(table).getByRole("rowheader", { name: /Supreme Court/ }).closest("tr")!;
    expect(within(sciRow).getByText("Kept Here")).toBeInTheDocument();
    expect(within(sciRow).getByRole("button", { name: "Deactivate" })).toBeInTheDocument();
    expect(within(sciRow).getByRole("link", { name: "Case Types of Supreme Court of India" })).toHaveAttribute("href", `/admin/courts/${SCI.id}`);
    expect(primaryActions(document.body)).toEqual(["Add Forum"]);
    await userEvent.click(within(hcRow).getByRole("button", { name: "Load Case Types" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("Queued. The case types are read from the court at the next run."));
    expect(api.calls.some((c) => c.method === "POST" && c.path.endsWith("/load-case-types"))).toBe(true);
  });

  it("filters by level, NAPIX or not and status, in the address", async () => {
    const api = browserApi({ "GET /me": makeMe(["admin.courts"], "super_admin"), "GET /admin/courts": PAGE });
    renderWithClient(<Courts params={{ level: "sc", family: "none", active: "false", q: "supreme" }} />);
    await screen.findByRole("table", { name: "Courts and Forums" });
    const call = api.calls.find((c) => c.path.startsWith("/admin/courts"))!;
    expect(call.path).toContain("level=sc");
    expect(call.path).toContain("family=none");
    expect(call.path).toContain("active=false");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Level" }), "tribunal");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(nav.push).toHaveBeenCalledWith("/admin/courts?q=supreme&level=tribunal&family=none&active=false");
    expect(courtFilters({ level: "bogus" }).level).toBe("");
  });

  it("Add Forum checks the code and sends name, level and code", async () => {
    const api = browserApi({
      "GET /me": makeMe(["admin.courts"], "super_admin"),
      "GET /admin/courts": PAGE,
      "POST /admin/courts": courtAdmin(COURTS[3]!),
    });
    renderWithClient(<Courts params={{}} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add Forum" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Forum" });
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Name" }), "Central Administrative Tribunal, Guwahati Bench");
    await userEvent.selectOptions(within(dialog).getByRole("combobox", { name: "Level" }), "tribunal");
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Case Number Code" }), "1cat");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(within(dialog).getByText(/^The code is 2 to 10 capitals/)).toBeInTheDocument();
    await userEvent.clear(within(dialog).getByRole("textbox", { name: "Case Number Code" }));
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Case Number Code" }), "catgh");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("is added."));
    expect(api.calls.find((c) => c.method === "POST")!.body).toEqual({
      name: "Central Administrative Tribunal, Guwahati Bench",
      level: "tribunal",
      ref_code: "CATGH",
    });
  });

  it("Edit sends only what changed; the code is locked once a case uses it", () => {
    const sci = courtAdmin(SCI, { cases: 3 });
    expect(forumBody(sci, { name: SCI.name, level: "", code: "SCI", shortName: "SCI", place: "New Delhi" })).toEqual({});
    expect(forumBody(sci, { name: SCI.name, level: "", code: "SCI", shortName: "", place: "Delhi" })).toEqual({ short_name: null, place: "Delhi" });
  });
});

describe("a court's case types", () => {
  it("a forum's list: Add Case Type is the primary, each type Edit and Deactivate", async () => {
    const api = browserApi({
      "GET /me": makeMe(["admin.courts"], "super_admin"),
      "GET /reference/courts": { items: COURTS },
      [`GET /admin/courts/${SCI.id}/case-types`]: SCI_TYPES,
      [`POST /admin/courts/${SCI.id}/case-types`]: { ...SCI_TYPES.items[0]!, id: "ct-new", short_name: "CA", type_name: "CA", full_name: null },
    });
    renderWithClient(<CourtCaseTypes courtId={SCI.id} />);
    expect(await screen.findByRole("heading", { name: "Case Types of Supreme Court of India" })).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Case Types of Supreme Court of India" });
    expect(within(table).getByRole("button", { name: "Deactivate" })).toBeInTheDocument();
    expect(primaryActions(document.body)).toEqual(["Add Case Type"]);
    await userEvent.click(screen.getByRole("button", { name: "Add Case Type" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Case Type" });
    await userEvent.type(within(dialog).getByRole("textbox", { name: "Short Name" }), "CA");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(toastStatus()).toHaveTextContent("CA is added."));
    expect(api.calls.find((c) => c.method === "POST")!.body).toEqual({ short_name: "CA" });
  });

  it("a NAPIX court's list is read-only, with Load Case Types and the not-loaded notice", async () => {
    browserApi({
      "GET /me": makeMe(["admin.courts"], "super_admin"),
      "GET /reference/courts": { items: COURTS },
      [`GET /admin/courts/${HC.id}/case-types`]: { ...HC_TYPES, loaded: false },
    });
    renderWithClient(<CourtCaseTypes courtId={HC.id} />);
    expect(await screen.findByText("The case types of this court have not been read from NAPIX yet.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Load Case Types" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add Case Type" })).toBeNull();
  });

  it("an unknown court says so", async () => {
    browserApi({ "GET /me": makeMe(["admin.courts"], "super_admin"), "GET /reference/courts": { items: COURTS } });
    renderWithClient(<CourtCaseTypes courtId="nope" />);
    expect(await screen.findByText("No such court or forum.")).toBeInTheDocument();
  });
});
