"use client";

/**
 * The Cause list screen (design portal-causelist, decisions 1-11; plan §3.1 Table 4, §4.2, §5.4): pick any date and a
 * bench, see the day's list as published in court order, each entry with its recommendation or owner and Claim. The
 * URL keeps the place (`date`, `bench_id` or `list_id`, `list_type`, `court_no`, `q`, `only`, `offset`), so a
 * bookmarked or shared list reopens as it was; without a date the screen opens on the API's `default_date`. Every
 * row and every fact on it comes from the server, which applies the visibility and claim rules.
 *
 * Filter Layout B (design portal-ui-polish-2, decisions 23-25): the date navigator is the card's hero (weekday and date,
 * Previous Day, Pick Date, Next Day, Lists Held and View Cause List); Bench and Search Words on the right; List Type
 * and Court under More Filters; the summary strip carries the API's counts, the links that set `only`, the applied
 * chips and the Show select in place of the show-only chips. View Cause List opens the chosen bench's list in a large
 * modal on `?view=<bench_id>&vtab=entries|pdf`. The entries keep court and item in the fixed leading column, cards on
 * phones and details in a side panel.
 *
 * The original PDF without first choosing a bench (design causelist-pdf-access, decisions 1-4): View Cause List is
 * enabled whenever the day holds a list; with All Benches it opens Choose a Bench (or the only bench with lists at once);
 * a note above the entries says each bench has its own list and PDF; each list heading of the entries carries View PDF
 * and Download PDF. No request beyond the day and its entries.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { FilterChips } from "@/components/filters/FilterChips";
import { useFilters } from "@/components/inbox/common";
import { ClaimDialog } from "@/components/inbox/dialogs";
import {
  Badge,
  Button,
  EmptyState,
  ErrorBanner,
  FilterCard,
  isUpdating,
  Loading,
  Notice,
  PageHeader,
  Pagination,
  SelectField,
  TextField,
  Updating,
} from "@/components/ui";
import {
  CAUSELISTS_KEY,
  useCauselistDates,
  useCauselistDay,
  useCauselistEntries,
  useDepartments,
  useMe,
} from "@/lib/api/hooks";
import type { CauselistBench, CauselistCounts } from "@/lib/api/types";
import { can } from "@/lib/can";
import {
  benchesWithLists,
  benchOfView,
  benchParams,
  benchValueOf,
  chosenBench,
  ENTRY_PAGE,
  LIST_TYPES,
  listsById,
  ONLY_VALUES,
  toApiQuery,
  validDate,
  viewTabOf,
  viewValue,
} from "@/lib/causelist";
import type { Chip } from "@/lib/filters";
import { formatDateTime, formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { queryString, type Params } from "@/lib/params";
import { useUrlOverlay } from "@/lib/useUrlOverlay";
import { labelFor } from "@/lib/displayLabels";

import { BenchChooser } from "./BenchChooser";
import { BenchSelect } from "./BenchSelect";
import { DateHero, DayNotice, type ViewState } from "./DayBar";
import { EntryTable } from "./EntryTable";
import { ListStrip, listFileUrl } from "./ListStrip";
import { ViewCauseList } from "./ViewCauseList";
import s from "./causelist.module.css";

const PATH = "/causelist";

const COUNTED: Record<string, keyof CauselistCounts | null> = {
  recommended: "recommended",
  mine: "mine",
  claimable: "claimable",
  unclaimed: "unclaimed",
  claimed: "claimed",
  visible: null,
};

function courtsOf(benches: CauselistBench[]): string[] {
  const out: string[] = [];
  for (const b of benches) for (const c of b.court_nos) if (!out.includes(c)) out.push(c);
  return out;
}

function listTypesOf(benches: CauselistBench[]): string[] {
  const have = new Set(benches.flatMap((b) => b.lists.map((l) => l.list_type)));
  return LIST_TYPES.filter((t) => have.has(t));
}

export function CauseList({ params }: { params: Params }) {
  const me = useMe();
  const queryClient = useQueryClient();
  const setFilters = useFilters(params);
  const overlay = useUrlOverlay("view", params, PATH, ["vtab", "vq"]);
  const urlDate = validDate(params.date);
  const dates = useCauselistDates(undefined, undefined, !urlDate);
  const date = urlDate ?? dates.data?.default_date;
  // the earlier day and page stay on screen, dimmed, while another loads (design filter-loading, decision 2)
  const day = useCauselistDay(date, { keepPrevious: true });
  const query = toApiQuery(params);
  const entries = useCauselistEntries(date, query, { keepPrevious: true });
  const departments = useDepartments();
  const [claiming, setClaiming] = useState<string | null>(null);
  const [words, setWords] = useState(params.q ?? "");
  const [choosing, setChoosing] = useState(false);
  const defaultDate = dates.data?.default_date;

  useEffect(() => {
    if (!urlDate && defaultDate) setFilters({ date: defaultDate });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- written once, when the default date arrives
  }, [urlDate, defaultDate]);

  const names: Record<string, string> = {};
  for (const d of departments.data?.departments ?? []) names[d.code] = d.name;
  // the controls (Bench, View Cause List, Lists Held, More Filters, the chooser and the modal) read only the day now
  // chosen: while it loads they are empty and disabled, as before keepPrevious, so the new date is never paired with
  // the earlier day's bench; the dimmed area below keeps showing the earlier day (review finding 1)
  const current = day.isPlaceholderData ? undefined : day.data;
  const benches = current?.benches ?? [];
  const bench = chosenBench(benches, params);
  const shownBenches = day.data?.benches ?? [];
  const shownBench = chosenBench(shownBenches, params);
  const scope = bench ? [bench] : benches;
  const courts = courtsOf(scope);
  const types = listTypesOf(scope);
  const counts = entries.data?.counts;
  const only = query.only as string | undefined;
  const held = day.data?.state === "held";
  // an earlier version opened from a corrected list's link (design court-data-freshness, decision 17)
  const earlier = entries.data?.list?.superseded ? entries.data.list : null;
  const earlierBench = entries.data?.items[0]?.bench_id;
  const viewBench = benchOfView(benches, overlay.value);
  const canView = can(me.data, "documents.view");
  const canDownload = can(me.data, "documents.download");
  // design causelist-pdf-access, decision 1: what View Cause List does
  const withLists = current?.state === "held" ? benchesWithLists(benches) : [];
  const viewState: ViewState =
    bench && viewValue(bench) ? "bench" : withLists.length === 0 ? "none" : withLists.length === 1 ? "single" : "choose";

  function onView() {
    if (viewState === "bench" && bench) overlay.open(viewValue(bench), { vtab: "entries" });
    else if (viewState === "single") overlay.open(viewValue(withLists[0]!), { vtab: "entries" });
    else if (viewState === "choose") setChoosing(true);
  }

  function onDate(next: string) {
    setFilters({ date: next, bench_id: undefined, list_id: undefined, list_type: undefined, court_no: undefined });
  }

  const chips: Chip[] = [];
  if (query.q) chips.push({ keys: ["q"], label: `${T.causelist.searchWords}: ${String(query.q)}` });
  if (query.list_type) {
    chips.push({ keys: ["list_type"], label: `${T.causelist.listType}: ${T.causelist.listTypes[String(query.list_type)] ?? query.list_type}` });
  }
  if (query.court_no) chips.push({ keys: ["court_no"], label: `${T.causelist.court}: ${String(query.court_no)}` });

  const moreFields = (
    <>
      {types.length > 1 ? (
        <SelectField
          label={T.causelist.listType}
          value={query.list_type ? String(query.list_type) : ""}
          options={[
            { value: "", label: T.causelist.anyListType },
            ...types.map((t) => ({ value: t, label: labelFor(T.causelist.listTypes, t) })),
          ]}
          onChange={(e) => setFilters({ list_type: e.target.value || undefined })}
        />
      ) : null}
      {courts.length > 1 ? (
        <SelectField
          label={T.causelist.court}
          value={query.court_no ? String(query.court_no) : ""}
          options={[{ value: "", label: T.causelist.allCourts }, ...courts.map((c) => ({ value: c, label: c }))]}
          onChange={(e) => setFilters({ court_no: e.target.value || undefined })}
        />
      ) : null}
    </>
  );
  const hasMore = held && (types.length > 1 || courts.length > 1);

  const strip =
    held && counts ? (
      <>
        <span aria-live="polite">
          <strong>{T.causelist.entriesCount(formatNumber(counts.entries))}</strong>
          {entries.data && (query.q || only) ? ` · ${T.causelist.shown(formatNumber(entries.data.total))}` : ""}
        </span>
        <span aria-hidden="true">·</span>
        <span>
          <Button variant="link" onClick={() => setFilters({ only: "recommended" })}>
            {T.causelist.recommendedLink(formatNumber(counts.recommended))}
          </Button>
        </span>
        <span aria-hidden="true">·</span>
        <span>
          <Button variant="link" onClick={() => setFilters({ only: "claimable" })}>
            {T.causelist.claimableLink(formatNumber(counts.claimable))}
          </Button>
        </span>
        <FilterChips
          chips={chips}
          onRemove={(drop) => {
            if (drop.includes("q")) setWords("");
            setFilters(Object.fromEntries(drop.map((k) => [k, undefined])));
          }}
          onClearAll={() => {
            setWords("");
            setFilters({ q: undefined, list_type: undefined, court_no: undefined, only: undefined });
          }}
        />
        <span className={s.showSelect}>
          <SelectField
            label={T.causelist.show}
            hideLabel
            value={only ?? ""}
            options={[
              { value: "", label: T.causelist.showOption(T.causelist.onlyAll, formatNumber(counts.entries)) },
              ...ONLY_VALUES.map((v) => {
                const key = COUNTED[v];
                return {
                  value: v,
                  label: key ? T.causelist.showOption(labelFor(T.causelist.only, v), formatNumber(counts[key])) : (labelFor(T.causelist.only, v)),
                };
              }),
            ]}
            onChange={(e) => setFilters({ only: e.target.value || undefined })}
          />
        </span>
      </>
    ) : null;

  return (
    <div className="stack">
      <PageHeader title={T.causelist.title} subtitle={T.causelist.intro} />
      <ErrorBanner error={dates.error} onRetry={() => dates.refetch()} />
      {!date ? (
        dates.isPending ? (
          <Loading />
        ) : null
      ) : (
        <>
          <FilterCard
            label={T.causelist.filters}
            hero={
              <DateHero
                date={date}
                day={current}
                viewState={viewState}
                onDate={onDate}
                onView={onView}
              />
            }
            onSubmit={held ? () => setFilters({ q: words.trim() || undefined }) : undefined}
            submitLabel={T.causelist.search}
            submitVariant="secondary"
            more={hasMore ? moreFields : null}
            moreCount={(query.list_type ? 1 : 0) + (query.court_no ? 1 : 0)}
            summary={strip}
          >
            {benches.length > 0 ? (
              <BenchSelect
                benches={benches}
                value={benchValueOf(params)}
                onChange={(v) => setFilters({ ...benchParams(v), list_type: undefined, court_no: undefined })}
              />
            ) : null}
            {held ? (
              <TextField
                label={T.causelist.searchWords}
                hint={T.causelist.wordsHint}
                value={words}
                onChange={(e) => setWords(e.target.value)}
              />
            ) : null}
          </FilterCard>
          {day.isPending ? <Loading /> : null}
          <ErrorBanner error={day.error} onRetry={() => day.refetch()} />
          <Updating active={isUpdating(day, entries)} className="stack">
            <DayNotice date={date} day={day.data} canFetch={can(me.data, "admin.napix_refetch")} onDate={onDate} />
            {held && !benchValueOf(params) ? <Notice>{T.causelist.allBenchesNote}</Notice> : null}
            {shownBench ? (
              <ListStrip
                bench={shownBench}
                canView={canView}
                canDownload={canDownload}
                onEarlier={(id) => setFilters({ list_id: id, bench_id: undefined, offset: undefined })}
              />
            ) : null}
            {earlier ? (
              <Notice tone="warning">
                <span className="row">
                  <Badge tone="warning">{T.causelist.earlierBadge}</Badge>
                  <span>{T.causelist.earlierText(formatDateTime(earlier.superseded_at))}</span>
                  {earlier.has_pdf && canView ? (
                    <a href={listFileUrl(earlier.id, "inline")} target="_blank" rel="noopener noreferrer">
                      {T.causelist.view}
                    </a>
                  ) : null}
                  {earlier.has_pdf && canDownload ? (
                    <a href={listFileUrl(earlier.id, "attachment")} download>
                      {T.causelist.download}
                    </a>
                  ) : null}
                  <Button
                    variant="link"
                    onClick={() =>
                      setFilters({
                        list_id: undefined,
                        bench_id: earlierBench !== null && earlierBench !== undefined ? String(earlierBench) : undefined,
                        offset: undefined,
                      })
                    }
                  >
                    {T.causelist.currentVersion}
                  </Button>
                </span>
              </Notice>
            ) : null}
            {held && entries.isPending ? <Loading /> : null}
            {held ? <ErrorBanner error={entries.error} onRetry={() => entries.refetch()} /> : null}
            {held && entries.data ? (
              entries.data.items.length === 0 ? (
                <EmptyState title={T.causelist.noEntriesTitle}>{T.causelist.noEntries}</EmptyState>
              ) : (
                <>
                  <EntryTable
                    items={entries.data.items}
                    names={names}
                    onClaim={setClaiming}
                    lists={listsById(shownBenches)}
                    canView={canView}
                    canDownload={canDownload}
                  />
                  <Pagination
                    offset={Number(query.offset ?? 0)}
                    limit={ENTRY_PAGE}
                    total={entries.data.total}
                    onChange={(o) => setFilters({ offset: o ? String(o) : undefined })}
                  />
                </>
              )
            ) : null}
            {day.data && !held && shownBenches.length === 0 ? <EmptyState>{T.causelist.nothingHeld}</EmptyState> : null}
          </Updating>
          {viewBench ? (
            <ViewCauseList
              date={date}
              bench={viewBench}
              initialTab={viewTabOf(params.vtab)}
              names={names}
              canView={canView}
              canDownload={canDownload}
              hrefOf={(tab) => PATH + queryString({ ...params, view: overlay.value ?? undefined, vtab: tab })}
              onClose={overlay.close}
              params={params}
            />
          ) : null}
          {choosing ? (
            <BenchChooser
              date={date}
              benches={benches}
              canPdf={canView || canDownload}
              onChoose={(b, tab) => {
                setChoosing(false);
                overlay.open(viewValue(b), { vtab: tab });
              }}
              onClose={() => setChoosing(false)}
            />
          ) : null}
        </>
      )}
      {claiming ? (
        <ClaimDialog
          open
          caseRef={claiming}
          onClose={() => setClaiming(null)}
          onDone={() => void queryClient.invalidateQueries({ queryKey: CAUSELISTS_KEY })}
        />
      ) : null}
    </div>
  );
}
