/**
 * General requests in the portal (design general-requests, decisions 25 and 27; round 2, row 288): the pure rules the
 * screens share. Showing an entry, a tab or a button is convenience only: the API decides every list, count and action
 * (`actions` on the request page), and refuses the rest.
 */
import type { GeneralRequestRouting, Me } from "./api/types";
import { can, isSuperAdmin } from "./can";
import { T } from "./messages";
import { refPath } from "./refs";
import type { UploadLimits } from "./workflow";

type MeLike = (Pick<Me, "functions"> & Partial<Pick<Me, "memberships">>) | null | undefined;

/** My Requests (decision 25): every signed-in login except the Super Administrator, who has no higher level. */
export function showsMyRequests(me: MeLike): boolean {
  return !!me && !isSuperAdmin(me);
}

/**
 * Whether the login has a queue (decision 21): `admin.requests` (the Super Administrator's reserved function), or
 * `requests.handle` held in a membership of a department (a State-wide membership holding it has no queue, and the API
 * answers it 403).
 */
export function handlesRequests(me: MeLike): boolean {
  if (!me) return false;
  if (can(me, "admin.requests")) return true;
  return (me.memberships ?? []).some(
    (m) => m.is_active !== false && !!m.department_code && (m.functions ?? []).includes("requests.handle"),
  );
}

/** The State level's queue (the Super Administrator); otherwise the department handlers' queue. */
export function stateQueue(me: MeLike): boolean {
  return can(me, "admin.requests");
}

/** The address of a request's page: the reference with `-` for `/` (the form the alert e-mails use). */
export function requestPath(ref: string): string {
  return `/requests/${encodeURIComponent(refPath(ref))}`;
}

/** The API path of a request (through the relay, which refuses an encoded `/`). */
export function apiRequestPath(ref: string, tail?: string): string {
  const base = `/requests/${encodeURIComponent(refPath(ref))}`;
  return tail ? `${base}/${tail}` : base;
}

/** My Requests' tabs (decision 25): Open, Resolved and All, read from `?tab=`; each sends the API's `status`. */
export const MINE_TABS = [
  { key: "open", status: "open" },
  { key: "resolved", status: "resolved" },
  { key: "all", status: "all" },
] as const;

export type MineTab = (typeof MINE_TABS)[number]["key"];

export function parseMineTab(value: string | undefined): MineTab {
  return MINE_TABS.some((t) => t.key === value) ? (value as MineTab) : "open";
}

/** The queue's tabs (decision 25): the department's handlers and the Super Administrator see different middle tabs. */
export type QueueTab = "waiting" | "forwarded" | "departments" | "done";

export function queueTabs(state: boolean): QueueTab[] {
  return state ? ["waiting", "departments", "done"] : ["waiting", "forwarded", "done"];
}

export function parseQueueTab(value: string | undefined, state: boolean): QueueTab {
  const tabs = queueTabs(state);
  return tabs.includes(value as QueueTab) ? (value as QueueTab) : "waiting";
}

/** The waiting-time filter of the queue (decision 22: the fixed marks of 3 and 7 days). */
export const WAITING_CHOICES = ["", "3", "7"] as const;

/** The queue's status filter on the Resolved and Closed tab (the API's `status`). */
export const DONE_STATUSES = ["", "resolved", "closed", "withdrawn"] as const;

/** The allow-listed sort keys of both lists (the API's `sort`, 400 `bad_sort` otherwise). */
export const SORT_KEYS = ["raised", "waiting", "subject", "ref", "kind", "send_backs"] as const;

/** The actions of the request page, in the order the server names them (decision 8). */
export const ACTIONS = ["remark", "forward", "send_back", "take", "resolve", "reopen", "close", "withdraw"] as const;

export type RequestAction = (typeof ACTIONS)[number];

export interface ActionRule {
  /** The API's path after the request (`POST /requests/{ref}/<path>`). */
  path: string;
  /** Multipart with documents, or a JSON body with no documents. */
  multipart: boolean;
  /** The remark is required (3 to 2,000 characters); otherwise optional. */
  remarkRequired: boolean;
  /** Mark Resolved chooses Done or Not Possible. */
  outcome?: boolean;
  /** A secondary or quiet button rather than the page's one primary. */
  danger?: boolean;
}

