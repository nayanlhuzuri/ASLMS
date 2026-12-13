"use client";

/**
 * Insights (design state-insights, section J, decisions 31 and 32; plan §5.1 and §5.10): the cross-filtering analysis
 * page first under Oversight. Every filter lives in the URL (`router.replace`, so Back and Forward work and a link can be
 * shared; another viewer sees their own scope's numbers, because the server applies the scope and visibility to every
 * count). One overview request per change, 300 ms after the last change, with the earlier request cancelled; the case
 * list is its own request, so paging does not count the charts again. The charts and the accountability section load
 * Recharts through `next/dynamic` with `ssr: false`, so no other route carries it. The page writes nothing.
 *
 * Top to bottom: the view (when there is more than one), the status switch, the two toggles, the date bar, the chips
 * with Clear All, the headline figures, the charts, the accountability section and the case list with its exports.
 *
 * After a change each of those areas keeps its earlier figures and shows the kit's updating state (design filter-loading,
 * decisions 2 and 3) from the click itself, so the pause before the debounced request is covered as well.
 *
 * A shared link (design state-insights-followups, decision 7; owner, 7 Dec 2026) is fitted to the viewer from
 * `GET /insights/scopes` before any count is asked for: a view the viewer may not see gives way to their own view, and
 * filters of the other kind of view are left out, with a short note and Clear Filters; the address is replaced with the
 * fitted one. When scopes is out of date and the overview still refuses the view, the page falls back to the default
 * view once.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { FilterChips } from "@/components/filters/FilterChips";
import {
  Button,
  CheckField,
  EmptyState,
  ErrorBanner,
  isUpdating,
  Loading,
  Notice,
  PageHeader,
  SegmentedField,
  SelectField,
  TextField,
  Updating,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import type { InsightsOverview, InsightsScopes } from "@/lib/api/types";
import { formatNumber, istDay } from "@/lib/format";
import {
  chipRemoved,
  clearedAll,
  DATE_OF,
  datesOutOfOrder,
  datesSet,
  filterQuery,
  fittedToViewer,
  HEADLINE_ORDER,
  headlineClicked,
  headlineSelected,
  includeIaOf,
  insightsHref,
  insightsParams,
  OVERVIEW_DEBOUNCE_MS,
  QUICK_DATES,
  quickDated,
  stateOnlyOf,
  STATUSES,
  statusOf,
  viewSet,
  type HeadlineKey,
} from "@/lib/insights";
import { INSIGHTS_ERRORS, T } from "@/lib/messages";
import { queryString, type Params } from "@/lib/params";
import { useDebounced } from "@/lib/useDebounced";

import { CaseList } from "./CaseList";
import s from "./insights.module.css";

/** The charts and the accountability section, with Recharts, loaded only here and only in the browser. */
const InsightsCharts = dynamic(() => import("./InsightsCharts").then((m) => m.InsightsCharts), {
  ssr: false,
  loading: () => <Loading lines={6} />,
});

export const SCOPES_KEY = ["insights", "scopes"] as const;

/** The view choices: the whole State (when open) and each department of the switch, as one select's values. */
export function viewOptions(scopes: InsightsScopes | undefined): { value: string; label: string }[] {
  if (!scopes) return [];
  return [
    ...(scopes.state ? [{ value: "state", label: T.insights.wholeState }] : []),
    ...scopes.departments.map((d) => ({ value: `department:${d.code}`, label: d.name })),
  ];
}

/** The view now shown: the URL's, else the server's default. */
export function currentView(params: Params, scopes: InsightsScopes | undefined): string {
  if (params.scope === "state") return "state";
  const dept = params.department ?? scopes?.default.department ?? undefined;
  if (params.scope === "department") return dept ? `department:${dept}` : "";
  if (scopes?.default.scope === "state") return "state";
  return scopes?.default.department ? `department:${scopes.default.department}` : "";
}

/** The two refusals of a view the viewer may not see, which the page meets by its own view once (decision 7). */
const VIEW_REFUSED = new Set(["state_scope_not_state_wide", "department_not_yours"]);

