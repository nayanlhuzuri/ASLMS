"use client";

/**
 * The fields of a case entered by hand (design manual-case-entry, decision 55), shared by Enter a Case and Edit Entry:
 * - the Court Picker: a search box and the courts grouped as High Court Seats, District Courts (by district), Supreme
 *   Court, and Tribunals and Other Forums;
 * - the identity, adapted to the court: CNR or Case Type + Number + Year with "This Is a Filing Number" for a court
 *   ASLMS can check; Case Type (the forum's list, with "Missing Case Type? Ask for It") + Number + Year with an optional
 *   Number As Printed for the others;
 * - the four detail sections that open and close: Parties and Our Side, Dates, Subject and Grouping, and Advocates.
 * The API checks every value again.
 */
import { useState } from "react";

import { Button, CheckField, Collapsible, Notice, RadioGroup, SegmentedField, SelectField, TextArea, TextField } from "@/components/ui";
import type { CourtBrief, CourtCaseTypes, EntrySubjectGroup } from "@/lib/api/types";
import {
  courtForCnr,
  coveredCourt,
  filterCourts,
  groupCourts,
  typeOption,
  type AdvocateDraft,
  type DetailsDraft,
  type Identity,
} from "@/lib/caseEntry";
import { T } from "@/lib/messages";

import s from "./entry.module.css";

export function CourtPicker({
  courts,
  value,
  onChange,
  error,
}: {
  courts: readonly CourtBrief[];
  value: string;
  onChange: (courtId: string) => void;
  error?: string;
}) {
  const [q, setQ] = useState("");
  const shown = filterCourts(courts, q);
  // the chosen court stays in the list when the words leave it out
  const chosen = courts.find((c) => c.id === value);
  const list = chosen && !shown.some((c) => c.id === value) ? [chosen, ...shown] : shown;
  return (
    <div className="row">
      <TextField
        label={T.entry.courtSearchField}
        hint={T.entry.courtSearchHint}
        type="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <SelectField
        label={T.entry.courtField}
        options={[]}
        groups={groupCourts(list)}
        placeholder={T.entry.courtPlaceholder}
        value={value}
        aria-required
        error={error ?? (shown.length === 0 ? T.entry.noCourtsText : undefined)}
        onChange={(e) => onChange(e.target.value)}
      />
    </div>
  );
}

