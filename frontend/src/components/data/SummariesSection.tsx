"use client";

/**
 * The AI Summaries section of Data Collection → Overview (design similar-and-summaries-portal, decision 21), after
 * Research Index (`#ai-summaries`), for the readers of data health only (`HEALTH_READERS`, the guard of `GET
 * /admin/data-health`). It reads the `summaries` block of the one `["data-health"]` query the Research Index section and
 * Recorded Problems share, polls with it every 120 s while the page is visible, and reads it again on Refresh.
 * Statistics only: no button starts, rewrites or stops writing (that is `aslms summaries`).
 *
 * The status line (AI Summaries On or Off; the Summary Writer's last heartbeat against the snapshot's `as_of`: ok under
 * 2 minutes, warn under 10, down after that, "Not Seen" when none), the claimed cases' bar and counts, the requests
 * waiting, the last 24 hours, the summaries not written with the link to Recorded Problems, the writer's last run and
 * the table's size. A part that took too long says "Not Known Right Now", never 0.
 */
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Badge, Button, ErrorBanner, KvList, Loading, ProgressBar } from "@/components/ui";
import { api } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { DataHealth, SummariesHealth } from "@/lib/api/types";
import { canAny } from "@/lib/can";
import { POLL } from "@/lib/dataCollection";
import { labelFor } from "@/lib/displayLabels";
import { formatBytes, formatDateTime, formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { HEALTH_READERS } from "@/lib/routes";
import { writerAge, writerTone } from "@/lib/summaries";

import ds from "./data.module.css";
import { HEALTH_KEY } from "./ResearchIndexSection";

const M = T.dc.summaries;
const R = T.dc.research;

const UNREAD = { code: "summaries_unread" };
const UNREAD_TEXT = { summaries_unread: () => M.unread };

function count(value: number | null | undefined, late: boolean): string {
  return late || value === null || value === undefined ? R.notKnownNow : formatNumber(value);
}

function RunLine({ run }: { run: SummariesHealth["last_run"] }) {
  if (!run) return <>{M.notYet}</>;
  const c = (run.counters ?? {}) as Record<string, unknown>;
  const n = (key: string) => formatNumber(Number(c[key] ?? 0));
  return (
    <>
      {formatDateTime(run.finished_at ?? run.started_at)} · {labelFor(T.dc.results, run.status)} ·{" "}
      {M.runCounts(n("written"), n("withheld"), n("yielded"), n("failed"))}
    </>
  );
}

/** The writer's badge (decision 21): the last heartbeat against the snapshot's time. */
export function WriterBadge({ heartbeat, asOf }: { heartbeat: string | null | undefined; asOf: string | null | undefined }) {
  const tone = writerTone(heartbeat, asOf);
  if (!heartbeat || !tone) return <Badge>{M.notSeen}</Badge>;
  return <Badge tone={tone}>{M.lastSeen(M.ago(writerAge(heartbeat, asOf)))}</Badge>;
}

/** The block itself, drawn from `summaries` and the snapshot's `as_of`. */
export function SummariesBody({ h, asOf }: { h: SummariesHealth; asOf: string | null | undefined }) {
  const timed = new Set(h.timed_out ?? []);
  const queueLate = timed.has("queue");
  const recentLate = timed.has("recent");
  const sizeLate = timed.has("size");
  const current = h.claimed_current ?? 0;
  const outOfDate = h.claimed_out_of_date ?? 0;
  const none = h.claimed_none ?? 0;
  const status = (
    <div className={ds.researchStatus}>
      <span>
        {M.title} <Badge tone={h.enabled ? "success" : undefined}>{h.enabled ? R.on : R.off}</Badge>
      </span>
      {h.enabled ? (
        <span>
          {M.writer} <WriterBadge heartbeat={h.last_heartbeat} asOf={asOf} />
        </span>
      ) : null}
    </div>
  );
  const claimed = (
    <div>
      <h3>{M.claimedTitle}</h3>
      {queueLate ? (
        <p data-ui="summaries-claimed-unknown">{R.notKnownNow}</p>
      ) : (
        <ProgressBar
          label={M.claimedBar}
          max={Math.max(current + outOfDate + none, 1)}
          segments={[
            { tone: "done", value: current },
            { tone: "active", value: outOfDate },
            { tone: "waiting", value: none },
          ]}
          text={M.claimedText(formatNumber(current), formatNumber(outOfDate), formatNumber(none))}
        />
      )}
      <KvList items={[[M.requestsWaiting, count(h.requests_waiting, queueLate)]]} />
    </div>
  );
  const late = queueLate || recentLate || sizeLate ? <p className={ds.line}>{R.timedOut}</p> : null;
  if (!h.enabled) {
    return (
      <div className="stack">
        {status}
        <p className={ds.line}>{M.switchedOff}</p>
        {claimed}
        {late}
      </div>
    );
  }
  const median =
    recentLate || h.median_seconds === undefined
      ? R.notKnownNow
      : h.median_seconds === null
        ? M.noneWritten
        : M.seconds(formatNumber(Math.round(h.median_seconds)));
  const failures = h.failures_open ?? 0;
  return (
    <div className="stack">
      {status}
      {claimed}
      <div>
        <h3>{M.recentTitle}</h3>
        <KvList
          items={[
            [M.written, count(h.written_24h, recentLate)],
            [M.withheld, count(h.withheld_24h, recentLate)],
            [M.median, median],
          ]}
        />
      </div>
      <div>
        <h3>{M.notWrittenTitle}</h3>
        <p className={ds.line}>{failures > 0 ? <Link href="/data/problems#failed">{M.failed(failures)}</Link> : M.noneFailed}</p>
      </div>
      <div>
        <h3>{M.runTitle}</h3>
        <p className={ds.line}>
          <RunLine run={h.last_run} />
        </p>
      </div>
      <div>
        <h3>{M.space}</h3>
        <KvList items={[[M.table, sizeLate || h.table_size === null || h.table_size === undefined ? R.notKnownNow : formatBytes(h.table_size)]]} />
      </div>
      {late}
    </div>
  );
}

/** The section on the Overview (decision 21): hidden without a health-reader function. */
export function SummariesSection() {
  const me = useMe();
  const reader = canAny(me.data, HEALTH_READERS);
  const health = useQuery({
    queryKey: HEALTH_KEY,
    queryFn: () => api<DataHealth>("/admin/data-health"),
    enabled: reader,
    refetchInterval: POLL.months,
    refetchIntervalInBackground: false,
  });
  if (!reader) return null;
  const block = health.data?.summaries ?? null;
  return (
    <section className={ds.panel} id="ai-summaries" aria-labelledby="dc-ai-summaries">
      <div className="stack">
        <div className={ds.panelHead}>
          <h2 id="dc-ai-summaries">{M.title}</h2>
          <Button variant="secondary" onClick={() => void health.refetch()}>
            {T.dc.refresh}
          </Button>
        </div>
        {health.isPending ? <Loading lines={4} /> : null}
        {health.error ? <ErrorBanner error={health.error} onRetry={() => void health.refetch()} /> : null}
        {health.data && !block ? <ErrorBanner error={UNREAD} messages={UNREAD_TEXT} onRetry={() => void health.refetch()} /> : null}
        {block ? <SummariesBody h={block} asOf={health.data?.as_of} /> : null}
      </div>
    </section>
  );
}
