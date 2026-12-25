"use client";

/**
 * System Health's Court Calls section (design data-collection-redesign, decision 3), shown with `admin.service_health`
 * and a health-reader function (`showsCourtCalls`), because its data comes from the court-health endpoints with their
 * own guards: the recent quota resets (`GET /admin/napix/health`), the e-mail waiting and failed (`GET
 * /admin/data-health`) and today's court call log (`GET /admin/napix/calls`, with More) in its own scrolling box. The
 * person who caused a call is shown only where the API returns it (the court operators). No call is made to the court.
 * The log filters by Court Service (`api`) and Failed Only (`ok=false`) and reads Newest or Oldest First (`dir`), all
 * existing parameters of the call log (design list-search, decisions 24 and 34).
 */
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import {
  Button,
  Card,
  CheckField,
  DataTable,
  EmptyState,
  ErrorBanner,
  isUpdating,
  KvList,
  ListSort,
  ListToolbar,
  Loading,
  OrderLine,
  ScrollBox,
  SelectField,
  type SortOption,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import type { CallList, DataHealth, NapixHealth } from "@/lib/api/types";
import { courtServiceName, courtServiceOptions, familyWords } from "@/lib/dataCollection";
import { formatDateTime, formatNumber, formatTime } from "@/lib/format";
import { T } from "@/lib/messages";
import type { SortState } from "@/lib/sort";

import s from "./system.module.css";

const LIMIT = 50;
type Call = CallList["items"][number];

/** The query keys shared with Data Collection's readers (the frame re-reads them on Check Again). */
export const MAIL_KEY = ["data-health"] as const;
export const NAPIX_HEALTH_KEY = ["data-health", "napix"] as const;

export function CourtCalls() {
  const napix = useQuery({ queryKey: NAPIX_HEALTH_KEY, queryFn: () => api<NapixHealth>("/admin/napix/health") });
  const snapshot = useQuery({ queryKey: MAIL_KEY, queryFn: () => api<DataHealth>("/admin/data-health") });
  // design system-health-tabs, decision 6: on its own tab the section does not repeat the tab's name as a heading
  return (
    <section className="stack" id="calls" aria-label={T.system.callsTitle}>
      <p className="muted">{T.system.callsIntro}</p>
      <div className={s.callsGrid}>
        <Card title={T.system.resetsTitle}>
          <ErrorBanner error={napix.error} onRetry={() => void napix.refetch()} />
          {napix.isPending ? <Loading lines={2} /> : null}
          {napix.data ? (
            <DataTable
              caption={T.system.resetsTitle}
              rows={napix.data.window.recent_resets}
              rowKey={(r) => r.observed_at}
              empty={<EmptyState>{T.system.resetsNone}</EmptyState>}
              columns={[
                { key: "time", header: T.system.resetCols.time, primary: true, cell: (r) => formatTime(r.observed_at) },
                { key: "before", header: T.system.resetCols.before, align: "right", cell: (r) => formatNumber(r.previous_remaining) },
                { key: "after", header: T.system.resetCols.after, align: "right", cell: (r) => formatNumber(r.remaining) },
                {
                  key: "timing",
                  header: T.system.resetCols.timing,
                  cell: (r) => (r.precise ? T.system.timing.exact : T.system.timing.estimated),
                },
              ]}
            />
          ) : null}
        </Card>
        <Card title={T.system.mailTitle}>
          <ErrorBanner error={snapshot.error} onRetry={() => void snapshot.refetch()} />
          {snapshot.isPending ? <Loading lines={2} /> : null}
          {snapshot.data ? (
            <KvList
              items={[
                [T.system.mailWaiting, formatNumber(snapshot.data.mail.email_queued)],
                [T.system.mailFailed, formatNumber(snapshot.data.mail.email_failed)],
              ]}
            />
          ) : null}
        </Card>
      </div>
      <CallLog />
    </section>
  );
}

const LC = T.list.admin.calls;
// Newest First is the default, so the first click on When asks for Oldest First (as on the Audit Log)
const CALL_SORTS: SortOption[] = [{ key: "when", label: T.system.callCols.when, type: "date", firstDir: "asc", labels: LC.whenLabels }];

function CallLog() {
  const [service, setService] = useState("");
  const [failedOnly, setFailedOnly] = useState(false);
  const [sort, setSort] = useState<SortState | null>(null);
  const [stacked, setStacked] = useState(false);
  const dir = sort?.dir;
  const calls = useInfiniteQuery({
    queryKey: ["system-health", "calls", service, failedOnly, dir],
    placeholderData: keepPreviousData,
    queryFn: ({ pageParam }) =>
      api<CallList>("/admin/napix/calls", {
        query: { cursor: pageParam, limit: LIMIT, api: service || undefined, ok: failedOnly ? "false" : undefined, dir },
      }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const items = calls.data?.pages.flatMap((p) => p.items) ?? [];
  const showPeople = items.some((c) => c.user_name);
  const filtered = service !== "" || failedOnly;
  return (
    <Card title={T.system.callLogTitle}>
      <div className="stack">
        <ListToolbar
          label={T.system.callLogTitle}
          sort={stacked ? <ListSort options={CALL_SORTS} sort={sort} onSort={setSort} defaultLabel={LC.defaultOrder} /> : null}
          order={<OrderLine options={CALL_SORTS} sort={sort} defaultLabel={LC.defaultOrder} onReset={() => setSort(null)} />}
        >
          <SelectField
            label={LC.serviceLabel}
            options={courtServiceOptions()}
            placeholder={LC.anyService}
            value={service}
            onChange={(e) => setService(e.target.value)}
          />
          {/* the checkbox alignment rule (design portal-ui-polish-2, decision 26): on the box line, not the label line */}
          <CheckField inline label={LC.failedOnly} checked={failedOnly} onChange={(e) => setFailedOnly(e.target.checked)} />
        </ListToolbar>
        <ErrorBanner error={calls.error} onRetry={() => void calls.refetch()} />
        {calls.isPending ? <Loading /> : null}
        {calls.data ? (
          items.length === 0 ? (
            <EmptyState>{filtered ? LC.noMatches : T.system.callLogNone}</EmptyState>
          ) : (
            <Updating active={isUpdating(calls)}>
              <ScrollBox label={T.system.callLogTitle}>
                <DataTable
                  caption={T.system.callLogTitle}
                  sort={sort}
                  onSort={setSort}
                  defaultSort={{ key: "when", dir: "desc" }}
                  onStackedChange={setStacked}
                  rows={items}
                  rowKey={(c) => c.id}
                  columns={[
                    {
                      key: "when",
                      header: T.system.callCols.when,
                      cell: (c) => formatDateTime(c.called_at),
                      sort: { type: "date", firstDir: "asc", labels: LC.whenLabels },
                    },
                    {
                      key: "service",
                      header: T.system.callCols.service,
                      primary: true,
                      cell: (c) => <span title={c.api}>{courtServiceName(c.api)}</span>,
                    },
                    {
                      key: "lane",
                      header: T.system.callCols.kindOfWork,
                      cell: (c) => T.dc.lanes[c.lane ?? "outside_queue"] ?? c.lane,
                    },
                    { key: "result", header: T.system.callCols.result, cell: (c) => resultWords(c) },
                    {
                      key: "left",
                      header: T.system.callCols.left,
                      align: "right",
                      cell: (c) =>
                        c.rate_limit_remaining === null || c.rate_limit_remaining === undefined
                          ? "—"
                          : formatNumber(c.rate_limit_remaining),
                    },
                    ...(showPeople ? [{ key: "person", header: T.system.callCols.person, cell: (c: Call) => c.user_name ?? "—" }] : []),
                  ]}
                />
              </ScrollBox>
            </Updating>
          )
        ) : null}
        {calls.hasNextPage ? (
          <div>
            <Button variant="secondary" busy={calls.isFetchingNextPage} onClick={() => void calls.fetchNextPage()}>
              {T.system.more}
            </Button>
          </div>
        ) : null}
      </div>
    </Card>
  );
}

function resultWords(c: Call): string {
  if (c.ok) return T.system.callResult.ok;
  return T.system.callFailed(familyWords(c.error_family ?? (c.http_status ? `HTTP ${c.http_status}` : null)));
}
