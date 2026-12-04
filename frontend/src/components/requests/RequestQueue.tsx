"use client";

/**
 * Administration, General Requests (`/admin/requests`, design general-requests, decisions 20, 22 and 25): the handler's
 * queue. A department's handlers see Waiting With Me (with the department), Forwarded by Us (with the Super
 * Administrator) and Resolved and Closed; the Super Administrator sees Waiting With Me (the State level), With
 * Departments and Resolved and Closed, with the counts by department and the departments without an administrator.
 * The figures (waiting, over 3 days, over 7 days, by kind) come from `GET /admin/requests/counts`; the list from
 * `GET /admin/requests`, oldest waiting first. Filter Layout B: the search as the hero, the kind, the department
 * (State level), the status (Resolved and Closed) and the waiting time, all in the address.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FilterChips } from "@/components/filters/FilterChips";
import { DEPARTMENT_TIER } from "@/components/admin/Offices";
import {
  DataTable,
  EmptyState,
  type Column,
  ErrorBanner,
  FilterCard,
  isUpdating,
  Kpi,
  ListCount,
  Loading,
  Notice,
  OfficeName,
  OfficePicker,
  Pagination,
  SelectField,
  Tabs,
  TextField,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { REQUESTS_KEY, useMe, useRequestQueueCounts } from "@/lib/api/hooks";
import type { GeneralRequestItem, GeneralRequestKinds, GeneralRequestList } from "@/lib/api/types";
import { labelFor, serverLabel } from "@/lib/displayLabels";
import type { Chip } from "@/lib/filters";
import { formatDate, formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { queryString, type Params } from "@/lib/params";
import {
  DONE_STATUSES,
  handlesRequests,
  parseQueueTab,
  queueTabs,
  requestPath,
  stateQueue,
  WAITING_CHOICES,
  waitingWords,
  type QueueTab,
} from "@/lib/requests";

import { RequestCell, RequestStatus } from "./common";
import { lastStepText, PAGE_SIZE } from "./MyRequests";
import s from "./requests.module.css";

const FILTER_KEYS = ["q", "kind", "department", "status", "waiting"] as const;

/** The applied filters as chips (each removes its own key). */
export function queueChips(params: Params, kindLabel: (code: string) => string): Chip[] {
  const out: Chip[] = [];
  if (params.q) out.push({ keys: ["q"], label: `${T.requests.searchField}: ${params.q}` });
  if (params.kind) out.push({ keys: ["kind"], label: `${T.requests.kindFilterField}: ${kindLabel(params.kind)}` });
  if (params.department) out.push({ keys: ["department"], label: `${T.requests.departmentFilterField}: ${params.department}` });
  if (params.status) out.push({ keys: ["status"], label: `${T.requests.statusFilterField}: ${labelFor(T.requests.statusChoices, params.status)}` });
  if (params.waiting) out.push({ keys: ["waiting"], label: `${T.requests.waitingFilterField}: ${labelFor(T.requests.waitingChoices, params.waiting)}` });
  return out;
}