export function IdentityFields({
  court,
  courts,
  identity,
  onChange,
  problems,
  caseTypes,
  onAskType,
}: {
  court: CourtBrief;
  courts: readonly CourtBrief[];
  identity: Identity;
  onChange: (patch: Partial<Identity>) => void;
  problems: Record<string, string>;
  caseTypes: CourtCaseTypes | undefined;
  /** "Missing Case Type? Ask for It" (a forum's list, decision 17). */
  onAskType?: () => void;
}) {
  const covered = coveredCourt(court);
  const types = caseTypes?.items ?? [];
  const cnrMode = covered && identity.mode === "cnr";
  const other = cnrMode ? courtForCnr(identity.cnr, courts) : null;
  return (
    <div className="stack">
      {covered ? (
        <SegmentedField
          label={T.entry.identifyByField}
          options={[
            { value: "number", label: T.entry.byNumber },
            { value: "cnr", label: T.entry.byCnr },
          ]}
          value={identity.mode}
          onChange={(v) => onChange({ mode: v === "cnr" ? "cnr" : "number" })}
        />
      ) : null}
      {cnrMode ? (
        <>
          <TextField
            label={T.entry.cnrField}
            className="mono"
            autoComplete="off"
            maxLength={20}
            aria-required
            value={identity.cnr}
            hint={court.est_code ? T.entry.cnrHint(court.est_code) : undefined}
            error={problems.cnr}
            onChange={(e) => onChange({ cnr: e.target.value })}
          />
          {other && other.id !== court.id ? (
            <Notice tone="warning">
              <span className={s.notice}>
                <span>{T.entry.cnrOtherCourtNotice(other.name)}</span>
                <span>
                  <Button variant="secondary" size="sm" onClick={() => onChange({ courtId: other.id })}>
                    {T.entry.useCourtButton}
                  </Button>
                </span>
              </span>
            </Notice>
          ) : null}
        </>
      ) : (
        <>
          {covered && caseTypes && !caseTypes.loaded ? <Notice tone="warning">{T.entry.typesNotLoadedNotice}</Notice> : null}
          {!covered && caseTypes && types.length === 0 ? <Notice>{T.entry.noForumTypesNotice}</Notice> : null}
          <div className="row">
            <SelectField
              label={T.entry.caseTypeField}
              options={types.map(typeOption)}
              placeholder={T.entry.caseTypePlaceholder}
              value={identity.caseTypeId}
              aria-required
              error={problems.caseType}
              onChange={(e) => onChange({ caseTypeId: e.target.value })}
            />
            <TextField
              label={T.entry.numberField}
              inputMode="numeric"
              autoComplete="off"
              maxLength={8}
              aria-required
              value={identity.number}
              error={problems.number}
              onChange={(e) => onChange({ number: e.target.value })}
            />
            <TextField
              label={T.entry.yearField}
              inputMode="numeric"
              autoComplete="off"
              maxLength={4}
              aria-required
              value={identity.year}
              error={problems.year}
              onChange={(e) => onChange({ year: e.target.value })}
            />
          </div>
          {covered ? (
            <CheckField label={T.entry.filingField} checked={identity.filing} onChange={(e) => onChange({ filing: e.target.checked })} />
          ) : (
            <TextField
              label={T.entry.printedField}
              hint={T.entry.printedHint}
              maxLength={80}
              value={identity.printed}
              onChange={(e) => onChange({ printed: e.target.value })}
            />
          )}
          {!covered && onAskType ? (
            <div>
              <Button variant="link" onClick={onAskType}>
                {T.entry.askTypeButton}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the details

function NameList({
  label,
  addLabel,
  names,
  onChange,
}: {
  label: string;
  addLabel: string;
  names: string[];
  onChange: (names: string[]) => void;
}) {
  return (
    <fieldset className="stack">
      <legend className={s.sub}>{label}</legend>
      {names.length > 0 ? (
        <ul className={s.list}>
          {names.map((name, i) => (
            <li key={i} className={s.listRow}>
              <TextField
                label={T.entry.partyField(i + 1)}
                maxLength={300}
                value={name}
                onChange={(e) => onChange(names.map((n, j) => (j === i ? e.target.value : n)))}
              />
              <Button variant="secondary" size="sm" onClick={() => onChange(names.filter((_, j) => j !== i))}>
                {T.entry.removeButton}
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {names.length < 50 ? (
        <div>
          <Button variant="secondary" onClick={() => onChange([...names, ""])}>
            {addLabel}
          </Button>
        </div>
      ) : null}
    </fieldset>
  );
}

function AdvocateList({
  label,
  addLabel,
  items,
  onChange,
}: {
  label: string;
  addLabel: string;
  items: AdvocateDraft[];
  onChange: (items: AdvocateDraft[]) => void;
}) {
  const set = (i: number, patch: Partial<AdvocateDraft>) => onChange(items.map((a, j) => (j === i ? { ...a, ...patch } : a)));
  return (
    <fieldset className="stack">
      <legend className={s.sub}>{label}</legend>
      {items.length > 0 ? (
        <ul className={s.list}>
          {items.map((a, i) => (
            <li key={i} className={s.listRow}>
              <TextField label={T.entry.advocateNameField} maxLength={300} value={a.name} onChange={(e) => set(i, { name: e.target.value })} />
              <TextField label={T.entry.counselCodeField} maxLength={60} value={a.counsel_code} onChange={(e) => set(i, { counsel_code: e.target.value })} />
              <TextField label={T.entry.barRegField} maxLength={40} value={a.bar_reg_no} onChange={(e) => set(i, { bar_reg_no: e.target.value })} />
              <Button variant="secondary" size="sm" onClick={() => onChange(items.filter((_, j) => j !== i))}>
                {T.entry.removeButton}
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {items.length < 20 ? (
        <div>
          <Button variant="secondary" onClick={() => onChange([...items, { name: "", counsel_code: "", bar_reg_no: "" }])}>
            {addLabel}
          </Button>
        </div>
      ) : null}
    </fieldset>
  );
}

/**
 * The four sections of step 3 and Edit Entry. `entryOnly` (a confirmed court record, or a case linked to the court
 * record): Our Side and Subject and Grouping only. `groups` is the active Insights subject groups
 * (`GET /case-entries/subject-groups`, open to every `cases.enter` holder); until it is read the grouping is not offered.
 */
export function DetailsFields({
  draft,
  onChange,
  entryOnly = false,
  groups,
  idPrefix,
  open = false,
}: {
  draft: DetailsDraft;
  onChange: (patch: Partial<DetailsDraft>) => void;
  entryOnly?: boolean;
  groups: EntrySubjectGroup[] | undefined;
  idPrefix: string;
  /** The sections start open (Edit Entry). */
  open?: boolean;
}) {
  const ourSide = (
    <RadioGroup
      legend={T.entry.ourSideLegend}
      name={`${idPrefix}-our-side`}
      options={[
        { value: "", label: T.entry.ourSideNone },
        ...(["petitioner", "respondent", "proforma"] as const).map((v) => ({ value: v, label: T.entry.ourSides[v]! })),
      ]}
      value={draft.ourSide}
      onChange={(v) => onChange({ ourSide: v as DetailsDraft["ourSide"] })}
    />
  );
  // the server lists the active groups only; a group turned off since the entry named it stays shown as chosen
  const groupOptions = (groups ?? []).map((g) => ({ value: g.id, label: g.label }));
  if (draft.groupId && !groupOptions.some((o) => o.value === draft.groupId)) {
    groupOptions.push({ value: draft.groupId, label: T.entry.groupNoLongerInUse });
  }
  const subject = (
    <div className="stack">
      <TextArea
        label={T.entry.subjectField}
        hint={T.entry.subjectHint}
        rows={2}
        maxLength={500}
        value={draft.subject}
        onChange={(e) => onChange({ subject: e.target.value })}
      />
      {groups ? (
        <SelectField
          label={T.entry.groupField}
          options={groupOptions}
          placeholder={T.entry.groupPlaceholder}
          value={draft.groupId}
          onChange={(e) => onChange({ groupId: e.target.value })}
        />
      ) : null}
    </div>
  );
  if (entryOnly) {
    return (
      <div className="stack">
        <Collapsible summary={T.entry.partiesSection} defaultOpen>
          {ourSide}
        </Collapsible>
        <Collapsible summary={T.entry.subjectSection} defaultOpen>
          {subject}
        </Collapsible>
      </div>
    );
  }
  const disposed = draft.status === "disposed";
  return (
    <div className="stack">
      <Collapsible summary={T.entry.partiesSection} defaultOpen={open}>
        <div className="stack">
          <NameList
            label={T.entry.petitionersLabel}
            addLabel={T.entry.addPetitionerButton}
            names={draft.petitioners}
            onChange={(petitioners) => onChange({ petitioners })}
          />
          <NameList
            label={T.entry.respondentsLabel}
            addLabel={T.entry.addRespondentButton}
            names={draft.respondents}
            onChange={(respondents) => onChange({ respondents })}
          />
          {ourSide}
        </div>
      </Collapsible>
      <Collapsible summary={T.entry.datesSection} defaultOpen={open}>
        <div className="stack">
          <div className="row">
            <TextField label={T.entry.filingDateField} type="date" value={draft.filingDate} onChange={(e) => onChange({ filingDate: e.target.value })} />
            <SelectField
              label={T.entry.statusField}
              options={(["pending", "disposed"] as const).map((v) => ({ value: v, label: T.entry.statuses[v]! }))}
              value={draft.status}
              onChange={(e) => onChange({ status: e.target.value === "disposed" ? "disposed" : "pending" })}
            />
          </div>
          {disposed ? (
            <div className="row">
              <TextField label={T.entry.decisionDateField} type="date" value={draft.decisionDate} onChange={(e) => onChange({ decisionDate: e.target.value })} />
              <TextField label={T.entry.disposalField} maxLength={200} value={draft.disposalNature} onChange={(e) => onChange({ disposalNature: e.target.value })} />
            </div>
          ) : (
            <div className="row">
              <TextField label={T.entry.nextDateField} type="date" value={draft.nextDate} onChange={(e) => onChange({ nextDate: e.target.value })} />
              <TextField label={T.entry.nextPurposeField} maxLength={200} value={draft.nextPurpose} onChange={(e) => onChange({ nextPurpose: e.target.value })} />
            </div>
          )}
        </div>
      </Collapsible>
      <Collapsible summary={T.entry.subjectSection} defaultOpen={open}>
        {subject}
      </Collapsible>
      <Collapsible summary={T.entry.advocatesSection} defaultOpen={open}>
        <div className="stack">
          <AdvocateList label={T.entry.oursLabel} addLabel={T.entry.addOursButton} items={draft.ours} onChange={(ours) => onChange({ ours })} />
          <AdvocateList label={T.entry.otherLabel} addLabel={T.entry.addOtherButton} items={draft.other} onChange={(other) => onChange({ other })} />
        </div>
      </Collapsible>
    </div>
  );
}
