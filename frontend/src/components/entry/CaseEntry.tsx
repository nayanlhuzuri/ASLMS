"use client";

/**
 * A case entered by hand on its case page (design manual-case-entry, decisions 35 to 44 and 55):
 * - `EntryRail`, the rail card "Entered by Hand": who entered it and when, when ASLMS checks the court record again
 *   (or that it cannot), Update After Hearing and Edit Entry;
 * - `FoundLaterNotice`, the Court Record Found notice with This Is Our Case and Not Our Case (the entry's `matches` reach
 *   only the holder; the decision is the officer's own, never automatic);
 * - `EntryRecord`, the Entry Record section of the Details tab: the values as entered now and every version (who,
 *   when, what changed, why), with Edit Entry;
 * - the dialogs Edit Entry (a correction with a reason, only the changed fields sent; on a linked case only Our Side,
 *   the subject and the Insights group), Update After Hearing (with the order of the hearing, optional) and Upload a
 *   Court Order.
 * The buttons show by function and by the holder rule as the page can see it (`holderLike`); the API checks the exact
 * rule on every write and answers 403 `not_holder`.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  Badge,
  Button,
  CheckField,
  ConfirmDialog,
  DataTable,
  DefinitionList,
  Dialog,
  ErrorBanner,
  FileField,
  Loading,
  Notice,
  SelectField,
  TextArea,
  TextField,
  useToast,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { caseKey, useCaseEntry, useCourtCaseTypes, useCourts, useDocumentTypes, useMe, useOfficeNames, useEntrySubjectGroups } from "@/lib/api/hooks";
import type { CaseDetail, CaseEntry, CaseEntryMatch, CaseEntryVersion, DocumentItem, Me } from "@/lib/api/types";
import { can, departmentsOf } from "@/lib/can";
import {
  changedValues,
  detailsValues,
  draftsFromValues,
  fieldName,
  hearingBody,
  hearingProblems,
  holderLike,
  identityProblems,
  identityValues,
  matchNumber,
  matchParties,
  openMatch,
  type DetailsDraft,
  type HearingDraft,
  type Identity,
} from "@/lib/caseEntry";
import { formatDate, formatDateTime } from "@/lib/format";
import { labelFor } from "@/lib/displayLabels";
import { ENTRY_ERRORS, T, UPLOAD_ERRORS } from "@/lib/messages";
import { officeName } from "@/components/ui/OfficeName";
import { apiCasePath } from "@/lib/refs";
import { useAction } from "@/lib/useAction";
import { acceptOf, checkFile, megabytes, todayIst, type FileProblem } from "@/lib/workflow";

import { problemText } from "@/components/workflow/Upload";

import s from "./entry.module.css";
import { CourtPicker, DetailsFields, IdentityFields } from "./fields";

const E = T.entry;

/** The department an entry write acts for: the owning department when it is one of the reader's, else none (the API
 * picks the reader's one membership, or answers `office_required`). */
export function actingOffice(me: Pick<Me, "memberships"> | null | undefined, c: Pick<CaseDetail, "ownership">): string | undefined {
  const owner = c.ownership.primary?.office_code;
  return owner && departmentsOf(me as Pick<Me, "memberships">).includes(owner) ? owner : undefined;
}

/** What the reader may start on this case's entry (display only; the API decides). */
export function entryActions(me: Me | null | undefined, c: CaseDetail) {
  const holder = holderLike(me, c);
  return {
    edit: holder && can(me, "cases.enter"),
    hearing: holder && c.manual_entry && can(me, "next_dates.review"),
    order: c.manual_entry && c.workflow.upload,
    decide: holder && can(me, "cases.enter"),
  };
}

/** "Entered by <office> on <date>". */
export function enteredText(entry: Pick<CaseEntry, "entered_by">, names?: Parameters<typeof officeName>[1]): string {
  const by = entry.entered_by;
  const office = by.office_code ? officeName(by.office_code, names, by.office_name) : (by.office_name ?? by.name ?? E.systemBy);
  return E.enteredLine(office ?? E.systemBy, formatDate(by.at));
}

