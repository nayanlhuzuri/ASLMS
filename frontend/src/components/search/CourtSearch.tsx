"use client";

/**
 * "Search the court" (design portal-cases, decision 9; plan Figure 7, local first): with `cases.search_court`, by CNR,
 * by case type + number + year, by filing case type + filing number + year, or by party or advocate name + year +
 * pending / disposed / both (design search-court-advocate-filing, decision 9). The answer lists the cases found (now
 * stored, so the next local search finds them), the cases created and the rows the court returned that are not
 * stored; no court-call count is shown (the 14 Oct owner rule). A capped advocate search says how many more cases are
 * being added in the background, or that the court found too many and more of the name is needed (design
 * safety-fixes, decision 14). A row without court details offers "Fetch details".
 * A local search run with the advocate field opens on "Advocate name" with the same words. The button is disabled
 * while a search runs and a court search is never repeated automatically. The button is secondary: the page keeps one primary,
 * the filter bar's Apply (design portal-ui-redesign, decision 16). When a CNR, case-number or filing search finds
 * nothing, a holder of `cases.enter` is offered "Not Found? Enter This Case" (design manual-case-entry, decision 55).
 * An answer is narrowed with Search These Results and sorted in the browser (design list-search, decision 21): neither
 * sends the court search again, since each court search spends the hourly allowance.
 */
import Link from "next/link";
import { useState } from "react";

