/**
 * General requests in the browser check (design general-requests, decisions 25 and 27; round 2, row 288): the lists,
 * the counts, the kinds and the route line, the request page with a full track, and the states' own answers by
 * variant: `requests-officer` (an officer, who has My Requests and raises requests), `requests-dept-admin` (the
 * department's handler with Forward and Open New User Form), `requests-head` (the Head of Department's read-only view
 * from the 30-day alert) and `requests-resolved` (the requester with Close and Reopen). The default login is the Super
 * Administrator, who reads every request and acts at the State level. Every value is made up here.
 */
import type { components } from "@/lib/api/schema";
import type { Me, MembershipOut, Permission } from "@/lib/api/types";

import { SAMPLE, STRESS } from "./synth";

type S = components["schemas"];

export type RequestsVariant = "requests-officer" | "requests-dept-admin" | "requests-head" | "requests-resolved";

const HOME = { code: "HOME", name: "Home and Political Department" };
const PWD = { code: "PWD", name: "Public Works Roads Department" };

const OFFICER_FUNCTIONS: Permission[] = ["cases.view_scope", "notes.add", "documents.view", "documents.download", "alerts.acknowledge"];
const ADMIN_FUNCTIONS: Permission[] = [...OFFICER_FUNCTIONS, "requests.handle", "users.view", "users.create", "users.propose_head"];

function member(role: MembershipOut["role"], functions: Permission[]): MembershipOut {
  return {
    id: "0192a3b4-0000-7000-8000-0000000000r1",
    office: { code: HOME.code, name: HOME.name, kind: "department" },
    department_code: HOME.code,
    designation: STRESS.designation,
    role,
    is_primary: true,
    is_active: true,
    functions,
  };
}

/** The login of a variant: an officer, the department's administrator, or its head. */
function variantMe(base: Me, v: RequestsVariant): Me {
  const m =
    v === "requests-dept-admin"
      ? member("dept_admin", ADMIN_FUNCTIONS)
      : v === "requests-head"
        ? member("dept_head", OFFICER_FUNCTIONS)
        : member("dept_officer", OFFICER_FUNCTIONS);
  return {
    ...base,
    user: { ...base.user, role: m.role, memberships: [m] },
    functions: m.functions ?? [],
    memberships: [m],
  };
}

const ACTOR_OFFICER = { system: false, name: "Anita Sharma Baruah", designation: STRESS.designation, office_code: HOME.code };
const ACTOR_ADMIN = { system: false, name: "Ravi Kumar Das", designation: "Joint Secretary", office_code: HOME.code };
const ACTOR_SUPER = { system: false, name: "Super Administrator", designation: null, office_code: "GOA" };
const SYSTEM = { system: true, name: null, designation: null, office_code: null };

const DOC: S["GeneralRequestAttachmentOut"] = {
  ref_no: "ASLMS/HOME/DOC/2026/000044",
  filename: "Government order on the posting of the Section Officer, Home and Political Department.pdf",
  mime: "application/pdf",
  size_bytes: 248_312,
  step_seq: 2,
  uploaded_by: ACTOR_ADMIN.name,
  at: "2026-11-21T05:10:00Z",
};

function step(
  seq: number,
  kind: string,
  label: string,
  actor: S["GeneralRequestStepOut"]["actor"],
  at: string,
  over: Partial<S["GeneralRequestStepOut"]> = {},
): S["GeneralRequestStepOut"] {
  return { seq, kind, kind_label: label, from_level: null, to_level: null, status_after: "open", outcome: null, remark: null, note: null, actor, at, attachments: [], ...over };
}

