"use client";

/**
 * One court's case types (design manual-case-entry, decisions 4 and 55), under Administration → Courts and Forums for
 * the Super Administrator. A forum kept here has its own list: Add Case Type (the page's one primary), Edit, Deactivate
 * and Reactivate, each audited by the API. A court read from NAPIX shows its master read-only, with Load Case Types
 * (queued; the runner makes the call) and a notice when the master has not been read yet. The court's name comes
 * from the courts reference list (there is no single-court read).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import {
  Badge,
  Button,
  type Column,
  ConfirmDialog,
  DataTable,
  EmptyState,
  ErrorBanner,
  Loading,
  Notice,
  TextArea,
  TextField,
  useToast,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { COURTS_KEY as REFERENCE_COURTS_KEY, useCourts } from "@/lib/api/hooks";
import type { CourtCaseType, CourtCaseTypes as CaseTypesOut, LoadCaseTypes } from "@/lib/api/types";
import { COURT_ERRORS, T } from "@/lib/messages";
import { useAction } from "@/lib/useAction";

import a from "./admin.module.css";
import { COURTS_KEY } from "./Courts";

const C = T.courtsAdmin;

export function CourtCaseTypes({ courtId }: { courtId: string }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const active = useCourts(true);
  const inactive = useCourts(false);
  const court =
    active.data?.items.find((c) => c.id === courtId) ?? inactive.data?.items.find((c) => c.id === courtId) ?? null;
  const types = useQuery({
    queryKey: [...COURTS_KEY, courtId, "case-types"],
    queryFn: () => api<CaseTypesOut>(`/admin/courts/${encodeURIComponent(courtId)}/case-types`),
  });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<CourtCaseType | null>(null);
  const [turning, setTurning] = useState<CourtCaseType | null>(null);
  const load = useAction();
  // a forum is kept here and has no NAPIX family (the API answers `family` null)
  const forum = !!court && !court.family;
  const back = (
    <Link href="/admin/courts" className="muted">
      {C.backToList}
    </Link>
  );

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: COURTS_KEY });
    void queryClient.invalidateQueries({ queryKey: REFERENCE_COURTS_KEY });
  }

  async function loadTypes() {
    const out = await load.run(() => api<LoadCaseTypes>(`/admin/courts/${courtId}/load-case-types`, { method: "POST" }));
    if (out.ok) toast(out.value.queued ? C.loadQueuedToast : C.loadAlreadyToast);
  }

  if (active.isPending || (!court && inactive.isPending)) return <Loading />;
  if (!court) {
    return (
      <section className="stack">
        <ErrorBanner error={active.error ?? inactive.error} onRetry={() => void active.refetch()} />
        <EmptyState title={C.courtNotFound}>{back}</EmptyState>
      </section>
    );
  }

  const columns: Column<CourtCaseType>[] = [
    {
      key: "short",
      header: C.typeShortCol,
      primary: true,
      rowHeader: true,
      cell: (t) => t.short_name ?? t.type_name,
    },
    { key: "full", header: C.typeFullCol, cell: (t) => t.full_name ?? "—" },
    ...(forum
      ? []
      : [{ key: "code", header: C.typeCodeCol, cell: (t: CourtCaseType) => (t.case_type_code === null || t.case_type_code === undefined ? "—" : <span className="mono">{t.case_type_code}</span>) }]),
    {
      key: "status",
      header: C.typeStatusCol,
      cell: (t) => (t.is_active ? <Badge tone="success">{C.activeOptions.true}</Badge> : <Badge>{C.activeOptions.false}</Badge>),
    },
    ...(forum
      ? [
          {
            key: "actions",
            header: <span className="visually-hidden">{C.actionsCol}</span>,
            label: C.actionsCol,
            actions: true,
            align: "right" as const,
            cell: (t: CourtCaseType) => (
              <span className={a.rowActions}>
                <Button variant="ghost" size="sm" onClick={() => setEditing(t)}>
                  {C.editButton}
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setTurning(t)}>
                  {t.is_active ? C.deactivateButton : C.reactivateButton}
                </Button>
              </span>
            ),
          },
        ]
      : []),
  ];

  return (
    <section className="stack" aria-label={C.typesTitle(court.name)}>
      {back}
      <div className={a.groupHead}>
        <div>
          <h2>{C.typesTitle(court.name)}</h2>
          <p className="muted">{forum ? C.typesForumIntro : C.typesNapixNotice}</p>
        </div>
        {forum ? (
          <Button variant="primary" onClick={() => setAdding(true)}>
            {C.addTypeButton}
          </Button>
        ) : court.family === "dc" || court.family === "hc" ? (
          <Button variant="secondary" busy={load.busy} onClick={() => void loadTypes()}>
            {C.loadTypesButton}
          </Button>
        ) : null}
      </div>
      <ErrorBanner error={load.error} messages={COURT_ERRORS} />
      {types.isPending ? <Loading /> : null}
      <ErrorBanner error={types.error} onRetry={() => void types.refetch()} />
      {types.data && !forum && !types.data.loaded ? <Notice tone="warning">{C.typesNotLoadedNotice}</Notice> : null}
      {types.data ? (
        types.data.items.length === 0 ? (
          forum ? (
            <EmptyState title={C.typesEmptyTitle}>{C.typesEmptyText}</EmptyState>
          ) : null
        ) : (
          <DataTable caption={C.typesTitle(court.name)} rows={types.data.items} rowKey={(t) => t.id} columns={columns} />
        )
      ) : null}
      {adding ? (
        <TypeDialog
          courtId={courtId}
          onClose={() => setAdding(false)}
          onSaved={(t) => {
            setAdding(false);
            toast(C.typeAddedToast(t.short_name ?? t.type_name));
            refresh();
          }}
        />
      ) : null}
      {editing ? (
        <TypeDialog
          courtId={courtId}
          type={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            toast(C.typeSavedToast);
            refresh();
          }}
        />
      ) : null}
      {turning ? (
        <TurnType
          type={turning}
          onClose={() => setTurning(null)}
          onSaved={(t) => {
            setTurning(null);
            toast(t.is_active ? C.typeReactivatedToast : C.typeDeactivatedToast);
            refresh();
          }}
        />
      ) : null}
    </section>
  );
}

/** The body of Add Case Type, or of Edit (only what changed). */
export function typeBody(type: Pick<CourtCaseType, "short_name" | "full_name"> | undefined, short: string, full: string) {
  const s = short.trim();
  const f = full.trim() || null;
  if (!type) return { short_name: s, ...(f ? { full_name: f } : {}) };
  const out: Record<string, unknown> = {};
  if (s !== (type.short_name ?? "")) out.short_name = s;
  if (f !== (type.full_name ?? null)) out.full_name = f;
  return out;
}