import {
  Button,
  CaseLink,
  EmptyState,
  ErrorBanner,
  ListCount,
  ListSearch,
  ListSort,
  ListToolbar,
  NoMatches,
  Notice,
  OrderLine,
  SelectField,
  TextField,
  type SortOption,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { useCaseTypes, useMe } from "@/lib/api/hooks";
import type { CaseSearchItem, CourtSearchOut } from "@/lib/api/types";
import { enterDepartments, enterFromSearch } from "@/lib/caseEntry";
import { formatDate } from "@/lib/format";
import { matchesWords, searchShown } from "@/lib/listSearch";
import { T } from "@/lib/messages";
import { sortRows, type Sortable, type SortState } from "@/lib/sort";
import { useListState } from "@/lib/useListState";
import { apiCasePath } from "@/lib/refs";
import { useAction } from "@/lib/useAction";

import { CaseResults } from "./CaseResults";

type Kind = "cnr" | "case_number" | "filing" | "party" | "advocate";
type Unmatched = CourtSearchOut["unmatched"][number];

const LC = T.list.admin.court;

/** The court answer's orders besides the court's own (design list-search, A15). */
export const COURT_SORTS: SortOption[] = [
  { key: "case_no", label: T.list.sortNames.caseNo, type: "caseNo" },
  { key: "next_hearing", label: T.list.sortNames.nextHearing, type: "date", firstDir: "asc" },
  { key: "year", label: T.list.sortNames.year, type: "number", labels: T.list.yearLabels },
];
const COURT_SORT_KEYS = COURT_SORTS.map((o) => o.key);

/** The year of a case number as printed ("WP(C)/123/2024" is 2024). */
function yearOf(caseNo: string | null | undefined): number | null {
  const m = /(\d{4})\D*$/.exec(caseNo ?? "");
  return m ? Number(m[1]) : null;
}

function courtSortValue(key: string): (it: CaseSearchItem) => Sortable {
  if (key === "case_no") return (it) => it.case.case_no_text;
  if (key === "next_hearing") return (it) => it.case.next_hearing?.date;
  return (it) => yearOf(it.case.case_no_text);
}

/** The court answer sorted in the browser; null keeps the court's order. */
export function sortCourtItems(items: CaseSearchItem[], sort: SortState | null): CaseSearchItem[] {
  const option = sort ? COURT_SORTS.find((o) => o.key === sort.key) : undefined;
  if (!sort || !option) return items;
  return sortRows(items, courtSortValue(option.key), option.type, sort.dir);
}

/** The texts a result row shows, as the search reads them. */
function itemTexts(it: CaseSearchItem): (string | null | undefined)[] {
  const c = it.case;
  return [c.case_no_text, c.cnr, c.ref_no, c.petitioner_summary, c.respondent_summary, c.next_hearing ? formatDate(c.next_hearing.date) : null];
}

function unmatchedText(u: Unmatched): string {
  return (
    [u.type_name, u.reg_no && u.reg_year ? `${u.reg_no}/${u.reg_year}` : null].filter(Boolean).join(" ") +
    (u.pet_name || u.res_name ? ` — ${u.pet_name ?? "—"} vs ${u.res_name ?? "—"}` : "")
  );
}

function FetchDetails({ item, onFetched }: { item: CaseSearchItem; onFetched: (next: CaseSearchItem) => void }) {
  const action = useAction();
  async function fetchIt() {
    const out = await action.run(() =>
      api<CaseSearchItem>(apiCasePath(item.case.ref_no, "fetch-court"), { method: "POST" }),
    );
    if (out.ok) onFetched(out.value);
  }
  return (
    <span>
      <Button variant="secondary" busy={action.busy} onClick={fetchIt}>
        {T.search.fetchDetails}
      </Button>
      {action.error ? <ErrorBanner error={action.error} /> : null}
      {action.error instanceof ApiError && action.error.code === "already_fetched" ? <CaseLink value={item.case} /> : null}
    </span>
  );
}

export function CourtSearch({
  initialQuery,
  initialField,
  prominent,
}: {
  initialQuery?: string;
  /** The local search's `field`: `advocate` opens on "Advocate name" with the same words. */
  initialField?: string;
  prominent?: boolean;
}) {
  const q = (initialQuery ?? "").trim();
  const looksCnr = /^[A-Za-z]{4}\d{12}$/.test(q);
  const byAdvocate = !!q && !looksCnr && initialField === "advocate";
  const [kind, setKind] = useState<Kind>(looksCnr || !q ? "cnr" : byAdvocate ? "advocate" : "party");
  const [cnr, setCnr] = useState(looksCnr ? q.toUpperCase() : "");
  const [caseType, setCaseType] = useState("");
  const [regNo, setRegNo] = useState("");
  const [regYear, setRegYear] = useState("");
  const [party, setParty] = useState(!looksCnr && !byAdvocate ? q : "");
  const [advocate, setAdvocate] = useState(byAdvocate ? q.slice(0, 99) : "");
  const [filNo, setFilNo] = useState("");
  const [pendDisp, setPendDisp] = useState("P");
  const [result, setResult] = useState<CourtSearchOut | null>(null);
  // what the shown result was searched with: "Not Found? Enter This Case" carries exactly these values
  const [searched, setSearched] = useState<Record<string, unknown> | null>(null);
  const me = useMe();
  const enters = enterDepartments(me.data).length > 0;
  const types = useCaseTypes(kind === "case_number" || kind === "filing");
  const action = useAction();
  const narrow = useListState({ mode: "local", search: "browser", sortKeys: COURT_SORT_KEYS });

  function body(): Record<string, unknown> {
    if (kind === "cnr") return { kind, cnr: cnr.trim().toUpperCase() };
    if (kind === "case_number") return { kind, case_type: caseType, reg_no: Number(regNo), reg_year: Number(regYear) };
    if (kind === "filing") return { kind, case_type: caseType, fil_no: Number(filNo), fil_year: Number(regYear) };
    if (kind === "advocate") return { kind, name: advocate.trim(), reg_year: Number(regYear), pend_disp: pendDisp };
    return { kind, name: party.trim(), reg_year: Number(regYear), pend_disp: pendDisp };
  }

  const typeOptions = (types.data ?? []).map((t) => ({
    value: t.short_name ?? String(t.case_type_code),
    label: t.short_name ? `${t.short_name}${t.full_name ? ` — ${t.full_name}` : ""}` : t.type_name,
  }));
  const pendDispField = (
    <SelectField
      label={T.search.pendDisp}
      options={Object.entries(T.search.pendDispOptions).map(([value, label]) => ({ value, label }))}
      value={pendDisp}
      onChange={(e) => setPendDisp(e.target.value)}
    />
  );

  async function search() {
    if (action.busy) return;
    setResult(null);
    const sent = body();
    const out = await action.run(() => api<CourtSearchOut>("/cases/search-court", { method: "POST", body: sent }));
    if (out.ok) {
      setResult(out.value);
      setSearched(sent);
      narrow.clear();
      narrow.resetSort();
    }
  }

  function replaceItem(next: CaseSearchItem) {
    setResult((r) => (r ? { ...r, items: r.items.map((i) => (i.case.id === next.case.id ? next : i)) } : r));
  }

  const err = action.error;
  const nq = narrow.applied;
  const items = result ? sortCourtItems(result.items.filter((it) => matchesWords(nq, ...itemTexts(it))), narrow.sort) : [];
  const unmatched = result ? result.unmatched.filter((u) => matchesWords(nq, unmatchedText(u))) : [];
  const answered = result ? result.items.length + result.unmatched.length : 0;
  const showNarrow = result !== null && (searchShown(answered, narrow.q) || result.items.length > 1);
  return (
    <section className="card stack" aria-label={T.search.court}>
      <h2>{T.search.court}</h2>
      {prominent ? <p>{T.search.courtHint}</p> : <p className="muted">{T.search.courtHint}</p>}
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void search();
        }}
      >
        <SelectField
          label={T.search.courtBy}
          options={[
            { value: "cnr", label: T.search.byCnr },
            { value: "case_number", label: T.search.byNumber },
            { value: "filing", label: T.search.byFiling },
            { value: "party", label: T.search.byParty },
            { value: "advocate", label: T.search.byAdvocate },
          ]}
          value={kind}
          onChange={(e) => setKind(e.target.value as Kind)}
        />
        {kind === "cnr" ? (
          <TextField
            label={T.search.cnr}
            required
            minLength={16}
            maxLength={16}
            pattern="[A-Za-z]{4}[0-9]{12}"
            className="mono"
            value={cnr}
            onChange={(e) => setCnr(e.target.value)}
          />
        ) : null}
        {kind === "case_number" ? (
          <div className="row">
            <SelectField
              label={T.search.caseType}
              required
              options={typeOptions}
              placeholder={T.search.anyType}
              value={caseType}
              onChange={(e) => setCaseType(e.target.value)}
            />
            <TextField label={T.search.regNo} required type="number" min={1} value={regNo} onChange={(e) => setRegNo(e.target.value)} />
            <TextField label={T.search.regYear} required type="number" min={1950} max={2100} value={regYear} onChange={(e) => setRegYear(e.target.value)} />
          </div>
        ) : null}
        {kind === "filing" ? (
          <div className="row">
            <SelectField
              label={T.search.filingType}
              required
              options={typeOptions}
              placeholder={T.search.anyType}
              value={caseType}
              onChange={(e) => setCaseType(e.target.value)}
            />
            <TextField label={T.search.filNo} required type="number" min={1} max={9999999} value={filNo} onChange={(e) => setFilNo(e.target.value)} />
            <TextField label={T.search.filYear} required type="number" min={1950} max={2100} value={regYear} onChange={(e) => setRegYear(e.target.value)} />
          </div>
        ) : null}
        {kind === "party" ? (
          <div className="row">
            <TextField label={T.search.party} required minLength={3} maxLength={200} value={party} onChange={(e) => setParty(e.target.value)} />
            <TextField label={T.search.regYear} required type="number" min={1950} max={2100} value={regYear} onChange={(e) => setRegYear(e.target.value)} />
            {pendDispField}
          </div>
        ) : null}
        {kind === "advocate" ? (
          <div className="stack">
            <div className="row">
              <TextField
                label={T.search.advocate}
                required
                minLength={3}
                maxLength={99}
                value={advocate}
                onChange={(e) => setAdvocate(e.target.value)}
              />
              <TextField label={T.search.regYear} required type="number" min={1950} max={2100} value={regYear} onChange={(e) => setRegYear(e.target.value)} />
              {pendDispField}
            </div>
            <p className="muted">{T.search.advocateHint}</p>
          </div>
        ) : null}
        <div>
          <Button type="submit" variant="secondary" busy={action.busy}>
            {T.search.courtGo}
          </Button>
        </div>
      </form>
      <ErrorBanner error={err} />
      {result ? (
        <div className="stack">
          {result.source === "local" ? <Notice>{T.search.courtLocal}</Notice> : null}
          <Notice>{T.search.courtFound(result.items.length, result.created)}</Notice>
          {result.queued ? <Notice>{T.search.courtQueued(result.queued)}</Notice> : null}
          {result.not_stored ? <Notice>{T.search.courtNotStored(result.court_cases ?? 0, result.created)}</Notice> : null}
          {showNarrow ? (
            <ListToolbar
              search={
                searchShown(answered, narrow.q) ? (
                  <ListSearch label={LC.searchLabel} placeholder={LC.placeholder} value={narrow.q} onChange={narrow.setQ} />
                ) : null
              }
              sort={<ListSort options={COURT_SORTS} sort={narrow.sort} onSort={narrow.setSort} defaultLabel={LC.defaultOrder} />}
              order={<OrderLine options={COURT_SORTS} sort={narrow.sort} defaultLabel={LC.defaultOrder} onReset={narrow.resetSort} />}
              count={
                nq ? (
                  <ListCount shown={items.length + unmatched.length} total={answered} noun={LC.noun} nounOne={LC.nounOne} searching />
                ) : null
              }
            />
          ) : null}
          {nq && items.length === 0 && unmatched.length === 0 ? <NoMatches q={nq} onClear={narrow.clear} /> : null}
          {result.items.length === 0 ? (
            <EmptyState title={T.search.noneTitle}>
              {T.search.none}
              {/* design manual-case-entry, decision 55: the Enter a Case form with the court, kind and values filled in */}
              {enters && searched && enterFromSearch(searched) ? (
                <>
                  {" "}
                  <Link href={enterFromSearch(searched)!}>{T.entry.notFoundLink}</Link>
                </>
              ) : null}
            </EmptyState>
          ) : items.length > 0 ? (
            <CaseResults
              items={items}
              caption={T.search.results}
              sort={narrow.sort}
              onSort={(next) => narrow.setSort(next)}
              onStackedChange={narrow.setStacked}
              extra={(it) =>
                it.dossier_status !== "fetched" ? <FetchDetails item={it} onFetched={replaceItem} /> : null
              }
            />
          ) : null}
          {unmatched.length > 0 ? (
            <div>
              <h3>{T.search.unmatched}</h3>
              <ul>
                {unmatched.map((u, i) => (
                  <li key={i}>{unmatchedText(u)}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
