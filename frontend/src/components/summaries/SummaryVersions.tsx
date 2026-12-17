"use client";

/**
 * The versions history of an AI summary (design similar-and-summaries-portal, decision 8): the kit `Modal` "Versions of
 * This AI Summary" with a `DataTable` (Version with Current, Written, Why Written in words, Orders Read, Sentences
 * Removed with Withheld, Model in mono, and Read), read when the modal opens (`GET …/summary/versions`). Read on the
 * case's summary goes to the tab's `?version=` (the caller's `onRead`); on an order's summary the version is shown
 * inside the modal under the table, because the Orders tab's address belongs to its list (decision 9).
 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Badge, Button, DataTable, EmptyState, ErrorBanner, Loading, Modal, type Column } from "@/components/ui";
import { api } from "@/lib/api/client";
import type { AiSummaryVersion, AiSummaryVersionBrief, AiSummaryVersionList } from "@/lib/api/types";
import { labelFor } from "@/lib/displayLabels";
import { formatDateTime } from "@/lib/format";
import { T } from "@/lib/messages";
import { removedTotal, type Subject } from "@/lib/summaries";

import { VersionBody } from "./SummaryBlock";
import s from "./summaries.module.css";

const S = T.summaries;

/** The modal's table (shared with the tests). */
export function versionColumns(onRead: (row: AiSummaryVersionBrief) => void): Column<AiSummaryVersionBrief>[] {
  return [
    {
      key: "version",
      header: S.cols.version,
      primary: true,
      rowHeader: true,
      cell: (r) => (
        <span>
          {S.versionN(r.version)} {r.current ? <Badge tone="success">{S.currentBadge}</Badge> : null}
        </span>
      ),
    },
    { key: "written", header: S.cols.written, cell: (r) => formatDateTime(r.written_at) },
    { key: "why", header: S.cols.why, cell: (r) => labelFor(S.triggers, r.trigger) },
    { key: "orders", header: S.cols.orders, cell: (r) => S.ordersRead(r.orders_given, r.orders_total) },
    {
      key: "removed",
      header: S.cols.removed,
      cell: (r) => {
        const n = removedTotal(r.checks);
        return (
          <span>
            {n > 0 ? n : S.noneRemoved} {r.outcome === "withheld" ? <Badge>{S.withheldBadge}</Badge> : null}
          </span>
        );
      },
    },
    { key: "model", header: S.cols.model, cell: (r) => <code className="mono">{r.model}</code> },
    {
      key: "read",
      header: <span className="visually-hidden">{S.cols.read}</span>,
      label: S.cols.read,
      actions: true,
      cell: (r) => (
        <Button variant="ghost" size="sm" aria-label={S.readVersion(r.version)} onClick={() => onRead(r)}>
          {S.read}
        </Button>
      ),
    },
  ];
}

function OrderVersion({ base, caseRef, id }: { base: string; caseRef: string; id: string }) {
  const q = useQuery({
    queryKey: ["summaries", base, "version", id],
    queryFn: () => api<AiSummaryVersion>(`${base}/versions/${encodeURIComponent(id)}`),
    retry: false,
  });
  if (q.isPending) return <Loading lines={2} />;
  if (q.error || !q.data) return <ErrorBanner error={q.error} onRetry={() => void q.refetch()} />;
  return (
    <section className={s.modalRead} aria-label={S.versionN(q.data.version)} data-ui="summary-version-read">
      <h3>{S.versionN(q.data.version)}</h3>
      <VersionBody version={q.data} subject="order" caseRef={caseRef} base={base} level={4} />
    </section>
  );
}

export function SummaryVersions({
  open,
  onClose,
  base,
  caseRef,
  subject,
  onRead,
}: {
  open: boolean;
  onClose: () => void;
  /** the summary's API path */
  base: string;
  caseRef: string;
  subject: Subject;
  /** the case summary's Read: the tab's `?version=` */
  onRead?: (id: string) => void;
}) {
  const [reading, setReading] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["summaries", base, "versions"],
    queryFn: () => api<AiSummaryVersionList>(`${base}/versions`),
    enabled: open,
    retry: false,
  });
  const read = (r: AiSummaryVersionBrief) => {
    if (subject === "case" && onRead) {
      onClose();
      onRead(r.id);
    } else setReading(r.id);
  };
  return (
    <Modal
      open={open}
      title={S.versionsTitle}
      onClose={() => {
        setReading(null);
        onClose();
      }}
    >
      {list.isPending ? <Loading lines={3} /> : null}
      <ErrorBanner error={list.error} onRetry={() => void list.refetch()} />
      {list.data ? (
        <DataTable
          caption={S.versionsCaption}
          rows={list.data.items}
          rowKey={(r) => r.id}
          columns={versionColumns(read)}
          empty={<EmptyState compact>{S.noVersions}</EmptyState>}
        />
      ) : null}
      {subject === "order" && reading ? <OrderVersion base={base} caseRef={caseRef} id={reading} /> : null}
    </Modal>
  );
}
