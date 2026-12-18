"use client";

/**
 * The "Precedent Notes" card in the conversations column of All Court Orders (design precedent-notes-portal, decision
 * 8): the caller's own notes, newest activity first (`GET /assistant/precedent-notes?limit=20`, "Show More" by
 * `next_cursor`). Each item links to the note page: the issue clamped to two lines (the whole issue in the link's
 * name), the state in words with Stopped Early, and the muted line. The list reads again every 15 s while a note of its
 * first page is in progress, only while the page is visible. The card shows while notes are not switched off, or while
 * the officer has a note (saved notes stay readable whatever the switches); otherwise it is not drawn.
 */
import { useInfiniteQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Badge, Button, Card, EmptyState, ErrorBanner, Loading } from "@/components/ui";
import { api } from "@/lib/api/client";
import type { AssistantPrecedentState, PrecedentNoteItem, PrecedentNoteList } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { T } from "@/lib/messages";
import { inProgress, listPollInterval, stateWords } from "@/lib/precedent";

import s from "./precedent.module.css";
import { PRECEDENT_LIST_KEY } from "./WriteNoteDialog";

const P = T.precedent;
export const LIST_LIMIT = 20;
/** The card's anchor: "Open My Precedent Notes" in the Write dialog scrolls to it. */
export const NOTES_CARD_ID = "precedent-notes-card";

function Item({ n }: { n: PrecedentNoteItem }) {
  const state = stateWords(n.state);
  const busy = inProgress(n.state);
  return (
    <li>
      <Link className={s.item} href={`/assistant/precedent-notes/${encodeURIComponent(n.id)}`} aria-label={P.openNoteAria(n.issue, state)}>
        <span className={s.issue}>{n.issue}</span>
        <span className={s.badges}>
          <Badge tone={n.state === "written" ? "success" : n.state === "failed" ? "warning" : busy ? "info" : undefined}>{state}</Badge>
          {n.cut_short ? <Badge tone="warning">{P.stoppedEarlyBadge}</Badge> : null}
        </span>
        <span className={s.itemLine}>
          {busy || !n.written_at ? P.askedLine(formatDateTime(n.last_activity_at)) : P.writtenLine(n.entries_written, formatDateTime(n.written_at))}
          {n.last_version > 1 ? ` · ${P.versionN(n.last_version)}` : ""}
        </span>
      </Link>
    </li>
  );
}

export function NotesCard({ precedent }: { precedent: AssistantPrecedentState | undefined }) {
  const list = useInfiniteQuery({
    queryKey: PRECEDENT_LIST_KEY,
    queryFn: ({ pageParam }) =>
      api<PrecedentNoteList>("/assistant/precedent-notes", { query: { limit: LIST_LIMIT, cursor: pageParam ?? undefined } }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? null,
    refetchInterval: (q) => listPollInterval(q.state.data?.pages[0]?.items),
    refetchIntervalInBackground: false,
  });
  const off = !precedent || precedent.state === "off";
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  // decision 3: with notes switched off the list is read once only to know whether the officer has one
  if (off && (list.isPending || list.isError || items.length === 0)) return null;
  return (
    <Card title={P.listTitle} id={NOTES_CARD_ID}>
      <div className={s.cardBody} data-ui="precedent-notes">
        {list.isPending ? (
          <Loading lines={2} />
        ) : list.isError ? (
          <ErrorBanner error={list.error} onRetry={() => void list.refetch()} />
        ) : items.length === 0 ? (
          <EmptyState compact title={P.emptyTitle}>
            {P.emptyText}
          </EmptyState>
        ) : (
          <ul className={s.list}>
            {items.map((n) => (
              <Item key={n.id} n={n} />
            ))}
          </ul>
        )}
        {list.hasNextPage ? (
          <div>
            <Button variant="secondary" busy={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
              {P.showMore}
            </Button>
          </div>
        ) : null}
        <p className={s.lockline}>{P.lockline}</p>
      </div>
    </Card>
  );
}
