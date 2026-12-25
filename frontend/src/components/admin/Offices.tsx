"use client";

/**
 * Offices (design portal-shell, decision 15): the tree with active-user counts; create (kind and parent as the
 * placement rules allow, the API refuses the rest; a department-tier office with its head), edit, deactivate (the
 * API's dependency counts shown on 409), reactivate; the department admin and head; the first department admin
 * and the admin swap (super admin, `users.create`).
 *
 * Design office-head-picker (decisions 1, 4, 8, 10 and 11): the head is chosen with the User Picker from people who
 * already have a login, with the designation from the State-wide list; "Not in ASLMS Yet?" keeps the half-filled form
 * in `sessionStorage` (`aslms.officeDraft`, no secret in it), opens New User with No Office Yet ticked, and comes back
 * with `?head=<id>` (Reactivate: `?reactivate=1` opens the dialog again).
 *
 * Design office-head-picker-followups: the draft is restored only on the way back from New User, marked `?draft=1`
 * in the address, and an explicit `?parent=` wins over it (decisions 1-2); `?reactivate=1` opens the dialog only when
 * Reactivate is really possible, once, and the address is cleaned afterwards (decision 7).
 */
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import {
  Badge,
  Button,
  isUpdating,
  Notice,
  buttonClass,
  CheckField,
  Dialog,
  EmptyState,
  ErrorBanner,
  ListCount,
  ListSearch,
  ListToolbar,
  Loading,
  NoMatches,
  OfficePicker,
  SelectField,
  TextArea,
  TextField,
  Updating,
  UserPicker,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { OFFICE_NAMES_KEY, useLabels, useMe, useOfficeChoices } from "@/lib/api/hooks";
import { labelOf } from "@/lib/displayLabels";
import type { Designation, OfficeDetail, OfficeKind, OfficeNode, UserChoice, UserLookup, UserOut } from "@/lib/api/types";
import { can, isSuperAdmin, readsAudit } from "@/lib/can";
import { formatDate, formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { matchesWords, searchShown } from "@/lib/listSearch";
import { queryString } from "@/lib/params";
import { useAction } from "@/lib/useAction";
import { useListState } from "@/lib/useListState";

import a from "./admin.module.css";

import { DesignationInput, useDesignations } from "./Users";

const LO = T.list.admin.offices;

export const DEPARTMENT_TIER: readonly string[] = ["department", "central", "advocate_general"];

interface KindLabel {
  code: string;
  label: string;
  description?: string | null;
  parents?: string[];
}

/**
 * The kinds a new office under a parent of `parentKind` may have (design offices-import, decision 5: the placement rule
 * from the server's labels); every kind but the State while no parent is chosen.
 */
export function kindsForParent(kinds: readonly KindLabel[] | undefined, parentKind: string | null | undefined): KindLabel[] {
  return (kinds ?? []).filter((k) => k.code !== "state" && (!parentKind || (k.parents ?? []).includes(parentKind)));
}

/** The query's words marked in a text (design list-search, decision 20); the text as it is without a query. */
export function Marked({ text, q }: { text: string; q: string }) {
  const words = q.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return <>{text}</>;
  const pattern = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  const parts = text.split(pattern);
  return (
    <>
      {parts.map((part, i) => (i % 2 === 1 ? <mark key={i}>{part}</mark> : part))}
    </>
  );
}

/** Every office of the tree, parents before children. */
export function flattenTree(nodes: OfficeNode[]): OfficeNode[] {
  return nodes.flatMap((n) => [n, ...flattenTree(n.children ?? [])]);
}

/**
 * The offices matching `q` (name or code) with their parents, so each match keeps its place in the tree (design
 * list-search, decision 20); a branch with no match is left out.
 */
export function filterTree(nodes: OfficeNode[], q: string): OfficeNode[] {
  if (!q.trim()) return nodes;
  return nodes.flatMap((n) => {
    const children = filterTree(n.children ?? [], q);
    if (matchesWords(q, n.name, n.code) || children.length > 0) return [{ ...n, children }];
    return [];
  });
}

function TreeItems({ nodes, kinds, q }: { nodes: OfficeNode[]; kinds: { code: string; label: string }[] | undefined; q: string }) {
  return (
    <ul className="tree">
      {nodes.map((n) => (
        <li key={n.id}>
          <Link href={`/admin/offices/${encodeURIComponent(n.code)}`}>
            <Marked text={n.name} q={matchesWords(q, n.name, n.code) ? q : ""} />
          </Link>{" "}
          <span className="mono muted">
            <Marked text={n.code} q={matchesWords(q, n.name, n.code) ? q : ""} />
          </span>{" "}
          · {labelOf(kinds, n.kind)} · {T.offices.users(n.users_active)}
          {n.no_head ? (
            <>
              {" "}
              <Badge tone="warning">{T.offices.noHeadYet}</Badge>
            </>
          ) : null}
          {n.is_active === false ? (
            <>
              {" "}
              <Badge tone="warning">{T.inactive}</Badge>
            </>
          ) : null}
          {n.children && n.children.length > 0 ? <TreeItems nodes={n.children} kinds={kinds} q={q} /> : null}
        </li>
      ))}
    </ul>
  );
}

export function OfficesTree() {
  const me = useMe();
  const labels = useLabels();
  const [inactive, setInactive] = useState(false);
  const tree = useQuery({
    queryKey: ["admin", "offices", "tree", inactive],
    placeholderData: keepPreviousData,
    queryFn: () => api<OfficeNode[]>("/admin/offices/tree", { query: { include_inactive: inactive || undefined } }),
  });
  // design list-search, decision 20: the tree filtered in the browser, each match with its parents
  const search = useListState({ mode: "local", search: "browser" });
  const all = tree.data ? flattenTree(tree.data) : [];
  const q = search.applied;
  const shown = tree.data && q ? filterTree(tree.data, q) : (tree.data ?? []);
  const matched = q ? all.filter((n) => matchesWords(q, n.name, n.code)).length : all.length;
  return (
    <section className="stack" aria-label={T.offices.title}>
      <div className={a.groupHead}>
        <h2>{T.offices.title}</h2>
        {can(me.data, "offices.manage") ? (
          <Link href="/admin/offices/new" className="button-link">
            {T.offices.newOffice}
          </Link>
        ) : null}
      </div>
      <ListToolbar
        label={T.offices.tree}
        search={
          searchShown(all.length, search.q) ? (
            <ListSearch label={LO.searchLabel} placeholder={LO.placeholder} value={search.q} onChange={search.setQ} />
          ) : null
        }
        count={
          tree.data && searchShown(all.length, search.q) ? (
            <ListCount shown={matched} total={all.length} noun={LO.noun} nounOne={LO.nounOne} searching={q !== ""} />
          ) : null
        }
      >
        <CheckField label={T.offices.includeInactive} checked={inactive} onChange={(e) => setInactive(e.target.checked)} />
      </ListToolbar>
      {tree.isPending ? <Loading /> : null}
      <ErrorBanner error={tree.error} onRetry={() => tree.refetch()} />
      {tree.data ? (
        <Updating active={isUpdating(tree)} className="stack">
          {q && shown.length === 0 ? (
            <NoMatches q={q} onClear={search.clear} />
          ) : tree.data.length ? (
            <nav aria-label={T.offices.tree} className="card">
              <TreeItems nodes={shown} kinds={labels.data?.office_kinds} q={q} />
            </nav>
          ) : (
            <EmptyState title={T.offices.emptyTitle}>{T.none}</EmptyState>
          )}
        </Updating>
      ) : null}
    </section>
  );
}

export interface HeadDraft {
  user: UserChoice | null;
  designationId: string;
}

export const EMPTY_HEAD: HeadDraft = { user: null, designationId: "" };

/** `head` of `POST /admin/offices` and of the reactivation (decision 6): always the person's id. */
export function headBody(h: HeadDraft, designations: Designation[] | undefined) {
  const d = designations?.find((x) => x.id === h.designationId);
  return { user_id: h.user?.id ?? null, designation_id: h.designationId || null, designation: d?.name ?? null };
}

export function headReady(h: HeadDraft): boolean {
  return !!h.user && !!h.designationId;
}

export const OFFICE_DRAFT_KEY = "aslms.officeDraft";

/** New Office with the kept draft (decision 1 of office-head-picker-followups): where New User comes back to. */
export const NEW_OFFICE_DRAFT_PATH = "/admin/offices/new?draft=1";

/** The half-filled New Office form (decision 8): no secret in it. */
export interface OfficeDraft {
  code: string;
  name: string;
  kind: string;
  parent: string;
  validFrom: string;
  notes: string;
  designationId: string;
}

function readDraft(): OfficeDraft | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(OFFICE_DRAFT_KEY);
    return raw ? (JSON.parse(raw) as OfficeDraft) : null;
  } catch {
    return null;
  }
}

