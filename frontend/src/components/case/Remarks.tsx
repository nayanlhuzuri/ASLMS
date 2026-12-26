"use client";

/**
 * The remarks history (design case-workspace-admin, decisions 15 and 16; owner decision 3: every past remark and comment
 * can be reached from the case page): a wide side panel titled "Remarks and notes" on the URL overlay `?remarks=all`,
 * with two tabs.
 * - "Remarks (n)": every movement, newest first (`GET /cases/{ref}/custody?order=desc`, 50 at a time with "Show
 *   more"): the date in a `DateChip`, who moved the case to whom, the action asked, the due date and the full remark,
 *   only when the API returned it. When `remarks_shown` is false the panel says once that remarks are shown only to the
 *   people working on the case; the frontend never infers a hidden remark.
 * - "Notes (m)": the notes trail in order (by `seq_no`, as the Notes tab; `include_superseded=true`, 50 at a time),
 *   with a kind filter (the API's `kind`); a correction shows the note it corrects folded under it, a superseded note
 *   links to its correction. Notes the caller cannot read are never listed (the API's note rule); no drafts.
 * Nothing in the panel writes.
 *
 * Design list-search, round 4: each tab has its server search (`q`; a remark is searched only where it is shown) and
 * its direction in Sort By (Remarks: Newest First by default, through the API's `order`; Notes: Oldest First by
 * default, `dir`); a new search or direction starts the list again from its first 50. The tab names keep the counts
 * before the search.
 */
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useId, useState, type KeyboardEvent } from "react";

