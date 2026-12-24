"use client";

/**
 * Data Collection → AI and Search (design system-health-tabs, decisions 23 to 30), for the readers of data health
 * (`HEALTH_READERS`, the guard of `GET /admin/data-health` and of the four lists). Read only: nothing here starts,
 * retries, rewrites or rebuilds (the CLI does, runbooks 28, 32 and 33).
 *
 * - Three compact cards (Research Index, AI Summaries, Precedent Notes) in a grid that is a size container: the status
 *   line, three `Kpi compact` tiles, the bar inside the card, and Show Details with what the Overview sections showed.
 *   A part in `timed_out` reads "Not Known Right Now", never 0. A switched-off feature is its title, the Off badge and
 *   one line, with no tiles, no details and none of its lists.
 * - The four lists below (Latest AI Summaries, Summaries Not Written, Latest Precedent Notes, Research Index: Chunks
 *   Not Yet Indexed), 20 rows and More, each read with the snapshot on open, on Refresh and every 120 s. A list that
 *   answers 503 `search_timeout` says "Not Known Right Now" with Try Again; the rest of the tab stays. The server names
 *   only the cases the caller may open; when a list's rows differ from the snapshot's system-wide figure a muted line
 *   says so. A precedent note's row is its version's own record: no issue, no officer, no link.
 * - The old Overview anchors (`#research-index`, `#ai-summaries`, `#precedent-notes`) are replaced by this tab's, and
 *   the tab scrolls to the anchor once drawn.
 */
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import {
  Badge,
  Button,
  Collapsible,
  DataTable,
  EmptyState,
  ErrorBanner,
  Kpi,
  Loading,
  ProgressBar,
  ScrollBox,
  SegmentedSwitch,
  TabToolbar,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type {
  AiSummaryFailure,
  AiSummaryRow,
  DataHealth,
  PrecedentNotesHealth,
  PrecedentVersionRow,
  ResearchIndexStatus,
  SummariesHealth,
  UnindexedChunk,
} from "@/lib/api/types";
import { canAny } from "@/lib/can";
import { POLL } from "@/lib/dataCollection";
import { labelFor } from "@/lib/displayLabels";
import { formatDate, formatDateTime, formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { stateWords, stopWords } from "@/lib/precedent";
import { casePath } from "@/lib/refs";
import { HEALTH_READERS } from "@/lib/routes";

import ds from "./data.module.css";
import { PrecedentBody } from "./PrecedentSection";
import { HEALTH_KEY, READINESS_TONE, READY_COVERAGE, ResearchIndexBody, pct } from "./ResearchIndexSection";
import { SummariesBody, WriterBadge } from "./SummariesSection";

const A = T.dc.ai;
const R = T.dc.research;
export const AI_KEY = ["ai-search"] as const;
const LIMIT = 20;
const TIMEOUT_TEXT = { search_timeout: () => A.notKnown };
/** A block the server could not read (`null`): said in words, with Try Again. */
const UNREAD_TEXT = {
  research_unread: () => R.unread,
  summaries_unread: () => T.dc.summaries.unread,
  precedent_unread: () => T.dc.precedent.unread,
};

/** A figure, or null (the tile then shows "—" and its sub line says why) when the part timed out or is missing. */
function known(value: number | null | undefined, late: boolean): number | null {
  return late || value === null || value === undefined ? null : value;
}

// ------------------------------------------------------------------------------------------------ the tab

export function AiSearch() {
  const me = useMe();
  const reader = canAny(me.data, HEALTH_READERS);
  const qc = useQueryClient();
  const health = useQuery({
    queryKey: HEALTH_KEY,
    queryFn: () => api<DataHealth>("/admin/data-health"),
    enabled: reader,
    refetchInterval: POLL.months,
    refetchIntervalInBackground: false,
  });
  const [refreshing, setRefreshing] = useState(false);
  const drawn = !!health.data;

  // decision 24: scroll to the anchor once the cards are drawn
  useEffect(() => {
    if (!drawn || typeof window === "undefined" || !window.location.hash) return;
    document.getElementById(window.location.hash.slice(1))?.scrollIntoView?.({ block: "start" });
  }, [drawn]);

  if (me.isPending) return <Loading />;
  if (!reader) return <EmptyState>{T.notFoundText}</EmptyState>;

  async function refresh() {
    setRefreshing(true);
    try {
      await Promise.allSettled([health.refetch(), qc.refetchQueries({ queryKey: AI_KEY, type: "active" })]);
    } finally {
      setRefreshing(false);
    }
  }

  const data = health.data;
  const research = data?.research_index ?? null;
  const summaries = data?.summaries ?? null;
  const precedent = data?.precedent_notes ?? null;
  return (
    <div className="stack">
      <TabToolbar updatedAt={health.dataUpdatedAt || null}>
        <Button variant="secondary" busy={refreshing} onClick={() => void refresh()}>
          {T.dc.refresh}
        </Button>
      </TabToolbar>
      <ErrorBanner error={health.error} retrySize="md" onRetry={() => void health.refetch()} />
      {health.isPending ? <Loading lines={6} /> : null}
      {data ? (
        <>
          {(["research_index", "summaries", "precedent_notes"] as const)
            .filter((key) => data[key] === null)
            .map((key) => (
              <ErrorBanner
                key={key}
                error={{ code: `${key === "research_index" ? "research" : key === "precedent_notes" ? "precedent" : key}_unread` }}
                messages={UNREAD_TEXT}
                retrySize="md"
                onRetry={() => void health.refetch()}
              />
            ))}
          <div className={ds.aiCards}>
            <div className={ds.aiGrid}>
              {research ? <ResearchCard r={research} /> : null}
              {summaries ? <SummariesCard h={summaries} asOf={data.as_of} /> : null}
              {precedent ? <PrecedentCard h={precedent} /> : null}
            </div>
          </div>
          <div className={ds.aiListsWrap}>
            <div className={ds.aiLists}>
              {summaries?.enabled ? <SummariesList /> : null}
              {summaries?.enabled ? <FailuresList systemWide={summaries.failures_open ?? null} /> : null}
              {precedent?.enabled ? <PrecedentList /> : null}
              {research?.enabled ? <ChunksList r={research} /> : null}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the cards

function AiCard({
  id,
  title,
  enabled,
  offLine,
  status,
  tiles,
  bar,
  details,
}: {
  id: string;
  title: string;
  enabled: boolean;
  offLine: string;
  status?: ReactNode;
  tiles?: ReactNode;
  bar?: ReactNode;
  details?: ReactNode;
}) {
  return (
    <section className={ds.aiCard} id={id} aria-labelledby={`${id}-title`} data-ui="ai-card" data-off={enabled ? undefined : ""}>
      <div className={ds.aiCardHead}>
        <h2 id={`${id}-title`}>{title}</h2>
        <Badge tone={enabled ? "success" : undefined}>{enabled ? R.on : R.off}</Badge>
      </div>
      {enabled ? (
        <>
          {status ? <div className={ds.researchStatus}>{status}</div> : null}
          {tiles ? (
            <div className={ds.aiTiles} role="group" aria-label={A.tilesLabel(title)}>
              {tiles}
            </div>
          ) : null}
          {bar}
          {details ? (
            <Collapsible summary={A.showDetails}>
              <div className={ds.aiDetails}>{details}</div>
            </Collapsible>
          ) : null}
        </>
      ) : (
        <p className={ds.line}>{offLine}</p>
      )}
    </section>
  );
}

function ResearchCard({ r }: { r: ResearchIndexStatus }) {
  const late = (r.timed_out ?? []).includes("counts");
  const chunks = r.chunks ?? null;
  const total = chunks?.total ?? 0;
  const live = r.vectors_live ?? 0;
  const coverage = r.coverage ?? (total > 0 ? live / total : 0);
  return (
    <AiCard
      id="research-index"
      title={R.title}
      enabled={r.enabled}
      offLine={A.offLines.research}
      status={
        <>
          <span>
            {R.model} <Badge tone={READINESS_TONE[r.readiness]}>{labelFor(R.readiness, r.readiness)}</Badge>
            {r.readiness === "held" ? <span className={ds.line}> {R.heldNote}</span> : null}
          </span>
          <span className={ds.researchKey}>
            {r.live_model_key ? <code className="mono">{r.live_model_key}</code> : <span>{R.notKnown}</span>}
          </span>
        </>
      }
      tiles={
        <>
          <Kpi compact label={A.tiles.indexed} value={known(r.vectors_live, late)} sub={late ? A.notKnown : undefined} />
          <Kpi compact label={A.tiles.waiting} value={known(r.waiting, late)} sub={late ? A.notKnown : undefined} />
          <Kpi compact label={A.tiles.refused} value={r.failures_open} tone={r.failures_open > 0 ? "warning" : undefined} />
        </>
      }
      bar={
        late || !chunks ? (
          <p className={ds.line}>{A.notKnown}</p>
        ) : (
          <ProgressBar
            label={R.coverage}
            max={Math.max(total, 1)}
            segments={[
              { tone: coverage >= READY_COVERAGE ? "done" : "active", value: live },
              { tone: "waiting", value: Math.max(0, r.waiting ?? total - live) },
            ]}
            text={R.coverageText(pct(coverage), formatNumber(r.waiting ?? Math.max(0, total - live)))}
          />
        )
      }
      details={<ResearchIndexBody r={r} details />}
    />
  );
}

function SummariesCard({ h, asOf }: { h: SummariesHealth; asOf: string | null | undefined }) {
  const timed = new Set(h.timed_out ?? []);
  const recentLate = timed.has("recent");
  const queueLate = timed.has("queue");
  const current = h.claimed_current ?? 0;
  const outOfDate = h.claimed_out_of_date ?? 0;
  const none = h.claimed_none ?? 0;
  return (
    <AiCard
      id="ai-summaries"
      title={T.dc.summaries.title}
      enabled={h.enabled}
      offLine={A.offLines.summaries}
      status={
        <span>
          {T.dc.summaries.writer} <WriterBadge heartbeat={h.last_heartbeat} asOf={asOf} />
        </span>
      }
      tiles={
        <>
          <Kpi compact label={A.tiles.written24} value={known(h.written_24h, recentLate)} sub={recentLate ? A.notKnown : undefined} />
          <Kpi compact label={A.tiles.withheld24} value={known(h.withheld_24h, recentLate)} sub={recentLate ? A.notKnown : undefined} />
          <Kpi
            compact
            label={A.tiles.notWritten}
            value={h.failures_open ?? null}
            tone={(h.failures_open ?? 0) > 0 ? "warning" : undefined}
          />
        </>
      }
      bar={
        queueLate ? (
          <p className={ds.line}>{A.notKnown}</p>
        ) : (
          <ProgressBar
            label={T.dc.summaries.claimedBar}
            max={Math.max(current + outOfDate + none, 1)}
            segments={[
              { tone: "done", value: current },
              { tone: "active", value: outOfDate },
              { tone: "waiting", value: none },
            ]}
            text={T.dc.summaries.claimedText(formatNumber(current), formatNumber(outOfDate), formatNumber(none))}
          />
        )
      }
      details={<SummariesBody h={h} asOf={asOf} details />}
    />
  );
}

function PrecedentCard({ h }: { h: PrecedentNotesHealth }) {
  const timed = new Set(h.timed_out ?? []);
  const queueLate = timed.has("queue");
  const recentLate = timed.has("recent");
  const versions = h.versions_7d ?? null;
  const tile = (key: "written" | "no_match" | "failed") => known(versions ? (versions[key] ?? 0) : null, recentLate);
  return (
    <AiCard
      id="precedent-notes"
      title={T.dc.precedent.title}
      enabled={h.enabled}
      offLine={A.offLines.precedent}
      status={<span>{queueLate ? A.notKnown : A.precedentStatus(h.queued ?? 0, h.writing ?? 0)}</span>}
      tiles={
        <>
          <Kpi compact label={A.tiles.written7} value={tile("written")} sub={recentLate ? A.notKnown : undefined} />
          <Kpi compact label={A.tiles.noMatch7} value={tile("no_match")} sub={recentLate ? A.notKnown : undefined} />
          <Kpi
            compact
            label={A.tiles.failed7}
            value={tile("failed")}
            sub={recentLate ? A.notKnown : undefined}
            tone={(tile("failed") ?? 0) > 0 ? "warning" : undefined}
          />
        </>
      }
      details={<PrecedentBody h={h} details />}
    />
  );
}

// ------------------------------------------------------------------------------------------------ the lists

interface Page<Row> {
  items: Row[];
  next_offset?: number | null;
  total?: number;
}

function usePaged<Row>(name: string, path: string, query: Record<string, string> = {}) {
  return useInfiniteQuery({
    queryKey: [...AI_KEY, name, query],
    queryFn: ({ pageParam }) => api<Page<Row>>(path, { query: { ...query, limit: LIMIT, offset: pageParam } }),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
    refetchInterval: POLL.months,
    refetchIntervalInBackground: false,
  });
}

function ListCard<Row>({
  id,
  title,
  list,
  empty,
  head,
  note,
  children,
}: {
  id: string;
  title: string;
  list: ReturnType<typeof usePaged<Row>>;
  empty: string;
  head?: ReactNode;
  note?: ReactNode;
  children: (rows: Row[]) => ReactNode;
}) {
  const rows = list.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <section className={ds.panel} aria-labelledby={id} data-ui="ai-list">
      <div className="stack">
        <div className={ds.panelHead}>
          <h2 id={id}>{title}</h2>
          {head}
        </div>
        {note}
        {list.error ? <ErrorBanner error={list.error} messages={TIMEOUT_TEXT} retrySize="md" onRetry={() => void list.refetch()} /> : null}
        {list.isPending ? <Loading lines={3} /> : null}
        {list.data && !list.error ? (
          rows.length === 0 ? (
            <EmptyState compact>{empty}</EmptyState>
          ) : (
            <>
              <ScrollBox label={title}>{children(rows)}</ScrollBox>
              {list.hasNextPage ? (
                <Button variant="secondary" busy={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
                  {A.more}
                </Button>
              ) : null}
            </>
          )
        ) : null}
      </div>
    </section>
  );
}

function CaseLink({ c, tab }: { c: AiSummaryRow["case"]; tab: string }) {
  return (
    <Link href={casePath(c.ref_no, tab)} className="cno">
      {c.case_no_text || c.ref_no}
    </Link>
  );
}

function what(subject: string, orderDate: string | null | undefined): string {
  return subject === "order" ? A.whatOrder(formatDate(orderDate)) : A.whatCase;
}

/** The Reason column of Latest AI Summaries (decision 26). */
export function summaryReason(row: Pick<AiSummaryRow, "outcome" | "withheld_reason" | "shortened">): string {
  if (row.outcome === "withheld") return A.withheldReasons[row.withheld_reason ?? ""] ?? A.withheldOther;
  return row.shortened > 0 ? A.shortened(row.shortened) : "—";
}

function SummariesList() {
  const list = usePaged<AiSummaryRow>("summaries", "/admin/data-health/ai/summaries");
  return (
    <ListCard id="ai-list-summaries" title={A.lists.summaries} list={list} empty={A.empty.summaries}>
      {(rows) => (
        <DataTable
          caption={A.lists.summaries}
          rows={rows}
          rowKey={(r) => r.id}
          columns={[
            { key: "when", header: A.cols.when, cell: (r) => formatDateTime(r.created_at) },
            {
              key: "case",
              header: A.cols.case,
              primary: true,
              cell: (r) => <CaseLink c={r.case} tab={r.subject === "order" ? "orders" : "summary"} />,
            },
            { key: "what", header: A.cols.what, cell: (r) => what(r.subject, r.order_date) },
            {
              key: "result",
              header: A.cols.result,
              cell: (r) => <Badge tone={r.outcome === "written" ? "success" : "warning"}>{labelFor(A.outcomes, r.outcome)}</Badge>,
            },
            { key: "reason", header: A.cols.reason, cell: (r) => summaryReason(r) },
            {
              key: "took",
              header: A.cols.took,
              align: "right",
              cell: (r) => (r.seconds === null || r.seconds === undefined ? "—" : A.seconds(formatNumber(r.seconds))),
            },
          ]}
        />
      )}
    </ListCard>
  );
}

function FailuresList({ systemWide }: { systemWide: number | null }) {
  const list = usePaged<AiSummaryFailure>("failures", "/admin/data-health/ai/summary-failures");
  const total = list.data?.pages[0]?.total;
  const differs = total !== undefined && systemWide !== null && total !== systemWide;
  return (
    <ListCard
      id="ai-list-failures"
      title={A.lists.failures}
      list={list}
      empty={A.empty.failures}
      head={total !== undefined ? <span className={ds.line}>{A.listCount(total)}</span> : null}
      note={differs ? <p className={ds.line}>{A.onlyVisible}</p> : null}
    >
      {(rows) => (
        <DataTable
          caption={A.lists.failures}
          rows={rows}
          rowKey={(r) => r.id}
          columns={[
            {
              key: "case",
              header: A.cols.case,
              primary: true,
              cell: (r) => <CaseLink c={r.case} tab={r.subject === "order" ? "orders" : "summary"} />,
            },
            { key: "what", header: A.cols.what, cell: (r) => what(r.subject, r.order_date) },
            { key: "reason", header: A.cols.reason, cell: (r) => A.failureFamilies[r.family ?? ""] ?? A.failureOther },
            { key: "attempts", header: A.cols.attempts, align: "right", cell: (r) => formatNumber(r.attempts) },
            { key: "last", header: A.cols.lastTried, cell: (r) => formatDateTime(r.last_seen) },
          ]}
        />
      )}
    </ListCard>
  );
}

function PrecedentList() {
  const list = usePaged<PrecedentVersionRow>("precedent", "/admin/data-health/ai/precedent-versions");
  return (
    <ListCard id="ai-list-precedent" title={A.lists.precedent} list={list} empty={A.empty.precedent}>
      {(rows) => (
        <DataTable
          caption={A.lists.precedent}
          rows={rows}
          rowKey={(r) => r.id}
          columns={[
            { key: "asked", header: A.cols.whenAsked, primary: true, cell: (r) => formatDateTime(r.queued_at) },
            { key: "state", header: A.cols.state, cell: (r) => stateWords(r.state) },
            { key: "orders", header: A.cols.ordersRead, align: "right", cell: (r) => A.ordersRead(r.orders_done, r.orders_planned ?? null) },
            { key: "entries", header: A.cols.entries, cell: (r) => A.entriesLine(r.entries.written ?? 0, r.entries.withheld ?? 0) },
            { key: "cut", header: A.cols.cutShort, cell: (r) => (r.cut_short ? stopWords(r.stop_reason) : A.notCut) },
            {
              key: "took",
              header: A.cols.took,
              align: "right",
              cell: (r) => (r.duration_ms === null || r.duration_ms === undefined ? "—" : A.seconds(formatNumber(Math.round(r.duration_ms / 1000)))),
            },
          ]}
        />
      )}
    </ListCard>
  );
}

const CHUNK_FILTERS = ["all", "waiting", "refused"] as const;

function ChunksList({ r }: { r: ResearchIndexStatus }) {
  const [state, setState] = useState<(typeof CHUNK_FILTERS)[number]>("all");
  const list = usePaged<UnindexedChunk>("chunks", "/admin/data-health/ai/research-unindexed", { state });
  const late = (r.timed_out ?? []).includes("counts");
  return (
    <ListCard
      id="ai-list-chunks"
      title={A.lists.chunks}
      list={list}
      empty={A.empty.chunks}
      head={
        <span className={ds.line}>
          {`${A.tiles.waiting}: ${late ? A.notKnown : formatNumber(r.waiting)} · ${A.tiles.refused}: ${formatNumber(r.failures_open)}`}
        </span>
      }
      note={
        <SegmentedSwitch
          label={A.chunkFilter}
          value={state}
          onChange={(v) => setState(v as (typeof CHUNK_FILTERS)[number])}
          options={CHUNK_FILTERS.map((f) => ({ value: f, label: labelFor(A.chunkFilters, f) }))}
        />
      }
    >
      {(rows) => (
        <DataTable
          caption={A.lists.chunks}
          rows={rows}
          rowKey={(c) => c.chunk_id}
          columns={[
            { key: "since", header: A.cols.since, cell: (c) => formatDateTime(c.created_at) },
            {
              key: "from",
              header: A.cols.from,
              primary: true,
              cell: (c) => (
                <span>
                  <CaseLink c={c.case} tab={c.kind === "order_body" ? "orders" : ""} />{" "}
                  <span className="muted">{c.kind === "order_body" ? A.orderOf(formatDate(c.order_date)) : A.caseSheet}</span>
                </span>
              ),
            },
            {
              key: "state",
              header: A.cols.state,
              cell: (c) =>
                c.state === "refused"
                  ? `${labelFor(A.chunkStates, c.state)}: ${A.refusedReasons[c.family ?? ""] ?? A.refusedOther}`
                  : labelFor(A.chunkStates, c.state),
            },
            { key: "attempts", header: A.cols.attempts, align: "right", cell: (c) => formatNumber(c.attempts) },
          ]}
        />
      )}
    </ListCard>
  );
}