function TypeDialog({
  courtId,
  type,
  onClose,
  onSaved,
}: {
  courtId: string;
  type?: CourtCaseType;
  onClose: () => void;
  onSaved: (t: CourtCaseType) => void;
}) {
  const [short, setShort] = useState(type?.short_name ?? "");
  const [full, setFull] = useState(type?.full_name ?? "");
  const [tried, setTried] = useState(false);
  const action = useAction();
  const bad = !short.trim();
  async function save() {
    setTried(true);
    if (bad) return;
    const body = typeBody(type, short, full);
    if (type && Object.keys(body).length === 0) {
      onClose();
      return;
    }
    const out = await action.run(() =>
      type
        ? api<CourtCaseType>(`/admin/case-types/${type.id}`, { method: "PATCH", body })
        : api<CourtCaseType>(`/admin/courts/${courtId}/case-types`, { method: "POST", body }),
    );
    if (out.ok) onSaved(out.value);
  }
  return (
    <ConfirmDialog
      open
      title={type ? C.editTypeTitle : C.addTypeTitle}
      confirmLabel={C.saveButton}
      busy={action.busy}
      error={action.error}
      messages={COURT_ERRORS}
      onConfirm={() => void save()}
      onClose={onClose}
    >
      <TextField
        label={C.typeShortField}
        hint={C.typeShortHint}
        required
        maxLength={60}
        value={short}
        error={tried && bad ? T.entry.required : undefined}
        onChange={(e) => setShort(e.target.value)}
      />
      <TextField label={C.typeFullField} maxLength={300} value={full} onChange={(e) => setFull(e.target.value)} />
    </ConfirmDialog>
  );
}

function TurnType({ type, onClose, onSaved }: { type: CourtCaseType; onClose: () => void; onSaved: (t: CourtCaseType) => void }) {
  const on = !type.is_active;
  const [reason, setReason] = useState("");
  const action = useAction();
  async function save() {
    const out = await action.run(() =>
      api<CourtCaseType>(`/admin/case-types/${type.id}/${on ? "reactivate" : "deactivate"}`, {
        method: "POST",
        body: { reason: reason.trim() || null },
      }),
    );
    if (out.ok) onSaved(out.value);
  }
  return (
    <ConfirmDialog
      open
      title={on ? C.reactivateButton : C.deactivateButton}
      subtitle={type.short_name ?? type.type_name}
      confirmLabel={on ? C.reactivateButton : C.deactivateButton}
      danger={!on}
      busy={action.busy}
      error={action.error}
      messages={COURT_ERRORS}
      onConfirm={() => void save()}
      onClose={onClose}
    >
      <TextArea label={C.typeReasonField} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
    </ConfirmDialog>
  );
}
