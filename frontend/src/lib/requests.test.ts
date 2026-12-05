/**
 * The general requests' portal rules (design general-requests, decisions 3, 5, 14, 21, 22 and 25; round 2): who sees
 * My Requests and the queue, the tabs, the route line, the one primary action and the New User form's address.
 */
import { describe, expect, it } from "vitest";

import type { MembershipOut, Permission } from "./api/types";
import {
  ACTION_RULES,
  ACTIONS,
  apiRequestPath,
  cleanDetails,
  handlesRequests,
  newUserFormHref,
  newUserPrefill,
  parseMineTab,
  parseQueueTab,
  primaryAction,
  queueTabs,
  requestPath,
  routingLine,
  showsMyRequests,
  stateQueue,
  statusTone,
  waitingWords,
} from "./requests";
import { adminTabsFor, crumbLabel, navFor } from "./routes";

function membership(over: Partial<MembershipOut>): MembershipOut {
  return {
    id: "m-1",
    office: { code: "EDU", name: "Education", kind: "department" },
    department_code: "EDU",
    designation: "Under Secretary",
    role: "dept_officer",
    is_primary: true,
    is_active: true,
    functions: [],
    ...over,
  };
}

const SUPER = { functions: ["admin.requests", "admin.tickets"] as Permission[], memberships: [membership({ role: "super_admin", department_code: null, office: { code: "GOA", name: "Government of Assam", kind: "state" } })] };
const OFFICER = { functions: ["cases.view_scope"] as Permission[], memberships: [membership({})] };
const DEPT_ADMIN = {
  functions: ["requests.handle", "users.view"] as Permission[],
  memberships: [membership({ role: "dept_admin", functions: ["requests.handle", "users.view"] })],
};
const STATE_HOLDER = {
  functions: ["requests.handle"] as Permission[],
  memberships: [membership({ role: "state_oversight", department_code: null, office: { code: "GOA", name: "Government of Assam", kind: "state" }, functions: ["requests.handle"] })],
};
const NO_OFFICE = { functions: [] as Permission[], memberships: [] };

describe("who sees what (decisions 3, 21 and 25)", () => {
  it("My Requests is for every signed-in login but the Super Administrator", () => {
    expect(showsMyRequests(OFFICER)).toBe(true);
    expect(showsMyRequests(NO_OFFICE)).toBe(true);
    expect(showsMyRequests(DEPT_ADMIN)).toBe(true);
    expect(showsMyRequests(SUPER)).toBe(false);
    expect(showsMyRequests(null)).toBe(false);
    expect(navFor(OFFICER).map((e) => e.key)).toContain("requests");
    expect(navFor(NO_OFFICE).map((e) => e.key)).toEqual(["dashboard", "requests"]);
    expect(navFor(SUPER).map((e) => e.key)).not.toContain("requests");
  });

  it("the queue is for admin.requests or requests.handle held in a department membership", () => {
    expect(handlesRequests(SUPER)).toBe(true);
    expect(stateQueue(SUPER)).toBe(true);
    expect(handlesRequests(DEPT_ADMIN)).toBe(true);
    expect(stateQueue(DEPT_ADMIN)).toBe(false);
    expect(handlesRequests(OFFICER)).toBe(false);
    // a State-wide membership holding requests.handle has no department queue (the API answers 403)
    expect(handlesRequests(STATE_HOLDER)).toBe(false);
  });

  it("Administration's General Requests tab follows the same rule, beside Tickets", () => {
    expect(adminTabsFor(DEPT_ADMIN).map((t) => t.key)).toContain("requests");
    expect(adminTabsFor(SUPER).map((t) => t.key)).toContain("requests");
    expect(adminTabsFor(STATE_HOLDER).map((t) => t.key)).not.toContain("requests");
    expect(adminTabsFor(OFFICER).map((t) => t.key)).not.toContain("requests");
    const admin = navFor(DEPT_ADMIN).find((e) => e.key === "admin");
    expect(admin?.children?.map((c) => c.key)).toContain("requests");
    expect(navFor(STATE_HOLDER).find((e) => e.key === "admin")).toBeUndefined();
  });
});

describe("addresses and tabs", () => {
  it("a request's page and API path use the dash form of its number", () => {
    expect(requestPath("ASLMS/EDU/GRQ/2026/000012")).toBe("/requests/ASLMS-EDU-GRQ-2026-000012");
    expect(apiRequestPath("ASLMS/EDU/GRQ/2026/000012", "forward")).toBe("/requests/ASLMS-EDU-GRQ-2026-000012/forward");
    expect(crumbLabel("/requests/ASLMS-EDU-GRQ-2026-000012")).toBe("Request");
    expect(crumbLabel("/requests")).toBe("My Requests");
    expect(crumbLabel("/admin/requests")).toBe("General Requests");
  });

  it("My Requests opens on Open, and an unknown tab is Open", () => {
    expect(parseMineTab(undefined)).toBe("open");
    expect(parseMineTab("resolved")).toBe("resolved");
    expect(parseMineTab("all")).toBe("all");
    expect(parseMineTab("nonsense")).toBe("open");
  });

  it("the department and the State level have their own middle tab", () => {
    expect(queueTabs(false)).toEqual(["waiting", "forwarded", "done"]);
    expect(queueTabs(true)).toEqual(["waiting", "departments", "done"]);
    expect(parseQueueTab("departments", false)).toBe("waiting");
    expect(parseQueueTab("forwarded", true)).toBe("waiting");
    expect(parseQueueTab("done", true)).toBe("done");
  });
});

