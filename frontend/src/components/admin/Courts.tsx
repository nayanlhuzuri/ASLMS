"use client";

/**
 * Administration → Courts and Forums (design manual-case-entry, decisions 3, 4 and 55) on the Settings template, for
 * the Super Administrator (`admin.courts`; the API refuses everyone else). One list of every court and forum with
 * Filter Layout B (Search as the hero, Level, NAPIX or Not NAPIX and Status), the page's one primary Add Forum, and per
 * row the Case Types page, Edit, Deactivate and Reactivate for a forum kept here, and Load Case Types for a court read
 * from NAPIX (queued; the runner makes the call). A court read from NAPIX is never edited here: the API answers
 * `not_forum` and the row shows no such action. The filters live in the address.
 */
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  Badge,
  Button,
  buttonClass,
  type Column,
  ConfirmDialog,
  DataTable,
  EmptyState,
  ErrorBanner,
  FilterCard,
  isUpdating,
  Loading,
  numCell,
  Pagination,
  SelectField,
  TextArea,
  TextField,
  Updating,
  useToast,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import type { CourtAdmin, CourtsPage, LoadCaseTypes } from "@/lib/api/types";
import { formatNumber } from "@/lib/format";
import { labelFor } from "@/lib/displayLabels";
import { COURT_ERRORS, T } from "@/lib/messages";
import { offsetOf, queryString, type Params } from "@/lib/params";
import { useAction } from "@/lib/useAction";

import a from "./admin.module.css";

const C = T.courtsAdmin;
export const COURTS_KEY = ["admin", "courts"] as const;
const PAGE_SIZE = 50;
const LIST_PATH = "/admin/courts";
const LEVELS = ["hc", "dc", "sc", "tribunal", "other"] as const;
const FAMILIES = ["hc", "dc", "none"] as const;
export const FORUM_LEVELS = ["hc", "sc", "tribunal", "other"] as const;
/** The API's code rule (`bad_code`): 2 to 10 capitals or digits beginning with a letter. */
export const CODE_RE = /^[A-Z][A-Z0-9]{1,9}$/;

interface Filters {
  q: string;
  level: string;
  family: string;
  active: string;
}

export function courtFilters(params: Params): Filters {
  const pick = (v: string | undefined, allowed: readonly string[]) => (v && allowed.includes(v) ? v : "");
  return {
    q: params.q ?? "",
    level: pick(params.level, LEVELS),
    family: pick(params.family, FAMILIES),
    active: pick(params.active, ["true", "false"]),
  };
}

function paramsOf(f: Filters): Params {
  return {
    q: f.q.trim() || undefined,
    level: f.level || undefined,
    family: f.family || undefined,
    active: f.active || undefined,
  };
}

/** The district or place of a court, as one line. */
export function placeOf(c: Pick<CourtAdmin, "district" | "place" | "complex">): string {
  return [c.complex, c.district, c.place].filter((x, i, all) => !!x && all.indexOf(x) === i).join(", ");
}

export function courtPath(id: string): string {
  return `${LIST_PATH}/${encodeURIComponent(id)}`;
}