function item(n: number, over: Partial<S["GeneralRequestItemOut"]> = {}): S["GeneralRequestItemOut"] {
  return {
    ref_no: `ASLMS/HOME/GRQ/2026/${String(n).padStart(6, "0")}`,
    kind: "new_user",
    kind_label: "New User",
    subject: "Login for the new Section Officer",
    status: "open",
    level: "department",
    status_label: "With Department Administrator",
    department: HOME,
    requester: { name: ACTOR_OFFICER.name, designation: ACTOR_OFFICER.designation, office_code: HOME.code },
    created_at: "2026-11-20T05:00:00Z",
    waiting_since: "2026-11-22T05:00:00Z",
    waiting_days: 11,
    last_step: { kind: "sent_back", kind_label: "Sent Back to the Department Administrator", at: "2026-11-22T05:00:00Z", actor_name: ACTOR_SUPER.name },
    send_back_count: 1,
    outcome: null,
    attachments: 1,
    ...over,
  };
}

/** The stress row first (a subject of 150 characters, the longest kind label), then plain rows. */
function items(): S["GeneralRequestItemOut"][] {
  return [
    item(12, {
      subject:
        "Please correct the respondent department shown for WP(C)/12345/2025 and the next date read from the order of the Division Bench dated 12 October 2026",
      kind: "case_data",
      kind_label: "Correct Case Data",
      waiting_days: 0,
      send_back_count: 3,
    }),
    item(13, { kind: "access_change", kind_label: "Change to My Access", subject: "Recall cases of my unit", status_label: "With Super Administrator", level: "state", waiting_days: 4, send_back_count: 0 }),
    item(14, {
      kind: "portal_problem",
      kind_label: "Problem With the Portal",
      subject: "Cause list will not open",
      status: "resolved",
      status_label: "Resolved: Done",
      outcome: "done",
      waiting_days: null,
      last_step: { kind: "resolved", kind_label: "Resolved", at: "2026-11-28T09:30:00Z", actor_name: ACTOR_ADMIN.name },
      send_back_count: 0,
    }),
  ];
}

function list(url: URL): S["GeneralRequestListOut"] {
  const status = url.searchParams.get("status");
  const tab = url.searchParams.get("tab");
  let rows = items();
  if (status === "open" || tab === "waiting" || tab === "forwarded" || tab === "departments") rows = rows.filter((r) => r.status === "open");
  if (status === "resolved" || tab === "done") rows = rows.filter((r) => r.status !== "open");
  return { items: rows, total: rows.length, page: 1 };
}

const KINDS: S["GeneralRequestKindsOut"] = {
  items: [
    { code: "new_user", label: "New User", description: "Ask for a sign-in for a person who should use ASLMS.", fields: {}, links_case: false },
    { code: "access_change", label: "Change to My Access", description: "Ask for a function to be turned on or off for you.", fields: null, links_case: false },
    { code: "case_data", label: "Correct Case Data", description: "Point out case data that looks wrong.", fields: null, links_case: true },
    { code: "portal_problem", label: "Problem With the Portal", description: "Tell the administrator what does not work.", fields: null, links_case: false },
    { code: "other", label: "Other", description: null, fields: null, links_case: false },
  ],
};

function counts(state: boolean): S["GeneralRequestCountsOut"] {
  return {
    waiting: STRESS.count,
    waiting_over_3_days: 41,
    waiting_over_7_days: 7,
    by_kind: KINDS.items.map((k, i) => ({ code: k.code, label: k.label, count: 12 - i * 2, name: null })),
    by_department: state
      ? [
          { code: HOME.code, name: HOME.name, count: 5, label: null },
          { code: "EDU", name: STRESS.office, count: 2, label: null },
        ]
      : [],
    departments_without_handler: state ? [{ code: PWD.code, name: PWD.name, count: 1, label: null }] : [],
  };
}