describe("words", () => {
  it("the route line names where the request goes (decision 5)", () => {
    const dept = { code: "HOME", name: "Home and Political Department" };
    expect(routingLine({ level: "department", department: dept, reason: null })).toBe(
      "It will go to the Department Administrator of Home and Political Department.",
    );
    expect(routingLine({ level: "state", department: dept, reason: "raised_by_admin" })).toMatch(/straight to the Super Administrator/);
    expect(routingLine({ level: "state", department: null, reason: "no_department" })).toMatch(/not in a department/);
    expect(routingLine({ level: "state", department: null, reason: "no_office" })).toMatch(/no office yet/);
    expect(routingLine({ level: "state", department: dept, reason: "no_handler" })).toMatch(/^Home and Political Department has no Department Administrator/);
    expect(routingLine(undefined)).toBeNull();
  });

  it("the waiting time in words (decision 22)", () => {
    expect(waitingWords(0)).toBe("Waiting Today");
    expect(waitingWords(1)).toBe("Waiting 1 Day");
    expect(waitingWords(4)).toBe("Waiting 4 Days");
    expect(waitingWords(null)).toBeNull();
  });

  it("the status tone by meaning", () => {
    expect(statusTone("open", null)).toBe("warning");
    expect(statusTone("resolved", "done")).toBe("success");
    expect(statusTone("resolved", "not_possible")).toBe("danger");
    expect(statusTone("closed", "done")).toBeUndefined();
    expect(statusTone("withdrawn", null)).toBeUndefined();
  });
});

describe("actions (decisions 8 and 25)", () => {
  it("every action of the server has its rule; the JSON ones take no documents", () => {
    expect(ACTIONS).toEqual(["remark", "forward", "send_back", "take", "resolve", "reopen", "close", "withdraw"]);
    for (const a of ["take", "close", "withdraw"] as const) expect(ACTION_RULES[a].multipart).toBe(false);
    for (const a of ["remark", "forward", "send_back", "take", "resolve", "reopen"] as const) expect(ACTION_RULES[a].remarkRequired).toBe(true);
    expect(ACTION_RULES.close.remarkRequired).toBe(false);
    expect(ACTION_RULES.withdraw.remarkRequired).toBe(false);
    expect(ACTION_RULES.send_back.path).toBe("send-back");
    expect(ACTION_RULES.remark.path).toBe("remarks");
  });

  it("one primary: resolve for a handler, close for a requester with a resolution, else take or remark", () => {
    expect(primaryAction(["remark", "forward", "resolve"])).toBe("resolve");
    expect(primaryAction(["close", "reopen"])).toBe("close");
    expect(primaryAction(["take"])).toBe("take");
    expect(primaryAction(["remark", "withdraw"])).toBe("remark");
    expect(primaryAction([])).toBeNull();
  });
});

describe("the New User kind (decision 14)", () => {
  it("drops the empty fields and gives null when none is left", () => {
    expect(cleanDetails({ full_name: " Ravi Das ", email: "", mobile: undefined })).toEqual({ full_name: "Ravi Das" });
    expect(cleanDetails({ email: "  " })).toBeNull();
  });

  it("the New User form's address carries only the request's reference, never the person's details (row 292)", () => {
    const href = newUserFormHref("ASLMS/HOME/GRQ/2026/000012");
    const url = new URL(href, "http://localhost");
    expect(url.pathname).toBe("/admin/users/new");
    expect([...url.searchParams.keys()]).toEqual(["from_request"]);
    expect(url.searchParams.get("from_request")).toBe("ASLMS/HOME/GRQ/2026/000012");
  });

  it("the New User form starts with only the fields the request holds", () => {
    expect(newUserPrefill({ full_name: " Ravi Das ", email: "ravi@example.org", office: "HOME", mobile: "" }, "Section Officer")).toEqual({
      email: "ravi@example.org",
      fullName: "Ravi Das",
      mobile: undefined,
      office: "HOME",
      designation: "Section Officer",
    });
    expect(newUserPrefill(null)).toEqual({ email: undefined, fullName: undefined, mobile: undefined, office: undefined, designation: undefined });
  });
});