export function Courts({ params }: { params: Params }) {
  const router = useRouter();
  const toast = useToast();
  const queryClient = useQueryClient();
  const filters = courtFilters(params);
  const offset = offsetOf(params);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<CourtAdmin | null>(null);
  const [turning, setTurning] = useState<CourtAdmin | null>(null);
  const load = useAction();
  const courts = useQuery({
    queryKey: [...COURTS_KEY, filters, offset],
    placeholderData: keepPreviousData,
    queryFn: () =>
      api<CourtsPage>("/admin/courts", {
        query: {
          q: filters.q.trim() || undefined,
          level: filters.level || undefined,
          family: filters.family || undefined,
          active: filters.active || undefined,
          limit: PAGE_SIZE,
          offset: offset || undefined,
        },
      }),
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: COURTS_KEY });

  function go(next: Params) {
    router.push(LIST_PATH + queryString(next));
  }

  async function loadTypes(c: CourtAdmin) {
    const out = await load.run(() => api<LoadCaseTypes>(`/admin/courts/${c.id}/load-case-types`, { method: "POST" }));
    if (out.ok) toast(out.value.queued ? C.loadQueuedToast : C.loadAlreadyToast);
  }

  const columns: Column<CourtAdmin>[] = [
    {
      key: "name",
      header: C.nameCol,
      primary: true,
      rowHeader: true,
      cell: (c) => (
        <span className={a.nameCell}>
          <span>{c.name}</span>
          {c.short_name && c.short_name !== c.name ? <span className="muted">{c.short_name}</span> : null}
        </span>
      ),
    },
    { key: "level", header: C.levelCol, cell: (c) => labelFor(C.levels, c.level) },
    { key: "code", header: C.codeCol, cell: (c) => (c.ref_code ? <span className="mono">{c.ref_code}</span> : "—") },
    { key: "place", header: C.placeCol, hideOnPhone: true, cell: (c) => placeOf(c) || "—" },
    {
      key: "source",
      header: C.sourceCol,
      cell: (c) => (c.editable ? <Badge>{C.keptBadge}</Badge> : <Badge tone="info">{C.napixBadge}</Badge>),
    },
    { key: "types", header: C.typesCol, align: "right", cell: (c) => <span className={numCell}>{formatNumber(c.case_types)}</span> },
    { key: "cases", header: C.casesCol, align: "right", cell: (c) => <span className={numCell}>{formatNumber(c.cases)}</span> },
    {
      key: "status",
      header: C.statusCol,
      cell: (c) => (c.is_active ? <Badge tone="success">{C.activeOptions.true}</Badge> : <Badge>{C.activeOptions.false}</Badge>),
    },
    {
      key: "actions",
      header: <span className="visually-hidden">{C.actionsCol}</span>,
      label: C.actionsCol,
      actions: true,
      align: "right",
      cell: (c) => (
        <span className={a.rowActions}>
          <Link href={courtPath(c.id)} className={buttonClass("ghost", "sm")} aria-label={C.typesTitle(c.name)}>
            {C.caseTypesButton}
          </Link>
          {c.editable ? (
            <>
              <Button variant="ghost" size="sm" onClick={() => setEditing(c)}>
                {C.editButton}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setTurning(c)}>
                {c.is_active ? C.deactivateButton : C.reactivateButton}
              </Button>
            </>
          ) : (
            <Button variant="ghost" size="sm" busy={load.busy} onClick={() => void loadTypes(c)}>
              {C.loadTypesButton}
            </Button>
          )}
        </span>
      ),
    },
  ];

  return (
    <section className="stack" aria-label={C.title}>
      <div className={a.groupHead}>
        <div>
          <h2>{C.title}</h2>
          <p className="muted">{C.intro}</p>
        </div>
        {/* the page's one primary */}
        <Button variant="primary" onClick={() => setAdding(true)}>
          {C.addButton}
        </Button>
      </div>
      <CourtFilters key={queryString(paramsOf(filters))} initial={filters} onSearch={(f) => go(paramsOf(f))} />
      <ErrorBanner error={load.error} messages={COURT_ERRORS} />
      {courts.isPending ? <Loading /> : null}
      <ErrorBanner error={courts.error} onRetry={() => void courts.refetch()} />
      {courts.data ? (
        <Updating active={isUpdating(courts)} className="stack">
          {courts.data.items.length === 0 ? (
            <EmptyState title={C.emptyTitle}>{C.emptyText}</EmptyState>
          ) : (
            <>
              <p className="muted">{C.count(courts.data.total)}</p>
              <DataTable caption={C.title} rows={courts.data.items} rowKey={(c) => c.id} columns={columns} />
              <Pagination
                offset={offset}
                limit={PAGE_SIZE}
                total={courts.data.total}
                onChange={(next) => go({ ...paramsOf(filters), offset: next ? String(next) : undefined })}
              />
            </>
          )}
        </Updating>
      ) : null}
      {adding ? (
        <ForumDialog
          onClose={() => setAdding(false)}
          onSaved={(c) => {
            setAdding(false);
            toast(C.addedToast(c.name));
            void refresh();
          }}
        />
      ) : null}
      {editing ? (
        <ForumDialog
          court={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            toast(C.savedToast);
            void refresh();
          }}
        />
      ) : null}
      {turning ? (
        <TurnForum
          court={turning}
          onClose={() => setTurning(null)}
          onSaved={(c) => {
            setTurning(null);
            toast(c.is_active ? C.reactivatedToast : C.deactivatedToast);
            void refresh();
          }}
        />
      ) : null}
    </section>
  );
}

