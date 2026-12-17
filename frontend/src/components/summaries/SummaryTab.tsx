"use client";

/**
 * The case page's AI Summary tab (`/cases/[ref]/summary`; design similar-and-summaries-portal, decisions 3 to 8): shown
 * by the Assistant tab's rule (`showsAssistant`). It reads `GET /cases/{ref}/summary`, asks for the summary once per
 * visit when the rule of decision 4 says so (opening the tab is the owner's "first open"), reads again every 15 s while
 * the summary is being written (only while the page is visible) and draws the state in words. "Versions (n)" opens the
 * history; Read shows an older version through `?version={id}` (shareable and reload-safe), with the notice and "Back to
 * the Current Summary". The tab has no primary: the case page's one primary stays the header's workflow action.
 */
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { EmptyState, ErrorBanner, Loading, Notice } from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { AiSummary, AiSummaryVersion } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { apiCasePath, casePath } from "@/lib/refs";
import { showsAssistant } from "@/lib/routes";

import { LabelStrip, SummaryView, useSummary, VersionBody, VersionsButton, summaryKey } from "./SummaryBlock";
import { summaryBase } from "./SummarySource";
import { SummaryVersions } from "./SummaryVersions";
import s from "./summaries.module.css";

const S = T.summaries;

/** An older version (decision 8): the notice with its place among the versions and Back to the Current Summary; its
 * citations open their passages against that version's id; an unknown version says so. Nothing is requested here. */
function OlderVersion({ caseRef, base, id }: { caseRef: string; base: string; id: string }) {
  const current = useQuery({ queryKey: summaryKey(base), queryFn: () => api<AiSummary>(base), retry: false });
  const q = useQuery({
    queryKey: [...summaryKey(base), "version", id],
    queryFn: () => api<AiSummaryVersion>(`${base}/versions/${encodeURIComponent(id)}`),
    retry: false,
  });
  const back = <Link href={casePath(caseRef, "summary")}>{S.backToCurrent}</Link>;
  if (q.isPending) return <Loading />;
  if (q.error instanceof ApiError && (q.error.status === 404 || q.error.status === 422)) {
    return (
      <div className={s.older}>
        <Notice>{S.unknownVersion}</Notice>
        {back}
      </div>
    );
  }
  if (q.error || !q.data) return <ErrorBanner error={q.error} onRetry={() => void q.refetch()} />;
  const v = q.data;
  return (
    <div className={s.summary}>
      {current.data ? <LabelStrip label={current.data.label} /> : null}
      <div className={s.older}>
        <Notice>{S.olderNotice(v.version, current.data?.versions ?? v.version, formatDate(v.written_at))}</Notice>
        {back}
      </div>
      <VersionBody version={v} subject="case" caseRef={caseRef} base={base} />
    </div>
  );
}

export function SummaryTab({ caseRef }: { caseRef: string }) {
  const me = useMe();
  const router = useRouter();
  const pathname = usePathname() ?? casePath(caseRef, "summary");
  const version = useSearchParams()?.get("version") ?? null;
  const base = summaryBase(apiCasePath(caseRef));
  const allowed = showsAssistant(me.data);
  const { query, sending, requestError } = useSummary(base, "case", { enabled: allowed && !version, poll: true });
  const [versionsOpen, setVersionsOpen] = useState(false);
  if (me.isPending) return <Loading />;
  if (!allowed) return <EmptyState>{T.assistant.off}</EmptyState>;
  return (
    <section className="stack" aria-label={S.tabTitle} data-ui="summary-tab">
      {version ? (
        <OlderVersion caseRef={caseRef} base={base} id={version} />
      ) : query.isPending ? (
        <Loading />
      ) : query.error || !query.data ? (
        <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <SummaryView
          data={query.data}
          subject="case"
          caseRef={caseRef}
          base={base}
          sending={sending}
          requestError={requestError}
          extra={<VersionsButton count={query.data.versions} onOpen={() => setVersionsOpen(true)} />}
        />
      )}
      <SummaryVersions
        open={versionsOpen}
        onClose={() => setVersionsOpen(false)}
        base={base}
        caseRef={caseRef}
        subject="case"
        onRead={(id) => router.push(`${pathname}?version=${encodeURIComponent(id)}`)}
      />
    </section>
  );
}
