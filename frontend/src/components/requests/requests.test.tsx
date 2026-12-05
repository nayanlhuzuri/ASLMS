/**
 * General requests in the portal (design general-requests, decisions 14 to 17, 25 and 27; round 2, row 288): My
 * Requests with Raise a Request, the request page with its track and the actions the server allows, the Head of
 * Department's read-only view, Administration's General Requests queue, the alert link and the dashboard line.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { AlertSubject } from "@/components/alerts/AlertList";
import { Dashboard } from "@/components/dashboard/Dashboard";
import type {
  AlertItem,
  GeneralRequestCounts,
  GeneralRequestDetail,
  GeneralRequestItem,
  GeneralRequestKinds,
  MembershipOut,
  Permission,
} from "@/lib/api/types";
import { nav, resetNav } from "@/test/nav";
import { browserApi, expectDataTable, json, labels, makeMe, primaryActions, renderWithClient, toastStatus } from "@/test/render";

import { MyRequests } from "./MyRequests";
import { NewUserFromRequest } from "./NewUserFromRequest";
import { RaiseDialog } from "./RaiseDialog";
import { RequestPage } from "./RequestPage";
import { RequestQueue } from "./RequestQueue";

const REF = "ASLMS/HOME/GRQ/2026/000012";
const PATH = "ASLMS-HOME-GRQ-2026-000012";

const KINDS: GeneralRequestKinds = {
  items: [
    { code: "new_user", label: "New User", description: "Ask for a sign-in for a person who should use ASLMS.", fields: {}, links_case: false },
    { code: "case_data", label: "Correct Case Data", description: null, fields: null, links_case: true },
    { code: "other", label: "Other", description: null, fields: null, links_case: false },
  ],
};

function item(over: Partial<GeneralRequestItem> = {}): GeneralRequestItem {
  return {
    ref_no: REF,
    kind: "new_user",
    kind_label: "New User",
    subject: "Login for the new Section Officer",
    status: "open",
    level: "department",
    status_label: "With Department Administrator",
    department: { code: "HOME", name: "Home and Political Department" },
    requester: { name: "Anita Sharma", designation: "Under Secretary", office_code: "HOME" },
    created_at: "2026-11-20T05:00:00Z",
    waiting_since: "2026-11-24T05:00:00Z",
    waiting_days: 4,
    last_step: { kind: "forwarded", kind_label: "Forwarded to the Super Administrator", at: "2026-11-24T05:00:00Z", actor_name: "Ravi Das" },
    send_back_count: 0,
    outcome: null,
    attachments: 0,
    ...over,
  };
}

function detail(over: Partial<GeneralRequestDetail> = {}): GeneralRequestDetail {
  return {
    ...item(),
    description: "Please create a login for Sri Ravi Das, Section Officer.",
    details: { full_name: "Ravi Das", email: "ravi@example.org", office: "HOME" },
    case: null,
    steps: [
      {
        seq: 1,
        kind: "raised",
        kind_label: "Raised",
        from_level: null,
        to_level: "department",
        status_after: "open",
        outcome: null,
        remark: null,
        note: null,
        actor: { system: false, name: "Anita Sharma", designation: "Under Secretary", office_code: "HOME" },
        at: "2026-11-20T05:00:00Z",
        attachments: [],
      },
      {
        seq: 2,
        kind: "forwarded",
        kind_label: "Forwarded to the Super Administrator",
        from_level: "department",
        to_level: "state",
        status_after: "open",
        outcome: null,
        remark: "Please create this user",
        note: null,
        actor: { system: false, name: "Ravi Das", designation: "Joint Secretary", office_code: "HOME" },
        at: "2026-11-21T05:00:00Z",
        attachments: [
          { ref_no: "ASLMS/HOME/DOC/2026/000044", filename: "order.pdf", mime: "application/pdf", size_bytes: 2048, step_seq: 2, uploaded_by: "Ravi Das", at: "2026-11-21T05:00:00Z" },
        ],
      },
      {
        seq: 3,
        kind: "sent_back",
        kind_label: "Sent Back to the Department Administrator",
        from_level: "state",
        to_level: "department",
        status_after: "open",
        outcome: null,
        remark: "You can create users of your department yourself",
        note: null,
        actor: { system: false, name: "Super Administrator", designation: null, office_code: "GOA" },
        at: "2026-11-22T05:00:00Z",
        attachments: [],
      },
      {
        seq: 4,
        kind: "head_alerted",
        kind_label: "Head of Department Alerted",
        from_level: null,
        to_level: null,
        status_after: "open",
        outcome: null,
        remark: "Open for 30 days: the Head of Department has been alerted.",
        note: null,
        actor: { system: true, name: null, designation: null, office_code: null },
        at: "2026-12-20T00:00:00Z",
        attachments: [],
      },
    ],
    attachments: [
      { ref_no: "ASLMS/HOME/DOC/2026/000044", filename: "order.pdf", mime: "application/pdf", size_bytes: 2048, step_seq: 2, uploaded_by: "Ravi Das", at: "2026-11-21T05:00:00Z" },
    ],
    reopen_until: null,
    expected_seq: 3,
    actions: ["remark", "forward", "resolve"],
    head_view: false,
    reopen_count: 0,
    ...over,
  } as GeneralRequestDetail;
}

function membership(over: Partial<MembershipOut>): MembershipOut {
  return {
    id: "m-1",
    office: { code: "HOME", name: "Home and Political Department", kind: "department" },
    department_code: "HOME",
    designation: "Under Secretary",
    role: "dept_officer",
    is_primary: true,
    is_active: true,
    functions: [],
    ...over,
  };
}

const COUNTS: GeneralRequestCounts = {
  waiting: 3,
  waiting_over_3_days: 2,
  waiting_over_7_days: 1,
  by_kind: [{ code: "new_user", label: "New User", count: 3 }],
  by_department: [],
  departments_without_handler: [],
};

beforeEach(() => resetNav("/requests"));

describe("My Requests (decision 25)", () => {
  it("lists the requester's requests with status, waiting time and last step; Raise a Request is the one primary", async () => {
    const { calls } = browserApi({
      "GET /me": makeMe(["cases.view_scope"]),
      "GET /requests/mine/counts": { open: 1, resolved_waiting: 2 },
      "GET /requests/mine": { items: [item()], total: 1, page: 1 },
    });
    const { container } = renderWithClient(<MyRequests tab="open" />);
    const table = await screen.findByRole("table", { name: "Requests" });
    expectDataTable(table);
    expect(within(table).getByRole("link", { name: "Login for the new Section Officer" })).toHaveAttribute("href", `/requests/${PATH}`);
    expect(within(table).getByText("With Department Administrator")).toBeInTheDocument();
    expect(within(table).getByText("Waiting 4 Days")).toBeInTheDocument();
    expect(within(table).getByText(/Forwarded to the Super Administrator · .* · Ravi Das/)).toBeInTheDocument();
    expect(primaryActions(container)).toEqual(["Raise a Request"]);
    // the resolved ones waiting for Close or Reopen are named and counted on their tab
    expect(screen.getByText(/2 resolved requests wait for you to close or reopen/)).toBeInTheDocument();
    const tabs = screen.getByRole("navigation", { name: "Request Sections" });
    expect(within(tabs).getByRole("link", { name: /^Resolved/ })).toHaveTextContent("2");
    expect(calls.find((c) => c.path.startsWith("/requests/mine?"))?.path).toContain("status=open");
  });

  it("each tab sends its status and has its own empty state", async () => {
    const { calls } = browserApi({
      "GET /me": makeMe(["cases.view_scope"]),
      "GET /requests/mine/counts": { open: 0, resolved_waiting: 0 },
      "GET /requests/mine": { items: [], total: 0, page: 1 },
    });
    renderWithClient(<MyRequests tab="resolved" />);
    expect(await screen.findByText("No Resolved Requests")).toBeInTheDocument();
    expect(calls.find((c) => c.path.startsWith("/requests/mine?"))?.path).toContain("status=resolved");
  });

  it("the Super Administrator has no higher level: a notice and the way to the queue, no Raise a Request", async () => {
    const { calls } = browserApi({ "GET /me": makeMe(["admin.requests"], "super_admin") });
    const { container } = renderWithClient(<MyRequests tab="open" />);
    expect(await screen.findByText(/has no higher level to raise a request to/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open General Requests" })).toHaveAttribute("href", "/admin/requests");
    expect(primaryActions(container)).toEqual([]);
    expect(calls.some((c) => c.path.startsWith("/requests/mine"))).toBe(false);
  });
});

describe("Raise a Request (decisions 3, 4, 5, 13 to 16)", () => {
  it("says where the request will go, then sends the request JSON and documents and opens the new request", async () => {
    const { calls } = browserApi({
      "GET /me": makeMe(["cases.view_scope"], "dept_officer", { memberships: [membership({})] }),
      "GET /requests/kinds": KINDS,
      "GET /requests/routing": { level: "department", department: { code: "HOME", name: "Home and Political Department" }, reason: null },
      "GET /admin/designations": [{ id: "d-1", name: "Section Officer", is_active: true }],
      "POST /requests": () => json(201, detail()),
    });
    renderWithClient(<RaiseDialog open onClose={() => undefined} />);
    const dialog = await screen.findByRole("dialog", { name: "Raise a Request" });
    expect(await within(dialog).findByText("It will go to the Department Administrator of Home and Political Department.")).toBeInTheDocument();
    await within(dialog).findByRole("option", { name: "Other" });
    await userEvent.selectOptions(within(dialog).getByLabelText(/Kind of Request/), "other");
    await userEvent.type(within(dialog).getByLabelText(/^Subject/), "Printer in Court Room 3");
    await userEvent.type(within(dialog).getByLabelText(/^Description/), "The cause list printer does not work.");
    const pdf = new File(["%PDF-1.4"], "photo.pdf", { type: "application/pdf" });
    await userEvent.upload(within(dialog).getByLabelText(/Supporting Documents/), pdf);
    expect(within(dialog).getByText("photo.pdf")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Send Request" }));
    await waitFor(() => expect(nav.push).toHaveBeenCalledWith(`/requests/${PATH}`));
    const post = calls.find((c) => c.method === "POST" && c.path === "/requests")!;
    const form = post.body as FormData;
    expect(JSON.parse(String(form.get("request")))).toEqual({
      kind: "other",
      subject: "Printer in Court Room 3",
      description: "The cause list printer does not work.",
    });
    expect((form.getAll("files")[0] as File).name).toBe("photo.pdf");
  });

  it("several offices: the office is chosen first, and the route is read for it", async () => {
    const { calls } = browserApi({
      "GET /me": makeMe(["cases.view_scope"], "dept_officer", {
        memberships: [membership({ id: "m-1" }), membership({ id: "m-2", office: { code: "EDU", name: "Education", kind: "department" }, department_code: "EDU", is_primary: false })],
      }),
      "GET /requests/kinds": KINDS,
      "GET /requests/routing": { level: "state", department: { code: "EDU", name: "Education" }, reason: "no_handler" },
      "GET /admin/designations": [],
    });
    renderWithClient(<RaiseDialog open onClose={() => undefined} />);
    const dialog = await screen.findByRole("dialog", { name: "Raise a Request" });
    expect(await within(dialog).findByText("Choose the office first to see where it will go.")).toBeInTheDocument();
    expect(calls.some((c) => c.path.startsWith("/requests/routing"))).toBe(false);
    await userEvent.selectOptions(within(dialog).getByLabelText(/Raised From/), "m-2");
    expect(await within(dialog).findByText(/^Education has no Department Administrator just now/)).toBeInTheDocument();
    expect(calls.find((c) => c.path.startsWith("/requests/routing"))?.path).toContain("membership_id=m-2");
  });

  it("New User: the person's fields, sent without the empty ones; a bad e-mail and a short subject are named", async () => {
    const { calls } = browserApi({
      "GET /me": makeMe(["cases.view_scope"], "dept_officer", { memberships: [membership({})] }),
      "GET /requests/kinds": KINDS,
      "GET /requests/routing": { level: "department", department: { code: "HOME", name: "Home" }, reason: null },
      "GET /admin/designations": [{ id: "d-1", name: "Section Officer", is_active: true }],
      "POST /requests": () => json(201, detail()),
    });
    renderWithClient(<RaiseDialog open onClose={() => undefined} />);
    const dialog = await screen.findByRole("dialog", { name: "Raise a Request" });
    await within(dialog).findByRole("option", { name: "New User" });
    await userEvent.selectOptions(within(dialog).getByLabelText(/Kind of Request/), "new_user");
    await userEvent.type(within(dialog).getByLabelText(/^Subject/), "New");
    await userEvent.type(within(dialog).getByLabelText(/^Description/), "Please add the new Section Officer.");
    await userEvent.type(within(dialog).getByLabelText("Full Name"), "Ravi Das");
    // the e-mail's form is checked as it is typed; nothing is sent while it is wrong
    await userEvent.type(within(dialog).getByLabelText("E-mail"), "ravi@");
    expect(within(dialog).getByText("This e-mail address does not look right.")).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("E-mail"), "example.org");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send Request" }));
    expect(await within(dialog).findByText("Write a subject of 5 to 150 characters.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.type(within(dialog).getByLabelText(/^Subject/), " login");
    await userEvent.selectOptions(within(dialog).getByLabelText("Designation"), "d-1");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send Request" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const form = calls.find((c) => c.method === "POST")!.body as FormData;
    expect(JSON.parse(String(form.get("request"))).details).toEqual({ full_name: "Ravi Das", email: "ravi@example.org", designation_id: "d-1" });
  });

  it("a refused raise shows the server's reason in words", async () => {
    browserApi({
      "GET /me": makeMe(["cases.view_scope"], "dept_officer", { memberships: [membership({})] }),
      "GET /requests/kinds": KINDS,
      "GET /requests/routing": { level: "department", department: { code: "HOME", name: "Home" }, reason: null },
      "GET /admin/designations": [],
      "POST /requests": () => json(409, { detail: { code: "too_many_open", message: "too many" } }),
    });
    renderWithClient(<RaiseDialog open onClose={() => undefined} />);
    const dialog = await screen.findByRole("dialog", { name: "Raise a Request" });
    await within(dialog).findByRole("option", { name: "Other" });
    await userEvent.selectOptions(within(dialog).getByLabelText(/Kind of Request/), "other");
    await userEvent.type(within(dialog).getByLabelText(/^Subject/), "Printer broken");
    await userEvent.type(within(dialog).getByLabelText(/^Description/), "The printer does not work at all.");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send Request" }));
    expect(await within(dialog).findByText(/You already have 20 open requests/)).toBeInTheDocument();
    expect(nav.push).not.toHaveBeenCalled();
  });
});

describe("the request page (decisions 8, 17, 25 and 27)", () => {
  it("shows the summary, what was asked, the whole track and the documents; one primary from the server's actions", async () => {
    browserApi({
      "GET /me": makeMe(["requests.handle"], "dept_admin"),
      [`GET /requests/${PATH}`]: detail(),
      "GET /admin/designations": [],
    });
    const { container } = renderWithClient(<RequestPage requestRef={PATH} />);
    expect(await screen.findByRole("heading", { level: 1, name: "Login for the new Section Officer" })).toBeInTheDocument();
    expect(screen.getByText(REF)).toBeInTheDocument();
    const track = screen.getByRole("list", { name: "Track" });
    const steps = within(track).getAllByRole("listitem").filter((li) => li.hasAttribute("data-step"));
    expect(steps.map((li) => li.getAttribute("data-step"))).toEqual(["raised", "forwarded", "sent_back", "head_alerted"]);
    expect(within(track).getByText("Please create this user")).toBeInTheDocument();
    expect(within(track).getByText("You can create users of your department yourself")).toBeInTheDocument();
    // a system step is signed by ASLMS
    expect(within(steps[3]!).getByText("ASLMS")).toBeInTheDocument();
    // the step's document goes through the request, audited
    expect(within(steps[1]!).getByRole("link", { name: "Download" })).toHaveAttribute(
      "href",
      `/api/backend/requests/${PATH}/attachments/ASLMS-HOME-DOC-2026-000044/file?disposition=attachment`,
    );
    expectDataTable(screen.getByRole("table", { name: "Documents" }));
    // the New User fields
    expect(screen.getByText("ravi@example.org")).toBeInTheDocument();
    expect(primaryActions(container)).toEqual(["Mark Resolved"]);
    expect(screen.getByRole("button", { name: "Add Remark" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Forward to Super Administrator" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send Back to Department Administrator" })).toBeNull();
    // no users.create: no Open New User Form
    expect(screen.queryByRole("link", { name: "Open New User Form" })).toBeNull();
  });

  it("Forward needs a remark, says the requester sees it, and sends the step with expected_seq and documents", async () => {
    const forwarded = detail({ status_label: "With Super Administrator", level: "state", actions: ["remark"], expected_seq: 4 });
    let current = detail();
    const { calls } = browserApi({
      "GET /me": makeMe(["requests.handle"], "dept_admin"),
      [`GET /requests/${PATH}`]: () => current,
      "GET /admin/designations": [],
      [`POST /requests/${PATH}/forward`]: () => {
        current = forwarded;
        return forwarded;
      },
    });
    renderWithClient(<RequestPage requestRef={PATH} />);
    await userEvent.click(await screen.findByRole("button", { name: "Forward to Super Administrator" }));
    const dialog = await screen.findByRole("dialog", { name: "Forward to Super Administrator" });
    expect(within(dialog).getByText("The person who raised this request will see this remark.")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Forward to Super Administrator" }));
    expect(await within(dialog).findByText("Write a remark of 3 to 2,000 characters.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.type(within(dialog).getByLabelText(/^Remark/), "Please create this user");
    await userEvent.click(within(dialog).getByRole("button", { name: "Forward to Super Administrator" }));
    expect(await within(toastStatus()).findByText("Forwarded to the Super Administrator.")).toBeInTheDocument();
    const form = calls.find((c) => c.method === "POST")!.body as FormData;
    expect(form.get("expected_seq")).toBe("3");
    expect(form.get("remark")).toBe("Please create this user");
    // the page shows where the request is now; the forward is no longer offered
    expect(await screen.findByText("With Super Administrator")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByRole("button", { name: "Forward to Super Administrator" })).toBeNull();
  });

  it("Mark Resolved asks for the outcome; Close sends JSON with an optional remark", async () => {
    const { calls } = browserApi({
      "GET /me": makeMe(["requests.handle"], "dept_admin"),
      [`GET /requests/${PATH}`]: detail(),
      "GET /admin/designations": [],
      [`POST /requests/${PATH}/resolve`]: detail({ status: "resolved", outcome: "done", status_label: "Resolved: Done", actions: [] }),
    });
    renderWithClient(<RequestPage requestRef={PATH} />);
    await userEvent.click(await screen.findByRole("button", { name: "Mark Resolved" }));
    const dialog = await screen.findByRole("dialog", { name: "Mark Resolved" });
    await userEvent.type(within(dialog).getByLabelText(/^Remark/), "Login created");
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark Resolved" }));
    expect(await within(dialog).findByText("Choose Done or Not Possible.")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByLabelText("Done"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark Resolved" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const form = calls.find((c) => c.method === "POST")!.body as FormData;
    expect(form.get("outcome")).toBe("done");

    resetNav();
    const closing = browserApi({
      "GET /me": makeMe([], "dept_officer"),
      [`GET /requests/${PATH}`]: detail({ status: "resolved", outcome: "done", status_label: "Resolved: Done", actions: ["close", "reopen"], reopen_until: "2026-12-10T05:00:00Z" }),
      "GET /admin/designations": [],
      [`POST /requests/${PATH}/close`]: detail({ status: "closed", status_label: "Closed", actions: [] }),
    });
    const second = renderWithClient(<RequestPage requestRef={PATH} />);
    expect(await second.findByText(/reopen it with a remark until 10 Dec 2026/)).toBeInTheDocument();
    expect(primaryActions(second.container)).toEqual(["Close Request"]);
    await userEvent.click(second.getByRole("button", { name: "Close Request" }));
    const close = await second.findByRole("dialog", { name: "Close Request" });
    expect(within(close).queryByLabelText(/Supporting Documents/)).toBeNull();
    await userEvent.click(within(close).getByRole("button", { name: "Close Request" }));
    await waitFor(() => expect(closing.calls.some((c) => c.method === "POST")).toBe(true));
    expect(closing.calls.find((c) => c.method === "POST")!.body).toEqual({ expected_seq: 3, remark: null });
  });

  it.each([
    ["send_back", "Send Back to Department Administrator", "send-back", true, true],
    ["take", "Take to State Level", "take", true, false],
    ["reopen", "Reopen", "reopen", true, true],
    ["withdraw", "Withdraw", "withdraw", false, false],
  ] as const)("%s: the dialog posts to its own path, with the remark rule and the body kind of the design", async (action, name, path, remarkRequired, multipart) => {
    const { calls } = browserApi({
      "GET /me": makeMe(["requests.handle"], "dept_admin"),
      [`GET /requests/${PATH}`]: detail({ actions: [action] }),
      "GET /admin/designations": [],
      [`POST /requests/${PATH}/${path}`]: detail({ actions: [] }),
    });
    renderWithClient(<RequestPage requestRef={PATH} />);
    await userEvent.click(await screen.findByRole("button", { name }));
    const dialog = await screen.findByRole("dialog", { name });
    if (remarkRequired) {
      await userEvent.click(within(dialog).getByRole("button", { name }));
      expect(await within(dialog).findByText("Write a remark of 3 to 2,000 characters.")).toBeInTheDocument();
      expect(calls.some((c) => c.method === "POST")).toBe(false);
      await userEvent.type(within(dialog).getByLabelText(/^Remark/), "Because of this");
    }
    await userEvent.click(within(dialog).getByRole("button", { name }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.path).toContain(`/${path}`);
    if (multipart) {
      expect((post.body as FormData).get("expected_seq")).toBe("3");
    } else {
      expect(post.body).toEqual({ expected_seq: 3, remark: remarkRequired ? "Because of this" : null });
    }
  });

  it("a request that moved on is read again and the reason shown", async () => {
    let reads = 0;
    browserApi({
      "GET /me": makeMe(["requests.handle"], "dept_admin"),
      [`GET /requests/${PATH}`]: () => {
        reads += 1;
        return detail();
      },
      "GET /admin/designations": [],
      [`POST /requests/${PATH}/remarks`]: () => json(409, { detail: { code: "request_changed", message: "moved" } }),
    });
    renderWithClient(<RequestPage requestRef={PATH} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add Remark" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Remark" });
    await userEvent.type(within(dialog).getByLabelText(/^Remark/), "Any news?");
    await userEvent.click(within(dialog).getByRole("button", { name: "Add Remark" }));
    expect(await within(dialog).findByText(/has moved on since you opened it/)).toBeInTheDocument();
    await waitFor(() => expect(reads).toBe(2));
  });

  it("the Head of Department's view (decision 27): the line saying why, the track and documents, no action", async () => {
    browserApi({
      "GET /me": makeMe(["cases.view_scope"], "dept_head"),
      [`GET /requests/${PATH}`]: detail({ head_view: true, actions: [] }),
      "GET /admin/designations": [],
    });
    const { container } = renderWithClient(<RequestPage requestRef={PATH} />);
    expect(await screen.findByText("You Were Alerted Because This Request Has Been Open For 30 Days.")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Track" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Documents" })).toBeInTheDocument();
    expect(primaryActions(container)).toEqual([]);
    expect(screen.queryByRole("region", { name: "Actions" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Remark|Forward|Resolved|Withdraw/ })).toBeNull();
  });

  it("a handler with users.create gets Open New User Form, whose address carries only the reference (decision 14, row 292)", async () => {
    browserApi({
      "GET /me": makeMe(["requests.handle", "users.create"], "dept_admin"),
      [`GET /requests/${PATH}`]: detail({ details: { full_name: "Ravi Das", email: "ravi@example.org", mobile: "9876543210", office: "HOME" } }),
      "GET /admin/designations": [],
    });
    renderWithClient(<RequestPage requestRef={PATH} />);
    const link = await screen.findByRole("link", { name: "Open New User Form" });
    const href = link.getAttribute("href")!;
    const url = new URL(href, "http://localhost");
    expect(url.pathname).toBe("/admin/users/new");
    expect([...url.searchParams.keys()]).toEqual(["from_request"]);
    expect(url.searchParams.get("from_request")).toBe(REF);
    expect(href).not.toMatch(/ravi|9876543210|Ravi/i);
  });

  it("the New User form opened from a request reads the request and starts filled with what it holds (decision 14, row 292)", async () => {
    const { calls } = browserApi({
      "GET /me": makeMe(["requests.handle", "users.create"], "dept_admin"),
      [`GET /requests/${PATH}`]: detail({
        details: { full_name: "Ravi Das", email: "ravi@example.org", mobile: "9876543210", office: "HOME", designation_id: "d-1" },
      }),
      "GET /admin/designations": [{ id: "d-1", name: "Section Officer", is_active: true }],
      "GET /admin/users/lookup": () => json(404, { detail: { code: "not_found", message: "no such login" } }),
    });
    renderWithClient(<NewUserFromRequest requestRef={REF} />);
    expect(await screen.findByDisplayValue("ravi@example.org")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Check E-mail" }));
    expect(await screen.findByDisplayValue("Ravi Das")).toBeInTheDocument();
    expect(screen.getByDisplayValue("9876543210")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "GET" && c.path === `/requests/${PATH}`)).toBe(true);
  });

  it("the New User form opened from a request the reader may not see shows the error, not an empty form", async () => {
    browserApi({
      "GET /me": makeMe(["users.create"], "dept_admin"),
      [`GET /requests/${PATH}`]: () => json(404, { detail: { code: "not_found", message: "no such request" } }),
      "GET /admin/designations": [],
    });
    renderWithClient(<NewUserFromRequest requestRef={REF} />);
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("ravi@example.org")).toBeNull();
  });

  it("a linked case the reader cannot open shows no number (decision 15)", async () => {
    browserApi({
      "GET /me": makeMe([], "dept_officer"),
      [`GET /requests/${PATH}`]: detail({ kind: "case_data", details: null, case: { hidden: true, ref_no: null, case_no_text: null, title: null }, actions: [] }),
      "GET /admin/designations": [],
    });
    renderWithClient(<RequestPage requestRef={PATH} />);
    expect(await screen.findByText("A Linked Case You Cannot Open")).toBeInTheDocument();
  });

  it("a request the reader may not see says so", async () => {
    browserApi({
      "GET /me": makeMe([], "dept_officer"),
      [`GET /requests/${PATH}`]: () => json(404, { detail: { code: "not_found", message: "no such request" } }),
    });
    renderWithClient(<RequestPage requestRef={PATH} />);
    expect(await screen.findByText("No such request, or it is not open to you.")).toBeInTheDocument();
  });
});

describe("Administration, General Requests (decisions 20, 22 and 25)", () => {
  const ADMIN_ME = makeMe(["requests.handle", "users.view"] as Permission[], "dept_admin", {
    memberships: [membership({ role: "dept_admin", functions: ["requests.handle", "users.view"] })],
  });

  it("the department's queue: its tabs, the figures, the rows oldest first, and the filters in the address", async () => {
    resetNav("/admin/requests");
    const { calls } = browserApi({
      "GET /me": ADMIN_ME,
      "GET /admin/requests/counts": COUNTS,
      "GET /requests/kinds": KINDS,
      "GET /admin/requests": { items: [item({ send_back_count: 2 })], total: 1, page: 1 },
    });
    renderWithClient(<RequestQueue params={{}} />);
    const tabs = await screen.findByRole("navigation", { name: "Queue Sections" });
    expect(within(tabs).getAllByRole("link").map((a) => a.textContent?.replace(/\d+/g, "").trim())).toEqual([
      "Waiting with Me",
      "Forwarded by Us",
      "Resolved and Closed",
    ]);
    expect(await screen.findByRole("link", { name: "More Than 7 Days: 1" })).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Waiting with Me" });
    expectDataTable(table);
    expect(within(table).getByText("Anita Sharma")).toBeInTheDocument();
    expect(within(table).getByText("2")).toBeInTheDocument();
    expect(within(table).queryByText("Home and Political Department")).toBeNull();
    expect(calls.find((c) => c.path.startsWith("/admin/requests?"))?.path).toContain("tab=waiting");
    await userEvent.selectOptions(await screen.findByLabelText("Kind"), "new_user");
    await userEvent.selectOptions(screen.getByLabelText("Waiting Time"), "7");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(nav.replace).toHaveBeenCalledWith("/admin/requests?kind=new_user&waiting=7");
  });

  it("the filters of the address go to the API, shown as chips", async () => {
    resetNav("/admin/requests");
    const { calls } = browserApi({
      "GET /me": ADMIN_ME,
      "GET /admin/requests/counts": COUNTS,
      "GET /requests/kinds": KINDS,
      "GET /admin/requests": { items: [], total: 0, page: 1 },
    });
    renderWithClient(<RequestQueue params={{ tab: "done", status: "closed", kind: "new_user" }} />);
    expect(await screen.findByText("No request matches these filters.")).toBeInTheDocument();
    const path = calls.find((c) => c.path.startsWith("/admin/requests?"))!.path;
    expect(path).toContain("tab=done");
    expect(path).toContain("status=closed");
    expect(path).toContain("kind=new_user");
    expect(screen.getByRole("button", { name: "Remove filter Status: Closed" })).toBeInTheDocument();
  });

  it("the State level: With Departments, the department column and the departments without an administrator", async () => {
    resetNav("/admin/requests");
    browserApi({
      "GET /me": makeMe(["admin.requests"], "super_admin"),
      "GET /admin/requests/counts": {
        ...COUNTS,
        by_department: [{ code: "HOME", name: "Home and Political Department", count: 2 }],
        departments_without_handler: [{ code: "PWD", name: "Public Works Roads Department", count: 1 }],
      },
      "GET /requests/kinds": KINDS,
      "GET /admin/requests": { items: [item({ level: "state", status_label: "With Super Administrator" })], total: 1, page: 1 },
      "GET /reference/offices": { items: [] },
    });
    renderWithClient(<RequestQueue params={{}} />);
    const tabs = await screen.findByRole("navigation", { name: "Queue Sections" });
    expect(within(tabs).getByRole("link", { name: "With Departments" })).toHaveAttribute("href", "/admin/requests?tab=departments");
    expect(await screen.findByRole("table", { name: "Waiting by Department" })).toBeInTheDocument();
    expect(screen.getByText(/Departments Without an Administrator/)).toBeInTheDocument();
    expect(screen.getByText("Public Works Roads Department")).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Waiting with Me" });
    expect(within(table).getByText("Home and Political Department")).toBeInTheDocument();
  });

  it("a login without a queue sees nothing and asks nothing", async () => {
    const { calls } = browserApi({ "GET /me": makeMe(["users.view"], "dept_officer") });
    renderWithClient(<RequestQueue params={{}} />);
    await waitFor(() => expect(calls.some((c) => c.path === "/me")).toBe(true));
    expect(calls.some((c) => c.path.startsWith("/admin/requests"))).toBe(false);
  });
});

describe("the alert link and the dashboard line (decisions 18 and 25)", () => {
  it("a general-request alert links to its request", () => {
    browserApi({});
    const alert = { id: "a-1", case: null, case_visible: false, ticket_ref: null, request_ref: REF, read_at: "2026-11-21T00:00:00Z" } as unknown as AlertItem;
    renderWithClient(<AlertSubject alert={alert} />);
    expect(screen.getByRole("link", { name: `Request ${REF}` })).toHaveAttribute("href", `/requests/${PATH}`);
  });

  it("a handler's dashboard has the General Requests line with the link to the queue", async () => {
    resetNav("/");
    browserApi({
      "GET /me": makeMe(["requests.handle"], "dept_admin", { memberships: [membership({ role: "dept_admin", functions: ["requests.handle"] })] }),
      "GET /reference/labels": labels(),
      "GET /admin/requests/counts": COUNTS,
    });
    renderWithClient(<Dashboard />);
    const block = await screen.findByRole("region", { name: "General Requests" });
    expect(await within(block).findByText("3 requests wait for you; 1 has waited more than 7 days.")).toBeInTheDocument();
    expect(within(block).getByRole("link", { name: /Open General Requests/ })).toHaveAttribute("href", "/admin/requests");
  });
});