/** The note of a fitted link: which of its two sentences show. */
interface LinkNote {
  view: boolean;
  filters: boolean;
}

export function InsightsPage({ params: fromUrl }: { params: Params }) {
  const router = useRouter();
  const urlKey = queryString(insightsParams(fromUrl));
  const [params, setParams] = useState<Params>(() => insightsParams(fromUrl));
  const [seenUrl, setSeenUrl] = useState(urlKey);
  const [note, setNote] = useState<LinkNote | null>(null);
  const [refitted, setRefitted] = useState(false);
  const [replaceTo, setReplaceTo] = useState<string | null>(null);
  if (seenUrl !== urlKey) {
    setSeenUrl(urlKey);
    setReplaceTo(null);
    // the page's own replace (a change or a fitted link) brings the address it already shows: the note stays
    if (urlKey !== queryString(insightsParams(params))) {
      // Back, Forward or a link: the address changed under the page (React's derived-state pattern)
      setParams(insightsParams(fromUrl));
      setNote(null);
      setRefitted(false);
    }
  }

  const scopes = useQuery({
    queryKey: SCOPES_KEY,
    queryFn: ({ signal }) => api<InsightsScopes>("/insights/scopes", { signal }),
    staleTime: 5 * 60_000,
  });
  // decision 7: a link fitted to the viewer once scopes has answered, before any count is asked for (derived state, so
  // the unfitted filters never reach a request); the address follows in the effect below
  const fit = fittedToViewer(params, scopes.data);
  if (fit.params !== params) {
    const clean = insightsParams(fit.params);
    setParams(clean);
    setNote({ view: fit.viewReplaced || (note?.view ?? false), filters: fit.filtersDropped || (note?.filters ?? false) });
    setReplaceTo(insightsHref(clean));
  }
  useEffect(() => {
    // the address follows a fit (the derived state above cannot call the router while rendering)
    if (replaceTo !== null) router.replace(replaceTo, { scroll: false });
  }, [replaceTo, router]);

  function go(next: Params) {
    const clean = insightsParams(next);
    setParams(clean);
    setNote(null);
    router.replace(insightsHref(clean), { scroll: false });
  }

  const filters = queryString(filterQuery(params));
  const settled = useDebounced(filters, OVERVIEW_DEBOUNCE_MS);
  // the overview waits for scopes (on a scopes error it goes ahead), and never asks with filters not yet fitted
  const scopesSettled = scopes.isSuccess || scopes.isError;
  const settledFits = fittedToViewer(Object.fromEntries(new URLSearchParams(settled)), scopes.data);
  const overview = useQuery({
    queryKey: ["insights", "overview", settled],
    // the earlier request is cancelled: React Query aborts a fetch whose signal was read once nothing waits for it
    queryFn: ({ signal }) => api<InsightsOverview>(`/insights${settled}`, { signal }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    enabled: scopesSettled && !settledFits.viewReplaced && !settledFits.filtersDropped,
  });

  // decision 7, the fallback when scopes is out of date: a refused view gives way to the default view, once; a refusal
  // of the default view itself shows the banner
  const refused = overview.error instanceof ApiError && VIEW_REFUSED.has(overview.error.code);
  const named = params.scope !== undefined || params.department !== undefined;
  if (refused && !refitted && named && settled === filters) {
    const base: Params = { ...params };
    delete base.scope;
    delete base.department;
    const refit = fittedToViewer(base, scopes.data);
    const clean = insightsParams(refit.params);
    setRefitted(true);
    setParams(clean);
    setNote({ view: true, filters: refit.filtersDropped });
    setReplaceTo(insightsHref(clean));
  }
  const data = overview.data;
  // decision 3 of filter-loading: from the click (the filters ahead of the debounced request) until the new figures
  const updating = filters !== settled || isUpdating(overview);
  const views = viewOptions(scopes.data);
  const view = currentView(params, scopes.data);

  function chooseView(value: string) {
    if (value === "state") go(viewSet(viewSet(params, "department", null), "scope", "state"));
    else if (value.startsWith("department:")) go(viewSet(viewSet(params, "scope", "department"), "department", value.slice(11)));
  }

  const status = statusOf(params);
  return (
    <div className={s.page}>
      <PageHeader title={T.insights.title} subtitle={T.insights.subtitle} />
      <section className={s.section} aria-label={T.insights.controls}>
        <div className={s.controls}>
          {views.length > 1 ? (
            <div className={s.view}>
              <SelectField label={T.insights.viewLabel} options={views} value={view} onChange={(e) => chooseView(e.target.value)} />
            </div>
          ) : null}
          <SegmentedField
            label={T.insights.statusLabel}
            options={STATUSES.map((k) => ({ value: k, label: T.insights.statuses[k]! }))}
            value={status}
            onChange={(v) => go(viewSet(params, "status", v === "pending" ? null : v))}
          />
          {/* in a field row the checks sit on the control line (design portal-ui-polish-2, decision 26) */}
          <CheckField
            inline
            label={T.insights.stateOnlyLabel}
            title={T.insights.stateOnlyHint}
            checked={stateOnlyOf(params)}
            onChange={(e) => go(viewSet(params, "state_only", e.target.checked ? null : "false"))}
          />
          <CheckField
            inline
            label={T.insights.includeIaLabel}
            title={T.insights.includeIaHint}
            checked={includeIaOf(params)}
            onChange={(e) => go(viewSet(params, "include_ia", e.target.checked ? "true" : null))}
          />
        </div>
        <DateBar key={`${params.date_of ?? ""}|${params.from ?? ""}|${params.to ?? ""}`} params={params} onApply={go} />
        {note ? (
          <LinkFitNote
            note={note}
            viewName={views.find((v) => v.value === view)?.label ?? ""}
            onClear={() => go(clearedAll(params))}
          />
        ) : null}
        <FilterChips
          chips={(data?.chips ?? []).map((c) => ({ keys: [c.param], label: c.label }))}
          onRemove={(keys) => go(keys.reduce((p, k) => chipRemoved(p, k), params))}
          onClearAll={() => go(clearedAll(params))}
        />
      </section>
      {overview.error && !(refused && refitted && settled !== filters) ? (
        <ErrorBanner error={overview.error} messages={INSIGHTS_ERRORS} onRetry={() => void overview.refetch()} retrySize="md" />
      ) : null}
      {overview.isPending && !overview.error ? <Loading lines={4} /> : null}
      {data ? (
        <>
          <Notes data={data} />
          <Headline data={data} params={params} onChange={go} updating={updating} />
          {data.headline.cases === 0 ? (
            <Updating active={updating}>
              <EmptyState title={T.insights.emptyNote} />
            </Updating>
          ) : (
            <InsightsCharts data={data} params={params} onChange={go} updating={updating} />
          )}
          <CaseList params={params} settledFilters={settled} waiting={filters !== settled} onChange={go} />
        </>
      ) : null}
    </div>
  );
}

/**
 * The note of a shared link fitted to the viewer (decision 7): the view sentence names the view now shown (the view
 * select's own label), the filters sentence says filters were left out; Clear Filters is Clear All. Held in page state,
 * so a reload of the fitted address shows no note.
 */
function LinkFitNote({ note, viewName, onClear }: { note: LinkNote; viewName: string; onClear: () => void }) {
  return (
    <div className={s.linkFit}>
      <Notice>
        {note.view ? <p>{T.insights.linkFit.viewNote(viewName)}</p> : null}
        {note.filters ? <p>{T.insights.linkFit.filtersNote}</p> : null}
      </Notice>
      <Button type="button" variant="secondary" onClick={onClear}>
        {T.insights.linkFit.clearButton}
      </Button>
    </div>
  );
}

/** The coverage words, the interlocutory applications counted inside their main case, and the cases still waiting. */
function Notes({ data }: { data: InsightsOverview }) {
  const h = data.headline;
  return (
    <div className={s.notes} role="status" aria-live="polite">
      <p>{data.coverage.line}</p>
      {h.applications_inside > 0 || h.applications_main_not_held > 0 ? (
        <p>{T.insights.applicationsNote(h.applications_inside, h.applications_main_not_held)}</p>
      ) : null}
      {data.coverage.facts_waiting > 0 ? <p>{T.insights.waitingNote(data.coverage.facts_waiting)}</p> : null}
    </div>
  );
}

/** The label of a headline figure: Cases says what it counts, following the State Cases Only switch (filter-loading, decision 4). */
export function headlineLabel(key: HeadlineKey, params: Params): string {
  if (key === "cases") return stateOnlyOf(params) ? T.insights.headline.casesStateOnly : T.insights.headline.casesAll;
  return T.insights.headline.labels[key]!;
}

/**
 * Decision 22: the headline figures, counted with every filter; a click sets its filter, a second click removes it.
 * While the figures count again they are dimmed but stay clickable, because each is a filter (filter-loading).
 */
function Headline({
  data,
  params,
  onChange,
  updating,
}: {
  data: InsightsOverview;
  params: Params;
  onChange: (p: Params) => void;
  updating: boolean;
}) {
  return (
    <section className={s.section} aria-label={T.insights.headline.heading}>
      <p className="visually-hidden">{T.insights.headline.filterHint}</p>
      <Updating active={updating} interactive>
        <ul className={s.headline}>
          {HEADLINE_ORDER.map((key: HeadlineKey) => {
            const next = headlineClicked(params, key);
            const pressed = next ? headlineSelected(params, key) : undefined;
            const label = headlineLabel(key, params);
            return (
              <li key={key}>
                <button
                  type="button"
                  className={s.figure}
                  aria-pressed={pressed}
                  disabled={!next}
                  data-figure={key}
                  onClick={() => next && onChange(next)}
                >
                  <span className={s.figureLabel}>
                    {pressed ? "✓ " : ""}
                    {label}
                  </span>
                  <span className={s.figureValue}>{formatNumber(data.headline[key])}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </Updating>
    </section>
  );
}

/** The date bar (decision 24): Date Of, From and To applied together, and the quick choices that fill them. */
function DateBar({ params, onApply }: { params: Params; onApply: (p: Params) => void }) {
  const [dateOf, setDateOf] = useState(params.date_of ?? "registration");
  const [from, setFrom] = useState(params.from ?? "");
  const [to, setTo] = useState(params.to ?? "");
  const wrong = datesOutOfOrder(from, to);
  function apply(e: FormEvent) {
    e.preventDefault();
    if (!wrong) onApply(datesSet(params, dateOf, from, to));
  }
  const today = istDay();
  return (
    <form onSubmit={apply} aria-label={T.insights.dates.legend}>
      <fieldset className={s.dates}>
        <legend>{T.insights.dates.legend}</legend>
        <div className={s.dateFields}>
          <SelectField
            label={T.insights.dates.dateOfLabel}
            options={DATE_OF.map((k) => ({ value: k, label: T.insights.dates.dateOf[k]! }))}
            value={dateOf}
            onChange={(e) => setDateOf(e.target.value)}
          />
          <TextField label={T.insights.dates.fromLabel} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
          <TextField
            label={T.insights.dates.toLabel}
            type="date"
            value={to}
            error={wrong ? T.insights.dates.outOfOrderError : undefined}
            onChange={(e) => setTo(e.target.value)}
          />
          <Button type="submit" variant="secondary" disabled={wrong}>
            {T.insights.dates.applyButton}
          </Button>
        </div>
        <div className={s.quick} role="group" aria-label={T.insights.dates.quickLabel}>
          {QUICK_DATES.map((q) => (
            <Button key={q} type="button" variant="ghost" onClick={() => onApply(quickDated(params, q, today))}>
              {T.insights.dates.quick[q]}
            </Button>
          ))}
        </div>
      </fieldset>
    </form>
  );
}