/** The request of the page: New User, forwarded with a document, sent back, alerted to the head after 30 days. */
function detail(v: RequestsVariant | undefined): S["GeneralRequestDetailOut"] {
  const head = v === "requests-head";
  const resolved = v === "requests-resolved";
  const base = item(12, { subject: "Login for the new Section Officer of the Political (A) Branch", kind: "new_user", kind_label: "New User" });
  const steps: S["GeneralRequestStepOut"][] = [
    step(1, "raised", "Raised", ACTOR_OFFICER, "2026-10-20T05:00:00Z", { to_level: "department" }),
    step(2, "forwarded", "Forwarded to the Super Administrator", ACTOR_ADMIN, "2026-10-21T05:10:00Z", {
      from_level: "department",
      to_level: "state",
      remark: "Please create this user; the posting order is attached.",
      attachments: [DOC],
    }),
    step(3, "sent_back", "Sent Back to the Department Administrator", ACTOR_SUPER, "2026-10-22T06:00:00Z", {
      from_level: "state",
      to_level: "department",
      remark: `You can create users of your department yourself: Administration, Users, New User. ${STRESS.sentence}`,
    }),
    step(4, "remark", "Remark", ACTOR_OFFICER, "2026-10-25T07:45:00Z", { remark: "The officer joins on Monday; the e-mail is in the description." }),
    step(5, "head_alerted", "Head of Department Alerted", SYSTEM, "2026-11-20T23:50:00Z", {
      remark: "Open for 30 days: the Head of Department has been alerted.",
    }),
  ];
  if (resolved) {
    steps.push(
      step(6, "resolved", "Resolved", ACTOR_ADMIN, "2026-11-28T09:30:00Z", {
        status_after: "resolved",
        outcome: "done",
        remark: "Login created; a welcome e-mail has gone to the officer.",
      }),
    );
  }
  const actions = head
    ? []
    : resolved
      ? ["close", "reopen"]
      : v === "requests-dept-admin"
        ? ["remark", "forward", "resolve"]
        : v === "requests-officer"
          ? ["remark", "withdraw"]
          : ["remark", "send_back", "resolve"];
  return {
    ...base,
    level: v === undefined ? "state" : "department",
    status: resolved ? "resolved" : "open",
    status_label: resolved ? "Resolved: Done" : v === undefined ? "With Super Administrator" : "With Department Administrator",
    outcome: resolved ? "done" : null,
    waiting_days: resolved ? null : 41,
    description: `Please create a login for Sri Ravi Das, Section Officer, posted to the Political (A) Branch from 1 December 2026.\n\n${STRESS.sentence}`,
    details: { full_name: "Ravi Das", email: "ravi.das@assam.gov.in", mobile: "9864012345", office: HOME.code },
    case: null,
    steps,
    attachments: [DOC],
    reopen_until: resolved ? "2026-12-12T09:30:00Z" : null,
    expected_seq: 4,
    actions,
    head_view: head,
    reopen_count: 0,
    send_back_count: 1,
    last_step: { kind: steps.at(-1)!.kind, kind_label: steps.at(-1)!.kind_label, at: steps.at(-1)!.at, actor_name: steps.at(-1)!.actor.name ?? null },
  };
}

/** A general-request alert for the Alerts list (decision 18): the link to its request, never its text. */
export function requestAlert(first: S["AlertItemOut"]): S["AlertItemOut"] {
  return {
    ...first,
    id: "0192a3b4-0000-7000-8000-000000000612",
    kind: "general_request",
    kind_label: "General Request",
    case: null,
    case_visible: false,
    ticket_ref: null,
    request_ref: SAMPLE.requestRef,
    title: "General request forwarded to you",
    summary: "General request forwarded to you",
  };
}

/** The answers every login gets (the default is the Super Administrator). */
export function requestsAnswer(apiPath: string, url: URL, variant: string | undefined, base: Me): unknown {
  const v = variant?.startsWith("requests-") ? (variant as RequestsVariant) : undefined;
  if (v && apiPath === "/me") return variantMe(base, v);
  if (apiPath === "/requests/kinds") return KINDS;
  if (apiPath === "/requests/routing") return { level: "department", department: HOME, reason: null };
  if (apiPath === "/requests/mine") return list(url);
  if (apiPath === "/requests/mine/counts") return { open: 2, resolved_waiting: 1 };
  if (apiPath === "/admin/requests") return list(url);
  if (apiPath === "/admin/requests/counts") return counts(v === undefined);
  if (/^\/requests\/[^/]+$/.test(apiPath)) return detail(v);
  return undefined;
}
