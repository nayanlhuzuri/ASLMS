"use client";

/**
 * One case sheet (`/case-entries/imports/[id]`; design manual-case-entry, round 6, decisions 49 and 55): the summary,
 * Check the Court Records with its progress (the page reads the sheet again every 15 seconds while lookups wait), the
 * review table with what was typed beside the court's record, a tick per exact match and Tick All Exact Matches, and
 * Apply with the plan's fingerprint and a summary of what it will do. The row filter is in the address (`?state=`).
 *
 * The page's one primary is the next step: Check the Court Records while rows wait for a lookup, then Apply Sheet.
 * Every row applied is a claim for the sheet's department made by the officer applying (decision 28); a row held by
 * another department is never claimed. Display only: the API refreshes the rows on every read, refuses an apply whose
 * plan changed (409 `fingerprint_changed`, and the review is read again) and checks every tick.
 */
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import {
  Badge,
  Button,
  Card,
  CaseLink,
  CheckField,
  Chip,
  ChipGroup,
  ConfirmDialog,
  DataTable,
  EmptyState,
  ErrorBanner,
  isUpdating,
  KvList,
  Loading,
  Notice,
  OfficeName,
  PageHeader,
  Pagination,
  ProgressBar,
  Updating,
  useToast,
  type Column,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { CASE_IMPORTS_KEY, useCaseImport, useMe } from "@/lib/api/hooks";
import type { CaseImportApplied, CaseImportDetail, CaseImportLookups, CaseImportRow, CaseImportRowState } from "@/lib/api/types";
import {
  ALL_ROWS,
  appliedLines,
  applyPlan,
  bulkDepartments,
  canApply,
  canLookUp,
  cnrDiffers,
  exactRows,
  lookupProgress,
  recordCase,
  recordParties,
  REVIEW_PAGE,
  ROW_STATES,
  stateTone,
  statusTone,
  typedCase,
  typedParties,
} from "@/lib/caseImport";
import { labelFor } from "@/lib/displayLabels";
import { formatBytes, formatDateTime, formatNumber } from "@/lib/format";
import { CASE_IMPORT_ERRORS, T } from "@/lib/messages";
import { queryString } from "@/lib/params";
import { useAction } from "@/lib/useAction";

import s from "./entry.module.css";

const C = T.caseImport;
// useCaseImport and useCaseImports keep the earlier rows (keepPreviousData) while a filter or page loads

function Typed({ row }: { row: CaseImportRow }) {
  const parties = typedParties(row.typed);
  return (
    <span className={s.case}>
      <span className={s.value}>{typedCase(row.typed)}</span>
      {row.typed.court ? <span className={s.meta}>{row.typed.court}</span> : null}
      {parties ? <span className={s.parties}>{parties}</span> : null}
    </span>
  );
}

function Result({ row }: { row: CaseImportRow }) {
  const note = C.stateNotes[row.state];
  return (
    <span className={s.case}>
      <span className={s.badges}>
        <Badge tone={stateTone(row.state)}>{labelFor(C.rowStates, row.state)}</Badge>
      </span>
      {row.problems.map((p, i) => (
        <span key={i} className={s.meta}>
          {p.column ? `${p.column}: ${p.message}` : p.message}
        </span>
      ))}
      {row.state === "held_elsewhere" && row.holder ? (
        <span className={s.meta}>{C.heldLine(row.holder.department?.name ?? row.holder.department?.code ?? C.emptyCell, row.holder.ref_no)}</span>
      ) : null}
      {row.state === "already_held" && row.holder ? (
        <span className={s.meta}>
          <CaseLink value={{ ref_no: row.holder.ref_no }} visible={!!row.holder.case_id} />
        </span>
      ) : null}
      {row.state === "found" && row.candidates.length > 1 ? <span className={s.meta}>{C.candidatesNote(row.candidates.length)}</span> : null}
      {row.case ? (
        <span className={s.meta}>
          <CaseLink value={{ ref_no: row.case.ref_no }} />
        </span>
      ) : null}
      {note && row.problems.length === 0 ? <span className={s.meta}>{note}</span> : null}
    </span>
  );
}

function Record({ row }: { row: CaseImportRow }) {
  const found = row.court_record;
  if (!found) return <span className="muted">{C.emptyCell}</span>;
  const parties = recordParties(found);
  const differs = cnrDiffers(row);
  return (
    <span className={s.case}>
      <span className={s.value}>
        {recordCase(found)} {differs ? <Badge tone="warning">{C.differs}</Badge> : null}
      </span>
      {found.court ? <span className={s.meta}>{found.court}</span> : null}
      {parties ? <span className={s.parties}>{parties}</span> : null}
      <span className={s.meta}>{labelFor(C.typedStatuses, found.status)}</span>
    </span>
  );
}

function Summary({ imp }: { imp: CaseImportDetail }) {
  const items: [string, ReactNode][] = [
    [C.fileLabel, `${imp.file_name} · ${formatBytes(imp.file_bytes)} · ${C.rowsCount(imp.row_count)}`],
    [C.departmentLabel, <OfficeName key="d" code={imp.department?.code} name={imp.department?.name} />],
    [C.statusLabel, <Badge key="s" tone={statusTone(imp.status)}>{labelFor(C.statuses, imp.status)}</Badge>],
    [C.checkedLabel, C.checkedBy(imp.checked_by, formatDateTime(imp.created_at))],
  ];
  if (imp.lookups_started_at) items.push([C.lookupsLabel, formatDateTime(imp.lookups_started_at)]);
  if (imp.applied_at) items.push([C.appliedLabel, formatDateTime(imp.applied_at)]);
  if (imp.abandoned_at) items.push([C.closedLabel, formatDateTime(imp.abandoned_at)]);
  if (imp.fingerprint && imp.status !== "applied") items.push([C.fingerprintLabel, <span key="f" className="mono">{imp.fingerprint}</span>]);
  return (
    <Card title={C.summaryTitle}>
      <KvList items={items} />
    </Card>
  );
}

export function ImportReview({ id, state, page = 1 }: { id: string; state: CaseImportRowState | null; page?: number }) {
  const me = useMe();
  const router = useRouter();
  const toast = useToast();
  const queryClient = useQueryClient();
  const offset = (page - 1) * REVIEW_PAGE;
  const detail = useCaseImport(id, state ? [state] : [], offset, REVIEW_PAGE);
  const imp = detail.data;
  const applyable = !!imp && canApply(imp);
  // every found row, so the ticks and Tick All Exact Matches cover the whole sheet whatever the page or filter
  const found = useCaseImport(id, ["found"], 0, ALL_ROWS, applyable && (imp?.counts.found ?? 0) > 0);
  const [ticked, setTicked] = useState<ReadonlySet<number>>(new Set());
  const [looking, setLooking] = useState(false);
  const [applying, setApplying] = useState(false);
  const lookUp = useAction();
  const apply = useAction();

  if (me.isPending || detail.isPending) return <Loading />;
  if (!imp) {
    return (
      <div className="stack">
        <PageHeader title={C.oneTitle} />
        <ErrorBanner error={detail.error} onRetry={() => detail.refetch()} />
        {detail.error instanceof ApiError && detail.error.status === 404 ? <EmptyState>{T.notFoundText}</EmptyState> : null}
      </div>
    );
  }

  const deptCode = imp.department?.code ?? "";
  const writer = bulkDepartments(me.data).includes(deptCode);
  const exact = exactRows(found.data?.rows ?? []);
  const tickedExact = exact.filter((n) => ticked.has(n));
  const plan = applyPlan(imp.counts, tickedExact.length);
  const progress = lookupProgress(imp);
  const showTicks = writer && applyable && imp.exact_matches > 0;

  const refresh = () => queryClient.invalidateQueries({ queryKey: CASE_IMPORTS_KEY });
  const go = (next: { state?: CaseImportRowState | null; page?: number }) => {
    const st = next.state === undefined ? state : next.state;
    const p = next.page ?? 1;
    router.replace(`/case-entries/imports/${encodeURIComponent(id)}` + queryString({ state: st ?? undefined, page: p > 1 ? String(p) : undefined }));
  };
  const tick = (n: number, on: boolean) =>
    setTicked((prev) => {
      const next = new Set(prev);
      if (on) next.add(n);
      else next.delete(n);
      return next;
    });

  async function startLookups() {
    const out = await lookUp.run(() => api<CaseImportLookups>(`/case-entries/imports/${encodeURIComponent(id)}/lookups`, { method: "POST" }));
    if (out.ok) {
      setLooking(false);
      toast(C.lookUpToast(out.value.queued, out.value.hours));
      await refresh();
    }
  }

  async function applySheet() {
    const out = await apply.run(() =>
      api<CaseImportApplied>(`/case-entries/imports/${encodeURIComponent(id)}/apply`, {
        method: "POST",
        body: { expect: imp!.fingerprint ?? "", confirm: tickedExact },
      }),
    );
    if (out.ok) {
      setApplying(false);
      setTicked(new Set());
      toast(C.appliedToast((out.value.counts.claimed_court_record ?? 0) + (out.value.counts.entered_by_hand ?? 0)));
    }
    // a changed plan or a finished apply: the review is read again either way
    await refresh();
  }

  const primary = !writer ? undefined : canLookUp(imp) ? (
    <Button onClick={() => setLooking(true)}>{C.lookUpButton}</Button>
  ) : applyable ? (
    <Button onClick={() => (apply.reset(), setApplying(true))}>{C.applyButton}</Button>
  ) : undefined;

  const columns: Column<CaseImportRow>[] = [
    { key: "row", header: C.rowCol, width: "72px", rowHeader: true, cell: (r) => formatNumber(r.row_no) },
    { key: "typed", header: C.typedCol, primary: true, cell: (r) => <Typed row={r} /> },
    { key: "result", header: C.resultCol, cell: (r) => <Result row={r} /> },
    { key: "record", header: C.courtRecordCol, cell: (r) => <Record row={r} /> },
  ];
  if (showTicks) {
    columns.push({
      key: "confirm",
      header: C.confirmCol,
      cell: (r) =>
        r.exact ? (
          <CheckField
            label={C.confirmLabel(r.row_no)}
            hideLabel
            checked={ticked.has(r.row_no)}
            onChange={(e) => tick(r.row_no, e.target.checked)}
          />
        ) : (
          <span className="muted">{C.emptyCell}</span>
        ),
    });
  }

  const chips = ROW_STATES.filter((st) => (imp.counts[st] ?? 0) > 0);
  const applied = appliedLines(imp.applied);

  return (
    <div className="stack">
      <PageHeader title={C.oneTitle} subtitle={imp.file_name} primary={primary} />
      <ErrorBanner error={detail.error} onRetry={() => detail.refetch()} />
      {imp.status === "abandoned" ? <Notice tone="warning">{CASE_IMPORT_ERRORS.abandoned!({})}</Notice> : null}
      <Summary imp={imp} />
      {imp.status === "looking_up" || (imp.lookups_started_at && progress.waiting > 0) ? (
        <Card title={C.progressLabel}>
          <ProgressBar
            label={C.progressLabel}
            segments={[
              { tone: "done", value: progress.done },
              { tone: "waiting", value: progress.waiting },
            ]}
            max={progress.total}
            text={C.progressText(progress.waiting, progress.total)}
          />
          <p className="muted">{C.progressNote}</p>
        </Card>
      ) : null}
      {applied.length > 0 ? (
        <Card title={C.appliedTitle}>
          <KvList items={applied.map((l) => [l.label, formatNumber(l.value)])} />
        </Card>
      ) : null}
      <h2>{C.rowsTitle}</h2>
      <ChipGroup label={C.filterLabel}>
        <Chip on={!state} onClick={() => go({ state: null })}>
          {C.filterAll} ({formatNumber(imp.row_count)})
        </Chip>
        {chips.map((st) => (
          <Chip key={st} on={state === st} onClick={() => go({ state: st })}>
            {labelFor(C.rowStates, st)} ({formatNumber(imp.counts[st] ?? 0)})
          </Chip>
        ))}
      </ChipGroup>
      {showTicks ? (
        <div className="stack">
          <p className="muted">{C.exactNote}</p>
          <div className="row">
            <Button variant="secondary" onClick={() => setTicked(new Set(exact))} disabled={exact.length === 0}>
              {C.tickAll}
            </Button>
            <Button variant="secondary" onClick={() => setTicked(new Set())} disabled={tickedExact.length === 0}>
              {C.untickAll}
            </Button>
          </div>
          <p aria-live="polite">{C.tickedLine(tickedExact.length, imp.exact_matches)}</p>
        </div>
      ) : null}
      <Updating active={isUpdating(detail)} className="stack">
        <DataTable
          caption={C.rowsCaption}
          rows={imp.rows}
          rowKey={(r) => String(r.row_no)}
          empty={<EmptyState>{C.noRowsText}</EmptyState>}
          columns={columns}
        />
        <Pagination offset={offset} limit={REVIEW_PAGE} total={imp.total} onChange={(next) => go({ page: Math.floor(next / REVIEW_PAGE) + 1 })} />
      </Updating>
      <p>
        <Link href="/case-entries/imports">{C.title}</Link>
      </p>
      <ConfirmDialog
        open={looking}
        title={C.lookUpTitle}
        onClose={() => (lookUp.reset(), setLooking(false))}
        onConfirm={() => void startLookups()}
        busy={lookUp.busy}
        error={lookUp.error}
        messages={CASE_IMPORT_ERRORS}
        confirmLabel={C.lookUpConfirm}
      >
        <p>{C.lookUpIntro(imp.counts.ready ?? 0)}</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={applying}
        title={C.applyTitle}
        onClose={() => (apply.reset(), setApplying(false))}
        onConfirm={() => void applySheet()}
        busy={apply.busy}
        error={apply.error}
        messages={CASE_IMPORT_ERRORS}
        confirmLabel={C.applyConfirm}
        confirmDisabled={apply.busy || !plan.any}
      >
        <p>{C.applyIntro(imp.department?.name ?? deptCode)}</p>
        {plan.any ? (
          <ul>
            {plan.claim > 0 ? <li>{C.applyClaim(plan.claim)}</li> : null}
            {plan.byHand > 0 ? <li>{C.applyByHand(plan.byHand)}</li> : null}
            {plan.skip > 0 ? <li>{C.applySkip(plan.skip)}</li> : null}
            {plan.leave > 0 ? <li>{C.applyLeave(plan.leave)}</li> : null}
          </ul>
        ) : (
          <Notice tone="warning">{C.applyNothing}</Notice>
        )}
      </ConfirmDialog>
    </div>
  );
}