function writeDraft(draft: OfficeDraft) {
  try {
    window.sessionStorage.setItem(OFFICE_DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // storage refused (private mode): the form is simply not kept
  }
}

export function clearOfficeDraft() {
  try {
    window.sessionStorage.removeItem(OFFICE_DRAFT_KEY);
  } catch {
    // nothing kept
  }
}

/** The address of New User for a person who is not in ASLMS yet, coming back to `back` (decision 8). */
export function addUserHref(back: string): string {
  return `/admin/users/new?no_office=1&return=${encodeURIComponent(back)}`;
}

/** Puts the person of `?head=<id>` in the picker (decision 8: back from New User). */
function usePickedHead(headId: string | null | undefined, set: (user: UserChoice) => void) {
  const picked = useQuery({
    queryKey: ["admin", "users", headId, "picked-head"],
    queryFn: () => api<UserOut>(`/admin/users/${encodeURIComponent(headId ?? "")}`),
    enabled: !!headId,
  });
  const data = picked.data;
  useEffect(() => {
    if (data) set(data);
    // the setter is the page's state update; only a new answer applies
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);
}

/** Decision 11: a heading, one muted line, the User Picker and the Designation dropdown on one row, the link below. */
export function HeadSection({
  value,
  onChange,
  addUser,
}: {
  value: HeadDraft;
  onChange: (v: HeadDraft) => void;
  addUser: { href: string; onFollow?: () => void };
}) {
  const designations = useDesignations();
  return (
    <section className="stack" aria-label={T.offices.headSection}>
      <h3>{T.offices.headSection}</h3>
      <p className="muted">{T.offices.headIntro}</p>
      <div className="row">
        <div className={a.headPerson}>
          <UserPicker
            label={T.offices.headPerson}
            required
            includeWithoutOffice
            value={value.user}
            onChange={(user) => onChange({ ...value, user })}
          />
        </div>
        <div className={a.headDesignation}>
          <SelectField
            label={T.offices.headDesignation}
            hint={T.offices.headDesignationHint}
            required
            value={value.designationId}
            placeholder=""
            options={(designations.data ?? []).map((d) => ({ value: d.id, label: d.name }))}
            onChange={(e) => onChange({ ...value, designationId: e.target.value })}
          />
        </div>
      </div>
      <p>
        <Link href={addUser.href} onClick={addUser.onFollow}>
          {T.offices.addUserLink}
        </Link>
      </p>
    </section>
  );
}

export function NewOfficeForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const params = useSearchParams();
  const labels = useLabels();
  const designations = useDesignations();
  // the half-filled form kept before "Not in ASLMS Yet?" (decision 8), read only on the way back from New User
  // (`?draft=1`, office-head-picker-followups decision 1); any other opening discards a stale draft
  const [kept] = useState(() => {
    if (params.get("draft") === "1") return readDraft();
    clearOfficeDraft();
    return null;
  });
  const [form, setForm] = useState(() => ({
    code: kept?.code ?? "",
    name: kept?.name ?? "",
    kind: kept?.kind ?? "",
    // decision 2: the address's parent wins over the draft's
    parent: params.get("parent") || kept?.parent || "",
    notes: kept?.notes ?? "",
    validFrom: kept?.validFrom ?? "",
  }));
  const [head, setHead] = useState<HeadDraft>({ user: null, designationId: kept?.designationId ?? "" });
  const save = useAction();
  const needsHead = DEPARTMENT_TIER.includes(form.kind);
  // the chosen parent's kind, from the Office Picker's own list (the same cached query)
  const parents = useOfficeChoices("office_parent");
  const parentKind = parents.data?.items.find((o) => o.code === form.parent.trim().toUpperCase())?.kind;
  const kindOptions = kindsForParent(labels.data?.office_kinds, parentKind);
  const chosenKind = (labels.data?.office_kinds ?? []).find((k) => k.code === form.kind) as KindLabel | undefined;
  const headId = params.get("head");
  usePickedHead(headId, (user) => setHead((h) => ({ ...h, user })));

  function keepDraft() {
    writeDraft({ ...form, designationId: head.designationId });
    // Back from New User lands on the marked address too (Next keeps useSearchParams in step with replaceState)
    try {
      window.history.replaceState(null, "", NEW_OFFICE_DRAFT_PATH);
    } catch {
      // history refused: New User's Cancel and Create still come back to the marked address
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const out = await save.run(() =>
      api<OfficeDetail>("/admin/offices", {
        method: "POST",
        body: {
          code: form.code.trim().toUpperCase(),
          name: form.name.trim(),
          kind: form.kind as OfficeKind,
          parent_code: form.parent.trim().toUpperCase(),
          notes: form.notes.trim() || null,
          valid_from: form.validFrom || null,
          head: needsHead ? headBody(head, designations.data) : null,
        },
      }),
    );
    if (out.ok) {
      clearOfficeDraft();
      // design portal-names-and-labels, decision 4: the portal's office names include the new office
      void queryClient.invalidateQueries({ queryKey: OFFICE_NAMES_KEY });
      router.push(`/admin/offices/${encodeURIComponent(out.value.code)}`);
    }
  }

  function cancel() {
    clearOfficeDraft();
    router.push("/admin/offices");
  }

  return (
    <form className="card stack" onSubmit={submit} aria-label={T.offices.newOffice}>
      <h2>{T.offices.newOffice}</h2>
      <div className="row">
        <TextField label={T.offices.code} hint={T.offices.hints.code} required value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
        <TextField label={T.offices.name} hint={T.offices.hints.name} required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <SelectField
          label={T.offices.kind}
          hint={chosenKind?.description || T.offices.hints.kind}
          required
          value={form.kind}
          placeholder=""
          options={kindOptions.map((k) => ({ value: k.code, label: k.label }))}
          onChange={(e) => setForm({ ...form, kind: e.target.value })}
        />
        {/* design portal-ui-polish-2, decision 30: the parent from the Office Picker (purpose office_parent) */}
        <OfficePicker
          label={T.offices.parent}
          hint={T.offices.hints.parent}
          purpose="office_parent"
          required
          value={form.parent || null}
          onChange={(parent) => {
            // a kind the new parent does not accept is cleared (decision 5)
            const kind = parents.data?.items.find((o) => o.code === parent)?.kind;
            const keep = kindsForParent(labels.data?.office_kinds, kind).some((k) => k.code === form.kind);
            setForm({ ...form, parent: parent ?? "", kind: keep ? form.kind : "" });
          }}
        />
        <TextField label={T.offices.validFrom} hint={T.offices.hints.validFrom} type="date" value={form.validFrom} onChange={(e) => setForm({ ...form, validFrom: e.target.value })} />
      </div>
      <TextArea label={T.offices.notes} hint={T.offices.hints.notes} rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
      {needsHead ? (
        <HeadSection value={head} onChange={setHead} addUser={{ href: addUserHref(NEW_OFFICE_DRAFT_PATH), onFollow: keepDraft }} />
      ) : null}
      <ErrorBanner error={save.error} />
      <div className="actions">
        <Button type="submit" busy={save.busy} disabled={needsHead && !headReady(head)}>
          {T.offices.create}
        </Button>
        <Button variant="secondary" onClick={cancel}>
          {T.cancel}
        </Button>
      </div>
    </form>
  );
}

function InUseCounts({ error }: { error: unknown }) {
  if (!(error instanceof ApiError) || error.status !== 409 || !error.extra.counts) return null;
  const counts = error.extra.counts as Record<string, number>;
  return (
    <div role="alert">
      <p>{T.offices.inUse}</p>
      <ul>
        {Object.entries(counts).map(([k, v]) => (
          <li key={k}>
            {k}: {formatNumber(v)}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function OfficeDetailView({ code, reactivate: reopen, head: headId }: { code: string; reactivate?: boolean; head?: string }) {
  const router = useRouter();
  const me = useMe();
  const labels = useLabels();
  const designations = useDesignations();
  const queryClient = useQueryClient();
  const key = ["admin", "office", code];
  const office = useQuery({ queryKey: key, queryFn: () => api<OfficeDetail>(`/admin/offices/${encodeURIComponent(code)}`) });
  const isDept = !!office.data && DEPARTMENT_TIER.includes(office.data.kind) && office.data.tier === "department";
  const admins = useQuery({
    queryKey: [...key, "admins"],
    queryFn: () => api<UserOut[]>(`/admin/offices/${encodeURIComponent(code)}/admins`),
    enabled: isDept,
  });
  const heads = useQuery({
    queryKey: [...key, "heads"],
    queryFn: () => api<UserOut[]>("/admin/users", { query: { office: code, role: "dept_head" } }),
    enabled: isDept,
  });
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ name: "", notes: "" });
  const [reactivating, setReactivating] = useState(false);
  const [head, setHead] = useState<HeadDraft>(EMPTY_HEAD);
  const action = useAction();
  usePickedHead(headId, (user) => setHead((h) => ({ ...h, user })));
  const manage = can(me.data, "offices.manage");
  // office-head-picker-followups, decision 7: reactivating a Department-tier office is the Super Administrator's
  // alone (the server answers 403 `super_admin_only` to anyone else); a directorate or unit, any `offices.manage`
  const mayReactivateDept = manage && isSuperAdmin(me.data);

  // decision 7: `?reactivate=1` is consulted once, when the office and /me are there (state adjusted while rendering);
  // it opens the dialog only when Reactivate can succeed, and a later deactivation never opens it by itself
  const [consulted, setConsulted] = useState(false);
  const [refused, setRefused] = useState(false);
  if (reopen && !consulted && office.data && me.data) {
    setConsulted(true);
    if (office.data.is_active === false && isDept && mayReactivateDept) setReactivating(true);
    else setRefused(true);
  }
  const fromAddress = !!reopen || !!headId;
  const officePath = `/admin/offices/${encodeURIComponent(code)}`;
  // a refused address is cleaned at once, so a reload or Back does not try again
  useEffect(() => {
    if (refused && fromAddress) router.replace(officePath, { scroll: false });
    // only the refusal triggers it; the router and the path are stable for the page
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refused]);

  /** Closes the dialog (Reactivate done, or closed) and drops `?reactivate=1&head=` from the address. */
  function closeReactivate() {
    setReactivating(false);
    if (fromAddress) router.replace(officePath, { scroll: false });
  }

  // an edit, deactivation or reactivation also refreshes the portal's office names (decision 4)
  const refresh = () =>
    Promise.all([queryClient.invalidateQueries({ queryKey: ["admin"] }), queryClient.invalidateQueries({ queryKey: OFFICE_NAMES_KEY })]);

  if (office.isPending) return <Loading />;
  if (office.error || !office.data) return <ErrorBanner error={office.error} onRetry={() => office.refetch()} />;
  const o = office.data;

  async function saveEdit(e: FormEvent) {
    e.preventDefault();
    const out = await action.run(() =>
      api<OfficeDetail>(`/admin/offices/${encodeURIComponent(code)}`, {
        method: "PATCH",
        body: { name: form.name.trim(), notes: form.notes.trim() || null },
      }),
    );
    if (out.ok) {
      setEditing(false);
      await refresh();
    }
  }

  async function deactivate() {
    const out = await action.run(() => api(`/admin/offices/${encodeURIComponent(code)}/deactivate`, { method: "POST" }));
    if (out.ok) await refresh();
  }

  async function reactivate(e?: FormEvent) {
    e?.preventDefault();
    const out = await action.run(() =>
      api(`/admin/offices/${encodeURIComponent(code)}/reactivate`, {
        method: "POST",
        body: isDept ? { head: headBody(head, designations.data) } : null,
      }),
    );
    if (out.ok) {
      closeReactivate();
      await refresh();
    }
  }

  return (
    <div className="stack">
      <section className="card stack" aria-label={T.offices.detail}>
        <div className={a.groupHead}>
          <h2>
            {o.name} <span className="mono muted">{o.code}</span>
          </h2>
          <div className="row">
            {o.no_head ? <Badge tone="warning">{T.offices.noHeadYet}</Badge> : null}
            {o.is_active === false ? <Badge tone="warning">{T.inactive}</Badge> : <Badge tone="success">{T.active}</Badge>}
          </div>
        </div>
        {o.no_head ? (
          // design offices-import, decision 23: the head is named through a Head Change request (operation set)
          <p>
            {T.offices.nameHeadLead}{" "}
            <Link href={`/admin/tickets/new${queryString({ department: o.code, operation: "set" })}`}>{T.offices.nameHeadLink}</Link>
          </p>
        ) : null}
        {refused && o.is_active !== false ? <Notice tone="warning">{T.offices.alreadyActive}</Notice> : null}
        {editing ? (
          <form className="stack" onSubmit={saveEdit}>
            <TextField label={T.offices.name} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            <TextArea label={T.offices.notes} rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            <div className="actions">
              <Button type="submit" busy={action.busy}>
                {T.save}
              </Button>
              <Button variant="secondary" onClick={() => setEditing(false)}>
                {T.cancel}
              </Button>
            </div>
          </form>
        ) : (
          <dl className="facts">
            <dt>{T.offices.kind}</dt>
            <dd>{labelOf(labels.data?.office_kinds, o.kind)}</dd>
            <dt>{T.offices.parent}</dt>
            <dd className="mono">{o.parent_code ?? "—"}</dd>
            <dt>{T.offices.validFrom}</dt>
            <dd>{formatDate(o.valid_from)}</dd>
            <dt>{T.offices.counts}</dt>
            <dd>
              {formatNumber(o.counts.children)} / {formatNumber(o.counts.users)} / {formatNumber(o.counts.ownership)} /{" "}
              {formatNumber(o.counts.custody)}
            </dd>
            {o.notes ? (
              <>
                <dt>{T.offices.notes}</dt>
                <dd>{o.notes}</dd>
              </>
            ) : null}
          </dl>
        )}
        {readsAudit(me.data) ? (
          // design portal-audit-health, decision 7: audit readers only; the API re-checks
          <p>
            <Link href={`/audit${queryString({ office: o.code })}`}>{T.audit.byOffice}</Link>
          </p>
        ) : null}
        <ErrorBanner error={action.error} />
        <InUseCounts error={action.error} />
        {manage ? (
          <div className="actions">
            {!editing ? (
              <Button
                variant="secondary"
                onClick={() => {
                  setForm({ name: o.name, notes: o.notes ?? "" });
                  setEditing(true);
                }}
              >
                {T.edit}
              </Button>
            ) : null}
            <Link href={`/admin/offices/new?parent=${encodeURIComponent(o.code)}`} className={buttonClass("secondary")}>
              {T.offices.newOffice}
            </Link>
            {o.is_active !== false ? (
              <Button variant="danger" busy={action.busy} onClick={deactivate}>
                {T.offices.deactivate}
              </Button>
            ) : isDept ? (
              mayReactivateDept ? (
                <Button variant="secondary" onClick={() => setReactivating(true)}>
                  {T.offices.reactivate}
                </Button>
              ) : null
            ) : (
              <Button variant="secondary" busy={action.busy} onClick={() => reactivate()}>
                {T.offices.reactivate}
              </Button>
            )}
          </div>
        ) : null}
      </section>
      {isDept ? (
        <DepartmentPeople
          code={code}
          admins={admins.data}
          heads={heads.data}
          superAdmin={isSuperAdmin(me.data) && can(me.data, "users.create")}
          onChanged={refresh}
        />
      ) : null}
      <Dialog open={reactivating} title={T.offices.reactivate} onClose={closeReactivate}>
        <form className="stack" onSubmit={reactivate}>
          <HeadSection
            value={head}
            onChange={setHead}
            addUser={{ href: addUserHref(`/admin/offices/${encodeURIComponent(code)}?reactivate=1`) }}
          />
          <ErrorBanner error={action.error} />
          <div>
            <Button type="submit" busy={action.busy} disabled={!headReady(head)}>
              {T.offices.reactivate}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}

function DepartmentPeople({
  code,
  admins,
  heads,
  superAdmin,
  onChanged,
}: {
  code: string;
  admins: UserOut[] | undefined;
  heads: UserOut[] | undefined;
  superAdmin: boolean;
  onChanged: () => unknown;
}) {
  const [adding, setAdding] = useState(false);
  const [swapping, setSwapping] = useState(false);
  const [person, setPerson] = useState({ email: "", full_name: "", password: "", designation: "", mobile: "" });
  const [outgoing, setOutgoing] = useState<"dept_officer" | "end">("dept_officer");
  const [reason, setReason] = useState("");
  const action = useAction();
  const admin = admins?.[0];

  async function addAdmin(e: FormEvent) {
    e.preventDefault();
    const out = await action.run(() =>
      api(`/admin/offices/${encodeURIComponent(code)}/admins`, {
        method: "POST",
        body: {
          email: person.email.trim(),
          full_name: person.full_name.trim(),
          password: person.password,
          designation: person.designation.trim() || null,
          mobile: person.mobile.trim() || null,
        },
      }),
    );
    if (out.ok) {
      setAdding(false);
      await onChanged();
    }
  }

  async function swap(e: FormEvent) {
    e.preventDefault();
    const out = await action.run(async () => {
      let incoming: Record<string, unknown>;
      try {
        const found = await api<UserLookup>("/admin/users/lookup", { query: { email: person.email.trim() } });
        incoming = { user: found.id, designation: person.designation.trim() || undefined };
      } catch (err) {
        if (!(err instanceof ApiError) || err.status !== 404) throw err;
        incoming = {
          email: person.email.trim(),
          password: person.password,
          full_name: person.full_name.trim(),
          designation: person.designation.trim() || undefined,
          mobile: person.mobile.trim() || undefined,
        };
      }
      return api(`/admin/offices/${encodeURIComponent(code)}/admin`, {
        method: "PUT",
        body: { incoming, outgoing, reason: reason.trim() },
      });
    });
    if (out.ok) {
      setSwapping(false);
      await onChanged();
    }
  }

  const personFields = (
    <div className="row">
      <TextField label={T.offices.incomingEmail} type="email" required value={person.email} onChange={(e) => setPerson({ ...person, email: e.target.value })} />
      <TextField label={T.auth.fullName} value={person.full_name} onChange={(e) => setPerson({ ...person, full_name: e.target.value })} />
      <TextField
        label={T.users.tempPassword}
        type="password"
        autoComplete="new-password"
        hint={T.users.tempPasswordHint}
        value={person.password}
        onChange={(e) => setPerson({ ...person, password: e.target.value })}
      />
      <DesignationInput value={person.designation} onChange={(designation) => setPerson({ ...person, designation })} />
      <TextField label={T.users.mobile} type="tel" value={person.mobile} onChange={(e) => setPerson({ ...person, mobile: e.target.value })} />
    </div>
  );

  return (
    <section className="card stack" aria-label={T.offices.admin}>
      <h2>{T.offices.admin}</h2>
      {admin ? (
        <p>
          <Link href={`/admin/users/${admin.id}`}>{admin.full_name}</Link> · {admin.email}
        </p>
      ) : (
        <p className="muted">{T.offices.noAdmin}</p>
      )}
      <h3>{T.offices.head}</h3>
      {heads && heads.length > 0 ? (
        heads.map((h) => (
          <p key={h.id}>
            <Link href={`/admin/users/${h.id}`}>{h.full_name}</Link> · {h.email}
          </p>
        ))
      ) : (
        <p className="muted">{T.none}</p>
      )}
      {superAdmin ? (
        <div className="actions">
          {!admin ? (
            <Button variant="secondary" onClick={() => setAdding(true)}>
              {T.offices.addAdmin}
            </Button>
          ) : null}
          {admin ? (
            <Button variant="secondary" onClick={() => setSwapping(true)}>
              {T.offices.swapAdmin}
            </Button>
          ) : null}
        </div>
      ) : null}
      <Dialog open={adding} title={T.offices.addAdmin} onClose={() => setAdding(false)}>
        <form className="stack" onSubmit={addAdmin}>
          {personFields}
          <ErrorBanner error={action.error} />
          <Button type="submit" busy={action.busy}>
            {T.save}
          </Button>
        </form>
      </Dialog>
      <Dialog open={swapping} title={T.offices.swapAdmin} onClose={() => setSwapping(false)}>
        <form className="stack" onSubmit={swap}>
          {personFields}
          <SelectField
            label={T.offices.outgoing}
            value={outgoing}
            options={[
              { value: "dept_officer", label: T.offices.outgoingOfficer },
              { value: "end", label: T.offices.outgoingEnd },
            ]}
            onChange={(e) => setOutgoing(e.target.value as "dept_officer" | "end")}
          />
          <TextArea label={T.offices.reason} required rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          <ErrorBanner error={action.error} />
          <Button type="submit" busy={action.busy} disabled={reason.trim().length < 3}>
            {T.save}
          </Button>
        </form>
      </Dialog>
    </section>
  );
}
