"use client";

/**
 * Enter a Case (`/case-entries/new`; design manual-case-entry, decisions 28 to 36 and 55), three steps on the Action
 * dialog template laid on a page, so the address can carry the values from Search or a chain suggestion and the page
 * is full width on phones:
 * 1. Which Case: the department (when the officer acts for several; the lookup is the department's), the Court Picker,
 *    and the identity adapted to the court. "Check the Court Record" for a court ASLMS can check, "Continue" for the
 *    others; both are `POST /case-entries/lookup`, which answers from held data first and calls the court only then.
 * 2. What ASLMS Found: the court record beside what was typed (Confirm and Claim, or Edit What I Typed), several court
 *    records to choose from, held by another department (Ask the Holding Department), already yours (Open Case), not
 *    found, the court not checked now (the reason in words), or a court ASLMS cannot check.
 * 3. Details (optional): the four sections, only Our Side and Subject and Grouping for a confirmed court record; the
 *    department and Assign Now (Optional) with `cases.allot`; Save and Claim.
 * Saving is the officer's own claim for the department (decisions 13 and 28); nothing is assigned by the engine. The
 * API checks the lookup, the duplicates and every value again.
 */
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ClaimAssignNow, DepartmentChoice, useOfficeRequired } from "@/components/inbox/dialogs";
import { RaiseDialog } from "@/components/requests/RaiseDialog";
import {
  Badge,
  Button,
  ConfirmDialog,
  DataTable,
  EmptyState,
  ErrorBanner,
  Loading,
  Notice,
  OfficeName,
  PageHeader,
  RadioGroup,
  Stepper,
  TextArea,
  useToast,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { useCourtCaseTypes, useCourts, useDepartmentPeople, useMe, useEntrySubjectGroups } from "@/lib/api/hooks";
import type { CaseEntryCreated, CaseEntryLookup, CourtBrief } from "@/lib/api/types";
import { can, canIn, isSuperAdmin } from "@/lib/can";
import {
  compareRecord,
  courtForCnr,
  coveredCourt,
  detailsValues,
  EMPTY_DETAILS,
  EMPTY_IDENTITY,
  enterDepartments,
  identityProblems,
  identityValues,
  lookupBody,
  normaliseCnr,
  reasonWords,
  typeName,
  type DetailsDraft,
  type Identity,
} from "@/lib/caseEntry";
import { setFlash } from "@/lib/flash";
import { ENTRY_ERRORS, T } from "@/lib/messages";
import type { Params } from "@/lib/params";
import { casePath } from "@/lib/refs";
import { useAction } from "@/lib/useAction";

import s from "./entry.module.css";
import { CourtPicker, DetailsFields, IdentityFields } from "./fields";

type Step = 1 | 2 | 3;

/** The values a link fills in (design manual-case-entry, decision 55: Search's "Not Found? Enter This Case" and the
 * chain's "Enter This Case"): the court by id or establishment code, the CNR, the case type by id or short name, the
 * number, year and kind, and the number as printed. */
export function prefillIdentity(params: Params, courts: readonly CourtBrief[]): { identity: Identity; typeName: string | null } {
  const identity: Identity = { ...EMPTY_IDENTITY };
  const est = (params.est ?? "").toUpperCase();
  const byId = params.court ? courts.find((c) => c.id === params.court) : undefined;
  const byEst = est ? courts.find((c) => c.est_code === est) : undefined;
  const cnr = params.cnr ? normaliseCnr(params.cnr) : "";
  const byCnr = cnr ? courtForCnr(cnr, courts) : null;
  const court = byId ?? byCnr ?? byEst ?? null;
  if (court) identity.courtId = court.id;
  if (cnr && coveredCourt(court)) {
    identity.mode = "cnr";
    identity.cnr = cnr;
  }
  if (params.type) identity.caseTypeId = params.type;
  if (params.number && /^\d+$/.test(params.number)) identity.number = params.number;
  if (params.year && /^\d{4}$/.test(params.year)) identity.year = params.year;
  if (params.kind === "filing") identity.filing = true;
  if (params.printed) identity.printed = params.printed.slice(0, 80);
  return { identity, typeName: params.type_name?.trim() || null };
}

function AskHolderDialog({
  open,
  lookupId,
  office,
  onClose,
}: {
  open: boolean;
  lookupId: string;
  office: string | null;
  onClose: () => void;
}) {
  const [remark, setRemark] = useState("");
  const [tried, setTried] = useState(false);
  const action = useAction();
  const toast = useToast();
  const n = remark.trim().length;
  const bad = n < 10 || n > 500;
  async function send() {
    setTried(true);
    if (bad) return;
    const out = await action.run(() =>
      api("/case-entries/ask-holder", { method: "POST", body: { lookup_id: lookupId, remark: remark.trim(), office_code: office ?? undefined } }),
    );
    if (out.ok) {
      toast(T.entry.askHolderSent);
      setRemark("");
      setTried(false);
      onClose();
    }
  }
  return (
    <ConfirmDialog
      open={open}
      title={T.entry.askHolderTitle}
      onClose={onClose}
      onConfirm={send}
      busy={action.busy}
      error={action.error}
      messages={ENTRY_ERRORS}
      confirmLabel={T.entry.askHolderSend}
    >
      <p className="muted">{T.entry.heldActionsNote}</p>
      <TextArea
        label={T.entry.askHolderField}
        hint={T.entry.askHolderHint}
        rows={3}
        maxLength={500}
        aria-required
        value={remark}
        error={tried && bad ? T.entry.askHolderHint : undefined}
        onChange={(e) => setRemark(e.target.value)}
      />
    </ConfirmDialog>
  );
}

/** Step 2 (decision 55): what the lookup found, in the words of each outcome. */
function Found({
  lookup,
  identity,
  court,
  typeLabel,
  candidate,
  onCandidate,
  department,
}: {
  lookup: CaseEntryLookup;
  identity: Identity;
  court: CourtBrief;
  typeLabel: string | null;
  candidate: string;
  onCandidate: (cnr: string) => void;
  department: string | null;
}) {
  const [asking, setAsking] = useState(false);
  const calls = <p className="muted">{T.entry.callsNote(lookup.calls)}</p>;
  if (lookup.outcome === "found") {
    const rows = lookup.found ? compareRecord(lookup.found, identity, { courtName: court.name, typeName: typeLabel }) : [];
    return (
      <section className={s.outcome} aria-label={T.entry.foundTitle}>
        <h2>{T.entry.foundTitle}</h2>
        {department ? (
          <p>
            {T.entry.forLabel}: <strong><OfficeName code={department} /></strong>
          </p>
        ) : null}
        {lookup.band ? (
          <div className={s.badges}>
            <Badge tone="info">{T.entry.recommendedBadge(lookup.band)}</Badge>
          </div>
        ) : null}
        {lookup.found ? (
          <>
            <p>{T.entry.foundIntro}</p>
            <DataTable
              caption={T.entry.foundTitle}
              rows={rows}
              rowKey={(r) => r.key}
              rowClassName={(r) => (r.differs ? s.differs : undefined)}
              columns={[
                { key: "field", header: T.entry.fieldCol, primary: true, rowHeader: true, cell: (r) => r.label },
                { key: "court", header: T.entry.courtRecordCol, cell: (r) => <span className={s.value}>{r.court}</span> },
                {
                  key: "typed",
                  header: T.entry.typedCol,
                  cell: (r) => (
                    <span className={s.value}>
                      {r.typed} {r.differs ? <Badge tone="warning">{T.entry.differsBadge}</Badge> : null}
                    </span>
                  ),
                },
              ]}
            />
          </>
        ) : null}
        {lookup.candidates.length > 0 ? (
          <div className="stack">
            <h3 className={s.sub}>{T.entry.candidatesTitle}</h3>
            <RadioGroup
              legend={T.entry.candidatesNote}
              name="entry-candidate"
              options={lookup.candidates
                .filter((c) => !!c.cnr)
                .map((c) => ({
                  value: c.cnr!,
                  label: `${c.case_no_text ?? c.cnr} · ${c.cnr}`,
                  hint: [c.petitioner_summary, c.respondent_summary].some(Boolean)
                    ? `${c.petitioner_summary ?? "—"} ${T.vs} ${c.respondent_summary ?? "—"}`
                    : undefined,
                }))}
              value={candidate}
              onChange={onCandidate}
            />
          </div>
        ) : null}
        {calls}
      </section>
    );
  }
  if (lookup.outcome === "held_elsewhere" && lookup.holder) {
    const h = lookup.holder;
    const dept = h.department?.name ?? h.department?.code ?? "—";
    return (
      <section className={s.outcome} aria-label={T.entry.heldTitle}>
        <h2>{T.entry.heldTitle}</h2>
        <Notice tone="warning">
          <span className={s.notice}>
            <span>{T.entry.heldNotice(dept, h.ref_no)}</span>
            {h.office ? <span>{T.entry.heldOfficeNote(h.office.name ?? h.office.code)}</span> : null}
            <span>{T.entry.heldActionsNote}</span>
            <span>
              <Button variant="secondary" onClick={() => setAsking(true)}>
                {T.entry.askHolderButton}
              </Button>
            </span>
          </span>
        </Notice>
        <AskHolderDialog open={asking} lookupId={lookup.lookup_id} office={department} onClose={() => setAsking(false)} />
        {calls}
      </section>
    );
  }
  if (lookup.outcome === "already_held" && lookup.holder) {
    return (
      <section className={s.outcome} aria-label={T.entry.yoursTitle}>
        <h2>{T.entry.yoursTitle}</h2>
        <Notice>{T.entry.yoursNotice(lookup.holder.ref_no)}</Notice>
        {calls}
      </section>
    );
  }
  const [title, text] =
    lookup.outcome === "unavailable"
      ? [T.entry.unavailableTitle, T.entry.unavailableNotice(reasonWords(lookup.reason))]
      : lookup.outcome === "not_covered"
        ? [T.entry.notCoveredTitle, T.entry.notCoveredNotice]
        : [T.entry.notFoundTitle, T.entry.notFoundNotice];
  return (
    <section className={s.outcome} aria-label={title}>
      <h2>{title}</h2>
      <Notice tone={lookup.outcome === "unavailable" ? "warning" : "info"}>{text}</Notice>
      {lookup.outcome === "not_covered" ? null : calls}
    </section>
  );
}

export function EnterCase({ params }: { params: Params }) {
  const me = useMe();
  const router = useRouter();
  const toast = useToast();
  const courtsQuery = useCourts(true, can(me.data, "cases.enter"));
  const courts = courtsQuery.data?.items ?? [];
  const departments = enterDepartments(me.data);
  const choice = useOfficeRequired(departments);
  const [step, setStep] = useState<Step>(1);
  const [identity, setIdentity] = useState<Identity>(EMPTY_IDENTITY);
  const [wantedType, setWantedType] = useState<string | null>(null);
  const [tried, setTried] = useState(false);
  const [lookup, setLookup] = useState<CaseEntryLookup | null>(null);
  const [candidate, setCandidate] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [details, setDetails] = useState<DetailsDraft>(EMPTY_DETAILS);
  const [unit, setUnit] = useState("");
  const [officer, setOfficer] = useState("");
  const [asking, setAsking] = useState(false);
  const check = useAction();
  const save = useAction();
  const [prefilled, setPrefilled] = useState(false);

  const court = courts.find((c) => c.id === identity.courtId) ?? null;
  const types = useCourtCaseTypes(court?.id);
  const groups = useEntrySubjectGroups(can(me.data, "cases.enter"));
  const office = choice.office;
  const canAllot = !!office && (canIn(me.data, office, "cases.allot") || isSuperAdmin(me.data));
  const people = useDepartmentPeople(office, step === 3 && canAllot);

  // the values a link carries, once the courts are known (adjusted while rendering, once)
  if (!prefilled && courtsQuery.data) {
    setPrefilled(true);
    const filled = prefillIdentity(params, courtsQuery.data.items);
    setIdentity(filled.identity);
    setWantedType(filled.typeName);
  }

  // a case type named by its short name (Search's case types) once the court's list is read
  if (wantedType && types.data) {
    const want = wantedType.toLowerCase();
    const hit = types.data.items.find((t) => (t.short_name ?? "").toLowerCase() === want || t.type_name.toLowerCase() === want);
    if (hit && !identity.caseTypeId) setIdentity({ ...identity, caseTypeId: hit.id });
    setWantedType(null);
  }

  if (me.isPending || (can(me.data, "cases.enter") && courtsQuery.isPending)) return <Loading />;
  if (!can(me.data, "cases.enter") || departments.length === 0) {
    return (
      <div className="stack">
        <PageHeader title={T.entry.title} />
        <EmptyState>{T.entry.noDepartmentText}</EmptyState>
      </div>
    );
  }

  const problems = tried ? identityProblems(identity, court) : {};
  const covered = coveredCourt(court);
  const typeLabel = typeName(types.data?.items.find((t) => t.id === identity.caseTypeId));

  function patchIdentity(patch: Partial<Identity>) {
    setIdentity((i) => {
      const next = { ...i, ...patch };
      // another court: its case types differ
      if (patch.courtId !== undefined && patch.courtId !== i.courtId) next.caseTypeId = "";
      return next;
    });
  }

  async function runLookup() {
    setTried(true);
    if (!court || Object.keys(identityProblems(identity, court)).length > 0) return;
    if (!choice.check()) return;
    let caught: unknown = null;
    const out = await check.run(async () => {
      try {
        return await api<CaseEntryLookup>("/case-entries/lookup", { method: "POST", body: lookupBody(identity, court, office) });
      } catch (e) {
        caught = e;
        throw e;
      }
    });
    if (out.ok) {
      setLookup(out.value);
      setCandidate("");
      setConfirm(false);
      setStep(2);
    } else {
      // office_required opens the department choice instead of failing
      choice.onError(caught);
    }
  }

  function backToStep1() {
    setLookup(null);
    setConfirm(false);
    setCandidate("");
    save.reset();
    setStep(1);
  }

  async function saveAndClaim() {
    if (!lookup || !court) return;
    const values = { ...identityValues(identity, court), ...detailsValues(details, { entryOnly: confirm }) };
    const body: Record<string, unknown> = {
      lookup_id: lookup.lookup_id,
      office_code: office ?? undefined,
      confirm,
      candidate_cnr: confirm && candidate ? candidate : undefined,
      values,
    };
    if (canAllot && unit) body.unit_code = unit;
    if (canAllot && officer) body.officer_user_id = officer;
    const out = await save.run(() => api<CaseEntryCreated>("/case-entries", { method: "POST", body }));
    if (out.ok) {
      setFlash(confirm ? T.entry.linkedToast(out.value.ref_no) : T.entry.savedToast(out.value.ref_no));
      router.push(casePath(out.value.ref_no));
    }
  }

  const stale =
    save.error instanceof ApiError && ["lookup_expired", "lookup_used", "held_elsewhere", "already_held"].includes(save.error.code);
  const found = lookup?.outcome === "found";
  const canConfirm = found && (!!lookup?.found || !!candidate);
  const canSave = lookup && ["not_found", "unavailable", "not_covered"].includes(lookup.outcome);

  let primary: { label: string; run: () => void; busy?: boolean; disabled?: boolean } | null = null;
  let back: { label: string; run: () => void } | null = null;
  if (step === 1) {
    primary = { label: covered ? T.entry.checkButton : T.entry.continueButton, run: () => void runLookup(), busy: check.busy };
  } else if (step === 2 && lookup) {
    back = { label: found ? T.entry.notThisButton : T.entry.backButton, run: backToStep1 };
    if (found) {
      primary = {
        label: T.entry.confirmButton,
        disabled: !canConfirm,
        run: () => {
          setConfirm(true);
          setStep(3);
        },
      };
    } else if (canSave) {
      primary = {
        label: T.entry.continueButton,
        run: () => {
          setConfirm(false);
          setStep(3);
        },
      };
    }
  } else if (step === 3) {
    back = { label: T.entry.backButton, run: () => setStep(2) };
    primary = { label: T.entry.saveButton, run: () => void saveAndClaim(), busy: save.busy };
  }

  return (
    <div className="stack">
      <PageHeader title={T.entry.title} subtitle={T.entry.subtitle} />
      <section className={`card ${s.frame}`} aria-label={T.entry.title}>
        <Stepper step={step} steps={[...T.entry.steps]} />
        {step === 1 ? (
          <form
            className="stack"
            aria-label={T.entry.steps[0]}
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void runLookup();
            }}
          >
            {departments.length > 1 ? <DepartmentChoice choice={choice} label={T.entry.forLabel} /> : null}
            <ErrorBanner error={courtsQuery.error} onRetry={() => courtsQuery.refetch()} />
            <CourtPicker courts={courts} value={identity.courtId} onChange={(courtId) => patchIdentity({ courtId })} error={problems.court} />
            {court ? (
              <IdentityFields
                court={court}
                courts={courts}
                identity={identity}
                onChange={patchIdentity}
                problems={problems}
                caseTypes={types.data}
                onAskType={() => setAsking(true)}
              />
            ) : null}
            <ErrorBanner error={check.error} messages={ENTRY_ERRORS} />
            {/* Enter in a field checks the record, as the footer's button does */}
            <button type="submit" hidden aria-hidden="true" tabIndex={-1} />
          </form>
        ) : null}
        {step === 2 && lookup && court ? (
          <Found
            lookup={lookup}
            identity={identity}
            court={court}
            typeLabel={typeLabel}
            candidate={candidate}
            onCandidate={setCandidate}
            department={office}
          />
        ) : null}
        {step === 3 ? (
          <div className="stack">
            <p className="muted">{confirm ? T.entry.confirmedIntro : T.entry.detailsIntro}</p>
            <DetailsFields draft={details} onChange={(p) => setDetails((d) => ({ ...d, ...p }))} entryOnly={confirm} groups={groups.data?.items} idPrefix="entry" />
            {office ? (
              <p>
                {T.entry.forLabel}: <strong><OfficeName code={office} /></strong>
              </p>
            ) : null}
            {canAllot ? <ClaimAssignNow people={people.data} unit={unit} officer={officer} onUnit={setUnit} onOfficer={setOfficer} /> : null}
            <ErrorBanner error={save.error} messages={ENTRY_ERRORS} />
            {stale ? (
              <div>
                <Button variant="secondary" onClick={backToStep1}>
                  {T.entry.checkButton}
                </Button>
              </div>
            ) : null}
          </div>
        ) : null}
        <div className={s.foot}>
          {back ? (
            <Button variant="secondary" onClick={back.run}>
              {back.label}
            </Button>
          ) : null}
          <div className={s.footEnd}>
            {step === 2 && lookup?.outcome === "already_held" && lookup.holder ? (
              <Button variant="primary" onClick={() => router.push(casePath(lookup.holder!.ref_no))}>
                {T.entry.openCaseButton}
              </Button>
            ) : null}
            {primary ? (
              <Button variant="primary" busy={primary.busy} disabled={primary.disabled} onClick={primary.run}>
                {primary.label}
              </Button>
            ) : null}
          </div>
        </div>
      </section>
      {court && !covered ? (
        <RaiseDialog
          key={court.id}
          open={asking}
          onClose={() => setAsking(false)}
          initial={{ kind: "case_type", subject: T.entry.askTypeSubject(court.name), description: T.entry.askTypeDescription(court.name) }}
          stay
          onRaised={(ref) => toast(T.requests.raisedToast(ref))}
        />
      ) : null}
    </div>
  );
}
