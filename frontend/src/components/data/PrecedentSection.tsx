"use client";

/**
 * The Precedent Notes section of Data Collection → Overview (design precedent-notes-portal, decision 18), after AI
 * Summaries (`#precedent-notes`), for the readers of data health only (`HEALTH_READERS`, the guard of `GET
 * /admin/data-health`). It reads the `precedent_notes` block of the one `["data-health"]` query the other sections share,
 * polls with it, and reads it again on Refresh. Counts only: no button starts or stops anything (that is `aslms
 * precedent-notes`). A part that took too long says "Not Known Right Now", never 0.
 */
import { useQuery } from "@tanstack/react-query";

import { Badge, Button, EmptyState, ErrorBanner, KvList, Loading } from "@/components/ui";
import { api } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { DataHealth, PrecedentNotesHealth } from "@/lib/api/types";
import { canAny } from "@/lib/can";
import { POLL } from "@/lib/dataCollection";
import { labelFor } from "@/lib/displayLabels";
import { formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { stateWords, stopWords } from "@/lib/precedent";
import { HEALTH_READERS } from "@/lib/routes";

import ds from "./data.module.css";
import { HEALTH_KEY } from "./ResearchIndexSection";

const M = T.dc.precedent;
const R = T.dc.research;

const UNREAD = { code: "precedent_unread" };
const UNREAD_TEXT = { precedent_unread: () => M.unread };
const VERSION_STATES = ["queued", "searching", "writing", "written", "no_match", "failed"] as const;
const ENTRY_STATES = ["written", "withheld", "not_relevant", "failed", "stale"] as const;

function count(value: number | null | undefined, late: boolean): string {
  return late || value === null || value === undefined ? R.notKnownNow : formatNumber(value);
}

/** The block itself, drawn from `precedent_notes`. */
export function PrecedentBody({ h }: { h: PrecedentNotesHealth }) {
  const timed = new Set(h.timed_out ?? []);
  const queueLate = timed.has("queue");
  const recentLate = timed.has("recent");
  const cutLate = timed.has("cut_short");
  const mediansLate = timed.has("medians");
  const entriesLate = timed.has("entries");
  const versions = h.versions_7d ?? null;
  const entries = h.entries_7d ?? null;
  const cut = Object.entries(h.cut_short_7d ?? {}).filter(([, n]) => n > 0);
  const median =
    mediansLate || h.median_seconds === undefined
      ? R.notKnownNow
      : h.median_seconds === null
        ? M.noneWritten
        : M.seconds(formatNumber(Math.round(h.median_seconds)));
  const medianEntries =
    mediansLate || h.median_entries === undefined
      ? R.notKnownNow
      : h.median_entries === null
        ? M.noneWritten
        : formatNumber(Math.round(h.median_entries * 10) / 10);
  return (
    <div className="stack" data-ui="precedent-health">
      <div className={ds.researchStatus}>
        <span>
          {M.title} <Badge tone={h.enabled ? "success" : undefined}>{h.enabled ? R.on : R.off}</Badge>
        </span>
      </div>
      {!h.enabled ? <p className={ds.line}>{M.switchedOff}</p> : null}
      <KvList
        items={[
          [M.waiting, count(h.queued, queueLate)],
          [M.beingWritten, count(h.writing, queueLate)],
        ]}
      />
      <div>
        <h3>{M.recentTitle}</h3>
        <h4>{M.versionsTitle}</h4>
        <KvList items={VERSION_STATES.map((st) => [stateWords(st), count(versions?.[st] ?? (versions ? 0 : null), recentLate)] as [string, string])} />
      </div>
      <div>
        <h4>{M.stoppedTitle}</h4>
        {cutLate || h.cut_short_7d === null || h.cut_short_7d === undefined ? (
          <p className={ds.line}>{R.notKnownNow}</p>
        ) : cut.length === 0 ? (
          <EmptyState compact>{M.noneStopped}</EmptyState>
        ) : (
          <ul className={ds.line}>
            {cut.map(([reason, n]) => (
              <li key={reason}>{M.stoppedLine(n, stopWords(reason))}</li>
            ))}
          </ul>
        )}
      </div>
      <KvList
        items={[
          [M.median, median],
          [M.medianEntries, medianEntries],
        ]}
      />
      <div>
        <h4>{M.entriesTitle}</h4>
        <KvList
          items={ENTRY_STATES.map((st) => [labelFor(M.entries, st), count(entries?.[st] ?? (entries ? 0 : null), entriesLate)] as [string, string])}
        />
      </div>
      {timed.size > 0 ? <p className={ds.line}>{R.timedOut}</p> : null}
    </div>
  );
}

/** The section on the Overview (decision 18): hidden without a health-reader function. */
export function PrecedentSection() {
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
  const block = health.data?.precedent_notes ?? null;
  return (
    <section className={ds.panel} id="precedent-notes" aria-labelledby="dc-precedent-notes">
      <div className="stack">
        <div className={ds.panelHead}>
          <h2 id="dc-precedent-notes">{M.title}</h2>
          <Button variant="secondary" onClick={() => void health.refetch()}>
            {T.dc.refresh}
          </Button>
        </div>
        {health.isPending ? <Loading lines={4} /> : null}
        {health.error ? <ErrorBanner error={health.error} onRetry={() => void health.refetch()} /> : null}
        {health.data && !block ? <ErrorBanner error={UNREAD} messages={UNREAD_TEXT} onRetry={() => void health.refetch()} /> : null}
        {block ? <PrecedentBody h={block} /> : null}
      </div>
    </section>
  );
}
