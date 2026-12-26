"use client";

/**
 * The Timeline tab (design portal-cases, decisions 10 and 13): `/timeline` newest first with the API's label, time
 * and actor, and a short line for the common event types. The payload is never printed as raw JSON. Each row leads
 * with its date in the fixed date column (the alignment rule, design portal-ui-redesign, decision 15).
 *
 * Design list-search, round 4: a server search over each event's label and date only (never its details, which can
 * hold values the screen never shows); newest first is its only order.
 */
import { useQuery } from "@tanstack/react-query";

import {
  DateChip,
  EmptyState,
  ErrorBanner,
  isUpdating,
  keepPreviousWithin,
  ListRow,
  Loading,
  NoMatches,
  Pagination,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { caseKey, useLabels, useOfficeNames, useWorkflowCodes } from "@/lib/api/hooks";
import type { TimelineList } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { T } from "@/lib/messages";
import { apiCasePath } from "@/lib/refs";
import { PAGE } from "@/lib/params";
import { timelineDetail, type TimelineLabels } from "@/lib/timeline";
import { serverLabel } from "@/lib/displayLabels";
import { useKeyedOffset } from "@/lib/useKeyedOffset";
import { useListState } from "@/lib/useListState";

import s from "./case.module.css";
import { TabToolbar, tabQuery } from "./TabSearch";

function toMap(list: { code: string; label: string }[] | undefined): Record<string, string> {
  return Object.fromEntries((list ?? []).map((x) => [x.code, x.label]));
}

/** The labels the timeline's short lines use (shared with the Overview's Recent activity). */
export function useTimelineLabels(): TimelineLabels {
  const codes = useWorkflowCodes();
  const refLabels = useLabels();
  const offices = useOfficeNames();
  return {
    reasons: toMap(codes.data?.custody_reasons),
    actions: toMap(codes.data?.pending_actions),
    kinds: toMap(codes.data?.note_kinds),
    stages: toMap(codes.data?.stages),
    alertKinds: toMap(refLabels.data?.alert_kinds),
    offices: offices.data,
  };
}

export function Timeline({ caseRef }: { caseRef: string }) {
  const search = useListState({ mode: "local" });
  const query = tabQuery(search);
  const [offset, setOffset] = useKeyedOffset(query.q ?? "");
  const labels = useTimelineLabels();
  const list = useQuery({
    queryKey: [...caseKey(caseRef), "timeline", offset, query],
    placeholderData: keepPreviousWithin(caseKey(caseRef), 2),
    queryFn: () => api<TimelineList>(`${apiCasePath(caseRef)}/timeline`, { query: { limit: PAGE, offset, ...query } }),
  });
  return (
    <div className="stack">
      {list.data ? (
        <TabToolbar
          state={search}
          words={T.list.casePage.timeline}
          total={list.data.total}
          totalAll={list.data.total_all}
          busy={list.isFetching}
          label={T.case.timeline}
        />
      ) : null}
      {list.isPending ? <Loading /> : null}
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          {query.q && list.data.items.length === 0 ? (
            <NoMatches q={query.q} onClear={search.clear} />
          ) : list.data.items.length === 0 ? (
            <EmptyState title={T.case.noTimelineTitle}>{T.case.noTimeline}</EmptyState>
          ) : (
            <>
              <ol className={s.plainList} aria-label={T.case.timeline}>
                {list.data.items.map((e, i) => {
                  const detail = timelineDetail(e.type, e.payload, labels);
                  return (
                    <ListRow key={`${e.occurred_at}-${i}`} as="li" lead={<DateChip date={e.occurred_at} />}>
                      <div className={s.noteHead}>
                        <strong>{serverLabel(e.label)}</strong>
                        <span className="muted">{formatDateTime(e.occurred_at)}</span>
                        {e.actor_name ? <span>{e.actor_name}</span> : null}
                      </div>
                      {detail ? <div>{detail}</div> : null}
                    </ListRow>
                  );
                })}
              </ol>
              <Pagination offset={offset} limit={PAGE} total={list.data.total} onChange={setOffset} />
            </>
          )}
        </Updating>
      ) : null}
    </div>
  );
}