function CourtFilters({ initial, onSearch }: { initial: Filters; onSearch: (f: Filters) => void }) {
  const [draft, setDraft] = useState<Filters>(initial);
  return (
    <FilterCard
      label={C.title}
      // Add Forum is the page's primary
      submitVariant="secondary"
      onSubmit={() => onSearch(draft)}
      hero={
        <TextField
          label={C.searchField}
          hint={C.searchHint}
          maxLength={100}
          value={draft.q}
          onChange={(e) => setDraft({ ...draft, q: e.target.value })}
        />
      }
    >
      <SelectField
        label={C.levelField}
        value={draft.level}
        options={[{ value: "", label: C.anyOption }, ...LEVELS.map((l) => ({ value: l, label: C.levels[l]! }))]}
        onChange={(e) => setDraft({ ...draft, level: e.target.value })}
      />
      <SelectField
        label={C.sourceField}
        value={draft.family}
        options={[{ value: "", label: C.anyOption }, ...FAMILIES.map((f) => ({ value: f, label: C.sources[f]! }))]}
        onChange={(e) => setDraft({ ...draft, family: e.target.value })}
      />
      <SelectField
        label={C.activeField}
        value={draft.active}
        options={[
          { value: "", label: C.anyOption },
          { value: "true", label: C.activeOptions.true! },
          { value: "false", label: C.activeOptions.false! },
        ]}
        onChange={(e) => setDraft({ ...draft, active: e.target.value })}
      />
    </FilterCard>
  );
}

/** The body of Add Forum, or of Edit Forum (only the changed fields; the code is locked once a case uses it). */
export function forumBody(
  court: Pick<CourtAdmin, "name" | "short_name" | "place" | "ref_code"> | undefined,
  draft: { name: string; level: string; code: string; shortName: string; place: string },
): Record<string, unknown> {
  const trimmed = {
    name: draft.name.trim(),
    ref_code: draft.code.trim().toUpperCase(),
    short_name: draft.shortName.trim() || null,
    place: draft.place.trim() || null,
  };
  if (!court) {
    return {
      name: trimmed.name,
      level: draft.level,
      ref_code: trimmed.ref_code,
      ...(trimmed.short_name ? { short_name: trimmed.short_name } : {}),
      ...(trimmed.place ? { place: trimmed.place } : {}),
    };
  }
  const out: Record<string, unknown> = {};
  if (trimmed.name !== court.name) out.name = trimmed.name;
  if (trimmed.ref_code !== (court.ref_code ?? "")) out.ref_code = trimmed.ref_code;
  if (trimmed.short_name !== (court.short_name ?? null)) out.short_name = trimmed.short_name;
  if (trimmed.place !== (court.place ?? null)) out.place = trimmed.place;
  return out;
}

