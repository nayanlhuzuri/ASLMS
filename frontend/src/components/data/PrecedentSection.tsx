"use client";

/**
 * The Precedent Notes section of Data Collection → Overview (design precedent-notes-portal, decision 18), after AI
 * Summaries (`#precedent-notes`), for the readers of data health only (`HEALTH_READERS`, the guard of `GET
 * /admin/data-health`). It reads the `precedent_notes` block of the one `["data-health"]` query the other sections share,
 * polls with it, and reads it again on Refresh. Counts only: no button starts or stops anything (that is `aslms
 * precedent-notes`). A part that took too long says "Not Known Right Now", never 0.
 */
import { Badge, EmptyState, KvList } from "@/components/ui";
import type { PrecedentNotesHealth } from "@/lib/api/types";
import { labelFor } from "@/lib/displayLabels";
import { formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { stateWords, stopWords } from "@/lib/precedent";

import ds from "./data.module.css";

const M = T.dc.precedent;
const R = T.dc.research;

const VERSION_STATES = ["queued", "searching", "writing", "written", "no_match", "failed"] as const;
const ENTRY_STATES = ["written", "withheld", "not_relevant", "failed", "stale"] as const;

function count(value: number | null | undefined, late: boolean): string {
  return late || value === null || value === undefined ? R.notKnownNow : formatNumber(value);
}

/** The block itself, drawn from `precedent_notes`. With `details` (the AI and Search card's Show Details, design
 * system-health-tabs, decision 25) the status line, shown on the card itself, is left out. */
export function PrecedentBody({ h, details = false }: { h: PrecedentNotesHealth; details?: boolean }) {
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
      {details ? null : (
        <div className={ds.researchStatus}>
          <span>
            {M.title} <Badge tone={h.enabled ? "success" : undefined}>{h.enabled ? R.on : R.off}</Badge>
          </span>
        </div>
      )}
      {!h.enabled && !details ? <p className={ds.line}>{M.switchedOff}</p> : null}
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
