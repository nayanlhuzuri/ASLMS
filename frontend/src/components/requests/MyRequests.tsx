"use client";

/**
 * My Requests (`/requests`, design general-requests, decision 25): the requester's own requests by login, whatever their
 * offices now, in the tabs Open, Resolved and All (`?tab=`), newest first; each row with its status in words, its
 * level, the waiting time and the last step; Raise a Request as the page's one primary. The Super Administrator has no
 * higher level (decision 3), so the page tells them where their queue is instead.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  Button,
  buttonClass,
  DataTable,
  EmptyState,
  ErrorBanner,
  isUpdating,
  Loading,
  Notice,
  PageHeader,
  Pagination,
  Tabs,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { REQUESTS_KEY, useMe, useMyRequestCounts } from "@/lib/api/hooks";
import type { GeneralRequestItem, GeneralRequestList } from "@/lib/api/types";
import { isSuperAdmin } from "@/lib/can";
import { labelFor, serverLabel } from "@/lib/displayLabels";
import { formatDate, formatDateTime } from "@/lib/format";
import { T } from "@/lib/messages";
import { queryString } from "@/lib/params";
import { MINE_TABS, requestPath, waitingWords, type MineTab } from "@/lib/requests";

import { RequestCell, RequestStatus } from "./common";
import { RaiseDialog } from "./RaiseDialog";

export const PAGE_SIZE = 25;

const EMPTY: Record<MineTab, { title: string; text: string }> = {
  open: { title: T.requests.emptyOpenTitle, text: T.requests.emptyOpenText },
  resolved: { title: T.requests.emptyResolvedTitle, text: T.requests.emptyResolvedText },
  all: { title: T.requests.emptyAllTitle, text: T.requests.emptyAllText },
};

/** The last step in one line: what, when, by whom. */
export function lastStepText(item: GeneralRequestItem): string | null {
  const step = item.last_step;
  if (!step) return null;
  return T.requests.lastStepLine(serverLabel(step.kind_label), formatDateTime(step.at), step.actor_name);
}

export function MyRequests({ tab, page = 1 }: { tab: MineTab; page?: number }) {
  const me = useMe();
  const router = useRouter();
  const [raising, setRaising] = useState(false);
  const superAdmin = isSuperAdmin(me.data);
  const counts = useMyRequestCounts(!!me.data && !superAdmin);
  const status = MINE_TABS.find((t) => t.key === tab)?.status ?? "open";
  const list = useQuery({
    queryKey: [...REQUESTS_KEY, "mine", tab, page],
    placeholderData: keepPreviousData,
    queryFn: () => api<GeneralRequestList>("/requests/mine", { query: { status, page, page_size: PAGE_SIZE } }),
    enabled: !!me.data && !superAdmin,
  });

  if (me.isPending) return <Loading />;
  if (superAdmin) {
    return (
      <div className="stack">
        <PageHeader title={T.requests.title} />
        <Notice>{T.requests.superAdminNotice}</Notice>
        <div>
          <Link href="/admin/requests" className={buttonClass("secondary")}>
            {T.requests.openQueueButton}
          </Link>
        </div>
      </div>
    );
  }

  const go = (next: { tab?: MineTab; page?: number }) => {
    const t = next.tab ?? tab;
    const p = next.page ?? 1;
    router.replace("/requests" + queryString({ tab: t === "open" ? undefined : t, page: p > 1 ? String(p) : undefined }));
  };
  const waitingClose = counts.data?.resolved_waiting ?? 0;

  return (
    <div className="stack">
      <PageHeader
        title={T.requests.title}
        subtitle={T.requests.subtitle}
        primary={<Button onClick={() => setRaising(true)}>{T.requests.raiseButton}</Button>}
      />
      <Tabs
        label={T.requests.tabs}
        items={MINE_TABS.map((t) => ({
          href: "/requests" + queryString({ tab: t.key === "open" ? undefined : t.key }),
          label: labelFor(T.requests.tabLabels, t.key),
          active: t.key === tab,
          count: t.key === "open" ? counts.data?.open : t.key === "resolved" ? counts.data?.resolved_waiting : undefined,
        }))}
      />
      {waitingClose > 0 && tab !== "resolved" ? (
        <Notice tone="warning">
          {T.requests.resolvedWaitingNotice(waitingClose)} <Link href="/requests?tab=resolved">{T.requests.tabLabels.resolved}</Link>
        </Notice>
      ) : null}
      {list.isPending ? <Loading /> : null}
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          <DataTable
            caption={T.requests.listCaption}
            rows={list.data.items}
            rowKey={(r) => r.ref_no}
            rowLabel={(r) => r.subject}
            onRowClick={(r) => router.push(requestPath(r.ref_no))}
            empty={<EmptyState title={EMPTY[tab].title}>{EMPTY[tab].text}</EmptyState>}
            columns={[
              { key: "request", header: T.requests.requestCol, primary: true, cell: (r) => <RequestCell item={r} /> },
              { key: "status", header: T.requests.statusCol, cell: (r) => <RequestStatus item={r} /> },
              { key: "waiting", header: T.requests.waitingCol, cell: (r) => waitingWords(r.waiting_days) },
              { key: "last", header: T.requests.lastStepCol, cell: (r) => lastStepText(r) },
              { key: "raised", header: T.requests.raisedCol, cell: (r) => formatDate(r.created_at) },
            ]}
          />
          <Pagination
            offset={(list.data.page - 1) * PAGE_SIZE}
            limit={PAGE_SIZE}
            total={list.data.total}
            onChange={(offset) => go({ page: Math.floor(offset / PAGE_SIZE) + 1 })}
          />
        </Updating>
      ) : null}
      <RaiseDialog open={raising} onClose={() => setRaising(false)} />
    </div>
  );
}