import {
  Badge,
  Button,
  Collapsible,
  DateChip,
  EmptyState,
  ErrorBanner,
  isUpdating,
  ItemHead,
  keepPreviousWithin,
  ListRow,
  Loading,
  NoMatches,
  Notice,
  SelectField,
  SidePanel,
  type SortOption,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { caseKey, useMe, useOfficeNames, useWorkflowCodes } from "@/lib/api/hooks";
import type { CaseDetail, CustodyHistory, CustodyLeg, Note, NoteList, OfficeNameMap } from "@/lib/api/types";
import { legActor, legHolder, withText } from "@/lib/cases";
import { formatDate, formatDateTime } from "@/lib/format";
import { T } from "@/lib/messages";
import { apiCasePath, refPath } from "@/lib/refs";
import { labelFor, serverLabel } from "@/lib/displayLabels";
import { officeName } from "@/lib/officeNames";
import { type ListState, useListState } from "@/lib/useListState";

import { NOTE_SORTS, NoteAttachments } from "./Notes";
import s from "./remarks.module.css";
import { TabToolbar } from "./TabSearch";

export const REMARKS_PAGE = 50;

type PanelTab = "remarks" | "notes";

function loaded<T>(pages: { items?: T[]; legs?: T[] }[] | undefined, key: "items" | "legs"): T[] {
  return (pages ?? []).flatMap((p) => (p[key] as T[] | undefined) ?? []);
}

const LR = T.list.casePage.remarks;
/** The movements' one order besides their default (decision 30): the date sent, Oldest First. */
export const REMARK_SORTS: SortOption[] = [{ key: "sent", label: LR.sent, type: "date", firstDir: "asc", labels: LR.dirLabels }];

/** The movements, newest first unless `order` says otherwise, 50 at a time; `q` narrows them on the server. */
export function useRemarks(caseRef: string, enabled: boolean, { q, order = "desc" }: { q?: string; order?: "asc" | "desc" } = {}) {
  return useInfiniteQuery({
    queryKey: [...caseKey(caseRef), "custody", order, "all", q ?? ""],
    queryFn: ({ pageParam }) =>
      api<CustodyHistory>(apiCasePath(caseRef, "custody"), {
        query: { order, q: q || undefined, limit: REMARKS_PAGE, offset: pageParam },
      }),
    initialPageParam: 0,
    getNextPageParam: (last, all) => {
      const n = all.reduce((sum, p) => sum + p.legs.length, 0);
      return n < last.total && last.legs.length > 0 ? n : undefined;
    },
    enabled,
  });
}

/** The notes trail in order (oldest first unless `dir` says otherwise), every kind or one, corrected notes included. */
export function useNotesTrail(
  caseRef: string,
  kind: string,
  enabled: boolean,
  { q, dir }: { q?: string; dir?: "asc" | "desc" } = {},
) {
  return useInfiniteQuery({
    queryKey: [...caseKey(caseRef), "notes", "all", kind, q ?? "", dir ?? ""],
    // the earlier kind's notes stay on screen, dimmed, while another kind loads (design filter-loading)
    placeholderData: keepPreviousWithin(caseKey(caseRef), 2),
    queryFn: ({ pageParam }) =>
      api<NoteList>(`${apiCasePath(caseRef)}/notes`, {
        query: { include_superseded: true, kind: kind || undefined, q: q || undefined, dir, limit: REMARKS_PAGE, offset: pageParam },
      }),
    initialPageParam: 0,
    getNextPageParam: (last, all) => {
      const n = all.reduce((sum, p) => sum + p.items.length, 0);
      return n < last.total && last.items.length > 0 ? n : undefined;
    },
    enabled,
  });
}

/** Decision 15's heading of one movement. */
export function legHeading(leg: CustodyLeg, meId?: string | null, names?: OfficeNameMap): string {
  const to = withText(legHolder(leg), meId).text;
  const actor = legActor(leg, names);
  const by = actor ? withText(actor).text : "—";
  if (leg.reason === "sent") return T.remarks.sentHeading(by, to);
  if (leg.reason === "recalled") return T.remarks.recalledHeading(by);
  return T.remarks.otherHeading(serverLabel(leg.reason_label), by, to);
}

function RemarkEntry({ leg, meId }: { leg: CustodyLeg; meId: string | null }) {
  const names = useOfficeNames().data;
  return (
    <ListRow as="li" lead={<DateChip date={leg.started_at} />}>
      <div className={s.entry}>
        <div className={s.when}>{formatDateTime(leg.started_at)}</div>
        <div className={s.heading}>{legHeading(leg, meId, names)}</div>
        <div>{T.remarks.actionAsked(serverLabel(leg.pending_action_label))}</div>
        <div className="muted">{leg.due_date ? T.remarks.dueBy(formatDate(leg.due_date)) : T.remarks.noDue}</div>
        {leg.remark ? <div className={s.full}>{leg.remark}</div> : null}
      </div>
    </ListRow>
  );
}

function RemarksTab({ query, meId, search }: { query: ReturnType<typeof useRemarks>; meId: string | null; search: ListState }) {
  const legs = loaded<CustodyLeg>(query.data?.pages, "legs");
  const first = query.data?.pages[0];
  const shown = first?.remarks_shown ?? true;
  return (
    <div className="stack">
      {first ? (
        <TabToolbar
          state={search}
          words={LR}
          options={REMARK_SORTS}
          total={first.total}
          totalAll={first.total_all}
          sortAlways
          busy={query.isFetching && !query.isFetchingNextPage}
          label={T.remarks.remarksTab(first.total_all ?? first.total)}
        />
      ) : null}
      {query.isPending ? <Loading /> : null}
      <ErrorBanner error={query.error} onRetry={() => query.refetch()} />
      {query.data && !shown ? <Notice>{T.remarks.onlyWorking}</Notice> : null}
      {query.data ? (
        search.applied && legs.length === 0 ? (
          <NoMatches q={search.applied} onClear={search.clear} />
        ) : legs.length === 0 ? (
          <EmptyState>{T.remarks.noRemarks}</EmptyState>
        ) : (
          <ol className={s.list} aria-label={T.remarks.remarksTab(query.data.pages[0]?.total ?? legs.length)}>
            {legs.map((leg) => (
              <RemarkEntry key={leg.seq_no} leg={leg} meId={meId} />
            ))}
          </ol>
        )
      ) : null}
      {query.hasNextPage ? (
        <div>
          <Button variant="secondary" busy={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
            {T.remarks.showMore}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function noteAnchor(seq: number): string {
  return `remarks-note-${seq}`;
}

function NoteHead({ n }: { n: Note }) {
  const names = useOfficeNames().data;
  const office = n.author.office_code ? officeName(n.author.office_code, names) : null;
  const author = withText({ designation: n.author.designation, office, name: n.author.name });
  return (
    // the kind as the title, as on the Notes tab; the visibility badge at the end (design portal-ui-kit-fixes, 14)
    <ItemHead
      title={<strong>{serverLabel(n.kind_label)}</strong>}
      meta={
        <>
          <span className="mono muted">{n.ref_no}</span>
          <span title={author.title}>{author.text}</span>
          <span className="muted">{formatDateTime(n.created_at)}</span>
        </>
      }
      badges={<Badge>{labelFor(T.case.visibilities, n.visibility)}</Badge>}
    />
  );
}

/** The corrected note, from the loaded page, else fetched once the fold opens (`GET /notes/{note}`). */
function CorrectedBody({ refNo, fromPage }: { refNo: string; fromPage: Note | undefined }) {
  const one = useQuery({
    queryKey: ["note", refPath(refNo)],
    queryFn: () => api<Note>(`/notes/${encodeURIComponent(refPath(refNo))}`),
    enabled: !fromPage,
  });
  const n = fromPage ?? one.data;
  if (!n) {
    return (
      <>
        {one.isPending ? <Loading lines={2} /> : null}
        <ErrorBanner error={one.error} />
      </>
    );
  }
  return (
    <div className={s.corrected} aria-label={T.remarks.correctedNote}>
      <div className={s.correctedLabel}>{T.remarks.correctedNote}</div>
      <NoteHead n={n} />
      <div className={s.full}>{n.body}</div>
      <NoteAttachments note={n} />
    </div>
  );
}

function NoteEntry({ n, bySeq }: { n: Note; bySeq: Map<number, Note> }) {
  return (
    <li id={noteAnchor(n.seq_no)} className={s.note}>
      <NoteHead n={n} />
      {n.supersedes ? <div className="muted">{T.remarks.corrects(n.supersedes.ref_no)}</div> : null}
      {n.superseded_by ? (
        <div>
          <Badge tone="warning">
            <a href={`#${noteAnchor(n.superseded_by.seq_no)}`}>{T.remarks.correctedBy(n.superseded_by.ref_no)}</a>
          </Badge>
        </div>
      ) : null}
      <div className={s.full}>{n.body}</div>
      <NoteAttachments note={n} />
      {n.supersedes ? (
        <Collapsible summary={T.remarks.showCorrected}>
          <CorrectedBody refNo={n.supersedes.ref_no} fromPage={bySeq.get(n.supersedes.seq_no)} />
        </Collapsible>
      ) : null}
    </li>
  );
}

function NotesTab({
  query,
  kind,
  onKind,
  search,
}: {
  query: ReturnType<typeof useNotesTrail>;
  kind: string;
  onKind: (kind: string) => void;
  search: ListState;
}) {
  const codes = useWorkflowCodes();
  const notes = loaded<Note>(query.data?.pages, "items");
  const bySeq = new Map(notes.map((n) => [n.seq_no, n]));
  const kinds = (codes.data?.note_kinds ?? []).filter((k) => k.selectable).map((k) => ({ value: k.code, label: k.label }));
  const first = query.data?.pages[0];
  return (
    <div className="stack">
      <div className={s.filters}>
        <SelectField
          label={T.remarks.kind}
          placeholder={T.remarks.allKinds}
          options={kinds}
          value={kind}
          onChange={(e) => onKind(e.target.value)}
        />
      </div>
      {first ? (
        <TabToolbar
          state={search}
          words={T.list.casePage.notes}
          options={NOTE_SORTS}
          total={first.total}
          totalAll={first.total_all}
          sortAlways
          busy={query.isFetching && !query.isFetchingNextPage}
          label={T.remarks.notesTab(first.total_all ?? first.total)}
        />
      ) : null}
      {query.isPending ? <Loading /> : null}
      <ErrorBanner error={query.error} onRetry={() => query.refetch()} />
      {query.data ? (
        <Updating active={isUpdating(query)} className="stack">
          {search.applied && notes.length === 0 ? (
            <NoMatches q={search.applied} onClear={search.clear} />
          ) : notes.length === 0 ? (
            <EmptyState>{T.remarks.noNotes}</EmptyState>
          ) : (
            <ol className={s.list} aria-label={T.remarks.notesTab(query.data.pages[0]?.total ?? notes.length)}>
              {notes.map((n) => (
                <NoteEntry key={n.id} n={n} bySeq={bySeq} />
              ))}
            </ol>
          )}
        </Updating>
      ) : null}
      {query.hasNextPage && !query.isPlaceholderData ? (
        <div>
          <Button variant="secondary" busy={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
            {T.remarks.showMore}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/** Two tabs inside the panel (`role="tablist"`, the arrow keys move between them). */
function PanelTabs({
  tab,
  onTab,
  labels,
  ids,
}: {
  tab: PanelTab;
  onTab: (tab: PanelTab) => void;
  labels: Record<PanelTab, string>;
  ids: Record<PanelTab, { tab: string; panel: string }>;
}) {
  const order: PanelTab[] = ["remarks", "notes"];
  function onKey(e: KeyboardEvent<HTMLButtonElement>) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = order[(order.indexOf(tab) + 1) % order.length]!;
    onTab(next);
    document.getElementById(ids[next].tab)?.focus();
  }
  return (
    <div role="tablist" aria-label={T.remarks.tabs} className={s.tabs}>
      {order.map((t) => (
        <button
          key={t}
          id={ids[t].tab}
          type="button"
          role="tab"
          aria-selected={tab === t}
          aria-controls={ids[t].panel}
          tabIndex={tab === t ? 0 : -1}
          className={tab === t ? `${s.tab} ${s.tabOn}` : s.tab}
          onClick={() => onTab(t)}
          onKeyDown={onKey}
        >
          {labels[t]}
        </button>
      ))}
    </div>
  );
}

export function RemarksPanel({
  caseRef,
  c,
  open,
  onClose,
}: {
  caseRef: string;
  c: Pick<CaseDetail, "counts">;
  open: boolean;
  onClose: () => void;
}) {
  const me = useMe();
  const [tab, setTab] = useState<PanelTab>("remarks");
  const [kind, setKind] = useState("");
  const base = useId();
  const remarkSearch = useListState({ mode: "local", sortKeys: ["sent"] });
  const noteSearch = useListState({ mode: "local", sortKeys: ["written"] });
  const remarks = useRemarks(caseRef, open, { q: remarkSearch.applied, order: remarkSearch.sort?.dir ?? "desc" });
  const notes = useNotesTrail(caseRef, kind, open && tab === "notes", { q: noteSearch.applied, dir: noteSearch.sort?.dir });
  // the tab names count before the search
  const firstRemarks = remarks.data?.pages[0];
  const firstNotes = notes.data?.pages[0];
  const remarksTotal = firstRemarks ? (firstRemarks.total_all ?? firstRemarks.total) : null;
  const notesTotal = firstNotes ? (firstNotes.total_all ?? firstNotes.total) : kind ? null : (c.counts.notes ?? null);
  const ids = {
    remarks: { tab: `${base}-tab-remarks`, panel: `${base}-panel-remarks` },
    notes: { tab: `${base}-tab-notes`, panel: `${base}-panel-notes` },
  };
  return (
    <SidePanel open={open} title={T.remarks.title} onClose={onClose} wide>
      <div className="stack">
        <PanelTabs
          tab={tab}
          onTab={setTab}
          ids={ids}
          labels={{
            remarks: T.remarks.remarksTab(remarksTotal),
            notes: T.remarks.notesTab(notesTotal),
          }}
        />
        <div role="tabpanel" id={ids.remarks.panel} aria-labelledby={ids.remarks.tab} hidden={tab !== "remarks"}>
          {tab === "remarks" ? <RemarksTab query={remarks} meId={me.data?.user.id ?? null} search={remarkSearch} /> : null}
        </div>
        <div role="tabpanel" id={ids.notes.panel} aria-labelledby={ids.notes.tab} hidden={tab !== "notes"}>
          {tab === "notes" ? <NotesTab query={notes} kind={kind} onKind={setKind} search={noteSearch} /> : null}
        </div>
      </div>
    </SidePanel>
  );
}