export const ACTION_RULES: Record<RequestAction, ActionRule> = {
  remark: { path: "remarks", multipart: true, remarkRequired: true },
  forward: { path: "forward", multipart: true, remarkRequired: true },
  send_back: { path: "send-back", multipart: true, remarkRequired: true },
  take: { path: "take", multipart: false, remarkRequired: true },
  resolve: { path: "resolve", multipart: true, remarkRequired: true, outcome: true },
  reopen: { path: "reopen", multipart: true, remarkRequired: true },
  close: { path: "close", multipart: false, remarkRequired: false },
  withdraw: { path: "withdraw", multipart: false, remarkRequired: false, danger: true },
};

/**
 * The one primary action of the page (decision 16 of portal-ui-redesign): the step that moves the request on for this
 * reader. A handler resolves; a requester with a resolved request closes it; otherwise Add Remark when offered.
 */
export function primaryAction(actions: readonly string[]): RequestAction | null {
  for (const a of ["resolve", "close", "take", "remark"] as const) if (actions.includes(a)) return a;
  return null;
}

/** The remark limits (decision 8). */
export const REMARK_MIN = 3;
export const REMARK_MAX = 2000;
export const SUBJECT_MIN = 5;
export const SUBJECT_MAX = 150;
export const DESCRIPTION_MIN = 10;
export const DESCRIPTION_MAX = 4000;

/** At most 5 documents with one step (decision 16); the server also caps a request at 20. */
export const MAX_FILES_PER_STEP = 5;

/**
 * The pre-check of chosen documents (decision 16): the permitted types and the 20 MB limit as the upload rules state
 * them. The server checks the content, the size and the scan again and alone decides; this only spares a refused send.
 */
export const REQUEST_UPLOAD: UploadLimits = {
  max_bytes: 20 * 1024 * 1024,
  extensions: ["pdf", "doc", "docx", "jpg", "jpeg", "png"],
};

/** The days an open request has waited, in words (decision 22): "Waiting Today", "Waiting 1 Day", "Waiting 4 Days". */
export function waitingWords(days: number | null | undefined): string | null {
  if (days === null || days === undefined) return null;
  return T.requests.waiting(days);
}

/** The Raise dialog's line saying where the request will go (decision 5, `GET /requests/routing`). */
export function routingLine(routing: GeneralRequestRouting | undefined): string | null {
  if (!routing) return null;
  const name = routing.department?.name ?? routing.department?.code ?? "";
  switch (routing.reason) {
    case "raised_by_admin":
      return T.requests.routeRaisedByAdmin;
    case "no_department":
      return T.requests.routeNoDepartment;
    case "no_office":
      return T.requests.routeNoOffice;
    case "no_handler":
      return T.requests.routeNoHandler(name);
    default:
      return routing.level === "state" ? T.requests.routeState : T.requests.routeDepartment(name);
  }
}

/** The status badge's tone: open waits (ochre), Done green, Not Possible red, Closed and Withdrawn neutral. */
export function statusTone(status: string, outcome: string | null | undefined): "warning" | "success" | "danger" | undefined {
  if (status === "open") return "warning";
  if (status === "resolved") return outcome === "not_possible" ? "danger" : "success";
  return undefined;
}

/** The New User kind's fields (decision 14), all optional; nothing is created from them. */
export interface NewUserDetails {
  full_name?: string;
  email?: string;
  mobile?: string;
  office?: string;
  designation_id?: string;
}

/** The kind's fields with the empty ones dropped (the server drops them too); null when none is left. */
export function cleanDetails(details: Record<string, string | undefined>): Record<string, string> | null {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(details)) {
    const t = (v ?? "").trim();
    if (t) out[k] = t;
  }
  return Object.keys(out).length > 0 ? out : null;
}

/**
 * The New User form's address for a New User request (decision 14, "Open New User Form"). Only the request's reference
 * goes in the address: the form reads the person's details from `GET /requests/{ref}` under the handler's own sign-in,
 * so no e-mail, mobile number or name is written to the proxy's access log or the browser history (row 292, point 2).
 */
export function newUserFormHref(ref: string): string {
  return `/admin/users/new?${new URLSearchParams({ from_request: ref }).toString()}`;
}

/** What the New User form starts with for a New User request: only the fields the request holds, so an empty one stays empty. */
export function newUserPrefill(
  details: Record<string, unknown> | null | undefined,
  designationName?: string | null,
): { email?: string; fullName?: string; mobile?: string; office?: string; designation?: string } {
  const take = (value: unknown) => (typeof value === "string" && value.trim() ? value.trim() : undefined);
  return {
    email: take(details?.email),
    fullName: take(details?.full_name),
    mobile: take(details?.mobile),
    office: take(details?.office),
    designation: take(designationName),
  };
}