export function RequestQueue({ params }: { params: Params }) {
  const me = useMe();
  const router = useRouter();
  const allowed = handlesRequests(me.data);
  const state = stateQueue(me.data);
  const tab: QueueTab = parseQueueTab(params.tab, state);
  const page = Math.max(1, Number(params.page ?? 1) || 1);
  const done = tab === "done";
  const [form, setForm] = useState({
    q: params.q ?? "",
    kind: params.kind ?? "",
    department: params.department ?? "",
    status: params.status ?? "",
    waiting: params.waiting ?? "",
  });

  const counts = useRequestQueueCounts(allowed);
  const kinds = useQuery({
    queryKey: [...REQUESTS_KEY, "kinds"],
    queryFn: () => api<GeneralRequestKinds>("/requests/kinds"),
    staleTime: 10 * 60_000,
    enabled: allowed,
  });
  const list = useQuery({
    queryKey: [...REQUESTS_KEY, "queue", tab, params.q ?? "", params.kind ?? "", params.department ?? "", params.status ?? "", params.waiting ?? "", page],
    placeholderData: keepPreviousData,
    enabled: allowed,
    queryFn: () =>
      api<GeneralRequestList>("/admin/requests", {
        query: {
          tab,
          q: params.q || undefined,
          kind: params.kind || undefined,
          department: state ? params.department || undefined : undefined,
          status: done ? params.status || undefined : undefined,
          waiting_over_days: done ? undefined : params.waiting || undefined,
          page,
          page_size: PAGE_SIZE,
        },
      }),
  });

  if (me.isPending) return <Loading />;
  if (!allowed) return <EmptyState>{T.notFoundText}</EmptyState>;

  const write = (next: Params) => router.replace("/admin/requests" + queryString(next));
  const kindLabel = (code: string) => serverLabel(kinds.data?.items.find((k) => k.code === code)?.label ?? code);
  const filters: Params = Object.fromEntries(FILTER_KEYS.map((k) => [k, params[k]]));
  const chips = queueChips(filters, kindLabel);
  const filtered = chips.length > 0;

  function submit() {
    const next: Params = { tab: tab === "waiting" ? undefined : tab };
    for (const k of FILTER_KEYS) {
      const v = form[k].trim();
      if (!v) continue;
      if (k === "department" && !state) continue;
      if (k === "status" && !done) continue;
      if (k === "waiting" && done) continue;
      next[k] = v;
    }
    write(next);
  }

  function remove(keys: string[]) {
    setForm((f) => ({ ...f, ...Object.fromEntries(keys.map((k) => [k, ""])) }));
    write({ ...params, page: undefined, ...Object.fromEntries(keys.map((k) => [k, undefined])) });
  }

  function clearAll() {
    setForm({ q: "", kind: "", department: "", status: "", waiting: "" });
    write({ tab: tab === "waiting" ? undefined : tab });
  }

  const columns: Column<GeneralRequestItem>[] = [
    { key: "request", header: T.requests.requestCol, primary: true, cell: (r) => <RequestCell item={r} /> },
    ...(state
      ? [
          {
            key: "department",
            header: T.requests.departmentCol,
            cell: (r: GeneralRequestItem) =>
              r.department ? <OfficeName code={r.department.code} name={r.department.name} /> : T.requests.noDepartment,
          },
        ]
      : []),
    {
      key: "by",
      header: T.requests.requesterCol,
      cell: (r) => (
        <span className={s.cell}>
          <span>{r.requester.name ?? "—"}</span>
          {r.requester.designation ? <span className={s.sub}>{r.requester.designation}</span> : null}
        </span>
      ),
    },
    { key: "status", header: T.requests.statusCol, cell: (r) => <RequestStatus item={r} /> },
    { key: "waiting", header: T.requests.waitingCol, cell: (r) => waitingWords(r.waiting_days) ?? formatDate(r.created_at) },
    {
      key: "sentback",
      header: T.requests.sendBacksCol,
      align: "right",
      cell: (r) => (r.send_back_count > 0 ? formatNumber(r.send_back_count) : null),
    },
    { key: "last", header: T.requests.lastStepCol, cell: (r) => lastStepText(r) },
  ];
  const c = counts.data;
  const tabHref = (t: QueueTab) => "/admin/requests" + queryString({ tab: t === "waiting" ? undefined : t });

  return (
    <section className="stack" aria-label={T.requests.queueTitle}>
      <div className={s.head}>
        <h2>{T.requests.queueTitle}</h2>
      </div>
      <p className="muted">{state ? T.requests.queueSubtitleState : T.requests.queueSubtitleDepartment}</p>
      <ErrorBanner error={counts.error} onRetry={() => counts.refetch()} />
      {c ? (
        <div className="stack">
          <div className={s.kpis} aria-label={T.requests.countsHeading} role="group">
            <Kpi label={T.requests.waitingKpi} value={c.waiting} href={tabHref("waiting")} />
            <Kpi label={T.requests.over3Kpi} value={c.waiting_over_3_days} tone={c.waiting_over_3_days > 0 ? "warning" : undefined} href={"/admin/requests?waiting=3"} />
            <Kpi label={T.requests.over7Kpi} value={c.waiting_over_7_days} tone={c.waiting_over_7_days > 0 ? "danger" : undefined} href={"/admin/requests?waiting=7"} />
          </div>
          {c.by_kind.length > 0 || c.by_department.length > 0 ? (
            <div className={s.panels}>
              {c.by_kind.length > 0 ? (
                <DataTable
                  caption={T.requests.byKindHeading}
                  showCaption
                  rows={c.by_kind}
                  rowKey={(r) => r.code}
                  columns={[
                    { key: "kind", header: T.requests.kindCol, primary: true, rowHeader: true, cell: (r) => serverLabel(r.label ?? r.code) },
                    { key: "count", header: T.requests.countCol, align: "right", cell: (r) => formatNumber(r.count) },
                  ]}
                />
              ) : null}
              {c.by_department.length > 0 ? (
                <DataTable
                  caption={T.requests.byDepartmentHeading}
                  showCaption
                  rows={c.by_department}
                  rowKey={(r) => r.code}
                  columns={[
                    { key: "dept", header: T.requests.departmentCol, primary: true, rowHeader: true, cell: (r) => <OfficeName code={r.code} name={r.name} /> },
                    { key: "count", header: T.requests.countCol, align: "right", cell: (r) => formatNumber(r.count) },
                  ]}
                />
              ) : null}
            </div>
          ) : null}
          {c.departments_without_handler.length > 0 ? (
            <Notice tone="warning">
              <strong>{T.requests.withoutHandlerHeading}:</strong>{" "}
              {c.departments_without_handler.map((d, i) => (
                <span key={d.code}>
                  {i > 0 ? ", " : ""}
                  <OfficeName code={d.code} name={d.name} /> ({formatNumber(d.count)})
                </span>
              ))}
              . {T.requests.withoutHandlerNote}
            </Notice>
          ) : null}
        </div>
      ) : null}
      <Tabs
        label={T.requests.queueTabs}
        items={queueTabs(state).map((t) => ({
          href: tabHref(t),
          label: labelFor(T.requests.queueTabLabels, t),
          active: t === tab,
          count: t === "waiting" ? c?.waiting : undefined,
        }))}
      />
      <FilterCard
        label={T.requests.filtersLabel}
        onSubmit={submit}
        hero={
          <TextField
            label={T.requests.searchField}
            type="search"
            placeholder={T.requests.searchPlaceholder}
            value={form.q}
            onChange={(e) => setForm({ ...form, q: e.target.value })}
          />
        }
        summary={
          <>
            <ListCount shown={list.data?.total} noun={T.requests.requestsNoun} nounOne={T.requests.requestNoun} searching={false} />
            <FilterChips chips={chips} onRemove={remove} onClearAll={clearAll} />
          </>
        }
      >
        <SelectField
          label={T.requests.kindFilterField}
          value={form.kind}
          placeholder={T.requests.anyChoice}
          options={(kinds.data?.items ?? []).map((k) => ({ value: k.code, label: serverLabel(k.label) }))}
          onChange={(e) => setForm({ ...form, kind: e.target.value })}
        />
        {state ? (
          <OfficePicker
            label={T.requests.departmentFilterField}
            purpose="users"
            kinds={[...DEPARTMENT_TIER]}
            value={form.department || null}
            onChange={(code) => setForm({ ...form, department: code ?? "" })}
          />
        ) : null}
        {done ? (
          <SelectField
            label={T.requests.statusFilterField}
            value={form.status}
            options={DONE_STATUSES.map((st) => ({ value: st, label: st ? (labelFor(T.requests.statusChoices, st)) : T.requests.anyChoice }))}
            onChange={(e) => setForm({ ...form, status: e.target.value })}
          />
        ) : (
          <SelectField
            label={T.requests.waitingFilterField}
            value={form.waiting}
            options={WAITING_CHOICES.map((w) => ({ value: w, label: w ? (labelFor(T.requests.waitingChoices, w)) : T.requests.anyChoice }))}
            onChange={(e) => setForm({ ...form, waiting: e.target.value })}
          />
        )}
      </FilterCard>
      {list.isPending ? <Loading /> : null}
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          <DataTable
            caption={T.requests.queueTabLabels[tab] ?? T.requests.queueTitle}
            rows={list.data.items}
            rowKey={(r) => r.ref_no}
            rowLabel={(r) => r.subject}
            onRowClick={(r) => router.push(requestPath(r.ref_no))}
            empty={
              <EmptyState title={T.requests.emptyQueueTitle}>{filtered ? T.requests.emptyFilteredText : T.requests.emptyQueueText}</EmptyState>
            }
            columns={columns}
          />
          <Pagination
            offset={(list.data.page - 1) * PAGE_SIZE}
            limit={PAGE_SIZE}
            total={list.data.total}
            onChange={(offset) => write({ ...params, page: String(Math.floor(offset / PAGE_SIZE) + 1) })}
          />
        </Updating>
      ) : null}
    </section>
  );
}
