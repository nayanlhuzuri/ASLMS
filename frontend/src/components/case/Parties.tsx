"use client";

/**
 * The Parties tab (design portal-cases, decision 10): every party and advocate, former ones behind "Show former"
 * (`include_former`), counsel codes shown. Design list-search, round 4: one Search Parties and Advocates field over
 * both tables, filtered in the browser (the API answers both whole; a case may have 1,855 parties) on the name, role or
 * side and code each row shows; both stay in the court's order.
 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import {
  CheckField,
  DataTable,
  EmptyState,
  ErrorBanner,
  isUpdating,
  keepPreviousWithin,
  ListCount,
  ListSearch,
  ListToolbar,
  Loading,
  NoMatches,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { caseKey } from "@/lib/api/hooks";
import type { Parties as PartiesOut } from "@/lib/api/types";
import { matchesWords, searchShown } from "@/lib/listSearch";
import { T } from "@/lib/messages";
import { apiCasePath } from "@/lib/refs";
import { useListState } from "@/lib/useListState";

export function Parties({ caseRef }: { caseRef: string }) {
  const [former, setFormer] = useState(false);
  const search = useListState({ mode: "local", search: "browser" });
  const LP = T.list.casePage.parties;
  const list = useQuery({
    queryKey: [...caseKey(caseRef), "parties", former],
    placeholderData: keepPreviousWithin(caseKey(caseRef), 2),
    queryFn: () =>
      api<PartiesOut>(`${apiCasePath(caseRef)}/parties`, { query: { include_former: former || undefined } }),
  });
  const q = search.applied;
  const all = list.data ? list.data.parties.length + list.data.advocates.length : 0;
  const parties = (list.data?.parties ?? []).filter((p) => matchesWords(q, p.name, p.role, p.party_no, p.address));
  const advocates = (list.data?.advocates ?? []).filter((a) => matchesWords(q, a.name_as_listed, a.side, a.counsel_code, a.bar_reg_no));
  const showSearch = searchShown(all, search.q);
  const none = q !== "" && parties.length === 0 && advocates.length === 0;
  const noMatch = <EmptyState compact>{T.list.noMatches(q)}</EmptyState>;
  return (
    <div className="stack">
      <ListToolbar
        search={
          showSearch ? <ListSearch label={LP.searchLabel} placeholder={LP.placeholder} value={search.q} onChange={search.setQ} onClear={search.clear} /> : undefined
        }
        count={
          list.data && showSearch ? (
            <ListCount shown={parties.length + advocates.length} total={all} noun={LP.noun} nounOne={LP.nounOne} searching={q !== ""} />
          ) : undefined
        }
        label={showSearch ? undefined : T.case.parties}
      >
        <CheckField label={T.case.showFormer} checked={former} onChange={(e) => setFormer(e.target.checked)} inline />
      </ListToolbar>
      {list.isPending ? <Loading /> : null}
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.data && none ? <NoMatches q={q} onClear={search.clear} /> : null}
      {list.data && !none ? (
        <Updating active={isUpdating(list)} className="stack">
          <section aria-label={T.case.parties}>
            <h2>{T.case.parties}</h2>
            {list.data.parties.length === 0 ? (
              <EmptyState>{T.case.none}</EmptyState>
            ) : parties.length === 0 ? (
              noMatch
            ) : (
              <DataTable
                caption={T.case.parties}
                rows={parties}
                rowKey={(p) => `${p.role}-${p.party_no}-${p.name}`}
                columns={[
                  { key: "role", header: T.case.role, cell: (p) => p.role },
                  { key: "no", header: "#", label: T.case.partyNo, align: "right", cell: (p) => p.party_no },
                  {
                    key: "name",
                    header: T.case.name,
                    primary: true,
                    cell: (p) => (
                      <>
                        {p.name}
                        {!p.is_current ? <span className="muted"> ({T.case.former})</span> : null}
                      </>
                    ),
                  },
                  { key: "address", header: T.case.address, cell: (p) => p.address ?? "—" },
                ]}
              />
            )}
          </section>
          <section aria-label={T.case.advocates}>
            <h2>{T.case.advocates}</h2>
            {list.data.advocates.length === 0 ? (
              <EmptyState>{T.case.none}</EmptyState>
            ) : advocates.length === 0 ? (
              noMatch
            ) : (
              <DataTable
                caption={T.case.advocates}
                rows={advocates.map((a, i) => ({ a, i }))}
                rowKey={({ a, i }) => `${a.side}-${a.name_as_listed}-${i}`}
                columns={[
                  { key: "side", header: T.case.side, cell: ({ a }) => a.side },
                  {
                    key: "name",
                    header: T.case.name,
                    primary: true,
                    cell: ({ a }) => (
                      <>
                        {a.name_as_listed}
                        {a.bar_reg_no ? <span className="muted"> · {a.bar_reg_no}</span> : null}
                        {!a.is_current ? <span className="muted"> ({T.case.former})</span> : null}
                      </>
                    ),
                  },
                  { key: "codes", header: T.case.counselCodes, cell: ({ a }) => <span className="mono">{a.counsel_code ?? "—"}</span> },
                ]}
              />
            )}
          </section>
        </Updating>
      ) : null}
    </div>
  );
}