function ForumDialog({
  court,
  onClose,
  onSaved,
}: {
  court?: CourtAdmin;
  onClose: () => void;
  onSaved: (c: CourtAdmin) => void;
}) {
  const [name, setName] = useState(court?.name ?? "");
  const [level, setLevel] = useState(court?.level ?? "");
  const [code, setCode] = useState(court?.ref_code ?? "");
  const [shortName, setShortName] = useState(court?.short_name ?? "");
  const [place, setPlace] = useState(court?.place ?? "");
  const [tried, setTried] = useState(false);
  const action = useAction();
  const codeLocked = !!court && court.cases > 0;
  const codeBad = !CODE_RE.test(code.trim().toUpperCase());
  const problems = {
    name: !name.trim() ? T.entry.required : undefined,
    level: !court && !level ? T.entry.required : undefined,
    code: !codeLocked && codeBad ? COURT_ERRORS.bad_code!({}) : undefined,
  };

  async function save() {
    setTried(true);
    if (problems.name || problems.level || problems.code) return;
    const body = forumBody(court, { name, level, code, shortName, place });
    if (court && Object.keys(body).length === 0) {
      onClose();
      return;
    }
    const out = await action.run(() =>
      court
        ? api<CourtAdmin>(`/admin/courts/${court.id}`, { method: "PATCH", body })
        : api<CourtAdmin>("/admin/courts", { method: "POST", body }),
    );
    if (out.ok) onSaved(out.value);
  }

  return (
    <ConfirmDialog
      open
      title={court ? C.editTitle : C.addTitle}
      subtitle={court ? court.name : C.addIntro}
      confirmLabel={C.saveButton}
      busy={action.busy}
      error={action.error}
      messages={COURT_ERRORS}
      onConfirm={() => void save()}
      onClose={onClose}
    >
      <TextField
        label={C.nameField}
        required
        maxLength={200}
        value={name}
        error={tried ? problems.name : undefined}
        onChange={(e) => setName(e.target.value)}
      />
      {court ? null : (
        <SelectField
          label={C.formLevelField}
          required
          value={level}
          placeholder={C.levelPlaceholder}
          options={FORUM_LEVELS.map((l) => ({ value: l, label: C.formLevels[l]! }))}
          error={tried ? problems.level : undefined}
          onChange={(e) => setLevel(e.target.value)}
        />
      )}
      <TextField
        label={C.codeField}
        hint={codeLocked ? C.codeLockedHint : C.codeHint}
        required
        disabled={codeLocked}
        maxLength={10}
        className="mono"
        value={code}
        error={tried ? problems.code : undefined}
        onChange={(e) => setCode(e.target.value.toUpperCase())}
      />
      <TextField label={C.shortNameField} maxLength={60} value={shortName} onChange={(e) => setShortName(e.target.value)} />
      <TextField label={C.placeField} maxLength={200} value={place} onChange={(e) => setPlace(e.target.value)} />
    </ConfirmDialog>
  );
}

function TurnForum({ court, onClose, onSaved }: { court: CourtAdmin; onClose: () => void; onSaved: (c: CourtAdmin) => void }) {
  const on = !court.is_active;
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const action = useAction();
  const bad = !reason.trim();
  async function save() {
    setTried(true);
    if (bad) return;
    const out = await action.run(() =>
      api<CourtAdmin>(`/admin/courts/${court.id}/${on ? "reactivate" : "deactivate"}`, {
        method: "POST",
        body: { reason: reason.trim() },
      }),
    );
    if (out.ok) onSaved(out.value);
  }
  return (
    <ConfirmDialog
      open
      title={on ? C.reactivateTitle : C.deactivateTitle}
      subtitle={court.name}
      confirmLabel={on ? C.reactivateButton : C.deactivateButton}
      danger={!on}
      busy={action.busy}
      error={action.error}
      messages={COURT_ERRORS}
      onConfirm={() => void save()}
      onClose={onClose}
    >
      {on ? null : <p>{C.deactivateIntro}</p>}
      <TextArea
        label={C.reasonField}
        required
        maxLength={500}
        value={reason}
        error={tried && bad ? T.entry.required : undefined}
        onChange={(e) => setReason(e.target.value)}
      />
    </ConfirmDialog>
  );
}