/** When ASLMS checks the court record again, in words (decision 47: never for a court it cannot check). */
export function recheckText(entry: Pick<CaseEntry, "court" | "recheck" | "state">): string | null {
  if (entry.state !== "manual") return null;
  if (!entry.court?.family) return E.notCoveredLine;
  return entry.recheck.next_at ? E.checksLine(formatDate(entry.recheck.next_at)) : E.checksPausedLine;
}

export type EntryDialog = "entry_edit" | "hearing_update" | "order_upload";

/** The rail card's body on a manual case. */
export function EntryRail({ c, caseRef, onAction }: { c: CaseDetail; caseRef: string; onAction: (a: EntryDialog) => void }) {
  const me = useMe();
  const names = useOfficeNames().data;
  const entry = useCaseEntry(caseRef, c.manual_entry);
  const may = entryActions(me.data, c);
  const recheck = entry.data ? recheckText(entry.data) : null;
  return (
    <div className={s.railLines}>
      {entry.isPending ? <Loading lines={2} /> : null}
      {entry.data ? <p>{enteredText(entry.data, names)}</p> : null}
      {recheck ? <p className="muted">{recheck}</p> : null}
      {may.hearing || may.edit ? (
        <div className={s.railButtons}>
          {may.hearing ? (
            <Button variant="secondary" onClick={() => onAction("hearing_update")}>
              {E.hearingButton}
            </Button>
          ) : null}
          {may.edit && entry.data ? (
            <Button variant="secondary" onClick={() => onAction("entry_edit")}>
              {E.editButton}
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** Mounts the entry dialogs of the case page (opened from the rail). */
export function EntryDialogs({
  c,
  caseRef,
  open,
  onClose,
  onDone,
}: {
  c: CaseDetail;
  caseRef: string;
  open: EntryDialog | null;
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const entry = useCaseEntry(caseRef, c.manual_entry);
  return (
    <>
      {open === "entry_edit" && entry.data ? (
        <EditEntryDialog c={c} caseRef={caseRef} entry={entry.data} onClose={onClose} onDone={onDone} />
      ) : null}
      {open === "hearing_update" ? <HearingUpdateDialog c={c} caseRef={caseRef} onClose={onClose} onDone={onDone} /> : null}
      {open === "order_upload" ? <CourtOrderDialog caseRef={caseRef} onClose={onClose} onDone={onDone} /> : null}
    </>
  );
}

// ------------------------------------------------------------------------------------------------ Court Record Found

/** The Court Record Found notice of a manual case (decisions 39 and 40). */
export function FoundLaterNotice({ c, caseRef }: { c: CaseDetail; caseRef: string }) {
  const me = useMe();
  const toast = useToast();
  const queryClient = useQueryClient();
  const entry = useCaseEntry(caseRef, c.manual_entry);
  const [deciding, setDeciding] = useState<"ours" | "not" | null>(null);
  const match = openMatch(entry.data);
  if (!match) return null;
  const may = entryActions(me.data, c);
  const parties = matchParties(match.summary);
  return (
    <Notice tone="warning">
      <div className={s.notice}>
        <strong>{E.foundLaterTitle}</strong>
        <span>{E.foundLaterNotice}</span>
        <span>
          <span className="cno">{matchNumber(match.summary)}</span> · <span className="mono">{match.cnr}</span>
        </span>
        {parties ? <span>{parties}</span> : null}
        <span className="muted">{labelFor(E.foundLaterBy, match.found_by)}</span>
        {may.decide ? (
          <span className={s.noticeActions}>
            <Button variant="secondary" onClick={() => setDeciding("ours")}>
              {E.ourCaseButton}
            </Button>
            <Button variant="secondary" onClick={() => setDeciding("not")}>
              {E.notOursButton}
            </Button>
          </span>
        ) : null}
      </div>
      {deciding ? (
        <DecideMatch
          c={c}
          caseRef={caseRef}
          match={match}
          ours={deciding === "ours"}
          onClose={() => setDeciding(null)}
          onDone={(text) => {
            setDeciding(null);
            toast(text);
            void queryClient.invalidateQueries({ queryKey: caseKey(caseRef) });
          }}
        />
      ) : null}
    </Notice>
  );
}

/** The toast after This Is Our Case, by the API's `result`. */
export function confirmResultText(result: string | null | undefined): string {
  return result === "held_elsewhere" ? E.heldResultToast : E.linkedResultToast;
}

function DecideMatch({
  c,
  caseRef,
  match,
  ours,
  onClose,
  onDone,
}: {
  c: CaseDetail;
  caseRef: string;
  match: CaseEntryMatch;
  ours: boolean;
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const me = useMe();
  const [remark, setRemark] = useState("");
  const [tried, setTried] = useState(false);
  const action = useAction();
  const office = actingOffice(me.data, c);
  const remarkBad = remark.trim().length < 3 || remark.trim().length > 500;
  async function decide() {
    setTried(true);
    if (!ours && remarkBad) return;
    const base = `${apiCasePath(caseRef, "entry")}/matches/${match.id}`;
    const out = await action.run(() =>
      api<CaseEntryMatch>(`${base}/${ours ? "confirm" : "reject"}`, {
        method: "POST",
        body: ours ? { office_code: office } : { remark: remark.trim(), office_code: office },
      }),
    );
    if (out.ok) onDone(ours ? confirmResultText(out.value.result) : E.rejectedToast);
  }
  return (
    <ConfirmDialog
      open
      title={ours ? E.ourCaseTitle : E.notOursTitle}
      subtitle={matchNumber(match.summary)}
      confirmLabel={ours ? E.ourCaseButton : E.notOursButton}
      busy={action.busy}
      error={action.error}
      messages={ENTRY_ERRORS}
      onConfirm={() => void decide()}
      onClose={onClose}
    >
      <p>{ours ? E.ourCaseIntro : E.notOursIntro}</p>
      {ours ? null : (
        <TextArea
          label={E.remarkField}
          hint={E.remarkHint}
          required
          maxLength={500}
          value={remark}
          error={tried && remarkBad ? E.remarkHint : undefined}
          onChange={(e) => setRemark(e.target.value)}
        />
      )}
    </ConfirmDialog>
  );
}

// ------------------------------------------------------------------------------------------------ Entry Record

/** A stored value in words, for the Entry Record. */
export function entryValue(key: string, value: unknown, lookups: { court?: string | null; type?: string | null } = {}): string {
  if (value === null || value === undefined || value === "") return "—";
  if (key === "court_id") return lookups.court ?? "—";
  if (key === "case_type_id") return lookups.type ?? "—";
  if (key === "number_kind") return labelFor(E.numberKinds, String(value));
  if (key === "our_side") return labelFor(E.ourSides, String(value));
  if (key === "status") return labelFor(E.statuses, String(value));
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDate(value);
  if (key === "parties" && typeof value === "object") {
    const p = value as { petitioners?: { name: string }[]; respondents?: { name: string }[] };
    const side = (list?: { name: string }[]) => (list ?? []).map((x) => x.name).join(", ") || "—";
    return `${side(p.petitioners)} ${T.vs} ${side(p.respondents)}`;
  }
  if (key === "advocates" && typeof value === "object") {
    const a = value as { ours?: { name: string }[]; other?: { name: string }[] };
    return [...(a.ours ?? []), ...(a.other ?? [])].map((x) => x.name).join(", ") || "—";
  }
  if (key === "last_hearing" && typeof value === "object") {
    const h = value as { date?: string; what_happened?: string };
    return [h.date ? formatDate(h.date) : null, h.what_happened].filter(Boolean).join(": ") || "—";
  }
  if (typeof value === "object") return "—";
  return String(value);
}

const RECORD_KEYS = [
  "court_id",
  "case_type_id",
  "number",
  "year",
  "number_kind",
  "number_as_printed",
  "cnr",
  "parties",
  "our_side",
  "filing_date",
  "status",
  "next_hearing_date",
  "next_purpose",
  "decision_date",
  "disposal_nature",
  "subject",
  "advocates",
  "last_hearing",
] as const;

function byText(v: CaseEntryVersion, names: Parameters<typeof officeName>[1]): string {
  const office = v.by.office_code ? officeName(v.by.office_code, names, v.by.office_name) : v.by.office_name;
  return [v.by.name, v.by.designation, office].filter(Boolean).join(", ") || E.systemBy;
}

/** The Entry Record section of the Details tab; nothing when the case was not entered by hand (404). */
export function EntryRecord({ c, caseRef }: { c: CaseDetail; caseRef: string }) {
  const me = useMe();
  const toast = useToast();
  const names = useOfficeNames().data;
  const entry = useCaseEntry(caseRef);
  const courts = useCourts(true, !!entry.data);
  const types = useCourtCaseTypes(entry.data?.court?.id, !!entry.data);
  const [editing, setEditing] = useState(false);
  if (entry.error instanceof ApiError && entry.error.status === 404) return null;
  if (entry.isPending) return <Loading lines={2} />;
  if (!entry.data) return <ErrorBanner error={entry.error} onRetry={() => void entry.refetch()} />;
  const e = entry.data;
  const may = entryActions(me.data, c);
  const typeId = typeof e.current.case_type_id === "string" ? e.current.case_type_id : null;
  const type = types.data?.items.find((t) => t.id === typeId);
  const lookups = {
    court: e.court?.name ?? courts.data?.items.find((x) => x.id === e.current.court_id)?.name ?? null,
    type: type ? type.short_name || type.type_name : null,
  };
  const rows = RECORD_KEYS.filter((k) => e.current[k] !== null && e.current[k] !== undefined && e.current[k] !== "").map(
    (k) => [fieldName(k), entryValue(k, e.current[k], lookups)] as [string, string],
  );
  return (
    <section className="card stack" aria-labelledby="entry-record">
      <div className={s.recordHead}>
        <h3 id="entry-record">{E.recordSection}</h3>
        {may.edit ? (
          <Button variant="secondary" onClick={() => setEditing(true)}>
            {E.editButton}
          </Button>
        ) : null}
      </div>
      <p className="muted">{E.recordIntro}</p>
      <p>{enteredText(e, names)}</p>
      {e.linked_at ? <Notice>{E.linkedNote(formatDate(e.linked_at))}</Notice> : null}
      <h4>{E.currentTitle}</h4>
      <DefinitionList items={rows} />
      <DataTable
        caption={E.versionsTitle}
        rows={[...e.versions].sort((a, b) => b.version - a.version)}
        rowKey={(v) => String(v.version)}
        columns={[
          { key: "version", header: E.versionCol, width: "var(--s7)", cell: (v) => String(v.version) },
          { key: "kind", header: E.kindCol, primary: true, rowHeader: true, cell: (v) => labelFor(E.versionKinds, v.kind) },
          { key: "changed", header: E.changedCol, cell: (v) => (v.changed.length ? v.changed.map(fieldName).join(", ") : E.nothingChanged) },
          { key: "reason", header: E.reasonCol, cell: (v) => v.reason ?? "—" },
          { key: "by", header: E.byCol, cell: (v) => byText(v, names) },
          { key: "at", header: E.atCol, cell: (v) => <span className="date">{formatDateTime(v.at)}</span> },
        ]}
      />
      {editing ? (
        <EditEntryDialog
          c={c}
          caseRef={caseRef}
          entry={e}
          onClose={() => setEditing(false)}
          onDone={(text) => {
            setEditing(false);
            toast(text);
          }}
        />
      ) : null}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ Edit Entry

/** The values Edit Entry sends: only what changed (decision 38). */
export function editChanges(
  entry: Pick<CaseEntry, "current" | "state">,
  identity: Identity,
  details: DetailsDraft,
  court: Parameters<typeof identityValues>[1] | null,
): Record<string, unknown> {
  const linked = entry.state === "court";
  const after: Record<string, unknown> = linked
    ? { ...detailsValues(details, { entryOnly: true }) }
    : { ...(court ? identityValues(identity, court) : {}), ...detailsValues(details) };
  return changedValues(entry.current, after);
}

export function EditEntryDialog({
  c,
  caseRef,
  entry,
  onClose,
  onDone,
}: {
  c: CaseDetail;
  caseRef: string;
  entry: CaseEntry;
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const me = useMe();
  const queryClient = useQueryClient();
  const linked = entry.state === "court";
  const start = draftsFromValues(entry.current);
  const [identity, setIdentity] = useState<Identity>(start.identity);
  const [details, setDetails] = useState<DetailsDraft>(start.details);
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const [noChange, setNoChange] = useState(false);
  const courts = useCourts(true, !linked);
  const allCourts = courts.data?.items ?? [];
  const court = allCourts.find((x) => x.id === identity.courtId) ?? null;
  const types = useCourtCaseTypes(court?.id, !linked);
  const groups = useEntrySubjectGroups(can(me.data, "cases.enter"));
  const action = useAction();
  const problems = linked ? {} : identityProblems(identity, court);
  const reasonBad = reason.trim().length < 5 || reason.trim().length > 500;

  async function save() {
    setTried(true);
    if (reasonBad || Object.keys(problems).length > 0) return;
    const values = editChanges(entry, identity, details, court);
    if (Object.keys(values).length === 0) {
      setNoChange(true);
      return;
    }
    setNoChange(false);
    const out = await action.run(() =>
      api<CaseEntry>(apiCasePath(caseRef, "entry"), {
        method: "PATCH",
        body: { values, reason: reason.trim(), office_code: actingOffice(me.data, c) },
      }),
    );
    if (out.ok) {
      await queryClient.invalidateQueries({ queryKey: caseKey(caseRef) });
      onDone(E.editedToast);
    }
  }

  return (
    <Dialog
      open
      wide
      title={E.editTitle}
      subtitle={c.identity.case_no_text ?? c.ref_no}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {T.cancel}
          </Button>
          <Button variant="primary" busy={action.busy} onClick={() => void save()}>
            {E.editSaveButton}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        aria-label={E.editTitle}
        onSubmit={(ev) => {
          ev.preventDefault();
          void save();
        }}
      >
        <p className="muted">{E.editIntro}</p>
        {linked ? <Notice>{E.editLinkedNotice}</Notice> : null}
        {!linked ? (
          courts.isPending ? (
            <Loading lines={2} />
          ) : (
            <>
              <CourtPicker
                courts={allCourts}
                value={identity.courtId}
                error={tried ? problems.court : undefined}
                onChange={(courtId) => setIdentity((i) => ({ ...i, courtId, caseTypeId: courtId === i.courtId ? i.caseTypeId : "" }))}
              />
              {court ? (
                <IdentityFields
                  court={court}
                  courts={allCourts}
                  identity={identity}
                  onChange={(p) => setIdentity((i) => ({ ...i, ...p }))}
                  problems={tried ? problems : {}}
                  caseTypes={types.data}
                />
              ) : null}
            </>
          )
        ) : null}
        <DetailsFields
          draft={details}
          onChange={(p) => setDetails((d) => ({ ...d, ...p }))}
          entryOnly={linked}
          groups={groups.data?.items}
          idPrefix="edit-entry"
          open
        />
        <TextArea
          label={E.reasonField}
          hint={E.reasonHint}
          required
          maxLength={500}
          value={reason}
          error={tried && reasonBad ? E.reasonHint : undefined}
          onChange={(ev) => setReason(ev.target.value)}
        />
        {noChange ? <Notice tone="warning">{E.editNoChange}</Notice> : null}
        <ErrorBanner error={action.error} messages={ENTRY_ERRORS} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

// ------------------------------------------------------------------------------------------------ Update After Hearing

/** The hearing date offered first: the next hearing once it has passed (the API's own default). */
export function defaultHearingDate(c: Pick<CaseDetail, "next_hearing">, today: string = todayIst()): string {
  const d = c.next_hearing?.date ?? null;
  return d && d <= today ? d : "";
}

const OUTCOMES = ["adjourned", "heard", "reserved", "disposed", "other"] as const;
const ORDER_KINDS = ["interim", "final", "judgment"] as const;

interface OrderDraft {
  file: File | null;
  problem: FileProblem | null;
  kind: string;
  date: string;
  /** The person's own tick "This is the court's order as issued" (decision 44); a new file clears it. */
  confirmed: boolean;
}

const EMPTY_ORDER: OrderDraft = { file: null, problem: null, kind: "", date: "", confirmed: false };

/** The court-order upload of a manual case (decision 44): `uploaded_order`, shown to all, read as a court order.
 * The confirmation is the person's tick, never filled in for them: the server's attestation gate keeps anything
 * but a court order out of the court-order readers and SourceTrace. */
export function orderForm(order: OrderDraft, date: string): FormData {
  const form = new FormData();
  form.append("file", order.file!, order.file!.name);
  form.append("doc_type", "uploaded_order");
  form.append("doc_date", date);
  form.append("description", E.orderDescription(formatDate(date)));
  // the server keeps a court order open to everyone who may see the case
  form.append("visibility", "counsel_shared");
  form.append("order_kind", order.kind);
  form.append("court_order_confirmed", order.confirmed ? "true" : "false");
  return form;
}

function OrderFields({
  order,
  onChange,
  tried,
  withDate,
  required,
}: {
  order: OrderDraft;
  onChange: (o: OrderDraft) => void;
  tried: boolean;
  withDate: boolean;
  required: boolean;
}) {
  const types = useDocumentTypes();
  const upload = types.data?.upload;
  const today = todayIst();
  return (
    <>
      <FileField
        label={E.orderFileField}
        accept={acceptOf(upload)}
        required={required}
        hint={upload ? T.wf.fileHint(upload.extensions.join(", "), megabytes(upload.max_bytes)) : undefined}
        error={order.problem ? problemText(order.problem) : tried && required && !order.file ? E.required : undefined}
        onFiles={(files) => {
          const f = files[0] ?? null;
          onChange({ ...order, file: f, problem: f && upload ? checkFile(f, upload) : null, confirmed: false });
        }}
      />
      {order.file || required ? (
        <>
          <SelectField
            label={E.orderKindField}
            required
            placeholder={E.orderKindPlaceholder}
            options={ORDER_KINDS.map((k) => ({ value: k, label: E.orderKinds[k]! }))}
            value={order.kind}
            error={tried && !order.kind ? E.required : undefined}
            onChange={(e) => onChange({ ...order, kind: e.target.value })}
          />
          {withDate ? (
            <TextField
              label={E.orderDateField}
              type="date"
              required
              max={today}
              value={order.date}
              error={tried && !order.date ? E.required : undefined}
              onChange={(e) => onChange({ ...order, date: e.target.value })}
            />
          ) : null}
          <p className="muted">{E.orderUploadIntro}</p>
          <CheckField
            label={E.orderConfirmText}
            checked={order.confirmed}
            aria-invalid={tried && !order.confirmed}
            onChange={(e) => onChange({ ...order, confirmed: e.target.checked })}
          />
          {tried && !order.confirmed ? <p className={s.differs}>{E.required}</p> : null}
        </>
      ) : null}
    </>
  );
}

function orderProblems(order: OrderDraft, withDate: boolean, required: boolean): boolean {
  if (!order.file) return required;
  return !!order.problem || !order.kind || (withDate && !order.date) || !order.confirmed;
}

export function HearingUpdateDialog({
  c,
  caseRef,
  onClose,
  onDone,
}: {
  c: CaseDetail;
  caseRef: string;
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const me = useMe();
  const queryClient = useQueryClient();
  const [d, setD] = useState<HearingDraft>({
    hearingDate: defaultHearingDate(c),
    whatHappened: "",
    outcome: "",
    nextDate: "",
    nextPurpose: "",
    noDate: false,
    noDateReason: "",
    decisionDate: "",
    disposalNature: "",
  });
  const [order, setOrder] = useState<OrderDraft>(EMPTY_ORDER);
  const [tried, setTried] = useState(false);
  const action = useAction();
  const problems = hearingProblems(d);
  const set = (patch: Partial<HearingDraft>) => setD((x) => ({ ...x, ...patch }));
  const today = todayIst();

  async function save() {
    setTried(true);
    if (Object.keys(problems).length > 0 || orderProblems(order, false, false)) return;
    const out = await action.run(() =>
      api(apiCasePath(caseRef, "hearing-update"), { method: "POST", body: hearingBody(d, actingOffice(me.data, c) ?? null) }),
    );
    if (!out.ok) return;
    let text = E.hearingSavedToast;
    if (order.file) {
      const date = d.hearingDate || today;
      try {
        await api<DocumentItem>(apiCasePath(caseRef, "documents"), { method: "POST", body: orderForm(order, date) });
      } catch {
        text = E.orderUploadFailed;
      }
    }
    await queryClient.invalidateQueries({ queryKey: caseKey(caseRef) });
    onDone(text);
  }

  const disposed = d.outcome === "disposed";
  return (
    <Dialog
      open
      wide
      title={E.hearingTitle}
      subtitle={c.identity.case_no_text ?? c.ref_no}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {T.cancel}
          </Button>
          <Button variant="primary" busy={action.busy} onClick={() => void save()}>
            {E.hearingSaveButton}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        aria-label={E.hearingTitle}
        onSubmit={(ev) => {
          ev.preventDefault();
          void save();
        }}
      >
        <p className="muted">{E.hearingIntro}</p>
        <TextField label={E.hearingDateField} type="date" max={today} value={d.hearingDate} onChange={(e) => set({ hearingDate: e.target.value })} />
        <TextArea
          label={E.happenedField}
          hint={E.happenedHint}
          required
          maxLength={2000}
          value={d.whatHappened}
          error={tried ? problems.whatHappened : undefined}
          onChange={(e) => set({ whatHappened: e.target.value })}
        />
        <SelectField
          label={E.outcomeField}
          required
          placeholder={E.outcomePlaceholder}
          options={OUTCOMES.map((o) => ({ value: o, label: E.outcomes[o]! }))}
          value={d.outcome}
          error={tried ? problems.outcome : undefined}
          onChange={(e) => set({ outcome: e.target.value as HearingDraft["outcome"] })}
        />
        {disposed ? (
          <div className="row">
            <TextField
              label={E.decisionDateField}
              type="date"
              required
              max={today}
              value={d.decisionDate}
              error={tried ? problems.decisionDate : undefined}
              onChange={(e) => set({ decisionDate: e.target.value })}
            />
            <TextField label={E.disposalField} maxLength={200} value={d.disposalNature} onChange={(e) => set({ disposalNature: e.target.value })} />
          </div>
        ) : d.outcome ? (
          <>
            {d.noDate ? null : (
              <div className="row">
                <TextField
                  label={E.nextDateField}
                  type="date"
                  min={today}
                  value={d.nextDate}
                  error={tried ? problems.nextDate : undefined}
                  onChange={(e) => set({ nextDate: e.target.value })}
                />
                <TextField label={E.nextPurposeField} maxLength={200} value={d.nextPurpose} onChange={(e) => set({ nextPurpose: e.target.value })} />
              </div>
            )}
            <CheckField label={E.noDateField} checked={d.noDate} onChange={(e) => set({ noDate: e.target.checked })} />
            {d.noDate ? (
              <TextField
                label={E.noDateReasonField}
                required
                maxLength={500}
                value={d.noDateReason}
                error={tried ? problems.noDateReason : undefined}
                onChange={(e) => set({ noDateReason: e.target.value })}
              />
            ) : null}
          </>
        ) : null}
        <fieldset className={s.choices}>
          <legend>{E.orderSection}</legend>
          <OrderFields order={order} onChange={setOrder} tried={tried} withDate={false} required={false} />
        </fieldset>
        <ErrorBanner error={action.error} messages={ENTRY_ERRORS} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

// ------------------------------------------------------------------------------------------------ Upload a Court Order

export function CourtOrderDialog({ caseRef, onClose, onDone }: { caseRef: string; onClose: () => void; onDone: (text: string) => void }) {
  const queryClient = useQueryClient();
  const [order, setOrder] = useState<OrderDraft>(EMPTY_ORDER);
  const [tried, setTried] = useState(false);
  const action = useAction();
  async function save() {
    setTried(true);
    if (orderProblems(order, true, true)) return;
    const out = await action.run(() => api<DocumentItem>(apiCasePath(caseRef, "documents"), { method: "POST", body: orderForm(order, order.date) }));
    if (out.ok) {
      await queryClient.invalidateQueries({ queryKey: caseKey(caseRef) });
      onDone(E.orderUploadedToast);
    }
  }
  return (
    <Dialog
      open
      title={E.orderUploadTitle}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {T.cancel}
          </Button>
          <Button variant="primary" busy={action.busy} onClick={() => void save()}>
            {E.orderSaveButton}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        aria-label={E.orderUploadTitle}
        onSubmit={(ev) => {
          ev.preventDefault();
          void save();
        }}
      >
        <OrderFields order={order} onChange={setOrder} tried={tried} withDate required />
        <ErrorBanner error={action.error} messages={{ ...UPLOAD_ERRORS, ...ENTRY_ERRORS }} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

/** "Manual Entry", the badge of a case entered by hand. */
export function ManualBadge() {
  return <Badge tone="warning">{E.manualBadge}</Badge>;
}
